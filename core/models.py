# -*- coding: utf-8 -*-
"""
core/models.py
دیتامدل‌های استاندارد و مستقل از ETABS (واحد داخلی قفل‌شده: kN و m)
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field, asdict
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


# نگاشت استاندارد کد واحدهای ETABS OAPI (مستقل از comtypes.gen)
ETABS_UNITS: Dict[int, str] = {
    1: "lb_in_F",
    2: "lb_ft_F",
    3: "kip_in_F",
    4: "kip_ft_F",
    5: "kN_mm_C",
    6: "kN_m_C",
    7: "kgf_mm_C",
    8: "kgf_m_C",
    9: "N_mm_C",
    10: "N_m_C",
    11: "Ton_mm_C",
    12: "Ton_m_C",
    13: "kN_cm_C",
    14: "kgf_cm_C",
    15: "N_cm_C",
    16: "Ton_cm_C",
}

UNIT_KN_M_C = 6

# کد نوع مقاطع در PropFrame.GetTypeOAPI
PROP_TYPE_MAP: Dict[int, str] = {
    1: "I",
    2: "CHANNEL",
    3: "TEE",
    4: "ANGLE",
    5: "DOUBLE_ANGLE",
    6: "BOX",
    7: "PIPE",
    8: "RECT",
    9: "CIRCLE",
    11: "DOUBLE_CHANNEL",
    12: "GENERAL",
    13: "SECTION_DESIGNER",
    27: "AUTO_SELECT",
    28: "BUILTUP_I_COVERPLATE",
    29: "BUILTUP_I_HYBRID",
    30: "BUILTUP_U_HYBRID",
}


def _clean_for_json(obj: Any) -> Any:
    """تبدیل ایمن انواع NumPy/Tuple/NaN به ساختار استاندارد JSON."""
    if isinstance(obj, dict):
        return {str(k): _clean_for_json(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_clean_for_json(v) for v in obj]
    if isinstance(obj, float):
        return 0.0 if (math.isnan(obj) or math.isinf(obj)) else obj
    if hasattr(obj, "item") and callable(obj.item):  # پشتیبانی از numpy scalars بدون نیاز به ایمپورت numpy
        return _clean_for_json(obj.item())
    return obj


@dataclass
class MaterialProps:
    """مشخصات مصالح فولادی (تنش‌ها بر حسب kN/m²؛ مثلاً 240 MPa = 240000 kN/m²)."""
    name: str
    fy: float = 240_000.0
    fu: float = 370_000.0
    efy: float = 276_000.0      # Ry * Fy
    efu: float = 425_500.0      # Rt * Fu
    e: float = 200_000_000.0    # 200 GPa = 2e8 kN/m²
    nu: float = 0.30
    source: str = "OAPI"        # "OAPI" | "DEFAULT"

    @property
    def ry(self) -> float:
        return (self.efy / self.fy) if self.fy > 0 else 1.15

    @property
    def rt(self) -> float:
        return (self.efu / self.fu) if self.fu > 0 else 1.15

    @property
    def fy_mpa(self) -> float:
        return self.fy / 1000.0

    @property
    def fu_mpa(self) -> float:
        return self.fu / 1000.0

    @property
    def cpr(self) -> float:
        if self.fy <= 0:
            return 1.15
        val = (self.fy + self.fu) / (2.0 * self.fy)
        return max(1.1, min(1.2, val))


@dataclass
class SectionGeometry:
    """مشخصات هندسی و مقطعی استاندارد برای همه انواع مقاطع (واحد: متر)."""
    name: str
    prop_type_code: int = 0
    shape_family: str = "UNKNOWN"    # "I" | "BOX" | "CRS" | "DOUBLE_I" | "CHANNEL" | "TEE" | "RECT" | "PIPE" | "SD_OTHER"
    material_name: str = ""

    # ابعاد اصلی (متر)
    d: float = 0.0                   # عمق کل (T3)
    bf: float = 0.0                  # عرض بال بالایی (T2)
    tf: float = 0.0                  # ضخامت بال بالایی
    tw: float = 0.0                  # ضخامت جان
    bf_bot: float = 0.0              # عرض بال پایینی (در مقاطع نامتقارن)
    tf_bot: float = 0.0              # ضخامت بال پایینی
    r_fillet: float = 0.0            # شعاع ماهیچه (در صورت وجود)
    # ابعاد مقطع I دوم در ستون صلیبی نامتقارن (CRS_ASYM) — در صورت صفر بودن برابر مقطع اول فرض می‌شود
    d2: float = 0.0
    bf2: float = 0.0
    tf2: float = 0.0
    tw2: float = 0.0

    # مشخصات مقطعی (متر، متر مربع، متر مکعب، متر به توان چهار)
    area: float = 0.0
    as2: float = 0.0
    as3: float = 0.0
    j: float = 0.0
    i22: float = 0.0
    i33: float = 0.0
    s22: float = 0.0
    s33: float = 0.0
    z22: float = 0.0
    z33: float = 0.0
    r22: float = 0.0
    r33: float = 0.0

    # متادیتای دیباگ
    source: str = "OAPI"             # "OAPI" | "SD_SHAPE_API" | "NAME_PARSER" | "MANUAL"
    sd_subshapes: List[Dict[str, Any]] = field(default_factory=list)

    @property
    def is_valid_geometry(self) -> bool:
        return self.d > 0.0 and self.bf > 0.0

    @property
    def k_fillet(self) -> float:
        """فاصله k برای کنترل‌های جان (در نبود ماهیچه برابر tf)."""
        return self.tf + self.r_fillet if self.r_fillet > 0 else self.tf

    @property
    def d_sec2(self) -> float:
        return self.d2 if self.d2 > 1e-6 else self.d

    @property
    def bf_sec2(self) -> float:
        return self.bf2 if self.bf2 > 1e-6 else self.bf

    @property
    def tf_sec2(self) -> float:
        return self.tf2 if self.tf2 > 1e-6 else self.tf

    @property
    def tw_sec2(self) -> float:
        return self.tw2 if self.tw2 > 1e-6 else self.tw

    def effective_shear_area(self, local_axis: str = "V2") -> float:
        """مساحت موثر برشی چشمه اتصال برای هر نوع مقطع (شامل صلیبی متقارن و نامتقارن)."""
        if self.shape_family == "BOX":
            return 2.0 * self.d * self.tw
        if self.shape_family in ("CRS", "CRS_ASYM"):
            if local_axis == "V2":
                return self.d * self.tw + 2.0 * self.bf_sec2 * self.tf_sec2
            return self.d_sec2 * self.tw_sec2 + 2.0 * self.bf * self.tf
        if self.shape_family == "DOUBLE_I":
            return 2.0 * self.d * self.tw
        if self.shape_family in ("I", "CHANNEL", "TEE"):
            if local_axis == "V2":
                return self.d * self.tw
            return (2.0 * self.bf * self.tf) if self.shape_family == "I" else self.as3
        return self.as2 if local_axis == "V2" else self.as3


@dataclass
class StationForces:
    """نیروهای داخلی یک عضو در ایستگاه‌های طولی (پشتیبانی از هر تعداد ایستگاه و Min/Max طیفی)."""
    stations: List[float] = field(default_factory=list)
    p: List[float] = field(default_factory=list)
    v2: List[float] = field(default_factory=list)
    v3: List[float] = field(default_factory=list)
    t: List[float] = field(default_factory=list)
    m2: List[float] = field(default_factory=list)
    m3: List[float] = field(default_factory=list)
    step_types: List[str] = field(default_factory=list)  # "" | "Max" | "Min"

    def _values_at_position(self, arr: List[float], position: str) -> float:
        """
        برگشت بیشینه قدرمطلق نیرو در موقعیت 'start' | 'mid' | 'end' | 'max'
        مستقل از تعداد ایستگاه‌ها (۳، ۶، ۱۱ یا بیشتر).
        """
        if not arr or not self.stations:
            return 0.0
        n = min(len(arr), len(self.stations))
        if position == "max":
            return max(abs(arr[i]) for i in range(n))

        s_min = min(self.stations[:n])
        s_max = max(self.stations[:n])
        s_mid = 0.5 * (s_min + s_max)
        tol = max(1e-3, 0.02 * (s_max - s_min))

        if position == "start":
            target = s_min
        elif position == "end":
            target = s_max
        else:
            target = s_mid

        matched = [abs(arr[i]) for i in range(n) if abs(self.stations[i] - target) <= tol]
        if matched:
            return max(matched)

        # نزدیک‌ترین ایستگاه به target در صورت نبود نقطه دقیق در وسط
        closest_idx = min(range(n), key=lambda i: abs(self.stations[i] - target))
        return abs(arr[closest_idx])

    def get_abs(self, component: str, position: str = "max") -> float:
        comp_map = {
            "P": self.p, "PU": self.p,
            "V2": self.v2, "V3": self.v3,
            "T": self.t, "M2": self.m2, "M3": self.m3,
        }
        arr = comp_map.get(component.upper(), [])
        return self._values_at_position(arr, position)

    def get_compression_tension_p(self, position: str = "mid") -> Tuple[float, float]:
        """
        برگشت (max_compression_kN, max_tension_kN) هر دو با علامت مثبت.
        قرارداد علامت ETABS: P < 0 فشار (Compression) و P > 0 کشش (Tension).
        """
        if not self.p or not self.stations:
            return 0.0, 0.0
        n = min(len(self.p), len(self.stations))
        if position == "max":
            vals = self.p[:n]
        else:
            s_min, s_max = min(self.stations[:n]), max(self.stations[:n])
            s_mid = 0.5 * (s_min + s_max)
            tol = max(1e-3, 0.02 * (s_max - s_min))
            target = s_min if position == "start" else (s_max if position == "end" else s_mid)
            vals = [self.p[i] for i in range(n) if abs(self.stations[i] - target) <= tol]
            if not vals:
                ci = min(range(n), key=lambda i: abs(self.stations[i] - target))
                vals = [self.p[ci]]
        comp = max((max(0.0, -float(v)) for v in vals), default=0.0)
        tens = max((max(0.0, float(v)) for v in vals), default=0.0)
        return comp, tens

    def get_records_at_position(self, position: str = "start") -> List[Dict[str, Any]]:
        """برگشت رکوردهای هم‌زمان (P, V2, V3, T, M2, M3) در ایستگاه شروع یا انتهای عضو (مخصوص بیس‌پلیت!)."""
        if not self.stations:
            return []
        n = min(len(self.stations), len(self.p), len(self.v2), len(self.v3), len(self.m2), len(self.m3))
        if n <= 0:
            return []
        s_min, s_max = min(self.stations[:n]), max(self.stations[:n])
        tol = max(1e-3, 0.02 * (s_max - s_min))
        target = s_min if position == "start" else s_max
        idxs = [i for i in range(n) if abs(self.stations[i] - target) <= tol]
        if not idxs:
            idxs = [min(range(n), key=lambda i: abs(self.stations[i] - target))]
        out: List[Dict[str, Any]] = []
        for i in idxs:
            st_lbl = str(self.step_types[i]) if i < len(self.step_types) else ""
            t_val = float(self.t[i]) if i < len(self.t) else 0.0
            out.append({
                "step": st_lbl,
                "P": round(float(self.p[i]), 3),
                "V2": round(float(self.v2[i]), 3),
                "V3": round(float(self.v3[i]), 3),
                "T": round(t_val, 3),
                "M2": round(float(self.m2[i]), 3),
                "M3": round(float(self.m3[i]), 3),
            })
        return out


@dataclass
class BeamData:
    """داده کامل یک تیر استخراج‌شده از ETABS."""
    name: str
    label: str
    story: str
    section_name: str
    auto_select_list: str = ""
    length_geom: float = 0.0
    length_real: float = 0.0
    offset_i: float = 0.0
    offset_j: float = 0.0

    point_i: str = ""
    point_j: str = ""
    coord_i: Tuple[float, float, float] = (0.0, 0.0, 0.0)
    coord_j: Tuple[float, float, float] = (0.0, 0.0, 0.0)

    direction: str = "Other"            # "X" | "Y" | "Other"
    angle_deg: float = 0.0
    pin_status: str = "Fixed"           # "Fixed" | "Pinned-Pinned" | "Pinned-Start" | "Pinned-End"
    releases_i: Tuple[bool, ...] = (False, False, False, False, False, False)
    releases_j: Tuple[bool, ...] = (False, False, False, False, False, False)

    # بارهای گسترده معادل استخراج‌شده به تفکیک Load Case (kN/m)
    gravity_q_by_case: Dict[str, float] = field(default_factory=dict)
    qu_seismic: float = 0.0             # بار گسترده ترکیب ثقلی لرزه‌ای (kN/m)
    vu_max_gravity: float = 0.0         # برش بیشینه ثقلی جهت کنترل‌های تکمیلی
    vu_lrfd_i: float = 0.0              # برش ثقلی LRFD انتهای I (max(1.4D, 1.2D+1.6L+0.5S)) بر حسب kN
    vu_lrfd_j: float = 0.0              # برش ثقلی LRFD انتهای J (max(1.4D, 1.2D+1.6L+0.5S)) بر حسب kN

    # ارجاع اختیاری به مقادیر حل‌شده
    section: Optional[SectionGeometry] = None
    material: Optional[MaterialProps] = None


@dataclass
class ColumnData:
    """داده کامل یک ستون استخراج‌شده از ETABS."""
    name: str
    label: str
    story: str
    section_name: str
    auto_select_list: str = ""
    length_geom: float = 0.0
    length_real: float = 0.0
    offset_i: float = 0.0
    offset_j: float = 0.0

    point_i: str = ""
    point_j: str = ""
    coord_i: Tuple[float, float, float] = (0.0, 0.0, 0.0)
    coord_j: Tuple[float, float, float] = (0.0, 0.0, 0.0)
    local_angle_deg: float = 0.0        # زاویه چرخش محور محلی ستون (برای تشخیص صحیح محورهای قوی/ضعیف)

    # نیروهای استخراج‌شده به تفکیک نام ترکیب بار یا کیس
    forces_by_combo: Dict[str, StationForces] = field(default_factory=dict)
    # نیروهای محوری تشدیدیافته (چه از همین مدل، چه از فایل تشدید جداگانه)
    pu_tashdid_x: Dict[str, float] = field(default_factory=lambda: {"start": 0.0, "mid": 0.0, "end": 0.0})
    pu_tashdid_y: Dict[str, float] = field(default_factory=lambda: {"start": 0.0, "mid": 0.0, "end": 0.0})
    # مقادیر علامت‌دار مجزای فشار و کشش تشدیدیافته (هر دو مقدار مثبت برحسب kN؛ قرارداد ETABS: P<0 فشار، P>0 کشش)
    pu_tashdid_comp_x: Dict[str, float] = field(default_factory=lambda: {"start": 0.0, "mid": 0.0, "end": 0.0})
    pu_tashdid_comp_y: Dict[str, float] = field(default_factory=lambda: {"start": 0.0, "mid": 0.0, "end": 0.0})
    pu_tashdid_tens_x: Dict[str, float] = field(default_factory=lambda: {"start": 0.0, "mid": 0.0, "end": 0.0})
    pu_tashdid_tens_y: Dict[str, float] = field(default_factory=lambda: {"start": 0.0, "mid": 0.0, "end": 0.0})
    # رکوردهای کامل نیروهای هم‌زمان پای ستون‌های متکی بر پی برای طراحی کف‌ستون (بند ۱۰-۳-۲-۱۴)
    is_base_column: bool = False
    tashdid_base_records: List[Dict[str, Any]] = field(default_factory=list)

    section: Optional[SectionGeometry] = None
    material: Optional[MaterialProps] = None

    def get_scwb_pu(self, global_dir: str, position: str = "mid") -> float:
        """برگشت نیروی محوری فشاری تشدیدیافته (kN، غیرمنفی) برای روابط SCWB و چشمه اتصال (سازگار با Snapshotهای قدیمی)."""
        is_x = (str(global_dir).upper() == "X")
        comp_d = self.pu_tashdid_comp_x if is_x else self.pu_tashdid_comp_y
        tens_d = self.pu_tashdid_tens_x if is_x else self.pu_tashdid_tens_y
        leg_d = self.pu_tashdid_x if is_x else self.pu_tashdid_y
        has_signed = any(float(v or 0.0) > 0.0 for v in comp_d.values()) or any(float(v or 0.0) > 0.0 for v in tens_d.values())
        if has_signed:
            return max(0.0, float(comp_d.get(position, 0.0) or 0.0))
        return max(0.0, float(leg_d.get(position, 0.0) or 0.0))


@dataclass
class BraceData:
    """داده یک عضو مهاربند (آماده برای فاز ۳: کنترل‌های EBF و CBF)."""
    name: str
    label: str
    story: str
    section_name: str
    length_geom: float = 0.0
    point_i: str = ""
    point_j: str = ""
    coord_i: Tuple[float, float, float] = (0.0, 0.0, 0.0)
    coord_j: Tuple[float, float, float] = (0.0, 0.0, 0.0)
    angle_deg_vertical: float = 0.0
    forces_by_combo: Dict[str, StationForces] = field(default_factory=dict)
    section: Optional[SectionGeometry] = None
    material: Optional[MaterialProps] = None


@dataclass
class JointData:
    """توپولوژی کامل یک گره اتصال تیر به ستون (و مهاربند)."""
    name: str
    coord: Tuple[float, float, float] = (0.0, 0.0, 0.0)
    story: str = ""
    x_beams: List[str] = field(default_factory=list)
    y_beams: List[str] = field(default_factory=list)
    other_beams: List[str] = field(default_factory=list)
    column_above: Optional[str] = None
    column_below: Optional[str] = None
    braces: List[str] = field(default_factory=list)

    @property
    def is_roof(self) -> bool:
        return self.column_above is None


@dataclass
class LoadMapping:
    """
    نگاشت مستقل از نام بارهای پروژه!
    به‌جای هاردکد کردن DL/SDL/LL1.0، نام کیس‌ها و ترکیب‌بارهای واقعی هر پروژه اینجا ذخیره می‌شود.
    """
    dead_cases: List[str] = field(default_factory=list)           # ضریب پیش‌فرض 1.2
    live_full_cases: List[str] = field(default_factory=list)      # ضریب پیش‌فرض 1.0 (زنده غیرقابل کاهش / پارتیشن)
    live_reduced_cases: List[str] = field(default_factory=list)   # ضریب پیش‌فرض 0.5 (زنده معمولی مسکونی)
    snow_cases: List[str] = field(default_factory=list)           # ضریب پیش‌فرض 0.2
    quake_x_combos: List[str] = field(default_factory=list)       # ترکیب‌بارهای زلزله X (برای Mr و Pu پنل‌زون)
    quake_y_combos: List[str] = field(default_factory=list)       # ترکیب‌بارهای زلزله Y
    tashdid_x_combos: List[str] = field(default_factory=list)     # ترکیب‌بار تشدید X (برای SCWB)
    tashdid_y_combos: List[str] = field(default_factory=list)     # ترکیب‌بار تشدید Y

    # ضرایب ترکیب ثقلی هم‌زمان با زلزله (قابل تغییر توسط کاربر)
    factor_dead: float = 1.2
    factor_live_full: float = 1.0
    factor_live_reduced: float = 0.5
    factor_snow: float = 0.2

    def all_gravity_cases(self) -> List[str]:
        seen: List[str] = []
        for grp in (self.dead_cases, self.live_full_cases, self.live_reduced_cases, self.snow_cases):
            for c in grp:
                if c and c not in seen:
                    seen.append(c)
        return seen

    def compute_seismic_gravity(self, values_by_case: Dict[str, float]) -> float:
        """محاسبه مقدار ترکیب ثقلی هم‌زمان با زلزله برای هر کمیت (q یا Pu یا V)."""
        total = 0.0
        for c in self.dead_cases:
            total += self.factor_dead * values_by_case.get(c, 0.0)
        for c in self.live_full_cases:
            total += self.factor_live_full * values_by_case.get(c, 0.0)
        for c in self.live_reduced_cases:
            total += self.factor_live_reduced * values_by_case.get(c, 0.0)
        for c in self.snow_cases:
            total += self.factor_snow * values_by_case.get(c, 0.0)
        return total

    def compute_gravity_lrfd(self, values_by_case: Dict[str, float]) -> float:
        """ترکیب ثقلی کامل LRFD مبحث ۶ برای طراحی اتصالات ساده: max(1.4D, 1.2D + 1.6L + 0.5S)."""
        d_sum = sum(abs(values_by_case.get(c, 0.0)) for c in self.dead_cases)
        l_sum = sum(abs(values_by_case.get(c, 0.0)) for c in (self.live_full_cases + self.live_reduced_cases))
        s_sum = sum(abs(values_by_case.get(c, 0.0)) for c in self.snow_cases)
        c1 = 1.4 * d_sum
        c2 = 1.2 * d_sum + 1.6 * l_sum + 0.5 * s_sum
        c3 = 1.2 * d_sum + 1.0 * l_sum + 1.6 * s_sum
        return max(c1, c2, c3)


@dataclass
class BeamCrossingData:
    """تقاطع میانی دو تیر فولادی هم‌تراز در پلان (نیازمند اتصال پیوسته تیر روی تیر — Alt 1 یا Alt 2)."""
    crossing_id: str
    story: str
    main_beam_name: str                 # تیر اصلی (یکسره و دست‌نخورده)
    main_beam_label: str
    main_section: str
    cross_beam_name: str                # تیر عبوری پیوسته (برش در دو سمت تیر اصلی + ورق پیوستگی)
    cross_beam_label: str
    cross_section: str
    intersection_xy_m: Tuple[float, float] = (0.0, 0.0)
    intersection_z_m: float = 0.0
    main_t_param: float = 0.5           # موقعیت نسبی تقاطع روی تیر اصلی (0..1)
    cross_t_param: float = 0.5          # موقعیت نسبی تقاطع روی تیر عبوری (0..1)
    angle_deg: float = 90.0             # زاویه تقاطع دو تیر (درجه)
    alt_mode: str = "ALT1"              # ALT1 (عمق متفاوت) | ALT2 (هم‌عمق)



@dataclass
class SlabData:
    """هندسه یک پنل دال یا بازشو (AreaObj) استخراج‌شده از ETABS."""
    name: str
    story: str
    section_name: str = ""
    is_opening: bool = False
    thickness_mm: float = 150.0
    slab_type: str = "SLAB"
    z_m: float = 0.0
    points_xy_m: List[Tuple[float, float]] = field(default_factory=list)


@dataclass
class StructuralModelSnapshot:
    """
    عکس لحظه‌ای کامل از مدل استخراج‌شده ETABS.
    می‌تواند در JSON ذخیره شود و کل طراحی/تیپ‌بندی بدون باز بودن ETABS روی آن اجرا شود.
    """
    model_filename: str = ""
    etabs_version: str = ""
    extracted_at: str = field(default_factory=lambda: datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    units: str = "kN_m_C"

    available_load_patterns: Dict[str, str] = field(default_factory=dict)  # name -> type_str
    available_load_cases: List[str] = field(default_factory=list)
    available_load_combos: List[str] = field(default_factory=list)
    load_mapping: LoadMapping = field(default_factory=LoadMapping)

    materials: Dict[str, MaterialProps] = field(default_factory=dict)
    sections: Dict[str, SectionGeometry] = field(default_factory=dict)
    beams: Dict[str, BeamData] = field(default_factory=dict)
    columns: Dict[str, ColumnData] = field(default_factory=dict)
    braces: Dict[str, BraceData] = field(default_factory=dict)
    joints: Dict[str, JointData] = field(default_factory=dict)
    beam_crossings: List[BeamCrossingData] = field(default_factory=list)
    slabs: Dict[str, SlabData] = field(default_factory=dict)
    tashdid_source_info: Dict[str, Any] = field(default_factory=dict)
    diagnostics: List[Dict[str, Any]] = field(default_factory=list)

    def detect_beam_crossings(self, alt2_depth_tol_mm: float = 35.0) -> List[BeamCrossingData]:
        """
        تشخیص خودکار تمام تقاطع‌های میانی واقعی تیر-از-تیر فولادی (Mid-Span Beam Crossings) در کل ساختمان
        برای طراحی اتصال پیوسته تیر (Alt 1 و Alt 2) و برش دوطرفه در Tekla/BIM.
        مقاطع مجازی/دیوار (b0, None, Dummy) و اعضای بتنی خودکار فیلتر می‌شوند.
        """
        import math as _m

        skip_secs = {"B0", "NONE", "NULL", "DUMMY", "WALL", ""}
        by_story: Dict[str, List[BeamData]] = {}
        for bm in self.beams.values():
            sec = bm.section
            if sec is None or not sec.is_valid_geometry or sec.d < 0.08:
                continue
            sn = (bm.section_name or "").upper().strip()
            if sn in skip_secs:
                continue
            if (sec.shape_family or "").upper() in ("RECT", "RECTANGLE", "CIRCLE") or sec.tw <= 1e-6 or sec.tf <= 1e-6:
                continue
            mat = bm.material
            if mat is not None and (str(getattr(mat, "material_type", "") or "").lower() == "concrete" or (mat.name or "").upper().startswith(("C2", "C3", "C4", "CONC", "FC"))):
                continue
            by_story.setdefault(bm.story or "STORY1", []).append(bm)

        def _seg_hit(p1, p2, p3, p4):
            x1, y1 = p1[0], p1[1]
            x2, y2 = p2[0], p2[1]
            x3, y3 = p3[0], p3[1]
            x4, y4 = p4[0], p4[1]
            denom = (x1 - x2) * (y3 - y4) - (y1 - y2) * (x3 - x4)
            if abs(denom) < 1e-8:
                return None
            t = ((x1 - x3) * (y3 - y4) - (y1 - y3) * (x3 - x4)) / denom
            u = -((x1 - x2) * (y1 - y3) - (y1 - y2) * (x1 - x3)) / denom
            if not (0.02 < t < 0.98 and 0.02 < u < 0.98):
                return None
            L1 = _m.hypot(x2 - x1, y2 - y1)
            L2 = _m.hypot(x4 - x3, y4 - y3)
            if min(t, 1.0 - t) * L1 < 0.14 or min(u, 1.0 - u) * L2 < 0.14:
                return None
            ix = x1 + t * (x2 - x1)
            iy = y1 + t * (y2 - y1)
            cos_a = abs(((x2 - x1) * (x4 - x3) + (y2 - y1) * (y4 - y3)) / max(1e-9, L1 * L2))
            ang = _m.degrees(_m.acos(max(-1.0, min(1.0, cos_a))))
            if ang < 12.0:
                return None
            return (ix, iy, t, u, ang)

        found: List[BeamCrossingData] = []
        for st, lst in sorted(by_story.items()):
            n = len(lst)
            for i in range(n):
                b1 = lst[i]
                z1 = 0.5 * (b1.coord_i[2] + b1.coord_j[2])
                for j in range(i + 1, n):
                    b2 = lst[j]
                    z2 = 0.5 * (b2.coord_i[2] + b2.coord_j[2])
                    # فقط تیرهای هم‌تراز T.O.S. (یا دارای همپوشانی ارتفاعی)
                    if abs(z1 - z2) > max(0.15, min(b1.section.d, b2.section.d) * 0.65):
                        continue
                    hit = _seg_hit(b1.coord_i, b1.coord_j, b2.coord_i, b2.coord_j)
                    if hit is None:
                        continue
                    ix, iy, t1, t2, ang = hit

                    # تعیین تیر اصلی (یکسره) در برابر تیر عبوری (برش و پیوستگی):
                    # ۱) تیر عمیق‌تر اصلی است؛ ۲) در هم‌عمق، Fixed بر Pinned مقدم است؛ ۳) بال عریض‌تر
                    def _rank(b: BeamData):
                        return (
                            round(b.section.d, 3),
                            1 if (b.pin_status or "Fixed") == "Fixed" else 0,
                            round(b.section.bf, 3),
                        )

                    if _rank(b1) >= _rank(b2):
                        main_b, cross_b, t_m, t_c = b1, b2, t1, t2
                    else:
                        main_b, cross_b, t_m, t_c = b2, b1, t2, t1

                    d_diff_mm = abs(main_b.section.d - cross_b.section.d) * 1000.0
                    alt_mode = "ALT2" if d_diff_mm <= alt2_depth_tol_mm else "ALT1"
                    cid = f"{st}:{cross_b.name}X{main_b.name}"
                    found.append(BeamCrossingData(
                        crossing_id=cid,
                        story=st,
                        main_beam_name=main_b.name,
                        main_beam_label=main_b.label,
                        main_section=main_b.section_name,
                        cross_beam_name=cross_b.name,
                        cross_beam_label=cross_b.label,
                        cross_section=cross_b.section_name,
                        intersection_xy_m=(round(ix, 4), round(iy, 4)),
                        intersection_z_m=round(0.5 * (z1 + z2), 4),
                        main_t_param=round(t_m, 5),
                        cross_t_param=round(t_c, 5),
                        angle_deg=round(ang, 2),
                        alt_mode=alt_mode,
                    ))
        self.beam_crossings = found
        return found

    def link_references(self) -> None:
        """متصل کردن ارجاع section و material برای همه تیرها، ستون‌ها و مهاربندها."""
        for col_map in (self.beams, self.columns, self.braces):
            for obj in col_map.values():
                sec = self.sections.get(obj.section_name)
                obj.section = sec
                if sec and sec.material_name in self.materials:
                    obj.material = self.materials[sec.material_name]
        if not self.beam_crossings:
            self.detect_beam_crossings()

    def save_json(self, filepath: str | Path) -> Path:
        p = Path(filepath)
        p.parent.mkdir(parents=True, exist_ok=True)
        # جلوگیری از تکرار section/material داخل هر عضو هنگام ذخیره
        raw = asdict(self)
        for group_key in ("beams", "columns", "braces"):
            for item in raw[group_key].values():
                item["section"] = None
                item["material"] = None
        with open(p, "w", encoding="utf-8") as f:
            json.dump(_clean_for_json(raw), f, ensure_ascii=False, indent=2)
        return p

    @classmethod
    def load_json(cls, filepath: str | Path) -> "StructuralModelSnapshot":
        with open(filepath, "r", encoding="utf-8") as f:
            data = json.load(f)

        snap = cls(
            model_filename=data.get("model_filename", ""),
            etabs_version=data.get("etabs_version", ""),
            extracted_at=data.get("extracted_at", ""),
            units=data.get("units", "kN_m_C"),
            available_load_patterns=data.get("available_load_patterns", {}),
            available_load_cases=data.get("available_load_cases", []),
            available_load_combos=data.get("available_load_combos", []),
            load_mapping=LoadMapping(**data.get("load_mapping", {})),
            tashdid_source_info=data.get("tashdid_source_info", {}),
            diagnostics=data.get("diagnostics", []),
        )
        for k, v in data.get("materials", {}).items():
            snap.materials[k] = MaterialProps(**v)
        for k, v in data.get("sections", {}).items():
            snap.sections[k] = SectionGeometry(**v)
        for k, v in data.get("beams", {}).items():
            v.pop("section", None)
            v.pop("material", None)
            v["coord_i"] = tuple(v.get("coord_i", (0.0, 0.0, 0.0)))
            v["coord_j"] = tuple(v.get("coord_j", (0.0, 0.0, 0.0)))
            v["releases_i"] = tuple(v.get("releases_i", (False,) * 6))
            v["releases_j"] = tuple(v.get("releases_j", (False,) * 6))
            snap.beams[k] = BeamData(**v)
        for k, v in data.get("columns", {}).items():
            v.pop("section", None)
            v.pop("material", None)
            v["coord_i"] = tuple(v.get("coord_i", (0.0, 0.0, 0.0)))
            v["coord_j"] = tuple(v.get("coord_j", (0.0, 0.0, 0.0)))
            fc_raw = v.pop("forces_by_combo", {})
            col_obj = ColumnData(**{ck_f: cv_f for ck_f, cv_f in v.items() if ck_f in ColumnData.__dataclass_fields__})
            col_obj.forces_by_combo = {ck: StationForces(**cv) for ck, cv in fc_raw.items()}
            snap.columns[k] = col_obj
        for k, v in data.get("braces", {}).items():
            v.pop("section", None)
            v.pop("material", None)
            v["coord_i"] = tuple(v.get("coord_i", (0.0, 0.0, 0.0)))
            v["coord_j"] = tuple(v.get("coord_j", (0.0, 0.0, 0.0)))
            fc_raw = v.pop("forces_by_combo", {})
            br_obj = BraceData(**v)
            br_obj.forces_by_combo = {ck: StationForces(**cv) for ck, cv in fc_raw.items()}
            snap.braces[k] = br_obj
        for k, v in data.get("joints", {}).items():
            v["coord"] = tuple(v.get("coord", (0.0, 0.0, 0.0)))
            snap.joints[k] = JointData(**v)
        for item in data.get("beam_crossings", []):
            it = dict(item)
            it["intersection_xy_m"] = tuple(it.get("intersection_xy_m", (0.0, 0.0)))
            snap.beam_crossings.append(BeamCrossingData(**it))

        for k, v in data.get("slabs", {}).items():
            sv = dict(v)
            sv["points_xy_m"] = [tuple(pt) for pt in sv.get("points_xy_m", [])]
            snap.slabs[k] = SlabData(**sv)
        snap.link_references()
        return snap