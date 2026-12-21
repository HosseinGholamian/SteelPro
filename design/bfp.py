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
    """
    طراحی کامل و دقیق مکانیکی ورق تکی جان در اتصال BFP (بند ۱۰-۳-۷-۴ مبحث ۱۰ ۱۴۰۱ و AISC Manual Part 10):
      ۱) اولویت با آرایش تک‌ستونه (M16..M30) برای سادگی ساخت و حذف پیچش غیرضروری؛
         ورود به آرایش دو‌ستونه (n_cols=2) صرفاً زمانی که تک‌ستونه حتی با M30 پاسخگو نباشد!
      ۲) در حالت دو‌ستونه (و نیز تک‌ستونه)، کنترل کامل هر ۶ حالت حدی واقعی انجام می‌شود:
         - گروه پیچ تحت برش خارج‌از‌مرکز (Vf + Mu = Vf·ex) با ممان اینرسی قطبی Ip (روش برداری الاستیک)
         - لهیدگی و پارگی جهت‌دار در هر دو راستای عمودی (sv, lev) و افقی بین دو ستون (sh, leh) در جان تیر و ورق
         - گسیختگی قالبی (Block Shear — بند ۱۰-۲-۹-۴-۳) روی هر دو مسیر:
             • مسیر A: بلوک L-شکل کامل دو ستون با ضریب غیر‌یکنواختی Ubs = 0.50
             • مسیر B: جدایی ستون بیرونی به‌تنهایی تحت سهم برش همان ستون با Ubs = 1.0
         - تسلیم، گسیختگی و اندرکنش برش+خمش درون‌صفحه در مقطع کل خط جوش (Von Mises) و مقطع خالص سوراخ‌دار (Z_net)
         - کنترل کمانش صفحه‌ای ورق جان (Plate Buckling — AISC Part 10)
         - کنترل جوش دوطرفه بر ستون تحت برش و خمش توأم: fr = sqrt((Vf/2hp)^2 + (3·Vf·ex/hp^2)^2)
    """
    warnings: List[str] = []
    checks: List[CheckItem] = []

    h_web_clear = max(0.12, d_beam - 2.0 * tf_beam)
    h_wp_max = max(0.10, round_down_mm(h_web_clear - 0.040, 10.0))
    chosen: Optional[Dict[str, Any]] = None

    # برای تیرهای عمیق (d >= 600mm) از M20 تا M30 بررسی می‌شود (هم‌سایز پیچ‌های بال در تیرورق‌های PG100)
    all_b = get_allowed_bolts(params, ["M16", "M20", "M22", "M24", "M27", "M30"], max_d_mm=30.0)
    if d_beam >= 0.60:
        filt_b = [bn for bn in all_b if get_bolt_properties(bn, params.bolt_grade)["d_m"] >= 0.020 - 1e-6]
        bolt_candidates = filt_b or all_b
    else:
        bolt_candidates = all_b

    def _calc_z_net_web(hp: float, tp: float, nr: int, dh: float, sv: float) -> Tuple[float, float]:
        z_g = 0.25 * tp * (hp ** 2)
        if nr <= 0:
            return z_g, z_g
        if nr % 2 == 0:
            sum_y = 2.0 * sum((k - 0.5) * sv for k in range(1, (nr // 2) + 1))
        else:
            sum_y = 2.0 * sum(k * sv for k in range(1, (nr // 2) + 1))
        z_n = max(1e-7, z_g - tp * dh * sum_y)
        return z_g, z_n

    def _calc_eccentric_bolt_forces(vf_kn: float, ex_m: float, nr: int, nc: int, sv: float, sh: float) -> Tuple[float, float, float, float]:
        """
        تحلیل برداری الاستیک گروه پیچ (nr × nc) تحت برش Vf و لنگر خروج از مرکز Mu = Vf·ex:
        برگشت: (ru_max, rux_max, ruy_max, v_outer_col)
        """
        xs = [0.0] if nc == 1 else [-0.5 * sh, +0.5 * sh]
        ys = [(i - 0.5 * (nr - 1)) * sv for i in range(nr)]
        ip = sum(x * x + y * y for x in xs for y in ys)
        n_tot = nr * nc
        mu = vf_kn * ex_m
        ru_max = rux_max = ruy_max = 0.0
        v_outer = 0.0
        for x in xs:
            for y in ys:
                rx = (mu * abs(y) / ip) if ip > 1e-9 else 0.0
                ry = (vf_kn / float(n_tot)) + ((mu * x / ip) if ip > 1e-9 else 0.0)
                rm = math.hypot(rx, ry)
                if rm > ru_max:
                    ru_max = rm
                if rx > rux_max:
                    rux_max = rx
                if abs(ry) > ruy_max:
                    ruy_max = abs(ry)
                if nc == 2 and x > 0.0:
                    v_outer += max(0.0, ry)
        if nc == 1:
            v_outer = vf_kn
        return ru_max, rux_max, ruy_max, v_outer

    for n_cols in (1, 2):
        if chosen is not None:
            break
        for b_name in bolt_candidates:
            bp = get_bolt_properties(b_name, params.bolt_grade, slip_critical=False)
            d_b = bp["d_m"]
            d_h = bp["hole_m"]

            le_v = round_up_mm(2.0 * d_b, 5.0)
            le_h = round_up_mm(2.0 * d_b, 5.0)
            s_min = round_up_mm(3.0 * d_b, 5.0)
            s_h = round_up_mm(3.0 * d_b, 5.0) if n_cols == 2 else 0.0
            # فاصله محور ستون اول پیچ تا خط جوش بر ستون (حداقل a_col = 15mm گپ + le_h)
            a_col = round_up_mm(0.015 + le_h, 5.0)
            # خروج از مرکزیت واقعی مرکز گروه پیچ‌ها تا خط جوش بر ستون:
            # در اتصال تک‌ستونه متعارف (a <= 90mm) مطابق AISC Part 10 از خروج از مرکزیت جزئی a/2 استفاده می‌شود؛
            # در اتصال دو‌ستونه (Extended Single-Plate) خروج از مرکزیت کامل ex = a_col + 0.5*s_h اعمال می‌شود!
            ex_bolts = (0.5 * a_col) if n_cols == 1 else (a_col + 0.5 * s_h)
            ex_weld = a_col + (0.5 * s_h if n_cols == 2 else 0.0)
            b_wp = round_up_mm(a_col + (n_cols - 1) * s_h + le_h, 5.0)

            h_avail_max = h_wp_max - 2.0 * le_v
            if h_avail_max < s_min:
                continue
            max_rows = int(math.floor(h_avail_max / s_min)) + 1
            if max_rows < 2:
                continue

            rn_bolt_shear = calc_bolt_shear_capacity(bp["area_m2"], bp["fnv_kn_m2"], ns=1, phi=0.9)
            s_max_code = min(0.140, 14.0 * max(0.008, tw_beam))

            # یافتن کمترین تعداد ردیف n_rows که هم برش خارج‌از‌مرکز پیچ‌ها و هم لهیدگی/پارگی دوجهته در جان تیر را پاس کند
            min_rows_geo = max(2, int(math.ceil((0.55 * h_web_clear - 2.0 * le_v) / max(s_min, s_max_code))) + 1)
            min_rows_geo = min(min_rows_geo, max_rows)

            found_cfg = None
            for n_rows in range(min_rows_geo, max_rows + 1):
                n_bolts = n_rows * n_cols
                # ارتفاع بهینه ورق متناسب با n_rows (پرشدگی یکنواخت بدون فضای خالی بالا/پایین!)
                h_target = min(h_wp_max, max(round_up_mm((n_rows - 1) * s_min + 2.0 * le_v, 10.0), round_up_mm(0.58 * h_web_clear, 10.0)))
                s_v = round_down_mm((h_target - 2.0 * le_v) / max(1, n_rows - 1), 5.0)
                s_v = max(s_min, min(s_max_code, s_v))
                h_wp = min(h_wp_max, round_up_mm((n_rows - 1) * s_v + 2.0 * le_v, 10.0))

                # ۱) تحلیل دقیق نیروی پیچ بحرانی تحت برش + پیچش خروج از مرکزیت
                ru_max, rux_max, ruy_max, v_outer = _calc_eccentric_bolt_forces(vf, ex_bolts, n_rows, n_cols, s_v, s_h)
                if ru_max > rn_bolt_shear + 1e-6:
                    continue

                # ۲) لهیدگی و پارگی جهت‌دار در جان تیر (کنترل بحرانی‌ترین فاصله آزاد عمودی و افقی بین پیچ‌ها و تا لبه!)
                s_eff_dir = min(s_v, s_h) if n_cols == 2 else s_v
                le_eff_dir = min(le_v, le_h)
                rn_web_brg, rn_web_tear, _ = calc_bolt_bearing_tearout(d_b, d_h, tw_beam, fu_beam, s_eff_dir, le_eff_dir, phi=0.9)
                if ru_max > min(rn_web_brg, rn_web_tear) + 1e-6:
                    continue

                # ۳) طراحی ضخامت ورق جان تحت تمام حالت‌های حدی (لهیدگی دوجهته، گسیختگی قالبی ۲ مسیر با Ubs=0.5، اندرکنش برش+خمش، کمانش ورق و جوش توأم)
                t_wp = snap_plate_thickness_m(
                    tw_beam, min_t_m=0.008,
                    available_mm=params.available_plate_thicknesses_mm,
                    max_t_mm=params.max_plate_thickness_mm,
                )
                for _ in range(16):
                    agv = h_wp * t_wp
                    anv = max(0.0, h_wp - n_rows * d_h) * t_wp
                    rn_yield = 0.6 * fy_plate * agv
                    rn_rupt = 0.9 * 0.6 * fu_plate * anv

                    # لهیدگی و پارگی جهت‌دار در ورق جان (هم بین پیچ‌های عمودی و هم بین دو ستون پیچ!)
                    rn_pl_brg, rn_pl_tear, _ = calc_bolt_bearing_tearout(d_b, d_h, t_wp, fu_plate, s_eff_dir, le_eff_dir, phi=0.9)

                    # گسیختگی قالبی (Block Shear — بند ۱۰-۲-۹-۴-۳ / AISC J4.3):
                    #   مسیر A: بلوک کامل L-شکل (در حالت ۲ ستونه Ubs = 0.50 به‌علت غیریکنواختی تنش کششی!)
                    ubs_full = 0.5 if n_cols == 2 else 1.0
                    agv_a = max(0.0, h_wp - le_v) * t_wp
                    anv_a = max(0.0, h_wp - le_v - (n_rows - 0.5) * d_h) * t_wp
                    ant_a = max(0.0, (le_h + (n_cols - 1) * s_h) - (n_cols - 0.5) * d_h) * t_wp
                    rn_block_a = 0.9 * (min(0.6 * fy_plate * agv_a, 0.6 * fu_plate * anv_a) + ubs_full * fu_plate * ant_a)

                    #   مسیر B (در حالت ۲ ستونه): جدایی ستون بیرونی تحت سهم برش v_outer با Ubs = 1.0
                    if n_cols == 2:
                        ant_b = max(0.0, le_h - 0.5 * d_h) * t_wp
                        rn_block_b = 0.9 * (min(0.6 * fy_plate * agv_a, 0.6 * fu_plate * anv_a) + 1.0 * fu_plate * ant_b)
                        block_ok = (vf <= rn_block_a + 1e-6) and (v_outer <= rn_block_b + 1e-6)
                        rn_block_gov = min(rn_block_a, rn_block_b * (vf / max(1e-6, v_outer)))
                    else:
                        block_ok = vf <= rn_block_a + 1e-6
                        rn_block_gov = rn_block_a

                    # اندرکنش برش و خمش درون‌صفحه در خط جوش (Mu = Vf·ex_weld) و مقطع خالص سوراخ‌دار (Z_net)
                    mu_plate = vf * ex_weld
                    z_gross, z_net = _calc_z_net_web(h_wp, t_wp, n_rows, d_h, s_v)
                    mn_yield = 1.0 * fy_plate * z_gross          # φ=1.0 برای تسلیم در بارگذاری E_cl (بند ۱۰-۳-۲-۴-۵-ب)
                    mn_rupt = 0.9 * fu_plate * z_net             # φ=0.9 برای گسیختگی در بارگذاری E_cl
                    vm_inter = ((vf / max(1e-6, rn_yield)) ** 2) + ((mu_plate / max(1e-6, mn_yield)) ** 2)
                    # کمانش خمشی-جانبی ورق جان (AISC Part 10): اگر 2*a_col/t_wp زیاد نباشد و lambda_p <= 0.7
                    k_buck = 475.0 + 280.0 * ((h_wp / max(0.03, a_col)) ** 2)
                    lam_p = (h_wp * math.sqrt(fy_plate / 1000.0)) / max(1e-6, 10.0 * t_wp * 1000.0 * math.sqrt(k_buck))
                    mn_buck = mn_yield if lam_p <= 0.7 else (mn_yield * max(0.25, 1.0 - 0.35 * (lam_p - 0.7)))

                    # جوش دوطرفه ورق جان به بر ستون تحت برش Vf و خمش درون‌صفحه Mu = Vf·ex_weld!
                    fv_w = vf / (2.0 * h_wp)
                    fb_w = (3.0 * mu_plate) / (h_wp ** 2)        # 6*Mu / (2 * h_wp^2)
                    fr_weld = math.hypot(fv_w, fb_w)
                    aw_sel, aw_min, aw_max, weld_ok = select_fillet_weld_size(
                        fr_weld, t_wp, t_wp, fue, min_override_m=max(0.008, 0.8 * t_wp)
                    )

                    if (
                        vf <= rn_yield + 1e-6
                        and vf <= rn_rupt + 1e-6
                        and block_ok
                        and ru_max <= min(rn_pl_brg, rn_pl_tear) + 1e-6
                        and vm_inter <= 1.0 + 1e-6
                        and mu_plate <= min(mn_rupt, mn_buck) + 1e-6
                        and weld_ok
                    ):
                        found_cfg = (
                            n_rows, n_bolts, h_wp, s_v, t_wp, ru_max, rux_max, ruy_max, v_outer,
                            rn_web_brg, rn_web_tear, rn_pl_brg, rn_pl_tear,
                            rn_yield, rn_rupt, rn_block_gov, ubs_full,
                            mu_plate, mn_yield, mn_rupt, mn_buck, vm_inter,
                            fr_weld, aw_sel, aw_min, weld_ok,
                        )
                        break

                    t_next = snap_plate_thickness_m(
                        t_wp + 0.002, min_t_m=0.008,
                        available_mm=params.available_plate_thicknesses_mm,
                        max_t_mm=params.max_plate_thickness_mm,
                    )
                    if t_next <= t_wp + 1e-6:
                        break
                    t_wp = t_next

                if found_cfg is not None:
                    break

            if found_cfg is None:
                continue

            (
                n_rows, n_bolts, h_wp, s_v, t_wp, ru_max, rux_max, ruy_max, v_outer,
                rn_web_brg, rn_web_tear, rn_pl_brg, rn_pl_tear,
                rn_yield, rn_rupt, rn_block_gov, ubs_full,
                mu_plate, mn_yield, mn_rupt, mn_buck, vm_inter,
                fr_weld, aw_sel, aw_min, weld_ok,
            ) = found_cfg

            chosen = {
                "plate_height_mm": round(h_wp * 1000.0, 1),
                "plate_width_mm": round(b_wp * 1000.0, 1),
                "plate_thickness_mm": round(t_wp * 1000.0, 1),
                "bolt_type": b_name,
                "bolt_grade": params.bolt_grade,
                "bolt_diameter_mm": round(d_b * 1000.0, 1),
                "bolt_hole_mm": round(d_h * 1000.0, 1),
                "bolt_count": n_bolts,
                "bolt_rows": n_rows,
                "bolt_cols": n_cols,
                "bolt_gage_mm": round(s_h * 1000.0, 1),
                "available_rows": max_rows,
                "bolt_spacing_mm": round(s_v * 1000.0, 1),
                "bolt_edge_mm": round(le_v * 1000.0, 1),
                "eccentricity_mm": round(ex_weld * 1000.0, 1),
                "Mu_web_kNm": round(mu_plate, 2),
                "critical_bolt_ru_kN": round(ru_max, 2),
                "block_shear_ubs": ubs_full,
                "weld_aw_mm": round(aw_sel * 1000.0, 1),
                "weld_min_mm": round(aw_min * 1000.0, 1),
                "weld_ok": weld_ok,
            }

            weld_cap_per_m = calc_fillet_weld_strength_per_m(aw_sel, fue)
            checks.extend([
                CheckItem(f"برش پیچ بحرانی اتصال جان ({n_rows}×{n_cols}، با پیچش ex={ex_bolts*1000:.0f}mm)", "10-2-9-3", ru_max, rn_bolt_shear, "kN/bolt"),
                CheckItem("لهیدگی و پارگی دوجهته در جان تیر (عمودی/افقی)", "10-2-9-3", ru_max, min(rn_web_brg, rn_web_tear), "kN/bolt"),
                CheckItem("لهیدگی و پارگی دوجهته در ورق جان (عمودی/افقی)", "10-2-9-3", ru_max, min(rn_pl_brg, rn_pl_tear), "kN/bolt"),
                CheckItem("تسلیم برشی ورق جان", "10-2-9-4", vf, rn_yield, "kN"),
                CheckItem("گسیختگی برشی ورق جان", "10-2-9-4", vf, rn_rupt, "kN"),
                CheckItem(f"گسیختگی قالبی ورق جان (Ubs={ubs_full:.1f})", "10-2-9-4-3", vf, rn_block_gov, "kN"),
                CheckItem("اندرکنش برش و خمش ورق جان (Von Mises)", "AISC P10", round(vm_inter, 3), 1.0, "ratio"),
                CheckItem("گسیختگی خمشی (Znet) و کمانش ورق جان", "AISC P10", mu_plate, min(mn_rupt, mn_buck), "kN·m"),
                CheckItem("جوش دوطرفه ورق جان به ستون (برش + خمش)", "10-2-9-2", fr_weld, weld_cap_per_m, "kN/m"),
            ])
            break

    if chosen is None:
        warnings.append("طراحی ورق تکی جان در اتصال BFP (حتی با آرایش دو‌ستونه) پاسخگوی برش و لنگر خروج از مرکز نبود.")
        chosen = {"plate_height_mm": round(h_wp_max * 1000.0, 1), "plate_width_mm": 100.0, "plate_thickness_mm": 0.0, "bolt_type": "FAILED", "bolt_count": 0}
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