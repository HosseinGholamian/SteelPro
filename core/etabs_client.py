# -*- coding: utf-8 -*-
"""
core/etabs_client.py
آداپتر مستقل از نسخه برای ارتباط با ETABS OAPI (سازگار با ETABS 19/20/21/22/23+)
"""

from __future__ import annotations

import os
import traceback
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from core.logger import EtabsAPIError, check_oapi_ret, get_diagnostics, get_logger
from core.models import ETABS_UNITS, PROP_TYPE_MAP, UNIT_KN_M_C, MaterialProps, StationForces


# نگاشت کد نوع Load Pattern در ETABS OAPI (مستقل از comtypes.gen)
LOAD_PATTERN_TYPE_MAP: Dict[int, str] = {
    1: "Dead",
    2: "SuperDead",
    3: "Live",
    4: "ReduceLive",
    5: "Quake",
    6: "Wind",
    7: "Snow",
    8: "Other",
    11: "RoofLive",
    12: "Notional",
    37: "QuakeDrift",
}


class EtabsClient:
    """
    رابط واحد ارتباط با ETABS.
    تمامی کدهای برنامه فقط با این کلاس کار می‌کنند تا تغییر نسخه ETABS
    باعث شکستن بقیه بخش‌های نرم‌افزار نشود.
    """

    def __init__(self) -> None:
        self.log = get_logger("EtabsClient")
        self.diag = get_diagnostics()
        self.etabs_object: Any = None
        self.sap_model: Any = None
        self.version_str: str = ""
        self.version_num: float = 0.0
        self.owns_instance: bool = False  # اگر خودمان نمونه جدید باز کرده باشیم True است
        self.connected_pid: int = 0

        # کش‌های سبک برای جلوگیری از فراخوانی‌های تکراری COM
        self._bulk_section_cache: Optional[Dict[str, Dict[str, Any]]] = None
        self._selected_output_key: Optional[Tuple[str, str]] = None

    @property
    def is_connected(self) -> bool:
        return self.sap_model is not None

    # ==========================================================================
    # اتصال به ETABS باز یا باز کردن فایل جدید (مثلاً مدل تشدید)
    # ==========================================================================
    @staticmethod
    def _create_etabs_helper() -> Any:
        import comtypes.client

        last_err: Optional[Exception] = None
        for prog_id in ("ETABSv1.Helper", "ETABSv2.Helper"):
            try:
                helper = comtypes.client.CreateObject(prog_id)
                try:
                    import comtypes.gen
                    gen_mod = getattr(comtypes.gen, prog_id.split(".")[0], None)
                    if gen_mod is not None and hasattr(gen_mod, "cHelper"):
                        helper = helper.QueryInterface(gen_mod.cHelper)
                except Exception:
                    pass
                return helper
            except Exception as exc:
                last_err = exc
        raise EtabsAPIError(
            "ایجاد شیء ETABSv1.Helper ناموفق بود. مطمئن شوید ETABS نصب است و comtypes صحیح اجرا می‌شود.",
            context=f"_create_etabs_helper ({last_err})",
        )

    @staticmethod
    def _list_etabs_pids_windows() -> List[Tuple[int, str]]:
        """یافتن لیست تمام پروسه‌های باز ETABS.exe همراه با عنوان پنجره (فقط با کتابخانه‌های استاندارد پایتون)."""
        import csv
        import io
        import subprocess
        import sys

        found: Dict[int, str] = {}
        if sys.platform != "win32":
            return []

        # روش ۱: Windows EnumWindows + QueryFullProcessImageNameW (دقیق، بدون برش عنوان پنجره فارسی/انگلیسی)
        try:
            import ctypes
            from ctypes import wintypes

            user32 = ctypes.windll.user32
            kernel32 = ctypes.windll.kernel32
            PROCESS_QUERY_LIMITED_INFORMATION = 0x1000

            enum_proc = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)

            def _cb(hwnd, _lparam):
                if not user32.IsWindowVisible(hwnd):
                    return True
                pid = wintypes.DWORD()
                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                p_val = int(pid.value)
                if p_val <= 0:
                    return True
                h_proc = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, p_val)
                if not h_proc:
                    return True
                try:
                    buf = ctypes.create_unicode_buffer(1024)
                    sz = wintypes.DWORD(len(buf))
                    if kernel32.QueryFullProcessImageNameW(h_proc, 0, buf, ctypes.byref(sz)):
                        exe_name = Path(buf.value).name.lower()
                        if exe_name == "etabs.exe":
                            t_len = user32.GetWindowTextLengthW(hwnd)
                            title = ""
                            if t_len > 0:
                                t_buf = ctypes.create_unicode_buffer(t_len + 2)
                                user32.GetWindowTextW(hwnd, t_buf, t_len + 1)
                                title = t_buf.value.strip()
                            prev = found.get(p_val, "")
                            if not prev or len(title) > len(prev):
                                found[p_val] = title
                finally:
                    kernel32.CloseHandle(h_proc)
                return True

            user32.EnumWindows(enum_proc(_cb), 0)
        except Exception:
            pass

        # روش ۲ (پشتیبان): tasklist استاندارد ویندوز برای یافتن هر ETABS.exe بدون پنجره قابل‌مشاهده
        try:
            res = subprocess.run(
                ["tasklist", "/FI", "IMAGENAME eq ETABS.exe", "/FO", "CSV", "/NH"],
                capture_output=True, text=True, timeout=5,
                creationflags=0x08000000,
            )
            for row in csv.reader(io.StringIO(res.stdout or "")):
                if len(row) >= 2 and "etabs.exe" in row[0].lower():
                    try:
                        p_int = int(row[1].strip())
                        found.setdefault(p_int, "")
                    except ValueError:
                        continue
        except Exception:
            pass

        return sorted(found.items(), key=lambda kv: kv[0])

    @classmethod
    def list_open_etabs_instances(cls) -> List[Dict[str, Any]]:
        """
        فهرست تمام پنجره‌های در حال اجرای ETABS با نام دقیق فایل .edb، PID، نسخه و وضعیت قفل تحلیل.
        از cHelper.GetObjectProcess (ETABS 20.2+) استفاده می‌کند و هیچ پنجره‌ای را نمی‌بندد.
        """
        pids = cls._list_etabs_pids_windows()
        items: List[Dict[str, Any]] = []
        helper = None
        if pids:
            try:
                helper = cls._create_etabs_helper()
            except Exception:
                helper = None

        for pid, win_title in pids:
            info: Dict[str, Any] = {
                "pid": int(pid),
                "filename": "",
                "full_path": "",
                "window_title": win_title or f"ETABS (PID {pid})",
                "version": "",
                "locked": False,
                "api_ready": False,
            }
            if helper is not None and hasattr(helper, "GetObjectProcess"):
                try:
                    obj = helper.GetObjectProcess("CSI.ETABS.API.ETABSObject", int(pid))
                    if obj is not None and getattr(obj, "SapModel", None) is not None:
                        sm = obj.SapModel
                        info["api_ready"] = True
                        try:
                            fp = str(sm.GetModelFilename() or "")
                            info["full_path"] = fp
                            info["filename"] = Path(fp).name if fp else "(مدل ذخیره‌نشده)"
                        except Exception:
                            info["filename"] = "(نامشخص)"
                        try:
                            info["locked"] = bool(sm.GetModelIsLocked())
                        except Exception:
                            pass
                        try:
                            vr = sm.GetVersion()
                            info["version"] = str(vr[0]) if isinstance(vr, (list, tuple)) else str(vr)
                        except Exception:
                            pass
                except Exception:
                    pass
            if not info["filename"]:
                info["filename"] = win_title or f"ETABS (PID {pid})"
            st_lbl = "تحلیل‌شده" if info["locked"] else ("باز" if info["api_ready"] else "فقط پنجره")
            info["display"] = f"PID {info['pid']} | {info['filename']} ({st_lbl})"
            items.append(info)

        # فال‌بک: اگر GetObjectProcess/EnumWindows موردی نیافت (ETABS قدیمی)، اتصال عادی GetObject تست شود
        if not items:
            try:
                cl_tmp = cls()
                fp = cl_tmp.connect_active(enforce_kn_m=False)
                locked = cl_tmp.is_model_locked()
                ver = cl_tmp.version_str
                cl_tmp.close(save=False)
                fn = Path(fp).name if fp else "(مدل فعال)"
                items.append({
                    "pid": 0,
                    "filename": fn,
                    "full_path": fp,
                    "window_title": fn,
                    "version": ver,
                    "locked": locked,
                    "api_ready": True,
                    "display": f"فعال (Auto) | {fn} ({'تحلیل‌شده' if locked else 'تحلیل‌نشده'})",
                })
            except Exception:
                pass
        return items

    def connect_to_pid(self, pid: int, enforce_kn_m: bool = True) -> str:
        """اتصال دقیق به یک پنجره خاص ETABS از طریق Process ID (بدون تداخل با سایر پنجره‌های باز!)."""
        target_pid = int(pid)
        if target_pid <= 0:
            return self.connect_active(enforce_kn_m=enforce_kn_m)

        helper = self._create_etabs_helper()
        if not hasattr(helper, "GetObjectProcess"):
            raise EtabsAPIError(
                "نسخه ETABS یا Interface فعلی از GetObjectProcess پشتیبانی نمی‌کند (نیازمند ETABS 20.2+).",
                context=f"connect_to_pid({target_pid})",
            )
        try:
            obj = helper.GetObjectProcess("CSI.ETABS.API.ETABSObject", target_pid)
        except Exception as exc:
            raise EtabsAPIError(
                f"اتصال به پنجره ETABS با PID={target_pid} ناموفق بود. مطمئن شوید پنجره باز است و سطح دسترسی Admin یکسان است.",
                context=f"connect_to_pid ({exc})",
            ) from exc

        if obj is None or getattr(obj, "SapModel", None) is None:
            raise EtabsAPIError(
                f"پنجره ETABS با PID={target_pid} پاسخگو نبود (ممکن است بسته شده یا هنوز در حال بارگذاری باشد).",
                context=f"connect_to_pid({target_pid})",
            )

        self.etabs_object = obj
        self.sap_model = obj.SapModel
        self.owns_instance = False
        self.connected_pid = target_pid
        self._bulk_section_cache = None
        self._selected_output_key = None

        self._detect_version()
        if enforce_kn_m:
            self.set_units(UNIT_KN_M_C)

        fname = self.get_model_filename()
        self.log.info(
            f"اتصال دقیق به PID={target_pid} برقرار شد | ETABS {self.version_str} | واحد: {self.get_units_name()} | فایل: {fname}"
        )
        return fname

    def connect_active(self, enforce_kn_m: bool = True, target_pid: Optional[int] = None) -> str:
        """اتصال مستقل از نسخه به پنجره در حال اجرای ETABS (پشتیبانی از انتخاب PID مشخص)."""
        if target_pid is not None and int(target_pid) > 0:
            return self.connect_to_pid(int(target_pid), enforce_kn_m=enforce_kn_m)
        try:
            import comtypes.client
        except ImportError as exc:
            raise EtabsAPIError(
                "کتابخانه comtypes نصب نیست. دستور 'pip install comtypes' را اجرا کنید."
            ) from exc

        last_err: Optional[Exception] = None
        self.etabs_object = None

        # روش ۱: استفاده از Helper (پشتیبانی از ETABSv1 و نسخه‌های آینده)
        for prog_id in ("ETABSv1.Helper", "ETABSv2.Helper"):
            try:
                helper = comtypes.client.CreateObject(prog_id)
                # اگر ماژول gen به‌صورت خودکار ساخته شده بود، QueryInterface انجام بده
                try:
                    import comtypes.gen
                    gen_mod = getattr(comtypes.gen, prog_id.split(".")[0], None)
                    if gen_mod is not None and hasattr(gen_mod, "cHelper"):
                        helper = helper.QueryInterface(gen_mod.cHelper)
                except Exception:
                    pass
                obj = helper.GetObject("CSI.ETABS.API.ETABSObject")
                if obj is not None:
                    self.etabs_object = obj
                    self.log.debug(f"اتصال از طریق {prog_id} موفق بود.")
                    break
            except Exception as exc:
                last_err = exc
                self.log.debug(f"تلاش اتصال با {prog_id} ناموفق بود: {exc}")

        # روش ۲: اتصال مستقیم از طریق Running Object Table (بدون وابستگی به Helper)
        if self.etabs_object is None:
            try:
                self.etabs_object = comtypes.client.GetActiveObject("CSI.ETABS.API.ETABSObject")
                self.log.debug("اتصال از طریق GetActiveObject موفق بود.")
            except Exception as exc:
                last_err = exc

        if self.etabs_object is None:
            raise EtabsAPIError(
                "امکان اتصال به ETABS وجود ندارد. مطمئن شوید ETABS باز است و هر دو با سطح دسترسی یکسان (Admin/Normal) اجرا شده‌اند.",
                context=f"connect_active ({last_err})",
            )

        self.sap_model = self.etabs_object.SapModel
        self.owns_instance = False
        self.connected_pid = 0
        self._bulk_section_cache = None
        self._selected_output_key = None

        self._detect_version()
        if enforce_kn_m:
            self.set_units(UNIT_KN_M_C)

        fname = self.get_model_filename()
        self.log.info(
            f"اتصال برقرار شد | ETABS {self.version_str} | واحد: {self.get_units_name()} | فایل: {fname}"
        )
        return fname

    def open_file_in_background(self, edb_path: str | Path, visible: bool = False) -> str:
        """
        باز کردن یک فایل .edb جداگانه (مثلاً فایل مدل تشدید یا دریفت) در یک نمونه جدید ETABS.
        """
        import comtypes.client

        p = Path(edb_path).resolve()
        if not p.exists():
            raise EtabsAPIError(f"فایل مدل یافت نشد: {p}", context="open_file_in_background")

        helper = comtypes.client.CreateObject("ETABSv1.Helper")
        try:
            import comtypes.gen
            gen_mod = getattr(comtypes.gen, "ETABSv1", None)
            if gen_mod is not None and hasattr(gen_mod, "cHelper"):
                helper = helper.QueryInterface(gen_mod.cHelper)
        except Exception:
            pass

        self.etabs_object = helper.CreateObjectProgID("CSI.ETABS.API.ETABSObject")
        ret_start = self.etabs_object.ApplicationStart()
        check_oapi_ret(ret_start, "ApplicationStart")

        self.sap_model = self.etabs_object.SapModel
        self.owns_instance = True
        if not visible:
            try:
                self.etabs_object.Hide()
            except Exception:
                pass

        ret_open = self.sap_model.File.OpenFile(str(p))
        check_oapi_ret(ret_open, f"OpenFile({p.name})")

        self._bulk_section_cache = None
        self._selected_output_key = None
        self._detect_version()
        self.set_units(UNIT_KN_M_C)
        self.log.info(f"فایل جداگانه باز شد: {p.name} (ETABS {self.version_str})")
        return str(p)

    def close(self, save: bool = False) -> None:
        """بستن ایمن نمونه ETABS (فقط اگر خود برنامه آن را باز کرده باشد)."""
        if self.owns_instance and self.etabs_object is not None:
            try:
                self.etabs_object.ApplicationExit(save)
                self.log.info("نمونه پس‌زمینه ETABS با موفقیت بسته شد.")
            except Exception as exc:
                self.log.warning(f"خطا هنگام بستن ETABS پس‌زمینه: {exc}")
        self.sap_model = None
        self.etabs_object = None
        self.owns_instance = False
        self._bulk_section_cache = None
        self._selected_output_key = None

    def _detect_version(self) -> None:
        try:
            res = self.sap_model.GetVersion()
            if isinstance(res, (tuple, list)):
                self.version_str = str(res[0])
                if len(res) >= 2 and isinstance(res[1], (int, float)):
                    self.version_num = float(res[1])
            else:
                self.version_str = str(res)
            if self.version_num == 0.0 and self.version_str:
                parts = self.version_str.split(".")
                if parts and parts[0].isdigit():
                    self.version_num = float(parts[0])
        except Exception as exc:
            self.version_str = "Unknown"
            self.log.debug(f"تشخیص نسخه ناموفق: {exc}")

    # ==========================================================================
    # واحدها، فایل و وضعیت مدل
    # ==========================================================================
    def set_units(self, unit_code: int = UNIT_KN_M_C) -> None:
        # جلوگیری از ثبت نقطه Undo اضافی در ETABS وقتی واحد مدل از قبل kN-m است
        try:
            if int(self.sap_model.GetPresentUnits()) == int(unit_code):
                return
        except Exception:
            pass
        ret = self.sap_model.SetPresentUnits(int(unit_code))
        check_oapi_ret(ret, f"SetPresentUnits({unit_code})")

    def get_units_name(self) -> str:
        code = int(self.sap_model.GetPresentUnits())
        return ETABS_UNITS.get(code, f"Unknown({code})")

    def get_model_filename(self) -> str:
        try:
            return str(self.sap_model.GetModelFilename())
        except Exception:
            return ""

    def is_model_locked(self) -> bool:
        try:
            return bool(self.sap_model.GetModelIsLocked())
        except Exception:
            return False

    def set_model_locked(self, locked: bool) -> None:
        ret = self.sap_model.SetModelIsLocked(bool(locked))
        check_oapi_ret(ret, f"SetModelIsLocked({locked})", raise_on_error=False)

    def run_analysis(self) -> bool:
        ret = self.sap_model.Analyze.RunAnalysis()
        return check_oapi_ret(ret, "Analyze.RunAnalysis", raise_on_error=False)

    # ==========================================================================
    # خواندن Load Patterns / Cases / Combos
    # ==========================================================================
    def get_load_patterns(self) -> Dict[str, str]:
        """برگشت دیکشنری {نام_بار: نوع_بار} از مدل ETABS."""
        out: Dict[str, str] = {}
        try:
            res = self.sap_model.LoadPatterns.GetNameList()
            names = list(res[1]) if (len(res) >= 2 and res[1]) else []
            for name in names:
                try:
                    t_res = self.sap_model.LoadPatterns.GetLoadType(name)
                    t_code = int(t_res[0]) if isinstance(t_res, (tuple, list)) else int(t_res)
                    out[str(name)] = LOAD_PATTERN_TYPE_MAP.get(t_code, f"Type_{t_code}")
                except Exception:
                    out[str(name)] = "Unknown"
        except Exception as exc:
            self.diag.error("EtabsClient", "LoadPatterns", f"خطا در خواندن Load Patterns: {exc}")
        return out

    def get_load_cases(self) -> List[str]:
        try:
            res = self.sap_model.LoadCases.GetNameList()
            return [str(x) for x in res[1]] if (len(res) >= 2 and res[1]) else []
        except Exception as exc:
            self.diag.error("EtabsClient", "LoadCases", f"خطا در خواندن Load Cases: {exc}")
            return []

    def get_load_combos(self) -> List[str]:
        try:
            res = self.sap_model.RespCombo.GetNameList()
            return [str(x) for x in res[1]] if (len(res) >= 2 and res[1]) else []
        except Exception as exc:
            self.diag.error("EtabsClient", "LoadCombos", f"خطا در خواندن Load Combos: {exc}")
            return []

    def get_combo_items(self, combo_name: str) -> List[Tuple[str, str, float]]:
        """
        برگشت لیست اعضای یک ترکیب بار: [(kind, case_or_combo_name, scale_factor), ...]
        kind برابر 'Case' یا 'Combo' است.
        """
        items: List[Tuple[str, str, float]] = []
        try:
            res = self.sap_model.RespCombo.GetCaseList(combo_name)
            # خروجی OAPI: (NumberItems, CNameType, CName, SF, ret)
            if len(res) >= 5 and res[0] > 0:
                c_types, c_names, sfs = res[1], res[2], res[3]
                for ct, cn, sf in zip(c_types, c_names, sfs):
                    kind = "Combo" if int(ct) == 1 else "Case"
                    items.append((kind, str(cn), float(sf)))
        except Exception as exc:
            self.log.debug(f"خطا در خواندن اعضای ترکیب '{combo_name}': {exc}")
        return items

    # ==========================================================================
    # مصالح و مقاطع (مستقل از نسخه + کش تجمیعی)
    # ==========================================================================
    def get_steel_material(self, mat_name: str) -> MaterialProps:
        """خواندن خودکار Fy, Fu, EFy, EFu, E, nu برای مصالح فولادی."""
        fy, fu, efy, efu = 240_000.0, 370_000.0, 276_000.0, 425_500.0
        e_mod, nu = 200_000_000.0, 0.30
        src = "OAPI"

        # خواندن E و nu از خواص همسانگرد
        try:
            iso = self.sap_model.PropMaterial.GetMPIsotropic(mat_name)
            if iso[-1] == 0 and float(iso[0]) > 0:
                e_mod = float(iso[0])
                nu = float(iso[1])
        except Exception as exc:
            self.log.debug(f"GetMPIsotropic برای '{mat_name}' ناموفق: {exc}")

        # خواندن Fy, Fu, EFy, EFu (پشتیبانی از GetOSteel_1 و GetOSteel)
        got_steel = False
        for method_name in ("GetOSteel_1", "GetOSteel"):
            fn = getattr(self.sap_model.PropMaterial, method_name, None)
            if fn is None:
                continue
            try:
                res = fn(mat_name)
                if res[-1] == 0 and float(res[0]) > 0:
                    fy = float(res[0])
                    fu = float(res[1])
                    efy = float(res[2]) if len(res) > 2 and float(res[2]) > 0 else fy * 1.15
                    efu = float(res[3]) if len(res) > 3 and float(res[3]) > 0 else fu * 1.15
                    got_steel = True
                    break
            except Exception as exc:
                self.log.debug(f"{method_name} برای '{mat_name}' ناموفق: {exc}")

        if not got_steel:
            src = "DEFAULT"
            self.diag.warn(
                "EtabsClient.Material",
                mat_name,
                "خواص فولادی از OAPI خوانده نشد؛ مقادیر پیش‌فرض ST37 (Fy=240, Fu=370 MPa) لحاظ شد.",
                hint="بررسی کنید مصالح عضو در ETABS از نوع Steel تعریف شده باشد.",
            )

        return MaterialProps(
            name=mat_name, fy=fy, fu=fu, efy=efy, efu=efu, e=e_mod, nu=nu, source=src
        )

    def get_frame_section_type_code(self, section_name: str) -> int:
        """برگشت کد نوع مقطع (سازگار با امضاهای تک‌ورودی و دوورودی نسخه‌های مختلف)."""
        try:
            res = self.sap_model.PropFrame.GetTypeOAPI(section_name)
            if isinstance(res, (tuple, list)):
                return int(res[0]) if res[-1] == 0 else 0
            return int(res)
        except Exception:
            try:
                res = self.sap_model.PropFrame.GetTypeOAPI(section_name, 0)
                return int(res[0]) if res[-1] == 0 else 0
            except Exception as exc:
                self.log.debug(f"GetTypeOAPI برای '{section_name}' ناموفق: {exc}")
                return 0

    def get_bulk_frame_properties(self) -> Dict[str, Dict[str, Any]]:
        """
        خواندن یکجای ابعاد پایه تمام مقاطع فریم با GetAllFrameProperties_2 (بسیار سریع).
        """
        if self._bulk_section_cache is not None:
            return self._bulk_section_cache

        cache: Dict[str, Dict[str, Any]] = {}
        for mname in ("GetAllFrameProperties_2", "GetAllFrameProperties"):
            fn = getattr(self.sap_model.PropFrame, mname, None)
            if fn is None:
                continue
            try:
                res = fn()
                # GetAllFrameProperties_2:
                # (NumberNames, MyName, PropType, t3, t2, tf, tw, t2b, tfb, Area, ret)
                if res[-1] == 0 and res[0] > 0:
                    n = int(res[0])
                    names, ptypes = res[1], res[2]
                    t3s, t2s, tfs, tws = res[3], res[4], res[5], res[6]
                    t2bs = res[7] if len(res) > 8 else t2s
                    tfbs = res[8] if len(res) > 9 else tfs
                    for i in range(n):
                        cache[str(names[i])] = {
                            "prop_type": int(ptypes[i]),
                            "d": float(t3s[i]),
                            "bf": float(t2s[i]),
                            "tf": float(tfs[i]),
                            "tw": float(tws[i]),
                            "bf_bot": float(t2bs[i]),
                            "tf_bot": float(tfbs[i]),
                        }
                    break
            except Exception as exc:
                self.log.debug(f"{mname} ناموفق: {exc}")

        self._bulk_section_cache = cache
        return cache

    def get_database_table(self, table_key: str) -> Tuple[List[str], List[Dict[str, str]]]:
        """
        خواندن امن یک جدول از DatabaseTables در ETABS (کاربردی برای مقاطع Section Designer و غیره).
        """
        try:
            res = self.sap_model.DatabaseTables.GetTableForDisplayArray(table_key, [], "All", 0, [], 0, [])
            # خروجی: (FieldKeyList, TableVersion, FieldsKeysIncluded, NumberRecords, TableData, ret)
            if res[-1] != 0:
                return [], []
            fields = list(res[2]) if res[2] else []
            n_rec = int(res[3])
            flat = list(res[4]) if res[4] else []
            ncols = len(fields)
            if n_rec <= 0 or ncols <= 0 or len(flat) < n_rec * ncols:
                return fields, []
            rows: List[Dict[str, str]] = []
            for r in range(n_rec):
                chunk = flat[r * ncols : (r + 1) * ncols]
                rows.append({fields[c]: str(chunk[c]) for c in range(ncols)})
            return fields, rows
        except Exception as exc:
            self.log.debug(f"خواندن جدول '{table_key}' ناموفق: {exc}")
            return [], []

    # ==========================================================================
    # استخراج اعضا، گره‌ها و نیروهای داخلی (با بهینه‌سازی انتخاب کیس)
    # ==========================================================================
    def get_all_frame_names(self) -> List[str]:
        res = self.sap_model.FrameObj.GetNameList()
        check_oapi_ret(res, "FrameObj.GetNameList")
        return [str(x) for x in res[1]] if res[1] else []

    def get_frame_label_story(self, frame_name: str) -> Tuple[str, str]:
        res = self.sap_model.FrameObj.GetLabelFromName(frame_name)
        check_oapi_ret(res, f"GetLabelFromName({frame_name})")
        return str(res[0]), str(res[1])

    def get_frame_section_name(self, frame_name: str) -> Tuple[str, str]:
        res = self.sap_model.FrameObj.GetSection(frame_name)
        check_oapi_ret(res, f"GetSection({frame_name})")
        return str(res[0]), str(res[1])

    def get_frame_points_and_coords(
        self, frame_name: str
    ) -> Tuple[str, str, Tuple[float, float, float], Tuple[float, float, float]]:
        pt_i, pt_j, ret = self.sap_model.FrameObj.GetPoints(frame_name)
        check_oapi_ret(ret, f"GetPoints({frame_name})")
        xi, yi, zi, ret_i = self.sap_model.PointObj.GetCoordCartesian(pt_i)
        xj, yj, zj, ret_j = self.sap_model.PointObj.GetCoordCartesian(pt_j)
        check_oapi_ret(ret_i, f"GetCoordCartesian({pt_i})")
        check_oapi_ret(ret_j, f"GetCoordCartesian({pt_j})")
        return str(pt_i), str(pt_j), (float(xi), float(yi), float(zi)), (float(xj), float(yj), float(zj))

    def get_frame_end_offsets(self, frame_name: str) -> Tuple[float, float]:
        try:
            res = self.sap_model.FrameObj.GetEndLengthOffset(frame_name)
            # خروجی در ETABS OAPI: (AutoOffset, Length1, Length2, RZ, ret)
            if res[-1] == 0:
                return float(res[1]), float(res[2])
        except Exception as exc:
            self.log.debug(f"GetEndLengthOffset({frame_name}) ناموفق: {exc}")
        return 0.0, 0.0

    def get_frame_releases(self, frame_name: str) -> Tuple[Tuple[bool, ...], Tuple[bool, ...]]:
        try:
            res = self.sap_model.FrameObj.GetReleases(frame_name)
            if res[-1] == 0:
                return tuple(bool(x) for x in res[0]), tuple(bool(x) for x in res[1])
        except Exception as exc:
            self.log.debug(f"GetReleases({frame_name}) ناموفق: {exc}")
        return (False,) * 6, (False,) * 6

    def get_frame_local_angle(self, frame_name: str) -> float:
        try:
            res = self.sap_model.FrameObj.GetLocalAxes(frame_name)
            if res[-1] == 0:
                return float(res[0])
        except Exception:
            pass
        return 0.0

    def select_output_case_or_combo(self, name: str, is_combo: bool = False) -> bool:
        """انتخاب کیس یا ترکیب‌بار برای خواندن نتایج (با کش برای جلوگیری از تکرار بی‌مورد)."""
        key = ("COMBO" if is_combo else "CASE", name)
        if self._selected_output_key == key:
            return True

        ret_d = self.sap_model.Results.Setup.DeselectAllCasesAndCombosForOutput()
        if ret_d != 0:
            self._selected_output_key = None
            return False

        if is_combo:
            ret_s = self.sap_model.Results.Setup.SetComboSelectedForOutput(name)
        else:
            ret_s = self.sap_model.Results.Setup.SetCaseSelectedForOutput(name)

        if ret_s == 0:
            self._selected_output_key = key
            return True
        self._selected_output_key = None
        return False

    def get_frame_forces(self, frame_name: str, case_or_combo: str, is_combo: bool = False) -> Optional[StationForces]:
        """استخراج تمام نیروهای ایستگاهی یک فریم تحت کیس یا ترکیب‌بار مشخص."""
        if not self.select_output_case_or_combo(case_or_combo, is_combo=is_combo):
            return None

        try:
            res = self.sap_model.Results.FrameForce(frame_name, 0)
            # (NumberResults, Obj, ObjSta, Elm, ElmSta, LoadCase, StepType, StepNum, P, V2, V3, T, M2, M3, ret)
            if res[-1] != 0 or int(res[0]) <= 0:
                return None
            return StationForces(
                stations=[float(x) for x in res[2]],
                step_types=[str(x) for x in res[6]],
                p=[float(x) for x in res[8]],
                v2=[float(x) for x in res[9]],
                v3=[float(x) for x in res[10]],
                t=[float(x) for x in res[11]],
                m2=[float(x) for x in res[12]],
                m3=[float(x) for x in res[13]],
            )
        except Exception as exc:
            self.log.debug(f"FrameForce({frame_name}, {case_or_combo}) ناموفق: {exc}")
            return None