# -*- coding: utf-8 -*-
"""
bim/staircase_builder.py
پک ۳ — سازنده سه‌بعدی حرفه‌ای دستگاه‌های راهپله فولادی (چندپله‌ای / Multi-Staircase) در استاندارد BIM (IFC4):

  ۱. برش فارسی واقعی (Boolean Miter Cut — IfcOpeningElement) در هر دو گوشه شکستگی Z شمشیری:
     - امتداد دقیق دو قطعه افقی و مایل تا گوشه بیرونی + برش در صفحه نیم‌ساز زاویه (θ/2)
     - اتصال ۱۰۰٪ هم‌صفحه و کارگاهی بدون بیرون‌زدن بال در Tekla و Revit
  ۲. ورق تقویتی گوشه شکستگی Z به‌صورت چندضلعی ۶رأسی خمیده (Bent Dogleg KinkPlate):
     - دقیقاً محصور بین بال بالا و بال پایین (با حاشیه 4mm از بال‌ها)، صفر بیرون‌زدگی از بال
  ۳. پله‌های منشوری مثلثی واقعی (True Triangular Prism Steps) روی دال شیب‌دار:
     - بدون هیچ همپوشانی هندسی با دال شیب‌دار (حذف کامل Z-Fighting نقطه‌چین در Tekla)
  ۴. پشتیبانی کامل از چند دستگاه راهپله هم‌زمان (Multi-Staircase: STAIR-1, STAIR-2, ...):
     - هر پله با باکس پلان، جهت/چرخش، آرایش (۱/۲/۳ رمپه) و محدوده طبقات مستقل (story_start .. story_end)
     - ذخیره و بازیابی پایدار تمام دستگاه‌های پله در فایل Sidecar JSON نسخه 2.2 (سازگار با نسخه 2.1 قبلی)
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from design.staircase.models import STAIR_PROFILE_CATALOG, StairBoxExtraction
from bim.geometry_engine import Vec3, beam_local_basis, v_add, v_scale
from bim.step_writer import IFC4StepWriter, new_guid, step_esc


@dataclass
class StaircaseBuildStats:
    staircases_count: int = 0
    assemblies_count: int = 0
    stringer_segments: int = 0
    miter_cuts: int = 0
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
# ذخیره و بازیابی پایدار چند دستگاه راهپله (Sidecar JSON v2.2 — سازگار با v2.1)
# ==============================================================================
def save_stair_layout_sidecar(
    sidecar_path: str | Path,
    extraction: Optional[StairBoxExtraction] = None,
    config_dict: Optional[Dict[str, Any]] = None,
    staircases_list: Optional[List[Dict[str, Any]]] = None,
    active_stair_id: str = "STAIR-1",
) -> Path:
    """ذخیره یک یا چند دستگاه راهپله (مختصات باکس پلان + تنظیمات + محدوده طبقات) در JSON کنار پروژه."""
    p = Path(sidecar_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    if staircases_list is not None:
        payload = {
            "version": "2.2",
            "active_stair_id": active_stair_id or "STAIR-1",
            "staircases": staircases_list,
        }
    else:
        payload = {
            "version": "2.2",
            "active_stair_id": active_stair_id or "STAIR-1",
            "staircases": [
                {
                    "stair_id": active_stair_id or "STAIR-1",
                    "title": "راهپله اصلی ۱",
                    "story_start": "ALL",
                    "story_end": "ALL",
                    "extraction": extraction.to_dict() if extraction is not None else None,
                    "config": config_dict or {},
                }
            ],
        }
    p.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return p


def load_stair_layout_sidecar(sidecar_path: str | Path) -> Optional[Dict[str, Any]]:
    """بازیابی فایل Sidecar (تبدیل خودکار فرمت تک‌پله‌ای v2.1 به لیست چندپله‌ای v2.2)."""
    p = Path(sidecar_path)
    if not p.exists():
        return None
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return None
        if "staircases" in raw and isinstance(raw["staircases"], list):
            return raw
        # تبدیل خودکار نسخه قدیمی 2.1
        return {
            "version": "2.2",
            "active_stair_id": "STAIR-1",
            "staircases": [
                {
                    "stair_id": "STAIR-1",
                    "title": "راهپله اصلی ۱",
                    "story_start": "ALL",
                    "story_end": "ALL",
                    "extraction": raw.get("extraction"),
                    "config": raw.get("config") or {},
                }
            ],
        }
    except Exception:
        return None


# ==============================================================================
# دستگاه مختصات محلی باکس پله (چرخش، آینه‌سازی و تبدیل به مختصات جهانی طبقه)
# ==============================================================================
class _StairBoxFrame:
    """تبدیل نقطه محلی (u ∈ [0..L], v ∈ [0..W], z_up) به مختصات نسبی طبقه (X, Y, Z_rel)."""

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
) -> Optional[Tuple[int, int, float]]:
    """ساخت عضو فولادی خطی و بازگرداندن (elem_id, placement_id, length_mm) برای اعمال برش‌های Boolean فارسی."""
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
    return eid, pl, L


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
    p_l = (
        p_face[0] + vx_w[0] * (0.5 * tw_mm) - vy_up[0] * (0.5 * L_a),
        p_face[1] + vx_w[1] * (0.5 * tw_mm) - vy_up[1] * (0.5 * L_a),
        p_face[2] + vx_w[2] * (0.5 * tw_mm) - vy_up[2] * (0.5 * L_a),
    )
    created.append(
        w.create_angle_member(
            name=f"Stair_2L_{tag_prefix}L", tag=f"{tag_prefix}_2LL", mat_key="CONN_SIMPLE_ST37",
            leg_x_mm=leg_mm, leg_y_mm=leg_mm, t_mm=t_a, length_mm=L_a,
            origin_mm=p_l, axis_z=vy_up, ref_x=u_in, rel_placement=storey_pl,
        )
    )
    p_r = (
        p_face[0] - vx_w[0] * (0.5 * tw_mm) + vy_up[0] * (0.5 * L_a),
        p_face[1] - vx_w[1] * (0.5 * tw_mm) + vy_up[1] * (0.5 * L_a),
        p_face[2] - vx_w[2] * (0.5 * tw_mm) + vy_up[2] * (0.5 * L_a),
    )
    created.append(
        w.create_angle_member(
            name=f"Stair_2L_{tag_prefix}R", tag=f"{tag_prefix}_2LR", mat_key="CONN_SIMPLE_ST37",
            leg_x_mm=leg_mm, leg_y_mm=leg_mm, t_mm=t_a, length_mm=L_a,
            origin_mm=p_r, axis_z=v_scale(vy_up, -1.0), ref_x=u_in, rel_placement=storey_pl,
        )
    )
    stats.plates_and_angles += 2
    return created


def _bent_kink_plate_pts_2d(
    is_low_kink: bool,
    theta_rad: float,
    h_half_mm: float,
    arm_len_mm: float,
) -> List[Tuple[float, float]]:
    """
    پروفیل ۶رأسی خمیده واقعی ورق تقویتی گوشه شکستگی Z-شکل در صفحه قائم (x = امتداد افقی رمپ، y = ارتفاع قائم):
      - کاملاً محصور در ارتفاع آزاد جان [-h_half .. +h_half] در هر دو شاخه افقی و مایل (صفر بیرون‌زدگی از بال!).
    """
    c_th = math.cos(theta_rad)
    s_th = math.sin(theta_rad)
    t_half = math.tan(0.5 * theta_rad)
    dx_m = h_half_mm * t_half
    arm = max(arm_len_mm, dx_m + 35.0)

    if is_low_kink:
        # شاخه افقی در جهت -X، شاخه مایل رو به بالا در جهت +(c_th, s_th)
        return [
            (-arm, -h_half_mm),
            (dx_m, -h_half_mm),
            (arm * c_th + h_half_mm * s_th, arm * s_th - h_half_mm * c_th),
            (arm * c_th - h_half_mm * s_th, arm * s_th + h_half_mm * c_th),
            (-dx_m, h_half_mm),
            (-arm, h_half_mm),
        ]
    else:
        # شاخه مایل از سمت -(c_th, s_th) وارد شده و در جهت +X افقی می‌شود
        return [
            (-arm * c_th + h_half_mm * s_th, -arm * s_th - h_half_mm * c_th),
            (dx_m, -h_half_mm),
            (arm, -h_half_mm),
            (arm, h_half_mm),
            (-dx_m, h_half_mm),
            (-arm * c_th - h_half_mm * s_th, -arm * s_th + h_half_mm * c_th),
        ]


def _build_flight_with_z_stringers(
    w: IFC4StepWriter,
    frame: _StairBoxFrame,
    storey_pl: int,
    stair_id: str,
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
    ساخت کامل و تمیز یک رمپ راهپله با برش‌های فارسی واقعی (Miter Cut)، ورق گوشه خمیده (Dogleg KinkPlate)،
    دال شیب‌دار و پله‌های منشوری مثلثی بدون همپوشانی (صفر Z-Fighting) و نرده فولادی.
    """
    parts: List[int] = []
    d_s = str_dims["d_mm"]
    bf_s = str_dims["bf_mm"]
    tw_s = str_dims["tw_mm"]
    tf_s = str_dims["tf_mm"]

    # تراز مرکز شمشیری زیر دال پاگرد (با لحاظ ضخامت عمودی دال روی رمپ برای هم‌ترازی تمیز)
    du_ramp = u_up_kink - u_low_kink
    du_dir = 1.0 if du_ramp >= 0.0 else -1.0
    dz_ramp = max(100.0, z_up_top - z_low_top)
    theta_rad = math.atan2(dz_ramp, max(100.0, abs(du_ramp)))
    tan_half = math.tan(0.5 * theta_rad)
    miter_ext = 0.5 * d_s * tan_half + 10.0  # اضافه امتداد پیش از برش فارسی تا گوشه بیرونی کامل شود

    z_str_low = z_low_top - land_t_mm - 0.5 * d_s
    z_str_up = z_up_top - land_t_mm - 0.5 * d_s

    inset = max(65.0, 0.72 * bf_s)
    if n_stringers <= 2:
        v_offs = [v_center - 0.5 * width_mm + inset, v_center + 0.5 * width_mm - inset]
    else:
        v_offs = [v_center - 0.5 * width_mm + inset, v_center, v_center + 0.5 * width_mm - inset]

    kp_t = max(8.0, float(getattr(kink_pl, "plate_thickness_mm", 8.0) or 8.0))
    kp_h_half = max(30.0, 0.5 * d_s - tf_s - 4.0)
    kp_arm = max(85.0, min(155.0, 0.55 * float(getattr(kink_pl, "plate_length_mm", 1.3 * d_s) or (1.3 * d_s))))
    leg_d1 = max(50.0, float(getattr(d1_conn, "angle_leg_mm", 60.0) or 60.0))
    ta_d1 = max(6.0, float(getattr(d1_conn, "angle_thick_mm", 6.0) or 6.0))
    la_d1 = min(d_s - 2.0 * tf_s - 12.0, max(80.0, float(getattr(d1_conn, "angle_length_mm", 120.0) or 120.0)))

    has_low_h = abs(u_low_kink - u_low_sup) > 65.0
    has_up_h = abs(u_up_sup - u_up_kink) > 65.0

    # جهت افقی رمپ (eu_fl) و نرمال عرضی آن (n_web = ez × eu_fl) برای ورق‌های گوشه خمیده
    eu_fl = v_scale(frame.eu, du_dir)
    n_web = (-eu_fl[1], eu_fl[0], 0.0)  # راست‌دست: n_web × eu_fl = -ez? چک: (-sy, sx, 0)×(sx, sy, 0) = (0,0,-1) => برعکس!
    # راست‌دست واقعی برای صفحه (X_local = eu_fl, Y_local = ez): axis_z = eu_fl × ez = (eu_fl[1], -eu_fl[0], 0.0)!
    n_web_rh: Vec3 = (eu_fl[1], -eu_fl[0], 0.0)

    pts_kp_low = _bent_kink_plate_pts_2d(True, theta_rad, kp_h_half, kp_arm)
    pts_kp_up = _bent_kink_plate_pts_2d(False, theta_rad, kp_h_half, kp_arm)

    # ۱) ساخت تک‌تک شمشیری‌های Z-شکل با برش‌های فارسی دقیق (Boolean Miter Cut)
    for s_idx, v_s in enumerate(v_offs):
        p_lsup = frame.pt(u_low_sup, v_s, z_str_low)
        p_lk = frame.pt(u_low_kink, v_s, z_str_low)
        p_uk = frame.pt(u_up_kink, v_s, z_str_up)
        p_usup = frame.pt(u_up_sup, v_s, z_str_up)

        u_ramp, vx_r, vy_r, L_ramp_cc = beam_local_basis(p_lk, p_uk)

        # الف) قطعه افقی پایین (با امتداد +miter_ext و برش فارسی در انتهای LowKink)
        if has_low_h:
            p_lk_ext = v_add(p_lk, v_scale(eu_fl, miter_ext))
            m_low = _add_steel_member_between(
                w, p_lsup, p_lk_ext, str_prof_id, str_prof_name, "STAIR_STEEL",
                f"Stringer_{stair_id}_{story_name}_F{flight_idx}S{s_idx+1}_LowHoriz",
                f"{stair_id}_F{flight_idx}S{s_idx+1}L", "IFCMEMBER", "STRINGER", storey_pl,
                pset_kv=(("StairID", stair_id), ("Story", story_name), ("Flight", flight_idx), ("Section", str_prof_name), ("Segment", "LowHoriz")),
            )
            if m_low is not None:
                eid_l, pl_l, len_l = m_low
                parts.append(eid_l)
                stats.stringer_segments += 1
                # برش فارسی انتهایی در z_k = len_l - miter_ext با شیب -tan(θ/2) (کوتاه‌تر در بالا، بلندتر در پایین)
                w.add_member_miter_cut(eid_l, pl_l, False, len_l, len_l - miter_ext, d_s, bf_s, -tan_half)
                stats.miter_cuts += 1

        # ب) قطعه مایل شیب‌دار وسط (با امتداد دو سر و برش فارسی در هر دو شکستگی)
        p_r_start = v_add(p_lk, v_scale(u_ramp, -miter_ext)) if has_low_h else p_lk
        p_r_end = v_add(p_uk, v_scale(u_ramp, miter_ext)) if has_up_h else p_uk
        m_ramp = _add_steel_member_between(
            w, p_r_start, p_r_end, str_prof_id, str_prof_name, "STAIR_STEEL",
            f"Stringer_{stair_id}_{story_name}_F{flight_idx}S{s_idx+1}_Ramp",
            f"{stair_id}_F{flight_idx}S{s_idx+1}R", "IFCMEMBER", "STRINGER", storey_pl,
            pset_kv=(("StairID", stair_id), ("Story", story_name), ("Flight", flight_idx), ("Section", str_prof_name), ("Segment", "RampInclined")),
        )
        if m_ramp is not None:
            eid_r, pl_r, len_r = m_ramp
            parts.append(eid_r)
            stats.stringer_segments += 1
            if has_low_h:
                w.add_member_miter_cut(eid_r, pl_r, True, len_r, miter_ext, d_s, bf_s, +tan_half)
                stats.miter_cuts += 1
            if has_up_h:
                w.add_member_miter_cut(eid_r, pl_r, False, len_r, len_r - miter_ext, d_s, bf_s, +tan_half)
                stats.miter_cuts += 1

        # پ) قطعه افقی بالا (با امتداد -miter_ext و برش فارسی در ابتدای UpKink)
        if has_up_h:
            p_uk_ext = v_add(p_uk, v_scale(eu_fl, -miter_ext))
            m_up = _add_steel_member_between(
                w, p_uk_ext, p_usup, str_prof_id, str_prof_name, "STAIR_STEEL",
                f"Stringer_{stair_id}_{story_name}_F{flight_idx}S{s_idx+1}_UpHoriz",
                f"{stair_id}_F{flight_idx}S{s_idx+1}U", "IFCMEMBER", "STRINGER", storey_pl,
                pset_kv=(("StairID", stair_id), ("Story", story_name), ("Flight", flight_idx), ("Section", str_prof_name), ("Segment", "UpHoriz")),
            )
            if m_up is not None:
                eid_u, pl_u, len_u = m_up
                parts.append(eid_u)
                stats.stringer_segments += 1
                # برش فارسی ابتدایی در z_k = miter_ext با شیب -tan(θ/2) (بلندتر در بالا، کوتاه‌تر در پایین)
                w.add_member_miter_cut(eid_u, pl_u, True, len_u, miter_ext, d_s, bf_s, -tan_half)
                stats.miter_cuts += 1

        # ت) ورق‌های تقویتی دوطرفه خمیده (Bent Dogleg KinkPlates) — کاملاً داخل جان بدون بیرون‌زدگی از بال!
        for k_lbl, p_k, pts_kp, cond in (
            ("LowKink", p_lk, pts_kp_low, has_low_h),
            ("UpKink", p_uk, pts_kp_up, has_up_h),
        ):
            if not cond:
                continue
            for side_lbl, sgn in (("L", 1.0), ("R", -1.0)):
                off_n = (0.5 * tw_s) if sgn > 0 else -(0.5 * tw_s + kp_t)
                p_org = (
                    p_k[0] + n_web_rh[0] * off_n,
                    p_k[1] + n_web_rh[1] * off_n,
                    p_k[2],
                )
                parts.append(
                    w.create_plate_polygon(
                        name=f"KinkPlate_{stair_id}_{story_name}_F{flight_idx}S{s_idx+1}_{k_lbl}{side_lbl}",
                        tag=f"{stair_id}_KP_F{flight_idx}S{s_idx+1}_{k_lbl[0]}{side_lbl}",
                        mat_key="CONN_RIGID_ST37",
                        pts_2d=pts_kp,
                        thickness_mm=kp_t,
                        origin_mm=p_org,
                        axis_z=n_web_rh,
                        ref_x=eu_fl,
                        pset_kv=(("StairID", stair_id), ("Part", "BentDoglegKinkPlate"), ("Thickness_mm", kp_t), ("BendAngle_deg", round(math.degrees(theta_rad), 1))),
                        rel_placement=storey_pl,
                    )
                )
                stats.plates_and_angles += 1

        # ث) دو نبشی اتصال DETAIL 1 در دو انتهای واقعی شمشیری
        p_s0, p_s1 = (p_lsup, p_lk) if has_low_h else (p_lk, p_uk)
        u0, vx0, vy0, _ = beam_local_basis(p_s0, p_s1)
        parts.extend(_add_double_angle_at_end(w, p_s0, u0, vx0, vy0, tw_s, leg_d1, ta_d1, la_d1, storey_pl, f"{stair_id}_F{flight_idx}S{s_idx+1}I", stats))

        p_e0, p_e1 = (p_uk, p_usup) if has_up_h else (p_lk, p_uk)
        u1, vx1, vy1, _ = beam_local_basis(p_e1, p_e0)
        parts.extend(_add_double_angle_at_end(w, p_e1, u1, vx1, vy1, tw_s, leg_d1, ta_d1, la_d1, storey_pl, f"{stair_id}_F{flight_idx}S{s_idx+1}J", stats))

    # ۲) تیرک‌های مهار جانبی عرضی در دو سر رمپ (در صورت فعال بودن lateral_bracing_at_kinks)
    if has_kink_brace and len(v_offs) >= 2:
        tie_prof_id, _ = _stair_profile_id(w, "IPE140")
        for k_lbl, uk_mm, zk_mm in (("LowTie", u_low_kink, z_str_low), ("UpTie", u_up_kink, z_str_up)):
            pa_t = frame.pt(uk_mm, v_offs[0] + 0.5 * tw_s, zk_mm)
            pb_t = frame.pt(uk_mm, v_offs[-1] - 0.5 * tw_s, zk_mm)
            m_t = _add_steel_member_between(
                w, pa_t, pb_t, tie_prof_id, "IPE140", "FLY_BRACE",
                f"StairKinkTie_{stair_id}_{story_name}_F{flight_idx}_{k_lbl}",
                f"{stair_id}_TIE_F{flight_idx}", "IFCBEAM", "BEAM", storey_pl,
            )
            if m_t is not None:
                parts.append(m_t[0])
                stats.stringer_segments += 1

    # ۳) دال شیب‌دار رمپ (سطح بالایی دقیقاً روی خط شیب پله‌ها) + پله‌های منشوری مثلثی واقعی (صفر Z-Fighting!)
    mat_step = "STAIR_STEEL" if is_light_steel else "CONC_C25"
    waist_t = land_t_mm * math.cos(theta_rad)  # ضخامت عمود بر شیب دال رمپ
    p_sl_top_a = frame.pt(u_low_kink, v_center, z_low_top)
    p_sl_top_b = frame.pt(u_up_kink, v_center, z_up_top)
    u_sl, vx_sl, vy_sl, L_sl = beam_local_basis(p_sl_top_a, p_sl_top_b)
    if L_sl > 100.0:
        # انتقال مرکز دال به میزان 0.5*waist_t + 1.0mm به سمت پایین عمود بر شیب => سطح بالایی دقیقاً زیر پله‌ها!
        p_sl_mid = v_add(p_sl_top_a, v_scale(vy_sl, -(0.5 * waist_t + 1.0)))
        parts.append(
            w.create_plate_box(
                name=f"StairWaistSlab_{stair_id}_{story_name}_F{flight_idx}",
                tag=f"{stair_id}_WAIST_F{flight_idx}",
                mat_key=mat_step,
                origin_mm=p_sl_mid,
                axis_z=u_sl,
                ref_x=vx_sl,
                size_x_mm=width_mm,
                size_y_mm=waist_t,
                extrude_z_mm=L_sl,
                ifc_class="IFCSLAB",
                predefined_type="BASESLAB",
                rel_placement=storey_pl,
            )
        )
        stats.slabs_and_steps += 1

    # پله‌های مجزا به‌صورت منشور مثلثی واقعی (یا کف‌پله فلزی ۲۰mm در حالت LIGHT_STEEL) — صفر همپوشانی با دال!
    n_steps = max(1, min(20, int(n_risers)))
    step_tread = abs(du_ramp) / max(1, n_steps)
    step_h = dz_ramp / max(1, n_steps)
    if is_light_steel:
        for k in range(n_steps):
            u_smid = u_low_kink + du_dir * ((k + 0.5) * step_tread)
            z_top_k = z_low_top + (k + 1) * step_h
            parts.append(
                w.create_plate_box(
                    name=f"StairTread_{stair_id}_{story_name}_F{flight_idx}_{k+1}",
                    tag=f"{stair_id}_TRD_F{flight_idx}_{k+1}",
                    mat_key="STAIR_STEEL",
                    origin_mm=frame.pt(u_smid, v_center, z_top_k - 20.0),
                    axis_z=frame.ez,
                    ref_x=frame.eu,
                    size_x_mm=max(80.0, step_tread + 15.0),
                    size_y_mm=width_mm,
                    extrude_z_mm=20.0,
                    ifc_class="IFCSLAB",
                    predefined_type="BASESLAB",
                    rel_placement=storey_pl,
                )
            )
            stats.slabs_and_steps += 1
    else:
        # پروفیل مثلثی دقیق در صفحه (X = امتداد صعود eu_fl، Y = ارتفاع قائم ez)، اکستروژن عرضی along n_web_rh
        tri_pts = [(0.0, 0.0), (step_tread, step_h), (0.0, step_h)]
        tri_prof = w.profile_polygon(f"STEP_TRI_{int(round(step_tread))}x{int(round(step_h))}", tri_pts)
        tri_shp = w.make_extruded_shape(tri_prof, width_mm, w.style_id("CONC_C25"))
        for k in range(n_steps):
            u_s0 = u_low_kink + du_dir * (k * step_tread)
            z_s0 = z_low_top + k * step_h
            p_base = frame.pt(u_s0, v_center, z_s0)
            p_org = (
                p_base[0] - 0.5 * width_mm * n_web_rh[0],
                p_base[1] - 0.5 * width_mm * n_web_rh[1],
                p_base[2],
            )
            pl_s = w.local_placement(p_org, n_web_rh, eu_fl, rel_to=storey_pl)
            sid_s = w.add(
                f"IFCSLAB({step_esc(new_guid())},#{w.owner_hist},"
                f"{step_esc(f'StairStep_{stair_id}_{story_name}_F{flight_idx}_{k+1}')},$,'StairStepPrism',"
                f"#{pl_s},#{tri_shp},{step_esc(f'{stair_id}_STEP_F{flight_idx}_{k+1}')},.BASESLAB.)"
            )
            w.bind_material("CONC_C25", sid_s)
            parts.append(sid_s)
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
        up = u_low_kink + frac * du_ramp
        zp = z_low_top + frac * dz_ramp
        m_p = _add_steel_member_between(
            w, frame.pt(up, v_rail, zp), frame.pt(up, v_rail, zp + rail_h), p_post, "PIPE32", "STAIR_RAIL",
            f"RailPost_{stair_id}_{story_name}_F{flight_idx}_{ip+1}", f"{stair_id}_RP_F{flight_idx}_{ip+1}",
            "IFCMEMBER", "MULLION", storey_pl,
        )
        if m_p is not None:
            parts.append(m_p[0])
            stats.railing_members += 1

    for r_lbl, r_prof, r_zoff in (("TopRail", p_top_r, rail_h), ("MidRail", p_mid_r, 0.52 * rail_h)):
        m_r = _add_steel_member_between(
            w, frame.pt(u_low_kink, v_rail, z_low_top + r_zoff), frame.pt(u_up_kink, v_rail, z_up_top + r_zoff),
            r_prof, r_lbl, "STAIR_RAIL",
            f"{r_lbl}_{stair_id}_{story_name}_F{flight_idx}", f"{stair_id}_HR_F{flight_idx}",
            "IFCMEMBER", "MEMBER", storey_pl,
        )
        if m_r is not None:
            parts.append(m_r[0])
            stats.railing_members += 1

    return parts


def _build_one_staircase(
    w: IFC4StepWriter,
    stair_id: str,
    stair_package: Any,
    story_start: str,
    story_end: str,
    storey_ids: Dict[str, int],
    storey_pls: Dict[str, int],
    storey_z: Dict[str, float],
    storey_elems: Dict[str, List[int]],
    story_elevs_sorted: Sequence[Tuple[str, float]],
    stats: StaircaseBuildStats,
) -> None:
    """ساخت یک دستگاه راهپله کامل در محدوده طبقات مجاز آن (story_start .. story_end)."""
    cfg = getattr(stair_package, "config", None)
    arch_ref = getattr(stair_package, "architecture", None)
    str_ref = getattr(stair_package, "stringer", None)
    lb_ref = getattr(stair_package, "landing_beam", None)
    conns_ref = getattr(stair_package, "connections", None)
    ext = getattr(stair_package, "extraction", None)

    if cfg is None or arch_ref is None or str_ref is None:
        return

    # تعیین محدوده ترازهای مجاز برای این دستگاه پله (مثلاً پله پارکینگ تا همکف، یا پله برج ۱ از همکف تا بام)
    elev_by_name = {s: z for s, z in story_elevs_sorted}
    z_min_allow = elev_by_name.get(story_start, -1e12) if (story_start and story_start.upper() != "ALL") else -1e12
    z_max_allow = elev_by_name.get(story_end, 1e12) if (story_end and story_end.upper() != "ALL") else 1e12
    if z_min_allow > z_max_allow:
        z_min_allow, z_max_allow = z_max_allow, z_min_allow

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
        if (y1 - y0) > (x1 - x0) + 50.0:
            base_rot = 90.0
    else:
        cx_mm = 0.5 * L_clear
        cy_mm = 0.5 * W_clear

    total_rot_deg = (base_rot + float(getattr(cfg, "rotation_deg", 0) or 0)) % 360.0
    flip_v = bool(getattr(cfg, "flip_direction", False))

    type_by_story: Dict[str, Any] = {}
    for tg in getattr(stair_package, "story_types", None) or ():
        for s_nm in getattr(tg, "stories", None) or ():
            type_by_story[s_nm] = tg

    prev_z_by_story: Dict[str, float] = {}
    for idx_s, (st_nm, z_top) in enumerate(story_elevs_sorted):
        if idx_s > 0:
            prev_z_by_story[st_nm] = story_elevs_sorted[idx_s - 1][1]
        else:
            prev_z_by_story[st_nm] = z_top - float(arch_ref.story_height_m) * 1000.0

    built_any = False
    for st_nm, z_top_mm in story_elevs_sorted:
        if st_nm not in storey_ids:
            continue
        if z_top_mm < z_min_allow - 5.0 or z_top_mm > z_max_allow + 5.0:
            continue

        tg = type_by_story.get(st_nm)
        arch = getattr(tg, "architecture", None) or arch_ref
        str_res = getattr(tg, "stringer", None) or str_ref
        lb_res = getattr(tg, "landing_beam", None) or lb_ref
        conns = getattr(tg, "connections", None) or conns_ref

        z_bot_mm = prev_z_by_story.get(st_nm, z_top_mm - float(arch.story_height_m) * 1000.0)
        H_mm = max(2200.0, z_top_mm - z_bot_mm)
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

        # الف) تیر نیم‌طبقه (Landing Beam)
        u_mid_face = L_clear - 0.5 * lb_dims["bf_mm"]
        if n_flights >= 2:
            z_lb_c = h_mid1 - land_t_mm - 0.5 * lb_dims["d_mm"]
            p_lb1 = frame.pt(L_clear, gap_p6_mm, z_lb_c)
            p_lb2 = frame.pt(L_clear, W_clear - gap_p6_mm, z_lb_c)
            m_lb = _add_steel_member_between(
                w, p_lb1, p_lb2, lb_prof_id, lb_prof_name, "STAIR_STEEL",
                f"StairLandingBeam_{stair_id}_{st_nm}", f"{stair_id}_LB_{st_nm}",
                "IFCBEAM", "BEAM", spl,
                pset_kv=(("StairID", stair_id), ("Story", st_nm), ("Role", "MidLandingBeam"), ("Section", lb_prof_name)),
            )
            if m_lb is not None:
                story_parts.append(m_lb[0])
                stats.landing_beams += 1

            u_lb, vx_lb, vy_lb, _ = beam_local_basis(p_lb1, p_lb2)
            if is_sliding_p6:
                for p_end, u_dir, e_lbl in ((p_lb1, u_lb, "I"), (p_lb2, v_scale(u_lb, -1.0), "J")):
                    story_parts.append(
                        w.create_plate_box(
                            name=f"P6_SlidingSeat_{stair_id}_{st_nm}_{e_lbl}", tag=f"{stair_id}_P6S_{e_lbl}", mat_key="CONN_RIGID_ST37",
                            origin_mm=(p_end[0], p_end[1], p_end[2] - 0.5 * lb_dims["d_mm"] - 9.0),
                            axis_z=u_dir, ref_x=vx_lb, size_x_mm=180.0, size_y_mm=18.0, extrude_z_mm=150.0,
                            rel_placement=spl,
                        )
                    )
                    stats.plates_and_angles += 1
                    story_parts.append(
                        w.create_realistic_bolt(
                            name=f"P6_SlottedBolt_M16_{stair_id}_{st_nm}_{e_lbl}", tag=f"{stair_id}_P6B_{e_lbl}", mat_key="BOLT_88",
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
                story_parts.extend(_add_double_angle_at_end(w, p_lb1, u_lb, vx_lb, vy_lb, lb_dims["tw_mm"], leg_lb, ta_lb, la_lb, spl, f"{stair_id}_LB_{st_nm}_I", stats))
                story_parts.extend(_add_double_angle_at_end(w, p_lb2, v_scale(u_lb, -1.0), v_scale(vx_lb, -1.0), vy_lb, lb_dims["tw_mm"], leg_lb, ta_lb, la_lb, spl, f"{stair_id}_LB_{st_nm}_J", stats))

        # ب) دال پاگرد تراز طبقه
        mat_slab = "STAIR_STEEL" if is_light else "CONC_C25"
        if lf_mm > 150.0 and not bool(getattr(cfg, "floor_landing_built_with_slab", False)):
            story_parts.append(
                w.create_plate_box(
                    name=f"StairFloorLanding_{stair_id}_{st_nm}", tag=f"{stair_id}_FLAND_{st_nm}", mat_key=mat_slab,
                    origin_mm=frame.pt(0.5 * lf_mm, 0.5 * W_clear, -land_t_mm),
                    axis_z=frame.ez, ref_x=frame.eu, size_x_mm=lf_mm, size_y_mm=W_clear, extrude_z_mm=land_t_mm,
                    ifc_class="IFCSLAB", predefined_type="LANDING", rel_placement=spl,
                )
            )
            stats.slabs_and_steps += 1

        # پ) رمپ ۱ (رمپ رفت)
        v_f1 = (0.5 * W_clear) if n_flights == 1 else (W_clear - 0.5 * fw_mm)
        u_end_f1 = (L_clear - 20.0) if n_flights == 1 else u_mid_face
        z_top_f1 = H_mm if n_flights == 1 else h_mid1
        story_parts.extend(
            _build_flight_with_z_stringers(
                w, frame, spl, stair_id, st_nm, 1,
                u_low_sup=15.0, u_low_kink=lf_mm, u_up_kink=min(L_clear - 200.0, lf_mm + ramp_h_mm), u_up_sup=u_end_f1,
                v_center=v_f1, width_mm=fw_mm, z_low_top=0.0, z_up_top=z_top_f1,
                n_risers=nf1, h_riser_mm=h_riser_mm, b_tread_mm=b_tread_mm, land_t_mm=land_t_mm,
                n_stringers=n_str, str_prof_id=str_prof_id, str_prof_name=str_res.profile_name, str_dims=str_dims,
                kink_pl=kink_pl, d1_conn=d1_conn, has_kink_brace=has_kink_br, rail_v_sign=-1.0,
                is_light_steel=is_light, stats=stats,
            )
        )

        # ت) پاگرد میانی و رمپ‌های برگشت
        if n_flights >= 2:
            u_mid_start = min(L_clear - 550.0, lf_mm + ramp_h_mm)
            mid_len_act = max(550.0, L_clear - u_mid_start - gap_p6_mm)

            if n_flights == 2:
                story_parts.append(
                    w.create_plate_box(
                        name=f"StairMidLanding_{stair_id}_{st_nm}", tag=f"{stair_id}_MLAND_{st_nm}", mat_key=mat_slab,
                        origin_mm=frame.pt(u_mid_start + 0.5 * mid_len_act, 0.5 * W_clear, h_mid1 - land_t_mm),
                        axis_z=frame.ez, ref_x=frame.eu,
                        size_x_mm=mid_len_act, size_y_mm=max(600.0, W_clear - 2.0 * gap_p6_mm), extrude_z_mm=land_t_mm,
                        ifc_class="IFCSLAB", predefined_type="LANDING", rel_placement=spl,
                    )
                )
                stats.slabs_and_steps += 1

                story_parts.extend(
                    _build_flight_with_z_stringers(
                        w, frame, spl, stair_id, st_nm, 2,
                        u_low_sup=u_mid_face, u_low_kink=u_mid_start, u_up_kink=lf_mm, u_up_sup=15.0,
                        v_center=0.5 * fw_mm, width_mm=fw_mm, z_low_top=h_mid1, z_up_top=H_mm,
                        n_risers=nf2, h_riser_mm=h_riser_mm, b_tread_mm=b_tread_mm, land_t_mm=land_t_mm,
                        n_stringers=n_str, str_prof_id=str_prof_id, str_prof_name=str_res.profile_name, str_dims=str_dims,
                        kink_pl=kink_pl, d1_conn=d1_conn, has_kink_brace=has_kink_br, rail_v_sign=1.0,
                        is_light_steel=is_light, stats=stats,
                    )
                )
            else:
                story_parts.append(
                    w.create_plate_box(
                        name=f"StairMidLanding1_{stair_id}_{st_nm}", tag=f"{stair_id}_ML1_{st_nm}", mat_key=mat_slab,
                        origin_mm=frame.pt(u_mid_start + 0.5 * mid_len_act, W_clear - 0.5 * fw_mm, h_mid1 - land_t_mm),
                        axis_z=frame.ez, ref_x=frame.eu, size_x_mm=mid_len_act, size_y_mm=fw_mm, extrude_z_mm=land_t_mm,
                        ifc_class="IFCSLAB", predefined_type="LANDING", rel_placement=spl,
                    )
                )
                story_parts.append(
                    w.create_plate_box(
                        name=f"StairMidLanding2_{stair_id}_{st_nm}", tag=f"{stair_id}_ML2_{st_nm}", mat_key=mat_slab,
                        origin_mm=frame.pt(u_mid_start + 0.5 * mid_len_act, 0.5 * fw_mm, h_mid2 - land_t_mm),
                        axis_z=frame.ez, ref_x=frame.eu, size_x_mm=mid_len_act, size_y_mm=fw_mm, extrude_z_mm=land_t_mm,
                        ifc_class="IFCSLAB", predefined_type="LANDING", rel_placement=spl,
                    )
                )
                stats.slabs_and_steps += 2

                for u_off_m in (-0.35 * mid_len_act, 0.35 * mid_len_act):
                    pa_m = frame.pt(u_mid_start + 0.5 * mid_len_act + u_off_m, W_clear - fw_mm, h_mid1 - land_t_mm - 0.5 * str_dims["d_mm"])
                    pb_m = frame.pt(u_mid_start + 0.5 * mid_len_act + u_off_m, fw_mm, h_mid2 - land_t_mm - 0.5 * str_dims["d_mm"])
                    m_mid = _add_steel_member_between(
                        w, pa_m, pb_m, str_prof_id, str_res.profile_name, "STAIR_STEEL",
                        f"Stringer_{stair_id}_{st_nm}_F2_Mid", f"{stair_id}_STR_F2", "IFCMEMBER", "STRINGER", spl,
                    )
                    if m_mid is not None:
                        story_parts.append(m_mid[0])
                        stats.stringer_segments += 1

                p_m_ta = frame.pt(u_mid_start + 0.5 * mid_len_act, W_clear - fw_mm, h_mid1)
                p_m_tb = frame.pt(u_mid_start + 0.5 * mid_len_act, fw_mm, h_mid2)
                u_ms, vx_ms, vy_ms, L_ms = beam_local_basis(p_m_ta, p_m_tb)
                if L_ms > 100.0:
                    story_parts.append(
                        w.create_plate_box(
                            name=f"StairWaistSlab_{stair_id}_{st_nm}_F2", tag=f"{stair_id}_WAIST_F2", mat_key=mat_slab,
                            origin_mm=v_add(p_m_ta, v_scale(vy_ms, -0.5 * land_t_mm)),
                            axis_z=u_ms, ref_x=vx_ms, size_x_mm=mid_len_act, size_y_mm=land_t_mm, extrude_z_mm=L_ms,
                            ifc_class="IFCSLAB", predefined_type="BASESLAB", rel_placement=spl,
                        )
                    )
                    stats.slabs_and_steps += 1

                story_parts.extend(
                    _build_flight_with_z_stringers(
                        w, frame, spl, stair_id, st_nm, 3,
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
                name=f"SteelStaircase_{stair_id}_{st_nm}",
                tag=f"{stair_id}_{st_nm}",
                storey_pl=spl,
                child_ids=story_parts,
                pset_kv=(
                    ("StairID", stair_id),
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
            built_any = True

    if built_any:
        stats.staircases_count += 1


def build_all_staircases(
    w: IFC4StepWriter,
    stair_package: Optional[Any],
    storey_ids: Dict[str, int],
    storey_pls: Dict[str, int],
    storey_z: Dict[str, float],
    storey_elems: Dict[str, List[int]],
    story_elevs_sorted: Sequence[Tuple[str, float]],
    stair_packages: Optional[Sequence[Any]] = None,
) -> StaircaseBuildStats:
    """
    ساخت کامل یک یا چند دستگاه راهپله فولادی در طبقات انتخاب‌شده:
      - اگر stair_packages (لیست چندپله‌ای: دیکشنری با کلیدهای stair_id, story_start, story_end, package) داده شود،
        همه دستگاه‌های پله را هم‌زمان در مختصات و محدوده طبقات خودشان می‌سازد.
      - در غیر این صورت از stair_package تکی (سازگار با کد قبلی) استفاده می‌کند.
    """
    stats = StaircaseBuildStats()
    entries: List[Tuple[str, Any, str, str]] = []

    if stair_packages:
        for idx, item in enumerate(stair_packages, 1):
            if isinstance(item, dict):
                pkg = item.get("package")
                if pkg is None:
                    continue
                entries.append((
                    str(item.get("stair_id") or f"STAIR-{idx}"),
                    pkg,
                    str(item.get("story_start") or "ALL"),
                    str(item.get("story_end") or "ALL"),
                ))
            else:
                entries.append((f"STAIR-{idx}", item, "ALL", "ALL"))
    elif stair_package is not None:
        entries.append(("STAIR-1", stair_package, "ALL", "ALL"))

    for sid, pkg, s_start, s_end in entries:
        _build_one_staircase(
            w, sid, pkg, s_start, s_end,
            storey_ids, storey_pls, storey_z, storey_elems, story_elevs_sorted, stats,
        )

    return stats
