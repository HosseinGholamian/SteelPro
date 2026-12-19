# -*- coding: utf-8 -*-
"""
reports/dxf/sheet_simple_bolted.py
ØªÙˆÙ„ÛŒØ¯ Ø´ÛŒØªâ€ŒÙ‡Ø§ÛŒ Ø§Ø¬Ø±Ø§ÛŒÛŒ AutoCAD (DXF â€” Ø´ÛŒØª A1ØŒ Ù…Ù‚ÛŒØ§Ø³ 1:10ØŒ ÙˆØ§Ø­Ø¯ mm) Ø¨Ø±Ø§ÛŒ ØªÙ…Ø§Ù… Û±Û° Ø®Ø§Ù†ÙˆØ§Ø¯Ù‡ Ø§ØªØµØ§Ù„ Ø³Ø§Ø¯Ù‡ (Ù…ÙØµÙ„ÛŒ) Ù¾ÛŒÚ†ÛŒ:
  - Ø³ØªÙˆÙ† Ú†Ù¾ (Û³ Ù†Ø§Ø­ÛŒÙ‡ Ú©Ø§Ù…Ù„Ø§Ù‹ Ù…Ø¬Ø²Ø§ Ø¨Ø¯ÙˆÙ† Ù‡Ù…â€ŒÙ¾ÙˆØ´Ø§Ù†ÛŒ Ù…ØªÙ† ÛŒØ§ Ø®Ø·):
      Û±) Ø¨Ø§Ù„Ø§   : Ù†Ù…Ø§ÛŒ Ø§ÛŒØ²ÙˆÙ…ØªØ±ÛŒÚ© Û².ÛµØ¨Ø¹Ø¯ÛŒ (Û³Û° Ø¯Ø±Ø¬Ù‡ Ø§Ø³ØªØ§Ù†Ø¯Ø§Ø±Ø¯ Ø§ØªÙˆÚ©Ø¯) Ø´Ø§Ù…Ù„ ØªÚ©ÛŒÙ‡â€ŒÚ¯Ø§Ù‡ØŒ ØªÛŒØ±ØŒ ÙˆØ±Ù‚/Ù†Ø¨Ø´ÛŒ/Ø³Ù¾Ø±ÛŒØŒ Ù¾ÛŒÚ†â€ŒÙ‡Ø§ Ùˆ Ø¬ÙˆØ´â€ŒÙ‡Ø§
      Û²) Ù…ÛŒØ§Ù†Ù‡  : Ù†Ù…Ø§ÛŒ Ø¬Ø§Ù†Ø¨ÛŒ ØªÙØµÛŒÙ„ÛŒ Ø¨Ø§ Ø®Ø· Ø¨Ø±Ø´ Ø²ÛŒÚ¯Ø²Ø§Ú¯ØŒ Ø§Ø¨Ø¹Ø§Ø¯ Ú©Ø§Ù…Ù„ (Ø§Ø² Ø¬Ù…Ù„Ù‡ F1..F4ØŒ Ú¯Ø§Ù… sØŒ ÙØ§ØµÙ„Ù‡ Ù„Ø¨Ù‡ leØŒ Ø·ÙˆÙ„ Ø¨Ø±Ø´ Ø¨Ø§Ù„ Ùˆ Ù‚ÙˆØ³ R>=15mm) Ùˆ Ø¹Ù„Ø§Ø¦Ù… AWS Ø¬ÙˆØ´
      Û³) Ù¾Ø§ÛŒÛŒÙ†  : Ù…Ù‚Ø·Ø¹ 1-1 Ú©Ø§Ù…Ù„ (Ø¢Ø±Ø§ÛŒØ´ Ø³ØªÙˆÙ†â€ŒÙ‡Ø§ÛŒ Ù¾ÛŒÚ†ØŒ Ú¯Ø§Ù… Ø§ÙÙ‚ÛŒ gØŒ Ø³Ø®Øªâ€ŒÚ©Ù†Ù†Ø¯Ù‡â€ŒÙ‡Ø§ Ùˆ Ù†Ø¨Ø´ÛŒ Ù…Ù‡Ø§Ø± ÙÙˆÙ‚Ø§Ù†ÛŒ V-Slot) + Ú©Ø§Ø¯Ø± Ù†Ú©Ø§Øª Ø§Ø¬Ø±Ø§ÛŒÛŒ
  - Ø³ØªÙˆÙ† Ø±Ø§Ø³Øª: Ø¬Ø¯ÙˆÙ„ Schedule Ø³Ø§Ø®Øª Ú©Ø§Ø±Ú¯Ø§Ù‡ÛŒ ØªØ®ØµØµÛŒ Ù‡Ø± Ø®Ø§Ù†ÙˆØ§Ø¯Ù‡ Ø¨Ø§ Ù…Ø±ØªØ¨â€ŒØ³Ø§Ø²ÛŒ Ø§Ø³ØªØ§Ù†Ø¯Ø§Ø±Ø¯ Ù…Ù‚Ø§Ø·Ø¹.

Ù…Ù†Ø·Ø¨Ù‚ Ø¨Ø§ Ù…Ø¨Ø­Ø« Ø¯Ù‡Ù… Ù…Ù‚Ø±Ø±Ø§Øª Ù…Ù„ÛŒ Ø³Ø§Ø®ØªÙ…Ø§Ù† Ø§ÛŒØ±Ø§Ù† (ÙˆÛŒØ±Ø§ÛŒØ´ Û±Û´Û°Û± â€” ÙØµÙ„â€ŒÙ‡Ø§ÛŒ Û±Û°-Û² Ùˆ Û±Û°-Û³) Ùˆ Ø¢ÛŒÛŒÙ†â€ŒÙ†Ø§Ù…Ù‡ AISC 360 (Part 10).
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
    _draw_section_cut_arrows,
    _draw_weld_bead_line,
    _natural_sec_key,
    _rect,
    _stiffener_bevel_dims,
)


def _draw_bolt_circle(msp, cx: float, cy: float, r: float = 9.0, layer: str = "S-BOLTS") -> None:
    msp.add_circle((cx, cy), radius=r, dxfattribs={"layer": layer})
    msp.add_line((cx - r * 1.45, cy), (cx + r * 1.45, cy), dxfattribs={"layer": "S-GRID"})
    msp.add_line((cx, cy - r * 1.45), (cx, cy + r * 1.45), dxfattribs={"layer": "S-GRID"})


def _draw_bolt_side(msp, cx: float, cy: float, grip: float, d_b: float = 18.0, horiz: bool = True, layer: str = "S-BOLTS") -> None:
    """ØªØ±Ø³ÛŒÙ… Ù†Ù…Ø§ÛŒ Ø¬Ø§Ù†Ø¨ÛŒ Ù¾ÛŒÚ† (Ø³Ø§Ù‚ + Ø³Ø± Ù¾ÛŒÚ† + Ù…Ù‡Ø±Ù‡)."""
    h_hd = max(9.0, d_b * 0.65)
    w_hd = max(14.0, d_b * 1.45)
    if horiz:
        msp.add_line((cx - grip * 0.5 - h_hd, cy), (cx + grip * 0.5 + h_hd, cy), dxfattribs={"layer": "S-GRID"})
        _rect(msp, cx - grip * 0.5 - h_hd, cy - w_hd * 0.5, h_hd, w_hd, layer)
        _rect(msp, cx + grip * 0.5, cy - w_hd * 0.5, h_hd, w_hd, layer)
    else:
        msp.add_line((cx, cy - grip * 0.5 - h_hd), (cx, cy + grip * 0.5 + h_hd), dxfattribs={"layer": "S-GRID"})
        _rect(msp, cx - w_hd * 0.5, cy - grip * 0.5 - h_hd, w_hd, h_hd, layer)
        _rect(msp, cx - w_hd * 0.5, cy + grip * 0.5, w_hd, h_hd, layer)


def _draw_iso_simple_bolted(msp, ox: float, oy: float, ctype: str, grp: Any, scale: float = 0.88) -> None:
    """ØªØ±Ø³ÛŒÙ… Ù†Ù…Ø§ÛŒ Ø§ÛŒØ²ÙˆÙ…ØªØ±ÛŒÚ© Û².ÛµØ¨Ø¹Ø¯ÛŒ (Û³Û° Ø¯Ø±Ø¬Ù‡ Ø§ØªÙˆÚ©Ø¯) Ø¨Ø±Ø§ÛŒ Ù‡Ø± Û±Û° Ø®Ø§Ù†ÙˆØ§Ø¯Ù‡ Ø§ØªØµØ§Ù„ Ø³Ø§Ø¯Ù‡ Ù¾ÛŒÚ†ÛŒ."""
    dr = grp.design_result
    d = dr.demand
    g = dr.geometry or {}
    S = scale

    d_b = min(560.0, max(240.0, float(d.d_mm))) * S
    bf = min(240.0, max(120.0, float(d.bf_mm))) * S
    tf = max(12.0, float(d.tf_mm)) * S
    tw = max(8.0, float(d.tw_mm)) * S
    gap = float(g.get("gap_mm", dr.gap_mm or 15.0)) * S
    col_w = max(240.0, bf * 1.45)
    col_h_bot = -d_b * 0.95
    col_h_top = d_b * 0.95
    bm_len = max(460.0, d_b * 1.35)

    if d.support_kind == "BEAM_WEB":
        p_d = max(d_b * 1.18, d_b + 70.0 * S)
        p_bf = max(bf * 1.10, 180.0 * S)
        p_tf = max(14.0 * S, tf * 1.1)
        p_tw = max(10.0 * S, tw)
        y_span = 460.0 * S
        z_top = 0.5 * d_b
        z_bot = z_top - p_d
        draw_iso_box(msp, ox, oy, -p_bf * 0.5 - p_tw * 0.5, p_bf * 0.5 - p_tw * 0.5, -y_span, y_span, z_top - p_tf, z_top, "S-STEEL-SEC")
        draw_iso_box(msp, ox, oy, -p_bf * 0.5 - p_tw * 0.5, p_bf * 0.5 - p_tw * 0.5, -y_span, y_span, z_bot, z_bot + p_tf, "S-STEEL-SEC")
        draw_iso_box(msp, ox, oy, -p_tw, 0.0, -y_span, y_span, z_bot + p_tf, z_top - p_tf, "S-STEEL-SEC")
    else:
        draw_iso_box(msp, ox, oy, -col_w, 0.0, -col_w * 0.5, col_w * 0.5, col_h_bot, col_h_top, "S-STEEL-SEC")

    x0_bm = gap if ctype != "BOLT_ENDPLATE" else float(g.get("tp_mm", 10.0)) * S
    if ctype == "BOLT_DBL_PLATE":
        x_st = max(95.0 * S, (float(g.get("F1_mm", 40.0)) + 0.5 * float(g.get("F2_mm", 95.0))) * S)
        h_st = min(d_b * 1.02, max(float(g.get("h_mm", 240.0)) * S + 40.0 * S, d_b * 0.85))
        t_st = max(10.0 * S, float(g.get("t_stiff_mm", 10.0)) * S)
        draw_iso_box(msp, ox, oy, 0.0, x_st, -t_st * 0.5, t_st * 0.5, -h_st * 0.5, h_st * 0.5, "S-PLATE")
        x0_bm = x_st + gap

    is_coped = bool(d.is_coped_top and ctype not in ("BOLT_DBL_PLATE", "BOLT_SEAT", "BOLT_STIFF_SEAT"))
    cope_l = min(bm_len * 0.35, max(85.0 * S, float(g.get("cope_length_mm", 100.0)) * S)) if is_coped else 0.0
    cope_d = max(35.0 * S, float(g.get("cope_depth_mm", 35.0)) * S) if is_coped else 0.0

    draw_iso_box(msp, ox, oy, x0_bm + cope_l, x0_bm + bm_len, -bf * 0.5, bf * 0.5, d_b * 0.5 - tf, d_b * 0.5, "S-STEEL-MAIN")
    draw_iso_box(msp, ox, oy, x0_bm, x0_bm + bm_len, -bf * 0.5, bf * 0.5, -d_b * 0.5, -d_b * 0.5 + tf, "S-STEEL-MAIN")
    draw_iso_box(msp, ox, oy, x0_bm, x0_bm + bm_len, -tw * 0.5, tw * 0.5, -d_b * 0.5 + tf, d_b * 0.5 - (cope_d if is_coped else tf), "S-STEEL-MAIN")

    bolt_pts: List[Tuple[float, float]] = []
    if ctype == "BOLT_DBL_PLATE":
        h_pl = min(d_b * 0.78, float(g.get("h_mm", 240.0)) * S)
        b_pl = max(140.0 * S, float(g.get("b_mm", 175.0)) * S)
        t_pl = max(10.0 * S, float(g.get("t_mm", 10.0)) * S)
        f2 = float(g.get("F2_mm", 95.0)) * S
        f4 = float(g.get("F4_mm", 65.0)) * S
        nr = min(6, max(2, int(g.get("n_bolts_per_col", 4))))
        xm = x0_bm - gap * 0.5
        draw_iso_box(msp, ox, oy, xm - b_pl * 0.5, xm + b_pl * 0.5, -tw * 0.5 - t_pl, -tw * 0.5, -h_pl * 0.5, h_pl * 0.5, "S-PLATE")
        draw_iso_box(msp, ox, oy, xm - b_pl * 0.5, xm + b_pl * 0.5, tw * 0.5, tw * 0.5 + t_pl, -h_pl * 0.5, h_pl * 0.5, "S-PLATE")
        for xc in (xm - f2 * 0.5, xm + f2 * 0.5):
            for i in range(nr):
                zb = (i - (nr - 1) * 0.5) * min(f4, (h_pl - 45.0 * S) / max(1, nr - 1))
                bolt_pts.append(iso_pt(xc, -tw * 0.5 - t_pl - 2.0, zb, ox, oy))
    elif ctype in ("BOLT_SHEAR_TAB", "BOLT_SKEW_TAB", "BOLT_TEE"):
        L_pl = min(d_b * 0.78, float(g.get("L_mm", 210.0)) * S)
        b_pl = max(90.0 * S, float(g.get("b_pl_mm", g.get("stem_len_mm", 100.0))) * S)
        tp = max(10.0 * S, float(g.get("tp_mm", g.get("ts_mm", 10.0))) * S)
        nr = min(6, max(2, int(g.get("n_rows", 3))))
        nc = int(g.get("n_cols", 1))
        a_m = float(g.get("a_mm", 55.0)) * S
        s_m = float(g.get("s_mm", 65.0)) * S
        draw_iso_box(msp, ox, oy, 0.0, b_pl, -tw * 0.5 - tp, -tw * 0.5, -L_pl * 0.5, L_pl * 0.5, "S-PLATE")
        if ctype == "BOLT_TEE":
            bf_t = float(g.get("bf_mm", 91.0)) * S
            tf_t = float(g.get("tf_mm", 8.0)) * S
            draw_iso_box(msp, ox, oy, 0.0, tf_t, -bf_t * 0.5 - tw * 0.5, bf_t * 0.5 - tw * 0.5, -L_pl * 0.5, L_pl * 0.5, "S-PLATE")
        for ic in range(nc):
            xc = a_m + ((ic - 0.5) * 55.0 * S if nc == 2 else 0.0)
            for i in range(nr):
                zb = (i - (nr - 1) * 0.5) * min(s_m, (L_pl - 45.0 * S) / max(1, nr - 1))
                bolt_pts.append(iso_pt(xc, -tw * 0.5 - tp - 2.0, zb, ox, oy))
        msp.add_line(iso_pt(0.0, -tw * 0.5 - tp, -L_pl * 0.5, ox, oy), iso_pt(0.0, -tw * 0.5 - tp, L_pl * 0.5, ox, oy), dxfattribs={"layer": "S-WELD"})
    elif ctype in ("BOLT_2L_ALL", "BOLT_2L_WB", "BOLT_1L"):
        L_a = min(d_b * 0.78, float(g.get("L_mm", 180.0)) * S)
        leg = float(g.get("leg_mm", 90.0)) * S
        ta = max(8.0 * S, float(g.get("t_a_mm", 8.0)) * S)
        nr = min(6, max(2, int(g.get("n_rows", 3))))
        s_m = float(g.get("s_mm", 65.0)) * S
        draw_iso_box(msp, ox, oy, 0.0, leg, -tw * 0.5 - ta, -tw * 0.5, -L_a * 0.5, L_a * 0.5, "S-PLATE")
        draw_iso_box(msp, ox, oy, 0.0, ta, -tw * 0.5 - leg, -tw * 0.5 - ta, -L_a * 0.5, L_a * 0.5, "S-PLATE")
        if ctype != "BOLT_1L":
            draw_iso_box(msp, ox, oy, 0.0, leg, tw * 0.5, tw * 0.5 + ta, -L_a * 0.5, L_a * 0.5, "S-PLATE")
            draw_iso_box(msp, ox, oy, 0.0, ta, tw * 0.5 + ta, tw * 0.5 + leg, -L_a * 0.5, L_a * 0.5, "S-PLATE")
        for i in range(nr):
            zb = (i - (nr - 1) * 0.5) * min(s_m, (L_a - 45.0 * S) / max(1, nr - 1))
            if g.get("variant") != "WELD_WEB_BOLT_SUP":
                bolt_pts.append(iso_pt(leg * 0.58, -tw * 0.5 - ta - 2.0, zb, ox, oy))
            if g.get("variant") != "WELD_SUP_BOLT_WEB":
                bolt_pts.append(iso_pt(ta + 2.0, -tw * 0.5 - leg * 0.62, zb, ox, oy))
    elif ctype == "BOLT_ENDPLATE":
        L_ep = min(d_b * 0.78, float(g.get("L_mm", 200.0)) * S)
        b_ep = float(g.get("b_ep_mm", 150.0)) * S
        tp = max(10.0 * S, float(g.get("tp_mm", 10.0)) * S)
        g_m = float(g.get("g_mm", 80.0)) * S
        nr = min(6, max(2, int(g.get("n_rows", 3))))
        s_m = float(g.get("s_mm", 65.0)) * S
        draw_iso_box(msp, ox, oy, 0.0, tp, -b_ep * 0.5, b_ep * 0.5, -L_ep * 0.5, L_ep * 0.5, "S-PLATE")
        for sgn in (-1.0, 1.0):
            for i in range(nr):
                zb = (i - (nr - 1) * 0.5) * min(s_m, (L_ep - 45.0 * S) / max(1, nr - 1))
                bolt_pts.append(iso_pt(tp + 2.0, sgn * g_m * 0.5, zb, ox, oy))
    else:
        top_leg = 80.0 * S
        top_w = min(bf, 140.0 * S)
        draw_iso_box(msp, ox, oy, 0.0, top_leg, -top_w * 0.5, top_w * 0.5, d_b * 0.5, d_b * 0.5 + 10.0 * S, "S-PLATE")
        draw_iso_box(msp, ox, oy, 0.0, 10.0 * S, -top_w * 0.5, top_w * 0.5, d_b * 0.5 + 10.0 * S, d_b * 0.5 + top_leg, "S-PLATE")
        w_s = float(g.get("w_seat_mm", g.get("L_seat_mm", 200.0))) * S
        bs = float(g.get("bs_mm", g.get("leg_mm", 180.0))) * S
        tp = max(12.0 * S, float(g.get("tp_mm", g.get("t_a_mm", 15.0))) * S)
        draw_iso_box(msp, ox, oy, 0.0, bs, -w_s * 0.5, w_s * 0.5, -d_b * 0.5 - tp, -d_b * 0.5, "S-PLATE")
        if ctype == "BOLT_SEAT":
            draw_iso_box(msp, ox, oy, 0.0, tp, -w_s * 0.5, w_s * 0.5, -d_b * 0.5 - bs, -d_b * 0.5 - tp, "S-PLATE")
            for sgn in (-1.0, 1.0):
                bolt_pts.append(iso_pt(tp + 2.0, sgn * w_s * 0.28, -d_b * 0.5 - bs * 0.45, ox, oy))
                bolt_pts.append(iso_pt(tp + 2.0, sgn * w_s * 0.28, -d_b * 0.5 - bs * 0.78, ox, oy))
        else:
            hs = min(380.0 * S, float(g.get("hs_mm", 320.0)) * S)
            ts = max(14.0 * S, float(g.get("ts_mm", 20.0)) * S)
            ns = int(g.get("n_stiffeners", 1))
            ys = [0.0] if ns == 1 else ([-w_s * 0.25, w_s * 0.25] if ns == 2 else [-w_s * 0.30, 0.0, w_s * 0.30])
            for yc in ys:
                draw_iso_box(msp, ox, oy, 0.0, bs * 0.85, yc - ts * 0.5, yc + ts * 0.5, -d_b * 0.5 - tp - hs, -d_b * 0.5 - tp, "S-PLATE")
            if g.get("include_web_plate"):
                hwp = min(d_b * 0.65, float(g.get("web_plate_h_mm", 200.0)) * S)
                bwp = float(g.get("web_plate_b_mm", 95.0)) * S
                draw_iso_box(msp, ox, oy, 0.0, bwp, -tw * 0.5 - 10.0 * S, -tw * 0.5, -hwp * 0.5, hwp * 0.5, "S-PLATE")
                nwb = min(5, max(2, int(g.get("web_bolt_count", 4))))
                for i in range(nwb):
                    zb = (i - (nwb - 1) * 0.5) * (hwp * 0.70 / max(1, nwb - 1))
                    bolt_pts.append(iso_pt(bwp * 0.62, -tw * 0.5 - 12.0 * S, zb, ox, oy))

    for (bx, by) in bolt_pts:
        msp.add_circle((bx, by), radius=7.5 * S, dxfattribs={"layer": "S-BOLTS"})

    add_text(msp, f"ISOMETRIC VIEW â€” {ctype}", ox + 80.0, oy - d_b * 0.92, height=32.0, layer="S-TITLE", align=TextEntityAlignment.MIDDLE_CENTER)


def _draw_bolted_left_column(msp, ctype: str, rep_grp: Any, box: Dict[str, float]) -> None:
    """ØªØ±Ø³ÛŒÙ… Ø³ØªÙˆÙ† Ú†Ù¾ Ø´ÛŒØª A1 (Ø§ÛŒØ²ÙˆÙ…ØªØ±ÛŒÚ© Ø¨Ø§Ù„Ø§ + Ù†Ù…Ø§ÛŒ Ø¬Ø§Ù†Ø¨ÛŒ Ù…ÛŒØ§Ù†Ù‡ + Ù…Ù‚Ø·Ø¹ 1-1 Ùˆ Ù†Ú©Ø§Øª Ø§Ø¬Ø±Ø§ÛŒÛŒ Ù¾Ø§ÛŒÛŒÙ†)."""
    dr = rep_grp.design_result
    d = dr.demand
    g = dr.geometry or {}
    x_min, y_max, y_min = box["x_min"], box["y_max"], box["full_y_min"]
    col_w = 2820.0
    xc = x_min + col_w * 0.5

    add_detail_title(
        msp,
        title=f"TYPICAL DETAIL â€” {ctype}",
        scale_text="SCALE 1:10",
        x_center=xc,
        y_line=y_max - 110.0,
        width=2680.0,
        right_note=f"REF: {rep_grp.type_id} ({rep_grp.beam_section}) | {dr.bolt_spec}",
    )

    _draw_iso_simple_bolted(msp, ox=xc - 180.0, oy=y_max - 820.0, ctype=ctype, grp=rep_grp, scale=0.88)

    y_mid = y_max - 2280.0
    x_sup = x_min + 620.0
    d_draw = min(560.0, max(280.0, float(d.d_mm)))
    bf_draw = min(240.0, max(130.0, float(d.bf_mm)))
    tf_draw = max(14.0, float(d.tf_mm))
    tw_draw = max(10.0, float(d.tw_mm))
    gap = float(g.get("gap_mm", dr.gap_mm or 15.0))
    sup_w = 240.0
    bm_len = 840.0
    y_top = y_mid + 0.5 * d_draw
    y_bot = y_mid - 0.5 * d_draw

    _rect(msp, x_sup - sup_w, y_bot - 300.0, sup_w, d_draw + 600.0, "S-STEEL-SEC")
    add_rect_hatch(msp, x_sup - sup_w, y_bot - 300.0, sup_w, d_draw + 600.0, pattern="ANSI31", scale=18.0)
    _draw_break_line(msp, (x_sup - sup_w - 20.0, y_top + 300.0), (x_sup + 20.0, y_top + 300.0))
    _draw_break_line(msp, (x_sup - sup_w - 20.0, y_bot - 300.0), (x_sup + 20.0, y_bot - 300.0))
    add_text(msp, d.support_section or d.support_kind, x_sup - sup_w * 0.5, y_top + 220.0, height=24.0, layer="S-TEXT-NOTE", align=TextEntityAlignment.MIDDLE_CENTER)

    x_bm0 = x_sup + (float(g.get("tp_mm", 10.0)) if ctype == "BOLT_ENDPLATE" else gap)
    if ctype == "BOLT_DBL_PLATE":
        x_st = max(110.0, float(g.get("F1_mm", 40.0)) + 0.5 * float(g.get("F2_mm", 95.0)))
        h_st = min(d_draw * 1.15, max(float(g.get("h_mm", 240.0)) + 50.0, d_draw * 0.90))
        _rect(msp, x_sup, y_mid - 0.5 * h_st, x_st, h_st, "S-PLATE")
        _draw_weld_bead_line(msp, (x_sup, y_mid - 0.5 * h_st), (x_sup, y_mid + 0.5 * h_st))
        x_bm0 = x_sup + x_st + gap

    is_coped = bool(d.is_coped_top and ctype not in ("BOLT_DBL_PLATE", "BOLT_SEAT", "BOLT_STIFF_SEAT"))
    c_l = max(95.0, float(g.get("cope_length_mm", 105.0))) if is_coped else 0.0
    c_d = max(40.0, float(g.get("cope_depth_mm", 40.0))) if is_coped else 0.0
    if is_coped:
        _rect(msp, x_bm0 + c_l, y_top - tf_draw, bm_len - c_l, tf_draw, "S-STEEL-MAIN")
        _rect(msp, x_bm0, y_bot, bm_len, tf_draw, "S-STEEL-MAIN")
        pts = [
            (x_bm0, y_bot + tf_draw), (x_bm0 + bm_len, y_bot + tf_draw),
            (x_bm0 + bm_len, y_top - tf_draw), (x_bm0 + c_l, y_top - tf_draw),
            (x_bm0 + c_l, y_top - c_d), (x_bm0, y_top - c_d),
        ]
        msp.add_lwpolyline(pts, close=True, dxfattribs={"layer": "S-STEEL-MAIN"})
        add_linear_dim(msp, (x_bm0, y_top), (x_bm0 + c_l, y_top), distance=110.0, angle=0.0, override_text=f"Cope L={c_l:.0f} (R>=15)")
    else:
        _rect(msp, x_bm0, y_bot, bm_len, d_draw, "S-STEEL-MAIN")
        msp.add_line((x_bm0, y_top - tf_draw), (x_bm0 + bm_len, y_top - tf_draw), dxfattribs={"layer": "S-STEEL-MAIN"})
        msp.add_line((x_bm0, y_bot + tf_draw), (x_bm0 + bm_len, y_bot + tf_draw), dxfattribs={"layer": "S-STEEL-MAIN"})
    _draw_break_line(msp, (x_bm0 + bm_len, y_bot - 30.0), (x_bm0 + bm_len, y_top + 30.0))
    _draw_section_cut_arrows(msp, x_bm0 + bm_len * 0.58, y_bot - 70.0, y_top + 70.0, tag="1")

    if ctype == "BOLT_DBL_PLATE":
        h_pl = min(d_draw * 0.80, float(g.get("h_mm", 240.0)))
        b_pl = float(g.get("b_mm", 175.0))
        f1 = float(g.get("F1_mm", 40.0))
        f2 = float(g.get("F2_mm", 95.0))
        f3 = float(g.get("F3_mm", 40.0))
        f4 = float(g.get("F4_mm", 65.0))
        nr = min(6, max(2, int(g.get("n_bolts_per_col", 4))))
        x_mid = x_bm0 - 0.5 * gap
        _rect(msp, x_mid - 0.5 * b_pl, y_mid - 0.5 * h_pl, b_pl, h_pl, "S-PLATE")
        s_draw = min(f4, (h_pl - 2.0 * f3) / max(1, nr - 1))
        for xc_b in (x_mid - 0.5 * f2, x_mid + 0.5 * f2):
            for i in range(nr):
                _draw_bolt_circle(msp, xc_b, y_mid + (i - 0.5 * (nr - 1)) * s_draw, r=10.0)
        add_linear_dim(msp, (x_mid - 0.5 * b_pl, y_mid - 0.5 * h_pl), (x_mid + 0.5 * b_pl, y_mid - 0.5 * h_pl), distance=-120.0, angle=0.0, override_text=f"b={b_pl:.0f} (F1={f1:.0f}, F2={f2:.0f})")
        add_linear_dim(msp, (x_mid + 0.5 * b_pl, y_mid - 0.5 * h_pl), (x_mid + 0.5 * b_pl, y_mid + 0.5 * h_pl), distance=130.0, angle=90.0, override_text=f"h={g.get('h_mm',0):.0f} (F3={f3:.0f}, F4={f4:.0f})")
        _draw_aws_weld_symbol(msp, [(x_sup, y_mid + 40.0)], (x_sup - 260.0, y_mid + 120.0), shelf_len=-160.0, size_arrow=f"{g.get('aw_stiff_mm',6):.0f}", both_sides=True, tail_note="STIFF. WELD")
    elif ctype in ("BOLT_SHEAR_TAB", "BOLT_SKEW_TAB", "BOLT_TEE"):
        L_pl = min(d_draw * 0.80, float(g.get("L_mm", 210.0)))
        b_pl = float(g.get("b_pl_mm", g.get("stem_len_mm", 100.0)))
        a_m = float(g.get("a_mm", 55.0))
        s_m = float(g.get("s_mm", 65.0))
        nr = min(6, max(2, int(g.get("n_rows", 3))))
        nc = int(g.get("n_cols", 1))
        s_h = float(g.get("s_h_mm", 60.0))
        _rect(msp, x_sup, y_mid - 0.5 * L_pl, b_pl, L_pl, "S-PLATE")
        _draw_weld_bead_line(msp, (x_sup, y_mid - 0.5 * L_pl), (x_sup, y_mid + 0.5 * L_pl))
        s_draw = min(s_m, (L_pl - 60.0) / max(1, nr - 1))
        for ic in range(nc):
            xc_b = x_sup + a_m + ((ic - 0.5) * s_h if nc == 2 else 0.0)
            for i in range(nr):
                _draw_bolt_circle(msp, xc_b, y_mid + (i - 0.5 * (nr - 1)) * s_draw, r=10.0)
        add_linear_dim(msp, (x_sup, y_mid - 0.5 * L_pl), (x_sup + b_pl, y_mid - 0.5 * L_pl), distance=-110.0, angle=0.0, override_text=f"b={b_pl:.0f} (a={a_m:.0f})")
        add_linear_dim(msp, (x_sup + b_pl, y_mid - 0.5 * L_pl), (x_sup + b_pl, y_mid + 0.5 * L_pl), distance=130.0, angle=90.0, override_text=f"L={g.get('L_mm',0):.0f} (s={s_m:.0f})")
        aw_v = g.get("aw_sup_mm", g.get("awB_mm", 8))
        _draw_aws_weld_symbol(msp, [(x_sup, y_mid + 40.0)], (x_sup - 260.0, y_mid + 120.0), shelf_len=-160.0, size_arrow=f"{aw_v:.0f}", both_sides=True, tail_note=dr.electrode)
    elif ctype in ("BOLT_2L_ALL", "BOLT_2L_WB", "BOLT_1L"):
        L_a = min(d_draw * 0.80, float(g.get("L_mm", 180.0)))
        leg = float(g.get("leg_mm", 90.0))
        s_m = float(g.get("s_mm", 65.0))
        nr = min(6, max(2, int(g.get("n_rows", 3))))
        a_m = float(g.get("a_mm", gap + 35.0))
        _rect(msp, x_sup, y_mid - 0.5 * L_a, leg, L_a, "S-PLATE")
        s_draw = min(s_m, (L_a - 60.0) / max(1, nr - 1))
        for i in range(nr):
            yb = y_mid + (i - 0.5 * (nr - 1)) * s_draw
            if g.get("variant") != "WELD_WEB_BOLT_SUP":
                _draw_bolt_circle(msp, x_sup + min(leg - 20.0, a_m), yb, r=10.0)
            if g.get("variant") != "WELD_SUP_BOLT_WEB":
                _draw_bolt_side(msp, x_sup, yb, grip=28.0, horiz=True)
        if g.get("variant") == "WELD_SUP_BOLT_WEB":
            _draw_weld_bead_line(msp, (x_sup, y_mid - 0.5 * L_a), (x_sup, y_mid + 0.5 * L_a))
            _draw_aws_weld_symbol(msp, [(x_sup, y_mid + 40.0)], (x_sup - 260.0, y_mid + 120.0), shelf_len=-160.0, size_arrow=f"{g.get('awB_mm',6):.0f}", both_sides=False, tail_note=f"RET {g.get('return_c_mm',12):.0f}")
        elif g.get("variant") == "WELD_WEB_BOLT_SUP":
            _draw_weld_bead_line(msp, (x_sup + leg, y_mid - 0.5 * L_a), (x_sup + leg, y_mid + 0.5 * L_a))
            _draw_aws_weld_symbol(msp, [(x_sup + leg, y_mid)], (x_sup + leg + 220.0, y_mid + 110.0), shelf_len=160.0, size_arrow=f"{g.get('awA_mm',6):.0f}", both_sides=False, tail_note="C-WELD A")
        add_linear_dim(msp, (x_sup + leg, y_mid - 0.5 * L_a), (x_sup + leg, y_mid + 0.5 * L_a), distance=130.0, angle=90.0, override_text=f"L={g.get('L_mm',0):.0f} (s={s_m:.0f})")
    elif ctype == "BOLT_ENDPLATE":
        L_ep = min(d_draw * 0.80, float(g.get("L_mm", 200.0)))
        tp = max(12.0, float(g.get("tp_mm", 10.0)))
        nr = min(6, max(2, int(g.get("n_rows", 3))))
        s_m = float(g.get("s_mm", 65.0))
        _rect(msp, x_sup, y_mid - 0.5 * L_ep, tp, L_ep, "S-PLATE")
        _draw_weld_bead_line(msp, (x_sup + tp, y_mid - 0.5 * L_ep), (x_sup + tp, y_mid + 0.5 * L_ep))
        s_draw = min(s_m, (L_ep - 60.0) / max(1, nr - 1))
        for i in range(nr):
            _draw_bolt_side(msp, x_sup, y_mid + (i - 0.5 * (nr - 1)) * s_draw, grip=30.0, horiz=True)
        _draw_aws_weld_symbol(msp, [(x_sup + tp, y_mid + 30.0)], (x_sup + 240.0, y_mid + 130.0), shelf_len=160.0, size_arrow=f"{g.get('aw_web_mm',6):.0f}", both_sides=True, tail_note="NO RETURN")
        add_linear_dim(msp, (x_sup + tp, y_mid - 0.5 * L_ep), (x_sup + tp, y_mid + 0.5 * L_ep), distance=120.0, angle=90.0, override_text=f"L={g.get('L_mm',0):.0f}")
    else:
        _rect(msp, x_sup, y_top, 80.0, 12.0, "S-PLATE")
        _rect(msp, x_sup, y_top, 12.0, 80.0, "S-PLATE")
        _draw_bolt_side(msp, x_sup, y_top + 48.0, grip=24.0, horiz=True)
        _draw_bolt_side(msp, x_sup + 50.0, y_top, grip=24.0, horiz=False)
        add_leader_callout(msp, (x_sup + 45.0, y_top + 60.0), (x_sup + 260.0, y_top + 165.0), shelf_len=460.0, label="TOP L80x8 (V-SLOTS ON COL)", text_h=22.0)
        if ctype == "BOLT_SEAT":
            leg = float(g.get("leg_mm", 120.0))
            ta = max(12.0, float(g.get("t_a_mm", 10.0)))
            _rect(msp, x_sup, y_bot - ta, leg, ta, "S-PLATE")
            _rect(msp, x_sup, y_bot - leg, ta, leg, "S-PLATE")
            _draw_bolt_side(msp, x_sup + 0.60 * leg, y_bot, grip=26.0, horiz=False)
            if g.get("variant") != "WELD_SUP_BOLT_BM":
                _draw_bolt_side(msp, x_sup, y_bot - 0.35 * leg, grip=26.0, horiz=True)
                _draw_bolt_side(msp, x_sup, y_bot - 0.72 * leg, grip=26.0, horiz=True)
            else:
                _draw_weld_bead_line(msp, (x_sup, y_bot - leg), (x_sup, y_bot))
        else:
            bs = min(260.0, float(g.get("bs_mm", 220.0)))
            tp = max(16.0, float(g.get("tp_mm", 20.0)))
            hs = min(380.0, float(g.get("hs_mm", 350.0)))
            hs1, hs2, bs1, bs2 = _stiffener_bevel_dims(float(g.get("hs_mm", 350.0)), float(g.get("bs_mm", 220.0)))
            _rect(msp, x_sup, y_bot - tp, bs, tp, "S-PLATE")
            pts_s = [(x_sup, y_bot - tp), (x_sup + bs, y_bot - tp), (x_sup + bs, y_bot - tp - 0.38 * hs), (x_sup + 0.40 * bs, y_bot - tp - hs), (x_sup, y_bot - tp - hs)]
            msp.add_lwpolyline(pts_s, close=True, dxfattribs={"layer": "S-PLATE"})
            _draw_weld_bead_line(msp, (x_sup, y_bot - tp - hs), (x_sup, y_bot - tp))
            _draw_bolt_side(msp, x_sup + 0.55 * bs, y_bot, grip=30.0, horiz=False)
            add_linear_dim(msp, (x_sup, y_bot - tp - hs), (x_sup, y_bot - tp), distance=-130.0, angle=90.0, override_text=f"hs={g.get('hs_mm',0):.0f} ({hs1}+{hs2})")
            add_linear_dim(msp, (x_sup, y_bot - tp - hs), (x_sup + bs, y_bot - tp - hs), distance=-95.0, angle=0.0, override_text=f"bs={g.get('bs_mm',0):.0f} ({bs1}+{bs2})")
            _draw_aws_weld_symbol(msp, [(x_sup, y_bot - tp - 0.5 * hs)], (x_sup - 260.0, y_bot - tp - 0.3 * hs), shelf_len=-160.0, size_arrow=f"{g.get('aw_col_mm',10):.0f}", both_sides=True, tail_note=dr.electrode)
            if g.get("include_web_plate"):
                hwp = min(d_draw * 0.65, float(g.get("web_plate_h_mm", 200.0)))
                bwp = float(g.get("web_plate_b_mm", 95.0))
                _rect(msp, x_sup, y_mid - 0.5 * hwp, bwp, hwp, "S-PLATE")
                nwb = min(5, max(2, int(g.get("web_bolt_count", 4))))
                for i in range(nwb):
                    _draw_bolt_circle(msp, x_sup + 0.58 * bwp, y_mid + (i - 0.5 * (nwb - 1)) * (hwp * 0.7 / max(1, nwb - 1)), r=8.5)

    add_text(msp, "SIDE ELEVATION", x_bm0 + bm_len * 0.40, y_bot - (490.0 if ctype == "BOLT_STIFF_SEAT" else 230.0), height=30.0, layer="S-TITLE", align=TextEntityAlignment.MIDDLE_CENTER)

    y_sec = y_min + 720.0
    x_sec = x_min + 660.0
    _rect(msp, x_sec - 0.5 * bf_draw, y_sec + 0.5 * d_draw - tf_draw, bf_draw, tf_draw, "S-STEEL-MAIN")
    _rect(msp, x_sec - 0.5 * bf_draw, y_sec - 0.5 * d_draw, bf_draw, tf_draw, "S-STEEL-MAIN")
    _rect(msp, x_sec - 0.5 * tw_draw, y_sec - 0.5 * d_draw + tf_draw, tw_draw, d_draw - 2.0 * tf_draw, "S-STEEL-MAIN")

    if ctype == "BOLT_ENDPLATE":
        b_ep = float(g.get("b_ep_mm", 150.0))
        L_ep = min(d_draw * 0.78, float(g.get("L_mm", 200.0)))
        g_m = float(g.get("g_mm", 80.0))
        nr = min(6, max(2, int(g.get("n_rows", 3))))
        _rect(msp, x_sec - 0.5 * b_ep, y_sec - 0.5 * L_ep, b_ep, L_ep, "S-PLATE")
        for sgn in (-1.0, 1.0):
            for i in range(nr):
                _draw_bolt_circle(msp, x_sec + sgn * 0.5 * g_m, y_sec + (i - 0.5 * (nr - 1)) * (L_ep * 0.68 / max(1, nr - 1)), r=9.0)
        add_linear_dim(msp, (x_sec - 0.5 * g_m, y_sec + 0.5 * L_ep), (x_sec + 0.5 * g_m, y_sec + 0.5 * L_ep), distance=90.0, angle=0.0, override_text=f"g={g_m:.0f}")
    elif ctype in ("BOLT_2L_ALL", "BOLT_2L_WB", "BOLT_1L"):
        L_a = min(d_draw * 0.78, float(g.get("L_mm", 180.0)))
        leg = float(g.get("leg_mm", 90.0))
        nr = min(6, max(2, int(g.get("n_rows", 3))))
        sides = [1.0] if ctype == "BOLT_1L" else [-1.0, 1.0]
        for sgn in sides:
            x0 = x_sec + (0.5 * tw_draw if sgn > 0 else -(0.5 * tw_draw + leg))
            _rect(msp, x0, y_sec - 0.5 * L_a, leg, L_a, "S-PLATE")
            if g.get("variant") != "WELD_SUP_BOLT_WEB":
                for i in range(nr):
                    _draw_bolt_circle(msp, x_sec + sgn * (0.5 * tw_draw + 0.55 * leg), y_sec + (i - 0.5 * (nr - 1)) * (L_a * 0.68 / max(1, nr - 1)), r=9.0)
    elif ctype in ("BOLT_SEAT", "BOLT_STIFF_SEAT"):
        w_s = float(g.get("w_seat_mm", g.get("L_seat_mm", 200.0)))
        tp = max(14.0, float(g.get("tp_mm", g.get("t_a_mm", 15.0))))
        _rect(msp, x_sec - 0.5 * w_s, y_sec - 0.5 * d_draw - tp, w_s, tp, "S-PLATE")
        _rect(msp, x_sec - 0.42 * bf_draw, y_sec + 0.5 * d_draw, 0.84 * bf_draw, 75.0, "S-PLATE")
        if ctype == "BOLT_STIFF_SEAT":
            ns = int(g.get("n_stiffeners", 1))
            ts = max(14.0, float(g.get("ts_mm", 20.0)))
            hs = min(280.0, float(g.get("hs_mm", 320.0)))
            xs = [0.0] if ns == 1 else ([-w_s * 0.25, w_s * 0.25] if ns == 2 else [-w_s * 0.30, 0.0, w_s * 0.30])
            for xst in xs:
                _rect(msp, x_sec + xst - 0.5 * ts, y_sec - 0.5 * d_draw - tp - hs, ts, hs, "S-PLATE")
    else:
        L_pl = min(d_draw * 0.78, float(g.get("L_mm", g.get("h_mm", 210.0))))
        tp = max(10.0, float(g.get("tp_mm", g.get("t_mm", 10.0))))
        _rect(msp, x_sec + 0.5 * tw_draw, y_sec - 0.5 * L_pl, tp, L_pl, "S-PLATE")
        if ctype == "BOLT_DBL_PLATE":
            _rect(msp, x_sec - 0.5 * tw_draw - tp, y_sec - 0.5 * L_pl, tp, L_pl, "S-PLATE")

    add_text(msp, "SECTION 1-1", x_sec, y_sec - 0.5 * d_draw - (340.0 if ctype == "BOLT_STIFF_SEAT" else 130.0), height=28.0, layer="S-TITLE", align=TextEntityAlignment.MIDDLE_CENTER)

    nx, ny, nw, nh = x_min + 1260.0, y_min + 120.0, 1520.0, 1080.0
    _rect(msp, nx, ny, nw, nh, "S-TABLE")
    add_text(msp, "BOLTED SIMPLE CONNECTION NOTES (MABHAS 10 / AISC 360):", nx + 40.0, ny + nh - 55.0, height=26.0, layer="S-TITLE")
    notes = [
        "1. ALL DIMENSIONS IN mm | DESIGN CODE: INBC PART 10 (1401) & AISC 360 LRFD.",
        f"2. HIGH-STRENGTH BOLTS: GRADE {dr.bolt_grade} ({dr.bolt_behavior} | HOLE: {dr.hole_type}).",
        "3. FAYING SURFACES: MIN. CLASS A (mu >= 0.30), FREE OF PAINT, OIL & MILL SCALE.",
        "4. TIGHTEN ALL PRETENSIONED / SC BOLTS TO SPECIFIED Tb WITH CALIBRATED WRENCH.",
        "5. DO NOT COMBINE BOLTS & WELDS TO SHARE THE SAME LOAD COMPONENT ON ONE FACE.",
        "6. COPED BEAM RE-ENTRANT CORNER: RADIUS R >= 15 mm (PRE-DRILLED & GROUND).",
        "7. SEATED TOP CLIP ANGLE: VERTICAL SLOTS ON SUPPORT LEG FOR FREE HINGE ROTATION.",
        f"8. SHOP WELDS: ELECTRODE {dr.electrode} | PLATE/ANGLE STEEL: {dr.steel_grade}.",
    ]
    for idx, line in enumerate(notes):
        add_text(msp, line, nx + 40.0, ny + nh - 135.0 - idx * 96.0, height=20.0, layer="S-TEXT-NOTE")


def _build_bolted_schedule_rows(ctype: str, grp_list: List[Any]) -> Tuple[List[str], List[float], List[List[str]]]:
    ordered = sorted(grp_list, key=lambda g: (_natural_sec_key(g.beam_section), g.type_id))

    if ctype == "BOLT_DBL_PLATE":
        headers = ["TYPE", "BEAM SEC", "QTY", "Ru(kN)", "2xPLATE (hxbxt)", "STIFF t", "BOLTS", "F1/F2", "F3/F4", "WELD", "DCR", "STAT"]
        widths = [310, 420, 180, 240, 560, 210, 480, 260, 260, 260, 200, 190]
        rows = []
        for g in ordered:
            dr = g.design_result
            gm = dr.geometry or {}
            rows.append([
                g.type_id, g.beam_section, str(g.end_count), f"{g.max_ru_kN:.0f}",
                f"2xPL{gm.get('h_mm',0):.0f}x{gm.get('b_mm',0):.0f}x{gm.get('t_mm',0):.0f}",
                f"{gm.get('t_stiff_mm',0):.0f}",
                f"2x{gm.get('n_bolts_per_col',0)}-{gm.get('bolt_name','')} ({dr.bolt_grade})",
                f"{gm.get('F1_mm',0):.0f}/{gm.get('F2_mm',0):.0f}",
                f"{gm.get('F3_mm',0):.0f}/{gm.get('F4_mm',0):.0f}",
                f"2x{gm.get('aw_stiff_mm',6):.0f}",
                f"{dr.max_dcr:.2f}", "OK" if dr.all_checks_ok else "CHK",
            ])
        return headers, widths, rows

    if ctype == "BOLT_STIFF_SEAT":
        headers = ["TYPE", "BEAM SEC", "QTY", "Ru(kN)", "SEAT PL (wxbxtp)", "STIFF (nxhxts)", "WEB PL / BOLTS", "TOP CLIP", "WELD", "DCR", "STAT"]
        widths = [310, 420, 180, 240, 520, 480, 520, 320, 230, 190, 180]
        rows = []
        for g in ordered:
            dr = g.design_result
            gm = dr.geometry or {}
            wp_txt = f"PL{gm.get('web_plate_h_mm',0):.0f}x{gm.get('web_plate_t_mm',0):.0f} ({gm.get('web_bolt_count',0)}{gm.get('web_bolt_name','')})" if gm.get("include_web_plate") else "2xM16 FLG"
            rows.append([
                g.type_id, g.beam_section, str(g.end_count), f"{g.max_ru_kN:.0f}",
                f"PL{gm.get('w_seat_mm',0):.0f}x{gm.get('bs_mm',0):.0f}x{gm.get('tp_mm',0):.0f}",
                f"{gm.get('n_stiffeners',1)}x{gm.get('hs_mm',0):.0f}x{gm.get('ts_mm',0):.0f}",
                wp_txt, "L80x8 V-SLOT", f"2x{gm.get('aw_col_mm',10):.0f}",
                f"{dr.max_dcr:.2f}", "OK" if dr.all_checks_ok else "CHK",
            ])
        return headers, widths, rows

    headers = ["TYPE", "BEAM SEC", "SUP", "QTY", "Ru(kN)", "PRIMARY SPEC", "BOLT SPEC", "s/le", "WELD", "STL", "DCR", "STAT"]
    widths = [300, 410, 240, 170, 230, 540, 540, 240, 340, 190, 190, 180]
    rows = []
    for g in ordered:
        dr = g.design_result
        gm = dr.geometry or {}
        sup_s = {"COL_BOX": "BOX", "COL_FLANGE": "COL-F", "COL_WEB": "COL-W", "BEAM_WEB": "BEAM"}.get(g.support_kind, g.support_kind)
        s_le = f"{gm.get('s_mm', gm.get('s_v_mm', 0)):.0f}/{gm.get('le_v_mm', 0):.0f}"
        rows.append([
            g.type_id, g.beam_section, sup_s, str(g.end_count), f"{g.max_ru_kN:.0f}",
            dr.primary_spec[:24], dr.bolt_spec[:24], s_le, dr.weld_spec[:16],
            dr.steel_grade, f"{dr.max_dcr:.2f}", "OK" if dr.all_checks_ok else "CHK",
        ])
    return headers, widths, rows


def build_simple_bolted_detail_sheets(
    sheet_mgr: A1SheetManager,
    bolted_summary: Any,
    sheet_code_prefix: str = "S-05B",
) -> int:
    """Ø³Ø§Ø®Øª Ø´ÛŒØªâ€ŒÙ‡Ø§ÛŒ Ø§Ø¬Ø±Ø§ÛŒÛŒ A1 Ø¨Ø±Ø§ÛŒ Ú©Ù„ Ø®Ø§Ù†ÙˆØ§Ø¯Ù‡â€ŒÙ‡Ø§ÛŒ Ø§ØªØµØ§Ù„ Ø³Ø§Ø¯Ù‡ Ù¾ÛŒÚ†ÛŒ Ù…ÙˆØ¬ÙˆØ¯ Ø¯Ø± bolted_summary."""
    if bolted_summary is None or not getattr(bolted_summary, "types", None):
        return 0

    by_conn: Dict[str, List[Any]] = {}
    for g in bolted_summary.types:
        if g.design_result is not None:
            by_conn.setdefault(g.conn_type, []).append(g)
    if not by_conn:
        return 0

    order_pref = [
        "BOLT_DBL_PLATE", "BOLT_SHEAR_TAB", "BOLT_STIFF_SEAT", "BOLT_SEAT",
        "BOLT_2L_WB", "BOLT_2L_ALL", "BOLT_1L", "BOLT_TEE", "BOLT_ENDPLATE", "BOLT_SKEW_TAB",
    ]
    ordered_keys = [k for k in order_pref if k in by_conn] + [k for k in sorted(by_conn.keys()) if k not in order_pref]

    sheets_created = 0
    rows_per_sheet = 34
    for ctype in ordered_keys:
        grp_list = by_conn[ctype]
        headers, col_widths, all_rows = _build_bolted_schedule_rows(ctype, grp_list)
        rep_grp = max(grp_list, key=lambda x: (x.end_count, x.max_ru_kN))

        for page_idx, start in enumerate(range(0, len(all_rows), rows_per_sheet), start=1):
            chunk_rows = all_rows[start : start + rows_per_sheet]
            sheets_created += 1
            code = f"{sheet_code_prefix}-{sheets_created:02d}"
            box = sheet_mgr.add_sheet(
                sheet_title=f"SIMPLE BOLTED CONNECTIONS â€” {ctype} (ISO + 2D + SCHEDULE P.{page_idx})",
                sheet_code=code,
                scale_label="1:10 / N.T.S",
            )
            msp = sheet_mgr.msp
            _draw_bolted_left_column(msp, ctype=ctype, rep_grp=rep_grp, box=box)

            x_sep = box["x_min"] + 2940.0
            msp.add_line((x_sep, box["full_y_min"]), (x_sep, box["y_max"]), dxfattribs={"layer": "S-WELD-DIM"})

            draw_cad_table(
                msp,
                x0=x_sep + 120.0,
                y_top=box["y_max"],
                title=f"BOLTED CONNECTIONS SCHEDULE â€” {ctype} ({len(grp_list)} TYPES | {sum(g.end_count for g in grp_list)} ENDS)",
                headers=headers,
                rows=chunk_rows,
                col_widths=col_widths,
                row_h=92.0,
                hdr_h=145.0,
                title_h=115.0,
                text_h=21.0,
            )
    return sheets_created


def export_simple_bolted_dxf(
    bolted_summary: Any,
    output_path: str | Path,
    project_name: str = "SteelConnPro Project",
    consultant_name: str = "SteelConnPro Engineering",
) -> Tuple[Path, int]:
    """ØªÙˆÙ„ÛŒØ¯ ÙØ§ÛŒÙ„ DXF Ù…Ø³ØªÙ‚Ù„ Ø§ØªØµØ§Ù„Ø§Øª Ø³Ø§Ø¯Ù‡ (Ù…ÙØµÙ„ÛŒ) Ù¾ÛŒÚ†ÛŒ (Ø´ÛŒØªâ€ŒÙ‡Ø§ÛŒ S-05B Ø´Ø§Ù…Ù„ Ø§ÛŒØ²ÙˆÙ…ØªØ±ÛŒÚ© + Û²Ø¨Ø¹Ø¯ÛŒ + Schedule)."""
    log = get_logger("SimpleBoltedDXF")
    out_p = Path(output_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    with debug_step(f"ØªÙˆÙ„ÛŒØ¯ Ù†Ù‚Ø´Ù‡ Ø§ØªÙˆÚ©Ø¯ DXF Ø§ØªØµØ§Ù„Ø§Øª Ù…ÙØµÙ„ÛŒ Ù¾ÛŒÚ†ÛŒ (S-05B): {out_p.name}", "SimpleBoltedDXF"):
        doc = create_standard_dxf_doc(units_mm=True)
        mgr = A1SheetManager(doc, scale=10.0, project_name=project_name, consultant_name=consultant_name)
        n_sheets = build_simple_bolted_detail_sheets(mgr, bolted_summary, sheet_code_prefix="S-05B")
        if n_sheets <= 0:
            raise ValueError("Ù‡ÛŒÚ† ØªÛŒÙ¾ Ø§ØªØµØ§Ù„ Ù…ÙØµÙ„ÛŒ Ù¾ÛŒÚ†ÛŒ Ø¨Ø±Ø§ÛŒ ØªØ±Ø³ÛŒÙ… DXF Ù…ÙˆØ¬ÙˆØ¯ Ù†ÛŒØ³Øª.")
        doc.saveas(out_p)
        log.info(f"âœ” Ù†Ù‚Ø´Ù‡ Ø§ØªÙˆÚ©Ø¯ Ø§ØªØµØ§Ù„Ø§Øª Ù…ÙØµÙ„ÛŒ Ù¾ÛŒÚ†ÛŒ Ø°Ø®ÛŒØ±Ù‡ Ø´Ø¯: {out_p} ({n_sheets} Ø´ÛŒØª S-05B)")
    return out_p, n_sheets

