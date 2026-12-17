# -*- coding: utf-8 -*-
"""
design/tree_splice.py
طراحی اتصال گیردار درختی (دستک متصل به ستون WUF-W + وصله پیچی اصطکاکی بال و جان تیر)
مطابق ضوابط مبحث دهم (بندهای 10-3-7-6 و 10-2-9) — کاملاً مستقل از ETABS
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
    compute_beam_seismic_demands,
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


def _sum_of_squares_1d(count: int, spacing: float) -> float:
    """مجموع مربعات فواصل نقاط متقارن از مرکز ثقل در یک ردیف یا ستون."""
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
    """ممان اینرسی قطبی گروه پیچ: Ip = Σ(x_i^2 + y_i^2) بر حسب m^2."""
    sum_x2 = num_rows * _sum_of_squares_1d(num_cols, s_h)
    sum_y2 = num_cols * _sum_of_squares_1d(num_rows, s_v)
    return sum_x2 + sum_y2


def _calc_web_plate_z_net(hw: float, tp: float, num_rows: int, d_hole: float, s_v: float) -> Tuple[float, float]:
    """محاسبه دقیق Z_gross و Z_net ورق وصله جان پس از کسر سوراخ‌ها (رفع باگ ردیف زوج)."""
    z_gross = (tp * (hw ** 2)) / 4.0
    if num_rows <= 0:
        return z_gross, z_gross

    if num_rows % 2 == 0:
        # فاصله ردیف‌های سوراخ از محور خنثی: s/2, 3s/2, 5s/2, ...
        sum_y_half = sum((i - 0.5) * s_v for i in range(1, (num_rows // 2) + 1))
        z_deduct = 2.0 * d_hole * tp * sum_y_half
    else:
        # یک سوراخ روی محور خنثی + جفت سوراخ‌ها در فواصل s, 2s, ...
        sum_y_half = sum(i * s_v for i in range(1, (num_rows // 2) + 1))
        z_deduct = (tp * (d_hole ** 2)) / 4.0 + 2.0 * d_hole * tp * sum_y_half

    return z_gross, max(0.0, z_gross - z_deduct)


def _find_best_web_bolt_layout(
    hw_avail: float, s_v: float, s_h: float, le_v: float, le_h: float, n_min: int
) -> Optional[Dict[str, Any]]:
    """یافتن بهینه‌ترین چیدمان متقارن (ستون × ردیف) با بیشینه Ip که داخل ارتفاع ورق جا بگیرد."""
    if hw_avail < 2.0 * le_v:
        return None
    max_rows = int(math.floor((hw_avail - 2.0 * le_v) / s_v)) + 1
    if max_rows < 2:
        return None

    best: Optional[Dict[str, Any]] = None
    # جستجو برای تعداد پیچ از n_min به بالا تا اولین چیدمان بهینه پیدا شود
    for n_try in range(max(4, n_min), max(4, n_min) + 12):
        if n_try % 2 != 0:
            continue
        valid = []
        for cols in range(2, n_try + 1):
            if n_try % cols != 0:
                continue
            rows = n_try // cols
            if 2 <= rows <= max_rows:
                ip = _calc_polar_moment(rows, cols, s_v, s_h)
                valid.append((ip, cols, rows))
        if valid:
            # اولویت با بیشترین ممان اینرسی قطبی Ip
            ip_best, cols_b, rows_b = max(valid, key=lambda x: x[0])
            bw_one = round_up_mm(2.0 * le_h + (cols_b - 1) * s_h, 5.0)
            hw_act = round_up_mm(2.0 * le_v + (rows_b - 1) * s_v, 5.0)
            if hw_act <= hw_avail + 1e-4:
                best = {
                    "n_bolts": n_try,
                    "cols": cols_b,
                    "rows": rows_b,
                    "Ip_m2": ip_best,
                    "bw_one_m": bw_one,
                    "hw_actual_m": hw_act,
                }
                break
    return best


def _design_flange_splice(
    d: float,
    bf: float,
    tf: float,
    tw: float,
    mf: float,
    fy_b: float,
    fu_b: float,
    fy_p: float,
    fu_p: float,
    params: DesignParameters,
) -> Tuple[Dict[str, Any], List[CheckItem], List[str]]:
    """طراحی وصله پیچی اصطکاکی بال (ورق بالایی کامل + دو ورق پایینی در طرفین جان)."""
    warnings: List[str] = []
    checks: List[CheckItem] = []

    # حداکثر قطر پیچ برای جلوگیری از گسیختگی مقطع خالص بال تیر پیش از تسلیم (AISC 358)
    d_bolt_max = (bf / 2.0) * (1.0 - (params.plate_ry * fy_b) / (params.plate_rt * fu_b)) - 0.003

    flange_candidates = get_allowed_bolts(params)
    selected_bolt: Optional[str] = None
    for b_name in reversed(flange_candidates):
        bp_try = get_bolt_properties(b_name, params.bolt_grade, slip_critical=True)
        if bp_try["d_m"] <= d_bolt_max + 1e-6:
            selected_bolt = b_name
            break
    if selected_bolt is None:
        selected_bolt = flange_candidates[0]
        warnings.append(
            f"عرض بال تیر ({bf*1000:.0f}mm) برای معیار حداکثر قطر پیچ (d_max={d_bolt_max*1000:.1f}mm) کوچک است؛ {selected_bolt} لحاظ شد."
        )

    bp = get_bolt_properties(selected_bolt, params.bolt_grade, slip_critical=True)
    d_b = bp["d_m"]
    d_h = bp["hole_m"]

    # نیروی محوری در هر بال تیر
    f_flange = mf / max(0.05, d - tf)

    # عرض ورق‌های پایینی در طرفین جان (با کسر 25mm برای ماهیچه جان)
    w_bot = max(0.030, round_down_mm((bf - tw) / 2.0 - 0.025, 2.0))

    # ضخامت اولیه ورق‌های بالا و پایین (اصلاح باگ واحد 0.025 متر به‌جای 25!)
    if tf >= 0.025:
        tp_top = snap_plate_thickness_m(max(0.008, tf - 0.010),available_mm=params.available_plate_thicknesses_mm)
        tp_bot = snap_plate_thickness_m(max(0.008, tf - 0.005),available_mm=params.available_plate_thicknesses_mm)
    else:
        tp_top = snap_plate_thickness_m(max(0.008, tf - 0.005),available_mm=params.available_plate_thicknesses_mm)
        tp_bot = snap_plate_thickness_m(max(0.008, tf),available_mm=params.available_plate_thicknesses_mm)

    # تکرار امن برای ارضای تسلیم و گسیختگی کششی ورق‌های وصله بال (با d_hole صحیح!)
    f_top = f_bot = a_top = a_bot = an_top = an_bot = 0.0
    for _ in range(15):
        a_top = tp_top * bf
        a_bot = tp_bot * w_bot
        denom = a_top + 2.0 * a_bot
        f_top = (a_top / denom) * f_flange
        f_bot = (a_bot / denom) * f_flange

        an_top = max(1e-5, (bf - 2.0 * d_h)) * tp_top
        an_bot = max(1e-5, (w_bot - 1.0 * d_h)) * tp_bot

        yield_ok = (f_top <= fy_p * a_top) and (f_bot <= fy_p * a_bot)
        rupt_ok = (f_top <= 0.9 * fu_p * an_top) and (f_bot <= 0.9 * fu_p * an_bot)
        if yield_ok and rupt_ok:
            break
        tp_top = snap_plate_thickness_m(tp_top + 0.002,available_mm=params.available_plate_thicknesses_mm)
        tp_bot = snap_plate_thickness_m(tp_bot + 0.002,available_mm=params.available_plate_thicknesses_mm)

    # فواصل استاندارد پیچ‌ها مطابق مبحث ۱۰ (بدون بازگشت معیوب)
    t_min_fl = min(tp_top, tp_bot, tf)
    s_min = round_up_mm(3.0 * d_b, 5.0)
    s_max = round_down_mm(min(14.0 * t_min_fl, 0.180), 5.0)
    s_bolt = max(s_min, min(s_max, round_up_mm(max(0.080, 3.0 * d_b), 5.0)))

    le_min = round_up_mm(2.0 * d_b, 5.0)
    le_max = round_down_mm(min(8.0 * t_min_fl, 0.125), 5.0)
    le_bolt = max(le_min, min(le_max, round_up_mm(max(0.050, 2.0 * d_b), 5.0)))

    # تعداد پیچ در هر طرف وصله (کنترل لغزش بحرانی + برش + لهیدگی + پارگی)
    rn_slip = calc_bolt_slip_capacity(bp["tb_kn"], mu=params.slip_mu, ns=1)
    rn_shear = calc_bolt_shear_capacity(bp["area_m2"], bp["fnv_kn_m2"], ns=1, phi=0.9)

    rn_brg_top, rn_tear_top, lc1 = calc_bolt_bearing_tearout(d_b, d_h, tp_top, fu_p, s_bolt, le_bolt, phi=0.9)
    rn_brg_bot, rn_tear_bot, _ = calc_bolt_bearing_tearout(d_b, d_h, tp_bot, fu_p, s_bolt, le_bolt, phi=0.9)
    rn_brg_bm, rn_tear_bm, _ = calc_bolt_bearing_tearout(d_b, d_h, tf, fu_b, s_bolt, le_bolt, phi=0.9)

    # تعداد پیچ در هر طرف وصله (هر پیچ دو سطح برشی روی بال تیر دارد: یکی بالا یکی پایین)
    n_req_slip = max(f_top / rn_slip, (2.0 * f_bot) / rn_slip)
    n_req_shear = max(f_top / rn_shear, (2.0 * f_bot) / rn_shear)
    n_req_brg = max(
        f_top / min(rn_brg_top, rn_tear_top),
        (2.0 * f_bot) / min(rn_brg_bot, rn_tear_bot),
        f_flange / min(rn_brg_bm, rn_tear_bm),
    )

    n_bolt = max(4, int(math.ceil(max(n_req_slip, n_req_shear, n_req_brg))))
    if n_bolt % 2 != 0:
        n_bolt += 1

    # کنترل گسیختگی قالبی در بال تیر (با افزایش ردیف در صورت نیاز)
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
    # طول دستک متصل به ستون (به سانتی‌متر و میلی‌متر: حداقل d + نصف طول وصله)
    stub_len_m = round_up_mm(len_one_side + d, 50.0)

    ru_top = f_top / n_bolt
    ru_bot = f_bot / (n_bolt / 2.0)
    ru_max = max(ru_top, ru_bot)
    ru_beam = ru_top + ru_bot

    checks.extend([
        CheckItem("تسلیم کششی ورق بال بالا", "10-2-9-4", f_top, fy_p * a_top, "kN"),
        CheckItem("تسلیم کششی ورق بال پایین", "10-2-9-4", f_bot, fy_p * a_bot, "kN"),
        CheckItem("گسیختگی کششی ورق بال بالا", "10-2-9-4", f_top, 0.9 * fu_p * an_top, "kN"),
        CheckItem("گسیختگی کششی ورق بال پایین", "10-2-9-4", f_bot, 0.9 * fu_p * an_bot, "kN"),
        CheckItem("لغزش بحرانی پیچ‌های بال", "10-2-9-3-5", max(f_top, 2.0 * f_bot), rn_slip * n_bolt, "kN"),
        CheckItem("برش پیچ‌های بال", "10-2-9-3", ru_max, rn_shear, "kN/bolt"),
        CheckItem("لهیدگی و پارگی در ورق بالا", "10-2-9-3", ru_top, min(rn_brg_top, rn_tear_top), "kN/bolt"),
        CheckItem("لهیدگی و پارگی در ورق پایین", "10-2-9-3", ru_bot, min(rn_brg_bot, rn_tear_bot), "kN/bolt"),
        CheckItem("لهیدگی و پارگی در بال تیر", "10-2-9-3", ru_beam, min(rn_brg_bm, rn_tear_bm), "kN/bolt"),
        CheckItem("گسیختگی قالبی در بال تیر", "10-2-9-4", f_flange, rn_block_fl, "kN"),
    ])

    flange_dict = {
        "tp_top_mm": round(tp_top * 1000.0, 1),
        "width_top_mm": round(bf * 1000.0, 1),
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
    return flange_dict, checks, warnings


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
    """طراحی وصله پیچی دوطرفه جان (با اثر خروج از مرکزیت دقیق) + ورق تکی اتصال جان دستک به ستون."""
    warnings: List[str] = []
    checks: List[CheckItem] = []

    hw_avail = max(0.10, round_down_mm(d - 2.0 * tf - 0.030, 5.0))
    splice_gap = 0.015
    vu1 = 0.5 * vf  # سهم هر یک از دو ورق وصله جان (دو طرف جان تیر)

    chosen_web: Optional[Dict[str, Any]] = None

    for b_name in get_allowed_bolts(params, ["M20", "M22", "M24", "M27", "M30"]):
        bp = get_bolt_properties(b_name, params.bolt_grade, slip_critical=True)
        d_b = bp["d_m"]
        d_h = bp["hole_m"]

        s_base = round_up_mm(3.0 * d_h, 5.0)
        le_base = round_up_mm(2.0 * d_h, 5.0)

        rn_slip = calc_bolt_slip_capacity(bp["tb_kn"], mu=params.slip_mu, ns=1)
        rn_shear = calc_bolt_shear_capacity(bp["area_m2"], bp["fnv_kn_m2"], ns=1, phi=0.9)
        rn_bm_brg, rn_bm_tear, _ = calc_bolt_bearing_tearout(d_b, d_h, tw, fu_b, s_base, le_base, phi=0.9)
        # هر پیچ در وصله دوطرفه جان دو صفحه برش دارد (2*vu1 روی جان تیر -> 0.5*rn_bm_brg برای هر ورق)
        rn_bolt_eff = min(rn_slip, rn_shear, 0.5 * rn_bm_brg, 0.5 * rn_bm_tear)
        if rn_bolt_eff <= 1e-6:
            continue

        n_min = max(4, int(math.ceil(vu1 / rn_bolt_eff)))
        if n_min % 2 != 0:
            n_min += 1

        # جستجو روی تعداد پیچ و فاصله برای ارضای کنترل برداری لغزش/برش/لهیدگی با اثر لنگر خروج از مرکزیت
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

            # محاسبه برداری دقیق نیروی بحرانی‌ترین پیچ گوشه‌ای (رفع باگ کل ارتفاع در کد قدیمی!)
            x_max = 0.5 * (cols - 1) * s_base
            y_max = 0.5 * (rows - 1) * s_base
            r_vy = (vu1 / n_b) + (mu1 * x_max / ip_m2 if ip_m2 > 1e-9 else 0.0)
            r_vx = (mu1 * y_max / ip_m2) if ip_m2 > 1e-9 else 0.0
            ru_bolt = math.hypot(r_vx, r_vy)

            # کنترل پیچ (لغزش + برش + لهیدگی/پارگی جان تیر که نیروی 2*ru_bolt تحمل می‌کند)
            if ru_bolt > rn_slip or ru_bolt > rn_shear or (2.0 * ru_bolt) > min(rn_bm_brg, rn_bm_tear):
                continue

            # طراحی ضخامت هر یک از دو ورق وصله جان (اصلاح Mn1 با Z_gross خود ورق!)
            tp_w = snap_plate_thickness_m(max(0.5 * tw, 0.008), min_t_m=0.008,available_mm=params.available_plate_thicknesses_mm)
            plate_ok = False
            vn_y = vn_r = mn_y = mn_r = rn_pl_brg = rn_pl_tear = 0.0
            z_g = z_n = agv = anv = 0.0

            for _ in range(12):
                agv = hw_act * tp_w
                anv = max(1e-5, hw_act - rows * d_h) * tp_w
                vn_y = 0.6 * fy_p * agv
                vn_r = 0.9 * 0.6 * fu_p * anv

                z_g, z_n = _calc_web_plate_z_net(hw_act, tp_w, rows, d_h, s_base)
                mn_y = fy_p * z_g
                mn_r = 0.9 * fu_p * z_n

                rn_pl_brg, rn_pl_tear, _ = calc_bolt_bearing_tearout(d_b, d_h, tp_w, fu_p, s_base, le_base, phi=0.9)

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
                tp_w = snap_plate_thickness_m(tp_w + 0.002, min_t_m=0.008 , available_mm=params.available_plate_thicknesses_mm)

            if not plate_ok:
                continue

            # ورق تکی اتصال جان دستک به بال ستون (جوشی)
            h_col_tab = round_down_mm(d - 2.0 * tf - 0.020, 5.0)
            t_col_tab_req = vf / (h_col_tab * 0.6 * params.plate_ry * fy_p)
            t_col_tab = snap_plate_thickness_m(max(t_col_tab_req, tw), min_t_m=tw,available_mm=params.available_plate_thicknesses_mm)
            fr_col_weld = vf / (2.0 * h_col_tab)
            aw_col, _, _, col_weld_ok = select_fillet_weld_size(
                fr_col_weld, t_col_tab, t_col_tab, fue, min_override_m=0.008
            )

            chosen_web = {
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
                CheckItem("تسلیم برشی ورق وصله جان", "10-2-9-4", vu1, vn_y, "kN"),
                CheckItem("گسیختگی برشی ورق وصله جان", "10-2-9-4", vu1, vn_r, "kN"),
                CheckItem("تسلیم خمشی ورق وصله جان", "10-2-9-4", mu1, mn_y, "kN·m"),
                CheckItem("گسیختگی خمشی ورق وصله جان", "10-2-9-4", mu1, mn_r, "kN·m"),
                CheckItem("لغزش پیچ بحرانی وصله جان", "10-2-9-3-5", ru_bolt, rn_slip, "kN/bolt"),
                CheckItem("برش پیچ بحرانی وصله جان", "10-2-9-3", ru_bolt, rn_shear, "kN/bolt"),
                CheckItem("لهیدگی و پارگی جان تیر در وصله", "10-2-9-3", 2.0 * ru_bolt, min(rn_bm_brg, rn_bm_tear), "kN/bolt"),
                CheckItem("لهیدگی و پارگی ورق وصله جان", "10-2-9-3", ru_bolt, min(rn_pl_brg, rn_pl_tear), "kN/bolt"),
            ])
            if not col_weld_ok:
                warnings.append("بعد جوش ورق جان دستک به ستون از حداکثر ضخامت ورق بیشتر است (جوش CJP توصیه می‌شود).")
            found_for_bolt = True
            break

        if found_for_bolt:
            break

    if chosen_web is None:
        warnings.append("چیدمان پیچ‌های وصله جان در ارتفاع خالص جان تیر جا نشد یا پاسخگوی برش نبود.")
        chosen_web = {"bolt_type": "FAILED", "bolt_count_per_side": 0}
        checks.append(CheckItem("طراحی وصله جان", "10-2-9", vf, 0.0, "kN", passed=False))

    return chosen_web, checks, warnings


def design_tree_splice(
    beam: BeamData, params: DesignParameters, ductility: Optional[str] = None
) -> ConnectionDesignResult:
    """طراحی کامل اتصال درختی (WUF-W به ستون + وصله پیچی بال و جان)."""
    sec, mat = get_beam_sec_and_mat(beam, params)
    fy_p, fu_p = get_plate_fy_fu(params)
    fue = get_weld_fue(params)

    duc = (ductility or (params.ductility_x if beam.direction == "X" else params.ductility_y)).upper()
    d, bf, tf, tw = sec.d, sec.bf, sec.tf, sec.tw

    # ۱) کنترل‌های پیش‌نیاز آیین‌نامه (بند 10-3-7-2 / 10-3-7-6)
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

    # ۲) در اتصال درختی / WUF-W محل مفصل پلاستیک در بر ستون (sh = 0) و Cpr برای SMF برابر 1.4 است
    sh = 0.0
    demands = compute_beam_seismic_demands(beam, params, sh_m=sh, ductility=duc, is_wuf_w=True)
    vn_beam, cv1, _ = compute_beam_web_shear_capacity(sec, mat)

    checks: List[CheckItem] = [
        CheckItem("ظرفیت برشی جان تیر", "10-2-7-2", demands.vf, vn_beam, "kN", f"0.6*Fy*Aw*Cv1 (Cv1={cv1:.2f})"),
    ]

    # ۳) طراحی وصله بال‌ها
    flange_dict, fl_checks, fl_warns = _design_flange_splice(
        d=d, bf=bf, tf=tf, tw=tw, mf=demands.mf,
        fy_b=mat.fy, fu_b=mat.fu, fy_p=fy_p, fu_p=fu_p, params=params,
    )
    checks.extend(fl_checks)
    warnings.extend(fl_warns)

    # ۴) طراحی وصله جان و ورق اتصال به ستون
    web_dict, wb_checks, wb_warns = _design_web_splice_and_col_tab(
        d=d, tf=tf, tw=tw, vf=demands.vf,
        fy_b=mat.fy, fu_b=mat.fu, fy_p=fy_p, fu_p=fu_p, fue=fue, params=params,
    )
    checks.extend(wb_checks)
    warnings.extend(wb_warns)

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
            "Cpr": demands.cpr,
            "Ry": demands.ry,
        },
        prequalification=prequal,
        geometry={
            "L_real_m": round(demands.l_real, 3),
            "Lh_m": round(demands.lh, 3),
            "sh_mm": 0.0,
            "stub_length_cm": flange_dict["stub_length_cm"],
        },
        flange_connection=flange_dict,
        web_connection=web_dict,
        checks=checks,
        warnings=warnings,
    )