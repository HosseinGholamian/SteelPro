# -*- coding: utf-8 -*-
"""
bim/frame_builder.py
گام ۲ — سازنده اسکلت تمیز و بدون تداخل (Columns, Beams, Braces) همراه با:
  - هم‌ترازی دقیق روی بال تیرها (T.O.S.) و چرخش واقعی ستون‌ها (local_angle_deg)
  - برش‌های Boolean واقعی روی بدنه تیر در IFC4:
      ۱) برش بال فوقانی و تحتانی تیرهای فرعی (Top/Bottom Cope) در محل تلاقی با تیر اصلی
      ۲) برش کمانی دوطرفه بال تیرهای قاب خمشی RBS (Dogbone)
  - سخت‌کننده‌های عرضی جان تیرها و ورق‌های مضاعف جان (بر اساس خروجی beam_stiffeners.py)
  - کوتاه‌کردن دقیق دو سر مهاربندها تا خط گاست (جلوگیری از تداخل در گره‌ها)
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from core.models import BeamData, BraceData, ColumnData, SectionGeometry, StructuralModelSnapshot
from bim.geometry_engine import (
    ResolvedBeam3D,
    ResolvedBrace3D,
    ResolvedColumn3D,
    StructuralGeometryResolver,
    v_add,
    v_scale,
)
from bim.step_writer import IFC4StepWriter, new_guid, step_esc


@dataclass
class FrameBuildResult:
    """نتایج و نقشه‌های هندسی حل‌شده اسکلت برای استفاده مستقیم در سازنده‌های اتصالات (گام‌های ۳ تا ۶)."""
    resolved_columns: Dict[str, ResolvedColumn3D] = field(default_factory=dict)
    resolved_beams: Dict[str, ResolvedBeam3D] = field(default_factory=dict)
    resolved_braces: Dict[str, ResolvedBrace3D] = field(default_factory=dict)
    columns_count: int = 0
    beams_count: int = 0
    braces_count: int = 0
    cope_cuts_count: int = 0
    rbs_cuts_count: int = 0
    stiffener_plates_count: int = 0
    roof_cap_plates_count: int = 0
    inclined_columns_count: int = 0


def pick_member_material_key(role: str, sec: Optional[SectionGeometry], mat_name: str, fy_mpa: float) -> str:
    """تعیین کلید متریال واقعی از پالت استاندارد IFC4 بر اساس نقش سازه‌ای و رده فولاد/بتن."""
    mu = (mat_name or "").upper()
    sn = (sec.name if sec else "").upper()
    is_st52 = ("52" in mu) or ("52" in sn) or (fy_mpa >= 310.0)
    if role == "COL":
        if sn.startswith("CFT"):
            return "COL_CFT"
        if is_st52:
            return "COL_ST52"
        if mu.startswith("C") and fy_mpa < 100.0:
            return "CONC_C25"
        return "COL_ST37"
    if role == "BEAM_RIGID":
        return "BM_RIGID_ST52" if is_st52 else "BM_RIGID_ST37"
    if role == "BEAM_SIMPLE":
        return "BM_SIMPLE_ST52" if is_st52 else "BM_SIMPLE_ST37"
    if role == "BRACE":
        return "BRACE_ST52" if is_st52 else "BRACE_ST37"
    return "BM_RIGID_ST37"


def _add_beam_web_reinforcements(
    w: IFC4StepWriter,
    rb: ResolvedBeam3D,
    stiff_res: Any,
    storey_pl: int,
    storey_z_mm: float,
    rigid_res: Optional[Any] = None,
) -> Tuple[List[int], int]:
    """
    تولید سخت‌کننده‌های عرضی جان تیر (Transverse Stiffeners) و ورق‌های مضاعف جان (Web Doubler)
    بر اساس خروجی طراحی design/beam_stiffeners.py.
    """
    created: List[int] = []
    if stiff_res is None:
        return created, 0

    h_clear = max(60.0, rb.d_mm - 2.0 * rb.tf_mm - 4.0)
    half_clear_w = max(25.0, 0.5 * (rb.bf_mm - rb.tw_mm) - 4.0)
    u = rb.u_axis
    vx = rb.vx_width
    vy = rb.vy_up

    def _pt_rel(s_from_node: float, x_w: float, y_up: float) -> Tuple[float, float, float]:
        p = rb.point_from_end("I", s_from_node, x_w, y_up)
        return (p[0], p[1], p[2] - storey_z_mm)

    # ۱) سخت‌کننده‌های عرضی جفتی در طول دهانه
    if getattr(stiff_res, "need_transverse_stiffener", False):
        a_sp = float(getattr(stiff_res, "stiffener_spacing_mm", 0.0) or 0.0)
        b_st = float(getattr(stiff_res, "stiffener_width_mm", 0.0) or 0.0)
        t_st = float(getattr(stiff_res, "stiffener_thickness_mm", 10.0) or 10.0)
        b_st = max(30.0, min(half_clear_w, b_st if b_st > 10.0 else half_clear_w))
        t_st = max(6.0, min(25.0, t_st))
        if a_sp < 150.0:
            a_sp = max(300.0, rb.d_mm)

        s_min = rb.end_i.cutback_mm + max(250.0, 0.5 * a_sp)
        s_max = rb.length_cc_mm - rb.end_j.cutback_mm - max(250.0, 0.5 * a_sp)
        if s_max > s_min + 50.0:
            n_st = min(14, max(1, int(math.floor((s_max - s_min) / a_sp)) + 1))
            step_s = (s_max - s_min) / max(1, n_st - 1) if n_st > 1 else 0.0
            for idx_s in range(n_st):
                s_pos = (0.5 * (s_min + s_max)) if n_st == 1 else (s_min + idx_s * step_s)
                for sgn_lbl, sgn in (("L", 1.0), ("R", -1.0)):
                    org = _pt_rel(s_pos - 0.5 * t_st, sgn * (0.5 * rb.tw_mm + 0.5 * b_st), 0.0)
                    created.append(
                        w.create_plate_box(
                            name=f"WebStiff_{rb.beam.label}_{idx_s+1}{sgn_lbl}",
                            tag=f"{rb.beam.label}_WS{idx_s+1}{sgn_lbl}",
                            mat_key="WEB_STIFF",
                            origin_mm=org,
                            axis_z=u,
                            ref_x=vx,
                            size_x_mm=b_st,
                            size_y_mm=h_clear,
                            extrude_z_mm=t_st,
                            pset_kv=(
                                ("Beam", rb.beam.label),
                                ("Part", "TransverseWebStiffener"),
                                ("Thickness_mm", t_st),
                                ("Width_mm", round(b_st, 1)),
                                ("Spacing_mm", round(a_sp, 1)),
                            ),
                            rel_placement=storey_pl,
                        )
                    )

    # ۲) ورق مضاعف جان تیر با رعایت کامل ناحیه حفاظت‌شده و عدم تداخل با ورق/پیچ‌های اتصالات صلب
    if getattr(stiff_res, "need_web_doubler", False):
        t_db = float(getattr(stiff_res, "doubler_thickness_each_mm", 8.0) or 8.0)
        n_sides = int(getattr(stiff_res, "doubler_sides", 2) or 2)
        ct_r = (getattr(rigid_res, "conn_type", "") or "").upper() if rigid_res is not None else ""
        fc_r = (getattr(rigid_res, "flange_connection", None) or {}) if rigid_res is not None else {}
        wc_r = (getattr(rigid_res, "web_connection", None) or {}) if rigid_res is not None else {}
        g_r = (getattr(rigid_res, "geometry", None) or {}) if rigid_res is not None else {}

        # حاشیه آزاد از بر ستون تا ابتدای ورق مضاعف (صفر تداخل با RBS / BFP / WFP / TREE_SPLICE)
        clear_from_face = 130.0
        if ct_r == "RBS":
            a_m = float(g_r.get("a_mm", fc_r.get("cut_a_mm", 150.0)) or 150.0)
            b_m = float(g_r.get("b_mm", fc_r.get("cut_b_mm", 350.0)) or 350.0)
            clear_from_face = a_m + b_m + 35.0
        elif ct_r == "BFP":
            bw_p = float(wc_r.get("plate_width_mm", 110.0) or 110.0)
            clear_from_face = max(bw_p + 25.0, 140.0)
        elif ct_r == "WFP":
            leg_w = float(wc_r.get("leg_mm", 90.0) or 90.0)
            clear_from_face = max(leg_w + 25.0, 130.0)
        elif ct_r == "TREE_SPLICE":
            stub_m = float(fc_r.get("stub_length_mm", 1000.0) or 1000.0)
            s_c = min(stub_m, max(260.0, 0.36 * rb.length_net_mm))
            bw_tot = float(wc_r.get("splice_plate_total_width_mm", 220.0) or 220.0)
            clear_from_face = s_c + 0.5 * bw_tot + 30.0

        if t_db >= 4.0 and rb.length_net_mm > 2.0 * clear_from_face + 240.0:
            avail_each = max(0.0, 0.48 * rb.length_net_mm - clear_from_face)
            l_zone = min(avail_each, max(320.0, 1.15 * rb.d_mm))
            h_db = max(60.0, h_clear - 28.0)
            sides = (("L", 1.0), ("R", -1.0)) if n_sides >= 2 else (("L", 1.0),)
            if l_zone >= 180.0:
                for end_lbl, s_start in (
                    ("I", rb.end_i.support_face_mm + clear_from_face),
                    ("J", rb.length_cc_mm - rb.end_j.support_face_mm - clear_from_face - l_zone),
                ):
                    for sgn_lbl, sgn in sides:
                        org = _pt_rel(s_start, sgn * (0.5 * rb.tw_mm + 0.5 * t_db), 0.0)
                        created.append(
                            w.create_plate_box(
                                name=f"WebDoubler_{rb.beam.label}_{end_lbl}{sgn_lbl}",
                                tag=f"{rb.beam.label}_WD_{end_lbl}{sgn_lbl}",
                                mat_key="WEB_STIFF",
                                origin_mm=org,
                                axis_z=u,
                                ref_x=vx,
                                size_x_mm=t_db,
                                size_y_mm=h_db,
                                extrude_z_mm=l_zone,
                                pset_kv=(
                                    ("Beam", rb.beam.label),
                                    ("Part", "BeamWebDoubler"),
                                    ("Thickness_mm", t_db),
                                    ("Length_mm", round(l_zone, 1)),
                                ),
                                rel_placement=storey_pl,
                            )
                        )

    return created, len(created)


def build_frame_elements(
    w: IFC4StepWriter,
    snap: StructuralModelSnapshot,
    resolver: StructuralGeometryResolver,
    storey_ids: Dict[str, int],
    storey_pls: Dict[str, int],
    storey_z: Dict[str, float],
    storey_elems: Dict[str, List[int]],
    rigid_by_beam: Optional[Dict[str, Any]] = None,
    simple_by_end: Optional[Dict[Tuple[str, str], Any]] = None,
    stiffener_by_beam: Optional[Dict[str, Any]] = None,
    include_cope_cuts: bool = True,
    include_rbs_cuts: bool = True,
    include_web_stiffeners: bool = True,
    progress_cb: Optional[Callable[[int, str], None]] = None,
) -> FrameBuildResult:
    """
    ساخت کامل و بدون تداخل ستون‌ها، تیرها (با برش‌های Boolean Cope و RBS + سخت‌کننده‌های جان) و مهاربندها.
    """
    res = FrameBuildResult()
    rigid_map = rigid_by_beam or {}
    simple_map = simple_by_end or {}
    stiff_map = stiffener_by_beam or {}
    valid_stories: Set[str] = set(storey_ids.keys())

    # ------------------------------------------------------------------
    # ۱) ستون‌ها (IfcColumn) با زاویه چرخش دقیق local_angle_deg
    # ------------------------------------------------------------------
    col_list = [c for c in snap.columns.values() if (c.story or "STORY1") in valid_stories]
    n_cols = max(1, len(col_list))
    for idx_c, col in enumerate(col_list):
        if progress_cb and idx_c % 200 == 0:
            progress_cb(12 + int(14 * idx_c / n_cols), f"صدور ستون‌ها ({idx_c:,}/{n_cols:,})...")
            time.sleep(0.001)
        rc = resolver.resolve_column(col)
        if rc is None:
            continue
        st = rc.story
        z_st = storey_z[st]
        fy_mpa = col.material.fy_mpa if col.material else 240.0
        mat_nm = col.material.name if col.material else (col.section.material_name if col.section else "ST37")
        mkey = pick_member_material_key("COL", col.section, mat_nm, fy_mpa)
        t_cap = 15.0 if (rc.is_roof_top and not rc.is_inclined) else 0.0
        top_plate_rise = 0.0
        if rc.is_roof_top and rigid_map:
            jnt_top = snap.joints.get(col.point_j) or snap.joints.get(col.point_i)
            if jnt_top is not None:
                for bnm_j in list(jnt_top.x_beams) + list(jnt_top.y_beams):
                    rr = rigid_map.get(bnm_j)
                    if rr is not None:
                        ct_j = (getattr(rr, "conn_type", "") or "").upper()
                        fc_j = getattr(rr, "flange_connection", None) or {}
                        if ct_j == "BFP":
                            top_plate_rise = max(top_plate_rise, float(fc_j.get("plate_thickness_mm", 0.0) or 0.0))
                        elif ct_j == "WFP":
                            pt_j = fc_j.get("plate_top", {}) or {}
                            top_plate_rise = max(top_plate_rise, float(pt_j.get("t_mm", 0.0) or 0.0))

        col_len_emit = max(100.0, rc.length_mm + top_plate_rise - t_cap)
        prof_id = w.profile_for_section(col.section, col.section_name or "BOX300x15")
        shape = w.make_extruded_shape(prof_id, col_len_emit, w.style_id(mkey))
        pl = w.local_placement(
            (rc.p_bot_mm[0], rc.p_bot_mm[1], rc.p_bot_mm[2] - z_st),
            rc.u_axis,
            rc.ref_x,
            rel_to=storey_pls[st],
        )
        cid = w.add(
            f"IFCCOLUMN({step_esc(new_guid())},#{w.owner_hist},{step_esc(f'{col.label} ({col.section_name})')},"
            f"{step_esc(col.section_name)},{step_esc(col.section_name)},#{pl},#{shape},{step_esc(col.name)},.COLUMN.)"
        )
        w.bind_material(mkey, cid)
        w.bind_pset(
            "Pset_SteelConnPro_Column",
            (
                ("Label", col.label),
                ("Section", col.section_name),
                ("Material", mat_nm),
                ("Story", st),
                ("LocalAngle_deg", round(col.local_angle_deg, 1)),
                ("Length_mm", round(col_len_emit, 1)),
                ("IsRoofTop", rc.is_roof_top),
            ),
            cid,
        )
        storey_elems[st].append(cid)

        # ورق درپوش بام (Roof Cap Plate) جهت بستن کامل سر ستون باکس/H در تراز بام بدون بیرون‌زدگی
        if t_cap >= 8.0 and mkey != "CONC_C25":
            cap_id = w.create_plate_box(
                name=f"RoofCapPL_{col.label}_{st}",
                tag=f"{col.label}_CAP",
                mat_key=mkey,
                origin_mm=(rc.p_top_mm[0], rc.p_top_mm[1], rc.p_top_mm[2] + top_plate_rise - t_cap - z_st),
                axis_z=(0.0, 0.0, 1.0),
                ref_x=rc.ref_x,
                size_x_mm=rc.bf_mm,
                size_y_mm=rc.d_mm,
                extrude_z_mm=t_cap,
                pset_kv=(("Column", col.label), ("Part", "RoofColumnCapPlate"), ("Thickness_mm", t_cap)),
                rel_placement=storey_pls[st],
            )
            storey_elems[st].append(cap_id)
            res.roof_cap_plates_count += 1

        res.resolved_columns[col.name] = rc
        res.columns_count += 1

    # ------------------------------------------------------------------
    # ۲) تیرها (IfcBeam) — هم‌تراز T.O.S. + برش‌های Boolean Cope و RBS + سخت‌کننده جان
    # ------------------------------------------------------------------
    bm_list = [b for b in snap.beams.values() if (b.story or "STORY1") in valid_stories]
    n_bms = max(1, len(bm_list))
    for idx_b, bm in enumerate(bm_list):
        if progress_cb and idx_b % 250 == 0:
            progress_cb(
                26 + int(24 * idx_b / n_bms),
                f"صدور تیرها و برش‌های Cope/RBS ({idx_b:,}/{n_bms:,} | برش Cope={res.cope_cuts_count:,})...",
            )
            time.sleep(0.001)
        rb = resolver.resolve_beam(bm)
        if rb is None:
            continue
        st = rb.story
        z_st = storey_z[st]
        is_pinned = (bm.pin_status or "Fixed") != "Fixed"
        role = "BEAM_SIMPLE" if is_pinned else "BEAM_RIGID"
        predef = "JOIST" if is_pinned else "BEAM"
        fy_mpa = bm.material.fy_mpa if bm.material else 240.0
        mat_nm = bm.material.name if bm.material else (bm.section.material_name if bm.section else "ST37")
        mkey = pick_member_material_key(role, bm.section, mat_nm, fy_mpa)

        prof_id = w.profile_for_section(bm.section, bm.section_name or "IPE240")
        shape = w.make_extruded_shape(prof_id, rb.length_net_mm, w.style_id(mkey))
        b_pl = w.local_placement(
            (rb.start_mm[0], rb.start_mm[1], rb.start_mm[2] - z_st),
            rb.u_axis,
            rb.vx_width,
            rel_to=storey_pls[st],
        )
        bid = w.add(
            f"IFCBEAM({step_esc(new_guid())},#{w.owner_hist},{step_esc(f'{bm.label} ({bm.section_name})')},"
            f"{step_esc(bm.pin_status)},{step_esc(bm.section_name)},#{b_pl},#{shape},{step_esc(bm.name)},.{predef}.)"
        )
        w.bind_material(mkey, bid)

        rigid_res = rigid_map.get(bm.name)
        s_i = simple_map.get((bm.name, "I"))
        s_j = simple_map.get((bm.name, "J"))
        conn_tag = getattr(rigid_res, "type_id", "") if rigid_res else (
            getattr(s_i, "type_id", "") or getattr(s_j, "type_id", "") or ("PINNED" if is_pinned else "FIXED")
        )
        w.bind_pset(
            "Pset_SteelConnPro_Beam",
            (
                ("Label", bm.label),
                ("Section", bm.section_name),
                ("Material", mat_nm),
                ("Story", st),
                ("PinStatus", bm.pin_status),
                ("ConnTypeID", conn_tag),
                ("NetLength_mm", round(rb.length_net_mm, 1)),
                ("CopeI", rb.end_i.is_coped_top),
                ("CopeJ", rb.end_j.is_coped_top),
            ),
            bid,
        )
        storey_elems[st].append(bid)
        res.resolved_beams[bm.name] = rb
        res.beams_count += 1

        # الف) برش‌های Boolean واقعی بال فوقانی و تحتانی (Cope) روی تیرهای فرعی هم‌تراز
        if include_cope_cuts:
            for is_start, eg in ((True, rb.end_i), (False, rb.end_j)):
                if eg.is_coped_top and eg.cope_length_mm >= 20.0 and eg.cope_depth_mm >= 12.0:
                    w.add_beam_cope_cut(
                        bid, b_pl, is_start, rb.length_net_mm, rb.d_mm, rb.bf_mm,
                        eg.cope_length_mm, eg.cope_depth_mm, is_top=True,
                    )
                    res.cope_cuts_count += 1
                if eg.is_coped_bot and eg.cope_bot_length_mm >= 20.0 and eg.cope_bot_depth_mm >= 12.0:
                    w.add_beam_cope_cut(
                        bid, b_pl, is_start, rb.length_net_mm, rb.d_mm, rb.bf_mm,
                        eg.cope_bot_length_mm, eg.cope_bot_depth_mm, is_top=False,
                    )
                    res.cope_cuts_count += 1

        # ب) برش‌های Boolean کمانی واقعی RBS (Dogbone) در دو سر تیر قاب خمشی
        if include_rbs_cuts and rigid_res is not None and (getattr(rigid_res, "conn_type", "") or "").upper() == "RBS":
            g_rbs = getattr(rigid_res, "geometry", None) or {}
            fc_rbs = getattr(rigid_res, "flange_connection", None) or {}
            a_mm = float(g_rbs.get("a_mm", fc_rbs.get("cut_a_mm", 0.0)) or 0.0)
            b_mm = float(g_rbs.get("b_mm", fc_rbs.get("cut_b_mm", 0.0)) or 0.0)
            c_mm = float(g_rbs.get("c_mm", fc_rbs.get("cut_c_mm", 0.0)) or 0.0)
            r_mm = float(g_rbs.get("R_mm", fc_rbs.get("cut_R_mm", 0.0)) or 0.0)
            if a_mm > 10.0 and b_mm > 40.0 and c_mm > 5.0:
                if rb.end_i.support_kind == "COLUMN":
                    cuts_i = w.add_beam_rbs_cuts(bid, b_pl, True, rb.length_net_mm, rb.d_mm, rb.bf_mm, a_mm, b_mm, c_mm, r_mm)
                    res.rbs_cuts_count += len(cuts_i)
                if rb.end_j.support_kind == "COLUMN":
                    cuts_j = w.add_beam_rbs_cuts(bid, b_pl, False, rb.length_net_mm, rb.d_mm, rb.bf_mm, a_mm, b_mm, c_mm, r_mm)
                    res.rbs_cuts_count += len(cuts_j)

        # پ) سخت‌کننده‌های عرضی جان تیر و ورق مضاعف جان (در صورت اسکن در منوی ۷)
        if include_web_stiffeners and bm.name in stiff_map:
            st_ids, st_cnt = _add_beam_web_reinforcements(w, rb, stiff_map[bm.name], storey_pls[st], z_st, rigid_res=rigid_res)
            if st_ids:
                storey_elems[st].extend(st_ids)
                res.stiffener_plates_count += st_cnt

    # ------------------------------------------------------------------
    # ۳) مهاربندها (IfcMember — BRACE) و ستون‌های کج/مایل (IfcColumn — با رنگ ستون و بدون عقب‌نشینی معلق)
    # ------------------------------------------------------------------
    br_list = [br for br in snap.braces.values() if (br.story or "STORY1") in valid_stories]
    for br in br_list:
        rbr = resolver.resolve_brace(br)
        if rbr is None or rbr.is_dummy_rigid:
            continue
        st = rbr.story
        z_st = storey_z[st]
        fy_mpa = br.material.fy_mpa if br.material else 240.0
        mat_nm = br.material.name if br.material else (br.section.material_name if br.section else "ST37")
        prof_id = w.profile_for_section(br.section, br.section_name or "BOX160x10")

        if rbr.is_inclined_column:
            mkey = pick_member_material_key("COL", br.section, mat_nm, fy_mpa)
            shape = w.make_extruded_shape(prof_id, rbr.length_net_mm, w.style_id(mkey))
            pl = w.local_placement(
                (rbr.start_mm[0], rbr.start_mm[1], rbr.start_mm[2] - z_st),
                rbr.u_axis,
                rbr.vx,
                rel_to=storey_pls[st],
            )
            cid = w.add(
                f"IFCCOLUMN({step_esc(new_guid())},#{w.owner_hist},{step_esc(f'{br.label} ({br.section_name})')},"
                f"'Inclined Column',{step_esc(br.section_name)},#{pl},#{shape},{step_esc(br.name)},.COLUMN.)"
            )
            w.bind_material(mkey, cid)
            w.bind_pset(
                "Pset_SteelConnPro_Column",
                (
                    ("Label", br.label),
                    ("Section", br.section_name),
                    ("Material", mat_nm),
                    ("Story", st),
                    ("AngleFromVert_deg", rbr.angle_from_vert_deg),
                    ("IsInclinedColumn", True),
                ),
                cid,
            )
            storey_elems[st].append(cid)
            res.columns_count += 1
            res.inclined_columns_count += 1
            continue

        mkey = pick_member_material_key("BRACE", br.section, mat_nm, fy_mpa)
        shape = w.make_extruded_shape(prof_id, rbr.length_net_mm, w.style_id(mkey))
        pl = w.local_placement(
            (rbr.start_mm[0], rbr.start_mm[1], rbr.start_mm[2] - z_st),
            rbr.u_axis,
            rbr.vx,
            rel_to=storey_pls[st],
        )
        mid = w.add(
            f"IFCMEMBER({step_esc(new_guid())},#{w.owner_hist},{step_esc(f'{br.label} ({br.section_name})')},"
            f"'Seismic Brace',{step_esc(br.section_name)},#{pl},#{shape},{step_esc(br.name)},.BRACE.)"
        )
        w.bind_material(mkey, mid)
        w.bind_pset(
            "Pset_SteelConnPro_Brace",
            (
                ("Label", br.label),
                ("Section", br.section_name),
                ("Material", mat_nm),
                ("Story", st),
                ("NetLength_mm", round(rbr.length_net_mm, 1)),
            ),
            mid,
        )
        storey_elems[st].append(mid)
        res.resolved_braces[br.name] = rbr
        res.braces_count += 1

    return res
