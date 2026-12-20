# -*- coding: utf-8 -*-
"""
bim/weld_builder.py
پک ۲ — سازنده سه‌بعدی جوش‌های سازه‌ای (3D Fillet & CJP Welds — IfcFastener.WELD) در استاندارد IFC4:
  - تولید منشورهای مثلثی واقعی جوش گوشه (به بعد دقیق aw_mm × aw_mm × طول جوش) و نوار جوش نفوذی کامل (CJP)
  - متریال متمایز WELD_BEAD (نارنجی-مسی فلزی) با خواص Pset_SteelConnPro_Weld (نوع جوش، بعد aw، طول، الکترود)
  - پوشش کامل اتصالات:
      ۱) اتصالات صلب: جوش‌های طولی و CJP بال‌های WFP/BFP/RBS/TREE_SPLICE + جوش‌های ورق/نبشی جان به ستون
      ۲) اتصالات مفصلی جوشی و پیچی: جوش‌های A و B نبشی‌ها (2L/1L)، سپری (TEE)، ورق تکی (SHEAR_TAB)،
         ورق انتهایی (ENDPLATE)، سخت‌کننده دوورقه (DBL_PLATE) و جوش‌های عمودی/افقی نشیمن (SEAT / STIFF_SEAT)
      ۳) مهاربندها: ۴ خط جوش طولی همپوشانی مهاربند به ورق گاست در هر دو انتها
  - گروه‌بندی تمیز تمام جوش‌های هر طبقه در یک IfcElementAssembly (جهت روشن/خاموش کردن یکجا در Tekla و Revit)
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
    v_add,
    v_scale,
)
from bim.step_writer import IFC4StepWriter


@dataclass
class WeldBuildStats:
    total_welds: int = 0
    fillet_welds: int = 0
    cjp_welds: int = 0
    assemblies: int = 0


def _end_basis(rb: ResolvedBeam3D, end_tag: str) -> Tuple[Vec3, Vec3, Vec3, BeamEndGeometry]:
    if end_tag == "I":
        return rb.u_axis, rb.vx_width, rb.vy_up, rb.end_i
    return v_scale(rb.u_axis, -1.0), v_scale(rb.vx_width, -1.0), rb.vy_up, rb.end_j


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
        aw_t = max(5.0, float(ptop.get("weld_aw_mm", 8.0) or 8.0))
        lb = max(120.0, float(pbot.get("L_final_mm", lt) or lt))
        tb = max(8.0, float(pbot.get("t_mm", tt) or tt))
        aw_b = max(5.0, float(pbot.get("weld_aw_mm", 8.0) or 8.0))
        lp_mm = max(25.0, min(lt * 0.45, float(ptop.get("lp_mm", 80.0) or 80.0)))

        # ۲ خط جوش طولی ورق بال بالا روی بال تیر (از lp تا lt)
        for s_lbl, sx in (("L", 1.0), ("R", -1.0)):
            created.append(
                w.create_fillet_weld_bead(
                    name=f"Weld_WFP_Top_{tid}_{s_lbl}", tag=f"{rb.beam.label}_{end_tag}_WT{s_lbl}",
                    aw_mm=aw_t, length_mm=max(40.0, lt - lp_mm),
                    origin_mm=_pt_rel(face_mm + lp_mm, sx * 0.5 * b1, 0.5 * rb.d_mm),
                    axis_z=u_in, leg1_x=v_scale(vx_in, sx),
                    weld_type="FILLET", electrode="E7018", rel_placement=storey_pl,
                )
            )
            stats.fillet_welds += 1

        # ۲ خط جوش طولی ورق بال پایین در لبه بال تیر
        for s_lbl, sx in (("L", 1.0), ("R", -1.0)):
            created.append(
                w.create_fillet_weld_bead(
                    name=f"Weld_WFP_Bot_{tid}_{s_lbl}", tag=f"{rb.beam.label}_{end_tag}_WB{s_lbl}",
                    aw_mm=aw_b, length_mm=max(40.0, lb - 25.0),
                    origin_mm=_pt_rel(face_mm + 25.0, sx * 0.5 * rb.bf_mm, -0.5 * rb.d_mm),
                    axis_z=u_in, leg1_x=v_scale(vx_in, sx),
                    weld_type="FILLET", electrode="E7018", rel_placement=storey_pl,
                )
            )
            stats.fillet_welds += 1

        # ۲ نوار جوش نفوذی کامل (CJP) ورق‌های بال به بر ستون
        for lbl, y_cjp, w_cjp, t_cjp in (("Top", 0.5 * rb.d_mm + 0.5 * tt, b1, tt), ("Bot", -0.5 * rb.d_mm - 0.5 * tb, rb.bf_mm + 20.0, tb)):
            created.append(
                w.create_cjp_weld_strip(
                    name=f"Weld_WFP_CJP_{lbl}_{tid}", tag=f"{rb.beam.label}_{end_tag}_WCJP_{lbl[0]}",
                    thickness_mm=t_cjp, length_mm=w_cjp,
                    origin_mm=_pt_rel(face_mm, -0.5 * w_cjp, y_cjp),
                    axis_z=vx_in, ref_x=u_in,
                    electrode="E7018", rel_placement=storey_pl,
                )
            )
            stats.cjp_welds += 1

    elif ct in ("BFP", "RBS", "TREE_SPLICE"):
        # ۲ نوار جوش نفوذی کامل (CJP) ورق بال / بال تیر به بر ستون
        tp_cjp = float(fc.get("plate_thickness_mm", rb.tf_mm) or rb.tf_mm) if ct == "BFP" else rb.tf_mm
        y_top_c = (0.5 * rb.d_mm + 0.5 * tp_cjp) if ct == "BFP" else (0.5 * rb.d_mm - 0.5 * rb.tf_mm)
        y_bot_c = (-0.5 * rb.d_mm - 0.5 * tp_cjp) if ct == "BFP" else (-0.5 * rb.d_mm + 0.5 * rb.tf_mm)
        for lbl, yc in (("Top", y_top_c), ("Bot", y_bot_c)):
            created.append(
                w.create_cjp_weld_strip(
                    name=f"Weld_{ct}_CJP_{lbl}_{tid}", tag=f"{rb.beam.label}_{end_tag}_CJP_{lbl[0]}",
                    thickness_mm=tp_cjp, length_mm=rb.bf_mm,
                    origin_mm=_pt_rel(face_mm, -0.5 * rb.bf_mm, yc),
                    axis_z=vx_in, ref_x=u_in,
                    electrode="E7018", rel_placement=storey_pl,
                )
            )
            stats.cjp_welds += 1

        # ۲ خط جوش عمودی اتصال ورق جان به بر ستون
        hw_p = float(wc.get("plate_height_mm", wc.get("col_shear_tab_height_mm", max(100.0, rb.d_mm - 2.0 * rb.tf_mm - 40.0))) or 200.0)
        tw_p = float(wc.get("plate_thickness_mm", wc.get("col_shear_tab_thickness_mm", 10.0)) or 10.0)
        aw_w = max(5.0, float(wc.get("weld_aw_mm", wc.get("col_shear_tab_weld_mm", 6.0)) or 6.0))
        for s_lbl, x_off, x_dir in (
            ("L", 0.5 * rb.tw_mm + tw_p, 1.0),
            ("R", 0.5 * rb.tw_mm, -1.0),
        ):
            created.append(
                w.create_fillet_weld_bead(
                    name=f"Weld_{ct}_WebTab_{tid}_{s_lbl}", tag=f"{rb.beam.label}_{end_tag}_WWT{s_lbl}",
                    aw_mm=aw_w, length_mm=hw_p,
                    origin_mm=_pt_rel(face_mm, x_off, -0.5 * hw_p),
                    axis_z=vy_up, leg1_x=u_in,
                    weld_type="FILLET", electrode="E7018", rel_placement=storey_pl,
                )
            )
            stats.fillet_welds += 1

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
        aw_b = max(4.0, float(g.get("awB_mm", g.get("aw_sup_mm", 6.0)) or 6.0))
        aw_a = max(4.0, float(g.get("awA_mm", 6.0) or 6.0))
        sides = (1.0,) if ct == "SIMPLE_1L" else (1.0, -1.0)
        variant = str(g.get("variant", "ALL_WELDED")).upper()

        # جوش عمودی B روی لبه ساق نبشی به تکیه‌گاه
        if variant != "WELD_WEB_BOLT_SUP":
            for sx in sides:
                created.append(
                    w.create_fillet_weld_bead(
                        name=f"Weld_{ct}_B_{tid}", tag=f"{rb.beam.label}_{end_tag}_WB",
                        aw_mm=aw_b, length_mm=L_a,
                        origin_mm=_pt_rel(face_mm, sx * (0.5 * rb.tw_mm + leg), y_c - 0.5 * L_a),
                        axis_z=vy_up, leg1_x=u_in,
                        weld_type="FILLET", electrode=el, rel_placement=storey_pl,
                    )
                )
                stats.fillet_welds += 1

        # جوش عمودی A روی لبه ساق نبشی به جان تیر
        if ct in ("SIMPLE_2L", "SIMPLE_1L") or variant == "WELD_WEB_BOLT_SUP":
            for sx in sides:
                created.append(
                    w.create_fillet_weld_bead(
                        name=f"Weld_{ct}_A_{tid}", tag=f"{rb.beam.label}_{end_tag}_WA",
                        aw_mm=aw_a, length_mm=L_a,
                        origin_mm=_pt_rel(face_mm + leg, sx * 0.5 * rb.tw_mm, y_c - 0.5 * L_a),
                        axis_z=vy_up, leg1_x=u_in,
                        weld_type="FILLET", electrode=el, rel_placement=storey_pl,
                    )
                )
                stats.fillet_welds += 1

    elif ct in ("SIMPLE_TEE", "SIMPLE_SKEW_TEE", "BOLT_TEE"):
        L_t = min(h_max, max(80.0, float(g.get("L_mm", 160.0) or 160.0)))
        bf_t = max(70.0, float(g.get("bf_mm", 91.0) or 91.0))
        aw_b = max(4.0, float(g.get("awB_mm", 6.0) or 6.0))
        for sx in (1.0, -1.0):
            created.append(
                w.create_fillet_weld_bead(
                    name=f"Weld_{ct}_B_{tid}", tag=f"{rb.beam.label}_{end_tag}_WTB",
                    aw_mm=aw_b, length_mm=L_t,
                    origin_mm=_pt_rel(face_mm, sx * 0.5 * bf_t, y_c - 0.5 * L_t),
                    axis_z=vy_up, leg1_x=u_in,
                    weld_type="FILLET", electrode=el, rel_placement=storey_pl,
                )
            )
            stats.fillet_welds += 1

    elif ct in ("BOLT_SHEAR_TAB", "BOLT_SKEW_TAB", "BOLT_ENDPLATE"):
        L_p = min(h_max, max(80.0, float(g.get("L_mm", 160.0) or 160.0)))
        tp = max(6.0, float(g.get("tp_mm", 10.0) or 10.0))
        aw_s = max(4.0, float(g.get("aw_sup_mm", g.get("aw_web_mm", 6.0)) or 6.0))
        x_pair = (0.5 * rb.tw_mm, 0.5 * rb.tw_mm + tp) if ct != "BOLT_ENDPLATE" else (-0.5 * rb.tw_mm, 0.5 * rb.tw_mm)
        s_w = face_mm if ct != "BOLT_ENDPLATE" else (face_mm + tp)
        for xo in x_pair:
            created.append(
                w.create_fillet_weld_bead(
                    name=f"Weld_{ct}_{tid}", tag=f"{rb.beam.label}_{end_tag}_WPL",
                    aw_mm=aw_s, length_mm=L_p,
                    origin_mm=_pt_rel(s_w, xo, y_c - 0.5 * L_p),
                    axis_z=vy_up, leg1_x=u_in,
                    weld_type="FILLET", electrode=el, rel_placement=storey_pl,
                )
            )
            stats.fillet_welds += 1

    elif ct == "BOLT_DBL_PLATE":
        h_st = max(120.0, float(g.get("h_stiff_mm", rb.d_mm - 2.0 * rb.tf_mm - 10.0) or 220.0))
        t_st = max(8.0, float(g.get("t_stiff_mm", 10.0) or 10.0))
        aw_st = max(5.0, float(g.get("aw_stiff_mm", 6.0) or 6.0))
        for sx in (1.0, -1.0):
            created.append(
                w.create_fillet_weld_bead(
                    name=f"Weld_DblPL_Stiff_{tid}", tag=f"{rb.beam.label}_{end_tag}_WDS",
                    aw_mm=aw_st, length_mm=min(h_st, rb.d_mm - 2.0 * rb.tf_mm),
                    origin_mm=_pt_rel(face_mm, sx * 0.5 * t_st, y_c - 0.5 * min(h_st, rb.d_mm - 2.0 * rb.tf_mm)),
                    axis_z=vy_up, leg1_x=u_in,
                    weld_type="FILLET", electrode=el, rel_placement=storey_pl,
                )
            )
            stats.fillet_welds += 1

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
                    # جوش عمودی لچکی به ستون
                    created.append(
                        w.create_fillet_weld_bead(
                            name=f"Weld_StiffSeat_Col_{tid}", tag=f"{rb.beam.label}_{end_tag}_WSC",
                            aw_mm=aw_c, length_mm=hs,
                            origin_mm=_pt_rel(face_mm, xoff + sx * 0.5 * ts, -0.5 * rb.d_mm - tp - hs),
                            axis_z=vy_up, leg1_x=u_in,
                            weld_type="FILLET", electrode=el, rel_placement=storey_pl,
                        )
                    )
                    # جوش افقی لچکی به زیر ورق نشیمن
                    created.append(
                        w.create_fillet_weld_bead(
                            name=f"Weld_StiffSeat_Top_{tid}", tag=f"{rb.beam.label}_{end_tag}_WST",
                            aw_mm=aw_c, length_mm=bs,
                            origin_mm=_pt_rel(face_mm, xoff + sx * 0.5 * ts, -0.5 * rb.d_mm - tp),
                            axis_z=u_in, leg1_x=v_scale(vy_up, -1.0),
                            weld_type="FILLET", electrode=el, rel_placement=storey_pl,
                        )
                    )
                    stats.fillet_welds += 2
        else:
            leg = max(80.0, float(g.get("leg_mm", 120.0) or 120.0))
            L_s = max(rb.bf_mm + 20.0, float(g.get("L_seat_mm", rb.bf_mm + 40.0) or (rb.bf_mm + 40.0)))
            for sx in (1.0, -1.0):
                created.append(
                    w.create_fillet_weld_bead(
                        name=f"Weld_Seat_Col_{tid}", tag=f"{rb.beam.label}_{end_tag}_WSEAT",
                        aw_mm=aw_c, length_mm=leg,
                        origin_mm=_pt_rel(face_mm, sx * 0.5 * L_s, -0.5 * rb.d_mm - leg),
                        axis_z=vy_up, leg1_x=u_in,
                        weld_type="FILLET", electrode=el, rel_placement=storey_pl,
                    )
                )
                stats.fillet_welds += 1

    return created


def _add_brace_gusset_welds(
    w: IFC4StepWriter,
    rbr: ResolvedBrace3D,
    gus_res: Optional[Any],
    storey_pl: int,
    storey_z_mm: float,
    stats: WeldBuildStats,
) -> List[int]:
    """۴ خط جوش طولی در هر انتهای مهاربند روی ناحیه همپوشانی با ورق گاست."""
    created: List[int] = []
    if rbr.is_inclined_column or rbr.is_dummy_rigid:
        return created
    aw = max(6.0, float(getattr(gus_res, "weld_aw_mm", 8.0) or 8.0)) if gus_res else 8.0
    lw = max(150.0, float(getattr(gus_res, "weld_length_mm", 240.0) or 240.0)) if gus_res else min(340.0, 1.3 * rbr.d_mm)
    lw = min(lw, max(120.0, 0.34 * rbr.length_net_mm))

    for p_start, u_dir, elbl in (
        (rbr.start_mm, rbr.u_axis, "I"),
        (rbr.end_mm, v_scale(rbr.u_axis, -1.0), "J"),
    ):
        for s_lbl, sy in (("T", 0.5 * rbr.d_mm), ("B", -0.5 * rbr.d_mm)):
            org = (
                p_start[0] + rbr.vy[0] * sy,
                p_start[1] + rbr.vy[1] * sy,
                p_start[2] + rbr.vy[2] * sy - storey_z_mm,
            )
            created.append(
                w.create_fillet_weld_bead(
                    name=f"Weld_BraceGusset_{rbr.brace.label}_{elbl}{s_lbl}",
                    tag=f"{rbr.brace.label}_{elbl}_WG{s_lbl}",
                    aw_mm=aw, length_mm=lw,
                    origin_mm=org,
                    axis_z=u_dir, leg1_x=rbr.vx,
                    weld_type="FILLET", electrode="E7018", rel_placement=storey_pl,
                )
            )
            stats.fillet_welds += 1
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
    """تولید جوش‌های سه‌بعدی (گوشه و CJP) برای اتصالات صلب، مفصلی و گاست مهاربندها (گروه‌بندی‌شده به تفکیک طبقه)."""
    stats = WeldBuildStats()
    welds_by_story: Dict[str, List[int]] = {st: [] for st in storey_ids}

    # ۱) جوش‌های اتصالات صلب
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

    # ۲) جوش‌های اتصالات مفصلی
    for (bnm, etag), grp in (simple_by_end or {}).items():
        rb = resolved_beams.get(bnm)
        if rb is None or rb.story not in storey_ids:
            continue
        st = rb.story
        welds_by_story[st].extend(_add_simple_welds_for_end(w, rb, grp, etag, storey_pls[st], storey_z[st], stats))

    # ۳) جوش‌های طولی مهاربند به گاست
    gus_map = {getattr(g, "brace_name", ""): g for g in (gusset_results or ())}
    for rbr in resolved_braces.values():
        if rbr.story not in storey_ids:
            continue
        st = rbr.story
        welds_by_story[st].extend(_add_brace_gusset_welds(w, rbr, gus_map.get(rbr.brace.name), storey_pls[st], storey_z[st], stats))

    # گروه‌بندی کل جوش‌های هر طبقه در یک IfcElementAssembly مستقل برای مدیریت فوق‌العاده روان در Tekla و Revit
    for st, w_ids in welds_by_story.items():
        if not w_ids:
            continue
        asm_id = w.create_assembly(
            name=f"StructuralWelds_{st}",
            tag=f"WELDS_{st}",
            storey_pl=storey_pls[st],
            child_ids=w_ids,
            pset_kv=(("Story", st), ("WeldBeadsCount", len(w_ids)), ("Category", "Structural3DWelds")),
        )
        storey_elems[st].append(asm_id)
        stats.assemblies += 1

    stats.total_welds = stats.fillet_welds + stats.cjp_welds
    return stats
