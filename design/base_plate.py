# -*- coding: utf-8 -*-
"""
design/base_plate.py
موتور جامع تحلیل و طراحی کف‌ستون‌های فولادی و CFT (روش LRFD)
مطابق مبحث دهم مقررات ملی ساختمان (ویرایش ۱۴۰۱ — بخش‌های ۱۰-۲-۹-۸ و ۱۰-۳-۲-۱۴)،
راهنمای طراحی AISC Design Guide 1 و فصل ۱۷ کتاب دکتر اصغری:
  ۱. مقاومت اتکایی تکیه‌گاه بتنی با اثر محصورشدگی هرم ۲:۱ (روابط ۱۷-۱ و شکل ۱۷-۱۲)
  ۲. تحلیل دقیق هر دو روش: توزیع یکنواخت (Uniform — اصلی) و توزیع مثلثی (Triangular — ضمیمه B)
  ۳. پوشش کامل ۵ رژیم بارگذاری:
       - محوری فشاری خالص (e = 0) با پشتیبانی از مقاطع H/I، BOX/CFT، DOUBLE_I و CRS
       - لنگر کوچک / زیربحرانی (0 < e <= e_crit)
       - لنگر بزرگ / فوق‌بحرانی (e_crit < e <= e_over)
       - محوری کششی خالص و با خروج‌ازمرکزیت (e <= f و e > f)
       - لنگر خمشی خالص (Pu ≈ 0 با M_over)
       - لنگر و برش دومحوره با معادل‌سازی دکتر اصغری (β = 1 + 0.414·Mmin/Mmax — شکل ۱۷-۴۴)
  ۴. طراحی میل‌مهارها با جدول ۱۷-۱ (S240/S340/S400/S500/CK45/F1554)، حداقل ۴Ø۲۰،
     ارتقای یک سایز برای میلگرد آجدار، اندرکنش برش+کشش+خمش موضعی (Fisher & Kloiber — شکل ۱۷-۲۰)،
     طول مهاری مستقیم/قلاب ۹۰ و ۱۸۰/ورق انتهایی و خاموت دورپیچ مبحث ۹
  ۵. طراحی خودکار کلید برشی (Shear Key — مقطع I با کنترل اتکای بتن، برش و خمش)
  ۶. طراحی خودکار کف‌ستون سخت‌کننده‌دار (تئوری خطوط تسلیم چشمه‌های ۱ تا ۶ + مقطع T مرکب + جریان برش + جوش awc/awp)
  ۷. الزامات لرزه‌ای بند ۱۰-۳-۲-۱۴ مبحث دهم (زلزله تشدیدیافته Ω0E، سقف ظرفیتی 1.1RyFyZ و 2RyFyZ/H،
     کف برشی FyZ/H، مؤلفه افقی مهاربند متصل به پای ستون و جوش بحرانی لرزه‌ای)
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, asdict
from typing import Any, Dict, List, Optional, Sequence, Tuple

from config.project_config import DesignParameters
from core.models import (
    BraceData,
    ColumnData,
    MaterialProps,
    SectionGeometry,
    StructuralModelSnapshot,
)
from design.base import CheckItem, snap_plate_thickness_m

# جدول ۱۷-۱: مشخصات مکانیکی انواع میل‌مهارها (برحسب MPa)
ANCHOR_ROD_GRADES: Dict[str, Dict[str, Any]] = {
    "S240":      {"fy": 240.0, "fu": 360.0, "deformed": False, "label": "S240 (ساده)"},
    "S340":      {"fy": 340.0, "fu": 500.0, "deformed": True,  "label": "S340 (آجدار)"},
    "S400":      {"fy": 400.0, "fu": 600.0, "deformed": True,  "label": "S400 (آجدار)"},
    "S500":      {"fy": 500.0, "fu": 650.0, "deformed": True,  "label": "S500 (آجدار)"},
    "CK45":      {"fy": 370.0, "fu": 600.0, "deformed": False, "label": "CK45 (ساده پرمقاومت)"},
    "F1554-36":  {"fy": 248.0, "fu": 400.0, "deformed": False, "label": "ASTM F1554 Gr.36"},
    "F1554-55":  {"fy": 380.0, "fu": 517.0, "deformed": False, "label": "ASTM F1554 Gr.55"},
    "F1554-105": {"fy": 724.0, "fu": 862.0, "deformed": False, "label": "ASTM F1554 Gr.105"},
}

STANDARD_ANCHOR_DIAMS_MM: Tuple[float, ...] = (20.0, 22.0, 25.0, 28.0, 30.0, 32.0, 36.0, 40.0, 45.0, 50.0)

# کاتالوگ نیمرخ‌های IPE/IPB برای کلید برشی (d, bf, tw, tf برحسب mm و Zx برحسب mm³)
SHEAR_KEY_PROFILES: Tuple[Tuple[str, float, float, float, float, float], ...] = (
    ("IPE140", 140.0,  73.0,  4.7,  6.9,   88_300.0),
    ("IPE160", 160.0,  82.0,  5.0,  7.4,  124_000.0),
    ("IPE180", 180.0,  91.0,  5.3,  8.0,  166_000.0),
    ("IPE200", 200.0, 100.0,  5.6,  8.5,  221_000.0),
    ("IPE220", 220.0, 110.0,  5.9,  9.2,  285_000.0),
    ("IPE240", 240.0, 120.0,  6.2,  9.8,  367_000.0),
    ("IPE270", 270.0, 135.0,  6.6, 10.2,  484_000.0),
    ("IPE300", 300.0, 150.0,  7.1, 10.7,  628_000.0),
    ("IPB200", 200.0, 200.0,  9.0, 15.0,  643_000.0),
    ("IPB240", 240.0, 240.0, 10.0, 17.0, 1053_000.0),
    ("IPB300", 300.0, 300.0, 11.0, 19.0, 1869_000.0),
    ("IPB360", 360.0, 300.0, 12.5, 22.5, 2683_000.0),
    ("H400x300-BUILTUP", 400.0, 300.0, 20.0, 30.0, 4_200_000.0),
    ("H500x350-BUILTUP", 500.0, 350.0, 25.0, 35.0, 7_100_000.0),
    ("CROSS-400x30", 400.0, 400.0, 30.0, 30.0, 5_600_000.0),
    ("CROSS-500x40", 500.0, 500.0, 40.0, 40.0, 10_500_000.0),
    ("CROSS-600x50", 600.0, 600.0, 50.0, 50.0, 18_000_000.0),
    ("CROSS-750x60-ST52", 750.0, 750.0, 60.0, 60.0, 32_000_000.0),
    ("BOX-SK-800x60-ST52", 800.0, 800.0, 120.0, 60.0, 58_000_000.0),
    ("BOX-SK-1000x80-ST52", 1000.0, 900.0, 160.0, 80.0, 115_000_000.0),
)


def _next_rebar_size_mm(d_mm: float) -> float:
    """در صورت استفاده از میلگرد آجدار، به علت برداشتن آج برای رزوه، یک شماره بزرگ‌تر در نقشه درج می‌شود (شکل ۱۷-۲)."""
    sizes = (20.0, 22.0, 25.0, 28.0, 30.0, 32.0, 36.0, 40.0, 45.0, 50.0)
    for s in sizes:
        if s > d_mm + 0.1:
            return s
    return d_mm + 4.0


@dataclass
class BasePlateParams:
    """پارامترهای ورودی طراحی کف‌ستون‌ها (قابل تنظیم در منوی بیس‌پلیت)."""
    fixity_mode: str = "BIAXIAL_FIXED"      # "BIAXIAL_FIXED" (گیردار دوطرفه) | "FIXED" (یک‌طرفه) | "PINNED" (مفصلی)
    anchor_layout_pattern: str = "AUTO"     # "AUTO" | "TWO_SIDED" | "PERIMETER_4" (چهارطرفه پیرامونی شکل‌های اصغری)
    bearing_method: str = "UNIFORM"         # "UNIFORM" (توزیع یکنواخت اصلی AISC DG1) | "TRIANGULAR" (توزیع مثلثی ضمیمه B)
    apply_seismic_10_3_2_14: bool = True    # اعمال ضوابط لرزه‌ای بند ۱۰-۳-۲-۱۴ مبحث دهم (۱۴۰۱)
    fc_mpa: float = 25.0                    # مقاومت مشخصه بتن پی f'c (MPa)
    pedestal_height_mm: float = 1000.0      # ضخامت پی یا ارتفاع پدسترال h (mm)
    pedestal_location: str = "CENTER"       # "CENTER" (میانی پی گسترده) | "EDGE" (لبه) | "CORNER" (گوشه — A2=A1)
    edge_clearance_c_mm: float = 500.0      # فاصله آزاد c از لبه کف‌ستون تا لبه پی (در حالت EDGE/CENTER)
    plate_fy_mpa: float = 240.0             # تنش تسلیم ورق کف‌ستون (ST37=240 / ST52=355)
    plate_fu_mpa: float = 370.0
    anchor_grade: str = "CK45"              # "S240" | "S340" | "S400" | "S500" | "CK45" | "F1554-36" | "F1554-55" | "F1554-105"
    grout_thickness_mm: float = 50.0        # ضخامت ملات گروت (40 تا 80 mm طبق مبحث ۱۰)
    washer_thickness_mm: float = 0.0        # ضخامت واشر ضخیم جوشی (در صورت سوراخ بزرگ‌شده؛ 0 برای سوراخ استاندارد db+6)
    max_unstiffened_tp_mm: float = 40.0     # اگر tp بدون لچکی > این مقدار شد، خودکار سخت‌کننده (لچکی) طراحی شود
    stiffener_mode: str = "AUTO"            # "AUTO" | "NEVER" | "ALWAYS"
    shear_key_mode: str = "AUTO"            # "AUTO" (در صورت نیاز برشی) | "NEVER" | "ALWAYS"
    electrode_fu_mpa: float = 490.0         # الکترود E7018 = 490 MPa
    available_plates_mm: List[float] = field(
        default_factory=lambda: [15.0, 20.0, 25.0, 30.0, 35.0, 40.0, 45.0, 50.0, 60.0, 70.0, 80.0]
    )
    # بازنویسی دستی ابعاد (در صورت > 0، دقیقاً همان ابعاد کنترل می‌شوند — عالی برای تست مثال‌های اصغری و کنترل دستی)
    override_B_mm: float = 0.0
    override_D_mm: float = 0.0
    override_tp_mm: float = 0.0
    override_edge_dist_mm: float = 0.0
    override_n_anchors: int = 0
    override_anchor_diam_mm: float = 0.0
    override_stiffener_thk_mm: float = 0.0
    override_stiffener_height_mm: float = 0.0
    override_shear_key_profile: str = ""
    override_shear_key_length_mm: float = 0.0

    @classmethod
    def from_dict(cls, d: Optional[Dict[str, Any]]) -> "BasePlateParams":
        if not d:
            return cls()
        kw = {}
        for f_name in cls.__dataclass_fields__:
            if f_name in d and d[f_name] is not None:
                kw[f_name] = d[f_name]
        return cls(**kw)


@dataclass
class BasePlateDesignResult:
    """نتیجه کامل تحلیل و طراحی یک کف‌ستون (آماده برای UI، 3D، Word، Excel، DXF و Tekla)."""
    col_name: str
    col_label: str
    story: str
    section_name: str
    shape_family: str
    is_cft: bool = False
    fixity_mode: str = "FIXED"
    bearing_method: str = "UNIFORM"

    # ابعاد ستون (mm)
    col_d_mm: float = 0.0
    col_bf_mm: float = 0.0
    col_tf_mm: float = 0.0
    col_tw_mm: float = 0.0
    col_height_m: float = 4.0

    # نیروهای طراحی نهایی پس از اعمال بند ۱۰-۳-۲-۱۴ (قرارداد این ماژول: Pu > 0 فشاری، Pu < 0 کششی!)
    pu_design_kN: float = 0.0
    pu_tension_kN: float = 0.0
    mux_design_kNm: float = 0.0
    muy_design_kNm: float = 0.0
    meq_design_kNm: float = 0.0
    beta_biaxial: float = 1.0
    vx_design_kN: float = 0.0
    vy_design_kN: float = 0.0
    veq_design_kN: float = 0.0
    brace_horiz_kN: float = 0.0
    governing_combo: str = ""
    demand_source: str = ""
    is_demand_critical_weld: bool = True

    # هندسه ورق کف‌ستون و مقاومت اتکایی بتن
    B_mm: float = 0.0
    D_mm: float = 0.0
    tp_unstiffened_req_mm: float = 0.0
    tp_mm: float = 0.0
    grout_mm: float = 50.0
    grout_fc_min_mpa: float = 50.0
    air_vent_hole_mm: float = 0.0

    A1_mm2: float = 0.0
    A2_mm2: float = 0.0
    Fp_mpa: float = 0.0
    phi_Fp_mpa: float = 0.0

    # خروجی تحلیل تعادل اتکا
    regime: str = ""                        # PURE_AXIAL | SMALL_ECC | LARGE_ECC | PURE_MOMENT | TENSION_SMALL_ECC | TENSION_LARGE_ECC
    e_mm: float = 0.0
    e_kern_mm: float = 0.0
    e_crit_mm: float = 0.0
    e_over_mm: float = 0.0
    Y_mm: float = 0.0
    fup_mpa: float = 0.0
    Tu_kN: float = 0.0
    m_mm: float = 0.0
    n_mm: float = 0.0
    lambda_n_prime_mm: float = 0.0

    # میل‌مهارها (Anchor Rods)
    anchor_grade: str = "CK45"
    anchor_fu_mpa: float = 600.0
    n_anchors_total: int = 4
    n_anchors_tension: int = 2
    anchor_layout_pattern: str = "TWO_SIDED"
    is_biaxial: bool = False
    axis_y_Y_mm: float = 0.0
    axis_y_fup_mpa: float = 0.0
    axis_y_Tu_kN: float = 0.0
    is_custom_override: bool = False
    anchor_coords_mm: List[List[float]] = field(default_factory=list)
    n_rows_along_B: int = 2
    n_cols_along_D: int = 2
    anchor_diam_calc_mm: float = 20.0
    anchor_diam_draw_mm: float = 20.0       # برای میلگرد آجدار یک سایز بزرگ‌تر از قطر محاسباتی (شکل ۱۷-۲)
    hole_diam_mm: float = 26.0              # db + 6 mm
    edge_dist_mm: float = 60.0
    f_lever_mm: float = 0.0
    anchor_fuv_mpa: float = 0.0
    anchor_fta_mpa: float = 0.0
    anchor_ftb_mpa: float = 0.0
    anchor_fut_mpa: float = 0.0
    anchor_dcr_v: float = 0.0
    anchor_dcr_t: float = 0.0
    anchor_embed_mm: float = 600.0
    anchor_end_type: str = "HOOK_90"        # "HOOK_90" | "HEADED_PLATE" | "HEADED_PLATE_STIFFENED"
    anchor_end_plate_mm: str = ""
    confinement_ties_spec: str = ""

    # کلید برشی (Shear Key)
    has_shear_key: bool = False
    shear_key_profile: str = ""
    shear_key_length_mm: float = 0.0
    shear_key_dcr_bearing: float = 0.0
    shear_key_dcr_shear: float = 0.0
    shear_key_dcr_flexure: float = 0.0

    # سخت‌کننده‌ها (لچکی‌ها) و تئوری خطوط تسلیم
    has_stiffeners: bool = False
    stiffener_layout: str = "NONE"          # "NONE" | "FLANGE_WEB_EXT" | "PERIMETER_BOX"
    stiffener_count_critical: int = 0
    stiffener_count_total: int = 0
    stiffener_height_mm: float = 0.0
    stiffener_thk_mm: float = 0.0
    stiffener_panel_mu_max: float = 0.0     # kN·mm/mm
    stiffener_dcr_plate: float = 0.0
    stiffener_dcr_shear: float = 0.0
    stiffener_dcr_flexure: float = 0.0
    stiffener_dcr_shearflow: float = 0.0
    weld_stiff_to_col_mm: float = 0.0
    weld_stiff_to_plate_mm: float = 0.0
    weld_col_to_plate_spec: str = ""

    # جمع‌بندی کنترل‌ها
    weight_steel_kg: float = 0.0
    governing_check: str = ""
    max_dcr: float = 0.0
    is_ok: bool = True
    checks: List[CheckItem] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["checks"] = [c.to_dict() for c in self.checks]
        return d


# ==============================================================================
# ۱. مقاومت اتکایی تکیه‌گاه بتنی (روابط ۱۷-۱ و شکل ۱۷-۱۲)
# ==============================================================================
def compute_concrete_bearing_capacity(
    B_mm: float,
    D_mm: float,
    fc_mpa: float,
    pedestal_h_mm: float,
    location: str = "CENTER",
    c_mm: float = 500.0,
) -> Tuple[float, float, float, float]:
    """
    محاسبه A1، A2، Fp و φc·Fp (برحسب mm² و MPa) مطابق بند ۱۰-۲-۹-۸ مبحث دهم و شکل ۱۷-۱۲ اصغری.
    برگشت: (A1_mm2, A2_mm2, Fp_mpa, phi_Fp_mpa)
    """
    A1 = max(1.0, B_mm * D_mm)
    loc = str(location or "CENTER").upper()
    h = max(100.0, float(pedestal_h_mm))
    c = max(0.0, float(c_mm))

    if loc == "CORNER" or c <= 1.0:
        A2 = A1
    else:
        ext = min(c, 2.0 * h)
        if loc == "EDGE":
            # یک یا دو لبه نزدیک لبه پی؛ گسترش هرم ناقص متشابه محدود به کوچک‌ترین فاصله c
            A2 = (B_mm + 2.0 * ext) * (D_mm + 2.0 * ext)
        else:
            # میانی پی گسترده: گسترش 2h در هر چهار طرف (یا محدود به c اگر کوچکتر باشد)
            ext_c = 2.0 * h if c <= 0.0 else min(c, 2.0 * h)
            A2 = (B_mm + 2.0 * ext_c) * (D_mm + 2.0 * ext_c)

    ratio_sqrt = math.sqrt(max(1.0, A2 / A1))
    Fp = min(1.7 * fc_mpa, 0.85 * fc_mpa * ratio_sqrt)
    phi_Fp = 0.65 * Fp
    return A1, A2, Fp, phi_Fp


# ==============================================================================
# ۲. محاسبه طول معادل طره ورق بدون لچکی (مقاطع H، BOX/CFT، DOUBLE_I و CRS)
# ==============================================================================
def compute_cantilever_arms_mm(
    B_mm: float,
    D_mm: float,
    col_d_mm: float,
    col_bf_mm: float,
    col_tf_mm: float,
    col_tw_mm: float,
    shape_family: str,
    Pu_kN: float,
    Y_mm: float,
    Fp_mpa: float,
    include_interior_panel: bool = True,
) -> Tuple[float, float, float]:
    """
    تعیین (m, n, interior_arm) برحسب mm مطابق اشکال ۱۷-۱۴، ۱۷-۱۵، ۱۷-۱۶ و ۱۷-۱۷ کتاب اصغری.
    """
    fam = str(shape_family or "I").upper()
    if fam in ("BOX", "CFT", "HSS"):
        m = max(10.0, 0.5 * (B_mm - col_d_mm))
        n = max(10.0, 0.5 * (D_mm - col_bf_mm))
        if not include_interior_panel:
            return m, n, 0.0
        di_raw = max(20.0, col_d_mm - 2.0 * col_tf_mm)
        bi_raw = max(20.0, col_bf_mm - 2.0 * col_tw_mm)
        bi = min(di_raw, bi_raw)
        di = max(di_raw, bi_raw)
        l_prime = bi * math.sqrt(max(0.0, (3.0 - 2.0 * (bi / max(1.0, di))) / 12.0))
        return m, n, l_prime

    # مقاطع I / H / CRS / DOUBLE_I (بخش ۱-۶-۱۷)
    m = max(10.0, 0.5 * (B_mm - 0.95 * col_d_mm))
    n = max(10.0, 0.5 * (D_mm - 0.80 * col_bf_mm))
    if not include_interior_panel or Pu_kN <= 1e-3:
        return m, n, 0.0

    # مساحت مؤثر اتکا برای محاسبه Pp (تذکر صفحه ۵۰۷: در حالت با خروج از مرکزیت A_eff = Y * D)
    A_eff = max(1.0, min(B_mm, max(10.0, Y_mm)) * D_mm)
    phi_Pp_kN = 0.65 * Fp_mpa * A_eff * 1e-3
    X = (4.0 * col_d_mm * col_bf_mm / max(1.0, (col_d_mm + col_bf_mm) ** 2)) * (Pu_kN / max(1e-3, phi_Pp_kN))
    X = max(0.0, min(1.0, X))
    lam = min(1.0, (2.0 * math.sqrt(X)) / max(1e-6, 1.0 + math.sqrt(max(0.0, 1.0 - X))))
    lam_n_prime = lam * (math.sqrt(max(1.0, col_d_mm * col_bf_mm)) / 4.0)
    return m, n, lam_n_prime


# ==============================================================================
# ۳. حل تعادل استاتیکی کف‌ستون (هر دو روش یکنواخت و مثلثی + فشار / کشش / لنگر خالص)
# ==============================================================================


def compute_anchor_coords_mm(
    B_mm: float, D_mm: float, edge_mm: float, n_total: int, pattern: str = "TWO_SIDED"
) -> Tuple[List[List[float]], int, int, int]:
    """تولید مختصات دقیق ۲بعدی (x, y) میل‌مهارها و بازگشت (coords, n_tension_effective, n_rows_B, n_cols_D)."""
    pat = str(pattern or "TWO_SIDED").upper()
    n_req = max(4, int(n_total))
    if pat == "PERIMETER_4" and n_req >= 8:
        # الگوی ۴طرفه پیرامونی متقارن (دقیقاً مطابق شکل‌های 12Ø28، 12Ø32 و 8Ø25 مثال ۱۷-۱۲ کتاب اصغری)
        # k = تعداد میل‌مهار روی هر ضلع: 3->8, 4->12, 5->16, 6->20, 7->24, 8->28, 9->32
        k = max(3, int(round(n_req / 4.0)) + 1)
        xs = [(-0.5 * B_mm + edge_mm) + i * (B_mm - 2.0 * edge_mm) / (k - 1) for i in range(k)]
        ys = [(-0.5 * D_mm + edge_mm) + j * (D_mm - 2.0 * edge_mm) / (k - 1) for j in range(k)]
        coords: List[List[float]] = []
        for i, x in enumerate(xs):
            for j, y in enumerate(ys):
                if 0 < i < k - 1 and 0 < j < k - 1:
                    continue
                coords.append([round(x, 1), round(y, 1)])
        # در خمش پیرامونی، علاوه بر ردیف دورترین (k عدد)، میل‌مهارهای جانبی ردیف کششی نیز سهم خطی دارند (شکل ۱۷-۴۳ اصغری)
        # برای محافظه‌کاری آیین‌نامه‌ای: n_t_eff = k + 0.5 * (k - 2) (به‌جای چشم‌پوشی کامل از ردیف‌های میانی)
        n_t_eff = max(k, int(round(k + 0.5 * max(0, k - 2))))
        return coords, n_t_eff, k, k
    # الگوی ۲طرفه کلاسیک (۲ ردیف در لبه‌های چپ و راست، یا ۳ ردیف برای n>=12)
    if n_req <= 10:
        nr = 2
        nc = max(2, int(math.ceil(n_req / 2.0)))
        n_t_eff = nc
    else:
        nr = 3
        nc = max(4, int(math.ceil((n_req - 2) / 2.0)))
        n_t_eff = nc
    xs = [(-0.5 * B_mm + edge_mm) + i * (B_mm - 2.0 * edge_mm) / max(1, nr - 1) for i in range(nr)]
    ys = [(-0.5 * D_mm + edge_mm) + j * (D_mm - 2.0 * edge_mm) / max(1, nc - 1) for j in range(nc)]
    coords = []
    for i, x in enumerate(xs):
        for j, y in enumerate(ys):
            if nr == 3 and i == 1 and 0 < j < nc - 1:
                continue
            coords.append([round(x, 1), round(y, 1)])
    return coords, n_t_eff, nr, nc


def solve_base_plate_equilibrium(
    Pu_kN: float,
    Mu_kNm: float,
    B_mm: float,
    D_mm: float,
    f_mm: float,
    phi_Fp_mpa: float,
    method: str = "UNIFORM",
) -> Dict[str, Any]:
    """
    حل کامل معادلات تعادل استاتیکی کف‌ستون (LRFD):
      • Pu_kN > 0 : فشاری  |  Pu_kN < 0 : کششی  |  |Pu_kN| < 1e-3 : لنگر خمشی خالص
      • method: 'UNIFORM' (بخش ۱۷-۶) یا 'TRIANGULAR' (بخش ۱۷-۷)
    برگشت دیکشنری شامل: feasible, regime, e_mm, e_kern_mm, e_crit_mm, e_over_mm, Y_mm, fup_mpa, Tu_kN
    """
    Mu_abs = abs(float(Mu_kNm))
    Pu_N = float(Pu_kN) * 1000.0
    Mu_Nmm = Mu_abs * 1e6
    fp_max = max(0.1, float(phi_Fp_mpa))
    e_kern = B_mm / 6.0
    meth = str(method or "UNIFORM").upper()

    # حالت A: لنگر خمشی خالص (بخش ۱۷-۶-۵، مثال ۱۷-۱۱)
    if abs(Pu_kN) < 1.0 and Mu_abs > 1e-3:
        if meth == "TRIANGULAR":
            M_over_Nmm = (1.0 / 3.0) * D_mm * fp_max * ((f_mm + 0.5 * B_mm) ** 2)
            disc = 9.0 * ((f_mm + 0.5 * B_mm) ** 2) - (24.0 * Mu_Nmm) / (D_mm * fp_max)
            if Mu_Nmm > M_over_Nmm + 1e-3 or disc < 0.0:
                return {"feasible": False, "regime": "PURE_MOMENT", "e_mm": 9999.0, "e_kern_mm": e_kern, "e_crit_mm": 0.0, "e_over_mm": M_over_Nmm * 1e-6, "Y_mm": 0.0, "fup_mpa": fp_max, "Tu_kN": 0.0}
            Y = 1.5 * (f_mm + 0.5 * B_mm) - 0.5 * math.sqrt(max(0.0, disc))
            Tu_kN = 0.5 * Y * D_mm * fp_max * 1e-3
        else:
            M_over_Nmm = 0.5 * D_mm * fp_max * ((f_mm + 0.5 * B_mm) ** 2)
            disc = ((f_mm + 0.5 * B_mm) ** 2) - (2.0 * Mu_Nmm) / (D_mm * fp_max)
            if Mu_Nmm > M_over_Nmm + 1e-3 or disc < 0.0:
                return {"feasible": False, "regime": "PURE_MOMENT", "e_mm": 9999.0, "e_kern_mm": e_kern, "e_crit_mm": 0.0, "e_over_mm": M_over_Nmm * 1e-6, "Y_mm": 0.0, "fup_mpa": fp_max, "Tu_kN": 0.0}
            Y = (f_mm + 0.5 * B_mm) - math.sqrt(max(0.0, disc))
            Tu_kN = Y * D_mm * fp_max * 1e-3
        return {
            "feasible": True, "regime": "PURE_MOMENT", "e_mm": 9999.0,
            "e_kern_mm": e_kern, "e_crit_mm": 0.0, "e_over_mm": M_over_Nmm * 1e-6,
            "Y_mm": Y, "fup_mpa": fp_max, "Tu_kN": Tu_kN,
        }

    # حالت B: بار محوری کششی (Pu < 0) — بخش ۱۷-۶-۴، مثال ۱۷-۱۰
    if Pu_kN < -1.0:
        Pt_N = abs(Pu_N)
        e = Mu_Nmm / Pt_N
        if e <= f_mm + 1e-6:
            # حالت اول (شکل ۱۷-۳۸): هر دو سمت میل‌مهار کششی هستند، هیچ فشاری روی بتن نیست
            Tu_kN = ((e + f_mm) / max(1.0, 2.0 * f_mm)) * (Pt_N * 1e-3)
            return {
                "feasible": True, "regime": "TENSION_SMALL_ECC", "e_mm": e,
                "e_kern_mm": e_kern, "e_crit_mm": 0.0, "e_over_mm": f_mm,
                "Y_mm": 0.0, "fup_mpa": 0.0, "Tu_kN": Tu_kN,
            }
        # حالت دوم (e > f): پشتیبانی از هر دو روش یکنواخت (شکل ۱۷-۳۷) و مثلثی (شکل ۱۷-۵۳)
        if meth == "TRIANGULAR":
            # شکل ۱۷-۵۳: بار محوری کششی + خروج از مرکزیت با توزیع مثلثی
            e_over = (D_mm * fp_max * ((f_mm + 0.5 * B_mm) ** 2)) / (3.0 * Pt_N) + f_mm
            disc = 9.0 * ((f_mm + 0.5 * B_mm) ** 2) - (24.0 * Pt_N * (e - f_mm)) / (D_mm * fp_max)
            if e > e_over + 1e-6 or disc < ((f_mm + 0.5 * B_mm) ** 2) - 1e-3:
                return {"feasible": False, "regime": "TENSION_LARGE_ECC", "e_mm": e, "e_kern_mm": e_kern, "e_crit_mm": 0.0, "e_over_mm": e_over, "Y_mm": 0.0, "fup_mpa": fp_max, "Tu_kN": 0.0}
            Y = 1.5 * (f_mm + 0.5 * B_mm) - 0.5 * math.sqrt(max(0.0, disc))
            Tu_kN = (0.5 * Y * D_mm * fp_max + Pt_N) * 1e-3
        else:
            e_over = (D_mm * fp_max * ((f_mm + 0.5 * B_mm) ** 2)) / (2.0 * Pt_N) + f_mm
            disc = ((f_mm + 0.5 * B_mm) ** 2) - (2.0 * Pt_N * (e - f_mm)) / (D_mm * fp_max)
            if e > e_over + 1e-6 or disc < 0.0:
                return {"feasible": False, "regime": "TENSION_LARGE_ECC", "e_mm": e, "e_kern_mm": e_kern, "e_crit_mm": 0.0, "e_over_mm": e_over, "Y_mm": 0.0, "fup_mpa": fp_max, "Tu_kN": 0.0}
            Y = (f_mm + 0.5 * B_mm) - math.sqrt(max(0.0, disc))
            Tu_kN = (Y * D_mm * fp_max + Pt_N) * 1e-3
        return {
            "feasible": True, "regime": "TENSION_LARGE_ECC", "e_mm": e,
            "e_kern_mm": e_kern, "e_crit_mm": 0.0, "e_over_mm": e_over,
            "Y_mm": Y, "fup_mpa": fp_max, "Tu_kN": Tu_kN,
        }

    # حالت C: محوری فشاری خالص (e ≈ 0) — بخش ۱۷-۶-۱
    if Pu_kN <= 1e-3:
        return {"feasible": True, "regime": "PURE_AXIAL", "e_mm": 0.0, "e_kern_mm": e_kern, "e_crit_mm": 0.5 * B_mm, "e_over_mm": 9999.0, "Y_mm": B_mm, "fup_mpa": 0.0, "Tu_kN": 0.0}

    e = Mu_Nmm / Pu_N
    if e < 1.0:
        fup = Pu_N / (B_mm * D_mm)
        return {
            "feasible": fup <= fp_max + 1e-6, "regime": "PURE_AXIAL", "e_mm": e,
            "e_kern_mm": e_kern, "e_crit_mm": 0.5 * B_mm - Pu_N / (2.0 * D_mm * fp_max),
            "e_over_mm": 9999.0, "Y_mm": B_mm, "fup_mpa": fup, "Tu_kN": 0.0,
        }

    # حالت D: محوری فشاری + لنگر به روش توزیع مثلثی (ضمیمه B — بخش ۱۷-۷)
    if meth == "TRIANGULAR":
        e_crit = 0.5 * B_mm - Pu_N / (3.0 * D_mm * fp_max)
        if e <= e_kern + 1e-6:
            fup = (Pu_N / (B_mm * D_mm)) * (1.0 + 6.0 * e / B_mm)
            return {
                "feasible": fup <= fp_max + 1e-6, "regime": "SMALL_ECC", "e_mm": e,
                "e_kern_mm": e_kern, "e_crit_mm": e_crit, "e_over_mm": 9999.0,
                "Y_mm": B_mm, "fup_mpa": fup, "Tu_kN": 0.0,
            }
        if e <= e_crit + 1e-6:
            Y = max(1.0, 1.5 * B_mm - 3.0 * e)
            fup = (2.0 * Pu_N) / (D_mm * Y)
            return {
                "feasible": fup <= fp_max + 1e-6, "regime": "SMALL_ECC", "e_mm": e,
                "e_kern_mm": e_kern, "e_crit_mm": e_crit, "e_over_mm": 9999.0,
                "Y_mm": Y, "fup_mpa": fup, "Tu_kN": 0.0,
            }
        # خروج از مرکزیت بزرگ در روش مثلثی (روابط ۱۷-۱۰۲ تا ۱۷-۱۰۸)
        e_over = (D_mm * fp_max * ((f_mm + 0.5 * B_mm) ** 2)) / (3.0 * Pu_N) - f_mm
        disc = 9.0 * ((f_mm + 0.5 * B_mm) ** 2) - (24.0 * (f_mm + e) * Pu_N) / (D_mm * fp_max)
        if e > e_over + 1e-6 or disc < ((f_mm + 0.5 * B_mm) ** 2) - 1e-3:
            return {"feasible": False, "regime": "LARGE_ECC", "e_mm": e, "e_kern_mm": e_kern, "e_crit_mm": e_crit, "e_over_mm": e_over, "Y_mm": 0.0, "fup_mpa": fp_max, "Tu_kN": 0.0}
        Y = 1.5 * (f_mm + 0.5 * B_mm) - 0.5 * math.sqrt(max(0.0, disc))
        Tu_kN = max(0.0, (0.5 * Y * D_mm * fp_max - Pu_N) * 1e-3)
        return {
            "feasible": True, "regime": "LARGE_ECC", "e_mm": e,
            "e_kern_mm": e_kern, "e_crit_mm": e_crit, "e_over_mm": e_over,
            "Y_mm": Y, "fup_mpa": fp_max, "Tu_kN": Tu_kN,
        }

    # حالت E: محوری فشاری + لنگر به روش توزیع یکنواخت (اصلی AISC DG1 — بخش ۱۷-۶)
    e_crit = 0.5 * B_mm - Pu_N / (2.0 * D_mm * fp_max)
    if e_crit < 0.0:
        # حتی در e=0 نیز تنش از φFp بیشتر است!
        return {"feasible": False, "regime": "LARGE_ECC", "e_mm": e, "e_kern_mm": e_kern, "e_crit_mm": e_crit, "e_over_mm": 0.0, "Y_mm": 0.0, "fup_mpa": fp_max, "Tu_kN": 0.0}

    if e <= e_crit + 1e-6:
        Y = max(1.0, B_mm - 2.0 * e)
        fup = Pu_N / (Y * D_mm)
        return {
            "feasible": fup <= fp_max + 1e-6, "regime": "SMALL_ECC", "e_mm": e,
            "e_kern_mm": e_kern, "e_crit_mm": e_crit, "e_over_mm": 9999.0,
            "Y_mm": Y, "fup_mpa": fup, "Tu_kN": 0.0,
        }

    # خروج از مرکزیت فوق‌بحرانی (e > e_crit، روابط ۱۷-۱۵ تا ۱۷-۲۰)
    e_over = (D_mm * fp_max * ((f_mm + 0.5 * B_mm) ** 2)) / (2.0 * Pu_N) - f_mm
    disc = ((f_mm + 0.5 * B_mm) ** 2) - (2.0 * Pu_N * (f_mm + e)) / (D_mm * fp_max)
    if e > e_over + 1e-6 or disc < 0.0:
        return {"feasible": False, "regime": "LARGE_ECC", "e_mm": e, "e_kern_mm": e_kern, "e_crit_mm": e_crit, "e_over_mm": e_over, "Y_mm": 0.0, "fup_mpa": fp_max, "Tu_kN": 0.0}
    Y = (f_mm + 0.5 * B_mm) - math.sqrt(max(0.0, disc))
    Tu_kN = max(0.0, (Y * D_mm * fp_max - Pu_N) * 1e-3)
    return {
        "feasible": True, "regime": "LARGE_ECC", "e_mm": e,
        "e_kern_mm": e_kern, "e_crit_mm": e_crit, "e_over_mm": e_over,
        "Y_mm": Y, "fup_mpa": fp_max, "Tu_kN": Tu_kN,
    }


# ==============================================================================
# ۴. محاسبه ضخامت ورق کف‌ستون بدون سخت‌کننده (LRFD — یکنواخت و مثلثی)
# ==============================================================================
def compute_unstiffened_plate_thickness_mm(
    eq: Dict[str, Any],
    Pu_kN: float,
    B_mm: float,
    D_mm: float,
    f_mm: float,
    col_d_mm: float,
    col_bf_mm: float,
    col_tf_mm: float,
    col_tw_mm: float,
    shape_family: str,
    Fp_mpa: float,
    fy_plate_mpa: float,
    method: str = "UNIFORM",
) -> Tuple[float, float, float, float]:
    """
    محاسبه ضخامت موردنیاز ورق کف‌ستون بدون سخت‌کننده (mm) به همراه (m, n, interior_arm).
    دقیقاً مطابق روابط بخش‌های ۱۷-۶ و ۱۷-۷ و مثال‌های ۱۷-۴ تا ۱۷-۱۵.
    """
    regime = eq["regime"]
    Y = float(eq["Y_mm"])
    fup = float(eq["fup_mpa"])
    Tu_kN = float(eq["Tu_kN"])
    meth = str(method or "UNIFORM").upper()
    phi_b = 0.90

    # اگر سطح اتکا حداقل نصف فاصله بین دو بال را بپوشاند، ناحیه داخلی (λn' یا l') کنترل می‌شود (تذکر صفحه ۵۱۴)
    covers_web = (regime == "PURE_AXIAL") or (Y >= 0.5 * B_mm)
    m, n, int_arm = compute_cantilever_arms_mm(
        B_mm, D_mm, col_d_mm, col_bf_mm, col_tf_mm, col_tw_mm,
        shape_family, max(0.0, Pu_kN), Y, Fp_mpa, include_interior_panel=covers_web,
    )

    # لنگر در واحد عرض (N·mm/mm) در ناحیه فشاری
    mu_comp_per_mm = 0.0
    if Y > 1e-3 and fup > 1e-6:
        if meth == "TRIANGULAR" and regime != "PURE_AXIAL":
            # ۱) در امتداد طره m: توزیع ذوزنقه‌ای/مثلثی روی m (مثال ۱۷-۱۳، ۱۷-۱۴، ۱۷-۱۵)
            if Y >= m:
                f_at_m = fup * (Y - m) / max(1.0, Y)
                mu_m = f_at_m * (m ** 2) / 2.0 + 0.5 * (fup - f_at_m) * m * (2.0 / 3.0) * m
            else:
                mu_m = 0.5 * fup * Y * (m - Y / 3.0)
            # ۲) در امتداد طره n: نصف تنش حداکثر به‌طور یکنواخت (تذکر صفحه ۵۹۴ و ۶۰۳ و ۶۱۱)
            f_n = (Pu_kN * 1000.0 / (B_mm * D_mm)) if (eq["e_mm"] <= eq["e_kern_mm"] + 1e-6 and Pu_kN > 0) else (0.5 * fup)
            mu_n = 0.5 * f_n * (n ** 2)
            mu_comp_per_mm = max(mu_m, mu_n)
        else:
            # روش توزیع یکنواخت (بخش ۱۷-۶)
            if Y >= m:
                l_eff = max(m, n, int_arm)
                mu_comp_per_mm = 0.5 * fup * (l_eff ** 2)
            else:
                # Y < m (مثال ۱۷-۱۰، ۱۷-۱۱، ۱۷-۱۲):
                mu_m = fup * Y * (m - 0.5 * Y)
                # در امتداد n وقتی Y خیلی کوچک است (مثال ۱۷-۹)، روی طول Y اتکا وجود دارد
                mu_n = 0.5 * fup * (n ** 2) if Y >= 0.4 * m else (0.5 * fup * (n ** 2) * (Y / max(1.0, m)))
                mu_comp_per_mm = max(mu_m, mu_n)

    # لنگر در واحد عرض در ناحیه کششی (صفحه ۵۲۲، مثال ۱۷-۱۰ و ۱۷-۱۱)
    mu_tens_per_mm = 0.0
    if Tu_kN > 1e-3:
        x_lever = max(15.0, f_mm - 0.5 * col_d_mm + 0.5 * col_tf_mm)
        mu_tens_per_mm = (Tu_kN * 1000.0 * x_lever) / max(1.0, D_mm)

    mu_gov = max(mu_comp_per_mm, mu_tens_per_mm)
    tp_req = math.sqrt(max(0.0, (4.0 * mu_gov) / max(1.0, phi_b * fy_plate_mpa)))
    return tp_req, m, n, int_arm


# ==============================================================================
# ۵. کنترل اندرکنش برش، کشش و خمش موضعی میل‌مهارها (Fisher & Kloiber — شکل ۱۷-۲۰)
# ==============================================================================
def check_anchor_rods_interaction(
    Tu_kN: float,
    Vu_kN: float,
    n_total: int,
    n_tension: int,
    d_b_mm: float,
    fu_mpa: float,
    tp_mm: float,
    t_washer_mm: float = 0.0,
    has_shear_key: bool = False,
) -> Dict[str, float]:
    """
    کنترل دقیق میل‌مهارها مطابق روابط ۱۷-۸ تا ۱۷-۱۱ و ۱۷-۳۰ تا ۱۷-۳۵ کتاب اصغری (فقط LRFD).
    در صورت وجود کلید برشی (has_shear_key=True)، سهم برش و خمش موضعی میل‌مهارها صفر می‌شود (مثال ۱۷-۱۱).
    """
    phi = 0.75
    Abi = 0.25 * math.pi * (d_b_mm ** 2)
    Zb = (d_b_mm ** 3) / 6.0
    Fnv = 0.45 * fu_mpa
    Fnt = 0.75 * fu_mpa

    v_eff_N = 0.0 if has_shear_key else (abs(Vu_kN) * 1000.0)
    fuv = v_eff_N / max(1.0, n_total * Abi)
    m_local_Nmm = (v_eff_N / max(1, n_total)) * 0.5 * (tp_mm + t_washer_mm)
    ftb = m_local_Nmm / max(1.0, Zb)
    fta = (max(0.0, Tu_kN) * 1000.0) / max(1.0, n_tension * Abi)
    fut = fta + ftb

    Fnv_p = min(Fnv, Fnv * (1.3 - fut / max(1e-3, phi * Fnt)))
    Fnt_p = min(Fnt, Fnt * (1.3 - fuv / max(1e-3, phi * Fnv)))
    Fnv_p = max(1.0, Fnv_p)
    Fnt_p = max(1.0, Fnt_p)

    # نکته کلیدی صفحه ۵۰۲ و ۵۲۴: اگر حداقل یکی <= 0.3 باشد (یعنی F'nv >= Fnv یا F'nt >= Fnt)، اندرکنش لازم نیست!
    need_inter = (fuv / (phi * Fnv) > 0.30 + 1e-6) and (fut / (phi * Fnt) > 0.30 + 1e-6)
    if need_inter:
        dcr_v = fuv / (phi * Fnv_p)
        dcr_t = fut / (phi * Fnt_p)
    else:
        dcr_v = fuv / (phi * Fnv)
        dcr_t = fut / (phi * Fnt)

    return {
        "fuv_mpa": fuv, "fta_mpa": fta, "ftb_mpa": ftb, "fut_mpa": fut,
        "Fnv_mpa": Fnv, "Fnt_mpa": Fnt, "Fnv_p_mpa": Fnv_p, "Fnt_p_mpa": Fnt_p,
        "dcr_v": dcr_v, "dcr_t": dcr_t, "max_dcr": max(dcr_v, dcr_t),
    }


# ==============================================================================
# ۶. طراحی خودکار کلید برشی (گام ۹، شکل‌های ۱۷-۲۵ و ۱۷-۲۶، مثال ۱۷-۱۱)
# ==============================================================================
def design_shear_key(
    Vu_kN: float,
    fc_mpa: float,
    fy_mpa: float,
    grout_mm: float,
    pedestal_h_mm: float,
    override_profile: str = "",
    override_length_mm: float = 0.0,
    max_plate_width_mm: float = 1200.0,
) -> Dict[str, Any]:
    """انتخاب اقتصادی‌ترین مقطع I برای کلید برشی و طول دفن مناسب l (حداقل 180mm تا 0.55*h_pedestal)."""
    Vu = abs(float(Vu_kN))
    G = max(40.0, float(grout_mm))
    max_l = min(850.0, max(200.0, 0.75 * pedestal_h_mm))
    best = None

    if override_profile:
        ov_u = override_profile.strip().upper()
        hit = next((x for x in SHEAR_KEY_PROFILES if x[0].upper() == ov_u), None)
        if hit is None:
            hit = (override_profile.strip(), 500.0, 400.0, 35.0, 35.0, 12_000_000.0)
        prof_name, d_mm, bf_mm, tw_mm, tf_mm, zx_mm3 = hit
        fy_sk = 355.0 if ("ST52" in prof_name.upper() or "CROSS" in prof_name.upper() or "BUILTUP" in prof_name.upper() or "BOX" in prof_name.upper()) else fy_mpa
        l_mm = max(160.0, float(override_length_mm or 240.0))
        Al = 2.0 * bf_mm * max(20.0, l_mm - G)
        dcr_bear = Vu / max(1e-3, 0.65 * 1.2 * fc_mpa * Al * 1e-3)
        dcr_v = Vu / max(1e-3, 0.6 * fy_sk * d_mm * tw_mm * 1e-3)
        dcr_b = (0.5 * Vu * (l_mm + G) * 1e-3) / max(1e-3, 0.90 * zx_mm3 * fy_sk * 1e-6)
        return {
            "ok": (dcr_bear <= 1.0 + 1e-6 and dcr_v <= 1.0 + 1e-6 and dcr_b <= 1.0 + 1e-6),
            "profile": prof_name, "length_mm": l_mm,
            "d_mm": d_mm, "bf_mm": bf_mm, "tw_mm": tw_mm, "tf_mm": tf_mm,
            "dcr_bearing": dcr_bear, "dcr_shear": dcr_v, "dcr_flexure": dcr_b,
        }

    for prof_name, d_mm, bf_mm, tw_mm, tf_mm, zx_mm3 in SHEAR_KEY_PROFILES:
        # کنترل برش جان کلید برشی (صفحه ۵۶۸: φv = 1.0 برای پروفیل I در امتداد جان)
        fy_sk = 355.0 if ("ST52" in prof_name or "CROSS" in prof_name or "BUILTUP" in prof_name) else fy_mpa
        Vn_kN = 0.6 * fy_sk * d_mm * tw_mm * 1e-3
        dcr_v = Vu / max(1e-3, 1.0 * Vn_kN)
        if dcr_v > 1.0 + 1e-6:
            continue
        # انتخاب کمترین طول l (مضرب 20mm از 200 تا max_l) که هم اتکا و هم خمش را پاس کند
        for l_mm in range(200, int(max_l) + 1, 20):
            Al = 2.0 * bf_mm * max(20.0, l_mm - G)
            Rn_bear_kN = 1.2 * fc_mpa * Al * 1e-3
            dcr_bear = Vu / max(1e-3, 0.65 * Rn_bear_kN)
            Mush_kNm = 0.5 * Vu * (l_mm + G) * 1e-3
            Mn_kNm = zx_mm3 * fy_sk * 1e-6
            dcr_b = Mush_kNm / max(1e-3, 0.90 * Mn_kNm)
            if dcr_bear <= 1.0 + 1e-6 and dcr_b <= 1.0 + 1e-6:
                return {
                    "ok": True, "profile": prof_name, "length_mm": float(l_mm),
                    "d_mm": d_mm, "bf_mm": bf_mm, "tw_mm": tw_mm, "tf_mm": tf_mm,
                    "dcr_bearing": dcr_bear, "dcr_shear": dcr_v, "dcr_flexure": dcr_b,
                }
            best = {
                "ok": False, "profile": prof_name, "length_mm": float(l_mm),
                "d_mm": d_mm, "bf_mm": bf_mm, "tw_mm": tw_mm, "tf_mm": tf_mm,
                "dcr_bearing": dcr_bear, "dcr_shear": dcr_v, "dcr_flexure": dcr_b,
            }

    # طراحی خودکار کلید برشی پارامتریک ساخته‌شده از ورق ST52 (تک یا دوبل جعبه‌ای) برای برش‌های سنگین
    fy_sk = 355.0
    l_max_eff = max(400.0, min(1100.0, pedestal_h_mm - 120.0))
    l_mm = float(int(l_max_eff // 20) * 20)
    # عرض اتکایی موردنیاز بتن: 2 * bf_eff * (l - G) >= Vu / (0.65 * 1.2 * fc)
    bf_req = (Vu * 1000.0) / max(1.0, 0.65 * 1.2 * fc_mpa * 2.0 * max(100.0, l_mm - G))
    bf_eff = float(int(math.ceil(max(450.0, bf_req) / 50.0) * 50))
    d_eff = float(int(math.ceil(max(500.0, min(max_plate_width_mm * 0.85, bf_eff)) / 50.0) * 50))
    tw_req = (Vu * 1000.0) / max(1.0, 0.6 * fy_sk * d_eff)
    # اگر تک‌جان > 60mm شد، به‌صورت جعبه‌ای چندجانه (2 یا 3 یا 4 جان) اجرا می‌شود
    n_webs = max(2, int(math.ceil(tw_req / 50.0)))
    t_each = float(int(math.ceil((tw_req / n_webs) / 5.0) * 5))
    t_each = max(20.0, min(60.0, t_each))
    tw_tot = n_webs * t_each
    # کنترل خمش کلید برشی و افزایش طول/ضخامت در صورت نیاز
    zx_eff = (tw_tot * (d_eff ** 2)) / 4.0 + 0.5 * bf_eff * t_each * d_eff
    Al = 2.0 * bf_eff * max(50.0, l_mm - G)
    dcr_bear = Vu / max(1e-3, 0.65 * 1.2 * fc_mpa * Al * 1e-3)
    dcr_v = Vu / max(1e-3, 0.6 * fy_sk * d_eff * tw_tot * 1e-3)
    dcr_b = (0.5 * Vu * (l_mm + G) * 1e-3) / max(1e-3, 0.90 * zx_eff * fy_sk * 1e-6)
    prof_p = f"SK-BOX-{n_webs}W-{int(d_eff)}x{int(t_each)}-ST52"
    return {
        "ok": (dcr_bear <= 1.0 + 1e-6 and dcr_v <= 1.0 + 1e-6 and dcr_b <= 1.0 + 1e-6),
        "profile": prof_p, "length_mm": l_mm,
        "d_mm": d_eff, "bf_mm": bf_eff, "tw_mm": tw_tot, "tf_mm": t_each,
        "dcr_bearing": dcr_bear, "dcr_shear": dcr_v, "dcr_flexure": dcr_b,
    }


# ==============================================================================
# ۷. طراحی خودکار سخت‌کننده‌ها (لچکی‌ها) — تئوری خطوط تسلیم + مقطع T + جوش awc/awp
# ==============================================================================
def design_stiffened_base_plate(
    eq: Dict[str, Any],
    B_mm: float,
    D_mm: float,
    col_d_mm: float,
    col_bf_mm: float,
    shape_family: str,
    edge_dist_mm: float,
    n_anchors_tension: int,
    fy_mpa: float,
    fu_mpa: float,
    fue_mpa: float,
    available_plates_mm: Sequence[float],
    target_tp_mm: float = 35.0,
    override_tp_mm: float = 0.0,
    override_ts_mm: float = 0.0,
    override_hs_mm: float = 0.0,
    is_biaxial: bool = False,
) -> Dict[str, Any]:
    """
    طراحی کامل سخت‌کننده‌ها مطابق گام ۱۰ بخش ۱۷-۶ و مثال‌های ۱۷-۹ و ۱۷-۱۲ کتاب اصغری (LRFD):
      • تئوری خطوط تسلیم چشمه‌های (۱) تا (۵) (روابط ۱۷-۳۶ تا ۱۷-۵۲)
      • حداقل ارتفاع سخت‌کننده hs >= b1 / tan(30°)
      • کنترل مقطع مرکب T در برش (φ=1.0)، خمش مثبت و منفی (φ=0.9) و جریان برش افقی (φ=1.0)
      • طراحی جوش سخت‌کننده به ستون (awc) و به ورق کف‌ستون (awp) همراه با کنترل تسلیم و گسیختگی فلز پایه!
    """
    fam = str(shape_family or "I").upper()
    is_box = fam in ("BOX", "CFT", "HSS")
    # PERIMETER_RIM_MULTI: برای ستون‌های عریض (bf >= 550mm) از ۳ یا ۴ تیغه سخت‌کننده استفاده می‌شود
    if is_box:
        ns_crit = 4 if col_bf_mm >= 800.0 else (3 if col_bf_mm >= 550.0 else 2)
        ns_total = 4 + 2 * ns_crit
    else:
        ns_crit = 3
        ns_total = 6

    b1 = max(35.0, 0.5 * (B_mm - col_d_mm))
    b2 = max(20.0, b1 - edge_dist_mm)
    Y = float(eq["Y_mm"])
    fup = float(eq["fup_mpa"])
    Tu_kN = float(eq["Tu_kN"])

    # نیروهای مقطع بحرانی A-A (فشاری) و B-B (کششی) — روابط ۱۷-۵۴ تا ۱۷-۵۷ و مثال ۱۷-۹ (صفحه ۵۴۹)
    if Y <= 1e-3:
        Vus1_kN, Mus1_kNm = 0.0, 0.0
    elif Y < b1:
        Vus1_kN = fup * D_mm * Y * 1e-3
        Mus1_kNm = Vus1_kN * (b1 - 0.5 * Y) * 1e-3
    else:
        Vus1_kN = fup * D_mm * b1 * 1e-3
        Mus1_kNm = 0.5 * fup * D_mm * (b1 ** 2) * 1e-6

    Vus2_kN = Tu_kN
    Mus2_kNm = Tu_kN * b2 * 1e-3
    Vus_kN = max(Vus1_kN, Vus2_kN)
    Mus_kNm = max(Mus1_kNm, Mus2_kNm)

    # ۱) تئوری خطوط تسلیم برای چشمه‌های (۱) و (۲) (فشاری) و (۳) و (۴) (کششی)
    def _panel_yield_mu(ts_mm: float) -> float:
        a1 = max(25.0, 0.5 * (D_mm - col_bf_mm - 2.0 * ts_mm))
        b_p = b1
        # چشمه ۱ (دو لبه مقید — دو لبه آزاد، روابط ۱۷-۳۸ و ۱۷-۳۹)
        a_s, b_l = (a1, b_p) if a1 <= b_p else (b_p, a1)
        if b_l <= 2.0 * a_s:
            k1 = max((3.0 * b_l - a_s) / (6.0 * (3.0 * a_s + b_l)), (b_l ** 2) / (6.0 * (a_s ** 2 + b_l ** 2)))
        else:
            k1 = 0.5
        mu1 = k1 * (a_s ** 2) * fup * 1e-3  # kN·mm/mm

        # چشمه ۲ (سه لبه مقید — با تقسیم عرض بین تیغه‌های سخت‌کننده)
        n_bays = max(1, ns_crit - 1)
        a2 = max(25.0, (col_bf_mm - (ns_crit - 1) * ts_mm) / float(n_bays))
        if is_box:
            # باکس با سخت‌کننده پیرامونی (مثال ۱۷-۱۲ صفحه ۵۸۱ — چشمه چهارطرف مقید رابطه ۱۷-۴۷)
            a_p1, b_p1 = (a1, b_p) if a1 <= b_p else (b_p, a1)
            mu1 = ((3.0 * b_p1 - a_p1) / (24.0 * (b_p1 + a_p1))) * (a_p1 ** 2) * fup * 1e-3
            a_p2, b_p2 = (a2, b_p) if a2 <= b_p else (b_p, a2)
            mu2 = ((3.0 * b_p2 - a_p2) / (24.0 * (b_p2 + a_p2))) * (a_p2 ** 2) * fup * 1e-3
        elif a2 <= 2.0 * b_p:
            mu2 = ((6.0 * b_p - a2) / (48.0 * (2.0 * b_p + a2))) * (a2 ** 2) * fup * 1e-3
        else:
            mu2 = ((3.0 * a2 - 2.0 * b_p) / (6.0 * (a2 + 6.0 * b_p))) * (b_p ** 2) * fup * 1e-3

        # چشمه‌های کششی (۴) و (۵) تحت نیروی متمرکز یک میل‌مهار Ti (روابط ۱۷-۴۸ تا ۱۷-۵۲)
        mu3 = mu4 = 0.0
        if Tu_kN > 1e-3:
            Ti = Tu_kN / max(1, n_anchors_tension)
            d1 = max(15.0, b_p - edge_dist_mm)
            d2 = max(15.0, a1 - edge_dist_mm)
            if d2 > d1 and (a1 - d2) > d1:
                mu3 = 0.5 * Ti
            elif (d1 / d2) <= (b_p / a1):
                xx = (d1 / d2) * a1
                mu3 = Ti / (a1 / d1 + xx / d2)
            else:
                xx = (d2 / d1) * b_p
                mu3 = Ti / (b_p / d2 + xx / d1)
            d2_mid = 0.5 * a2
            if d2_mid > d1:
                mu4 = 0.5 * Ti
            else:
                mu4 = Ti / (a2 / d1 + 2.0 * b_p / max(10.0, d2_mid))
        return max(mu1, mu2, mu3, mu4)

    hs_min = max(150.0, b1 / math.tan(math.radians(30.0)))
    hs_cands = [float(override_hs_mm)] if override_hs_mm > 50.0 else [float(int(math.ceil(hs_min / 25.0) * 25 + 25 * k)) for k in range(22)]
    ts_cands = [float(override_ts_mm)] if override_ts_mm >= 6.0 else ([t for t in available_plates_mm if 10.0 <= t <= 60.0] or [12.0, 15.0, 20.0, 25.0, 30.0, 40.0, 50.0])
    tp_cands = [float(override_tp_mm)] if override_tp_mm >= 10.0 else ([t for t in available_plates_mm if t >= 20.0] or [20.0, 25.0, 30.0, 35.0, 40.0, 50.0, 60.0, 70.0, 80.0])

    best_sol = None
    for tp in tp_cands:
        if override_tp_mm <= 0.0 and tp < max(20.0, target_tp_mm - 15.0):
            continue
        for ts in ts_cands:
            mu_max = _panel_yield_mu(ts)
            mn_pl = 0.25 * (tp ** 2) * fy_mpa * 1e-3
            dcr_pl = mu_max / max(1e-3, 0.90 * mn_pl)
            # هرگز حلقه را پیش از ثبت best_sol رد نکن تا هیچ‌گاه عدد ساختگی 1.50 نمایش داده نشود!
            if dcr_pl > 1.0 + 1e-6 and best_sol is not None:
                continue
            for hs in hs_cands:
                # مشخصات هندسی مقطع مرکب T (شکل ۱۷-۳۴ و صفحه ۵۴۹-۵۵۰)
                A_pl = D_mm * tp
                A_st = ns_crit * hs * ts
                y_bar = (A_pl * (0.5 * tp) + A_st * (tp + 0.5 * hs)) / max(1.0, A_pl + A_st)
                Ix = (
                    (D_mm * (tp ** 3)) / 12.0 + A_pl * ((y_bar - 0.5 * tp) ** 2)
                    + ns_crit * (ts * (hs ** 3)) / 12.0 + A_st * ((tp + 0.5 * hs - y_bar) ** 2)
                )
                Sx_top = Ix / max(1.0, (hs + tp) - y_bar)
                Qx = A_pl * max(1.0, y_bar - 0.5 * tp)

                # ب-۱) برش مقطع تقویت‌شده (φv = 1.0)
                Vns_kN = ns_crit * 0.6 * fy_mpa * (hs + tp) * ts * 1e-3
                dcr_v = Vus_kN / max(1e-3, 1.0 * Vns_kN)

                # ب-۲) خمش مقطع تقویت‌شده (φb = 0.9؛ نوک سخت‌کننده تحت فشار => Mns1 = Sx_top * Fy)
                Mns1_kNm = Sx_top * fy_mpa * 1e-6
                Mns2_kNm = min(1.6 * Mns1_kNm, 1.25 * Mns1_kNm)
                dcr_b = max(
                    Mus1_kNm / max(1e-3, 0.90 * Mns1_kNm),
                    Mus2_kNm / max(1e-3, 0.90 * Mns2_kNm),
                )

                # ب-۳) جریان برش افقی (φv = 1.0، روابط ۱۷-۶۰ و ۱۷-۶۱)
                qu_kN_mm = (Vus_kN * Qx) / max(1.0, Ix)
                qn_kN_mm = ns_crit * 0.6 * fy_mpa * ts * 1e-3
                dcr_q = qu_kN_mm / max(1e-3, 1.0 * qn_kN_mm)

                # ب-۴) جوش سخت‌کننده به ستون (روابط ۱۷-۶۴ تا ۱۷-۶۶) + کنترل فلز پایه (صفحه ۵۵۲)
                fuv_w = (Vus_kN * 1000.0) / max(1.0, 2.0 * ns_crit * (hs + tp))
                fub_w = 0.5 * (Mus_kNm * 1e6 / max(1.0, Sx_top)) * ts
                fu_wc = math.hypot(fuv_w, fub_w)
                awc_req = fu_wc / max(1.0, 0.75 * 0.6 * fue_mpa * 0.707)
                bm_wc_dcr = max(
                    (2.0 * fu_wc) / max(1.0, 0.6 * fy_mpa * ts),
                    (2.0 * fu_wc) / max(1.0, 0.45 * fu_mpa * ts),
                )

                # ب-۵) جوش سخت‌کننده به ورق کف‌ستون (رابطه ۱۷-۶۷) + کنترل فلز پایه (صفحه ۵۵۳)
                fu_wp = (qu_kN_mm * 1000.0) / max(1.0, 2.0 * ns_crit)
                awp_req = fu_wp / max(1.0, 0.75 * 0.6 * fue_mpa * 0.707)
                bm_wp_dcr = max(
                    (2.0 * fu_wp) / max(1.0, 0.6 * fy_mpa * ts),
                    (2.0 * fu_wp) / max(1.0, 0.45 * fu_mpa * ts),
                )

                max_st_dcr = max(dcr_pl, dcr_v, dcr_b, dcr_q, bm_wc_dcr, bm_wp_dcr)
                sol = {
                    "ok": max_st_dcr <= 1.0 + 1e-6,
                    "tp_mm": float(tp), "hs_mm": float(hs), "ts_mm": float(ts),
                    "ns_crit": ns_crit, "ns_total": ns_total,
                    "layout": "PERIMETER_BOX" if (is_box or is_biaxial) else "FLANGE_WEB_EXT",
                    "panel_mu_max": mu_max,
                    "dcr_plate": dcr_pl, "dcr_shear": dcr_v, "dcr_flexure": dcr_b,
                    "dcr_shearflow": max(dcr_q, bm_wc_dcr, bm_wp_dcr),
                    "awc_mm": max(6.0, float(int(math.ceil(max(6.0, awc_req) / 2.0) * 2))),
                    "awp_mm": max(6.0, float(int(math.ceil(max(6.0, awp_req) / 2.0) * 2))),
                }
                if sol["ok"]:
                    return sol
                if best_sol is None or max_st_dcr < max(best_sol["dcr_plate"], best_sol["dcr_shear"], best_sol["dcr_flexure"], best_sol["dcr_shearflow"]):
                    best_sol = sol

    return best_sol or {
        "ok": False, "tp_mm": float(target_tp_mm), "hs_mm": hs_cands[0], "ts_mm": 20.0,
        "ns_crit": ns_crit, "ns_total": ns_total, "layout": "FLANGE_WEB_EXT",
        "panel_mu_max": 0.0, "dcr_plate": 1.5, "dcr_shear": 1.5, "dcr_flexure": 1.5, "dcr_shearflow": 1.5,
        "awc_mm": 10.0, "awp_mm": 10.0,
    }


# ==============================================================================
# ۸. استخراج نیروهای طراحی پای ستون با الزامات لرزه‌ای بند ۱۰-۳-۲-۱۴ مبحث دهم
# ==============================================================================
def extract_column_base_demands(
    col: ColumnData,
    snap: StructuralModelSnapshot,
    design_params: DesignParameters,
    bp_params: BasePlateParams,
    connected_braces: Sequence[BraceData] = (),
) -> Dict[str, Any]:
    """
    استخراج نیروهای هم‌زمان و پوش پای ستون از ETABS (tashdid_base_records و forces_by_combo)
    و اعمال دقیق بند ۱۰-۳-۲-۱۴ مبحث دهم (۱۴۰۱ — LRFD، αs = 1.0):
      • الف) محوری: max(فشار/کشش زلزله تشدیدیافته Ω0E، ترکیبات متعارف)
      • ب) خمشی (صلب): min(1.1·Ry·Fy·Z, M_Ω0E)  |  (مفصلی): 0
      • پ) برشی: سهم ستون = max(Fy·Z/H, min(2·Ry·Fy·Z/H, V_Ω0E)) [صلب] یا max(Fy·Z/H, V_Ω0E) [مفصلی]
                 + مؤلفه افقی مقاومت محوری مورد انتظار اتصال مهاربند متصل به پای ستون (Ry·Fy·Ag·cosθ)
    """
    sec = col.section
    mat = col.material
    fy_kpa = mat.fy if (mat and mat.fy > 1e3) else (design_params.plate_fy_mpa * 1000.0)
    ry = (mat.efy / mat.fy) if (mat and mat.fy > 1e3 and mat.efy > 1e3) else 1.15
    # ارتفاع طبقه H در بند ۱۰-۳-۲-۱۴-پ باید ارتفاع واقعی طبقه باشد نه طول یک قطعه کوتاه مش‌بندی‌شده (1.5m)!
    _st_lens = sorted(
        float(c2.length_geom) for c2 in snap.columns.values()
        if c2.story == col.story and float(c2.length_geom or 0.0) >= 2.6
    )
    H_story_med = _st_lens[len(_st_lens) // 2] if _st_lens else 4.0
    _raw_h = float(col.length_real or col.length_geom or H_story_med)
    H_m = max(3.2, H_story_med) if _raw_h < 2.6 else _raw_h
    z33 = sec.z33 if (sec and sec.z33 > 0) else 0.001
    z22 = sec.z22 if (sec and sec.z22 > 0) else z33

    # ۱) استخراج رکوردهای واقعی پای ستون از tashdid_base_records یا forces_by_combo
    p_comp_max = 0.0
    p_tens_max = 0.0
    m3_max = 0.0
    m2_max = 0.0
    v2_max = 0.0
    v3_max = 0.0
    gov_combo = "Envelope"
    source_lbl = "ETABS"

    recs = list(getattr(col, "tashdid_base_records", None) or [])
    if recs:
        source_lbl = "ETABS_Tashdid (Ω0E)"
        for r in recs:
            pv = float(r.get("P", 0.0) or 0.0)
            if pv < 0.0:
                p_comp_max = max(p_comp_max, -pv)
            else:
                p_tens_max = max(p_tens_max, pv)
            v2_max = max(v2_max, abs(float(r.get("V2", 0.0) or 0.0)))
            v3_max = max(v3_max, abs(float(r.get("V3", 0.0) or 0.0)))
            m3_max = max(m3_max, abs(float(r.get("M3", 0.0) or 0.0)))
            m2_max = max(m2_max, abs(float(r.get("M2", 0.0) or 0.0)))
            if abs(float(r.get("M3", 0.0) or 0.0)) >= m3_max - 1e-3:
                gov_combo = str(r.get("combo", "Tashdid"))
    elif col.forces_by_combo:
        source_lbl = "ETABS_Combos"
        bot_pos = "start" if col.coord_i[2] <= col.coord_j[2] else "end"
        for cname, sf in col.forces_by_combo.items():
            c_v, t_v = sf.get_compression_tension_p(bot_pos)
            p_comp_max = max(p_comp_max, c_v)
            p_tens_max = max(p_tens_max, t_v)
            v2_max = max(v2_max, sf.get_max_abs("V2", bot_pos))
            v3_max = max(v3_max, sf.get_max_abs("V3", bot_pos))
            m3_v = sf.get_max_abs("M3", bot_pos)
            if m3_v >= m3_max:
                m3_max = m3_v
                gov_combo = cname
            m2_max = max(m2_max, sf.get_max_abs("M2", bot_pos))
    else:
        # Fallback برای Snapshot آفلاین بدون نیرو (برآورد ظرفیتی منطقی از مقطع ستون تا طراحی غیرخالی و مهندسی باشد)
        source_lbl = "Capacity_Fallback (Snapshot بدون نیرو)"
        gov_combo = "10-3-2-14 Capacity"
        ag_m2 = sec.area if (sec and sec.area > 0) else 0.01
        p_comp_max = 0.22 * ag_m2 * fy_kpa
        H_eff_fb = max(3.5, H_m)
        if bp_params.fixity_mode.upper() in ("FIXED", "BIAXIAL_FIXED"):
            m3_max = 0.28 * fy_kpa * z33
            m2_max = 0.12 * fy_kpa * z22
            v2_max = (0.85 * fy_kpa * z33) / H_eff_fb
            v3_max = (0.30 * fy_kpa * z22) / H_eff_fb
        else:
            v2_max = fy_kpa * z33 / H_m
            v3_max = 0.35 * fy_kpa * z22 / H_m

    # لحاظ pu_tashdid_comp / pu_tashdid_tens اگر بالاتر بودند
    bot_pos = "start" if col.coord_i[2] <= col.coord_j[2] else "end"
    p_comp_max = max(
        p_comp_max,
        float(getattr(col, "pu_tashdid_comp_x", {}).get(bot_pos, 0.0) or 0.0),
        float(getattr(col, "pu_tashdid_comp_y", {}).get(bot_pos, 0.0) or 0.0),
        float(getattr(col, "pu_tashdid_x", {}).get(bot_pos, 0.0) or 0.0),
        float(getattr(col, "pu_tashdid_y", {}).get(bot_pos, 0.0) or 0.0),
    )
    p_tens_max = max(
        p_tens_max,
        float(getattr(col, "pu_tashdid_tens_x", {}).get(bot_pos, 0.0) or 0.0),
        float(getattr(col, "pu_tashdid_tens_y", {}).get(bot_pos, 0.0) or 0.0),
    )

    # ۲) اعمال الزامات لرزه‌ای بند ۱۰-۳-۲-۱۴ (LRFD: αs = 1.0)
    is_pinned = (str(bp_params.fixity_mode or "FIXED").upper() == "PINNED")
    brace_h_kN = 0.0
    if bp_params.apply_seismic_10_3_2_14:
        # سقف خمشی مورد انتظار ستون: 1.1·Ry·Fy·Z
        m_cap_3 = 1.1 * ry * fy_kpa * z33
        m_cap_2 = 1.1 * ry * fy_kpa * z22
        if is_pinned:
            m3_des, m2_des = 0.0, 0.0
        else:
            m3_des = min(m3_max, m_cap_3) if m3_max > 0 else 0.0
            m2_des = min(m2_max, m_cap_2) if m2_max > 0 else 0.0

        # کف و سقف برش ستون (بند ۱۰-۳-۲-۱۴-پ): min(2·Ry·Fy·Z/H, V_Ω0E) ولی حداقل >= Fy·Z/H
        v_floor_3 = (fy_kpa * z33) / H_m
        v_floor_2 = (fy_kpa * z22) / H_m
        if is_pinned:
            v2_des = max(v2_max, v_floor_3)
            v3_des = max(v3_max, 0.5 * v_floor_2)
        else:
            v_cap_3 = (2.0 * ry * fy_kpa * z33) / H_m
            v_cap_2 = (2.0 * ry * fy_kpa * z22) / H_m
            v2_des = max(v_floor_3, min(v2_max, v_cap_3)) if v2_max > 0 else v_floor_3
            v3_des = max(0.5 * v_floor_2, min(v3_max, v_cap_2)) if v3_max > 0 else 0.5 * v_floor_2

        # مؤلفه افقی مقاومت محوری مورد انتظار اتصال مهاربندهای متصل به پای ستون
        for br in connected_braces:
            if br.section and br.section.area > 0:
                br_fy = br.material.fy if (br.material and br.material.fy > 1e3) else 240_000.0
                br_ry = (br.material.efy / br.material.fy) if (br.material and br.material.fy > 1e3 and br.material.efy > 1e3) else 1.20
                dx = br.coord_j[0] - br.coord_i[0]
                dy = br.coord_j[1] - br.coord_i[1]
                dz = br.coord_j[2] - br.coord_i[2]
                L_br = math.hypot(math.hypot(dx, dy), dz)
                cos_th = math.hypot(dx, dy) / max(0.1, L_br)
                brace_h_kN += br_ry * br_fy * br.section.area * cos_th
    else:
        m3_des = 0.0 if is_pinned else m3_max
        m2_des = 0.0 if is_pinned else m2_max
        v2_des, v3_des = v2_max, v3_max

    # معادل‌سازی لنگر و برش دومحوره (شکل ۱۷-۴۴، روابط ۱۷-۸۵ تا ۱۷-۸۸ دکتر اصغری)
    m_hi = max(m3_des, m2_des)
    m_lo = min(m3_des, m2_des)
    beta = 1.0 + (0.414 * (m_lo / m_hi)) if m_hi > 1e-3 else 1.0
    m_eq = beta * math.hypot(m3_des, m2_des)
    v_eq = math.hypot(v2_des, v3_des) + brace_h_kN

    return {
        "pu_comp_kN": p_comp_max,
        "pu_tens_kN": p_tens_max,
        "mux_kNm": m3_des,
        "muy_kNm": m2_des,
        "meq_kNm": m_eq,
        "beta": beta,
        "vx_kN": v2_des,
        "vy_kN": v3_des,
        "veq_kN": v_eq,
        "brace_h_kN": brace_h_kN,
        "gov_combo": gov_combo,
        "source": source_lbl,
        "is_demand_critical_weld": (not is_pinned) or (p_tens_max > 1.0),
        "story_height_m": H_m,
    }


# ==============================================================================
# ۹. تابع اصلی طراحی یک کف‌ستون (قابل استفاده مستقیم برای کل پروژه یا تست دستی مثال‌های اصغری!)
# ==============================================================================
def design_single_base_plate(
    col_name: str,
    col_label: str,
    story: str,
    section_name: str,
    shape_family: str,
    col_d_mm: float,
    col_bf_mm: float,
    col_tf_mm: float,
    col_tw_mm: float,
    Pu_kN: float,
    Mux_kNm: float,
    Muy_kNm: float,
    Vx_kN: float,
    Vy_kN: float,
    bp_params: BasePlateParams,
    Pu_tension_kN: float = 0.0,
    col_height_m: float = 4.0,
    brace_horiz_kN: float = 0.0,
    gov_combo: str = "Manual/Envelope",
    demand_source: str = "Direct",
    is_demand_critical_weld: bool = True,
) -> BasePlateDesignResult:
    """
    طراحی کامل و خودکار یک کف‌ستون (اندازه‌گذاری B×D، تعادل اتکا، ضخامت ورق/سخت‌کننده،
    میل‌مهارها با اندرکنش برش+کشش+خمش موضعی، کلید برشی و جوش‌ها).
    قرارداد: Pu_kN > 0 فشاری، Pu_kN < 0 کششی.
    """
    is_cft = ("CFT" in section_name.upper()) or ("CFST" in section_name.upper())
    fam = "BOX" if is_cft else str(shape_family or "I").upper()
    is_pinned = (str(bp_params.fixity_mode or "FIXED").upper() == "PINNED")
    meth = str(bp_params.bearing_method or "UNIFORM").upper()
    grout_mm = max(40.0, min(80.0, float(bp_params.grout_thickness_mm or 50.0)))
    grade_key = str(bp_params.anchor_grade or "CK45").upper()
    g_info = ANCHOR_ROD_GRADES.get(grade_key, ANCHOR_ROD_GRADES["CK45"])
    fu_anc = float(g_info["fu"])
    is_deformed_anc = bool(g_info["deformed"])
    fy_pl = float(bp_params.plate_fy_mpa or 240.0)
    fu_pl = float(bp_params.plate_fu_mpa or 370.0)
    fue = float(bp_params.electrode_fu_mpa or 490.0)
    avail_tp = sorted(bp_params.available_plates_mm or [15.0, 20.0, 25.0, 30.0, 35.0, 40.0, 50.0, 60.0])

    # معادل‌سازی لنگر و برش دومحوره (شکل ۱۷-۴۴) + تشخیص گیرداری دوطرفه (Biaxial)
    fix_u = str(bp_params.fixity_mode or "BIAXIAL_FIXED").upper()
    mux_u = 0.0 if is_pinned else abs(Mux_kNm)
    muy_u = 0.0 if (is_pinned or fix_u == "FIXED") else abs(Muy_kNm)
    is_biaxial_flag = (not is_pinned) and (fix_u == "BIAXIAL_FIXED" or (muy_u > 1.0 and mux_u > 1.0))
    m_hi, m_lo = max(mux_u, muy_u), min(mux_u, muy_u)
    beta_bi = 1.0 + (0.414 * (m_lo / m_hi)) if m_hi > 1e-3 else 1.0
    m_eq = beta_bi * math.hypot(mux_u, muy_u)
    v_eq = math.hypot(abs(Vx_kN), abs(Vy_kN)) + abs(brace_horiz_kN)
    pat_req = str(getattr(bp_params, "anchor_layout_pattern", "AUTO") or "AUTO").upper()
    anc_pattern = ("PERIMETER_4" if (is_biaxial_flag and (muy_u > 1.0 or fam == "BOX")) else "TWO_SIDED") if pat_req == "AUTO" else pat_req

    # ۱) انتخاب و بهینه‌سازی ابعاد B × D (یا استفاده از override دستی کاربر)
    edge_min = float(bp_params.override_edge_dist_mm) if bp_params.override_edge_dist_mm > 10.0 else 60.0
    if bp_params.override_B_mm > 50.0 and bp_params.override_D_mm > 50.0:
        B_mm, D_mm = float(bp_params.override_B_mm), float(bp_params.override_D_mm)
        A1, A2, Fp, phi_Fp = compute_concrete_bearing_capacity(
            B_mm, D_mm, bp_params.fc_mpa, bp_params.pedestal_height_mm,
            bp_params.pedestal_location, bp_params.edge_clearance_c_mm,
        )
        f_mm = max(50.0, 0.5 * B_mm - edge_min)
        eq = solve_base_plate_equilibrium(Pu_kN, m_eq, B_mm, D_mm, f_mm, phi_Fp, method=meth)
    else:
        # تخمین اولیه بهینه (m ≈ n مطابق مثال ۱۷-۴ + فضای کافی میل‌مهار و لچکی در اطراف ستون)
        pad_b = 180.0 if is_pinned else 260.0
        pad_d = 160.0 if is_pinned else 240.0
        B_mm = math.ceil((col_d_mm + pad_b) / 50.0) * 50.0
        D_mm = math.ceil((col_bf_mm + pad_d) / 50.0) * 50.0
        B_mm = max(350.0, B_mm)
        D_mm = max(350.0, D_mm)
        # افزایش گام‌به‌گام 50mm تا زمان برقراری تعادل استاتیکی (feasible=True) و D/C اتکا <= 1.0
        for _ in range(30):
            A1, A2, Fp, phi_Fp = compute_concrete_bearing_capacity(
                B_mm, D_mm, bp_params.fc_mpa, bp_params.pedestal_height_mm,
                bp_params.pedestal_location, bp_params.edge_clearance_c_mm,
            )
            edge_min = max(55.0, min(85.0, round(0.10 * B_mm / 5.0) * 5.0))
            f_mm = max(50.0, 0.5 * B_mm - edge_min)
            eq = solve_base_plate_equilibrium(Pu_kN, m_eq, B_mm, D_mm, f_mm, phi_Fp, method=meth)
            if eq["feasible"] and (eq["fup_mpa"] <= phi_Fp + 1e-6):
                # کنترل بخش ۱۷-۶-۶ اصغری: جلوگیری از Y > 0.65*B در لنگرهای بزرگ (کاهش شدید کشش میل‌مهار Tu)
                if (eq["regime"] != "LARGE_ECC") or (eq["Y_mm"] <= 0.65 * B_mm) or (B_mm >= col_d_mm + 900.0):
                    break
            B_mm += 50.0
            D_mm += 50.0

    # اگر نیروی کششی خالص جداگانه (Pu_tension_kN) از ترکیب بار دیگر بزرگ‌تر از Tu این ترکیب باشد، لحاظ شود
    Tu_gov = max(float(eq["Tu_kN"]), max(0.0, float(Pu_tension_kN)))

    # ۲) محاسبه ضخامت ورق کف‌ستون بدون سخت‌کننده
    tp_un_req, m_arm, n_arm, lam_n = compute_unstiffened_plate_thickness_mm(
        eq, Pu_kN, B_mm, D_mm, f_mm, col_d_mm, col_bf_mm, col_tf_mm, col_tw_mm,
        fam, Fp, fy_pl, method=meth,
    )
    tp_un_sel = snap_plate_thickness_m(
        max(0.015, tp_un_req / 1000.0), min_t_m=0.015,
        available_mm=avail_tp, max_t_mm=max(avail_tp),
    ) * 1000.0

    # ۳) تصمیم‌گیری درباره سخت‌کننده (لچکی) — در اتصال مفصلی سخت‌کننده مجاز نیست! (صفحه ۴۷۲)
    st_mode = str(bp_params.stiffener_mode or "AUTO").upper()
    use_stiff = (not is_pinned) and (
        st_mode == "ALWAYS"
        or (st_mode == "AUTO" and tp_un_req > float(bp_params.max_unstiffened_tp_mm or 40.0) + 0.5)
    )

    # ۴) طراحی کلید برشی و میل‌مهارها
    sk_mode = str(bp_params.shear_key_mode or "AUTO").upper()
    tp_for_anchor = min(tp_un_sel, float(bp_params.max_unstiffened_tp_mm or 40.0)) if use_stiff else tp_un_sel

    # کنترل مستقل محور Y در حالت دوطرفه گیردار (Biaxial)
    eq_y = solve_base_plate_equilibrium(Pu_kN, muy_u, D_mm, B_mm, max(50.0, 0.5 * D_mm - edge_min), phi_Fp, method=meth) if (is_biaxial_flag and muy_u > 1.0) else {"Y_mm": 0.0, "fup_mpa": 0.0, "Tu_kN": 0.0, "feasible": True}
    Tu_gov = max(Tu_gov, float(eq_y.get("Tu_kN", 0.0) or 0.0))

    ov_n_anc = int(getattr(bp_params, "override_n_anchors", 0) or 0)
    ov_db = float(getattr(bp_params, "override_anchor_diam_mm", 0.0) or 0.0)
    ov_tp = float(getattr(bp_params, "override_tp_mm", 0.0) or 0.0)
    if ov_tp >= 10.0:
        tp_for_anchor = ov_tp

    def _pick_anchors(with_sk: bool) -> Tuple[int, int, int, int, float, Dict[str, float]]:
        if ov_n_anc >= 4 and ov_db >= 16.0:
            coords_ov, nt_ov, nr_ov, nc_ov = compute_anchor_coords_mm(B_mm, D_mm, edge_min, ov_n_anc, anc_pattern)
            chk_ov = check_anchor_rods_interaction(
                Tu_gov, v_eq, len(coords_ov), nt_ov, ov_db, fu_anc,
                tp_for_anchor, bp_params.washer_thickness_mm, has_shear_key=with_sk,
            )
            return len(coords_ov), nt_ov, nr_ov, nc_ov, ov_db, chk_ov
        n_cands = [4, 8, 12, 16, 20, 24, 28, 32] if anc_pattern == "PERIMETER_4" else [4, 6, 8, 10, 12, 16, 20, 24]
        if ov_n_anc >= 4:
            n_cands = [ov_n_anc]
        best_a = None
        diam_tiers = ([ov_db],) if ov_db >= 16.0 else ((20.0, 22.0, 25.0, 28.0, 30.0, 32.0), (36.0, 40.0, 45.0, 50.0))
        for diam_tier in diam_tiers:
            for n_cand in n_cands:
                coords_c, n_t, nr, nc = compute_anchor_coords_mm(B_mm, D_mm, edge_min, n_cand, anc_pattern)
                n_tot = len(coords_c)
                for db in diam_tier:
                    if ov_n_anc <= 0 and nc > 2 and (min(B_mm, D_mm) - 2.0 * edge_min) / max(1, nc - 1) < 2.2 * db:
                        continue
                    chk = check_anchor_rods_interaction(
                        Tu_gov, v_eq, n_tot, n_t, db, fu_anc,
                        tp_for_anchor, bp_params.washer_thickness_mm, has_shear_key=with_sk,
                    )
                    if chk["max_dcr"] <= 1.0 + 1e-6:
                        return n_tot, n_t, nr, nc, db, chk
                    if best_a is None or chk["max_dcr"] < best_a[5]["max_dcr"]:
                        best_a = (n_tot, n_t, nr, nc, db, chk)
        if best_a is None:
            coords_c, n_t, nr, nc = compute_anchor_coords_mm(B_mm, D_mm, edge_min, n_cands[-1], anc_pattern)
            db_fb = ov_db if ov_db >= 16.0 else 32.0
            chk_fb = check_anchor_rods_interaction(Tu_gov, v_eq, len(coords_c), n_t, db_fb, fu_anc, tp_for_anchor, bp_params.washer_thickness_mm, has_shear_key=with_sk)
            return len(coords_c), n_t, nr, nc, db_fb, chk_fb
        return best_a

    has_sk = False
    sk_res: Dict[str, Any] = {}
    if sk_mode == "ALWAYS":
        has_sk = True
        sk_res = design_shear_key(v_eq, bp_params.fc_mpa, fy_pl, grout_mm, bp_params.pedestal_height_mm, override_profile=getattr(bp_params, 'override_shear_key_profile', ''), override_length_mm=float(getattr(bp_params, 'override_shear_key_length_mm', 0.0) or 0.0), max_plate_width_mm=min(B_mm, D_mm))
        n_tot, n_t, nr_B, nc_D, db_calc, anc_chk = _pick_anchors(with_sk=True)
    elif sk_mode == "NEVER":
        n_tot, n_t, nr_B, nc_D, db_calc, anc_chk = _pick_anchors(with_sk=False)
    else:
        # AUTO: ابتدا میل‌مهار تنها (تا قطر 32mm و حداکثر 12 عدد)؛ اگر جواب نداد یا برش بزرگ بود، کلید برشی اضافه کن!
        n_tot, n_t, nr_B, nc_D, db_calc, anc_chk = _pick_anchors(with_sk=False)
        if anc_chk["max_dcr"] > 1.0 or (v_eq > 200.0 and db_calc >= 32.0):
            sk_try = design_shear_key(v_eq, bp_params.fc_mpa, fy_pl, grout_mm, bp_params.pedestal_height_mm, override_profile=getattr(bp_params, 'override_shear_key_profile', ''), override_length_mm=float(getattr(bp_params, 'override_shear_key_length_mm', 0.0) or 0.0), max_plate_width_mm=min(B_mm, D_mm))
            has_sk = True
            sk_res = sk_try
            n_tot, n_t, nr_B, nc_D, db_calc, anc_chk = _pick_anchors(with_sk=True)

    # ۵) طراحی سخت‌کننده‌ها (در صورت نیاز) و نهایی‌سازی tp
    st_res: Dict[str, Any] = {}
    if use_stiff:
        ov_ts = float(getattr(bp_params, 'override_stiffener_thk_mm', 0.0) or 0.0)
        ov_hs = float(getattr(bp_params, 'override_stiffener_height_mm', 0.0) or 0.0)
        st_res = design_stiffened_base_plate(
            eq, B_mm, D_mm, col_d_mm, col_bf_mm, fam, edge_min, n_t,
            fy_pl, fu_pl, fue, avail_tp, target_tp_mm=min(40.0, tp_un_sel),
            override_tp_mm=ov_tp, override_ts_mm=ov_ts, override_hs_mm=ov_hs, is_biaxial=is_biaxial_flag,
        )
        if not st_res.get("ok", False) and fy_pl < 340.0 and ov_ts <= 0.0 and ov_tp <= 0.0:
            st_52 = design_stiffened_base_plate(
                eq, B_mm, D_mm, col_d_mm, col_bf_mm, fam, edge_min, n_t,
                355.0, 510.0, fue, avail_tp, target_tp_mm=min(50.0, tp_un_sel),
                is_biaxial=is_biaxial_flag,
            )
            if st_52.get("ok", False):
                st_res = st_52
                fy_pl, fu_pl = 355.0, 510.0
        tp_final = float(st_res["tp_mm"])
        # بازکنترل نهایی میل‌مهار با ضخامت واقعی tp_final (اگر کلید برشی نداریم)
        if not has_sk and abs(tp_final - tp_for_anchor) > 1.0:
            anc_chk = check_anchor_rods_interaction(
                Tu_gov, v_eq, n_tot, n_t, db_calc, fu_anc,
                tp_final, bp_params.washer_thickness_mm, has_shear_key=False,
            )
    else:
        tp_final = ov_tp if ov_tp >= 10.0 else tp_un_sel

    # ۶) جزئیات اجرایی مبحث ۹ و ۱۰ (قطر نقشه میل‌مهار آجدار، سوراخ هواگیری ≥50mm، طول مهاری و خاموت دورپیچ)
    db_draw = _next_rebar_size_mm(db_calc) if is_deformed_anc else db_calc
    hole_mm = db_draw + 6.0  # مبحث ۱۰ (صفحه ۴۶۹): حداکثر قطر سوراخ استاندارد db + 6 mm
    air_vent = 50.0 if max(B_mm, D_mm) > 500.0 else 0.0  # مبحث ۱۰ (صفحه ۴۷۰): سوراخ ≥50mm برای ابعاد > 500mm

    # طول مهاری تقریبی مطابق مبحث ۹ (وابسته به Fy و f'c)
    fy_anc = float(g_info["fy"])
    ld_basic = max(350.0, (0.24 * fy_anc / math.sqrt(max(15.0, bp_params.fc_mpa))) * db_draw)
    embed_mm = float(int(math.ceil(max(450.0, min(1100.0, ld_basic)) / 50.0) * 50))
    if db_draw > 28.0:
        end_type = "HEADED_PLATE_STIFFENED"
        end_pl = f"PL {int(db_draw*5)}×{int(db_draw*5)}×20 + 4×PL10"
    elif Tu_gov > 200.0:
        end_type = "HEADED_PLATE"
        end_pl = f"PL {int(max(120, db_draw*4.5))}×{int(max(120, db_draw*4.5))}×15"
    else:
        end_type = "HOOK_90"
        end_pl = f"قلاب 90° (دنباله ≥ {int(12*db_draw)}mm)"

    # خاموت دورپیچ مبحث ۹ (طول ≥ 300mm، قطر ≥ 8mm، گام ≤ min(8db, 24dt, 300))
    tie_d = 10 if db_draw <= 25 else 12
    tie_sp = int(min(8.0 * db_draw, 24.0 * tie_d, 100.0 if db_draw >= 20 else 150.0))
    tie_cnt = max(3, int(math.ceil(300.0 / max(50, tie_sp))))
    ties_spec = f"{tie_cnt}Ø{tie_d}@{tie_sp}mm (L≥300mm — مبحث ۹)"

    # مشخصات جوش پایه ستون به کف‌ستون
    if is_pinned:
        weld_col_spec = "جوش گوشه دوطرفه جان / نبشی نشیمن (تکیه‌گاه مفصلی — بدون سخت‌کننده)"
    else:
        dc_tag = " [بحرانی لرزه‌ای — ۱۰-۳-۲-۱-۶-ب]" if is_demand_critical_weld else ""
        weld_col_spec = (
            f"جوش شیاری با نفوذ کامل (CJP) دورتادور باکس{dc_tag}"
            if fam == "BOX"
            else f"جوش CJP بال‌ها + CJP/گوشه دوطرفه جان{dc_tag}"
        )

    # وزن فولاد تقریبی (ورق کف‌ستون + سخت‌کننده‌ها + کلید برشی + میل‌مهارها)
    vol_mm3 = B_mm * D_mm * tp_final
    if use_stiff and st_res:
        vol_mm3 += st_res["ns_total"] * (0.65 * (0.5 * (B_mm - col_d_mm)) * st_res["hs_mm"] * st_res["ts_mm"])
    if has_sk and sk_res:
        vol_mm3 += (2.0 * sk_res["bf_mm"] * sk_res["tf_mm"] + sk_res["d_mm"] * sk_res["tw_mm"]) * sk_res["length_mm"]
    vol_mm3 += n_tot * (0.25 * math.pi * (db_draw ** 2)) * (embed_mm + grout_mm + tp_final + 140.0)
    wt_kg = round(vol_mm3 * 7.85e-6, 1)

    # لیست کامل کنترل‌های آیین‌نامه‌ای
    checks: List[CheckItem] = []
    warnings: List[str] = []
    if not eq["feasible"]:
        warnings.append(f"ابعاد ورق کف‌ستون ({B_mm:.0f}×{D_mm:.0f}mm) برای برقراری تعادل (e > e_over) ناکافی است؛ ابعاد را افزایش دهید.")
    if is_deformed_anc:
        warnings.append(f"به‌دلیل استفاده از میلگرد آجدار ({grade_key}) و تراش آج برای رزوه، قطر نقشه یک سایز ارتقا یافت: Ø{db_calc:.0f} → Ø{db_draw:.0f}mm (شکل ۱۷-۲).")
    if demand_source.startswith("Capacity_Fallback"):
        warnings.append("نیروی ETABS در Snapshot موجود نیست؛ بارگذاری از برآورد ظرفیتی بند ۱۰-۳-۲-۱۴ محاسبه شد.")

    checks.append(CheckItem(
        "تنش اتکایی تکیه‌گاه بتنی (φc·Fp)", "10-2-9-8 / 17-1",
        round(eq["fup_mpa"], 2), round(phi_Fp, 2), "MPa",
        f"Fp={Fp:.2f} MPa (√A2/A1={math.sqrt(A2/A1):.2f}), Y={eq['Y_mm']:.1f}mm",
    ))
    if is_biaxial_flag and muy_u > 1.0:
        checks.append(CheckItem(
            "کنترل اتکا و تعادل دوطرفه محور Y (شکل ۱۷-۴۴)", "17-6-6 / 17-87",
            round(float(eq_y.get("fup_mpa", 0.0)), 2), round(phi_Fp, 2), "MPa",
            f"My={muy_u:.1f} kN·m, β={beta_bi:.3f}, Y_y={float(eq_y.get('Y_mm', 0.0)):.1f}mm, Tu_y={float(eq_y.get('Tu_kN', 0.0)):.1f}kN",
        ))
    if not use_stiff:
        checks.append(CheckItem(
            "ضخامت خمشی ورق کف‌ستون (بدون لچکی)", "AISC DG1 / 17-6",
            round(tp_un_req, 2), round(tp_final, 1), "mm",
            f"m={m_arm:.1f}, n={n_arm:.1f}, int={lam_n:.1f}mm ({meth})",
        ))
    else:
        checks.append(CheckItem(
            "خمش موضعی چشمه‌های ورق کف‌ستون (خطوط تسلیم)", "17-6 / گام ۱۰",
            round(st_res["dcr_plate"], 3), 1.0, "D/C",
            f"tp={tp_final:.0f}mm, mu,max={st_res['panel_mu_max']:.2f} kN·mm/mm",
        ))
        checks.append(CheckItem(
            "برش مقطع مرکب سخت‌کننده‌دار", "17-6 / ب-۱",
            round(st_res["dcr_shear"], 3), 1.0, "D/C",
            f"{st_res['ns_crit']}×PL{st_res['ts_mm']:.0f} (hs={st_res['hs_mm']:.0f}mm)",
        ))
        checks.append(CheckItem(
            "خمش مقطع مرکب سخت‌کننده‌دار", "17-6 / ب-۲",
            round(st_res["dcr_flexure"], 3), 1.0, "D/C",
            f"hs={st_res['hs_mm']:.0f}mm ≥ b1/tan30°",
        ))
        checks.append(CheckItem(
            "جریان برش افقی و کنترل فلز پایه جوش سخت‌کننده", "17-6 / ب-۳ تا ۵",
            round(st_res["dcr_shearflow"], 3), 1.0, "D/C",
            f"awc={st_res['awc_mm']:.0f}mm, awp={st_res['awp_mm']:.0f}mm (E7018)",
        ))

    checks.append(CheckItem(
        "کشش + خمش موضعی میل‌مهارها (اندرکنش AISC)", "17-20 / 17-35",
        round(anc_chk["dcr_t"], 3), 1.0, "D/C",
        f"{n_tot}Ø{db_draw:.0f} ({grade_key}) | fta={anc_chk['fta_mpa']:.1f} + ftb={anc_chk['ftb_mpa']:.1f} MPa",
    ))
    if not has_sk:
        checks.append(CheckItem(
            "برش میل‌مهارها (اندرکنش برش و کشش)", "17-30 / 10-2-9",
            round(anc_chk["dcr_v"], 3), 1.0, "D/C",
            f"fuv={anc_chk['fuv_mpa']:.1f} MPa (بدون کلید برشی)",
        ))
    else:
        checks.append(CheckItem(
            f"اتکای بتن روی کلید برشی ({sk_res['profile']} L={sk_res['length_mm']:.0f})", "17-6 / گام ۹",
            round(sk_res["dcr_bearing"], 3), 1.0, "D/C",
            f"Vu={v_eq:.1f} kN, G={grout_mm:.0f}mm",
        ))
        checks.append(CheckItem(
            f"برش و خمش کلید برشی ({sk_res['profile']})", "17-6 / گام ۹",
            round(max(sk_res["dcr_shear"], sk_res["dcr_flexure"]), 3), 1.0, "D/C",
            f"DCR_v={sk_res['dcr_shear']:.2f}, DCR_b={sk_res['dcr_flexure']:.2f}",
        ))

    gov_chk_obj = max(checks, key=lambda c: c.dcr)
    max_dcr = gov_chk_obj.dcr
    is_ok = bool(eq["feasible"]) and all(c.is_ok for c in checks)

    return BasePlateDesignResult(
        col_name=col_name, col_label=col_label, story=story,
        section_name=section_name, shape_family=fam, is_cft=is_cft,
        fixity_mode=bp_params.fixity_mode.upper(), bearing_method=meth,
        col_d_mm=round(col_d_mm, 1), col_bf_mm=round(col_bf_mm, 1),
        col_tf_mm=round(col_tf_mm, 1), col_tw_mm=round(col_tw_mm, 1),
        col_height_m=round(col_height_m, 2),
        pu_design_kN=round(Pu_kN, 2), pu_tension_kN=round(Pu_tension_kN, 2),
        mux_design_kNm=round(mux_u, 2), muy_design_kNm=round(muy_u, 2),
        meq_design_kNm=round(m_eq, 2), beta_biaxial=round(beta_bi, 3),
        vx_design_kN=round(abs(Vx_kN), 2), vy_design_kN=round(abs(Vy_kN), 2),
        veq_design_kN=round(v_eq, 2), brace_horiz_kN=round(brace_horiz_kN, 2),
        governing_combo=gov_combo, demand_source=demand_source,
        is_demand_critical_weld=is_demand_critical_weld,
        B_mm=round(B_mm, 1), D_mm=round(D_mm, 1),
        tp_unstiffened_req_mm=round(tp_un_req, 2), tp_mm=round(tp_final, 1),
        grout_mm=round(grout_mm, 1), grout_fc_min_mpa=round(2.0 * bp_params.fc_mpa, 1),
        air_vent_hole_mm=round(air_vent, 1),
        A1_mm2=round(A1, 1), A2_mm2=round(A2, 1),
        Fp_mpa=round(Fp, 2), phi_Fp_mpa=round(phi_Fp, 2),
        regime=str(eq["regime"]), e_mm=round(float(eq["e_mm"]), 2),
        e_kern_mm=round(float(eq["e_kern_mm"]), 2),
        e_crit_mm=round(float(eq["e_crit_mm"]), 2),
        e_over_mm=round(float(eq["e_over_mm"]), 2),
        Y_mm=round(float(eq["Y_mm"]), 2), fup_mpa=round(float(eq["fup_mpa"]), 2),
        Tu_kN=round(Tu_gov, 2),
        m_mm=round(m_arm, 2), n_mm=round(n_arm, 2), lambda_n_prime_mm=round(lam_n, 2),
        anchor_grade=grade_key, anchor_fu_mpa=fu_anc,
        n_anchors_total=n_tot, n_anchors_tension=n_t,
        anchor_layout_pattern=anc_pattern,
        is_biaxial=is_biaxial_flag,
        axis_y_Y_mm=round(float(eq_y.get("Y_mm", 0.0)), 2),
        axis_y_fup_mpa=round(float(eq_y.get("fup_mpa", 0.0)), 2),
        axis_y_Tu_kN=round(float(eq_y.get("Tu_kN", 0.0)), 2),
        anchor_coords_mm=compute_anchor_coords_mm(B_mm, D_mm, edge_min, n_tot, anc_pattern)[0],
        n_rows_along_B=nr_B, n_cols_along_D=nc_D,
        anchor_diam_calc_mm=db_calc, anchor_diam_draw_mm=db_draw,
        hole_diam_mm=hole_mm, edge_dist_mm=edge_min, f_lever_mm=round(f_mm, 1),
        anchor_fuv_mpa=round(anc_chk["fuv_mpa"], 2),
        anchor_fta_mpa=round(anc_chk["fta_mpa"], 2),
        anchor_ftb_mpa=round(anc_chk["ftb_mpa"], 2),
        anchor_fut_mpa=round(anc_chk["fut_mpa"], 2),
        anchor_dcr_v=round(anc_chk["dcr_v"], 3),
        anchor_dcr_t=round(anc_chk["dcr_t"], 3),
        anchor_embed_mm=embed_mm, anchor_end_type=end_type,
        anchor_end_plate_mm=end_pl, confinement_ties_spec=ties_spec,
        has_shear_key=has_sk,
        shear_key_profile=str(sk_res.get("profile", "")),
        shear_key_length_mm=float(sk_res.get("length_mm", 0.0)),
        shear_key_dcr_bearing=round(float(sk_res.get("dcr_bearing", 0.0)), 3),
        shear_key_dcr_shear=round(float(sk_res.get("dcr_shear", 0.0)), 3),
        shear_key_dcr_flexure=round(float(sk_res.get("dcr_flexure", 0.0)), 3),
        has_stiffeners=use_stiff,
        stiffener_layout=str(st_res.get("layout", "NONE")),
        stiffener_count_critical=int(st_res.get("ns_crit", 0)),
        stiffener_count_total=int(st_res.get("ns_total", 0)),
        stiffener_height_mm=round(float(st_res.get("hs_mm", 0.0)), 1),
        stiffener_thk_mm=round(float(st_res.get("ts_mm", 0.0)), 1),
        stiffener_panel_mu_max=round(float(st_res.get("panel_mu_max", 0.0)), 2),
        stiffener_dcr_plate=round(float(st_res.get("dcr_plate", 0.0)), 3),
        stiffener_dcr_shear=round(float(st_res.get("dcr_shear", 0.0)), 3),
        stiffener_dcr_flexure=round(float(st_res.get("dcr_flexure", 0.0)), 3),
        stiffener_dcr_shearflow=round(float(st_res.get("dcr_shearflow", 0.0)), 3),
        weld_stiff_to_col_mm=round(float(st_res.get("awc_mm", 0.0)), 1),
        weld_stiff_to_plate_mm=round(float(st_res.get("awp_mm", 0.0)), 1),
        weld_col_to_plate_spec=weld_col_spec,
        weight_steel_kg=wt_kg,
        governing_check=gov_chk_obj.name,
        max_dcr=round(max_dcr, 3),
        is_ok=is_ok,
        checks=checks,
        warnings=warnings,
    )

def find_base_columns(
    snap: StructuralModelSnapshot,
    story_filter: str = "ALL",
    foundation_z_band_m: float = 6.0,
) -> List[ColumnData]:
    """
    شناسایی دقیق ستون‌های واقعی متکی بر پی در مدل ETABS:
      1) زیر پای ستون، ستون دیگری وجود نداشته باشد.
      2) زیر پای ستون، تیر فولادی عبور نکند (حذف ستون‌های کاشته‌شده روی تیر انتقالی — Planted Columns).
      3) در حالت ALL، پای ستون در بازه تراز پی (تا foundation_z_band_m بالاتر از کمترین Z مدل) باشد
         تا ستونچه‌های پشت‌بام/هلی‌پد (مثل Ridge+102.2 و Heliport) اشتباهاً کف‌ستون نگیرند.
    """
    xy_tol, z_tol = 0.25, 0.25
    tops: List[Tuple[float, float, float]] = []
    bots: List[Tuple[ColumnData, float, float, float]] = []
    _SKIP_VIRTUAL_SECS = ("RIGID", "DUMMY", "NONE", "NULL", "B0", "WALL", "LINK")
    for col in snap.columns.values():
        if col.section is None or not col.section.is_valid_geometry:
            continue
        _sn_u = (col.section_name or "").upper().strip()
        if _sn_u in _SKIP_VIRTUAL_SECS or _sn_u.startswith("RIGID"):
            continue
        if col.coord_i[2] <= col.coord_j[2]:
            bx, by, bz = col.coord_i
            tx, ty, tz = col.coord_j
        else:
            bx, by, bz = col.coord_j
            tx, ty, tz = col.coord_i
        tops.append((tx, ty, tz))
        bots.append((col, bx, by, bz))

    if not bots:
        return []

    z_min_global = min(bz for _, _, _, bz in bots)

    # پیش‌ساخت لیست تیرهای واقعی برای تشخیص ستون‌های کاشته‌شده روی تیر (Planted Columns)
    beam_segs: List[Tuple[float, float, float, float, float, float]] = []
    for bm in snap.beams.values():
        x1, y1, z1 = bm.coord_i
        x2, y2, z2 = bm.coord_j
        if ((x2 - x1) ** 2 + (y2 - y1) ** 2) > 1e-4:
            beam_segs.append((x1, y1, x2, y2, min(z1, z2), max(z1, z2)))

    def _is_planted_on_beam(cx: float, cy: float, cz: float) -> bool:
        for x1, y1, x2, y2, zb_lo, zb_hi in beam_segs:
            if cz < zb_lo - 0.60 or cz > zb_hi + 0.60:
                continue
            dx, dy = x2 - x1, y2 - y1
            t = max(0.0, min(1.0, ((cx - x1) * dx + (cy - y1) * dy) / (dx * dx + dy * dy)))
            px, py = x1 + t * dx, y1 + t * dy
            if (cx - px) ** 2 + (cy - py) ** 2 <= 0.45 ** 2:
                return True
        return False

    sf = str(story_filter or "ALL").strip().upper()
    out: List[ColumnData] = []
    for col, bx, by, bz in bots:
        if sf not in ("", "ALL"):
            if (col.story or "").upper() != sf:
                continue
        else:
            # حذف ستون‌های طبقات بالا / پشت‌بام (خارج از بازه تراز پی پله‌ای)
            if bz > z_min_global + foundation_z_band_m:
                continue

        has_below = any(
            abs(bx - tx) <= xy_tol and abs(by - ty) <= xy_tol and abs(bz - tz) <= z_tol
            for tx, ty, tz in tops
        )
        if has_below:
            continue
        if _is_planted_on_beam(bx, by, bz):
            continue
        out.append(col)

    out.sort(key=lambda c: (round(min(c.coord_i[2], c.coord_j[2]), 2), c.story, c.label))
    return out
