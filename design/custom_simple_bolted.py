# -*- coding: utf-8 -*-
"""
design/custom_simple_bolted.py
فاز ۷-۵: تیپ‌ساز و کنترلر دقیق اتصالات مفصلی پیچی (SIMPLE_BOLTED) هم‌تراز ۱۰۰٪ با design/simple_bolted.py:
  • پشتیبانی کامل از هر ۹ زیرتیپ مفصلی پیچی موجود در پروژه:
      1. BOLT_SHEAR_TAB   (ورق برشی تکی — عمود و مورب)
      2. BOLT_2L_WB       (نبشی دوبل جوشی-پیچی — هر دو حالت پیچ به جان / جوش به جان)
      3. BOLT_2L_ALL      (نبشی دوبل تمام‌پیچی — ۱ یا ۲ ستون پیچ در جان)
      4. BOLT_1L          (نبشی تک پیچی — جوشی به تکیه‌گاه یا تمام‌پیچی)
      5. BOLT_TEE         (سپری پیچی در جان)
      6. BOLT_ENDPLATE    (ورق انتهایی پیچی)
      7. BOLT_SEAT        (نشیمن تقویت‌نشده پیچی/جوشی-پیچی)
      8. BOLT_STIFF_SEAT  (نشیمن تقویت‌شده پیچی با سخت‌کننده ذوزنقه‌ای و ورق جان اختیاری)
      9. BOLT_DBL_PLATE   (دو ورق پیچی دوبرشه به سخت‌کننده جان تیر اصلی — با ابعاد F1, F2, F3, F4)
  • استفاده مستقیم از هسته اصلی design/simple_bolted.py (_bolt_props, _bolt_slip_rn_kN, _bolt_bearing_rn_kN,
    _bolt_tearout_rn_kN, _calc_z_and_znet_mm3, _calc_bolt_group_eccentric, _calc_bolted_block_shear_kN,
    _calc_1l_weld_b_elastic, _weld_cap_N_mm, _max_bolted_length_mm, design_simple_bolted_connection,
    verify_fixed_bolted_design_on_member)
  • تزریق مستقیم به SimpleBoltedTypificationSummary پروژه (self.simple_bolted_summary) جهت خروجی بی‌واسطه DXF، Word، BOM و Tekla
"""

from __future__ import annotations

import copy
import math
from typing import Any, Dict, List, Optional, Tuple

from config.project_config import DesignParameters
from core.custom_types import CustomTypeRegistry, CustomTypeSpec
from core.models import BeamData, StructuralModelSnapshot
from design.base import CheckItem
from design.simple_bolted import (
    BOLTED_CONN_TITLES_FA,
    SimpleBoltedConfig,
    SimpleBoltedResult,
    _bolt_bearing_rn_kN,
    _bolt_props,
    _bolt_slip_rn_kN,
    _bolt_tearout_rn_kN,
    _calc_1l_weld_b_elastic,
    _calc_bolt_group_eccentric,
    _calc_bolted_block_shear_kN,
    _calc_z_and_znet_mm3,
    _max_bolted_length_mm,
    _weld_cap_N_mm,
    design_simple_bolted_connection,
    verify_fixed_bolted_design_on_member,
)
from design.simple_welded import (
    SimpleConnectionDemand,
    SimpleWeldedConfig,
    _calc_bearing_length_N_mm,
    _calc_c_weld_props,
    _design_beam_bearing_stiffeners,
    _fillet_weld_limits_mm,
)
from grouping.simple_bolted_typifier import (
    SimpleBoltedTypeGroup,
    SimpleBoltedTypificationSummary,
    SimpleBoltedTypifier,
)
from grouping.simple_typifier import detect_all_pinned_beam_ends

_BOLTED_SUBTYPES = (
    "BOLT_SHEAR_TAB",
    "BOLT_2L_WB",
    "BOLT_2L_ALL",
    "BOLT_1L",
    "BOLT_TEE",
    "BOLT_ENDPLATE",
    "BOLT_SEAT",
    "BOLT_STIFF_SEAT",
    "BOLT_DBL_PLATE",
)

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


def default_simple_bolted_spec(
    sub_type: str = "BOLT_SHEAR_TAB",
    d_mm: float = 240.0,
    bf_mm: float = 120.0,
    tf_mm: float = 9.8,
    tw_mm: float = 6.2,
) -> Dict[str, Any]:
    """مشخصات اجرایی اولیه برای هر ۹ زیرتیپ مفصلی پیچی متناسب با مقطع تیر مرجع."""
    st = str(sub_type or "BOLT_SHEAR_TAB").strip().upper()
    if st not in _BOLTED_SUBTYPES:
        st = "BOLT_SHEAR_TAB"
    d = max(120.0, float(d_mm or 240.0))
    bf = max(65.0, float(bf_mm or 120.0))
    tf = max(5.0, float(tf_mm or 9.8))
    tw = max(4.0, float(tw_mm or 6.2))
    h_avail = max(120.0, d - 2.0 * tf - 35.0)
    n_rows_def = max(2, min(6, int((h_avail - 70.0) // 65.0) + 1))
    L_def = max(130.0, min(h_avail, (n_rows_def - 1) * 65.0 + 70.0))

    common: Dict[str, Any] = {
        "sub_type": st,
        "steel_grade": "ST37",
        "bolt_grade": "10.9",
        "bolt_behavior": "BEARING_PT",   # BEARING_PT | SLIP_CRITICAL
        "hole_type": "STD",              # STD | SSLT
        "slip_mu": 0.30,
        "threads_excluded": False,
        "electrode": "E70",
        "gap_mm": 15.0,
        "apply_ends": "PINNED_ONLY",     # PINNED_ONLY | BOTH | I | J
        "demand_mode": "ETABS",          # ETABS | DIRECT
        "direct_Vu_kN": round(max(45.0, 0.25 * 0.60 * 240.0 * d * tw / 1000.0), 1),
    }

    if st == "BOLT_SHEAR_TAB":
        common.update({
            "L_mm": _r5(L_def, 130.0),
            "b_pl_mm": 100.0,
            "tp_mm": max(8.0, math.ceil(tw / 2.0) * 2.0),
            "a_mm": 65.0,
            "bolt_name": "M20",
            "n_rows": n_rows_def,
            "n_cols": 1,
            "s_mm": 65.0,
            "s_h_mm": 60.0,
            "le_v_mm": 35.0,
            "le_h_mm": 35.0,
            "aw_sup_mm": 6.0,
            "skew_angle_deg": 0.0,
        })
    elif st == "BOLT_2L_WB":
        common.update({
            "variant": "BOLT_WEB_WELD_SUP",   # BOLT_WEB_WELD_SUP | WELD_WEB_BOLT_SUP
            "leg_mm": 80.0,
            "t_a_mm": 8.0,
            "L_mm": _r5(L_def, 130.0),
            "bolt_name": "M20",
            "n_rows": n_rows_def,
            "s_mm": 65.0,
            "le_v_mm": 35.0,
            "le_h_mm": 35.0,
            "a_mm": 50.0,
            "awB_mm": 6.0,
            "awA_mm": 5.0,
            "b_hor_mm": 65.0,
            "return_c_mm": 12.0,
        })
    elif st == "BOLT_2L_ALL":
        common.update({
            "leg_mm": 90.0,
            "t_a_mm": 8.0,
            "L_mm": _r5(L_def, 130.0),
            "bolt_name": "M20",
            "n_rows": n_rows_def,
            "n_cols_a": 1,
            "s_mm": 65.0,
            "le_v_mm": 35.0,
            "le_h_mm": 35.0,
            "a_mm": 55.0,
        })
    elif st == "BOLT_1L":
        common.update({
            "variant": "BOLT_WEB_WELD_SUP",   # BOLT_WEB_WELD_SUP | ALL_BOLTED
            "leg_mm": 90.0,
            "t_a_mm": 10.0,
            "L_mm": _r5(L_def, 130.0),
            "bolt_name": "M20",
            "n_rows": n_rows_def,
            "s_mm": 65.0,
            "le_v_mm": 35.0,
            "le_h_mm": 35.0,
            "a_mm": 55.0,
            "awB_mm": 6.0,
            "return_c_mm": 16.0,
        })
    elif st == "BOLT_TEE":
        common.update({
            "bf_mm": 110.0,
            "tf_mm": 10.0,
            "ts_mm": 10.0,
            "stem_len_mm": 105.0,
            "L_mm": _r5(L_def, 130.0),
            "bolt_name": "M20",
            "n_rows": n_rows_def,
            "s_mm": 65.0,
            "le_v_mm": 35.0,
            "le_h_mm": 35.0,
            "a_mm": 65.0,
            "awB_mm": 6.0,
            "return_c_mm": 12.0,
        })
    elif st == "BOLT_ENDPLATE":
        b_ep = max(140.0, _r5(max(140.0, bf * 0.90), 140.0))
        common.update({
            "L_mm": _r5(L_def, 130.0),
            "b_ep_mm": b_ep,
            "tp_mm": 10.0,
            "g_mm": min(b_ep - 60.0, 80.0),
            "bolt_name": "M20",
            "n_rows": n_rows_def,
            "s_mm": 65.0,
            "le_v_mm": 35.0,
            "le_h_mm": 35.0,
            "aw_web_mm": 6.0,
        })
    elif st == "BOLT_SEAT":
        common.update({
            "variant": "ALL_BOLTED",          # ALL_BOLTED | WELD_COL_BOLT_BEAM
            "leg_mm": 120.0,
            "t_a_mm": 12.0,
            "L_seat_mm": _r5(bf + 50.0, 150.0),
            "bolt_name": "M20",
            "n_rows_v": 2,
            "s_v_mm": 65.0,
            "le_v_mm": 35.0,
            "aw_col_mm": 6.0,
            "top_angle": "L80x8",
        })
    elif st == "BOLT_STIFF_SEAT":
        common.update({
            "w_seat_mm": _r5(bf + 60.0, 180.0),
            "bs_mm": 180.0,
            "tp_mm": 15.0,
            "n_stiffeners": 1,
            "hs_mm": 250.0,
            "ts_mm": 15.0,
            "aw_col_mm": 6.0,
            "top_angle": "L80x8",
            "include_web_plate": False,
            "web_plate_t_mm": 10.0,
            "web_bolt_name": "M20",
            "web_bolt_count": 3,
        })
    else:
        # BOLT_DBL_PLATE (دو ورق پیچی دوبرشه به سخت‌کننده جان تیر اصلی)
        common.update({
            "h_mm": _r5(L_def, 140.0),
            "b_mm": 175.0,
            "t_mm": 10.0,
            "t_stiff_mm": max(10.0, math.ceil(tw / 2.0) * 2.0),
            "F1_mm": 35.0,
            "F2_mm": 90.0,
            "F3_mm": 35.0,
            "F4_mm": 65.0,
            "bolt_name": "M20",
            "n_bolts_per_col": n_rows_def,
            "aw_stiff_mm": 6.0,
        })

    return common


def normalize_simple_bolted_spec(
    raw: Optional[Dict[str, Any]],
    sub_type: str = "BOLT_SHEAR_TAB",
    d_mm: float = 240.0,
    bf_mm: float = 120.0,
    tf_mm: float = 9.8,
    tw_mm: float = 6.2,
) -> Dict[str, Any]:
    st = str(sub_type or (raw.get("sub_type") if isinstance(raw, dict) else "BOLT_SHEAR_TAB") or "BOLT_SHEAR_TAB").strip().upper()
    if st not in _BOLTED_SUBTYPES:
        st = "BOLT_SHEAR_TAB"
    out = default_simple_bolted_spec(st, d_mm, bf_mm, tf_mm, tw_mm)
    if not raw or not isinstance(raw, dict):
        return out

    str_keys = ("steel_grade", "bolt_grade", "bolt_behavior", "hole_type", "electrode",
                "apply_ends", "demand_mode", "bolt_name", "variant", "top_angle", "web_bolt_name")
    int_keys = ("n_rows", "n_cols", "n_cols_a", "n_rows_v", "n_stiffeners", "web_bolt_count", "n_bolts_per_col")
    bool_keys = ("threads_excluded", "include_web_plate")

    for k, v in raw.items():
        if k not in out or v is None or v == "":
            continue
        if k in bool_keys:
            out[k] = bool(v)
        elif k in str_keys:
            out[k] = str(v).strip().upper()
        elif k in int_keys:
            try:
                out[k] = max(1, int(float(v)))
            except Exception:
                pass
        else:
            try:
                out[k] = max(0.0, float(v))
            except Exception:
                pass

    out["sub_type"] = st
    return out


def _build_fallback_demand(bm: BeamData, end_tag: str) -> SimpleConnectionDemand:
    sec = bm.section
    assert sec is not None
    mat = bm.material
    fy_mpa = (mat.fy / 1000.0) if (mat and mat.fy > 1e3) else 240.0
    fu_mpa = (mat.fu / 1000.0) if (mat and mat.fu > 1e3) else 370.0
    d_mm = sec.d * 1000.0
    bf_mm = (sec.bf if sec.bf > 0 else 0.5 * sec.d) * 1000.0
    tf_mm = max(5.0, sec.tf * 1000.0)
    tw_mm = max(4.0, sec.tw * 1000.0)
    vu = float(bm.vu_lrfd_i if end_tag == "I" else bm.vu_lrfd_j) or float(bm.vu_max_gravity or 0.0)
    if vu <= 1.0:
        vu = max(45.0, 0.35 * 0.60 * fy_mpa * d_mm * tw_mm / 1000.0)
    return SimpleConnectionDemand(
        beam_name=bm.name, beam_label=bm.label, story=bm.story, end_tag=end_tag,
        beam_section=bm.section_name, d_mm=d_mm, bf_mm=bf_mm, tf_mm=tf_mm, tw_mm=tw_mm,
        fy_b_mpa=fy_mpa, fu_b_mpa=fu_mpa, e_mpa=200_000.0,
        support_kind="COL_FLANGE", support_name="MANUAL_SUP", support_section="COLUMN",
        support_t_mm=16.0, support_fy_mpa=240.0, support_fu_mpa=370.0,
        support_clear_w_mm=max(160.0, bf_mm + 80.0), support_clear_h_mm=max(d_mm, 300.0),
        ru_kN=round(vu, 1), demand_source="ETABS (انتهای دستی)",
    )


def _collect_demands_for_bolted_type(
    snap: StructuralModelSnapshot,
    custom_type: CustomTypeSpec,
    spec: Dict[str, Any],
) -> Tuple[List[SimpleConnectionDemand], List[str]]:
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

    w_cfg = SimpleWeldedConfig(
        steel_grade=str(spec.get("steel_grade", "ST37")),
        electrode=str(spec.get("electrode", "E70")),
        gap_mm=float(spec.get("gap_mm", 15.0)),
    )
    all_pinned = detect_all_pinned_beam_ends(snap, w_cfg)
    pinned_map: Dict[Tuple[str, str], SimpleConnectionDemand] = {(d.beam_name, d.end_tag): d for d in all_pinned}

    apply_ends = str(spec.get("apply_ends", "PINNED_ONLY")).upper()
    direct_mode = (str(spec.get("demand_mode", "ETABS")).upper() == "DIRECT")
    direct_vu = max(5.0, float(spec.get("direct_Vu_kN", 90.0) or 90.0))

    dems_out: List[SimpleConnectionDemand] = []
    for bm in valid_bms:
        if apply_ends == "I":
            tags = ("I",)
        elif apply_ends == "J":
            tags = ("J",)
        elif apply_ends == "BOTH":
            tags = ("I", "J")
        else:
            p_tags = [t for t in ("I", "J") if (bm.name, t) in pinned_map]
            tags = tuple(p_tags) if p_tags else ("I", "J")

        for et in tags:
            dm = copy.deepcopy(pinned_map.get((bm.name, et)) or _build_fallback_demand(bm, et))
            if direct_mode:
                dm.ru_kN = direct_vu
                dm.demand_source = f"نیروی مستقیم ({direct_vu:.1f} kN)"
            dems_out.append(dm)

    return dems_out, skipped


def build_fixed_simple_bolted_result(
    dem: SimpleConnectionDemand,
    spec: Dict[str, Any],
    type_id: str = "",
) -> SimpleBoltedResult:
    """
    کنترل کامل آیین‌نامه‌ای یک اتصال مفصلی پیچی با ابعاد/پیچ/جوش ثابت ورودی مهندس،
    با استفاده مستقیم از روابط و توابع اصلی design/simple_bolted.py.
    """
    ct = str(spec.get("sub_type", "BOLT_SHEAR_TAB")).upper()
    st_g = str(spec.get("steel_grade", "ST37")).upper()
    fy_c = 360.0 if "52" in st_g else 240.0
    fu_c = 520.0 if "52" in st_g else 370.0
    b_grd = str(spec.get("bolt_grade", "10.9")).upper()
    b_beh = str(spec.get("bolt_behavior", "BEARING_PT")).upper()
    h_typ = str(spec.get("hole_type", "STD")).upper()
    is_sc = (b_beh == "SLIP_CRITICAL")
    mu_slip = max(0.20, float(spec.get("slip_mu", 0.30) or 0.30))
    phi_slip = 1.00 if h_typ == "STD" else 0.85
    thr_ex = bool(spec.get("threads_excluded", False))
    el = str(spec.get("electrode", "E70")).upper()
    fue = _ELECTRODE_FUE.get(el, 490.0)
    gap = max(8.0, float(spec.get("gap_mm", 15.0)))
    ru = max(1.0, float(dem.ru_kN))

    checks: List[CheckItem] = []
    warns: List[str] = []
    geom: Dict[str, Any] = {}
    calcs: Dict[str, Any] = {}
    bom: List[Dict[str, Any]] = []
    primary_spec = ""
    bolt_spec = ""
    weld_spec = ""

    max_L = _max_bolted_length_mm(dem)

    def _get_bp(bname: str) -> Dict[str, float]:
        return _bolt_props(str(bname or "M20").upper(), b_grd, threads_excluded=thr_ex)

    # ==========================================================================
    # 1) BOLT_SHEAR_TAB (ورق برشی تکی — عمود و مورب)
    # ==========================================================================
    if ct == "BOLT_SHEAR_TAB":
        L_mm = max(90.0, float(spec["L_mm"]))
        b_pl = max(70.0, float(spec["b_pl_mm"]))
        tp = max(6.0, float(spec["tp_mm"]))
        a_mm = max(40.0, float(spec["a_mm"]))
        b_name = str(spec["bolt_name"]).upper()
        bp = _get_bp(b_name)
        d_b, d_h, d_n = bp["d_b"], bp["d_h"], bp["d_n"]
        n_rows = max(2, int(spec["n_rows"]))
        n_cols = max(1, min(2, int(spec.get("n_cols", 1))))
        s_mm = max(2.5 * d_b, float(spec["s_mm"]))
        s_h = max(2.5 * d_b, float(spec.get("s_h_mm", 60.0))) if n_cols == 2 else 0.0
        le_v = max(1.25 * d_b, float(spec["le_v_mm"]))
        le_h = max(1.25 * d_b, float(spec["le_h_mm"]))
        aw_sup = max(4.0, float(spec["aw_sup_mm"]))
        skew_deg = float(spec.get("skew_angle_deg", dem.skew_angle_deg or 0.0))

        is_conv = (n_cols == 1 and n_rows <= 12 and a_mm <= 90.0 and tp <= 0.5 * d_b + 2.0)
        e_ecc = max(0.0, a_mm - 0.5 * (n_rows - 1) * 25.0) if (is_conv and not is_sc) else a_mm
        eg = _calc_bolt_group_eccentric(ru, e_ecc, n_rows, n_cols, s_mm, s_h)
        r_u = eg["r_u_kN"]
        nb_tot = n_rows * n_cols

        checks.append(CheckItem("جا شدن ارتفاع ورق برشی در جان تیر", "هندسه", round(L_mm, 1), round(max_L, 1), "mm", passed=(L_mm <= max_L + 10.0)))
        checks.append(CheckItem(f"برش پیچ‌ها ({nb_tot}×{b_name}-{b_grd})", "10-2-9-3 / AISC J3", round(r_u, 2), round(0.75 * bp["rn_shear_1p_kN"], 2), "kN/bolt", f"e={e_ecc:.0f}mm"))
        if is_sc:
            checks.append(CheckItem("لغزش بحرانی پیچ‌ها", "10-2-9-3-5", round(r_u, 2), round(phi_slip * _bolt_slip_rn_kN(bp["tb_kN"], mu_slip, 1), 2), "kN/bolt"))

        phi_brg_p = 0.75 * _bolt_bearing_rn_kN(d_b, tp, fu_c)
        phi_brg_w = 0.75 * _bolt_bearing_rn_kN(d_b, dem.tw_mm, dem.fu_b_mpa)
        lc_p = min(le_v - 0.5 * d_h, le_h - 0.5 * d_h, s_mm - d_h)
        phi_tear_p = 0.75 * _bolt_tearout_rn_kN(lc_p, tp, fu_c)
        checks.append(CheckItem("لهیدگی و پارگی در ورق برشی", "10-2-9-3", round(r_u, 2), round(min(phi_brg_p, phi_tear_p), 2), "kN/bolt"))
        checks.append(CheckItem("لهیدگی در جان تیر", "10-2-9-3", round(r_u, 2), round(phi_brg_w, 2), "kN/bolt"))

        agv = L_mm * tp
        anv = max(1.0, (L_mm - n_rows * d_n) * tp)
        checks.append(CheckItem("تسلیم برشی ورق برشی", "10-2-9-4", round(ru, 1), round(1.0 * 0.60 * fy_c * agv / 1000.0, 1), "kN"))
        checks.append(CheckItem("گسیختگی برشی ورق برشی", "10-2-9-4", round(ru, 1), round(0.75 * 0.60 * fu_c * anv / 1000.0, 1), "kN"))
        Z_p, Znet_p = _calc_z_and_znet_mm3(L_mm, tp, n_rows, s_mm, d_n)
        mu_p = ru * a_mm / 1000.0
        checks.append(CheckItem("تسلیم و گسیختگی خمشی ورق برشی", "AISC Part 10", round(mu_p, 2), round(min(0.90 * Z_p * fy_c / 1e6, 0.75 * Znet_p * fu_c / 1e6), 2), "kN·m"))

        bs_p = _calc_bolted_block_shear_kN(le_v + (n_rows - 1) * s_mm, n_rows, le_h, n_cols, s_h, tp, d_n, fy_c, fu_c, ubs=(0.5 if n_cols >= 2 else 1.0))
        checks.append(CheckItem("گسیختگی قالبی ورق برشی", "10-2-9-4-3", round(ru, 1), round(bs_p["phi_rn_kN"], 1), "kN"))

        f_v_w = (ru * 1000.0) / (2.0 * L_mm)
        f_b_w = (3.0 * ru * 1000.0 * a_mm) / max(1.0, L_mm ** 2)
        f_ru_w = math.hypot(f_v_w, f_b_w)
        checks.append(CheckItem(f"جوش دوطرفه ورق به تکیه‌گاه (aw={aw_sup:.0f}mm)", "10-2-9-2", round(f_ru_w, 2), round(_weld_cap_N_mm(aw_sup, fue), 2), "N/mm"))
        sup_mult = 2.0 if (dem.is_two_sided_web and dem.support_kind in ("BEAM_WEB", "COL_WEB")) else 1.0
        checks.append(CheckItem("فلز پایه تکیه‌گاه در محل جوش", "10-2-9-4", round(sup_mult * f_ru_w, 2), round(min(0.60 * dem.support_fy_mpa * dem.support_t_mm, 0.45 * dem.support_fu_mpa * dem.support_t_mm), 2), "N/mm"))

        primary_spec = f"PL {L_mm:.0f}×{b_pl:.0f}×{tp:.0f}"
        bolt_spec = f"{nb_tot}×{b_name} ({n_rows}×{n_cols}, {b_grd}-{'SC' if is_sc else 'PT'})"
        weld_spec = f"Sup: 2×aw={aw_sup:.0f}mm ({el})"
        geom = {
            "L_mm": L_mm, "b_pl_mm": b_pl, "tp_mm": tp, "gap_mm": gap,
            "a_mm": a_mm, "e_mm": round(e_ecc, 1), "is_conventional": is_conv, "skew_angle_deg": round(skew_deg, 1),
            "bolt_name": b_name, "d_b_mm": d_b, "d_h_mm": d_h, "d_n_mm": d_n,
            "n_rows": n_rows, "n_cols": n_cols, "n_bolts_a": nb_tot,
            "s_mm": s_mm, "s_h_mm": s_h, "le_v_mm": le_v, "le_h_mm": le_h, "aw_sup_mm": aw_sup,
            "cope_depth_mm": dem.cope_depth_mm if dem.is_coped_top else 0.0,
            "cope_length_mm": dem.cope_length_mm if dem.is_coped_top else 0.0,
        }
        calcs = {"ecc": eg, "f_ru_w_N_mm": round(f_ru_w, 2)}
        bom = [{"item": f"ورق برشی تکی {primary_spec}", "qty": 1, "length_mm": L_mm, "material": st_g}]

    # ==========================================================================
    # 2) BOLT_2L_ALL (نبشی دوبل تمام‌پیچی)
    # ==========================================================================
    elif ct == "BOLT_2L_ALL":
        leg = max(60.0, float(spec["leg_mm"]))
        t_a = max(6.0, float(spec["t_a_mm"]))
        L_mm = max(90.0, float(spec["L_mm"]))
        b_name = str(spec["bolt_name"]).upper()
        bp = _get_bp(b_name)
        d_b, d_h, d_n = bp["d_b"], bp["d_h"], bp["d_n"]
        n_rows = max(2, int(spec["n_rows"]))
        n_cols_a = max(1, min(2, int(spec.get("n_cols_a", 1))))
        s_mm = max(2.5 * d_b, float(spec["s_mm"]))
        le_v = max(1.25 * d_b, float(spec["le_v_mm"]))
        le_h = max(1.25 * d_b, float(spec["le_h_mm"]))
        a_mm = max(35.0, float(spec["a_mm"]))
        nb_a = n_rows * n_cols_a
        nb_b = 2 * n_rows

        eg_a = _calc_bolt_group_eccentric(ru, a_mm, n_rows, n_cols_a, s_mm, s_mm if n_cols_a == 2 else 0.0)
        r_u_a = eg_a["r_u_kN"]
        r_u_b = ru / nb_b

        checks.append(CheckItem("جا شدن طول نبشی در جان تیر", "هندسه", round(L_mm, 1), round(max_L, 1), "mm", passed=(L_mm <= max_L + 10.0)))
        checks.append(CheckItem(f"برش پیچ‌های A جان تیر ({nb_a}×{b_name} دوبرشه)", "10-2-9-3", round(r_u_a, 2), round(0.75 * 2.0 * bp["rn_shear_1p_kN"], 2), "kN/bolt"))
        checks.append(CheckItem(f"برش پیچ‌های B تکیه‌گاه ({nb_b}×{b_name} تک‌برشه)", "10-2-9-3", round(r_u_b, 2), round(0.75 * bp["rn_shear_1p_kN"], 2), "kN/bolt"))
        if is_sc:
            checks.append(CheckItem("لغزش بحرانی پیچ‌های A (دو صفحه)", "10-2-9-3-5", round(r_u_a, 2), round(phi_slip * _bolt_slip_rn_kN(bp["tb_kN"], mu_slip, 2), 2), "kN/bolt"))
            checks.append(CheckItem("لغزش بحرانی پیچ‌های B (تک صفحه)", "10-2-9-3-5", round(r_u_b, 2), round(phi_slip * _bolt_slip_rn_kN(bp["tb_kN"], mu_slip, 1), 2), "kN/bolt"))

        checks.append(CheckItem("لهیدگی جان تیر و نبشی‌ها (A)", "10-2-9-3", round(r_u_a, 2), round(0.75 * min(_bolt_bearing_rn_kN(d_b, dem.tw_mm, dem.fu_b_mpa), 2.0 * _bolt_bearing_rn_kN(d_b, t_a, fu_c)), 2), "kN/bolt"))
        checks.append(CheckItem("لهیدگی نبشی و تکیه‌گاه (B)", "10-2-9-3", round(r_u_b, 2), round(0.75 * _bolt_bearing_rn_kN(d_b, min(t_a, dem.support_t_mm), min(fu_c, dem.support_fu_mpa)), 2), "kN/bolt"))
        checks.append(CheckItem("تسلیم برشی دو نبشی (2L)", "10-2-9-4", round(ru, 1), round(2.0 * 0.60 * fy_c * L_mm * t_a / 1000.0, 1), "kN"))
        checks.append(CheckItem("گسیختگی برشی دو نبشی (2L)", "10-2-9-4", round(ru, 1), round(2.0 * 0.75 * 0.60 * fu_c * max(1.0, L_mm - n_rows * d_n) * t_a / 1000.0, 1), "kN"))
        bs_ang = _calc_bolted_block_shear_kN(le_v + (n_rows - 1) * s_mm, n_rows, le_h, n_cols_a, s_mm if n_cols_a == 2 else 0.0, t_a, d_n, fy_c, fu_c)
        checks.append(CheckItem("گسیختگی قالبی ساق نبشی", "10-2-9-4-3", round(0.5 * ru, 1), round(bs_ang["phi_rn_kN"], 1), "kN/angle"))

        ang_nm = f"L{int(round(leg))}x{int(round(t_a))}"
        primary_spec = f"2{ang_nm} (L={L_mm:.0f}mm)"
        bolt_spec = f"A:{nb_a}×{b_name} | B:{nb_b}×{b_name} ({b_grd})"
        weld_spec = "NONE (ALL-BOLTED)"
        geom = {
            "angle_name": ang_nm, "leg_mm": leg, "t_a_mm": t_a, "L_mm": L_mm, "gap_mm": gap, "variant": "ALL_BOLTED",
            "bolt_name": b_name, "d_b_mm": d_b, "d_h_mm": d_h, "d_n_mm": d_n,
            "n_rows": n_rows, "n_cols_a": n_cols_a, "n_bolts_a": nb_a, "n_bolts_b": nb_b,
            "s_mm": s_mm, "le_v_mm": le_v, "le_h_mm": le_h, "a_mm": a_mm, "e_a_mm": a_mm,
            "cope_depth_mm": dem.cope_depth_mm if dem.is_coped_top else 0.0,
            "cope_length_mm": dem.cope_length_mm if dem.is_coped_top else 0.0,
        }
        calcs = {"ecc_a": eg_a, "block_shear_angle": bs_ang}
        bom = [{"item": f"نبشی دوبل {primary_spec}", "qty": 2, "length_mm": L_mm, "material": st_g}]

    # ==========================================================================
    # 3) BOLT_2L_WB (نبشی دوبل جوشی-پیچی)
    # ==========================================================================
    elif ct == "BOLT_2L_WB":
        variant = str(spec.get("variant", "BOLT_WEB_WELD_SUP")).upper()
        leg = max(60.0, float(spec["leg_mm"]))
        t_a = max(6.0, float(spec["t_a_mm"]))
        L_mm = max(90.0, float(spec["L_mm"]))
        b_name = str(spec["bolt_name"]).upper()
        bp = _get_bp(b_name)
        d_b, d_h, d_n = bp["d_b"], bp["d_h"], bp["d_n"]
        n_rows = max(2, int(spec["n_rows"]))
        s_mm = max(2.5 * d_b, float(spec["s_mm"]))
        le_v = max(1.25 * d_b, float(spec["le_v_mm"]))
        le_h = max(1.25 * d_b, float(spec["le_h_mm"]))
        a_mm = max(35.0, float(spec.get("a_mm", 50.0)))

        checks.append(CheckItem("جا شدن طول نبشی در جان تیر", "هندسه", round(L_mm, 1), round(max_L, 1), "mm", passed=(L_mm <= max_L + 10.0)))
        checks.append(CheckItem("تسلیم برشی دو نبشی (2L)", "10-2-9-4", round(ru, 1), round(2.0 * 0.60 * fy_c * L_mm * t_a / 1000.0, 1), "kN"))
        checks.append(CheckItem("گسیختگی برشی دو نبشی (2L)", "10-2-9-4", round(ru, 1), round(2.0 * 0.75 * 0.60 * fu_c * max(1.0, L_mm - n_rows * d_n) * t_a / 1000.0, 1), "kN"))

        ang_nm = f"L{int(round(leg))}x{int(round(t_a))}"
        geom = {
            "variant": variant, "angle_name": ang_nm, "leg_mm": leg, "t_a_mm": t_a, "L_mm": L_mm, "gap_mm": gap,
            "bolt_name": b_name, "d_b_mm": d_b, "d_h_mm": d_h, "d_n_mm": d_n,
            "n_rows": n_rows, "s_mm": s_mm, "le_v_mm": le_v, "le_h_mm": le_h, "a_mm": a_mm,
        }

        if variant == "WELD_WEB_BOLT_SUP":
            b_hor = max(35.0, float(spec.get("b_hor_mm", leg - gap)))
            awA = max(4.0, float(spec.get("awA_mm", 5.0)))
            cw = _calc_c_weld_props(L_mm, b_hor, gap)
            vu_a_N = 0.5 * ru * 1000.0
            tu_a = vu_a_N * cw["e1_mm"]
            f_ru_a = math.hypot(tu_a * (0.5 * L_mm) / cw["Jw_mm3"], vu_a_N / cw["Aw_mm"] + tu_a * (b_hor - cw["x_bar_mm"]) / cw["Jw_mm3"])
            nb_b = 2 * n_rows
            r_u_b = ru / nb_b
            checks.append(CheckItem(f"جوش C-شکل A به جان تیر (awA={awA:.0f}mm)", "10-2-9-2", round(f_ru_a, 2), round(_weld_cap_N_mm(awA, fue), 2), "N/mm"))
            checks.append(CheckItem("برش فلز پایه جان تیر (دوطرفه)", "10-2-9-4", round(2.0 * f_ru_a, 2), round(min(0.60 * dem.fy_b_mpa * dem.tw_mm, 0.45 * dem.fu_b_mpa * dem.tw_mm), 2), "N/mm"))
            checks.append(CheckItem(f"برش پیچ‌های B تکیه‌گاه ({nb_b}×{b_name})", "10-2-9-3", round(r_u_b, 2), round(0.75 * bp["rn_shear_1p_kN"], 2), "kN/bolt"))
            checks.append(CheckItem("لهیدگی در نبشی/تکیه‌گاه (B)", "10-2-9-3", round(r_u_b, 2), round(0.75 * _bolt_bearing_rn_kN(d_b, min(t_a, dem.support_t_mm), min(fu_c, dem.support_fu_mpa)), 2), "kN/bolt"))
            if is_sc:
                checks.append(CheckItem("لغزش بحرانی پیچ‌های B", "10-2-9-3-5", round(r_u_b, 2), round(phi_slip * _bolt_slip_rn_kN(bp["tb_kN"], mu_slip, 1), 2), "kN/bolt"))
            geom.update({"n_bolts_a": 0, "n_bolts_b": nb_b, "b_hor_mm": b_hor, "awA_mm": awA})
            bolt_spec = f"Sup(B): {nb_b}×{b_name} ({b_grd})"
            weld_spec = f"Web(A): aw={awA:.0f}mm (b={b_hor:.0f})"
        else:
            awB = max(4.0, float(spec.get("awB_mm", 6.0)))
            ret_c = float(spec.get("return_c_mm", 2.0 * awB))
            eg_a = _calc_bolt_group_eccentric(ru, a_mm, n_rows, 1, s_mm)
            r_u_a = eg_a["r_u_kN"]
            f_ru_b = (ru * 1000.0 / (2.0 * L_mm)) * math.sqrt(1.0 + 12.96 * (leg ** 2) / (L_mm ** 2))
            checks.append(CheckItem(f"برش پیچ‌های A جان تیر ({n_rows}×{b_name} دوبرشه)", "10-2-9-3", round(r_u_a, 2), round(0.75 * 2.0 * bp["rn_shear_1p_kN"], 2), "kN/bolt"))
            checks.append(CheckItem("لهیدگی جان تیر و نبشی‌ها (A)", "10-2-9-3", round(r_u_a, 2), round(0.75 * min(_bolt_bearing_rn_kN(d_b, dem.tw_mm, dem.fu_b_mpa), 2.0 * _bolt_bearing_rn_kN(d_b, t_a, fu_c)), 2), "kN/bolt"))
            if is_sc:
                checks.append(CheckItem("لغزش بحرانی پیچ‌های A (دو صفحه)", "10-2-9-3-5", round(r_u_a, 2), round(phi_slip * _bolt_slip_rn_kN(bp["tb_kN"], mu_slip, 2), 2), "kN/bolt"))
            checks.append(CheckItem(f"جوش B به تکیه‌گاه (awB={awB:.0f}mm)", "10-2-9-2", round(f_ru_b, 2), round(_weld_cap_N_mm(awB, fue), 2), "N/mm"))
            sup_mult = 2.0 if (dem.is_two_sided_web and dem.support_kind in ("BEAM_WEB", "COL_WEB")) else 1.0
            checks.append(CheckItem("برش فلز پایه تکیه‌گاه", "10-2-9-4", round(sup_mult * f_ru_b, 2), round(min(0.60 * dem.support_fy_mpa * dem.support_t_mm, 0.45 * dem.support_fu_mpa * dem.support_t_mm), 2), "N/mm"))
            geom.update({"n_bolts_a": n_rows, "n_bolts_b": 0, "awB_mm": awB, "return_c_mm": ret_c})
            bolt_spec = f"Web(A): {n_rows}×{b_name} ({b_grd})"
            weld_spec = f"Sup(B): aw={awB:.0f}mm (+Ret {ret_c:.0f}mm)"

        primary_spec = f"2{ang_nm} (L={L_mm:.0f}mm)"
        bom = [{"item": f"نبشی دوبل {primary_spec}", "qty": 2, "length_mm": L_mm, "material": st_g}]

    # ==========================================================================
    # 4) BOLT_1L (نبشی تک پیچی)
    # ==========================================================================
    elif ct == "BOLT_1L":
        variant = str(spec.get("variant", "BOLT_WEB_WELD_SUP")).upper()
        leg = max(60.0, float(spec["leg_mm"]))
        t_a = max(6.0, float(spec["t_a_mm"]))
        L_mm = max(90.0, float(spec["L_mm"]))
        b_name = str(spec["bolt_name"]).upper()
        bp = _get_bp(b_name)
        d_b, d_h, d_n = bp["d_b"], bp["d_h"], bp["d_n"]
        n_rows = max(2, int(spec["n_rows"]))
        s_mm = max(2.5 * d_b, float(spec["s_mm"]))
        le_v = max(1.25 * d_b, float(spec["le_v_mm"]))
        le_h = max(1.25 * d_b, float(spec["le_h_mm"]))
        a_mm = max(35.0, float(spec.get("a_mm", 55.0)))

        eg_a = _calc_bolt_group_eccentric(ru, a_mm, n_rows, 1, s_mm)
        r_u_a = eg_a["r_u_kN"]
        checks.append(CheckItem("جا شدن طول نبشی در جان تیر", "هندسه", round(L_mm, 1), round(max_L, 1), "mm", passed=(L_mm <= max_L + 10.0)))
        checks.append(CheckItem(f"برش و پیچش پیچ‌های A ({n_rows}×{b_name} تک‌برشه)", "10-2-9-3", round(r_u_a, 2), round(0.75 * bp["rn_shear_1p_kN"], 2), "kN/bolt"))
        checks.append(CheckItem("لهیدگی جان تیر و نبشی (A)", "10-2-9-3", round(r_u_a, 2), round(0.75 * min(_bolt_bearing_rn_kN(d_b, dem.tw_mm, dem.fu_b_mpa), _bolt_bearing_rn_kN(d_b, t_a, fu_c)), 2), "kN/bolt"))
        checks.append(CheckItem("تسلیم و گسیختگی برشی نبشی تک (1L)", "10-2-9-4", round(ru, 1), round(min(0.60 * fy_c * L_mm * t_a, 0.75 * 0.60 * fu_c * max(1.0, L_mm - n_rows * d_n) * t_a) / 1000.0, 1), "kN"))
        if is_sc:
            checks.append(CheckItem("لغزش بحرانی پیچ‌های A", "10-2-9-3-5", round(r_u_a, 2), round(phi_slip * _bolt_slip_rn_kN(bp["tb_kN"], mu_slip, 1), 2), "kN/bolt"))

        ang_nm = f"L{int(round(leg))}x{int(round(t_a))}"
        geom = {
            "variant": variant, "angle_name": ang_nm, "leg_mm": leg, "t_a_mm": t_a, "L_mm": L_mm, "gap_mm": gap,
            "bolt_name": b_name, "d_b_mm": d_b, "d_h_mm": d_h, "d_n_mm": d_n,
            "n_rows": n_rows, "n_bolts_a": n_rows, "s_mm": s_mm, "le_v_mm": le_v, "le_h_mm": le_h, "a_mm": a_mm,
        }

        if variant == "ALL_BOLTED":
            e_b = (leg - le_h) + 0.5 * dem.tw_mm
            eg_b = _calc_bolt_group_eccentric(ru, e_b, n_rows, 1, s_mm)
            r_u_b = eg_b["r_u_kN"]
            checks.append(CheckItem(f"برش و پیچش پیچ‌های B تکیه‌گاه ({n_rows}×{b_name})", "10-2-9-3", round(r_u_b, 2), round(0.75 * bp["rn_shear_1p_kN"], 2), "kN/bolt"))
            checks.append(CheckItem("لهیدگی در تکیه‌گاه/نبشی (B)", "10-2-9-3", round(r_u_b, 2), round(0.75 * _bolt_bearing_rn_kN(d_b, min(t_a, dem.support_t_mm), min(fu_c, dem.support_fu_mpa)), 2), "kN/bolt"))
            geom.update({"n_bolts_b": n_rows, "e_b_mm": round(e_b, 1)})
            bolt_spec = f"A:{n_rows}×{b_name} | B:{n_rows}×{b_name} ({b_grd})"
            weld_spec = "NONE (ALL-BOLTED)"
        else:
            awB = max(4.0, float(spec.get("awB_mm", 6.0)))
            c_ret = float(spec.get("return_c_mm", 2.5 * awB))
            wb_el = _calc_1l_weld_b_elastic(L_mm, leg, c_ret, dem.tw_mm, ru)
            f_ru_b = wb_el["f_ru_N_mm"]
            checks.append(CheckItem(f"جوش B به تکیه‌گاه (۳وجهی الاستیک، awB={awB:.0f}mm)", "10-2-9-2", round(f_ru_b, 2), round(_weld_cap_N_mm(awB, fue), 2), "N/mm"))
            t_bm = min(t_a, dem.support_t_mm / (2.0 if dem.is_two_sided_web else 1.0))
            checks.append(CheckItem("فلز پایه تکیه‌گاه/نبشی در جوش B", "10-2-9-4", round(f_ru_b, 2), round(min(0.60 * fy_c * t_bm, 0.45 * fu_c * t_bm), 2), "N/mm"))
            geom.update({"n_bolts_b": 0, "awB_mm": awB, "return_c_mm": c_ret})
            bolt_spec = f"Web(A): {n_rows}×{b_name} ({b_grd})"
            weld_spec = f"Sup(B): aw={awB:.0f}mm (+Ret {c_ret:.0f}mm)"

        primary_spec = f"1{ang_nm} (L={L_mm:.0f}mm)"
        bom = [{"item": f"نبشی تک {primary_spec}", "qty": 1, "length_mm": L_mm, "material": st_g}]

    # ==========================================================================
    # 5) BOLT_TEE (سپری پیچی در جان)
    # ==========================================================================
    elif ct == "BOLT_TEE":
        bf_t = max(70.0, float(spec["bf_mm"]))
        tf_t = max(6.0, float(spec["tf_mm"]))
        ts_t = max(6.0, float(spec["ts_mm"]))
        stem_l = max(70.0, float(spec["stem_len_mm"]))
        L_mm = max(90.0, float(spec["L_mm"]))
        b_name = str(spec["bolt_name"]).upper()
        bp = _get_bp(b_name)
        d_b, d_h, d_n = bp["d_b"], bp["d_h"], bp["d_n"]
        n_rows = max(2, int(spec["n_rows"]))
        s_mm = max(2.5 * d_b, float(spec["s_mm"]))
        le_v = max(1.25 * d_b, float(spec["le_v_mm"]))
        le_h = max(1.25 * d_b, float(spec["le_h_mm"]))
        a_mm = max(40.0, float(spec.get("a_mm", 0.60 * stem_l)))
        awB = max(4.0, float(spec.get("awB_mm", 6.0)))
        ret_c = float(spec.get("return_c_mm", 2.0 * awB))

        eg = _calc_bolt_group_eccentric(ru, a_mm, n_rows, 1, s_mm)
        r_u = eg["r_u_kN"]
        checks.append(CheckItem("جا شدن طول سپری در جان تیر", "هندسه", round(L_mm, 1), round(max_L, 1), "mm", passed=(L_mm <= max_L + 10.0)))
        checks.append(CheckItem(f"برش پیچ‌های جان ({n_rows}×{b_name})", "10-2-9-3", round(r_u, 2), round(0.75 * bp["rn_shear_1p_kN"], 2), "kN/bolt"))
        checks.append(CheckItem("لهیدگی جان تیر و جان سپری", "10-2-9-3", round(r_u, 2), round(0.75 * min(_bolt_bearing_rn_kN(d_b, dem.tw_mm, dem.fu_b_mpa), _bolt_bearing_rn_kN(d_b, ts_t, fu_c)), 2), "kN/bolt"))
        checks.append(CheckItem("تسلیم و گسیختگی برشی جان سپری", "10-2-9-4", round(ru, 1), round(min(0.60 * fy_c * L_mm * ts_t, 0.75 * 0.60 * fu_c * max(1.0, L_mm - n_rows * d_n) * ts_t) / 1000.0, 1), "kN"))
        Z_s, Znet_s = _calc_z_and_znet_mm3(L_mm, ts_t, n_rows, s_mm, d_n)
        checks.append(CheckItem("خمش جان سپری", "AISC Part 10", round(ru * a_mm / 1000.0, 2), round(min(0.90 * Z_s * fy_c / 1e6, 0.75 * Znet_s * fu_c / 1e6), 2), "kN·m"))
        f_ru_b = (ru * 1000.0) / (2.0 * L_mm)
        checks.append(CheckItem(f"جوش B بال سپری به تکیه‌گاه (awB={awB:.0f}mm)", "10-2-9-2", round(f_ru_b, 2), round(_weld_cap_N_mm(awB, fue), 2), "N/mm"))
        if is_sc:
            checks.append(CheckItem("لغزش بحرانی پیچ‌ها", "10-2-9-3-5", round(r_u, 2), round(phi_slip * _bolt_slip_rn_kN(bp["tb_kN"], mu_slip, 1), 2), "kN/bolt"))

        t_nm = f"T-{int(bf_t)}x{int(stem_l)}x{int(tf_t)}/{int(ts_t)}"
        primary_spec = f"{t_nm} (L={L_mm:.0f}mm)"
        bolt_spec = f"{n_rows}×{b_name} ({b_grd})"
        weld_spec = f"Sup(B): 2×aw={awB:.0f}mm"
        geom = {
            "tee_name": t_nm, "bf_mm": bf_t, "tf_mm": tf_t, "stem_len_mm": stem_l, "ts_mm": ts_t,
            "L_mm": L_mm, "gap_mm": gap, "a_mm": a_mm,
            "bolt_name": b_name, "d_b_mm": d_b, "d_h_mm": d_h, "d_n_mm": d_n,
            "n_rows": n_rows, "n_bolts_a": n_rows, "s_mm": s_mm, "le_v_mm": le_v, "le_h_mm": le_h,
            "awB_mm": awB, "return_c_mm": ret_c,
        }
        bom = [{"item": f"سپری {primary_spec}", "qty": 1, "length_mm": L_mm, "material": st_g}]

    # ==========================================================================
    # 6) BOLT_ENDPLATE (ورق انتهایی پیچی)
    # ==========================================================================
    elif ct == "BOLT_ENDPLATE":
        L_mm = max(100.0, float(spec["L_mm"]))
        b_ep = max(110.0, float(spec["b_ep_mm"]))
        tp = max(6.0, float(spec["tp_mm"]))
        g_mm = max(60.0, min(b_ep - 40.0, float(spec["g_mm"])))
        b_name = str(spec["bolt_name"]).upper()
        bp = _get_bp(b_name)
        d_b, d_h, d_n = bp["d_b"], bp["d_h"], bp["d_n"]
        n_rows = max(2, int(spec["n_rows"]))
        nb = 2 * n_rows
        s_mm = max(2.5 * d_b, float(spec["s_mm"]))
        le_v = max(1.25 * d_b, float(spec["le_v_mm"]))
        le_h = max(1.25 * d_b, float(spec["le_h_mm"]))
        aw_web = max(4.0, float(spec["aw_web_mm"]))

        r_u = ru / nb
        checks.append(CheckItem("جا شدن ارتفاع ورق انتهایی در جان تیر", "هندسه", round(L_mm, 1), round(max_L, 1), "mm", passed=(L_mm <= max_L + 10.0)))
        checks.append(CheckItem(f"برش پیچ‌های ورق انتهایی ({nb}×{b_name})", "10-2-9-3", round(r_u, 2), round(0.75 * bp["rn_shear_1p_kN"], 2), "kN/bolt"))
        checks.append(CheckItem("لهیدگی ورق انتهایی و تکیه‌گاه", "10-2-9-3", round(r_u, 2), round(0.75 * _bolt_bearing_rn_kN(d_b, min(tp, dem.support_t_mm), min(fu_c, dem.support_fu_mpa)), 2), "kN/bolt"))
        checks.append(CheckItem("تسلیم و گسیختگی برشی دو خط ورق انتهایی", "10-2-9-4", round(ru, 1), round(2.0 * min(0.60 * fy_c * L_mm * tp, 0.75 * 0.60 * fu_c * max(1.0, L_mm - n_rows * d_n) * tp) / 1000.0, 1), "kN"))
        f_ru_w = (ru * 1000.0) / (2.0 * L_mm)
        checks.append(CheckItem(f"جوش دوطرفه ورق انتهایی به جان تیر (aw={aw_web:.0f}mm)", "10-2-9-2", round(f_ru_w, 2), round(_weld_cap_N_mm(aw_web, fue), 2), "N/mm"))
        checks.append(CheckItem("فلز پایه جان تیر در محل جوش", "10-2-9-4", round(2.0 * f_ru_w, 2), round(min(0.60 * dem.fy_b_mpa * dem.tw_mm, 0.45 * dem.fu_b_mpa * dem.tw_mm), 2), "N/mm"))
        if is_sc:
            checks.append(CheckItem("لغزش بحرانی پیچ‌ها", "10-2-9-3-5", round(r_u, 2), round(phi_slip * _bolt_slip_rn_kN(bp["tb_kN"], mu_slip, 1), 2), "kN/bolt"))

        primary_spec = f"EndPL {L_mm:.0f}×{b_ep:.0f}×{tp:.0f}"
        bolt_spec = f"{nb}×{b_name} ({n_rows}×2, {b_grd})"
        weld_spec = f"Web: 2×aw={aw_web:.0f}mm ({el})"
        geom = {
            "L_mm": L_mm, "b_ep_mm": b_ep, "tp_mm": tp, "g_mm": g_mm,
            "bolt_name": b_name, "d_b_mm": d_b, "d_h_mm": d_h, "d_n_mm": d_n,
            "n_rows": n_rows, "n_bolts_b": nb, "s_mm": s_mm, "le_v_mm": le_v, "le_h_mm": le_h,
            "aw_web_mm": aw_web, "finger_shim_max_mm": 6.0,
        }
        bom = [{"item": f"ورق انتهایی {primary_spec}", "qty": 1, "length_mm": L_mm, "material": st_g}]

    # ==========================================================================
    # 7) BOLT_SEAT (نشیمن تقویت‌نشده پیچی / جوشی-پیچی)
    # ==========================================================================
    elif ct == "BOLT_SEAT":
        variant = str(spec.get("variant", "ALL_BOLTED")).upper()
        leg = max(90.0, float(spec["leg_mm"]))
        t_a = max(8.0, float(spec["t_a_mm"]))
        L_seat = max(120.0, float(spec["L_seat_mm"]))
        b_name = str(spec.get("bolt_name", "M20")).upper()
        bp = _get_bp(b_name)
        d_b, d_h = bp["d_b"], bp["d_h"]
        n_rows_v = max(2, int(spec.get("n_rows_v", 2)))
        s_v = max(2.5 * d_b, float(spec.get("s_v_mm", 65.0)))
        le_v = max(1.25 * d_b, float(spec.get("le_v_mm", 35.0)))
        aw_col = max(4.0, float(spec.get("aw_col_mm", 6.0)))
        top_ang = str(spec.get("top_angle", "L80x8"))

        if dem.support_kind == "BEAM_WEB":
            checks.append(CheckItem("مجاز بودن نشیمن روی تیر اصلی", "اجرایی", 2.0, 1.0, "-", "نشیمن فقط روی ستون مجاز است", passed=False))

        N_mm, _, _, N_mode = _calc_bearing_length_N_mm(ru, dem.d_mm, dem.tw_mm, dem.tf_mm, dem.k_mm, dem.fy_b_mpa, dem.e_mpa)
        ef = gap + 0.5 * N_mm
        e1 = max(0.0, ef - t_a - 12.0)
        checks.append(CheckItem("طول ساق افقی نشیمن (N + gap)", "10-2-9-8", round(max(100.0, N_mm + gap), 1), round(leg, 1), "mm", f"N={N_mm:.0f}mm ({N_mode})"))
        t_req_m = math.sqrt((4.0 * ru * 1000.0 * e1) / max(1.0, 0.90 * fy_c * L_seat)) if e1 > 0 else 0.0
        checks.append(CheckItem("خمش و برش ساق نشیمن", "AISC P10", round(max(t_req_m, (ru * 1000.0) / max(1.0, 0.60 * fy_c * L_seat)), 1), round(t_a, 1), "mm"))

        ang_nm = f"L{int(round(leg))}x{int(round(t_a))}"
        if variant == "WELD_COL_BOLT_BEAM":
            f_ru_w = (ru * 1000.0 / (2.0 * leg)) * math.sqrt(1.0 + 20.25 * (ef ** 2) / (leg ** 2))
            checks.append(CheckItem(f"جوش نبشی نشیمن به ستون (aw={aw_col:.0f}mm)", "10-2-9-2", round(f_ru_w, 2), round(_weld_cap_N_mm(aw_col, fue), 2), "N/mm"))
            geom = {
                "variant": variant, "seat_angle": ang_nm, "leg_mm": leg, "t_a_mm": t_a, "L_seat_mm": L_seat,
                "N_mm": round(N_mm, 1), "gap_mm": gap, "ef_mm": round(ef, 1), "e1_mm": round(e1, 1),
                "aw_col_mm": aw_col, "return_c_mm": 2.0 * aw_col,
                "bolt_name": "M16", "n_bolts_col": 0, "n_bolts_flange": 2, "top_angle": top_ang,
            }
            bolt_spec = "Flange: 2×M16 (نصب)"
            weld_spec = f"Col: 2×aw={aw_col:.0f}mm ({el})"
        else:
            nb = 2 * n_rows_v
            r_vu = ru / nb
            mu_b = ru * ef / 1000.0
            sum_y2 = 2.0 * sum(((i + 1) * s_v) ** 2 for i in range(n_rows_v))
            r_tu = (mu_b * 1000.0 * (n_rows_v * s_v)) / max(1.0, sum_y2)
            phi_rv = 0.75 * bp["rn_shear_1p_kN"]
            phi_rt = 0.75 * bp["rn_tension_kN"]
            checks.append(CheckItem(f"برش پیچ‌های نشیمن به ستون ({nb}×{b_name})", "10-2-9-3", round(r_vu, 2), round(phi_rv, 2), "kN/bolt"))
            checks.append(CheckItem("اندرکنش برش و کشش پیچ بحرانی نشیمن", "10-2-9-3-7", round(r_tu, 2), round(max(1.0, min(phi_rt, phi_rt * (1.3 - r_vu / max(1.0, phi_rv)))), 2), "kN/bolt"))
            geom = {
                "variant": variant, "seat_angle": ang_nm, "leg_mm": leg, "t_a_mm": t_a, "L_seat_mm": L_seat,
                "N_mm": round(N_mm, 1), "gap_mm": gap, "ef_mm": round(ef, 1), "e1_mm": round(e1, 1),
                "bolt_name": b_name, "d_b_mm": d_b, "d_h_mm": d_h,
                "n_rows_v": n_rows_v, "n_bolts_col": nb, "s_v_mm": s_v, "le_v_mm": le_v,
                "n_bolts_flange": 2, "top_angle": top_ang,
            }
            bolt_spec = f"Col: {nb}×{b_name} ({b_grd}) + 2×M16"
            weld_spec = "NONE (ALL-BOLTED)"

        primary_spec = f"Seat {ang_nm} (L={L_seat:.0f}mm)"
        bom = [{"item": f"نبشی نشیمن {primary_spec}", "qty": 1, "length_mm": L_seat, "material": st_g}]

    # ==========================================================================
    # 8) BOLT_STIFF_SEAT (نشیمن تقویت‌شده پیچی)
    # ==========================================================================
    elif ct == "BOLT_STIFF_SEAT":
        w_seat = max(120.0, float(spec["w_seat_mm"]))
        bs_mm = max(100.0, float(spec["bs_mm"]))
        tp_mm = max(10.0, float(spec["tp_mm"]))
        n_s = max(1, min(2, int(spec.get("n_stiffeners", 1))))
        hs_mm = max(120.0, float(spec["hs_mm"]))
        ts_mm = max(10.0, float(spec["ts_mm"]))
        aw_col = max(4.0, float(spec["aw_col_mm"]))
        top_ang = str(spec.get("top_angle", "L80x8"))
        inc_wp = bool(spec.get("include_web_plate", False))
        t_wp = float(spec.get("web_plate_t_mm", 10.0))
        wp_bolt = str(spec.get("web_bolt_name", "M20")).upper()
        n_wb = max(2, int(spec.get("web_bolt_count", 3)))
        bp_w = _get_bp(wp_bolt)

        if dem.support_kind == "BEAM_WEB":
            checks.append(CheckItem("مجاز بودن نشیمن تقویت‌شده روی تیر اصلی", "اجرایی", 2.0, 1.0, "-", "نشیمن تقویت‌شده فقط روی ستون مجاز است", passed=False))

        N_mm, _, _, N_mode = _calc_bearing_length_N_mm(ru, dem.d_mm, dem.tw_mm, dem.tf_mm, dem.k_mm, dem.fy_b_mpa, dem.e_mpa)
        web_stiff = _design_beam_bearing_stiffeners(ru, dem, fy_c, fue, [8.0, 10.0, 12.0, 15.0, 18.0, 20.0, 25.0, 30.0]) if (bs_mm < N_mm + gap - 1.0) else None
        es_mm = max(0.5 * bs_mm, bs_mm - 0.5 * min(N_mm, bs_mm - gap))
        ts_bear = (2.8 * ru * 1000.0) / max(1e-6, 1.35 * n_s * bs_mm * fy_c)
        ts_buck = bs_mm / max(1.0, 0.56 * math.sqrt(200_000.0 / fy_c))
        checks.append(CheckItem("اتکا و لاغری سخت‌کننده نشیمن", "10-2-9-8", round(max(ts_bear, ts_buck), 1), round(ts_mm, 1), "mm"))
        checks.append(CheckItem("ضخامت ورق نشیمن", "AISC P10", round(max(12.0, 0.75 * ts_mm), 1), round(tp_mm, 1), "mm"))

        s_in = round(max(80.0, 0.45 * w_seat), 1) if n_s == 2 else 0.0
        aw_len = (2.4 * hs_mm) if n_s == 1 else (0.5 * w_seat + 4.0 * hs_mm)
        sx_w = (0.6 * (hs_mm ** 2)) if n_s == 1 else (1.15 * (hs_mm ** 2))
        f_ru = math.hypot((ru * 1000.0) / aw_len, (ru * 1000.0 * es_mm) / sx_w)
        checks.append(CheckItem(f"جوش نشیمن و سخت‌کننده به ستون (aw={aw_col:.0f}mm)", "10-2-9-2", round(f_ru, 2), round(_weld_cap_N_mm(aw_col, fue), 2), "N/mm"))
        sup_mult = 2.0 if (dem.is_two_sided_web and dem.support_kind in ("COL_WEB", "BEAM_WEB")) else 1.0
        checks.append(CheckItem("فلز پایه تکیه‌گاه", "10-2-9-4", round(sup_mult * f_ru, 2), round(min(0.60 * dem.support_fy_mpa * dem.support_t_mm, 0.45 * dem.support_fu_mpa * dem.support_t_mm), 2), "N/mm"))

        primary_spec = f"PL {w_seat:.0f}×{bs_mm:.0f}×{tp_mm:.0f} + {n_s}×Stiff({hs_mm:.0f}×{ts_mm:.0f})"
        bolt_spec = f"Flange: 2×M16" + (f" + Web: {n_wb}×{wp_bolt}" if inc_wp else "")
        weld_spec = f"Col/Stiff: aw={aw_col:.0f}mm ({el})"
        geom = {
            "w_seat_mm": w_seat, "bs_mm": bs_mm, "tp_mm": tp_mm,
            "n_stiffeners": n_s, "hs_mm": hs_mm, "ts_mm": ts_mm, "inner_gap_mm": s_in,
            "N_mm": round(N_mm, 1), "gap_mm": gap, "aw_col_mm": aw_col,
            "top_angle": top_ang, "top_len_mm": min(150.0, max(100.0, w_seat * 0.7)),
            "include_web_plate": inc_wp, "web_plate_h_mm": max(140.0, min(max_L, 0.65 * dem.d_mm)),
            "web_plate_b_mm": 100.0, "web_plate_t_mm": t_wp,
            "web_bolt_name": wp_bolt, "web_bolt_count": n_wb,
            "web_bolt_s_mm": bp_w["s_min"], "web_bolt_le_mm": bp_w["le_min"],
            "beam_bearing_stiffeners": web_stiff,
        }
        bom = [{"item": f"نشیمن تقویت‌شده {primary_spec}", "qty": 1, "length_mm": w_seat, "material": st_g}]

    # ==========================================================================
    # 9) BOLT_DBL_PLATE (دو ورق پیچی دوبرشه به سخت‌کننده جان تیر اصلی)
    # ==========================================================================
    else:
        h_pl = max(100.0, float(spec["h_mm"]))
        b_pl = max(110.0, float(spec["b_mm"]))
        t_pl = max(6.0, float(spec["t_mm"]))
        t_st = max(8.0, float(spec["t_stiff_mm"]))
        F1 = max(25.0, float(spec["F1_mm"]))
        F2 = max(55.0, float(spec["F2_mm"]))
        F3 = max(25.0, float(spec["F3_mm"]))
        F4 = max(45.0, float(spec["F4_mm"]))
        b_name = str(spec["bolt_name"]).upper()
        bp = _get_bp(b_name)
        d_b, d_h, d_n = bp["d_b"], bp["d_h"], bp["d_n"]
        n_rows = max(2, int(spec["n_bolts_per_col"]))
        aw_st = max(4.0, float(spec["aw_stiff_mm"]))

        # دو ستون پیچ دوبرشه با فاصله مرکزی F2 (خروج از مرکزیت هر ستون = 0.5*F2)
        e_half = 0.5 * F2
        eg = _calc_bolt_group_eccentric(ru, e_half, n_rows, 1, F4)
        r_u = eg["r_u_kN"]
        checks.append(CheckItem("جا شدن ارتفاع ورق اتصال در جان تیر", "هندسه", round(h_pl, 1), round(max_L, 1), "mm", passed=(h_pl <= max_L + 10.0)))
        checks.append(CheckItem(f"برش پیچ‌های دوبرشه ({n_rows}×2 {b_name})", "10-2-9-3", round(r_u, 2), round(0.75 * 2.0 * bp["rn_shear_1p_kN"], 2), "kN/bolt", f"e={e_half:.0f}mm"))
        if is_sc:
            checks.append(CheckItem("لغزش بحرانی پیچ‌های دوبرشه", "10-2-9-3-5", round(r_u, 2), round(phi_slip * _bolt_slip_rn_kN(bp["tb_kN"], mu_slip, 2), 2), "kN/bolt"))

        checks.append(CheckItem("لهیدگی جان تیر و سخت‌کننده", "10-2-9-3", round(r_u, 2), round(0.75 * min(_bolt_bearing_rn_kN(d_b, dem.tw_mm, dem.fu_b_mpa), _bolt_bearing_rn_kN(d_b, t_st, fu_c), 2.0 * _bolt_bearing_rn_kN(d_b, t_pl, fu_c)), 2), "kN/bolt"))
        checks.append(CheckItem("تسلیم و گسیختگی برشی دو ورق اتصال", "10-2-9-4", round(ru, 1), round(2.0 * min(0.60 * fy_c * h_pl * t_pl, 0.75 * 0.60 * fu_c * max(1.0, h_pl - n_rows * d_n) * t_pl) / 1000.0, 1), "kN"))
        Z_2p, Znet_2p = _calc_z_and_znet_mm3(h_pl, 2.0 * t_pl, n_rows, F4, d_n)
        checks.append(CheckItem("خمش دو ورق اتصال", "AISC P10", round(ru * e_half / 1000.0, 2), round(min(0.90 * Z_2p * fy_c / 1e6, 0.75 * Znet_2p * fu_c / 1e6), 2), "kN·m"))

        h_stiff = max(h_pl + 40.0, dem.support_clear_h_mm if dem.support_clear_h_mm > 120.0 else dem.d_mm)
        f_ru_st = (ru * 1000.0) / (2.0 * h_stiff)
        checks.append(CheckItem(f"جوش سخت‌کننده به جان تیر اصلی (aw={aw_st:.0f}mm)", "10-2-9-2", round(f_ru_st, 2), round(_weld_cap_N_mm(aw_st, fue), 2), "N/mm"))

        primary_spec = f"2×PL {h_pl:.0f}×{b_pl:.0f}×{t_pl:.0f} + Stiff t={t_st:.0f}"
        bolt_spec = f"{2 * n_rows}×{b_name} ({n_rows}/col دوبرشه، {b_grd})"
        weld_spec = f"Stiff: 2×aw={aw_st:.0f}mm ({el})"
        geom = {
            "b_mm": b_pl, "h_mm": h_pl, "t_mm": t_pl, "t_stiff_mm": t_st, "h_stiff_mm": round(h_stiff, 0),
            "F1_mm": F1, "F2_mm": F2, "F3_mm": F3, "F4_mm": F4,
            "n_bolts_per_col": n_rows, "n_bolts_total": 2 * n_rows,
            "bolt_name": b_name, "d_b_mm": d_b, "d_h_mm": d_h, "d_n_mm": d_n,
            "gap_mm": gap, "aw_stiff_mm": aw_st,
        }
        bom = [{"item": f"دو ورق اتصال + سخت‌کننده ({primary_spec})", "qty": 2, "length_mm": h_pl, "material": st_g}]

    return SimpleBoltedResult(
        conn_type=ct,
        conn_title_fa=BOLTED_CONN_TITLES_FA.get(ct, ct),
        demand=dem,
        bolt_grade=b_grd,
        bolt_behavior=b_beh,
        hole_type=h_typ,
        electrode=el,
        fue_mpa=fue,
        steel_grade=st_g,
        fy_conn_mpa=fy_c,
        fu_conn_mpa=fu_c,
        gap_mm=gap,
        primary_spec=primary_spec,
        bolt_spec=bolt_spec,
        weld_spec=weld_spec,
        geometry=geom,
        calcs=calcs,
        checks=checks,
        warnings=warns,
        bom_items=bom,
        type_id=type_id,
    )


def evaluate_custom_simple_bolted_type(
    snap: StructuralModelSnapshot,
    design_params: DesignParameters,
    custom_type: CustomTypeSpec,
    spec_override: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """کنترل دسته‌ای تیپ دستی مفصلی پیچی روی کل انتهاهای (I/J) تیرهای منتسب‌شده با هسته design/simple_bolted.py."""
    first_bm = next((snap.beams[bid] for bid in (custom_type.member_ids or []) if bid in snap.beams and _is_valid_steel_beam(snap.beams[bid])), None)
    if first_bm is not None and first_bm.section is not None:
        s0 = first_bm.section
        d0, bf0, tf0, tw0 = s0.d * 1000.0, s0.bf * 1000.0, s0.tf * 1000.0, s0.tw * 1000.0
    else:
        d0, bf0, tf0, tw0 = 240.0, 120.0, 9.8, 6.2

    spec = normalize_simple_bolted_spec(
        spec_override if spec_override is not None else custom_type.spec,
        sub_type=custom_type.sub_type,
        d_mm=d0, bf_mm=bf0, tf_mm=tf0, tw_mm=tw0,
    )
    demands, skipped_non_steel = _collect_demands_for_bolted_type(snap, custom_type, spec)

    member_results: List[Dict[str, Any]] = []
    gov_res: Optional[SimpleBoltedResult] = None
    gov_score = -1.0
    n_ok = 0
    n_ng = 0

    for dm in demands:
        res_i = build_fixed_simple_bolted_result(dm, spec, type_id=custom_type.type_id)
        v_i = verify_fixed_bolted_design_on_member(res_i, dm)
        dcr_i = round(max(float(res_i.max_dcr), float(v_i["dcr"])), 3)
        ok_i = bool(res_i.all_checks_ok) and bool(v_i["ok"])
        worst_c = max(res_i.checks, key=lambda c: (0 if c.is_ok else 100.0) + float(c.dcr)) if res_i.checks else None
        gov_txt = (v_i["reasons"][0] if v_i.get("reasons") else "") or (worst_c.name if worst_c else "-")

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


def seed_simple_bolted_spec_from_auto_designer(
    snap: StructuralModelSnapshot,
    design_params: DesignParameters,
    custom_type: CustomTypeSpec,
) -> Dict[str, Any]:
    """اجرای مستقیم طراح اصلی design/simple_bolted.py (design_simple_bolted_connection) روی پوش بحرانی اعضای تیپ."""
    base_sp = normalize_simple_bolted_spec(custom_type.spec, sub_type=custom_type.sub_type)
    demands, _ = _collect_demands_for_bolted_type(snap, custom_type, base_sp)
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

    st_g = str(base_sp.get("steel_grade", "ST37")).upper()
    cfg = SimpleBoltedConfig(
        bolt_grade=str(base_sp.get("bolt_grade", "10.9")),
        bolt_behavior=str(base_sp.get("bolt_behavior", "BEARING_PT")),
        hole_type=str(base_sp.get("hole_type", "STD")),
        slip_mu=float(base_sp.get("slip_mu", 0.30)),
        threads_excluded=bool(base_sp.get("threads_excluded", False)),
        electrode=str(base_sp.get("electrode", "E70")),
        steel_grade=st_g,
        fy_conn_mpa=360.0 if "52" in st_g else 240.0,
        fu_conn_mpa=520.0 if "52" in st_g else 370.0,
        gap_mm=float(base_sp.get("gap_mm", 15.0)),
    )
    st = str(custom_type.sub_type or "BOLT_SHEAR_TAB").upper()
    out = default_simple_bolted_spec(st, env.d_mm, env.bf_mm, env.tf_mm, env.tw_mm)
    out.update({
        "steel_grade": cfg.steel_grade,
        "bolt_grade": cfg.bolt_grade,
        "bolt_behavior": cfg.bolt_behavior,
        "hole_type": cfg.hole_type,
        "electrode": cfg.electrode,
        "gap_mm": float(cfg.gap_mm),
        "apply_ends": base_sp.get("apply_ends", "PINNED_ONLY"),
        "demand_mode": base_sp.get("demand_mode", "ETABS"),
        "direct_Vu_kN": round(env.ru_kN, 1),
    })
    try:
        res = design_simple_bolted_connection(env, cfg, conn_type_override=st)
        g = res.geometry or {}
        out["steel_grade"] = res.steel_grade or cfg.steel_grade
        out["bolt_grade"] = res.bolt_grade or cfg.bolt_grade
        out["bolt_behavior"] = res.bolt_behavior or cfg.bolt_behavior
        out["hole_type"] = res.hole_type or cfg.hole_type
        out["electrode"] = res.electrode or cfg.electrode
        out["gap_mm"] = float(res.gap_mm or cfg.gap_mm)
        for k in list(out.keys()):
            if k in g and g[k] is not None:
                out[k] = g[k]
    except RuntimeError:
        # وقتی مقطع تیر برای نوع اتصال انتخابی (مثلاً نشیمن تقویت‌نشده روی تیرورق ۱ متری) خارج از کاتالوگ طراح خودکار باشد،
        # ابعاد پایه متناسب با مقطع پر می‌شود تا مهندس بتواند دستی تنظیم و کنترل کند.
        pass
    return out


def apply_custom_simple_bolted_to_summary(
    snap: StructuralModelSnapshot,
    design_params: DesignParameters,
    registry: CustomTypeRegistry,
    existing_summary: Optional[SimpleBoltedTypificationSummary] = None,
) -> Tuple[SimpleBoltedTypificationSummary, Dict[str, Any]]:
    """
    تزریق تمام تیپ‌های دستی مفصلی پیچی (SIMPLE_BOLTED) به SimpleBoltedTypificationSummary پروژه
    (self.simple_bolted_summary) بدون هیچ تکرار انتها در DXF، Word، BOM و Tekla.
    """
    sb_customs = [t for t in registry.types.values() if t.category == "SIMPLE_BOLTED" and t.member_ids]
    if not sb_customs:
        raise ValueError("هیچ تیپ دستی مفصلی پیچی با تیرهای منتسب‌شده تعریف نشده است.")

    if existing_summary is None:
        summary = SimpleBoltedTypificationSummary(config=SimpleBoltedConfig())
    else:
        summary = copy.deepcopy(existing_summary)

    helper_typ = SimpleBoltedTypifier(summary.config)
    custom_groups: List[SimpleBoltedTypeGroup] = []
    claimed_ends: set = set()
    applied_info: List[Dict[str, Any]] = []

    for ct in sb_customs:
        ev = evaluate_custom_simple_bolted_type(snap, design_params, ct)
        gov_res: SimpleBoltedResult = ev["design_result_obj"]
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
        failed_m = [m for m in ev["member_results"] if not m["is_ok"]]
        grp = SimpleBoltedTypeGroup(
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
            member_combos=helper_typ._build_member_combos(dems),
            governing_end_key=f"{rep_dm.beam_name}@{rep_dm.end_tag}",
            governing_tag=f"{rep_dm.story}:{rep_dm.beam_label}({rep_dm.end_tag})",
            min_ru_kN=min(d.ru_kN for d in dems),
            max_ru_kN=max(d.ru_kN for d in dems),
            design_result=gov_res,
            audit_failed_count=len(failed_m),
            audit_failed_end_keys=[m["end_key"] for m in failed_m],
            audit_failed_samples=[f"{m['beam_label']}({m['end_tag']}): {m['governing']}" for m in failed_m[:12]],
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
    rem_auto: List[SimpleBoltedTypeGroup] = []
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
