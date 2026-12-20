# -*- coding: utf-8 -*-
"""
design/beam_stiffeners.py
تشخیص خودکار و طراحی دو نوع تقویت جان تیر (منطبق با مبحث ۱۰):
  ۱. سخت‌کننده عرضی عمودی (Transverse Shear Stiffener و Bearing Stiffener زیر بار متمرکز)
  ۲. ورق مضاعف جان (Web Doubler Plate) همراه با کنترل ممنوعیت روی تیر پیوند EBF
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, asdict
from typing import Any, Dict, List, Optional

from config.project_config import DesignParameters
from core.models import BeamData, MaterialProps, SectionGeometry, StructuralModelSnapshot
from design.base import (
    CheckItem,
    ConnectionDesignResult,
    calc_fillet_weld_strength_per_m,
    compute_beam_seismic_demands,
    compute_beam_web_shear_capacity,
    get_beam_sec_and_mat,
    get_plate_fy_fu,
    get_weld_fue,
    round_down_mm,
    round_up_mm,
    select_fillet_weld_size,
    snap_plate_thickness_m,
)


@dataclass
class BeamWebReinforcementResult:
    """گزارش کامل وضعیت جان یک تیر و پیشنهاد نوع تقویت (بدون نیاز / سخت‌کننده عرضی / ورق مضاعف)."""
    beam_name: str
    beam_label: str
    story: str
    beam_section: str
    vu_demand_kN: float
    vn_unstiffened_kN: float
    vn_max_cv1_kN: float
    h_over_tw: float
    cv1_unstiffened: float

    recommendation: str = "NONE"          # "NONE" | "TRANSVERSE_STIFFENER" | "WEB_DOUBLER" | "RESIZE_WEB_EBF"
    need_transverse_stiffener: bool = False
    stiffener_spacing_mm: float = 0.0
    stiffener_width_mm: float = 0.0
    stiffener_thickness_mm: float = 0.0
    stiffener_weld_mm: float = 0.0
    kv_stiffened: float = 5.34
    vn_stiffened_kN: float = 0.0

    need_web_doubler: bool = False
    doubler_thickness_each_mm: float = 0.0
    doubler_sides: int = 0                # 1 یا 2 طرف جان

    checks: List[CheckItem] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["checks"] = [c.to_dict() for c in self.checks]
        return d


@dataclass
class BearingStiffenerResult:
    """نتیجه کنترل جان تیر در محل بار متمرکز (شورون CBF، ستون کاشته‌شده یا تکیه‌گاه تیرورق)."""
    target_name: str
    pu_concentrated_kN: float
    lb_mm: float
    is_near_end: bool
    rn_web_yielding_kN: float
    rn_web_crippling_kN: float
    stiffener_needed: bool
    stiffener_width_each_mm: float = 0.0
    stiffener_thickness_mm: float = 0.0
    stiffener_weld_mm: float = 0.0
    checks: List[CheckItem] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["checks"] = [c.to_dict() for c in self.checks]
        return d


def check_beam_shear_reinforcement(
    beam: BeamData,
    params: DesignParameters,
    vu_demand_kN: Optional[float] = None,
    is_ebf_link: bool = False,
    phi_v: float = 1.0,
) -> BeamWebReinforcementResult:
    """
    بررسی جان تیر در برابر کمانش برشی و تسلیم برشی:
      - اگر بدون سخت‌کننده جوابگوست -> NONE
      - اگر با سخت‌کننده عرضی میانی (افزایش kv) حل می‌شود -> TRANSVERSE_STIFFENER
      - اگر Vu > phi * 0.6 * Fy * Aw باشد -> WEB_DOUBLER (یا هشدار تغییر مقطع در تیر پیوند EBF)
    """
    sec, mat = get_beam_sec_and_mat(beam, params)
    fy_p, _ = get_plate_fy_fu(params)
    fue = get_weld_fue(params)

    d, bf, tf, tw = sec.d, sec.bf, sec.tf, sec.tw
    h_w = max(0.02, d - 2.0 * tf)
    slend = h_w / max(1e-5, tw)

    vu = float(vu_demand_kN) if vu_demand_kN is not None else max(0.0, beam.vu_max_gravity)
    vn_unstiff, cv1_0, aw = compute_beam_web_shear_capacity(sec, mat, kv=5.34)
    vn_max_cv1 = 0.6 * mat.fy * aw

    res = BeamWebReinforcementResult(
        beam_name=beam.name,
        beam_label=beam.label,
        story=beam.story,
        beam_section=beam.section_name,
        vu_demand_kN=round(vu, 2),
        vn_unstiffened_kN=round(phi_v * vn_unstiff, 2),
        vn_max_cv1_kN=round(phi_v * vn_max_cv1, 2),
        h_over_tw=round(slend, 1),
        cv1_unstiffened=round(cv1_0, 3),
        vn_stiffened_kN=round(phi_v * vn_unstiff, 2),
    )

    # حد لاغری جان بدون سخت‌کننده (بند 10-2-7-2 مبحث ۱۰)
    max_unstiff_slend = 260.0
    slend_cv1_limit = 2.24 * math.sqrt(mat.e / mat.fy)

    if slend > max_unstiff_slend:
        res.notes.append(f"لاغری جان تیر (h/tw={slend:.1f}) از حد مجاز 260 بیشتر است؛ سخت‌کننده عرضی الزامی است.")

    # حالت ۱: جان بدون سخت‌کننده کاملاً جوابگو است
    if vu <= phi_v * vn_unstiff + 1e-6 and slend <= max_unstiff_slend:
        res.recommendation = "NONE"
        res.checks.append(
            CheckItem("برش جان تیر بدون سخت‌کننده", "10-2-7-2", vu, phi_v * vn_unstiff, "kN", f"Cv1={cv1_0:.2f}")
        )
        if slend > slend_cv1_limit:
            res.notes.append(f"جان تیر در محدوده لاغر (h/tw={slend:.1f} > {slend_cv1_limit:.1f}) است اما برش فعلی را تحمل می‌کند.")
        return res

    # حالت ۲: آیا با سخت‌کننده عرضی (افزایش kv تا Cv1=1) برش تامین می‌شود؟
    if vu <= phi_v * vn_max_cv1 + 1e-6:
        res.recommendation = "TRANSVERSE_STIFFENER"
        res.need_transverse_stiffener = True

        # حداقل نسبت a/h طبق ضابطه 10-2-7-2: a/h <= min(3.0, (260/(h/tw))^2)
        a_over_h_max = min(3.0, (260.0 / max(1.0, slend)) ** 2)
        # مقدار kv لازم برای رسیدن به Cv1 مورد نیاز
        cv1_req = min(1.0, vu / max(1e-6, phi_v * vn_max_cv1))
        kv_req = ((cv1_req * slend) / 1.10) ** 2 * (mat.fy / mat.e)

        if kv_req <= 5.0:
            a_over_h = min(a_over_h_max, 2.0)
        else:
            a_over_h_kv = math.sqrt(5.0 / max(0.05, kv_req - 5.0))
            a_over_h = max(0.35, min(a_over_h_max, a_over_h_kv))

        a_spacing = round_down_mm(a_over_h * h_w, 25.0)
        a_spacing = max(0.15, a_spacing)
        kv_act = 5.0 + 5.0 / ((a_spacing / h_w) ** 2)
        vn_stiff, cv1_stiff, _ = compute_beam_web_shear_capacity(sec, mat, kv=kv_act)

        # طراحی ابعاد یک جفت سخت‌کننده عرضی (دوطرفه)
        b_st = max(0.04, round_down_mm((bf - tw) / 2.0 - 0.010, 5.0))
        # ضابطه فشردگی سخت‌کننده: b_st / t_st <= 0.56 * sqrt(E / Fy_plate)
        t_compact = b_st / (0.56 * math.sqrt(mat.e / fy_p))
        # ضابطه سختی خمشی سخت‌کننده میانی (بند 10-2-7-2-2): I_st >= b * tw^3 * j
        j_fac = max(0.5, 2.5 / ((a_spacing / h_w) ** 2) - 2.0)
        i_st_req = min(a_spacing, h_w) * (tw ** 3) * j_fac
        # I_st برای دو سخت‌کننده دوطرف جان: t_st * (2*b_st + tw)^3 / 12
        t_inertia = (12.0 * i_st_req) / max(1e-7, (2.0 * b_st + tw) ** 3)

        t_st = snap_plate_thickness_m(
            max(t_compact, t_inertia, 0.008),
            min_t_m=0.008,
            available_mm=params.available_plate_thicknesses_mm, max_t_mm=params.max_plate_thickness_mm
        )
        aw_st, _, _, _ = select_fillet_weld_size(0.0, t_st, tw, fue, min_override_m=0.005)

        res.stiffener_spacing_mm = round(a_spacing * 1000.0, 1)
        res.stiffener_width_mm = round(b_st * 1000.0, 1)
        res.stiffener_thickness_mm = round(t_st * 1000.0, 1)
        res.stiffener_weld_mm = round(aw_st * 1000.0, 1)
        res.kv_stiffened = round(kv_act, 2)
        res.vn_stiffened_kN = round(phi_v * vn_stiff, 2)

        res.checks.extend([
            CheckItem("برش جان تیر بدون سخت‌کننده", "10-2-7-2", vu, phi_v * vn_unstiff, "kN"),
            CheckItem(
                "برش جان تیر با سخت‌کننده عرضی", "10-2-7-2",
                vu, phi_v * vn_stiff, "kN",
                f"a={a_spacing*1000:.0f}mm, kv={kv_act:.2f}, Cv1={cv1_stiff:.2f}",
            ),
        ])
        res.notes.append(
            f"نصب جفت سخت‌کننده عرضی ({b_st*1000:.0f}x{t_st*1000:.0f}mm) با فاصله a={a_spacing*1000:.0f}mm کمانش برشی جان را برطرف می‌کند."
        )
        return res

    # حالت ۳: برش از ظرفیت تسلیم کامل جان (0.6*Fy*Aw) هم بیشتر است -> نیاز به ورق مضاعف یا تغییر مقطع
    if is_ebf_link:
        res.recommendation = "RESIZE_WEB_EBF"
        res.notes.append(
            "هشدار آیین‌نامه‌ای (بند 10-3-12): استفاده از ورق مضاعف روی جان تیر پیوند مهاربند واگرا ممنوع است؛ ضخامت جان یا مقطع تیر باید بزرگ‌تر شود."
        )
        res.checks.append(CheckItem("ظرفیت برشی خالص جان تیر پیوند", "10-3-12", vu, phi_v * vn_max_cv1, "kN"))
        return res

    res.recommendation = "WEB_DOUBLER"
    res.need_web_doubler = True

    v_deficit = max(0.0, vu - phi_v * vn_max_cv1)
    t_dp_total = v_deficit / max(1e-6, phi_v * 0.6 * fy_p * h_w)

    # انتخاب یک‌طرفه یا دوطرفه بر اساس ضخامت مورد نیاز
    if t_dp_total <= 0.015:
        sides = 1
        t_dp_each = snap_plate_thickness_m(t_dp_total, min_t_m=0.008, available_mm=params.available_plate_thicknesses_mm, max_t_mm=params.max_plate_thickness_mm)
    else:
        sides = 2
        t_dp_each = snap_plate_thickness_m(0.5 * t_dp_total, min_t_m=0.008, available_mm=params.available_plate_thicknesses_mm, max_t_mm=params.max_plate_thickness_mm)

    vn_with_dp = phi_v * (vn_max_cv1 + 0.6 * fy_p * h_w * (sides * t_dp_each))
    res.doubler_sides = sides
    res.doubler_thickness_each_mm = round(t_dp_each * 1000.0, 1)
    res.vn_stiffened_kN = round(vn_with_dp, 2)

    res.checks.extend([
        CheckItem("برش جان تیر بدون تقویت", "10-2-7-2", vu, phi_v * vn_unstiff, "kN"),
        CheckItem(
            "برش جان تیر با ورق مضاعف", "10-2-7-2",
            vu, vn_with_dp, "kN", f"{sides}x PL{t_dp_each*1000:.0f}mm (h={h_w*1000:.0f}mm)",
        ),
    ])
    res.notes.append(
        f"حتی با سخت‌کننده عرضی، جان تیر در برش خالص کم می‌آورد؛ نصب ورق مضاعف {sides} طرفه به ضخامت {t_dp_each*1000:.0f}mm (با جوش پیرامونی و سوراخ‌جوش) یا افزایش ضخامت جان پیشنهاد می‌شود."
    )
    return res


def check_bearing_stiffener(
    target_name: str,
    sec: SectionGeometry,
    mat: MaterialProps,
    pu_concentrated_kN: float,
    lb_m: float,
    params: DesignParameters,
    is_near_end: bool = False,
) -> BearingStiffenerResult:
    """
    کنترل نیاز به سخت‌کننده اتکایی (Bearing Stiffener) زیر بار متمرکز روی بال تیر
    (محل اتصال مهاربند شورون، ستون کاشته‌شده، تکیه‌گاه تیرورق).
    """
    fy_p, _ = get_plate_fy_fu(params)
    fue = get_weld_fue(params)

    d, bf, tf, tw = sec.d, sec.bf, sec.tf, sec.tw
    k_val = sec.k_fillet if sec.k_fillet > 0 else tf
    h_w = max(0.04, d - 2.0 * tf)

    # ۱) تسلیم موضعی جان (10-2-9-10-2؛ φ=1.0)
    rn_wy = mat.fy * tw * ((2.5 * k_val + lb_m) if is_near_end else (5.0 * k_val + lb_m))

    # ۲) چروکیدگی جان (10-2-9-10-3؛ φ=0.75 غیرلرزه‌ای / 0.9 ظرفیتی -> محافظه‌کارانه 0.75)
    ratio = lb_m / max(0.05, d)
    shape = (tw / max(1e-4, tf)) ** 1.5
    base = math.sqrt(mat.e * mat.fy * tf / max(1e-4, tw))
    if not is_near_end:
        rn_wc = 0.75 * 0.80 * (tw ** 2) * (1.0 + 3.0 * ratio * shape) * base
    elif ratio <= 0.2:
        rn_wc = 0.75 * 0.40 * (tw ** 2) * (1.0 + 3.0 * ratio * shape) * base
    else:
        rn_wc = 0.75 * 0.40 * (tw ** 2) * (1.0 + (4.0 * ratio - 0.2) * shape) * base

    min_cap = min(rn_wy, rn_wc)
    needed = pu_concentrated_kN > min_cap + 1e-6

    res = BearingStiffenerResult(
        target_name=target_name,
        pu_concentrated_kN=round(pu_concentrated_kN, 2),
        lb_mm=round(lb_m * 1000.0, 1),
        is_near_end=is_near_end,
        rn_web_yielding_kN=round(rn_wy, 2),
        rn_web_crippling_kN=round(rn_wc, 2),
        stiffener_needed=needed,
        checks=[
            CheckItem("تسلیم موضعی جان تیر زیر بار متمرکز", "10-2-9-10-2", pu_concentrated_kN, rn_wy, "kN"),
            CheckItem("چروکیدگی جان تیر زیر بار متمرکز", "10-2-9-10-3", pu_concentrated_kN, rn_wc, "kN"),
        ],
    )

    if not needed:
        res.notes.append("جان تیر بدون سخت‌کننده اتکایی پاسخگوی بار متمرکز است.")
        return res

    # طراحی جفت سخت‌کننده اتکایی تمام‌عمق دوطرف جان
    b_st = max(0.04, round_down_mm((bf - tw) / 2.0 - 0.010, 5.0))
    # کنترل فشردگی و تنش اتکایی (φ=0.75 * 1.8 * Fy * A_pb)
    t_compact = b_st / (0.56 * math.sqrt(mat.e / fy_p))
    # مساحت اتکایی موثر دو ورق (کسر 15mm پخ گوشه ماهیچه)
    b_bear = max(0.02, b_st - 0.015)
    t_bearing = pu_concentrated_kN / max(1e-6, 2.0 * 0.75 * 1.8 * fy_p * b_bear)
    t_st = snap_plate_thickness_m(
        max(t_compact, t_bearing, 0.010),
        min_t_m=0.010,
        available_mm=params.available_plate_thicknesses_mm, max_t_mm=params.max_plate_thickness_mm
    )
    # جوش سخت‌کننده به جان (۴ خط جوش عمودی)
    fr_weld = pu_concentrated_kN / (4.0 * h_w)
    aw_st, _, _, _ = select_fillet_weld_size(fr_weld, t_st, tw, fue, min_override_m=0.006)

    res.stiffener_width_each_mm = round(b_st * 1000.0, 1)
    res.stiffener_thickness_mm = round(t_st * 1000.0, 1)
    res.stiffener_weld_mm = round(aw_st * 1000.0, 1)
    res.checks.append(
        CheckItem(
            "مقاومت اتکایی جفت سخت‌کننده", "10-2-9-8",
            pu_concentrated_kN, 2.0 * 0.75 * 1.8 * fy_p * b_bear * t_st, "kN",
            f"2x PL {b_st*1000:.0f}x{t_st*1000:.0f}mm (aw={aw_st*1000:.0f}mm)",
        )
    )
    res.notes.append(
        f"نصب جفت سخت‌کننده اتکایی تمام‌عمق {b_st*1000:.0f}×{t_st*1000:.0f}mm با جوش گوشه {aw_st*1000:.0f}mm در محل بار متمرکز الزامی است."
    )
    return res


def analyze_beam_stiffeners_all(
    snap: StructuralModelSnapshot,
    params: DesignParameters,
    conn_results: Optional[Dict[str, ConnectionDesignResult]] = None,
    beam_filter: Optional[List[str]] = None,
) -> List[BeamWebReinforcementResult]:
    """اسکن خودکار همه تیرهای مدل (یا زیرمجموعه انتخابی) برای تشخیص نیاز به سخت‌کننده عرضی یا ورق مضاعف."""
    results: List[BeamWebReinforcementResult] = []
    fset = set(beam_filter) if beam_filter is not None else None

    for bname, bm in snap.beams.items():
        if fset is not None and bname not in fset:
            continue
        if bm.section is None or not bm.section.is_valid_geometry or bm.section.tf <= 1e-4 or bm.section.tw <= 1e-4:
            continue
        if bm.section.shape_family not in ("I", "CHANNEL", "DOUBLE_I"):
            continue

        cr = conn_results.get(bname) if conn_results else None
        if cr is not None:
            # همواره برش ظرفیتی واقعی برای خودِ همین تیر محاسبه شود (نه کپی Vf تیر کوتاهِ حاکمِ تیپ از Typifier!)
            try:
                ct_u = (getattr(cr, "conn_type", "") or "").upper()
                sh_m = float(getattr(cr, "sh_m", 0.0) or 0.0)
                ze_ov = None
                if ct_u == "RBS":
                    c_m = float((getattr(cr, "geometry", None) or {}).get("c_mm", 0.0) or 0.0) / 1000.0
                    ze_ov = max(1e-6, bm.section.z33 - 2.0 * c_m * bm.section.tf * (bm.section.d - bm.section.tf))
                dem_self = compute_beam_seismic_demands(
                    bm,
                    params,
                    sh_m=sh_m,
                    ductility=getattr(cr, "ductility", None) or "SMF",
                    ze_override=ze_ov,
                    is_wuf_w=(ct_u == "TREE_SPLICE"),
                )
                vu = float(dem_self.vf)
            except Exception:
                vu = float((cr.demands or {}).get("Vf_kN", bm.vu_max_gravity))
            phi_v = 1.0
        else:
            vu = bm.vu_max_gravity
            phi_v = 0.9

        results.append(check_beam_shear_reinforcement(bm, params, vu_demand_kN=vu, phi_v=phi_v))
    return results