# -*- coding: utf-8 -*-
"""
reports/dxf/sheet_beam_bracing.py
تولید شیت استاندارد AutoCAD جزئیات مهار جانبی بال پایینی تیرهای خمشی (Fly-Brace — S-07):
  - سمت چپ: جدول جامع مقاطع تیرهای مدل (Beam Section | ry | E/Fy | Lb | Lb-selected | Angle | Stiffener)
  - بالا راست: یادداشت‌های اجرایی مهار جانبی و ضوابط مبحث ۱۰
  - پایین راست: دو دیتیل اجرایی کامل در مقیاس ۱:۱۰ کنار هم:
      ۱) جزئیات مهار بال پایین در وسط تیرهای خمشی — تیر در راستای عرشه فولادی (موج‌های ذوزنقه‌ای + دال ۱۳۰mm)
      ۲) جزئیات مهار بال پایین در وسط تیرهای خمشی — تیر عمود بر راستای عرشه فولادی (دال ۱۳۰mm + خط تخت عرشه)
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Tuple

from ezdxf.enums import TextEntityAlignment

from core.models import StructuralModelSnapshot
from design.beam_bracing import BeamBracingResult
from reports.dxf.cad_standards import (
    A1SheetManager,
    add_detail_title,
    add_fillet_weld_symbol,
    add_leader_callout,
    add_linear_dim,
    add_rect_hatch,
    add_text,
    draw_cad_table,
)


def _draw_rect(space, x: float, y: float, w: float, h: float, layer: str = "S-STEEL-MAIN") -> None:
    space.add_lwpolyline([(x, y), (x + w, y), (x + w, y + h), (x, y + h)], close=True, dxfattribs={"layer": layer})


def _round_down_lb_cm(lb_cm: float) -> int:
    """رند کردن محافظه‌کارانه Lb به پایین (مضرب ۵۰cm یا ۲۵cm) مشابه ستون Lb-selected."""
    if lb_cm >= 300.0:
        return int(math.floor(lb_cm / 50.0) * 50)
    if lb_cm >= 100.0:
        return int(math.floor(lb_cm / 25.0) * 25)
    return int(math.floor(lb_cm / 10.0) * 10)


def _draw_flybrace_detail(
    space,
    x_beam_center: float,
    y_top_flange: float,
    parallel_to_deck: bool,
    gov_item: Optional[BeamBracingResult],
) -> None:
    """ترسیم دقیق ۱:۱ (واحد mm) دیتیل اجرایی Fly-Brace (عرشه فولادی، دال ۱۳۰mm، صفحه مدفون، گل‌میخ و نبشی ۴۵°)."""
    d = max(550.0, min(920.0, (gov_item.d_mm if gov_item else 750.0)))
    bf = max(220.0, min(360.0, (gov_item.bf_mm if gov_item else 280.0)))
    tf = max(18.0, min(32.0, (gov_item.tf_mm if gov_item else 22.0)))
    tw = max(12.0, min(20.0, (gov_item.tw_mm if gov_item else 14.0)))
    hw = d - 2.0 * tf

    slab_h = 130.0
    rib_h = 55.0
    deck_l = x_beam_center - d - 420.0
    deck_r = x_beam_center + bf / 2.0 + 180.0

    ang_name = gov_item.selected_profile if gov_item and gov_item.selected_profile != "-" else "L80x8"
    ang_leg = max(60.0, min(120.0, float("".join(c for c in ang_name.split("x")[0] if c.isdigit()) or 80)))
    aw_mm = gov_item.weld_aw_mm if (gov_item and gov_item.weld_aw_mm > 0) else 6.0
    ep_l = max(160.0, gov_item.embed_plate_l_mm if gov_item else 180.0)
    ep_w = max(150.0, gov_item.embed_plate_w_mm if gov_item else (180.0 if parallel_to_deck else 150.0))
    ep_t = max(12.0, gov_item.embed_plate_t_mm if gov_item else 15.0)
    n_studs = gov_item.stud_count if gov_item else 4
    d_stud = gov_item.stud_diam_mm if gov_item else 16.0
    st_t = gov_item.stiffener_thickness_mm if (gov_item and gov_item.stiffener_needed) else 12.0
    st_w = gov_item.stiffener_width_each_mm if (gov_item and gov_item.stiffener_needed) else (bf - tw) / 2.0

    # ۱) دال بتنی ۱۳۰mm، مش آرماتور و عرشه فولادی (موج‌دار یا تخت)
    y_slab_top = y_top_flange + slab_h
    space.add_line((deck_l, y_slab_top), (deck_r, y_slab_top), dxfattribs={"layer": "S-STEEL-MAIN"})
    space.add_line((deck_l, y_top_flange), (deck_l, y_slab_top), dxfattribs={"layer": "S-WELD-DIM"})
    space.add_line((deck_r, y_top_flange), (deck_r, y_slab_top), dxfattribs={"layer": "S-WELD-DIM"})
    add_rect_hatch(space, deck_l, y_top_flange + rib_h, deck_r - deck_l, slab_h - rib_h, pattern="AR-CONC", scale=2.2, layer="S-HATCH-CONC", color=8)

    y_reb = y_slab_top - 32.0
    space.add_line((deck_l + 15.0, y_reb), (deck_r - 15.0, y_reb), dxfattribs={"layer": "S-HIDDEN"})
    rx = deck_l + 60.0
    while rx < deck_r - 40.0:
        space.add_circle((rx, y_reb - 8.0), radius=5.5, dxfattribs={"layer": "S-PLATE"})
        rx += 140.0

    if parallel_to_deck:
        pts_wave: List[Tuple[float, float]] = [(deck_l, y_top_flange)]
        wx = deck_l
        pitch = 220.0
        while wx + pitch <= deck_r + 10.0:
            pts_wave.extend([
                (wx + 25.0, y_top_flange + rib_h),
                (wx + 115.0, y_top_flange + rib_h),
                (wx + 140.0, y_top_flange),
                (wx + pitch, y_top_flange),
            ])
            wx += pitch
        space.add_lwpolyline(pts_wave, dxfattribs={"layer": "S-PLATE"})
    else:
        space.add_line((deck_l, y_top_flange), (deck_r, y_top_flange), dxfattribs={"layer": "S-PLATE"})
        space.add_line((deck_l, y_top_flange + rib_h), (deck_r, y_top_flange + rib_h), dxfattribs={"layer": "S-HIDDEN"})

    add_linear_dim(space, (deck_l, y_top_flange), (deck_l, y_slab_top), distance=-70.0, angle=90.0, dimstyle="DIM_1_10")

    # ۲) مقطع I تیر اصلی + سخت‌کننده جان تمام‌ارتفاع + برشگیر روی بال بالا
    y_bot = y_top_flange - d
    _draw_rect(space, x_beam_center - bf / 2.0, y_top_flange - tf, bf, tf, layer="S-STEEL-COL")
    _draw_rect(space, x_beam_center - bf / 2.0, y_bot, bf, tf, layer="S-STEEL-COL")
    _draw_rect(space, x_beam_center - tw / 2.0, y_bot + tf, tw, hw, layer="S-STEEL-COL")
    add_rect_hatch(space, x_beam_center - bf / 2.0, y_top_flange - tf, bf, tf, pattern="ANSI31", scale=10.0, layer="S-HATCH-STEEL", color=1)
    add_rect_hatch(space, x_beam_center - bf / 2.0, y_bot, bf, tf, pattern="ANSI31", scale=10.0, layer="S-HATCH-STEEL", color=1)
    add_rect_hatch(space, x_beam_center - tw / 2.0, y_bot + tf, tw, hw, pattern="ANSI31", scale=10.0, layer="S-HATCH-STEEL", color=1)

    if gov_item is None or gov_item.stiffener_needed:
        w_st_vis = min((bf - tw) / 2.0 - 4.0, max(50.0, st_w))
        _draw_rect(space, x_beam_center - tw / 2.0 - w_st_vis, y_bot + tf, w_st_vis, hw, layer="S-WELD-DIM")
        _draw_rect(space, x_beam_center + tw / 2.0, y_bot + tf, w_st_vis, hw, layer="S-WELD-DIM")

    space.add_line((x_beam_center, y_top_flange), (x_beam_center, y_top_flange + 92.0), dxfattribs={"layer": "S-STEEL-MAIN"})
    _draw_rect(space, x_beam_center - 12.0, y_top_flange + 88.0, 24.0, 10.0, layer="S-STEEL-MAIN")

    # ۳) صفحه مدفون در زیر دال + گل‌میخ‌های کله‌دار + ورق گاست بالا (F.W.P.)
    dx_brace = d * 0.92
    x_ep = x_beam_center - bf / 2.0 - dx_brace
    _draw_rect(space, x_ep - ep_l / 2.0, y_top_flange - ep_t, ep_l, ep_t, layer="S-PLATE")

    for sx in (-ep_l * 0.28, ep_l * 0.28):
        space.add_line((x_ep + sx, y_top_flange), (x_ep + sx, y_top_flange + 95.0), dxfattribs={"layer": "S-STEEL-MAIN"})
        _draw_rect(space, x_ep + sx - 11.0, y_top_flange + 90.0, 22.0, 10.0, layer="S-STEEL-MAIN")
    add_text(space, f"{n_studs}Ø{int(round(d_stud))}", x_ep, y_slab_top + 42.0, 28.0, layer="S-TEXT-NOTE", center=True)

    g_top_w, g_top_h = 180.0, 165.0
    _draw_rect(space, x_ep - g_top_w / 2.0, y_top_flange - ep_t - g_top_h, g_top_w, g_top_h, layer="S-WELD-DIM")
    add_linear_dim(space, (x_ep - g_top_w / 2.0, y_top_flange - ep_t - g_top_h), (x_ep + g_top_w / 2.0, y_top_flange - ep_t - g_top_h), distance=-42.0, angle=0.0, dimstyle="DIM_1_10")

    add_leader_callout(
        space, (x_ep - ep_l / 2.0, y_top_flange - ep_t * 0.5),
        (x_ep - ep_l / 2.0 - 45.0, y_top_flange - 120.0), -255.0,
        f"PL{ep_l:.0f}x{ep_w:.0f}x{ep_t:.0f}", text_h=22.0,
    )
    add_text(space, "F.W.P.", x_ep - ep_l / 2.0 - 95.0, y_top_flange - 55.0, 22.0, layer="S-TEXT-NOTE", align=TextEntityAlignment.MIDDLE_RIGHT)
    add_leader_callout(
        space, (x_ep + g_top_w / 2.0, y_top_flange - ep_t - 50.0),
        (x_ep + g_top_w / 2.0 + 40.0, y_top_flange - ep_t - 50.0), 210.0,
        f"PL150x60x{max(12.0, st_t):.0f}", text_h=21.0,
    )

    # ۴) ورق گاست پایین متصل به بال پایینی و جان تیر + نبشی مایل ۴۵ درجه + جوش‌ها
    g_bot_w, g_bot_h = 190.0, 175.0
    x_gb_r = x_beam_center - tw / 2.0
    x_gb_l = x_gb_r - g_bot_w
    y_gb_b = y_bot + tf
    _draw_rect(space, x_gb_l, y_gb_b, g_bot_w, g_bot_h, layer="S-WELD-DIM")
    add_leader_callout(
        space, (x_gb_l, y_gb_b + 30.0),
        (x_gb_l - 80.0, y_bot - 95.0), -220.0,
        f"PL{g_bot_w:.0f}x{g_bot_h:.0f}x{max(12.0, st_t):.0f}", text_h=22.0,
    )

    p1 = (x_ep + 10.0, y_top_flange - ep_t - 35.0)
    p2 = (x_gb_r - 25.0, y_gb_b + 35.0)
    dx, dy = p2[0] - p1[0], p2[1] - p1[1]
    L_b = max(10.0, math.hypot(dx, dy))
    ux, uy = dx / L_b, dy / L_b
    nx, ny = -uy, ux

    half_l = ang_leg * 0.50
    t_vis = max(10.0, ang_leg * 0.14)
    poly_ang = [
        (p1[0] + nx * half_l, p1[1] + ny * half_l),
        (p2[0] + nx * half_l, p2[1] + ny * half_l),
        (p2[0] - nx * half_l, p2[1] - ny * half_l),
        (p1[0] - nx * half_l, p1[1] - ny * half_l),
    ]
    space.add_lwpolyline(poly_ang, close=True, dxfattribs={"layer": "S-STEEL-SEC"})
    space.add_line(
        (p1[0] + nx * (half_l - t_vis), p1[1] + ny * (half_l - t_vis)),
        (p2[0] + nx * (half_l - t_vis), p2[1] + ny * (half_l - t_vis)),
        dxfattribs={"layer": "S-STEEL-SEC"},
    )

    mx, my = (p1[0] + p2[0]) / 2.0, (p1[1] + p2[1]) / 2.0
    ang_deg = math.degrees(math.atan2(dy, dx))
    add_text(
        space, f"{ang_name} (L={gov_item.brace_length_mm:.0f}mm)" if gov_item else ang_name,
        mx + nx * (half_l + 32.0), my + ny * (half_l + 32.0),
        24.0, layer="S-TEXT-NOTE", center=True, rotation=ang_deg,
    )

    r_arc = 155.0
    space.add_arc((p2[0], p2[1]), radius=r_arc, start_angle=90.0, end_angle=135.0, dxfattribs={"layer": "S-WELD-DIM"})
    add_text(space, f"{gov_item.brace_angle_deg:.0f}°" if gov_item else "45°", p2[0] - 62.0, p2[1] + r_arc + 22.0, 22.0, layer="S-TEXT-NOTE", center=True)

    add_fillet_weld_symbol(space, (x_ep - g_top_w * 0.35, y_top_flange - ep_t - g_top_h), dir_x=-1.0, dir_y=-1.0, aw_mm=aw_mm, scale=0.72)
    add_fillet_weld_symbol(space, (p2[0] - ux * 60.0, p2[1] - uy * 60.0), dir_x=-1.0, dir_y=1.0, aw_mm=aw_mm, scale=0.72)
    add_fillet_weld_symbol(space, (x_gb_r - g_bot_w * 0.4, y_bot), dir_x=-1.0, dir_y=-1.0, aw_mm=max(6.0, aw_mm), scale=0.72)

    ttl = (
        "BOTTOM FLANGE BRACING — PARALLEL TO METAL DECK"
        if parallel_to_deck
        else "BOTTOM FLANGE BRACING — PERPENDICULAR TO METAL DECK"
    )
    add_detail_title(
        space, title=ttl, scale_text="SC. 1:10",
        x_center=x_beam_center - dx_brace * 0.48,
        y_line=y_bot - 225.0,
        width=1680.0, title_h=38.0,
    )


def build_beam_bracing_detail_sheet(
    sheet_mgr: A1SheetManager,
    snap: StructuralModelSnapshot,
    bracing_results: Optional[List[BeamBracingResult]] = None,
    sheet_code: str = "S-07",
) -> int:
    """تولید شیت اجرایی A1 مهار جانبی بال پایینی تیرهای خمشی (Fly-Brace) شامل جدول Lb و دو دیتیل ۱:۱۰."""
    sec_map: Dict[str, Dict[str, Any]] = {}
    gov_item: Optional[BeamBracingResult] = None

    if bracing_results:
        for r in bracing_results:
            if r.bracing_needed and (gov_item is None or r.pu_axial_kN > gov_item.pu_axial_kN):
                gov_item = r
            prev = sec_map.get(r.beam_section)
            if prev is None or (r.lb_max_m < prev["lb_m"]):
                e_over_fy = int(round(200_000.0 / max(1.0, r.fy_mpa)))
                lb_cm = round(r.lb_max_m * 100.0)
                sec_map[r.beam_section] = {
                    "sec": r.beam_section,
                    "ry_cm": f"{r.ry_mm / 10.0:.2f}",
                    "e_fy": str(e_over_fy),
                    "lb_m": r.lb_max_m,
                    "lb_cm": str(lb_cm),
                    "lb_sel": str(_round_down_lb_cm(lb_cm)),
                    "angle": r.selected_profile if r.bracing_needed else "-",
                    "stiff": f"2x{r.stiffener_width_each_mm:.0f}x{r.stiffener_thickness_mm:.0f}" if r.stiffener_needed else "-",
                }

    # اگر منوی ۸ هنوز اجرا نشده بود، جدول Lb را خودکار از تیرهای گیردار مدل استخراج کن
    if not sec_map and snap and snap.beams:
        for bm in snap.beams.values():
            if bm.pin_status != "Fixed" or not bm.section or not bm.section.is_valid_geometry:
                continue
            s = bm.section
            if s.tf <= 1e-4 or s.tw <= 1e-4 or s.shape_family in ("PIPE", "RECT"):
                continue
            if bm.section_name in sec_map:
                continue
            fy_mpa = bm.material.fy_mpa if bm.material else 240.0
            ry_fac = bm.material.ry if bm.material else 1.15
            hw = max(0.01, s.d - 2.0 * s.tf)
            area = s.area if s.area > 1e-6 else (2.0 * s.bf * s.tf + hw * s.tw)
            i22 = s.i22 if s.i22 > 1e-9 else (2.0 * s.tf * (s.bf ** 3) / 12.0 + hw * (s.tw ** 3) / 12.0)
            ry_m = s.r22 if s.r22 > 1e-6 else math.sqrt(i22 / max(1e-9, area))
            lb_cm = round(0.17 * ry_m * (200_000.0 / max(1.0, ry_fac * fy_mpa)) * 100.0)
            sec_map[bm.section_name] = {
                "sec": bm.section_name,
                "ry_cm": f"{ry_m * 100.0:.2f}",
                "e_fy": str(int(round(200_000.0 / max(1.0, fy_mpa)))),
                "lb_m": lb_cm / 100.0,
                "lb_cm": str(lb_cm),
                "lb_sel": str(_round_down_lb_cm(lb_cm)),
                "angle": "See Detail",
                "stiff": "Full Depth",
            }

    if not sec_map:
        return 0

    box = sheet_mgr.add_sheet(
        sheet_title="BEAM LATERAL BRACING (FLY-BRACE) DETAILS & Lb SCHEDULE",
        sheet_code=sheet_code,
        scale_label="1:10",
    )
    msp = sheet_mgr.msp

    headers = ["BEAM SEC", "ry (cm)", "E/Fy", "Lb (cm)", "Lb-SEL (cm)", "ANGLE", "STIFFENER"]
    col_widths = [540.0, 340.0, 290.0, 330.0, 380.0, 380.0, 440.0]
    rows = [
        [v["sec"], v["ry_cm"], v["e_fy"], v["lb_cm"], v["lb_sel"], v["angle"], v["stiff"]]
        for _k, v in sorted(sec_map.items(), key=lambda kv: kv[0])[:42]
    ]
    draw_cad_table(
        msp, x0=box["x_min"], y_top=box["y_max"],
        title="BEAM LATERAL BRACING SCHEDULE (MABHAS 10 — CLAUSE 10-3-2-8)",
        headers=headers, rows=rows, col_widths=col_widths,
        row_h=84.0, hdr_h=120.0, title_h=105.0, text_h=25.0,
    )

    x_sep = box["x_min"] + sum(col_widths) + 180.0
    msp.add_line((x_sep, box["full_y_min"]), (x_sep, box["y_max"]), dxfattribs={"layer": "S-WELD-DIM"})

    x_note = x_sep + 180.0
    y_note = box["y_max"] - 90.0
    notes_lines = [
        "GENERAL NOTES — BEAM LATERAL BRACING (AISC 360 APP.6 / MABHAS 10):",
        "1. TOP FLANGE IS CONTINUOUSLY RESTRAINED BY COMPOSITE DECK & SHEAR STUDS.",
        "2. PROVIDE BOTTOM FLANGE FLY-BRACE PER DETAILS BELOW WHEREVER UNBRACED SPAN > Lb-SELECTED.",
        "3. SECONDARY BEAMS FRAMING INTO MAIN BEAMS MAY BE CONSIDERED AS LATERAL BRACING POINTS.",
        "4. FIRST LATERAL BRACE NEAR PLASTIC HINGE: LOCATE AT END OF CONNECTION + d/2.",
        "5. ALL FIELD WELDS E70XX; EMBEDDED PLATE ANCHORS CAST-IN-PLACE HEADED STUDS (f'c >= 25 MPa).",
    ]
    for idx, line in enumerate(notes_lines):
        add_text(
            msp, line, x_note, y_note - idx * 82.0,
            34.0 if idx == 0 else 28.0,
            layer="S-TEXT-TITLE" if idx == 0 else "S-TEXT-NOTE",
            style="STYLE_TITLE" if idx == 0 else "STYLE_ENG",
        )

    y_flange = box["y_max"] - 1420.0
    _draw_flybrace_detail(msp, x_beam_center=x_sep + 1950.0, y_top_flange=y_flange, parallel_to_deck=True, gov_item=gov_item)
    _draw_flybrace_detail(msp, x_beam_center=x_sep + 4100.0, y_top_flange=y_flange, parallel_to_deck=False, gov_item=gov_item)

    return 1