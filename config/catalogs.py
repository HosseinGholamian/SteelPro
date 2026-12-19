# -*- coding: utf-8 -*-
"""
config/catalogs.py
کاتالوگ یکپارچه پیچ‌ها، الکترود جوش، پروفیل‌های استاندارد، مصالح و ترکیب‌بارهای مبحث ۶ و ۱۰
"""

from __future__ import annotations

from typing import Any, Dict, List, Tuple


# ==============================================================================
# ۱. جدول پیچ‌های پرمقاومت (مطابق مبحث ۱۰ — جداول 10-1-5 و 10-2-9-5)
# ==============================================================================
BOLT_GRADES: Dict[str, Dict[str, float]] = {
    "A325": {"fu_mpa": 830.0, "fnv_n_mpa": 372.0, "fnv_x_mpa": 457.0, "fnt_mpa": 620.0},
    "A490": {"fu_mpa": 1040.0, "fnv_n_mpa": 469.0, "fnv_x_mpa": 579.0, "fnt_mpa": 780.0},
    "8.8":  {"fu_mpa": 800.0, "fnv_n_mpa": 360.0, "fnv_x_mpa": 450.0, "fnt_mpa": 600.0},
    "10.9": {"fu_mpa": 1000.0, "fnv_n_mpa": 450.0, "fnv_x_mpa": 560.0, "fnt_mpa": 750.0},
}

BOLT_CATALOG: Dict[str, Dict[str, float]] = {
    # standard_hole_mm: سوراخ استاندارد (اتکایی) | oversized_hole_mm: سوراخ بزرگ‌شده (اصطکاکی/لغزش بحرانی)
    # Tb_*: حداقل نیروی پیش‌تنیدگی بر حسب kN
    "M16": {"d_mm": 16.0, "hole_std_mm": 18.0, "hole_ovs_mm": 20.0, "Tb_A325": 91.0,  "Tb_A490": 114.0, "Tb_8.8": 88.0,  "Tb_10.9": 110.0},
    "M20": {"d_mm": 20.0, "hole_std_mm": 22.0, "hole_ovs_mm": 24.0, "Tb_A325": 142.0, "Tb_A490": 179.0, "Tb_8.8": 137.0, "Tb_10.9": 172.0},
    "M22": {"d_mm": 22.0, "hole_std_mm": 24.0, "hole_ovs_mm": 28.0, "Tb_A325": 176.0, "Tb_A490": 221.0, "Tb_8.8": 170.0, "Tb_10.9": 212.0},
    "M24": {"d_mm": 24.0, "hole_std_mm": 27.0, "hole_ovs_mm": 30.0, "Tb_A325": 205.0, "Tb_A490": 257.0, "Tb_8.8": 198.0, "Tb_10.9": 247.0},
    "M27": {"d_mm": 27.0, "hole_std_mm": 30.0, "hole_ovs_mm": 35.0, "Tb_A325": 267.0, "Tb_A490": 334.0, "Tb_8.8": 257.0, "Tb_10.9": 321.0},
    "M30": {"d_mm": 30.0, "hole_std_mm": 33.0, "hole_ovs_mm": 38.0, "Tb_A325": 326.0, "Tb_A490": 408.0, "Tb_8.8": 314.0, "Tb_10.9": 393.0},
    "M36": {"d_mm": 36.0, "hole_std_mm": 39.0, "hole_ovs_mm": 44.0, "Tb_A325": 475.0, "Tb_A490": 595.0, "Tb_8.8": 458.0, "Tb_10.9": 572.0},
}

BOLT_ORDER: List[str] = ["M16", "M20", "M22", "M24", "M27", "M30", "M36"]


# ==============================================================================
# ۲. الکترود جوش و ضوابط حداقل/حداکثر بعد جوش گوشه (مبحث ۱۰)
# ==============================================================================
WELD_ELECTRODES: Dict[str, float] = {
    "E60": 415_000.0,  # kN/m² (415 MPa)
    "E70": 485_000.0,  # kN/m² (485 MPa)
    "E80": 550_000.0,  # kN/m² (550 MPa)
}


def get_fillet_weld_limits_m(t_thin_m: float, t_thick_m: float) -> Tuple[float, float]:
    """برگشت (aw_min, aw_max) بر حسب متر طبق جدول 10-2-9-1 مبحث ۱۰."""
    t_min_mm = min(t_thin_m, t_thick_m) * 1000.0
    if t_min_mm <= 6.0:
        aw_min = 3.0
    elif t_min_mm <= 12.0:
        aw_min = 5.0
    elif t_min_mm <= 20.0:
        aw_min = 6.0
    else:
        aw_min = 8.0

    aw_max = t_min_mm if t_min_mm < 6.0 else max(3.0, t_min_mm - 2.0)
    return aw_min / 1000.0, aw_max / 1000.0


# ==============================================================================
# ۳. پروفیل‌های نبشی (برای اتصال جان WFP)
# ==============================================================================
ANGLE_PROFILES: List[Dict[str, Any]] = [
    {"name": "L40x4",   "leg_mm": 40,  "t_mm": 4,  "r1_mm": 6.0},
    {"name": "L50x5",   "leg_mm": 50,  "t_mm": 5,  "r1_mm": 7.0},
    {"name": "L50x6",   "leg_mm": 50,  "t_mm": 6,  "r1_mm": 7.0},
    {"name": "L60x6",   "leg_mm": 60,  "t_mm": 6,  "r1_mm": 8.0},
    {"name": "L70x7",   "leg_mm": 70,  "t_mm": 7,  "r1_mm": 9.0},
    {"name": "L80x8",   "leg_mm": 80,  "t_mm": 8,  "r1_mm": 10.0},
    {"name": "L90x9",   "leg_mm": 90,  "t_mm": 9,  "r1_mm": 11.0},
    {"name": "L100x8",  "leg_mm": 100, "t_mm": 8,  "r1_mm": 12.0},
    {"name": "L100x10", "leg_mm": 100, "t_mm": 10, "r1_mm": 12.0},
    {"name": "L120x10", "leg_mm": 120, "t_mm": 10, "r1_mm": 13.0},
    {"name": "L120x12", "leg_mm": 120, "t_mm": 12, "r1_mm": 13.0},
    {"name": "L150x12", "leg_mm": 150, "t_mm": 12, "r1_mm": 16.0},
    {"name": "L150x15", "leg_mm": 150, "t_mm": 15, "r1_mm": 16.0},
    {"name": "L180x18", "leg_mm": 180, "t_mm": 18, "r1_mm": 18.0},
]

# ضخامت‌های استاندارد ورق در بازار ایران (mm)
STANDARD_PLATE_THICKNESS_MM: List[float] = [6, 8, 10, 12, 15, 20, 25, 30, 35, 40, 45, 50]


# ==============================================================================
# ۴. کاتالوگ مصالح و مقاطع استاندارد برای Pre-Processor و تزریق به ETABS
# ==============================================================================
STEEL_MATERIALS_CATALOG: Dict[str, Dict[str, float]] = {
    "ST37": {"fy_mpa": 240.0, "fu_mpa": 370.0, "ry": 1.15, "rt": 1.15, "e_mpa": 200_000.0, "weight_kn_m3": 78.5},
    "ST52": {"fy_mpa": 360.0, "fu_mpa": 520.0, "ry": 1.15, "rt": 1.15, "e_mpa": 200_000.0, "weight_kn_m3": 78.5},
    "A36":  {"fy_mpa": 250.0, "fu_mpa": 400.0, "ry": 1.30, "rt": 1.20, "e_mpa": 200_000.0, "weight_kn_m3": 78.5},
    "A992": {"fy_mpa": 345.0, "fu_mpa": 450.0, "ry": 1.10, "rt": 1.10, "e_mpa": 200_000.0, "weight_kn_m3": 78.5},
}

# ابعاد بر حسب میلی‌متر: (d, bf, tf, tw)
IPE_CATALOG_MM: Dict[str, Tuple[float, float, float, float]] = {
    "IPE140": (140, 73,  6.9,  4.7),
    "IPE160": (160, 82,  7.4,  5.0),
    "IPE180": (180, 91,  8.0,  5.3),
    "IPE200": (200, 100, 8.5,  5.6),
    "IPE220": (220, 110, 9.2,  5.9),
    "IPE240": (240, 120, 9.8,  6.2),
    "IPE270": (270, 135, 10.2, 6.6),
    "IPE300": (300, 150, 10.7, 7.1),
    "IPE330": (330, 160, 11.5, 7.5),
    "IPE360": (360, 170, 12.7, 8.0),
    "IPE400": (400, 180, 13.5, 8.6),
    "IPE450": (450, 190, 14.6, 9.4),
    "IPE500": (500, 200, 16.0, 10.2),
    "IPE550": (550, 210, 17.2, 11.1),
    "IPE600": (600, 220, 19.0, 12.0),
}

IPB_CATALOG_MM: Dict[str, Tuple[float, float, float, float]] = {
    "IPB160": (160, 160, 13.0, 8.0),
    "IPB180": (180, 180, 14.0, 8.5),
    "IPB200": (200, 200, 15.0, 9.0),
    "IPB220": (220, 220, 16.0, 9.5),
    "IPB240": (240, 240, 17.0, 10.0),
    "IPB260": (260, 260, 17.5, 10.0),
    "IPB280": (280, 280, 18.0, 10.5),
    "IPB300": (300, 300, 19.0, 11.0),
    "IPB320": (320, 300, 20.5, 11.5),
    "IPB340": (340, 300, 21.5, 12.0),
    "IPB360": (360, 300, 22.5, 12.5),
    "IPB400": (400, 300, 24.0, 13.5),
    "IPB450": (450, 300, 26.0, 14.0),
    "IPB500": (500, 300, 28.0, 14.5),
}

# ==============================================================================
# ۵. قالب استاندارد ترکیب بارهای مبحث ۶ (روش LRFD) برای تزریق در ETABS
# ==============================================================================
def build_inbc6_lrfd_combos(
    dead: List[str],
    live_full: List[str],
    live_red: List[str],
    snow: List[str],
    ex_cases: List[str],
    ey_cases: List[str],
    omega_x: float = 3.0,
    omega_y: float = 3.0,
    rho_x: float = 1.0,
    rho_y: float = 1.0,
    sds_ev_factor: float = 0.2,
) -> Dict[str, List[Tuple[str, float]]]:
    """
    تولید دیکشنری کامل ترکیب‌بارهای مبحث ۶ (ثقلی، لرزه‌ای ۱۰۰-۳۰ و تشدیدیافته Ω0)
    آماده برای پیش‌نمایش در GUI و تزریق مستقیم به ETABS.
    """
    combos: Dict[str, List[Tuple[str, float]]] = {}

    def _add(items: List[Tuple[str, float]], names: List[str], factor: float) -> None:
        if abs(factor) < 1e-9:
            return
        for n in names:
            if n:
                items.append((n, round(factor, 4)))

    # 1) 1.4D
    c1: List[Tuple[str, float]] = []
    _add(c1, dead, 1.4)
    if c1:
        combos["LRFD_1_1.4D"] = c1

    # 2) 1.2D + 1.6L + 0.5S
    c2: List[Tuple[str, float]] = []
    _add(c2, dead, 1.2)
    _add(c2, live_full + live_red, 1.6)
    _add(c2, snow, 0.5)
    if c2:
        combos["LRFD_2_1.2D+1.6L"] = c2

    # 3) 1.2D + 1.6S + (1.0L_full + 0.5L_red)
    if snow:
        c3: List[Tuple[str, float]] = []
        _add(c3, dead, 1.2)
        _add(c3, snow, 1.6)
        _add(c3, live_full, 1.0)
        _add(c3, live_red, 0.5)
        combos["LRFD_3_1.2D+1.6S+L"] = c3

    # 4) ترکیب‌های لرزه‌ای استاندارد (100% یک جهت + 30% جهت عمود)
    ev = sds_ev_factor  # 0.2*SDS ≈ 0.2 * 0.875 ~ 0.20 (قابل تنظیم توسط کاربر)
    idx = 1
    for ex in (ex_cases or [""]):
        for ey in (ey_cases or [""]):
            if not ex and not ey:
                continue
            for sgn_x, sgn_y in ((1, 1), (1, -1), (-1, 1), (-1, -1)):
                # حالت A: 1.2D + Ev + L + 0.2S ± (ρ*Ex ± 0.3*ρ*Ey)
                if ex:
                    ca: List[Tuple[str, float]] = []
                    _add(ca, dead, 1.2 + ev)
                    _add(ca, live_full, 1.0)
                    _add(ca, live_red, 0.5)
                    _add(ca, snow, 0.2)
                    ca.append((ex, round(sgn_x * rho_x, 4)))
                    if ey:
                        ca.append((ey, round(sgn_y * 0.3 * rho_y, 4)))
                    combos[f"LRFD_EX_{idx}"] = ca

                    # حالت تشدیدیافته Ω0 در جهت X
                    ct_x: List[Tuple[str, float]] = []
                    _add(ct_x, dead, 1.2 + ev)
                    _add(ct_x, live_full, 1.0)
                    _add(ct_x, live_red, 0.5)
                    _add(ct_x, snow, 0.2)
                    ct_x.append((ex, round(sgn_x * omega_x, 4)))
                    if ey:
                        ct_x.append((ey, round(sgn_y * 0.3 * omega_y, 4)))
                    combos[f"TASHDID_EX_{idx}"] = ct_x

                if ey:
                    cb: List[Tuple[str, float]] = []
                    _add(cb, dead, 1.2 + ev)
                    _add(cb, live_full, 1.0)
                    _add(cb, live_red, 0.5)
                    _add(cb, snow, 0.2)
                    cb.append((ey, round(sgn_y * rho_y, 4)))
                    if ex:
                        cb.append((ex, round(sgn_x * 0.3 * rho_x, 4)))
                    combos[f"LRFD_EY_{idx}"] = cb

                    # حالت تشدیدیافته Ω0 در جهت Y
                    ct_y: List[Tuple[str, float]] = []
                    _add(ct_y, dead, 1.2 + ev)
                    _add(ct_y, live_full, 1.0)
                    _add(ct_y, live_red, 0.5)
                    _add(ct_y, snow, 0.2)
                    ct_y.append((ey, round(sgn_y * omega_y, 4)))
                    if ex:
                        ct_y.append((ex, round(sgn_x * 0.3 * omega_x, 4)))
                    combos[f"TASHDID_EY_{idx}"] = ct_y

                # حالت کشش/بلندشدگی: (0.9 - Ev)D ± E
                if ex:
                    cu_x: List[Tuple[str, float]] = []
                    _add(cu_x, dead, 0.9 - ev)
                    cu_x.append((ex, round(sgn_x * rho_x, 4)))
                    if ey:
                        cu_x.append((ey, round(sgn_y * 0.3 * rho_y, 4)))
                    combos[f"LRFD_UPLIFT_EX_{idx}"] = cu_x
                if ey:
                    cu_y: List[Tuple[str, float]] = []
                    _add(cu_y, dead, 0.9 - ev)
                    cu_y.append((ey, round(sgn_y * rho_y, 4)))
                    if ex:
                        cu_y.append((ex, round(sgn_x * 0.3 * rho_x, 4)))
                    combos[f"LRFD_UPLIFT_EY_{idx}"] = cu_y
                idx += 1

    return combos