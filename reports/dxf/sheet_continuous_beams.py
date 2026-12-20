# -*- coding: utf-8 -*-
"""
reports/dxf/sheet_continuous_beams.py
تولید شیت‌های اجرایی AutoCAD (DXF — شیت A1، مقیاس 1:10، واحد mm) برای اتصالات پیوسته تیر روی تیر:
  - دیتیل Alt 1 (عمق متفاوت): ورق پیوستگی بال فوقانی + ۴ نبشی جان Lx + ورق افقی نشیمن + سخت‌کننده‌های عمودی ذوزنقه‌ای
  - دیتیل Alt 2 (هم‌عمق): ورق پیوستگی بال فوقانی + ورق پیوستگی بال تحتانی (+ Filler PL) + ۴ نبشی جان Lx
  - ستون چپ (۳ ناحیه کاملاً مجزا بدون همپوشانی):
      ۱) بالا: نمای ایزومتریک ۲.۵بعدی (۳۰ درجه استاندارد اتوکد)
      ۲) میانه: نمای جانبی تفصیلی (SC 1:10) با ابعاد 300 | A' | 300، عمق B، علائم AWS جوش و هاشور تیر اصلی
      ۳) پایین: پلان فوقانی (B'-20) + کادر نکات اجرایی مبحث ۱۰ (۱۴۰۱)
  - ستون راست: جدول کامل Schedule ساخت کارگاهی تمام تیپ‌های Alt 1 / Alt 2 + جدول مرجع نبشی‌های جان Lx
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Tuple

from ezdxf.enums import TextEntityAlignment

from core.logger import debug_step, get_logger
from reports.dxf.cad_standards import (
    A1SheetManager,
    add_detail_title,
    add_leader_callout,
    add_linear_dim,
    add_rect_hatch,
    add_text,
    create_standard_dxf_doc,
    draw_cad_table,
)
from reports.dxf.iso_engine import draw_iso_box, iso_pt
from reports.dxf.sheet_simple_connections import (
    _draw_aws_weld_symbol,
    _draw_break_line,
    _draw_weld_bead_line,
    _rect,
)


def _draw_iso_continuous(msp, ox: float, oy: float, alt_mode: str, grp: Any, scale: float = 0.56) -> None:
    """ترسیم نمای ایزومتریک ۲.۵بعدی (۳۰ درجه استاندارد اتوکد) برای اتصال پیوسته تیر (Alt 1 یا Alt 2)."""
    dr = grp.design_result
    g = dr.geometry if dr else {}
    alt = (alt_mode or "ALT1").upper()

    d_m = min(900.0, max(440.0, float(g.get("main_d_mm", 900.0) or 900.0))) * scale
    bf_m = min(380.0, max(220.0, float(g.get("a_prime_mm", 320.0) or 320.0))) * scale
    tf_m = max(14.0, 22.0 * scale)
    tw_m = max(10.0, 14.0 * scale)
    len_m = 1150.0 * scale

    d_c = d_m if alt == "ALT2" else min(d_m * 0.66, max(260.0, float(g.get("cross_d_mm", 550.0) or 550.0)) * scale)
    bf_c = min(260.0, max(140.0, float(g.get("b_prime_mm", 220.0) or 220.0))) * scale
    tf_c = max(11.0, 16.0 * scale)
    tw_c = max(8.0, 10.0 * scale)
    seg_c = 460.0 * scale

    z_top = 0.5 * d_m
    z_bot_m = -0.5 * d_m
    z_bot_c = z_top - d_c

    # ۱) تیر اصلی یکسره (در راستای محور Y ایزومتریک) — draw_iso_box(space, ox, oy, x0, x1, y0, y1, z0, z1, layer)
    draw_iso_box(msp, ox, oy, -0.5 * bf_m, 0.5 * bf_m, -0.5 * len_m, 0.5 * len_m, z_bot_m, z_bot_m + tf_m, "S-STEEL-SEC")
    draw_iso_box(msp, ox, oy, -0.5 * tw_m, 0.5 * tw_m, -0.5 * len_m, 0.5 * len_m, z_bot_m + tf_m, z_top - tf_m, "S-STEEL-SEC")
    draw_iso_box(msp, ox, oy, -0.5 * bf_m, 0.5 * bf_m, -0.5 * len_m, 0.5 * len_m, z_top - tf_m, z_top, "S-STEEL-SEC")

    # ۲) دو قطعه تیر عبوری در چپ (-X) و راست (+X)
    for x0_s, x1_s in ((-0.5 * bf_m - seg_c, -0.5 * bf_m), (0.5 * bf_m, 0.5 * bf_m + seg_c)):
        draw_iso_box(msp, ox, oy, x0_s, x1_s, -0.5 * bf_c, 0.5 * bf_c, z_bot_c, z_bot_c + tf_c, "S-STEEL-MAIN")
        draw_iso_box(msp, ox, oy, x0_s, x1_s, -0.5 * tw_c, 0.5 * tw_c, z_bot_c + tf_c, z_top - tf_c, "S-STEEL-MAIN")
        draw_iso_box(msp, ox, oy, x0_s, x1_s, -0.5 * bf_c, 0.5 * bf_c, z_top - tf_c, z_top, "S-STEEL-MAIN")

    # ۳) ورق پیوستگی بال فوقانی: PL (A' + 2Lw) × (B' - 20) × t_top
    lw = 270.0 * scale
    l_top = bf_m + 2.0 * lw
    w_top = max(75.0, bf_c - 18.0 * scale)
    t_top = max(14.0, float(g.get("top_plate_thk_mm", 30.0) or 30.0) * scale)
    draw_iso_box(msp, ox, oy, -0.5 * l_top, 0.5 * l_top, -0.5 * w_top, 0.5 * w_top, z_top, z_top + t_top, "S-PLATE")

    # ۴) مسیر انتقال نیروی بال تحتانی (Alt 1 نشیمن+سخت‌کننده یا Alt 2 ورق پیوستگی پایین)
    if alt == "ALT1":
        s_len = 250.0 * scale
        s_w = bf_c + 16.0 * scale
        t_st = max(10.0, 12.0 * scale)
        z_seat0 = z_bot_c - t_st
        draw_iso_box(msp, ox, oy, 0.5 * tw_m, 0.5 * tw_m + s_len, -0.5 * s_w, 0.5 * s_w, z_seat0, z_bot_c, "S-PLATE")
        draw_iso_box(msp, ox, oy, -0.5 * tw_m - s_len, -0.5 * tw_m, -0.5 * s_w, 0.5 * s_w, z_seat0, z_bot_c, "S-PLATE")
        if z_seat0 > z_bot_m + tf_m + 20.0:
            draw_iso_box(msp, ox, oy, 0.5 * tw_m, 0.5 * tw_m + s_len * 0.72, -6.0 * scale, 6.0 * scale, z_bot_m + tf_m, z_seat0, "S-PLATE")
    else:
        t_bot = max(12.0, float(g.get("bot_plate_thk_mm", 20.0) or 20.0) * scale)
        draw_iso_box(msp, ox, oy, -0.5 * l_top, 0.5 * l_top, -0.5 * w_top, 0.5 * w_top, z_bot_m - t_bot, z_bot_m, "S-PLATE")

    # برچسب‌های راهنما روی ایزومتریک — iso_pt(x, y, z, ox, oy)
    p_top = iso_pt(0.0, 0.0, z_top + t_top, ox, oy)
    add_leader_callout(
        msp,
        pt_target=p_top,
        pt_knee=(p_top[0] + 180.0, p_top[1] + 130.0),
        shelf_len=560.0,
        label=f"TOP PL {int(g.get('top_plate_length_mm', 900))}x{int(g.get('top_plate_width_mm', 200))}x{int(g.get('top_plate_thk_mm', 30))}",
        text_h=24.0,
    )
    p_mg = iso_pt(0.0, -0.45 * len_m, z_top, ox, oy)
    add_leader_callout(
        msp,
        pt_target=p_mg,
        pt_knee=(p_mg[0] - 180.0, p_mg[1] + 110.0),
        shelf_len=-460.0,
        label="MAIN GIRDER (CONT.)",
        text_h=24.0,
    )
    if alt == "ALT1":
        p_bt = iso_pt(0.5 * tw_m + 150.0 * scale, 0.0, z_bot_c - 12.0 * scale, ox, oy)
        add_leader_callout(
            msp,
            pt_target=p_bt,
            pt_knee=(p_bt[0] + 210.0, p_bt[1] - 95.0),
            shelf_len=520.0,
            label="SEAT PL + STIFFENER (ALT 1)",
            text_h=24.0,
        )
    else:
        p_bt = iso_pt(0.25 * l_top, 0.0, z_bot_m - 10.0 * scale, ox, oy)
        add_leader_callout(
            msp,
            pt_target=p_bt,
            pt_knee=(p_bt[0] + 200.0, p_bt[1] - 85.0),
            shelf_len=560.0,
            label=f"BOT PL {int(g.get('bot_plate_length_mm', 900))}x{int(g.get('bot_plate_width_mm', 200))}x{int(g.get('bot_plate_thk_mm', 20))}",
            text_h=24.0,
        )

    add_text(
        msp,
        f"ISOMETRIC VIEW - CONTINUOUS BEAM SPLICE ({alt})",
        ox,
        oy - 0.55 * d_m - 120.0,
        height=30.0,
        layer="S-TEXT-TITLE",
        align=TextEntityAlignment.MIDDLE_CENTER,
    )


def _draw_continuous_left_column(msp, alt_mode: str, rep_grp: Any, box: Dict[str, float]) -> None:
    """ترسیم ۳ ناحیه کاملاً مجزا در ستون چپ شیت A1: ایزومتریک (بالا)، نمای جانبی (میانه)، پلان + نکات (پایین)."""
    dr = rep_grp.design_result
    g = dr.geometry if dr else {}
    alt = (alt_mode or "ALT1").upper()

    x_min = box["x_min"]
    y_max = box["y_max"]
    y_min = box["full_y_min"]
    col_w = 2920.0
    cx = x_min + 0.50 * col_w

    # ── تیتر اصلی بالای ستون چپ ──────────────────────────────────────────────
    add_detail_title(
        msp,
        title=f"TYPICAL CONTINUOUS BEAM DETAIL - {alt} ({'DIFF DEPTH' if alt == 'ALT1' else 'EQUAL DEPTH'})",
        scale_text="SCALE 1:10",
        x_center=cx,
        y_line=y_max - 110.0,
        width=2780.0,
        right_note=f"REF: {rep_grp.type_id} ({rep_grp.main_section} x {rep_grp.cross_section})",
    )

    # ── ۱) نمای ایزومتریک (بالا) ──────────────────────────────────────────────
    _draw_iso_continuous(msp, ox=cx - 40.0, oy=y_max - 780.0, alt_mode=alt, grp=rep_grp, scale=0.56)

    # ── ۲) نمای جانبی تفصیلی (میانه — مطابق دیتیل اتوکد زاگرس SC 1:10) ──────────
    sc = 0.86
    d_m = min(840.0, max(460.0, float(g.get("main_d_mm", 900.0) or 900.0))) * sc
    bf_m = min(380.0, max(220.0, float(g.get("a_prime_mm", 320.0) or 320.0))) * sc
    tf_m = max(16.0, 24.0 * sc)
    tw_m = max(12.0, 16.0 * sc)

    d_c = d_m if alt == "ALT2" else min(d_m * 0.65, max(260.0, float(g.get("cross_d_mm", 550.0) or 550.0)) * sc)
    tf_c = max(13.0, 18.0 * sc)
    gap = 16.0 * sc
    y_tos = y_max - 1880.0

    # مقطع برش‌خورده تیر اصلی (وسط شکل — عمود بر صفحه)
    _rect(msp, cx - 0.5 * bf_m, y_tos - tf_m, bf_m, tf_m, "S-STEEL-SEC")
    add_rect_hatch(msp, cx - 0.5 * bf_m, y_tos - tf_m, bf_m, tf_m, pattern="ANSI31", scale=22.0)
    _rect(msp, cx - 0.5 * tw_m, y_tos - d_m + tf_m, tw_m, d_m - 2.0 * tf_m, "S-STEEL-SEC")
    add_rect_hatch(msp, cx - 0.5 * tw_m, y_tos - d_m + tf_m, tw_m, d_m - 2.0 * tf_m, pattern="ANSI31", scale=22.0)
    _rect(msp, cx - 0.5 * bf_m, y_tos - d_m, bf_m, tf_m, "S-STEEL-SEC")
    add_rect_hatch(msp, cx - 0.5 * bf_m, y_tos - d_m, bf_m, tf_m, pattern="ANSI31", scale=22.0)

    # دو تکه تیر عبوری در چپ و راست (با برش Cope بالا، و پایین در Alt 2)
    seg_w = 880.0
    cope_w = 0.5 * bf_m + 30.0
    cope_d = max(tf_m + 20.0, 42.0)
    for sgn in (-1.0, 1.0):
        x_web_in = cx + sgn * (0.5 * tw_m + gap)
        x_fl_in = cx + sgn * cope_w
        x_out = cx + sgn * (0.5 * bf_m + seg_w)

        xl0, xl1 = min(x_fl_in, x_out), max(x_fl_in, x_out)
        _rect(msp, xl0, y_tos - tf_c, xl1 - xl0, tf_c, "S-STEEL-MAIN")

        xb0_in = x_fl_in if alt == "ALT2" else x_web_in
        xb0, xb1 = min(xb0_in, x_out), max(xb0_in, x_out)
        _rect(msp, xb0, y_tos - d_c, xb1 - xb0, tf_c, "S-STEEL-MAIN")

        y_wb_bot = (y_tos - d_c + cope_d) if alt == "ALT2" else (y_tos - d_c + tf_c)
        msp.add_line((x_web_in, y_tos - cope_d), (x_web_in, y_wb_bot), dxfattribs={"layer": "S-STEEL-MAIN"})
        msp.add_line((x_web_in, y_tos - cope_d), (x_fl_in, y_tos - cope_d), dxfattribs={"layer": "S-STEEL-MAIN"})
        if alt == "ALT2":
            msp.add_line((x_web_in, y_wb_bot), (x_fl_in, y_wb_bot), dxfattribs={"layer": "S-STEEL-MAIN"})
        _draw_break_line(msp, (x_out, y_tos - d_c - 35.0), (x_out, y_tos + 35.0))

    # ورق پیوستگی بال فوقانی: PL (A' + 2*Lw) × (B' - 20) × t_top
    lw_drw = 290.0
    t_top_drw = max(20.0, float(g.get("top_plate_thk_mm", 30.0) or 30.0) * sc)
    l_top_drw = bf_m + 2.0 * lw_drw
    _rect(msp, cx - 0.5 * l_top_drw, y_tos, l_top_drw, t_top_drw, "S-PLATE")
    _draw_weld_bead_line(msp, (cx - 0.5 * l_top_drw, y_tos), (cx - 0.5 * bf_m, y_tos))
    _draw_weld_bead_line(msp, (cx + 0.5 * bf_m, y_tos), (cx + 0.5 * l_top_drw, y_tos))

    # ۴ نبشی جان Lx در دو طرف جان تیر اصلی
    ang_w = max(80.0, float(g.get("leg_mm", 120.0) or 120.0) * sc)
    ang_h = max(120.0, d_c - (150.0 if alt == "ALT1" else 95.0) * sc)
    y_ang_mid = y_tos - 0.5 * d_c
    for sgn in (-1.0, 1.0):
        ax0 = (cx + 0.5 * tw_m) if sgn > 0 else (cx - 0.5 * tw_m - ang_w)
        _rect(msp, ax0, y_ang_mid - 0.5 * ang_h, ang_w, ang_h, "S-PLATE")

    # مسیر انتقال نیروی بال تحتانی
    if alt == "ALT1":
        seat_l_drw = max(260.0, 0.5 * bf_m + 150.0)
        t_seat_drw = max(14.0, float(g.get("seat_thk_mm", 12.0) or 12.0) * sc)
        y_st_bot = y_tos - d_c - t_seat_drw
        y_m_bot_in = y_tos - d_m + tf_m
        for sgn in (-1.0, 1.0):
            sx0 = (cx + 0.5 * tw_m) if sgn > 0 else (cx - 0.5 * tw_m - seat_l_drw)
            _rect(msp, sx0, y_st_bot, seat_l_drw, t_seat_drw, "S-PLATE")
            if y_st_bot > y_m_bot_in + 20.0:
                x_in = cx + sgn * 0.5 * tw_m
                x_top_out = cx + sgn * (0.5 * tw_m + seat_l_drw)
                x_bot_out = cx + sgn * (0.5 * bf_m - 12.0)
                msp.add_lwpolyline(
                    [(x_in, y_st_bot), (x_top_out, y_st_bot), (x_bot_out, y_m_bot_in), (x_in, y_m_bot_in)],
                    close=True,
                    dxfattribs={"layer": "S-PLATE"},
                )
        add_leader_callout(
            msp,
            pt_target=(cx - 0.5 * tw_m - 0.65 * seat_l_drw, y_st_bot),
            pt_knee=(cx - 580.0, y_st_bot - 140.0),
            shelf_len=-460.0,
            label=f"SEAT PL {int(g.get('seat_length_mm', 300))}x{int(g.get('seat_width_mm', 220))}x{int(g.get('seat_thk_mm', 10))}",
            text_h=24.0,
        )
        add_leader_callout(
            msp,
            pt_target=(cx + 0.5 * tw_m + 0.45 * seat_l_drw, 0.5 * (y_st_bot + y_m_bot_in)),
            pt_knee=(cx + 540.0, y_m_bot_in + 60.0),
            shelf_len=460.0,
            label=f"STIFFENER {int(g.get('n_stiff_per_side', 1))}xThk={int(g.get('stiff_thk_mm', 10))}mm",
            text_h=24.0,
        )
    else:
        t_bot_drw = max(18.0, float(g.get("bot_plate_thk_mm", 20.0) or 20.0) * sc)
        _rect(msp, cx - 0.5 * l_top_drw, y_tos - d_m - t_bot_drw, l_top_drw, t_bot_drw, "S-PLATE")
        _draw_weld_bead_line(msp, (cx - 0.5 * l_top_drw, y_tos - d_m), (cx - 0.5 * bf_m, y_tos - d_m))
        _draw_weld_bead_line(msp, (cx + 0.5 * bf_m, y_tos - d_m), (cx + 0.5 * l_top_drw, y_tos - d_m))
        add_leader_callout(
            msp,
            pt_target=(cx + 0.35 * l_top_drw, y_tos - d_m - t_bot_drw),
            pt_knee=(cx + 560.0, y_tos - d_m - 150.0),
            shelf_len=520.0,
            label=f"BOT PL (A'+{int(2*g.get('bot_plate_ext_mm',300))})x(B'-20)x{int(g.get('bot_plate_thk_mm',20))}",
            text_h=24.0,
        )

    # ابعاد و علائم جوش AWS مطابق دیتیل زاگرس
    add_linear_dim(msp, (cx - 0.5 * l_top_drw, y_tos + t_top_drw), (cx - 0.5 * bf_m, y_tos + t_top_drw), distance=110.0, angle=0.0, override_text=f"{int(g.get('top_plate_ext_mm', 300))}")
    add_linear_dim(msp, (cx - 0.5 * bf_m, y_tos + t_top_drw), (cx + 0.5 * bf_m, y_tos + t_top_drw), distance=110.0, angle=0.0, override_text="A'")
    add_linear_dim(msp, (cx + 0.5 * bf_m, y_tos + t_top_drw), (cx + 0.5 * l_top_drw, y_tos + t_top_drw), distance=110.0, angle=0.0, override_text=f"{int(g.get('top_plate_ext_mm', 300))}")
    add_linear_dim(msp, (cx - 0.5 * bf_m - seg_w + 80.0, y_tos - d_c), (cx - 0.5 * bf_m - seg_w + 80.0, y_tos), distance=-120.0, angle=90.0, override_text="B")

    add_leader_callout(
        msp,
        pt_target=(cx + 0.1 * bf_m, y_tos + t_top_drw),
        pt_knee=(cx + 420.0, y_tos + 210.0),
        shelf_len=580.0,
        label=f"PL (A'+{int(2*g.get('top_plate_ext_mm',300))})x(B'-20)x{int(g.get('top_plate_thk_mm',30))}",
        text_h=24.0,
    )
    add_leader_callout(
        msp,
        pt_target=(cx + 0.5 * tw_m + 0.5 * ang_w, y_ang_mid),
        pt_knee=(cx + 520.0, y_ang_mid + 20.0),
        shelf_len=520.0,
        label=f"4x {g.get('angle_name', 'L120x120x12')} (L=B-{'160' if alt=='ALT1' else '100'})",
        text_h=24.0,
    )
    _draw_aws_weld_symbol(
        msp,
        targets=[(cx - 0.5 * bf_m - 120.0, y_tos)],
        pt_knee=(cx - 560.0, y_tos + 145.0),
        shelf_len=-240.0,
        size_arrow=f"{int(g.get('aw_top_mm', 8))}",
        both_sides=True,
        tail_note=f"{dr.electrode_main if dr else 'E70'}",
    )
    _draw_aws_weld_symbol(
        msp,
        targets=[(cx - 0.5 * tw_m - ang_w, y_ang_mid + 30.0)],
        pt_knee=(cx - 540.0, y_ang_mid + 90.0),
        shelf_len=-240.0,
        size_arrow=f"{int(g.get('aw_angle_mm', 8))}",
        both_sides=True,
        tail_note=f"{dr.electrode_main if dr else 'E70'}",
    )
    add_text(
        msp,
        "SIDE ELEVATION (SC. 1:10)",
        cx,
        y_tos - d_m - 255.0,
        height=30.0,
        layer="S-TEXT-TITLE",
        align=TextEntityAlignment.MIDDLE_CENTER,
    )

    # ── ۳) پلان فوقانی و نکات اجرایی (پایین ستون چپ) ──────────────────────────
    y_plan_c = y_min + 1140.0
    bf_c_pl = min(280.0, max(150.0, float(g.get("b_prime_mm", 240.0) or 240.0))) * sc
    _rect(msp, cx - 0.5 * bf_m, y_plan_c - 300.0, bf_m, 600.0, "S-STEEL-SEC")
    add_text(msp, "MAIN GIRDER", cx, y_plan_c + 220.0, height=24.0, layer="S-TEXT-NOTE", align=TextEntityAlignment.MIDDLE_CENTER)
    _rect(msp, cx - 0.5 * bf_m - 600.0, y_plan_c - 0.5 * bf_c_pl, 600.0, bf_c_pl, "S-STEEL-MAIN")
    _rect(msp, cx + 0.5 * bf_m, y_plan_c - 0.5 * bf_c_pl, 600.0, bf_c_pl, "S-STEEL-MAIN")

    b_top_pl = bf_c_pl - 24.0
    _rect(msp, cx - 0.5 * l_top_drw, y_plan_c - 0.5 * b_top_pl, l_top_drw, b_top_pl, "S-PLATE")
    add_linear_dim(msp, (cx - 0.5 * l_top_drw, y_plan_c + 0.5 * b_top_pl), (cx - 0.5 * bf_m, y_plan_c + 0.5 * b_top_pl), distance=85.0, angle=0.0, override_text=f"{int(g.get('top_plate_ext_mm', 300))}")
    add_linear_dim(msp, (cx - 0.5 * bf_m, y_plan_c + 0.5 * b_top_pl), (cx + 0.5 * bf_m, y_plan_c + 0.5 * b_top_pl), distance=85.0, angle=0.0, override_text="A'")
    add_linear_dim(msp, (cx + 0.5 * bf_m, y_plan_c + 0.5 * b_top_pl), (cx + 0.5 * l_top_drw, y_plan_c + 0.5 * b_top_pl), distance=85.0, angle=0.0, override_text=f"{int(g.get('top_plate_ext_mm', 300))}")
    add_linear_dim(msp, (cx - 0.5 * l_top_drw, y_plan_c - 0.5 * b_top_pl), (cx - 0.5 * l_top_drw, y_plan_c + 0.5 * b_top_pl), distance=-85.0, angle=90.0, override_text="B'-20")
    add_text(msp, "TOP PLAN VIEW (SC. 1:10)", cx, y_plan_c - 360.0, height=28.0, layer="S-TEXT-TITLE", align=TextEntityAlignment.MIDDLE_CENTER)

    # کادر نکات اجرایی پایین
    nx, ny, nw, nh = x_min + 30.0, y_min + 40.0, col_w - 60.0, 620.0
    _rect(msp, nx, ny, nw, nh, "S-TABLE-BORDER")
    add_text(msp, "CONSTRUCTION NOTES (IRAN CODE 10 - 1401 / AISC 360 LRFD):", nx + 40.0, ny + nh - 65.0, height=28.0, layer="S-TEXT-TITLE")
    notes = [
        "1. MAIN GIRDER REMAINS CONTINUOUS; CROSSING BEAM IS SPLIT WITH 15mm GAP & R>=15mm COPE.",
        "2. ALL CONTINUITY PLATES & ANGLES: ST37 (Fy=240MPa) OR ST52 (Fy=360MPa) PER SCHEDULE.",
        "3. WELDING ELECTRODES: E7018 FOR FLANGE PLATES & WEB ANGLES; 100% VT + 20% MT/UT.",
        "4. ALT 2 WITH DEPTH DIFF 2..35mm: INSTALL FULL-WIDTH FILLER PLATES UNDER BOTTOM FLANGE.",
    ]
    for idx_n, nt in enumerate(notes):
        add_text(msp, nt, nx + 40.0, ny + nh - 155.0 - idx_n * 108.0, height=21.0, layer="S-TEXT-NOTE")


def build_continuous_beam_detail_sheets(
    mgr: A1SheetManager,
    continuous_summary: Any,
    sheet_code_prefix: str = "S-05C",
) -> int:
    """افزودن شیت‌های تفصیلی اتصال پیوسته تیر روی تیر (Alt 1 و Alt 2) به A1SheetManager."""
    if continuous_summary is None or not getattr(continuous_summary, "types", None):
        return 0

    log = get_logger("DXFContinuousBeams")
    sheets_added = 0

    by_alt: Dict[str, List[Any]] = {"ALT1": [], "ALT2": []}
    for grp in continuous_summary.types:
        am = str(getattr(grp, "alt_mode", "ALT1") or "ALT1").upper()
        by_alt.setdefault(am, []).append(grp)

    for alt_key, title_en in (
        ("ALT1", "CONTINUOUS BEAM-OVER-BEAM SPLICE DETAILS - ALT 1 (DIFF DEPTH)"),
        ("ALT2", "CONTINUOUS BEAM-OVER-BEAM SPLICE DETAILS - ALT 2 (EQUAL DEPTH)"),
    ):
        glist = by_alt.get(alt_key) or []
        if not glist:
            continue

        per_page = 24
        for p_idx in range(0, len(glist), per_page):
            chunk = glist[p_idx : p_idx + per_page]
            sheets_added += 1
            scode = f"{sheet_code_prefix}-{sheets_added:02d}"
            box = mgr.add_sheet(title_en, scode, scale_label="1:10 / N.T.S")
            msp = mgr.msp

            _draw_continuous_left_column(msp, alt_key, chunk[0], box)

            # خط جداکننده عمودی بین ستون چپ (دیتیل) و ستون راست (جدول Schedule)
            x_sep = box["x_min"] + 2980.0
            msp.add_line((x_sep, box["full_y_min"]), (x_sep, box["y_max"]), dxfattribs={"layer": "S-WELD-DIM"})

            tx0 = x_sep + 100.0
            headers = [
                "TYPE ID", "MAIN x CROSS", "ANG", "Mu/Vu",
                "TOP PLATE (mm)", "WEB ANGLES (4x)",
                "BOT SEAT+STIFF" if alt_key == "ALT1" else "BOT PLATE (+FIL)",
                "WELDS", "DCR", "QTY", "WT(kg)",
            ]
            # مجموع عرض ستون‌ها = 4720mm (کاملاً درون عرض آزاد 4850mm سمت راست شیت A1)
            col_ws = [380.0, 620.0, 200.0, 380.0, 620.0, 560.0, 640.0, 520.0, 240.0, 220.0, 260.0]
            rows: List[List[str]] = []
            for grp in chunk:
                dr = grp.design_result
                g = dr.geometry if dr else {}
                c = dr.calcs if dr else {}
                top_str = f"PL{int(g.get('top_plate_length_mm',0))}x{int(g.get('top_plate_width_mm',0))}x{int(g.get('top_plate_thk_mm',30))}"
                ang_str = f"{g.get('angle_name','L120x120x12')} L={int(g.get('angle_length_mm',0))}"
                if alt_key == "ALT1":
                    bot_str = f"PL{int(g.get('seat_length_mm',300))}x{int(g.get('seat_width_mm',200))}x{int(g.get('seat_thk_mm',10))}+{int(g.get('n_stiff_per_side',1))}xStf{int(g.get('stiff_thk_mm',10))}"
                    w_str = f"T:{int(g.get('aw_top_mm',8))} W:{int(g.get('aw_angle_mm',8))}/{int(g.get('aw_angle_sup_mm',10))} S:{int(g.get('aw_stiff_mm',8))}"
                else:
                    fil = int(round(float(g.get("filler_thk_mm", 0.0) or 0.0)))
                    bot_str = f"PL{int(g.get('bot_plate_length_mm',0))}x{int(g.get('bot_plate_width_mm',0))}x{int(g.get('bot_plate_thk_mm',20))}" + (f"+F{fil}" if fil >= 2 else "")
                    w_str = f"T:{int(g.get('aw_top_mm',8))} B:{int(g.get('aw_bot_mm',8))} W:{int(g.get('aw_angle_mm',8))}/{int(g.get('aw_angle_sup_mm',10))}"
                rows.append([
                    grp.type_id,
                    f"{grp.main_section} x {grp.cross_section}",
                    f"{dr.demand.angle_deg:.0f}d" if dr else "90d",
                    f"{grp.governing_mu_kNm:.0f}/{grp.governing_vu_kN:.0f}",
                    top_str,
                    ang_str,
                    bot_str,
                    w_str,
                    f"{dr.max_dcr:.2f}" if dr else "-",
                    str(len(grp.crossing_ids)),
                    f"{c.get('total_weight_kg', 0):.1f}",
                ])

            draw_cad_table(
                msp,
                x0=tx0,
                y_top=box["y_max"],
                title=f"CONTINUOUS BEAM SPLICE SCHEDULE - {alt_key} ({len(glist)} TYPES | {sum(len(x.crossing_ids) for x in glist)} CROSSINGS)",
                headers=headers,
                rows=rows,
                col_widths=col_ws,
                row_h=105.0,
                hdr_h=135.0,
                title_h=110.0,
                text_h=22.0,
            )

            # جدول مرجع استاندارد نبشی‌های جان Lx (مطابق شیت دیتیل برج زاگرس) پایین جدول Schedule
            ref_rows = [
                ["L 80x80x8", "IPE 300 / J-40 / J-50 ALL TYP."],
                ["L 120x120x12", "J-60 / J-70 ALL TYP."],
                ["L 150x150x15", "J-75 / J-80 / J-85 / J-90 / PG ALL TYP."],
            ]
            draw_cad_table(
                msp,
                x0=tx0,
                y_top=box["y_min"] + 780.0,
                title="STANDARD WEB SHEAR ANGLE TABLE (Lx)",
                headers=["ANGLE Lx", "CROSSING JOIST / PG SECTION"],
                rows=ref_rows,
                col_widths=[720.0, 1780.0],
                row_h=95.0,
                hdr_h=120.0,
                title_h=95.0,
                text_h=24.0,
            )

    log.info(f"تولید شیت‌های DXF اتصالات پیوسته تیر کامل شد: {sheets_added} شیت ({sheet_code_prefix})")
    return sheets_added


def export_continuous_beam_dxf(
    continuous_summary: Any,
    output_path: str | Path,
    project_name: str = "SteelConnPro_Project",
    consultant_name: str = "SteelConnPro Engineering",
) -> Tuple[Path, int]:
    """ذخیره مستقل فایل DXF شیت‌های اتصال پیوسته تیر روی تیر (Alt 1 & Alt 2)."""
    out_p = Path(output_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    with debug_step(f"تولید فایل DXF اتصال پیوسته تیر: {out_p.name}", "DXFContinuousBeams"):
        doc = create_standard_dxf_doc(units_mm=True)
        mgr = A1SheetManager(doc, scale=10.0, project_name=project_name, consultant_name=consultant_name)
        n_sh = build_continuous_beam_detail_sheets(mgr, continuous_summary, sheet_code_prefix="S-05C")
        doc.saveas(str(out_p))
    return out_p, n_sh
