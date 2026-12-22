# -*- coding: utf-8 -*-
"""
design/standalone_studio.py
موتور جامع «طراحی و کنترل تکی بدون ETABS (Standalone Design & Check Studio)» — LRFD مبحث دهم ۱۴۰۱:
  پشتیبانی کامل از دو حالت و سوییچ طراحی ظرفیتی:
    • DESIGN (طراحی خودکار): تعیین اقتصادی‌ترین ورق، پیچ و جوش طبق مبحث دهم
    • CHECK  (حالت مهندس ناظر / کنترل نقشه): دریافت ابعاد دقیق موجود در نقشه/اکسل مشاور و کنترل تمام حالات حدی با D/C
    • capacity_design (تیک طراحی ظرفیتی لرزه‌ای): سوییچ دقیق بین طراحی ظرفیتی (Mpr / ۵۰٪ جان / Ry·Fy·Ag) و نیروهای مستقیم (Mu, Vu, Ru, Tu, Cu)
  شامل هر ۱۰ ماژول اصلی سازه فولادی:
    1. RIGID_MOMENT    : WFP / BFP / RBS / TREE_SPLICE
    2. SIMPLE_WELDED   : SIMPLE_2L / SIMPLE_1L / SIMPLE_TEE / SIMPLE_SKEW_TEE / SIMPLE_SEAT / SIMPLE_STIFF_SEAT
    3. SIMPLE_BOLTED   : Shear Tab / 2L-WB / 2L-ALL / 1L / Tee / EndPlate / Seat / StiffSeat / DblPlate
    4. CONTINUOUS_BEAM : تیر روی تیر پیوسته (Alt 1 / Alt 2)
    5. BASE_PLATE      : کف‌ستون دوطرفه/یک‌طرفه/مفصلی + لچکی + کلید برشی + CFT
    6. COLUMN_SPLICE   : CJP مستقیم / پوششی جوشی / پوششی پیچی + کله‌قندی ۱:۶
    7. PANEL_ZONE      : چشمه اتصال ستون + ورق پیوستگی و مضاعف
    8. SCWB            : ضابطه ستون قوی – تیر ضعیف (ΣM*pc / ΣM*pb)
    9. GUSSET_PLATE    : ورق گاست مهاربند (وایتمور ۳۰° + تورنتون + خط مفصل 2t)
   10. COMPOSITE_CFT   : تیر مختلط (عرشه/دال + گل‌میخ + پیشنهاد Camber) و ستون CFT (ظرفیت + هیدرواستاتیک)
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
    calc_fillet_weld_strength_per_m,
    compute_beam_seismic_demands,
    get_plate_fy_fu,
    get_weld_fue,
)


# ==============================================================================
# ۱. کاتالوگ مقاطع استاندارد و سازنده SectionGeometry مصنوعی (بدون ETABS)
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

_STD_PLATE_MM = [6.0, 8.0, 10.0, 12.0, 15.0, 16.0, 18.0, 20.0, 22.0, 25.0, 30.0, 35.0, 40.0, 45.0, 50.0]


def _pick_std_plate_mm(t_req_mm: float, min_mm: float = 8.0) -> float:
    req = max(min_mm, float(t_req_mm))
    for t in _STD_PLATE_MM:
        if t >= req - 1e-6:
            return t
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
    g = str(steel_grade or "ST37").upper()
    if "52" in g or "355" in g or "340" in g:
        return MaterialProps(
            name="ST52", fy=355_000.0, fu=510_000.0,
            efy=355_000.0 * 1.10, efu=510_000.0 * 1.10,
            e=200_000_000.0, source="DEFAULT",
        )
    return MaterialProps(
        name="ST37", fy=240_000.0, fu=370_000.0,
        efy=240_000.0 * 1.15, efu=370_000.0 * 1.20,
        e=200_000_000.0, source="DEFAULT",
    )


def _make_section(name: str, family: str, d_mm: float, bf_mm: float, tf_mm: float, tw_mm: float, mat_name: str = "ST37") -> SectionGeometry:
    d = max(0.08, float(d_mm) / 1000.0)
    bf = max(0.05, float(bf_mm) / 1000.0)
    tf = max(0.004, float(tf_mm) / 1000.0)
    tw = max(0.004, float(tw_mm) / 1000.0)
    fam = str(family or "I").upper()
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
        d=d, bf=bf, tf=tf, tw=tw, bf_bot=bf, tf_bot=tf,
        area=area, as2=as2, as3=as3,
        i33=i33, i22=i22, s33=i33 / (d / 2.0), s22=i22 / (bf / 2.0),
        z33=z33, z22=z22, r33=r33, r22=r22, source="MANUAL",
    )


def _make_design_params(d: Dict[str, Any]) -> DesignParameters:
    dp = DesignParameters()
    st_pl = str(d.get("plate_steel", d.get("steel_grade", "ST37")) or "ST37").upper()
    if "52" in st_pl or "355" in st_pl:
        dp.plate_steel_grade = "ST52"
        dp.plate_fy_mpa = 355.0
        dp.plate_fu_mpa = 510.0
    else:
        dp.plate_steel_grade = "ST37"
        dp.plate_fy_mpa = 240.0
        dp.plate_fu_mpa = 370.0
    st_bm = str(d.get("steel_grade", "ST37") or "ST37").upper()
    if "52" in st_bm or "355" in st_bm:
        dp.beam_fy_mpa = 355.0
        dp.beam_fu_mpa = 510.0
    else:
        dp.beam_fy_mpa = 240.0
        dp.beam_fu_mpa = 370.0
    dp.electrode = str(d.get("electrode", "E70") or "E70").upper()
    dp.bolt_grade = str(d.get("bolt_grade", "10.9") or "10.9").upper()
    dp.ductility = str(d.get("ductility", "SMF") or "SMF").upper()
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
    dcr_vals = [float(c.dcr) for c in checks if c.capacity > 1e-9]
    max_dcr = round(max(dcr_vals), 3) if dcr_vals else 0.0
    all_ok = bool(checks) and all(c.is_ok for c in checks)
    gov_name = "-"
    if checks:
        worst = max(checks, key=lambda c: (0 if c.is_ok else 100.0) + float(c.dcr))
        gov_name = worst.name
    return out, max_dcr, all_ok, gov_name


# ==============================================================================
# ۲. ماژول ۱: اتصالات گیردار لرزه‌ای (WFP / BFP / RBS / TREE_SPLICE)
#    پشتیبانی کامل از: DESIGN / CHECK + سوییچ طراحی ظرفیتی لرزه‌ای (capacity_design)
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
) -> None:
    """طراحی خودکار مستقیم اتصال صلب تحت نیروهای تحلیلی کاربر (وقتی تیک طراحی ظرفیتی خاموش است)."""
    fy_p, fu_p = get_plate_fy_fu(dp)       # kN/m^2
    fue = get_weld_fue(dp)                 # kN/m^2
    fy_b, fu_b = mat_b.fy, mat_b.fu
    d_m, bf_m, tf_m, tw_m = sec_b.d, sec_b.bf, sec_b.tf, sec_b.tw
    checks: List[CheckItem] = []
    warns: List[str] = ["حالت طراحی با نیروی مستقیم فعال است (تیک طراحی ظرفیتی لرزه‌ای خاموش — جهت قاب‌های لرزه‌ای IMF/SMF توصیه می‌شود تیک ظرفیتی روشن باشد)."]

    if conn_type == "WFP":
        b1 = max(0.06, round((bf_m - 0.04) * 1000.0 / 5.0) * 5.0 / 1000.0)
        b2 = max(b1, round((bf_m - 0.01) * 1000.0 / 5.0) * 5.0 / 1000.0)
        b3 = round((bf_m + 0.04) * 1000.0 / 5.0) * 5.0 / 1000.0
        Tu_est = Mu_kNm / max(0.06, d_m + 0.016)
        t_top_req = max(Tu_est / max(1e-6, 0.90 * fy_p * b1), Tu_est / max(1e-6, 0.75 * fu_p * b1))
        t_bot_req = max(Tu_est / max(1e-6, 0.90 * fy_p * b3), Tu_est / max(1e-6, 0.75 * fu_p * b3))
        t_top = _pick_std_plate_mm(t_top_req * 1000.0, min_mm=8.0) / 1000.0
        t_bot = _pick_std_plate_mm(t_bot_req * 1000.0, min_mm=8.0) / 1000.0
        Tu = Mu_kNm / max(0.06, d_m + 0.5 * (t_top + t_bot))

        aw_min_t, aw_max_t = get_fillet_weld_limits_m(min(t_top, tf_m), max(t_top, tf_m))
        aw_min_b, aw_max_b = get_fillet_weld_limits_m(min(t_bot, tf_m), max(t_bot, tf_m))
        aw_t = max(aw_min_t, min(aw_max_t, max(0.006, round((t_top * 1000.0 * 0.65)) / 1000.0)))
        aw_b = max(aw_min_b, min(aw_max_b, max(0.006, round((t_bot * 1000.0 * 0.65)) / 1000.0)))
        cap_wt = calc_fillet_weld_strength_per_m(aw_t, fue, phi=0.75)
        cap_wb = calc_fillet_weld_strength_per_m(aw_b, fue, phi=0.75)
        Lw_req_t = Tu / max(1e-6, cap_wt)
        Lw_req_b = Tu / max(1e-6, cap_wb)
        L_pl = _ceil_step(max(150.0, (max(0.06, (Lw_req_t - b1) / 2.0) + 0.04) * 1000.0, (Lw_req_b / 2.0 + 0.04) * 1000.0), 10.0) / 1000.0
        lp_top = max(0.05, L_pl - 0.04)
        Lw_top = 2.0 * lp_top + b1
        Lw_bot = 2.0 * max(0.05, L_pl - 0.04)

        checks.extend([
            CheckItem("تسلیم کششی ورق بال فوقانی (نیروی مستقیم)", "10-2-9-4", Tu, 0.90 * fy_p * b1 * t_top, "kN", f"PL t={t_top*1000:.0f}, b1={b1*1000:.0f}mm"),
            CheckItem("گسیختگی کششی ورق بال فوقانی", "10-2-9-4", Tu, 0.75 * fu_p * b1 * t_top, "kN", "0.75·Fu·Ag"),
            CheckItem("تسلیم کششی ورق بال تحتانی", "10-2-9-4", Tu, 0.90 * fy_p * b3 * t_bot, "kN", f"PL t={t_bot*1000:.0f}, b3={b3*1000:.0f}mm"),
            CheckItem("جوش گوشه ورق بال فوقانی", "10-2-9-2", Tu, Lw_top * cap_wt, "kN", f"aw={aw_t*1000:.0f}mm, Lw={Lw_top*1000:.0f}mm"),
            CheckItem("جوش گوشه ورق بال تحتانی", "10-2-9-2", Tu, Lw_bot * cap_wb, "kN", f"aw={aw_b*1000:.0f}mm, Lw={Lw_bot*1000:.0f}mm"),
            CheckItem("برش جان تیر تحت نیروی مستقیم Vu", "10-2-7", Vu_kN, 1.0 * 0.60 * fy_b * d_m * tw_m, "kN", f"Vu={Vu_kN:.1f} kN"),
        ])
        res.sh_m = L_pl
        res.demands.update({"Mf_kNm": round(Mu_kNm, 2), "Vf_kN": round(Vu_kN, 2), "Tu_flange_kN": round(Tu, 2), "demand_mode": "DIRECT"})
        res.geometry["sh_mm"] = round(L_pl * 1000.0, 1)
        res.flange_connection["plate_top"].update({
            "t_mm": round(t_top * 1000.0, 1), "b1_mm": round(b1 * 1000.0, 1),
            "b2_mm": round(b2 * 1000.0, 1), "L_final_mm": round(L_pl * 1000.0, 1),
            "lp_mm": round(min(L_pl * 0.35, 0.12) * 1000.0, 1), "weld_aw_mm": round(aw_t * 1000.0, 1),
        })
        res.flange_connection["plate_bottom"].update({
            "t_mm": round(t_bot * 1000.0, 1), "b3_mm": round(b3 * 1000.0, 1),
            "L_final_mm": round(L_pl * 1000.0, 1), "weld_aw_mm": round(aw_b * 1000.0, 1),
        })
        res.checks = checks
        res.warnings = warns

    elif conn_type == "BFP":
        b_grd = BOLT_GRADES.get(dp.bolt_grade, BOLT_GRADES["10.9"])
        fnv = b_grd["fnv_n_mpa"] * 1000.0  # kN/m^2
        b_pl = round(bf_m * 1000.0 / 5.0) * 5.0 / 1000.0
        Tu_est = Mu_kNm / max(0.06, d_m + 0.02)
        chosen = None
        for b_sz in BOLT_ORDER:
            bc = BOLT_CATALOG[b_sz]
            db_m = bc["d_mm"] / 1000.0
            dh_m = (bc["hole_std_mm"] + 2.0) / 1000.0
            if b_pl - 2.0 * dh_m < 0.04:
                continue
            rn_1 = 0.75 * fnv * 0.25 * math.pi * (db_m ** 2)
            n_req = max(4, int(math.ceil(Tu_est / max(1e-6, rn_1))))
            if n_req % 2 != 0:
                n_req += 1
            if n_req <= 12:
                chosen = (b_sz, db_m, dh_m, n_req, rn_1)
                break
        if chosen is None:
            bc = BOLT_CATALOG["M30"]
            db_m, dh_m = bc["d_mm"] / 1000.0, (bc["hole_std_mm"] + 2.0) / 1000.0
            rn_1 = 0.75 * fnv * 0.25 * math.pi * (db_m ** 2)
            n_req = max(4, int(math.ceil(Tu_est / max(1e-6, rn_1))))
            if n_req % 2 != 0:
                n_req += 1
            chosen = ("M30", db_m, dh_m, n_req, rn_1)
        b_sz, db_m, dh_m, n_bolts, rn_1 = chosen
        n_rows = n_bolts // 2
        s_rows = _ceil_step(3.0 * db_m * 1000.0, 5.0) / 1000.0
        le_m = _ceil_step(1.75 * db_m * 1000.0, 5.0) / 1000.0
        L_pl = _ceil_step((0.055 + (n_rows - 1) * s_rows + le_m) * 1000.0, 10.0) / 1000.0
        t_req = max(
            Tu_est / max(1e-6, 0.90 * fy_p * b_pl),
            Tu_est / max(1e-6, 0.75 * fu_p * max(1e-4, b_pl - 2.0 * dh_m)),
            Tu_est / max(1e-6, 0.75 * n_bolts * 2.4 * db_m * fu_p),
        )
        t_pl = _pick_std_plate_mm(t_req * 1000.0, min_mm=10.0) / 1000.0
        Tu = Mu_kNm / max(0.06, d_m + t_pl)
        an_pl = max(1e-5, (b_pl - 2.0 * dh_m) * t_pl)
        an_bm = max(1e-5, (bf_m - 2.0 * dh_m) * tf_m)
        t_min_brg = min(t_pl, tf_m)
        fu_min_brg = fu_p if t_pl <= tf_m else fu_b

        checks.extend([
            CheckItem(f"برش پیچ‌های بال ({n_bolts}×{b_sz}-{dp.bolt_grade})", "10-2-9-3", Tu, n_bolts * rn_1, "kN", f"n={n_bolts}, φrn={rn_1:.1f} kN"),
            CheckItem("تسلیم کششی ورق بال (BFP)", "10-2-4-2", Tu, 0.90 * fy_p * b_pl * t_pl, "kN", f"PL {b_pl*1000:.0f}×{t_pl*1000:.0f}mm"),
            CheckItem("گسیختگی مقطع خالص ورق بال (BFP)", "10-2-4-2", Tu, 0.75 * fu_p * an_pl, "kN", f"An={an_pl*1e6:.0f} mm²"),
            CheckItem("گسیختگی مقطع خالص بال تیر", "10-2-4-2", Tu, 0.75 * fu_b * an_bm, "kN", f"tf={tf_m*1000:.1f}mm"),
            CheckItem("مقاومت اتکایی پیچ‌ها", "10-2-9-3-10", Tu, 0.75 * n_bolts * 2.4 * db_m * t_min_brg * fu_min_brg, "kN", f"t_min={t_min_brg*1000:.1f}mm"),
            CheckItem("برش جان تیر تحت نیروی مستقیم Vu", "10-2-7", Vu_kN, 1.0 * 0.60 * fy_b * d_m * tw_m, "kN", f"Vu={Vu_kN:.1f} kN"),
        ])
        res.sh_m = L_pl
        res.demands.update({"Mf_kNm": round(Mu_kNm, 2), "Vf_kN": round(Vu_kN, 2), "Tu_flange_kN": round(Tu, 2), "demand_mode": "DIRECT"})
        res.flange_connection.update({
            "plate_thickness_mm": round(t_pl * 1000.0, 1),
            "plate_length_mm": round(L_pl * 1000.0, 1),
            "plate_width_mm": round(b_pl * 1000.0, 1),
            "top_plate_width_beam_mm": round(b_pl * 1000.0, 1),
            "bottom_plate_width_mm": round(b_pl * 1000.0, 1),
            "bolt_type": b_sz,
            "bolt_grade": dp.bolt_grade,
            "total_bolt_count": n_bolts,
            "bolt_rows": n_rows,
            "sh_mm": round(L_pl * 1000.0, 1),
        })
        res.checks = checks
        res.warnings = warns

    elif conn_type == "RBS":
        a_m = round(0.60 * bf_m * 1000.0 / 5.0) * 5.0 / 1000.0
        b_m = round(0.75 * d_m * 1000.0 / 5.0) * 5.0 / 1000.0
        sh = a_m + 0.5 * b_m
        # لنگر واقعی در مرکز مقطع کاهش‌یافته RBS (کسر اثر برش و بار ثقلی از بر ستون تا فاصله sh)
        mu_at_rbs = max(0.35 * Mu_kNm, Mu_kNm - Vu_kN * sh + 0.5 * qu_kN_m * (sh ** 2))
        # انتخاب بهینه عمق برش c در بازه مجاز آیین‌نامه (0.10bf .. 0.25bf) برای پاس شدن Mu@RBS
        c_min_mm = math.ceil(0.10 * bf_m * 1000.0 / 5.0) * 5.0
        c_max_mm = math.floor(0.25 * bf_m * 1000.0 / 5.0) * 5.0
        c_best = max(c_min_mm, min(c_max_mm, round(0.20 * bf_m * 1000.0 / 5.0) * 5.0))
        # اگر c=0.20bf کافی بود همان را نگه دار؛ وگرنه به سمت c_min (برش ملایم‌تر) کاهش بده تا پاس شود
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
        checks.extend([
            CheckItem("ظرفیت خمشی مقطع کاهش‌یافته RBS (در فاصله sh)", "10-2-6 / 10-3-7-2", mu_at_rbs, phi_mn_rbs, "kN·m", f"Mu@RBS=Mu-Vu·sh+0.5qu·sh² | c={c_m*1000:.0f}mm, Z_RBS={z_rbs*1e6:.0f} cm³"),
            CheckItem("ظرفیت خمشی مقطع کامل تیر در بر ستون", "10-2-6", Mu_kNm, phi_mn_full, "kN·m", f"Z={sec_b.z33*1e6:.0f} cm³"),
            CheckItem("برش جان تیر تحت نیروی مستقیم Vu", "10-2-7", Vu_kN, 1.0 * 0.60 * fy_b * d_m * tw_m, "kN", f"Vu={Vu_kN:.1f} kN"),
        ])
        # حفظ کنترل‌های اتصال جان (پیچ/ورق/جوش/سوراخ دسترسی) با به‌روزرسانی تقاضای برشی به Vu مستقیم
        vf_orig = max(1e-6, float(res.demands.get("Vf_kN", Vu_kN) or Vu_kN))
        scale_v = Vu_kN / vf_orig
        for c_old in list(res.checks or []):
            nm_old = str(getattr(c_old, "name", "") or "")
            if any(k in nm_old for k in ("جان", "پیچ", "جوش ورق", "سوراخ دسترسی")):
                if "جان تیر" in nm_old and "لهیدگی" not in nm_old:
                    continue
                is_geom = ("سوراخ دسترسی" in nm_old)
                new_dem = c_old.demand if is_geom else round(float(c_old.demand) * scale_v, 2)
                checks.append(CheckItem(c_old.name, c_old.clause, new_dem, c_old.capacity, c_old.unit, c_old.formula))
        res.sh_m = sh
        res.demands.update({"Mf_kNm": round(Mu_kNm, 2), "Vf_kN": round(Vu_kN, 2), "Mu_RBS_kNm": round(mu_at_rbs, 2), "demand_mode": "DIRECT"})
        res.geometry.update({"a_mm": round(a_m * 1000.0, 1), "b_mm": round(b_m * 1000.0, 1), "c_mm": round(c_m * 1000.0, 1), "R_mm": round(R_m * 1000.0, 1), "sh_mm": round(sh * 1000.0, 1)})
        res.flange_connection.update({"cut_a_mm": round(a_m * 1000.0, 1), "cut_b_mm": round(b_m * 1000.0, 1), "cut_c_mm": round(c_m * 1000.0, 1), "cut_R_mm": round(R_m * 1000.0, 1)})
        res.checks = checks
        res.warnings = warns

    elif conn_type == "TREE_SPLICE":
        stub_m = float(res.flange_connection.get("stub_length_mm", 1000.0) or 1000.0) / 1000.0
        b_fl = round(bf_m * 1000.0 / 5.0) * 5.0 / 1000.0
        Tu_est = Mu_kNm / max(0.06, d_m + 0.016)
        t_req = max(Tu_est / max(1e-6, 0.90 * fy_p * b_fl), Tu_est / max(1e-6, 0.75 * fu_p * b_fl))
        t_fl = _pick_std_plate_mm(t_req * 1000.0, min_mm=8.0) / 1000.0
        Tu = Mu_kNm / max(0.06, d_m + t_fl)
        aw_min, aw_max = get_fillet_weld_limits_m(min(t_fl, tf_m), max(t_fl, tf_m))
        aw_fl = max(aw_min, min(aw_max, max(0.006, round(t_fl * 1000.0 * 0.65) / 1000.0)))
        cap_w = calc_fillet_weld_strength_per_m(aw_fl, fue, phi=0.75)
        L_half = _ceil_step(max(120.0, (Tu / max(1e-6, 2.0 * cap_w) + 0.02) * 1000.0), 10.0) / 1000.0
        L_fl = 2.0 * L_half
        checks.extend([
            CheckItem("تسلیم کششی ورق وصله بال (درختی — نیروی مستقیم)", "10-2-9-5", Tu, 0.90 * fy_p * b_fl * t_fl, "kN", f"PL {b_fl*1000:.0f}×{t_fl*1000:.0f} L={L_fl*1000:.0f}mm"),
            CheckItem("گسیختگی کششی ورق وصله بال", "10-2-9-5", Tu, 0.75 * fu_p * b_fl * t_fl, "kN", "0.75·Fu·Ag"),
            CheckItem("جوش گوشه هر سمت ورق وصله بال", "10-2-9-2", Tu, (2.0 * max(0.06, L_half - 0.015)) * cap_w, "kN", f"aw={aw_fl*1000:.0f}mm"),
            CheckItem("برش جان تیر در محل وصله", "10-2-7", Vu_kN, 1.0 * 0.60 * fy_b * d_m * tw_m, "kN", f"Vu={Vu_kN:.1f} kN"),
        ])
        res.demands.update({"Mf_splice_kNm": round(Mu_kNm, 2), "Vf_splice_kN": round(Vu_kN, 2), "demand_mode": "DIRECT"})
        res.flange_connection.update({
            "stub_length_mm": round(stub_m * 1000.0, 1),
            "stub_length_cm": round(stub_m * 100.0, 1),
            "tp_top_mm": round(t_fl * 1000.0, 1),
            "tp_bottom_mm": round(t_fl * 1000.0, 1),
            "width_top_mm": round(b_fl * 1000.0, 1),
            "plate_total_length_mm": round(L_fl * 1000.0, 1),
            "weld_aw_mm": round(aw_fl * 1000.0, 1),
        })
        res.checks = checks
        res.warnings = warns


def _run_rigid_moment(d: Dict[str, Any]) -> Dict[str, Any]:
    from design.wfp import design_wfp
    from design.bfp import design_bfp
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
    qu_kN_m = max(0.0, float(d.get("qu_kN_m", 35.0) or 35.0))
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

    # اگر حالت DESIGN و تیک طراحی ظرفیتی خاموش باشد -> طراحی مستقیم تحت (Mu, Vu)
    if mode == "DESIGN" and use_direct:
        _apply_direct_rigid_design(conn_type, res, sec_b, mat_b, dp, direct_Mu, direct_Vu, qu_kN_m)

    # حالت CHECK (مهندس ناظر)
    if mode == "CHECK":
        fy_p, fu_p = get_plate_fy_fu(dp)       # kN/m^2
        fue = get_weld_fue(dp)                 # kN/m^2
        fy_b, fu_b = mat_b.fy, mat_b.fu
        d_m, bf_m, tf_m, tw_m = sec_b.d, sec_b.bf, sec_b.tf, sec_b.tw
        checks: List[CheckItem] = []
        warns: List[str] = []
        if use_direct:
            warns.append(f"کنترل ناظر بر اساس نیروهای مستقیم واردشده (Mu={direct_Mu:.1f} kN·m, Vu={direct_Vu:.1f} kN) انجام شد.")

        if conn_type == "WFP":
            pt0 = res.flange_connection["plate_top"]
            pb0 = res.flange_connection["plate_bottom"]
            t_top = max(6.0, float(d.get("chk_t_top_mm", pt0["t_mm"]) or 15.0)) / 1000.0
            b1 = max(50.0, float(d.get("chk_b1_mm", pt0["b1_mm"]) or 130.0)) / 1000.0
            b2 = max(b1, float(d.get("chk_b2_mm", pt0["b2_mm"]) or 160.0)) / 1000.0
            L_pl = max(120.0, float(d.get("chk_L_pl_mm", pt0["L_final_mm"]) or 300.0)) / 1000.0
            aw_t = max(4.0, float(d.get("chk_aw_top_mm", pt0["weld_aw_mm"]) or 8.0)) / 1000.0
            t_bot = max(6.0, float(d.get("chk_t_bot_mm", pb0["t_mm"]) or 15.0)) / 1000.0
            b3 = max(bf_m * 1000.0 + 20.0, float(d.get("chk_b3_mm", pb0["b3_mm"]) or (b_bf + 40.0))) / 1000.0
            aw_b = max(4.0, float(d.get("chk_aw_bot_mm", pb0["weld_aw_mm"]) or 8.0)) / 1000.0

            sh = L_pl
            dem = compute_beam_seismic_demands(bm, dp, sh_m=sh, ductility=duc)
            Mf = direct_Mu if use_direct else dem.mf
            Vf = direct_Vu if use_direct else dem.vf
            Tu = Mf / max(0.05, d_m + 0.5 * (t_top + t_bot))

            checks.append(CheckItem("تسلیم کششی ورق بال فوقانی (WFP)", "10-3-7-4 / 10-2-9-4", Tu, 0.90 * fy_p * b1 * t_top, "kN", f"PL t={t_top*1000:.0f}, b1={b1*1000:.0f}mm"))
            checks.append(CheckItem("تسلیم کششی ورق بال تحتانی (WFP)", "10-3-7-4 / 10-2-9-4", Tu, 0.90 * fy_p * b3 * t_bot, "kN", f"PL t={t_bot*1000:.0f}, b3={b3*1000:.0f}mm"))
            checks.append(CheckItem("گسیختگی کششی ورق بال فوقانی", "10-2-9-4", Tu, 0.75 * fu_p * b1 * t_top, "kN", "0.75·Fu·Ag"))
            lp_top = max(0.06, L_pl - 0.04)
            Lw_top = 2.0 * lp_top + b1
            checks.append(CheckItem("ظرفیت جوش گوشه ورق بال فوقانی", "10-2-9-2", Tu, Lw_top * calc_fillet_weld_strength_per_m(aw_t, fue, phi=0.75), "kN", f"aw={aw_t*1000:.0f}mm, Lw={Lw_top*1000:.0f}mm ({dp.electrode})"))
            Lw_bot = 2.0 * max(0.06, L_pl - 0.04)
            checks.append(CheckItem("ظرفیت جوش گوشه ورق بال تحتانی", "10-2-9-2", Tu, Lw_bot * calc_fillet_weld_strength_per_m(aw_b, fue, phi=0.75), "kN", f"aw={aw_b*1000:.0f}mm, Lw={Lw_bot*1000:.0f}mm ({dp.electrode})"))
            aw_min, aw_max = get_fillet_weld_limits_m(min(t_top, tf_m), max(t_top, tf_m))
            ok_aw = (aw_min - 1e-4) <= aw_t <= (aw_max + 1e-4)
            checks.append(CheckItem("حدود بعد جوش گوشه (aw_min..aw_max)", "جدول ۱۰-۲-۹-۳", aw_t * 1000.0, aw_max * 1000.0, "mm", f"مجاز: {aw_min*1000:.0f} تا {aw_max*1000:.0f} mm", passed=ok_aw))
            checks.append(CheckItem("مقاومت برشی جان تیر در بر ستون", "10-2-7", Vf, 1.0 * 0.6 * fy_b * d_m * tw_m, "kN", f"Vf={Vf:.1f} kN"))

            res.sh_m = sh
            res.demands.update({"Mf_kNm": round(Mf, 2), "Vf_kN": round(Vf, 2), "Tu_flange_kN": round(Tu, 2)})
            res.geometry["sh_mm"] = round(sh * 1000.0, 1)
            res.flange_connection["plate_top"].update({
                "t_mm": round(t_top * 1000.0, 1), "b1_mm": round(b1 * 1000.0, 1),
                "b2_mm": round(b2 * 1000.0, 1), "L_final_mm": round(L_pl * 1000.0, 1),
                "weld_aw_mm": round(aw_t * 1000.0, 1),
            })
            res.flange_connection["plate_bottom"].update({
                "t_mm": round(t_bot * 1000.0, 1), "b3_mm": round(b3 * 1000.0, 1),
                "L_final_mm": round(L_pl * 1000.0, 1), "weld_aw_mm": round(aw_b * 1000.0, 1),
            })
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
            b_cat = BOLT_CATALOG.get(b_sz, BOLT_CATALOG["M24"])
            b_grd = BOLT_GRADES.get(dp.bolt_grade, BOLT_GRADES["10.9"])
            db_m = b_cat["d_mm"] / 1000.0
            dh_m = (b_cat["hole_std_mm"] + 2.0) / 1000.0
            ab_m2 = 0.25 * math.pi * (db_m ** 2)
            fnv = b_grd["fnv_n_mpa"] * 1000.0

            sh = L_pl
            dem = compute_beam_seismic_demands(bm, dp, sh_m=sh, ductility=duc)
            Mf = direct_Mu if use_direct else dem.mf
            Vf = direct_Vu if use_direct else dem.vf
            Tu = Mf / max(0.05, d_m + t_pl)

            checks.append(CheckItem(f"برش پیچ‌های بال ({n_bolts}×{b_sz}-{dp.bolt_grade})", "10-3-7-5 / 10-2-9-3", Tu, 0.75 * n_bolts * fnv * ab_m2, "kN", f"n={n_bolts}, φrn={0.75*fnv*ab_m2:.1f} kN"))
            ag_pl = b_pl * t_pl
            an_pl = max(1e-5, (b_pl - 2.0 * dh_m) * t_pl)
            checks.append(CheckItem("تسلیم کششی مقطع ناخالص ورق بال (BFP)", "10-2-4-2", Tu, 0.90 * fy_p * ag_pl, "kN", f"PL {b_pl*1000:.0f}×{t_pl*1000:.0f}mm"))
            checks.append(CheckItem("گسیختگی کششی مقطع خالص ورق بال (BFP)", "10-2-4-2", Tu, 0.75 * fu_p * an_pl, "kN", f"An={an_pl*1e6:.0f} mm²"))
            an_bm = max(1e-5, (bf_m - 2.0 * dh_m) * tf_m)
            checks.append(CheckItem("گسیختگی مقطع خالص بال تیر", "10-3-7-5-4", Tu, 0.75 * fu_b * an_bm, "kN", f"bf={bf_m*1000:.0f}, tf={tf_m*1000:.1f}mm"))
            t_min_brg = min(t_pl, tf_m)
            fu_min_brg = fu_p if t_pl <= tf_m else fu_b
            checks.append(CheckItem("مقاومت اتکایی پیچ‌ها روی ورق/بال", "10-2-9-3-10", Tu, 0.75 * n_bolts * 2.4 * db_m * t_min_brg * fu_min_brg, "kN", f"t_min={t_min_brg*1000:.1f}mm"))
            checks.append(CheckItem("مقاومت برشی جان تیر", "10-2-7", Vf, 1.0 * 0.6 * fy_b * d_m * tw_m, "kN", f"Vf={Vf:.1f} kN"))

            res.sh_m = sh
            res.demands.update({"Mf_kNm": round(Mf, 2), "Vf_kN": round(Vf, 2), "Tu_flange_kN": round(Tu, 2)})
            # دقیقاً کلیدهای مورد استفاده three_viewers.js و svg_drawers.js!
            res.flange_connection.update({
                "plate_thickness_mm": round(t_pl * 1000.0, 1),
                "plate_width_mm": round(b_pl * 1000.0, 1),
                "top_plate_width_beam_mm": round(b_pl * 1000.0, 1),
                "bottom_plate_width_mm": round(b_pl * 1000.0, 1),
                "plate_length_mm": round(L_pl * 1000.0, 1),
                "bolt_type": b_sz,
                "bolt_grade": dp.bolt_grade,
                "total_bolt_count": n_bolts,
                "bolt_rows": n_bolts // 2,
                "sh_mm": round(sh * 1000.0, 1),
            })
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
                checks.append(CheckItem("لنگر در بر ستون نسبت به Mpe (Mf ≤ 1.0 Mpe)", "10-3-7-2-4", Mf, Mpe, "kN·m", f"Mpr_RBS={dem.mpr:.1f}, Mpe={Mpe:.1f} kN·m"))
            checks.append(CheckItem("مقاومت برشی جان تیر", "10-2-7", Vf, 1.0 * 0.6 * fy_b * d_m * tw_m, "kN", f"Vf={Vf:.1f} kN"))

            res.sh_m = sh
            res.demands.update({"Mf_kNm": round(Mf, 2), "Vf_kN": round(Vf, 2), "Mpr_RBS_kNm": round(dem.mpr, 2), "Mpe_beam_kNm": round(Mpe, 2)})
            res.geometry.update({"a_mm": round(a_m * 1000.0, 1), "b_mm": round(b_m * 1000.0, 1), "c_mm": round(c_m * 1000.0, 1), "R_mm": round(R_m * 1000.0, 1), "sh_mm": round(sh * 1000.0, 1)})
            res.flange_connection.update({"cut_a_mm": round(a_m * 1000.0, 1), "cut_b_mm": round(b_m * 1000.0, 1), "cut_c_mm": round(c_m * 1000.0, 1), "cut_R_mm": round(R_m * 1000.0, 1)})
            res.checks = checks
            res.warnings = warns

        elif conn_type == "TREE_SPLICE":
            fl0 = res.flange_connection
            stub_m = max(0.30, float(d.get("chk_tree_stub_mm", fl0.get("stub_length_mm", 1000.0)) or 1000.0) / 1000.0)
            t_fl = max(6.0, float(d.get("chk_tree_tfl_mm", fl0.get("tp_top_mm", 15.0)) or 15.0) / 1000.0)
            b_fl = max(60.0, float(d.get("chk_tree_bfl_mm", fl0.get("width_top_mm", b_bf)) or b_bf) / 1000.0)
            L_fl = max(200.0, float(d.get("chk_tree_Lfl_mm", fl0.get("plate_total_length_mm", 500.0)) or 500.0) / 1000.0)
            aw_fl = max(4.0, float(d.get("chk_tree_aw_mm", fl0.get("weld_aw_mm", 8.0)) or 8.0) / 1000.0)

            dem = compute_beam_seismic_demands(bm, dp, sh_m=0.0, ductility=duc)
            Mf_sp = direct_Mu if use_direct else max(0.45 * dem.mpr, abs(dem.mpr - dem.vh * stub_m + 0.5 * qu_kN_m * stub_m**2))
            Vf_sp = direct_Vu if use_direct else max(0.35 * dem.vh, abs(dem.vh - qu_kN_m * stub_m))
            Tu_sp = Mf_sp / max(0.05, d_m + t_fl)

            checks.append(CheckItem("تسلیم کششی ورق وصله بال (درختی)", "10-2-9-5", Tu_sp, 0.90 * fy_p * b_fl * t_fl, "kN", f"PL {b_fl*1000:.0f}×{t_fl*1000:.0f} L={L_fl*1000:.0f}mm"))
            checks.append(CheckItem("گسیختگی کششی ورق وصله بال", "10-2-9-5", Tu_sp, 0.75 * fu_p * b_fl * t_fl, "kN", "0.75·Fu·Ag"))
            Lw_half = 2.0 * (0.5 * L_fl - 0.015)
            checks.append(CheckItem("جوش گوشه هر سمت ورق وصله بال", "10-2-9-2", Tu_sp, Lw_half * calc_fillet_weld_strength_per_m(aw_fl, fue, phi=0.75), "kN", f"aw={aw_fl*1000:.0f}mm, Lw={Lw_half*1000:.0f}mm"))
            checks.append(CheckItem("مقاومت برشی جان تیر در محل وصله", "10-2-7", Vf_sp, 1.0 * 0.6 * fy_b * d_m * tw_m, "kN", f"x_splice={stub_m*1000:.0f}mm"))

            res.demands.update({"Mf_splice_kNm": round(Mf_sp, 2), "Vf_splice_kN": round(Vf_sp, 2)})
            res.flange_connection.update({
                "stub_length_mm": round(stub_m * 1000.0, 1),
                "stub_length_cm": round(stub_m * 100.0, 1),
                "tp_top_mm": round(t_fl * 1000.0, 1),
                "tp_bottom_mm": round(t_fl * 1000.0, 1),
                "width_top_mm": round(b_fl * 1000.0, 1),
                "plate_total_length_mm": round(L_fl * 1000.0, 1),
                "weld_aw_mm": round(aw_fl * 1000.0, 1),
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
# ۳. ماژول ۲ و ۳: اتصالات مفصلی جوشی و پیچی — Design + Check + ظرفیتی ۵۰٪ جان
# ==============================================================================
def _build_simple_demand(d: Dict[str, Any]) -> Any:
    from design.simple_welded import SimpleConnectionDemand
    b_name = str(d.get("beam_section", "IPE240") or "IPE240")
    steel = str(d.get("steel_grade", "ST37") or "ST37").upper()
    fy_b = 355.0 if ("52" in steel or "355" in steel) else 240.0
    fu_b = 510.0 if fy_b > 300.0 else 370.0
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
    from design.simple_welded import SimpleWeldedConfig, design_simple_welded_connection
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
    cfg = SimpleWeldedConfig(
        strategy_beam_to_col=ct, strategy_beam_to_beam=ct,
        electrode=str(d.get("electrode", "E70") or "E70").upper(),
        steel_grade="ST52" if ("52" in st_p or "355" in st_p) else "ST37",
        fy_conn_mpa=355.0 if ("52" in st_p or "355" in st_p) else 240.0,
        fu_conn_mpa=510.0 if ("52" in st_p or "355" in st_p) else 370.0,
        min_shear_mode="MAX_WITH_CAPACITY_PCT" if cap_50 else "ETABS_ONLY",
    )
    res = design_simple_welded_connection(dem, cfg, conn_type_override=ct)

    if mode == "CHECK":
        L_mm = max(60.0, float(d.get("chk_L_mm", res.geometry.get("L_mm", 160.0)) or 160.0))
        t_mm = max(5.0, float(d.get("chk_t_mm", res.geometry.get("t_mm", 8.0)) or 8.0))
        aw_a = max(3.0, float(d.get("chk_aw_a_mm", res.geometry.get("awA_mm", res.geometry.get("aw_a_mm", 5.0))) or 5.0))
        aw_b = max(3.0, float(d.get("chk_aw_b_mm", res.geometry.get("awB_mm", res.geometry.get("aw_b_mm", 6.0))) or 6.0))
        fue = res.fue_mpa
        fy_c, fu_c = cfg.fy_conn_mpa, cfg.fu_conn_mpa
        ru = dem.ru_kN
        n_sides = 2 if ct == "SIMPLE_2L" else 1
        checks: List[CheckItem] = []

        phi_vy = 1.0 * 0.60 * fy_c * (n_sides * L_mm * t_mm) / 1000.0
        checks.append(CheckItem("تسلیم برشی ورق/نبشی اتصال", "10-2-9-4", ru, phi_vy, "kN", f"n={n_sides}, L={L_mm:.0f}, t={t_mm:.0f}mm"))
        phi_vr = 0.75 * 0.60 * fu_c * (n_sides * L_mm * t_mm) / 1000.0
        checks.append(CheckItem("گسیختگی برشی ورق/نبشی", "10-2-9-4", ru, phi_vr, "kN", "0.75·0.6·Fu·Agv"))
        e_b = 55.0 if ct in ("SIMPLE_2L", "SIMPLE_1L", "SIMPLE_TEE", "SIMPLE_SKEW_TEE") else 75.0
        n_lines_b = 2 if ct in ("SIMPLE_2L", "SIMPLE_TEE", "SIMPLE_SKEW_TEE", "SIMPLE_SEAT", "SIMPLE_STIFF_SEAT") else 1
        fru_b = (ru / max(1.0, n_lines_b * L_mm)) * math.sqrt(1.0 + (12.96 * (e_b ** 2)) / max(100.0, L_mm ** 2))
        cap_w_b = 0.75 * 0.60 * fue * 0.707 * aw_b / 1000.0
        checks.append(CheckItem("ظرفیت جوش B سمت تکیه‌گاه (روش بلاجت)", "15-13 / 10-2-9-2", fru_b, cap_w_b, "kN/mm", f"awB={aw_b:.0f}mm, L={L_mm:.0f}mm ({cfg.electrode})"))
        if ct in ("SIMPLE_2L", "SIMPLE_1L", "SIMPLE_TEE", "SIMPLE_SKEW_TEE"):
            e_a = 45.0
            fru_a = (ru / max(1.0, n_sides * (L_mm + 80.0))) * math.sqrt(1.0 + (9.0 * (e_a ** 2)) / max(100.0, L_mm ** 2))
            cap_w_a = 0.75 * 0.60 * fue * 0.707 * aw_a / 1000.0
            checks.append(CheckItem("ظرفیت جوش A سمت جان تیر (برش + پیچش)", "15-13 / 10-2-9-2", fru_a, cap_w_a, "kN/mm", f"awA={aw_a:.0f}mm, n={n_sides}"))
            cap_web_bm = 0.75 * 0.60 * dem.fu_b_mpa * dem.tw_mm / (1000.0 * n_sides)
            checks.append(CheckItem("گسیختگی برشی فلز پایه جان تیر کنار جوش A", "10-2-9-4", fru_a, cap_web_bm, "kN/mm", f"tw={dem.tw_mm:.1f}mm"))
        L_max_ok = max(80.0, dem.d_mm - 2.0 * dem.k_mm)
        checks.append(CheckItem("تطابق طول اتصال با ارتفاع آزاد جان تیر", "15-13", L_mm, L_max_ok, "mm", f"T_clear={L_max_ok:.0f}mm", passed=(L_mm <= L_max_ok + 2.0)))

        res.geometry.update({
            "L_mm": L_mm, "t_mm": t_mm,
            "awA_mm": aw_a, "awB_mm": aw_b, "aw_a_mm": aw_a, "aw_b_mm": aw_b, "aw_col_mm": aw_b,
        })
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
    from design.simple_bolted import SimpleBoltedConfig, design_simple_bolted_connection
    mode = str(d.get("mode", "DESIGN") or "DESIGN").upper()
    cap_50 = bool(d.get("capacity_design", False))
    ct = str(d.get("conn_type", "BOLT_SHEAR_TAB") or "BOLT_SHEAR_TAB").upper()
    dem = _build_simple_demand(d)
    st_p = str(d.get("plate_steel", "ST37") or "ST37").upper()
    b_grade = str(d.get("bolt_grade", "10.9") or "10.9").upper()
    b_beh = str(d.get("bolt_behavior", "BEARING_PT") or "BEARING_PT").upper()
    cfg = SimpleBoltedConfig(
        strategy_beam_to_col=ct, strategy_beam_to_beam=ct,
        bolt_grade=b_grade, bolt_behavior=b_beh,
        hole_type=str(d.get("hole_type", "STD") or "STD").upper(),
        electrode=str(d.get("electrode", "E70") or "E70").upper(),
        steel_grade="ST52" if ("52" in st_p or "355" in st_p) else "ST37",
        fy_conn_mpa=355.0 if ("52" in st_p or "355" in st_p) else 240.0,
        fu_conn_mpa=510.0 if ("52" in st_p or "355" in st_p) else 370.0,
        min_shear_mode="MAX_WITH_CAPACITY_PCT" if cap_50 else "ETABS_ONLY",
    )
    res = design_simple_bolted_connection(dem, cfg, conn_type_override=ct)

    if mode == "CHECK":
        b_nm = str(d.get("chk_bolt_name", res.geometry.get("bolt_name", "M20")) or "M20").upper()
        n_rows = max(2, int(d.get("chk_n_rows", res.geometry.get("n_rows", 3)) or 3))
        n_cols = max(1, int(d.get("chk_n_cols", res.geometry.get("n_cols", 1)) or 1))
        t_pl = max(6.0, float(d.get("chk_t_mm", res.geometry.get("t_mm", 10.0)) or 10.0))
        L_pl = max(90.0, float(d.get("chk_L_mm", res.geometry.get("L_mm", 210.0)) or 210.0))
        aw_sup = max(4.0, float(d.get("chk_aw_mm", res.geometry.get("aw_sup_mm", 6.0)) or 6.0))

        b_cat = BOLT_CATALOG.get(b_nm, BOLT_CATALOG["M20"])
        b_grd = BOLT_GRADES.get(b_grade, BOLT_GRADES["10.9"])
        db = b_cat["d_mm"]
        dh = b_cat["hole_std_mm"] + 2.0
        ab = 0.25 * math.pi * (db ** 2)
        n_tot = n_rows * n_cols
        n_shear_planes = 2 if ct in ("BOLT_2L_WB", "BOLT_2L_ALL", "BOLT_DBL_PLATE") else 1
        ru = dem.ru_kN
        fy_c, fu_c = cfg.fy_conn_mpa, cfg.fu_conn_mpa
        checks: List[CheckItem] = []

        c_ecc = 0.88 if n_cols == 1 else 0.92
        if b_beh == "SLIP_CRITICAL":
            tb_kN = float(b_cat.get(f"Tb_{b_grade}", b_cat["Tb_10.9"]))
            phi_b = 1.0 * 0.30 * 1.13 * 1.0 * tb_kN * n_shear_planes * n_tot * c_ecc
            checks.append(CheckItem(f"مقاومت لغزش بحرانی پیچ ({n_tot}×{b_nm}-{b_grade})", "10-2-9-3-8", ru, phi_b, "kN", f"μ=0.30, Tb={tb_kN} kN, ns={n_shear_planes}"))
        else:
            phi_b = 0.75 * b_grd["fnv_n_mpa"] * ab * n_shear_planes * n_tot * c_ecc / 1000.0
            checks.append(CheckItem(f"مقاومت برشی پیچ‌ها ({n_tot}×{b_nm}-{b_grade})", "10-2-9-3-6", ru, phi_b, "kN", f"n={n_tot}, ns={n_shear_planes}, C={c_ecc}"))
        t_eff_pl = t_pl * n_shear_planes
        checks.append(CheckItem("اتکای پیچ روی ورق/نبشی اتصال", "10-2-9-3-10", ru, 0.75 * 2.4 * db * t_eff_pl * fu_c * n_tot / 1000.0, "kN", f"t_eff={t_eff_pl:.0f}mm"))
        checks.append(CheckItem("اتکای پیچ روی جان تیر", "10-2-9-3-10", ru, 0.75 * 2.4 * db * dem.tw_mm * dem.fu_b_mpa * n_tot / 1000.0, "kN", f"tw={dem.tw_mm:.1f}mm"))
        agv = L_pl * t_eff_pl
        anv = max(10.0, (L_pl - n_rows * dh) * t_eff_pl)
        checks.append(CheckItem("تسلیم برشی مقطع ناخالص ورق", "10-2-9-4", ru, 1.0 * 0.60 * fy_c * agv / 1000.0, "kN", f"L={L_pl:.0f}, t={t_pl:.0f}mm"))
        checks.append(CheckItem("گسیختگی برشی مقطع خالص ورق", "10-2-9-4", ru, 0.75 * 0.60 * fu_c * anv / 1000.0, "kN", f"Anv={anv:.0f} mm²"))
        if ct != "BOLT_2L_ALL":
            fue = res.fue_mpa
            checks.append(CheckItem("جوش دوطرفه ورق به تکیه‌گاه", "10-2-9-2", ru, 0.75 * 0.60 * fue * 0.707 * aw_sup * (2.0 * L_pl) / 1000.0, "kN", f"2×aw={aw_sup:.0f}mm, L={L_pl:.0f}mm"))

        res.geometry.update({"bolt_name": b_nm, "n_rows": n_rows, "n_cols": n_cols, "t_mm": t_pl, "L_mm": L_pl, "h_mm": L_pl, "aw_sup_mm": aw_sup})
        res.bolt_spec = f"{n_tot}×{b_nm} ({b_grade})"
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
# ۴. ماژول ۴: اتصال پیوسته تیر روی تیر (Alt 1 / Alt 2) — Design + Check
# ==============================================================================
def _run_continuous_beam(d: Dict[str, Any]) -> Dict[str, Any]:
    from design.continuous_beam import ContinuousBeamConfig, ContinuousBeamDemand, design_continuous_beam_connection
    mode = str(d.get("mode", "DESIGN") or "DESIGN").upper()
    main_d = float(d.get("main_d_mm", 500.0) or 500.0)
    cross_d = float(d.get("cross_d_mm", 360.0) or 360.0)
    alt_mode = "ALT2" if abs(main_d - cross_d) <= 35.0 else "ALT1"
    st_p = str(d.get("plate_steel", "ST37") or "ST37").upper()
    fy_p = 355.0 if ("52" in st_p or "355" in st_p) else 240.0
    fu_p = 510.0 if fy_p > 300.0 else 370.0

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
        steel_grade="ST52" if fy_p > 300.0 else "ST37",
        fy_plate_mpa=fy_p, fu_plate_mpa=fu_p,
        electrode_main=str(d.get("electrode", "E70") or "E70").upper(),
    )
    res = design_continuous_beam_connection(dem, cfg)

    if mode == "CHECK":
        t_top = max(8.0, float(d.get("chk_t_top_mm", res.geometry.get("top_plate_t_mm", 20.0)) or 20.0))
        b_top = max(60.0, float(d.get("chk_b_top_mm", res.geometry.get("top_plate_b_mm", dem.cross_bf_mm - 20.0)) or 150.0))
        L_ext = max(120.0, float(d.get("chk_L_ext_mm", res.geometry.get("top_plate_ext_mm", 300.0)) or 300.0))
        aw = max(4.0, float(d.get("chk_aw_mm", res.geometry.get("aw_top_mm", res.geometry.get("top_weld_aw_mm", 8.0))) or 8.0))
        Tu = dem.mu_kNm * 1000.0 / max(50.0, dem.cross_d_mm + t_top)
        checks = [
            CheckItem("تسلیم کششی ورق پیوستگی بال فوقانی", "10-2-9-4", Tu, 0.90 * fy_p * b_top * t_top / 1000.0, "kN", f"PL {b_top:.0f}×{t_top:.0f}mm"),
            CheckItem("گسیختگی کششی ورق بال فوقانی", "10-2-9-4", Tu, 0.75 * fu_p * b_top * t_top / 1000.0, "kN", "0.75·Fu·Ag"),
            CheckItem("جوش گوشه ورق بال روی هر سمت تیر عبوری", "10-2-9-2", Tu, 0.75 * 0.60 * cfg.fue_main_mpa * 0.707 * aw * (2.0 * L_ext) / 1000.0, "kN", f"2×L={L_ext:.0f}, aw={aw:.0f}mm"),
            CheckItem("مقاومت برشی جان تیر عبوری", "10-2-7", dem.vu_kN, 1.0 * 0.60 * dem.cross_fy_mpa * dem.cross_d_mm * dem.cross_tw_mm / 1000.0, "kN", f"Vu={dem.vu_kN:.1f} kN"),
        ]
        res.geometry.update({"top_plate_t_mm": t_top, "top_plate_b_mm": b_top, "top_plate_ext_mm": L_ext, "aw_top_mm": aw, "top_weld_aw_mm": aw})
        res.checks = checks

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
    fy_p = 355.0 if ("52" in str(d.get("plate_steel", "ST37")) or float(d.get("plate_fy_mpa", 240) or 240) > 300) else 240.0
    bpp = BasePlateParams(
        fixity_mode=str(d.get("fixity_mode", "BIAXIAL_FIXED") or "BIAXIAL_FIXED").upper(),
        anchor_layout_pattern=str(d.get("anchor_layout_pattern", "AUTO") or "AUTO").upper(),
        bearing_method=str(d.get("bearing_method", "UNIFORM") or "UNIFORM").upper(),
        fc_mpa=float(d.get("fc_mpa", 25.0) or 25.0),
        pedestal_location=str(d.get("pedestal_location", "CENTER") or "CENTER").upper(),
        edge_clearance_c_mm=float(d.get("edge_clearance_c_mm", 1200.0) or 1200.0),
        plate_fy_mpa=fy_p, plate_fu_mpa=510.0 if fy_p > 300 else 370.0,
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
    fy_p = 355.0 if ("52" in str(d.get("plate_steel", "ST37"))) else 240.0
    csp = ColumnSpliceParams(
        splice_method=str(d.get("splice_method", "INDIRECT_WELDED") or "INDIRECT_WELDED").upper(),
        seismic_system=str(d.get("seismic_system", "SMF") or "SMF").upper(),
        design_basis=str(d.get("design_basis", "EXACT") or "EXACT").upper(),
        plate_fy_mpa=fy_p, plate_fu_mpa=510.0 if fy_p > 300 else 370.0,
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
        fy_col_mpa=355.0 if "52" in str(d.get("steel_grade", "ST37")) else 240.0,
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
# ۶. ماژول ۷ و ۸: چشمه اتصال (Panel Zone) و ستون قوی–تیر ضعیف (SCWB)
# ==============================================================================
def _run_panel_zone(d: Dict[str, Any]) -> Dict[str, Any]:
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
    fy_mpa = mat.fy / 1000.0
    fu_mpa = mat.fu / 1000.0
    sec_c = _make_section(c_name, c_fam, dc, bfc, tfc, twc, mat.name)
    sec_b = _make_section(b_name, "I", db, bfb, tfb, twb, mat.name)

    Mf_in = float(d.get("direct_Mf_kNm", 250.0) or 0.0)
    cpr = min(1.2, (fy_mpa + fu_mpa) / (2.0 * fy_mpa))
    Mpr = cpr * mat.ry * fy_mpa * (sec_b.z33 * 1e9) / 1e6
    Mf_1 = (1.05 * Mpr) if cap_design else max(20.0, Mf_in)
    sum_Mf = Mf_1 * (2.0 if two_sided else 1.0)
    Vc_kN = sum_Mf / H_col_m
    Vpz_kN = sum_Mf * 1000.0 / max(50.0, db - tfb) - Vc_kN

    Py_col = fy_mpa * (sec_c.area * 1e6) / 1000.0
    pr_py = Pu_col / max(1.0, Py_col)
    n_webs = 2 if c_fam == "BOX" else 1
    t_dp_user = float(d.get("chk_t_doubler_mm", 0.0) or 0.0) if mode == "CHECK" else 0.0
    t_cp_user = float(d.get("chk_t_continuity_mm", 0.0) or 0.0) if mode == "CHECK" else 0.0

    t_web_eff = n_webs * twc + (0.0 if c_fam == "BOX" else 2.0 * t_dp_user)
    base_rv = 0.60 * fy_mpa * dc * t_web_eff / 1000.0
    if pr_py <= 0.75:
        rv_kN = base_rv * (1.0 + (3.0 * bfc * (tfc ** 2)) / max(1.0, db * dc * t_web_eff))
    else:
        rv_kN = base_rv * (1.9 - 1.2 * pr_py) * (1.0 + (3.0 * bfc * (tfc ** 2)) / max(1.0, db * dc * t_web_eff))
    phi_rv = 1.0 * rv_kN

    t_dp_req = 0.0
    if mode == "DESIGN" and Vpz_kN > phi_rv:
        t_need_tot = (Vpz_kN / max(1e-6, 0.60 * fy_mpa * dc / 1000.0)) - n_webs * twc
        t_dp_req = max(8.0, math.ceil(max(0.0, t_need_tot) / 4.0) * 2.0)
        t_web_eff = n_webs * twc + 2.0 * t_dp_req
        phi_rv = 1.0 * 0.60 * fy_mpa * dc * t_web_eff / 1000.0

    t_cp_min = tfb if two_sided else 0.5 * tfb
    t_cp_use = t_cp_user if mode == "CHECK" else max(10.0, math.ceil(t_cp_min / 2.0) * 2.0)
    t_dp_use = t_dp_user if mode == "CHECK" else t_dp_req

    checks = [
        CheckItem("برش چشمه اتصال ستون (Vpz ≤ φRv)", "10-3-2-5 / 10-2-9-10-6", Vpz_kN, phi_rv, "kN", f"ΣMf={sum_Mf:.1f}, Vc={Vc_kN:.1f}, Pr/Py={pr_py:.2f}"),
        CheckItem("حداقل ضخامت ورق پیوستگی / دیافراگم داخلی", "10-3-2-6", t_cp_min, max(0.1, t_cp_use), "mm", f"t_cp={t_cp_use:.1f}mm ≥ {t_cp_min:.1f}mm", passed=(t_cp_use >= t_cp_min - 0.1)),
        CheckItem("ضابطه لاغری جداره چشمه اتصال t ≥ (dz+wz)/90", "10-3-2-5-2", (db + dc) / 90.0, twc + (t_dp_use if c_fam != "BOX" else 0.0), "mm", f"t_min={(db+dc)/90.0:.1f}mm"),
    ]
    checks_d, max_dcr, all_ok, gov_name = _checks_to_dicts(checks)
    row_viewer = {
        "joint_name": "J-MANUAL", "story": "MANUAL", "bottom_col_section": c_name,
        "is_cft": "CFT" in c_name.upper(),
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
    two_sided = bool(d.get("two_sided", True))
    L_m = max(2.0, float(d.get("span_m", 6.0) or 6.0))
    qu = max(0.0, float(d.get("qu_kN_m", 30.0) or 0.0))
    sh_m = max(0.0, float(d.get("sh_mm", 300.0) or 300.0)) / 1000.0

    Mpc_bot = max(0.0, (cb.z33 * 1e9) * max(0.0, fy_mpa - (Pu_bot * 1000.0) / (cb.area * 1e6)) / 1e6)
    Mpc_top = max(0.0, (ct.z33 * 1e9) * max(0.0, fy_mpa - (Pu_top * 1000.0) / (ct.area * 1e6)) / 1e6)
    sum_Mpc = Mpc_bot + Mpc_top

    cpr = min(1.2, (fy_mpa + fu_mpa) / (2.0 * fy_mpa))
    Mpr = cpr * mat.ry * fy_mpa * (bm.z33 * 1e9) / 1e6
    Lh = max(1.0, L_m - 2.0 * sh_m)
    Vh = 2.0 * Mpr / Lh + 0.5 * qu * Lh
    Mpb_1 = Mpr + Vh * (sh_m + 0.5 * cb.d)
    sum_Mpb = Mpb_1 * (2.0 if two_sided else 1.0)

    ratio = sum_Mpc / max(1e-6, sum_Mpb)
    dcr = sum_Mpb / max(1e-6, sum_Mpc)
    checks = [
        CheckItem("ضابطه ستون قوی – تیر ضعیف (ΣM*pc / ΣM*pb ≥ 1.0)", "10-3-3-3-7", sum_Mpb, sum_Mpc, "kN·m", f"Ratio = {ratio:.2f} (M*pc={Mpc_bot:.0f}+{Mpc_top:.0f}, M*pb={sum_Mpb:.0f})"),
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
# ۷. ماژول ۹: ورق گاست مهاربند (Gusset Plate) — Design + Check + تیک ظرفیتی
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
        aw = max(0.005, min(0.012, round((t_wall * 1000.0 - 2.0)) / 1000.0))
        cap_w1 = calc_fillet_weld_strength_per_m(aw, fue, phi=0.75)
        l_w = _ceil_step(max(120.0, (max(tu, cu) / max(1e-6, 4.0 * cap_w1)) * 1000.0), 10.0) / 1000.0
        bw = max(0.08, sec_br.bf) + 2.0 * l_w * math.tan(math.radians(30.0))
        t_g = 0.010
        for tc in _STD_PLATE_MM:
            tm = tc / 1000.0
            phi_tn = 0.90 * fy_p * bw * tm
            r_g = tm / math.sqrt(12.0)
            fcr_g = _calc_fcr_compression(fy_p, mat.e, (0.65 * L_avg_m) / max(1e-5, r_g))
            phi_cn = 0.90 * fcr_g * bw * tm
            t_g = tm
            if phi_tn >= tu and phi_cn >= cu:
                break
        r_g = t_g / math.sqrt(12.0)
        fcr_g = _calc_fcr_compression(fy_p, mat.e, (0.65 * L_avg_m) / max(1e-5, r_g))
        res.gusset_thickness_mm = round(t_g * 1000.0, 1)
        res.weld_length_mm = round(l_w * 1000.0, 1)
        res.weld_aw_mm = round(aw * 1000.0, 1)
        res.whitmore_width_mm = round(bw * 1000.0, 1)
        res.hinge_clearance_2t_mm = round(2.0 * t_g * 1000.0, 1)
        res.checks = [
            CheckItem("جوش طولی مهاربند به گاست (۴ خط — نیروی مستقیم)", "10-2-9-2", max(tu, cu), 4.0 * l_w * cap_w1, "kN", f"4×L={l_w*1000:.0f}, aw={aw*1000:.0f}mm"),
            CheckItem("تسلیم کششی مقطع وایتمور ۳۰°", "10-2-9-4", tu, 0.90 * fy_p * bw * t_g, "kN", f"bw={bw*1000:.0f}, tg={t_g*1000:.0f}mm"),
            CheckItem("کمانش فشاری ورق گاست (تورنتون K=0.65)", "10-2-5", cu, 0.90 * fcr_g * bw * t_g, "kN", f"KL/r={0.65*L_avg_m/r_g:.1f}"),
        ]

    if mode == "CHECK":
        t_g = max(8.0, float(d.get("chk_t_gusset_mm", res.gusset_thickness_mm) or 16.0)) / 1000.0
        l_w = max(120.0, float(d.get("chk_l_weld_mm", res.weld_length_mm) or 350.0)) / 1000.0
        aw = max(4.0, float(d.get("chk_aw_mm", res.weld_aw_mm) or 8.0)) / 1000.0
        bw = max(0.08, sec_br.bf) + 2.0 * l_w * math.tan(math.radians(30.0))
        phi_w = 4.0 * l_w * calc_fillet_weld_strength_per_m(aw, fue, phi=0.90 if cap_design else 0.75)
        phi_tn = 0.90 * fy_p * bw * t_g
        r_g = t_g / math.sqrt(12.0)
        fcr_g = _calc_fcr_compression(fy_p, mat.e, (0.65 * L_avg_m) / max(1e-5, r_g))
        phi_cn = 0.90 * fcr_g * bw * t_g
        checks = [
            CheckItem("جوش طولی مهاربند به ورق گاست (۴ خط)", "10-3-10 / 10-2-9-2", max(tu, cu), phi_w, "kN", f"4×L={l_w*1000:.0f}, aw={aw*1000:.0f}mm"),
            CheckItem("تسلیم کششی مقطع وایتمور ۳۰°", "10-3-10", tu, phi_tn, "kN", f"bw={bw*1000:.0f}, tg={t_g*1000:.0f}mm"),
            CheckItem("کمانش فشاری ورق گاست (تورنتون K=0.65)", "10-3-10", cu, phi_cn, "kN", f"KL/r={0.65*L_avg_m/r_g:.1f}"),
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
