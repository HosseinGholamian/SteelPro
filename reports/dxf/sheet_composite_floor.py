# -*- coding: utf-8 -*-
"""
reports/dxf/sheet_composite_floor.py
تولید ۲ شیت اجرایی استاندارد A1 اتوکد (مقیاس ۱:۱۰، واحد mm — سبک نقشه‌های اجرایی برج زاگرس، بدون کوچک‌ترین همپوشانی متن):
  • شیت S-09A (پروفیل عرشه، تیپ‌های چیدمان برشگیر، دیتیل تیر میانی/کناری و ناحیه حفاظت‌شده):
      ۱) پروفیل دقیق ورق عرشه S.A.P.75-305-915 با شیار سخت‌کننده، اندازه‌گذاری 120/185/305/915/70 و دایره زوم وصله اورلپ ۵۰mm
      ۲) تیپ‌های چیدمان برشگیر (TYPE-1, TYPE-2 — خودکار از نتایج پروژه) با شکست تیر، مش Ø8@15cm TOP و اندازه‌های پله‌ای غیرمتداخل 60/70/130
      ۳) نحوه استقرار سقف روی تیر میانی در حالت موازی (هم‌تراز و با اختلاف ارتفاع)
      ۴) نحوه استقرار سقف روی تیر کناری در حالت عمود (کنسول Max 30cm، میلگرد تقویتی Ø12@15cm L=1000 و زوم نبشی لبه L130×150)
      ۵) نمای طولی چیدمان برشگیرها با هاشور ناحیه حفاظت‌شده (بند ۱۰-۳-۲-۱۷) و دو تراز اندازه جداگانه (صفر تداخل!) + دایره زوم گل‌میخ Ø19×115
  • شیت S-09B (ایزومتریک ۳بعدی Cutaway، دیتیل CFT هیدرواستاتیک و جداول Schedule):
      ۱) ایزومتریک ۳بعدی Cutaway عرشه فولادی + ۲ تیرچه + مش دوطرفه + گل‌میخ/ناودانی (با موتور iso_engine.py)
      ۲) برش عرضی ستون CFT + دیافراگم داخلی سوراخ‌دار (بند ۱۰-۳-۵-۷-۴) + فلش‌های فشار هیدرواستاتیک (۱۰-۲-۸-۱۰-۱۰)
      ۳) جدول Schedule جامع تیرهای مختلط (به تفکیک مقطع با تعداد قبول/رد و عامل حاکم) + جدول CFT + یادداشت‌های اجرایی
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Dict, List, Tuple

from core.logger import debug_step, get_logger
from reports.dxf.cad_standards import (
    A1SheetManager,
    add_detail_title,
    add_fillet_weld_symbol,
    add_leader_callout,
    add_linear_dim,
    add_rect_hatch,
    add_text,
    create_standard_dxf_doc,
    draw_cad_table,
)
from reports.dxf.iso_engine import draw_iso_box, iso_pt


def _rect(space, x: float, y: float, w: float, h: float, layer: str = "S-STEEL-MAIN", color: Optional[int] = None) -> None:
    attr: Dict[str, Any] = {"layer": layer}
    if color is not None:
        attr["color"] = int(color)
    space.add_lwpolyline([(x, y), (x + w, y), (x + w, y + h), (x, y + h)], close=True, dxfattribs=attr)


def _break_line_v(space, x: float, y0: float, y1: float, layer: str = "S-STEEL-MAIN") -> None:
    ym = 0.5 * (y0 + y1)
    pts = [(x, y0), (x, ym - 45.0), (x - 32.0, ym - 15.0), (x + 32.0, ym + 15.0), (x, ym + 45.0), (x, y1)]
    space.add_lwpolyline(pts, close=False, dxfattribs={"layer": layer})


def _draw_sap75_corrugated_polyline(
    space,
    x0: float,
    y_bot: float,
    n_ribs: int,
    pitch: float,
    hr: float,
    layer: str = "S-PLATE",
    with_indent: bool = True,
) -> float:
    """ترسیم هندسه دقیق ورق عرشه S.A.P.75-305 با شیار سخت‌کننده وسط تاج کنگره."""
    pts: List[Tuple[float, float]] = [(x0, y_bot)]
    for i in range(n_ribs):
        rx = x0 + i * pitch
        if i == 0:
            pts.append((rx + 0.16 * pitch, y_bot))
        else:
            pts.append((rx + 0.16 * pitch, y_bot))
        pts.append((rx + 0.28 * pitch, y_bot + hr))
        if with_indent:
            pts.append((rx + 0.44 * pitch, y_bot + hr))
            pts.append((rx + 0.47 * pitch, y_bot + hr - 0.14 * hr))
            pts.append((rx + 0.53 * pitch, y_bot + hr - 0.14 * hr))
            pts.append((rx + 0.56 * pitch, y_bot + hr))
        pts.append((rx + 0.72 * pitch, y_bot + hr))
        pts.append((rx + 0.84 * pitch, y_bot))
        pts.append((rx + pitch, y_bot))
    space.add_lwpolyline(pts, close=False, dxfattribs={"layer": layer})
    return x0 + n_ribs * pitch


def _draw_sap75_profile_detail(space, x0: float, y0: float, cp: Any) -> None:
    """دیتیل ۱ (بالا چپ S-09A): پروفیل دقیق ورق عرشه S.A.P.75-305-915 + دایره زوم وصله اورلپ."""
    hr = max(45.0, float(cp.deck_hr_mm or 70.0))
    pitch = max(200.0, float(cp.deck_pitch_mm or 305.0))
    wr = max(50.0, float(cp.deck_wr_mm or 120.0))
    sc = 2.0
    p_s = pitch * sc
    h_s = hr * sc

    x_end = _draw_sap75_corrugated_polyline(space, x0, y0, 3, p_s, h_s, layer="S-PLATE", with_indent=True)
    # لبه‌های درگیرشونده چپ و راست ورق
    space.add_lwpolyline([(x0 - 38.0, y0 + 42.0), (x0 - 38.0, y0), (x0, y0)], close=False, dxfattribs={"layer": "S-PLATE"})
    space.add_lwpolyline([(x_end, y0), (x_end + 38.0, y0), (x_end + 38.0, y0 + 52.0), (x_end + 18.0, y0 + 52.0)], close=False, dxfattribs={"layer": "S-PLATE"})

    # اندازه‌های تمیز بدون هیچ همپوشانی در ترازهای مختلف!
    add_linear_dim(space, (x0 + 0.28 * p_s, y0 + h_s), (x0 + 0.72 * p_s, y0 + h_s), distance=110.0, angle=0.0, dimstyle="DIM_1_10", override_text=f"{wr:.0f}")
    add_linear_dim(space, (x0 + p_s + 0.84 * p_s, y0), (x0 + 2 * p_s + 0.16 * p_s, y0), distance=-100.0, angle=0.0, dimstyle="DIM_1_10", override_text=f"{pitch - wr:.0f}")
    add_linear_dim(space, (x0 + 0.5 * p_s, y0), (x0 + 1.5 * p_s, y0), distance=-220.0, angle=0.0, dimstyle="DIM_1_10", override_text=f"{pitch:.0f}")
    add_linear_dim(space, (x0, y0), (x_end, y0), distance=-340.0, angle=0.0, dimstyle="DIM_1_10", override_text=f"{3*pitch:.0f}")
    add_linear_dim(space, (x_end + 45.0, y0), (x_end + 45.0, y0 + h_s), distance=130.0, angle=90.0, dimstyle="DIM_1_10", override_text=f"{hr:.0f}")

    # دایره زوم قفل جانبی ورق‌ها (Interlock Detail)
    zx, zy = x_end + 520.0, y0 + 110.0
    space.add_circle((zx, zy), radius=190.0, dxfattribs={"layer": "S-WELD-DIM"})
    space.add_line((x_end + 30.0, y0 + 30.0), (zx - 175.0, zy - 75.0), dxfattribs={"layer": "S-WELD-DIM"})
    space.add_lwpolyline([(zx - 120.0, zy - 40.0), (zx - 18.0, zy - 40.0), (zx - 18.0, zy + 75.0), (zx + 18.0, zy + 75.0), (zx + 18.0, zy - 40.0), (zx + 120.0, zy - 40.0)], close=False, dxfattribs={"layer": "S-PLATE"})
    add_text(space, "SIDE LAP INTERLOCK (MIN 50mm OVERLAP ON BEAM)", zx, zy - 240.0, 22.0, layer="S-TEXT-NOTE", center=True)

    add_detail_title(
        space, f"S.A.P.75-{pitch:.0f}-{3*pitch:.0f} STEEL DECK PROFILE (THK >= 0.8mm)",
        "N.T.S.", 0.5 * (x0 + x_end), y0 - 470.0, 1850.0, title_h=30.0,
    )


def _draw_stud_arrangement_type(
    space,
    x0: float,
    y_tos: float,
    type_title: str,
    sections_label: str,
    cp: Any,
    studs_per_rib: int = 1,
    spacing_mm: float = 305.0,
) -> None:
    """دیتیل ۲ (بالا راست S-09A): تیپ چیدمان گل‌میخ سبک زاگرس (TYPE-1 / TYPE-2) با اندازه‌های پله‌ای غیرمتداخل."""
    has_deck = (str(cp.slab_system).upper() == "COMPOSITE_DECK")
    t_top = max(55.0, float(cp.slab_top_mm or 60.0))
    hr = float(cp.deck_hr_mm or 70.0) if has_deck else 0.0
    t_tot = t_top + hr
    pitch = max(200.0, float(cp.deck_pitch_mm or 305.0))
    sc = 1.65
    p_s = pitch * sc
    h_s = hr * sc
    tt_s = t_top * sc
    tot_s = t_tot * sc
    n_ribs = 6
    span_w = n_ribs * p_s
    d_beam = 310.0

    # ۱) تیر فولادی با خطوط شکست چپ و راست
    _rect(space, x0 - 90.0, y_tos - d_beam, span_w + 180.0, d_beam, "S-STEEL-MAIN")
    space.add_line((x0 - 90.0, y_tos - 22.0), (x0 + span_w + 90.0, y_tos - 22.0), dxfattribs={"layer": "S-STEEL-MAIN"})
    space.add_line((x0 - 90.0, y_tos - d_beam + 22.0), (x0 + span_w + 90.0, y_tos - d_beam + 22.0), dxfattribs={"layer": "S-STEEL-MAIN"})
    _break_line_v(space, x0 - 90.0, y_tos - d_beam - 45.0, y_tos + 45.0)
    _break_line_v(space, x0 + span_w + 90.0, y_tos - d_beam - 45.0, y_tos + 45.0)

    # ۲) ورق عرشه + دال بتنی + مش Ø8@15cm TOP
    if has_deck:
        _draw_sap75_corrugated_polyline(space, x0, y_tos, n_ribs, p_s, h_s, layer="S-PLATE", with_indent=True)
    else:
        space.add_line((x0, y_tos), (x0 + span_w, y_tos), dxfattribs={"layer": "S-PLATE"})
    y_top = y_tos + tot_s
    space.add_line((x0, y_top), (x0 + span_w, y_top), dxfattribs={"layer": "S-STEEL-MAIN"})
    space.add_line((x0, y_tos), (x0, y_top), dxfattribs={"layer": "S-WELD-DIM"})
    space.add_line((x0 + span_w, y_tos), (x0 + span_w, y_top), dxfattribs={"layer": "S-WELD-DIM"})
    add_rect_hatch(space, x0, y_tos + h_s, span_w, tt_s, pattern="AR-CONC", scale=3.2, layer="S-HATCH-CONC", color=8)

    # مش آرماتور حرارتی در پوشش 20mm
    cov_s = 20.0 * sc
    y_mesh = y_top - cov_s
    space.add_line((x0 + 20.0, y_mesh), (x0 + span_w - 20.0, y_mesh), dxfattribs={"layer": "S-BOLT"})
    mx = x0 + 80.0
    while mx < x0 + span_w - 40.0:
        space.add_circle((mx, y_mesh - 9.0), radius=6.0, dxfattribs={"layer": "S-BOLT"})
        mx += 160.0

    # ۳) ترسیم برشگیرها (گل‌میخ تکی یا جفتی یا ناودانی) داخل شیارهای عرشه
    is_chan = (str(cp.connector_type).upper() == "CHANNEL")
    d_st = float(cp.stud_diam_mm or 19.0) * sc
    h_st = min(tot_s - 15.0 * sc, float(cp.stud_height_mm or 115.0) * sc)
    for i in range(n_ribs):
        cx = x0 + i * p_s + 0.08 * p_s
        if cx < x0 + 35.0:
            cx = x0 + i * p_s + 0.92 * p_s
        if is_chan:
            _rect(space, cx - 22.0, y_tos, 44.0, min(tot_s - 20.0 * sc, 95.0 * sc), "S-BOLT")
        else:
            # TYPE-2 شبیه زاگرس: یکی در میان دوتایی و یکی تکی (یا دو عدد در هر کنگره)
            cnt_here = 2 if (studs_per_rib >= 2 and i % 2 == 0) else 1
            offs = (-18.0, 18.0) if cnt_here == 2 else (0.0,)
            for ox in offs:
                _rect(space, cx + ox - d_st / 2.0, y_tos, d_st, max(32.0, h_st - 10.0 * sc), "S-BOLT")
                _rect(space, cx + ox - 0.85 * d_st, y_tos + max(32.0, h_st - 10.0 * sc), 1.7 * d_st, 10.0 * sc, "S-BOLT")

    # ۴) برچسب‌ها و اندازه‌گذاری پله‌ای تمیز سمت راست (صفر همپوشانی!)
    stud_txt = (f"CHANNEL {cp.channel_profile} @{spacing_mm:.0f}mm" if is_chan
                else (f"2x STUD D{cp.stud_diam_mm:.0f} @{spacing_mm:.0f}mm" if studs_per_rib >= 2 else f"STUD D{cp.stud_diam_mm:.0f} @{spacing_mm:.0f}mm"))
    add_leader_callout(space, (x0 + 1.0 * p_s, y_tos + h_st), (x0 + 1.3 * p_s, y_top + 190.0), 540.0, stud_txt, text_h=22.0)
    add_leader_callout(space, (x0 + 3.6 * p_s, y_mesh), (x0 + 4.1 * p_s, y_top + 190.0), 540.0, "MESH D8@150mm TOP (COV=20mm)", text_h=22.0)

    # تراز اول سمت راست (نزدیک‌تر): ضخامت رویه و ارتفاع کنگره جدا از هم؛ تراز دوم (دورتر): ضخامت کل
    if has_deck:
        add_linear_dim(space, (x0 + span_w, y_tos + h_s), (x0 + span_w, y_top), distance=130.0, angle=90.0, dimstyle="DIM_1_10", override_text=f"{t_top:.0f}")
        add_linear_dim(space, (x0 + span_w, y_tos), (x0 + span_w, y_tos + h_s), distance=130.0, angle=90.0, dimstyle="DIM_1_10", override_text=f"{hr:.0f}")
        add_linear_dim(space, (x0 + span_w, y_tos), (x0 + span_w, y_top), distance=290.0, angle=90.0, dimstyle="DIM_1_10", override_text=f"{t_tot:.0f}")
    else:
        add_linear_dim(space, (x0 + span_w, y_tos), (x0 + span_w, y_top), distance=160.0, angle=90.0, dimstyle="DIM_1_10", override_text=f"t={t_tot:.0f}")

    add_detail_title(
        space, f"{type_title}  ({sections_label})",
        "N.T.S.", x0 + span_w * 0.5, y_tos - d_beam - 120.0, 1500.0, title_h=30.0,
    )


def _draw_interior_and_edge_support_details(space, x_left: float, x_right: float, y_tos: float, cp: Any) -> None:
    """دیتیل ۳ و ۴ (ردیف میانی S-09A): استقرار سقف روی تیر میانی (موازی) و تیر کناری (عمود با کنسول Max 300mm)."""
    has_deck = (str(cp.slab_system).upper() == "COMPOSITE_DECK")
    t_top = max(55.0, float(cp.slab_top_mm or 60.0))
    hr = float(cp.deck_hr_mm or 70.0) if has_deck else 0.0
    t_tot = t_top + hr
    sc = 1.60
    h_s, tt_s, tot_s = hr * sc, t_top * sc, t_tot * sc
    p_s = 305.0 * sc

    # --- دیتیل ۳: استقرار روی تیر میانی در حالت موازی (سبک image_e294de.png) ---
    w_mid = 5 * p_s
    xc_m = x_left + w_mid * 0.5
    # مقطع تیر اصلی I وسط + دو تیرچه چپ/راست با اختلاف عمق
    _rect(space, xc_m - 120.0, y_tos - 22.0, 240.0, 22.0, "S-STEEL-COL")
    _rect(space, xc_m - 14.0, y_tos - 380.0, 28.0, 358.0, "S-STEEL-COL")
    _rect(space, xc_m - 120.0, y_tos - 402.0, 240.0, 22.0, "S-STEEL-COL")
    _rect(space, x_left, y_tos - 290.0, w_mid * 0.5 - 120.0, 290.0, "S-STEEL-MAIN")
    _rect(space, xc_m + 120.0, y_tos - 220.0, w_mid * 0.5 - 120.0, 220.0, "S-STEEL-MAIN")
    if has_deck:
        _draw_sap75_corrugated_polyline(space, x_left, y_tos, 5, p_s, h_s, layer="S-PLATE", with_indent=False)
    y_top = y_tos + tot_s
    space.add_line((x_left, y_top), (x_left + w_mid, y_top), dxfattribs={"layer": "S-STEEL-MAIN"})
    add_rect_hatch(space, x_left, y_tos + h_s, w_mid, tt_s, pattern="AR-CONC", scale=3.2, layer="S-HATCH-CONC", color=8)
    space.add_line((x_left + 15.0, y_top - 32.0), (x_left + w_mid - 15.0, y_top - 32.0), dxfattribs={"layer": "S-BOLT"})
    # گل‌میخ مرکزی روی تیر میانی + کنگره‌های طرفین
    for gx in (x_left + 0.5 * p_s, x_left + 1.5 * p_s, xc_m, x_left + 3.5 * p_s, x_left + 4.5 * p_s):
        _rect(space, gx - 11.0, y_tos, 22.0, tot_s - 28.0, "S-BOLT")
        _rect(space, gx - 20.0, y_tos + tot_s - 28.0, 40.0, 12.0, "S-BOLT")
    add_linear_dim(space, (x_left + 3.5 * p_s, y_top), (x_left + 4.5 * p_s, y_top), distance=120.0, angle=0.0, dimstyle="DIM_1_10", override_text="305")
    add_leader_callout(space, (x_left + 1.2 * p_s, y_top - 32.0), (x_left + 0.8 * p_s, y_top + 170.0), 480.0, "D8@150mm TOP MESH", text_h=22.0)
    add_detail_title(space, "INTERIOR BEAM SUPPORT (PARALLEL DECK — FLUSH / STEPPED)", "N.T.S.", xc_m, y_tos - 500.0, 1850.0, title_h=28.0)

    # --- دیتیل ۴: استقرار روی تیر کناری در حالت عمود + کنسول Max 300mm + نبشی لبه L130x150 ---
    w_edge = 1750.0
    xb1 = x_right + 320.0
    xb2 = x_right + w_edge - 160.0
    for bx in (xb1, xb2):
        _rect(space, bx - 90.0, y_tos - 22.0, 180.0, 22.0, "S-STEEL-COL")
        _rect(space, bx - 12.0, y_tos - 330.0, 24.0, 308.0, "S-STEEL-COL")
        _rect(space, bx - 90.0, y_tos - 352.0, 180.0, 22.0, "S-STEEL-COL")
    _rect(space, x_right, y_tos, w_edge, tot_s, "S-PLATE")
    add_rect_hatch(space, x_right, y_tos, w_edge, tot_s, pattern="AR-CONC", scale=3.2, layer="S-HATCH-CONC", color=8)
    # نبشی فلاشینگ لبه در دو طرف + میلگرد تقویتی منفی Ø12@150 L=1000
    space.add_lwpolyline([(x_right, y_top), (x_right, y_tos), (x_right + 120.0, y_tos)], close=False, dxfattribs={"layer": "S-WELD-DIM"})
    space.add_line((x_right + 25.0, y_top - 30.0), (x_right + 920.0, y_top - 30.0), dxfattribs={"layer": "S-WELD-DIM"})
    for bx in (xb1, xb2):
        _rect(space, bx - 11.0, y_tos, 22.0, tot_s - 28.0, "S-BOLT")
        _rect(space, bx - 20.0, y_tos + tot_s - 28.0, 40.0, 12.0, "S-BOLT")
    add_linear_dim(space, (x_right, y_tos), (xb1, y_tos), distance=-140.0, angle=0.0, dimstyle="DIM_1_10", override_text="MAX 300mm")
    add_leader_callout(space, (x_right + 260.0, y_top - 30.0), (x_right + 140.0, y_top + 170.0), 580.0, "D12@150mm ADD. L=1000mm TOP", text_h=22.0)
    add_leader_callout(space, (x_right + 950.0, y_top - 30.0), (x_right + 1120.0, y_top + 170.0), 460.0, "D8@150mm TOP MESH", text_h=22.0)

    # دایره زوم نبشی لبه (Pour-Stop Flashing Angle)
    ex, ey = x_right + w_edge + 360.0, y_tos + 80.0
    space.add_circle((ex, ey), radius=185.0, dxfattribs={"layer": "S-WELD-DIM"})
    space.add_line((x_right + w_edge, y_tos + 40.0), (ex - 180.0, ey - 20.0), dxfattribs={"layer": "S-WELD-DIM"})
    space.add_lwpolyline([(ex - 85.0, ey - 75.0), (ex + 75.0, ey - 75.0), (ex + 75.0, ey + 95.0)], close=False, dxfattribs={"layer": "S-PLATE"})
    add_text(space, f"POUR-STOP L{t_tot:.0f}x150x2", ex, ey - 235.0, 22.0, layer="S-TEXT-NOTE", center=True)
    add_detail_title(space, "EDGE / CANTILEVER BEAM SUPPORT (PERPENDICULAR DECK)", "N.T.S.", x_right + w_edge * 0.5, y_tos - 500.0, 1850.0, title_h=28.0)


def _draw_longitudinal_pz_and_stud_zoom(space, x0: float, y_tos: float, cp: Any) -> None:
    """دیتیل ۵ و ۶ (پایین S-09A): نمای طولی ناحیه حفاظت‌شده با ۲ تراز اندازه غیرمتداخل + دایره زوم گل‌میخ."""
    col_w = 240.0
    l_span = 2900.0
    d_b = 340.0
    tf_b = 22.0
    pz_len = 520.0
    slab_h = 190.0

    # ستون‌ها و تیر و دال
    _rect(space, x0, y_tos - d_b - 220.0, col_w, d_b + slab_h + 380.0, "S-STEEL-COL")
    _rect(space, x0 + col_w + l_span, y_tos - d_b - 220.0, col_w, d_b + slab_h + 380.0, "S-STEEL-COL")
    bx0 = x0 + col_w
    _rect(space, bx0, y_tos - d_b, l_span, d_b, "S-STEEL-MAIN")
    space.add_line((bx0, y_tos - tf_b), (bx0 + l_span, y_tos - tf_b), dxfattribs={"layer": "S-STEEL-MAIN"})
    space.add_line((bx0, y_tos - d_b + tf_b), (bx0 + l_span, y_tos - d_b + tf_b), dxfattribs={"layer": "S-STEEL-MAIN"})
    _rect(space, bx0, y_tos, l_span, slab_h, "S-PLATE")
    add_rect_hatch(space, bx0, y_tos + 75.0, l_span, slab_h - 75.0, pattern="AR-CONC", scale=3.5, layer="S-HATCH-CONC", color=8)

    # ناحیه حفاظت‌شده دو انتها + درز ۲۵mm جداسازی دال از ستون (بند ۱۰-۳-۷-۱-پ)
    for x_pz in (bx0, bx0 + l_span - pz_len):
        add_rect_hatch(space, x_pz, y_tos - d_b, pz_len, d_b, pattern="ANSI31", scale=9.0, layer="S-WELD-DIM", color=1)
        x_lim = x_pz + (pz_len if x_pz == bx0 else 0.0)
        space.add_line((x_lim, y_tos - d_b - 55.0), (x_lim, y_tos + slab_h + 210.0), dxfattribs={"layer": "S-CENTER"})

    # برشگیرها فقط در محدوده میانی
    x_s = bx0 + pz_len + 120.0
    x_e = bx0 + l_span - pz_len - 120.0
    n_vis = 8
    step_v = (x_e - x_s) / max(1, n_vis - 1)
    for k in range(n_vis):
        sx = x_s + k * step_v
        if str(cp.connector_type).upper() == "CHANNEL":
            _rect(space, sx - 24.0, y_tos, 48.0, 125.0, "S-BOLT")
        else:
            _rect(space, sx - 11.0, y_tos, 22.0, 125.0, "S-BOLT")
            _rect(space, sx - 19.0, y_tos + 125.0, 38.0, 14.0, "S-BOLT")

    # ۲ تراز کاملاً مجزا برای اندازه‌ها => صفر تداخل!
    add_linear_dim(space, (bx0, y_tos + slab_h), (bx0 + pz_len, y_tos + slab_h), distance=120.0, angle=0.0, dimstyle="DIM_1_10", override_text="PROTECTED ZONE")
    add_linear_dim(space, (x_s + 2 * step_v, y_tos + slab_h), (x_s + 3 * step_v, y_tos + slab_h), distance=120.0, angle=0.0, dimstyle="DIM_1_10", override_text="@ s (SCHEDULE)")
    add_linear_dim(space, (bx0 + l_span - pz_len, y_tos + slab_h), (bx0 + l_span, y_tos + slab_h), distance=120.0, angle=0.0, dimstyle="DIM_1_10", override_text="PROTECTED ZONE")
    add_leader_callout(
        space, (bx0 + 0.5 * pz_len, y_tos - 0.35 * d_b), (bx0 + 380.0, y_tos - d_b - 150.0), 1150.0,
        "NO SHEAR STUDS IN PROTECTED ZONE (10-3-2-17) | 25mm SLAB ISOLATION GAP AT COLUMN (10-3-7-1)", text_h=22.0,
    )
    add_detail_title(space, "LONGITUDINAL SHEAR CONNECTOR LAYOUT & PROTECTED ZONE", "N.T.S.", bx0 + l_span * 0.5, y_tos - d_b - 280.0, 2100.0, title_h=30.0)

    # --- دیتیل ۶: دایره زوم گل‌میخ کلاهک‌دار (سبک image_e294fd.png) یا ناودانی ---
    zx = x0 + 2 * col_w + l_span + 1050.0
    zy = y_tos - 60.0
    space.add_circle((zx, zy), radius=420.0, dxfattribs={"layer": "S-WELD-DIM"})
    if str(cp.connector_type).upper() == "CHANNEL":
        _rect(space, zx - 110.0, zy - 190.0, 220.0, 380.0, "S-BOLT")
        add_fillet_weld_symbol(space, (zx - 110.0, zy - 190.0), dir_x=-1.0, dir_y=1.0, aw_mm=6.0, scale=1.0)
        add_text(space, f"{cp.channel_profile} L={cp.channel_length_mm:.0f}mm", zx, zy - 470.0, 26.0, layer="S-TEXT-TITLE", center=True)
    else:
        ds = float(cp.stud_diam_mm or 19.0)
        hs = float(cp.stud_height_mm or 115.0)
        dh = round(ds * 1.67, 1)
        th_hd = 9.5
        sc_z = 4.2
        _rect(space, zx - 0.5 * ds * sc_z, zy - 0.5 * hs * sc_z, ds * sc_z, (hs - th_hd) * sc_z, "S-BOLT")
        _rect(space, zx - 0.5 * dh * sc_z, zy + (0.5 * hs - th_hd) * sc_z, dh * sc_z, th_hd * sc_z, "S-BOLT")
        add_linear_dim(space, (zx - 0.5 * ds * sc_z, zy - 0.5 * hs * sc_z), (zx + 0.5 * ds * sc_z, zy - 0.5 * hs * sc_z), distance=-90.0, angle=0.0, dimstyle="DIM_1_10", override_text=f"D{ds:.0f}mm")
        add_linear_dim(space, (zx - 0.5 * dh * sc_z, zy + 0.5 * hs * sc_z), (zx + 0.5 * dh * sc_z, zy + 0.5 * hs * sc_z), distance=90.0, angle=0.0, dimstyle="DIM_1_10", override_text=f"{dh:.1f}mm")
        add_linear_dim(space, (zx - 0.5 * dh * sc_z, zy - 0.5 * hs * sc_z), (zx - 0.5 * dh * sc_z, zy + 0.5 * hs * sc_z), distance=-115.0, angle=90.0, dimstyle="DIM_1_10", override_text=f"{hs:.0f}mm")
        add_linear_dim(space, (zx + 0.5 * dh * sc_z, zy + (0.5 * hs - th_hd) * sc_z), (zx + 0.5 * dh * sc_z, zy + 0.5 * hs * sc_z), distance=95.0, angle=90.0, dimstyle="DIM_1_10", override_text=f"{th_hd:.1f}")
        add_text(space, f"HEADED SHEAR STUD DETAIL (Fu={cp.stud_fu_mpa:.0f} MPa)", zx, zy - 470.0, 26.0, layer="S-TEXT-TITLE", center=True)


def _draw_iso_composite_cutaway(space, ox: float, oy: float, cp: Any) -> None:
    """
    دیتیل ۱ شیت S-09B: ایزومتریک ۳بعدی Cutaway استاندارد برج زاگرس (کاملاً داخل کادر A1):
      • دو تیرچه فولادی I-Beam افقی موازی (با ترتیب صحیح آرگومان‌های draw_iso_box)
      • ورق ذوزنقه‌ای عرشه فولادی S.A.P.75-305-915 با ابعاد کنگره 12cm / 18cm و ارتفاع 7.5cm
      • گل‌میخ‌های سرپهن (Headed Studs) داخل دره کنگره‌ها روی بال فوقانی تیرچه
      • دال بتنی برش‌خورده در نیمه چپ (توصیف 6cm بتن روی کنگره) + مش حرارتی دوطرفه زرد/سبز در نیمه راست
      • دیتیل بزرگنمایی دایره‌ای گل‌میخ (Ø19×115mm، سر Ø31.7×9.5mm) دقیقاً مطابق نقشه اجرایی زاگرس!
    """
    has_deck = (str(cp.slab_system).upper() == "COMPOSITE_DECK")
    t_top = max(55.0, float(cp.slab_top_mm or 60.0))
    hr = float(cp.deck_hr_mm or 75.0) if has_deck else 0.0
    pitch = max(200.0, float(cp.deck_pitch_mm or 305.0))
    d_stud = float(cp.stud_diam_mm or 19.0)
    h_stud = float(cp.stud_height_mm or 115.0)

    # ابعاد متناسب (mm در فضای A1) طوری‌که کل ایزومتریک + برچسب‌ها 100% داخل کادر شیت بنشیند
    # محور X (مورب به بالا-راست): امتداد طول تیرچه‌ها (len_x = 1650)
    # محور Y (مورب به بالا-چپ): عرض بین دو تیرچه (bay_y = 1150)
    len_x = 1650.0
    bay_y = 1150.0
    d_b, bf_b, tf_b, tw_b = 240.0, 140.0, 16.0, 10.0

    # ۱) دو تیرچه I-Beam افقی موازی در y = 0 (تیرچه جلویی) و y = bay_y (تیرچه عقبی)
    for by in (bay_y, 0.0):
        # بال پایین، جان، بال بالا — ترتیب صحیح: draw_iso_box(space, ox, oy, x0, x1, y0, y1, z0, z1, layer)
        draw_iso_box(space, ox, oy, 0.0, len_x, by - bf_b / 2, by + bf_b / 2, -d_b, -d_b + tf_b, layer="S-STEEL-COL")
        draw_iso_box(space, ox, oy, 0.0, len_x, by - tw_b / 2, by + tw_b / 2, -d_b + tf_b, -tf_b, layer="S-STEEL-COL")
        draw_iso_box(space, ox, oy, 0.0, len_x, by - bf_b / 2, by + bf_b / 2, -tf_b, 0.0, layer="S-STEEL-COL")

    # ۲) عرشه فولادی کنگره‌دار (کنگره‌ها عمود بر تیرچه یعنی در امتداد Y، و موج کنگره‌ها در طول X!)
    n_r = 6
    ps = len_x / n_r
    y_front = -bf_b * 0.55
    y_back = bay_y + bf_b * 0.55
    y_cut = bay_y * 0.48
    if has_deck:
        for k in range(n_r):
            xk = k * ps
            # پروفیل موجی در لبه جلویی (y = y_front) و لبه عقبی (y = y_back)
            for yy_e in (y_front, y_back):
                p_wave = [
                    iso_pt(xk, yy_e, 0.0, ox, oy),
                    iso_pt(xk + 0.24 * ps, yy_e, 0.0, ox, oy),
                    iso_pt(xk + 0.36 * ps, yy_e, hr, ox, oy),
                    iso_pt(xk + 0.72 * ps, yy_e, hr, ox, oy),
                    iso_pt(xk + 0.84 * ps, yy_e, 0.0, ox, oy),
                    iso_pt(xk + ps, yy_e, 0.0, ox, oy),
                ]
                space.add_lwpolyline(p_wave, close=False, dxfattribs={"layer": "S-PLATE", "color": 2})
                # خط ضخامت زیرین کنگره جلویی برای جلوه ۳بعدی
                if yy_e == y_front:
                    p_w2 = [(px, py - 9.0) for px, py in p_wave]
                    space.add_lwpolyline(p_w2, close=False, dxfattribs={"layer": "S-PLATE", "color": 2})
            # خطوط یال‌های بالا و پایین کنگره‌ها در عرض Y (بخش برش‌خورده جلویی تا y_cut و کل تا y_back)
            for dx_r, zz in ((0.24 * ps, 0.0), (0.36 * ps, hr), (0.72 * ps, hr), (0.84 * ps, 0.0)):
                space.add_line(iso_pt(xk + dx_r, y_front, zz, ox, oy), iso_pt(xk + dx_r, y_cut, zz, ox, oy), dxfattribs={"layer": "S-PLATE", "color": 2})

    # ۳) گل‌میخ‌های سرپهن (Headed Studs) داخل دره‌های کنگره روی تیرچه جلویی (y = 0)
    z_stud_top = min(hr + t_top - 15.0, max(hr + 28.0, h_stud))
    for k in range(n_r):
        xs_c = k * ps + 0.12 * ps
        # ساقه و سر گل‌میخ
        draw_iso_box(space, ox, oy, xs_c - 8.0, xs_c + 8.0, -8.0, 8.0, 0.0, z_stud_top - 12.0, layer="S-STEEL-COL")
        draw_iso_box(space, ox, oy, xs_c - 15.0, xs_c + 15.0, -15.0, 15.0, z_stud_top - 12.0, z_stud_top, layer="S-PLATE")

    # ۴) شبکه مش حرارتی دوطرفه در بخش باز جلویی (y از y_front تا y_cut) — زرد در X و سبز در Y (مطابق زاگرس!)
    z_top = hr + t_top
    z_mesh = hr + t_top * 0.58
    for ix in range(1, 10):
        xm = ix * (len_x / 10.0)
        space.add_line(iso_pt(xm, y_front + 20.0, z_mesh, ox, oy), iso_pt(xm, y_cut, z_mesh, ox, oy), dxfattribs={"layer": "S-STIFF", "color": 2})
    for iy in range(1, 6):
        ym = y_front + iy * (y_cut - y_front) / 6.0
        space.add_line(iso_pt(25.0, ym, z_mesh + 5.0, ox, oy), iso_pt(len_x - 25.0, ym, z_mesh + 5.0, ox, oy), dxfattribs={"layer": "S-STEEL-MAIN", "color": 3})

    # ۵) دال بتنی Cutaway در نیمه عقبی (y از y_cut تا y_back) با لبه برش پله‌ای + هاشور آبی
    cut_pts_top = [
        iso_pt(0.0, y_cut, z_top, ox, oy),
        iso_pt(len_x * 0.36, y_cut - 90.0, z_top, ox, oy),
        iso_pt(len_x * 0.54, y_cut + 70.0, z_top, ox, oy),
        iso_pt(len_x * 0.78, y_cut - 45.0, z_top, ox, oy),
        iso_pt(len_x, y_cut + 40.0, z_top, ox, oy),
        iso_pt(len_x, y_back, z_top, ox, oy),
        iso_pt(0.0, y_back, z_top, ox, oy),
    ]
    space.add_lwpolyline(cut_pts_top, close=True, dxfattribs={"layer": "S-STEEL-COL", "color": 5})
    h_sl = space.add_hatch(color=5, dxfattribs={"layer": "S-HATCH"})
    h_sl.set_pattern_fill("ANSI31", scale=14.0, angle=30.0)
    h_sl.paths.add_polyline_path(cut_pts_top, is_closed=True)
    # ضخامت دال روی لبه‌های قابل مشاهده
    cut_front_bot = [
        iso_pt(0.0, y_cut, hr, ox, oy),
        iso_pt(len_x * 0.36, y_cut - 90.0, hr, ox, oy),
        iso_pt(len_x * 0.54, y_cut + 70.0, hr, ox, oy),
        iso_pt(len_x * 0.78, y_cut - 45.0, hr, ox, oy),
        iso_pt(len_x, y_cut + 40.0, hr, ox, oy),
    ]
    space.add_lwpolyline(cut_front_bot, close=False, dxfattribs={"layer": "S-STEEL-COL", "color": 5})
    for pt_t, pt_b in zip(cut_pts_top[:5], cut_front_bot):
        space.add_line(pt_t, pt_b, dxfattribs={"layer": "S-STEEL-COL", "color": 5})
    space.add_line(iso_pt(0.0, y_back, hr, ox, oy), iso_pt(0.0, y_back, z_top, ox, oy), dxfattribs={"layer": "S-STEEL-COL", "color": 5})
    space.add_line(iso_pt(0.0, y_cut, hr, ox, oy), iso_pt(0.0, y_back, hr, ox, oy), dxfattribs={"layer": "S-STEEL-COL", "color": 5})

    # ۶) برچسب‌ها و اندازه‌گذاری‌های تمیز (مطابق image_26c8de.png)
    p_j1 = iso_pt(0.0, bay_y, -d_b * 0.5, ox, oy)
    p_j2 = iso_pt(0.0, 0.0, -d_b * 0.5, ox, oy)
    space.add_line(p_j1, p_j2, dxfattribs={"layer": "S-WELD-DIM", "color": 1})
    add_text(space, "Be shown at plan", 0.5 * (p_j1[0] + p_j2[0]), 0.5 * (p_j1[1] + p_j2[1]) + 28.0, 20.0, layer="S-TEXT-NOTE", center=True, rotation=-30.0)
    add_leader_callout(space, iso_pt(len_x * 0.10, bay_y, -d_b * 0.6, ox, oy), (p_j1[0] - 80.0, p_j1[1] - 180.0), -220.0, "JOIST", text_h=22.0)
    add_leader_callout(space, iso_pt(len_x * 0.30, 0.0, -d_b * 0.6, ox, oy), (p_j2[0] + 100.0, p_j2[1] - 210.0), 220.0, "JOIST", text_h=22.0)

    p_mesh1 = iso_pt(len_x * 0.65, y_cut * 0.45, z_mesh, ox, oy)
    add_leader_callout(space, p_mesh1, (p_mesh1[0] + 80.0, p_mesh1[1] + 290.0), 460.0, "TEMP. MESH D8@150mm TOP (BOTH WAYS)", text_h=21.0, dot_head=True)

    p_stud = iso_pt(len_x * 0.78, 0.0, z_stud_top, ox, oy)
    add_leader_callout(space, p_stud, (p_stud[0] + 220.0, p_stud[1] + 95.0), 460.0, f"STUD D{d_stud:.0f}x{h_stud:.0f} @{pitch:.0f}mm", text_h=21.0)

    p_deck = iso_pt(len_x * 0.68, y_front, hr * 0.4, ox, oy)
    add_leader_callout(space, p_deck, (p_deck[0] + 250.0, p_deck[1] - 140.0), 440.0, f"S.A.P.{hr:.0f}-{pitch:.0f}-{3*pitch:.0f} DECK", text_h=21.0)

    # نمایش ضخامت دال 6cm و کنگره 7.5cm روی لبه راست
    p_thk_b = iso_pt(len_x + 40.0, y_front, 0.0, ox, oy)
    p_thk_m = iso_pt(len_x + 40.0, y_front, hr, ox, oy)
    p_thk_t = iso_pt(len_x + 40.0, y_front, z_top, ox, oy)
    space.add_line(p_thk_b, p_thk_t, dxfattribs={"layer": "S-WELD-DIM", "color": 1})
    add_text(space, f"{t_top/10:.1f}cm", p_thk_t[0] + 45.0, 0.5 * (p_thk_m[1] + p_thk_t[1]), 19.0, layer="S-TEXT-NOTE")
    add_text(space, f"{hr/10:.1f}cm", p_thk_m[0] + 45.0, 0.5 * (p_thk_b[1] + p_thk_m[1]), 19.0, layer="S-TEXT-NOTE")

    # ۷) دیتیل بزرگنمایی دایره‌ای گل‌میخ (Headed Stud Detail Bubble — دقیقاً مثل image_26c8de.png!)
    p_focus = iso_pt(len_x * 0.35, 0.0, z_stud_top * 0.5, ox, oy)
    space.add_circle(p_focus, radius=55.0, dxfattribs={"layer": "S-STEEL-COL", "color": 5})
    zx, zy = ox + 1780.0, oy - 35.0
    zr = 250.0
    space.add_circle((zx, zy), radius=zr, dxfattribs={"layer": "S-STEEL-COL", "color": 5})
    space.add_line((p_focus[0] + 48.0, p_focus[1] - 25.0), (zx - zr * 0.88, zy + zr * 0.45), dxfattribs={"layer": "S-STEEL-COL", "color": 5})

    # ترسیم گل‌میخ مقیاس‌دار داخل دایره بزرگنمایی
    st_sc = 2.6
    sh_w = d_stud * st_sc
    sh_h = h_stud * st_sc
    hd_w = (d_stud * 1.67) * st_sc
    hd_h = 9.5 * st_sc
    sy_bot = zy - sh_h * 0.50
    _rect(space, zx - sh_w / 2, sy_bot, sh_w, sh_h - hd_h, layer="S-STEEL-COL", color=5)
    _rect(space, zx - hd_w / 2, sy_bot + sh_h - hd_h, hd_w, hd_h, layer="S-PLATE", color=2)
    add_linear_dim(space, (zx - hd_w / 2, sy_bot + sh_h), (zx + hd_w / 2, sy_bot + sh_h), distance=38.0, angle=0.0, override_text=f"{d_stud*1.67:.1f}mm")
    add_linear_dim(space, (zx - sh_w / 2, sy_bot), (zx + sh_w / 2, sy_bot), distance=-42.0, angle=0.0, override_text=f"{d_stud:.0f}mm")
    add_linear_dim(space, (zx - hd_w / 2, sy_bot), (zx - hd_w / 2, sy_bot + sh_h), distance=-55.0, angle=90.0, override_text=f"{h_stud:.0f}mm")
    add_text(space, f"{9.5:.1f}", zx + hd_w / 2 + 24.0, sy_bot + sh_h - hd_h / 2, 18.0, layer="S-TEXT-NOTE")

    add_detail_title(space, "3D ISOMETRIC CUTAWAY VIEW — COMPOSITE STEEL DECK FLOOR", "N.T.S.", ox + 420.0, oy - 485.0, 2150.0, title_h=30.0)


def _draw_cft_diaphragm_and_hydro_detail(space, xc: float, yc: float, gov_cft: Any) -> None:
    """دیتیل ۲ شیت S-09B: برش عرضی ستون CFT + دیافراگم داخلی سوراخ‌دار (بند ۱۰-۳-۵-۷-۴) + فشار هیدرواستاتیک."""
    b_vis, h_vis, t_vis = 860.0, 960.0, 68.0
    _rect(space, xc - b_vis / 2.0, yc - h_vis / 2.0, b_vis, h_vis, "S-STEEL-COL")
    _rect(space, xc - b_vis / 2.0 + t_vis, yc - h_vis / 2.0 + t_vis, b_vis - 2.0 * t_vis, h_vis - 2.0 * t_vis, "S-STEEL-MAIN")
    add_rect_hatch(
        space, xc - b_vis / 2.0 + t_vis, yc - h_vis / 2.0 + t_vis,
        b_vis - 2.0 * t_vis, h_vis - 2.0 * t_vis, pattern="AR-CONC", scale=4.0, layer="S-HATCH-CONC", color=8,
    )
    # سوراخ مرکزی بتن‌ریزی دیافراگم داخلی (بند ۱۰-۳-۵-۷-۴) + ۴ سوراخ هواگیری گوشه
    r_pour = 175.0
    space.add_circle((xc, yc), radius=r_pour, dxfattribs={"layer": "S-BOLT"})
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            space.add_circle((xc + sx * (b_vis / 2.0 - t_vis - 85.0), yc + sy * (h_vis / 2.0 - t_vis - 85.0)), radius=32.0, dxfattribs={"layer": "S-BOLT"})

    # فلش‌های فشار هیدرواستاتیک بتن تر به دیواره‌ها
    for dy in (-230.0, 0.0, 230.0):
        space.add_line((xc - b_vis / 2.0 + t_vis + 140.0, yc + dy), (xc - b_vis / 2.0 + t_vis + 15.0, yc + dy), dxfattribs={"layer": "S-WELD-DIM"})
        space.add_line((xc + b_vis / 2.0 - t_vis - 140.0, yc + dy), (xc + b_vis / 2.0 - t_vis - 15.0, yc + dy), dxfattribs={"layer": "S-WELD-DIM"})

    sec_txt = gov_cft.section_name if gov_cft is not None else "CFT BOX COLUMN"
    h_max_txt = f"H_pour,max={gov_cft.max_safe_pour_height_m:.2f}m" if gov_cft is not None else "CHECK 10-2-8-10-10"
    add_leader_callout(space, (xc + r_pour * 0.7, yc + r_pour * 0.7), (xc + b_vis / 2.0 + 180.0, yc + 340.0), 680.0, "CENTRAL POURING HOLE D200mm (10-3-5-7-4)", text_h=22.0)
    add_leader_callout(space, (xc + b_vis / 2.0 - t_vis - 85.0, yc - h_vis / 2.0 + t_vis + 85.0), (xc + b_vis / 2.0 + 180.0, yc - 260.0), 680.0, f"4x AIR VENT HOLES D25 | {sec_txt} ({h_max_txt})", text_h=22.0)
    add_detail_title(space, "CFT INTERNAL PERFORATED DIAPHRAGM & HYDROSTATIC CHECK", "SEC 10-3-5-7-4 / 10-2-8-10-10", xc, yc - h_vis / 2.0 - 210.0, 1450.0, title_h=30.0)


def build_composite_floor_dxf_sheets(
    mgr: A1SheetManager,
    report: Any,
    sheet_code_prefix: str = "S-09",
) -> int:
    """ترسیم ۲ شیت کامل اجرایی A1 برای سقف مختلط (S-09A و S-09B) با استاندارد برج زاگرس."""
    if report is None:
        return 0
    cp = report.params
    beams = list(getattr(report, "beams", None) or [])
    cfts = list(getattr(report, "cft_columns", None) or [])
    if not beams and not cfts:
        return 0

    # ==========================================================================
    # شیت ۱ (S-09A): پروفیل عرشه، تیپ‌های برشگیر، تیر میانی/کناری و ناحیه حفاظت‌شده
    # ==========================================================================
    a1 = mgr.add_sheet("COMPOSITE DECK PROFILE, SHEAR STUD TYPES & FRAMING DETAILS", f"{sheet_code_prefix}A", "1:10")
    msp = mgr.msp
    x1, x2 = a1["x_min"], a1["x_max"]
    y1, y2 = a1["y_min"], a1["y_max"]

    # ۱) پروفیل عرشه S.A.P.75 (بالا چپ)
    _draw_sap75_profile_detail(msp, x1 + 260.0, y2 - 740.0, cp)

    # ۲) دو تیپ چیدمان برشگیر (بالا راست — TYPE-1 و TYPE-2 سبک زاگرس)
    # استخراج لیست مقاطع برای TYPE-1 (گام استاندارد) و TYPE-2 (سنگین‌تر / ۲ گل‌میخ)
    secs_1, secs_2 = [], []
    for r in beams:
        s_nm = str(r.beam_section)
        if r.studs_per_rib >= 2 or s_nm.upper().startswith(("J50", "J60", "J70", "J80", "PG")):
            if s_nm not in secs_2:
                secs_2.append(s_nm)
        else:
            if s_nm not in secs_1:
                secs_1.append(s_nm)
    lbl1 = ", ".join(secs_1[:5]) if secs_1 else "IPE / J35 / J40 PROFILES"
    lbl2 = ", ".join(secs_2[:5]) if secs_2 else "J50 / HEAVY GIRDERS"
    sp_typ = beams[0].spacing_mm if beams else 305.0
    _draw_stud_arrangement_type(msp, x1 + 3650.0, y2 - 640.0, "TYPE-1", lbl1, cp, studs_per_rib=1, spacing_mm=sp_typ)
    _draw_stud_arrangement_type(msp, x1 + 3650.0, y2 - 1650.0, "TYPE-2", lbl2, cp, studs_per_rib=2, spacing_mm=sp_typ)

    # ۳) تیر میانی (موازی) و تیر کناری (عمود با کنسول Max 300mm) در ردیف میانی
    _draw_interior_and_edge_support_details(msp, x1 + 220.0, x1 + 3650.0, y2 - 2850.0, cp)

    # ۴) نمای طولی ناحیه حفاظت‌شده + زوم گل‌میخ در ردیف پایین
    _draw_longitudinal_pz_and_stud_zoom(msp, x1 + 220.0, y1 + 980.0, cp)

    # ==========================================================================
    # شیت ۲ (S-09B): ایزومتریک ۳بعدی Cutaway، دیتیل CFT هیدرواستاتیک و جداول Schedule
    # ==========================================================================
    a2 = mgr.add_sheet("COMPOSITE FLOOR 3D CUTAWAY, CFT HYDROSTATIC DETAIL & SCHEDULES", f"{sheet_code_prefix}B", "1:10")
    x1, x2 = a2["x_min"], a2["x_max"]
    y1, y2 = a2["y_min"], a2["y_max"]

    _draw_iso_composite_cutaway(msp, x1 + 1450.0, y2 - 1780.0, cp)
    _draw_cft_diaphragm_and_hydro_detail(msp, x2 - 1750.0, y2 - 1250.0, cfts[0] if cfts else None)

    # جدول تیپ‌بندی‌شده کوتاه و کارگاهی سبک زاگرس (۲ تا ۴ تیپ اجرایی: TYPE-1 .. TYPE-4)
    y_tbl = y2 - 2580.0
    type_grp: Dict[Tuple[str, int, int], Dict[str, Any]] = {}
    for r in beams:
        # استانداردسازی گام اجرایی به مضرب 50mm (یا 305mm عرشه) برای حذف تیپ‌های غیرعملی کارگاهی
        sp_std = 305 if abs(r.spacing_mm - 305.0) <= 35.0 else (610 if abs(r.spacing_mm - 610.0) <= 45.0 else int(round(r.spacing_mm / 50.0) * 50))
        sp_std = max(150, sp_std)
        k = (r.connector_label, int(r.studs_per_rib or 1), sp_std)
        g = type_grp.get(k)
        if g is None:
            type_grp[k] = {"conn": r.connector_label, "n_rib": int(r.studs_per_rib or 1), "sp": sp_std, "secs": [r.beam_section], "beams": 1, "ok": int(r.is_ok), "tot_pcs": r.n_total_beam}
        else:
            g["beams"] += 1; g["ok"] += int(r.is_ok); g["tot_pcs"] += r.n_total_beam
            if r.beam_section not in g["secs"]:
                g["secs"].append(r.beam_section)

    b_rows: List[List[Any]] = []
    for ti, g in enumerate(sorted(type_grp.values(), key=lambda x: (-x["beams"], x["sp"]))[:6], start=1):
        sec_str = ", ".join(g["secs"][:5]) + (f" (+{len(g['secs'])-5})" if len(g["secs"]) > 5 else "")
        b_rows.append([
            f"TYPE-{ti}",
            sec_str,
            f"{g['n_rib']}x {g['conn']} @{g['sp']}mm",
            g["beams"],
            f"{g['tot_pcs']:,}",
            f"{100.0*g['ok']/max(1,g['beams']):.0f}% OK",
        ])
    if b_rows:
        draw_cad_table(
            msp, x1 + 80.0, y_tbl,
            "SHEAR CONNECTOR ARRANGEMENT TYPES SCHEDULE (ZAGROS TYPIFIED FORMAT — 10-2-8-10)",
            ["TYPE", "APPLICABLE BEAM SECTIONS", "ARRANGEMENT", "BEAMS", "TOT PCS", "PASS"],
            b_rows,
            [360, 1340, 820, 340, 440, 420],
            row_h=95.0, hdr_h=105.0, title_h=85.0, text_h=24.0,
        )

    x_rt = x1 + 4020.0
    if cfts:
        seen_c: Dict[str, Any] = {}
        for c in cfts:
            if c.section_name not in seen_c or max(c.dcr_hydro_stress, c.dcr_hydro_defl) > max(seen_c[c.section_name].dcr_hydro_stress, seen_c[c.section_name].dcr_hydro_defl):
                seen_c[c.section_name] = c
        c_rows = []
        for c in list(seen_c.values())[:14]:
            c_rows.append([
                c.section_name[:22], f"C{c.fc_mpa:.0f}", c.axial_class[:7],
                f"{c.phi_pn_kN:,.0f}", f"{c.sigma_max_mpa:.1f}/{c.sigma_allow_mpa:.0f}",
                f"{c.delta_max_mm:.2f}/{c.delta_allow_mm:.2f}", f"{c.max_safe_pour_height_m:.1f}m", "OK" if c.is_ok else "NG",
            ])
        draw_cad_table(
            msp, x_rt, y_tbl,
            "CFT COLUMNS CAPACITY & HYDROSTATIC POURING SCHEDULE (10-2-8-10-10)",
            ["CFT SECTION", "CONC", "CLASS", "phiPn(kN)", "SIG(MPa)", "DEL(mm)", "H_MAX", "ST"],
            c_rows,
            [920, 260, 380, 460, 480, 480, 320, 240],
            row_h=72.0, hdr_h=105.0, title_h=85.0, text_h=22.0,
        )
    else:
        notes_rows = [
            ["1", f"SLAB: {cp.slab_system} | CONCRETE f'c={cp.fc_mpa:.0f}MPa | t_top={cp.slab_top_mm:.0f}mm >= 55mm"],
            ["2", f"STEEL DECK: hr={cp.deck_hr_mm:.0f}mm <= 75mm | wr={cp.deck_wr_mm:.0f}mm >= 50mm | ANCHORAGE <= 450mm"],
            ["3", f"CONNECTORS: {cp.connector_type} | COVER >= 15mm (STUD) / 20mm (CHANNEL) | STUD HEIGHT ABOVE DECK >= 40mm"],
            ["4", "STRICTLY PROHIBITED TO WELD STUDS INSIDE PROTECTED ZONES OF SMF/IMF BEAMS (10-3-2-17)"],
            ["5", "SEPARATE STRUCTURAL CONCRETE SLAB BY 25mm FLEXIBLE GAP AROUND ALL COLUMNS (10-3-7-1-P)"],
            ["6", "CFT CONTINUITY DIAPHRAGMS MUST HAVE CENTRAL POURING HOLE & CORNER AIR-VENT HOLES (10-3-5-7-4)"],
        ]
        draw_cad_table(
            msp, x_rt, y_tbl,
            "GENERAL COMPOSITE FLOOR & CFT EXECUTION NOTES (MABHAS 10 — 1401)",
            ["NO", "SPECIFICATION & CODE REQUIREMENT"],
            notes_rows,
            [200, 3340],
            row_h=86.0, hdr_h=100.0, title_h=85.0, text_h=22.0,
        )

    return 2


def export_composite_floor_dxf(
    report: Any,
    output_path: str | Path,
    project_name: str = "SteelConnPro_Project",
    consultant_name: str = "SteelConnPro Engineering",
) -> Path:
    """تولید فایل مستقل AutoCAD DXF (دو شیت S-09A و S-09B) اعضای مختلط سقف و ستون‌های CFT."""
    log = get_logger("CompositeDXF")
    out_p = Path(output_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    with debug_step(f"تولید نقشه‌های اتوکد اعضای مختلط (S-09A/B): {out_p.name}", "CompositeDXF"):
        doc = create_standard_dxf_doc(units_mm=True)
        mgr = A1SheetManager(doc, scale=10.0, project_name=project_name, consultant_name=consultant_name)
        n = build_composite_floor_dxf_sheets(mgr, report, sheet_code_prefix="S-09")
        if n <= 0:
            raise ValueError("داده‌ای برای ترسیم شیت اعضای مختلط موجود نیست.")
        doc.saveas(out_p)
        log.info(f"✔ نقشه‌های اتوکد اعضای مختلط ({n} شیت) ذخیره شد: {out_p}")
    return out_p
