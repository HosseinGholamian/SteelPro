# -*- coding: utf-8 -*-
"""
design/column_splice.py
موتور جامع و ممیزی‌شده تحلیل و طراحی وصله ستون‌های فولادی و مختلط (Column Splices — LRFD):
  • مبحث دهم مقررات ملی ساختمان (ویرایش ۱۴۰۱):
      - بند ۱۰-۲-۹-۵ (ورق‌های پرکننده جوشی و پیچی + ضریب [1-0.0154(t-6)] >= 0.85)
      - بند ۱۰-۲-۹-۶ (حداقل ۵۰٪ مقاومت مقطع کوچک‌تر) و ۱۰-۲-۹-۷ (اتکای مستقیم 1.8·Fy·Apb)
      - بند ۱۰-۳-۲-۴-۵-ب (ضرایب φ=1.0 تسلیم و φ=0.90 گسیختگی برای زلزله محدود به ظرفیت E_cl)
      - بند ۱۰-۳-۲-۱۲ (موقعیت درز وصله، تغییر تدریجی ۱:۲.۵، کله‌قندی ۱:۶ شکل ۱۰-۲-۹-۲۰)
      - بندهای ۱۰-۳-۳-۱-۷ / ۲-۹ / ۳-۱۱ (OMF / IMF / SMF) و ۱۰-۳-۴-۱-۷ / ۲-۷ / ۳-۷ (OCBF / SCBF / EBF)
      - بند ۱۰-۳-۵-۷-۸ (قاب خمشی مختلط ویژه C-SMF با ظرفیت خمشی مرکب M_pcc ستون CFT + انتقال CFT→Steel)
  • کتاب اصول و مبانی طراحی سازه‌های فولادی (دکتر اصغری) — بخش ۱۵-۱۶ و مثال‌های ۱۵-۴۰، ۱۵-۴۱ و ۱۵-۴۲
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, asdict
from typing import Any, Dict, List, Optional, Tuple

from config.catalogs import BOLT_CATALOG, BOLT_GRADES
from config.project_config import DesignParameters
from core.models import ColumnData, StructuralModelSnapshot
from design.base import CheckItem, snap_plate_thickness_m
from design.cft_seismic import (
    compute_cft_geometry_and_class,
    compute_cft_nominal_flexure_kNm,
    extract_cft_fc_mpa,
    is_cft_section_name,
)


@dataclass
class ColumnSpliceParams:
    """پارامترهای ورودی طراحی وصله ستون‌ها."""
    splice_method: str = "AUTO"              # "AUTO" | "DIRECT_CJP" | "INDIRECT_WELDED" | "INDIRECT_BOLTED"
    seismic_system: str = "SMF"              # "NON_SEISMIC" | "OMF" | "IMF" | "SMF" | "C_SMF" | "OCBF" | "SCBF" | "EBF"
    design_basis: str = "EXACT"              # "EXACT" | "APPROX_CAPACITY" (روش تقریبی ۱۵-۱۶-۶)
    splice_location: str = "FIELD"           # "FIELD" (>= max(1200, 1.5d)) | "SHOP" (>= d)
    taper_threshold_mm: float = 25.0         # اختلاف یک‌طرفه > این مقدار => کله‌قندی ۱:۶ کارخانه‌ای (شکل ۱۰-۲-۹-۲۰)
    allow_direct_bearing: bool = False       # پیش‌فرض False (۱۰۰٪ نیرو روی وصله — بند ۱۵-۱۶-۴ اصغری)
    include_periodic_12m: bool = False       # افزودن وصله‌های دوره‌ای شاخه ۱۲ متری بازار
    stock_length_m: float = 12.0             # طول شاخه استاندارد (m)

    # مصالح ورق، جوش و پیچ
    plate_fy_mpa: float = 240.0
    plate_fu_mpa: float = 370.0
    electrode_grade: str = "E70"             # "E60" | "E70" | "E80"
    bolt_grade: str = "10.9"                 # "10.9" | "8.8" | "A490" | "A325"
    bolt_connection_mode: str = "SLIP_CRITICAL"  # "PRE_TENSIONED" | "SLIP_CRITICAL"
    slip_surface_class: str = "A"            # "A" (mu=0.30) | "B" (mu=0.50)
    threads_excluded: bool = False
    available_plates_mm: List[float] = field(
        default_factory=lambda: [8.0, 10.0, 12.0, 15.0, 20.0, 25.0, 30.0, 35.0, 40.0, 45.0, 50.0, 60.0]
    )

    # بازنویسی دستی مهندس برای ویرایش تکی یک تیپ یا ماشین‌حساب دستی (0 = خودکار)
    override_flange_b_mm: float = 0.0
    override_flange_t_mm: float = 0.0
    override_flange_L_half_mm: float = 0.0
    override_flange_aw_mm: float = 0.0
    override_web_b_mm: float = 0.0
    override_web_t_mm: float = 0.0
    override_web_L_half_mm: float = 0.0
    override_web_aw_mm: float = 0.0
    override_bolt_name: str = ""
    override_flange_bolt_rows: int = 0
    override_flange_bolt_cols: int = 0
    override_web_bolt_rows: int = 0
    override_web_bolt_cols: int = 0

    @classmethod
    def from_dict(cls, d: Optional[Dict[str, Any]]) -> "ColumnSpliceParams":
        if not d:
            return cls()
        kw = {}
        for fn in cls.__dataclass_fields__:
            if fn in d and d[fn] is not None:
                kw[fn] = d[fn]
        return cls(**kw)


@dataclass
class ColumnSpliceDesignResult:
    """نتیجه کامل طراحی و کنترل آیین‌نامه‌ای یک وصله ستون."""
    col_bot_name: str
    col_top_name: str
    col_label: str
    story_bot: str
    story_top: str
    bot_section: str
    top_section: str
    shape_family: str                        # "I" | "BOX"
    is_cft: bool = False
    is_cft_to_steel: bool = False            # انتقال ستون پرشده با بتن (CFT) به باکس فولادی خالی بالا
    is_gravity_only: bool = False            # ستون صرفاً ثقلی (همه تیرها مفصلی و بدون مهاربند)
    is_rotated_90: bool = False              # چرخش ۹۰ درجه محور ستون بین پایین و بالا
    is_inverted_step: bool = False           # ستون بالا در حداقل یک بُعد بزرگ‌تر از ستون پایین است
    splice_method: str = "DIRECT_CJP"        # "DIRECT_CJP" | "INDIRECT_WELDED" | "INDIRECT_BOLTED"
    seismic_system: str = "SMF"
    design_basis: str = "EXACT"
    splice_location: str = "FIELD"
    is_demand_critical_weld: bool = True
    uses_ecl_phi: bool = False               # آیا ضرایب φ=1.0 / 0.90 بند ۱۰-۳-۲-۴-۵-ب اعمال شده؟

    d_bot_mm: float = 0.0
    bf_bot_mm: float = 0.0
    tf_bot_mm: float = 0.0
    tw_bot_mm: float = 0.0
    d_top_mm: float = 0.0
    bf_top_mm: float = 0.0
    tf_top_mm: float = 0.0
    tw_top_mm: float = 0.0
    col_height_m: float = 4.0
    clear_height_m: float = 3.5

    splice_elev_above_floor_mm: float = 1250.0
    min_clearance_req_mm: float = 1200.0
    location_ok: bool = True
    gap_d_mm: float = 0.0
    gap_b_mm: float = 0.0
    transition_mode: str = "EQUAL"
    has_taper_1_6: bool = False
    taper_length_mm: float = 0.0
    taper_slope_ratio: float = 6.0
    butt_bevel_slope: str = ""

    Nu_design_kN: float = 0.0
    Mu_design_kNm: float = 0.0
    Vu_design_kN: float = 0.0
    Mp_min_kNm: float = 0.0
    Fcr_col_mpa: float = 200.0
    Ry_col: float = 1.15
    demand_source: str = ""
    gov_combo: str = ""

    Puf_kN: float = 0.0
    Puf_tens_kN: float = 0.0
    Nuw_kN: float = 0.0
    Vuw_kN: float = 0.0
    Muw_kNm: float = 0.0

    flange_plate_count: int = 2
    flange_plate_b_mm: float = 0.0
    flange_plate_t_mm: float = 0.0
    flange_plate_L_half_mm: float = 0.0
    flange_plate_L_total_mm: float = 0.0
    flange_plate_spec: str = ""
    flange_weld_aw_mm: float = 0.0
    flange_weld_electrode: str = "E70"
    flange_weld_fru_n_mm: float = 0.0
    flange_filler_t_mm: float = 0.0
    flange_filler_b_mm: float = 0.0
    flange_filler_L_mm: float = 0.0
    flange_filler_spec: str = ""

    web_plate_count: int = 2
    web_plate_b_mm: float = 0.0
    web_plate_t_mm: float = 0.0
    web_plate_L_half_mm: float = 0.0
    web_plate_L_total_mm: float = 0.0
    web_plate_spec: str = ""
    web_weld_aw_mm: float = 0.0
    web_weld_electrode: str = "E70"
    web_weld_fru_n_mm: float = 0.0
    web_filler_t_mm: float = 0.0
    web_filler_spec: str = ""

    bolt_grade: str = "10.9"
    bolt_name: str = ""
    bolt_d_mm: float = 0.0
    bolt_hole_mm: float = 0.0
    bolt_mode: str = "SLIP_CRITICAL"
    bolt_filler_factor: float = 1.0
    flange_bolt_rows: int = 0
    flange_bolt_cols: int = 0
    flange_bolt_pitch_mm: float = 75.0
    flange_bolt_gage_mm: float = 100.0
    flange_bolt_edge_mm: float = 40.0
    flange_double_shear: bool = False
    web_bolt_rows: int = 0
    web_bolt_cols: int = 0
    web_bolt_pitch_mm: float = 75.0
    web_bolt_edge_mm: float = 40.0
    total_bolts_per_splice: int = 0

    cjp_bevel_deg: float = 45.0
    backing_bar_spec: str = ""
    erection_clip_spec: str = ""
    ndt_requirement: str = ""

    weight_steel_kg: float = 0.0
    max_dcr: float = 0.0
    governing_check: str = ""
    is_ok: bool = True
    is_custom_override: bool = False
    checks: List[CheckItem] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["checks"] = [c.to_dict() for c in self.checks]
        return d


def _section_props(shape_family: str, d_mm: float, bf_mm: float, tf_mm: float, tw_mm: float) -> Dict[str, float]:
    """محاسبه دقیق A, Af, Aw, Ix, Iy, Iw, If, Zx, Zy, r_min برای مقاطع I/H و BOX/CFT."""
    fam = "BOX" if str(shape_family or "I").upper() in ("BOX", "CFT", "HSS", "RECT", "PIPE") else "I"
    h_w = max(20.0, d_mm - 2.0 * tf_mm)
    if fam == "BOX":
        b_in = max(10.0, bf_mm - 2.0 * tw_mm)
        Af = bf_mm * tf_mm
        Aw = h_w * tw_mm
        A = 2.0 * Af + 2.0 * Aw
        Ix = (bf_mm * (d_mm ** 3) - b_in * (h_w ** 3)) / 12.0
        Iy = (d_mm * (bf_mm ** 3) - h_w * (b_in ** 3)) / 12.0
        Iw = (tw_mm * (h_w ** 3)) / 12.0
        If = (bf_mm * (tf_mm ** 3)) / 12.0 + Af * ((0.5 * h_w + 0.5 * tf_mm) ** 2)
        Zx = (bf_mm * (d_mm ** 2) - b_in * (h_w ** 2)) / 4.0
        Zy = (d_mm * (bf_mm ** 2) - h_w * (b_in ** 2)) / 4.0
    else:
        Af = bf_mm * tf_mm
        Aw = h_w * tw_mm
        A = 2.0 * Af + Aw
        Ix = (bf_mm * (d_mm ** 3) - (bf_mm - tw_mm) * (h_w ** 3)) / 12.0
        Iy = (2.0 * tf_mm * (bf_mm ** 3) + h_w * (tw_mm ** 3)) / 12.0
        Iw = (tw_mm * (h_w ** 3)) / 12.0
        If = (bf_mm * (tf_mm ** 3)) / 12.0 + Af * ((0.5 * h_w + 0.5 * tf_mm) ** 2)
        Zx = Af * (d_mm - tf_mm) + 0.25 * tw_mm * (h_w ** 2)
        Zy = 0.5 * tf_mm * (bf_mm ** 2) + 0.25 * h_w * (tw_mm ** 2)
    r_min = math.sqrt(max(1.0, min(Ix, Iy)) / max(1.0, A))
    return {
        "fam": fam, "h_w": h_w, "A": A, "Af": Af, "Aw": Aw,
        "Ix": Ix, "Iy": Iy, "Iw": Iw, "If": If, "Zx": Zx, "Zy": Zy, "r_min": r_min,
    }


def _compute_section_mp_kNm(
    sec_name: str, fam: str, d_mm: float, bf_mm: float, tf_mm: float, tw_mm: float,
    fy_mpa: float, ry: float,
) -> float:
    """محاسبه Mp (برای فولادی) یا Mpcc مرکب (برای ستون CFT مطابق بند ۱۰-۳-۵-۷-۸ و ۱۰-۲-۸-۱۰-۳-۶)."""
    p = _section_props(fam, d_mm, bf_mm, tf_mm, tw_mm)
    mp_steel = p["Zx"] * fy_mpa * 1e-6
    if is_cft_section_name(sec_name) and fam == "BOX":
        fc_mpa = extract_cft_fc_mpa(sec_name, default_fc_mpa=35.0)
        g = compute_cft_geometry_and_class(
            d_mm / 1000.0, bf_mm / 1000.0, tf_mm / 1000.0, tw_mm / 1000.0,
            fy_mpa * 1000.0, ry, fc_mpa, is_circular=False,
        )
        mn_cft, _ = compute_cft_nominal_flexure_kNm(g, p["Zx"] * 1e-9)
        return max(mp_steel, float(mn_cft))
    return mp_steel


def compute_column_fcr_mpa(fy_mpa: float, L_mm: float, r_min_mm: float, K: float = 1.0, E_mpa: float = 200_000.0) -> float:
    """تنش بحرانی کمانش فشاری ستون (Fcr) مطابق فصل ۱۰-۲-۴ مبحث دهم."""
    kl_r = max(1.0, (K * L_mm) / max(1.0, r_min_mm))
    Fe = (math.pi ** 2) * E_mpa / (kl_r ** 2)
    if Fe >= 0.44 * fy_mpa:
        return (0.658 ** (fy_mpa / Fe)) * fy_mpa
    return 0.877 * Fe


def _c_weld_group_stress_n_mm(
    L_half_mm: float, b_mm: float, Vx_kN: float, Ny_kN: float, M_in_kNm: float
) -> Dict[str, float]:
    """تحلیل دقیق گروه جوش ناودانی‌شکل ورق وصله جان (مثال‌های ۱۵-۴۰ و ۱۵-۴۱ اصغری)."""
    L = max(40.0, float(L_half_mm))
    b = max(40.0, float(b_mm))
    Aw = 2.0 * L + b
    y_bar = (2.0 * L * (0.5 * L)) / Aw
    cy = L - y_bar
    cx = 0.5 * b
    Ixw = 2.0 * (L ** 3) / 12.0 + 2.0 * L * ((0.5 * L - y_bar) ** 2) + b * (y_bar ** 2)
    Iyw = 2.0 * L * (cx ** 2) + (b ** 3) / 12.0
    Jw = max(1.0, Ixw + Iyw)

    Tu_Nmm = abs(M_in_kNm) * 1e6 + abs(Vx_kN) * 1000.0 * cy
    fvx = abs(Vx_kN) * 1000.0 / Aw
    fvy = abs(Ny_kN) * 1000.0 / Aw
    fTx = Tu_Nmm * cy / Jw
    fTy = Tu_Nmm * cx / Jw
    fru = math.hypot(fvx + fTx, fvy + fTy)
    return {
        "Aw": Aw, "y_bar": y_bar, "cy": cy, "Jw": Jw,
        "Tu_kNm": Tu_Nmm * 1e-6, "fvx": fvx, "fvy": fvy, "fTx": fTx, "fTy": fTy, "fru": fru,
    }


def _eccentric_bolt_group_max_kN(
    n_rows: int, n_cols: int, pitch_mm: float, gage_mm: float,
    e_first_row_mm: float, Vx_kN: float, Ny_kN: float, M_in_kNm: float
) -> Dict[str, float]:
    """تحلیل دقیق گروه پیچ خارج از مرکز روی یک سمت ورق وصله جان (روش برداری الاستیک — AISC Part 7)."""
    nr = max(2, int(n_rows))
    nc = max(1, int(n_cols))
    n_tot = nr * nc
    xs = [-(nc - 1) * 0.5 * gage_mm + j * gage_mm for j in range(nc)]
    ys = [-(nr - 1) * 0.5 * pitch_mm + i * pitch_mm for i in range(nr)]
    Jb = max(1.0, sum(x * x + y * y for x in xs for y in ys))
    e_cg = e_first_row_mm + 0.5 * (nr - 1) * pitch_mm
    Tu_Nmm = abs(M_in_kNm) * 1e6 + abs(Vx_kN) * 1000.0 * e_cg

    rvx = abs(Vx_kN) / n_tot
    rvy = abs(Ny_kN) / n_tot
    rmax = 0.0
    for x in xs:
        for y in ys:
            rtx = (Tu_Nmm * abs(y) / Jb) * 1e-3
            rty = (Tu_Nmm * abs(x) / Jb) * 1e-3
            r_res = math.hypot(rvx + rtx, rvy + rty)
            if r_res > rmax:
                rmax = r_res
    return {"n_bolts": n_tot, "e_cg_mm": e_cg, "Tu_kNm": Tu_Nmm * 1e-6, "Jb_mm2": Jb, "Ru_max_kN": rmax}


def _bolt_capacities_kN(
    bolt_name: str, bolt_grade: str, bolt_mode: str, slip_class: str,
    threads_excluded: bool, n_shear_planes: int, filler_factor: float,
    phi_u: float = 0.75,
) -> Dict[str, float]:
    """ظرفیت برشی (φRn) و لغزش بحرانی (φRns) یک پیچ مطابق جداول ۱۰-۲-۹ مبحث دهم (LRFD)."""
    bc = BOLT_CATALOG.get(bolt_name, BOLT_CATALOG["M24"])
    bg = BOLT_GRADES.get(bolt_grade, BOLT_GRADES["10.9"])
    d = float(bc["d_mm"])
    dh = float(bc["hole_std_mm"])
    Ab = 0.25 * math.pi * (d ** 2)
    Fnv = float(bg["fnv_x_mpa"] if threads_excluded else bg["fnv_n_mpa"])
    phi_Rn_v = phi_u * Fnv * Ab * n_shear_planes * filler_factor * 1e-3

    tb_key = f"Tb_{bolt_grade}"
    Tb = float(bc.get(tb_key, bc["Tb_10.9"]))
    mu = 0.50 if str(slip_class or "A").upper() == "B" else 0.30
    Du = 1.13
    hf = 1.0  # بند ۱۰-۲-۹-۵-ث مبحث دهم (تک‌ورق پرکننده در اتصال لغزش بحرانی ضریب کاهشی اضافی ندارد)
    phi_Rn_sc = 1.0 * mu * Du * hf * Tb * n_shear_planes
    gov = min(phi_Rn_v, phi_Rn_sc) if str(bolt_mode or "").upper() == "SLIP_CRITICAL" else phi_Rn_v
    return {
        "d_mm": d, "hole_mm": dh, "Ab_mm2": Ab, "Tb_kN": Tb,
        "phi_Rn_shear_kN": phi_Rn_v, "phi_Rn_slip_kN": phi_Rn_sc, "phi_Rn_gov_kN": gov,
    }


def _min_fillet_weld_mm(t_thick_mm: float) -> float:
    if t_thick_mm <= 6.0:
        return 3.0
    if t_thick_mm <= 12.0:
        return 5.0
    if t_thick_mm <= 20.0:
        return 6.0
    return 8.0


def _electrode_fu_mpa(grade: str, max_thk_mm: float, is_seismic: bool, fy_col_mpa: float = 240.0) -> Tuple[str, float]:
    g = str(grade or "E70").upper().strip()
    if (max_thk_mm > 20.0 or is_seismic or fy_col_mpa >= 300.0) and g == "E60":
        g = "E70"
    if fy_col_mpa > 360.0 and g != "E80":
        g = "E80"
    if g == "E80":
        return "E80", 550.0
    if g == "E60":
        return "E60", 420.0
    return "E70", 490.0


def extract_column_splice_demands(
    col_bot: ColumnData,
    col_top: ColumnData,
    snap: StructuralModelSnapshot,
    design_params: DesignParameters,
    cs_params: ColumnSpliceParams,
    is_gravity_only: bool = False,
    clear_height_override_m: Optional[float] = None,
) -> Dict[str, Any]:
    """
    استخراج نیروهای محوری، خمشی و برشی ستون در محل وصله از ETABS
    و اعمال دقیق حداقل‌های مبحث دهم ۱۴۰۱ (شامل C-SMF بند ۱۰-۳-۵-۷-۸ و تفکیک ستون ثقلی بند ۱۰-۳-۲-۱۶).
    """
    sec_b = col_bot.section
    sec_t = col_top.section
    mat_t = col_top.material
    mat_b = col_bot.material

    fy_t = (mat_t.fy / 1000.0) if (mat_t and mat_t.fy > 1e3) else float(cs_params.plate_fy_mpa or 240.0)
    fy_b = (mat_b.fy / 1000.0) if (mat_b and mat_b.fy > 1e3) else fy_t
    ry_t = (mat_t.efy / mat_t.fy) if (mat_t and mat_t.fy > 1e3 and mat_t.efy > 1e3) else (1.15 if sec_t and sec_t.is_builtup else 1.20)
    ry_b = (mat_b.efy / mat_b.fy) if (mat_b and mat_b.fy > 1e3 and mat_b.efy > 1e3) else ry_t

    H_m = max(2.4, float(col_top.length_geom or col_bot.length_geom or 3.6))
    if clear_height_override_m is not None and clear_height_override_m > 1.2:
        Hc_m = float(clear_height_override_m)
    else:
        l_real = float(col_top.length_real or 0.0)
        Hc_m = l_real if (1.2 < l_real < H_m - 0.15) else max(1.8, H_m - 0.55)

    d_t = (sec_t.d * 1000.0) if sec_t else 400.0
    bf_t = ((sec_t.bf if sec_t.bf > 0 else sec_t.d) * 1000.0) if sec_t else 400.0
    tf_t = max(6.0, (sec_t.tf * 1000.0) if sec_t else 20.0)
    tw_t = max(6.0, (sec_t.tw * 1000.0) if sec_t else 15.0)
    fam_t = "BOX" if (is_cft_section_name(col_top.section_name) or (sec_t and str(sec_t.shape_family).upper() in ("BOX", "CFT", "HSS", "RECT", "PIPE"))) else "I"

    d_b = (sec_b.d * 1000.0) if sec_b else d_t
    bf_b = ((sec_b.bf if sec_b.bf > 0 else sec_b.d) * 1000.0) if sec_b else bf_t
    tf_b = max(6.0, (sec_b.tf * 1000.0) if sec_b else tf_t)
    tw_b = max(6.0, (sec_b.tw * 1000.0) if sec_b else tw_t)
    fam_b = "BOX" if (is_cft_section_name(col_bot.section_name) or (sec_b and str(sec_b.shape_family).upper() in ("BOX", "CFT", "HSS", "RECT", "PIPE"))) else "I"

    # محاسبه Mp (یا Mpcc برای CFT) هر دو ستون پایین و بالا -> انتخاب واقعی کوچک‌ترین مقطع (Mp_min)!
    mp_t = _compute_section_mp_kNm(col_top.section_name, fam_t, d_t, bf_t, tf_t, tw_t, fy_t, ry_t)
    mp_b = _compute_section_mp_kNm(col_bot.section_name, fam_b, d_b, bf_b, tf_b, tw_b, fy_b, ry_b)
    Mp_min_kNm = min(mp_t, mp_b)
    # در محل وصله واقع در طبقه بالا، انتهای پایین طبقه ادامه ستون زیرین و انتهای بالا ستون فوقانی است:
    sum_Mp_kNm = mp_b + mp_t if col_bot.section_name != col_top.section_name else 2.0 * mp_t
    sum_Ry_Mp_kNm = ry_b * mp_b + ry_t * mp_t if col_bot.section_name != col_top.section_name else 2.0 * ry_t * mp_t

    props_t = _section_props(fam_t, d_t, bf_t, tf_t, tw_t)
    props_b = _section_props(fam_b, d_b, bf_b, tf_b, tw_b)
    props_min = props_t if props_t["A"] <= props_b["A"] else props_b

    nu_c, nu_t, mu_max, vu_max = 0.0, 0.0, 0.0, 0.0
    gov_combo = "Envelope"
    source = "ETABS"

    if col_top.forces_by_combo:
        source = "ETABS_Combos"
        for cname, sf in col_top.forces_by_combo.items():
            for pos in ("start", "mid", "end"):
                c_v, t_v = sf.get_compression_tension_p(pos)
                nu_c = max(nu_c, c_v)
                nu_t = max(nu_t, t_v)
                m_v = max(sf.get_max_abs("M3", pos), sf.get_max_abs("M2", pos))
                if m_v >= mu_max:
                    mu_max = m_v
                    gov_combo = cname
                vu_max = max(vu_max, sf.get_max_abs("V2", pos), sf.get_max_abs("V3", pos))
    else:
        source = "Capacity_Code (Snapshot بدون نیرو)"
        gov_combo = "Gravity_10-2-9-6" if is_gravity_only else f"INBC10 {cs_params.seismic_system}"
        nu_c = 0.35 * props_min["A"] * min(fy_t, fy_b) * 1e-3

    for attr in ("pu_tashdid_comp_x", "pu_tashdid_comp_y", "pu_tashdid_x", "pu_tashdid_y"):
        d_map = getattr(col_top, attr, None) or {}
        if isinstance(d_map, dict):
            nu_c = max(nu_c, *[float(v or 0.0) for v in d_map.values()], 0.0)
    for attr in ("pu_tashdid_tens_x", "pu_tashdid_tens_y"):
        d_map = getattr(col_top, attr, None) or {}
        if isinstance(d_map, dict):
            nu_t = max(nu_t, *[float(v or 0.0) for v in d_map.values()], 0.0)

    is_any_cft = is_cft_section_name(col_bot.section_name) or is_cft_section_name(col_top.section_name)
    sys_u = "NON_SEISMIC" if is_gravity_only else str(cs_params.seismic_system or "SMF").upper()
    if sys_u == "SMF" and is_any_cft:
        sys_u = "C_SMF"

    ecl_governs = False
    if sys_u in ("IMF", "SMF"):
        # بند ۱۰-۳-۳-۲-۹ و ۱۰-۳-۳-۳-۱۱: M >= Ry*Mp_min و V >= Σ(Ry*Mp) / Hc
        mu_req_code = min(ry_t, ry_b) * Mp_min_kNm
        vu_req_code = sum_Ry_Mp_kNm / Hc_m
        ecl_governs = (mu_req_code >= mu_max) or (vu_req_code >= vu_max)
        mu_des = max(mu_max, mu_req_code)
        vu_des = max(vu_max, vu_req_code)
    elif sys_u == "C_SMF":
        # بند ۱۰-۳-۵-۷-۸ (قاب خمشی مختلط ویژه): M >= Mpcc_min و V >= Σ(Mpcc) / Hc
        mu_req_code = Mp_min_kNm
        vu_req_code = sum_Mp_kNm / Hc_m
        ecl_governs = (mu_req_code >= mu_max) or (vu_req_code >= vu_max)
        mu_des = max(mu_max, mu_req_code)
        vu_des = max(vu_max, vu_req_code)
    elif sys_u in ("OMF", "OCBF", "SCBF", "EBF"):
        # بندهای ۱۰-۳-۳-۱-۷، ۱۰-۳-۴-۱-۷، ۲-۷، ۳-۷: M >= Mp_min و V >= Σ(Mp) / Hc
        mu_req_code = Mp_min_kNm
        vu_req_code = sum_Mp_kNm / Hc_m
        ecl_governs = (mu_req_code >= mu_max) or (vu_req_code >= vu_max)
        mu_des = max(mu_max, mu_req_code)
        vu_des = max(vu_max, vu_req_code)
    else:
        # غیرلرزه‌ای / ستون ثقلی (بند ۱۰-۲-۹-۶-۲): حداقل ۵۰٪ مقاومت موجود مقطع کوچک‌تر
        mu_des = max(mu_max, 0.5 * 0.90 * Mp_min_kNm)
        vn_w = 0.6 * min(fy_t, fy_b) * (2.0 if props_min["fam"] == "BOX" else 1.0) * props_min["Aw"] * 1e-3
        vu_des = max(vu_max, 0.5 * 0.90 * vn_w)
        nu_c = max(nu_c, 0.5 * 0.90 * props_min["A"] * min(fy_t, fy_b) * 1e-3)

    nu_des = -nu_t if (nu_t > nu_c and nu_t > 10.0) else nu_c
    return {
        "Nu_kN": nu_des, "Mu_kNm": mu_des, "Vu_kN": vu_des,
        "Mp_min_kNm": Mp_min_kNm, "fy_col_mpa": min(fy_t, fy_b), "ry_col": min(ry_t, ry_b),
        "H_m": H_m, "Hc_m": Hc_m, "source": source, "gov_combo": gov_combo,
        "eff_seismic_system": sys_u, "ecl_governs": ecl_governs,
    }


def design_single_column_splice(
    col_bot_name: str,
    col_top_name: str,
    col_label: str,
    story_bot: str,
    story_top: str,
    bot_section: str,
    top_section: str,
    shape_family: str,
    d_bot_mm: float,
    bf_bot_mm: float,
    tf_bot_mm: float,
    tw_bot_mm: float,
    d_top_mm: float,
    bf_top_mm: float,
    tf_top_mm: float,
    tw_top_mm: float,
    Nu_kN: float,
    Mu_kNm: float,
    Vu_kN: float,
    cs_params: ColumnSpliceParams,
    col_height_m: float = 4.0,
    clear_height_m: float = 3.5,
    fy_col_mpa: float = 240.0,
    ry_col: float = 1.15,
    gov_combo: str = "Manual/Envelope",
    demand_source: str = "Direct",
    is_gravity_only: bool = False,
    bot_angle_deg: float = 0.0,
    top_angle_deg: float = 0.0,
    ecl_governs: bool = False,
) -> ColumnSpliceDesignResult:
    """طراحی کامل و ممیزی‌شده یک وصله ستون به روش LRFD (CJP / پوششی جوشی / پوششی پیچی)."""
    is_cft_bot = is_cft_section_name(bot_section)
    is_cft_top = is_cft_section_name(top_section)
    is_cft = is_cft_bot or is_cft_top
    is_cft_to_steel = is_cft_bot and (not is_cft_top)

    fam = "BOX" if (is_cft or str(shape_family or "I").upper() in ("BOX", "CFT", "HSS", "RECT", "PIPE")) else "I"
    sys_u = "NON_SEISMIC" if is_gravity_only else str(cs_params.seismic_system or "SMF").upper()
    if sys_u == "SMF" and is_cft:
        sys_u = "C_SMF"
    is_seismic = sys_u != "NON_SEISMIC"
    is_dc_weld = sys_u in ("IMF", "SMF", "C_SMF", "SCBF", "EBF")
    basis = str(cs_params.design_basis or "EXACT").upper()
    loc_mode = str(cs_params.splice_location or "FIELD").upper()

    # ضرایب کاهش مقاومت LRFD (بند ۱۰-۳-۲-۴-۵-ب مبحث دهم برای حالت حاکمیت E_cl!)
    uses_ecl_phi = bool(ecl_governs and is_seismic and basis != "APPROX_CAPACITY")
    phi_y = 1.00 if uses_ecl_phi else 0.90
    phi_u = 0.90 if uses_ecl_phi else 0.75

    fy_pl = float(cs_params.plate_fy_mpa or 240.0)
    fu_pl = float(cs_params.plate_fu_mpa or (510.0 if fy_pl >= 340.0 else 370.0))
    fu_col = 510.0 if fy_col_mpa >= 315.0 else 370.0
    avail_tp = sorted(cs_params.available_plates_mm or [8.0, 10.0, 12.0, 15.0, 20.0, 25.0, 30.0, 35.0, 40.0, 45.0, 50.0, 60.0])

    # ۱) هم‌ترازی هندسه ستون پایین در دستگاه محلی ستون بالا (رفع کامل باگ چرخش ۹۰ درجه!)
    ang_diff = abs((float(bot_angle_deg or 0.0) - float(top_angle_deg or 0.0)) % 180.0)
    is_rotated_90 = (45.0 <= ang_diff <= 135.0)
    d_bot_al = bf_bot_mm if is_rotated_90 else d_bot_mm
    bf_bot_al = d_bot_mm if is_rotated_90 else bf_bot_mm
    tf_bot_al = tw_bot_mm if is_rotated_90 else tf_bot_mm
    tw_bot_al = tf_bot_mm if is_rotated_90 else tw_bot_mm

    # انتخاب مقطع کوچک‌تر واقعی برای طراحی ظرفیت، عرض ورق وصله و محدودیت موقعیت!
    p_bot = _section_props(fam, d_bot_al, bf_bot_al, tf_bot_al, tw_bot_al)
    p_top = _section_props(fam, d_top_mm, bf_top_mm, tf_top_mm, tw_top_mm)
    p_small = p_top if p_top["A"] <= p_bot["A"] else p_bot
    d_gov = min(d_bot_al, d_top_mm)
    bf_gov = min(bf_bot_al, bf_top_mm)
    tf_gov = min(tf_bot_al, tf_top_mm)
    tw_gov = min(tw_bot_al, tw_top_mm)

    mp_bot_val = _compute_section_mp_kNm(bot_section, fam, d_bot_al, bf_bot_al, tf_bot_al, tw_bot_al, fy_col_mpa, ry_col)
    mp_top_val = _compute_section_mp_kNm(top_section, fam, d_top_mm, bf_top_mm, tf_top_mm, tw_top_mm, fy_col_mpa, ry_col)
    Mp_min_kNm = min(mp_bot_val, mp_top_val)

    # انتخاب روش اجرا در حالت AUTO
    req_meth = str(cs_params.splice_method or "AUTO").upper()
    if req_meth == "AUTO":
        meth = "DIRECT_CJP" if (is_seismic and (fam == "BOX" or sys_u in ("SMF", "C_SMF", "SCBF", "EBF"))) else "INDIRECT_WELDED"
    else:
        meth = req_meth

    # ۲) کنترل موقعیت درز وصله نسبت به بال تیر (بند ۱۰-۳-۲-۱۲-۱ و شکل ۱۵-۲۱۰)
    d_small_max = max(d_gov, bf_gov)
    Hc_mm = max(1200.0, clear_height_m * 1000.0)
    if Hc_mm < 2400.0:
        min_clear_mm = round(0.5 * Hc_mm, 1)
        elev_above_fl = round(0.5 * Hc_mm, 1)
    elif loc_mode == "SHOP":
        min_clear_mm = d_small_max
        elev_above_fl = max(d_small_max + 50.0, 0.35 * Hc_mm)
    elif is_gravity_only and not is_seismic:
        min_clear_mm = max(1200.0, 1.5 * d_small_max)  # مبحث ۱۰ ۱۴۰۱ بند ۱۰-۳-۲-۱۲-۱: ۱۲۰۰mm برای کلیه ستون‌ها
        elev_above_fl = min(0.5 * Hc_mm, max(min_clear_mm, 1250.0)) if (0.5 * Hc_mm >= min_clear_mm) else min(Hc_mm - 300.0, min_clear_mm)
    else:
        min_clear_mm = max(1200.0, 1.5 * d_small_max)
        elev_above_fl = min(0.5 * Hc_mm, max(min_clear_mm, 1250.0)) if (0.5 * Hc_mm >= min_clear_mm) else min(Hc_mm - 300.0, min_clear_mm)
    loc_ok = (Hc_mm < 2400.0) or (elev_above_fl >= min_clear_mm - 1.0 and (Hc_mm - elev_above_fl) >= min(min_clear_mm, 1200.0) - 1.0)

    # ۳) تحلیل دقیق اختلاف ابعاد (رفع کامل باگ ستون بالایی بزرگ‌تر از پایینی!)
    signed_gap_d = 0.5 * (d_bot_al - d_top_mm)
    signed_gap_b = 0.5 * (bf_bot_al - bf_top_mm)
    is_inverted_step = (signed_gap_d < -2.0) or (signed_gap_b < -2.0)
    gap_d = abs(signed_gap_d)
    gap_b = abs(signed_gap_b)
    gap_w = abs(0.5 * (tw_bot_al - tw_top_mm)) if fam == "I" else gap_b
    max_gap = max(gap_d, gap_b)
    taper_thresh = max(12.0, float(cs_params.taper_threshold_mm or 25.0))

    has_taper = False
    taper_len = 0.0
    butt_bevel = ""
    if max_gap > taper_thresh + 0.5 or (meth == "DIRECT_CJP" and max_gap > max(0.5 * tf_gov, 6.0)):
        transition_mode = "TAPER_1_TO_6"
        has_taper = True
        taper_len = max(200.0, float(int(math.ceil((6.0 * max_gap) / 50.0) * 50)))
        eff_gap_f = 0.0
        eff_gap_w = 0.0
    elif max_gap <= 0.1:
        transition_mode = "EQUAL"
        eff_gap_f = 0.0
        eff_gap_w = gap_w if fam == "I" else 0.0
    elif max_gap <= 2.0:
        transition_mode = "NO_FILLER_GAP"
        eff_gap_f = gap_d
        eff_gap_w = gap_w
    elif max_gap <= 6.0:
        transition_mode = "FLUSH_FILLER"
        eff_gap_f = gap_d
        eff_gap_w = gap_w
    else:
        transition_mode = "EXTENDED_FILLER"
        eff_gap_f = gap_d
        eff_gap_w = gap_w

    if abs(tf_bot_al - tf_top_mm) > 2.0 or abs(tw_bot_al - tw_top_mm) > 2.0:
        butt_bevel = "پخ تدریجی ضخامت ۱ به ۲.۵ (بند ۱۰-۳-۲-۱۲-۳-ب)"

    # ۴) تنش بحرانی فشاری Fcr و سهم نیروهای طراحی بال و جان (فشار و کشش مجزا!)
    Fcr_col = compute_column_fcr_mpa(fy_col_mpa, col_height_m * 1000.0, p_small["r_min"], K=1.0)
    Fcr_pl_allow = min(Fcr_col, fy_pl)

    # اعمال اختیاری اتکای مستقیم در فشار (فقط غیرلرزه‌ای + سطوح هم‌تراز + فعال‌سازی صریح کاربر)
    Nu_for_splice = float(Nu_kN)
    checks: List[CheckItem] = []
    warnings: List[str] = []

    if is_rotated_90:
        warnings.append(f"چرخش ۹۰ درجه محور ستون بین طبقه پایین ({bot_angle_deg:.0f}°) و بالا ({top_angle_deg:.0f}°) تشخیص داده شد و ابعاد در راستای مشترک هم‌تراز شدند.")
    if is_inverted_step:
        warnings.append(f"تذکر هندسی: ستون بالایی ({top_section}: {d_top_mm:.0f}×{bf_top_mm:.0f}) در حداقل یک بُعد بزرگ‌تر از ستون پایینی ({bot_section}: {d_bot_al:.0f}×{bf_bot_al:.0f}) است؛ کله‌قندی معکوس ۱:۶ یا ورق انتقال الزامی است.")
    if is_cft_to_steel:
        warnings.append("انتقال CFT به باکس فولادی خالی: تعبیه ورق دیافراگم/درپوش انتقال بار بالای هسته بتنی با سوراخ بتن‌ریزی و هواگیری الزامی است (بند ۱۰-۳-۲-۱۵-الف و ۱۰-۳-۵-۷-۴).")

    if cs_params.allow_direct_bearing and Nu_kN > 1.0 and not has_taper:
        Apb = p_small["A"]
        phi_Rn_bear = 0.75 * 1.8 * fy_col_mpa * Apb * 1e-3
        checks.append(CheckItem(
            "مقاومت اتکایی مستقیم سطوح گونیا و سنگ‌زده (بند ۱۰-۲-۹-۷)",
            "10-2-9-7",
            round(abs(Nu_kN), 1), round(phi_Rn_bear, 1), "kN",
            "φ=0.75, Rn=1.8·Fy·Apb | انتقال ۵۰٪ فشار مستقیم در حالت غیرلرزه‌ای",
        ))
        if not is_seismic and abs(Nu_kN) <= phi_Rn_bear:
            Nu_for_splice = 0.50 * Nu_kN  # بند ۱۰-۲-۹-۶-۲: حداقل ۵۰٪ همچنان توسط وصله

    Nu_abs = abs(Nu_for_splice)
    is_net_tension = (Nu_for_splice < -1.0)
    Mu_abs = abs(float(Mu_kNm))
    Vu_abs = abs(float(Vu_kN))

    ry_part = ry_col if sys_u in ("IMF", "SMF", "C_SMF", "SCBF", "EBF") else 1.0
    min_part_f = (ry_part * fy_col_mpa * p_small["Af"] * 1e-3) if is_seismic else 0.0
    min_part_w = (ry_part * fy_col_mpa * p_small["Aw"] * 1e-3) if is_seismic else 0.0

    if basis == "APPROX_CAPACITY":
        if fam == "BOX":
            Puf_comp = 0.90 * bf_gov * tf_gov * fy_col_mpa * 1e-3
            Puf_tens = Puf_comp
            Nuw = 0.90 * d_gov * tw_gov * fy_col_mpa * 1e-3
            Vuw = max(0.5 * Vu_abs, 0.25 * 0.6 * fy_col_mpa * p_small["Aw"] * 1e-3)
            Muw = 0.0
        else:
            Puf_comp = 0.90 * (p_small["Zx"] * fy_col_mpa / max(1.0, d_gov)) * 1e-3
            Puf_tens = Puf_comp
            Nuw = 0.90 * p_small["h_w"] * tw_gov * fy_col_mpa * 1e-3
            Vuw = Vu_abs
            Muw = 0.0
    else:
        if fam == "BOX":
            N_rf = (p_small["Af"] / max(1.0, p_small["A"])) * Nu_for_splice  # + فشار، - کشش
            N_rw = (p_small["Aw"] / max(1.0, p_small["A"])) * Nu_abs
            M_rw = (p_small["Iw"] / max(1.0, p_small["Ix"])) * Mu_abs
            M_rf = max(0.0, Mu_abs - 2.0 * M_rw)
            Mf_couple = M_rf / max(0.05, d_gov * 1e-3)
            Puf_comp = max(0.0, N_rf + Mf_couple)
            Puf_tens = max(0.0, Mf_couple - N_rf)
            Nuw = N_rw
            Vuw = 0.5 * Vu_abs
            Muw = M_rw
        else:
            N_rw = (p_small["Aw"] / max(1.0, p_small["A"])) * Nu_abs
            N_rf = 0.5 * (Nu_for_splice - (N_rw if Nu_for_splice >= 0 else -N_rw))
            Mf_couple = Mu_abs / max(0.05, d_gov * 1e-3)
            Puf_comp = max(0.0, N_rf + Mf_couple)
            Puf_tens = max(0.0, Mf_couple - N_rf)
            Nuw = N_rw
            Vuw = Vu_abs
            Muw = 0.0

    if is_seismic and basis != "APPROX_CAPACITY":
        Puf_comp = max(Puf_comp, min_part_f)
        Puf_tens = max(Puf_tens, min_part_f)
        Nuw = max(Nuw, min_part_w)

    Puf = max(Puf_comp, Puf_tens)

    checks.append(CheckItem(
        "موقعیت درز وصله نسبت به بال تیر (بند ۱۰-۳-۲-۱۲-۱)",
        "10-3-2-12-1 / 15-210",
        round(min_clear_mm, 1), round(elev_above_fl, 1), "mm",
        f"Hc={Hc_mm:.0f}mm | حداقل مجاز={min_clear_mm:.0f}mm ({'کارگاهی' if loc_mode=='FIELD' else 'کارخانه‌ای'})",
    ))
    if not loc_ok:
        warnings.append(f"ارتفاع آزاد ستون ({Hc_mm:.0f}mm) برای فاصله استاندارد {min_clear_mm:.0f}mm محدود است؛ وصله در وسط ارتفاع آزاد قرار گیرد.")

    # ==================== شاخه A: وصله مستقیم CJP ====================
    if meth == "DIRECT_CJP":
        elec_cjp, fue_cjp = _electrode_fu_mpa(cs_params.electrode_grade, max(tf_gov, tw_gov), is_seismic, fy_col_mpa)
        dc_note = "جوش بحرانی لرزه‌ای (جدول ۱۰-۳-۲-۳ — Charpy ≥ 54J @ 20°C)" if is_dc_weld else "جوش لرزه‌ای/متعارف (جدول ۱۰-۳-۲-۲)"
        ndt_req = "۱۰۰٪ آزمایش التراسونیک (UT) یا رادیوگرافی (RT) — بند ۱۰-۴-۴-۲"
        backing_spec = f"ورق پشت‌بند داخلی PL {int(max(8, min(12, round(0.4*tf_gov))))}×50mm (دورتادور) + حذف ورق گوشواره"
        erection_spec = "۲ ورق کمکی مونتاژ عصایی/مستطیلی + ۲ پیچ M20 موقت (حذف پس از جوش CJP — شکل ۱۵-۲۰۹)"

        # کنترل تطابق الکترود با فلز پایه (Matching Filler Metal — جدول ۱۰-۲-۹-۲ و AWS D1.1)
        elec_ok_cap = fue_cjp if fy_col_mpa <= 360.0 else max(550.0, fu_col)
        checks.append(CheckItem(
            "جوش شیاری با نفوذ کامل (CJP — انتقال ۱۰۰٪ ظرفیت مقطع کوچک‌تر)",
            "10-2-9-6-1 / 10-3-2-12",
            round(fu_col if elec_cjp == "E60" else min(fu_col, fue_cjp), 1),
            round(fue_cjp, 1), "MPa",
            f"{elec_cjp}18 (Fu={fue_cjp:.0f} MPa) | پخ 45° | {dc_note}",
        ))
        checks.append(CheckItem(
            "کنترل تغییر مقطع و شیب تدریجی وصله مستقیم",
            "10-3-2-12-3-ب/پ",
            round(max_gap, 1), round(taper_len / 6.0 if has_taper else max(max_gap, 6.0), 1), "mm",
            (f"کله‌قندی کارخانه‌ای ۱:۶ به طول {taper_len:.0f}mm (شکل ۱۰-۲-۹-۲۰)" if has_taper else (butt_bevel or "هم‌سایز — بدون نیاز به کله‌قندی")),
        ))

        wt_kg = 0.0
        if has_taper:
            perim = 2.0 * (max(d_bot_al, d_top_mm) + max(bf_bot_al, bf_top_mm)) if fam == "BOX" else (2.0 * max(bf_bot_al, bf_top_mm) + max(d_bot_al, d_top_mm))
            wt_kg += (perim * max(tf_bot_al, tf_top_mm) * taper_len) * 7.85e-6
        wt_kg += (2.0 * (d_gov + bf_gov) * 50.0 * 10.0) * 7.85e-6
        if is_cft_to_steel:
            wt_kg += (d_bot_al * bf_bot_al * 20.0) * 7.85e-6  # ورق انتقال CFT->Box
        wt_kg = round(wt_kg, 1)

        gov_c = max(checks, key=lambda c: c.dcr)
        return ColumnSpliceDesignResult(
            col_bot_name=col_bot_name, col_top_name=col_top_name, col_label=col_label,
            story_bot=story_bot, story_top=story_top,
            bot_section=bot_section, top_section=top_section, shape_family=fam,
            is_cft=is_cft, is_cft_to_steel=is_cft_to_steel, is_gravity_only=is_gravity_only,
            is_rotated_90=is_rotated_90, is_inverted_step=is_inverted_step,
            splice_method="DIRECT_CJP", seismic_system=sys_u, design_basis=basis,
            splice_location=loc_mode, is_demand_critical_weld=is_dc_weld, uses_ecl_phi=uses_ecl_phi,
            d_bot_mm=d_bot_al, bf_bot_mm=bf_bot_al, tf_bot_mm=tf_bot_al, tw_bot_mm=tw_bot_al,
            d_top_mm=d_top_mm, bf_top_mm=bf_top_mm, tf_top_mm=tf_top_mm, tw_top_mm=tw_top_mm,
            col_height_m=round(col_height_m, 2), clear_height_m=round(clear_height_m, 2),
            splice_elev_above_floor_mm=round(elev_above_fl, 1), min_clearance_req_mm=round(min_clear_mm, 1),
            location_ok=loc_ok, gap_d_mm=round(gap_d, 1), gap_b_mm=round(gap_b, 1),
            transition_mode=transition_mode, has_taper_1_6=has_taper, taper_length_mm=taper_len,
            butt_bevel_slope=butt_bevel,
            Nu_design_kN=round(Nu_kN, 2), Mu_design_kNm=round(Mu_abs, 2), Vu_design_kN=round(Vu_abs, 2),
            Mp_min_kNm=round(Mp_min_kNm, 2), Fcr_col_mpa=round(Fcr_col, 2), Ry_col=round(ry_col, 2),
            demand_source=demand_source, gov_combo=gov_combo,
            Puf_kN=round(Puf, 2), Puf_tens_kN=round(Puf_tens, 2), Nuw_kN=round(Nuw, 2), Vuw_kN=round(Vuw, 2), Muw_kNm=round(Muw, 2),
            flange_plate_count=0, flange_plate_spec=f"CJP 45° ({elec_cjp}18)" + (f" + کله‌قندی L={taper_len:.0f}" if has_taper else ""),
            flange_weld_electrode=elec_cjp,
            web_plate_count=0, web_plate_spec=f"CJP 45° ({elec_cjp}18)", web_weld_electrode=elec_cjp,
            cjp_bevel_deg=45.0, backing_bar_spec=backing_spec, erection_clip_spec=erection_spec,
            ndt_requirement=ndt_req, weight_steel_kg=wt_kg,
            max_dcr=round(gov_c.dcr, 3), governing_check=gov_c.name,
            is_ok=all(c.is_ok for c in checks), checks=checks, warnings=warnings,
        )

    # ==================== شاخه B: وصله غیرمستقیم جوشی ====================
    if meth == "INDIRECT_WELDED":
        if is_seismic:
            warnings.append("توصیه AISC 341 و اصغری: در قاب‌های لرزه‌ای ویژه (SMF/C-SMF/SCBF)، وصله مستقیم CJP ارجح است؛ وصله پوششی جوشی طبق بند ۱۰-۳-۲-۱۲ مبحث دهم کنترل شد.")

        fl_filler_t = eff_gap_f if eff_gap_f > 2.0 else 0.0
        is_ext_filler = (fl_filler_t > 6.0)
        if cs_params.override_flange_b_mm > 20.0:
            b_spf = float(cs_params.override_flange_b_mm)
            b_fil_f = min(bf_gov - 20.0, b_spf + 40.0) if is_ext_filler else b_spf
        else:
            if is_ext_filler:
                b_fil_f = max(80.0, float(int((bf_gov - 40.0) // 10) * 10))
                b_spf = max(60.0, float(int((b_fil_f - 40.0) // 10) * 10))
            else:
                margin_f = 80.0 if fam == "BOX" else 50.0
                b_spf = max(60.0, float(int((bf_gov - margin_f) // 10) * 10))
                b_fil_f = b_spf

        f_allow_comp = fy_pl if basis == "APPROX_CAPACITY" else Fcr_pl_allow
        t_req_comp = (Puf_comp * 1000.0) / max(1.0, phi_y * f_allow_comp * b_spf)
        t_req_tens = (Puf_tens * 1000.0) / max(1.0, phi_y * fy_pl * b_spf)
        t_spf_req = max(t_req_comp, t_req_tens)

        if cs_params.override_flange_t_mm >= 6.0:
            t_spf = float(cs_params.override_flange_t_mm)
        else:
            t_spf = snap_plate_thickness_m(max(0.010, t_spf_req / 1000.0), min_t_m=0.010, available_mm=avail_tp, max_t_mm=max(avail_tp)) * 1000.0
            if t_spf_req > max(avail_tp) and fy_pl < 340.0:
                fy_pl, fu_pl = 355.0, 510.0
                Fcr_pl_allow = min(Fcr_col, fy_pl)
                f_allow_comp = fy_pl if basis == "APPROX_CAPACITY" else Fcr_pl_allow
                t_spf_req = max(
                    (Puf_comp * 1000.0) / max(1.0, phi_y * f_allow_comp * b_spf),
                    (Puf_tens * 1000.0) / max(1.0, phi_y * fy_pl * b_spf),
                )
                t_spf = snap_plate_thickness_m(max(0.010, t_spf_req / 1000.0), min_t_m=0.010, available_mm=avail_tp, max_t_mm=max(avail_tp)) * 1000.0

        elec_f, fue_f = _electrode_fu_mpa(cs_params.electrode_grade, max(t_spf, tf_gov), is_seismic, fy_col_mpa=max(fy_col_mpa, fy_pl))
        aw_f_min = _min_fillet_weld_mm(max(t_spf, tf_gov))
        # محدودیت حداکثر بعد جوش گوشه روی لبه ورق
        t_edge_f = min(fl_filler_t, t_spf) if is_ext_filler else min(t_spf, tf_gov)
        aw_f_max = max(aw_f_min, t_edge_f - 2.0)
        if cs_params.override_flange_aw_mm >= 4.0:
            aw_f_calc = float(cs_params.override_flange_aw_mm)
        else:
            aw_f_calc = min(aw_f_max, max(aw_f_min, float(int(min(24.0, max(10.0, round(0.55 * t_spf / 2.0) * 2))))))

        # مقاومت فلز پایه در هر دو لبه (ورق وصله و ستون/پرکننده — با مصالح دقیق هرکدام!)
        bm_cap_pl = min(0.6 * fy_pl * t_spf, phi_u * 0.6 * fu_pl * t_spf)
        bm_cap_fil = min(0.6 * fy_pl * fl_filler_t, phi_u * 0.6 * fu_pl * fl_filler_t) if is_ext_filler else 1e12
        bm_cap_col = min(0.6 * fy_col_mpa * tf_gov, phi_u * 0.6 * fu_col * tf_gov)
        bm_cap_iface_A = min(bm_cap_pl, bm_cap_fil) if is_ext_filler else min(bm_cap_pl, bm_cap_col)
        bm_cap_iface_B = min(bm_cap_fil, bm_cap_col) if is_ext_filler else bm_cap_iface_A

        Lw_f_req = (Puf * 1000.0) / max(1.0, phi_u * 0.6 * fue_f * 0.707 * aw_f_calc)
        Lw_f_bm = (Puf * 1000.0) / max(1.0, bm_cap_iface_A)
        L_half_f_min = max(0.5 * bf_gov, 150.0, 0.5 * (Lw_f_req - b_spf), 0.5 * (Lw_f_bm - b_spf))

        if cs_params.override_flange_L_half_mm >= 50.0:
            L_half_f = float(cs_params.override_flange_L_half_mm)
        else:
            L_half_f = float(int(math.ceil(L_half_f_min / 25.0) * 25))

        Lw_f_prov = 2.0 * L_half_f + b_spf
        fru_f = (Puf * 1000.0) / max(1.0, Lw_f_prov)
        aw_f_draw = aw_f_calc + (eff_gap_f if transition_mode in ("NO_FILLER_GAP", "FLUSH_FILLER") else 0.0)
        if transition_mode == "FLUSH_FILLER" and aw_f_draw > t_spf + fl_filler_t - 2.0:
            warnings.append(f"بُعد جوش اجرایی بال ({aw_f_draw:.0f}mm) نسبت به لبه ورق+پرکننده ({t_spf+fl_filler_t:.0f}mm) بالاست.")

        # طول ورق پرکننده ضخیم (Interface B: پرکننده به بال ستون — گام ۵-ب مثال ۱۵-۴۰ و بند ۱۰-۲-۹-۵-پ!)
        if is_ext_filler:
            Lw_fil_req = max(
                (Puf * 1000.0) / max(1.0, phi_u * 0.6 * fue_f * 0.707 * aw_f_calc),
                (Puf * 1000.0) / max(1.0, bm_cap_iface_B),
            )
            L_fil_f = max(L_half_f + 50.0, float(int(math.ceil(max(0.0, 0.5 * (Lw_fil_req - b_fil_f)) / 25.0) * 25)))
            Lw_fil_prov = 2.0 * L_fil_f + b_fil_f
            fru_fil = (Puf * 1000.0) / max(1.0, Lw_fil_prov)
        else:
            L_fil_f = L_half_f if fl_filler_t > 0 else 0.0
            fru_fil = 0.0

        fl_filler_spec = f"PL {int(L_fil_f)}×{int(b_fil_f)}×{int(round(fl_filler_t))} Filler" if fl_filler_t > 0 else "نیاز ندارد"

        cap_fl_comp_kN = phi_y * f_allow_comp * b_spf * t_spf * 1e-3
        cap_fl_tens_kN = phi_y * fy_pl * b_spf * t_spf * 1e-3
        dcr_fl_plate = max(Puf_comp / max(1e-3, cap_fl_comp_kN), Puf_tens / max(1e-3, cap_fl_tens_kN))
        checks.append(CheckItem(
            "مقاومت فشاری و کششی ورق وصله بال‌ها", "15-16-5 / 10-2-4",
            round(dcr_fl_plate, 3), 1.0, "D/C",
            f"PL {int(2*L_half_f)}×{int(b_spf)}×{int(t_spf)} (φ={phi_y:.2f}, Fcr={f_allow_comp:.1f}, Fy={fy_pl:.0f} MPa)",
        ))
        checks.append(CheckItem(
            f"جوش ورق وصله بال‌ها ({elec_f}, aw={aw_f_draw:.0f}mm)", "10-2-9-2 / 15-40",
            round(fru_f, 1), round(phi_u * 0.6 * fue_f * 0.707 * aw_f_calc, 1), "N/mm",
            f"Lw={Lw_f_prov:.0f}mm | پرکننده: {fl_filler_spec}",
        ))
        checks.append(CheckItem(
            "تسلیم و گسیختگی برشی فلز پایه در لبه ورق وصله بال (رابط A)", "10-2-9-4 / 15-40",
            round(fru_f, 1), round(bm_cap_iface_A, 1), "N/mm",
            f"cap_A={bm_cap_iface_A:.0f} N/mm (ورق {t_spf:.0f}mm / {'پرکننده' if is_ext_filler else 'بال ستون'})",
        ))
        if is_ext_filler:
            checks.append(CheckItem(
                "جوش و فلز پایه اتصال ورق پرکننده ضخیم به بال ستون (رابط B — بند ۱۰-۲-۹-۵-پ)",
                "10-2-9-5-پ / 15-40-5ب",
                round(fru_fil, 1), round(min(bm_cap_iface_B, phi_u * 0.6 * fue_f * 0.707 * aw_f_calc), 1), "N/mm",
                f"PL {int(L_fil_f)}×{int(b_fil_f)}×{int(round(fl_filler_t))} | Lw_fil={2*L_fil_f+b_fil_f:.0f}mm",
            ))

        # ب-۲) طراحی ورق‌های وصله جان
        if cs_params.override_web_b_mm > 20.0:
            b_spw = float(cs_params.override_web_b_mm)
        elif fam == "BOX":
            b_spw = max(80.0, float(int((d_gov - 80.0) // 10) * 10))
        else:
            b_spw = max(80.0, float(int((max(80.0, p_small["h_w"] - 60.0)) // 10) * 10))

        if fam == "BOX":
            t_w_v = (Vuw * 1000.0) / max(1.0, 1.0 * 0.6 * fy_pl * b_spw)
            t_w_p = (Nuw * 1000.0) / max(1.0, phi_y * (fy_pl if is_net_tension else f_allow_comp) * b_spw)
            t_w_m = (Muw * 1e6) / max(1.0, phi_y * 0.25 * (b_spw ** 2) * fy_pl)
            t_w_req = max(t_w_v, t_w_p + 0.89 * t_w_m, t_spf if (abs(d_gov - bf_gov) < 10 and basis != "APPROX_CAPACITY") else 10.0)
        else:
            t_w_v = (Vuw * 1000.0) / max(1.0, 2.0 * 1.0 * 0.6 * fy_pl * b_spw)
            t_w_p = (Nuw * 1000.0) / max(1.0, 2.0 * phi_y * (fy_pl if is_net_tension else f_allow_comp) * b_spw)
            t_w_req = max(t_w_v, t_w_p, 8.0)

        if cs_params.override_web_t_mm >= 6.0:
            t_spw = float(cs_params.override_web_t_mm)
        else:
            t_spw = snap_plate_thickness_m(max(0.008, t_w_req / 1000.0), min_t_m=0.008, available_mm=avail_tp, max_t_mm=max(avail_tp)) * 1000.0

        elec_w, fue_w = _electrode_fu_mpa(cs_params.electrode_grade, max(t_spw, tw_gov), is_seismic, fy_col_mpa=max(fy_col_mpa, fy_pl))
        aw_w_min = _min_fillet_weld_mm(max(t_spw, tw_gov))
        aw_w_max = max(aw_w_min, t_spw - 2.0)

        def _eval_web_weld(Lh: float, aw_c: float) -> Tuple[Dict[str, float], float, float]:
            if basis == "APPROX_CAPACITY":
                Lw = 2.0 * Lh + b_spw
                fru = (0.5 * Nuw * 1000.0 if fam == "I" else Nuw * 1000.0) / max(1.0, Lw)
                w_inf = {"fru": fru, "Aw": Lw, "Tu_kNm": 0.0}
            else:
                vx_each = (0.5 * Vuw) if fam == "I" else Vuw
                ny_each = (0.5 * Nuw) if fam == "I" else Nuw
                m_each = 0.0 if fam == "I" else Muw
                w_inf = _c_weld_group_stress_n_mm(Lh, b_spw, vx_each, ny_each, m_each)
                fru = w_inf["fru"]
            dcr_w = fru / max(1.0, phi_u * 0.6 * fue_w * 0.707 * aw_c)
            # کنترل هم‌زمان فلز پایه روی جان ستون (در H دوطرفه: 2*fru) و روی خود لبه ورق وصله جان (یک‌طرفه: fru)!
            bm_cap_col_w = min(0.6 * fy_col_mpa * tw_gov, phi_u * 0.6 * fu_col * tw_gov)
            bm_cap_pl_w = min(0.6 * fy_pl * t_spw, phi_u * 0.6 * fu_pl * t_spw)
            mult_col = 2.0 if fam == "I" else 1.0
            dcr_bm_w = max((mult_col * fru) / max(1.0, bm_cap_col_w), fru / max(1.0, bm_cap_pl_w))
            return w_inf, dcr_w, dcr_bm_w

        if cs_params.override_web_L_half_mm >= 50.0 and cs_params.override_web_aw_mm >= 4.0:
            L_half_w = float(cs_params.override_web_L_half_mm)
            aw_w_calc = float(cs_params.override_web_aw_mm)
            w_inf, dcr_w_weld, dcr_w_bm = _eval_web_weld(L_half_w, aw_w_calc)
        else:
            L_start = int(math.ceil(max(0.5 * d_gov if fam == "BOX" else 150.0, 150.0) / 25.0) * 25)
            L_cands = [float(cs_params.override_web_L_half_mm)] if cs_params.override_web_L_half_mm >= 50.0 else [float(L_start + 25 * k) for k in range(36)]
            aw_cands = [float(cs_params.override_web_aw_mm)] if cs_params.override_web_aw_mm >= 4.0 else [float(a) for a in (6, 8, 10, 12, 14, 16, 18, 20, 22, 24, 26, 28, 30) if aw_w_min <= a <= max(aw_w_max, aw_w_min)]
            best_w = None
            for Lh in L_cands:
                for aw_c in aw_cands:
                    wi, dw, dbm = _eval_web_weld(Lh, aw_c)
                    mx = max(dw, dbm)
                    if mx <= 1.0 + 1e-6:
                        best_w = (Lh, aw_c, wi, dw, dbm)
                        break
                    if best_w is None or mx < max(best_w[3], best_w[4]):
                        best_w = (Lh, aw_c, wi, dw, dbm)
                if best_w is not None and max(best_w[3], best_w[4]) <= 1.0 + 1e-6:
                    break
            assert best_w is not None
            L_half_w, aw_w_calc, w_inf, dcr_w_weld, dcr_w_bm = best_w

        aw_w_draw = aw_w_calc + (eff_gap_w if eff_gap_w <= 6.0 else 0.0)
        mult_w_pl = 1.0 if fam == "BOX" else 2.0
        Vnw_kN = mult_w_pl * 0.6 * fy_pl * b_spw * t_spw * 1e-3
        Pnw_kN = mult_w_pl * (fy_pl if is_net_tension else f_allow_comp) * b_spw * t_spw * 1e-3
        Mnw_kNm = (0.25 * t_spw * (b_spw ** 2) * fy_pl) * 1e-6
        pr_ratio = Nuw / max(1e-3, phi_y * Pnw_kN)
        mr_ratio = (Muw / max(1e-3, phi_y * Mnw_kNm)) if (fam == "BOX" and Muw > 1e-3) else 0.0
        dcr_w_pm = (pr_ratio + (8.0 / 9.0) * mr_ratio) if pr_ratio >= 0.2 else (0.5 * pr_ratio + mr_ratio)

        checks.append(CheckItem(
            "برش و اندرکنش محوری-خمشی ورق‌های وصله جان", "15-16-5 / 10-2-6",
            round(max(Vuw / max(1e-3, Vnw_kN), dcr_w_pm), 3), 1.0, "D/C",
            f"2PL {int(2*L_half_w)}×{int(b_spw)}×{int(t_spw)} | DCR_v={Vuw/max(1e-3,Vnw_kN):.2f}, DCR_PM={dcr_w_pm:.2f}",
        ))
        checks.append(CheckItem(
            f"جوش خارج از مرکز ورق وصله جان ({elec_w}, aw={aw_w_draw:.0f}mm)", "15-40 / 15-41",
            round(w_inf["fru"], 1), round(phi_u * 0.6 * fue_w * 0.707 * aw_w_calc, 1), "N/mm",
            f"Tu={w_inf['Tu_kNm']:.1f} kN·m | فلز پایه جان و ورق D/C={dcr_w_bm:.2f}",
        ))
        checks.append(CheckItem(
            "تسلیم و گسیختگی برشی فلز پایه در جان ستون و لبه ورق جان", "10-2-9-4 / 15-41",
            round(dcr_w_bm, 3), 1.0, "D/C",
            f"{'جوش دوطرفه جان H' if fam=='I' else 'جوش جداره باکس'} | tw_min={tw_gov:.1f}mm, t_spw={t_spw:.0f}mm",
        ))

        vol = 2.0 * (2.0 * L_half_f * b_spf * t_spf) + 2.0 * (2.0 * L_half_w * b_spw * t_spw)
        if fl_filler_t > 0:
            vol += 2.0 * (L_fil_f * b_fil_f * fl_filler_t)
        if has_taper:
            perim = 2.0 * (max(d_bot_al, d_top_mm) + max(bf_bot_al, bf_top_mm)) if fam == "BOX" else (2.0 * max(bf_bot_al, bf_top_mm) + max(d_bot_al, d_top_mm))
            vol += perim * max(tf_bot_al, tf_top_mm) * taper_len
        wt_kg = round(vol * 7.85e-6, 1)

        gov_c = max(checks, key=lambda c: c.dcr)
        return ColumnSpliceDesignResult(
            col_bot_name=col_bot_name, col_top_name=col_top_name, col_label=col_label,
            story_bot=story_bot, story_top=story_top,
            bot_section=bot_section, top_section=top_section, shape_family=fam,
            is_cft=is_cft, is_cft_to_steel=is_cft_to_steel, is_gravity_only=is_gravity_only,
            is_rotated_90=is_rotated_90, is_inverted_step=is_inverted_step,
            splice_method="INDIRECT_WELDED", seismic_system=sys_u, design_basis=basis,
            splice_location=loc_mode, is_demand_critical_weld=is_dc_weld, uses_ecl_phi=uses_ecl_phi,
            d_bot_mm=d_bot_al, bf_bot_mm=bf_bot_al, tf_bot_mm=tf_bot_al, tw_bot_mm=tw_bot_al,
            d_top_mm=d_top_mm, bf_top_mm=bf_top_mm, tf_top_mm=tf_top_mm, tw_top_mm=tw_top_mm,
            col_height_m=round(col_height_m, 2), clear_height_m=round(clear_height_m, 2),
            splice_elev_above_floor_mm=round(elev_above_fl, 1), min_clearance_req_mm=round(min_clear_mm, 1),
            location_ok=loc_ok, gap_d_mm=round(gap_d, 1), gap_b_mm=round(gap_b, 1),
            transition_mode=transition_mode, has_taper_1_6=has_taper, taper_length_mm=taper_len,
            butt_bevel_slope=butt_bevel,
            Nu_design_kN=round(Nu_kN, 2), Mu_design_kNm=round(Mu_abs, 2), Vu_design_kN=round(Vu_abs, 2),
            Mp_min_kNm=round(Mp_min_kNm, 2), Fcr_col_mpa=round(Fcr_col, 2), Ry_col=round(ry_col, 2),
            demand_source=demand_source, gov_combo=gov_combo,
            Puf_kN=round(Puf, 2), Puf_tens_kN=round(Puf_tens, 2), Nuw_kN=round(Nuw, 2), Vuw_kN=round(Vuw, 2), Muw_kNm=round(Muw, 2),
            flange_plate_count=2, flange_plate_b_mm=b_spf, flange_plate_t_mm=t_spf,
            flange_plate_L_half_mm=L_half_f, flange_plate_L_total_mm=2.0 * L_half_f,
            flange_plate_spec=f"2PL {int(2*L_half_f)}×{int(b_spf)}×{int(t_spf)}",
            flange_weld_aw_mm=round(aw_f_draw, 1), flange_weld_electrode=elec_f,
            flange_weld_fru_n_mm=round(fru_f, 2),
            flange_filler_t_mm=round(fl_filler_t, 1), flange_filler_b_mm=round(b_fil_f, 1),
            flange_filler_L_mm=round(L_fil_f, 1), flange_filler_spec=fl_filler_spec,
            web_plate_count=2, web_plate_b_mm=b_spw, web_plate_t_mm=t_spw,
            web_plate_L_half_mm=L_half_w, web_plate_L_total_mm=2.0 * L_half_w,
            web_plate_spec=f"2PL {int(2*L_half_w)}×{int(b_spw)}×{int(t_spw)}",
            web_weld_aw_mm=round(aw_w_draw, 1), web_weld_electrode=elec_w,
            web_weld_fru_n_mm=round(w_inf["fru"], 2),
            web_filler_t_mm=0.0, web_filler_spec="نیاز ندارد",
            weight_steel_kg=wt_kg, max_dcr=round(gov_c.dcr, 3), governing_check=gov_c.name,
            is_ok=all(c.is_ok for c in checks), checks=checks, warnings=warnings,
        )

    # ==================== شاخه C: وصله غیرمستقیم پیچی ====================
    if fam == "BOX":
        warnings.append("تذکر اجرایی باکس/CFT: اجرای وصله پیچی روی ستون قوطی بسته نیازمند دریچه دسترسی (Hand-Hole) یا پیچ یک‌طرفه (Blind Bolt) است؛ برای ستون باکس، وصله مستقیم CJP ارجح است.")

    b_grade = str(cs_params.bolt_grade or "10.9").upper()
    b_mode = str(cs_params.bolt_connection_mode or "SLIP_CRITICAL").upper()
    fl_filler_t = eff_gap_f if eff_gap_f > 2.0 else 0.0
    r_filler_bolt = max(0.85, 1.0 - 0.0154 * (fl_filler_t - 6.0)) if fl_filler_t > 6.0 else 1.0

    use_double_shear_f = (fam == "I") and (Puf > 1200.0)
    n_planes_f = 2 if use_double_shear_f else 1

    b_spf = float(cs_params.override_flange_b_mm) if cs_params.override_flange_b_mm > 20.0 else float(int(bf_gov // 10) * 10)
    bolt_cands = [cs_params.override_bolt_name] if cs_params.override_bolt_name in BOLT_CATALOG else ["M20", "M22", "M24", "M27", "M30", "M36"]

    best_bf = None
    for b_nm in bolt_cands:
        bc_i = _bolt_capacities_kN(b_nm, b_grade, b_mode, cs_params.slip_surface_class, cs_params.threads_excluded, n_planes_f, r_filler_bolt, phi_u=phi_u)
        db, dh = bc_i["d_mm"], bc_i["hole_mm"]
        pitch = max(70.0, float(int(math.ceil((3.0 * db) / 5.0) * 5)))
        edg = max(35.0, float(int(math.ceil((1.5 * db) / 5.0) * 5)))
        col_cands = [int(cs_params.override_flange_bolt_cols)] if cs_params.override_flange_bolt_cols >= 2 else ([4, 2] if b_spf >= 360.0 else [2])
        for nc_f in col_cands:
            if not cs_params.override_flange_bolt_cols and nc_f == 4 and b_spf < 2.0 * edg + 3.0 * pitch:
                continue
            row_cands = [int(cs_params.override_flange_bolt_rows)] if cs_params.override_flange_bolt_rows >= 2 else list(range(2, 13))
            for nr_f in row_cands:
                n_b_f = nr_f * nc_f
                dcr_bf = Puf / max(1e-3, n_b_f * bc_i["phi_Rn_gov_kN"])
                b_in_eff = max(40.0, bf_gov - tw_gov - 30.0) if use_double_shear_f else b_spf
                Ag_per_t = 0.5 * (b_spf + b_in_eff) if use_double_shear_f else b_spf
                An_per_t = max(20.0, Ag_per_t - nc_f * (dh + 2.0))
                Ae_per_t = min(0.85 * Ag_per_t, An_per_t)
                t_req_y = max(
                    (Puf_comp * 1000.0) / max(1.0, phi_y * Fcr_pl_allow * Ag_per_t),
                    (Puf_tens * 1000.0) / max(1.0, phi_y * fy_pl * Ag_per_t),
                )
                t_req_u = (Puf_tens * 1000.0) / max(1.0, phi_u * fu_pl * Ae_per_t) if Puf_tens > 0.1 else 0.0
                rn_bear_per_t = (
                    nc_f * min(1.2 * max(5.0, edg - 0.5 * dh) * fu_pl, 2.4 * db * fu_pl)
                    + (nr_f - 1) * nc_f * min(1.2 * max(5.0, pitch - dh) * fu_pl, 2.4 * db * fu_pl)
                )
                t_req_bear = (Puf * 1000.0) / max(1.0, phi_u * rn_bear_per_t)
                t_tot_req = max(t_req_y, t_req_u, t_req_bear)
                t_each_req = (0.5 * t_tot_req) if use_double_shear_f else t_tot_req
                if cs_params.override_flange_t_mm >= 8.0:
                    t_spf = float(cs_params.override_flange_t_mm)
                else:
                    t_spf = snap_plate_thickness_m(max(0.012, t_each_req / 1000.0), min_t_m=0.012, available_mm=avail_tp, max_t_mm=max(avail_tp)) * 1000.0
                t_tot_prov = (2.0 * t_spf) if use_double_shear_f else t_spf

                # اتکا روی بال ستون کوچک‌تر و روی ورق وصله
                rn_bear_col = (
                    nc_f * min(1.2 * max(5.0, edg - 0.5 * dh) * tf_gov * fu_col, 2.4 * db * tf_gov * fu_col)
                    + (nr_f - 1) * nc_f * min(1.2 * max(5.0, pitch - dh) * tf_gov * fu_col, 2.4 * db * tf_gov * fu_col)
                ) * 1e-3
                dcr_bear_col = Puf / max(1e-3, phi_u * rn_bear_col)
                dcr_bear_pl = Puf / max(1e-3, phi_u * rn_bear_per_t * t_tot_prov * 1e-3)
                dcr_pl_y = max(
                    Puf_comp / max(1e-3, phi_y * Fcr_pl_allow * Ag_per_t * t_tot_prov * 1e-3),
                    Puf_tens / max(1e-3, phi_y * fy_pl * Ag_per_t * t_tot_prov * 1e-3),
                )
                dcr_pl_u = (Puf_tens / max(1e-3, phi_u * fu_pl * Ae_per_t * t_tot_prov * 1e-3)) if Puf_tens > 0.1 else 0.0

                # برش قالبی (Block Shear — 10-2-9-4-3) هم روی ورق وصله بال و هم روی خود بال ستون!
                L_gv = (nr_f - 1) * pitch + edg
                A_gv_pl = 2.0 * L_gv * t_tot_prov
                A_nv_pl = 2.0 * (L_gv - (nr_f - 0.5) * (dh + 2.0)) * t_tot_prov
                A_nt_pl = max(10.0, (b_spf - 2.0 * edg - max(0, nc_f - 1) * (dh + 2.0)) * t_tot_prov)
                Rn_bs_pl = min(0.6 * fu_pl * A_nv_pl + fu_pl * A_nt_pl, 0.6 * fy_pl * A_gv_pl + fu_pl * A_nt_pl) * 1e-3

                A_gv_c = 2.0 * L_gv * tf_gov
                A_nv_c = 2.0 * (L_gv - (nr_f - 0.5) * (dh + 2.0)) * tf_gov
                A_nt_c = max(10.0, (bf_gov - 2.0 * edg - max(0, nc_f - 1) * (dh + 2.0)) * tf_gov)
                Rn_bs_c = min(0.6 * fu_col * A_nv_c + fu_col * A_nt_c, 0.6 * fy_col_mpa * A_gv_c + fu_col * A_nt_c) * 1e-3
                dcr_bs = Puf / max(1e-3, phi_u * min(Rn_bs_pl, Rn_bs_c))

                mx_f = max(dcr_bf, dcr_bear_col, dcr_bear_pl, dcr_pl_y, dcr_pl_u, dcr_bs)
                cand = (mx_f, b_nm, bc_i, nr_f, nc_f, pitch, edg, t_spf, t_tot_prov, dcr_bf, max(dcr_bear_col, dcr_bear_pl), max(dcr_pl_y, dcr_pl_u), dcr_bs)
                if mx_f <= 1.0 + 1e-6:
                    best_bf = cand
                    break
                if best_bf is None or mx_f < best_bf[0]:
                    best_bf = cand
            if best_bf is not None and best_bf[0] <= 1.0 + 1e-6:
                break
        if best_bf is not None and best_bf[0] <= 1.0 + 1e-6:
            break

    assert best_bf is not None
    _, b_nm, bc_f, nr_f, nc_f, pitch_f, edg_f, t_spf, t_tot_f, dcr_bf, dcr_bear_f, dcr_pl_f, dcr_bs_f = best_bf
    L_half_f = float(cs_params.override_flange_L_half_mm) if cs_params.override_flange_L_half_mm >= 80.0 else max(0.5 * bf_gov, edg_f + (nr_f - 1) * pitch_f + edg_f + 10.0)
    L_half_f = float(int(math.ceil(L_half_f / 10.0) * 10))
    gage_f = round((b_spf - 2.0 * edg_f) / max(1, nc_f - 1), 1)
    fl_filler_spec = f"PL {int(L_half_f)}×{int(b_spf)}×{int(round(fl_filler_t))} Filler (Rf={r_filler_bolt:.2f})" if fl_filler_t > 0 else "نیاز ندارد"

    # کنترل هندسی حداقل فاصله پیچ‌ها (2.67·db) در صورت بازنویسی دستی کاربر
    min_sp_req = round(2.67 * bc_f["d_mm"], 1)
    if gage_f < min_sp_req:
        checks.append(CheckItem(
            "کنترل هندسی فاصله عرضی پیچ‌های بال (gage ≥ 2.67·db)", "10-2-9-3-3",
            min_sp_req, max(1.0, gage_f), "mm",
            f"عرض بال ({b_spf:.0f}mm) برای {nc_f} ستون پیچ {b_nm} کافی نیست!",
        ))

    checks.append(CheckItem(
        f"پیچ‌های ورق وصله بال ({nr_f*nc_f}×{b_nm}-{b_grade} در هر سمت | {b_mode})",
        "10-2-9-3 / 10-2-9-5-ت",
        round(dcr_bf, 3), 1.0, "D/C",
        f"{'دوصفحه برشی (داخلی+خارجی)' if use_double_shear_f else 'تک‌صفحه برشی'} | ضریب پرکننده={r_filler_bolt:.2f} | φu={phi_u:.2f}",
    ))
    checks.append(CheckItem(
        "تسلیم، گسیختگی خالص، اتکا و برش قالبی بال و ورق بال",
        "10-2-9-3-10 / 10-2-9-4",
        round(max(dcr_pl_f, dcr_bear_f, dcr_bs_f), 3), 1.0, "D/C",
        f"{'4PL' if use_double_shear_f else '2PL'} {int(2*L_half_f)}×{int(b_spf)}×{int(t_spf)} | Pl={dcr_pl_f:.2f}, Bear={dcr_bear_f:.2f}, BS={dcr_bs_f:.2f}",
    ))

    # ج-۲) ورق‌های وصله پیچی جان (با تحلیل برداری گروه پیچ خارج از مرکز + اندرکنش P-M ورق جان در باکس!)
    n_planes_w = 2 if fam == "I" else 1
    bc_w = _bolt_capacities_kN(b_nm, b_grade, b_mode, cs_params.slip_surface_class, cs_params.threads_excluded, n_planes_w, 1.0, phi_u=phi_u)
    db, dh = bc_w["d_mm"], bc_w["hole_mm"]
    pitch_w, edg_w = pitch_f, edg_f
    b_spw = float(cs_params.override_web_b_mm) if cs_params.override_web_b_mm > 40.0 else (
        max(140.0, float(int((d_gov - 80.0) // 10) * 10)) if fam == "BOX"
        else max(140.0, float(int((max(140.0, p_small["h_w"] - 50.0)) // 10) * 10))
    )

    col_w_cands = [int(cs_params.override_web_bolt_cols)] if cs_params.override_web_bolt_cols >= 1 else ([3, 2] if b_spw >= 260.0 else [2])
    row_w_cands = [int(cs_params.override_web_bolt_rows)] if cs_params.override_web_bolt_rows >= 2 else list(range(2, 11))
    best_bw = None
    for nc_w in col_w_cands:
        if not cs_params.override_web_bolt_cols and nc_w >= 2 and b_spw < 2.0 * edg_w + (nc_w - 1) * pitch_w * 0.85:
            continue
        g_w = (b_spw - 2.0 * edg_w) / max(1, nc_w - 1)
        for nr_w in row_w_cands:
            eb = _eccentric_bolt_group_max_kN(nr_w, nc_w, pitch_w, g_w, edg_w + 10.0, Vuw, Nuw, Muw)
            dcr_bw = eb["Ru_max_kN"] / max(1e-3, bc_w["phi_Rn_gov_kN"])
            rn_b_col_w = phi_u * min(1.2 * max(5.0, edg_w - 0.5 * dh) * tw_gov * fu_col, 2.4 * db * tw_gov * fu_col) * 1e-3
            dcr_bear_w_col = eb["Ru_max_kN"] / max(1e-3, rn_b_col_w)
            mx_w = max(dcr_bw, dcr_bear_w_col)
            cand_w = (mx_w, nr_w, nc_w, eb, dcr_bw, dcr_bear_w_col)
            if mx_w <= 1.0 + 1e-6:
                best_bw = cand_w
                break
            if best_bw is None or mx_w < best_bw[0]:
                best_bw = cand_w
        if best_bw is not None and best_bw[0] <= 1.0 + 1e-6:
            break

    assert best_bw is not None
    _, nr_w, nc_w, eb_w, dcr_bw, dcr_bear_w_col = best_bw
    L_half_w = float(cs_params.override_web_L_half_mm) if cs_params.override_web_L_half_mm >= 80.0 else float(int(math.ceil((edg_w + (nr_w - 1) * pitch_w + edg_w + 10.0) / 10.0) * 10))
    mult_w_pl = 1.0 if fam == "BOX" else 2.0
    b_net_w = max(20.0, b_spw - nc_w * (dh + 2.0))
    f_w_allow = fy_pl if is_net_tension else Fcr_pl_allow
    t_spw_req = max(
        (Vuw * 1000.0) / max(1.0, mult_w_pl * 0.6 * fy_pl * b_spw),
        (Vuw * 1000.0) / max(1.0, mult_w_pl * phi_u * 0.6 * fu_pl * b_net_w),
        (Nuw * 1000.0) / max(1.0, mult_w_pl * phi_y * f_w_allow * b_spw),
        ((Nuw * 1000.0) / max(1.0, mult_w_pl * phi_u * fu_pl * min(0.85 * b_spw, b_net_w))) if is_net_tension else 0.0,
        (eb_w["Ru_max_kN"] * 1000.0) / max(1.0, mult_w_pl * phi_u * min(1.2 * max(5.0, edg_w - 0.5 * dh) * fu_pl, 2.4 * db * fu_pl)),
    )
    if fam == "BOX" and Muw > 1e-3:
        z_net_per_t = 0.25 * (b_net_w ** 2)
        t_spw_req = max(t_spw_req, (Nuw * 1000.0) / max(1.0, phi_y * f_w_allow * b_spw) + 0.89 * (Muw * 1e6) / max(1.0, phi_y * fy_pl * z_net_per_t))

    if cs_params.override_web_t_mm >= 8.0:
        t_spw = float(cs_params.override_web_t_mm)
    else:
        t_spw = snap_plate_thickness_m(max(0.010, t_spw_req / 1000.0), min_t_m=0.010, available_mm=avail_tp, max_t_mm=max(avail_tp)) * 1000.0

    dcr_w_pl_v = max(
        (Vuw * 1000.0) / max(1.0, mult_w_pl * 0.6 * fy_pl * b_spw * t_spw),
        (Vuw * 1000.0) / max(1.0, mult_w_pl * phi_u * 0.6 * fu_pl * b_net_w * t_spw),
    )
    pr_w = (Nuw * 1000.0) / max(1.0, mult_w_pl * phi_y * f_w_allow * b_spw * t_spw)
    mr_w = ((Muw * 1e6) / max(1.0, phi_y * fy_pl * 0.25 * (b_net_w ** 2) * t_spw)) if (fam == "BOX" and Muw > 1e-3) else 0.0
    dcr_w_pm = (pr_w + (8.0 / 9.0) * mr_w) if pr_w >= 0.2 else (0.5 * pr_w + mr_w)
    dcr_w_tu = ((Nuw * 1000.0) / max(1.0, mult_w_pl * phi_u * fu_pl * min(0.85 * b_spw, b_net_w) * t_spw)) if is_net_tension else 0.0

    tot_bolts = 2 * (2 * nr_f * nc_f) + (2 if fam == "BOX" else 1) * (2 * nr_w * nc_w)

    checks.append(CheckItem(
        f"گروه پیچ خارج از مرکز ورق جان ({nr_w*nc_w}×{b_nm}-{b_grade} در هر سمت)",
        "10-2-9-3 / AISC J3",
        round(eb_w["Ru_max_kN"], 1), round(bc_w["phi_Rn_gov_kN"], 1), "kN",
        f"e_cg={eb_w['e_cg_mm']:.0f}mm, Tu={eb_w['Tu_kNm']:.1f}kN·m | اتکای جان D/C={dcr_bear_w_col:.2f}",
    ))
    checks.append(CheckItem(
        "تسلیم، برش خالص و اندرکنش P-M ورق‌های وصله جان",
        "10-2-9-4 / 10-2-6",
        round(max(dcr_w_pl_v, dcr_w_pm, dcr_w_tu), 3), 1.0, "D/C",
        f"2PL {int(2*L_half_w)}×{int(b_spw)}×{int(t_spw)} | V_net={dcr_w_pl_v:.2f}, PM={dcr_w_pm:.2f}",
    ))

    n_fl_pl = 4 if use_double_shear_f else 2
    vol = n_fl_pl * (2.0 * L_half_f * b_spf * t_spf) + 2.0 * (2.0 * L_half_w * b_spw * t_spw)
    if fl_filler_t > 0:
        vol += 2.0 * (L_half_f * b_spf * fl_filler_t)
    if has_taper:
        perim = 2.0 * (max(d_bot_al, d_top_mm) + max(bf_bot_al, bf_top_mm)) if fam == "BOX" else (2.0 * max(bf_bot_al, bf_top_mm) + max(d_bot_al, d_top_mm))
        vol += perim * max(tf_bot_al, tf_top_mm) * taper_len
    wt_kg = round(vol * 7.85e-6 + tot_bolts * 0.45, 1)

    gov_c = max(checks, key=lambda c: c.dcr)
    return ColumnSpliceDesignResult(
        col_bot_name=col_bot_name, col_top_name=col_top_name, col_label=col_label,
        story_bot=story_bot, story_top=story_top,
        bot_section=bot_section, top_section=top_section, shape_family=fam,
        is_cft=is_cft, is_cft_to_steel=is_cft_to_steel, is_gravity_only=is_gravity_only,
        is_rotated_90=is_rotated_90, is_inverted_step=is_inverted_step,
        splice_method="INDIRECT_BOLTED", seismic_system=sys_u, design_basis=basis,
        splice_location=loc_mode, is_demand_critical_weld=False, uses_ecl_phi=uses_ecl_phi,
        d_bot_mm=d_bot_al, bf_bot_mm=bf_bot_al, tf_bot_mm=tf_bot_al, tw_bot_mm=tw_bot_al,
        d_top_mm=d_top_mm, bf_top_mm=bf_top_mm, tf_top_mm=tf_top_mm, tw_top_mm=tw_top_mm,
        col_height_m=round(col_height_m, 2), clear_height_m=round(clear_height_m, 2),
        splice_elev_above_floor_mm=round(elev_above_fl, 1), min_clearance_req_mm=round(min_clear_mm, 1),
        location_ok=loc_ok, gap_d_mm=round(gap_d, 1), gap_b_mm=round(gap_b, 1),
        transition_mode=transition_mode, has_taper_1_6=has_taper, taper_length_mm=taper_len,
        butt_bevel_slope=butt_bevel,
        Nu_design_kN=round(Nu_kN, 2), Mu_design_kNm=round(Mu_abs, 2), Vu_design_kN=round(Vu_abs, 2),
        Mp_min_kNm=round(Mp_min_kNm, 2), Fcr_col_mpa=round(Fcr_col, 2), Ry_col=round(ry_col, 2),
        demand_source=demand_source, gov_combo=gov_combo,
        Puf_kN=round(Puf, 2), Puf_tens_kN=round(Puf_tens, 2), Nuw_kN=round(Nuw, 2), Vuw_kN=round(Vuw, 2), Muw_kNm=round(Muw, 2),
        flange_plate_count=n_fl_pl, flange_plate_b_mm=b_spf, flange_plate_t_mm=t_spf,
        flange_plate_L_half_mm=L_half_f, flange_plate_L_total_mm=2.0 * L_half_f,
        flange_plate_spec=f"{n_fl_pl}PL {int(2*L_half_f)}×{int(b_spf)}×{int(t_spf)}",
        flange_filler_t_mm=round(fl_filler_t, 1), flange_filler_b_mm=round(b_spf, 1),
        flange_filler_L_mm=round(L_half_f if fl_filler_t > 0 else 0.0, 1), flange_filler_spec=fl_filler_spec,
        web_plate_count=2, web_plate_b_mm=b_spw, web_plate_t_mm=t_spw,
        web_plate_L_half_mm=L_half_w, web_plate_L_total_mm=2.0 * L_half_w,
        web_plate_spec=f"2PL {int(2*L_half_w)}×{int(b_spw)}×{int(t_spw)}",
        bolt_grade=b_grade, bolt_name=b_nm, bolt_d_mm=db, bolt_hole_mm=dh,
        bolt_mode=b_mode, bolt_filler_factor=round(r_filler_bolt, 3),
        flange_bolt_rows=nr_f, flange_bolt_cols=nc_f, flange_bolt_pitch_mm=pitch_f,
        flange_bolt_gage_mm=gage_f, flange_bolt_edge_mm=edg_f, flange_double_shear=use_double_shear_f,
        web_bolt_rows=nr_w, web_bolt_cols=nc_w, web_bolt_pitch_mm=pitch_w, web_bolt_edge_mm=edg_w,
        total_bolts_per_splice=tot_bolts,
        weight_steel_kg=wt_kg, max_dcr=round(gov_c.dcr, 3), governing_check=gov_c.name,
        is_ok=all(c.is_ok for c in checks), checks=checks, warnings=warnings,
    )
