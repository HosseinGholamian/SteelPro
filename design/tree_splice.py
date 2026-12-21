# -*- coding: utf-8 -*-
"""
design/tree_splice.py
طراحی اتصال گیردار درختی (دستک متصل به ستون WUF-W + وصله پیچی اصطکاکی بال و جان تیر)
نسخه ۲: ایمن در برابر تقسیم بر صفر + قید سخت ضخامت ورق + حل‌کننده تطبیقی با ارتقای خودکار ST52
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
    calc_bolt_slip_capacity,
    compute_beam_seismic_demands,
    compute_beam_web_shear_capacity,
    get_allowed_bolts,
    get_beam_sec_and_mat,
    get_bolt_properties,
    get_plate_fy_fu,
    get_weld_fue,
    round_down_mm,
    round_up_mm,
    select_fillet_weld_size,
    select_plate_thickness_capped,
    design_weld_access_hole,
)


def _sum_of_squares_1d(count: int, spacing: float) -> float:
    if count <= 1:
        return 0.0
    total = 0.0
    if count % 2 != 0:
        for i in range(1, (count // 2) + 1):
            total += 2.0 * ((i * spacing) ** 2)
    else:
        for i in range(count // 2):
            dist = (i + 0.5) * spacing
            total += 2.0 * (dist ** 2)
    return total


def _calc_polar_moment(num_rows: int, num_cols: int, s_v: float, s_h: float) -> float:
    sum_x2 = num_rows * _sum_of_squares_1d(num_cols, s_h)
    sum_y2 = num_cols * _sum_of_squares_1d(num_rows, s_v)
    return sum_x2 + sum_y2


def _calc_web_plate_z_net(hw: float, tp: float, num_rows: int, d_hole: float, s_v: float) -> Tuple[float, float]:
    z_gross = (tp * (hw ** 2)) / 4.0
    if num_rows <= 0:
        return z_gross, z_gross

    if num_rows % 2 == 0:
        sum_y_half = sum((i - 0.5) * s_v for i in range(1, (num_rows // 2) + 1))
        z_deduct = 2.0 * d_hole * tp * sum_y_half
    else:
        sum_y_half = sum(i * s_v for i in range(1, (num_rows // 2) + 1))
        z_deduct = (tp * (d_hole ** 2)) / 4.0 + 2.0 * d_hole * tp * sum_y_half

    return z_gross, max(0.0, z_gross - z_deduct)


def _find_best_web_bolt_layout(
    hw_avail: float, s_v: float, s_h: float, le_v: float, le_h: float, n_min: int
) -> Optional[Dict[str, Any]]:
    """چیدمان استاندارد اجرایی وصله جان: اولویت با ۲ ستون افقی (سپس ۳ و ۴) و حداکثر ردیف عمودی."""
    if hw_avail < 2.0 * le_v or s_v <= 1e-6:
        return None
    max_rows = int(math.floor((hw_avail - 2.0 * le_v) / s_v)) + 1
    if max_rows < 2:
        return None

    for cols in (2, 3, 4):
        rows_req = max(2, int(math.ceil(max(4, n_min) / float(cols))))
        if rows_req <= max_rows:
            n_b = rows_req * cols
            bw_one = round_up_mm(2.0 * le_h + (cols - 1) * s_h, 5.0)
            hw_act = round_up_mm(2.0 * le_v + (rows_req - 1) * s_v, 5.0)
            if hw_act <= hw_avail + 1e-4:
                return {
                    "n_bolts": n_b,
                    "cols": cols,
                    "rows": rows_req,
                    "Ip_m2": _calc_polar_moment(rows_req, cols, s_v, s_h),
                    "bw_one_m": bw_one,
                    "hw_actual_m": hw_act,
                }
    return None


def _solve_flange_splice_once(
    d: float,
    bf: float,
    tf: float,
    tw: float,
    mf: float,
    fy_b: float,
    fu_b: float,
    fy_p: float,
    fu_p: float,
    plate_steel_label: str,
    params: DesignParameters,
) -> Tuple[Dict[str, Any], List[CheckItem], List[str], bool]:
    """حل یک دور وصله بال با قید سخت max_plate_thickness_mm. خروجی چهارم: plate_limit_ok."""
    warnings: List[str] = []
    checks: List[CheckItem] = []

    d_bolt_max = (bf / 2.0) * (1.0 - (params.plate_ry * fy_b) / max(1.0, params.plate_rt * fu_b)) - 0.003
    flange_candidates = get_allowed_bolts(params)
    selected_bolt: Optional[str] = None
    for b_name in reversed(flange_candidates):
        bp_try = get_bolt_properties(b_name, params.bolt_grade, slip_critical=False)
        if bp_try["d_m"] <= d_bolt_max + 1e-6:
            selected_bolt = b_name
            break
    if selected_bolt is None:
        selected_bolt = flange_candidates[0]
        warnings.append(
            f"عرض بال تیر ({bf*1000:.0f}mm) برای معیار حداکثر قطر پیچ (d_max={d_bolt_max*1000:.1f}mm) کوچک است؛ {selected_bolt} لحاظ شد."
        )

    bp = get_bolt_properties(selected_bolt, params.bolt_grade, slip_critical=False)
    d_b = bp["d_m"]
    d_h = bp["hole_m"]

    # انتخاب قطر پیچ متناسب با عرض ورق داخلی (جلوگیری از سوراخ بیش‌ازحد بزرگ در ورق باریک)
    w_bot = max(0.030, round_down_mm((bf - tw) / 2.0 - 0.020, 2.0))
    w_top = bf
    if selected_bolt is not None:
        bp_chk = get_bolt_properties(selected_bolt, params.bolt_grade, slip_critical=False)
        if w_bot < 2.15 * bp_chk["hole_m"]:
            for b_try in reversed(flange_candidates):
                bp2 = get_bolt_properties(b_try, params.bolt_grade, slip_critical=False)
                if bp2["d_m"] <= d_bolt_max + 1e-6 and w_bot >= 2.15 * bp2["hole_m"]:
                    selected_bolt = b_try
                    bp = bp2
                    d_b = bp["d_m"]
                    d_h = bp["hole_m"]
                    break

    f_flange = mf / max(0.05, d - tf)
    max_t_m = float(getattr(params, "max_plate_thickness_mm", 40.0)) / 1000.0

    # محاسبه متعادل و مستقیم ضخامت ورق بیرونی و داخلی (همیشه tp_top >= tp_bot، بدون باد کردن ورق داخلی!)
    sig_top = min(fy_p, 0.9 * fu_p * max(0.25, (w_top - 2.0 * d_h) / max(1e-4, w_top)))
    sig_bot = min(fy_p, 0.9 * fu_p * max(0.25, (w_bot - 1.0 * d_h) / max(1e-4, w_bot)))
    sig_allow = max(1.0, min(sig_top, sig_bot))
    a_tot_req = f_flange / sig_allow

    t_eq = a_tot_req / max(1e-6, w_top + 2.0 * w_bot)
    if t_eq > min(max_t_m, max(tf, 0.015)):
        w_top = round_up_mm(bf + 0.040, 5.0)
        sig_top = min(fy_p, 0.9 * fu_p * max(0.25, (w_top - 2.0 * d_h) / max(1e-4, w_top)))
        sig_allow = max(1.0, min(sig_top, sig_bot))
        a_tot_req = f_flange / sig_allow
        t_eq = a_tot_req / max(1e-6, w_top + 2.0 * w_bot)

    tp_top, _ = select_plate_thickness_capped(t_eq, params, min_t_m=0.008)
    a_bot_req = max(0.0, (a_tot_req - tp_top * w_top) / 2.0)
    tp_bot, _ = select_plate_thickness_capped(max(0.008, a_bot_req / max(1e-6, w_bot)), params, min_t_m=0.008)

    if tp_bot > tp_top:
        tp_top = tp_bot
        a_bot_req2 = max(0.0, (a_tot_req - tp_top * w_top) / 2.0)
        tp_bot, _ = select_plate_thickness_capped(max(0.008, a_bot_req2 / max(1e-6, w_bot)), params, min_t_m=0.008)

    a_top = tp_top * w_top
    a_bot = tp_bot * w_bot
    denom = max(1e-9, a_top + 2.0 * a_bot)
    f_top = (a_top / denom) * f_flange
    f_bot = (a_bot / denom) * f_flange
    an_top = max(1e-6, (w_top - 2.0 * d_h)) * tp_top
    an_bot = max(1e-6, (w_bot - 1.0 * d_h)) * tp_bot
    top_ok = (f_top <= fy_p * a_top + 1e-3) and (f_top <= 0.9 * fu_p * an_top + 1e-3)
    bot_ok = (f_bot <= fy_p * a_bot + 1e-3) and (f_bot <= 0.9 * fu_p * an_bot + 1e-3)
    plates_ok = top_ok and bot_ok
    if tp_top > tf * 1.15 + 1e-4:
        warnings.append(
            f"ضخامت ورق وصله بال ({tp_top*1000:.0f}mm) از ضخامت بال تیر ({tf*1000:.0f}mm) بیشتر شد؛ ارتقای ورق به ST52 یا تغییر اتصال به RBS بررسی شود."
        )

    # فواصل استاندارد پیچ‌ها (ایمن در برابر مقادیر خیلی کوچک)
    t_min_fl = max(0.006, min(tp_top, tp_bot, tf))
    s_min = round_up_mm(3.0 * d_b, 5.0)
    s_max = round_down_mm(min(14.0 * t_min_fl, 0.180), 5.0)
    s_bolt = max(s_min, min(s_max, round_up_mm(max(0.080, 3.0 * d_b), 5.0)))

    le_min = round_up_mm(2.0 * d_b, 5.0)
    le_max = round_down_mm(min(8.0 * t_min_fl, 0.125), 5.0)
    le_bolt = max(le_min, min(le_max, round_up_mm(max(0.050, 2.0 * d_b), 5.0)))

    rn_slip = max(1e-6, calc_bolt_slip_capacity(bp["tb_kn"], mu=params.slip_mu, ns=1))
    rn_shear = max(1e-6, calc_bolt_shear_capacity(bp["area_m2"], bp["fnv_kn_m2"], ns=1, phi=0.9))

    rn_brg_top, rn_tear_top, _ = calc_bolt_bearing_tearout(d_b, d_h, tp_top, fu_p, s_bolt, le_bolt, phi=0.9)
    rn_brg_bot, rn_tear_bot, _ = calc_bolt_bearing_tearout(d_b, d_h, tp_bot, fu_p, s_bolt, le_bolt, phi=0.9)
    rn_brg_bm, rn_tear_bm, _ = calc_bolt_bearing_tearout(d_b, d_h, tf, fu_b, s_bolt, le_bolt, phi=0.9)

    cap_top_b = max(1e-6, min(rn_brg_top, rn_tear_top))
    cap_bot_b = max(1e-6, min(rn_brg_bot, rn_tear_bot))
    cap_bm_b = max(1e-6, min(rn_brg_bm, rn_tear_bm))

    n_req_slip = max(f_top / rn_slip, (2.0 * f_bot) / rn_slip)
    n_req_shear = max(f_top / rn_shear, (2.0 * f_bot) / rn_shear)
    n_req_brg = max(f_top / cap_top_b, (2.0 * f_bot) / cap_bot_b, f_flange / cap_bm_b)

    # مبحث ۱۰ (۱۰-۳-۲-۱۱-۲ و ۱۰-۳-۲-۴-۵-ب): پیچ‌های پیش‌تنیده رده ۱۰.۹ وصله تیر با مقاومت برشی-اتکایی (φ=0.90) طراحی می‌شوند
    # (کنترل لغزش بحرانی صرفاً در تراز بهره‌برداری ≈ 0.55×F_flange بررسی می‌شود نه تحت بار نهایی محدود به ظرفیت!)
    # پیچ‌های پیش‌تنیده اتکایی (بند ۱۰-۳-۲-۱۱-۲ و ۱۰-۳-۲-۴-۵-ب): حالت حدی حاکم = برش و لهیدگی/پارگی (φ=0.90)
    n_bolt = max(4, int(math.ceil(max(n_req_shear, n_req_brg))))
    if n_bolt % 2 != 0:
        n_bolt += 1

    rn_block_fl = 0.0
    for _ in range(10):
        n_rows_side = n_bolt // 2
        len_bs = le_bolt + (n_rows_side - 1) * s_bolt
        agv_fl = 2.0 * len_bs * tf
        anv_fl = 2.0 * max(0.0, len_bs - (n_rows_side - 0.5) * d_h) * tf
        ant_fl = 2.0 * max(0.0, (w_bot / 2.0) - 0.5 * d_h) * tf
        rn_block_fl = 0.9 * (min(0.6 * fy_b * agv_fl, 0.6 * fu_b * anv_fl) + 1.0 * fu_b * ant_fl)
        if f_flange <= rn_block_fl:
            break
        n_bolt += 2

    n_rows_side = n_bolt // 2
    splice_gap = 0.015
    len_one_side = (n_rows_side - 1) * s_bolt + 2.0 * le_bolt
    plate_len_total = round_up_mm(2.0 * len_one_side + splice_gap, 5.0)
    stub_len_m = round_up_mm(len_one_side + d, 50.0)

    ru_top = f_top / n_bolt
    ru_bot = f_bot / max(1.0, n_bolt / 2.0)
    ru_max = max(ru_top, ru_bot)
    ru_beam = ru_top + ru_bot

    checks.extend([
        CheckItem("تسلیم کششی ورق بال بالا", "10-2-9-4", f_top, fy_p * a_top, "kN", plate_steel_label),
        CheckItem("تسلیم کششی ورق بال پایین", "10-2-9-4", f_bot, fy_p * a_bot, "kN", plate_steel_label),
        CheckItem("گسیختگی کششی ورق بال بالا", "10-2-9-4", f_top, 0.9 * fu_p * an_top, "kN", plate_steel_label),
        CheckItem("گسیختگی کششی ورق بال پایین", "10-2-9-4", f_bot, 0.9 * fu_p * an_bot, "kN", plate_steel_label),
        CheckItem("نوع پیچ و سوراخ بال (پیش‌تنیده اتکایی، سوراخ استاندارد)", "10-3-2-11-2", round(max(f_top, 2.0 * f_bot), 2), round(rn_shear * n_bolt, 2), "kN"),
        CheckItem("برش پیچ‌های بال", "10-2-9-3", ru_max, rn_shear, "kN/bolt"),
        CheckItem("لهیدگی و پارگی در ورق بالا", "10-2-9-3", ru_top, cap_top_b, "kN/bolt"),
        CheckItem("لهیدگی و پارگی در ورق پایین", "10-2-9-3", ru_bot, cap_bot_b, "kN/bolt"),
        CheckItem("لهیدگی و پارگی در بال تیر", "10-2-9-3", ru_beam, cap_bm_b, "kN/bolt"),
        CheckItem("گسیختگی قالبی در بال تیر", "10-2-9-4", f_flange, rn_block_fl, "kN"),
    ])

    flange_dict = {
        "plate_steel": plate_steel_label,
        "tp_top_mm": round(tp_top * 1000.0, 1),
        "width_top_mm": round(w_top * 1000.0, 1),
        "tp_bottom_mm": round(tp_bot * 1000.0, 1),
        "width_bottom_each_mm": round(w_bot * 1000.0, 1),
        "plate_total_length_mm": round(plate_len_total * 1000.0, 1),
        "bolt_type": selected_bolt,
        "bolt_grade": params.bolt_grade,
        "bolt_diameter_mm": round(d_b * 1000.0, 1),
        "bolt_hole_mm": round(d_h * 1000.0, 1),
        "n_bolts_per_side": n_bolt,
        "rows_per_side": n_rows_side,
        "spacing_s_mm": round(s_bolt * 1000.0, 1),
        "edge_le_mm": round(le_bolt * 1000.0, 1),
        "stub_length_cm": round(stub_len_m * 100.0, 1),
        "stub_length_mm": round(stub_len_m * 1000.0, 1),
        "F_flange_kN": round(f_flange, 2),
        "F_top_kN": round(f_top, 2),
        "F_bottom_each_kN": round(f_bot, 2),
    }
    return flange_dict, checks, warnings, plates_ok


def _design_flange_splice(
    d: float,
    bf: float,
    tf: float,
    tw: float,
    mf: float,
    fy_b: float,
    fu_b: float,
    params: DesignParameters,
) -> Tuple[Dict[str, Any], List[CheckItem], List[str]]:
    """حل‌کننده تطبیقی وصله بال: اول با فولاد پیش‌فرض؛ در صورت برخورد به سقف ضخامت، ارتقای خودکار به ST52."""
    fy_p, fu_p = get_plate_fy_fu(params, upgraded_st52=False)
    fl, chks, warns, ok = _solve_flange_splice_once(
        d, bf, tf, tw, mf, fy_b, fu_b, fy_p, fu_p, params.plate_material_name, params
    )
    need_st52 = (not ok) or (fl.get("tp_top_mm", 0) > tf * 1000.0 * 1.05)
    if need_st52 and getattr(params, "auto_upgrade_plate_to_st52", True) and fy_p < 350_000.0:
        fy_52, fu_52 = get_plate_fy_fu(params, upgraded_st52=True)
        fl2, chks2, warns2, ok2 = _solve_flange_splice_once(
            d, bf, tf, tw, mf, fy_b, fu_b, fy_52, fu_52, "ST52 (ارتقای خودکار)", params
        )
        warns2.append(
            f"برای رعایت سقف ضخامت ورق کارگاه ({params.max_plate_thickness_mm:.0f}mm)، ورق‌های وصله بال به فولاد ST52 ارتقا یافتند."
        )
        if not ok2:
            warns2.append(
                f"حتی با ورق {params.max_plate_thickness_mm:.0f}mm از جنس ST52 پاسخگو نبود؛ تغییر اتصال این تیر به RBS (بدون ورق بال) پیشنهاد می‌شود."
            )
        return fl2, chks2, warns2

    if not ok:
        warns.append(
            f"ضخامت ورق بال به سقف مجاز ({params.max_plate_thickness_mm:.0f}mm) رسید؛ فعال‌سازی ارتقا به ST52 یا تغییر اتصال به RBS پیشنهاد می‌شود."
        )
    return fl, chks, warns


def _design_web_splice_and_col_tab(
    d: float,
    tf: float,
    tw: float,
    vf: float,
    fy_b: float,
    fu_b: float,
    fy_p: float,
    fu_p: float,
    fue: float,
    params: DesignParameters,
) -> Tuple[Dict[str, Any], List[CheckItem], List[str]]:
    """طراحی وصله پیچی دوطرفه جان با قید سقف ضخامت ورق + ایمن در برابر تقسیم بر صفر."""
    warnings: List[str] = []
    checks: List[CheckItem] = []

    hw_avail = max(0.08, round_down_mm(d - 2.0 * tf - 0.030, 5.0))
    splice_gap = 0.015
    vu1 = 0.5 * vf
    max_t_m = float(getattr(params, "max_plate_thickness_mm", 40.0)) / 1000.0

    chosen_web: Optional[Dict[str, Any]] = None
    allowed_web_bolts = get_allowed_bolts(params, ["M16", "M20", "M22", "M24", "M27", "M30"])

    # اگر با ST37 ضخامت ورق جان به سقف خورد، دور دوم با ST52 تست می‌شود
    steel_passes = [(fy_p, fu_p, params.plate_material_name)]
    if getattr(params, "auto_upgrade_plate_to_st52", True) and fy_p < 350_000.0:
        fy_52, fu_52 = get_plate_fy_fu(params, upgraded_st52=True)
        steel_passes.append((fy_52, fu_52, "ST52 (ارتقای خودکار)"))

    for cur_fy_p, cur_fu_p, steel_lbl in steel_passes:
        min_web_d = 0.022 if d >= 0.70 else (0.020 if d >= 0.45 else 0.016)
        filt_wc = [bn for bn in allowed_web_bolts if get_bolt_properties(bn, params.bolt_grade)['d_m'] >= min_web_d - 1e-6]
        for b_name in (filt_wc or allowed_web_bolts):
            bp = get_bolt_properties(b_name, params.bolt_grade, slip_critical=False)
            d_b = bp["d_m"]
            d_h = bp["hole_m"]

            s_base = round_up_mm(3.0 * d_h, 5.0)
            le_base = round_up_mm(2.0 * d_h, 5.0)

            rn_slip = max(1e-6, calc_bolt_slip_capacity(bp["tb_kn"], mu=params.slip_mu, ns=1))
            rn_shear = max(1e-6, calc_bolt_shear_capacity(bp["area_m2"], bp["fnv_kn_m2"], ns=1, phi=0.9))
            rn_bm_brg, rn_bm_tear, _ = calc_bolt_bearing_tearout(d_b, d_h, tw, fu_b, s_base, le_base, phi=0.9)
            rn_bolt_eff = min(rn_shear, 0.5 * rn_bm_brg, 0.5 * rn_bm_tear)
            if rn_bolt_eff <= 1e-6:
                continue

            n_min = max(4, int(math.ceil(vu1 / rn_bolt_eff)))
            if n_min % 2 != 0:
                n_min += 1

            found_for_bolt = False
            for n_add in (0, 2, 4, 6, 8):
                layout = _find_best_web_bolt_layout(hw_avail, s_base, s_base, le_base, le_base, n_min + n_add)
                if layout is None:
                    continue

                n_b = layout["n_bolts"]
                cols = layout["cols"]
                rows = layout["rows"]
                ip_m2 = layout["Ip_m2"]
                bw_one = layout["bw_one_m"]
                hw_act = layout["hw_actual_m"]

                ecc = 0.5 * bw_one + 0.5 * splice_gap
                mu1 = vu1 * ecc

                x_max = 0.5 * (cols - 1) * s_base
                y_max = 0.5 * (rows - 1) * s_base
                r_vy = (vu1 / n_b) + (mu1 * x_max / ip_m2 if ip_m2 > 1e-9 else 0.0)
                r_vx = (mu1 * y_max / ip_m2) if ip_m2 > 1e-9 else 0.0
                ru_bolt = math.hypot(r_vx, r_vy)

                if ru_bolt > rn_shear or (2.0 * ru_bolt) > min(rn_bm_brg, rn_bm_tear):
                    continue

                tp_w, _ = select_plate_thickness_capped(max(0.5 * tw, 0.008), params, min_t_m=0.008)
                plate_ok = False
                vn_y = vn_r = mn_y = mn_r = rn_pl_brg = rn_pl_tear = 0.0

                for _ in range(12):
                    agv = hw_act * tp_w
                    anv = max(1e-5, hw_act - rows * d_h) * tp_w
                    vn_y = 0.6 * cur_fy_p * agv
                    vn_r = 0.9 * 0.6 * cur_fu_p * anv

                    z_g, z_n = _calc_web_plate_z_net(hw_act, tp_w, rows, d_h, s_base)
                    mn_y = cur_fy_p * z_g
                    mn_r = 0.9 * cur_fu_p * z_n

                    rn_pl_brg, rn_pl_tear, _ = calc_bolt_bearing_tearout(d_b, d_h, tp_w, cur_fu_p, s_base, le_base, phi=0.9)

                    if (
                        vu1 <= vn_y
                        and vu1 <= vn_r
                        and mu1 <= mn_y
                        and mu1 <= mn_r
                        and ru_bolt <= rn_pl_brg
                        and ru_bolt <= rn_pl_tear
                    ):
                        plate_ok = True
                        break
                    if tp_w + 1e-6 >= max_t_m:
                        break
                    t_next, _ = select_plate_thickness_capped(tp_w + 0.002, params, min_t_m=0.008)
                    if t_next <= tp_w + 1e-6:
                        break
                    tp_w = t_next

                if not plate_ok:
                    continue

                # ورق تکی اتصال جان دستک به بال ستون (با محافظت h_col_tab >= 0.05m)
                h_col_tab = max(0.05, round_down_mm(d - 2.0 * tf - 0.020, 5.0))
                t_col_tab_req = vf / max(1e-6, h_col_tab * 0.6 * params.plate_ry * cur_fy_p)
                t_col_tab, col_tab_exc = select_plate_thickness_capped(max(t_col_tab_req, tw), params, min_t_m=0.008)
                fr_col_weld = vf / max(0.05, 2.0 * h_col_tab)
                aw_col, _, _, col_weld_ok = select_fillet_weld_size(
                    fr_col_weld, t_col_tab, t_col_tab, fue, min_override_m=0.008
                )

                chosen_web = {
                    "plate_steel": steel_lbl,
                    "splice_plate_thickness_mm": round(tp_w * 1000.0, 1),
                    "splice_plate_height_mm": round(hw_act * 1000.0, 1),
                    "splice_plate_width_one_side_mm": round(bw_one * 1000.0, 1),
                    "splice_plate_total_width_mm": round((2.0 * bw_one + splice_gap) * 1000.0, 1),
                    "eccentricity_mm": round(ecc * 1000.0, 1),
                    "Vu1_per_plate_kN": round(vu1, 2),
                    "Mu1_per_plate_kNm": round(mu1, 2),
                    "bolt_type": b_name,
                    "bolt_grade": params.bolt_grade,
                    "bolt_count_per_side": n_b,
                    "bolt_cols_per_side": cols,
                    "bolt_rows_per_side": rows,
                    "bolt_spacing_mm": round(s_base * 1000.0, 1),
                    "bolt_edge_mm": round(le_base * 1000.0, 1),
                    "critical_bolt_ru_kN": round(ru_bolt, 2),
                    "col_shear_tab_height_mm": round(h_col_tab * 1000.0, 1),
                    "col_shear_tab_thickness_mm": round(t_col_tab * 1000.0, 1),
                    "col_shear_tab_weld_mm": round(aw_col * 1000.0, 1),
                    "col_shear_tab_weld_ok": col_weld_ok,
                }

                checks.extend([
                    CheckItem("تسلیم برشی ورق وصله جان", "10-2-9-4", vu1, vn_y, "kN", steel_lbl),
                    CheckItem("گسیختگی برشی ورق وصله جان", "10-2-9-4", vu1, vn_r, "kN", steel_lbl),
                    CheckItem("تسلیم خمشی ورق وصله جان", "10-2-9-4", mu1, mn_y, "kN·m", steel_lbl),
                    CheckItem("گسیختگی خمشی ورق وصله جان", "10-2-9-4", mu1, mn_r, "kN·m", steel_lbl),
                    CheckItem("برش پیچ بحرانی وصله جان", "10-2-9-3", ru_bolt, rn_shear, "kN/bolt"),
                    CheckItem("لهیدگی و پارگی جان تیر در وصله", "10-2-9-3", 2.0 * ru_bolt, min(rn_bm_brg, rn_bm_tear), "kN/bolt"),
                    CheckItem("لهیدگی و پارگی ورق وصله جان", "10-2-9-3", ru_bolt, min(rn_pl_brg, rn_pl_tear), "kN/bolt"),
                ])
                if col_tab_exc:
                    warnings.append("ضخامت ورق جان دستک به ستون به سقف مجاز رسید؛ جوش CJP مستقیم جان دستک به ستون توصیه می‌شود.")
                elif not col_weld_ok:
                    warnings.append("بعد جوش ورق جان دستک به ستون از حداکثر ضخامت ورق بیشتر است (جوش CJP توصیه می‌شود).")
                found_for_bolt = True
                break
            if found_for_bolt:
                break
        if chosen_web is not None:
            break

    if chosen_web is None:
        warnings.append("چیدمان پیچ‌های وصله جان در ارتفاع خالص جان تیر جا نشد یا پاسخگوی برش نبود.")
        chosen_web = {"bolt_type": "FAILED", "bolt_count_per_side": 0}
        checks.append(CheckItem("طراحی وصله جان", "10-2-9", vf, 0.0, "kN", passed=False))

    return chosen_web, checks, warnings


def design_tree_splice(
    beam: BeamData, params: DesignParameters, ductility: Optional[str] = None
) -> ConnectionDesignResult:
    """طراحی کامل اتصال درختی با قید سقف ضخامت ورق و ارتقای تطبیقی ST52."""
    sec, mat = get_beam_sec_and_mat(beam, params)
    fy_p, fu_p = get_plate_fy_fu(params)
    fue = get_weld_fue(params)

    duc = (ductility or (params.ductility_x if beam.direction == "X" else params.ductility_y)).upper()
    d, bf, tf, tw = sec.d, sec.bf, sec.tf, sec.tw

    min_ld = 7.0 if duc == "SMF" else 5.0
    prequal = {
        "beam_depth_le_1000mm": d <= 1.00 + 1e-6,
        "flange_thick_le_30mm": tf <= 0.030 + 1e-6,
        "span_to_depth_ok": (beam.length_real / d) >= min_ld if d > 0 else False,
    }
    warnings: List[str] = []
    if not prequal["beam_depth_le_1000mm"]:
        warnings.append(f"عمق تیر ({d*1000:.0f}mm) از حد مجاز 1000mm بیشتر است.")
    if not prequal["flange_thick_le_30mm"]:
        warnings.append(f"ضخامت بال ({tf*1000:.1f}mm) از حد مجاز 30mm بیشتر است.")
    if not prequal["span_to_depth_ok"]:
        warnings.append(f"نسبت دهانه به عمق ({beam.length_real/d:.2f}) از حداقل {min_ld} کمتر است.")

    sh = 0.0
    # مبحث ۱۰ ۱۴۰۱ (بند ۱۰-۳-۳-۳-۶ و ۱۰-۳-۳-۳-۱۲): Cpr استاندارد (1.1..1.2) و لنگر/برش در محل واقعی وصله خارج از ناحیه حفاظت‌شده
    demands = compute_beam_seismic_demands(beam, params, sh_m=sh, ductility=duc, is_wuf_w=True)  # دستک WUF-W در بر ستون (Cpr=1.4 در SMF طبق بند 10-3-7-6)
    vn_beam, cv1, _ = compute_beam_web_shear_capacity(sec, mat)
    mp_beam = mat.fy * sec.z33
    # فاصله واقعی مرکز وصله تا بر ستون (خارج از ناحیه حفاظت‌شده: حداقل d + 0.35m و متناسب با دهانه)
    x_splice_m = min(0.28 * max(1.0, demands.l_real), max(d + 0.35, 0.16 * max(1.0, demands.l_real)))
    m_fbd_splice = max(0.0, demands.mpr - demands.vh * x_splice_m + 0.5 * demands.qu * (x_splice_m ** 2))
    # بند ۱۰-۳-۳-۳-۱۲-الف: حداقل لنگر طرح وصله برابر Mp و حداکثر لنگر پیکره آزاد در محل وصله
    mf_splice = max(mp_beam, min(demands.mf, m_fbd_splice))
    # بند ۱۰-۳-۳-۳-۱۲-ب: حداقل برش طرح وصله برابر 0.75 * 0.6 * Fy * Aw یا برش پیکره آزاد در محل وصله
    v_fbd_splice = abs(demands.vh - demands.qu * x_splice_m)
    vf_splice = max(v_fbd_splice, 0.75 * 0.60 * mat.fy * (d - 2.0 * tf) * tw)

    checks: List[CheckItem] = [
        CheckItem("ظرفیت برشی جان تیر", "10-2-7-2", demands.vf, vn_beam, "kN", f"0.6*Fy*Aw*Cv1 (Cv1={cv1:.2f})"),
    ]

    flange_dict, fl_checks, fl_warns = _design_flange_splice(
        d=d, bf=bf, tf=tf, tw=tw, mf=mf_splice,
        fy_b=mat.fy, fu_b=mat.fu, params=params,
    )
    checks.extend(fl_checks)
    warnings.extend(fl_warns)

    web_dict, wb_checks, wb_warns = _design_web_splice_and_col_tab(
        d=d, tf=tf, tw=tw, vf=vf_splice,
        fy_b=mat.fy, fu_b=mat.fu, fy_p=fy_p, fu_p=fu_p, fue=fue, params=params,
    )
    checks.extend(wb_checks)
    warnings.extend(wb_warns)

    # ۵) طراحی و کنترل سوراخ دسترسی جوشکاری دستک به ستون (بند ۱۰-۳-۲-۱۱-۵ — شکل ۱۰-۳-۲-۱)
    wah = design_weld_access_hole(sec, "TREE_SPLICE", ductility=duc)
    checks.append(CheckItem("سوراخ دسترسی جوش دستک (شکل ۱۰-۳-۲-۱)", wah["clause"], wah["alpha_deg"], 25.0, "deg", wah["summary_text"], passed=wah["is_ok"]))
    if wah.get("heavy_section_gt40mm"):
        warnings.append("بند ۱۰-۲-۹-۱-۴ / ۱۰-۳-۲-۱۱-۵: ضخامت ورق دستک بیش از ۴۰mm است — سنگ‌زنی لبه‌های سوراخ دسترسی (ناهمواری ≤ 13µm) الزامی است.")

    return ConnectionDesignResult(
        beam_name=beam.name,
        beam_label=beam.label,
        story=beam.story,
        beam_section=beam.section_name,
        direction=beam.direction,
        conn_type="TREE_SPLICE",
        ductility=duc,
        sh_m=sh,
        demands={
            "qu_kN_m": round(demands.qu, 2),
            "Mpr_kNm": round(demands.mpr, 2),
            "Vh_kN": round(demands.vh, 2),
            "Mf_kNm": round(demands.mf, 2),
            "Vf_kN": round(demands.vf, 2),
            "x_splice_m": round(x_splice_m, 3),
            "Mf_splice_kNm": round(mf_splice, 2),
            "Vf_splice_kN": round(vf_splice, 2),
            "Cpr": demands.cpr,
            "Ry": demands.ry,
        },
        prequalification=prequal,
        geometry={
            "L_real_m": round(demands.l_real, 3),
            "Lh_m": round(demands.lh, 3),
            "sh_mm": 0.0,
            "stub_length_cm": flange_dict["stub_length_cm"],
            "weld_access_hole": wah,
        },
        flange_connection=flange_dict,
        web_connection=web_dict,
        checks=checks,
        warnings=warnings,
    )