# -*- coding: utf-8 -*-
"""
grouping/base_plate_typifier.py
تیپ‌بندی کارگاهی کف‌ستون‌های پروژه (BP-1, BP-2, ...):
  - گروه‌بندی ستون‌های متکی بر پی بر اساس (مقطع ستون + نوع تکیه‌گاه + بازه نیرو)
  - طراحی هر تیپ بر اساس پوش بحرانی‌ترین نیروهای اعضای آن تیپ (مطابق روش استاندارد برج زاگرس)
  - محاسبه آمار کل، وزن فولاد، تعداد میل‌مهار و کلیدهای برشی برای UI، Word، Excel، DXF و Tekla
"""

from __future__ import annotations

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
    member_col_names: List[str] = field(default_factory=list)
    member_col_labels: List[str] = field(default_factory=list)
    member_count: int = 0
    design_result: Optional[BasePlateDesignResult] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "type_id": self.type_id,
            "section_name": self.section_name,
            "shape_family": self.shape_family,
            "is_cft": self.is_cft,
            "stories": list(self.stories),
            "member_col_names": list(self.member_col_names),
            "member_col_labels": list(self.member_col_labels),
            "member_count": self.member_count,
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

    def to_dict(self) -> Dict[str, Any]:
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
        }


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

    # گروه‌بندی کارگاهی بر اساس مقطع ستون (برای کمترین تعداد تیپ اجرایی در کارگاه)
    groups_map: Dict[str, List[Tuple[ColumnData, Dict[str, Any]]]] = {}
    for col in base_cols:
        brs = _find_braces_at_column_bottom(col, snap)
        dem = extract_column_base_demands(col, snap, design_params, bpp, connected_braces=brs)
        groups_map.setdefault(col.section_name, []).append((col, dem))

    # مرتب‌سازی تیپ‌ها بر اساس بیشترین تعداد ستون (سپس بزرگ‌ترین ابعاد مقطع)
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
        # پوش بحرانی‌ترین نیروها میان اعضای این تیپ (رویکرد ایمن و استاندارد کارگاهی)
        max_pu_c = max(d["pu_comp_kN"] for _, d in items)
        max_pu_t = max(d["pu_tens_kN"] for _, d in items)
        max_mux = max(d["mux_kNm"] for _, d in items)
        max_muy = max(d["muy_kNm"] for _, d in items)
        max_vx = max(d["vx_kN"] for _, d in items)
        max_vy = max(d["vy_kN"] for _, d in items)
        max_br_h = max(d["brace_h_kN"] for _, d in items)
        gov_item = max(items, key=lambda x: (x[1]["meq_kNm"], x[1]["pu_comp_kN"], x[1]["veq_kN"]))
        gov_col, gov_d = gov_item

        # اگر کشش خالص بحرانی‌تر از فشار باشد (Pu_comp ≈ 0 و Pu_tens > 0)، علامت منفی می‌فرستیم
        pu_in = -max_pu_t if (max_pu_c < 1.0 and max_pu_t > 1.0) else max_pu_c
        res = design_single_base_plate(
            col_name=gov_col.name,
            col_label=gov_col.label,
            story=gov_col.story,
            section_name=sec_name,
            shape_family=sec.shape_family,
            col_d_mm=sec.d * 1000.0,
            col_bf_mm=(sec.bf if sec.bf > 0 else sec.d) * 1000.0,
            col_tf_mm=max(6.0, sec.tf * 1000.0),
            col_tw_mm=max(6.0, sec.tw * 1000.0),
            Pu_kN=pu_in,
            Mux_kNm=max_mux,
            Muy_kNm=max_muy,
            Vx_kN=max_vx,
            Vy_kN=max_vy,
            bp_params=bpp,
            Pu_tension_kN=max_pu_t,
            col_height_m=float(gov_col.length_real or gov_col.length_geom or 4.0),
            brace_horiz_kN=max_br_h,
            gov_combo=gov_d["gov_combo"],
            demand_source=gov_d["source"],
            is_demand_critical_weld=gov_d["is_demand_critical_weld"],
        )

        stories_u = sorted(set(c.story for c, _ in items))
        grp = BasePlateTypeGroup(
            type_id=tid,
            section_name=sec_name,
            shape_family=res.shape_family,
            is_cft=res.is_cft,
            stories=stories_u,
            member_col_names=[c.name for c, _ in items],
            member_col_labels=[c.label for c, _ in items],
            member_count=len(items),
            design_result=res,
        )
        summary.types.append(grp)
        for c, _ in items:
            summary.col_to_type_id[c.name] = tid
        if res.is_ok:
            summary.total_ok += len(items)
        else:
            summary.total_ng += len(items)
        summary.total_anchors += res.n_anchors_total * len(items)
        if res.has_stiffeners:
            summary.total_stiffened += len(items)
        if res.has_shear_key:
            summary.total_shear_keys += len(items)
        summary.total_steel_weight_kg += res.weight_steel_kg * len(items)

    return summary
