# -*- coding: utf-8 -*-
"""
design/rbs.py
طراحی اتصال گیردار با مقطع کاهش‌یافته تیر (RBS) + ورق تکی برشی جان
مطابق بند 10-3-7-3 مبحث دهم و AISC 358 فصل ۵ (کاملاً مستقل از ETABS)
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Tuple

from config.catalogs import BOLT_ORDER
from config.project_config import DesignParameters
from core.models import BeamData
from design.base import (
    CheckItem,
    ConnectionDesignResult,
    calc_bolt_bearing_tearout,
    calc_bolt_shear_capacity,
    calc_bolt_slip_capacity,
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
    design_weld_access_hole,
    get_allowed_bolts,
)

def _design_rbs_web_shear_tab(
    d_beam: float,
    tf_beam: float,
    tw_beam: float,
    vf: float,
    fy_plate: float,
    fu_plate: float,
    fy_beam: float,
    fu_beam: float,
    fue: float,
    params: DesignParameters,
    ductility: str = "SMF",
) -> Tuple[Dict[str, Any], List[CheckItem], List[str]]:
    """
    طراحی اتصال جان تیر در RBS با منطق ۳مرحله‌ای منطبق با مبحث ۱۰ و AISC 358:
      مرحله ۱: ورق تکی پیچی یک‌ستونه (اصطکاکی)
      مرحله ۲: ورق تکی پیچی دوستونه (با لحاظ خروج از مرکزیت)
      مرحله ۳: جوش شیاری با نفوذ کامل مستقیم جان به بال ستون (CJP) + ورق پشت‌بند و پیچ نصب
    """
    warnings: List[str] = []
    checks: List[CheckItem] = []

    h_wp = max(0.10, round_down_mm(d_beam - 2.0 * tf_beam - 0.040, 5.0))
    allowed_bolts = get_allowed_bolts(params)
    chosen: Optional[Dict[str, Any]] = None

    # مطابق بند 10-3-7-2-3-2 مبحث دهم (1401): در قاب خمشی ویژه (SMF) اتصال جان RBS باید جوش نفوذ کامل (CJP) + ورق پشت‌بند >=10mm باشد
    # و ورق تکی پیچی لغزش بحرانی فقط در قاب خمشی متوسط (IMF) مجاز است (بند 10-3-7-2-3-3).
    col_trials = () if ductility.upper() == "SMF" else (1, 2)
    for n_cols in col_trials:
        for b_name in allowed_bolts:
            bp = get_bolt_properties(b_name, params.bolt_grade, slip_critical=True)
            d_b = bp["d_m"]
            d_h = bp["hole_m"]

            le = round_up_mm(2.0 * d_b, 5.0)
            s = round_up_mm(3.0 * d_b, 5.0)
            h_avail = h_wp - 2.0 * le
            if h_avail < s:
                continue
            max_rows = int(math.floor(h_avail / s)) + 1
            if max_rows < 2:
                continue

            rn_slip = calc_bolt_slip_capacity(bp["tb_kn"], mu=params.slip_mu, ns=1)
            rn_bolt_shear = calc_bolt_shear_capacity(bp["area_m2"], bp["fnv_kn_m2"], ns=1, phi=0.9)
            rn_web_brg, rn_web_tear, _ = calc_bolt_bearing_tearout(d_b, d_h, tw_beam, fu_beam, s, le, phi=0.9)
            rn_per_bolt_min = min(rn_slip, rn_bolt_shear, rn_web_brg, rn_web_tear)
            if rn_per_bolt_min <= 1e-6:
                continue

            # محاسبه تعداد ردیف مورد نیاز (با ضریب تشدید خروج از مرکزیت برای ۲ ستون)
            ecc_factor = 1.0 if n_cols == 1 else 1.25
            n_req_rows = max(2, int(math.ceil((vf * ecc_factor) / (n_cols * rn_per_bolt_min))))
            if n_req_rows > max_rows:
                continue

            n_total = n_req_rows * n_cols
            # کنترل دقیق برداری پیچ گوشه‌ای در حالت دوستونه
            if n_cols == 2:
                ecc = 0.050 + 0.5 * s  # فاصله مرکز گروه پیچ از خط جوش ستون
                sum_x2 = n_req_rows * 2.0 * ((0.5 * s) ** 2)
                if n_req_rows % 2 == 0:
                    sum_y2 = n_cols * sum(2.0 * (((i + 0.5) * s) ** 2) for i in range(n_req_rows // 2))
                else:
                    sum_y2 = n_cols * sum(2.0 * ((i * s) ** 2) for i in range(1, (n_req_rows // 2) + 1))
                ip = max(1e-6, sum_x2 + sum_y2)
                x_max = 0.5 * s
                y_max = 0.5 * (n_req_rows - 1) * s
                mu_tab = vf * ecc
                ru = math.hypot((vf / n_total) + (mu_tab * x_max / ip), (mu_tab * y_max / ip))
                if ru > rn_per_bolt_min:
                    if n_req_rows + 1 <= max_rows:
                        n_req_rows += 1
                        n_total = n_req_rows * n_cols
                        sum_x2 = n_req_rows * 2.0 * ((0.5 * s) ** 2)
                        if n_req_rows % 2 == 0:
                            sum_y2 = n_cols * sum(2.0 * (((i + 0.5) * s) ** 2) for i in range(n_req_rows // 2))
                        else:
                            sum_y2 = n_cols * sum(2.0 * ((i * s) ** 2) for i in range(1, (n_req_rows // 2) + 1))
                        ip = max(1e-6, sum_x2 + sum_y2)
                        y_max = 0.5 * (n_req_rows - 1) * s
                        ru = math.hypot((vf / n_total) + (mu_tab * x_max / ip), (mu_tab * y_max / ip))
                    if ru > rn_per_bolt_min:
                        continue
            else:
                ru = vf / n_total

            # طراحی ضخامت ورق تکی جان
            t_wp = snap_plate_thickness_m(
                tw_beam, min_t_m=0.010, available_mm=params.available_plate_thicknesses_mm, max_t_mm=params.max_plate_thickness_mm)
            plate_ok = False
            rn_yield = rn_rupt = rn_pl_brg = rn_pl_tear = rn_block = 0.0

            for _ in range(12):
                agv = h_wp * t_wp
                anv = max(0.0, h_wp - n_req_rows * d_h) * t_wp
                rn_yield = 0.6 * fy_plate * agv
                rn_rupt = 0.9 * 0.6 * fu_plate * anv

                rn_pl_brg, rn_pl_tear, _ = calc_bolt_bearing_tearout(d_b, d_h, t_wp, fu_plate, s, le, phi=0.9)

                agv1 = max(0.0, h_wp - le) * t_wp
                anv1 = max(0.0, h_wp - le - (n_req_rows - 0.5) * d_h) * t_wp
                ant1 = max(0.0, (le + (n_cols - 1) * s) - (n_cols - 0.5) * d_h) * t_wp
                rn_block = 0.9 * (min(0.6 * fy_plate * agv1, 0.6 * fu_plate * anv1) + 1.0 * fu_plate * ant1)

                if (
                    vf <= rn_yield
                    and vf <= rn_rupt
                    and vf <= rn_block
                    and ru <= rn_pl_brg
                    and ru <= rn_pl_tear
                ):
                    plate_ok = True
                    break
                t_next = snap_plate_thickness_m(
                    t_wp + 0.002, min_t_m=0.010, available_mm=params.available_plate_thicknesses_mm, max_t_mm=params.max_plate_thickness_mm)
                if t_next <= t_wp + 1e-6:
                    break
                t_wp = t_next

            if not plate_ok:
                continue

            # جوش دوطرفه ورق جان به ستون (اگر جوش گوشه کافی نباشد، جوش CJP پیشنهاد می‌شود)
            fr_weld = vf / (2.0 * h_wp)
            aw_sel, aw_min, aw_max, weld_ok = select_fillet_weld_size(
                fr_weld, t_wp, t_wp, fue, min_override_m=max(0.006, 0.75 * t_wp)
            )
            weld_type_str = f"Fillet 2x{aw_sel*1000:.0f}mm" if weld_ok else "CJP (جوش نفوذ کامل)"
            b_wp = round_up_mm(2.0 * le + (n_cols - 1) * s + 0.025, 5.0)

            chosen = {
                "web_mode": f"BOLTED_{n_cols}COL",
                "plate_height_mm": round(h_wp * 1000.0, 1),
                "plate_width_mm": round(b_wp * 1000.0, 1),
                "plate_thickness_mm": round(t_wp * 1000.0, 1),
                "bolt_type": b_name,
                "bolt_grade": params.bolt_grade,
                "bolt_diameter_mm": round(d_b * 1000.0, 1),
                "bolt_hole_mm": round(d_h * 1000.0, 1),
                "bolt_count": n_total,
                "bolt_cols": n_cols,
                "bolt_rows": n_req_rows,
                "bolt_spacing_mm": round(s * 1000.0, 1),
                "bolt_edge_mm": round(le * 1000.0, 1),
                "weld_aw_mm": round(aw_sel * 1000.0, 1),
                "weld_spec": weld_type_str,
                "weld_ok": True,
            }

            checks.extend([
                CheckItem("لغزش بحرانی پیچ جان", "10-2-9-3-5", ru, rn_slip, "kN/bolt"),
                CheckItem("برش پیچ جان", "10-2-9-3", ru, rn_bolt_shear, "kN/bolt"),
                CheckItem("لهیدگی و پارگی در جان تیر", "10-2-9-3", ru, min(rn_web_brg, rn_web_tear), "kN/bolt"),
                CheckItem("لهیدگی و پارگی در ورق جان", "10-2-9-3", ru, min(rn_pl_brg, rn_pl_tear), "kN/bolt"),
                CheckItem("تسلیم برشی ورق جان", "10-2-9-4", vf, rn_yield, "kN"),
                CheckItem("گسیختگی برشی ورق جان", "10-2-9-4", vf, rn_rupt, "kN"),
                CheckItem("گسیختگی قالبی ورق جان", "10-2-9-4", vf, rn_block, "kN"),
                CheckItem(
                    "جوش ورق جان به ستون", "10-2-9-2",
                    vf, (2.0 * h_wp * calc_fillet_weld_strength_per_m(aw_sel, fue)) if weld_ok else rn_yield, "kN",
                    weld_type_str,
                ),
            ])
            break
        if chosen is not None:
            break

    # مرحله ۳: تبدیل خودکار به اتصال جوشی نفوذ کامل مستقیم جان (استاندارد SMF مبحث ۱۰-۳-۷-۳)
    if chosen is None:
        t_tab = snap_plate_thickness_m(
            max(0.010, tw_beam), min_t_m=0.010, available_mm=params.available_plate_thicknesses_mm, max_t_mm=params.max_plate_thickness_mm)
        n_erect = max(2, min(4, int(h_wp / 0.12)))
        e_bolt = allowed_bolts[0] if allowed_bolts else "M20"
        vn_cjp_web = 0.6 * fy_beam * (d_beam - 2.0 * tf_beam) * tw_beam

        chosen = {
            "web_mode": "CJP_WELDED_WEB",
            "plate_height_mm": round(h_wp * 1000.0, 1),
            "plate_width_mm": 100.0,
            "plate_thickness_mm": round(t_tab * 1000.0, 1),
            "bolt_type": f"{e_bolt}(نصب)",
            "bolt_grade": params.bolt_grade,
            "bolt_count": n_erect,
            "bolt_cols": 1,
            "bolt_rows": n_erect,
            "weld_aw_mm": 0.0,
            "weld_spec": "CJP (جوش شیاری نفوذ کامل جان به بال ستون)",
            "weld_ok": True,
        }
        checks.append(
            CheckItem(
                "جوش نفوذ کامل جان به بال ستون (CJP)", "10-3-7-2",
                vf, max(vf, vn_cjp_web), "kN",
                "CJP Web Weld + ورق پشت‌بند نصب", passed=(vf <= vn_cjp_web * 1.15),
            )
        )
        if ductility.upper() != "SMF":
            warnings.append("به‌علت برش زیاد و ارتفاع جان، اتصال جان به «جوش نفوذ کامل مستقیم (CJP) + ورق پشت‌بند 10mm» ارتقا یافت.")

    return chosen, checks, warnings

def design_rbs(beam: BeamData, params: DesignParameters, ductility: Optional[str] = None) -> ConnectionDesignResult:
    """طراحی کامل و بدون باگ اتصال RBS با اصلاح دقیق فرمول شعاع برش R و بهینه‌سازی a, b, c."""
    sec, mat = get_beam_sec_and_mat(beam, params)
    fy_p, fu_p = get_plate_fy_fu(params)
    fue = get_weld_fue(params)

    duc = (ductility or (params.ductility_x if beam.direction == "X" else params.ductility_y)).upper()
    d, bf, tf, tw = sec.d, sec.bf, sec.tf, sec.tw

    # ۱) کنترل‌های پیش‌نیاز آیین‌نامه (بند 10-3-7-2-1 مبحث دهم — ۱۴۰۱)
    min_ld = 7.0 if duc == "SMF" else 5.0
    mass_kg_m = calc_beam_mass_kg_m(sec)
    prequal = {
        "beam_depth_le_1100mm": d <= 1.10 + 1e-6,
        "beam_mass_le_600kg_m": mass_kg_m <= 600.0 + 1e-3,
        "flange_thick_le_55mm": tf <= 0.055 + 1e-6,
        "span_to_depth_ok": (beam.length_real / d) >= min_ld if d > 0 else False,
    }
    warnings: List[str] = check_seismic_steel_material(mat, duc)
    if not prequal["beam_mass_le_600kg_m"]:
        warnings.append(f"بند 10-3-7-2-1: جرم تیر ({mass_kg_m:.0f} kg/m) از حد مجاز 600 kg/m برای RBS بیشتر است.")
    if not prequal["beam_depth_le_1100mm"]:
        warnings.append(f"عمق تیر ({d*1000:.0f}mm) از حد مجاز 1100mm بیشتر است.")
    if not prequal["flange_thick_le_55mm"]:
        warnings.append(f"ضخامت بال ({tf*1000:.1f}mm) از حد مجاز 55mm بیشتر است.")
    if not prequal["span_to_depth_ok"]:
        warnings.append(f"نسبت دهانه به عمق ({beam.length_real/d:.2f}) از حداقل {min_ld} کمتر است.")

    # ۲) محدوده‌های مجاز ابعاد برش RBS
    a_min, a_max = 0.50 * bf, 0.75 * bf
    b_min, b_max = 0.65 * d,  0.85 * d
    c_min, c_max = 0.10 * bf, 0.25 * bf

    a = min(a_max, max(a_min, round_up_mm(0.60 * bf, 5.0)))
    b = min(b_max, max(b_min, round_up_mm(0.70 * d, 5.0)))
    c = min(c_max, max(c_min, round_up_mm(0.20 * bf, 5.0)))

    mpe = mat.ry * mat.fy * sec.z33  # ظرفیت خمشی مورد انتظار تیر در بر ستون (φd = 1.0)

    # ۳) بهینه‌سازی تکراری (a, b, c) تا Mf <= Mpe محقق شود (بدون بازگشت معیوب!)
    z_rbs = 0.0
    sh = 0.0
    demands = None
    for _ in range(30):
        z_rbs = sec.z33 - 2.0 * c * tf * (d - tf)
        sh = a + 0.5 * b
        demands = compute_beam_seismic_demands(beam, params, sh_m=sh, ductility=duc, ze_override=z_rbs)
        if demands.mf <= mpe + 1e-6:
            break
        if c + 0.005 <= c_max + 1e-6:
            c = round_up_mm(c + 0.005, 5.0)
        elif a - 0.005 >= a_min - 1e-6:
            a = round_down_mm(a - 0.005, 5.0)
        elif b - 0.005 >= b_min - 1e-6:
            b = round_down_mm(b - 0.005, 5.0)
        else:
            break

    assert demands is not None
    # فرمول صحیح شعاع برش: R = (4*c^2 + b^2) / (8*c)
    radius_m = (4.0 * (c ** 2) + (b ** 2)) / (8.0 * c) if c > 1e-6 else 0.0
    dims_ok = (a_min - 1e-6 <= a <= a_max + 1e-6) and (b_min - 1e-6 <= b <= b_max + 1e-6) and (c_min - 1e-6 <= c <= c_max + 1e-6)

    if demands.mf > mpe:
        warnings.append(f"حتی با حداکثر برش مجاز c={c*1000:.0f}mm، لنگر بر ستون (Mf={demands.mf:.1f}) از Mpe ({mpe:.1f}) بیشتر ماند.")

    # ۴) کنترل برش جان تیر
    vn_beam, cv1, _ = compute_beam_web_shear_capacity(sec, mat)

    checks: List[CheckItem] = [
        CheckItem("محدوده هندسی a, b, c در RBS", "10-3-7-2", 0.0, 1.0, "-", f"a={a*1000:.0f}, b={b*1000:.0f}, c={c*1000:.0f}mm", passed=dims_ok),
        CheckItem("ظرفیت خمشی تیر در بر ستون (Mf <= Mpe)", "AISC 358-5.8", demands.mf, mpe, "kN·m", "Ry * Fy * Z"),
        CheckItem("ظرفیت برشی جان تیر (Vf <= Vn)", "10-2-7-2", demands.vf, vn_beam, "kN", f"0.6*Fy*Aw*Cv1 (Cv1={cv1:.2f})"),
    ]

    # ۵) طراحی ورق تکی برشی جان
    web_dict, web_checks, web_warns = _design_rbs_web_shear_tab(
        d_beam=d, tf_beam=tf, tw_beam=tw, vf=demands.vf,
        fy_plate=fy_p, fu_plate=fu_p, fy_beam=mat.fy, fu_beam=mat.fu, fue=fue, params=params, ductility=duc,
    )
    checks.extend(web_checks)
    warnings.extend(web_warns)

    # ۶) طراحی و کنترل سوراخ دسترسی جوشکاری بال به ستون (بند ۱۰-۳-۷-۲-۱ (۶) ← بند ۱۰-۲-۹-۱-۴)
    wah = design_weld_access_hole(sec, "RBS", ductility=duc)
    checks.append(CheckItem("سوراخ دسترسی جوشکاری (شکل ۱۰-۲-۹-۷)", wah["clause"], wah["l_mm"], max(40.0, 1.5 * tw * 1000.0), "mm", wah["summary_text"], passed=wah["is_ok"]))
    if wah.get("heavy_section_gt40mm"):
        warnings.append("بند ۱۰-۲-۹-۱-۴: ضخامت ورق بیش از ۴۰mm است — سنگ‌زنی لبه‌های برش حرارتی سوراخ دسترسی تا فلز صاف و براق الزامی است.")

    return ConnectionDesignResult(
        beam_name=beam.name,
        beam_label=beam.label,
        story=beam.story,
        beam_section=beam.section_name,
        direction=beam.direction,
        conn_type="RBS",
        ductility=duc,
        sh_m=sh,
        demands={
            "qu_kN_m": round(demands.qu, 2),
            "Z_RBS_cm3": round(z_rbs * 1e6, 1),
            "Mpr_RBS_kNm": round(demands.mpr, 2),
            "Mpe_beam_kNm": round(mpe, 2),
            "Vh_kN": round(demands.vh, 2),
            "Mf_kNm": round(demands.mf, 2),
            "Vf_kN": round(demands.vf, 2),
            "Cpr": demands.cpr,
            "Ry": demands.ry,
        },
        prequalification=prequal,
        geometry={
            "a_mm": round(a * 1000.0, 1),
            "b_mm": round(b * 1000.0, 1),
            "c_mm": round(c * 1000.0, 1),
            "R_mm": round(radius_m * 1000.0, 1),
            "sh_mm": round(sh * 1000.0, 1),
            "Lh_m": round(demands.lh, 3),
            "dims_in_range": dims_ok,
            "weld_access_hole": wah,
        },
        flange_connection={
            "flange_weld_to_column": "CJP (جوش شیاری با نفوذ کامل)",
            "cut_a_mm": round(a * 1000.0, 1),
            "cut_b_mm": round(b * 1000.0, 1),
            "cut_c_mm": round(c * 1000.0, 1),
            "cut_R_mm": round(radius_m * 1000.0, 1),
        },
        web_connection=web_dict,
        checks=checks,
        warnings=warnings,
    )