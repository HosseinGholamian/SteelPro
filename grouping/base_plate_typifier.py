# -*- coding: utf-8 -*-
"""
grouping/base_plate_typifier.py
تیپ‌بندی کارگاهی کف‌ستون‌های پروژه (BP-1, BP-2, ...) با پشتیبانی کامل از:
  - ثبت مشخصات و مختصات پلان (x, y, z) تک‌تک ستون‌های هر تیپ برای نمایش روی پلان و ممیزی عضو‌به‌عضو
  - ویرایش و بازکنترل تکی هر تیپ توسط مهندس (override_base_plate_type / reset_base_plate_type)
  - همگام‌سازی کامل آمار، وزن، Word، Excel، DXF و Tekla پس از هر ویرایش تکی
"""

from __future__ import annotations

import copy
import math
from dataclasses import dataclass, field, asdict
from typing import Any, Dict, List, Optional, Tuple

from config.project_config import DesignParameters
from core.models import BraceData, ColumnData, StructuralModelSnapshot
from design.base_plate import (
    BasePlateDesignResult,
    BasePlateParams,
    design_single_base_plate,
    extract_column_base_demands,
    find_base_columns,
)


@dataclass
class BasePlateTypeGroup:
    type_id: str                            # BP-1, BP-2, ...
    section_name: str
    shape_family: str
    is_cft: bool
    stories: List[str] = field(default_factory=list)
    story_counts: Dict[str, int] = field(default_factory=dict)
    member_col_names: List[str] = field(default_factory=list)
    member_col_labels: List[str] = field(default_factory=list)
    member_records: List[Dict[str, Any]] = field(default_factory=list)
    member_count: int = 0
    is_custom_override: bool = False
    design_result: Optional[BasePlateDesignResult] = None

    # پوش نیروهای تیپ برای بازطراحی و بازکنترل تکی سریع بدون تکرار استخراج
    envelope_demands: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "type_id": self.type_id,
            "section_name": self.section_name,
            "shape_family": self.shape_family,
            "is_cft": self.is_cft,
            "stories": list(self.stories),
            "story_counts": dict(self.story_counts),
            "member_col_names": list(self.member_col_names),
            "member_col_labels": list(self.member_col_labels),
            "member_records": list(self.member_records),
            "member_count": self.member_count,
            "is_custom_override": self.is_custom_override,
            "design_result": self.design_result.to_dict() if self.design_result else None,
        }


@dataclass
class BasePlateProjectSummary:
    params: BasePlateParams
    story_filter: str = "ALL"
    types: List[BasePlateTypeGroup] = field(default_factory=list)
    col_to_type_id: Dict[str, str] = field(default_factory=dict)
    total_base_columns: int = 0
    total_ok: int = 0
    total_ng: int = 0
    total_anchors: int = 0
    total_stiffened: int = 0
    total_shear_keys: int = 0
    total_steel_weight_kg: float = 0.0

    def recompute_totals(self) -> None:
        self.total_base_columns = sum(g.member_count for g in self.types)
        self.total_ok = 0
        self.total_ng = 0
        self.total_anchors = 0
        self.total_stiffened = 0
        self.total_shear_keys = 0
        self.total_steel_weight_kg = 0.0
        for g in self.types:
            r = g.design_result
            if r is None:
                continue
            if r.is_ok:
                self.total_ok += g.member_count
            else:
                self.total_ng += g.member_count
            self.total_anchors += r.n_anchors_total * g.member_count
            if r.has_stiffeners:
                self.total_stiffened += g.member_count
            if r.has_shear_key:
                self.total_shear_keys += g.member_count
            self.total_steel_weight_kg += r.weight_steel_kg * g.member_count

    def to_dict(self) -> Dict[str, Any]:
        plan_cols: List[Dict[str, Any]] = []
        xs, ys = [], []
        for g in self.types:
            r = g.design_result
            pl_lbl = f"PL {r.B_mm:.0f}×{r.D_mm:.0f}×{r.tp_mm:.0f}" if r else "-"
            anc_lbl = f"{r.n_anchors_total}Ø{r.anchor_diam_draw_mm:.0f}" if r else "-"
            for m in g.member_records:
                xs.append(float(m["x_m"]))
                ys.append(float(m["y_m"]))
                plan_cols.append({
                    "type_id": g.type_id,
                    "col_name": m["name"],
                    "col_label": m["label"],
                    "story": m["story"],
                    "section_name": g.section_name,
                    "x_m": m["x_m"],
                    "y_m": m["y_m"],
                    "z_bot_m": m["z_bot_m"],
                    "B_mm": r.B_mm if r else 500.0,
                    "D_mm": r.D_mm if r else 500.0,
                    "plate_spec": pl_lbl,
                    "anchor_spec": anc_lbl,
                    "dcr": r.max_dcr if r else 0.0,
                    "is_ok": bool(r.is_ok) if r else False,
                    "is_custom": bool(g.is_custom_override),
                })
        bounds = {
            "x_min": round(min(xs), 3) if xs else 0.0,
            "x_max": round(max(xs), 3) if xs else 10.0,
            "y_min": round(min(ys), 3) if ys else 0.0,
            "y_max": round(max(ys), 3) if ys else 10.0,
        }
        return {
            "params": asdict(self.params),
            "story_filter": self.story_filter,
            "total_types": len(self.types),
            "total_base_columns": self.total_base_columns,
            "total_ok": self.total_ok,
            "total_ng": self.total_ng,
            "total_anchors": self.total_anchors,
            "total_stiffened": self.total_stiffened,
            "total_shear_keys": self.total_shear_keys,
            "total_steel_weight_kg": round(self.total_steel_weight_kg, 1),
            "types": [t.to_dict() for t in self.types],
            "col_to_type_id": dict(self.col_to_type_id),
            "plan_columns": plan_cols,
            "plan_bounds": bounds,
        }


def _detect_col_is_cft(col: ColumnData) -> bool:
    """تشخیص هوشمند ستون CFT (پر از بتن) از روی نام مقطع، متریال یا زیرشکل‌های Section Designer در ETABS."""
    sn_u = str(col.section_name or "").upper()
    if any(k in sn_u for k in ("CFT", "CFST", "CONC", "FILLED", "-C25", "-C30", "-C35", "-C40", "-C45", "-C50", "-C60")):
        return True
    sec = col.section
    if sec is not None:
        if "CONC" in str(getattr(sec, "material_name", "") or "").upper():
            return True
        for sub in (getattr(sec, "sd_subshapes", None) or []):
            s_txt = " ".join(str(v) for v in (sub.values() if isinstance(sub, dict) else [sub])).upper()
            if any(ck in s_txt for ck in ("CONC", "C25", "C30", "C35", "C40", "C45", "C50", "REBAR")):
                return True
    return False


def _find_braces_at_column_bottom(col: ColumnData, snap: StructuralModelSnapshot) -> List[BraceData]:
    bx, by, bz = col.coord_i if col.coord_i[2] <= col.coord_j[2] else col.coord_j
    hits: List[BraceData] = []
    for br in snap.braces.values():
        for px, py, pz in (br.coord_i, br.coord_j):
            if abs(px - bx) <= 0.30 and abs(py - by) <= 0.30 and abs(pz - bz) <= 0.35:
                hits.append(br)
                break
    return hits


def run_base_plate_typification(
    snap: StructuralModelSnapshot,
    design_params: DesignParameters,
    bp_params: Optional[BasePlateParams] = None,
    story_filter: str = "ALL",
) -> BasePlateProjectSummary:
    """شناسایی تمام ستون‌های پایه، استخراج پوش لرزه‌ای بند ۱۰-۳-۲-۱۴، تیپ‌بندی و طراحی کارگاهی BP-1..BP-N."""
    bpp = bp_params or BasePlateParams()
    base_cols = find_base_columns(snap, story_filter=story_filter)
    summary = BasePlateProjectSummary(params=bpp, story_filter=story_filter, total_base_columns=len(base_cols))
    if not base_cols:
        return summary

    groups_map: Dict[str, List[Tuple[ColumnData, Dict[str, Any]]]] = {}
    for col in base_cols:
        brs = _find_braces_at_column_bottom(col, snap)
        dem = extract_column_base_demands(col, snap, design_params, bpp, connected_braces=brs)
        groups_map.setdefault(col.section_name, []).append((col, dem))

    ordered_keys = sorted(
        groups_map.keys(),
        key=lambda k: (-len(groups_map[k]), -(groups_map[k][0][0].section.d if groups_map[k][0][0].section else 0.0), k),
    )

    for idx, sec_name in enumerate(ordered_keys, start=1):
        tid = f"BP-{idx}"
        items = groups_map[sec_name]
        rep_col = items[0][0]
        sec = rep_col.section
        assert sec is not None
        max_pu_c = max(d["pu_comp_kN"] for _, d in items)
        min_pu_c_at_m = min((float(d.get("pu_comp_min_kN", d["pu_comp_kN"]) or 0.0) for _, d in items), default=max_pu_c)
        max_pu_t = max(d["pu_tens_kN"] for _, d in items)
        max_mux = max(d["mux_kNm"] for _, d in items)
        max_muy = max(d["muy_kNm"] for _, d in items)
        max_vx = max(d["vx_kN"] for _, d in items)
        max_vy = max(d["vy_kN"] for _, d in items)
        max_br_h = max(d["brace_h_kN"] for _, d in items)
        gov_item = max(items, key=lambda x: (x[1]["meq_kNm"], x[1]["veq_kN"], x[1]["pu_comp_kN"]))
        gov_col, gov_d = gov_item

        pu_in = -max_pu_t if (max_pu_c < 1.0 and max_pu_t > 1.0) else max_pu_c
        col_d_mm = sec.d * 1000.0
        col_bf_mm = (sec.bf if sec.bf > 0 else sec.d) * 1000.0
        col_tf_mm = max(6.0, sec.tf * 1000.0)
        col_tw_mm = max(6.0, sec.tw * 1000.0)
        h_eff = float(gov_d.get("story_height_m", gov_col.length_real or gov_col.length_geom or 4.0))

        res = design_single_base_plate(
            col_name=gov_col.name,
            col_label=gov_col.label,
            story=gov_col.story,
            section_name=sec_name,
            shape_family=sec.shape_family,
            col_d_mm=col_d_mm,
            col_bf_mm=col_bf_mm,
            col_tf_mm=col_tf_mm,
            col_tw_mm=col_tw_mm,
            Pu_kN=pu_in,
            Mux_kNm=max_mux,
            Muy_kNm=max_muy,
            Vx_kN=max_vx,
            Vy_kN=max_vy,
            bp_params=bpp,
            Pu_tension_kN=max_pu_t,
            Pu_comp_min_kN=min_pu_c_at_m,
            col_height_m=h_eff,
            brace_horiz_kN=max_br_h,
            gov_combo=gov_d["gov_combo"],
            demand_source=gov_d["source"],
            is_demand_critical_weld=gov_d["is_demand_critical_weld"],
            detected_is_cft=_detect_col_is_cft(rep_col),
        )

        st_counts: Dict[str, int] = {}
        m_recs: List[Dict[str, Any]] = []
        for c, dm in items:
            st_counts[c.story] = st_counts.get(c.story, 0) + 1
            bx, by, bz = c.coord_i if c.coord_i[2] <= c.coord_j[2] else c.coord_j
            m_recs.append({
                "name": c.name,
                "label": c.label,
                "story": c.story,
                "x_m": round(float(bx), 3),
                "y_m": round(float(by), 3),
                "z_bot_m": round(float(bz), 3),
                "height_m": round(float(dm.get("story_height_m", c.length_geom or 4.0)), 2),
                "pu_comp_kN": round(float(dm["pu_comp_kN"]), 1),
                "pu_tens_kN": round(float(dm["pu_tens_kN"]), 1),
                "mux_kNm": round(float(dm["mux_kNm"]), 1),
                "muy_kNm": round(float(dm["muy_kNm"]), 1),
                "meq_kNm": round(float(dm["meq_kNm"]), 1),
                "vx_kN": round(float(dm["vx_kN"]), 1),
                "vy_kN": round(float(dm["vy_kN"]), 1),
                "veq_kN": round(float(dm["veq_kN"]), 1),
                "brace_h_kN": round(float(dm["brace_h_kN"]), 1),
                "dcr": round(float(res.max_dcr), 3),
                "is_ok": bool(res.is_ok),
            })

        stories_u = sorted(st_counts.keys())
        grp = BasePlateTypeGroup(
            type_id=tid,
            section_name=sec_name,
            shape_family=res.shape_family,
            is_cft=res.is_cft,
            stories=stories_u,
            story_counts=st_counts,
            member_col_names=[c.name for c, _ in items],
            member_col_labels=[c.label for c, _ in items],
            member_records=m_recs,
            member_count=len(items),
            is_custom_override=False,
            design_result=res,
            envelope_demands={
                "col_name": gov_col.name, "col_label": gov_col.label, "story": gov_col.story,
                "shape_family": sec.shape_family,
                "col_d_mm": col_d_mm, "col_bf_mm": col_bf_mm, "col_tf_mm": col_tf_mm, "col_tw_mm": col_tw_mm,
                "Pu_kN": pu_in, "Pu_tension_kN": max_pu_t, "Pu_comp_min_kN": min_pu_c_at_m,
                "Mux_kNm": max_mux, "Muy_kNm": max_muy,
                "Vx_kN": max_vx, "Vy_kN": max_vy,
                "col_height_m": h_eff, "brace_horiz_kN": max_br_h,
                "gov_combo": gov_d["gov_combo"], "demand_source": gov_d["source"],
                "is_demand_critical_weld": gov_d["is_demand_critical_weld"],
                "detected_is_cft": _detect_col_is_cft(rep_col),
            },
        )
        summary.types.append(grp)
        for c, _ in items:
            summary.col_to_type_id[c.name] = tid

    summary.recompute_totals()
    return summary


def override_base_plate_type(
    summary: BasePlateProjectSummary,
    type_id: str,
    overrides: Optional[Dict[str, Any]] = None,
    reset_to_auto: bool = False,
) -> BasePlateTypeGroup:
    """
    ویرایش و بازکنترل تکی یک تیپ کف‌ستون (BP-i) با متغیرهای دلخواه مهندس
    (B, D, tp، چیدمان/تعداد/قطر/رده میل‌مهار، لچکی، کلید برشی، گروت، فولاد ورق، گیرداری و روش).
    """
    grp = next((g for g in summary.types if g.type_id == type_id), None)
    if grp is None:
        raise ValueError(f"تیپ کف‌ستون '{type_id}' یافت نشد.")
    env = grp.envelope_demands
    if not env:
        raise ValueError(f"اطلاعات پوش نیرویی تیپ '{type_id}' برای بازکنترل موجود نیست.")

    base_d = asdict(summary.params)
    if not reset_to_auto and overrides:
        for k, v in overrides.items():
            if v is not None and k in BasePlateParams.__dataclass_fields__:
                base_d[k] = v
        # همگام‌سازی fu ورق با fy انتخابی
        fy_v = float(base_d.get("plate_fy_mpa", 240.0) or 240.0)
        base_d["plate_fu_mpa"] = 510.0 if fy_v >= 340.0 else 370.0
    else:
        for k in (
            "override_B_mm", "override_D_mm", "override_tp_mm", "override_edge_dist_mm",
            "override_n_anchors", "override_anchor_diam_mm",
            "override_stiffener_thk_mm", "override_stiffener_height_mm",
            "override_shear_key_profile", "override_shear_key_length_mm",
        ):
            if k in base_d:
                base_d[k] = "" if "profile" in k else 0.0

    bpp = BasePlateParams.from_dict(base_d)
    new_res = design_single_base_plate(
        col_name=str(env["col_name"]),
        col_label=str(env["col_label"]),
        story=str(env["story"]),
        section_name=grp.section_name,
        shape_family=str(env["shape_family"]),
        col_d_mm=float(env["col_d_mm"]),
        col_bf_mm=float(env["col_bf_mm"]),
        col_tf_mm=float(env["col_tf_mm"]),
        col_tw_mm=float(env["col_tw_mm"]),
        Pu_kN=float(env["Pu_kN"]),
        Mux_kNm=float(env["Mux_kNm"]),
        Muy_kNm=float(env["Muy_kNm"]),
        Vx_kN=float(env["Vx_kN"]),
        Vy_kN=float(env["Vy_kN"]),
        bp_params=bpp,
        Pu_tension_kN=float(env["Pu_tension_kN"]),
        Pu_comp_min_kN=float(env.get("Pu_comp_min_kN", 0.0) or 0.0),
        col_height_m=float(env["col_height_m"]),
        brace_horiz_kN=float(env["brace_horiz_kN"]),
        gov_combo=str(env["gov_combo"]),
        demand_source=str(env["demand_source"]),
        is_demand_critical_weld=bool(env["is_demand_critical_weld"]),
        detected_is_cft=env.get("detected_is_cft", None),
    )
    new_res.is_custom_override = (not reset_to_auto)
    grp.design_result = new_res
    grp.is_custom_override = (not reset_to_auto)
    for m in grp.member_records:
        m["dcr"] = round(float(new_res.max_dcr), 3)
        m["is_ok"] = bool(new_res.is_ok)
    summary.recompute_totals()
    return grp
