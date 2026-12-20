# -*- coding: utf-8 -*-
"""
bim/conn_rigid.py
گام ۳ — سازنده سه‌بعدی دقیق اتصالات صلب (گیردار لرزه‌ای) در استاندارد IFC4 (سازگار با Tekla و Revit):
  ۱. WFP (Welded Flange Plate):
     - ورق بال فوقانی ذوزنقه‌ای واقعی (عرض b2 در بر ستون تا b1 در انتهای ورق)
     - ورق بال تحتانی عریض‌تر از بال تیر (عرض b3 جهت جوش تخت کارگاهی)
     - دو نبشی واقعی L-شکل جان (2L) چسبیده به بر ستون و دو سمت جان تیر
  ۲. BFP (Bolted Flange Plate):
     - ورق‌های بال بالا (ذوزنقه‌ای/مستطیلی) و پایین
     - آرایش کامل پیچ‌های سه‌بعدی شش‌گوش واقعی (گل پیچ + ساق + واشر + مهره) روی هر دو بال
     - ورق تکی برشی جان + آرایش کامل پیچ‌های جان
  ۳. RBS (Reduced Beam Section):
     - (برش‌های کمانی Boolean بال‌ها در frame_builder.py روی بدنه تیر اعمال شده‌اند)
     - ورق تکی جان (یک‌ستونه یا دوستونه) + آرایش کامل پیچ‌های سه‌بعدی واقعی (یا ورق پشت‌بند CJP + پیچ نصب)
     - تسمه‌های پشت‌بند جوش شیاری CJP زیر بال بالا و پایین در بر ستون
  ۴. TREE_SPLICE (اتصال درختی و وصله پیچی در فاصله stub):
     - ورق برشی جان در بر ستون (Col Shear Tab)
     - در محل وصله (فاصله stub از بر ستون): ورق بیرونی بال + ۲ ورق داخلی بال (در هر دو بال بالا و پایین)
     - دو ورق وصله جان (چپ و راست جان تیر)
     - آرایش کامل پیچ‌های سه‌بعدی شش‌گوش روی هر دو سمت خط وصله (در هر دو بال و جان)

تمام قطعات هر انتهای اتصال در یک IfcElementAssembly مستقل با Pset کامل بسته‌بندی می‌شوند.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence, Tuple

from bim.geometry_engine import ResolvedBeam3D, Vec3, v_scale
from bim.step_writer import IFC4StepWriter


@dataclass
class RigidConnBuildStats:
    assemblies_count: int = 0
    plates_count: int = 0
    angles_count: int = 0
    bolts_count: int = 0


def _bolt_mat_key(grade: str) -> str:
    g = str(grade or "10.9").upper()
    return "BOLT_88" if ("8.8" in g or "A325" in g) else "BOLT_109"


def _plate_mat_key(steel_label: str) -> str:
    return "CONN_RIGID_ST52" if "52" in str(steel_label or "").upper() else "CONN_RIGID_ST37"


def _end_basis(rb: ResolvedBeam3D, end_tag: str) -> Tuple[Vec3, Vec3, Vec3, float]:
    """
    بازگرداندن (u_in, vx_in, vy_up, support_face_mm) برای انتهای I یا J تیر:
      - سه‌تایی (vx_in, vy_up, u_in) همواره راست‌دست است:
          u_in × vx_in = vy_up  |  vy_up × u_in = vx_in  |  vx_in × vy_up = u_in
    """
    if end_tag == "I":
        return rb.u_axis, rb.vx_width, rb.vy_up, rb.end_i.support_face_mm
    return v_scale(rb.u_axis, -1.0), v_scale(rb.vx_width, -1.0), rb.vy_up, rb.end_j.support_face_mm


def _build_wfp_end(
    w: IFC4StepWriter,
    rb: ResolvedBeam3D,
    res: Any,
    end_tag: str,
    storey_pl: int,
    storey_z_mm: float,
    stats: RigidConnBuildStats,
) -> List[int]:
    """مدل‌سازی کامل سه‌بعدی WFP: ورق بال بالا ذوزنقه‌ای + ورق بال پایین عریض + دو نبشی واقعی L-شکل جان."""
    parts: List[int] = []
    u_in, vx_in, vy_up, face_mm = _end_basis(rb, end_tag)
    fc = getattr(res, "flange_connection", None) or {}
    wc = getattr(res, "web_connection", None) or {}
    tid = getattr(res, "type_id", "") or "WFP"

    ptop = fc.get("plate_top", {}) or {}
    pbot = fc.get("plate_bottom", {}) or {}
    mat_pl = _plate_mat_key(fc.get("plate_steel", ptop.get("plate_steel", "ST37")))

    def _pt_rel(s_mm: float, x_w: float, y_up: float) -> Vec3:
        p = rb.point_from_end(end_tag, s_mm, x_w, y_up)
        return (p[0], p[1], p[2] - storey_z_mm)

    # ۱) ورق بال فوقانی ذوزنقه‌ای (عرض b2 در بر ستون تا b1 در انتهای ورق)
    lt = max(120.0, float(ptop.get("L_final_mm", 320.0) or 320.0))
    tt = max(8.0, float(ptop.get("t_mm", 15.0) or 15.0))
    b1 = max(60.0, float(ptop.get("b1_mm", max(80.0, rb.bf_mm - 30.0)) or max(80.0, rb.bf_mm - 30.0)))
    b2 = max(b1, float(ptop.get("b2_mm", min(rb.bf_mm, b1 + 30.0)) or b1))
    lp_mm = max(25.0, min(lt * 0.45, float(ptop.get("lp_mm", 80.0) or 80.0)))

    # در صفحه محلی (axis_z=vy_up, ref_x=u_in => Y_local = vx_in):
    # ذوزنقه دقیق از s=0 (بر ستون، عرض b2) تا s=lp (عرض b1) و ادامه تا s=lt (عرض b1)
    if b2 > b1 + 2.0:
        pts_top = [
            (0.0, -0.5 * b2), (lp_mm, -0.5 * b1), (lt, -0.5 * b1),
            (lt, 0.5 * b1), (lp_mm, 0.5 * b1), (0.0, 0.5 * b2),
        ]
    else:
        pts_top = [(0.0, -0.5 * b1), (lt, -0.5 * b1), (lt, 0.5 * b1), (0.0, 0.5 * b1)]

    parts.append(
        w.create_plate_polygon(
            name=f"WFP_TopPlate_{tid}_{rb.beam.label}_{end_tag}",
            tag=f"{rb.beam.label}_{end_tag}_WFP_TP",
            mat_key=mat_pl,
            pts_2d=pts_top,
            thickness_mm=tt,
            origin_mm=_pt_rel(face_mm, 0.0, 0.5 * rb.d_mm),
            axis_z=vy_up,
            ref_x=u_in,
            pset_kv=(
                ("ConnType", "WFP"), ("TypeID", tid), ("Part", "TopFlangePlate_Trapezoid"),
                ("b1_mm", b1), ("b2_mm", b2), ("L_mm", lt), ("Thickness_mm", tt),
                ("Weld_aw_mm", float(ptop.get("weld_aw_mm", 8.0) or 8.0)),
            ),
            rel_placement=storey_pl,
        )
    )
    stats.plates_count += 1

    # ۲) ورق بال تحتانی عریض‌تر از بال تیر (عرض b3 جهت جوشکاری تخت)
    lb = max(120.0, float(pbot.get("L_final_mm", lt) or lt))
    tb = max(8.0, float(pbot.get("t_mm", tt) or tt))
    b3 = max(rb.bf_mm + 20.0, float(pbot.get("b3_mm", rb.bf_mm + 40.0) or (rb.bf_mm + 40.0)))
    pts_bot = [(0.0, -0.5 * b3), (lb, -0.5 * b3), (lb, 0.5 * b3), (0.0, 0.5 * b3)]
    parts.append(
        w.create_plate_polygon(
            name=f"WFP_BotPlate_{tid}_{rb.beam.label}_{end_tag}",
            tag=f"{rb.beam.label}_{end_tag}_WFP_BP",
            mat_key=mat_pl,
            pts_2d=pts_bot,
            thickness_mm=tb,
            origin_mm=_pt_rel(face_mm, 0.0, -0.5 * rb.d_mm - tb),
            axis_z=vy_up,
            ref_x=u_in,
            pset_kv=(
                ("ConnType", "WFP"), ("TypeID", tid), ("Part", "BottomFlangePlate"),
                ("b3_mm", b3), ("L_mm", lb), ("Thickness_mm", tb),
                ("Weld_aw_mm", float(pbot.get("weld_aw_mm", 8.0) or 8.0)),
            ),
            rel_placement=storey_pl,
        )
    )
    stats.plates_count += 1

    # ۳) دو نبشی واقعی L-شکل جان (2L) چسبیده به بر ستون و دو سمت جان تیر
    leg_a = max(50.0, float(wc.get("leg_mm", 80.0) or 80.0))
    t_a = max(6.0, float(wc.get("t_mm", 8.0) or 8.0))
    len_a = max(80.0, min(rb.d_mm - 2.0 * rb.tf_mm - 20.0, float(wc.get("length_mm", 0.65 * rb.d_mm) or (0.65 * rb.d_mm))))
    prof_lbl = str(wc.get("selected_profile", f"L{int(leg_a)}x{int(t_a)}"))

    # سمت +vx_in: axis_z=+vy_up, ref_x=u_in => Y_local=+vx_in
    parts.append(
        w.create_angle_member(
            name=f"WFP_WebAngle_{prof_lbl}_{rb.beam.label}_{end_tag}L",
            tag=f"{rb.beam.label}_{end_tag}_2L_L",
            mat_key=mat_pl,
            leg_x_mm=leg_a,
            leg_y_mm=leg_a,
            t_mm=t_a,
            length_mm=len_a,
            origin_mm=_pt_rel(face_mm, 0.5 * rb.tw_mm, -0.5 * len_a),
            axis_z=vy_up,
            ref_x=u_in,
            pset_kv=(("ConnType", "WFP"), ("TypeID", tid), ("Part", "WebDoubleAngle"), ("Profile", prof_lbl), ("Length_mm", len_a)),
            rel_placement=storey_pl,
        )
    )
    # سمت -vx_in: axis_z=-vy_up, ref_x=u_in => Y_local=-vx_in
    parts.append(
        w.create_angle_member(
            name=f"WFP_WebAngle_{prof_lbl}_{rb.beam.label}_{end_tag}R",
            tag=f"{rb.beam.label}_{end_tag}_2L_R",
            mat_key=mat_pl,
            leg_x_mm=leg_a,
            leg_y_mm=leg_a,
            t_mm=t_a,
            length_mm=len_a,
            origin_mm=_pt_rel(face_mm, -0.5 * rb.tw_mm, 0.5 * len_a),
            axis_z=v_scale(vy_up, -1.0),
            ref_x=u_in,
            pset_kv=(("ConnType", "WFP"), ("TypeID", tid), ("Part", "WebDoubleAngle"), ("Profile", prof_lbl), ("Length_mm", len_a)),
            rel_placement=storey_pl,
        )
    )
    stats.angles_count += 2
    return parts


def _build_bfp_end(
    w: IFC4StepWriter,
    rb: ResolvedBeam3D,
    res: Any,
    end_tag: str,
    storey_pl: int,
    storey_z_mm: float,
    include_bolts: bool,
    stats: RigidConnBuildStats,
) -> List[int]:
    """مدل‌سازی کامل سه‌بعدی BFP: ورق‌های بال + پیچ‌های شش‌گوش هر دو بال + ورق جان و پیچ‌های جان."""
    parts: List[int] = []
    u_in, vx_in, vy_up, face_mm = _end_basis(rb, end_tag)
    fc = getattr(res, "flange_connection", None) or {}
    wc = getattr(res, "web_connection", None) or {}
    tid = getattr(res, "type_id", "") or "BFP"

    mat_pl = _plate_mat_key(fc.get("plate_steel", "ST37"))
    mat_b = _bolt_mat_key(fc.get("bolt_grade", "10.9"))

    def _pt_rel(s_mm: float, x_w: float, y_up: float) -> Vec3:
        p = rb.point_from_end(end_tag, s_mm, x_w, y_up)
        return (p[0], p[1], p[2] - storey_z_mm)

    lp = max(160.0, float(fc.get("plate_length_mm", 360.0) or 360.0))
    tp = max(10.0, float(fc.get("plate_thickness_mm", 20.0) or 20.0))
    bfa = max(80.0, float(fc.get("top_plate_width_beam_mm", rb.bf_mm) or rb.bf_mm))
    bfa2 = max(bfa, float(fc.get("top_plate_width_col_mm", bfa) or bfa))
    bfb = max(80.0, float(fc.get("bottom_plate_width_mm", rb.bf_mm) or rb.bf_mm))

    # ۱) ورق بال بالا (ذوزنقه‌ای در صورت تفاوت bfa2 و bfa)
    pts_top = [(0.0, -0.5 * bfa2), (lp, -0.5 * bfa), (lp, 0.5 * bfa), (0.0, 0.5 * bfa2)]
    parts.append(
        w.create_plate_polygon(
            name=f"BFP_TopPlate_{tid}_{rb.beam.label}_{end_tag}",
            tag=f"{rb.beam.label}_{end_tag}_BFP_TP",
            mat_key=mat_pl,
            pts_2d=pts_top,
            thickness_mm=tp,
            origin_mm=_pt_rel(face_mm, 0.0, 0.5 * rb.d_mm),
            axis_z=vy_up,
            ref_x=u_in,
            pset_kv=(("ConnType", "BFP"), ("TypeID", tid), ("Part", "TopFlangePlate"), ("Thickness_mm", tp), ("Length_mm", lp)),
            rel_placement=storey_pl,
        )
    )
    # ۲) ورق بال پایین
    pts_bot = [(0.0, -0.5 * bfb), (lp, -0.5 * bfb), (lp, 0.5 * bfb), (0.0, 0.5 * bfb)]
    parts.append(
        w.create_plate_polygon(
            name=f"BFP_BotPlate_{tid}_{rb.beam.label}_{end_tag}",
            tag=f"{rb.beam.label}_{end_tag}_BFP_BP",
            mat_key=mat_pl,
            pts_2d=pts_bot,
            thickness_mm=tp,
            origin_mm=_pt_rel(face_mm, 0.0, -0.5 * rb.d_mm - tp),
            axis_z=vy_up,
            ref_x=u_in,
            pset_kv=(("ConnType", "BFP"), ("TypeID", tid), ("Part", "BottomFlangePlate"), ("Thickness_mm", tp), ("Length_mm", lp)),
            rel_placement=storey_pl,
        )
    )
    stats.plates_count += 2

    # ۳) آرایش کامل پیچ‌های شش‌گوش روی بال بالا و پایین
    if include_bolts:
        db = max(16.0, float(fc.get("bolt_diameter_mm", 24.0) or 24.0))
        n_rows = int(fc.get("bolt_rows", 0) or 0)
        if n_rows <= 0:
            n_tot = int(fc.get("total_bolt_count", fc.get("bolt_count", 8)) or 8)
            n_rows = max(2, n_tot // 2)
        n_rows = min(10, max(2, n_rows))
        s_r = max(2.6 * db, float(fc.get("spacing_rows_mm", 3.0 * db) or (3.0 * db)))
        le_l = max(1.5 * db, float(fc.get("edge_long_mm", 45.0) or 45.0))
        g_c = float(fc.get("gage_cols_mm", max(70.0, rb.bf_mm * 0.54)) or max(70.0, rb.bf_mm * 0.54))
        g_c = min(g_c, max(50.0, rb.bf_mm - 2.4 * db))
        grip_fl = tp + rb.tf_mm

        for fl_lbl, y_mid_grip in (
            ("T", 0.5 * rb.d_mm + 0.5 * tp - 0.5 * rb.tf_mm),
            ("B", -0.5 * rb.d_mm - 0.5 * tp + 0.5 * rb.tf_mm),
        ):
            for ir in range(n_rows):
                s_pos = face_mm + lp - le_l - ir * s_r
                if s_pos < face_mm + 25.0:
                    continue
                for sx_lbl, sgn_x in (("L", 0.5), ("R", -0.5)):
                    parts.append(
                        w.create_realistic_bolt(
                            name=f"BFP_FlBolt_M{int(db)}_{tid}",
                            tag=f"{rb.beam.label}_{end_tag}_FB_{fl_lbl}{ir+1}{sx_lbl}",
                            mat_key=mat_b,
                            center_mm=_pt_rel(s_pos, sgn_x * g_c, y_mid_grip),
                            axis_z=vy_up,
                            ref_x=u_in,
                            diam_mm=db,
                            grip_mm=grip_fl,
                            rel_placement=storey_pl,
                        )
                    )
                    stats.bolts_count += 1

    # ۴) ورق تکی برشی جان + آرایش پیچ‌های جان
    hw_p = float(wc.get("plate_height_mm", max(100.0, rb.d_mm - 2.0 * rb.tf_mm - 40.0)) or max(100.0, rb.d_mm - 2.0 * rb.tf_mm - 40.0))
    bw_p = float(wc.get("plate_width_mm", 110.0) or 110.0)
    tw_p = float(wc.get("plate_thickness_mm", 10.0) or 10.0)
    if tw_p >= 6.0 and bw_p >= 50.0:
        parts.append(
            w.create_plate_box(
                name=f"BFP_WebTab_{tid}_{rb.beam.label}_{end_tag}",
                tag=f"{rb.beam.label}_{end_tag}_BFP_WT",
                mat_key=mat_pl,
                origin_mm=_pt_rel(face_mm, 0.5 * rb.tw_mm + 0.5 * tw_p, 0.0),
                axis_z=u_in,
                ref_x=vx_in,
                size_x_mm=tw_p,
                size_y_mm=hw_p,
                extrude_z_mm=bw_p,
                pset_kv=(("ConnType", "BFP"), ("TypeID", tid), ("Part", "WebShearTab"), ("Thickness_mm", tw_p)),
                rel_placement=storey_pl,
            )
        )
        stats.plates_count += 1
        if include_bolts:
            db_w = max(16.0, float(wc.get("bolt_diameter_mm", 20.0) or 20.0))
            nb_w = min(10, max(2, int(wc.get("bolt_count", 4) or 4)))
            sw = max(2.6 * db_w, float(wc.get("bolt_spacing_mm", 65.0) or 65.0))
            le_w = max(30.0, float(wc.get("bolt_edge_mm", 35.0) or 35.0))
            s_bolt_w = face_mm + max(le_w, bw_p - le_w)
            grip_w = rb.tw_mm + tw_p
            span_y = min(hw_p - 2.0 * le_w, (nb_w - 1) * sw)
            step_y = span_y / max(1, nb_w - 1) if nb_w > 1 else 0.0
            for iw in range(nb_w):
                y_b = (iw - 0.5 * (nb_w - 1)) * step_y
                parts.append(
                    w.create_realistic_bolt(
                        name=f"BFP_WebBolt_M{int(db_w)}_{tid}",
                        tag=f"{rb.beam.label}_{end_tag}_WB_{iw+1}",
                        mat_key=_bolt_mat_key(wc.get("bolt_grade", "10.9")),
                        center_mm=_pt_rel(s_bolt_w, 0.5 * tw_p, y_b),
                        axis_z=vx_in,
                        ref_x=vy_up,
                        diam_mm=db_w,
                        grip_mm=grip_w,
                        rel_placement=storey_pl,
                    )
                )
                stats.bolts_count += 1
    return parts


def _build_rbs_end(
    w: IFC4StepWriter,
    rb: ResolvedBeam3D,
    res: Any,
    end_tag: str,
    storey_pl: int,
    storey_z_mm: float,
    include_bolts: bool,
    stats: RigidConnBuildStats,
) -> List[int]:
    """
    مدل‌سازی کامل سه‌بعدی RBS در بر ستون (برش‌های کمانی بال‌ها قبلاً به‌صورت Boolean در frame_builder اعمال شده‌اند):
      - ورق برشی جان (۱ستونه، ۲ستونه یا ورق پشت‌بند CJP) + آرایش کامل پیچ‌های سه‌بعدی
      - تسمه‌های پشت‌بند جوش CJP زیر بال بالا و پایین در بر ستون
    """
    parts: List[int] = []
    u_in, vx_in, vy_up, face_mm = _end_basis(rb, end_tag)
    wc = getattr(res, "web_connection", None) or {}
    tid = getattr(res, "type_id", "") or "RBS"
    mat_pl = "CONN_RIGID_ST37"

    def _pt_rel(s_mm: float, x_w: float, y_up: float) -> Vec3:
        p = rb.point_from_end(end_tag, s_mm, x_w, y_up)
        return (p[0], p[1], p[2] - storey_z_mm)

    # ۱) ورق برشی جان (یا ورق پشت‌بند CJP)
    hw_p = float(wc.get("plate_height_mm", max(100.0, rb.d_mm - 2.0 * rb.tf_mm - 40.0)) or max(100.0, rb.d_mm - 2.0 * rb.tf_mm - 40.0))
    bw_p = float(wc.get("plate_width_mm", 110.0) or 110.0)
    tw_p = float(wc.get("plate_thickness_mm", 10.0) or 10.0)
    web_mode = str(wc.get("web_mode", "BOLTED_1COL")).upper()

    if tw_p >= 6.0 and bw_p >= 50.0:
        parts.append(
            w.create_plate_box(
                name=f"RBS_WebTab_{tid}_{rb.beam.label}_{end_tag}",
                tag=f"{rb.beam.label}_{end_tag}_RBS_WT",
                mat_key=mat_pl,
                origin_mm=_pt_rel(face_mm, 0.5 * rb.tw_mm + 0.5 * tw_p, 0.0),
                axis_z=u_in,
                ref_x=vx_in,
                size_x_mm=tw_p,
                size_y_mm=hw_p,
                extrude_z_mm=bw_p,
                pset_kv=(("ConnType", "RBS"), ("TypeID", tid), ("WebMode", web_mode), ("Thickness_mm", tw_p)),
                rel_placement=storey_pl,
            )
        )
        stats.plates_count += 1

        if include_bolts:
            db_w = max(16.0, float(wc.get("bolt_diameter_mm", 20.0) or 20.0))
            n_cols = 2 if ("2COL" in web_mode or int(wc.get("bolt_cols", 1) or 1) >= 2) else 1
            n_rows = int(wc.get("bolt_rows", 0) or 0)
            if n_rows <= 0:
                nb_tot = int(wc.get("bolt_count", 2 if "CJP" in web_mode else 4) or 2)
                n_rows = max(2, nb_tot // n_cols)
            n_rows = min(10, max(2, n_rows))
            sw = max(2.6 * db_w, float(wc.get("bolt_spacing_mm", 65.0) or 65.0))
            le_w = max(30.0, float(wc.get("bolt_edge_mm", 35.0) or 35.0))
            grip_w = rb.tw_mm + tw_p
            span_y = min(hw_p - 2.0 * le_w, (n_rows - 1) * sw)
            step_y = span_y / max(1, n_rows - 1) if n_rows > 1 else 0.0
            col_xs = [face_mm + max(le_w, bw_p - le_w)] if n_cols == 1 else [
                face_mm + max(le_w, bw_p - le_w - sw),
                face_mm + max(le_w + 30.0, bw_p - le_w),
            ]
            b_mat = _bolt_mat_key(wc.get("bolt_grade", "10.9"))
            for ic, sx_pos in enumerate(col_xs):
                for ir in range(n_rows):
                    y_b = (ir - 0.5 * (n_rows - 1)) * step_y
                    parts.append(
                        w.create_realistic_bolt(
                            name=f"RBS_WebBolt_M{int(db_w)}_{tid}",
                            tag=f"{rb.beam.label}_{end_tag}_RBS_B{ic+1}_{ir+1}",
                            mat_key=b_mat,
                            center_mm=_pt_rel(sx_pos, 0.5 * tw_p, y_b),
                            axis_z=vx_in,
                            ref_x=vy_up,
                            diam_mm=db_w,
                            grip_mm=grip_w,
                            rel_placement=storey_pl,
                        )
                    )
                    stats.bolts_count += 1

    # ۲) تسمه پشت‌بند جوش شیاری CJP (Backing Bar 25×8mm) زیر بال فوقانی در بر ستون
    # (تسمه بال تحتانی مطابق بند 10-3-7-1-ت برداشته می‌شود و زیر بال بالا باقی می‌ماند)
    bar_t, bar_w = 8.0, 24.0
    parts.append(
        w.create_plate_box(
            name=f"RBS_TopBackingBar_{tid}_{rb.beam.label}_{end_tag}",
            tag=f"{rb.beam.label}_{end_tag}_RBS_BB",
            mat_key=mat_pl,
            origin_mm=_pt_rel(face_mm, 0.0, 0.5 * rb.d_mm - rb.tf_mm - 0.5 * bar_t),
            axis_z=u_in,
            ref_x=vx_in,
            size_x_mm=rb.bf_mm,
            size_y_mm=bar_t,
            extrude_z_mm=bar_w,
            pset_kv=(("ConnType", "RBS"), ("TypeID", tid), ("Part", "CJP_TopBackingBar")),
            rel_placement=storey_pl,
        )
    )
    stats.plates_count += 1
    return parts


def _build_tree_splice_end(
    w: IFC4StepWriter,
    rb: ResolvedBeam3D,
    res: Any,
    end_tag: str,
    storey_pl: int,
    storey_z_mm: float,
    include_bolts: bool,
    stats: RigidConnBuildStats,
) -> List[int]:
    """
    مدل‌سازی کامل سه‌بعدی اتصال درختی (TREE_SPLICE):
      - ورق برشی جان در بر ستون (Col Shear Tab)
      - در فاصله stub از بر ستون:
          • ورق‌های بیرونی بال بالا و پایین (width_top_mm × tp_top_mm × plate_total_length_mm)
          • ۴ ورق داخلی بال (۲ عدد زیر بال بالا و ۲ عدد روی بال پایین در دو طرف جان)
          • ۲ ورق وصله جان (چپ و راست جان تیر)
          • آرایش کامل پیچ‌های شش‌گوش دو سمت خط وصله روی هر دو بال و روی جان
    """
    parts: List[int] = []
    u_in, vx_in, vy_up, face_mm = _end_basis(rb, end_tag)
    fc = getattr(res, "flange_connection", None) or {}
    wc = getattr(res, "web_connection", None) or {}
    tid = getattr(res, "type_id", "") or "TREE"

    mat_fl = _plate_mat_key(fc.get("plate_steel", "ST37"))
    mat_wb = _plate_mat_key(wc.get("plate_steel", "ST37"))

    def _pt_rel(s_mm: float, x_w: float, y_up: float) -> Vec3:
        p = rb.point_from_end(end_tag, s_mm, x_w, y_up)
        return (p[0], p[1], p[2] - storey_z_mm)

    # ۱) ورق برشی جان در بر ستون (اتصال دستک به ستون)
    h_ctab = float(wc.get("col_shear_tab_height_mm", max(100.0, rb.d_mm - 2.0 * rb.tf_mm - 40.0)) or max(100.0, rb.d_mm - 2.0 * rb.tf_mm - 40.0))
    t_ctab = float(wc.get("col_shear_tab_thickness_mm", 10.0) or 10.0)
    if t_ctab >= 6.0:
        parts.append(
            w.create_plate_box(
                name=f"Tree_ColTab_{tid}_{rb.beam.label}_{end_tag}",
                tag=f"{rb.beam.label}_{end_tag}_TR_CT",
                mat_key=mat_wb,
                origin_mm=_pt_rel(face_mm, 0.5 * rb.tw_mm + 0.5 * t_ctab, 0.0),
                axis_z=u_in,
                ref_x=vx_in,
                size_x_mm=t_ctab,
                size_y_mm=h_ctab,
                extrude_z_mm=100.0,
                pset_kv=(("ConnType", "TREE_SPLICE"), ("TypeID", tid), ("Part", "StubColumnShearTab")),
                rel_placement=storey_pl,
            )
        )
        stats.plates_count += 1

    # محل خط مرکزی وصله درختی (حداکثر تا 42% طول خالص تیر برای جلوگیری از تداخل دو سر دهانه کوتاه)
    stub_mm = float(fc.get("stub_length_mm", 1000.0) or 1000.0)
    l_fl = max(240.0, float(fc.get("plate_total_length_mm", 520.0) or 520.0))
    s_center = face_mm + min(stub_mm, max(260.0, 0.36 * rb.length_net_mm))
    s_fl_start = max(face_mm + 40.0, s_center - 0.5 * l_fl)
    if s_fl_start + l_fl > rb.length_cc_mm - face_mm - 40.0:
        return parts

    tp_out = max(8.0, float(fc.get("tp_top_mm", 20.0) or 20.0))
    w_out = max(80.0, float(fc.get("width_top_mm", rb.bf_mm) or rb.bf_mm))
    tp_in = max(6.0, float(fc.get("tp_bottom_mm", 12.0) or 12.0))
    w_in_each = max(30.0, float(fc.get("width_bottom_each_mm", max(35.0, 0.5 * (rb.bf_mm - rb.tw_mm) - 16.0)) or 45.0))
    x_in_center = 0.5 * rb.tw_mm + 14.0 + 0.5 * w_in_each

    # ۲) ورق‌های بیرونی و داخلی وصله بال بالا و بال پایین (جمعاً ۶ ورق بال در هر وصله)
    for fl_lbl, sgn_y in (("Top", 1.0), ("Bot", -1.0)):
        # ورق بیرونی (روی بال بالا یا زیر بال پایین)
        y_out_c = sgn_y * (0.5 * rb.d_mm + 0.5 * tp_out)
        parts.append(
            w.create_plate_box(
                name=f"Tree_FlOut_{fl_lbl}_{tid}_{rb.beam.label}_{end_tag}",
                tag=f"{rb.beam.label}_{end_tag}_TR_FO{fl_lbl[0]}",
                mat_key=mat_fl,
                origin_mm=_pt_rel(s_fl_start, 0.0, y_out_c),
                axis_z=u_in,
                ref_x=vx_in,
                size_x_mm=w_out,
                size_y_mm=tp_out,
                extrude_z_mm=l_fl,
                pset_kv=(("ConnType", "TREE_SPLICE"), ("TypeID", tid), ("Part", f"FlangeOuterSplice_{fl_lbl}"), ("Thickness_mm", tp_out)),
                rel_placement=storey_pl,
            )
        )
        stats.plates_count += 1

        # دو ورق داخلی (چپ و راست جان تیر، زیر بال بالا یا روی بال پایین)
        y_in_c = sgn_y * (0.5 * rb.d_mm - rb.tf_mm - 0.5 * tp_in)
        for s_lbl, sx in (("L", 1.0), ("R", -1.0)):
            parts.append(
                w.create_plate_box(
                    name=f"Tree_FlIn_{fl_lbl}{s_lbl}_{tid}_{rb.beam.label}_{end_tag}",
                    tag=f"{rb.beam.label}_{end_tag}_TR_FI{fl_lbl[0]}{s_lbl}",
                    mat_key=mat_fl,
                    origin_mm=_pt_rel(s_fl_start, sx * x_in_center, y_in_c),
                    axis_z=u_in,
                    ref_x=vx_in,
                    size_x_mm=w_in_each,
                    size_y_mm=tp_in,
                    extrude_z_mm=l_fl,
                    pset_kv=(("ConnType", "TREE_SPLICE"), ("TypeID", tid), ("Part", f"FlangeInnerSplice_{fl_lbl}"), ("Thickness_mm", tp_in)),
                    rel_placement=storey_pl,
                )
            )
            stats.plates_count += 1

    # ۳) آرایش کامل پیچ‌های شش‌گوش وصله بال (دو طرف خط وصله × rows_per_side × ۲ ستون)
    if include_bolts:
        db_f = max(16.0, float(fc.get("bolt_diameter_mm", 22.0) or 22.0))
        n_rows_s = min(8, max(2, int(fc.get("rows_per_side", 4) or 4)))
        s_fl = max(2.6 * db_f, float(fc.get("spacing_s_mm", 70.0) or 70.0))
        le_fl = max(1.5 * db_f, float(fc.get("edge_le_mm", 40.0) or 40.0))
        gap_sp = 15.0
        grip_fl = tp_out + rb.tf_mm + tp_in
        b_mat_f = _bolt_mat_key(fc.get("bolt_grade", "10.9"))

        for fl_lbl, sgn_y in (("T", 1.0), ("B", -1.0)):
            y_grip_mid = sgn_y * (0.5 * rb.d_mm - 0.5 * rb.tf_mm + 0.5 * (tp_out - tp_in))
            for side_sgn, side_lbl in ((-1.0, "S"), (1.0, "B")):
                for ir in range(n_rows_s):
                    s_pos = s_center + side_sgn * (0.5 * gap_sp + le_fl + ir * s_fl)
                    if s_pos < s_fl_start + 15.0 or s_pos > s_fl_start + l_fl - 15.0:
                        continue
                    for sx_lbl, sx in (("L", 1.0), ("R", -1.0)):
                        parts.append(
                            w.create_realistic_bolt(
                                name=f"Tree_FlBolt_M{int(db_f)}_{tid}",
                                tag=f"{rb.beam.label}_{end_tag}_TFB_{fl_lbl}{side_lbl}{ir+1}{sx_lbl}",
                                mat_key=b_mat_f,
                                center_mm=_pt_rel(s_pos, sx * x_in_center, y_grip_mid),
                                axis_z=vy_up,
                                ref_x=u_in,
                                diam_mm=db_f,
                                grip_mm=grip_fl,
                                rel_placement=storey_pl,
                            )
                        )
                        stats.bolts_count += 1

    # ۴) دو ورق وصله جان (چپ و راست جان تیر) + پیچ‌های وصله جان
    tp_w = float(wc.get("splice_plate_thickness_mm", 10.0) or 10.0)
    hw_s = float(wc.get("splice_plate_height_mm", max(100.0, rb.d_mm - 2.0 * rb.tf_mm - 2.0 * tp_in - 30.0)) or 200.0)
    bw_tot = float(wc.get("splice_plate_total_width_mm", 220.0) or 220.0)
    if tp_w >= 6.0 and bw_tot >= 100.0:
        s_w_start = s_center - 0.5 * bw_tot
        for s_lbl, sx in (("L", 1.0), ("R", -1.0)):
            parts.append(
                w.create_plate_box(
                    name=f"Tree_WebSplice_{s_lbl}_{tid}_{rb.beam.label}_{end_tag}",
                    tag=f"{rb.beam.label}_{end_tag}_TR_WS{s_lbl}",
                    mat_key=mat_wb,
                    origin_mm=_pt_rel(s_w_start, sx * (0.5 * rb.tw_mm + 0.5 * tp_w), 0.0),
                    axis_z=u_in,
                    ref_x=vx_in,
                    size_x_mm=tp_w,
                    size_y_mm=hw_s,
                    extrude_z_mm=bw_tot,
                    pset_kv=(("ConnType", "TREE_SPLICE"), ("TypeID", tid), ("Part", "WebSplicePlate"), ("Thickness_mm", tp_w)),
                    rel_placement=storey_pl,
                )
            )
            stats.plates_count += 1

        if include_bolts:
            db_w = max(16.0, float(wc.get("bolt_diameter_mm", 20.0) or 20.0))
            cols_s = min(4, max(1, int(wc.get("bolt_cols_per_side", 1) or 1)))
            rows_s = min(10, max(2, int(wc.get("bolt_rows_per_side", 4) or 4)))
            sw = max(2.6 * db_w, float(wc.get("bolt_spacing_mm", 65.0) or 65.0))
            le_w = max(28.0, float(wc.get("bolt_edge_mm", 35.0) or 35.0))
            grip_w = rb.tw_mm + 2.0 * tp_w
            b_mat_w = _bolt_mat_key(wc.get("bolt_grade", "10.9"))
            span_y = min(hw_s - 2.0 * le_w, (rows_s - 1) * sw)
            step_y = span_y / max(1, rows_s - 1) if rows_s > 1 else 0.0

            for side_sgn, side_lbl in ((-1.0, "S"), (1.0, "B")):
                for ic in range(cols_s):
                    s_pos = s_center + side_sgn * (7.5 + le_w + ic * sw)
                    if s_pos < s_w_start + 15.0 or s_pos > s_w_start + bw_tot - 15.0:
                        continue
                    for ir in range(rows_s):
                        y_b = (ir - 0.5 * (rows_s - 1)) * step_y
                        parts.append(
                            w.create_realistic_bolt(
                                name=f"Tree_WebBolt_M{int(db_w)}_{tid}",
                                tag=f"{rb.beam.label}_{end_tag}_TWB_{side_lbl}{ic+1}_{ir+1}",
                                mat_key=b_mat_w,
                                center_mm=_pt_rel(s_pos, 0.0, y_b),
                                axis_z=vx_in,
                                ref_x=vy_up,
                                diam_mm=db_w,
                                grip_mm=grip_w,
                                rel_placement=storey_pl,
                            )
                        )
                        stats.bolts_count += 1
    return parts


def build_all_rigid_connections(
    w: IFC4StepWriter,
    resolved_beams: Dict[str, ResolvedBeam3D],
    rigid_by_beam: Dict[str, Any],
    storey_ids: Dict[str, int],
    storey_pls: Dict[str, int],
    storey_z: Dict[str, float],
    storey_elems: Dict[str, List[int]],
    include_bolts: bool = True,
) -> RigidConnBuildStats:
    """
    ساخت کامل اتصالات صلب سه‌بعدی (WFP / BFP / RBS / TREE_SPLICE) برای کل تیرهای گیردار در طبقات انتخاب‌شده.
    هر انتهای اتصال در یک IfcElementAssembly مستقل بسته‌بندی می‌شود.
    """
    stats = RigidConnBuildStats()
    if not rigid_by_beam:
        return stats

    for bnm, rb in resolved_beams.items():
        res = rigid_by_beam.get(bnm)
        if res is None:
            continue
        st = rb.story
        if st not in storey_ids:
            continue
        ct = (getattr(res, "conn_type", "") or "").upper()
        tid = getattr(res, "type_id", "") or ct
        spl = storey_pls[st]
        z_st = storey_z[st]

        for end_tag, eg in (("I", rb.end_i), ("J", rb.end_j)):
            # اتصال صلب فقط در انتهایی ساخته می‌شود که به ستون متصل است (یا انتهای غیرمفصلی)
            if eg.support_kind == "BEAM":
                continue
            ps = rb.beam.pin_status or "Fixed"
            if (end_tag == "I" and ps in ("Pinned-Pinned", "Pinned-Start")) or (
                end_tag == "J" and ps in ("Pinned-Pinned", "Pinned-End")
            ):
                continue

            if ct == "WFP":
                parts = _build_wfp_end(w, rb, res, end_tag, spl, z_st, stats)
            elif ct == "BFP":
                parts = _build_bfp_end(w, rb, res, end_tag, spl, z_st, include_bolts, stats)
            elif ct == "RBS":
                parts = _build_rbs_end(w, rb, res, end_tag, spl, z_st, include_bolts, stats)
            elif ct == "TREE_SPLICE":
                parts = _build_tree_splice_end(w, rb, res, end_tag, spl, z_st, include_bolts, stats)
            else:
                parts = []

            if parts:
                dcr = float(getattr(res, "max_dcr", 0.0) or 0.0)
                asm_id = w.create_assembly(
                    name=f"RigidConn_{ct}_{tid}_{rb.beam.label}_{end_tag}",
                    tag=f"{rb.beam.label}_{end_tag}_{tid}",
                    storey_pl=spl,
                    child_ids=parts,
                    pset_kv=(
                        ("ConnType", ct),
                        ("TypeID", tid),
                        ("Beam", f"{rb.beam.label} ({rb.beam.section_name})"),
                        ("End", end_tag),
                        ("Ductility", str(getattr(res, "ductility", "SMF"))),
                        ("MaxDCR", round(dcr, 3)),
                        ("PartsCount", len(parts)),
                    ),
                )
                storey_elems[st].append(asm_id)
                stats.assemblies_count += 1

    return stats
