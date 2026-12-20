# -*- coding: utf-8 -*-
"""
tekla_link/payload_builder.py
تولید فایل میانی استاندارد JSON (tekla_transfer.json) از روی مدل طراحی‌شده SteelConnPro
برای ارسال به پروسس مجزای Tekla Open API (فاز ۱: آکس‌ها + ستون‌ها + تیرها + مهاربندها + درپوش بام).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from core.models import StructuralModelSnapshot
from bim.geometry_engine import StructuralGeometryResolver
from tekla_link.profile_mapper import map_section_to_tekla_profile


@dataclass
class TeklaTransferOptions:
    story_filter: str = "ALL"
    include_grid: bool = True
    include_columns: bool = True
    include_beams: bool = True
    include_braces: bool = True
    include_roof_caps: bool = True
    align_tos: bool = True


def _fmt_grid_coords(vals_mm: Sequence[float]) -> str:
    if not vals_mm:
        return "0.0"
    sv = sorted(float(v) for v in vals_mm)
    parts = [f"{sv[0]:.1f}"]
    for i in range(1, len(sv)):
        diff = max(100.0, sv[i] - sv[i - 1])
        parts.append(f"{diff:.1f}")
    return " ".join(parts)


def build_tekla_frame_payload(
    snap: StructuralModelSnapshot,
    project_name: str,
    typ_summary: Optional[Any] = None,
    simple_summary: Optional[Any] = None,
    simple_bolted_summary: Optional[Any] = None,
    stiffener_results: Optional[Sequence[Any]] = None,
    options: Optional[TeklaTransferOptions] = None,
) -> Dict[str, Any]:
    opts = options or TeklaTransferOptions()

    rigid_type_by_beam: Dict[str, Tuple[str, str, float]] = {}
    if typ_summary and getattr(typ_summary, "types", None):
        tmap = {g.type_id: g for g in typ_summary.types}
        for bnm, tid in (getattr(typ_summary, "beam_to_type_id", None) or {}).items():
            grp = tmap.get(tid)
            if grp and getattr(grp, "design_result", None):
                dr = grp.design_result
                ct = (getattr(dr, "conn_type", "") or "").upper()
                fc = getattr(dr, "flange_connection", None) or {}
                top_pl_t = 0.0
                if ct == "BFP":
                    top_pl_t = float(fc.get("plate_thickness_mm", 0.0) or 0.0)
                elif ct == "WFP":
                    top_pl_t = float((fc.get("plate_top", {}) or {}).get("t_mm", 0.0) or 0.0)
                rigid_type_by_beam[bnm] = (ct, tid, top_pl_t)

    simple_type_by_end: Dict[Tuple[str, str], str] = {}
    simple_demands_by_end: Dict[Tuple[str, str], Any] = {}
    for summ in (simple_summary, simple_bolted_summary):
        if summ is None or not getattr(summ, "types", None):
            continue
        tmap_s = {g.type_id: g for g in summ.types}
        for ekey, tid in (getattr(summ, "end_to_type_id", None) or {}).items():
            if "@" in ekey and tid in tmap_s:
                bnm, et = ekey.rsplit("@", 1)
                simple_type_by_end[(bnm, et)] = f"{tmap_s[tid].conn_type}:{tid}"
        for ekey, dem in (getattr(summ, "end_demands", None) or {}).items():
            if "@" in ekey:
                bnm, et = ekey.rsplit("@", 1)
                simple_demands_by_end[(bnm, et)] = dem

    stiff_by_beam = {
        getattr(sr, "beam_name", ""): sr
        for sr in (stiffener_results or ())
        if getattr(sr, "need_transverse_stiffener", False) or getattr(sr, "need_web_doubler", False)
    }

    resolver = StructuralGeometryResolver(
        snap,
        simple_demands_by_end=simple_demands_by_end,
        align_tos=bool(opts.align_tos),
        stiffener_by_beam=stiff_by_beam,
    )

    story_elevs = resolver.get_story_elevations(opts.story_filter)
    valid_stories = {s for s, _ in story_elevs}

    grid_data: Optional[Dict[str, Any]] = None
    if opts.include_grid:
        gx_mm, gy_mm = resolver.get_grid_axes_mm()
        if gx_mm and gy_mm:
            coord_x = _fmt_grid_coords(gx_mm)
            coord_y = _fmt_grid_coords(gy_mm)
            lbl_x = " ".join(chr(65 + i) if i < 26 else f"X{i+1}" for i in range(len(gx_mm)))
            lbl_y = " ".join(str(i + 1) for i in range(len(gy_mm)))
            z_vals = [z for _, z in story_elevs]
            z_base = min((min(c.coord_i[2], c.coord_j[2]) * 1000.0 for c in snap.columns.values() if (c.story or "STORY1") in valid_stories), default=0.0)
            z_all = sorted(set([round(z_base, 1)] + [round(z, 1) for z in z_vals]))
            coord_z = " ".join(f"{z:.1f}" for z in z_all)
            lbl_z = " ".join(f"{z/1000.0:+.2f}" for z in z_all)
            grid_data = {
                "name": f"{project_name}_Grid",
                "coord_x": coord_x,
                "coord_y": coord_y,
                "coord_z": coord_z,
                "label_x": lbl_x,
                "label_y": lbl_y,
                "label_z": lbl_z,
            }

    columns_out: List[Dict[str, Any]] = []
    roof_caps_out: List[Dict[str, Any]] = []

    if opts.include_columns:
        for col in snap.columns.values():
            if (col.story or "STORY1") not in valid_stories:
                continue
            rc = resolver.resolve_column(col)
            if rc is None:
                continue
            fy = col.material.fy_mpa if col.material else 240.0
            mat_nm = col.material.name if col.material else (col.section.material_name if col.section else "ST37")
            pspec = map_section_to_tekla_profile(
                col.section, col.section_name or "BOX300x15", mat_nm, fy,
                role="INCLINED_COLUMN" if rc.is_inclined else "COLUMN",
            )

            t_cap = 15.0 if (opts.include_roof_caps and rc.is_roof_top and not rc.is_inclined and not pspec.material_string.startswith("C")) else 0.0
            top_rise = 0.0
            if rc.is_roof_top:
                jnt_top = snap.joints.get(col.point_j) or snap.joints.get(col.point_i)
                if jnt_top is not None:
                    for bnm_j in list(jnt_top.x_beams) + list(jnt_top.y_beams):
                        if bnm_j in rigid_type_by_beam:
                            top_rise = max(top_rise, rigid_type_by_beam[bnm_j][2])

            p_bot = [round(rc.p_bot_mm[0], 2), round(rc.p_bot_mm[1], 2), round(rc.p_bot_mm[2], 2)]
            p_top_z = rc.p_top_mm[2] + top_rise - t_cap
            p_top = [round(rc.p_top_mm[0], 2), round(rc.p_top_mm[1], 2), round(p_top_z, 2)]

            columns_out.append({
                "id": col.name,
                "label": col.label,
                "story": rc.story,
                "name": f"COL_{col.label}",
                "section_etabs": col.section_name,
                "profile": pspec.profile_string,
                "is_cruciform": pspec.is_cruciform,
                "cross_profile": pspec.cross_profile_string,
                "material": pspec.material_string,
                "part_class": pspec.part_class,
                "start": p_bot,
                "end": p_top,
                "local_angle_deg": round(float(col.local_angle_deg or 0.0), 2),
                "is_inclined": rc.is_inclined,
                "is_roof_top": rc.is_roof_top,
                "d_mm": round(rc.d_mm, 1),
                "bf_mm": round(rc.bf_mm, 1),
            })

            if t_cap >= 8.0:
                roof_caps_out.append({
                    "col_id": col.name,
                    "label": col.label,
                    "story": rc.story,
                    "center": [round(rc.p_top_mm[0], 2), round(rc.p_top_mm[1], 2), round(p_top_z + 0.5 * t_cap, 2)],
                    "d_mm": round(rc.d_mm, 1),
                    "bf_mm": round(rc.bf_mm, 1),
                    "t_mm": t_cap,
                    "local_angle_deg": round(float(col.local_angle_deg or 0.0), 2),
                    "material": pspec.material_string,
                    "part_class": "9",
                })

    beams_out: List[Dict[str, Any]] = []
    if opts.include_beams:
        for bm in snap.beams.values():
            if (bm.story or "STORY1") not in valid_stories:
                continue
            rb = resolver.resolve_beam(bm)
            if rb is None:
                continue
            is_pinned = (bm.pin_status or "Fixed") != "Fixed"
            role = "BEAM_SIMPLE" if is_pinned else "BEAM_RIGID"
            fy = bm.material.fy_mpa if bm.material else 240.0
            mat_nm = bm.material.name if bm.material else (bm.section.material_name if bm.section else "ST37")
            pspec = map_section_to_tekla_profile(bm.section, bm.section_name or "IPE240", mat_nm, fy, role=role)

            r_info = rigid_type_by_beam.get(bm.name)
            conn_i = f"{r_info[0]}:{r_info[1]}" if (r_info and rb.end_i.support_kind == "COLUMN") else simple_type_by_end.get((bm.name, "I"), "")
            conn_j = f"{r_info[0]}:{r_info[1]}" if (r_info and rb.end_j.support_kind == "COLUMN") else simple_type_by_end.get((bm.name, "J"), "")

            beams_out.append({
                "id": bm.name,
                "label": bm.label,
                "story": rb.story,
                "name": f"{'JOIST' if is_pinned else 'BEAM'}_{bm.label}",
                "section_etabs": bm.section_name,
                "profile": pspec.profile_string,
                "material": pspec.material_string,
                "part_class": pspec.part_class,
                "pin_status": bm.pin_status,
                "start": [round(rb.start_mm[0], 2), round(rb.start_mm[1], 2), round(rb.start_mm[2], 2)],
                "end": [round(rb.end_mm[0], 2), round(rb.end_mm[1], 2), round(rb.end_mm[2], 2)],
                "d_mm": round(rb.d_mm, 1),
                "bf_mm": round(rb.bf_mm, 1),
                "conn_i": conn_i,
                "conn_j": conn_j,
                "support_i": rb.end_i.support_name,
                "support_j": rb.end_j.support_name,
                "support_kind_i": rb.end_i.support_kind,
                "support_kind_j": rb.end_j.support_kind,
            })

    braces_out: List[Dict[str, Any]] = []
    for br in snap.braces.values():
        if (br.story or "STORY1") not in valid_stories:
            continue
        rbr = resolver.resolve_brace(br)
        if rbr is None or rbr.is_dummy_rigid:
            continue
        fy = br.material.fy_mpa if br.material else 240.0
        mat_nm = br.material.name if br.material else (br.section.material_name if br.section else "ST37")

        if rbr.is_inclined_column:
            if not opts.include_columns:
                continue
            pspec = map_section_to_tekla_profile(br.section, br.section_name or "BOX400x20", mat_nm, fy, role="INCLINED_COLUMN")
            columns_out.append({
                "id": br.name,
                "label": br.label,
                "story": rbr.story,
                "name": f"INCL_COL_{br.label}",
                "section_etabs": br.section_name,
                "profile": pspec.profile_string,
                "is_cruciform": pspec.is_cruciform,
                "cross_profile": pspec.cross_profile_string,
                "material": pspec.material_string,
                "part_class": pspec.part_class,
                "start": [round(rbr.start_mm[0], 2), round(rbr.start_mm[1], 2), round(rbr.start_mm[2], 2)],
                "end": [round(rbr.end_mm[0], 2), round(rbr.end_mm[1], 2), round(rbr.end_mm[2], 2)],
                "local_angle_deg": 0.0,
                "is_inclined": True,
                "is_roof_top": False,
                "d_mm": round(rbr.d_mm, 1),
                "bf_mm": round(rbr.bf_mm, 1),
            })
            continue

        if not opts.include_braces:
            continue
        pspec = map_section_to_tekla_profile(br.section, br.section_name or "BOX160x10", mat_nm, fy, role="BRACE")
        braces_out.append({
            "id": br.name,
            "label": br.label,
            "story": rbr.story,
            "name": f"BRACE_{br.label}",
            "section_etabs": br.section_name,
            "profile": pspec.profile_string,
            "material": pspec.material_string,
            "part_class": pspec.part_class,
            "start": [round(rbr.start_mm[0], 2), round(rbr.start_mm[1], 2), round(rbr.start_mm[2], 2)],
            "end": [round(rbr.end_mm[0], 2), round(rbr.end_mm[1], 2), round(rbr.end_mm[2], 2)],
        })

    return {
        "schema_version": "1.0",
        "phase": "PHASE1_NATIVE_FRAME",
        "project_name": project_name,
        "story_filter": opts.story_filter,
        "stories": [s for s, _ in story_elevs],
        "grid": grid_data,
        "columns": columns_out,
        "roof_caps": roof_caps_out,
        "beams": beams_out,
        "braces": braces_out,
    }


def save_tekla_payload(payload: Dict[str, Any], out_path: str | Path) -> Path:
    p = Path(out_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return p
