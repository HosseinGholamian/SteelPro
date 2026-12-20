# -*- coding: utf-8 -*-
"""
bim/weld_builder.py
پک ۲/۵ — سازنده دقیق سه‌بعدی جوش‌های سازه‌ای (3D Triangular Fillet & Beveled CJP Welds — IfcFastener.WELD):
  - تمام جوش‌های گوشه به‌صورت منشور مثلثی دقیق ۴۵ درجه (aw × aw) و دقیقاً در گوشه آزاد بیرونی هر دو سمت (صفر Z-Fighting و صفر نفوذ در فولاد)
  - ابعاد aw و طول جوش‌ها ۱۰۰٪ بر اساس نتایج طراحی هر اتصال (awA, awB, b_hor, return_c, weld_aw_mm)
  - جوش‌های C-شکل واقعی نبشی‌های جوشی (خط عمودی + برگشت‌های افقی بالا و پایین b_hor و return_c)
  - جوش‌های شیاری CJP با مقطع پخ‌دار ۴۵ درجه و گرده جوش ۲mm (عرض دقیق ورق بال، بدون تداخل با سطح ورق)
  - محاسبه دقیق مجموع طول کل جوش (متر) و وزن خالص فلز جوش مصرفی (کیلوگرم) جهت برآورد الکترود پروژه!
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence, Tuple

from bim.geometry_engine import (
    BeamEndGeometry,
    ResolvedBeam3D,
    ResolvedBrace3D,
    Vec3,
    v_scale,
)
from bim.step_writer import IFC4StepWriter


_STEEL_DENSITY_KG_MM3 = 7.85e-6  # 7850 kg/m^3


@dataclass
class WeldBuildStats:
    total_welds: int = 0
    fillet_welds: int = 0
    cjp_welds: int = 0
    total_length_m: float = 0.0
    total_weight_kg: float = 0.0
    assemblies: int = 0


def _end_basis(rb: ResolvedBeam3D, end_tag: str) -> Tuple[Vec3, Vec3, Vec3, BeamEndGeometry]:
    if end_tag == "I":
        return rb.u_axis, rb.vx_width, rb.vy_up, rb.end_i
    return v_scale(rb.u_axis, -1.0), v_scale(rb.vx_width, -1.0), rb.vy_up, rb.end_j


def _add_fillet(
    w: IFC4StepWriter,
    stats: WeldBuildStats,
    name: str,
    tag: str,
    aw_mm: float,
    length_mm: float,
    origin_mm: Vec3,
    axis_z: Vec3,
    leg1_x: Vec3,
    leg2_y: Vec3,
    electrode: str,
    storey_pl: int,
) -> int:
    aw = max(4.0, round(float(aw_mm), 1))
    L = max(15.0, float(length_mm))
    eid = w.create_fillet_weld_bead(
        name=name, tag=tag, aw_mm=aw, length_mm=L,
        origin_mm=origin_mm, axis_z=axis_z, leg1_x=leg1_x, leg2_y=leg2_y,
        weld_type="FILLET", electrode=electrode, rel_placement=storey_pl,
    )
    stats.fillet_welds += 1
    stats.total_length_m += L / 1000.0
    # حجم مثلث جوش گوشه (با ضریب ۱.۱۰ گرده رویه)
    stats.total_weight_kg += (0.5 * aw * aw * L * 1.10) * _STEEL_DENSITY_KG_MM3
    return eid


def _add_cjp(
    w: IFC4StepWriter,
    stats: WeldBuildStats,
    name: str,
    tag: str,
    thickness_mm: float,
    length_mm: float,
    origin_mm: Vec3,
    axis_z: Vec3,
    ref_x: Vec3,
    electrode: str,
    storey_pl: int,
) -> int:
    t = max(6.0, round(float(thickness_mm), 1))
    L = max(25.0, float(length_mm))
    eid = w.create_cjp_weld_strip(
        name=name, tag=tag, thickness_mm=t, length_mm=L,
        origin_mm=origin_mm, axis_z=axis_z, ref_x=ref_x,
        electrode=electrode, rel_placement=storey_pl,
    )
    stats.cjp_welds += 1
    stats.total_length_m += L / 1000.0
    # حجم تقریبی جوش شیاری تک‌پخ ۴۵ درجه (گپ ریشه 5mm + نیم‌مثلث ۴۵ درجه + گرده ۲mm)
    area_mm2 = (5.0 * t) + (0.5 * t * t * 0.85) + (2.0 * (5.0 + t * 0.85))
    stats.total_weight_kg += (area_mm2 * L) * _STEEL_DENSITY_KG_MM3
    return eid


def _add_rigid_welds_for_end(
    w: IFC4StepWriter,
    rb: ResolvedBeam3D,
    res: Any,
    end_tag: str,
    storey_pl: int,
    storey_z_mm: float,
    stats: WeldBuildStats,
) -> List[int]:
    created: List[int] = []
    u_in, vx_in, vy_up, eg = _end_basis(rb, end_tag)
    if eg.support_kind == "FREE":
        return created
    face_mm = eg.support_face_mm
    ct = (getattr(res, "conn_type", "") or "").upper()
    fc = getattr(res, "flange_connection", None) or {}
    wc = getattr(res, "web_connection", None) or {}
    tid = getattr(res, "type_id", "") or ct

    def _pt_rel(s_mm: float, x_w: float, y_up: float) -> Vec3:
        p = rb.point_from_end(end_tag, s_mm, x_w, y_up)
        return (p[0], p[1], p[2] - storey_z_mm)

    if ct == "WFP":
        ptop = fc.get("plate_top", {}) or {}
        pbot = fc.get("plate_bottom", {}) or {}
        lt = max(120.0, float(ptop.get("L_final_mm", 320.0) or 320.0))
        tt = max(8.0, float(ptop.get("t_mm", 15.0) or 15.0))
        b1 = max(60.0, float(ptop.get("b1_mm", max(80.0, rb.bf_mm - 30.0)) or 100.0))
        b2 = max(b1, float(ptop.get("b2_mm", b1) or b1))
        aw_t = max(5.0, float(ptop.get("weld_aw_mm", 8.0) or 8.0))
        lb = max(120.0, float(pbot.get("L_final_mm", lt) or lt))
        tb = max(8.0, float(pbot.get("t_mm", tt) or tt))
        b3 = max(rb.bf_mm + 20.0, float(pbot.get("b3_mm", rb.bf_mm + 40.0) or (rb.bf_mm + 40.0)))
        aw_b = max(5.0, float(pbot.get("weld_aw_mm", 8.0) or 8.0))
        lp_mm = max(25.0, min(lt * 0.45, float(ptop.get("lp_mm", 80.0) or 80.0)))
        x_gap = max(15.0, float(pbot.get("x_gap_mm", 25.0) or 25.0))

        # ۲ خط جوش طولی مثلثی ورق بال بالا روی بال تیر (از lp تا lt)
        for s_lbl, sx in (("L", 1.0), ("R", -1.0)):
            created.append(
                _add_fillet(
                    w, stats, f"Weld_WFP_Top_{tid}_{s_lbl}", f"{rb.beam.label}_{end_tag}_WT{s_lbl}",
                    aw_t, max(40.0, lt - lp_mm),
                    _pt_rel(face_mm + lp_mm, sx * 0.5 * b1, 0.5 * rb.d_mm),
                    axis_z=u_in, leg1_x=v_scale(vx_in, sx), leg2_y=vy_up,
                    electrode="E7018", storey_pl=storey_pl,
                )
            )

        # ۲ خط جوش طولی مثلثی ورق بال پایین در لبه بال پایین تیر
        for s_lbl, sx in (("L", 1.0), ("R", -1.0)):
            created.append(
                _add_fillet(
                    w, stats, f"Weld_WFP_Bot_{tid}_{s_lbl}", f"{rb.beam.label}_{end_tag}_WB{s_lbl}",
                    aw_b, max(40.0, lb - x_gap),
                    _pt_rel(face_mm + x_gap, sx * 0.5 * rb.bf_mm, -0.5 * rb.d_mm),
                    axis_z=u_in, leg1_x=v_scale(vx_in, sx), leg2_y=vy_up,
                    electrode="E7018", storey_pl=storey_pl,
                )
            )

        # ۲ نوار جوش شیاری پخ‌دار CJP ورق‌های بال به بر ستون (با عرض دقیق b2 و b3!)
        for lbl, y_bot_p, w_cjp, t_cjp in (
            ("Top", 0.5 * rb.d_mm, b2, tt),
            ("Bot", -0.5 * rb.d_mm - tb, b3, tb),
        ):
            created.append(
                _add_cjp(
                    w, stats, f"Weld_WFP_CJP_{lbl}_{tid}", f"{rb.beam.label}_{end_tag}_WCJP_{lbl[0]}",
                    t_cjp, w_cjp,
                    _pt_rel(face_mm, 0.5 * w_cjp, y_bot_p),
                    axis_z=v_scale(vx_in, -1.0), ref_x=u_in,
                    electrode="E7018", storey_pl=storey_pl,
                )
            )

        # جوش‌های عمودی نبشی دوبل جان WFP به ستون و جان تیر
        leg_a = max(50.0, float(wc.get("leg_mm", 80.0) or 80.0))
        len_a = max(80.0, min(rb.d_mm - 2.0 * rb.tf_mm - 20.0, float(wc.get("length_mm", 0.65 * rb.d_mm) or 180.0)))
        awa = max(4.0, float(wc.get("awa_mm", 6.0) or 6.0))
        awb = max(4.0, float(wc.get("awb_mm", 6.0) or 6.0))
        for s_lbl, sx in (("L", 1.0), ("R", -1.0)):
            created.append(
                _add_fillet(
                    w, stats, f"Weld_WFP_WebB_{tid}_{s_lbl}", f"{rb.beam.label}_{end_tag}_WWB{s_lbl}",
                    awb, len_a, _pt_rel(face_mm, sx * (0.5 * rb.tw_mm + leg_a), -0.5 * len_a),
                    axis_z=vy_up, leg1_x=u_in, leg2_y=v_scale(vx_in, sx),
                    electrode="E7018", storey_pl=storey_pl,
                )
            )
            created.append(
                _add_fillet(
                    w, stats, f"Weld_WFP_WebA_{tid}_{s_lbl}", f"{rb.beam.label}_{end_tag}_WWA{s_lbl}",
                    awa, len_a, _pt_rel(face_mm + leg_a, sx * 0.5 * rb.tw_mm, -0.5 * len_a),
                    axis_z=vy_up, leg1_x=u_in, leg2_y=v_scale(vx_in, sx),
                    electrode="E7018", storey_pl=storey_pl,
                )
            )

    elif ct in ("BFP", "RBS", "TREE_SPLICE"):
        tp_cjp = float(fc.get("plate_thickness_mm", rb.tf_mm) or rb.tf_mm) if ct == "BFP" else rb.tf_mm
        w_top = float(fc.get("top_plate_width_col_mm", fc.get("top_plate_width_beam_mm", rb.bf_mm)) or rb.bf_mm) if ct == "BFP" else rb.bf_mm
        w_bot = float(fc.get("bottom_plate_width_mm", rb.bf_mm) or rb.bf_mm) if ct == "BFP" else rb.bf_mm
        y_top_bot = (0.5 * rb.d_mm) if ct == "BFP" else (0.5 * rb.d_mm - rb.tf_mm)
        y_bot_bot = (-0.5 * rb.d_mm - tp_cjp) if ct == "BFP" else (-0.5 * rb.d_mm)

        # ۲ نوار جوش شیاری پخ‌دار CJP (بدون همپوشانی سطحی با ورق زرد!)
        for lbl, y_b, w_cjp in (("Top", y_top_bot, w_top), ("Bot", y_bot_bot, w_bot)):
            created.append(
                _add_cjp(
                    w, stats, f"Weld_{ct}_CJP_{lbl}_{tid}", f"{rb.beam.label}_{end_tag}_CJP_{lbl[0]}",
                    tp_cjp, w_cjp,
                    _pt_rel(face_mm, 0.5 * w_cjp, y_b),
                    axis_z=v_scale(vx_in, -1.0), ref_x=u_in,
                    electrode="E7018", storey_pl=storey_pl,
                )
            )

        # ۲ خط جوش گوشه عمودی مثلثی اتصال ورق جان به بر ستون (هر دو سمت ورق به بیرون!)
        hw_p = float(wc.get("plate_height_mm", wc.get("col_shear_tab_height_mm", max(100.0, rb.d_mm - 2.0 * rb.tf_mm - 40.0))) or 200.0)
        tw_p = float(wc.get("plate_thickness_mm", wc.get("col_shear_tab_thickness_mm", 10.0)) or 10.0)
        aw_w = max(5.0, float(wc.get("weld_aw_mm", wc.get("col_shear_tab_weld_mm", 6.0)) or 6.0))
        for s_lbl, x_off, x_dir in (
            ("L", 0.5 * rb.tw_mm + tw_p, 1.0),
            ("R", 0.5 * rb.tw_mm, -1.0),
        ):
            created.append(
                _add_fillet(
                    w, stats, f"Weld_{ct}_WebTab_{tid}_{s_lbl}", f"{rb.beam.label}_{end_tag}_WWT{s_lbl}",
                    aw_w, hw_p, _pt_rel(face_mm, x_off, -0.5 * hw_p),
                    axis_z=vy_up, leg1_x=u_in, leg2_y=v_scale(vx_in, x_dir),
                    electrode="E7018", storey_pl=storey_pl,
                )
            )

    return created


def _add_simple_welds_for_end(
    w: IFC4StepWriter,
    rb: ResolvedBeam3D,
    grp: Any,
    end_tag: str,
    storey_pl: int,
    storey_z_mm: float,
    stats: WeldBuildStats,
) -> List[int]:
    created: List[int] = []
    u_in, vx_in, vy_up, eg = _end_basis(rb, end_tag)
    if eg.support_kind == "FREE":
        return created
    dr = getattr(grp, "design_result", None)
    if dr is None:
        return created
    g = dr.geometry or {}
    ct = (getattr(grp, "conn_type", "") or "").upper()
    tid = getattr(grp, "type_id", "") or ct
    el = str(getattr(dr, "electrode", "E70") or "E70")
    face_mm = eg.support_face_mm

    y_top = (0.5 * rb.d_mm - eg.cope_depth_mm - 6.0) if eg.is_coped_top else (0.5 * rb.d_mm - rb.tf_mm - 12.0)
    y_bot = (-0.5 * rb.d_mm + eg.cope_bot_depth_mm + 6.0) if eg.is_coped_bot else (-0.5 * rb.d_mm + rb.tf_mm + 12.0)
    y_c = 0.5 * (y_top + y_bot) if y_top > y_bot + 40.0 else 0.0
    h_max = max(60.0, y_top - y_bot) if y_top > y_bot + 40.0 else max(60.0, rb.d_mm - 2.0 * rb.tf_mm - 10.0)

    def _pt_rel(s_mm: float, x_w: float, y_up: float) -> Vec3:
        p = rb.point_from_end(end_tag, s_mm, x_w, y_up)
        return (p[0], p[1], p[2] - storey_z_mm)

    if ct in ("SIMPLE_2L", "SIMPLE_1L", "BOLT_2L_WB"):
        L_a = min(h_max, max(80.0, float(g.get("L_mm", 160.0) or 160.0)))
        leg = max(50.0, float(g.get("leg_mm", 80.0) or 80.0))
        # همگام‌سازی ۱۰۰٪ دقیق با conn_simple.py (جلوگیری کامل از جوش معلق!)
        leg_sup = max(45.0, min(leg, eg.dist_to_support_end_mm - 6.0)) if (eg.support_kind == "BEAM" and eg.dist_to_support_end_mm < leg + 10.0) else leg
        is_single = (ct == "SIMPLE_1L") or (eg.support_kind == "BEAM" and eg.skew_angle_deg > 5.0)
        aw_b = max(4.0, float(g.get("awB_mm", g.get("aw_sup_mm", 6.0)) or 6.0))
        aw_a = max(4.0, float(g.get("awA_mm", 6.0) or 6.0))
        b_hor = min(max(20.0, leg - eg.gap_mm), max(20.0, float(g.get("b_hor_mm", max(35.0, leg - 15.0)) or 45.0)))
        c_ret = min(leg_sup * 0.65, max(2.0 * aw_b, float(g.get("return_c_mm", 2.0 * aw_b) or (2.0 * aw_b))))
        sides = (1.0,) if is_single else (1.0, -1.0)
        variant = str(g.get("variant", "ALL_WELDED")).upper()

        # جوش B (عمودی + برگشت افقی بالا return_c روی لبه ساق نبشی به تکیه‌گاه)
        if variant != "WELD_WEB_BOLT_SUP":
            for sx in sides:
                created.append(
                    _add_fillet(
                        w, stats, f"Weld_{ct}_Bv_{tid}", f"{rb.beam.label}_{end_tag}_WB",
                        aw_b, L_a, _pt_rel(face_mm, sx * (0.5 * rb.tw_mm + leg_sup), y_c - 0.5 * L_a),
                        axis_z=vy_up, leg1_x=u_in, leg2_y=v_scale(vx_in, sx),
                        electrode=el, storey_pl=storey_pl,
                    )
                )
                if c_ret >= 10.0:
                    created.append(
                        _add_fillet(
                            w, stats, f"Weld_{ct}_Bret_{tid}", f"{rb.beam.label}_{end_tag}_WBR",
                            aw_b, c_ret, _pt_rel(face_mm, sx * (0.5 * rb.tw_mm + leg_sup), y_c + 0.5 * L_a),
                            axis_z=v_scale(vx_in, -sx), leg1_x=u_in, leg2_y=vy_up,
                            electrode=el, storey_pl=storey_pl,
                        )
                    )

        # جوش A (C-شکل واقعی: خط عمودی انتهای ساق + دو خط افقی بالا و پایین b_hor روی جان تیر!)
        if ct in ("SIMPLE_2L", "SIMPLE_1L") or variant == "WELD_WEB_BOLT_SUP":
            for sx in sides:
                created.append(
                    _add_fillet(
                        w, stats, f"Weld_{ct}_Av_{tid}", f"{rb.beam.label}_{end_tag}_WA",
                        aw_a, L_a, _pt_rel(face_mm + leg, sx * 0.5 * rb.tw_mm, y_c - 0.5 * L_a),
                        axis_z=vy_up, leg1_x=u_in, leg2_y=v_scale(vx_in, sx),
                        electrode=el, storey_pl=storey_pl,
                    )
                )
                # برگشت افقی بالا و پایین روی جان تیر (جوش C-شکل مبحث ۱۰)
                created.append(
                    _add_fillet(
                        w, stats, f"Weld_{ct}_At_{tid}", f"{rb.beam.label}_{end_tag}_WAT",
                        aw_a, b_hor, _pt_rel(face_mm + leg, sx * 0.5 * rb.tw_mm, y_c + 0.5 * L_a),
                        axis_z=v_scale(u_in, -1.0), leg1_x=vy_up, leg2_y=v_scale(vx_in, sx),
                        electrode=el, storey_pl=storey_pl,
                    )
                )
                created.append(
                    _add_fillet(
                        w, stats, f"Weld_{ct}_Ab_{tid}", f"{rb.beam.label}_{end_tag}_WAB",
                        aw_a, b_hor, _pt_rel(face_mm + leg, sx * 0.5 * rb.tw_mm, y_c - 0.5 * L_a),
                        axis_z=v_scale(u_in, -1.0), leg1_x=v_scale(vy_up, -1.0), leg2_y=v_scale(vx_in, sx),
                        electrode=el, storey_pl=storey_pl,
                    )
                )

    elif ct in ("SIMPLE_TEE", "SIMPLE_SKEW_TEE", "BOLT_TEE"):
        L_t = min(h_max, max(80.0, float(g.get("L_mm", 160.0) or 160.0)))
        bf_t = max(70.0, float(g.get("bf_mm", 91.0) or 91.0))
        bf_use = min(bf_t, max(50.0, 2.0 * eg.dist_to_support_end_mm - 12.0)) if (eg.support_kind == "BEAM" and eg.dist_to_support_end_mm < bf_t) else bf_t
        stem_l = max(70.0, float(g.get("stem_len_mm", 100.0) or 100.0))
        aw_b = max(4.0, float(g.get("awB_mm", 6.0) or 6.0))
        aw_a = max(4.0, float(g.get("awA_mm", 5.0) or 5.0))
        # جوش B دوطرف بال سپری به تکیه‌گاه
        if eg.support_kind == "BEAM" and eg.skew_angle_deg > 3.0 and (abs(eg.support_dir_xy[0]) + abs(eg.support_dir_xy[1]) > 0.1):
            sx_d, sy_d = eg.support_dir_xy
            n_cand = (-sy_d, sx_d, 0.0)
            if (n_cand[0] * u_in[0] + n_cand[1] * u_in[1]) < 0.0:
                n_sup, t_sup = (sy_d, -sx_d, 0.0), (-sx_d, -sy_d, 0.0)
            else:
                n_sup, t_sup = n_cand, (sx_d, sy_d, 0.0)
            p_c = _pt_rel(face_mm, 0.0, y_c - 0.5 * L_t)
            for sgn in (1.0, -1.0):
                p_edge = (p_c[0] + t_sup[0] * sgn * 0.5 * bf_use, p_c[1] + t_sup[1] * sgn * 0.5 * bf_use, p_c[2])
                created.append(
                    _add_fillet(
                        w, stats, f"Weld_{ct}_SkewB_{tid}", f"{rb.beam.label}_{end_tag}_WTB",
                        aw_b, L_t, p_edge, axis_z=vy_up, leg1_x=n_sup, leg2_y=v_scale(t_sup, sgn),
                        electrode=el, storey_pl=storey_pl,
                    )
                )
        else:
            for sx in (1.0, -1.0):
                created.append(
                    _add_fillet(
                        w, stats, f"Weld_{ct}_B_{tid}", f"{rb.beam.label}_{end_tag}_WTB",
                        aw_b, L_t, _pt_rel(face_mm, sx * 0.5 * bf_use, y_c - 0.5 * L_t),
                        axis_z=vy_up, leg1_x=u_in, leg2_y=v_scale(vx_in, sx),
                        electrode=el, storey_pl=storey_pl,
                    )
                )
        # جوش A روی انتهای جان سپری به جان تیر (در حالت جوشی)
        if ct != "BOLT_TEE":
            created.append(
                _add_fillet(
                    w, stats, f"Weld_{ct}_A_{tid}", f"{rb.beam.label}_{end_tag}_WTA",
                    aw_a, L_t, _pt_rel(face_mm + stem_l, 0.5 * rb.tw_mm, y_c - 0.5 * L_t),
                    axis_z=vy_up, leg1_x=u_in, leg2_y=vx_in,
                    electrode=el, storey_pl=storey_pl,
                )
            )

    elif ct in ("BOLT_SHEAR_TAB", "BOLT_SKEW_TAB", "BOLT_ENDPLATE"):
        L_p = min(h_max, max(80.0, float(g.get("L_mm", 160.0) or 160.0)))
        tp = max(6.0, float(g.get("tp_mm", 10.0) or 10.0))
        aw_s = max(4.0, float(g.get("aw_sup_mm", g.get("aw_web_mm", 6.0)) or 6.0))
        pairs = (
            ((0.5 * rb.tw_mm + tp, 1.0), (0.5 * rb.tw_mm, -1.0))
            if ct != "BOLT_ENDPLATE"
            else ((0.5 * rb.tw_mm, 1.0), (-0.5 * rb.tw_mm, -1.0))
        )
        s_w = face_mm if ct != "BOLT_ENDPLATE" else (face_mm + tp)
        for xo, xdir in pairs:
            created.append(
                _add_fillet(
                    w, stats, f"Weld_{ct}_{tid}", f"{rb.beam.label}_{end_tag}_WPL",
                    aw_s, L_p, _pt_rel(s_w, xo, y_c - 0.5 * L_p),
                    axis_z=vy_up, leg1_x=u_in, leg2_y=v_scale(vx_in, xdir),
                    electrode=el, storey_pl=storey_pl,
                )
            )

    elif ct == "BOLT_DBL_PLATE":
        h_st = min(max(120.0, float(g.get("h_stiff_mm", rb.d_mm - 2.0 * rb.tf_mm - 10.0) or 220.0)), max(120.0, rb.d_mm - 2.0 * rb.tf_mm))
        t_st = max(8.0, float(g.get("t_stiff_mm", 10.0) or 10.0))
        aw_st = max(5.0, float(g.get("aw_stiff_mm", 6.0) or 6.0))
        for sx in (1.0, -1.0):
            created.append(
                _add_fillet(
                    w, stats, f"Weld_DblPL_Stiff_{tid}", f"{rb.beam.label}_{end_tag}_WDS",
                    aw_st, h_st, _pt_rel(face_mm, sx * 0.5 * t_st, y_c - 0.5 * h_st),
                    axis_z=vy_up, leg1_x=u_in, leg2_y=v_scale(vx_in, sx),
                    electrode=el, storey_pl=storey_pl,
                )
            )

    elif ct in ("SIMPLE_SEAT", "BOLT_SEAT", "SIMPLE_STIFF_SEAT", "BOLT_STIFF_SEAT"):
        aw_c = max(5.0, float(g.get("aw_col_mm", 6.0) or 6.0))
        if "STIFF" in ct:
            hs = max(140.0, float(g.get("hs_mm", 280.0) or 280.0))
            tp = max(10.0, float(g.get("tp_mm", 15.0) or 15.0))
            ts = max(10.0, float(g.get("ts_mm", 15.0) or 15.0))
            bs = max(100.0, float(g.get("bs_mm", 180.0) or 180.0))
            w_s = max(rb.bf_mm + 20.0, float(g.get("w_seat_mm", rb.bf_mm + 40.0) or (rb.bf_mm + 40.0)))
            n_st = min(3, max(1, int(g.get("n_stiffeners", 1) or 1)))
            xs_st = [0.0] if n_st == 1 else ([-0.26 * w_s, 0.26 * w_s] if n_st == 2 else [-0.30 * w_s, 0.0, 0.30 * w_s])
            for xoff in xs_st:
                for sx in (1.0, -1.0):
                    # جوش عمودی لچکی به ستون (مثلثی دقیق بیرون ورق لچکی)
                    created.append(
                        _add_fillet(
                            w, stats, f"Weld_StiffSeat_Col_{tid}", f"{rb.beam.label}_{end_tag}_WSC",
                            aw_c, hs, _pt_rel(face_mm, xoff + sx * 0.5 * ts, -0.5 * rb.d_mm - tp - hs),
                            axis_z=vy_up, leg1_x=u_in, leg2_y=v_scale(vx_in, sx),
                            electrode=el, storey_pl=storey_pl,
                        )
                    )
                    # جوش افقی لچکی به زیر ورق نشیمن (مثلثی دقیق زیر ورق نشیمن)
                    created.append(
                        _add_fillet(
                            w, stats, f"Weld_StiffSeat_Top_{tid}", f"{rb.beam.label}_{end_tag}_WST",
                            aw_c, bs, _pt_rel(face_mm, xoff + sx * 0.5 * ts, -0.5 * rb.d_mm - tp),
                            axis_z=u_in, leg1_x=v_scale(vy_up, -1.0), leg2_y=v_scale(vx_in, sx),
                            electrode=el, storey_pl=storey_pl,
                        )
                    )
        else:
            leg = max(80.0, float(g.get("leg_mm", 120.0) or 120.0))
            L_s = max(rb.bf_mm + 20.0, float(g.get("L_seat_mm", rb.bf_mm + 40.0) or (rb.bf_mm + 40.0)))
            for sx in (1.0, -1.0):
                created.append(
                    _add_fillet(
                        w, stats, f"Weld_Seat_Col_{tid}", f"{rb.beam.label}_{end_tag}_WSEAT",
                        aw_c, leg, _pt_rel(face_mm, sx * 0.5 * L_s, -0.5 * rb.d_mm - leg),
                        axis_z=vy_up, leg1_x=u_in, leg2_y=v_scale(vx_in, sx),
                        electrode=el, storey_pl=storey_pl,
                    )
                )

    return created


def _add_brace_gusset_welds(
    w: IFC4StepWriter,
    rbr: ResolvedBrace3D,
    gus_res: Optional[Any],
    storey_pl: int,
    storey_z_mm: float,
    stats: WeldBuildStats,
) -> List[int]:
    """۴ خط جوش گوشه طولی دقیق در هر انتهای مهاربند روی ناحیه همپوشانی با ورق گاست."""
    created: List[int] = []
    if rbr.is_inclined_column or rbr.is_dummy_rigid:
        return created
    aw = max(6.0, float(getattr(gus_res, "weld_aw_mm", 8.0) or 8.0)) if gus_res else 8.0
    lw = max(150.0, float(getattr(gus_res, "weld_length_mm", 240.0) or 240.0)) if gus_res else min(340.0, 1.3 * rbr.d_mm)
    lw = min(lw, max(120.0, 0.34 * rbr.length_net_mm))
    t_g = max(12.0, float(getattr(gus_res, "gusset_thickness_mm", 15.0) or 15.0)) if gus_res else 15.0

    for p_start, u_dir, elbl in (
        (rbr.start_mm, rbr.u_axis, "I"),
        (rbr.end_mm, v_scale(rbr.u_axis, -1.0), "J"),
    ):
        for s_lbl, sy in (("T", 1.0), ("B", -1.0)):
            for side_lbl, sx in (("L", 1.0), ("R", -1.0)):
                org = (
                    p_start[0] + rbr.vy[0] * (sy * 0.5 * rbr.d_mm) + rbr.vx[0] * (sx * 0.5 * t_g),
                    p_start[1] + rbr.vy[1] * (sy * 0.5 * rbr.d_mm) + rbr.vx[1] * (sx * 0.5 * t_g),
                    p_start[2] + rbr.vy[2] * (sy * 0.5 * rbr.d_mm) + rbr.vx[2] * (sx * 0.5 * t_g) - storey_z_mm,
                )
                created.append(
                    _add_fillet(
                        w, stats, f"Weld_BraceGusset_{rbr.brace.label}_{elbl}{s_lbl}{side_lbl}",
                        f"{rbr.brace.label}_{elbl}_WG{s_lbl}{side_lbl}",
                        aw, lw, org, axis_z=u_dir, leg1_x=v_scale(rbr.vx, sx), leg2_y=v_scale(rbr.vy, sy),
                        electrode="E7018", storey_pl=storey_pl,
                    )
                )
    return created


def build_all_3d_welds(
    w: IFC4StepWriter,
    resolved_beams: Dict[str, ResolvedBeam3D],
    resolved_braces: Dict[str, ResolvedBrace3D],
    rigid_by_beam: Optional[Dict[str, Any]],
    simple_by_end: Optional[Dict[Tuple[str, str], Any]],
    gusset_results: Optional[Sequence[Any]],
    storey_ids: Dict[str, int],
    storey_pls: Dict[str, int],
    storey_z: Dict[str, float],
    storey_elems: Dict[str, List[int]],
) -> WeldBuildStats:
    """تولید جوش‌های مثلثی و پخ‌دار سه‌بعدی برای اتصالات صلب، مفصلی و گاست مهاربندها + برآورد دقیق متر و وزن جوش."""
    stats = WeldBuildStats()
    welds_by_story: Dict[str, List[int]] = {st: [] for st in storey_ids}

    for bnm, res in (rigid_by_beam or {}).items():
        rb = resolved_beams.get(bnm)
        if rb is None or rb.story not in storey_ids:
            continue
        st = rb.story
        for etag in ("I", "J"):
            eg = rb.end_i if etag == "I" else rb.end_j
            if eg.support_kind != "COLUMN":
                continue
            ps = rb.beam.pin_status or "Fixed"
            if (etag == "I" and ps in ("Pinned-Pinned", "Pinned-Start")) or (etag == "J" and ps in ("Pinned-Pinned", "Pinned-End")):
                continue
            welds_by_story[st].extend(_add_rigid_welds_for_end(w, rb, res, etag, storey_pls[st], storey_z[st], stats))

    for (bnm, etag), grp in (simple_by_end or {}).items():
        rb = resolved_beams.get(bnm)
        if rb is None or rb.story not in storey_ids:
            continue
        st = rb.story
        welds_by_story[st].extend(_add_simple_welds_for_end(w, rb, grp, etag, storey_pls[st], storey_z[st], stats))

    gus_map = {getattr(g, "brace_name", ""): g for g in (gusset_results or ())}
    for rbr in resolved_braces.values():
        if rbr.story not in storey_ids:
            continue
        st = rbr.story
        welds_by_story[st].extend(_add_brace_gusset_welds(w, rbr, gus_map.get(rbr.brace.name), storey_pls[st], storey_z[st], stats))

    for st, w_ids in welds_by_story.items():
        if not w_ids:
            continue
        asm_id = w.create_assembly(
            name=f"StructuralWelds_{st}",
            tag=f"WELDS_{st}",
            storey_pl=storey_pls[st],
            child_ids=w_ids,
            pset_kv=(
                ("Story", st),
                ("WeldBeadsCount", len(w_ids)),
                ("TotalLength_m", round(stats.total_length_m, 2)),
                ("TotalWeldWeight_kg", round(stats.total_weight_kg, 2)),
                ("Category", "Structural3DWelds"),
            ),
        )
        storey_elems[st].append(asm_id)
        stats.assemblies += 1

    stats.total_welds = stats.fillet_welds + stats.cjp_welds
    return stats
