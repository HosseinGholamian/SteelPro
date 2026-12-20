# -*- coding: utf-8 -*-
"""
bim/conn_simple.py
گام ۴ — سازنده سه‌بعدی دقیق تمام ۱۶ خانواده اتصال ساده (مفصلی) جوشی و پیچی در استاندارد IFC4:

  الف) اتصالات مفصلی جوشی (۵ خانواده اصلی + مورب):
      ۱. SIMPLE_2L        : دو نبشی واقعی L-شکل در دو سمت جان تیر (بدون تداخل با برش Cope)
      ۲. SIMPLE_1L        : نبشی تک واقعی L-شکل در یک سمت جان تیر
      ۳. SIMPLE_TEE / SIMPLE_SKEW_TEE : سپری واقعی T-شکل (½IPE یا ساخته‌شده) چسبیده به بر تکیه‌گاه
      ۴. SIMPLE_SEAT      : نبشی نشیمن واقعی L-شکل زیر بال پایین + نبشی مهار جانبی فوقانی L-شکل
      ۵. SIMPLE_STIFF_SEAT: ورق نشیمن افقی + ۱ تا ۳ لچکی ذوزنقه‌ای واقعی + نبشی مهار بالا + سخت‌کننده اتکایی جان تیر

  ب) اتصالات مفصلی پیچی (۱۰ خانواده کامل):
      ۶. BOLT_2L_ALL / BOLT_2L_WB : دو نبشی واقعی L-شکل + پیچ‌های شش‌گوش روی جان (A) و/یا تکیه‌گاه (B)
      ۷. BOLT_1L          : نبشی تک واقعی L-شکل + پیچ‌های شش‌گوش روی جان (A) و/یا تکیه‌گاه (B)
      ۸. BOLT_TEE         : سپری واقعی T-شکل + پیچ‌های شش‌گوش جان
      ۹. BOLT_SHEAR_TAB / BOLT_SKEW_TAB : ورق تکی برشی جان + ۱ یا ۲ ستون پیچ شش‌گوش
     ۱۰. BOLT_ENDPLATE    : ورق انتهایی برشی (End-Plate) + ۲ ستون پیچ شش‌گوش روی تکیه‌گاه
     ۱۱. BOLT_DBL_PLATE   : سخت‌کننده عمودی جان تیر اصلی + ۲ ورق اتصال دوبرشه + ۲ ستون پیچ شش‌گوش (F1..F4)
     ۱۲. BOLT_SEAT        : نبشی نشیمن L-شکل پیچی + پیچ‌های بال/ستون + نبشی مهار فوقانی L-شکل
     ۱۳. BOLT_STIFF_SEAT  : نشیمن سخت‌شده ذوزنقه‌ای + ورق جان پیچی کمکی (PLATE-3) + نبشی مهار فوقانی + پیچ‌ها

همه قطعات هر انتهای اتصال در یک IfcElementAssembly مستقل همراه با Pset کامل ذخیره می‌شوند.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

from bim.geometry_engine import BeamEndGeometry, ResolvedBeam3D, Vec3, v_scale
from bim.step_writer import IFC4StepWriter


@dataclass
class SimpleConnBuildStats:
    assemblies_count: int = 0
    plates_count: int = 0
    angles_count: int = 0
    tees_count: int = 0
    bolts_count: int = 0


def _bolt_mat_key(grade: str) -> str:
    g = str(grade or "10.9").upper()
    return "BOLT_88" if ("8.8" in g or "A325" in g) else "BOLT_109"


def _steel_mat_key(grade: str) -> str:
    return "CONN_SIMPLE_ST52" if "52" in str(grade or "").upper() else "CONN_SIMPLE_ST37"


def _end_basis(rb: ResolvedBeam3D, end_tag: str) -> Tuple[Vec3, Vec3, Vec3, BeamEndGeometry]:
    """
    بازگرداندن (u_in, vx_in, vy_up, end_geom) برای انتهای I یا J:
      - سه‌تایی (vx_in, vy_up, u_in) همواره راست‌دست است:
          u_in × vx_in = vy_up  |  vy_up × u_in = vx_in  |  vx_in × vy_up = u_in
    """
    if end_tag == "I":
        return rb.u_axis, rb.vx_width, rb.vy_up, rb.end_i
    return v_scale(rb.u_axis, -1.0), v_scale(rb.vx_width, -1.0), rb.vy_up, rb.end_j


def _web_vertical_center_and_max_h(rb: ResolvedBeam3D, eg: BeamEndGeometry) -> Tuple[float, float]:
    """
    محاسبه مرکز قائم امن (y_center) و حداکثر ارتفاع مجاز اتصال جان (با لحاظ برش Cope بالا/پایین)
    تا ورق، نبشی یا سپری هرگز با برش Cope یا بال‌های تیر تداخل نکند!
    """
    y_top = (0.5 * rb.d_mm - eg.cope_depth_mm - 6.0) if eg.is_coped_top else (0.5 * rb.d_mm - rb.tf_mm - 12.0)
    y_bot = (-0.5 * rb.d_mm + eg.cope_bot_depth_mm + 6.0) if eg.is_coped_bot else (-0.5 * rb.d_mm + rb.tf_mm + 12.0)
    if y_top <= y_bot + 40.0:
        return 0.0, max(60.0, rb.d_mm - 2.0 * rb.tf_mm - 10.0)
    return 0.5 * (y_top + y_bot), max(60.0, y_top - y_bot)


def _stiffener_trapezoid_2d(bs_mm: float, hs_mm: float) -> List[Tuple[float, float]]:
    """پروفیل ذوزنقه‌ای واقعی لچکی نشیمن سخت‌شده در صفحه (s_along ∈ [0..bs], y_down ∈ [0..hs])."""
    bs1 = round(max(40.0, 0.40 * bs_mm), 1)
    hs1 = round(max(40.0, 0.35 * hs_mm), 1)
    # (0,0) = زیر ورق نشیمن در بر ستون؛ +X = به سمت داخل تیر (bs)؛ +Y = به سمت پایین (hs)
    return [(0.0, 0.0), (bs_mm, 0.0), (bs_mm, hs1), (bs1, hs_mm), (0.0, hs_mm)]


def _build_top_clip_angle(
    w: IFC4StepWriter,
    rb: ResolvedBeam3D,
    end_tag: str,
    face_mm: float,
    u_in: Vec3,
    vx_in: Vec3,
    vy_up: Vec3,
    storey_pl: int,
    storey_z_mm: float,
    mat_s: str,
    tid: str,
    leg_mm: float,
    t_mm: float,
    width_mm: float,
    include_bolts: bool,
    bolt_mat: str,
    stats: SimpleConnBuildStats,
) -> List[int]:
    """ساخت نبشی مهار جانبی فوقانی واقعی L-شکل روی بال بالای تیر در اتصالات نشیمن."""
    parts: List[int] = []
    w_clip = max(60.0, min(rb.bf_mm * 0.90, width_mm))

    def _pt_rel(s_mm: float, x_w: float, y_up: float) -> Vec3:
        p = rb.point_from_end(end_tag, s_mm, x_w, y_up)
        return (p[0], p[1], p[2] - storey_z_mm)

    # ساق X در راستای u_in (روی بال بالا)، ساق Y در راستای +vy_up (روی بر ستون)
    # axis_z = -vx_in, ref_x = u_in => local_Y = (-vx_in) × u_in = +vy_up!
    parts.append(
        w.create_angle_member(
            name=f"TopClipAngle_L{int(leg_mm)}x{int(t_mm)}_{tid}",
            tag=f"{rb.beam.label}_{end_tag}_TOP_L",
            mat_key=mat_s,
            leg_x_mm=leg_mm,
            leg_y_mm=leg_mm,
            t_mm=t_mm,
            length_mm=w_clip,
            origin_mm=_pt_rel(face_mm, 0.5 * w_clip, 0.5 * rb.d_mm),
            axis_z=v_scale(vx_in, -1.0),
            ref_x=u_in,
            pset_kv=(("TypeID", tid), ("Part", "TopStabilityClipAngle"), ("Leg_mm", leg_mm), ("Thickness_mm", t_mm)),
            rel_placement=storey_pl,
        )
    )
    stats.angles_count += 1

    if include_bolts:
        # ۲ پیچ M16 روی بال بالا (اتصال به تیر) + ۲ پیچ M16 روی ساق قائم (سوراخ لوبیایی به ستون)
        g_top = min(w_clip - 40.0, max(45.0, 0.55 * w_clip))
        s_fl = face_mm + max(25.0, 0.58 * leg_mm)
        for s_lbl, sx in (("L", 0.5), ("R", -0.5)):
            parts.append(
                w.create_realistic_bolt(
                    name=f"TopClipBolt_M16_{tid}",
                    tag=f"{rb.beam.label}_{end_tag}_TCB_{s_lbl}",
                    mat_key=bolt_mat,
                    center_mm=_pt_rel(s_fl, sx * g_top, 0.5 * rb.d_mm + 0.5 * t_mm - 0.5 * rb.tf_mm),
                    axis_z=vy_up,
                    ref_x=u_in,
                    diam_mm=16.0,
                    grip_mm=t_mm + rb.tf_mm,
                    rel_placement=storey_pl,
                )
            )
            stats.bolts_count += 1
    return parts


def _build_double_or_single_angle(
    w: IFC4StepWriter,
    rb: ResolvedBeam3D,
    ct: str,
    dr: Any,
    tid: str,
    end_tag: str,
    storey_pl: int,
    storey_z_mm: float,
    include_bolts: bool,
    stats: SimpleConnBuildStats,
) -> List[int]:
    """ساخت نبشی دوبل (SIMPLE_2L / BOLT_2L_ALL / BOLT_2L_WB) و نبشی تک (SIMPLE_1L / BOLT_1L) با پروفیل واقعی L."""
    parts: List[int] = []
    u_in, vx_in, vy_up, eg = _end_basis(rb, end_tag)
    g = dr.geometry or {}
    mat_s = _steel_mat_key(getattr(dr, "steel_grade", "ST37"))
    mat_b = _bolt_mat_key(getattr(dr, "bolt_grade", "10.9"))

    y_c, h_max = _web_vertical_center_and_max_h(rb, eg)
    leg = max(50.0, float(g.get("leg_mm", 80.0) or 80.0))
    leg_sup = max(45.0, min(leg, eg.dist_to_support_end_mm - 6.0)) if (eg.support_kind == "BEAM" and eg.dist_to_support_end_mm < leg + 10.0) else leg
    t_a = max(6.0, float(g.get("t_a_mm", g.get("t_mm", 8.0)) or 8.0))
    L_a = min(h_max, max(80.0, float(g.get("L_mm", min(h_max, 0.68 * rb.d_mm)) or 180.0)))
    face_mm = eg.support_face_mm
    is_single = (ct in ("SIMPLE_1L", "BOLT_1L")) or (eg.support_kind == "BEAM" and eg.skew_angle_deg > 5.0)

    def _pt_rel(s_mm: float, x_w: float, y_up: float) -> Vec3:
        p = rb.point_from_end(end_tag, s_mm, x_w, y_up)
        return (p[0], p[1], p[2] - storey_z_mm)

    # سمت +vx_in (همیشه برای 2L و 1L)
    parts.append(
        w.create_angle_member(
            name=f"{ct}_AngleL_{tid}_{rb.beam.label}_{end_tag}",
            tag=f"{rb.beam.label}_{end_tag}_{tid}_AL",
            mat_key=mat_s,
            leg_x_mm=leg,
            leg_y_mm=leg_sup,
            t_mm=t_a,
            length_mm=L_a,
            origin_mm=_pt_rel(face_mm, 0.5 * rb.tw_mm, y_c - 0.5 * L_a),
            axis_z=vy_up,
            ref_x=u_in,
            pset_kv=(("ConnType", ct), ("TypeID", tid), ("Leg_mm", leg), ("t_mm", t_a), ("L_mm", L_a)),
            rel_placement=storey_pl,
        )
    )
    stats.angles_count += 1

    # سمت -vx_in (فقط برای 2L)
    if not is_single:
        parts.append(
            w.create_angle_member(
                name=f"{ct}_AngleR_{tid}_{rb.beam.label}_{end_tag}",
                tag=f"{rb.beam.label}_{end_tag}_{tid}_AR",
                mat_key=mat_s,
                leg_x_mm=leg,
                leg_y_mm=leg_sup,
                t_mm=t_a,
                length_mm=L_a,
                origin_mm=_pt_rel(face_mm, -0.5 * rb.tw_mm, y_c + 0.5 * L_a),
                axis_z=v_scale(vy_up, -1.0),
                ref_x=u_in,
                pset_kv=(("ConnType", ct), ("TypeID", tid), ("Leg_mm", leg), ("t_mm", t_a), ("L_mm", L_a)),
                rel_placement=storey_pl,
            )
        )
        stats.angles_count += 1

    # پیچ‌های سه‌بعدی واقعی (برای خانواده‌های BOLT_2L_ALL، BOLT_2L_WB و BOLT_1L)
    if include_bolts and ct.startswith("BOLT_"):
        variant = str(g.get("variant", "ALL_BOLTED")).upper()
        db = max(16.0, float(g.get("d_b_mm", 20.0) or 20.0))
        nr = min(8, max(2, int(g.get("n_rows", 3) or 3)))
        s_v = max(2.5 * db, float(g.get("s_mm", 65.0) or 65.0))
        le_v = max(25.0, float(g.get("le_v_mm", 35.0) or 35.0))
        span_y = min(L_a - 2.0 * le_v, (nr - 1) * s_v)
        step_y = span_y / max(1, nr - 1) if nr > 1 else 0.0

        # الف) پیچ‌های A (روی جان تیر)
        if variant != "WELD_WEB_BOLT_SUP":
            a_m = min(leg - 22.0, max(eg.gap_mm + 25.0, float(g.get("a_mm", 0.58 * leg) or (0.58 * leg))))
            grip_a = rb.tw_mm + (t_a if is_single else 2.0 * t_a)
            x_grip = (0.5 * t_a) if is_single else 0.0
            for ir in range(nr):
                yb = y_c + (ir - 0.5 * (nr - 1)) * step_y
                parts.append(
                    w.create_realistic_bolt(
                        name=f"{ct}_BoltA_M{int(db)}_{tid}",
                        tag=f"{rb.beam.label}_{end_tag}_BA{ir+1}",
                        mat_key=mat_b,
                        center_mm=_pt_rel(face_mm + a_m, x_grip, yb),
                        axis_z=vx_in,
                        ref_x=vy_up,
                        diam_mm=db,
                        grip_mm=grip_a,
                        rel_placement=storey_pl,
                    )
                )
                stats.bolts_count += 1

        # ب) پیچ‌های B (روی ساق متصل به تکیه‌گاه)
        if variant != "WELD_SUP_BOLT_WEB":
            t_sup = max(8.0, eg.support_tf_mm if eg.support_kind == "COLUMN" else eg.support_tw_mm)
            grip_b = t_a + t_sup
            x_b_off = 0.5 * rb.tw_mm + max(25.0, 0.58 * leg)
            sides_b = (1.0,) if is_single else (1.0, -1.0)
            for sgn_b in sides_b:
                for ir in range(nr):
                    yb = y_c + (ir - 0.5 * (nr - 1)) * step_y
                    parts.append(
                        w.create_realistic_bolt(
                            name=f"{ct}_BoltB_M{int(db)}_{tid}",
                            tag=f"{rb.beam.label}_{end_tag}_BB{ir+1}",
                            mat_key=mat_b,
                            center_mm=_pt_rel(face_mm + 0.5 * t_a - 0.5 * t_sup, sgn_b * x_b_off, yb),
                            axis_z=u_in,
                            ref_x=vx_in,
                            diam_mm=db,
                            grip_mm=grip_b,
                            rel_placement=storey_pl,
                        )
                    )
                    stats.bolts_count += 1
    return parts


def _build_tee_connection(
    w: IFC4StepWriter,
    rb: ResolvedBeam3D,
    ct: str,
    dr: Any,
    tid: str,
    end_tag: str,
    storey_pl: int,
    storey_z_mm: float,
    include_bolts: bool,
    stats: SimpleConnBuildStats,
) -> List[int]:
    """ساخت سپری واقعی T-شکل (SIMPLE_TEE / SIMPLE_SKEW_TEE / BOLT_TEE) + پیچ‌های جان در حالت پیچی."""
    parts: List[int] = []
    u_in, vx_in, vy_up, eg = _end_basis(rb, end_tag)
    g = dr.geometry or {}
    mat_s = _steel_mat_key(getattr(dr, "steel_grade", "ST37"))
    mat_b = _bolt_mat_key(getattr(dr, "bolt_grade", "10.9"))

    y_c, h_max = _web_vertical_center_and_max_h(rb, eg)
    bf_t = max(70.0, float(g.get("bf_mm", 91.0) or 91.0))
    tf_t = max(6.0, float(g.get("tf_mm", 8.0) or 8.0))
    ts_t = max(6.0, float(g.get("ts_mm", 8.0) or 8.0))
    stem_l = max(70.0, float(g.get("stem_len_mm", 100.0) or 100.0))
    L_t = min(h_max, max(80.0, float(g.get("L_mm", min(h_max, 0.68 * rb.d_mm)) or 180.0)))
    face_mm = eg.support_face_mm

    def _pt_rel(s_mm: float, x_w: float, y_up: float) -> Vec3:
        p = rb.point_from_end(end_tag, s_mm, x_w, y_up)
        return (p[0], p[1], p[2] - storey_z_mm)

    # profile_t_polygon: بال در x ∈ [-bf/2..bf/2], y ∈ [0..tf], جان در y ∈ [tf..stem_l]
    # با axis_z = +vy_up و ref_x = -vx_in => local_Y = vy_up × (-vx_in) = +u_in!
    if eg.support_kind == "BEAM" and eg.skew_angle_deg > 3.0 and (abs(eg.support_dir_xy[0]) + abs(eg.support_dir_xy[1]) > 0.1):
        sx_d, sy_d = eg.support_dir_xy
        n_cand = (-sy_d, sx_d, 0.0)
        if (n_cand[0] * u_in[0] + n_cand[1] * u_in[1]) < 0.0:
            n_sup = (sy_d, -sx_d, 0.0)
            t_sup = (-sx_d, -sy_d, 0.0)
        else:
            n_sup = n_cand
            t_sup = (sx_d, sy_d, 0.0)
        bf_use = min(bf_t, max(50.0, 2.0 * eg.dist_to_support_end_mm - 12.0)) if eg.dist_to_support_end_mm < bf_t else bf_t
        p_fl_org = _pt_rel(face_mm, 0.0, y_c)
        parts.append(
            w.create_plate_box(
                name=f"{ct}_SkewFlange_{tid}_{rb.beam.label}_{end_tag}",
                tag=f"{rb.beam.label}_{end_tag}_{tid}_TF",
                mat_key=mat_s,
                origin_mm=p_fl_org,
                axis_z=n_sup,
                ref_x=t_sup,
                size_x_mm=bf_use,
                size_y_mm=L_t,
                extrude_z_mm=tf_t,
                pset_kv=(("ConnType", ct), ("TypeID", tid), ("Skew_deg", eg.skew_angle_deg), ("Part", "SkewTeeFlange")),
                rel_placement=storey_pl,
            )
        )
        parts.append(
            w.create_plate_box(
                name=f"{ct}_SkewStem_{tid}_{rb.beam.label}_{end_tag}",
                tag=f"{rb.beam.label}_{end_tag}_{tid}_TS",
                mat_key=mat_s,
                origin_mm=_pt_rel(face_mm + tf_t, 0.5 * rb.tw_mm + 0.5 * ts_t, y_c),
                axis_z=u_in,
                ref_x=vx_in,
                size_x_mm=ts_t,
                size_y_mm=L_t,
                extrude_z_mm=max(45.0, stem_l - tf_t),
                pset_kv=(("ConnType", ct), ("TypeID", tid), ("Skew_deg", eg.skew_angle_deg), ("Part", "SkewTeeStem")),
                rel_placement=storey_pl,
            )
        )
        stats.plates_count += 2
    else:
        bf_use = min(bf_t, max(50.0, 2.0 * eg.dist_to_support_end_mm - 12.0)) if (eg.support_kind == "BEAM" and eg.dist_to_support_end_mm < bf_t) else bf_t
        parts.append(
            w.create_tee_member(
                name=f"{ct}_Tee_{tid}_{rb.beam.label}_{end_tag}",
                tag=f"{rb.beam.label}_{end_tag}_{tid}_T",
                mat_key=mat_s,
                flange_w_mm=bf_use,
                depth_mm=stem_l,
                web_t_mm=ts_t,
                flange_t_mm=tf_t,
                length_mm=L_t,
                origin_mm=_pt_rel(face_mm, 0.5 * rb.tw_mm + 0.5 * ts_t, y_c - 0.5 * L_t),
                axis_z=vy_up,
                ref_x=v_scale(vx_in, -1.0),
                pset_kv=(("ConnType", ct), ("TypeID", tid), ("bf_mm", bf_use), ("stem_mm", stem_l), ("L_mm", L_t)),
                rel_placement=storey_pl,
            )
        )
        stats.tees_count += 1

    if include_bolts and ct == "BOLT_TEE":
        db = max(16.0, float(g.get("d_b_mm", 20.0) or 20.0))
        nr = min(8, max(2, int(g.get("n_rows", 3) or 3)))
        s_v = max(2.5 * db, float(g.get("s_mm", 65.0) or 65.0))
        le_v = max(25.0, float(g.get("le_v_mm", 35.0) or 35.0))
        a_m = min(stem_l - 22.0, max(tf_t + 25.0, float(g.get("a_mm", 0.62 * stem_l) or (0.62 * stem_l))))
        grip_t = rb.tw_mm + ts_t
        span_y = min(L_t - 2.0 * le_v, (nr - 1) * s_v)
        step_y = span_y / max(1, nr - 1) if nr > 1 else 0.0
        for ir in range(nr):
            yb = y_c + (ir - 0.5 * (nr - 1)) * step_y
            parts.append(
                w.create_realistic_bolt(
                    name=f"BOLT_TEE_M{int(db)}_{tid}",
                    tag=f"{rb.beam.label}_{end_tag}_TB{ir+1}",
                    mat_key=mat_b,
                    center_mm=_pt_rel(face_mm + a_m, 0.5 * ts_t, yb),
                    axis_z=vx_in,
                    ref_x=vy_up,
                    diam_mm=db,
                    grip_mm=grip_t,
                    rel_placement=storey_pl,
                )
            )
            stats.bolts_count += 1
    return parts


def _build_shear_tab(
    w: IFC4StepWriter,
    rb: ResolvedBeam3D,
    ct: str,
    dr: Any,
    tid: str,
    end_tag: str,
    storey_pl: int,
    storey_z_mm: float,
    include_bolts: bool,
    stats: SimpleConnBuildStats,
) -> List[int]:
    """ساخت ورق تکی برشی جان (BOLT_SHEAR_TAB / BOLT_SKEW_TAB) + ۱ یا ۲ ستون پیچ شش‌گوش واقعی."""
    parts: List[int] = []
    u_in, vx_in, vy_up, eg = _end_basis(rb, end_tag)
    g = dr.geometry or {}
    mat_s = _steel_mat_key(getattr(dr, "steel_grade", "ST37"))
    mat_b = _bolt_mat_key(getattr(dr, "bolt_grade", "10.9"))

    y_c, h_max = _web_vertical_center_and_max_h(rb, eg)
    L_pl = min(h_max, max(80.0, float(g.get("L_mm", min(h_max, 0.68 * rb.d_mm)) or 180.0)))
    b_pl = max(70.0, float(g.get("b_pl_mm", 95.0) or 95.0))
    tp = max(6.0, float(g.get("tp_mm", 10.0) or 10.0))
    face_mm = eg.support_face_mm

    def _pt_rel(s_mm: float, x_w: float, y_up: float) -> Vec3:
        p = rb.point_from_end(end_tag, s_mm, x_w, y_up)
        return (p[0], p[1], p[2] - storey_z_mm)

    parts.append(
        w.create_plate_box(
            name=f"{ct}_PL_{tid}_{rb.beam.label}_{end_tag}",
            tag=f"{rb.beam.label}_{end_tag}_{tid}_ST",
            mat_key=mat_s,
            origin_mm=_pt_rel(face_mm, 0.5 * rb.tw_mm + 0.5 * tp, y_c),
            axis_z=u_in,
            ref_x=vx_in,
            size_x_mm=tp,
            size_y_mm=L_pl,
            extrude_z_mm=b_pl,
            pset_kv=(("ConnType", ct), ("TypeID", tid), ("L_mm", L_pl), ("b_mm", b_pl), ("tp_mm", tp)),
            rel_placement=storey_pl,
        )
    )
    stats.plates_count += 1

    if include_bolts:
        db = max(16.0, float(g.get("d_b_mm", 20.0) or 20.0))
        nr = min(8, max(2, int(g.get("n_rows", 3) or 3)))
        nc = min(2, max(1, int(g.get("n_cols", 1) or 1)))
        s_v = max(2.5 * db, float(g.get("s_mm", 65.0) or 65.0))
        s_h = max(2.5 * db, float(g.get("s_h_mm", 60.0) or 60.0))
        le_v = max(22.0, float(g.get("le_v_mm", 35.0) or 35.0))
        a_m = min(b_pl - 22.0, max(eg.gap_mm + 24.0, float(g.get("a_mm", 0.58 * b_pl) or (0.58 * b_pl))))
        grip_w = rb.tw_mm + tp
        span_y = min(L_pl - 2.0 * le_v, (nr - 1) * s_v)
        step_y = span_y / max(1, nr - 1) if nr > 1 else 0.0
        col_xs = [a_m] if nc == 1 else [max(eg.gap_mm + 22.0, a_m - 0.5 * s_h), min(b_pl - 22.0, a_m + 0.5 * s_h)]
        for ic, sx_pos in enumerate(col_xs):
            for ir in range(nr):
                yb = y_c + (ir - 0.5 * (nr - 1)) * step_y
                parts.append(
                    w.create_realistic_bolt(
                        name=f"{ct}_Bolt_M{int(db)}_{tid}",
                        tag=f"{rb.beam.label}_{end_tag}_SB{ic+1}_{ir+1}",
                        mat_key=mat_b,
                        center_mm=_pt_rel(face_mm + sx_pos, 0.5 * tp, yb),
                        axis_z=vx_in,
                        ref_x=vy_up,
                        diam_mm=db,
                        grip_mm=grip_w,
                        rel_placement=storey_pl,
                    )
                )
                stats.bolts_count += 1
    return parts


def _build_end_plate(
    w: IFC4StepWriter,
    rb: ResolvedBeam3D,
    dr: Any,
    tid: str,
    end_tag: str,
    storey_pl: int,
    storey_z_mm: float,
    include_bolts: bool,
    stats: SimpleConnBuildStats,
) -> List[int]:
    """ساخت ورق انتهایی برشی (BOLT_ENDPLATE) چسبیده به بر تکیه‌گاه + ۲ ستون پیچ شش‌گوش به تکیه‌گاه."""
    parts: List[int] = []
    u_in, vx_in, vy_up, eg = _end_basis(rb, end_tag)
    g = dr.geometry or {}
    mat_s = _steel_mat_key(getattr(dr, "steel_grade", "ST37"))
    mat_b = _bolt_mat_key(getattr(dr, "bolt_grade", "10.9"))

    y_c, h_max = _web_vertical_center_and_max_h(rb, eg)
    L_ep = min(h_max, max(90.0, float(g.get("L_mm", min(h_max, 0.68 * rb.d_mm)) or 200.0)))
    b_ep = max(110.0, float(g.get("b_ep_mm", max(140.0, rb.bf_mm * 0.85)) or 150.0))
    tp = max(8.0, float(g.get("tp_mm", 10.0) or 10.0))
    g_m = min(b_ep - 44.0, max(60.0, float(g.get("g_mm", 80.0) or 80.0)))
    face_mm = eg.support_face_mm

    def _pt_rel(s_mm: float, x_w: float, y_up: float) -> Vec3:
        p = rb.point_from_end(end_tag, s_mm, x_w, y_up)
        return (p[0], p[1], p[2] - storey_z_mm)

    parts.append(
        w.create_plate_box(
            name=f"BOLT_ENDPLATE_{tid}_{rb.beam.label}_{end_tag}",
            tag=f"{rb.beam.label}_{end_tag}_{tid}_EP",
            mat_key=mat_s,
            origin_mm=_pt_rel(face_mm, 0.0, y_c),
            axis_z=u_in,
            ref_x=vx_in,
            size_x_mm=b_ep,
            size_y_mm=L_ep,
            extrude_z_mm=tp,
            pset_kv=(("ConnType", "BOLT_ENDPLATE"), ("TypeID", tid), ("L_mm", L_ep), ("b_mm", b_ep), ("tp_mm", tp), ("g_mm", g_m)),
            rel_placement=storey_pl,
        )
    )
    stats.plates_count += 1

    if include_bolts:
        db = max(16.0, float(g.get("d_b_mm", 20.0) or 20.0))
        nr = min(8, max(2, int(g.get("n_rows", 3) or 3)))
        s_v = max(2.5 * db, float(g.get("s_mm", 65.0) or 65.0))
        le_v = max(25.0, float(g.get("le_v_mm", 35.0) or 35.0))
        t_sup = max(8.0, eg.support_tf_mm if eg.support_kind == "COLUMN" else eg.support_tw_mm)
        grip_ep = tp + t_sup
        span_y = min(L_ep - 2.0 * le_v, (nr - 1) * s_v)
        step_y = span_y / max(1, nr - 1) if nr > 1 else 0.0
        for s_lbl, sx in (("L", 0.5), ("R", -0.5)):
            for ir in range(nr):
                yb = y_c + (ir - 0.5 * (nr - 1)) * step_y
                parts.append(
                    w.create_realistic_bolt(
                        name=f"ENDPLATE_Bolt_M{int(db)}_{tid}",
                        tag=f"{rb.beam.label}_{end_tag}_EPB_{s_lbl}{ir+1}",
                        mat_key=mat_b,
                        center_mm=_pt_rel(face_mm + 0.5 * tp - 0.5 * t_sup, sx * g_m, yb),
                        axis_z=u_in,
                        ref_x=vx_in,
                        diam_mm=db,
                        grip_mm=grip_ep,
                        rel_placement=storey_pl,
                    )
                )
                stats.bolts_count += 1
    return parts


def _build_double_plate_to_stiffener(
    w: IFC4StepWriter,
    rb: ResolvedBeam3D,
    dr: Any,
    tid: str,
    end_tag: str,
    storey_pl: int,
    storey_z_mm: float,
    include_bolts: bool,
    stats: SimpleConnBuildStats,
) -> List[int]:
    """
    ساخت کامل اتصال دوورقه پیچی به سخت‌کننده جان تیر اصلی (BOLT_DBL_PLATE):
      ۱) ورق سخت‌کننده عمودی داخل جان تیر اصلی (از face_mm تا لبه داخلی تیر اصلی)
      ۲) ۲ ورق جان دوبرشه (چپ و راست جان تیر فرعی و سخت‌کننده) با ابعاد h×b×t
      ۳) ۲ ستون پیچ دوبرشه شش‌گوش (F1..F4)
    """
    parts: List[int] = []
    u_in, vx_in, vy_up, eg = _end_basis(rb, end_tag)
    g = dr.geometry or {}
    mat_s = _steel_mat_key(getattr(dr, "steel_grade", "ST37"))
    mat_b = _bolt_mat_key(getattr(dr, "bolt_grade", "10.9"))

    y_c, h_max = _web_vertical_center_and_max_h(rb, eg)
    h_pl = min(h_max, max(100.0, float(g.get("h_mm", 220.0) or 220.0)))
    b_pl = max(120.0, float(g.get("b_mm", 175.0) or 175.0))
    t_pl = max(8.0, float(g.get("t_mm", 10.0) or 10.0))
    t_st = max(8.0, float(g.get("t_stiff_mm", 10.0) or 10.0))
    f2 = max(55.0, float(g.get("F2_mm", 90.0) or 90.0))
    f3 = max(25.0, float(g.get("F3_mm", 35.0) or 35.0))
    f4 = max(45.0, float(g.get("F4_mm", 65.0) or 65.0))
    gap_mm = max(10.0, float(g.get("gap_mm", 15.0) or 15.0))
    face_mm = eg.support_face_mm

    def _pt_rel(s_mm: float, x_w: float, y_up: float) -> Vec3:
        p = rb.point_from_end(end_tag, s_mm, x_w, y_up)
        return (p[0], p[1], p[2] - storey_z_mm)

    # ۱) ورق سخت‌کننده عمودی جان تیر اصلی (داخل فضای بین جان تیر اصلی و لبه بال آن)
    stiff_len = max(75.0, min(0.5 * eg.support_bf_mm - 0.5 * eg.support_tw_mm + 20.0 if eg.support_bf_mm > 60 else 110.0, 0.5 * b_pl + 20.0))
    h_st = max(h_pl + 30.0, (eg.support_d_mm - 2.0 * eg.support_tf_mm - 8.0) if eg.support_d_mm > h_pl + 40.0 else (h_pl + 30.0))
    # تراز مرکز سخت‌کننده روی عمق تیر اصلی
    y_st_c = (eg.support_tos_z_mm - 0.5 * eg.support_d_mm - (rb.tos_z_i_mm - 0.5 * rb.d_mm)) if eg.support_d_mm > 100.0 else y_c
    parts.append(
        w.create_plate_box(
            name=f"DblPL_PrimaryStiff_{tid}_{rb.beam.label}_{end_tag}",
            tag=f"{rb.beam.label}_{end_tag}_{tid}_STF",
            mat_key="WEB_STIFF",
            origin_mm=_pt_rel(face_mm, 0.0, y_st_c),
            axis_z=u_in,
            ref_x=vx_in,
            size_x_mm=t_st,
            size_y_mm=h_st,
            extrude_z_mm=stiff_len,
            pset_kv=(("ConnType", "BOLT_DBL_PLATE"), ("TypeID", tid), ("Part", "PrimaryBeamStiffener"), ("t_stiff_mm", t_st)),
            rel_placement=storey_pl,
        )
    )
    stats.plates_count += 1

    # ۲) ۲ ورق اتصال دوبرشه (چپ و راست جان تیر فرعی و سخت‌کننده)
    s_joint = face_mm + stiff_len + 0.5 * gap_mm
    s_pl_start = max(face_mm + 6.0, s_joint - 0.5 * b_pl)
    t_mid = max(rb.tw_mm, t_st)
    for s_lbl, sx in (("L", 1.0), ("R", -1.0)):
        parts.append(
            w.create_plate_box(
                name=f"DblPL_Splice_{s_lbl}_{tid}_{rb.beam.label}_{end_tag}",
                tag=f"{rb.beam.label}_{end_tag}_{tid}_DP{s_lbl}",
                mat_key=mat_s,
                origin_mm=_pt_rel(s_pl_start, sx * (0.5 * t_mid + 0.5 * t_pl), y_c),
                axis_z=u_in,
                ref_x=vx_in,
                size_x_mm=t_pl,
                size_y_mm=h_pl,
                extrude_z_mm=b_pl,
                pset_kv=(("ConnType", "BOLT_DBL_PLATE"), ("TypeID", tid), ("Part", "DoubleSplicePlate"), ("h_mm", h_pl), ("b_mm", b_pl), ("t_mm", t_pl)),
                rel_placement=storey_pl,
            )
        )
        stats.plates_count += 1

    # ۳) ۲ ستون پیچ شش‌گوش دوبرشه (ستون اول روی سخت‌کننده، ستون دوم روی جان تیر فرعی)
    if include_bolts:
        db = max(16.0, float(g.get("d_b_mm", 20.0) or 20.0))
        nr = min(8, max(2, int(g.get("n_bolts_per_col", 4) or 4)))
        grip_dp = t_mid + 2.0 * t_pl
        span_y = min(h_pl - 2.0 * f3, (nr - 1) * f4)
        step_y = span_y / max(1, nr - 1) if nr > 1 else 0.0
        for col_lbl, sx_pos in (("S", s_joint - 0.5 * f2), ("B", s_joint + 0.5 * f2)):
            for ir in range(nr):
                yb = y_c + (ir - 0.5 * (nr - 1)) * step_y
                parts.append(
                    w.create_realistic_bolt(
                        name=f"DblPL_Bolt_M{int(db)}_{tid}",
                        tag=f"{rb.beam.label}_{end_tag}_DPB_{col_lbl}{ir+1}",
                        mat_key=mat_b,
                        center_mm=_pt_rel(sx_pos, 0.0, yb),
                        axis_z=vx_in,
                        ref_x=vy_up,
                        diam_mm=db,
                        grip_mm=grip_dp,
                        rel_placement=storey_pl,
                    )
                )
                stats.bolts_count += 1
    return parts


def _build_unstiffened_seat(
    w: IFC4StepWriter,
    rb: ResolvedBeam3D,
    ct: str,
    dr: Any,
    tid: str,
    end_tag: str,
    storey_pl: int,
    storey_z_mm: float,
    include_bolts: bool,
    stats: SimpleConnBuildStats,
) -> List[int]:
    """ساخت نبشی نشیمن تقویت‌نشده L-شکل (SIMPLE_SEAT / BOLT_SEAT) + نبشی مهار بالا + پیچ‌های شش‌گوش."""
    parts: List[int] = []
    u_in, vx_in, vy_up, eg = _end_basis(rb, end_tag)
    g = dr.geometry or {}
    mat_s = _steel_mat_key(getattr(dr, "steel_grade", "ST37"))
    mat_b = _bolt_mat_key(getattr(dr, "bolt_grade", "10.9"))
    face_mm = eg.support_face_mm

    leg = max(80.0, float(g.get("leg_mm", 120.0) or 120.0))
    t_a = max(8.0, float(g.get("t_a_mm", g.get("t_mm", 10.0)) or 10.0))
    L_seat = max(rb.bf_mm + 20.0, float(g.get("L_seat_mm", rb.bf_mm + 40.0) or (rb.bf_mm + 40.0)))

    def _pt_rel(s_mm: float, x_w: float, y_up: float) -> Vec3:
        p = rb.point_from_end(end_tag, s_mm, x_w, y_up)
        return (p[0], p[1], p[2] - storey_z_mm)

    # نبشی نشیمن L-شکل زیر بال پایین تیر:
    # axis_z = +vx_in, ref_x = u_in => local_Y = vx_in × u_in = -vy_up (ساق قائم به سمت پایین روی ستون!)
    parts.append(
        w.create_angle_member(
            name=f"{ct}_SeatAngle_{tid}_{rb.beam.label}_{end_tag}",
            tag=f"{rb.beam.label}_{end_tag}_{tid}_SEAT",
            mat_key=mat_s,
            leg_x_mm=leg,
            leg_y_mm=leg,
            t_mm=t_a,
            length_mm=L_seat,
            origin_mm=_pt_rel(face_mm, -0.5 * L_seat, -0.5 * rb.d_mm),
            axis_z=vx_in,
            ref_x=u_in,
            pset_kv=(("ConnType", ct), ("TypeID", tid), ("Leg_mm", leg), ("t_mm", t_a), ("Width_mm", L_seat)),
            rel_placement=storey_pl,
        )
    )
    stats.angles_count += 1

    # نبشی مهار جانبی فوقانی L80×8
    parts.extend(
        _build_top_clip_angle(
            w, rb, end_tag, face_mm, u_in, vx_in, vy_up, storey_pl, storey_z_mm,
            mat_s, tid, leg_mm=80.0, t_mm=8.0, width_mm=min(rb.bf_mm * 0.85, 140.0),
            include_bolts=(include_bolts and ct == "BOLT_SEAT"), bolt_mat=mat_b, stats=stats,
        )
    )

    if include_bolts and ct == "BOLT_SEAT":
        # ۲ پیچ اتصال بال پایین تیر به ساق افقی نشیمن
        g_fl = min(rb.bf_mm - 45.0, max(55.0, 0.55 * rb.bf_mm))
        s_fl = face_mm + max(30.0, 0.58 * leg)
        for s_lbl, sx in (("L", 0.5), ("R", -0.5)):
            parts.append(
                w.create_realistic_bolt(
                    name=f"SeatFlBolt_M16_{tid}",
                    tag=f"{rb.beam.label}_{end_tag}_SFB_{s_lbl}",
                    mat_key=mat_b,
                    center_mm=_pt_rel(s_fl, sx * g_fl, -0.5 * rb.d_mm - 0.5 * t_a + 0.5 * rb.tf_mm),
                    axis_z=vy_up,
                    ref_x=u_in,
                    diam_mm=16.0,
                    grip_mm=t_a + rb.tf_mm,
                    rel_placement=storey_pl,
                )
            )
            stats.bolts_count += 1

        # پیچ‌های ساق قائم نشیمن به ستون (در حالت ALL_BOLTED)
        if str(g.get("variant", "")).upper() != "WELD_SUP_BOLT_BM" and int(g.get("n_bolts_col", 0) or 0) > 0:
            db_c = max(16.0, float(g.get("d_b_mm", 20.0) or 20.0))
            nr_v = min(3, max(2, int(g.get("n_rows_v", 2) or 2)))
            t_sup = max(10.0, eg.support_tf_mm)
            g_col = min(L_seat - 50.0, max(60.0, 0.56 * L_seat))
            for ir in range(nr_v):
                y_b = -0.5 * rb.d_mm - t_a - (0.30 + 0.42 * ir / max(1, nr_v - 1)) * (leg - t_a)
                for s_lbl, sx in (("L", 0.5), ("R", -0.5)):
                    parts.append(
                        w.create_realistic_bolt(
                            name=f"SeatColBolt_M{int(db_c)}_{tid}",
                            tag=f"{rb.beam.label}_{end_tag}_SCB_{ir+1}{s_lbl}",
                            mat_key=mat_b,
                            center_mm=_pt_rel(face_mm + 0.5 * t_a - 0.5 * t_sup, sx * g_col, y_b),
                            axis_z=u_in,
                            ref_x=vx_in,
                            diam_mm=db_c,
                            grip_mm=t_a + t_sup,
                            rel_placement=storey_pl,
                        )
                    )
                    stats.bolts_count += 1
    return parts


def _build_stiffened_seat(
    w: IFC4StepWriter,
    rb: ResolvedBeam3D,
    ct: str,
    dr: Any,
    tid: str,
    end_tag: str,
    storey_pl: int,
    storey_z_mm: float,
    include_bolts: bool,
    stats: SimpleConnBuildStats,
) -> List[int]:
    """
    ساخت کامل نشیمن تقویت‌شده (SIMPLE_STIFF_SEAT / BOLT_STIFF_SEAT):
      ۱) ورق نشیمن افقی زیر بال پایین تیر
      ۲) ۱، ۲ یا ۳ لچکی سخت‌کننده ذوزنقه‌ای واقعی (create_plate_polygon) زیر ورق نشیمن
      ۳) نبشی مهار جانبی فوقانی L80×8
      ۴) ورق جان پیچی کمکی (PLATE-3) + پیچ‌ها (در BOLT_STIFF_SEAT)
      ۵) جفت سخت‌کننده اتکایی داخل جان تیر (در صورت نیاز برای بارهای سنگین)
    """
    parts: List[int] = []
    u_in, vx_in, vy_up, eg = _end_basis(rb, end_tag)
    g = dr.geometry or {}
    mat_s = _steel_mat_key(getattr(dr, "steel_grade", "ST37"))
    mat_b = _bolt_mat_key(getattr(dr, "bolt_grade", "10.9"))
    face_mm = eg.support_face_mm

    w_seat = max(rb.bf_mm + 20.0, float(g.get("w_seat_mm", rb.bf_mm + 40.0) or (rb.bf_mm + 40.0)))
    bs_mm = max(100.0, float(g.get("bs_mm", 180.0) or 180.0))
    tp_mm = max(10.0, float(g.get("tp_mm", 15.0) or 15.0))
    hs_mm = max(140.0, float(g.get("hs_mm", 300.0) or 300.0))
    ts_mm = max(10.0, float(g.get("ts_mm", 15.0) or 15.0))
    n_st = min(3, max(1, int(g.get("n_stiffeners", 1) or 1)))

    def _pt_rel(s_mm: float, x_w: float, y_up: float) -> Vec3:
        p = rb.point_from_end(end_tag, s_mm, x_w, y_up)
        return (p[0], p[1], p[2] - storey_z_mm)

    # ۱) ورق نشیمن افقی زیر بال پایین
    parts.append(
        w.create_plate_box(
            name=f"{ct}_SeatPL_{tid}_{rb.beam.label}_{end_tag}",
            tag=f"{rb.beam.label}_{end_tag}_{tid}_SP",
            mat_key=mat_s,
            origin_mm=_pt_rel(face_mm, 0.0, -0.5 * rb.d_mm - 0.5 * tp_mm),
            axis_z=u_in,
            ref_x=vx_in,
            size_x_mm=w_seat,
            size_y_mm=tp_mm,
            extrude_z_mm=bs_mm,
            pset_kv=(("ConnType", ct), ("TypeID", tid), ("Part", "SeatPlate"), ("w_mm", w_seat), ("bs_mm", bs_mm), ("tp_mm", tp_mm)),
            rel_placement=storey_pl,
        )
    )
    stats.plates_count += 1

    # ۲) ۱ تا ۳ لچکی سخت‌کننده ذوزنقه‌ای واقعی زیر ورق نشیمن
    # axis_z = +vx_in, ref_x = u_in => local_Y = vx_in × u_in = -vy_up (به سمت پایین!)
    pts_trap = _stiffener_trapezoid_2d(bs_mm, hs_mm)
    xs_st = [0.0] if n_st == 1 else ([-0.26 * w_seat, 0.26 * w_seat] if n_st == 2 else [-0.30 * w_seat, 0.0, 0.30 * w_seat])
    for idx_s, x_off in enumerate(xs_st):
        parts.append(
            w.create_plate_polygon(
                name=f"{ct}_StiffTrap_{idx_s+1}_{tid}",
                tag=f"{rb.beam.label}_{end_tag}_{tid}_ST{idx_s+1}",
                mat_key=mat_s,
                pts_2d=pts_trap,
                thickness_mm=ts_mm,
                origin_mm=_pt_rel(face_mm, x_off - 0.5 * ts_mm, -0.5 * rb.d_mm - tp_mm),
                axis_z=vx_in,
                ref_x=u_in,
                pset_kv=(("ConnType", ct), ("TypeID", tid), ("Part", "TrapezoidalSeatStiffener"), ("hs_mm", hs_mm), ("bs_mm", bs_mm), ("ts_mm", ts_mm)),
                rel_placement=storey_pl,
            )
        )
        stats.plates_count += 1

    # ۳) نبشی مهار جانبی فوقانی L80×8
    parts.extend(
        _build_top_clip_angle(
            w, rb, end_tag, face_mm, u_in, vx_in, vy_up, storey_pl, storey_z_mm,
            mat_s, tid, leg_mm=80.0, t_mm=8.0, width_mm=min(rb.bf_mm * 0.85, 140.0),
            include_bolts=(include_bolts and ct == "BOLT_STIFF_SEAT"), bolt_mat=mat_b, stats=stats,
        )
    )

    # ۴) پیچ‌های بال پایین + ورق جان پیچی کمکی (PLATE-3) در BOLT_STIFF_SEAT
    if ct == "BOLT_STIFF_SEAT":
        if include_bolts:
            g_fl = min(rb.bf_mm - 45.0, max(55.0, 0.55 * rb.bf_mm))
            s_fl = face_mm + max(35.0, 0.58 * bs_mm)
            for s_lbl, sx in (("L", 0.5), ("R", -0.5)):
                parts.append(
                    w.create_realistic_bolt(
                        name=f"StiffSeatFlBolt_M16_{tid}",
                        tag=f"{rb.beam.label}_{end_tag}_SSFB_{s_lbl}",
                        mat_key=mat_b,
                        center_mm=_pt_rel(s_fl, sx * g_fl, -0.5 * rb.d_mm - 0.5 * tp_mm + 0.5 * rb.tf_mm),
                        axis_z=vy_up,
                        ref_x=u_in,
                        diam_mm=16.0,
                        grip_mm=tp_mm + rb.tf_mm,
                        rel_placement=storey_pl,
                    )
                )
                stats.bolts_count += 1

        if g.get("include_web_plate"):
            hwp = min(rb.d_mm - 2.0 * rb.tf_mm - 30.0, max(100.0, float(g.get("web_plate_h_mm", 200.0) or 200.0)))
            bwp = max(75.0, float(g.get("web_plate_b_mm", 95.0) or 95.0))
            twp = max(8.0, float(g.get("web_plate_t_mm", 10.0) or 10.0))
            parts.append(
                w.create_plate_box(
                    name=f"StiffSeat_WebPL_{tid}_{rb.beam.label}_{end_tag}",
                    tag=f"{rb.beam.label}_{end_tag}_{tid}_WP3",
                    mat_key=mat_s,
                    origin_mm=_pt_rel(face_mm, 0.5 * rb.tw_mm + 0.5 * twp, 0.0),
                    axis_z=u_in,
                    ref_x=vx_in,
                    size_x_mm=twp,
                    size_y_mm=hwp,
                    extrude_z_mm=bwp,
                    pset_kv=(("ConnType", ct), ("TypeID", tid), ("Part", "AuxiliaryWebPlate"), ("h_mm", hwp), ("t_mm", twp)),
                    rel_placement=storey_pl,
                )
            )
            stats.plates_count += 1
            if include_bolts:
                nwb = min(6, max(2, int(g.get("web_bolt_count", 3) or 3)))
                swb = max(45.0, float(g.get("web_bolt_s_mm", 55.0) or 55.0))
                grip_wp = rb.tw_mm + twp
                span_y = min(hwp - 50.0, (nwb - 1) * swb)
                step_y = span_y / max(1, nwb - 1) if nwb > 1 else 0.0
                for iw in range(nwb):
                    yb = (iw - 0.5 * (nwb - 1)) * step_y
                    parts.append(
                        w.create_realistic_bolt(
                            name=f"StiffSeatWebBolt_M16_{tid}",
                            tag=f"{rb.beam.label}_{end_tag}_SSWB_{iw+1}",
                            mat_key=mat_b,
                            center_mm=_pt_rel(face_mm + 0.60 * bwp, 0.5 * twp, yb),
                            axis_z=vx_in,
                            ref_x=vy_up,
                            diam_mm=16.0,
                            grip_mm=grip_wp,
                            rel_placement=storey_pl,
                        )
                    )
                    stats.bolts_count += 1

    # ۵) جفت سخت‌کننده اتکایی داخل جان تیر (برای بارهای سنگین)
    bs_info = g.get("beam_bearing_stiffeners")
    if isinstance(bs_info, dict) and bs_info.get("needed"):
        t_bs = max(8.0, float(bs_info.get("t_mm", 12.0) or 12.0))
        b_bs = max(35.0, min(0.5 * (rb.bf_mm - rb.tw_mm) - 4.0, float(bs_info.get("b_mm", 60.0) or 60.0)))
        h_bs = max(60.0, rb.d_mm - 2.0 * rb.tf_mm - 4.0)
        s_bs = face_mm + eg.gap_mm + max(35.0, 0.45 * bs_mm)
        for s_lbl, sx in (("L", 1.0), ("R", -1.0)):
            parts.append(
                w.create_plate_box(
                    name=f"BeamBearingStiff_{s_lbl}_{tid}",
                    tag=f"{rb.beam.label}_{end_tag}_{tid}_BBS{s_lbl}",
                    mat_key="WEB_STIFF",
                    origin_mm=_pt_rel(s_bs - 0.5 * t_bs, sx * (0.5 * rb.tw_mm + 0.5 * b_bs), 0.0),
                    axis_z=u_in,
                    ref_x=vx_in,
                    size_x_mm=b_bs,
                    size_y_mm=h_bs,
                    extrude_z_mm=t_bs,
                    pset_kv=(("ConnType", ct), ("TypeID", tid), ("Part", "BeamBearingStiffener"), ("t_mm", t_bs)),
                    rel_placement=storey_pl,
                )
            )
            stats.plates_count += 1
    return parts


def build_all_simple_connections(
    w: IFC4StepWriter,
    resolved_beams: Dict[str, ResolvedBeam3D],
    simple_by_end: Dict[Tuple[str, str], Any],
    storey_ids: Dict[str, int],
    storey_pls: Dict[str, int],
    storey_z: Dict[str, float],
    storey_elems: Dict[str, List[int]],
    include_bolts: bool = True,
) -> SimpleConnBuildStats:
    """
    ساخت کامل اتصالات ساده (مفصلی) جوشی و پیچی برای تمام انتهاهای مفصلی در طبقات انتخاب‌شده.
    هر انتهای اتصال در یک IfcElementAssembly مستقل بسته‌بندی می‌شود.
    """
    stats = SimpleConnBuildStats()
    if not simple_by_end:
        return stats

    for (bnm, etag), grp in simple_by_end.items():
        rb = resolved_beams.get(bnm)
        if rb is None:
            continue
        st = rb.story
        if st not in storey_ids:
            continue
        eg_cur = rb.end_i if etag == "I" else rb.end_j
        if eg_cur.support_kind == "FREE":
            continue  # انتهای آزاد تیر کنسول بدون ورق/نبشی معلق
        dr = getattr(grp, "design_result", None)
        if dr is None:
            continue

        ct = (getattr(grp, "conn_type", "") or "").upper()
        tid = getattr(grp, "type_id", "") or ct
        spl = storey_pls[st]
        z_st = storey_z[st]

        if ct in ("SIMPLE_2L", "SIMPLE_1L", "BOLT_2L_ALL", "BOLT_2L_WB", "BOLT_1L"):
            parts = _build_double_or_single_angle(w, rb, ct, dr, tid, etag, spl, z_st, include_bolts, stats)
        elif ct in ("SIMPLE_TEE", "SIMPLE_SKEW_TEE", "BOLT_TEE"):
            parts = _build_tee_connection(w, rb, ct, dr, tid, etag, spl, z_st, include_bolts, stats)
        elif ct in ("BOLT_SHEAR_TAB", "BOLT_SKEW_TAB"):
            parts = _build_shear_tab(w, rb, ct, dr, tid, etag, spl, z_st, include_bolts, stats)
        elif ct == "BOLT_ENDPLATE":
            parts = _build_end_plate(w, rb, dr, tid, etag, spl, z_st, include_bolts, stats)
        elif ct == "BOLT_DBL_PLATE":
            parts = _build_double_plate_to_stiffener(w, rb, dr, tid, etag, spl, z_st, include_bolts, stats)
        elif ct in ("SIMPLE_SEAT", "BOLT_SEAT"):
            parts = _build_unstiffened_seat(w, rb, ct, dr, tid, etag, spl, z_st, include_bolts, stats)
        elif ct in ("SIMPLE_STIFF_SEAT", "BOLT_STIFF_SEAT"):
            parts = _build_stiffened_seat(w, rb, ct, dr, tid, etag, spl, z_st, include_bolts, stats)
        else:
            parts = []

        if parts:
            dcr = float(getattr(dr, "max_dcr", 0.0) or 0.0)
            spec = str(getattr(dr, "primary_spec", "") or "")
            asm_id = w.create_assembly(
                name=f"SimpleConn_{ct}_{tid}_{rb.beam.label}_{etag}",
                tag=f"{rb.beam.label}_{etag}_{tid}",
                storey_pl=spl,
                child_ids=parts,
                pset_kv=(
                    ("ConnType", ct),
                    ("TypeID", tid),
                    ("Beam", f"{rb.beam.label} ({rb.beam.section_name})"),
                    ("End", etag),
                    ("PrimarySpec", spec),
                    ("MaxDCR", round(dcr, 3)),
                    ("PartsCount", len(parts)),
                ),
            )
            storey_elems[st].append(asm_id)
            stats.assemblies_count += 1

    return stats
