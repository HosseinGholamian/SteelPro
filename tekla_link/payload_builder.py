# -*- coding: utf-8 -*-
"""
tekla_link/payload_builder.py
تولید فایل میانی استاندارد JSON (tekla_transfer.json) از روی مدل طراحی‌شده SteelConnPro
برای ارسال به پروسس مجزای Tekla Open API (فاز ۱: آکس‌ها + ستون‌ها + تیرها + مهاربندها + درپوش بام).
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from core.models import StructuralModelSnapshot
from bim.geometry_engine import StructuralGeometryResolver
from tekla_link.profile_mapper import map_section_to_tekla_profile


@dataclass
class TeklaTransferOptions:
    story_filter: str = "ALL"
    selected_stories: List[str] = field(default_factory=list)
    sync_mode: str = "UPDATE_UNLOCKED"          # APPEND_ONLY | UPDATE_UNLOCKED | REPLACE_SELECTED
    respect_manual_locks: bool = True
    include_grid: bool = True
    include_columns: bool = True
    include_beams: bool = True
    include_braces: bool = True
    include_roof_caps: bool = True
    include_simple_connections: bool = True
    include_rigid_connections: bool = True
    include_panel_zones: bool = True
    include_continuous_connections: bool = True
    include_gussets: bool = True
    include_fly_braces: bool = True
    include_web_stiffeners: bool = True
    include_staircase: bool = True
    include_base_plates: bool = True
    include_column_splices: bool = True
    include_slabs: bool = False
    slab_system: str = "COMPOSITE_DECK"
    slab_thickness_mm: float = 0.0
    slab_params: Dict[str, Any] = field(default_factory=dict)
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
    pz_results: Optional[Sequence[Any]] = None,
    continuous_summary: Optional[Any] = None,
    gusset_results: Optional[Sequence[Any]] = None,
    bracing_summary: Optional[Any] = None,
    beam_bracing_results: Optional[Sequence[Any]] = None,
    stair_package: Optional[Any] = None,
    stair_packages: Optional[Sequence[Any]] = None,
    composite_beam_layouts: Optional[Dict[str, Dict[str, Any]]] = None,
    base_plate_summary: Optional[Any] = None,
    column_splice_summary: Optional[Any] = None,
    options: Optional[TeklaTransferOptions] = None,
    preferred_simple_mode: str = "AUTO",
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
    simple_grp_by_end: Dict[Tuple[str, str], Any] = {}
    simple_demands_by_end: Dict[Tuple[str, str], Any] = {}
    # احترام دقیق به انتخاب کاربر: اگر در منوی ۳ جوشی طراحی کرده، جوشی اولویت دارد و پیچی رویش بازنویسی نمی‌شود!
    pm = (preferred_simple_mode or "AUTO").upper()
    if pm == "WELDED" and simple_summary is not None:
        simple_sources = (simple_summary,)
    elif pm == "BOLTED" and simple_bolted_summary is not None:
        simple_sources = (simple_bolted_summary,)
    else:
        simple_sources = (simple_summary, simple_bolted_summary)
    for summ in simple_sources:
        if summ is None or not getattr(summ, "types", None):
            continue
        tmap_s = {g.type_id: g for g in summ.types}
        for ekey, tid in (getattr(summ, "end_to_type_id", None) or {}).items():
            if "@" in ekey and tid in tmap_s:
                bnm, et = ekey.rsplit("@", 1)
                simple_type_by_end[(bnm, et)] = f"{tmap_s[tid].conn_type}:{tid}"
                simple_grp_by_end[(bnm, et)] = tmap_s[tid]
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
        stiffener_by_beam={},  # در Tekla ورق مضاعف جان تیر ساخته نمی‌شود -> جلوگیری از گپ کاذب 40mm روی کنسول‌ها!
    )

    _all_story_elevs_full = resolver.get_story_elevations("ALL")
    story_elevs = resolver.get_story_elevations(opts.story_filter, selected_stories=opts.selected_stories)
    valid_stories = {s for s, _ in story_elevs}
    valid_stories_upper = {s.upper() for s in valid_stories}
    _sync_mode = str(getattr(opts, "sync_mode", "UPDATE_UNLOCKED") or "UPDATE_UNLOCKED").strip().upper()
    if _sync_mode not in ("APPEND_ONLY", "UPDATE_UNLOCKED", "REPLACE_SELECTED"):
        _sync_mode = "UPDATE_UNLOCKED"
    _is_all_stories = (len(valid_stories_upper) >= len(_all_story_elevs_full))

    grid_data: Optional[Dict[str, Any]] = None
    if opts.include_grid:
        gx_mm, gy_mm = resolver.get_grid_axes_mm()
        if gx_mm and gy_mm:
            coord_x = _fmt_grid_coords(gx_mm)
            coord_y = _fmt_grid_coords(gy_mm)
            lbl_x = " ".join(chr(65 + i) if i < 26 else f"X{i+1}" for i in range(len(gx_mm)))
            lbl_y = " ".join(str(i + 1) for i in range(len(gy_mm)))
            # ترازهای Grid همواره برای کل ساختمان تولید می‌شوند تا در ارسال مرحله‌ای (فاز ۱ سپس فاز ۲) ترازهای طبقات بالا آماده باشد
            z_vals = [z for _, z in _all_story_elevs_full]
            z_base = min((min(c.coord_i[2], c.coord_j[2]) * 1000.0 for c in snap.columns.values()), default=0.0)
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

    # نقشه اصلاح تراز قطع ستون‌های دارای وصله (ستون پایین تا z_splice - taper_L امتداد یافته و ستون بالا از z_splice شروع می‌شود — صفر هم‌پوشانی!)
    _cs_bot_new_top_z: Dict[str, float] = {}
    _cs_top_new_bot_z: Dict[str, float] = {}
    if opts.include_column_splices and column_splice_summary is not None and getattr(column_splice_summary, "types", None):
        for _g_cs in column_splice_summary.types:
            _r_cs = _g_cs.design_result
            if _r_cs is None:
                continue
            _tap_l = float(_r_cs.taper_length_mm or 0.0) if bool(_r_cs.has_taper_1_6) else 0.0
            for _m_cs in (_g_cs.member_records or []):
                _cb_id = str(_m_cs.get("col_bot_name", "") or "")
                _ct_id = str(_m_cs.get("col_top_name", "") or "")
                _z_sp = float(_m_cs.get("z_splice_m", 0.0) or 0.0) * 1000.0
                if _cb_id and _ct_id and _z_sp != 0.0:
                    _cs_bot_new_top_z[_cb_id] = _z_sp - _tap_l
                    _cs_top_new_bot_z[_ct_id] = _z_sp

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

            p_bot_z = float(rc.p_bot_mm[2])
            p_top_z = float(rc.p_top_mm[2]) + top_rise - t_cap
            if not rc.is_inclined:
                if col.name in _cs_top_new_bot_z and _cs_top_new_bot_z[col.name] < p_top_z - 200.0:
                    p_bot_z = _cs_top_new_bot_z[col.name]
                if col.name in _cs_bot_new_top_z and _cs_bot_new_top_z[col.name] > p_bot_z + 200.0:
                    p_top_z = _cs_bot_new_top_z[col.name]
            p_bot = [round(rc.p_bot_mm[0], 2), round(rc.p_bot_mm[1], 2), round(p_bot_z, 2)]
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
    simple_conns_out: List[Dict[str, Any]] = []
    beam_copes_out: List[Dict[str, Any]] = []
    cantilever_end_plates_out: List[Dict[str, Any]] = []
    if opts.include_beams or opts.include_simple_connections:
        for bm in snap.beams.values():
            if (bm.story or "STORY1") not in valid_stories:
                continue
            rb = resolver.resolve_beam(bm)
            if rb is None:
                continue
            # ۱) ثبت برش‌های Cope برای تمام انتهاهای تیر (حتی انتهاهای غیرمفصلی/Fixed مثل B1010@I و B977@I!)
            for etag_c, eg_c in (("I", rb.end_i), ("J", rb.end_j)):
                if eg_c.support_kind == "BEAM" and (eg_c.is_coped_top or eg_c.is_coped_bot):
                    p_nd_c = rb.cl_p_i_mm if etag_c == "I" else rb.cl_p_j_mm
                    u_in_c = rb.u_axis if etag_c == "I" else (-rb.u_axis[0], -rb.u_axis[1], -rb.u_axis[2])
                    vx_in_c = rb.vx_width if etag_c == "I" else (-rb.vx_width[0], -rb.vx_width[1], -rb.vx_width[2])
                    beam_copes_out.append({
                        "beam_id": bm.name,
                        "beam_label": bm.label,
                        "story": rb.story,
                        "end_tag": etag_c,
                        "support_kind": eg_c.support_kind,
                        "support_section_name": str(eg_c.support_section_name or ""),
                        "support_dir_xy": [round(eg_c.support_dir_xy[0], 6), round(eg_c.support_dir_xy[1], 6)],
                        "support_bf_mm": float(eg_c.support_bf_mm or 0.0),
                        "support_tw_mm": float(eg_c.support_tw_mm or 0.0),
                        "p_node": [round(p_nd_c[0], 2), round(p_nd_c[1], 2), round(p_nd_c[2], 2)],
                        "u_in": [round(u_in_c[0], 6), round(u_in_c[1], 6), round(u_in_c[2], 6)],
                        "vx_in": [round(vx_in_c[0], 6), round(vx_in_c[1], 6), round(vx_in_c[2], 6)],
                        "vy_up": [round(rb.vy_up[0], 6), round(rb.vy_up[1], 6), round(rb.vy_up[2], 6)],
                        "d_mm": round(rb.d_mm, 1),
                        "bf_mm": round(rb.bf_mm, 1),
                        "face_mm": float(eg_c.support_face_mm or 0.0),
                        "gap_mm": float(eg_c.gap_mm or 15.0),
                        "cutback_mm": float(eg_c.cutback_mm or 0.0),
                        "skew_deg": float(eg_c.skew_angle_deg or 0.0),
                        "is_coped_top": bool(eg_c.is_coped_top),
                        "cope_length_mm": float(eg_c.cope_length_mm or 0.0),
                        "cope_depth_mm": float(eg_c.cope_depth_mm or 0.0),
                        "is_coped_bot": bool(eg_c.is_coped_bot),
                        "cope_bot_length_mm": float(eg_c.cope_bot_length_mm or 0.0),
                        "cope_bot_depth_mm": float(eg_c.cope_bot_depth_mm or 0.0),
                    })

            if opts.include_simple_connections:
                for etag, eg in (("I", rb.end_i), ("J", rb.end_j)):
                    if eg.support_kind == "FREE" or not eg.support_name:
                        continue
                    grp = simple_grp_by_end.get((bm.name, etag))
                    if grp is None or getattr(grp, "design_result", None) is None:
                        continue
                    dr = grp.design_result
                    p_nd = rb.cl_p_i_mm if etag == "I" else rb.cl_p_j_mm
                    u_in = rb.u_axis if etag == "I" else (-rb.u_axis[0], -rb.u_axis[1], -rb.u_axis[2])
                    vx_in = rb.vx_width if etag == "I" else (-rb.vx_width[0], -rb.vx_width[1], -rb.vx_width[2])
                    simple_conns_out.append({
                        "beam_id": bm.name,
                        "beam_label": bm.label,
                        "story": rb.story,
                        "end_tag": etag,
                        "support_id": eg.support_name,
                        "support_kind": eg.support_kind,
                        "support_section_name": str(eg.support_section_name or ""),
                        "conn_type": (getattr(grp, "conn_type", "") or "").upper(),
                        "type_id": getattr(grp, "type_id", "") or "",
                        "primary_spec": str(getattr(dr, "primary_spec", "") or ""),
                        "bolt_grade": str(getattr(dr, "bolt_grade", "10.9") or "10.9"),
                        "steel_grade": str(getattr(dr, "steel_grade", "ST37") or "ST37"),
                        "p_node": [round(p_nd[0], 2), round(p_nd[1], 2), round(p_nd[2], 2)],
                        "u_in": [round(u_in[0], 6), round(u_in[1], 6), round(u_in[2], 6)],
                        "vx_in": [round(vx_in[0], 6), round(vx_in[1], 6), round(vx_in[2], 6)],
                        "vy_up": [round(rb.vy_up[0], 6), round(rb.vy_up[1], 6), round(rb.vy_up[2], 6)],
                        "d_mm": round(rb.d_mm, 1),
                        "bf_mm": round(rb.bf_mm, 1),
                        "tf_mm": round(rb.tf_mm, 1),
                        "tw_mm": round(rb.tw_mm, 1),
                        "beam_tos_z_mm": round(rb.tos_z_i_mm if etag == "I" else rb.tos_z_j_mm, 1),
                        "face_mm": float(eg.support_face_mm or 0.0),
                        "gap_mm": float(eg.gap_mm or 15.0),
                        "cutback_mm": float(eg.cutback_mm or 0.0),
                        "skew_deg": float(eg.skew_angle_deg or 0.0),
                        "dist_to_support_end_mm": float(eg.dist_to_support_end_mm or 9999.0),
                        "avail_pos_vx_mm": float(getattr(eg, "avail_pos_vx_mm", 9999.0) if getattr(eg, "avail_pos_vx_mm", None) is not None else 9999.0),
                        "avail_neg_vx_mm": float(getattr(eg, "avail_neg_vx_mm", 9999.0) if getattr(eg, "avail_neg_vx_mm", None) is not None else 9999.0),
                        "is_cantilever_tip": bool(eg.support_kind == "BEAM" and min(float(getattr(eg, "avail_pos_vx_mm", 9999.0)), float(getattr(eg, "avail_neg_vx_mm", 9999.0))) < 60.0),
                        "support_dir_xy": [round(eg.support_dir_xy[0], 6), round(eg.support_dir_xy[1], 6)],
                        "support_d_mm": float(eg.support_d_mm or 0.0),
                        "support_bf_mm": float(eg.support_bf_mm or 0.0),
                        "support_tf_mm": float(eg.support_tf_mm or 0.0),
                        "support_tw_mm": float(eg.support_tw_mm or 0.0),
                        "support_tos_z_mm": float(eg.support_tos_z_mm or 0.0),
                        "support_col_angle_deg": float(getattr(eg, "support_col_angle_deg", 0.0) or 0.0),
                        "is_coped_top": bool(eg.is_coped_top),
                        "cope_length_mm": float(eg.cope_length_mm or 0.0),
                        "cope_depth_mm": float(eg.cope_depth_mm or 0.0),
                        "is_coped_bot": bool(eg.is_coped_bot),
                        "cope_bot_length_mm": float(eg.cope_bot_length_mm or 0.0),
                        "cope_bot_depth_mm": float(eg.cope_bot_depth_mm or 0.0),
                        "max_dcr": round(float(getattr(dr, "max_dcr", 0.0) or 0.0), 3),
                        "geometry": dict(getattr(dr, "geometry", None) or {}),
                    })
            # تکمیل پوشش اتصالات تیر-به-تیر: اگر انتهای یک تیر Fixed به جان تیر دیگری متصل شده باشد (مثل B798، B1010@I، B690)
            # و نه در simple_conns_out باشد و نه تقاطع پیوسته باشد، اتصال برشی استاندارد (2L یا SkewTee) صادر شود!
            if opts.include_simple_connections:
                _emitted_ends = {(sc["beam_id"], sc["end_tag"]) for sc in simple_conns_out if sc["beam_id"] == bm.name}
                for etag_fb, eg_fb in (("I", rb.end_i), ("J", rb.end_j)):
                    if (bm.name, etag_fb) in _emitted_ends:
                        continue
                    if eg_fb.support_kind != "BEAM" or not eg_fb.support_name:
                        continue
                    if eg_fb.support_name == bm.name:
                        continue
                    p_nd_fb = rb.cl_p_i_mm if etag_fb == "I" else rb.cl_p_j_mm
                    u_in_fb = rb.u_axis if etag_fb == "I" else (-rb.u_axis[0], -rb.u_axis[1], -rb.u_axis[2])
                    vx_in_fb = rb.vx_width if etag_fb == "I" else (-rb.vx_width[0], -rb.vx_width[1], -rb.vx_width[2])
                    skew_fb = abs(float(eg_fb.skew_angle_deg or 0.0))
                    L_ang_fb = round(max(100.0, min(rb.d_mm - 2.0 * rb.tf_mm - 40.0, 0.65 * rb.d_mm)), 0)
                    if skew_fb > 5.0:
                        ct_fb = "SIMPLE_SKEW_TEE"
                        geom_fb = {
                            "bf_mm": 100.0, "tf_mm": 8.0, "ts_mm": 8.0, "stem_len_mm": 105.0,
                            "L_mm": L_ang_fb, "gap_mm": float(eg_fb.gap_mm or 15.0),
                            "awA_mm": 5.0, "awB_mm": 6.0, "is_coped_top": bool(eg_fb.is_coped_top),
                            "cope_depth_mm": float(eg_fb.cope_depth_mm or 38.0),
                            "cope_length_mm": float(eg_fb.cope_length_mm or 120.0),
                            "is_cantilever_tip": bool(min(eg_fb.avail_pos_vx_mm, eg_fb.avail_neg_vx_mm) < 40.0),
                        }
                    else:
                        ct_fb = "SIMPLE_2L"
                        leg_fb = 100.0 if rb.d_mm >= 500.0 else 80.0
                        ta_fb = 10.0 if rb.d_mm >= 500.0 else 8.0
                        geom_fb = {
                            "angle_profile": f"L{int(leg_fb)}x{int(leg_fb)}x{int(ta_fb)}",
                            "leg_mm": leg_fb, "t_angle_mm": ta_fb, "L_mm": L_ang_fb,
                            "gap_mm": float(eg_fb.gap_mm or 15.0), "awA_mm": 5.0, "awB_mm": 6.0,
                            "is_coped_top": bool(eg_fb.is_coped_top),
                            "cope_depth_mm": float(eg_fb.cope_depth_mm or 38.0),
                            "cope_length_mm": float(eg_fb.cope_length_mm or 120.0),
                        }
                    simple_conns_out.append({
                        "beam_id": bm.name,
                        "beam_label": bm.label,
                        "story": rb.story,
                        "end_tag": etag_fb,
                        "support_kind": "BEAM",
                        "support_id": eg_fb.support_name,
                        "support_section_name": str(eg_fb.support_section_name or ""),
                        "conn_type": ct_fb,
                        "type_id": "S-AUTO-BB",
                        "steel_grade": "ST37",
                        "p_node": [round(p_nd_fb[0], 2), round(p_nd_fb[1], 2), round(p_nd_fb[2], 2)],
                        "u_in": [round(u_in_fb[0], 6), round(u_in_fb[1], 6), round(u_in_fb[2], 6)],
                        "vx_in": [round(vx_in_fb[0], 6), round(vx_in_fb[1], 6), round(vx_in_fb[2], 6)],
                        "vy_up": [round(rb.vy_up[0], 6), round(rb.vy_up[1], 6), round(rb.vy_up[2], 6)],
                        "d_mm": round(rb.d_mm, 1),
                        "bf_mm": round(rb.bf_mm, 1),
                        "tf_mm": round(rb.tf_mm, 1),
                        "tw_mm": round(rb.tw_mm, 1),
                        "face_mm": float(eg_fb.support_face_mm or 0.0),
                        "gap_mm": float(eg_fb.gap_mm or 15.0),
                        "cutback_mm": float(eg_fb.cutback_mm or 15.0),
                        "skew_deg": round(skew_fb, 1),
                        "support_dir_xy": [round(eg_fb.support_dir_xy[0], 6), round(eg_fb.support_dir_xy[1], 6)],
                        "support_d_mm": float(eg_fb.support_d_mm or 0.0),
                        "support_bf_mm": float(eg_fb.support_bf_mm or 0.0),
                        "support_tf_mm": float(eg_fb.support_tf_mm or 0.0),
                        "support_tw_mm": float(eg_fb.support_tw_mm or 0.0),
                        "avail_pos_vx_mm": float(eg_fb.avail_pos_vx_mm),
                        "avail_neg_vx_mm": float(eg_fb.avail_neg_vx_mm),
                        "is_coped_top": bool(eg_fb.is_coped_top),
                        "is_coped_bot": bool(eg_fb.is_coped_bot),
                        "cope_depth_mm": float(eg_fb.cope_depth_mm or 0.0),
                        "cope_length_mm": float(eg_fb.cope_length_mm or 0.0),
                        "geometry": geom_fb,
                    })

            if not opts.include_beams:
                continue
            is_pinned = (bm.pin_status or "Fixed") != "Fixed"
            role = "BEAM_SIMPLE" if is_pinned else "BEAM_RIGID"
            fy = bm.material.fy_mpa if bm.material else 240.0
            mat_nm = bm.material.name if bm.material else (bm.section.material_name if bm.section else "ST37")
            pspec = map_section_to_tekla_profile(bm.section, bm.section_name or "IPE240", mat_nm, fy, role=role)

            r_info = rigid_type_by_beam.get(bm.name)
            conn_i = f"{r_info[0]}:{r_info[1]}" if (r_info and rb.end_i.support_kind == "COLUMN") else simple_type_by_end.get((bm.name, "I"), "")
            conn_j = f"{r_info[0]}:{r_info[1]}" if (r_info and rb.end_j.support_kind == "COLUMN") else simple_type_by_end.get((bm.name, "J"), "")

            # ورق درپوش انتهایی کارگاهی (PL12) روی نوک آزاد تیرهای کنسول اصلی (Fixed با یک سر FREE)
            if not is_pinned and not pspec.material_string.startswith("C"):
                for et_c, eg_c, pt_c, dir_sgn in (("I", rb.end_i, rb.start_mm, 1.0), ("J", rb.end_j, rb.end_mm, -1.0)):
                    if eg_c.support_kind == "FREE" and rb.d_mm >= 250.0:
                        # بررسی اینکه تیر فرعی دقیقاً روی این نوک آزاد ننشسته باشد (جلوگیری از تداخل درپوش با تیر فرعی)
                        has_framing_at_tip = False
                        for ob_c in snap.beams.values():
                            if ob_c.name == bm.name or (ob_c.story or "STORY1") != rb.story:
                                continue
                            d_tip_i = ((ob_c.coord_i[0]*1000.0 - pt_c[0])**2 + (ob_c.coord_i[1]*1000.0 - pt_c[1])**2) ** 0.5
                            d_tip_j = ((ob_c.coord_j[0]*1000.0 - pt_c[0])**2 + (ob_c.coord_j[1]*1000.0 - pt_c[1])**2) ** 0.5
                            if min(d_tip_i, d_tip_j) <= 160.0:
                                has_framing_at_tip = True
                                break
                        if has_framing_at_tip:
                            continue
                        t_ep = 12.0
                        h_clr = max(80.0, rb.d_mm - 2.0 * rb.tf_mm - 2.0)
                        c_pos = [
                            round(pt_c[0] + dir_sgn * rb.u_axis[0] * (0.5 * t_ep), 2),
                            round(pt_c[1] + dir_sgn * rb.u_axis[1] * (0.5 * t_ep), 2),
                            round(pt_c[2] + dir_sgn * rb.u_axis[2] * (0.5 * t_ep), 2),
                        ]
                        cantilever_end_plates_out.append({
                            "beam_id": bm.name,
                            "label": f"{bm.label}_{et_c}",
                            "story": rb.story,
                            "center": c_pos,
                            "vx": [round(rb.vx_width[0], 6), round(rb.vx_width[1], 6), round(rb.vx_width[2], 6)],
                            "vy": [round(rb.vy_up[0], 6), round(rb.vy_up[1], 6), round(rb.vy_up[2], 6)],
                            "bf_mm": round(rb.bf_mm, 1),
                            "h_clear_mm": round(h_clr, 1),
                            "t_mm": t_ep,
                            "material": pspec.material_string,
                            "part_class": "9",
                        })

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

    # تشخیص خودکار همپوشانی بال فوقانی دو تیر همگرا روی یک ستون (مثل B1035 کنار B881 روی C92) -> برش تمیز بال تیرچه کم‌عمق‌تر!
    neighbor_flange_cuts_out: List[Dict[str, Any]] = []
    _col_ends: Dict[str, List[Tuple[Any, Any, str, Any]]] = {}
    for bm in snap.beams.values():
        if (bm.story or "STORY1") not in valid_stories:
            continue
        rb_n = resolver.resolve_beam(bm)
        if rb_n is None:
            continue
        for et_n, eg_n in (("I", rb_n.end_i), ("J", rb_n.end_j)):
            if eg_n.support_kind == "COLUMN" and eg_n.support_name:
                _col_ends.setdefault(eg_n.support_name, []).append((bm, rb_n, et_n, eg_n))

    import math as _m_nbr
    for _cid, _lst in _col_ends.items():
        if len(_lst) < 2:
            continue
        for _i in range(len(_lst)):
            bm1, rb1, et1, eg1 = _lst[_i]
            u1 = rb1.u_axis if et1 == "I" else (-rb1.u_axis[0], -rb1.u_axis[1], -rb1.u_axis[2])
            for _j in range(_i + 1, len(_lst)):
                bm2, rb2, et2, eg2 = _lst[_j]
                u2 = rb2.u_axis if et2 == "I" else (-rb2.u_axis[0], -rb2.u_axis[1], -rb2.u_axis[2])
                dot12 = max(-1.0, min(1.0, u1[0] * u2[0] + u1[1] * u2[1]))
                ang12 = _m_nbr.degrees(_m_nbr.acos(dot12))
                if ang12 >= 32.0 or ang12 < 1.0:
                    continue
                tos1 = rb1.tos_z_i_mm if et1 == "I" else rb1.tos_z_j_mm
                tos2 = rb2.tos_z_i_mm if et2 == "I" else rb2.tos_z_j_mm
                if abs(tos1 - tos2) > 40.0:
                    continue
                # تیرچه کم‌عمق‌تر (یا مفصلی‌تر) برش بال می‌خورد تا بال تیر اصلی/عمیق‌تر دست‌نخورده بماند
                score1 = (0 if (bm1.pin_status or "Fixed") == "Fixed" else 1, -rb1.d_mm)
                score2 = (0 if (bm2.pin_status or "Fixed") == "Fixed" else 1, -rb2.d_mm)
                if score1 <= score2:
                    dom_bm, dom_rb, dom_et, dom_u = bm1, rb1, et1, u1
                    sub_bm, sub_rb, sub_et = bm2, rb2, et2
                else:
                    dom_bm, dom_rb, dom_et, dom_u = bm2, rb2, et2, u2
                    sub_bm, sub_rb, sub_et = bm1, rb1, et1
                if sub_rb.d_mm > dom_rb.d_mm + 20.0:
                    continue
                # طول همپوشانی بال‌های دو تیر از مرکز ستون تا محل جدا شدن کامل دو بال
                sin_a = max(0.08, _m_nbr.sin(_m_nbr.radians(ang12)))
                s_clear = (0.5 * dom_rb.bf_mm + 0.5 * sub_rb.bf_mm + 25.0) / sin_a
                s_clear = min(s_clear, 0.55 * min(dom_rb.length_cc_mm, sub_rb.length_cc_mm), 2600.0)
                p_col_c = dom_rb.cl_p_i_mm if dom_et == "I" else dom_rb.cl_p_j_mm
                h_cut = max(sub_rb.tf_mm + 24.0, dom_rb.tf_mm + 20.0, 36.0)
                z_mid = (dom_rb.tos_z_i_mm if dom_et == "I" else dom_rb.tos_z_j_mm) - 0.5 * h_cut + 10.0
                p1_c = [round(p_col_c[0], 2), round(p_col_c[1], 2), round(z_mid, 2)]
                p2_c = [round(p_col_c[0] + dom_u[0] * s_clear, 2), round(p_col_c[1] + dom_u[1] * s_clear, 2), round(z_mid, 2)]
                neighbor_flange_cuts_out.append({
                    "beam_id": sub_bm.name,
                    "beam_label": sub_bm.label,
                    "dom_label": dom_bm.label,
                    "story": sub_rb.story,
                    "p1": p1_c,
                    "p2": p2_c,
                    "width_mm": round(dom_rb.bf_mm + 24.0, 1),
                    "height_mm": round(h_cut + 16.0, 1),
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

    rigid_conns_out: List[Dict[str, Any]] = []
    if opts.include_rigid_connections and typ_summary and getattr(typ_summary, "types", None):
        tmap_r = {g.type_id: g for g in typ_summary.types}
        bm_to_tid = getattr(typ_summary, "beam_to_type_id", None) or {}
        for bm in snap.beams.values():
            if (bm.story or "STORY1") not in valid_stories:
                continue
            tid_r = bm_to_tid.get(bm.name)
            if not tid_r or tid_r not in tmap_r:
                continue
            grp_r = tmap_r[tid_r]
            dr_r = getattr(grp_r, "design_result", None)
            if dr_r is None:
                continue
            rb_r = resolver.resolve_beam(bm)
            if rb_r is None:
                continue
            ct_r = (getattr(dr_r, "conn_type", "") or "WFP").upper()
            for etag_r, eg_r in (("I", rb_r.end_i), ("J", rb_r.end_j)):
                if eg_r.support_kind != "COLUMN" or not eg_r.support_name:
                    continue
                _ps_r = (bm.pin_status or "Fixed")
                if _ps_r == "Pinned-Pinned" or (etag_r == "I" and _ps_r == "Pinned-Start") or (etag_r == "J" and _ps_r == "Pinned-End"):
                    continue
                p_nd_r = rb_r.cl_p_i_mm if etag_r == "I" else rb_r.cl_p_j_mm
                u_in_r = rb_r.u_axis if etag_r == "I" else (-rb_r.u_axis[0], -rb_r.u_axis[1], -rb_r.u_axis[2])
                vx_in_r = rb_r.vx_width if etag_r == "I" else (-rb_r.vx_width[0], -rb_r.vx_width[1], -rb_r.vx_width[2])
                rigid_conns_out.append({
                    "beam_id": bm.name,
                    "beam_label": bm.label,
                    "story": rb_r.story,
                    "end_tag": etag_r,
                    "support_id": eg_r.support_name,
                    "conn_type": ct_r,
                    "type_id": tid_r,
                    "p_node": [round(p_nd_r[0], 2), round(p_nd_r[1], 2), round(p_nd_r[2], 2)],
                    "u_in": [round(u_in_r[0], 6), round(u_in_r[1], 6), round(u_in_r[2], 6)],
                    "vx_in": [round(vx_in_r[0], 6), round(vx_in_r[1], 6), round(vx_in_r[2], 6)],
                    "vy_up": [round(rb_r.vy_up[0], 6), round(rb_r.vy_up[1], 6), round(rb_r.vy_up[2], 6)],
                    "d_mm": round(rb_r.d_mm, 1),
                    "bf_mm": round(rb_r.bf_mm, 1),
                    "tf_mm": round(rb_r.tf_mm, 1),
                    "tw_mm": round(rb_r.tw_mm, 1),
                    "face_mm": float(eg_r.support_face_mm or 0.0),
                    "length_net_mm": round(rb_r.length_net_mm, 1),
                    "flange_connection": dict(getattr(dr_r, "flange_connection", None) or {}),
                    "web_connection": dict(getattr(dr_r, "web_connection", None) or {}),
                    "geometry": dict(getattr(dr_r, "geometry", None) or {}),
                })

        # رفع قطعی تداخل دو وصله درختی در وسط دهانه تیرهای کوتاه (مانند B360، B1199، B16، B434، B257):
        # اگر مجموع طول دو دستک + ورق وصله از طول خالص تیر بیشتر شود، تک‌وصله مرکزی (SINGLE_CENTER) در وسط دهانه ساخته می‌شود!
        _tree_groups: Dict[str, List[Dict[str, Any]]] = {}
        for _rc in rigid_conns_out:
            if _rc.get("conn_type") == "TREE_SPLICE":
                _tree_groups.setdefault(_rc["beam_id"], []).append(_rc)
        for _bid_t, _tlist in _tree_groups.items():
            if len(_tlist) == 2:
                _tlist.sort(key=lambda x: 0 if x["end_tag"] == "I" else 1)
                _fc0 = _tlist[0].get("flange_connection") or {}
                _l_net_t = float(_tlist[0].get("length_net_mm", 4000.0) or 4000.0)
                _stub_t = float(_fc0.get("stub_length_mm", 1000.0) or 1000.0)
                _l_fl_t = float(_fc0.get("plate_total_length_mm", 600.0) or 600.0)
                if 2.0 * (_stub_t + 0.5 * _l_fl_t) + 220.0 > _l_net_t:
                    _tlist[0]["tree_splice_mode"] = "SINGLE_CENTER"
                    _tlist[1]["tree_splice_mode"] = "COL_WELD_ONLY"

    panel_zones_out: List[Dict[str, Any]] = []
    if opts.include_panel_zones and pz_results:
        from bim.geometry_engine import column_ref_x
        resolved_bms_map = {}
        for bm_p in snap.beams.values():
            if (bm_p.story or "STORY1") in valid_stories:
                rbp = resolver.resolve_beam(bm_p)
                if rbp is not None:
                    resolved_bms_map[bm_p.name] = rbp
        for pzr in pz_results:
            jnt = snap.joints.get(getattr(pzr, "joint_name", ""))
            if jnt is None:
                continue
            col_id = getattr(pzr, "bottom_col_name", "") or jnt.column_below or jnt.column_above
            col = snap.columns.get(col_id) if col_id else None
            if col is None or col.section is None or not col.section.is_valid_geometry:
                continue
            if (col.story or "STORY1") not in valid_stories:
                continue
            dx_r = getattr(pzr, "dir_x", None)
            dy_r = getattr(pzr, "dir_y", None)
            t_cp = max(
                float(getattr(dx_r, "t_continuity_selected_mm", 0.0) or 0.0) if dx_r else 0.0,
                float(getattr(dy_r, "t_continuity_selected_mm", 0.0) or 0.0) if dy_r else 0.0,
            )
            dm_x = (getattr(dx_r, "doubler_mode", "NONE") or "NONE") if dx_r else "NONE"
            dm_y = (getattr(dy_r, "doubler_mode", "NONE") or "NONE") if dy_r else "NONE"
            t_db = max(
                float(getattr(dx_r, "t_doubler_each_mm", 0.0) or 0.0) if (dx_r and dm_x == "WEB_DOUBLER_PLATE") else 0.0,
                float(getattr(dy_r, "t_doubler_each_mm", 0.0) or 0.0) if (dy_r and dm_y == "WEB_DOUBLER_PLATE") else 0.0,
            )
            if t_cp < 6.0 and t_db < 4.0:
                continue
            sec_c = col.section
            fam_c = (sec_c.shape_family or "I").upper()
            nu_c = (sec_c.name or "").upper()
            if fam_c == "BOX" or nu_c.startswith(("BOX", "CFT", "HSS")):
                cfam = "BOX"
            elif fam_c in ("CRS", "CRS_ASYM") or nu_c.startswith("CRS"):
                cfam = "CRS"
            else:
                cfam = "H"
            # تراز دقیق بال بالا و پایین تیر حاکم در گره
            j_z = jnt.coord[2] * 1000.0
            max_d_b, best_tf_b, best_tos_b = 0.0, 14.0, j_z
            for bnm_j in list(jnt.x_beams) + list(jnt.y_beams):
                rb_j = resolved_bms_map.get(bnm_j)
                if rb_j is not None and rb_j.d_mm > max_d_b:
                    max_d_b, best_tf_b = rb_j.d_mm, rb_j.tf_mm
                    best_tos_b = 0.5 * (rb_j.tos_z_i_mm + rb_j.tos_z_j_mm)
            if max_d_b < 100.0:
                max_d_b = 400.0
            z_top_c = best_tos_b - 0.5 * best_tf_b
            z_bot_c = best_tos_b - max_d_b + 0.5 * best_tf_b
            rx_c = column_ref_x(col.local_angle_deg)
            ly_c = (-rx_c[1], rx_c[0], 0.0)
            mat_c = col.material.name if col.material else (sec_c.material_name or "ST37")
            panel_zones_out.append({
                "joint_name": jnt.name,
                "col_id": col.name,
                "story": col.story or "STORY1",
                "col_family": cfam,
                "material": mat_c,
                "cx_mm": round(jnt.coord[0] * 1000.0, 2),
                "cy_mm": round(jnt.coord[1] * 1000.0, 2),
                "z_top_mm": round(z_top_c, 2),
                "z_bot_mm": round(z_bot_c, 2),
                "d_c_mm": round(max(120.0, sec_c.d * 1000.0), 1),
                "bf_c_mm": round(max(120.0, (sec_c.bf if sec_c.bf > 0 else sec_c.d) * 1000.0), 1),
                "tw_c_mm": round(max(8.0, sec_c.tw * 1000.0), 1),
                "tf_c_mm": round(max(10.0, sec_c.tf * 1000.0), 1),
                "rx": [round(rx_c[0], 6), round(rx_c[1], 6), 0.0],
                "ly": [round(ly_c[0], 6), round(ly_c[1], 6), 0.0],
                "t_cp_mm": round(t_cp, 1),
                "t_db_mm": round(t_db, 1),
                "n_doublers": 2,
                "is_cft": bool((dx_r and getattr(dx_r, "is_cft", False)) or (dy_r and getattr(dy_r, "is_cft", False)) or ("CFT" in nu_c)),
                "cft_pour_hole_diam_mm": round(max(float(getattr(dx_r, "cft_pour_hole_diam_mm", 0.0) or 0.0) if dx_r else 0.0, float(getattr(dy_r, "cft_pour_hole_diam_mm", 0.0) or 0.0) if dy_r else 0.0), 1),
                "cft_vent_hole_diam_mm": round(max(float(getattr(dx_r, "cft_vent_hole_diam_mm", 0.0) or 0.0) if dx_r else 0.0, float(getattr(dy_r, "cft_vent_hole_diam_mm", 0.0) or 0.0) if dy_r else 0.0), 1),
            })

    # ==========================================================================
    # فاز ۳ اتصال پیوسته تیر روی تیر (Alt 1 & Alt 2):
    #   - دو تکه کردن کارگاهی تیرهای عبوری در دو بر جان تیر اصلی (S1 و S2 با گپ واقعی)
    #   - بازنگاشت خودکار تمام اتصالات مفصلی/صلب/برش‌ها به قطعه دقیق S1 یا S2 (صفر مرجع شکسته!)
    # ==========================================================================
    # ==========================================================================
    # فاز ۴ پل زنده Tekla: ورق‌های گاست مهاربند + مهار جانبی تیرها (Fly-Brace) + سخت‌کننده‌های جان تیر
    # ==========================================================================
    gusset_plates_out: List[Dict[str, Any]] = []
    x_splices_out: List[Dict[str, Any]] = []
    fly_braces_out: List[Dict[str, Any]] = []
    web_stiffeners_out: List[Dict[str, Any]] = []

    if opts.include_gussets or opts.include_fly_braces or opts.include_web_stiffeners:
        import math as _m_p4

        # الف) نمایه‌های هندسی رزولوشده تیرها، ستون‌ها و مهاربندهای طبقات فعال
        _res_cols_p4: Dict[str, Any] = {}
        for _c4 in snap.columns.values():
            if (_c4.story or "STORY1") in valid_stories:
                _rc4 = resolver.resolve_column(_c4)
                if _rc4 is not None:
                    _res_cols_p4[_c4.name] = _rc4
        _res_bms_p4: Dict[str, Any] = {}
        for _b4 in snap.beams.values():
            if (_b4.story or "STORY1") in valid_stories:
                _rb4 = resolver.resolve_beam(_b4)
                if _rb4 is not None:
                    _res_bms_p4[_b4.name] = _rb4
        _res_brs_p4: Dict[str, Any] = {}
        for _br4 in snap.braces.values():
            if (_br4.story or "STORY1") in valid_stories:
                _rbr4 = resolver.resolve_brace(_br4)
                if _rbr4 is not None and not _rbr4.is_inclined_column and not _rbr4.is_dummy_rigid:
                    _res_brs_p4[_br4.name] = _rbr4

        def _find_col_at_pt_p4(pt_mm: Sequence[float], u_h_xy: Tuple[float, float], st_nm: str) -> Tuple[bool, float, str]:
            best_d, best_hw, best_id = 1e9, 0.0, ""
            for _cid4, _rc4 in _res_cols_p4.items():
                if _rc4.story != st_nm:
                    continue
                for _pc in (_rc4.p_bot_mm, _rc4.p_top_mm):
                    dd = _m_p4.hypot(pt_mm[0] - _pc[0], pt_mm[1] - _pc[1])
                    dz = abs(pt_mm[2] - _pc[2])
                    if dd <= 450.0 and dz <= 500.0 and dd < best_d:
                        best_d = dd
                        best_hw = 0.5 * max(_rc4.d_mm, _rc4.bf_mm)
                        best_id = _cid4
            return (best_id != ""), best_hw, best_id

        def _find_beam_at_pt_p4(pt_mm: Sequence[float], st_nm: str) -> Tuple[float, str]:
            best_d, best_depth, best_id = 1e9, 0.0, ""
            for _bid4, _rb4 in _res_bms_p4.items():
                if _rb4.story != st_nm:
                    continue
                z_b = 0.5 * (_rb4.tos_z_i_mm + _rb4.tos_z_j_mm)
                if abs(pt_mm[2] - z_b) > 450.0:
                    continue
                ax, ay = _rb4.cl_p_i_mm[0], _rb4.cl_p_i_mm[1]
                bx, by = _rb4.cl_p_j_mm[0], _rb4.cl_p_j_mm[1]
                vx_b, vy_b = bx - ax, by - ay
                l2 = vx_b * vx_b + vy_b * vy_b
                if l2 < 10.0:
                    continue
                t_p = max(0.0, min(1.0, ((pt_mm[0] - ax) * vx_b + (pt_mm[1] - ay) * vy_b) / l2))
                dd = _m_p4.hypot(pt_mm[0] - (ax + t_p * vx_b), pt_mm[1] - (ay + t_p * vy_b))
                if dd <= 350.0 and dd < best_d:
                    best_d = dd
                    best_depth = _rb4.d_mm
                    best_id = _bid4
            return best_depth, best_id

        # ── ۱) ورق‌های گاست مهاربند (گوشه ۵رأسی و شورون دومهاربنده) ─────────
        x_splices_out: List[Dict[str, Any]] = []
        if opts.include_gussets and _res_brs_p4:
            _gus_map: Dict[str, Any] = {getattr(gr, "brace_name", ""): gr for gr in (gusset_results or ())}
            _brace_tid_map: Dict[str, str] = {}
            if bracing_summary is not None and getattr(bracing_summary, "types", None):
                for _btg in bracing_summary.types:
                    _bdr = getattr(_btg, "design_result", None)
                    if _bdr is None:
                        continue
                    for _mr_b in (getattr(_btg, "member_records", None) or []):
                        _bn_k = str(_mr_b.get("brace_name", "") or "")
                        if _bn_k:
                            _gus_map[_bn_k] = _bdr
                            _brace_tid_map[_bn_k] = str(_btg.type_id)
                # استخراج وصله‌های وسط ضربدری X (شکل ۱۵-۱۱۱ اصغری) برای ساخت بومی در Tekla
                try:
                    from design.bracing import detect_all_braced_topologies
                    _topo_tk = detect_all_braced_topologies(snap, story_filter="ALL")
                    _xs_res_list = list(getattr(bracing_summary, "x_splices", None) or [])
                    for _xi_idx, _xi in enumerate(_topo_tk.get("x_intersections") or []):
                        _st_x = str(_xi.get("story", "") or "")
                        if _st_x and (not _is_all_stories) and _st_x.upper() not in {s.upper() for s, _ in story_elevs}:
                            continue
                        _c_xyz = _xi.get("coord_xyz_m") or [0.0, 0.0, 0.0]
                        _xs_r = _xs_res_list[_xi_idx] if _xi_idx < len(_xs_res_list) else (_xs_res_list[0] if _xs_res_list else None)
                        _b_ids_x = [str(x) for x in (_xi.get("brace_names") or [])]
                        _u_x = (1.0, 0.0, 0.0)
                        _n_x = (0.0, 1.0, 0.0)
                        if _b_ids_x and _b_ids_x[0] in _res_brs_p4:
                            _rb0 = _res_brs_p4[_b_ids_x[0]]
                            _u_x = _rb0.u_axis
                            _hl = max(1e-6, _m_p4.hypot(_u_x[0], _u_x[1]))
                            _n_x = (-_u_x[1] / _hl, _u_x[0] / _hl, 0.0)
                        x_splices_out.append({
                            "name": f"XSPLICE_{_xi.get('point', _xi_idx + 1)}",
                            "story": _st_x,
                            "center_mm": [round(_c_xyz[0] * 1000.0, 2), round(_c_xyz[1] * 1000.0, 2), round(_c_xyz[2] * 1000.0, 2)],
                            "u_axis": [round(_u_x[0], 4), round(_u_x[1], 4), round(_u_x[2], 4)],
                            "n_plane": [round(_n_x[0], 4), round(_n_x[1], 4), round(_n_x[2], 4)],
                            "brace_ids": _b_ids_x,
                            "cover_t_mm": round(float(getattr(_xs_r, "cover_plate_t_mm", 15.0) or 15.0), 1),
                            "cover_b_mm": round(float(getattr(_xs_r, "cover_plate_b_mm", 180.0) or 180.0), 1),
                            "cover_L_mm": round(float(getattr(_xs_r, "cover_plate_L_mm", 750.0) or 750.0), 1),
                            "aw_mm": round(float(getattr(_xs_r, "weld_aw_mm", 8.0) or 8.0), 1),
                            "is_tension_only": bool(getattr(_xs_r, "is_tension_only", False)),
                            "material": str(getattr(bracing_summary.config, "plate_steel", "ST37") or "ST37"),
                        })
                except Exception:
                    pass
            _buckets_g: Dict[Tuple[str, int, int, int], List[Tuple[Any, int]]] = {}
            for _rbr4 in _res_brs_p4.values():
                for _eidx, _pt in ((0, _rbr4.cl_p_i_mm), (1, _rbr4.cl_p_j_mm)):
                    _bk = (_rbr4.story, int(round(_pt[0] / 80.0)), int(round(_pt[1] / 80.0)), int(round(_pt[2] / 80.0)))
                    _buckets_g.setdefault(_bk, []).append((_rbr4, _eidx))

            _handled_g = set()

            # الف-۱) گره‌های شورون دومهاربنده (Chevron Double Gusset)
            for (_st_g, _, _, _), _items_g in _buckets_g.items():
                if len(_items_g) != 2:
                    continue
                (_r1, _e1), (_r2, _e2) = _items_g[0], _items_g[1]
                _pnd = _r1.cl_p_i_mm if _e1 == 0 else _r1.cl_p_j_mm
                _u1 = _r1.u_axis if _e1 == 0 else (-_r1.u_axis[0], -_r1.u_axis[1], -_r1.u_axis[2])
                _u2 = _r2.u_axis if _e2 == 0 else (-_r2.u_axis[0], -_r2.u_axis[1], -_r2.u_axis[2])
                if _u1[2] * _u2[2] <= 0.0:
                    continue
                _h1 = _m_p4.hypot(_u1[0], _u1[1])
                _h2 = _m_p4.hypot(_u2[0], _u2[1])
                if _h1 < 0.08 or _h2 < 0.08:
                    continue
                _uh = (_u1[0] / _h1, _u1[1] / _h1, 0.0)
                _has_c, _, _ = _find_col_at_pt_p4(_pnd, (_uh[0], _uh[1]), _st_g)
                if _has_c:
                    continue
                _sgn_z = 1.0 if (_u1[2] + _u2[2]) >= 0.0 else -1.0
                _d_bm_g, _bm_id_g = _find_beam_at_pt_p4(_pnd, _st_g)
                _y0_g = _d_bm_g if (_sgn_z < 0.0 and _d_bm_g > 100.0) else 0.0
                _g1 = _gus_map.get(_r1.brace.name)
                _g2 = _gus_map.get(_r2.brace.name)
                _tg = max(
                    12.0,
                    float(getattr(_g1, "gusset_thickness_mm", 0.0) or 0.0),
                    float(getattr(_g2, "gusset_thickness_mm", 0.0) or 0.0),
                    round(max(12.0, 0.09 * max(_r1.d_mm, _r2.d_mm)) / 2.0) * 2.0,
                )
                _lw = max(
                    180.0,
                    float(getattr(_g1, "weld_length_mm", 0.0) or 0.0),
                    float(getattr(_g2, "weld_length_mm", 0.0) or 0.0),
                    1.3 * max(_r1.d_mm, _r2.d_mm),
                )
                _xs_g, _ys_g = [], []
                for _rk, _ek, _uk in ((_r1, _e1, _u1), (_r2, _e2, _u2)):
                    _pbk = _rk.pullback_i_mm if _ek == 0 else _rk.pullback_j_mm
                    _st_k = min(0.42 * _rk.length_cc_mm, _pbk + min(_lw, 0.35 * _rk.length_net_mm))
                    _dxk = _uk[0] * _uh[0] + _uk[1] * _uh[1]
                    _dyk = _uk[2] * _sgn_z
                    _hwk = 0.5 * _rk.d_mm + 35.0
                    _txk, _tyk = _st_k * _dxk, _st_k * _dyk
                    _llk = max(1e-6, _m_p4.hypot(_dxk, _dyk))
                    _nxk, _nyk = -_dyk / _llk, _dxk / _llk
                    _xs_g.extend([_txk + _nxk * _hwk, _txk - _nxk * _hwk])
                    _ys_g.extend([_tyk + _nyk * _hwk, _tyk - _nyk * _hwk])
                _xmin_g, _xmax_g = min(_xs_g) - 40.0, max(_xs_g) + 40.0
                _ymax_g = max(_y0_g + 220.0, max(_ys_g) + 25.0)
                _pts2d_ch = [
                    (_xmin_g, _y0_g),
                    (_xmax_g, _y0_g),
                    (max(_xmin_g + 80.0, _xmax_g - 110.0), _ymax_g),
                    (min(_xmax_g - 80.0, _xmin_g + 110.0), _ymax_g),
                ]
                _pts3d_ch = [
                    [round(_pnd[0] + _uh[0] * px, 2), round(_pnd[1] + _uh[1] * px, 2), round(_pnd[2] + _sgn_z * py, 2)]
                    for px, py in _pts2d_ch
                ]
                _g_ref = _g1 or _g2
                _mat_g = str(getattr(_g_ref, "plate_steel", "") or ("ST52" if (_r1.brace.material and _r1.brace.material.fy_mpa >= 310.0) else "ST37"))
                _aw_b_ch = float(getattr(_g_ref, "aw_beam_mm", 0.0) or max(6.0, min(14.0, 0.55 * _tg)))
                _aw_br_ch = float(getattr(_g_ref, "weld_aw_mm", 0.0) or _aw_b_ch)
                gusset_plates_out.append({
                    "name": f"GUS_CHEV_{_r1.brace.label}_{_r2.brace.label}",
                    "story": _st_g,
                    "kind": "CHEVRON",
                    "type_id": _brace_tid_map.get(_r1.brace.name, _brace_tid_map.get(_r2.brace.name, "")),
                    "seismic_system": str(getattr(_g_ref, "seismic_system", "SCBF") or "SCBF"),
                    "conn_method": str(getattr(_g_ref, "conn_method", "WELDED") or "WELDED"),
                    "gusset_to_col_method": "WELDED",
                    "t_mm": round(_tg, 1),
                    "aw_mm": round(_aw_b_ch, 1),
                    "aw_beam_mm": round(_aw_b_ch, 1),
                    "aw_col_mm": 0.0,
                    "aw_brace_mm": round(_aw_br_ch, 1),
                    "hinge_2t_mm": round(float(getattr(_g_ref, "hinge_clearance_2t_mm", 2.0 * _tg) or (2.0 * _tg)), 1),
                    "bolt_name": str(getattr(_g_ref, "bolt_name", "") or ""),
                    "bolt_grade": str(getattr(_g_ref, "bolt_grade", "10.9") or "10.9"),
                    "bolt_d_mm": round(float(getattr(_g_ref, "bolt_d_mm", 0.0) or 0.0), 1),
                    "bolt_rows_brace": int(getattr(_g_ref, "flange_bolt_rows", 0) or 0),
                    "material": _mat_g,
                    "brace_ids": [_r1.brace.name, _r2.brace.name],
                    "col_id": "",
                    "beam_id": _bm_id_g,
                    "p_ref": [round(_pnd[0], 2), round(_pnd[1], 2), round(_pnd[2], 2)],
                    "points_world": _pts3d_ch,
                })
                _handled_g.add((_r1.brace.name, _e1))
                _handled_g.add((_r2.brace.name, _e2))

            # الف-۲) گاست‌های گوشه (ستون-تیر) و تک‌مهاربند روی تیر
            for _rbr4 in _res_brs_p4.values():
                _gres = _gus_map.get(_rbr4.brace.name)
                for _eidx in (0, 1):
                    if (_rbr4.brace.name, _eidx) in _handled_g:
                        continue
                    _pnd = _rbr4.cl_p_i_mm if _eidx == 0 else _rbr4.cl_p_j_mm
                    _uin = _rbr4.u_axis if _eidx == 0 else (-_rbr4.u_axis[0], -_rbr4.u_axis[1], -_rbr4.u_axis[2])
                    _pb_m = _rbr4.pullback_i_mm if _eidx == 0 else _rbr4.pullback_j_mm
                    _elbl = "I" if _eidx == 0 else "J"
                    _hlen = _m_p4.hypot(_uin[0], _uin[1])
                    if _hlen < 0.08 or abs(_uin[2]) < 0.08:
                        continue
                    _uh = (_uin[0] / _hlen, _uin[1] / _hlen, 0.0)
                    _sgn_z = 1.0 if _uin[2] >= 0.0 else -1.0
                    _has_c, _col_hw, _col_id_g = _find_col_at_pt_p4(_pnd, (_uh[0], _uh[1]), _rbr4.story)
                    _d_bm_g, _bm_id_g = _find_beam_at_pt_p4(_pnd, _rbr4.story)
                    _x0_g = _col_hw if _has_c else 0.0
                    _y0_g = _d_bm_g if (_sgn_z < 0.0 and _d_bm_g > 100.0) else 0.0

                    if _gres is not None:
                        _tg = max(10.0, float(getattr(_gres, "gusset_thickness_mm", 15.0) or 15.0))
                        _lw = max(160.0, float(getattr(_gres, "weld_length_mm", 260.0) or 260.0))
                    else:
                        _tg = max(12.0, min(30.0, round(max(12.0, 0.08 * _rbr4.d_mm) / 2.0) * 2.0))
                        _lw = max(180.0, min(420.0, round(1.4 * _rbr4.d_mm / 10.0) * 10.0))
                    _lw = min(_lw, max(140.0, 0.35 * _rbr4.length_net_mm))

                    _cos_a, _sin_a = _hlen, abs(_uin[2])
                    _s_tip = min(0.45 * _rbr4.length_cc_mm, _pb_m + _lw)
                    _tx, _ty = _s_tip * _cos_a, _s_tip * _sin_a
                    _hw_b = 0.5 * _rbr4.d_mm + 35.0
                    _p_top = (_tx - _sin_a * _hw_b, _ty + _cos_a * _hw_b)
                    _p_bot = (_tx + _sin_a * _hw_b, _ty - _cos_a * _hw_b)
                    _y_col_e = max(_y0_g + 180.0, _p_top[1] + 25.0)
                    _x_bm_e = max(_x0_g + 180.0, _p_bot[0] + 25.0)

                    if _has_c:
                        _pts2d_g = [
                            (_x0_g, _y0_g),
                            (_x_bm_e, _y0_g),
                            (max(_x0_g + 60.0, _p_bot[0]), max(_y0_g + 40.0, _p_bot[1])),
                            (max(_x0_g + 40.0, _p_top[0]), max(_y0_g + 60.0, _p_top[1])),
                            (_x0_g, _y_col_e),
                        ]
                    else:
                        _x_left = max(-450.0, min(_p_top[0] - 50.0, _x0_g - 120.0))
                        _pts2d_g = [
                            (_x_left, _y0_g),
                            (_x_bm_e, _y0_g),
                            (_p_bot[0], max(_y0_g + 40.0, _p_bot[1])),
                            (_p_top[0], max(_y0_g + 60.0, _p_top[1])),
                        ]
                    _pts3d_g = [
                        [round(_pnd[0] + _uh[0] * px, 2), round(_pnd[1] + _uh[1] * px, 2), round(_pnd[2] + _sgn_z * py, 2)]
                        for px, py in _pts2d_g
                    ]
                    _mat_g = str(getattr(_gres, "plate_steel", "") or ("ST52" if (_rbr4.brace.material and _rbr4.brace.material.fy_mpa >= 310.0) else "ST37"))
                    _aw_b_c = float(getattr(_gres, "aw_beam_mm", 0.0) or max(6.0, min(14.0, 0.55 * _tg)))
                    _aw_c_c = float(getattr(_gres, "aw_col_mm", 0.0) or _aw_b_c)
                    _aw_br_c = float(getattr(_gres, "weld_aw_mm", 0.0) or _aw_b_c)
                    _col_face_p1 = [round(_pnd[0] + _uh[0] * _x0_g, 2), round(_pnd[1] + _uh[1] * _x0_g, 2), round(_pnd[2] + _sgn_z * _y0_g, 2)]
                    _col_face_p2 = [round(_pnd[0] + _uh[0] * _x0_g, 2), round(_pnd[1] + _uh[1] * _x0_g, 2), round(_pnd[2] + _sgn_z * _y_col_e, 2)]
                    gusset_plates_out.append({
                        "name": f"GUS_{_rbr4.brace.label}_{_elbl}",
                        "story": _rbr4.story,
                        "kind": "CORNER" if _has_c else "MID_BEAM",
                        "end_tag": _elbl,
                        "brace_id": _rbr4.brace.name,
                        "type_id": _brace_tid_map.get(_rbr4.brace.name, ""),
                        "seismic_system": str(getattr(_gres, "seismic_system", "SCBF") or "SCBF"),
                        "conn_method": str(getattr(_gres, "conn_method", "WELDED") or "WELDED"),
                        "gusset_to_col_method": str(getattr(_gres, "gusset_to_col_method", "WELDED") or "WELDED"),
                        "t_mm": round(_tg, 1),
                        "aw_mm": round(_aw_b_c, 1),
                        "aw_beam_mm": round(_aw_b_c, 1),
                        "aw_col_mm": round(_aw_c_c, 1),
                        "aw_brace_mm": round(_aw_br_c, 1),
                        "hinge_2t_mm": round(float(getattr(_gres, "hinge_clearance_2t_mm", 2.0 * _tg) or (2.0 * _tg)), 1),
                        "bolt_name": str(getattr(_gres, "bolt_name", "") or ""),
                        "bolt_grade": str(getattr(_gres, "bolt_grade", "10.9") or "10.9"),
                        "bolt_d_mm": round(float(getattr(_gres, "bolt_d_mm", 0.0) or 0.0), 1),
                        "bolt_rows_brace": int(getattr(_gres, "flange_bolt_rows", 0) or 0),
                        "col_bolt_rows": int(getattr(_gres, "col_bolt_rows", 0) or 0),
                        "col_t_plate_mm": round(float(getattr(_gres, "col_t_plate_mm", 0.0) or 0.0), 1),
                        "col_face_p1": _col_face_p1,
                        "col_face_p2": _col_face_p2,
                        "u_horiz": [round(_uh[0], 4), round(_uh[1], 4), 0.0],
                        "material": _mat_g,
                        "brace_ids": [_rbr4.brace.name],
                        "col_id": _col_id_g,
                        "beam_id": _bm_id_g,
                        "p_ref": [round(_pnd[0], 2), round(_pnd[1], 2), round(_pnd[2], 2)],
                        "points_world": _pts3d_g,
                    })

        # ── ۲) مهار جانبی بال تیرها (Fly-Brace — منوی ۸، هندسه کارگاهی ۱۰۰٪ بدون تداخل و با گاست بالا) ──
        if opts.include_fly_braces and beam_bracing_results:
            import re as _re_fb

            def _parse_fb_angle_dims(pstr: str) -> Tuple[float, float]:
                """استخراج دقیق (leg_mm, t_mm) از رشته‌هایی مانند 'L70x7' یا '2×L70x7 (دوطرفه)'."""
                s_u = str(pstr or "L60x6").upper().replace("×", "X").replace("*", "X").replace(" ", "")
                m_l = _re_fb.search(r"L(\d+(?:\.\d+)?)X(\d+(?:\.\d+)?)(?:X(\d+(?:\.\d+)?))?", s_u)
                if m_l:
                    b1 = float(m_l.group(1))
                    t1 = float(m_l.group(3) if m_l.group(3) else m_l.group(2))
                    return max(40.0, b1), max(4.0, t1)
                nums = [float(x) for x in _re_fb.findall(r"\d+(?:\.\d+)?", s_u)]
                if len(nums) >= 2:
                    return max(40.0, nums[-2]), max(4.0, nums[-1])
                return 60.0, 6.0

            for _fb in beam_bracing_results:
                if not getattr(_fb, "bracing_needed", False):
                    continue
                _pos_m = getattr(_fb, "brace_positions_m", None) or []
                if not _pos_m:
                    continue
                _bnm_fb = str(getattr(_fb, "beam_name", "") or "")
                _rb_fb = _res_bms_p4.get(_bnm_fb)
                if _rb_fb is None:
                    continue

                _prof_fb = str(getattr(_fb, "selected_profile", "L60x6") or "L60x6")
                _leg_fb, _t_ang_fb = _parse_fb_angle_dims(_prof_fb)
                _paired = int(getattr(_fb, "paired_sides", 1) or 1)
                if "2×" in _prof_fb or "2X" in _prof_fb.upper() or "دوطرفه" in _prof_fb:
                    _paired = max(2, _paired)
                _sides_fb = (("L", 1.0), ("R", -1.0)) if _paired >= 2 else (("L", 1.0),)

                _dx_fb = max(250.0, float(getattr(_fb, "brace_dx_mm", 0.0) or 0.0))
                _dy_fb = max(200.0, float(getattr(_fb, "brace_dy_mm", 0.0) or 0.0))
                if _dx_fb < 260.0 or _dy_fb < 210.0:
                    _ang_r = _m_p4.radians(max(25.0, min(65.0, float(getattr(_fb, "brace_angle_deg", 45.0) or 45.0))))
                    _dy_fb = max(220.0, _rb_fb.d_mm - 2.0 * _rb_fb.tf_mm - 20.0)
                    _dx_fb = _dy_fb / _m_p4.tan(_ang_r)

                _stf_need = bool(getattr(_fb, "stiffener_needed", False))
                _t_st = max(8.0, float(getattr(_fb, "stiffener_thickness_mm", 10.0) or 10.0))
                _max_fl_ov = max(35.0, 0.5 * (_rb_fb.bf_mm - _rb_fb.tw_mm) - 3.0)
                _b_st = min(_max_fl_ov, max(float(getattr(_fb, "stiffener_width_each_mm", 65.0) or 65.0), min(_max_fl_ov, 1.55 * _leg_fb)))
                _h_st = max(60.0, _rb_fb.d_mm - 2.0 * _rb_fb.tf_mm - 4.0)
                _t_gus = _t_st if _stf_need else 10.0

                _emb_l = max(160.0, float(getattr(_fb, "embed_plate_l_mm", 180.0) or 180.0))
                _emb_w = max(160.0, float(getattr(_fb, "embed_plate_w_mm", 180.0) or 180.0))
                _emb_t = max(10.0, float(getattr(_fb, "embed_plate_t_mm", 12.0) or 12.0))
                _aw_fb = max(5.0, float(getattr(_fb, "weld_aw_mm", 6.0) or 6.0))

                # ترازهای دقیق بال پایین و زیر صفحه کاشت (مبنای محاسبه کلیرانس بدون بیرون‌زدگی)
                _y_bf_top = -0.5 * _rb_fb.d_mm + _rb_fb.tf_mm
                _y_emb_bot = 0.5 * _rb_fb.d_mm - _emb_t
                _y_emb_mid = 0.5 * _rb_fb.d_mm - 0.5 * _emb_t
                _x_web_face = 0.5 * _rb_fb.tw_mm

                # ابعاد ورق گاست عمودی زیر صفحه کاشت (FB_TOP_GUS — هم‌صفحه با سخت‌کننده جان FB_WS!)
                _g_top_w = min(_emb_w - 20.0, max(140.0, 2.2 * _leg_fb))
                _g_top_h = max(135.0, 1.95 * _leg_fb)

                for _idx_st, _s_m in enumerate(_pos_m, start=1):
                    _s_mm = float(_s_m) * 1000.0
                    if _s_mm < _rb_fb.end_i.cutback_mm + 80.0 or _s_mm > _rb_fb.length_cc_mm - _rb_fb.end_j.cutback_mm - 80.0:
                        continue

                    _ws_list = []
                    if _stf_need:
                        for _sl, _sx in (("L", 1.0), ("R", -1.0)):
                            _x_in = _sx * _x_web_face
                            _x_out = _sx * (_x_web_face + _b_st)
                            _ws_pts = [
                                [round(v, 2) for v in _rb_fb.point_from_end("I", _s_mm, _x_in, -0.5 * _h_st)],
                                [round(v, 2) for v in _rb_fb.point_from_end("I", _s_mm, _x_out, -0.5 * _h_st)],
                                [round(v, 2) for v in _rb_fb.point_from_end("I", _s_mm, _x_out, +0.5 * _h_st)],
                                [round(v, 2) for v in _rb_fb.point_from_end("I", _s_mm, _x_in, +0.5 * _h_st)],
                            ]
                            _ws_list.append({"side": _sl, "t_mm": round(_t_st, 1), "points_world": _ws_pts})

                    _legs_list = []
                    for _sl, _sx in _sides_fb:
                        _x_top_abs = 0.5 * _rb_fb.bf_mm + _dx_fb
                        # تخمین زاویه مایل برای محاسبه کلیرانس دقیق هر ۴ گوشه نبشی (جلوگیری ۱۰۰٪ از برخورد با بال، جان و صفحه کاشت!)
                        _x_b_est = _x_web_face + 0.55 * _b_st
                        _dx_est = max(120.0, _x_top_abs - _x_b_est)
                        _dy_est = max(120.0, (_y_emb_bot - 45.0) - (_y_bf_top + 45.0))
                        _L_est = _m_p4.hypot(_dx_est, _dy_est)
                        _cos_a = _dx_est / _L_est
                        _sin_a = _dy_est / _L_est
                        _half_l = 0.5 * _leg_fb

                        # نقطه شروع پایین: هم گوشه چپ از جان تیر (≥12mm) و هم گوشه پایین از بال پایین (≥12mm) فاصله ایمن دارد
                        _clr_mm = 12.0
                        _x_b_abs = _x_web_face + _half_l * _sin_a + _clr_mm
                        if _x_b_abs > _x_web_face + _b_st - 15.0:
                            _x_b_abs = max(_x_web_face + _half_l * _sin_a + 6.0, _x_web_face + 0.55 * _b_st)
                        _y_b = _y_bf_top + _half_l * _cos_a + _clr_mm

                        # نقطه پایان بالا: گوشه بالایی نبشی ≥12mm پایین‌تر از زیر صفحه کاشت FB_EMB و کاملاً روی گاست FB_TOP_GUS!
                        _y_t = _y_emb_bot - _half_l * _cos_a - _clr_mm
                        _x_t_abs = _x_top_abs - 10.0

                        # محاسبه بردار +Z_right نبشی در مختصات جهانی برای آفست فلاش روی وجه صاف FB_WS و FB_TOP_GUS (صفر تداخل!)
                        _p_b0 = _rb_fb.point_from_end("I", _s_mm, _sx * _x_b_abs, _y_b)
                        _p_t0 = _rb_fb.point_from_end("I", _s_mm, _sx * _x_t_abs, _y_t)
                        _dv = (_p_t0[0] - _p_b0[0], _p_t0[1] - _p_b0[1], _p_t0[2] - _p_b0[2])
                        _dlen = max(1e-6, _m_p4.sqrt(_dv[0]**2 + _dv[1]**2 + _dv[2]**2))
                        _xl = (_dv[0] / _dlen, _dv[1] / _dlen, _dv[2] / _dlen)
                        # Y_up = normalize(global_Z - (global_Z . X_l) * X_l)
                        _yz = 1.0 - _xl[2] * _xl[2]
                        _yu_raw = (-_xl[2] * _xl[0], -_xl[2] * _xl[1], _yz)
                        _yul = max(1e-6, _m_p4.sqrt(_yu_raw[0]**2 + _yu_raw[1]**2 + _yu_raw[2]**2))
                        _yu = (_yu_raw[0] / _yul, _yu_raw[1] / _yul, _yu_raw[2] / _yul)
                        # Z_right = X_l x Y_up (افقی عمود بر صفحه سخت‌کننده FB_WS؛ پشت صاف ساق قائم L در -0.5*leg قرار دارد)
                        _zr_raw = (
                            _xl[1] * _yu[2] - _xl[2] * _yu[1],
                            _xl[2] * _yu[0] - _xl[0] * _yu[2],
                            _xl[0] * _yu[1] - _xl[1] * _yu[0],
                        )
                        _zrl = max(1e-6, _m_p4.sqrt(_zr_raw[0]**2 + _zr_raw[1]**2 + _zr_raw[2]**2))
                        _zr = (_zr_raw[0] / _zrl, _zr_raw[1] / _zrl, _zr_raw[2] / _zrl)

                        _off_face = 0.5 * _t_gus + 0.5 * _leg_fb
                        _p_bot = [round(_p_b0[k] + _off_face * _zr[k], 2) for k in range(3)]
                        _p_top = [round(_p_t0[k] + _off_face * _zr[k], 2) for k in range(3)]

                        # گوشواره پایین فقط در حالتی ساخته می‌شود که سخت‌کننده جان وجود نداشته باشد (حذف همپوشانی داخل FB_WS!)
                        _tab_pts = []
                        if not _stf_need:
                            _h_tab = max(130.0, 1.9 * _leg_fb)
                            _w_tab = min(_max_fl_ov, max(95.0, 1.55 * _leg_fb))
                            _tx0, _tx1 = _sx * _x_web_face, _sx * (_x_web_face + _w_tab)
                            _ty0, _ty1 = _y_bf_top, _y_bf_top + _h_tab
                            _tab_pts = [
                                [round(v, 2) for v in _rb_fb.point_from_end("I", _s_mm, _tx0, _ty0)],
                                [round(v, 2) for v in _rb_fb.point_from_end("I", _s_mm, _tx1, _ty0)],
                                [round(v, 2) for v in _rb_fb.point_from_end("I", _s_mm, _tx1, _ty1)],
                                [round(v, 2) for v in _rb_fb.point_from_end("I", _s_mm, _tx0, _ty1)],
                            ]

                        # ورق گاست عمودی بالا زیر صفحه کاشت (FB_TOP_GUS — هم‌صفحه و هم‌ضخامت با FB_WS!)
                        _x_top_s = _sx * _x_top_abs
                        _tg_x0 = _x_top_s - 0.5 * _g_top_w
                        _tg_x1 = _x_top_s + 0.5 * _g_top_w
                        _top_gus_pts = [
                            [round(v, 2) for v in _rb_fb.point_from_end("I", _s_mm, _tg_x0, _y_emb_bot - _g_top_h)],
                            [round(v, 2) for v in _rb_fb.point_from_end("I", _s_mm, _tg_x1, _y_emb_bot - _g_top_h)],
                            [round(v, 2) for v in _rb_fb.point_from_end("I", _s_mm, _tg_x1, _y_emb_bot)],
                            [round(v, 2) for v in _rb_fb.point_from_end("I", _s_mm, _tg_x0, _y_emb_bot)],
                        ]

                        # صفحه کاشت افقی زیر دال (FB_EMB)
                        _emb_pts = [
                            [round(v, 2) for v in _rb_fb.point_from_end("I", _s_mm - 0.5 * _emb_l, _x_top_s - 0.5 * _emb_w, _y_emb_mid)],
                            [round(v, 2) for v in _rb_fb.point_from_end("I", _s_mm + 0.5 * _emb_l, _x_top_s - 0.5 * _emb_w, _y_emb_mid)],
                            [round(v, 2) for v in _rb_fb.point_from_end("I", _s_mm + 0.5 * _emb_l, _x_top_s + 0.5 * _emb_w, _y_emb_mid)],
                            [round(v, 2) for v in _rb_fb.point_from_end("I", _s_mm - 0.5 * _emb_l, _x_top_s + 0.5 * _emb_w, _y_emb_mid)],
                        ]
                        # گل‌میخ‌های برش‌گیر کله‌دار (Headed Studs — ۴ عدد روی وجه بالایی صفحه کاشت FB_EMB به سمت داخل بتن دال!)
                        _st_n = min(4, max(2, int(getattr(_fb, "stud_count", 4) or 4)))
                        _st_d = max(12.0, float(getattr(_fb, "stud_diam_mm", 16.0) or 16.0))
                        _st_h = max(65.0, float(getattr(_fb, "stud_hef_mm", 100.0) or 100.0))
                        _st_hd = round(max(_st_d + 10.0, 1.65 * _st_d), 0)
                        _st_hh = 10.0
                        _y_emb_top = _y_emb_mid + 0.5 * _emb_t
                        _st_offs = (
                            [(-0.28 * _emb_l, -0.28 * _emb_w), (0.28 * _emb_l, -0.28 * _emb_w),
                             (0.28 * _emb_l, 0.28 * _emb_w), (-0.28 * _emb_l, 0.28 * _emb_w)]
                            if _st_n >= 4 else
                            [(-0.26 * _emb_l, 0.0), (0.26 * _emb_l, 0.0)]
                        )
                        _studs_list = [
                            {
                                "p_base": [round(v, 2) for v in _rb_fb.point_from_end("I", _s_mm + ds_l, _x_top_s + dx_w, _y_emb_top)],
                                "p_shank_top": [round(v, 2) for v in _rb_fb.point_from_end("I", _s_mm + ds_l, _x_top_s + dx_w, _y_emb_top + _st_h - _st_hh)],
                                "p_head_top": [round(v, 2) for v in _rb_fb.point_from_end("I", _s_mm + ds_l, _x_top_s + dx_w, _y_emb_top + _st_h)],
                                "d_mm": round(_st_d, 1),
                                "head_d_mm": round(_st_hd, 1),
                            }
                            for ds_l, dx_w in _st_offs
                        ]
                        _legs_list.append({
                            "side": _sl,
                            "profile": _prof_fb,
                            "leg_mm": round(_leg_fb, 1),
                            "p_bot": _p_bot,
                            "p_top": _p_top,
                            "tab_t_mm": round(_t_gus, 1),
                            "tab_pts_world": _tab_pts,
                            "top_gus_t_mm": round(_t_gus, 1),
                            "top_gus_pts_world": _top_gus_pts,
                            "emb_t_mm": round(_emb_t, 1),
                            "emb_pts_world": _emb_pts,
                            "studs": _studs_list,
                        })

                    _p_st = [round(v, 2) for v in _rb_fb.point_from_end("I", _s_mm, 0.0, 0.0)]
                    fly_braces_out.append({
                        "beam_id": _bnm_fb,
                        "beam_label": _rb_fb.beam.label,
                        "story": _rb_fb.story,
                        "station_idx": _idx_st,
                        "p_ref": _p_st,
                        "material": "ST37",
                        "aw_mm": round(_aw_fb, 1),
                        "web_stiffeners": _ws_list,
                        "legs": _legs_list,
                    })


        # ── ۲-ب) سخت‌کننده‌های اتکایی تیرهای شورون و سخت‌کننده‌های تمام‌عمق تیر پیوند EBF (فاز ۸-۴) ──
        if opts.include_gussets and bracing_summary is not None:
            # الف) سخت‌کننده اتکایی جان تیر در محل گاست شورون ۷/۸ (بند ۱۰-۳-۴-۲-۴-۲)
            _chev_bm_done = set()
            for _gch in gusset_plates_out:
                if str(_gch.get("kind", "")).upper() != "CHEVRON":
                    continue
                _bid_ch = str(_gch.get("beam_id", "") or "")
                if not _bid_ch or _bid_ch in _chev_bm_done:
                    continue
                _rb_ch = _res_bms_p4.get(_bid_ch)
                if _rb_ch is None:
                    continue
                _chev_bm_done.add(_bid_ch)
                _p_ch = _gch.get("p_ref") or _rb_ch.cl_p_i_mm
                _dv_ch = (_p_ch[0] - _rb_ch.cl_p_i_mm[0], _p_ch[1] - _rb_ch.cl_p_i_mm[1], _p_ch[2] - _rb_ch.cl_p_i_mm[2])
                _s_mid = _dv_ch[0] * _rb_ch.u_axis[0] + _dv_ch[1] * _rb_ch.u_axis[1] + _dv_ch[2] * _rb_ch.u_axis[2]
                _s_mid = max(_rb_ch.end_i.cutback_mm + 120.0, min(_rb_ch.length_cc_mm - _rb_ch.end_j.cutback_mm - 120.0, _s_mid))
                _t_cs = max(10.0, min(20.0, round(max(_rb_ch.tw_mm, 0.55 * float(_gch.get("t_mm", 16.0) or 16.0)) / 2.0) * 2.0))
                _b_cs = max(40.0, 0.5 * (_rb_ch.bf_mm - _rb_ch.tw_mm) - 4.0)
                _h_cs = max(80.0, _rb_ch.d_mm - 2.0 * _rb_ch.tf_mm - 4.0)
                _l_half_ch = min(350.0, max(160.0, 0.25 * _rb_ch.length_cc_mm))
                _st_positions = [_s_mid - _l_half_ch, _s_mid, _s_mid + _l_half_ch]
                for _ci_idx, _s_c in enumerate(_st_positions, start=1):
                    if _s_c < _rb_ch.end_i.cutback_mm + 80.0 or _s_c > _rb_ch.length_cc_mm - _rb_ch.end_j.cutback_mm - 80.0:
                        continue
                    _p_ref_c = [round(v, 2) for v in _rb_ch.point_from_end("I", _s_c, 0.0, 0.0)]
                    for _sl, _sx in (("L", 1.0), ("R", -1.0)):
                        _xin = _sx * (0.5 * _rb_ch.tw_mm)
                        _xout = _sx * (0.5 * _rb_ch.tw_mm + _b_cs)
                        _pts_cs = [
                            [round(v, 2) for v in _rb_ch.point_from_end("I", _s_c, _xin, -0.5 * _h_cs)],
                            [round(v, 2) for v in _rb_ch.point_from_end("I", _s_c, _xout, -0.5 * _h_cs)],
                            [round(v, 2) for v in _rb_ch.point_from_end("I", _s_c, _xout, +0.5 * _h_cs)],
                            [round(v, 2) for v in _rb_ch.point_from_end("I", _s_c, _xin, +0.5 * _h_cs)],
                        ]
                        web_stiffeners_out.append({
                            "beam_id": _bid_ch,
                            "beam_label": _rb_ch.beam.label,
                            "story": _rb_ch.story,
                            "pair_idx": _ci_idx,
                            "side": _sl,
                            "sub_role": "CHEVRON_STIFFENER",
                            "t_mm": round(_t_cs, 1),
                            "aw_mm": round(max(6.0, 0.65 * _t_cs), 1),
                            "material": str(_gch.get("material", "ST37") or "ST37"),
                            "p_ref": _p_ref_c,
                            "points_world": _pts_cs,
                        })

            # ب) سخت‌کننده‌های تمام‌عمق انتهایی و میانی تیر پیوند EBF (بند ۱۰-۳-۴-۳-۵-۲-ت)
            for _el in (getattr(bracing_summary, "ebf_links", None) or []):
                _el_lbl = str(getattr(_el, "link_name", "") or "").split("(")[0].strip()
                _rb_el = next((rb for rb in _res_bms_p4.values() if rb.beam.label == _el_lbl or rb.beam.name == _el_lbl), None)
                if _rb_el is None:
                    continue
                _e_mm = max(250.0, min(_rb_el.length_cc_mm * 0.65, float(getattr(_el, "link_length_e_m", 1.0) or 1.0) * 1000.0))
                _s_c0 = 0.5 * _rb_el.length_cc_mm
                _s_e1 = max(_rb_el.end_i.cutback_mm + 90.0, _s_c0 - 0.5 * _e_mm)
                _s_e2 = min(_rb_el.length_cc_mm - _rb_el.end_j.cutback_mm - 90.0, _s_c0 + 0.5 * _e_mm)
                _h_el = max(80.0, _rb_el.d_mm - 2.0 * _rb_el.tf_mm - 4.0)
                _b_end = max(40.0, min(0.5 * (_rb_el.bf_mm - _rb_el.tw_mm) - 3.0, float(getattr(_el, "end_stiffener_width_mm", 90.0) or 90.0)))
                _t_end = max(10.0, float(getattr(_el, "end_stiffener_thickness_mm", 12.0) or 12.0))
                _aw_el = max(6.0, float(getattr(_el, "stiffener_weld_mm", 8.0) or 8.0))

                _ebf_st_specs: List[Tuple[float, float, float, int]] = [
                    (_s_e1, _t_end, _b_end, 2),
                    (_s_e2, _t_end, _b_end, 2),
                ]
                if getattr(_el, "inter_stiffener_needed", False) and float(getattr(_el, "inter_stiffener_spacing_mm", 0.0) or 0.0) > 60.0:
                    _sp_el = float(getattr(_el, "inter_stiffener_spacing_mm", 200.0))
                    _t_in = max(10.0, float(getattr(_el, "inter_stiffener_thickness_mm", 12.0) or 12.0))
                    _b_in = max(35.0, min(0.5 * (_rb_el.bf_mm - _rb_el.tw_mm) - 3.0, float(getattr(_el, "inter_stiffener_width_mm", 85.0) or 85.0)))
                    _sd_in = 2 if int(getattr(_el, "inter_stiffener_sides", 1) or 1) >= 2 else 1
                    _n_in = max(1, min(14, int((_s_e2 - _s_e1) // _sp_el)))
                    _step_in = (_s_e2 - _s_e1) / float(_n_in + 1)
                    for _ki in range(1, _n_in + 1):
                        _ebf_st_specs.append((_s_e1 + _ki * _step_in, _t_in, _b_in, _sd_in))

                for _ei_idx, (_s_pos, _te_i, _be_i, _n_sd) in enumerate(_ebf_st_specs, start=1):
                    _p_ref_e = [round(v, 2) for v in _rb_el.point_from_end("I", _s_pos, 0.0, 0.0)]
                    _side_list = (("L", 1.0), ("R", -1.0)) if _n_sd >= 2 else (("L", 1.0),)
                    for _sl, _sx in _side_list:
                        _xin = _sx * (0.5 * _rb_el.tw_mm)
                        _xout = _sx * (0.5 * _rb_el.tw_mm + _be_i)
                        _pts_el = [
                            [round(v, 2) for v in _rb_el.point_from_end("I", _s_pos, _xin, -0.5 * _h_el)],
                            [round(v, 2) for v in _rb_el.point_from_end("I", _s_pos, _xout, -0.5 * _h_el)],
                            [round(v, 2) for v in _rb_el.point_from_end("I", _s_pos, _xout, +0.5 * _h_el)],
                            [round(v, 2) for v in _rb_el.point_from_end("I", _s_pos, _xin, +0.5 * _h_el)],
                        ]
                        web_stiffeners_out.append({
                            "beam_id": _rb_el.beam.name,
                            "beam_label": _rb_el.beam.label,
                            "story": _rb_el.story,
                            "pair_idx": _ei_idx,
                            "side": _sl,
                            "sub_role": "EBF_STIFFENER",
                            "t_mm": round(_te_i, 1),
                            "aw_mm": round(_aw_el, 1),
                            "material": "ST37",
                            "p_ref": _p_ref_e,
                            "points_world": _pts_el,
                        })

        # ── ۳) سخت‌کننده‌های عرضی جان تیر (منوی ۷ — Transverse Web Stiffeners) ──
        if opts.include_web_stiffeners and stiffener_results:
            for _sr in stiffener_results:
                if not getattr(_sr, "need_transverse_stiffener", False):
                    continue
                _bnm_ws = str(getattr(_sr, "beam_name", "") or "")
                _rb_ws = _res_bms_p4.get(_bnm_ws)
                if _rb_ws is None:
                    continue
                _t_w = max(8.0, float(getattr(_sr, "stiffener_thickness_mm", 10.0) or 10.0))
                _b_w = max(35.0, min(0.5 * (_rb_ws.bf_mm - _rb_ws.tw_mm) - 4.0, float(getattr(_sr, "stiffener_width_mm", 75.0) or 75.0)))
                _h_w = max(60.0, _rb_ws.d_mm - 2.0 * _rb_ws.tf_mm - 4.0)
                _n_pairs = max(1, min(14, int(getattr(_sr, "num_stiffener_pairs", 2) or 2)))
                _s_start = _rb_ws.end_i.cutback_mm + 200.0
                _s_end = _rb_ws.length_cc_mm - _rb_ws.end_j.cutback_mm - 200.0
                if _s_end <= _s_start + 100.0:
                    continue
                _step = (_s_end - _s_start) / float(_n_pairs + 1)
                for _pi in range(1, _n_pairs + 1):
                    _s_pos = _s_start + _pi * _step
                    _p_ref_w = [round(v, 2) for v in _rb_ws.point_from_end("I", _s_pos, 0.0, 0.0)]
                    for _sl, _sx in (("L", 1.0), ("R", -1.0)):
                        _xin = _sx * (0.5 * _rb_ws.tw_mm)
                        _xout = _sx * (0.5 * _rb_ws.tw_mm + _b_w)
                        _pts_ws = [
                            [round(v, 2) for v in _rb_ws.point_from_end("I", _s_pos, _xin, -0.5 * _h_w)],
                            [round(v, 2) for v in _rb_ws.point_from_end("I", _s_pos, _xout, -0.5 * _h_w)],
                            [round(v, 2) for v in _rb_ws.point_from_end("I", _s_pos, _xout, +0.5 * _h_w)],
                            [round(v, 2) for v in _rb_ws.point_from_end("I", _s_pos, _xin, +0.5 * _h_w)],
                        ]
                        web_stiffeners_out.append({
                            "beam_id": _bnm_ws,
                            "beam_label": _rb_ws.beam.label,
                            "story": _rb_ws.story,
                            "pair_idx": _pi,
                            "side": _sl,
                            "t_mm": round(_t_w, 1),
                            "aw_mm": round(max(5.0, 0.6 * _t_w), 1),
                            "material": "ST37",
                            "p_ref": _p_ref_w,
                            "points_world": _pts_ws,
                        })

    continuous_conns_out: List[Dict[str, Any]] = []
    split_parent_ids_out: List[str] = []
    if opts.include_continuous_connections:
        import math as _m_cc
        if not getattr(snap, "beam_crossings", None):
            snap.detect_beam_crossings()
        _csum = continuous_summary
        if _csum is None and getattr(snap, "beam_crossings", None):
            try:
                from grouping.continuous_typifier import ContinuousBeamTypifier
                _csum = ContinuousBeamTypifier().run(snap)
            except Exception:
                _csum = None

        _ctmap = {g.type_id: g for g in _csum.types} if (_csum and getattr(_csum, "types", None)) else {}
        _cr2tid = getattr(_csum, "crossing_to_type_id", {}) if _csum else {}

        # استخراج تقاطع‌های طبقه(های) فعال (به‌ازای هر تیر عبوری، اولین تقاطع معتبر)
        _split_plan: Dict[str, Dict[str, Any]] = {}
        for cr in (getattr(snap, "beam_crossings", None) or ()):
            if cr.story not in valid_stories:
                continue
            if cr.cross_beam_name in _split_plan:
                continue
            main_bm = snap.beams.get(cr.main_beam_name)
            cross_bm = snap.beams.get(cr.cross_beam_name)
            if not main_bm or not cross_bm or not main_bm.section or not cross_bm.section:
                continue
            rb_m = resolver.resolve_beam(main_bm)
            rb_c = resolver.resolve_beam(cross_bm)
            if rb_m is None or rb_c is None:
                continue

            # محاسبه دقیق فاصله تقاطع روی محور تیر عبوری (u_c) و نیم‌ضخامت واقعی تیر اصلی
            ix_mm, iy_mm = cr.intersection_xy_m[0] * 1000.0, cr.intersection_xy_m[1] * 1000.0
            u_c = rb_c.u_axis
            s_int = (ix_mm - rb_c.cl_p_i_mm[0]) * u_c[0] + (iy_mm - rb_c.cl_p_i_mm[1]) * u_c[1]
            s_start_c = (rb_c.start_mm[0] - rb_c.cl_p_i_mm[0]) * u_c[0] + (rb_c.start_mm[1] - rb_c.cl_p_i_mm[1]) * u_c[1]
            s_end_c = (rb_c.end_mm[0] - rb_c.cl_p_i_mm[0]) * u_c[0] + (rb_c.end_mm[1] - rb_c.cl_p_i_mm[1]) * u_c[1]

            m_fam = (main_bm.section.shape_family or "I").upper()
            m_is_box = (m_fam == "BOX") or (main_bm.section_name or "").upper().startswith(("BOX", "JB", "CFT", "HSS", "RHS"))
            sup_half_t = (0.5 * rb_m.bf_mm) if m_is_box else (0.5 * rb_m.tw_mm)
            gap_cc = 15.0

            u_m_xy = (rb_m.u_axis[0], rb_m.u_axis[1])
            lm_xy = _m_cc.hypot(u_m_xy[0], u_m_xy[1]) or 1.0
            u_m_xy = (u_m_xy[0] / lm_xy, u_m_xy[1] / lm_xy)
            sin_a = max(0.20, abs(u_c[0] * u_m_xy[1] - u_c[1] * u_m_xy[0]))
            s_cut_half = (sup_half_t + gap_cc) / sin_a

            s0_end = s_int - s_cut_half
            s1_start = s_int + s_cut_half
            if (s0_end - s_start_c) < 80.0 or (s_end_c - s1_start) < 80.0:
                continue

            tid_cc = _cr2tid.get(cr.crossing_id, f"CONT{'2' if cr.alt_mode == 'ALT2' else '1'}-AUTO")
            grp_cc = _ctmap.get(tid_cc)
            dr_cc = getattr(grp_cc, "design_result", None) if grp_cc else None
            geom_cc = dict(getattr(dr_cc, "geometry", None) or {})
            alt_cc = str(getattr(dr_cc, "alt_mode", cr.alt_mode) or cr.alt_mode).upper()
            steel_cc = str(getattr(dr_cc, "steel_grade", "ST37") or "ST37")
            a_prime_cc = float(geom_cc.get("a_prime_mm", rb_m.bf_mm / sin_a) or (rb_m.bf_mm / sin_a))
            cope_dep_cc = float(geom_cc.get("cope_depth_mm", min(0.32 * rb_c.d_mm, max(rb_m.tf_mm + 18.0, rb_c.tf_mm + 16.0))) or 38.0)

            p_s0_end = [
                round(rb_c.cl_p_i_mm[0] + u_c[0] * s0_end, 2),
                round(rb_c.cl_p_i_mm[1] + u_c[1] * s0_end, 2),
                round(rb_c.cl_p_i_mm[2] + u_c[2] * s0_end, 2),
            ]
            p_s1_start = [
                round(rb_c.cl_p_i_mm[0] + u_c[0] * s1_start, 2),
                round(rb_c.cl_p_i_mm[1] + u_c[1] * s1_start, 2),
                round(rb_c.cl_p_i_mm[2] + u_c[2] * s1_start, 2),
            ]
            z_tos_cc = 0.5 * (rb_c.tos_z_i_mm + rb_c.tos_z_j_mm)

            _split_plan[cr.cross_beam_name] = {
                "cr": cr,
                "rb_c": rb_c,
                "s_int": s_int,
                "seg0_id": f"{cr.cross_beam_name}__CS0",
                "seg1_id": f"{cr.cross_beam_name}__CS1",
                "p_s0_end": p_s0_end,
                "p_s1_start": p_s1_start,
                "cont_item": {
                    "crossing_id": cr.crossing_id,
                    "story": cr.story,
                    "type_id": tid_cc,
                    "alt_mode": alt_cc,
                    "steel_grade": steel_cc,
                    "main_beam_id": cr.main_beam_name,
                    "main_beam_label": cr.main_beam_label,
                    "cross_beam_id": cr.cross_beam_name,
                    "cross_beam_label": cr.cross_beam_label,
                    "seg0_beam_id": f"{cr.cross_beam_name}__CS0",
                    "seg1_beam_id": f"{cr.cross_beam_name}__CS1",
                    "p_cross_tos": [round(ix_mm, 2), round(iy_mm, 2), round(z_tos_cc, 2)],
                    "u_cross": [round(u_c[0], 6), round(u_c[1], 6), round(u_c[2], 6)],
                    "main_dir_xy": [round(u_m_xy[0], 6), round(u_m_xy[1], 6)],
                    "angle_deg": round(cr.angle_deg, 2),
                    "main_d_mm": round(rb_m.d_mm, 1),
                    "main_bf_mm": round(rb_m.bf_mm, 1),
                    "main_tf_mm": round(rb_m.tf_mm, 1),
                    "main_tw_mm": round(rb_m.tw_mm, 1),
                    "main_half_thick_mm": round(sup_half_t, 2),
                    "main_is_box": bool(m_is_box),
                    "cross_d_mm": round(rb_c.d_mm, 1),
                    "cross_bf_mm": round(rb_c.bf_mm, 1),
                    "cross_tf_mm": round(rb_c.tf_mm, 1),
                    "cross_tw_mm": round(rb_c.tw_mm, 1),
                    "a_prime_mm": round(a_prime_cc, 1),
                    "cope_depth_mm": round(cope_dep_cc, 1),
                    "gap_mm": gap_cc,
                    "geometry": geom_cc,
                },
            }

        if _split_plan:
            split_parent_ids_out = sorted(_split_plan.keys())

            def _resolve_seg_id(bm_id: str, pt_xyz: Optional[Sequence[float]] = None, end_tag: str = "") -> str:
                sp = _split_plan.get(bm_id)
                if sp is None:
                    return bm_id
                if end_tag == "I":
                    return sp["seg0_id"]
                if end_tag == "J":
                    return sp["seg1_id"]
                if pt_xyz is not None:
                    rb_x = sp["rb_c"]
                    ux_v = rb_x.u_axis
                    s_pt = (float(pt_xyz[0]) - rb_x.cl_p_i_mm[0]) * ux_v[0] + (float(pt_xyz[1]) - rb_x.cl_p_i_mm[1]) * ux_v[1]
                    return sp["seg0_id"] if s_pt <= sp["s_int"] else sp["seg1_id"]
                return sp["seg0_id"]

            # ۱) جایگزینی هر تیر عبوری در beams_out با دو قطعه دقیق کارگاهی S1 و S2
            new_beams_out: List[Dict[str, Any]] = []
            for b_it in beams_out:
                sp = _split_plan.get(b_it["id"])
                if sp is None:
                    new_beams_out.append(b_it)
                    continue
                b0 = dict(b_it)
                b0["id"] = sp["seg0_id"]
                b0["name"] = f"{b_it['name']}_S1"
                b0["end"] = list(sp["p_s0_end"])
                b0["support_j"] = sp["cr"].main_beam_name
                b0["support_kind_j"] = "BEAM"

                b1 = dict(b_it)
                b1["id"] = sp["seg1_id"]
                b1["name"] = f"{b_it['name']}_S2"
                b1["start"] = list(sp["p_s1_start"])
                b1["support_i"] = sp["cr"].main_beam_name
                b1["support_kind_i"] = "BEAM"
                new_beams_out.extend([b0, b1])
            beams_out = new_beams_out

            # ۲) بازنگاشت تمام ارجاعات simple_connections، rigid_connections، beam_copes، neighbor_flange_cuts و cantilever_end_plates
            for sc_it in simple_conns_out:
                if sc_it["beam_id"] in _split_plan:
                    sc_it["beam_id"] = _resolve_seg_id(sc_it["beam_id"], end_tag=sc_it.get("end_tag", ""))
                if sc_it.get("support_id") in _split_plan:
                    sc_it["support_id"] = _resolve_seg_id(sc_it["support_id"], pt_xyz=sc_it.get("p_node"))

            for rc_it in rigid_conns_out:
                if rc_it["beam_id"] in _split_plan:
                    rc_it["beam_id"] = _resolve_seg_id(rc_it["beam_id"], end_tag=rc_it.get("end_tag", ""))

            for cp_it in beam_copes_out:
                if cp_it["beam_id"] in _split_plan:
                    cp_it["beam_id"] = _resolve_seg_id(cp_it["beam_id"], end_tag=cp_it.get("end_tag", ""))

            for nb_it in neighbor_flange_cuts_out:
                if nb_it["beam_id"] in _split_plan:
                    nb_it["beam_id"] = _resolve_seg_id(nb_it["beam_id"], pt_xyz=nb_it.get("p1"))

            for cep_it in cantilever_end_plates_out:
                if cep_it["beam_id"] in _split_plan:
                    cep_it["beam_id"] = _resolve_seg_id(cep_it["beam_id"], pt_xyz=cep_it.get("center"))

            for _g4_it in gusset_plates_out:
                if _g4_it.get("beam_id") in _split_plan:
                    _g4_it["beam_id"] = _resolve_seg_id(_g4_it["beam_id"], pt_xyz=_g4_it.get("p_ref"))
            for _fb4_it in fly_braces_out:
                if _fb4_it.get("beam_id") in _split_plan:
                    _fb4_it["beam_id"] = _resolve_seg_id(_fb4_it["beam_id"], pt_xyz=_fb4_it.get("p_ref"))
            for _ws4_it in web_stiffeners_out:
                if _ws4_it.get("beam_id") in _split_plan:
                    _ws4_it["beam_id"] = _resolve_seg_id(_ws4_it["beam_id"], pt_xyz=_ws4_it.get("p_ref"))

            # ۳) ساخت لیست نهایی اتصالات پیوسته (با لحاظ حالتی که یک تیر همزمان main و cross باشد!)
            for sp in _split_plan.values():
                ci = sp["cont_item"]
                if ci["main_beam_id"] in _split_plan:
                    ci["main_beam_id"] = _resolve_seg_id(ci["main_beam_id"], pt_xyz=ci["p_cross_tos"])
                continuous_conns_out.append(ci)

    # ==========================================================================
    # محاسبه دقیق هندسه دیواره ستون‌های مایل (مانند D4, D9, D11, D5 با شیب 23.8°)
    # برای تنظیم دقیق Cutback تیرها + BFP/WFP/Tree و نشیمن تقویت‌شده روی دیواره مایل (صفر نفوذ و صفر شناوری!)
    # ==========================================================================
    import math as _m_incl
    _incl_col_info: Dict[str, Dict[str, float]] = {}
    for _ci in columns_out:
        if not _ci.get("is_inclined", False):
            continue
        _p0c, _p1c = _ci["start"], _ci["end"]
        if _p1c[2] < _p0c[2]:
            _p0c, _p1c = _p1c, _p0c
        _dzc = float(_p1c[2] - _p0c[2])
        _dxc = float(_p1c[0] - _p0c[0])
        _dyc = float(_p1c[1] - _p0c[1])
        if _dzc > 200.0 and _m_incl.hypot(_dxc, _dyc) > 20.0:
            _incl_col_info[str(_ci["id"])] = {
                "slope_x": _dxc / _dzc,
                "slope_y": _dyc / _dzc,
                "x_top": float(_p1c[0]),
                "y_top": float(_p1c[1]),
                "z_top": float(_p1c[2]),
                "z_bot": float(_p0c[2]),
                "d_mm": float(_ci.get("d_mm", 750.0) or 750.0),
                "bf_mm": float(_ci.get("bf_mm", 750.0) or 750.0),
            }

    if _incl_col_info:
        def _attach_incl_meta(conn_it: Dict[str, Any]) -> Optional[Dict[str, float]]:
            cid_s = str(conn_it.get("support_id") or "")
            ic = _incl_col_info.get(cid_s)
            if ic is None:
                return None
            u_in = conn_it.get("u_in") or [1.0, 0.0, 0.0]
            m_par = ic["slope_x"] * float(u_in[0]) + ic["slope_y"] * float(u_in[1])
            if abs(m_par) < 0.015:
                return None
            h_base = float(conn_it.get("face_mm", 0.5 * ic["d_mm"]) or (0.5 * ic["d_mm"]))
            h_horiz = h_base * _m_incl.sqrt(1.0 + m_par * m_par)
            z_cl = float(conn_it["p_node"][2])
            d_bm = float(conn_it.get("d_mm", 500.0) or 500.0)
            s_top = h_horiz + m_par * ((z_cl + 0.5 * d_bm) - ic["z_top"])
            s_bot = h_horiz + m_par * ((z_cl - 0.5 * d_bm) - ic["z_top"])
            conn_it["col_incl_slope_par"] = round(m_par, 6)
            conn_it["col_incl_h_horiz_mm"] = round(h_horiz, 2)
            conn_it["col_incl_z_top_mm"] = round(ic["z_top"], 2)
            conn_it["col_incl_face_top_mm"] = round(s_top, 2)
            conn_it["col_incl_face_bot_mm"] = round(s_bot, 2)
            return {"m_par": m_par, "s_top": s_top, "s_bot": s_bot, "h_horiz": h_horiz}

        _bm_by_id_incl = {b["id"]: b for b in beams_out}

        for _sc_i in simple_conns_out:
            if (_sc_i.get("support_kind") or "").upper() != "COLUMN":
                continue
            _im = _attach_incl_meta(_sc_i)
            if _im is None:
                continue
            # در سمت +Y (ستون به سمت تیر خم شده در بالا: m_par > 0)، تیر باید از s_top + 15mm شروع شود تا با گوشه بالای ستون تداخل نکند!
            _gap_s = max(15.0, float(_sc_i.get("gap_mm", 15.0) or 15.0))
            if _im["m_par"] > 0.015:
                _new_cb = round(_im["s_top"] + _gap_s, 2)
                _sc_i["cutback_mm"] = _new_cb
                _bo = _bm_by_id_incl.get(_sc_i["beam_id"])
                if _bo is not None:
                    _u = _sc_i["u_in"]
                    _pn = _sc_i["p_node"]
                    _ep = [round(_pn[k] + _u[k] * _new_cb, 2) for k in range(3)]
                    if _sc_i["end_tag"] == "I":
                        _bo["start"] = _ep
                    else:
                        _bo["end"] = _ep

        for _rc_i in rigid_conns_out:
            _im = _attach_incl_meta(_rc_i)
            if _im is None:
                continue
            # برای تیرهای سمت -Y (m_par < 0 مثل B178 روی D4): شروع هندل تیر روی s_top قرار می‌گیرد تا Fitting مایل در conn_rigid_native کل سر تیر را موازی دیواره مایل ببرد!
            _bo = _bm_by_id_incl.get(_rc_i["beam_id"])
            if _bo is not None and _im["m_par"] < -0.015:
                _s_hdl = max(120.0, _im["s_top"] - 10.0)
                _u = _rc_i["u_in"]
                _pn = _rc_i["p_node"]
                _ep = [round(_pn[k] + _u[k] * _s_hdl, 2) for k in range(3)]
                if _rc_i["end_tag"] == "I":
                    _bo["start"] = _ep
                else:
                    _bo["end"] = _ep

        # غنی‌سازی تمام چشمه‌های اتصال (Panel Zones) روی ستون‌های مایل با شیب دقیق محور ستون
        # تا دیافراگم‌های TOP و BOT هر کدام دقیقاً هم‌مرکز با مقطع افقی ستون در همان تراز Z باشند (صفر بیرون‌زدگی!)
        for _pz_i in panel_zones_out:
            _ic_pz = _incl_col_info.get(str(_pz_i.get("col_id") or ""))
            if _ic_pz is None:
                _px_i, _py_i, _pz_top_i = float(_pz_i["cx_mm"]), float(_pz_i["cy_mm"]), float(_pz_i["z_top_mm"])
                for _ic_cand in _incl_col_info.values():
                    if abs(_pz_top_i - _ic_cand["z_top"]) <= 450.0:
                        if _m_incl.hypot(_px_i - _ic_cand["x_top"], _py_i - _ic_cand["y_top"]) <= 420.0:
                            _ic_pz = _ic_cand
                            break
            if _ic_pz is not None:
                _pz_i["col_incl_slope_x"] = round(_ic_pz["slope_x"], 6)
                _pz_i["col_incl_slope_y"] = round(_ic_pz["slope_y"], 6)
                _pz_i["col_incl_z_top_mm"] = round(_ic_pz["z_top"], 2)
                _pz_i["cx_mm"] = round(_ic_pz["x_top"], 2)
                _pz_i["cy_mm"] = round(_ic_pz["y_top"], 2)
                # اطمینان از قرارگیری دیافراگم بالایی کاملاً پایین‌تر از برش افقی سر ستون
                _t_cp_i = float(_pz_i.get("t_cp_mm", 20.0) or 20.0)
                if float(_pz_i["z_top_mm"]) > _ic_pz["z_top"] - 0.5 * _t_cp_i - 5.0:
                    _pz_i["z_top_mm"] = round(_ic_pz["z_top"] - 0.5 * _t_cp_i - 5.0, 2)

    floor_slabs_out: List[Dict[str, Any]] = []
    if opts.include_slabs:
        from tekla_link.slab_deck_native import build_floor_slabs_payload
        floor_slabs_out = build_floor_slabs_payload(
            snap, [s for s, _ in story_elevs],
            slab_system=opts.slab_system,
            slab_thickness_mm=opts.slab_thickness_mm,
            stair_package=stair_package,
            stair_packages=stair_packages,
            rigid_connections=rigid_conns_out,
            typ_summary=typ_summary,
            slab_params=opts.slab_params,
            beam_connector_layouts=composite_beam_layouts,
        )

    staircases_out: List[Dict[str, Any]] = []
    if opts.include_staircase and (stair_package is not None or stair_packages):
        from tekla_link.staircase_native import build_staircases_tekla_payload
        _all_story_elevs = resolver.get_story_elevations("ALL")
        staircases_out = build_staircases_tekla_payload(
            story_elevs_all=_all_story_elevs,
            valid_stories=[s for s, _ in story_elevs],
            stair_package=stair_package,
            stair_packages=stair_packages,
        )

    base_plates_out: List[Dict[str, Any]] = []
    if opts.include_base_plates and base_plate_summary is not None and getattr(base_plate_summary, "types", None):
        for _grp in base_plate_summary.types:
            _r = _grp.design_result
            if _r is None:
                continue
            for _cname in _grp.member_col_names:
                _col = snap.columns.get(_cname)
                if _col is None:
                    continue
                if (not _is_all_stories) and ((_col.story or "STORY1").upper() not in valid_stories_upper):
                    continue
                _bx, _by, _bz = _col.coord_i if _col.coord_i[2] <= _col.coord_j[2] else _col.coord_j
                _ang_bp = math.radians(float(getattr(_col, 'local_angle_deg', 0.0) or 0.0))
                _rx = (math.cos(_ang_bp), math.sin(_ang_bp), 0.0)
                _ly = (-_rx[1], _rx[0], 0.0)
                base_plates_out.append({
                    "col_id": _col.name, "type_id": _grp.type_id, "story": _col.story or "BASE",
                    "cx_mm": round(_bx * 1000.0, 2), "cy_mm": round(_by * 1000.0, 2), "z_bot_mm": round(_bz * 1000.0, 2),
                    "rx": [round(_rx[0], 6), round(_rx[1], 6), 0.0], "ly": [round(_ly[0], 6), round(_ly[1], 6), 0.0],
                    "B_mm": float(_r.B_mm), "D_mm": float(_r.D_mm), "tp_mm": float(_r.tp_mm),
                    "col_d_mm": float(_r.col_d_mm), "col_bf_mm": float(_r.col_bf_mm),
                    "grout_mm": float(_r.grout_mm), "air_vent_hole_mm": float(_r.air_vent_hole_mm),
                    "edge_dist_mm": float(_r.edge_dist_mm),
                    "n_rows_along_B": int(_r.n_rows_along_B), "n_cols_along_D": int(_r.n_cols_along_D),
                    "anchor_layout_pattern": str(getattr(_r, "anchor_layout_pattern", "TWO_SIDED")),
                    "anchor_coords_mm": list(getattr(_r, "anchor_coords_mm", None) or []),
                    "stiffener_layout": str(getattr(_r, "stiffener_layout", "FLANGE_WEB_EXT")),
                    "anchor_diam_mm": float(_r.anchor_diam_draw_mm),
                    "anchor_embed_mm": float(_r.anchor_embed_mm), "anchor_end_type": str(_r.anchor_end_type),
                    "has_stiffeners": bool(_r.has_stiffeners),
                    "stiffener_height_mm": float(_r.stiffener_height_mm), "stiffener_thk_mm": float(_r.stiffener_thk_mm),
                    "stiffener_count_critical": int(_r.stiffener_count_critical), "weld_stiff_to_col_mm": float(_r.weld_stiff_to_col_mm),
                    "stiffener_y_positions_mm": list(getattr(_r, "stiffener_y_positions_mm", None) or []),
                    "stiffener_x_positions_mm": list(getattr(_r, "stiffener_x_positions_mm", None) or []),
                    "custom_stiffener_segments_mm": list(getattr(_r, "custom_stiffener_segments_mm", None) or []),
                    "has_shear_key": bool(_r.has_shear_key), "shear_key_profile": str(_r.shear_key_profile),
                    "shear_key_length_mm": float(_r.shear_key_length_mm),
                    "material": "S355JR" if float(getattr(base_plate_summary.params, "plate_fy_mpa", 240.0)) >= 340.0 else "S235JR",
                })


    column_splices_out: List[Dict[str, Any]] = []
    if opts.include_column_splices and column_splice_summary is not None and getattr(column_splice_summary, "types", None):
        _col_map_cs = snap.columns
        for _grp in column_splice_summary.types:
            _r = _grp.design_result
            if _r is None:
                continue
            for _m in (_grp.member_records or []):
                _st_top = str(_m.get("story_top", ""))
                if (not _is_all_stories) and (_st_top.upper() not in valid_stories_upper):
                    continue
                _ct = _col_map_cs.get(str(_m.get("col_top_name", "")))
                _ang_cs = math.radians(float(getattr(_ct, "local_angle_deg", 0.0) or 0.0)) if _ct else 0.0
                _rx = (math.cos(_ang_cs), math.sin(_ang_cs), 0.0)
                _ly = (-_rx[1], _rx[0], 0.0)
                column_splices_out.append({
                    "type_id": _grp.type_id,
                    "col_bot_id": str(_m.get("col_bot_name", "")),
                    "col_top_id": str(_m.get("col_top_name", "")),
                    "story_bot": str(_m.get("story_bot", "")),
                    "story_top": _st_top,
                    "cx_mm": round(float(_m.get("x_m", 0.0)) * 1000.0, 2),
                    "cy_mm": round(float(_m.get("y_m", 0.0)) * 1000.0, 2),
                    "z_splice_mm": round(float(_m.get("z_splice_m", 0.0)) * 1000.0, 2),
                    "rx": [round(_rx[0], 6), round(_rx[1], 6), 0.0],
                    "ly": [round(_ly[0], 6), round(_ly[1], 6), 0.0],
                    "splice_method": str(_r.splice_method),
                    "shape_family": str(_r.shape_family),
                    "is_cft_to_steel": bool(getattr(_r, "is_cft_to_steel", False)),
                    "d_bot_mm": float(_r.d_bot_mm), "bf_bot_mm": float(_r.bf_bot_mm),
                    "d_top_mm": float(_r.d_top_mm), "bf_top_mm": float(_r.bf_top_mm),
                    "tf_top_mm": float(_r.tf_top_mm), "tw_top_mm": float(_r.tw_top_mm),
                    "has_taper_1_6": bool(_r.has_taper_1_6), "taper_length_mm": float(_r.taper_length_mm),
                    "flange_plate_b_mm": float(_r.flange_plate_b_mm), "flange_plate_t_mm": float(_r.flange_plate_t_mm),
                    "flange_plate_L_half_mm": float(_r.flange_plate_L_half_mm), "flange_weld_aw_mm": float(_r.flange_weld_aw_mm),
                    "flange_filler_t_mm": float(_r.flange_filler_t_mm), "flange_filler_b_mm": float(_r.flange_filler_b_mm),
                    "flange_filler_L_mm": float(_r.flange_filler_L_mm),
                    "web_plate_b_mm": float(_r.web_plate_b_mm), "web_plate_t_mm": float(_r.web_plate_t_mm),
                    "web_plate_L_half_mm": float(_r.web_plate_L_half_mm), "web_weld_aw_mm": float(_r.web_weld_aw_mm),
                    "bolt_d_mm": float(_r.bolt_d_mm), "bolt_grade": str(_r.bolt_grade),
                    "flange_bolt_rows": int(_r.flange_bolt_rows), "flange_bolt_cols": int(_r.flange_bolt_cols),
                    "flange_bolt_pitch_mm": float(_r.flange_bolt_pitch_mm), "flange_bolt_gage_mm": float(_r.flange_bolt_gage_mm),
                    "flange_bolt_edge_mm": float(_r.flange_bolt_edge_mm),
                    "web_bolt_rows": int(_r.web_bolt_rows), "web_bolt_cols": int(_r.web_bolt_cols),
                    "web_bolt_pitch_mm": float(_r.web_bolt_pitch_mm), "web_bolt_edge_mm": float(_r.web_bolt_edge_mm),
                    "material": "S355JR" if float(getattr(column_splice_summary.params, "plate_fy_mpa", 240.0)) >= 340.0 else "S235JR",
                })

    # تخصیص شناسه یکتای پایدار (SCP_UID) به تمام اعضا و اتصالات برای همگام‌سازی مرحله‌ای و قفل ویرایش دستی (فاز ۶-۱)
    for _it in columns_out:
        _it["scp_uid"] = f"COL::{_it.get('id', '')}"
    for _it in roof_caps_out:
        _it["scp_uid"] = f"CAP::{_it.get('col_id', '')}"
    for _it in beams_out:
        _it["scp_uid"] = f"BEAM::{_it.get('id', '')}"
    for _it in braces_out:
        _it["scp_uid"] = f"BRACE::{_it.get('id', '')}"
    for _it in cantilever_end_plates_out:
        _it["scp_uid"] = f"CANT::{_it.get('beam_id', '')}::{_it.get('end_tag', 'J')}"
    for _it in simple_conns_out:
        _it["scp_uid"] = f"SIMPLE::{_it.get('beam_id', '')}::{_it.get('end_tag', '')}"
    for _it in rigid_conns_out:
        _it["scp_uid"] = f"RIGID::{_it.get('beam_id', '')}::{_it.get('end_tag', '')}"
    for _it in panel_zones_out:
        _it["scp_uid"] = f"PZ::{_it.get('col_id', _it.get('joint_name', ''))}::{_it.get('story', '')}"
    for _it in continuous_conns_out:
        _it["scp_uid"] = f"CONT::{_it.get('crossing_id', '') or (_it.get('main_beam_id', '') + '_' + _it.get('cross_beam_id', ''))}"
    for _i_g, _it in enumerate(gusset_plates_out):
        _it["scp_uid"] = f"GUSSET::{_it.get('brace_id', _i_g)}::{_it.get('end_tag', '')}"
    for _i_fb, _it in enumerate(fly_braces_out):
        _it["scp_uid"] = f"FLYBRACE::{_it.get('beam_id', _i_fb)}::{_it.get('station_idx', _i_fb)}"
    for _i_ws, _it in enumerate(web_stiffeners_out):
        _it["scp_uid"] = f"WEBSTIFF::{_it.get('beam_id', _i_ws)}::{_i_ws}"
    for _i_sl, _it in enumerate(floor_slabs_out):
        _it["scp_uid"] = f"SLAB::{_it.get('story', '')}::{_i_sl}"
    for _i_st, _it in enumerate(staircases_out):
        _it["scp_uid"] = f"STAIR::{_it.get('story', '')}::{_it.get('stair_id', _i_st)}"
    for _it in base_plates_out:
        _it["scp_uid"] = f"BP::{_it.get('col_id', '')}"
    for _it in column_splices_out:
        _it["scp_uid"] = f"CS::{_it.get('col_bot_id', '')}::{_it.get('col_top_id', '')}"

    # فاز ۶-۲: استخراج مرز فازها (ستون‌های طبقات پایین‌تر که قبلاً در Tekla ساخته شده‌اند ولی میزبان وصله/اتصال فاز جدید هستند)
    _sent_col_ids = {str(c.get("id", "")) for c in columns_out if c.get("id")}
    boundary_handoffs_out: List[Dict[str, Any]] = []
    _seen_bh: set = set()
    for _cs_it in column_splices_out:
        _cb = str(_cs_it.get("col_bot_id", "") or "")
        if _cb and (_cb not in _sent_col_ids) and (_cb not in _seen_bh):
            _seen_bh.add(_cb)
            _z_sp = float(_cs_it.get("z_splice_mm", 0.0) or 0.0)
            _tap = float(_cs_it.get("taper_length_mm", 0.0) or 0.0) if bool(_cs_it.get("has_taper_1_6", False)) else 0.0
            boundary_handoffs_out.append({
                "col_bot_id": _cb,
                "col_top_id": str(_cs_it.get("col_top_id", "") or ""),
                "story_bot": str(_cs_it.get("story_bot", "") or ""),
                "story_top": str(_cs_it.get("story_top", "") or ""),
                "z_splice_mm": round(_z_sp, 2),
                "taper_length_mm": round(_tap, 2),
                "target_top_z_mm": round(_z_sp - _tap, 2),
            })

    _bh_ids: set = set(_seen_bh)
    for _rc_it in rigid_conns_out:
        _cid = str(_rc_it.get("col_id", "") or "")
        if _cid and _cid not in _sent_col_ids:
            _bh_ids.add(_cid)
    for _pz_it in panel_zones_out:
        _cid = str(_pz_it.get("col_id", "") or "")
        if _cid and _cid not in _sent_col_ids:
            _bh_ids.add(_cid)
    boundary_host_ids_out = sorted(_bh_ids)

    _eff_story_filter = "ALL" if _is_all_stories else ",".join(s for s, _ in story_elevs)
    return {
        "schema_version": "1.2",
        "phase": "PHASE6_2_BOUNDARY_AND_LOCK_SYNC",
        "boundary_column_handoffs": boundary_handoffs_out,
        "boundary_host_ids": boundary_host_ids_out,
        "project_name": project_name,
        "story_filter": _eff_story_filter,
        "selected_stories": [s for s, _ in story_elevs],
        "all_stories": [s for s, _ in _all_story_elevs_full],
        "sync_mode": _sync_mode,
        "respect_manual_locks": bool(getattr(opts, "respect_manual_locks", True)),
        "stories": [s for s, _ in story_elevs],
        "grid": grid_data,
        "columns": columns_out,
        "roof_caps": roof_caps_out,
        "beams": beams_out,
        "braces": braces_out,
        "simple_connections": simple_conns_out,
        "rigid_connections": rigid_conns_out,
        "panel_zones": panel_zones_out,
        "continuous_connections": continuous_conns_out,
        "gusset_plates": gusset_plates_out,
        "brace_x_splices": x_splices_out,
        "fly_braces": fly_braces_out,
        "web_stiffeners": web_stiffeners_out,
        "floor_slabs": floor_slabs_out,
        "staircases": staircases_out,
        "base_plates": base_plates_out,
        "column_splices": column_splices_out,
        "cleanup_staircases_if_empty": bool(opts.include_staircase),
        "cleanup_slabs_if_empty": bool(opts.include_slabs),
        "split_parent_ids": split_parent_ids_out,
        "beam_copes": beam_copes_out,
        "neighbor_flange_cuts": neighbor_flange_cuts_out,
        "cantilever_end_plates": cantilever_end_plates_out,
    }


def save_tekla_payload(payload: Dict[str, Any], out_path: str | Path) -> Path:
    p = Path(out_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return p
