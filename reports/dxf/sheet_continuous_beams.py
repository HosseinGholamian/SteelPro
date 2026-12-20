# -*- coding: utf-8 -*-
"""
reports/dxf/sheet_continuous_beams.py
تولید شیت‌های اجرایی AutoCAD (DXF — شیت A1، مقیاس 1:10، واحد mm) برای اتصالات پیوسته تیر روی تیر:
  - دیتیل Alt 1 (عمق متفاوت): ورق پیوستگی بال فوقانی + ۴ نبشی جان Lx + ورق افقی نشیمن + سخت‌کننده‌های عمودی ذوزنقه‌ای
  - دیتیل Alt 2 (هم‌عمق): ورق پیوستگی بال فوقانی + ورق پیوستگی بال تحتانی (+ Filler PL) + ۴ نبشی جان Lx
  - ستون چپ: ۱) ایزومتریک ۲.۵بعدی، ۲) نمای جانبی تفصیلی با علائم AWS جوش و ابعاد، ۳) پلان فوقانی و نکات اجرایی
  - ستون راست: جدول کامل تیپ‌های ساخت کارگاهی (Schedule) + جدول مرجع نبشی‌های جان Lx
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


def _draw_iso_continuous(msp, ox: float, oy: float, alt_mode: str, grp: Any, scale: float = 0.62) -> None:
    """ترسیم نمای ایزومتریک ۲.۵بعدی (۳۰ درجه استاندارد اتوکد) برای اتصال پیوسته تیر (Alt 1 یا Alt 2)."""
    dr = grp.design_result
    g = dr.geometry if dr else {}
    alt = (alt_mode or "ALT1").upper()

    d_m = min(900.0, max(420.0, float(g.get("main_d_mm", 900.0) or 900.0))) * scale
    bf_m = min(400.0, max(220.0, float(g.get("a_prime_mm", 320.0) or 320.0))) * scale
    tf_m = max(14.0, 22.0 * scale)
    tw_m = max(10.0, 14.0 * scale)
    len_m = 1350.0 * scale

    d_c = (d_m if alt == "ALT2" else min(d_m * 0.66, max(260.0, float(g.get("cross_d_mm", 550.0) or 550.0)) * scale))
    bf_c = min(280.0, max(140.0, float(g.get("b_prime_mm", 220.0) or 220.0))) * scale
    tf_c = max(11.0, 16.0 * scale)
    tw_c = max(8.0, 10.0 * scale)
    seg_c = 540.0 * scale
    gap = 12.0 * scale

    z_top = d_m
    # ۱) تیر اصلی یکسره (در راستای محور Y ایزومتریک)
    draw_iso_box(msp, ox, oy, -0.5 * bf_m, -0.5 * len_m, 0.0, bf_m, len_m, tf_m, layer="S-BEAM-MAIN")
    draw_iso_box(msp, ox, oy, -0.5 * tw_m, -0.5 * len_m, tf_m, tw_m, len_m, d_m - 2.0 * tf_m, layer="S-BEAM-MAIN")
    draw_iso_box(msp, ox, oy, -0.5 * bf_m, -0.5 * len_m, z_top - tf_m, bf_m, len_m, tf_m, layer="S-BEAM-MAIN")

    # ۲) دو قطعه تیر عبوری (در راستای -X و +X)
    x0_l = -0.5 * bf_m - seg_c
    x0_r = +0.5 * bf_m
    for x0_s in (x0_l, x0_r):
        draw_iso_box(msp, ox, oy, x0_s, -0.5 * bf_c, z_top - d_c, seg_c, bf_c, tf_c, layer="S-BEAM-SEC")
        draw_iso_box(msp, ox, oy, x0_s, -0.5 * tw_c, z_top - d_c + tf_c, seg_c, tw_c, max(30.0, d_c - 2.0 * tf_c), layer="S-BEAM-SEC")
        draw_iso_box(msp, ox, oy, x0_s, -0.5 * bf_c, z_top - tf_c, seg_c, bf_c, tf_c, layer="S-BEAM-SEC")

    # ۳) ورق پیوستگی بال فوقانی PL (A' + 2Lw) × (B' - 20) × t_top
    lw = 300.0 * scale
    l_top = bf_m + 2.0 * lw
    w_top = max(80.0, bf_c - 18.0 * scale)
    t_top = max(14.0, float(g.get("top_plate_thk_mm", 30.0) or 30.0) * scale)
    draw_iso_box(msp, ox, oy, -0.5 * l_top, -0.5 * w_top, z_top, l_top, w_top, t_top, layer="S-CONN-PLATE")

    # ۴) ورق/نشیمن تحتانی
    if alt == "ALT1":
        s_len = 280.0 * scale
        s_w = bf_c + 16.0 * scale
        t_st = max(10.0, 12.0 * scale)
        z_seat = z_top - d_c - t_st
        draw_iso_box(msp, ox, oy, 0.5 * tw_m, -0.5 * s_w, z_seat, s_len, s_w, t_st, layer="S-CONN-PLATE")
        draw_iso_box(msp, ox, oy, -0.5 * tw_m - s_len, -0.5 * s_w, z_seat, s_len, s_w, t_st, layer="S-CONN-PLATE")
        # سخت‌کننده عمودی
        h_stf = max(40.0, z_seat - tf_m)
        draw_iso_box(msp, ox, oy, 0.5 * tw_m, -6.0 * scale, tf_m, s_len * 0.72, 12.0 * scale, h_stf, layer="S-STIFF")
    else:
        t_bot = max(12.0, float(g.get("bot_plate_thk_mm", 20.0) or 20.0) * scale)
        draw_iso_box(msp, ox, oy, -0.5 * l_top, -0.5 * w_top, -t_bot, l_top, w_top, t_bot, layer="S-CONN-PLATE")

    # برچسب‌های راهنما روی ایزومتریک
    p_top = iso_pt(ox, oy, 0.0, 0.0, z_top + t_top)
    add_leader_callout(
        msp, p_top, (p_top[0] + 220.0, p_top[1] + 150.0),
        f"TOP PL ({int(g.get('top_plate_length_mm', 900))}x{int(g.get('top_plate_width_mm', 200))}x{int(g.get('top_plate_thk_mm', 30))})",
        text_h=34.0,
    )
    p_mg = iso_pt(ox, oy, 0.0, -0.45 * len_m, z_top)
    add_leader_callout(
        msp, p_mg, (p_mg[0] - 260.0, p_mg[1] + 110.0),
        "MAIN GIRDER (CONTINUOUS)",
        text_h=32.0,
    )
    if alt == "ALT1":
        p_bt = iso_pt(ox, oy, 0.5 * tw_m + 180.0 * scale, 0.0, z_top - d_c - 15.0 * scale)
        add_leader_callout(
            msp, p_bt, (p_bt[0] + 260.0, p_bt[1] - 110.0),
            f"SEAT PL + STIFFENER (ALT 1)",
            text_h=32.0,
        )
    else:
        p_bt = iso_pt(ox, oy, 0.25 * l_top, 0.0, -10.0 * scale)
        add_leader_callout(
            msp, p_bt, (p_bt[0] + 260.0, p_bt[1] - 90.0),
            f"BOT PL ({int(g.get('bot_plate_length_mm', 900))}x{int(g.get('bot_plate_width_mm', 200))}x{int(g.get('bot_plate_thk_mm', 20))})",
            text_h=32.0,
        )


def _draw_continuous_left_column(msp, alt_mode: str, rep_grp: Any, box: Dict[str, float]) -> None:
    """ترسیم ۳ ناحیه مجزا در ستون چپ: ۱) ایزومتریک، ۲) نمای جانبی تفصیلی (SC 1:10)، ۳) پلان فوقانی و نکات اجرایی."""
    dr = rep_grp.design_result
    g = dr.geometry if dr else {}
    alt = (alt_mode or "ALT1").upper()

    x0 = box["x0"] + 60.0
    col_w = 3450.0
    cx = x0 + 0.50 * col_w

    # ── ۱) نمای ایزومتریک (بالا) ──────────────────────────────────────────────
    y_iso_base = box["y1"] - 1580.0
    add_detail_title(
        msp, cx, box["y1"] - 140.0,
        f"ISOMETRIC VIEW — CONTINUOUS BEAM SPLICE ({alt})",
        scale_text="NTS",
        text_h=56.0,
    )
    _draw_iso_continuous(msp, cx - 120.0, y_iso_base + 140.0, alt, rep_grp, scale=0.60)

    # ── ۲) نمای جانبی تفصیلی (وسط — مطابق دیتیل اتوکد زاگرس SC 1:10) ───────────
    y_elev_top = box["y1"] - 2100.0
    add_detail_title(
        msp, cx, y_elev_top + 220.0,
        f"TYPICAL ELEVATION — {rep_grp.type_id} ({'DIFF DEPTH ALT 1' if alt == 'ALT1' else 'EQUAL DEPTH ALT 2'})",
        scale_text="1:10",
        text_h=56.0,
    )

    sc = 1.05
    d_m = min(980.0, max(500.0, float(g.get("main_d_mm", 1000.0) or 1000.0))) * sc
    bf_m = min(460.0, max(240.0, float(g.get("a_prime_mm", 350.0) or 350.0))) * sc
    tf_m = max(18.0, 26.0 * sc)
    tw_m = max(14.0, 18.0 * sc)

    d_c = d_m if alt == "ALT2" else min(d_m * 0.65, max(300.0, float(g.get("cross_d_mm", 630.0) or 630.0)) * sc)
    tf_c = max(14.0, 20.0 * sc)
    gap = 18.0 * sc
    y_tos = y_elev_top - 180.0

    # مقطع برش‌خورده تیر اصلی (وسط شکل — عمود بر صفحه)
    _rect(msp, cx - 0.5 * bf_m, y_tos - tf_m, bf_m, tf_m, "S-BEAM-MAIN")
    add_rect_hatch(msp, cx - 0.5 * bf_m, y_tos - tf_m, bf_m, tf_m, pattern="ANSI31", scale=28.0)
    _rect(msp, cx - 0.5 * tw_m, y_tos - d_m + tf_m, tw_m, d_m - 2.0 * tf_m, "S-BEAM-MAIN")
    add_rect_hatch(msp, cx - 0.5 * tw_m, y_tos - d_m + tf_m, tw_m, d_m - 2.0 * tf_m, pattern="ANSI31", scale=28.0)
    _rect(msp, cx - 0.5 * bf_m, y_tos - d_m, bf_m, tf_m, "S-BEAM-MAIN")
    add_rect_hatch(msp, cx - 0.5 * bf_m, y_tos - d_m, bf_m, tf_m, pattern="ANSI31", scale=28.0)

    # دو تکه تیر عبوری در چپ و راست (با برش Cope بالا)
    seg_w = 1050.0
    cope_w = 0.5 * bf_m + 35.0
    cope_d = max(tf_m + 22.0, 46.0)
    for sgn in (-1.0, 1.0):
        x_web_in = cx + sgn * (0.5 * tw_m + gap)
        x_fl_in = cx + sgn * cope_w
        x_out = cx + sgn * (0.5 * bf_m + seg_w)
        # بال بالا (از بعد Cope تا لبه برش)
        xl0, xl1 = min(x_fl_in, x_out), max(x_fl_in, x_out)
        _rect(msp, xl0, y_tos - tf_c, xl1 - xl0, tf_c, "S-BEAM-SEC")
        # بال پایین (در Alt2 هم Cope می‌خورد)
        xb0_in = x_fl_in if alt == "ALT2" else x_web_in
        xb0, xb1 = min(xb0_in, x_out), max(xb0_in, x_out)
        _rect(msp, xb0, y_tos - d_c, xb1 - xb0, tf_c, "S-BEAM-SEC")
        # خط عمودی انتهای جان تیر عبوری
        y_wb_bot = (y_tos - d_c + cope_d) if alt == "ALT2" else (y_tos - d_c + tf_c)
        msp.add_line((x_web_in, y_tos - cope_d), (x_web_in, y_wb_bot), dxfattribs={"layer": "S-BEAM-SEC"})
        msp.add_line((x_web_in, y_tos - cope_d), (x_fl_in, y_tos - cope_d), dxfattribs={"layer": "S-BEAM-SEC"})
        if alt == "ALT2":
            msp.add_line((x_web_in, y_wb_bot), (x_fl_in, y_wb_bot), dxfattribs={"layer": "S-BEAM-SEC"})
        _draw_break_line(msp, x_out, y_tos - d_c - 40.0, x_out, y_tos + 40.0)

    # ورق پیوستگی بال فوقانی: PL (A' + 2*Lw) × (B' - 20) × t_top
    lw_drw = 340.0
    t_top_drw = max(24.0, float(g.get("top_plate_thk_mm", 30.0) or 30.0) * sc)
    l_top_drw = bf_m + 2.0 * lw_drw
    _rect(msp, cx - 0.5 * l_top_drw, y_tos, l_top_drw, t_top_drw, "S-CONN-PLATE")
    _draw_weld_bead_line(msp, cx - 0.5 * l_top_drw, y_tos, cx - 0.5 * bf_m, y_tos)
    _draw_weld_bead_line(msp, cx + 0.5 * bf_m, y_tos, cx + 0.5 * l_top_drw, y_tos)

    # ۴ نبشی جان Lx (نمایش در دو طرف جان تیر اصلی)
    ang_w = max(90.0, float(g.get("leg_mm", 120.0) or 120.0) * sc)
    ang_h = max(140.0, d_c - (160.0 if alt == "ALT1" else 100.0) * sc)
    y_ang_mid = y_tos - 0.5 * d_c
    for sgn in (-1.0, 1.0):
        ax0 = (cx + 0.5 * tw_m) if sgn > 0 else (cx - 0.5 * tw_m - ang_w)
        _rect(msp, ax0, y_ang_mid - 0.5 * ang_h, ang_w, ang_h, "S-CONN-ANGLE")

    # مسیر بال تحتانی
    if alt == "ALT1":
        seat_l_drw = max(320.0, 0.5 * bf_m + 180.0)
        t_seat_drw = max(16.0, float(g.get("seat_thk_mm", 12.0) or 12.0) * sc)
        y_st_bot = y_tos - d_c - t_seat_drw
        y_m_bot_in = y_tos - d_m + tf_m
        for sgn in (-1.0, 1.0):
            sx0 = (cx + 0.5 * tw_m) if sgn > 0 else (cx - 0.5 * tw_m - seat_l_drw)
            _rect(msp, sx0, y_st_bot, seat_l_drw, t_seat_drw, "S-CONN-PLATE")
            # سخت‌کننده عمودی ذوزنقه‌ای
            x_in = cx + sgn * 0.5 * tw_m
            x_top_out = cx + sgn * (0.5 * tw_m + seat_l_drw)
            x_bot_out = cx + sgn * (0.5 * bf_m - 15.0)
            msp.add_lwpolyline(
                [(x_in, y_st_bot), (x_top_out, y_st_bot), (x_bot_out, y_m_bot_in), (x_in, y_m_bot_in)],
                close=True, dxfattribs={"layer": "S-STIFF"},
            )
        add_leader_callout(
            msp, (cx - 0.5 * tw_m - 0.7 * seat_l_drw, y_st_bot),
            (cx - 1080.0, y_st_bot - 160.0),
            f"PL {int(g.get('seat_length_mm', 300))}x{int(g.get('seat_width_mm', 220))}x{int(g.get('seat_thk_mm', 10))}",
            text_h=34.0,
        )
        add_leader_callout(
            msp, (cx + 0.5 * tw_m + 0.45 * seat_l_drw, 0.5 * (y_st_bot + y_m_bot_in)),
            (cx + 950.0, y_m_bot_in + 80.0),
            f"STIFFENER {int(g.get('n_stiff_per_side', 1))}xThk={int(g.get('stiff_thk_mm', 10))}mm",
            text_h=34.0,
        )
    else:
        t_bot_drw = max(20.0, float(g.get("bot_plate_thk_mm", 20.0) or 20.0) * sc)
        _rect(msp, cx - 0.5 * l_top_drw, y_tos - d_m - t_bot_drw, l_top_drw, t_bot_drw, "S-CONN-PLATE")
        _draw_weld_bead_line(msp, cx - 0.5 * l_top_drw, y_tos - d_m, cx - 0.5 * bf_m, y_tos - d_m)
        _draw_weld_bead_line(msp, cx + 0.5 * bf_m, y_tos - d_m, cx + 0.5 * l_top_drw, y_tos - d_m)
        add_leader_callout(
            msp, (cx + 0.4 * l_top_drw, y_tos - d_m - t_bot_drw),
            (cx + 880.0, y_tos - d_m - 180.0),
            f"BOT PL (A'+{int(2*g.get('bot_plate_ext_mm',300))})x(B'-20)x{int(g.get('bot_plate_thk_mm',20))}",
            text_h=34.0,
        )

    # ابعاد و علائم جوش AWS مطابق دیتیل زاگرس
    add_linear_dim(msp, (cx - 0.5 * l_top_drw, y_tos + t_top_drw), (cx - 0.5 * bf_m, y_tos + t_top_drw), offset=130.0, text_override=f"{int(g.get('top_plate_ext_mm', 300))}")
    add_linear_dim(msp, (cx - 0.5 * bf_m, y_tos + t_top_drw), (cx + 0.5 * bf_m, y_tos + t_top_drw), offset=130.0, text_override="A'")
    add_linear_dim(msp, (cx + 0.5 * bf_m, y_tos + t_top_drw), (cx + 0.5 * l_top_drw, y_tos + t_top_drw), offset=130.0, text_override=f"{int(g.get('top_plate_ext_mm', 300))}")
    add_linear_dim(msp, (cx - 0.5 * bf_m - seg_w + 80.0, y_tos - d_c), (cx - 0.5 * bf_m - seg_w + 80.0, y_tos), offset=-140.0, text_override="B")

    add_leader_callout(
        msp, (cx + 0.1 * bf_m, y_tos + t_top_drw),
        (cx + 760.0, y_tos + 210.0),
        f"PL (A'+{int(2*g.get('top_plate_ext_mm',300))})x(B'-20)x{int(g.get('top_plate_thk_mm',30))}",
        text_h=34.0,
    )
    add_leader_callout(
        msp, (cx + 0.5 * tw_m + 0.5 * ang_w, y_ang_mid),
        (cx + 880.0, y_ang_mid),
        f"4x {g.get('angle_name', 'L120x120x12')} (L=B-{'160' if alt=='ALT1' else '100'})",
        text_h=34.0,
    )
    _draw_aws_weld_symbol(
        msp, (cx - 0.5 * bf_m - 160.0, y_tos),
        (cx - 820.0, y_tos + 140.0),
        f"{dr.electrode_main if dr else 'E70'} a={int(g.get('aw_top_mm', 8))}",
        all_around=True,
    )
    _draw_aws_weld_symbol(
        msp, (cx - 0.5 * tw_m - ang_w, y_ang_mid + 30.0),
        (cx - 720.0, y_ang_mid + 80.0),
        f"{dr.electrode_main if dr else 'E70'} a={int(g.get('aw_angle_mm', 8))}",
    )

    # ── ۳) پلان فوقانی و نکات اجرایی (پایین ستون چپ) ──────────────────────────
    y_plan_c = box["y0"] + 920.0
    add_detail_title(
        msp, cx, y_plan_c + 470.0,
        "TOP PLAN VIEW (PL OVER MAIN GIRDER)",
        scale_text="1:10",
        text_h=52.0,
    )
    bf_c_pl = min(320.0, max(160.0, float(g.get("b_prime_mm", 250.0) or 250.0)))
    # تیر اصلی عمودی در پلان
    _rect(msp, cx - 0.5 * bf_m, y_plan_c - 340.0, bf_m, 680.0, "S-BEAM-MAIN")
    add_text(msp, "MAIN GIRDER (PG / JOIST)", (cx, y_plan_c + 240.0), height=34.0, layer="S-TEXT", align=TextEntityAlignment.MIDDLE_CENTER)
    # دو تکه تیر عبوری افقی
    _rect(msp, cx - 0.5 * bf_m - 680.0, y_plan_c - 0.5 * bf_c_pl, 680.0, bf_c_pl, "S-BEAM-SEC")
    _rect(msp, cx + 0.5 * bf_m, y_plan_c - 0.5 * bf_c_pl, 680.0, bf_c_pl, "S-BEAM-SEC")
    # ورق پیوستگی روی پلان (B'-20)
    b_top_pl = bf_c_pl - 32.0
    _rect(msp, cx - 0.5 * l_top_drw, y_plan_c - 0.5 * b_top_pl, l_top_drw, b_top_pl, "S-CONN-PLATE")
    add_linear_dim(msp, (cx - 0.5 * l_top_drw, y_plan_c + 0.5 * b_top_pl), (cx - 0.5 * bf_m, y_plan_c + 0.5 * b_top_pl), offset=95.0, text_override=f"{int(g.get('top_plate_ext_mm', 300))}")
    add_linear_dim(msp, (cx - 0.5 * bf_m, y_plan_c + 0.5 * b_top_pl), (cx + 0.5 * bf_m, y_plan_c + 0.5 * b_top_pl), offset=95.0, text_override="A'")
    add_linear_dim(msp, (cx + 0.5 * bf_m, y_plan_c + 0.5 * b_top_pl), (cx + 0.5 * l_top_drw, y_plan_c + 0.5 * b_top_pl), offset=95.0, text_override=f"{int(g.get('top_plate_ext_mm', 300))}")
    add_linear_dim(msp, (cx - 0.5 * l_top_drw, y_plan_c - 0.5 * b_top_pl), (cx - 0.5 * l_top_drw, y_plan_c + 0.5 * b_top_pl), offset=-95.0, text_override="B'-20")

    # کادر نکات اجرایی پایین
    y_nt = box["y0"] + 340.0
    add_text(msp, "CONSTRUCTION NOTES (IRAN CODE 10 - 1401 / AISC 360 LRFD):", (x0 + 40.0, y_nt), height=40.0, layer="S-TEXT")
    notes = [
        "1. MAIN GIRDER REMAINS CONTINUOUS; CROSSING BEAM IS SPLIT WITH 15mm ERECTION GAP & R>=15mm COPE.",
        "2. ALL CONTINUITY PLATES & ANGLES: ST37 (Fy=240MPa) OR ST52 (Fy=360MPa) PER SCHEDULE TABLE.",
        "3. WELDING ELECTRODES: E7018 FOR FLANGE CONTINUITY PLATES & WEB ANGLES; 100% VT + 20% MT/UT.",
        "4. ALT 2 WITH DEPTH DIFF 2..35mm: INSTALL FULL-WIDTH FILLER PLATES UNDER CROSSING BOTTOM FLANGE.",
    ]
    for idx_n, nt in enumerate(notes):
        add_text(msp, nt, (x0 + 40.0, y_nt - 58.0 * (idx_n + 1)), height=32.0, layer="S-TEXT")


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
        ("ALT1", "CONTINUOUS BEAM-OVER-BEAM SPLICE DETAILS — ALT 1 (DIFF DEPTH)"),
        ("ALT2", "CONTINUOUS BEAM-OVER-BEAM SPLICE DETAILS — ALT 2 (EQUAL DEPTH)"),
    ):
        glist = by_alt.get(alt_key) or []
        if not glist:
            continue

        # صفحه‌بندی جدول Schedule (حداکثر ۱۸ ردیف در هر شیت A1)
        per_page = 18
        for p_idx in range(0, len(glist), per_page):
            chunk = glist[p_idx : p_idx + per_page]
            sheets_added += 1
            scode = f"{sheet_code_prefix}-{sheets_added}"
            box = mgr.add_sheet(title_en, scode, scale_label="1:10")
            msp = mgr.msp

            _draw_continuous_left_column(msp, alt_key, chunk[0], box)

            # ستون راست: جدول تیپ‌های ساخت کارگاهی (Schedule)
            tx0 = box["x0"] + 3620.0
            ty0 = box["y1"] - 220.0
            add_text(msp, f"CONTINUOUS BEAM SPLICE SCHEDULE — {alt_key}", (tx0, ty0 + 80.0), height=52.0, layer="S-TEXT")

            headers = [
                "TYPE ID", "MAIN x CROSS", "ANG", "Mu/Vu",
                "TOP PLATE (mm)", "WEB ANGLES (4x)",
                "BOT SEAT+STIFF" if alt_key == "ALT1" else "BOT PLATE (+FIL)",
                "WELDS", "DCR", "QTY", "WT(kg)",
            ]
            col_ws = [310.0, 520.0, 180.0, 320.0, 540.0, 480.0, 540.0, 430.0, 190.0, 160.0, 210.0]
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

            draw_cad_table(msp, tx0, ty0, headers, rows, col_ws, row_h=120.0, text_h=30.0)

            # جدول مرجع استاندارد نبشی‌های جان Lx (مطابق شیت دیتیل برج زاگرس) پایین جدول Schedule
            y_ref = box["y0"] + 1320.0
            add_text(msp, "STANDARD WEB SHEAR ANGLE TABLE (Lx):", (tx0, y_ref + 70.0), height=44.0, layer="S-TEXT")
            ref_rows = [
                ["L 80x80x8", "IPE 300 / J-40 / J-50 ALL TYP."],
                ["L 120x120x12", "J-60 / J-70 ALL TYP."],
                ["L 150x150x15", "J-75 / J-80 / J-85 / J-90 / PG ALL TYP."],
            ]
            draw_cad_table(msp, tx0, y_ref, ["ANGLE Lx", "CROSSING JOIST / PG SECTION"], ref_rows, [620.0, 1480.0], row_h=105.0, text_h=32.0)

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
        mgr = A1SheetManager(doc, project_name=project_name, consultant_name=consultant_name)
        n_sh = build_continuous_beam_detail_sheets(mgr, continuous_summary, sheet_code_prefix="S-05C")
        doc.saveas(str(out_p))
    return out_p, n_sh
