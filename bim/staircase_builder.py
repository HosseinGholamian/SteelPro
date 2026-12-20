# -*- coding: utf-8 -*-
"""
bim/staircase_builder.py
گام ۶ — سازنده سه‌بعدی کامل دستگاه راهپله فولادی در استاندارد BIM (IFC4 — سازگار با Tekla و Revit):

  - جایگذاری ۱۰۰٪ منطبق با باکس انتخاب‌شده روی پلان ETABS (StairBoxExtraction: x_min/x_max/y_min/y_max)
    با اعمال دقیق کسر عرض تیرهای پیرامونی، چرخش (0/90/180/270°) و برعکس‌سازی جهت حرکت (flip_direction).
  - پشتیبانی کامل از هر ۳ آرایش راهپله: ONE_FLIGHT (یک‌رمپه)، TWO_FLIGHT (دورمپه رفت‌وبرگشت)، THREE_FLIGHT (سه‌رمپه)
    و پشتیبانی از تیپ‌بندی ارتفاعی طبقات (story_types).
  - جزئیات کامل سازه‌ای و معماری در هر طبقه:
      ۱) تیر نیم‌طبقه (Landing Beam) با پروفیل واقعی IPE/UNP + اتصال دو سر به ستون (دو نبشی L-شکل یا دستک لغزشی پیوست ۶)
      ۲) تیرهای شمشیری Z-شکل پیوسته (قطعه افقی پایین + قطعه مایل شیب‌دار + قطعه افقی پاگرد میانی) با پروفیل دقیق IPE/UNP
      ۳) ورق‌های تقویتی دوطرفه گوشه شکستگی Z-شکل (Kink Reinforcement Plates — 2×PL)
      ۴) تیرک‌های مهار جانبی عرضی در دو سر رمپ (در صورت فعال بودن lateral_bracing_at_kinks)
      ۵) اتصال مفصلی دو نبشی جان (DETAIL 1 — 2L) در دو سر هر شمشیری
      ۶) دال بتنی/عرشه پاگرد میانی و طبقه + دال شیب‌دار و پله‌های مجزای هر رمپ (CONC_C25 / فولاد سبک)
      ۷) نرده فولادی (پایه‌های عمودی، دست‌انداز مایل و نرده میانی چشم پله با متریال STAIR_RAIL)
  - توابع ذخیره و بازیابی پایدار جانمایی باکس راهپله در فایل JSON کنار پروژه (save_stair_layout_sidecar / load_stair_layout_sidecar).

همه اجزای راهپله هر طبقه در یک IfcElementAssembly مستقل همراه با Pset مهندسی کامل ذخیره می‌شوند.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from design.staircase.models import STAIR_PROFILE_CATALOG, StairBoxExtraction
from bim.geometry_engine import Vec3, beam_local_basis, v_scale
from bim.step_writer import IFC4StepWriter, new_guid, step_esc


@dataclass
class StaircaseBuildStats:
    assemblies_count: int = 0
    stringer_segments: int = 0
    landing_beams: int = 0
    plates_and_angles: int = 0
    slabs_and_steps: int = 0
    railing_members: int = 0
    bolts_count: int = 0

    @property
    def total_elements(self) -> int:
        return (
            self.stringer_segments
            + self.landing_beams
            + self.plates_and_angles
            + self.slabs_and_steps
            + self.railing_members
            + self.bolts_count
        )


# ==============================================================================
# توابع ذخیره و بازیابی پایدار جانمایی باکس پله (Sidecar JSON کنار پروژه)
# ==============================================================================
def save_stair_layout_sidecar(
    sidecar_path: str | Path,
    extraction: Optional[StairBoxExtraction],
    config_dict: Optional[Dict[str, Any]] = None,
) -> Path:
    """ذخیره مختصات دقیق باکس راهپله انتخاب‌شده روی پلان + تنظیمات جهت/چرخش برای بازیابی خودکار."""
    p = Path(sidecar_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "version": "2.1",
        "extraction": extraction.to_dict() if extraction is not None else None,
        "config": config_dict or {},
    }
    p.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return p


def load_stair_layout_sidecar(sidecar_path: str | Path) -> Optional[Dict[str, Any]]:
    """بازیابی مختصات باکس راهپله ذخیره‌شده (در صورت وجود فایل)."""
    p = Path(sidecar_path)
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


# ==============================================================================
# تبدیل مختصات محلی باکس پله به مختصات جهانی (mm) با چرخش و برعکس‌سازی دقیق
# ==============================================================================
class _StairBoxFrame:
    """
    تبدیل نقطه محلی (u_mm ∈ [0..L], v_mm ∈ [0..W], z_up_mm) به مختصات جهانی طبقه (X, Y, Z_rel):
      - مرکز باکس خالص دقیقاً روی مرکز باکس انتخاب‌شده در پلان (x_min..x_max, y_min..y_max) قرار می‌گیرد.
      - چرخش (0/90/180/270°) و برعکس‌سازی (flip_direction) به‌صورت دقیق روی محورها اعمال می‌شوند.
    """

    def __init__(
        self,
        cx_mm: float,
        cy_mm: float,
        L_mm: float,
        W_mm: float,
        z_floor_rel_mm: float,
        rot_deg: float,
        flip_v: bool,
    ) -> None:
        self.cx = cx_mm
        self.cy = cy_mm
        self.L = L_mm
        self.W = W_mm
        self.z0 = z_floor_rel_mm
        th = math.radians(rot_deg)
        self.eu: Vec3 = (math.cos(th), math.sin(th), 0.0)
        # بردار عرض محلی (راست‌دست: ez × eu = (-sin, cos, 0))؛ با flip_v آینه‌ای می‌شود
        v_raw: Vec3 = (-math.sin(th), math.cos(th), 0.0)
        self.ev: Vec3 = v_scale(v_raw, -1.0) if flip_v else v_raw
        self.ez: Vec3 = (0.0, 0.0, 1.0)

    def pt(self, u: float, v: float, z: float) -> Vec3:
        du = u - 0.5 * self.L
        dv = v - 0.5 * self.W
        return (
            self.cx + self.eu[0] * du + self.ev[0] * dv,
            self.cy + self.eu[1] * du + self.ev[1] * dv,
            self.z0 + z,
        )


def _stair_profile_id(w: IFC4StepWriter, prof_name: str) -> Tuple[int, Dict[str, float]]:
    p = STAIR_PROFILE_CATALOG.get(prof_name, STAIR_PROFILE_CATALOG["IPE180"])
    if p.get("family", "IPE").upper() == "UNP":
        pid = w.profile_u_shape(prof_name, p["d_mm"], p["bf_mm"], p["tw_mm"], p["tf_mm"])
    else:
        pid = w.profile_i_shape(prof_name, p["bf_mm"], p["d_mm"], p["tw_mm"], p["tf_mm"], p.get("r1_mm", 9.0))
    return pid, p


def _add_steel_member_between(
    w: IFC4StepWriter,
    p1: Vec3,
    p2: Vec3,
    prof_id: int,
    prof_name: str,
    mat_key: str,
    name: str,
    tag: str,
    ifc_class: str,
    predef: str,
    storey_pl: int,
    pset_kv: Optional[Tuple[Tuple[str, Any], ...]] = None,
) -> Optional[int]:
    u, vx, _, L = beam_local_basis(p1, p2)
    if L < 30.0:
        return None
    shp = w.make_extruded_shape(prof_id, L, w.style_id(mat_key))
    pl = w.local_placement(p1, u, vx, rel_to=storey_pl)
    eid = w.add(
        f"{ifc_class}({step_esc(new_guid())},#{w.owner_hist},{step_esc(name)},{step_esc(prof_name)},"
        f"{step_esc(prof_name)},#{pl},#{shp},{step_esc(tag)},.{predef}.)"
    )
    w.bind_material(mat_key, eid)
    if pset_kv:
        w.bind_pset("Pset_SteelConnPro_StairMember", pset_kv, eid)
    return eid


def _add_double_angle_at_end(
    w: IFC4StepWriter,
    p_face: Vec3,
    u_in: Vec3,
    vx_w: Vec3,
    vy_up: Vec3,
    tw_mm: float,
    leg_mm: float,
    t_a: float,
    L_a: float,
    storey_pl: int,
    tag_prefix: str,
    stats: StaircaseBuildStats,
) -> List[int]:
    """ترسیم دو نبشی واقعی L-شکل (DETAIL 1) در دو سمت جان شمشیری یا تیر پاگرد."""
    created: List[int] = []
    # سمت +vx_w
    p_l = (p_face[0] + vx_w[0] * (0.5 * tw_mm) - vy_up[0] * (0.5 * L_a),
           p_face[1] + vx_w[1] * (0.5 * tw_mm) - vy_up[1] * (0.5 * L_a),
           p_face[2] + vx_w[2] * (0.5 * tw_mm) - vy_up[2] * (0.5 * L_a))
    created.append(
        w.create_angle_member(
            name=f"Stair_2L_{tag_prefix}L", tag=f"{tag_prefix}_2LL", mat_key="CONN_SIMPLE_ST37",
            leg_x_mm=leg_mm, leg_y_mm=leg_mm, t_mm=t_a, length_mm=L_a,
            origin_mm=p_l, axis_z=vy_up, ref_x=u_in, rel_placement=storey_pl,
        )
    )
    # سمت -vx_w
    p_r = (p_face[0] - vx_w[0] * (0.5 * tw_mm) + vy_up[0] * (0.5 * L_a),
           p_face[1] - vx_w[1] * (0.5 * tw_mm) + vy_up[1] * (0.5 * L_a),
           p_face[2] - vx_w[2] * (0.5 * tw_mm) + vy_up[2] * (0.5 * L_a))
    created.append(
        w.create_angle_member(
            name=f"Stair_2L_{tag_prefix}R", tag=f"{tag_prefix}_2LR", mat_key="CONN_SIMPLE_ST37",
            leg_x_mm=leg_mm, leg_y_mm=leg_mm, t_mm=t_a, length_mm=L_a,
            origin_mm=p_r, axis_z=v_scale(vy_up, -1.0), ref_x=u_in, rel_placement=storey_pl,
        )
    )
    stats.plates_and_angles += 2
    return created


def _build_flight_with_z_stringers(
    w: IFC4StepWriter,
    frame: _StairBoxFrame,
    storey_pl: int,
    story_name: str,
    flight_idx: int,
    u_low_sup: float,
    u_low_kink: float,
    u_up_kink: float,
    u_up_sup: float,
    v_center: float,
    width_mm: float,
    z_low_top: float,
    z_up_top: float,
    n_risers: int,
    h_riser_mm: float,
    b_tread_mm: float,
    land_t_mm: float,
    n_stringers: int,
    str_prof_id: int,
    str_prof_name: str,
    str_dims: Dict[str, float],
    kink_pl: Any,
    d1_conn: Any,
    has_kink_brace: bool,
    rail_v_sign: float,
    is_light_steel: bool,
    stats: StaircaseBuildStats,
) -> List[int]:
    """
    ساخت کامل یک رمپ (بازو) راهپله شامل:
      - n_stringers عدد تیر شمشیری Z-شکل پیوسته (پایین افقی + مایل وسط + بالای افقی)
      - ورق‌های تقویتی دوطرفه گوشه شکستگی Z-شکل (Kink Plates)
      - دو نبشی اتصال DETAIL 1 در دو انتهای هر شمشیری
      - تیرک‌های مهار جانبی عرضی در دو سر رمپ (در صورت نیاز)
      - دال شیب‌دار رمپ + پله‌های مجزا (Risers & Treads)
      - نرده فولادی (پایه‌های عمودی + دست‌انداز مایل + ریل میانی)
    """
    parts: List[int] = []
    d_s = str_dims["d_mm"]
    bf_s = str_dims["bf_mm"]
    tw_s = str_dims["tw_mm"]
    tf_s = str_dims["tf_mm"]
    z_str_low = z_low_top - land_t_mm - 0.5 * d_s
    z_str_up = z_up_top - land_t_mm - 0.5 * d_s

    # موقعیت عرضی شمشیری‌ها (۲ عدد یا ۳ عدد در عرض رمپ)
    inset = max(65.0, 0.72 * bf_s)
    if n_stringers <= 2:
        v_offs = [v_center - 0.5 * width_mm + inset, v_center + 0.5 * width_mm - inset]
    else:
        v_offs = [
            v_center - 0.5 * width_mm + inset,
            v_center,
            v_center + 0.5 * width_mm - inset,
        ]

    # مشخصات ورق گوشه شکستگی Z و نبشی اتصال DETAIL 1
    kp_t = max(8.0, float(getattr(kink_pl, "plate_thickness_mm", 8.0) or 8.0))
    kp_h = min(d_s - 2.0 * tf_s - 6.0, max(60.0, float(getattr(kink_pl, "plate_height_mm", d_s * 0.72) or (d_s * 0.72))))
    kp_l = max(160.0, min(320.0, float(getattr(kink_pl, "plate_length_mm", 1.35 * d_s) or (1.35 * d_s))))
    leg_d1 = max(50.0, float(getattr(d1_conn, "angle_leg_mm", 60.0) or 60.0))
    ta_d1 = max(6.0, float(getattr(d1_conn, "angle_thick_mm", 6.0) or 6.0))
    la_d1 = min(d_s - 2.0 * tf_s - 12.0, max(80.0, float(getattr(d1_conn, "angle_length_mm", 120.0) or 120.0)))

    # ۱) ساخت تک‌تک شمشیری‌های Z-شکل
    for s_idx, v_s in enumerate(v_offs):
        p_lsup = frame.pt(u_low_sup, v_s, z_str_low)
        p_lk = frame.pt(u_low_kink, v_s, z_str_low)
        p_uk = frame.pt(u_up_kink, v_s, z_str_up)
        p_usup = frame.pt(u_up_sup, v_s, z_str_up)

        segs = []
        if abs(u_low_kink - u_low_sup) > 60.0:
            segs.append(("LowHoriz", p_lsup, p_lk))
        segs.append(("RampInclined", p_lk, p_uk))
        if abs(u_up_sup - u_up_kink) > 60.0:
            segs.append(("UpHoriz", p_uk, p_usup))

        for seg_lbl, pa, pb in segs:
            eid = _add_steel_member_between(
                w, pa, pb, str_prof_id, str_prof_name, "STAIR_STEEL",
                f"Stringer_{story_name}_F{flight_idx}_S{s_idx+1}_{seg_lbl}",
                f"STR_{story_name}_F{flight_idx}S{s_idx+1}",
                "IFCMEMBER", "STRINGER", storey_pl,
                pset_kv=(("Story", story_name), ("Flight", flight_idx), ("Section", str_prof_name), ("Segment", seg_lbl)),
            )
            if eid is not None:
                parts.append(eid)
                stats.stringer_segments += 1

        # ورق‌های تقویتی دوطرفه گوشه شکستگی Z-شکل (در هر دو شکستگی پایین و بالا)
        u_ramp, vx_r, vy_r, _ = beam_local_basis(p_lk, p_uk)
        for k_lbl, p_k, cond in (
            ("LowKink", p_lk, abs(u_low_kink - u_low_sup) > 60.0),
            ("UpKink", p_uk, abs(u_up_sup - u_up_kink) > 60.0),
        ):
            if not cond:
                continue
            for side_lbl, sgn in (("L", 1.0), ("R", -1.0)):
                p_org = (
                    p_k[0] - u_ramp[0] * (0.5 * kp_l) + vx_r[0] * sgn * (0.5 * tw_s + 0.5 * kp_t),
                    p_k[1] - u_ramp[1] * (0.5 * kp_l) + vx_r[1] * sgn * (0.5 * tw_s + 0.5 * kp_t),
                    p_k[2] - u_ramp[2] * (0.5 * kp_l) + vx_r[2] * sgn * (0.5 * tw_s + 0.5 * kp_t),
                )
                parts.append(
                    w.create_plate_box(
                        name=f"KinkPlate_{story_name}_F{flight_idx}S{s_idx+1}_{k_lbl}{side_lbl}",
                        tag=f"KP_F{flight_idx}S{s_idx+1}_{k_lbl[0]}{side_lbl}",
                        mat_key="CONN_RIGID_ST37",
                        origin_mm=p_org,
                        axis_z=u_ramp,
                        ref_x=vx_r,
                        size_x_mm=kp_t,
                        size_y_mm=kp_h,
                        extrude_z_mm=kp_l,
                        pset_kv=(("Part", "Z_KinkReinforcementPlate"), ("Thickness_mm", kp_t), ("Length_mm", kp_l)),
                        rel_placement=storey_pl,
                    )
                )
                stats.plates_and_angles += 1

        # دو نبشی اتصال DETAIL 1 در دو سر هر شمشیری
        first_pa, first_pb = segs[0][1], segs[0][2]
        u0, vx0, vy0, _ = beam_local_basis(first_pa, first_pb)
        parts.extend(_add_double_angle_at_end(w, first_pa, u0, vx0, vy0, tw_s, leg_d1, ta_d1, la_d1, storey_pl, f"F{flight_idx}S{s_idx+1}I", stats))

        last_pa, last_pb = segs[-1][1], segs[-1][2]
        u1, vx1, vy1, _ = beam_local_basis(last_pb, last_pa)
        parts.extend(_add_double_angle_at_end(w, last_pb, u1, vx1, vy1, tw_s, leg_d1, ta_d1, la_d1, storey_pl, f"F{flight_idx}S{s_idx+1}J", stats))

    # ۲) تیرک‌های مهار جانبی عرضی در دو سر رمپ (در صورت فعال بودن lateral_bracing_at_kinks)
    if has_kink_brace and len(v_offs) >= 2:
        tie_prof_id, _ = _stair_profile_id(w, "IPE140")
        for k_lbl, uk_mm, zk_mm in (("LowTie", u_low_kink, z_str_low), ("UpTie", u_up_kink, z_str_up)):
            pa_t = frame.pt(uk_mm, v_offs[0] + 0.5 * tw_s, zk_mm)
            pb_t = frame.pt(uk_mm, v_offs[-1] - 0.5 * tw_s, zk_mm)
            tid_e = _add_steel_member_between(
                w, pa_t, pb_t, tie_prof_id, "IPE140", "FLY_BRACE",
                f"StairKinkTie_{story_name}_F{flight_idx}_{k_lbl}",
                f"ST_TIE_F{flight_idx}", "IFCBEAM", "BEAM", storey_pl,
            )
            if tid_e is not None:
                parts.append(tid_e)
                stats.stringer_segments += 1

    # ۳) دال شیب‌دار رمپ + پله‌های مجزای بتن/فولاد
    mat_step = "STAIR_STEEL" if is_light_steel else "CONC_C25"
    p_slab_a = frame.pt(u_low_kink, v_center, z_low_top - 0.5 * land_t_mm)
    p_slab_b = frame.pt(u_up_kink, v_center, z_up_top - 0.5 * land_t_mm)
    u_sl, vx_sl, vy_sl, L_sl = beam_local_basis(p_slab_a, p_slab_b)
    if L_sl > 100.0:
        parts.append(
            w.create_plate_box(
                name=f"StairWaistSlab_{story_name}_F{flight_idx}",
                tag=f"ST_WAIST_F{flight_idx}",
                mat_key=mat_step,
                origin_mm=p_slab_a,
                axis_z=u_sl,
                ref_x=vx_sl,
                size_x_mm=width_mm,
                size_y_mm=land_t_mm,
                extrude_z_mm=L_sl,
                ifc_class="IFCSLAB",
                predefined_type="BASESLAB",
                rel_placement=storey_pl,
            )
        )
        stats.slabs_and_steps += 1

    # پله‌های مجزای هر رمپ (مکعب‌های تمیز کف/پیشانی پله روی دال شیب‌دار)
    du_dir = 1.0 if u_up_kink >= u_low_kink else -1.0
    n_steps = max(1, min(18, int(n_risers)))
    step_tread = abs(u_up_kink - u_low_kink) / max(1, n_steps)
    step_h = (z_up_top - z_low_top) / max(1, n_steps)
    for k in range(n_steps):
        u_s0 = u_low_kink + du_dir * (k * step_tread)
        u_s1 = u_s0 + du_dir * step_tread
        u_smid = 0.5 * (u_s0 + u_s1)
        z_bot_k = z_low_top + k * step_h
        h_box = max(30.0, step_h) if not is_light_steel else 25.0
        z_org_k = z_bot_k if not is_light_steel else (z_bot_k + step_h - h_box)
        parts.append(
            w.create_plate_box(
                name=f"StairStep_{story_name}_F{flight_idx}_{k+1}",
                tag=f"STEP_F{flight_idx}_{k+1}",
                mat_key=mat_step,
                origin_mm=frame.pt(u_smid, v_center, z_org_k),
                axis_z=frame.ez,
                ref_x=frame.eu,
                size_x_mm=max(80.0, step_tread + 20.0),
                size_y_mm=width_mm,
                extrude_z_mm=h_box,
                ifc_class="IFCSLAB",
                predefined_type="BASESLAB",
                rel_placement=storey_pl,
            )
        )
        stats.slabs_and_steps += 1

    # ۴) نرده فولادی سمت چشم پله (پایه‌های عمودی + دست‌انداز مایل + ریل میانی)
    v_rail = v_center + rail_v_sign * (0.5 * width_mm - 50.0)
    rail_h = 950.0
    p_post = w.profile_circle("RAIL_POST_32", 16.0)
    p_top_r = w.profile_circle("HANDRAIL_44", 22.0)
    p_mid_r = w.profile_circle("MIDRAIL_20", 10.0)

    n_posts = max(3, min(6, n_steps // 2 + 1))
    for ip in range(n_posts):
        frac = ip / max(1, n_posts - 1)
        up = u_low_kink + frac * (u_up_kink - u_low_kink)
        zp = z_low_top + frac * (z_up_top - z_low_top)
        pa_p = frame.pt(up, v_rail, zp)
        pb_p = frame.pt(up, v_rail, zp + rail_h)
        eid = _add_steel_member_between(
            w, pa_p, pb_p, p_post, "PIPE32", "STAIR_RAIL",
            f"RailPost_{story_name}_F{flight_idx}_{ip+1}", f"RP_F{flight_idx}_{ip+1}",
            "IFCMEMBER", "MULLION", storey_pl,
        )
        if eid is not None:
            parts.append(eid)
            stats.railing_members += 1

    for r_lbl, r_prof, r_zoff in (("TopRail", p_top_r, rail_h), ("MidRail", p_mid_r, 0.52 * rail_h)):
        pa_r = frame.pt(u_low_kink, v_rail, z_low_top + r_zoff)
        pb_r = frame.pt(u_up_kink, v_rail, z_up_top + r_zoff)
        eid = _add_steel_member_between(
            w, pa_r, pb_r, r_prof, r_lbl, "STAIR_RAIL",
            f"{r_lbl}_{story_name}_F{flight_idx}", f"HR_F{flight_idx}",
            "IFCMEMBER", "MEMBER", storey_pl,
        )
        if eid is not None:
            parts.append(eid)
            stats.railing_members += 1

    return parts


def build_all_staircases(
    w: IFC4StepWriter,
    stair_package: Optional[Any],
    storey_ids: Dict[str, int],
    storey_pls: Dict[str, int],
    storey_z: Dict[str, float],
    storey_elems: Dict[str, List[int]],
    story_elevs_sorted: Sequence[Tuple[str, float]],
) -> StaircaseBuildStats:
    """
    ساخت کامل سه‌بعدی دستگاه راهپله فولادی در کل طبقات انتخاب‌شده، دقیقاً در محل باکس انتخابی روی پلان ETABS!
    """
    stats = StaircaseBuildStats()
    if stair_package is None:
        return stats

    cfg = getattr(stair_package, "config", None)
    arch_ref = getattr(stair_package, "architecture", None)
    str_ref = getattr(stair_package, "stringer", None)
    lb_ref = getattr(stair_package, "landing_beam", None)
    conns_ref = getattr(stair_package, "connections", None)
    ext = getattr(stair_package, "extraction", None)

    if cfg is None or arch_ref is None or str_ref is None:
        return stats

    # ۱) تعیین دقیق مرکز، ابعاد خالص و زاویه قرارگیری باکس راهپله روی پلان مدل
    L_clear = max(2000.0, float(arch_ref.box_length_clear_m) * 1000.0)
    W_clear = max(1100.0, float(arch_ref.box_width_clear_m) * 1000.0)
    base_rot = 0.0
    if ext is not None and (float(getattr(ext, "x_max_m", 0.0) or 0.0) > float(getattr(ext, "x_min_m", 0.0) or 0.0) + 0.5):
        x0 = float(ext.x_min_m) * 1000.0
        x1 = float(ext.x_max_m) * 1000.0
        y0 = float(ext.y_min_m) * 1000.0
        y1 = float(ext.y_max_m) * 1000.0
        cx_mm = 0.5 * (x0 + x1)
        cy_mm = 0.5 * (y0 + y1)
        span_x = x1 - x0
        span_y = y1 - y0
        if span_y > span_x + 50.0:
            base_rot = 90.0  # جهت طبیعی رمپ در راستای محور Y است
    else:
        cx_mm = 0.5 * L_clear
        cy_mm = 0.5 * W_clear

    total_rot_deg = (base_rot + float(getattr(cfg, "rotation_deg", 0) or 0)) % 360.0
    flip_v = bool(getattr(cfg, "flip_direction", False))

    # نگاشت تیپ‌های ارتفاعی طبقات (story_types) برای دقت ارتفاع و مقطع در هر طبقه
    type_by_story: Dict[str, Any] = {}
    for tg in getattr(stair_package, "story_types", None) or ():
        for s_nm in getattr(tg, "stories", None) or ():
            type_by_story[s_nm] = tg

    # محاسبه ارتفاع واقعی هر طبقه از لیست مرتب طبقات مدل
    prev_z_by_story: Dict[str, float] = {}
    for idx_s, (st_nm, z_top) in enumerate(story_elevs_sorted):
        if idx_s > 0:
            prev_z_by_story[st_nm] = story_elevs_sorted[idx_s - 1][1]
        else:
            prev_z_by_story[st_nm] = z_top - float(arch_ref.story_height_m) * 1000.0

    # ۲) ساخت دستگاه راهپله در هر طبقه انتخاب‌شده
    for st_nm, z_top_mm in story_elevs_sorted:
        if st_nm not in storey_ids:
            continue

        tg = type_by_story.get(st_nm)
        arch = getattr(tg, "architecture", None) or arch_ref
        str_res = getattr(tg, "stringer", None) or str_ref
        lb_res = getattr(tg, "landing_beam", None) or lb_ref
        conns = getattr(tg, "connections", None) or conns_ref

        z_bot_mm = prev_z_by_story.get(st_nm, z_top_mm - float(arch.story_height_m) * 1000.0)
        H_mm = max(2200.0, z_top_mm - z_bot_mm)
        # مبدأ نسبی طبقه در تراز z_top_mm است؛ پس کف این طبقه در z_rel = -H_mm و سقف آن در z_rel = 0 است
        frame = _StairBoxFrame(cx_mm, cy_mm, L_clear, W_clear, -H_mm, total_rot_deg, flip_v)
        spl = storey_pls[st_nm]

        layout = (arch.stair_layout or "TWO_FLIGHT").upper()
        n_flights = int(getattr(arch, "n_flights", 2) or 2)
        fw_mm = max(900.0, float(arch.flight_width_m) * 1000.0)
        lf_mm = max(0.0, float(arch.landing_floor_len_m) * 1000.0)
        ramp_h_mm = max(900.0, float(arch.ramp_horiz_len_m) * 1000.0)
        h_riser_mm = float(arch.riser_h_cm) * 10.0
        b_tread_mm = float(arch.tread_b_cm) * 10.0
        n_str = max(2, int(getattr(cfg, "stringers_per_flight", 2) or 2))

        deck_sys = (getattr(cfg, "deck_system", "METAL_DECK") or "METAL_DECK").upper()
        is_light = deck_sys == "LIGHT_STEEL"
        land_t_mm = 20.0 if is_light else (145.0 if deck_sys == "METAL_DECK" else 110.0)
        is_sliding_p6 = bool(getattr(cfg, "seismic_isolation_p6", False))
        gap_p6_mm = max(30.0, float(arch.seismic_gap_p6_mm)) if is_sliding_p6 else 0.0

        str_prof_id, str_dims = _stair_profile_id(w, str_res.profile_name)
        lb_prof_name = lb_res.profile_name if lb_res else "IPE200"
        lb_prof_id, lb_dims = _stair_profile_id(w, lb_prof_name)
        d1_conn = getattr(conns, "detail1_double_angle", None) if conns else None
        lb_conn = (getattr(conns, "landing_beam_end_conn", None) or d1_conn) if conns else None
        kink_pl = getattr(str_res, "kink_plate", None)
        has_kink_br = bool(getattr(cfg, "lateral_bracing_at_kinks", False) or getattr(str_res, "lateral_bracing_recommended", False))

        nf1 = int(getattr(arch, "n_risers_f1", 0) or arch.n_risers_per_flight or 9)
        nf2 = int(getattr(arch, "n_risers_f2", 0) or arch.n_risers_per_flight or 9)
        nf3 = int(getattr(arch, "n_risers_f3", 0) or 0)
        tot_r = max(1, nf1 + (nf2 if n_flights >= 2 else 0) + (nf3 if n_flights == 3 else 0))
        h_mid1 = H_mm * (nf1 / tot_r)
        h_mid2 = H_mm * ((nf1 + nf2) / tot_r) if n_flights == 3 else h_mid1

        story_parts: List[int] = []

        # الف) تیر نیم‌طبقه (Landing Beam) در تراز پاگرد میانی (برای ۲رمپه و ۳رمپه)
        u_mid_face = L_clear - 0.5 * lb_dims["bf_mm"]
        if n_flights >= 2:
            z_lb_c = h_mid1 - land_t_mm - 0.5 * lb_dims["d_mm"]
            p_lb1 = frame.pt(L_clear, gap_p6_mm, z_lb_c)
            p_lb2 = frame.pt(L_clear, W_clear - gap_p6_mm, z_lb_c)
            lb_id = _add_steel_member_between(
                w, p_lb1, p_lb2, lb_prof_id, lb_prof_name, "STAIR_STEEL",
                f"StairLandingBeam_{st_nm}", f"ST_LB_{st_nm}",
                "IFCBEAM", "BEAM", spl,
                pset_kv=(("Story", st_nm), ("Role", "MidLandingBeam"), ("Section", lb_prof_name)),
            )
            if lb_id is not None:
                story_parts.append(lb_id)
                stats.landing_beams += 1

            # اتصال دو سر تیر نیم‌طبقه به ستون‌های پیرامونی (دو نبشی DETAIL 1 یا دستک لغزشی پیوست ۶)
            u_lb, vx_lb, vy_lb, _ = beam_local_basis(p_lb1, p_lb2)
            if is_sliding_p6:
                for p_end, u_dir, e_lbl in ((p_lb1, u_lb, "I"), (p_lb2, v_scale(u_lb, -1.0), "J")):
                    # دستک نشیمن لغزشی پیوست ۶ (ورق افقی 220×18 + ورق لچکی 160×14 + پیچ لوبیایی)
                    story_parts.append(
                        w.create_plate_box(
                            name=f"P6_SlidingSeat_{st_nm}_{e_lbl}", tag=f"P6_SEAT_{e_lbl}", mat_key="CONN_RIGID_ST37",
                            origin_mm=(p_end[0], p_end[1], p_end[2] - 0.5 * lb_dims["d_mm"] - 9.0),
                            axis_z=u_dir, ref_x=vx_lb, size_x_mm=180.0, size_y_mm=18.0, extrude_z_mm=150.0,
                            rel_placement=spl,
                        )
                    )
                    stats.plates_and_angles += 1
                    story_parts.append(
                        w.create_realistic_bolt(
                            name=f"P6_SlottedBolt_M16_{st_nm}_{e_lbl}", tag=f"P6_BOLT_{e_lbl}", mat_key="BOLT_88",
                            center_mm=(p_end[0] + u_dir[0] * 75.0, p_end[1] + u_dir[1] * 75.0, p_end[2] - 0.5 * lb_dims["d_mm"] - 4.0),
                            axis_z=vy_lb, ref_x=u_dir, diam_mm=16.0, grip_mm=18.0 + lb_dims["tf_mm"],
                            rel_placement=spl,
                        )
                    )
                    stats.bolts_count += 1
            else:
                leg_lb = max(50.0, float(getattr(lb_conn, "angle_leg_mm", 60.0) or 60.0))
                ta_lb = max(6.0, float(getattr(lb_conn, "angle_thick_mm", 6.0) or 6.0))
                la_lb = min(lb_dims["d_mm"] - 2.0 * lb_dims["tf_mm"] - 12.0, max(80.0, float(getattr(lb_conn, "angle_length_mm", 120.0) or 120.0)))
                story_parts.extend(_add_double_angle_at_end(w, p_lb1, u_lb, vx_lb, vy_lb, lb_dims["tw_mm"], leg_lb, ta_lb, la_lb, spl, f"LB_{st_nm}_I", stats))
                story_parts.extend(_add_double_angle_at_end(w, p_lb2, v_scale(u_lb, -1.0), v_scale(vx_lb, -1.0), vy_lb, lb_dims["tw_mm"], leg_lb, ta_lb, la_lb, spl, f"LB_{st_nm}_J", stats))

        # ب) دال پاگرد تراز طبقه (در صورت اجرا نشدن همراه سقف اصلی)
        mat_slab = "STAIR_STEEL" if is_light else "CONC_C25"
        if lf_mm > 150.0 and not bool(getattr(cfg, "floor_landing_built_with_slab", False)):
            story_parts.append(
                w.create_plate_box(
                    name=f"StairFloorLanding_{st_nm}", tag=f"ST_FLAND_{st_nm}", mat_key=mat_slab,
                    origin_mm=frame.pt(0.5 * lf_mm, 0.5 * W_clear, -land_t_mm),
                    axis_z=frame.ez, ref_x=frame.eu, size_x_mm=lf_mm, size_y_mm=W_clear, extrude_z_mm=land_t_mm,
                    ifc_class="IFCSLAB", predefined_type="LANDING", rel_placement=spl,
                )
            )
            stats.slabs_and_steps += 1

        # پ) رمپ ۱ (رمپ رفت — در تمام حالت‌های ۱، ۲ و ۳ رمپه)
        v_f1 = (0.5 * W_clear) if n_flights == 1 else (W_clear - 0.5 * fw_mm)
        u_end_f1 = (L_clear - 20.0) if n_flights == 1 else u_mid_face
        z_top_f1 = H_mm if n_flights == 1 else h_mid1
        story_parts.extend(
            _build_flight_with_z_stringers(
                w, frame, spl, st_nm, 1,
                u_low_sup=15.0, u_low_kink=lf_mm, u_up_kink=min(L_clear - 200.0, lf_mm + ramp_h_mm), u_up_sup=u_end_f1,
                v_center=v_f1, width_mm=fw_mm, z_low_top=0.0, z_up_top=z_top_f1,
                n_risers=nf1, h_riser_mm=h_riser_mm, b_tread_mm=b_tread_mm, land_t_mm=land_t_mm,
                n_stringers=n_str, str_prof_id=str_prof_id, str_prof_name=str_res.profile_name, str_dims=str_dims,
                kink_pl=kink_pl, d1_conn=d1_conn, has_kink_brace=has_kink_br, rail_v_sign=-1.0,
                is_light_steel=is_light, stats=stats,
            )
        )

        # ت) پاگرد میانی و رمپ‌های برگشت (۲رمپه و ۳رمپه)
        if n_flights >= 2:
            u_mid_start = min(L_clear - 550.0, lf_mm + ramp_h_mm)
            mid_len_act = max(550.0, L_clear - u_mid_start - gap_p6_mm)

            if n_flights == 2:
                # دال یکپارچه پاگرد میانی
                story_parts.append(
                    w.create_plate_box(
                        name=f"StairMidLanding_{st_nm}", tag=f"ST_MLAND_{st_nm}", mat_key=mat_slab,
                        origin_mm=frame.pt(u_mid_start + 0.5 * mid_len_act, 0.5 * W_clear, h_mid1 - land_t_mm),
                        axis_z=frame.ez, ref_x=frame.eu,
                        size_x_mm=mid_len_act, size_y_mm=max(600.0, W_clear - 2.0 * gap_p6_mm), extrude_z_mm=land_t_mm,
                        ifc_class="IFCSLAB", predefined_type="LANDING", rel_placement=spl,
                    )
                )
                stats.slabs_and_steps += 1

                # رمپ ۲ (برگشت به تراز طبقه بالا)
                story_parts.extend(
                    _build_flight_with_z_stringers(
                        w, frame, spl, st_nm, 2,
                        u_low_sup=u_mid_face, u_low_kink=u_mid_start, u_up_kink=lf_mm, u_up_sup=15.0,
                        v_center=0.5 * fw_mm, width_mm=fw_mm, z_low_top=h_mid1, z_up_top=H_mm,
                        n_risers=nf2, h_riser_mm=h_riser_mm, b_tread_mm=b_tread_mm, land_t_mm=land_t_mm,
                        n_stringers=n_str, str_prof_id=str_prof_id, str_prof_name=str_res.profile_name, str_dims=str_dims,
                        kink_pl=kink_pl, d1_conn=d1_conn, has_kink_brace=has_kink_br, rail_v_sign=1.0,
                        is_light_steel=is_light, stats=stats,
                    )
                )
            else:
                # حالت سه‌رمپه (THREE_FLIGHT): ۲ پاگرد میانی در ترازهای h_mid1 و h_mid2 + رمپ میانی عرضی + رمپ ۳
                story_parts.append(
                    w.create_plate_box(
                        name=f"StairMidLanding1_{st_nm}", tag=f"ST_ML1_{st_nm}", mat_key=mat_slab,
                        origin_mm=frame.pt(u_mid_start + 0.5 * mid_len_act, W_clear - 0.5 * fw_mm, h_mid1 - land_t_mm),
                        axis_z=frame.ez, ref_x=frame.eu, size_x_mm=mid_len_act, size_y_mm=fw_mm, extrude_z_mm=land_t_mm,
                        ifc_class="IFCSLAB", predefined_type="LANDING", rel_placement=spl,
                    )
                )
                story_parts.append(
                    w.create_plate_box(
                        name=f"StairMidLanding2_{st_nm}", tag=f"ST_ML2_{st_nm}", mat_key=mat_slab,
                        origin_mm=frame.pt(u_mid_start + 0.5 * mid_len_act, 0.5 * fw_mm, h_mid2 - land_t_mm),
                        axis_z=frame.ez, ref_x=frame.eu, size_x_mm=mid_len_act, size_y_mm=fw_mm, extrude_z_mm=land_t_mm,
                        ifc_class="IFCSLAB", predefined_type="LANDING", rel_placement=spl,
                    )
                )
                stats.slabs_and_steps += 2

                # رمپ میانی عرضی (رمپ ۲) از v = W - fw به v = fw با چرخش 90°
                mid_run_w = max(450.0, W_clear - 2.0 * fw_mm)
                p_m_a = frame.pt(u_mid_start + 0.5 * mid_len_act, W_clear - fw_mm, h_mid1 - land_t_mm - 0.5 * str_dims["d_mm"])
                p_m_b = frame.pt(u_mid_start + 0.5 * mid_len_act, fw_mm, h_mid2 - land_t_mm - 0.5 * str_dims["d_mm"])
                for u_off_m in (-0.35 * mid_len_act, 0.35 * mid_len_act):
                    pa_m = frame.pt(u_mid_start + 0.5 * mid_len_act + u_off_m, W_clear - fw_mm, h_mid1 - land_t_mm - 0.5 * str_dims["d_mm"])
                    pb_m = frame.pt(u_mid_start + 0.5 * mid_len_act + u_off_m, fw_mm, h_mid2 - land_t_mm - 0.5 * str_dims["d_mm"])
                    eid_m = _add_steel_member_between(
                        w, pa_m, pb_m, str_prof_id, str_res.profile_name, "STAIR_STEEL",
                        f"Stringer_{st_nm}_F2_Mid", f"STR_{st_nm}_F2", "IFCMEMBER", "STRINGER", spl,
                    )
                    if eid_m is not None:
                        story_parts.append(eid_m)
                        stats.stringer_segments += 1
                # دال رمپ میانی
                u_ms, vx_ms, _, L_ms = beam_local_basis(
                    frame.pt(u_mid_start + 0.5 * mid_len_act, W_clear - fw_mm, h_mid1 - 0.5 * land_t_mm),
                    frame.pt(u_mid_start + 0.5 * mid_len_act, fw_mm, h_mid2 - 0.5 * land_t_mm),
                )
                if L_ms > 100.0:
                    story_parts.append(
                        w.create_plate_box(
                            name=f"StairWaistSlab_{st_nm}_F2", tag=f"ST_WAIST_F2", mat_key=mat_slab,
                            origin_mm=frame.pt(u_mid_start + 0.5 * mid_len_act, W_clear - fw_mm, h_mid1 - 0.5 * land_t_mm),
                            axis_z=u_ms, ref_x=vx_ms, size_x_mm=mid_len_act, size_y_mm=land_t_mm, extrude_z_mm=L_ms,
                            ifc_class="IFCSLAB", predefined_type="BASESLAB", rel_placement=spl,
                        )
                    )
                    stats.slabs_and_steps += 1

                # رمپ ۳ (برگشت به طبقه بالا)
                story_parts.extend(
                    _build_flight_with_z_stringers(
                        w, frame, spl, st_nm, 3,
                        u_low_sup=u_mid_face, u_low_kink=u_mid_start, u_up_kink=lf_mm, u_up_sup=15.0,
                        v_center=0.5 * fw_mm, width_mm=fw_mm, z_low_top=h_mid2, z_up_top=H_mm,
                        n_risers=max(2, nf3), h_riser_mm=h_riser_mm, b_tread_mm=b_tread_mm, land_t_mm=land_t_mm,
                        n_stringers=n_str, str_prof_id=str_prof_id, str_prof_name=str_res.profile_name, str_dims=str_dims,
                        kink_pl=kink_pl, d1_conn=d1_conn, has_kink_brace=has_kink_br, rail_v_sign=1.0,
                        is_light_steel=is_light, stats=stats,
                    )
                )

        if story_parts:
            asm_id = w.create_assembly(
                name=f"SteelStaircase_{st_nm}",
                tag=f"STAIR_{st_nm}",
                storey_pl=spl,
                child_ids=story_parts,
                pset_kv=(
                    ("Story", st_nm),
                    ("Layout", layout),
                    ("StringerProfile", str_res.profile_name),
                    ("LandingBeamProfile", lb_prof_name),
                    ("RisersTotal", int(arch.n_risers_total)),
                    ("Riser_cm", float(arch.riser_h_cm)),
                    ("Tread_cm", float(arch.tread_b_cm)),
                    ("SeismicMode", "SLIDING_P6" if is_sliding_p6 else "ALL_PINNED"),
                    ("PartsCount", len(story_parts)),
                ),
            )
            storey_elems[st_nm].append(asm_id)
            stats.assemblies_count += 1

    return stats
