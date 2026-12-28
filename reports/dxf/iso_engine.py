# -*- coding: utf-8 -*-
"""
reports/dxf/iso_engine.py
موتور ترسیم ایزومتریک ۲.۵بعدی (زاویه ۳۰ درجه استاندارد اتوکد) برای دیتیل اتصالات فولادی:
  - ستون BOX یا H-Shape + ورق پیوستگی/دیافراگم
  - تیر مقطع I متصل به وجه ستون
  - جزئیات سه‌بعدی اختصاصی برای RBS (برش قوسی)، TREE_SPLICE (دستک و ورق‌های وصله)، BFP و WFP
"""

from __future__ import annotations

import math
from typing import List, Tuple

from reports.dxf.cad_standards import (
    add_bevel_weld_symbol,
    add_fillet_weld_symbol,
    add_leader_callout,
    add_text,
)


C30 = 0.86602540378
S30 = 0.5


def iso_pt(x: float, y: float, z: float, ox: float, oy: float) -> Tuple[float, float]:
    """تبدیل مختصات ۳بعدی مهندسی (X: امتداد تیر، Y: عرض بال، Z: ارتفاع ستون) به ۲بعدی ایزومتریک."""
    return ox + (x - y) * C30, oy + (x + y) * S30 + z


def draw_iso_box(
    space,
    ox: float, oy: float,
    x0: float, x1: float,
    y0: float, y1: float,
    z0: float, z1: float,
    layer: str = "S-STEEL-MAIN",
    hidden_layer: str = "S-HIDDEN",
    draw_hidden: bool = False,
) -> None:
    """ترسیم مکعب‌مستطیل ۳بعدی در نمای ایزومتریک."""
    p = lambda x, y, z: iso_pt(x, y, z, ox, oy)
    v000, v100, v110, v010 = p(x0, y0, z0), p(x1, y0, z0), p(x1, y1, z0), p(x0, y1, z0)
    v001, v101, v111, v011 = p(x0, y0, z1), p(x1, y0, z1), p(x1, y1, z1), p(x0, y1, z1)

    space.add_lwpolyline([v001, v101, v111, v011], close=True, dxfattribs={"layer": layer})
    space.add_lwpolyline([v000, v100, v101, v001], close=True, dxfattribs={"layer": layer})
    space.add_lwpolyline([v000, v010, v011, v001], close=True, dxfattribs={"layer": layer})

    if draw_hidden:
        space.add_line(v100, v110, dxfattribs={"layer": hidden_layer})
        space.add_line(v010, v110, dxfattribs={"layer": hidden_layer})
        space.add_line(v110, v111, dxfattribs={"layer": hidden_layer})


def draw_iso_column(
    space,
    ox: float, oy: float,
    col_d: float = 480.0,
    col_bf: float = 480.0,
    col_t: float = 35.0,
    col_h: float = 1900.0,
    family: str = "BOX",
) -> None:
    """رسم ستون ایزومتریک BOX یا H در x ∈ [-col_d, 0]."""
    z0, z1 = -col_h / 2.0, col_h / 2.0
    y0, y1 = -col_bf / 2.0, col_bf / 2.0

    if family == "BOX":
        draw_iso_box(space, ox, oy, -col_d, 0.0, y0, y1, z0, z1, layer="S-STEEL-MAIN")
        inner_top = [
            iso_pt(-col_d + col_t, y0 + col_t, z1, ox, oy),
            iso_pt(-col_t, y0 + col_t, z1, ox, oy),
            iso_pt(-col_t, y1 - col_t, z1, ox, oy),
            iso_pt(-col_d + col_t, y1 - col_t, z1, ox, oy),
        ]
        space.add_lwpolyline(inner_top, close=True, dxfattribs={"layer": "S-STEEL-MAIN"})
        space.add_line(inner_top[2], iso_pt(-col_t, y1 - col_t, z1 - col_d * 0.45, ox, oy), dxfattribs={"layer": "S-HIDDEN"})
    else:
        draw_iso_box(space, ox, oy, -col_d, -col_d + col_t, y0, y1, z0, z1, layer="S-STEEL-MAIN")
        draw_iso_box(space, ox, oy, -col_d + col_t, -col_t, -col_t * 0.45, col_t * 0.45, z0, z1, layer="S-STEEL-MAIN")
        draw_iso_box(space, ox, oy, -col_t, 0.0, y0, y1, z0, z1, layer="S-STEEL-MAIN")

    tx, ty = iso_pt(-col_d * 0.55, y0, -col_h * 0.25, ox, oy)
    add_text(space, "COLUMN", tx - 40.0, ty, 52.0, layer="S-TEXT-NOTE", style="STYLE_TITLE", rotation=90.0, center=True)


def draw_iso_beam_connection(
    space,
    ox: float, oy: float,
    conn_type: str,
    beam_d: float = 550.0,
    beam_bf: float = 260.0,
    beam_tf: float = 22.0,
    beam_tw: float = 12.0,
    col_family: str = "BOX",
    col_d: float = 480.0,
    bfp_web_cols: int = 1,
) -> None:
    """ترسیم نمای ایزومتریک ۳بعدی کامل اتصال تیر به ستون (RBS / TREE_SPLICE / BFP / WFP)."""
    col_h = max(1750.0, beam_d * 3.0)
    draw_iso_column(space, ox, oy, col_d=col_d, col_bf=col_d, col_t=34.0, col_h=col_h, family=col_family)

    # خط‌چین ورق‌های پیوستگی داخل ستون
    for z_cp in (beam_d / 2.0, -beam_d / 2.0):
        cp_pts = [
            iso_pt(-col_d + 34.0, -col_d / 2.0 + 34.0, z_cp, ox, oy),
            iso_pt(-34.0, -col_d / 2.0 + 34.0, z_cp, ox, oy),
            iso_pt(-34.0, col_d / 2.0 - 34.0, z_cp, ox, oy),
            iso_pt(-col_d + 34.0, col_d / 2.0 - 34.0, z_cp, ox, oy),
        ]
        space.add_lwpolyline(cp_pts, close=True, dxfattribs={"layer": "S-HIDDEN"})

    L_beam = max(1450.0, beam_d * 2.5)
    yb = beam_bf / 2.0
    tw2 = beam_tw / 2.0
    zt, zb = beam_d / 2.0, -beam_d / 2.0

    # جان تیر
    draw_iso_box(space, ox, oy, 0.0, L_beam, -tw2, tw2, zb + beam_tf, zt - beam_tf, layer="S-STEEL-MAIN")

    if conn_type == "RBS":
        a_iso = beam_bf * 0.65
        b_iso = beam_d * 0.72
        c_iso = beam_bf * 0.23
        _draw_iso_rbs_flange(space, ox, oy, L_beam, yb, zt - beam_tf, zt, a_iso, b_iso, c_iso)
        _draw_iso_rbs_flange(space, ox, oy, L_beam, yb, zb, zb + beam_tf, a_iso, b_iso, c_iso)

        draw_iso_box(space, ox, oy, 0.0, 150.0, -tw2 - 14.0, -tw2, zb + beam_tf + 45.0, zt - beam_tf - 45.0, layer="S-PLATE")
        for i in range(4):
            zz = zb + beam_tf + 95.0 + i * ((beam_d - 2 * beam_tf - 190.0) / 3.0)
            bx, by = iso_pt(85.0, -tw2 - 15.0, zz, ox, oy)
            space.add_circle((bx, by), radius=14.0, dxfattribs={"layer": "S-BOLT"})

        add_leader_callout(space, iso_pt(a_iso + b_iso * 0.5, -yb + c_iso, zt, ox, oy), iso_pt(a_iso + b_iso * 0.5, -yb - 160.0, zt + 160.0, ox, oy), 260.0, "RBS FLANGE CUT (a, b, c, R)", text_h=34.0)
        add_bevel_weld_symbol(space, iso_pt(0.0, -yb * 0.4, zt, ox, oy), dir_x=1.0, dir_y=1.0, scale=1.15)
        add_leader_callout(space, iso_pt(75.0, -tw2 - 14.0, 0.0, ox, oy), iso_pt(75.0, -yb - 200.0, -80.0, ox, oy), -260.0, "WEB SHEAR TAB / CJP", text_h=32.0)

    else:
        draw_iso_box(space, ox, oy, 0.0, L_beam, -yb, yb, zt - beam_tf, zt, layer="S-STEEL-MAIN")
        draw_iso_box(space, ox, oy, 0.0, L_beam, -yb, yb, zb, zb + beam_tf, layer="S-STEEL-MAIN")

        if conn_type == "TREE_SPLICE":
            x_stub = L_beam * 0.46
            l_sp = L_beam * 0.34
            t_pl = max(20.0, beam_tf * 0.9)
            draw_iso_box(space, ox, oy, x_stub - l_sp / 2.0, x_stub + l_sp / 2.0, -yb, yb, zt, zt + t_pl, layer="S-PLATE")
            draw_iso_box(space, ox, oy, x_stub - l_sp / 2.0, x_stub + l_sp / 2.0, -yb, yb, zb - t_pl, zb, layer="S-PLATE")
            space.add_line(iso_pt(x_stub, -yb, zt + t_pl, ox, oy), iso_pt(x_stub, yb, zt + t_pl, ox, oy), dxfattribs={"layer": "S-WELD-DIM"})
            for ix in (-0.34, -0.14, 0.14, 0.34):
                for iy in (-0.55, 0.55):
                    bx, by = iso_pt(x_stub + ix * l_sp, iy * yb, zt + t_pl, ox, oy)
                    space.add_circle((bx, by), radius=13.0, dxfattribs={"layer": "S-BOLT"})
            w_ws = l_sp * 0.65
            draw_iso_box(space, ox, oy, x_stub - w_ws / 2.0, x_stub + w_ws / 2.0, -tw2 - 14.0, -tw2, zb + beam_tf + 55.0, zt - beam_tf - 55.0, layer="S-STEEL-SEC")
            for ix in (-0.28, 0.28):
                for iz in (-0.24, 0.0, 0.24):
                    bx, by = iso_pt(x_stub + ix * w_ws, -tw2 - 15.0, iz * beam_d, ox, oy)
                    space.add_circle((bx, by), radius=12.0, dxfattribs={"layer": "S-BOLT"})

            add_leader_callout(space, iso_pt(x_stub, 0.0, zt + t_pl, ox, oy), iso_pt(x_stub + 80.0, -yb - 120.0, zt + 220.0, ox, oy), 260.0, "FLANGE SPLICE PLATES", text_h=34.0)
            add_leader_callout(space, iso_pt(x_stub, -tw2 - 14.0, 0.0, ox, oy), iso_pt(x_stub + 120.0, -yb - 200.0, -140.0, ox, oy), 260.0, "WEB SPLICE PLATES", text_h=32.0)
            add_bevel_weld_symbol(space, iso_pt(0.0, -yb * 0.4, zt, ox, oy), dir_x=1.0, dir_y=1.0, scale=1.15)

        elif conn_type == "BFP":
            l_pl = L_beam * 0.46
            t_pl = max(20.0, beam_tf * 0.95)
            draw_iso_box(space, ox, oy, 0.0, l_pl, -yb, yb, zt, zt + t_pl, layer="S-PLATE")
            draw_iso_box(space, ox, oy, 0.0, l_pl, -yb, yb, zb - t_pl, zb, layer="S-PLATE")
            for ix in (0.20, 0.45, 0.70, 0.88):
                for iy in (-0.55, 0.55):
                    bx, by = iso_pt(ix * l_pl, iy * yb, zt + t_pl, ox, oy)
                    space.add_circle((bx, by), radius=14.0, dxfattribs={"layer": "S-BOLT"})
            w_bfp_tab = 210.0 if int(bfp_web_cols or 1) >= 2 else 150.0
            draw_iso_box(space, ox, oy, 0.0, w_bfp_tab, -tw2 - 14.0, -tw2, zb + beam_tf + 50.0, zt - beam_tf - 50.0, layer="S-STEEL-SEC")
            x_wcols = (80.0, 155.0) if int(bfp_web_cols or 1) >= 2 else (85.0,)
            for xw in x_wcols:
                for i_wb in range(4):
                    zz = zb + beam_tf + 95.0 + i_wb * ((beam_d - 2 * beam_tf - 190.0) / 3.0)
                    bx, by = iso_pt(xw, -tw2 - 15.0, zz, ox, oy)
                    space.add_circle((bx, by), radius=13.0, dxfattribs={"layer": "S-BOLT"})
            add_leader_callout(space, iso_pt(l_pl * 0.6, 0.0, zt + t_pl, ox, oy), iso_pt(l_pl * 0.7, -yb - 120.0, zt + 220.0, ox, oy), 260.0, "BOLTED FLANGE PLATE (BFP)", text_h=34.0)
            add_bevel_weld_symbol(space, iso_pt(0.0, -yb * 0.4, zt + t_pl, ox, oy), dir_x=1.0, dir_y=1.0, scale=1.15)

        else:  # WFP
            l_pl = L_beam * 0.46
            t_pl = max(18.0, beam_tf * 0.9)
            draw_iso_box(space, ox, oy, 0.0, l_pl, -yb * 0.80, yb * 0.80, zt, zt + t_pl, layer="S-PLATE")
            draw_iso_box(space, ox, oy, 0.0, l_pl, -yb * 1.15, yb * 1.15, zb - t_pl, zb, layer="S-PLATE")
            space.add_line(iso_pt(35.0, -yb * 0.80, zt, ox, oy), iso_pt(l_pl, -yb * 0.80, zt, ox, oy), dxfattribs={"layer": "S-WELD-DIM"})
            draw_iso_box(space, ox, oy, 0.0, 120.0, -tw2 - 14.0, -tw2, zb + beam_tf + 60.0, zt - beam_tf - 60.0, layer="S-STEEL-SEC")
            add_fillet_weld_symbol(space, iso_pt(l_pl * 0.6, -yb * 0.80, zt, ox, oy), dir_x=1.0, dir_y=1.0, aw_mm=10.0, scale=1.0)
            add_leader_callout(space, iso_pt(l_pl * 0.5, 0.0, zt + t_pl, ox, oy), iso_pt(l_pl * 0.6, -yb - 120.0, zt + 220.0, ox, oy), 260.0, "WELDED FLANGE PLATE (WFP)", text_h=34.0)

    bx, by = iso_pt(L_beam * 0.82, 0.0, zt + 55.0, ox, oy)
    add_text(space, "BEAM", bx, by, 44.0, layer="S-TEXT-NOTE", style="STYLE_TITLE", rotation=30.0, center=True)


def _draw_iso_rbs_flange(
    space, ox: float, oy: float,
    L: float, yb: float, z0: float, z1: float,
    a: float, b: float, c: float,
) -> None:
    """ترسیم بال تیر همراه با قوس برش RBS در نمای ایزومتریک."""
    n_arc = 10
    front_pts: List[Tuple[float, float]] = [(0.0, -yb), (a, -yb)]
    for i in range(1, n_arc):
        t = i / float(n_arc)
        front_pts.append((a + t * b, -yb + c * math.sin(math.pi * t)))
    front_pts.extend([(a + b, -yb), (L, -yb)])

    back_pts: List[Tuple[float, float]] = [(L, yb), (a + b, yb)]
    for i in range(n_arc - 1, 0, -1):
        t = i / float(n_arc)
        back_pts.append((a + t * b, yb - c * math.sin(math.pi * t)))
    back_pts.extend([(a, yb), (0.0, yb)])

    loop_top = [iso_pt(x, y, z1, ox, oy) for (x, y) in (front_pts + back_pts)]
    space.add_lwpolyline(loop_top, close=True, dxfattribs={"layer": "S-STEEL-MAIN"})

    front_bot = [iso_pt(x, y, z0, ox, oy) for (x, y) in front_pts]
    space.add_lwpolyline(front_bot, close=False, dxfattribs={"layer": "S-STEEL-MAIN"})
    space.add_line(iso_pt(0.0, -yb, z0, ox, oy), iso_pt(0.0, -yb, z1, ox, oy), dxfattribs={"layer": "S-STEEL-MAIN"})
    space.add_line(iso_pt(L, -yb, z0, ox, oy), iso_pt(L, -yb, z1, ox, oy), dxfattribs={"layer": "S-STEEL-MAIN"})
    space.add_line(iso_pt(L, -yb, z0, ox, oy), iso_pt(L, yb, z0, ox, oy), dxfattribs={"layer": "S-STEEL-MAIN"})
    space.add_line(iso_pt(L, yb, z0, ox, oy), iso_pt(L, yb, z1, ox, oy), dxfattribs={"layer": "S-STEEL-MAIN"})


# ==============================================================================
# ایزومتریک ۲.۵بعدی (۳۰ درجه اتوکد) برای تمام ۶ خانواده اتصال ساده (مفصلی) جوشی
# ==============================================================================


def _draw_iso_flange_solid(space, pts: List[Tuple[float, float]], color: int = 9) -> None:
    """پرکردگی خاکستری ملایم (سبک دیتیل زاگرس) روی ضخامت قابل‌مشاهده بال‌ها در ایزومتریک."""
    if len(pts) >= 4:
        space.add_solid([pts[0], pts[1], pts[3], pts[2]], dxfattribs={"layer": "S-HATCH", "color": color})


def _draw_iso_view_bubble(
    space,
    cx: float, cy: float,
    tag: str,
    point_angle_deg: float = 90.0,
    radius: float = 64.0,
) -> None:
    """نشانگر دایره‌ای جهت دید (مشابه نشانگر سبز/قرمز 1-2 و 3-4 در ایزومتریک زاگرس)."""
    space.add_circle((cx, cy), radius=radius, dxfattribs={"layer": "S-STEEL-MAIN"})
    ang = math.radians(point_angle_deg)
    ux, uy = math.cos(ang), math.sin(ang)
    nx, ny = -uy, ux
    tip = (cx + ux * radius * 1.48, cy + uy * radius * 1.48)
    b1 = (cx + ux * radius * 0.65 + nx * radius * 0.85, cy + uy * radius * 0.65 + ny * radius * 0.85)
    b2 = (cx + ux * radius * 0.65 - nx * radius * 0.85, cy + uy * radius * 0.65 - ny * radius * 0.85)
    space.add_lwpolyline([b1, tip, b2], close=False, dxfattribs={"layer": "S-WELD-DIM"})
    space.add_line((cx - nx * radius, cy - ny * radius), (cx + nx * radius, cy + ny * radius), dxfattribs={"layer": "S-WELD-DIM"})
    add_text(space, tag, cx - ux * radius * 0.22, cy - uy * radius * 0.22, radius * 0.72, layer="S-TEXT-TITLE", style="STYLE_TITLE", center=True)


def _draw_iso_polygon_extruded_y(
    space,
    ox: float, oy: float,
    xz_pts: List[Tuple[float, float]],
    y0: float, y1: float,
    layer: str = "S-PLATE",
) -> None:
    """اکسترود یک چندضلعی (x, z) در امتداد محور Y از y0 تا y1 در نمای ایزومتریک (برای سخت‌کننده ذوزنقه‌ای)."""
    front = [iso_pt(x, y0, z, ox, oy) for (x, z) in xz_pts]
    back = [iso_pt(x, y1, z, ox, oy) for (x, z) in xz_pts]
    space.add_lwpolyline(front, close=True, dxfattribs={"layer": layer})
    space.add_lwpolyline(back, close=True, dxfattribs={"layer": layer})
    for pf, pb in zip(front, back):
        space.add_line(pf, pb, dxfattribs={"layer": layer})


def _draw_iso_rotated_box(
    space,
    ox: float, oy: float,
    x_piv: float, y_piv: float,
    th_rad: float,
    lx0: float, lx1: float,
    ly0: float, ly1: float,
    z0: float, z1: float,
    layer: str = "S-STEEL-MAIN",
) -> None:
    """مکعب‌مستطیل چرخیده به زاویه th_rad در صفحه XY (برای تیر و سپری مورب ایزومتریک)."""
    ct, st = math.cos(th_rad), math.sin(th_rad)

    def rp(lx: float, ly: float, z: float) -> Tuple[float, float]:
        gx = x_piv + lx * ct - ly * st
        gy = y_piv + lx * st + ly * ct
        return iso_pt(gx, gy, z, ox, oy)

    v000, v100, v110, v010 = rp(lx0, ly0, z0), rp(lx1, ly0, z0), rp(lx1, ly1, z0), rp(lx0, ly1, z0)
    v001, v101, v111, v011 = rp(lx0, ly0, z1), rp(lx1, ly0, z1), rp(lx1, ly1, z1), rp(lx0, ly1, z1)
    space.add_lwpolyline([v001, v101, v111, v011], close=True, dxfattribs={"layer": layer})
    space.add_lwpolyline([v000, v100, v101, v001], close=True, dxfattribs={"layer": layer})
    space.add_lwpolyline([v000, v010, v011, v001], close=True, dxfattribs={"layer": layer})
    space.add_line(v100, v110, dxfattribs={"layer": layer})
    space.add_line(v110, v111, dxfattribs={"layer": layer})


def draw_iso_simple_connection(
    space,
    ox: float, oy: float,
    conn_type: str,
    support_kind: str = "BEAM_WEB",
    is_coped: bool = True,
    skew_deg: float = 30.0,
    n_stiffeners: int = 2,
) -> None:
    """ترسیم نمای ایزومتریک ۲.۵بعدی (۳۰ درجه استاندارد اتوکد) برای هر ۶ خانواده اتصال ساده جوشی."""
    bm_d = 420.0
    bm_bf = 210.0
    bm_tf = 20.0
    bm_tw = 14.0
    yb = bm_bf / 2.0
    tw2 = bm_tw / 2.0
    zt, zb = bm_d / 2.0, -bm_d / 2.0
    gap = 26.0
    L_bm = 960.0

    # ۱) تکیه‌گاه در x <= 0
    if support_kind == "BEAM_WEB":
        p_d, p_bf, p_tf, p_tw = 560.0, 240.0, 26.0, 16.0
        p_y0, p_y1 = -520.0, 520.0
        pz_top = zt
        pz_bot = zt - p_d
        px_c = -p_tw / 2.0
        draw_iso_box(space, ox, oy, px_c - p_bf / 2.0, px_c + p_bf / 2.0, p_y0, p_y1, pz_top - p_tf, pz_top, layer="S-STEEL-COL")
        draw_iso_box(space, ox, oy, px_c - p_bf / 2.0, px_c + p_bf / 2.0, p_y0, p_y1, pz_bot, pz_bot + p_tf, layer="S-STEEL-COL")
        draw_iso_box(space, ox, oy, -p_tw, 0.0, p_y0, p_y1, pz_bot + p_tf, pz_top - p_tf, layer="S-STEEL-COL")
        tx, ty = iso_pt(px_c - 60.0, p_y1 - 90.0, pz_top + 65.0, ox, oy)
        add_text(space, "PRIMARY BEAM", tx, ty, 28.0, layer="S-TEXT-SUB", style="STYLE_TITLE", rotation=-30.0, center=True)
    else:
        col_fam = "I" if support_kind in ("COL_FLANGE", "COL_WEB") else "BOX"
        draw_iso_column(space, ox, oy, col_d=320.0, col_bf=320.0, col_t=26.0, col_h=1100.0, family=col_fam)

    # ۲) سپری مورب ایزومتریک
    if conn_type == "SIMPLE_SKEW_TEE":
        th = math.radians(max(18.0, min(40.0, abs(skew_deg or 30.0))))
        tf_t, bf_t, ts_t, L_t = 18.0, 185.0, 16.0, 250.0
        zc = -24.0
        draw_iso_box(space, ox, oy, 0.0, tf_t, -bf_t / 2.0, bf_t / 2.0, zc - L_t / 2.0, zc + L_t / 2.0, layer="S-PLATE")
        for sy in (-bf_t / 2.0, bf_t / 2.0):
            space.add_line(iso_pt(2.0, sy, zc - L_t / 2.0, ox, oy), iso_pt(2.0, sy, zc + L_t / 2.0, ox, oy), dxfattribs={"layer": "S-WELD-DIM"})
            ret_dir = -1.0 if sy > 0 else 1.0
            space.add_line(iso_pt(2.0, sy, zc + L_t / 2.0, ox, oy), iso_pt(2.0, sy + ret_dir * 38.0, zc + L_t / 2.0, ox, oy), dxfattribs={"layer": "S-WELD-DIM"})

        stem_l, x_b0, cope_l, cope_d = 250.0, 88.0, 240.0, 68.0
        _draw_iso_rotated_box(space, ox, oy, tf_t, 0.0, th, 0.0, stem_l, -tw2 - ts_t, -tw2, zc - L_t / 2.0, zc + L_t / 2.0, layer="S-PLATE")
        _draw_iso_rotated_box(space, ox, oy, tf_t, 0.0, th, x_b0, x_b0 + L_bm, -yb, yb, zb, zb + bm_tf, layer="S-STEEL-MAIN")
        _draw_iso_rotated_box(space, ox, oy, tf_t, 0.0, th, x_b0 + cope_l, x_b0 + L_bm, -yb, yb, zt - bm_tf, zt, layer="S-STEEL-MAIN")
        _draw_iso_rotated_box(space, ox, oy, tf_t, 0.0, th, x_b0, x_b0 + cope_l, -tw2, tw2, zb + bm_tf, zt - cope_d, layer="S-STEEL-MAIN")
        _draw_iso_rotated_box(space, ox, oy, tf_t, 0.0, th, x_b0 + cope_l, x_b0 + L_bm, -tw2, tw2, zb + bm_tf, zt - bm_tf, layer="S-STEEL-MAIN")
        ct, st = math.cos(th), math.sin(th)
        r3 = lambda lx, ly, z: iso_pt(tf_t + lx * ct - ly * st, lx * st + ly * ct, z, ox, oy)
        space.add_lwpolyline(
            [r3(x_b0, -tw2 - ts_t, zc + L_t / 2.0), r3(stem_l, -tw2 - ts_t, zc + L_t / 2.0), r3(stem_l, -tw2 - ts_t, zc - L_t / 2.0), r3(x_b0, -tw2 - ts_t, zc - L_t / 2.0)],
            dxfattribs={"layer": "S-WELD-DIM"},
        )
        add_leader_callout(space, r3(stem_l * 0.55, -tw2 - ts_t, zc - L_t * 0.3), iso_pt(300.0, -390.0, zb - 120.0, ox, oy), 260.0, "SKEW TEE PL (A + B + S-F)", text_h=24.0)
        bx, by = r3(x_b0 + L_bm * 0.72, 0.0, zt + 55.0)
        add_text(space, "SKEWED BEAM", bx, by, 30.0, layer="S-TEXT-NOTE", style="STYLE_TITLE", rotation=12.0, center=True)
        return

    # ۳) تیر افقی عمود (با برش بال در صورت Coped)
    cope_l = 220.0 if is_coped else 0.0
    cope_d = 68.0 if is_coped else 0.0
    draw_iso_box(space, ox, oy, gap, gap + L_bm, -yb, yb, zb, zb + bm_tf, layer="S-STEEL-MAIN")
    if is_coped:
        draw_iso_box(space, ox, oy, gap + cope_l, gap + L_bm, -yb, yb, zt - bm_tf, zt, layer="S-STEEL-MAIN")
        draw_iso_box(space, ox, oy, gap, gap + cope_l, -tw2, tw2, zb + bm_tf, zt - cope_d, layer="S-STEEL-MAIN")
        draw_iso_box(space, ox, oy, gap + cope_l, gap + L_bm, -tw2, tw2, zb + bm_tf, zt - bm_tf, layer="S-STEEL-MAIN")
    else:
        draw_iso_box(space, ox, oy, gap, gap + L_bm, -yb, yb, zt - bm_tf, zt, layer="S-STEEL-MAIN")
        draw_iso_box(space, ox, oy, gap, gap + L_bm, -tw2, tw2, zb + bm_tf, zt - bm_tf, layer="S-STEEL-MAIN")

    # ۴) قطعات اتصال مفصلی
    if conn_type in ("SIMPLE_2L", "SIMPLE_1L"):
        leg, ta, L_a = 145.0, 16.0, 260.0
        zc = -24.0 if is_coped else 0.0
        draw_iso_box(space, ox, oy, 0.0, leg, -tw2 - ta, -tw2, zc - L_a / 2.0, zc + L_a / 2.0, layer="S-PLATE")
        draw_iso_box(space, ox, oy, 0.0, ta, -tw2 - leg, -tw2 - ta, zc - L_a / 2.0, zc + L_a / 2.0, layer="S-PLATE")
        space.add_lwpolyline(
            [iso_pt(gap, -tw2 - ta, zc + L_a / 2.0, ox, oy), iso_pt(leg, -tw2 - ta, zc + L_a / 2.0, ox, oy), iso_pt(leg, -tw2 - ta, zc - L_a / 2.0, ox, oy), iso_pt(gap, -tw2 - ta, zc - L_a / 2.0, ox, oy)],
            dxfattribs={"layer": "S-WELD-DIM"},
        )
        space.add_lwpolyline(
            [iso_pt(2.0, -tw2 - leg + 38.0, zc + L_a / 2.0, ox, oy), iso_pt(2.0, -tw2 - leg, zc + L_a / 2.0, ox, oy), iso_pt(2.0, -tw2 - leg, zc - L_a / 2.0, ox, oy)],
            dxfattribs={"layer": "S-WELD-DIM"},
        )
        if conn_type == "SIMPLE_1L":
            space.add_line(iso_pt(2.0, -tw2 - leg, zc - L_a / 2.0, ox, oy), iso_pt(2.0, -tw2, zc - L_a / 2.0, ox, oy), dxfattribs={"layer": "S-WELD-DIM"})
        else:
            draw_iso_box(space, ox, oy, 0.0, leg, tw2, tw2 + ta, zc - L_a / 2.0, zc + L_a / 2.0, layer="S-PLATE")
            draw_iso_box(space, ox, oy, 0.0, ta, tw2 + ta, tw2 + leg, zc - L_a / 2.0, zc + L_a / 2.0, layer="S-PLATE")
        lbl_a = "DOUBLE WEB ANGLES (2L)" if conn_type == "SIMPLE_2L" else "SINGLE WEB ANGLE (1L)"
        add_leader_callout(space, iso_pt(leg * 0.7, -tw2 - ta, zc - L_a * 0.3, ox, oy), iso_pt(leg + 180.0, -yb - 200.0, zb - 130.0, ox, oy), 260.0, lbl_a, text_h=24.0)

    elif conn_type == "SIMPLE_TEE":
        bf_t, tf_t, ts_t, stem_l, L_t = 200.0, 18.0, 15.0, 180.0, 260.0
        zc = -24.0 if is_coped else 0.0
        yc = -tw2 - ts_t / 2.0
        draw_iso_box(space, ox, oy, 0.0, tf_t, yc - bf_t / 2.0, yc + bf_t / 2.0, zc - L_t / 2.0, zc + L_t / 2.0, layer="S-PLATE")
        draw_iso_box(space, ox, oy, tf_t, stem_l, -tw2 - ts_t, -tw2, zc - L_t / 2.0, zc + L_t / 2.0, layer="S-PLATE")
        space.add_lwpolyline(
            [iso_pt(gap, -tw2 - ts_t, zc + L_t / 2.0, ox, oy), iso_pt(stem_l, -tw2 - ts_t, zc + L_t / 2.0, ox, oy), iso_pt(stem_l, -tw2 - ts_t, zc - L_t / 2.0, ox, oy), iso_pt(gap, -tw2 - ts_t, zc - L_t / 2.0, ox, oy)],
            dxfattribs={"layer": "S-WELD-DIM"},
        )
        add_leader_callout(space, iso_pt(stem_l * 0.65, -tw2 - ts_t, zc - L_t * 0.3, ox, oy), iso_pt(stem_l + 180.0, -yb - 200.0, zb - 130.0, ox, oy), 260.0, "WEB TEE (1/2 IPE OR PL)", text_h=24.0)

    else:
        cl_leg, cl_t, cl_w = 95.0, 14.0, 110.0
        draw_iso_box(space, ox, oy, 0.0, cl_t, -cl_w / 2.0, cl_w / 2.0, zt, zt + cl_leg, layer="S-STEEL-SEC")
        draw_iso_box(space, ox, oy, 0.0, cl_leg, -cl_w / 2.0, cl_w / 2.0, zt, zt + cl_t, layer="S-STEEL-SEC")
        space.add_line(iso_pt(cl_leg, -cl_w / 2.0, zt + cl_t, ox, oy), iso_pt(cl_leg, cl_w / 2.0, zt + cl_t, ox, oy), dxfattribs={"layer": "S-WELD-DIM"})
        add_leader_callout(space, iso_pt(cl_leg * 0.8, -cl_w / 2.0, zt + cl_t, ox, oy), iso_pt(210.0, -yb - 120.0, zt + 260.0, ox, oy), 260.0, "TOP CLIP (WELD TOE ONLY)", text_h=24.0)

        if conn_type == "SIMPLE_SEAT":
            s_leg, s_t, s_w = 180.0, 18.0, 260.0
            draw_iso_box(space, ox, oy, 0.0, s_leg, -s_w / 2.0, s_w / 2.0, zb - s_t, zb, layer="S-PLATE")
            draw_iso_box(space, ox, oy, 0.0, s_t, -s_w / 2.0, s_w / 2.0, zb - s_leg, zb - s_t, layer="S-PLATE")
            space.add_lwpolyline(
                [iso_pt(2.0, -s_w / 2.0 + 44.0, zb, ox, oy), iso_pt(2.0, -s_w / 2.0, zb, ox, oy), iso_pt(2.0, -s_w / 2.0, zb - s_leg, ox, oy)],
                dxfattribs={"layer": "S-WELD-DIM"},
            )
            add_leader_callout(space, iso_pt(s_leg * 0.6, -s_w / 2.0, zb - s_t * 0.5, ox, oy), iso_pt(s_leg + 180.0, -yb - 170.0, zb - 150.0, ox, oy), 260.0, "UNSTIFFENED SEAT ANGLE", text_h=24.0)
        else:
            bs_v, tp_v, w_s, hs_v, ts_v = 240.0, 22.0, 290.0, 320.0, 20.0
            draw_iso_box(space, ox, oy, 0.0, bs_v, -w_s / 2.0, w_s / 2.0, zb - tp_v, zb, layer="S-PLATE")
            hs1 = 0.40 * hs_v
            bs1 = 0.40 * bs_v
            trap_xz = [(0.0, zb - tp_v), (bs_v - 10.0, zb - tp_v), (bs_v - 10.0, zb - tp_v - hs1), (bs1, zb - tp_v - hs_v), (0.0, zb - tp_v - hs_v)]
            ys_list = [-72.0, 72.0] if n_stiffeners >= 2 else [0.0]
            for yc_s in ys_list:
                _draw_iso_polygon_extruded_y(space, ox, oy, trap_xz, yc_s - ts_v / 2.0, yc_s + ts_v / 2.0, layer="S-PLATE")
                space.add_line(iso_pt(2.0, yc_s - ts_v / 2.0, zb - tp_v, ox, oy), iso_pt(2.0, yc_s - ts_v / 2.0, zb - tp_v - hs_v, ox, oy), dxfattribs={"layer": "S-WELD-DIM"})
            draw_iso_box(space, ox, oy, gap + 65.0, gap + 82.0, -yb + 10.0, -tw2, zb + bm_tf, zt - bm_tf, layer="S-STEEL-SEC")
            add_leader_callout(space, iso_pt(bs_v * 0.65, -72.0, zb - tp_v - hs1 * 0.6, ox, oy), iso_pt(bs_v + 180.0, -yb - 170.0, zb - 180.0, ox, oy), 280.0, "STIFFENED SEAT + TRAPEZOID STIFF.", text_h=24.0)

    # پرکردگی خاکستری ملایم لبه‌های قابل‌مشاهده بال (سبک دیتیل زاگرس برای خوانایی ۳بعدی)
    _draw_iso_flange_solid(space, [
        iso_pt(gap + cope_l, -yb, zt - bm_tf, ox, oy), iso_pt(gap + L_bm, -yb, zt - bm_tf, ox, oy),
        iso_pt(gap + L_bm, -yb, zt, ox, oy), iso_pt(gap + cope_l, -yb, zt, ox, oy),
    ])
    _draw_iso_flange_solid(space, [
        iso_pt(gap, -yb, zb, ox, oy), iso_pt(gap + L_bm, -yb, zb, ox, oy),
        iso_pt(gap + L_bm, -yb, zb + bm_tf, ox, oy), iso_pt(gap, -yb, zb + bm_tf, ox, oy),
    ])
    if support_kind == "BEAM_WEB":
        _draw_iso_flange_solid(space, [
            iso_pt(-16.0 / 2.0 - 120.0, -520.0, zt - 26.0, ox, oy), iso_pt(-16.0 / 2.0 + 120.0, -520.0, zt - 26.0, ox, oy),
            iso_pt(-16.0 / 2.0 + 120.0, -520.0, zt, ox, oy), iso_pt(-16.0 / 2.0 - 120.0, -520.0, zt, ox, oy),
        ])
    # نشانگرهای دایره‌ای جهت دید (سبک زاگرس: 1/2 برای تیر-تیر و 3/4 برای تیر-ستون)
    v_top, v_bot = ("2", "1") if support_kind == "BEAM_WEB" else ("4", "3")
    vx1, vy1 = iso_pt(140.0, 260.0, zt + 430.0, ox, oy)
    vx2, vy2 = iso_pt(80.0, -340.0, zb - 360.0, ox, oy)
    _draw_iso_view_bubble(space, vx1, vy1, v_top, point_angle_deg=-90.0, radius=62.0)
    _draw_iso_view_bubble(space, vx2, vy2, v_bot, point_angle_deg=35.0, radius=62.0)

    bx, by = iso_pt(gap + L_bm * 0.72, 0.0, zt + 32.0, ox, oy)
    lbl_b = "JOIST" if support_kind == "BEAM_WEB" else "BEAM"
    add_text(space, lbl_b, bx, by, 34.0, layer="S-TEXT-NOTE", style="STYLE_TITLE", rotation=30.0, center=True)
