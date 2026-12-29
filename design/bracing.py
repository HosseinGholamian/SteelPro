# -*- coding: utf-8 -*-
"""
design/bracing.py
فاز ۸-۱: موتور جامع طراحی، تحلیل و کنترل لرزه‌ای مهاربندهای فولادی (LRFD)
تلفیق دقیق ضوابط:
  • مبحث دهم مقررات ملی ساختمان (ویرایش ۱۴۰۱ — فصل‌های ۱۰-۳-۲ و ۱۰-۳-۴: OCBF / SCBF / EBF)
  • فصول ۱۵-۱۲ (جوشی) و ۱۶-۱۴ (پیچی) کتاب اصول و مبانی طراحی سازه‌های فولادی دکتر اصغری (AISC 360)

قابلیت‌های کلیدی:
  ۱. تشخیص ۵ توپولوژی مهاربند در مدل (CORNER / CHEVRON_INV_V / CHEVRON_V / X_CENTER / EBF_LINK) + کنترل تعادل ۳۰–۷۰٪ محورها
  ۲. کنترل لرزه‌ای عضو مهاربند: جدول ۱۰-۳-۲-۱ (Ry/Rt بر حسب شکل مقطع)، جدول ۱۰-۳-۲-۴ (فشردگی λhd/λmd با RyFy)،
     لاغری KL/r، آزمایش شارپی مقاطع سنگین، فاصله بست‌ها (a/ri ≤ 0.4 KL/r و ممنوعیت در L/4 میانی) و نواحی حفاظت‌شده
  ۳. روش نیروی یکنواخت (UFM — اصغری ۱۵-۱۲-۲-۲-۳ و ۱۶-۱۴-۲) شامل برون‌محوری α-ᾱ، کاهش اختیاری ΔVub و حالت غیرهمگرا
  ۴. طراحی کامل گاست جوشی و پیچی (شامل اتصال بال با 4L و جان با 2PL + پرکننده، برش قالبی، تأخیر برش U،
     ورق تقویتی SCBF برای شرط Ae ≥ Ag، Whitmore/Thornton، خط مفصل 2t و شرط لاغری l/r ≤ 0.75√(E/Fy))
  ۵. طراحی وجوه اتصال گاست به تیر و ستون (جوشی یا پیچی 2L/T-Plate با کنترل عمل اهرمی Prying Action،
     ضریب ۱.۴ ریچارد، بند ۱۰-۳-۴-۲-۶-۳-ت و تبصره 2t، و انتقال نیرو به اتصال تیر به ستون)
  ۶. طراحی وصله پیوستگی وسط مهاربند ضربدری X (شکل ۱۵-۱۱۱ اصغری: ورق میانی + ورق‌های پوششی با کنترل ممان اینرسی)
  ۷. طراحی کامل تیر پیوند واگرا EBF (مقطع I و باکس ساخته‌شده، جدول ۱۰-۳-۲-۴، محدودیت طول ρ'، دوران γp،
     سخت‌کننده‌های انتهایی/میانی با آستانه 650mm، مهار جانبی و اتصال پیوند به ستون) + سازنده زیرمدل ETABS
  ۸. کنترل تیر شورون ۷/۸ (OCBF و SCBF) + سازگاری ۱۰۰٪ عقب‌رو با کل ماژول‌های قبلی پروژه
"""

from __future__ import annotations

import math
import shutil
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from config.catalogs import (
    ANGLE_PROFILES,
    BOLT_CATALOG,
    BOLT_GRADES,
    BOLT_ORDER,
    get_fillet_weld_limits_m,
)
from config.project_config import DesignParameters
from core.etabs_client import EtabsClient
from core.logger import check_oapi_ret, debug_step, get_diagnostics, get_logger
from core.models import (
    BeamData,
    BraceData,
    ColumnData,
    MaterialProps,
    SectionGeometry,
    StructuralModelSnapshot,
)
from design.base import (
    CheckItem,
    calc_fillet_weld_strength_per_m,
    get_plate_fy_fu,
    get_weld_fue,
    round_down_mm,
    round_up_mm,
    select_fillet_weld_size,
    snap_plate_thickness_m,
)
from design.beam_stiffeners import BearingStiffenerResult, check_bearing_stiffener


# ==============================================================================
# ۱. تنظیمات جامع طراحی مهاربند (لرزه‌ای و غیرلرزه‌ای + بازنویسی دستی)
# ==============================================================================
@dataclass
class BracingDesignConfig:
    """پارامترهای ورودی طراحی و کنترل لرزه‌ای مهاربندها (OCBF / SCBF / EBF / NON_SEISMIC)."""
    seismic_system: str = "SCBF"                  # "SCBF" | "OCBF" | "EBF" | "NON_SEISMIC"
    is_multi_tiered: bool = False                 # مهاربند چندردیفی در یک طبقه (MT-OCBF / MT-SCBF)
    conn_method: str = "WELDED"                   # "WELDED" | "BOLTED" | "HYBRID" (جوش کارخانه + پیچ کارگاه)
    gusset_to_col_method: str = "WELDED"          # "WELDED" | "BOLTED_2L" | "BOLTED_T_PLATE"
    gusset_to_beam_method: str = "WELDED"         # "WELDED" | "BOLTED_2L"
    bolt_grade: str = "10.9"                      # "10.9" | "8.8" | "A325" | "A490"
    bolt_name: str = "AUTO"                       # "AUTO" | "M20" | "M22" | "M24" | "M27" | "M30"
    bolt_mode: str = "BEARING_N"                  # "BEARING_N" | "BEARING_X" | "SLIP_CRITICAL"
    oversized_hole_one_ply: bool = False          # سوراخ بزرگ‌شده در یک لایه -> اجباراً لغزش بحرانی (بند 10-3-2-11-2-الف)
    slip_surface_class: str = "A"                 # "A" (mu=0.30) | "B" (mu=0.50)
    electrode_grade: str = "E70"                  # "E60" | "E70" | "E80" (در سیستم لرزه‌ای E70/E80 الزامی)
    plate_steel: str = "ST37"                     # "ST37" | "ST52"
    omega_0: float = 2.0                          # ضریب اضافه‌مقاومت استاندارد ۲۸۰۰
    k_brace: float = 1.0                          # ضریب طول مؤثر مهاربند (مبحث ۱۰: 1.0، در ضربدری 0.5*L)
    k_gusset: float = 0.65                        # ضریب کمانش ورق گاست به روش تورنتون (0.5..0.65)
    apply_richard_1_4: bool = True                # ضریب 1.4 ریچارد برای جوش گاست به تیر (AISC / اصغری ص۱۹۱)
    enforce_2t_clearance: bool = True             # رعایت خط آزاد خمش 2t برای کمانش خارج از صفحه (شکل 10-3-4-2-3)
    use_2t_weld_exception: bool = True            # استفاده از تبصره بند 10-3-4-2-6-3-ت هنگام تأمین 2t
    allow_vub_reduction: bool = False             # کاهش ΔVub و انتقال آن به ستون (اصغری مثال ۱۶-۲۵ حالت پ)
    vub_reduction_ratio: float = 0.0              # 0.0 تا 1.0
    is_tension_only_brace: bool = False           # فقط در OCBF/NON_SEISMIC مجاز؛ در SCBF ممنوع (بند 10-3-4-2-4-4)
    design_on_capacity_if_no_forces: bool = True  # اگر نیروی تحلیل صفر باشد از ظرفیت عضو استفاده شود
    auto_upgrade_st52: bool = True                # ارتقای خودکار فولاد ورق گاست به ST52 در مهاربندهای فوق‌سنگین
    available_plates_mm: List[float] = field(
        default_factory=lambda: [8.0, 10.0, 12.0, 15.0, 20.0, 25.0, 30.0, 35.0, 40.0, 45.0, 50.0]
    )

    # بازنویسی دستی مهندس (0 = خودکار) — آماده برای ویرایش تکی منوی ۷ و فاز ۸-۵ تیپ‌بندی روی پلان
    override_t_gusset_mm: float = 0.0
    override_L_beam_mm: float = 0.0
    override_L_col_mm: float = 0.0
    override_weld_brace_aw_mm: float = 0.0
    override_weld_brace_L_mm: float = 0.0
    override_weld_beam_aw_mm: float = 0.0
    override_weld_col_aw_mm: float = 0.0
    override_bolt_name: str = ""
    override_bolt_rows_flange: int = 0
    override_bolt_rows_web: int = 0
    override_col_bolt_rows: int = 0

    @classmethod
    def from_dict(cls, d: Optional[Dict[str, Any]]) -> "BracingDesignConfig":
        if not d:
            return cls()
        kw = {}
        for fn in cls.__dataclass_fields__:
            if fn in d and d[fn] is not None:
                kw[fn] = d[fn]
        return cls(**kw)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


# ==============================================================================
# ۲. توابع پایه: مقاومت فشاری، جدول ۱۰-۳-۲-۱ (Ry/Rt)، فشردگی جدول ۱۰-۳-۲-۴ و کنترل عضو
# ==============================================================================
def compute_fcr_compression(fy: float, e: float, kl_over_r: float, gusset_rule_25: bool = False) -> float:
    """
    تنش بحرانی کمانش خمشی Fcr (هم‌واحد با fy و e) مطابق بند ۱۰-۲-۴ مبحث ۱۰.
    در صورت gusset_rule_25=True (اصغری روابط ۱۵-۷۷ تا ۱۵-۷۹): اگر KL/r ≤ 25 => Fcr = Fy.
    """
    slend = max(1e-3, float(kl_over_r))
    if gusset_rule_25 and slend <= 25.0:
        return fy
    fe = (math.pi ** 2) * e / (slend ** 2)
    if slend <= 4.71 * math.sqrt(e / max(1e-6, fy)):
        return (0.658 ** (fy / max(1e-6, fe))) * fy
    return 0.877 * fe


def get_mabhas10_ry_rt(sec: Optional[SectionGeometry], mat: Optional[MaterialProps] = None) -> Tuple[float, float, str]:
    """
    مقادیر دقیق Ry و Rt مطابق جدول ۱۰-۳-۲-۱ مبحث دهم (ویرایش ۱۴۰۱):
      • مقاطع لوله‌ای و قوطی‌شکل نوردشده (HSS / PIPE / TUBE): Ry = 1.25, Rt = 1.10
      • سایر مقاطع نوردشده I، H، ناودانی، سپری و نبشی (IPE/IPB/UNP/L): Ry = 1.20, Rt = 1.10
      • مقاطع ساخته‌شده از ورق، ورق‌ها و تسمه‌ها (PG/BOX ساخته‌شده/PLATE): Ry = 1.15, Rt = 1.10
    """
    if sec is None:
        return (1.15, 1.10, "ورق / ساخته‌شده")
    nm = (sec.name or "").upper()
    fam = (sec.shape_family or "I").upper()
    if fam == "PIPE" or nm.startswith(("PIPE", "HSS", "TUBE", "CHS", "SHS", "RHS")):
        return (1.25, 1.10, "لوله‌ای / قوطی نوردشده (جدول ۱۰-۳-۲-۱)")
    if nm.startswith(("IPE", "IPB", "HEA", "HEB", "HEM", "INP", "UNP", "UPN", "2UNP", "2IPE", "W", "L", "2L", "T")):
        return (1.20, 1.10, "پروفیل نوردشده (جدول ۱۰-۳-۲-۱)")
    if fam in ("BOX", "CRS", "CRS_ASYM", "RECT") or nm.startswith(("BOX", "CFT", "PG", "PL", "BUILT")):
        return (1.15, 1.10, "مقطع ساخته‌شده از ورق (جدول ۱۰-۳-۲-۱)")
    if mat is not None and mat.ry > 1.0:
        return (round(float(mat.ry), 2), round(float(mat.rt), 2), "مشخصات متریال مدل")
    return (1.15, 1.10, "پیش‌فرض ساخته‌شده (جدول ۱۰-۳-۲-۱)")


def _get_brace_mat(brace: BraceData, params: DesignParameters) -> MaterialProps:
    if brace.material is not None:
        return brace.material
    ry, rt, _ = get_mabhas10_ry_rt(brace.section, None)
    return MaterialProps(
        name=params.plate_material_name,
        fy=params.plate_fy_mpa * 1000.0,
        fu=params.plate_fu_mpa * 1000.0,
        efy=params.plate_fy_mpa * ry * 1000.0,
        efu=params.plate_fu_mpa * rt * 1000.0,
    )


def _electrode_fue_mpa(grade: str) -> Tuple[str, float]:
    g = str(grade or "E70").strip().upper()
    if g.startswith("E60"):
        return "E60", 420.0   # مطابق اصغری (420 MPa) / جدول 10-2-9
    if g.startswith("E80"):
        return "E80", 550.0   # مطابق جدول 10-3-2-2
    return "E70", 490.0       # مطابق جدول 10-3-2-2 (حداقل 490 MPa)


def _plate_fy_fu_mpa(plate_steel: str, params: DesignParameters) -> Tuple[str, float, float, float, float]:
    ps = str(plate_steel or "").strip().upper()
    if "52" in ps or "355" in ps:
        return "ST52", 360.0, 520.0, 1.15, 1.10
    if "37" in ps or "235" in ps:
        return "ST37", 240.0, 370.0, 1.15, 1.10
    fy = float(params.plate_fy_mpa or 240.0)
    fu = float(params.plate_fu_mpa or 370.0)
    return ("ST52" if fy >= 320.0 else "ST37"), fy, fu, 1.15, 1.10


def _snap_plate_mm(req_mm: float, avail_mm: Sequence[float], lo_mm: float = 8.0) -> float:
    choices = sorted(float(x) for x in (avail_mm or [8, 10, 12, 15, 20, 25, 30, 35, 40, 45, 50]))
    target = max(lo_mm, float(req_mm))
    for c in choices:
        if c >= target - 1e-6:
            return c
    return choices[-1]


def _min_fillet_weld_mm(t_thin_mm: float, t_thick_mm: float) -> float:
    t_ref = min(float(t_thin_mm), float(t_thick_mm))
    if t_ref <= 6.0:
        return 3.0
    if t_ref <= 12.0:
        return 5.0
    if t_ref <= 20.0:
        return 6.0
    return 8.0


def _extract_brace_etabs_forces_kN(brace: BraceData, omega_0: float = 2.0, is_multi_tiered: bool = False) -> Dict[str, float]:
    """استخراج بیشینه نیروی کششی و فشاری مهاربند از ETABS (متعارف LRFD و تشدیدیافته Ω0E)."""
    max_t_lrfd = 0.0
    max_c_lrfd = 0.0
    max_t_om = 0.0
    max_c_om = 0.0
    has_om_combo = False
    for cname, sf in (brace.forces_by_combo or {}).items():
        cn_u = cname.upper()
        p_arr = getattr(sf, "p", None)
        if isinstance(p_arr, (list, tuple)) and p_arr:
            p_vals = [float(x or 0.0) for x in p_arr]
        else:
            p_vals = [float(getattr(sf, "p_i", 0.0) or 0.0), float(getattr(sf, "p_mid", 0.0) or 0.0), float(getattr(sf, "p_j", 0.0) or 0.0)]
        pt = max(0.0, max(p_vals))
        pc = max(0.0, -min(p_vals))
        is_om = any(k in cn_u for k in ("OMEGA", "OM_", "TASH", "EMH", "OVER", "Ω"))
        if is_om:
            has_om_combo = True
            max_t_om = max(max_t_om, pt)
            max_c_om = max(max_c_om, pc)
        else:
            max_t_lrfd = max(max_t_lrfd, pt)
            max_c_lrfd = max(max_c_lrfd, pc)
    om_fac = float(omega_0 or 2.0) * (1.5 if is_multi_tiered else 1.0)
    if not has_om_combo:
        max_t_om = max_t_lrfd * om_fac
        max_c_om = max_c_lrfd * om_fac
    elif is_multi_tiered:
        max_t_om *= 1.5
        max_c_om *= 1.5
    return {
        "T_lrfd_kN": round(max_t_lrfd, 2),
        "C_lrfd_kN": round(max_c_lrfd, 2),
        "T_omega_kN": round(max_t_om, 2),
        "C_omega_kN": round(max_c_om, 2),
        "has_analysis_forces": (max_t_lrfd > 1.0 or max_c_lrfd > 1.0 or max_t_om > 1.0 or max_c_om > 1.0),
    }


def check_brace_seismic_member(
    brace: BraceData,
    cfg: BracingDesignConfig,
    params: DesignParameters,
    is_chevron: bool = False,
    is_x_brace: bool = False,
) -> Dict[str, Any]:
    """
    ممیزی کامل عضو مهاربند مطابق مبحث ۱۰ (۱۴۰۱):
      • فشردگی لرزه‌ای جدول ۱۰-۳-۲-۴ (λhd در SCBF، λmd در OCBF/EBF با Ry·Fy)
      • محدودیت نسبت لاغری KL/r (SCBF ≤ 200، شورون OCBF ≤ 4√(E/Fy))
      • بررسی ممنوعیت کششی‌تنها در SCBF (۱۰-۳-۴-۲-۴-۴)
      • بررسی مقطع سنگین و الزام آزمایش شارپی 27J@20°C (۱۰-۳-۲-۱-۵)
      • ضوابط بست‌ها / لقمه‌ها در مهاربندهای دوبل (۱۰-۳-۴-۲-۵-۲-ب)
      • طول ناحیه حفاظت‌شده (۱۰-۳-۴-۲-۵-۳)
    """
    sec = brace.section
    if sec is None or sec.area <= 0:
        return {"is_ok": False, "checks": [], "warnings": ["مقطع مهاربند فاقد هندسه معتبر است."]}

    sys_u = str(cfg.seismic_system or "SCBF").upper()
    mat = _get_brace_mat(brace, params)
    ry, rt, ry_src = get_mabhas10_ry_rt(sec, mat)
    fy_mpa = mat.fy_mpa
    fu_mpa = mat.fu_mpa
    e_mpa = mat.e / 1000.0
    ry_fy = ry * fy_mpa
    root_efy = math.sqrt(e_mpa / max(1.0, ry_fy))

    fam = (sec.shape_family or "I").upper()
    nm = (sec.name or "").upper()
    d_mm = max(20.0, sec.d * 1000.0)
    bf_mm = max(20.0, (sec.bf if sec.bf > 0 else sec.d) * 1000.0)
    tf_mm = max(2.0, sec.tf * 1000.0)
    tw_mm = max(2.0, (sec.tw if sec.tw > 0 else sec.tf) * 1000.0)
    is_double = nm.startswith(("2L", "2UNP", "2UPN", "2IPE", "2C", "DOUBLE"))

    # ۱) نسبت لاغری KL/r
    r_min_m = min(x for x in (sec.r22, sec.r33) if x > 1e-6) if (sec.r22 > 0 or sec.r33 > 0) else max(0.015, 0.25 * min(sec.d, sec.bf or sec.d))
    k_eff = 0.5 * cfg.k_brace if is_x_brace else cfg.k_brace
    L_eff_m = k_eff * max(0.5, float(brace.length_geom or 4.0))
    kl_r = L_eff_m / max(1e-5, r_min_m)

    checks: List[CheckItem] = []
    warnings: List[str] = []

    # کنترل نسبت تنش مصالح لرزه‌ای (بند ۱۰-۳-۲-۱-۱)
    if sys_u in ("SCBF", "EBF"):
        if fy_mpa > 355.0 + 1e-3 and fy_mpa <= 360.5:
            warnings.append("فولاد ST52 (Fy=360 MPa)؛ مطابق بند ۱۰-۳-۲-۱-۱ برای اعضای شکل‌پذیر ویژه سقف 355 MPa (S355) کنترل شود.")
        elif fy_mpa > 360.5:
            checks.append(CheckItem("سقف تنش تسلیم فولاد مهاربند (بند ۱۰-۳-۲-۱-۱)", "10-3-2-1-1", round(fy_mpa, 1), 355.0, "MPa"))
        if fy_mpa / max(1.0, fu_mpa) > 0.80:
            checks.append(CheckItem("نسبت Fy/Fu ≤ 0.80 (بند ۱۰-۳-۲-۱-۱)", "10-3-2-1-1", round(fy_mpa / fu_mpa, 3), 0.80, "-"))
    elif sys_u == "OCBF":
        if fy_mpa > 460.0:
            checks.append(CheckItem("سقف تنش تسلیم فولاد مهاربند OCBF", "10-3-2-1-1", round(fy_mpa, 1), 460.0, "MPa"))

    # ۲) کنترل لاغری
    if sys_u == "SCBF":
        checks.append(CheckItem("محدودیت نسبت لاغری مهاربند ویژه (KL/r ≤ 200)", "10-3-4-2-5-2-الف", round(kl_r, 1), 200.0, "-"))
        if cfg.is_tension_only_brace:
            checks.append(CheckItem("ممنوعیت طراحی کششی‌تنها در SCBF", "10-3-4-2-4-4", 1.0, 0.0, "-", "در SCBF مجاز نیست", passed=False))
    elif sys_u == "OCBF" and is_chevron:
        lim_chev = round(4.0 * math.sqrt(e_mpa / max(1.0, fy_mpa)), 1)
        checks.append(CheckItem("محدودیت لاغری مهاربند شورون OCBF (KL/r ≤ 4√(E/Fy))", "10-3-4-1-5-2", round(kl_r, 1), lim_chev, "-"))
    else:
        checks.append(CheckItem("نسبت لاغری مهاربند (KL/r ≤ 200 توصیه‌شده)", "10-2-4", round(kl_r, 1), 200.0 if not cfg.is_tension_only_brace else 300.0, "-"))

    # ۳) فشردگی لرزه‌ای جدول ۱۰-۳-۲-۴ (در OCBF کششی‌تنها با KL/r >= 200 معاف است!)
    exempt_compact = (sys_u == "OCBF" and cfg.is_tension_only_brace and kl_r >= 200.0) or (sys_u == "NON_SEISMIC")
    if not exempt_compact:
        is_hd = (sys_u == "SCBF")
        lvl_lbl = "λhd (شکل‌پذیری زیاد)" if is_hd else "λmd (شکل‌پذیری متوسط)"
        if fam == "PIPE" or nm.startswith(("PIPE", "CHS")):
            dt = d_mm / max(1.0, tw_mm)
            lim = (0.053 if is_hd else 0.062) * (e_mpa / max(1.0, ry_fy))
            checks.append(CheckItem(f"فشردگی لرزه‌ای لوله (D/t ≤ {lvl_lbl})", "جدول 10-3-2-4 (ردیف 11)", round(dt, 2), round(lim, 2), "-"))
        elif fam == "BOX" or nm.startswith(("BOX", "HSS", "SHS", "RHS", "CFT")):
            b_clear = max(10.0, max(d_mm, bf_mm) - 2.0 * max(tf_mm, tw_mm))
            bt = b_clear / max(1.0, min(tf_mm, tw_mm))
            if "CFT" in nm:
                lim = (1.40 if is_hd else 2.26) * root_efy
                ref = "جدول 10-3-2-4 (ردیف 12)"
            else:
                lim = (0.65 if is_hd else 0.76) * root_efy
                ref = "جدول 10-3-2-4 (ردیف 3)"
            checks.append(CheckItem(f"فشردگی لرزه‌ای جداره باکس/قوطی (b/t ≤ {lvl_lbl})", ref, round(bt, 2), round(lim, 2), "-"))
        elif fam in ("ANGLE", "L") or nm.startswith(("L", "2L")):
            bt = max(d_mm, bf_mm) / max(1.0, min(tf_mm, tw_mm))
            lim = (0.30 if is_hd else 0.38) * root_efy
            checks.append(CheckItem(f"فشردگی لرزه‌ای ساق نبشی (b/t ≤ {lvl_lbl})", "جدول 10-3-2-4 (ردیف 1)", round(bt, 2), round(lim, 2), "-"))
        else:
            # I / H / UNP / 2UNP
            bf_flange = bf_mm if ("UNP" in nm or "UPN" in nm or fam == "CHANNEL") else (0.5 * bf_mm)
            lam_f = bf_flange / max(1.0, tf_mm)
            lim_f = (0.30 if is_hd else 0.38) * root_efy
            hw_mm = max(10.0, d_mm - 2.0 * tf_mm)
            lam_w = hw_mm / max(1.0, tw_mm)
            lim_w = 1.49 * root_efy
            checks.append(CheckItem(f"فشردگی لرزه‌ای بال مهاربند (b/t ≤ {lvl_lbl})", "جدول 10-3-2-4 (ردیف 1)", round(lam_f, 2), round(lim_f, 2), "-"))
            checks.append(CheckItem("فشردگی لرزه‌ای جان مهاربند (h/tw ≤ 1.49√(E/RyFy))", "جدول 10-3-2-4 (ردیف 4)", round(lam_w, 2), round(lim_w, 2), "-"))

    # ۴) کنترل مقطع سنگین و الزام شارپی (بند ۱۰-۳-۲-۱-۵)
    is_rolled = (ry >= 1.19)
    max_t_mm = max(tf_mm, tw_mm)
    charpy_req = (is_rolled and max_t_mm >= 40.0) or ((not is_rolled) and max_t_mm >= 50.0)
    if charpy_req and sys_u != "NON_SEISMIC":
        warnings.append(f"مقطع سنگین (t={max_t_mm:.0f}mm — بند ۱۰-۳-۲-۱-۵): آزمایش طاقت شارپی حداقل 27J در 20°C الزامی است.")

    # ۵) ضابطه بست‌ها / لقمه‌ها در مهاربندهای دوبل (بند ۱۰-۳-۴-۲-۵-۲-ب)
    stitch_info: Dict[str, Any] = {"needed": False}
    if is_double:
        r_single_mm = max(8.0, 0.28 * min(bf_mm, d_mm))
        a_max_mm = max(250.0, min(1000.0, round_down_mm(0.4 * kl_r * r_single_mm / 1000.0, 10.0) * 1000.0))
        L_half_clear_mm = (0.5 * L_eff_m * 1000.0) if is_x_brace else (L_eff_m * 1000.0)
        n_stitches = max(2, int(math.ceil(L_half_clear_mm / max(150.0, a_max_mm))) - 1)
        if n_stitches % 2 == 1:
            n_stitches += 1  # جلوگیری از افتادن بست در وسط دهانه (ممنوعیت در L/4 میانی!)
        t_one_kN = 0.5 * 0.9 * fy_mpa * (sec.area * 1e6) / 1000.0
        stitch_info = {
            "needed": True,
            "a_max_mm": round(a_max_mm, 0),
            "min_count": n_stitches,
            "forbidden_middle_zone_mm": round(0.25 * L_half_clear_mm, 0),
            "required_total_shear_kN": round(t_one_kN, 1),
            "note": f"حداقل {n_stitches} بست با حداکثر فاصله {a_max_mm:.0f}mm (ممنوع در {0.25*L_half_clear_mm:.0f}mm میانی؛ جمع برش ≥ {t_one_kN:.0f} kN).",
        }

    # ۶) نواحی حفاظت‌شده (بند ۱۰-۳-۴-۲-۵-۳)
    prot_zones = {
        "end_zone_mm": round(d_mm, 0),
        "middle_zone_mm": round(0.25 * max(0.5, float(brace.length_geom or 4.0)) * 1000.0, 0),
        "includes_gussets": True,
    }

    return {
        "brace_name": brace.name,
        "brace_label": brace.label,
        "story": brace.story,
        "section_name": brace.section_name,
        "ry": ry,
        "rt": rt,
        "ry_source": ry_src,
        "kl_over_r": round(kl_r, 1),
        "charpy_required": charpy_req,
        "stitch_info": stitch_info,
        "protected_zones": prot_zones,
        "is_ok": all(c.is_ok for c in checks),
        "checks": checks,
        "warnings": warnings,
    }


# ==============================================================================
# ۳. روش نیروی یکنواخت (UFM — اصغری ۱۵-۱۲-۲-۲-۳ و مثال‌های ۱۶-۲۵ و ۱۶-۲۶)
# ==============================================================================
@dataclass
class UFMForceResult:
    """نیروهای فصل مشترک گاست-تیر، گاست-ستون و انتقال به اتصال تیر-ستون به روش UFM."""
    method: str                          # "UFM" | "UFM_REDUCED_VUB" | "FORCE_DECOMPOSITION" | "BEAM_ONLY_UFM"
    pu_kN: float
    theta_from_vert_deg: float
    eb_mm: float
    ec_mm: float
    alpha_bar_mm: float
    beta_bar_mm: float
    alpha_mm: float
    beta_mm: float
    r_mm: float
    Huc_kN: float
    Vuc_kN: float
    Puc_kN: float
    Hub_kN: float
    Vub_kN: float
    Mub_kNm: float
    Pub_kN: float
    R_beam_col_kN: float                 # R'u = Rub + Vub (برای اتصال تیر به ستون)
    N_beam_col_kN: float                 # N'u = Pu·sin(θ) - Hub (= Huc)
    M_beam_col_kNm: float = 0.0          # در حالت غیرهمگرا (مثال ۱۶-۲۵ حالت ب): Hub·eb

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def compute_ufm_forces(
    pu_kN: float,
    theta_from_vert_deg: float,
    eb_mm: float,
    ec_mm: float,
    alpha_bar_mm: float,
    beta_bar_mm: float,
    rub_beam_kN: float = 0.0,
    is_concurrent: bool = True,
    beam_only: bool = False,
    vub_reduction_ratio: float = 0.0,
) -> UFMForceResult:
    """
    محاسبه دقیق نیروهای وجوه ورق گاست مطابق روش نیروی یکنواخت (UFM — اصغری ۱۵-۱۲-۲-۲-۳ و ۱۶-۲۵ / ۱۶-۲۶).
      • theta_from_vert_deg: زاویه محور مهاربند نسبت به محور قائم ستون (θ)
      • اگر is_concurrent=False (محور مهاربند از W.P عبور نکند -> حالت ب مثال ۱۶-۲۵): روش تجزیه نیروها
      • اگر beam_only=True (β=0 -> حالت ت مثال ۱۶-۲۵ یا شورون روی تیر): اتصال صرف به بال تیر
      • اگر vub_reduction_ratio > 0 (حالت پ مثال ۱۶-۲۵): کاهش ΔVub از تیر و انتقال به ستون + Mub
    """
    th = max(12.0, min(78.0, float(theta_from_vert_deg or 45.0)))
    th_rad = math.radians(th)
    tan_th = math.tan(th_rad)
    eb = max(0.0, float(eb_mm))
    ec = max(0.0, float(ec_mm))
    abar = max(50.0, float(alpha_bar_mm))
    bbar = 0.0 if beam_only else max(0.0, float(beta_bar_mm))
    P = abs(float(pu_kN))

    if not is_concurrent:
        # حالت ب مثال ۱۶-۲۵: روش تجزیه نیروها
        Hu = P * math.sin(th_rad)
        Vu = P * math.cos(th_rad)
        M_bc = Hu * eb * 1e-3
        return UFMForceResult(
            method="FORCE_DECOMPOSITION", pu_kN=round(P, 2), theta_from_vert_deg=round(th, 2),
            eb_mm=round(eb, 1), ec_mm=round(ec, 1), alpha_bar_mm=round(abar, 1), beta_bar_mm=round(bbar, 1),
            alpha_mm=round(abar, 1), beta_mm=round(bbar, 1), r_mm=round(math.hypot(ec + abar, eb + bbar), 2),
            Huc_kN=0.0, Vuc_kN=round(Vu, 2), Puc_kN=round(Vu, 2),
            Hub_kN=round(Hu, 2), Vub_kN=0.0, Mub_kNm=0.0, Pub_kN=round(Hu, 2),
            R_beam_col_kN=round(rub_beam_kN, 2), N_beam_col_kN=0.0, M_beam_col_kNm=round(M_bc, 2),
        )

    beta = bbar
    alpha = eb * tan_th - ec + beta * tan_th
    if alpha < 10.0:
        # اگر ستون خیلی عمیق باشد و α منفی شود، α را مساوی ᾱ گذاشته و β را حل می‌کنیم
        alpha = abar
        beta = max(0.0, (alpha + ec) / max(1e-6, tan_th) - eb)
    r = max(10.0, math.hypot(ec + alpha, eb + beta))

    Huc = (ec / r) * P
    Vuc = (beta / r) * P
    Hub = (alpha / r) * P
    Vub = (eb / r) * P
    Mub = Vub * (alpha - abar) * 1e-3

    method_lbl = "BEAM_ONLY_UFM" if beam_only else "UFM"
    dv_ratio = max(0.0, min(1.0, float(vub_reduction_ratio or 0.0)))
    if (not beam_only) and dv_ratio > 1e-4 and Vub > 0.0:
        dV = dv_ratio * Vub
        Vub = Vub - dV
        Vuc = Vuc + dV
        Mub = (dV * alpha + Vub * (alpha - abar)) * 1e-3
        method_lbl = "UFM_REDUCED_VUB"

    Puc = math.hypot(Huc, Vuc)
    Pub = math.hypot(Hub, Vub)
    R_bc = rub_beam_kN + Vub
    N_bc = max(0.0, P * math.sin(th_rad) - Hub)

    return UFMForceResult(
        method=method_lbl, pu_kN=round(P, 2), theta_from_vert_deg=round(th, 2),
        eb_mm=round(eb, 1), ec_mm=round(ec, 1), alpha_bar_mm=round(abar, 1), beta_bar_mm=round(bbar, 1),
        alpha_mm=round(alpha, 2), beta_mm=round(beta, 2), r_mm=round(r, 2),
        Huc_kN=round(Huc, 2), Vuc_kN=round(Vuc, 2), Puc_kN=round(Puc, 2),
        Hub_kN=round(Hub, 2), Vub_kN=round(Vub, 2), Mub_kNm=round(Mub, 2), Pub_kN=round(Pub, 2),
        R_beam_col_kN=round(R_bc, 2), N_beam_col_kN=round(N_bc, 2), M_beam_col_kNm=0.0,
    )


def compute_chevron_gusset_forces(
    t_req_kN: float,
    c_req_kN: float,
    theta_from_vert_deg: float,
    eb_mm: float,
    L_beam_mm: float,
    rub_beam_kN: float = 0.0,
    seismic_system: str = "SCBF",
    wp_at_beam_flange: bool = True,
) -> UFMForceResult:
    """
    محاسبه نیروهای فصل مشترک ورق گاست شورون (دو مهاربند متقارن روی وسط تیر — AISC DG29 / مبحث ۱۰ بند ۱۰-۳-۴-۲-۴-۲):
      • حالت ۱ (پیش از کمانش): H1 = (T + C)·sin(θ) ، V1 = |T - C|·cos(θ)
      • حالت ۲ (پس از کمانش): H2 = (T + 0.3·C)·sin(θ) ، V2 = |T - 0.3·C|·cos(θ)
      • نقطه کار (W.P.) مطابق بند ۱۰-۳-۴-۲-۲ (خروج از مرکزیت < db مجاز است) روی وجه بال تیر قرار می‌گیرد
        بنابراین لنگر مصنوعی روی جوش گاست به تیر حذف می‌شود (Mub = 0).
    """
    th = max(12.0, min(78.0, float(theta_from_vert_deg or 45.0)))
    th_rad = math.radians(th)
    s_th, c_th = math.sin(th_rad), math.cos(th_rad)
    T = abs(float(t_req_kN))
    C = abs(float(c_req_kN))
    sys_u = str(seismic_system or "SCBF").upper()

    # حالت پیش از کمانش و پس از کمانش
    H1, V1 = (T + C) * s_th, abs(T - C) * c_th
    P1 = math.hypot(H1, V1)
    if sys_u in ("SCBF", "OCBF"):
        H2, V2 = (T + 0.30 * C) * s_th, abs(T - 0.30 * C) * c_th
        P2 = math.hypot(H2, V2)
    else:
        H2, V2, P2 = H1, V1, P1

    if P2 > P1:
        Hub, Vub, Pub = H2, V2, P2
        m_tag = "CHEVRON_POST_BUCKLING"
    else:
        Hub, Vub, Pub = H1, V1, P1
        m_tag = "CHEVRON_PRE_BUCKLING"

    Mub = 0.0 if wp_at_beam_flange else (Hub * float(eb_mm) * 1e-3)
    abar = 0.5 * max(200.0, float(L_beam_mm))
    return UFMForceResult(
        method=m_tag,
        pu_kN=round(max(T, C), 2),
        theta_from_vert_deg=round(th, 2),
        eb_mm=round(float(eb_mm), 1),
        ec_mm=0.0,
        alpha_bar_mm=round(abar, 1),
        beta_bar_mm=0.0,
        alpha_mm=round(abar, 1),
        beta_mm=0.0,
        r_mm=round(max(100.0, abar), 2),
        Huc_kN=0.0, Vuc_kN=0.0, Puc_kN=0.0,
        Hub_kN=round(Hub, 2), Vub_kN=round(Vub, 2),
        Mub_kNm=round(Mub, 2), Pub_kN=round(Pub, 2),
        R_beam_col_kN=round(rub_beam_kN + 0.5 * Vub, 2),
        N_beam_col_kN=round(0.5 * Hub, 2),
        M_beam_col_kNm=round(Hub * float(eb_mm) * 1e-3, 2) if wp_at_beam_flange else 0.0,
    )


# ==============================================================================
# ۴. محاسبه مقاومت موردنیاز اتصال مهاربند بر حسب سیستم لرزه‌ای (بندهای ۱۰-۳-۴)
# ==============================================================================
def compute_brace_connection_demands(
    brace: BraceData,
    cfg: BracingDesignConfig,
    params: DesignParameters,
    is_x_brace: bool = False,
    ebf_link_vn_kN: float = 0.0,
    ebf_link_is_box: bool = False,
) -> Dict[str, Any]:
    """
    تعیین دقیق نیروهای طراحی اتصال مهاربند و ضرایب φ مطابق بند ۱۰-۳-۲-۴-۵-ب و فصل ۱۰-۳-۴ مبحث دهم:
      • SCBF: T_req = Ry·Fy·Ag | C_req = min(1.14·Fcre·Ag, Ry·Fy·Ag) | E_cl -> φ_y=1.0, φ_r=0.90
      • OCBF: min(Ω0E [یا 1.5Ω0E در چندردیفی], Ry·Fy·Ag) در کشش و min(Ω0E, 1.1·Fcre·Ag, Ry·Fy·Ag) در فشار | φ_y=0.90, φ_r=0.75
      • EBF: max(تحلیل, 1.25·Ry·Vn/cosθ برای I یا 1.4·Ry·Vn/cosθ برای باکس) | E_cl -> φ_y=1.0, φ_r=0.90
      • NON_SEISMIC: نیروی تحلیل LRFD (یا ظرفیت اسمی در نبود نیرو) | φ_y=0.90, φ_r=0.75
    """
    sec = brace.section
    assert sec is not None and sec.area > 0
    mat = _get_brace_mat(brace, params)
    ry, rt, ry_src = get_mabhas10_ry_rt(sec, mat)
    sys_u = str(cfg.seismic_system or "SCBF").upper()
    ag = sec.area  # m²

    r_min = min(x for x in (sec.r22, sec.r33) if x > 1e-6) if (sec.r22 > 0 or sec.r33 > 0) else 0.05
    k_eff = (0.5 * cfg.k_brace) if is_x_brace else cfg.k_brace
    kl_r = (k_eff * max(0.5, float(brace.length_geom or 4.0))) / max(1e-5, r_min)

    fcr_nom = compute_fcr_compression(mat.fy, mat.e, kl_r)
    fcre = compute_fcr_compression(ry * mat.fy, mat.e, kl_r)

    t_exp = ry * mat.fy * ag
    c_scbf = min(1.14 * fcre * ag, t_exp)
    c_ocbf = min(1.10 * fcre * ag, t_exp)
    t_nom_lrfd = 0.90 * mat.fy * ag
    c_nom_lrfd = 0.90 * fcr_nom * ag
    mp_brace = mat.fy * (sec.z22 if sec.z22 > 0 else (sec.z33 if sec.z33 > 0 else 0.25 * ag * sec.d))

    ef = _extract_brace_etabs_forces_kN(brace, omega_0=cfg.omega_0, is_multi_tiered=cfg.is_multi_tiered)
    uses_ecl_phi = False
    src_note = ""

    if sys_u == "SCBF":
        t_req = t_exp
        c_req = c_scbf
        uses_ecl_phi = True
        src_note = f"SCBF ظرفیت‌محور بند ۱۰-۳-۴-۲-۶-۳ (Ry={ry:.2f} | E_cl => φy=1.0, φr=0.90)"
    elif sys_u == "OCBF":
        if ef["has_analysis_forces"]:
            t_req = min(ef["T_omega_kN"], t_exp) if ef["T_omega_kN"] > 1.0 else min(ef["C_omega_kN"], t_exp)
            c_req = min(ef["C_omega_kN"], c_ocbf) if ef["C_omega_kN"] > 1.0 else min(t_req, c_ocbf)
            src_note = f"OCBF بند ۱۰-۳-۴-۱-۶ (min({'1.5Ω0E' if cfg.is_multi_tiered else 'Ω0E'}, ظرفیت مورد انتظار))"
        else:
            t_req = t_exp
            c_req = c_ocbf
            src_note = "OCBF سقف ظرفیتی (نیروی ETABS موجود نبود)"
        uses_ecl_phi = False
    elif sys_u == "EBF":
        th_v = math.radians(max(15.0, min(75.0, float(brace.angle_deg_vertical or 45.0))))
        fac_ebf = 1.40 if ebf_link_is_box else 1.25
        p_from_link = (fac_ebf * ry * ebf_link_vn_kN / max(0.25, math.cos(th_v))) if ebf_link_vn_kN > 1.0 else 0.0
        p_etabs = max(ef["T_lrfd_kN"], ef["C_lrfd_kN"])
        p_gov = max(p_etabs, p_from_link) if (p_etabs > 1.0 or p_from_link > 1.0) else min(t_exp, 0.85 * c_scbf)
        t_req = p_gov
        c_req = p_gov
        uses_ecl_phi = True
        src_note = f"EBF بند ۱۰-۳-۴-۳-۶-۳ ({fac_ebf:.2f}·Ry·Vn تیر پیوند | E_cl => φy=1.0, φr=0.90)"
    else:
        if ef["has_analysis_forces"]:
            t_req = max(ef["T_lrfd_kN"], 0.1)
            c_req = max(ef["C_lrfd_kN"], 0.1)
            src_note = "غیرلرزه‌ای (نیروی تحلیل LRFD)"
        else:
            t_req = t_nom_lrfd
            c_req = c_nom_lrfd
            src_note = "غیرلرزه‌ای (حداکثر ظرفیت طراحی مقطع — اصغری)"
        uses_ecl_phi = False

    # لنگر خمشی اتصال مهاربند در صورت عدم تأمین فاصله 2t (بند ۱۰-۳-۴-۲-۶-۳-پ)
    m_req_kNm = 0.0
    if sys_u == "SCBF" and (not cfg.enforce_2t_clearance):
        m_req_kNm = 1.1 * ry * mp_brace

    return {
        "seismic_system": sys_u,
        "ry": ry,
        "rt": rt,
        "ry_source": ry_src,
        "kl_over_r": round(kl_r, 1),
        "fcre_mpa": round(fcre / 1000.0, 2),
        "T_req_kN": round(max(10.0, t_req), 2),
        "C_req_kN": round(max(10.0, c_req), 2),
        "M_req_kNm": round(m_req_kNm, 2),
        "P_gov_kN": round(max(10.0, t_req, c_req), 2),
        "T_exp_kN": round(t_exp, 2),
        "C_exp_kN": round(c_scbf, 2),
        "Mp_brace_kNm": round(mp_brace, 2),
        "phi_yield": 1.00 if uses_ecl_phi else 0.90,
        "phi_rupture": 0.90 if uses_ecl_phi else 0.75,
        "uses_ecl_phi": uses_ecl_phi,
        "source": src_note,
        "etabs_forces": ef,
    }


# ==============================================================================
# ۵. تشخیص جامع هر ۵ توپولوژی مهاربند + کنترل تعادل ۳۰–۷۰٪ محورها (۱۰-۳-۴-۲-۴-۱)
# ==============================================================================
@dataclass
class DetectedBracedNode:
    """نقطه تلاقی مهاربند با قاب (سازگار کامل با نسخه قبلی + پوشش هر ۵ توپولوژی)."""
    story: str
    beam_name: str
    beam_label: str
    beam_section: str
    pattern_type: str                 # "CBF_CHEVRON" | "CBF_CHEVRON_V" | "EBF_LINK_CANDIDATE" | "X_CENTER" | "CORNER" | "DIAGONAL_AT_BEAM"
    intersect_point: str
    brace_names: List[str] = field(default_factory=list)
    dist_from_i_m: float = 0.0
    dist_from_j_m: float = 0.0
    col_name: str = ""
    col_label: str = ""
    col_section: str = ""
    link_length_e_m: float = 0.0
    coord_xyz_m: Tuple[float, float, float] = (0.0, 0.0, 0.0)


def detect_braced_bays(snap: StructuralModelSnapshot, tol_m: float = 0.08) -> List[DetectedBracedNode]:
    """شناسایی نقاط اتصال مهاربندها به طول تیرها (شورون ۸ / شورون ۷ / تیر پیوند EBF) — سازگار با کل فراخوان‌های قبلی."""
    if not snap.braces or not snap.beams:
        return []

    # گره‌های بالا و پایین مهاربندها
    braces_at_pt: Dict[str, List[Tuple[str, Tuple[float, float, float], str]]] = {}
    for dname, br in snap.braces.items():
        if br.coord_j[2] >= br.coord_i[2]:
            braces_at_pt.setdefault(br.point_j, []).append((dname, br.coord_j, "TOP"))
            braces_at_pt.setdefault(br.point_i, []).append((dname, br.coord_i, "BOT"))
        else:
            braces_at_pt.setdefault(br.point_i, []).append((dname, br.coord_i, "TOP"))
            braces_at_pt.setdefault(br.point_j, []).append((dname, br.coord_j, "BOT"))

    col_pts = set()
    for col in snap.columns.values():
        col_pts.add(col.point_i)
        col_pts.add(col.point_j)

    detected: List[DetectedBracedNode] = []
    seen_key = set()

    for pt, br_list in braces_at_pt.items():
        if pt in col_pts:
            continue
        px, py, pz = br_list[0][1]
        bnames = list(dict.fromkeys(x[0] for x in br_list))
        ends = {x[2] for x in br_list}

        for bm in snap.beams.values():
            if abs(bm.coord_i[2] - pz) > tol_m and abs(bm.coord_j[2] - pz) > tol_m:
                continue
            xi, yi, _ = bm.coord_i
            xj, yj, _ = bm.coord_j
            vx, vy = xj - xi, yj - yi
            l_xy = math.hypot(vx, vy)
            if l_xy < 0.1:
                continue
            t_param = ((px - xi) * vx + (py - yi) * vy) / (l_xy ** 2)
            proj_x = xi + t_param * vx
            proj_y = yi + t_param * vy
            perp_dist = math.hypot(px - proj_x, py - proj_y)

            if perp_dist <= tol_m and (-0.02 <= t_param <= 1.02):
                key = (bm.name, pt)
                if key in seen_key:
                    continue
                seen_key.add(key)
                di = max(0.0, t_param * l_xy)
                dj = max(0.0, (1.0 - t_param) * l_xy)
                if len(bnames) >= 2:
                    ptype = "CBF_CHEVRON" if "TOP" in ends else "CBF_CHEVRON_V"
                elif bm.point_i == pt or bm.point_j == pt:
                    ptype = "EBF_LINK_CANDIDATE"
                else:
                    ptype = "DIAGONAL_AT_BEAM"

                detected.append(
                    DetectedBracedNode(
                        story=bm.story,
                        beam_name=bm.name,
                        beam_label=bm.label,
                        beam_section=bm.section_name,
                        pattern_type=ptype,
                        intersect_point=pt,
                        brace_names=bnames,
                        dist_from_i_m=round(di, 3),
                        dist_from_j_m=round(dj, 3),
                        coord_xyz_m=(round(px, 3), round(py, 3), round(pz, 3)),
                    )
                )
                break

    return detected


def _seg_3d_intersection(
    p1: Tuple[float, float, float], p2: Tuple[float, float, float],
    p3: Tuple[float, float, float], p4: Tuple[float, float, float],
    tol_m: float = 0.12,
) -> Optional[Tuple[float, float, float]]:
    """تشخیص تقاطع دو پاره‌خط مهاربند ضربدری در فضای سه‌بعدی (بازه داخلی 0.15..0.85)."""
    u = (p2[0] - p1[0], p2[1] - p1[1], p2[2] - p1[2])
    v = (p4[0] - p3[0], p4[1] - p3[1], p4[2] - p3[2])
    w = (p1[0] - p3[0], p1[1] - p3[1], p1[2] - p3[2])
    a = u[0]*u[0] + u[1]*u[1] + u[2]*u[2]
    b = u[0]*v[0] + u[1]*v[1] + u[2]*v[2]
    c = v[0]*v[0] + v[1]*v[1] + v[2]*v[2]
    d = u[0]*w[0] + u[1]*w[1] + u[2]*w[2]
    e = v[0]*w[0] + v[1]*w[1] + v[2]*w[2]
    denom = a * c - b * b
    if abs(denom) < 1e-6:
        return None
    sc = (b * e - c * d) / denom
    tc = (a * e - b * d) / denom
    if not (0.15 <= sc <= 0.85 and 0.15 <= tc <= 0.85):
        return None
    q1 = (p1[0] + sc * u[0], p1[1] + sc * u[1], p1[2] + sc * u[2])
    q2 = (p3[0] + tc * v[0], p3[1] + tc * v[1], p3[2] + tc * v[2])
    dist = math.sqrt((q1[0]-q2[0])**2 + (q1[1]-q2[1])**2 + (q1[2]-q2[2])**2)
    if dist <= tol_m:
        return (0.5*(q1[0]+q2[0]), 0.5*(q1[1]+q2[1]), 0.5*(q1[2]+q2[2]))
    return None


def detect_all_braced_topologies(
    snap: StructuralModelSnapshot,
    story_filter: str = "ALL",
    tol_m: float = 0.08,
) -> Dict[str, Any]:
    """
    شناسایی جامع کل ۵ توپولوژی مهاربند در مدل:
      1. corner_nodes: اتصال گوشه (مهاربند به تقاطع تیر و ستون)
      2. chevron_nodes: شورون ۸ (بالای تیر) و شورون ۷ (پایین تیر)
      3. x_intersections: تقاطع وسط مهاربندهای ضربدری X (هم گره‌دار و هم بدون گره میانی!)
      4. ebf_candidates: تیر پیوندهای EBF (دو مهاربند نزدیک به هم روی یک تیر یا مهاربند واگرا نزدیک ستون)
      5. axis_balance: کنترل توزیع ۳۰٪ تا ۷۰٪ نیروی جانبی در کشش در هر طبقه و محور (بند ۱۰-۳-۴-۲-۴-۱)
    """
    sf = str(story_filter or "ALL").strip().upper()
    valid_braces = [
        b for b in (snap.braces or {}).values()
        if b.section is not None and b.section.area > 0
        and (sf in ("", "ALL") or (b.story or "").upper() == sf)
    ]

    # نگاشت سریع گره به ستون‌ها و تیرها
    pt_to_col: Dict[str, ColumnData] = {}
    for c in (snap.columns or {}).values():
        pt_to_col.setdefault(c.point_i, c)
        pt_to_col.setdefault(c.point_j, c)

    pt_to_beams: Dict[str, List[BeamData]] = {}
    for bm in (snap.beams or {}).values():
        pt_to_beams.setdefault(bm.point_i, []).append(bm)
        pt_to_beams.setdefault(bm.point_j, []).append(bm)

    # الف) تشخیص تقاطع‌های ضربدری X در هر طبقه
    x_intersections: List[Dict[str, Any]] = []
    x_brace_names: set = set()
    by_story_br: Dict[str, List[BraceData]] = {}
    for br in valid_braces:
        by_story_br.setdefault(br.story or "STORY", []).append(br)

    # همچنین تشخیص تقاطع X گره‌دار (۴ مهاربند هم‌صفحه که به یک گره میانی غیرستونی رسیده‌اند)
    pt_braces: Dict[str, List[BraceData]] = {}
    for br in valid_braces:
        pt_braces.setdefault(br.point_i, []).append(br)
        pt_braces.setdefault(br.point_j, []).append(br)

    seen_x_pairs = set()
    for pt, blist in pt_braces.items():
        if pt in pt_to_col or pt in pt_to_beams:
            continue
        if len(blist) == 4:
            # مهاربند ضربدری ۴قطعه در گره وسط
            b_ids = sorted(b.name for b in blist)
            key = tuple(b_ids)
            if key not in seen_x_pairs:
                seen_x_pairs.add(key)
                x_brace_names.update(b_ids)
                crd = blist[0].coord_i if blist[0].point_i == pt else blist[0].coord_j
                x_intersections.append({
                    "story": blist[0].story,
                    "kind": "X_SPLIT_NODE",
                    "point": pt,
                    "coord_xyz_m": [round(crd[0], 3), round(crd[1], 3), round(crd[2], 3)],
                    "brace_names": b_ids,
                    "brace_labels": [b.label for b in blist],
                    "section_name": blist[0].section_name,
                })

    for st, blist in by_story_br.items():
        n = len(blist)
        for i in range(n):
            b1 = blist[i]
            for j in range(i + 1, n):
                b2 = blist[j]
                if b1.point_i in (b2.point_i, b2.point_j) or b1.point_j in (b2.point_i, b2.point_j):
                    continue
                ip = _seg_3d_intersection(b1.coord_i, b1.coord_j, b2.coord_i, b2.coord_j, tol_m=0.14)
                if ip is not None:
                    key = tuple(sorted((b1.name, b2.name)))
                    if key not in seen_x_pairs:
                        seen_x_pairs.add(key)
                        x_brace_names.update(key)
                        x_intersections.append({
                            "story": st,
                            "kind": "X_CROSSING_2SEG",
                            "point": f"X_{b1.label}_{b2.label}",
                            "coord_xyz_m": [round(ip[0], 3), round(ip[1], 3), round(ip[2], 3)],
                            "brace_names": list(key),
                            "brace_labels": [b1.label, b2.label],
                            "section_name": b1.section_name,
                        })

    # ب) تشخیص گره‌های روی تیر (شورون و کاندید EBF)
    mid_nodes = detect_braced_bays(snap, tol_m=tol_m)
    if sf not in ("", "ALL"):
        mid_nodes = [n for n in mid_nodes if (n.story or "").upper() == sf]

    chevron_nodes: List[DetectedBracedNode] = []
    ebf_candidates: List[DetectedBracedNode] = []
    by_beam_diag: Dict[str, List[DetectedBracedNode]] = {}

    for nd in mid_nodes:
        if nd.pattern_type in ("CBF_CHEVRON", "CBF_CHEVRON_V"):
            chevron_nodes.append(nd)
        elif nd.pattern_type == "EBF_LINK_CANDIDATE":
            ebf_candidates.append(nd)
        else:
            by_beam_diag.setdefault(nd.beam_name, []).append(nd)

    # اگر روی یک تیر دو نقطه اتصال تک‌مهاربند به فاصله 0.25..2.5m وجود دارد -> EBF Link میانی!
    for bname, nds in by_beam_diag.items():
        if len(nds) >= 2:
            nds_s = sorted(nds, key=lambda x: x.dist_from_i_m)
            e_gap = abs(nds_s[1].dist_from_i_m - nds_s[0].dist_from_i_m)
            if 0.20 <= e_gap <= 2.60:
                eb = DetectedBracedNode(
                    story=nds_s[0].story, beam_name=bname, beam_label=nds_s[0].beam_label,
                    beam_section=nds_s[0].beam_section, pattern_type="EBF_LINK_CENTER",
                    intersect_point=f"{nds_s[0].intersect_point}-{nds_s[1].intersect_point}",
                    brace_names=list(dict.fromkeys(nds_s[0].brace_names + nds_s[1].brace_names)),
                    dist_from_i_m=nds_s[0].dist_from_i_m, dist_from_j_m=nds_s[1].dist_from_j_m,
                    link_length_e_m=round(e_gap, 3), coord_xyz_m=nds_s[0].coord_xyz_m,
                )
                ebf_candidates.append(eb)
            else:
                chevron_nodes.extend(nds)
        else:
            nd0 = nds[0]
            e_near = min(nd0.dist_from_i_m, nd0.dist_from_j_m)
            if 0.25 <= e_near <= 1.80:
                nd0.pattern_type = "EBF_LINK_SIDE"
                nd0.link_length_e_m = round(e_near, 3)
                ebf_candidates.append(nd0)
            else:
                chevron_nodes.append(nd0)

    # پ) تشخیص اتصالات گوشه (مهاربند به ستون/تیر)
    corner_nodes: List[Dict[str, Any]] = []
    for br in valid_braces:
        ux = br.coord_j[0] - br.coord_i[0]
        uy = br.coord_j[1] - br.coord_i[1]
        uz = br.coord_j[2] - br.coord_i[2]
        lh = math.hypot(ux, uy)
        if lh < 0.05 or abs(uz) < 0.05:
            continue
        for end_tag, pt, crd in (("I", br.point_i, br.coord_i), ("J", br.point_j, br.coord_j)):
            col = pt_to_col.get(pt)
            bms = pt_to_beams.get(pt, [])
            # پیدا کردن هم‌صفحه‌ترین تیر در این گره
            best_bm: Optional[BeamData] = None
            best_dot = 0.5
            for bm in bms:
                bx = bm.coord_j[0] - bm.coord_i[0]
                by = bm.coord_j[1] - bm.coord_i[1]
                bl = math.hypot(bx, by)
                if bl < 0.05:
                    continue
                dot = abs((ux * bx + uy * by) / (lh * bl))
                if dot > best_dot:
                    best_dot = dot
                    best_bm = bm
            if col is not None or best_bm is not None:
                corner_nodes.append({
                    "brace_name": br.name,
                    "brace_label": br.label,
                    "end_tag": end_tag,
                    "story": br.story,
                    "point": pt,
                    "coord_xyz_m": [round(crd[0], 3), round(crd[1], 3), round(crd[2], 3)],
                    "col_name": col.name if col else "",
                    "col_label": col.label if col else "",
                    "col_section": col.section_name if col else "",
                    "beam_name": best_bm.name if best_bm else "",
                    "beam_label": best_bm.label if best_bm else "",
                    "beam_section": best_bm.section_name if best_bm else "",
                    "is_x_brace": br.name in x_brace_names,
                    "topology_kind": "CORNER" if (col is not None and best_bm is not None) else ("COL_ONLY" if col is not None else "BEAM_ONLY"),
                })

    # ت) کنترل تعادل ۳۰٪ تا ۷۰٪ نیروی جانبی در کشش در هر طبقه و محور (بند ۱۰-۳-۴-۲-۴-۱)
    axis_balance: List[Dict[str, Any]] = []
    for st, blist in sorted(by_story_br.items()):
        for axis_lbl, is_x_axis in (("X", True), ("Y", False)):
            pos_cap = 0.0
            neg_cap = 0.0
            cnt_ax = 0
            for br in blist:
                dx = br.coord_j[0] - br.coord_i[0]
                dy = br.coord_j[1] - br.coord_i[1]
                dz = br.coord_j[2] - br.coord_i[2]
                lh = math.hypot(dx, dy)
                if lh < 0.1 or abs(dz) < 0.1:
                    continue
                if is_x_axis and abs(dx) < abs(dy):
                    continue
                if (not is_x_axis) and abs(dy) <= abs(dx):
                    continue
                # بردار واحد از پایین به بالا
                sgn_z = 1.0 if dz >= 0 else -1.0
                dir_h = (dx * sgn_z) if is_x_axis else (dy * sgn_z)
                cos_a = lh / max(0.1, math.hypot(lh, dz))
                cap_h = (br.section.area if br.section else 0.01) * cos_a
                cnt_ax += 1
                if dir_h >= 0:
                    pos_cap += cap_h
                else:
                    neg_cap += cap_h
            tot = pos_cap + neg_cap
            if cnt_ax > 0 and tot > 1e-9:
                pct_pos = 100.0 * pos_cap / tot
                pct_neg = 100.0 * neg_cap / tot
                ok_bal = (30.0 <= pct_pos <= 70.0)
                axis_balance.append({
                    "story": st, "axis": axis_lbl, "brace_count": cnt_ax,
                    "tension_pct_pos_dir": round(pct_pos, 1),
                    "tension_pct_neg_dir": round(pct_neg, 1),
                    "is_ok": ok_bal,
                    "note": "متعادل (۳۰٪ تا ۷۰٪ — بند ۱۰-۳-۴-۲-۴-۱)" if ok_bal else "نامتعادل! سهم کشش خارج از بازه ۳۰٪ تا ۷۰٪ است (بند ۱۰-۳-۴-۲-۴-۱).",
                })

    return {
        "corner_nodes": corner_nodes,
        "chevron_nodes": chevron_nodes,
        "x_intersections": x_intersections,
        "ebf_candidates": ebf_candidates,
        "x_brace_names": sorted(x_brace_names),
        "axis_balance": axis_balance,
    }


# ==============================================================================
# ۶. طراحی جامع اتصال مهاربند و ورق گاست (جوشی و پیچی + UFM + مبحث ۱۰ لرزه‌ای)
# ==============================================================================
@dataclass
class GussetPlateDesignResult:
    """
    خروجی کامل طراحی اتصال مهاربند و ورق گاست (سازگار کامل با نسخه قبلی + تمامی جزئیات UFM، پیچی و لرزه‌ای).
    """
    brace_name: str
    brace_label: str
    story: str
    brace_section: str
    t_demand_kN: float                # نیروی کششی طرح
    c_demand_kN: float                # نیروی فشاری طرح

    weld_lines: int
    weld_aw_mm: float
    weld_length_mm: float
    whitmore_width_mm: float
    gusset_thickness_mm: float
    gusset_length_approx_mm: float
    gusset_width_approx_mm: float
    hinge_clearance_2t_mm: float      # فاصله آزاد خط مفصل خمشی (2*t_g)

    is_ok: bool
    checks: List[CheckItem] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)

    # فیلدهای تکمیلی فاز ۸-۱ (دارای مقدار پیش‌فرض جهت سازگاری ۱۰۰٪ عقب‌رو)
    seismic_system: str = "SCBF"
    conn_method: str = "WELDED"                  # "WELDED" | "BOLTED" | "HYBRID"
    topology_kind: str = "CORNER"                # "CORNER" | "CHEVRON" | "X_CENTER" | "BEAM_ONLY" | "COL_ONLY"
    demand_source: str = ""
    uses_ecl_phi: bool = True
    ry_brace: float = 1.15
    rt_brace: float = 1.10
    plate_steel: str = "ST37"
    electrode_grade: str = "E70"
    theta_from_vert_deg: float = 45.0

    # ابعاد دقیق وجوه گاست (UFM)
    L_beam_mm: float = 500.0
    L_col_mm: float = 400.0
    aw_beam_mm: float = 8.0
    aw_col_mm: float = 8.0
    gusset_to_col_method: str = "WELDED"
    gusset_to_beam_method: str = "WELDED"
    ufm: Dict[str, Any] = field(default_factory=dict)

    # جزئیات پیچی (در صورت BOLTED / HYBRID)
    bolt_grade: str = "10.9"
    bolt_name: str = ""
    bolt_d_mm: float = 0.0
    bolt_mode: str = "BEARING_N"
    flange_angle_spec: str = ""
    flange_bolt_rows: int = 0
    flange_bolt_cols: int = 0
    web_plate_spec: str = ""
    web_bolt_rows: int = 0
    web_bolt_cols: int = 0
    filler_plate_t_mm: float = 0.0
    col_conn_spec: str = ""
    col_bolt_rows: int = 0
    col_t_plate_mm: float = 0.0
    total_bolts_per_conn: int = 0

    # ورق تقویتی انتهای مهاربند در SCBF (شرط Ae >= Ag بند ۱۰-۳-۴-۲-۵-۲-پ)
    needs_net_section_reinf: bool = False
    reinf_plate_spec: str = ""
    shear_lag_U: float = 1.0

    # خلاصه وضعیت و وزن
    weight_steel_kg: float = 0.0
    max_dcr: float = 0.0
    governing_check: str = ""
    member_audit: Dict[str, Any] = field(default_factory=dict)
    is_custom_override: bool = False

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["checks"] = [c.to_dict() for c in self.checks]
        return d


def _calc_bolt_capacities_kN(
    bolt_name: str, bolt_grade: str, bolt_mode: str,
    phi_rupture: float, slip_class: str = "A", oversized_one_ply: bool = False,
) -> Dict[str, float]:
    bcat = BOLT_CATALOG.get(bolt_name, BOLT_CATALOG["M22"])
    bgrd = BOLT_GRADES.get(bolt_grade, BOLT_GRADES["10.9"])
    db = float(bcat["d_mm"])
    dh = float(bcat["hole_ovs_mm"] if oversized_one_ply else bcat["hole_std_mm"])
    dn = dh + 2.0
    ab = 0.25 * math.pi * (db ** 2)
    fnv = float(bgrd["fnv_x_mpa"] if bolt_mode == "BEARING_X" else bgrd["fnv_n_mpa"])
    fnt = float(bgrd["fnt_mpa"])
    phi_rv = phi_rupture * fnv * ab * 1e-3
    phi_rt = phi_rupture * fnt * ab * 1e-3
    tb_key = f"Tb_{bolt_grade}" if f"Tb_{bolt_grade}" in bcat else "Tb_10.9"
    tb = float(bcat.get(tb_key, 176.0))
    mu = 0.50 if str(slip_class).upper() == "B" else 0.30
    hf = 1.0
    phi_slip = 0.85 if oversized_one_ply else 1.00
    phi_rs = phi_slip * mu * 1.13 * hf * tb * 1.0  # per shear plane
    return {
        "d_mm": db, "dh_mm": dh, "dn_mm": dn, "ab_mm2": ab,
        "fnv_mpa": fnv, "fnt_mpa": fnt,
        "phi_rv_1plane_kN": phi_rv,
        "phi_rt_kN": phi_rt,
        "phi_rs_1plane_kN": phi_rs,
        "Tb_kN": tb,
    }


def _block_shear_phi_rn_kN(
    Agv_mm2: float, Anv_mm2: float, Ant_mm2: float,
    fy_mpa: float, fu_mpa: float, phi_rupture: float, ubs: float = 1.0,
) -> float:
    v_term = min(0.6 * fy_mpa * Agv_mm2, 0.6 * fu_mpa * Anv_mm2)
    t_term = ubs * fu_mpa * Ant_mm2
    return phi_rupture * (v_term + t_term) * 1e-3


def _prying_t_req_mm(
    rut_kN: float, ruv_kN: float, binfo: Dict[str, float],
    phi_rupture: float, b_mm: float, a_mm: float, w_pitch_mm: float, fy_mpa: float,
) -> Tuple[float, float, float]:
    """محاسبه ضخامت موردنیاز بال نبشی/ورق سپری تحت عمل اهرمی (اصغری مثال ۱۶-۲۶ ص۱۸۹)."""
    db = binfo["d_mm"]
    ab = binfo["ab_mm2"]
    fnt = binfo["fnt_mpa"]
    fnv = binfo["fnv_mpa"]
    fuv = (ruv_kN * 1000.0) / max(1.0, ab)
    fnt_p = min(fnt, max(0.0, fnt * (1.3 - fuv / max(1.0, phi_rupture * fnv))))
    phi_rnt = phi_rupture * fnt_p * ab * 1e-3
    ap = min(a_mm, 1.25 * b_mm) + 0.5 * db
    bp = max(8.0, b_mm - 0.5 * db)
    delta = max(0.05, (w_pitch_mm - binfo["dn_mm"]) / max(1.0, w_pitch_mm))
    if rut_kN <= 1e-3:
        return 0.0, fnt_p, phi_rnt
    if phi_rnt <= rut_kN:
        return 99.9, fnt_p, phi_rnt
    beta_u = ((phi_rnt / rut_kN) - 1.0) * (ap / bp)
    alpha_p = 1.0 if beta_u >= 1.0 else min(1.0, beta_u / max(1e-4, delta * (1.0 - beta_u)))
    t_req = math.sqrt((4.44 * rut_kN * 1000.0 * bp) / max(1.0, w_pitch_mm * fy_mpa * (1.0 + delta * alpha_p)))
    return round(t_req, 2), round(fnt_p, 2), round(phi_rnt, 2)


def design_seismic_brace_connection(
    brace: BraceData,
    params: DesignParameters,
    cfg: Optional[BracingDesignConfig] = None,
    col: Optional[ColumnData] = None,
    beam: Optional[BeamData] = None,
    topology_kind: str = "CORNER",
    rub_beam_kN: float = 0.0,
    is_x_brace: bool = False,
    ebf_link_vn_kN: float = 0.0,
    ebf_link_is_box: bool = False,
    unbraced_avg_len_m: Optional[float] = None,
) -> GussetPlateDesignResult:
    """
    طراحی جامع اتصال مهاربند و ورق گاست (جوشی، پیچی و ترکیبی کارخانه/کارگاه) مطابق مبحث ۱۰ (۱۴۰۱) و اصغری ۱۵-۱۲ و ۱۶-۱۴.
    """
    if brace.section is None or brace.section.area <= 0:
        raise ValueError(f"مقطع مهاربند '{brace.name}' ({brace.section_name}) سطح مقطع معتبر ندارد.")

    c = cfg or BracingDesignConfig()
    sec = brace.section
    mat = _get_brace_mat(brace, params)
    sys_u = str(c.seismic_system or "SCBF").upper()
    cm_u = str(c.conn_method or "WELDED").upper()
    topo_u = str(topology_kind or "CORNER").upper()

    ps_lbl, fy_p, fu_p, ry_p, rt_p = _plate_fy_fu_mpa(c.plate_steel, params)
    el_lbl, fue_mpa = _electrode_fue_mpa(c.electrode_grade)

    notes: List[str] = []
    checks: List[CheckItem] = []

    # کنترل الکترود لرزه‌ای (جدول ۱۰-۳-۲-۲)
    if sys_u in ("SCBF", "OCBF", "EBF") and el_lbl == "E60":
        el_lbl, fue_mpa = "E70", 490.0
        notes.append("الکترود در سیستم باربر جانبی لرزه‌ای مطابق جدول ۱۰-۳-۲-۲ به‌طور خودکار به E70 (Fue=490 MPa) ارتقا یافت.")

    # کنترل عضو مهاربند (فشردگی، لاغری، بست‌ها و نواحی حفاظت‌شده)
    mem_aud = check_brace_seismic_member(
        brace, c, params, is_chevron=("CHEVRON" in topo_u), is_x_brace=is_x_brace,
    )

    # ۱) نیروهای طراحی اتصال و ضرایب φ
    dem = compute_brace_connection_demands(
        brace, c, params, is_x_brace=is_x_brace,
        ebf_link_vn_kN=ebf_link_vn_kN, ebf_link_is_box=ebf_link_is_box,
    )
    T_req = float(dem["T_req_kN"])
    C_req = float(dem["C_req_kN"])
    P_gov = float(dem["P_gov_kN"])
    phi_y = float(dem["phi_yield"])
    phi_r = float(dem["phi_rupture"])
    ry_b = float(dem["ry"])
    rt_b = float(dem["rt"])
    fy_b = mat.fy_mpa
    fu_b = mat.fu_mpa
    e_mpa = mat.e / 1000.0
    ag_mm2 = sec.area * 1e6

    d_br = max(60.0, sec.d * 1000.0)
    bf_br = max(60.0, (sec.bf if sec.bf > 0 else sec.d) * 1000.0)
    tf_br = max(4.0, sec.tf * 1000.0)
    tw_br = max(4.0, (sec.tw if sec.tw > 0 else sec.tf) * 1000.0)
    fam_br = (sec.shape_family or "I").upper()
    nm_br = (sec.name or "").upper()
    is_box_or_pipe = (fam_br in ("BOX", "PIPE")) or nm_br.startswith(("BOX", "HSS", "PIPE", "CFT"))
    is_i_or_h = (fam_br in ("I", "DOUBLE_I", "CRS")) and (not is_box_or_pipe) and (not nm_br.startswith(("2UNP", "UNP", "2L", "L")))

    theta_v = max(15.0, min(75.0, float(brace.angle_deg_vertical or 45.0)))
    eb_mm = 0.5 * (beam.section.d * 1000.0) if (beam and beam.section and beam.section.d > 0) else 250.0
    ec_mm = 0.5 * (col.section.d * 1000.0) if (col and col.section and col.section.d > 0) else (0.0 if topo_u in ("CHEVRON", "BEAM_ONLY") else 220.0)
    if topo_u in ("CHEVRON", "BEAM_ONLY"):
        ec_mm = 0.0

    # ==========================================================================
    # ۲) طراحی اتصال عضو مهاربند به ورق گاست (WELDED یا BOLTED)
    # ==========================================================================
    n_weld_lines = 4
    aw_brace = 8.0
    L_conn_mm = max(200.0, round(d_br * 1.2 / 10.0) * 10.0)
    b_conn_width_mm = bf_br if bf_br > 0 else d_br

    bolt_name = str(c.override_bolt_name or c.bolt_name or "AUTO").upper()
    bolt_grade = str(c.bolt_grade or "10.9").upper()
    bolt_mode = "SLIP_CRITICAL" if c.oversized_hole_one_ply else str(c.bolt_mode or "BEARING_N").upper()
    bolt_d_mm = 0.0
    flange_angle_spec = ""
    flange_bolt_rows = 0
    flange_bolt_cols = 0
    web_plate_spec = ""
    web_bolt_rows = 0
    web_bolt_cols = 0
    filler_t_mm = 0.0
    total_bolts = 0
    U_shear_lag = 1.0
    ae_mm2 = ag_mm2
    an_mm2 = ag_mm2
    t_gusset_min_from_bolts = 10.0
    bolt_pitch = 80.0
    bolt_edge = 50.0
    binfo: Dict[str, float] = {}

    if cm_u == "WELDED":
        t_wall = min(tf_br, tw_br) if is_box_or_pipe else (tf_br if "UNP" in nm_br else min(tf_br, tw_br))
        aw_min_b = _min_fillet_weld_mm(t_wall, max(10.0, t_wall))
        aw_max_b = max(aw_min_b, min(14.0, (t_wall - 2.0) if t_wall >= 8.0 else t_wall))
        aw_brace = float(c.override_weld_brace_aw_mm) if c.override_weld_brace_aw_mm > 0 else max(aw_min_b, min(12.0, math.floor(aw_max_b)))
        # مقاومت هر میلی‌متر جوش گوشه (kN/mm)
        w_cap_kN_mm = phi_r * 0.60 * fue_mpa * 0.707 * aw_brace * 1e-3
        # محدودیت فلز پایه لبه مهاربند (n=1 برای هر خط جوش)
        bm_cap_kN_mm = min(0.60 * fy_b * t_wall, 0.45 * fu_b * t_wall) * 1e-3
        eff_line_cap = min(w_cap_kN_mm, bm_cap_kN_mm)
        L_req = P_gov / max(1e-6, n_weld_lines * eff_line_cap)
        L_conn_mm = float(c.override_weld_brace_L_mm) if c.override_weld_brace_L_mm > 0 else max(
            180.0, math.ceil(max(L_req, d_br) / 10.0) * 10.0
        )

        # ضریب تأخیر برش U و سطح خالص مقطع (اصغری مثال‌های ۱۵-۲۱ و ۱۵-۲۲)
        if is_box_or_pipe:
            # شکاف وسط قوطی برای عبور ورق گاست (t_g تخمینی فعلاً 15mm و در حلقه گاست دقیق می‌شود)
            x_bar = (bf_br ** 2 + 2.0 * bf_br * d_br) / max(1.0, 4.0 * (bf_br + d_br))
            U_shear_lag = max(0.60, min(1.0, 1.0 - x_bar / max(1.0, L_conn_mm)))
        elif "UNP" in nm_br or "UPN" in nm_br or fam_br == "CHANNEL":
            x_bar = max(12.0, 0.72 * bf_br)
            U_shear_lag = max(0.60, min(1.0, 1.0 - x_bar / max(1.0, L_conn_mm)))
        elif fam_br in ("ANGLE", "L") or nm_br.startswith(("2L", "L")):
            x_bar = 0.28 * max(d_br, bf_br)
            U_shear_lag = max(0.60, min(1.0, 1.0 - x_bar / max(1.0, L_conn_mm)))
        else:
            # مقطع I با اتصال بال‌ها (یا بال و جان)
            x_bar = 0.22 * d_br
            U_shear_lag = max(0.75, min(1.0, 1.0 - x_bar / max(1.0, L_conn_mm)))

        phi_rn_weld_b = n_weld_lines * L_conn_mm * w_cap_kN_mm
        fru_b = (P_gov * 1000.0) / max(1.0, n_weld_lines * L_conn_mm)
        checks.append(CheckItem(
            "جوش مهاربند به ورق گاست", "10-2-9-2 / اصغری ۱۵-۱۲",
            round(P_gov, 1), round(phi_rn_weld_b, 1), "kN",
            f"{n_weld_lines}×L={L_conn_mm:.0f}mm, aw={aw_brace:.0f}mm ({el_lbl}, φ={phi_r:.2f})",
        ))
        checks.append(CheckItem(
            "تسلیم و گسیختگی برشی لبه مهاربند (فلز پایه)", "اصغری ۱۵-۲۱/۲۲",
            round(fru_b, 1), round(min(0.60 * fy_b * t_wall, 0.45 * fu_b * t_wall), 1), "N/mm",
            f"n=1, t_brace={t_wall:.1f}mm",
        ))
    else:
        # ── اتصال پیچی مهاربند به ورق گاست (مطابق اصغری مثال ۱۶-۲۶ + مبحث ۱۰ بند ۱۰-۳-۲-۱۱-۲) ──
        if bolt_name == "AUTO" or bolt_name not in BOLT_CATALOG:
            if P_gov > 2200.0:
                bolt_name = "M24"
            elif P_gov > 900.0:
                bolt_name = "M22"
            else:
                bolt_name = "M20"
        binfo = _calc_bolt_capacities_kN(bolt_name, bolt_grade, bolt_mode, phi_r, c.slip_surface_class, c.oversized_hole_one_ply)
        bolt_d_mm = binfo["d_mm"]
        bolt_pitch = max(75.0, math.ceil(3.2 * bolt_d_mm / 5.0) * 5.0)
        bolt_edge = max(40.0, math.ceil(1.8 * bolt_d_mm / 5.0) * 5.0)
        r_bolt_1p = min(binfo["phi_rv_1plane_kN"], binfo["phi_rs_1plane_kN"]) if bolt_mode == "SLIP_CRITICAL" else binfo["phi_rv_1plane_kN"]

        if is_i_or_h:
            # توزیع نیرو به نسبت مساحت بین بال‌ها (4L) و جان (2PL) — دقیقاً مطابق اصغری مثال ۱۶-۲۶
            puf = (bf_br * tf_br / max(1.0, ag_mm2)) * P_gov
            puw = max(0.0, P_gov - 2.0 * puf)

            n_f_req = max(3, int(math.ceil(puf / max(1.0, 2.0 * r_bolt_1p))))  # دوبرشه روی گاست / 2 ستون روی بال
            flange_bolt_rows = int(c.override_bolt_rows_flange) if c.override_bolt_rows_flange > 0 else n_f_req
            flange_bolt_cols = 2

            # انتخاب نبشی دوبل بال (4L) با کنترل همزمان تسلیم کششی و گسیختگی قالبی
            sel_ang = ANGLE_PROFILES[-1]
            found_ang = False
            max_row_bump = 1 if c.override_bolt_rows_flange > 0 else 8
            for _ in range(max_row_bump):
                for ang in ANGLE_PROFILES:
                    if ang["leg_mm"] < max(90, int(bolt_edge * 2.2)):
                        continue
                    ag_2l_t = 2.0 * (2.0 * ang["leg_mm"] - ang["t_mm"]) * ang["t_mm"]
                    if phi_y * ag_2l_t * fy_p * 1e-3 < puf:
                        continue
                    agv_t = ((flange_bolt_rows - 1) * bolt_pitch + bolt_edge) * ang["t_mm"]
                    anv_t = agv_t - (flange_bolt_rows - 0.5) * binfo["dn_mm"] * ang["t_mm"]
                    ant_t = max(10.0, bolt_edge - 0.5 * binfo["dn_mm"]) * ang["t_mm"]
                    bs_t = _block_shear_phi_rn_kN(agv_t, anv_t, ant_t, fy_p, fu_p, phi_r)
                    if bs_t >= 0.5 * puf:
                        sel_ang = ang
                        found_ang = True
                        break
                if found_ang or c.override_bolt_rows_flange > 0:
                    break
                flange_bolt_rows += 1
            ang_leg, ang_t = float(sel_ang["leg_mm"]), float(sel_ang["t_mm"])
            flange_angle_spec = f"4×{sel_ang['name']}"

            # پیچ‌های جان (2PL دوبرشه)
            n_w_req = max(2, int(math.ceil((0.5 * puw) / max(1.0, r_bolt_1p))))
            web_bolt_rows = int(c.override_bolt_rows_web) if c.override_bolt_rows_web > 0 else max(2, int(math.ceil(n_w_req / 2.0)))
            web_bolt_cols = 2
            n_web_total_side = web_bolt_rows * web_bolt_cols
            h_wpl = max(160.0, min(d_br - 2.0 * tf_br - 20.0, (web_bolt_rows - 1) * 100.0 + 2.0 * bolt_edge))
            t_wpl_req = max(8.0, (0.5 * puw * 1000.0) / max(1.0, phi_y * h_wpl * fy_p))
            t_wpl = _snap_plate_mm(t_wpl_req, c.available_plates_mm, lo_mm=10.0)
            web_plate_spec = f"2×PL{int(t_wpl)}×{int(h_wpl)}"

            L_conn_mm = max(200.0, (flange_bolt_rows - 1) * bolt_pitch)
            b_conn_width_mm = d_br + 2.0 * (ang_leg - 50.0)  # فاصله دو خط پیچ بیرونی روی گاست (440mm در مثال ۱۶-۲۶)
            total_bolts = 2 * (flange_bolt_rows * 2 + flange_bolt_rows) + 2 * n_web_total_side

            # کنترل‌های پیچی مثال ۱۶-۲۶
            checks.append(CheckItem(
                f"برش پیچ‌های اتصال بال مهاربند ({flange_bolt_rows}×2 {bolt_name}-{bolt_grade})", "10-2-9-5 / اصغری ۱۶-۲۶",
                round(puf, 1), round(flange_bolt_rows * 2.0 * r_bolt_1p, 1), "kN",
                f"Puf={puf:.1f}kN, φrv={r_bolt_1p:.1f}kN",
            ))
            ag_2l = 2.0 * (2.0 * ang_leg - ang_t) * ang_t
            checks.append(CheckItem(
                f"تسلیم کششی نبشی‌های بال ({flange_angle_spec})", "اصغری ۱۶-۲۶ گام ۲",
                round(puf, 1), round(phi_y * ag_2l * fy_p * 1e-3, 1), "kN",
            ))
            # گسیختگی قالبی نبشی بال
            agv_a = ((flange_bolt_rows - 1) * bolt_pitch + bolt_edge) * ang_t
            anv_a = agv_a - (flange_bolt_rows - 0.5) * binfo["dn_mm"] * ang_t
            ant_a = max(10.0, bolt_edge - 0.5 * binfo["dn_mm"]) * ang_t
            bs_ang = _block_shear_phi_rn_kN(agv_a, anv_a, ant_a, fy_p, fu_p, phi_r)
            checks.append(CheckItem("گسیختگی قالبی نبشی‌های بال", "10-2-9-4 / اصغری ۱۶-۲۶", round(0.5 * puf, 1), round(bs_ang, 1), "kN"))

            if puw > 1.0:
                checks.append(CheckItem(
                    f"برش پیچ‌های اتصال جان مهاربند ({n_web_total_side}×{bolt_name} دوبرشه)", "اصغری ۱۶-۲۶ گام ۳",
                    round(0.5 * puw, 1), round(n_web_total_side * r_bolt_1p, 1), "kN",
                ))
                checks.append(CheckItem(
                    f"تسلیم کششی ورق دوبل جان ({web_plate_spec})", "اصغری ۱۶-۲۶ گام ۳",
                    round(0.5 * puw, 1), round(phi_y * h_wpl * t_wpl * fy_p * 1e-3, 1), "kN",
                ))

            # سطح خالص مقطع مهاربند I/H (4 سوراخ بال + 2 سوراخ جان)
            an_mm2 = max(0.3 * ag_mm2, ag_mm2 - 4.0 * binfo["dn_mm"] * tf_br - 2.0 * binfo["dn_mm"] * tw_br)
            U_shear_lag = 1.0  # انتقال نیرو از کل بال‌ها و جان
            # حداقل ضخامت گاست برای لهیدگی و پارگی سوراخ (دوبرشه -> نیروی هر پیچ روی گاست = Puf/rows)
            ru_g_bolt = max(puf / max(1, flange_bolt_rows), puw / max(1, n_web_total_side))
            lc_g = min(bolt_edge - 0.5 * binfo["dh_mm"], bolt_pitch - binfo["dh_mm"])
            t_bear_req = (ru_g_bolt * 1000.0) / max(1.0, phi_r * min(2.4 * bolt_d_mm, 1.2 * lc_g) * fu_p)
            t_gusset_min_from_bolts = max(10.0, t_bear_req)
        else:
            # مقاطع 2UNP / 2L / BOX پیچی مستقیم دوبرشه روی ورق گاست (2 ردیف طولی)
            flange_bolt_cols = 2
            n_req_total = max(4, int(math.ceil(P_gov / max(1.0, 2.0 * r_bolt_1p))))
            flange_bolt_rows = int(c.override_bolt_rows_flange) if c.override_bolt_rows_flange > 0 else max(2, int(math.ceil(n_req_total / 2.0)))
            n_bolts_br = flange_bolt_rows * flange_bolt_cols
            L_conn_mm = max(160.0, (flange_bolt_rows - 1) * bolt_pitch)
            b_conn_width_mm = max(90.0, d_br - 80.0)
            total_bolts = n_bolts_br
            flange_angle_spec = f"مستقیم دوبرشه ({n_bolts_br}×{bolt_name}-{bolt_grade})"

            checks.append(CheckItem(
                f"برش پیچ‌های مهاربند به گاست ({n_bolts_br}×{bolt_name}-{bolt_grade} دوبرشه)", "10-2-9-5",
                round(P_gov, 1), round(n_bolts_br * 2.0 * r_bolt_1p, 1), "kN",
            ))
            an_mm2 = max(0.4 * ag_mm2, ag_mm2 - 4.0 * binfo["dn_mm"] * min(tf_br, tw_br))
            x_bar = 0.30 * bf_br
            U_shear_lag = max(0.65, min(1.0, 1.0 - x_bar / max(1.0, L_conn_mm)))
            ru_g_bolt = P_gov / max(1, n_bolts_br)
            lc_g = min(bolt_edge - 0.5 * binfo["dh_mm"], bolt_pitch - binfo["dh_mm"])
            t_gusset_min_from_bolts = max(10.0, (ru_g_bolt * 1000.0) / max(1.0, phi_r * min(2.4 * bolt_d_mm, 1.2 * lc_g) * fu_p))

    # ==========================================================================
    # ۳ و ۴) حلقه همزمان سایزینگ ورق گاست + UFM + وجوه تیر و ستون (جوشی / پیچی)
    #        (تضمین همگرایی ضخامت ورق، طول وجوه L_beam/L_col، جوش و پیچ‌های ستون!)
    # ==========================================================================
    b_whitmore_mm = b_conn_width_mm + 2.0 * L_conn_mm * math.tan(math.radians(30.0))
    l_avg_mm = (unbraced_avg_len_m * 1000.0) if (unbraced_avg_len_m and unbraced_avg_len_m > 0.02) else max(180.0, min(420.0, 0.55 * d_br + 120.0))
    tan_th = math.tan(math.radians(theta_v))
    cos_th = math.cos(math.radians(theta_v))
    sin_th = math.sin(math.radians(theta_v))
    rich_fac = 1.40 if c.apply_richard_1_4 else 1.00

    # کاندیداهای فولاد ورق گاست (در صورت فوق‌سنگین بودن مهاربند و مجاز بودن auto_upgrade_st52، ارتقای خودکار به ST52)
    steel_candidates = [(ps_lbl, fy_p, fu_p, ry_p, rt_p)]
    if c.auto_upgrade_st52 and ps_lbl == "ST37" and c.override_t_gusset_mm <= 0:
        steel_candidates.append(("ST52", 360.0, 520.0, 1.15, 1.10))

    if c.override_t_gusset_mm > 0:
        t_candidates = [float(c.override_t_gusset_mm)]
    else:
        t_candidates = [t for t in sorted(c.available_plates_mm) if t >= max(10.0, t_gusset_min_from_bolts - 0.1)]
        if not t_candidates:
            t_candidates = [max(c.available_plates_mm)]

    is_auto_geom = (c.override_t_gusset_mm <= 0 and c.override_L_beam_mm <= 0 and c.override_L_col_mm <= 0)
    max_practical_aw = 16.0
    max_L_beam_auto = max(2400.0, 3.4 * L_conn_mm) if topo_u == "CHEVRON" else max(1800.0, 2.8 * L_conn_mm)
    max_L_col_auto = max(1600.0, 2.5 * L_conn_mm)

    def _eval_gusset_solution(
        ps_t: Tuple[str, float, float, float, float],
        tg_try: float,
        L_b_in: float,
        L_c_in: float,
        col_rows_override: int = 0,
    ) -> Dict[str, Any]:
        _ps_l, _fy_p, _fu_p, _ry_p, _rt_p = ps_t
        _hinge_2t = 2.0 * tg_try if c.enforce_2t_clearance else 0.0
        _phi_tn_wm = phi_y * _fy_p * b_whitmore_mm * tg_try * 1e-3
        _r_g = tg_try / math.sqrt(12.0)
        _kl_r_g = (c.k_gusset * l_avg_mm) / max(0.5, _r_g)
        _fcr_g = compute_fcr_compression(_fy_p, e_mpa, _kl_r_g, gusset_rule_25=True)
        _phi_cn_th = phi_y * _fcr_g * b_whitmore_mm * tg_try * 1e-3

        # ظرفیت برشی فلز پایه لبه ورق گاست (منطبق با اصغری 0.6Fy / 0.45Fu و بند ۱۰-۳-۲-۴-۵-ب در E_cl: 0.6Fy / 0.54Fu)
        _cap_edge = min(1.0 * 0.60 * _fy_p * tg_try, phi_r * 0.60 * _fu_p * tg_try)

        if cm_u == "WELDED":
            _rn_g_base_b = n_weld_lines * L_conn_mm * _cap_edge * 1e-3
            _phi_bs_g = _rn_g_base_b
            _ok_core = (T_req <= _phi_tn_wm and C_req <= _phi_cn_th and P_gov <= _rn_g_base_b)
        else:
            _rn_g_base_b = 0.0
            _agv_g = 2.0 * (bolt_edge + L_conn_mm) * tg_try
            _anv_g = 2.0 * (bolt_edge + L_conn_mm - (max(1, flange_bolt_rows) - 0.5) * binfo["dn_mm"]) * tg_try
            _ant_g = max(40.0, b_conn_width_mm - binfo["dn_mm"]) * tg_try
            _phi_bs_g = _block_shear_phi_rn_kN(_agv_g, _anv_g, _ant_g, _fy_p, _fu_p, phi_r)
            _ok_core = (T_req <= _phi_tn_wm and C_req <= _phi_cn_th and T_req <= _phi_bs_g)

        # حل نیروهای فصل مشترک (شورون متقارن / تک‌تیر / فقط ستون ۱۵-۱۱۲ / UFM گوشه)
        if topo_u == "CHEVRON":
            _L_c = 0.0
            _L_b = max(450.0, L_b_in)
            _ufm = compute_chevron_gusset_forces(
                T_req, C_req, theta_v, eb_mm, _L_b, rub_beam_kN=rub_beam_kN,
                seismic_system=sys_u, wp_at_beam_flange=True,
            )
        elif topo_u == "BEAM_ONLY":
            _L_c = 0.0
            _L_b = max(450.0, L_b_in)
            _ufm = compute_ufm_forces(P_gov, theta_v, eb_mm, 0.0, 0.5 * _L_b, 0.0, rub_beam_kN, is_concurrent=True, beam_only=True)
        elif topo_u == "COL_ONLY":
            _L_b = 0.0
            _L_c = max(360.0, L_c_in)
            _ufm = UFMForceResult(
                method="COL_ONLY_DIRECT", pu_kN=round(P_gov, 2), theta_from_vert_deg=round(theta_v, 2),
                eb_mm=0.0, ec_mm=round(ec_mm, 1), alpha_bar_mm=0.0, beta_bar_mm=round(0.5 * _L_c, 1),
                alpha_mm=0.0, beta_mm=round(0.5 * _L_c, 1), r_mm=round(max(100.0, 0.5 * _L_c), 2),
                Huc_kN=round(P_gov * sin_th, 2), Vuc_kN=round(P_gov * cos_th, 2), Puc_kN=round(P_gov, 2),
                Hub_kN=0.0, Vub_kN=0.0, Mub_kNm=0.0, Pub_kN=0.0,
                R_beam_col_kN=0.0, N_beam_col_kN=0.0, M_beam_col_kNm=0.0,
            )
        else:
            _L_c = max(300.0, L_c_in)
            _L_b = max(320.0, L_b_in)
            _beta_bar = 0.5 * _L_c + 20.0
            _alpha_bar = 0.5 * _L_b + 15.0
            _ufm = compute_ufm_forces(
                P_gov, theta_v, eb_mm, ec_mm, _alpha_bar, _beta_bar,
                rub_beam_kN=rub_beam_kN, is_concurrent=True, beam_only=False,
                vub_reduction_ratio=(c.vub_reduction_ratio if c.allow_vub_reduction else 0.0),
            )

        # وجه تیر (در حالت COL_ONLY اصغری شکل ۱۵-۱۱۲ وجه تیر وجود ندارد)
        _aw_min_g = _min_fillet_weld_mm(tg_try, tg_try)
        if topo_u == "COL_ONLY" or _L_b < 10.0:
            _fru_b_ufm = 0.0
            _fru_b_des = 0.0
            _aw_b_req = 0.0
            _aw_b = 0.0
            _cap_w_b = 1.0
            _ok_beam_edge = True
            _ok_beam_weld = True
        else:
            _Aw_b = 2.0 * max(100.0, _L_b)
            _Sw_b = (2.0 * (max(100.0, _L_b) ** 2)) / 6.0
            _fuz_b = (_ufm.Hub_kN * 1000.0) / _Aw_b + (abs(_ufm.Mub_kNm) * 1e6) / max(1.0, _Sw_b)
            _fuv_b = (_ufm.Vub_kN * 1000.0) / _Aw_b
            _fru_b_ufm = math.hypot(_fuz_b, _fuv_b)
            _fru_b_des = _fru_b_ufm * rich_fac
            if sys_u == "SCBF":
                if c.enforce_2t_clearance and c.use_2t_weld_exception:
                    _f_comp_b = _fru_b_ufm * (C_req / max(1.0, P_gov))
                    _mp_g_mm = 0.25 * _ry_p * _fy_p * (tg_try ** 2)
                    _f_hinge_b = 0.30 * _f_comp_b + (_mp_g_mm / max(10.0, 0.5 * tg_try)) * 0.25
                    _fru_b_des = max(_fru_b_des, _f_comp_b, _f_hinge_b)
                else:
                    _fru_b_des = max(_fru_b_des, 0.5 * 0.60 * _ry_p * _fy_p * tg_try)
            _aw_b_req = _fru_b_des / max(1e-6, phi_r * 0.60 * fue_mpa * 0.707)
            _aw_b = float(c.override_weld_beam_aw_mm) if c.override_weld_beam_aw_mm > 0 else max(_aw_min_g, math.ceil(_aw_b_req))
            _cap_w_b = phi_r * 0.60 * fue_mpa * 0.707 * _aw_b
            _ok_beam_edge = (2.0 * _fru_b_ufm <= _cap_edge + 1e-6)
            _ok_beam_weld = (_fru_b_des <= _cap_w_b + 1e-6)

        # وجه ستون
        _aw_c = 0.0
        _aw_c_req = 0.0
        _fru_c_ufm = 0.0
        _fru_c_des = 0.0
        _cap_w_c = 1.0
        _g_col_m = str(c.gusset_to_col_method or "WELDED").upper()
        _col_spec = "ندارد (اتصال صرف به تیر)"
        _col_rows = 0
        _col_t_pl = 0.0
        _n_bolts_c = 0
        _rut_c = _ruv_c = _fnt_p = _phi_rnt_c = _t_req_used = 0.0
        _bn_c = bolt_name if bolt_name in BOLT_CATALOG else "M22"
        _ok_col = True

        if _L_c > 10.0 and topo_u not in ("CHEVRON", "BEAM_ONLY"):
            if _g_col_m == "WELDED":
                _Aw_c = 2.0 * _L_c
                _fru_c_ufm = (_ufm.Puc_kN * 1000.0) / _Aw_c
                _fru_c_des = _fru_c_ufm
                if sys_u == "SCBF" and (not (c.enforce_2t_clearance and c.use_2t_weld_exception)):
                    _fru_c_des = max(_fru_c_des, 0.5 * 0.60 * _ry_p * _fy_p * tg_try)
                _aw_c_req = _fru_c_des / max(1e-6, phi_r * 0.60 * fue_mpa * 0.707)
                _aw_c = float(c.override_weld_col_aw_mm) if c.override_weld_col_aw_mm > 0 else max(_aw_min_g, math.ceil(_aw_c_req))
                _cap_w_c = phi_r * 0.60 * fue_mpa * 0.707 * _aw_c
                _col_spec = f"جوش دوطرفه {el_lbl} aw={int(_aw_c)}×L={int(_L_c)}"
                _ok_col = (_fru_c_des <= _cap_w_c + 1e-6) and (2.0 * _fru_c_ufm <= _cap_edge + 1e-6)
            else:
                _bi_c = _calc_bolt_capacities_kN(_bn_c, bolt_grade, bolt_mode, phi_r, c.slip_surface_class, False)
                _pitch_c = max(75.0, math.ceil(3.2 * _bi_c["d_mm"] / 5.0) * 5.0)
                _n_rows_geom = max(3, int((_L_c - 90.0) // _pitch_c) + 1)
                _n_rows_force = max(3, int(math.ceil(max(
                    _ufm.Huc_kN / max(1.0, 2.0 * _bi_c["phi_rt_kN"]),
                    _ufm.Vuc_kN / max(1.0, 2.0 * _bi_c["phi_rv_1plane_kN"]),
                ))))
                if c.override_col_bolt_rows > 0:
                    _col_rows = int(c.override_col_bolt_rows)
                else:
                    _col_rows = max(_n_rows_geom, _n_rows_force, int(col_rows_override or 0))
                    # افزایش تعداد ردیف پیچ تا ارضای کامل اندرکنش همزمان کشش + برش (F'nt)
                    for _ in range(18):
                        _nb_t = 2 * _col_rows
                        _rt_t = _ufm.Huc_kN / max(1, _nb_t)
                        _rv_t = _ufm.Vuc_kN / max(1, _nb_t)
                        _tr_t, _, _prnt_t = _prying_t_req_mm(_rt_t, _rv_t, _bi_c, phi_r, b_mm=70.0, a_mm=50.0, w_pitch_mm=_pitch_c, fy_mpa=_fy_p)
                        if _rt_t <= _prnt_t and _rv_t <= _bi_c["phi_rv_1plane_kN"] and _tr_t <= max(c.available_plates_mm):
                            break
                        _col_rows += 1
                _n_bolts_c = 2 * _col_rows
                _rut_c = _ufm.Huc_kN / max(1, _n_bolts_c)
                _ruv_c = _ufm.Vuc_kN / max(1, _n_bolts_c)
                _t_req_2l, _fnt_p, _phi_rnt_c = _prying_t_req_mm(_rut_c, _ruv_c, _bi_c, phi_r, b_mm=58.0, a_mm=50.0, w_pitch_mm=_pitch_c, fy_mpa=_fy_p)
                if _g_col_m == "BOLTED_2L" and _t_req_2l <= 15.0:
                    _col_t_pl = _snap_plate_mm(_t_req_2l, [10.0, 12.0, 15.0], lo_mm=10.0)
                    _col_spec = f"2L120×{int(_col_t_pl)} + {_col_rows}×2 {_bn_c}-{bolt_grade}"
                    _t_req_used = _t_req_2l
                else:
                    _g_col_m = "BOLTED_T_PLATE"
                    _t_req_tp, _fnt_p, _phi_rnt_c = _prying_t_req_mm(_rut_c, _ruv_c, _bi_c, phi_r, b_mm=70.0, a_mm=50.0, w_pitch_mm=_pitch_c, fy_mpa=_fy_p)
                    _col_t_pl = _snap_plate_mm(max(12.0, _t_req_tp), c.available_plates_mm, lo_mm=12.0)
                    _col_spec = f"ورق سپری T-PL{int(_col_t_pl)} + {_col_rows}×2 {_bn_c}-{bolt_grade}"
                    _t_req_used = _t_req_tp
                    _fru_tp = (_ufm.Puc_kN * 1000.0) / max(100.0, 2.0 * _L_c)
                    _aw_c = max(_aw_min_g, math.ceil(_fru_tp / max(1e-6, phi_r * 0.60 * fue_mpa * 0.707)))
                _ok_col = (_rut_c <= _phi_rnt_c + 1e-6) and (_ruv_c <= _bi_c["phi_rv_1plane_kN"] + 1e-6) and (_t_req_used <= _col_t_pl + 1e-6)

        _ok_all = _ok_core and _ok_beam_edge and _ok_beam_weld and _ok_col
        _ok_practical = _ok_all and (_aw_b_req <= max_practical_aw + 0.5) and (_aw_c_req <= max_practical_aw + 0.5)
        _worst_dcr = max(
            T_req / max(1e-6, _phi_tn_wm),
            C_req / max(1e-6, _phi_cn_th),
            (2.0 * _fru_b_ufm) / max(1e-6, _cap_edge),
            (2.0 * _fru_c_ufm) / max(1e-6, _cap_edge) if (_L_c > 10.0 and _g_col_m == "WELDED") else 0.0,
            _rut_c / max(1e-6, _phi_rnt_c) if (_L_c > 10.0 and _g_col_m != "WELDED") else 0.0,
            _t_req_used / max(1e-6, _col_t_pl) if (_L_c > 10.0 and _g_col_m != "WELDED") else 0.0,
        )
        return {
            "ps_t": ps_t, "t_g": tg_try, "hinge_2t": _hinge_2t,
            "phi_tn_wm": _phi_tn_wm, "phi_cn_th": _phi_cn_th, "phi_bs_g": _phi_bs_g,
            "rn_g_base_b": _rn_g_base_b, "cap_edge": _cap_edge,
            "L_b": _L_b, "L_c": _L_c, "ufm": _ufm,
            "fru_b_ufm": _fru_b_ufm, "fru_b_des": _fru_b_des, "aw_b": _aw_b, "aw_b_req": _aw_b_req, "cap_w_b": _cap_w_b,
            "fru_c_ufm": _fru_c_ufm, "fru_c_des": _fru_c_des, "aw_c": _aw_c, "aw_c_req": _aw_c_req, "cap_w_c": _cap_w_c,
            "g_col_m": _g_col_m, "col_spec": _col_spec, "col_rows": _col_rows, "col_t_pl": _col_t_pl,
            "n_bolts_c": _n_bolts_c, "rut_c": _rut_c, "ruv_c": _ruv_c, "fnt_p": _fnt_p, "phi_rnt_c": _phi_rnt_c,
            "t_req_used": _t_req_used, "bn_c": _bn_c,
            "ok_all": _ok_all, "ok_practical": _ok_practical, "worst_dcr": _worst_dcr,
        }

    # جستجوی هوشمند بهترین (فولاد، ضخامت ورق، L_col، L_beam) با حفظ هم‌محوری UFM
    best_sol: Optional[Dict[str, Any]] = None
    found_practical = False

    for ps_cand in steel_candidates:
        for tg_try in t_candidates:
            _h2t = 2.0 * tg_try if c.enforce_2t_clearance else 0.0
            if topo_u == "CHEVRON":
                L_c_cur = 0.0
                L_b_cur = float(c.override_L_beam_mm) if c.override_L_beam_mm > 0 else max(
                    600.0, math.ceil(max(b_whitmore_mm * 1.45, 2.0 * d_br / max(0.35, cos_th) + 160.0) / 20.0) * 20.0
                )
            elif topo_u == "BEAM_ONLY":
                L_c_cur = 0.0
                L_b_cur = float(c.override_L_beam_mm) if c.override_L_beam_mm > 0 else max(
                    460.0, math.ceil((b_whitmore_mm * 1.15) / 20.0) * 20.0
                )
            elif topo_u == "COL_ONLY":
                L_b_cur = 0.0
                L_c_cur = float(c.override_L_col_mm) if c.override_L_col_mm > 0 else max(
                    460.0, math.ceil((b_whitmore_mm * 1.10) / 20.0) * 20.0
                )
            else:
                L_c_cur = float(c.override_L_col_mm) if c.override_L_col_mm > 0 else max(
                    320.0, math.ceil((L_conn_mm * cos_th + _h2t + 100.0) / 20.0) * 20.0
                )
                beta_bar_0 = 0.5 * L_c_cur + 20.0
                alpha_id_0 = eb_mm * tan_th - ec_mm + beta_bar_0 * tan_th
                # اگر ستون خیلی عمیق بود (alpha_id کوچک شد)، L_col را به اندازه‌ای افزایش می‌دهیم که L_beam معقول شود
                if c.override_L_col_mm <= 0 and c.override_L_beam_mm <= 0 and alpha_id_0 < 200.0:
                    need_beta = (220.0 + ec_mm) / max(0.25, tan_th) - eb_mm
                    L_c_cur = max(L_c_cur, min(max_L_col_auto, math.ceil(max(320.0, 2.0 * (need_beta - 20.0)) / 20.0) * 20.0))
                    beta_bar_0 = 0.5 * L_c_cur + 20.0
                    alpha_id_0 = max(200.0, eb_mm * tan_th - ec_mm + beta_bar_0 * tan_th)
                L_b_cur = float(c.override_L_beam_mm) if c.override_L_beam_mm > 0 else max(
                    360.0, math.ceil((2.0 * max(180.0, alpha_id_0)) / 20.0) * 20.0
                )

            max_geom_iters = 10 if (c.override_L_beam_mm <= 0 or c.override_L_col_mm <= 0) else 1
            for _ in range(max_geom_iters):
                sol = _eval_gusset_solution(ps_cand, tg_try, L_b_cur, L_c_cur)
                if best_sol is None or (sol["ok_all"] and not best_sol["ok_all"]) or (
                    sol["ok_all"] == best_sol["ok_all"] and sol["worst_dcr"] < best_sol["worst_dcr"] - 1e-4
                ):
                    best_sol = sol
                if sol["ok_practical"]:
                    best_sol = sol
                    found_practical = True
                    break

                # اگر فقط L_beam یا L_col کوتاه است، ابتدا طول وجه را در محدوده مجاز بزرگ می‌کنیم
                grew = False
                if topo_u in ("CHEVRON", "BEAM_ONLY"):
                    if c.override_L_beam_mm <= 0 and L_b_cur < max_L_beam_auto:
                        need_scale = max(
                            (2.0 * sol["fru_b_ufm"]) / max(1.0, sol["cap_edge"]),
                            sol["aw_b_req"] / max(6.0, min(max_practical_aw, tg_try)),
                        )
                        if need_scale > 1.01:
                            L_b_next = min(max_L_beam_auto, math.ceil((L_b_cur * min(1.55, need_scale * 1.06)) / 20.0) * 20.0)
                            if L_b_next > L_b_cur + 5.0:
                                L_b_cur = L_b_next
                                grew = True
                elif topo_u == "COL_ONLY":
                    if c.override_L_col_mm <= 0 and L_c_cur < max_L_col_auto:
                        need_scale = max(
                            (2.0 * sol["fru_c_ufm"]) / max(1.0, sol["cap_edge"]) if sol["g_col_m"] == "WELDED" else 1.0,
                            sol["aw_c_req"] / max(6.0, min(max_practical_aw, tg_try)) if sol["g_col_m"] == "WELDED" else 1.0,
                        )
                        if need_scale > 1.01:
                            L_c_next = min(max_L_col_auto, math.ceil((L_c_cur * min(1.55, need_scale * 1.06)) / 20.0) * 20.0)
                            if L_c_next > L_c_cur + 5.0:
                                L_c_cur = L_c_next
                                grew = True
                else:
                    need_b = max(
                        (2.0 * sol["fru_b_ufm"]) / max(1.0, sol["cap_edge"]),
                        sol["aw_b_req"] / max(6.0, min(max_practical_aw, tg_try)),
                    )
                    need_c = 1.0
                    if sol["g_col_m"] == "WELDED":
                        need_c = max(
                            (2.0 * sol["fru_c_ufm"]) / max(1.0, sol["cap_edge"]),
                            sol["aw_c_req"] / max(6.0, min(max_practical_aw, tg_try)),
                        )
                    else:
                        # تطبیق طول وجه ستون با تعداد ردیف پیچ موردنیاز
                        pitch_est = max(75.0, math.ceil(3.2 * (bolt_d_mm or 22.0) / 5.0) * 5.0)
                        L_c_for_bolts = max(320.0, (sol["col_rows"] - 1) * pitch_est + 100.0)
                        if L_c_for_bolts > L_c_cur + 10.0:
                            need_c = max(need_c, L_c_for_bolts / max(1.0, L_c_cur))

                    if (need_b > 1.01 or need_c > 1.01):
                        L_c_new = L_c_cur
                        L_b_new = L_b_cur
                        if c.override_L_col_mm <= 0 and L_c_cur < max_L_col_auto:
                            fac_c = max(need_c, 1.0 + 0.55 * max(0.0, need_b - 1.0))
                            L_c_new = min(max_L_col_auto, math.ceil((L_c_cur * min(1.45, fac_c * 1.05)) / 20.0) * 20.0)
                        if c.override_L_beam_mm <= 0 and L_b_cur < max_L_beam_auto:
                            # حفظ هم‌محوری UFM هنگام رشد L_col
                            beta_n = 0.5 * L_c_new + 20.0
                            alpha_n = max(180.0, eb_mm * tan_th - ec_mm + beta_n * tan_th)
                            L_b_ufm = math.ceil((2.0 * alpha_n) / 20.0) * 20.0
                            L_b_str = math.ceil((L_b_cur * min(1.45, max(1.0, need_b * 1.05))) / 20.0) * 20.0
                            L_b_new = min(max_L_beam_auto, max(L_b_ufm, L_b_str))
                        if L_c_new > L_c_cur + 5.0 or L_b_new > L_b_cur + 5.0:
                            L_c_cur, L_b_cur = L_c_new, L_b_new
                            grew = True
                if not grew:
                    break
            if found_practical:
                break
        if found_practical or (best_sol is not None and best_sol["ok_all"]):
            break

    assert best_sol is not None
    ps_lbl_final, fy_p, fu_p, ry_p, rt_p = best_sol["ps_t"]
    if ps_lbl_final != ps_lbl:
        notes.append(f"به‌دلیل سنگینی نیروی ظرفیتی مهاربند ({P_gov:.0f} kN)، فولاد ورق گاست به‌طور خودکار از {ps_lbl} به {ps_lbl_final} ارتقا یافت.")
        ps_lbl = ps_lbl_final

    t_g = float(best_sol["t_g"])
    hinge_2t = float(best_sol["hinge_2t"])
    phi_tn_wm = float(best_sol["phi_tn_wm"])
    phi_cn_th = float(best_sol["phi_cn_th"])
    phi_bs_g = float(best_sol["phi_bs_g"])
    rn_g_base_b = float(best_sol["rn_g_base_b"])
    cap_edge = float(best_sol["cap_edge"])
    L_beam_mm = float(best_sol["L_b"])
    L_col_mm = float(best_sol["L_c"])
    ufm_res = best_sol["ufm"]
    fru_beam_ufm = float(best_sol["fru_b_ufm"])
    fru_beam_des = float(best_sol["fru_b_des"])
    aw_beam_mm = float(best_sol["aw_b"])
    cap_w_beam = float(best_sol["cap_w_b"])
    fru_col_ufm = float(best_sol["fru_c_ufm"])
    fru_col_des = float(best_sol["fru_c_des"])
    aw_col_mm = float(best_sol["aw_c"])
    cap_w_col = float(best_sol["cap_w_c"])
    g_col_m = str(best_sol["g_col_m"])
    col_conn_spec = str(best_sol["col_spec"])
    col_bolt_rows = int(best_sol["col_rows"])
    col_t_plate_mm = float(best_sol["col_t_pl"])
    total_bolts += int(best_sol["n_bolts_c"])

    # کنترل ضخامت پرکننده جان مهاربند پیچی I/H (اگر t_g > tw_br)
    if cm_u != "WELDED" and is_i_or_h and t_g > tw_br + 1.0:
        filler_t_mm = round(0.5 * (t_g - tw_br), 1)
        notes.append(f"به‌علت ضخیم‌تر بودن ورق گاست ({t_g:.0f}mm) از جان مهاربند ({tw_br:.1f}mm)، دو ورق پرکننده به ضخامت {filler_t_mm:.1f}mm در جان الزامی است.")

    # کنترل گسیختگی کششی مقطع خالص عضو مهاربند و شرط SCBF Ae >= Ag (بند ۱۰-۳-۴-۲-۵-۲-پ)
    if cm_u == "WELDED" and is_box_or_pipe:
        an_mm2 = max(0.4 * ag_mm2, ag_mm2 - 2.0 * min(tf_br, tw_br) * (t_g + 2.0))
    ae_mm2 = U_shear_lag * an_mm2
    # بند ۱۰-۳-۲-۱-۴-ج: اگر نیروی طراحی اتصال از ظرفیت مورد انتظار خود عضو مهاربند آمده، Rt·Fu مجاز است
    cap_capped_on_self = (sys_u == "SCBF") or (sys_u == "OCBF" and T_req >= 0.98 * float(dem["T_exp_kN"]))
    fu_mem_eff = (rt_b * fu_b) if cap_capped_on_self else fu_b
    phi_rn_rup_mem = phi_r * ae_mm2 * fu_mem_eff * 1e-3
    needs_reinf = False
    reinf_spec = ""
    if (sys_u == "SCBF" and ae_mm2 < 0.995 * ag_mm2) or (phi_rn_rup_mem < T_req - 1e-3):
        needs_reinf = True
        a_req_tot = max(ag_mm2 if sys_u == "SCBF" else 0.0, (T_req * 1000.0) / max(1.0, phi_r * fu_mem_eff))
        a_def = max(0.0, a_req_tot - ae_mm2)
        b_rf = round(max(60.0, 0.7 * d_br) / 5.0) * 5.0
        t_rf = _snap_plate_mm(max(8.0, a_def / max(60.0, 2.0 * b_rf)), c.available_plates_mm, lo_mm=8.0)
        L_rf = round((L_conn_mm + 120.0) / 10.0) * 10.0
        reason_rf = "تأمین شرط Ae ≥ Ag بند ۱۰-۳-۴-۲-۵-۲-پ" if sys_u == "SCBF" else "جبران کاهش سطح خالص در شکاف/سوراخ انتهای مهاربند"
        reinf_spec = f"2×PL{int(t_rf)}×{int(b_rf)}×{int(L_rf)} ({reason_rf})"
        notes.append(f"تقویت مقطع خالص انتهای مهاربند: چون Ae={ae_mm2:.0f}mm² پاسخگوی تقاضای گسیختگی نیست، نصب {reinf_spec} الزامی است.")
        phi_rn_rup_mem_eff = phi_r * (ae_mm2 + 2.0 * t_rf * b_rf) * fu_mem_eff * 1e-3
    else:
        phi_rn_rup_mem_eff = phi_rn_rup_mem

    checks.append(CheckItem(
        "گسیختگی کششی مقطع خالص عضو مهاربند (Ae·Fu)", "10-3-4-2-5-2-پ / اصغری ۱۵-۲۱",
        round(T_req, 1), round(phi_rn_rup_mem_eff, 1), "kN",
        f"U={U_shear_lag:.2f}, Ae={ae_mm2:.0f}mm²" + (" (+ورق تقویتی)" if needs_reinf else ""),
    ))
    checks.append(CheckItem(
        "تسلیم کششی ورق گاست در مقطع ویتمور", "10-3-4-2 / اصغری ۱۵-۱۲-۲-۱",
        round(T_req, 1), round(phi_tn_wm, 1), "kN",
        f"bw={b_whitmore_mm:.0f}mm, t={t_g:.0f}mm ({ps_lbl}, φ={phi_y:.2f})",
    ))
    checks.append(CheckItem(
        "کمانش فشاری ورق گاست (روش تورنتون)", "10-3-4-2 / اصغری ۱۵-۷۷",
        round(C_req, 1), round(phi_cn_th, 1), "kN",
        f"K·Lavg={c.k_gusset*l_avg_mm:.0f}mm, r={t_g/math.sqrt(12.0):.2f}mm",
    ))
    if cm_u == "WELDED":
        checks.append(CheckItem("برش فلز پایه در خط جوش ورق گاست", "10-2-9-4", round(P_gov, 1), round(rn_g_base_b, 1), "kN"))
    else:
        checks.append(CheckItem("گسیختگی قالبی کلی در ورق گاست", "10-2-9-4 / اصغری ۱۶-۲۶", round(T_req, 1), round(phi_bs_g, 1), "kN"))

    if c.enforce_2t_clearance and sys_u == "SCBF":
        lr_2t = (hinge_2t / max(0.5, t_g / math.sqrt(12.0)))
        lr_2t_lim = 0.75 * math.sqrt(e_mpa / max(1.0, fy_p))
        checks.append(CheckItem("شرط لاغری خط خمش آزاد 2t (شکل ۱۰-۳-۴-۲-۳)", "10-3-4-2-6-3-پ", round(lr_2t, 2), round(lr_2t_lim, 2), "-"))

    # ثبت چک‌های وجه تیر و ستون
    if L_beam_mm > 10.0 and topo_u != "COL_ONLY":
        checks.append(CheckItem(
            f"جوش ورق گاست به تیر ({'شورون متقارن' if topo_u == 'CHEVRON' else ('×1.4 ریچارد' if c.apply_richard_1_4 else 'UFM')})",
            "10-3-4-2-6-3-ت / اصغری ۱۶-۲۶",
            round(fru_beam_des, 1), round(cap_w_beam, 1), "N/mm",
            f"2×L={L_beam_mm:.0f}mm, aw={aw_beam_mm:.0f}mm, Hub={ufm_res.Hub_kN:.0f}, Vub={ufm_res.Vub_kN:.0f}, Mub={ufm_res.Mub_kNm:.1f}",
        ))
        checks.append(CheckItem(
            "تسلیم/گسیختگی لبه ورق گاست در وجه تیر", "اصغری ۱۵-۲۲ گام ۹",
            round(2.0 * fru_beam_ufm, 1), round(cap_edge, 1), "N/mm",
            f"n=2, t={t_g:.0f}mm ({ps_lbl})",
        ))

    if L_col_mm > 10.0 and topo_u not in ("CHEVRON", "BEAM_ONLY"):
        if g_col_m == "WELDED":
            checks.append(CheckItem(
                "جوش ورق گاست به ستون (UFM)", "10-3-4-2-6-3-ت / اصغری ۱۵-۲۲",
                round(fru_col_des, 1), round(cap_w_col, 1), "N/mm",
                f"Huc={ufm_res.Huc_kN:.0f}, Vuc={ufm_res.Vuc_kN:.0f}, Puc={ufm_res.Puc_kN:.0f}kN",
            ))
            checks.append(CheckItem(
                "تسلیم/گسیختگی لبه ورق گاست در وجه ستون", "اصغری ۱۵-۲۲ گام ۹",
                round(2.0 * fru_col_ufm, 1), round(cap_edge, 1), "N/mm",
                f"n=2, t={t_g:.0f}mm ({ps_lbl})",
            ))
        else:
            if g_col_m == "BOLTED_T_PLATE" and str(c.gusset_to_col_method).upper() == "BOLTED_2L":
                notes.append(f"به‌منظور تأمین عمل اهرمی (t_req={best_sol['t_req_used']:.1f}mm)، اتصال گاست به ستون به ورق سپری T-PL{int(col_t_plate_mm)} با جوش aw={int(aw_col_mm)}mm تبدیل شد.")
            checks.append(CheckItem(
                f"اندرکنش کشش و برش پیچ‌های گاست به ستون ({best_sol['n_bolts_c']}×{best_sol['bn_c']})", "10-2-9-5 / اصغری ۱۶-۲۶",
                round(best_sol["rut_c"], 1), round(best_sol["phi_rnt_c"], 1), "kN",
                f"rut={best_sol['rut_c']:.1f}kN, ruv={best_sol['ruv_c']:.1f}kN, F'nt={best_sol['fnt_p']:.0f}MPa",
            ))
            checks.append(CheckItem(
                f"کنترل عمل اهرمی اتصال گاست به ستون ({g_col_m})", "اصغری ۱۶-۲۶ گام ۷",
                round(best_sol["t_req_used"], 1), round(col_t_plate_mm, 1), "mm",
            ))
    elif topo_u == "CHEVRON":
        notes.append("در گاست شورون، نقطه کار (W.P.) مطابق بند ۱۰-۳-۴-۲-۲ روی وجه بال تیر تنظیم شد (e < db مجاز است) تا لنگر مصنوعی روی جوش گاست حذف شود.")

    # ==========================================================================
    # ۵) ابعاد تقریبی کل گاست، وزن فولاد و جمع‌بندی D/C
    # ==========================================================================
    l_gusset_approx = max(L_beam_mm, round((L_conn_mm + hinge_2t + 150.0) / 10.0) * 10.0)
    w_gusset_approx = max(L_col_mm, round(max(b_whitmore_mm * 0.85, b_conn_width_mm + 160.0) / 10.0) * 10.0)
    # برآورد وزن واقعی گاست (+ قطعات فرعی پیچی) به kg
    area_gusset_m2 = 0.78 * (l_gusset_approx * 1e-3) * (w_gusset_approx * 1e-3)
    wt_kg = area_gusset_m2 * (t_g * 1e-3) * 7850.0
    if cm_u != "WELDED":
        wt_kg *= 1.38
    if col_t_plate_mm > 0 and L_col_mm > 0:
        wt_kg += (0.26 * (L_col_mm * 1e-3) * (col_t_plate_mm * 1e-3)) * 7850.0

    # یادداشت‌های اجرایی لرزه‌ای
    if c.enforce_2t_clearance:
        notes.append(f"فاصله آزاد خط مفصل 2t = {hinge_2t:.0f}mm بین انتهای مهاربند و خط آزاد خمش برای کمانش خارج از صفحه الزامی است.")
    if sys_u == "SCBF":
        notes.append(
            f"بند ۱۰-۳-۴-۲-۶-۲ (اتصال تیر به ستون): برش انتقالی R'u={ufm_res.R_beam_col_kN:.0f}kN و محوری N'u={ufm_res.N_beam_col_kN:.0f}kN "
            "(اتصال مفصلی با قابلیت دوران ≥ 0.025 rad یا گیردار با 1.1·Ry·Mp)."
        )
        notes.append("بند ۱۰-۳-۲-۱۱-۱-ب: ترکیب هم‌زمان پیچ و جوش در یک وجه اتصال برای بار زلزله اکیداً ممنوع است.")
    if mem_aud.get("warnings"):
        notes.extend(mem_aud["warnings"])

    all_checks = checks + [c_m for c_m in mem_aud.get("checks", [])]
    num_dcrs = [float(x.dcr) for x in checks if x.capacity > 1e-6]
    max_dcr = round(max(num_dcrs), 3) if num_dcrs else 0.0
    worst = max(checks, key=lambda x: (0.0 if x.is_ok else 100.0) + float(x.dcr)) if checks else None
    is_ok_conn = all(x.is_ok for x in checks)

    return GussetPlateDesignResult(
        brace_name=brace.name,
        brace_label=brace.label,
        story=brace.story,
        brace_section=brace.section_name,
        t_demand_kN=round(T_req, 1),
        c_demand_kN=round(C_req, 1),
        weld_lines=n_weld_lines if cm_u == "WELDED" else 0,
        weld_aw_mm=round(aw_brace, 1) if cm_u == "WELDED" else 0.0,
        weld_length_mm=round(L_conn_mm, 1),
        whitmore_width_mm=round(b_whitmore_mm, 1),
        gusset_thickness_mm=round(t_g, 1),
        gusset_length_approx_mm=round(l_gusset_approx, 1),
        gusset_width_approx_mm=round(w_gusset_approx, 1),
        hinge_clearance_2t_mm=round(hinge_2t, 1),
        is_ok=is_ok_conn,
        checks=checks,
        notes=notes,
        seismic_system=sys_u,
        conn_method=cm_u,
        topology_kind=topo_u,
        demand_source=str(dem["source"]),
        uses_ecl_phi=bool(dem["uses_ecl_phi"]),
        ry_brace=ry_b,
        rt_brace=rt_b,
        plate_steel=ps_lbl,
        electrode_grade=el_lbl,
        theta_from_vert_deg=round(theta_v, 1),
        L_beam_mm=round(L_beam_mm, 1),
        L_col_mm=round(L_col_mm, 1),
        aw_beam_mm=round(aw_beam_mm, 1),
        aw_col_mm=round(aw_col_mm, 1),
        gusset_to_col_method=g_col_m,
        gusset_to_beam_method=str(c.gusset_to_beam_method or "WELDED").upper(),
        ufm=ufm_res.to_dict(),
        bolt_grade=bolt_grade,
        bolt_name=bolt_name if cm_u != "WELDED" else "",
        bolt_d_mm=bolt_d_mm,
        bolt_mode=bolt_mode,
        flange_angle_spec=flange_angle_spec,
        flange_bolt_rows=flange_bolt_rows,
        flange_bolt_cols=flange_bolt_cols,
        web_plate_spec=web_plate_spec,
        web_bolt_rows=web_bolt_rows,
        web_bolt_cols=web_bolt_cols,
        filler_plate_t_mm=filler_t_mm,
        col_conn_spec=col_conn_spec,
        col_bolt_rows=col_bolt_rows,
        col_t_plate_mm=col_t_plate_mm,
        total_bolts_per_conn=total_bolts,
        needs_net_section_reinf=needs_reinf,
        reinf_plate_spec=reinf_spec,
        shear_lag_U=round(U_shear_lag, 3),
        weight_steel_kg=round(wt_kg, 2),
        max_dcr=max_dcr,
        governing_check=worst.name if worst else "-",
        member_audit={
            "is_ok": mem_aud.get("is_ok", True),
            "kl_over_r": mem_aud.get("kl_over_r", 0.0),
            "charpy_required": mem_aud.get("charpy_required", False),
            "stitch_info": mem_aud.get("stitch_info", {}),
            "protected_zones": mem_aud.get("protected_zones", {}),
            "checks": [x.to_dict() for x in mem_aud.get("checks", [])],
        },
    )


def design_gusset_plate(
    brace: BraceData,
    params: DesignParameters,
    k_brace: float = 1.0,
    unbraced_avg_len_m: float = 0.25,
    k_gusset: float = 0.65,
    cfg: Optional[BracingDesignConfig] = None,
) -> GussetPlateDesignResult:
    """پوشش سازگار با کل فراخوان‌های قدیمی پروژه (ارجاع مستقیم به موتور کامل لرزه‌ای فاز ۸-۱)."""
    c = cfg or BracingDesignConfig(
        seismic_system="SCBF",
        conn_method="WELDED",
        k_brace=float(k_brace or 1.0),
        k_gusset=float(k_gusset or 0.65),
        plate_steel="ST52" if float(params.plate_fy_mpa or 240.0) >= 320.0 else "ST37",
    )
    return design_seismic_brace_connection(
        brace=brace, params=params, cfg=c, unbraced_avg_len_m=unbraced_avg_len_m,
    )


# ==============================================================================
# ۷. طراحی وصله وسط مهاربند ضربدری X (شکل ۱۵-۱۱۰ و ۱۵-۱۱۱ اصغری)
# ==============================================================================
@dataclass
class XBraceSpliceResult:
    """خروجی طراحی وصله پیوستگی در تقاطع وسط مهاربند ضربدری (کششی-فشاری با تأمین I و ظرفیت محوری)."""
    story: str
    brace_labels: List[str]
    brace_section: str
    seismic_system: str
    is_tension_only: bool
    t_demand_kN: float
    c_demand_kN: float
    mid_plate_spec: str
    cover_plate_spec: str
    cover_plate_t_mm: float
    cover_plate_b_mm: float
    cover_plate_L_mm: float
    weld_aw_mm: float
    weld_L_per_side_mm: float
    i_brace_cm4: float
    i_splice_cm4: float
    weight_steel_kg: float
    is_ok: bool
    checks: List[CheckItem] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["checks"] = [c.to_dict() for c in self.checks]
        return d


def design_x_brace_center_splice(
    brace: BraceData,
    params: DesignParameters,
    cfg: Optional[BracingDesignConfig] = None,
    brace_labels: Optional[List[str]] = None,
) -> XBraceSpliceResult:
    """
    طراحی وصله تقاطع وسط مهاربند ضربدری (اصغری ص۳۱۴–۳۱۵، شکل ۱۵-۱۱۰ و ۱۵-۱۱۱):
      • در حالت کششی‌تنها (OCBF): فقط ورق میانی
      • در حالت کششی-فشاری (SCBF و متداول): علاوه بر ورق میانی، ورق‌های پوششی در دو طرف برای تأمین
        هم مقاومت محوری (T_exp / C_exp) و هم ممان اینرسی خارج از صفحه (I_splice ≥ I_brace_cut)!
    """
    assert brace.section is not None and brace.section.area > 0
    c = cfg or BracingDesignConfig()
    sec = brace.section
    ps_lbl, fy_p, fu_p, _, _ = _plate_fy_fu_mpa(c.plate_steel, params)
    el_lbl, fue_mpa = _electrode_fue_mpa(c.electrode_grade)
    dem = compute_brace_connection_demands(brace, c, params, is_x_brace=True)
    T_req, C_req = float(dem["T_req_kN"]), float(dem["C_req_kN"])
    P_gov = max(T_req, C_req)
    phi_y, phi_r = float(dem["phi_yield"]), float(dem["phi_rupture"])

    d_br = max(80.0, sec.d * 1000.0)
    bf_br = max(80.0, (sec.bf if sec.bf > 0 else sec.d) * 1000.0)
    i_br_cm4 = max(sec.i22, sec.i33) * 1e8 if (sec.i22 > 0 or sec.i33 > 0) else (sec.area * 1e4) * ((0.35 * d_br / 10.0) ** 2)
    is_t_only = bool(c.is_tension_only_brace and str(c.seismic_system).upper() != "SCBF")

    # ورق میانی (تک‌ورق بین مقاطع یا ورق اتصال سراسری)
    b_mid = round(max(d_br, bf_br) * 1.15 / 10.0) * 10.0
    t_mid = _snap_plate_mm(max(10.0, (0.5 * P_gov * 1000.0) / max(1.0, phi_y * b_mid * fy_p)), c.available_plates_mm, lo_mm=10.0)
    mid_spec = f"PL{int(t_mid)}×{int(b_mid)}×{int(b_mid)}"

    checks: List[CheckItem] = []
    notes: List[str] = []

    if is_t_only:
        t_cov, b_cov, L_cov = 0.0, 0.0, 0.0
        cov_spec = "ندارد (رفتار کششی‌تنها — شکل ۱۵-۱۱۰)"
        i_sp_cm4 = (b_mid * (t_mid ** 3) / 12.0) * 1e-4
        aw_sp = _min_fillet_weld_mm(t_mid, max(6.0, sec.tf * 1000.0))
        L_w_side = max(180.0, math.ceil((P_gov * 1000.0) / max(1.0, 4.0 * phi_r * 0.60 * fue_mpa * 0.707 * aw_sp) / 10.0) * 10.0)
        checks.append(CheckItem("مقاومت کششی ورق میانی وصله X", "اصغری شکل ۱۵-۱۱۰", round(T_req, 1), round(phi_y * b_mid * t_mid * fy_p * 1e-3, 1), "kN"))
    else:
        # ورق‌های پوششی دوطرفه (2PL) — تأمین هم ظرفیت محوری و هم ممان اینرسی خارج از صفحه (شکل ۱۵-۱۱۱)
        b_cov = round(max(80.0, d_br * 0.90) / 5.0) * 5.0
        h_arm = 0.5 * bf_br
        t_cov = 10.0
        i_sp_cm4 = 0.0
        for tc_try in sorted(c.available_plates_mm):
            if tc_try < 10.0:
                continue
            t_cov = tc_try
            # I_splice دو ورق پوششی در فاصله ±(bf/2 + tc/2) از محور خنثی عضو قطع‌شده
            y_c = h_arm + 0.5 * t_cov
            i_sp_mm4 = 2.0 * (b_cov * (t_cov ** 3) / 12.0 + b_cov * t_cov * (y_c ** 2))
            i_sp_cm4 = i_sp_mm4 * 1e-4
            cap_ax = phi_y * (2.0 * b_cov * t_cov) * fy_p * 1e-3
            if i_sp_cm4 >= i_br_cm4 and cap_ax >= P_gov:
                break

        aw_sp = max(_min_fillet_weld_mm(t_cov, max(6.0, sec.tf * 1000.0)), 6.0)
        L_w_side = max(180.0, math.ceil((P_gov * 1000.0) / max(1.0, 4.0 * phi_r * 0.60 * fue_mpa * 0.707 * aw_sp) / 10.0) * 10.0)
        L_cov = round((2.0 * L_w_side + b_mid + 40.0) / 10.0) * 10.0
        cov_spec = f"2×PL{int(t_cov)}×{int(b_cov)}×{int(L_cov)}"

        checks.append(CheckItem("ظرفیت محوری ورق‌های پوششی وصله وسط X", "اصغری شکل ۱۵-۱۱۱", round(P_gov, 1), round(phi_y * 2.0 * b_cov * t_cov * fy_p * 1e-3, 1), "kN"))
        checks.append(CheckItem("تأمین پیوستگی خمشی (I_splice ≥ I_brace)", "اصغری ص۳۱۴", round(i_br_cm4, 1), round(i_sp_cm4, 1), "cm⁴"))
        checks.append(CheckItem("جوش ورق‌های پوششی به مهاربند قطع‌شده", "10-2-9-2", round(P_gov, 1), round(4.0 * L_w_side * phi_r * 0.60 * fue_mpa * 0.707 * aw_sp * 1e-3, 1), "kN"))
        notes.append("طبق شکل ۱۵-۱۱۱ اصغری، یک مهاربند پیوسته عبور کرده و مهاربند دوم توسط ورق میانی + دو ورق پوششی پیوستگی کامل (محوری و خمشی) می‌یابد.")

    wt_kg = ((b_mid * b_mid * t_mid) + (2.0 * b_cov * L_cov * t_cov)) * 7.85e-6
    return XBraceSpliceResult(
        story=brace.story, brace_labels=list(brace_labels or [brace.label]),
        brace_section=brace.section_name, seismic_system=str(c.seismic_system).upper(),
        is_tension_only=is_t_only, t_demand_kN=round(T_req, 1), c_demand_kN=round(C_req, 1),
        mid_plate_spec=mid_spec, cover_plate_spec=cov_spec,
        cover_plate_t_mm=round(t_cov, 1), cover_plate_b_mm=round(b_cov, 1), cover_plate_L_mm=round(L_cov, 1),
        weld_aw_mm=round(aw_sp, 1), weld_L_per_side_mm=round(L_w_side, 1),
        i_brace_cm4=round(i_br_cm4, 1), i_splice_cm4=round(i_sp_cm4, 1),
        weight_steel_kg=round(wt_kg, 2), is_ok=all(x.is_ok for x in checks),
        checks=checks, notes=notes,
    )


# ==============================================================================
# ۸. طراحی تیر پیوند مهاربند واگرا (EBF Link — بند ۱۰-۳-۴-۳ مبحث ۱۰ ویرایش ۱۴۰۱)
# ==============================================================================
@dataclass
class EBFLinkDesignResult:
    """خروجی کامل طراحی تیر پیوند مهاربند واگرا (مقطع I و باکس ساخته‌شده — مبحث ۱۰ ۱۴۰۱)."""
    link_name: str
    section_name: str
    link_length_e_m: float
    link_class: str                    # "SHORT_SHEAR" | "INTERMEDIATE" | "LONG_FLEXURAL"
    rho_e: float                       # e / (Mp / Vp)
    gamma_p_limit_rad: float           # حداکثر دوران غیرالاستیک مجاز

    vp_kN: float
    mp_kNm: float
    vn_link_kN: float                  # min(Vp, 2*Mp/e)
    phi_vn_design_kN: float            # 0.9 * Vn

    # نیروهای ظرفیتی برای طراحی اعضای خارج از تیر پیوند (بند ۱۰-۳-۴-۳-۳)
    vu_outside_brace_beam_kN: float    # 1.25*Ry*Vn (مقطع I) یا 1.40*Ry*Vn (مقطع باکس)
    mu_outside_end_kNm: float
    vu_column_capacity_kN: float       # 1.10*Ry*Vn یا 0.88*vu_outside

    # جزئیات سخت‌کننده‌های تیر پیوند
    end_stiffener_width_mm: float
    end_stiffener_thickness_mm: float
    end_stiffener_sides: int
    inter_stiffener_needed: bool
    inter_stiffener_spacing_mm: float
    inter_stiffener_width_mm: float
    inter_stiffener_thickness_mm: float
    inter_stiffener_sides: int         # 2 اگر d >= 650mm (بند ۱۰-۳-۴-۳-۵-۲-ت-۱)
    stiffener_weld_mm: float

    checks: List[CheckItem] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)

    # فیلدهای تکمیلی فاز ۸-۱ (دارای پیش‌فرض جهت سازگاری عقب‌رو)
    is_box_link: bool = False
    ry_link: float = 1.20
    axial_ratio: float = 0.0
    rho_prime_axial: float = 0.0
    e_max_axial_m: float = 0.0
    gamma_p_demand_rad: float = 0.0
    stiffener_flange_weld_mm: float = 6.0
    lateral_bracing_force_kN: float = 0.0       # 0.06*Ry*Fy*Z / h0 (بند ۱۰-۳-۲-۸-۳)
    link_to_col_vu_kN: float = 0.0              # Ry*Vn (بند ۱۰-۳-۴-۳-۶-۴-پ)
    link_to_col_mu_kNm: float = 0.0             # min(Mp, 0.5*e*Vn) (بند ۱۰-۳-۴-۳-۶-۴-ت)
    is_ok: bool = True

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["checks"] = [c.to_dict() for c in self.checks]
        return d


def design_ebf_link(
    link_name: str,
    sec: SectionGeometry,
    mat: MaterialProps,
    link_length_e_m: float,
    params: DesignParameters,
    vu_analysis_kN: float = 0.0,
    pu_analysis_kN: float = 0.0,
    gamma_p_rad: Optional[float] = None,
    delta_p_m: float = 0.0,
    bay_L_m: float = 6.0,
    story_h_m: float = 3.5,
    ebf_layout: str = "CENTER",        # "CENTER" | "SIDE_SINGLE" | "SIDE_DOUBLE"
) -> EBFLinkDesignResult:
    """
    طراحی کامل تیر پیوند مهاربند واگرا مطابق بند ۱۰-۳-۴-۳ مبحث دهم (ویرایش ۱۴۰۱):
      • پشتیبانی از هر دو مقطع I شکل و قوطی‌شکل ساخته‌شده از ورق (Box Link)
      • اصلاح کامل فشردگی جدول ۱۰-۳-۲-۴ با Ry·Fy و Ca = Pu/(Ry·Fy·Ag) (آستانه 0.113)
      • اصلاح آستانه سخت‌کننده میانی دوطرفه به 650mm + جوش جان (Fy·Ast) و بال (0.25·Fy·Ast)
      • کنترل محدودیت طول تحت بار محوری ρ' (روابط ۱۰-۳-۴-۳-۵ و ۶) + دوران γp (شکل ۱۰-۳-۴-۳-۲)
    """
    fy_p, _ = get_plate_fy_fu(params)
    fue = get_weld_fue(params)
    d, bf, tf, tw = sec.d, sec.bf, sec.tf, sec.tw
    e_len = max(0.20, float(link_length_e_m))
    is_box = (str(sec.shape_family or "").upper() == "BOX") or ("BOX" in (sec.name or "").upper())

    ry, _, _ = get_mabhas10_ry_rt(sec, mat)
    ry_fy = ry * mat.fy
    root_efy = math.sqrt(mat.e / max(1.0, ry_fy))

    h_w = max(0.02, d - 2.0 * tf)
    a_lw = (2.0 * h_w * tw) if is_box else (h_w * tw)
    area_eff = sec.area if sec.area > 0 else (2.0 * bf * tf + a_lw)
    py = area_eff * mat.fy
    z_eff = sec.z33 if sec.z33 > 0 else (bf * tf * (d - tf) + 0.25 * (2.0 * tw if is_box else tw) * (h_w ** 2))

    # ۱) مقاومت برشی و خمشی پلاستیک تیر پیوند (روابط ۱۰-۳-۴-۳-۳ و ۴)
    vp0 = 0.60 * mat.fy * a_lw
    mp0 = mat.fy * z_eff
    axial_ratio = abs(pu_analysis_kN) / max(1e-6, py)
    if axial_ratio > 0.15:
        vp = vp0 * math.sqrt(max(0.05, 1.0 - axial_ratio ** 2))
        mp = min(mp0, mp0 * max(0.05, (1.0 - axial_ratio) / 0.85))
    else:
        vp, mp = vp0, mp0

    rho_e = e_len / max(1e-6, mp / vp)
    if rho_e <= 1.6:
        link_cls = "SHORT_SHEAR"
        gp_lim = 0.08
    elif rho_e < 2.6:
        link_cls = "INTERMEDIATE"
        gp_lim = 0.08 - (rho_e - 1.6) * 0.06
    else:
        link_cls = "LONG_FLEXURAL"
        gp_lim = 0.02

    # محاسبه دوران پلاستیک γp از دریفت پلاستیک (شکل ۱۰-۳-۴-۳-۲)
    gp_demand = 0.0
    if delta_p_m > 0.0 and story_h_m > 0.5:
        fac_geo = (bay_L_m / (2.0 * e_len * story_h_m)) if str(ebf_layout).upper() == "SIDE_DOUBLE" else (bay_L_m / (e_len * story_h_m))
        gp_demand = fac_geo * delta_p_m
    gp_used = float(gamma_p_rad) if gamma_p_rad is not None else (gp_demand if gp_demand > 0 else gp_lim)

    # ۲) کنترل فشردگی لرزه‌ای جدول ۱۰-۳-۲-۴ (ویرایش ۱۴۰۱ با Ry·Fy!)
    checks: List[CheckItem] = []
    notes: List[str] = [
        "بند ۱۰-۳-۴-۳-۵-۲: استفاده از ورق مضاعف روی جان تیر پیوند و ایجاد هرگونه سوراخ در جان تیر پیوند اکیداً ممنوع است.",
        "بند ۱۰-۳-۴-۳-۵-۳: سرتاسر طول تیر پیوند ناحیه حفاظت‌شده (Protected Zone) محسوب می‌شود.",
    ]
    ca = abs(pu_analysis_kN) / max(1e-6, ry * py)

    if is_box:
        b_in = max(0.02, bf - 2.0 * tw)
        lam_f = b_in / max(1e-5, tf)
        lim_f = 0.55 * root_efy  # جدول 10-3-2-4 ردیف 7 (λhd)
        lam_w = h_w / max(1e-5, tw)
        # استثنای بند 10-3-4-3-5-2-الف: اگر e <= 1.6Mp/Vp جان باکس می‌تواند λmd=1.67 باشد
        lim_w = (1.67 if rho_e <= 1.6 else 0.64) * root_efy
        checks.append(CheckItem("فشردگی لرزه‌ای بال تیر پیوند باکس (ردیف ۷)", "جدول 10-3-2-4", round(lam_f, 2), round(lim_f, 2), "-"))
        checks.append(CheckItem("فشردگی لرزه‌ای جان تیر پیوند باکس (ردیف ۸)", "جدول 10-3-2-4", round(lam_w, 2), round(lim_w, 2), "-"))
        ix = sec.i33 if sec.i33 > 0 else (bf * (d**3) - b_in * (h_w**3)) / 12.0
        iy = sec.i22 if sec.i22 > 0 else (d * (bf**3) - h_w * (b_in**3)) / 12.0
        checks.append(CheckItem("شرط نسبت ممان اینرسی باکس (Iy / Ix > 0.67)", "10-3-4-3-5-2-الف", 0.67, round(iy / max(1e-9, ix), 3), "-", passed=(iy > 0.67 * ix)))
    else:
        lam_f = (bf / 2.0) / max(1e-5, tf)
        # استثنای بند 10-3-4-3-5-2-الف: برای e <= 1.6Mp/Vp بال می‌تواند λmd=0.38 باشد
        lim_f = (0.38 if rho_e <= 1.6 else 0.30) * root_efy
        lam_w = h_w / max(1e-5, tw)
        if ca <= 0.113:
            lim_w = 2.45 * (1.0 - 1.04 * ca) * root_efy
        else:
            lim_w = max(1.56 * root_efy, 2.26 * (1.0 - 0.38 * ca) * root_efy)
        checks.append(CheckItem(f"فشردگی لرزه‌ای بال تیر پیوند ({'λmd' if rho_e <= 1.6 else 'λhd'})", "جدول 10-3-2-4 (ردیف 1)", round(lam_f, 2), round(lim_f, 2), "-"))
        checks.append(CheckItem("فشردگی لرزه‌ای جان تیر پیوند (λhd با Ry·Fy)", "جدول 10-3-2-4 (ردیف 6)", round(lam_w, 2), round(lim_w, 2), "-"))

    # ۳) مقاومت برشی اسمی و نیروهای ظرفیتی (بند ۱۰-۳-۴-۳-۳)
    vn_link = min(vp, 2.0 * mp / e_len)
    phi_vn = 0.90 * vn_link
    fac_out = 1.40 if is_box else 1.25
    vu_out_brace = fac_out * ry * vn_link
    mu_out_end = min(fac_out * ry * mp, 0.5 * e_len * vu_out_brace)
    vu_col_cap = 0.88 * vu_out_brace

    if vu_analysis_kN > 0:
        checks.append(CheckItem("ظرفیت برشی طراحی تیر پیوند (0.9·Vn)", "10-3-4-3-5-2-ب", round(vu_analysis_kN, 1), round(phi_vn, 1), "kN"))
    if gp_demand > 0:
        checks.append(CheckItem("دوران پلاستیک تیر پیوند (γp ≤ γp,lim)", "10-3-4-3-4-1", round(gp_demand, 4), round(gp_lim, 4), "rad"))

    # محدودیت طول تیر پیوند تحت بار محوری ρ' (روابط ۱۰-۳-۴-۳-۵ تا ۷)
    rho_prime = 0.0
    e_max_ax = 0.0
    if axial_ratio > 0.15:
        vr_ref = max(vu_analysis_kN, 0.5 * vn_link)
        rho_prime = axial_ratio / max(1e-6, vr_ref / max(1e-6, vp0))
        e_max_ax = (1.6 * mp / vp) if rho_prime <= 0.5 else (1.6 * mp / vp) * max(0.25, 1.15 - 0.3 * rho_prime)
        checks.append(CheckItem("محدودیت طول تیر پیوند در حضور بار محوری (ρ')", "10-3-4-3-5-2-پ", round(e_len, 3), round(e_max_ax, 3), "m", f"Pu/Py={axial_ratio:.2f}, ρ'={rho_prime:.2f}"))

    # ۴) طراحی سخت‌کننده‌های انتهایی و میانی (بند ۱۰-۳-۴-۳-۵-۲-ت)
    if is_box:
        b_in = max(0.04, bf - 2.0 * tw)
        b_end = max(0.04, round_up_mm(0.5 * b_in, 5.0))
        t_end = snap_plate_thickness_m(max(0.75 * tw, 0.012), min_t_m=0.012, available_mm=params.available_plate_thicknesses_mm, max_t_mm=params.max_plate_thickness_mm)
        end_sides = 2
        inter_sides = 2
        b_int = b_end
        t_int = t_end
        inter_needed = (rho_e <= 1.6) and ((h_w / max(1e-5, tw)) >= 0.67 * root_efy)
        s_inter = max(0.10, round_down_mm(20.0 * tw - 0.125 * h_w, 10.0)) if inter_needed else 0.0
    else:
        b_end = max(0.04, round_up_mm(0.5 * (bf - tw), 5.0))
        t_end = snap_plate_thickness_m(max(0.75 * tw, 0.010), min_t_m=0.010, available_mm=params.available_plate_thicknesses_mm, max_t_mm=params.max_plate_thickness_mm)
        end_sides = 2
        inter_sides = 2 if d >= 0.650 else 1   # اصلاح دقیق به 650mm مطابق مبحث ۱۰ (۱۴۰۱)
        b_int = max(0.04, round_up_mm(0.5 * bf - tw, 5.0))
        t_int = snap_plate_thickness_m(max(tw, 0.010), min_t_m=0.010, available_mm=params.available_plate_thicknesses_mm, max_t_mm=params.max_plate_thickness_mm)
        inter_needed = True
        s_inter = 0.0
        if rho_e <= 1.6:
            gp_cl = max(0.02, min(0.08, gp_used))
            coeff = 52.0 - ((gp_cl - 0.02) / 0.06) * 22.0
            s_inter = max(0.10, round_down_mm(coeff * tw - d / 5.0, 10.0))
            notes.append(f"تیر پیوند کوتاه (برشی): سخت‌کننده‌های میانی با حداکثر فاصله {s_inter*1000:.0f}mm ({'دوطرفه' if inter_sides==2 else 'تک‌طرفه'}).")
        elif rho_e < 2.6:
            gp_cl = max(0.02, min(0.08, gp_used))
            coeff = 52.0 - ((gp_cl - 0.02) / 0.06) * 22.0
            s_inter = max(0.10, round_down_mm(coeff * tw - d / 5.0, 10.0))
            notes.append(f"تیر پیوند میانی: سخت‌کننده در فاصله 1.5·bf={1.5*bf*1000:.0f}mm از دو سر + میانی با فاصله {s_inter*1000:.0f}mm.")
        elif rho_e <= 5.0:
            s_inter = round_down_mm(1.5 * bf, 10.0)
            notes.append(f"تیر پیوند بلند (خمشی): یک سخت‌کننده میانی در فاصله 1.5·bf={s_inter*1000:.0f}mm از هر انتها.")
        else:
            inter_needed = False
            notes.append("تیر پیوند بسیار بلند (e > 5Mp/Vp): سخت‌کننده میانی الزامی نیست.")

    # جوش سخت‌کننده به جان (Fy·Ast) و به هر بال (0.25·Fy·Ast)
    a_st = b_end * t_end
    aw_st_web, _, _, _ = select_fillet_weld_size((a_st * fy_p) / max(0.1, 2.0 * h_w), t_end, tw, fue, min_override_m=0.006)
    aw_st_flange, _, _, _ = select_fillet_weld_size((0.25 * a_st * fy_p) / max(0.05, 2.0 * b_end), t_end, tf, fue, min_override_m=0.006)

    # مهار جانبی دو سر تیر پیوند (بند ۱۰-۳-۴-۳-۴-۲ و ۱۰-۳-۲-۸-۳: 0.06*Ry*Fy*Z / h0)
    h0 = max(0.05, d - tf)
    lat_brace_kN = (0.06 * ry * mp0) / h0
    # مقاومت موردنیاز اتصال تیر پیوند به ستون (بند ۱۰-۳-۴-۳-۶-۴)
    l2c_vu = ry * vn_link
    l2c_mu = min(mp, 0.5 * e_len * vn_link)

    return EBFLinkDesignResult(
        link_name=link_name,
        section_name=sec.name,
        link_length_e_m=round(e_len, 3),
        link_class=link_cls,
        rho_e=round(rho_e, 2),
        gamma_p_limit_rad=round(gp_lim, 3),
        vp_kN=round(vp, 2),
        mp_kNm=round(mp, 2),
        vn_link_kN=round(vn_link, 2),
        phi_vn_design_kN=round(phi_vn, 2),
        vu_outside_brace_beam_kN=round(vu_out_brace, 2),
        mu_outside_end_kNm=round(mu_out_end, 2),
        vu_column_capacity_kN=round(vu_col_cap, 2),
        end_stiffener_width_mm=round(b_end * 1000.0, 1),
        end_stiffener_thickness_mm=round(t_end * 1000.0, 1),
        end_stiffener_sides=end_sides,
        inter_stiffener_needed=inter_needed,
        inter_stiffener_spacing_mm=round(s_inter * 1000.0, 1),
        inter_stiffener_width_mm=round(b_int * 1000.0, 1),
        inter_stiffener_thickness_mm=round(t_int * 1000.0, 1),
        inter_stiffener_sides=inter_sides,
        stiffener_weld_mm=round(aw_st_web * 1000.0, 1),
        checks=checks,
        notes=notes,
        is_box_link=is_box,
        ry_link=ry,
        axial_ratio=round(axial_ratio, 3),
        rho_prime_axial=round(rho_prime, 3),
        e_max_axial_m=round(e_max_ax, 3),
        gamma_p_demand_rad=round(gp_demand, 4),
        stiffener_flange_weld_mm=round(aw_st_flange * 1000.0, 1),
        lateral_bracing_force_kN=round(lat_brace_kN, 2),
        link_to_col_vu_kN=round(l2c_vu, 2),
        link_to_col_mu_kNm=round(l2c_mu, 2),
        is_ok=all(c.is_ok for c in checks),
    )


# ==============================================================================
# ۹. سازنده خودکار زیرمدل نصف‌دهانه تحلیل ظرفیتی EBF در ETABS (حفظ ۱۰۰٪ سازگاری)
# ==============================================================================
@dataclass
class EBFSubModelSpec:
    source_model_path: str
    story_name: str
    bay_beam_names: List[str]
    brace_names: List[str]
    link_beam_name: str
    link_result: EBFLinkDesignResult
    output_filename: str = "EBF_Capacity_SubModel.edb"


class EBFSubModelBuilder:
    def __init__(self, client: EtabsClient) -> None:
        self.client = client
        self.log = get_logger("EBFSubModel")

    @staticmethod
    def preview_plan(spec: EBFSubModelSpec) -> str:
        lr = spec.link_result
        return (
            f"طرح ساخت زیرمدل ظرفیتی EBF (فایل مقصد: {spec.output_filename}):\n"
            f"  • طبقه: {spec.story_name} | تیر پیوند: {spec.link_beam_name} ({lr.section_name}, e={lr.link_length_e_m}m)\n"
            f"  • نوع تیر پیوند: {lr.link_class} | برش اسمی Vn = {lr.vn_link_kN:.1f} kN (φVn={lr.phi_vn_design_kN:.1f} kN)\n"
            f"  • بار ظرفیتی اعمالی روی دو انتهای تیر پیوند (بند ۱۰-۳-۴-۳-۳): Vu = {lr.vu_outside_brace_beam_kN:.1f} kN | Mu = {lr.mu_outside_end_kNm:.1f} kN·m\n"
            f"  • عملیات: کلون ایمن فایل ← حذف تیر پیوند ← اعمال بار ظرفیتی گرهی ← ساخت LoadCase 'EBF_CAP_LOAD'."
        )

    def build_capacity_submodel(
        self, spec: EBFSubModelSpec, output_dir: Optional[str | Path] = None
    ) -> str:
        src_path = Path(spec.source_model_path)
        if not src_path.exists():
            raise FileNotFoundError(f"فایل اصلی ETABS یافت نشد: {src_path}")
        dst_dir = Path(output_dir) if output_dir else (src_path.parent / "SteelConnPro_EBF_SubModels")
        dst_dir.mkdir(parents=True, exist_ok=True)
        dst_path = dst_dir / spec.output_filename

        with debug_step(f"ساخت زیرمدل نصف‌دهانه EBF: {dst_path.name}", "EBFSubModel"):
            shutil.copy2(src_path, dst_path)
            self.client.open_model_file(dst_path)
            self.client.unlock_model()
            sm = self.client.sap_model
            lr = spec.link_result
            ret_pts = sm.FrameObj.GetPoints(spec.link_beam_name, "", "")
            pt_i, pt_j = str(ret_pts[0]), str(ret_pts[1])
            check_oapi_ret(sm.FrameObj.Delete(spec.link_beam_name), f"FrameObj.Delete({spec.link_beam_name})")
            lp_name = "EBF_CAP_LOAD"
            try:
                sm.LoadPatterns.Add(lp_name, 8, 0.0, True)
            except Exception:
                pass
            val_i = [0.0, 0.0, lr.vu_outside_brace_beam_kN, 0.0, lr.mu_outside_end_kNm, 0.0]
            val_j = [0.0, 0.0, -lr.vu_outside_brace_beam_kN, 0.0, lr.mu_outside_end_kNm, 0.0]
            check_oapi_ret(sm.PointObj.SetLoadForce(pt_i, lp_name, val_i, True), f"PointObj.SetLoadForce({pt_i})")
            check_oapi_ret(sm.PointObj.SetLoadForce(pt_j, lp_name, val_j, True), f"PointObj.SetLoadForce({pt_j})")
            self.client.save_model(dst_path)
            get_diagnostics().record_clone_created(dst_path)
        self.log.info(f"✔ زیرمدل نصف‌دهانه EBF ذخیره شد: {dst_path}")
        return str(dst_path)


# ==============================================================================
# ۱۰. کنترل تیر مهاربند همگرا هفتی/هشتی (CBF Chevron — OCBF ۱۰-۳-۴-۱-۴-۱ و SCBF ۱۰-۳-۴-۲-۴-۲)
# ==============================================================================
@dataclass
class CBFChevronResult:
    """نتیجه کنترل تیر وسط مهاربند هفتی/هشتی (OCBF / SCBF)."""
    beam_name: str
    beam_section: str
    brace_section: str
    brace_angle_horiz_deg: float
    t_brace_expected_kN: float
    c_brace_buckling_kN: float
    c_brace_postbuckling_kN: float
    p_unbalanced_vertical_kN: float
    p_beam_axial_kN: float
    mu_midspan_kNm: float
    vu_beam_kN: float
    interaction_dcr: float
    is_ok: bool
    bearing_stiffener: Optional[BearingStiffenerResult] = None
    checks: List[CheckItem] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)
    seismic_system: str = "SCBF"
    story: str = ""
    beam_label: str = ""

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["checks"] = [c.to_dict() for c in self.checks]
        if self.bearing_stiffener:
            d["bearing_stiffener"] = self.bearing_stiffener.to_dict()
        return d


def design_cbf_chevron_beam(
    beam: BeamData,
    brace: BraceData,
    params: DesignParameters,
    k_brace: float = 1.0,
    brace_is_inverted_v: bool = True,
    seismic_system: str = "SCBF",
    omega_0: float = 2.0,
) -> CBFChevronResult:
    """
    کنترل تیر در مهاربند همگرا هفتی/هشتی (OCBF بند ۱۰-۳-۴-۱-۴-۱ و SCBF بند ۱۰-۳-۴-۲-۴-۲):
      • SCBF: T = Ry·Fy·Ag | C_post = 0.3 × 1.14·Fcre·Ag | فشردگی تیر λmd (جدول ۱۰-۳-۲-۴)
      • OCBF: T = min(Ry·Fy·Ag, T_Ω0E) | C_post = 0.3·Pn
    """
    if beam.section is None or not beam.section.is_valid_geometry:
        raise ValueError(f"مقطع تیر '{beam.name}' نامعتبر است.")
    if brace.section is None or brace.section.area <= 0:
        raise ValueError(f"مقطع مهاربند '{brace.name}' نامعتبر است.")

    sys_u = str(seismic_system or "SCBF").upper()
    b_sec = beam.section
    b_mat = beam.material or MaterialProps(name=params.plate_material_name, fy=params.plate_fy_mpa * 1000.0, fu=params.plate_fu_mpa * 1000.0)
    br_sec = brace.section
    br_mat = _get_brace_mat(brace, params)
    ry_br, _, _ = get_mabhas10_ry_rt(br_sec, br_mat)
    ry_bm, _, _ = get_mabhas10_ry_rt(b_sec, b_mat)

    theta_deg = max(15.0, min(75.0, 90.0 - float(brace.angle_deg_vertical or 45.0)))
    theta_rad = math.radians(theta_deg)

    ag_br = br_sec.area
    r_min = min(x for x in (br_sec.r22, br_sec.r33) if x > 1e-6) if (br_sec.r22 > 0 or br_sec.r33 > 0) else 0.05
    kl_r = (k_brace * max(0.5, float(brace.length_geom or 4.0))) / max(1e-5, r_min)
    fcre = compute_fcr_compression(ry_br * br_mat.fy, br_mat.e, kl_r)
    fcr_nom = compute_fcr_compression(br_mat.fy, br_mat.e, kl_r)

    t_exp = ry_br * br_mat.fy * ag_br
    if sys_u == "OCBF":
        ef = _extract_brace_etabs_forces_kN(brace, omega_0=omega_0)
        t_use = min(t_exp, ef["T_omega_kN"]) if ef["T_omega_kN"] > 1.0 else t_exp
        c_exp = fcr_nom * ag_br
        c_post = 0.30 * c_exp
    else:
        t_use = t_exp
        c_exp = 1.14 * fcre * ag_br
        c_post = 0.30 * c_exp

    p_unb = max(0.0, (t_use - c_post) * math.sin(theta_rad))
    p_axial = 0.5 * (t_use + c_post) * math.cos(theta_rad)

    l_bm = max(0.5, beam.length_real if beam.length_real > 0 else 6.0)
    qu = max(0.0, beam.qu_seismic)
    mu_mid = (p_unb * l_bm / 4.0) + (qu * (l_bm ** 2) / 8.0)
    vu_bm = (p_unb / 2.0) + (qu * l_bm / 2.0)

    phi_y_bm = 1.0 if sys_u == "SCBF" else 0.90  # بند 10-3-2-4-5-ب تحت E_cl
    phi_mn = phi_y_bm * b_mat.fy * b_sec.z33
    r_bm_min = min(x for x in (b_sec.r22, b_sec.r33) if x > 1e-6) if (b_sec.r22 > 0 or b_sec.r33 > 0) else 0.05
    fcr_bm = compute_fcr_compression(b_mat.fy, b_mat.e, (0.5 * l_bm) / max(1e-5, r_bm_min))
    a_bm = b_sec.area if b_sec.area > 0 else (2.0 * b_sec.bf * b_sec.tf + b_sec.d * b_sec.tw)
    phi_pn = phi_y_bm * fcr_bm * a_bm
    vn_bm = phi_y_bm * 0.60 * b_mat.fy * b_sec.d * b_sec.tw

    pr_ratio = p_axial / max(1e-6, phi_pn)
    mr_ratio = mu_mid / max(1e-6, phi_mn)
    dcr_h1 = (pr_ratio + (8.0 / 9.0) * mr_ratio) if pr_ratio >= 0.2 else (0.5 * pr_ratio + mr_ratio)

    checks = [
        CheckItem("اندرکنش خمش و نیروی محوری تیر شورون (H1-1)", "10-3-4-2-4-2" if sys_u == "SCBF" else "10-3-4-1-4-1", round(dcr_h1, 3), 1.0, "-"),
        CheckItem("ظرفیت برشی تیر شورون", "10-2-6", round(vu_bm, 1), round(vn_bm, 1), "kN"),
    ]
    if sys_u == "SCBF":
        lam_bf = (0.5 * b_sec.bf) / max(1e-5, b_sec.tf)
        lim_bf = 0.38 * math.sqrt(b_mat.e / max(1.0, ry_bm * b_mat.fy))
        checks.append(CheckItem("فشردگی بال تیر شورون SCBF (λmd)", "10-3-4-2-4-2-ب", round(lam_bf, 2), round(lim_bf, 2), "-"))

    lb_gusset = max(0.25, 1.5 * br_sec.d)
    bear_res = check_bearing_stiffener(
        target_name=f"Chevron_{beam.label}", sec=b_sec, mat=b_mat,
        pu_concentrated_kN=p_unb, lb_m=lb_gusset, params=params, is_near_end=False,
    )
    checks.extend(bear_res.checks)

    notes = ["تعبیه مهار جانبی در محل تلاقی مهاربندهای ۷/۸ به تیر جهت جلوگیری از کمانش جانبی-پیچشی الزامی است (بند ۱۰-۳-۴-۲-۴-۲-پ)."]
    if dcr_h1 > 1.0:
        notes.append(f"تیر '{beam.label}' تحت نیروی نامتعادل شورون (P_unb={p_unb:.0f} kN) نیاز به تقویت دارد (D/C={dcr_h1:.2f}).")
    if bear_res.stiffener_needed:
        notes.append("نصب سخت‌کننده اتکایی تمام‌عمق در وسط دهانه تیر (محل اتصال گاست مهاربند) الزامی است.")

    return CBFChevronResult(
        beam_name=beam.name, beam_section=beam.section_name, brace_section=brace.section_name,
        brace_angle_horiz_deg=round(theta_deg, 1),
        t_brace_expected_kN=round(t_use, 1), c_brace_buckling_kN=round(c_exp, 1),
        c_brace_postbuckling_kN=round(c_post, 1), p_unbalanced_vertical_kN=round(p_unb, 1),
        p_beam_axial_kN=round(p_axial, 1), mu_midspan_kNm=round(mu_mid, 1),
        vu_beam_kN=round(vu_bm, 1), interaction_dcr=round(dcr_h1, 3),
        is_ok=(dcr_h1 <= 1.0 and vu_bm <= vn_bm),
        bearing_stiffener=bear_res, checks=checks, notes=notes,
        seismic_system=sys_u, story=beam.story, beam_label=beam.label,
    )
