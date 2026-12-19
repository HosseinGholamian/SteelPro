# -*- coding: utf-8 -*-
"""
design/base.py
هسته مشترک محاسبات لرزه‌ای و کنترل‌های اتصالات فولادی (منطبق با مبحث ۱۰ و AISC 358)
کاملاً مستقل از ETABS OAPI — واحد داخلی قفل‌شده: kN و متر
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, asdict
from typing import Any, Dict, List, Optional, Tuple

from config.catalogs import (
    BOLT_CATALOG,
    BOLT_GRADES,
    BOLT_ORDER,
    STANDARD_PLATE_THICKNESS_MM,
    WELD_ELECTRODES,
    get_fillet_weld_limits_m,
)
from config.project_config import DesignParameters
from core.models import BeamData, MaterialProps, SectionGeometry


# ==============================================================================
# ۱. ساختار یکپارچه خروجی کنترل‌ها و نتایج طراحی اتصالات
# ==============================================================================
@dataclass
class CheckItem:
    """یک کنترل مهندسی استاندارد با نسبت تنش (D/C) و فرمول برای گزارش Word/Excel/GUI."""
    name: str
    clause: str
    demand: float
    capacity: float
    unit: str = "kN"
    formula: str = ""
    passed: Optional[bool] = None

    @property
    def dcr(self) -> float:
        if self.capacity <= 1e-9:
            return 999.0 if self.demand > 0 else 0.0
        return round(self.demand / self.capacity, 3)

    @property
    def is_ok(self) -> bool:
        if self.passed is not None:
            return self.passed
        return self.demand <= self.capacity + 1e-6

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["dcr"] = self.dcr
        d["is_ok"] = self.is_ok
        return d


@dataclass
class BeamSeismicDemands:
    """نیروهای ظرفیتی تیر در محل مفصل پلاستیک و در بر ستون (تعادل استاتیکی دقیق)."""
    cpr: float
    ry: float
    fy: float
    fu: float
    e: float
    ze: float              # اساس مقطع پلاستیک در محل مفصل (Z33 یا Z_RBS)
    sh: float              # فاصله مفصل پلاستیک از بر ستون (m)
    l_real: float          # طول خالص تیر (m)
    lh: float              # فاصله بین دو مفصل پلاستیک = L - 2*sh (m)
    qu: float              # بار گسترده ترکیب ثقلی لرزه‌ای (kN/m)
    mpr: float             # لنگر محتمل در مفصل پلاستیک (kN·m)
    vh: float              # برش در محل مفصل پلاستیک = 2*Mpr/Lh + qu*Lh/2 (kN)
    mf: float              # لنگر در بر ستون = Mpr + Vh*sh + 0.5*qu*sh^2 (kN·m)
    vf: float              # برش در بر ستون = Vh + qu*sh = 2*Mpr/Lh + qu*L/2 (kN)


@dataclass
class ConnectionDesignResult:
    """خروجی استاندارد و یکپارچه برای همه انواع اتصالات (WFP / RBS / BFP / TREE_SPLICE)."""
    beam_name: str
    beam_label: str
    story: str
    beam_section: str
    direction: str
    conn_type: str                 # "WFP" | "RBS" | "BFP" | "TREE_SPLICE"
    ductility: str                 # "SMF" | "IMF"
    sh_m: float                    # فاصله مفصل پلاستیک بر حسب متر (یکسان در کل پروژه!)

    demands: Dict[str, float] = field(default_factory=dict)
    prequalification: Dict[str, bool] = field(default_factory=dict)
    geometry: Dict[str, Any] = field(default_factory=dict)
    flange_connection: Dict[str, Any] = field(default_factory=dict)
    web_connection: Dict[str, Any] = field(default_factory=dict)
    checks: List[CheckItem] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    type_id: str = ""              # شناسه تیپ پس از اجرای موتور تیپ‌بندی در فاز ۳

    @property
    def all_checks_ok(self) -> bool:
        pre_ok = all(self.prequalification.values()) if self.prequalification else True
        chk_ok = all(c.is_ok for c in self.checks) if self.checks else True
        return pre_ok and chk_ok and (len(self.warnings) == 0 or chk_ok)

    @property
    def max_dcr(self) -> float:
        numeric = [c.dcr for c in self.checks if c.capacity > 0 and c.passed is None]
        return max(numeric) if numeric else 0.0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "beam_name": self.beam_name,
            "beam_label": self.beam_label,
            "story": self.story,
            "beam_section": self.beam_section,
            "direction": self.direction,
            "conn_type": self.conn_type,
            "ductility": self.ductility,
            "type_id": self.type_id,
            "sh_m": round(self.sh_m, 4),
            "sh_mm": round(self.sh_m * 1000.0, 1),
            "all_checks_ok": self.all_checks_ok,
            "max_dcr": self.max_dcr,
            "demands": self.demands,
            "prequalification": self.prequalification,
            "geometry": self.geometry,
            "flange_connection": self.flange_connection,
            "web_connection": self.web_connection,
            "checks": [c.to_dict() for c in self.checks],
            "warnings": self.warnings,
        }


# ==============================================================================
# ۲. توابع گرد کردن مهندسی و انتخاب ورق استاندارد
# ==============================================================================
def round_up_mm(val_m: float, step_mm: float = 5.0) -> float:
    """گرد کردن یک طول (متر) به بالا به نزدیک‌ترین مضرب step_mm و برگشت بر حسب متر."""
    if step_mm <= 0:
        return val_m
    return (math.ceil((val_m * 1000.0 - 1e-9) / step_mm) * step_mm) / 1000.0


def round_down_mm(val_m: float, step_mm: float = 5.0) -> float:
    """گرد کردن یک طول (متر) به پایین به نزدیک‌ترین مضرب step_mm و برگشت بر حسب متر."""
    if step_mm <= 0:
        return val_m
    return (math.floor((val_m * 1000.0 + 1e-9) / step_mm) * step_mm) / 1000.0


def snap_plate_thickness_m(
    t_req_m: float,
    min_t_m: float = 0.006,
    use_std_catalog: bool = True,
    available_mm: Optional[List[float]] = None,
    max_t_mm: Optional[float] = None,
) -> float:
    """انتخاب نزدیک‌ترین ضخامت ورق موجود در بازار/کارگاه با رعایت قید سخت حداکثر ضخامت (max_t_mm)."""
    t_need_mm = max(t_req_m, min_t_m) * 1000.0
    catalog = (
        sorted(set(float(x) for x in available_mm if float(x) > 0))
        if available_mm
        else list(STANDARD_PLATE_THICKNESS_MM)
    )
    if max_t_mm is not None and max_t_mm > 0:
        capped = [x for x in catalog if x <= max_t_mm + 1e-6]
        catalog = capped if capped else [float(max_t_mm)]

    if use_std_catalog and catalog:
        for t_std in catalog:
            if t_std >= t_need_mm - 1e-6:
                return t_std / 1000.0
        # اگر سقف سخت تعریف شده باشد، از آخرین ضخامت مجاز فراتر نمی‌رویم
        if max_t_mm is not None and max_t_mm > 0:
            return catalog[-1] / 1000.0
    t_res_m = round_up_mm(max(t_req_m, min_t_m), 5.0)
    if max_t_mm is not None and max_t_mm > 0:
        return min(t_res_m, max_t_mm / 1000.0)
    return t_res_m


def select_plate_thickness_capped(
    t_req_m: float,
    params: DesignParameters,
    min_t_m: float = 0.006,
) -> Tuple[float, bool]:
    """
    انتخاب ضخامت ورق با قید سخت params.max_plate_thickness_mm.
    برگشت: (t_selected_m, exceeded_max_flag)
    """
    max_mm = float(getattr(params, "max_plate_thickness_mm", 40.0))
    t_need_mm = max(t_req_m, min_t_m) * 1000.0
    t_sel = snap_plate_thickness_m(
        t_req_m,
        min_t_m=min_t_m,
        use_std_catalog=True,
        available_mm=params.available_plate_thicknesses_mm,
        max_t_mm=max_mm,
    )
    exceeded = t_need_mm > (t_sel * 1000.0) + 1e-4
    return t_sel, exceeded

def get_allowed_bolts(
    params: DesignParameters,
    candidates: Optional[List[str]] = None,
    max_d_mm: Optional[float] = None,
) -> List[str]:
    """برگشت لیست مرتب‌شده سایز پیچ‌های مجاز (تقاطع کاتالوگ، ضابطه آیین‌نامه و موجودی انتخابی کاربر)."""
    base = list(candidates) if candidates is not None else list(BOLT_ORDER)
    user_set = set(b.upper() for b in params.allowed_bolts) if params.allowed_bolts else set(BOLT_ORDER)
    filtered = []
    for b in base:
        if b.upper() not in user_set or b not in BOLT_CATALOG:
            continue
        if max_d_mm is not None and BOLT_CATALOG[b]["d_mm"] > max_d_mm + 1e-6:
            continue
        filtered.append(b)
    return filtered if filtered else [b for b in base if b in BOLT_CATALOG]

# ==============================================================================
# ۳. استخراج ایمن مصالح/مقطع و محاسبه نیروهای ظرفیتی تیر
# ==============================================================================
def get_beam_sec_and_mat(beam: BeamData, params: DesignParameters) -> Tuple[SectionGeometry, MaterialProps]:
    sec = beam.section
    if (
        sec is None
        or not sec.is_valid_geometry
        or sec.tf <= 1e-4
        or sec.tw <= 1e-4
        or sec.d <= 2.0 * sec.tf + 0.01
    ):
        raise ValueError(
            f"مقطع '{beam.section_name}' برای تیر '{beam.name}' ابعاد معتبر تیر فولادی (d, bf, tf, tw > 0) ندارد."
        )
    mat = beam.material if beam.material is not None else MaterialProps(
        name=params.plate_material_name,
        fy=params.plate_fy_mpa * 1000.0,
        fu=params.plate_fu_mpa * 1000.0,
        efy=params.plate_fy_mpa * params.plate_ry * 1000.0,
        efu=params.plate_fu_mpa * params.plate_rt * 1000.0,
    )
    return sec, mat


def get_plate_fy_fu(params: DesignParameters, upgraded_st52: bool = False) -> Tuple[float, float]:
    """برگشت (Fy_plate, Fu_plate) بر حسب kN/m² با پشتیبانی از ارتقای خودکار به ST52."""
    if upgraded_st52:
        return max(params.plate_fy_mpa, 360.0) * 1000.0, max(params.plate_fu_mpa, 520.0) * 1000.0
    return params.plate_fy_mpa * 1000.0, params.plate_fu_mpa * 1000.0

def calc_beam_mass_kg_m(sec: SectionGeometry) -> float:
    """محاسبه جرم واحد طول تیر (kg/m) جهت کنترل محدودیت‌های پیش‌تأیید مبحث ۱۰ (فصل ۱۰-۳-۷)."""
    if sec.area and sec.area > 1e-6:
        return round(sec.area * 7850.0, 2)
    a_est = 2.0 * sec.bf * sec.tf + max(0.0, sec.d - 2.0 * sec.tf) * sec.tw
    return round(a_est * 7850.0, 2)


def check_seismic_steel_material(mat: MaterialProps, ductility: str) -> List[str]:
    """کنترل محدودیت لرزه‌ای فولاد تیر مطابق بند ۱۰-۳-۲-۱-۱ مبحث دهم (Fy <= 355 MPa و Fy/Fu <= 0.80 در SMF/IMF)."""
    warns: List[str] = []
    fy_mpa = mat.fy / 1000.0
    fu_mpa = mat.fu / 1000.0
    if ductility.upper() in ("SMF", "IMF"):
        if fy_mpa > 355.0 + 1e-3:
            warns.append(f"بند 10-3-2-1-1: تنش تسلیم تیر ({fy_mpa:.0f} MPa) از حد مجاز 355 MPa برای قاب {ductility} بیشتر است.")
        if fu_mpa > 0 and (fy_mpa / fu_mpa) > 0.80 + 1e-4:
            warns.append(f"بند 10-3-2-1-1: نسبت Fy/Fu تیر ({fy_mpa/fu_mpa:.2f}) از حد مجاز 0.80 بیشتر است.")
    return warns


def get_weld_fue(params: DesignParameters) -> float:
    """برگشت مقاومت نهایی فلز جوش Fue بر حسب kN/m²."""
    return WELD_ELECTRODES.get(params.weld_electrode.upper(), 485_000.0)


def compute_cpr(fy: float, fu: float, ductility: str = "SMF", is_wuf_w: bool = False) -> float:
    """محاسبه ضریب سخت‌شوندگی کرنشی Cpr طبق مبحث ۱۰."""
    duc = ductility.upper()
    if is_wuf_w and duc == "SMF":
        return 1.4
    if duc == "IMF":
        return 1.1
    val = (fy + fu) / (2.0 * fy) if fy > 0 else 1.15
    return max(1.1, min(1.2, val))


def compute_beam_seismic_demands(
    beam: BeamData,
    params: DesignParameters,
    sh_m: float,
    ductility: str = "SMF",
    ze_override: Optional[float] = None,
    is_wuf_w: bool = False,
) -> BeamSeismicDemands:
    """
    محاسبه دقیق نیروهای ظرفیتی تیر بر اساس تعادل استاتیکی (بدون دوباره‌شماری qu*sh):
      Lh = L_real - 2*sh
      Mpr = Cpr * Ry * Fy * Ze
      Vh = 2*Mpr/Lh + qu*Lh/2
      Vf = Vh + qu*sh = 2*Mpr/Lh + qu*L_real/2
      Mf = Mpr + Vh*sh + 0.5*qu*sh^2
    """
    sec, mat = get_beam_sec_and_mat(beam, params)
    ze = ze_override if ze_override is not None else sec.z33
    if ze <= 0:
        raise ValueError(f"اساس مقطع پلاستیک Z33 برای تیر '{beam.name}' ({beam.section_name}) صفر است.")

    cpr = compute_cpr(mat.fy, mat.fu, ductility=ductility, is_wuf_w=is_wuf_w)
    ry = mat.ry
    mpr = cpr * ry * mat.fy * ze

    l_real = max(0.2, beam.length_real)
    lh = max(0.15 * l_real, l_real - 2.0 * sh_m)
    qu = max(0.0, beam.qu_seismic)

    vh = (2.0 * mpr / lh) + (qu * lh / 2.0)
    vf = vh + qu * sh_m
    mf = mpr + vh * sh_m + 0.5 * qu * (sh_m ** 2)

    return BeamSeismicDemands(
        cpr=round(cpr, 3),
        ry=round(ry, 3),
        fy=mat.fy,
        fu=mat.fu,
        e=mat.e,
        ze=ze,
        sh=sh_m,
        l_real=l_real,
        lh=lh,
        qu=qu,
        mpr=mpr,
        vh=vh,
        mf=mf,
        vf=vf,
    )


# ==============================================================================
# ۴. توابع استاندارد مقاومت برشی تیر، پیچ و جوش (مبحث ۱۰)
# ==============================================================================
def compute_beam_web_shear_capacity(sec: SectionGeometry, mat: MaterialProps, kv: float = 5.34) -> Tuple[float, float, float]:
    """
    محاسبه مقاومت برشی اسمی جان تیر Vn = 0.6 * Fy * Aw * Cv1 (مبحث ۱۰-۲-۷-۲).
    برگشت: (Vn_kN, Cv1, Aw_m2)
    """
    aw = sec.d * sec.tw
    hw = max(1e-4, sec.d - 2.0 * sec.tf)
    slenderness = hw / max(1e-5, sec.tw)
    limit = 1.10 * math.sqrt(kv * mat.e / mat.fy)

    if slenderness <= limit:
        cv1 = 1.0
    else:
        cv1 = limit / slenderness
    vn = 0.6 * mat.fy * aw * cv1
    return vn, cv1, aw


def get_bolt_properties(bolt_name: str, bolt_grade: str = "10.9", slip_critical: bool = False) -> Dict[str, float]:
    """برگشت تمام مشخصات یک پیچ بر حسب متر و kN."""
    if bolt_name not in BOLT_CATALOG:
        raise ValueError(f"پیچ '{bolt_name}' در کاتالوگ استاندارد نیست.")
    b = BOLT_CATALOG[bolt_name]
    g = BOLT_GRADES.get(bolt_grade, BOLT_GRADES["10.9"])

    d_m = b["d_mm"] / 1000.0
    hole_m = (b["hole_ovs_mm"] if slip_critical else b["hole_std_mm"]) / 1000.0
    tb_key = f"Tb_{bolt_grade}"
    tb_kn = b.get(tb_key, b["Tb_10.9"])
    area_m2 = 0.25 * math.pi * (d_m ** 2)

    return {
        "d_m": d_m,
        "hole_m": hole_m,
        "area_m2": area_m2,
        "tb_kn": tb_kn,
        "fu_bolt_kn_m2": g["fu_mpa"] * 1000.0,
        "fnv_kn_m2": g["fnv_n_mpa"] * 1000.0,  # رزوه در صفحه برش (محافظه‌کارانه)
        "fnt_kn_m2": g["fnt_mpa"] * 1000.0,
    }


def calc_bolt_slip_capacity(tb_kn: float, mu: float = 0.30, ns: int = 1, du: float = 1.13, hf: float = 1.0) -> float:
    """مقاومت لغزش یک پیچ پرمقاومت (kN) — مبحث ۱۰-۲-۹-۳-۵ (φ=1.0 در تحلیل ظرفیتی)."""
    return mu * du * hf * tb_kn * ns


def calc_bolt_shear_capacity(area_m2: float, fnv_kn_m2: float, ns: int = 1, phi: float = 0.9) -> float:
    """مقاومت برشی طراحی یک پیچ (kN) با ضریب φ=0.9."""
    return phi * area_m2 * fnv_kn_m2 * ns


def calc_bolt_bearing_tearout(
    d_bolt_m: float,
    d_hole_m: float,
    t_m: float,
    fu_kn_m2: float,
    s_center_m: float,
    le_edge_m: float,
    phi: float = 0.9,
) -> Tuple[float, float, float]:
    """
    برگشت (phi_rn_bearing, phi_rn_tearout, lc_m) برای یک پیچ (kN).
    تضمین می‌کند همیشه از d_hole (نه d_bolt) برای محاسبه فاصله آزاد lc استفاده شود.
    """
    lc_inner = max(0.0, s_center_m - d_hole_m)
    lc_edge = max(0.0, le_edge_m - 0.5 * d_hole_m)
    lc = min(lc_inner, lc_edge)
    phi_bearing = phi * 2.4 * d_bolt_m * t_m * fu_kn_m2
    phi_tearout = phi * 1.2 * lc * t_m * fu_kn_m2
    return phi_bearing, phi_tearout, lc


def calc_fillet_weld_strength_per_m(aw_m: float, fue_kn_m2: float, phi: float = 0.9) -> float:
    """مقاومت طراحی یک خط جوش گوشه در واحد طول (kN/m): φ * 0.6 * Fue * 0.707 * aw."""
    return phi * 0.6 * fue_kn_m2 * 0.707 * aw_m


def select_fillet_weld_size(
    required_force_per_m: float,
    t_part1_m: float,
    t_part2_m: float,
    fue_kn_m2: float,
    phi: float = 0.9,
    min_override_m: float = 0.0,
) -> Tuple[float, float, float, bool]:
    """
    انتخاب بعد جوش گوشه (m) مطابق حدود آیین‌نامه‌ای.
    برگشت: (aw_selected_m, aw_min_m, aw_max_m, is_within_max)
    """
    aw_min, aw_max = get_fillet_weld_limits_m(t_part1_m, t_part2_m)
    aw_min = max(aw_min, min_override_m)
    denom = phi * 0.6 * fue_kn_m2 * 0.707
    aw_req = required_force_per_m / denom if denom > 0 else aw_min
    aw_sel = max(aw_min, math.ceil(aw_req * 1000.0 - 1e-9) / 1000.0)
    return aw_sel, aw_min, aw_max, (aw_sel <= aw_max + 1e-6)