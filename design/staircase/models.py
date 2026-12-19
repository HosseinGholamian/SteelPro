# -*- coding: utf-8 -*-
"""
design/staircase/models.py
دیتامدل‌های پایه، کاتالوگ کامل اشتال (IPE / UNP) و ساختار لایه‌های قابل‌ویرایش دیتیل راهپله فولادی
منطبق با مباحث ۳، ۴، ۶ و ۱۰ مقررات ملی ساختمان و پیوست ۶ استاندارد ۲۸۰۰ (ویرایش چهارم)
"""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any, Dict, List, Optional

from design.base import CheckItem


# ==============================================================================
# ۱. کاتالوگ دقیق جدول اشتال برای پروفیل‌های شمشیری و تیر پاگرد (IPE و UNP)
#    واحدها: d, bf, tf, tw, r1 (mm) | w_kg_m (kg/m) | A (cm²) | Ix, Iy, J (cm⁴) | Sx, Zx (cm³) | ry (cm)
# ==============================================================================
STAIR_PROFILE_CATALOG: Dict[str, Dict[str, Any]] = {
    "IPE120": {"family": "IPE", "d_mm": 120, "bf_mm": 64,  "tf_mm": 6.3,  "tw_mm": 4.4, "r1_mm": 7.0,  "w_kg_m": 10.4, "A_cm2": 13.2, "Ix_cm4": 318.0,   "Sx_cm3": 53.0,  "Zx_cm3": 60.7,  "Iy_cm4": 27.7,  "ry_cm": 1.45, "J_cm4": 1.74},
    "IPE140": {"family": "IPE", "d_mm": 140, "bf_mm": 73,  "tf_mm": 6.9,  "tw_mm": 4.7, "r1_mm": 7.0,  "w_kg_m": 12.9, "A_cm2": 16.4, "Ix_cm4": 541.0,   "Sx_cm3": 77.3,  "Zx_cm3": 88.3,  "Iy_cm4": 44.9,  "ry_cm": 1.65, "J_cm4": 2.45},
    "IPE160": {"family": "IPE", "d_mm": 160, "bf_mm": 82,  "tf_mm": 7.4,  "tw_mm": 5.0, "r1_mm": 9.0,  "w_kg_m": 15.8, "A_cm2": 20.1, "Ix_cm4": 869.0,   "Sx_cm3": 109.0, "Zx_cm3": 124.0, "Iy_cm4": 68.3,  "ry_cm": 1.84, "J_cm4": 3.60},
    "IPE180": {"family": "IPE", "d_mm": 180, "bf_mm": 91,  "tf_mm": 8.0,  "tw_mm": 5.3, "r1_mm": 9.0,  "w_kg_m": 18.8, "A_cm2": 23.9, "Ix_cm4": 1317.0,  "Sx_cm3": 146.0, "Zx_cm3": 166.0, "Iy_cm4": 101.0, "ry_cm": 2.05, "J_cm4": 4.79},
    "IPE200": {"family": "IPE", "d_mm": 200, "bf_mm": 100, "tf_mm": 8.5,  "tw_mm": 5.6, "r1_mm": 12.0, "w_kg_m": 22.4, "A_cm2": 28.5, "Ix_cm4": 1943.0,  "Sx_cm3": 194.0, "Zx_cm3": 221.0, "Iy_cm4": 142.0, "ry_cm": 2.24, "J_cm4": 6.98},
    "IPE220": {"family": "IPE", "d_mm": 220, "bf_mm": 110, "tf_mm": 9.2,  "tw_mm": 5.9, "r1_mm": 12.0, "w_kg_m": 26.2, "A_cm2": 33.4, "Ix_cm4": 2772.0,  "Sx_cm3": 252.0, "Zx_cm3": 285.0, "Iy_cm4": 205.0, "ry_cm": 2.48, "J_cm4": 9.07},
    "IPE240": {"family": "IPE", "d_mm": 240, "bf_mm": 120, "tf_mm": 9.8,  "tw_mm": 6.2, "r1_mm": 15.0, "w_kg_m": 30.7, "A_cm2": 39.1, "Ix_cm4": 3892.0,  "Sx_cm3": 324.0, "Zx_cm3": 367.0, "Iy_cm4": 284.0, "ry_cm": 2.69, "J_cm4": 12.9},
    "IPE270": {"family": "IPE", "d_mm": 270, "bf_mm": 135, "tf_mm": 10.2, "tw_mm": 6.6, "r1_mm": 15.0, "w_kg_m": 36.1, "A_cm2": 45.9, "Ix_cm4": 5790.0,  "Sx_cm3": 429.0, "Zx_cm3": 484.0, "Iy_cm4": 420.0, "ry_cm": 3.02, "J_cm4": 15.9},
    "IPE300": {"family": "IPE", "d_mm": 300, "bf_mm": 150, "tf_mm": 10.7, "tw_mm": 7.1, "r1_mm": 15.0, "w_kg_m": 42.2, "A_cm2": 53.8, "Ix_cm4": 8356.0,  "Sx_cm3": 557.0, "Zx_cm3": 628.0, "Iy_cm4": 604.0, "ry_cm": 3.35, "J_cm4": 20.1},
    "UNP160": {"family": "UNP", "d_mm": 160, "bf_mm": 65,  "tf_mm": 10.5, "tw_mm": 7.5, "r1_mm": 10.5, "w_kg_m": 18.8, "A_cm2": 24.0, "Ix_cm4": 925.0,   "Sx_cm3": 116.0, "Zx_cm3": 138.0, "Iy_cm4": 85.3,  "ry_cm": 1.89, "J_cm4": 7.39},
    "UNP180": {"family": "UNP", "d_mm": 180, "bf_mm": 70,  "tf_mm": 11.0, "tw_mm": 8.0, "r1_mm": 11.0, "w_kg_m": 22.0, "A_cm2": 28.0, "Ix_cm4": 1350.0,  "Sx_cm3": 150.0, "Zx_cm3": 179.0, "Iy_cm4": 114.0, "ry_cm": 2.02, "J_cm4": 9.55},
    "UNP200": {"family": "UNP", "d_mm": 200, "bf_mm": 75,  "tf_mm": 11.5, "tw_mm": 8.5, "r1_mm": 11.5, "w_kg_m": 25.3, "A_cm2": 32.2, "Ix_cm4": 1910.0,  "Sx_cm3": 191.0, "Zx_cm3": 228.0, "Iy_cm4": 148.0, "ry_cm": 2.14, "J_cm4": 11.9},
    "UNP220": {"family": "UNP", "d_mm": 220, "bf_mm": 80,  "tf_mm": 12.5, "tw_mm": 9.0, "r1_mm": 12.5, "w_kg_m": 29.4, "A_cm2": 37.4, "Ix_cm4": 2690.0,  "Sx_cm3": 245.0, "Zx_cm3": 292.0, "Iy_cm4": 197.0, "ry_cm": 2.30, "J_cm4": 16.0},
    "UNP240": {"family": "UNP", "d_mm": 240, "bf_mm": 85,  "tf_mm": 13.0, "tw_mm": 9.5, "r1_mm": 13.0, "w_kg_m": 33.2, "A_cm2": 42.3, "Ix_cm4": 3600.0,  "Sx_cm3": 300.0, "Zx_cm3": 358.0, "Iy_cm4": 248.0, "ry_cm": 2.42, "J_cm4": 19.6},
    "UNP260": {"family": "UNP", "d_mm": 260, "bf_mm": 90,  "tf_mm": 14.0, "tw_mm": 10.0,"r1_mm": 14.0, "w_kg_m": 37.9, "A_cm2": 48.3, "Ix_cm4": 4820.0,  "Sx_cm3": 371.0, "Zx_cm3": 442.0, "Iy_cm4": 317.0, "ry_cm": 2.56, "J_cm4": 25.5},
}

IPE_STAIR_ORDER: List[str] = ["IPE140", "IPE160", "IPE180", "IPE200", "IPE220", "IPE240", "IPE270", "IPE300"]
UNP_STAIR_ORDER: List[str] = ["UNP160", "UNP180", "UNP200", "UNP220", "UNP240", "UNP260"]


# ==============================================================================
# ۲. ساختار لایه‌های قابل‌ویرایش دیتیل مصالح (برای محاسبه خودکار بار مرده)
# ==============================================================================
@dataclass
class StairMaterialLayer:
    id: str
    name_fa: str
    kind: str
    thickness_cm: float = 0.0
    density_kg_m3: float = 0.0
    area_load_kg_m2: float = 0.0
    nosing_cm: float = 3.0
    apply_on_ramp: bool = True
    apply_on_landing: bool = True
    enabled: bool = True

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "StairMaterialLayer":
        valid = {k: v for k, v in d.items() if k in cls.__dataclass_fields__}
        return cls(**valid)


@dataclass
class LayerLoadBreakdown:
    layer_id: str
    name_fa: str
    thickness_eq_m: float
    density_kg_m3: float
    correction_factor: float
    correction_formula: str
    load_kg_m2: float
    load_kN_m2: float

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


# ==============================================================================
# ۳. ورودی استخراج‌شده از پلان ETABS و تنظیمات قابل‌ویرایش/تأیید کاربر
# ==============================================================================
@dataclass
class StairStoryLevel:
    story_name: str
    z_bottom_m: float
    z_top_m: float
    height_m: float
    z_mid_landing_m: float = 0.0
    finish_thick_m: float = 0.10
    risers_total: int = 0
    risers_flight1: int = 0
    risers_flight2: int = 0
    riser_h_cm: float = 0.0
    tread_b_cm: float = 0.0
    type_id: str = "ST-T1"
    stair_layout: str = "TWO_FLIGHT"
    stringer_profile: str = ""
    landing_beam_profile: str = ""
    max_dcr: float = 0.0
    is_ok: bool = True
    detail_code: str = "Detail 1"

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class StairBoxExtraction:
    source: str = "MANUAL"
    story_ref: str = ""
    x_min_m: float = 0.0
    x_max_m: float = 4.50
    y_min_m: float = 0.0
    y_max_m: float = 2.60

    box_length_cc_m: float = 4.50
    box_width_cc_m: float = 2.60
    deduct_length_m: float = 0.20
    deduct_width_m: float = 0.20
    box_length_clear_m: float = 4.30
    box_width_clear_m: float = 2.40

    perimeter_beam_depth_m: float = 0.40
    perimeter_beam_names: List[str] = field(default_factory=list)
    corner_column_names: List[str] = field(default_factory=list)
    support_types: Dict[str, str] = field(default_factory=lambda: {
        "start_edge": "STEEL_BEAM",
        "mid_landing_edge": "STEEL_BEAM",
        "top_edge": "STEEL_BEAM",
    })
    stories: List[StairStoryLevel] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["stories"] = [s.to_dict() for s in self.stories]
        return d


@dataclass
class StairConfigInput:
    stair_layout: str = "TWO_FLIGHT"      # "ONE_FLIGHT" | "TWO_FLIGHT" | "THREE_FLIGHT"
    fit_mode: str = "OPTIMAL"             # "OPTIMAL" | "FILL_BOX"
    deck_system: str = "METAL_DECK"       # "METAL_DECK" | "COMPOSITE" | "JACK_ARCH" | "LIGHT_STEEL"
    occupancy: str = "RESIDENTIAL"        # "RESIDENTIAL" | "COMMERCIAL" | "HOSPITAL" | "EDUCATIONAL" | "ESCAPE"

    box_length_clear_m: float = 4.50
    box_width_clear_m: float = 2.40
    story_height_m: float = 3.20
    top_beam_depth_m: float = 0.40
    finish_thick_m: float = 0.10

    flight_width_override_m: float = 0.0
    landing_floor_len_override_m: float = 0.0
    landing_mid_len_override_m: float = 0.0
    eye_gap_override_m: float = 0.0
    riser_h_override_cm: float = 0.0
    tread_b_override_cm: float = 0.0
    n_risers_override: int = 0
    ramp_horiz_override_m: float = 0.0
    rotation_deg: int = 0
    flip_direction: bool = False

    live_load_kN_m2: float = 5.0
    floor_landing_built_with_slab: bool = False
    include_eye_in_load: bool = True
    use_ramp_load_for_landing: bool = False
    custom_layers: Optional[List[StairMaterialLayer]] = None

    stringers_per_flight: int = 2
    stringer_profile_override: str = "AUTO"
    landing_beam_profile_override: str = "AUTO"
    steel_grade: str = "ST37"
    weld_electrode: str = "E70"
    weld_inspection: str = "MABHAS10_1401"
    support_connection_type: str = "STEEL_BEAM_DOUBLE_ANGLE"
    fc_concrete_mpa: float = 25.0
    stair_seismic_mode: str = "ALL_PINNED"        # "ALL_PINNED" (مفصلی متعارف فولادی) | "SLIDING_P6" (لغزشی پیوست ۶)
    seismic_isolation_p6: bool = False
    conn_shear_mode: str = "ANALYSIS_ONLY"        # "ANALYSIS_ONLY" | "MAX_WITH_CAPACITY_PCT" | "CAPACITY_PCT_ONLY"
    conn_shear_capacity_pct: float = 0.45
    lateral_bracing_at_kinks: bool = False
    confirmed_by_user: bool = False

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        if self.custom_layers is not None:
            d["custom_layers"] = [ly.to_dict() for ly in self.custom_layers]
        return d


# ==============================================================================
# ۴. خروجی‌های گام ۱-الف: معماری، بارگذاری لایه‌ای و توزیع بار ETABS
# ==============================================================================
@dataclass
class StairArchitectureResult:
    stair_layout: str
    box_length_clear_m: float
    box_width_clear_m: float
    story_height_m: float

    n_flights: int
    flight_width_m: float
    eye_gap_m: float
    landing_floor_len_m: float
    landing_mid_len_m: float
    ramp_horiz_len_m: float
    ramp_slope_len_m: float
    slope_angle_deg: float
    cos_theta: float
    inv_cos_theta: float

    n_risers_total: int
    n_risers_per_flight: int
    n_treads_per_flight: int
    riser_h_cm: float
    tread_b_cm: float
    blondel_2h_plus_b_cm: float
    headroom_clear_cm: float
    seismic_gap_p6_mm: float

    # تمام فیلدهای دارای مقدار پیش‌فرض در انتهای کلاس (الزام Python dataclass)
    fit_mode: str = "OPTIMAL"
    used_length_m: float = 0.0
    used_width_m: float = 0.0
    unused_length_m: float = 0.0
    unused_width_m: float = 0.0
    n_risers_f1: int = 0
    n_risers_f2: int = 0
    n_risers_f3: int = 0
    ramp_mid_horiz_m: float = 0.0
    story_levels: List[StairStoryLevel] = field(default_factory=list)
    checks: List[CheckItem] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)

    @property
    def all_checks_ok(self) -> bool:
        return all(c.is_ok for c in self.checks)

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["story_levels"] = [s.to_dict() for s in self.story_levels]
        d["checks"] = [c.to_dict() for c in self.checks]
        d["all_checks_ok"] = self.all_checks_ok
        return d


@dataclass
class SupportReactionItem:
    support_id: str
    title_fa: str
    location_level: str
    tributary_area_m2: float
    support_length_m: float
    dead_point_kN: float
    live_point_kN: float
    factored_point_kN: float
    dead_line_kN_m: float
    live_line_kN_m: float
    factored_line_kN_m: float
    etabs_note: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class StairLoadingResult:
    deck_system: str
    stringer_profile_assumed: str
    layers_used: List[StairMaterialLayer] = field(default_factory=list)

    ramp_breakdown: List[LayerLoadBreakdown] = field(default_factory=list)
    landing_breakdown: List[LayerLoadBreakdown] = field(default_factory=list)

    ramp_dead_without_steel_kg_m2: float = 0.0
    ramp_steel_kg_m2: float = 0.0
    ramp_dead_total_kg_m2: float = 0.0
    ramp_dead_total_kN_m2: float = 0.0

    landing_dead_without_steel_kg_m2: float = 0.0
    landing_steel_kg_m2: float = 0.0
    landing_dead_total_kg_m2: float = 0.0
    landing_dead_total_kN_m2: float = 0.0

    live_load_kN_m2: float = 5.0
    live_load_kg_m2: float = 510.0
    live_load_etabs_type: str = "Reducible Live (ضریب 1.0 در ترکیب‌های لرزه‌ای)"

    stringer_tributary_width_m: float = 0.0
    q_dead_ramp_per_stringer_kN_m: float = 0.0
    q_live_ramp_per_stringer_kN_m: float = 0.0
    q_u_ramp_per_stringer_kN_m: float = 0.0

    q_dead_landing_per_stringer_kN_m: float = 0.0
    q_live_landing_per_stringer_kN_m: float = 0.0
    q_u_landing_per_stringer_kN_m: float = 0.0

    supports: List[SupportReactionItem] = field(default_factory=list)
    total_dead_weight_per_story_kN: float = 0.0
    total_live_load_per_story_kN: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["layers_used"] = [ly.to_dict() for ly in self.layers_used]
        d["ramp_breakdown"] = [b.to_dict() for b in self.ramp_breakdown]
        d["landing_breakdown"] = [b.to_dict() for b in self.landing_breakdown]
        d["supports"] = [s.to_dict() for s in self.supports]
        return d