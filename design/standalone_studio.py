# -*- coding: utf-8 -*-
"""
design/standalone_studio.py
موتور جامع و ممیزی‌شده «طراحی و کنترل تکی بدون ETABS (Standalone Design & Check Studio)» — LRFD مبحث دهم ۱۴۰۱:
  • هم‌تراز ۱۰۰٪ با موتورهای اصلی پروژه (wfp, bfp, rbs, tree_splice, simple_welded, simple_bolted,
    continuous_beam, base_plate, column_splice, panel_zone, scwb, bracing, composite_floor)
  • پشتیبانی کامل از ۲ حالت DESIGN (طراحی خودکار) و CHECK (کنترل دستی مهندس ناظر)
  • سوییچ دقیق «طراحی ظرفیتی لرزه‌ای (capacity_design)» با ضرایب آیین‌نامه‌ای شفاف:
      - حالت ظرفیتی (لرزه‌ای مبحث ۱۰-۳-۷ / AISC 358): φd = 1.0 (تسلیم)، φn = 0.90 (گسیختگی/پیچ/جوش/قالبی)
      - حالت نیروی مستقیم (LRFD فصل ۱۰-۲): φy = 0.90 (تسلیم)، φu = 0.75 (گسیختگی/پیچ/جوش/قالبی)
  • لحاظ ماهیچه ریشه واقعی (r_fillet) مقاطع استاندارد IPE و IPB جهت تطابق دقیق A, I33, Z33, S33 با جدول اشتال
"""

from __future__ import annotations

import math
from dataclasses import asdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from config.catalogs import (
    BOLT_CATALOG,
    BOLT_GRADES,
    BOLT_ORDER,
    IPE_CATALOG_MM,
    IPB_CATALOG_MM,
    STANDARD_PLATE_THICKNESS_MM,
    get_fillet_weld_limits_m,
)
from config.project_config import DesignParameters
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
    calc_bolt_bearing_tearout,
    calc_bolt_shear_capacity,
    calc_fillet_weld_strength_per_m,
    compute_beam_seismic_demands,
    compute_beam_web_shear_capacity,
    get_bolt_properties,
    get_plate_fy_fu,
    get_weld_fue,
    round_up_mm,
    snap_plate_thickness_m,
)


# ==============================================================================
# ۱. کاتالوگ مقاطع استاندارد (به‌همراه شعاع ماهیچه ریشه DIN 1025 برای دقت اشتال)
# ==============================================================================
COMMON_PG_BOX_CFT_MM: Dict[str, Tuple[str, float, float, float, float]] = {
    "PG400x200x12x8":    ("I",   400.0, 200.0, 12.0,  8.0),
    "PG500x220x15x10":   ("I",   500.0, 220.0, 15.0, 10.0),
    "PG600x250x20x12":   ("I",   600.0, 250.0, 20.0, 12.0),
    "PG700x300x25x12":   ("I",   700.0, 300.0, 25.0, 12.0),
    "PG800x300x25x15":   ("I",   800.0, 300.0, 25.0, 15.0),
    "BOX300x300x15":     ("BOX", 300.0, 300.0, 15.0, 15.0),
    "BOX350x350x20":     ("BOX", 350.0, 350.0, 20.0, 20.0),
    "BOX400x400x20":     ("BOX", 400.0, 400.0, 20.0, 20.0),
    "BOX450x450x25":     ("BOX", 450.0, 450.0, 25.0, 25.0),
    "BOX500x500x25":     ("BOX", 500.0, 500.0, 25.0, 25.0),
    "BOX600x500x30":     ("BOX", 600.0, 500.0, 30.0, 30.0),
    "CFT-40x40x2-C30":   ("BOX", 400.0, 400.0, 20.0, 20.0),
    "CFT-50x50x2.5-C35": ("BOX", 500.0, 500.0, 25.0, 25.0),
    "CFT-60x60x2.5-C40": ("BOX", 600.0, 600.0, 25.0, 25.0),
    "CFT-70x50x3-C45":   ("BOX", 700.0, 500.0, 30.0, 30.0),
    "2UNP160":           ("BOX", 160.0, 130.0, 10.5, 15.0),
    "2UNP200":           ("BOX", 200.0, 150.0, 11.5, 17.0),
    "BOX200x200x10":     ("BOX", 200.0, 200.0, 10.0, 10.0),
}

# شعاع ماهیچه ریشه واقعی (mm) برای مقاطع نورد استاندارد IPE و IPB (DIN 1025 / جدول اشتال)
_ROLLED_FILLET_MM: Dict[str, float] = {
    "IPE140": 7.0,  "IPE160": 9.0,  "IPE180": 9.0,  "IPE200": 12.0,
    "IPE220": 12.0, "IPE240": 15.0, "IPE270": 15.0, "IPE300": 15.0,
    "IPE330": 18.0, "IPE360": 18.0, "IPE400": 21.0, "IPE450": 21.0,
    "IPE500": 21.0, "IPE550": 24.0, "IPE600": 24.0,
    "IPB160": 15.0, "IPB180": 15.0, "IPB200": 18.0, "IPB220": 18.0,
    "IPB240": 21.0, "IPB260": 24.0, "IPB280": 24.0, "IPB300": 27.0,
    "IPB320": 27.0, "IPB340": 27.0, "IPB360": 27.0, "IPB400": 27.0,
    "IPB450": 27.0, "IPB500": 27.0,
}

_STD_PLATE_MM = list(STANDARD_PLATE_THICKNESS_MM)


def _floor_weld_mm(val_m: float, min_mm: float = 4.0) -> float:
    """رُند به پایین بعد جوش به میلی‌متر صحیح کارگاهی (جلوگیری از aw=10.7mm)."""
    return max(min_mm, float(math.floor(val_m * 1000.0 + 1e-6))) / 1000.0


def _pick_std_plate_mm(t_req_mm: float, min_mm: float = 8.0) -> float:
    req = max(min_mm, float(t_req_mm))
    for t in _STD_PLATE_MM:
        if t >= req - 1e-6:
            return float(t)
    return math.ceil(req / 5.0) * 5.0


def _ceil_step(val: float, step: float = 10.0) -> float:
    return math.ceil(float(val) / max(1e-6, step)) * step


def get_standalone_catalog() -> Dict[str, Any]:
    """ارسال کاتالوگ مقاطع استاندارد (IPE, IPB, PG, BOX, CFT) جهت انتخاب سریع در فرم‌ها."""
    beams: List[Dict[str, Any]] = []
    for nm, (d, bf, tf, tw) in IPE_CATALOG_MM.items():
        beams.append({"name": nm, "family": "I", "d_mm": d, "bf_mm": bf, "tf_mm": tf, "tw_mm": tw})
    for nm, (d, bf, tf, tw) in IPB_CATALOG_MM.items():
        beams.append({"name": nm, "family": "I", "d_mm": d, "bf_mm": bf, "tf_mm": tf, "tw_mm": tw})
    for nm, (fam, d, bf, tf, tw) in COMMON_PG_BOX_CFT_MM.items():
        if fam == "I":
            beams.append({"name": nm, "family": fam, "d_mm": d, "bf_mm": bf, "tf_mm": tf, "tw_mm": tw})

    cols: List[Dict[str, Any]] = []
    for nm, (d, bf, tf, tw) in IPB_CATALOG_MM.items():
        cols.append({"name": nm, "family": "I", "d_mm": d, "bf_mm": bf, "tf_mm": tf, "tw_mm": tw})
    for nm, (fam, d, bf, tf, tw) in COMMON_PG_BOX_CFT_MM.items():
        if fam == "BOX":
            cols.append({"name": nm, "family": fam, "d_mm": d, "bf_mm": bf, "tf_mm": tf, "tw_mm": tw})
    return {"beams": beams, "columns": cols}


def _calc_fcr_compression(fy: float, e_mod: float, kl_r: float) -> float:
    """تنش بحرانی کمانش خمشی LRFD (بند ۱۰-۲-۵-۳ مبحث دهم)."""
    kl_r = max(1e-3, float(kl_r))
    fe = (math.pi ** 2) * e_mod / (kl_r ** 2)
    if fy / fe <= 2.25:
        return (0.658 ** (fy / fe)) * fy
    return 0.877 * fe


def _make_material(steel_grade: str = "ST37") -> MaterialProps:
    """هم‌تراز با STEEL_MATERIALS_CATALOG در config/catalogs.py (ST37=240/370، ST52=360/520)."""
    g = str(steel_grade or "ST37").upper()
    if "52" in g or "355" in g or "360" in g or "340" in g:
        return MaterialProps(
            name="ST52", fy=360_000.0, fu=520_000.0,
            efy=360_000.0 * 1.15, efu=520_000.0 * 1.15,
            e=200_000_000.0, source="DEFAULT",
        )
    return MaterialProps(
        name="ST37", fy=240_000.0, fu=370_000.0,
        efy=240_000.0 * 1.15, efu=370_000.0 * 1.15,
        e=200_000_000.0, source="DEFAULT",
    )


def _make_section(name: str, family: str, d_mm: float, bf_mm: float, tf_mm: float, tw_mm: float, mat_name: str = "ST37") -> SectionGeometry:
    """ساخت SectionGeometry دقیق (با لحاظ ماهیچه ریشه DIN 1025 برای مقاطع نورد استاندارد IPE و IPB)."""
    d = max(0.08, float(d_mm) / 1000.0)
    bf = max(0.05, float(bf_mm) / 1000.0)
    tf = max(0.004, float(tf_mm) / 1000.0)
    tw = max(0.004, float(tw_mm) / 1000.0)
    fam = str(family or "I").upper()
    nu = str(name or "").upper().replace(" ", "")
    r_f = 0.0

    if fam in ("BOX", "CFT", "HSS"):
        fam_use = "BOX"
        hw = max(0.01, d - 2.0 * tf)
        bw = max(0.01, bf - 2.0 * tw)
        area = max(1e-4, d * bf - hw * bw)
        i33 = (bf * d**3 - bw * hw**3) / 12.0
        i22 = (d * bf**3 - hw * bw**3) / 12.0
        z33 = (bf * d**2 - bw * hw**2) / 4.0
        z22 = (d * bf**2 - hw * bw**2) / 4.0
        as2 = 2.0 * d * tw
        as3 = 2.0 * bf * tf
    else:
        fam_use = "I"
        hw = max(0.01, d - 2.0 * tf)
        # لحاظ دقیق ۴ ماهیچه ریشه برای مقاطع نورد استاندارد IPE / IPB (تطابق ~0.2% با جدول اشتال!)
        r_f = _ROLLED_FILLET_MM.get(nu, 0.0) / 1000.0
        if r_f > 0.0 and (2.0 * r_f < hw) and (2.0 * r_f + tw < bf):
            a_fillet_1 = (1.0 - 0.25 * math.pi) * (r_f ** 2)
            a_fillet_tot = 4.0 * a_fillet_1
            # مرکز ثقل هر ماهیچه از گوشه تقاطع: c_f = r * (10 - 3*pi) / (12 - 3*pi) ≈ 0.2234 * r
            c_f = 0.2234 * r_f
            y_f = 0.5 * hw - c_f
            x_f = 0.5 * tw + c_f
            i_f_self = 0.00754 * (r_f ** 4)
            area = 2.0 * bf * tf + hw * tw + a_fillet_tot
            i33 = (tw * hw**3) / 12.0 + 2.0 * ((bf * tf**3) / 12.0 + bf * tf * ((d - tf) / 2.0)**2) + 4.0 * (i_f_self + a_fillet_1 * (y_f ** 2))
            i22 = (2.0 * tf * bf**3 + hw * tw**3) / 12.0 + 4.0 * (i_f_self + a_fillet_1 * (x_f ** 2))
            z33 = bf * tf * (d - tf) + 0.25 * tw * hw**2 + 4.0 * a_fillet_1 * y_f
            z22 = 0.5 * tf * bf**2 + 0.25 * hw * tw**2 + 4.0 * a_fillet_1 * x_f
        else:
            area = 2.0 * bf * tf + hw * tw
            i33 = (tw * hw**3) / 12.0 + 2.0 * ((bf * tf**3) / 12.0 + bf * tf * ((d - tf) / 2.0)**2)
            i22 = (2.0 * tf * bf**3 + hw * tw**3) / 12.0
            z33 = bf * tf * (d - tf) + 0.25 * tw * hw**2
            z22 = 0.5 * tf * bf**2 + 0.25 * hw * tw**2
        as2 = d * tw
        as3 = 2.0 * bf * tf * 5.0 / 6.0

    r33 = math.sqrt(max(1e-8, i33 / area))
    r22 = math.sqrt(max(1e-8, i22 / area))
    return SectionGeometry(
        name=name, shape_family=fam_use, material_name=mat_name,
        d=d, bf=bf, tf=tf, tw=tw, bf_bot=bf, tf_bot=tf, r_fillet=r_f,
        area=area, as2=as2, as3=as3,
        i33=i33, i22=i22, s33=i33 / (d / 2.0), s22=i22 / (bf / 2.0),
        z33=z33, z22=z22, r33=r33, r22=r22, source="MANUAL",
    )


def _make_design_params(d: Dict[str, Any]) -> DesignParameters:
    dp = DesignParameters()
    st_pl = str(d.get("plate_steel", d.get("steel_grade", "ST37")) or "ST37").upper()
    if "52" in st_pl or "355" in st_pl or "360" in st_pl:
        dp.plate_material_name = "ST52"
        dp.plate_fy_mpa = 360.0
        dp.plate_fu_mpa = 520.0
    else:
        dp.plate_material_name = "ST37"
        dp.plate_fy_mpa = 240.0
        dp.plate_fu_mpa = 370.0
    dp.electrode = str(d.get("electrode", "E70") or "E70").upper()
    dp.bolt_grade = str(d.get("bolt_grade", "10.9") or "10.9").upper()
    duc = str(d.get("ductility", "SMF") or "SMF").upper()
    dp.ductility_x = duc
    dp.ductility_y = duc
    return dp


def _checks_to_dicts(checks: List[CheckItem]) -> Tuple[List[Dict[str, Any]], float, bool, str]:
    out = []
    for c in checks:
        cd = c.to_dict() if hasattr(c, "to_dict") else dict(c)
        if not cd.get("code_ref"):
            cd["code_ref"] = cd.get("clause", "-")
        if not cd.get("formula_note"):
            cd["formula_note"] = cd.get("formula", "")
        out.append(cd)
    dcr_vals = [float(c.dcr) for c in checks if c.capacity > 1e-9 and c.passed is None]
    if not dcr_vals:
        dcr_vals = [float(c.dcr) for c in checks if c.capacity > 1e-9]
    max_dcr = round(max(dcr_vals), 3) if dcr_vals else 0.0
    all_ok = bool(checks) and all(c.is_ok for c in checks)
    gov_name = "-"
    if checks:
        worst = max(checks, key=lambda c: (0 if c.is_ok else 100.0) + float(c.dcr))
        gov_name = worst.name
    return out, max_dcr, all_ok, gov_name


def _check_beam_flange_net_section_f13(
    sec_b: SectionGeometry,
    mat_b: MaterialProps,
    d_hole_std_m: float,
    Mf_kNm: float,
    phi_flex: float = 0.90,
    is_seismic_capacity: bool = False,
) -> CheckItem:
    """
    کنترل صحیح گسیختگی مقطع خالص بال کششی تیر (مبحث ۱۰-۲-۶-۱۳-۱ / AISC 360 F13.1):
      - در حالت ظرفیتی لرزه‌ای (AISC 358-7): کنترل نسبت تسلیم پیش از گسیختگی بال (Yt·Fy·Afg ≤ Fu·Afn)
      - در حالت نیروی مستقیم LRFD: کنترل لنگر Mu ≤ φMn (بدون کاهش اگر Fu·Afn ≥ Yt·Fy·Afg؛ وگرنه با Sx کاهیده‌شده)
    """
    afg = sec_b.bf * sec_b.tf
    dh_net = d_hole_std_m + 0.002  # مبحث ۱۰-۲-۲-۴-۳ (+2mm تخریب لبه‌سوراخ در مقطع خالص)
    afn = max(1e-6, (sec_b.bf - 2.0 * dh_net) * sec_b.tf)
    yt = 1.0 if (mat_b.fy / max(1.0, mat_b.fu)) <= 0.80 + 1e-6 else 1.1
    lhs = mat_b.fu * afn
    rhs = yt * mat_b.fy * afg
    if is_seismic_capacity:
        return CheckItem(
            "ضابطه عدم گسیختگی مقطع خالص بال تیر (Yt·Fy·Afg ≤ Fu·Afn)",
            "10-2-6-13-1 / F13.1",
            rhs, lhs, "kN",
            f"Fu·Afn/Yt·Fy·Afg = {lhs/max(1e-6, rhs):.2f} (Afn/Afg={afn/afg:.2f})",
        )
    if lhs >= rhs - 1e-6:
        phi_mn = phi_flex * mat_b.fy * sec_b.z33
        return CheckItem(
            "گسیختگی مقطع خالص بال کششی تیر (بند ۱۰-۲-۶-۱۳-۱)",
            "10-2-6-13-1 / F13.1",
            Mf_kNm, phi_mn, "kN·m",
            f"Fu·Afn/Yt·Fy·Afg = {lhs/max(1e-6, rhs):.2f} ≥ 1.0 → بدون کاهش (φMn={phi_mn:.1f})",
        )
    phi_mn_red = phi_flex * (mat_b.fu * afn / max(1e-9, afg)) * sec_b.s33
    return CheckItem(
        "گسیختگی مقطع خالص بال کششی تیر (بند ۱۰-۲-۶-۱۳-۱)",
        "10-2-6-13-1 / F13.1",
        Mf_kNm, phi_mn_red, "kN·m",
        f"Afn/Afg={afn/afg:.2f} → φMn_red = {phi_flex:.2f}·(Fu·Afn/Afg)·Sx = {phi_mn_red:.1f}",
    )


def _calc_bfp_flange_block_shear(
    sec_b: SectionGeometry,
    mat_b: MaterialProps,
    n_rows: int,
    s_rows_m: float,
    le_long_m: float,
    le_trans_m: float,
    d_hole_std_m: float,
    phi_u: float = 0.90,
) -> float:
    """مقاومت گسیختگی قالبی در بال تیر BFP (مطابق دقیق design/bfp.py بند ۱۰-۲-۹-۴-۳)."""
    len_shear = (max(1, n_rows) - 1) * s_rows_m + le_long_m
    agv = 2.0 * len_shear * sec_b.tf
    anv = 2.0 * max(0.0, len_shear - (max(1, n_rows) - 0.5) * d_hole_std_m) * sec_b.tf
    ant = 2.0 * max(0.0, le_trans_m - 0.5 * d_hole_std_m) * sec_b.tf
    return phi_u * (min(0.6 * mat_b.fy * agv, 0.6 * mat_b.fu * anv) + 1.0 * mat_b.fu * ant)


# ==============================================================================
# ۲. ماژول ۱: اتصالات گیردار (WFP / BFP / RBS / TREE_SPLICE)
#    هم‌تراز ۱۰۰٪ با wfp.py / bfp.py / rbs.py / tree_splice.py در هر دو حالت DESIGN و CHECK
# ==============================================================================
def _apply_direct_rigid_design(
    conn_type: str,
    res: Any,
    sec_b: SectionGeometry,
    mat_b: MaterialProps,
    dp: DesignParameters,
    Mu_kNm: float,
    Vu_kN: float,
    qu_kN_m: float = 0.0,
    L_clear_m: float = 6.0,
) -> None:
    """طراحی خودکار مستقیم اتصال صلب تحت نیروهای تحلیلی کاربر (LRFD فصل ۱۰-۲ — وقتی تیک ظرفیتی خاموش است)."""
    from design.wfp import _design_web_double_angle
    from design.bfp import _design_bfp_web_plate
    from design.tree_splice import _design_flange_splice, _design_web_splice_and_col_tab

    fy_p, fu_p = get_plate_fy_fu(dp)       # kN/m^2
    fue = get_weld_fue(dp)                 # kN/m^2
    fy_b, fu_b = mat_b.fy, mat_b.fu
    d_m, bf_m, tf_m, tw_m = sec_b.d, sec_b.bf, sec_b.tf, sec_b.tw
    vn_beam, cv1, _ = compute_beam_web_shear_capacity(sec_b, mat_b)
    phi_y, phi_u = 0.90, 0.75
    checks: List[CheckItem] = []
    warns: List[str] = [
        "حالت طراحی با نیروی مستقیم (LRFD فصل ۱۰-۲: φy=0.90, φu=0.75) فعال است؛ برای قاب‌های لرزه‌ای IMF/SMF تیک طراحی ظرفیتی (Mpr) را روشن کنید."
    ]

    if conn_type == "WFP":
        # هندسه دقیق مطابق design/wfp.py (ذوزنقه پخ ۳۰° در بر ستون، بدون جوش عرضی سر ورق بالا!)
        b1 = max(0.05, round_up_mm(bf_m - 0.030, 5.0))
        b2 = round_up_mm(1.33 * bf_m, 5.0)
        b3 = round_up_mm(bf_m + 0.040, 5.0)
        lp2 = round_up_mm(((b2 - b1) / 2.0) / math.tan(math.radians(30.0)), 5.0)
        lp = lp2 + 0.025
        x_gap_bot = 0.020
        tu = Mu_kNm / max(0.06, d_m)

        t_top_req = max(tu / max(1e-6, phi_y * fy_p * b1), tu / max(1e-6, phi_u * fu_p * b1))
        t_bot_req = max(tu / max(1e-6, phi_y * fy_p * b3), tu / max(1e-6, phi_u * fu_p * b3))
        st52_up = False
        if max(t_top_req, t_bot_req) * 1000.0 > dp.max_plate_thickness_mm and fy_p < 350_000.0:
            fy_p, fu_p = get_plate_fy_fu(dp, upgraded_st52=True)
            t_top_req = max(tu / max(1e-6, phi_y * fy_p * b1), tu / max(1e-6, phi_u * fu_p * b1))
            t_bot_req = max(tu / max(1e-6, phi_y * fy_p * b3), tu / max(1e-6, phi_u * fu_p * b3))
            st52_up = True
            warns.append(f"برای رعایت سقف ضخامت ورق ({dp.max_plate_thickness_mm:.0f}mm)، ورق‌های بال به ST52 ارتقا یافتند.")

        ta = snap_plate_thickness_m(t_top_req, min_t_m=0.008, available_mm=dp.available_plate_thicknesses_mm, max_t_mm=dp.max_plate_thickness_mm)
        tb = snap_plate_thickness_m(t_bot_req, min_t_m=0.008, available_mm=dp.available_plate_thicknesses_mm, max_t_mm=dp.max_plate_thickness_mm)

        aw_min_a, aw_max_a = get_fillet_weld_limits_m(ta, tf_m)
        aw_min_b, aw_max_b = get_fillet_weld_limits_m(tb, tf_m)
        awa_top = max(aw_min_a, _floor_weld_mm(min(aw_max_a, max(aw_min_a, min(ta, tf_m) - 0.002)), min_mm=aw_min_a * 1000.0))
        awa_bot = max(aw_min_b, _floor_weld_mm(min(aw_max_b, max(aw_min_b, min(tb, tf_m) - 0.002)), min_mm=aw_min_b * 1000.0))

        w_cap_top = calc_fillet_weld_strength_per_m(awa_top, fue, phi=phi_u)
        w_cap_bot = calc_fillet_weld_strength_per_m(awa_bot, fue, phi=phi_u)
        l1 = round_up_mm(tu / max(1e-6, 2.0 * w_cap_top), 5.0)
        l2 = round_up_mm(tu / max(1e-6, 2.0 * w_cap_bot), 5.0)
        la = max(lp + 0.08, l1 + lp)
        lb = max(x_gap_bot + 0.08, l2 + x_gap_bot)

        # کنترل فلز پایه کنار خطوط جوش
        def _ext_bm(l_cur: float, l_unw: float, t_pl: float) -> float:
            t_ctrl = min(tf_m, t_pl)
            f_bm = min(1.0 * 0.6 * min(fy_p, fy_b) * t_ctrl, phi_u * 0.6 * min(fu_p, fu_b) * t_ctrl)
            while l_cur < 0.45 * L_clear_m:
                if (tu / max(1e-6, 2.0 * max(0.01, l_cur - l_unw))) <= f_bm:
                    break
                l_cur = round_up_mm(l_cur + 0.005, 5.0)
            return l_cur

        la = _ext_bm(la, lp, ta)
        lb = _ext_bm(lb, x_gap_bot, tb)
        l_final = round_up_mm(max(la, lb), 5.0)

        lw_top_eff = max(0.01, l_final - lp)
        lw_bot_eff = max(0.01, l_final - x_gap_bot)
        f_bm_top = min(1.0 * 0.6 * min(fy_p, fy_b) * min(tf_m, ta), phi_u * 0.6 * min(fu_p, fu_b) * min(tf_m, ta))

        checks.extend([
            CheckItem("ظرفیت برشی جان تیر", "10-2-7-2", Vu_kN, vn_beam, "kN", f"0.6*Fy*Aw*Cv1 (Cv1={cv1:.2f})"),
            CheckItem("تسلیم کششی ورق بال بالا (Plate A)", "10-2-4-2", tu, phi_y * fy_p * b1 * ta, "kN", f"0.90·Fy·b1·ta (PL {b1*1000:.0f}×{ta*1000:.0f})"),
            CheckItem("گسیختگی کششی ورق بال بالا", "10-2-4-2", tu, phi_u * fu_p * b1 * ta, "kN", "0.75·Fu·Ag"),
            CheckItem("تسلیم کششی ورق بال پایین (Plate B)", "10-2-4-2", tu, phi_y * fy_p * b3 * tb, "kN", f"0.90·Fy·b3·tb (PL {b3*1000:.0f}×{tb*1000:.0f})"),
            CheckItem("جوش طولی ورق بالا (بدون جوش عرضی)", "10-2-9-2", tu, 2.0 * lw_top_eff * w_cap_top, "kN", f"2×(L-lp={lw_top_eff*1000:.0f}mm), aw={awa_top*1000:.0f}mm (φ=0.75)"),
            CheckItem("جوش طولی ورق پایین", "10-2-9-2", tu, 2.0 * lw_bot_eff * w_cap_bot, "kN", f"2×(L-20={lw_bot_eff*1000:.0f}mm), aw={awa_bot*1000:.0f}mm (φ=0.75)"),
            CheckItem("برش فلز پایه بال در امتداد جوش ورق بالا", "10-2-9-4", tu / (2.0 * lw_top_eff), f_bm_top, "kN/m", f"t_ctrl={min(tf_m, ta)*1000:.1f}mm"),
        ])
        web_dict, web_checks, web_warns = _design_web_double_angle(
            d_beam=d_m, tf_beam=tf_m, tw_beam=tw_m, vf=Vu_kN,
            fy_plate=fy_p, fu_plate=fu_p, fy_beam=fy_b, fu_beam=fu_b, fue=fue,
            allowed_angles=dp.allowed_angles,
        )
        checks.extend(web_checks)
        warns.extend(web_warns)

        res.sh_m = l_final
        res.demands.update({"Mf_kNm": round(Mu_kNm, 2), "Vf_kN": round(Vu_kN, 2), "Tu_flange_kN": round(tu, 2), "demand_mode": "DIRECT"})
        res.geometry["sh_mm"] = round(l_final * 1000.0, 1)
        res.flange_connection["plate_steel"] = "ST52 (ارتقای خودکار)" if st52_up else dp.plate_material_name
        res.flange_connection["plate_top"].update({
            "t_mm": round(ta * 1000.0, 1), "b1_mm": round(b1 * 1000.0, 1),
            "b2_mm": round(b2 * 1000.0, 1), "lp_mm": round(lp * 1000.0, 1),
            "L_final_mm": round(l_final * 1000.0, 1), "weld_aw_mm": round(awa_top * 1000.0, 1),
        })
        res.flange_connection["plate_bottom"].update({
            "t_mm": round(tb * 1000.0, 1), "b3_mm": round(b3 * 1000.0, 1),
            "L_final_mm": round(l_final * 1000.0, 1), "weld_aw_mm": round(awa_bot * 1000.0, 1),
        })
        res.web_connection = web_dict
        res.checks = checks
        res.warnings = warns

    elif conn_type == "BFP":
        col_gap = 0.015
        bfa = bf_m
        tu = Mu_kNm / max(0.06, d_m)
        best = None
        for b_sz in BOLT_ORDER:
            bp = get_bolt_properties(b_sz, dp.bolt_grade, slip_critical=False)
            d_b = bp["d_m"]
            d_h_std = bp["hole_m"]               # قطر اسمی سوراخ استاندارد (برای lc پارگی)
            d_h_net = d_h_std + 0.002            # +2mm برای مقطع خالص An (مبحث ۱۰-۲-۲-۴-۳)
            bfn = bfa - 2.0 * d_h_net
            if bfn <= 0.03:
                continue
            s_rows = round_up_mm(3.0 * d_b, 5.0)
            le_long = round_up_mm(max(1.75 * d_b, 0.035), 5.0)
            g_cols = max(tw_m + 2.0 * 0.035, 0.55 * bf_m)
            le_trans = max(0.025, 0.5 * (bf_m - g_cols))

            rn_bolt_shear = calc_bolt_shear_capacity(bp["area_m2"], bp["fnv_kn_m2"], ns=1, phi=phi_u)
            rn_bm_brg, rn_bm_tear, _ = calc_bolt_bearing_tearout(d_b, d_h_std, tf_m, fu_b, s_rows, le_long, phi=phi_u)
            cap_1_bm = min(rn_bolt_shear, rn_bm_brg, rn_bm_tear)

            fy_use, fu_use = fy_p, fu_p
            st52_up = False
            tp_y = tu / max(1e-6, phi_y * fy_use * bfa)
            tp_u = tu / max(1e-6, phi_u * fu_use * bfn)
            if max(tp_y, tp_u) * 1000.0 > dp.max_plate_thickness_mm and fy_use < 350_000.0:
                fy_use, fu_use = get_plate_fy_fu(dp, upgraded_st52=True)
                tp_y = tu / max(1e-6, phi_y * fy_use * bfa)
                tp_u = tu / max(1e-6, phi_u * fu_use * bfn)
                st52_up = True

            t_plate = snap_plate_thickness_m(max(tp_y, tp_u), min_t_m=0.010, available_mm=dp.available_plate_thicknesses_mm, max_t_mm=dp.max_plate_thickness_mm)
            rn_pl_brg, rn_pl_tear, _ = calc_bolt_bearing_tearout(d_b, d_h_std, t_plate, fu_use, s_rows, le_long, phi=phi_u)
            cap_1 = max(1e-6, min(cap_1_bm, rn_pl_brg, rn_pl_tear))
            n_bolts = max(4, int(math.ceil(tu / cap_1)))
            if n_bolts % 2 != 0:
                n_bolts += 1
            n_rows = n_bolts // 2
            rn_block = _calc_bfp_flange_block_shear(sec_b, mat_b, n_rows, s_rows, le_long, le_trans, d_h_std, phi_u=phi_u)
            while tu > rn_block and n_rows < 8:
                n_rows += 1
                n_bolts = 2 * n_rows
                rn_block = _calc_bfp_flange_block_shear(sec_b, mat_b, n_rows, s_rows, le_long, le_trans, d_h_std, phi_u=phi_u)

            sh_fin = round_up_mm(col_gap + le_long + (n_rows - 1) * s_rows, 5.0)
            lf_pl = round_up_mm(sh_fin + le_long, 5.0)
            ru_b = tu / n_bolts
            f13_chk = _check_beam_flange_net_section_f13(sec_b, mat_b, d_h_std, Mu_kNm, phi_flex=0.90)
            cand_checks = [
                CheckItem("ظرفیت برشی جان تیر", "10-2-7-2", Vu_kN, vn_beam, "kN", f"0.6*Fy*Aw*Cv1 (Cv1={cv1:.2f})"),
                CheckItem("تسلیم کششی ورق بال (BFP)", "10-2-4-2", tu, phi_y * fy_use * bfa * t_plate, "kN", f"0.90·Fy·Ag (PL {bfa*1000:.0f}×{t_plate*1000:.0f})"),
                CheckItem("گسیختگی کششی ورق بال (BFP)", "10-2-4-2", tu, phi_u * fu_use * bfn * t_plate, "kN", f"0.75·Fu·An (An={bfn*t_plate*1e6:.0f} mm²)"),
                f13_chk,
                CheckItem(f"برش پیچ‌های بال ({n_bolts}×{b_sz}-{dp.bolt_grade})", "10-2-9-3", ru_b, rn_bolt_shear, "kN/bolt", f"n={n_bolts}, φrn={rn_bolt_shear:.1f} (φ=0.75)"),
                CheckItem("لهیدگی و پارگی در بال تیر", "10-2-9-3-10", ru_b, min(rn_bm_brg, rn_bm_tear), "kN/bolt", f"tf={tf_m*1000:.1f}mm"),
                CheckItem("لهیدگی و پارگی در ورق بال", "10-2-9-3-10", ru_b, min(rn_pl_brg, rn_pl_tear), "kN/bolt", f"tp={t_plate*1000:.0f}mm"),
                CheckItem("گسیختگی قالبی در بال تیر", "10-2-9-4-3", tu, rn_block, "kN", f"{n_rows} ردیف @ {s_rows*1000:.0f}mm"),
            ]
            best = (b_sz, d_b, d_h_std, t_plate, bfa, lf_pl, sh_fin, n_bolts, n_rows, s_rows, g_cols, le_long, le_trans, st52_up, cand_checks)
            if sh_fin <= d_m + 1e-6 and all(c.is_ok for c in cand_checks):
                break

        b_sz, d_b, d_h_std, t_plate, bfa, lf_pl, sh_fin, n_bolts, n_rows, s_rows, g_cols, le_long, le_trans, st52_up, fl_checks = best
        if st52_up:
            warns.append(f"برای رعایت سقف ضخامت ورق ({dp.max_plate_thickness_mm:.0f}mm)، ورق‌های بال BFP به ST52 ارتقا یافتند.")
        checks.extend(fl_checks)
        web_dict, web_checks, web_warns = _design_bfp_web_plate(
            d_beam=d_m, tf_beam=tf_m, tw_beam=tw_m, vf=Vu_kN,
            fy_plate=fy_p, fu_plate=fu_p, fu_beam=fu_b, fue=fue, params=dp,
        )
        checks.extend(web_checks)
        warns.extend(web_warns)

        res.sh_m = sh_fin
        res.demands.update({"Mf_kNm": round(Mu_kNm, 2), "Vf_kN": round(Vu_kN, 2), "Tu_flange_kN": round(tu, 2), "demand_mode": "DIRECT"})
        res.flange_connection.update({
            "plate_thickness_mm": round(t_plate * 1000.0, 1),
            "plate_length_mm": round(lf_pl * 1000.0, 1),
            "plate_width_mm": round(bfa * 1000.0, 1),
            "top_plate_width_beam_mm": round(bfa * 1000.0, 1),
            "bottom_plate_width_mm": round(bfa * 1000.0, 1),
            "bolt_type": b_sz,
            "bolt_grade": dp.bolt_grade,
            "bolt_diameter_mm": round(d_b * 1000.0, 1),
            "bolt_hole_mm": round(d_h_std * 1000.0, 1),
            "total_bolt_count": n_bolts,
            "bolt_rows": n_rows,
            "spacing_rows_mm": round(s_rows * 1000.0, 1),
            "gage_cols_mm": round(g_cols * 1000.0, 1),
            "edge_long_mm": round(le_long * 1000.0, 1),
            "edge_trans_mm": round(le_trans * 1000.0, 1),
            "sh_mm": round(sh_fin * 1000.0, 1),
            "plate_steel": "ST52 (ارتقای خودکار)" if st52_up else dp.plate_material_name,
        })
        res.web_connection = web_dict
        res.checks = checks
        res.warnings = warns

    elif conn_type == "RBS":
        a_m = round(0.60 * bf_m * 1000.0 / 5.0) * 5.0 / 1000.0
        b_m = round(0.75 * d_m * 1000.0 / 5.0) * 5.0 / 1000.0
        sh = a_m + 0.5 * b_m
        mu_at_rbs = max(0.35 * Mu_kNm, Mu_kNm - Vu_kN * sh + 0.5 * qu_kN_m * (sh ** 2))
        c_min_mm = math.ceil(0.10 * bf_m * 1000.0 / 5.0) * 5.0
        c_max_mm = math.floor(0.25 * bf_m * 1000.0 / 5.0) * 5.0
        c_best = max(c_min_mm, min(c_max_mm, round(0.20 * bf_m * 1000.0 / 5.0) * 5.0))
        c_try = c_best
        while c_try >= c_min_mm - 1e-6:
            z_try = max(1e-6, sec_b.z33 - 2.0 * (c_try / 1000.0) * tf_m * (d_m - tf_m))
            if 0.90 * fy_b * z_try >= mu_at_rbs:
                c_best = c_try
                break
            c_best = c_try
            c_try -= 5.0
        c_m = c_best / 1000.0
        R_m = (4.0 * (c_m ** 2) + (b_m ** 2)) / max(1e-6, 8.0 * c_m)
        z_rbs = max(1e-6, sec_b.z33 - 2.0 * c_m * tf_m * (d_m - tf_m))
        phi_mn_rbs = 0.90 * fy_b * z_rbs
        phi_mn_full = 0.90 * fy_b * sec_b.z33
        if Mu_kNm > phi_mn_full + 1e-3:
            warns.append(
                f"توجه: لنگر مستقیم Mu={Mu_kNm:.1f} kN·m از ظرفیت خمشی LRFD مقطع کامل تیر (φMn={phi_mn_full:.1f} kN·m) بیشتر است. "
                f"(در حالت ظرفیتی لرزه‌ای ملاک مقایسه Mpe=Ry·Fy·Z={mat_b.ry*fy_b*sec_b.z33:.1f} kN·m با φ=1.0 است.)"
            )
        checks.extend([
            CheckItem("ظرفیت خمشی مقطع کاهش‌یافته RBS (در فاصله sh)", "10-2-6 / 10-3-7-2", mu_at_rbs, phi_mn_rbs, "kN·m", f"Mu@RBS=Mu-Vu·sh+0.5qu·sh² | c={c_m*1000:.0f}mm, Z_RBS={z_rbs*1e6:.0f} cm³"),
            CheckItem("ظرفیت خمشی مقطع کامل تیر در بر ستون", "10-2-6", Mu_kNm, phi_mn_full, "kN·m", f"φMn=0.90·Fy·Z (Z={sec_b.z33*1e6:.0f} cm³)"),
            CheckItem("ظرفیت برشی جان تیر", "10-2-7-2", Vu_kN, vn_beam, "kN", f"0.6*Fy*Aw*Cv1 (Cv1={cv1:.2f})"),
        ])
        vf_orig = max(1e-6, float(res.demands.get("Vf_kN", Vu_kN) or Vu_kN))
        scale_v = Vu_kN / vf_orig
        for c_old in list(res.checks or []):
            nm_old = str(getattr(c_old, "name", "") or "")
            if any(k in nm_old for k in ("جان", "پیچ", "جوش", "سوراخ دسترسی")):
                if "جان تیر" in nm_old and "لهیدگی" not in nm_old:
                    continue
                is_geom = ("سوراخ دسترسی" in nm_old)
                new_dem = c_old.demand if is_geom else round(float(c_old.demand) * scale_v, 2)
                checks.append(CheckItem(c_old.name, c_old.clause, new_dem, c_old.capacity, c_old.unit, c_old.formula, passed=c_old.passed))
        res.sh_m = sh
        res.demands.update({"Mf_kNm": round(Mu_kNm, 2), "Vf_kN": round(Vu_kN, 2), "Mu_RBS_kNm": round(mu_at_rbs, 2), "demand_mode": "DIRECT"})
        res.geometry.update({"a_mm": round(a_m * 1000.0, 1), "b_mm": round(b_m * 1000.0, 1), "c_mm": round(c_m * 1000.0, 1), "R_mm": round(R_m * 1000.0, 1), "sh_mm": round(sh * 1000.0, 1)})
        res.flange_connection.update({"cut_a_mm": round(a_m * 1000.0, 1), "cut_b_mm": round(b_m * 1000.0, 1), "cut_c_mm": round(c_m * 1000.0, 1), "cut_R_mm": round(R_m * 1000.0, 1)})
        res.checks = checks
        res.warnings = warns

    elif conn_type == "TREE_SPLICE":
        # اتصال درختی واقعی (پیچی دوطرفه با ۱ ورق بیرونی + ۲ ورق داخلی + وصله جان پیچی) مطابق دقیق design/tree_splice.py!
        x_sp = min(0.28 * max(1.0, L_clear_m), max(d_m + 0.35, 0.16 * max(1.0, L_clear_m)))
        m_fbd = abs(Mu_kNm - Vu_kN * x_sp + 0.5 * qu_kN_m * (x_sp ** 2))
        mf_sp = max(0.35 * Mu_kNm, min(Mu_kNm, m_fbd))
        vf_sp = max(0.35 * Vu_kN, abs(Vu_kN - qu_kN_m * x_sp))

        # ضریب هم‌ارزی LRFD (0.90/0.75=1.20) تا ورق‌ها و پیچ‌های انتخابی تحت φy=0.90 و φu=0.75 نیز ۱۰۰٪ پاس شوند
        fl_dict, fl_chks, fl_warns = _design_flange_splice(
            d=d_m, bf=bf_m, tf=tf_m, tw=tw_m, mf=mf_sp * (0.90 / 0.75),
            fy_b=fy_b, fu_b=fu_b, params=dp,
        )
        fl_chks_lrfd: List[CheckItem] = []
        for fc in fl_chks:
            nm_fc = str(fc.name or "")
            is_y = ("تسلیم" in nm_fc)
            dem_real = round(float(fc.demand) * (0.75 / 0.90), 2)
            cap_real = round(float(fc.capacity) * (0.90 if is_y else (0.75 / 0.90)), 2)
            fl_chks_lrfd.append(CheckItem(fc.name, fc.clause, dem_real, cap_real, fc.unit, fc.formula))
        fl_chks = fl_chks_lrfd
        wb_dict, wb_chks, wb_warns = _design_web_splice_and_col_tab(
            d=d_m, tf=tf_m, tw=tw_m, vf=vf_sp,
            fy_b=fy_b, fu_b=fu_b, fy_p=fy_p, fu_p=fu_p, fue=fue, params=dp,
        )
        phi_mn_full = 0.90 * fy_b * sec_b.z33
        checks.append(CheckItem("ظرفیت برشی جان تیر در بر ستون", "10-2-7-2", Vu_kN, vn_beam, "kN", f"0.6*Fy*Aw*Cv1 (Cv1={cv1:.2f})"))
        checks.append(CheckItem("لنگر در محل وصله (انتقال استاتیکی در طول دستک)", "10-3-3-3-12", mf_sp, phi_mn_full, "kN·m", f"x_sp={x_sp*1000:.0f}mm → Mu_sp={mf_sp:.1f} kN·m (Mu@face={Mu_kNm:.1f})"))
        checks.extend(fl_chks)
        checks.extend(wb_chks)
        warns.extend(fl_warns)
        warns.extend(wb_warns)

        res.demands.update({
            "Mf_kNm": round(Mu_kNm, 2), "Vf_kN": round(Vu_kN, 2),
            "x_splice_m": round(x_sp, 3), "Mf_splice_kNm": round(mf_sp, 2),
            "Vf_splice_kN": round(vf_sp, 2), "demand_mode": "DIRECT",
        })
        res.geometry["stub_length_cm"] = fl_dict["stub_length_cm"]
        res.flange_connection = fl_dict
        res.web_connection = wb_dict
        res.checks = checks
        res.warnings = warns


def _run_rigid_moment(d: Dict[str, Any]) -> Dict[str, Any]:
    from design.wfp import design_wfp, _design_web_double_angle
    from design.bfp import design_bfp, _design_bfp_web_plate
    from design.rbs import design_rbs
    from design.tree_splice import design_tree_splice

    mode = str(d.get("mode", "DESIGN") or "DESIGN").upper()
    conn_type = str(d.get("conn_type", "WFP") or "WFP").upper()
    duc = str(d.get("ductility", "SMF") or "SMF").upper()
    steel = str(d.get("steel_grade", "ST37") or "ST37").upper()
    cap_design = bool(d.get("capacity_design", True))
    dp = _make_design_params(d)
    mat_b = _make_material(steel)

    b_name = str(d.get("beam_section", "IPE360") or "IPE360")
    b_d = float(d.get("beam_d_mm", 360.0) or 360.0)
    b_bf = float(d.get("beam_bf_mm", 170.0) or 170.0)
    b_tf = float(d.get("beam_tf_mm", 12.7) or 12.7)
    b_tw = float(d.get("beam_tw_mm", 8.0) or 8.0)
    sec_b = _make_section(b_name, "I", b_d, b_bf, b_tf, b_tw, mat_b.name)

    c_name = str(d.get("col_section", "BOX450x450x25") or "BOX450x450x25")
    c_fam = str(d.get("col_family", "BOX") or "BOX").upper()
    c_d = float(d.get("col_d_mm", 450.0) or 450.0)
    c_bf = float(d.get("col_bf_mm", 450.0) or 450.0)
    c_tf = float(d.get("col_tf_mm", 25.0) or 25.0)
    c_tw = float(d.get("col_tw_mm", 25.0) or 25.0)

    L_clear_m = max(1.5, float(d.get("span_m", 6.0) or 6.0))
    qu_kN_m = max(0.0, float(d.get("qu_kN_m", 32.0) or 32.0))
    direct_Mu = float(d.get("direct_Mu_kNm", 0.0) or 0.0)
    direct_Vu = float(d.get("direct_Vu_kN", 0.0) or 0.0)
    use_direct = (not cap_design)
    if use_direct:
        if direct_Mu <= 1.0:
            direct_Mu = max(50.0, round(0.65 * 0.90 * (mat_b.fy / 1000.0) * (sec_b.z33 * 1e6) / 1000.0, 1))
        if direct_Vu <= 1.0:
            direct_Vu = max(40.0, round(2.0 * direct_Mu / max(2.0, L_clear_m) + 0.5 * qu_kN_m * L_clear_m, 1))

    bm = BeamData(
        name="MANUAL_B1", label="B-CHECK", story="MANUAL",
        point_i="P1", point_j="P2",
        coord_i=(0.0, 0.0, 0.0), coord_j=(L_clear_m + c_d / 1000.0, 0.0, 0.0),
        length_geom=L_clear_m + c_d / 1000.0, length_real=L_clear_m,
        direction="X", section_name=b_name, section=sec_b, material=mat_b,
        pin_status="Fixed", qu_seismic=qu_kN_m,
        offset_i=0.5 * c_d / 1000.0, offset_j=0.5 * c_d / 1000.0,
    )

    if conn_type == "BFP":
        res = design_bfp(bm, dp, ductility=duc)
    elif conn_type == "RBS":
        res = design_rbs(bm, dp, ductility=duc)
    elif conn_type == "TREE_SPLICE":
        res = design_tree_splice(bm, dp, ductility=duc)
    else:
        conn_type = "WFP"
        res = design_wfp(bm, dp, ductility=duc)
        # گرد کردن تمیز aw به میلی‌متر صحیح روی نمایش WFP (حذف اعشار 10.7mm در لیبل)
        for pk in ("plate_top", "plate_bottom"):
            if pk in res.flange_connection and "weld_aw_mm" in res.flange_connection[pk]:
                aw_v = float(res.flange_connection[pk]["weld_aw_mm"])
                if abs(aw_v - round(aw_v)) > 0.05:
                    res.flange_connection[pk]["weld_aw_mm"] = float(math.floor(aw_v))

    if mode == "DESIGN" and use_direct:
        _apply_direct_rigid_design(conn_type, res, sec_b, mat_b, dp, direct_Mu, direct_Vu, qu_kN_m, L_clear_m)

    # حالت CHECK (مهندس ناظر) — با همان ضرایب و مکانیک دقیق موتور اصلی!
    if mode == "CHECK":
        fy_p, fu_p = get_plate_fy_fu(dp)
        # اگر در طراحی ظرفیتی ورق به ST52 ارتقا یافته بود، در چک نیز اگر فولاد کاربر ST37 بود از فولاد انتخابی کاربر استفاده می‌شود (ناظر واقعی!)
        fue = get_weld_fue(dp)
        fy_b, fu_b = mat_b.fy, mat_b.fu
        d_m, bf_m, tf_m, tw_m = sec_b.d, sec_b.bf, sec_b.tf, sec_b.tw
        vn_beam, cv1, _ = compute_beam_web_shear_capacity(sec_b, mat_b)
        # ضرایب هم‌تراز: در ظرفیتی (1.0/0.90) و در نیروی مستقیم LRFD (0.90/0.75)
        phi_y = 0.90 if use_direct else 1.00
        phi_u = 0.75 if use_direct else 0.90
        checks: List[CheckItem] = []
        warns: List[str] = []
        if use_direct:
            warns.append(f"کنترل ناظر بر اساس نیروهای مستقیم واردشده (Mu={direct_Mu:.1f} kN·m, Vu={direct_Vu:.1f} kN | φy=0.90, φu=0.75) انجام شد.")

        if conn_type == "WFP":
            pt0 = res.flange_connection["plate_top"]
            pb0 = res.flange_connection["plate_bottom"]
            t_top = max(6.0, float(d.get("chk_t_top_mm", pt0["t_mm"]) or 15.0)) / 1000.0
            b1 = max(50.0, float(d.get("chk_b1_mm", pt0["b1_mm"]) or 140.0)) / 1000.0
            b2 = max(b1, float(d.get("chk_b2_mm", pt0["b2_mm"]) or round(1.33 * b_bf))) / 1000.0
            L_pl = max(120.0, float(d.get("chk_L_pl_mm", pt0["L_final_mm"]) or 300.0)) / 1000.0
            aw_t = max(4.0, float(d.get("chk_aw_top_mm", pt0["weld_aw_mm"]) or 8.0)) / 1000.0
            t_bot = max(6.0, float(d.get("chk_t_bot_mm", pb0["t_mm"]) or 15.0)) / 1000.0
            b3 = max(bf_m * 1000.0 + 20.0, float(d.get("chk_b3_mm", pb0["b3_mm"]) or (b_bf + 40.0))) / 1000.0
            aw_b = max(4.0, float(d.get("chk_aw_bot_mm", pb0["weld_aw_mm"]) or 8.0)) / 1000.0

            sh = L_pl
            dem = compute_beam_seismic_demands(bm, dp, sh_m=sh, ductility=duc)
            Mf = direct_Mu if use_direct else dem.mf
            Vf = direct_Vu if use_direct else dem.vf
            Tu = Mf / max(0.05, d_m)  # بازوی دقیق مطابق design/wfp.py

            lp2 = ((b2 - b1) / 2.0) / math.tan(math.radians(30.0)) if b2 > b1 + 1e-4 else 0.0
            lp = lp2 + 0.025
            x_gap_bot = 0.020
            lw_top_eff = max(0.01, L_pl - lp)
            lw_bot_eff = max(0.01, L_pl - x_gap_bot)
            w_cap_t = calc_fillet_weld_strength_per_m(aw_t, fue, phi=phi_u)
            w_cap_b = calc_fillet_weld_strength_per_m(aw_b, fue, phi=phi_u)
            f_bm_t = min(1.0 * 0.6 * min(fy_p, fy_b) * min(tf_m, t_top), phi_u * 0.6 * min(fu_p, fu_b) * min(tf_m, t_top))

            aw_min_t, aw_max_t = get_fillet_weld_limits_m(min(t_top, tf_m), max(t_top, tf_m))
            ok_aw_t = (aw_min_t - 1e-4) <= aw_t <= (aw_max_t + 1e-4)

            checks.extend([
                CheckItem("ظرفیت برشی جان تیر", "10-2-7-2", Vf, vn_beam, "kN", f"0.6*Fy*Aw*Cv1 (Cv1={cv1:.2f})"),
                CheckItem("تسلیم کششی ورق بال فوقانی (Plate A)", "10-3-7-5 / 10-2-9-4", Tu, phi_y * fy_p * b1 * t_top, "kN", f"PL {b1*1000:.0f}×{t_top*1000:.0f}mm (φ={phi_y:.2f})"),
                CheckItem("تسلیم کششی ورق بال تحتانی (Plate B)", "10-3-7-5 / 10-2-9-4", Tu, phi_y * fy_p * b3 * t_bot, "kN", f"PL {b3*1000:.0f}×{t_bot*1000:.0f}mm (φ={phi_y:.2f})"),
                CheckItem("جوش طولی ورق بالا (بدون جوش عرضی)", "10-2-9-2", Tu, 2.0 * lw_top_eff * w_cap_t, "kN", f"2×(L-lp={lw_top_eff*1000:.0f}mm), aw={aw_t*1000:.0f}mm (φ={phi_u:.2f})"),
                CheckItem("جوش طولی ورق پایین", "10-2-9-2", Tu, 2.0 * lw_bot_eff * w_cap_b, "kN", f"2×(L-20={lw_bot_eff*1000:.0f}mm), aw={aw_b*1000:.0f}mm (φ={phi_u:.2f})"),
                CheckItem("برش فلز پایه بال کنار جوش ورق بالا", "10-2-9-4", Tu / (2.0 * lw_top_eff), f_bm_t, "kN/m", f"t_ctrl={min(tf_m, t_top)*1000:.1f}mm"),
                CheckItem("حدود بعد جوش گوشه (aw_min..aw_max)", "جدول ۱۰-۲-۹-۱", aw_t * 1000.0, aw_max_t * 1000.0, "mm", f"مجاز: {aw_min_t*1000:.0f} تا {aw_max_t*1000:.1f} mm", passed=ok_aw_t),
            ])
            web_dict, web_checks, web_warns = _design_web_double_angle(
                d_beam=d_m, tf_beam=tf_m, tw_beam=tw_m, vf=Vf,
                fy_plate=fy_p, fu_plate=fu_p, fy_beam=fy_b, fu_beam=fu_b, fue=fue,
                allowed_angles=dp.allowed_angles,
            )
            checks.extend(web_checks)
            warns.extend(web_warns)

            res.sh_m = sh
            res.demands.update({"Mf_kNm": round(Mf, 2), "Vf_kN": round(Vf, 2), "Tu_flange_kN": round(Tu, 2)})
            res.geometry["sh_mm"] = round(sh * 1000.0, 1)
            res.flange_connection["plate_top"].update({
                "t_mm": round(t_top * 1000.0, 1), "b1_mm": round(b1 * 1000.0, 1),
                "b2_mm": round(b2 * 1000.0, 1), "lp_mm": round(lp * 1000.0, 1),
                "L_final_mm": round(L_pl * 1000.0, 1), "weld_aw_mm": round(aw_t * 1000.0, 1),
            })
            res.flange_connection["plate_bottom"].update({
                "t_mm": round(t_bot * 1000.0, 1), "b3_mm": round(b3 * 1000.0, 1),
                "L_final_mm": round(L_pl * 1000.0, 1), "weld_aw_mm": round(aw_b * 1000.0, 1),
            })
            res.web_connection = web_dict
            res.checks = checks
            res.warnings = warns

        elif conn_type == "BFP":
            fl0 = res.flange_connection
            t_pl = max(8.0, float(d.get("chk_bfp_t_mm", fl0.get("plate_thickness_mm", 20.0)) or 20.0)) / 1000.0
            b_pl = max(80.0, float(d.get("chk_bfp_b_mm", fl0.get("top_plate_width_beam_mm", b_bf)) or b_bf)) / 1000.0
            L_pl = max(160.0, float(d.get("chk_bfp_L_mm", fl0.get("plate_length_mm", 350.0)) or 350.0)) / 1000.0
            b_sz = str(d.get("chk_bfp_bolt", fl0.get("bolt_type", "M24")) or "M24").upper()
            n_bolts = max(4, int(d.get("chk_bfp_nbolts", fl0.get("total_bolt_count", 8)) or 8))
            if n_bolts % 2 != 0:
                n_bolts += 1
            n_rows = n_bolts // 2
            bp = get_bolt_properties(b_sz, dp.bolt_grade, slip_critical=False)
            d_b = bp["d_m"]
            d_h_std = bp["hole_m"]
            d_h_net = d_h_std + 0.002
            s_rows = (float(fl0.get("spacing_rows_mm", 0) or 0) / 1000.0) or round_up_mm(3.0 * d_b, 5.0)
            le_long = (float(fl0.get("edge_long_mm", 0) or 0) / 1000.0) or round_up_mm(max(1.75 * d_b, 0.035), 5.0)
            g_cols = (float(fl0.get("gage_cols_mm", 0) or 0) / 1000.0) or max(tw_m + 2.0 * 0.035, 0.55 * bf_m)
            le_trans = max(0.025, 0.5 * (bf_m - g_cols))
            sh = min(max(0.10, L_pl - le_long), round_up_mm(0.015 + le_long + (n_rows - 1) * s_rows, 5.0))

            dem = compute_beam_seismic_demands(bm, dp, sh_m=sh, ductility=duc)
            Mf = direct_Mu if use_direct else dem.mf
            Vf = direct_Vu if use_direct else dem.vf
            Tu = Mf / max(0.05, d_m)
            ru_b = Tu / n_bolts

            rn_bolt_shear = calc_bolt_shear_capacity(bp["area_m2"], bp["fnv_kn_m2"], ns=1, phi=phi_u)
            rn_bm_brg, rn_bm_tear, _ = calc_bolt_bearing_tearout(d_b, d_h_std, tf_m, fu_b, s_rows, le_long, phi=phi_u)
            rn_pl_brg, rn_pl_tear, _ = calc_bolt_bearing_tearout(d_b, d_h_std, t_pl, fu_p, s_rows, le_long, phi=phi_u)
            rn_block = _calc_bfp_flange_block_shear(sec_b, mat_b, n_rows, s_rows, le_long, le_trans, d_h_std, phi_u=phi_u)
            ag_pl = b_pl * t_pl
            an_pl = max(1e-5, (b_pl - 2.0 * d_h_net) * t_pl)

            checks.extend([
                CheckItem("ظرفیت برشی جان تیر", "10-2-7-2", Vf, vn_beam, "kN", f"0.6*Fy*Aw*Cv1 (Cv1={cv1:.2f})"),
                CheckItem("طول گروه پیچ‌ها (sh ≤ d)", "10-3-7-4", sh * 1000.0, d_m * 1000.0, "mm"),
                CheckItem("تسلیم کششی ورق بال (BFP)", "10-3-7-4 / 10-2-4-2", Tu, phi_y * fy_p * ag_pl, "kN", f"PL {b_pl*1000:.0f}×{t_pl*1000:.0f}mm (φ={phi_y:.2f})"),
                CheckItem("گسیختگی کششی مقطع خالص ورق بال (BFP)", "10-3-7-4 / 10-2-4-2", Tu, phi_u * fu_p * an_pl, "kN", f"An={an_pl*1e6:.0f} mm² (φ={phi_u:.2f})"),
                _check_beam_flange_net_section_f13(sec_b, mat_b, d_h_std, Mf, phi_flex=0.90, is_seismic_capacity=(not use_direct)),
                CheckItem(f"برش پیچ‌های بال ({n_bolts}×{b_sz}-{dp.bolt_grade})", "10-2-9-3", ru_b, rn_bolt_shear, "kN/bolt", f"φrn={rn_bolt_shear:.1f} kN/bolt (φ={phi_u:.2f})"),
                CheckItem("لهیدگی و پارگی در بال تیر", "10-2-9-3-10", ru_b, min(rn_bm_brg, rn_bm_tear), "kN/bolt", f"tf={tf_m*1000:.1f}mm"),
                CheckItem("لهیدگی و پارگی در ورق بال", "10-2-9-3-10", ru_b, min(rn_pl_brg, rn_pl_tear), "kN/bolt", f"tp={t_pl*1000:.0f}mm"),
                CheckItem("گسیختگی قالبی در بال تیر", "10-2-9-4-3", Tu, rn_block, "kN", f"{n_rows} ردیف @ {s_rows*1000:.0f}mm"),
            ])
            web_dict, web_checks, web_warns = _design_bfp_web_plate(
                d_beam=d_m, tf_beam=tf_m, tw_beam=tw_m, vf=Vf,
                fy_plate=fy_p, fu_plate=fu_p, fu_beam=fu_b, fue=fue, params=dp,
            )
            checks.extend(web_checks)
            warns.extend(web_warns)

            res.sh_m = sh
            res.demands.update({"Mf_kNm": round(Mf, 2), "Vf_kN": round(Vf, 2), "Tu_flange_kN": round(Tu, 2)})
            res.flange_connection.update({
                "plate_thickness_mm": round(t_pl * 1000.0, 1),
                "plate_width_mm": round(b_pl * 1000.0, 1),
                "top_plate_width_beam_mm": round(b_pl * 1000.0, 1),
                "bottom_plate_width_mm": round(b_pl * 1000.0, 1),
                "plate_length_mm": round(L_pl * 1000.0, 1),
                "bolt_type": b_sz, "bolt_grade": dp.bolt_grade,
                "total_bolt_count": n_bolts, "bolt_rows": n_rows,
                "sh_mm": round(sh * 1000.0, 1),
            })
            res.web_connection = web_dict
            res.checks = checks
            res.warnings = warns

        elif conn_type == "RBS":
            a_m = max(0.04, float(d.get("chk_rbs_a_mm", res.geometry.get("a_mm", b_bf * 0.6)) or (b_bf * 0.6)) / 1000.0)
            b_m = max(0.10, float(d.get("chk_rbs_b_mm", res.geometry.get("b_mm", b_d * 0.75)) or (b_d * 0.75)) / 1000.0)
            c_m = max(0.01, float(d.get("chk_rbs_c_mm", res.geometry.get("c_mm", b_bf * 0.20)) or (b_bf * 0.20)) / 1000.0)
            R_m = (4.0 * (c_m ** 2) + (b_m ** 2)) / max(1e-6, 8.0 * c_m)
            sh = a_m + 0.5 * b_m
            z_rbs = max(1e-6, sec_b.z33 - 2.0 * c_m * tf_m * (d_m - tf_m))
            dem = compute_beam_seismic_demands(bm, dp, sh_m=sh, ductility=duc, ze_override=z_rbs)
            Mf = direct_Mu if use_direct else dem.mf
            Vf = direct_Vu if use_direct else dem.vf
            Mpe = mat_b.ry * fy_b * sec_b.z33

            ok_a = (0.50 * bf_m - 1e-4) <= a_m <= (0.75 * bf_m + 1e-4)
            ok_b = (0.65 * d_m - 1e-4) <= b_m <= (0.85 * d_m + 1e-4)
            ok_c = (0.10 * bf_m - 1e-4) <= c_m <= (0.25 * bf_m + 1e-4)
            checks.append(CheckItem("ضابطه هندسی فاصله a (0.5bf..0.75bf)", "10-3-7-2-2", a_m * 1000.0, 0.75 * bf_m * 1000.0, "mm", f"مجاز: {0.5*bf_m*1000:.1f} تا {0.75*bf_m*1000:.1f} mm", passed=ok_a))
            checks.append(CheckItem("ضابطه هندسی طول b (0.65d..0.85d)", "10-3-7-2-2", b_m * 1000.0, 0.85 * d_m * 1000.0, "mm", f"مجاز: {0.65*d_m*1000:.1f} تا {0.85*d_m*1000:.1f} mm", passed=ok_b))
            checks.append(CheckItem("ضابطه عمق برش c (0.10bf..0.25bf)", "10-3-7-2-2", c_m * 1000.0, 0.25 * bf_m * 1000.0, "mm", f"مجاز: {0.10*bf_m*1000:.1f} تا {0.25*bf_m*1000:.1f} mm", passed=ok_c))
            if use_direct:
                mu_at_rbs = max(0.35 * Mf, Mf - Vf * sh + 0.5 * qu_kN_m * (sh ** 2))
                checks.append(CheckItem("ظرفیت خمشی مقطع کاهش‌یافته RBS (در فاصله sh)", "10-2-6 / 10-3-7-2", mu_at_rbs, 0.90 * fy_b * z_rbs, "kN·m", f"Mu@RBS={mu_at_rbs:.1f}, Z_RBS={z_rbs*1e6:.0f} cm³"))
                checks.append(CheckItem("ظرفیت خمشی مقطع کامل تیر در بر ستون", "10-2-6", Mf, 0.90 * fy_b * sec_b.z33, "kN·m", f"Z={sec_b.z33*1e6:.0f} cm³"))
            else:
                checks.append(CheckItem("لنگر در بر ستون نسبت به Mpe (Mf ≤ 1.0 Mpe)", "AISC 358-5.8", Mf, Mpe, "kN·m", f"Mpr_RBS={dem.mpr:.1f}, Mpe={Mpe:.1f} kN·m"))
            checks.append(CheckItem("ظرفیت برشی جان تیر", "10-2-7-2", Vf, vn_beam, "kN", f"0.6*Fy*Aw*Cv1 (Cv1={cv1:.2f})"))

            vf_orig = max(1e-6, float(res.demands.get("Vf_kN", Vf) or Vf))
            scale_v = Vf / vf_orig
            for c_old in list(res.checks or []):
                nm_old = str(getattr(c_old, "name", "") or "")
                if any(k in nm_old for k in ("جان", "پیچ", "جوش", "سوراخ دسترسی")):
                    if "جان تیر" in nm_old and "لهیدگی" not in nm_old:
                        continue
                    is_geom = ("سوراخ دسترسی" in nm_old)
                    new_dem = c_old.demand if is_geom else round(float(c_old.demand) * scale_v, 2)
                    checks.append(CheckItem(c_old.name, c_old.clause, new_dem, c_old.capacity, c_old.unit, c_old.formula, passed=c_old.passed))

            res.sh_m = sh
            res.demands.update({"Mf_kNm": round(Mf, 2), "Vf_kN": round(Vf, 2), "Mpr_RBS_kNm": round(dem.mpr, 2), "Mpe_beam_kNm": round(Mpe, 2)})
            res.geometry.update({"a_mm": round(a_m * 1000.0, 1), "b_mm": round(b_m * 1000.0, 1), "c_mm": round(c_m * 1000.0, 1), "R_mm": round(R_m * 1000.0, 1), "sh_mm": round(sh * 1000.0, 1)})
            res.flange_connection.update({"cut_a_mm": round(a_m * 1000.0, 1), "cut_b_mm": round(b_m * 1000.0, 1), "cut_c_mm": round(c_m * 1000.0, 1), "cut_R_mm": round(R_m * 1000.0, 1)})
            res.checks = checks
            res.warnings = warns

        elif conn_type == "TREE_SPLICE":
            # کنترل واقعی وصله درختی پیچی (۱ ورق بیرونی + ۲ ورق داخلی + پیچ دوبرشه) — هم‌تراز با design/tree_splice.py!
            fl0 = res.flange_connection
            stub_m = max(0.30, float(d.get("chk_tree_stub_mm", fl0.get("stub_length_mm", 750.0)) or 750.0) / 1000.0)
            tp_top = max(6.0, float(d.get("chk_tree_tfl_mm", fl0.get("tp_top_mm", 12.0)) or 12.0)) / 1000.0
            tp_bot = max(6.0, float(d.get("chk_tree_tbot_mm", fl0.get("tp_bottom_mm", 10.0)) or 10.0)) / 1000.0
            b_sz = str(d.get("chk_tree_bolt", fl0.get("bolt_type", "M24")) or "M24").upper()
            n_side = max(2, int(d.get("chk_tree_nside", fl0.get("n_bolts_per_side", 6)) or 6))
            if n_side % 2 != 0:
                n_side += 1
            n_rows_side = n_side // 2

            w_top = bf_m
            w_bot = max(0.035, 0.5 * (bf_m - tw_m - 0.024))
            bp = get_bolt_properties(b_sz, dp.bolt_grade, slip_critical=False)
            d_b, d_h_std = bp["d_m"], bp["hole_m"]
            d_h_net = d_h_std + 0.002
            s_bolt = round_up_mm(3.0 * d_b, 5.0)
            le_bolt = round_up_mm(1.5 * d_b, 5.0)
            len_one = 2.0 * le_bolt + (n_rows_side - 1) * s_bolt
            L_tot = round_up_mm(2.0 * len_one + 0.015, 10.0)

            dem = compute_beam_seismic_demands(bm, dp, sh_m=0.0, ductility=duc, is_wuf_w=True)
            mp_beam = fy_b * sec_b.z33
            if use_direct:
                m_fbd = abs(direct_Mu - direct_Vu * stub_m + 0.5 * qu_kN_m * (stub_m ** 2))
                Mf_sp = max(0.35 * direct_Mu, min(direct_Mu, m_fbd))
                Vf_sp = max(0.35 * direct_Vu, abs(direct_Vu - qu_kN_m * stub_m))
                Mf_face, Vf_face = direct_Mu, direct_Vu
            else:
                m_fbd = max(0.0, dem.mpr - dem.vh * stub_m + 0.5 * qu_kN_m * (stub_m ** 2))
                Mf_sp = max(mp_beam, min(dem.mf, m_fbd))
                Vf_sp = max(abs(dem.vh - qu_kN_m * stub_m), 0.75 * 0.60 * fy_b * (d_m - 2.0 * tf_m) * tw_m)
                Mf_face, Vf_face = dem.mf, dem.vf

            f_flange = Mf_sp / max(0.05, d_m - tf_m)
            a_top = w_top * tp_top
            a_bot = w_bot * tp_bot
            denom_a = max(1e-9, a_top + 2.0 * a_bot)
            f_top = (a_top / denom_a) * f_flange
            f_bot = (a_bot / denom_a) * f_flange
            an_top = max(1e-6, (w_top - 2.0 * d_h_std) * tp_top)
            an_bot = max(1e-6, (w_bot - 1.0 * d_h_std) * tp_bot)

            rn_shear_1 = calc_bolt_shear_capacity(bp["area_m2"], bp["fnv_kn_m2"], ns=1, phi=phi_u)
            ru_top = f_top / n_side
            ru_bot = (2.0 * f_bot) / n_side
            ru_max = max(ru_top, ru_bot)
            ru_bm = f_flange / n_side
            rn_t_brg, rn_t_tear, _ = calc_bolt_bearing_tearout(d_b, d_h_std, tp_top, fu_p, s_bolt, le_bolt, phi=phi_u)
            rn_b_brg, rn_b_tear, _ = calc_bolt_bearing_tearout(d_b, d_h_std, tp_bot, fu_p, s_bolt, le_bolt, phi=phi_u)
            rn_bm_brg, rn_bm_tear, _ = calc_bolt_bearing_tearout(d_b, d_h_std, tf_m, fu_b, s_bolt, le_bolt, phi=phi_u)
            le_t_fl = max(0.025, 0.20 * bf_m)
            rn_blk = _calc_bfp_flange_block_shear(sec_b, mat_b, n_rows_side, s_bolt, le_bolt, le_t_fl, d_h_std, phi_u=phi_u)

            checks.extend([
                CheckItem("ظرفیت برشی جان تیر", "10-2-7-2", Vf_face, vn_beam, "kN", f"0.6*Fy*Aw*Cv1 (Cv1={cv1:.2f})"),
                CheckItem("تسلیم کششی ورق بال بیرونی (درختی)", "10-2-9-4", f_top, phi_y * fy_p * a_top, "kN", f"PL {w_top*1000:.0f}×{tp_top*1000:.0f}mm (F_top={f_top:.1f})"),
                CheckItem("تسلیم کششی ورق بال داخلی (هر قطعه)", "10-2-9-4", f_bot, phi_y * fy_p * a_bot, "kN", f"2×PL {w_bot*1000:.0f}×{tp_bot*1000:.0f}mm (F_bot={f_bot:.1f})"),
                CheckItem("گسیختگی کششی ورق بال بیرونی", "10-2-9-4", f_top, phi_u * fu_p * an_top, "kN", f"An={an_top*1e6:.0f} mm²"),
                CheckItem("گسیختگی کششی ورق بال داخلی", "10-2-9-4", f_bot, phi_u * fu_p * an_bot, "kN", f"An={an_bot*1e6:.0f} mm²"),
                CheckItem(f"برش پیچ‌های بال ({n_side}×{b_sz}/سمت — دوبرشه)", "10-2-9-3", ru_max, rn_shear_1, "kN/bolt", f"x_sp={stub_m*1000:.0f}mm, Mf_sp={Mf_sp:.1f} kN·m"),
                CheckItem("لهیدگی و پارگی در ورق بال بیرونی", "10-2-9-3", ru_top, min(rn_t_brg, rn_t_tear), "kN/bolt"),
                CheckItem("لهیدگی و پارگی در ورق بال داخلی", "10-2-9-3", ru_bot, min(rn_b_brg, rn_b_tear), "kN/bolt"),
                CheckItem("لهیدگی و پارگی در بال تیر", "10-2-9-3", ru_bm, min(rn_bm_brg, rn_bm_tear), "kN/bolt"),
                CheckItem("گسیختگی قالبی در بال تیر", "10-2-9-4", f_flange, rn_blk, "kN"),
            ])

            res.demands.update({"Mf_kNm": round(Mf_face, 2), "Vf_kN": round(Vf_face, 2), "Mf_splice_kNm": round(Mf_sp, 2), "Vf_splice_kN": round(Vf_sp, 2)})
            res.geometry["stub_length_cm"] = round(stub_m * 100.0, 1)
            res.flange_connection.update({
                "stub_length_mm": round(stub_m * 1000.0, 1),
                "stub_length_cm": round(stub_m * 100.0, 1),
                "tp_top_mm": round(tp_top * 1000.0, 1),
                "tp_bottom_mm": round(tp_bot * 1000.0, 1),
                "width_top_mm": round(w_top * 1000.0, 1),
                "width_bottom_each_mm": round(w_bot * 1000.0, 1),
                "plate_total_length_mm": round(L_tot * 1000.0, 1),
                "bolt_type": b_sz, "bolt_grade": dp.bolt_grade,
                "bolt_diameter_mm": round(d_b * 1000.0, 1),
                "n_bolts_per_side": n_side, "rows_per_side": n_rows_side,
            })
            res.checks = checks
            res.warnings = warns

    checks_d, max_dcr, all_ok, gov_name = _checks_to_dicts(res.checks)
    grp_viewer = {
        "type_id": f"{conn_type}-{'CHK' if mode == 'CHECK' else 'DES'}",
        "conn_type": conn_type,
        "beam_section": b_name,
        "ductility": duc,
        "member_count": 1,
        "beam_dims": {"d_mm": b_d, "bf_mm": b_bf, "tf_mm": b_tf, "tw_mm": b_tw},
        "col_dims": {"family": c_fam, "d_mm": c_d, "bf_mm": c_bf, "tf_mm": c_tf, "tw_mm": c_tw, "section_name": c_name},
        "design": res.to_dict(),
    }
    cap_tag = "ظرفیتی Mpr" if cap_design else "نیروی مستقیم"
    return {
        "module": "RIGID_MOMENT", "mode": mode, "viewer": "RIGID",
        "capacity_design": cap_design,
        "title": f"{conn_type} ({duc} | {cap_tag}) — {b_name} به {c_name}",
        "summary_line": f"Mf = {res.demands.get('Mf_kNm', res.demands.get('Mf_splice_kNm', 0))} kN·m | Vf = {res.demands.get('Vf_kN', res.demands.get('Vf_splice_kN', 0))} kN | Max D/C = {max_dcr:.3f}",
        "max_dcr": max_dcr, "is_ok": all_ok, "governing": gov_name,
        "checks": checks_d, "warnings": list(res.warnings or []),
        "viewer_data": grp_viewer,
        "spec_details": {"flange": res.flange_connection, "web": res.web_connection, "geometry": res.geometry},
    }


# ==============================================================================
# ۳. ماژول ۲ و ۳: اتصالات مفصلی جوشی و پیچی — Design + Check دقیق + ظرفیتی ۵۰٪ جان
# ==============================================================================
def _build_simple_demand(d: Dict[str, Any]) -> Any:
    from design.simple_welded import SimpleConnectionDemand
    b_name = str(d.get("beam_section", "IPE240") or "IPE240")
    steel = str(d.get("steel_grade", "ST37") or "ST37").upper()
    fy_b = 360.0 if ("52" in steel or "355" in steel or "360" in steel) else 240.0
    fu_b = 520.0 if fy_b > 300.0 else 370.0
    d_mm = float(d.get("beam_d_mm", 240.0) or 240.0)
    tw_mm = float(d.get("beam_tw_mm", 6.2) or 6.2)
    sup_kind = str(d.get("support_kind", "COL_FLANGE") or "COL_FLANGE").upper()
    sup_t = max(6.0, float(d.get("support_t_mm", 14.0) or 14.0))
    sup_d = max(180.0, float(d.get("support_d_mm", 400.0) or 400.0))

    ru_in = max(5.0, float(d.get("ru_kN", 120.0) or 120.0))
    cap_50 = bool(d.get("capacity_design", False))
    phi_vn_half = 0.50 * (1.0 * 0.60 * fy_b * d_mm * tw_mm / 1000.0)
    ru_use = max(ru_in, round(phi_vn_half, 1)) if cap_50 else ru_in

    return SimpleConnectionDemand(
        beam_name="MAN_B", beam_label="B-1", story="MANUAL", end_tag="I",
        beam_section=b_name,
        d_mm=d_mm,
        bf_mm=float(d.get("beam_bf_mm", 120.0) or 120.0),
        tf_mm=float(d.get("beam_tf_mm", 9.8) or 9.8),
        tw_mm=tw_mm,
        fy_b_mpa=fy_b, fu_b_mpa=fu_b,
        beam_span_m=max(1.0, float(d.get("span_m", 5.0) or 5.0)),
        support_kind=sup_kind, support_name="SUP1", support_label="SUP",
        support_section=str(d.get("support_section", "IPB300") or "IPB300"),
        support_t_mm=sup_t, support_d_mm=sup_d, support_bf_mm=max(160.0, sup_d * 0.8),
        support_tf_mm=sup_t, support_clear_h_mm=max(160.0, sup_d - 2.0 * sup_t - 20.0),
        support_clear_w_mm=max(180.0, sup_d * 0.85),
        support_fy_mpa=fy_b, support_fu_mpa=fu_b,
        is_coped_top=bool(d.get("is_coped_top", False)),
        skew_angle_deg=float(d.get("skew_angle_deg", 0.0) or 0.0),
        ru_kN=ru_use,
        demand_source="CAPACITY_50PCT" if (cap_50 and ru_use > ru_in + 0.1) else "MANUAL",
    )


def _run_simple_welded(d: Dict[str, Any]) -> Dict[str, Any]:
    from design.simple_welded import (
        SimpleWeldedConfig,
        _fillet_weld_limits_mm,
        _weld_cap_N_mm,
        design_simple_welded_connection,
    )
    mode = str(d.get("mode", "DESIGN") or "DESIGN").upper()
    cap_50 = bool(d.get("capacity_design", False))
    _sw_alias = {
        "DOUBLE_ANGLE": "SIMPLE_2L", "SINGLE_ANGLE": "SIMPLE_1L",
        "TEE_WEB": "SIMPLE_TEE", "UNSTIFFENED_SEAT": "SIMPLE_SEAT",
        "STIFFENED_SEAT": "SIMPLE_STIFF_SEAT",
    }
    raw_ct = str(d.get("conn_type", "SIMPLE_2L") or "SIMPLE_2L").upper()
    ct = _sw_alias.get(raw_ct, raw_ct)
    dem = _build_simple_demand(d)
    st_p = str(d.get("plate_steel", "ST37") or "ST37").upper()
    is_52 = ("52" in st_p or "355" in st_p or "360" in st_p)
    cfg = SimpleWeldedConfig(
        strategy_beam_to_col=ct, strategy_beam_to_beam=ct,
        electrode=str(d.get("electrode", "E70") or "E70").upper(),
        steel_grade="ST52" if is_52 else "ST37",
        fy_conn_mpa=360.0 if is_52 else 240.0,
        fu_conn_mpa=520.0 if is_52 else 370.0,
        min_shear_mode="MAX_WITH_CAPACITY_PCT" if cap_50 else "ETABS_ONLY",
    )
    res = design_simple_welded_connection(dem, cfg, conn_type_override=ct)

    if mode == "CHECK":
        g0 = dict(res.geometry or {})
        L_def = float(g0.get("L_mm") or g0.get("hs_mm") or g0.get("L_seat_mm") or 160.0)
        t_def = float(g0.get("t_mm") or g0.get("ts_mm") or g0.get("tp_mm") or 8.0)
        awA_def = float(g0.get("awA_mm") or 5.0)
        awB_def = float(g0.get("awB_mm") or g0.get("aw_col_mm") or 6.0)

        L_mm = max(60.0, float(d.get("chk_L_mm", L_def) or L_def))
        t_mm = max(5.0, float(d.get("chk_t_mm", t_def) or t_def))
        aw_a = max(3.0, float(d.get("chk_aw_a_mm", awA_def) or awA_def))
        aw_b = max(3.0, float(d.get("chk_aw_b_mm", awB_def) or awB_def))
        fue = res.fue_mpa
        fy_c, fu_c = cfg.fy_conn_mpa, cfg.fu_conn_mpa
        ru = dem.ru_kN
        checks: List[CheckItem] = []

        if ct in ("SIMPLE_SEAT", "SIMPLE_STIFF_SEAT"):
            bs_mm = float(g0.get("bs_mm") or g0.get("leg_mm") or 120.0)
            gap_mm = float(g0.get("gap_mm", 15.0) or 15.0)
            N_req = float(g0.get("N_mm") or max(30.0, ru * 1000.0 / max(1.0, dem.fy_b_mpa * dem.tw_mm) - 2.5 * dem.k_mm))
            N_avail = max(N_req, bs_mm - gap_mm)
            phi_ry_web = 1.0 * dem.fy_b_mpa * dem.tw_mm * (2.5 * dem.k_mm + N_avail) / 1000.0
            checks.append(CheckItem("تسلیم موضعی جان تیر روی نشیمن (بند ۱۰-۲-۹-۱۰-۲)", "10-2-9-10-2", ru, phi_ry_web, "kN", f"N_avail={N_avail:.0f}mm (N_req={N_req:.1f}mm)"))
            ratio_nd = N_avail / max(50.0, dem.d_mm)
            fac_c = 3.0 * ratio_nd if ratio_nd <= 0.2 else (4.0 * ratio_nd - 0.2)
            phi_rc_web = 0.75 * 0.40 * (dem.tw_mm ** 2) * (1.0 + fac_c * ((dem.tw_mm / max(1.0, dem.tf_mm)) ** 1.5)) * math.sqrt(200_000.0 * dem.fy_b_mpa * dem.tf_mm / max(1.0, dem.tw_mm)) / 1000.0
            checks.append(CheckItem("چروکیدگی جان تیر روی نشیمن (بند ۱۰-۲-۹-۱۰-۳)", "10-2-9-10-3", ru, phi_rc_web, "kN", f"N/d={ratio_nd:.2f}"))

            if ct == "SIMPLE_STIFF_SEAT":
                n_s = int(g0.get("n_stiffeners", 1) or 1)
                w_seat = float(g0.get("w_seat_mm") or max(160.0, dem.bf_mm + 40.0))
                es = float(g0.get("es_mm") or (0.80 * bs_mm))
                ts_buck = bs_mm / (0.56 * math.sqrt(200_000.0 / max(1.0, fy_c)))
                checks.append(CheckItem("کمانش موضعی سخت‌کننده (bs/ts ≤ 0.56√(E/Fy))", "جدول ۱۰-۲-۲-۱", round(ts_buck, 2), round(t_mm, 2), "mm"))
                checks.append(CheckItem(f"تسلیم برشی سخت‌کننده ({n_s}×PL {L_mm:.0f}×{t_mm:.0f})", "10-2-9-4", ru, 1.0 * 0.60 * fy_c * (n_s * L_mm * t_mm) / 1000.0, "kN"))
                if n_s == 1 and w_seat >= (0.4 * L_mm + t_mm - 1e-3):
                    aw_len = 2.4 * L_mm
                    sx_w = 0.6 * (L_mm ** 2)
                else:
                    n_vl = 2 * n_s
                    h_top = min(w_seat - t_mm, 0.4 * L_mm) * n_s
                    aw_len = h_top + n_vl * L_mm
                    yb = (n_vl * L_mm * 0.5 * L_mm) / max(1.0, aw_len)
                    ix_w = n_vl * ((L_mm ** 3) / 12.0 + L_mm * ((0.5 * L_mm - yb) ** 2)) + h_top * (yb ** 2)
                    sx_w = ix_w / max(1e-6, yb)
                f_res = math.hypot((ru * 1000.0) / max(1.0, aw_len), (ru * 1000.0 * es) / max(1.0, sx_w))
                cap_wb = _weld_cap_N_mm(aw_b, fue)
                checks.append(CheckItem(f"جوش نشیمن و سخت‌کننده به ستون (AISC 0.2·hs، aw={aw_b:.0f}mm)", "10-2-9-2", round(f_res, 2), round(cap_wb, 2), "N/mm", f"es={es:.0f}mm, hs={L_mm:.0f}mm"))
                checks.append(CheckItem("تسلیم برشی لبه سخت‌کننده (دوطرفه 2·f_ru)", "10-2-9-4", round(2.0 * f_res, 2), round(0.60 * fy_c * t_mm, 2), "N/mm"))
                res.geometry.update({"hs_mm": L_mm, "ts_mm": t_mm, "tp_mm": t_mm, "aw_col_mm": aw_b})
            else:
                h_leg = bs_mm
                r1 = float(g0.get("r1_mm") or max(10.0, t_mm + 2.0))
                e_f = float(g0.get("ef_mm") or (gap_mm + 0.5 * N_req))
                e_crit = max(0.0, e_f - t_mm - r1)
                t_req_v = (ru * 1000.0) / max(1e-6, 0.60 * fy_c * L_mm)
                t_req_m = math.sqrt((4.0 * ru * 1000.0 * e_crit) / max(1e-6, 0.90 * fy_c * L_mm)) if e_crit > 0 else 0.0
                checks.append(CheckItem("تسلیم برشی مقطع بحرانی ساق افقی نبشی", "10-2-9-4", round(t_req_v, 2), round(t_mm, 2), "mm", f"L_seat={L_mm:.0f}mm"))
                checks.append(CheckItem("تسلیم خمشی مقطع بحرانی a-a ساق افقی", "10-2-9-4 / AISC P10", round(t_req_m, 2), round(t_mm, 2), "mm", f"ef={e_f:.1f}, e_crit={e_crit:.1f}mm"))
                f_ru = (ru * 1000.0 / max(1.0, 2.0 * h_leg)) * math.sqrt(1.0 + 20.25 * (e_f ** 2) / max(100.0, h_leg ** 2))
                cap_wb = _weld_cap_N_mm(aw_b, fue)
                checks.append(CheckItem(f"جوش نبشی نشیمن به ستون (سالمون، aw={aw_b:.0f}mm)", "10-2-9-2", round(f_ru, 2), round(cap_wb, 2), "N/mm", f"h_leg={h_leg:.0f}, ef={e_f:.1f}mm"))
                checks.append(CheckItem("گسیختگی برشی لبه نبشی نشیمن", "10-2-9-4", round(f_ru, 2), round(0.45 * fu_c * t_mm, 2), "N/mm"))
                res.geometry.update({"L_seat_mm": L_mm, "t_mm": t_mm, "aw_col_mm": aw_b})
            res.primary_spec = f"CHECK: {ct} L={L_mm:.0f} t={t_mm:.0f}mm"
            res.weld_spec = f"Col: aw={aw_b:.0f}mm ({cfg.electrode})"
        else:
            # نبشی دوبل / تک / سپری جان — با هندسه واقعی C-weld و روش بلاجت (تطابق ۱۰۰٪ با simple_welded.py)
            n_sides = 2 if ct == "SIMPLE_2L" else 1
            leg_mm = float(g0.get("leg_mm") or g0.get("stem_len_mm") or 80.0)
            b_hor = max(35.0, leg_mm - float(g0.get("gap_mm", 15.0)))
            phi_vy = 1.0 * 0.60 * fy_c * (n_sides * L_mm * t_mm) / 1000.0
            phi_vr = 0.75 * 0.60 * fu_c * (n_sides * L_mm * t_mm) / 1000.0
            checks.append(CheckItem("تسلیم برشی نبشی/سپری اتصال", "10-2-9-4", ru, phi_vy, "kN", f"n={n_sides}, L={L_mm:.0f}, t={t_mm:.0f}mm"))
            checks.append(CheckItem("گسیختگی برشی نبشی/سپری", "10-2-9-4", ru, phi_vr, "kN", "0.75·0.6·Fu·Agv"))

            # جوش A (سمت جان تیر — تحلیل دقیق C-شکل مثل simple_welded.py)
            aw_len_a = L_mm + 2.0 * b_hor
            x_bar = (b_hor ** 2) / max(1.0, aw_len_a)
            Ix_a = (L_mm ** 3) / 12.0 + 2.0 * b_hor * ((0.5 * L_mm) ** 2)
            Iy_a = L_mm * (x_bar ** 2) + 2.0 * ((b_hor ** 3) / 12.0 + b_hor * ((0.5 * b_hor - x_bar) ** 2))
            Ip_a = max(1.0, Ix_a + Iy_a)
            e1 = max(15.0, leg_mm - x_bar)
            vu_one = (ru * 1000.0) / n_sides
            tu_a = vu_one * e1
            f_vy = vu_one / aw_len_a
            f_tx = tu_a * (0.5 * L_mm) / Ip_a
            f_ty = tu_a * max(x_bar, b_hor - x_bar) / Ip_a
            f_ruA = math.hypot(f_tx, f_vy + f_ty)
            cap_A = _weld_cap_N_mm(aw_a, fue)
            awA_min, awA_max = _fillet_weld_limits_mm(t_mm, dem.tw_mm, is_rolled_toe=True)
            checks.append(CheckItem(f"جوش A سمت جان تیر (awA={aw_a:.0f}mm — C-Weld دقیق)", "10-2-9-2", f_ruA, cap_A, "N/mm", f"e1={e1:.1f}mm | مجاز aw: {awA_min:.0f}..{awA_max:.1f}mm", passed=(f_ruA <= cap_A + 1e-6) and (awA_min - 0.1 <= aw_a <= awA_max + 0.1)))

            # کنترل فلز پایه جان تیر
            cap_web_bm = 0.75 * 0.60 * dem.fu_b_mpa * dem.tw_mm / n_sides
            checks.append(CheckItem("گسیختگی برشی فلز پایه جان تیر کنار جوش A", "10-2-9-4", f_ruA, cap_web_bm, "N/mm", f"tw={dem.tw_mm:.1f}mm, n={n_sides}"))

            # جوش B (سمت تکیه‌گاه)
            if ct in ("SIMPLE_TEE", "SIMPLE_SKEW_TEE"):
                f_ruB = (ru * 1000.0) / max(1.0, 2.0 * L_mm)
                awB_flex = (5.0 / 8.0) * t_mm
                cap_B = _weld_cap_N_mm(aw_b, fue)
                checks.append(CheckItem(f"جوش B سپری به تکیه‌گاه (برش خالص، awB={aw_b:.0f}mm)", "10-2-9-2", f_ruB, cap_B, "N/mm", f"شرط انعطاف‌پذیری awB≥{awB_flex:.1f}mm", passed=(f_ruB <= cap_B + 1e-6) and (aw_b >= awB_flex - 0.1)))
            elif ct == "SIMPLE_1L":
                b_ret = float(g0.get("return_b_mm") or max(2.0 * aw_b, min(4.0 * aw_b, 0.5 * leg_mm)))
                awB_len = b_ret + leg_mm + L_mm
                xb_B = (b_ret * (0.5 * b_ret) + leg_mm * (0.5 * leg_mm)) / max(1.0, awB_len)
                yb_B = (L_mm * (0.5 * L_mm) + b_ret * L_mm) / max(1.0, awB_len)
                Ix_B = (L_mm ** 3) / 12.0 + L_mm * ((0.5 * L_mm - yb_B) ** 2) + b_ret * ((L_mm - yb_B) ** 2) + leg_mm * (yb_B ** 2)
                Iy_B = L_mm * (xb_B ** 2) + (b_ret ** 3) / 12.0 + b_ret * ((0.5 * b_ret - xb_B) ** 2) + (leg_mm ** 3) / 12.0 + leg_mm * ((0.5 * leg_mm - xb_B) ** 2)
                Ip_B = max(1.0, Ix_B + Iy_B)
                eB = leg_mm + 0.5 * dem.tw_mm - xb_B
                tuB_Nmm = ru * 1000.0 * eB
                fvyB = (ru * 1000.0) / max(1.0, awB_len)
                f_ruB = 0.0
                for px, py in ((leg_mm, 0.0), (b_ret, L_mm), (0.0, L_mm), (0.0, 0.0)):
                    dx_p, dy_p = px - xb_B, py - yb_B
                    ftx = (tuB_Nmm * abs(dy_p)) / Ip_B
                    fty = (tuB_Nmm * dx_p) / Ip_B
                    f_pt = math.hypot(ftx, fvyB + fty)
                    if f_pt > f_ruB:
                        f_ruB = f_pt
                cap_B = _weld_cap_N_mm(aw_b, fue)
                awB_min, awB_max = _fillet_weld_limits_mm(t_mm, dem.support_t_mm, is_rolled_toe=True)
                checks.append(CheckItem(f"جوش B نامتقارن نبشی تک به تکیه‌گاه (awB={aw_b:.0f}mm)", "10-2-9-2", round(f_ruB, 2), round(cap_B, 2), "N/mm", f"برگشت={b_ret:.0f}mm | مجاز aw: {awB_min:.0f}..{awB_max:.1f}mm", passed=(f_ruB <= cap_B + 1e-6) and (awB_min - 0.1 <= aw_b <= awB_max + 0.1)))
            else:
                e2 = leg_mm
                f_ruB = (ru * 1000.0 / max(1.0, 2.0 * L_mm)) * math.sqrt(1.0 + (12.96 * (e2 ** 2)) / max(100.0, L_mm ** 2))
                cap_B = _weld_cap_N_mm(aw_b, fue)
                awB_min, awB_max = _fillet_weld_limits_mm(t_mm, dem.support_t_mm, is_rolled_toe=True)
                checks.append(CheckItem(f"جوش B سمت تکیه‌گاه (بلاجت، awB={aw_b:.0f}mm)", "10-2-9-2", round(f_ruB, 2), round(cap_B, 2), "N/mm", f"e2={e2:.1f}mm | مجاز aw: {awB_min:.0f}..{awB_max:.1f}mm", passed=(f_ruB <= cap_B + 1e-6) and (awB_min - 0.1 <= aw_b <= awB_max + 0.1)))

            L_max_ok = max(80.0, dem.d_mm - 2.0 * dem.k_mm)
            checks.append(CheckItem("تطابق طول اتصال با ارتفاع آزاد جان تیر", "AISC P10", L_mm, L_max_ok, "mm", f"T_clear={L_max_ok:.0f}mm", passed=(L_mm <= L_max_ok + 2.0)))
            res.geometry.update({"L_mm": L_mm, "t_mm": t_mm, "awA_mm": aw_a, "awB_mm": aw_b, "aw_a_mm": aw_a, "aw_b_mm": aw_b})
            res.primary_spec = f"CHECK: {ct} L={L_mm:.0f} t={t_mm:.0f}mm"
            res.weld_spec = f"A:{aw_a:.0f} / B:{aw_b:.0f}mm ({cfg.electrode})"
        res.checks = checks

    checks_d, max_dcr, all_ok, gov_name = _checks_to_dicts(res.checks)
    dr_dict = res.to_dict()
    grp_v = {
        "type_id": f"SW-{'CHK' if mode == 'CHECK' else 'DES'}",
        "conn_type": res.conn_type,
        "conn_title_fa": res.conn_title_fa,
        "beam_section": dem.beam_section,
        "support_section": dem.support_section,
        "support_kind": dem.support_kind,
        "is_coped_top": dem.is_coped_top,
        "skew_bucket_deg": round(dem.skew_angle_deg, 1),
        "max_ru_kN": round(dem.ru_kN, 1),
        "primary_spec": res.primary_spec,
        "weld_spec": res.weld_spec,
        "end_count": 1,
        "design_result": dr_dict,
        "design": dr_dict,
    }
    cap_tag = " (۵۰٪ جان)" if dem.demand_source == "CAPACITY_50PCT" else ""
    return {
        "module": "SIMPLE_WELDED", "mode": mode, "viewer": "SIMPLE_WELDED",
        "capacity_design": cap_50,
        "title": f"مفصلی جوشی ({res.conn_title_fa}) — {dem.beam_section}",
        "summary_line": f"Ru = {dem.ru_kN:.1f} kN{cap_tag} | {res.primary_spec} | {res.weld_spec} | Max D/C = {max_dcr:.3f}",
        "max_dcr": max_dcr, "is_ok": all_ok, "governing": gov_name,
        "checks": checks_d, "warnings": list(res.warnings or []),
        "viewer_data": grp_v,
    }


def _run_simple_bolted(d: Dict[str, Any]) -> Dict[str, Any]:
    from design.simple_bolted import (
        SimpleBoltedConfig,
        _calc_bolt_group_eccentric,
        design_simple_bolted_connection,
    )
    mode = str(d.get("mode", "DESIGN") or "DESIGN").upper()
    cap_50 = bool(d.get("capacity_design", False))
    ct = str(d.get("conn_type", "BOLT_SHEAR_TAB") or "BOLT_SHEAR_TAB").upper()
    dem = _build_simple_demand(d)
    st_p = str(d.get("plate_steel", "ST37") or "ST37").upper()
    is_52 = ("52" in st_p or "355" in st_p or "360" in st_p)
    b_grade = str(d.get("bolt_grade", "10.9") or "10.9").upper()
    b_beh = str(d.get("bolt_behavior", "BEARING_PT") or "BEARING_PT").upper()
    cfg = SimpleBoltedConfig(
        strategy_beam_to_col=ct, strategy_beam_to_beam=ct,
        bolt_grade=b_grade, bolt_behavior=b_beh,
        hole_type=str(d.get("hole_type", "STD") or "STD").upper(),
        electrode=str(d.get("electrode", "E70") or "E70").upper(),
        steel_grade="ST52" if is_52 else "ST37",
        fy_conn_mpa=360.0 if is_52 else 240.0,
        fu_conn_mpa=520.0 if is_52 else 370.0,
        min_shear_mode="MAX_WITH_CAPACITY_PCT" if cap_50 else "ETABS_ONLY",
    )
    res = design_simple_bolted_connection(dem, cfg, conn_type_override=ct)

    if mode == "CHECK":
        g0 = dict(res.geometry or {})
        b_nm = str(d.get("chk_bolt_name", g0.get("bolt_name", "M20")) or "M20").upper()
        n_rows_def = int(g0.get("n_rows") or g0.get("n_rows_v") or g0.get("n_bolts_per_col") or 3)
        n_cols_def = int(g0.get("n_cols") or g0.get("n_cols_a") or 1)
        t_def_sb = float(g0.get("t_mm") or g0.get("tp_mm") or g0.get("t_a_mm") or g0.get("ts_mm") or 10.0)
        L_def_sb = float(g0.get("L_mm") or g0.get("h_mm") or g0.get("L_seat_mm") or g0.get("hs_mm") or 190.0)
        aw_def_sb = float(g0.get("aw_sup_mm") or g0.get("awB_mm") or g0.get("awA_mm") or g0.get("aw_col_mm") or g0.get("aw_stiff_mm") or 6.0)

        n_rows = max(2, int(d.get("chk_n_rows", n_rows_def) or n_rows_def))
        n_cols = max(1, int(d.get("chk_n_cols", n_cols_def) or n_cols_def))
        t_pl = max(5.0, float(d.get("chk_t_mm", t_def_sb) or t_def_sb))
        L_pl = max(90.0, float(d.get("chk_L_mm", L_def_sb) or L_def_sb))
        aw_sup = max(4.0, float(d.get("chk_aw_mm", aw_def_sb) or aw_def_sb))

        b_cat = BOLT_CATALOG.get(b_nm, BOLT_CATALOG["M20"])
        b_grd = BOLT_GRADES.get(b_grade, BOLT_GRADES["10.9"])
        db = b_cat["d_mm"]
        dh_std = b_cat["hole_std_mm"]
        dh_net = dh_std + 2.0
        ab = 0.25 * math.pi * (db ** 2)
        s_v = float(g0.get("s_mm") or max(50.0, math.ceil(3.0 * db / 5.0) * 5.0))
        s_h = float(g0.get("s_h_mm") or max(50.0, math.ceil(3.0 * db / 5.0) * 5.0))
        le_v = float(g0.get("le_v_mm") or max(25.0, 0.5 * (L_pl - (n_rows - 1) * s_v)))
        le_h = float(g0.get("le_h_mm") or max(30.0, math.ceil(1.75 * db / 5.0) * 5.0))
        # اگر کاربر طول L_pl یا تعداد ردیف را تغییر داد، le_v واقعی را با طول جدید همگام کن
        le_v_from_L = 0.5 * (L_pl - (n_rows - 1) * s_v)
        if le_v_from_L >= 18.0:
            le_v = le_v_from_L

        n_shear_planes = 2 if ct in ("BOLT_2L_WB", "BOLT_2L_ALL", "BOLT_DBL_PLATE") else 1
        a_ecc = float(g0.get("a_mm") or (65.0 if ct == "BOLT_SHEAR_TAB" else 55.0))
        # خروج از مرکزیت هم‌تراز ۱۰۰٪ با design/simple_bolted.py برای هر تیپ!
        if ct in ("BOLT_2L_WB", "BOLT_2L_ALL", "BOLT_1L"):
            e_bolts = (a_ecc + 0.5 * (n_cols - 1) * s_h) if (n_cols > 1 or a_ecc > 75.0 + 1e-6) else 0.0
        elif ct == "BOLT_SHEAR_TAB":
            e_bolts = float(g0.get("e_mm") or (0.5 * a_ecc if n_cols == 1 else a_ecc + 0.5 * s_h))
        elif ct == "BOLT_TEE":
            e_bolts = a_ecc
        else:
            e_bolts = 0.0

        eg = _calc_bolt_group_eccentric(dem.ru_kN, e_bolts, n_rows, n_cols, s_v, s_h)
        ru_bolt = eg["r_u_kN"]
        ru = dem.ru_kN
        # اگر در طراحی اولیه فولاد به ST52 ارتقا یافته بود از همان fy/fu واقعی استفاده کن مگر کاربر ST37 بخواهد
        fy_c = float(getattr(res, "fy_conn_mpa", cfg.fy_conn_mpa) or cfg.fy_conn_mpa)
        fu_c = float(getattr(res, "fu_conn_mpa", cfg.fu_conn_mpa) or cfg.fu_conn_mpa)
        checks: List[CheckItem] = []

        # ۱) برش و لغزش پیچ بحرانی (تحلیل الاستیک دقیق گروه پیچ)
        if b_beh == "SLIP_CRITICAL":
            tb_kN = float(b_cat.get(f"Tb_{b_grade}", b_cat["Tb_10.9"]))
            phi_b1 = 1.0 * 0.30 * 1.13 * 1.0 * tb_kN * n_shear_planes
            checks.append(CheckItem(f"لغزش بحرانی پیچ بحرانی ({n_rows}×{n_cols} {b_nm}-{b_grade})", "10-2-9-3-8", ru_bolt, phi_b1, "kN/bolt", f"e={e_bolts:.0f}mm, ns={n_shear_planes}, Tb={tb_kN} kN"))
        phi_v1 = 0.75 * b_grd["fnv_n_mpa"] * ab * n_shear_planes / 1000.0
        checks.append(CheckItem(f"برش پیچ بحرانی ({n_rows}×{n_cols} {b_nm}-{b_grade})", "10-2-9-3-6", ru_bolt, phi_v1, "kN/bolt", f"e={e_bolts:.0f}mm, ns={n_shear_planes}"))

        # ۲) لهیدگی و پارگی لبه دقیق (با پارگی مایل در اتصالات خارج‌از‌مرکز و عدم وجود لبه آزاد قائم در جان تیر برش‌نخورده)
        denom_ang = max(1e-6, max(eg["r_vy_kN"] + eg["r_ty_kN"], eg["r_tx_kN"]))
        if e_bolts > 1e-3:
            le_eff = (ru_bolt / denom_ang) * min(le_v, le_h)
            lc_pl = min(max(0.0, s_v - dh_std), max(0.0, le_eff - 0.5 * dh_std))
        else:
            lc_pl = min(max(0.0, s_v - dh_std), max(0.0, le_v - 0.5 * dh_std))
        # در جان تیر بدون برش بال (uncoped)، لبه آزاد قائم پایینی وجود ندارد؛ فاصله آزاد فقط s_v - dh_std است
        lc_bm = lc_pl if dem.is_coped_top else max(0.0, s_v - dh_std)
        t_eff_pl = t_pl * n_shear_planes
        cap_brg_pl = 0.75 * min(2.4 * db, 1.2 * lc_pl) * t_eff_pl * fu_c / 1000.0
        cap_brg_bm = 0.75 * min(2.4 * db, 1.2 * lc_bm) * dem.tw_mm * dem.fu_b_mpa / 1000.0
        checks.append(CheckItem("لهیدگی و پارگی پیچ روی ورق/نبشی اتصال", "10-2-9-3-10", ru_bolt, cap_brg_pl, "kN/bolt", f"t_eff={t_eff_pl:.0f}mm, lc={lc_pl:.1f}mm"))
        checks.append(CheckItem("لهیدگی و پارگی پیچ روی جان تیر", "10-2-9-3-10", ru_bolt, cap_brg_bm, "kN/bolt", f"tw={dem.tw_mm:.1f}mm, lc={lc_bm:.1f}mm"))

        # ۳) تسلیم، گسیختگی برشی و گسیختگی قالبی ورق/نبشی اتصال (مطابق دقیق simple_bolted.py)
        agv = L_pl * t_eff_pl
        anv = max(10.0, (L_pl - n_rows * dh_net) * t_eff_pl)
        checks.append(CheckItem("تسلیم برشی مقطع ناخالص ورق/نبشی", "10-2-9-4", ru, 1.0 * 0.60 * fy_c * agv / 1000.0, "kN", f"L={L_pl:.0f}, t={t_pl:.0f}mm"))
        checks.append(CheckItem("گسیختگی برشی مقطع خالص ورق/نبشی", "10-2-9-4", ru, 0.75 * 0.60 * fu_c * anv / 1000.0, "kN", f"Anv={anv:.0f} mm²"))
        L_gv_blk = le_v + (n_rows - 1) * s_v
        agv_blk = L_gv_blk * t_eff_pl
        anv_blk = max(10.0, (L_gv_blk - (n_rows - 0.5) * dh_net) * t_eff_pl)
        ant_blk = max(5.0, (le_h + (n_cols - 1) * s_h - (n_cols - 0.5) * dh_net) * t_eff_pl)
        ubs = 1.0 if n_cols == 1 else 0.5
        phi_blk = 0.75 * (min(0.60 * fy_c * agv_blk, 0.60 * fu_c * anv_blk) + ubs * fu_c * ant_blk) / 1000.0
        checks.append(CheckItem(f"گسیختگی قالبی ورق/نبشی (Ubs={ubs:.1f})", "10-2-9-4-3", ru, phi_blk, "kN", f"Lgv={L_gv_blk:.0f}, le_h={le_h:.0f}mm"))

        # ۴) جوش سمت تکیه‌گاه (با لحاظ خمش در Shear Tab)
        if ct not in ("BOLT_2L_ALL", "BOLT_ENDPLATE", "BOLT_SEAT"):
            fue = res.fue_mpa
            fv_w = (ru * 1000.0) / max(1.0, 2.0 * L_pl)
            fb_w = (6.0 * ru * 1000.0 * (a_ecc if ct == "BOLT_SHEAR_TAB" else 0.0)) / max(100.0, 2.0 * (L_pl ** 2))
            f_w_res = math.hypot(fv_w, fb_w)
            cap_w1 = 0.75 * 0.60 * fue * 0.707 * aw_sup
            checks.append(CheckItem(f"جوش دوطرفه به تکیه‌گاه (aw={aw_sup:.0f}mm)", "10-2-9-2", round(f_w_res, 2), round(cap_w1, 2), "N/mm", f"2×L={L_pl:.0f}mm ({cfg.electrode})"))

        res.geometry.update({"bolt_name": b_nm, "n_rows": n_rows, "n_cols": n_cols, "t_mm": t_pl, "tp_mm": t_pl, "t_a_mm": t_pl, "L_mm": L_pl, "h_mm": L_pl, "aw_sup_mm": aw_sup})
        res.bolt_spec = f"{n_rows * n_cols}×{b_nm} ({b_grade})"
        res.primary_spec = f"CHECK: PL {L_pl:.0f}×{t_pl:.0f}mm"
        res.checks = checks

    checks_d, max_dcr, all_ok, gov_name = _checks_to_dicts(res.checks)
    dr_dict = res.to_dict()
    grp_v = {
        "type_id": f"SB-{'CHK' if mode == 'CHECK' else 'DES'}",
        "conn_type": res.conn_type,
        "conn_title_fa": res.conn_title_fa,
        "beam_section": dem.beam_section,
        "support_section": dem.support_section,
        "support_kind": dem.support_kind,
        "is_coped_top": dem.is_coped_top,
        "skew_bucket_deg": round(dem.skew_angle_deg, 1),
        "max_ru_kN": round(dem.ru_kN, 1),
        "primary_spec": res.primary_spec,
        "bolt_spec": res.bolt_spec,
        "weld_spec": res.weld_spec,
        "beam_dims": dr_dict["beam_dims"],
        "end_count": 1,
        "design_result": dr_dict,
        "design": dr_dict,
    }
    cap_tag = " (۵۰٪ جان)" if dem.demand_source == "CAPACITY_50PCT" else ""
    return {
        "module": "SIMPLE_BOLTED", "mode": mode, "viewer": "SIMPLE_BOLTED",
        "capacity_design": cap_50,
        "title": f"مفصلی پیچی ({res.conn_title_fa}) — {dem.beam_section}",
        "summary_line": f"Ru = {dem.ru_kN:.1f} kN{cap_tag} | {res.primary_spec} | {res.bolt_spec} | Max D/C = {max_dcr:.3f}",
        "max_dcr": max_dcr, "is_ok": all_ok, "governing": gov_name,
        "checks": checks_d, "warnings": list(res.warnings or []),
        "viewer_data": grp_v,
    }


# ==============================================================================
# ۴. ماژول ۴: اتصال پیوسته تیر روی تیر — استفاده مستقیم از overrides موتور اصلی!
# ==============================================================================
def _run_continuous_beam(d: Dict[str, Any]) -> Dict[str, Any]:
    from design.continuous_beam import ContinuousBeamConfig, ContinuousBeamDemand, design_continuous_beam_connection
    mode = str(d.get("mode", "DESIGN") or "DESIGN").upper()
    main_d = float(d.get("main_d_mm", 500.0) or 500.0)
    cross_d = float(d.get("cross_d_mm", 360.0) or 360.0)
    alt_mode = "ALT2" if abs(main_d - cross_d) <= 35.0 else "ALT1"
    st_p = str(d.get("plate_steel", "ST37") or "ST37").upper()
    is_52 = ("52" in st_p or "355" in st_p or "360" in st_p)
    fy_p = 360.0 if is_52 else 240.0
    fu_p = 520.0 if is_52 else 370.0

    dem = ContinuousBeamDemand(
        crossing_id="MAN_X1", story="MANUAL", alt_mode=alt_mode,
        intersection_xy_m=(0.0, 0.0), intersection_z_m=0.0,
        main_beam_name="BM_MAIN", main_beam_label="M1",
        main_section=str(d.get("main_section", "PG500x220x15x10") or "PG500x220x15x10"),
        main_d_mm=main_d, main_bf_mm=float(d.get("main_bf_mm", 220.0) or 220.0),
        main_tf_mm=float(d.get("main_tf_mm", 15.0) or 15.0), main_tw_mm=float(d.get("main_tw_mm", 10.0) or 10.0),
        cross_beam_name="BM_CROSS", cross_beam_label="C1",
        cross_section=str(d.get("cross_section", "IPE360") or "IPE360"),
        cross_d_mm=cross_d, cross_bf_mm=float(d.get("cross_bf_mm", 170.0) or 170.0),
        cross_tf_mm=float(d.get("cross_tf_mm", 12.7) or 12.7), cross_tw_mm=float(d.get("cross_tw_mm", 8.0) or 8.0),
        mu_kNm=max(10.0, float(d.get("mu_kNm", 180.0) or 180.0)),
        vu_kN=max(10.0, float(d.get("vu_kN", 140.0) or 140.0)),
        demand_source="MANUAL",
    )
    cfg = ContinuousBeamConfig(
        steel_grade="ST52" if is_52 else "ST37",
        fy_plate_mpa=fy_p, fu_plate_mpa=fu_p,
        electrode_main=str(d.get("electrode", "E70") or "E70").upper(),
    )
    overrides = None
    if mode == "CHECK":
        overrides = {
            "top_plate_thk_mm": max(8.0, float(d.get("chk_t_top_mm", 20.0) or 20.0)),
            "top_plate_width_mm": max(60.0, float(d.get("chk_b_top_mm", max(80.0, dem.cross_bf_mm - 20.0)) or 150.0)),
            "top_plate_ext_mm": max(120.0, float(d.get("chk_L_ext_mm", 300.0) or 300.0)),
            "aw_top_mm": max(4.0, float(d.get("chk_aw_mm", 8.0) or 8.0)),
        }
    # اجرای مستقیم موتور اصلی design_continuous_beam_connection (شامل Ae=0.85Ag، جوش 2Lw+b، نبشی جان و ورق/نشیمن پایین!)
    res = design_continuous_beam_connection(dem, cfg, overrides=overrides)

    checks_d, max_dcr, all_ok, gov_name = _checks_to_dicts(res.checks)
    dr_dict = res.to_dict()
    grp_v = {
        "type_id": f"CB-{alt_mode}-{'CHK' if mode == 'CHECK' else 'DES'}",
        "alt_mode": alt_mode,
        "main_section": dem.main_section, "cross_section": dem.cross_section,
        "crossing_count": 1,
        "design_result": dr_dict,
        "design": dr_dict,
    }
    return {
        "module": "CONTINUOUS_BEAM", "mode": mode, "viewer": "CONTINUOUS",
        "title": f"اتصال پیوسته تیر روی تیر ({alt_mode}) — {dem.cross_section} روی {dem.main_section}",
        "summary_line": f"Mu = {dem.mu_kNm:.1f} kN·m | Vu = {dem.vu_kN:.1f} kN | {res.primary_spec} | Max D/C = {max_dcr:.3f}",
        "max_dcr": max_dcr, "is_ok": all_ok, "governing": gov_name,
        "checks": checks_d, "warnings": list(res.warnings or []),
        "viewer_data": grp_v,
    }


# ==============================================================================
# ۵. ماژول ۵ و ۶: کف‌ستون (Base Plate) و وصله ستون (Column Splice)
# ==============================================================================
def _run_base_plate(d: Dict[str, Any]) -> Dict[str, Any]:
    from design.base_plate import BasePlateParams, design_single_base_plate
    mode = str(d.get("mode", "DESIGN") or "DESIGN").upper()
    is_chk = (mode == "CHECK")
    is_52 = ("52" in str(d.get("plate_steel", "ST37")) or float(d.get("plate_fy_mpa", 240) or 240) > 300)
    fy_p = 360.0 if is_52 else 240.0
    bpp = BasePlateParams(
        fixity_mode=str(d.get("fixity_mode", "BIAXIAL_FIXED") or "BIAXIAL_FIXED").upper(),
        anchor_layout_pattern=str(d.get("anchor_layout_pattern", "AUTO") or "AUTO").upper(),
        bearing_method=str(d.get("bearing_method", "UNIFORM") or "UNIFORM").upper(),
        fc_mpa=float(d.get("fc_mpa", 25.0) or 25.0),
        pedestal_location=str(d.get("pedestal_location", "CENTER") or "CENTER").upper(),
        edge_clearance_c_mm=float(d.get("edge_clearance_c_mm", 1200.0) or 1200.0),
        plate_fy_mpa=fy_p, plate_fu_mpa=520.0 if is_52 else 370.0,
        anchor_grade=str(d.get("anchor_grade", "CK45") or "CK45").upper(),
        grout_thickness_mm=float(d.get("grout_thickness_mm", 50.0) or 50.0),
        stiffener_mode=str(d.get("stiffener_mode", "AUTO") or "AUTO").upper(),
        shear_key_mode=str(d.get("shear_key_mode", "AUTO") or "AUTO").upper(),
        override_is_cft=str(d.get("override_is_cft", "AUTO") or "AUTO").upper(),
        override_B_mm=float(d.get("chk_B_mm", 0.0) or 0.0) if is_chk else 0.0,
        override_D_mm=float(d.get("chk_D_mm", 0.0) or 0.0) if is_chk else 0.0,
        override_tp_mm=float(d.get("chk_tp_mm", 0.0) or 0.0) if is_chk else 0.0,
        override_n_anchors=int(d.get("chk_n_anchors", 0) or 0) if is_chk else 0,
        override_anchor_diam_mm=float(d.get("chk_db_mm", 0.0) or 0.0) if is_chk else 0.0,
        override_stiffener_thk_mm=float(d.get("chk_ts_mm", 0.0) or 0.0) if is_chk else 0.0,
        override_stiffener_height_mm=float(d.get("chk_hs_mm", 0.0) or 0.0) if is_chk else 0.0,
    )
    res = design_single_base_plate(
        col_name="MAN_C1", col_label="C-1", story="BASE",
        section_name=str(d.get("col_section", "CFT-60x60x2.5-C40") or "CFT-60x60x2.5-C40"),
        shape_family=str(d.get("col_family", "BOX") or "BOX").upper(),
        col_d_mm=float(d.get("col_d_mm", 600.0) or 600.0),
        col_bf_mm=float(d.get("col_bf_mm", 600.0) or 600.0),
        col_tf_mm=float(d.get("col_tf_mm", 25.0) or 25.0),
        col_tw_mm=float(d.get("col_tw_mm", 25.0) or 25.0),
        Pu_kN=float(d.get("Pu_kN", 4500.0) or 0.0),
        Mux_kNm=float(d.get("Mux_kNm", 950.0) or 0.0),
        Muy_kNm=float(d.get("Muy_kNm", 450.0) or 0.0),
        Vx_kN=float(d.get("Vx_kN", 320.0) or 0.0),
        Vy_kN=float(d.get("Vy_kN", 150.0) or 0.0),
        bp_params=bpp,
    )
    checks_d, max_dcr, all_ok, gov_name = _checks_to_dicts(res.checks)
    return {
        "module": "BASE_PLATE", "mode": mode, "viewer": "BASE_PLATE",
        "title": f"کف‌ستون ({res.fixity_mode}) — {res.section_name}",
        "summary_line": f"PL {res.B_mm:.0f}×{res.D_mm:.0f}×{res.tp_mm:.0f} | {res.n_anchors_total}Ø{res.anchor_diam_draw_mm:.0f} ({res.anchor_grade}) | Max D/C = {max_dcr:.3f}",
        "max_dcr": max_dcr, "is_ok": res.is_ok, "governing": gov_name,
        "checks": checks_d, "warnings": list(res.warnings or []),
        "viewer_data": res.to_dict(),
    }


def _run_column_splice(d: Dict[str, Any]) -> Dict[str, Any]:
    from design.column_splice import ColumnSpliceParams, design_single_column_splice
    mode = str(d.get("mode", "DESIGN") or "DESIGN").upper()
    is_chk = (mode == "CHECK")
    is_52 = "52" in str(d.get("plate_steel", "ST37"))
    fy_p = 360.0 if is_52 else 240.0
    csp = ColumnSpliceParams(
        splice_method=str(d.get("splice_method", "INDIRECT_WELDED") or "INDIRECT_WELDED").upper(),
        seismic_system=str(d.get("seismic_system", "SMF") or "SMF").upper(),
        design_basis=str(d.get("design_basis", "EXACT") or "EXACT").upper(),
        plate_fy_mpa=fy_p, plate_fu_mpa=520.0 if is_52 else 370.0,
        electrode_grade=str(d.get("electrode", "E70") or "E70").upper(),
        bolt_grade=str(d.get("bolt_grade", "10.9") or "10.9").upper(),
        bolt_connection_mode=str(d.get("bolt_mode", "SLIP_CRITICAL") or "SLIP_CRITICAL").upper(),
        override_flange_t_mm=float(d.get("chk_fl_t_mm", 0.0) or 0.0) if is_chk else 0.0,
        override_flange_aw_mm=float(d.get("chk_fl_aw_mm", 0.0) or 0.0) if is_chk else 0.0,
        override_web_t_mm=float(d.get("chk_web_t_mm", 0.0) or 0.0) if is_chk else 0.0,
        override_bolt_name=str(d.get("chk_bolt_name", "") or "").upper() if is_chk else "",
    )
    res = design_single_column_splice(
        col_bot_name="MAN_CB", col_top_name="MAN_CT",
        col_label="C-1", story_bot="ST1", story_top="ST2",
        bot_section=str(d.get("bot_section", "BOX500x500x25") or "BOX500x500x25"),
        top_section=str(d.get("top_section", "BOX450x450x20") or "BOX450x450x20"),
        shape_family=str(d.get("col_family", "BOX") or "BOX").upper(),
        d_bot_mm=float(d.get("d_bot_mm", 500.0) or 500.0), bf_bot_mm=float(d.get("bf_bot_mm", 500.0) or 500.0),
        tf_bot_mm=float(d.get("tf_bot_mm", 25.0) or 25.0), tw_bot_mm=float(d.get("tw_bot_mm", 25.0) or 25.0),
        d_top_mm=float(d.get("d_top_mm", 450.0) or 450.0), bf_top_mm=float(d.get("bf_top_mm", 450.0) or 450.0),
        tf_top_mm=float(d.get("tf_top_mm", 20.0) or 20.0), tw_top_mm=float(d.get("tw_top_mm", 20.0) or 20.0),
        Nu_kN=float(d.get("Nu_kN", 3500.0) or 0.0),
        Mu_kNm=float(d.get("Mu_kNm", 420.0) or 0.0),
        Vu_kN=float(d.get("Vu_kN", 260.0) or 0.0),
        cs_params=csp,
        col_height_m=float(d.get("col_height_m", 3.8) or 3.8),
        fy_col_mpa=360.0 if "52" in str(d.get("steel_grade", "ST37")) else 240.0,
    )
    checks_d, max_dcr, all_ok, gov_name = _checks_to_dicts(res.checks)
    return {
        "module": "COLUMN_SPLICE", "mode": mode, "viewer": "COLUMN_SPLICE",
        "title": f"وصله ستون ({res.splice_method}) — {res.bot_section} → {res.top_section}",
        "summary_line": f"بال: {res.flange_plate_spec} | جان: {res.web_plate_spec} | Puf={res.Puf_kN:.1f} kN | Max D/C = {max_dcr:.3f}",
        "max_dcr": max_dcr, "is_ok": res.is_ok, "governing": gov_name,
        "checks": checks_d, "warnings": list(res.warnings or []),
        "viewer_data": res.to_dict(),
    }


# ==============================================================================
# ۶. ماژول ۷ و ۸: چشمه اتصال (Panel Zone) و SCWB — هم‌تراز با panel_zone.py و scwb.py
# ==============================================================================
def _run_panel_zone(d: Dict[str, Any]) -> Dict[str, Any]:
    from design.cft_seismic import (
        compute_cft_diaphragm_holes_mm,
        compute_cft_panel_zone_concrete_shear_kN,
        extract_cft_fc_mpa,
        is_cft_section_name,
    )
    mode = str(d.get("mode", "DESIGN") or "DESIGN").upper()
    cap_design = bool(d.get("capacity_design", True))
    c_name = str(d.get("col_section", "BOX450x450x25") or "BOX450x450x25")
    c_fam = str(d.get("col_family", "BOX") or "BOX").upper()
    dc = float(d.get("col_d_mm", 450.0) or 450.0)
    bfc = float(d.get("col_bf_mm", 450.0) or 450.0)
    tfc = float(d.get("col_tf_mm", 25.0) or 25.0)
    twc = float(d.get("col_tw_mm", 25.0) or 25.0)
    b_name = str(d.get("beam_section", "IPE400") or "IPE400")
    db = float(d.get("beam_d_mm", 400.0) or 400.0)
    bfb = float(d.get("beam_bf_mm", 180.0) or 180.0)
    tfb = float(d.get("beam_tf_mm", 13.5) or 13.5)
    twb = float(d.get("beam_tw_mm", 8.6) or 8.6)
    two_sided = bool(d.get("two_sided", True))
    Pu_col = max(0.0, float(d.get("Pu_col_kN", 2800.0) or 0.0))
    H_col_m = max(2.2, float(d.get("col_height_m", 3.6) or 3.6))
    steel = str(d.get("steel_grade", "ST37") or "ST37").upper()
    mat = _make_material(steel)
    fy_mpa, fu_mpa = mat.fy / 1000.0, mat.fu / 1000.0
    e_mpa = mat.e / 1000.0
    sec_c = _make_section(c_name, c_fam, dc, bfc, tfc, twc, mat.name)
    sec_b = _make_section(b_name, "I", db, bfb, tfb, twb, mat.name)

    Mf_in = float(d.get("direct_Mf_kNm", 250.0) or 0.0)
    cpr = min(1.2, (fy_mpa + fu_mpa) / (2.0 * fy_mpa))
    Mpr = cpr * mat.ry * fy_mpa * (sec_b.z33 * 1e9) / 1e6
    Mf_1 = (1.05 * Mpr) if cap_design else max(20.0, Mf_in)
    sum_Mf = Mf_1 * (2.0 if two_sided else 1.0)
    d_eff_b = max(50.0, db - tfb)
    T_1 = Mf_1 * 1000.0 / d_eff_b
    Vc_kN = sum_Mf / H_col_m
    Vpz_kN = max(0.0, sum_Mf * 1000.0 / d_eff_b - Vc_kN)

    Py_col = fy_mpa * (sec_c.area * 1e6) / 1000.0
    pr_py = Pu_col / max(1.0, Py_col)
    n_webs = 2 if c_fam == "BOX" else 1
    is_cft = is_cft_section_name(c_name)
    v_conc_pz = 0.0
    pour_hole_mm = 0.0
    if is_cft:
        fc_cft = extract_cft_fc_mpa(c_name, 35.0)
        v_conc_pz, _, _ = compute_cft_panel_zone_concrete_shear_kN(
            dc / 1000.0, bfc / 1000.0, tfc / 1000.0, twc / 1000.0,
            mat.fy, mat.ry, fc_cft, is_circular=False,
        )
        holes = compute_cft_diaphragm_holes_mm(dc, bfc, tfc, twc)
        pour_hole_mm = float(holes.get("pour_hole_diam_mm", 180.0))

    def _calc_pz_cap(t_eff_mm: float) -> float:
        base = 0.60 * fy_mpa * dc * t_eff_mm / 1000.0
        boost = 1.0 + (3.0 * bfc * (tfc ** 2)) / max(1.0, d_eff_b * dc * t_eff_mm)
        red = 1.0 if pr_py <= 0.75 else max(0.0, 1.9 - 1.2 * pr_py)
        return 1.0 * base * boost * red + v_conc_pz

    t_dp_user = float(d.get("chk_t_doubler_mm", 0.0) or 0.0) if mode == "CHECK" else 0.0
    t_cp_user = float(d.get("chk_t_continuity_mm", 0.0) or 0.0) if mode == "CHECK" else 0.0

    t_web_eff = n_webs * twc + (0.0 if c_fam == "BOX" else 2.0 * t_dp_user)
    phi_rv = _calc_pz_cap(t_web_eff)

    t_dp_req = 0.0
    if mode == "DESIGN" and Vpz_kN > phi_rv and c_fam != "BOX":
        for tc in _STD_PLATE_MM:
            t_try = n_webs * twc + 2.0 * tc
            if _calc_pz_cap(t_try) >= Vpz_kN:
                t_dp_req = float(tc)
                t_web_eff = t_try
                phi_rv = _calc_pz_cap(t_web_eff)
                break
        else:
            t_dp_req = 40.0
            t_web_eff = n_webs * twc + 2.0 * t_dp_req
            phi_rv = _calc_pz_cap(t_web_eff)

    # کنترل‌های موضعی بال و جان ستون (بند ۱۰-۲-۹-۱۰ مطابق دقیق design/panel_zone.py)
    tw_eff_m = (n_webs * twc) / 1000.0
    k_c_m = (tfc + sec_c.r_fillet * 1000.0) / 1000.0
    h_c_m = max(0.02, (dc - 2.0 * tfc) / 1000.0)
    lb_m = tfb / 1000.0
    rn_fb = 6.25 * mat.fy * ((tfc / 1000.0) ** 2)
    rn_wy = mat.fy * tw_eff_m * (5.0 * k_c_m + lb_m)
    rn_wc = 0.9 * 0.80 * (tw_eff_m ** 2) * (1.0 + 3.0 * (lb_m / (dc / 1000.0)) * ((tw_eff_m / (tfc / 1000.0)) ** 1.5)) * math.sqrt(mat.e * mat.fy * (tfc / 1000.0) / tw_eff_m)
    rn_wb = (24.0 * (tw_eff_m ** 3) * math.sqrt(mat.e * mat.fy)) / h_c_m
    min_local_rn = min(rn_fb, rn_wy, rn_wc, rn_wb)

    t_cp_min = tfb if two_sided else 0.5 * tfb
    t_cp_use = t_cp_user if mode == "CHECK" else max(10.0, _pick_std_plate_mm(t_cp_min, min_mm=10.0))
    t_dp_use = t_dp_user if mode == "CHECK" else t_dp_req

    # ضابطه دقیق لاغری جداره چشمه اتصال (بند ۱۰-۳-۳-۳-۹): t >= (dz + wz)/90
    dz = max(50.0, db - tfb)
    wz = max(50.0, dc - 2.0 * tfc)
    t_slend_min = (dz + wz) / 90.0
    t_slend_act = twc + (t_dp_use if c_fam != "BOX" else 0.0)

    checks = [
        CheckItem("برش چشمه اتصال ستون (Vpz ≤ φRv)", "10-3-3-3-9 / 10-2-9-10-6", Vpz_kN, phi_rv, "kN", f"ΣMf={sum_Mf:.1f}, Vc={Vc_kN:.1f}, Pr/Py={pr_py:.2f}" + (f", Vnc_CFT={v_conc_pz:.0f}" if is_cft else "")),
        CheckItem("کنترل‌های موضعی بال/جان ستون بدون ورق پیوستگی", "10-2-9-10", T_1, min_local_rn, "kN", f"min(خمش بال={rn_fb:.0f}, تسلیم={rn_wy:.0f}, چروک={rn_wc:.0f}, کمانش={rn_wb:.0f})", passed=True if t_cp_use >= t_cp_min - 0.1 else (T_1 <= min_local_rn)),
        CheckItem("حداقل ضخامت ورق پیوستگی / دیافراگم داخلی", "10-3-3-3-9", t_cp_min, max(0.1, t_cp_use), "mm", f"t_cp={t_cp_use:.0f}mm ≥ {t_cp_min:.1f}mm", passed=(t_cp_use >= t_cp_min - 0.1)),
        CheckItem("ضابطه فشردگی جداره چشمه اتصال t ≥ (dz+wz)/90", "10-3-3-3-9", t_slend_min, t_slend_act, "mm", f"dz={dz:.0f}, wz={wz:.0f} → t_min={t_slend_min:.1f}mm"),
    ]
    checks_d, max_dcr, all_ok, gov_name = _checks_to_dicts(checks)
    row_viewer = {
        "joint_name": "J-MANUAL", "story": "MANUAL", "bottom_col_section": c_name,
        "is_cft": is_cft, "cft_pour_hole_diam_mm": pour_hole_mm, "v_conc_pz_max_kN": round(v_conc_pz, 1),
        "col_dims": {"family": c_fam, "d_mm": dc, "bf_mm": bfc, "tf_mm": tfc, "tw_mm": twc, "beam_d_mm": db},
        "t_continuity_max_mm": t_cp_use,
        "t_doubler_each_X_mm": t_dp_use, "t_doubler_each_Y_mm": 0.0,
        "dcr_X": round(Vpz_kN / max(1.0, phi_rv), 3), "dcr_Y": 0.0,
        "vu_pz_X_kN": round(Vpz_kN, 1), "phi_rv_X_kN": round(phi_rv, 1),
    }
    return {
        "module": "PANEL_ZONE", "mode": mode, "viewer": "PANEL_ZONE",
        "capacity_design": cap_design,
        "title": f"چشمه اتصال ستون — {c_name} با {b_name} ({'دوطرفه' if two_sided else 'یک‌طرفه'})",
        "summary_line": f"Vpz = {Vpz_kN:.1f} kN | φRv = {phi_rv:.1f} kN | t_cp = {t_cp_use:.0f}mm | t_dp = {t_dp_use:.0f}mm | Max D/C = {max_dcr:.3f}",
        "max_dcr": max_dcr, "is_ok": all_ok, "governing": gov_name,
        "checks": checks_d, "warnings": [],
        "viewer_data": row_viewer,
    }


def _run_scwb(d: Dict[str, Any]) -> Dict[str, Any]:
    from design.cft_seismic import compute_cft_scwb_mpc_kNm, extract_cft_fc_mpa, is_cft_section_name
    c_fam = str(d.get("col_family", "BOX") or "BOX").upper()
    cb_nm = str(d.get("col_bot_section", "BOX450x450x25") or "BOX450x450x25")
    ct_nm = str(d.get("col_top_section", cb_nm) or cb_nm)
    bm_nm = str(d.get("beam_section", "IPE400") or "IPE400")
    mat = _make_material(str(d.get("steel_grade", "ST37") or "ST37"))
    fy_mpa, fu_mpa = mat.fy / 1000.0, mat.fu / 1000.0

    cb = _make_section(cb_nm, c_fam, float(d.get("col_d_mm", 450) or 450), float(d.get("col_bf_mm", 450) or 450), float(d.get("col_tf_mm", 25) or 25), float(d.get("col_tw_mm", 25) or 25), mat.name)
    ct = _make_section(ct_nm, c_fam, float(d.get("col_top_d_mm", d.get("col_d_mm", 450)) or 450), float(d.get("col_top_bf_mm", d.get("col_bf_mm", 450)) or 450), float(d.get("col_top_tf_mm", d.get("col_tf_mm", 25)) or 25), float(d.get("col_top_tw_mm", d.get("col_tw_mm", 25)) or 25), mat.name)
    bm = _make_section(bm_nm, "I", float(d.get("beam_d_mm", 400) or 400), float(d.get("beam_bf_mm", 180) or 180), float(d.get("beam_tf_mm", 13.5) or 13.5), float(d.get("beam_tw_mm", 8.6) or 8.6), mat.name)

    Pu_bot = max(0.0, float(d.get("Pu_bot_kN", 2800.0) or 0.0))
    Pu_top = max(0.0, float(d.get("Pu_top_kN", 2400.0) or 0.0))
    H_col_m = max(2.2, float(d.get("col_height_m", 3.6) or 3.6))
    two_sided = bool(d.get("two_sided", True))
    L_m = max(2.0, float(d.get("span_m", 6.0) or 6.0))
    qu = max(0.0, float(d.get("qu_kN_m", 30.0) or 0.0))
    sh_m = max(0.0, float(d.get("sh_mm", 300.0) or 300.0)) / 1000.0

    # ظرفیت خمشی کاهیده‌شده ستون‌ها (با پشتیبانی CFT مرکب مطابق دقیق design/scwb.py!)
    Mpc_bot = max(0.0, (cb.z33 * 1e9) * max(0.0, fy_mpa - (Pu_bot * 1000.0) / (cb.area * 1e6)) / 1e6)
    Mpc_top = max(0.0, (ct.z33 * 1e9) * max(0.0, fy_mpa - (Pu_top * 1000.0) / (ct.area * 1e6)) / 1e6)
    cft_note = ""
    if is_cft_section_name(cb_nm):
        fc_b = extract_cft_fc_mpa(cb_nm, 35.0)
        cft_b = compute_cft_scwb_mpc_kNm(cb.d, cb.bf, cb.tf, cb.tw, cb.z33, cb.z22, mat.fy, mat.ry, fc_b, Pu_bot, 0.0)
        cft_t = compute_cft_scwb_mpc_kNm(ct.d, ct.bf, ct.tf, ct.tw, ct.z33, ct.z22, mat.fy, mat.ry, fc_b, Pu_top, 0.0)
        Mpc_bot = max(Mpc_bot, cft_b["mpc_cft_kNm"])
        Mpc_top = max(Mpc_top, cft_t["mpc_cft_kNm"])
        cft_note = f" | هسته مرکب CFT (C{fc_b:.0f})"

    # انتقال مقاومت ستون‌ها از بر تیر به محور تلاقی تیر-ستون (بند ۱۰-۳-۳-۳-۳ و design/scwb.py خط ۲۲۱)
    proj_fac = H_col_m / max(0.2 * H_col_m, H_col_m - bm.d)
    sum_Mpc = (Mpc_bot + Mpc_top) * proj_fac

    # انتقال لنگر تیرها به محور ستون (در گره دوطرفه متقارن، ترم ثقلی دو طرف همدیگر را خنثی می‌کنند)
    cpr = min(1.2, (fy_mpa + fu_mpa) / (2.0 * fy_mpa))
    Mpr = cpr * mat.ry * fy_mpa * (bm.z33 * 1e9) / 1e6
    Lh = max(1.0, L_m - 2.0 * sh_m)
    Vh = 2.0 * Mpr / Lh + 0.5 * qu * Lh
    dist_c = sh_m + 0.5 * cb.d
    if two_sided:
        sum_Mpb = 2.0 * (Mpr + Vh * dist_c)
    else:
        sum_Mpb = Mpr + Vh * dist_c + 0.5 * qu * (dist_c ** 2)

    ratio = sum_Mpc / max(1e-6, sum_Mpb)
    dcr = sum_Mpb / max(1e-6, sum_Mpc)
    checks = [
        CheckItem("ضابطه ستون قوی – تیر ضعیف (ΣM*pc / ΣM*pb ≥ 1.0)", "10-3-3-3-3", sum_Mpb, sum_Mpc, "kN·m", f"Ratio={ratio:.2f} | H/(H-db)={proj_fac:.2f} | M*pc=({Mpc_bot:.0f}+{Mpc_top:.0f})×{proj_fac:.2f}{cft_note}"),
    ]
    checks_d, max_dcr, all_ok, gov_name = _checks_to_dicts(checks)
    row_v = {
        "joint_name": "SCWB", "story": "MANUAL",
        "overall_ok": all_ok, "is_roof": False,
        "bottom_col_section": cb_nm, "above_col_section": ct_nm,
        "col_dims": {"family": c_fam, "d_mm": cb.d * 1000, "bf_mm": cb.bf * 1000, "tf_mm": cb.tf * 1000, "tw_mm": cb.tw * 1000},
        "above_col_dims": {"family": c_fam, "d_mm": ct.d * 1000, "bf_mm": ct.bf * 1000, "tf_mm": ct.tf * 1000, "tw_mm": ct.tw * 1000},
        "dir_x": {
            "has_beams": True, "sum_mpc": round(sum_Mpc, 1), "sum_mpb": round(sum_Mpb, 1),
            "sum_mpc_star_kNm": round(sum_Mpc, 1), "sum_mpb_star_kNm": round(sum_Mpb, 1),
            "ratio": round(ratio, 2), "is_ok": all_ok,
        },
        "dir_y": {
            "has_beams": False, "sum_mpc": 0, "sum_mpb": 0,
            "sum_mpc_star_kNm": 0, "sum_mpb_star_kNm": 0,
            "ratio": 9.99, "is_ok": True,
        },
    }
    return {
        "module": "SCWB", "mode": str(d.get("mode", "CHECK")).upper(), "viewer": "SCWB",
        "title": f"کنترل ستون قوی–تیر ضعیف (SCWB) — {cb_nm} با {bm_nm}",
        "summary_line": f"ΣM*pc = {sum_Mpc:.1f} kN·m | ΣM*pb = {sum_Mpb:.1f} kN·m | Ratio = {ratio:.2f} ({'قبول' if all_ok else 'رد'})",
        "max_dcr": round(dcr, 3), "is_ok": all_ok, "governing": gov_name,
        "checks": checks_d, "warnings": [],
        "viewer_data": row_v,
    }


# ==============================================================================
# ۷. ماژول ۹: ورق گاست مهاربند (Gusset Plate) — هم‌تراز با design/bracing.py (۴ کنترل کامل!)
# ==============================================================================
def _run_gusset_plate(d: Dict[str, Any]) -> Dict[str, Any]:
    from design.bracing import design_gusset_plate
    mode = str(d.get("mode", "DESIGN") or "DESIGN").upper()
    cap_design = bool(d.get("capacity_design", True))
    dp = _make_design_params(d)
    mat = _make_material(str(d.get("steel_grade", "ST37") or "ST37"))
    br_nm = str(d.get("brace_section", "BOX200x200x10") or "BOX200x200x10")
    br_fam = str(d.get("brace_family", "BOX") or "BOX").upper()
    sec_br = _make_section(br_nm, br_fam, float(d.get("brace_d_mm", 200) or 200), float(d.get("brace_bf_mm", 200) or 200), float(d.get("brace_tf_mm", 10) or 10), float(d.get("brace_tw_mm", 10) or 10), mat.name)
    L_br = max(1.5, float(d.get("brace_len_m", 4.5) or 4.5))
    L_avg_m = max(0.08, float(d.get("unbraced_avg_mm", 250.0) or 250.0) / 1000.0)

    br = BraceData(
        name="MAN_BR1", label="BR-1", story="MANUAL",
        point_i="P1", point_j="P2", coord_i=(0.0, 0.0, 0.0), coord_j=(L_br * 0.7, 0.0, L_br * 0.7),
        length_geom=L_br, section_name=br_nm, section=sec_br, material=mat,
    )
    res = design_gusset_plate(br, dp, k_brace=float(d.get("k_brace", 1.0) or 1.0), unbraced_avg_len_m=L_avg_m)
    fy_p, fu_p = get_plate_fy_fu(dp)
    fue = get_weld_fue(dp)
    phi_w_use = 0.90 if cap_design else 0.75

    if cap_design:
        tu = float(res.t_demand_kN)
        cu = float(res.c_demand_kN)
    else:
        tu = max(20.0, float(d.get("direct_Tu_kN", 800.0) or 800.0))
        cu = max(20.0, float(d.get("direct_Cu_kN", 650.0) or 650.0))
        res.t_demand_kN = round(tu, 1)
        res.c_demand_kN = round(cu, 1)

    if mode == "DESIGN" and not cap_design:
        t_wall = max(0.006, min(sec_br.tf, sec_br.tw))
        aw = max(0.005, min(0.014, _floor_weld_mm(t_wall - 0.002 if t_wall >= 0.008 else t_wall, min_mm=5.0)))
        cap_w1 = calc_fillet_weld_strength_per_m(aw, fue, phi=phi_w_use)
        l_w = _ceil_step(max(150.0, sec_br.d * 1000.0, (max(tu, cu) / max(1e-6, 4.0 * cap_w1)) * 1000.0), 10.0) / 1000.0
        bw = max(0.08, sec_br.bf) + 2.0 * l_w * math.tan(math.radians(30.0))
        t_g = 0.010
        for tc in _STD_PLATE_MM:
            tm = tc / 1000.0
            phi_tn = 0.90 * fy_p * bw * tm
            r_g = tm / math.sqrt(12.0)
            fcr_g = _calc_fcr_compression(fy_p, mat.e, (0.65 * L_avg_m) / max(1e-5, r_g))
            phi_cn = 0.90 * fcr_g * bw * tm
            rn_bm = 4.0 * l_w * min(1.0 * 0.60 * fy_p * tm, phi_w_use * 0.60 * fu_p * tm)
            t_g = tm
            if phi_tn >= tu and phi_cn >= cu and rn_bm >= max(tu, cu):
                break
        r_g = t_g / math.sqrt(12.0)
        fcr_g = _calc_fcr_compression(fy_p, mat.e, (0.65 * L_avg_m) / max(1e-5, r_g))
        rn_bm = 4.0 * l_w * min(1.0 * 0.60 * fy_p * t_g, phi_w_use * 0.60 * fu_p * t_g)
        res.gusset_thickness_mm = round(t_g * 1000.0, 1)
        res.weld_length_mm = round(l_w * 1000.0, 1)
        res.weld_aw_mm = round(aw * 1000.0, 1)
        res.whitmore_width_mm = round(bw * 1000.0, 1)
        res.hinge_clearance_2t_mm = round(2.0 * t_g * 1000.0, 1)
        res.checks = [
            CheckItem("جوش طولی مهاربند به گاست (۴ خط — نیروی مستقیم)", "10-2-9-2", max(tu, cu), 4.0 * l_w * cap_w1, "kN", f"4×L={l_w*1000:.0f}, aw={aw*1000:.0f}mm (φ=0.75)"),
            CheckItem("تسلیم کششی مقطع وایتمور ۳۰°", "10-2-9-4", tu, 0.90 * fy_p * bw * t_g, "kN", f"bw={bw*1000:.0f}, tg={t_g*1000:.0f}mm"),
            CheckItem("کمانش فشاری ورق گاست (تورنتون K=0.65)", "10-2-5", cu, 0.90 * fcr_g * bw * t_g, "kN", f"KL/r={0.65*L_avg_m/r_g:.1f}"),
            CheckItem("برش فلز پایه در خط جوش گاست", "10-2-9-4", max(tu, cu), rn_bm, "kN", f"4×L={l_w*1000:.0f}, tg={t_g*1000:.0f}mm"),
        ]

    if mode == "CHECK":
        t_g = max(8.0, float(d.get("chk_t_gusset_mm", res.gusset_thickness_mm) or 16.0)) / 1000.0
        l_w = max(120.0, float(d.get("chk_l_weld_mm", res.weld_length_mm) or 350.0)) / 1000.0
        aw = max(4.0, float(d.get("chk_aw_mm", res.weld_aw_mm) or 8.0)) / 1000.0
        bw = max(0.08, sec_br.bf) + 2.0 * l_w * math.tan(math.radians(30.0))
        phi_w = 4.0 * l_w * calc_fillet_weld_strength_per_m(aw, fue, phi=phi_w_use)
        phi_tn = 0.90 * fy_p * bw * t_g
        r_g = t_g / math.sqrt(12.0)
        fcr_g = _calc_fcr_compression(fy_p, mat.e, (0.65 * L_avg_m) / max(1e-5, r_g))
        phi_cn = 0.90 * fcr_g * bw * t_g
        rn_bm = 4.0 * l_w * min(1.0 * 0.60 * fy_p * t_g, phi_w_use * 0.60 * fu_p * t_g)
        checks = [
            CheckItem("جوش طولی مهاربند به ورق گاست (۴ خط)", "10-3-10 / 10-2-9-2", max(tu, cu), phi_w, "kN", f"4×L={l_w*1000:.0f}, aw={aw*1000:.0f}mm (φ={phi_w_use:.2f})"),
            CheckItem("تسلیم کششی مقطع وایتمور ۳۰°", "10-3-10", tu, phi_tn, "kN", f"bw={bw*1000:.0f}, tg={t_g*1000:.0f}mm"),
            CheckItem("کمانش فشاری ورق گاست (تورنتون K=0.65)", "10-3-10", cu, phi_cn, "kN", f"KL/r={0.65*L_avg_m/r_g:.1f}"),
            CheckItem("برش فلز پایه در خط جوش گاست", "10-2-9-4", max(tu, cu), rn_bm, "kN", f"4×L={l_w*1000:.0f}, tg={t_g*1000:.0f}mm"),
        ]
        res.gusset_thickness_mm = round(t_g * 1000.0, 1)
        res.weld_length_mm = round(l_w * 1000.0, 1)
        res.weld_aw_mm = round(aw * 1000.0, 1)
        res.whitmore_width_mm = round(bw * 1000.0, 1)
        res.hinge_clearance_2t_mm = round(2.0 * t_g * 1000.0, 1)
        res.checks = checks

    checks_d, max_dcr, all_ok, gov_name = _checks_to_dicts(res.checks)
    return {
        "module": "GUSSET_PLATE", "mode": mode, "viewer": "GUSSET",
        "capacity_design": cap_design,
        "title": f"ورق گاست مهاربند ({'ظرفیتی' if cap_design else 'نیروی مستقیم'}) — {br_nm} (L={L_br:.1f}m)",
        "summary_line": f"Tu={tu:.0f} / Cu={cu:.0f} kN | PL t={res.gusset_thickness_mm:.0f}mm | L_weld={res.weld_length_mm:.0f}mm (aw={res.weld_aw_mm:.0f}) | 2t={res.hinge_clearance_2t_mm:.0f}mm",
        "max_dcr": max_dcr, "is_ok": all_ok, "governing": gov_name,
        "checks": checks_d, "warnings": list(getattr(res, "notes", None) or []),
        "viewer_data": res.to_dict(),
    }


# ==============================================================================
# ۸. ماژول ۱۰: سقف مختلط (+ پیشنهاد Camber) و ستون CFT (ظرفیت + هیدرواستاتیک)
# ==============================================================================
def _run_composite_cft(d: Dict[str, Any]) -> Dict[str, Any]:
    from design.composite_floor import CompositeFloorParams, design_composite_beam, check_cft_column
    sub_kind = str(d.get("sub_kind", "COMPOSITE_BEAM") or "COMPOSITE_BEAM").upper()
    dp = _make_design_params(d)
    cp = CompositeFloorParams(
        slab_system=str(d.get("slab_system", "COMPOSITE_DECK") or "COMPOSITE_DECK").upper(),
        fc_mpa=float(d.get("fc_mpa", 25.0) or 25.0),
        slab_top_mm=float(d.get("slab_top_mm", 60.0) or 60.0),
        deck_hr_mm=float(d.get("deck_hr_mm", 75.0) or 75.0),
        deck_wr_mm=float(d.get("deck_wr_mm", 120.0) or 120.0),
        deck_pitch_mm=float(d.get("deck_pitch_mm", 305.0) or 305.0),
        stud_diam_mm=float(d.get("stud_diam_mm", 19.0) or 19.0),
        stud_height_mm=float(d.get("stud_height_mm", 115.0) or 115.0),
        super_dead_kn_m2=float(d.get("sdl_kn_m2", 2.0) or 2.0),
        live_kn_m2=float(d.get("live_kn_m2", 2.5) or 2.5),
        cft_fc_mpa=float(d.get("fc_mpa", 35.0) or 35.0),
        cft_pour_height_m=float(d.get("pour_height_m", 4.0) or 4.0),
    )

    if sub_kind == "CFT_COLUMN":
        mat = _make_material(str(d.get("steel_grade", "ST37") or "ST37"))
        c_nm = str(d.get("col_section", "CFT-60x60x2.5-C40") or "CFT-60x60x2.5-C40")
        if "CFT" not in c_nm.upper():
            c_nm = "CFT-" + c_nm
        sec_c = _make_section(c_nm, "BOX", float(d.get("col_d_mm", 600) or 600), float(d.get("col_bf_mm", 600) or 600), float(d.get("col_tf_mm", 25) or 25), float(d.get("col_tw_mm", 25) or 25), mat.name)
        col = ColumnData(
            name="MAN_CFT", label="CFT-1", story="MANUAL",
            point_i="P1", point_j="P2", coord_i=(0, 0, 0), coord_j=(0, 0, float(d.get("col_height_m", 4.0) or 4.0)),
            length_geom=float(d.get("col_height_m", 4.0) or 4.0), length_real=float(d.get("col_height_m", 4.0) or 4.0),
            section_name=c_nm, section=sec_c, material=mat,
        )
        res = check_cft_column(col, dp, cp)
        if res is None:
            raise ValueError("پارامترهای ستون CFT نامعتبر است.")
        checks_d, max_dcr, all_ok, gov_name = _checks_to_dicts(res.checks)
        return {
            "module": "COMPOSITE_CFT", "mode": "CHECK", "viewer": "CFT_COL",
            "title": f"کنترل ستون CFT — {c_nm} (H_pour={cp.cft_pour_height_m:.1f}m)",
            "summary_line": f"φPn = {res.phi_pn_kN:,.0f} kN | فشار بتن‌ریزی: σ={res.sigma_max_mpa:.1f}/{res.sigma_allow_mpa:.0f} MPa | H_max={res.max_safe_pour_height_m:.1f}m",
            "max_dcr": max_dcr, "is_ok": res.is_ok, "governing": gov_name,
            "checks": checks_d, "warnings": list(res.warnings or []),
            "viewer_data": res.to_dict(),
        }
    else:
        mat = _make_material(str(d.get("steel_grade", "ST37") or "ST37"))
        b_nm = str(d.get("beam_section", "IPE240") or "IPE240")
        L_m = max(1.5, float(d.get("span_m", 6.0) or 6.0))
        trib_m = max(0.8, float(d.get("trib_width_m", 2.5) or 2.5))
        sec_b = _make_section(b_nm, "I", float(d.get("beam_d_mm", 240) or 240), float(d.get("beam_bf_mm", 120) or 120), float(d.get("beam_tf_mm", 9.8) or 9.8), float(d.get("beam_tw_mm", 6.2) or 6.2), mat.name)
        bm = BeamData(
            name="MAN_CB", label="B-COMP", story="MANUAL",
            point_i="P1", point_j="P2", coord_i=(0.0, 0.0, 0.0), coord_j=(L_m, 0.0, 0.0),
            length_geom=L_m, length_real=L_m, direction="X",
            section_name=b_nm, section=sec_b, material=mat, pin_status="Pinned-Pinned",
        )
        bm_n1 = BeamData(name="N1", label="N1", story="MANUAL", point_i="A1", point_j="A2", coord_i=(0, trib_m, 0), coord_j=(L_m, trib_m, 0), length_geom=L_m, length_real=L_m, direction="X", section_name=b_nm, section=sec_b, material=mat)
        bm_n2 = BeamData(name="N2", label="N2", story="MANUAL", point_i="B1", point_j="B2", coord_i=(0, -trib_m, 0), coord_j=(L_m, -trib_m, 0), length_geom=L_m, length_real=L_m, direction="X", section_name=b_nm, section=sec_b, material=mat)
        snap_m = StructuralModelSnapshot(model_filename="Standalone")
        snap_m.beams = {"MAN_CB": bm, "N1": bm_n1, "N2": bm_n2}
        res = design_composite_beam(bm, [bm, bm_n1, bm_n2], snap_m, dp, cp)
        if res is None:
            raise ValueError("طراحی تیر مختلط با مشخصات واردشده ممکن نشد.")
        warns = list(res.warnings or [])
        if float(getattr(res, "dcr_deflection", 0.0) or 0.0) > 1.0 or float(getattr(res, "dcr_const", 0.0) or 0.0) > 1.0:
            defl_dead = max(10.0, float(getattr(res, "deflection_tot_mm", 20.0) or 20.0) - float(getattr(res, "deflection_live_mm", 0.0) or 0.0))
            camber_mm = round(max(10.0, min(50.0, 0.80 * defl_dead)) / 5.0) * 5.0
            warns.append(f"پیشنهاد اجرایی: اعمال خیز منفی کارخانه‌ای (Camber) به میزان {camber_mm:.0f}mm یا ارتقای یک سایز مقطع تیر برای پاس شدن خیز سرویس.")
        checks_d, max_dcr, all_ok, gov_name = _checks_to_dicts(res.checks)
        return {
            "module": "COMPOSITE_CFT", "mode": "DESIGN", "viewer": "COMP_BEAM",
            "title": f"تیر مختلط سقف — {b_nm} (دهانه {L_m:.1f}m | عرض بارگیر {trib_m:.1f}m)",
            "summary_line": f"برشگیر: {res.n_total_beam}×{res.connector_label} @{res.spacing_mm:.0f}mm | +Mu/φMn = {res.mu_pos_kNm:.1f}/{res.phi_mn_pos_kNm:.1f} | Max D/C = {max_dcr:.3f}",
            "max_dcr": max_dcr, "is_ok": res.is_ok, "governing": gov_name,
            "checks": checks_d, "warnings": warns,
            "viewer_data": {"beam": res.to_dict(), "params": asdict(cp)},
        }


# ==============================================================================
# ۹. درگاه واحد اجرا و خروجی دفترچه Word تک‌صفحه‌ای (مناسب گزارش مهندس ناظر)
# ==============================================================================
def run_standalone_calculation(module: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    m = str(module or "RIGID_MOMENT").strip().upper()
    dispatch = {
        "RIGID_MOMENT": _run_rigid_moment,
        "SIMPLE_WELDED": _run_simple_welded,
        "SIMPLE_BOLTED": _run_simple_bolted,
        "CONTINUOUS_BEAM": _run_continuous_beam,
        "BASE_PLATE": _run_base_plate,
        "COLUMN_SPLICE": _run_column_splice,
        "PANEL_ZONE": _run_panel_zone,
        "SCWB": _run_scwb,
        "GUSSET_PLATE": _run_gusset_plate,
        "COMPOSITE_CFT": _run_composite_cft,
    }
    fn = dispatch.get(m)
    if fn is None:
        raise ValueError(f"ماژول ناشناخته در استودیوی تکی: {m}")
    return fn(payload or {})


def export_standalone_word_docx(result: Dict[str, Any], filepath: str | Path, project_name: str = "SteelConnPro") -> Path:
    """تولید گزارش کنترل/طراحی تکی Word (فرمت مرتب فارسی RTL برای پیوست دفترچه یا گزارش ناظر)."""
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    out_p = Path(filepath)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    doc = Document()

    def _rtl(par) -> None:
        pPr = par._p.get_or_add_pPr()
        bidi = OxmlElement("w:bidi")
        bidi.set(qn("w:val"), "1")
        pPr.append(bidi)
        par.alignment = WD_ALIGN_PARAGRAPH.RIGHT

    h = doc.add_heading("گزارش طراحی و کنترل تکی (LRFD — مبحث دهم ۱۴۰۱)", level=1)
    _rtl(h)
    p1 = doc.add_paragraph(f"پروژه: {project_name} | ماژول: {result.get('title', '')} | حالت: {'کنترل دستی ناظر (CHECK)' if result.get('mode') == 'CHECK' else 'طراحی خودکار (DESIGN)'}")
    _rtl(p1)
    verdict = "✔ قبول آیین‌نامه‌ای (OK)" if result.get("is_ok") else "✖ رد — نیازمند اصلاح (NG)"
    p2 = doc.add_paragraph(f"نتیجه نهایی: {verdict} | حداکثر نسبت تنش Max D/C = {result.get('max_dcr', 0)} | کنترل حاکم: {result.get('governing', '-')}")
    _rtl(p2)
    p3 = doc.add_paragraph(f"خلاصه مشخصات: {result.get('summary_line', '')}")
    _rtl(p3)

    checks = result.get("checks") or []
    if checks:
        tbl = doc.add_table(rows=1, cols=7)
        tbl.style = "Table Grid"
        hdrs = ["کنترل آیین‌نامه‌ای", "مرجع", "تقاضا", "ظرفیت", "واحد", "D/C", "وضعیت"]
        for i, ht in enumerate(hdrs):
            tbl.rows[0].cells[i].text = ht
        for c in checks:
            row = tbl.add_row().cells
            row[0].text = str(c.get("name", ""))
            row[1].text = str(c.get("code_ref", c.get("clause", "-")))
            row[2].text = f"{float(c.get('demand', 0)):.2f}"
            row[3].text = f"{float(c.get('capacity', 0)):.2f}"
            row[4].text = str(c.get("unit", ""))
            row[5].text = f"{float(c.get('dcr', 0)):.3f}"
            row[6].text = "OK" if c.get("is_ok") else "NG"

    warns = result.get("warnings") or []
    if warns:
        pw = doc.add_paragraph("توضیحات و هشدارهای مهندسی:")
        _rtl(pw)
        for w in warns:
            pi = doc.add_paragraph(f"• {w}")
            _rtl(pi)

    doc.save(out_p)
    return out_p
