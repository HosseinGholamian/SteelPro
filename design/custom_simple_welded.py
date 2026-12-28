# -*- coding: utf-8 -*-
"""
design/custom_simple_welded.py
فاز ۷-۴: تیپ‌ساز و کنترلر دقیق اتصالات مفصلی جوشی (SIMPLE_WELDED):
  • پشتیبانی کامل از هر ۶ زیرتیپ موجود در design/simple_welded.py:
      - SIMPLE_2L (نبشی دوبل جان): ساق، ضخامت، طول L، گپ، عرض جوش افقی b_hor، بعد جوش A (سمت تیر) و B (سمت تکیه‌گاه) و برگشت
      - SIMPLE_1L (نبشی تک جان): ساق، ضخامت، طول L، گپ، b_hor، awA، awB و طول برگشت b_ret
      - SIMPLE_TEE / SIMPLE_SKEW_TEE (سپری جان عمود و مورب): bf, tf, ts, stem_len, L, gap, b_hor, awA, awB, aw_stem_flange، زاویه مورب
      - SIMPLE_SEAT (نشیمن تقویت‌نشده): ساق نبشی، ضخامت، طول نشیمن L_seat، گپ، جوش ستون aw_col و نبشی مهار بالا
      - SIMPLE_STIFF_SEAT (نشیمن تقویت‌شده ذوزنقه‌ای): عرض/عمق/ضخامت ورق نشیمن، تعداد سخت‌کننده (۱ یا ۲)، ارتفاع و ضخامت سخت‌کننده، جوش ستون aw_col و مهار بالا
  • هم‌ترازی ۱۰۰٪ با هسته اصلی design/simple_welded.py:
      - استفاده مستقیم از توابع محاسباتی و کنترلر اصلی (_calc_c_weld_props, _weld_cap_N_mm, _fillet_weld_limits_mm,
        _calc_bearing_length_N_mm, _calc_block_shear_coped_kN, _design_beam_bearing_stiffeners,
        design_simple_welded_connection و verify_fixed_simple_design_on_member)
      - استخراج دقیق تقاضا و تکیه‌گاه‌های واقعی انتهاهای I/J از grouping/simple_typifier.py (detect_all_pinned_beam_ends)
  • تزریق مستقیم به SimpleTypificationSummary پروژه (self.simple_summary) جهت خروجی بی‌واسطه DXF، Word، BOM و Tekla
"""

from __future__ import annotations

import copy
import math
from typing import Any, Dict, List, Optional, Tuple

from config.project_config import DesignParameters
from core.custom_types import CustomTypeRegistry, CustomTypeSpec
from core.models import BeamData, StructuralModelSnapshot
from design.base import CheckItem
from design.simple_welded import (
    SimpleConnectionDemand,
    SimpleWeldedConfig,
    SimpleWeldedResult,
    _calc_bearing_length_N_mm,
    _calc_block_shear_coped_kN,
    _calc_c_weld_props,
    _design_beam_bearing_stiffeners,
    _fillet_weld_limits_mm,
    _weld_cap_N_mm,
    design_simple_welded_connection,
    verify_fixed_simple_design_on_member,
)
from grouping.simple_typifier import (
    SimpleTypeGroup,
    SimpleTypificationSummary,
    SimpleWeldedTypifier,
    detect_all_pinned_beam_ends,
)

_SUBTYPE_TITLES_FA: Dict[str, str] = {
    "SIMPLE_2L": "اتصال مفصلی جوشی با نبشی دوبل جان (2L)",
    "SIMPLE_1L": "اتصال مفصلی جوشی با نبشی تک جان (1L)",
    "SIMPLE_TEE": "اتصال مفصلی جوشی با سپری جان (Tee)",
    "SIMPLE_SKEW_TEE": "اتصال مفصلی جوشی با سپری مورب جان (Skew Tee)",
    "SIMPLE_SEAT": "اتصال مفصلی با نبشی نشیمن تقویت‌نشده",
    "SIMPLE_STIFF_SEAT": "اتصال مفصلی با نشیمن تقویت‌شده ذوزنقه‌ای",
}

_ELECTRODE_FUE: Dict[str, float] = {
    "E60": 415.0,
    "E70": 490.0,
    "E80": 550.0,
}


def _r5(v: float, lo: float = 0.0) -> float:
    return max(lo, round(float(v) / 5.0) * 5.0)


def _is_valid_steel_beam(b: BeamData) -> bool:
    s = b.section
    return bool(
        s is not None
        and getattr(s, "is_valid_geometry", False)
        and float(s.tf or 0.0) > 1e-4
        and float(s.tw or 0.0) > 1e-4
        and float(s.d or 0.0) > 2.0 * float(s.tf or 0.0) + 0.01
    )


def default_simple_welded_spec(
    sub_type: str = "SIMPLE_2L",
    d_mm: float = 240.0,
    bf_mm: float = 120.0,
    tf_mm: float = 9.8,
    tw_mm: float = 6.2,
) -> Dict[str, Any]:
    """مشخصات اولیه تمیز برای هر ۶ زیرتیپ مفصلی جوشی متناسب با مقطع تیر مرجع."""
    st = str(sub_type or "SIMPLE_2L").strip().upper()
    if st not in _SUBTYPE_TITLES_FA:
        st = "SIMPLE_2L"
    d = max(120.0, float(d_mm or 240.0))
    bf = max(65.0, float(bf_mm or 120.0))
    tf = max(5.0, float(tf_mm or 9.8))
    tw = max(4.0, float(tw_mm or 6.2))
    L_def = max(100.0, min(d - 2.0 * tf - 35.0, _r5(0.68 * d, 100.0)))

    common: Dict[str, Any] = {
        "sub_type": st,
        "steel_grade": "ST37",
        "electrode": "E70",
        "gap_mm": 12.0,
        "apply_ends": "PINNED_ONLY",     # PINNED_ONLY | BOTH | I | J
        "demand_mode": "ETABS",          # ETABS | DIRECT
        "direct_Vu_kN": round(max(40.0, 0.25 * 0.60 * 240.0 * d * tw / 1000.0), 1),
    }

    if st == "SIMPLE_2L":
        leg = 80.0 if d >= 220.0 else 70.0
        common.update({
            "leg_mm": leg,
            "t_mm": 8.0,
            "L_mm": L_def,
            "b_hor_mm": max(45.0, leg - 12.0),
            "awA_mm": 5.0,
            "awB_mm": 6.0,
            "return_c_mm": 12.0,
        })
    elif st == "SIMPLE_1L":
        leg = 80.0 if d >= 220.0 else 70.0
        common.update({
            "leg_mm": leg,
            "t_mm": 8.0,
            "L_mm": L_def,
            "b_hor_mm": max(45.0, leg - 12.0),
            "awA_mm": 5.0,
            "awB_mm": 6.0,
            "return_b_mm": 16.0,
        })
    elif st in ("SIMPLE_TEE", "SIMPLE_SKEW_TEE"):
        common.update({
            "bf_mm": 100.0,
            "tf_mm": 10.0,
            "ts_mm": 10.0,
            "stem_len_mm": 110.0 if st == "SIMPLE_SKEW_TEE" else 90.0,
            "L_mm": L_def,
            "b_hor_mm": 65.0,
            "awA_mm": 5.0,
            "awB_mm": 6.0,
            "return_c_mm": 12.0,
            "aw_stem_flange_mm": 6.0,
            "skew_angle_deg": 20.0 if st == "SIMPLE_SKEW_TEE" else 0.0,
        })
    elif st == "SIMPLE_SEAT":
        common.update({
            "leg_mm": 120.0,
            "t_mm": 12.0,
            "r1_mm": 13.0,
            "L_seat_mm": _r5(bf + 50.0, 150.0),
            "aw_col_mm": 6.0,
            "return_c_mm": 12.0,
            "top_angle": "L60x6",
            "aw_fix_mm": 5.0,
            "fix_len_mm": 50.0,
        })
    else:
        # SIMPLE_STIFF_SEAT
        common.update({
            "w_seat_mm": _r5(bf + 60.0, 180.0),
            "bs_mm": 180.0,
            "tp_mm": 15.0,
            "n_stiffeners": 1,
            "hs_mm": 250.0,
            "ts_mm": 15.0,
            "aw_col_mm": 6.0,
            "top_angle": "L60x6",
            "aw_fix_mm": 6.0,
            "fix_len_mm": 100.0,
        })

    return common


def normalize_simple_welded_spec(
    raw: Optional[Dict[str, Any]],
    sub_type: str = "SIMPLE_2L",
    d_mm: float = 240.0,
    bf_mm: float = 120.0,
    tf_mm: float = 9.8,
    tw_mm: float = 6.2,
) -> Dict[str, Any]:
    st = str(sub_type or (raw.get("sub_type") if isinstance(raw, dict) else "SIMPLE_2L") or "SIMPLE_2L").strip().upper()
    if st not in _SUBTYPE_TITLES_FA:
        st = "SIMPLE_2L"
    out = default_simple_welded_spec(st, d_mm, bf_mm, tf_mm, tw_mm)
    if not raw or not isinstance(raw, dict):
        return out

    str_keys = ("steel_grade", "electrode", "apply_ends", "demand_mode", "top_angle")
    int_keys = ("n_stiffeners",)

    for k, v in raw.items():
        if k not in out or v is None or v == "":
            continue
        if k in str_keys:
            out[k] = str(v).strip().upper()
        elif k in int_keys:
            try:
                out[k] = max(1, min(2, int(float(v))))
            except Exception:
                pass
        else:
            try:
                out[k] = max(0.0, float(v))
            except Exception:
                pass

    out["sub_type"] = st
    return out


def _build_fallback_demand_for_beam_end(bm: BeamData, end_tag: str, gap_mm: float = 12.0) -> SimpleConnectionDemand:
    """ساخت تقاضای استاندارد برای انتهایی که در ETABS مفصل نبوده اما مهندس دستی انتخابش کرده است."""
    sec = bm.section
    assert sec is not None
    mat = bm.material
    fy_mpa = (mat.fy / 1000.0) if (mat and mat.fy > 1e3) else 240.0
    fu_mpa = (mat.fu / 1000.0) if (mat and mat.fu > 1e3) else 370.0
    d_mm = sec.d * 1000.0
    bf_mm = (sec.bf if sec.bf > 0 else 0.5 * sec.d) * 1000.0
    tf_mm = max(5.0, sec.tf * 1000.0)
    tw_mm = max(4.0, sec.tw * 1000.0)
    k_mm = tf_mm + 12.0
    vu_etabs = float(bm.vu_lrfd_i if end_tag == "I" else bm.vu_lrfd_j) or float(bm.vu_max_gravity or 0.0)
    if vu_etabs <= 1.0:
        vu_etabs = max(40.0, 0.35 * 0.60 * fy_mpa * d_mm * tw_mm / 1000.0)
    return SimpleConnectionDemand(
        beam_name=bm.name, beam_label=bm.label, story=bm.story, end_tag=end_tag,
        beam_section=bm.section_name, d_mm=d_mm, bf_mm=bf_mm, tf_mm=tf_mm, tw_mm=tw_mm, k_mm=k_mm,
        fy_b_mpa=fy_mpa, fu_b_mpa=fu_mpa, e_mpa=200_000.0,
        support_kind="COL_FLANGE", support_name="MANUAL_SUP", support_section="COLUMN",
        support_t_mm=16.0, support_fy_mpa=240.0, support_fu_mpa=370.0,
        support_clear_w_mm=max(160.0, bf_mm + 80.0), support_clear_h_mm=max(d_mm, 300.0),
        ru_kN=round(vu_etabs, 1), demand_source="ETABS (انتهای دستی)",
    )


def _collect_demands_for_custom_type(
    snap: StructuralModelSnapshot,
    custom_type: CustomTypeSpec,
    spec: Dict[str, Any],
) -> Tuple[List[SimpleConnectionDemand], List[str]]:
    """استخراج تقاضاهای واقعی ETABS (تکیه‌گاه، برش، Cope، زاویه مورب و دوطرفه بودن جان) برای اعضای منتسب به تیپ."""
    all_found = [snap.beams[bid] for bid in (custom_type.member_ids or []) if bid in snap.beams]
    valid_bms = [b for b in all_found if _is_valid_steel_beam(b)]
    skipped = [f"{b.label}({b.section_name})" for b in all_found if not _is_valid_steel_beam(b)]
    if not valid_bms:
        if skipped:
            raise ValueError(
                f"اعضای منتسب به تیپ «{custom_type.type_id}» تیر بتنی/غیرفولادی هستند ({', '.join(skipped[:5])}). "
                "لطفاً تیرهای فولادی را انتخاب کنید."
            )
        raise ValueError(f"هیچ تیر فولادی معتبری به تیپ «{custom_type.type_id}» منتسب نشده است.")

    cfg = SimpleWeldedConfig(
        steel_grade=str(spec.get("steel_grade", "ST37")),
        electrode=str(spec.get("electrode", "E70")),
        gap_mm=float(spec.get("gap_mm", 12.0)),
    )
    all_pinned = detect_all_pinned_beam_ends(snap, cfg)
    pinned_by_key: Dict[Tuple[str, str], SimpleConnectionDemand] = {
        (d.beam_name, d.end_tag): d for d in all_pinned
    }

    apply_ends = str(spec.get("apply_ends", "PINNED_ONLY")).upper()
    direct_mode = (str(spec.get("demand_mode", "ETABS")).upper() == "DIRECT")
    direct_vu = max(5.0, float(spec.get("direct_Vu_kN", 80.0) or 80.0))

    dems_out: List[SimpleConnectionDemand] = []
    for bm in valid_bms:
        if apply_ends == "I":
            tags = ("I",)
        elif apply_ends == "J":
            tags = ("J",)
        elif apply_ends == "BOTH":
            tags = ("I", "J")
        else:
            # PINNED_ONLY: اول انتهاهای مفصلی واقعی؛ اگر هیچ‌کدام مفصلی نبود هر دو سر با یادداشت دستی
            p_tags = [t for t in ("I", "J") if (bm.name, t) in pinned_by_key]
            tags = tuple(p_tags) if p_tags else ("I", "J")

        for et in tags:
            dm = copy.deepcopy(pinned_by_key.get((bm.name, et)) or _build_fallback_demand_for_beam_end(bm, et, cfg.gap_mm))
            if direct_mode:
                dm.ru_kN = direct_vu
                dm.demand_source = f"نیروی مستقیم ({direct_vu:.1f} kN)"
            dems_out.append(dm)

    return dems_out, skipped


def build_fixed_simple_welded_result(
    dem: SimpleConnectionDemand,
    spec: Dict[str, Any],
    type_id: str = "",
) -> SimpleWeldedResult:
    """
    ساخت SimpleWeldedResult کامل و کنترل کامل آیین‌نامه‌ای برای یک هندسه و جوش ثابتِ ورودی مهندس،
    با استفاده مستقیم از توابع محاسباتی design/simple_welded.py (هم‌تراز ۱۰۰٪ با طراح اصلی).
    """
    ct = str(spec.get("sub_type", "SIMPLE_2L")).upper()
    el = str(spec.get("electrode", "E70")).upper()
    fue = _ELECTRODE_FUE.get(el, 490.0)
    st_g = str(spec.get("steel_grade", "ST37")).upper()
    fy_c = 360.0 if "52" in st_g else 240.0
    fu_c = 520.0 if "52" in st_g else 370.0
    gap = max(6.0, float(spec.get("gap_mm", 12.0)))
    ru = max(1.0, float(dem.ru_kN))

    checks: List[CheckItem] = []
    warns: List[str] = []
    geom: Dict[str, Any] = {}
    calcs: Dict[str, Any] = {}
    bom: List[Dict[str, Any]] = []
    primary_spec = ""
    weld_spec = ""

    if abs(dem.skew_angle_deg) > 4.0 and ct != "SIMPLE_SKEW_TEE":
        warns.append(f"تیر دارای زاویه مورب {dem.skew_angle_deg:.1f}° است؛ استفاده از سپری مورب (SIMPLE_SKEW_TEE) توصیه می‌شود.")

    if ct in ("SIMPLE_2L", "SIMPLE_1L"):
        is_2l = (ct == "SIMPLE_2L")
        leg = max(50.0, float(spec["leg_mm"]))
        t_a = max(5.0, float(spec["t_mm"]))
        L_mm = max(70.0, float(spec["L_mm"]))
        b_hor = max(25.0, min(leg - 5.0, float(spec["b_hor_mm"])))
        awA = max(3.0, float(spec["awA_mm"]))
        awB = max(3.0, float(spec["awB_mm"]))
        c_ret = float(spec.get("return_c_mm", 2.0 * awB)) if is_2l else float(spec.get("return_b_mm", 2.0 * awB))

        n_sides = 2.0 if is_2l else 1.0
        vu_side = ru / n_sides

        # ۱) فضای آزاد روی جان تیر
        checks.append(CheckItem(
            "جا شدن طول نبشی روی فضای آزاد جان تیر", "هندسه / اجرایی",
            round(L_mm, 1), round(max(1.0, dem.max_angle_length_mm), 1), "mm",
            passed=(L_mm <= dem.max_angle_length_mm + 2.0),
        ))
        # ۲) برش قائم نبشی
        cap_sh = 0.60 * fy_c * L_mm * t_a / 1000.0
        checks.append(CheckItem("برش قائم ساق نبشی", "10-2-9-4", round(vu_side, 1), round(cap_sh, 1), "kN/angle"))

        # ۳) جوش A روی جان تیر (دقیقاً با _calc_c_weld_props)
        cwA = _calc_c_weld_props(L_mm, b_hor, gap)
        tuA = vu_side * 1000.0 * cwA["e1_mm"]
        fvyA = vu_side * 1000.0 / cwA["Aw_mm"]
        fTxA = tuA * (0.5 * L_mm) / cwA["Jw_mm3"]
        fTyA = tuA * (b_hor - cwA["x_bar_mm"]) / cwA["Jw_mm3"]
        f_ruA = math.hypot(fTxA, fvyA + fTyA)
        cap_wA = _weld_cap_N_mm(awA, fue)
        awA_min, awA_max = _fillet_weld_limits_mm(t_a, dem.tw_mm, is_rolled_toe=True)
        checks.append(CheckItem(f"جوش A روی جان تیر (awA={awA:.0f}mm، L={L_mm:.0f}، b={b_hor:.0f})", "10-2-9-2", round(f_ruA, 2), round(cap_wA, 2), "N/mm", f"e1={cwA['e1_mm']:.1f}mm"))
        checks.append(CheckItem(
            "حدود آیین‌نامه‌ای بعد جوش A", "جدول ۱۰-۲-۹-۱",
            round(awA, 1), round(awA_max, 1), "mm", f"مجاز: {awA_min:.0f}..{awA_max:.1f}mm",
            passed=(awA_min - 0.1 <= awA <= awA_max + 0.1),
        ))

        mult_w = 2.0 if is_2l else 1.0
        cap_web_bm = min(0.60 * dem.fy_b_mpa * dem.tw_mm, 0.45 * dem.fu_b_mpa * dem.tw_mm)
        checks.append(CheckItem("برش فلز پایه جان تیر در امتداد جوش A", "10-2-9-4", round(mult_w * f_ruA, 2), round(cap_web_bm, 2), "N/mm"))

        # ۴) جوش B روی تکیه‌گاه (بلاجت برای 2L و C-نامتقارن برای 1L — دقیقاً مطابق design/simple_welded.py)
        if is_2l:
            e2 = leg
            f_ruB = (ru * 1000.0 / (2.0 * L_mm)) * math.sqrt(1.0 + 12.96 * (e2 ** 2) / (L_mm ** 2))
        else:
            b_ret = c_ret
            aw_len = b_ret + leg + L_mm
            xb_B = (0.5 * b_ret * b_ret + 0.5 * leg * leg) / aw_len
            yb_B = (0.5 * L_mm * L_mm + b_ret * L_mm) / aw_len
            ix_B = (L_mm ** 3) / 12.0 + L_mm * ((0.5 * L_mm - yb_B) ** 2) + b_ret * ((L_mm - yb_B) ** 2) + leg * (yb_B ** 2)
            iy_B = L_mm * (xb_B ** 2) + (b_ret ** 3) / 12.0 + b_ret * ((0.5 * b_ret - xb_B) ** 2) + (leg ** 3) / 12.0 + leg * ((0.5 * leg - xb_B) ** 2)
            jw_B = max(1.0, ix_B + iy_B)
            eB = leg + 0.5 * dem.tw_mm - xb_B
            fvyB = (ru * 1000.0) / aw_len
            tuB = ru * 1000.0 * eB
            f_ruB = max(
                math.hypot(tuB * abs(py - yb_B) / jw_B, fvyB + tuB * (px - xb_B) / jw_B)
                for px, py in ((leg, 0.0), (b_ret, L_mm), (0.0, L_mm), (0.0, 0.0))
            )
        cap_wB = _weld_cap_N_mm(awB, fue)
        awB_min, awB_max = _fillet_weld_limits_mm(t_a, dem.support_t_mm, is_rolled_toe=True)
        checks.append(CheckItem(f"جوش B روی تکیه‌گاه (awB={awB:.0f}mm، L={L_mm:.0f})", "10-2-9-2", round(f_ruB, 2), round(cap_wB, 2), "N/mm"))
        checks.append(CheckItem(
            "حدود آیین‌نامه‌ای بعد جوش B", "جدول ۱۰-۲-۹-۱",
            round(awB, 1), round(awB_max, 1), "mm", f"مجاز: {awB_min:.0f}..{awB_max:.1f}mm",
            passed=(awB_min - 0.1 <= awB <= awB_max + 0.1),
        ))

        sup_mult = 2.0 if (dem.is_two_sided_web and dem.support_kind in ("BEAM_WEB", "COL_WEB")) else 1.0
        cap_sup_bm = min(0.60 * dem.support_fy_mpa * dem.support_t_mm, 0.45 * dem.support_fu_mpa * dem.support_t_mm)
        checks.append(CheckItem("برش فلز پایه تکیه‌گاه در امتداد جوش B", "10-2-9-4", round(sup_mult * f_ruB, 2), round(cap_sup_bm, 2), "N/mm"))

        bs_data = None
        if dem.is_coped_top:
            bs_data = _calc_block_shear_coped_kN(L_mm + 15.0, b_hor, dem.tw_mm, dem.fy_b_mpa, dem.fu_b_mpa)
            checks.append(CheckItem("گسیختگی قالبی جان تیر برش‌خورده (Block Shear)", "10-2-9-4-3", round(ru, 1), round(bs_data["phi_Rn_kN"], 1), "kN"))

        ang_nm = f"L{int(round(leg))}x{int(round(t_a))}"
        primary_spec = f"{'2' if is_2l else '1'}{ang_nm} (L={L_mm:.0f}mm)"
        weld_spec = f"A: aw={awA:.0f}mm (b={b_hor:.0f}) | B: aw={awB:.0f}mm (+Ret {c_ret:.0f}mm)"
        geom = {
            "angle_profile": ang_nm, "leg_mm": leg, "t_mm": t_a, "L_mm": L_mm,
            "gap_mm": gap, "b_hor_mm": b_hor, "awA_mm": awA, "awB_mm": awB,
            ("return_c_mm" if is_2l else "return_b_mm"): c_ret,
            "is_coped_top": dem.is_coped_top, "cope_depth_mm": dem.cope_depth_mm, "cope_length_mm": dem.cope_length_mm,
        }
        calcs = {"weld_A": {**cwA, "f_ru": round(f_ruA, 2)}, "weld_B": {"f_ru": round(f_ruB, 2)}, "block_shear": bs_data}
        wt = round((2 if is_2l else 1) * (2.0 * leg - t_a) * t_a * L_mm * 7.85e-6, 2)
        bom = [{"item": f"Angle {ang_nm}", "qty": 2 if is_2l else 1, "length_mm": L_mm, "weight_kg": wt, "category": "ANGLE"}]

    elif ct in ("SIMPLE_TEE", "SIMPLE_SKEW_TEE"):
        is_skew = (ct == "SIMPLE_SKEW_TEE")
        bf_t = max(70.0, float(spec["bf_mm"]))
        tf_t = max(6.0, float(spec["tf_mm"]))
        ts_t = max(6.0, float(spec["ts_mm"]))
        stem_l = max(65.0, float(spec["stem_len_mm"]))
        L_mm = max(70.0, float(spec["L_mm"]))
        b_hor = max(25.0, min(stem_l - gap, float(spec["b_hor_mm"])))
        awA = max(3.0, float(spec["awA_mm"]))
        awB = max(3.0, float(spec["awB_mm"]))
        c_ret = float(spec.get("return_c_mm", 2.0 * awB))
        aw_sf = max(4.0, float(spec.get("aw_stem_flange_mm", 6.0)))
        skew_deg = float(spec.get("skew_angle_deg", dem.skew_angle_deg)) if is_skew else 0.0
        gap_eff = max(gap, stem_l - b_hor) if is_skew else gap

        checks.append(CheckItem("جا شدن طول سپری روی فضای آزاد جان تیر", "هندسه", round(L_mm, 1), round(max(1.0, dem.max_angle_length_mm), 1), "mm", passed=(L_mm <= dem.max_angle_length_mm + 2.0)))
        checks.append(CheckItem("تسلیم برشی جان سپری (Stem)", "10-2-9-4", round(ru, 1), round(0.60 * fy_c * L_mm * ts_t / 1000.0, 1), "kN"))

        cwA = _calc_c_weld_props(L_mm, b_hor, gap_eff)
        tuA = ru * 1000.0 * cwA["e1_mm"]
        fvyA = ru * 1000.0 / cwA["Aw_mm"]
        fTxA = tuA * (0.5 * L_mm) / cwA["Jw_mm3"]
        fTyA = tuA * (b_hor - cwA["x_bar_mm"]) / cwA["Jw_mm3"]
        f_ruA = math.hypot(fTxA, fvyA + fTyA)
        checks.append(CheckItem(f"جوش A روی جان تیر (awA={awA:.0f}mm)", "10-2-9-2", round(f_ruA, 2), round(_weld_cap_N_mm(awA, fue), 2), "N/mm"))
        checks.append(CheckItem("برش فلز پایه جان تیر", "10-2-9-4", round(f_ruA, 2), round(min(0.60 * dem.fy_b_mpa * dem.tw_mm, 0.45 * dem.fu_b_mpa * dem.tw_mm), 2), "N/mm"))

        f_ruB = (ru * 1000.0) / (2.0 * L_mm)
        checks.append(CheckItem(f"جوش B بال سپری به تکیه‌گاه (awB={awB:.0f}mm)", "10-2-9-2", round(f_ruB, 2), round(_weld_cap_N_mm(awB, fue), 2), "N/mm"))
        t_sup_v = dem.support_t_mm * (1.0 if dem.is_two_sided_web else (2.0 if dem.support_kind in ("BEAM_WEB", "COL_WEB") else 1.0))
        checks.append(CheckItem("برش فلز پایه تکیه‌گاه", "10-2-9-4", round(f_ruB, 2), round(min(0.60 * dem.support_fy_mpa * t_sup_v, 0.45 * dem.support_fu_mpa * t_sup_v), 2), "N/mm"))

        # شرط انعطاف‌پذیری بال سپری (AISC Part 10)
        awB_flex = max(4.0, (0.15 * fy_c * (tf_t ** 2)) / max(1.0, 0.75 * 0.60 * fue * 0.707 * max(10.0, 0.5 * (bf_t - ts_t))))
        if awB > max(awB_flex * 1.35, tf_t):
            warns.append(f"بعد جوش B ({awB:.0f}mm) نسبت به انعطاف‌پذیری بال سپری (tf={tf_t:.0f}mm) بزرگ است؛ ممکن است چرخش مفصلی محدود شود.")

        bs_data = None
        if dem.is_coped_top:
            bs_data = _calc_block_shear_coped_kN(L_mm + 15.0, b_hor, dem.tw_mm, dem.fy_b_mpa, dem.fu_b_mpa)
            checks.append(CheckItem("گسیختگی قالبی (Block Shear)", "10-2-9-4-3", round(ru, 1), round(bs_data["phi_Rn_kN"], 1), "kN"))

        t_nm = f"T-{int(bf_t)}x{int(stem_l)}x{int(tf_t)}/{int(ts_t)}"
        primary_spec = f"{t_nm} (L={L_mm:.0f}mm{f', α={skew_deg:.0f}°' if is_skew else ''})"
        weld_spec = f"A: aw={awA:.0f}mm | B: aw={awB:.0f}mm | Stem-Flange: aw={aw_sf:.0f}mm"
        geom = {
            "tee_profile": t_nm, "is_skew": is_skew, "skew_angle_deg": round(skew_deg, 1),
            "bf_mm": bf_t, "tf_mm": tf_t, "ts_mm": ts_t, "stem_len_mm": stem_l,
            "L_mm": L_mm, "gap_mm": gap, "b_hor_mm": b_hor,
            "awA_mm": awA, "awB_mm": awB, "return_c_mm": c_ret, "aw_stem_flange_mm": aw_sf,
            "is_coped_top": dem.is_coped_top, "cope_depth_mm": dem.cope_depth_mm, "cope_length_mm": dem.cope_length_mm,
        }
        calcs = {"weld_A": {**cwA, "f_ru": round(f_ruA, 2)}, "weld_B": {"f_uB": round(f_ruB, 2)}, "block_shear": bs_data}
        wt = round((bf_t * tf_t + stem_l * ts_t) * L_mm * 7.85e-6, 2)
        bom = [{"item": f"Tee {t_nm}", "qty": 1, "length_mm": L_mm, "weight_kg": wt, "category": "PLATE"}]

    elif ct == "SIMPLE_SEAT":
        leg = max(80.0, float(spec["leg_mm"]))
        t_a = max(6.0, float(spec["t_mm"]))
        r1 = float(spec.get("r1_mm", 13.0))
        L_seat = max(100.0, float(spec["L_seat_mm"]))
        aw_col = max(4.0, float(spec["aw_col_mm"]))
        c_ret = float(spec.get("return_c_mm", 2.0 * aw_col))
        top_ang = str(spec.get("top_angle", "L60x6"))
        aw_fix = float(spec.get("aw_fix_mm", 5.0))
        fix_len = float(spec.get("fix_len_mm", 50.0))

        if dem.support_kind == "BEAM_WEB":
            checks.append(CheckItem("مجاز بودن نشیمن برای تکیه‌گاه تیر اصلی", "اجرایی", 2.0, 1.0, "-", "نبشی نشیمن فقط روی ستون مجاز است", passed=False))

        N_mm, N_y, N_c, N_mode = _calc_bearing_length_N_mm(ru, dem.d_mm, dem.tw_mm, dem.tf_mm, dem.k_mm, dem.fy_b_mpa, dem.e_mpa)
        b_req = max(100.0, N_mm + gap)
        checks.append(CheckItem("طول ساق افقی نشیمن (N + gap)", "10-2-9-8 / AISC P10", round(b_req, 1), round(leg, 1), "mm", f"N={N_mm:.0f}mm ({N_mode})"))
        ef = gap + 0.5 * N_mm
        ec = max(0.0, ef - t_a - r1)
        t_req_v = (ru * 1000.0) / max(1e-6, 0.60 * fy_c * L_seat)
        t_req_m = math.sqrt((4.0 * ru * 1000.0 * ec) / max(1e-6, 0.90 * fy_c * L_seat)) if ec > 0 else 0.0
        checks.append(CheckItem("برش ساق نشیمن", "10-2-9-4", round(t_req_v, 1), round(t_a, 1), "mm"))
        checks.append(CheckItem("خمش ساق نشیمن (ضخامت بحرانی)", "AISC P10", round(t_req_m, 1), round(t_a, 1), "mm", f"ec={ec:.1f}mm"))

        f_ru = (ru * 1000.0 / (2.0 * leg)) * math.sqrt(1.0 + 20.25 * (ef ** 2) / (leg ** 2))
        checks.append(CheckItem(f"جوش نبشی نشیمن به ستون (aw={aw_col:.0f}mm)", "10-2-9-2", round(f_ru, 2), round(_weld_cap_N_mm(aw_col, fue), 2), "N/mm"))
        t_sup_eff = dem.support_t_mm * (1.0 if dem.is_two_sided_web else (2.0 if dem.support_kind == "COL_WEB" else 1.0))
        checks.append(CheckItem("فلز پایه تکیه‌گاه", "10-2-9-4", round(f_ru, 2), round(min(0.60 * dem.support_fy_mpa * t_sup_eff, 0.45 * dem.support_fu_mpa * t_sup_eff), 2), "N/mm"))

        ang_nm = f"L{int(round(leg))}x{int(round(t_a))}"
        primary_spec = f"Seat {ang_nm} (L={L_seat:.0f}mm) + Top {top_ang}"
        weld_spec = f"Col: aw={aw_col:.0f}mm (+Ret {c_ret:.0f}mm) | Fix: aw={aw_fix:.0f}×{fix_len:.0f}mm"
        geom = {
            "seat_angle": ang_nm, "leg_mm": leg, "t_mm": t_a, "r1_mm": r1,
            "L_seat_mm": L_seat, "gap_mm": gap, "N_mm": N_mm, "ef_mm": round(ef, 2),
            "aw_col_mm": aw_col, "return_c_mm": c_ret,
            "top_angle": top_ang, "top_angle_len_mm": min(100.0, max(50.0, dem.bf_mm * 0.5)),
            "aw_fix_mm": aw_fix, "fix_len_mm": fix_len,
        }
        calcs = {"bearing_N": {"N_mm": N_mm, "governing": N_mode}, "weld_col": {"f_ru": round(f_ru, 2)}}
        bom = [{"item": f"Seat Angle {ang_nm}", "qty": 1, "length_mm": L_seat, "weight_kg": round((2 * leg - t_a) * t_a * L_seat * 7.85e-6, 2), "category": "ANGLE"}]

    else:
        # SIMPLE_STIFF_SEAT
        w_seat = max(120.0, float(spec["w_seat_mm"]))
        bs_mm = max(100.0, float(spec["bs_mm"]))
        tp_mm = max(8.0, float(spec["tp_mm"]))
        n_s = max(1, min(2, int(spec.get("n_stiffeners", 1))))
        hs_mm = max(120.0, float(spec["hs_mm"]))
        ts_mm = max(8.0, float(spec["ts_mm"]))
        aw_col = max(4.0, float(spec["aw_col_mm"]))
        top_ang = str(spec.get("top_angle", "L60x6"))
        aw_fix = float(spec.get("aw_fix_mm", 6.0))
        fix_len = float(spec.get("fix_len_mm", 100.0))

        if dem.support_kind == "BEAM_WEB":
            checks.append(CheckItem("مجاز بودن نشیمن تقویت‌شده روی تیر اصلی", "اجرایی", 2.0, 1.0, "-", "نشیمن تقویت‌شده فقط روی ستون مجاز است", passed=False))

        N_mm, N_y, N_c, N_mode = _calc_bearing_length_N_mm(ru, dem.d_mm, dem.tw_mm, dem.tf_mm, dem.k_mm, dem.fy_b_mpa, dem.e_mpa)
        bearing_stiff = _design_beam_bearing_stiffeners(ru, dem, fy_c, fue, [8.0, 10.0, 12.0, 15.0, 18.0, 20.0, 25.0, 30.0]) if (bs_mm < N_mm + gap - 1.0) else None
        es_mm = max(0.5 * bs_mm, bs_mm - 0.5 * min(N_mm, bs_mm - gap))

        # ۱) اتکا و لاغری سخت‌کننده
        ts_bear = (2.8 * ru * 1000.0) / max(1e-6, 1.35 * n_s * bs_mm * fy_c)
        ts_buck = bs_mm / max(1.0, 0.56 * math.sqrt(200_000.0 / fy_c))
        checks.append(CheckItem("مقاومت اتکایی و کمانش موضعی سخت‌کننده", "10-2-9-8 / جدول ۱۰-۲-۲-۱", round(max(ts_bear, ts_buck), 1), round(ts_mm, 1), "mm", f"ts_bear={ts_bear:.1f}, ts_buck={ts_buck:.1f}"))
        checks.append(CheckItem("ضخامت ورق نشیمن (tp ≥ ts یا 12mm)", "AISC P10", round(max(12.0, 0.75 * ts_mm), 1), round(tp_mm, 1), "mm"))

        # ۲) جوش نشیمن و سخت‌کننده به ستون (دقیقاً مطابق معادلات design/simple_welded.py)
        if n_s == 1 and w_seat >= 0.4 * hs_mm + ts_mm:
            ret_each = 0.2 * hs_mm
            aw_len = 2.4 * hs_mm
            sx_w = 0.6 * (hs_mm ** 2)
            f_vy = (ru * 1000.0) / aw_len
            f_bz = (ru * 1000.0 * es_mm) / sx_w
            f_ru = math.hypot(f_vy, f_bz)
            inner_gap, outer_ret = 0.0, ret_each
            weld_model = "AISC 0.2·hs (تک سخت‌کننده)"
        else:
            n_vlines = 2 * n_s
            if n_s == 2:
                inner_gap = round(max(80.0, min(0.50 * w_seat, w_seat - 2.0 * ts_mm - 2.0 * min(0.2 * hs_mm, 60.0))), 1)
                outer_ret = max(20.0, 0.5 * (w_seat - 2.0 * ts_mm - inner_gap))
                h_top_len = 2.0 * outer_ret + inner_gap
            else:
                inner_gap = 0.0
                outer_ret = max(20.0, min(0.2 * hs_mm, 0.5 * (w_seat - ts_mm)))
                h_top_len = 2.0 * outer_ret
            aw_len = h_top_len + n_vlines * hs_mm
            y_bar = (n_vlines * hs_mm * (0.5 * hs_mm)) / aw_len
            ix_w = n_vlines * ((hs_mm ** 3) / 12.0 + hs_mm * ((0.5 * hs_mm - y_bar) ** 2)) + h_top_len * (y_bar ** 2)
            sx_w = ix_w / max(1e-6, y_bar)
            f_vy = (ru * 1000.0) / aw_len
            f_bz = (ru * 1000.0 * es_mm) / sx_w
            f_ru = math.hypot(f_vy, f_bz)
            weld_model = f"محاسبه دقیق خط جوش ({n_s} سخت‌کننده)"

        checks.append(CheckItem(f"جوش اتصال نشیمن و سخت‌کننده به ستون (aw={aw_col:.0f}mm)", "10-2-9-2", round(f_ru, 2), round(_weld_cap_N_mm(aw_col, fue), 2), "N/mm", weld_model))
        checks.append(CheckItem("تسلیم برشی لبه سخت‌کننده (2·f_ru)", "10-2-9-4", round(2.0 * f_ru, 2), round(0.60 * fy_c * ts_mm, 2), "N/mm"))
        sup_mult = 2.0 if (dem.is_two_sided_web and dem.support_kind in ("COL_WEB", "BEAM_WEB")) else 1.0
        checks.append(CheckItem("برش فلز پایه تکیه‌گاه", "10-2-9-4", round(sup_mult * f_ru, 2), round(min(0.60 * dem.support_fy_mpa * dem.support_t_mm, 0.45 * dem.support_fu_mpa * dem.support_t_mm), 2), "N/mm"))

        primary_spec = f"PL{w_seat:.0f}×{bs_mm:.0f}×{tp_mm:.0f} + {n_s}×Stiff({hs_mm:.0f}×{ts_mm:.0f})"
        weld_spec = f"Col/Stiff: aw={aw_col:.0f}mm (2-side) | Fix: aw={aw_fix:.0f}×{fix_len:.0f}mm"
        geom = {
            "w_seat_mm": w_seat, "bs_mm": bs_mm, "tp_mm": tp_mm,
            "n_stiffeners": n_s, "hs_mm": hs_mm, "ts_mm": ts_mm,
            "inner_gap_mm": inner_gap, "outer_ret_mm": round(outer_ret, 1),
            "gap_mm": gap, "N_mm": N_mm, "es_mm": round(es_mm, 1),
            "aw_col_mm": aw_col, "aw_stiff_seat_mm": aw_col,
            "top_angle": top_ang, "top_angle_len_mm": 100.0,
            "aw_fix_mm": aw_fix, "fix_len_mm": fix_len,
            "beam_bearing_stiffeners": bearing_stiff,
        }
        calcs = {"bearing_N": {"N_mm": N_mm, "governing": N_mode}, "weld_col": {"f_ru": round(f_ru, 2), "model": weld_model}}
        bom = [
            {"item": f"Seat PL{w_seat:.0f}×{bs_mm:.0f}×{tp_mm:.0f}", "qty": 1, "length_mm": w_seat, "weight_kg": round(w_seat * bs_mm * tp_mm * 7.85e-6, 2), "category": "PLATE"},
            {"item": f"Stiffener PL{hs_mm:.0f}×{bs_mm:.0f}×{ts_mm:.0f}", "qty": n_s, "length_mm": hs_mm, "weight_kg": round(n_s * 0.72 * bs_mm * hs_mm * ts_mm * 7.85e-6, 2), "category": "PLATE"},
        ]

    return SimpleWeldedResult(
        conn_type=ct,
        conn_title_fa=_SUBTYPE_TITLES_FA.get(ct, ct),
        demand=dem,
        electrode=el,
        fue_mpa=fue,
        steel_grade=st_g,
        fy_conn_mpa=fy_c,
        fu_conn_mpa=fu_c,
        gap_mm=gap,
        primary_spec=primary_spec,
        weld_spec=weld_spec,
        geometry=geom,
        calcs=calcs,
        checks=checks,
        warnings=warns,
        bom_items=bom,
        type_id=type_id,
    )


def evaluate_custom_simple_welded_type(
    snap: StructuralModelSnapshot,
    design_params: DesignParameters,
    custom_type: CustomTypeSpec,
    spec_override: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """کنترل دسته‌ای تیپ دستی مفصلی جوشی روی کل انتهاهای (I/J) تیرهای منتسب‌شده با هسته اصلی design/simple_welded.py."""
    first_bm = next((snap.beams[bid] for bid in (custom_type.member_ids or []) if bid in snap.beams and _is_valid_steel_beam(snap.beams[bid])), None)
    if first_bm is not None and first_bm.section is not None:
        s0 = first_bm.section
        d0, bf0, tf0, tw0 = s0.d * 1000.0, s0.bf * 1000.0, s0.tf * 1000.0, s0.tw * 1000.0
    else:
        d0, bf0, tf0, tw0 = 240.0, 120.0, 9.8, 6.2

    spec = normalize_simple_welded_spec(
        spec_override if spec_override is not None else custom_type.spec,
        sub_type=custom_type.sub_type,
        d_mm=d0, bf_mm=bf0, tf_mm=tf0, tw_mm=tw0,
    )
    demands, skipped_non_steel = _collect_demands_for_custom_type(snap, custom_type, spec)

    # ساخت نتیجه کامل روی انتهای بحرانی و کنترل همه انتهاها با verify_fixed_simple_design_on_member!
    member_results: List[Dict[str, Any]] = []
    gov_res: Optional[SimpleWeldedResult] = None
    gov_score = -1.0
    n_ok = 0
    n_ng = 0

    for dm in demands:
        res_i = build_fixed_simple_welded_result(dm, spec, type_id=custom_type.type_id)
        v_i = verify_fixed_simple_design_on_member(res_i, dm)
        # ترکیب دقیق‌ترین وضعیت بین کنترل کامل CheckItem و verify_fixed_simple_design_on_member
        dcr_i = round(max(float(res_i.max_dcr), float(v_i["dcr"])), 3)
        ok_i = bool(res_i.all_checks_ok) and bool(v_i["is_ok"])
        worst_c = max(res_i.checks, key=lambda c: (0 if c.is_ok else 100.0) + float(c.dcr)) if res_i.checks else None
        gov_txt = v_i["fail_reason"] or (worst_c.name if worst_c else "-")

        if ok_i:
            n_ok += 1
        else:
            n_ng += 1

        member_results.append({
            "end_key": f"{dm.beam_name}@{dm.end_tag}",
            "beam_name": dm.beam_name,
            "beam_label": dm.beam_label,
            "story": dm.story,
            "end_tag": dm.end_tag,
            "section": dm.beam_section,
            "support_kind": dm.support_kind,
            "support_section": dm.support_section,
            "is_coped_top": dm.is_coped_top,
            "ru_kN": round(float(dm.ru_kN), 1),
            "max_dcr": dcr_i,
            "is_ok": ok_i,
            "governing": gov_txt,
        })

        sc = (0.0 if ok_i else 100.0) + dcr_i
        if sc > gov_score:
            gov_score = sc
            gov_res = res_i

    assert gov_res is not None
    audit = {
        "checked_count": len(member_results),
        "ok_count": n_ok,
        "ng_count": n_ng,
        "max_dcr": round(max(m["max_dcr"] for m in member_results), 3),
        "is_ok": (n_ng == 0),
        "governing_end": f"{gov_res.demand.beam_name}@{gov_res.demand.end_tag}",
        "governing_label": f"{gov_res.demand.beam_label}({gov_res.demand.end_tag})",
        "governing_check": (max(gov_res.checks, key=lambda c: (0 if c.is_ok else 100.0) + float(c.dcr)).name if gov_res.checks else "-"),
    }
    custom_type.audit_summary = audit

    warns = (
        ([f"⚠ {len(skipped_non_steel)} تیر غیرفولادی/بتنی نادیده گرفته شد: {', '.join(skipped_non_steel[:6])}"] if skipped_non_steel else [])
        + list(gov_res.warnings or [])
    )

    return {
        "type_id": custom_type.type_id,
        "sub_type": spec["sub_type"],
        "mode": custom_type.mode,
        "spec": spec,
        "audit": audit,
        "member_results": sorted(member_results, key=lambda r: (r["is_ok"], -r["max_dcr"])),
        "governing_checks": [c.to_dict() for c in gov_res.checks],
        "warnings": warns,
        "design_result_obj": gov_res,
        "demands_list": demands,
    }


def seed_simple_welded_spec_from_auto_designer(
    snap: StructuralModelSnapshot,
    design_params: DesignParameters,
    custom_type: CustomTypeSpec,
) -> Dict[str, Any]:
    """اجرای مستقیم طراح اصلی design/simple_welded.py (design_simple_welded_connection) روی پوش بحرانی اعضای تیپ."""
    base_sp = normalize_simple_welded_spec(custom_type.spec, sub_type=custom_type.sub_type)
    demands, _ = _collect_demands_for_custom_type(snap, custom_type, base_sp)
    gov = max(demands, key=lambda d: d.ru_kN)
    env = copy.deepcopy(gov)
    env.ru_kN = max(d.ru_kN for d in demands)
    env.support_t_mm = min(d.support_t_mm for d in demands)
    env.d_mm = min(d.d_mm for d in demands)
    valid_hs = [d.support_clear_h_mm for d in demands if d.support_clear_h_mm >= 60.0]
    if valid_hs and env.support_kind == "BEAM_WEB":
        env.support_clear_h_mm = min(valid_hs)
    env.is_coped_top = any(d.is_coped_top for d in demands)
    env.is_two_sided_web = any(d.is_two_sided_web for d in demands)

    cfg = SimpleWeldedConfig(
        steel_grade=str(base_sp.get("steel_grade", "ST37")),
        electrode=str(base_sp.get("electrode", "E70")),
        gap_mm=float(base_sp.get("gap_mm", 12.0)),
    )
    st = str(custom_type.sub_type or "SIMPLE_2L").upper()
    res = design_simple_welded_connection(env, cfg, conn_type_override=st)
    g = res.geometry or {}
    out = default_simple_welded_spec(st, env.d_mm, env.bf_mm, env.tf_mm, env.tw_mm)
    out.update({
        "steel_grade": res.steel_grade or cfg.steel_grade,
        "electrode": res.electrode or cfg.electrode,
        "gap_mm": float(res.gap_mm or cfg.gap_mm),
        "apply_ends": base_sp.get("apply_ends", "PINNED_ONLY"),
        "demand_mode": base_sp.get("demand_mode", "ETABS"),
        "direct_Vu_kN": round(env.ru_kN, 1),
    })
    for k in list(out.keys()):
        if k in g and g[k] is not None:
            out[k] = g[k]
    return out


def apply_custom_simple_welded_to_summary(
    snap: StructuralModelSnapshot,
    design_params: DesignParameters,
    registry: CustomTypeRegistry,
    existing_summary: Optional[SimpleTypificationSummary] = None,
) -> Tuple[SimpleTypificationSummary, Dict[str, Any]]:
    """
    تزریق تمام تیپ‌های دستی مفصلی جوشی (SIMPLE_WELDED) به SimpleTypificationSummary پروژه (self.simple_summary):
      • هر انتهای (beam@I یا beam@J) منتسب به تیپ دستی از تیپ‌های خودکار قبلی جدا می‌شود تا صفر تکرار در DXF/Word/Tekla باشد.
    """
    sw_customs = [t for t in registry.types.values() if t.category == "SIMPLE_WELDED" and t.member_ids]
    if not sw_customs:
        raise ValueError("هیچ تیپ دستی مفصلی جوشی با تیرهای منتسب‌شده تعریف نشده است.")

    if existing_summary is None:
        summary = SimpleTypificationSummary(config=SimpleWeldedConfig())
    else:
        summary = copy.deepcopy(existing_summary)

    helper_typ = SimpleWeldedTypifier(summary.config)
    custom_groups: List[SimpleTypeGroup] = []
    claimed_ends: set = set()
    applied_info: List[Dict[str, Any]] = []

    for ct in sw_customs:
        ev = evaluate_custom_simple_welded_type(snap, design_params, ct)
        gov_res: SimpleWeldedResult = ev["design_result_obj"]
        dems: List[SimpleConnectionDemand] = ev["demands_list"]
        if ct.mode == "AS_SPECIFIED":
            gov_res.warnings.insert(0, f"تیپ «{ct.type_id}» در حالت قفل ابعاد مصوب (AS_SPECIFIED) برای خروجی مستقیم CAD و Tekla ثبت شده است.")

        end_keys: List[str] = []
        end_tags: List[str] = []
        st_counts: Dict[str, int] = {}
        for dm in dems:
            ek = f"{dm.beam_name}@{dm.end_tag}"
            claimed_ends.add(ek)
            end_keys.append(ek)
            end_tags.append(f"{dm.story}:{dm.beam_label}({dm.end_tag})")
            st_counts[dm.story] = st_counts.get(dm.story, 0) + 1
            summary.end_demands[ek] = dm
            summary.end_to_type_id[ek] = ct.type_id
            summary.beam_to_end_types.setdefault(dm.beam_name, {})[dm.end_tag] = ct.type_id

        rep_dm = gov_res.demand
        grp = SimpleTypeGroup(
            type_id=ct.type_id,
            conn_type=gov_res.conn_type,
            conn_title_fa=gov_res.conn_title_fa,
            beam_section=rep_dm.beam_section,
            support_kind=rep_dm.support_kind,
            is_coped_top=any(d.is_coped_top for d in dems),
            skew_bucket_deg=int(round(max(abs(d.skew_angle_deg) for d in dems) / 5.0) * 5) if dems else 0,
            member_end_keys=end_keys,
            member_tags=end_tags,
            stories=sorted(st_counts.keys()),
            story_counts=st_counts,
            member_audit={
                "total": ev["audit"]["checked_count"],
                "passed": ev["audit"]["ok_count"],
                "failed": ev["audit"]["ng_count"],
                "max_dcr": ev["audit"]["max_dcr"],
                "all_ok": ev["audit"]["is_ok"],
            },
            member_combos=helper_typ._build_member_combos(dems),
            governing_end_key=f"{rep_dm.beam_name}@{rep_dm.end_tag}",
            governing_tag=f"{rep_dm.story}:{rep_dm.beam_label}({rep_dm.end_tag})",
            min_ru_kN=min(d.ru_kN for d in dems),
            max_ru_kN=max(d.ru_kN for d in dems),
            design_result=gov_res,
        )
        custom_groups.append(grp)
        applied_info.append({
            "type_id": ct.type_id,
            "sub_type": gov_res.conn_type,
            "mode": ct.mode,
            "end_count": len(end_keys),
            "max_dcr": ev["audit"]["max_dcr"],
            "is_ok": ev["audit"]["is_ok"],
        })

    custom_tids = {g.type_id for g in custom_groups}
    rem_auto: List[SimpleTypeGroup] = []
    for old_g in (summary.types or []):
        if old_g.type_id in custom_tids:
            continue
        keep_idx = [i for i, ek in enumerate(old_g.member_end_keys) if ek not in claimed_ends]
        if not keep_idx:
            continue
        old_g.member_end_keys = [old_g.member_end_keys[i] for i in keep_idx]
        if len(old_g.member_tags) >= len(keep_idx):
            old_g.member_tags = [old_g.member_tags[i] for i in keep_idx if i < len(old_g.member_tags)]
        st_c: Dict[str, int] = {}
        for ek in old_g.member_end_keys:
            dm_k = summary.end_demands.get(ek)
            if dm_k:
                st_c[dm_k.story] = st_c.get(dm_k.story, 0) + 1
        old_g.story_counts = st_c
        old_g.stories = sorted(st_c.keys())
        rem_auto.append(old_g)

    summary.types = custom_groups + rem_auto
    summary.total_types = len(summary.types)
    summary.passed_types = sum(1 for g in summary.types if g.design_result and g.design_result.all_checks_ok)
    summary.failed_types = summary.total_types - summary.passed_types
    summary.total_pinned_ends = sum(g.end_count for g in summary.types)
    summary.total_beam_to_beam_ends = sum(1 for ek in summary.end_to_type_id if ek in summary.end_demands and summary.end_demands[ek].support_kind == "BEAM_WEB")
    summary.total_beam_to_col_ends = max(0, summary.total_pinned_ends - summary.total_beam_to_beam_ends)

    return summary, {
        "applied_custom_types": applied_info,
        "custom_ends_count": len(claimed_ends),
        "remaining_auto_types": len(rem_auto),
        "total_types": summary.total_types,
        "total_pinned_ends": summary.total_pinned_ends,
    }
