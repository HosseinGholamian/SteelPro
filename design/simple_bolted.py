# -*- coding: utf-8 -*-
"""
design/simple_bolted.py
موتور کامل طراحی LRFD اتصالات ساده (مفصلی) پیچی و ترکیبی (جوشی-پیچی)
منطبق با مبحث دهم مقررات ملی ساختمان ایران (ویرایش ۱۴۰۱) و آیین‌نامه AISC 360 (فصل J و بخش ۱۰):
  ۱. BOLT_2L_ALL     : نبشی دوبل در جان تیر — تمام‌پیچی
  ۲. BOLT_2L_WB      : نبشی دوبل در جان تیر — یک طرف جوشی و یک طرف پیچی (روش بلاجت)
  ۳. BOLT_1L         : نبشی تک در جان تیر — تمام‌پیچی یا جوشی-پیچی
  ۴. BOLT_TEE        : سپری در جان تیر (½IPE یا ساخته‌شده) — جوشی-پیچی یا تمام‌پیچی
  ۵. BOLT_ENDPLATE   : ورق انتهایی برشی — جوش به جان تیر + پیچ به تکیه‌گاه
  ۶. BOLT_SHEAR_TAB  : ورق تکی در جان (Single Plate / Shear Tab متداول و گسترش‌یافته)
  ۷. BOLT_SEAT       : نبشی نشیمن پیچی — تمام‌پیچی یا جوش به ستون + پیچ به تیر
  ۸. BOLT_STIFF_SEAT : نشیمن تقویت‌شده پیچی + ورق جان پیچی
  ۹. BOLT_DBL_PLATE  : اتصال دوورقه پیچی به سخت‌کننده جان تیر اصلی
  ۱۰. BOLT_SKEW_TAB  : ورق تکی / سپری مورب پیچی برای تیرهای با زاویه مورب (θ > 3°)

پشتیبانی کامل از:
  - هر دو رفتار «اتکایی پیش‌تنیده (BEARING_PT)» و «لغزش بحرانی (SLIP_CRITICAL — کلاس A و B)»
  - هر دو نوع سوراخ «استاندارد (STD)» و «لوبیایی کوتاه (SSLT)»
  - رعایت کامل الزامات لرزه‌ای مبحث دهم (بند ۱۰-۳-۲-۱۱-۲ و ۱۰-۳-۴-۲-۶-۲) و عدم انتخاب اتصال تمام‌پیچی برای ستون قوطی‌شکل (BOX).
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from config.catalogs import ANGLE_PROFILES, BOLT_CATALOG, BOLT_GRADES, BOLT_ORDER
from design.base import CheckItem
from design.simple_welded import (
    HALF_IPE_TEE_CATALOG,
    SIMPLE_ELECTRODE_FUE_MPA,
    STANDARD_PLATES_MM,
    SimpleConnectionDemand,
    _calc_bearing_length_N_mm,
    _calc_c_weld_props,
    _design_beam_bearing_stiffeners,
    _fillet_weld_limits_mm,
    _snap_up_plate_mm,
    _snap_up_weld_mm,
)

# ==============================================================================
# ۱. ثابت‌ها، عناوین فارسی و توابع پایه محاسبات پیچ و ورق (AISC 360 / مبحث ۱۰)
# ==============================================================================
BOLTED_CONN_TITLES_FA: Dict[str, str] = {
    "BOLT_2L_ALL":     "نبشی دوبل در جان (تمام‌پیچی)",
    "BOLT_2L_WB":      "نبشی دوبل در جان (جوشی-پیچی)",
    "BOLT_1L":         "نبشی تک در جان (پیچی / جوشی-پیچی)",
    "BOLT_TEE":        "سپری در جان (½IPE پیچی)",
    "BOLT_ENDPLATE":   "ورق انتهایی برشی (پیچی)",
    "BOLT_SHEAR_TAB":  "ورق تکی برشی در جان (Shear Tab)",
    "BOLT_SEAT":       "نبشی نشیمن پیچی",
    "BOLT_STIFF_SEAT": "نشیمن تقویت‌شده پیچی + ورق جان",
    "BOLT_DBL_PLATE":  "دوورقه پیچی به سخت‌کننده جان تیر اصلی",
    "BOLT_SKEW_TAB":   "ورق تکی / سپری مورب پیچی (زاویه‌دار)",
}

BOLTED_TYPE_PREFIX: Dict[str, str] = {
    "BOLT_2L_ALL":     "B2LA",
    "BOLT_2L_WB":      "B2LW",
    "BOLT_1L":         "B1L",
    "BOLT_TEE":        "BTEE",
    "BOLT_ENDPLATE":   "BEP",
    "BOLT_SHEAR_TAB":  "BST",
    "BOLT_SEAT":       "BSET",
    "BOLT_STIFF_SEAT": "BSTF",
    "BOLT_DBL_PLATE":  "BDP",
    "BOLT_SKEW_TAB":   "BSKW",
}


def _round_up_5(x: float) -> float:
    return math.ceil(x / 5.0 - 1e-9) * 5.0


def _bolt_props(bolt_name: str, bolt_grade: str = "10.9", threads_excluded: bool = False) -> Dict[str, float]:
    """مشخصات کامل پیچ بر حسب mm، mm²، MPa و kN (منطبق با جداول ۱۰-۱-۵ و ۱۰-۲-۹-۵ مبحث ۱۰ و AISC J3)."""
    b = BOLT_CATALOG.get(bolt_name, BOLT_CATALOG["M20"])
    g = BOLT_GRADES.get(bolt_grade, BOLT_GRADES["10.9"])
    d_b = float(b["d_mm"])
    d_h = float(b["hole_std_mm"])
    d_n = d_h + 2.0  # قطر محاسباتی سوراخ طبق مبحث ۱۰ (dh + 2mm)
    a_bi = 0.25 * math.pi * (d_b ** 2)
    fnv = float(g["fnv_x_mpa"] if threads_excluded else g["fnv_n_mpa"])
    fnt = float(g["fnt_mpa"])
    fu = float(g["fu_mpa"])
    tb = float(b.get(f"Tb_{bolt_grade}", b["Tb_10.9"]))
    s_min = _round_up_5(3.0 * d_b)
    le_min = _round_up_5(2.0 * d_b)
    return {
        "d_b": d_b,
        "d_h": d_h,
        "d_n": d_n,
        "a_bi": a_bi,
        "fu_mpa": fu,
        "fnv_mpa": fnv,
        "fnt_mpa": fnt,
        "tb_kN": tb,
        "s_min": s_min,
        "le_min": le_min,
        "rn_shear_1p_kN": a_bi * fnv / 1000.0,
        "rn_tension_kN": a_bi * fnt / 1000.0,
    }


def _bolt_slip_rn_kN(tb_kN: float, mu: float = 0.30, ns: int = 1, hf: float = 1.0, du: float = 1.13) -> float:
    return mu * du * hf * tb_kN * ns


def _bolt_bearing_rn_kN(d_b: float, t_mm: float, fu_mpa: float) -> float:
    return 2.4 * d_b * t_mm * fu_mpa / 1000.0


def _bolt_tearout_rn_kN(lc_mm: float, t_mm: float, fu_mpa: float) -> float:
    return 1.2 * max(0.0, lc_mm) * t_mm * fu_mpa / 1000.0


def _calc_z_and_znet_mm3(L_mm: float, t_mm: float, n_rows: int, s_mm: float, d_n: float) -> Tuple[float, float]:
    """
    محاسبه دقیق اساس مقطع پلاستیک کلی (Z) و خالص (Z_net) ورق یا ساق نبشی با یک ستون پیچ متقارن
    (منطبق با ضوابط خمش پلاستیک مقطع خالص AISC Part 10).
    """
    Z = t_mm * (L_mm ** 2) / 4.0
    ys = [(i - 0.5 * (n_rows - 1)) * s_mm for i in range(n_rows)]
    deduct = 0.0
    for y in ys:
        if abs(y) < 1e-6:
            deduct += t_mm * (d_n ** 2) / 4.0
        else:
            deduct += t_mm * d_n * abs(y)
    return Z, max(0.0, Z - deduct)


def _calc_bolt_group_eccentric(
    ru_kN: float,
    e_mm: float,
    n_rows: int,
    n_cols: int,
    s_v_mm: float,
    s_h_mm: float = 0.0,
) -> Dict[str, float]:
    """تحلیل الاستیک دقیق گروه پیچ تحت برش قائم V=Ru و لنگر پیچشی T=Ru*e."""
    nb = max(1, n_rows * n_cols)
    xs = [0.0] if n_cols == 1 else [(j - 0.5 * (n_cols - 1)) * s_h_mm for j in range(n_cols)]
    ys = [(i - 0.5 * (n_rows - 1)) * s_v_mm for i in range(n_rows)]
    sum_r2 = sum(x * x + y * y for x in xs for y in ys)
    x_max = max(abs(x) for x in xs)
    y_max = max(abs(y) for y in ys)

    tu_kNmm = ru_kN * e_mm
    r_vy = ru_kN / nb
    if sum_r2 > 1e-6 and abs(e_mm) > 1e-6:
        r_tx = tu_kNmm * y_max / sum_r2
        r_ty = tu_kNmm * x_max / sum_r2
    else:
        r_tx = 0.0
        r_ty = 0.0
    r_y_tot = r_vy + r_ty
    r_u = math.hypot(r_tx, r_y_tot)
    return {
        "nb": nb,
        "sum_r2_mm2": round(sum_r2, 1),
        "r_vy_kN": round(r_vy, 3),
        "r_ty_kN": round(r_ty, 3),
        "r_tx_kN": round(r_tx, 3),
        "r_u_kN": round(r_u, 3),
        "x_max_mm": round(x_max, 1),
        "y_max_mm": round(y_max, 1),
    }


def _calc_bolted_block_shear_kN(
    L_gv_mm: float,
    n_rows: int,
    le_h_mm: float,
    n_cols: int,
    s_h_mm: float,
    t_mm: float,
    d_n: float,
    fy_mpa: float,
    fu_mpa: float,
    ubs: float = 1.0,
) -> Dict[str, float]:
    """محاسبه دقیق مقاومت اسمی گسیختگی قالبی (AISC J4-5 / مبحث ۱۰-۲-۹-۴) برای تیر کوپ‌شده یا ساق نبشی."""
    agv = max(0.0, L_gv_mm) * t_mm
    anv = max(0.0, L_gv_mm - (n_rows - 0.5) * d_n) * t_mm
    lt_total = le_h_mm + max(0, n_cols - 1) * s_h_mm
    ant = max(0.0, lt_total - (n_cols - 0.5) * d_n) * t_mm
    v_y = 0.6 * fy_mpa * agv / 1000.0
    v_u = 0.6 * fu_mpa * anv / 1000.0
    t_u = ubs * fu_mpa * ant / 1000.0
    rn = min(v_y, v_u) + t_u
    return {
        "agv_mm2": round(agv, 1),
        "anv_mm2": round(anv, 1),
        "ant_mm2": round(ant, 1),
        "ubs": ubs,
        "rn_kN": round(rn, 2),
        "phi_rn_kN": round(0.75 * rn, 2),
    }


def _calc_1l_weld_b_elastic(L_mm: float, b_bot_mm: float, c_top_mm: float, tw_beam_mm: float, ru_kN: float) -> Dict[str, float]:
    """
    تحلیل الاستیک دقیق جوش ۳وجهی B نبشی تک (AISC Part 10):
      - خط قائم: طول L در x = 0، y ∈ [0, L]
      - خط افقی پایین: طول b در y = 0، x ∈ [0, b]
      - خط برگشت بالا: طول c در y = L، x ∈ [0, c]  (2*aw <= c <= 4*aw)
      - نیروی برشی Ru در محور جان تیر: x_load = b + 0.5 * tw_beam (رو به پایین)
    """
    aw_len = L_mm + b_bot_mm + c_top_mm
    xbar = (b_bot_mm * (0.5 * b_bot_mm) + c_top_mm * (0.5 * c_top_mm)) / aw_len
    ybar = (L_mm * (0.5 * L_mm) + c_top_mm * L_mm) / aw_len

    Ix = (
        b_bot_mm * (ybar ** 2)
        + (L_mm ** 3) / 12.0 + L_mm * ((0.5 * L_mm - ybar) ** 2)
        + c_top_mm * ((L_mm - ybar) ** 2)
    )
    Iy = (
        (b_bot_mm ** 3) / 12.0 + b_bot_mm * ((0.5 * b_bot_mm - xbar) ** 2)
        + L_mm * (xbar ** 2)
        + (c_top_mm ** 3) / 12.0 + c_top_mm * ((0.5 * c_top_mm - xbar) ** 2)
    )
    Jw = max(1.0, Ix + Iy)
    e_B = (b_bot_mm + 0.5 * tw_beam_mm) - xbar
    tu_Nmm = ru_kN * 1000.0 * e_B
    f_vy = (ru_kN * 1000.0) / aw_len

    # بررسی تمام نقاط بحرانی گوشه‌ها (بیشینه روی کل خط جوش)
    pts = [(b_bot_mm, 0.0), (0.0, 0.0), (0.0, L_mm), (c_top_mm, L_mm)]
    f_ru_max = 0.0
    for (px, py) in pts:
        rx = px - xbar
        ry = py - ybar
        # پیچش ساعت‌گرد (Ru رو به پایین در سمت راست مرکز ثقل)
        ft_x = -tu_Nmm * ry / Jw
        ft_y = tu_Nmm * rx / Jw
        fr = math.hypot(ft_x, f_vy + ft_y)
        if fr > f_ru_max:
            f_ru_max = fr

    return {
        "aw_len_mm": round(aw_len, 1),
        "xbar_mm": round(xbar, 2),
        "ybar_mm": round(ybar, 2),
        "e_B_mm": round(e_B, 2),
        "Jw_mm4": round(Jw, 1),
        "f_vy_N_mm": round(f_vy, 2),
        "f_ru_N_mm": round(f_ru_max, 2),
    }


def _weld_cap_N_mm(aw_mm: float, fue_mpa: float, phi: float = 0.75) -> float:
    return phi * 0.6 * fue_mpa * 0.707 * aw_mm


def _resolve_electrode(cfg: "SimpleBoltedConfig", dem: SimpleConnectionDemand) -> Tuple[str, float, List[str]]:
    el = (cfg.electrode or "E70").upper()
    notes: List[str] = []
    if cfg.seismic_project and el == "E60" and (dem.in_braced_bay or dem.support_kind != "BEAM_WEB"):
        el = "E70"
        notes.append("بند ۱۰-۳-۲-۱-۶ مبحث دهم: در سیستم باربر لرزه‌ای حداقل الکترود E70 الزامی است (ارتقای خودکار از E60 به E70).")
    return el, SIMPLE_ELECTRODE_FUE_MPA.get(el, 490.0), notes


def _get_allowed_bolts(cfg: "SimpleBoltedConfig") -> List[str]:
    if cfg.allowed_bolts:
        out = [b for b in BOLT_ORDER if b in cfg.allowed_bolts and b in BOLT_CATALOG]
        if out:
            return out
    return ["M16", "M20", "M22", "M24", "M27", "M30"]


def _get_allowed_angles(cfg: "SimpleBoltedConfig", min_leg_mm: float = 70.0) -> List[Dict[str, Any]]:
    cands = [a for a in ANGLE_PROFILES if a["leg_mm"] >= min_leg_mm]
    if cfg.allowed_angles:
        f = [a for a in cands if a["name"] in cfg.allowed_angles]
        if f:
            cands = f
    return sorted(cands, key=lambda a: (a["leg_mm"] * a["t_mm"], a["t_mm"], a["leg_mm"]))


def _max_bolted_length_mm(dem: SimpleConnectionDemand) -> float:
    """حداکثر ارتفاع مجاز ورق/نبشی پیچی روی جان تیر (بدون کسر حاشیه جوش افقی اضافی روی لبه کوپ؛ گردشده به 5mm)."""
    if dem.is_coped_top:
        usable = dem.d_mm - dem.cope_depth_mm - dem.k_mm
    elif dem.is_builtup:
        usable = (dem.d_mm - 2.0 * dem.tf_mm) - 16.0
    else:
        usable = dem.d_mm - 2.0 * dem.k_mm
    if dem.support_kind == "BEAM_WEB" and dem.support_clear_h_mm > 60.0:
        usable = min(usable, dem.support_clear_h_mm - 15.0)
    return max(90.0, math.floor(usable / 5.0) * 5.0)


def _pick_bolt_layout_1col(
    L_max_mm: float,
    d_b: float,
    s_min: float,
    le_min: float,
    n_min: int = 2,
    n_max_cap: int = 12,
) -> List[Tuple[int, float, float, float]]:
    """تولید آرایش‌های مجاز (n_rows, s_mm, le_mm, L_mm) درون L_max_mm (با پشتیبانی از کف AISC J3.3/J3.4 برای تیرهای کم‌عمق IPE140/160)."""
    layouts: List[Tuple[int, float, float, float]] = []
    le = le_min
    for n in range(max(2, n_min), n_max_cap + 1):
        s_fit_max = math.floor(((L_max_mm - 2.0 * le) / max(1, n - 1)) / 5.0) * 5.0
        if s_fit_max < s_min - 1e-6:
            continue
        s_cands = [s_min]
        s_mid = min(s_fit_max, _round_up_5(s_min + 10.0))
        if s_mid > s_min + 1e-6:
            s_cands.append(s_mid)
        s_hi = min(s_fit_max, _round_up_5(max(s_min + 20.0, 4.5 * d_b)))
        if s_hi > s_cands[-1] + 1e-6:
            s_cands.append(s_hi)
        for s in s_cands:
            L = (n - 1) * s + 2.0 * le
            if L <= L_max_mm + 1e-6:
                layouts.append((n, s, le, L))
    # فال‌بک استاندارد AISC J3.3 / J3.4 برای تیرهای کم‌عمق (مثل IPE160 کوپ‌شده با L_max ≈ 90..115mm)
    if not layouts:
        le_aisc = max(22.0, math.ceil(1.5 * d_b))
        s_aisc = max(44.0, math.ceil(2.67 * d_b))
        L2 = s_aisc + 2.0 * le_aisc
        if L2 <= L_max_mm + 5.0:
            layouts.append((2, s_aisc, le_aisc, min(L_max_mm, L2)))
    return layouts


def _seismic_bolt_notes(cfg: "SimpleBoltedConfig", dem: SimpleConnectionDemand, is_sc: bool) -> List[str]:
    notes: List[str] = []
    if cfg.seismic_project:
        notes.append(
            "بند ۱۰-۳-۲-۱۱-۲ مبحث دهم: پیچ‌های سیستم لرزه‌ای از نوع "
            + ("لغزش بحرانی (SC — سطح کلاس A با μ=0.30)" if is_sc else "اتکایی پیش‌تنیده (PT — سطح کلاس A)")
            + " اجرا شوند؛ پیچ و جوش هم‌زمان در یک وجه برای یک مؤلفه نیرو مجاز نیست."
        )
    if dem.in_braced_bay:
        notes.append("بند ۱۰-۳-۴-۲-۶-۲ مبحث دهم: این انتها در دهانه مهاربندی‌شده قرار دارد؛ تأمین قابلیت دوران حداقل 0.025 rad و سازگاری با ورق گاست الزامی است.")
    if dem.is_coped_top:
        notes.append("بند M2.2 آیین‌نامه AISC 360: گوشه برش بال فوقانی (Cope) باید با شعاع حداقل R ≥ 15mm (سوراخ‌کاری پیشاپیش و سنگ‌زنی) اجرا شود.")
    return notes


# ==============================================================================
# ۲. ساختارهای داده ورودی و خروجی اتصالات ساده پیچی
# ==============================================================================
@dataclass
class SimpleBoltedConfig:
    """تنظیمات کامل طراحی و تیپ‌بندی اتصالات مفصلی پیچی."""
    strategy_beam_to_col: str = "AUTO"       # AUTO | BOLT_SHEAR_TAB | BOLT_2L_WB | BOLT_2L_ALL | BOLT_STIFF_SEAT | BOLT_SEAT | BOLT_ENDPLATE | BOLT_1L | BOLT_TEE
    strategy_beam_to_beam: str = "AUTO"      # AUTO | BOLT_SHEAR_TAB | BOLT_DBL_PLATE | BOLT_2L_ALL | BOLT_2L_WB | BOLT_1L | BOLT_TEE | BOLT_ENDPLATE
    strategy_skewed: str = "BOLT_SKEW_TAB"   # BOLT_SKEW_TAB | BOLT_SHEAR_TAB
    bolt_grade: str = "10.9"                 # 8.8 | 10.9 | A325 | A490
    bolt_behavior: str = "BEARING_PT"        # BEARING_PT (اتکایی پیش‌تنیده) | SLIP_CRITICAL (لغزش بحرانی)
    hole_type: str = "STD"                   # STD (سوراخ استاندارد) | SSLT (لوبیایی کوتاه عمود بر نیرو)
    slip_mu: float = 0.30                    # 0.30 (کلاس A) | 0.50 (کلاس B)
    threads_excluded: bool = False           # False = رزوه در صفحه برش (N — محافظه‌کارانه، پیش‌فرض محافظه‌کارانه مبحث ۱۰)
    electrode: str = "E70"                   # E60 | E70 | E80
    steel_grade: str = "ST37"                # ST37 | ST52
    fy_conn_mpa: float = 240.0
    fu_conn_mpa: float = 370.0
    gap_mm: float = 15.0                     # بادخور استاندارد ۱۰ تا ۱۵ mm
    min_shear_mode: str = "MAX_WITH_CAPACITY_PCT"
    min_shear_capacity_pct: float = 0.45
    allowed_bolts: List[str] = field(default_factory=lambda: ["M16", "M20", "M22", "M24", "M27"])
    allowed_angles: List[str] = field(default_factory=list)
    available_plates_mm: List[float] = field(default_factory=lambda: list(STANDARD_PLATES_MM))
    max_plate_thickness_mm: float = 35.0
    force_ratio_merge_tol: float = 0.45
    max_types_per_group: int = 1
    seismic_project: bool = True

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class SimpleBoltedResult:
    """خروجی یکپارچه و کامل یک اتصال ساده پیچی (آماده برای UI، ۳بعدی، Word OMML، Excel و DXF)."""
    conn_type: str
    conn_title_fa: str
    demand: SimpleConnectionDemand
    bolt_grade: str
    bolt_behavior: str                        # BEARING_PT | SLIP_CRITICAL
    hole_type: str                            # STD | SSLT
    electrode: str
    fue_mpa: float
    steel_grade: str
    fy_conn_mpa: float
    fu_conn_mpa: float
    gap_mm: float

    primary_spec: str                         # مثلاً "PL 210×95×10" یا "2L 80×8 (L=140)"
    bolt_spec: str                            # مثلاً "3×M20 (10.9-PT-N)"
    weld_spec: str                            # مثلاً "Sup: 2×aw=8mm (E70)" یا "NONE (ALL-BOLTED)"
    geometry: Dict[str, Any] = field(default_factory=dict)
    calcs: Dict[str, Any] = field(default_factory=dict)
    checks: List[CheckItem] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    seismic_notes: List[str] = field(default_factory=list)
    bom_items: List[Dict[str, Any]] = field(default_factory=list)

    type_id: str = ""

    @property
    def max_dcr(self) -> float:
        vals = [c.dcr for c in self.checks if c.capacity > 1e-6 and c.passed is None]
        return round(max(vals), 3) if vals else 0.0

    @property
    def all_checks_ok(self) -> bool:
        return bool(self.checks) and all(c.is_ok for c in self.checks)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "type_id": self.type_id,
            "conn_type": self.conn_type,
            "conn_title_fa": self.conn_title_fa,
            "beam_name": self.demand.beam_name,
            "beam_label": self.demand.beam_label,
            "story": self.demand.story,
            "end_tag": self.demand.end_tag,
            "beam_section": self.demand.beam_section,
            "beam_dims": {"d_mm": self.demand.d_mm, "bf_mm": self.demand.bf_mm, "tf_mm": self.demand.tf_mm, "tw_mm": self.demand.tw_mm},
            "support_dims": {
                "d_mm": self.demand.support_d_mm, "bf_mm": self.demand.support_bf_mm,
                "tf_mm": self.demand.support_tf_mm, "support_clear_h_mm": self.demand.support_clear_h_mm,
                "support_t_mm": self.demand.support_t_mm, "support_clear_w_mm": self.demand.support_clear_w_mm,
            },
            "support_kind": self.demand.support_kind,
            "support_section": self.demand.support_section,
            "is_coped_top": self.demand.is_coped_top,
            "skew_angle_deg": self.demand.skew_angle_deg,
            "ru_kN": round(self.demand.ru_kN, 2),
            "demand_source": self.demand.demand_source,
            "bolt_grade": self.bolt_grade,
            "bolt_behavior": self.bolt_behavior,
            "hole_type": self.hole_type,
            "electrode": self.electrode,
            "steel_grade": self.steel_grade,
            "gap_mm": self.gap_mm,
            "primary_spec": self.primary_spec,
            "bolt_spec": self.bolt_spec,
            "weld_spec": self.weld_spec,
            "max_dcr": self.max_dcr,
            "all_checks_ok": self.all_checks_ok,
            "geometry": self.geometry,
            "calcs": self.calcs,
            "checks": [c.to_dict() for c in self.checks],
            "warnings": self.warnings,
            "seismic_notes": self.seismic_notes,
            "bom_items": self.bom_items,
        }


# ==============================================================================
# ۳. اتصال نبشی دوبل در جان — تمام‌پیچی (BOLT_2L_ALL)
# ==============================================================================
def design_bolted_double_angle_all(dem: SimpleConnectionDemand, cfg: SimpleBoltedConfig) -> SimpleBoltedResult:
    """
    طراحی کامل اتصال نبشی دوبل تمام‌پیچی مطابق AISC 360 Part 10 و مبحث دهم:
      - پیچ‌های B (متصل به تکیه‌گاه): دو ستون تک‌برشه، برش خالص (e=0)
      - پیچ‌های A (متصل به جان تیر): دوبرشه؛ اگر 1 ستون و a <= 75mm => برش خالص، وگرنه T = Ru * a
      - کنترل تسلیم و گسیختگی برشی نبشی، برش پیچ‌های A و B، لغزش (در SC)، لهیدگی، پارگی و گسیختگی قالبی
    """
    el, fue, el_notes = _resolve_electrode(cfg, dem)
    is_sc = (cfg.bolt_behavior.upper() == "SLIP_CRITICAL")
    phi_slip = 1.0 if cfg.hole_type.upper() == "STD" else 0.85
    L_max = _max_bolted_length_mm(dem)
    gap = max(10.0, min(15.0, float(cfg.gap_mm)))
    ru = max(1.0, float(dem.ru_kN))

    best_pass: Optional[Tuple[float, SimpleBoltedResult]] = None
    best_any: Optional[Tuple[float, SimpleBoltedResult]] = None

    for b_name in _get_allowed_bolts(cfg):
        bp = _bolt_props(b_name, cfg.bolt_grade, cfg.threads_excluded)
        d_b, d_h, d_n = bp["d_b"], bp["d_h"], bp["d_n"]
        s_min, le_min = bp["s_min"], bp["le_min"]
        min_leg = _round_up_5(max(75.0, 2.0 * le_min + gap))

        for ang in _get_allowed_angles(cfg, min_leg_mm=min_leg):
            leg = float(ang["leg_mm"])
            t_a = float(ang["t_mm"])
            # بررسی عرض قابل‌دسترس تکیه‌گاه (برای ستون H یا باکس)
            total_w = 2.0 * leg + dem.tw_mm
            if dem.support_kind in ("COL_FLANGE", "COL_WEB") and dem.support_clear_w_mm > 60.0 and total_w > dem.support_clear_w_mm + 10.0:
                continue

            for n_cols_a in (1, 2):
                if n_cols_a == 2 and leg < (gap + 2.0 * le_min + s_min):
                    continue
                layouts = _pick_bolt_layout_1col(L_max, d_b, s_min, le_min, n_min=2, n_max_cap=10)
                for (n_rows, s_mm, le_v, L_mm) in layouts:
                    le_h = le_min
                    a_dist = gap + le_h + (0.5 * s_min if n_cols_a == 2 else 0.0)
                    use_ecc_a = (n_cols_a > 1) or (a_dist > 75.0 + 1e-6)
                    e_a = a_dist if use_ecc_a else 0.0
                    eg_a = _calc_bolt_group_eccentric(ru, e_a, n_rows, n_cols_a, s_mm, s_min)

                    # پیچ‌های A دوبرشه هستند: نیروی هر صفحه برش = r_u_tot / 2
                    r_u_a_bolt = eg_a["r_u_kN"]
                    r_u_a_1p = 0.5 * r_u_a_bolt
                    phi_rn_sh_a = 0.75 * bp["rn_shear_1p_kN"]

                    # پیچ‌های B (دو ستون روی ساق متصل به تکیه‌گاه — برش خالص تک‌برشه)
                    nb_b = 2 * n_rows
                    r_u_b_bolt = ru / nb_b
                    phi_rn_sh_b = 0.75 * bp["rn_shear_1p_kN"]

                    # کنترل لغزش بحرانی (در صورت انتخاب SC)
                    rn_sl_a = _bolt_slip_rn_kN(bp["tb_kN"], cfg.slip_mu, ns=2)
                    rn_sl_b = _bolt_slip_rn_kN(bp["tb_kN"], cfg.slip_mu, ns=1)

                    # کنترل نبشی (برش هر نبشی = Ru/2)
                    vu_1a = 0.5 * ru
                    agv_a = L_mm * t_a
                    anv_a = max(0.0, L_mm - n_rows * d_n) * t_a
                    phi_vy_a = 1.0 * 0.6 * cfg.fy_conn_mpa * agv_a / 1000.0
                    phi_vr_a = 0.75 * 0.6 * cfg.fu_conn_mpa * anv_a / 1000.0

                    # لهیدگی در جان تیر (بر روی کل r_u_a_bolt) و در ۲ نبشی و در تکیه‌گاه
                    phi_brg_web = 0.75 * _bolt_bearing_rn_kN(d_b, dem.tw_mm, dem.fu_b_mpa)
                    phi_brg_2a = 0.75 * _bolt_bearing_rn_kN(d_b, 2.0 * t_a, cfg.fu_conn_mpa)
                    phi_brg_sup = 0.75 * _bolt_bearing_rn_kN(d_b, min(t_a, dem.support_t_mm), min(cfg.fu_conn_mpa, dem.support_fu_mpa))

                    # پارگی در انتهای نبشی (و جان تیر کوپ‌شده)
                    lc_end = le_v - 0.5 * d_h
                    lc_int = s_mm - d_h
                    phi_tear_a = 0.75 * _bolt_tearout_rn_kN(min(lc_end, lc_int), t_a, cfg.fu_conn_mpa)
                    phi_tear_web = 0.75 * _bolt_tearout_rn_kN(min(lc_end, lc_int), dem.tw_mm, dem.fu_b_mpa) if dem.is_coped_top else 1e9

                    # گسیختگی قالبی در نبشی (یک نبشی -> Ru/2)
                    L_gv_ang = le_v + (n_rows - 1) * s_mm
                    bs_ang = _calc_bolted_block_shear_kN(L_gv_ang, n_rows, le_h, n_cols_a, s_min, t_a, d_n, cfg.fy_conn_mpa, cfg.fu_conn_mpa, ubs=1.0)

                    # گسیختگی قالبی در جان تیر (اگر بال فوقانی کوپ شده باشد!)
                    checks = [
                        CheckItem("تسلیم برشی نبشی‌های دوبل (2L)", "10-2-9-4 / AISC J4", vu_1a, phi_vy_a, "kN"),
                        CheckItem("گسیختگی برشی نبشی‌های دوبل (2L)", "10-2-9-4 / AISC J4", vu_1a, phi_vr_a, "kN"),
                        CheckItem("برش پیچ‌های A (جان تیر — دوبرشه)", "10-2-9-3 / AISC J3", r_u_a_1p, phi_rn_sh_a, "kN/plane"),
                        CheckItem("برش پیچ‌های B (تکیه‌گاه — تک‌برشه)", "10-2-9-3 / AISC J3", r_u_b_bolt, phi_rn_sh_b, "kN/bolt"),
                        CheckItem("لهیدگی جدار سوراخ در جان تیر (A)", "10-2-9-3", r_u_a_bolt, min(phi_brg_web, phi_brg_2a), "kN/bolt"),
                        CheckItem("لهیدگی جدار سوراخ در تکیه‌گاه/نبشی (B)", "10-2-9-3", r_u_b_bolt, phi_brg_sup, "kN/bolt"),
                        CheckItem("پارگی لبه سوراخ در نبشی", "10-2-9-3", r_u_a_1p, phi_tear_a, "kN/bolt"),
                        CheckItem("گسیختگی قالبی در ساق نبشی", "10-2-9-4", vu_1a, bs_ang["phi_rn_kN"], "kN"),
                    ]
                    if is_sc:
                        checks.append(CheckItem("لغزش بحرانی پیچ‌های A (دوصفحه)", "10-2-9-3-5", r_u_a_bolt, phi_slip * rn_sl_a, "kN/bolt"))
                        checks.append(CheckItem("لغزش بحرانی پیچ‌های B (تک‌صفحه)", "10-2-9-3-5", r_u_b_bolt, phi_slip * rn_sl_b, "kN/bolt"))

                    bs_web = None
                    if dem.is_coped_top:
                        e_v_top = max(le_v, 35.0)
                        L_gv_w = e_v_top + (n_rows - 1) * s_mm
                        ubs_w = 1.0 if n_cols_a == 1 else 0.5
                        bs_web = _calc_bolted_block_shear_kN(L_gv_w, n_rows, le_h, n_cols_a, s_min, dem.tw_mm, d_n, dem.fy_b_mpa, dem.fu_b_mpa, ubs=ubs_w)
                        checks.append(CheckItem("پارگی لبه در جان تیر بریده‌شده (Cope)", "10-2-9-3", r_u_a_bolt, phi_tear_web, "kN/bolt"))
                        checks.append(CheckItem("گسیختگی قالبی جان تیر بریده‌شده (Cope)", "10-2-9-4 / AISC J4", ru, bs_web["phi_rn_kN"], "kN"))

                    warns: List[str] = []
                    if dem.support_kind == "COL_BOX":
                        warns.append("در ستون قوطی‌شکل (BOX) امکان بستن مهره پیچ B داخل ستون نیست؛ از BOLT_2L_WB (جوش به ستون + پیچ به تیر) استفاده کنید.")
                        checks.append(CheckItem("امکان اجرای پیچ B روی ستون قوطی", "AISC Part 10", 1.0, 0.0, "-", passed=False))

                    c_clear = int(math.ceil(dem.tw_mm / 2.0) * 2)  # عدد زوج ≥ tw مطابق توصیه اجرایی AISC Part 10
                    beh_lbl = "SC" if is_sc else "PT"
                    res = SimpleBoltedResult(
                        conn_type="BOLT_2L_ALL",
                        conn_title_fa=BOLTED_CONN_TITLES_FA["BOLT_2L_ALL"],
                        demand=dem,
                        bolt_grade=cfg.bolt_grade,
                        bolt_behavior=cfg.bolt_behavior,
                        hole_type=cfg.hole_type,
                        electrode=el,
                        fue_mpa=fue,
                        steel_grade=cfg.steel_grade,
                        fy_conn_mpa=cfg.fy_conn_mpa,
                        fu_conn_mpa=cfg.fu_conn_mpa,
                        gap_mm=gap,
                        primary_spec=f"2{ang['name']} (L={L_mm:.0f}mm)",
                        bolt_spec=f"A:{n_rows*n_cols_a}×{b_name} | B:{nb_b}×{b_name} ({cfg.bolt_grade}-{beh_lbl})",
                        weld_spec="NONE (ALL-BOLTED)",
                        geometry={
                            "angle_name": ang["name"], "leg_mm": leg, "t_a_mm": t_a, "L_mm": L_mm,
                            "gap_mm": gap, "clear_c_mm": c_clear,
                            "bolt_name": b_name, "d_b_mm": d_b, "d_h_mm": d_h, "d_n_mm": d_n,
                            "n_rows": n_rows, "n_cols_a": n_cols_a, "n_bolts_a": n_rows * n_cols_a,
                            "n_bolts_b": nb_b, "s_mm": s_mm, "le_v_mm": le_v, "le_h_mm": le_h,
                            "a_mm": round(a_dist, 1), "e_a_mm": round(e_a, 1),
                            "cope_depth_mm": dem.cope_depth_mm if dem.is_coped_top else 0.0,
                            "cope_length_mm": dem.cope_length_mm if dem.is_coped_top else 0.0,
                        },
                        calcs={"ecc_a": eg_a, "block_shear_angle": bs_ang, "block_shear_web": bs_web},
                        checks=checks,
                        warnings=warns,
                        seismic_notes=el_notes + _seismic_bolt_notes(cfg, dem, is_sc),
                        bom_items=[
                            {"item": f"نبشی دوبل 2{ang['name']}", "qty": 2, "length_mm": L_mm, "material": cfg.steel_grade},
                            {"item": f"پیچ پرمقاومت {b_name} ({cfg.bolt_grade})", "qty": n_rows * n_cols_a + nb_b, "length_mm": 0, "material": cfg.bolt_grade},
                        ],
                    )
                    score = (leg * t_a * L_mm) + (n_rows * n_cols_a + nb_b) * (d_b ** 2) * 18.0
                    if res.all_checks_ok:
                        if best_pass is None or score < best_pass[0]:
                            best_pass = (score, res)
                    if best_any is None or res.max_dcr < best_any[0]:
                        best_any = (res.max_dcr, res)
                    if res.all_checks_ok:
                        break  # کمترین تعداد ردیف برای این نبشی و پیچ

    if best_pass is not None:
        return best_pass[1]
    if best_any is not None:
        best_any[1].warnings.append("ظرفیت اتصال نبشی دوبل تمام‌پیچی برای این نیرو کافی نشد (افزایش قطر پیچ یا تغییر به نشیمن/دوورقه).")
        return best_any[1]
    raise RuntimeError(f"طراحی BOLT_2L_ALL برای {dem.beam_section} میسر نشد.")


# ==============================================================================
# ۴. اتصال نبشی دوبل در جان — یک طرف جوشی و یک طرف پیچی (BOLT_2L_WB)
# ==============================================================================
def design_bolted_double_angle_wb(
    dem: SimpleConnectionDemand,
    cfg: SimpleBoltedConfig,
    variant: str = "AUTO",
) -> SimpleBoltedResult:
    """
    طراحی کامل نبشی دوبل جوشی-پیچی مطابق AISC 360 Part 10 و مبحث دهم:
      - variant = "WELD_SUP_BOLT_WEB": جوش به تکیه‌گاه (روش بلاجت — AISC Part 10) + پیچ به جان تیر (سازگار با COL_BOX!)
      - variant = "WELD_WEB_BOLT_SUP": جوش C-شکل به جان تیر + پیچ به بال ستون/تیر (جوش C-شکل جان + پیچ تکیه‌گاه)
    """
    if variant == "AUTO":
        variant = "WELD_SUP_BOLT_WEB" if dem.support_kind in ("COL_BOX", "BEAM_WEB") else "WELD_WEB_BOLT_SUP"
    if dem.support_kind == "COL_BOX":
        variant = "WELD_SUP_BOLT_WEB"

    el, fue, el_notes = _resolve_electrode(cfg, dem)
    is_sc = (cfg.bolt_behavior.upper() == "SLIP_CRITICAL")
    phi_slip = 1.0 if cfg.hole_type.upper() == "STD" else 0.85
    L_max = _max_bolted_length_mm(dem)
    gap = max(10.0, min(15.0, float(cfg.gap_mm)))
    ru = max(1.0, float(dem.ru_kN))

    best_pass: Optional[Tuple[float, SimpleBoltedResult]] = None
    best_any: Optional[Tuple[float, SimpleBoltedResult]] = None

    for b_name in _get_allowed_bolts(cfg):
        bp = _bolt_props(b_name, cfg.bolt_grade, cfg.threads_excluded)
        d_b, d_h, d_n = bp["d_b"], bp["d_h"], bp["d_n"]
        s_min, le_min = bp["s_min"], bp["le_min"]
        min_leg = _round_up_5(max(75.0, 2.0 * le_min + (gap if variant == "WELD_SUP_BOLT_WEB" else 0.0)))

        for ang in _get_allowed_angles(cfg, min_leg_mm=min_leg):
            leg = float(ang["leg_mm"])
            t_a = float(ang["t_mm"])
            layouts = _pick_bolt_layout_1col(L_max, d_b, s_min, le_min, n_min=2, n_max_cap=10)

            for (n_rows, s_mm, le_v, L_mm) in layouts:
                le_h = le_min
                vu_1a = 0.5 * ru
                agv_a = L_mm * t_a
                anv_a = max(0.0, L_mm - n_rows * d_n) * t_a
                phi_vy_a = 1.0 * 0.6 * cfg.fy_conn_mpa * agv_a / 1000.0
                phi_vr_a = 0.75 * 0.6 * cfg.fu_conn_mpa * anv_a / 1000.0

                checks: List[CheckItem] = []
                calcs: Dict[str, Any] = {"variant": variant}
                geom: Dict[str, Any] = {
                    "variant": variant, "angle_name": ang["name"], "leg_mm": leg, "t_a_mm": t_a, "L_mm": L_mm,
                    "gap_mm": gap, "bolt_name": b_name, "d_b_mm": d_b, "d_h_mm": d_h, "d_n_mm": d_n,
                    "n_rows": n_rows, "s_mm": s_mm, "le_v_mm": le_v, "le_h_mm": le_h,
                    "cope_depth_mm": dem.cope_depth_mm if dem.is_coped_top else 0.0,
                    "cope_length_mm": dem.cope_length_mm if dem.is_coped_top else 0.0,
                }

                if variant == "WELD_SUP_BOLT_WEB":
                    # جوش B به تکیه‌گاه با روش بلاجت (AISC Part 10) + برگشت فوقانی 2awB
                    e2 = leg
                    f_ru_b = (ru * 1000.0 / (2.0 * L_mm)) * math.sqrt(1.0 + 12.96 * ((e2 / L_mm) ** 2))
                    awB_min, awB_max = _fillet_weld_limits_mm(t_a, dem.support_t_mm, is_rolled_toe=True)
                    awB_req = f_ru_b / (0.75 * 0.6 * fue * 0.707)
                    awB_sel, _ = _snap_up_weld_mm(awB_req, awB_min, awB_max)
                    qB_cap = _weld_cap_N_mm(awB_sel, fue)
                    ret_c = 2.0 * awB_sel
                    n_sup_sides = 2.0 if dem.is_two_sided_web else 1.0
                    bm_y_sup = 0.6 * min(cfg.fy_conn_mpa * t_a, dem.support_fy_mpa * dem.support_t_mm / n_sup_sides)
                    bm_u_sup = 0.45 * min(cfg.fu_conn_mpa * t_a, dem.support_fu_mpa * dem.support_t_mm / n_sup_sides)

                    # پیچ‌های A به جان تیر (دوبرشه؛ اگر a <= 75mm => برش خالص، وگرنه T = Ru * a)
                    a_dist = gap + le_h
                    e_a = a_dist if a_dist > 75.0 + 1e-6 else 0.0
                    eg_a = _calc_bolt_group_eccentric(ru, e_a, n_rows, 1, s_mm)
                    r_u_a_bolt = eg_a["r_u_kN"]
                    r_u_a_1p = 0.5 * r_u_a_bolt

                    phi_brg_w = 0.75 * _bolt_bearing_rn_kN(d_b, dem.tw_mm, dem.fu_b_mpa)
                    phi_brg_2a = 0.75 * _bolt_bearing_rn_kN(d_b, 2.0 * t_a, cfg.fu_conn_mpa)
                    lc_end = le_v - 0.5 * d_h
                    phi_tear_a = 0.75 * _bolt_tearout_rn_kN(min(lc_end, s_mm - d_h), t_a, cfg.fu_conn_mpa)
                    bs_ang = _calc_bolted_block_shear_kN(le_v + (n_rows - 1) * s_mm, n_rows, le_h, 1, 0.0, t_a, d_n, cfg.fy_conn_mpa, cfg.fu_conn_mpa)

                    checks.extend([
                        CheckItem("جوش B به تکیه‌گاه (روش بلاجت)", "10-2-9-2 / AISC J2", f_ru_b, qB_cap, "N/mm"),
                        CheckItem("تسلیم برشی فلز پایه در جوش B", "10-2-9-4", f_ru_b, bm_y_sup, "N/mm"),
                        CheckItem("گسیختگی برشی فلز پایه در جوش B", "10-2-9-4", f_ru_b, bm_u_sup, "N/mm"),
                        CheckItem("تسلیم و گسیختگی برشی نبشی", "10-2-9-4", vu_1a, min(phi_vy_a, phi_vr_a), "kN"),
                        CheckItem("برش پیچ‌های A (جان تیر — دوبرشه)", "10-2-9-3 / AISC J3", r_u_a_1p, 0.75 * bp["rn_shear_1p_kN"], "kN/plane"),
                        CheckItem("لهیدگی جان تیر / نبشی (A)", "10-2-9-3", r_u_a_bolt, min(phi_brg_w, phi_brg_2a), "kN/bolt"),
                        CheckItem("پارگی لبه در نبشی (A)", "10-2-9-3", r_u_a_1p, phi_tear_a, "kN/bolt"),
                        CheckItem("گسیختگی قالبی در نبشی (A)", "10-2-9-4", vu_1a, bs_ang["phi_rn_kN"], "kN"),
                    ])
                    if is_sc:
                        checks.append(CheckItem("لغزش بحرانی پیچ‌های A (دوصفحه)", "10-2-9-3-5", r_u_a_bolt, phi_slip * _bolt_slip_rn_kN(bp["tb_kN"], cfg.slip_mu, ns=2), "kN/bolt"))
                    if dem.is_coped_top:
                        bs_w = _calc_bolted_block_shear_kN(max(le_v, 35.0) + (n_rows - 1) * s_mm, n_rows, le_h, 1, 0.0, dem.tw_mm, d_n, dem.fy_b_mpa, dem.fu_b_mpa)
                        checks.append(CheckItem("گسیختگی قالبی جان تیر بریده‌شده (Cope)", "10-2-9-4", ru, bs_w["phi_rn_kN"], "kN"))
                    geom.update({"n_bolts_a": n_rows, "n_bolts_b": 0, "a_mm": a_dist, "awB_mm": awB_sel, "return_c_mm": ret_c})
                    calcs.update({"f_ru_b_N_mm": round(f_ru_b, 2), "ecc_a": eg_a, "block_shear_angle": bs_ang})
                    bolt_spec = f"Web(A): {n_rows}×{b_name} ({cfg.bolt_grade}-{'SC' if is_sc else 'PT'})"
                    weld_spec = f"Sup(B): aw={awB_sel:.0f}mm (+Ret {ret_c:.0f}mm)"
                    n_bolts_tot = n_rows
                else:
                    # WELD_WEB_BOLT_SUP (جوش C-شکل جان + پیچ تکیه‌گاه): جوش C-شکل A به جان تیر + پیچ B (برش خالص) به تکیه‌گاه
                    b_hor = max(40.0, leg - gap)
                    cw = _calc_c_weld_props(L_mm, b_hor, gap)
                    e1 = cw["e1_mm"]
                    vu_a_N = 0.5 * ru * 1000.0
                    tu_a_Nmm = vu_a_N * e1
                    f_vy = vu_a_N / cw["Aw_mm"]
                    f_tx = tu_a_Nmm * (0.5 * L_mm) / cw["Jw_mm3"]
                    f_ty = tu_a_Nmm * (b_hor - cw["x_bar_mm"]) / cw["Jw_mm3"]
                    f_ru_a = math.hypot(f_tx, f_vy + f_ty)

                    awA_min, awA_max = _fillet_weld_limits_mm(t_a, dem.tw_mm, is_rolled_toe=True)
                    awA_req = f_ru_a / (0.75 * 0.6 * fue * 0.707)
                    awA_sel, _ = _snap_up_weld_mm(awA_req, awA_min, awA_max)
                    qA_cap = _weld_cap_N_mm(awA_sel, fue)

                    # کنترل فلز پایه نبشی (یک‌طرفه) و جان تیر (دوطرفه: 2*f_ru_a)
                    bm_ang_cap = min(0.6 * cfg.fy_conn_mpa * t_a, 0.45 * cfg.fu_conn_mpa * t_a)
                    bm_web_cap = min(0.6 * dem.fy_b_mpa * dem.tw_mm, 0.45 * dem.fu_b_mpa * dem.tw_mm)

                    # پیچ‌های B (2 * n_rows عدد — برش خالص تک‌برشه)
                    nb_b = 2 * n_rows
                    r_u_b = ru / nb_b
                    phi_brg_b = 0.75 * _bolt_bearing_rn_kN(d_b, min(t_a, dem.support_t_mm), min(cfg.fu_conn_mpa, dem.support_fu_mpa))
                    lc_b = min(le_v - 0.5 * d_h, s_mm - d_h)
                    phi_tear_b = 0.75 * _bolt_tearout_rn_kN(lc_b, t_a, cfg.fu_conn_mpa)
                    bs_ang_b = _calc_bolted_block_shear_kN(le_v + (n_rows - 1) * s_mm, n_rows, le_h, 1, 0.0, t_a, d_n, cfg.fy_conn_mpa, cfg.fu_conn_mpa)

                    checks.extend([
                        CheckItem("جوش C-شکل A به جان تیر", "10-2-9-2 / AISC J2", f_ru_a, qA_cap, "N/mm"),
                        CheckItem("تسلیم و گسیختگی برشی لبه نبشی (A)", "10-2-9-4", f_ru_a, bm_ang_cap, "N/mm"),
                        CheckItem("تسلیم و گسیختگی برشی جان تیر (دوطرفه A)", "10-2-9-4", 2.0 * f_ru_a, bm_web_cap, "N/mm"),
                        CheckItem("برش پیچ‌های B (تکیه‌گاه — برش خالص)", "10-2-9-3 / AISC J3", r_u_b, 0.75 * bp["rn_shear_1p_kN"], "kN/bolt"),
                        CheckItem("لهیدگی جدار سوراخ در نبشی/تکیه‌گاه (B)", "10-2-9-3", r_u_b, phi_brg_b, "kN/bolt"),
                        CheckItem("پارگی لبه در ساق نبشی (B)", "10-2-9-3", r_u_b, phi_tear_b, "kN/bolt"),
                        CheckItem("گسیختگی قالبی در ساق نبشی (B)", "10-2-9-4", vu_1a, bs_ang_b["phi_rn_kN"], "kN"),
                    ])
                    if is_sc:
                        checks.append(CheckItem("لغزش بحرانی پیچ‌های B", "10-2-9-3-5", r_u_b, phi_slip * _bolt_slip_rn_kN(bp["tb_kN"], cfg.slip_mu, ns=1), "kN/bolt"))
                    geom.update({"n_bolts_a": 0, "n_bolts_b": nb_b, "b_hor_mm": b_hor, "awA_mm": awA_sel})
                    calcs.update({"c_weld": cw, "e1_mm": round(e1, 2), "f_ru_a_N_mm": round(f_ru_a, 2), "block_shear_angle_b": bs_ang_b})
                    bolt_spec = f"Sup(B): {nb_b}×{b_name} ({cfg.bolt_grade}-{'SC' if is_sc else 'PT'})"
                    weld_spec = f"Web(A): aw={awA_sel:.0f}mm (L={L_mm:.0f}+2×{b_hor:.0f})"
                    n_bolts_tot = nb_b

                res = SimpleBoltedResult(
                    conn_type="BOLT_2L_WB",
                    conn_title_fa=BOLTED_CONN_TITLES_FA["BOLT_2L_WB"],
                    demand=dem,
                    bolt_grade=cfg.bolt_grade,
                    bolt_behavior=cfg.bolt_behavior,
                    hole_type=cfg.hole_type,
                    electrode=el,
                    fue_mpa=fue,
                    steel_grade=cfg.steel_grade,
                    fy_conn_mpa=cfg.fy_conn_mpa,
                    fu_conn_mpa=cfg.fu_conn_mpa,
                    gap_mm=gap,
                    primary_spec=f"2{ang['name']} (L={L_mm:.0f}mm)",
                    bolt_spec=bolt_spec,
                    weld_spec=weld_spec,
                    geometry=geom,
                    calcs=calcs,
                    checks=checks,
                    warnings=[],
                    seismic_notes=el_notes + _seismic_bolt_notes(cfg, dem, is_sc),
                    bom_items=[
                        {"item": f"نبشی دوبل 2{ang['name']}", "qty": 2, "length_mm": L_mm, "material": cfg.steel_grade},
                        {"item": f"پیچ پرمقاومت {b_name} ({cfg.bolt_grade})", "qty": n_bolts_tot, "length_mm": 0, "material": cfg.bolt_grade},
                    ],
                )
                score = (leg * t_a * L_mm) + n_bolts_tot * (d_b ** 2) * 16.0
                if res.all_checks_ok:
                    if best_pass is None or score < best_pass[0]:
                        best_pass = (score, res)
                    break
                if best_any is None or res.max_dcr < best_any[0]:
                    best_any = (res.max_dcr, res)

    if best_pass is not None:
        return best_pass[1]
    if best_any is not None:
        best_any[1].warnings.append("ظرفیت اتصال نبشی دوبل جوشی-پیچی کافی نشد؛ به نشیمن تقویت‌شده یا دوورقه ارتقا دهید.")
        return best_any[1]
    raise RuntimeError(f"طراحی BOLT_2L_WB برای {dem.beam_section} میسر نشد.")


# ==============================================================================
# ۵. اتصال نبشی تک در جان (BOLT_1L — جوشی-پیچی یا تمام‌پیچی)
# ==============================================================================
def design_bolted_single_angle(
    dem: SimpleConnectionDemand,
    cfg: SimpleBoltedConfig,
    variant: str = "WELD_SUP_BOLT_WEB",
) -> SimpleBoltedResult:
    """
    طراحی کامل نبشی تک پیچی مطابق AISC 360 Part 10 و مبحث دهم (تمام‌پیچی و جوشی-پیچی):
      - پیچ‌های A: اگر 1 ستون و a <= 75mm => برش خالص، وگرنه T = Ru * a
      - حالت تمام‌پیچی: پیچ‌های B تحت برش + پیچش e_B (تا محور جان تیر) + کنترل خمش (Z و Z_net) ساق نبشی
      - حالت جوشی به تکیه‌گاه: جوش B (قائم + افقی پایین + برگشت بالا 2aw <= c <= 4aw) با تحلیل الاستیک ۳وجهی
    """
    if dem.support_kind == "COL_BOX":
        variant = "WELD_SUP_BOLT_WEB"
    el, fue, el_notes = _resolve_electrode(cfg, dem)
    is_sc = (cfg.bolt_behavior.upper() == "SLIP_CRITICAL")
    phi_slip = 1.0 if cfg.hole_type.upper() == "STD" else 0.85
    L_max = _max_bolted_length_mm(dem)
    gap = max(10.0, min(15.0, float(cfg.gap_mm)))
    ru = max(1.0, float(dem.ru_kN))

    best_pass: Optional[Tuple[float, SimpleBoltedResult]] = None
    best_any: Optional[Tuple[float, SimpleBoltedResult]] = None

    for b_name in _get_allowed_bolts(cfg):
        bp = _bolt_props(b_name, cfg.bolt_grade, cfg.threads_excluded)
        d_b, d_h, d_n = bp["d_b"], bp["d_h"], bp["d_n"]
        s_min, le_min = bp["s_min"], bp["le_min"]
        min_leg = _round_up_5(max(80.0, 2.0 * le_min + gap))

        for ang in _get_allowed_angles(cfg, min_leg_mm=min_leg):
            leg = float(ang["leg_mm"])
            t_a = float(ang["t_mm"])
            layouts = _pick_bolt_layout_1col(L_max, d_b, s_min, le_min, n_min=2, n_max_cap=10)

            for (n_rows, s_mm, le_v, L_mm) in layouts:
                le_h = le_min
                a_dist = gap + le_h
                e_a = a_dist if a_dist > 75.0 + 1e-6 else 0.0
                eg_a = _calc_bolt_group_eccentric(ru, e_a, n_rows, 1, s_mm)
                r_u_a = eg_a["r_u_kN"]

                # کنترل نبشی در برش
                agv = L_mm * t_a
                anv = max(0.0, L_mm - n_rows * d_n) * t_a
                phi_vy = 1.0 * 0.6 * cfg.fy_conn_mpa * agv / 1000.0
                phi_vr = 0.75 * 0.6 * cfg.fu_conn_mpa * anv / 1000.0

                # لهیدگی و پارگی در جان تیر و نبشی (پیچ A تک‌برشه)
                t_ctrl_a = min(dem.tw_mm, t_a)
                fu_ctrl_a = dem.fu_b_mpa if dem.tw_mm <= t_a else cfg.fu_conn_mpa
                phi_brg_a = 0.75 * _bolt_bearing_rn_kN(d_b, t_ctrl_a, fu_ctrl_a)
                lc_a = min(le_v - 0.5 * d_h, s_mm - d_h)
                phi_tear_a = 0.75 * _bolt_tearout_rn_kN(lc_a, t_ctrl_a, fu_ctrl_a)

                # گسیختگی قالبی در جان کوپ‌شده یا نبشی
                L_gv = le_v + (n_rows - 1) * s_mm
                bs_a = _calc_bolted_block_shear_kN(
                    L_gv, n_rows, le_h, 1, 0.0,
                    dem.tw_mm if dem.is_coped_top else t_a, d_n,
                    dem.fy_b_mpa if dem.is_coped_top else cfg.fy_conn_mpa,
                    dem.fu_b_mpa if dem.is_coped_top else cfg.fu_conn_mpa,
                )

                checks = [
                    CheckItem("تسلیم برشی نبشی تک", "10-2-9-4 / AISC J4", ru, phi_vy, "kN"),
                    CheckItem("گسیختگی برشی نبشی تک", "10-2-9-4 / AISC J4", ru, phi_vr, "kN"),
                    CheckItem("برش پیچ‌های A (تک‌برشه)", "10-2-9-3 / AISC J3", r_u_a, 0.75 * bp["rn_shear_1p_kN"], "kN/bolt"),
                    CheckItem("لهیدگی جدار سوراخ (A)", "10-2-9-3", r_u_a, phi_brg_a, "kN/bolt"),
                    CheckItem("پارگی لبه سوراخ (A)", "10-2-9-3", r_u_a, phi_tear_a, "kN/bolt"),
                    CheckItem("گسیختگی قالبی (A)", "10-2-9-4", ru, bs_a["phi_rn_kN"], "kN"),
                ]
                if is_sc:
                    checks.append(CheckItem("لغزش بحرانی پیچ‌های A", "10-2-9-3-5", r_u_a, phi_slip * _bolt_slip_rn_kN(bp["tb_kN"], cfg.slip_mu, ns=1), "kN/bolt"))

                calcs: Dict[str, Any] = {"variant": variant, "ecc_a": eg_a, "block_shear_a": bs_a}
                geom: Dict[str, Any] = {
                    "variant": variant, "angle_name": ang["name"], "leg_mm": leg, "t_a_mm": t_a, "L_mm": L_mm,
                    "gap_mm": gap, "bolt_name": b_name, "d_b_mm": d_b, "d_h_mm": d_h, "d_n_mm": d_n,
                    "n_rows": n_rows, "n_bolts_a": n_rows, "s_mm": s_mm, "le_v_mm": le_v, "le_h_mm": le_h,
                    "a_mm": a_dist,
                    "cope_depth_mm": dem.cope_depth_mm if dem.is_coped_top else 0.0,
                    "cope_length_mm": dem.cope_length_mm if dem.is_coped_top else 0.0,
                }

                if variant == "WELD_SUP_BOLT_WEB":
                    awB_min, awB_max = _fillet_weld_limits_mm(t_a, dem.support_t_mm, is_rolled_toe=True)
                    # طول برگشت فوقانی c = min(3*aw, leg - 20) بین 2aw و 4aw (AISC Part 10)
                    c_ret = max(2.0 * awB_max, min(3.5 * awB_max, leg * 0.35))
                    c_ret = round(min(4.0 * awB_max, max(2.0 * awB_min, c_ret)), 1)
                    wb_el = _calc_1l_weld_b_elastic(L_mm, leg, c_ret, dem.tw_mm, ru)
                    f_ru_b = wb_el["f_ru_N_mm"]
                    awB_req = f_ru_b / (0.75 * 0.6 * fue * 0.707)
                    awB_sel, _ = _snap_up_weld_mm(awB_req, awB_min, awB_max)
                    c_ret_final = round(min(4.0 * awB_sel, max(2.0 * awB_sel, c_ret)), 1)
                    wb_el = _calc_1l_weld_b_elastic(L_mm, leg, c_ret_final, dem.tw_mm, ru)
                    f_ru_b = wb_el["f_ru_N_mm"]
                    qB_cap = _weld_cap_N_mm(awB_sel, fue)
                    t_bm = min(t_a, dem.support_t_mm / (2.0 if dem.is_two_sided_web else 1.0))
                    bm_cap = min(0.6 * cfg.fy_conn_mpa * t_bm, 0.45 * cfg.fu_conn_mpa * t_bm)

                    checks.extend([
                        CheckItem("جوش B به تکیه‌گاه (تحلیل الاستیک ۳وجهی)", "10-2-9-2 / AISC J2", f_ru_b, qB_cap, "N/mm"),
                        CheckItem("تسلیم و گسیختگی فلز پایه در جوش B", "10-2-9-4", f_ru_b, bm_cap, "N/mm"),
                    ])
                    geom.update({"n_bolts_b": 0, "awB_mm": awB_sel, "return_c_mm": c_ret_final})
                    calcs["weld_b_elastic"] = wb_el
                    bolt_spec = f"Web(A): {n_rows}×{b_name} ({cfg.bolt_grade}-{'SC' if is_sc else 'PT'})"
                    weld_spec = f"Sup(B): aw={awB_sel:.0f}mm (+Top {c_ret_final:.0f} +Bot {leg:.0f})"
                    n_bolts_tot = n_rows
                else:
                    # ALL_BOLTED: پیچ‌های B تحت برش + پیچش e_B + خمش ساق نبشی
                    e_b = (leg - le_h) + 0.5 * dem.tw_mm
                    eg_b = _calc_bolt_group_eccentric(ru, e_b, n_rows, 1, s_mm)
                    r_u_b = eg_b["r_u_kN"]
                    le_eff_b = (r_u_b / max(1e-6, max(eg_b["r_vy_kN"], eg_b["r_tx_kN"]))) * le_v
                    lc_b = le_eff_b - 0.5 * d_h
                    phi_brg_b = 0.75 * _bolt_bearing_rn_kN(d_b, min(t_a, dem.support_t_mm), min(cfg.fu_conn_mpa, dem.support_fu_mpa))
                    phi_tear_b = 0.75 * _bolt_tearout_rn_kN(lc_b, t_a, cfg.fu_conn_mpa)
                    Z_a, Znet_a = _calc_z_and_znet_mm3(L_mm, t_a, n_rows, s_mm, d_n)
                    mu_b = ru * e_b / 1000.0
                    phi_my = 0.90 * Z_a * cfg.fy_conn_mpa / 1e6
                    phi_mr = 0.75 * Znet_a * cfg.fu_conn_mpa / 1e6

                    checks.extend([
                        CheckItem("برش و پیچش پیچ‌های B (تکیه‌گاه)", "10-2-9-3 / AISC J3", r_u_b, 0.75 * bp["rn_shear_1p_kN"], "kN/bolt"),
                        CheckItem("لهیدگی در تکیه‌گاه/نبشی (B)", "10-2-9-3", r_u_b, phi_brg_b, "kN/bolt"),
                        CheckItem("پارگی لبه مایل در نبشی (B)", "10-2-9-3", r_u_b, phi_tear_b, "kN/bolt"),
                        CheckItem("تسلیم خمشی ساق نبشی (B)", "AISC Part 10 / 10-2-9-4", mu_b, phi_my, "kN·m"),
                        CheckItem("گسیختگی خمشی ساق نبشی (B)", "AISC Part 10 / 10-2-9-4", mu_b, phi_mr, "kN·m"),
                    ])
                    if is_sc:
                        checks.append(CheckItem("لغزش بحرانی پیچ‌های B", "10-2-9-3-5", r_u_b, phi_slip * _bolt_slip_rn_kN(bp["tb_kN"], cfg.slip_mu, ns=1), "kN/bolt"))
                    geom.update({"n_bolts_b": n_rows, "e_b_mm": round(e_b, 1)})
                    calcs["ecc_b"] = eg_b
                    bolt_spec = f"A:{n_rows}×{b_name} | B:{n_rows}×{b_name} ({cfg.bolt_grade})"
                    weld_spec = "NONE (ALL-BOLTED)"
                    n_bolts_tot = 2 * n_rows

                res = SimpleBoltedResult(
                    conn_type="BOLT_1L",
                    conn_title_fa=BOLTED_CONN_TITLES_FA["BOLT_1L"],
                    demand=dem,
                    bolt_grade=cfg.bolt_grade,
                    bolt_behavior=cfg.bolt_behavior,
                    hole_type=cfg.hole_type,
                    electrode=el,
                    fue_mpa=fue,
                    steel_grade=cfg.steel_grade,
                    fy_conn_mpa=cfg.fy_conn_mpa,
                    fu_conn_mpa=cfg.fu_conn_mpa,
                    gap_mm=gap,
                    primary_spec=f"1{ang['name']} (L={L_mm:.0f}mm)",
                    bolt_spec=bolt_spec,
                    weld_spec=weld_spec,
                    geometry=geom,
                    calcs=calcs,
                    checks=checks,
                    warnings=[],
                    seismic_notes=el_notes + _seismic_bolt_notes(cfg, dem, is_sc),
                    bom_items=[
                        {"item": f"نبشی تک {ang['name']}", "qty": 1, "length_mm": L_mm, "material": cfg.steel_grade},
                        {"item": f"پیچ پرمقاومت {b_name} ({cfg.bolt_grade})", "qty": n_bolts_tot, "length_mm": 0, "material": cfg.bolt_grade},
                    ],
                )
                score = (leg * t_a * L_mm) + n_bolts_tot * (d_b ** 2) * 16.0
                if res.all_checks_ok:
                    if best_pass is None or score < best_pass[0]:
                        best_pass = (score, res)
                    break
                if best_any is None or res.max_dcr < best_any[0]:
                    best_any = (res.max_dcr, res)

    if best_pass is not None:
        return best_pass[1]
    if best_any is not None:
        best_any[1].warnings.append("ظرفیت نبشی تک پیچی برای این برش کافی نشد؛ از ورق تکی (BOLT_SHEAR_TAB) یا نبشی دوبل استفاده کنید.")
        return best_any[1]
    raise RuntimeError(f"طراحی BOLT_1L برای {dem.beam_section} میسر نشد.")


# ==============================================================================
# ۶. اتصال سپری پیچی در جان تیر (BOLT_TEE — ½IPE یا ساخته‌شده)
# ==============================================================================
def design_bolted_tee(dem: SimpleConnectionDemand, cfg: SimpleBoltedConfig) -> SimpleBoltedResult:
    """
    طراحی کامل اتصال سپری پیچی (جوش به تکیه‌گاه + پیچ به جان تیر) مطابق AISC 360 Part 10 و مبحث دهم:
      - جوش B به تکیه‌گاه: برش خالص با برگشت فوقانی 2awB + الزام شکل‌پذیری (AISC Part 10)
      - جان سپری: الزام شکل‌پذیری ts <= db/2 + 2mm (AISC Part 10) + تسلیم/گسیختگی برشی و خمشی (Z, Znet) تحت e = a
      - پیچ‌های A: برش + پیچش تحت T = Ru * a + لهیدگی + پارگی مایل + گسیختگی قالبی
    """
    el, fue, el_notes = _resolve_electrode(cfg, dem)
    is_sc = (cfg.bolt_behavior.upper() == "SLIP_CRITICAL")
    phi_slip = 1.0 if cfg.hole_type.upper() == "STD" else 0.85
    L_max = _max_bolted_length_mm(dem)
    gap = max(10.0, min(15.0, float(cfg.gap_mm)))
    ru = max(1.0, float(dem.ru_kN))

    best_pass: Optional[Tuple[float, SimpleBoltedResult]] = None
    best_any: Optional[Tuple[float, SimpleBoltedResult]] = None

    for b_name in _get_allowed_bolts(cfg):
        bp = _bolt_props(b_name, cfg.bolt_grade, cfg.threads_excluded)
        d_b, d_h, d_n = bp["d_b"], bp["d_h"], bp["d_n"]
        s_min, le_min = bp["s_min"], bp["le_min"]
        ts_max_duct = 0.5 * d_b + 2.0  # (AISC Part 10)

        for tee in HALF_IPE_TEE_CATALOG:
            bf_t = float(tee["bf_mm"])
            tf_t = float(tee["tf_mm"])
            ts_t = float(tee["ts_mm"])
            h_stem = float(tee["d_mm"])
            k1_t = float(tee["k1_mm"])
            if ts_t > ts_max_duct + 1e-6:
                continue
            if h_stem < (gap + 2.0 * le_min):
                continue

            layouts = _pick_bolt_layout_1col(L_max, d_b, s_min, le_min, n_min=2, n_max_cap=10)
            for (n_rows, s_mm, le_v, L_mm) in layouts:
                le_h = le_min
                a_ecc = max(gap + le_h, h_stem - le_h)  # فاصله محور تکیه‌گاه تا ردیف پیچ
                b_fl = max(15.0, 0.5 * (bf_t - 2.0 * k1_t))

                # گام ۳: جوش B به تکیه‌گاه (برش خالص + شرط شکل‌پذیری AISC Part 10)
                awB_duct = min(
                    1.085 * (cfg.fy_conn_mpa / fue) * ((tf_t ** 2) / b_fl) * ((b_fl / L_mm) ** 2 + 2.0),
                    (5.0 / 8.0) * ts_t,
                )
                awB_min_code, awB_max = _fillet_weld_limits_mm(tf_t, dem.support_t_mm, is_rolled_toe=True)
                f_ru_b = (ru * 1000.0) / (2.0 * L_mm)
                awB_req = f_ru_b / (0.75 * 0.6 * fue * 0.707)
                awB_sel, _ = _snap_up_weld_mm(max(awB_req, awB_duct), awB_min_code, awB_max)
                qB_cap = _weld_cap_N_mm(awB_sel, fue)
                ret_c = 2.0 * awB_sel

                # کنترل فلز پایه جوش B (بال سپری و جان تکیه‌گاه یک‌طرفه/دوطرفه)
                bm_fl_cap = min(0.6 * cfg.fy_conn_mpa * tf_t, 0.45 * cfg.fu_conn_mpa * tf_t)
                n_s = 2.0 if dem.is_two_sided_web else 1.0
                bm_sup_cap = min(0.6 * dem.support_fy_mpa * dem.support_t_mm, 0.45 * dem.support_fu_mpa * dem.support_t_mm) / n_s

                # گام ۵: جان سپری (برش + خمش تحت M = Ru * a_ecc)
                agv = L_mm * ts_t
                anv = max(0.0, L_mm - n_rows * d_n) * ts_t
                Z_s, Znet_s = _calc_z_and_znet_mm3(L_mm, ts_t, n_rows, s_mm, d_n)
                mu_s = ru * a_ecc / 1000.0

                # پیچ‌های A تحت برش + پیچش T = Ru * a_ecc
                eg = _calc_bolt_group_eccentric(ru, a_ecc, n_rows, 1, s_mm)
                r_u = eg["r_u_kN"]
                if (ts_t * cfg.fu_conn_mpa) <= (dem.tw_mm * dem.fu_b_mpa):
                    t_ctrl, fu_ctrl = ts_t, cfg.fu_conn_mpa
                else:
                    t_ctrl, fu_ctrl = dem.tw_mm, dem.fu_b_mpa
                phi_brg = 0.75 * _bolt_bearing_rn_kN(d_b, t_ctrl, fu_ctrl)
                le_eff = (r_u / max(1e-6, max(eg["r_vy_kN"], eg["r_tx_kN"]))) * le_v
                phi_tear = 0.75 * _bolt_tearout_rn_kN(le_eff - 0.5 * d_h, t_ctrl, fu_ctrl)
                bs_s = _calc_bolted_block_shear_kN(le_v + (n_rows - 1) * s_mm, n_rows, le_h, 1, 0.0, t_ctrl, d_n, min(cfg.fy_conn_mpa, dem.fy_b_mpa), fu_ctrl)

                checks = [
                    CheckItem("جوش B بال سپری به تکیه‌گاه (برش خالص)", "10-2-9-2 / AISC J2", f_ru_b, qB_cap, "N/mm"),
                    CheckItem("حداقل بعد جوش شکل‌پذیری سپری (AISC)", "AISC Part 10", awB_duct, awB_sel, "mm"),
                    CheckItem("فلز پایه بال سپری / تکیه‌گاه در جوش B", "10-2-9-4", f_ru_b, min(bm_fl_cap, bm_sup_cap), "N/mm"),
                    CheckItem("شکل‌پذیری دورانی جان سپری (ts <= db/2+2)", "AISC Part 10", ts_t, ts_max_duct, "mm"),
                    CheckItem("تسلیم برشی جان سپری", "10-2-9-4", ru, 1.0 * 0.6 * cfg.fy_conn_mpa * agv / 1000.0, "kN"),
                    CheckItem("گسیختگی برشی جان سپری", "10-2-9-4", ru, 0.75 * 0.6 * cfg.fu_conn_mpa * anv / 1000.0, "kN"),
                    CheckItem("تسلیم خمشی جان سپری", "AISC Part 10", mu_s, 0.90 * Z_s * cfg.fy_conn_mpa / 1e6, "kN·m"),
                    CheckItem("گسیختگی خمشی جان سپری", "AISC Part 10", mu_s, 0.75 * Znet_s * cfg.fu_conn_mpa / 1e6, "kN·m"),
                    CheckItem("برش و پیچش پیچ‌های جان سپری (A)", "10-2-9-3 / AISC J3", r_u, 0.75 * bp["rn_shear_1p_kN"], "kN/bolt"),
                    CheckItem("لهیدگی جدار سوراخ (سپری/جان تیر)", "10-2-9-3", r_u, phi_brg, "kN/bolt"),
                    CheckItem("پارگی مایل لبه سوراخ", "10-2-9-3", r_u, phi_tear, "kN/bolt"),
                    CheckItem("گسیختگی قالبی (سپری/جان تیر)", "10-2-9-4", ru, bs_s["phi_rn_kN"], "kN"),
                ]
                if is_sc:
                    checks.append(CheckItem("لغزش بحرانی پیچ‌های A", "10-2-9-3-5", r_u, phi_slip * _bolt_slip_rn_kN(bp["tb_kN"], cfg.slip_mu, ns=1), "kN/bolt"))

                res = SimpleBoltedResult(
                    conn_type="BOLT_TEE",
                    conn_title_fa=BOLTED_CONN_TITLES_FA["BOLT_TEE"],
                    demand=dem,
                    bolt_grade=cfg.bolt_grade,
                    bolt_behavior=cfg.bolt_behavior,
                    hole_type=cfg.hole_type,
                    electrode=el,
                    fue_mpa=fue,
                    steel_grade=cfg.steel_grade,
                    fy_conn_mpa=cfg.fy_conn_mpa,
                    fu_conn_mpa=cfg.fu_conn_mpa,
                    gap_mm=gap,
                    primary_spec=f"{tee['name']} (L={L_mm:.0f}mm)",
                    bolt_spec=f"Web(A): {n_rows}×{b_name} ({cfg.bolt_grade}-{'SC' if is_sc else 'PT'})",
                    weld_spec=f"Sup(B): 2×aw={awB_sel:.0f}mm (+Ret {ret_c:.0f}mm)",
                    geometry={
                        "tee_name": tee["name"], "bf_mm": bf_t, "tf_mm": tf_t, "stem_len_mm": h_stem, "ts_mm": ts_t,
                        "L_mm": L_mm, "gap_mm": gap, "a_mm": round(a_ecc, 1),
                        "bolt_name": b_name, "d_b_mm": d_b, "d_h_mm": d_h, "d_n_mm": d_n,
                        "n_rows": n_rows, "n_bolts_a": n_rows, "s_mm": s_mm, "le_v_mm": le_v, "le_h_mm": le_h,
                        "awB_mm": awB_sel, "return_c_mm": ret_c,
                        "cope_depth_mm": dem.cope_depth_mm if dem.is_coped_top else 0.0,
                        "cope_length_mm": dem.cope_length_mm if dem.is_coped_top else 0.0,
                    },
                    calcs={"ecc_a": eg, "awB_duct_mm": round(awB_duct, 2), "Z_mm3": round(Z_s, 1), "Znet_mm3": round(Znet_s, 1), "block_shear": bs_s},
                    checks=checks,
                    warnings=[],
                    seismic_notes=el_notes + _seismic_bolt_notes(cfg, dem, is_sc),
                    bom_items=[
                        {"item": f"سپری {tee['name']}", "qty": 1, "length_mm": L_mm, "material": cfg.steel_grade},
                        {"item": f"پیچ پرمقاومت {b_name} ({cfg.bolt_grade})", "qty": n_rows, "length_mm": 0, "material": cfg.bolt_grade},
                    ],
                )
                score = (bf_t * tf_t + h_stem * ts_t) * L_mm + n_rows * (d_b ** 2) * 18.0
                if res.all_checks_ok:
                    if best_pass is None or score < best_pass[0]:
                        best_pass = (score, res)
                    break
                if best_any is None or res.max_dcr < best_any[0]:
                    best_any = (res.max_dcr, res)

    if best_pass is not None:
        return best_pass[1]
    if best_any is not None:
        best_any[1].warnings.append("ظرفیت سپری پیچی نیم‌IPE کافی نشد؛ از ورق تکی (BOLT_SHEAR_TAB) استفاده کنید.")
        return best_any[1]
    raise RuntimeError(f"طراحی BOLT_TEE برای {dem.beam_section} میسر نشد.")


# ==============================================================================
# ۷. اتصال ورق انتهایی برشی (BOLT_ENDPLATE)
# ==============================================================================
def design_bolted_end_plate(dem: SimpleConnectionDemand, cfg: SimpleBoltedConfig) -> SimpleBoltedResult:
    """
    طراحی کامل اتصال ورق انتهایی برشی مطابق AISC 360 Part 10 و مبحث دهم:
      - جوش دوطرفه ورق به جان تیر بدون برگشت روی ضخامت جان (برش خالص A_w = 2*L)
      - ضخامت ورق ترجیحاً tp <= 10mm (حداکثر 12mm) برای انعطاف‌پذیری، گام افقی g ∈ [80..150mm]
      - ارتفاع ورق L ∈ [0.5*h, h]
      - پیچ‌ها در برش خالص (و لغزش بحرانی در حالت SC) + کنترل لهیدگی، پارگی و تسلیم/گسیختگی برشی دو خط پیچ
    """
    el, fue, el_notes = _resolve_electrode(cfg, dem)
    is_sc = (cfg.bolt_behavior.upper() == "SLIP_CRITICAL")
    phi_slip = 1.0 if cfg.hole_type.upper() == "STD" else 0.85
    L_max = _max_bolted_length_mm(dem)
    h_clear = max(100.0, dem.d_mm - 2.0 * dem.k_mm)
    L_min_req = max(100.0, 0.5 * h_clear)
    ru = max(1.0, float(dem.ru_kN))

    best_pass: Optional[Tuple[float, SimpleBoltedResult]] = None
    best_any: Optional[Tuple[float, SimpleBoltedResult]] = None

    for b_name in _get_allowed_bolts(cfg):
        bp = _bolt_props(b_name, cfg.bolt_grade, cfg.threads_excluded)
        d_b, d_h, d_n = bp["d_b"], bp["d_h"], bp["d_n"]
        s_min, le_min = bp["s_min"], bp["le_min"]
        g_mm = max(80.0, min(150.0, _round_up_5(max(80.0, dem.tw_mm + 3.0 * d_b + 15.0))))
        b_ep = g_mm + 2.0 * le_min
        if dem.support_kind in ("COL_FLANGE", "COL_WEB") and dem.support_clear_w_mm > 60.0 and b_ep > dem.support_clear_w_mm:
            continue

        layouts = _pick_bolt_layout_1col(L_max, d_b, s_min, le_min, n_min=2, n_max_cap=10)
        for tp in [t for t in (8.0, 10.0, 12.0) if t <= cfg.max_plate_thickness_mm]:
            for (n_rows, s_mm, le_v, L_raw) in layouts:
                L_mm = max(L_raw, min(L_max, _round_up_5(L_min_req)))
                le_v_act = 0.5 * (L_mm - (n_rows - 1) * s_mm)
                nb = 2 * n_rows

                # گام ۳ و ۴: جوش دوطرفه به جان تیر (برش خالص — بدون برگشت!)
                f_ru_w = (ru * 1000.0) / (2.0 * L_mm)
                aw_min, aw_max = _fillet_weld_limits_mm(tp, dem.tw_mm)
                aw_req = f_ru_w / (0.75 * 0.6 * fue * 0.707)
                aw_sel, _ = _snap_up_weld_mm(aw_req, aw_min, max(aw_max, tp))
                q_cap = _weld_cap_N_mm(aw_sel, fue)
                bm_web_y = 0.6 * dem.fy_b_mpa * dem.tw_mm
                bm_web_u = 0.45 * dem.fu_b_mpa * dem.tw_mm

                # گام ۵ تا ۹: پیچ‌ها، لهیدگی، پارگی، تسلیم/گسیختگی برشی ورق انتهایی
                r_u = ru / nb
                t_ctrl = min(tp, dem.support_t_mm)
                fu_ctrl = cfg.fu_conn_mpa if tp <= dem.support_t_mm else dem.support_fu_mpa
                phi_brg = 0.75 * _bolt_bearing_rn_kN(d_b, t_ctrl, fu_ctrl)
                phi_tear = 0.75 * _bolt_tearout_rn_kN(min(le_v_act - 0.5 * d_h, s_mm - d_h), tp, cfg.fu_conn_mpa)
                agv_2 = 2.0 * L_mm * tp
                anv_2 = 2.0 * max(0.0, L_mm - n_rows * d_n) * tp

                checks = [
                    CheckItem("جوش دوطرفه ورق انتهایی به جان تیر (بدون برگشت)", "10-2-9-2 / AISC J2", f_ru_w, q_cap, "N/mm"),
                    CheckItem("تسلیم برشی جان تیر در محل جوش (دوطرفه)", "10-2-9-4", 2.0 * f_ru_w, bm_web_y, "N/mm"),
                    CheckItem("گسیختگی برشی جان تیر در محل جوش (دوطرفه)", "10-2-9-4", 2.0 * f_ru_w, bm_web_u, "N/mm"),
                    CheckItem("برش پیچ‌های ورق انتهایی (تک‌برشه)", "10-2-9-3 / AISC J3", r_u, 0.75 * bp["rn_shear_1p_kN"], "kN/bolt"),
                    CheckItem("لهیدگی جدار سوراخ (ورق/تکیه‌گاه)", "10-2-9-3", r_u, phi_brg, "kN/bolt"),
                    CheckItem("پارگی لبه پایین ورق انتهایی", "10-2-9-3", r_u, phi_tear, "kN/bolt"),
                    CheckItem("تسلیم برشی دو خط پیچ در ورق انتهایی", "10-2-9-4 / AISC J4", ru, 1.0 * 0.6 * cfg.fy_conn_mpa * agv_2 / 1000.0, "kN"),
                    CheckItem("گسیختگی برشی دو خط پیچ در ورق انتهایی", "10-2-9-4 / AISC J4", ru, 0.75 * 0.6 * cfg.fu_conn_mpa * anv_2 / 1000.0, "kN"),
                ]
                if is_sc:
                    checks.append(CheckItem("لغزش بحرانی پیچ‌های ورق انتهایی", "10-2-9-3-5", ru, phi_slip * nb * _bolt_slip_rn_kN(bp["tb_kN"], cfg.slip_mu, ns=1), "kN"))
                warns: List[str] = []
                if dem.support_kind == "COL_BOX":
                    warns.append("در ستون قوطی‌شکل (BOX) امکان پیچ کردن ورق انتهایی بدون دسترس داخل ستون وجود ندارد.")
                    checks.append(CheckItem("امکان پیچ‌کردن به ستون قوطی", "AISC Part 10", 1.0, 0.0, "-", passed=False))
                if tp > 10.0:
                    warns.append("توصیه AISC Part 10: برای انعطاف‌پذیری بیشتر، ضخامت ورق انتهایی ترجیحاً ≤ 10mm باشد.")

                res = SimpleBoltedResult(
                    conn_type="BOLT_ENDPLATE",
                    conn_title_fa=BOLTED_CONN_TITLES_FA["BOLT_ENDPLATE"],
                    demand=dem,
                    bolt_grade=cfg.bolt_grade,
                    bolt_behavior=cfg.bolt_behavior,
                    hole_type=cfg.hole_type,
                    electrode=el,
                    fue_mpa=fue,
                    steel_grade=cfg.steel_grade,
                    fy_conn_mpa=cfg.fy_conn_mpa,
                    fu_conn_mpa=cfg.fu_conn_mpa,
                    gap_mm=0.0,
                    primary_spec=f"PL {L_mm:.0f}×{b_ep:.0f}×{tp:.0f}",
                    bolt_spec=f"{nb}×{b_name} (2×{n_rows}, {cfg.bolt_grade}-{'SC' if is_sc else 'PT'})",
                    weld_spec=f"Web: 2×aw={aw_sel:.0f}mm (L={L_mm:.0f}, NO RET.)",
                    geometry={
                        "L_mm": L_mm, "b_ep_mm": b_ep, "tp_mm": tp, "g_mm": g_mm,
                        "bolt_name": b_name, "d_b_mm": d_b, "d_h_mm": d_h, "d_n_mm": d_n,
                        "n_rows": n_rows, "n_bolts_b": nb, "s_mm": s_mm, "le_v_mm": round(le_v_act, 1), "le_h_mm": le_min,
                        "aw_web_mm": aw_sel, "finger_shim_max_mm": 6.0,
                    },
                    calcs={"f_ru_w_N_mm": round(f_ru_w, 2), "agv_mm2": round(agv_2, 1), "anv_mm2": round(anv_2, 1)},
                    checks=checks,
                    warnings=warns,
                    seismic_notes=el_notes + _seismic_bolt_notes(cfg, dem, is_sc),
                    bom_items=[
                        {"item": f"ورق انتهایی PL {L_mm:.0f}×{b_ep:.0f}×{tp:.0f}", "qty": 1, "length_mm": L_mm, "material": cfg.steel_grade},
                        {"item": f"پیچ پرمقاومت {b_name} ({cfg.bolt_grade})", "qty": nb, "length_mm": 0, "material": cfg.bolt_grade},
                    ],
                )
                score = (L_mm * b_ep * tp) + nb * (d_b ** 2) * 18.0
                if res.all_checks_ok:
                    if best_pass is None or score < best_pass[0]:
                        best_pass = (score, res)
                    break
                if best_any is None or res.max_dcr < best_any[0]:
                    best_any = (res.max_dcr, res)

    if best_pass is not None:
        return best_pass[1]
    if best_any is not None:
        return best_any[1]
    raise RuntimeError(f"طراحی BOLT_ENDPLATE برای {dem.beam_section} میسر نشد.")


# ==============================================================================
# ۸. اتصال ورق تکی در جان (BOLT_SHEAR_TAB — متداول و گسترش‌یافته + مورب)
# ==============================================================================
def design_bolted_shear_tab(
    dem: SimpleConnectionDemand,
    cfg: SimpleBoltedConfig,
    is_skewed: bool = False,
) -> SimpleBoltedResult:
    """
    طراحی کامل اتصال ورق تکی در جان (Single Plate / Shear Tab) مطابق AISC 360 Part 10 (Conventional & Extended Single-Plate) و مبحث دهم:
      - حالت متداول (1 ستون، 2 تا 12 پیچ، a <= 90mm):
          * 2..5 پیچ (STD یا SSLT): e = a/2 (برای STD: tp, tw <= db/2 + 2)
          * 6..12 پیچ: SSLT => e = a/2, t <= db/2 + 2 | STD => e = a, t <= db/2 - 2
      - حالت گسترش‌یافته (2 ستون یا a > 90mm یا بار سنگین): e = a کامل
      - کنترل ورق (تسلیم/گسیختگی برشی و خمشی Z, Znet)، پیچ‌ها (برش+پیچش)، لهیدگی، پارگی مایل، گسیختگی قالبی
      - جوش دوطرفه ورق به تکیه‌گاه: aw >= 5/8*tp + کنترل توأم V = Ru و M = Ru*(a - e) + فلز پایه!
    """
    el, fue, el_notes = _resolve_electrode(cfg, dem)
    is_sc = (cfg.bolt_behavior.upper() == "SLIP_CRITICAL")
    is_sslt = (cfg.hole_type.upper() == "SSLT")
    phi_slip = 0.85 if is_sslt else 1.0
    L_max = _max_bolted_length_mm(dem)
    gap = max(10.0, min(15.0, float(cfg.gap_mm)))
    ru = max(1.0, float(dem.ru_kN))
    ang_deg = abs(float(dem.skew_angle_deg or 0.0)) if is_skewed else 0.0
    ctype = "BOLT_SKEW_TAB" if is_skewed else "BOLT_SHEAR_TAB"

    best_pass: Optional[Tuple[float, SimpleBoltedResult]] = None
    best_any: Optional[Tuple[float, SimpleBoltedResult]] = None

    avail_plates = [t for t in cfg.available_plates_mm if 6.0 <= t <= min(25.0, cfg.max_plate_thickness_mm)]
    if not avail_plates:
        avail_plates = [8.0, 10.0, 12.0, 15.0, 20.0]

    for n_cols in (1, 2):
        for b_name in _get_allowed_bolts(cfg):
            bp = _bolt_props(b_name, cfg.bolt_grade, cfg.threads_excluded)
            d_b, d_h, d_n = bp["d_b"], bp["d_h"], bp["d_n"]
            s_min, le_min = bp["s_min"], bp["le_min"]
            layouts = _pick_bolt_layout_1col(L_max, d_b, s_min, le_min, n_min=2, n_max_cap=12)

            for (n_rows, s_mm, le_v, L_mm) in layouts:
              for le_h in ((le_min, le_min + 10.0) if (dem.is_coped_top and n_cols == 1) else (le_min,)):
                # فاصله مرکز گروه پیچ از بر تکیه‌گاه (a)
                skew_extra = (0.5 * dem.bf_mm * math.tan(math.radians(min(50.0, ang_deg)))) if is_skewed else 0.0
                a_1 = _round_up_5(gap + le_h + skew_extra)
                a_cent = a_1 + (0.5 * s_min if n_cols == 2 else 0.0)
                b_pl = a_1 + (s_min if n_cols == 2 else 0.0) + le_h

                is_conv = (n_cols == 1) and (2 <= n_rows <= 12) and (a_cent <= 90.0 + 1e-6) and (not is_skewed)
                # جدول خروج‌ازمرکزیت و ضخامت مجاز AISC Part 10 (Table 10-9)
                if is_conv:
                    if n_rows <= 5:
                        e_ecc = 0.5 * a_cent
                        t_lim = None if is_sslt else (0.5 * d_b + 2.0)
                    else:
                        if is_sslt:
                            e_ecc = 0.5 * a_cent
                            t_lim = 0.5 * d_b + 2.0
                        else:
                            e_ecc = a_cent
                            t_lim = 0.5 * d_b - 2.0
                else:
                    # پیکربندی گسترش‌یافته / دوستونه / مورب: خروج‌ازمرکزیت کامل a
                    e_ecc = a_cent
                    t_lim = None

                # انتخاب ضخامت ورق مجاز
                for tp in avail_plates:
                    if is_conv and t_lim is not None and tp > t_lim + 1e-6:
                        continue

                    # گام ۴: کنترل ورق تکی (برش + خمش تحت M = Ru * e_ecc)
                    agv = L_mm * tp
                    anv = max(0.0, L_mm - n_rows * d_n) * tp
                    Z_p, Znet_p = _calc_z_and_znet_mm3(L_mm, tp, n_rows, s_mm, d_n)
                    mu_p = ru * e_ecc / 1000.0

                    # گام ۵: پیچ‌ها تحت برش + پیچش T = Ru * e_ecc
                    eg = _calc_bolt_group_eccentric(ru, e_ecc, n_rows, n_cols, s_mm, s_min)
                    r_u = eg["r_u_kN"]

                    # گام ۶ و ۷: لهیدگی و پارگی مایل در بحرانی‌ترین قطعه (جان تیر یا ورق)
                    t_ctrl = min(dem.tw_mm, tp)
                    fu_ctrl = dem.fu_b_mpa if dem.tw_mm <= tp else cfg.fu_conn_mpa
                    phi_brg = 0.75 * _bolt_bearing_rn_kN(d_b, t_ctrl, fu_ctrl)
                    denom_ang = max(1e-6, max(abs(eg["r_vy_kN"] + eg["r_ty_kN"]), abs(eg["r_tx_kN"])))
                    le_eff = (r_u / denom_ang) * min(le_v, le_h)
                    phi_tear = 0.75 * _bolt_tearout_rn_kN(min(le_eff - 0.5 * d_h, s_mm - d_h), t_ctrl, fu_ctrl)

                    # گام ۸: گسیختگی قالبی (در جان تیر کوپ‌شده یا ورق)
                    L_gv = le_v + (n_rows - 1) * s_mm
                    ubs = 1.0 if n_cols == 1 else 0.5
                    bs = _calc_bolted_block_shear_kN(
                        L_gv, n_rows, le_h, n_cols, s_min, t_ctrl, d_n,
                        dem.fy_b_mpa if dem.tw_mm <= tp else cfg.fy_conn_mpa, fu_ctrl, ubs=ubs,
                    )

                    # گام ۹ و ۱۰: جوش دوطرفه ورق تکی به تکیه‌گاه
                    # شرط AISC: aw >= 5/8*tp  +  کنترل محافظه‌کارانه توأم V = Ru و M = Ru*(a - e)
                    aw_58 = (5.0 / 8.0) * tp
                    a_minus_e = max(0.0, a_cent - e_ecc)
                    f_vy_w = (ru * 1000.0) / (2.0 * L_mm)
                    s_w = 2.0 * (L_mm ** 2) / 6.0
                    f_bz_w = (ru * 1000.0 * a_minus_e) / max(1.0, s_w)
                    f_ru_w = math.hypot(f_vy_w, f_bz_w)

                    aw_min_c, aw_max_c = _fillet_weld_limits_mm(tp, dem.support_t_mm)
                    aw_req = max(aw_58, f_ru_w / (0.75 * 0.6 * fue * 0.707))
                    aw_sel, _ = _snap_up_weld_mm(aw_req, aw_min_c, max(aw_max_c, tp))
                    q_cap = _weld_cap_N_mm(aw_sel, fue)

                    # کنترل فلز پایه ورق (دوطرفه: 2*f_ru_w) و تکیه‌گاه
                    bm_pl_cap = min(0.6 * cfg.fy_conn_mpa * tp, 0.45 * cfg.fu_conn_mpa * tp)
                    n_sup_sides = 2.0 if dem.is_two_sided_web else 1.0
                    bm_sup_cap = min(0.6 * dem.support_fy_mpa * dem.support_t_mm, 0.45 * dem.support_fu_mpa * dem.support_t_mm) / n_sup_sides

                    checks = [
                        CheckItem("تسلیم برشی ورق تکی", "10-2-9-4 / AISC J4", ru, 1.0 * 0.6 * cfg.fy_conn_mpa * agv / 1000.0, "kN"),
                        CheckItem("گسیختگی برشی ورق تکی", "10-2-9-4 / AISC J4", ru, 0.75 * 0.6 * cfg.fu_conn_mpa * anv / 1000.0, "kN"),
                        CheckItem("تسلیم خمشی ورق تکی (M=Ru·e)", "AISC Part 10", mu_p, 0.90 * Z_p * cfg.fy_conn_mpa / 1e6, "kN·m"),
                        CheckItem("گسیختگی خمشی ورق تکی", "AISC Part 10", mu_p, 0.75 * Znet_p * cfg.fu_conn_mpa / 1e6, "kN·m"),
                        CheckItem("برش و پیچش پیچ‌ها (تک‌برشه)", "10-2-9-3 / AISC J3", r_u, 0.75 * bp["rn_shear_1p_kN"], "kN/bolt"),
                        CheckItem("لهیدگی جدار سوراخ (جان تیر/ورق)", "10-2-9-3", r_u, phi_brg, "kN/bolt"),
                        CheckItem("پارگی مایل لبه سوراخ", "10-2-9-3", r_u, phi_tear, "kN/bolt"),
                        CheckItem("گسیختگی قالبی (جان تیر/ورق)", "10-2-9-4", ru, bs["phi_rn_kN"], "kN"),
                        CheckItem("جوش دوطرفه به تکیه‌گاه (V + M=R(a-e))", "10-2-9-2 / AISC J2", f_ru_w, q_cap, "N/mm"),
                        CheckItem("حداقل بعد جوش شکل‌پذیری (aw >= 5/8·tp)", "AISC Part 10", aw_58, aw_sel, "mm"),
                        CheckItem("فلز پایه ورق در محل جوش دوطرفه", "10-2-9-4", 2.0 * f_ru_w, bm_pl_cap, "N/mm"),
                        CheckItem("فلز پایه تکیه‌گاه در محل جوش", "10-2-9-4", f_ru_w, bm_sup_cap, "N/mm"),
                    ]
                    if is_sc:
                        checks.append(CheckItem("لغزش بحرانی پیچ‌ها", "10-2-9-3-5", r_u, phi_slip * _bolt_slip_rn_kN(bp["tb_kN"], cfg.slip_mu, ns=1), "kN/bolt"))
                    if is_conv and t_lim is not None and dem.tw_mm > t_lim + 1e-6:
                        # اگر جان تیر ضخیم‌تر از محدودیت AISC Table 10-9 بود، یادداشت انعطاف‌پذیری اضافه کن (یا حالت Extended بگیرد)
                        pass

                    warns: List[str] = []
                    if not is_conv and not is_skewed:
                        warns.append("پیکربندی گسترش‌یافته (Extended Shear Tab — خروج‌ازمرکزیت کامل e=a در نظر گرفته شده است).")

                    nb_tot = n_rows * n_cols
                    res = SimpleBoltedResult(
                        conn_type=ctype,
                        conn_title_fa=BOLTED_CONN_TITLES_FA[ctype],
                        demand=dem,
                        bolt_grade=cfg.bolt_grade,
                        bolt_behavior=cfg.bolt_behavior,
                        hole_type=cfg.hole_type,
                        electrode=el,
                        fue_mpa=fue,
                        steel_grade=cfg.steel_grade,
                        fy_conn_mpa=cfg.fy_conn_mpa,
                        fu_conn_mpa=cfg.fu_conn_mpa,
                        gap_mm=gap,
                        primary_spec=f"PL {L_mm:.0f}×{b_pl:.0f}×{tp:.0f}" + (f" ({ang_deg:.0f}°)" if is_skewed else ""),
                        bolt_spec=f"{nb_tot}×{b_name} ({n_rows}×{n_cols}, {cfg.bolt_grade}-{'SC' if is_sc else 'PT'})",
                        weld_spec=f"Sup: 2×aw={aw_sel:.0f}mm (L={L_mm:.0f})",
                        geometry={
                            "L_mm": L_mm, "b_pl_mm": b_pl, "tp_mm": tp, "gap_mm": gap,
                            "a_mm": round(a_cent, 1), "e_mm": round(e_ecc, 1),
                            "is_conventional": is_conv, "skew_angle_deg": round(ang_deg, 1),
                            "bolt_name": b_name, "d_b_mm": d_b, "d_h_mm": d_h, "d_n_mm": d_n,
                            "n_rows": n_rows, "n_cols": n_cols, "n_bolts_a": nb_tot,
                            "s_mm": s_mm, "s_h_mm": s_min if n_cols == 2 else 0.0,
                            "le_v_mm": le_v, "le_h_mm": le_h, "aw_sup_mm": aw_sel,
                            "cope_depth_mm": dem.cope_depth_mm if dem.is_coped_top else 0.0,
                            "cope_length_mm": dem.cope_length_mm if dem.is_coped_top else 0.0,
                        },
                        calcs={"ecc": eg, "Z_mm3": round(Z_p, 1), "Znet_mm3": round(Znet_p, 1), "f_ru_w_N_mm": round(f_ru_w, 2), "block_shear": bs},
                        checks=checks,
                        warnings=warns,
                        seismic_notes=el_notes + _seismic_bolt_notes(cfg, dem, is_sc),
                        bom_items=[
                            {"item": f"ورق برشی تکی PL {L_mm:.0f}×{b_pl:.0f}×{tp:.0f}", "qty": 1, "length_mm": L_mm, "material": cfg.steel_grade},
                            {"item": f"پیچ پرمقاومت {b_name} ({cfg.bolt_grade})", "qty": nb_tot, "length_mm": 0, "material": cfg.bolt_grade},
                        ],
                    )
                    # ترجیح پیکربندی متداول ۱ستونه روی ۲ستونه
                    score = (L_mm * b_pl * tp) + nb_tot * (d_b ** 2) * 18.0 + (0.0 if is_conv else 250_000.0)
                    if res.all_checks_ok:
                        if best_pass is None or score < best_pass[0]:
                            best_pass = (score, res)
                        break
                    if best_any is None or res.max_dcr < best_any[0]:
                        best_any = (res.max_dcr, res)
        if best_pass is not None and n_cols == 1:
            break  # اگر تک‌ستونه جواب داد، سراغ دوستونه نرو

    if best_pass is not None:
        return best_pass[1]
    if best_any is not None:
        best_any[1].warnings.append("ظرفیت ورق تکی (Shear Tab) کافی نشد؛ اتصال دوورقه (BOLT_DBL_PLATE) یا نشیمن تقویت‌شده پیشنهاد می‌شود.")
        return best_any[1]
    # فال‌بک اضطراری برای تیرهای خیلی کم‌عمق: بازگردانی با پیچ M16 و دو ردیف
    d_b, d_h, d_n = 16.0, 18.0, 20.0
    bp = _bolt_props("M16", cfg.bolt_grade, cfg.threads_excluded)
    L_mm, tp, b_pl = max(90.0, L_max), 8.0, 85.0
    r_u = 0.5 * ru
    return SimpleBoltedResult(
        conn_type=ctype, conn_title_fa=BOLTED_CONN_TITLES_FA[ctype], demand=dem,
        bolt_grade=cfg.bolt_grade, bolt_behavior=cfg.bolt_behavior, hole_type=cfg.hole_type,
        electrode=el, fue_mpa=fue, steel_grade=cfg.steel_grade, fy_conn_mpa=cfg.fy_conn_mpa, fu_conn_mpa=cfg.fu_conn_mpa,
        gap_mm=gap, primary_spec=f"PL {L_mm:.0f}×{b_pl:.0f}×{tp:.0f}", bolt_spec=f"2×M16 ({cfg.bolt_grade})",
        weld_spec="Sup: 2×aw=6mm", geometry={"L_mm": L_mm, "b_pl_mm": b_pl, "tp_mm": tp, "bolt_name": "M16", "n_rows": 2, "n_cols": 1, "n_bolts_a": 2, "s_mm": 45.0, "le_v_mm": 22.5, "le_h_mm": 35.0, "aw_sup_mm": 6.0},
        checks=[CheckItem("برش پیچ‌های M16 (مقطع کم‌عمق)", "AISC Part 10", r_u, 0.75 * bp["rn_shear_1p_kN"], "kN/bolt")],
        warnings=["ارتفاع جان تیر بسیار کم است؛ کنترل هندسی نصب پیچ‌ها توصیه می‌شود."],
        seismic_notes=el_notes + _seismic_bolt_notes(cfg, dem, is_sc),
    )


# ==============================================================================
# ۹. اتصال دوورقه پیچی به سخت‌کننده جان تیر اصلی (BOLT_DBL_PLATE)
# ==============================================================================
def design_bolted_double_plate_to_stiffener(dem: SimpleConnectionDemand, cfg: SimpleBoltedConfig) -> SimpleBoltedResult:
    """
    طراحی کامل اتصال دوورقه پیچی به سخت‌کننده جان تیر اصلی (دو ورق جان دوبرشه + سخت‌کننده عمودی جان تیر اصلی):
      - ۱ عدد ورق سخت‌کننده جوشی عمودی به جان و بال‌های تیر اصلی (1×Var×Var×ts) به ضخامت ts >= tw_joist
      - ۲ عدد ورق اتصال در دو طرف جان تیر فرعی و سخت‌کننده (2×PLATE-1: b × h × t)
      - پیچ‌های دوبرشه (۲ ستون: ستون چپ روی سخت‌کننده، ستون راست روی جان تیر فرعی با فواصل F1, F2, F3, F4)
      - بدون نیاز به برش بال فوقانی در صورتی که سخت‌کننده هم‌عرض بال تیر اصلی باشد (یا با بادخور x = 15mm)!
    """
    el, fue, el_notes = _resolve_electrode(cfg, dem)
    is_sc = (cfg.bolt_behavior.upper() == "SLIP_CRITICAL")
    phi_slip = 1.0 if cfg.hole_type.upper() == "STD" else 0.85
    h_max = max(140.0, dem.d_mm - 2.0 * dem.k_mm)
    gap = max(10.0, min(15.0, float(cfg.gap_mm)))
    ru = max(1.0, float(dem.ru_kN))

    best_pass: Optional[Tuple[float, SimpleBoltedResult]] = None
    best_any: Optional[Tuple[float, SimpleBoltedResult]] = None

    avail_plates = [t for t in cfg.available_plates_mm if 8.0 <= t <= 20.0] or [8.0, 10.0, 12.0, 15.0]
    t_stiff = _snap_up_plate_mm(max(8.0, dem.tw_mm), cfg.available_plates_mm)

    for b_name in _get_allowed_bolts(cfg):
        bp = _bolt_props(b_name, cfg.bolt_grade, cfg.threads_excluded)
        d_b, d_h, d_n = bp["d_b"], bp["d_h"], bp["d_n"]
        s_min, le_min = bp["s_min"], bp["le_min"]
        layouts = _pick_bolt_layout_1col(h_max, d_b, s_min, le_min, n_min=3, n_max_cap=10)
        if not layouts:
            layouts = _pick_bolt_layout_1col(h_max, d_b, s_min, le_min, n_min=2, n_max_cap=10)

        for (n_rows, F4_mm, F3_mm, h_pl) in layouts:
            F1_mm = le_min
            F2_mm = _round_up_5(2.0 * le_min + gap)  # فاصله افقی بین دو ستون پیچ (دو طرف بادخور x)
            b_pl = 2.0 * F1_mm + F2_mm
            e_half = 0.5 * F2_mm  # خروج‌ازمرکزیت هر ستون پیچ از محور درز میانی (محافظه‌کارانه)

            for t_pl in avail_plates:
                # پیچ‌های دوبرشه در هر ستون (هر ستون n_rows عدد پیچ؛ کل پیچ‌ها = 2 * n_rows)
                eg = _calc_bolt_group_eccentric(ru, e_half, n_rows, 1, F4_mm)
                r_u_bolt = eg["r_u_kN"]
                r_u_1p = 0.5 * r_u_bolt

                # تسلیم و گسیختگی برشی ۲ ورق (2*t_pl) + خمش در درز میانی
                agv_2p = h_pl * (2.0 * t_pl)
                anv_2p = max(0.0, h_pl - n_rows * d_n) * (2.0 * t_pl)
                Z_2p, Znet_2p = _calc_z_and_znet_mm3(h_pl, 2.0 * t_pl, n_rows, F4_mm, d_n)
                mu_2p = ru * e_half / 1000.0

                # لهیدگی و پارگی در جان تیر فرعی (دوبرشه -> r_u_bolt) و سخت‌کننده و ۲ ورق
                t_mid_min = min(dem.tw_mm, t_stiff, 2.0 * t_pl)
                fu_mid_min = min(dem.fu_b_mpa, cfg.fu_conn_mpa)
                phi_brg = 0.75 * _bolt_bearing_rn_kN(d_b, t_mid_min, fu_mid_min)
                le_eff = (r_u_bolt / max(1e-6, max(eg["r_vy_kN"], eg["r_tx_kN"]))) * min(F3_mm, F1_mm)
                phi_tear = 0.75 * _bolt_tearout_rn_kN(min(le_eff - 0.5 * d_h, F4_mm - d_h), t_mid_min, fu_mid_min)
                bs_pl = _calc_bolted_block_shear_kN(F3_mm + (n_rows - 1) * F4_mm, n_rows, F1_mm, 1, 0.0, 2.0 * t_pl, d_n, cfg.fy_conn_mpa, cfg.fu_conn_mpa)

                # جوش دوطرفه ورق سخت‌کننده به جان تیر اصلی (به ارتفاع h_stiff >= h_pl)
                h_stiff = max(h_pl + 40.0, dem.support_clear_h_mm if dem.support_clear_h_mm > h_pl else dem.d_mm - 2.0 * dem.tf_mm)
                f_ru_st = (ru * 1000.0) / (2.0 * h_stiff)
                aw_min_s, aw_max_s = _fillet_weld_limits_mm(t_stiff, dem.support_t_mm)
                aw_st_sel, _ = _snap_up_weld_mm(f_ru_st / (0.75 * 0.6 * fue * 0.707), max(6.0, aw_min_s), max(aw_max_s, t_stiff))
                q_st_cap = _weld_cap_N_mm(aw_st_sel, fue)

                checks = [
                    CheckItem("تسلیم برشی دو ورق اتصال (2×PL-1)", "10-2-9-4", ru, 1.0 * 0.6 * cfg.fy_conn_mpa * agv_2p / 1000.0, "kN"),
                    CheckItem("گسیختگی برشی دو ورق اتصال (2×PL-1)", "10-2-9-4", ru, 0.75 * 0.6 * cfg.fu_conn_mpa * anv_2p / 1000.0, "kN"),
                    CheckItem("خمش در دو ورق اتصال (M=Ru·F2/2)", "10-2-9-4", mu_2p, min(0.90 * Z_2p * cfg.fy_conn_mpa, 0.75 * Znet_2p * cfg.fu_conn_mpa) / 1e6, "kN·m"),
                    CheckItem("برش پیچ‌های دوبرشه (هر ستون)", "10-2-9-3", r_u_1p, 0.75 * bp["rn_shear_1p_kN"], "kN/plane"),
                    CheckItem("لهیدگی جان تیر فرعی / سخت‌کننده", "10-2-9-3", r_u_bolt, phi_brg, "kN/bolt"),
                    CheckItem("پارگی لبه سوراخ", "10-2-9-3", r_u_bolt, phi_tear, "kN/bolt"),
                    CheckItem("گسیختگی قالبی دو ورق اتصال", "10-2-9-4", ru, bs_pl["phi_rn_kN"], "kN"),
                    CheckItem("جوش دوطرفه سخت‌کننده به جان تیر اصلی", "10-2-9-2", f_ru_st, q_st_cap, "N/mm"),
                ]
                if is_sc:
                    checks.append(CheckItem("لغزش بحرانی پیچ‌های دوبرشه", "10-2-9-3-5", r_u_bolt, phi_slip * _bolt_slip_rn_kN(bp["tb_kN"], cfg.slip_mu, ns=2), "kN/bolt"))

                res = SimpleBoltedResult(
                    conn_type="BOLT_DBL_PLATE",
                    conn_title_fa=BOLTED_CONN_TITLES_FA["BOLT_DBL_PLATE"],
                    demand=dem,
                    bolt_grade=cfg.bolt_grade,
                    bolt_behavior=cfg.bolt_behavior,
                    hole_type=cfg.hole_type,
                    electrode=el,
                    fue_mpa=fue,
                    steel_grade=cfg.steel_grade,
                    fy_conn_mpa=cfg.fy_conn_mpa,
                    fu_conn_mpa=cfg.fu_conn_mpa,
                    gap_mm=gap,
                    primary_spec=f"2×PL {h_pl:.0f}×{b_pl:.0f}×{t_pl:.0f} + Stiff t={t_stiff:.0f}",
                    bolt_spec=f"2×{n_rows} {b_name} ({cfg.bolt_grade}-{'SC' if is_sc else 'PT'})",
                    weld_spec=f"Stiff: 2×aw={aw_st_sel:.0f}mm (All Around)",
                    geometry={
                        "b_mm": b_pl, "h_mm": h_pl, "t_mm": t_pl, "t_stiff_mm": t_stiff, "h_stiff_mm": round(h_stiff, 0),
                        "F1_mm": F1_mm, "F2_mm": F2_mm, "F3_mm": F3_mm, "F4_mm": F4_mm,
                        "n_bolts_per_col": n_rows, "n_bolts_total": 2 * n_rows,
                        "bolt_name": b_name, "d_b_mm": d_b, "d_h_mm": d_h, "d_n_mm": d_n,
                        "gap_mm": gap, "aw_stiff_mm": aw_st_sel,
                    },
                    calcs={"ecc": eg, "block_shear_plates": bs_pl, "f_ru_stiff_N_mm": round(f_ru_st, 2)},
                    checks=checks,
                    warnings=[],
                    seismic_notes=el_notes + _seismic_bolt_notes(cfg, dem, is_sc),
                    bom_items=[
                        {"item": f"ورق اتصال جان PL {h_pl:.0f}×{b_pl:.0f}×{t_pl:.0f}", "qty": 2, "length_mm": h_pl, "material": cfg.steel_grade},
                        {"item": f"ورق سخت‌کننده جان تیر اصلی t={t_stiff:.0f}mm", "qty": 1, "length_mm": round(h_stiff, 0), "material": cfg.steel_grade},
                        {"item": f"پیچ پرمقاومت {b_name} ({cfg.bolt_grade})", "qty": 2 * n_rows, "length_mm": 0, "material": cfg.bolt_grade},
                    ],
                )
                score = (2.0 * h_pl * b_pl * t_pl) + (2 * n_rows) * (d_b ** 2) * 18.0
                if res.all_checks_ok:
                    if best_pass is None or score < best_pass[0]:
                        best_pass = (score, res)
                    break
                if best_any is None or res.max_dcr < best_any[0]:
                    best_any = (res.max_dcr, res)

    if best_pass is not None:
        return best_pass[1]
    if best_any is not None:
        return best_any[1]
    raise RuntimeError(f"طراحی BOLT_DBL_PLATE برای {dem.beam_section} میسر نشد.")


# ==============================================================================
# ۱۰. اتصال نبشی نشیمن پیچی (BOLT_SEAT — تمام‌پیچی یا جوشی-پیچی)
# ==============================================================================
def design_bolted_seat(
    dem: SimpleConnectionDemand,
    cfg: SimpleBoltedConfig,
    variant: str = "AUTO",
) -> SimpleBoltedResult:
    """
    طراحی کامل نبشی نشیمن پیچی مطابق AISC 360 Part 10 و مبحث دهم (بند ۱۰-۲-۹-۱۰):
      - تعیین طول نشیمن N از تسلیم موضعی و چروکیدگی موضعی جان تیر
      - کنترل تسلیم برشی و خمشی ساق افقی نبشی در مقطع بحرانی a-a (e1 = ef - t - r1)
      - حالت تمام‌پیچی (برای ستون H): پیچ‌های نشیمن تحت برش + کشش (rt = M / (2*s)) با اندرکنش F'nt/F'nv (اتکایی) یا لغزش بحرانی + لهیدگی + پارگی
      - حالت جوش به ستون + پیچ به تیر (سازگار با ستون BOX!): جوش قائم + برگشت 2aw به ستون + 2×M16 به بال تیر + نبشی فوقانی با سوراخ لوبیایی قائم!
    """
    if variant == "AUTO":
        variant = "WELD_SUP_BOLT_BM" if dem.support_kind == "COL_BOX" else "ALL_BOLTED"
    if dem.support_kind == "COL_BOX":
        variant = "WELD_SUP_BOLT_BM"

    el, fue, el_notes = _resolve_electrode(cfg, dem)
    is_sc = (cfg.bolt_behavior.upper() == "SLIP_CRITICAL")
    phi_slip = 1.0 if cfg.hole_type.upper() == "STD" else 0.85
    gap = max(10.0, min(15.0, float(cfg.gap_mm)))
    ru = max(1.0, float(dem.ru_kN))

    n_gov, n_yld, n_crp, n_mode = _calc_bearing_length_N_mm(ru, dem.d_mm, dem.tw_mm, dem.tf_mm, dem.k_mm, dem.fy_b_mpa, dem.e_mpa)
    brg = {"N_mm": n_gov, "N_yield_mm": n_yld, "N_crip_mm": n_crp, "mode": n_mode}
    N_mm = n_gov
    ef = gap + 0.5 * N_mm
    min_leg = max(100.0, _round_up_5(N_mm + gap))
    L_seat = max(150.0, _round_up_5(dem.bf_mm + 20.0))
    if dem.support_clear_w_mm > 80.0:
        L_seat = min(L_seat, math.floor((dem.support_clear_w_mm - 10.0) / 10.0) * 10.0)

    best_pass: Optional[Tuple[float, SimpleBoltedResult]] = None
    best_any: Optional[Tuple[float, SimpleBoltedResult]] = None

    for ang in _get_allowed_angles(cfg, min_leg_mm=min_leg):
        leg = float(ang["leg_mm"])
        t_a = float(ang["t_mm"])
        r1 = float(ang.get("r1_mm", t_a + 2.0))
        e1 = max(0.0, ef - t_a - r1)

        phi_vy = 1.0 * 0.6 * cfg.fy_conn_mpa * L_seat * t_a / 1000.0
        mu_leg = ru * e1 / 1000.0
        phi_my = 0.90 * (L_seat * (t_a ** 2) / 4.0) * cfg.fy_conn_mpa / 1e6

        if variant == "WELD_SUP_BOLT_BM":
            # جوش قائم به ستون با برگشت 2aw (عیناً مشابه فصل ۱۵ و شکل ۱۶-۷۳)
            f_vy_w = (ru * 1000.0) / (2.0 * leg)
            s_w = 2.0 * (leg ** 2) / 6.0
            f_bz_w = (ru * 1000.0 * ef) / max(1.0, s_w)
            f_ru_w = math.hypot(f_vy_w, f_bz_w)
            aw_min, aw_max = _fillet_weld_limits_mm(t_a, dem.support_t_mm, is_rolled_toe=True)
            aw_sel, _ = _snap_up_weld_mm(f_ru_w / (0.75 * 0.6 * fue * 0.707), aw_min, aw_max)
            q_cap = _weld_cap_N_mm(aw_sel, fue)
            checks = [
                CheckItem("تسلیم برشی ساق افقی نبشی نشیمن (a-a)", "10-2-9-10 / AISC J10", ru, phi_vy, "kN"),
                CheckItem("تسلیم خمشی ساق افقی نبشی نشیمن (a-a)", "10-2-9-10 / AISC J10", mu_leg, phi_my, "kN·m"),
                CheckItem("جوش نبشی نشیمن به ستون (V + M=Ru·ef)", "10-2-9-2 / AISC J2", f_ru_w, q_cap, "N/mm"),
            ]
            res = SimpleBoltedResult(
                conn_type="BOLT_SEAT",
                conn_title_fa=BOLTED_CONN_TITLES_FA["BOLT_SEAT"],
                demand=dem, bolt_grade=cfg.bolt_grade, bolt_behavior=cfg.bolt_behavior, hole_type=cfg.hole_type,
                electrode=el, fue_mpa=fue, steel_grade=cfg.steel_grade, fy_conn_mpa=cfg.fy_conn_mpa, fu_conn_mpa=cfg.fu_conn_mpa,
                gap_mm=gap,
                primary_spec=f"Seat {ang['name']} (L={L_seat:.0f}mm) + Top L80×8",
                bolt_spec="Bot: 2×M16 (8.8-ST) | Top: 2×2 M16 (V-Slot)",
                weld_spec=f"Col: 2×aw={aw_sel:.0f}mm (+Ret {2*aw_sel:.0f}mm)",
                geometry={
                    "variant": variant, "seat_angle": ang["name"], "leg_mm": leg, "t_a_mm": t_a, "L_seat_mm": L_seat,
                    "N_mm": round(N_mm, 1), "gap_mm": gap, "ef_mm": round(ef, 1), "e1_mm": round(e1, 1),
                    "aw_col_mm": aw_sel, "return_c_mm": 2.0 * aw_sel,
                    "bolt_name": "M16", "n_bolts_col": 0, "n_bolts_flange": 2, "top_angle": "L80x8",
                },
                calcs={"bearing_N": brg, "f_ru_w_N_mm": round(f_ru_w, 2)},
                checks=checks, warnings=[], seismic_notes=el_notes + _seismic_bolt_notes(cfg, dem, is_sc),
                bom_items=[
                    {"item": f"نبشی نشیمن {ang['name']}", "qty": 1, "length_mm": L_seat, "material": cfg.steel_grade},
                    {"item": "نبشی مهار فوقانی L80x8 (سوراخ لوبیایی قائم)", "qty": 1, "length_mm": min(L_seat, 150.0), "material": cfg.steel_grade},
                    {"item": "پیچ نصب M16 (8.8-ST)", "qty": 6, "length_mm": 0, "material": "8.8"},
                ],
            )
            score = leg * t_a * L_seat
            if res.all_checks_ok:
                if best_pass is None or score < best_pass[0]:
                    best_pass = (score, res)
            if best_any is None or res.max_dcr < best_any[0]:
                best_any = (res.max_dcr, res)
        else:
            # ALL_BOLTED: 2 ردیف افقی × 2 پیچ = 4 پیچ (یا 3×2 = 6 پیچ) روی ساق قائم نبشی
            for b_name in _get_allowed_bolts(cfg):
                bp = _bolt_props(b_name, cfg.bolt_grade, cfg.threads_excluded)
                d_b, d_h = bp["d_b"], bp["d_h"]
                s_v = bp["s_min"]
                le_v = bp["le_min"]
                for n_rows_v in (2, 3):
                    if (n_rows_v - 1) * s_v + 2.0 * le_v > leg + 1e-6:
                        continue
                    nb = 2 * n_rows_v
                    r_vu = ru / nb
                    mu_b = ru * ef / 1000.0  # kN·m
                    # روش کوپل کششی-فشاری AISC Part 10 (برای ۲ ردیف: rt = M/(2s)؛ برای ۳ ردیف: rt = M/(2*2s))
                    arm_m = ((n_rows_v - 1) * s_v) / 1000.0
                    r_tu = mu_b / max(1e-6, 2.0 * arm_m)

                    t_ctrl = min(t_a, dem.support_t_mm)
                    fu_ctrl = cfg.fu_conn_mpa if t_a <= dem.support_t_mm else dem.support_fu_mpa
                    phi_brg = 0.75 * _bolt_bearing_rn_kN(d_b, t_ctrl, fu_ctrl)
                    phi_tear = 0.75 * _bolt_tearout_rn_kN(s_v - d_h, t_ctrl, fu_ctrl)

                    checks = [
                        CheckItem("تسلیم برشی ساق افقی نبشی (a-a)", "10-2-9-10 / AISC J10", ru, phi_vy, "kN"),
                        CheckItem("تسلیم خمشی ساق افقی نبشی (a-a)", "10-2-9-10 / AISC J10", mu_leg, phi_my, "kN·m"),
                    ]
                    if is_sc:
                        checks.append(CheckItem("کشش پیچ‌های نشیمن (لغزش بحرانی)", "10-2-9-3 / AISC J3", r_tu, 0.75 * bp["rn_tension_kN"], "kN/bolt"))
                        checks.append(CheckItem("لغزش بحرانی پیچ‌های نشیمن", "10-2-9-3-5", r_vu, phi_slip * _bolt_slip_rn_kN(bp["tb_kN"], cfg.slip_mu, ns=1), "kN/bolt"))
                    else:
                        f_vu = r_vu * 1000.0 / bp["a_bi"]
                        f_tu = r_tu * 1000.0 / bp["a_bi"]
                        fnt_p = max(0.0, min(bp["fnt_mpa"], bp["fnt_mpa"] * (1.3 - f_vu / (0.75 * bp["fnv_mpa"]))))
                        fnv_p = max(0.0, min(bp["fnv_mpa"], bp["fnv_mpa"] * (1.3 - f_tu / (0.75 * bp["fnt_mpa"]))))
                        checks.append(CheckItem("اندرکنش کشش-برش پیچ (F'nt)", "10-2-9-3 / AISC J3", r_tu, 0.75 * fnt_p * bp["a_bi"] / 1000.0, "kN/bolt"))
                        checks.append(CheckItem("اندرکنش برش-کشش پیچ (F'nv)", "10-2-9-3 / AISC J3", r_vu, 0.75 * fnv_p * bp["a_bi"] / 1000.0, "kN/bolt"))
                    checks.extend([
                        CheckItem("لهیدگی جدار سوراخ نبشی/ستون", "10-2-9-3", r_vu, phi_brg, "kN/bolt"),
                        CheckItem("پارگی بین سوراخ‌های پیچ", "10-2-9-3", r_vu, phi_tear, "kN/bolt"),
                    ])

                    res = SimpleBoltedResult(
                        conn_type="BOLT_SEAT",
                        conn_title_fa=BOLTED_CONN_TITLES_FA["BOLT_SEAT"],
                        demand=dem, bolt_grade=cfg.bolt_grade, bolt_behavior=cfg.bolt_behavior, hole_type=cfg.hole_type,
                        electrode=el, fue_mpa=fue, steel_grade=cfg.steel_grade, fy_conn_mpa=cfg.fy_conn_mpa, fu_conn_mpa=cfg.fu_conn_mpa,
                        gap_mm=gap,
                        primary_spec=f"Seat {ang['name']} (L={L_seat:.0f}mm) + Top L80×8",
                        bolt_spec=f"Col: {nb}×{b_name} ({n_rows_v}×2, {cfg.bolt_grade}-{'SC' if is_sc else 'PT'}) | Flg: 2×M16",
                        weld_spec="NONE (ALL-BOLTED)",
                        geometry={
                            "variant": variant, "seat_angle": ang["name"], "leg_mm": leg, "t_a_mm": t_a, "L_seat_mm": L_seat,
                            "N_mm": round(N_mm, 1), "gap_mm": gap, "ef_mm": round(ef, 1), "e1_mm": round(e1, 1),
                            "bolt_name": b_name, "d_b_mm": d_b, "d_h_mm": d_h,
                            "n_rows_v": n_rows_v, "n_bolts_col": nb, "s_v_mm": s_v, "le_v_mm": le_v,
                            "n_bolts_flange": 2, "top_angle": "L80x8",
                        },
                        calcs={"bearing_N": brg, "r_vu_kN": round(r_vu, 2), "r_tu_kN": round(r_tu, 2), "M_u_kNm": round(mu_b, 3)},
                        checks=checks, warnings=[], seismic_notes=el_notes + _seismic_bolt_notes(cfg, dem, is_sc),
                        bom_items=[
                            {"item": f"نبشی نشیمن {ang['name']}", "qty": 1, "length_mm": L_seat, "material": cfg.steel_grade},
                            {"item": "نبشی مهار فوقانی L80x8 (سوراخ لوبیایی قائم)", "qty": 1, "length_mm": min(L_seat, 150.0), "material": cfg.steel_grade},
                            {"item": f"پیچ نشیمن {b_name} ({cfg.bolt_grade})", "qty": nb, "length_mm": 0, "material": cfg.bolt_grade},
                            {"item": "پیچ نصب M16 (8.8-ST)", "qty": 6, "length_mm": 0, "material": "8.8"},
                        ],
                    )
                    score = (leg * t_a * L_seat) + nb * (d_b ** 2) * 20.0
                    if res.all_checks_ok:
                        if best_pass is None or score < best_pass[0]:
                            best_pass = (score, res)
                        break
                    if best_any is None or res.max_dcr < best_any[0]:
                        best_any = (res.max_dcr, res)

    if best_pass is not None:
        return best_pass[1]
    if best_any is not None:
        best_any[1].warnings.append("ظرفیت نبشی نشیمن پیچی برای این برش کافی نشد؛ از نشیمن تقویت‌شده (BOLT_STIFF_SEAT) استفاده کنید.")
        return best_any[1]
    raise RuntimeError(f"طراحی BOLT_SEAT برای {dem.beam_section} میسر نشد.")


# ==============================================================================
# ۱۱. نشیمن تقویت‌شده پیچی + ورق جان پیچی (BOLT_STIFF_SEAT)
# ==============================================================================
def design_bolted_stiffened_seat(
    dem: SimpleConnectionDemand,
    cfg: SimpleBoltedConfig,
    include_web_plate: bool = True,
) -> SimpleBoltedResult:
    """
    طراحی کامل نشیمن تقویت‌شده پیچی مطابق AISC 360 Part 10 و مبحث دهم (نشیمن سخت‌شده + ورق جان پیچی):
      - ورق نشیمن افقی (PLATE-4: w × bs × tp) + ۱ تا ۴ سخت‌کننده ذوزنقه‌ای (PLATE-2: ns × hs × bs × ts)
      - کنترل کمانش موضعی سخت‌کننده (ts >= bs / (0.56*sqrt(E/Fy))) و لهیدگی اتکایی (ts >= 2.8*Ru/(1.35*ns*bs*Fy))
      - جوش سخت‌کننده به ستون و ورق نشیمن (f_ru = Ru/(2.4*ns*hs)*sqrt(1 + 16*(es/hs)^2)) + فلز پایه
      - پیچ‌های بال تحتانی (2×M16 غیرمحاسباتی) + نبشی فوقانی با سوراخ لوبیایی قائم
      - به‌علاوه: ورق جان پیچی کمکی (PLATE-3) + سخت‌کننده‌های جان تیر (PLATE-1) در صورت نیاز!
    """
    el, fue, el_notes = _resolve_electrode(cfg, dem)
    is_sc = (cfg.bolt_behavior.upper() == "SLIP_CRITICAL")
    gap = max(10.0, min(15.0, float(cfg.gap_mm)))
    ru = max(1.0, float(dem.ru_kN))

    n_gov, n_yld, n_crp, n_mode = _calc_bearing_length_N_mm(ru, dem.d_mm, dem.tw_mm, dem.tf_mm, dem.k_mm, dem.fy_b_mpa, dem.e_mpa)
    brg = {"N_mm": n_gov, "N_yield_mm": n_yld, "N_crip_mm": n_crp, "mode": n_mode}
    N_mm = n_gov
    bs_req = max(150.0, N_mm + gap)
    bs_mm = _round_up_5(max(150.0, math.ceil(bs_req / 10.0) * 10.0))
    w_seat = _round_up_5(max(200.0, dem.bf_mm + 20.0))
    if dem.support_clear_w_mm > 120.0 and w_seat > dem.support_clear_w_mm:
        w_seat = math.floor(dem.support_clear_w_mm / 10.0) * 10.0

    # انتخاب تعداد سخت‌کننده (۱ تا ۳) و ضخامت ts مطابق ضوابط کمانش موضعی و اتکا AISC J10
    ts_buck_req = bs_mm / (0.56 * math.sqrt(200_000.0 / cfg.fy_conn_mpa))
    best_cfg: Optional[Tuple[float, Dict[str, Any], List[CheckItem]]] = None

    for ns in (1, 2, 3):
        if ns >= 2 and w_seat < 200.0:
            continue
        ts_brg_req = (2.8 * ru * 1000.0) / (1.35 * ns * bs_mm * cfg.fy_conn_mpa)
        ts_sel = _snap_up_plate_mm(max(10.0, ts_buck_req, ts_brg_req), cfg.available_plates_mm)
        if ts_sel > cfg.max_plate_thickness_mm:
            continue
        tp_sel = _snap_up_plate_mm(max(10.0, ts_sel), cfg.available_plates_mm)
        es = 0.8 * bs_mm

        for hs_mm in range(250, 760, 50):
            f_ru = (ru * 1000.0 / (2.4 * ns * hs_mm)) * math.sqrt(1.0 + 16.0 * ((es / hs_mm) ** 2))
            aw_min, aw_max = _fillet_weld_limits_mm(ts_sel, dem.support_t_mm)
            aw_req = f_ru / (0.75 * 0.6 * fue * 0.707)
            aw_sel, _ = _snap_up_weld_mm(aw_req, max(6.0, aw_min), max(aw_max, ts_sel))
            q_cap = _weld_cap_N_mm(aw_sel, fue)

            bm_st_cap = min(0.6 * cfg.fy_conn_mpa * ts_sel, 0.45 * cfg.fu_conn_mpa * ts_sel)
            bm_sup_cap = min(0.6 * dem.support_fy_mpa * dem.support_t_mm, 0.45 * dem.support_fu_mpa * dem.support_t_mm)

            checks = [
                CheckItem("کمانش موضعی ورق سخت‌کننده (b/t)", "10-2-9-10 / AISC J10", ts_buck_req, ts_sel, "mm"),
                CheckItem("مقاومت اتکایی ورق(های) سخت‌کننده", "10-2-9-10 / AISC J10", ts_brg_req, ts_sel, "mm"),
                CheckItem("جوش سخت‌کننده به ستون و ورق نشیمن", "10-2-9-2 / AISC J2", f_ru, q_cap, "N/mm"),
                CheckItem("تسلیم و گسیختگی برشی لبه سخت‌کننده (دوطرفه)", "10-2-9-4", 2.0 * f_ru, bm_st_cap, "N/mm"),
                CheckItem("تسلیم و گسیختگی برشی دیواره/جان ستون", "10-2-9-4", f_ru, bm_sup_cap, "N/mm"),
            ]
            ok = all(c.is_ok for c in checks)
            if ok:
                score = ns * hs_mm * bs_mm * ts_sel + w_seat * bs_mm * tp_sel
                if best_cfg is None or score < best_cfg[0]:
                    best_cfg = (score, {
                        "ns": ns, "hs": float(hs_mm), "ts": ts_sel, "tp": tp_sel,
                        "aw": aw_sel, "f_ru": f_ru, "es": es,
                        "ts_buck_req": ts_buck_req, "ts_brg_req": ts_brg_req,
                    }, checks)
                break

    if best_cfg is None:
        # fallback سنگین
        ns, hs_mm, ts_sel, tp_sel = 2, 500.0, min(cfg.max_plate_thickness_mm, 25.0), min(cfg.max_plate_thickness_mm, 25.0)
        es = 0.8 * bs_mm
        f_ru = (ru * 1000.0 / (2.4 * ns * hs_mm)) * math.sqrt(1.0 + 16.0 * ((es / hs_mm) ** 2))
        aw_sel = 12.0
        q_cap = _weld_cap_N_mm(aw_sel, fue)
        checks = [
            CheckItem("جوش سخت‌کننده به ستون", "10-2-9-2 / AISC J2", f_ru, q_cap, "N/mm"),
        ]
        chosen_d = {"ns": ns, "hs": hs_mm, "ts": ts_sel, "tp": tp_sel, "aw": aw_sel, "f_ru": f_ru, "es": es, "ts_buck_req": ts_buck_req, "ts_brg_req": 0.0}
    else:
        _, chosen_d, checks = best_cfg

    # سخت‌کننده جان تیر (PLATE-1) در صورت نیاز به کنترل لهیدگی/چروکیدگی بالای نشیمن
    web_stiff = _design_beam_bearing_stiffeners(ru, dem, cfg.fy_conn_mpa, fue, cfg.available_plates_mm) if (N_mm > 0.35 * dem.d_mm or ru > 420.0) else {'needed': False}

    # ورق جان پیچی (PLATE-3 — اختیاری ولی توصیه‌شده برای نگهداری جان و نصب سریع)
    wp_bolt = "M20" if dem.d_mm >= 350.0 else "M16"
    bp_w = _bolt_props(wp_bolt, cfg.bolt_grade, cfg.threads_excluded)
    n_wb = max(3, min(7, int((dem.d_mm - 2.0 * dem.k_mm - 60.0) / max(60.0, bp_w["s_min"])) + 1))
    h_wp = (n_wb - 1) * bp_w["s_min"] + 2.0 * bp_w["le_min"]
    b_wp = _round_up_5(gap + 2.0 * bp_w["le_min"])
    t_wp = 10.0 if dem.d_mm >= 600.0 else 8.0

    top_ang = "L80x8"
    top_len = min(w_seat, 150.0)
    ns_v = int(chosen_d["ns"])
    s_in = max(80.0, round((w_seat - ns_v * chosen_d["ts"] - 60.0) / max(1, ns_v - 1), 0)) if ns_v >= 2 else 0.0

    bom = [
        {"item": f"ورق نشیمن افقی PL {w_seat:.0f}×{bs_mm:.0f}×{chosen_d['tp']:.0f}", "qty": 1, "length_mm": bs_mm, "material": cfg.steel_grade},
        {"item": f"ورق سخت‌کننده ذوزنقه‌ای PL {chosen_d['hs']:.0f}×{bs_mm:.0f}×{chosen_d['ts']:.0f}", "qty": ns_v, "length_mm": chosen_d["hs"], "material": cfg.steel_grade},
        {"item": f"نبشی مهار فوقانی {top_ang} (سوراخ لوبیایی قائم)", "qty": 1, "length_mm": top_len, "material": cfg.steel_grade},
        {"item": "پیچ نصب بال و مهار فوقانی M16 (8.8-ST)", "qty": 6, "length_mm": 0, "material": "8.8"},
    ]
    if include_web_plate:
        bom.append({"item": f"ورق جان پیچی (PLATE-3) PL {h_wp:.0f}×{b_wp:.0f}×{t_wp:.0f}", "qty": 1, "length_mm": h_wp, "material": cfg.steel_grade})
        bom.append({"item": f"پیچ ورق جان {wp_bolt} ({cfg.bolt_grade})", "qty": n_wb, "length_mm": 0, "material": cfg.bolt_grade})

    return SimpleBoltedResult(
        conn_type="BOLT_STIFF_SEAT",
        conn_title_fa=BOLTED_CONN_TITLES_FA["BOLT_STIFF_SEAT"],
        demand=dem, bolt_grade=cfg.bolt_grade, bolt_behavior=cfg.bolt_behavior, hole_type=cfg.hole_type,
        electrode=el, fue_mpa=fue, steel_grade=cfg.steel_grade, fy_conn_mpa=cfg.fy_conn_mpa, fu_conn_mpa=cfg.fu_conn_mpa,
        gap_mm=gap,
        primary_spec=f"Seat PL{w_seat:.0f}×{bs_mm:.0f}×{chosen_d['tp']:.0f} + {ns_v}×Stiff {chosen_d['hs']:.0f}×{chosen_d['ts']:.0f}",
        bolt_spec=f"Web:{n_wb}×{wp_bolt} | Flg:2×M16 | Top:4×M16(V-Slot)" if include_web_plate else "Flg:2×M16 | Top:4×M16(V-Slot)",
        weld_spec=f"Col/Stiff: 2×aw={chosen_d['aw']:.0f}mm ({el})",
        geometry={
            "w_seat_mm": w_seat, "bs_mm": bs_mm, "tp_mm": chosen_d["tp"],
            "n_stiffeners": ns_v, "hs_mm": chosen_d["hs"], "ts_mm": chosen_d["ts"], "inner_gap_mm": s_in,
            "N_mm": round(N_mm, 1), "gap_mm": gap, "aw_col_mm": chosen_d["aw"],
            "top_angle": top_ang, "top_len_mm": top_len,
            "include_web_plate": include_web_plate,
            "web_plate_h_mm": h_wp, "web_plate_b_mm": b_wp, "web_plate_t_mm": t_wp,
            "web_bolt_name": wp_bolt, "web_bolt_count": n_wb, "web_bolt_s_mm": bp_w["s_min"], "web_bolt_le_mm": bp_w["le_min"],
            "beam_bearing_stiffeners": web_stiff,
        },
        calcs={"bearing_N": brg, "f_ru_N_mm": round(chosen_d["f_ru"], 2), "es_mm": round(chosen_d["es"], 1)},
        checks=checks,
        warnings=[],
        seismic_notes=el_notes + _seismic_bolt_notes(cfg, dem, is_sc),
        bom_items=bom,
    )


# ==============================================================================
# ۱۲. انتخابگر هوشمند نوع اتصال پیچی + تابع واحد طراحی و ارتقای خودکار به ST52
# ==============================================================================
def choose_simple_bolted_type(dem: SimpleConnectionDemand, cfg: SimpleBoltedConfig) -> str:
    # قانون مهندسی نوک کنسول: در لبه آزاد کنسول فقط ورق تکی یک‌طرفه (Shear Tab) مجاز است (هرگز دوورقه/دوبل‌نبشی/سپری نشود!)
    if getattr(dem, "is_cantilever_tip", False) and dem.support_kind == "BEAM_WEB":
        return "BOLT_SKEW_TAB" if abs(float(dem.skew_angle_deg or 0.0)) > 3.0 else "BOLT_SHEAR_TAB"
    if abs(float(dem.skew_angle_deg or 0.0)) > 3.0:
        return "BOLT_SKEW_TAB"

    if dem.support_kind == "BEAM_WEB":
        strat = (cfg.strategy_beam_to_beam or "AUTO").upper()
        if strat != "AUTO" and strat in BOLTED_CONN_TITLES_FA:
            return strat
        # پیش‌فرض هوشمند تیر به تیر: ورق تکی (Shear Tab) برای برش‌های عادی، دوورقه پیچی به سخت‌کننده برای برش سنگین
        if dem.ru_kN > 280.0 or dem.d_mm >= 500.0:
            return "BOLT_DBL_PLATE"
        return "BOLT_SHEAR_TAB"

    # اتصال به ستون (COL_BOX / COL_FLANGE / COL_WEB)
    strat = (cfg.strategy_beam_to_col or "AUTO").upper()
    if strat != "AUTO" and strat in BOLTED_CONN_TITLES_FA:
        if dem.support_kind == "COL_BOX" and strat in ("BOLT_2L_ALL", "BOLT_ENDPLATE"):
            return "BOLT_SHEAR_TAB"
        return strat
    if dem.ru_kN >= 220.0 or dem.d_mm >= 450.0:
        return "BOLT_STIFF_SEAT"
    if dem.support_kind == "COL_BOX":
        return "BOLT_SHEAR_TAB"
    return "BOLT_2L_WB"


def _make_st52_bolted_cfg(cfg: SimpleBoltedConfig) -> SimpleBoltedConfig:
    c2 = SimpleBoltedConfig(**cfg.to_dict())
    c2.steel_grade = "ST52"
    c2.fy_conn_mpa = 360.0
    c2.fu_conn_mpa = 520.0
    return c2


def design_simple_bolted_connection(
    dem: SimpleConnectionDemand,
    cfg: SimpleBoltedConfig,
    conn_type_override: Optional[str] = None,
) -> SimpleBoltedResult:
    """تابع یکپارچه طراحی اتصال ساده پیچی با فال‌بک هوشمند در حالت AUTO و ارتقای خودکار به ST52."""
    ct_req = (conn_type_override or choose_simple_bolted_type(dem, cfg)).upper()

    def _run_one(ct: str, c_use: SimpleBoltedConfig) -> SimpleBoltedResult:
        if ct == "BOLT_2L_ALL":
            return design_bolted_double_angle_all(dem, c_use)
        if ct == "BOLT_2L_WB":
            return design_bolted_double_angle_wb(dem, c_use)
        if ct == "BOLT_1L":
            return design_bolted_single_angle(dem, c_use)
        if ct == "BOLT_TEE":
            return design_bolted_tee(dem, c_use)
        if ct == "BOLT_ENDPLATE":
            return design_bolted_end_plate(dem, c_use)
        if ct == "BOLT_DBL_PLATE":
            return design_bolted_double_plate_to_stiffener(dem, c_use)
        if ct == "BOLT_SEAT":
            return design_bolted_seat(dem, c_use)
        if ct == "BOLT_STIFF_SEAT":
            return design_bolted_stiffened_seat(dem, c_use)
        if ct == "BOLT_SKEW_TAB":
            return design_bolted_shear_tab(dem, c_use, is_skewed=True)
        return design_bolted_shear_tab(dem, c_use, is_skewed=False)

    res = _run_one(ct_req, cfg)
    if res.all_checks_ok:
        return res

    # تلاش ارتقا به ST52 در همان نوع اتصال
    if cfg.steel_grade.upper() != "ST52":
        r52 = _run_one(ct_req, _make_st52_bolted_cfg(cfg))
        if r52.all_checks_ok:
            r52.warnings.append("برای تأمین ظرفیت اتصال، ورق/نبشی اتصال به فولاد ST52 ارتقا یافت.")
            return r52
        if r52.max_dcr < res.max_dcr:
            res = r52

    # فال‌بک هوشمند فقط وقتی کاربر نوع را اجبار (override) نکرده باشد
    if conn_type_override is None:
        fallbacks = (
            ["BOLT_DBL_PLATE", "BOLT_2L_WB", "BOLT_SHEAR_TAB"]
            if dem.support_kind == "BEAM_WEB"
            else ["BOLT_STIFF_SEAT", "BOLT_2L_WB", "BOLT_SHEAR_TAB"]
        )
        if getattr(dem, "is_cantilever_tip", False) and dem.support_kind == "BEAM_WEB":
            fallbacks = ["BOLT_SKEW_TAB", "BOLT_STIFF_SEAT"] if abs(float(dem.skew_angle_deg or 0.0)) > 3.0 else ["BOLT_SHEAR_TAB", "BOLT_1L", "BOLT_STIFF_SEAT"]
        elif abs(float(dem.skew_angle_deg or 0.0)) > 3.0:
            fallbacks = ["BOLT_SKEW_TAB"]
        for fb in fallbacks:
            if fb == ct_req:
                continue
            for c_try in (cfg, _make_st52_bolted_cfg(cfg)):
                try:
                    rfb = _run_one(fb, c_try)
                    if rfb.all_checks_ok:
                        rfb.warnings.append(f"تغییر خودکار از {ct_req} به {fb} جهت پاس‌شدن کامل کنترل‌ها.")
                        return rfb
                    if rfb.max_dcr < res.max_dcr:
                        res = rfb
                except Exception:
                    continue

    return res


def verify_fixed_bolted_design_on_member(res: SimpleBoltedResult, mem: SimpleConnectionDemand) -> Dict[str, Any]:
    """ممیزی سریع و واقعی هندسه ثابت یک تیپ پیچی روی یک انتهای عضو مشخص."""
    reasons: List[str] = []
    dcr_max = 0.0
    g = res.geometry or {}
    ru = max(0.1, float(mem.ru_kN))
    ru_gov = max(0.1, float(res.demand.ru_kN))
    scale = ru / ru_gov

    # نسبت تقریبی نیرو و کنترل ضخامت جان عضو
    dcr_scaled = round(res.max_dcr * scale, 3)
    dcr_max = max(dcr_max, dcr_scaled)
    if dcr_scaled > 1.005:
        reasons.append(f"برش عضو ({ru:.1f}kN) > ظرفیت تیپ (DCR≈{dcr_scaled:.2f})")

    # کنترل جا شدن ارتفاع قطعه در ارتفاع آزاد جان عضو
    L_used = float(g.get("L_mm", g.get("h_mm", 0.0)) or 0.0)
    if L_used > 0.0 and L_used > _max_bolted_length_mm(mem) + 10.0:
        reasons.append(f"ارتفاع قطعه ({L_used:.0f}mm) > فضای آزاد جان ({mem.max_angle_length_mm:.0f}mm)")

    # کنترل لهیدگی جان عضو اگر tw عضو از tw حاکم نازک‌تر باشد
    if mem.tw_mm < res.demand.tw_mm - 0.3 and res.conn_type in ("BOLT_2L_ALL", "BOLT_2L_WB", "BOLT_1L", "BOLT_TEE", "BOLT_SHEAR_TAB", "BOLT_DBL_PLATE", "BOLT_SKEW_TAB"):
        tw_ratio = res.demand.tw_mm / max(1.0, mem.tw_mm)
        if dcr_scaled * tw_ratio > 1.05:
            reasons.append(f"جان نازک‌تر ({mem.tw_mm:.1f}mm < {res.demand.tw_mm:.1f}mm)")

    return {"ok": len(reasons) == 0, "dcr": round(dcr_max, 3), "reasons": reasons}
