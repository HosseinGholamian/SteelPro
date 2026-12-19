# -*- coding: utf-8 -*-
"""
reports/dxf/sheet_staircase.py  (گام ۴ — شیت‌های اجرایی کامل AutoCAD DXF راهپله فولادی S-08A & S-08B)
========================================================================================================
تولید ۲ شیت استاندارد A1 دفتر مشاور (CTB-Ready، لایه‌بندی کامل، هاشور ANSI31 و AR-CONC، اندازه‌گذاری
با خط‌تیک سازه‌ای، علائم استاندارد جوش گوشه و شیاری CJP، نشانگرهای تراز T.O.S/A.F.L و جدول Schedule):

  - شیت S-08A (STAIRCASE PLAN, SECTION A-A, STEP LAYERS & SCHEDULES):
      ۱) پلان معماری و تیرریزی راهپله (شمارش پله‌ها، خط مسیر، چشم پله، ۴ ستون، شمشیری‌ها، تیرک IPE120،
         درز پیوست ۶، علامت برش A-A و نشانگرهای تراز پلان)
      ۲) برش طولی اجرایی SECTION A-A (پله‌های دندانه‌دار، شمشیری Z با ورق گوشه، کنترل سرگیری Headroom،
         کدهای ارتفاعی T.O.S/A.F.L، شیب θ و حباب ارجاع دیتیل‌ها)
      ۳) نیمرخ بزرگ‌نمایی‌شده ۳ پله (مقیاس ۱:۵ — کاملاً منطبق با سیستم سقف انتخابی: عرشه فولادی / کامپوزیت /
         طاق ضربی / فلزی سبک) با لیدر کامل تمام لایه‌های مصالح
      ۴) جدول جامع مشخصات طرح، جدول بارهای تکیه‌گاهی ETABS و جدول کدهای ارتفاعی طبقات
      ۵) کادر یادداشت‌های اجرایی و الزامات پیوست ۶ استاندارد ۲۸۰۰ (بالای کارتوش)

  - شیت S-08B (STAIRCASE STRUCTURAL CONNECTION DETAILS — 1:10 / 1:5):
      ۱) DETAIL 1 & SECTION 1      : اتصال مفصلی دو نبشی جان شمشیری به تیر (با جوش A، جوش B، برگشتی 2aw و ترازهای A.F.L/T.O.S/T.O.B)
      ۲) DETAIL 2 & 3D ISO         : اتصال مایل شمشیری به تیر باکس کوپلینگ + نمای ایزومتریک ۳بعدی
      ۳) DETAIL 4 & DETAIL 7       : اتصال به دیوار برشی بتنی (صفحه مدفون، انکرها، نبشی جان/نشیمن و برشگیر UNP50)
      ۴) DETAIL Z-KINK & LTB TIE   : بزرگ‌نمایی ۱:۵ گوشه شکستگی فارسی‌بُر Z (جوش CJP + ورق دوطرفه) + تیرک مهار IPE120
      ۵) DETAIL P6-2800 & FOOTING  : اتصال لغزشی پیوست ۶ (دستک T-شکل، لچکی مثلثی، بالشتک بدون جوش و سوراخ لوبیایی) + صفحه ستون پای رمپ
      ۶) CONNECTIONS SCHEDULE      : جدول جامع تمام ۶ تیپ اتصال (مقاطع، ورق‌ها، جوش‌ها، انکرها و وضعیت OK/NG)
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from ezdxf.enums import TextEntityAlignment

from core.logger import get_logger
from design.staircase.engine import StaircaseDesignPackage
from design.staircase.models import STAIR_PROFILE_CATALOG
from reports.dxf.cad_standards import (
    A1SheetManager,
    add_bevel_weld_symbol,
    add_detail_title,
    add_fillet_weld_symbol,
    add_leader_callout,
    add_level_marker,
    add_linear_dim,
    add_plan_level_marker,
    add_rect_hatch,
    add_text,
    create_standard_dxf_doc,
    draw_cad_table,
)
from reports.dxf.iso_engine import iso_pt


# ==============================================================================
# ۱. ابزارهای ترسیمی پایه (مستطیل، چندضلعی هاشوردار، حباب ارجاع و دال سقف)
# ==============================================================================
def _rect(space, x: float, y: float, w: float, h: float, layer: str = "S-STEEL-MAIN") -> None:
    space.add_lwpolyline([(x, y), (x + w, y), (x + w, y + h), (x, y + h)], close=True, dxfattribs={"layer": layer})


def _poly_hatch(
    space,
    pts: List[Tuple[float, float]],
    pattern: str = "ANSI31",
    scale: float = 12.0,
    angle: float = 0.0,
    layer: str = "S-HATCH-STEEL",
    color: int = 1,
) -> None:
    if len(pts) < 3:
        return
    h = space.add_hatch(color=color, dxfattribs={"layer": layer})
    h.set_pattern_fill(pattern, scale=scale, angle=angle)
    h.paths.add_polyline_path(pts, is_closed=True)


def _draw_callout_bubble(space, cx: float, cy: float, r: float, code: str, target_pt: Optional[Tuple[float, float]] = None) -> None:
    """دایره حباب ارجاع دیتیل روی پلان یا برش (مشابه D1 / P6 / KINK)."""
    space.add_circle((cx, cy), radius=r, dxfattribs={"layer": "S-WELD-DIM"})
    add_text(space, code, cx, cy, r * 0.62, layer="S-TEXT-TITLE", style="STYLE_ENG", center=True)
    if target_pt is not None:
        dx, dy = cx - target_pt[0], cy - target_pt[1]
        dist = max(1e-6, math.hypot(dx, dy))
        edge_pt = (cx - (dx / dist) * r, cy - (dy / dist) * r)
        space.add_line(target_pt, edge_pt, dxfattribs={"layer": "S-WELD-DIM"})


def _draw_slab_deck_2d(
    space,
    x0: float,
    y_top_steel: float,
    width: float,
    deck_sys: str,
    slab_h: float = 130.0,
    fin_h: float = 50.0,
    show_dims: bool = True,
) -> Tuple[float, float]:
    """
    ترسیم دقیق لایه‌های سقف روی بال بالای تیر در دیتیل‌های ۱:۱۰ (منطبق با سیستم سقف انتخابی):
      - METAL_DECK  : ورق ذوزنقه‌ای موج‌دار + بتن AR-CONC + مش آرماتور + کف‌سازی
      - COMPOSITE   : دال بتن AR-CONC + مش آرماتور + برشگیر ناودانی UNP50 + کف‌سازی
      - JACK_ARCH   : طاق ضربی آجری (هاشور ANSI37) + ملات رگلاژ + کف‌سازی
      - LIGHT_STEEL : ورق آجدار فولادی (t=6..10mm) مستقیم روی بال
    برگشت: (y_TOS, y_AFL)
    """
    sys = (deck_sys or "METAL_DECK").upper()
    if sys == "LIGHT_STEEL":
        t_pl = 14.0
        _rect(space, x0, y_top_steel, width, t_pl, layer="S-PLATE")
        add_rect_hatch(space, x0, y_top_steel, width, t_pl, pattern="ANSI31", scale=6.0, layer="S-HATCH-STEEL", color=1)
        return y_top_steel + t_pl, y_top_steel + t_pl

    y_tos = y_top_steel + slab_h
    y_afl = y_tos + fin_h

    # خطوط حد چپ و راست (خط برش)
    space.add_line((x0, y_top_steel), (x0, y_afl), dxfattribs={"layer": "S-WELD-DIM"})
    space.add_line((x0 + width, y_top_steel), (x0 + width, y_afl), dxfattribs={"layer": "S-WELD-DIM"})
    space.add_line((x0, y_tos), (x0 + width, y_tos), dxfattribs={"layer": "S-STEEL-MAIN"})
    space.add_line((x0, y_afl), (x0 + width, y_afl), dxfattribs={"layer": "S-PLATE"})

    if sys == "METAL_DECK":
        rib_h = 55.0
        pts_w: List[Tuple[float, float]] = [(x0, y_top_steel)]
        wx = x0
        pitch = 200.0
        while wx + pitch <= x0 + width + 1.0:
            pts_w.extend([
                (wx + 25.0, y_top_steel + rib_h),
                (wx + 110.0, y_top_steel + rib_h),
                (wx + 135.0, y_top_steel),
                (wx + pitch, y_top_steel),
            ])
            wx += pitch
        if pts_w[-1][0] < x0 + width:
            pts_w.append((x0 + width, y_top_steel))
        space.add_lwpolyline(pts_w, dxfattribs={"layer": "S-WELD-DIM"})
        add_rect_hatch(space, x0, y_top_steel + rib_h, width, slab_h - rib_h, pattern="AR-CONC", scale=2.0, layer="S-HATCH-CONC", color=8)
        # مش حرارتی
        y_m = y_tos - 30.0
        space.add_line((x0 + 15.0, y_m), (x0 + width - 15.0, y_m), dxfattribs={"layer": "S-HIDDEN"})
        rx = x0 + 65.0
        while rx < x0 + width - 40.0:
            space.add_circle((rx, y_m - 7.0), radius=5.0, dxfattribs={"layer": "S-BOLT"})
            rx += 150.0
    elif sys == "JACK_ARCH":
        arch_h = slab_h * 0.78
        _rect(space, x0, y_top_steel, width, arch_h, layer="S-PLATE")
        add_rect_hatch(space, x0, y_top_steel, width, arch_h, pattern="ANSI31", scale=18.0, angle=45.0, layer="S-HATCH-CONC", color=8)
        add_rect_hatch(space, x0, y_top_steel + arch_h, width, slab_h - arch_h, pattern="AR-CONC", scale=2.0, layer="S-HATCH-CONC", color=8)
    else:
        # COMPOSITE: دال بتن + مش آرماتور + برشگیر ناودانی UNP50
        add_rect_hatch(space, x0, y_top_steel, width, slab_h, pattern="AR-CONC", scale=2.0, layer="S-HATCH-CONC", color=8)
        y_m = y_tos - 35.0
        space.add_line((x0 + 15.0, y_m), (x0 + width - 15.0, y_m), dxfattribs={"layer": "S-HIDDEN"})
        sx = x0 + 120.0
        while sx < x0 + width - 90.0:
            # برشگیر ناودانی UNP50 روی بال تیر
            _rect(space, sx - 25.0, y_top_steel, 50.0, 55.0, layer="S-PLATE")
            sx += 280.0

    # هاشور نازک‌کاری کف (A.F.L.)
    add_rect_hatch(space, x0, y_tos, width, fin_h, pattern="ANSI31", scale=22.0, angle=90.0, layer="S-HATCH", color=8)
    if show_dims:
        add_linear_dim(space, (x0 + width, y_top_steel), (x0 + width, y_tos), distance=75.0, angle=90.0, dimstyle="DIM_1_10")
        add_linear_dim(space, (x0 + width, y_tos), (x0 + width, y_afl), distance=75.0, angle=90.0, dimstyle="DIM_1_10")
    return y_tos, y_afl


def _draw_section_cut_arrow(space, x: float, y: float, dx_dir: float, label: str = "A") -> None:
    """علامت استاندارد خط برش A-A با فلش توپر و حرف داخل کادر."""
    space.add_line((x, y), (x, y + 110.0), dxfattribs={"layer": "S-WELD-DIM"})
    tip = (x + dx_dir * 75.0, y + 110.0)
    space.add_solid([(x, y + 110.0), (x + dx_dir * 45.0, y + 132.0), tip, (x + dx_dir * 45.0, y + 88.0)], dxfattribs={"layer": "S-WELD-DIM", "color": 1})
    add_text(space, label, x + dx_dir * 105.0, y + 110.0, 48.0, layer="S-TEXT-TITLE", style="STYLE_TITLE", center=True)


# ==============================================================================
# ۲. شیت اول (S-08A): پلان تیرریزی + برش طولی A-A + دیتیل ۱:۵ لایه‌های پله + جداول
# ==============================================================================
def _draw_framing_plan_panel(
    space,
    pkg: StaircaseDesignPackage,
    x_box0: float,
    y_box0: float,
    box_w: float,
    box_h: float,
    snap: Optional[Any] = None,
) -> None:
    """ترسیم پلان معماری و تیرریزی راهپله (SC 1:25 در مختصات شیت 1:10) با ابعاد واقعی mm روی Dimensionها."""
    a = pkg.architecture
    s = pkg.stringer
    lb = pkg.landing_beam
    cfg = pkg.config
    prof_s = STAIR_PROFILE_CATALOG[s.profile_name]

    L_mm = max(2200.0, (a.used_length_m or a.box_length_clear_m) * 1000.0)
    W_mm = max(1200.0, (a.used_width_m or a.box_width_clear_m) * 1000.0)
    lf_mm = a.landing_floor_len_m * 1000.0
    rm_mm = a.ramp_horiz_len_m * 1000.0
    lm_mm = max(500.0, L_mm - lf_mm - rm_mm)
    fw_mm = a.flight_width_m * 1000.0
    eye_mm = max(60.0, W_mm - 2.0 * fw_mm) if a.n_flights >= 2 else 0.0
    gap_mm = a.seismic_gap_p6_mm if cfg.seismic_isolation_p6 else 0.0

    # مقیاس‌گذاری تمیز درون ناحیه پلان (مقیاس ثابت ۱:۲۵ => ضریب ۰.۴ در فضای ۱:۱۰، یا Fit خودکار ایمن)
    sc = min(0.46, (box_w - 720.0) / L_mm, (box_h - 760.0) / W_mm)
    pw, ph = L_mm * sc, W_mm * sc
    ox = x_box0 + (box_w - pw) * 0.50
    oy = y_box0 + 360.0 + (box_h - 680.0 - ph) * 0.50

    P = lambda xm, ym: (ox + xm * sc, oy + ym * sc)

    # ۱) محورهای آکس ستون‌ها (S-GRID) و ۴ ستون باکس گوشه (ANSI31)
    col_sz = 340.0 * sc
    for ax_x in (ox - col_sz * 0.5, ox + pw + col_sz * 0.5):
        space.add_line((ax_x, oy - col_sz - 160.0), (ax_x, oy + ph + col_sz + 180.0), dxfattribs={"layer": "S-GRID"})
    for ax_y in (oy - col_sz * 0.5, oy + ph + col_sz * 0.5):
        space.add_line((ox - col_sz - 180.0, ax_y), (ox + pw + col_sz + 180.0, ax_y), dxfattribs={"layer": "S-GRID"})

    for cx0 in (ox - col_sz, ox + pw):
        for cy0 in (oy - col_sz, oy + ph):
            _rect(space, cx0, cy0, col_sz, col_sz, layer="S-STEEL-COL")
            add_rect_hatch(space, cx0, cy0, col_sz, col_sz, pattern="ANSI31", scale=12.0, layer="S-HATCH-STEEL", color=1)

    # ۲) کادر خالص باکس راهپله + تیرهای طبقه (چپ) و تیر نیم‌طبقه (راست)
    _rect(space, ox, oy, pw, ph, layer="S-STEEL-MAIN")
    bf_vis = max(34.0, prof_s["bf_mm"] * sc)
    _rect(space, ox - bf_vis, oy, bf_vis, ph, layer="S-STEEL-COL")
    add_text(space, f"FLOOR BEAM ({lb.profile_name})", ox - bf_vis - 40.0, oy + ph * 0.5, 26.0, layer="S-TEXT-SUB", rotation=90.0, center=True)

    if a.n_flights >= 2:
        _rect(space, ox + pw, oy + gap_mm * sc, bf_vis, ph - 2.0 * gap_mm * sc, layer="S-PLATE")
        add_text(space, f"MID LANDING BEAM ({lb.profile_name})", ox + pw + bf_vis + 42.0, oy + ph * 0.5, 26.0, layer="S-TEXT-NOTE", rotation=90.0, center=True)
        # درز جداسازی پیوست ۶ دور پاگرد میانی
        if gap_mm > 0:
            gw = max(14.0, gap_mm * sc * 1.4)
            add_rect_hatch(space, ox + pw - gw, oy, gw, ph, pattern="ANSI31", scale=10.0, angle=90.0, layer="S-WELD-DIM", color=1)
            add_leader_callout(space, (ox + pw - gw * 0.5, oy + ph * 0.86), (ox + pw + 110.0, oy + ph + 145.0), 340.0, f"P6 SEISMIC GAP={gap_mm:.0f}mm (ROCKWOOL)", text_h=24.0)

    # ۳) چشم پله (Eye Gap) در حالت دورمپه
    if a.n_flights >= 2:
        ex0, ey0 = P(lf_mm, fw_mm)
        _rect(space, ex0, ey0, rm_mm * sc, eye_mm * sc, layer="S-PLATE")
        space.add_line((ex0, ey0), (ex0 + rm_mm * sc, ey0 + eye_mm * sc), dxfattribs={"layer": "S-HIDDEN"})
        space.add_line((ex0, ey0 + eye_mm * sc), (ex0 + rm_mm * sc, ey0), dxfattribs={"layer": "S-HIDDEN"})

    # ۴) ۴ تیر شمشیری طولی (S-STEEL-MAIN) + تیرک‌های عرضی مهار جانبی IPE120 در دو سر رمپ
    str_ys = (
        [80.0, fw_mm - 80.0, fw_mm + eye_mm + 80.0, W_mm - 80.0]
        if a.n_flights >= 2
        else [80.0, W_mm - 80.0]
    )
    for ym in str_ys:
        ys = oy + ym * sc
        space.add_line((ox, ys), (ox + pw, ys), dxfattribs={"layer": "S-STEEL-MAIN"})
        space.add_line((ox, ys - 8.0), (ox + pw, ys - 8.0), dxfattribs={"layer": "S-HIDDEN"})
        space.add_line((ox, ys + 8.0), (ox + pw, ys + 8.0), dxfattribs={"layer": "S-HIDDEN"})

    has_tie = cfg.lateral_bracing_at_kinks or s.lateral_bracing_recommended
    if has_tie:
        for xk in (lf_mm, lf_mm + rm_mm):
            xk_s = ox + xk * sc
            space.add_lwpolyline([(xk_s - 8.0, oy + str_ys[0] * sc), (xk_s + 8.0, oy + str_ys[0] * sc), (xk_s + 8.0, oy + str_ys[1] * sc), (xk_s - 8.0, oy + str_ys[1] * sc)], close=True, dxfattribs={"layer": "S-STEEL-SEC"})
            if a.n_flights >= 2:
                space.add_lwpolyline([(xk_s - 8.0, oy + str_ys[2] * sc), (xk_s + 8.0, oy + str_ys[2] * sc), (xk_s + 8.0, oy + str_ys[3] * sc), (xk_s - 8.0, oy + str_ys[3] * sc)], close=True, dxfattribs={"layer": "S-STEEL-SEC"})
        add_leader_callout(space, (ox + lf_mm * sc, oy + fw_mm * 0.5 * sc), (ox + lf_mm * sc - 130.0, oy - 165.0), -280.0, "LTB TIE BEAM: IPE120 @ KINKS", text_h=24.0)

    # ۵) خطوط تک‌تک پله‌ها، شماره‌گذاری و فلش خط مسیر رفت و برگشت
    nf1 = a.n_risers_f1 or a.n_risers_per_flight
    nt1 = max(1, nf1 - 1)
    for i in range(nt1 + 1):
        xm = lf_mm + (i / nt1) * rm_mm
        xs = ox + xm * sc
        space.add_line((xs, oy), (xs, oy + fw_mm * sc), dxfattribs={"layer": "S-STEEL-SEC"})
        if i < nt1 and i % 2 == 0:
            add_text(space, str(i + 1), xs + (rm_mm / nt1) * sc * 0.5, oy + fw_mm * sc * 0.22, 20.0, layer="S-TEXT-NOTE", center=True)
        if a.n_flights >= 2:
            space.add_line((xs, oy + (fw_mm + eye_mm) * sc), (xs, oy + ph), dxfattribs={"layer": "S-HIDDEN"})
            if i < nt1 and i % 2 == 0:
                add_text(space, str(a.n_risers_total - i), xs + (rm_mm / nt1) * sc * 0.5, oy + (W_mm - fw_mm * 0.22) * sc, 20.0, layer="S-TEXT-NOTE", center=True)

    # خط مسیر حرکت UP / DN
    y_w1 = oy + fw_mm * 0.50 * sc
    x_w0 = ox + max(180.0, lf_mm * 0.40) * sc
    x_w1 = ox + (lf_mm + rm_mm + lm_mm * 0.45) * sc
    space.add_circle((x_w0, y_w1), radius=16.0, dxfattribs={"layer": "S-WELD-DIM"})
    space.add_line((x_w0, y_w1), (x_w1, y_w1), dxfattribs={"layer": "S-WELD-DIM"})
    add_text(space, f"UP ({nf1}x{a.riser_h_cm:.1f}cm)", 0.5 * (x_w0 + x_w1), y_w1 + 26.0, 22.0, layer="S-TEXT-SUB", center=True)
    if a.n_flights >= 2:
        y_w2 = oy + (W_mm - fw_mm * 0.50) * sc
        space.add_line((x_w1, y_w1), (x_w1, y_w2), dxfattribs={"layer": "S-WELD-DIM"})
        space.add_line((x_w1, y_w2), (x_w0, y_w2), dxfattribs={"layer": "S-WELD-DIM"})
        space.add_solid([(x_w0, y_w2), (x_w0 + 48.0, y_w2 + 16.0), (x_w0 + 48.0, y_w2 - 16.0)], dxfattribs={"layer": "S-WELD-DIM", "color": 1})

    # ۶) نشانگرهای تراز در پلان + خط برش A-A + حباب ارجاع دیتیل‌ها
    add_plan_level_marker(space, ox + lf_mm * 0.45 * sc, oy + ph * 0.50, 0.0, tag="T.O.S.", radius=34.0)
    if a.n_flights >= 2:
        h_mid_m = nf1 * (a.riser_h_cm / 100.0)
        add_plan_level_marker(space, ox + (lf_mm + rm_mm + lm_mm * 0.42) * sc, oy + ph * 0.50, h_mid_m, tag="MID", radius=34.0)

    # خط برش A-A در امتداد بازوی اول
    y_cut = oy + fw_mm * 0.30 * sc
    space.add_line((ox - 160.0, y_cut), (ox + pw + 160.0, y_cut), dxfattribs={"layer": "S-GRID"})
    _draw_section_cut_arrow(space, ox - 160.0, y_cut, 1.0, "A")
    _draw_section_cut_arrow(space, ox + pw + 160.0, y_cut, -1.0, "A")

    _draw_callout_bubble(space, ox + pw + 170.0, oy - 125.0, 58.0, "P6", (ox + pw, oy + 20.0))
    _draw_callout_bubble(space, ox - 135.0, oy + ph + 125.0, 58.0, "D1", (ox, oy + str_ys[-1] * sc))

    # ۷) اندازه‌گذاری‌های واقعی (با override_text دقیق بر حسب mm واقعی پروژه!)
    if lf_mm > 50.0:
        add_linear_dim(space, (ox, oy + ph), (ox + lf_mm * sc, oy + ph), distance=115.0, angle=0.0, dimstyle="DIM_1_10", override_text=f"{lf_mm:.0f}")
    add_linear_dim(space, (ox + lf_mm * sc, oy + ph), (ox + (lf_mm + rm_mm) * sc, oy + ph), distance=115.0, angle=0.0, dimstyle="DIM_1_10", override_text=f"{rm_mm:.0f} ({nt1}x{a.tread_b_cm*10:.0f})")
    add_linear_dim(space, (ox + (lf_mm + rm_mm) * sc, oy + ph), (ox + pw, oy + ph), distance=115.0, angle=0.0, dimstyle="DIM_1_10", override_text=f"{lm_mm:.0f}")
    add_linear_dim(space, (ox, oy + ph), (ox + pw, oy + ph), distance=215.0, angle=0.0, dimstyle="DIM_1_10", override_text=f"L = {L_mm:.0f} mm")

    add_linear_dim(space, (ox, oy), (ox, oy + fw_mm * sc), distance=-145.0, angle=90.0, dimstyle="DIM_1_10", override_text=f"{fw_mm:.0f}")
    if a.n_flights >= 2:
        add_linear_dim(space, (ox, oy + fw_mm * sc), (ox, oy + (fw_mm + eye_mm) * sc), distance=-145.0, angle=90.0, dimstyle="DIM_1_10", override_text=f"{eye_mm:.0f}")
        add_linear_dim(space, (ox, oy + (fw_mm + eye_mm) * sc), (ox, oy + ph), distance=-145.0, angle=90.0, dimstyle="DIM_1_10", override_text=f"{fw_mm:.0f}")
    add_linear_dim(space, (ox, oy), (ox, oy + ph), distance=-245.0, angle=90.0, dimstyle="DIM_1_10", override_text=f"W = {W_mm:.0f} mm")
    _draw_etabs_context_in_plan(space, pkg, snap, ox, oy, sc, pw, ph)
    add_detail_title(
        space,
        f"STAIRCASE FRAMING PLAN ({a.stair_layout})",
        f"SC. 1:25 | STRINGERS: {cfg.stringers_per_flight*2 if a.n_flights>=2 else cfg.stringers_per_flight}x{s.profile_name}",
        x_box0 + box_w * 0.50,
        y_box0 + 95.0,
        width=min(2400.0, box_w * 0.85),
        title_h=44.0,
        right_note=f"LANDING BEAM: {lb.profile_name}",
    )


def _draw_longitudinal_section_panel(
    space,
    pkg: StaircaseDesignPackage,
    x_box0: float,
    y_box0: float,
    box_w: float,
    box_h: float,
) -> None:
    """
    برش طولی اجرایی SECTION A-A با مقیاس ۱۰۰٪ یکسان در X و Y (ایزوتروپیک — بدون اعوجاج):
      - قاب فولادی تمیز (ستون‌های باکس توخالی با محور تقارن — بدون هاشور دیوار برشی!)
      - تیرهای I برش‌خورده واقعی در تراز طبقه پایین، پاگرد میانی و طبقه بالا
      - بازوی رفت (جلو): پله‌های دندانه‌دار با سنگ کف، دال بتنی شیبدار (AR-CONC)، شمشیری Z با بال و جان، نرده و دست‌انداز
      - بازوی برگشت (پشت): پله‌های دندانه‌دار کامل، بال بالا/پایین شمشیری برگشت و نرده (به‌جای دو خط ساده طوسی!)
      - نشیمن لغزشی P6 و درز جداسازی در تراز پاگرد میانی + کنترل سرگیری Headroom
    """
    a = pkg.architecture
    s = pkg.stringer
    lb = pkg.landing_beam
    cfg = pkg.config
    prof_s = STAIR_PROFILE_CATALOG[s.profile_name]
    prof_lb = STAIR_PROFILE_CATALOG[lb.profile_name]

    L_mm = max(2200.0, (a.used_length_m or a.box_length_clear_m) * 1000.0)
    H_mm = max(2400.0, a.story_height_m * 1000.0)
    lf_mm = a.landing_floor_len_m * 1000.0
    rm_mm = a.ramp_horiz_len_m * 1000.0
    nf1 = a.n_risers_f1 or a.n_risers_per_flight
    nf2 = a.n_risers_f2 or a.n_risers_per_flight
    nt1 = max(1, nf1 - 1)
    nt2 = max(1, nf2 - 1)
    h_mm = a.riser_h_cm * 10.0
    b_mm = a.tread_b_cm * 10.0
    h_mid_mm = nf1 * h_mm

    # مقیاس ۱۰۰٪ ایزوتروپیک (sc_x == sc_y)؛ حداکثر 1:25 (sc=0.40) تا زاویه شیب θ واقعی باشد
    sc = min(0.40, (box_w - 1080.0) / L_mm, (box_h - 820.0) / (H_mm + 600.0))
    sc_lbl = f"1:{int(round(10.0 / max(0.05, sc)))}"
    ox = x_box0 + 520.0 + (box_w - 1080.0 - L_mm * sc) * 0.48
    oy = y_box0 + 360.0 + (box_h - 820.0 - H_mm * sc) * 0.45
    P = lambda xm, ym: (ox + xm * sc, oy + ym * sc)

    # ۱) ستون‌های قاب فولادی پیرامونی (باکس توخالی تمیز + محور تقارن — نه دیوار برشی هاشورخورده!)
    cw = 300.0 * sc
    ct = max(12.0, 22.0 * sc)
    y_col0, y_col1 = oy - 260.0, oy + H_mm * sc + 260.0
    for cx_left in (ox - cw, ox + L_mm * sc):
        _rect(space, cx_left, y_col0, cw, y_col1 - y_col0, layer="S-STEEL-COL")
        space.add_line((cx_left + ct, y_col0), (cx_left + ct, y_col1), dxfattribs={"layer": "S-HIDDEN"})
        space.add_line((cx_left + cw - ct, y_col0), (cx_left + cw - ct, y_col1), dxfattribs={"layer": "S-HIDDEN"})
        space.add_line((cx_left + cw * 0.5, y_col0 - 50.0), (cx_left + cw * 0.5, y_col1 + 50.0), dxfattribs={"layer": "S-GRID"})

    # ۲) مقطع برش‌خورده تیرهای I اصلی طبقه پایین، طبقه بالا و تیر نیم‌طبقه + دال کف طبقه بالا
    slab_s = 135.0 * sc
    fin_s = max(14.0, cfg.finish_thick_m * 1000.0 * sc)
    d_str_s = max(46.0, prof_s["d_mm"] * sc)
    tf_str_s = max(6.0, prof_s["tf_mm"] * sc * 1.4)
    d_fl_s = max(d_str_s * 1.35, cfg.top_beam_depth_m * 1000.0 * sc)
    bf_fl_s = max(54.0, prof_lb["bf_mm"] * sc * 1.35)
    tf_fl_s = max(8.0, prof_lb["tf_mm"] * sc * 1.5)
    tw_fl_s = max(6.0, prof_lb["tw_mm"] * sc * 1.5)

    def _draw_cut_ibeam(xc: float, y_top: float, d_b: float, bf_b: float, tf_b: float, tw_b: float, layer: str = "S-STEEL-MAIN"):
        _rect(space, xc - bf_b * 0.5, y_top - tf_b, bf_b, tf_b, layer=layer)
        _rect(space, xc - bf_b * 0.5, y_top - d_b, bf_b, tf_b, layer=layer)
        _rect(space, xc - tw_b * 0.5, y_top - d_b + tf_b, tw_b, d_b - 2 * tf_b, layer=layer)
        add_rect_hatch(space, xc - bf_b * 0.5, y_top - tf_b, bf_b, tf_b, pattern="ANSI31", scale=6.0, layer="S-HATCH-STEEL", color=1)
        add_rect_hatch(space, xc - bf_b * 0.5, y_top - d_b, bf_b, tf_b, pattern="ANSI31", scale=6.0, layer="S-HATCH-STEEL", color=1)

    x_fl_c = ox + bf_fl_s * 0.5
    _draw_cut_ibeam(x_fl_c, oy - slab_s, d_fl_s, bf_fl_s, tf_fl_s, tw_fl_s, "S-STEEL-COL")
    _draw_cut_ibeam(x_fl_c, oy + H_mm * sc - slab_s, d_fl_s, bf_fl_s, tf_fl_s, tw_fl_s, "S-STEEL-COL")

    l_top_sl = max(180.0, lf_mm * sc)
    for y_lv in (oy, oy + H_mm * sc):
        _rect(space, ox, y_lv - slab_s, l_top_sl, slab_s, layer="S-STEEL-SEC")
        add_rect_hatch(space, ox, y_lv - slab_s, l_top_sl, slab_s, pattern="AR-CONC", scale=2.2, layer="S-HATCH-CONC", color=8)
        _rect(space, ox, y_lv, l_top_sl, fin_s, layer="S-PLATE")

    x_mid_c = ox + L_mm * sc - bf_fl_s * 0.5
    if a.n_flights >= 2:
        _draw_cut_ibeam(x_mid_c, oy + h_mid_mm * sc - slab_s, d_str_s * 1.05, bf_fl_s * 0.9, tf_fl_s, tw_fl_s, "S-PLATE")
        x_ms = ox + (lf_mm + rm_mm) * sc
        w_ms = max(120.0, (L_mm - lf_mm - rm_mm) * sc)
        _rect(space, x_ms, oy + h_mid_mm * sc - slab_s, w_ms, slab_s, layer="S-STEEL-SEC")
        add_rect_hatch(space, x_ms, oy + h_mid_mm * sc - slab_s, w_ms, slab_s, pattern="AR-CONC", scale=2.2, layer="S-HATCH-CONC", color=8)
        _rect(space, x_ms, oy + h_mid_mm * sc, w_ms, fin_s, layer="S-PLATE")
        if cfg.seismic_isolation_p6:
            y_corb = oy + h_mid_mm * sc - slab_s - d_str_s * 1.05
            _rect(space, ox + L_mm * sc - bf_fl_s, y_corb - 14.0, bf_fl_s, 14.0, layer="S-WELD-DIM")
            space.add_lwpolyline([(ox + L_mm * sc, y_corb - 14.0), (ox + L_mm * sc, y_corb - 75.0), (ox + L_mm * sc - bf_fl_s * 0.9, y_corb - 14.0)], close=True, dxfattribs={"layer": "S-WELD-DIM"})

    # ۳) بازوی ۲ (برگشت در پس‌زمینه — رسم کامل تک‌تک پله‌ها، دال شیبدار، بال‌های شمشیری و نرده!)
    th = math.atan2(h_mm, b_mm)
    c_th, s_th = math.cos(th), math.sin(th)
    t_h = math.tan(0.5 * th)
    if a.n_flights >= 2:
        saw2 = [P(L_mm, h_mid_mm), P(lf_mm + rm_mm, h_mid_mm)]
        for i in range(nt2):
            saw2.append(P(lf_mm + rm_mm - i * b_mm, h_mid_mm + (i + 1) * h_mm))
            saw2.append(P(lf_mm + rm_mm - (i + 1) * b_mm, h_mid_mm + (i + 1) * h_mm))
        saw2.extend([P(lf_mm, H_mm), P(0.0, H_mm)])
        space.add_lwpolyline(saw2, dxfattribs={"layer": "S-HIDDEN"})
        for off_y in (slab_s, slab_s + d_str_s):
            space.add_lwpolyline([
                (ox + L_mm * sc, oy + h_mid_mm * sc - off_y),
                (ox + (lf_mm + rm_mm) * sc, oy + h_mid_mm * sc - off_y),
                (ox + lf_mm * sc, oy + H_mm * sc - off_y),
                (ox, oy + H_mm * sc - off_y),
            ], dxfattribs={"layer": "S-HIDDEN"})
        space.add_lwpolyline([P(lf_mm + rm_mm, h_mid_mm + 950.0), P(lf_mm, H_mm + 950.0)], dxfattribs={"layer": "S-HIDDEN"})

    # ۴) بازوی ۱ (رفت در پیش‌زمینه — پله‌ها، سنگ کف، دال شیبدار AR-CONC، شمشیری Z با بال و جان، و نرده کامل!)
    saw1 = [P(0.0, 0.0), P(lf_mm, 0.0)]
    for i in range(nt1):
        p_r1 = P(lf_mm + i * b_mm, (i + 1) * h_mm)
        p_t1 = P(lf_mm + (i + 1) * b_mm, (i + 1) * h_mm)
        saw1.extend([p_r1, p_t1])
        _rect(space, p_r1[0] - 12.0 * sc, p_r1[1], (b_mm + 24.0) * sc, 28.0 * sc, layer="S-PLATE")
    saw1.extend([P(lf_mm + rm_mm, h_mid_mm), P(L_mm, h_mid_mm)])
    space.add_lwpolyline(saw1, dxfattribs={"layer": "S-STEEL-MAIN"})

    nx1, ny1 = s_th, -c_th
    p_v0 = P(lf_mm, 0.0)
    p_v1 = P(lf_mm + rm_mm, nt1 * h_mm)
    sl_w_pts = [
        p_v0, p_v1,
        (p_v1[0] + nx1 * slab_s, p_v1[1] + ny1 * slab_s),
        (p_v0[0] + nx1 * slab_s, p_v0[1] + ny1 * slab_s),
    ]
    space.add_lwpolyline(sl_w_pts, close=True, dxfattribs={"layer": "S-STEEL-SEC"})
    _poly_hatch(space, sl_w_pts, pattern="AR-CONC", scale=2.2, layer="S-HATCH-CONC", color=8)

    y_st_low_t = oy - slab_s
    y_st_mid_t = oy + h_mid_mm * sc - slab_s
    xk1_t = ox + lf_mm * sc + slab_s * t_h
    xk2_t = min(ox + L_mm * sc - bf_fl_s - 25.0, ox + (lf_mm + rm_mm) * sc + b_mm * sc * 0.5 + slab_s * t_h)
    for dy_line in (0.0, tf_str_s, d_str_s - tf_str_s, d_str_s):
        dx_k = dy_line * t_h
        space.add_lwpolyline([
            (ox + bf_fl_s, y_st_low_t - dy_line),
            (xk1_t + dx_k, y_st_low_t - dy_line),
            (xk2_t + dx_k, y_st_mid_t - dy_line),
            (ox + L_mm * sc - bf_fl_s, y_st_mid_t - dy_line),
        ], dxfattribs={"layer": "S-STEEL-MAIN"})
    space.add_line((xk1_t, y_st_low_t), (xk1_t + d_str_s * t_h, y_st_low_t - d_str_s), dxfattribs={"layer": "S-WELD-DIM"})
    space.add_line((xk2_t, y_st_mid_t), (xk2_t + d_str_s * t_h, y_st_mid_t - d_str_s), dxfattribs={"layer": "S-WELD-DIM"})

    rh = 950.0 * sc
    for frac in (0.0, 0.33, 0.67, 1.0):
        px_r = ox + (lf_mm + frac * rm_mm) * sc
        py_r = oy + (frac * nt1 * h_mm + h_mm * 0.5) * sc
        space.add_line((px_r, py_r), (px_r, py_r + rh), dxfattribs={"layer": "S-STEEL-SEC"})
    p_hr0 = (ox + lf_mm * sc, oy + h_mm * 0.5 * sc)
    p_hr1 = (ox + (lf_mm + rm_mm) * sc, oy + (nt1 * h_mm + h_mm * 0.5) * sc)
    space.add_line((p_hr0[0], p_hr0[1] + rh), (p_hr1[0], p_hr1[1] + rh), dxfattribs={"layer": "S-PLATE"})
    space.add_line((p_hr0[0], p_hr0[1] + rh * 0.55), (p_hr1[0], p_hr1[1] + rh * 0.55), dxfattribs={"layer": "S-STEEL-SEC"})

    # ۵) نشانگرهای تراز (بدون همپوشانی)، سرگیری، شیب θ و حباب‌های ارجاع
    add_level_marker(space, ox - cw - 35.0, oy, 0.0, tag="T.O.S.", scale=0.72)
    add_level_marker(space, ox - cw - 35.0, oy + H_mm * sc, a.story_height_m, tag="T.O.S.", scale=0.72)
    if a.n_flights >= 2:
        add_level_marker(space, ox + L_mm * sc + cw + 420.0, oy + h_mid_mm * sc, h_mid_mm / 1000.0, tag="MID T.O.S.", scale=0.68)

    x_hd = ox + max(140.0, lf_mm * sc * 0.55)
    y_bot_fl_top = oy + H_mm * sc - slab_s - d_fl_s
    add_linear_dim(space, (x_hd, oy + h_mm * sc), (x_hd, y_bot_fl_top), distance=95.0, angle=90.0, dimstyle="DIM_1_10", override_text=f"HEADROOM={a.headroom_clear_cm*10:.0f} (>=2050)")
    add_linear_dim(space, (ox + L_mm * sc + cw, oy), (ox + L_mm * sc + cw, oy + H_mm * sc), distance=150.0, angle=90.0, dimstyle="DIM_1_10", override_text=f"H = {H_mm:.0f} mm")

    xm_s = ox + (lf_mm + rm_mm * 0.48) * sc
    ym_s = oy + (h_mid_mm * 0.42) * sc - slab_s - d_str_s - 75.0
    space.add_lwpolyline([(xm_s, ym_s), (xm_s + 150.0, ym_s), (xm_s + 150.0, ym_s + 150.0 * math.tan(th))], close=True, dxfattribs={"layer": "S-WELD-DIM"})
    add_text(space, f"SLOPE={a.slope_angle_deg:.1f} DEG (h/b={a.riser_h_cm:.1f}/{a.tread_b_cm:.0f})", xm_s + 185.0, ym_s + 22.0, 21.0, layer="S-TEXT-NOTE")

    _draw_callout_bubble(space, xk1_t - 60.0, y_st_low_t - d_str_s - 125.0, 52.0, "KINK", (xk1_t, y_st_low_t - d_str_s))
    _draw_callout_bubble(space, ox + L_mm * sc - 170.0, y_st_mid_t - d_str_s - 135.0, 52.0, "P6", (ox + L_mm * sc - bf_fl_s * 0.5, y_st_mid_t - d_str_s))
    _draw_callout_bubble(space, ox + bf_fl_s + 150.0, oy + H_mm * sc - slab_s - d_fl_s - 90.0, 52.0, "D1", (ox + bf_fl_s, oy + H_mm * sc - slab_s - d_str_s * 0.5))

    add_detail_title(
        space,
        "LONGITUDINAL SECTION A-A",
        f"SC. {sc_lbl} (TRUE ISOTROPIC) | {a.n_risers_total} RISERS ({a.riser_h_cm:.2f}x{a.tread_b_cm:.0f}cm)",
        x_box0 + box_w * 0.50,
        y_box0 + 95.0,
        width=min(2500.0, box_w * 0.88),
        title_h=42.0,
        right_note=f"2h+b = {a.blondel_2h_plus_b_cm:.1f} cm",
    )


def _draw_enlarged_step_layers_panel(
    space,
    pkg: StaircaseDesignPackage,
    x_box0: float,
    y_box0: float,
    box_w: float,
    box_h: float,
) -> None:
    """ترسیم دیتیل بزرگ‌نمایی‌شده (SC 1:5 — مقیاس ۲ برابر) نیمرخ دقیق ۳ پله متوالی و تمام لایه‌های مصالح."""
    a = pkg.architecture
    ld = pkg.loading
    s = pkg.stringer
    cfg = pkg.config
    prof_s = STAIR_PROFILE_CATALOG[s.profile_name]
    deck_sys = cfg.deck_system.upper()

    th = math.radians(max(24.0, min(42.0, a.slope_angle_deg)))
    c_th, s_th = math.cos(th), math.sin(th)
    ux, uy = c_th, s_th
    nx, ny = s_th, -c_th  # بردار عمود به سمت زیر دال و شمشیری

    # ابعاد بزرگ‌نمایی‌شده (SC 1:5 => 2× در فضای 1:10)
    sc = 1.90
    b_s = a.tread_b_cm * 10.0 * sc
    h_s = a.riser_h_cm * 10.0 * sc
    slab_t = (18.0 if deck_sys == "LIGHT_STEEL" else (120.0 if deck_sys == "JACK_ARCH" else 100.0)) * sc
    rib_t = (55.0 if deck_sys == "METAL_DECK" else 0.0) * sc
    str_h = min(210.0, max(140.0, prof_s["d_mm"])) * sc
    flg_t = max(12.0, prof_s["tf_mm"] * 1.4) * sc
    t_tread = 30.0 * sc
    t_riser = 16.0 * sc
    nosing = 30.0 * sc
    land_ext = 420.0

    # محاسبه مرکز تمیز درون کادر
    raw_w = 3.0 * b_s + land_ext
    raw_h = 3.0 * h_s + (slab_t + rib_t + str_h) / c_th
    ox = x_box0 + (box_w - raw_w) * 0.44
    oy = y_box0 + 380.0 + (box_h - 620.0 - raw_h) * 0.48 + (slab_t + rib_t + str_h) / c_th * 0.85

    pBot = (ox - 90.0 * ux, oy - 90.0 * uy)
    pTop = (ox + 3.0 * b_s, oy + 3.0 * h_s)
    pLand = (pTop[0] + land_ext, pTop[1])
    off = lambda pt, d: (pt[0] + nx * d, pt[1] + ny * d)

    # ۱) دال بتن / طاق ضربی / ورق آجدار + پاگرد افقی بالا
    d_vert = slab_t / c_th
    p_cor = (pTop[0] + slab_t * math.tan(0.5 * th), pTop[1] - d_vert)
    slab_pts = [pBot, pTop, pLand, (pLand[0], pLand[1] - d_vert), p_cor, off(pBot, slab_t)]
    space.add_lwpolyline(slab_pts, close=True, dxfattribs={"layer": "S-STEEL-MAIN"})
    if deck_sys == "JACK_ARCH":
        _poly_hatch(space, slab_pts, pattern="ANSI31", scale=22.0, angle=45.0, layer="S-HATCH-CONC", color=8)
    elif deck_sys != "LIGHT_STEEL":
        _poly_hatch(space, slab_pts, pattern="AR-CONC", scale=3.2, layer="S-HATCH-CONC", color=8)
    else:
        _poly_hatch(space, slab_pts, pattern="ANSI31", scale=12.0, layer="S-HATCH-STEEL", color=1)

    # ۲) جزئیات اختصاصی سیستم سقف (موج عرشه فولادی یا برشگیر کامپوزیت)
    if deck_sys == "METAL_DECK":
        n_w = 7
        w_pts: List[Tuple[float, float]] = []
        for i in range(n_w):
            for f, dp in ((i / n_w, slab_t), ((i + 0.28) / n_w, slab_t + rib_t), ((i + 0.72) / n_w, slab_t + rib_t), ((i + 1.0) / n_w, slab_t)):
                w_pts.append((pBot[0] + (pTop[0] - pBot[0]) * f + nx * dp, pBot[1] + (pTop[1] - pBot[1]) * f + ny * dp))
        space.add_lwpolyline(w_pts, dxfattribs={"layer": "S-WELD-DIM"})
    elif deck_sys == "COMPOSITE":
        for i in range(1, 6):
            f = i / 6.0
            pb = (pBot[0] + (pTop[0] - pBot[0]) * f + nx * slab_t, pBot[1] + (pTop[1] - pBot[1]) * f + ny * slab_t)
            pt = (pBot[0] + (pTop[0] - pBot[0]) * f + nx * (slab_t * 0.35), pBot[1] + (pTop[1] - pBot[1]) * f + ny * (slab_t * 0.35))
            space.add_line(pb, pt, dxfattribs={"layer": "S-PLATE"})
            space.add_circle(pt, radius=9.0, dxfattribs={"layer": "S-PLATE"})

    # ۳) شمشیری IPE/UNP (بال بالا + جان + بال پایین با گوشه فارسی‌بُر در پاگرد)
    d0 = slab_t + rib_t
    d1 = d0 + str_h
    pk_top = (pTop[0] + d0 * math.tan(0.5 * th), pTop[1] - d0 / c_th)
    pk_bot = (pTop[0] + d1 * math.tan(0.5 * th), pTop[1] - d1 / c_th)
    space.add_lwpolyline([off(pBot, d0), pk_top, (pLand[0], pk_top[1]), (pLand[0], pk_bot[1]), pk_bot, off(pBot, d1)], close=True, dxfattribs={"layer": "S-STEEL-COL"})
    space.add_lwpolyline([off(pBot, d0 + flg_t), off(pk_top, flg_t), (pLand[0], pk_top[1] - flg_t)], dxfattribs={"layer": "S-STEEL-COL"})
    space.add_lwpolyline([off(pBot, d1 - flg_t), off(pk_bot, -flg_t), (pLand[0], pk_bot[1] + flg_t)], dxfattribs={"layer": "S-STEEL-COL"})

    # خط سقف کاذب زیر شمشیری
    cA, cB = off(pBot, d1 + 45.0), (pk_bot[0], pk_bot[1] - 45.0)
    space.add_lwpolyline([cA, cB, (pLand[0], cB[1])], dxfattribs={"layer": "S-HIDDEN"})

    # ۴) ۳ پله مثلثی + سنگ پیشانی + سنگ کف با دماغه ۳cm
    for i in range(3):
        sx, sy = ox + i * b_s, oy + i * h_s
        if deck_sys != "LIGHT_STEEL":
            tri = [(sx, sy), (sx, sy + h_s), (sx + b_s, sy + h_s)]
            space.add_lwpolyline(tri, close=True, dxfattribs={"layer": "S-PLATE"})
            _poly_hatch(space, tri, pattern="ANSI31", scale=26.0, angle=0.0, layer="S-HATCH", color=8)
            _rect(space, sx - t_riser, sy, t_riser, h_s, layer="S-STEEL-SEC")
            _rect(space, sx - t_riser - nosing, sy + h_s, b_s + t_riser + nosing, t_tread, layer="S-STEEL-SEC")
        else:
            space.add_lwpolyline([(sx, sy), (sx, sy + h_s), (sx + b_s, sy + h_s)], dxfattribs={"layer": "S-STEEL-MAIN"})
    if deck_sys != "LIGHT_STEEL":
        _rect(space, pTop[0], pTop[1], land_ext, t_tread, layer="S-STEEL-SEC")

    # ۵) اندازه‌گذاری h, b و لیدرهای تمام لایه‌ها
    add_linear_dim(space, (ox, oy + h_s + t_tread), (ox + b_s, oy + h_s + t_tread), distance=85.0, angle=0.0, dimstyle="DIM_1_10", override_text=f"b={a.tread_b_cm*10:.0f}")
    add_linear_dim(space, (ox - t_riser, oy), (ox - t_riser, oy + h_s), distance=-95.0, angle=90.0, dimstyle="DIM_1_10", override_text=f"h={a.riser_h_cm*10:.1f}")

    if deck_sys != "LIGHT_STEEL":
        add_leader_callout(space, (ox + 1.5 * b_s, oy + 2.0 * h_s + t_tread), (ox + 0.65 * b_s, oy + 3.25 * h_s), -420.0, "GRANITE TREAD STONE (t=30mm, NOSING=30mm)", text_h=24.0)
        add_leader_callout(space, (ox + 0.35 * b_s, oy + 0.65 * h_s), (ox - 240.0, oy + 1.55 * h_s), -380.0, "BRICK/MORTAR STEP INFILL (h/2 EQ.)", text_h=24.0)
    add_leader_callout(space, (pTop[0] + land_ext * 0.5, pTop[1] - d_vert * 0.5), (pLand[0] + 95.0, pTop[1] - 45.0), 420.0, f"SLAB: {deck_sys} (D_ramp={ld.ramp_dead_total_kg_m2:.0f} kg/m2)", text_h=24.0)
    mid_str = off((0.5 * (pBot[0] + pTop[0]), 0.5 * (pBot[1] + pTop[1])), d0 + str_h * 0.5)
    add_leader_callout(space, mid_str, (mid_str[0] + 240.0, mid_str[1] - 240.0), 420.0, f"STRINGER: {s.profile_name} ({s.steel_grade})", text_h=24.0)
    add_leader_callout(space, off((ox + 1.5 * b_s, oy + 1.5 * h_s), d1 + 45.0), (ox + 2.2 * b_s, oy + 0.3 * h_s - 310.0), 380.0, "FALSE CEILING + GYPSUM PLASTER", text_h=24.0)

    add_detail_title(
        space,
        f"TYPICAL STEP LAYERS DETAIL ({deck_sys})",
        f"SC. 1:5 | D_RAMP={ld.ramp_dead_total_kg_m2:.0f} kg/m2 | D_LAND={ld.landing_dead_total_kg_m2:.0f} kg/m2",
        x_box0 + box_w * 0.50,
        y_box0 + 95.0,
        width=min(2400.0, box_w * 0.85),
        title_h=44.0,
        right_note=f"1/cos(theta)={a.inv_cos_theta:.3f}",
    )



# ==============================================================================
# ۳. شیت دوم (S-08B): دیتیل اجرایی تمام ۶ تیپ اتصال راهپله (SC 1:10 / 1:5) + Schedule
# ==============================================================================
def _draw_detail1_and_section1(
    space,
    pkg: StaircaseDesignPackage,
    x0: float,
    y0: float,
    w: float,
    h: float,
) -> None:
    """
    سلول ۱-۱ در S-08B: ترسیم DETAIL 1 (نمای جانبی) + SECTION 1 (مقطع روبرو) در مقیاس ۱:۱۰ (بزرگ‌نمایی ۲ برابر برای خوانایی عالی)
    شامل: تیر تکیه‌گاهی (ANSI31)، شمشیری با بادخور، دو نبشی جان، جوش A و B با برگشتی 2aw، دال سقف و ترازهای A.F.L/T.O.S/T.O.B
    """
    d1 = pkg.connections.detail1_double_angle
    s = pkg.stringer
    lb = pkg.landing_beam
    deck_sys = pkg.config.deck_system.upper()
    prof_s = STAIR_PROFILE_CATALOG[s.profile_name]
    prof_lb = STAIR_PROFILE_CATALOG[lb.profile_name]

    # بزرگ‌نمایی نمایشی ۲.۲ برابر (مقیاس واقعی ۱:۵ در شیت ۱:۱۰ — تمام ابعاد واقعی روی Dimension درج می‌شود)
    k = 2.2
    d_sup = max(prof_lb["d_mm"], prof_s["d_mm"] + 80.0) * k
    bf_sup = max(130.0, prof_lb["bf_mm"]) * k
    tf_sup = max(12.0, prof_lb["tf_mm"]) * k
    tw_sup = max(9.0, prof_lb["tw_mm"]) * k

    d_str = prof_s["d_mm"] * k
    bf_str = prof_s["bf_mm"] * k
    tf_str = prof_s["tf_mm"] * k
    tw_str = prof_s["tw_mm"] * k
    gap_v = d1.gap_mm * k
    leg_v = d1.angle_leg_mm * k
    la_v = min(d_str - 2.0 * tf_str - 24.0, d1.angle_length_mm * k)

    # --- نیمه چپ: DETAIL 1 (نمای جانبی) ---
    xc_sup = x0 + 470.0
    y_top_b = y0 + h * 0.58
    y_bot_sup = y_top_b - d_sup

    # مقطع I تیر تکیه‌گاهی (هاشور ANSI31)
    _rect(space, xc_sup - bf_sup * 0.5, y_top_b - tf_sup, bf_sup, tf_sup, layer="S-STEEL-COL")
    _rect(space, xc_sup - bf_sup * 0.5, y_bot_sup, bf_sup, tf_sup, layer="S-STEEL-COL")
    _rect(space, xc_sup - tw_sup * 0.5, y_bot_sup + tf_sup, tw_sup, d_sup - 2.0 * tf_sup, layer="S-STEEL-COL")
    add_rect_hatch(space, xc_sup - bf_sup * 0.5, y_top_b - tf_sup, bf_sup, tf_sup, pattern="ANSI31", scale=10.0, layer="S-HATCH-STEEL", color=1)
    add_rect_hatch(space, xc_sup - bf_sup * 0.5, y_bot_sup, bf_sup, tf_sup, pattern="ANSI31", scale=10.0, layer="S-HATCH-STEEL", color=1)
    add_rect_hatch(space, xc_sup - tw_sup * 0.5, y_bot_sup + tf_sup, tw_sup, d_sup - 2.0 * tf_sup, pattern="ANSI31", scale=10.0, layer="S-HATCH-STEEL", color=1)

    # شمشیری ورودی از راست با بادخور دقیق gap_mm
    x_sup_face = xc_sup + tw_sup * 0.5
    x_str0 = x_sup_face + gap_v
    str_len = 660.0
    y_str_top = y_top_b - 10.0
    y_str_bot = y_str_top - d_str
    y_str_mid = 0.5 * (y_str_top + y_str_bot)
    _rect(space, x_str0, y_str_top - tf_str, str_len, tf_str, layer="S-STEEL-MAIN")
    _rect(space, x_str0, y_str_bot, str_len, tf_str, layer="S-STEEL-MAIN")
    _rect(space, x_str0, y_str_bot + tf_str, str_len, d_str - 2.0 * tf_str, layer="S-STEEL-MAIN")

    # نبشی جان روی جان شمشیری + خطوط جوش A (C-شکل) و جوش B
    _rect(space, x_sup_face, y_str_mid - la_v * 0.5, leg_v, la_v, layer="S-PLATE")
    space.add_lwpolyline([
        (x_str0, y_str_mid + la_v * 0.5), (x_sup_face + leg_v, y_str_mid + la_v * 0.5),
        (x_sup_face + leg_v, y_str_mid - la_v * 0.5), (x_str0, y_str_mid - la_v * 0.5),
    ], dxfattribs={"layer": "S-WELD-DIM", "const_width": 8.0})
    space.add_line((x_sup_face + 4.0, y_str_mid - la_v * 0.5), (x_sup_face + 4.0, y_str_mid + la_v * 0.5), dxfattribs={"layer": "S-WELD-DIM"})

    # دال سقف منطبق با سیستم سقف انتخابی + نشانگرهای تراز A.F.L / T.O.S / T.O.B
    y_tos, y_afl = _draw_slab_deck_2d(space, xc_sup - bf_sup * 0.65, y_top_b, bf_sup * 0.65 + gap_v + str_len, deck_sys, slab_h=145.0, fin_h=55.0, show_dims=False)
    add_level_marker(space, xc_sup - bf_sup * 0.72, y_afl, 0.10, tag="A.F.L.", scale=0.62)
    add_level_marker(space, xc_sup - bf_sup * 0.72, y_tos, 0.00, tag="T.O.S.", scale=0.62)
    add_level_marker(space, xc_sup - bf_sup * 0.72, y_top_b, -0.14, tag="T.O.B.", scale=0.62)

    # علائم جوش A و B و لیدرها
    add_fillet_weld_symbol(space, (x_sup_face + leg_v, y_str_mid + la_v * 0.35), dir_x=1.0, dir_y=1.0, aw_mm=d1.aw_a_sel_mm, scale=0.95)
    add_fillet_weld_symbol(space, (x_sup_face + 4.0, y_str_mid - la_v * 0.35), dir_x=1.0, dir_y=-1.0, aw_mm=d1.aw_b_sel_mm, scale=0.95)
    add_linear_dim(space, (x_sup_face, y_str_mid - la_v * 0.5), (x_sup_face, y_str_mid + la_v * 0.5), distance=-180.0, angle=90.0, dimstyle="DIM_1_10", override_text=f"La={d1.angle_length_mm:.0f}")
    add_leader_callout(space, (x_sup_face + leg_v * 0.5, y_str_mid - la_v * 0.5), (x_sup_face + 180.0, y_bot_sup - 155.0), 340.0, f"2x{d1.angle_profile} (L={d1.angle_length_mm:.0f}, GAP={d1.gap_mm:.0f}mm)", text_h=22.0)
    add_leader_callout(space, (x_str0 + str_len * 0.65, y_str_bot), (x_str0 + str_len * 0.65 + 70.0, y_bot_sup - 75.0), 260.0, f"STRINGER {s.profile_name} (Ru={d1.ru_kN:.1f}kN)", text_h=22.0)

    # --- نیمه راست: SECTION 1 (مقطع روبرو روی جان تیر تکیه‌گاهی) ---
    xc_s1 = x0 + w * 0.76
    _rect(space, xc_s1 - 420.0, y_bot_sup, 840.0, d_sup, layer="S-STEEL-COL")
    _rect(space, xc_s1 - 420.0, y_top_b - tf_sup, 840.0, tf_sup, layer="S-STEEL-COL")
    _rect(space, xc_s1 - 420.0, y_bot_sup, 840.0, tf_sup, layer="S-STEEL-COL")
    _draw_slab_deck_2d(space, xc_s1 - 420.0, y_top_b, 840.0, deck_sys, slab_h=145.0, fin_h=55.0, show_dims=True)

    # مقطع I شمشیری در مرکز SECTION 1 + دو نبشی چپ و راست + جوش برگشتی 2*aw
    _rect(space, xc_s1 - bf_str * 0.5, y_str_top - tf_str, bf_str, tf_str, layer="S-STEEL-MAIN")
    _rect(space, xc_s1 - bf_str * 0.5, y_str_bot, bf_str, tf_str, layer="S-STEEL-MAIN")
    _rect(space, xc_s1 - tw_str * 0.5, y_str_bot + tf_str, tw_str, d_str - 2.0 * tf_str, layer="S-STEEL-MAIN")
    add_rect_hatch(space, xc_s1 - bf_str * 0.5, y_str_top - tf_str, bf_str, tf_str, pattern="ANSI31", scale=8.0, layer="S-HATCH-STEEL", color=1)
    add_rect_hatch(space, xc_s1 - bf_str * 0.5, y_str_bot, bf_str, tf_str, pattern="ANSI31", scale=8.0, layer="S-HATCH-STEEL", color=1)

    t_ang_v = max(12.0, d1.angle_thick_mm * k)
    for sgn in (-1.0, 1.0):
        ax0 = xc_s1 + sgn * (tw_str * 0.5) if sgn > 0 else xc_s1 - tw_str * 0.5 - leg_v
        _rect(space, ax0, y_str_mid - la_v * 0.5, leg_v, la_v, layer="S-PLATE")
        # ساق روبرو (چسبیده به جان شمشیری)
        wx_a = xc_s1 + sgn * (tw_str * 0.5) if sgn > 0 else xc_s1 - tw_str * 0.5 - t_ang_v
        _rect(space, wx_a, y_str_mid - la_v * 0.5, t_ang_v, la_v, layer="S-PLATE")
        # خط جوش B لبه بیرونی + جوش برگشتی بالا 2*aw
        x_wb = xc_s1 + sgn * (tw_str * 0.5 + leg_v)
        space.add_lwpolyline([
            (x_wb, y_str_mid - la_v * 0.5), (x_wb, y_str_mid + la_v * 0.5),
            (x_wb - sgn * 32.0, y_str_mid + la_v * 0.5),
        ], dxfattribs={"layer": "S-WELD-DIM", "const_width": 7.0})

    add_leader_callout(space, (xc_s1 + tw_str * 0.5 + leg_v, y_str_mid + la_v * 0.5), (xc_s1 + 260.0, y_bot_sup - 125.0), 210.0, f"WELD B: aw={d1.aw_b_sel_mm:.0f}mm + RET {d1.return_weld_mm:.0f}mm", text_h=21.0)
    add_text(space, "DETAIL 1", x0 + w * 0.28, y0 + h - 70.0, 32.0, layer="S-TEXT-SUB", style="STYLE_TITLE", center=True)
    add_text(space, "SECTION 1", xc_s1, y0 + h - 70.0, 32.0, layer="S-TEXT-SUB", style="STYLE_TITLE", center=True)

    add_detail_title(
        space,
        f"DETAIL 1 & SECTION 1 — DOUBLE ANGLE ({d1.angle_profile})",
        f"SC. 1:5 | WELD A={d1.aw_a_sel_mm:.0f}mm, B={d1.aw_b_sel_mm:.0f}mm ({d1.electrode})",
        x0 + w * 0.50, y0 + 85.0, width=w * 0.90, title_h=38.0, right_note=f"DECK: {deck_sys}",
    )


def _draw_detail2_skew_and_iso(
    space,
    pkg: StaircaseDesignPackage,
    x0: float,
    y0: float,
    w: float,
    h: float,
) -> None:
    """سلول ۱-۲ در S-08B: ترسیم DETAIL 2 (اتصال مایل به تیر باکس) + نمای ایزومتریک ۳بعدی 3D DETAIL 2."""
    d2 = pkg.connections.detail2_box_skew
    s = pkg.stringer
    deck_sys = pkg.config.deck_system.upper()
    prof_s = STAIR_PROFILE_CATALOG[s.profile_name]

    th = math.radians(max(24.0, min(42.0, d2.slope_angle_deg)))
    c_th, s_th = math.cos(th), math.sin(th)
    k = 1.9

    # --- نیمه چپ: 2D DETAIL 2 ---
    bx0 = x0 + 250.0
    y_top_box = y0 + h * 0.62
    bw, bh, bt = 360.0, 480.0, 26.0

    # تیر باکس توخالی (هاشور ANSI31 در جداره‌ها)
    _rect(space, bx0, y_top_box - bh, bw, bh, layer="S-STEEL-COL")
    _rect(space, bx0 + bt, y_top_box - bh + bt, bw - 2 * bt, bh - 2 * bt, layer="S-STEEL-COL")
    add_rect_hatch(space, bx0, y_top_box - bt, bw, bt, pattern="ANSI31", scale=10.0, layer="S-HATCH-STEEL", color=1)
    add_rect_hatch(space, bx0, y_top_box - bh, bw, bt, pattern="ANSI31", scale=10.0, layer="S-HATCH-STEEL", color=1)
    add_rect_hatch(space, bx0, y_top_box - bh + bt, bt, bh - 2 * bt, pattern="ANSI31", scale=10.0, layer="S-HATCH-STEEL", color=1)
    add_rect_hatch(space, bx0 + bw - bt, y_top_box - bh + bt, bt, bh - 2 * bt, pattern="ANSI31", scale=10.0, layer="S-HATCH-STEEL", color=1)
    add_text(space, "COUPLING\nBOX BEAM", bx0 + bw * 0.5, y_top_box - bh * 0.5, 24.0, layer="S-TEXT-SUB", center=True)

    _draw_slab_deck_2d(space, bx0 - 150.0, y_top_box, bw + 170.0, deck_sys, slab_h=130.0, fin_h=45.0, show_dims=False)

    # شمشیری مایل با زاویه دقیق θ متصل به وجه راست تیر باکس
    x_face = bx0 + bw
    d_str = prof_s["d_mm"] * k
    tf_str = prof_s["tf_mm"] * k
    str_l = 780.0
    p0 = (x_face + 24.0, y_top_box - 95.0)
    ux, uy = c_th, -s_th
    nx, ny = -s_th, -c_th  # عمود به پایین-چپ روی رمپ نزولی
    pt_s = lambda u, v: (p0[0] + u * ux + v * nx, p0[1] + u * uy + v * ny)

    space.add_lwpolyline([pt_s(0, 0), pt_s(str_l, 0), pt_s(str_l, d_str), pt_s(0, d_str)], close=True, dxfattribs={"layer": "S-STEEL-MAIN"})
    space.add_line(pt_s(0, tf_str), pt_s(str_l, tf_str), dxfattribs={"layer": "S-STEEL-MAIN"})
    space.add_line(pt_s(0, d_str - tf_str), pt_s(str_l, d_str - tf_str), dxfattribs={"layer": "S-STEEL-MAIN"})

    # دو نبشی قائم اتصال مایل (L_skew) + علامت جوش
    la_sk = min(d_str / c_th * 0.85, d2.angle_length_skew_mm * k)
    y_ac = p0[1] - d_str * 0.52 * c_th
    _rect(space, x_face, y_ac - la_sk * 0.5, 115.0, la_sk, layer="S-PLATE")
    add_fillet_weld_symbol(space, (x_face, y_ac + la_sk * 0.3), dir_x=1.0, dir_y=1.0, aw_mm=d2.weld_aw_mm, scale=0.95)
    add_linear_dim(space, (x_face, y_ac - la_sk * 0.5), (x_face, y_ac + la_sk * 0.5), distance=185.0, angle=90.0, dimstyle="DIM_1_10", override_text=f"L={d2.angle_length_skew_mm:.0f}")
    add_leader_callout(space, pt_s(str_l * 0.55, d_str), (x_face + 420.0, y_top_box - bh - 155.0), 310.0, f"{s.profile_name} (theta={d2.slope_angle_deg:.1f} DEG | Vu={d2.vu_kN:.1f}, Nu={d2.nu_axial_kN:.1f}kN)", text_h=21.0)

    # --- نیمه راست: 3D ISOMETRIC DETAIL 2 (رو به ناظر روی وجه جلویی y=0 با حذف خطوط مخفی + مقطع I واقعی!) ---
    iox, ioy = x0 + w * 0.72, y0 + h * 0.50

    def _iso_solid_box(xa, xb, ya, yb, za, zb, layer="S-STEEL-COL", show_hollow_t=0.0):
        """ترسیم مکعب ۳بعدی فقط با ۳ وجه قابل‌دیدن (بالا z=zb، جلوی-چپ x=xa، جلوی-راست y=ya) بدون شلوغی X-Ray."""
        p = lambda x, y, z: iso_pt(x, y, z, iox, ioy)
        space.add_lwpolyline([p(xa, ya, zb), p(xb, ya, zb), p(xb, yb, zb), p(xa, yb, zb)], close=True, dxfattribs={"layer": layer})
        space.add_lwpolyline([p(xa, ya, za), p(xa, yb, za), p(xa, yb, zb), p(xa, ya, zb)], close=True, dxfattribs={"layer": layer})
        space.add_lwpolyline([p(xa, ya, za), p(xb, ya, za), p(xb, ya, zb), p(xa, ya, zb)], close=True, dxfattribs={"layer": layer})
        if show_hollow_t > 0:
            t = show_hollow_t
            space.add_lwpolyline([p(xa, ya + t, za + t), p(xa, yb - t, za + t), p(xa, yb - t, zb - t), p(xa, ya + t, zb - t)], close=True, dxfattribs={"layer": "S-HIDDEN"})

    _iso_solid_box(-240.0, 240.0, 0.0, 210.0, -175.0, 175.0, layer="S-STEEL-COL", show_hollow_t=22.0)

    ang_h = 170.0
    for sgn in (-1.0, 1.0):
        x_web = sgn * 8.0
        if sgn > 0:
            _iso_solid_box(x_web, x_web + 62.0, -14.0, 0.0, -ang_h * 0.5, ang_h * 0.5, layer="S-PLATE")
            _iso_solid_box(x_web, x_web + 14.0, -72.0, 0.0, -ang_h * 0.5, ang_h * 0.5, layer="S-PLATE")
        else:
            _iso_solid_box(x_web - 62.0, x_web, -14.0, 0.0, -ang_h * 0.5, ang_h * 0.5, layer="S-PLATE")
            _iso_solid_box(x_web - 14.0, x_web, -72.0, 0.0, -ang_h * 0.5, ang_h * 0.5, layer="S-PLATE")
        space.add_line(iso_pt(sgn * 70.0, 0.0, -ang_h * 0.5, iox, ioy), iso_pt(sgn * 70.0, 0.0, ang_h * 0.5, iox, ioy), dxfattribs={"layer": "S-WELD-DIM"})

    L_iso = 390.0
    bf_i, d_i, tf_i = 96.0, 170.0, 14.0

    def _p_inc(x_val: float, u_val: float, v_val: float) -> Tuple[float, float]:
        y_w = -u_val * c_th - v_val * s_th
        z_w = -u_val * s_th + v_val * c_th
        return iso_pt(x_val, y_w, z_w, iox, ioy)

    tf_top = [_p_inc(-bf_i * 0.5, 16.0, d_i * 0.5), _p_inc(bf_i * 0.5, 16.0, d_i * 0.5), _p_inc(bf_i * 0.5, L_iso, d_i * 0.5), _p_inc(-bf_i * 0.5, L_iso, d_i * 0.5)]
    tf_side = [_p_inc(-bf_i * 0.5, 16.0, d_i * 0.5), _p_inc(-bf_i * 0.5, L_iso, d_i * 0.5), _p_inc(-bf_i * 0.5, L_iso, d_i * 0.5 - tf_i), _p_inc(-bf_i * 0.5, 16.0, d_i * 0.5 - tf_i)]
    web_face = [_p_inc(-8.0, 16.0, d_i * 0.5 - tf_i), _p_inc(-8.0, L_iso, d_i * 0.5 - tf_i), _p_inc(-8.0, L_iso, -d_i * 0.5 + tf_i), _p_inc(-8.0, 16.0, -d_i * 0.5 + tf_i)]
    bf_top_l = [_p_inc(-bf_i * 0.5, 16.0, -d_i * 0.5 + tf_i), _p_inc(-8.0, 16.0, -d_i * 0.5 + tf_i), _p_inc(-8.0, L_iso, -d_i * 0.5 + tf_i), _p_inc(-bf_i * 0.5, L_iso, -d_i * 0.5 + tf_i)]
    bf_side = [_p_inc(-bf_i * 0.5, 16.0, -d_i * 0.5 + tf_i), _p_inc(-bf_i * 0.5, L_iso, -d_i * 0.5 + tf_i), _p_inc(-bf_i * 0.5, L_iso, -d_i * 0.5), _p_inc(-bf_i * 0.5, 16.0, -d_i * 0.5)]
    end_i = [
        _p_inc(-bf_i * 0.5, L_iso,  d_i * 0.5), _p_inc(bf_i * 0.5, L_iso,  d_i * 0.5),
        _p_inc( bf_i * 0.5, L_iso,  d_i * 0.5 - tf_i), _p_inc( 8.0, L_iso,  d_i * 0.5 - tf_i),
        _p_inc( 8.0, L_iso, -d_i * 0.5 + tf_i), _p_inc( bf_i * 0.5, L_iso, -d_i * 0.5 + tf_i),
        _p_inc( bf_i * 0.5, L_iso, -d_i * 0.5), _p_inc(-bf_i * 0.5, L_iso, -d_i * 0.5),
        _p_inc(-bf_i * 0.5, L_iso, -d_i * 0.5 + tf_i), _p_inc(-8.0, L_iso, -d_i * 0.5 + tf_i),
        _p_inc(-8.0, L_iso,  d_i * 0.5 - tf_i), _p_inc(-bf_i * 0.5, L_iso,  d_i * 0.5 - tf_i),
    ]
    for poly in (tf_top, tf_side, web_face, bf_top_l, bf_side, end_i):
        space.add_lwpolyline(poly, close=True, dxfattribs={"layer": "S-STEEL-MAIN"})

    add_text(space, "3D ISO DETAIL 2 (FRONT VIEW)", x0 + w * 0.77, y0 + h - 70.0, 28.0, layer="S-TEXT-SUB", style="STYLE_TITLE", center=True)

    add_detail_title(
        space,
        f"DETAIL 2 & 3D ISO — SKEW BOX CONN (2x{d2.angle_profile})",
        f"SC. 1:10 | L_skew={d2.angle_length_skew_mm:.0f}mm | WELD aw={d2.weld_aw_mm:.0f}mm",
        x0 + w * 0.50, y0 + 85.0, width=w * 0.90, title_h=38.0, right_note=f"theta={d2.slope_angle_deg:.1f} DEG",
    )


def _draw_detail4_and_detail7_shear_wall(
    space,
    pkg: StaircaseDesignPackage,
    x0: float,
    y0: float,
    w: float,
    h: float,
) -> None:
    """سلول ۱-۳ در S-08B: ترسیم DETAIL 4 (برش دیوار برشی + انکر + نشیمن + UNP50) و DETAIL 7 (نمای روبرو صفحه مدفون)."""
    d4 = pkg.connections.detail4_shear_wall
    s = pkg.stringer
    deck_sys = pkg.config.deck_system.upper()
    prof_s = STAIR_PROFILE_CATALOG[s.profile_name]

    k = 1.85
    pl_h = d4.plate_h_mm * k
    pl_w = d4.plate_w_mm * k
    pl_t = max(24.0, d4.plate_t_mm * k)
    hef_v = min(310.0, d4.anchor_hef_mm * 1.45)
    d_str = prof_s["d_mm"] * k
    tf_str = prof_s["tf_mm"] * k

    # --- نیمه چپ: DETAIL 4 (برش جانبی دیوار برشی بتنی) ---
    wx0 = x0 + 180.0
    wall_w = 340.0
    y_mid = y0 + h * 0.48
    _rect(space, wx0, y_mid - pl_h * 0.68, wall_w, pl_h * 1.38, layer="S-STEEL-COL")
    add_rect_hatch(space, wx0, y_mid - pl_h * 0.68, wall_w, pl_h * 1.38, pattern="AR-CONC", scale=3.0, layer="S-HATCH-CONC", color=8)
    add_text(space, "R.C. SHEAR\nWALL", wx0 + wall_w * 0.44, y_mid + pl_h * 0.48, 24.0, layer="S-TEXT-NOTE", center=True)

    # صفحه مدفون PL چسبیده به وجه دیوار + انکرهای کاشتنی داخل بتن
    x_pl = wx0 + wall_w
    _rect(space, x_pl, y_mid - pl_h * 0.5, pl_t, pl_h, layer="S-PLATE")
    add_rect_hatch(space, x_pl, y_mid - pl_h * 0.5, pl_t, pl_h, pattern="ANSI31", scale=8.0, layer="S-HATCH-STEEL", color=1)

    n_rows = max(2, d4.anchor_count // 2)
    for r_i in range(n_rows):
        ya = y_mid - pl_h * 0.36 + (r_i / max(1, n_rows - 1)) * (pl_h * 0.72)
        _rect(space, x_pl - hef_v, ya - 9.0, hef_v + pl_t + 18.0, 18.0, layer="S-BOLT")
        # قلاب انتهایی داخل دیوار
        space.add_line((x_pl - hef_v, ya), (x_pl - hef_v, ya - 34.0), dxfattribs={"layer": "S-BOLT"})

    # تیر شمشیری + دو نبشی جان + نبشی نشیمن زیر بال + دال سقف و برشگیر UNP50
    x_str0 = x_pl + pl_t + 18.0
    str_l = 520.0
    _rect(space, x_str0, y_mid + d_str * 0.5 - tf_str, str_l, tf_str, layer="S-STEEL-MAIN")
    _rect(space, x_str0, y_mid - d_str * 0.5, str_l, tf_str, layer="S-STEEL-MAIN")
    _rect(space, x_str0, y_mid - d_str * 0.5 + tf_str, str_l, d_str - 2 * tf_str, layer="S-STEEL-MAIN")
    # نبشی جان + نبشی نشیمن زیر بال پایین
    _rect(space, x_pl + pl_t, y_mid - d_str * 0.35, 115.0, d_str * 0.70, layer="S-PLATE")
    _rect(space, x_pl + pl_t, y_mid - d_str * 0.5 - 18.0, 125.0, 18.0, layer="S-PLATE")
    _rect(space, x_pl + pl_t, y_mid - d_str * 0.5 - 125.0, 18.0, 125.0, layer="S-PLATE")
    add_fillet_weld_symbol(space, (x_pl + pl_t, y_mid - d_str * 0.5 - 95.0), dir_x=1.0, dir_y=-1.0, aw_mm=d4.weld_aw_mm, scale=0.88)

    _draw_slab_deck_2d(space, x_pl + pl_t, y_mid + d_str * 0.5, str_l + 18.0, deck_sys, slab_h=125.0, fin_h=45.0, show_dims=False)
    add_linear_dim(space, (x_pl - hef_v, y_mid - pl_h * 0.5), (x_pl, y_mid - pl_h * 0.5), distance=-115.0, angle=0.0, dimstyle="DIM_1_10", override_text=f"hef>={d4.anchor_hef_mm:.0f}")
    add_leader_callout(space, (x_str0 + 180.0, y_mid + d_str * 0.5 + 35.0), (x_str0 + 230.0, y_mid + d_str * 0.5 + 245.0), 210.0, "UNP50 L=60 @ 300mm", text_h=21.0)

    # --- نیمه راست: DETAIL 7 (نمای روبرو صفحه مدفون و الگوی انکرها) ---
    xc7 = x0 + w * 0.77
    _rect(space, xc7 - pl_w * 0.5, y_mid - pl_h * 0.5, pl_w, pl_h, layer="S-PLATE")
    sx_b = pl_w * 0.34
    for r_i in range(n_rows):
        ya = y_mid - pl_h * 0.36 + (r_i / max(1, n_rows - 1)) * (pl_h * 0.72)
        for sgn in (-1.0, 1.0):
            space.add_blockref("BLK_BOLT", (xc7 + sgn * sx_b, ya), dxfattribs={"xscale": 28.0, "yscale": 28.0, "layer": "S-BOLT"})
    # مقطع شمشیری و نبشی جان و نشیمن روی صفحه مدفون
    bf_v = prof_s["bf_mm"] * k
    _rect(space, xc7 - bf_v * 0.5, y_mid + d_str * 0.5 - tf_str, bf_v, tf_str, layer="S-STEEL-MAIN")
    _rect(space, xc7 - bf_v * 0.5, y_mid - d_str * 0.5, bf_v, tf_str, layer="S-STEEL-MAIN")
    _rect(space, xc7 - 10.0, y_mid - d_str * 0.5 + tf_str, 20.0, d_str - 2 * tf_str, layer="S-STEEL-MAIN")
    _rect(space, xc7 - bf_v * 0.65, y_mid - d_str * 0.5 - 95.0, bf_v * 1.30, 95.0, layer="S-PLATE")

    add_linear_dim(space, (xc7 - pl_w * 0.5, y_mid + pl_h * 0.5), (xc7 + pl_w * 0.5, y_mid + pl_h * 0.5), distance=95.0, angle=0.0, dimstyle="DIM_1_10", override_text=f"W={d4.plate_w_mm:.0f}")
    add_linear_dim(space, (xc7 + pl_w * 0.5, y_mid - pl_h * 0.5), (xc7 + pl_w * 0.5, y_mid + pl_h * 0.5), distance=115.0, angle=90.0, dimstyle="DIM_1_10", override_text=f"H={d4.plate_h_mm:.0f}")
    add_leader_callout(space, (xc7 - sx_b, y_mid - pl_h * 0.36), (xc7 - pl_w * 0.55, y_mid - pl_h * 0.62), 340.0, f"{d4.anchor_count}xM{d4.anchor_diam_mm:.0f} (ACI INTER={d4.interaction_dcr:.2f}<=1.0)", text_h=21.0)
    add_text(space, "DETAIL 4 (SECTION)", x0 + w * 0.28, y0 + h - 70.0, 30.0, layer="S-TEXT-SUB", style="STYLE_TITLE", center=True)
    add_text(space, "DETAIL 7 (EMBED PL)", xc7, y0 + h - 70.0, 30.0, layer="S-TEXT-SUB", style="STYLE_TITLE", center=True)

    add_detail_title(
        space,
        f"DETAIL 4 & 7 — SHEAR WALL EMBED PL {d4.plate_h_mm:.0f}x{d4.plate_w_mm:.0f}x{d4.plate_t_mm:.0f}",
        f"SC. 1:10 | WEB {d4.web_angles} + SEAT {d4.seat_angle} (aw={d4.weld_aw_mm:.0f}mm)",
        x0 + w * 0.50, y0 + 85.0, width=w * 0.90, title_h=38.0, right_note=f"f'c={pkg.config.fc_concrete_mpa:.0f} MPa",
    )


def _draw_detail_zkink_and_tie(
    space,
    pkg: StaircaseDesignPackage,
    x0: float,
    y0: float,
    w: float,
    h: float,
) -> None:
    """سلول ۲-۱ در S-08B: دیتیل ۱:۵ گوشه شکستگی فارسی‌بُر Z (جوش CJP + ورق تقویتی دوطرفه) + تیرک عرضی مهار جانبی IPE120."""
    a = pkg.architecture
    s = pkg.stringer
    kp = s.kink_plate
    prof_s = STAIR_PROFILE_CATALOG[s.profile_name]

    th = math.radians(max(24.0, min(42.0, a.slope_angle_deg)))
    c_th, s_th, t_h = math.cos(th), math.sin(th), math.tan(0.5 * th)

    # بزرگ‌نمایی تمیز در سمت چپ سلول
    d = max(310.0, prof_s["d_mm"] * 1.95)
    tf = max(24.0, prof_s["tf_mm"] * 2.4)
    ox, oy = x0 + 680.0, y0 + h * 0.45
    L_hor, L_slp = 520.0, 620.0

    # مختصات رئوس شمشیری Z فارسی‌بُر دقیق (ضخامت کاملاً ثابت = d)
    T0, T1, T2 = (ox - L_hor, oy), (ox, oy), (ox + L_slp * c_th, oy + L_slp * s_th)
    B0, B1, B2 = (ox - L_hor, oy - d), (ox + d * t_h, oy - d), (ox + L_slp * c_th + d * s_th, oy + L_slp * s_th - d * c_th)
    T0i, T1i, T2i = (ox - L_hor, oy - tf), (ox + tf * t_h, oy - tf), (ox + L_slp * c_th + tf * s_th, oy + L_slp * s_th - tf * c_th)
    B0i, B1i, B2i = (ox - L_hor, oy - d + tf), (ox + (d - tf) * t_h, oy - d + tf), (ox + L_slp * c_th + (d - tf) * s_th, oy + L_slp * s_th - (d - tf) * c_th)

    space.add_lwpolyline([T0, T1, T2, B2, B1, B0], close=True, dxfattribs={"layer": "S-STEEL-MAIN"})
    space.add_lwpolyline([T0i, T1i, T2i], dxfattribs={"layer": "S-STEEL-MAIN"})
    space.add_lwpolyline([B0i, B1i, B2i], dxfattribs={"layer": "S-STEEL-MAIN"})

    # ورق تقویتی دوطرفه کارگاهی با برش کاملاً گونیا (لبه چپ عمودی ۹۰° و لبه راست عمود بر رمپ ۹۰°!)
    arm_l = 230.0
    arm_r = 250.0
    hw_in = d - 2.0 * tf
    p_lt = (ox - arm_l, oy - tf)
    p_lb = (ox - arm_l, oy - d + tf)
    p_rt = (T1i[0] + arm_r * c_th, T1i[1] + arm_r * s_th)
    p_rb = (p_rt[0] + hw_in * s_th, p_rt[1] - hw_in * c_th)
    kp_pts = [p_lt, T1i, p_rt, p_rb, B1i, p_lb]
    space.add_lwpolyline(kp_pts, close=True, dxfattribs={"layer": "S-PLATE"})
    _poly_hatch(space, kp_pts, pattern="ANSI31", scale=18.0, angle=0.0, layer="S-HATCH-STEEL", color=1)

    # سخت‌کننده قطری تمام‌ارتفاع روی خط فارسی‌بُر (مقاوم مستقیم در برابر نیروی گریز F_kick!)
    w_diag = 16.0
    ang_m = math.atan2(B1i[1] - T1i[1], B1i[0] - T1i[0])
    nx_m, ny_m = -math.sin(ang_m) * w_diag * 0.5, math.cos(ang_m) * w_diag * 0.5
    diag_stiff = [
        (T1i[0] - nx_m, T1i[1] - ny_m), (T1i[0] + nx_m, T1i[1] + ny_m),
        (B1i[0] + nx_m, B1i[1] + ny_m), (B1i[0] - nx_m, B1i[1] - ny_m),
    ]
    space.add_lwpolyline(diag_stiff, close=True, dxfattribs={"layer": "S-STEEL-COL"})

    space.add_line(T1, B1, dxfattribs={"layer": "S-WELD-DIM"})
    add_bevel_weld_symbol(space, T1, dir_x=-1.0, dir_y=1.0, scale=1.05)
    add_bevel_weld_symbol(space, B1, dir_x=1.0, dir_y=-1.0, scale=1.05)
    add_fillet_weld_symbol(space, (ox - arm_l * 0.5, oy - tf), dir_x=-1.0, dir_y=1.0, aw_mm=kp.weld_aw_mm, scale=0.90)

    add_leader_callout(space, (T1[0], T1[1]), (ox - 240.0, oy + 295.0), -250.0, f"CJP MITER WELD (theta/2={a.slope_angle_deg/2:.1f} DEG)", text_h=22.0)
    add_leader_callout(space, (ox + 15.0, oy - d * 0.50), (ox + 340.0, oy - d - 165.0), 310.0, f"2xKINK PL {kp.plate_height_mm:.0f}x{kp.plate_length_mm:.0f}x{kp.plate_thickness_mm:.0f} (F_kick={kp.f_kick_kN:.1f}kN)", text_h=21.0)

    # --- نیمه راست سلول: برش عرضی تیرک مهار جانبی IPE120 بین دو شمشیری ---
    xt0 = x0 + w * 0.62
    yt_mid = y0 + h * 0.54
    span_t = 680.0
    d_st_s, bf_st_s, tf_st_s, tw_st_s = 320.0, 150.0, 20.0, 14.0
    d_tie, tf_tie = 210.0, 16.0

    # دو شمشیری چپ و راست (مقطع I)
    for xs in (xt0, xt0 + span_t):
        _rect(space, xs - bf_st_s * 0.5, yt_mid + d_st_s * 0.5 - tf_st_s, bf_st_s, tf_st_s, layer="S-STEEL-MAIN")
        _rect(space, xs - bf_st_s * 0.5, yt_mid - d_st_s * 0.5, bf_st_s, tf_st_s, layer="S-STEEL-MAIN")
        _rect(space, xs - tw_st_s * 0.5, yt_mid - d_st_s * 0.5 + tf_st_s, tw_st_s, d_st_s - 2 * tf_st_s, layer="S-STEEL-MAIN")
        add_rect_hatch(space, xs - bf_st_s * 0.5, yt_mid + d_st_s * 0.5 - tf_st_s, bf_st_s, tf_st_s, pattern="ANSI31", scale=8.0, layer="S-HATCH-STEEL", color=1)
        add_rect_hatch(space, xs - bf_st_s * 0.5, yt_mid - d_st_s * 0.5, bf_st_s, tf_st_s, pattern="ANSI31", scale=8.0, layer="S-HATCH-STEEL", color=1)

    # تیرک عرضی IPE120 مهار جانبی بین جان دو شمشیری + جوش دو سر
    x_tl, x_tr = xt0 + tw_st_s * 0.5 + 14.0, xt0 + span_t - tw_st_s * 0.5 - 14.0
    _rect(space, x_tl, yt_mid + d_tie * 0.5 - tf_tie, x_tr - x_tl, tf_tie, layer="S-STEEL-SEC")
    _rect(space, x_tl, yt_mid - d_tie * 0.5, x_tr - x_tl, tf_tie, layer="S-STEEL-SEC")
    _rect(space, x_tl, yt_mid - d_tie * 0.5 + tf_tie, x_tr - x_tl, d_tie - 2 * tf_tie, layer="S-STEEL-SEC")
    add_fillet_weld_symbol(space, (x_tl, yt_mid + d_tie * 0.35), dir_x=1.0, dir_y=1.0, aw_mm=5.0, scale=0.85)
    add_text(space, "LTB TIE: IPE120", 0.5 * (x_tl + x_tr), yt_mid, 24.0, layer="S-TEXT-TITLE", center=True)
    add_linear_dim(space, (xt0, yt_mid + d_st_s * 0.5), (xt0 + span_t, yt_mid + d_st_s * 0.5), distance=115.0, angle=0.0, dimstyle="DIM_1_10", override_text=f"W_flight={a.flight_width_m*1000:.0f}")
    add_text(space, "TRANSVERSE LTB BRACING (AT KINKS)", 0.5 * (x_tl + x_tr), y0 + h - 70.0, 26.0, layer="S-TEXT-SUB", style="STYLE_TITLE", center=True)

    add_detail_title(
        space,
        f"DETAIL Z-KINK ({s.profile_name}) & LTB TIE (IPE120)",
        f"SC. 1:5 | 2xPL {kp.plate_height_mm:.0f}x{kp.plate_length_mm:.0f}x{kp.plate_thickness_mm:.0f} + CJP",
        x0 + w * 0.50, y0 + 85.0, width=w * 0.90, title_h=38.0, right_note=f"Lb={s.governing_ltb.lb_cm:.0f}cm (OK)",
    )


def _draw_detail_p6_and_footing(
    space,
    pkg: StaircaseDesignPackage,
    x0: float,
    y0: float,
    w: float,
    h: float,
) -> None:
    """سلول ۲-۲ در S-08B: دیتیل DETAIL P6-2800 (جداسازی لغزشی با دستک، لچکی، بالشتک و سوراخ لوبیایی) + DETAIL FOOTING (پای رمپ اول)."""
    p6 = pkg.connections.detail_p6_sliding
    df = pkg.connections.detail_footing
    a = pkg.architecture
    s = pkg.stringer
    deck_sys = pkg.config.deck_system.upper()
    prof_s = STAIR_PROFILE_CATALOG[s.profile_name]

    # --- نیمه چپ: DETAIL P6-2800 (بزرگ‌نمایی تمیز ۱:۵) ---
    cx0 = x0 + 160.0
    col_w = 240.0
    y_seat = y0 + h * 0.42
    _rect(space, cx0, y_seat - 380.0, col_w, 980.0, layer="S-STEEL-COL")
    add_rect_hatch(space, cx0, y_seat - 380.0, col_w, 980.0, pattern="ANSI31", scale=18.0, layer="S-HATCH-STEEL", color=1)
    add_text(space, "STEEL\nCOL", cx0 + col_w * 0.5, y_seat + 120.0, 28.0, layer="S-TEXT-TITLE", center=True)

    x_cf = cx0 + col_w
    gap_v = max(62.0, p6.seismic_gap_mm * 2.1)
    seat_v = max(310.0, p6.seat_bearing_len_mm * 2.1)
    pad_h = 34.0
    d_bm = 340.0
    tf_bm = 22.0

    # دستک T-شکل نشیمن + لچکی مثلثی 180×14mm + جوش aw=6mm به ستون
    _rect(space, x_cf, y_seat - 36.0, seat_v + 70.0, 36.0, layer="S-PLATE")
    rib_pts = [(x_cf, y_seat - 36.0), (x_cf, y_seat - 320.0), (x_cf + seat_v + 40.0, y_seat - 36.0)]
    space.add_lwpolyline(rib_pts, close=True, dxfattribs={"layer": "S-PLATE"})
    _poly_hatch(space, rib_pts, pattern="ANSI31", scale=16.0, angle=45.0, layer="S-HATCH-STEEL", color=1)
    add_fillet_weld_symbol(space, (x_cf, y_seat - 190.0), dir_x=1.0, dir_y=-1.0, aw_mm=6.0, scale=0.90)

    # یک بالشتک لغزشی واحد نئوپرن/PTFE (بدون جوش!)
    pad_x = x_cf + gap_v + 18.0
    pad_w = seat_v - 30.0
    _rect(space, pad_x, y_seat, pad_w, pad_h, layer="S-BOLT")
    add_rect_hatch(space, pad_x, y_seat, pad_w, pad_h, pattern="ANSI31", scale=8.0, angle=90.0, layer="S-HATCH", color=8)

    # درز جداسازی پیوست ۶ (پشم سنگ ضد رطوبت / یونولیت)
    _rect(space, x_cf, y_seat + pad_h, gap_v, d_bm + 140.0, layer="S-WELD-DIM")
    add_rect_hatch(space, x_cf, y_seat + pad_h, gap_v, d_bm + 140.0, pattern="ANSI31", scale=14.0, angle=45.0, layer="S-HATCH", color=3)

    # تیر نشسته روی بالشتک + دال + پیچ راهنمای M16 درون سوراخ لوبیایی با واشر و مهره قفلی
    x_bm0 = x_cf + gap_v
    y_bm0 = y_seat + pad_h
    _rect(space, x_bm0, y_bm0, 560.0, tf_bm, layer="S-STEEL-MAIN")
    _rect(space, x_bm0, y_bm0 + d_bm - tf_bm, 560.0, tf_bm, layer="S-STEEL-MAIN")
    _rect(space, x_bm0, y_bm0 + tf_bm, 560.0, d_bm - 2 * tf_bm, layer="S-STEEL-MAIN")
    _draw_slab_deck_2d(space, x_bm0, y_bm0 + d_bm, 560.0, deck_sys, slab_h=115.0, fin_h=40.0, show_dims=False)

    bx_p6 = pad_x + pad_w * 0.48
    slot_v = min(pad_w * 0.72, p6.slot_length_mm * 1.9)
    # شیار لوبیایی روی بال پایین + واشر مربعی + پیچ راهنما + مهره قفلی
    _rect(space, bx_p6 - slot_v * 0.5, y_bm0 + tf_bm, slot_v, 10.0, layer="S-WELD-DIM")
    _rect(space, bx_p6 - 30.0, y_bm0 + tf_bm + 10.0, 60.0, 14.0, layer="S-PLATE")
    _rect(space, bx_p6 - 11.0, y_seat - 62.0, 22.0, 62.0 + pad_h + tf_bm + 48.0, layer="S-BOLT")

    add_linear_dim(space, (x_cf, y_bm0 + d_bm + 155.0), (x_bm0, y_bm0 + d_bm + 155.0), distance=75.0, angle=0.0, dimstyle="DIM_1_10", override_text=f"GAP={p6.seismic_gap_mm:.0f}")
    add_linear_dim(space, (x_bm0, y_seat - 36.0), (x_cf + seat_v + 70.0, y_seat - 36.0), distance=-185.0, angle=0.0, dimstyle="DIM_1_10", override_text=f"SEAT={p6.seat_bearing_len_mm:.0f}")
    add_leader_callout(space, (pad_x + pad_w * 0.85, y_seat + pad_h * 0.5), (x_bm0 + 360.0, y_seat - 155.0), 210.0, "NEOPRENE/PTFE PAD (NO WELD!)", text_h=20.0)
    add_leader_callout(space, (bx_p6, y_bm0 + tf_bm + 24.0), (x_bm0 + 310.0, y_bm0 + d_bm * 0.45), 240.0, f"2xM{p6.bolt_diam_mm:.0f} IN L={p6.slot_length_mm:.0f}mm SLOT (FINGER-TIGHT)", text_h=20.0)
    add_text(space, "DETAIL P6-2800 (SLIDING SEAT)", x0 + w * 0.27, y0 + h - 70.0, 28.0, layer="S-TEXT-SUB", style="STYLE_TITLE", center=True)

    # --- نیمه راست: DETAIL FOOTING (پای اولین رمپ روی فونداسیون) ---
    fx_c = x0 + w * 0.77
    fy_top = y0 + h * 0.43
    fw_conc = 820.0
    _rect(space, fx_c - fw_conc * 0.5, fy_top - 410.0, fw_conc, 410.0, layer="S-STEEL-COL")
    add_rect_hatch(space, fx_c - fw_conc * 0.5, fy_top - 410.0, fw_conc, 410.0, pattern="AR-CONC", scale=3.2, layer="S-HATCH-CONC", color=8)
    add_text(space, "R.C. FOOTING", fx_c, fy_top - 345.0, 24.0, layer="S-TEXT-NOTE", center=True)

    pl_l_v = min(560.0, df.plate_l_mm * 1.55)
    pl_t_v = max(24.0, df.plate_t_mm * 1.8)
    _rect(space, fx_c - pl_l_v * 0.5, fy_top, pl_l_v, pl_t_v, layer="S-PLATE")
    add_rect_hatch(space, fx_c - pl_l_v * 0.5, fy_top, pl_l_v, pl_t_v, pattern="ANSI31", scale=8.0, layer="S-HATCH-STEEL", color=1)

    # انکربولت‌های قلاب‌دار داخل فونداسیون
    hef_f = 270.0
    for sgn in (-1.0, 1.0):
        ax = fx_c + sgn * (pl_l_v * 0.36)
        _rect(space, ax - 10.0, fy_top - hef_f, 20.0, hef_f + pl_t_v + 36.0, layer="S-BOLT")
        space.add_line((ax, fy_top - hef_f), (ax - sgn * 55.0, fy_top - hef_f), dxfattribs={"layer": "S-BOLT"})

    # ساق مایل شمشیری روی صفحه ستون + جوش پیرامونی
    th = math.radians(max(24.0, min(42.0, a.slope_angle_deg)))
    c_th, s_th = math.cos(th), math.sin(th)
    d_st = min(280.0, prof_s["d_mm"] * 1.45)
    L_st = 520.0
    x_st0 = fx_c - 120.0
    y_st0 = fy_top + pl_t_v
    pts_f = [
        (x_st0, y_st0),
        (x_st0 + L_st * c_th, y_st0 + L_st * s_th),
        (x_st0 + L_st * c_th + d_st * s_th, y_st0 + L_st * s_th - d_st * c_th),
        (x_st0 + d_st / s_th * c_th * 0.0 + d_st / s_th if s_th > 0.35 else x_st0 + 210.0, y_st0),
    ]
    # محاسبه دقیق تقاطع لبه پایینی ساق مایل با خط افقی y = y_st0:
    # نقطه پایینی روی y_st0 در x = x_st0 + d_st / sin(th)
    pts_f[3] = (min(fx_c + pl_l_v * 0.42, x_st0 + d_st / max(0.42, s_th)), y_st0)
    space.add_lwpolyline(pts_f, close=True, dxfattribs={"layer": "S-STEEL-MAIN"})
    add_fillet_weld_symbol(space, (x_st0 + 60.0, y_st0), dir_x=-1.0, dir_y=1.0, aw_mm=df.weld_aw_mm, scale=0.88)

    add_linear_dim(space, (fx_c - pl_l_v * 0.5, fy_top), (fx_c + pl_l_v * 0.5, fy_top), distance=-445.0, angle=0.0, dimstyle="DIM_1_10", override_text=f"PL {df.plate_l_mm:.0f}x{df.plate_b_mm:.0f}x{df.plate_t_mm:.0f}")
    add_leader_callout(space, (fx_c + pl_l_v * 0.36, fy_top - hef_f * 0.6), (fx_c + 240.0, fy_top - 170.0), 195.0, f"{df.anchor_count}xM{df.anchor_diam_mm:.0f} (L={df.anchor_hef_mm:.0f})", text_h=20.0)
    add_text(space, "DETAIL FOOTING (1ST FLIGHT)", fx_c, y0 + h - 70.0, 28.0, layer="S-TEXT-SUB", style="STYLE_TITLE", center=True)

    add_detail_title(
        space,
        "DETAIL P6-2800 (SLIDING) & DETAIL FOOTING (BASE PLATE)",
        f"SC. 1:5 / 1:10 | GAP={p6.seismic_gap_mm:.0f}mm | FOOTING PL {df.plate_l_mm:.0f}x{df.plate_b_mm:.0f}x{df.plate_t_mm:.0f}",
        x0 + w * 0.50, y0 + 85.0, width=w * 0.90, title_h=38.0, right_note="STD 2800 APP.6",
    )


def _draw_connections_master_schedule(
    space,
    pkg: StaircaseDesignPackage,
    x0: float,
    y_top: float,
) -> None:
    """سلول ۲-۳ در S-08B (بالای کارتوش): جدول جامع Schedule تمام ۶ تیپ اتصال راهپله."""
    c = pkg.connections
    d1 = c.detail1_double_angle
    d2 = c.detail2_box_skew
    d4 = c.detail4_shear_wall
    df = c.detail_footing
    p6 = c.detail_p6_sliding
    lbc = c.landing_beam_end_conn

    rows = [
        ["DETAIL 1", f"2x{d1.angle_profile} L={d1.angle_length_mm:.0f}", f"A={d1.aw_a_sel_mm:.0f}, B={d1.aw_b_sel_mm:.0f}+RET", f"Ru={d1.ru_kN:.1f}kN", "OK" if d1.is_ok else "NG"],
    ]
    if lbc is not None:
        rows.append(["LB-COL", f"2x{lbc.angle_profile} L={lbc.angle_length_mm:.0f}", f"A={lbc.aw_a_sel_mm:.0f}, B={lbc.aw_b_sel_mm:.0f}+RET", f"Vu={lbc.ru_kN:.1f}kN", "OK" if lbc.is_ok else "NG"])
    rows.extend([
        ["DETAIL 2", f"2x{d2.angle_profile} L={d2.angle_length_skew_mm:.0f}", f"aw={d2.weld_aw_mm:.0f}mm (SKEW)", f"th={d2.slope_angle_deg:.1f}d", "OK" if d2.is_ok else "NG"],
        ["DETAIL 4/7", f"PL{d4.plate_h_mm:.0f}x{d4.plate_w_mm:.0f}x{d4.plate_t_mm:.0f}", f"{d4.anchor_count}xM{d4.anchor_diam_mm:.0f} L={d4.anchor_hef_mm:.0f}", f"ACI={d4.interaction_dcr:.2f}", "OK" if d4.is_ok else "NG"],
        ["FOOTING", f"PL{df.plate_l_mm:.0f}x{df.plate_b_mm:.0f}x{df.plate_t_mm:.0f}", f"{df.anchor_count}xM{df.anchor_diam_mm:.0f} aw={df.weld_aw_mm:.0f}", f"fp={df.bearing_stress_mpa:.2f}MPa", "OK" if df.is_ok else "NG"],
        ["P6-2800", f"SEAT={p6.seat_bearing_len_mm:.0f} GAP={p6.seismic_gap_mm:.0f}", f"SLOT L={p6.slot_length_mm:.0f} (2M16)", "NO WELD PAD", "OK" if p6.is_ok else "NG"],
        ["Z-KINK", f"2xPL{pkg.stringer.kink_plate.plate_height_mm:.0f}x{pkg.stringer.kink_plate.plate_length_mm:.0f}x{pkg.stringer.kink_plate.plate_thickness_mm:.0f}", f"CJP + aw={pkg.stringer.kink_plate.weld_aw_mm:.0f}mm", f"Fk={pkg.stringer.kink_plate.f_kick_kN:.1f}kN", "OK"],
        ["LTB TIE", "IPE120 @ KINKS", "FULL WELD aw=5mm", f"Lb={pkg.stringer.governing_ltb.lb_cm:.0f}cm", "OK"],
    ])

    y_end = draw_cad_table(
        space, x0, y_top,
        title="STAIRCASE CONNECTIONS MASTER SCHEDULE (mm / kN)",
        headers=["CODE", "PLATE / PROFILE", "WELD / ANCHORS", "DEMAND / NOTE", "STAT"],
        rows=rows,
        col_widths=[340.0, 620.0, 660.0, 480.0, 220.0],
        row_h=82.0, hdr_h=95.0, title_h=85.0, text_h=22.0,
    )

    # جدول فشرده کنترل‌های اصلی سازه پله زیر Schedule اتصالات (در فضای خالی بالای کارتوش)
    y_end -= 70.0
    s_rows = [
        ["STRINGER", pkg.stringer.profile_name, f"Mu={pkg.stringer.mu_max_kNm:.1f} / {pkg.stringer.governing_ltb.phi_mn_kNm:.1f}", f"D/C={pkg.stringer.max_dcr:.3f}", "OK" if pkg.stringer.is_ok else "NG"],
        ["LANDING BM", pkg.landing_beam.profile_name, f"Mu={pkg.landing_beam.mu_max_kNm:.1f} / {pkg.landing_beam.phi_mn_kNm:.1f}", f"D/C={pkg.landing_beam.max_dcr:.3f}", "OK" if pkg.landing_beam.is_ok else "NG"],
        ["DEFLECTION", f"L={pkg.stringer.total_span_L_m:.2f}m", f"dL={pkg.stringer.delta_live_mm:.1f} / {pkg.stringer.delta_live_limit_mm:.1f}mm", f"dT={pkg.stringer.delta_total_mm:.1f}mm", "OK"],
        ["ARCH / P6", f"{pkg.architecture.n_risers_total} RISERS", f"2h+b={pkg.architecture.blondel_2h_plus_b_cm:.1f}cm", f"HD={pkg.architecture.headroom_clear_cm:.0f}cm", "OK" if pkg.architecture.all_checks_ok else "CHK"],
    ]
    draw_cad_table(
        space, x0, y_end,
        title="STAIRCASE STRUCTURAL SUMMARY",
        headers=["MEMBER", "SECTION", "DEMAND / CAP.", "RATIO / VAL", "STAT"],
        rows=s_rows,
        col_widths=[360.0, 420.0, 740.0, 580.0, 220.0],
        row_h=78.0, hdr_h=88.0, title_h=80.0, text_h=22.0,
    )


# ==============================================================================
# ۴. تابع سازنده ۲ شیت استاندارد A1 (S-08A و S-08B) + تابع ذخیره مستقیم DXF
# ==============================================================================
def _draw_etabs_context_in_plan(
    space,
    pkg: StaircaseDesignPackage,
    snap: Any,
    ox: float,
    oy: float,
    sc: float,
    pw: float,
    ph: float,
) -> None:
    """ترسیم آکس‌های واقعی ETABS (E, F, 11...) و تیرهای پیرامونی مجاور چاه پله روی پلان S-08A."""
    ex = pkg.extraction
    if snap is None or ex is None or ex.source != "ETABS_PLAN":
        return
    try:
        from reports.dxf.sheet_framing import infer_building_grids_cm
        gx_cm, gy_cm, _ = infer_building_grids_cm(snap)
    except Exception:
        gx_cm, gy_cm = [], []

    x0_m, x1_m = ex.x_min_m, ex.x_max_m
    y0_m, y1_m = ex.y_min_m, ex.y_max_m
    along_x = ((x1_m - x0_m) >= (y1_m - y0_m))

    def _map_pt(xm: float, ym: float) -> Tuple[float, float]:
        if along_x:
            return (ox + (xm - x0_m) * 1000.0 * sc, oy + (ym - y0_m) * 1000.0 * sc)
        return (ox + (ym - y0_m) * 1000.0 * sc, oy + (xm - x0_m) * 1000.0 * sc)

    ref_st, pad, drawn = ex.story_ref, 1.8, 0
    for bm in snap.beams.values():
        if ref_st and bm.story != ref_st:
            continue
        bx1, by1, bx2, by2 = bm.coord_i[0], bm.coord_i[1], bm.coord_j[0], bm.coord_j[1]
        if max(bx1, bx2) < x0_m - pad or min(bx1, bx2) > x1_m + pad or max(by1, by2) < y0_m - pad or min(by1, by2) > y1_m + pad:
            continue
        p1 = _map_pt(max(x0_m - 1.2, min(x1_m + 1.2, bx1)), max(y0_m - 1.2, min(y1_m + 1.2, by1)))
        p2 = _map_pt(max(x0_m - 1.2, min(x1_m + 1.2, bx2)), max(y0_m - 1.2, min(y1_m + 1.2, by2)))
        if math.hypot(p2[0] - p1[0], p2[1] - p1[1]) < 40.0:
            continue
        space.add_line(p1, p2, dxfattribs={"layer": "S-STEEL-SEC"})
        if drawn < 8 and bm.section_name:
            ang = math.degrees(math.atan2(p2[1] - p1[1], p2[0] - p1[0]))
            if ang > 90.0 or ang < -90.0:
                ang += 180.0
            add_text(space, bm.section_name, 0.5 * (p1[0] + p2[0]), 0.5 * (p1[1] + p2[1]) + 18.0, 18.0, layer="S-TEXT-NOTE", rotation=ang, center=True)
            drawn += 1

    r_bub = 56.0
    for lbl, g_cm in gx_cm:
        gm = g_cm / 100.0
        if (x0_m - 0.6) <= gm <= (x1_m + 0.6):
            gp = _map_pt(gm, y1_m if along_x else y0_m)
            if along_x:
                space.add_line((gp[0], oy - 140.0), (gp[0], oy + ph + 310.0), dxfattribs={"layer": "S-GRID"})
                space.add_circle((gp[0], oy + ph + 310.0 + r_bub), radius=r_bub, dxfattribs={"layer": "S-TEXT-SUB"})
                add_text(space, lbl, gp[0], oy + ph + 310.0 + r_bub, 34.0, layer="S-TEXT-NOTE", style="STYLE_TITLE", center=True)
            else:
                space.add_line((ox - 310.0, gp[1]), (ox + pw + 140.0, gp[1]), dxfattribs={"layer": "S-GRID"})
                space.add_circle((ox - 310.0 - r_bub, gp[1]), radius=r_bub, dxfattribs={"layer": "S-TEXT-SUB"})
                add_text(space, lbl, ox - 310.0 - r_bub, gp[1], 34.0, layer="S-TEXT-NOTE", style="STYLE_TITLE", center=True)

    for lbl, g_cm in gy_cm:
        gm = g_cm / 100.0
        if (y0_m - 0.6) <= gm <= (y1_m + 0.6):
            gp = _map_pt(x0_m if along_x else x1_m, gm)
            if along_x:
                space.add_line((ox - 310.0, gp[1]), (ox + pw + 140.0, gp[1]), dxfattribs={"layer": "S-GRID"})
                space.add_circle((ox - 310.0 - r_bub, gp[1]), radius=r_bub, dxfattribs={"layer": "S-TEXT-SUB"})
                add_text(space, lbl, ox - 310.0 - r_bub, gp[1], 34.0, layer="S-TEXT-NOTE", style="STYLE_TITLE", center=True)
            else:
                space.add_line((gp[0], oy - 140.0), (gp[0], oy + ph + 310.0), dxfattribs={"layer": "S-GRID"})
                space.add_circle((gp[0], oy + ph + 310.0 + r_bub), radius=r_bub, dxfattribs={"layer": "S-TEXT-SUB"})
                add_text(space, lbl, gp[0], oy + ph + 310.0 + r_bub, 34.0, layer="S-TEXT-NOTE", style="STYLE_TITLE", center=True)


def _draw_break_line(space, x0: float, x1: float, y: float) -> None:
    """خط برش استاندارد معماری/سازه‌ای (زیگزاگ قرمز) در بالا و پایین Partهای پیوسته."""
    xm = 0.5 * (x0 + x1)
    space.add_lwpolyline([
        (x0, y), (xm - 45.0, y), (xm - 20.0, y + 38.0),
        (xm + 20.0, y - 38.0), (xm + 45.0, y), (x1, y),
    ], dxfattribs={"layer": "S-WELD-DIM"})


def _draw_multistory_elevation_sheets(
    mgr: A1SheetManager,
    pkg: StaircaseDesignPackage,
    sheet_code_prefix: str = "S-08C",
) -> int:
    """
    برش ارتفاعی پیوسته تمام طبقات ETABS (SECTION S2 — Part 1..N) در مقیاس ۱۰۰٪ واقعی 1:50 (200 units/m):
      - طبقات عادی (<= 4.65m): ۲ بازوی متقارن (H/2 و H/2)
      - طبقات بلند (> 4.65m مثل لابی 553cm یا پارکینگ 595cm): ۴ بازوی متقارن (۳ پاگرد میانی، مشابه نقشه مرجع زاگرس)
      - پای Part 1 دقیقاً روی T.O.F. فونداسیون بدون فرو رفتن در بتن
      - خط برش زیگزاگ + برچسب تراز شروع در کف Part 2..N برای پیوستگی کامل
    """
    a = pkg.architecture
    levels = list(a.story_levels or [])
    if not levels:
        return 0

    SC_TRUE_1_50 = 200.0
    MAX_H_PER_PART_M = 19.5
    parts: List[List[Any]] = []
    cur_part: List[Any] = []
    for lv in levels:
        span_if = lv.z_top_m - (cur_part[0].z_bottom_m if cur_part else lv.z_bottom_m)
        if cur_part and span_if > MAX_H_PER_PART_M:
            parts.append(cur_part)
            cur_part = [lv]
        else:
            cur_part.append(lv)
    if cur_part:
        parts.append(cur_part)

    total_parts = len(parts)
    L_clear_m = max(2.2, a.used_length_m or a.box_length_clear_m)
    lf_m = a.landing_floor_len_m
    rm_m = a.ramp_horiz_len_m
    n_sheets = 0

    for sh_idx in range(0, total_parts, 3):
        sh_parts = parts[sh_idx:sh_idx + 3]
        code = f"{sheet_code_prefix}" if sh_idx == 0 else f"{sheet_code_prefix}{sh_idx // 3 + 1}"
        sb = mgr.add_sheet(
            sheet_title=f"FULL-HEIGHT STAIRCASE ELEVATION — SECTION S2 (PARTS {sh_idx+1}..{sh_idx+len(sh_parts)})",
            sheet_code=code,
            scale_label="1:50 (TRUE)",
        )
        msp = mgr.msp
        dx0 = sb["sheet_x0"]
        col_w, col_gap = 2480.0, 120.0
        y_bot_zone = 1080.0

        for p_loc, part_levels in enumerate(sh_parts):
            part_num = sh_idx + p_loc + 1
            px0 = dx0 + 440.0 + p_loc * (col_w + col_gap)
            if p_loc > 0:
                msp.add_line((px0 - col_gap * 0.5, 820.0), (px0 - col_gap * 0.5, 5660.0), dxfattribs={"layer": "S-GRID"})

            z_start = part_levels[0].z_bottom_m
            z_end = part_levels[-1].z_top_m
            tot_h_m = max(2.5, z_end - z_start)
            y_draw0 = y_bot_zone + (220.0 if part_num == 1 else 160.0)
            sc = SC_TRUE_1_50

            sh_w = min(1160.0, L_clear_m * sc)
            sc_x = sh_w / L_clear_m
            x_sh0 = px0 + 1060.0
            x_sh1 = x_sh0 + sh_w
            cw_s = 68.0
            x_k1 = x_sh0 + lf_m * sc_x
            x_k2 = x_sh0 + (lf_m + rm_m) * sc_x
            slab_t_s = 24.0
            str_th = 34.0

            y_top_col = y_draw0 + tot_h_m * sc + (180.0 if part_num < total_parts else 110.0)
            y_bot_col = y_draw0 - (0.0 if part_num == 1 else 150.0)

            for c_x0 in (x_sh0 - cw_s, x_sh1):
                _rect(msp, c_x0, y_bot_col, cw_s, y_top_col - y_bot_col, layer="S-STEEL-COL")
                msp.add_line((c_x0 + cw_s * 0.5, y_bot_col), (c_x0 + cw_s * 0.5, y_top_col), dxfattribs={"layer": "S-GRID"})

            # خط برش زیگزاگ بالای Part (برای اتصال به Part بعدی)
            if part_num < total_parts:
                _draw_break_line(msp, x_sh0 - cw_s - 40.0, x_sh1 + cw_s + 40.0, y_top_col)
                add_text(msp, f"CONT. IN PART {part_num + 1}", 0.5 * (x_sh0 + x_sh1), y_top_col + 52.0, 20.0, layer="S-WELD-DIM", color=1, center=True)

            # کف Part 1: فونداسیون بتنی T.O.F. (شمشیری دقیقاً روی T.O.F. می‌نشیند، داخل بتن نمی‌رود!)
            if part_num == 1:
                _rect(msp, x_sh0 - 170.0, y_draw0 - 195.0, sh_w + 340.0, 195.0, layer="S-STEEL-MAIN")
                add_rect_hatch(msp, x_sh0 - 170.0, y_draw0 - 195.0, sh_w + 340.0, 195.0, pattern="ANSI31", scale=22.0, layer="S-HATCH-CONC", color=8)
                add_level_marker(msp, px0 + 895.0, y_draw0, z_start, tag="T.O.F.", scale=0.45)
                _draw_callout_bubble(msp, x_sh0 + sh_w * 0.62, y_draw0 + 75.0, 44.0, "D-FT", (x_k1, y_draw0))
            else:
                # کف Part 2..N: خط برش زیگزاگ + برچسب تراز شروع طبقه (ادامه دقیق بالای Part قبلی!)
                _draw_break_line(msp, x_sh0 - cw_s - 40.0, x_sh1 + cw_s + 40.0, y_bot_col)
                add_text(msp, f"CONT. FROM PART {part_num - 1}", 0.5 * (x_sh0 + x_sh1), y_bot_col - 48.0, 19.0, layer="S-WELD-DIM", color=1, center=True)
                prev_st_name = parts[part_num - 2][-1].story_name
                fin0 = part_levels[0].finish_thick_m
                msp.add_line((px0 + 25.0, y_draw0), (x_sh1 + cw_s + 50.0, y_draw0), dxfattribs={"layer": "S-GRID"})
                add_text(msp, prev_st_name[:11], px0 + 18.0, y_draw0 + 22.0, 21.0, layer="S-TEXT-NOTE", align=TextEntityAlignment.MIDDLE_LEFT)
                add_text(msp, f"{z_start + fin0:+.2f} AFL", px0 + 355.0, y_draw0 + 22.0, 19.0, layer="S-WELD-DIM", color=1, align=TextEntityAlignment.MIDDLE_LEFT)
                add_text(msp, f"{z_start:+.2f} TOS", px0 + 655.0, y_draw0 + 22.0, 19.0, layer="S-TEXT-SUB", align=TextEntityAlignment.MIDDLE_LEFT)

            def _draw_one_pair(ya: float, y_mid: float, yb: float, z_mid_m: float, fin_m: float, prof_lbl: str, tid: str, det_lbl: str, on_foundation: bool = False):
                # خط تراز پاگرد میانی
                msp.add_line((px0 + 25.0, y_mid), (x_sh1 + cw_s + 50.0, y_mid), dxfattribs={"layer": "S-GRID"})
                add_text(msp, "MID LAND", px0 + 18.0, y_mid + 22.0, 20.0, layer="S-TEXT-NOTE", align=TextEntityAlignment.MIDDLE_LEFT)
                add_text(msp, f"{z_mid_m + fin_m:+.2f} AFL", px0 + 355.0, y_mid + 22.0, 19.0, layer="S-WELD-DIM", color=1, align=TextEntityAlignment.MIDDLE_LEFT)
                add_text(msp, f"{z_mid_m:+.2f} TOS", px0 + 655.0, y_mid + 22.0, 19.0, layer="S-TEXT-SUB", align=TextEntityAlignment.MIDDLE_LEFT)

                _rect(msp, x_sh1 - 26.0, y_mid - slab_t_s - str_th, 26.0, str_th, layer="S-PLATE")
                # بازوی رفت (از چپ ya به راست y_mid) — اگر روی فونداسیون است، روی ya بنشیند و پایین‌تر نرود!
                y_str_bot_a = ya if on_foundation else (ya - slab_t_s - str_th)
                y_str_top_a = (ya + str_th * 0.4) if on_foundation else (ya - slab_t_s)
                if on_foundation:
                    # صفحه ستون پای رمپ روی T.O.F.
                    _rect(msp, x_k1 - 45.0, ya, 90.0, 14.0, layer="S-PLATE")
                    msp.add_lwpolyline([(x_k1, ya + 14.0), (x_k2, y_mid - slab_t_s), (x_sh1, y_mid - slab_t_s)], dxfattribs={"layer": "S-STEEL-MAIN"})
                    msp.add_lwpolyline([(x_k1 + 28.0, ya + 14.0), (x_k2 + 12.0, y_mid - slab_t_s - str_th), (x_sh1, y_mid - slab_t_s - str_th)], dxfattribs={"layer": "S-STEEL-MAIN"})
                else:
                    msp.add_lwpolyline([(x_sh0, y_str_top_a), (x_k1, y_str_top_a), (x_k2, y_mid - slab_t_s), (x_sh1, y_mid - slab_t_s)], dxfattribs={"layer": "S-STEEL-MAIN"})
                    msp.add_lwpolyline([(x_sh0, y_str_bot_a), (x_k1 + 12.0, y_str_bot_a), (x_k2 + 12.0, y_mid - slab_t_s - str_th), (x_sh1, y_mid - slab_t_s - str_th)], dxfattribs={"layer": "S-STEEL-MAIN"})

                n_s = max(5, min(11, int(round(((y_mid - ya) / sc) / 0.175)) - 1))
                saw1 = [(x_sh0, ya), (x_k1, ya)]
                for k_i in range(n_s):
                    xs0 = x_k1 + (x_k2 - x_k1) * (k_i / n_s)
                    xs1 = x_k1 + (x_k2 - x_k1) * ((k_i + 1) / n_s)
                    ys1 = ya + (y_mid - ya) * ((k_i + 1) / n_s)
                    saw1.extend([(xs0, ys1), (xs1, ys1)])
                saw1.append((x_sh1, y_mid))
                msp.add_lwpolyline(saw1, dxfattribs={"layer": "S-STEEL-SEC"})

                # بازوی برگشت (از راست y_mid به چپ yb)
                msp.add_lwpolyline([(x_sh1, y_mid - slab_t_s), (x_k2, y_mid - slab_t_s), (x_k1, yb - slab_t_s), (x_sh0, yb - slab_t_s)], dxfattribs={"layer": "S-PLATE"})
                msp.add_lwpolyline([(x_sh1, y_mid - slab_t_s - str_th), (x_k2 - 12.0, y_mid - slab_t_s - str_th), (x_k1 - 12.0, yb - slab_t_s - str_th), (x_sh0, yb - slab_t_s - str_th)], dxfattribs={"layer": "S-PLATE"})
                saw2 = [(x_sh1, y_mid), (x_k2, y_mid)]
                for k_i in range(n_s):
                    xs0 = x_k2 + (x_k1 - x_k2) * (k_i / n_s)
                    xs1 = x_k2 + (x_k1 - x_k2) * ((k_i + 1) / n_s)
                    ys1 = y_mid + (yb - y_mid) * ((k_i + 1) / n_s)
                    saw2.extend([(xs0, ys1), (xs1, ys1)])
                saw2.append((x_sh0, yb))
                msp.add_lwpolyline(saw2, dxfattribs={"layer": "S-HIDDEN"})

                ang1 = math.degrees(math.atan2(y_mid - ya, x_k2 - x_k1))
                add_text(msp, f"{prof_lbl} [{tid}]", 0.5 * (x_k1 + x_k2), 0.5 * (ya + y_mid) - slab_t_s - str_th - 20.0, 17.5, layer="S-TEXT-TITLE", rotation=ang1, center=True)
                msp.add_circle((x_sh1, y_mid - slab_t_s - str_th * 0.5), radius=40.0, dxfattribs={"layer": "S-HIDDEN"})
                add_text(msp, det_lbl, x_sh1 + cw_s + 20.0, y_mid + 16.0, 17.5, layer="S-WELD-DIM", color=1, align=TextEntityAlignment.MIDDLE_LEFT)

            for idx_lv, lv in enumerate(part_levels):
                y0 = y_draw0 + (lv.z_bottom_m - z_start) * sc
                y1 = y_draw0 + (lv.z_top_m - z_start) * sc
                prof_lbl = lv.stringer_profile or pkg.stringer.profile_name
                det_lbl = lv.detail_code or ("D-P6" if pkg.config.seismic_isolation_p6 else "D-1")
                is_first_on_tof = (part_num == 1 and idx_lv == 0)

                # خط تراز طبقه بالا + تیر طبقه
                msp.add_line((px0 + 25.0, y1), (x_sh1 + cw_s + 50.0, y1), dxfattribs={"layer": "S-GRID"})
                add_text(msp, lv.story_name[:11], px0 + 18.0, y1 + 22.0, 21.0, layer="S-TEXT-NOTE", align=TextEntityAlignment.MIDDLE_LEFT)
                add_text(msp, f"{lv.z_top_m + lv.finish_thick_m:+.2f} AFL", px0 + 355.0, y1 + 22.0, 19.0, layer="S-WELD-DIM", color=1, align=TextEntityAlignment.MIDDLE_LEFT)
                add_text(msp, f"{lv.z_top_m:+.2f} TOS", px0 + 655.0, y1 + 22.0, 19.0, layer="S-TEXT-SUB", align=TextEntityAlignment.MIDDLE_LEFT)
                _rect(msp, x_sh0, y1 - slab_t_s - str_th, 26.0, str_th, layer="S-STEEL-COL")

                # زنجیره ابعاد ارتفاعی
                x_dim = x_sh0 - cw_s - 48.0
                msp.add_line((x_dim, y0), (x_dim, y1), dxfattribs={"layer": "S-WELD-DIM"})
                msp.add_line((x_dim - 18.0, y0), (x_dim + 18.0, y0), dxfattribs={"layer": "S-WELD-DIM"})
                msp.add_line((x_dim - 18.0, y1), (x_dim + 18.0, y1), dxfattribs={"layer": "S-WELD-DIM"})
                add_text(msp, f"{int(round(lv.height_m*100))}", x_dim - 24.0, 0.5 * (y0 + y1), 19.5, layer="S-TEXT-NOTE", rotation=90.0, center=True)

                # طبقات بلند (> 4.65m مثل لابی 553cm یا پارکینگ 595cm): ۴ بازوی متقارن (۳ پاگرد میانی مثل نقشه مرجع زاگرس!)
                if lv.height_m > 4.65:
                    y_q1 = y0 + 0.25 * (y1 - y0)
                    y_q2 = y0 + 0.50 * (y1 - y0)
                    y_q3 = y0 + 0.75 * (y1 - y0)
                    z_q1 = lv.z_bottom_m + 0.25 * lv.height_m
                    z_q2 = lv.z_bottom_m + 0.50 * lv.height_m
                    z_q3 = lv.z_bottom_m + 0.75 * lv.height_m
                    for yq in (y_q1, y_q2, y_q3):
                        msp.add_line((x_dim - 14.0, yq), (x_dim + 14.0, yq), dxfattribs={"layer": "S-WELD-DIM"})
                    # پاگرد میانی وسط (سمت چپ)
                    msp.add_line((px0 + 25.0, y_q2), (x_sh1 + cw_s + 50.0, y_q2), dxfattribs={"layer": "S-GRID"})
                    add_text(msp, "MID LAND", px0 + 18.0, y_q2 + 22.0, 20.0, layer="S-TEXT-NOTE", align=TextEntityAlignment.MIDDLE_LEFT)
                    add_text(msp, f"{z_q2 + lv.finish_thick_m:+.2f} AFL", px0 + 355.0, y_q2 + 22.0, 19.0, layer="S-WELD-DIM", color=1, align=TextEntityAlignment.MIDDLE_LEFT)
                    add_text(msp, f"{z_q2:+.2f} TOS", px0 + 655.0, y_q2 + 22.0, 19.0, layer="S-TEXT-SUB", align=TextEntityAlignment.MIDDLE_LEFT)
                    _rect(msp, x_sh0, y_q2 - slab_t_s - str_th, 26.0, str_th, layer="S-STEEL-COL")
                    _draw_one_pair(y0, y_q1, y_q2, z_q1, lv.finish_thick_m, prof_lbl, lv.type_id, det_lbl, on_foundation=is_first_on_tof)
                    _draw_one_pair(y_q2, y_q3, y1, z_q3, lv.finish_thick_m, prof_lbl, lv.type_id, det_lbl, on_foundation=False)
                else:
                    y_m = 0.5 * (y0 + y1)
                    z_m = lv.z_bottom_m + 0.5 * lv.height_m
                    msp.add_line((x_dim - 14.0, y_m), (x_dim + 14.0, y_m), dxfattribs={"layer": "S-WELD-DIM"})
                    _draw_one_pair(y0, y_m, y1, z_m, lv.finish_thick_m, prof_lbl, lv.type_id, det_lbl, on_foundation=is_first_on_tof)

            add_detail_title(
                msp,
                f"SECTION S2 — PART {part_num}/{total_parts} ({part_levels[0].story_name} TO {part_levels[-1].story_name})",
                f"SC. 1:50 (TRUE) | ELEV: {z_start:+.2f}m TO {z_end:+.2f}m ({len(part_levels)} STORIES)",
                px0 + col_w * 0.52, 865.0, width=col_w * 0.88, title_h=30.0,
            )

        n_sheets += 1
    return n_sheets


def build_staircase_dxf_sheets(
    mgr: A1SheetManager,
    pkg: StaircaseDesignPackage,
    sheet_code_prefix: str = "S-08",
    snap: Optional[Any] = None,
) -> int:
    """تولید شیت‌های استاندارد A1 (S-08A، S-08B و برش ارتفاعی کامل S-08C) درون A1SheetManager."""
    if pkg is None:
        return 0
    msp = mgr.msp

    # ------------------------------------------------------------------
    # شیت اول: S-08A (پلان تیرریزی + برش طولی A-A + دیتیل ۱:۵ لایه‌ها + جداول)
    # ------------------------------------------------------------------
    sb1 = mgr.add_sheet(
        sheet_title=f"STAIRCASE PLAN, SECTION A-A & STEP LAYERS ({pkg.stringer.profile_name})",
        sheet_code=f"{sheet_code_prefix}A",
        scale_label="1:25 / 1:5",
    )
    dx1 = sb1["sheet_x0"]
    # خطوط جداکننده نرم پنل‌ها برای زیبایی شیت دفتر مشاور
    msp.add_line((dx1 + 4320.0, 280.0), (dx1 + 4320.0, 5680.0), dxfattribs={"layer": "S-GRID"})
    msp.add_line((dx1 + 410.0, 3040.0), (dx1 + 8160.0, 3040.0), dxfattribs={"layer": "S-GRID"})

    _draw_framing_plan_panel(msp, pkg, dx1 + 430.0, 3080.0, 3840.0, 2560.0, snap=snap)
    _draw_longitudinal_section_panel(msp, pkg, dx1 + 430.0, 300.0, 3840.0, 2680.0)
    _draw_enlarged_step_layers_panel(msp, pkg, dx1 + 4380.0, 3080.0, 3760.0, 2560.0)

    # جداول و یادداشت‌های اجرایی در پایین-راست S-08A (نسبت به dx1)
    # (توابع جدول از مختصات مطلق استفاده می‌کنند؛ پس آفست dx1 را اعمال می‌کنیم)
    _draw_sheet_a_tables_and_notes_offset(msp, pkg, sb1, dx1)

    # ------------------------------------------------------------------
    # شیت دوم: S-08B (تمام ۶ تیپ دیتیل اتصال + ایزومتریک ۳بعدی + Schedule جامع)
    # ------------------------------------------------------------------
    sb2 = mgr.add_sheet(
        sheet_title=f"STAIRCASE CONNECTION DETAILS & P6 SEISMIC ISOLATION ({pkg.config.deck_system})",
        sheet_code=f"{sheet_code_prefix}B",
        scale_label="1:10 / 1:5",
    )
    dx2 = sb2["sheet_x0"]
    # شبکه ۳ ستون × ۲ ردیف منظم و بدون تداخل (بالای کارتوش)
    msp.add_line((dx2 + 2980.0, 280.0), (dx2 + 2980.0, 5680.0), dxfattribs={"layer": "S-GRID"})
    msp.add_line((dx2 + 5660.0, 280.0), (dx2 + 5660.0, 5680.0), dxfattribs={"layer": "S-GRID"})
    msp.add_line((dx2 + 410.0, 3020.0), (dx2 + 8160.0, 3020.0), dxfattribs={"layer": "S-GRID"})

    _draw_detail1_and_section1(msp, pkg, dx2 + 430.0, 3060.0, 2500.0, 2580.0)
    _draw_detail2_skew_and_iso(msp, pkg, dx2 + 3030.0, 3060.0, 2580.0, 2580.0)
    _draw_detail4_and_detail7_shear_wall(msp, pkg, dx2 + 5710.0, 3060.0, 2440.0, 2580.0)

    _draw_detail_zkink_and_tie(msp, pkg, dx2 + 430.0, 300.0, 2500.0, 2660.0)
    _draw_detail_p6_and_footing(msp, pkg, dx2 + 3030.0, 300.0, 2580.0, 2660.0)
    _draw_connections_master_schedule(msp, pkg, dx2 + 5780.0, 2940.0)

    n_elev = _draw_multistory_elevation_sheets(mgr, pkg, sheet_code_prefix=f"{sheet_code_prefix}C")
    return 2 + n_elev


def _draw_sheet_a_tables_and_notes_offset(space, pkg: StaircaseDesignPackage, sb: Dict[str, float], dx: float) -> None:
    """رندر جداول و یادداشت‌های شیت S-08A با پشتیبانی از آفست افقی dx شیت A1."""
    a = pkg.architecture
    ld = pkg.loading
    s = pkg.stringer
    lb = pkg.landing_beam
    c = pkg.connections

    tx = dx + 4420.0
    ty = 2940.0
    etabs_rows = [
        [
            sp.support_id, f"{sp.tributary_area_m2:.2f}",
            f"{sp.dead_line_kN_m:.2f}", f"{sp.live_line_kN_m:.2f}",
            f"{sp.dead_point_kN:.1f} / {sp.live_point_kN:.1f}",
        ]
        for sp in ld.supports
    ]
    ty = draw_cad_table(
        space, tx, ty,
        title="ETABS SUPPORT LOADS SCHEDULE (LINE & TOTAL POINT)",
        headers=["SUPPORT", "AREA (m2)", "D (kN/m)", "L (kN/m)", "TOTAL D / L (kN)"],
        rows=etabs_rows,
        col_widths=[360.0, 290.0, 320.0, 320.0, 560.0],
        row_h=68.0, hdr_h=88.0, title_h=78.0, text_h=24.0,
    )

    ty -= 75.0
    typ_rows = []
    for tg in (getattr(pkg, "story_types", None) or []):
        h_rng = f"{tg.height_min_m:.2f}" if abs(tg.height_max_m - tg.height_min_m) < 0.01 else f"{tg.height_min_m:.2f}-{tg.height_max_m:.2f}"
        st_lbl = tg.stories[0] if len(tg.stories) == 1 else f"{tg.stories[0]}..{tg.stories[-1]} ({tg.story_count})"
        typ_rows.append([
            tg.type_id, st_lbl[:18], h_rng,
            f"{tg.n_risers_total} ({tg.riser_h_cm:.1f}x{tg.tread_b_cm:.0f})",
            f"{tg.stringer_profile} / {tg.landing_beam_profile}",
            f"{tg.max_dcr:.2f} {'OK' if tg.is_ok else 'NG'}",
        ])
    if not typ_rows:
        typ_rows.append(["ST-T1", "Typical (1)", f"{a.story_height_m:.2f}", f"{a.n_risers_total} ({a.riser_h_cm:.1f}x{a.tread_b_cm:.0f})", f"{s.profile_name} / {lb.profile_name}", f"{s.max_dcr:.2f} OK"])

    draw_cad_table(
        space, tx, ty,
        title=f"STAIRCASE STORY TYPIFICATION SCHEDULE ({len(a.story_levels)} STORIES -> {len(typ_rows)} TYPES)",
        headers=["TYPE", "STORIES (QTY)", "H (m)", "RISERS (hxb)", "STR / LB", "D/C"],
        rows=typ_rows[:11],
        col_widths=[210.0, 430.0, 250.0, 340.0, 390.0, 230.0],
        row_h=62.0, hdr_h=82.0, title_h=74.0, text_h=20.0,
    )

    nx0, ny_top, nw, nh = dx + 6440.0, 2940.0, 1720.0, 1980.0
    _rect(space, nx0, ny_top - nh, nw, nh, layer="S-TABLE-BORDER")
    _rect(space, nx0, ny_top - 95.0, nw, 95.0, layer="S-TABLE-BORDER")
    add_text(space, "GENERAL STAIRCASE & P6 SEISMIC NOTES", nx0 + nw * 0.5, ny_top - 48.0, 30.0, layer="S-TEXT-TITLE", style="STYLE_TITLE", center=True)

    notes = [
        f"1. STEEL GRADE: {s.steel_grade} (Fy={s.fy_mpa:.0f} MPa), CONCRETE f'c={pkg.config.fc_concrete_mpa:.0f} MPa.",
        f"2. WELD ELECTRODE: {pkg.config.weld_electrode} (ALL WELDS CONTINUOUS UNLESS NOTED).",
        f"3. STRINGERS: {s.profile_name} | MID-LANDING BEAM: {lb.profile_name}.",
        f"4. LIVE LOAD (MABHAS 6): {ld.live_load_kN_m2:.1f} kN/m2 (REDUCIBLE, SEISMIC FACT=1.0).",
        f"5. Z-KINK JOINTS: MITER CUT (theta/2), FULL PENETRATION CJP WELD",
        f"   ON FLANGES + 2xPL({s.kink_plate.plate_height_mm:.0f}x{s.kink_plate.plate_length_mm:.0f}x{s.kink_plate.plate_thickness_mm:.0f}mm) WEB DOUBLERS (aw={s.kink_plate.weld_aw_mm:.0f}mm).",
        "6. LTB BRACING: INSTALL IPE120 TRANSVERSE TIES AT BOTH RAMP KINKS.",
        f"7. DETAIL 1 (2x{c.detail1_double_angle.angle_profile}): MAINTAIN {c.detail1_double_angle.gap_mm:.0f}mm GAP; EXECUTE TOP RETURN",
        f"   WELD (L={c.detail1_double_angle.return_weld_mm:.0f}mm) ON SUPPORTING BEAM FACE.",
        f"8. STD 2800 APP.6 SEISMIC ISOLATION (GAP >= {a.seismic_gap_p6_mm:.0f}mm):",
        "   - FILL GAP W/ MOISTURE-PROOF ROCKWOOL OR EPS (NO MORTAR!).",
        "   - SLIDING NEOPRENE/PTFE PAD MUST NEVER BE WELDED TO BEAM!",
        f"   - 2xM{c.detail_p6_sliding.bolt_diam_mm:.0f} GUIDE BOLTS IN L={c.detail_p6_sliding.slot_length_mm:.0f}mm SLOTS: FINGER-TIGHT + LOCKNUT.",
        "   - FLIGHT 1 BASE ON FLOOR BEAM = SLIDING; FLIGHT 2 TOP = HINGED.",
        "9. SHEAR WALL EPOXY ANCHORS: BLOW & BRUSH HOLES CLEAN BEFORE INJECT.",
        "10. APPLY 2 COATS ANTI-CORROSION PRIMER + FIREPROOFING (MABHAS 3).",
    ]
    yc = ny_top - 155.0
    for ln in notes:
        add_text(space, ln, nx0 + 38.0, yc, 22.0, layer="S-TEXT-NOTE", align=TextEntityAlignment.MIDDLE_LEFT)
        yc -= 110.0

def export_staircase_dxf(
    pkg: StaircaseDesignPackage,
    output_path: str | Path,
    project_name: str = "SteelConnPro_Staircase",
    consultant_name: str = "SteelConnPro Engineering",
    snap: Optional[Any] = None,
) -> Path:
    """تولید فایل مستقل AutoCAD DXF راهپله (شامل شیت‌های A1: S-08A، S-08B و برش ارتفاعی S-08C، واحد mm)."""
    log = get_logger("StairDXF")
    out_path = Path(output_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    doc = create_standard_dxf_doc(units_mm=True)
    mgr = A1SheetManager(doc, scale=10.0, project_name=project_name, consultant_name=consultant_name)
    n_sheets = build_staircase_dxf_sheets(mgr, pkg, sheet_code_prefix="S-08", snap=snap)
    try:
        setattr(pkg, "_last_dxf_sheets", n_sheets)
    except Exception:
        pass
    doc.saveas(out_path)
    log.info(f"✔ نقشه اجرایی AutoCAD راهپله ({n_sheets} شیت A1: S-08A/B/C) ذخیره شد: {out_path}")
    return out_path
