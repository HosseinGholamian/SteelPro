# -*- coding: utf-8 -*-
"""
design/wfp.py
طراحی اتصال گیردار با ورق روسری و زیرسری جوشی (WFP) + نبشی جان
مطابق بند 10-3-7-5 مبحث دهم مقررات ملی ساختمان (کاملاً مستقل از ETABS)
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Tuple

from config.catalogs import ANGLE_PROFILES, get_fillet_weld_limits_m
from config.project_config import DesignParameters
from core.models import BeamData
from design.base import (
    CheckItem,
    ConnectionDesignResult,
    calc_fillet_weld_strength_per_m,
    compute_beam_seismic_demands,
    calc_beam_mass_kg_m,
    check_seismic_steel_material,
    compute_beam_web_shear_capacity,
    get_beam_sec_and_mat,
    get_plate_fy_fu,
    get_weld_fue,
    round_up_mm,
    select_fillet_weld_size,
    snap_plate_thickness_m,
)


def _design_web_double_angle(
    d_beam: float,
    tf_beam: float,
    tw_beam: float,
    vf: float,
    fy_plate: float,
    fu_plate: float,
    fy_beam: float,
    fu_beam: float,
    fue: float,
    allowed_angles: Optional[List[str]] = None,
) -> Tuple[Dict[str, Any], List[CheckItem], List[str]]:
    """طراحی نبشی دوبل جوشی اتصال جان تیر به ستون (با جستجوی امن بدون بازگشت نامحدود)."""
    warnings: List[str] = []
    checks: List[CheckItem] = []

    h_clear = max(0.05, d_beam - 2.0 * tf_beam - 0.02)
    l_start = (d_beam - 0.20) if d_beam > 0.35 else (d_beam - 0.10)
    l_start = max(0.10, min(l_start, h_clear))

    best_result: Optional[Dict[str, Any]] = None

    profiles = [p for p in ANGLE_PROFILES if (not allowed_angles or p["name"] in allowed_angles)] or ANGLE_PROFILES
    for prof in profiles:
        t_ang = prof["t_mm"] / 1000.0
        length_l = l_start

        while length_l <= h_clear + 1e-6:
            # ۱) تسلیم برشی دو نبشی
            vn_ang = 2.0 * 0.6 * fy_plate * length_l * t_ang
            if vf > vn_ang:
                length_l = round_up_mm(length_l + 0.005, 5.0)
                continue

            # ۲) جوش نبشی به جان تیر (دو خط جوش هرکدام به طول length_l)
            fr_beam = (vf / 2.0) / length_l
            awa, awmin_a, awmax_a, weld_a_ok = select_fillet_weld_size(fr_beam, tw_beam, t_ang, fue)
            if not weld_a_ok:
                length_l = round_up_mm(length_l + 0.005, 5.0)
                continue

            # ۳) جوش نبشی به بال ستون (دو خط جوش هرکدام به طول length_l)
            fr_col = (vf / 2.0) / length_l
            awb, awmin_b, awmax_b, weld_b_ok = select_fillet_weld_size(fr_col, t_ang, t_ang, fue)
            if not weld_b_ok:
                length_l = round_up_mm(length_l + 0.005, 5.0)
                continue

            # ۴) تسلیم و گسیختگی برشی لبه نبشی
            fr_max = max(fr_beam, fr_col)
            ang_yield_ok = fr_max <= 0.6 * fy_plate * t_ang
            ang_rupt_ok = fr_max <= 0.9 * 0.6 * fu_plate * t_ang
            if not (ang_yield_ok and ang_rupt_ok):
                length_l = round_up_mm(length_l + 0.005, 5.0)
                continue

            # ۵) تسلیم و گسیختگی برشی جان تیر در خط جوش (دو طرف جان)
            fr_web = 2.0 * fr_beam
            web_yield_cap = 0.6 * fy_beam * tw_beam
            web_rupt_cap = 0.9 * 0.6 * fu_beam * tw_beam
            web_ok = (fr_web <= web_yield_cap) and (fr_web <= web_rupt_cap)

            best_result = {
                "selected_profile": prof["name"],
                "leg_mm": prof["leg_mm"],
                "t_mm": prof["t_mm"],
                "length_mm": round(length_l * 1000.0, 1),
                "Vn_kN": round(vn_ang, 2),
                "awa_mm": round(awa * 1000.0, 1),
                "awb_mm": round(awb * 1000.0, 1),
                "awmin_a_mm": round(awmin_a * 1000.0, 1),
                "awmax_a_mm": round(awmax_a * 1000.0, 1),
                "awmin_b_mm": round(awmin_b * 1000.0, 1),
                "awmax_b_mm": round(awmax_b * 1000.0, 1),
                "fr_beam_kN_m": round(fr_beam, 2),
                "fr_col_kN_m": round(fr_col, 2),
                "web_base_metal_ok": web_ok,
            }

            checks.extend([
                CheckItem("تسلیم برشی نبشی جان", "10-2-9-4", vf, vn_ang, "kN", "2 * 0.6 * Fy * L * t"),
                CheckItem("جوش نبشی به جان تیر", "10-2-9-2", fr_beam, calc_fillet_weld_strength_per_m(awa, fue), "kN/m", f"aw={awa*1000:.0f}mm"),
                CheckItem("جوش نبشی به ستون", "10-2-9-2", fr_col, calc_fillet_weld_strength_per_m(awb, fue), "kN/m", f"aw={awb*1000:.0f}mm"),
                CheckItem("گسیختگی برشی فلز پایه جان تیر", "10-2-9-4", fr_web, min(web_yield_cap, web_rupt_cap), "kN/m"),
            ])
            if not web_ok:
                warnings.append("ضخامت جان تیر در محل جوش نبشی جان کافی نیست؛ نیاز به بررسی ورق مضاعف یا افزایش طول نبشی.")
            break

        if best_result is not None:
            break

    if best_result is None:
        warnings.append("هیچ پروفیل نبشی استانداردی پاسخگوی برش جان تیر در اتصال WFP نبود.")
        best_result = {"selected_profile": "FAILED", "t_mm": 0, "length_mm": 0}
        checks.append(CheckItem("انتخاب نبشی جان", "10-3-7-5", vf, 0.0, "kN", passed=False))

    return best_result, checks, warnings


def design_wfp(beam: BeamData, params: DesignParameters, ductility: Optional[str] = None) -> ConnectionDesignResult:
    """طراحی کامل و بدون باگ اتصال WFP برای یک تیر (یا یک تیر پوش تیپ‌بندی‌شده)."""
    sec, mat = get_beam_sec_and_mat(beam, params)
    fy_p, fu_p = get_plate_fy_fu(params)
    fue = get_weld_fue(params)

    duc = (ductility or (params.ductility_x if beam.direction == "X" else params.ductility_y)).upper()
    d, bf, tf, tw = sec.d, sec.bf, sec.tf, sec.tw

    # ۱) کنترل‌های پیش‌نیاز آیین‌نامه (بند 10-3-7-5 مبحث دهم — ویرایش ۱۴۰۱: کاربرد WFP فقط در قاب خمشی متوسط IMF مجاز است!)
    min_ld = 5.0
    mass_kg_m = calc_beam_mass_kg_m(sec)
    prequal = {
        "ductility_imf_only": duc != "SMF",
        "beam_depth_le_900mm": d <= 0.90 + 1e-6,
        "beam_mass_le_250kg_m": mass_kg_m <= 250.0 + 1e-3,
        "flange_thick_le_30mm": tf <= 0.030 + 1e-6,
        "span_to_depth_ok": (beam.length_real / d) >= min_ld if d > 0 else False,
    }
    warnings: List[str] = check_seismic_steel_material(mat, duc)
    if not prequal["ductility_imf_only"]:
        warnings.append("بند 10-3-7-5 (جدول 10-3-7-1): کاربرد اتصال WFP فقط در قاب خمشی متوسط (IMF) مجاز است؛ برای SMF از RBS، BFP یا درختی استفاده کنید.")
    if not prequal["beam_depth_le_900mm"]:
        warnings.append(f"بند 10-3-7-5-1: عمق تیر ({d*1000:.0f}mm) از حد مجاز 900mm برای WFP بیشتر است.")
    if not prequal["beam_mass_le_250kg_m"]:
        warnings.append(f"بند 10-3-7-5-1: جرم تیر ({mass_kg_m:.0f} kg/m) از حد مجاز 250 kg/m برای WFP بیشتر است.")
    if not prequal["flange_thick_le_30mm"]:
        warnings.append(f"بند 10-3-7-5-1: ضخامت بال تیر ({tf*1000:.1f}mm) از حد مجاز 30mm برای WFP بیشتر است.")
    if not prequal["span_to_depth_ok"]:
        warnings.append(f"بند 10-3-7-5-1: نسبت دهانه به عمق ({beam.length_real/d:.2f}) از حداقل {min_ld} کمتر است.")

    # ۲) تکرار همگرایی روی فاصله مفصل پلاستیک sh = max(LA, LB)
    sh = min(0.60, 0.25 * beam.length_real)
    ta = tb = b1 = b2 = b3 = la = lb = lp = awa_top = awa_bot = tu = 0.0
    demands = None

    b1 = max(0.05, round_up_mm(bf - 0.030, 5.0))     # عرض ورق بالایی روی تیر (امکان جوش تخت)
    b2 = round_up_mm(1.33 * bf, 5.0)                 # عرض ورق بالایی در بر ستون (پخ ۳۰ درجه)
    b3 = round_up_mm(bf + 0.040, 5.0)                # عرض ورق پایینی روی تیر
    lp2 = round_up_mm(((b2 - b1) / 2.0) / math.tan(math.radians(30.0)), 5.0)
    lp = lp2 + 0.025                                 # طول ناحیه پخ + 25mm فاصله آزاد از بر ستون
    x_gap_bot = 0.020                                # 20mm فاصله شروع جوش ورق پایینی از بر ستون

    st52_upgraded = False
    for _it in range(15):
        demands = compute_beam_seismic_demands(beam, params, sh_m=sh, ductility=duc)

        # نیروی کششی/فشاری بال (با بازوی دقیق d؛ محافظه‌کارانه‌تر از d+tp و بدون باگ d-tw!)
        tu = demands.mf / d

        # ضخامت ورق‌های بالا و پایین (تسلیم کششی با φ=1.0 در طراحی ظرفیتی)
        ta_req = tu / (fy_p * b1)
        tb_req = tu / (fy_p * b3)
        if (
            max(ta_req, tb_req) * 1000.0 > params.max_plate_thickness_mm
            and getattr(params, "auto_upgrade_plate_to_st52", True)
            and fy_p < 350_000.0
        ):
            fy_p, fu_p = get_plate_fy_fu(params, upgraded_st52=True)
            ta_req = tu / (fy_p * b1)
            tb_req = tu / (fy_p * b3)
            if not st52_upgraded:
                st52_upgraded = True
                warnings.append(
                    f"برای رعایت سقف ضخامت ورق ({params.max_plate_thickness_mm:.0f}mm)، ورق‌های بال WFP به ST52 ارتقا یافتند."
                )
        ta = snap_plate_thickness_m(
            ta_req, min_t_m=0.008,
            available_mm=params.available_plate_thicknesses_mm,
            max_t_mm=params.max_plate_thickness_mm,
        )
        tb = snap_plate_thickness_m(
            tb_req, min_t_m=0.008,
            available_mm=params.available_plate_thicknesses_mm,
            max_t_mm=params.max_plate_thickness_mm,
        )

        # انتخاب بعد جوش گوشه بهینه برای ورق بالا و ورق پایین
        aw_min_a, aw_max_a = get_fillet_weld_limits_m(ta, tf)
        awa_top = max(aw_min_a, min(aw_max_a, round_up_mm(min(ta, tf) - 0.002, 1.0)))
        aw_min_b, aw_max_b = get_fillet_weld_limits_m(tb, tf)
        awa_bot = max(aw_min_b, min(aw_max_b, round_up_mm(min(tb, tf) - 0.002, 1.0)))

        # طول جوش مورد نیاز (۲ خط جوش طولی در طرفین ورق)
        w_cap_top = calc_fillet_weld_strength_per_m(awa_top, fue)
        w_cap_bot = calc_fillet_weld_strength_per_m(awa_bot, fue)
        l1 = round_up_mm(tu / (2.0 * w_cap_top), 5.0)
        l2 = round_up_mm(tu / (2.0 * w_cap_bot), 5.0)

        la = l1 + lp
        lb = l2 + x_gap_bot

        # کنترل تسلیم و گسیختگی برشی فلز پایه در امتداد خطوط جوش
        def _extend_for_base_metal(l_cur: float, l_unwelded: float, t_pl: float) -> float:
            t_ctrl = min(tf, t_pl)
            f_cap = min(0.6 * min(fy_p, mat.fy) * t_ctrl, 0.9 * 0.6 * min(fu_p, mat.fu) * t_ctrl)
            max_len = 0.42 * beam.length_real
            while l_cur < max_len:
                l_w = max(0.01, l_cur - l_unwelded)
                if (tu / (2.0 * l_w)) <= f_cap:
                    break
                l_cur = round_up_mm(l_cur + 0.005, 5.0)
            return l_cur

        la = _extend_for_base_metal(la, lp, ta)
        lb = _extend_for_base_metal(lb, x_gap_bot, tb)

        l_phys_cap = max(lp + 0.12, min(1.50 * d, 0.34 * beam.length_real))
        la = min(la, l_phys_cap)
        lb = min(lb, l_phys_cap)
        sh_new = round_up_mm(max(la, lb), 5.0)
        if abs(sh_new - sh) <= 0.005:
            sh = sh_new
            break
        sh = sh_new

    assert demands is not None
    # طبق بند 10-3-7-5-3 طول نهایی ورق بالا و پایین برابر گرفته می‌شود
    l_final = round_up_mm(max(la, lb), 5.0)
    sh = l_final

    # ۳) کنترل برش جان تیر
    vn_beam, cv1, aw_beam = compute_beam_web_shear_capacity(sec, mat)

    checks: List[CheckItem] = [
        CheckItem("ظرفیت برشی جان تیر", "10-2-7-2", demands.vf, vn_beam, "kN", f"0.6*Fy*Aw*Cv1 (Cv1={cv1:.2f})"),
        CheckItem("تسلیم کششی ورق بال بالا (Plate A)", "10-3-7-5", tu, fy_p * b1 * ta, "kN", "Fy * b1 * ta"),
        CheckItem("تسلیم کششی ورق بال پایین (Plate B)", "10-3-7-5", tu, fy_p * b3 * tb, "kN", "Fy * b3 * tb"),
        CheckItem(
            "جوش طولی ورق بالا", "10-2-9-2",
            tu, 2.0 * max(0.01, l_final - lp) * calc_fillet_weld_strength_per_m(awa_top, fue), "kN",
            f"2 * (L-lp) * 0.9*0.6*Fue*0.707*aw (aw={awa_top*1000:.0f}mm)",
        ),
        CheckItem(
            "جوش طولی ورق پایین", "10-2-9-2",
            tu, 2.0 * max(0.01, l_final - x_gap_bot) * calc_fillet_weld_strength_per_m(awa_bot, fue), "kN",
            f"2 * (L-x) * 0.9*0.6*Fue*0.707*aw (aw={awa_bot*1000:.0f}mm)",
        ),
    ]

    # ۴) طراحی نبشی جان تیر به ستون
    web_dict, web_checks, web_warns = _design_web_double_angle(
        d_beam=d, tf_beam=tf, tw_beam=tw, vf=demands.vf,
        fy_plate=fy_p, fu_plate=fu_p, fy_beam=mat.fy, fu_beam=mat.fu, fue=fue,
        allowed_angles=params.allowed_angles,
    )
    checks.extend(web_checks)
    warnings.extend(web_warns)

    return ConnectionDesignResult(
        beam_name=beam.name,
        beam_label=beam.label,
        story=beam.story,
        beam_section=beam.section_name,
        direction=beam.direction,
        conn_type="WFP",
        ductility=duc,
        sh_m=sh,
        demands={
            "qu_kN_m": round(demands.qu, 2),
            "Mpr_kNm": round(demands.mpr, 2),
            "Vh_kN": round(demands.vh, 2),
            "Mf_kNm": round(demands.mf, 2),
            "Vf_kN": round(demands.vf, 2),
            "Tu_flange_kN": round(tu, 2),
            "Cpr": demands.cpr,
            "Ry": demands.ry,
        },
        prequalification=prequal,
        geometry={
            "L_real_m": round(demands.l_real, 3),
            "Lh_m": round(demands.lh, 3),
            "sh_mm": round(sh * 1000.0, 1),
        },
        flange_connection={
            "plate_top": {
                "t_mm": round(ta * 1000.0, 1),
                "b1_mm": round(b1 * 1000.0, 1),
                "b2_mm": round(b2 * 1000.0, 1),
                "L_req_mm": round(la * 1000.0, 1),
                "L_final_mm": round(l_final * 1000.0, 1),
                "lp_mm": round(lp * 1000.0, 1),
                "weld_aw_mm": round(awa_top * 1000.0, 1),
            },
            "plate_bottom": {
                "t_mm": round(tb * 1000.0, 1),
                "b3_mm": round(b3 * 1000.0, 1),
                "L_req_mm": round(lb * 1000.0, 1),
                "L_final_mm": round(l_final * 1000.0, 1),
                "x_gap_mm": round(x_gap_bot * 1000.0, 1),
                "weld_aw_mm": round(awa_bot * 1000.0, 1),
            },
        },
        web_connection=web_dict,
        checks=checks,
        warnings=warnings,
    )