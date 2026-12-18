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
            draw_iso_box(space, ox, oy, 0.0, 150.0, -tw2 - 14.0, -tw2, zb + beam_tf + 50.0, zt - beam_tf - 50.0, layer="S-STEEL-SEC")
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