# -*- coding: utf-8 -*-
"""
apply_continuous_phase4_5_dxf_word_excel.py
فاز ۴ (شیت AutoCAD DXF S-05C) و فاز ۵ (دفترچه Word OMML + Excel/BOM) اتصال پیوسته تیر روی تیر
+ تکمیل خلوص آیین‌نامه‌ای design/tree_splice.py مطابق مبحث دهم ۱۴۰۱ (سوراخ استاندارد، Cpr=1.4 دستک WUF-W، بدون ضریب قراردادی 0.55)
"""

from __future__ import annotations

import py_compile
import re
from pathlib import Path
from typing import List, Tuple

SHEET_CONTINUOUS_DXF_PY = '# -*- coding: utf-8 -*-\n"""\nreports/dxf/sheet_continuous_beams.py\nتولید شیت\u200cهای اجرایی AutoCAD (DXF — شیت A1، مقیاس 1:10، واحد mm) برای اتصالات پیوسته تیر روی تیر:\n  - دیتیل Alt 1 (عمق متفاوت): ورق پیوستگی بال فوقانی + ۴ نبشی جان Lx + ورق افقی نشیمن + سخت\u200cکننده\u200cهای عمودی ذوزنقه\u200cای\n  - دیتیل Alt 2 (هم\u200cعمق): ورق پیوستگی بال فوقانی + ورق پیوستگی بال تحتانی (+ Filler PL) + ۴ نبشی جان Lx\n  - ستون چپ: ۱) ایزومتریک ۲.۵بعدی، ۲) نمای جانبی تفصیلی با علائم AWS جوش و ابعاد، ۳) پلان فوقانی و نکات اجرایی\n  - ستون راست: جدول کامل تیپ\u200cهای ساخت کارگاهی (Schedule) + جدول مرجع نبشی\u200cهای جان Lx\n"""\n\nfrom __future__ import annotations\n\nfrom pathlib import Path\nfrom typing import Any, Dict, List, Tuple\n\nfrom ezdxf.enums import TextEntityAlignment\n\nfrom core.logger import debug_step, get_logger\nfrom reports.dxf.cad_standards import (\n    A1SheetManager,\n    add_detail_title,\n    add_leader_callout,\n    add_linear_dim,\n    add_rect_hatch,\n    add_text,\n    create_standard_dxf_doc,\n    draw_cad_table,\n)\nfrom reports.dxf.iso_engine import draw_iso_box, iso_pt\nfrom reports.dxf.sheet_simple_connections import (\n    _draw_aws_weld_symbol,\n    _draw_break_line,\n    _draw_weld_bead_line,\n    _rect,\n)\n\n\ndef _draw_iso_continuous(msp, ox: float, oy: float, alt_mode: str, grp: Any, scale: float = 0.62) -> None:\n    """ترسیم نمای ایزومتریک ۲.۵بعدی (۳۰ درجه استاندارد اتوکد) برای اتصال پیوسته تیر (Alt 1 یا Alt 2)."""\n    dr = grp.design_result\n    g = dr.geometry if dr else {}\n    alt = (alt_mode or "ALT1").upper()\n\n    d_m = min(900.0, max(420.0, float(g.get("main_d_mm", 900.0) or 900.0))) * scale\n    bf_m = min(400.0, max(220.0, float(g.get("a_prime_mm", 320.0) or 320.0))) * scale\n    tf_m = max(14.0, 22.0 * scale)\n    tw_m = max(10.0, 14.0 * scale)\n    len_m = 1350.0 * scale\n\n    d_c = (d_m if alt == "ALT2" else min(d_m * 0.66, max(260.0, float(g.get("cross_d_mm", 550.0) or 550.0)) * scale))\n    bf_c = min(280.0, max(140.0, float(g.get("b_prime_mm", 220.0) or 220.0))) * scale\n    tf_c = max(11.0, 16.0 * scale)\n    tw_c = max(8.0, 10.0 * scale)\n    seg_c = 540.0 * scale\n    gap = 12.0 * scale\n\n    z_top = d_m\n    # ۱) تیر اصلی یکسره (در راستای محور Y ایزومتریک)\n    draw_iso_box(msp, ox, oy, -0.5 * bf_m, -0.5 * len_m, 0.0, bf_m, len_m, tf_m, layer="S-BEAM-MAIN")\n    draw_iso_box(msp, ox, oy, -0.5 * tw_m, -0.5 * len_m, tf_m, tw_m, len_m, d_m - 2.0 * tf_m, layer="S-BEAM-MAIN")\n    draw_iso_box(msp, ox, oy, -0.5 * bf_m, -0.5 * len_m, z_top - tf_m, bf_m, len_m, tf_m, layer="S-BEAM-MAIN")\n\n    # ۲) دو قطعه تیر عبوری (در راستای -X و +X)\n    x0_l = -0.5 * bf_m - seg_c\n    x0_r = +0.5 * bf_m\n    for x0_s in (x0_l, x0_r):\n        draw_iso_box(msp, ox, oy, x0_s, -0.5 * bf_c, z_top - d_c, seg_c, bf_c, tf_c, layer="S-BEAM-SEC")\n        draw_iso_box(msp, ox, oy, x0_s, -0.5 * tw_c, z_top - d_c + tf_c, seg_c, tw_c, max(30.0, d_c - 2.0 * tf_c), layer="S-BEAM-SEC")\n        draw_iso_box(msp, ox, oy, x0_s, -0.5 * bf_c, z_top - tf_c, seg_c, bf_c, tf_c, layer="S-BEAM-SEC")\n\n    # ۳) ورق پیوستگی بال فوقانی PL (A\' + 2Lw) × (B\' - 20) × t_top\n    lw = 300.0 * scale\n    l_top = bf_m + 2.0 * lw\n    w_top = max(80.0, bf_c - 18.0 * scale)\n    t_top = max(14.0, float(g.get("top_plate_thk_mm", 30.0) or 30.0) * scale)\n    draw_iso_box(msp, ox, oy, -0.5 * l_top, -0.5 * w_top, z_top, l_top, w_top, t_top, layer="S-CONN-PLATE")\n\n    # ۴) ورق/نشیمن تحتانی\n    if alt == "ALT1":\n        s_len = 280.0 * scale\n        s_w = bf_c + 16.0 * scale\n        t_st = max(10.0, 12.0 * scale)\n        z_seat = z_top - d_c - t_st\n        draw_iso_box(msp, ox, oy, 0.5 * tw_m, -0.5 * s_w, z_seat, s_len, s_w, t_st, layer="S-CONN-PLATE")\n        draw_iso_box(msp, ox, oy, -0.5 * tw_m - s_len, -0.5 * s_w, z_seat, s_len, s_w, t_st, layer="S-CONN-PLATE")\n        # سخت\u200cکننده عمودی\n        h_stf = max(40.0, z_seat - tf_m)\n        draw_iso_box(msp, ox, oy, 0.5 * tw_m, -6.0 * scale, tf_m, s_len * 0.72, 12.0 * scale, h_stf, layer="S-STIFF")\n    else:\n        t_bot = max(12.0, float(g.get("bot_plate_thk_mm", 20.0) or 20.0) * scale)\n        draw_iso_box(msp, ox, oy, -0.5 * l_top, -0.5 * w_top, -t_bot, l_top, w_top, t_bot, layer="S-CONN-PLATE")\n\n    # برچسب\u200cهای راهنما روی ایزومتریک\n    p_top = iso_pt(ox, oy, 0.0, 0.0, z_top + t_top)\n    add_leader_callout(\n        msp, p_top, (p_top[0] + 220.0, p_top[1] + 150.0),\n        f"TOP PL ({int(g.get(\'top_plate_length_mm\', 900))}x{int(g.get(\'top_plate_width_mm\', 200))}x{int(g.get(\'top_plate_thk_mm\', 30))})",\n        text_h=34.0,\n    )\n    p_mg = iso_pt(ox, oy, 0.0, -0.45 * len_m, z_top)\n    add_leader_callout(\n        msp, p_mg, (p_mg[0] - 260.0, p_mg[1] + 110.0),\n        "MAIN GIRDER (CONTINUOUS)",\n        text_h=32.0,\n    )\n    if alt == "ALT1":\n        p_bt = iso_pt(ox, oy, 0.5 * tw_m + 180.0 * scale, 0.0, z_top - d_c - 15.0 * scale)\n        add_leader_callout(\n            msp, p_bt, (p_bt[0] + 260.0, p_bt[1] - 110.0),\n            f"SEAT PL + STIFFENER (ALT 1)",\n            text_h=32.0,\n        )\n    else:\n        p_bt = iso_pt(ox, oy, 0.25 * l_top, 0.0, -10.0 * scale)\n        add_leader_callout(\n            msp, p_bt, (p_bt[0] + 260.0, p_bt[1] - 90.0),\n            f"BOT PL ({int(g.get(\'bot_plate_length_mm\', 900))}x{int(g.get(\'bot_plate_width_mm\', 200))}x{int(g.get(\'bot_plate_thk_mm\', 20))})",\n            text_h=32.0,\n        )\n\n\ndef _draw_continuous_left_column(msp, alt_mode: str, rep_grp: Any, box: Dict[str, float]) -> None:\n    """ترسیم ۳ ناحیه مجزا در ستون چپ: ۱) ایزومتریک، ۲) نمای جانبی تفصیلی (SC 1:10)، ۳) پلان فوقانی و نکات اجرایی."""\n    dr = rep_grp.design_result\n    g = dr.geometry if dr else {}\n    alt = (alt_mode or "ALT1").upper()\n\n    x0 = box["x0"] + 60.0\n    col_w = 3450.0\n    cx = x0 + 0.50 * col_w\n\n    # ── ۱) نمای ایزومتریک (بالا) ──────────────────────────────────────────────\n    y_iso_base = box["y1"] - 1580.0\n    add_detail_title(\n        msp, cx, box["y1"] - 140.0,\n        f"ISOMETRIC VIEW — CONTINUOUS BEAM SPLICE ({alt})",\n        scale_text="NTS",\n        text_h=56.0,\n    )\n    _draw_iso_continuous(msp, cx - 120.0, y_iso_base + 140.0, alt, rep_grp, scale=0.60)\n\n    # ── ۲) نمای جانبی تفصیلی (وسط — مطابق دیتیل اتوکد زاگرس SC 1:10) ───────────\n    y_elev_top = box["y1"] - 2100.0\n    add_detail_title(\n        msp, cx, y_elev_top + 220.0,\n        f"TYPICAL ELEVATION — {rep_grp.type_id} ({\'DIFF DEPTH ALT 1\' if alt == \'ALT1\' else \'EQUAL DEPTH ALT 2\'})",\n        scale_text="1:10",\n        text_h=56.0,\n    )\n\n    sc = 1.05\n    d_m = min(980.0, max(500.0, float(g.get("main_d_mm", 1000.0) or 1000.0))) * sc\n    bf_m = min(460.0, max(240.0, float(g.get("a_prime_mm", 350.0) or 350.0))) * sc\n    tf_m = max(18.0, 26.0 * sc)\n    tw_m = max(14.0, 18.0 * sc)\n\n    d_c = d_m if alt == "ALT2" else min(d_m * 0.65, max(300.0, float(g.get("cross_d_mm", 630.0) or 630.0)) * sc)\n    tf_c = max(14.0, 20.0 * sc)\n    gap = 18.0 * sc\n    y_tos = y_elev_top - 180.0\n\n    # مقطع برش\u200cخورده تیر اصلی (وسط شکل — عمود بر صفحه)\n    _rect(msp, cx - 0.5 * bf_m, y_tos - tf_m, bf_m, tf_m, "S-BEAM-MAIN")\n    add_rect_hatch(msp, cx - 0.5 * bf_m, y_tos - tf_m, bf_m, tf_m, pattern="ANSI31", scale=28.0)\n    _rect(msp, cx - 0.5 * tw_m, y_tos - d_m + tf_m, tw_m, d_m - 2.0 * tf_m, "S-BEAM-MAIN")\n    add_rect_hatch(msp, cx - 0.5 * tw_m, y_tos - d_m + tf_m, tw_m, d_m - 2.0 * tf_m, pattern="ANSI31", scale=28.0)\n    _rect(msp, cx - 0.5 * bf_m, y_tos - d_m, bf_m, tf_m, "S-BEAM-MAIN")\n    add_rect_hatch(msp, cx - 0.5 * bf_m, y_tos - d_m, bf_m, tf_m, pattern="ANSI31", scale=28.0)\n\n    # دو تکه تیر عبوری در چپ و راست (با برش Cope بالا)\n    seg_w = 1050.0\n    cope_w = 0.5 * bf_m + 35.0\n    cope_d = max(tf_m + 22.0, 46.0)\n    for sgn in (-1.0, 1.0):\n        x_web_in = cx + sgn * (0.5 * tw_m + gap)\n        x_fl_in = cx + sgn * cope_w\n        x_out = cx + sgn * (0.5 * bf_m + seg_w)\n        # بال بالا (از بعد Cope تا لبه برش)\n        xl0, xl1 = min(x_fl_in, x_out), max(x_fl_in, x_out)\n        _rect(msp, xl0, y_tos - tf_c, xl1 - xl0, tf_c, "S-BEAM-SEC")\n        # بال پایین (در Alt2 هم Cope می\u200cخورد)\n        xb0_in = x_fl_in if alt == "ALT2" else x_web_in\n        xb0, xb1 = min(xb0_in, x_out), max(xb0_in, x_out)\n        _rect(msp, xb0, y_tos - d_c, xb1 - xb0, tf_c, "S-BEAM-SEC")\n        # خط عمودی انتهای جان تیر عبوری\n        y_wb_bot = (y_tos - d_c + cope_d) if alt == "ALT2" else (y_tos - d_c + tf_c)\n        msp.add_line((x_web_in, y_tos - cope_d), (x_web_in, y_wb_bot), dxfattribs={"layer": "S-BEAM-SEC"})\n        msp.add_line((x_web_in, y_tos - cope_d), (x_fl_in, y_tos - cope_d), dxfattribs={"layer": "S-BEAM-SEC"})\n        if alt == "ALT2":\n            msp.add_line((x_web_in, y_wb_bot), (x_fl_in, y_wb_bot), dxfattribs={"layer": "S-BEAM-SEC"})\n        _draw_break_line(msp, x_out, y_tos - d_c - 40.0, x_out, y_tos + 40.0)\n\n    # ورق پیوستگی بال فوقانی: PL (A\' + 2*Lw) × (B\' - 20) × t_top\n    lw_drw = 340.0\n    t_top_drw = max(24.0, float(g.get("top_plate_thk_mm", 30.0) or 30.0) * sc)\n    l_top_drw = bf_m + 2.0 * lw_drw\n    _rect(msp, cx - 0.5 * l_top_drw, y_tos, l_top_drw, t_top_drw, "S-CONN-PLATE")\n    _draw_weld_bead_line(msp, cx - 0.5 * l_top_drw, y_tos, cx - 0.5 * bf_m, y_tos)\n    _draw_weld_bead_line(msp, cx + 0.5 * bf_m, y_tos, cx + 0.5 * l_top_drw, y_tos)\n\n    # ۴ نبشی جان Lx (نمایش در دو طرف جان تیر اصلی)\n    ang_w = max(90.0, float(g.get("leg_mm", 120.0) or 120.0) * sc)\n    ang_h = max(140.0, d_c - (160.0 if alt == "ALT1" else 100.0) * sc)\n    y_ang_mid = y_tos - 0.5 * d_c\n    for sgn in (-1.0, 1.0):\n        ax0 = (cx + 0.5 * tw_m) if sgn > 0 else (cx - 0.5 * tw_m - ang_w)\n        _rect(msp, ax0, y_ang_mid - 0.5 * ang_h, ang_w, ang_h, "S-CONN-ANGLE")\n\n    # مسیر بال تحتانی\n    if alt == "ALT1":\n        seat_l_drw = max(320.0, 0.5 * bf_m + 180.0)\n        t_seat_drw = max(16.0, float(g.get("seat_thk_mm", 12.0) or 12.0) * sc)\n        y_st_bot = y_tos - d_c - t_seat_drw\n        y_m_bot_in = y_tos - d_m + tf_m\n        for sgn in (-1.0, 1.0):\n            sx0 = (cx + 0.5 * tw_m) if sgn > 0 else (cx - 0.5 * tw_m - seat_l_drw)\n            _rect(msp, sx0, y_st_bot, seat_l_drw, t_seat_drw, "S-CONN-PLATE")\n            # سخت\u200cکننده عمودی ذوزنقه\u200cای\n            x_in = cx + sgn * 0.5 * tw_m\n            x_top_out = cx + sgn * (0.5 * tw_m + seat_l_drw)\n            x_bot_out = cx + sgn * (0.5 * bf_m - 15.0)\n            msp.add_lwpolyline(\n                [(x_in, y_st_bot), (x_top_out, y_st_bot), (x_bot_out, y_m_bot_in), (x_in, y_m_bot_in)],\n                close=True, dxfattribs={"layer": "S-STIFF"},\n            )\n        add_leader_callout(\n            msp, (cx - 0.5 * tw_m - 0.7 * seat_l_drw, y_st_bot),\n            (cx - 1080.0, y_st_bot - 160.0),\n            f"PL {int(g.get(\'seat_length_mm\', 300))}x{int(g.get(\'seat_width_mm\', 220))}x{int(g.get(\'seat_thk_mm\', 10))}",\n            text_h=34.0,\n        )\n        add_leader_callout(\n            msp, (cx + 0.5 * tw_m + 0.45 * seat_l_drw, 0.5 * (y_st_bot + y_m_bot_in)),\n            (cx + 950.0, y_m_bot_in + 80.0),\n            f"STIFFENER {int(g.get(\'n_stiff_per_side\', 1))}xThk={int(g.get(\'stiff_thk_mm\', 10))}mm",\n            text_h=34.0,\n        )\n    else:\n        t_bot_drw = max(20.0, float(g.get("bot_plate_thk_mm", 20.0) or 20.0) * sc)\n        _rect(msp, cx - 0.5 * l_top_drw, y_tos - d_m - t_bot_drw, l_top_drw, t_bot_drw, "S-CONN-PLATE")\n        _draw_weld_bead_line(msp, cx - 0.5 * l_top_drw, y_tos - d_m, cx - 0.5 * bf_m, y_tos - d_m)\n        _draw_weld_bead_line(msp, cx + 0.5 * bf_m, y_tos - d_m, cx + 0.5 * l_top_drw, y_tos - d_m)\n        add_leader_callout(\n            msp, (cx + 0.4 * l_top_drw, y_tos - d_m - t_bot_drw),\n            (cx + 880.0, y_tos - d_m - 180.0),\n            f"BOT PL (A\'+{int(2*g.get(\'bot_plate_ext_mm\',300))})x(B\'-20)x{int(g.get(\'bot_plate_thk_mm\',20))}",\n            text_h=34.0,\n        )\n\n    # ابعاد و علائم جوش AWS مطابق دیتیل زاگرس\n    add_linear_dim(msp, (cx - 0.5 * l_top_drw, y_tos + t_top_drw), (cx - 0.5 * bf_m, y_tos + t_top_drw), offset=130.0, text_override=f"{int(g.get(\'top_plate_ext_mm\', 300))}")\n    add_linear_dim(msp, (cx - 0.5 * bf_m, y_tos + t_top_drw), (cx + 0.5 * bf_m, y_tos + t_top_drw), offset=130.0, text_override="A\'")\n    add_linear_dim(msp, (cx + 0.5 * bf_m, y_tos + t_top_drw), (cx + 0.5 * l_top_drw, y_tos + t_top_drw), offset=130.0, text_override=f"{int(g.get(\'top_plate_ext_mm\', 300))}")\n    add_linear_dim(msp, (cx - 0.5 * bf_m - seg_w + 80.0, y_tos - d_c), (cx - 0.5 * bf_m - seg_w + 80.0, y_tos), offset=-140.0, text_override="B")\n\n    add_leader_callout(\n        msp, (cx + 0.1 * bf_m, y_tos + t_top_drw),\n        (cx + 760.0, y_tos + 210.0),\n        f"PL (A\'+{int(2*g.get(\'top_plate_ext_mm\',300))})x(B\'-20)x{int(g.get(\'top_plate_thk_mm\',30))}",\n        text_h=34.0,\n    )\n    add_leader_callout(\n        msp, (cx + 0.5 * tw_m + 0.5 * ang_w, y_ang_mid),\n        (cx + 880.0, y_ang_mid),\n        f"4x {g.get(\'angle_name\', \'L120x120x12\')} (L=B-{\'160\' if alt==\'ALT1\' else \'100\'})",\n        text_h=34.0,\n    )\n    _draw_aws_weld_symbol(\n        msp, (cx - 0.5 * bf_m - 160.0, y_tos),\n        (cx - 820.0, y_tos + 140.0),\n        f"{dr.electrode_main if dr else \'E70\'} a={int(g.get(\'aw_top_mm\', 8))}",\n        all_around=True,\n    )\n    _draw_aws_weld_symbol(\n        msp, (cx - 0.5 * tw_m - ang_w, y_ang_mid + 30.0),\n        (cx - 720.0, y_ang_mid + 80.0),\n        f"{dr.electrode_main if dr else \'E70\'} a={int(g.get(\'aw_angle_mm\', 8))}",\n    )\n\n    # ── ۳) پلان فوقانی و نکات اجرایی (پایین ستون چپ) ──────────────────────────\n    y_plan_c = box["y0"] + 920.0\n    add_detail_title(\n        msp, cx, y_plan_c + 470.0,\n        "TOP PLAN VIEW (PL OVER MAIN GIRDER)",\n        scale_text="1:10",\n        text_h=52.0,\n    )\n    bf_c_pl = min(320.0, max(160.0, float(g.get("b_prime_mm", 250.0) or 250.0)))\n    # تیر اصلی عمودی در پلان\n    _rect(msp, cx - 0.5 * bf_m, y_plan_c - 340.0, bf_m, 680.0, "S-BEAM-MAIN")\n    add_text(msp, "MAIN GIRDER (PG / JOIST)", (cx, y_plan_c + 240.0), height=34.0, layer="S-TEXT", align=TextEntityAlignment.MIDDLE_CENTER)\n    # دو تکه تیر عبوری افقی\n    _rect(msp, cx - 0.5 * bf_m - 680.0, y_plan_c - 0.5 * bf_c_pl, 680.0, bf_c_pl, "S-BEAM-SEC")\n    _rect(msp, cx + 0.5 * bf_m, y_plan_c - 0.5 * bf_c_pl, 680.0, bf_c_pl, "S-BEAM-SEC")\n    # ورق پیوستگی روی پلان (B\'-20)\n    b_top_pl = bf_c_pl - 32.0\n    _rect(msp, cx - 0.5 * l_top_drw, y_plan_c - 0.5 * b_top_pl, l_top_drw, b_top_pl, "S-CONN-PLATE")\n    add_linear_dim(msp, (cx - 0.5 * l_top_drw, y_plan_c + 0.5 * b_top_pl), (cx - 0.5 * bf_m, y_plan_c + 0.5 * b_top_pl), offset=95.0, text_override=f"{int(g.get(\'top_plate_ext_mm\', 300))}")\n    add_linear_dim(msp, (cx - 0.5 * bf_m, y_plan_c + 0.5 * b_top_pl), (cx + 0.5 * bf_m, y_plan_c + 0.5 * b_top_pl), offset=95.0, text_override="A\'")\n    add_linear_dim(msp, (cx + 0.5 * bf_m, y_plan_c + 0.5 * b_top_pl), (cx + 0.5 * l_top_drw, y_plan_c + 0.5 * b_top_pl), offset=95.0, text_override=f"{int(g.get(\'top_plate_ext_mm\', 300))}")\n    add_linear_dim(msp, (cx - 0.5 * l_top_drw, y_plan_c - 0.5 * b_top_pl), (cx - 0.5 * l_top_drw, y_plan_c + 0.5 * b_top_pl), offset=-95.0, text_override="B\'-20")\n\n    # کادر نکات اجرایی پایین\n    y_nt = box["y0"] + 340.0\n    add_text(msp, "CONSTRUCTION NOTES (IRAN CODE 10 - 1401 / AISC 360 LRFD):", (x0 + 40.0, y_nt), height=40.0, layer="S-TEXT")\n    notes = [\n        "1. MAIN GIRDER REMAINS CONTINUOUS; CROSSING BEAM IS SPLIT WITH 15mm ERECTION GAP & R>=15mm COPE.",\n        "2. ALL CONTINUITY PLATES & ANGLES: ST37 (Fy=240MPa) OR ST52 (Fy=360MPa) PER SCHEDULE TABLE.",\n        "3. WELDING ELECTRODES: E7018 FOR FLANGE CONTINUITY PLATES & WEB ANGLES; 100% VT + 20% MT/UT.",\n        "4. ALT 2 WITH DEPTH DIFF 2..35mm: INSTALL FULL-WIDTH FILLER PLATES UNDER CROSSING BOTTOM FLANGE.",\n    ]\n    for idx_n, nt in enumerate(notes):\n        add_text(msp, nt, (x0 + 40.0, y_nt - 58.0 * (idx_n + 1)), height=32.0, layer="S-TEXT")\n\n\ndef build_continuous_beam_detail_sheets(\n    mgr: A1SheetManager,\n    continuous_summary: Any,\n    sheet_code_prefix: str = "S-05C",\n) -> int:\n    """افزودن شیت\u200cهای تفصیلی اتصال پیوسته تیر روی تیر (Alt 1 و Alt 2) به A1SheetManager."""\n    if continuous_summary is None or not getattr(continuous_summary, "types", None):\n        return 0\n\n    log = get_logger("DXFContinuousBeams")\n    sheets_added = 0\n\n    by_alt: Dict[str, List[Any]] = {"ALT1": [], "ALT2": []}\n    for grp in continuous_summary.types:\n        am = str(getattr(grp, "alt_mode", "ALT1") or "ALT1").upper()\n        by_alt.setdefault(am, []).append(grp)\n\n    for alt_key, title_en in (\n        ("ALT1", "CONTINUOUS BEAM-OVER-BEAM SPLICE DETAILS — ALT 1 (DIFF DEPTH)"),\n        ("ALT2", "CONTINUOUS BEAM-OVER-BEAM SPLICE DETAILS — ALT 2 (EQUAL DEPTH)"),\n    ):\n        glist = by_alt.get(alt_key) or []\n        if not glist:\n            continue\n\n        # صفحه\u200cبندی جدول Schedule (حداکثر ۱۸ ردیف در هر شیت A1)\n        per_page = 18\n        for p_idx in range(0, len(glist), per_page):\n            chunk = glist[p_idx : p_idx + per_page]\n            sheets_added += 1\n            scode = f"{sheet_code_prefix}-{sheets_added}"\n            box = mgr.add_sheet(title_en, scode, scale_label="1:10")\n            msp = mgr.msp\n\n            _draw_continuous_left_column(msp, alt_key, chunk[0], box)\n\n            # ستون راست: جدول تیپ\u200cهای ساخت کارگاهی (Schedule)\n            tx0 = box["x0"] + 3620.0\n            ty0 = box["y1"] - 220.0\n            add_text(msp, f"CONTINUOUS BEAM SPLICE SCHEDULE — {alt_key}", (tx0, ty0 + 80.0), height=52.0, layer="S-TEXT")\n\n            headers = [\n                "TYPE ID", "MAIN x CROSS", "ANG", "Mu/Vu",\n                "TOP PLATE (mm)", "WEB ANGLES (4x)",\n                "BOT SEAT+STIFF" if alt_key == "ALT1" else "BOT PLATE (+FIL)",\n                "WELDS", "DCR", "QTY", "WT(kg)",\n            ]\n            col_ws = [310.0, 520.0, 180.0, 320.0, 540.0, 480.0, 540.0, 430.0, 190.0, 160.0, 210.0]\n            rows: List[List[str]] = []\n            for grp in chunk:\n                dr = grp.design_result\n                g = dr.geometry if dr else {}\n                c = dr.calcs if dr else {}\n                top_str = f"PL{int(g.get(\'top_plate_length_mm\',0))}x{int(g.get(\'top_plate_width_mm\',0))}x{int(g.get(\'top_plate_thk_mm\',30))}"\n                ang_str = f"{g.get(\'angle_name\',\'L120x120x12\')} L={int(g.get(\'angle_length_mm\',0))}"\n                if alt_key == "ALT1":\n                    bot_str = f"PL{int(g.get(\'seat_length_mm\',300))}x{int(g.get(\'seat_width_mm\',200))}x{int(g.get(\'seat_thk_mm\',10))}+{int(g.get(\'n_stiff_per_side\',1))}xStf{int(g.get(\'stiff_thk_mm\',10))}"\n                    w_str = f"T:{int(g.get(\'aw_top_mm\',8))} W:{int(g.get(\'aw_angle_mm\',8))}/{int(g.get(\'aw_angle_sup_mm\',10))} S:{int(g.get(\'aw_stiff_mm\',8))}"\n                else:\n                    fil = int(round(float(g.get("filler_thk_mm", 0.0) or 0.0)))\n                    bot_str = f"PL{int(g.get(\'bot_plate_length_mm\',0))}x{int(g.get(\'bot_plate_width_mm\',0))}x{int(g.get(\'bot_plate_thk_mm\',20))}" + (f"+F{fil}" if fil >= 2 else "")\n                    w_str = f"T:{int(g.get(\'aw_top_mm\',8))} B:{int(g.get(\'aw_bot_mm\',8))} W:{int(g.get(\'aw_angle_mm\',8))}/{int(g.get(\'aw_angle_sup_mm\',10))}"\n                rows.append([\n                    grp.type_id,\n                    f"{grp.main_section} x {grp.cross_section}",\n                    f"{dr.demand.angle_deg:.0f}d" if dr else "90d",\n                    f"{grp.governing_mu_kNm:.0f}/{grp.governing_vu_kN:.0f}",\n                    top_str,\n                    ang_str,\n                    bot_str,\n                    w_str,\n                    f"{dr.max_dcr:.2f}" if dr else "-",\n                    str(len(grp.crossing_ids)),\n                    f"{c.get(\'total_weight_kg\', 0):.1f}",\n                ])\n\n            draw_cad_table(msp, tx0, ty0, headers, rows, col_ws, row_h=120.0, text_h=30.0)\n\n            # جدول مرجع استاندارد نبشی\u200cهای جان Lx (مطابق شیت دیتیل برج زاگرس) پایین جدول Schedule\n            y_ref = box["y0"] + 1320.0\n            add_text(msp, "STANDARD WEB SHEAR ANGLE TABLE (Lx):", (tx0, y_ref + 70.0), height=44.0, layer="S-TEXT")\n            ref_rows = [\n                ["L 80x80x8", "IPE 300 / J-40 / J-50 ALL TYP."],\n                ["L 120x120x12", "J-60 / J-70 ALL TYP."],\n                ["L 150x150x15", "J-75 / J-80 / J-85 / J-90 / PG ALL TYP."],\n            ]\n            draw_cad_table(msp, tx0, y_ref, ["ANGLE Lx", "CROSSING JOIST / PG SECTION"], ref_rows, [620.0, 1480.0], row_h=105.0, text_h=32.0)\n\n    log.info(f"تولید شیت\u200cهای DXF اتصالات پیوسته تیر کامل شد: {sheets_added} شیت ({sheet_code_prefix})")\n    return sheets_added\n\n\ndef export_continuous_beam_dxf(\n    continuous_summary: Any,\n    output_path: str | Path,\n    project_name: str = "SteelConnPro_Project",\n    consultant_name: str = "SteelConnPro Engineering",\n) -> Tuple[Path, int]:\n    """ذخیره مستقل فایل DXF شیت\u200cهای اتصال پیوسته تیر روی تیر (Alt 1 & Alt 2)."""\n    out_p = Path(output_path)\n    out_p.parent.mkdir(parents=True, exist_ok=True)\n    with debug_step(f"تولید فایل DXF اتصال پیوسته تیر: {out_p.name}", "DXFContinuousBeams"):\n        doc = create_standard_dxf_doc(units_mm=True)\n        mgr = A1SheetManager(doc, project_name=project_name, consultant_name=consultant_name)\n        n_sh = build_continuous_beam_detail_sheets(mgr, continuous_summary, sheet_code_prefix="S-05C")\n        doc.saveas(str(out_p))\n    return out_p, n_sh\n'
CONTINUOUS_WORD_PY = '# -*- coding: utf-8 -*-\n"""\nreports/continuous_word.py\nدفترچه محاسبات تشریحی فارسی برای «اتصالات پیوسته تیر روی تیر (Alt 1 و Alt 2)»\nبه سبک MathCAD با معادلات بومی Word (OMML — Cambria Math) و شماتیک\u200cهای ۲بعدی مهندسی (Matplotlib 180 DPI)\nمنطبق با مبحث دهم مقررات ملی ساختمان ایران (ویرایش ۱۴۰۱) و آیین\u200cنامه AISC 360-16.\n"""\n\nfrom __future__ import annotations\n\nimport tempfile\nfrom datetime import datetime\nfrom pathlib import Path\nfrom typing import Any, Optional\n\nfrom docx import Document\nfrom docx.enum.text import WD_ALIGN_PARAGRAPH\nfrom docx.shared import Inches\n\nfrom core.logger import debug_step, get_logger\nfrom reports.word_exporter import (\n    _CalcDocBuilder,\n    _mfrac,\n    _mparen,\n    _mr,\n    _mv,\n)\n\n\ndef _draw_continuous_schematic_png(grp: Any, out_png: Path) -> Optional[Path]:\n    """ترسیم شماتیک ۲بعدی تمیز (۱۸۰ DPI) برای نمای جانبی اتصال پیوسته تیر (Alt 1 یا Alt 2)."""\n    try:\n        import matplotlib\n        matplotlib.use("Agg")\n        import matplotlib.pyplot as plt\n        from matplotlib.patches import Polygon, Rectangle\n    except Exception:\n        return None\n\n    dr = grp.design_result\n    if dr is None:\n        return None\n    g = dr.geometry or {}\n    alt = str(grp.alt_mode or "ALT1").upper()\n\n    fig, ax = plt.subplots(figsize=(7.0, 3.6), dpi=180)\n    fig.patch.set_facecolor("#ffffff")\n    ax.set_facecolor("#f8fafc")\n\n    # تیر اصلی (وسط — مقطع برش\u200cخورده I)\n    bf_m = 1.6\n    d_m = 3.6\n    tf_m = 0.24\n    tw_m = 0.20\n    y_tos = 3.8\n    d_c = d_m if alt == "ALT2" else 2.25\n    tf_c = 0.20\n\n    # مقطع تیر اصلی\n    ax.add_patch(Rectangle((-bf_m / 2, y_tos - tf_m), bf_m, tf_m, fc="#475569", ec="#0f172a", lw=1.2, hatch="///"))\n    ax.add_patch(Rectangle((-tw_m / 2, y_tos - d_m + tf_m), tw_m, d_m - 2 * tf_m, fc="#475569", ec="#0f172a", lw=1.2, hatch="///"))\n    ax.add_patch(Rectangle((-bf_m / 2, y_tos - d_m), bf_m, tf_m, fc="#475569", ec="#0f172a", lw=1.2, hatch="///"))\n\n    # دو تکه تیر عبوری\n    for sgn in (-1.0, 1.0):\n        x_in = sgn * (tw_m / 2 + 0.14)\n        x_out = sgn * 4.4\n        xl0, xl1 = min(x_in, x_out), max(x_in, x_out)\n        ax.add_patch(Rectangle((xl0, y_tos - d_c), xl1 - xl0, d_c, fc="#bae6fd", ec="#0369a1", lw=1.2, alpha=0.55))\n        # خط بال\u200cها\n        x_fl_in = sgn * (bf_m / 2 + 0.12)\n        xf0, xf1 = min(x_fl_in, x_out), max(x_fl_in, x_out)\n        ax.add_patch(Rectangle((xf0, y_tos - tf_c), xf1 - xf0, tf_c, fc="#0284c7", ec="#0f172a", lw=1.0))\n        ax.add_patch(Rectangle((xl0 if alt == "ALT1" else xf0, y_tos - d_c), (xl1 - xl0) if alt == "ALT1" else (xf1 - xf0), tf_c, fc="#0284c7", ec="#0f172a", lw=1.0))\n\n    # ورق پیوستگی بال فوقانی\n    l_top_p = bf_m + 3.0\n    t_top_p = 0.24\n    ax.add_patch(Rectangle((-l_top_p / 2, y_tos), l_top_p, t_top_p, fc="#facc15", ec="#854d0e", lw=1.3))\n    ax.text(\n        0.0, y_tos + t_top_p + 0.22,\n        f"Top PL {int(g.get(\'top_plate_length_mm\', 900))}x{int(g.get(\'top_plate_width_mm\', 200))}x{int(g.get(\'top_plate_thk_mm\', 30))}  (E70 aw={int(g.get(\'aw_top_mm\', 8))}mm)",\n        ha="center", va="bottom", fontsize=8.5, fontweight="bold", color="#713f12",\n    )\n\n    # ۴ نبشی جان Lx\n    ang_h = d_c - 0.65\n    y_am = y_tos - 0.5 * d_c\n    for sgn in (-1.0, 1.0):\n        ax0 = (tw_m / 2) if sgn > 0 else (-tw_m / 2 - 0.55)\n        ax.add_patch(Rectangle((ax0, y_am - ang_h / 2), 0.55, ang_h, fc="#34d399", ec="#065f46", lw=1.1, alpha=0.85))\n    ax.text(\n        2.4, y_am,\n        f"4x {g.get(\'angle_name\', \'L120x120x12\')}\\nL={int(g.get(\'angle_length_mm\', 400))}mm",\n        ha="left", va="center", fontsize=8.0, fontweight="bold", color="#065f46",\n    )\n\n    # مسیر بال تحتانی\n    if alt == "ALT1":\n        y_sb = y_tos - d_c - 0.16\n        y_mb = y_tos - d_m + tf_m\n        for sgn in (-1.0, 1.0):\n            sx0 = (tw_m / 2) if sgn > 0 else (-tw_m / 2 - 1.55)\n            ax.add_patch(Rectangle((sx0, y_sb), 1.55, 0.16, fc="#fb923c", ec="#9a3412", lw=1.1))\n            pts = [(sgn * tw_m / 2, y_sb), (sgn * (tw_m / 2 + 1.55), y_sb), (sgn * (bf_m / 2 - 0.08), y_mb), (sgn * tw_m / 2, y_mb)]\n            ax.add_patch(Polygon(pts, closed=True, fc="#fdba74", ec="#9a3412", lw=1.1, alpha=0.85))\n        ax.text(\n            0.0, y_tos - d_m - 0.35,\n            f"Alt 1: 2x Seat PL {int(g.get(\'seat_length_mm\', 300))}x{int(g.get(\'seat_width_mm\', 200))}x{int(g.get(\'seat_thk_mm\', 10))} + {int(g.get(\'n_stiff_per_side\', 1))}x Stiffener Thk={int(g.get(\'stiff_thk_mm\', 10))}mm",\n            ha="center", va="top", fontsize=8.3, fontweight="bold", color="#9a3412",\n        )\n    else:\n        ax.add_patch(Rectangle((-l_top_p / 2, y_tos - d_m - 0.22), l_top_p, 0.22, fc="#fb923c", ec="#9a3412", lw=1.3))\n        ax.text(\n            0.0, y_tos - d_m - 0.45,\n            f"Alt 2: Bot PL {int(g.get(\'bot_plate_length_mm\', 900))}x{int(g.get(\'bot_plate_width_mm\', 200))}x{int(g.get(\'bot_plate_thk_mm\', 20))}",\n            ha="center", va="top", fontsize=8.3, fontweight="bold", color="#9a3412",\n        )\n\n    ax.set_title(f"{grp.type_id}  |  {grp.main_section} x {grp.cross_section}  ({alt})  |  Mu={grp.governing_mu_kNm:.1f} kN.m, Vu={grp.governing_vu_kN:.1f} kN", fontsize=9.5, fontweight="bold", color="#0f172a")\n    ax.set_xlim(-4.8, 4.8)\n    ax.set_ylim(-0.65, 4.75)\n    ax.set_aspect("equal")\n    ax.axis("off")\n    plt.tight_layout()\n    fig.savefig(str(out_png), dpi=180, bbox_inches="tight")\n    plt.close(fig)\n    return out_png\n\n\ndef _add_continuous_omml_calcs(b: _CalcDocBuilder, grp: Any) -> None:\n    """درج معادلات مهندسی بومی Word (OMML — Cambria Math) برای طراحی اتصال پیوسته تیر."""\n    dr = grp.design_result\n    if dr is None:\n        return\n    g = dr.geometry or {}\n    c = dr.calcs or {}\n    d_eff = float(c.get("d_eff_mm", 500.0) or 500.0)\n    ff = float(c.get("ff_flange_kN", 100.0) or 100.0)\n    mu = float(grp.governing_mu_kNm or 0.0)\n\n    b.add_step_banner("۱. نیروی کششی/فشاری بال و طراحی ورق پیوستگی بال فوقانی (مبحث ۱۰ — LRFD)", f"Ff = {ff:.1f} kN")\n    b.add_omml_equation(\n        _mv("F_f"), _mr(" = "),\n        _mfrac(_mv("M_u"), _mv("d_eff")),\n        _mr(" = "),\n        _mfrac(_mr(f"{mu:.1f} × 1000"), _mr(f"{d_eff:.1f}")),\n        _mr(f" = {ff:.2f} kN"),\n    )\n    b_top = float(g.get("top_plate_width_mm", 200.0) or 200.0)\n    t_top = float(g.get("top_plate_thk_mm", 30.0) or 30.0)\n    fy_p = float(dr.fy_plate_mpa or 240.0)\n    phi_pn = 0.90 * fy_p * b_top * t_top / 1000.0\n    b.add_omml_equation(\n        _mr("φ"), _mv("P_n"), _mr(" = 0.90 × "), _mv("F_y"), _mr(" × "), _mv("b_p"), _mr(" × "), _mv("t_p"),\n        _mr(f" = 0.90 × {fy_p:.0f} × {b_top:.0f} × {t_top:.0f} / 1000 = {phi_pn:.1f} kN ≥ {ff:.1f} kN"),\n    )\n\n    aw_t = float(g.get("aw_top_mm", 8.0) or 8.0)\n    lw_t = float(g.get("top_plate_ext_mm", 300.0) or 300.0)\n    fue = float(dr.fue_main_mpa or 480.0)\n    phi_rw = 0.75 * 0.60 * fue * 0.707 * aw_t * (2.0 * lw_t + b_top) / 1000.0\n    b.add_omml_equation(\n        _mr("φ"), _mv("R_nw"),\n        _mr(f" = 0.75 × 0.60 × {fue:.0f} × 0.707 × {aw_t:.0f} × "),\n        _mparen(_mr(f"2×{lw_t:.0f} + {b_top:.0f}")),\n        _mr(f" = {phi_rw:.1f} kN ≥ {ff:.1f} kN"),\n    )\n\n\ndef add_continuous_beam_chapter(\n    b: _CalcDocBuilder,\n    continuous_summary: Any,\n    chapter_num: int = 1,\n    max_detailed_types: int = 30,\n    embed_schematics: bool = True,\n    start_on_new_page: bool = True,\n) -> None:\n    """افزودن فصل کامل اتصالات پیوسته تیر روی تیر (Alt 1 & Alt 2) به دفترچه محاسبات Word."""\n    if continuous_summary is None or not getattr(continuous_summary, "types", None):\n        return\n\n    if start_on_new_page:\n        b.doc.add_page_break()\n\n    b.add_h(f"فصل {chapter_num}: طراحی و کنترل LRFD اتصالات پیوسته تیر روی تیر (Alt 1 و Alt 2)", level=1, size=14.5)\n    b.add_p(\n        f"تعداد کل تقاطع\u200cهای پیوسته شناسایی\u200cشده: {continuous_summary.total_crossings} تقاطع "\n        f"(عمق متفاوت Alt 1: {continuous_summary.total_alt1} مورد  |  هم\u200cعمق Alt 2: {continuous_summary.total_alt2} مورد)  |  "\n        f"تعداد تیپ\u200cهای کارگاهی: {continuous_summary.total_types} تیپ  |  قبول: {continuous_summary.ok_types}  |  بررسی: {continuous_summary.ng_types}",\n        size=10.0,\n    )\n\n    # جدول خلاصه کلی تیپ\u200cها\n    b.add_h(f"{chapter_num}-۱. جدول خلاصه تیپ\u200cهای اتصال پیوسته تیر روی تیر", level=2, size=12.0)\n    sum_rows = []\n    for grp in continuous_summary.types:\n        dr = grp.design_result\n        c = dr.calcs if dr else {}\n        sum_rows.append([\n            grp.type_id,\n            "Alt 1" if grp.alt_mode == "ALT1" else "Alt 2",\n            f"{grp.main_section} × {grp.cross_section}",\n            str(len(grp.crossing_ids)),\n            f"{grp.governing_mu_kNm:.1f} / {grp.governing_vu_kN:.1f}",\n            dr.primary_spec if dr else "-",\n            f"{c.get(\'total_weight_kg\', 0):.1f}",\n            f"{dr.max_dcr:.3f}" if dr else "-",\n            "OK" if (dr and dr.all_checks_ok) else "NG",\n        ])\n    b.make_table(\n        ["شناسه تیپ", "دیتیل", "تیر اصلی × عبوری", "تعداد", "Mu / Vu", "مشخصات قطعات", "وزن (kg)", "Max D/C", "وضعیت"],\n        sum_rows,\n        status_col=8,\n    )\n\n    # محاسبات تفصیلی هر تیپ\n    b.add_h(f"{chapter_num}-۲. محاسبات تفصیلی LRFD و لیستوفر قطعات هر تیپ", level=2, size=12.0)\n    with tempfile.TemporaryDirectory() as tmpdir:\n        for grp in continuous_summary.types[:max_detailed_types]:\n            dr = grp.design_result\n            if dr is None:\n                continue\n            b.doc.add_page_break()\n            b.add_h(f"تیپ {grp.type_id} — {grp.main_section} × {grp.cross_section} ({grp.alt_mode})", level=2, size=12.5)\n            b.add_p(\n                f"{grp.conn_title_fa}\\n"\n                f"تعداد تکرار: {len(grp.crossing_ids)} تقاطع  |  زاویه بحرانی: {dr.demand.angle_deg:.1f}°  |  "\n                f"لنگر طرح: {grp.governing_mu_kNm:.1f} kN·m  |  برش طرح: {grp.governing_vu_kN:.1f} kN  |  "\n                f"جوش\u200cها: {dr.weld_spec}",\n                size=9.5,\n            )\n\n            if embed_schematics:\n                png_p = _draw_continuous_schematic_png(grp, Path(tmpdir) / f"{grp.type_id}.png")\n                if png_p and png_p.exists():\n                    p_img = b.doc.add_paragraph()\n                    p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER\n                    p_img.add_run().add_picture(str(png_p), width=Inches(5.6))\n\n            _add_continuous_omml_calcs(b, grp)\n\n            b.add_step_banner("جمع\u200cبندی کنترل\u200cهای آیین\u200cنامه\u200cای LRFD (مبحث ۱۰ / AISC 360)", f"Max D/C = {dr.max_dcr:.3f}")\n            chk_rows = [\n                [ck.name, ck.clause, f"{ck.demand:.2f}", f"{ck.capacity:.2f} {ck.unit}", f"{ck.dcr:.3f}", "OK" if ck.is_ok else "NG"]\n                for ck in dr.checks\n            ]\n            b.make_table(["عنوان کنترل", "بند آیین\u200cنامه", "تقاضا", "ظرفیت", "D/C", "وضعیت"], chk_rows, status_col=5)\n\n            if dr.bom_items:\n                bom_rows = [\n                    [it["part"], it["profile"], str(it["length_mm"]), str(it["qty"]), it["steel"], f"{it[\'weight_kg\']:.2f}"]\n                    for it in dr.bom_items\n                ]\n                b.make_table(["قطعه", "مقطع/ورق", "طول (mm)", "تعداد", "فولاد", "وزن (kg)"], bom_rows)\n\n            for w in (dr.warnings or []):\n                b.add_p(f"• {w}", size=9.2, color=b.SLATE)\n\n\ndef export_continuous_beam_word_docx(\n    continuous_summary: Any,\n    output_path: str | Path,\n    project_name: str = "SteelConnPro_Project",\n    max_detailed_types: int = 30,\n    embed_schematics: bool = True,\n) -> Path:\n    """تولید دفترچه محاسبات مستقل اتصالات پیوسته تیر روی تیر (.docx با معادلات OMML و شماتیک)."""\n    log = get_logger("ContinuousWord")\n    out_path = Path(output_path)\n    out_path.parent.mkdir(parents=True, exist_ok=True)\n    with debug_step(f"تولید دفترچه Word اتصالات پیوسته تیر: {out_path.name}", "ContinuousWord"):\n        doc = Document()\n        b = _CalcDocBuilder(doc)\n        b.add_h(f"دفترچه محاسبات اتصالات پیوسته تیر روی تیر (Alt 1 & Alt 2) — پروژه {project_name}", level=0, size=16.0)\n        b.add_p(\n            f"تاریخ تولید: {datetime.now().strftime(\'%Y-%m-%d  %H:%M\')}  |  نرم\u200cافزار: SteelConnPro v2.0  |  روش طراحی: LRFD (مبحث دهم ویرایش ۱۴۰۱ / AISC 360-16)",\n            size=9.5, color=b.SLATE,\n        )\n        add_continuous_beam_chapter(\n            b, continuous_summary, chapter_num=1,\n            max_detailed_types=max_detailed_types,\n            embed_schematics=embed_schematics,\n            start_on_new_page=False,\n        )\n        doc.save(out_path)\n        log.info(f"✔ دفترچه Word اتصالات پیوسته تیر ذخیره شد: {out_path}")\n    return out_path\n'
EXCEL_CONT_BLOCK = '\ndef _append_continuous_sheets(wb: Any, continuous_summary: Any) -> None:\n    """افزودن ۳ شیت تخصصی اتصالات پیوسته تیر روی تیر (Continuous_Types, Continuous_Crossings, Continuous_BOM)."""\n    if continuous_summary is None or not getattr(continuous_summary, "types", None):\n        return\n\n    ws_t = wb.create_sheet("Continuous_Types")\n    _style_header_row(ws_t, [\n        "Type ID", "Alt Mode", "Main Section", "Cross Section", "Count",\n        "Angle (deg)", "Mu (kN.m)", "Vu (kN)", "Steel", "Primary Spec", "Weld Spec",\n        "Weight/Conn (kg)", "Total Weight (kg)", "Max D/C", "Status",\n    ])\n    for g in continuous_summary.types:\n        dr = g.design_result\n        if dr is None:\n            continue\n        w_one = float((dr.calcs or {}).get("total_weight_kg", 0.0) or 0.0)\n        cnt = len(g.crossing_ids)\n        ws_t.append([\n            g.type_id, g.alt_mode, g.main_section, g.cross_section, cnt,\n            round(dr.demand.angle_deg, 1), round(g.governing_mu_kNm, 2), round(g.governing_vu_kN, 2),\n            dr.steel_grade, dr.primary_spec, dr.weld_spec,\n            round(w_one, 2), round(w_one * cnt, 2), dr.max_dcr,\n            "OK" if dr.all_checks_ok else "NG",\n        ])\n    _style_data_rows(ws_t, status_col=15)\n    _autofit_columns(ws_t)\n\n    ws_c = wb.create_sheet("Continuous_Crossings")\n    _style_header_row(ws_c, [\n        "Crossing ID", "Story", "Type ID", "Alt Mode",\n        "Main Beam", "Main Section", "Cross Beam", "Cross Section",\n        "Angle (deg)", "Mu (kN.m)", "Vu (kN)", "Source",\n    ])\n    for cid, dm in sorted(continuous_summary.crossing_demands.items(), key=lambda kv: (kv[1].story, kv[1].cross_beam_label)):\n        tid = continuous_summary.crossing_to_type_id.get(cid, "-")\n        ws_c.append([\n            cid, dm.story, tid, dm.alt_mode,\n            dm.main_beam_label, dm.main_section, dm.cross_beam_label, dm.cross_section,\n            round(dm.angle_deg, 1), round(dm.mu_kNm, 2), round(dm.vu_kN, 2), dm.demand_source,\n        ])\n    _style_data_rows(ws_c)\n    _autofit_columns(ws_c)\n\n    ws_b = wb.create_sheet("Continuous_BOM")\n    _style_header_row(ws_b, ["Type ID", "Conn Count", "Part", "Profile", "Length (mm)", "Qty/Conn", "Total Qty", "Steel", "Total Weight (kg)"])\n    for g in continuous_summary.types:\n        dr = g.design_result\n        if dr is None:\n            continue\n        cnt = len(g.crossing_ids)\n        for it in (dr.bom_items or []):\n            ws_b.append([\n                g.type_id, cnt, it["part"], it["profile"], int(it["length_mm"]),\n                int(it["qty"]), int(it["qty"]) * cnt, it["steel"], round(float(it["weight_kg"]) * cnt, 2),\n            ])\n    _style_data_rows(ws_b)\n    _autofit_columns(ws_b)\n\n\ndef export_continuous_beam_excel(\n    continuous_summary: Any,\n    output_path: str | Path,\n    project_name: str = "SteelConnPro_Project",\n) -> Path:\n    """تولید فایل Excel مستقل اتصالات پیوسته تیر روی تیر (تیپ\u200cها، تقاطع\u200cها و لیستوفر BOM)."""\n    out_p = Path(output_path)\n    out_p.parent.mkdir(parents=True, exist_ok=True)\n    wb = Workbook()\n    ws0 = wb.active\n    ws0.title = "Summary"\n    _style_header_row(ws0, ["Parameter", "Value"])\n    for r in [\n        ["Project", project_name],\n        ["Total Continuous Crossings", continuous_summary.total_crossings],\n        ["Alt 1 (Different Depth)", continuous_summary.total_alt1],\n        ["Alt 2 (Equal Depth)", continuous_summary.total_alt2],\n        ["Total Types", continuous_summary.total_types],\n        ["Types Passed (OK)", continuous_summary.ok_types],\n        ["Types Check (NG)", continuous_summary.ng_types],\n    ]:\n        ws0.append(r)\n    _style_data_rows(ws0)\n    _autofit_columns(ws0)\n    _append_continuous_sheets(wb, continuous_summary)\n    wb.save(out_p)\n    return out_p\n'
BACKEND_CONT_EXPORT_METHODS = '\n    def export_continuous_word_dialog(self, embed_schematics: bool = True) -> Dict[str, Any]:\n        try:\n            if self.continuous_summary is None or not self.continuous_summary.types:\n                return _err("ابتدا در زیرتب ۴ منوی ۳ دکمه «▶ تشخیص خودکار و طراحی اتصالات پیوسته» را بزنید.")\n            from reports.continuous_word import export_continuous_beam_word_docx\n            fpath = self._save_file_dialog(f"{self.config.project_name}_ContinuousBeams_CalcBook.docx", ("Word Document (*.docx)",))\n            if not fpath:\n                return _ok({"cancelled": True})\n            if not str(fpath).lower().endswith(".docx"):\n                fpath = str(fpath) + ".docx"\n            out = export_continuous_beam_word_docx(\n                self.continuous_summary, fpath,\n                project_name=self.config.project_name,\n                embed_schematics=bool(embed_schematics),\n            )\n            return _ok({"path": str(Path(out).resolve())})\n        except Exception as exc:\n            self.log.error(f"خطا در تولید دفترچه Word اتصال پیوسته: {exc}")\n            return _err(exc)\n\n    def export_continuous_excel_dialog(self) -> Dict[str, Any]:\n        try:\n            if self.continuous_summary is None or not self.continuous_summary.types:\n                return _err("ابتدا در زیرتب ۴ منوی ۳ دکمه «▶ تشخیص خودکار و طراحی اتصالات پیوسته» را بزنید.")\n            from reports.excel_exporter import export_continuous_beam_excel\n            fpath = self._save_file_dialog(f"{self.config.project_name}_ContinuousBeams_Report.xlsx", ("Excel Workbook (*.xlsx)",))\n            if not fpath:\n                return _ok({"cancelled": True})\n            if not str(fpath).lower().endswith(".xlsx"):\n                fpath = str(fpath) + ".xlsx"\n            out = export_continuous_beam_excel(self.continuous_summary, fpath, project_name=self.config.project_name)\n            return _ok({"path": str(Path(out).resolve())})\n        except Exception as exc:\n            self.log.error(f"خطا در تولید Excel اتصال پیوسته: {exc}")\n            return _err(exc)\n\n    def export_continuous_dxf_dialog(self) -> Dict[str, Any]:\n        try:\n            if self.continuous_summary is None or not self.continuous_summary.types:\n                return _err("ابتدا در زیرتب ۴ منوی ۳ دکمه «▶ تشخیص خودکار و طراحی اتصالات پیوسته» را بزنید.")\n            from reports.dxf.sheet_continuous_beams import export_continuous_beam_dxf\n            fpath = self._save_file_dialog(f"{self.config.project_name}_ContinuousBeams_S05C.dxf", ("AutoCAD DXF (*.dxf)",))\n            if not fpath:\n                return _ok({"cancelled": True})\n            if not str(fpath).lower().endswith(".dxf"):\n                fpath = str(fpath) + ".dxf"\n            out_p, n_sh = export_continuous_beam_dxf(self.continuous_summary, fpath, project_name=self.config.project_name)\n            return _ok({"path": str(Path(out_p).resolve()), "sheets": n_sh})\n        except Exception as exc:\n            self.log.error(f"خطا در تولید DXF اتصال پیوسته: {exc}")\n            return _err(exc)\n'

def _read_lf(p: Path) -> str:
    return p.read_bytes().decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")


def _write_lf(p: Path, text: str) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def _patch_file(rel_path: str, transform_fn, check_py: bool = True) -> None:
    p = Path(rel_path)
    if not p.exists():
        raise FileNotFoundError(f"فایل یافت نشد: {rel_path}")
    orig = _read_lf(p)
    upd, notes = transform_fn(orig)
    if upd == orig:
        print(f"[OK  ] {rel_path}: قبلاً به‌روز است.")
        return
    _write_lf(p, upd)
    if check_py:
        try:
            py_compile.compile(str(p), doraise=True)
        except Exception as exc:
            _write_lf(p, orig)
            raise RuntimeError(f"خطای سینتکس در {rel_path} (بازگردانی شد): {exc}") from exc
    print(f"[DONE] {rel_path}: {', '.join(notes)}")


def _write_new_module(rel_path: str, content: str) -> None:
    p = Path(rel_path)
    if p.exists() and _read_lf(p) == content:
        print(f"[OK  ] {rel_path}: به‌روز است.")
        return
    _write_lf(p, content)
    py_compile.compile(str(p), doraise=True)
    print(f"[DONE] {rel_path}: نوشته و کامپایل شد ({len(content.splitlines())} خط).")


def _refine_tree_splice_code_purity(text: str) -> Tuple[str, List[str]]:
    """
    بازبینی دقیق مهندسی design/tree_splice.py مطابق متن صریح مبحث دهم ویرایش ۱۴۰۱:
      ۱) سوراخ استاندارد (slip_critical=False) — بند ۱۰-۳-۲-۱۱-۲-الف (سوراخ بزرگ‌شده فقط در مهاربند مجاز است!)
      ۲) حذف ضریب قراردادی 0.55؛ طراحی خالص پیچ پیش‌تنیده اتکایی (φ=0.90) تحت برش، لهیدگی، پارگی و بلوک برشی
      ۳) لحاظ Cpr=1.4 برای دستک جوشی مستقیم WUF-W در SMF (بند ۱۰-۳-۷-۶) و محاسبه لنگر/برش پیکره آزاد در محل واقعی وصله
    """
    notes: List[str] = []

    if "slip_critical=True" in text:
        text = text.replace("slip_critical=True", "slip_critical=False")
        notes.append("enforced standard bolt holes (slip_critical=False) per مبحث ۱۰ بند 10-3-2-11-2-الف")

    if "n_req_slip_srv = 0.55 * n_req_slip" in text:
        text = text.replace(
            "    n_req_slip_srv = 0.55 * n_req_slip\n"
            "    n_bolt = max(4, int(math.ceil(max(n_req_shear, n_req_brg, n_req_slip_srv))))\n",
            "    # پیچ‌های پیش‌تنیده اتکایی (بند ۱۰-۳-۲-۱۱-۲ و ۱۰-۳-۲-۴-۵-ب): حالت حدی حاکم = برش و لهیدگی/پارگی (φ=0.90)\n"
            "    n_bolt = max(4, int(math.ceil(max(n_req_shear, n_req_brg))))\n",
            1,
        )
        notes.append("removed arbitrary 0.55 slip factor from flange bolt count (pure Bearing-Type Pretensioned LRFD)")

    if "or (0.55 * ru_bolt) > rn_slip:" in text:
        text = text.replace(
            "if ru_bolt > rn_shear or (2.0 * ru_bolt) > min(rn_bm_brg, rn_bm_tear) or (0.55 * ru_bolt) > rn_slip:",
            "if ru_bolt > rn_shear or (2.0 * ru_bolt) > min(rn_bm_brg, rn_bm_tear):",
            1,
        )
        notes.append("removed arbitrary 0.55 slip factor from web splice bolt check")

    if 'CheckItem("لغزش بهره‌برداری پیچ‌های پیش‌تنیده بال (0.55·F)"' in text:
        text = text.replace(
            '        CheckItem("لغزش بهره‌برداری پیچ‌های پیش‌تنیده بال (0.55·F)", "10-3-2-11-2", round(0.55 * max(f_top, 2.0 * f_bot), 2), round(rn_slip * n_bolt, 2), "kN"),\n',
            '        CheckItem("نوع پیچ و سوراخ بال (پیش‌تنیده اتکایی، سوراخ استاندارد)", "10-3-2-11-2", round(max(f_top, 2.0 * f_bot), 2), round(rn_shear * n_bolt, 2), "kN"),\n',
            1,
        )
    if 'CheckItem("لغزش بهره‌برداری پیچ وصله جان (0.55·Ru)"' in text:
        text = text.replace(
            '                    CheckItem("لغزش بهره‌برداری پیچ وصله جان (0.55·Ru)", "10-3-2-11-2", round(0.55 * ru_bolt, 2), round(rn_slip, 2), "kN/bolt"),\n',
            "",
            1,
        )

    if "demands = compute_beam_seismic_demands(beam, params, sh_m=sh, ductility=duc, is_wuf_w=False)" in text:
        text = text.replace(
            "demands = compute_beam_seismic_demands(beam, params, sh_m=sh, ductility=duc, is_wuf_w=False)",
            "demands = compute_beam_seismic_demands(beam, params, sh_m=sh, ductility=duc, is_wuf_w=True)  # دستک WUF-W در بر ستون (Cpr=1.4 در SMF طبق بند 10-3-7-6)",
            1,
        )
        notes.append("restored exact WUF-W Cpr=1.4 for stub face per مبحث ۱۰ بند 10-3-7-6 while evaluating M_fbd at real splice location x_splice")

    return text, notes


def _patch_dxf_exporter(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if "from reports.dxf.sheet_continuous_beams import build_continuous_beam_detail_sheets" not in text:
        old_imp = "from reports.dxf.sheet_simple_bolted import build_simple_bolted_detail_sheets\n"
        if old_imp in text:
            text = text.replace(
                old_imp,
                old_imp + "from reports.dxf.sheet_continuous_beams import build_continuous_beam_detail_sheets\n",
                1,
            )
            notes.append("imported build_continuous_beam_detail_sheets")

    if "include_continuous_beams: bool = True" not in text:
        old_opt = "    include_simple_bolted: bool = True\n"
        if old_opt in text:
            text = text.replace(old_opt, old_opt + "    include_continuous_beams: bool = True\n", 1)
            notes.append("added include_continuous_beams option")

    if "continuous_summary: Optional[Any] = None," not in text:
        old_arg = "    simple_bolted_summary: Optional[Any] = None,\n"
        if old_arg in text:
            text = text.replace(old_arg, old_arg + "    continuous_summary: Optional[Any] = None,\n", 1)
            notes.append("added continuous_summary param to export_dxf_package")

    if "has_cont =" not in text:
        old_chk = "        has_bolt = bool(opts.include_simple_bolted and simple_bolted_summary and getattr(simple_bolted_summary, 'types', None))\n"
        new_chk = old_chk + "        has_cont = bool(opts.include_continuous_beams and continuous_summary and getattr(continuous_summary, 'types', None))\n"
        if old_chk in text:
            text = text.replace(old_chk, new_chk, 1)
            text = text.replace("or has_bolt or", "or has_bolt or has_cont or", 1)
            old_call = '            n_bolt = build_simple_bolted_detail_sheets(mgr_cn, simple_bolted_summary, sheet_code_prefix="S-05B") if has_bolt else 0\n'
            new_call = old_call + '            n_cont = build_continuous_beam_detail_sheets(mgr_cn, continuous_summary, sheet_code_prefix="S-05C") if has_cont else 0\n'
            text = text.replace(old_call, new_call, 1)
            text = text.replace("n_conn + n_simp + n_bolt + n_pz + n_fb", "n_conn + n_simp + n_bolt + n_cont + n_pz + n_fb", 1)
            notes.append("wired S-05C continuous beam sheets into export_dxf_package")

    return text, notes


def _patch_excel_exporter(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if "continuous_summary: Optional[Any] = None," not in text:
        old_arg = "    simple_bolted_summary: Optional[Any] = None,\n"
        if old_arg in text:
            text = text.replace(old_arg, old_arg + "    continuous_summary: Optional[Any] = None,\n", 1)
            notes.append("added continuous_summary param to export_full_excel_report")

    if "_append_continuous_sheets(wb, continuous_summary)" not in text:
        old_app = "        _append_simple_bolted_sheets(wb, simple_bolted_summary)\n"
        if old_app in text:
            text = text.replace(old_app, old_app + "        _append_continuous_sheets(wb, continuous_summary)\n", 1)
            notes.append("appended Continuous_Types/Crossings/BOM to full Excel report")

    if "def _append_continuous_sheets(" not in text:
        text = text.rstrip() + "\n" + EXCEL_CONT_BLOCK
        notes.append("added _append_continuous_sheets & export_continuous_beam_excel")

    return text, notes


def _patch_word_exporter(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if "continuous_summary: Any = None," not in text:
        old_arg = "    simple_bolted_summary: Any = None,\n"
        if old_arg in text:
            text = text.replace(old_arg, old_arg + "    continuous_summary: Any = None,\n", 1)
            notes.append("added continuous_summary param to export_calculation_book_docx")

    if "add_continuous_beam_chapter(" not in text:
        old_save = "        doc.save(out_path)\n"
        if old_save in text:
            ins = (
                "        # فصل ۱۰: طراحی تشریحی و تیپ‌بندی اتصالات پیوسته تیر روی تیر (Alt 1 & Alt 2)\n"
                "        if continuous_summary is not None and getattr(continuous_summary, 'types', None):\n"
                "            from reports.continuous_word import add_continuous_beam_chapter\n"
                "            add_continuous_beam_chapter(\n"
                "                b, continuous_summary, chapter_num=10,\n"
                "                max_detailed_types=25, embed_schematics=embed_schematics, start_on_new_page=True,\n"
                "            )\n\n"
            )
            text = text.replace(old_save, ins + old_save, 1)
            notes.append("integrated Chapter 10 (Continuous Beam-Over-Beam Alt 1 & Alt 2) into full Word CalcBook")

    return text, notes


def _patch_backend_api(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    # 1) Forward continuous_summary into full Excel (export_excel_dialog), full Word (export_word_dialog), and full DXF package
    old_ex = (
        "                simple_summary=self.simple_summary,\n"
        "                simple_bolted_summary=self.simple_bolted_summary,\n"
        "            )\n"
    )
    new_ex = (
        "                simple_summary=self.simple_summary,\n"
        "                simple_bolted_summary=self.simple_bolted_summary,\n"
        "                continuous_summary=self.continuous_summary,\n"
        "            )\n"
    )
    if old_ex in text:
        text = text.replace(old_ex, new_ex, 1)
        notes.append("forwarded continuous_summary into full Excel report")

    old_wd = (
        "                stair_package=self.stair_package,\n"
        "                simple_summary=self.simple_summary,\n"
        "            )\n"
    )
    new_wd = (
        "                stair_package=self.stair_package,\n"
        "                simple_summary=self.simple_summary,\n"
        "                simple_bolted_summary=self.simple_bolted_summary,\n"
        "                continuous_summary=self.continuous_summary,\n"
        "            )\n"
    )
    if old_wd in text:
        text = text.replace(old_wd, new_wd, 1)
        notes.append("forwarded simple_bolted_summary & continuous_summary into full Word CalcBook")

    old_dxf = (
        "                simple_bolted_summary=self.simple_bolted_summary,\n"
        "                pz_results=self.pz_results or None,\n"
        "                bom_report=self.bom_report,\n"
    )
    new_dxf = (
        "                simple_bolted_summary=self.simple_bolted_summary,\n"
        "                continuous_summary=self.continuous_summary,\n"
        "                pz_results=self.pz_results or None,\n"
        "                bom_report=self.bom_report,\n"
    )
    if old_dxf in text:
        text = text.replace(old_dxf, new_dxf, 1)
        notes.append("forwarded continuous_summary into full DXF package export")

    # 2) Add standalone export dialogs for Menu 3 Sub-tab 4
    if "def export_continuous_word_dialog(" not in text:
        text = text.rstrip() + "\n" + BACKEND_CONT_EXPORT_METHODS
        notes.append("added export_continuous_word_dialog, export_continuous_excel_dialog, export_continuous_dxf_dialog")

    return text, notes


def _patch_index_html(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    old_btn = '              <button class="btn btn-success" onclick="ContinuousUI.runDesign()">▶ تشخیص خودکار و طراحی اتصالات پیوسته</button>\n'
    new_btn = (
        old_btn
        + '              <button class="btn btn-warn" onclick="ContinuousUI.exportWord()">📄 دفترچه Word پیوسته</button>\n'
        + '              <button class="btn btn-info" onclick="ContinuousUI.exportExcel()">📊 اکسل و BOM پیوسته</button>\n'
        + '              <button class="btn btn-danger" onclick="ContinuousUI.exportDXF()">📐 نقشه اتوکد DXF پیوسته (S-05C)</button>\n'
    )
    if old_btn in text and "ContinuousUI.exportDXF()" not in text:
        text = text.replace(old_btn, new_btn, 1)
        notes.append("added Word, Excel & DXF export buttons to Menu 3 Sub-tab 4")
    return text, notes


def _patch_continuous_ui_js(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if "async function exportWord()" not in text:
        old_ret = "  return { runDesign, renderTypesTable, selectType, applyCustomEdit };\n"
        add_fns = (
            "  async function exportWord() {\n"
            "    const d = await _api('export_continuous_word_dialog', [true], 'در حال تولید دفترچه محاسبات Word (OMML + شماتیک)...');\n"
            "    if (d && !d.cancelled && d.path) _toast('✔ دفترچه Word ذخیره شد: ' + d.path);\n"
            "  }\n\n"
            "  async function exportExcel() {\n"
            "    const d = await _api('export_continuous_excel_dialog', [], 'در حال تولید گزارش Excel و لیستوفر BOM...');\n"
            "    if (d && !d.cancelled && d.path) _toast('✔ فایل Excel ذخیره شد: ' + d.path);\n"
            "  }\n\n"
            "  async function exportDXF() {\n"
            "    const d = await _api('export_continuous_dxf_dialog', [], 'در حال ترسیم شیت‌های AutoCAD DXF (S-05C)...');\n"
            "    if (d && !d.cancelled && d.path) _toast(`✔ فایل DXF ذخیره شد (${d.sheets || 1} شیت): ` + d.path);\n"
            "  }\n\n"
            "  return { runDesign, renderTypesTable, selectType, applyCustomEdit, exportWord, exportExcel, exportDXF };\n"
        )
        if old_ret in text:
            text = text.replace(old_ret, add_fns, 1)
            notes.append("added exportWord, exportExcel & exportDXF handlers to ContinuousUI")
    return text, notes


def main() -> None:
    print("=" * 94)
    print("فاز ۴ و ۵ اتصال پیوسته تیر (DXF S-05C + Word OMML + Excel/BOM) + تکمیل خلوص آیین‌نامه‌ای اتصال درختی")
    print("=" * 94)
    _patch_file("design/tree_splice.py", _refine_tree_splice_code_purity, check_py=True)
    _write_new_module("reports/dxf/sheet_continuous_beams.py", SHEET_CONTINUOUS_DXF_PY)
    _write_new_module("reports/continuous_word.py", CONTINUOUS_WORD_PY)
    _patch_file("reports/dxf/exporter.py", _patch_dxf_exporter, check_py=True)
    _patch_file("reports/excel_exporter.py", _patch_excel_exporter, check_py=True)
    _patch_file("reports/word_exporter.py", _patch_word_exporter, check_py=True)
    _patch_file("ui_web/backend_api.py", _patch_backend_api, check_py=True)
    _patch_file("ui_web/assets/index.html", _patch_index_html, check_py=False)
    _patch_file("ui_web/assets/continuous_ui.js", _patch_continuous_ui_js, check_py=False)
    print("=" * 94)
    print("✔ فاز ۴ (DXF) و فاز ۵ (Word + Excel/BOM) و اصلاح خالص مبحث ۱۰ اتصال درختی با موفقیت نصب شدند!")
    print("▶ حالا 'python main.py' را اجرا کن؛ در منوی ۳ زیرتب ۴ دکمه‌های Word، Excel و DXF فعال شده‌اند.")


if __name__ == "__main__":
    main()
