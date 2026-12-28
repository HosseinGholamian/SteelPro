# -*- coding: utf-8 -*-
"""
design/custom_splice_pz_continuous.py
فاز ۷-۶: تیپ‌ساز و کنترلر دقیق ۳ خانواده تکمیلی روی پلان (هم‌تراز ۱۰۰٪ با هسته‌های اصلی پروژه):
  1. COLUMN_SPLICE   → متصل مستقیم به design/column_splice.py (ColumnSpliceParams.override_*) و self.column_splice_summary
  2. PANEL_ZONE      → متصل مستقیم به design/panel_zone.py (_evaluate_panel_zone_direction) و self.pz_results
  3. CONTINUOUS_BEAM → متصل مستقیم به design/continuous_beam.py (overrides=...) و self.continuous_summary
"""

from __future__ import annotations

import copy
import math
from typing import Any, Dict, List, Optional, Tuple

from config.project_config import DesignParameters
from core.custom_types import CustomTypeRegistry, CustomTypeSpec
from core.models import BeamCrossingData, BeamData, ColumnData, JointData, StructuralModelSnapshot
from design.base import CheckItem, ConnectionDesignResult
from design.column_splice import (
    ColumnSpliceDesignResult,
    ColumnSpliceParams,
    design_single_column_splice,
    extract_column_splice_demands,
)
from design.continuous_beam import (
    ContinuousBeamConfig,
    ContinuousBeamDemand,
    ContinuousBeamResult,
    design_continuous_beam_connection,
)
from design.panel_zone import (
    JointPanelZoneResult,
    PanelZoneDirectionResult,
    _evaluate_panel_zone_direction,
    design_panel_zone_all_joints,
)
from grouping.column_splice_typifier import (
    ColumnSpliceProjectSummary,
    ColumnSpliceTypeGroup,
    _build_column_topology_index,
    find_column_splice_locations,
    run_column_splice_typification,
)
from grouping.continuous_typifier import (
    ContinuousBeamTypifier,
    ContinuousTypeGroup,
    ContinuousTypificationSummary,
    _estimate_crossing_demands,
)


def _r5(v: float, lo: float = 0.0) -> float:
    return max(lo, round(float(v) / 5.0) * 5.0)


# ==============================================================================
# بخش ۱: وصله ستون (COLUMN_SPLICE) — متصل مستقیم به design/column_splice.py
# ==============================================================================
def default_col_splice_spec(
    sub_type: str = "INDIRECT_WELDED",
    d_mm: float = 400.0,
    bf_mm: float = 400.0,
    tf_mm: float = 20.0,
    tw_mm: float = 20.0,
) -> Dict[str, Any]:
    st = str(sub_type or "INDIRECT_WELDED").strip().upper()
    if st not in ("INDIRECT_WELDED", "INDIRECT_BOLTED", "DIRECT_CJP"):
        st = "INDIRECT_WELDED"
    d = max(140.0, float(d_mm or 400.0))
    bf = max(140.0, float(bf_mm or d))
    tf = max(8.0, float(tf_mm or 20.0))
    tw = max(6.0, float(tw_mm or 15.0))
    return {
        "sub_type": st,
        "seismic_system": "SMF",
        "design_basis": "EXACT",
        "splice_location": "FIELD",
        "allow_direct_bearing": False,
        "plate_steel": "ST37",
        "electrode_grade": "E70",
        "bolt_grade": "10.9",
        "bolt_connection_mode": "SLIP_CRITICAL",
        "flange_b_mm": _r5(max(120.0, bf - 40.0), 100.0),
        "flange_t_mm": max(10.0, _r5(tf, 10.0)),
        "flange_L_half_mm": max(250.0, _r5(0.85 * bf, 250.0)),
        "flange_aw_mm": max(6.0, min(14.0, math.floor(tf * 0.6))),
        "web_b_mm": _r5(max(120.0, d - 2.0 * tf - 60.0), 100.0),
        "web_t_mm": max(8.0, _r5(max(10.0, tw), 8.0)),
        "web_L_half_mm": max(220.0, _r5(0.70 * d, 220.0)),
        "web_aw_mm": max(6.0, min(12.0, math.floor(tw * 0.6))),
        "bolt_name": "M24",
        "flange_bolt_rows": 4,
        "flange_bolt_cols": 2,
        "web_bolt_rows": 3,
        "web_bolt_cols": 2,
        "demand_mode": "ETABS",      # ETABS | DIRECT
        "direct_Nu_kN": 1200.0,
        "direct_Mu_kNm": 250.0,
        "direct_Vu_kN": 160.0,
    }


def normalize_col_splice_spec(
    raw: Optional[Dict[str, Any]],
    sub_type: str = "INDIRECT_WELDED",
    d_mm: float = 400.0,
    bf_mm: float = 400.0,
    tf_mm: float = 20.0,
    tw_mm: float = 20.0,
) -> Dict[str, Any]:
    st = str(sub_type or (raw.get("sub_type") if isinstance(raw, dict) else "INDIRECT_WELDED") or "INDIRECT_WELDED").strip().upper()
    if st not in ("INDIRECT_WELDED", "INDIRECT_BOLTED", "DIRECT_CJP"):
        st = "INDIRECT_WELDED"
    out = default_col_splice_spec(st, d_mm, bf_mm, tf_mm, tw_mm)
    if not raw or not isinstance(raw, dict):
        return out
    str_keys = ("seismic_system", "design_basis", "splice_location", "plate_steel", "electrode_grade",
                "bolt_grade", "bolt_connection_mode", "bolt_name", "demand_mode")
    int_keys = ("flange_bolt_rows", "flange_bolt_cols", "web_bolt_rows", "web_bolt_cols")
    bool_keys = ("allow_direct_bearing",)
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


def _resolve_col_splice_pairs(
    snap: StructuralModelSnapshot,
    member_col_ids: List[str],
) -> List[Tuple[ColumnData, ColumnData, str]]:
    """پیدا کردن جفت ستون (پایینی، بالایی) برای هر ستون انتخاب‌شده روی پلان (از تغییر مقطع یا همسایه عمودی مستقیم)."""
    # ۱) ساخت نقشه همسایه‌های عمودی همه ستون‌های فولادی معتبر
    valid_cols = [c for c in snap.columns.values() if c.section is not None and getattr(c.section, "is_valid_geometry", False)]
    by_bot_z: Dict[int, List[ColumnData]] = {}
    for c in valid_cols:
        zb = min(c.coord_i[2], c.coord_j[2])
        by_bot_z.setdefault(int(round(zb / 0.35)), []).append(c)

    above_of: Dict[str, ColumnData] = {}
    below_of: Dict[str, ColumnData] = {}
    for c_bot in valid_cols:
        tx, ty, tz = c_bot.coord_j if c_bot.coord_j[2] >= c_bot.coord_i[2] else c_bot.coord_i
        zk = int(round(tz / 0.35))
        best_c: Optional[ColumnData] = None
        best_d2 = 0.25 ** 2
        for dz in (-1, 0, 1):
            for c_top in by_bot_z.get(zk + dz, ()):
                if c_top.name == c_bot.name:
                    continue
                bx, by, bz = c_top.coord_i if c_top.coord_i[2] <= c_top.coord_j[2] else c_top.coord_j
                if abs(bz - tz) <= 0.30:
                    d2 = (bx - tx) ** 2 + (by - ty) ** 2
                    if d2 <= best_d2:
                        best_d2 = d2
                        best_c = c_top
        if best_c is not None:
            above_of[c_bot.name] = best_c
            below_of[best_c.name] = c_bot

    pairs: List[Tuple[ColumnData, ColumnData, str]] = []
    seen_pairs = set()
    for cid in member_col_ids:
        c = snap.columns.get(cid)
        if c is None or c.section is None or not getattr(c.section, "is_valid_geometry", False):
            continue
        # اولویت ۱: اگر ستون زیرین وجود دارد و مقطع تغییر کرده (تراز رایج وصله بالای کف همان طبقه!)
        cb = below_of.get(cid)
        ct = above_of.get(cid)
        chosen: Optional[Tuple[ColumnData, ColumnData]] = None
        if cb is not None and cb.section_name != c.section_name:
            chosen = (cb, c)
        elif ct is not None and c.section_name != ct.section_name:
            chosen = (c, ct)
        elif cb is not None:
            chosen = (cb, c)
        elif ct is not None:
            chosen = (c, ct)
        else:
            # ستون تک‌طبقه بدون همسایه -> کنترل در برابر خودش (وصله کارگاهی هم‌مقطع)
            chosen = (c, c)

        key = (chosen[0].name, chosen[1].name)
        if key not in seen_pairs:
            seen_pairs.add(key)
            rsn = "SECTION_CHANGE" if chosen[0].section_name != chosen[1].section_name else "STOCK_12M"
            pairs.append((chosen[0], chosen[1], rsn))
    return pairs


def _build_cs_params(spec: Dict[str, Any], apply_overrides: bool = True) -> ColumnSpliceParams:
    is_52 = "52" in str(spec.get("plate_steel", "ST37")).upper()
    st = str(spec.get("sub_type", "INDIRECT_WELDED")).upper()
    kw: Dict[str, Any] = {
        "splice_method": st,
        "seismic_system": str(spec.get("seismic_system", "SMF")).upper(),
        "design_basis": str(spec.get("design_basis", "EXACT")).upper(),
        "splice_location": str(spec.get("splice_location", "FIELD")).upper(),
        "allow_direct_bearing": bool(spec.get("allow_direct_bearing", False)),
        "plate_fy_mpa": 360.0 if is_52 else 240.0,
        "plate_fu_mpa": 520.0 if is_52 else 370.0,
        "electrode_grade": str(spec.get("electrode_grade", "E70")).upper(),
        "bolt_grade": str(spec.get("bolt_grade", "10.9")).upper(),
        "bolt_connection_mode": str(spec.get("bolt_connection_mode", "SLIP_CRITICAL")).upper(),
    }
    if apply_overrides and st != "DIRECT_CJP":
        kw.update({
            "override_flange_b_mm": float(spec.get("flange_b_mm", 0.0) or 0.0),
            "override_flange_t_mm": float(spec.get("flange_t_mm", 0.0) or 0.0),
            "override_flange_L_half_mm": float(spec.get("flange_L_half_mm", 0.0) or 0.0),
            "override_flange_aw_mm": float(spec.get("flange_aw_mm", 0.0) or 0.0) if st == "INDIRECT_WELDED" else 0.0,
            "override_web_b_mm": float(spec.get("web_b_mm", 0.0) or 0.0),
            "override_web_t_mm": float(spec.get("web_t_mm", 0.0) or 0.0),
            "override_web_L_half_mm": float(spec.get("web_L_half_mm", 0.0) or 0.0),
            "override_web_aw_mm": float(spec.get("web_aw_mm", 0.0) or 0.0) if st == "INDIRECT_WELDED" else 0.0,
            "override_bolt_name": str(spec.get("bolt_name", "M24")).upper() if st == "INDIRECT_BOLTED" else "",
            "override_flange_bolt_rows": int(spec.get("flange_bolt_rows", 0) or 0) if st == "INDIRECT_BOLTED" else 0,
            "override_flange_bolt_cols": int(spec.get("flange_bolt_cols", 0) or 0) if st == "INDIRECT_BOLTED" else 0,
            "override_web_bolt_rows": int(spec.get("web_bolt_rows", 0) or 0) if st == "INDIRECT_BOLTED" else 0,
            "override_web_bolt_cols": int(spec.get("web_bolt_cols", 0) or 0) if st == "INDIRECT_BOLTED" else 0,
        })
    return ColumnSpliceParams(**kw)


def evaluate_custom_col_splice_type(
    snap: StructuralModelSnapshot,
    design_params: DesignParameters,
    custom_type: CustomTypeSpec,
    spec_override: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """کنترل دسته‌ای تیپ دستی وصله ستون روی تک‌تک ستون‌های منتسب با هسته اصلی design/column_splice.py."""
    pairs = _resolve_col_splice_pairs(snap, list(custom_type.member_ids or []))
    if not pairs:
        raise ValueError(f"هیچ ستون فولادی معتبری به تیپ وصله «{custom_type.type_id}» منتسب نشده است.")

    rep_t = pairs[0][1].section
    assert rep_t is not None
    spec = normalize_col_splice_spec(
        spec_override if spec_override is not None else custom_type.spec,
        sub_type=custom_type.sub_type,
        d_mm=rep_t.d * 1000.0, bf_mm=(rep_t.bf if rep_t.bf > 0 else rep_t.d) * 1000.0,
        tf_mm=max(8.0, rep_t.tf * 1000.0), tw_mm=max(6.0, rep_t.tw * 1000.0),
    )
    csp = _build_cs_params(spec, apply_overrides=True)
    gravity_cols, clear_h_map = _build_column_topology_index(snap)
    direct_mode = (str(spec.get("demand_mode", "ETABS")).upper() == "DIRECT")

    member_results: List[Dict[str, Any]] = []
    pair_details: List[Tuple[ColumnData, ColumnData, str, Dict[str, Any], ColumnSpliceDesignResult]] = []
    gov_res: Optional[ColumnSpliceDesignResult] = None
    gov_score = -1.0
    n_ok = 0
    n_ng = 0

    for cb, ct_col, rsn in pairs:
        sb, st_s = cb.section, ct_col.section
        assert sb is not None and st_s is not None
        is_grav = (ct_col.name in gravity_cols) and (cb.name in gravity_cols)
        hc_ov = clear_h_map.get(ct_col.name)
        dm = extract_column_splice_demands(cb, ct_col, snap, design_params, csp, is_gravity_only=is_grav, clear_height_override_m=hc_ov)
        nu_v = float(spec["direct_Nu_kN"]) if direct_mode else float(dm["Nu_kN"])
        mu_v = float(spec["direct_Mu_kNm"]) if direct_mode else float(dm["Mu_kNm"])
        vu_v = float(spec["direct_Vu_kN"]) if direct_mode else float(dm["Vu_kN"])

        res = design_single_column_splice(
            col_bot_name=cb.name, col_top_name=ct_col.name, col_label=ct_col.label,
            story_bot=cb.story, story_top=ct_col.story,
            bot_section=cb.section_name, top_section=ct_col.section_name,
            shape_family=st_s.shape_family,
            d_bot_mm=sb.d * 1000.0, bf_bot_mm=(sb.bf if sb.bf > 0 else sb.d) * 1000.0,
            tf_bot_mm=max(6.0, sb.tf * 1000.0), tw_bot_mm=max(6.0, sb.tw * 1000.0),
            d_top_mm=st_s.d * 1000.0, bf_top_mm=(st_s.bf if st_s.bf > 0 else st_s.d) * 1000.0,
            tf_top_mm=max(6.0, st_s.tf * 1000.0), tw_top_mm=max(6.0, st_s.tw * 1000.0),
            Nu_kN=nu_v, Mu_kNm=mu_v, Vu_kN=vu_v, cs_params=csp,
            col_height_m=float(dm["H_m"]), clear_height_m=float(dm["Hc_m"]),
            fy_col_mpa=float(dm["fy_col_mpa"]), ry_col=float(dm["ry_col"]),
            gov_combo="Direct Manual" if direct_mode else str(dm["gov_combo"]),
            demand_source="نیروی دستی" if direct_mode else str(dm["source"]),
            is_gravity_only=is_grav,
            bot_angle_deg=float(getattr(cb, "local_angle_deg", 0.0) or 0.0),
            top_angle_deg=float(getattr(ct_col, "local_angle_deg", 0.0) or 0.0),
            ecl_governs=bool(dm.get("ecl_governs", False)),
        )
        res.is_custom_override = True
        if res.is_ok:
            n_ok += 1
        else:
            n_ng += 1

        member_results.append({
            "col_label": ct_col.label,
            "story_pair": f"{cb.story}→{ct_col.story}",
            "sections": f"{cb.section_name}→{ct_col.section_name}",
            "Nu_kN": round(nu_v, 1), "Mu_kNm": round(mu_v, 1), "Vu_kN": round(vu_v, 1),
            "max_dcr": round(float(res.max_dcr), 3),
            "is_ok": bool(res.is_ok),
            "governing": res.governing_check or "-",
        })
        pair_details.append((cb, ct_col, rsn, dm, res))
        sc = (0.0 if res.is_ok else 100.0) + float(res.max_dcr)
        if sc > gov_score:
            gov_score = sc
            gov_res = res

    assert gov_res is not None
    audit = {
        "checked_count": len(member_results),
        "ok_count": n_ok,
        "ng_count": n_ng,
        "max_dcr": round(max(m["max_dcr"] for m in member_results), 3),
        "is_ok": (n_ng == 0),
        "governing_label": f"{gov_res.col_label} ({gov_res.story_top})",
        "governing_check": gov_res.governing_check or "-",
    }
    custom_type.audit_summary = audit
    return {
        "type_id": custom_type.type_id,
        "sub_type": spec["sub_type"],
        "mode": custom_type.mode,
        "spec": spec,
        "audit": audit,
        "member_results": sorted(member_results, key=lambda r: (r["is_ok"], -r["max_dcr"])),
        "governing_checks": [c.to_dict() for c in gov_res.checks],
        "warnings": list(gov_res.warnings or []),
        "design_result_obj": gov_res,
        "params_obj": csp,
        "pair_details": pair_details,
    }


def seed_col_splice_spec_from_auto_designer(
    snap: StructuralModelSnapshot,
    design_params: DesignParameters,
    custom_type: CustomTypeSpec,
) -> Dict[str, Any]:
    """بارگذاری ابعاد خودکار وصله ستون مستقیماً از design/column_splice.py (بدون override)."""
    pairs = _resolve_col_splice_pairs(snap, list(custom_type.member_ids or []))
    if not pairs:
        raise ValueError(f"هیچ ستون فولادی معتبری به تیپ «{custom_type.type_id}» منتسب نشده است.")

    base_sp = normalize_col_splice_spec(custom_type.spec, sub_type=custom_type.sub_type)
    csp_auto = _build_cs_params(base_sp, apply_overrides=False)
    gravity_cols, clear_h_map = _build_column_topology_index(snap)

    best_res: Optional[ColumnSpliceDesignResult] = None
    best_sc = -1.0
    for cb, ct_col, _ in pairs:
        sb, st_s = cb.section, ct_col.section
        assert sb is not None and st_s is not None
        is_grav = (ct_col.name in gravity_cols) and (cb.name in gravity_cols)
        dm = extract_column_splice_demands(cb, ct_col, snap, design_params, csp_auto, is_gravity_only=is_grav, clear_height_override_m=clear_h_map.get(ct_col.name))
        res = design_single_column_splice(
            col_bot_name=cb.name, col_top_name=ct_col.name, col_label=ct_col.label,
            story_bot=cb.story, story_top=ct_col.story,
            bot_section=cb.section_name, top_section=ct_col.section_name,
            shape_family=st_s.shape_family,
            d_bot_mm=sb.d * 1000.0, bf_bot_mm=(sb.bf if sb.bf > 0 else sb.d) * 1000.0,
            tf_bot_mm=max(6.0, sb.tf * 1000.0), tw_bot_mm=max(6.0, sb.tw * 1000.0),
            d_top_mm=st_s.d * 1000.0, bf_top_mm=(st_s.bf if st_s.bf > 0 else st_s.d) * 1000.0,
            tf_top_mm=max(6.0, st_s.tf * 1000.0), tw_top_mm=max(6.0, st_s.tw * 1000.0),
            Nu_kN=float(dm["Nu_kN"]), Mu_kNm=float(dm["Mu_kNm"]), Vu_kN=float(dm["Vu_kN"]),
            cs_params=csp_auto, col_height_m=float(dm["H_m"]), clear_height_m=float(dm["Hc_m"]),
            fy_col_mpa=float(dm["fy_col_mpa"]), ry_col=float(dm["ry_col"]),
            gov_combo=str(dm["gov_combo"]), demand_source=str(dm["source"]),
            is_gravity_only=is_grav,
            bot_angle_deg=float(getattr(cb, "local_angle_deg", 0.0) or 0.0),
            top_angle_deg=float(getattr(ct_col, "local_angle_deg", 0.0) or 0.0),
            ecl_governs=bool(dm.get("ecl_governs", False)),
        )
        sc = float(dm["Mu_kNm"]) * 2.0 + float(dm["Nu_kN"]) * 0.2 + float(dm["Vu_kN"])
        if sc > best_sc:
            best_sc = sc
            best_res = res

    assert best_res is not None
    out = dict(base_sp)
    out.update({
        "sub_type": str(best_res.splice_method or base_sp["sub_type"]).upper(),
        "flange_b_mm": round(float(best_res.flange_plate_b_mm or out["flange_b_mm"]), 1),
        "flange_t_mm": round(float(best_res.flange_plate_t_mm or out["flange_t_mm"]), 1),
        "flange_L_half_mm": round(float(best_res.flange_plate_L_half_mm or out["flange_L_half_mm"]), 1),
        "flange_aw_mm": round(float(best_res.flange_weld_aw_mm or out["flange_aw_mm"]), 1),
        "web_b_mm": round(float(best_res.web_plate_b_mm or out["web_b_mm"]), 1),
        "web_t_mm": round(float(best_res.web_plate_t_mm or out["web_t_mm"]), 1),
        "web_L_half_mm": round(float(best_res.web_plate_L_half_mm or out["web_L_half_mm"]), 1),
        "web_aw_mm": round(float(best_res.web_weld_aw_mm or out["web_aw_mm"]), 1),
        "bolt_name": str(best_res.bolt_name or out["bolt_name"]).upper() or "M24",
        "flange_bolt_rows": max(2, int(best_res.flange_bolt_rows or out["flange_bolt_rows"])),
        "flange_bolt_cols": max(2, int(best_res.flange_bolt_cols or out["flange_bolt_cols"])),
        "web_bolt_rows": max(2, int(best_res.web_bolt_rows or out["web_bolt_rows"])),
        "web_bolt_cols": max(1, int(best_res.web_bolt_cols or out["web_bolt_cols"])),
        "direct_Nu_kN": round(float(best_res.Nu_design_kN or out["direct_Nu_kN"]), 1),
        "direct_Mu_kNm": round(float(best_res.Mu_design_kNm or out["direct_Mu_kNm"]), 1),
        "direct_Vu_kN": round(float(best_res.Vu_design_kN or out["direct_Vu_kN"]), 1),
    })
    return out


def apply_custom_col_splices_to_summary(
    snap: StructuralModelSnapshot,
    design_params: DesignParameters,
    registry: CustomTypeRegistry,
    existing_summary: Optional[ColumnSpliceProjectSummary] = None,
) -> Tuple[ColumnSpliceProjectSummary, Dict[str, Any]]:
    """تزریق تیپ‌های دستی وصله ستون به ColumnSpliceProjectSummary (self.column_splice_summary) برای DXF و Tekla."""
    cs_customs = [t for t in registry.types.values() if t.category == "COLUMN_SPLICE" and t.member_ids]
    if not cs_customs:
        raise ValueError("هیچ تیپ دستی وصله ستونی با ستون‌های منتسب‌شده تعریف نشده است.")

    if existing_summary is None:
        summary = ColumnSpliceProjectSummary(params=ColumnSpliceParams())
    else:
        summary = copy.deepcopy(existing_summary)

    custom_groups: List[ColumnSpliceTypeGroup] = []
    claimed_pairs: set = set()
    applied_info: List[Dict[str, Any]] = []

    for ct in cs_customs:
        ev = evaluate_custom_col_splice_type(snap, design_params, ct)
        gov_res: ColumnSpliceDesignResult = ev["design_result_obj"]
        if ct.mode == "AS_SPECIFIED":
            gov_res.warnings.insert(0, f"تیپ «{ct.type_id}» در حالت قفل ابعاد مصوب (AS_SPECIFIED) برای خروجی مستقیم CAD و Tekla ثبت شده است.")

        st_counts: Dict[str, int] = {}
        m_recs: List[Dict[str, Any]] = []
        for cb, ct_col, rsn, dm, res_i in ev["pair_details"]:
            claimed_pairs.add((cb.name, ct_col.name))
            st_counts[ct_col.story] = st_counts.get(ct_col.story, 0) + 1
            x_m = round(0.5 * (ct_col.coord_i[0] + ct_col.coord_j[0]), 3)
            y_m = round(0.5 * (ct_col.coord_i[1] + ct_col.coord_j[1]), 3)
            z_joint = round(min(ct_col.coord_i[2], ct_col.coord_j[2]), 3)
            m_recs.append({
                "col_bot_name": cb.name, "col_top_name": ct_col.name,
                "label": ct_col.label, "story_bot": cb.story, "story_top": ct_col.story,
                "x_m": x_m, "y_m": y_m, "z_floor_m": z_joint,
                "z_splice_m": round(z_joint + gov_res.splice_elev_above_floor_mm / 1000.0, 3),
                "Nu_kN": round(float(res_i.Nu_design_kN), 1),
                "Mu_kNm": round(float(res_i.Mu_design_kNm), 1),
                "Vu_kN": round(float(res_i.Vu_design_kN), 1),
                "dcr": round(float(res_i.max_dcr), 3),
                "is_ok": bool(res_i.is_ok),
            })

        grp = ColumnSpliceTypeGroup(
            type_id=ct.type_id,
            bot_section=gov_res.bot_section, top_section=gov_res.top_section,
            shape_family=gov_res.shape_family, is_cft=gov_res.is_cft,
            is_gravity_only=gov_res.is_gravity_only, is_rotated_90=gov_res.is_rotated_90,
            splice_reason=ev["pair_details"][0][2] if ev["pair_details"] else "SECTION_CHANGE",
            stories=sorted(st_counts.keys()), story_counts=st_counts,
            member_records=m_recs, member_count=len(m_recs),
            is_custom_override=True, design_result=gov_res,
            envelope_demands={"custom_spec": ev["spec"], "custom_mode": ct.mode},
        )
        custom_groups.append(grp)
        applied_info.append({
            "type_id": ct.type_id, "sub_type": gov_res.splice_method, "mode": ct.mode,
            "member_count": len(m_recs), "max_dcr": ev["audit"]["max_dcr"], "is_ok": ev["audit"]["is_ok"],
        })

    custom_tids = {g.type_id for g in custom_groups}
    rem_auto: List[ColumnSpliceTypeGroup] = []
    for old_g in (summary.types or []):
        if old_g.type_id in custom_tids:
            continue
        rem_recs = [m for m in (old_g.member_records or []) if (m.get("col_bot_name"), m.get("col_top_name")) not in claimed_pairs]
        if not rem_recs:
            continue
        old_g.member_records = rem_recs
        old_g.member_count = len(rem_recs)
        st_c: Dict[str, int] = {}
        for m in rem_recs:
            st = str(m.get("story_top", ""))
            st_c[st] = st_c.get(st, 0) + 1
        old_g.story_counts = st_c
        old_g.stories = sorted(st_c.keys())
        rem_auto.append(old_g)

    summary.types = custom_groups + rem_auto
    summary.recompute_totals()
    return summary, {
        "applied_custom_types": applied_info,
        "custom_splices_count": len(claimed_pairs),
        "remaining_auto_types": len(rem_auto),
        "total_types": len(summary.types),
        "total_splices": summary.total_splices,
    }


# ==============================================================================
# بخش ۲: چشمه اتصال و ورق پیوستگی (PANEL_ZONE) — متصل مستقیم به design/panel_zone.py
# ==============================================================================
def default_panel_zone_spec(
    sub_type: str = "CONTINUITY_DOUBLER",
    d_mm: float = 400.0,
    bf_mm: float = 400.0,
    family: str = "BOX",
) -> Dict[str, Any]:
    st = str(sub_type or "CONTINUITY_DOUBLER").strip().upper()
    is_diaph = (st == "INTERNAL_DIAPHRAGM") or (str(family or "").upper() == "BOX")
    return {
        "sub_type": "INTERNAL_DIAPHRAGM" if is_diaph else "CONTINUITY_DOUBLER",
        "plate_steel": "ST37",
        "doubler_mode": "BOX_THICKER_WALL" if is_diaph else "WEB_DOUBLER_PLATE",
        "t_doubler_x_mm": 0.0,
        "t_doubler_y_mm": 0.0,
        "continuity_mode": "INTERNAL_DIAPHRAGM" if is_diaph else "CONTINUITY_PLATE",
        "t_continuity_mm": 20.0,
        "is_cft": False,
        "cft_pour_hole_diam_mm": 180.0 if is_diaph else 0.0,
        "cft_vent_hole_diam_mm": 25.0 if is_diaph else 0.0,
    }


def normalize_panel_zone_spec(
    raw: Optional[Dict[str, Any]],
    sub_type: str = "CONTINUITY_DOUBLER",
    d_mm: float = 400.0,
    bf_mm: float = 400.0,
    family: str = "BOX",
) -> Dict[str, Any]:
    st = str(sub_type or (raw.get("sub_type") if isinstance(raw, dict) else "CONTINUITY_DOUBLER") or "CONTINUITY_DOUBLER").strip().upper()
    out = default_panel_zone_spec(st, d_mm, bf_mm, family)
    if not raw or not isinstance(raw, dict):
        return out
    for k, v in raw.items():
        if k not in out or v is None or v == "":
            continue
        if k == "is_cft":
            out[k] = bool(v)
        elif k in ("plate_steel", "doubler_mode", "continuity_mode"):
            out[k] = str(v).strip().upper()
        else:
            try:
                out[k] = max(0.0, float(v))
            except Exception:
                pass
    out["sub_type"] = st
    return out


def _find_joints_for_columns(snap: StructuralModelSnapshot, col_ids: List[str]) -> List[Tuple[JointData, ColumnData]]:
    col_set = set(col_ids)
    out: List[Tuple[JointData, ColumnData]] = []
    seen = set()
    for jnt in snap.joints.values():
        if jnt.column_below in col_set and (jnt.x_beams or jnt.y_beams):
            c = snap.columns.get(jnt.column_below)
            if c is not None and c.section is not None and jnt.name not in seen:
                seen.add(jnt.name)
                out.append((jnt, c))
    return out


def evaluate_custom_panel_zone_type(
    snap: StructuralModelSnapshot,
    design_params: DesignParameters,
    custom_type: CustomTypeSpec,
    conn_results: Optional[Dict[str, ConnectionDesignResult]] = None,
    spec_override: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """کنترل دسته‌ای چشمه اتصال و ورق پیوستگی/دیافراگم روی گره‌های بالای ستون‌های منتسب با هسته design/panel_zone.py."""
    jnt_pairs = _find_joints_for_columns(snap, list(custom_type.member_ids or []))
    if not jnt_pairs:
        raise ValueError(
            f"هیچ گره تیر-ستون دارای تیری بالای ستون‌های تیپ «{custom_type.type_id}» یافت نشد. "
            "ستون‌های دارای تیر متصل در تراز بالای خود را انتخاب کنید."
        )

    rep_sec = jnt_pairs[0][1].section
    assert rep_sec is not None
    spec = normalize_panel_zone_spec(
        spec_override if spec_override is not None else custom_type.spec,
        sub_type=custom_type.sub_type,
        d_mm=rep_sec.d * 1000.0, bf_mm=(rep_sec.bf if rep_sec.bf > 0 else rep_sec.d) * 1000.0,
        family=rep_sec.shape_family,
    )

    t_db_x_in = float(spec["t_doubler_x_mm"])
    t_db_y_in = float(spec["t_doubler_y_mm"])
    t_cp_in = float(spec["t_continuity_mm"])
    is_cft_in = bool(spec["is_cft"])
    pour_d = float(spec["cft_pour_hole_diam_mm"])
    vent_d = float(spec["cft_vent_hole_diam_mm"])

    member_results: List[Dict[str, Any]] = []
    joint_objs: List[JointPanelZoneResult] = []
    gov_checks: List[CheckItem] = []
    gov_label = ""
    gov_score = -1.0
    n_ok = 0
    n_ng = 0

    for jnt, col_bot in jnt_pairs:
        col_top = snap.columns.get(jnt.column_above) if jnt.column_above else None
        rx = _evaluate_panel_zone_direction(snap, jnt, "X", design_params, conn_results)
        ry = _evaluate_panel_zone_direction(snap, jnt, "Y", design_params, conn_results)

        j_chks: List[CheckItem] = []
        # کنترل ضخامت ورق مضاعف در X و Y در برابر تقاضای واقعی طراحی‌شده توسط design/panel_zone.py
        req_db_x = float(rx.t_doubler_each_mm) if (rx and rx.doubler_plate_needed) else 0.0
        req_db_y = float(ry.t_doubler_each_mm) if (ry and ry.doubler_plate_needed) else 0.0
        req_cp = max(
            float(rx.t_continuity_selected_mm) if (rx and rx.continuity_plate_needed) else 0.0,
            float(ry.t_continuity_selected_mm) if (ry and ry.continuity_plate_needed) else 0.0,
        )

        if rx and rx.has_beams:
            if req_db_x > 0.0:
                j_chks.append(CheckItem("ورق مضاعف چشمه اتصال راستای X", "10-2-10-6", round(req_db_x, 1), round(max(0.1, t_db_x_in), 1), "mm", f"Vup={rx.vup_kN:.0f}kN, φRn0={rx.rn_panel_zone_kN:.0f}kN", passed=(t_db_x_in >= req_db_x - 0.1)))
            else:
                j_chks.append(CheckItem("ظرفیت برشی چشمه اتصال راستای X (بدون نیاز به مضاعف)", "10-2-10-6", round(rx.vup_kN, 1), round(max(1.0, rx.rn_panel_zone_kN), 1), "kN"))
        if ry and ry.has_beams:
            if req_db_y > 0.0:
                j_chks.append(CheckItem("ورق مضاعف چشمه اتصال راستای Y", "10-2-10-6", round(req_db_y, 1), round(max(0.1, t_db_y_in), 1), "mm", f"Vup={ry.vup_kN:.0f}kN, φRn0={ry.rn_panel_zone_kN:.0f}kN", passed=(t_db_y_in >= req_db_y - 0.1)))
            else:
                j_chks.append(CheckItem("ظرفیت برشی چشمه اتصال راستای Y (بدون نیاز به مضاعف)", "10-2-10-6", round(ry.vup_kN, 1), round(max(1.0, ry.rn_panel_zone_kN), 1), "kN"))

        if req_cp > 0.0 or t_cp_in > 0.0:
            j_chks.append(CheckItem(
                "ضخامت ورق پیوستگی / دیافراگم داخلی", "10-3-3-3-8",
                round(req_cp, 1), round(max(0.1, t_cp_in), 1), "mm",
                f"حداقل موردنیاز={req_cp:.0f}mm | ورودی={t_cp_in:.0f}mm",
                passed=(t_cp_in >= req_cp - 0.1),
            ))

        if is_cft_in or (rx and rx.is_cft) or (ry and ry.is_cft):
            j_chks.append(CheckItem(
                "سوراخ بتن‌ریزی دیافراگم CFT (D ≥ 150mm)", "10-3-5-7 / AISC 341",
                150.0, round(max(0.1, pour_d), 1), "mm",
                f"سوراخ هواگیری={vent_d:.0f}mm",
                passed=(pour_d >= 150.0),
            ))

        # اعمال ابعاد دستی روی خروجی JointPanelZoneResult جهت تزریق مستقیم به DXF و Tekla!
        for d_res, t_db_val in ((rx, t_db_x_in), (ry, t_db_y_in)):
            if d_res is None:
                continue
            d_res.t_doubler_each_mm = t_db_val
            d_res.doubler_plate_needed = (t_db_val > 0.0)
            d_res.doubler_mode = str(spec["doubler_mode"]) if t_db_val > 0.0 else "NONE"
            if d_res.doubler_mode == "BOX_THICKER_WALL" and col_bot.section is not None:
                d_res.box_pz_wall_thickness_mm = round(float(col_bot.section.tw or 0.0) * 1000.0 + t_db_val, 1)
            d_res.t_continuity_selected_mm = t_cp_in
            d_res.continuity_plate_needed = (t_cp_in > 0.0)
            d_res.continuity_mode = str(spec["continuity_mode"]) if t_cp_in > 0.0 else "NONE"
            if is_cft_in:
                d_res.is_cft = True
                d_res.cft_pour_hole_diam_mm = pour_d
                d_res.cft_vent_hole_diam_mm = vent_d

        jpz = JointPanelZoneResult(
            joint_name=jnt.name, story=jnt.story or col_bot.story, is_roof=jnt.is_roof,
            bottom_col_name=col_bot.name, bottom_col_label=col_bot.label, bottom_col_section=col_bot.section_name,
            above_col_name=col_top.name if col_top else "Roof",
            above_col_label=col_top.label if col_top else "Roof",
            above_col_section=col_top.section_name if col_top else "Roof",
            dir_x=rx, dir_y=ry,
        )
        joint_objs.append(jpz)

        dcr_vals = [float(c.dcr) for c in j_chks if c.capacity > 1e-6]
        dcr_j = round(max(dcr_vals), 3) if dcr_vals else 0.0
        ok_j = all(c.is_ok for c in j_chks) if j_chks else True
        worst_c = max(j_chks, key=lambda c: (0 if c.is_ok else 100.0) + float(c.dcr)) if j_chks else None

        if ok_j:
            n_ok += 1
        else:
            n_ng += 1

        member_results.append({
            "joint_name": jnt.name,
            "col_label": col_bot.label,
            "story": jpz.story,
            "section": col_bot.section_name,
            "req_db_xy": f"{req_db_x:.0f}/{req_db_y:.0f}",
            "req_cp": round(req_cp, 1),
            "max_dcr": dcr_j,
            "is_ok": ok_j,
            "governing": worst_c.name if worst_c else "-",
        })
        sc = (0.0 if ok_j else 100.0) + dcr_j
        if sc > gov_score:
            gov_score = sc
            gov_checks = j_chks
            gov_label = f"{col_bot.label} ({jpz.story})"

    audit = {
        "checked_count": len(member_results),
        "ok_count": n_ok,
        "ng_count": n_ng,
        "max_dcr": round(max(m["max_dcr"] for m in member_results), 3),
        "is_ok": (n_ng == 0),
        "governing_label": gov_label,
        "governing_check": (max(gov_checks, key=lambda c: (0 if c.is_ok else 100.0) + float(c.dcr)).name if gov_checks else "-"),
    }
    custom_type.audit_summary = audit
    return {
        "type_id": custom_type.type_id,
        "sub_type": spec["sub_type"],
        "mode": custom_type.mode,
        "spec": spec,
        "audit": audit,
        "member_results": sorted(member_results, key=lambda r: (r["is_ok"], -r["max_dcr"])),
        "governing_checks": [c.to_dict() for c in gov_checks],
        "warnings": [],
        "joint_objs": joint_objs,
    }


def seed_panel_zone_spec_from_auto_designer(
    snap: StructuralModelSnapshot,
    design_params: DesignParameters,
    custom_type: CustomTypeSpec,
    conn_results: Optional[Dict[str, ConnectionDesignResult]] = None,
) -> Dict[str, Any]:
    """استخراج پوش بحرانی ورق مضاعف و ورق پیوستگی مستقیماً از design/panel_zone.py."""
    jnt_pairs = _find_joints_for_columns(snap, list(custom_type.member_ids or []))
    if not jnt_pairs:
        raise ValueError(f"هیچ گره تیر-ستونی بالای ستون‌های تیپ «{custom_type.type_id}» یافت نشد.")
    rep_sec = jnt_pairs[0][1].section
    assert rep_sec is not None
    out = default_panel_zone_spec(custom_type.sub_type, rep_sec.d * 1000.0, rep_sec.bf * 1000.0, rep_sec.shape_family)
    max_db_x = max_db_y = max_cp = max_pour = max_vent = 0.0
    any_cft = False
    for jnt, _ in jnt_pairs:
        rx = _evaluate_panel_zone_direction(snap, jnt, "X", design_params, conn_results)
        ry = _evaluate_panel_zone_direction(snap, jnt, "Y", design_params, conn_results)
        if rx:
            if rx.doubler_plate_needed:
                max_db_x = max(max_db_x, float(rx.t_doubler_each_mm))
            if rx.continuity_plate_needed:
                max_cp = max(max_cp, float(rx.t_continuity_selected_mm))
            if rx.is_cft:
                any_cft = True
                max_pour = max(max_pour, float(rx.cft_pour_hole_diam_mm or 180.0))
                max_vent = max(max_vent, float(rx.cft_vent_hole_diam_mm or 25.0))
        if ry:
            if ry.doubler_plate_needed:
                max_db_y = max(max_db_y, float(ry.t_doubler_each_mm))
            if ry.continuity_plate_needed:
                max_cp = max(max_cp, float(ry.t_continuity_selected_mm))
            if ry.is_cft:
                any_cft = True
                max_pour = max(max_pour, float(ry.cft_pour_hole_diam_mm or 180.0))
                max_vent = max(max_vent, float(ry.cft_vent_hole_diam_mm or 25.0))
    out.update({
        "t_doubler_x_mm": round(max_db_x, 1),
        "t_doubler_y_mm": round(max_db_y, 1),
        "t_continuity_mm": round(max(max_cp, 15.0), 1) if max_cp > 0 else 0.0,
        "is_cft": any_cft,
        "cft_pour_hole_diam_mm": round(max_pour, 1) if any_cft else out["cft_pour_hole_diam_mm"],
        "cft_vent_hole_diam_mm": round(max_vent, 1) if any_cft else out["cft_vent_hole_diam_mm"],
    })
    return out


def apply_custom_panel_zones_to_results(
    snap: StructuralModelSnapshot,
    design_params: DesignParameters,
    registry: CustomTypeRegistry,
    existing_results: Optional[List[JointPanelZoneResult]] = None,
    conn_results: Optional[Dict[str, ConnectionDesignResult]] = None,
) -> Tuple[List[JointPanelZoneResult], Dict[str, Any]]:
    """تزریق گره‌های تیپ‌بندی‌شده چشمه اتصال به self.pz_results جهت خروجی DXF و Tekla."""
    pz_customs = [t for t in registry.types.values() if t.category == "PANEL_ZONE" and t.member_ids]
    if not pz_customs:
        raise ValueError("هیچ تیپ دستی چشمه اتصالی با ستون‌های منتسب‌شده تعریف نشده است.")

    by_joint: Dict[str, JointPanelZoneResult] = {
        j.joint_name: copy.deepcopy(j) for j in (existing_results or [])
    }
    applied_info: List[Dict[str, Any]] = []
    claimed_joints: set = set()

    for ct in pz_customs:
        ev = evaluate_custom_panel_zone_type(snap, design_params, ct, conn_results=conn_results)
        for jpz in ev["joint_objs"]:
            by_joint[jpz.joint_name] = jpz
            claimed_joints.add(jpz.joint_name)
        applied_info.append({
            "type_id": ct.type_id, "sub_type": ev["sub_type"], "mode": ct.mode,
            "joint_count": len(ev["joint_objs"]), "max_dcr": ev["audit"]["max_dcr"], "is_ok": ev["audit"]["is_ok"],
        })

    out_list = list(by_joint.values())
    return out_list, {
        "applied_custom_types": applied_info,
        "custom_joints_count": len(claimed_joints),
        "total_pz_joints": len(out_list),
    }


# ==============================================================================
# بخش ۳: پیوسته تیر روی تیر (CONTINUOUS_BEAM) — متصل مستقیم به design/continuous_beam.py
# ==============================================================================
def default_continuous_spec(
    sub_type: str = "ALT1",
    cross_d_mm: float = 360.0,
    cross_bf_mm: float = 170.0,
    cross_tf_mm: float = 12.7,
) -> Dict[str, Any]:
    alt = "ALT2" if str(sub_type or "ALT1").strip().upper() == "ALT2" else "ALT1"
    d = max(140.0, float(cross_d_mm or 360.0))
    bf = max(80.0, float(cross_bf_mm or 170.0))
    tf = max(6.0, float(cross_tf_mm or 12.7))
    b_top = max(70.0, _r5(bf - 20.0, 70.0))
    return {
        "sub_type": alt,
        "steel_grade": "ST37",
        "electrode_main": "E70",
        "gap_mm": 15.0,
        "top_plate_width_mm": b_top,
        "top_plate_thk_mm": max(20.0, _r5(max(20.0, tf + 8.0), 20.0)),
        "top_plate_ext_mm": 300.0,
        "aw_top_mm": 8.0,
        "angle_name": "L100x10" if d >= 300.0 else "L80x8",
        "angle_length_mm": max(120.0, _r5(d - 2.0 * tf - 70.0, 120.0)),
        "aw_angle_mm": 8.0,
        "aw_angle_sup_mm": 10.0,
        # ALT1: ورق نشیمن و سخت‌کننده ذوزنقه‌ای
        "seat_length_mm": 320.0,
        "seat_width_mm": max(180.0, _r5(bf + 20.0, 180.0)),
        "seat_thk_mm": 15.0,
        "stiff_thk_mm": 15.0,
        "aw_stiff_mm": 8.0,
        # ALT2: ورق پیوستگی بال تحتانی
        "bot_plate_width_mm": b_top,
        "bot_plate_thk_mm": max(15.0, _r5(tf + 4.0, 15.0)),
        "bot_plate_ext_mm": 300.0,
        "aw_bot_mm": 8.0,
        "demand_mode": "ETABS",      # ETABS | DIRECT
        "direct_Mu_kNm": 180.0,
        "direct_Vu_kN": 120.0,
    }


def normalize_continuous_spec(
    raw: Optional[Dict[str, Any]],
    sub_type: str = "ALT1",
    cross_d_mm: float = 360.0,
    cross_bf_mm: float = 170.0,
    cross_tf_mm: float = 12.7,
) -> Dict[str, Any]:
    alt = "ALT2" if str(sub_type or (raw.get("sub_type") if isinstance(raw, dict) else "ALT1") or "ALT1").strip().upper() == "ALT2" else "ALT1"
    out = default_continuous_spec(alt, cross_d_mm, cross_bf_mm, cross_tf_mm)
    if not raw or not isinstance(raw, dict):
        return out
    str_keys = ("steel_grade", "electrode_main", "angle_name", "demand_mode")
    for k, v in raw.items():
        if k not in out or v is None or v == "":
            continue
        if k in str_keys:
            out[k] = str(v).strip().upper() if k != "angle_name" else str(v).strip()
        else:
            try:
                out[k] = max(0.0, float(v))
            except Exception:
                pass
    out["sub_type"] = alt
    return out


def _find_crossings_for_beams(snap: StructuralModelSnapshot, beam_ids: List[str]) -> List[BeamCrossingData]:
    if not snap.beam_crossings:
        snap.detect_beam_crossings()
    bset = set(beam_ids)
    matched = [
        cr for cr in (snap.beam_crossings or [])
        if (cr.cross_beam_name in bset or cr.main_beam_name in bset)
        and cr.main_beam_name in snap.beams and cr.cross_beam_name in snap.beams
    ]
    return matched


def _spec_to_continuous_overrides(spec: Dict[str, Any]) -> Dict[str, Any]:
    alt = str(spec.get("sub_type", "ALT1")).upper()
    ov: Dict[str, Any] = {
        "alt_mode": alt,
        "top_plate_width_mm": float(spec["top_plate_width_mm"]),
        "top_plate_thk_mm": float(spec["top_plate_thk_mm"]),
        "top_plate_ext_mm": float(spec["top_plate_ext_mm"]),
        "aw_top_mm": float(spec["aw_top_mm"]),
        "angle_name": str(spec["angle_name"]),
        "angle_length_mm": float(spec["angle_length_mm"]),
        "aw_angle_mm": float(spec["aw_angle_mm"]),
        "aw_angle_sup_mm": float(spec["aw_angle_sup_mm"]),
    }
    if alt == "ALT1":
        ov.update({
            "seat_length_mm": float(spec["seat_length_mm"]),
            "seat_width_mm": float(spec["seat_width_mm"]),
            "seat_thk_mm": float(spec["seat_thk_mm"]),
            "stiff_thk_mm": float(spec["stiff_thk_mm"]),
            "aw_stiff_mm": float(spec["aw_stiff_mm"]),
        })
    else:
        ov.update({
            "bot_plate_width_mm": float(spec["bot_plate_width_mm"]),
            "bot_plate_thk_mm": float(spec["bot_plate_thk_mm"]),
            "bot_plate_ext_mm": float(spec["bot_plate_ext_mm"]),
            "aw_bot_mm": float(spec["aw_bot_mm"]),
        })
    return ov


def evaluate_custom_continuous_type(
    snap: StructuralModelSnapshot,
    design_params: DesignParameters,
    custom_type: CustomTypeSpec,
    spec_override: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """کنترل دسته‌ای تقاطع‌های پیوسته تیر روی تیر منتسب به تیپ با هسته مستقیم design/continuous_beam.py."""
    crossings = _find_crossings_for_beams(snap, list(custom_type.member_ids or []))
    if not crossings:
        raise ValueError(
            f"هیچ تقاطع پیوسته تیر-روی-تیری روی تیرهای منتسب به تیپ «{custom_type.type_id}» یافت نشد. "
            "تیرهای متقاطع (اصلی یا عبوری) دارای تقاطع پیوسته در مدل را انتخاب کنید."
        )

    rep_cb = snap.beams[crossings[0].cross_beam_name]
    rs = rep_cb.section
    spec = normalize_continuous_spec(
        spec_override if spec_override is not None else custom_type.spec,
        sub_type=custom_type.sub_type,
        cross_d_mm=(rs.d * 1000.0) if rs else 360.0,
        cross_bf_mm=(rs.bf * 1000.0) if rs else 170.0,
        cross_tf_mm=(rs.tf * 1000.0) if rs else 12.7,
    )
    is_52 = "52" in str(spec.get("steel_grade", "ST37")).upper()
    cfg = ContinuousBeamConfig(
        steel_grade="ST52" if is_52 else "ST37",
        fy_plate_mpa=360.0 if is_52 else 240.0,
        fu_plate_mpa=520.0 if is_52 else 370.0,
        electrode_main=str(spec.get("electrode_main", "E70")).upper(),
        gap_mm=float(spec.get("gap_mm", 15.0)),
    )
    ov = _spec_to_continuous_overrides(spec)
    direct_mode = (str(spec.get("demand_mode", "ETABS")).upper() == "DIRECT")

    member_results: List[Dict[str, Any]] = []
    cr_details: List[Tuple[BeamCrossingData, ContinuousBeamDemand, ContinuousBeamResult]] = []
    gov_res: Optional[ContinuousBeamResult] = None
    gov_score = -1.0
    n_ok = 0
    n_ng = 0

    for cr in crossings:
        mb = snap.beams[cr.main_beam_name]
        cb = snap.beams[cr.cross_beam_name]
        dem = _estimate_crossing_demands(cr, mb, cb, cfg)
        dem.alt_mode = str(spec["sub_type"]).upper()
        if direct_mode:
            dem.mu_kNm = max(10.0, float(spec["direct_Mu_kNm"]))
            dem.vu_kN = max(10.0, float(spec["direct_Vu_kN"]))
            dem.demand_source = "نیروی دستی"
        res = design_continuous_beam_connection(dem, cfg, overrides=ov)
        res.type_id = custom_type.type_id

        ok_i = bool(res.all_checks_ok)
        dcr_i = round(float(res.max_dcr), 3)
        worst_c = max(res.checks, key=lambda c: (0 if c.is_ok else 100.0) + float(c.dcr)) if res.checks else None
        if ok_i:
            n_ok += 1
        else:
            n_ng += 1

        member_results.append({
            "crossing_id": cr.crossing_id,
            "story": cr.story,
            "pair": f"{mb.label}({mb.section_name}) × {cb.label}({cb.section_name})",
            "mu_kNm": round(dem.mu_kNm, 1),
            "vu_kN": round(dem.vu_kN, 1),
            "max_dcr": dcr_i,
            "is_ok": ok_i,
            "governing": worst_c.name if worst_c else "-",
        })
        cr_details.append((cr, dem, res))
        sc = (0.0 if ok_i else 100.0) + dcr_i
        if sc > gov_score:
            gov_score = sc
            gov_res = res

    assert gov_res is not None
    audit = {
        "checked_count": len(member_results),
        "ok_count": n_ok,
        "ng_count": n_ng,
        "max_dcr": round(max(m["max_dcr"] for m in member_results), 3),
        "is_ok": (n_ng == 0),
        "governing_label": f"{gov_res.demand.main_beam_label}×{gov_res.demand.cross_beam_label} ({gov_res.demand.story})",
        "governing_check": (max(gov_res.checks, key=lambda c: (0 if c.is_ok else 100.0) + float(c.dcr)).name if gov_res.checks else "-"),
    }
    custom_type.audit_summary = audit
    return {
        "type_id": custom_type.type_id,
        "sub_type": spec["sub_type"],
        "mode": custom_type.mode,
        "spec": spec,
        "audit": audit,
        "member_results": sorted(member_results, key=lambda r: (r["is_ok"], -r["max_dcr"])),
        "governing_checks": [c.to_dict() for c in gov_res.checks],
        "warnings": list(gov_res.warnings or []),
        "design_result_obj": gov_res,
        "config_obj": cfg,
        "cr_details": cr_details,
    }


def seed_continuous_spec_from_auto_designer(
    snap: StructuralModelSnapshot,
    design_params: DesignParameters,
    custom_type: CustomTypeSpec,
) -> Dict[str, Any]:
    """بارگذاری ابعاد خودکار اتصال پیوسته مستقیماً از design/continuous_beam.py."""
    crossings = _find_crossings_for_beams(snap, list(custom_type.member_ids or []))
    if not crossings:
        raise ValueError(f"هیچ تقاطع پیوسته‌ای روی تیرهای تیپ «{custom_type.type_id}» یافت نشد.")
    cfg = ContinuousBeamConfig()
    dems = [_estimate_crossing_demands(cr, snap.beams[cr.main_beam_name], snap.beams[cr.cross_beam_name], cfg) for cr in crossings]
    gov = max(dems, key=lambda d: (d.mu_kNm, d.vu_kN))
    gov.alt_mode = "ALT2" if str(custom_type.sub_type or "").upper() == "ALT2" else "ALT1"
    res = design_continuous_beam_connection(gov, cfg, overrides=None)
    g = res.geometry or {}
    out = default_continuous_spec(gov.alt_mode, gov.cross_d_mm, gov.cross_bf_mm, gov.cross_tf_mm)
    out.update({
        "steel_grade": "ST52" if "52" in str(res.steel_grade) else "ST37",
        "electrode_main": res.electrode_main or "E70",
        "direct_Mu_kNm": round(gov.mu_kNm, 1),
        "direct_Vu_kN": round(gov.vu_kN, 1),
    })
    for k in list(out.keys()):
        if k in g and g[k] is not None:
            out[k] = g[k]
    return out


def apply_custom_continuous_to_summary(
    snap: StructuralModelSnapshot,
    design_params: DesignParameters,
    registry: CustomTypeRegistry,
    existing_summary: Optional[ContinuousTypificationSummary] = None,
) -> Tuple[ContinuousTypificationSummary, Dict[str, Any]]:
    """تزریق تیپ‌های دستی پیوسته تیر روی تیر به ContinuousTypificationSummary (self.continuous_summary)."""
    cb_customs = [t for t in registry.types.values() if t.category == "CONTINUOUS_BEAM" and t.member_ids]
    if not cb_customs:
        raise ValueError("هیچ تیپ دستی اتصال پیوسته‌ای با تیرهای منتسب‌شده تعریف نشده است.")

    if existing_summary is None:
        summary = ContinuousTypificationSummary(config=ContinuousBeamConfig())
    else:
        summary = copy.deepcopy(existing_summary)

    custom_groups: List[ContinuousTypeGroup] = []
    claimed_cids: set = set()
    applied_info: List[Dict[str, Any]] = []

    for ct in cb_customs:
        ev = evaluate_custom_continuous_type(snap, design_params, ct)
        gov_res: ContinuousBeamResult = ev["design_result_obj"]
        if ct.mode == "AS_SPECIFIED":
            gov_res.warnings.insert(0, f"تیپ «{ct.type_id}» در حالت قفل ابعاد مصوب (AS_SPECIFIED) برای خروجی مستقیم CAD و Tekla ثبت شده است.")

        cids: List[str] = []
        tags: List[str] = []
        st_counts: Dict[str, int] = {}
        for cr, dem, _ in ev["cr_details"]:
            claimed_cids.add(cr.crossing_id)
            cids.append(cr.crossing_id)
            tags.append(f"{cr.story}:{dem.main_beam_label}×{dem.cross_beam_label}")
            st_counts[cr.story] = st_counts.get(cr.story, 0) + 1
            summary.crossing_to_type_id[cr.crossing_id] = ct.type_id
            summary.crossing_demands[cr.crossing_id] = dem
            summary.crossings_raw[cr.crossing_id] = cr

        grp = ContinuousTypeGroup(
            type_id=ct.type_id,
            alt_mode=gov_res.alt_mode,
            conn_title_fa=gov_res.conn_title_fa,
            main_section=gov_res.demand.main_section,
            cross_section=gov_res.demand.cross_section,
            crossing_ids=cids,
            member_tags=tags,
            stories=sorted(st_counts.keys()),
            story_counts=st_counts,
            governing_crossing_id=gov_res.demand.crossing_id,
            governing_mu_kNm=gov_res.demand.mu_kNm,
            governing_vu_kN=gov_res.demand.vu_kN,
            design_result=gov_res,
            is_custom_edited=True,
        )
        custom_groups.append(grp)
        applied_info.append({
            "type_id": ct.type_id, "sub_type": gov_res.alt_mode, "mode": ct.mode,
            "crossing_count": len(cids), "max_dcr": ev["audit"]["max_dcr"], "is_ok": ev["audit"]["is_ok"],
        })

    custom_tids = {g.type_id for g in custom_groups}
    rem_auto: List[ContinuousTypeGroup] = []
    for old_g in (summary.types or []):
        if old_g.type_id in custom_tids:
            continue
        keep_idx = [i for i, cid in enumerate(old_g.crossing_ids) if cid not in claimed_cids]
        if not keep_idx:
            continue
        old_g.crossing_ids = [old_g.crossing_ids[i] for i in keep_idx]
        if len(old_g.member_tags) >= len(keep_idx):
            old_g.member_tags = [old_g.member_tags[i] for i in keep_idx if i < len(old_g.member_tags)]
        st_c: Dict[str, int] = {}
        for cid in old_g.crossing_ids:
            cr_k = summary.crossings_raw.get(cid)
            if cr_k:
                st_c[cr_k.story] = st_c.get(cr_k.story, 0) + 1
        old_g.story_counts = st_c
        old_g.stories = sorted(st_c.keys())
        rem_auto.append(old_g)

    summary.types = custom_groups + rem_auto
    summary.total_types = len(summary.types)
    summary.total_crossings = sum(len(g.crossing_ids) for g in summary.types)
    summary.total_alt1 = sum(len(g.crossing_ids) for g in summary.types if g.alt_mode == "ALT1")
    summary.total_alt2 = sum(len(g.crossing_ids) for g in summary.types if g.alt_mode == "ALT2")
    summary.ok_types = sum(1 for g in summary.types if g.design_result and g.design_result.all_checks_ok)
    summary.ng_types = summary.total_types - summary.ok_types

    return summary, {
        "applied_custom_types": applied_info,
        "custom_crossings_count": len(claimed_cids),
        "remaining_auto_types": len(rem_auto),
        "total_types": summary.total_types,
        "total_crossings": summary.total_crossings,
    }
