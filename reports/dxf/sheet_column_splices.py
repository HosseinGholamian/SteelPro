# -*- coding: utf-8 -*-
"""
reports/dxf/sheet_column_splices.py
تولید شیت‌های اجرایی استاندارد A1 اتوکد برای وصله ستون‌ها (شیت‌های S-11 — مقیاس ۱:۱۰ و ۱:۲):
  • ۳ تیپ کامل، متراکم و بدون فضای خالی در هر شیت A1؛ هر تیپ شامل ۴ نما بدون کوچک‌ترین هم‌پوشانی متن:
      ۱) نمای قائم درز وصله (Sc. 1:10): جداره واقعی بال/جان (tf, tw) با هاشور ANSI31، تراز کف و تیر + ارتفاع ۱۲۵۰mm،
         شیب کله‌قندی ۱:۶ با مثلث شیب، پخ ۴۵ درجه جوش CJP و ورق پشت‌بند داخلی یا ورق‌های پوششی/پرکننده و پیچ/جوش گوشه
      ۲) دیتیل بزرگنمایی محل اتصال DETAIL "A" (Sc. 1:2): برش بزرگ پخ ۴۵ درجه، ریشه ۶mm، ورق پشت‌بند و پاس‌های جوش
         یا برش بزرگ چیدمان ورق پوششی + پرکننده + جوش/پیچ
      ۳) مقطع عرضی SECTION B-B در تراز درز (Sc. 1:10): کانتور خط‌چین ستون پایین + جداره هاشورخورده ستون بالا + جوش کنج
      ۴) نمای ایزومتریک ۳بعدی (3D ISO VIEW) با جایگذاری دقیق عنوان زیر پایین‌ترین رأس (صفر برخورد)
  • شیت‌های جدول جامع تمام تیپ‌ها (صفحه‌بندی خودکار برای تمام تیپ‌ها بدون حذف) + نکات لرزه‌ای مبحث ۱۰ ۱۴۰۱
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any, List, Optional, Tuple

from core.logger import debug_step, get_logger
from reports.dxf.cad_standards import (
    A1SheetManager,
    add_bevel_weld_symbol,
    add_detail_title,
    add_fillet_weld_symbol,
    add_leader_callout,
    add_linear_dim,
    add_rect_hatch,
    add_section_circle_title,
    add_text,
    create_standard_dxf_doc,
    draw_cad_table,
)
from reports.dxf.iso_engine import draw_iso_box, iso_pt


def _rect(msp: Any, x: float, y: float, w: float, h: float, layer: str = "S-PLATE", color: Optional[int] = None) -> None:
    attr = {"layer": layer}
    if color is not None:
        attr["color"] = int(color)
    msp.add_lwpolyline([(x, y), (x + w, y), (x + w, y + h), (x, y + h)], close=True, dxfattribs=attr)


def _filled_tri(msp: Any, p1: Tuple[float, float], p2: Tuple[float, float], p3: Tuple[float, float], color: int = 1) -> None:
    try:
        msp.add_solid([p1, p2, p3], dxfattribs={"layer": "S-WELD-DIM", "color": color})
    except Exception:
        msp.add_lwpolyline([p1, p2, p3], close=True, dxfattribs={"layer": "S-WELD-DIM", "color": color})


def _cut_line_h(msp: Any, x1: float, x2: float, y: float, amp: float = 14.0) -> None:
    xm = 0.5 * (x1 + x2)
    pts = [(x1 - 22.0, y), (xm - 20.0, y), (xm - 7.0, y + amp), (xm + 7.0, y - amp), (xm + 20.0, y), (x2 + 22.0, y)]
    msp.add_lwpolyline(pts, dxfattribs={"layer": "S-WELD-DIM", "color": 1})


def _draw_enlarged_joint_detail(msp: Any, cx: float, cy: float, r: Any) -> None:
    """دیتیل بزرگنمایی مقیاس ۱:۲ محل درز جوش CJP (پخ ۴۵ درجه + ورق پشت‌بند) یا چیدمان ورق پوششی و پرکننده."""
    meth = str(r.splice_method or "DIRECT_CJP").upper()
    tf_t = max(12.0, float(r.tf_top_mm or 25.0))
    tf_b = max(12.0, float(r.tf_bot_mm or 25.0))
    elec = str(r.flange_weld_electrode or "E70")

    # قاب دایره‌ای بزرگنمایی
    rad = 265.0
    msp.add_circle((cx, cy), radius=rad, dxfattribs={"layer": "S-WELD-DIM", "color": 1})

    if meth == "DIRECT_CJP":
        # مقیاس بزرگنمایی ۱:۲ (نمایش شفاف پخ ۴۵ درجه + شکاف ریشه ۶mm + ورق پشت‌بند PL10x50)
        w_t = min(92.0, max(52.0, tf_t * 2.1))
        w_b = min(104.0, max(w_t, tf_b * 2.1))
        gap = 18.0
        bev_h = w_t * 0.92
        x_in = cx - 40.0  # وجه داخلی ستون (سمت چپ)

        # دیواره ستون پایین (پایین درز، با پخ صاف افقی)
        _rect(msp, x_in, cy - 170.0, w_b, 170.0 - gap * 0.5, layer="S-STEEL-COL", color=5)
        add_rect_hatch(msp, x_in + 3, cy - 167.0, w_b - 6, 170.0 - gap * 0.5 - 6, pattern="ANSI31", scale=6.0, layer="S-HATCH-STEEL", color=5)

        # دیواره ستون بالا (بالای درز، با پخ ۴۵ درجه از وجه بیرونی تا ریشه داخلی)
        y_root = cy + gap * 0.5
        top_poly = [
            (x_in, y_root),
            (x_in + w_t, y_root + bev_h),
            (x_in + w_t, cy + 170.0),
            (x_in, cy + 170.0),
        ]
        msp.add_lwpolyline(top_poly, close=True, dxfattribs={"layer": "S-STEEL-MAIN", "color": 3})
        add_rect_hatch(msp, x_in + 3, y_root + bev_h + 4, w_t - 6, max(10.0, cy + 166.0 - (y_root + bev_h + 4)), pattern="ANSI31", scale=6.0, layer="S-HATCH-STEEL", color=3)

        # فلز جوش CJP داخل شیار پخ ۴۵ درجه (هاشور قرمز متراکم)
        weld_poly = [
            (x_in, cy - gap * 0.5),
            (x_in + w_t + 8.0, cy - gap * 0.5),
            (x_in + w_t + 8.0, y_root + bev_h),
            (x_in, y_root),
        ]
        msp.add_lwpolyline(weld_poly, close=True, dxfattribs={"layer": "S-WELD-DIM", "color": 1})
        h_w = msp.add_hatch(color=1, dxfattribs={"layer": "S-WELD-DIM"})
        h_w.set_pattern_fill("ANSI31", scale=4.0, angle=135.0)
        h_w.paths.add_polyline_path(weld_poly, is_closed=True)

        # ورق پشت‌بند داخلی (Backing Bar PL 10×50) چسبیده به وجه داخلی x_in
        bk_w, bk_h = 26.0, 150.0
        _rect(msp, x_in - bk_w, cy - bk_h / 2, bk_w, bk_h, layer="S-PLATE", color=4)
        add_rect_hatch(msp, x_in - bk_w + 2, cy - bk_h / 2 + 2, bk_w - 4, bk_h - 4, pattern="ANSI31", scale=4.5, layer="S-PLATE", color=4)

        # یادداشت‌های خوانا و کاملاً جدا داخل/کنار دایره
        add_text(msp, "45° BEVEL", x_in + w_t + 16.0, y_root + bev_h * 0.65, 17.0, layer="S-TEXT-NOTE", color=2)
        add_text(msp, "ROOT 6mm", x_in + w_t + 16.0, cy, 16.0, layer="S-WELD-DIM", color=1)
        add_text(msp, "BACKING", x_in - bk_w - 110.0, cy + 25.0, 16.0, layer="S-PLATE", color=4)
        add_text(msp, "PL10x50", x_in - bk_w - 110.0, cy - 10.0, 16.0, layer="S-PLATE", color=4)
        add_text(msp, f"{elec}18 CJP", cx, cy - 210.0, 17.0, layer="S-WELD-DIM", center=True, color=1)
        sub_lbl = "Sc. 1:2 | 100% UT [DC]" if r.is_demand_critical_weld else "Sc. 1:2 | 100% UT"
    else:
        # بزرگنمایی چیدمان ورق پوششی بال + پرکننده + جوش/پیچ
        w_col = 48.0
        w_fil = 24.0 if float(r.flange_filler_t_mm or 0.0) > 2.0 else 0.0
        w_cov = 38.0
        x_c = cx - 75.0
        _rect(msp, x_c, cy - 165.0, w_col + w_fil, 160.0, layer="S-STEEL-COL", color=5)
        _rect(msp, x_c, cy + 5.0, w_col, 160.0, layer="S-STEEL-MAIN", color=3)
        if w_fil > 0:
            _rect(msp, x_c + w_col, cy + 5.0, w_fil, 155.0, layer="S-STIFF", color=2)
            add_text(msp, f"FIL t={r.flange_filler_t_mm:.0f}", x_c + w_col + w_fil + w_cov + 12.0, cy + 95.0, 16.0, layer="S-STIFF", color=2)
        _rect(msp, x_c + w_col + w_fil, cy - 145.0, w_cov, 290.0, layer="S-PLATE", color=4)
        add_rect_hatch(msp, x_c + w_col + w_fil + 3, cy - 142.0, w_cov - 6, 284.0, pattern="ANSI31", scale=5.5, layer="S-PLATE", color=4)
        if meth == "INDIRECT_BOLTED":
            for by in (-95.0, -40.0, 40.0, 95.0):
                msp.add_line((x_c - 18.0, cy + by), (x_c + w_col + w_fil + w_cov + 22.0, cy + by), dxfattribs={"layer": "S-WELD-DIM", "color": 1})
                _rect(msp, x_c + w_col + w_fil + w_cov, cy + by - 12.0, 16.0, 24.0, layer="S-BOLT", color=1)
            sub_lbl = f"Sc. 1:2 | {r.bolt_name}-{r.bolt_grade}"
        else:
            _filled_tri(msp, (x_c + w_col + w_fil, cy + 145.0), (x_c + w_col + w_fil + 22.0, cy + 145.0), (x_c + w_col + w_fil, cy + 167.0), color=1)
            _filled_tri(msp, (x_c + w_col + w_fil, cy - 145.0), (x_c + w_col + w_fil + 22.0, cy - 145.0), (x_c + w_col + w_fil, cy - 167.0), color=1)
            sub_lbl = f"Sc. 1:2 | aw={r.flange_weld_aw_mm:.0f} ({elec})"
        add_text(msp, f"PL t={r.flange_plate_t_mm:.0f}", x_c + w_col + w_fil + w_cov + 12.0, cy - 45.0, 16.0, layer="S-TEXT-NOTE", color=4)

    add_detail_title(msp, 'DETAIL "A"', sub_lbl, cx, cy - rad - 80.0, 480.0, title_h=22.0)


def _draw_iso_column_splice(msp: Any, ox: float, oy: float, r: Any, type_id: str) -> None:
    """نمای ایزومتریک ۳بعدی (۳۰ درجه) وصله ستون با محاسبه دقیق پایین‌ترین رأس برای صفر برخورد با عنوان."""
    db, bfb = max(180.0, float(r.d_bot_mm)), max(160.0, float(r.bf_bot_mm))
    dt, bft = max(150.0, float(r.d_top_mm)), max(140.0, float(r.bf_top_mm))
    has_tap = bool(r.has_taper_1_6) and float(r.taper_length_mm or 0.0) > 50.0
    tap_L = float(r.taper_length_mm or 0.0) if has_tap else 0.0
    meth = str(r.splice_method or "DIRECT_CJP").upper()

    sc = min(0.36, 310.0 / max(db, dt, bfb, bft, tap_L + 200.0))
    dbs, bfbs, dts, bfts = db * sc, bfb * sc, dt * sc, bft * sc
    taps = min(220.0, tap_L * sc)
    seg_h = 260.0

    # ستون پایین
    draw_iso_box(msp, ox, oy, -dbs / 2, dbs / 2, -bfbs / 2, bfbs / 2, -taps - seg_h, -taps, layer="S-STEEL-COL")
    # کله‌قندی ۱:۶
    if has_tap and taps > 12.0:
        b0 = [iso_pt(-dbs / 2, -bfbs / 2, -taps, ox, oy), iso_pt(dbs / 2, -bfbs / 2, -taps, ox, oy),
              iso_pt(dbs / 2, bfbs / 2, -taps, ox, oy), iso_pt(-dbs / 2, bfbs / 2, -taps, ox, oy)]
        t0 = [iso_pt(-dts / 2, -bfts / 2, 0.0, ox, oy), iso_pt(dts / 2, -bfts / 2, 0.0, ox, oy),
              iso_pt(dts / 2, bfts / 2, 0.0, ox, oy), iso_pt(-dts / 2, bfts / 2, 0.0, ox, oy)]
        msp.add_lwpolyline(b0, close=True, dxfattribs={"layer": "S-STIFF", "color": 2})
        msp.add_lwpolyline(t0, close=True, dxfattribs={"layer": "S-STIFF", "color": 2})
        for pb, pt in zip(b0, t0):
            msp.add_line(pb, pt, dxfattribs={"layer": "S-STIFF", "color": 2})

    # ستون بالا
    draw_iso_box(msp, ox, oy, -dts / 2, dts / 2, -bfts / 2, bfts / 2, 0.0, seg_h, layer="S-STEEL-MAIN")

    if meth == "DIRECT_CJP":
        draw_iso_box(msp, ox, oy, -dts / 2 - 5, dts / 2 + 5, -bfts / 2 - 5, bfts / 2 + 5, -10.0, 10.0, layer="S-WELD-DIM")
    else:
        lf_h = min(seg_h * 0.85, max(80.0, float(r.flange_plate_L_half_mm or 250.0) * sc))
        bf_p = min(bfts * 0.90, max(55.0, float(r.flange_plate_b_mm or 220.0) * sc))
        tf_p = max(10.0, float(r.flange_plate_t_mm or 25.0) * sc)
        draw_iso_box(msp, ox, oy, dts / 2, dts / 2 + tf_p, -bf_p / 2, bf_p / 2, -lf_h, lf_h, layer="S-PLATE")
        draw_iso_box(msp, ox, oy, -dts / 2 - tf_p, -dts / 2, -bf_p / 2, bf_p / 2, -lf_h, lf_h, layer="S-PLATE")
        bw_p = min(dts * 0.85, max(50.0, float(r.web_plate_b_mm or 180.0) * sc))
        lw_h = min(seg_h * 0.80, max(70.0, float(r.web_plate_L_half_mm or 200.0) * sc))
        tw_p = max(8.0, float(r.web_plate_t_mm or 12.0) * sc)
        draw_iso_box(msp, ox, oy, -bw_p / 2, bw_p / 2, -bfts / 2 - tw_p, -bfts / 2, -lw_h, lw_h, layer="S-PLATE")

    # محاسبه دقیق پایین‌ترین نقطه ایزومتریک تا عنوان هرگز با ستون برخورد نکند!
    min_iso_y = iso_pt(-dbs / 2, -bfbs / 2, -taps - seg_h, ox, oy)[1]
    add_detail_title(msp, f"{type_id} — 3D ISO", meth, ox, min_iso_y - 115.0, 500.0, title_h=22.0)


def _draw_one_splice_panel(msp: Any, grp: Any, sx0: float, sx1: float, y_min: float, y_max: float) -> None:
    """
    ترسیم یک پنل کامل وصله ستون در یک‌سوم عرض شیت A1 (عرض ~2630mm × ارتفاع ~5060mm):
      • بالا-چپ  : نمای قائم با جداره واقعی + هاشور + تراز ۱۲۵۰mm + کله‌قندی ۱:۶ + لیدرهای کاملاً غیرمتداخل
      • بالا-راست : دیتیل بزرگنمایی ۱:۲ محل درز (DETAIL "A")
      • پایین-چپ : مقطع عرضی SECTION B-B با هاشور فولاد و کانتور خط‌چین ستون زیرین
      • پایین-راست: نمای ایزومتریک ۳بعدی (3D ISO VIEW)
    """
    r = grp.design_result
    db, dt = max(180.0, float(r.d_bot_mm)), max(150.0, float(r.d_top_mm))
    bfb, bft = max(160.0, float(r.bf_bot_mm)), max(140.0, float(r.bf_top_mm))
    tfb, tft = max(10.0, float(r.tf_bot_mm or 20.0)), max(10.0, float(r.tf_top_mm or 20.0))
    twb, twt = max(8.0, float(r.tw_bot_mm or 15.0)), max(8.0, float(r.tw_top_mm or 15.0))
    meth = str(r.splice_method or "DIRECT_CJP").upper()
    is_box = str(r.shape_family or "I").upper() == "BOX"
    has_tap = bool(r.has_taper_1_6) and float(r.taper_length_mm or 0.0) > 40.0
    tap_L = float(r.taper_length_mm or 0.0) if has_tap else 0.0
    elev_mm = float(r.splice_elev_above_floor_mm or 1250.0)

    slot_w = sx1 - sx0
    cx = sx0 + slot_w * 0.29
    cy_elev = y_max - 1180.0
    cy_sec = y_min + 1020.0

    sc = min(0.76, 620.0 / max(db, dt, bfb, bft))
    dbs, dts = db * sc, dt * sc
    bfbs, bfts = bfb * sc, bft * sc
    tfbs, tfts = max(10.0, tfb * sc), max(10.0, tft * sc)
    twbs, twts = max(8.0, twb * sc), max(8.0, twt * sc)
    taps = min(460.0, max(120.0, tap_L * sc)) if has_tap else 0.0
    h_top = 460.0
    h_bot = 460.0

    # ── ۱) نمای قائم با جداره واقعی و خط برش ──
    y_bot0 = cy_elev - taps - h_bot
    y_top1 = cy_elev + h_top
    msp.add_line((cx, y_bot0 - 90.0), (cx, y_top1 + 110.0), dxfattribs={"layer": "S-GRID"})

    # ستون تحتانی (جداره بیرونی + داخلی + هاشور ضخامت جداره)
    _rect(msp, cx - dbs / 2, y_bot0, dbs, h_bot, layer="S-STEEL-COL", color=5)
    _rect(msp, cx - dbs / 2, y_bot0, tfbs, h_bot, layer="S-STEEL-COL", color=5)
    _rect(msp, cx + dbs / 2 - tfbs, y_bot0, tfbs, h_bot, layer="S-STEEL-COL", color=5)
    add_rect_hatch(msp, cx - dbs / 2 + 2, y_bot0 + 2, tfbs - 4, h_bot - 4, pattern="ANSI31", scale=6.0, layer="S-HATCH-STEEL", color=5)
    add_rect_hatch(msp, cx + dbs / 2 - tfbs + 2, y_bot0 + 2, tfbs - 4, h_bot - 4, pattern="ANSI31", scale=6.0, layer="S-HATCH-STEEL", color=5)
    _cut_line_h(msp, cx - dbs / 2, cx + dbs / 2, y_bot0)

    # قطعه کله‌قندی کارخانه‌ای ۱:۶ (با جداره بیرونی و داخلی + مثلث شیب ۱:۶)
    if has_tap:
        msp.add_lwpolyline([
            (cx - dbs / 2, cy_elev - taps), (cx + dbs / 2, cy_elev - taps),
            (cx + dts / 2, cy_elev), (cx - dts / 2, cy_elev),
        ], close=True, dxfattribs={"layer": "S-STIFF", "color": 2})
        # خطوط داخلی جداره کله‌قندی
        msp.add_line((cx - dbs / 2 + tfbs, cy_elev - taps), (cx - dts / 2 + tfts, cy_elev), dxfattribs={"layer": "S-STIFF", "color": 2})
        msp.add_line((cx + dbs / 2 - tfbs, cy_elev - taps), (cx + dts / 2 - tfts, cy_elev), dxfattribs={"layer": "S-STIFF", "color": 2})
        # مثلث نمایش شیب 1:6 روی وجه چپ
        sl_y1 = cy_elev - taps * 0.25
        sl_y2 = cy_elev - taps * 0.75
        sl_x = cx - 0.5 * (dbs + dts) * 0.5 - 38.0
        msp.add_lwpolyline([(sl_x, sl_y1), (sl_x, sl_y2), (sl_x - 24.0, sl_y2)], close=True, dxfattribs={"layer": "S-WELD-DIM", "color": 1})
        add_text(msp, "6", sl_x + 14.0, 0.5 * (sl_y1 + sl_y2), 16.0, layer="S-TEXT-NOTE", color=2)
        add_text(msp, "1", sl_x - 12.0, sl_y2 - 22.0, 16.0, layer="S-TEXT-NOTE", center=True, color=2)
        add_linear_dim(msp, (cx - dbs / 2, cy_elev - taps), (cx - dbs / 2, cy_elev), distance=-110.0, angle=90.0, override_text=f"L={tap_L:.0f}")

    # ستون فوقانی (جداره بیرونی + داخلی + هاشور)
    _rect(msp, cx - dts / 2, cy_elev, dts, h_top, layer="S-STEEL-MAIN", color=3)
    _rect(msp, cx - dts / 2, cy_elev, tfts, h_top, layer="S-STEEL-MAIN", color=3)
    _rect(msp, cx + dts / 2 - tfts, cy_elev, tfts, h_top, layer="S-STEEL-MAIN", color=3)
    add_rect_hatch(msp, cx - dts / 2 + 2, cy_elev + 2, tfts - 4, h_top - 4, pattern="ANSI31", scale=6.0, layer="S-HATCH-STEEL", color=3)
    add_rect_hatch(msp, cx + dts / 2 - tfts + 2, cy_elev + 2, tfts - 4, h_top - 4, pattern="ANSI31", scale=6.0, layer="S-HATCH-STEEL", color=3)
    _cut_line_h(msp, cx - dts / 2, cx + dts / 2, y_top1)

    # درپوش CFT → باکس خالی
    if bool(getattr(r, "is_cft_to_steel", False)):
        y_cap = cy_elev - taps - 22.0
        _rect(msp, cx - dbs / 2 + tfbs, y_cap, max(20.0, dbs - 2 * tfbs), 22.0, layer="S-STIFF", color=2)

    # خط درز وصله + نشانگر تراز ۱۲۵۰mm بالای تیر کف
    msp.add_line((cx - max(dbs, dts) * 0.68, cy_elev), (cx + max(dbs, dts) * 0.68, cy_elev), dxfattribs={"layer": "S-WELD-DIM", "color": 1})
    add_text(msp, f"SPLICE ELEV = {elev_mm:.0f}mm ABOVE T.O.B.", cx, y_bot0 - 70.0, 17.0, layer="S-WELD-DIM", center=True, color=1)

    # لیست لیدرهای سمت راست با ارتفاع‌های ثابت و کاملاً مجزا (حداقل گام عمودی 185mm — صفر هم‌پوشانی!)
    lx_knee = cx + max(dbs, dts) * 0.50 + 185.0
    l_shelf = 520.0
    y_slots = [cy_elev + 320.0, cy_elev + 135.0, cy_elev - 55.0, cy_elev - 245.0]
    si_l = 0

    if meth == "DIRECT_CJP":
        # پخ ۴۵ درجه قرمز روی هر دو دیواره در تراز درز + ورق پشت‌بند داخلی
        _filled_tri(msp, (cx - dts / 2, cy_elev), (cx - dts / 2 + tfts, cy_elev), (cx - dts / 2, cy_elev + tfts), color=1)
        _filled_tri(msp, (cx + dts / 2, cy_elev), (cx + dts / 2 - tfts, cy_elev), (cx + dts / 2, cy_elev + tfts), color=1)
        _rect(msp, cx - dts / 2 + tfts, cy_elev - 26.0, max(16.0, dts - 2 * tfts), 52.0, layer="S-PLATE", color=4)
        add_bevel_weld_symbol(msp, (cx - dts / 2, cy_elev + 4.0), dir_x=-1.0, dir_y=1.0, scale=0.85)

        add_leader_callout(
            msp, (cx + dts / 2, cy_elev + 6.0), (lx_knee, y_slots[si_l]), l_shelf,
            f"CJP 45° ({r.flange_weld_electrode}18) {'[SEISMIC DC]' if r.is_demand_critical_weld else ''} — 100% UT", text_h=18.0,
        ); si_l += 1
        add_leader_callout(
            msp, (cx + dts / 2 - tfts, cy_elev - 12.0), (lx_knee, y_slots[si_l]), l_shelf,
            "BACKING BAR PL10x50 ALL AROUND", text_h=18.0,
        ); si_l += 1
        if has_tap:
            add_leader_callout(
                msp, (cx + 0.25 * (dbs + dts), cy_elev - 0.55 * taps), (lx_knee, y_slots[si_l]), l_shelf,
                f"SHOP 1:6 TAPER L={tap_L:.0f}mm (10-3-2-12)", text_h=18.0,
            ); si_l += 1
        add_leader_callout(
            msp, (cx + dbs / 2, y_bot0 + h_bot * 0.50), (lx_knee, y_slots[si_l]), l_shelf,
            f"BOT: {grp.bot_section} -> TOP: {grp.top_section}", text_h=18.0,
        )
    else:
        lf_h = min(h_top * 0.85, max(120.0, float(r.flange_plate_L_half_mm or 250.0) * sc))
        tf_p = max(14.0, float(r.flange_plate_t_mm or 25.0) * sc)
        lw_h = min(h_top * 0.78, max(100.0, float(r.web_plate_L_half_mm or 200.0) * sc))
        bw_p = min(dts - 2 * tfts - 14.0, max(65.0, float(r.web_plate_b_mm or 180.0) * sc))
        x_ref = dts / 2 if has_tap else max(dbs, dts) / 2
        fil_t = float(r.flange_filler_t_mm or 0.0)

        if fil_t > 2.0 and not has_tap:
            ft_s = max(8.0, fil_t * sc)
            _rect(msp, cx + dts / 2, cy_elev, ft_s, lf_h, layer="S-STIFF", color=2)
            _rect(msp, cx - dts / 2 - ft_s, cy_elev, ft_s, lf_h, layer="S-STIFF", color=2)
        _rect(msp, cx + x_ref, cy_elev - lf_h, tf_p, 2 * lf_h, layer="S-PLATE", color=4)
        _rect(msp, cx - x_ref - tf_p, cy_elev - lf_h, tf_p, 2 * lf_h, layer="S-PLATE", color=4)
        _rect(msp, cx - bw_p / 2, cy_elev - lw_h, bw_p, 2 * lw_h, layer="S-STIFF", color=2)
        add_linear_dim(msp, (cx - x_ref - tf_p, cy_elev - lf_h), (cx - x_ref - tf_p, cy_elev + lf_h), distance=-95.0, angle=90.0, override_text=f"L={2*r.flange_plate_L_half_mm:.0f}")

        if meth == "INDIRECT_WELDED":
            add_fillet_weld_symbol(msp, (cx - x_ref - tf_p, cy_elev + lf_h * 0.45), dir_x=-1.0, dir_y=1.0, aw_mm=r.flange_weld_aw_mm, scale=0.80)
            add_leader_callout(msp, (cx + x_ref + tf_p, cy_elev + lf_h * 0.55), (lx_knee, y_slots[0]), l_shelf, f"FL: {r.flange_plate_spec} (aw={r.flange_weld_aw_mm:.0f} {r.flange_weld_electrode})", text_h=18.0)
            add_leader_callout(msp, (cx + bw_p / 2, cy_elev + 10.0), (lx_knee, y_slots[1]), l_shelf, f"WEB: {r.web_plate_spec} (aw={r.web_weld_aw_mm:.0f} {r.web_weld_electrode})", text_h=18.0)
        else:
            nr_w, nc_w = max(2, int(r.web_bolt_rows or 3)), max(2, int(r.web_bolt_cols or 2))
            pws = min((lw_h - 32.0) / max(1, nr_w), max(24.0, float(r.web_bolt_pitch_mm or 75.0) * sc))
            ews = max(18.0, min(32.0, float(r.web_bolt_edge_mm or 40.0) * sc))
            gws = (bw_p - 2 * ews) / max(1, nc_w - 1) if nc_w > 1 else 0.0
            for sgn in (-1.0, 1.0):
                for ir in range(nr_w):
                    yy = cy_elev + sgn * (ews + ir * pws)
                    if abs(yy - cy_elev) < lw_h - 8.0:
                        for ic in range(nc_w):
                            xx = cx + ((-0.5 * (nc_w - 1) * gws + ic * gws) if nc_w > 1 else 0.0)
                            msp.add_circle((xx, yy), radius=max(6.0, 0.42 * float(r.bolt_d_mm or 22.0) * sc), dxfattribs={"layer": "S-BOLT", "color": 1})
            add_leader_callout(msp, (cx + x_ref + tf_p, cy_elev + lf_h * 0.55), (lx_knee, y_slots[0]), l_shelf, f"FL: {r.flange_plate_spec} ({r.flange_bolt_rows}x{r.flange_bolt_cols} {r.bolt_name})", text_h=18.0)
            add_leader_callout(msp, (cx + bw_p / 2, cy_elev + 10.0), (lx_knee, y_slots[1]), l_shelf, f"TOTAL {r.total_bolts_per_splice}x {r.bolt_name}-{r.bolt_grade} ({r.bolt_mode})", text_h=18.0)
        if fil_t > 2.0 and not has_tap:
            add_leader_callout(msp, (cx + dts / 2 + 4.0, cy_elev + lf_h * 0.2), (lx_knee, y_slots[2]), l_shelf, f"FILLER: {r.flange_filler_spec}", text_h=18.0)
        elif has_tap:
            add_leader_callout(msp, (cx + 0.25 * (dbs + dts), cy_elev - 0.55 * taps), (lx_knee, y_slots[2]), l_shelf, f"SHOP 1:6 TAPER L={tap_L:.0f}mm", text_h=18.0)
        add_leader_callout(msp, (cx + dbs / 2, y_bot0 + h_bot * 0.45), (lx_knee, y_slots[3]), l_shelf, f"BOT: {grp.bot_section} -> TOP: {grp.top_section}", text_h=18.0)

    add_linear_dim(msp, (cx - dts / 2, y_top1), (cx + dts / 2, y_top1), distance=75.0, angle=0.0, override_text=f"TOP {dt:.0f}")
    add_linear_dim(msp, (cx - dbs / 2, y_bot0), (cx + dbs / 2, y_bot0), distance=-115.0, angle=0.0, override_text=f"BOT {db:.0f}")
    add_detail_title(
        msp, f"{grp.type_id} ELEVATION ({grp.member_count}x)",
        f"Sc. 1:10 | {meth} | D/C={r.max_dcr:.2f} ({'OK' if r.is_ok else 'NG'})",
        cx, y_bot0 - 215.0, 760.0, title_h=24.0,
    )

    # ── ۲) دیتیل بزرگنمایی ۱:۲ محل درز (بالا-راست پنل) ──
    _draw_enlarged_joint_detail(msp, sx0 + slot_w * 0.80, y_max - 860.0, r)

    # ── ۳) مقطع عرضی SECTION B-B (پایین-چپ پنل) ──
    msp.add_line((cx - max(dbs, dts) * 0.65, cy_sec), (cx + max(dbs, dts) * 0.65, cy_sec), dxfattribs={"layer": "S-GRID"})
    msp.add_line((cx, cy_sec - max(bfbs, bfts) * 0.65), (cx, cy_sec + max(bfbs, bfts) * 0.65), dxfattribs={"layer": "S-GRID"})
    if is_box:
        # کانتور خط‌چین ستون تحتانی (در صورت اختلاف بُعد)
        if abs(db - dt) > 5.0 or abs(bfb - bft) > 5.0:
            _rect(msp, cx - dbs / 2, cy_sec - bfbs / 2, dbs, bfbs, layer="S-HIDDEN", color=8)
        _rect(msp, cx - dts / 2, cy_sec - bfts / 2, dts, bfts, layer="S-STEEL-MAIN", color=3)
        _rect(msp, cx - dts / 2 + twts, cy_sec - bfts / 2 + tfts, max(16, dts - 2 * twts), max(16, bfts - 2 * tfts), layer="S-STEEL-MAIN", color=3)
        add_rect_hatch(msp, cx - dts / 2, cy_sec - bfts / 2, dts, tfts, pattern="ANSI31", scale=4.5, layer="S-WELD-DIM", color=1)
        add_rect_hatch(msp, cx - dts / 2, cy_sec + bfts / 2 - tfts, dts, tfts, pattern="ANSI31", scale=4.5, layer="S-WELD-DIM", color=1)
        add_rect_hatch(msp, cx - dts / 2, cy_sec - bfts / 2 + tfts, twts, max(10, bfts - 2 * tfts), pattern="ANSI31", scale=4.5, layer="S-WELD-DIM", color=1)
        add_rect_hatch(msp, cx + dts / 2 - twts, cy_sec - bfts / 2 + tfts, twts, max(10, bfts - 2 * tfts), pattern="ANSI31", scale=4.5, layer="S-WELD-DIM", color=1)
    else:
        _rect(msp, cx - dts / 2, cy_sec - bfts / 2, tfts, bfts, layer="S-STEEL-MAIN", color=3)
        _rect(msp, cx + dts / 2 - tfts, cy_sec - bfts / 2, tfts, bfts, layer="S-STEEL-MAIN", color=3)
        _rect(msp, cx - dts / 2 + tfts, cy_sec - twts / 2, max(10, dts - 2 * tfts), twts, layer="S-STEEL-MAIN", color=3)
    add_linear_dim(msp, (cx - dts / 2, cy_sec + bfts / 2), (cx + dts / 2, cy_sec + bfts / 2), distance=70.0, angle=0.0, override_text=f"{dt:.0f}")
    add_linear_dim(msp, (cx - dts / 2, cy_sec - bfts / 2), (cx - dts / 2, cy_sec + bfts / 2), distance=-75.0, angle=90.0, override_text=f"{bft:.0f}")
    add_section_circle_title(msp, "B-B", f"PL t={tft:.0f}/{twt:.0f}mm", "Sc. 1:10", cx, cy_sec - max(bfbs, bfts) * 0.5 - 140.0, 680.0, title_h=24.0)

    # ── ۴) نمای ایزومتریک ۳بعدی (پایین-راست پنل) ──
    _draw_iso_column_splice(msp, sx0 + slot_w * 0.78, y_min + 1260.0, r, grp.type_id)


def build_column_splice_dxf_sheets(
    mgr: A1SheetManager,
    cs_summary: Any,
    sheet_code_prefix: str = "S-11",
) -> int:
    """ترسیم تمام تیپ‌های وصله ستون (۳ تیپ پرجزئیات با بزرگنمایی ۱:۲ و ایزومتریک در هر شیت A1) + شیت‌های جدول جامع."""
    types = list(getattr(cs_summary, "types", None) or [])
    if not types:
        return 0
    n_sheets = 0
    per_sheet = 3
    for s_idx in range(0, len(types), per_sheet):
        chunk = types[s_idx : s_idx + per_sheet]
        page_no = (s_idx // per_sheet) + 1
        code = f"{sheet_code_prefix}-{page_no:02d}"
        box = mgr.add_sheet(
            sheet_title=f"COLUMN SPLICE SHOP DETAILS — {chunk[0].type_id} TO {chunk[-1].type_id} (MABHAS 10-1401)",
            sheet_code=code,
            scale_label="1:10 / 1:2 / ISO",
        )
        msp = mgr.msp
        n_sheets += 1
        w_tot = box["x_max"] - box["x_min"]
        slot_w = w_tot / 3.0
        for j, grp in enumerate(chunk):
            sx0 = box["x_min"] + slot_w * j
            _draw_one_splice_panel(msp, grp, sx0, sx0 + slot_w, box["y_min"], box["y_max"])
            if j > 0:
                msp.add_line((sx0, box["y_min"] + 80.0), (sx0, box["y_max"] - 80.0), dxfattribs={"layer": "S-WELD-DIM"})

    # شیت‌های جدول جامع تمام تیپ‌ها (صفحه‌بندی ۳۲ تایی تا هیچ تیپی حذف نشود!) + نکات لرزه‌ای مبحث دهم
    rows_per_sch = 32
    for p_i in range(0, len(types), rows_per_sch):
        chunk_t = types[p_i : p_i + rows_per_sch]
        sch_idx = (p_i // rows_per_sch) + 1
        box_s = mgr.add_sheet(
            sheet_title=f"COLUMN SPLICES SCHEDULE ({chunk_t[0].type_id}..{chunk_t[-1].type_id}) & SEISMIC NOTES (10-3-2-12)",
            sheet_code=f"{sheet_code_prefix}-SCH{sch_idx}",
            scale_label="N.T.S",
        )
        n_sheets += 1
        t_rows: List[List[str]] = []
        for g in chunk_t:
            r = g.design_result
            tr_s = f"TAPER 1:6 L={r.taper_length_mm:.0f}" if r.has_taper_1_6 else (r.flange_filler_spec if r.flange_filler_t_mm > 0 else "EQUAL")
            t_rows.append([
                g.type_id, f"{g.bot_section} -> {g.top_section}", str(g.member_count),
                r.splice_method, tr_s, r.flange_plate_spec,
                f"{r.total_bolts_per_splice}x{r.bolt_name}" if r.splice_method == "INDIRECT_BOLTED" else r.web_plate_spec,
                f"{r.splice_elev_above_floor_mm:.0f}", f"{r.max_dcr:.2f} {'OK' if r.is_ok else 'NG'}",
            ])
        draw_cad_table(
            mgr.msp, x0=box_s["x_min"] + 120.0, y_top=box_s["y_max"] - 100.0,
            title=f"COLUMN SPLICE SCHEDULE ({cs_summary.total_splices} SPLICES | {len(types)} TYPES | {cs_summary.total_taper_1_6} TAPERS 1:6)",
            headers=["TYPE", "BOT -> TOP SECTION", "QTY", "METHOD", "TRANSITION", "FLANGE / CJP", "WEB / BOLTS", "ELEV(mm)", "STATUS"],
            rows=t_rows,
            col_widths=[420, 1520, 320, 780, 980, 1060, 920, 480, 520],
            row_h=84.0, hdr_h=105.0, title_h=95.0, text_h=22.0,
        )
        if p_i + rows_per_sch >= len(types):
            ny = box_s["y_min"] + 620.0
            notes = [
                "GENERAL COLUMN SPLICE NOTES (INBC 10-1401 SEC. 10-3-2-12, 10-3-3-3-11 & 10-3-5-7-8):",
                "1. LOCATE FIELD COLUMN SPLICES AT >= 1200mm (OR H/2) ABOVE TOP OF FINISHED BEAM FLANGE, OUTSIDE PLASTIC HINGE ZONE.",
                "2. ALL CJP COLUMN SPLICE WELDS IN SMF/C-SMF ARE SEISMIC DEMAND-CRITICAL (E7018, MIN 54J @ 20C, 100% UT INSPECTION).",
                "3. FOR DEPTH/WIDTH TRANSITIONS > 25mm, FABRICATE 1:6 TAPERED TRANSITION PIECE IN SHOP WITH CJP WELDS.",
                "4. AT CFT-TO-EMPTY-BOX TRANSITIONS, PROVIDE PL20 INTERNAL CAP DIAPHRAGM WITH GROUTING & AIR-VENT HOLE.",
            ]
            for ni, nt in enumerate(notes):
                add_text(mgr.msp, nt, box_s["x_min"] + 140.0, ny - ni * 74.0, height=25.0 if ni == 0 else 21.0, layer="S-TEXT-NOTE")
    return n_sheets


def export_column_splices_dxf(
    cs_summary: Any,
    filepath: str | Path,
    project_name: str = "SteelPro",
    consultant_name: str = "SteelConnPro Engineering",
) -> Tuple[Path, int]:
    """تولید فایل DXF مستقل وصله ستون‌ها (S-11)."""
    log = get_logger("ColumnSpliceDXF")
    out_p = Path(filepath)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    with debug_step(f"تولید شیت اتوکد DXF وصله ستون‌ها (S-11): {out_p.name}", "ColumnSpliceDXF"):
        doc = create_standard_dxf_doc(units_mm=True)
        mgr = A1SheetManager(doc, scale=10.0, project_name=project_name, consultant_name=consultant_name)
        n_sh = build_column_splice_dxf_sheets(mgr, cs_summary, sheet_code_prefix="S-11")
        doc.saveas(out_p)
    return out_p, n_sh
