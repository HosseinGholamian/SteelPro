# -*- coding: utf-8 -*-
"""apply_step1_1_etabs_multi_and_tashdid.py — Step 1.1: Multi-instance ETABS (PID) + Signed Tashdid + Base Column Forces."""
from __future__ import annotations
import py_compile
import re
from pathlib import Path
from typing import List, Tuple

ETABS_MULTI_METHODS = '    @staticmethod\n    def _create_etabs_helper() -> Any:\n        import comtypes.client\n\n        last_err: Optional[Exception] = None\n        for prog_id in ("ETABSv1.Helper", "ETABSv2.Helper"):\n            try:\n                helper = comtypes.client.CreateObject(prog_id)\n                try:\n                    import comtypes.gen\n                    gen_mod = getattr(comtypes.gen, prog_id.split(".")[0], None)\n                    if gen_mod is not None and hasattr(gen_mod, "cHelper"):\n                        helper = helper.QueryInterface(gen_mod.cHelper)\n                except Exception:\n                    pass\n                return helper\n            except Exception as exc:\n                last_err = exc\n        raise EtabsAPIError(\n            "ایجاد شیء ETABSv1.Helper ناموفق بود. مطمئن شوید ETABS نصب است و comtypes صحیح اجرا می\u200cشود.",\n            context=f"_create_etabs_helper ({last_err})",\n        )\n\n    @staticmethod\n    def _list_etabs_pids_windows() -> List[Tuple[int, str]]:\n        """یافتن لیست تمام پروسه\u200cهای باز ETABS.exe همراه با عنوان پنجره (فقط با کتابخانه\u200cهای استاندارد پایتون)."""\n        import csv\n        import io\n        import subprocess\n        import sys\n\n        found: Dict[int, str] = {}\n        if sys.platform != "win32":\n            return []\n\n        # روش ۱: Windows EnumWindows + QueryFullProcessImageNameW (دقیق، بدون برش عنوان پنجره فارسی/انگلیسی)\n        try:\n            import ctypes\n            from ctypes import wintypes\n\n            user32 = ctypes.windll.user32\n            kernel32 = ctypes.windll.kernel32\n            PROCESS_QUERY_LIMITED_INFORMATION = 0x1000\n\n            enum_proc = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)\n\n            def _cb(hwnd, _lparam):\n                if not user32.IsWindowVisible(hwnd):\n                    return True\n                pid = wintypes.DWORD()\n                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))\n                p_val = int(pid.value)\n                if p_val <= 0:\n                    return True\n                h_proc = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, p_val)\n                if not h_proc:\n                    return True\n                try:\n                    buf = ctypes.create_unicode_buffer(1024)\n                    sz = wintypes.DWORD(len(buf))\n                    if kernel32.QueryFullProcessImageNameW(h_proc, 0, buf, ctypes.byref(sz)):\n                        exe_name = Path(buf.value).name.lower()\n                        if exe_name == "etabs.exe":\n                            t_len = user32.GetWindowTextLengthW(hwnd)\n                            title = ""\n                            if t_len > 0:\n                                t_buf = ctypes.create_unicode_buffer(t_len + 2)\n                                user32.GetWindowTextW(hwnd, t_buf, t_len + 1)\n                                title = t_buf.value.strip()\n                            prev = found.get(p_val, "")\n                            if not prev or len(title) > len(prev):\n                                found[p_val] = title\n                finally:\n                    kernel32.CloseHandle(h_proc)\n                return True\n\n            user32.EnumWindows(enum_proc(_cb), 0)\n        except Exception:\n            pass\n\n        # روش ۲ (پشتیبان): tasklist استاندارد ویندوز برای یافتن هر ETABS.exe بدون پنجره قابل\u200cمشاهده\n        try:\n            res = subprocess.run(\n                ["tasklist", "/FI", "IMAGENAME eq ETABS.exe", "/FO", "CSV", "/NH"],\n                capture_output=True, text=True, timeout=5,\n                creationflags=0x08000000,\n            )\n            for row in csv.reader(io.StringIO(res.stdout or "")):\n                if len(row) >= 2 and "etabs.exe" in row[0].lower():\n                    try:\n                        p_int = int(row[1].strip())\n                        found.setdefault(p_int, "")\n                    except ValueError:\n                        continue\n        except Exception:\n            pass\n\n        return sorted(found.items(), key=lambda kv: kv[0])\n\n    @classmethod\n    def list_open_etabs_instances(cls) -> List[Dict[str, Any]]:\n        """\n        فهرست تمام پنجره\u200cهای در حال اجرای ETABS با نام دقیق فایل .edb، PID، نسخه و وضعیت قفل تحلیل.\n        از cHelper.GetObjectProcess (ETABS 20.2+) استفاده می\u200cکند و هیچ پنجره\u200cای را نمی\u200cبندد.\n        """\n        pids = cls._list_etabs_pids_windows()\n        items: List[Dict[str, Any]] = []\n        helper = None\n        if pids:\n            try:\n                helper = cls._create_etabs_helper()\n            except Exception:\n                helper = None\n\n        for pid, win_title in pids:\n            info: Dict[str, Any] = {\n                "pid": int(pid),\n                "filename": "",\n                "full_path": "",\n                "window_title": win_title or f"ETABS (PID {pid})",\n                "version": "",\n                "locked": False,\n                "api_ready": False,\n            }\n            if helper is not None and hasattr(helper, "GetObjectProcess"):\n                try:\n                    obj = helper.GetObjectProcess("CSI.ETABS.API.ETABSObject", int(pid))\n                    if obj is not None and getattr(obj, "SapModel", None) is not None:\n                        sm = obj.SapModel\n                        info["api_ready"] = True\n                        try:\n                            fp = str(sm.GetModelFilename() or "")\n                            info["full_path"] = fp\n                            info["filename"] = Path(fp).name if fp else "(مدل ذخیره\u200cنشده)"\n                        except Exception:\n                            info["filename"] = "(نامشخص)"\n                        try:\n                            info["locked"] = bool(sm.GetModelIsLocked())\n                        except Exception:\n                            pass\n                        try:\n                            vr = sm.GetVersion()\n                            info["version"] = str(vr[0]) if isinstance(vr, (list, tuple)) else str(vr)\n                        except Exception:\n                            pass\n                except Exception:\n                    pass\n            if not info["filename"]:\n                info["filename"] = win_title or f"ETABS (PID {pid})"\n            st_lbl = "تحلیل\u200cشده" if info["locked"] else ("باز" if info["api_ready"] else "فقط پنجره")\n            info["display"] = f"PID {info[\'pid\']} | {info[\'filename\']} ({st_lbl})"\n            items.append(info)\n\n        # فال\u200cبک: اگر GetObjectProcess/EnumWindows موردی نیافت (ETABS قدیمی)، اتصال عادی GetObject تست شود\n        if not items:\n            try:\n                cl_tmp = cls()\n                fp = cl_tmp.connect_active(enforce_kn_m=False)\n                locked = cl_tmp.is_model_locked()\n                ver = cl_tmp.version_str\n                cl_tmp.close(save=False)\n                fn = Path(fp).name if fp else "(مدل فعال)"\n                items.append({\n                    "pid": 0,\n                    "filename": fn,\n                    "full_path": fp,\n                    "window_title": fn,\n                    "version": ver,\n                    "locked": locked,\n                    "api_ready": True,\n                    "display": f"فعال (Auto) | {fn} ({\'تحلیل\u200cشده\' if locked else \'تحلیل\u200cنشده\'})",\n                })\n            except Exception:\n                pass\n        return items\n\n    def connect_to_pid(self, pid: int, enforce_kn_m: bool = True) -> str:\n        """اتصال دقیق به یک پنجره خاص ETABS از طریق Process ID (بدون تداخل با سایر پنجره\u200cهای باز!)."""\n        target_pid = int(pid)\n        if target_pid <= 0:\n            return self.connect_active(enforce_kn_m=enforce_kn_m)\n\n        helper = self._create_etabs_helper()\n        if not hasattr(helper, "GetObjectProcess"):\n            raise EtabsAPIError(\n                "نسخه ETABS یا Interface فعلی از GetObjectProcess پشتیبانی نمی\u200cکند (نیازمند ETABS 20.2+).",\n                context=f"connect_to_pid({target_pid})",\n            )\n        try:\n            obj = helper.GetObjectProcess("CSI.ETABS.API.ETABSObject", target_pid)\n        except Exception as exc:\n            raise EtabsAPIError(\n                f"اتصال به پنجره ETABS با PID={target_pid} ناموفق بود. مطمئن شوید پنجره باز است و سطح دسترسی Admin یکسان است.",\n                context=f"connect_to_pid ({exc})",\n            ) from exc\n\n        if obj is None or getattr(obj, "SapModel", None) is None:\n            raise EtabsAPIError(\n                f"پنجره ETABS با PID={target_pid} پاسخگو نبود (ممکن است بسته شده یا هنوز در حال بارگذاری باشد).",\n                context=f"connect_to_pid({target_pid})",\n            )\n\n        self.etabs_object = obj\n        self.sap_model = obj.SapModel\n        self.owns_instance = False\n        self.connected_pid = target_pid\n        self._bulk_section_cache = None\n        self._selected_output_key = None\n\n        self._detect_version()\n        if enforce_kn_m:\n            self.set_units(UNIT_KN_M_C)\n\n        fname = self.get_model_filename()\n        self.log.info(\n            f"اتصال دقیق به PID={target_pid} برقرار شد | ETABS {self.version_str} | واحد: {self.get_units_name()} | فایل: {fname}"\n        )\n        return fname\n\n'
TASHDID_BLOCK_NEW = '    @staticmethod\n    def _detect_base_column_names(snap: StructuralModelSnapshot, xy_tol: float = 0.25, z_tol: float = 0.25) -> set:\n        """\n        تشخیص خودکار ستون\u200cهای تکیه\u200cگاهی (متکی بر پی) در تمام ترازها — حتی پی\u200cهای پله\u200cای و زیرزمین\u200cهای چندتراز.\n        هر ستونی که نقطه تحتانی آن (z_min) با سرِ هیچ ستون دیگری همپوشانی نداشته باشد، Base Column است.\n        """\n        tops: List[Tuple[float, float, float]] = []\n        bots: List[Tuple[str, float, float, float]] = []\n        for cname, col in snap.columns.items():\n            if col.coord_i[2] <= col.coord_j[2]:\n                bx, by, bz = col.coord_i\n                tx, ty, tz = col.coord_j\n            else:\n                bx, by, bz = col.coord_j\n                tx, ty, tz = col.coord_i\n            tops.append((tx, ty, tz))\n            bots.append((cname, bx, by, bz))\n\n        base_names = set()\n        for cname, bx, by, bz in bots:\n            has_below = any(\n                abs(bx - tx) <= xy_tol and abs(by - ty) <= xy_tol and abs(bz - tz) <= z_tol\n                for tx, ty, tz in tops\n            )\n            if not has_below:\n                base_names.add(cname)\n\n        for cname, col in snap.columns.items():\n            col.is_base_column = (cname in base_names)\n        return base_names\n\n    @staticmethod\n    def _reset_column_tashdid(snap: StructuralModelSnapshot) -> None:\n        for col in snap.columns.values():\n            col.pu_tashdid_x = {"start": 0.0, "mid": 0.0, "end": 0.0}\n            col.pu_tashdid_y = {"start": 0.0, "mid": 0.0, "end": 0.0}\n            col.pu_tashdid_comp_x = {"start": 0.0, "mid": 0.0, "end": 0.0}\n            col.pu_tashdid_comp_y = {"start": 0.0, "mid": 0.0, "end": 0.0}\n            col.pu_tashdid_tens_x = {"start": 0.0, "mid": 0.0, "end": 0.0}\n            col.pu_tashdid_tens_y = {"start": 0.0, "mid": 0.0, "end": 0.0}\n            col.tashdid_base_records = []\n\n    @staticmethod\n    def _update_col_tashdid_from_sf(\n        col: ColumnData,\n        sf: StationForces,\n        combo_name: str,\n        global_dir: str,\n        is_base_col: bool,\n        seen_base_keys: Optional[set] = None,\n    ) -> None:\n        """ثبت علامت\u200cدار فشار/کشش (ETABS: P<0 فشار، P>0 کشش) و رکورد هم\u200cزمان پای ستون\u200cهای پی."""\n        is_x = (global_dir == "X")\n        comp_d = col.pu_tashdid_comp_x if is_x else col.pu_tashdid_comp_y\n        tens_d = col.pu_tashdid_tens_x if is_x else col.pu_tashdid_tens_y\n        leg_d = col.pu_tashdid_x if is_x else col.pu_tashdid_y\n        for pos in ("start", "mid", "end"):\n            comp_v, tens_v = sf.get_compression_tension_p(pos)\n            comp_d[pos] = max(comp_d[pos], round(comp_v, 3))\n            tens_d[pos] = max(tens_d[pos], round(tens_v, 3))\n            leg_d[pos] = comp_d[pos]\n\n        if is_base_col:\n            # ایستگاه واقعی کف ستون (حتی اگر محور محلی ستون برعکس رسم شده باشد!)\n            bot_pos = "start" if col.coord_i[2] <= col.coord_j[2] else "end"\n            for rec in sf.get_records_at_position(bot_pos):\n                rk = (col.name, combo_name, rec.get("step", ""))\n                if seen_base_keys is not None:\n                    if rk in seen_base_keys:\n                        continue\n                    seen_base_keys.add(rk)\n                entry = {"combo": combo_name, "dir": global_dir}\n                entry.update(rec)\n                col.tashdid_base_records.append(entry)\n\n    def _populate_tashdid_envelopes(self, snap: StructuralModelSnapshot) -> None:\n        lm = snap.load_mapping\n        tx_list = lm.tashdid_x_combos or lm.quake_x_combos\n        ty_list = lm.tashdid_y_combos or lm.quake_y_combos\n        used_fallback = (not lm.tashdid_x_combos and bool(lm.quake_x_combos)) or (not lm.tashdid_y_combos and bool(lm.quake_y_combos))\n\n        if not lm.tashdid_x_combos and lm.quake_x_combos:\n            self.diag.warn(\n                "Extractor.Tashdid", "Tashdid_X",\n                "ترکیب\u200cبار تشدیدیافته X یافت نشد؛ موقتاً پوش ترکیب لرزه\u200cای عادی X (با حفظ علامت فشار/کشش) ذخیره شد.",\n                hint="یا ترکیب\u200cبار تشدید (Ω0) را در مدل بسازید، یا پنجره دوم ETABS تشدید را انتخاب کنید، یا مسیر tashdid.edb را بدهید.",\n            )\n        if not lm.tashdid_y_combos and lm.quake_y_combos:\n            self.diag.warn(\n                "Extractor.Tashdid", "Tashdid_Y",\n                "ترکیب\u200cبار تشدیدیافته Y یافت نشد؛ موقتاً پوش ترکیب لرزه\u200cای عادی Y (با حفظ علامت فشار/کشش) ذخیره شد.",\n                hint="یا ترکیب\u200cبار تشدید (Ω0) را در مدل بسازید، یا پنجره دوم ETABS تشدید را انتخاب کنید، یا مسیر tashdid.edb را بدهید.",\n            )\n\n        base_cols = self._detect_base_column_names(snap)\n        self._reset_column_tashdid(snap)\n        seen_keys: set = set()\n        for cname, col in snap.columns.items():\n            is_bc = cname in base_cols\n            for cb in tx_list:\n                sf = col.forces_by_combo.get(cb)\n                if sf is not None:\n                    self._update_col_tashdid_from_sf(col, sf, cb, "X", is_bc, seen_keys)\n            for cb in ty_list:\n                sf = col.forces_by_combo.get(cb)\n                if sf is not None:\n                    self._update_col_tashdid_from_sf(col, sf, cb, "Y", is_bc, seen_keys)\n\n        snap.tashdid_source_info = {\n            "mode": "SAME_MODEL_COMBO",\n            "source_file": snap.model_filename,\n            "pid": int(getattr(self.client, "connected_pid", 0) or 0),\n            "tx_combos": list(tx_list),\n            "ty_combos": list(ty_list),\n            "is_fallback_normal_quake": used_fallback,\n            "base_columns_count": len(base_cols),\n            "base_records_count": sum(len(c.tashdid_base_records) for c in snap.columns.values()),\n            "sign_convention": "ETABS: P<0 Compression, P>0 Tension",\n        }\n\n    def _extract_tashdid_from_client(\n        self,\n        snap: StructuralModelSnapshot,\n        t_client: EtabsClient,\n        source_mode: str,\n        source_label: str,\n        target_pid: int = 0,\n    ) -> Dict[str, Any]:\n        """استخراج مشترک و کامل نیروهای علامت\u200cدار تشدیدیافته و رکوردهای هم\u200cزمان پای ستون از هر کلاینت ETABS."""\n        if not t_client.is_model_locked():\n            self.diag.warn(\n                "Extractor.Tashdid", source_label,\n                f"مدل تشدید ({source_label}) قفل/تحلیل نیست؛ استخراج نیروهای تشدید رد شد.",\n                hint="ابتدا Run Analysis را روی مدل تشدیدیافته اجرا کنید.",\n            )\n            return {"ok": False, "reason": "unlocked"}\n\n        bg_map = auto_map_loads(t_client)\n        tx_combos = bg_map.tashdid_x_combos or bg_map.quake_x_combos or snap.load_mapping.quake_x_combos\n        ty_combos = bg_map.tashdid_y_combos or bg_map.quake_y_combos or snap.load_mapping.quake_y_combos\n        used_fallback = (not bg_map.tashdid_x_combos and bool(bg_map.quake_x_combos)) or (not bg_map.tashdid_y_combos and bool(bg_map.quake_y_combos))\n\n        base_cols = self._detect_base_column_names(snap)\n        self._reset_column_tashdid(snap)\n        seen_keys: set = set()\n        matched_set = set()\n\n        for g_dir, cb_list in (("X", tx_combos), ("Y", ty_combos)):\n            for cb in cb_list:\n                if not t_client.select_output_case_or_combo(cb, is_combo=True):\n                    continue\n                for cname, col in snap.columns.items():\n                    sf = t_client.get_frame_forces(cname, cb, is_combo=True)\n                    if sf is None:\n                        continue\n                    matched_set.add(cname)\n                    self._update_col_tashdid_from_sf(col, sf, cb, g_dir, cname in base_cols, seen_keys)\n\n        matched_cols = len(matched_set)\n        info = {\n            "mode": source_mode,\n            "source_file": t_client.get_model_filename() or source_label,\n            "pid": int(target_pid or getattr(t_client, "connected_pid", 0) or 0),\n            "tx_combos": list(tx_combos),\n            "ty_combos": list(ty_combos),\n            "is_fallback_normal_quake": used_fallback,\n            "matched_columns": matched_cols,\n            "base_columns_count": len(base_cols),\n            "base_records_count": sum(len(c.tashdid_base_records) for c in snap.columns.values()),\n            "sign_convention": "ETABS: P<0 Compression, P>0 Tension",\n        }\n        snap.tashdid_source_info = info\n        self.log.info(\n            f"تشدیدیافته ({source_mode}) ثبت شد | ستون\u200cها: {matched_cols}/{len(snap.columns)} | "\n            f"ستون\u200cهای پی: {len(base_cols)} ({info[\'base_records_count\']} رکورد هم\u200cزمان) | "\n            f"TX={len(tx_combos)}, TY={len(ty_combos)}"\n        )\n        return info\n\n    def extract_tashdid_from_active_instance(self, snap: StructuralModelSnapshot, target_pid: int) -> Dict[str, Any]:\n        """خواندن نیروهای تشدیدیافته از پنجره دومِ هم\u200cاکنون باز ETABS (از طریق PID — بدون بستن پنجره!)."""\n        with debug_step(f"استخراج نیروهای تشدید از پنجره باز ETABS (PID={target_pid})", "Extractor.Tashdid"):\n            t_client = EtabsClient()\n            try:\n                t_client.connect_to_pid(int(target_pid), enforce_kn_m=True)\n                return self._extract_tashdid_from_client(\n                    snap, t_client, "ACTIVE_INSTANCE", f"PID:{target_pid}", target_pid=int(target_pid),\n                )\n            finally:\n                # owns_instance=False است؛ فقط ارجاع COM آزاد می\u200cشود و پنجره کاربر باز می\u200cماند!\n                t_client.close(save=False)\n\n    def extract_tashdid_from_separate_edb(self, snap: StructuralModelSnapshot, edb_path: str) -> Dict[str, Any]:\n        """خواندن خودکار نیروهای علامت\u200cدار تشدیدیافته و رکوردهای پای ستون از یک فایل .edb جداگانه در پس\u200cزمینه."""\n        with debug_step(f"استخراج نیروهای تشدید از فایل جداگانه: {edb_path}", "Extractor.Tashdid"):\n            bg_client = EtabsClient()\n            try:\n                bg_client.open_file_in_background(edb_path, visible=False)\n                return self._extract_tashdid_from_client(\n                    snap, bg_client, "SEPARATE_EDB", str(edb_path), target_pid=0,\n                )\n            finally:\n                bg_client.close(save=False)\n'
BACKEND_MULTI_METHODS = '    def list_open_etabs_instances(self) -> Dict[str, Any]:\n        """فهرست زنده تمام پنجره\u200cهای باز ETABS (با PID، نام فایل .edb و وضعیت تحلیل)."""\n        try:\n            with _ComContext():\n                items = EtabsClient.list_open_etabs_instances()\n            return _ok({"instances": items})\n        except Exception as exc:\n            self.log.error(f"خطا در شناسایی پنجره\u200cهای باز ETABS: {exc}")\n            return _err(exc)\n\n    def import_tashdid_into_loaded_snapshot(\n        self,\n        mode: str = "ACTIVE_INSTANCE",\n        pid: int = 0,\n        edb_path: str = "",\n    ) -> Dict[str, Any]:\n        """وارد کردن مستقیم نیروهای علامت\u200cدار تشدید و رکوردهای پای ستون به Snapshot فعلی بدون استخراج مجدد کل مدل."""\n        try:\n            if self.snapshot is None:\n                return _err("ابتدا مدل را استخراج یا یک Snapshot آفلاین بارگذاری کنید.")\n            t_mode = str(mode or "ACTIVE_INSTANCE").upper().strip()\n            t_pid = int(pid or 0)\n            t_path = str(edb_path or "").strip()\n\n            with _ComContext():\n                ext = ModelExtractor(EtabsClient(), config=self.config)\n                if t_mode == "ACTIVE_INSTANCE":\n                    if t_pid <= 0:\n                        return _err("لطفاً پنجره دوم باز ETABS (مدل تشدید) را از لیست انتخاب کنید.")\n                    info = ext.extract_tashdid_from_active_instance(self.snapshot, t_pid)\n                elif t_mode == "SEPARATE_EDB":\n                    if not t_path:\n                        return _err("لطفاً مسیر فایل .edb مدل تشدید را انتخاب کنید.")\n                    info = ext.extract_tashdid_from_separate_edb(self.snapshot, t_path)\n                elif t_mode == "SAME_MODEL_COMBO":\n                    ext._populate_tashdid_envelopes(self.snapshot)\n                    info = dict(self.snapshot.tashdid_source_info)\n                else:\n                    return _err(f"منبع تشدید نامعتبر است: {t_mode}")\n\n            if info.get("ok") is False:\n                return _err("مدل تشدید قفل/تحلیل نیست؛ ابتدا Run Analysis را در ETABS تشدید انجام دهید.")\n            self.config.design.tashdid_source_mode = t_mode\n            self.config.design.tashdid_pid = t_pid\n            if t_path:\n                self.config.design.tashdid_edb_path = t_path\n            return _ok({\n                "tashdid_info": info,\n                "snapshot_summary": self._get_snapshot_summary(),\n                "loads_payload": self._build_loads_payload(),\n            })\n        except Exception as exc:\n            self.log.error(f"خطا در وارد کردن نیروهای تشدید: {exc}")\n            self.log.debug(traceback.format_exc())\n            return _err(exc)\n\n'
MULTI_ETABS_JS = '\n  function _fillEtabsDropdowns(instances) {\n    const list = Array.isArray(instances) ? instances : [];\n    const pSel = $(\'selPrimaryEtabs\');\n    const tSel = $(\'selTashdidEtabs\');\n    if (pSel) {\n      const prev = pSel.value || \'0\';\n      pSel.innerHTML = \'<option value="0">تشخیص خودکار (Auto)</option>\' +\n        list.map((x) => `<option value="${x.pid}">${x.display}</option>`).join(\'\');\n      if ([...pSel.options].some((o) => o.value === prev)) pSel.value = prev;\n    }\n    if (tSel) {\n      const prev = tSel.value || \'0\';\n      tSel.innerHTML = \'<option value="0">-- انتخاب پنجره تشدید --</option>\' +\n        list.map((x) => `<option value="${x.pid}">${x.display}</option>`).join(\'\');\n      if ([...tSel.options].some((o) => o.value === prev)) tSel.value = prev;\n    }\n  }\n\n  async function refreshEtabsInstances(silent = false) {\n    if (!window.pywebview || !window.pywebview.api) return;\n    const d = silent\n      ? await window.pywebview.api.list_open_etabs_instances().then((r) => (r && r.ok ? r.data : null)).catch(() => null)\n      : await callApi(\'list_open_etabs_instances\', [], \'در حال اسکن پنجره\u200cهای باز ETABS...\');\n    if (!d) return;\n    _fillEtabsDropdowns(d.instances || []);\n    if (!silent) {\n      const n = (d.instances || []).length;\n      toast(n > 0 ? `${n} پنجره باز ETABS شناسایی شد.` : \'هیچ پنجره باز ETABS پیدا نشد.\', n > 0 ? \'ok\' : \'warn\');\n    }\n  }\n\n  function onTashdidModeChange() {\n    const m = $(\'selTashdidMode\') ? $(\'selTashdidMode\').value : \'SAME_MODEL_COMBO\';\n    if ($(\'selTashdidEtabs\')) $(\'selTashdidEtabs\').style.display = (m === \'ACTIVE_INSTANCE\') ? \'\' : \'none\';\n    if ($(\'entTashPath\')) $(\'entTashPath\').style.display = (m === \'SEPARATE_EDB\') ? \'\' : \'none\';\n    if ($(\'btnBrowseTash\')) $(\'btnBrowseTash\').style.display = (m === \'SEPARATE_EDB\') ? \'\' : \'none\';\n    if (m === \'ACTIVE_INSTANCE\' && $(\'selTashdidEtabs\') && $(\'selTashdidEtabs\').options.length <= 1) {\n      refreshEtabsInstances(true);\n    }\n  }\n\n  function _updateTashdidBadge(summary) {\n    const b = $(\'tashdidBadge\');\n    if (!b || !summary) return;\n    const ti = summary.tashdid_source_info || {};\n    const nRec = Number(summary.tashdid_records_total || 0);\n    const nBase = Number(summary.base_columns_total || 0);\n    if (nRec > 0) {\n      const modeLbl = ti.mode === \'ACTIVE_INSTANCE\' ? `پنجره PID ${ti.pid}` : (ti.mode === \'SEPARATE_EDB\' ? \'فایل جدا\' : \'همین مدل\');\n      b.textContent = `تشدید: ${modeLbl} | ${nBase} ستون پی (${nRec} رکورد)`;\n      b.className = ti.is_fallback_normal_quake ? \'pill warn\' : \'pill ok\';\n    } else {\n      b.textContent = \'تشدید: بدون رکورد پای ستون\';\n      b.className = \'pill warn\';\n    }\n  }\n\n  async function importTashdidOnly() {\n    const mode = $(\'selTashdidMode\') ? $(\'selTashdidMode\').value : \'ACTIVE_INSTANCE\';\n    const pid = Number($(\'selTashdidEtabs\') ? $(\'selTashdidEtabs\').value : 0) || 0;\n    const path = $(\'entTashPath\') ? $(\'entTashPath\').value : \'\';\n    const d = await callApi(\'import_tashdid_into_loaded_snapshot\', [mode, pid, path], \'در حال وارد کردن نیروهای علامت\u200cدار تشدید و رکوردهای پای ستون...\');\n    if (!d) return;\n    updateSnapshotUI(d.snapshot_summary);\n    if (d.loads_payload) applyLoadsPayload(d.loads_payload);\n    toast(`✔ نیروهای تشدید ثبت شد (${(d.tashdid_info && d.tashdid_info.base_records_count) || 0} رکورد پای ستون — برای ماندگاری «ذخیره Snapshot» را بزنید).`);\n  }\n'

def _read_lf(p: Path) -> str:
    return p.read_bytes().decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")


def _write_lf(p: Path, text: str) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8", newline="\n")


def _patch_file(rel_path: str, transform_fn, check_py: bool = True) -> None:
    p = Path(rel_path)
    if not p.exists():
        raise FileNotFoundError(f"فایل یافت نشد: {rel_path}")
    orig = _read_lf(p)
    upd, notes = transform_fn(orig)
    if upd == orig:
        print(f"[OK  ] {rel_path}: قبلاً به‌روز است.")
        return
    _write_lf(p, upd)
    if check_py:
        try:
            py_compile.compile(str(p), doraise=True)
        except Exception as exc:
            _write_lf(p, orig)
            raise RuntimeError(f"خطای سینتکس در {rel_path} (بازگردانی شد): {exc}") from exc
    print(f"[DONE] {rel_path}: {', '.join(notes)}")


def _patch_project_config(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if "tashdid_pid: int = 0" not in text:
        old = (
            '    tashdid_source_mode: str = "SAME_MODEL_COMBO"  # "SAME_MODEL_COMBO" | "SEPARATE_EDB"\n'
            '    tashdid_edb_path: str = ""\n'
        )
        new = (
            '    tashdid_source_mode: str = "SAME_MODEL_COMBO"  # "SAME_MODEL_COMBO" | "ACTIVE_INSTANCE" | "SEPARATE_EDB"\n'
            '    tashdid_edb_path: str = ""\n'
            '    primary_etabs_pid: int = 0\n'
            '    tashdid_pid: int = 0\n'
        )
        assert old in text, "tashdid fields not found in config/project_config.py"
        text = text.replace(old, new, 1)
        notes.append("added primary_etabs_pid & tashdid_pid + ACTIVE_INSTANCE mode")
    return text, notes


def _patch_etabs_client(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if "self.connected_pid: int = 0" not in text:
        old_init = "        self.owns_instance: bool = False  # اگر خودمان نمونه جدید باز کرده باشیم True است\n"
        new_init = old_init + "        self.connected_pid: int = 0\n"
        assert old_init in text
        text = text.replace(old_init, new_init, 1)
        notes.append("added connected_pid tracker on EtabsClient")

    if "def list_open_etabs_instances(" not in text:
        old_ca = "    def connect_active(self, enforce_kn_m: bool = True) -> str:\n"
        new_ca = (
            ETABS_MULTI_METHODS
            + "    def connect_active(self, enforce_kn_m: bool = True, target_pid: Optional[int] = None) -> str:\n"
        )
        assert old_ca in text
        text = text.replace(old_ca, new_ca, 1)
        old_doc = '        """اتصال مستقل از نسخه به پنجره در حال اجرای ETABS."""\n'
        new_doc = (
            '        """اتصال مستقل از نسخه به پنجره در حال اجرای ETABS (پشتیبانی از انتخاب PID مشخص)."""\n'
            '        if target_pid is not None and int(target_pid) > 0:\n'
            '            return self.connect_to_pid(int(target_pid), enforce_kn_m=enforce_kn_m)\n'
        )
        assert old_doc in text
        text = text.replace(old_doc, new_doc, 1)
        notes.append("added list_open_etabs_instances, connect_to_pid & target_pid support")

    if "self.connected_pid = 0" not in text:
        old_cls = "        self.owns_instance = False\n        self._bulk_section_cache = None\n"
        if old_cls in text:
            text = text.replace(old_cls, "        self.owns_instance = False\n        self.connected_pid = 0\n        self._bulk_section_cache = None\n", 1)

    return text, notes


def _patch_models(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    if "def get_compression_tension_p(" not in text:
        old_ga = (
            "        arr = comp_map.get(component.upper(), [])\n"
            "        return self._values_at_position(arr, position)\n"
        )
        new_ga = (
            "        arr = comp_map.get(component.upper(), [])\n"
            "        return self._values_at_position(arr, position)\n\n"
            "    def get_compression_tension_p(self, position: str = \"mid\") -> Tuple[float, float]:\n"
            "        \"\"\"\n"
            "        برگشت (max_compression_kN, max_tension_kN) هر دو با علامت مثبت.\n"
            "        قرارداد علامت ETABS: P < 0 فشار (Compression) و P > 0 کشش (Tension).\n"
            "        \"\"\"\n"
            "        if not self.p or not self.stations:\n"
            "            return 0.0, 0.0\n"
            "        n = min(len(self.p), len(self.stations))\n"
            "        if position == \"max\":\n"
            "            vals = self.p[:n]\n"
            "        else:\n"
            "            s_min, s_max = min(self.stations[:n]), max(self.stations[:n])\n"
            "            s_mid = 0.5 * (s_min + s_max)\n"
            "            tol = max(1e-3, 0.02 * (s_max - s_min))\n"
            "            target = s_min if position == \"start\" else (s_max if position == \"end\" else s_mid)\n"
            "            vals = [self.p[i] for i in range(n) if abs(self.stations[i] - target) <= tol]\n"
            "            if not vals:\n"
            "                ci = min(range(n), key=lambda i: abs(self.stations[i] - target))\n"
            "                vals = [self.p[ci]]\n"
            "        comp = max((max(0.0, -float(v)) for v in vals), default=0.0)\n"
            "        tens = max((max(0.0, float(v)) for v in vals), default=0.0)\n"
            "        return comp, tens\n\n"
            "    def get_records_at_position(self, position: str = \"start\") -> List[Dict[str, Any]]:\n"
            "        \"\"\"برگشت رکوردهای هم‌زمان (P, V2, V3, T, M2, M3) در ایستگاه شروع یا انتهای عضو (مخصوص بیس‌پلیت!).\"\"\"\n"
            "        if not self.stations:\n"
            "            return []\n"
            "        n = min(len(self.stations), len(self.p), len(self.v2), len(self.v3), len(self.m2), len(self.m3))\n"
            "        if n <= 0:\n"
            "            return []\n"
            "        s_min, s_max = min(self.stations[:n]), max(self.stations[:n])\n"
            "        tol = max(1e-3, 0.02 * (s_max - s_min))\n"
            "        target = s_min if position == \"start\" else s_max\n"
            "        idxs = [i for i in range(n) if abs(self.stations[i] - target) <= tol]\n"
            "        if not idxs:\n"
            "            idxs = [min(range(n), key=lambda i: abs(self.stations[i] - target))]\n"
            "        out: List[Dict[str, Any]] = []\n"
            "        for i in idxs:\n"
            "            st_lbl = str(self.step_types[i]) if i < len(self.step_types) else \"\"\n"
            "            t_val = float(self.t[i]) if i < len(self.t) else 0.0\n"
            "            out.append({\n"
            "                \"step\": st_lbl,\n"
            "                \"P\": round(float(self.p[i]), 3),\n"
            "                \"V2\": round(float(self.v2[i]), 3),\n"
            "                \"V3\": round(float(self.v3[i]), 3),\n"
            "                \"T\": round(t_val, 3),\n"
            "                \"M2\": round(float(self.m2[i]), 3),\n"
            "                \"M3\": round(float(self.m3[i]), 3),\n"
            "            })\n"
            "        return out\n"
        )
        assert old_ga in text, "StationForces.get_abs anchor not found in core/models.py"
        text = text.replace(old_ga, new_ga, 1)
        notes.append("added get_compression_tension_p & get_records_at_position to StationForces")

    if "pu_tashdid_comp_x:" not in text:
        old_col = (
            '    pu_tashdid_x: Dict[str, float] = field(default_factory=lambda: {"start": 0.0, "mid": 0.0, "end": 0.0})\n'
            '    pu_tashdid_y: Dict[str, float] = field(default_factory=lambda: {"start": 0.0, "mid": 0.0, "end": 0.0})\n'
        )
        new_col = (
            old_col
            + '    # مقادیر علامت‌دار مجزای فشار و کشش تشدیدیافته (هر دو مقدار مثبت برحسب kN؛ قرارداد ETABS: P<0 فشار، P>0 کشش)\n'
            + '    pu_tashdid_comp_x: Dict[str, float] = field(default_factory=lambda: {"start": 0.0, "mid": 0.0, "end": 0.0})\n'
            + '    pu_tashdid_comp_y: Dict[str, float] = field(default_factory=lambda: {"start": 0.0, "mid": 0.0, "end": 0.0})\n'
            + '    pu_tashdid_tens_x: Dict[str, float] = field(default_factory=lambda: {"start": 0.0, "mid": 0.0, "end": 0.0})\n'
            + '    pu_tashdid_tens_y: Dict[str, float] = field(default_factory=lambda: {"start": 0.0, "mid": 0.0, "end": 0.0})\n'
            + '    # رکوردهای کامل نیروهای هم‌زمان پای ستون‌های متکی بر پی برای طراحی کف‌ستون (بند ۱۰-۳-۲-۱۴)\n'
            + '    is_base_column: bool = False\n'
            + '    tashdid_base_records: List[Dict[str, Any]] = field(default_factory=list)\n'
        )
        assert old_col in text, "ColumnData pu_tashdid anchor not found in core/models.py"
        text = text.replace(old_col, new_col, 1)
        notes.append("added signed compression/tension & base records fields to ColumnData")

    if "def get_scwb_pu(" not in text:
        old_end_col = (
            "    section: Optional[SectionGeometry] = None\n"
            "    material: Optional[MaterialProps] = None\n\n\n"
            "@dataclass\nclass BraceData:"
        )
        new_end_col = (
            "    section: Optional[SectionGeometry] = None\n"
            "    material: Optional[MaterialProps] = None\n\n"
            "    def get_scwb_pu(self, global_dir: str, position: str = \"mid\") -> float:\n"
            "        \"\"\"برگشت نیروی محوری فشاری تشدیدیافته (kN، غیرمنفی) برای روابط SCWB و چشمه اتصال (سازگار با Snapshotهای قدیمی).\"\"\"\n"
            "        is_x = (str(global_dir).upper() == \"X\")\n"
            "        comp_d = self.pu_tashdid_comp_x if is_x else self.pu_tashdid_comp_y\n"
            "        tens_d = self.pu_tashdid_tens_x if is_x else self.pu_tashdid_tens_y\n"
            "        leg_d = self.pu_tashdid_x if is_x else self.pu_tashdid_y\n"
            "        has_signed = any(float(v or 0.0) > 0.0 for v in comp_d.values()) or any(float(v or 0.0) > 0.0 for v in tens_d.values())\n"
            "        if has_signed:\n"
            "            return max(0.0, float(comp_d.get(position, 0.0) or 0.0))\n"
            "        return max(0.0, float(leg_d.get(position, 0.0) or 0.0))\n\n\n"
            "@dataclass\nclass BraceData:"
        )
        assert old_end_col in text, "ColumnData end anchor not found in core/models.py"
        text = text.replace(old_end_col, new_end_col, 1)
        notes.append("added ColumnData.get_scwb_pu helper")

    if "tashdid_source_info: Dict[str, Any]" not in text:
        old_sl = "    slabs: Dict[str, SlabData] = field(default_factory=dict)\n"
        new_sl = old_sl + "    tashdid_source_info: Dict[str, Any] = field(default_factory=dict)\n"
        if old_sl in text:
            text = text.replace(old_sl, new_sl, 1)
        else:
            old_dg = "    diagnostics: List[Dict[str, Any]] = field(default_factory=list)\n"
            text = text.replace(old_dg, new_sl + old_dg, 1)

        old_lj = '            diagnostics=data.get("diagnostics", []),\n'
        new_lj = '            tashdid_source_info=data.get("tashdid_source_info", {}),\n' + old_lj
        assert old_lj in text
        text = text.replace(old_lj, new_lj, 1)

        old_cload = "            col_obj = ColumnData(**v)\n"
        new_cload = "            col_obj = ColumnData(**{ck_f: cv_f for ck_f, cv_f in v.items() if ck_f in ColumnData.__dataclass_fields__})\n"
        assert old_cload in text
        text = text.replace(old_cload, new_cload, 1)
        notes.append("added tashdid_source_info & backward-safe ColumnData loading")

    return text, notes


def _patch_extractors(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    old_td = (
        '            is_tashdid = any(k in up_cb for k in ("TASH", "OMEGA", "OM_", "AMP", "OVER")) or (\n'
        '                max(max_fx, max_fy) >= 1.7\n'
        '            )\n'
    )
    new_td = (
        '            is_tashdid = (\n'
        '                bool(re.search(r"(^|[^A-Z])(TASH|TASHDID|OMEGA|OM0|OM_|AMP|AMPL|OVER|OVS|EMH|E_MH)([^A-Z]|$|\\d)", up_cb))\n'
        '                or max(max_fx, max_fy) >= 1.7\n'
        '            )\n'
    )
    if 'bool(re.search(r"(^|[^A-Z])(TASH|TASHDID|OMEGA' not in text:
        assert old_td in text, "is_tashdid anchor not found in core/extractors.py"
        text = text.replace(old_td, new_td, 1)
        notes.append("fixed ENVDAMP false-positive in auto_map_loads using strict word-boundary regex")

    old_sig = (
        "        extract_forces: bool = True,\n"
        "        tashdid_edb_path: Optional[str] = None,\n"
        "    ) -> StructuralModelSnapshot:\n"
    )
    new_sig = (
        "        extract_forces: bool = True,\n"
        "        tashdid_edb_path: Optional[str] = None,\n"
        "        tashdid_source_mode: Optional[str] = None,\n"
        "        tashdid_pid: int = 0,\n"
        "    ) -> StructuralModelSnapshot:\n"
    )
    if "tashdid_source_mode: Optional[str] = None," not in text:
        assert old_sig in text
        text = text.replace(old_sig, new_sig, 1)

        old_call = (
            "            # پشتیبانی اختیاری از فایل تشدید جداگانه (در صورت انتخاب کاربر)\n"
            "            t_path = tashdid_edb_path or (\n"
            "                self.config.design.tashdid_edb_path\n"
            '                if self.config.design.tashdid_source_mode == "SEPARATE_EDB"\n'
            '                else ""\n'
            "            )\n"
            "            if t_path:\n"
            "                self.extract_tashdid_from_separate_edb(snap, t_path)\n"
        )
        new_call = (
            "            # پشتیبانی از ۳ منبع تشدیدیافته (پنجره دوم باز ETABS / فایل edb جداگانه / ترکیب داخل همین مدل)\n"
            '            t_mode = str(tashdid_source_mode or self.config.design.tashdid_source_mode or "SAME_MODEL_COMBO").upper()\n'
            "            t_pid = int(tashdid_pid or getattr(self.config.design, \"tashdid_pid\", 0) or 0)\n"
            '            t_path = tashdid_edb_path or (self.config.design.tashdid_edb_path if t_mode == "SEPARATE_EDB" else "")\n'
            '            if t_mode == "ACTIVE_INSTANCE" and t_pid > 0:\n'
            "                if t_pid == int(getattr(self.client, \"connected_pid\", 0) or 0):\n"
            "                    self.diag.warn(\"Extractor.Tashdid\", \"SamePID\", \"پنجره اصلی و تشدید یکسان انتخاب شده بودند؛ از ترکیب‌های همین مدل استفاده شد.\")\n"
            "                else:\n"
            "                    self.extract_tashdid_from_active_instance(snap, t_pid)\n"
            '            elif t_mode == "SEPARATE_EDB" and t_path:\n'
            "                self.extract_tashdid_from_separate_edb(snap, t_path)\n"
        )
        assert old_call in text
        text = text.replace(old_call, new_call, 1)
        notes.append("wired ACTIVE_INSTANCE & SEPARATE_EDB tashdid modes in extract_full_snapshot")

    if "def _detect_base_column_names(" not in text:
        pat_full = re.compile(
            r"    def _populate_tashdid_envelopes\(self.*?    def extract_tashdid_from_separate_edb\(self.*?(?=\n    def |\Z)",
            re.S,
        )
        m = pat_full.search(text)
        assert m, "tashdid methods block not found in core/extractors.py"
        text = text[: m.start()] + TASHDID_BLOCK_NEW.rstrip("\n") + "\n" + text[m.end() :]
        notes.append("upgraded tashdid extractor to signed comp/tens + full base column records + active PID")

    return text, notes


def _patch_scwb(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    old_b = '    pu_bot = col_bot.pu_tashdid_x["mid"] if global_dir == "X" else col_bot.pu_tashdid_y["mid"]\n'
    new_b = '    pu_bot = col_bot.get_scwb_pu(global_dir, "mid")\n'
    old_t = '        pu_top = col_top.pu_tashdid_x["mid"] if global_dir == "X" else col_top.pu_tashdid_y["mid"]\n'
    new_t = '        pu_top = col_top.get_scwb_pu(global_dir, "mid")\n'
    if old_b in text:
        text = text.replace(old_b, new_b, 1)
        notes.append("switched col_bot Pu to signed compression get_scwb_pu")
    if old_t in text:
        text = text.replace(old_t, new_t, 1)
        notes.append("switched col_top Pu to signed compression get_scwb_pu")
    return text, notes


def _patch_panel_zone(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    old_p = '        pu_col = col_bot.pu_tashdid_x["end"] if global_dir == "X" else col_bot.pu_tashdid_y["end"]\n'
    new_p = '        pu_col = col_bot.get_scwb_pu(global_dir, "end")\n'
    if old_p in text:
        text = text.replace(old_p, new_p, 1)
        notes.append("switched panel_zone col Pu to signed compression get_scwb_pu")
    return text, notes


def _patch_backend_api(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    if '"tashdid_records_total":' not in text:
        old_sum = '            "stories": stories,\n        }\n'
        new_sum = (
            '            "stories": stories,\n'
            '            "base_columns_total": sum(1 for c in s.columns.values() if getattr(c, "is_base_column", False)),\n'
            '            "tashdid_records_total": sum(len(getattr(c, "tashdid_base_records", []) or []) for c in s.columns.values()),\n'
            '            "tashdid_source_info": dict(getattr(s, "tashdid_source_info", None) or {}),\n'
            '        }\n'
        )
        assert old_sum in text
        text = text.replace(old_sum, new_sum, 1)
        notes.append("exposed base_columns_total & tashdid_source_info in snapshot summary")

    if "def list_open_etabs_instances(" not in text:
        old_conn = (
            "    def connect_etabs_and_inspect(self) -> Dict[str, Any]:\n"
            "        try:\n"
            "            with _ComContext():\n"
            "                cl = EtabsClient()\n"
            "                fname = cl.connect_active(enforce_kn_m=True)\n"
        )
        new_conn = (
            BACKEND_MULTI_METHODS
            + "    def connect_etabs_and_inspect(self, target_pid: Optional[int] = None) -> Dict[str, Any]:\n"
            + "        try:\n"
            + "            with _ComContext():\n"
            + "                open_insts = EtabsClient.list_open_etabs_instances()\n"
            + "                cl = EtabsClient()\n"
            + "                pid_use = int(target_pid or 0)\n"
            + "                fname = cl.connect_active(enforce_kn_m=True, target_pid=pid_use if pid_use > 0 else None)\n"
        )
        assert old_conn in text, "connect_etabs_and_inspect anchor not found"
        text = text.replace(old_conn, new_conn, 1)

        old_ei = (
            '                "locked": locked,\n'
            '            }\n'
            '            self._available_patterns = patterns\n'
        )
        new_ei = (
            '                "locked": locked,\n'
            '                "pid": int(getattr(cl, "connected_pid", 0) or 0),\n'
            '            }\n'
            '            self.config.design.primary_etabs_pid = int(self._etabs_info["pid"])\n'
            '            self._available_patterns = patterns\n'
        )
        assert old_ei in text
        text = text.replace(old_ei, new_ei, 1)

        old_ret_c = (
            '            return _ok({\n'
            '                "etabs_info": self._etabs_info,\n'
            '                "loads_payload": self._build_loads_payload(),\n'
            '            })\n'
        )
        new_ret_c = (
            '            return _ok({\n'
            '                "etabs_info": self._etabs_info,\n'
            '                "open_instances": open_insts,\n'
            '                "loads_payload": self._build_loads_payload(),\n'
            '            })\n'
        )
        assert old_ret_c in text
        text = text.replace(old_ret_c, new_ret_c, 1)
        notes.append("added list_open_etabs_instances, import_tashdid_into_loaded_snapshot & PID attach")

    if '"tashdid_pid":' not in text:
        old_lp = (
            '            "tashdid_mode": self.config.design.tashdid_source_mode,\n'
            '            "tashdid_edb_path": self.config.design.tashdid_edb_path,\n'
        )
        new_lp = (
            old_lp
            + '            "tashdid_pid": int(getattr(self.config.design, "tashdid_pid", 0) or 0),\n'
            + '            "primary_etabs_pid": int(getattr(self.config.design, "primary_etabs_pid", 0) or 0),\n'
        )
        assert old_lp in text
        text = text.replace(old_lp, new_lp, 1)

    if 'self.config.design.tashdid_pid = int(' not in text:
        old_slm = (
            '            self.config.design.tashdid_source_mode = str(payload.get("tashdid_mode", "SAME_MODEL_COMBO"))\n'
            '            self.config.design.tashdid_edb_path = str(payload.get("tashdid_edb_path", "")).strip()\n'
        )
        new_slm = (
            old_slm
            + '            self.config.design.tashdid_pid = int(payload.get("tashdid_pid", 0) or 0)\n'
            + '            if payload.get("primary_etabs_pid") is not None:\n'
            + '                self.config.design.primary_etabs_pid = int(payload.get("primary_etabs_pid", 0) or 0)\n'
        )
        assert old_slm in text
        text = text.replace(old_slm, new_slm, 1)
        notes.append("persisted tashdid_pid & primary_etabs_pid in save_load_mapping")

    if "def extract_full_from_etabs(self, extract_forces: bool = True, primary_pid: Optional[int] = None)" not in text:
        old_ext = (
            "    def extract_full_from_etabs(self, extract_forces: bool = True) -> Dict[str, Any]:\n"
            "        try:\n"
            "            tash_path = (\n"
            "                self.config.design.tashdid_edb_path\n"
            '                if self.config.design.tashdid_source_mode == "SEPARATE_EDB"\n'
            "                and self.config.design.tashdid_edb_path\n"
            "                else None\n"
            "            )\n"
            "            with _ComContext():\n"
            "                cl = EtabsClient()\n"
            "                cl.connect_active(enforce_kn_m=True)\n"
            "                ext = ModelExtractor(cl, config=self.config)\n"
            "                use_auto = not bool(self._available_cases)\n"
            "                snap = ext.extract_full_snapshot(\n"
            "                    auto_map=use_auto,\n"
            "                    extract_forces=bool(extract_forces),\n"
            "                    tashdid_edb_path=tash_path,\n"
            "                )\n"
        )
        new_ext = (
            "    def extract_full_from_etabs(self, extract_forces: bool = True, primary_pid: Optional[int] = None) -> Dict[str, Any]:\n"
            "        try:\n"
            '            t_mode = str(self.config.design.tashdid_source_mode or "SAME_MODEL_COMBO").upper()\n'
            '            t_pid = int(getattr(self.config.design, "tashdid_pid", 0) or 0)\n'
            '            t_path = self.config.design.tashdid_edb_path if (t_mode == "SEPARATE_EDB" and self.config.design.tashdid_edb_path) else None\n'
            '            p_pid = int(primary_pid or getattr(self.config.design, "primary_etabs_pid", 0) or self._etabs_info.get("pid", 0) or 0)\n'
            '            if t_mode == "ACTIVE_INSTANCE" and t_pid > 0 and p_pid > 0 and t_pid == p_pid:\n'
            '                return _err("پنجره اصلی ETABS و پنجره تشدیدیافته نباید یکی باشند! لطفاً دو پنجره متفاوت انتخاب کنید.")\n'
            "            with _ComContext():\n"
            "                cl = EtabsClient()\n"
            "                cl.connect_active(enforce_kn_m=True, target_pid=p_pid if p_pid > 0 else None)\n"
            "                ext = ModelExtractor(cl, config=self.config)\n"
            "                use_auto = not bool(self._available_cases)\n"
            "                snap = ext.extract_full_snapshot(\n"
            "                    auto_map=use_auto,\n"
            "                    extract_forces=bool(extract_forces),\n"
            "                    tashdid_edb_path=t_path,\n"
            "                    tashdid_source_mode=t_mode,\n"
            "                    tashdid_pid=t_pid,\n"
            "                )\n"
        )
        assert old_ext in text, "extract_full_from_etabs anchor not found"
        text = text.replace(old_ext, new_ext, 1)
        notes.append("wired primary_pid, tashdid_source_mode & same-PID guard")

    return text, notes


def _patch_index_html(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    if 'id="selPrimaryEtabs"' not in text:
        old_bar = (
            '        <div class="card toolbar" style="justify-content:space-between;">\n'
            '          <label class="chk"><input type="checkbox" id="chkExtractForces" checked /> استخراج نیروهای داخلی اعضا (اگر مدل تحلیل نشده تیک را بردارید)</label>\n'
            '          <div id="etabsStatusTxt" style="color:var(--muted);font-size:12px;">منتظر اتصال به ETABS یا بارگذاری فایل JSON...</div>\n'
            '        </div>\n'
        )
        new_bar = (
            '        <div class="card toolbar" style="justify-content:space-between;flex-wrap:wrap;gap:8px;">\n'
            '          <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">\n'
            '            <label style="font-size:12px;color:#7dd3fc;">پنجره اصلی ETABS:</label>\n'
            '            <select id="selPrimaryEtabs" class="ltr" style="min-width:240px;max-width:340px;"><option value="0">تشخیص خودکار (Auto)</option></select>\n'
            '            <button class="btn btn-sm" onclick="App.refreshEtabsInstances()" title="شناسایی تمام پنجره‌های باز ETABS">🔄 لیست پنجره‌ها</button>\n'
            '            <label class="chk"><input type="checkbox" id="chkExtractForces" checked /> استخراج نیروها</label>\n'
            '          </div>\n'
            '          <div id="etabsStatusTxt" style="color:var(--muted);font-size:12px;">منتظر اتصال به ETABS یا بارگذاری فایل JSON...</div>\n'
            '        </div>\n'
        )
        assert old_bar in text, "Menu 1 status bar not found in ui_web/assets/index.html"
        text = text.replace(old_bar, new_bar, 1)
        notes.append("added #selPrimaryEtabs multi-instance selector & refresh button")

    if 'id="selTashdidMode"' not in text:
        old_t = (
            '              <label class="chk"><input type="checkbox" id="chkSepTash" /> خواندن Pu تشدید از فایل جداگانه:</label>\n'
            '              <input type="text" id="entTashPath" placeholder="مسیر tashdid.edb..." class="ltr" style="width:220px;" />\n'
            '              <button class="btn btn-sm" onclick="App.browseTashdid()">انتخاب فایل...</button>\n'
        )
        new_t = (
            '              <div class="field"><label>منبع تشدید (Ω0):</label>\n'
            '                <select id="selTashdidMode" onchange="App.onTashdidModeChange()" style="width:195px;">\n'
            '                  <option value="SAME_MODEL_COMBO">ترکیب‌بار داخل همین مدل</option>\n'
            '                  <option value="ACTIVE_INSTANCE">پنجره دوم باز ETABS (PID)</option>\n'
            '                  <option value="SEPARATE_EDB">فایل .edb جداگانه (مخفی)</option>\n'
            '                </select>\n'
            '              </div>\n'
            '              <select id="selTashdidEtabs" class="ltr" style="display:none;min-width:220px;max-width:300px;"><option value="0">-- انتخاب پنجره تشدید --</option></select>\n'
            '              <input type="text" id="entTashPath" placeholder="مسیر tashdid.edb..." class="ltr" style="display:none;width:210px;" />\n'
            '              <button class="btn btn-sm" id="btnBrowseTash" onclick="App.browseTashdid()" style="display:none;">انتخاب فایل...</button>\n'
            '              <button class="btn btn-sm btn-info" onclick="App.importTashdidOnly()" title="افزودن نیروهای علامت‌دار تشدید و رکوردهای پای ستون به Snapshot فعلی بدون استخراج مجدد کل مدل">📥 فقط آپدیت تشدید</button>\n'
            '              <span id="tashdidBadge" class="pill info" style="font-size:11px;">تشدید: نامشخص</span>\n'
        )
        assert old_t in text, "Tashdid bar not found in ui_web/assets/index.html"
        text = text.replace(old_t, new_t, 1)
        notes.append("replaced #chkSepTash with 3-mode Tashdid source selector + import button + status badge")

    return text, notes


def _patch_app_js(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    if "function refreshEtabsInstances(" not in text:
        anc = "  async function connectEtabs() {\n"
        assert anc in text
        text = text.replace(anc, MULTI_ETABS_JS + "\n" + anc, 1)
        notes.append("added multi-instance ETABS dropdown helpers & importTashdidOnly()")

    if "_updateTashdidBadge(summary);" not in text:
        old_us = "    state.planData = null;\n  }\n"
        new_us = "    _updateTashdidBadge(summary);\n    state.planData = null;\n  }\n"
        if old_us in text:
            text = text.replace(old_us, new_us, 1)

    old_alp = (
        "    $('chkSepTash').checked = lp.tashdid_mode === 'SEPARATE_EDB';\n"
        "    $('entTashPath').value = lp.tashdid_edb_path || '';\n"
    )
    new_alp = (
        "    if ($('selTashdidMode')) $('selTashdidMode').value = lp.tashdid_mode || 'SAME_MODEL_COMBO';\n"
        "    if ($('entTashPath')) $('entTashPath').value = lp.tashdid_edb_path || '';\n"
        "    if ($('selTashdidEtabs') && lp.tashdid_pid) $('selTashdidEtabs').value = String(lp.tashdid_pid);\n"
        "    if ($('selPrimaryEtabs') && lp.primary_etabs_pid) $('selPrimaryEtabs').value = String(lp.primary_etabs_pid);\n"
        "    onTashdidModeChange();\n"
    )
    if old_alp in text:
        text = text.replace(old_alp, new_alp, 1)
        notes.append("updated applyLoadsPayload for 3-mode Tashdid UI")

    old_ce = (
        "  async function connectEtabs() {\n"
        "    const d = await callApi('connect_etabs_and_inspect', [], 'در حال اتصال به ETABS و خواندن بارها...');\n"
        "    if (!d) return;\n"
        "    $('etabsStatusTxt').textContent = `متصل به ETABS ${d.etabs_info.version} | ${d.etabs_info.filename} (${d.etabs_info.locked ? 'تحلیل‌شده' : 'تحلیل‌نشده'})`;\n"
    )
    new_ce = (
        "  async function connectEtabs() {\n"
        "    const pPid = Number($('selPrimaryEtabs') ? $('selPrimaryEtabs').value : 0) || null;\n"
        "    const d = await callApi('connect_etabs_and_inspect', [pPid], 'در حال اتصال به ETABS و خواندن بارها...');\n"
        "    if (!d) return;\n"
        "    if (d.open_instances) _fillEtabsDropdowns(d.open_instances);\n"
        "    if ($('selPrimaryEtabs') && d.etabs_info.pid) $('selPrimaryEtabs').value = String(d.etabs_info.pid);\n"
        "    const pidTxt = d.etabs_info.pid ? `PID ${d.etabs_info.pid} | ` : '';\n"
        "    $('etabsStatusTxt').textContent = `متصل به ETABS ${d.etabs_info.version} | ${pidTxt}${d.etabs_info.filename} (${d.etabs_info.locked ? 'تحلیل‌شده' : 'تحلیل‌نشده'})`;\n"
    )
    if old_ce in text:
        text = text.replace(old_ce, new_ce, 1)

    old_slm = (
        "      tashdid_mode: $('chkSepTash').checked ? 'SEPARATE_EDB' : 'SAME_MODEL_COMBO',\n"
        "      tashdid_edb_path: $('entTashPath').value,\n"
    )
    new_slm = (
        "      tashdid_mode: $('selTashdidMode') ? $('selTashdidMode').value : 'SAME_MODEL_COMBO',\n"
        "      tashdid_edb_path: $('entTashPath') ? $('entTashPath').value : '',\n"
        "      tashdid_pid: Number($('selTashdidEtabs') ? $('selTashdidEtabs').value : 0) || 0,\n"
        "      primary_etabs_pid: Number($('selPrimaryEtabs') ? $('selPrimaryEtabs').value : 0) || 0,\n"
    )
    if old_slm in text:
        text = text.replace(old_slm, new_slm, 1)

    old_bt = "    if (d && d.path) { $('entTashPath').value = d.path; $('chkSepTash').checked = true; }\n"
    new_bt = "    if (d && d.path) { $('entTashPath').value = d.path; if ($('selTashdidMode')) $('selTashdidMode').value = 'SEPARATE_EDB'; onTashdidModeChange(); }\n"
    if old_bt in text:
        text = text.replace(old_bt, new_bt, 1)

    old_ex = "    const d = await callApi('extract_full_from_etabs', [$('chkExtractForces').checked], 'در حال استخراج کامل مدل از ETABS...');\n"
    new_ex = (
        "    const pPid = Number($('selPrimaryEtabs') ? $('selPrimaryEtabs').value : 0) || null;\n"
        "    const d = await callApi('extract_full_from_etabs', [$('chkExtractForces').checked, pPid], 'در حال استخراج کامل مدل از ETABS...');\n"
    )
    if old_ex in text:
        text = text.replace(old_ex, new_ex, 1)
        notes.append("wired PID selection across connectEtabs, saveLoadMapping, browseTashdid & extractEtabs")

    if "refreshEtabsInstances," not in text.split("return {")[-1]:
        text = text.replace(
            "connectEtabs, saveLoadMapping, browseTashdid, extractEtabs, loadSnapshot, saveSnapshot,",
            "connectEtabs, refreshEtabsInstances, onTashdidModeChange, importTashdidOnly, saveLoadMapping, browseTashdid, extractEtabs, loadSnapshot, saveSnapshot,",
            1,
        )
        notes.append("exported new Menu 1 ETABS multi-instance methods on window.App")

    if "refreshEtabsInstances(true);" not in text:
        old_boot = "    setInterval(pollLogs, 700);\n"
        new_boot = "    refreshEtabsInstances(true);\n    setInterval(pollLogs, 700);\n"
        if old_boot in text:
            text = text.replace(old_boot, new_boot, 1)

    return text, notes


def main() -> None:
    print("=" * 94)
    print("زیرگام ۱-۱: هندل چند پنجره باز ETABS (PID) + اصلاح ENVDAMP + نیروهای علامت‌دار تشدید و پای ستون")
    print("=" * 94)
    _patch_file("config/project_config.py", _patch_project_config, check_py=True)
    _patch_file("core/etabs_client.py", _patch_etabs_client, check_py=True)
    _patch_file("core/models.py", _patch_models, check_py=True)
    _patch_file("core/extractors.py", _patch_extractors, check_py=True)
    _patch_file("design/scwb.py", _patch_scwb, check_py=True)
    _patch_file("design/panel_zone.py", _patch_panel_zone, check_py=True)
    _patch_file("ui_web/backend_api.py", _patch_backend_api, check_py=True)
    _patch_file("ui_web/assets/index.html", _patch_index_html, check_py=False)
    _patch_file("ui_web/assets/app.js", _patch_app_js, check_py=False)
    print("=" * 94)
    print("✔ زیرگام ۱-۱ با موفقیت نصب شد! حالا 'python main.py' را اجرا کن:")
    print("  • منوی ۱: انتخاب پنجره اصلی ETABS از روی PID + نام فایل .edb")
    print("  • تب ترکیب‌بارها: انتخاب منبع تشدید (همین مدل / پنجره دوم باز / فایل .edb جداگانه)")
    print("  • دکمه «📥 فقط آپدیت تشدید» برای اضافه کردن نیروهای تشدید به Snapshot فعلی بدون استخراج مجدد کل مدل!")


if __name__ == "__main__":
    main()
