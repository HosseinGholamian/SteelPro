# -*- coding: utf-8 -*-
"""
design/simple_welded.py
موتور محاسباتی کامل اتصالات ساده (مفصلی) جوشی به روش LRFD
منطبق با آیین‌نامه AISC 360 (Part 10) و فصول ۱۰-۲ و ۱۰-۳ مبحث دهم مقررات ملی ساختمان (۱۴۰۱):
  ۱. SIMPLE_2L         : اتصال مفصلی با نبشی دوبل در جان (روش بلاجت + کنترل مقایسه سالمون اصلاح‌شده + برش قالبی)
  ۲. SIMPLE_1L         : اتصال مفصلی با نبشی تک در جان (مقطع Cشکل نامتقارن جوش B با کنترل دقیق تک‌تک رئوس واقعی)
  ۳. SIMPLE_TEE        : اتصال مفصلی با سپری جان (½IPE — شرط انعطاف‌پذیری awB >= 5/8*ts برای برش خالص جوش B)
  ۴. SIMPLE_SKEW_TEE   : اتصال مفصلی مورب با سپری ساخته‌شده از ورق (زاویه θ + جوش تمام‌قدرت جان به بال سپری)
  ۵. SIMPLE_SEAT       : اتصال مفصلی با نبشی نشیمن تقویت‌نشده (تسلیم و چروکیدگی جان تیر + روش سالمون + نبشی مهار بالا)
  ۶. SIMPLE_STIFF_SEAT : اتصال مفصلی با نشیمن تقویت‌شده ذوزنقه‌ای (۱ یا ۲ سخت‌کننده + طراحی خودکار سخت‌کننده اتکایی جان تیر)

نکات آیین‌نامه‌ای لرزه‌ای مبحث ۱۰ (فصل ۱۰-۳) لحاظ‌شده در محاسبات:
  - جدول ۱۰-۳-۲-۲: الکترود E70 (Fue=490 MPa) و E80 (Fue=550 MPa) در سیستم‌های باربر لرزه‌ای (و E60=420 MPa برای غیرلرزه‌ای)
  - بند ۱۰-۳-۲-۱۱-۱-ب: عدم مشارکت هم‌زمان پیچ و جوش در یک سمت اتصال
  - بند ۱۰-۳-۴-۲-۶-۲: کنترل الزام قابلیت دوران 0.025 rad برای اتصالات مفصلی در گره‌های مهاربند SCBF/EBF
  - جدول ۱۰-۲-۹-۱: حداقل و حداکثر بعد جوش گوشه بر اساس ضخامت قطعات
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from design.base import CheckItem


# ==============================================================================
# ۱. کاتالوگ‌های دقیق مهندسی (الکترود مبحث ۱۰، نبشی‌ها و نیم‌تیرآهن‌های سپری)
# ==============================================================================
SIMPLE_ELECTRODE_FUE_MPA: Dict[str, float] = {
    "E60": 420.0,   # مطابق AISC 360 (فقط برای اعضای غیرباربر لرزه‌ای)
    "E70": 490.0,   # مطابق جدول ۱۰-۳-۲-۲ مبحث ۱۰ (حداقل تنش کششی نهایی 490 MPa)
    "E80": 550.0,   # مطابق جدول ۱۰-۳-۲-۲ مبحث ۱۰ (حداقل تنش کششی نهایی 550 MPa)
}

SIMPLE_ANGLE_CATALOG: List[Dict[str, Any]] = [
    {"name": "L50x5",   "leg_mm": 50.0,  "t_mm": 5.0,  "r1_mm": 7.0,  "kg_m": 3.77},
    {"name": "L60x6",   "leg_mm": 60.0,  "t_mm": 6.0,  "r1_mm": 8.0,  "kg_m": 5.42},
    {"name": "L70x7",   "leg_mm": 70.0,  "t_mm": 7.0,  "r1_mm": 9.0,  "kg_m": 7.38},
    {"name": "L80x8",   "leg_mm": 80.0,  "t_mm": 8.0,  "r1_mm": 10.0, "kg_m": 9.63},
    {"name": "L90x9",   "leg_mm": 90.0,  "t_mm": 9.0,  "r1_mm": 11.0, "kg_m": 12.20},
    {"name": "L100x8",  "leg_mm": 100.0, "t_mm": 8.0,  "r1_mm": 12.0, "kg_m": 12.20},
    {"name": "L100x10", "leg_mm": 100.0, "t_mm": 10.0, "r1_mm": 12.0, "kg_m": 15.00},
    {"name": "L120x10", "leg_mm": 120.0, "t_mm": 10.0, "r1_mm": 13.0, "kg_m": 18.20},
    {"name": "L120x12", "leg_mm": 120.0, "t_mm": 12.0, "r1_mm": 13.0, "kg_m": 21.60},
    {"name": "L150x12", "leg_mm": 150.0, "t_mm": 12.0, "r1_mm": 16.0, "kg_m": 27.30},
    {"name": "L150x15", "leg_mm": 150.0, "t_mm": 15.0, "r1_mm": 16.0, "kg_m": 33.80},
]

# نیمرخ‌های سپری حاصل از برش IPE به دو نیمه (½IPE): (name, d_tee_mm, bf_mm, tf_mm, ts_mm, k_mm, k1_mm, kg_m)
HALF_IPE_TEE_CATALOG: List[Dict[str, Any]] = [
    {"name": "1/2 IPE160", "d_mm": 80.0,  "bf_mm": 82.0,  "tf_mm": 7.4,  "ts_mm": 5.0,  "k_mm": 16.4, "k1_mm": 11.5, "kg_m": 7.90},
    {"name": "1/2 IPE180", "d_mm": 90.0,  "bf_mm": 91.0,  "tf_mm": 8.0,  "ts_mm": 5.3,  "k_mm": 17.0, "k1_mm": 11.7, "kg_m": 9.40},
    {"name": "1/2 IPE200", "d_mm": 100.0, "bf_mm": 100.0, "tf_mm": 8.5,  "ts_mm": 5.6,  "k_mm": 20.5, "k1_mm": 14.8, "kg_m": 11.20},
    {"name": "1/2 IPE220", "d_mm": 110.0, "bf_mm": 110.0, "tf_mm": 9.2,  "ts_mm": 5.9,  "k_mm": 21.2, "k1_mm": 15.0, "kg_m": 13.10},
    {"name": "1/2 IPE240", "d_mm": 120.0, "bf_mm": 120.0, "tf_mm": 9.8,  "ts_mm": 6.2,  "k_mm": 24.8, "k1_mm": 18.1, "kg_m": 15.35},
    {"name": "1/2 IPE270", "d_mm": 135.0, "bf_mm": 135.0, "tf_mm": 10.2, "ts_mm": 6.6,  "k_mm": 25.2, "k1_mm": 18.3, "kg_m": 18.05},
    {"name": "1/2 IPE300", "d_mm": 150.0, "bf_mm": 150.0, "tf_mm": 10.7, "ts_mm": 7.1,  "k_mm": 25.7, "k1_mm": 18.6, "kg_m": 21.10},
]

STANDARD_PLATES_MM: List[float] = [6.0, 8.0, 10.0, 12.0, 15.0, 20.0, 25.0, 30.0, 35.0, 40.0]


def _fillet_weld_limits_mm(t_part1_mm: float, t_part2_mm: float, is_rolled_toe: bool = False) -> Tuple[float, float]:
    """
    حداقل و حداکثر بعد جوش گوشه (mm) مطابق جدول ۱۰-۲-۹-۱ مبحث ۱۰ و AISC 360:
      - aw_min بر اساس ضخامت قطعه نازک‌تر (جدول ۱۰-۲-۹-۱)
      - aw_max: برای ضخامت < 6mm برابر t؛ برای ضخامت >= 6mm برابر t - 2mm
        (برای لبۀ نبشی نوردشده با ضخامت 6mm، مطابق AISC 360 تا 5mm/6mm مجاز است)
    """
    t_min = max(3.0, min(t_part1_mm, t_part2_mm))
    t_max = max(t_part1_mm, t_part2_mm)
    if t_min <= 6.0:
        aw_min = 4.0  # حداقل عملیاتی کارگاهی (حذف جوش‌های 3mm در اسکلت ساختمانی)
    elif t_min <= 12.0:
        aw_min = 5.0
    elif t_min <= 20.0:
        aw_min = 6.0
    else:
        aw_min = 8.0
    if t_max >= 8.0 and t_min >= 5.0:
        aw_min = max(aw_min, 5.0)

    t_edge = max(3.0, t_part1_mm)
    if t_edge < 6.0:
        aw_max = t_edge
    elif is_rolled_toe and abs(t_edge - 6.0) < 0.2:
        aw_max = 5.0
    else:
        aw_max = max(aw_min, t_edge - 2.0)
    aw_min = min(aw_min, aw_max)
    return aw_min, aw_max


def _snap_up_plate_mm(t_req_mm: float, available: Optional[List[float]] = None) -> float:
    avail = sorted(set(available or STANDARD_PLATES_MM))
    for t in avail:
        if t >= t_req_mm - 1e-6:
            return float(t)
    return float(avail[-1]) if avail else math.ceil(t_req_mm)


def _snap_up_weld_mm(aw_req: float, aw_min: float, aw_max: float) -> Tuple[float, bool]:
    """گرد کردن بعد جوش به اعداد استاندارد کارگاهی (mm): 3, 4, 5, 6, 8, 10, 12, 14, 16."""
    std_welds = [3.0, 4.0, 5.0, 6.0, 8.0, 10.0, 12.0, 14.0, 16.0, 18.0, 20.0, 22.0, 24.0, 26.0, 28.0, 30.0]
    target = max(aw_req, aw_min)
    for w in std_welds:
        if w >= target - 1e-6:
            return w, (w <= aw_max + 1e-6)
    return math.ceil(target), False


def _calc_bearing_length_N_mm(
    ru_kN: float,
    d_mm: float,
    tw_mm: float,
    tf_mm: float,
    k_mm: float,
    fy_mpa: float,
    e_mpa: float = 200_000.0,
) -> Tuple[float, float, float, str]:
    """
    محاسبه حداقل طول تماس نشیمن N (mm) مطابق بند ۱۰-۲-۹-۱۰ مبحث ۱۰ و AISC J10 (LRFD):
      ۱) تسلیم موضعی جان تیر: N_y = Ru/(Fy*tw) - 2.5*k >= k
      ۲) چروکیدگی موضعی جان تیر: بررسی هر دو شاخه N/d <= 0.2 و N/d > 0.2
    برگشت: (N_gov_mm, N_yield_mm, N_crip_mm, governing_mode)
    """
    ru_N = ru_kN * 1000.0
    n_yield_raw = (ru_N / max(1e-6, fy_mpa * tw_mm)) - 2.5 * k_mm
    n_yield = max(k_mm, n_yield_raw)

    # ضریب مشترک چروکیدگی جان تیر
    term = (ru_N / max(1e-6, 0.30 * (tw_mm ** 2))) * math.sqrt(tw_mm / max(1e-6, e_mpa * fy_mpa * tf_mm)) - 1.0
    tf_tw_15 = (tf_mm / max(1e-6, tw_mm)) ** 1.5

    n_crip_low = (d_mm / 3.0) * term * tf_tw_15
    if n_crip_low <= 0.20 * d_mm:
        n_crip = max(k_mm, n_crip_low)
    else:
        n_crip_high = (d_mm / 4.0) * (term * tf_tw_15 + 0.20)
        n_crip = max(k_mm, n_crip_high)

    n_gov = max(k_mm, n_yield, n_crip)
    if n_crip > n_yield + 1e-3 and n_crip > k_mm + 1e-3:
        mode = "چروکیدگی موضعی جان تیر"
    elif n_yield > k_mm + 1e-3:
        mode = "تسلیم موضعی جان تیر"
    else:
        mode = "حداقل آیین‌نامه‌ای (k)"
    return round(n_gov, 2), round(n_yield, 2), round(n_crip, 2), mode


def _calc_block_shear_coped_kN(
    h_block_mm: float,
    l_block_mm: float,
    tw_mm: float,
    fy_mpa: float,
    fu_mpa: float,
    ubs: float = 1.0,
) -> Dict[str, float]:
    """
    کنترل گسیختگی قالبی (Block Shear) در تیرهایی که بال فوقانی آن‌ها بریده می‌شود (بند ۱۰-۲-۹-۴ مبحث ۱۰ / AISC J4.3):
      Rn = min(0.6*Fy*Agv, 0.6*Fu*Anv) + Ubs*Fu*Ant  |  phi = 0.75 (LRFD)
    """
    agv = h_block_mm * tw_mm
    anv = agv
    ant = l_block_mm * tw_mm
    v_yield = 0.6 * fy_mpa * agv / 1000.0
    v_rupt = 0.6 * fu_mpa * anv / 1000.0
    t_rupt = ubs * fu_mpa * ant / 1000.0
    rn = min(v_yield, v_rupt) + t_rupt
    phi_rn = 0.75 * rn
    return {
        "h_block_mm": round(h_block_mm, 1),
        "l_block_mm": round(l_block_mm, 1),
        "Agv_mm2": round(agv, 1),
        "Ant_mm2": round(ant, 1),
        "v_yield_kN": round(v_yield, 2),
        "v_rupt_kN": round(v_rupt, 2),
        "t_rupt_kN": round(t_rupt, 2),
        "Rn_kN": round(rn, 2),
        "phi_Rn_kN": round(phi_rn, 2),
    }


def _calc_c_weld_props(L_mm: float, b_hor_mm: float, gap_mm: float) -> Dict[str, float]:
    """
    مشخصات هندسی خط جوش Cشکل متقارن (جوش A روی جان تیر — ضخامت گلوی واحد):
      - فرمول اصلاح‌شده مرکز هندسی (رفع غلط تایپی رابطه ۱۵-۱۱۳ کتاب):
          x_bar = (2 * b_hor * (b_hor / 2)) / (L + 2 * b_hor) = b_hor^2 / (L + 2 * b_hor)
    """
    aw = L_mm + 2.0 * b_hor_mm
    x_bar = (b_hor_mm ** 2) / max(1e-6, aw)
    ixw = (L_mm ** 3) / 12.0 + 2.0 * b_hor_mm * ((0.5 * L_mm) ** 2)
    iyw = (
        L_mm * (x_bar ** 2)
        + 2.0 * (b_hor_mm ** 3) / 12.0
        + 2.0 * b_hor_mm * ((0.5 * b_hor_mm - x_bar) ** 2)
    )
    jw = ixw + iyw
    e1 = b_hor_mm + gap_mm - x_bar  # = a - x_bar (فاصله افقی مرکز هندسی تا بر تکیه‌گاه)
    return {
        "L_mm": round(L_mm, 1),
        "b_hor_mm": round(b_hor_mm, 1),
        "gap_mm": round(gap_mm, 1),
        "x_bar_mm": round(x_bar, 2),
        "Aw_mm": round(aw, 2),
        "Ixw_mm3": round(ixw, 1),
        "Iyw_mm3": round(iyw, 1),
        "Jw_mm3": round(jw, 1),
        "e1_mm": round(e1, 2),
    }


# ==============================================================================
# ۲. ساختارهای داده ورودی و خروجی اتصالات ساده جوشی
# ==============================================================================
@dataclass
class SimpleWeldedConfig:
    """تنظیمات کاربری طراحی و تیپ‌بندی اتصالات مفصلی جوشی."""
    strategy_beam_to_col: str = "AUTO"        # AUTO | SIMPLE_2L | SIMPLE_SEAT | SIMPLE_STIFF_SEAT | SIMPLE_1L | SIMPLE_TEE
    strategy_beam_to_beam: str = "AUTO"       # AUTO | SIMPLE_2L | SIMPLE_1L | SIMPLE_TEE
    strategy_skewed: str = "SIMPLE_SKEW_TEE"  # SIMPLE_SKEW_TEE | SIMPLE_2L
    electrode: str = "E70"                    # E60 | E70 | E80 (در سیستم باربر لرزه‌ای حداقل E70 طبق جدول ۱۰-۳-۲-۲)
    steel_grade: str = "ST37"                 # ST37 | ST52
    fy_conn_mpa: float = 240.0
    fu_conn_mpa: float = 370.0
    gap_mm: float = 15.0                      # بادخور استاندارد ۱۰ تا ۲۰ mm
    weld_b_method: str = "BLODGETT"           # BLODGETT (اصلی AISC) | SALMON_MOD
    min_shear_mode: str = "MAX_WITH_CAPACITY_PCT"  # ETABS_ONLY | CAPACITY_PCT_ONLY | MAX_WITH_CAPACITY_PCT
    min_shear_capacity_pct: float = 0.50      # حداقل ۵۰٪ ظرفیت برشی/خمشی تیر در نبود یا کوچکی نیروی ETABS
    allowed_angles: List[str] = field(default_factory=list)  # خالی = همه نبشی‌های کاتالوگ
    available_plates_mm: List[float] = field(default_factory=lambda: list(STANDARD_PLATES_MM))
    max_plate_thickness_mm: float = 40.0
    force_ratio_merge_tol: float = 0.20
    max_types_per_group: int = 1
    seismic_project: bool = True              # رعایت الزامات فصل ۱۰-۳ (الکترود E70، یادداشت دوران 0.025rad مهاربند)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class SimpleConnectionDemand:
    """مشخصات کامل هندسی، توپولوژیکی و بارگذاری یک انتهای مفصلی تیر."""
    beam_name: str
    beam_label: str
    story: str
    end_tag: str                              # "I" | "J"
    beam_section: str
    d_mm: float
    bf_mm: float
    tf_mm: float
    tw_mm: float
    k_mm: float = 0.0
    fy_b_mpa: float = 240.0
    fu_b_mpa: float = 370.0
    e_mpa: float = 200_000.0
    is_builtup: bool = False
    beam_span_m: float = 5.0

    # مشخصات تکیه‌گاه (ستون یا تیر اصلی)
    support_kind: str = "COL_FLANGE"          # COL_FLANGE | COL_WEB | COL_BOX | BEAM_WEB
    support_name: str = ""
    support_label: str = ""
    support_section: str = ""
    support_t_mm: float = 12.0                # ضخامت بال/جان ستون یا جان تیر اصلی
    support_clear_h_mm: float = 0.0           # ارتفاع آزاد جان تیر اصلی یا ستون
    support_clear_w_mm: float = 260.0         # عرض قابل‌دسترس روی بال/جان ستون
    support_d_mm: float = 0.0                 # عمق کل تکیه‌گاه (تیر اصلی یا ستون) برای نمایش دقیق ۳بعدی
    support_bf_mm: float = 0.0                # عرض بال تکیه‌گاه (mm)
    support_tf_mm: float = 0.0                # ضخامت بال تکیه‌گاه (mm)
    support_fy_mpa: float = 240.0
    support_fu_mpa: float = 370.0

    # وضعیت برش بال فوقانی (تیر فرعی به تیر اصلی هم‌تراز)، مورب بودن و مجاورت با مهاربند
    is_coped_top: bool = False
    cope_depth_mm: float = 0.0
    cope_length_mm: float = 0.0
    skew_angle_deg: float = 0.0               # 0 = عمود، >3 = مورب
    is_two_sided_web: bool = False            # اتصال هم‌زمان از دو طرف جان تکیه‌گاه
    in_braced_bay: bool = False               # گره دارای مهاربند SCBF/EBF (بند ۱۰-۳-۴-۲-۶-۲)
    is_cantilever_tip: bool = False           # انتهای آزاد تیر کنسول (الزام اتصال یک‌طرفه بدون بیرون‌زدگی)

    # نیروی طراحی
    ru_kN: float = 80.0                       # نیروی برشی طرح LRFD (kN)
    pu_axial_kN: float = 0.0                  # نیروی محوری احتمالی (kN)
    demand_source: str = "ETABS_LRFD"         # ETABS_LRFD | CAPACITY_PCT | MANUAL

    def __post_init__(self) -> None:
        if self.k_mm <= 0.0:
            self.k_mm = round(self.tf_mm + (6.0 if self.is_builtup else 11.0), 1)
        if self.is_coped_top:
            if self.cope_depth_mm <= 0.0:
                tf_ref = max(self.tf_mm, self.support_tf_mm)
                self.cope_depth_mm = max(30.0, round(tf_ref + 18.0, 1))
            if self.cope_length_mm <= 0.0:
                p_proj = max(45.0, 0.5 * max(0.0, self.support_bf_mm - self.support_t_mm)) if self.support_bf_mm > 0.0 else (0.5 * self.bf_mm + 15.0)
                ang = abs(float(self.skew_angle_deg or 0.0))
                if ang > 3.0:
                    th = math.radians(min(72.0, ang))
                    c_len = ((p_proj + 22.0) + 0.5 * self.bf_mm * math.sin(th)) / max(0.28, math.cos(th))
                else:
                    c_len = p_proj + 22.0 - 15.0
                self.cope_length_mm = max(75.0, round(c_len, 1))

    @property
    def max_angle_length_mm(self) -> float:
        """حداکثر ارتفاع مجاز نبشی یا سپری روی جان تیر."""
        if self.is_coped_top:
            usable = self.d_mm - self.cope_depth_mm - self.k_mm - 12.0
        elif self.is_builtup:
            usable = (self.d_mm - 2.0 * self.tf_mm) - 2.0 * 6.0 - 20.0
        else:
            usable = self.d_mm - 2.0 * self.k_mm
        if self.support_kind == "BEAM_WEB" and self.support_clear_h_mm > 60.0:
            usable = min(usable, self.support_clear_h_mm - 20.0)
        return max(80.0, math.floor(usable / 10.0) * 10.0)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class SimpleWeldedResult:
    """خروجی کامل و استاندارد یک اتصال ساده جوشی (آماده برای UI، ۳بعدی، Word OMML، Excel و DXF)."""
    conn_type: str                            # SIMPLE_2L | SIMPLE_1L | SIMPLE_TEE | SIMPLE_SKEW_TEE | SIMPLE_SEAT | SIMPLE_STIFF_SEAT
    conn_title_fa: str
    demand: SimpleConnectionDemand
    electrode: str
    fue_mpa: float
    steel_grade: str
    fy_conn_mpa: float
    fu_conn_mpa: float
    gap_mm: float

    # خلاصه قطعه اصلی و جوش‌ها (جهت نمایش سریع در جدول تیپ‌ها و Schedule اتوکد)
    primary_spec: str                         # مثلاً "2L 80×8 (L=160mm)" یا "PL 240×200×15 + 1×Stiff 350×15"
    weld_spec: str                            # مثلاً "A: aw=5mm | B: aw=6mm (+Ret 12mm)"
    geometry: Dict[str, Any] = field(default_factory=dict)
    calcs: Dict[str, Any] = field(default_factory=dict)
    checks: List[CheckItem] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    seismic_notes: List[str] = field(default_factory=list)
    bom_items: List[Dict[str, Any]] = field(default_factory=list)

    type_id: str = ""                         # توسط موتور تیپ‌بندی پر می‌شود (مثلاً S2L-T1)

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
            "support_dims": {"d_mm": self.demand.support_d_mm, "bf_mm": self.demand.support_bf_mm, "tf_mm": self.demand.support_tf_mm, "support_clear_h_mm": self.demand.support_clear_h_mm, "support_t_mm": self.demand.support_t_mm, "support_clear_w_mm": self.demand.support_clear_w_mm},
            "support_kind": self.demand.support_kind,
            "support_section": self.demand.support_section,
            "is_coped_top": self.demand.is_coped_top,
            "skew_angle_deg": self.demand.skew_angle_deg,
            "ru_kN": round(self.demand.ru_kN, 2),
            "demand_source": self.demand.demand_source,
            "electrode": self.electrode,
            "steel_grade": self.steel_grade,
            "gap_mm": self.gap_mm,
            "primary_spec": self.primary_spec,
            "weld_spec": self.weld_spec,
            "max_dcr": self.max_dcr,
            "all_checks_ok": self.all_checks_ok,
            "geometry": self.geometry,
            "calcs": self.calcs,
            "checks": [c.to_dict() for c in self.checks],
            "warnings": list(self.warnings),
            "seismic_notes": list(self.seismic_notes),
            "bom_items": list(self.bom_items),
        }


# ==============================================================================
# ۳. ابزارهای مشترک کنترل لرزه‌ای و انتخاب کاتالوگ نبشی/الکترود
# ==============================================================================
def _min_angle_for_beam(dem: SimpleConnectionDemand) -> Tuple[float, float]:
    """حداقل ساق و ضخامت اجرایی نبشی جان متناسب با عمق تیر و ضخامت جان (ضابطه کارگاهی و AISC Part 10)."""
    d = dem.d_mm
    tw = dem.tw_mm
    if d >= 550.0:
        return 100.0, max(10.0, min(12.0, tw))
    if d >= 380.0:
        return 90.0, max(8.0, min(10.0, tw))
    if d >= 260.0:
        return 80.0, max(8.0, min(10.0, tw))
    return 60.0, 6.0


def _get_allowed_angles(cfg: SimpleWeldedConfig, min_leg_mm: float = 50.0) -> List[Dict[str, Any]]:
    allowed_set = set(a.upper().replace(" ", "") for a in (cfg.allowed_angles or []))
    out = []
    for p in SIMPLE_ANGLE_CATALOG:
        if p["leg_mm"] < min_leg_mm - 1e-6:
            continue
        if allowed_set and p["name"].upper().replace(" ", "") not in allowed_set:
            continue
        out.append(p)
    return out or [p for p in SIMPLE_ANGLE_CATALOG if p["leg_mm"] >= min_leg_mm - 1e-6]


def _resolve_electrode(cfg: SimpleWeldedConfig, dem: SimpleConnectionDemand) -> Tuple[str, float, List[str]]:
    el = (cfg.electrode or "E70").upper()
    fue = SIMPLE_ELECTRODE_FUE_MPA.get(el, 490.0)
    notes: List[str] = []
    if cfg.seismic_project and dem.in_braced_bay and el == "E60":
        notes.append("توجه لرزه‌ای (جدول ۱۰-۳-۲-۲ مبحث ۱۰): در گره‌های سیستم باربر جانبی لرزه‌ای، مصرف الکترود E70 یا E80 الزامی است.")
    if dem.in_braced_bay:
        notes.append("الزام مهاربند SCBF/EBF (بند ۱۰-۳-۴-۲-۶-۲ مبحث ۱۰): اتصال ساده باید حداقل 0.025 رادیان قابلیت دوران آزاد داشته باشد و پیچ و جوش در یک سمت هم‌زمان مشارکت نکنند.")
    return el, fue, notes


def _weld_cap_N_mm(aw_mm: float, fue_mpa: float, phi: float = 0.75) -> float:
    """مقاومت طراحی واحد طول جوش گوشه (N/mm) به روش LRFD: phi * 0.6 * Fue * 0.707 * aw."""
    return phi * 0.6 * fue_mpa * 0.707 * aw_mm


# ==============================================================================
# ۴. تیپ ۱: اتصال مفصلی با نبشی دوبل در جان (SIMPLE_2L — AISC 360 Part 10)
# ==============================================================================
def design_double_angle_web(
    dem: SimpleConnectionDemand,
    cfg: SimpleWeldedConfig,
    angle_override: Optional[str] = None,
    length_override_mm: float = 0.0,
) -> SimpleWeldedResult:
    el, fue, seis_notes = _resolve_electrode(cfg, dem)
    fy_a, fu_a = cfg.fy_conn_mpa, cfg.fu_conn_mpa
    gap = max(10.0, min(25.0, float(cfg.gap_mm)))
    ru = max(1.0, float(dem.ru_kN))
    l_max = dem.max_angle_length_mm

    min_leg_b, min_t_b = _min_angle_for_beam(dem)
    cands_all = _get_allowed_angles(cfg, min_leg_mm=min_leg_b)
    cands = [p for p in cands_all if p["t_mm"] >= min_t_b - 1e-6] or cands_all
    if angle_override:
        ov = angle_override.upper().replace(" ", "")
        cands = [p for p in SIMPLE_ANGLE_CATALOG if p["name"].upper().replace(" ", "") == ov] or cands

    best: Optional[Tuple[float, SimpleWeldedResult]] = None
    last_res: Optional[SimpleWeldedResult] = None

    for prof in cands:
        a_leg = prof["leg_mm"]
        t_a = prof["t_mm"]
        if a_leg <= gap + 20.0:
            continue
        b_hor = a_leg - gap

        # بازه طول‌های کاندیدا (مضرب ۱۰mm از نصف ارتفاع آزاد تا l_max)
        if length_override_mm > 0.0:
            l_list = [length_override_mm]
        else:
            min_ratio = 0.60 if dem.d_mm >= 450.0 else 0.55
            l_start = max(100.0, math.ceil((min_ratio * l_max) / 10.0) * 10.0)
            l_start = min(l_start, l_max)
            l_list = []
            lv = l_start
            while lv <= l_max + 1e-6:
                l_list.append(lv)
                lv += 20.0
            if not l_list or abs(l_list[-1] - l_max) > 1.0:
                l_list.append(l_max)

        for L_mm in l_list:
            checks: List[CheckItem] = []
            warns: List[str] = []

            # گام ۱: کنترل برش قائم در دو نبشی (phi = 1.0)
            vu_one = 0.5 * ru
            rn_shear_one = 0.6 * fy_a * L_mm * t_a / 1000.0
            checks.append(CheckItem(
                "تسلیم برشی قائم نبشی‌های دوبل (2L)", "10-2-9-4 / AISC J4",
                round(vu_one, 2), round(rn_shear_one, 2), "kN",
                f"Vu/2={vu_one:.1f} ≤ 1.0×0.6×{fy_a:.0f}×{L_mm:.0f}×{t_a:.0f}",
            ))

            # گام ۲: جوش A (روی جان تیر — برش Vu/2 + پیچش Tu = Vu/2 * e1)
            cw = _calc_c_weld_props(L_mm, b_hor, gap)
            tu_a_Nmm = vu_one * 1000.0 * cw["e1_mm"]
            f_vy = (vu_one * 1000.0) / cw["Aw_mm"]
            f_tx = (tu_a_Nmm * (0.5 * L_mm)) / cw["Jw_mm3"]
            f_ty = (tu_a_Nmm * (b_hor - cw["x_bar_mm"])) / cw["Jw_mm3"]
            f_ruA = math.hypot(f_tx, f_vy + f_ty)

            awA_req = f_ruA / _weld_cap_N_mm(1.0, fue)
            awA_min, awA_max = _fillet_weld_limits_mm(t_a, dem.tw_mm, is_rolled_toe=True)
            awA_sel, awA_lim_ok = _snap_up_weld_mm(awA_req, awA_min, awA_max)
            cap_A = _weld_cap_N_mm(awA_sel, fue)
            checks.append(CheckItem(
                f"جوش A متصل به جان تیر (awA={awA_sel:.0f}mm)", "10-2-9-2 / AISC J2",
                round(f_ruA, 2), round(cap_A, 2), "N/mm",
                f"f_ruA=√({f_tx:.1f}²+({f_vy:.1f}+{f_ty:.1f})²)={f_ruA:.1f} ≤ φFw·0.707·aw",
                passed=(f_ruA <= cap_A + 1e-6) and awA_lim_ok,
            ))

            # گام ۳: جوش B متصل به تکیه‌گاه (روش اصلی بلاجت + مقایسه سالمون اصلاح‌شده)
            e2 = a_leg
            f_ruB_blodgett = (ru * 1000.0 / (2.0 * L_mm)) * math.sqrt(1.0 + 12.96 * (e2 ** 2) / (L_mm ** 2))
            f_ruB_salmon = (ru * 1000.0 / (2.0 * L_mm)) * math.sqrt(1.0 + 20.25 * (cw["e1_mm"] ** 2) / (L_mm ** 2))
            f_ruB = f_ruB_salmon if cfg.weld_b_method.upper() == "SALMON_MOD" else f_ruB_blodgett

            awB_req = f_ruB / _weld_cap_N_mm(1.0, fue)
            awB_min, awB_max = _fillet_weld_limits_mm(t_a, dem.support_t_mm, is_rolled_toe=True)
            awB_sel, awB_lim_ok = _snap_up_weld_mm(awB_req, awB_min, awB_max)
            cap_B = _weld_cap_N_mm(awB_sel, fue)

            # برگشت افقی فوقانی جوش B: 2*awB <= c <= min(4*awB, b/2)
            c_ret = 2.0 * awB_sel
            c_ret_max = min(4.0 * awB_sel, 0.5 * a_leg)
            ret_ok = c_ret <= c_ret_max + 1e-6
            checks.append(CheckItem(
                f"جوش B متصل به تکیه‌گاه ({cfg.weld_b_method} — awB={awB_sel:.0f}mm + برگشت {c_ret:.0f}mm)",
                "10-2-9-2 / AISC J2",
                round(f_ruB, 2), round(cap_B, 2), "N/mm",
                f"f_ruB={f_ruB:.1f} N/mm (Blodgett={f_ruB_blodgett:.1f}, Salmon={f_ruB_salmon:.1f}) | c={c_ret:.0f}≤{c_ret_max:.0f}",
                passed=(f_ruB <= cap_B + 1e-6) and awB_lim_ok and ret_ok,
            ))

            # گام ۴: کنترل تسلیم و گسیختگی برشی در لبۀ نبشی‌ها
            f_edge = max(f_ruA, f_ruB)
            cap_ang_y = 0.6 * fy_a * t_a
            cap_ang_r = 0.45 * fu_a * t_a
            checks.append(CheckItem("تسلیم برشی فلز پایه لبه نبشی", "10-2-9-4", round(f_edge, 2), round(cap_ang_y, 2), "N/mm"))
            checks.append(CheckItem("گسیختگی برشی فلز پایه لبه نبشی", "10-2-9-4", round(f_edge, 2), round(cap_ang_r, 2), "N/mm"))

            # گام ۵: کنترل تسلیم و گسیختگی برشی در جان تیر (جوش گوشه دوطرفه => 2 * f_ruA)
            f_web = 2.0 * f_ruA
            cap_web_y = 0.6 * dem.fy_b_mpa * dem.tw_mm
            cap_web_r = 0.45 * dem.fu_b_mpa * dem.tw_mm
            checks.append(CheckItem("تسلیم برشی جان تیر (دوطرفه 2·f_ruA)", "10-2-9-4", round(f_web, 2), round(cap_web_y, 2), "N/mm"))
            checks.append(CheckItem("گسیختگی برشی جان تیر (دوطرفه 2·f_ruA)", "10-2-9-4", round(f_web, 2), round(cap_web_r, 2), "N/mm"))

            # گام ۵-ب: کنترل فلز پایه تکیه‌گاه در محل جوش B (یک‌طرفه یا دوطرفه در جان)
            sup_mult = 2.0 if (dem.is_two_sided_web and dem.support_kind in ("BEAM_WEB", "COL_WEB")) else 1.0
            f_sup = sup_mult * f_ruB
            cap_sup_y = 0.6 * dem.support_fy_mpa * dem.support_t_mm
            cap_sup_r = 0.45 * dem.support_fu_mpa * dem.support_t_mm
            checks.append(CheckItem(
                f"برش فلز پایه تکیه‌گاه ({'دوطرفه' if sup_mult > 1 else 'یک‌طرفه'})", "10-2-9-4",
                round(f_sup, 2), round(min(cap_sup_y, cap_sup_r), 2), "N/mm",
            ))

            # گام ۶: کنترل گسیختگی قالبی (Block Shear) در تیر با برش بال فوقانی (Coped)
            bs_data: Optional[Dict[str, float]] = None
            if dem.is_coped_top:
                h_blk = L_mm + 15.0  # فاصله از لبه برش بال تا پایین خط جوش
                bs_data = _calc_block_shear_coped_kN(h_blk, b_hor, dem.tw_mm, dem.fy_b_mpa, dem.fu_b_mpa)
                checks.append(CheckItem(
                    "گسیختگی قالبی جان تیر بریده‌شده (Block Shear)", "10-2-9-4 / AISC J4.3",
                    round(ru, 2), bs_data["phi_Rn_kN"], "kN",
                    f"Agv={bs_data['Agv_mm2']}mm², Ant={bs_data['Ant_mm2']}mm² -> φRn={bs_data['phi_Rn_kN']}kN",
                ))

            # تولید BOM قطعه (۲ عدد نبشی + طول جوش)
            wt_angles_kg = round(2.0 * prof["kg_m"] * (L_mm / 1000.0), 2)
            weld_len_A_m = round(2.0 * (L_mm + 2.0 * b_hor) / 1000.0, 3)
            weld_len_B_m = round(2.0 * (L_mm + c_ret) / 1000.0, 3)

            res = SimpleWeldedResult(
                conn_type="SIMPLE_2L",
                conn_title_fa="اتصال مفصلی با نبشی دوبل در جان (2L)",
                demand=dem, electrode=el, fue_mpa=fue,
                steel_grade=cfg.steel_grade, fy_conn_mpa=fy_a, fu_conn_mpa=fu_a, gap_mm=gap,
                primary_spec=f"2×{prof['name']} (L={L_mm:.0f}mm)",
                weld_spec=f"A: aw={awA_sel:.0f}mm | B: aw={awB_sel:.0f}mm (+Ret {c_ret:.0f}mm)",
                geometry={
                    "angle_profile": prof["name"], "leg_mm": a_leg, "t_mm": t_a, "L_mm": L_mm,
                    "gap_mm": gap, "b_hor_mm": b_hor,
                    "awA_mm": awA_sel, "awB_mm": awB_sel, "return_c_mm": c_ret,
                    "is_coped_top": dem.is_coped_top, "cope_depth_mm": dem.cope_depth_mm, "cope_length_mm": dem.cope_length_mm,
                },
                calcs={
                    "weld_A": {**cw, "VuA_kN": round(vu_one, 2), "TuA_kNm": round(tu_a_Nmm / 1e6, 3), "f_vy": round(f_vy, 2), "f_Tx": round(f_tx, 2), "f_Ty": round(f_ty, 2), "f_ruA": round(f_ruA, 2), "awA_req_mm": round(awA_req, 2), "awA_min_mm": awA_min, "awA_max_mm": awA_max},
                    "weld_B": {"method": cfg.weld_b_method, "e2_mm": e2, "f_ruB_blodgett": round(f_ruB_blodgett, 2), "f_ruB_salmon": round(f_ruB_salmon, 2), "f_ruB": round(f_ruB, 2), "awB_req_mm": round(awB_req, 2), "awB_min_mm": awB_min, "awB_max_mm": awB_max, "c_ret_mm": c_ret, "c_ret_max_mm": c_ret_max},
                    "block_shear": bs_data,
                },
                checks=checks, warnings=warns, seismic_notes=list(seis_notes),
                bom_items=[
                    {"item": f"Angle {prof['name']}", "qty": 2, "length_mm": L_mm, "weight_kg": wt_angles_kg, "category": "ANGLE"},
                    {"item": f"Fillet Weld A ({el}, aw={awA_sel:.0f}mm)", "qty": 1, "length_m": weld_len_A_m, "category": "WELD"},
                    {"item": f"Fillet Weld B ({el}, aw={awB_sel:.0f}mm)", "qty": 1, "length_m": weld_len_B_m, "category": "WELD"},
                ],
            )
            last_res = res
            if res.all_checks_ok:
                score = wt_angles_kg + 0.15 * (awA_sel + awB_sel)
                if best is None or score < best[0]:
                    best = (score, res)
                break  # کوچک‌ترین L قبول برای این پروفیل نبشی

    if best is not None:
        return best[1]
    assert last_res is not None
    last_res.warnings.append("نبشی دوبل جان با ابعاد موجود پاسخگوی برش موردنظر نیست؛ از نشیمن تقویت‌شده یا افزایش ارتفاع تیر استفاده کنید.")
    return last_res


# ==============================================================================
# ۵. تیپ ۲: اتصال مفصلی با نبشی تک در جان (SIMPLE_1L — AISC 360 Part 10)
# ==============================================================================
def design_single_angle_web(
    dem: SimpleConnectionDemand,
    cfg: SimpleWeldedConfig,
    angle_override: Optional[str] = None,
    length_override_mm: float = 0.0,
    top_return_override_mm: float = 0.0,
) -> SimpleWeldedResult:
    el, fue, seis_notes = _resolve_electrode(cfg, dem)
    fy_a, fu_a = cfg.fy_conn_mpa, cfg.fu_conn_mpa
    gap = max(10.0, min(25.0, float(cfg.gap_mm)))
    ru = max(1.0, float(dem.ru_kN))
    l_max = dem.max_angle_length_mm

    cands = _get_allowed_angles(cfg, min_leg_mm=60.0)
    if angle_override:
        ov = angle_override.upper().replace(" ", "")
        cands = [p for p in SIMPLE_ANGLE_CATALOG if p["name"].upper().replace(" ", "") == ov] or cands

    best: Optional[Tuple[float, SimpleWeldedResult]] = None
    last_res: Optional[SimpleWeldedResult] = None

    for prof in cands:
        a_leg = prof["leg_mm"]
        t_a = prof["t_mm"]
        if a_leg <= gap + 20.0:
            continue
        b_hor = a_leg - gap

        if length_override_mm > 0.0:
            l_list = [length_override_mm]
        else:
            l_start = min(l_max, max(100.0, math.ceil((0.55 * l_max) / 10.0) * 10.0))
            l_list = []
            lv = l_start
            while lv <= l_max + 1e-6:
                l_list.append(lv)
                lv += 20.0
            if not l_list or abs(l_list[-1] - l_max) > 1.0:
                l_list.append(l_max)

        for L_mm in l_list:
            checks: List[CheckItem] = []
            warns: List[str] = []

            # گام ۱: کنترل برش قائم در نبشی تک (phi = 1.0)
            rn_shear = 0.6 * fy_a * L_mm * t_a / 1000.0
            checks.append(CheckItem("تسلیم برشی قائم نبشی تک (1L)", "10-2-9-4 / AISC J4", round(ru, 2), round(rn_shear, 2), "kN"))

            # گام ۲: جوش A (روی جان تیر — کل بار Ru و پیچش Tu = Ru * eA)
            cwA = _calc_c_weld_props(L_mm, b_hor, gap)
            tuA_Nmm = ru * 1000.0 * cwA["e1_mm"]
            fvyA = (ru * 1000.0) / cwA["Aw_mm"]
            fTxA = (tuA_Nmm * (0.5 * L_mm)) / cwA["Jw_mm3"]
            fTyA = (tuA_Nmm * (b_hor - cwA["x_bar_mm"])) / cwA["Jw_mm3"]
            f_ruA = math.hypot(fTxA, fvyA + fTyA)

            awA_req = f_ruA / _weld_cap_N_mm(1.0, fue)
            awA_min, awA_max = _fillet_weld_limits_mm(t_a, dem.tw_mm, is_rolled_toe=True)
            awA_sel, awA_lim_ok = _snap_up_weld_mm(awA_req, awA_min, awA_max)
            cap_A = _weld_cap_N_mm(awA_sel, fue)
            checks.append(CheckItem(
                f"جوش A متصل به جان تیر (awA={awA_sel:.0f}mm)", "10-2-9-2 / AISC J2",
                round(f_ruA, 2), round(cap_A, 2), "N/mm",
                passed=(f_ruA <= cap_A + 1e-6) and awA_lim_ok,
            ))

            # گام ۳: جوش B متصل به تکیه‌گاه (مقطع Cشکل نامتقارن شکل ۱۵-۱۳۳: قائم L + برگشت بالا b_ret + ساق پایین کامل a_leg)
            awB_min, awB_max = _fillet_weld_limits_mm(t_a, dem.support_t_mm, is_rolled_toe=True)
            b_ret = top_return_override_mm if top_return_override_mm > 0.0 else min(4.0 * awB_max, max(2.0 * awB_min, min(0.5 * a_leg, 3.0 * awB_min)))

            awB_len = b_ret + a_leg + L_mm
            xb_B = (b_ret * (0.5 * b_ret) + a_leg * (0.5 * a_leg)) / awB_len
            yb_B = (L_mm * (0.5 * L_mm) + b_ret * L_mm) / awB_len
            ix_B = (
                (L_mm ** 3) / 12.0 + L_mm * ((0.5 * L_mm - yb_B) ** 2)
                + b_ret * ((L_mm - yb_B) ** 2)
                + a_leg * (yb_B ** 2)
            )
            iy_B = (
                L_mm * (xb_B ** 2)
                + (b_ret ** 3) / 12.0 + b_ret * ((0.5 * b_ret - xb_B) ** 2)
                + (a_leg ** 3) / 12.0 + a_leg * ((0.5 * a_leg - xb_B) ** 2)
            )
            jw_B = ix_B + iy_B
            eB = a_leg + 0.5 * dem.tw_mm - xb_B
            tuB_Nmm = ru * 1000.0 * eB
            fvyB = (ru * 1000.0) / awB_len

            # محاسبه دقیق تنش برآیند روی تک‌تک رئوس واقعی خط جوش (رفع خطای کتاب در گام ۵ تحلیل تنش رئوس خط جوش!)
            # بار Ru رو به پایین در سمت راست (+x) => پیچش ساعت‌گرد:
            #   در نقطه (px, py) با dx = px - xb_B و dy = py - yb_B:
            #   مؤلفه قائم پیچش: fTy = +Tu * dx / Jw (در سمت راست رو به پایین هم‌جهت با fvyB)
            #   مؤلفه افقی پیچش: fTx = +Tu * dy / Jw
            corner_stresses = []
            for cname, px, py in [
                ("پایین-راست (a,0)", a_leg, 0.0),
                ("بالا-راست (b_ret,L)", b_ret, L_mm),
                ("بالا-چپ (0,L)", 0.0, L_mm),
                ("پایین-چپ (0,0)", 0.0, 0.0),
            ]:
                dx = px - xb_B
                dy = py - yb_B
                f_tx_pt = (tuB_Nmm * abs(dy)) / jw_B
                f_ty_pt = (tuB_Nmm * dx) / jw_B
                f_res_pt = math.hypot(f_tx_pt, fvyB + f_ty_pt)
                corner_stresses.append((f_res_pt, cname, dx, dy, f_tx_pt, f_ty_pt))

            f_ruB, crit_corner, crit_dx, crit_dy, crit_fTx, crit_fTy = max(corner_stresses, key=lambda it: it[0])
            awB_req = f_ruB / _weld_cap_N_mm(1.0, fue)
            awB_sel, awB_lim_ok = _snap_up_weld_mm(awB_req, awB_min, awB_max)
            # تطبیق b_ret نهایی با شرط 2*awB <= b_ret <= 4*awB
            if top_return_override_mm <= 0.0:
                b_ret = max(2.0 * awB_sel, min(4.0 * awB_sel, b_ret))
            ret_ok = (2.0 * awB_sel - 1e-6 <= b_ret <= 4.0 * awB_sel + 1e-6)
            cap_B = _weld_cap_N_mm(awB_sel, fue)
            checks.append(CheckItem(
                f"جوش B نامتقارن متصل به تکیه‌گاه (awB={awB_sel:.0f}mm، برگشت {b_ret:.0f}mm)",
                "10-2-9-2 / AISC J2",
                round(f_ruB, 2), round(cap_B, 2), "N/mm",
                f"گوشه بحرانی: {crit_corner} | f_ruB={f_ruB:.1f} N/mm ≤ {cap_B:.1f}",
                passed=(f_ruB <= cap_B + 1e-6) and awB_lim_ok and ret_ok,
            ))

            # گام ۴ تا ۶: کنترل تسلیم و گسیختگی برشی فلز پایه در محل جوش A (جان تیر و لبه نبشی — یک‌طرفه) و جوش B
            t_gov_A = min(t_a, dem.tw_mm)
            fy_gov_A = dem.fy_b_mpa if dem.tw_mm <= t_a else fy_a
            fu_gov_A = dem.fu_b_mpa if dem.tw_mm <= t_a else fu_a
            checks.append(CheckItem("تسلیم برشی فلز پایه محل جوش A (یک‌طرفه)", "10-2-9-4", round(f_ruA, 2), round(0.6 * fy_gov_A * t_gov_A, 2), "N/mm"))
            checks.append(CheckItem("گسیختگی برشی فلز پایه محل جوش A (یک‌طرفه)", "10-2-9-4", round(f_ruA, 2), round(0.45 * fu_gov_A * t_gov_A, 2), "N/mm"))

            sup_mult = 2.0 if (dem.is_two_sided_web and dem.support_kind in ("BEAM_WEB", "COL_WEB")) else 1.0
            cap_B_ang = min(0.6 * fy_a * t_a, 0.45 * fu_a * t_a)
            cap_B_sup = min(0.6 * dem.support_fy_mpa * dem.support_t_mm, 0.45 * dem.support_fu_mpa * dem.support_t_mm) / sup_mult
            checks.append(CheckItem("برش فلز پایه محل جوش B (نبشی / تکیه‌گاه)", "10-2-9-4", round(f_ruB, 2), round(min(cap_B_ang, cap_B_sup), 2), "N/mm"))

            # گام ۷: کنترل گسیختگی قالبی در تیر بریده‌شده
            bs_data: Optional[Dict[str, float]] = None
            if dem.is_coped_top:
                h_blk = L_mm + 15.0
                bs_data = _calc_block_shear_coped_kN(h_blk, b_hor, dem.tw_mm, dem.fy_b_mpa, dem.fu_b_mpa)
                checks.append(CheckItem("گسیختگی قالبی جان تیر بریده‌شده (Block Shear)", "10-2-9-4 / AISC J4.3", round(ru, 2), bs_data["phi_Rn_kN"], "kN"))

            wt_kg = round(prof["kg_m"] * (L_mm / 1000.0), 2)
            res = SimpleWeldedResult(
                conn_type="SIMPLE_1L",
                conn_title_fa="اتصال مفصلی با نبشی تک در جان (1L)",
                demand=dem, electrode=el, fue_mpa=fue,
                steel_grade=cfg.steel_grade, fy_conn_mpa=fy_a, fu_conn_mpa=fu_a, gap_mm=gap,
                primary_spec=f"1×{prof['name']} (L={L_mm:.0f}mm)",
                weld_spec=f"A: aw={awA_sel:.0f}mm | B: aw={awB_sel:.0f}mm (+Ret {b_ret:.0f}mm +Bot)",
                geometry={
                    "angle_profile": prof["name"], "leg_mm": a_leg, "t_mm": t_a, "L_mm": L_mm,
                    "gap_mm": gap, "b_hor_mm": b_hor,
                    "awA_mm": awA_sel, "awB_mm": awB_sel, "return_b_mm": b_ret,
                    "is_coped_top": dem.is_coped_top, "cope_depth_mm": dem.cope_depth_mm, "cope_length_mm": dem.cope_length_mm,
                },
                calcs={
                    "weld_A": {**cwA, "VuA_kN": round(ru, 2), "TuA_kNm": round(tuA_Nmm / 1e6, 3), "f_vy": round(fvyA, 2), "f_Tx": round(fTxA, 2), "f_Ty": round(fTyA, 2), "f_ruA": round(f_ruA, 2), "awA_req_mm": round(awA_req, 2)},
                    "weld_B": {"x_bar_mm": round(xb_B, 2), "y_bar_mm": round(yb_B, 2), "Aw_mm": round(awB_len, 1), "Ixw_mm3": round(ix_B, 1), "Iyw_mm3": round(iy_B, 1), "Jw_mm3": round(jw_B, 1), "eB_mm": round(eB, 2), "TuB_kNm": round(tuB_Nmm / 1e6, 3), "crit_corner": crit_corner, "f_vy": round(fvyB, 2), "f_Tx": round(crit_fTx, 2), "f_Ty": round(crit_fTy, 2), "f_ruB": round(f_ruB, 2), "awB_req_mm": round(awB_req, 2), "b_ret_mm": b_ret},
                    "block_shear": bs_data,
                },
                checks=checks, warnings=warns, seismic_notes=list(seis_notes),
                bom_items=[
                    {"item": f"Angle {prof['name']}", "qty": 1, "length_mm": L_mm, "weight_kg": wt_kg, "category": "ANGLE"},
                    {"item": f"Fillet Weld A ({el}, aw={awA_sel:.0f}mm)", "qty": 1, "length_m": round((L_mm + 2 * b_hor) / 1000.0, 3), "category": "WELD"},
                    {"item": f"Fillet Weld B ({el}, aw={awB_sel:.0f}mm)", "qty": 1, "length_m": round(awB_len / 1000.0, 3), "category": "WELD"},
                ],
            )
            last_res = res
            if res.all_checks_ok:
                score = wt_kg + 0.15 * (awA_sel + awB_sel)
                if best is None or score < best[0]:
                    best = (score, res)
                break

    if best is not None:
        return best[1]
    assert last_res is not None
    last_res.warnings.append("نبشی تک جان پاسخگوی برش نیست؛ به نبشی دوبل جان (2L) یا سپری جان تغییر دهید.")
    return last_res


# ==============================================================================
# ۶. تیپ ۳ و ۴: اتصال مفصلی با سپری جان (½IPE) و سپری مورب ورقی (AISC 360 Part 10)
# ==============================================================================
def design_tee_web(
    dem: SimpleConnectionDemand,
    cfg: SimpleWeldedConfig,
    skew_override_deg: Optional[float] = None,
    tee_override: Optional[str] = None,
    length_override_mm: float = 0.0,
) -> SimpleWeldedResult:
    """
    طراحی اتصال مفصلی با سپری جان:
      - حالت عمود (|skew| <= 3°): سپری ½IPE استاندارد (AISC 360 Part 10)
      - حالت مورب (|skew| > 3°): سپری ساخته‌شده از دو ورق با زاویه θ + جوش دوطرفه تمام‌قدرت جان به بال (اتصال مورب AISC)
    شرط انعطاف‌پذیری AISC برای طراحی جوش B فقط در برابر برش خالص:
      awB >= awB_flex = min(1.085*(Fy/Fue)*(tf^2/b)*(b^2/L^2 + 2), 5/8 * ts)  +  برگشت بالای 2*awB بدون جوش پایین
    """
    el, fue, seis_notes = _resolve_electrode(cfg, dem)
    fy_t, fu_t = cfg.fy_conn_mpa, cfg.fu_conn_mpa
    ru = max(1.0, float(dem.ru_kN))
    skew_deg = abs(float(skew_override_deg if skew_override_deg is not None else dem.skew_angle_deg))
    is_skew = skew_deg > 3.0
    gap = max(15.0, float(cfg.gap_mm)) if not is_skew else max(15.0, float(cfg.gap_mm))
    l_max = dem.max_angle_length_mm

    # لیست کاندیداها
    if is_skew:
        # سپری ساخته‌شده از دو ورق: (bf_mm, tf_mm, ts_mm, overlap_mm)
        cands = []
        min_ts_sk = 10.0 if dem.d_mm >= 550.0 else (8.0 if dem.d_mm >= 360.0 else 6.0)
        for ts in [t for t in (cfg.available_plates_mm or STANDARD_PLATES_MM) if min_ts_sk <= t <= 25.0]:
            for bf_p, ov_p in [(100.0, 80.0), (120.0, 90.0), (140.0, 100.0), (160.0, 120.0)]:
                cands.append({
                    "name": f"SkewTee PL{bf_p:.0f}×{ts:.0f}",
                    "bf_mm": bf_p, "tf_mm": ts, "ts_mm": ts,
                    "overlap_mm": ov_p, "k1_mm": ts * 0.5 + 6.0, "is_builtup_tee": True,
                })
    else:
        cands = [dict(p, is_builtup_tee=False) for p in HALF_IPE_TEE_CATALOG]
        if not tee_override:
            # برای تیرورق‌های عمیق/سنگین (مثل JB90/PG100 روی BEAM_WEB)، افزودن سپری‌های ساخته‌شده از ورق (برش خالص B!)
            for ts_p in [t for t in (cfg.available_plates_mm or STANDARD_PLATES_MM) if 10.0 <= t <= 35.0]:
                for bf_p, d_p in [(160.0, 120.0), (200.0, 150.0), (240.0, 190.0)]:
                    cands.append({
                        "name": f"BuiltUpTee PL{bf_p:.0f}×{ts_p:.0f}",
                        "d_mm": d_p, "bf_mm": bf_p, "tf_mm": ts_p, "ts_mm": ts_p,
                        "k1_mm": ts_p * 0.5 + 6.0, "is_builtup_tee": True,
                        "kg_m": round((bf_p * ts_p + d_p * ts_p) * 7.85e-3, 2),
                    })
        else:
            ov = tee_override.upper().replace(" ", "")
            cands = [p for p in cands if p["name"].upper().replace(" ", "") == ov] or cands

    best: Optional[Tuple[float, SimpleWeldedResult]] = None
    last_res: Optional[SimpleWeldedResult] = None

    for prof in cands:
        bf_t = prof["bf_mm"]
        tf_t = prof["tf_mm"]
        ts_t = prof["ts_mm"]
        k1_t = prof["k1_mm"]

        if is_skew:
            th_rad = math.radians(min(60.0, skew_deg))
            b_hor = prof["overlap_mm"]
            # طول کل تیغه مایل مطابق اتصال مورب AISC: overlap + gap_eff + ts / cos(theta)
            l_stem_total = b_hor + gap + (ts_t / max(0.5, math.cos(th_rad)))
            gap_eff = l_stem_total - b_hor
        else:
            d_tee = prof["d_mm"]
            b_hor = d_tee - gap
            if b_hor < 40.0:
                continue
            l_stem_total = d_tee
            gap_eff = gap

        if length_override_mm > 0.0:
            l_list = [length_override_mm]
        else:
            l_start = min(l_max, max(100.0, math.ceil((0.55 * l_max) / 10.0) * 10.0))
            l_list = []
            lv = l_start
            while lv <= l_max + 1e-6:
                l_list.append(lv)
                lv += 20.0
            if not l_list or abs(l_list[-1] - l_max) > 1.0:
                l_list.append(l_max)

        for L_mm in l_list:
            checks: List[CheckItem] = []
            warns: List[str] = []

            # گام ۱: کنترل تسلیم برشی قائم در جان سپری (phi = 1.0)
            vn_stem = 0.6 * fy_t * L_mm * ts_t / 1000.0
            checks.append(CheckItem("تسلیم برشی قائم جان سپری", "10-2-9-4 / AISC J4", round(ru, 2), round(vn_stem, 2), "kN"))

            # گام ۲: جوش B متصل به تکیه‌گاه (برش خالص روی 2*L به شرط تامین awB >= awB_flex)
            b_flange_clear = max(15.0, 0.5 * (bf_t - 2.0 * k1_t))
            awB_flex_exact = 1.085 * (fy_t / fue) * ((tf_t ** 2) / b_flange_clear) * ((b_flange_clear / L_mm) ** 2 + 2.0)
            awB_flex_cons = (5.0 / 8.0) * ts_t
            awB_flex_min = min(awB_flex_exact, awB_flex_cons) if not is_skew else awB_flex_cons

            awB_min_code, awB_max = _fillet_weld_limits_mm(tf_t, dem.support_t_mm, is_rolled_toe=not is_skew)
            awB_floor = max(awB_min_code, awB_flex_min)

            f_uB = (ru * 1000.0) / (2.0 * L_mm)
            awB_req_strength = f_uB / _weld_cap_N_mm(1.0, fue)
            awB_sel, awB_lim_ok = _snap_up_weld_mm(max(awB_req_strength, awB_floor), awB_floor, awB_max)
            cap_B = _weld_cap_N_mm(awB_sel, fue)
            c_ret = 2.0 * awB_sel
            checks.append(CheckItem(
                f"جوش B سپری به تکیه‌گاه (برش خالص، awB={awB_sel:.0f}mm ≥ flex {awB_flex_min:.2f}mm)",
                "10-2-9-2 / AISC Part 10",
                round(f_uB, 2), round(cap_B, 2), "N/mm",
                f"f_uB={f_uB:.1f} N/mm | برگشت فوقانی c=2·awB={c_ret:.0f}mm (بدون جوش پایین)",
                passed=(f_uB <= cap_B + 1e-6) and awB_lim_ok and (awB_sel >= awB_flex_min - 1e-6),
            ))

            # گام ۲-ب (در سپری مورب ورقی): جوش گوشه دوطرفه تمام‌قدرت جان سپری به بال آن
            aw_stem_to_flange = 0.0
            if is_skew or prof.get("is_builtup_tee"):
                aws_req = (1.0 * 0.6 * fy_t * ts_t) / (2.0 * _weld_cap_N_mm(1.0, fue))
                aws_min, aws_max = _fillet_weld_limits_mm(ts_t, tf_t, is_rolled_toe=False)
                aw_stem_to_flange, aws_ok = _snap_up_weld_mm(aws_req, aws_min, aws_max)
                checks.append(CheckItem(
                    f"جوش تمام‌قدرت دوطرفه جان به بال سپری {'مورب' if is_skew else 'ورقی'} (2×aw={aw_stem_to_flange:.0f}mm)",
                    "10-2-9-2 / AISC J2",
                    round(0.6 * fy_t * ts_t, 1), round(2.0 * _weld_cap_N_mm(aw_stem_to_flange, fue), 1), "N/mm",
                    passed=aws_ok and (2.0 * _weld_cap_N_mm(aw_stem_to_flange, fue) >= 0.6 * fy_t * ts_t - 1e-3),
                ))

            # گام ۳: فلز پایه در محل جوش B (بال سپری و تکیه‌گاه — با لحاظ دو صفحه برش مقاوم در جان تکیه‌گاه مطابق AISC Manual)
            t_sup_eff = dem.support_t_mm * (1.0 if dem.is_two_sided_web else (2.0 if dem.support_kind in ("BEAM_WEB", "COL_WEB") else 1.0))
            cap_B_fl = min(0.6 * fy_t * tf_t, 0.45 * fu_t * tf_t)
            cap_B_sup = min(0.6 * dem.support_fy_mpa * t_sup_eff, 0.45 * dem.support_fu_mpa * t_sup_eff)
            checks.append(CheckItem("برش فلز پایه محل جوش B (بال سپری / تکیه‌گاه)", "10-2-9-4", round(f_uB, 2), round(min(cap_B_fl, cap_B_sup), 2), "N/mm"))

            # گام ۴: جوش A روی جان تیر (برش Ru + پیچش Tu = Ru * e1)
            cwA = _calc_c_weld_props(L_mm, b_hor, gap_eff)
            tuA_Nmm = ru * 1000.0 * cwA["e1_mm"]
            fvyA = (ru * 1000.0) / cwA["Aw_mm"]
            fTxA = (tuA_Nmm * (0.5 * L_mm)) / cwA["Jw_mm3"]
            fTyA = (tuA_Nmm * (b_hor - cwA["x_bar_mm"])) / cwA["Jw_mm3"]
            f_ruA = math.hypot(fTxA, fvyA + fTyA)

            awA_req = f_ruA / _weld_cap_N_mm(1.0, fue)
            awA_min, awA_max = _fillet_weld_limits_mm(ts_t, dem.tw_mm, is_rolled_toe=not prof.get("is_builtup_tee", is_skew))
            awA_sel, awA_lim_ok = _snap_up_weld_mm(awA_req, awA_min, awA_max)
            cap_A = _weld_cap_N_mm(awA_sel, fue)
            checks.append(CheckItem(
                f"جوش A متصل به جان تیر (awA={awA_sel:.0f}mm)", "10-2-9-2 / AISC J2",
                round(f_ruA, 2), round(cap_A, 2), "N/mm",
                passed=(f_ruA <= cap_A + 1e-6) and awA_lim_ok,
            ))

            # گام ۵: فلز پایه در محل جوش A (کنترل دقیق هر دو: جان سپری ts و جان تیر tw — رفع جاافتادگی کنترل فلز پایه جان سپری!)
            cap_stem_y, cap_stem_r = 0.6 * fy_t * ts_t, 0.45 * fu_t * ts_t
            cap_web_y, cap_web_r = 0.6 * dem.fy_b_mpa * dem.tw_mm, 0.45 * dem.fu_b_mpa * dem.tw_mm
            checks.append(CheckItem(
                "تسلیم برشی فلز پایه محل جوش A (جان سپری و جان تیر)", "10-2-9-4",
                round(f_ruA, 2), round(min(cap_stem_y, cap_web_y), 2), "N/mm",
            ))
            checks.append(CheckItem(
                "گسیختگی برشی فلز پایه محل جوش A (جان سپری و جان تیر)", "10-2-9-4",
                round(f_ruA, 2), round(min(cap_stem_r, cap_web_r), 2), "N/mm",
            ))

            # گام ۶: کنترل گسیختگی قالبی در جان تیر بریده‌شده
            bs_data: Optional[Dict[str, float]] = None
            if dem.is_coped_top:
                h_blk = L_mm + 15.0
                bs_data = _calc_block_shear_coped_kN(h_blk, b_hor, dem.tw_mm, dem.fy_b_mpa, dem.fu_b_mpa)
                checks.append(CheckItem("گسیختگی قالبی جان تیر بریده‌شده (Block Shear)", "10-2-9-4 / AISC J4.3", round(ru, 2), bs_data["phi_Rn_kN"], "kN"))

            if is_skew:
                wt_kg = round(((bf_t * tf_t + l_stem_total * ts_t) * L_mm * 7.85e-6), 2)
                bom = [
                    {"item": f"SkewTee Flange PL{L_mm:.0f}×{bf_t:.0f}×{tf_t:.0f}", "qty": 1, "length_mm": L_mm, "width_mm": bf_t, "thickness_mm": tf_t, "weight_kg": round(L_mm * bf_t * tf_t * 7.85e-6, 2), "category": "PLATE"},
                    {"item": f"SkewTee Stem PL{L_mm:.0f}×{math.ceil(l_stem_total):.0f}×{ts_t:.0f}", "qty": 1, "length_mm": L_mm, "width_mm": math.ceil(l_stem_total), "thickness_mm": ts_t, "weight_kg": round(L_mm * l_stem_total * ts_t * 7.85e-6, 2), "category": "PLATE"},
                ]
                ctype = "SIMPLE_SKEW_TEE"
                ctitle = f"اتصال مفصلی مورب ({skew_deg:.0f}°) با سپری ورقی"
                pspec = f"PL({L_mm:.0f}×{bf_t:.0f}×{tf_t:.0f})+PL({L_mm:.0f}×{l_stem_total:.0f}×{ts_t:.0f}) @{skew_deg:.0f}°"
                wspec = f"A:{awA_sel:.0f} | B:{awB_sel:.0f}(+{c_ret:.0f}) | S-F:2×{aw_stem_to_flange:.0f}mm"
            else:
                wt_kg = round(prof["kg_m"] * (L_mm / 1000.0), 2)
                bom = [{"item": f"Tee {prof['name']}", "qty": 1, "length_mm": L_mm, "weight_kg": wt_kg, "category": "TEE"}]
                ctype = "SIMPLE_TEE"
                ctitle = "اتصال مفصلی با سپری جان (½IPE)"
                pspec = f"{prof['name']} (L={L_mm:.0f}mm)"
                wspec = f"A: aw={awA_sel:.0f}mm | B: aw={awB_sel:.0f}mm (+Ret {c_ret:.0f}mm)"

            res = SimpleWeldedResult(
                conn_type=ctype, conn_title_fa=ctitle,
                demand=dem, electrode=el, fue_mpa=fue,
                steel_grade=cfg.steel_grade, fy_conn_mpa=fy_t, fu_conn_mpa=fu_t, gap_mm=gap,
                primary_spec=pspec, weld_spec=wspec,
                geometry={
                    "tee_profile": prof["name"], "is_skew": is_skew, "skew_angle_deg": round(skew_deg, 1),
                    "bf_mm": bf_t, "tf_mm": tf_t, "ts_mm": ts_t, "stem_len_mm": round(l_stem_total, 1),
                    "L_mm": L_mm, "gap_mm": gap, "b_hor_mm": b_hor,
                    "awA_mm": awA_sel, "awB_mm": awB_sel, "return_c_mm": c_ret, "aw_stem_flange_mm": aw_stem_to_flange,
                    "is_coped_top": dem.is_coped_top, "cope_depth_mm": dem.cope_depth_mm, "cope_length_mm": dem.cope_length_mm,
                },
                calcs={
                    "weld_A": {**cwA, "VuA_kN": round(ru, 2), "TuA_kNm": round(tuA_Nmm / 1e6, 3), "f_vy": round(fvyA, 2), "f_Tx": round(fTxA, 2), "f_Ty": round(fTyA, 2), "f_ruA": round(f_ruA, 2), "awA_req_mm": round(awA_req, 2)},
                    "weld_B": {"f_uB": round(f_uB, 2), "awB_flex_exact_mm": round(awB_flex_exact, 2), "awB_flex_cons_mm": round(awB_flex_cons, 2), "awB_req_mm": round(awB_req_strength, 2), "c_ret_mm": c_ret},
                    "block_shear": bs_data,
                },
                checks=checks, warnings=warns, seismic_notes=list(dict.fromkeys(seis_notes)), bom_items=bom,
            )
            last_res = res
            if res.all_checks_ok:
                score = wt_kg + 0.15 * (awA_sel + awB_sel)
                if best is None or score < best[0]:
                    best = (score, res)
                break

    if best is not None:
        return best[1]
    assert last_res is not None
    last_res.warnings.append("سپری جان با مقاطع موجود پاسخگوی برش نیست؛ مقطع بزرگ‌تر یا نبشی دوبل/نشیمن تقویت‌شده انتخاب کنید.")
    return last_res


# ==============================================================================
# ۷. تیپ ۵: اتصال مفصلی با نبشی نشیمن تقویت‌نشده (SIMPLE_SEAT — AISC 360 Part 10)
# ==============================================================================
def design_unstiffened_seat(
    dem: SimpleConnectionDemand,
    cfg: SimpleWeldedConfig,
    angle_override: Optional[str] = None,
    length_override_mm: float = 0.0,
) -> SimpleWeldedResult:
    el, fue, seis_notes = _resolve_electrode(cfg, dem)
    fy_a, fu_a = cfg.fy_conn_mpa, cfg.fu_conn_mpa
    gap = max(10.0, min(20.0, float(cfg.gap_mm)))
    ru = max(1.0, float(dem.ru_kN))

    # گام ۱: تعیین طول تماس نشیمن N بر اساس تسلیم موضعی و چروکیدگی جان تیر
    N_mm, N_y, N_c, N_mode = _calc_bearing_length_N_mm(ru, dem.d_mm, dem.tw_mm, dem.tf_mm, dem.k_mm, dem.fy_b_mpa, dem.e_mpa)
    b_min_req = max(100.0, N_mm + gap)
    e_f = gap + 0.5 * N_mm

    # طول (پهنای) نبشی نشیمن L_seat
    w_avail = max(dem.bf_mm + 20.0, dem.support_clear_w_mm)
    if length_override_mm > 0.0:
        L_seat = length_override_mm
    else:
        L_seat = min(w_avail, math.ceil((dem.bf_mm + 50.0) / 10.0) * 10.0)
        L_seat = max(120.0, L_seat)

    cands = _get_allowed_angles(cfg, min_leg_mm=100.0)
    if angle_override:
        ov = angle_override.upper().replace(" ", "")
        cands = [p for p in SIMPLE_ANGLE_CATALOG if p["name"].upper().replace(" ", "") == ov] or cands

    best: Optional[Tuple[float, SimpleWeldedResult]] = None
    last_res: Optional[SimpleWeldedResult] = None

    for prof in cands:
        h_leg = prof["leg_mm"]
        b_leg = prof["leg_mm"]
        t_a = prof["t_mm"]
        r1 = prof["r1_mm"]
        if b_leg < b_min_req - 1e-6 and not angle_override and prof is not cands[-1]:
            continue

        checks: List[CheckItem] = []
        warns: List[str] = []

        # گام ۲: کنترل طول ساق افقی نبشی (b >= N + x)
        checks.append(CheckItem("طول ساق افقی نبشی نشیمن (b ≥ N+x)", "10-2-9-10 / AISC Part 10", round(b_min_req, 1), round(b_leg, 1), "mm", f"N={N_mm} ({N_mode}) + x={gap:.0f}"))
        if dem.support_kind == "BEAM_WEB":
            checks.append(CheckItem("ممنوعیت نبشی نشیمن در اتصال تیر به تیر", "ضوابط اجرایی", 1.0, 0.0, "-", "در اتصال تیر به تیر از نبشی جان (2L/1L) یا سپری جان استفاده کنید.", passed=False))

        # گام ۳: کنترل برش و خمش پلاستیک در مقطع بحرانی a-a (e = e_f - t - r1)
        e_crit = max(0.0, e_f - t_a - r1)
        t_req_v = (ru * 1000.0) / max(1e-6, 0.6 * fy_a * L_seat)
        t_req_m = math.sqrt((4.0 * ru * 1000.0 * e_crit) / max(1e-6, 0.9 * fy_a * L_seat)) if e_crit > 0 else 0.0
        checks.append(CheckItem("تسلیم برشی مقطع بحرانی ساق افقی نبشی", "10-2-9-4 / AISC Part 10", round(t_req_v, 2), round(t_a, 2), "mm"))
        checks.append(CheckItem("تسلیم خمشی مقطع بحرانی a-a ساق افقی", "10-2-9-4 / AISC Part 10", round(t_req_m, 2), round(t_a, 2), "mm", f"ef={e_f:.2f}, e={e_crit:.2f}mm"))

        # گام ۴: تعیین بعد جوش اتصال نبشی نشیمن به ستون (روش سالمون AISC — رابطه ۱۵-۱۶۲)
        f_ru = (ru * 1000.0 / (2.0 * h_leg)) * math.sqrt(1.0 + 20.25 * (e_f ** 2) / (h_leg ** 2))
        aw_req = f_ru / _weld_cap_N_mm(1.0, fue)
        aw_min, aw_max = _fillet_weld_limits_mm(t_a, dem.support_t_mm, is_rolled_toe=True)
        aw_sel, aw_lim_ok = _snap_up_weld_mm(aw_req, aw_min, aw_max)
        cap_w = _weld_cap_N_mm(aw_sel, fue)
        c_ret = 2.0 * aw_sel
        checks.append(CheckItem(
            f"جوش اتصال نبشی نشیمن به ستون (سالمون، aw={aw_sel:.0f}mm + برگشت {c_ret:.0f}mm)",
            "10-2-9-2 / AISC Part 10",
            round(f_ru, 2), round(cap_w, 2), "N/mm",
            f"f_ru={f_ru:.1f} N/mm | بدون جوش پنجه پایین",
            passed=(f_ru <= cap_w + 1e-6) and aw_lim_ok,
        ))

        # گام ۵: کنترل فلز پایه در لبه نبشی نشیمن و تکیه‌گاه (با قاعده ۲ صفحه برش در جان ستون — AISC Manual)
        checks.append(CheckItem("تسلیم برشی لبه نبشی نشیمن", "10-2-9-4", round(f_ru, 2), round(0.6 * fy_a * t_a, 2), "N/mm"))
        checks.append(CheckItem("گسیختگی برشی لبه نبشی نشیمن", "10-2-9-4", round(f_ru, 2), round(0.45 * fu_a * t_a, 2), "N/mm"))
        # در جان ستون: دو صفحه برش مقاوم => t_eff = 2*t_sup (برای اتصال یک‌طرفه) یا t_sup (برای دوطرفه متقارن)
        t_sup_eff = dem.support_t_mm * (1.0 if dem.is_two_sided_web else (2.0 if dem.support_kind == "COL_WEB" else 1.0))
        checks.append(CheckItem("برش فلز پایه ستون در محل جوش نشیمن", "10-2-9-4", round(f_ru, 2), round(min(0.6 * dem.support_fy_mpa * t_sup_eff, 0.45 * dem.support_fu_mpa * t_sup_eff), 2), "N/mm"))

        # نبشی فوقانی مهار جانبی (غیرمحاسباتی، weld toe only) + جوش تثبیت بال پایین
        top_ang = "L60x6" if ru <= 250.0 else "L80x8"
        aw_fix, _ = _fillet_weld_limits_mm(t_a, dem.tf_mm)
        wt_kg = round(prof["kg_m"] * (L_seat / 1000.0) + 5.42 * 0.08, 2)

        res = SimpleWeldedResult(
            conn_type="SIMPLE_SEAT",
            conn_title_fa="اتصال مفصلی با نبشی نشیمن تقویت‌نشده",
            demand=dem, electrode=el, fue_mpa=fue,
            steel_grade=cfg.steel_grade, fy_conn_mpa=fy_a, fu_conn_mpa=fu_a, gap_mm=gap,
            primary_spec=f"Seat {prof['name']} (L={L_seat:.0f}mm) + Top {top_ang}",
            weld_spec=f"Col: aw={aw_sel:.0f}mm (+Ret {c_ret:.0f}mm) | Fix: aw={aw_fix:.0f}×50mm",
            geometry={
                "seat_angle": prof["name"], "leg_mm": h_leg, "t_mm": t_a, "r1_mm": r1,
                "L_seat_mm": L_seat, "gap_mm": gap, "N_mm": N_mm, "ef_mm": round(e_f, 2),
                "aw_col_mm": aw_sel, "return_c_mm": c_ret,
                "top_angle": top_ang, "top_angle_len_mm": min(100.0, max(50.0, dem.bf_mm * 0.5)),
                "aw_fix_mm": aw_fix, "fix_len_mm": 50.0,
            },
            calcs={
                "bearing_N": {"N_mm": N_mm, "N_yield_mm": N_y, "N_crippling_mm": N_c, "governing": N_mode},
                "angle_critical": {"ef_mm": round(e_f, 2), "e_mm": round(e_crit, 2), "t_req_shear_mm": round(t_req_v, 2), "t_req_bend_mm": round(t_req_m, 2)},
                "weld_col": {"f_ru": round(f_ru, 2), "aw_req_mm": round(aw_req, 2), "aw_min_mm": aw_min, "aw_max_mm": aw_max, "c_ret_mm": c_ret},
            },
            checks=checks, warnings=warns, seismic_notes=list(seis_notes),
            bom_items=[
                {"item": f"Seat Angle {prof['name']}", "qty": 1, "length_mm": L_seat, "weight_kg": round(prof["kg_m"] * L_seat / 1000.0, 2), "category": "ANGLE"},
                {"item": f"Top Clip {top_ang} (weld toe only)", "qty": 1, "length_mm": 80.0, "weight_kg": 0.45, "category": "ANGLE"},
            ],
        )
        last_res = res
        if res.all_checks_ok:
            score = wt_kg + 0.1 * aw_sel
            if best is None or score < best[0]:
                best = (score, res)

    if best is not None:
        return best[1]
    assert last_res is not None
    last_res.warnings.append("نبشی نشیمن تقویت‌نشده پاسخگوی این بار نیست؛ اتصال به نشیمن تقویت‌شده با سخت‌کننده ذوزنقه‌ای ارتقا یابد.")
    return last_res


# ==============================================================================
# ۸. تیپ ۶: اتصال مفصلی با نشیمن تقویت‌شده ذوزنقه‌ای (SIMPLE_STIFF_SEAT — AISC 360 Part 10)
# ==============================================================================
def _design_beam_bearing_stiffeners(
    ru_kN: float,
    dem: SimpleConnectionDemand,
    fy_st: float,
    fue_mpa: float,
    avail_plates: List[float],
) -> Dict[str, Any]:
    """
    طراحی خودکار ۱ یا ۲ جفت سخت‌کننده عرضی اتکایی داخل جان تیر هنگام سنگینی برش (بند ۱۰-۲-۹-۸ / AISC J10.8):
      - کنترل فشردگی as/t <= 0.56*sqrt(E/Fy)
      - کنترل مقاومت اتکایی phi*1.8*Fy*Apb (phi=0.75، پخ گوشه c=20mm)
      - کنترل مقاومت فشاری ستون فرضی با طول مؤثر جان 12*tw (K=0.75، phi_c=0.9)
      - جوش سخت‌کننده‌ها به جان تیر (4 یا 8 خط جوش)
    """
    hw = max(120.0, dem.d_mm - 2.0 * dem.tf_mm)
    as_max = math.floor(((dem.bf_mm - dem.tw_mm) * 0.5 - 4.0) / 5.0) * 5.0
    as_mm = max(50.0, as_max)
    c_chamfer = min(20.0, max(12.0, dem.k_mm * 0.6))

    for n_pairs in (1, 2):
        n_plates = 2 * n_pairs
        for t_st in [t for t in sorted(avail_plates) if 8.0 <= t <= 30.0]:
            if as_mm / t_st > 0.56 * math.sqrt(dem.e_mpa / fy_st):
                continue
            apb = n_plates * max(10.0, as_mm - c_chamfer) * t_st
            phi_rn_brg = 0.75 * 1.8 * fy_st * apb / 1000.0
            if phi_rn_brg < ru_kN:
                continue

            # ستون فرضی با طول مؤثر جان 12*tw (یک انتهای تیر)
            w_web_eff = 12.0 * dem.tw_mm
            a_gc = n_plates * as_mm * t_st + w_web_eff * dem.tw_mm
            y_cent = 0.5 * dem.tw_mm + 0.5 * as_mm
            i_gc = (
                (w_web_eff * (dem.tw_mm ** 3)) / 12.0
                + n_plates * (t_st * (as_mm ** 3) / 12.0 + as_mm * t_st * (y_cent ** 2))
            )
            r_c = math.sqrt(i_gc / max(1e-6, a_gc))
            kl_r = (0.75 * hw) / max(1e-6, r_c)
            fe = (math.pi ** 2) * dem.e_mpa / max(1.0, kl_r ** 2)
            fcr = fy_st if kl_r <= 25.0 else (
                (0.658 ** (fy_st / fe)) * fy_st if (fy_st / fe) <= 2.25 else 0.877 * fe
            )
            phi_rn_col = 0.90 * a_gc * fcr / 1000.0
            if phi_rn_col < ru_kN:
                continue

            # جوش به جان تیر (2 خط جوش برای هر ورق => 4 یا 8 خط جوش)
            n_wlines = 2 * n_plates
            l_eff_w = max(50.0, hw - 2.0 * c_chamfer)
            fvy_w = (ru_kN * 1000.0) / (n_wlines * l_eff_w)
            aw_req = fvy_w / _weld_cap_N_mm(1.0, fue_mpa)
            aw_min, aw_max = _fillet_weld_limits_mm(t_st, dem.tw_mm)
            aw_sel, _ = _snap_up_weld_mm(aw_req, aw_min, aw_max)
            return {
                "needed": True, "n_pairs": n_pairs, "n_plates": n_plates,
                "height_mm": round(hw, 1), "width_mm": as_mm, "t_mm": t_st, "chamfer_mm": round(c_chamfer, 1),
                "Apb_mm2": round(apb, 1), "phi_Rn_bearing_kN": round(phi_rn_brg, 2),
                "Agc_mm2": round(a_gc, 1), "r_c_mm": round(r_c, 2), "kl_r": round(kl_r, 2),
                "phi_Rn_column_kN": round(phi_rn_col, 2),
                "weld_lines": n_wlines, "f_vy_N_mm": round(fvy_w, 2), "aw_mm": aw_sel,
            }

    return {"needed": True, "n_pairs": 2, "n_plates": 4, "height_mm": round(hw, 1), "width_mm": as_mm, "t_mm": 20.0, "chamfer_mm": 20.0, "phi_Rn_bearing_kN": 0.0, "phi_Rn_column_kN": 0.0, "aw_mm": 6.0}


def design_stiffened_seat(
    dem: SimpleConnectionDemand,
    cfg: SimpleWeldedConfig,
    bs_override_mm: float = 0.0,
    hs_override_mm: float = 0.0,
    ns_override: int = 0,
    allow_st52_upgrade: bool = True,
) -> SimpleWeldedResult:
    el, fue, seis_notes = _resolve_electrode(cfg, dem)
    gap = max(15.0, min(25.0, float(cfg.gap_mm)))
    ru = max(1.0, float(dem.ru_kN))
    avail_t = sorted(t for t in (cfg.available_plates_mm or STANDARD_PLATES_MM) if t <= cfg.max_plate_thickness_mm + 1e-6)
    N_mm, N_y, N_c, N_mode = _calc_bearing_length_N_mm(ru, dem.d_mm, dem.tw_mm, dem.tf_mm, dem.k_mm, dem.fy_b_mpa, dem.e_mpa)
    max_practical_bs = min(300.0, max(200.0, 0.45 * dem.d_mm))

    grade_trials = [(cfg.steel_grade, cfg.fy_conn_mpa, cfg.fu_conn_mpa)]
    if allow_st52_upgrade and cfg.fy_conn_mpa < 350.0:
        grade_trials.append(("ST52", 360.0, 520.0))

    if bs_override_mm > 0.0:
        bs_trials = [bs_override_mm]
    elif (N_mm + gap) > max_practical_bs:
        bs_trials = [250.0, 300.0] if ru >= 600.0 else [200.0, 250.0, 300.0]
    else:
        b0 = max(150.0 if ru >= 200.0 else 120.0, math.ceil((N_mm + gap + 20.0) / 25.0) * 25.0)
        bs_trials = [b0] + [b for b in (200.0, 250.0, 300.0) if b > b0 + 1.0]

    w_avail = max(dem.bf_mm + 50.0, dem.support_clear_w_mm)
    w_seat = min(w_avail, math.ceil((dem.bf_mm + 50.0) / 10.0) * 10.0)
    ns_list = [ns_override] if ns_override in (1, 2) else ([1, 2] if ru < 750.0 else [2, 1])

    best: Optional[Tuple[float, SimpleWeldedResult]] = None
    last_res: Optional[SimpleWeldedResult] = None

    for g_name, fy_p, fu_p in grade_trials:
        for bs_mm in bs_trials:
            bearing_stiff: Optional[Dict[str, Any]] = None
            if bs_mm < N_mm + gap - 1e-3:
                bearing_stiff = _design_beam_bearing_stiffeners(ru, dem, fy_p, fue, avail_t)
            es_mm = 0.8 * bs_mm

            for n_s in ns_list:
                ts_buck = bs_mm / (0.56 * math.sqrt(dem.e_mpa / fy_p))
                ts_bear = (2.8 * ru * 1000.0) / max(1e-6, 1.35 * n_s * bs_mm * fy_p)
                ts_req = max(ts_buck, ts_bear, dem.tw_mm)
                ts_sel = _snap_up_plate_mm(ts_req, avail_t)
                tp_sel = ts_sel

                drop_avail_mm = max(0.0, dem.support_clear_h_mm - (dem.d_mm - dem.tf_mm)) if (dem.support_kind == "BEAM_WEB" and dem.support_clear_h_mm > 0) else 9999.0
                if hs_override_mm > 0.0:
                    hs_list = [hs_override_mm]
                elif dem.support_kind == "BEAM_WEB" and dem.support_clear_h_mm > 0:
                    max_hs_fit = drop_avail_mm - tp_sel - 10.0
                    hs_list = [float(h) for h in range(200, 751, 50) if h <= max_hs_fit + 1e-3]
                    if not hs_list:
                        hs_list = [200.0]  # ثبت چک هندسی ردشده به‌جای تولید خاموش سخت‌کننده آویزان!
                else:
                    hs_list = [float(h) for h in range(200, 751, 50)]
                for hs_mm in hs_list:
                    checks: List[CheckItem] = []
                    warns: List[str] = []
                    if dem.support_kind == "BEAM_WEB":
                        checks.append(CheckItem("ممنوعیت نشیمن تقویت‌شده در اتصال تیر به تیر", "ضوابط اجرایی", 1.0, 0.0, "-", "در اتصال تیر به تیر از نبشی جان (2L) یا سپری جان استفاده کنید.", passed=False))
                    if g_name != cfg.steel_grade:
                        warns.append(f"ورق نشیمن و سخت‌کننده برای تأمین ظرفیت برش سنگین ({ru:.0f} kN) به‌صورت خودکار به {g_name} ارتقا یافت.")
                    seis_notes.append("حفظ رفتار مفصلی (مبحث ۱۰ / AISC 360): نبشی فوقانی باید نازک (L60×6) و فقط در پنجه‌ها جوش شود (Weld Toe Only)، جوش بال پایین به نشیمن فقط برای تثبیت اجرایی حداقل باشد و بادخور 15–20mm رعایت گردد.")

                    checks.append(CheckItem("کمانش موضعی سخت‌کننده ذوزنقه‌ای (bs/ts ≤ 0.56√(E/Fy))", "جدول 10-2-2-1 / AISC B4.1", round(ts_buck, 2), round(ts_sel, 2), "mm"))
                    checks.append(CheckItem("مقاومت اتکایی فشار مستقیم سخت‌کننده", "10-2-9-8 / AISC J7", round(ts_bear, 2), round(ts_sel, 2), "mm", f"ns={n_s}, bs={bs_mm:.0f}mm ({g_name})"))

                    if n_s == 1 and w_seat >= (0.4 * hs_mm + ts_sel - 1e-3):
                        ret_each = 0.2 * hs_mm
                        y_bar = hs_mm / 2.4
                        aw_len = 2.4 * hs_mm
                        ix_w = 0.25 * (hs_mm ** 3)
                        sx_w = 0.6 * (hs_mm ** 2)
                        f_vy = (ru * 1000.0) / aw_len
                        f_bz = (ru * 1000.0 * es_mm) / sx_w
                        f_ru = math.hypot(f_vy, f_bz)
                        weld_model = "AISC 0.2·hs (تک سخت‌کننده)"
                        inner_gap, outer_ret = 0.0, ret_each
                    else:
                        n_vlines = 2 * n_s
                        if n_s == 2:
                            inner_gap = round(max(80.0, min(0.50 * w_seat, w_seat - 2.0 * ts_sel - 2.0 * min(0.2 * hs_mm, 0.22 * w_seat))) / 10.0) * 10.0
                            outer_ret = max(20.0, 0.5 * (w_seat - 2.0 * ts_sel - inner_gap))
                            h_top_len = 2.0 * outer_ret + inner_gap
                        else:
                            inner_gap = 0.0
                            outer_ret = max(20.0, min(0.2 * hs_mm, 0.5 * (w_seat - ts_sel)))
                            h_top_len = 2.0 * outer_ret
                        aw_len = h_top_len + n_vlines * hs_mm
                        y_bar = (n_vlines * hs_mm * (0.5 * hs_mm)) / aw_len
                        ix_w = n_vlines * ((hs_mm ** 3) / 12.0 + hs_mm * ((0.5 * hs_mm - y_bar) ** 2)) + h_top_len * (y_bar ** 2)
                        sx_w = ix_w / max(1e-6, y_bar)
                        f_vy = (ru * 1000.0) / aw_len
                        f_bz = (ru * 1000.0 * es_mm) / sx_w
                        f_ru = math.hypot(f_vy, f_bz)
                        weld_model = f"محاسبه دقیق خط جوش ({n_s} سخت‌کننده، w={w_seat:.0f}mm)"

                    aw_req = f_ru / _weld_cap_N_mm(1.0, fue)
                    aw_min, _ = _fillet_weld_limits_mm(ts_sel, dem.support_t_mm)
                    aw_sel, _ = _snap_up_weld_mm(aw_req, aw_min, 20.0)
                    cap_w = _weld_cap_N_mm(aw_sel, fue)
                    checks.append(CheckItem(
                        f"جوش اتصال نشیمن و سخت‌کننده به ستون (aw={aw_sel:.0f}mm)", "10-2-9-2 / AISC Part 10",
                        round(f_ru, 2), round(cap_w, 2), "N/mm",
                        f"{weld_model} | f_ru={f_ru:.1f} N/mm (fvy={f_vy:.1f}, fbz={f_bz:.1f})",
                    ))
                    checks.append(CheckItem("تسلیم برشی لبه سخت‌کننده (دوطرفه 2·f_ru)", "10-2-9-4", round(2.0 * f_ru, 2), round(0.6 * fy_p * ts_sel, 2), "N/mm"))
                    checks.append(CheckItem("گسیختگی برشی لبه سخت‌کننده (دوطرفه 2·f_ru)", "10-2-9-4", round(2.0 * f_ru, 2), round(0.45 * fu_p * ts_sel, 2), "N/mm"))

                    sup_mult = 2.0 if (dem.is_two_sided_web and dem.support_kind in ("COL_WEB", "BEAM_WEB")) else 1.0
                    checks.append(CheckItem(
                        "برش فلز پایه ورق تکیه‌گاه", "10-2-9-4",
                        round(sup_mult * f_ru, 2), round(min(0.6 * dem.support_fy_mpa * dem.support_t_mm, 0.45 * dem.support_fu_mpa * dem.support_t_mm), 2), "N/mm",
                    ))
                    if bearing_stiff is not None:
                        checks.append(CheckItem(f"مقاومت اتکایی سخت‌کننده جان تیر ({bearing_stiff['n_pairs']} جفت PL{bearing_stiff['width_mm']:.0f}×{bearing_stiff['t_mm']:.0f})", "10-2-9-8 / AISC J10.8", round(ru, 2), bearing_stiff["phi_Rn_bearing_kN"], "kN"))
                        checks.append(CheckItem("مقاومت فشاری ستون فرضی سخت‌کننده جان تیر (12·tw)", "10-2-9-8 / AISC J10.8", round(ru, 2), bearing_stiff["phi_Rn_column_kN"], "kN"))

                    top_ang = "L80x8" if ru >= 500.0 else "L60x6"
                    aw_fix, _ = _fillet_weld_limits_mm(tp_sel, dem.tf_mm)
                    fix_len = 150.0 if ru >= 600.0 else 100.0
                    wt_seat = round(w_seat * bs_mm * tp_sel * 7.85e-6, 2)
                    wt_stiff = round(n_s * 0.72 * bs_mm * hs_mm * ts_sel * 7.85e-6, 2)
                    bom = [
                        {"item": f"Seat Plate PL{w_seat:.0f}×{bs_mm:.0f}×{tp_sel:.0f} ({g_name})", "qty": 1, "length_mm": w_seat, "width_mm": bs_mm, "thickness_mm": tp_sel, "weight_kg": wt_seat, "category": "PLATE"},
                        {"item": f"Trapezoid Stiffener PL{hs_mm:.0f}×{bs_mm:.0f}×{ts_sel:.0f} ({g_name})", "qty": n_s, "length_mm": hs_mm, "width_mm": bs_mm, "thickness_mm": ts_sel, "weight_kg": wt_stiff, "category": "PLATE"},
                        {"item": f"Top Clip {top_ang} (weld toe only)", "qty": 1, "length_mm": 100.0, "weight_kg": 0.96 if top_ang == "L80x8" else 0.54, "category": "ANGLE"},
                    ]
                    if bearing_stiff is not None:
                        wt_bs = round(bearing_stiff["n_plates"] * bearing_stiff["height_mm"] * bearing_stiff["width_mm"] * bearing_stiff["t_mm"] * 7.85e-6, 2)
                        bom.append({"item": f"Beam Bearing Stiffener PL{bearing_stiff['height_mm']:.0f}×{bearing_stiff['width_mm']:.0f}×{bearing_stiff['t_mm']:.0f}", "qty": bearing_stiff["n_plates"], "length_mm": bearing_stiff["height_mm"], "width_mm": bearing_stiff["width_mm"], "thickness_mm": bearing_stiff["t_mm"], "weight_kg": wt_bs, "category": "PLATE"})

                    bs_tag = f" + {bearing_stiff['n_pairs']}×2 WebStiff" if bearing_stiff else ""
                    g_tag = f" [{g_name}]" if g_name != cfg.steel_grade else ""
                    res = SimpleWeldedResult(
                        conn_type="SIMPLE_STIFF_SEAT",
                        conn_title_fa=f"اتصال مفصلی با نشیمن تقویت‌شده ذوزنقه‌ای ({n_s} سخت‌کننده)",
                        demand=dem, electrode=el, fue_mpa=fue,
                        steel_grade=g_name, fy_conn_mpa=fy_p, fu_conn_mpa=fu_p, gap_mm=gap,
                        primary_spec=f"PL{w_seat:.0f}×{bs_mm:.0f}×{tp_sel:.0f} + {n_s}×Stiff({hs_mm:.0f}×{ts_sel:.0f}){bs_tag}{g_tag}",
                        weld_spec=f"Col/Stiff: aw={aw_sel:.0f}mm (2-side) | Fix: aw={aw_fix:.0f}×{fix_len:.0f}mm",
                        geometry={
                            "w_seat_mm": w_seat, "bs_mm": bs_mm, "tp_mm": tp_sel,
                            "n_stiffeners": n_s, "hs_mm": hs_mm, "ts_mm": ts_sel,
                            "inner_gap_mm": inner_gap, "outer_ret_mm": round(outer_ret, 1),
                            "gap_mm": gap, "N_mm": N_mm, "es_mm": round(es_mm, 1),
                            "aw_col_mm": aw_sel, "aw_stiff_seat_mm": aw_sel,
                            "top_angle": top_ang, "top_angle_len_mm": 100.0,
                            "aw_fix_mm": aw_fix, "fix_len_mm": fix_len,
                            "beam_bearing_stiffeners": bearing_stiff,
                        },
                        calcs={
                            "bearing_N": {"N_mm": N_mm, "N_yield_mm": N_y, "N_crippling_mm": N_c, "governing": N_mode},
                            "stiffener_plate": {"ts_buck_mm": round(ts_buck, 2), "ts_bear_mm": round(ts_bear, 2), "ts_sel_mm": ts_sel},
                            "weld_col": {"model": weld_model, "y_bar_mm": round(y_bar, 2), "Aw_mm": round(aw_len, 1), "Ixw_mm3": round(ix_w, 1), "Sxw_mm2": round(sx_w, 1), "f_vy": round(f_vy, 2), "f_bz": round(f_bz, 2), "f_ru": round(f_ru, 2), "aw_req_mm": round(aw_req, 2)},
                            "beam_bearing_stiffeners": bearing_stiff,
                        },
                        checks=checks, warnings=warns, seismic_notes=list(seis_notes), bom_items=bom,
                    )
                    last_res = res
                    if res.all_checks_ok:
                        score = wt_seat + wt_stiff + 0.15 * aw_sel + (5.0 if n_s == 2 else 0.0) + (25.0 if g_name != cfg.steel_grade else 0.0)
                        if best is None or score < best[0]:
                            best = (score, res)
                        break
            if best is not None:
                return best[1]

    if best is not None:
        return best[1]
    assert last_res is not None
    last_res.warnings.append("نشیمن تقویت‌شده در سقف ضخامت ورق فعلی پاسخگو نشد؛ افزایش ضخامت یا مقطع تکیه‌گاه بررسی شود.")
    return last_res


def choose_simple_conn_type(dem: SimpleConnectionDemand, cfg: SimpleWeldedConfig) -> str:
    """تعیین تیپ اولیه اتصال مفصلی بر اساس توپولوژی (تیر-ستون / تیر-تیر / مورب) و شدت برش."""
    # قانون مهندسی نوک کنسول: هرگز دوبل نبشی (2L) یا سپری متقارن (TEE) روی لبه آزاد تجویز نمی‌شود!
    if getattr(dem, "is_cantilever_tip", False) and dem.support_kind == "BEAM_WEB":
        if abs(dem.skew_angle_deg) > 3.0:
            return "SIMPLE_SKEW_TEE"  # در نوک کنسول به تک‌ورق برشی مورب بدون بال روت می‌شود
        return "SIMPLE_1L"            # تک‌نبشی واقعی یک‌طرفه فقط در سمت داخل کنسول
    if abs(dem.skew_angle_deg) > 3.0:
        return cfg.strategy_skewed if cfg.strategy_skewed in ("SIMPLE_SKEW_TEE", "SIMPLE_2L") else "SIMPLE_SKEW_TEE"

    if dem.support_kind == "BEAM_WEB":
        strat = (cfg.strategy_beam_to_beam or "AUTO").upper()
        if strat != "AUTO":
            return strat
        if dem.ru_kN <= 50.0 and dem.d_mm <= 220.0 and not dem.is_two_sided_web:
            return "SIMPLE_1L"
        return "SIMPLE_2L"

    strat = (cfg.strategy_beam_to_col or "AUTO").upper()
    if strat != "AUTO":
        return strat
    if dem.ru_kN >= 280.0:
        return "SIMPLE_STIFF_SEAT"
    if dem.ru_kN >= 175.0:
        return "SIMPLE_SEAT"
    return "SIMPLE_2L"


def _make_st52_cfg(cfg: SimpleWeldedConfig) -> SimpleWeldedConfig:
    import copy
    c2 = copy.deepcopy(cfg)
    c2.steel_grade = "ST52"
    c2.fy_conn_mpa = 360.0
    c2.fu_conn_mpa = 520.0
    return c2


def design_simple_welded_connection(
    dem: SimpleConnectionDemand,
    cfg: SimpleWeldedConfig,
    conn_type_override: Optional[str] = None,
) -> SimpleWeldedResult:
    """
    طراحی هوشمند یک انتهای مفصلی با نردبان ارتقای خودکار در حالت AUTO تا هیچ اتصال قابل‌حلی NG نماند:
      - تیر به تیر (عمود): 1L -> 2L -> TEE (برش خالص B!) -> ST52 -> STIFF_SEAT
      - تیر به ستون / دیوار: 2L / SEAT -> STIFF_SEAT (۱ یا ۲ سخت‌کننده، تا bs=300mm و ST52)
      - تیر مورب (>3°): SIMPLE_SKEW_TEE -> ST52 -> STIFF_SEAT
    """
    is_skew = abs(dem.skew_angle_deg) > 3.0
    is_auto = (conn_type_override is None) and (
        (is_skew and cfg.strategy_skewed.upper() == "SIMPLE_SKEW_TEE")
        or (not is_skew and dem.support_kind == "BEAM_WEB" and cfg.strategy_beam_to_beam.upper() == "AUTO")
        or (not is_skew and dem.support_kind != "BEAM_WEB" and cfg.strategy_beam_to_col.upper() == "AUTO")
    )
    chosen = (conn_type_override or choose_simple_conn_type(dem, cfg)).upper()

    def _run_one(ct: str, c_use: SimpleWeldedConfig) -> SimpleWeldedResult:
        if ct == "SIMPLE_SKEW_TEE":
            return design_tee_web(dem, c_use, skew_override_deg=max(5.0, abs(dem.skew_angle_deg)))
        if ct == "SIMPLE_TEE":
            return design_tee_web(dem, c_use, skew_override_deg=0.0)
        if ct == "SIMPLE_1L":
            return design_single_angle_web(dem, c_use)
        if ct == "SIMPLE_SEAT":
            return design_unstiffened_seat(dem, c_use)
        if ct == "SIMPLE_STIFF_SEAT":
            return design_stiffened_seat(dem, c_use)
        return design_double_angle_web(dem, c_use)

    def _tag_cant(r_obj: SimpleWeldedResult) -> SimpleWeldedResult:
        if getattr(dem, "is_cantilever_tip", False) and dem.support_kind == "BEAM_WEB":
            r_obj.geometry["is_cantilever_tip"] = True
            if r_obj.conn_type == "SIMPLE_SKEW_TEE":
                r_obj.geometry["single_plate_mode"] = True
                if hasattr(r_obj, "warnings"): r_obj.warnings.append("اتصال نوک کنسول: اجرای تک‌ورق برشی یک‌طرفه در سمت داخل جان کنسول (بدون بال بیرونی).")
        return r_obj

    res = _tag_cant(_run_one(chosen, cfg))
    if res.all_checks_ok or not is_auto:
        return res

    candidates: List[Tuple[str, SimpleWeldedConfig, str]] = []
    cfg52 = _make_st52_cfg(cfg) if cfg.fy_conn_mpa < 350.0 else cfg

    if getattr(dem, "is_cantilever_tip", False) and dem.support_kind == "BEAM_WEB":
        # در نوک آزاد کنسول ارتقا صرفاً در محدوده اتصالات یک‌طرفه مجاز است (هرگز 2L یا سپری متقارن نشود!)
        if chosen == "SIMPLE_1L" and cfg52 is not cfg:
            candidates.append(("SIMPLE_1L", cfg52, "ارتقای خودکار تک‌نبشی نوک کنسول به فولاد ST52"))
        if chosen != "SIMPLE_SKEW_TEE":
            candidates.append(("SIMPLE_SKEW_TEE", cfg, "ارتقای خودکار نوک کنسول سنگین به تک‌ورق برشی جوشی"))
        if cfg52 is not cfg:
            candidates.append(("SIMPLE_SKEW_TEE", cfg52, "ارتقای خودکار تک‌ورق برشی نوک کنسول به فولاد ST52"))
    elif is_skew:
        if cfg52 is not cfg:
            candidates.append(("SIMPLE_SKEW_TEE", cfg52, "ارتقای خودکار سپری مورب به فولاد ST52"))
    elif dem.support_kind == "BEAM_WEB":
        if chosen == "SIMPLE_1L":
            candidates.append(("SIMPLE_2L", cfg, "تغییر خودکار از نبشی تک (1L) به نبشی دوبل (2L)"))
        if chosen != "SIMPLE_TEE":
            candidates.append(("SIMPLE_TEE", cfg, "تغییر خودکار به سپری جان (½IPE — برش خالص در جوش B برای کاهش تنش جان تیر اصلی)"))
        if cfg52 is not cfg:
            candidates.append(("SIMPLE_TEE", cfg52, "تغییر خودکار به سپری جان (ST52)"))
            candidates.append(("SIMPLE_2L", cfg52, "تغییر خودکار به نبشی دوبل جان (ST52)"))
    else:
        if chosen == "SIMPLE_1L":
            candidates.append(("SIMPLE_2L", cfg, "تغییر خودکار به نبشی دوبل (2L)"))
        if chosen in ("SIMPLE_2L", "SIMPLE_1L"):
            candidates.append(("SIMPLE_TEE", cfg, "تغییر خودکار به سپری جان (½IPE)"))
            candidates.append(("SIMPLE_SEAT", cfg, "تغییر خودکار به نبشی نشیمن"))
        candidates.append(("SIMPLE_STIFF_SEAT", cfg, "تغییر خودکار به نشیمن تقویت‌شده ذوزنقه‌ای"))
        if cfg52 is not cfg:
            candidates.append(("SIMPLE_STIFF_SEAT", cfg52, "تغییر خودکار به نشیمن تقویت‌شده (ST52)"))

    best_fail = res
    for ct_next, cfg_next, reason in candidates:
        cand = _run_one(ct_next, cfg_next)
        if cand.all_checks_ok:
            cand.warnings.insert(0, f"سوییچ هوشمند (AUTO): {reason} جهت تأمین D/C ≤ 1.0 انجام شد.")
            return _tag_cant(cand)
        if cand.max_dcr < best_fail.max_dcr:
            best_fail = cand

    return _tag_cant(best_fail)


# ==============================================================================
# ۱۰. کنترل یک طراحی ثابت (هندسه و جوش مشخص) روی تک‌تک اعضای متصل به همان تیپ
# ==============================================================================
def verify_fixed_simple_design_on_member(res: SimpleWeldedResult, mem: SimpleConnectionDemand) -> Dict[str, Any]:
    """
    بررسی اینکه آیا طراحی انجام‌شده (res) برای عضو منفرد (mem) از همان تیپ پاسخگو هست یا خیر:
      - تناسب ارتفاع/فضای آزاد جان تیر و تکیه‌گاه
      - فضای زیر بال تیر فرعی روی جان تیر اصلی برای نشیمن/نشیمن تقویت‌شده
      - تنش جوش و فلز پایه تیر و تکیه‌گاه (با لحاظ دوطرفه بودن جان)
      - گسیختگی قالبی (Block Shear) برای تیرهای Coped
      - زاویه مورب در تیپ‌های غیرمورب
    """
    g = res.geometry or {}
    ct = res.conn_type
    ru = max(1.0, float(mem.ru_kN))
    fue = res.fue_mpa or 490.0
    fy_c = res.fy_conn_mpa or 240.0
    fu_c = res.fu_conn_mpa or 370.0
    checks_local: List[Tuple[str, float]] = []  # (label, dcr)

    # ۱) کنترل سازگاری زاویه مورب
    if abs(mem.skew_angle_deg) > 4.0 and ct != "SIMPLE_SKEW_TEE":
        checks_local.append((f"مورب {mem.skew_angle_deg:.0f}° نیازمند سپری مورب است", 1.25))

    if ct in ("SIMPLE_2L", "SIMPLE_1L", "SIMPLE_TEE", "SIMPLE_SKEW_TEE"):
        L_mm = float(g.get("L_mm", 140.0))
        b_hor = float(g.get("b_hor_mm", 60.0))
        t_conn = float(g.get("t_mm", g.get("ts_mm", 8.0)))
        tf_conn = float(g.get("tf_mm", t_conn))
        awA = float(g.get("awA_mm", 5.0))
        awB = float(g.get("awB_mm", 5.0))
        gap_eff = float(g.get("gap_mm", res.gap_mm))
        if ct == "SIMPLE_SKEW_TEE":
            gap_eff = max(gap_eff, float(g.get("stem_len_mm", b_hor + gap_eff)) - b_hor)

        # جا شدن طول نبشی/سپری روی جان تیر و تیر اصلی
        if L_mm > mem.max_angle_length_mm + 2.0:
            checks_local.append((f"طول اتصال ({L_mm:.0f}mm > فضای آزاد {mem.max_angle_length_mm:.0f}mm)", round(L_mm / max(1.0, mem.max_angle_length_mm), 3)))

        n_sides = 2.0 if ct == "SIMPLE_2L" else 1.0
        vu_side = ru / n_sides
        # برش قائم ورق/نبشی
        cap_sh = 0.6 * fy_c * L_mm * t_conn / 1000.0
        checks_local.append(("برش قائم نبشی/سپری", vu_side / max(1e-6, cap_sh)))

        # جوش A
        cwA = _calc_c_weld_props(L_mm, b_hor, gap_eff)
        tuA = vu_side * 1000.0 * cwA["e1_mm"]
        fvyA = vu_side * 1000.0 / cwA["Aw_mm"]
        fTxA = tuA * (0.5 * L_mm) / cwA["Jw_mm3"]
        fTyA = tuA * (b_hor - cwA["x_bar_mm"]) / cwA["Jw_mm3"]
        f_ruA = math.hypot(fTxA, fvyA + fTyA)
        checks_local.append(("جوش A جان تیر", f_ruA / max(1e-6, _weld_cap_N_mm(awA, fue))))
        mult_web = 2.0 if ct == "SIMPLE_2L" else 1.0
        checks_local.append(("فلز پایه جان تیر", (mult_web * f_ruA) / max(1e-6, min(0.6 * mem.fy_b_mpa * mem.tw_mm, 0.45 * mem.fu_b_mpa * mem.tw_mm))))

        # جوش B و فلز پایه تکیه‌گاه
        if ct == "SIMPLE_2L":
            e2 = float(g.get("leg_mm", 80.0))
            f_ruB = (ru * 1000.0 / (2.0 * L_mm)) * math.sqrt(1.0 + 12.96 * (e2 ** 2) / (L_mm ** 2))
        elif ct in ("SIMPLE_TEE", "SIMPLE_SKEW_TEE"):
            f_ruB = (ru * 1000.0) / (2.0 * L_mm)
        else:
            b_ret = float(g.get("return_b_mm", 2.0 * awB))
            a_leg = float(g.get("leg_mm", 80.0))
            aw_len = b_ret + a_leg + L_mm
            xb_B = (0.5 * b_ret * b_ret + 0.5 * a_leg * a_leg) / aw_len
            yb_B = (0.5 * L_mm * L_mm + b_ret * L_mm) / aw_len
            ix_B = (L_mm ** 3) / 12.0 + L_mm * ((0.5 * L_mm - yb_B) ** 2) + b_ret * ((L_mm - yb_B) ** 2) + a_leg * (yb_B ** 2)
            iy_B = L_mm * (xb_B ** 2) + (b_ret ** 3) / 12.0 + b_ret * ((0.5 * b_ret - xb_B) ** 2) + (a_leg ** 3) / 12.0 + a_leg * ((0.5 * a_leg - xb_B) ** 2)
            jw_B = ix_B + iy_B
            eB = a_leg + 0.5 * mem.tw_mm - xb_B
            fvyB = (ru * 1000.0) / aw_len
            tuB = ru * 1000.0 * eB
            f_ruB = max(
                math.hypot(tuB * abs(py - yb_B) / jw_B, fvyB + tuB * (px - xb_B) / jw_B)
                for px, py in ((a_leg, 0.0), (b_ret, L_mm), (0.0, L_mm), (0.0, 0.0))
            )
        checks_local.append(("جوش B تکیه‌گاه", f_ruB / max(1e-6, _weld_cap_N_mm(awB, fue))))
        if ct in ("SIMPLE_TEE", "SIMPLE_SKEW_TEE"):
            t_sup_v = mem.support_t_mm * (1.0 if mem.is_two_sided_web else (2.0 if mem.support_kind in ("BEAM_WEB", "COL_WEB") else 1.0))
            checks_local.append(("برش فلز پایه تکیه‌گاه", f_ruB / max(1e-6, min(0.6 * mem.support_fy_mpa * t_sup_v, 0.45 * mem.support_fu_mpa * t_sup_v))))
        else:
            sup_mult = 2.0 if (mem.is_two_sided_web and mem.support_kind in ("BEAM_WEB", "COL_WEB")) else 1.0
            checks_local.append(("برش فلز پایه تکیه‌گاه", (sup_mult * f_ruB) / max(1e-6, min(0.6 * mem.support_fy_mpa * mem.support_t_mm, 0.45 * mem.support_fu_mpa * mem.support_t_mm))))

        if mem.is_coped_top:
            bs_d = _calc_block_shear_coped_kN(L_mm + 15.0, b_hor, mem.tw_mm, mem.fy_b_mpa, mem.fu_b_mpa)
            checks_local.append(("گسیختگی قالبی (Block Shear)", ru / max(1e-6, bs_d["phi_Rn_kN"])))

    elif ct == "SIMPLE_SEAT":
        leg_mm = float(g.get("leg_mm", 120.0))
        t_a = float(g.get("t_mm", 10.0))
        r1 = float(g.get("r1_mm", 13.0))
        L_seat = float(g.get("L_seat_mm", 200.0))
        aw_col = float(g.get("aw_col_mm", 6.0))
        if mem.support_kind == "BEAM_WEB":
            checks_local.append(("نبشی نشیمن برای اتصال تیر به تیر مجاز نیست", 2.0))
        N_mm, _, _, _ = _calc_bearing_length_N_mm(ru, mem.d_mm, mem.tw_mm, mem.tf_mm, mem.k_mm, mem.fy_b_mpa, mem.e_mpa)
        b_req = max(100.0, N_mm + res.gap_mm)
        checks_local.append(("طول ساق افقی نشیمن (N+x)", b_req / max(1.0, leg_mm)))
        ef = res.gap_mm + 0.5 * N_mm
        ec = max(0.0, ef - t_a - r1)
        checks_local.append(("برش ساق نشیمن", ((ru * 1000.0) / max(1e-6, 0.6 * fy_c * L_seat)) / max(1.0, t_a)))
        if ec > 0:
            checks_local.append(("خمش ساق نشیمن", math.sqrt((4.0 * ru * 1000.0 * ec) / max(1e-6, 0.9 * fy_c * L_seat)) / max(1.0, t_a)))
        f_ru = (ru * 1000.0 / (2.0 * leg_mm)) * math.sqrt(1.0 + 20.25 * (ef ** 2) / (leg_mm ** 2))
        checks_local.append(("جوش نشیمن به ستون", f_ru / max(1e-6, _weld_cap_N_mm(aw_col, fue))))
        t_sup_eff = mem.support_t_mm * (1.0 if mem.is_two_sided_web else (2.0 if mem.support_kind == "COL_WEB" else 1.0))
        checks_local.append(("فلز پایه تکیه‌گاه", f_ru / max(1e-6, min(0.6 * mem.support_fy_mpa * t_sup_eff, 0.45 * mem.support_fu_mpa * t_sup_eff))))

    else:  # SIMPLE_STIFF_SEAT
        bs_mm = float(g.get("bs_mm", 200.0))
        hs_mm = float(g.get("hs_mm", 250.0))
        tp_mm = float(g.get("tp_mm", 15.0))
        ts_mm = float(g.get("ts_mm", 15.0))
        n_s = int(g.get("n_stiffeners", 1))
        aw_col = float(g.get("aw_col_mm", 6.0))
        if mem.support_kind == "BEAM_WEB":
            checks_local.append(("نشیمن تقویت‌شده برای اتصال تیر به تیر مجاز نیست", 2.0))
        ts_bear = (2.8 * ru * 1000.0) / max(1e-6, 1.35 * n_s * bs_mm * fy_c)
        checks_local.append(("مقاومت اتکایی سخت‌کننده", ts_bear / max(1.0, ts_mm)))
        wc = (res.calcs or {}).get("weld_col", {})
        ratio_ru = ru / max(1.0, res.demand.ru_kN)
        f_ru = float(wc.get("f_ru", 0.0)) * ratio_ru
        checks_local.append(("جوش نشیمن و سخت‌کننده", f_ru / max(1e-6, _weld_cap_N_mm(aw_col, fue))))
        sup_mult = 2.0 if (mem.is_two_sided_web and mem.support_kind in ("COL_WEB", "BEAM_WEB")) else 1.0
        checks_local.append(("فلز پایه تکیه‌گاه", (sup_mult * f_ru) / max(1e-6, min(0.6 * mem.support_fy_mpa * mem.support_t_mm, 0.45 * mem.support_fu_mpa * mem.support_t_mm))))
        bs_obj = g.get("beam_bearing_stiffeners")
        N_mm, _, _, _ = _calc_bearing_length_N_mm(ru, mem.d_mm, mem.tw_mm, mem.tf_mm, mem.k_mm, mem.fy_b_mpa, mem.e_mpa)
        if bs_mm < N_mm + res.gap_mm - 1.0 and not (bs_obj and bs_obj.get("needed")):
            checks_local.append((f"نیاز به سخت‌کننده اتکایی جان (N={N_mm:.0f}mm)", round((N_mm + res.gap_mm) / max(1.0, bs_mm), 3)))

    worst_lbl, worst_dcr = max(checks_local, key=lambda it: it[1]) if checks_local else ("-", 0.0)
    worst_dcr = round(worst_dcr, 3)
    return {
        "beam_name": mem.beam_name,
        "beam_label": mem.beam_label,
        "story": mem.story,
        "end_tag": mem.end_tag,
        "support_kind": mem.support_kind,
        "support_section": mem.support_section,
        "ru_kN": round(ru, 1),
        "dcr": worst_dcr,
        "is_ok": worst_dcr <= 1.001,
        "fail_reason": "" if worst_dcr <= 1.001 else worst_lbl,
    }
