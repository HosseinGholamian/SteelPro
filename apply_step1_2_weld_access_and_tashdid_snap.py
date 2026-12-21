# -*- coding: utf-8 -*-
"""apply_step1_2_weld_access_and_tashdid_snap.py — Step 1.2: Weld Access Holes (10-2-9-1-4 & 10-3-2-11-5) + Offline Dual-Snapshot Tashdid."""
from __future__ import annotations
import py_compile
from pathlib import Path
from typing import List, Tuple

WAH_DESIGN_FN = '\n\ndef design_weld_access_hole(\n    sec: SectionGeometry,\n    conn_type: str,\n    ductility: str = "SMF",\n) -> Dict[str, Any]:\n    """\n    طراحی و کنترل هندسه سوراخ دسترسی جوشکاری بال به ستون (Weld Access Hole) مطابق مبحث دهم ۱۴۰۱:\n      - اتصال RBS (بند ۱۰-۳-۷-۲-۱ (۶)): الزامات استاندارد بند ۱۰-۲-۹-۱-۴ و شکل ۱۰-۲-۹-۷\n          • l1 >= max(40 mm, 1.5*tw)\n          • max(20 mm, tw) <= h1 <= 50 mm\n          • R >= 10 mm\n      - اتصال TREE_SPLICE / WUF-W در SMF/IMF (بند ۱۰-۳-۲-۱۱-۵ و شکل ۱۰-۳-۲-۱ — دیتیل جایگزین لرزه\u200cای):\n          • l = 3*tbf ± 12 mm\n          • [max(tbf, 12) - 0.25*tbf] <= l2 <= [max(tbf, 12) + 0.5*tbf]\n          • max(0.75*tbf, 20) <= h2 <= tbf + 6 mm\n          • α <= 25° ، R >= 10 mm ، حداکثر ناهمواری سطح 13 میکرون\n      - اتصال BFP / WFP / END_PLATE: نیازی به سوراخ دسترسی ندارد.\n    """\n    ct = str(conn_type or "").upper().strip()\n    duc = str(ductility or "SMF").upper().strip()\n    if ct not in ("RBS", "TREE_SPLICE", "WUF-W", "WUF_W"):\n        return {\n            "required": False,\n            "clause": "-",\n            "detail_fig": "-",\n            "l_mm": 0.0,\n            "l2_mm": 0.0,\n            "h_mm": 0.0,\n            "R_mm": 0.0,\n            "alpha_deg": 0.0,\n            "roughness_max_um": 0.0,\n            "grinding_required": False,\n            "heavy_section_gt40mm": False,\n            "is_builtup": False,\n            "is_ok": True,\n            "summary_text": "عدم نیاز به سوراخ دسترسی در این نوع اتصال",\n        }\n\n    d_mm = max(100.0, float(sec.d) * 1000.0)\n    tf_mm = max(6.0, float(sec.tf) * 1000.0)\n    tw_mm = max(4.0, float(sec.tw) * 1000.0)\n    h_clear = max(60.0, d_mm - 2.0 * tf_mm)\n    sec_up = str(getattr(sec, "name", "") or "").upper().strip()\n    is_builtup = (str(getattr(sec, "shape_family", "")).upper() == "BUILTUP_I") or sec_up.startswith(("PG", "PLG", "J"))\n    heavy_gt40 = (tf_mm > 40.0 + 1e-6) or (tw_mm > 40.0 + 1e-6)\n\n    if ct in ("TREE_SPLICE", "WUF-W", "WUF_W") and duc in ("SMF", "IMF"):\n        # دیتیل جایگزین لرزه\u200cای (بند ۱۰-۳-۲-۱۱-۵ و شکل ۱۰-۳-۲-۱)\n        l_min = max(40.0, 3.0 * tf_mm - 12.0)\n        l_max = max(l_min + 5.0, 3.0 * tf_mm + 12.0)\n        base_l2 = max(tf_mm, 12.0)\n        l2_min = max(9.0, base_l2 - 0.25 * tf_mm)\n        l2_max = base_l2 + 0.50 * tf_mm\n        h2_min = max(0.75 * tf_mm, 20.0)\n        h2_max = max(h2_min, tf_mm + 6.0)\n\n        h2_mm = round(min(h2_max, max(h2_min, 0.85 * tf_mm)), 1)\n        h2_mm = min(h2_mm, max(20.0, round(0.32 * h_clear, 1)))\n        r_mm = 12.0 if h2_mm >= 32.0 else 10.0\n\n        l2_mm = round(min(l2_max, max(l2_min, base_l2)), 1)\n        l_nom = math.ceil((3.0 * tf_mm) / 5.0) * 5.0\n        l_mm = round(max(l_min, min(l_max, l_nom)), 1)\n\n        # کنترل زاویه شیب α <= 25° از سطح داخلی بال تا قوس\n        def _calc_alpha(l_v: float, l2_v: float, h_v: float, r_v: float) -> float:\n            run_v = max(8.0, l_v - l2_v - r_v)\n            rise_v = max(1.0, h_v - r_v)\n            return math.degrees(math.atan2(rise_v, run_v))\n\n        alpha_deg = _calc_alpha(l_mm, l2_mm, h2_mm, r_mm)\n        if alpha_deg > 25.0:\n            l_mm = round(l_max, 1)\n            alpha_deg = _calc_alpha(l_mm, l2_mm, h2_mm, r_mm)\n        if alpha_deg > 25.0:\n            l2_mm = round(l2_min, 1)\n            alpha_deg = _calc_alpha(l_mm, l2_mm, h2_mm, r_mm)\n        if alpha_deg > 25.0:\n            # حداقل طول لازم برای α = 24°\n            l_req_a = l2_mm + r_mm + max(1.0, h2_mm - r_mm) / math.tan(math.radians(24.0))\n            if l_req_a <= l_max + 1e-6:\n                l_mm = round(l_req_a, 1)\n                alpha_deg = _calc_alpha(l_mm, l2_mm, h2_mm, r_mm)\n\n        is_ok = (\n            (l_min - 0.5 <= l_mm <= l_max + 0.5)\n            and (l2_min - 0.5 <= l2_mm <= l2_max + 0.5)\n            and (h2_min - 0.5 <= h2_mm <= h2_max + 0.5)\n            and (r_mm >= 10.0)\n            and (alpha_deg <= 25.0 + 0.2)\n            and (2.0 * h2_mm < h_clear - 20.0)\n        )\n        return {\n            "required": True,\n            "clause": "10-3-2-11-5",\n            "detail_fig": "شکل ۱۰-۳-۲-۱ (دیتیل جایگزین لرزه\u200cای)",\n            "l_mm": round(l_mm, 1),\n            "l2_mm": round(l2_mm, 1),\n            "h_mm": round(h2_mm, 1),\n            "R_mm": round(r_mm, 1),\n            "alpha_deg": round(alpha_deg, 1),\n            "roughness_max_um": 13.0,\n            "grinding_required": True,\n            "heavy_section_gt40mm": heavy_gt40,\n            "is_builtup": is_builtup,\n            "is_ok": is_ok,\n            "summary_text": f"l={l_mm:.0f}mm, l2={l2_mm:.0f}mm, h2={h2_mm:.0f}mm, R={r_mm:.0f}mm, α={alpha_deg:.1f}°≤25° (Ra≤13µm)",\n        }\n\n    # استاندارد بند ۱۰-۲-۹-۱-۴ (شکل ۱۰-۲-۹-۷ — الزامی در RBS مطابق بند ۱۰-۳-۷-۲-۱ (۶) و اتصالات OMF)\n    l1_min = max(40.0, 1.5 * tw_mm)\n    l1_mm = round(math.ceil(l1_min / 5.0) * 5.0, 1)\n    h1_min = max(20.0, tw_mm)\n    h1_max = 50.0\n    h1_nom = math.ceil((tw_mm + 5.0) / 5.0) * 5.0\n    h1_mm = round(min(h1_max, max(h1_min, h1_nom)), 1)\n    h1_mm = min(h1_mm, max(20.0, round(0.28 * h_clear, 1)))\n    r_mm = 12.0 if h1_mm >= 30.0 else 10.0\n    l2_mm = round(max(10.0, 0.30 * l1_mm), 1)\n    alpha_deg = round(math.degrees(math.atan2(max(1.0, h1_mm - r_mm), max(10.0, l1_mm - l2_mm - r_mm))), 1)\n    is_ok = (l1_mm >= l1_min - 0.1) and (h1_min - 0.1 <= h1_mm <= h1_max + 0.1) and (r_mm >= 10.0) and (2.0 * h1_mm < h_clear - 20.0)\n    d_fig = "شکل ۱۰-۲-۹-۷-ب (مقطع ساخته\u200cشده)" if is_builtup else "شکل ۱۰-۲-۹-۷-الف (مقطع نوردشده)"\n    return {\n        "required": True,\n        "clause": "10-2-9-1-4",\n        "detail_fig": d_fig,\n        "l_mm": l1_mm,\n        "l2_mm": l2_mm,\n        "h_mm": h1_mm,\n        "R_mm": r_mm,\n        "alpha_deg": alpha_deg,\n        "roughness_max_um": 25.0,\n        "grinding_required": heavy_gt40,\n        "heavy_section_gt40mm": heavy_gt40,\n        "is_builtup": is_builtup,\n        "is_ok": is_ok,\n        "summary_text": f"l1={l1_mm:.0f}mm, h1={h1_mm:.0f}mm, R={r_mm:.0f}mm ({\'سنگ\u200cزنی الزامی t>40mm\' if heavy_gt40 else \'بند ۱۰-۲-۹-۱-۴\'})",\n    }\n'
TEKLA_WAH_METHOD = '\n    def apply_weld_access_hole_cuts(\n        self,\n        beam_obj: Any,\n        item: Dict[str, Any],\n    ) -> int:\n        """\n        برش سه\u200cبعدی واقعی سوراخ دسترسی جوشکاری (Weld Access Hole — بند ۱۰-۲-۹-۱-۴ و ۱۰-۳-۲-۱۱-۵)\n        در بالا و پایین جان انتهای تیر (RBS و TREE_SPLICE) با TSM.BooleanPart(BOOLEAN_CUT):\n          - کاملاً منطبق با دیواره مایل یا قائم ستون (_face_s) و دارای قوس نرم ۵نقطه\u200cای R >= 10mm!\n        """\n        if beam_obj is None:\n            return 0\n        ct = str(item.get("conn_type", "")).upper()\n        if ct not in ("RBS", "TREE_SPLICE", "WUF-W", "WUF_W"):\n            return 0\n        et = item["end_tag"]\n        uda_k = f"SCP_WAH_{et}"\n        if _safe_get_uda_str(beam_obj, uda_k) == "YES":\n            return 0\n\n        d_bm = float(item["d_mm"])\n        tf_bm = float(item["tf_mm"])\n        tw_bm = float(item["tw_mm"])\n        h_clear = max(60.0, d_bm - 2.0 * tf_bm)\n\n        gr = item.get("geometry") or {}\n        wah = gr.get("weld_access_hole") or {}\n        if wah and wah.get("required"):\n            l_mm = max(35.0, float(wah.get("l_mm", 45.0) or 45.0))\n            l2_mm = max(8.0, min(l_mm - 15.0, float(wah.get("l2_mm", 14.0) or 14.0)))\n            h_mm = max(18.0, min(0.32 * h_clear, float(wah.get("h_mm", 25.0) or 25.0)))\n            r_mm = max(8.0, min(0.6 * h_mm, float(wah.get("R_mm", 10.0) or 10.0)))\n        else:\n            # فال\u200cبک ایمن برای Snapshot طراحی\u200cشده پیش از زیرگام ۱-۲\n            if ct == "TREE_SPLICE":\n                l_mm = max(45.0, round(3.0 * tf_bm / 5.0) * 5.0)\n                l2_mm = max(12.0, min(l_mm - 18.0, tf_bm))\n                h_mm = min(0.32 * h_clear, min(tf_bm + 6.0, max(20.0, 0.85 * tf_bm)))\n            else:\n                l_mm = max(40.0, math.ceil(1.5 * tw_bm / 5.0) * 5.0)\n                l2_mm = max(10.0, 0.30 * l_mm)\n                h_mm = min(50.0, min(0.28 * h_clear, max(20.0, tw_bm + 5.0)))\n            r_mm = 10.0\n\n        cut_thick = max(24.0, round(tw_bm + 24.0, 0))\n        cuts_done = 0\n\n        for lbl, sgn_y in (("T", 1.0), ("B", -1.0)):\n            y_in = sgn_y * (0.5 * d_bm - tf_bm)\n            y_deep = y_in - sgn_y * h_mm\n            s_face = _face_s(item, y_in)\n            s_back = s_face - 14.0\n            s_arc_c = s_face + l_mm - r_mm\n            y_arc_c = y_deep + sgn_y * r_mm\n\n            # پروفیل ساده و نرم سوراخ دسترسی: خط افقی روی ریشه بال (l2) -> شیب ملایم -> قوس ۵ نقطه\u200cای R -> بازگشت افقی\n            poly_pts: List[Vec3] = [\n                _pt_local(item, s_back, 0.0, y_in),\n                _pt_local(item, s_face + l2_mm, 0.0, y_in),\n            ]\n            # قوس نرم از زاویه 0° (لبه جلویی سوراخ) تا 90° (کف سوراخ)\n            for k in range(5):\n                ang = (0.5 * math.pi) * (k / 4.0)\n                s_p = s_arc_c + r_mm * math.cos(ang)\n                y_p = y_arc_c - sgn_y * r_mm * math.sin(ang)\n                poly_pts.append(_pt_local(item, s_p, 0.0, y_p))\n            poly_pts.append(_pt_local(item, s_back, 0.0, y_deep))\n\n            op = self.TSM.ContourPlate()\n            op.Name = f"WAH_CUT_{et}_{lbl}"\n            op.Profile.ProfileString = f"PL{int(round(cut_thick))}"\n            op.Material.MaterialString = "ANTIMATERIAL"\n            op.Class = getattr(self.TSM.BooleanPart, "BooleanOperativeClassName", "0")\n            op.Position.Depth = self.TSM.Position.DepthEnum.MIDDLE\n            for pv in poly_pts:\n                op.AddContourPoint(self.TSM.ContourPoint(self._pt3(pv), None))\n\n            if op.Insert():\n                try:\n                    bp = self.TSM.BooleanPart()\n                    bp.Father = beam_obj\n                    bp.SetOperativePart(op)\n                    bp.Type = self.TSM.BooleanPart.BooleanTypeEnum.BOOLEAN_CUT\n                    if bp.Insert():\n                        _safe_set_uda(bp, "SCP_ROLE", "RIGID_CONN")\n                        _safe_set_uda(bp, "SCP_SUBROLE", "WELD_ACCESS_HOLE")\n                        _safe_set_uda(bp, "SCP_STORY", item["story"])\n                        cuts_done += 1\n                        self.stats.weld_access_cuts += 1\n                finally:\n                    try:\n                        op.Delete()\n                    except Exception:\n                        pass\n\n        if cuts_done > 0:\n            _safe_set_uda(beam_obj, uda_k, "YES")\n        return cuts_done\n'
MERGE_SNAP_TASHDID_METHOD = '\n    @staticmethod\n    def merge_tashdid_from_snapshot_json(snap: StructuralModelSnapshot, tashdid_json_path: str) -> Dict[str, Any]:\n        """\n        حالت کاملاً آفلاین (SEPARATE_SNAPSHOT): ادغام نیروهای علامت\u200cدار تشدیدیافته و رکوردهای پای ستون\n        از یک فایل Snapshot JSON دوم (مربوط به مدل تشدید) به داخل Snapshot اصلی بدون نیاز به باز بودن ETABS!\n        """\n        from pathlib import Path as _Path\n        p = _Path(tashdid_json_path)\n        if not p.exists():\n            raise FileNotFoundError(f"فایل Snapshot تشدید یافت نشد: {p}")\n\n        t_snap = StructuralModelSnapshot.load_json(p)\n        t_lm = t_snap.load_mapping\n        tx_combos = t_lm.tashdid_x_combos or t_lm.quake_x_combos or snap.load_mapping.tashdid_x_combos or snap.load_mapping.quake_x_combos\n        ty_combos = t_lm.tashdid_y_combos or t_lm.quake_y_combos or snap.load_mapping.tashdid_y_combos or snap.load_mapping.quake_y_combos\n        used_fallback = (not t_lm.tashdid_x_combos and bool(t_lm.quake_x_combos)) or (not t_lm.tashdid_y_combos and bool(t_lm.quake_y_combos))\n\n        base_cols = ModelExtractor._detect_base_column_names(snap)\n        ModelExtractor._reset_column_tashdid(snap)\n        seen_keys: set = set()\n        matched_set = set()\n\n        for cname, col in snap.columns.items():\n            t_col = t_snap.columns.get(cname)\n            if t_col is None:\n                continue\n            is_bc = cname in base_cols\n            had_sf = False\n            for g_dir, cb_list in (("X", tx_combos), ("Y", ty_combos)):\n                for cb in cb_list:\n                    sf = t_col.forces_by_combo.get(cb)\n                    if sf is not None:\n                        had_sf = True\n                        matched_set.add(cname)\n                        ModelExtractor._update_col_tashdid_from_sf(col, sf, cb, g_dir, is_bc, seen_keys)\n\n            # فال\u200cبک: اگر در Snapshot تشدید فقط پوش\u200cهای آماده ذخیره شده بودند (بدون forces_by_combo)\n            if not had_sf:\n                has_pre = any(\n                    float(v or 0.0) > 0.0\n                    for d in (t_col.pu_tashdid_comp_x, t_col.pu_tashdid_comp_y, t_col.pu_tashdid_x, t_col.pu_tashdid_y)\n                    for v in d.values()\n                )\n                if has_pre:\n                    matched_set.add(cname)\n                    col.pu_tashdid_x = dict(t_col.pu_tashdid_x)\n                    col.pu_tashdid_y = dict(t_col.pu_tashdid_y)\n                    col.pu_tashdid_comp_x = dict(t_col.pu_tashdid_comp_x)\n                    col.pu_tashdid_comp_y = dict(t_col.pu_tashdid_comp_y)\n                    col.pu_tashdid_tens_x = dict(t_col.pu_tashdid_tens_x)\n                    col.pu_tashdid_tens_y = dict(t_col.pu_tashdid_tens_y)\n                    if is_bc and t_col.tashdid_base_records:\n                        col.tashdid_base_records = [dict(r) for r in t_col.tashdid_base_records]\n\n        info = {\n            "mode": "SEPARATE_SNAPSHOT",\n            "source_file": str(p),\n            "pid": 0,\n            "tx_combos": list(tx_combos),\n            "ty_combos": list(ty_combos),\n            "is_fallback_normal_quake": used_fallback,\n            "matched_columns": len(matched_set),\n            "base_columns_count": len(base_cols),\n            "base_records_count": sum(len(c.tashdid_base_records) for c in snap.columns.values()),\n            "sign_convention": "ETABS: P<0 Compression, P>0 Tension",\n        }\n        snap.tashdid_source_info = info\n        return info\n'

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


# ── الف) سوراخ دسترسی جوشکاری (محاسبات + Tekla + Word + DXF + SVG) ──────────
def _patch_design_base(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if "def design_weld_access_hole(" not in text:
        text = text.rstrip() + "\n" + WAH_DESIGN_FN.lstrip("\n")
        notes.append("added design_weld_access_hole (10-2-9-1-4 & 10-3-2-11-5)")
    return text, notes


def _patch_design_rbs(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if "design_weld_access_hole" not in text:
        old_imp = "    snap_plate_thickness_m,\n"
        new_imp = old_imp + "    design_weld_access_hole,\n"
        assert old_imp in text
        text = text.replace(old_imp, new_imp, 1)

        old_chk = '    checks.extend(web_checks)\n    warnings.extend(web_warns)\n'
        new_chk = (
            old_chk
            + "\n    # ۶) طراحی و کنترل سوراخ دسترسی جوشکاری بال به ستون (بند ۱۰-۳-۷-۲-۱ (۶) ← بند ۱۰-۲-۹-۱-۴)\n"
            + '    wah = design_weld_access_hole(sec, "RBS", ductility=duc)\n'
            + '    checks.append(CheckItem("سوراخ دسترسی جوشکاری (شکل ۱۰-۲-۹-۷)", wah["clause"], wah["l_mm"], max(40.0, 1.5 * tw * 1000.0), "mm", wah["summary_text"], passed=wah["is_ok"]))\n'
            + '    if wah.get("heavy_section_gt40mm"):\n'
            + '        warnings.append("بند ۱۰-۲-۹-۱-۴: ضخامت ورق بیش از ۴۰mm است — سنگ‌زنی لبه‌های برش حرارتی سوراخ دسترسی تا فلز صاف و براق الزامی است.")\n'
        )
        assert old_chk in text
        text = text.replace(old_chk, new_chk, 1)

        old_gm = '            "dims_in_range": dims_ok,\n        },\n'
        new_gm = '            "dims_in_range": dims_ok,\n            "weld_access_hole": wah,\n        },\n'
        assert old_gm in text
        text = text.replace(old_gm, new_gm, 1)
        notes.append("integrated 10-2-9-1-4 weld access hole checks & geometry in RBS")
    return text, notes


def _patch_design_tree_splice(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if "design_weld_access_hole" not in text:
        old_imp = "    select_plate_thickness_capped,\n"
        new_imp = old_imp + "    design_weld_access_hole,\n"
        assert old_imp in text
        text = text.replace(old_imp, new_imp, 1)

        old_chk = "    checks.extend(wb_checks)\n    warnings.extend(wb_warns)\n"
        new_chk = (
            old_chk
            + "\n    # ۵) طراحی و کنترل سوراخ دسترسی جوشکاری دستک به ستون (بند ۱۰-۳-۲-۱۱-۵ — شکل ۱۰-۳-۲-۱)\n"
            + '    wah = design_weld_access_hole(sec, "TREE_SPLICE", ductility=duc)\n'
            + '    checks.append(CheckItem("سوراخ دسترسی جوش دستک (شکل ۱۰-۳-۲-۱)", wah["clause"], wah["alpha_deg"], 25.0, "deg", wah["summary_text"], passed=wah["is_ok"]))\n'
            + '    if wah.get("heavy_section_gt40mm"):\n'
            + '        warnings.append("بند ۱۰-۲-۹-۱-۴ / ۱۰-۳-۲-۱۱-۵: ضخامت ورق دستک بیش از ۴۰mm است — سنگ‌زنی لبه‌های سوراخ دسترسی (ناهمواری ≤ 13µm) الزامی است.")\n'
        )
        assert old_chk in text
        text = text.replace(old_chk, new_chk, 1)

        old_gm = '            "stub_length_cm": flange_dict["stub_length_cm"],\n        },\n'
        new_gm = '            "stub_length_cm": flange_dict["stub_length_cm"],\n            "weld_access_hole": wah,\n        },\n'
        assert old_gm in text
        text = text.replace(old_gm, new_gm, 1)
        notes.append("integrated 10-3-2-11-5 seismic weld access hole checks & geometry in TREE_SPLICE")
    return text, notes


def _patch_conn_rigid_native(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    if "weld_access_cuts: int = 0" not in text:
        text = text.replace(
            "    rbs_cuts: int = 0\n",
            "    rbs_cuts: int = 0\n    weld_access_cuts: int = 0\n",
            1,
        )
        text = text.replace(
            '            "rbs_cuts": self.rbs_cuts,\n',
            '            "rbs_cuts": self.rbs_cuts,\n            "weld_access_cuts": self.weld_access_cuts,\n',
            1,
        )
        notes.append("added weld_access_cuts counter to TeklaRigidAndPZStats")

    if '"SCP_WAH_I"' not in text:
        text = text.replace(
            '        for k in ("SCP_RBS_I", "SCP_RBS_J"):\n',
            '        for k in ("SCP_RBS_I", "SCP_RBS_J", "SCP_WAH_I", "SCP_WAH_J"):\n',
            1,
        )

    if "def apply_weld_access_hole_cuts(" not in text:
        anc = "        if cuts_done > 0:\n            _safe_set_uda(beam_obj, uda_k, \"YES\")\n        return cuts_done\n"
        assert anc in text
        text = text.replace(anc, anc + TEKLA_WAH_METHOD, 1)
        notes.append("added 3D BooleanPart weld access hole cutter (RBS & TREE_SPLICE)")

    if "b.apply_weld_access_hole_cuts(bm_obj, item)" not in text:
        # RBS: برش سوراخ دسترسی + کوتاه‌سازی ورق جان بین دو سوراخ دسترسی
        old_rbs = "    b.apply_rbs_dogbone_cuts(bm_obj, item, a_mm, b_mm, c_mm, r_mm)\n"
        new_rbs = old_rbs + "    b.apply_weld_access_hole_cuts(bm_obj, item)\n"
        assert old_rbs in text
        text = text.replace(old_rbs, new_rbs, 1)

        old_hwp = "    hw_p = min(d_bm - 2.0 * tf_bm - 24.0, max(100.0, float(wc.get(\"plate_height_mm\", d_bm - 2.0 * tf_bm - 40.0) or 200.0)))\n"
        new_hwp = (
            "    _wah_h_rbs = float((gr.get(\"weld_access_hole\") or {}).get(\"h_mm\", 25.0) or 25.0)\n"
            "    hw_p = min(d_bm - 2.0 * tf_bm - 2.0 * _wah_h_rbs - 12.0, max(100.0, float(wc.get(\"plate_height_mm\", d_bm - 2.0 * tf_bm - 40.0) or 200.0)))\n"
        )
        if old_hwp in text:
            text = text.replace(old_hwp, new_hwp, 1)

        # TREE_SPLICE: برش سوراخ دسترسی روی دستک + کوتاه‌سازی ورق جان بر ستون بین دو سوراخ دسترسی
        old_tr = "    b.add_weld(col_obj, bm_obj, max(8.0, tf_bm), shop_weld=True, is_cjp=True)\n"
        new_tr = "    b.apply_weld_access_hole_cuts(bm_obj, item)\n" + old_tr
        assert old_tr in text
        text = text.replace(old_tr, new_tr, 1)

        old_hct = "    h_ctab = min(d_bm - 2.0 * tf_bm - 24.0, max(100.0, float(wc.get(\"col_shear_tab_height_mm\", d_bm - 2.0 * tf_bm - 40.0) or 200.0)))\n"
        new_hct = (
            "    _wah_h_tr = float(((item.get(\"geometry\") or {}).get(\"weld_access_hole\") or {}).get(\"h_mm\", 25.0) or 25.0)\n"
            "    h_ctab = min(d_bm - 2.0 * tf_bm - 2.0 * _wah_h_tr - 12.0, max(100.0, float(wc.get(\"col_shear_tab_height_mm\", d_bm - 2.0 * tf_bm - 40.0) or 200.0)))\n"
        )
        if old_hct in text:
            text = text.replace(old_hct, new_hct, 1)
        notes.append("wired 3D weld access hole cuts & clash-free shear tab height in RBS & TREE_SPLICE")

    return text, notes


def _patch_tekla_init(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    old_rc = "، RBS:{rc.get('rbs_cuts',0)})\" if rc else \"\""
    new_rc = "، RBS:{rc.get('rbs_cuts',0)}، سوراخ دسترسی:{rc.get('weld_access_cuts',0)})\" if rc else \"\""
    if "weld_access_cuts" not in text and old_rc in text:
        text = text.replace(old_rc, new_rc, 1)
        notes.append("displayed weld_access_cuts count in Tekla completion status")
    return text, notes


def _patch_word_exporter(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if "سوراخ دسترسی جوشکاری" not in text:
        old_ts_end = (
            "                f\"{wb.get('bolt_rows_per_side', 0)}×{wb.get('bolt_cols_per_side', 0)} {wb.get('bolt_type', '')}/side\", None,\n"
            "            ),\n"
            "        ])\n"
        )
        new_ts_end = (
            "                f\"{wb.get('bolt_rows_per_side', 0)}×{wb.get('bolt_cols_per_side', 0)} {wb.get('bolt_type', '')}/side\", None,\n"
            "            ),\n"
            "        ])\n"
            "        wah_t = r.geometry.get(\"weld_access_hole\") or {}\n"
            "        if wah_t.get(\"required\"):\n"
            "            d_steps.append((\n"
            "                f\"سوراخ دسترسی جوشکاری دستک به ستون ({wah_t.get('detail_fig', 'شکل ۱۰-۳-۲-۱')})\",\n"
            "                _mv(\"l\") + _mr(f\" = {wah_t.get('l_mm', 0):.0f} mm ,  \")\n"
            "                + _mv(\"l\", \"2\") + _mr(f\" = {wah_t.get('l2_mm', 0):.0f} mm ,  \")\n"
            "                + _mv(\"h\", \"2\") + _mr(f\" = {wah_t.get('h_mm', 0):.0f} mm ,  R = {wah_t.get('R_mm', 0):.0f} mm ,  α = {wah_t.get('alpha_deg', 0):.1f}° ≤ 25°\"),\n"
            "                f\"بند {wah_t.get('clause', '10-3-2-11-5')} | Ra≤{wah_t.get('roughness_max_um', 13):.0f}µm\",\n"
            "                bool(wah_t.get(\"is_ok\", True)),\n"
            "            ))\n"
        )
        assert old_ts_end in text, "TREE_SPLICE word block not found"
        text = text.replace(old_ts_end, new_ts_end, 1)

        old_rbs_end = (
            "            f\"Vf = {vf:.1f} kN\", None,\n"
            "        ))\n"
        )
        new_rbs_end = (
            "            f\"Vf = {vf:.1f} kN\", None,\n"
            "        ))\n"
            "        wah_r = r.geometry.get(\"weld_access_hole\") or {}\n"
            "        if wah_r.get(\"required\"):\n"
            "            d_steps.append((\n"
            "                f\"سوراخ دسترسی جوشکاری بال به ستون ({wah_r.get('detail_fig', 'شکل ۱۰-۲-۹-۷')})\",\n"
            "                _mv(\"l\", \"1\") + _mr(f\" = {wah_r.get('l_mm', 0):.0f} mm ,  \")\n"
            "                + _mv(\"h\", \"1\") + _mr(f\" = {wah_r.get('h_mm', 0):.0f} mm ,  R = {wah_r.get('R_mm', 0):.0f} mm\")\n"
            "                + _mr(\"  |  سنگ‌زنی لبه‌ها (t>40mm) الزامی\" if wah_r.get(\"heavy_section_gt40mm\") else \"\"),\n"
            "                f\"بند {wah_r.get('clause', '10-2-9-1-4')}\",\n"
            "                bool(wah_r.get(\"is_ok\", True)),\n"
            "            ))\n"
        )
        assert old_rbs_end in text, "RBS word block not found"
        text = text.replace(old_rbs_end, new_rbs_end, 1)
        notes.append("added OMML MathCAD weld access hole steps for RBS & TREE_SPLICE in Word")
    return text, notes


def _patch_dxf_sheet_connections(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    if "WELD ACCESS HOLE" not in text:
        # ۱) ترسیم گرافیکی سوراخ دسترسی روی SIDE VIEW اتصالات TREE_SPLICE و RBS + Callout
        old_ts_dim = '        add_linear_dim(space, (bx0, y_elev - bd / 2.0 - 24.0), (xs, y_elev - bd / 2.0 - 24.0), distance=-120.0, angle=0.0, dimstyle="DIM_1_10", override_text="L_stub")\n'
        new_ts_dim = (
            '        # سوراخ‌های دسترسی جوشکاری دستک به ستون (بند ۱۰-۳-۲-۱۱-۵ — شکل ۱۰-۳-۲-۱)\n'
            '        for _sy in (1.0, -1.0):\n'
            '            _yi = y_elev + _sy * (bd / 2.0 - btf)\n'
            '            _pts_wah = [(bx0, _yi), (bx0 + 24.0, _yi), (bx0 + 62.0, _yi - _sy * 26.0), (bx0 + 52.0, _yi - _sy * 36.0), (bx0, _yi - _sy * 36.0)]\n'
            '            space.add_lwpolyline(_pts_wah, close=True, dxfattribs={"layer": "S-WELD-DIM"})\n'
            '        add_leader_callout(space, (bx0 + 42.0, y_elev + bd / 2.0 - btf - 20.0), (bx0 + 170.0, y_elev + bd / 2.0 + 165.0), 320.0, "WELD ACCESS HOLE (10-3-2-11-5)", text_h=20.0)\n'
            + old_ts_dim
        )
        assert old_ts_dim in text
        text = text.replace(old_ts_dim, new_ts_dim, 1)

        old_rbs_vis = (
            '    else:  # RBS\n'
            '        _draw_rect(space, bx0, y_elev - bd * 0.35, 145.0, bd * 0.70, layer="S-STEEL-SEC")\n'
            '        for dy in (-115.0, -38.0, 38.0, 115.0):\n'
            '            space.add_blockref("BLK_BOLT", (bx0 + 85.0, y_elev + dy), dxfattribs={"xscale": 24.0, "yscale": 24.0, "layer": "S-BOLT"})\n'
        )
        new_rbs_vis = (
            '    else:  # RBS\n'
            '        _draw_rect(space, bx0, y_elev - bd * 0.31, 145.0, bd * 0.62, layer="S-STEEL-SEC")\n'
            '        for dy in (-100.0, -34.0, 34.0, 100.0):\n'
            '            space.add_blockref("BLK_BOLT", (bx0 + 85.0, y_elev + dy), dxfattribs={"xscale": 24.0, "yscale": 24.0, "layer": "S-BOLT"})\n'
            '        # سوراخ‌های دسترسی جوشکاری بال به ستون (بند ۱۰-۲-۹-۱-۴ — شکل ۱۰-۲-۹-۷)\n'
            '        for _sy in (1.0, -1.0):\n'
            '            _yi = y_elev + _sy * (bd / 2.0 - btf)\n'
            '            _pts_wah = [(bx0, _yi), (bx0 + 18.0, _yi), (bx0 + 48.0, _yi - _sy * 22.0), (bx0 + 38.0, _yi - _sy * 32.0), (bx0, _yi - _sy * 32.0)]\n'
            '            space.add_lwpolyline(_pts_wah, close=True, dxfattribs={"layer": "S-WELD-DIM"})\n'
            '        add_leader_callout(space, (bx0 + 35.0, y_elev + bd / 2.0 - btf - 18.0), (bx0 + 165.0, y_elev + bd / 2.0 + 165.0), 320.0, "WELD ACCESS HOLE (10-2-9-1-4)", text_h=20.0)\n'
        )
        assert old_rbs_vis in text
        text = text.replace(old_rbs_vis, new_rbs_vis, 1)

        # ۲) افزودن ستون ACCESS HOLE به جدول Schedule برای RBS و TREE_SPLICE
        old_rbs_hdr = (
            '        headers = ["TYPE ID", "BEAM SEC", "QTY", "a(mm)", "b(mm)", "c(mm)", "R(mm)", "sh(mm)", "WEB PLATE", "WEB BOLTS", "WELD"]\n'
            '        widths = [520, 620, 290, 340, 340, 320, 410, 380, 560, 560, 460]\n'
        )
        new_rbs_hdr = (
            '        headers = ["TYPE ID", "BEAM SEC", "QTY", "a(mm)", "b(mm)", "c(mm)", "R(mm)", "sh(mm)", "WEB PL", "WEB BOLTS", "WELD", "ACCESS HOLE"]\n'
            '        widths = [480, 560, 250, 310, 310, 290, 360, 340, 480, 480, 380, 560]\n'
        )
        assert old_rbs_hdr in text
        text = text.replace(old_rbs_hdr, new_rbs_hdr, 1)

        old_rbs_row = '                "CJP" if wb.get("web_mode") == "CJP_WELDED_WEB" else f"2x{wb.get(\'weld_aw_mm\', 0):.0f}",\n            ])\n'
        new_rbs_row = (
            '                "CJP" if wb.get("web_mode") == "CJP_WELDED_WEB" else f"2x{wb.get(\'weld_aw_mm\', 0):.0f}",\n'
            '                (lambda _w: f"{_w.get(\'l_mm\',0):.0f}x{_w.get(\'h_mm\',0):.0f} R{_w.get(\'R_mm\',10):.0f}" if _w.get("required") else "-")(gm.get("weld_access_hole") or {}),\n'
            '            ])\n'
        )
        assert old_rbs_row in text
        text = text.replace(old_rbs_row, new_rbs_row, 1)

        old_ts_hdr = (
            '        headers = ["TYPE ID", "BEAM SEC", "QTY", "STUB(cm)", "L_SP(mm)", "OUT/IN PL", "STEEL", "FL BOLTS/S", "WEB PL", "WEB BOLTS/S"]\n'
            '        widths = [540, 600, 290, 430, 450, 520, 400, 520, 520, 530]\n'
        )
        new_ts_hdr = (
            '        headers = ["TYPE ID", "BEAM SEC", "QTY", "STUB(cm)", "L_SP(mm)", "OUT/IN PL", "STEEL", "FL BOLTS/S", "WEB PL", "WEB BOLTS/S", "ACCESS HOLE"]\n'
            '        widths = [480, 540, 250, 370, 390, 460, 340, 460, 440, 490, 580]\n'
        )
        assert old_ts_hdr in text
        text = text.replace(old_ts_hdr, new_ts_hdr, 1)

        old_ts_row = '                f"{wb.get(\'bolt_rows_per_side\', 0)}x{wb.get(\'bolt_cols_per_side\', 0)} {wb.get(\'bolt_type\', \'\')}",\n            ])\n'
        new_ts_row = (
            '                f"{wb.get(\'bolt_rows_per_side\', 0)}x{wb.get(\'bolt_cols_per_side\', 0)} {wb.get(\'bolt_type\', \'\')}",\n'
            '                (lambda _w: f"{_w.get(\'l_mm\',0):.0f}x{_w.get(\'h_mm\',0):.0f} R{_w.get(\'R_mm\',10):.0f}" if _w.get("required") else "-")((r.geometry or {}).get("weld_access_hole") or {}),\n'
            '            ])\n'
        )
        assert old_ts_row in text
        text = text.replace(old_ts_row, new_ts_row, 1)
        notes.append("added weld access hole graphics, callouts & schedule column for RBS & TREE_SPLICE in DXF")
    return text, notes


def _patch_svg_drawers(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if "weld_access_hole" not in text:
        old_rbs_svg = "      parts += _leader(sh, -d / 2 + tf * 0.7, sh + d * 0.25, -d / 2 - fs * 3.8, sh + d * 0.45, `RBS Cut: c=${c}mm, R=${R}mm (CJP Flange)`, fs * 0.85, '#ef4444');\n"
        new_rbs_svg = (
            old_rbs_svg
            + "      const wahR = (r.geometry && r.geometry.weld_access_hole) || null;\n"
            + "      if (wahR && wahR.required) {\n"
            + "        const wl = wahR.l_mm || 45, wh = wahR.h_mm || 25, wl2 = wahR.l2_mm || 14;\n"
            + "        parts += `<path d=\"M 0 ${-d / 2 + tf} L ${wl2} ${-d / 2 + tf} Q ${wl} ${-d / 2 + tf + wh * 0.4} ${wl - 8} ${-d / 2 + tf + wh} L 0 ${-d / 2 + tf + wh} Z\" fill=\"var(--canvas-bg)\" stroke=\"#facc15\" stroke-width=\"2\"/>`;\n"
            + "        parts += `<path d=\"M 0 ${d / 2 - tf} L ${wl2} ${d / 2 - tf} Q ${wl} ${d / 2 - tf - wh * 0.4} ${wl - 8} ${d / 2 - tf - wh} L 0 ${d / 2 - tf - wh} Z\" fill=\"var(--canvas-bg)\" stroke=\"#facc15\" stroke-width=\"2\"/>`;\n"
            + "      }\n"
        )
        assert old_rbs_svg in text
        text = text.replace(old_rbs_svg, new_rbs_svg, 1)

        old_ts_svg = "      parts += `<line x1=\"${stub}\" y1=\"${-d / 2}\" x2=\"${stub}\" y2=\"${d / 2}\" stroke=\"var(--canvas-bg)\" stroke-width=\"${Math.max(8, d * 0.015)}\"/>`;\n"
        new_ts_svg = (
            "      const wahT = (r.geometry && r.geometry.weld_access_hole) || null;\n"
            "      if (wahT && wahT.required) {\n"
            "        const wl = wahT.l_mm || 60, wh = wahT.h_mm || 25, wl2 = wahT.l2_mm || 20;\n"
            "        parts += `<path d=\"M 0 ${-d / 2 + tf} L ${wl2} ${-d / 2 + tf} Q ${wl} ${-d / 2 + tf + wh * 0.4} ${wl - 8} ${-d / 2 + tf + wh} L 0 ${-d / 2 + tf + wh} Z\" fill=\"var(--canvas-bg)\" stroke=\"#facc15\" stroke-width=\"2\"/>`;\n"
            "        parts += `<path d=\"M 0 ${d / 2 - tf} L ${wl2} ${d / 2 - tf} Q ${wl} ${d / 2 - tf - wh * 0.4} ${wl - 8} ${d / 2 - tf - wh} L 0 ${d / 2 - tf - wh} Z\" fill=\"var(--canvas-bg)\" stroke=\"#facc15\" stroke-width=\"2\"/>`;\n"
            "      }\n"
            + old_ts_svg
        )
        assert old_ts_svg in text
        text = text.replace(old_ts_svg, new_ts_svg, 1)
        notes.append("rendered weld access holes in 2D SVG viewer for RBS & TREE_SPLICE")
    return text, notes


# ── ب) پشتیبانی کامل دو اسنپ‌شات آفلاین (SEPARATE_SNAPSHOT) ─────────────────
def _patch_dual_snapshot_extractors(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if "def _detect_base_column_names(" not in text:
        return text, notes  # زیرگام ۱-۱ هنوز اجرا نشده
    if "def merge_tashdid_from_snapshot_json(" not in text:
        text = text.rstrip() + "\n" + MERGE_SNAP_TASHDID_METHOD.lstrip("\n")
        notes.append("added ModelExtractor.merge_tashdid_from_snapshot_json (offline dual-snapshot merge)")
    return text, notes


def _patch_dual_snapshot_backend(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if "def import_tashdid_into_loaded_snapshot(" not in text:
        return text, notes

    if "def browse_tashdid_snapshot(" not in text:
        old_bt = "    def browse_tashdid_edb(self) -> Dict[str, Any]:\n"
        new_bt = (
            "    def browse_tashdid_snapshot(self) -> Dict[str, Any]:\n"
            "        try:\n"
            '            fpath = self._open_file_dialog("انتخاب فایل Snapshot تشدید (JSON آفلاین)", ("JSON Snapshot (*.json)",))\n'
            "            if not fpath:\n"
            '                return _ok({"cancelled": True})\n'
            "            self.config.design.tashdid_edb_path = fpath\n"
            '            self.config.design.tashdid_source_mode = "SEPARATE_SNAPSHOT"\n'
            '            return _ok({"path": fpath})\n'
            "        except Exception as exc:\n"
            "            return _err(exc)\n\n"
            + old_bt
        )
        assert old_bt in text
        text = text.replace(old_bt, new_bt, 1)
        notes.append("added browse_tashdid_snapshot dialog")

    if 'elif t_mode == "SEPARATE_SNAPSHOT":' not in text:
        old_imp = (
            '                elif t_mode == "SAME_MODEL_COMBO":\n'
            '                    ext._populate_tashdid_envelopes(self.snapshot)\n'
            '                    info = dict(self.snapshot.tashdid_source_info)\n'
        )
        new_imp = (
            '                elif t_mode == "SEPARATE_SNAPSHOT":\n'
            '                    if not t_path:\n'
            '                        return _err("لطفاً مسیر فایل Snapshot تشدید (.json) را انتخاب کنید.")\n'
            '                    info = ModelExtractor.merge_tashdid_from_snapshot_json(self.snapshot, t_path)\n'
            + old_imp
        )
        assert old_imp in text
        text = text.replace(old_imp, new_imp, 1)
        notes.append("wired offline SEPARATE_SNAPSHOT merge in import_tashdid_into_loaded_snapshot")
    return text, notes


def _patch_dual_snapshot_html(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if 'id="selTashdidMode"' not in text:
        return text, notes
    if 'value="SEPARATE_SNAPSHOT"' not in text:
        old_opt = '                  <option value="SEPARATE_EDB">فایل .edb جداگانه (مخفی)</option>\n'
        new_opt = (
            old_opt
            + '                  <option value="SEPARATE_SNAPSHOT">فایل Snapshot تشدید (.json آفلاین)</option>\n'
        )
        assert old_opt in text
        text = text.replace(old_opt, new_opt, 1)
        notes.append("added SEPARATE_SNAPSHOT offline option to Menu 1 Tashdid selector")
    return text, notes


def _patch_dual_snapshot_js(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if "function onTashdidModeChange()" not in text:
        return text, notes
    if "SEPARATE_SNAPSHOT" not in text:
        old_om = (
            "    if ($('entTashPath')) $('entTashPath').style.display = (m === 'SEPARATE_EDB') ? '' : 'none';\n"
            "    if ($('btnBrowseTash')) $('btnBrowseTash').style.display = (m === 'SEPARATE_EDB') ? '' : 'none';\n"
        )
        new_om = (
            "    const isFile = (m === 'SEPARATE_EDB' || m === 'SEPARATE_SNAPSHOT');\n"
            "    if ($('entTashPath')) {\n"
            "      $('entTashPath').style.display = isFile ? '' : 'none';\n"
            "      $('entTashPath').placeholder = (m === 'SEPARATE_SNAPSHOT') ? 'مسیر tashdid_snapshot.json...' : 'مسیر tashdid.edb...';\n"
            "    }\n"
            "    if ($('btnBrowseTash')) $('btnBrowseTash').style.display = isFile ? '' : 'none';\n"
        )
        assert old_om in text
        text = text.replace(old_om, new_om, 1)

        old_bdg = "const modeLbl = ti.mode === 'ACTIVE_INSTANCE' ? `پنجره PID ${ti.pid}` : (ti.mode === 'SEPARATE_EDB' ? 'فایل جدا' : 'همین مدل');"
        new_bdg = "const modeLbl = ti.mode === 'ACTIVE_INSTANCE' ? `پنجره PID ${ti.pid}` : (ti.mode === 'SEPARATE_EDB' ? 'فایل .edb جدا' : (ti.mode === 'SEPARATE_SNAPSHOT' ? 'اسنپ‌شات جدا' : 'همین مدل'));"
        if old_bdg in text:
            text = text.replace(old_bdg, new_bdg, 1)

        old_br = (
            "  async function browseTashdid() {\n"
            "    const d = await callApi('browse_tashdid_edb', [], 'انتخاب فایل...');\n"
            "    if (d && d.path) { $('entTashPath').value = d.path; if ($('selTashdidMode')) $('selTashdidMode').value = 'SEPARATE_EDB'; onTashdidModeChange(); }\n"
            "  }\n"
        )
        new_br = (
            "  async function browseTashdid() {\n"
            "    const m = $('selTashdidMode') ? $('selTashdidMode').value : 'SEPARATE_EDB';\n"
            "    const apiFn = (m === 'SEPARATE_SNAPSHOT') ? 'browse_tashdid_snapshot' : 'browse_tashdid_edb';\n"
            "    const d = await callApi(apiFn, [], 'انتخاب فایل تشدید...');\n"
            "    if (d && d.path) { $('entTashPath').value = d.path; if ($('selTashdidMode')) $('selTashdidMode').value = (m === 'SEPARATE_SNAPSHOT') ? 'SEPARATE_SNAPSHOT' : 'SEPARATE_EDB'; onTashdidModeChange(); }\n"
            "  }\n"
        )
        assert old_br in text
        text = text.replace(old_br, new_br, 1)
        notes.append("wired offline SEPARATE_SNAPSHOT file picker & badge in app.js")
    return text, notes


def main() -> None:
    print("=" * 94)
    print("زیرگام ۱-۲: سوراخ دسترسی جوش (محاسبات + Tekla 3D + Word + DXF + SVG) + پشتیبانی دو اسنپ‌شات آفلاین")
    print("=" * 94)

    _patch_file("design/base.py", _patch_design_base, check_py=True)
    _patch_file("design/rbs.py", _patch_design_rbs, check_py=True)
    _patch_file("design/tree_splice.py", _patch_design_tree_splice, check_py=True)
    _patch_file("tekla_link/conn_rigid_native.py", _patch_conn_rigid_native, check_py=True)
    _patch_file("tekla_link/__init__.py", _patch_tekla_init, check_py=True)
    _patch_file("reports/word_exporter.py", _patch_word_exporter, check_py=True)
    _patch_file("reports/dxf/sheet_connections.py", _patch_dxf_sheet_connections, check_py=True)
    _patch_file("ui_web/assets/svg_drawers.js", _patch_svg_drawers, check_py=False)

    # ارتقای دو اسنپ‌شات آفلاین روی فایل‌های زیرگام ۱-۱
    has_step11 = "def _detect_base_column_names(" in _read_lf(Path("core/extractors.py"))
    if has_step11:
        _patch_file("core/extractors.py", _patch_dual_snapshot_extractors, check_py=True)
        _patch_file("ui_web/backend_api.py", _patch_dual_snapshot_backend, check_py=True)
        _patch_file("ui_web/assets/index.html", _patch_dual_snapshot_html, check_py=False)
        _patch_file("ui_web/assets/app.js", _patch_dual_snapshot_js, check_py=False)
    else:
        print("[WARN] زیرگام ۱-۱ هنوز نصب نشده بود؛ بخش سوراخ دسترسی نصب شد. پس از اجرای apply_step1_1_etabs_multi_and_tashdid.py، یک‌بار دیگر این فایل را اجرا کن تا گزینه «فایل Snapshot تشدید (.json آفلاین)» هم فعال شود.")

    print("=" * 94)
    print("✔ زیرگام ۱-۲ با موفقیت کامل نصب شد! حالا 'python main.py' را اجرا کن.")


if __name__ == "__main__":
    main()
