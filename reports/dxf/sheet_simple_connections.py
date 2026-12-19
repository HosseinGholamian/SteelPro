# -*- coding: utf-8 -*-
"""
reports/dxf/sheet_simple_connections.py  (نسخه ۲ — استاندارد کامل دفتر مشاور)
تولید شیت‌های اجرایی AutoCAD (DXF — شیت A1، مقیاس 1:10، واحد mm) برای تمام ۶ خانواده اتصال ساده (مفصلی) جوشی:
  - ستون چپ (۳ ناحیه کاملاً مجزا بدون کوچک‌ترین هم‌پوشانی متن یا خط):
      ۱) بالا   : نمای ایزومتریک ۲.۵بعدی (۳۰ درجه اتوکد — iso_engine.draw_iso_simple_connection)
      ۲) میانه  : نمای جانبی کامل با خط برش زیگزاگ، ابعاد کامل (از جمله b_hor، طول برش بال و قوس ARC R>=15mm،
                  و ابعاد دقیق شکست ذوزنقه سخت‌کننده hs1/hs2 و bs1/bs2)، و علائم استاندارد AWS جوش (پرچم کارگاهی، دُم توضیح، دوطرفه/یک‌طرفه)
      ۳) پایین  : مقطع 1-1 کامل (+ پلان تفصیلی زاویه مورب θ° برای SIMPLE_SKEW_TEE) + کادر نکات اجرایی
  - ستون راست: جدول Schedule تخصصی هر خانواده با درج تمام پارامترهای ساخت کارگاهی و برش‌کاری.

منطبق با مبحث دهم مقررات ملی ساختمان (۱۴۰۱) و آیین‌نامه AISC 360 (بند M2.2، فصل J و بخش ۱۰).
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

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
from reports.dxf.iso_engine import draw_iso_simple_connection


def _rect(msp, x: float, y: float, w: float, h: float, layer: str = "S-STEEL-MAIN") -> None:
    msp.add_lwpolyline(
        [(x, y), (x + w, y), (x + w, y + h), (x, y + h)],
        close=True,
        dxfattribs={"layer": layer},
    )


def _draw_break_line(msp, p1: Tuple[float, float], p2: Tuple[float, float], amp: float = 20.0, layer: str = "S-GRID") -> None:
    """خط برش استاندارد زیگزاگ مهندسی برای انتهای تیر و ستون."""
    x1, y1 = p1
    x2, y2 = p2
    dx, dy = x2 - x1, y2 - y1
    L = math.hypot(dx, dy)
    if L < 20.0:
        return
    ux, uy = dx / L, dy / L
    nx, ny = -uy, ux
    pts = [
        (x1, y1),
        (x1 + ux * (0.44 * L), y1 + uy * (0.44 * L)),
        (x1 + ux * (0.47 * L) + nx * amp, y1 + uy * (0.47 * L) + ny * amp),
        (x1 + ux * (0.53 * L) - nx * amp, y1 + uy * (0.53 * L) - ny * amp),
        (x1 + ux * (0.56 * L), y1 + uy * (0.56 * L)),
        (x2, y2),
    ]
    msp.add_lwpolyline(pts, dxfattribs={"layer": layer})


def _draw_weld_bead_line(
    msp,
    p1: Tuple[float, float],
    p2: Tuple[float, float],
    tick_side: float = 1.0,
    tick_len: float = 12.0,
    step: float = 20.0,
) -> None:
    """خط جوش قرمز ضخیم همراه با هاشور دندانه‌ای جوش گوشه."""
    x1, y1 = p1
    x2, y2 = p2
    dx, dy = x2 - x1, y2 - y1
    L = math.hypot(dx, dy)
    if L < 5.0:
        return
    ux, uy = dx / L, dy / L
    nx, ny = -uy * tick_side, ux * tick_side
    msp.add_lwpolyline([p1, p2], dxfattribs={"layer": "S-WELD-DIM", "const_width": 5.5})
    n_ticks = max(2, int(L / step))
    for i in range(1, n_ticks):
        t = (i / float(n_ticks)) * L
        px, py = x1 + ux * t, y1 + uy * t
        msp.add_line((px, py), (px + nx * tick_len, py + ny * tick_len), dxfattribs={"layer": "S-WELD-DIM"})


def _draw_aws_weld_symbol(
    msp,
    targets: List[Tuple[float, float]],
    pt_knee: Tuple[float, float],
    shelf_len: float,
    size_arrow: str = "",
    size_other: str = "",
    len_arrow: str = "",
    len_other: str = "",
    both_sides: bool = False,
    field_weld: bool = False,
    tail_note: str = "",
    text_h: float = 20.0,
) -> None:
    """علامت کامل و استاندارد AWS جوش گوشه (یک‌طرفه/دوطرفه، چندفلشه، پرچم کارگاهی، طول جوش و دُم توضیح)."""
    xk, yk = pt_knee
    sgn = 1.0 if shelf_len >= 0 else -1.0
    x_end = xk + shelf_len

    for (xt, yt) in targets:
        dx, dy = xk - xt, yk - yt
        L = max(1e-6, math.hypot(dx, dy))
        ux, uy = dx / L, dy / L
        al, aw = text_h * 0.85, text_h * 0.28
        a1 = (xt + ux * al - uy * aw, yt + uy * al + ux * aw)
        a2 = (xt + ux * al + uy * aw, yt + uy * al - ux * aw)
        msp.add_solid([(xt, yt), a1, a2], dxfattribs={"layer": "S-WELD-DIM", "color": 1})
        msp.add_line((xt, yt), (xk, yk), dxfattribs={"layer": "S-WELD-DIM"})

    msp.add_line((xk, yk), (x_end, yk), dxfattribs={"layer": "S-WELD-DIM"})

    if field_weld:
        fh = text_h * 1.9
        fw = text_h * 1.2 * sgn
        msp.add_line((xk, yk), (xk, yk + fh), dxfattribs={"layer": "S-WELD-DIM"})
        msp.add_solid([(xk, yk + fh), (xk + fw, yk + fh * 0.72), (xk, yk + fh * 0.44)], dxfattribs={"layer": "S-WELD-DIM", "color": 1})

    tri = text_h * 1.15
    xm = xk + shelf_len * 0.46
    if size_arrow or not size_other:
        msp.add_lwpolyline([(xm, yk), (xm, yk - tri), (xm + tri, yk)], close=True, dxfattribs={"layer": "S-WELD-DIM"})
        if size_arrow:
            add_text(msp, size_arrow, xm - 10.0, yk - tri * 0.60, text_h, layer="S-TEXT-NOTE", align=TextEntityAlignment.MIDDLE_RIGHT)
        if len_arrow:
            add_text(msp, len_arrow, xm + tri + 12.0, yk - tri * 0.60, text_h, layer="S-TEXT-NOTE", align=TextEntityAlignment.MIDDLE_LEFT)
    if both_sides or size_other:
        msp.add_lwpolyline([(xm, yk), (xm, yk + tri), (xm + tri, yk)], close=True, dxfattribs={"layer": "S-WELD-DIM"})
        s_top = size_other or size_arrow
        if s_top:
            add_text(msp, s_top, xm - 10.0, yk + tri * 0.60, text_h, layer="S-TEXT-NOTE", align=TextEntityAlignment.MIDDLE_RIGHT)
        if len_other:
            add_text(msp, len_other, xm + tri + 12.0, yk + tri * 0.60, text_h, layer="S-TEXT-NOTE", align=TextEntityAlignment.MIDDLE_LEFT)

    if tail_note:
        tw = text_h * 1.1 * sgn
        th = text_h * 1.1
        msp.add_line((x_end, yk), (x_end + tw, yk + th), dxfattribs={"layer": "S-WELD-DIM"})
        msp.add_line((x_end, yk), (x_end + tw, yk - th), dxfattribs={"layer": "S-WELD-DIM"})
        al_t = TextEntityAlignment.MIDDLE_LEFT if sgn > 0 else TextEntityAlignment.MIDDLE_RIGHT
        add_text(msp, tail_note, x_end + tw * 1.25, yk, text_h * 0.92, layer="S-TEXT-NOTE", align=al_t)


def _draw_section_cut_arrows(msp, x_cut: float, y_bot: float, y_top: float, tag: str = "1") -> None:
    """علامت خط برش مقطع 1-1 با فاصله تمیز از ابعاد و جوش‌ها."""
    msp.add_line((x_cut, y_bot - 55.0), (x_cut, y_top + 55.0), dxfattribs={"layer": "S-GRID"})
    for yc in (y_top + 55.0, y_bot - 55.0):
        msp.add_line((x_cut, yc), (x_cut - 65.0, yc), dxfattribs={"layer": "S-WELD-DIM"})
        msp.add_solid(
            [(x_cut - 65.0, yc), (x_cut - 28.0, yc + 15.0), (x_cut - 28.0, yc - 15.0)],
            dxfattribs={"layer": "S-WELD-DIM", "color": 1},
        )
        add_text(msp, tag, x_cut + 26.0, yc, 30.0, layer="S-TEXT-TITLE", style="STYLE_TITLE", center=True)


def _stiffener_bevel_dims(hs_mm: float, bs_mm: float) -> Tuple[int, int, int, int]:
    """
    ابعاد رندشده ۱۰mm برای شکست ذوزنقه‌ای سخت‌کننده (منطبق با مدل ۳بعدی و نقشه اتوکد):
      hs1 = ارتفاع لبه قائم آزاد زیر ورق نشیمن (≈ 0.40 * hs)
      hs2 = ارتفاع بخش مورب (hs - hs1)
      bs1 = عرض افقی لبه پایین چسبیده به ستون (≈ 0.40 * bs)
      bs2 = تصویر افقی بخش مورب (bs - bs1)
    """
    hs_i = int(round(hs_mm))
    bs_i = int(round(bs_mm))
    hs1 = max(50, min(hs_i - 50, int(round((0.40 * hs_i) / 10.0)) * 10))
    hs2 = max(50, hs_i - hs1)
    bs1 = max(50, min(bs_i - 50, int(round((0.40 * bs_i) / 10.0)) * 10))
    bs2 = max(50, bs_i - bs1)
    return hs1, hs2, bs1, bs2


def _draw_simple_left_column(
    msp,
    ctype: str,
    rep_grp: Any,
    box: Dict[str, float],
) -> None:
    """
    مختصات کنترل‌شده بدون کوچک‌ترین هم‌پوشانی:
      - زون A (ایزومتریک ۲.۵بعدی): y ∈ [4020 .. 5680] | تیتر در y = 4075
      - زون B (نمای جانبی کامل)  : y ∈ [2240 .. 3920] | تیتر در y = 2310
      - زون C (مقطع 1-1 / پلان)  : y ∈ [ 650 .. 2140] | تیتر در y =  710
      - زون D (نکات اجرایی)      : y ∈ [ 250 ..  590]
    """
    dr = rep_grp.design_result
    g = (dr.geometry if dr else {}) or {}
    is_beam_sup = (rep_grp.support_kind == "BEAM_WEB")
    is_coped = bool(rep_grp.is_coped_top) or is_beam_sup

    x_left = box["x_min"] + 120.0
    x_mid_col = box["x_min"] + 1440.0

    # ==========================================================================
    # زون A: نمای ایزومتریک ۲.۵بعدی (۳۰ درجه اتوکد — iso_engine)
    # ==========================================================================
    draw_iso_simple_connection(
        msp,
        ox=x_left + 780.0,
        oy=4820.0,
        conn_type=ctype,
        support_kind=rep_grp.support_kind,
        is_coped=is_coped,
        skew_deg=float(g.get("skew_angle_deg", rep_grp.skew_bucket_deg or 30.0)),
        n_stiffeners=int(g.get("n_stiffeners", 2)),
    )
    add_detail_title(
        msp,
        title=f"3D ISOMETRIC VIEW — {ctype}",
        scale_text="SC. N.T.S (30-DEG ISOMETRIC)",
        x_center=x_mid_col,
        y_line=4075.0,
        width=2100.0,
        title_h=34.0,
    )

    # ==========================================================================
    # زون B و C: نمای جانبی تفصیلی + مقطع 1-1 (و پلان مورب برای SKEW)
    # ==========================================================================
    y_elev_mid = 3190.0
    x_sup = x_left + 160.0

    if ctype in ("SIMPLE_2L", "SIMPLE_1L", "SIMPLE_TEE", "SIMPLE_SKEW_TEE"):
        bm_d = 480.0
        bm_tf = 32.0
        bm_len = 1360.0
        gap_v = 48.0
        y_bm_top = y_elev_mid + bm_d / 2.0
        y_bm_bot = y_elev_mid - bm_d / 2.0

        if is_beam_sup:
            p_bf, p_tf, p_tw = 300.0, 36.0, 24.0
            y_p_bot = y_bm_top - 640.0
            x_web_c = x_sup + p_bf / 2.0
            x_face = x_web_c + p_tw / 2.0
            _rect(msp, x_sup, y_bm_top - p_tf, p_bf, p_tf, layer="S-STEEL-COL")
            _rect(msp, x_sup, y_p_bot, p_bf, p_tf, layer="S-STEEL-COL")
            _rect(msp, x_web_c - p_tw / 2.0, y_p_bot + p_tf, p_tw, (y_bm_top - p_tf) - (y_p_bot + p_tf), layer="S-STEEL-COL")
            add_rect_hatch(msp, x_sup, y_bm_top - p_tf, p_bf, p_tf, pattern="ANSI31", scale=11.0)
            add_rect_hatch(msp, x_sup, y_p_bot, p_bf, p_tf, pattern="ANSI31", scale=11.0)
            add_rect_hatch(msp, x_web_c - p_tw / 2.0, y_p_bot + p_tf, p_tw, (y_bm_top - p_tf) - (y_p_bot + p_tf), pattern="ANSI31", scale=11.0)
            add_text(msp, "PRIMARY BEAM", x_web_c, y_p_bot - 52.0, 22.0, layer="S-TEXT-SUB", center=True)
        else:
            col_w = 210.0
            x_face = x_sup + col_w
            yc_b, yc_t = y_bm_bot - 210.0, y_bm_top + 210.0
            _rect(msp, x_sup, yc_b, col_w, yc_t - yc_b, layer="S-STEEL-COL")
            msp.add_line((x_sup + 24.0, yc_b), (x_sup + 24.0, yc_t), dxfattribs={"layer": "S-HIDDEN"})
            msp.add_line((x_face - 24.0, yc_b), (x_face - 24.0, yc_t), dxfattribs={"layer": "S-HIDDEN"})
            _draw_break_line(msp, (x_sup - 25.0, yc_t), (x_face + 25.0, yc_t), amp=16.0)
            _draw_break_line(msp, (x_sup - 25.0, yc_b), (x_face + 25.0, yc_b), amp=16.0)
            add_text(msp, "COLUMN", x_sup + col_w / 2.0, y_elev_mid, 24.0, layer="S-TEXT-SUB", rotation=90.0, center=True)

        x_bm0 = x_face + gap_v
        cope_d = 95.0 if is_coped else 0.0
        cope_l = 270.0 if is_coped else 0.0
        r_cope = 28.0

        if is_coped:
            x_cn = x_bm0 + cope_l
            y_cp = y_bm_top - cope_d
            _rect(msp, x_cn, y_bm_top - bm_tf, bm_len - cope_l, bm_tf, layer="S-STEEL-MAIN")
            _rect(msp, x_bm0, y_bm_bot, bm_len, bm_tf, layer="S-STEEL-MAIN")
            msp.add_lwpolyline([(x_bm0, y_bm_bot + bm_tf), (x_bm0, y_cp), (x_cn - r_cope, y_cp)], dxfattribs={"layer": "S-STEEL-MAIN"})
            msp.add_arc(center=(x_cn - r_cope, y_cp + r_cope), radius=r_cope, start_angle=270.0, end_angle=360.0, dxfattribs={"layer": "S-STEEL-MAIN"})
            msp.add_lwpolyline([(x_cn, y_cp + r_cope), (x_cn, y_bm_top - bm_tf), (x_bm0 + bm_len, y_bm_top - bm_tf)], dxfattribs={"layer": "S-STEEL-MAIN"})
            add_linear_dim(msp, (x_face, y_bm_top), (x_bm0, y_bm_top), distance=145.0, angle=0.0, dimstyle="DIM_1_10", override_text="x (GAP)")
            add_linear_dim(msp, (x_bm0, y_bm_top), (x_cn, y_bm_top), distance=75.0, angle=0.0, dimstyle="DIM_1_10", override_text="Cope L")
            add_leader_callout(
                msp,
                pt_target=(x_cn - r_cope * 0.35, y_cp + r_cope * 0.35),
                pt_knee=(x_cn + 140.0, y_bm_top + 165.0),
                shelf_len=760.0,
                label="COPE R>=15mm (DRILL D25 & GRIND — AISC M2.2)",
                text_h=20.0,
            )
        else:
            _rect(msp, x_bm0, y_bm_top - bm_tf, bm_len, bm_tf, layer="S-STEEL-MAIN")
            _rect(msp, x_bm0, y_bm_bot, bm_len, bm_tf, layer="S-STEEL-MAIN")
            msp.add_line((x_bm0, y_bm_bot + bm_tf), (x_bm0, y_bm_top - bm_tf), dxfattribs={"layer": "S-STEEL-MAIN"})
            add_linear_dim(msp, (x_face, y_bm_top), (x_bm0, y_bm_top), distance=95.0, angle=0.0, dimstyle="DIM_1_10", override_text="x (GAP)")

        _draw_break_line(msp, (x_bm0 + bm_len, y_bm_bot - 30.0), (x_bm0 + bm_len, y_bm_top + 30.0), amp=20.0)

        y_a1 = y_bm_top - cope_d - 42.0
        y_a0 = y_bm_bot + bm_tf + 52.0
        w_conn = 225.0
        _rect(msp, x_face, y_a0, w_conn, y_a1 - y_a0, layer="S-PLATE")
        msp.add_line((x_face + 24.0, y_a0), (x_face + 24.0, y_a1), dxfattribs={"layer": "S-HIDDEN"})

        _draw_weld_bead_line(msp, (x_bm0, y_a1), (x_face + w_conn, y_a1), tick_side=1.0)
        _draw_weld_bead_line(msp, (x_face + w_conn, y_a1), (x_face + w_conn, y_a0), tick_side=1.0)
        _draw_weld_bead_line(msp, (x_face + w_conn, y_a0), (x_bm0, y_a0), tick_side=1.0)

        add_linear_dim(msp, (x_face + w_conn + 15.0, y_a0), (x_face + w_conn + 15.0, y_a1), distance=85.0, angle=90.0, dimstyle="DIM_1_10", override_text="L")
        if is_coped:
            add_linear_dim(msp, (x_face + w_conn + 15.0, y_a1), (x_face + w_conn + 15.0, y_bm_top - cope_d), distance=85.0, angle=90.0, dimstyle="DIM_1_10", override_text="c1")

        # طول جوش افقی b_hor و طول کل ساق a زیر تیر (بدون هیچ تداخلی!)
        add_linear_dim(msp, (x_bm0, y_bm_bot), (x_face + w_conn, y_bm_bot), distance=-85.0, angle=0.0, dimstyle="DIM_1_10", override_text="b_hor (WELD A)")
        add_linear_dim(msp, (x_face, y_bm_bot), (x_face + w_conn, y_bm_bot), distance=-165.0, angle=0.0, dimstyle="DIM_1_10", override_text="a (LEG / STEM)")

        _draw_aws_weld_symbol(
            msp,
            targets=[(x_face + w_conn, y_a0 + 48.0)],
            pt_knee=(x_face + w_conn + 275.0, y_a0 + 95.0),
            shelf_len=240.0,
            size_arrow="awA",
            both_sides=(ctype == "SIMPLE_2L"),
            tail_note="WELD A (C-SHAPED)",
            text_h=20.0,
        )

        # خط مقطع 1-1 کاملاً سمت راست، بدون برخورد با هیچ متن یا لیدری!
        _draw_section_cut_arrows(msp, x_bm0 + bm_len - 130.0, y_bm_bot - 15.0, y_bm_top + 15.0, tag="1")

        add_detail_title(
            msp,
            title=f"SIDE ELEVATION — {ctype} ({'BEAM-TO-BEAM' if is_beam_sup else 'BEAM-TO-COLUMN'})",
            scale_text="SC. 1:10 (ALL EXACT VALUES IN SCHEDULE TABLE ->)",
            x_center=x_mid_col,
            y_line=2310.0,
            width=2200.0,
            title_h=34.0,
        )

        # ----------------------------------------------------------------------
        # زون C: مقطع 1-1 (+ پلان تفصیلی مورب برای SIMPLE_SKEW_TEE)
        # ----------------------------------------------------------------------
        y_sec_mid = 1470.0

        if ctype == "SIMPLE_SKEW_TEE":
            x_pl = x_left + 130.0
            y_pl = y_sec_mid - 30.0
            ang_deg = 30.0
            rad = math.radians(ang_deg)
            tw_p = 36.0
            _rect(msp, x_pl, y_pl - 340.0, tw_p, 680.0, layer="S-STEEL-COL")
            add_rect_hatch(msp, x_pl, y_pl - 340.0, tw_p, 680.0, pattern="ANSI31", scale=12.0)
            tf_p, bf_p = 28.0, 290.0
            _rect(msp, x_pl + tw_p, y_pl - bf_p / 2.0, tf_p, bf_p, layer="S-PLATE")
            _draw_weld_bead_line(msp, (x_pl + tw_p + 2.0, y_pl + bf_p / 2.0 - 45.0), (x_pl + tw_p + 2.0, y_pl + bf_p / 2.0), tick_side=1.0, tick_len=9.0, step=14.0)
            _draw_weld_bead_line(msp, (x_pl + tw_p + 2.0, y_pl - bf_p / 2.0), (x_pl + tw_p + 2.0, y_pl - bf_p / 2.0 + 45.0), tick_side=1.0, tick_len=9.0, step=14.0)

            cx0, cy0 = x_pl + tw_p + tf_p, y_pl
            l_st = 340.0
            sx1, sy1 = cx0 + math.cos(rad) * l_st, cy0 + math.sin(rad) * l_st
            nx_s, ny_s = -math.sin(rad) * 14.0, math.cos(rad) * 14.0
            msp.add_lwpolyline([(cx0 + nx_s, cy0 + ny_s), (sx1 + nx_s, sy1 + ny_s), (sx1 - nx_s, sy1 - ny_s), (cx0 - nx_s, cy0 - ny_s)], close=True, dxfattribs={"layer": "S-PLATE"})

            bx0, by0 = cx0 + math.cos(rad) * 105.0, cy0 + math.sin(rad) * 105.0
            bx1, by1 = bx0 + math.cos(rad) * 580.0, by0 + math.sin(rad) * 580.0
            nx_b, ny_b = -math.sin(rad) * 12.0, math.cos(rad) * 12.0
            msp.add_lwpolyline([(bx0 + nx_b, by0 + ny_b), (bx1 + nx_b, by1 + ny_b), (bx1 - nx_b, by1 - ny_b), (bx0 - nx_b, by0 - ny_b)], close=True, dxfattribs={"layer": "S-STEEL-MAIN"})

            msp.add_line((cx0, cy0), (cx0 + 360.0, cy0), dxfattribs={"layer": "S-GRID"})
            msp.add_arc(center=(cx0, cy0), radius=240.0, start_angle=0.0, end_angle=ang_deg, dxfattribs={"layer": "S-WELD-DIM"})
            add_text(msp, "SKEW", cx0 + 295.0, cy0 + 62.0, 20.0, layer="S-TEXT-NOTE", center=True)

            add_linear_dim(msp, (x_pl + tw_p, y_pl - bf_p / 2.0), (x_pl + tw_p, y_pl + bf_p / 2.0), distance=-115.0, angle=90.0, dimstyle="DIM_1_10", override_text="bf")
            _draw_aws_weld_symbol(
                msp, targets=[(cx0 + 18.0, cy0 - 10.0)], pt_knee=(cx0 + 150.0, cy0 - 210.0),
                shelf_len=210.0, size_arrow="awSF", both_sides=True, tail_note="STEM-FLANGE", text_h=19.0,
            )
            _draw_aws_weld_symbol(
                msp, targets=[(bx0 + math.cos(rad) * 120.0, by0 + math.sin(rad) * 120.0)],
                pt_knee=(bx0 + 200.0, by0 + 240.0), shelf_len=190.0,
                size_arrow="awA", len_arrow="b_hor", tail_note="WELD A", text_h=19.0,
            )
            add_detail_title(
                msp, title="PLAN VIEW — SKEWED TEE", scale_text="SC. 1:10",
                x_center=x_left + 580.0, y_line=710.0, width=980.0, title_h=30.0,
            )
            x_sec_c = x_left + 1940.0
            sec_box_w = 880.0
        else:
            x_sec_c = x_mid_col
            sec_box_w = 1120.0

        _rect(msp, x_sec_c - sec_box_w / 2.0, y_sec_mid - 350.0, sec_box_w, 720.0, layer="S-HIDDEN")
        i_bf, i_d, i_tf, i_tw = 300.0, 480.0, 32.0, 22.0
        yi_t, yi_b = y_sec_mid + i_d / 2.0, y_sec_mid - i_d / 2.0
        _rect(msp, x_sec_c - i_bf / 2.0, yi_t - i_tf, i_bf, i_tf, layer="S-STEEL-MAIN")
        _rect(msp, x_sec_c - i_bf / 2.0, yi_b, i_bf, i_tf, layer="S-STEEL-MAIN")
        _rect(msp, x_sec_c - i_tw / 2.0, yi_b + i_tf, i_tw, i_d - 2.0 * i_tf, layer="S-STEEL-MAIN")
        add_rect_hatch(msp, x_sec_c - i_bf / 2.0, yi_t - i_tf, i_bf, i_tf, pattern="ANSI31", scale=11.0)
        add_rect_hatch(msp, x_sec_c - i_bf / 2.0, yi_b, i_bf, i_tf, pattern="ANSI31", scale=11.0)

        ya_t = yi_t - 92.0
        ya_b = yi_b + 72.0
        if ctype == "SIMPLE_2L":
            leg_w = 170.0
            _rect(msp, x_sec_c - i_tw / 2.0 - leg_w, ya_b, leg_w, ya_t - ya_b, layer="S-PLATE")
            _rect(msp, x_sec_c + i_tw / 2.0, ya_b, leg_w, ya_t - ya_b, layer="S-PLATE")
            x_l, x_r = x_sec_c - i_tw / 2.0 - leg_w, x_sec_c + i_tw / 2.0 + leg_w
            _draw_weld_bead_line(msp, (x_l, ya_b), (x_l, ya_t), tick_side=1.0)
            _draw_weld_bead_line(msp, (x_l, ya_t), (x_l + 68.0, ya_t), tick_side=-1.0)
            _draw_weld_bead_line(msp, (x_r, ya_b), (x_r, ya_t), tick_side=-1.0)
            _draw_weld_bead_line(msp, (x_r, ya_t), (x_r - 68.0, ya_t), tick_side=1.0)
            add_linear_dim(msp, (x_l, ya_t), (x_l + 68.0, ya_t), distance=185.0, angle=0.0, dimstyle="DIM_1_10", override_text="2awB")
            add_linear_dim(msp, (x_r - 68.0, ya_t), (x_r, ya_t), distance=185.0, angle=0.0, dimstyle="DIM_1_10", override_text="2awB")
            _draw_aws_weld_symbol(
                msp, targets=[(x_l, y_sec_mid - 40.0)], pt_knee=(x_l - 135.0, y_sec_mid - 165.0),
                shelf_len=-210.0, size_arrow="awB", tail_note="WELD B (NO BOT.)", text_h=19.0,
            )
            x_dim_r = x_r + 30.0
        elif ctype == "SIMPLE_1L":
            leg_w = 185.0
            x_l = x_sec_c - i_tw / 2.0 - leg_w
            _rect(msp, x_l, ya_b, leg_w, ya_t - ya_b, layer="S-PLATE")
            _draw_weld_bead_line(msp, (x_l, ya_b), (x_l, ya_t), tick_side=1.0)
            _draw_weld_bead_line(msp, (x_l, ya_t), (x_l + 72.0, ya_t), tick_side=-1.0)
            _draw_weld_bead_line(msp, (x_l, ya_b), (x_sec_c - i_tw / 2.0, ya_b), tick_side=1.0)
            add_linear_dim(msp, (x_l, ya_t), (x_l + 72.0, ya_t), distance=185.0, angle=0.0, dimstyle="DIM_1_10", override_text="b_ret")
            _draw_aws_weld_symbol(
                msp, targets=[(x_l, y_sec_mid - 40.0), (x_l + 65.0, ya_b)], pt_knee=(x_l - 125.0, y_sec_mid - 185.0),
                shelf_len=-210.0, size_arrow="awB", tail_note="3-SIDED WELD B", text_h=19.0,
            )
            x_dim_r = x_sec_c + i_bf / 2.0 + 30.0
        else:
            fl_w = 320.0
            xc_t = x_sec_c + i_tw / 2.0 + 12.0
            x_l, x_r = xc_t - fl_w / 2.0, xc_t + fl_w / 2.0
            _rect(msp, x_l, ya_b, fl_w, ya_t - ya_b, layer="S-PLATE")
            _draw_weld_bead_line(msp, (x_l, ya_b), (x_l, ya_t), tick_side=1.0)
            _draw_weld_bead_line(msp, (x_l, ya_t), (x_l + 64.0, ya_t), tick_side=-1.0)
            _draw_weld_bead_line(msp, (x_r, ya_b), (x_r, ya_t), tick_side=-1.0)
            _draw_weld_bead_line(msp, (x_r, ya_t), (x_r - 64.0, ya_t), tick_side=1.0)
            add_linear_dim(msp, (x_l, ya_t), (x_l + 64.0, ya_t), distance=185.0, angle=0.0, dimstyle="DIM_1_10", override_text="2awB")
            add_linear_dim(msp, (x_r - 64.0, ya_t), (x_r, ya_t), distance=185.0, angle=0.0, dimstyle="DIM_1_10", override_text="2awB")
            if ctype == "SIMPLE_SKEW_TEE":
                _draw_aws_weld_symbol(
                    msp, targets=[(x_l, y_sec_mid - 110.0)], pt_knee=(x_l - 65.0, y_sec_mid - 265.0),
                    shelf_len=195.0, size_arrow="awB", tail_note="WELD B", text_h=19.0,
                )
            else:
                _draw_aws_weld_symbol(
                    msp, targets=[(x_l, y_sec_mid - 40.0)], pt_knee=(x_l - 105.0, y_sec_mid - 180.0),
                    shelf_len=-195.0, size_arrow="awB", tail_note="PURE SHEAR B", text_h=19.0,
                )
            x_dim_r = x_r + 30.0

        add_linear_dim(msp, (x_dim_r, ya_t), (x_dim_r, yi_t), distance=75.0, angle=90.0, dimstyle="DIM_1_10", override_text="c_top")
        add_linear_dim(msp, (x_dim_r, ya_b), (x_dim_r, ya_t), distance=75.0, angle=90.0, dimstyle="DIM_1_10", override_text="L")
        add_linear_dim(msp, (x_dim_r, yi_b), (x_dim_r, ya_b), distance=75.0, angle=90.0, dimstyle="DIM_1_10", override_text="c_bot")

        add_detail_title(
            msp, title="SECTION 1-1 (SUPPORT FACE)", scale_text="SC. 1:10",
            x_center=x_sec_c, y_line=710.0, width=(860.0 if ctype == "SIMPLE_SKEW_TEE" else 1350.0), title_h=30.0,
        )

    else:
        # ----------------------------------------------------------------------
        # زون B: نمای جانبی اتصال نشیمنی (SIMPLE_SEAT و SIMPLE_STIFF_SEAT)
        # ----------------------------------------------------------------------
        is_stiff = (ctype == "SIMPLE_STIFF_SEAT")
        col_w = 220.0
        x_face = x_sup + col_w
        y_bm_top = y_elev_mid + 340.0
        y_bm_bot = y_elev_mid - 20.0
        bm_tf = 30.0
        gap_v = 48.0
        x_bm0 = x_face + gap_v
        bm_len = 1320.0

        yc_t = y_bm_top + 250.0
        yc_b = y_bm_bot - 560.0
        _rect(msp, x_sup, yc_b, col_w, yc_t - yc_b, layer="S-STEEL-COL")
        msp.add_line((x_sup + 24.0, yc_b), (x_sup + 24.0, yc_t), dxfattribs={"layer": "S-HIDDEN"})
        msp.add_line((x_face - 24.0, yc_b), (x_face - 24.0, yc_t), dxfattribs={"layer": "S-HIDDEN"})
        _draw_break_line(msp, (x_sup - 25.0, yc_t), (x_face + 25.0, yc_t), amp=16.0)
        _draw_break_line(msp, (x_sup - 25.0, yc_b), (x_face + 25.0, yc_b), amp=16.0)
        add_text(msp, "COLUMN", x_sup + col_w / 2.0, y_bm_bot - 120.0, 24.0, layer="S-TEXT-SUB", rotation=90.0, center=True)

        _rect(msp, x_bm0, y_bm_top - bm_tf, bm_len, bm_tf, layer="S-STEEL-MAIN")
        _rect(msp, x_bm0, y_bm_bot, bm_len, bm_tf, layer="S-STEEL-MAIN")
        msp.add_line((x_bm0, y_bm_bot + bm_tf), (x_bm0, y_bm_top - bm_tf), dxfattribs={"layer": "S-STEEL-MAIN"})
        _draw_break_line(msp, (x_bm0 + bm_len, y_bm_bot - 30.0), (x_bm0 + bm_len, y_bm_top + 30.0), amp=20.0)

        clip_h, clip_t = 125.0, 18.0
        msp.add_lwpolyline(
            [
                (x_face, y_bm_top), (x_face, y_bm_top + clip_h), (x_face + clip_t, y_bm_top + clip_h),
                (x_face + clip_t, y_bm_top + clip_t), (x_face + clip_h, y_bm_top + clip_t), (x_face + clip_h, y_bm_top),
            ],
            close=True, dxfattribs={"layer": "S-STEEL-SEC"},
        )
        _draw_aws_weld_symbol(
            msp,
            targets=[(x_face + 10.0, y_bm_top + clip_h), (x_face + clip_h, y_bm_top + 10.0)],
            pt_knee=(x_face + 270.0, y_bm_top + 185.0),
            shelf_len=230.0,
            size_arrow="5",
            field_weld=True,
            tail_note="WELD TOE ONLY",
            text_h=20.0,
        )

        add_linear_dim(msp, (x_face, y_bm_bot + 130.0), (x_bm0, y_bm_bot + 130.0), distance=0.0, angle=0.0, dimstyle="DIM_1_10", override_text="x")

        if is_stiff:
            bs_v, tp_v, hs_v = 360.0, 32.0, 380.0
            hs1_v = 0.40 * hs_v
            bs1_v = 0.40 * bs_v
            y_sp_bot = y_bm_bot - tp_v
            y_st_bot = y_sp_bot - hs_v

            _rect(msp, x_face, y_sp_bot, bs_v, tp_v, layer="S-PLATE")
            add_rect_hatch(msp, x_face, y_sp_bot, bs_v, tp_v, pattern="ANSI31", scale=9.0)

            msp.add_lwpolyline(
                [
                    (x_face, y_sp_bot),
                    (x_face + bs_v, y_sp_bot),
                    (x_face + bs_v, y_sp_bot - hs1_v),
                    (x_face + bs1_v, y_st_bot),
                    (x_face, y_st_bot),
                ],
                close=True, dxfattribs={"layer": "S-PLATE"},
            )
            _draw_weld_bead_line(msp, (x_face + 3.0, y_sp_bot), (x_face + 3.0, y_st_bot), tick_side=1.0)
            _draw_weld_bead_line(msp, (x_face, y_sp_bot - 3.0), (x_face + bs_v - 14.0, y_sp_bot - 3.0), tick_side=-1.0)
            msp.add_solid([(x_face, y_sp_bot), (x_face + 34.0, y_sp_bot), (x_face, y_sp_bot - 34.0)], dxfattribs={"layer": "S-WELD-DIM", "color": 1})

            _draw_weld_bead_line(msp, (x_bm0 + 45.0, y_bm_bot + 2.0), (x_bm0 + 215.0, y_bm_bot + 2.0), tick_side=1.0, tick_len=10.0)
            _draw_aws_weld_symbol(
                msp,
                targets=[(x_bm0 + 130.0, y_bm_bot + 4.0)],
                pt_knee=(x_bm0 + 470.0, y_bm_bot + 165.0),
                shelf_len=240.0,
                size_arrow="awF",
                len_arrow="Lf",
                tail_note="BOTH SIDES",
                text_h=19.0,
            )

            for xs_off in (95.0, 225.0):
                _rect(msp, x_bm0 + xs_off, y_bm_bot + bm_tf, 18.0, (y_bm_top - bm_tf) - (y_bm_bot + bm_tf), layer="S-HIDDEN")
            add_leader_callout(
                msp,
                pt_target=(x_bm0 + 243.0, y_bm_top - 70.0),
                pt_knee=(x_bm0 + 500.0, y_bm_top - 50.0),
                shelf_len=560.0,
                label="WEB BEARING STIFFENERS (IF REQ'D IN SCH.)",
                text_h=19.0,
            )

            x_dr = x_face + bs_v + 18.0
            add_linear_dim(msp, (x_dr, y_sp_bot), (x_dr, y_bm_bot), distance=75.0, angle=90.0, dimstyle="DIM_1_10", override_text="tp")
            add_linear_dim(msp, (x_dr, y_sp_bot - hs1_v), (x_dr, y_sp_bot), distance=75.0, angle=90.0, dimstyle="DIM_1_10", override_text="hs1")
            add_linear_dim(msp, (x_dr, y_st_bot), (x_dr, y_sp_bot - hs1_v), distance=75.0, angle=90.0, dimstyle="DIM_1_10", override_text="hs2")
            add_linear_dim(msp, (x_dr, y_st_bot), (x_dr, y_sp_bot), distance=175.0, angle=90.0, dimstyle="DIM_1_10", override_text="hs")

            add_linear_dim(msp, (x_face, y_st_bot), (x_face + bs1_v, y_st_bot), distance=-65.0, angle=0.0, dimstyle="DIM_1_10", override_text="bs1")
            add_linear_dim(msp, (x_face + bs1_v, y_st_bot), (x_face + bs_v, y_st_bot), distance=-65.0, angle=0.0, dimstyle="DIM_1_10", override_text="bs2")
            add_linear_dim(msp, (x_face, y_st_bot), (x_face + bs_v, y_st_bot), distance=-145.0, angle=0.0, dimstyle="DIM_1_10", override_text="bs")

            _draw_aws_weld_symbol(
                msp,
                targets=[(x_face + 6.0, y_st_bot + 80.0), (x_face + bs_v * 0.60, y_sp_bot - 6.0)],
                pt_knee=(x_face + bs_v + 380.0, y_st_bot - 25.0),
                shelf_len=210.0,
                size_arrow="aw",
                both_sides=True,
                tail_note="STIFF. WELD",
                text_h=20.0,
            )
        else:
            leg_v, t_v = 290.0, 30.0
            y_st_bot = y_bm_bot - leg_v
            msp.add_lwpolyline(
                [
                    (x_face, y_bm_bot), (x_face + leg_v, y_bm_bot), (x_face + leg_v, y_bm_bot - t_v),
                    (x_face + t_v, y_bm_bot - t_v), (x_face + t_v, y_st_bot), (x_face, y_st_bot),
                ],
                close=True, dxfattribs={"layer": "S-PLATE"},
            )
            add_rect_hatch(msp, x_face, y_bm_bot - t_v, leg_v, t_v, pattern="ANSI31", scale=9.0)
            _draw_weld_bead_line(msp, (x_face + 3.0, y_bm_bot), (x_face + 3.0, y_st_bot), tick_side=1.0)
            _draw_weld_bead_line(msp, (x_bm0 + 35.0, y_bm_bot + 2.0), (x_bm0 + 185.0, y_bm_bot + 2.0), tick_side=1.0, tick_len=10.0)
            _draw_aws_weld_symbol(
                msp, targets=[(x_bm0 + 110.0, y_bm_bot + 4.0)], pt_knee=(x_bm0 + 440.0, y_bm_bot + 165.0),
                shelf_len=220.0, size_arrow="awF", len_arrow="Lf", tail_note="BOTH SIDES", text_h=19.0,
            )
            add_linear_dim(msp, (x_face, y_st_bot), (x_face + leg_v, y_st_bot), distance=-85.0, angle=0.0, dimstyle="DIM_1_10", override_text="b (N+x)")
            add_linear_dim(msp, (x_face + leg_v + 18.0, y_st_bot), (x_face + leg_v + 18.0, y_bm_bot), distance=80.0, angle=90.0, dimstyle="DIM_1_10", override_text="h (LEG)")
            add_leader_callout(
                msp, pt_target=(x_face + leg_v * 0.45, y_bm_bot - t_v),
                pt_knee=(x_face + leg_v + 240.0, y_st_bot + 40.0), shelf_len=450.0,
                label="SEAT ANGLE (SEE SCHEDULE)", text_h=20.0,
            )

        _draw_section_cut_arrows(msp, x_bm0 + bm_len - 130.0, y_bm_bot - 60.0, y_bm_top + 40.0, tag="1")
        add_detail_title(
            msp,
            title=f"SIDE ELEVATION — {ctype} (COLUMN CONNECTION)",
            scale_text="SC. 1:10 (DIMENSIONS IN SCHEDULE ->)",
            x_center=x_mid_col,
            y_line=2310.0,
            width=2200.0,
            title_h=34.0,
        )

        # ----------------------------------------------------------------------
        # زون C: نمای روبرو (SECTION 1-1)
        # ----------------------------------------------------------------------
        y_sec_mid = 1480.0
        x_sec_c = x_mid_col
        _rect(msp, x_sec_c - 340.0, y_sec_mid - 490.0, 680.0, 990.0, layer="S-STEEL-COL")
        msp.add_line((x_sec_c, y_sec_mid - 510.0), (x_sec_c, y_sec_mid + 520.0), dxfattribs={"layer": "S-GRID"})

        i_bf, i_d, i_tf, i_tw = 300.0, 340.0, 28.0, 20.0
        y_t2 = y_sec_mid + 290.0
        y_b2 = y_t2 - i_d
        _rect(msp, x_sec_c - i_bf / 2.0, y_t2 - i_tf, i_bf, i_tf, layer="S-STEEL-MAIN")
        _rect(msp, x_sec_c - i_bf / 2.0, y_b2, i_bf, i_tf, layer="S-STEEL-MAIN")
        _rect(msp, x_sec_c - i_tw / 2.0, y_b2 + i_tf, i_tw, i_d - 2.0 * i_tf, layer="S-STEEL-MAIN")
        add_rect_hatch(msp, x_sec_c - i_bf / 2.0, y_t2 - i_tf, i_bf, i_tf, pattern="ANSI31", scale=10.0)
        add_rect_hatch(msp, x_sec_c - i_bf / 2.0, y_b2, i_bf, i_tf, pattern="ANSI31", scale=10.0)

        cw_top = 150.0
        _rect(msp, x_sec_c - cw_top / 2.0, y_t2, cw_top, 105.0, layer="S-STEEL-SEC")
        add_linear_dim(msp, (x_sec_c - cw_top / 2.0, y_t2 + 105.0), (x_sec_c + cw_top / 2.0, y_t2 + 105.0), distance=65.0, angle=0.0, dimstyle="DIM_1_10", override_text="Lc")
        add_leader_callout(
            msp, pt_target=(x_sec_c + cw_top / 2.0 - 15.0, y_t2 + 55.0),
            pt_knee=(x_sec_c + 380.0, y_t2 + 145.0), shelf_len=420.0,
            label="TOP CLIP ANGLE (WELD TOE ONLY)", text_h=20.0,
        )

        if is_stiff:
            w_s, tp_2, hs_2 = 460.0, 32.0, 340.0
            _rect(msp, x_sec_c - w_s / 2.0, y_b2 - tp_2, w_s, tp_2, layer="S-PLATE")
            add_linear_dim(msp, (x_sec_c - w_s / 2.0, y_b2), (x_sec_c + w_s / 2.0, y_b2), distance=95.0, angle=0.0, dimstyle="DIM_1_10", override_text="w_seat")
            s_in, ts_2 = 160.0, 28.0
            x_s1 = x_sec_c - s_in / 2.0 - ts_2
            x_s2 = x_sec_c + s_in / 2.0
            _rect(msp, x_s1, y_b2 - tp_2 - hs_2, ts_2, hs_2, layer="S-PLATE")
            _rect(msp, x_s2, y_b2 - tp_2 - hs_2, ts_2, hs_2, layer="S-PLATE")
            _draw_weld_bead_line(msp, (x_sec_c - w_s * 0.45, y_b2 - tp_2 - 3.0), (x_sec_c + w_s * 0.45, y_b2 - tp_2 - 3.0), tick_side=-1.0)
            for xw in (x_s1 - 2.0, x_s1 + ts_2 + 2.0, x_s2 - 2.0, x_s2 + ts_2 + 2.0):
                _draw_weld_bead_line(msp, (xw, y_b2 - tp_2 - 4.0), (xw, y_b2 - tp_2 - hs_2), tick_side=1.0, tick_len=9.0)
            add_linear_dim(msp, (x_sec_c - w_s / 2.0 - 15.0, y_b2 - tp_2), (x_sec_c - w_s / 2.0 - 15.0, y_b2), distance=-185.0, angle=90.0, dimstyle="DIM_1_10", override_text="tp")
            add_linear_dim(msp, (x_sec_c - w_s / 2.0 - 15.0, y_b2 - tp_2 - hs_2), (x_sec_c - w_s / 2.0 - 15.0, y_b2 - tp_2), distance=-185.0, angle=90.0, dimstyle="DIM_1_10", override_text="hs")
            add_linear_dim(msp, (x_s1 + ts_2, y_b2 - tp_2 - hs_2), (x_s2, y_b2 - tp_2 - hs_2), distance=-65.0, angle=0.0, dimstyle="DIM_1_10", override_text="s_in")
            _draw_aws_weld_symbol(
                msp, targets=[(x_sec_c - i_bf / 2.0, y_b2 + 4.0), (x_sec_c + i_bf / 2.0, y_b2 + 4.0)],
                pt_knee=(x_sec_c + 410.0, y_b2 + 120.0), shelf_len=210.0,
                size_arrow="awF", len_arrow="Lf", text_h=19.0,
            )
            _draw_aws_weld_symbol(
                msp, targets=[(x_s2 + ts_2 + 3.0, y_b2 - tp_2 - 140.0), (x_sec_c + w_s * 0.40, y_b2 - tp_2 - 5.0)],
                pt_knee=(x_sec_c + 420.0, y_b2 - tp_2 - 220.0), shelf_len=210.0,
                size_arrow="aw", tail_note="1 OR 2 STIFF.", text_h=19.0,
            )
        else:
            ls_w, ls_h = 420.0, 290.0
            x_sl, x_sr = x_sec_c - ls_w / 2.0, x_sec_c + ls_w / 2.0
            _rect(msp, x_sl, y_b2 - ls_h, ls_w, ls_h, layer="S-PLATE")
            _draw_weld_bead_line(msp, (x_sl, y_b2 - ls_h), (x_sl, y_b2), tick_side=1.0)
            _draw_weld_bead_line(msp, (x_sl, y_b2), (x_sl + 75.0, y_b2), tick_side=-1.0)
            _draw_weld_bead_line(msp, (x_sr, y_b2 - ls_h), (x_sr, y_b2), tick_side=-1.0)
            _draw_weld_bead_line(msp, (x_sr, y_b2), (x_sr - 75.0, y_b2), tick_side=1.0)
            add_linear_dim(msp, (x_sl, y_b2), (x_sl + 75.0, y_b2), distance=95.0, angle=0.0, dimstyle="DIM_1_10", override_text="2aw")
            add_linear_dim(msp, (x_sr - 75.0, y_b2), (x_sr, y_b2), distance=95.0, angle=0.0, dimstyle="DIM_1_10", override_text="2aw")
            add_linear_dim(msp, (x_sl, y_b2 - ls_h), (x_sr, y_b2 - ls_h), distance=-75.0, angle=0.0, dimstyle="DIM_1_10", override_text="L_seat")
            _draw_aws_weld_symbol(
                msp, targets=[(x_sr, y_b2 - 150.0)], pt_knee=(x_sr + 220.0, y_b2 - 210.0),
                shelf_len=200.0, size_arrow="aw", tail_note="SEAT WELD", text_h=19.0,
            )

        add_detail_title(
            msp, title="SECTION 1-1 (FRONT VIEW)", scale_text="SC. 1:10",
            x_center=x_sec_c, y_line=710.0, width=1350.0, title_h=30.0,
        )

    # زون D: نکات اجرایی استاندارد
    y_nt = 545.0
    add_text(msp, "GENERAL NOTES — SIMPLE WELDED CONNECTIONS (MABHAS 10 & AISC 360):", x_left, y_nt, 23.0, layer="S-TEXT-TITLE")
    notes = [
        "1. BEAM COPE CORNER RADIUS SHALL BE R >= 15mm (PRE-DRILL D25 HOLE & GRIND SMOOTH — AISC M2.2 / MABHAS 10).",
        "2. 2L & TEE CONNECTIONS: WELD B TOP RETURN c = 2*awB; DO NOT WELD BOTTOM EDGE TO PRESERVE PINNED ROTATION.",
        "3. SEAT / STIFFENED SEAT: TOP CLIP ANGLE IS NON-STRUCTURAL (WELD AT TOES ONLY); STIFFENER BEVEL PER SCHEDULE.",
        "4. SEISMIC ZONES & BRACED BAYS: USE E70XX/E80XX ELECTRODES; DO NOT COMBINE BOLTS & WELDS ON SAME SIDE.",
    ]
    for k, nt in enumerate(notes):
        add_text(msp, nt, x_left, y_nt - 54.0 * (k + 1), 19.0, layer="S-TEXT-NOTE")


def _natural_sec_key(sec: str) -> Tuple[int, str, Tuple[Any, ...]]:
    """مرتب‌سازی مهندسی استاندارد مقاطع (مشابه جدول زاگرس): IPE -> IPB/HEB -> J -> PG -> سایر."""
    import re
    s = (sec or "").upper().strip()
    if s.startswith("IPE"):
        fam = 0
    elif s.startswith(("IPB", "HEB", "HEA")):
        fam = 1
    elif s.startswith("J"):
        fam = 2
    elif s.startswith("PG"):
        fam = 3
    else:
        fam = 4
    toks = tuple((0, int(p)) if p.isdigit() else (1, p) for p in re.split(r"(\d+)", s) if p)
    return (fam, s[:3], toks)


def _build_simple_schedule_rows(
    ctype: str,
    grp_list: List[Any],
) -> Tuple[List[str], List[float], List[List[str]]]:
    """
    جدول Schedule کارگاهی استاندارد دفتر مشاور (بدون ستون‌های محاسباتی Ru و DCR — صرفاً ابعاد ساخت و جوشکاری)،
    مرتب‌شده به ترتیب طبیعی نام مقطع تیر (IPE160..IPE300..J37..J90..PG75..PG90).
    """
    sup_short = {
        "COL_FLANGE": "COL FLG",
        "COL_WEB": "COL WEB",
        "COL_BOX": "COL/WALL",
        "BEAM_WEB": "BEAM WEB",
    }
    ordered_grps = sorted(
        grp_list,
        key=lambda g: (
            _natural_sec_key(g.beam_section),
            0 if g.support_kind == "BEAM_WEB" else 1,
            g.skew_bucket_deg,
            g.type_id,
        ),
    )
    rows: List[List[str]] = []

    if ctype == "SIMPLE_STIFF_SEAT":
        headers = [
            "BEAM SEC", "TYPE ID", "QTY",
            "SEAT PL (w x bs x tp)", "STIFF (ns x hs x bs x ts)",
            "BEVEL (hs1/hs2 | bs1/bs2)", "s_in", "COL/STF WELD",
            "FIX WELD | TOP CLIP", "WEB STIFF", "EL/STL",
        ]
        col_widths = [430, 310, 190, 610, 660, 620, 210, 420, 560, 390, 320]
        for grp in ordered_grps:
            dr = grp.design_result
            if dr is None:
                continue
            g = dr.geometry or {}
            w_s = int(round(g.get("w_seat_mm", 240)))
            bs_v = int(round(g.get("bs_mm", 200)))
            tp_v = int(round(g.get("tp_mm", 15)))
            hs_v = int(round(g.get("hs_mm", 300)))
            ts_v = int(round(g.get("ts_mm", 15)))
            ns_v = int(g.get("n_stiffeners", 1))
            hs1, hs2, bs1, bs2 = _stiffener_bevel_dims(hs_v, bs_v)
            s_in_txt = f"{int(round(g.get('inner_gap_mm', 120)))}" if ns_v >= 2 else "-"
            aw_c = int(round(g.get("aw_col_mm", 8)))
            aw_f = int(round(g.get("aw_fix_mm", 6)))
            l_f = int(round(g.get("fix_len_mm", 100)))
            top_a = g.get("top_angle", "L60x6")
            bs_obj = g.get("beam_bearing_stiffeners")
            ws_txt = f"{bs_obj['n_pairs']}x2 PL{int(round(bs_obj['width_mm']))}x{int(round(bs_obj['t_mm']))}" if (bs_obj and bs_obj.get("needed")) else "NONE"
            rows.append([
                grp.beam_section[:18], grp.type_id, str(grp.end_count),
                f"PL{w_s}x{bs_v}x{tp_v}", f"{ns_v}x PL{hs_v}x{bs_v}x{ts_v}",
                f"h:{hs1}/{hs2} | b:{bs1}/{bs2}", s_in_txt, f"2x aw={aw_c}mm",
                f"{aw_f}x{l_f} | {top_a}(T)", ws_txt, f"{dr.electrode}/{dr.steel_grade}",
            ])
        return headers, col_widths, rows

    if ctype == "SIMPLE_SEAT":
        headers = [
            "BEAM SEC", "TYPE ID", "SUPPORT", "QTY",
            "SEAT ANGLE", "L_seat (mm)", "N / x (mm)",
            "COL WELD (+Ret)", "FIX WELD", "TOP CLIP (TOE)", "EL/STL",
        ]
        col_widths = [450, 320, 340, 210, 480, 330, 370, 620, 460, 680, 460]
        for grp in ordered_grps:
            dr = grp.design_result
            if dr is None:
                continue
            g = dr.geometry or {}
            aw_c = int(round(g.get("aw_col_mm", 8)))
            ret_c = int(round(g.get("return_c_mm", 2 * aw_c)))
            aw_f = int(round(g.get("aw_fix_mm", 5)))
            rows.append([
                grp.beam_section[:18], grp.type_id, sup_short.get(grp.support_kind, grp.support_kind),
                str(grp.end_count),
                str(g.get("seat_angle", "L120x10")), f"{int(round(g.get('L_seat_mm', 200)))}",
                f"{int(round(g.get('N_mm', 40)))} / {int(round(g.get('gap_mm', 15)))}",
                f"aw={aw_c} (+{ret_c})", f"aw={aw_f}x60",
                f"{g.get('top_angle', 'L60x6')} L=90", f"{dr.electrode}/{dr.steel_grade}",
            ])
        return headers, col_widths, rows

    if ctype == "SIMPLE_SKEW_TEE":
        headers = [
            "BEAM SEC", "TYPE ID", "SKEW", "QTY",
            "FLANGE PL (Lxbfxtf)", "STEM PL (Lxl_stxts)",
            "b_hor / x", "COPE (dxL, R15)",
            "WELD A / B(+Ret) / S-F", "EL/STL",
        ]
        col_widths = [440, 330, 230, 210, 610, 650, 370, 500, 960, 420]
        for grp in ordered_grps:
            dr = grp.design_result
            if dr is None:
                continue
            g = dr.geometry or {}
            L_v = int(round(g.get("L_mm", 140)))
            bf_v = int(round(g.get("bf_mm", 100)))
            tf_v = int(round(g.get("tf_mm", 10)))
            sl_v = int(round(g.get("stem_len_mm", 110)))
            ts_v = int(round(g.get("ts_mm", 10)))
            bh_v = int(round(g.get("b_hor_mm", 80)))
            gp_v = int(round(g.get("gap_mm", 15)))
            cp_txt = f"{int(round(g.get('cope_depth_mm', 35)))}x{int(round(g.get('cope_length_mm', 120)))}" if grp.is_coped_top else "NONE"
            awA = int(round(g.get("awA_mm", 6)))
            awB = int(round(g.get("awB_mm", 6)))
            ret = int(round(g.get("return_c_mm", 2 * awB)))
            awSF = int(round(g.get("aw_stem_flange_mm", 6)))
            rows.append([
                grp.beam_section[:18], grp.type_id, f"{grp.skew_bucket_deg}deg", str(grp.end_count),
                f"PL{L_v}x{bf_v}x{tf_v}", f"PL{L_v}x{sl_v}x{ts_v}",
                f"{bh_v} / {gp_v}", cp_txt,
                f"A:{awA} | B:{awB}(+{ret}) | SF:2x{awSF}", f"{dr.electrode}/{dr.steel_grade}",
            ])
        return headers, col_widths, rows

    headers = [
        "BEAM / JOIST", "TYPE ID", "SUPPORT", "QTY",
        "ELEMENT PROFILE", "L (mm)", "b_hor / x",
        "COPE (dxL, R15)", "WELD A (C-SHAPE)", "WELD B (+Ret)", "EL/STL",
    ]
    col_widths = [430, 310, 320, 210, 660, 270, 350, 480, 560, 730, 400]
    for grp in ordered_grps:
        dr = grp.design_result
        if dr is None:
            continue
        g = dr.geometry or {}
        L_v = int(round(g.get("L_mm", 140)))
        bh_v = int(round(g.get("b_hor_mm", max(40.0, g.get("leg_mm", 80.0) - g.get("gap_mm", 15.0)))))
        gp_v = int(round(g.get("gap_mm", 15)))
        cp_txt = f"{int(round(g.get('cope_depth_mm', 35)))}x{int(round(g.get('cope_length_mm', 80)))}" if grp.is_coped_top else "NONE"
        awA = int(round(g.get("awA_mm", 5)))
        awB = int(round(g.get("awB_mm", 6)))
        ret = int(round(g.get("return_c_mm", g.get("return_b_mm", 2 * awB))))
        sf_extra = f" SF:2x{int(round(g['aw_stem_flange_mm']))}" if g.get("aw_stem_flange_mm", 0) > 0 else ""
        prof_cad = dr.primary_spec.replace("×", "x").replace("½", "1/2 ").split("(")[0].strip()
        rows.append([
            grp.beam_section[:18], grp.type_id, sup_short.get(grp.support_kind, grp.support_kind),
            str(grp.end_count),
            prof_cad[:28], str(L_v), f"{bh_v} / {gp_v}",
            cp_txt, f"aw={awA} (L={L_v}+2x{bh_v})", f"aw={awB} (+{ret}){sf_extra}",
            f"{dr.electrode}/{dr.steel_grade}",
        ])
    return headers, col_widths, rows


def build_simple_connection_detail_sheets(
    sheet_mgr: A1SheetManager,
    simple_summary: Any,
    sheet_code_prefix: str = "S-05S",
) -> int:
    """تولید شیت(های) دیتیل اتصالات ساده (مفصلی) جوشی به تفکیک خانواده اتصال (ایزومتریک + ۲بعدی کامل + Schedule)."""
    if simple_summary is None or not getattr(simple_summary, "types", None):
        return 0

    by_conn: Dict[str, List[Any]] = {}
    for grp in simple_summary.types:
        if grp.design_result is not None:
            by_conn.setdefault(grp.conn_type, []).append(grp)

    family_order = [
        "SIMPLE_2L", "SIMPLE_1L", "SIMPLE_TEE",
        "SIMPLE_SKEW_TEE", "SIMPLE_SEAT", "SIMPLE_STIFF_SEAT",
    ]
    ordered_keys = [k for k in family_order if k in by_conn] + [k for k in by_conn if k not in family_order]

    sheets_created = 0
    rows_per_sheet = 34

    for ctype in ordered_keys:
        grp_list = by_conn[ctype]
        headers, col_widths, all_rows = _build_simple_schedule_rows(ctype, grp_list)
        rep_grp = grp_list[0]

        for page_idx, start in enumerate(range(0, len(all_rows), rows_per_sheet), start=1):
            chunk_rows = all_rows[start : start + rows_per_sheet]
            sheets_created += 1
            code = f"{sheet_code_prefix}-{sheets_created:02d}"
            box = sheet_mgr.add_sheet(
                sheet_title=f"SIMPLE WELDED CONNECTIONS — {ctype} (ISO + 2D + SCHEDULE P.{page_idx})",
                sheet_code=code,
                scale_label="1:10 / N.T.S",
            )
            msp = sheet_mgr.msp

            _draw_simple_left_column(msp, ctype=ctype, rep_grp=rep_grp, box=box)

            x_sep = box["x_min"] + 2940.0
            msp.add_line((x_sep, box["full_y_min"]), (x_sep, box["y_max"]), dxfattribs={"layer": "S-WELD-DIM"})

            draw_cad_table(
                msp,
                x0=x_sep + 120.0,
                y_top=box["y_max"],
                title=f"SIMPLE CONNECTIONS SCHEDULE — {ctype} ({len(grp_list)} TYPES | {sum(g.end_count for g in grp_list)} ENDS)",
                headers=headers,
                rows=chunk_rows,
                col_widths=col_widths,
                row_h=92.0,
                hdr_h=145.0,
                title_h=115.0,
                text_h=22.0,
            )

    return sheets_created


def export_simple_connections_dxf(
    simple_summary: Any,
    output_path: str | Path,
    project_name: str = "SteelConnPro Project",
    consultant_name: str = "SteelConnPro Engineering",
) -> Tuple[Path, int]:
    """تولید فایل DXF مستقل اتصالات ساده (مفصلی) جوشی (شیت‌های S-05S با ایزومتریک ۳بعدی + دیتیل کامل + Schedule)."""
    log = get_logger("SimpleDXF")
    out_p = Path(output_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    with debug_step(f"تولید نقشه اتوکد DXF اتصالات مفصلی (S-05S v2): {out_p.name}", "SimpleDXF"):
        doc = create_standard_dxf_doc(units_mm=True)
        mgr = A1SheetManager(doc, scale=10.0, project_name=project_name, consultant_name=consultant_name)
        n_sheets = build_simple_connection_detail_sheets(mgr, simple_summary, sheet_code_prefix="S-05S")
        if n_sheets <= 0:
            raise ValueError("هیچ تیپ اتصال مفصلی برای ترسیم DXF موجود نیست.")
        doc.saveas(out_p)
        log.info(f"✔ نقشه اتوکد اتصالات مفصلی ذخیره شد: {out_p} ({n_sheets} شیت S-05S)")
    return out_p, n_sheets
