# -*- coding: utf-8 -*-
"""
design/continuous_beam.py
موتور طراحی مهندسی LRFD (مبحث دهم ویرایش ۱۴۰۱ / AISC 360-16) برای «اتصال پیوسته تیر روی تیر»
(Continuous Beam-Over-Beam / Mid-Span Beam-Crossing Splice — دیتیل استاندارد Alt 1 و Alt 2):

  - در محل تقاطع میانی دو تیر هم‌تراز T.O.S. که تیر عبوری (معمولاً تیر کنسول‌دار Pinned-Start/End)
    از روی تیر اصلی عمیق‌تر/گیردارتر عبور می‌کند، تیر اصلی یکسره باقی می‌ماند و تیر عبوری در دو سمت جان
    تیر اصلی برش خورده و با حفظ پیوستگی کامل خمشی-برشی (Mu, Vu) دوخته می‌شود:

  1) Alt 1 (اختلاف عمق: d_main - d_cross > 35 mm):
     - ورق پیوستگی بال فوقانی: PL (A' + 2·Lw) × (B' - 20) × t_top (تحت نیروی Ff = Mu / d_eff)
     - دو جفت نبشی جان Lx در دو سمت جان تیر اصلی (L = B - 160 mm) تحت نیروی برش Vu
     - مسیر انتقال فشار بال تحتانی: ۲ ورق افقی نشیمن PL 300×200×t_seat زیر بال پایین تیر عبوری
       + ۲ سخت‌کننده عمودی ذوزنقه‌ای (Thk >= 10 mm) جوش‌شده به جان تیر اصلی تا بال پایین تیر اصلی

  2) Alt 2 (هم‌عمق: |d_main - d_cross| <= 35 mm):
     - ورق پیوستگی بال فوقانی: PL (A' + 2·Lw) × (B' - 20) × t_top
     - ورق پیوستگی بال تحتانی: PL (A' + 2·Lw) × (B' - 20) × t_bot (+ Filler PL در صورت اختلاف عمق 2..35 mm)
     - دو جفت نبشی جان Lx در دو سمت جان تیر اصلی (L = B - 100 mm)
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from design.base import CheckItem

# ضرایب کاهش مقاومت LRFD (مبحث دهم ویرایش ۱۴۰۱ / AISC 360-16)
PHI_TY = 0.90     # تسلیم کششی/خمشی
PHI_TU = 0.75     # گسیختگی کششی/بلوک برشی
PHI_V_WEB = 1.00  # برش جان مقاطع I
PHI_V_PL = 0.90   # برش تسلیم ورق/نبشی
PHI_WELD = 0.75   # جوش گوشه LRFD (0.75 * 0.60 * Fue)
PHI_COMP = 0.90   # فشار و کمانش سخت‌کننده

STD_PLATE_THK_MM: Tuple[float, ...] = (8.0, 10.0, 12.0, 15.0, 20.0, 25.0, 30.0, 35.0, 40.0, 45.0, 50.0)
STD_WELD_MM: Tuple[float, ...] = (6.0, 8.0, 10.0, 12.0, 14.0, 16.0)

# جدول استاندارد نبشی جان اتصال پیوسته (بر اساس دیتیل اجرایی برج زاگرس)
ANGLE_CATALOG_CONT: Tuple[Tuple[str, float, float], ...] = (
    ("L80x80x8", 80.0, 8.0),
    ("L100x100x10", 100.0, 10.0),
    ("L120x120x12", 120.0, 12.0),
    ("L150x150x15", 150.0, 15.0),
)


def _snap_up(val: float, choices: Tuple[float, ...]) -> float:
    for c in choices:
        if c + 1e-6 >= val:
            return c
    return choices[-1]


def _default_angle_for_section(sec_name: str, d_cross_mm: float) -> Tuple[str, float, float]:
    """انتخاب نبشی پیش‌فرض مطابق جدول دیتیل اجرایی (IPE300/J40/J50 -> L80x8، J60/J70 -> L120x12، J75..J90 -> L150x15)."""
    s = (sec_name or "").upper().replace(" ", "")
    if d_cross_mm >= 760.0 or any(k in s for k in ("J75", "J80", "J85", "J90", "JB80", "JB90", "PG80", "PG90", "PG100")):
        return ("L150x150x15", 150.0, 15.0)
    if d_cross_mm >= 580.0 or any(k in s for k in ("J60", "J70", "PG60", "PG70")):
        return ("L120x120x12", 120.0, 12.0)
    return ("L80x80x8", 80.0, 8.0)


@dataclass
class ContinuousBeamConfig:
    """تنظیمات طراحی اتصالات پیوسته تیر روی تیر (Alt 1 & Alt 2)."""
    steel_grade: str = "ST37"                 # ST37 | ST52
    fy_plate_mpa: float = 240.0
    fu_plate_mpa: float = 370.0
    electrode_main: str = "E70"               # الکترود جوش ورق بال و نبشی جان (E7018 -> Fue=480 MPa)
    fue_main_mpa: float = 480.0
    electrode_stiff: str = "E60"              # الکترود سخت‌کننده تحتانی (E6013/E7018 -> Fue=415..480 MPa)
    fue_stiff_mpa: float = 415.0
    gap_mm: float = 15.0                      # فاصله نصب دو سر تیر عبوری تا جان تیر اصلی
    alt2_depth_tol_mm: float = 35.0           # آستانه تشخیص هم‌عمق (Alt 2) در برابر عمق متفاوت (Alt 1)
    min_top_plate_ext_mm: float = 300.0       # حداقل طول امتداد ورق پیوستگی روی هر سمت تیر عبوری (300mm در دیتیل زاگرس)
    min_top_plate_thk_mm: float = 20.0        # حداقل ضخامت ورق پیوستگی بال فوقانی (در دیتیل زاگرس معمولاً 30mm برای tf<30)
    prefer_zagros_30mm_top: bool = True       # اعمال قاعده دیتیل زاگرس: tf < 30 -> 30mm (در صورت کفایت، وگرنه افزایش تا 50mm)
    # ضرایب طراحی ظرفیتی در نبود نیروی داخلی دقیق در Snapshot آفلاین
    moment_capacity_pct: float = 0.50         # درصد ظرفیت خمشی φMp تیر عبوری برای طراحی اتصال پیوسته
    shear_capacity_pct: float = 0.45          # درصد ظرفیت برشی φVn تیر عبوری
    min_moment_kNm: float = 40.0
    min_shear_kN: float = 60.0
    max_types_per_group: int = 2
    force_ratio_merge_tol: float = 0.40

    def to_dict(self) -> Dict[str, Any]:
        return {
            "steel_grade": self.steel_grade,
            "fy_plate_mpa": self.fy_plate_mpa,
            "fu_plate_mpa": self.fu_plate_mpa,
            "electrode_main": self.electrode_main,
            "fue_main_mpa": self.fue_main_mpa,
            "electrode_stiff": self.electrode_stiff,
            "fue_stiff_mpa": self.fue_stiff_mpa,
            "gap_mm": self.gap_mm,
            "alt2_depth_tol_mm": self.alt2_depth_tol_mm,
            "min_top_plate_ext_mm": self.min_top_plate_ext_mm,
            "min_top_plate_thk_mm": self.min_top_plate_thk_mm,
            "prefer_zagros_30mm_top": self.prefer_zagros_30mm_top,
            "moment_capacity_pct": self.moment_capacity_pct,
            "shear_capacity_pct": self.shear_capacity_pct,
            "min_moment_kNm": self.min_moment_kNm,
            "min_shear_kN": self.min_shear_kN,
            "max_types_per_group": self.max_types_per_group,
            "force_ratio_merge_tol": self.force_ratio_merge_tol,
        }


@dataclass
class ContinuousBeamDemand:
    """مشخصات هندسی، توپولوژیکی و نیروهای طرح یک تقاطع پیوسته تیر روی تیر."""
    crossing_id: str
    story: str
    alt_mode: str                             # "ALT1" | "ALT2"
    intersection_xy_m: Tuple[float, float]
    intersection_z_m: float
    angle_deg: float = 90.0

    # تیر اصلی (یکسره و دست‌نخورده)
    main_beam_name: str = ""
    main_beam_label: str = ""
    main_section: str = ""
    main_d_mm: float = 1000.0
    main_bf_mm: float = 350.0                 # A' در دیتیل زاگرس
    main_tf_mm: float = 20.0
    main_tw_mm: float = 12.0
    main_fy_mpa: float = 240.0
    main_fu_mpa: float = 370.0
    main_is_box: bool = False

    # تیر عبوری (برش در دو سمت جان تیر اصلی + پیوستگی خمشی-برشی)
    cross_beam_name: str = ""
    cross_beam_label: str = ""
    cross_section: str = ""
    cross_d_mm: float = 630.0                 # B در دیتیل زاگرس
    cross_bf_mm: float = 250.0                # B' در دیتیل زاگرس
    cross_tf_mm: float = 15.0
    cross_tw_mm: float = 8.0
    cross_fy_mpa: float = 240.0
    cross_fu_mpa: float = 370.0
    cross_span_m: float = 6.0
    cross_t_param: float = 0.5

    # نیروهای طرح در محل تقاطع (LRFD)
    mu_kNm: float = 150.0                     # لنگر خمشی منفی/مثبت انتقالی روی تیر اصلی (kN.m)
    vu_kN: float = 120.0                      # برش واکنش هر سمت تیر عبوری روی جان تیر اصلی (kN)
    demand_source: str = "CAPACITY_PCT"       # ETABS_LRFD | CAPACITY_PCT | MANUAL


@dataclass
class ContinuousBeamResult:
    """نتیجه کامل طراحی LRFD یک اتصال پیوسته تیر (Alt 1 یا Alt 2)."""
    alt_mode: str                             # "ALT1" | "ALT2"
    conn_title_fa: str
    demand: ContinuousBeamDemand
    steel_grade: str
    fy_plate_mpa: float
    fu_plate_mpa: float
    electrode_main: str
    fue_main_mpa: float
    primary_spec: str
    weld_spec: str
    geometry: Dict[str, Any] = field(default_factory=dict)
    calcs: Dict[str, Any] = field(default_factory=dict)
    checks: List[CheckItem] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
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
            "alt_mode": self.alt_mode,
            "conn_title_fa": self.conn_title_fa,
            "crossing_id": self.demand.crossing_id,
            "story": self.demand.story,
            "main_beam_label": self.demand.main_beam_label,
            "main_section": self.demand.main_section,
            "cross_beam_label": self.demand.cross_beam_label,
            "cross_section": self.demand.cross_section,
            "angle_deg": round(self.demand.angle_deg, 1),
            "mu_kNm": round(self.demand.mu_kNm, 2),
            "vu_kN": round(self.demand.vu_kN, 2),
            "demand_source": self.demand.demand_source,
            "steel_grade": self.steel_grade,
            "electrode_main": self.electrode_main,
            "primary_spec": self.primary_spec,
            "weld_spec": self.weld_spec,
            "max_dcr": self.max_dcr,
            "all_checks_ok": self.all_checks_ok,
            "geometry": dict(self.geometry),
            "calcs": dict(self.calcs),
            "checks": [c.to_dict() for c in self.checks],
            "warnings": list(self.warnings),
            "bom_items": list(self.bom_items),
        }


def _design_once(
    dem: ContinuousBeamDemand,
    cfg: ContinuousBeamConfig,
    fy_pl: float,
    fu_pl: float,
    steel_label: str,
    overrides: Optional[Dict[str, Any]] = None,
) -> ContinuousBeamResult:
    ov = overrides or {}
    alt = (ov.get("alt_mode") or dem.alt_mode or "ALT1").upper()
    if alt not in ("ALT1", "ALT2"):
        alt = "ALT2" if abs(dem.main_d_mm - dem.cross_d_mm) <= cfg.alt2_depth_tol_mm else "ALT1"

    title_fa = (
        "اتصال پیوسته تیر روی تیر — هم‌عمق (Alt 2: ورق پیوستگی بالا و پایین + نبشی جان)"
        if alt == "ALT2" else
        "اتصال پیوسته تیر روی تیر — عمق متفاوت (Alt 1: ورق پیوستگی بالا + نبشی جان + نشیمن و سخت‌کننده تحتانی)"
    )

    sin_a = max(0.35, math.sin(math.radians(max(20.0, min(90.0, dem.angle_deg)))))
    # عرض مؤثر تیر اصلی در امتداد محور تیر عبوری (A')
    a_prime = round(dem.main_bf_mm / sin_a, 1)
    # عرض بال تیر عبوری (B') و ارتفاع کل آن (B)
    b_prime = max(80.0, float(dem.cross_bf_mm))
    b_depth = max(160.0, float(dem.cross_d_mm))
    tf_c = max(6.0, float(dem.cross_tf_mm))
    tw_c = max(4.5, float(dem.cross_tw_mm))
    d_m = max(180.0, float(dem.main_d_mm))
    tf_m = max(6.0, float(dem.main_tf_mm))
    tw_m = max(6.0, float(dem.main_tw_mm))

    fue_m = float(cfg.fue_main_mpa or 480.0)
    fue_s = float(cfg.fue_stiff_mpa or 415.0)
    mu_kNm = max(10.0, float(dem.mu_kNm))
    vu_kN = max(10.0, float(dem.vu_kN))

    # نیروی محوری کششی/فشاری بال ناشی از لنگر پیوستگی: Ff = Mu / (d_cross - tf_cross)
    d_eff_mm = max(120.0, b_depth - tf_c)
    ff_kN = (mu_kNm * 1000.0) / d_eff_mm

    checks: List[CheckItem] = []
    warnings: List[str] = []
    bom_items: List[Dict[str, Any]] = []

    if dem.angle_deg < 75.0:
        warnings.append(
            f"زاویه تقاطع {dem.angle_deg:.1f}° مورب است؛ طول مؤثر ورق روی تیر اصلی معادل A'=bf/sin(θ)={a_prime:.0f}mm لحاظ شد."
        )

    # ==========================================================================
    # ۱. طراحی ورق پیوستگی بال فوقانی: PL (A' + 2*Lw) × (B' - 20) × t_top
    # ==========================================================================
    b_top = float(ov.get("top_plate_width_mm") or max(60.0, round(b_prime - 20.0, 0)))
    # ضخامت لازم برای تسلیم کششی و گسیختگی کششی
    t_req_ty = (ff_kN * 1000.0) / max(1.0, PHI_TY * fy_pl * b_top)
    t_req_tu = (ff_kN * 1000.0) / max(1.0, PHI_TU * fu_pl * (0.85 * b_top))
    t_min_zagros = (30.0 if tf_c < 30.0 else _snap_up(tf_c, STD_PLATE_THK_MM)) if cfg.prefer_zagros_30mm_top else cfg.min_top_plate_thk_mm
    if ov.get("top_plate_thk_mm"):
        t_top = float(ov["top_plate_thk_mm"])
    else:
        t_top = _snap_up(max(t_req_ty, t_req_tu, t_min_zagros), STD_PLATE_THK_MM)

    # جوش گوشه اتصال ورق بال فوقانی به بال تیر عبوری (دو جوش طولی به طول Lw + جوش عرضی انتهایی B'-20)
    aw_top_max = max(6.0, min(t_top - 2.0, tf_c))
    aw_top = float(ov.get("aw_top_mm") or _snap_up(max(6.0, min(8.0, aw_top_max)), STD_WELD_MM))
    aw_top = min(aw_top, max(6.0, aw_top_max))
    rn_w_top_per_mm = PHI_WELD * 0.60 * fue_m * 0.707 * aw_top / 1000.0  # kN/mm

    # طول امتداد روی هر سمت تیر عبوری (حداقل 300mm مطابق دیتیل زاگرس)
    # طول جوش در هر سمت = 2 * Lw (طولی) + 1.0 * b_top (عرضی انتهایی)
    lw_req = max(0.0, (ff_kN / max(1e-6, rn_w_top_per_mm) - b_top) / 2.0)
    if ov.get("top_plate_ext_mm"):
        lw_top = float(ov["top_plate_ext_mm"])
    else:
        lw_top = max(cfg.min_top_plate_ext_mm, math.ceil(lw_req / 25.0) * 25.0)
        # اگر خیلی طویل شد (>600mm)، اول سایز جوش را افزایش بده
        if lw_top > 600.0 and aw_top + 2.0 <= aw_top_max:
            aw_top = _snap_up(min(aw_top_max, aw_top + 2.0), STD_WELD_MM)
            rn_w_top_per_mm = PHI_WELD * 0.60 * fue_m * 0.707 * aw_top / 1000.0
            lw_req = max(0.0, (ff_kN / max(1e-6, rn_w_top_per_mm) - b_top) / 2.0)
            lw_top = max(cfg.min_top_plate_ext_mm, math.ceil(lw_req / 25.0) * 25.0)

    L_top_total = round(a_prime + 2.0 * lw_top, 0)

    phi_pn_top_y = PHI_TY * fy_pl * (b_top * t_top) / 1000.0
    phi_pn_top_u = PHI_TU * fu_pl * (0.85 * b_top * t_top) / 1000.0
    phi_rn_weld_top = rn_w_top_per_mm * (2.0 * lw_top + b_top)

    checks.append(CheckItem(
        name="تسلیم کششی ورق پیوستگی بال فوقانی",
        clause="مبحث ۱۰ (۱۰-۲-۴-۲) / AISC J4.1",
        demand=round(ff_kN, 2),
        capacity=round(phi_pn_top_y, 2),
        unit="kN",
        formula=f"φPn = 0.90 × {fy_pl:.0f} × ({b_top:.0f}×{t_top:.0f}) = {phi_pn_top_y:.1f} kN",
    ))
    checks.append(CheckItem(
        name="گسیختگی کششی ورق پیوستگی بال فوقانی (Ae=0.85Ag)",
        clause="مبحث ۱۰ (۱۰-۲-۴-۲) / AISC J4.1",
        demand=round(ff_kN, 2),
        capacity=round(phi_pn_top_u, 2),
        unit="kN",
        formula=f"φPn = 0.75 × {fu_pl:.0f} × (0.85×{b_top:.0f}×{t_top:.0f}) = {phi_pn_top_u:.1f} kN",
    ))
    checks.append(CheckItem(
        name=f"جوش گوشه ورق بال فوقانی به بال تیر عبوری ({cfg.electrode_main}, aw={aw_top:.0f}mm)",
        clause="مبحث ۱۰ (۱۰-۲-۹-۲) / AISC J2.4",
        demand=round(ff_kN, 2),
        capacity=round(phi_rn_weld_top, 2),
        unit="kN",
        formula=f"φRn = 0.75×0.60×{fue_m:.0f}×0.707×{aw_top:.0f}×(2×{lw_top:.0f}+{b_top:.0f}) = {phi_rn_weld_top:.1f} kN",
    ))

    wt_top_kg = round((L_top_total * b_top * t_top) * 7.85e-6, 2)
    bom_items.append({
        "part": "ورق پیوستگی بال فوقانی",
        "profile": f"PL{int(t_top)}×{int(b_top)}",
        "length_mm": int(L_top_total),
        "qty": 1,
        "steel": steel_label,
        "weight_kg": wt_top_kg,
    })

    # ==========================================================================
    # ۲. طراحی دو جفت نبشی جان Lx (هر سمت تیر اصلی یک جفت 2L -> جمعاً ۴ نبشی)
    # ==========================================================================
    # طول نبشی مطابق دیتیل زاگرس: Alt 1 -> B - 160 mm | Alt 2 -> B - 100 mm
    deduct_L = 160.0 if alt == "ALT1" else 100.0
    h_clear_web = max(80.0, b_depth - 2.0 * tf_c - 30.0)
    L_ang = float(ov.get("angle_length_mm") or max(100.0, min(h_clear_web, round(b_depth - deduct_L, 0))))

    def_aname, def_leg, def_ta = _default_angle_for_section(dem.cross_section, b_depth)
    sel_aname, sel_leg, sel_ta = def_aname, def_leg, def_ta
    if ov.get("angle_name"):
        ov_nm = str(ov["angle_name"]).upper().replace(" ", "").replace("×", "X")
        for nm, lg, ta in ANGLE_CATALOG_CONT:
            if nm.upper() == ov_nm:
                sel_aname, sel_leg, sel_ta = nm, lg, ta
                break

    # ارتقای خودکار نبشی در صورت نیاز برشی
    aw_ang = float(ov.get("aw_angle_mm") or 8.0)
    aw_sup = float(ov.get("aw_angle_sup_mm") or 10.0)
    start_idx = next((i for i, x in enumerate(ANGLE_CATALOG_CONT) if x[0] == sel_aname), 0)
    for nm, lg, ta in ANGLE_CATALOG_CONT[start_idx:]:
        sel_aname, sel_leg, sel_ta = nm, lg, ta
        aw_a_try = min(aw_ang, max(6.0, ta - 1.0))
        aw_s_try = min(aw_sup, max(6.0, ta))
        phi_v_2l = PHI_V_PL * 0.60 * fy_pl * (2.0 * L_ang * ta) / 1000.0
        # جوش دو نبشی به جان تیر عبوری (با لحاظ ضریب خروج از مرکزیت محافظه‌کارانه C_ecc = 0.72)
        rn_wa = PHI_WELD * 0.60 * fue_m * 0.707 * aw_a_try * (2.0 * (L_ang + 2.0 * (lg - 15.0))) * 0.72 / 1000.0
        # جوش دو نبشی به جان تیر اصلی (2L عمودی)
        rn_ws = PHI_WELD * 0.60 * fue_m * 0.707 * aw_s_try * (2.0 * L_ang) * 0.80 / 1000.0
        if min(phi_v_2l, rn_wa, rn_ws) >= vu_kN or ov.get("angle_name"):
            aw_ang, aw_sup = aw_a_try, aw_s_try
            break

    phi_v_2l = PHI_V_PL * 0.60 * fy_pl * (2.0 * L_ang * sel_ta) / 1000.0
    phi_rn_wa = PHI_WELD * 0.60 * fue_m * 0.707 * aw_ang * (2.0 * (L_ang + 2.0 * max(20.0, sel_leg - 15.0))) * 0.72 / 1000.0
    phi_rn_ws = PHI_WELD * 0.60 * fue_m * 0.707 * aw_sup * (2.0 * L_ang) * 0.80 / 1000.0

    # کنترل برش جان تیر عبوری در مقطع برش‌خورده (Coped Web Shear)
    cope_dep_top = round(min(0.32 * b_depth, max(tf_m + 18.0, tf_c + 16.0)), 1)
    h_net_web = max(80.0, b_depth - cope_dep_top - (cope_dep_top if alt == "ALT2" else tf_c))
    phi_v_beam_web = PHI_V_WEB * 0.60 * dem.cross_fy_mpa * (h_net_web * tw_c) / 1000.0

    checks.append(CheckItem(
        name=f"تسلیم برشی جفت نبشی جان ({sel_aname}, L={L_ang:.0f}mm)",
        clause="مبحث ۱۰ (۱۰-۲-۷-۲) / AISC J4.2",
        demand=round(vu_kN, 2),
        capacity=round(phi_v_2l, 2),
        unit="kN",
        formula=f"φVn = 0.90 × 0.60 × {fy_pl:.0f} × (2×{L_ang:.0f}×{sel_ta:.0f}) = {phi_v_2l:.1f} kN",
    ))
    checks.append(CheckItem(
        name=f"جوش نبشی جان به جان تیر عبوری ({cfg.electrode_main}, aw={aw_ang:.0f}mm)",
        clause="مبحث ۱۰ (۱۰-۲-۹-۲) / AISC Table 8-8",
        demand=round(vu_kN, 2),
        capacity=round(phi_rn_wa, 2),
        unit="kN",
        formula=f"φRn = 0.75×0.60×{fue_m:.0f}×0.707×{aw_ang:.0f}×2×({L_ang:.0f}+2×{sel_leg-15:.0f})×0.72 = {phi_rn_wa:.1f} kN",
    ))
    checks.append(CheckItem(
        name=f"جوش نبشی جان به جان تیر اصلی ({cfg.electrode_main}, aw={aw_sup:.0f}mm)",
        clause="مبحث ۱۰ (۱۰-۲-۹-۲) / AISC J2.4",
        demand=round(vu_kN, 2),
        capacity=round(phi_rn_ws, 2),
        unit="kN",
        formula=f"φRn = 0.75×0.60×{fue_m:.0f}×0.707×{aw_sup:.0f}×(2×{L_ang:.0f})×0.80 = {phi_rn_ws:.1f} kN",
    ))
    checks.append(CheckItem(
        name="برش جان تیر عبوری در ناحیه برش بال (Coped Web)",
        clause="مبحث ۱۰ (۱۰-۲-۷) / AISC G2.1",
        demand=round(vu_kN, 2),
        capacity=round(phi_v_beam_web, 2),
        unit="kN",
        formula=f"φVn = 1.00 × 0.60 × {dem.cross_fy_mpa:.0f} × ({h_net_web:.0f}×{tw_c:.1f}) = {phi_v_beam_web:.1f} kN",
    ))

    # جرم ۴ عدد نبشی (۲ جفت در دو سمت تیر اصلی)
    area_ang_mm2 = (2.0 * sel_leg - sel_ta) * sel_ta
    wt_4ang_kg = round(4.0 * area_ang_mm2 * L_ang * 7.85e-6, 2)
    bom_items.append({
        "part": "نبشی‌های برشی جان (۲ جفت دوطرفه)",
        "profile": sel_aname,
        "length_mm": int(L_ang),
        "qty": 4,
        "steel": steel_label,
        "weight_kg": wt_4ang_kg,
    })

    # ==========================================================================
    # ۳. مسیر انتقال نیروی بال تحتانی: Alt 1 (نشیمن + سخت‌کننده ذوزنقه‌ای) یا Alt 2 (ورق پیوستگی پایین)
    # ==========================================================================
    geom_extra: Dict[str, Any] = {}
    if alt == "ALT1":
        # ورق افقی زیر بال پایین تیر عبوری در هر سمت جان تیر اصلی: PL 300×200×t_seat (در دیتیل زاگرس 300×200×10)
        seat_len = float(ov.get("seat_length_mm") or max(300.0, round(0.5 * a_prime + 180.0, 0)))
        seat_w = float(ov.get("seat_width_mm") or max(200.0, round(b_prime + 20.0, 0)))
        t_seat_req = (ff_kN * 1000.0) / max(1.0, PHI_COMP * fy_pl * seat_w)
        t_seat = float(ov.get("seat_thk_mm") or _snap_up(max(10.0, t_seat_req), STD_PLATE_THK_MM))

        # سخت‌کننده عمودی ذوزنقه‌ای در دو سمت جان تیر اصلی تا بال پایین تیر اصلی (Thk >= 10 mm)
        h_stiff = max(120.0, round(d_m - b_depth - t_seat - tf_m, 1))
        # عرض بالای سخت‌کننده = seat_len و عرض پایین روی بال پایین تیر اصلی = max(80, 0.5*(bf_main - tw_main))
        b_stiff_top = seat_len
        b_stiff_bot = max(80.0, round(0.5 * (dem.main_bf_mm - tw_m), 1))
        t_stiff_req = (ff_kN * 1000.0) / max(1.0, PHI_COMP * fy_pl * min(h_stiff, 250.0))
        t_stiff = float(ov.get("stiff_thk_mm") or _snap_up(max(10.0, t_stiff_req), STD_PLATE_THK_MM))
        # انتخاب هوشمند الکترود، سایز جوش و تعداد سخت‌کننده‌های ذوزنقه‌ای (۱ یا ۲ عدد در هر سمت) تا هیچ تیپی NG نماند!
        fue_st_use = fue_m if (ff_kN > 380.0 or cfg.electrode_stiff.upper().startswith("E70")) else fue_s
        el_st_lbl = cfg.electrode_main if fue_st_use >= fue_m else cfg.electrode_stiff
        n_stiff_side = 2 if (ff_kN > 1100.0 or dem.cross_bf_mm >= 380.0) else 1
        aw_stiff = float(ov.get("aw_stiff_mm") or 8.0)

        if not ov.get("aw_stiff_mm"):
            for aw_try in (8.0, 10.0, 12.0, 14.0, 16.0):
                rn_s_try = PHI_WELD * 0.60 * fue_st_use * 0.707 * aw_try * (2.0 * (seat_len - 40.0) + b_prime) / 1000.0
                # مسیر جوش به جان تیر اصلی = ۲*n_stiff_side خط عمودی سخت‌کننده + ۲ خط افقی ورق نشیمن به جان تیر اصلی
                rn_w_try = PHI_WELD * 0.60 * fue_st_use * 0.707 * aw_try * (2.0 * n_stiff_side * h_stiff + 2.0 * seat_w) / 1000.0
                aw_stiff = aw_try
                if rn_s_try >= ff_kN and rn_w_try >= ff_kN:
                    break
            # اگر نیروی بال فوق‌العاده سنگین بود (مثل JB90-1 با Mu>2000 kN.m)، طول نشیمن و تعداد سخت‌کننده افزایش یابد
            if PHI_WELD * 0.60 * fue_st_use * 0.707 * aw_stiff * (2.0 * (seat_len - 40.0) + b_prime) / 1000.0 < ff_kN:
                req_sl = (ff_kN / max(1e-6, PHI_WELD * 0.60 * fue_st_use * 0.707 * aw_stiff / 1000.0) - b_prime) / 2.0 + 45.0
                seat_len = max(seat_len, math.ceil(req_sl / 25.0) * 25.0)
                b_stiff_top = seat_len
            if PHI_WELD * 0.60 * fue_st_use * 0.707 * aw_stiff * (2.0 * n_stiff_side * h_stiff + 2.0 * seat_w) / 1000.0 < ff_kN and n_stiff_side < 3:
                n_stiff_side = 3

        # کنترل فشار و تسلیم ورق افقی تحتانی (مسیر انتقال نیروی فشاری بال پایین به جان تیر اصلی)
        phi_pn_seat = PHI_COMP * fy_pl * (seat_w * t_seat) / 1000.0
        # کنترل جوش ورق افقی نشیمن به بال پایین تیر عبوری (دو جوش طولی + عرضی)
        rn_w_seat = PHI_WELD * 0.60 * fue_st_use * 0.707 * aw_stiff * (2.0 * (seat_len - 40.0) + b_prime) / 1000.0
        # کنترل جوش مجموعه سخت‌کننده ذوزنقه‌ای + ورق نشیمن به جان تیر اصلی
        phi_rn_stiff_w = PHI_WELD * 0.60 * fue_st_use * 0.707 * aw_stiff * (2.0 * n_stiff_side * h_stiff + 2.0 * seat_w) / 1000.0
        # کنترل تسلیم موضعی جان تیر اصلی در تراز بال پایین تیر عبوری (AISC J10.2)
        n_bear = t_seat + 5.0 * tf_c
        phi_rn_main_web = 1.00 * dem.main_fy_mpa * tw_m * (n_bear + 2.5 * n_stiff_side * t_stiff) / 1000.0 + (PHI_COMP * fy_pl * n_stiff_side * t_stiff * min(b_stiff_top, 160.0) / 1000.0)

        checks.append(CheckItem(
            name=f"تسلیم فشاری ورق نشیمن تحتانی (PL {int(seat_len)}×{int(seat_w)}×{int(t_seat)})",
            clause="مبحث ۱۰ (۱۰-۲-۱۰-۲) / AISC J4.4",
            demand=round(ff_kN, 2),
            capacity=round(phi_pn_seat, 2),
            unit="kN",
            formula=f"φPn = 0.90 × {fy_pl:.0f} × ({seat_w:.0f}×{t_seat:.0f}) = {phi_pn_seat:.1f} kN",
        ))
        checks.append(CheckItem(
            name=f"جوش ورق نشیمن تحتانی به بال پایین تیر ({el_st_lbl}, aw={aw_stiff:.0f}mm)",
            clause="مبحث ۱۰ (۱۰-۲-۹-۲) / AISC J2.4",
            demand=round(ff_kN, 2),
            capacity=round(rn_w_seat, 2),
            unit="kN",
            formula=f"φRn = 0.75×0.60×{fue_st_use:.0f}×0.707×{aw_stiff:.0f}×(2×{seat_len-40:.0f}+{b_prime:.0f}) = {rn_w_seat:.1f} kN",
        ))
        checks.append(CheckItem(
            name=f"جوش سخت‌کننده ذوزنقه‌ای ({n_stiff_side}×Thk={int(t_stiff)}mm) + نشیمن به جان تیر اصلی ({el_st_lbl}, aw={aw_stiff:.0f}mm)",
            clause="مبحث ۱۰ (۱۰-۲-۱۰-۸) / AISC J10.8",
            demand=round(ff_kN, 2),
            capacity=round(phi_rn_stiff_w, 2),
            unit="kN",
            formula=f"φRn = 0.75×0.60×{fue_st_use:.0f}×0.707×{aw_stiff:.0f}×(2×{n_stiff_side}×{h_stiff:.0f}+2×{seat_w:.0f}) = {phi_rn_stiff_w:.1f} kN",
        ))
        checks.append(CheckItem(
            name="تسلیم موضعی جان تیر اصلی در تراز بال تحتانی (همراه سخت‌کننده)",
            clause="مبحث ۱۰ (۱۰-۲-۱۰-۲) / AISC J10.2",
            demand=round(ff_kN, 2),
            capacity=round(phi_rn_main_web, 2),
            unit="kN",
            formula=f"φRn = Fy·tw·(N+2.5·n·ts) + φ·Fys·n·ts·beff = {phi_rn_main_web:.1f} kN",
        ))

        wt_seat_kg = round(2.0 * (seat_len * seat_w * t_seat) * 7.85e-6, 2)
        wt_stiff_kg = round(2.0 * n_stiff_side * (0.5 * (b_stiff_top + b_stiff_bot) * h_stiff * t_stiff) * 7.85e-6, 2)
        bom_items.append({
            "part": "ورق افقی نشیمن تحتانی (دوطرفه)",
            "profile": f"PL{int(t_seat)}×{int(seat_w)}",
            "length_mm": int(seat_len),
            "qty": 2,
            "steel": steel_label,
            "weight_kg": wt_seat_kg,
        })
        bom_items.append({
            "part": f"سخت‌کننده عمودی ذوزنقه‌ای تحتانی ({n_stiff_side} عدد در هر سمت)",
            "profile": f"PL{int(t_stiff)}×{int(b_stiff_top)}",
            "length_mm": int(h_stiff),
            "qty": 2 * n_stiff_side,
            "steel": steel_label,
            "weight_kg": wt_stiff_kg,
        })

        geom_extra = {
            "seat_length_mm": seat_len,
            "seat_width_mm": seat_w,
            "seat_thk_mm": t_seat,
            "stiff_height_mm": h_stiff,
            "stiff_top_width_mm": b_stiff_top,
            "stiff_bot_width_mm": b_stiff_bot,
            "stiff_thk_mm": t_stiff,
            "n_stiff_per_side": n_stiff_side,
            "aw_stiff_mm": aw_stiff,
            "electrode_stiff_used": el_st_lbl,
        }
        primary_spec = f"Top PL{int(L_top_total)}×{int(b_top)}×{int(t_top)} | 4×{sel_aname}(L={int(L_ang)}) | Bot PL{int(seat_len)}×{int(seat_w)}×{int(t_seat)}+{n_stiff_side}×Stiff{int(t_stiff)}"
        weld_spec = f"Top:{cfg.electrode_main} aw={int(aw_top)} | Web:{cfg.electrode_main} aw={int(aw_ang)}/{int(aw_sup)} | Stiff:{el_st_lbl} aw={int(aw_stiff)}"
    else:
        # Alt 2: هم‌عمق -> ورق پیوستگی بال تحتانی: PL (A' + 2*Lw) × (B' - 20) × t_bot + Filler PL در صورت اختلاف عمق
        b_bot = float(ov.get("bot_plate_width_mm") or b_top)
        t_bot = float(ov.get("bot_plate_thk_mm") or _snap_up(max(t_req_ty, t_req_tu, tf_c), STD_PLATE_THK_MM))
        lw_bot = float(ov.get("bot_plate_ext_mm") or lw_top)
        L_bot_total = round(a_prime + 2.0 * lw_bot, 0)
        aw_bot = float(ov.get("aw_bot_mm") or aw_top)
        filler_thk = round(max(0.0, d_m - b_depth), 1)

        phi_pn_bot = PHI_TY * fy_pl * (b_bot * t_bot) / 1000.0
        rn_w_bot = PHI_WELD * 0.60 * fue_m * 0.707 * aw_bot * (2.0 * lw_bot + b_bot) / 1000.0

        checks.append(CheckItem(
            name=f"تسلیم ورق پیوستگی بال تحتانی (PL {int(L_bot_total)}×{int(b_bot)}×{int(t_bot)})",
            clause="مبحث ۱۰ (۱۰-۲-۴-۲) / AISC J4.1",
            demand=round(ff_kN, 2),
            capacity=round(phi_pn_bot, 2),
            unit="kN",
            formula=f"φPn = 0.90 × {fy_pl:.0f} × ({b_bot:.0f}×{t_bot:.0f}) = {phi_pn_bot:.1f} kN",
        ))
        checks.append(CheckItem(
            name=f"جوش گوشه ورق بال تحتانی ({cfg.electrode_main}, aw={aw_bot:.0f}mm)",
            clause="مبحث ۱۰ (۱۰-۲-۹-۲) / AISC J2.4",
            demand=round(ff_kN, 2),
            capacity=round(rn_w_bot, 2),
            unit="kN",
            formula=f"φRn = 0.75×0.60×{fue_m:.0f}×0.707×{aw_bot:.0f}×(2×{lw_bot:.0f}+{b_bot:.0f}) = {rn_w_bot:.1f} kN",
        ))

        wt_bot_kg = round((L_bot_total * b_bot * t_bot) * 7.85e-6, 2)
        bom_items.append({
            "part": "ورق پیوستگی بال تحتانی",
            "profile": f"PL{int(t_bot)}×{int(b_bot)}",
            "length_mm": int(L_bot_total),
            "qty": 1,
            "steel": steel_label,
            "weight_kg": wt_bot_kg,
        })
        if filler_thk >= 2.0:
            wt_fil_kg = round(2.0 * (lw_bot * b_bot * filler_thk) * 7.85e-6, 2)
            bom_items.append({
                "part": "ورق پرکننده زیر بال (Filler PL)",
                "profile": f"PL{int(round(filler_thk))}×{int(b_bot)}",
                "length_mm": int(lw_bot),
                "qty": 2,
                "steel": steel_label,
                "weight_kg": wt_fil_kg,
            })

        geom_extra = {
            "bot_plate_length_mm": L_bot_total,
            "bot_plate_width_mm": b_bot,
            "bot_plate_thk_mm": t_bot,
            "bot_plate_ext_mm": lw_bot,
            "aw_bot_mm": aw_bot,
            "filler_thk_mm": filler_thk,
        }
        fil_txt = f" (+Filler {int(round(filler_thk))}mm)" if filler_thk >= 2.0 else ""
        primary_spec = f"Top PL{int(L_top_total)}×{int(b_top)}×{int(t_top)} | Bot PL{int(L_bot_total)}×{int(b_bot)}×{int(t_bot)}{fil_txt} | 4×{sel_aname}(L={int(L_ang)})"
        weld_spec = f"Top/Bot:{cfg.electrode_main} aw={int(aw_top)}/{int(aw_bot)} | Web:{cfg.electrode_main} aw={int(aw_ang)}/{int(aw_sup)}"

    geometry = {
        "alt_mode": alt,
        "a_prime_mm": a_prime,
        "b_prime_mm": b_prime,
        "cross_d_mm": b_depth,
        "main_d_mm": d_m,
        "gap_mm": float(cfg.gap_mm),
        "cope_depth_mm": cope_dep_top,
        "cope_length_mm": round(max(60.0, 0.5 * a_prime - 0.5 * tw_m / sin_a + 25.0), 1),
        "top_plate_length_mm": L_top_total,
        "top_plate_width_mm": b_top,
        "top_plate_thk_mm": t_top,
        "top_plate_ext_mm": lw_top,
        "aw_top_mm": aw_top,
        "angle_name": sel_aname,
        "leg_mm": sel_leg,
        "t_angle_mm": sel_ta,
        "angle_length_mm": L_ang,
        "aw_angle_mm": aw_ang,
        "aw_angle_sup_mm": aw_sup,
        **geom_extra,
    }
    calcs = {
        "d_eff_mm": round(d_eff_mm, 1),
        "ff_flange_kN": round(ff_kN, 2),
        "vu_shear_kN": round(vu_kN, 2),
        "total_weight_kg": round(sum(x["weight_kg"] for x in bom_items), 2),
    }

    return ContinuousBeamResult(
        alt_mode=alt,
        conn_title_fa=title_fa,
        demand=dem,
        steel_grade=steel_label,
        fy_plate_mpa=fy_pl,
        fu_plate_mpa=fu_pl,
        electrode_main=cfg.electrode_main,
        fue_main_mpa=fue_m,
        primary_spec=primary_spec,
        weld_spec=weld_spec,
        geometry=geometry,
        calcs=calcs,
        checks=checks,
        warnings=warnings,
        bom_items=bom_items,
    )


def design_continuous_beam_connection(
    dem: ContinuousBeamDemand,
    cfg: Optional[ContinuousBeamConfig] = None,
    overrides: Optional[Dict[str, Any]] = None,
) -> ContinuousBeamResult:
    """طراحی LRFD اتصال پیوسته تیر روی تیر (Alt 1 / Alt 2) با ارتقای خودکار به ST52 در صورت نیاز."""
    c = cfg or ContinuousBeamConfig()
    res = _design_once(dem, c, c.fy_plate_mpa, c.fu_plate_mpa, c.steel_grade, overrides=overrides)
    if res.all_checks_ok or overrides or c.fy_plate_mpa >= 350.0:
        return res
    r52 = _design_once(dem, c, 360.0, 520.0, "ST52", overrides=None)
    if r52.all_checks_ok or r52.max_dcr < res.max_dcr:
        r52.warnings.insert(0, "ارتقای خودکار ورق‌ها و نبشی‌های اتصال پیوسته به فولاد ST52 جهت تأمین D/C ≤ 1.0 انجام شد.")
        return r52
    return res
