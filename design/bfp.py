# -*- coding: utf-8 -*-
"""
design/bfp.py
طراحی اتصال گیردار با ورق روسری و زیرسری پیچی (BFP — پیچ‌های اتکایی) + ورق تکی جان
مطابق بند 10-3-7-6 مبحث دهم و AISC 358 فصل ۷ (کاملاً مستقل از ETABS)
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Tuple

from config.project_config import DesignParameters
from core.models import BeamData
from design.base import (
    CheckItem,
    ConnectionDesignResult,
    calc_bolt_bearing_tearout,
    calc_bolt_shear_capacity,
    calc_fillet_weld_strength_per_m,
    compute_beam_seismic_demands,
    calc_beam_mass_kg_m,
    check_seismic_steel_material,
    compute_beam_web_shear_capacity,
    get_beam_sec_and_mat,
    get_bolt_properties,
    get_plate_fy_fu,
    get_weld_fue,
    round_down_mm,
    round_up_mm,
    select_fillet_weld_size,
    snap_plate_thickness_m,
    get_allowed_bolts,
)


BFP_ALLOWED_BOLTS = ["M20", "M22", "M24", "M27"]  # حداکثر قطر مجاز پیچ در BFP برابر M27 است


def _design_bfp_web_plate(
    d_beam: float,
    tf_beam: float,
    tw_beam: float,
    vf: float,
    fy_plate: float,
    fu_plate: float,
    fu_beam: float,
    fue: float,
    params: DesignParameters,
) -> Tuple[Dict[str, Any], List[CheckItem], List[str]]:
    """طراحی ورق تکی جان با پیچ‌های اتکایی و جوش دوطرفه به ستون (بدون حلقه بی‌نهایت)."""
    warnings: List[str] = []
    checks: List[CheckItem] = []

    h_wp = max(0.10, round_down_mm(d_beam - 2.0 * tf_beam - 0.040, 10.0))
    chosen: Optional[Dict[str, Any]] = None

    st52_upgraded = False
    for b_name in get_allowed_bolts(params, ["M16", "M20", "M22", "M24", "M27"], max_d_mm=27.0):
        bp = get_bolt_properties(b_name, params.bolt_grade, slip_critical=False)
        d_b = bp["d_m"]
        d_h = bp["hole_m"]

        le = round_up_mm(2.0 * d_b, 5.0)
        s = round_up_mm(3.0 * d_b, 5.0)
        h_avail = h_wp - 2.0 * le
        if h_avail < s:
            continue
        max_bolts = int(math.floor(h_avail / s)) + 1
        if max_bolts < 2:
            continue

        rn_bolt_shear = calc_bolt_shear_capacity(bp["area_m2"], bp["fnv_kn_m2"], ns=1, phi=0.9)
        rn_web_brg, rn_web_tear, _ = calc_bolt_bearing_tearout(d_b, d_h, tw_beam, fu_beam, s, le, phi=0.9)
        rn_per_bolt_beam = min(rn_bolt_shear, rn_web_brg, rn_web_tear)
        if rn_per_bolt_beam <= 1e-6:
            continue

        n_req = max(2, int(math.ceil(vf / rn_per_bolt_beam)))
        if n_req > max_bolts:
            continue

        # طراحی ضخامت ورق جان (رفع حلقه بی‌نهایت Rn8 در کد قدیمی!)
        t_wp = snap_plate_thickness_m(tw_beam, min_t_m=0.008, available_mm=params.available_plate_thicknesses_mm, max_t_mm=params.max_plate_thickness_mm)
        plate_ok = False
        rn_yield = rn_rupt = rn_pl_brg = rn_pl_tear = rn_block = 0.0

        for _ in range(12):
            agv = h_wp * t_wp
            anv = max(0.0, h_wp - n_req * d_h) * t_wp
            rn_yield = 0.6 * fy_plate * agv
            rn_rupt = 0.9 * 0.6 * fu_plate * anv

            rn_pl_brg, rn_pl_tear, _ = calc_bolt_bearing_tearout(d_b, d_h, t_wp, fu_plate, s, le, phi=0.9)

            agv1 = max(0.0, h_wp - le) * t_wp
            anv1 = max(0.0, h_wp - le - (n_req - 0.5) * d_h) * t_wp
            ant1 = max(0.0, le - 0.5 * d_h) * t_wp
            rn_block = 0.9 * (min(0.6 * fy_plate * agv1, 0.6 * fu_plate * anv1) + 1.0 * fu_plate * ant1)

            ru = vf / n_req
            if vf <= rn_yield and vf <= rn_rupt and vf <= rn_block and ru <= rn_pl_brg and ru <= rn_pl_tear:
                plate_ok = True
                break
            t_next = snap_plate_thickness_m(t_wp + 0.002, min_t_m=0.008, available_mm=params.available_plate_thicknesses_mm, max_t_mm=params.max_plate_thickness_mm)
            if t_next <= t_wp + 1e-6:
                break
            t_wp = t_next

        if not plate_ok:
            continue

        # جوش دوطرفه ورق جان به بال ستون (با حداقل 0.8*t_wp و 8mm طبق مبحث ۱۰)
        fr_weld = vf / (2.0 * h_wp)
        aw_sel, aw_min, aw_max, weld_ok = select_fillet_weld_size(
            fr_weld, t_wp, t_wp, fue, min_override_m=max(0.008, 0.8 * t_wp)
        )
        b_wp = round_up_mm(2.0 * le + 0.025, 5.0)
        ru = vf / n_req

        chosen = {
            "plate_height_mm": round(h_wp * 1000.0, 1),
            "plate_width_mm": round(b_wp * 1000.0, 1),
            "plate_thickness_mm": round(t_wp * 1000.0, 1),
            "bolt_type": b_name,
            "bolt_grade": params.bolt_grade,
            "bolt_diameter_mm": round(d_b * 1000.0, 1),
            "bolt_hole_mm": round(d_h * 1000.0, 1),
            "bolt_count": n_req,
            "available_rows": max_bolts,
            "bolt_spacing_mm": round(s * 1000.0, 1),
            "bolt_edge_mm": round(le * 1000.0, 1),
            "weld_aw_mm": round(aw_sel * 1000.0, 1),
            "weld_min_mm": round(aw_min * 1000.0, 1),
            "weld_ok": weld_ok,
        }

        checks.extend([
            CheckItem("برش پیچ اتصال جان", "10-2-9-3", ru, rn_bolt_shear, "kN/bolt"),
            CheckItem("لهیدگی و پارگی در جان تیر", "10-2-9-3", ru, min(rn_web_brg, rn_web_tear), "kN/bolt"),
            CheckItem("لهیدگی و پارگی در ورق جان", "10-2-9-3", ru, min(rn_pl_brg, rn_pl_tear), "kN/bolt"),
            CheckItem("تسلیم برشی ورق جان", "10-2-9-4", vf, rn_yield, "kN"),
            CheckItem("گسیختگی برشی ورق جان", "10-2-9-4", vf, rn_rupt, "kN"),
            CheckItem("گسیختگی قالبی ورق جان", "10-2-9-4", vf, rn_block, "kN"),
            CheckItem("جوش ورق جان به ستون", "10-2-9-2", vf, 2.0 * h_wp * calc_fillet_weld_strength_per_m(aw_sel, fue), "kN"),
        ])
        if not weld_ok:
            warnings.append("بعد جوش گوشه ورق جان به ستون بیش از ضخامت ورق است (نیاز به جوش CJP یا افزایش ضخامت ورق).")
        break

    if chosen is None:
        warnings.append("طراحی ورق تکی جان در اتصال BFP پاسخگوی برش Vf نبود.")
        chosen = {"plate_height_mm": round(h_wp * 1000.0, 1), "plate_width_mm": 100.0, "plate_thickness_mm": 0.0, "bolt_type": "FAILED", "bolt_count": 0}
        checks.append(CheckItem("طراحی ورق تکی جان", "10-3-7-4", vf, 0.0, "kN", passed=False))

    return chosen, checks, warnings


def design_bfp(beam: BeamData, params: DesignParameters, ductility: Optional[str] = None) -> ConnectionDesignResult:
    """طراحی کامل و بدون باگ اتصال BFP با همگرایی دقیق روی sh و انتخاب هوشمند قطر پیچ."""
    sec, mat = get_beam_sec_and_mat(beam, params)
    fy_p, fu_p = get_plate_fy_fu(params)
    fue = get_weld_fue(params)

    duc = (ductility or (params.ductility_x if beam.direction == "X" else params.ductility_y)).upper()
    d, bf, tf, tw = sec.d, sec.bf, sec.tf, sec.tw

    # ۱) کنترل‌های پیش‌نیاز آیین‌نامه (بند 10-3-7-4-1 مبحث دهم — ویرایش ۱۴۰۱)
    min_ld = 9.0 if duc == "SMF" else 7.0
    mass_kg_m = calc_beam_mass_kg_m(sec)
    prequal = {
        "beam_depth_le_1000mm": d <= 1.00 + 1e-6,
        "beam_mass_le_250kg_m": mass_kg_m <= 250.0 + 1e-3,
        "flange_thick_le_30mm": tf <= 0.030 + 1e-6,
        "span_to_depth_ok": (beam.length_real / d) >= min_ld if d > 0 else False,
    }
    warnings: List[str] = check_seismic_steel_material(mat, duc)
    if not prequal["beam_depth_le_1000mm"]:
        warnings.append(f"بند 10-3-7-4-1: عمق تیر ({d*1000:.0f}mm) از حد مجاز 1000mm برای BFP بیشتر است.")
    if not prequal["beam_mass_le_250kg_m"]:
        warnings.append(f"بند 10-3-7-4-1: جرم تیر ({mass_kg_m:.0f} kg/m) از حد مجاز 250 kg/m برای BFP بیشتر است (پیشنهاد: RBS یا درختی).")
    if not prequal["flange_thick_le_30mm"]:
        warnings.append(f"بند 10-3-7-4-1: ضخامت بال ({tf*1000:.1f}mm) از حد مجاز 30mm برای BFP بیشتر است.")
    if not prequal["span_to_depth_ok"]:
        warnings.append(f"بند 10-3-7-4-1: نسبت دهانه به عمق ({beam.length_real/d:.2f}) از حداقل {min_ld} کمتر است.")

    bfa = bf
    bfa2 = round_up_mm(bfa / 0.75, 5.0)   # افزایش عرض ورق بالایی در محل اتصال به ستون
    bfb = bf
    col_gap = 0.020                       # 20mm فاصله لبه ورق/سوراخ اول از بر ستون

    # ۲) انتخاب بهترین قطر پیچ (از M20 تا M27) با همگرایی روی sh
    best_flange: Optional[Dict[str, Any]] = None
    best_demands = None
    best_checks: List[CheckItem] = []
    st52_upgraded = False

    for b_name in get_allowed_bolts(params, BFP_ALLOWED_BOLTS, max_d_mm=27.0):
        bp = get_bolt_properties(b_name, params.bolt_grade, slip_critical=False)
        d_b = bp["d_m"]
        d_h = bp["hole_m"]

        s_rows = round_up_mm(3.0 * d_b, 5.0)
        le_long = round_up_mm(2.0 * d_b, 5.0)
        le_trans = round_up_mm(max(1.5 * d_b, 0.030), 5.0)
        g_cols = bfa - 2.0 * le_trans
        if g_cols < max(2.5 * d_b, tw + 2.0 * d_b):
            # عرض بال تیر برای قرارگیری دو ردیف از این قطر پیچ تنگ است
            continue

        rn_bolt_shear = calc_bolt_shear_capacity(bp["area_m2"], bp["fnv_kn_m2"], ns=1, phi=0.9)
        rn_bm_brg, rn_bm_tear, lc_bm = calc_bolt_bearing_tearout(d_b, d_h, tf, mat.fu, s_rows, le_long, phi=0.9)

        # تکرار همگرایی روی sh = col_gap + le_long + (n_rows - 1) * s_rows
        sh = min(0.5 * d, 0.25 * beam.length_real)
        converged_tuple = None

        for _it in range(15):
            demands = compute_beam_seismic_demands(beam, params, sh_m=sh, ductility=duc)
            tu = demands.mf / d

            # ضخامت ورق بال (تسلیم کششی + گسیختگی مقطع خالص)
            bfn = max(0.02, bfa - 2.0 * d_h)
            tp_yield = tu / (fy_p * bfa)
            tp_rupt = tu / (0.9 * fu_p * bfn)
            st52_trigger_mm = min(params.max_plate_thickness_mm, max(30.0, 1.8 * tf * 1000.0))
            if (
                max(tp_yield, tp_rupt) * 1000.0 > st52_trigger_mm
                and getattr(params, "auto_upgrade_plate_to_st52", True)
                and fy_p < 350_000.0
            ):
                fy_p, fu_p = get_plate_fy_fu(params, upgraded_st52=True)
                tp_yield = tu / (fy_p * bfa)
                tp_rupt = tu / (0.9 * fu_p * bfn)
                if not st52_upgraded:
                    st52_upgraded = True
                    warnings.append(
                        f"برای جلوگیری از ضخامت بیش‌ازحد ورق بال (>{st52_trigger_mm:.0f}mm)، ورق‌های بال BFP به ST52 ارتقا یافتند."
                    )
            t_plate = snap_plate_thickness_m(
                max(tp_yield, tp_rupt, tf),
                min_t_m=tf,
                available_mm=params.available_plate_thicknesses_mm,
                max_t_mm=params.max_plate_thickness_mm,
            )

            # کنترل لهیدگی و پارگی ورق بال
            rn_pl_brg, rn_pl_tear, _ = calc_bolt_bearing_tearout(d_b, d_h, t_plate, fu_p, s_rows, le_long, phi=0.9)
            rn_bolt_min = min(rn_bolt_shear, rn_bm_brg, rn_bm_tear, rn_pl_brg, rn_pl_tear)
            if rn_bolt_min <= 1e-6:
                break

            # قفل فیزیکی ضدواگرایی: sh هرگز نباید از min(1.25*d, 0.34*L_real) عبور کند (تا Lh به صفر میل نکند!)
            sh_phys_cap = max(col_gap + le_long + s_rows, min(1.25 * d, 0.34 * beam.length_real))
            max_rows_phys = max(2, min(16, int(math.floor((sh_phys_cap - col_gap - le_long) / max(1e-4, s_rows))) + 1))

            n_bolts_req = max(4, int(math.ceil(tu / rn_bolt_min)))
            if n_bolts_req % 2 != 0:
                n_bolts_req += 1
            n_rows = min(max_rows_phys, n_bolts_req // 2)
            n_bolts = 2 * n_rows

            def _calc_flange_block_shear(rows_cnt: int) -> float:
                len_shear_line = (rows_cnt - 1) * s_rows + le_long
                agv = 2.0 * len_shear_line * tf
                anv = 2.0 * max(0.0, len_shear_line - (rows_cnt - 0.5) * d_h) * tf
                ant = 2.0 * max(0.0, le_trans - 0.5 * d_h) * tf
                return 0.9 * (min(0.6 * mat.fy * agv, 0.6 * mat.fu * anv) + 1.0 * mat.fu * ant)

            rn_block = _calc_flange_block_shear(n_rows)
            while tu > rn_block and n_rows < max_rows_phys:
                n_rows += 1
                n_bolts = 2 * n_rows
                rn_block = _calc_flange_block_shear(n_rows)

            sh_new = round_up_mm(col_gap + le_long + (n_rows - 1) * s_rows, 5.0)
            lf_plate = round_up_mm(sh_new + le_long, 5.0)

            converged_tuple = (
                demands, tu, t_plate, tp_yield, tp_rupt, bfn, n_bolts, n_rows,
                sh_new, lf_plate, rn_bolt_shear, rn_bm_brg, rn_bm_tear, rn_pl_brg, rn_pl_tear, rn_block,
            )
            if abs(sh_new - sh) <= 0.005:
                sh = sh_new
                break
            sh = sh_new

        if converged_tuple is None:
            continue

        (
            demands, tu, t_plate, tp_yield, tp_rupt, bfn, n_bolts, n_rows,
            sh_final, lf_plate, rn_bolt_shear, rn_bm_brg, rn_bm_tear, rn_pl_brg, rn_pl_tear, rn_block,
        ) = converged_tuple

        # ذخیره نتیجه و خروج اگر شرط آیین‌نامه‌ای sh <= d_beam برقرار شد
        bolt_len_ok = sh_final <= d + 1e-6
        ru_bolt = tu / n_bolts
        cand_checks = [
            CheckItem("طول گروه پیچ‌ها (sh <= d)", "10-3-7-4", sh_final * 1000.0, d * 1000.0, "mm"),
            CheckItem("تسلیم کششی ورق بال", "10-3-7-4", tu, fy_p * bfa * t_plate, "kN"),
            CheckItem("گسیختگی کششی ورق بال", "10-3-7-4", tu, 0.9 * fu_p * bfn * t_plate, "kN"),
            CheckItem("برش پیچ‌های بال", "10-2-9-3", ru_bolt, rn_bolt_shear, "kN/bolt"),
            CheckItem("لهیدگی در بال تیر", "10-2-9-3", ru_bolt, rn_bm_brg, "kN/bolt"),
            CheckItem("پارگی لبه در بال تیر", "10-2-9-3", ru_bolt, rn_bm_tear, "kN/bolt"),
            CheckItem("لهیدگی و پارگی در ورق بال", "10-2-9-3", ru_bolt, min(rn_pl_brg, rn_pl_tear), "kN/bolt"),
            CheckItem("گسیختگی قالبی در بال تیر", "10-2-9-4", tu, rn_block, "kN"),
        ]
        cand_flange = {
            "top_plate_width_beam_mm": round(bfa * 1000.0, 1),
            "top_plate_width_col_mm": round(bfa2 * 1000.0, 1),
            "bottom_plate_width_mm": round(bfb * 1000.0, 1),
            "plate_thickness_mm": round(t_plate * 1000.0, 1),
            "plate_length_mm": round(lf_plate * 1000.0, 1),
            "bolt_type": b_name,
            "bolt_grade": params.bolt_grade,
            "bolt_diameter_mm": round(d_b * 1000.0, 1),
            "bolt_hole_mm": round(d_h * 1000.0, 1),
            "total_bolt_count": n_bolts,
            "bolt_rows": n_rows,
            "spacing_rows_mm": round(s_rows * 1000.0, 1),
            "gage_cols_mm": round(g_cols * 1000.0, 1),
            "edge_long_mm": round(le_long * 1000.0, 1),
            "edge_trans_mm": round(le_trans * 1000.0, 1),
            "sh_mm": round(sh_final * 1000.0, 1),
            "plate_steel": "ST52 (ارتقای خودکار)" if st52_upgraded else params.plate_material_name,
            "plate_weld_to_col": "CJP (جوش شیاری با نفوذ کامل)",
        }

        best_flange = cand_flange
        best_demands = demands
        best_checks = cand_checks

        if bolt_len_ok and all(c.is_ok for c in cand_checks):
            break

    if best_flange is None or best_demands is None:
        raise RuntimeError(f"انتخاب پیچ معتبر برای اتصال BFP روی تیر '{beam.name}' ({beam.section_name}) ممکن نشد.")

    sh_out = best_flange["sh_mm"] / 1000.0
    if sh_out > d + 1e-6:
        warnings.append(f"طول گروه پیچ‌ها (sh={sh_out*1000:.0f}mm) از عمق تیر ({d*1000:.0f}mm) بیشتر شد (بند 10-3-7-4-3).")

    # ۳) کنترل برش جان تیر
    vn_beam, cv1, _ = compute_beam_web_shear_capacity(sec, mat)
    checks: List[CheckItem] = [
        CheckItem("ظرفیت برشی جان تیر", "10-2-7-2", best_demands.vf, vn_beam, "kN", f"0.6*Fy*Aw*Cv1 (Cv1={cv1:.2f})"),
    ] + best_checks

    # ۴) طراحی ورق تکی جان
    web_dict, web_checks, web_warns = _design_bfp_web_plate(
        d_beam=d, tf_beam=tf, tw_beam=tw, vf=best_demands.vf,
        fy_plate=fy_p, fu_plate=fu_p, fu_beam=mat.fu, fue=fue, params=params,
    )
    checks.extend(web_checks)
    warnings.extend(web_warns)

    return ConnectionDesignResult(
        beam_name=beam.name,
        beam_label=beam.label,
        story=beam.story,
        beam_section=beam.section_name,
        direction=beam.direction,
        conn_type="BFP",
        ductility=duc,
        sh_m=sh_out,
        demands={
            "qu_kN_m": round(best_demands.qu, 2),
            "Mpr_kNm": round(best_demands.mpr, 2),
            "Vh_kN": round(best_demands.vh, 2),
            "Mf_kNm": round(best_demands.mf, 2),
            "Vf_kN": round(best_demands.vf, 2),
            "Tu_flange_kN": round(best_demands.mf / d, 2),
            "Cpr": best_demands.cpr,
            "Ry": best_demands.ry,
        },
        prequalification=prequal,
        geometry={
            "L_real_m": round(best_demands.l_real, 3),
            "Lh_m": round(best_demands.lh, 3),
            "sh_mm": best_flange["sh_mm"],
        },
        flange_connection=best_flange,
        web_connection=web_dict,
        checks=checks,
        warnings=warnings,
    )