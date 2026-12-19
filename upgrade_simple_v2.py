# -*- coding: utf-8 -*-
"""
upgrade_simple_v2.py
ارتقای جامع اتصالات مفصلی جوشی (هسته بدون NG + تجمیع کارگاهی تیپ‌ها + چیدمان تمام‌عرض ۳بعدی/همبرگری + هایلایت تیپ روی پلان):
  ۱. design/simple_welded.py    : نردبان سوییچ خودکار AUTO (1L->2L->TEE->ST52->STIFF_SEAT) + ارتقای خودکار ST52 و bs تا 300mm -> صفر NG قابل‌حل!
  ۲. grouping/simple_typifier.py: حذف تیرهای مجازی مثل b0 به‌عنوان تکیه‌گاه + تجمیع کارگاهی مقاطع هم‌دیتیل (کاهش شدید تعداد تیپ‌ها)
  ۳. ui_web/assets/index.html   : نمای ۳بعدی تمام‌عرض بالا + دکمه همبرگری ☰ جدول تیپ‌ها + بنر هایلایت تیپ در پلان منوی ۴
  ۴. ui_web/assets/simple_ui.js : دکمه 📍 نمایش روی پلان در هر ردیف + دکمه بستن/باز کردن جدول تیپ‌ها
  ۵. ui_web/assets/svg_drawers.js + app.js: هایلایت درخشان طلایی تیپ انتخابی (صلب یا مفصلی) روی پلان با پرش سریع بین طبقات
"""

from __future__ import annotations

import py_compile
import re
from pathlib import Path
from typing import List, Tuple

NEW_STIFF_SEAT_AND_AUTO = 'def design_stiffened_seat(\n    dem: SimpleConnectionDemand,\n    cfg: SimpleWeldedConfig,\n    bs_override_mm: float = 0.0,\n    hs_override_mm: float = 0.0,\n    ns_override: int = 0,\n    allow_st52_upgrade: bool = True,\n) -> SimpleWeldedResult:\n    el, fue, seis_notes = _resolve_electrode(cfg, dem)\n    gap = max(15.0, min(25.0, float(cfg.gap_mm)))\n    ru = max(1.0, float(dem.ru_kN))\n    avail_t = sorted(t for t in (cfg.available_plates_mm or STANDARD_PLATES_MM) if t <= cfg.max_plate_thickness_mm + 1e-6)\n    N_mm, N_y, N_c, N_mode = _calc_bearing_length_N_mm(ru, dem.d_mm, dem.tw_mm, dem.tf_mm, dem.k_mm, dem.fy_b_mpa, dem.e_mpa)\n    max_practical_bs = min(300.0, max(200.0, 0.45 * dem.d_mm))\n\n    grade_trials = [(cfg.steel_grade, cfg.fy_conn_mpa, cfg.fu_conn_mpa)]\n    if allow_st52_upgrade and cfg.fy_conn_mpa < 350.0:\n        grade_trials.append(("ST52", 360.0, 520.0))\n\n    if bs_override_mm > 0.0:\n        bs_trials = [bs_override_mm]\n    elif (N_mm + gap) > max_practical_bs:\n        bs_trials = [250.0, 300.0] if ru >= 600.0 else [200.0, 250.0, 300.0]\n    else:\n        b0 = max(150.0 if ru >= 200.0 else 120.0, math.ceil((N_mm + gap + 20.0) / 25.0) * 25.0)\n        bs_trials = [b0] + [b for b in (200.0, 250.0, 300.0) if b > b0 + 1.0]\n\n    w_avail = max(dem.bf_mm + 50.0, dem.support_clear_w_mm)\n    w_seat = min(w_avail, math.ceil((dem.bf_mm + 50.0) / 10.0) * 10.0)\n    ns_list = [ns_override] if ns_override in (1, 2) else ([1, 2] if ru < 750.0 else [2, 1])\n\n    best: Optional[Tuple[float, SimpleWeldedResult]] = None\n    last_res: Optional[SimpleWeldedResult] = None\n\n    for g_name, fy_p, fu_p in grade_trials:\n        for bs_mm in bs_trials:\n            bearing_stiff: Optional[Dict[str, Any]] = None\n            if bs_mm < N_mm + gap - 1e-3:\n                bearing_stiff = _design_beam_bearing_stiffeners(ru, dem, fy_p, fue, avail_t)\n            es_mm = 0.8 * bs_mm\n\n            for n_s in ns_list:\n                ts_buck = bs_mm / (0.56 * math.sqrt(dem.e_mpa / fy_p))\n                ts_bear = (2.8 * ru * 1000.0) / max(1e-6, 1.35 * n_s * bs_mm * fy_p)\n                ts_req = max(ts_buck, ts_bear, dem.tw_mm)\n                ts_sel = _snap_up_plate_mm(ts_req, avail_t)\n                tp_sel = ts_sel\n\n                hs_list = [hs_override_mm] if hs_override_mm > 0.0 else [float(h) for h in range(200, 751, 50)]\n                for hs_mm in hs_list:\n                    checks: List[CheckItem] = []\n                    warns: List[str] = []\n                    if g_name != cfg.steel_grade:\n                        warns.append(f"ورق نشیمن و سخت\u200cکننده برای تأمین ظرفیت برش سنگین ({ru:.0f} kN) به\u200cصورت خودکار به {g_name} ارتقا یافت.")\n\n                    checks.append(CheckItem("کمانش موضعی سخت\u200cکننده ذوزنقه\u200cای (bs/ts ≤ 0.56√(E/Fy))", "15-163", round(ts_buck, 2), round(ts_sel, 2), "mm"))\n                    checks.append(CheckItem("مقاومت اتکایی فشار مستقیم سخت\u200cکننده", "10-2-9-8 / 15-13-5", round(ts_bear, 2), round(ts_sel, 2), "mm", f"ns={n_s}, bs={bs_mm:.0f}mm ({g_name})"))\n\n                    if n_s == 1 and w_seat >= (0.4 * hs_mm + ts_sel - 1e-3):\n                        ret_each = 0.2 * hs_mm\n                        y_bar = hs_mm / 2.4\n                        aw_len = 2.4 * hs_mm\n                        ix_w = 0.25 * (hs_mm ** 3)\n                        sx_w = 0.6 * (hs_mm ** 2)\n                        f_vy = (ru * 1000.0) / aw_len\n                        f_bz = (ru * 1000.0 * es_mm) / sx_w\n                        f_ru = math.hypot(f_vy, f_bz)\n                        weld_model = "AISC 0.2·hs (تک سخت\u200cکننده)"\n                        inner_gap, outer_ret = 0.0, ret_each\n                    else:\n                        n_vlines = 2 * n_s\n                        if n_s == 2:\n                            inner_gap = round(max(80.0, min(0.50 * w_seat, w_seat - 2.0 * ts_sel - 2.0 * min(0.2 * hs_mm, 0.22 * w_seat))) / 10.0) * 10.0\n                            outer_ret = max(20.0, 0.5 * (w_seat - 2.0 * ts_sel - inner_gap))\n                            h_top_len = 2.0 * outer_ret + inner_gap\n                        else:\n                            inner_gap = 0.0\n                            outer_ret = max(20.0, min(0.2 * hs_mm, 0.5 * (w_seat - ts_sel)))\n                            h_top_len = 2.0 * outer_ret\n                        aw_len = h_top_len + n_vlines * hs_mm\n                        y_bar = (n_vlines * hs_mm * (0.5 * hs_mm)) / aw_len\n                        ix_w = n_vlines * ((hs_mm ** 3) / 12.0 + hs_mm * ((0.5 * hs_mm - y_bar) ** 2)) + h_top_len * (y_bar ** 2)\n                        sx_w = ix_w / max(1e-6, y_bar)\n                        f_vy = (ru * 1000.0) / aw_len\n                        f_bz = (ru * 1000.0 * es_mm) / sx_w\n                        f_ru = math.hypot(f_vy, f_bz)\n                        weld_model = f"محاسبه دقیق خط جوش ({n_s} سخت\u200cکننده، w={w_seat:.0f}mm)"\n\n                    aw_req = f_ru / _weld_cap_N_mm(1.0, fue)\n                    aw_min, _ = _fillet_weld_limits_mm(ts_sel, dem.support_t_mm)\n                    aw_sel, _ = _snap_up_weld_mm(aw_req, aw_min, 20.0)\n                    cap_w = _weld_cap_N_mm(aw_sel, fue)\n                    checks.append(CheckItem(\n                        f"جوش اتصال نشیمن و سخت\u200cکننده به ستون (aw={aw_sel:.0f}mm)", "10-2-9-2 / 15-173",\n                        round(f_ru, 2), round(cap_w, 2), "N/mm",\n                        f"{weld_model} | f_ru={f_ru:.1f} N/mm (fvy={f_vy:.1f}, fbz={f_bz:.1f})",\n                    ))\n                    checks.append(CheckItem("تسلیم برشی لبه سخت\u200cکننده (دوطرفه 2·f_ru)", "10-2-9-4", round(2.0 * f_ru, 2), round(0.6 * fy_p * ts_sel, 2), "N/mm"))\n                    checks.append(CheckItem("گسیختگی برشی لبه سخت\u200cکننده (دوطرفه 2·f_ru)", "10-2-9-4", round(2.0 * f_ru, 2), round(0.45 * fu_p * ts_sel, 2), "N/mm"))\n\n                    sup_mult = 2.0 if (dem.is_two_sided_web and dem.support_kind in ("COL_WEB", "BEAM_WEB")) else 1.0\n                    checks.append(CheckItem(\n                        "برش فلز پایه ورق تکیه\u200cگاه", "10-2-9-4",\n                        round(sup_mult * f_ru, 2), round(min(0.6 * dem.support_fy_mpa * dem.support_t_mm, 0.45 * dem.support_fu_mpa * dem.support_t_mm), 2), "N/mm",\n                    ))\n                    if bearing_stiff is not None:\n                        checks.append(CheckItem(f"مقاومت اتکایی سخت\u200cکننده جان تیر ({bearing_stiff[\'n_pairs\']} جفت PL{bearing_stiff[\'width_mm\']:.0f}×{bearing_stiff[\'t_mm\']:.0f})", "10-2-9-8 / 15-29", round(ru, 2), bearing_stiff["phi_Rn_bearing_kN"], "kN"))\n                        checks.append(CheckItem("مقاومت فشاری ستون فرضی سخت\u200cکننده جان تیر (12·tw)", "10-2-9-8 / 15-29", round(ru, 2), bearing_stiff["phi_Rn_column_kN"], "kN"))\n\n                    top_ang = "L80x8" if ru >= 500.0 else "L60x6"\n                    aw_fix, _ = _fillet_weld_limits_mm(tp_sel, dem.tf_mm)\n                    fix_len = 150.0 if ru >= 600.0 else 100.0\n                    wt_seat = round(w_seat * bs_mm * tp_sel * 7.85e-6, 2)\n                    wt_stiff = round(n_s * 0.72 * bs_mm * hs_mm * ts_sel * 7.85e-6, 2)\n                    bom = [\n                        {"item": f"Seat Plate PL{w_seat:.0f}×{bs_mm:.0f}×{tp_sel:.0f} ({g_name})", "qty": 1, "length_mm": w_seat, "width_mm": bs_mm, "thickness_mm": tp_sel, "weight_kg": wt_seat, "category": "PLATE"},\n                        {"item": f"Trapezoid Stiffener PL{hs_mm:.0f}×{bs_mm:.0f}×{ts_sel:.0f} ({g_name})", "qty": n_s, "length_mm": hs_mm, "width_mm": bs_mm, "thickness_mm": ts_sel, "weight_kg": wt_stiff, "category": "PLATE"},\n                        {"item": f"Top Clip {top_ang} (weld toe only)", "qty": 1, "length_mm": 100.0, "weight_kg": 0.96 if top_ang == "L80x8" else 0.54, "category": "ANGLE"},\n                    ]\n                    if bearing_stiff is not None:\n                        wt_bs = round(bearing_stiff["n_plates"] * bearing_stiff["height_mm"] * bearing_stiff["width_mm"] * bearing_stiff["t_mm"] * 7.85e-6, 2)\n                        bom.append({"item": f"Beam Bearing Stiffener PL{bearing_stiff[\'height_mm\']:.0f}×{bearing_stiff[\'width_mm\']:.0f}×{bearing_stiff[\'t_mm\']:.0f}", "qty": bearing_stiff["n_plates"], "length_mm": bearing_stiff["height_mm"], "width_mm": bearing_stiff["width_mm"], "thickness_mm": bearing_stiff["t_mm"], "weight_kg": wt_bs, "category": "PLATE"})\n\n                    bs_tag = f" + {bearing_stiff[\'n_pairs\']}×2 WebStiff" if bearing_stiff else ""\n                    g_tag = f" [{g_name}]" if g_name != cfg.steel_grade else ""\n                    res = SimpleWeldedResult(\n                        conn_type="SIMPLE_STIFF_SEAT",\n                        conn_title_fa=f"اتصال مفصلی با نشیمن تقویت\u200cشده ذوزنقه\u200cای ({n_s} سخت\u200cکننده)",\n                        demand=dem, electrode=el, fue_mpa=fue,\n                        steel_grade=g_name, fy_conn_mpa=fy_p, fu_conn_mpa=fu_p, gap_mm=gap,\n                        primary_spec=f"PL{w_seat:.0f}×{bs_mm:.0f}×{tp_sel:.0f} + {n_s}×Stiff({hs_mm:.0f}×{ts_sel:.0f}){bs_tag}{g_tag}",\n                        weld_spec=f"Col/Stiff: aw={aw_sel:.0f}mm (2-side) | Fix: aw={aw_fix:.0f}×{fix_len:.0f}mm",\n                        geometry={\n                            "w_seat_mm": w_seat, "bs_mm": bs_mm, "tp_mm": tp_sel,\n                            "n_stiffeners": n_s, "hs_mm": hs_mm, "ts_mm": ts_sel,\n                            "inner_gap_mm": inner_gap, "outer_ret_mm": round(outer_ret, 1),\n                            "gap_mm": gap, "N_mm": N_mm, "es_mm": round(es_mm, 1),\n                            "aw_col_mm": aw_sel, "aw_stiff_seat_mm": aw_sel,\n                            "top_angle": top_ang, "top_angle_len_mm": 100.0,\n                            "aw_fix_mm": aw_fix, "fix_len_mm": fix_len,\n                            "beam_bearing_stiffeners": bearing_stiff,\n                        },\n                        calcs={\n                            "bearing_N": {"N_mm": N_mm, "N_yield_mm": N_y, "N_crippling_mm": N_c, "governing": N_mode},\n                            "stiffener_plate": {"ts_buck_mm": round(ts_buck, 2), "ts_bear_mm": round(ts_bear, 2), "ts_sel_mm": ts_sel},\n                            "weld_col": {"model": weld_model, "y_bar_mm": round(y_bar, 2), "Aw_mm": round(aw_len, 1), "Ixw_mm3": round(ix_w, 1), "Sxw_mm2": round(sx_w, 1), "f_vy": round(f_vy, 2), "f_bz": round(f_bz, 2), "f_ru": round(f_ru, 2), "aw_req_mm": round(aw_req, 2)},\n                            "beam_bearing_stiffeners": bearing_stiff,\n                        },\n                        checks=checks, warnings=warns, seismic_notes=list(seis_notes), bom_items=bom,\n                    )\n                    last_res = res\n                    if res.all_checks_ok:\n                        score = wt_seat + wt_stiff + 0.15 * aw_sel + (5.0 if n_s == 2 else 0.0) + (25.0 if g_name != cfg.steel_grade else 0.0)\n                        if best is None or score < best[0]:\n                            best = (score, res)\n                        break\n            if best is not None:\n                return best[1]\n\n    if best is not None:\n        return best[1]\n    assert last_res is not None\n    last_res.warnings.append("نشیمن تقویت\u200cشده در سقف ضخامت ورق فعلی پاسخگو نشد؛ افزایش ضخامت یا مقطع تکیه\u200cگاه بررسی شود.")\n    return last_res\n\n\ndef choose_simple_conn_type(dem: SimpleConnectionDemand, cfg: SimpleWeldedConfig) -> str:\n    """تعیین تیپ اولیه اتصال مفصلی بر اساس توپولوژی (تیر-ستون / تیر-تیر / مورب) و شدت برش."""\n    if abs(dem.skew_angle_deg) > 3.0:\n        return cfg.strategy_skewed if cfg.strategy_skewed in ("SIMPLE_SKEW_TEE", "SIMPLE_2L") else "SIMPLE_SKEW_TEE"\n\n    if dem.support_kind == "BEAM_WEB":\n        strat = (cfg.strategy_beam_to_beam or "AUTO").upper()\n        if strat != "AUTO":\n            return strat\n        if dem.ru_kN <= 50.0 and dem.d_mm <= 220.0 and not dem.is_two_sided_web:\n            return "SIMPLE_1L"\n        return "SIMPLE_2L"\n\n    strat = (cfg.strategy_beam_to_col or "AUTO").upper()\n    if strat != "AUTO":\n        return strat\n    if dem.ru_kN >= 260.0 or dem.d_mm >= 450.0:\n        return "SIMPLE_STIFF_SEAT"\n    if dem.ru_kN >= 110.0:\n        return "SIMPLE_SEAT"\n    return "SIMPLE_2L"\n\n\ndef _make_st52_cfg(cfg: SimpleWeldedConfig) -> SimpleWeldedConfig:\n    import copy\n    c2 = copy.deepcopy(cfg)\n    c2.steel_grade = "ST52"\n    c2.fy_conn_mpa = 360.0\n    c2.fu_conn_mpa = 520.0\n    return c2\n\n\ndef design_simple_welded_connection(\n    dem: SimpleConnectionDemand,\n    cfg: SimpleWeldedConfig,\n    conn_type_override: Optional[str] = None,\n) -> SimpleWeldedResult:\n    """\n    طراحی هوشمند یک انتهای مفصلی با نردبان ارتقای خودکار در حالت AUTO تا هیچ اتصال قابل\u200cحلی NG نماند:\n      - تیر به تیر (عمود): 1L -> 2L -> TEE (برش خالص B!) -> ST52 -> STIFF_SEAT\n      - تیر به ستون / دیوار: 2L / SEAT -> STIFF_SEAT (۱ یا ۲ سخت\u200cکننده، تا bs=300mm و ST52)\n      - تیر مورب (>3°): SIMPLE_SKEW_TEE -> ST52 -> STIFF_SEAT\n    """\n    is_skew = abs(dem.skew_angle_deg) > 3.0\n    is_auto = (conn_type_override is None) and (\n        (is_skew and cfg.strategy_skewed.upper() == "SIMPLE_SKEW_TEE")\n        or (not is_skew and dem.support_kind == "BEAM_WEB" and cfg.strategy_beam_to_beam.upper() == "AUTO")\n        or (not is_skew and dem.support_kind != "BEAM_WEB" and cfg.strategy_beam_to_col.upper() == "AUTO")\n    )\n    chosen = (conn_type_override or choose_simple_conn_type(dem, cfg)).upper()\n\n    def _run_one(ct: str, c_use: SimpleWeldedConfig) -> SimpleWeldedResult:\n        if ct == "SIMPLE_SKEW_TEE":\n            return design_tee_web(dem, c_use, skew_override_deg=max(5.0, abs(dem.skew_angle_deg)))\n        if ct == "SIMPLE_TEE":\n            return design_tee_web(dem, c_use, skew_override_deg=0.0)\n        if ct == "SIMPLE_1L":\n            return design_single_angle_web(dem, c_use)\n        if ct == "SIMPLE_SEAT":\n            return design_unstiffened_seat(dem, c_use)\n        if ct == "SIMPLE_STIFF_SEAT":\n            return design_stiffened_seat(dem, c_use)\n        return design_double_angle_web(dem, c_use)\n\n    res = _run_one(chosen, cfg)\n    if res.all_checks_ok or not is_auto:\n        return res\n\n    candidates: List[Tuple[str, SimpleWeldedConfig, str]] = []\n    cfg52 = _make_st52_cfg(cfg) if cfg.fy_conn_mpa < 350.0 else cfg\n\n    if is_skew:\n        if cfg52 is not cfg:\n            candidates.append(("SIMPLE_SKEW_TEE", cfg52, "ارتقای خودکار سپری مورب به فولاد ST52"))\n        candidates.append(("SIMPLE_STIFF_SEAT", cfg52, "تغییر خودکار به نشیمن تقویت\u200cشده به دلیل برش سنگین"))\n    elif dem.support_kind == "BEAM_WEB":\n        if chosen == "SIMPLE_1L":\n            candidates.append(("SIMPLE_2L", cfg, "تغییر خودکار از نبشی تک (1L) به نبشی دوبل (2L)"))\n        if chosen != "SIMPLE_TEE":\n            candidates.append(("SIMPLE_TEE", cfg, "تغییر خودکار به سپری جان (½IPE — برش خالص در جوش B برای کاهش تنش جان تیر اصلی)"))\n        if cfg52 is not cfg:\n            candidates.append(("SIMPLE_TEE", cfg52, "تغییر خودکار به سپری جان (ST52)"))\n            candidates.append(("SIMPLE_2L", cfg52, "تغییر خودکار به نبشی دوبل جان (ST52)"))\n        candidates.append(("SIMPLE_STIFF_SEAT", cfg52, "تغییر خودکار به نشیمن تقویت\u200cشده برای برش سنگین"))\n    else:\n        if chosen == "SIMPLE_1L":\n            candidates.append(("SIMPLE_2L", cfg, "تغییر خودکار به نبشی دوبل (2L)"))\n        if chosen in ("SIMPLE_2L", "SIMPLE_1L"):\n            candidates.append(("SIMPLE_TEE", cfg, "تغییر خودکار به سپری جان (½IPE)"))\n            candidates.append(("SIMPLE_SEAT", cfg, "تغییر خودکار به نبشی نشیمن"))\n        candidates.append(("SIMPLE_STIFF_SEAT", cfg, "تغییر خودکار به نشیمن تقویت\u200cشده ذوزنقه\u200cای"))\n        if cfg52 is not cfg:\n            candidates.append(("SIMPLE_STIFF_SEAT", cfg52, "تغییر خودکار به نشیمن تقویت\u200cشده (ST52)"))\n\n    best_fail = res\n    for ct_next, cfg_next, reason in candidates:\n        cand = _run_one(ct_next, cfg_next)\n        if cand.all_checks_ok:\n            cand.warnings.insert(0, f"سوییچ هوشمند (AUTO): {reason} جهت تأمین D/C ≤ 1.0 انجام شد.")\n            return cand\n        if cand.max_dcr < best_fail.max_dcr:\n            best_fail = cand\n\n    return best_fail'
NEW_TYP_SKIP_DUMMY = '        if bm.name in excl or bm.label in excl:\n            continue\n        if bm.section_name.upper().strip() in ("B0", "NONE", "NULL", "DUMMY", "WALL"):\n            continue'
NEW_TYP_BEAM_SUP = '            else:\n                # ب) اتصال تیر فرعی به تیر اصلی در همان طبقه (فقط تیرهای واقعی با عمق >= 0.72 عمق تیر واردشونده؛ حذف تیرهای مجازی/دیوار مثل b0!)\n                cell_key = (int(math.floor(px / 2.0)), int(math.floor(py / 2.0)))\n                best_sup: Optional[Tuple[float, BeamData, float]] = None\n                for sb in story_beam_cells.get(bm.story, {}).get(cell_key, ()):\n                    if sb.name == bm.name:\n                        continue\n                    s_nm_up = sb.section_name.upper().strip()\n                    if s_nm_up in ("B0", "NONE", "NULL", "DUMMY", "WALL"):\n                        continue\n                    d_sb = sb.section.d if sb.section else 0.0\n                    if d_sb < 0.72 * sec.d:\n                        continue\n                    dist, t_par = _point_to_seg_dist_2d(px, py, sb.coord_i[0], sb.coord_i[1], sb.coord_j[0], sb.coord_j[1])\n                    if dist <= 0.25:\n                        sx_d = sb.coord_j[0] - sb.coord_i[0]\n                        sy_d = sb.coord_j[1] - sb.coord_i[1]\n                        sl = max(1e-6, math.hypot(sx_d, sy_d))\n                        dot = abs(ux_b * (sx_d / sl) + uy_b * (sy_d / sl))\n                        if dot > 0.94:\n                            continue\n                        sk = math.degrees(math.asin(min(1.0, dot)))\n                        rank = dist - 0.25 * d_sb - (0.06 if sb.pin_status == "Fixed" else 0.0)\n                        if best_sup is None or rank < best_sup[0]:\n                            best_sup = (rank, sb, sk)\n\n                if best_sup is not None:\n                    support_kind = "BEAM_WEB"\n                    is_coped = True\n                    _, sb, sk = best_sup\n                    ssec = sb.section\n                    smat = sb.material\n                    sup_name = sb.name\n                    sup_label = sb.label\n                    sup_sec_name = sb.section_name\n                    sup_t_mm = (ssec.tw * 1000.0) if (ssec and ssec.tw > 0) else 8.0\n                    sup_clear_h = ((ssec.d - 2.0 * ssec.tf) * 1000.0) if (ssec and ssec.d > 0) else 0.0\n                    sup_fy = (smat.fy / 1000.0) if (smat and smat.fy > 1000.0) else 240.0\n                    sup_fu = (smat.fu / 1000.0) if (smat and smat.fu > 1000.0) else 370.0\n                    skew_deg = round(sk, 1) if sk > 3.0 else 0.0\n                else:\n                    support_kind = "COL_BOX"\n                    is_coped = False\n                    sup_sec_name = "WALL_EMBED"\n                    sup_t_mm = max(15.0, round(sec.tw * 1000.0 * 1.25, 1))\n                    sup_clear_h = 0.0\n                    sup_clear_w = max(250.0, sec.bf * 1000.0 + 100.0)\n                    two_sided = False'
NEW_TYP_RUN = '    def run(\n        self,\n        snap: StructuralModelSnapshot,\n        limit_beams: int = 0,\n        excluded_beams: Optional[List[str]] = None,\n    ) -> SimpleTypificationSummary:\n        with debug_step("تشخیص توپولوژی و تیپ\u200cبندی اتصالات مفصلی جوشی", "SimpleTypifier"):\n            demands = detect_all_pinned_beam_ends(snap, self.cfg, limit_beams=limit_beams, excluded_beams=excluded_beams)\n            summary = SimpleTypificationSummary(config=self.cfg, total_pinned_ends=len(demands))\n            if not demands:\n                return summary\n\n            summary.total_beam_to_col_ends = sum(1 for d in demands if d.support_kind != "BEAM_WEB")\n            summary.total_beam_to_beam_ends = sum(1 for d in demands if d.support_kind == "BEAM_WEB")\n            summary.total_skewed_ends = sum(1 for d in demands if abs(d.skew_angle_deg) > 3.0)\n            summary.total_braced_bay_ends = sum(1 for d in demands if d.in_braced_bay)\n\n            # ۱) گروه\u200cبندی عملیاتی کارگاهی: تجمیع ستون\u200cها + سطل زاویه ۱۵°/۳۰°/۴۵°\n            buckets: Dict[Tuple[str, str, bool, int], List[SimpleConnectionDemand]] = {}\n            for d in demands:\n                ekey = f"{d.beam_name}@{d.end_tag}"\n                summary.end_demands[ekey] = d\n                sup_grp = "BEAM_WEB" if d.support_kind == "BEAM_WEB" else "COLUMN"\n                ang = abs(d.skew_angle_deg)\n                sk_bkt = 0 if ang <= 3.0 else (15 if ang <= 18.0 else (30 if ang <= 35.0 else 45))\n                bkey = (sup_grp, d.beam_section, d.is_coped_top, sk_bkt)\n                buckets.setdefault(bkey, []).append(d)\n\n            tol = max(0.35, float(self.cfg.force_ratio_merge_tol))\n            max_k = max(1, min(2, int(self.cfg.max_types_per_group)))\n            raw_groups: List[Tuple[Tuple[str, str, bool, int], List[SimpleConnectionDemand], SimpleWeldedResult]] = []\n\n            for bkey in sorted(buckets.keys()):\n                sup_grp, bsec, is_coped, sk_bkt = bkey\n                items = sorted(buckets[bkey], key=lambda x: x.ru_kN)\n                clusters: List[List[SimpleConnectionDemand]] = []\n                for it in items:\n                    if not clusters:\n                        clusters.append([it])\n                    else:\n                        base_ru = max(1.0, clusters[-1][0].ru_kN)\n                        if (it.ru_kN - base_ru) / base_ru <= tol or len(clusters) >= max_k:\n                            clusters[-1].append(it)\n                        else:\n                            clusters.append([it])\n\n                for cl in clusters:\n                    gov = max(cl, key=lambda x: x.ru_kN)\n                    env = copy.deepcopy(gov)\n                    env.ru_kN = max(x.ru_kN for x in cl)\n                    sup_ts = sorted(x.support_t_mm for x in cl)\n                    env.support_t_mm = sup_ts[min(len(sup_ts) - 1, int(0.10 * len(sup_ts)))]\n                    sup_ws = sorted(x.support_clear_w_mm for x in cl)\n                    env.support_clear_w_mm = sup_ws[min(len(sup_ws) - 1, int(0.10 * len(sup_ws)))]\n                    valid_hs = sorted(x.support_clear_h_mm for x in cl if x.support_clear_h_mm >= 0.70 * env.d_mm)\n                    if valid_hs:\n                        env.support_clear_h_mm = valid_hs[min(len(valid_hs) - 1, int(0.10 * len(valid_hs)))]\n                    elif env.support_kind != "BEAM_WEB":\n                        env.support_clear_h_mm = 0.0\n                    env.skew_angle_deg = max(x.skew_angle_deg for x in cl)\n                    env.is_two_sided_web = any(x.is_two_sided_web for x in cl)\n                    env.in_braced_bay = any(x.in_braced_bay for x in cl)\n\n                    res = design_simple_welded_connection(env, self.cfg, conn_type_override=None)\n                    raw_groups.append((bkey, cl, res))\n\n            # ۲) تجمیع هوشمند کارگاهی (Shop Detail Consolidation):\n            # هر دو گروه با جزئیات اجرایی دقیقاً یکسان (نوع، مشخصات قطعه، جوش، برش بال و سطل زاویه) در یک دیتیل واحد ادغام می\u200cشوند!\n            consolidated: Dict[Tuple[str, str, bool, int, str, str], Tuple[List[SimpleConnectionDemand], SimpleWeldedResult]] = {}\n            for (sup_grp, bsec, is_coped, sk_bkt), cl, res in raw_groups:\n                ckey = (res.conn_type, sup_grp, is_coped, sk_bkt, res.primary_spec, res.weld_spec)\n                if ckey in consolidated:\n                    prev_cl, prev_res = consolidated[ckey]\n                    merged_cl = prev_cl + cl\n                    keep_res = res if res.demand.ru_kN >= prev_res.demand.ru_kN else prev_res\n                    consolidated[ckey] = (merged_cl, keep_res)\n                else:\n                    consolidated[ckey] = (list(cl), res)\n\n            prefix_counters: Dict[str, int] = {}\n            ordered_items = sorted(consolidated.items(), key=lambda kv: (-len(kv[1][0]), kv[0][0], kv[0][4]))\n            for (actual_ctype, sup_grp, is_coped, sk_bkt, _, _), (cl, res) in ordered_items:\n                pref = SIMPLE_TYPE_PREFIX.get(actual_ctype, "SIMP")\n                prefix_counters[pref] = prefix_counters.get(pref, 0) + 1\n                tid = f"{pref}-T{prefix_counters[pref]}"\n                res.type_id = tid\n                gov = max(cl, key=lambda x: x.ru_kN)\n                secs_u = sorted(set(x.beam_section for x in cl))\n                sec_lbl = secs_u[0] if len(secs_u) == 1 else f"{secs_u[0]} (+{len(secs_u)-1})"\n                end_keys = [f"{x.beam_name}@{x.end_tag}" for x in cl]\n                tags = [f"{x.story}:{x.beam_label}({x.end_tag})" for x in cl]\n                stories_u = sorted(set(x.story for x in cl))\n\n                grp = SimpleTypeGroup(\n                    type_id=tid, conn_type=actual_ctype, conn_title_fa=res.conn_title_fa,\n                    beam_section=sec_lbl, support_kind=res.demand.support_kind, is_coped_top=is_coped,\n                    skew_bucket_deg=sk_bkt,\n                    member_end_keys=end_keys, member_tags=tags, stories=stories_u,\n                    governing_end_key=f"{gov.beam_name}@{gov.end_tag}",\n                    governing_tag=f"{gov.story}:{gov.beam_label}({gov.end_tag})",\n                    min_ru_kN=min(x.ru_kN for x in cl),\n                    max_ru_kN=max(x.ru_kN for x in cl),\n                    design_result=res,\n                )\n                summary.types.append(grp)\n                for x in cl:\n                    ek = f"{x.beam_name}@{x.end_tag}"\n                    summary.end_to_type_id[ek] = tid\n                    summary.beam_to_end_types.setdefault(x.beam_name, {})[x.end_tag] = tid\n\n            summary.types.sort(key=lambda g: (-g.end_count, g.type_id))\n            summary.total_types = len(summary.types)\n            summary.passed_types = sum(1 for g in summary.types if g.design_result and g.design_result.all_checks_ok)\n            summary.failed_types = summary.total_types - summary.passed_types\n            self.log.info(\n                f"تیپ\u200cبندی اتصالات مفصلی کامل شد -> {summary.total_pinned_ends} انتهای مفصلی "\n                f"(ستون/دیوار: {summary.total_beam_to_col_ends} | تیر-تیر: {summary.total_beam_to_beam_ends} | مورب: {summary.total_skewed_ends}) "\n                f"=> {summary.total_types} تیپ ({summary.reduction_pct:.1f}% کاهش تنوع | قبول: {summary.passed_types} | بررسی: {summary.failed_types})"\n            )\n            return summary'
OLD_SIMPLE_GRID_HTML = '            <div class="grid-5-7">\n              <div class="card">\n                <div class="card-title">\n                  <span>فهرست تیپ\u200cهای اتصال مفصلی جوشی</span>\n                  <div class="toolbar">\n                    <select id="filterSimpleType" onchange="SimpleUI.renderTypesTable()" style="width:115px;">\n                      <option value="ALL">همه تیپ\u200cها</option>\n                      <option value="SIMPLE_2L">نبشی دوبل (2L)</option>\n                      <option value="SIMPLE_1L">نبشی تک (1L)</option>\n                      <option value="SIMPLE_TEE">سپری ½IPE</option>\n                      <option value="SIMPLE_SKEW_TEE">سپری مورب</option>\n                      <option value="SIMPLE_SEAT">نبشی نشیمن</option>\n                      <option value="SIMPLE_STIFF_SEAT">نشیمن سخت\u200cشده</option>\n                    </select>\n                    <input type="text" id="searchSimpleTypes" placeholder="جستجوی تیپ یا مقطع..." oninput="SimpleUI.renderTypesTable()" style="width:140px;" />\n                  </div>\n                </div>\n                <div class="table-wrap tall">\n                  <table>\n                    <thead><tr><th style="width:26px;"></th><th>شناسه</th><th>نوع</th><th>مقطع</th><th>تکیه\u200cگاه</th><th>تعداد</th><th>DCR</th><th>وضعیت</th></tr></thead>\n                    <tbody id="tblSimpleTypesBody"><tr><td colspan="8" style="text-align:center;color:var(--muted)">دکمه «▶ اجرای طراحی و تیپ\u200cبندی مفصلی» را بزنید.</td></tr></tbody>\n                  </table>\n                </div>\n              </div>\n\n              <div class="card" style="display:flex;flex-direction:column;gap:10px;">\n                <div class="card-title"><span id="selSimpleTitle">نمای ۲بعدی / ۳بعدی و کنترل\u200cهای اتصال مفصلی</span><span id="selSimpleMeta" style="font-size:11px;color:var(--muted);"></span></div>\n                <div id="simpleConnViewBox" class="svg-box" style="height:350px;"><span style="color:var(--muted)">روی یکی از تیپ\u200cهای جدول کلیک کنید</span></div>\n                <div class="table-wrap" style="max-height:210px;">\n                  <table>\n                    <thead><tr><th>عنوان کنترل آیین\u200cنامه\u200cای (LRFD — اصغری / مبحث ۱۰)</th><th>بند</th><th>نیاز</th><th>ظرفیت</th><th>D/C</th><th>وضعیت</th></tr></thead>\n                    <tbody id="tblSimpleChecks"></tbody>\n                  </table>\n                </div>\n                <ul id="simpleWarnsList" class="warn-list"></ul>\n              </div>\n            </div>'
NEW_SIMPLE_GRID_HTML = '            <!-- نمای ۳بعدی / ۲بعدی تمام\u200cعرض با هدر تمیز و دکمه\u200cهای پلان و کشوی همبرگری جدول -->\n            <div class="card" style="display:flex;flex-direction:column;gap:8px;">\n              <div class="card-title" style="flex-wrap:wrap;gap:8px;">\n                <span id="selSimpleTitle" style="font-size:13.5px;">نمای ۳بعدی / ۲بعدی اتصال مفصلی جوشی</span>\n                <div class="toolbar">\n                  <button class="btn btn-sm btn-primary" onclick="SimpleUI.locateSelectedOnPlan()" title="مشاهده دقیق تمام موقعیت\u200cهای این تیپ روی نقشه پلان طبقات">📍 نمایش این تیپ روی پلان</button>\n                  <button class="btn btn-sm" id="btnToggleSimpleTable" onclick="SimpleUI.toggleTypesDrawer()" title="بستن یا باز کردن جدول فهرست تیپ\u200cها">☰ بستن جدول تیپ\u200cها</button>\n                </div>\n              </div>\n              <div id="selSimpleMeta" style="font-size:11.5px;color:var(--accent);background:var(--bg-elev);padding:5px 10px;border-radius:6px;border:1px solid var(--border);direction:ltr;text-align:right;">روی یکی از تیپ\u200cهای جدول زیر کلیک کنید</div>\n              <div id="simpleConnViewBox" class="svg-box" style="height:430px;"><span style="color:var(--muted)">روی یکی از تیپ\u200cهای جدول کلیک کنید</span></div>\n            </div>\n\n            <!-- ردیف پایین: فهرست تیپ\u200cها (قابل جمع\u200cشدن با دکمه ☰) کنار جدول کنترل\u200cهای LRFD بدون بریدگی و اسکرول افقی -->\n            <div id="simpleBottomGrid" style="display:grid;grid-template-columns:1.05fr 0.95fr;gap:12px;align-items:start;">\n              <div id="simpleTypesCard" class="card">\n                <div class="card-title" style="flex-wrap:wrap;gap:6px;">\n                  <span>فهرست تیپ\u200cهای مفصلی</span>\n                  <div class="toolbar">\n                    <select id="filterSimpleType" onchange="SimpleUI.renderTypesTable()" style="width:118px;">\n                      <option value="ALL">همه تیپ\u200cها</option>\n                      <option value="SIMPLE_2L">نبشی دوبل (2L)</option>\n                      <option value="SIMPLE_1L">نبشی تک (1L)</option>\n                      <option value="SIMPLE_TEE">سپری ½IPE</option>\n                      <option value="SIMPLE_SKEW_TEE">سپری مورب</option>\n                      <option value="SIMPLE_SEAT">نبشی نشیمن</option>\n                      <option value="SIMPLE_STIFF_SEAT">نشیمن سخت\u200cشده</option>\n                    </select>\n                    <input type="text" id="searchSimpleTypes" placeholder="فیلتر تیپ/مقطع..." oninput="SimpleUI.renderTypesTable()" style="width:130px;" />\n                  </div>\n                </div>\n                <div class="table-wrap" style="max-height:360px;">\n                  <table>\n                    <thead><tr><th style="width:24px;"></th><th>شناسه</th><th>نوع</th><th>مقطع</th><th>تعداد</th><th>DCR</th><th>وضعیت</th><th style="width:36px;">پلان</th></tr></thead>\n                    <tbody id="tblSimpleTypesBody"><tr><td colspan="8" style="text-align:center;color:var(--muted)">دکمه «▶ اجرای طراحی و تیپ\u200cبندی مفصلی» را بزنید.</td></tr></tbody>\n                  </table>\n                </div>\n              </div>\n\n              <div class="card" style="display:flex;flex-direction:column;gap:8px;">\n                <div class="card-title"><span>کنترل\u200cهای آیین\u200cنامه\u200cای LRFD (اصغری / مبحث ۱۰)</span></div>\n                <div class="table-wrap" style="max-height:290px;">\n                  <table>\n                    <thead><tr><th>عنوان کنترل</th><th>بند</th><th>نیاز</th><th>ظرفیت</th><th>D/C</th><th>وضعیت</th></tr></thead>\n                    <tbody id="tblSimpleChecks"></tbody>\n                  </table>\n                </div>\n                <ul id="simpleWarnsList" class="warn-list"></ul>\n              </div>\n            </div>'
PLAN_BANNER_HTML = '        <div id="planHighlightBanner" class="card" style="display:none;border-color:#facc15;background:rgba(250,204,21,0.10);padding:8px 12px;margin-bottom:8px;">\n          <div class="toolbar" style="justify-content:space-between;flex-wrap:wrap;gap:8px;">\n            <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">\n              <span id="planHlTitle" style="font-weight:800;color:#facc15;font-size:12.5px;"></span>\n              <div id="planHlStories" class="toolbar" style="gap:4px;"></div>\n            </div>\n            <button class="btn btn-sm btn-danger" onclick="App.clearPlanHighlight()">✖ پاک کردن هایلایت</button>\n          </div>\n        </div>\n        <div class="card">'


def _read_lf(p: Path) -> str:
    return p.read_bytes().decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")


def _write_lf(p: Path, text: str) -> None:
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def _patch(rel_path: str, transform_fn, check_python: bool = False) -> None:
    p = Path(rel_path)
    if not p.exists():
        print(f"[SKIP] فایل یافت نشد: {rel_path}")
        return
    orig = _read_lf(p)
    upd, notes = transform_fn(orig)
    if upd == orig:
        print(f"[OK  ] {rel_path}: قبلاً اعمال شده است.")
        return
    bak = p.with_suffix(p.suffix + ".simpv2.bak")
    if not bak.exists():
        bak.write_bytes(p.read_bytes())
    _write_lf(p, upd)
    if check_python:
        try:
            py_compile.compile(str(p), doraise=True)
        except Exception as exc:
            _write_lf(p, orig)
            raise RuntimeError(f"خطای سینتکس در {rel_path} (بازگردانی شد): {exc}") from exc
    print(f"[DONE] {rel_path}: {', '.join(notes)}")


def _patch_simple_welded(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if "def _make_st52_cfg(" not in text:
        pat = re.compile(r"def design_stiffened_seat\([\s\S]*$", re.MULTILINE)
        if pat.search(text):
            text = pat.sub(lambda _: NEW_STIFF_SEAT_AND_AUTO + "\n", text, count=1)
            notes.append("upgraded design_stiffened_seat (ST52 + bs<=300mm) & full AUTO escalation ladder")
    return text, notes


def _patch_simple_typifier(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if '"B0", "NONE", "NULL"' not in text:
        old_excl = "        if bm.name in excl or bm.label in excl:\n            continue"
        if old_excl in text:
            text = text.replace(old_excl, NEW_TYP_SKIP_DUMMY, 1)
            notes.append("skipped dummy/virtual ETABS beams (b0/NONE)")

        pat_sup = re.compile(
            r"            else:\n                # ب\) اتصال تیر فرعی به تیر اصلی در همان طبقه[\s\S]*?sup_t_mm = max\(10\.0, sec\.tw \* 1000\.0\)",
            re.MULTILINE,
        )
        if pat_sup.search(text):
            text = pat_sup.sub(lambda _: NEW_TYP_BEAM_SUP, text, count=1)
            notes.append("fixed BEAM_WEB support depth filter (>=0.72*d) & WALL_EMBED fallback")

    if "Shop Detail Consolidation" not in text:
        pat_run = re.compile(r"    def run\([\s\S]*?(?=\n    def merge_types\()", re.MULTILINE)
        if pat_run.search(text):
            text = pat_run.sub(lambda _: NEW_TYP_RUN + "\n", text, count=1)
            notes.append("enabled true AUTO fallback (override=None) + shop-detail consolidation")
    return text, notes


def _patch_html(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    # ۱) چیدمان جدید تمام‌عرض ۳بعدی بالا + جدول/کنترل پایین + دکمه همبرگری ☰ و 📍 روی پلان
    if 'id="simpleBottomGrid"' not in text and OLD_SIMPLE_GRID_HTML in text:
        text = text.replace(OLD_SIMPLE_GRID_HTML, NEW_SIMPLE_GRID_HTML, 1)
        notes.append("upgraded Menu 3 Simple layout (full-width 3D top + collapsible drawer + locate-on-plan)")

    # ۲) مقادیر پیش‌فرض بهینه برای کاهش تنوع تیپ‌های فرعی (تلرانس 45%، سقف 1 تیپ/گروه)
    if 'id="simpTolPct" value="20"' in text:
        text = text.replace('id="simpTolPct" value="20"', 'id="simpTolPct" value="45"', 1)
        text = text.replace('id="simpMaxTypes" value="3"', 'id="simpMaxTypes" value="1"', 1)
        notes.append("tuned default simple typification consolidation (tol=45%, max=1)")

    # ۳) دکمه 📍 نمایش روی پلان در بخش اتصالات صلب منوی ۳ هم اضافه شود!
    old_rigid_title = '<div class="card-title"><span id="selTypeTitle">نمای ۳بعدی / ۲بعدی و جزئیات کنترل‌های تیپ</span><span id="selTypeMeta" style="font-size:11px;color:var(--muted);"></span></div>'
    new_rigid_title = (
        '<div class="card-title" style="flex-wrap:wrap;gap:6px;"><span id="selTypeTitle">نمای ۳بعدی / ۲بعدی و جزئیات کنترل‌های تیپ</span>'
        '<div class="toolbar"><span id="selTypeMeta" style="font-size:11px;color:var(--muted);"></span>'
        '<button class="btn btn-sm btn-primary" onclick="App.locateSelectedRigidOnPlan()">📍 روی پلان</button></div></div>'
    )
    if "locateSelectedRigidOnPlan" not in text and old_rigid_title in text:
        text = text.replace(old_rigid_title, new_rigid_title, 1)
        notes.append("added locate-on-plan button to Rigid connections too")

    # ۴) بنر هایلایت تیپ و پرش بین طبقات در منوی ۴ (پلان طبقات)
    if 'id="planHighlightBanner"' not in text:
        anchor_fp = '        <div class="card">\n          <div id="floorPlanSvg"'
        if anchor_fp in text:
            text = text.replace(anchor_fp, PLAN_BANNER_HTML + '\n          <div id="floorPlanSvg"', 1)
            notes.append("added golden highlight & story-jump banner to Menu 4 Floor Plan")

    return text, notes


def _patch_simple_ui(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    # ۱) به‌روزرسانی ردیف جدول تیپ‌های مفصلی با ستون 📍 پلان و بدون ستون تکیه‌گاه اضافی برای جلوگیری از اسکرول افقی
    old_tr = """      return `<tr class="${sel}" id="tr-simp-${t.type_id}" onclick="SimpleUI.selectType('${t.type_id}')">
        <td onclick="event.stopPropagation()"><input type="checkbox" ${chk} onchange="SimpleUI.toggleMerge('${t.type_id}', this.checked)"/></td>
        <td class="ltr" style="font-weight:800;color:var(--accent);">${t.type_id}</td>
        <td>${_ctypeBadge(t.conn_type)}${flags ? ` <span class="pill info" style="font-size:10px;padding:1px 4px;">${flags}</span>` : ''}</td>
        <td class="ltr">${t.beam_section}</td>
        <td style="font-size:11px;">${_supLabelFa(t.support_kind)}</td>
        <td class="num">${t.end_count}</td>
        <td class="num">${t.max_dcr}</td>
        <td>${t.all_checks_ok ? '<span class="pill ok">PASS</span>' : '<span class="pill bad">CHECK</span>'}</td>
      </tr>`;"""

    new_tr = """      return `<tr class="${sel}" id="tr-simp-${t.type_id}" onclick="SimpleUI.selectType('${t.type_id}')">
        <td onclick="event.stopPropagation()"><input type="checkbox" ${chk} onchange="SimpleUI.toggleMerge('${t.type_id}', this.checked)"/></td>
        <td class="ltr" style="font-weight:800;color:var(--accent);">${t.type_id}</td>
        <td title="${_supLabelFa(t.support_kind)}">${_ctypeBadge(t.conn_type)}${flags ? ` <span class="pill info" style="font-size:10px;padding:1px 4px;">${flags}</span>` : ''}</td>
        <td class="ltr" style="font-size:11.5px;">${t.beam_section}</td>
        <td class="num">${t.end_count}</td>
        <td class="num">${t.max_dcr}</td>
        <td>${t.all_checks_ok ? '<span class="pill ok">PASS</span>' : '<span class="pill bad">CHECK</span>'}</td>
        <td onclick="event.stopPropagation()" style="text-align:center;"><button class="btn btn-sm" style="padding:2px 6px;font-size:11px;" title="نمایش موقعیت‌های ${t.type_id} روی پلان طبقات" onclick="SimpleUI.locateTypeOnPlan('${t.type_id}')">📍</button></td>
      </tr>`;"""

    if "locateTypeOnPlan(" not in text and old_tr in text:
        text = text.replace(old_tr, new_tr, 1)
        notes.append("added 📍 locate-on-plan button to every simple type row")

    # ۲) افزودن توابع toggleTypesDrawer, locateTypeOnPlan, locateSelectedOnPlan
    if "function toggleTypesDrawer(" not in text:
        old_ret = """  return {
    runDesign,
    renderTypesTable,
    selectType,
    toggleMerge,
    mergeSelected,
    drawSimpleConnectionSVG,
  };"""
        new_ret = """  let _tableCollapsed = false;
  function toggleTypesDrawer() {
    _tableCollapsed = !_tableCollapsed;
    const card = $('simpleTypesCard');
    const grid = $('simpleBottomGrid');
    const btn = $('btnToggleSimpleTable');
    if (card) card.style.display = _tableCollapsed ? 'none' : '';
    if (grid) grid.style.gridTemplateColumns = _tableCollapsed ? '1fr' : '1.05fr 0.95fr';
    if (btn) btn.textContent = _tableCollapsed ? '☰ باز کردن جدول تیپ‌ها' : '☰ بستن جدول تیپ‌ها';
  }

  function locateTypeOnPlan(tid) {
    const grp = st.types.find((t) => t.type_id === tid);
    if (!grp) return;
    if (window.App && typeof window.App.locateTypeOnPlan === 'function') {
      window.App.locateTypeOnPlan(grp.type_id, grp.stories || [], 'simple', `${grp.primary_spec} | ${grp.end_count} انتها`);
    }
  }

  function locateSelectedOnPlan() {
    if (!st.selectedTypeId) {
      _toast('ابتدا یکی از تیپ‌ها را از جدول انتخاب کنید.', 'err');
      return;
    }
    locateTypeOnPlan(st.selectedTypeId);
  }

  return {
    runDesign,
    renderTypesTable,
    selectType,
    toggleMerge,
    mergeSelected,
    toggleTypesDrawer,
    locateTypeOnPlan,
    locateSelectedOnPlan,
    drawSimpleConnectionSVG,
  };"""
        if old_ret in text:
            text = text.replace(old_ret, new_ret, 1)
            notes.append("added toggleTypesDrawer() & locateTypeOnPlan() to SimpleUI")

    return text, notes


def _patch_svg_drawers(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if "highlightTypeId = ''" not in text:
        text = text.replace(
            "function drawFloorPlan(plan, colorMode = 'type', beamFilter = 'ALL') {",
            "function drawFloorPlan(plan, colorMode = 'type', beamFilter = 'ALL', highlightTypeId = '') {",
            1,
        )
        old_loop_body = """      const strokeW = isFixed ? sw * 1.35 : (isSemiPinned ? sw * 1.15 : (hasSimple ? sw * 0.95 : sw * 0.72));
      beamsSvg += `<g class="plan-el" data-tip="${tip.replace(/"/g, '&quot;')}">
        <line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="${col}" stroke-width="${strokeW.toFixed(4)}" stroke-linecap="round" ${dash}/>`;

      const pinI = isPurePinned || bm.pin_status === 'Pinned-Start';
      const pinJ = isPurePinned || bm.pin_status === 'Pinned-End';
      if (pinI && blen > pinOff * 2.2) {
        beamsSvg += `<circle cx="${(x1 + ux * pinOff).toFixed(3)}" cy="${(y1 + uy * pinOff).toFixed(3)}" r="${pinR.toFixed(3)}" fill="#0b1120" stroke="${col}" stroke-width="${(sw * 0.35).toFixed(4)}"/>`;
      }
      if (pinJ && blen > pinOff * 2.2) {
        beamsSvg += `<circle cx="${(x2 - ux * pinOff).toFixed(3)}" cy="${(y2 - uy * pinOff).toFixed(3)}" r="${pinR.toFixed(3)}" fill="#0b1120" stroke="${col}" stroke-width="${(sw * 0.35).toFixed(4)}"/>`;
      }

      if (tagText) {
        const fsz = hasSimple && !bm.type_id ? fs * 0.68 : fs * 0.80;
        beamsSvg += `<text x="${(x1 + x2) / 2}" y="${(y1 + y2) / 2 - sw * 1.3}" text-anchor="middle" fill="${col}" font-size="${fsz.toFixed(4)}" font-weight="700" font-family="Consolas">${tagText}</text>`;
      }
      beamsSvg += `</g>`;"""

        new_loop_body = """      // حالت هایلایت هوشمند یک تیپ مشخص (صلب یا مفصلی) روی پلان
      const hl = (highlightTypeId || '').trim();
      const matchRigid = hl && bm.type_id === hl;
      const matchI = hl && bm.simple_type_i === hl;
      const matchJ = hl && bm.simple_type_j === hl;
      const isMatch = Boolean(matchRigid || matchI || matchJ);
      const grpOpacity = hl ? (isMatch ? '1' : '0.14') : '1';
      const drawCol = isMatch ? '#facc15' : col;
      const strokeW = isMatch
        ? sw * 2.15
        : (isFixed ? sw * 1.35 : (isSemiPinned ? sw * 1.15 : (hasSimple ? sw * 0.95 : sw * 0.72)));

      beamsSvg += `<g class="plan-el" opacity="${grpOpacity}" data-tip="${tip.replace(/"/g, '&quot;')}">
        ${isMatch ? `<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="#facc15" stroke-opacity="0.32" stroke-width="${(sw * 4.4).toFixed(4)}" stroke-linecap="round"/>` : ''}
        <line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="${drawCol}" stroke-width="${strokeW.toFixed(4)}" stroke-linecap="round" ${isMatch ? '' : dash}/>`;

      const pinI = isPurePinned || bm.pin_status === 'Pinned-Start';
      const pinJ = isPurePinned || bm.pin_status === 'Pinned-End';
      if (pinI && blen > pinOff * 2.2) {
        const cxI = (x1 + ux * pinOff).toFixed(3), cyI = (y1 + uy * pinOff).toFixed(3);
        if (matchI) beamsSvg += `<circle cx="${cxI}" cy="${cyI}" r="${(pinR * 2.3).toFixed(3)}" fill="rgba(250,204,21,0.28)" stroke="#facc15" stroke-width="${(sw * 0.45).toFixed(4)}"/>`;
        beamsSvg += `<circle cx="${cxI}" cy="${cyI}" r="${(matchI ? pinR * 1.25 : pinR).toFixed(3)}" fill="${matchI ? '#facc15' : '#0b1120'}" stroke="${drawCol}" stroke-width="${(sw * 0.35).toFixed(4)}"/>`;
      }
      if (pinJ && blen > pinOff * 2.2) {
        const cxJ = (x2 - ux * pinOff).toFixed(3), cyJ = (y2 - uy * pinOff).toFixed(3);
        if (matchJ) beamsSvg += `<circle cx="${cxJ}" cy="${cyJ}" r="${(pinR * 2.3).toFixed(3)}" fill="rgba(250,204,21,0.28)" stroke="#facc15" stroke-width="${(sw * 0.45).toFixed(4)}"/>`;
        beamsSvg += `<circle cx="${cxJ}" cy="${cyJ}" r="${(matchJ ? pinR * 1.25 : pinR).toFixed(3)}" fill="${matchJ ? '#facc15' : '#0b1120'}" stroke="${drawCol}" stroke-width="${(sw * 0.35).toFixed(4)}"/>`;
      }

      if (tagText && (!hl || isMatch)) {
        const fsz = isMatch ? fs * 0.96 : (hasSimple && !bm.type_id ? fs * 0.68 : fs * 0.80);
        beamsSvg += `<text x="${(x1 + x2) / 2}" y="${(y1 + y2) / 2 - sw * 1.5}" text-anchor="middle" fill="${drawCol}" font-size="${fsz.toFixed(4)}" font-weight="800" font-family="Consolas">${isMatch ? hl : tagText}</text>`;
      }
      beamsSvg += `</g>`;"""

        if old_loop_body in text:
            text = text.replace(old_loop_body, new_loop_body, 1)
            notes.append("added glowing gold per-end highlighting & dimming to SVGDrawers.drawFloorPlan")
    return text, notes


def _patch_app_js(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    if "planHighlight:" not in text:
        text = text.replace(
            "    planCurVB: null,",
            "    planCurVB: null,\n    planHighlight: null, // { typeId, stories, kind, meta }",
            1,
        )
        notes.append("added state.planHighlight")

    old_rfp = """  function renderFloorPlan() {
    if (!state.planData) return;
    const mode = $('selPlanColorMode') ? $('selPlanColorMode').value : 'type';
    const bFilter = $('selPlanBeamFilter') ? $('selPlanBeamFilter').value : 'ALL';
    const res = SVGDrawers.drawFloorPlan(state.planData, mode, bFilter);
    state.planBaseVB = { ...res.viewBox };
    state.planCurVB = { ...res.viewBox };
    ThreeViewers.show2DZoomable('floorPlanSvg', res.html, (el) => bindTooltips(el));

    const nRigid = state.planData.beams.filter((b) => b.type_id).length;
    const nSimp = state.planData.beams.filter((b) => b.simple_type_label).length;
    $('planLegendStats').textContent = `طبقه ${state.planData.story} | تیرها: ${state.planData.beams.length} (صلب: ${nRigid} | مفصلی: ${nSimp}) | گره‌ها: ${state.planData.joints.length}`;
  }"""

    new_rfp = """  function renderFloorPlan() {
    if (!state.planData) return;
    const mode = $('selPlanColorMode') ? $('selPlanColorMode').value : 'type';
    const bFilter = $('selPlanBeamFilter') ? $('selPlanBeamFilter').value : 'ALL';
    const hlId = state.planHighlight ? state.planHighlight.typeId : '';
    const res = SVGDrawers.drawFloorPlan(state.planData, mode, bFilter, hlId);
    state.planBaseVB = { ...res.viewBox };
    state.planCurVB = { ...res.viewBox };
    ThreeViewers.show2DZoomable('floorPlanSvg', res.html, (el) => bindTooltips(el));

    const nRigid = state.planData.beams.filter((b) => b.type_id).length;
    const nSimp = state.planData.beams.filter((b) => b.simple_type_label).length;
    $('planLegendStats').textContent = `طبقه ${state.planData.story} | تیرها: ${state.planData.beams.length} (صلب: ${nRigid} | مفصلی: ${nSimp}) | گره‌ها: ${state.planData.joints.length}`;

    // بروزرسانی بنر طلایی هایلایت تیپ و دکمه‌های پرش بین طبقات
    const ban = $('planHighlightBanner');
    if (ban) {
      if (state.planHighlight) {
        ban.style.display = 'block';
        const onStoryCnt = state.planData.beams.reduce((acc, b) => {
          if (b.type_id === hlId) return acc + 1;
          return acc + (b.simple_type_i === hlId ? 1 : 0) + (b.simple_type_j === hlId ? 1 : 0);
        }, 0);
        $('planHlTitle').textContent = `📍 موقعیت تیپ ${hlId} (${state.planHighlight.meta || ''}) — در طبقه ${state.planData.story}: ${onStoryCnt} مورد`;
        const stList = state.planHighlight.stories || [];
        $('planHlStories').innerHTML = stList.slice(0, 14).map((s) =>
          `<button class="btn btn-sm ${s === state.planData.story ? 'btn-warn' : ''}" style="padding:2px 7px;font-size:11px;" onclick="App.loadFloorPlan('${s.replace(/'/g, "\\'")}')">${s}</button>`
        ).join('') + (stList.length > 14 ? `<span style="font-size:11px;color:var(--muted);">+${stList.length - 14} طبقه دیگر</span>` : '');
      } else {
        ban.style.display = 'none';
      }
    }
  }

  async function locateTypeOnPlan(typeId, stories = [], kind = 'simple', meta = '') {
    state.planHighlight = { typeId, stories, kind, meta };
    // پرش خودکار به منوی ۴ (پلان طبقات) و فعال‌سازی فیلتر مناسب
    const navBtn = document.querySelector('.nav-btn[data-page="floorplan"]');
    if (navBtn) navBtn.click();
    if ($('selPlanBeamFilter')) $('selPlanBeamFilter').value = 'ALL';
    const targetStory = (stories && stories.length) ? stories[0] : null;
    await loadFloorPlan(targetStory);
    if ($('selPlanStory') && targetStory) $('selPlanStory').value = targetStory;
    toast(`تیپ ${typeId} روی پلان طبقه ${targetStory || ''} هایلایت شد.`);
  }

  function locateSelectedRigidOnPlan() {
    const grp = state.typesData.find((t) => t.type_id === state.selectedTypeId);
    if (!grp) { toast('ابتدا یک تیپ صلب از جدول انتخاب کنید.', 'err'); return; }
    locateTypeOnPlan(grp.type_id, grp.stories || [], 'rigid', `${grp.conn_type} | ${grp.member_count} تیر`);
  }

  function clearPlanHighlight() {
    state.planHighlight = null;
    renderFloorPlan();
  }"""

    if "async function locateTypeOnPlan(" not in text and old_rfp in text:
        text = text.replace(old_rfp, new_rfp, 1)
        notes.append("added locateTypeOnPlan(), locateSelectedRigidOnPlan() & clearPlanHighlight()")

    if "locateTypeOnPlan," not in text:
        text = text.replace(
            "loadFloorPlan, renderFloorPlan, resetPlanZoom, refreshFloorPlanIfLoaded,",
            "loadFloorPlan, renderFloorPlan, resetPlanZoom, refreshFloorPlanIfLoaded, locateTypeOnPlan, locateSelectedRigidOnPlan, clearPlanHighlight,",
            1,
        )
        notes.append("exported locateTypeOnPlan & clearPlanHighlight")

    return text, notes


def main() -> None:
    print("=" * 78)
    print("ارتقای نسخه ۲ اتصالات مفصلی جوشی: بدون NG + کاهش تیپ‌ها + چیدمان تمام‌عرض + هایلایت روی پلان")
    print("=" * 78)
    _patch("design/simple_welded.py", _patch_simple_welded, check_python=True)
    _patch("grouping/simple_typifier.py", _patch_simple_typifier, check_python=True)
    _patch("ui_web/assets/index.html", _patch_html, check_python=False)
    _patch("ui_web/assets/simple_ui.js", _patch_simple_ui, check_python=False)
    _patch("ui_web/assets/svg_drawers.js", _patch_svg_drawers, check_python=False)
    _patch("ui_web/assets/app.js", _patch_app_js, check_python=False)
    print("=" * 78)
    print("✔ تمام ارتقاها با موفقیت اعمال شدند! حالا 'python main.py' را اجرا کنید.")


if __name__ == "__main__":
    main()
