# -*- coding: utf-8 -*-
"""
reports/simple_bolted_word.py
دفترچه محاسبات تشریحی اتصالات ساده (مفصلی) پیچی به سبک MathCAD با معادلات بومی Word (OMML — Cambria Math)
و شماتیک‌های ۲بعدی مهندسی (Matplotlib 180 DPI) — منطبق با مبحث دهم مقررات ملی ساختمان (۱۴۰۱) و آیین‌نامه AISC 360 (Part 10).
"""

from __future__ import annotations

import math
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Inches

from core.logger import debug_step, get_logger
from reports.word_exporter import (
    _CalcDocBuilder,
    _mfrac,
    _mparen,
    _mr,
    _msqrt,
    _mv,
)


def _sup_fa(kind: str) -> str:
    return {
        "COL_BOX": "ستون قوطی‌شکل (BOX)",
        "COL_FLANGE": "بال ستون H",
        "COL_WEB": "جان ستون H",
        "BEAM_WEB": "جان تیر اصلی",
    }.get(kind, kind or "-")


def _ctype_short(ct: str) -> str:
    return {
        "BOLT_2L_ALL":     "نبشی دوبل تمام‌پیچی در جان",
        "BOLT_2L_WB":      "نبشی دوبل جوشی-پیچی در جان",
        "BOLT_1L":         "نبشی تک پیچی در جان",
        "BOLT_TEE":        "سپری ½IPE پیچی در جان",
        "BOLT_ENDPLATE":   "ورق انتهایی برشی پیچی",
        "BOLT_SHEAR_TAB":  "ورق تکی برشی در جان (Shear Tab)",
        "BOLT_SEAT":       "نبشی نشیمن پیچی",
        "BOLT_STIFF_SEAT": "نشیمن تقویت‌شده پیچی + ورق جان",
        "BOLT_DBL_PLATE":  "دوورقه پیچی به سخت‌کننده جان تیر",
        "BOLT_SKEW_TAB":   "ورق تکی مورب پیچی",
    }.get(ct, ct)


def _draw_bolted_schematic_png(grp: Any, out_path: Path) -> Optional[Path]:
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from matplotlib.patches import Circle, Polygon, Rectangle
    except Exception:
        return None

    dr = grp.design_result
    if dr is None:
        return None
    d = dr.demand
    g = dr.geometry or {}
    ct = grp.conn_type

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(8.4, 3.6), dpi=180)
    fig.patch.set_facecolor("#FFFFFF")
    for ax in (ax1, ax2):
        ax.set_facecolor("#F8FAFC")
        ax.set_aspect("equal", adjustable="box")
        ax.axis("off")

    d_mm = max(160.0, float(d.d_mm))
    bf_mm = max(80.0, float(d.bf_mm))
    tf_mm = max(6.0, float(d.tf_mm))
    tw_mm = max(5.0, float(d.tw_mm))
    gap = float(g.get("gap_mm", dr.gap_mm or 15.0))
    sup_w = max(90.0, d_mm * 0.30)
    beam_L = max(260.0, d_mm * 1.15)
    y_top, y_bot = 0.5 * d_mm, -0.5 * d_mm

    ax1.add_patch(Rectangle((-sup_w, y_bot - 0.55 * d_mm), sup_w, 2.1 * d_mm, facecolor="#CBD5E1", edgecolor="#334155", lw=1.4))
    ax1.text(-0.5 * sup_w, y_top + 0.35 * d_mm, d.support_section or d.support_kind, ha="center", va="center", fontsize=7.5, fontweight="bold", color="#1E293B")

    x_bm0 = gap if ct != "BOLT_ENDPLATE" else float(g.get("tp_mm", 10.0))
    if ct == "BOLT_DBL_PLATE":
        f1 = float(g.get("F1_mm", 40.0))
        f2 = float(g.get("F2_mm", 95.0))
        x_st = f1 + 0.5 * f2
        h_st = max(float(g.get("h_mm", 220.0)) + 40.0, 0.85 * d_mm)
        ax1.add_patch(Rectangle((0, -0.5 * h_st), x_st, h_st, facecolor="#CFFAFE", edgecolor="#0891B2", lw=1.3))
        x_bm0 = x_st + gap

    cope_d = float(g.get("cope_depth_mm", 0.0)) if (d.is_coped_top and ct not in ("BOLT_DBL_PLATE", "BOLT_SEAT", "BOLT_STIFF_SEAT")) else 0.0
    cope_l = float(g.get("cope_length_mm", 95.0)) if cope_d > 0 else 0.0
    if cope_d > 0:
        ax1.add_patch(Rectangle((x_bm0 + cope_l, y_top - tf_mm), beam_L - cope_l, tf_mm, facecolor="#93C5FD", edgecolor="#0369A1", lw=1.1))
        ax1.add_patch(Rectangle((x_bm0, y_bot), beam_L, tf_mm, facecolor="#93C5FD", edgecolor="#0369A1", lw=1.1))
        pts_w = [(x_bm0, y_bot + tf_mm), (x_bm0 + beam_L, y_bot + tf_mm), (x_bm0 + beam_L, y_top - tf_mm), (x_bm0 + cope_l, y_top - tf_mm), (x_bm0 + cope_l, y_top - cope_d), (x_bm0, y_top - cope_d)]
        ax1.add_patch(Polygon(pts_w, closed=True, facecolor="#E0F2FE", edgecolor="#0369A1", lw=1.1))
    else:
        ax1.add_patch(Rectangle((x_bm0, y_bot), beam_L, d_mm, facecolor="#E0F2FE", edgecolor="#0369A1", lw=1.1))
        ax1.add_patch(Rectangle((x_bm0, y_top - tf_mm), beam_L, tf_mm, facecolor="#93C5FD", edgecolor="#0369A1", lw=1.0))
        ax1.add_patch(Rectangle((x_bm0, y_bot), beam_L, tf_mm, facecolor="#93C5FD", edgecolor="#0369A1", lw=1.0))

    r_bolt = max(4.5, float(g.get("d_b_mm", 20.0)) * 0.36)

    if ct == "BOLT_DBL_PLATE":
        h_pl = float(g.get("h_mm", 240.0))
        b_pl = float(g.get("b_mm", 175.0))
        f1 = float(g.get("F1_mm", 40.0))
        f2 = float(g.get("F2_mm", 95.0))
        f4 = float(g.get("F4_mm", 65.0))
        nr = int(g.get("n_bolts_per_col", 4))
        x_mid = x_bm0 - 0.5 * gap
        ax1.add_patch(Rectangle((x_mid - 0.5 * b_pl, -0.5 * h_pl), b_pl, h_pl, facecolor="#FDBA74", edgecolor="#C2410C", lw=1.4, alpha=0.88))
        for xc in (x_mid - 0.5 * f2, x_mid + 0.5 * f2):
            for i in range(nr):
                yb = (i - 0.5 * (nr - 1)) * f4
                ax1.add_patch(Circle((xc, yb), r_bolt, facecolor="#FACC15", edgecolor="#0F172A", lw=1.0))
        ax1.plot([0, 0], [-0.5 * h_pl - 15, 0.5 * h_pl + 15], color="#DC2626", lw=2.4)
        ax1.text(x_mid, -0.5 * h_pl - 22, f"F1={f1:.0f} | F2={f2:.0f} | F4={f4:.0f}", ha="center", fontsize=6.8, color="#9A3412")
    elif ct in ("BOLT_SHEAR_TAB", "BOLT_SKEW_TAB", "BOLT_TEE"):
        L_pl = float(g.get("L_mm", 210.0))
        b_pl = float(g.get("b_pl_mm", g.get("stem_len_mm", 100.0)))
        a_m = float(g.get("a_mm", 55.0))
        s_m = float(g.get("s_mm", 65.0))
        s_h = float(g.get("s_h_mm", 60.0))
        nr = int(g.get("n_rows", 3))
        nc = int(g.get("n_cols", 1))
        ax1.add_patch(Rectangle((0, -0.5 * L_pl), b_pl, L_pl, facecolor="#FDBA74", edgecolor="#C2410C", lw=1.4, alpha=0.88))
        ax1.plot([0, 0], [-0.5 * L_pl, 0.5 * L_pl], color="#DC2626", lw=2.6)
        for ic in range(nc):
            xc = a_m + ((ic - 0.5) * s_h if nc == 2 else 0.0)
            for ir in range(nr):
                yb = (ir - 0.5 * (nr - 1)) * s_m
                ax1.add_patch(Circle((xc, yb), r_bolt, facecolor="#FACC15", edgecolor="#0F172A", lw=1.0))
        ax1.text(0.5 * b_pl, -0.5 * L_pl - 22, f"L={L_pl:.0f} | a={a_m:.0f} | s={s_m:.0f}", ha="center", fontsize=6.8, color="#9A3412")
    elif ct in ("BOLT_2L_ALL", "BOLT_2L_WB", "BOLT_1L"):
        L_a = float(g.get("L_mm", 180.0))
        leg = float(g.get("leg_mm", 90.0))
        s_m = float(g.get("s_mm", 65.0))
        nr = int(g.get("n_rows", 3))
        a_m = float(g.get("a_mm", gap + 35.0))
        ax1.add_patch(Rectangle((0, -0.5 * L_a), leg, L_a, facecolor="#FDBA74", edgecolor="#C2410C", lw=1.4, alpha=0.88))
        if g.get("variant") == "WELD_WEB_BOLT_SUP":
            ax1.plot([gap, leg, leg, gap], [0.5 * L_a, 0.5 * L_a, -0.5 * L_a, -0.5 * L_a], color="#DC2626", lw=2.2)
            for ir in range(nr):
                yb = (ir - 0.5 * (nr - 1)) * s_m
                ax1.add_patch(Rectangle((-10, yb - 4), 22, 8, facecolor="#FACC15", edgecolor="#0F172A", lw=0.8))
        else:
            for ir in range(nr):
                yb = (ir - 0.5 * (nr - 1)) * s_m
                ax1.add_patch(Circle((min(leg - 15.0, a_m), yb), r_bolt, facecolor="#FACC15", edgecolor="#0F172A", lw=1.0))
            if g.get("variant") == "WELD_SUP_BOLT_WEB":
                ax1.plot([0, 0], [-0.5 * L_a, 0.5 * L_a], color="#DC2626", lw=2.6)
            else:
                for ir in range(nr):
                    yb = (ir - 0.5 * (nr - 1)) * s_m
                    ax1.add_patch(Rectangle((-10, yb - 4), 22, 8, facecolor="#FACC15", edgecolor="#0F172A", lw=0.8))
    elif ct == "BOLT_ENDPLATE":
        L_ep = float(g.get("L_mm", 200.0))
        tp = float(g.get("tp_mm", 10.0))
        nr = int(g.get("n_rows", 3))
        s_m = float(g.get("s_mm", 65.0))
        ax1.add_patch(Rectangle((0, -0.5 * L_ep), tp, L_ep, facecolor="#FDBA74", edgecolor="#C2410C", lw=1.4))
        ax1.plot([tp, tp], [-0.5 * L_ep, 0.5 * L_ep], color="#DC2626", lw=2.4)
        for ir in range(nr):
            yb = (ir - 0.5 * (nr - 1)) * s_m
            ax1.add_patch(Rectangle((-14, yb - 4), 28, 8, facecolor="#FACC15", edgecolor="#0F172A", lw=0.9))
    else:
        ax1.add_patch(Rectangle((0, y_top), 80, 10, facecolor="#6EE7B7", edgecolor="#047857", lw=1.2))
        ax1.add_patch(Rectangle((0, y_top), 10, 80, facecolor="#6EE7B7", edgecolor="#047857", lw=1.2))
        ax1.add_patch(Rectangle((-10, y_top + 38), 26, 8, facecolor="#CBD5E1", edgecolor="#0F172A", lw=0.8))
        if ct == "BOLT_SEAT":
            leg = float(g.get("leg_mm", 120.0))
            ta = float(g.get("t_a_mm", 10.0))
            ax1.add_patch(Rectangle((0, y_bot - ta), leg, ta, facecolor="#FDBA74", edgecolor="#C2410C", lw=1.3))
            ax1.add_patch(Rectangle((0, y_bot - leg), ta, leg, facecolor="#FDBA74", edgecolor="#C2410C", lw=1.3))
            if g.get("variant") == "WELD_SUP_BOLT_BM":
                ax1.plot([0, 0], [y_bot - leg, y_bot], color="#DC2626", lw=2.6)
            else:
                for yb in (y_bot - 0.35 * leg, y_bot - 0.72 * leg):
                    ax1.add_patch(Rectangle((-12, yb - 4), 26, 8, facecolor="#FACC15", edgecolor="#0F172A", lw=0.8))
        else:
            bs = float(g.get("bs_mm", 220.0))
            tp = float(g.get("tp_mm", 20.0))
            hs = float(g.get("hs_mm", 350.0))
            ax1.add_patch(Rectangle((0, y_bot - tp), bs, tp, facecolor="#FDBA74", edgecolor="#C2410C", lw=1.3))
            pts_s = [(0, y_bot - tp), (bs * 0.96, y_bot - tp), (bs * 0.96, y_bot - tp - 0.38 * hs), (bs * 0.40, y_bot - tp - hs), (0, y_bot - tp - hs)]
            ax1.add_patch(Polygon(pts_s, closed=True, facecolor="#FB923C", edgecolor="#9A3412", lw=1.3))
            ax1.plot([0, 0], [y_bot - tp - hs, y_bot - tp], color="#DC2626", lw=2.6)
            if g.get("include_web_plate"):
                hwp = float(g.get("web_plate_h_mm", 200.0))
                bwp = float(g.get("web_plate_b_mm", 95.0))
                ax1.add_patch(Rectangle((0, -0.5 * hwp), bwp, hwp, facecolor="#A5F3FC", edgecolor="#0E7490", lw=1.1, alpha=0.85))
                nwb = int(g.get("web_bolt_count", 4))
                swb = float(g.get("web_bolt_s_mm", 60.0))
                for ir in range(nwb):
                    ax1.add_patch(Circle((gap + 0.5 * (bwp - gap), (ir - 0.5 * (nwb - 1)) * swb), r_bolt * 0.85, facecolor="#FACC15", edgecolor="#0F172A", lw=0.8))

    ax1.set_xlim(-sup_w - 20, x_bm0 + beam_L + 25)
    y_lo_lim = y_bot - (float(g.get("hs_mm", 140.0)) + 55.0 if ct == "BOLT_STIFF_SEAT" else 0.55 * d_mm)
    ax1.set_ylim(y_lo_lim, y_top + 115.0)
    ax1.set_title(f"Side Elevation — {grp.type_id} ({grp.beam_section})", fontsize=8.5, fontweight="bold", color="#0F172A")

    ax2.add_patch(Rectangle((-0.5 * bf_mm, y_top - tf_mm), bf_mm, tf_mm, facecolor="#93C5FD", edgecolor="#0369A1", lw=1.2))
    ax2.add_patch(Rectangle((-0.5 * bf_mm, y_bot), bf_mm, tf_mm, facecolor="#93C5FD", edgecolor="#0369A1", lw=1.2))
    ax2.add_patch(Rectangle((-0.5 * tw_mm, y_bot + tf_mm), tw_mm, d_mm - 2 * tf_mm, facecolor="#E0F2FE", edgecolor="#0369A1", lw=1.2))

    if ct in ("BOLT_2L_ALL", "BOLT_2L_WB", "BOLT_1L"):
        L_a = float(g.get("L_mm", 180.0))
        leg = float(g.get("leg_mm", 90.0))
        nr = int(g.get("n_rows", 3))
        s_m = float(g.get("s_mm", 65.0))
        sides = [1] if ct == "BOLT_1L" else [-1, 1]
        for sgn in sides:
            x0 = 0.5 * tw_mm if sgn > 0 else -(0.5 * tw_mm + leg)
            ax2.add_patch(Rectangle((x0, -0.5 * L_a), leg, L_a, facecolor="#FDBA74", edgecolor="#C2410C", lw=1.2, alpha=0.85))
            if g.get("variant") != "WELD_SUP_BOLT_WEB":
                for ir in range(nr):
                    ax2.add_patch(Circle((sgn * (0.5 * tw_mm + 0.55 * leg), (ir - 0.5 * (nr - 1)) * s_m), r_bolt, facecolor="#FACC15", edgecolor="#0F172A", lw=0.9))
    elif ct == "BOLT_ENDPLATE":
        L_ep = float(g.get("L_mm", 200.0))
        b_ep = float(g.get("b_ep_mm", 150.0))
        g_m = float(g.get("g_mm", 80.0))
        nr = int(g.get("n_rows", 3))
        s_m = float(g.get("s_mm", 65.0))
        ax2.add_patch(Rectangle((-0.5 * b_ep, -0.5 * L_ep), b_ep, L_ep, facecolor="#FDBA74", edgecolor="#C2410C", lw=1.2, alpha=0.78))
        for sgn in (-1, 1):
            for ir in range(nr):
                ax2.add_patch(Circle((sgn * 0.5 * g_m, (ir - 0.5 * (nr - 1)) * s_m), r_bolt, facecolor="#FACC15", edgecolor="#0F172A", lw=0.9))
    elif ct in ("BOLT_SEAT", "BOLT_STIFF_SEAT"):
        w_s = float(g.get("w_seat_mm", g.get("L_seat_mm", 180.0)))
        tp = float(g.get("tp_mm", g.get("t_a_mm", 15.0)))
        ax2.add_patch(Rectangle((-0.5 * w_s, y_bot - tp), w_s, tp, facecolor="#FDBA74", edgecolor="#C2410C", lw=1.2))
        ax2.add_patch(Rectangle((-0.45 * bf_mm, y_top), 0.90 * bf_mm, 80, facecolor="#6EE7B7", edgecolor="#047857", lw=1.1, alpha=0.85))
        if ct == "BOLT_STIFF_SEAT":
            hs = float(g.get("hs_mm", 350.0))
            ts = float(g.get("ts_mm", 20.0))
            ns = int(g.get("n_stiffeners", 1))
            s_in = float(g.get("inner_gap_mm", 90.0))
            xs = [0.0] if ns == 1 else ([-(s_in + ts) * 0.5, (s_in + ts) * 0.5] if ns == 2 else [-(s_in + ts), 0.0, (s_in + ts)])
            for xst in xs:
                ax2.add_patch(Rectangle((xst - 0.5 * ts, y_bot - tp - hs), ts, hs, facecolor="#FB923C", edgecolor="#9A3412", lw=1.2))
    else:
        L_pl = float(g.get("L_mm", g.get("h_mm", 210.0)))
        tp = float(g.get("tp_mm", g.get("t_mm", 10.0)))
        ax2.add_patch(Rectangle((0.5 * tw_mm, -0.5 * L_pl), tp, L_pl, facecolor="#FDBA74", edgecolor="#C2410C", lw=1.2))
        if ct == "BOLT_DBL_PLATE":
            ax2.add_patch(Rectangle((-0.5 * tw_mm - tp, -0.5 * L_pl), tp, L_pl, facecolor="#FDBA74", edgecolor="#C2410C", lw=1.2))

    x_span = max(bf_mm * 0.85, 160.0)
    ax2.set_xlim(-x_span, x_span)
    ax2.set_ylim(y_lo_lim, y_top + 115.0)
    ax2.set_title(f"Section View — {dr.bolt_spec}", fontsize=8.0, fontweight="bold", color="#0F172A")

    fig.suptitle(f"{grp.type_id} | {dr.primary_spec} | Ru={grp.max_ru_kN:.1f} kN | Max DCR={dr.max_dcr:.3f}", fontsize=8.5, fontweight="bold", color="#1E3A8A", y=0.98)
    plt.tight_layout(rect=[0, 0, 1, 0.94])
    fig.savefig(out_path, dpi=180)
    plt.close(fig)
    return out_path


def _add_bolted_mathcad_omml(b: _CalcDocBuilder, grp: Any) -> None:
    dr = grp.design_result
    if dr is None:
        return
    d = dr.demand
    g = dr.geometry or {}
    c = dr.calcs or {}
    ct = grp.conn_type
    ru = float(d.ru_kN)
    fy = float(dr.fy_conn_mpa)
    fu = float(dr.fu_conn_mpa)
    fue = float(dr.fue_mpa)
    is_sc = (dr.bolt_behavior == "SLIP_CRITICAL")

    b.add_step_banner(
        f"گام ۱: مشخصات مصالح، پیچ ({dr.bolt_grade}) و نیروهای طرح LRFD",
        "بندهای ۱۰-۲-۹-۳ و ۱۰-۳-۲-۱۱-۲ مبحث دهم / AISC J3",
    )
    d_b = float(g.get("d_b_mm", 20.0))
    a_bi = 0.25 * math.pi * (d_b ** 2)
    fnv = {"8.8": 360.0, "10.9": 450.0, "A325": 372.0, "A490": 469.0}.get(dr.bolt_grade, 450.0)
    rn_sh = a_bi * fnv / 1000.0

    steps1 = [
        (
            "عکس‌العمل تکیه‌گاهی طرح (LRFD)",
            _mv("R", "u") + _mr(f" = {ru:.2f} kN  |  فولاد اتصال: {dr.steel_grade} (")
            + _mv("F", "y") + _mr(f"={fy:.0f}, ") + _mv("F", "u") + _mr(f"={fu:.0f} MPa)  |  الکترود: {dr.electrode} (")
            + _mv("F", "ue") + _mr(f"={fue:.0f} MPa)"),
            f"منبع: {d.demand_source}",
            None,
        ),
        (
            "مقاومت برشی یک صفحه پیچ (رزوه در صفحه برش)",
            _mv("φr", "n,v") + _mr(" = 0.75·") + _mv("A", "bi") + _mr("·") + _mv("F", "nv")
            + _mr(f" = 0.75×{a_bi:.1f}×{fnv:.0f}×10⁻³ = {0.75*rn_sh:.2f} kN/plane"),
            f"{g.get('bolt_name','M20')} ({dr.bolt_grade}-{'SC' if is_sc else 'PT'})",
            None,
        ),
    ]
    if d.is_coped_top:
        steps1.append((
            "مشخصات برش بال فوقانی (Cope)",
            _mv("d", "c") + _mr(f" = {g.get('cope_depth_mm', d.cope_depth_mm):.0f} mm  |  ")
            + _mv("c", "L") + _mr(f" = {g.get('cope_length_mm', d.cope_length_mm):.0f} mm  |  R ≥ 15 mm (AISC M2.2)"),
            "تیر کوپ‌شده",
            None,
        ))
    b.add_mathcad_block(steps1)

    if ct in ("BOLT_SHEAR_TAB", "BOLT_SKEW_TAB"):
        L_mm = float(g.get("L_mm", 210.0))
        tp = float(g.get("tp_mm", 10.0))
        e_mm = float(g.get("e_mm", 27.5))
        nr = int(g.get("n_rows", 3))
        nc = int(g.get("n_cols", 1))
        aw_s = float(g.get("aw_sup_mm", 8.0))
        ecc = c.get("ecc", {})
        bs = c.get("block_shear", {})
        b.add_step_banner("گام ۲: کنترل ورق تکی (برش + خمش)، پیچش گروه پیچ‌ها و جوش دوطرفه تکیه‌گاه", "بندهای ۱۰-۲-۹-۳ و ۱۰-۲-۹-۴ مبحث ۱۰ / AISC Part 10")
        steps2 = [
            (
                "نیروی برآیند بحرانی‌ترین پیچ (برش + پیچش)",
                _mv("r", "u") + _mr(" = ") + _msqrt(_mv("r", "vy", "2") + _mr(" + ") + _mv("r", "Tx", "2"))
                + _mr(f" = √({ecc.get('r_vy_kN',0):.2f}² + {ecc.get('r_tx_kN',0):.2f}²) = {ecc.get('r_u_kN',0):.2f} kN  (e={e_mm:.1f} mm, {nr}×{nc})"),
                f"Σr²={ecc.get('sum_r2_mm2',0):.0f} mm²",
                ecc.get("r_u_kN", 0) <= 0.75 * rn_sh + 1e-6,
            ),
            (
                "کنترل خمش ورق تکی (M = Ru·e)",
                _mv("M", "u") + _mr(f" = {ru:.1f}×{e_mm:.1f}×10⁻³ = {ru*e_mm/1000:.2f} kN·m  |  Z={c.get('Z_mm3',0)/1e3:.1f}×10³ , Z_net={c.get('Znet_mm3',0)/1e3:.1f}×10³ mm³"),
                f"PL {L_mm:.0f}×{g.get('b_pl_mm',0):.0f}×{tp:.0f}",
                (ru * e_mm / 1000.0) <= min(0.9 * c.get("Z_mm3", 1) * fy, 0.75 * c.get("Znet_mm3", 1) * fu) / 1e6 + 1e-6,
            ),
            (
                "گسیختگی قالبی (Block Shear — AISC J4-5)",
                _mv("φR", "n") + _mr(" = 0.75·[min(0.6") + _mv("F", "y") + _mv("A", "gv") + _mr(", 0.6") + _mv("F", "u") + _mv("A", "nv")
                + _mr(") + ") + _mv("U", "bs") + _mv("F", "u") + _mv("A", "nt") + _mr(f"] = {bs.get('phi_rn_kN',0):.2f} kN"),
                f"Ru={ru:.1f} kN",
                ru <= bs.get("phi_rn_kN", 0) + 1e-6,
            ),
            (
                "جوش دوطرفه به تکیه‌گاه (aw ≥ 5/8·tp و V+M)",
                _mv("f", "ru,w") + _mr(" = ") + _msqrt(_mparen(_mfrac(_mv("R", "u"), _mr("2L"))) + _mv("", "", "2") + _mr(" + ") + _mparen(_mfrac(_mv("R", "u") + _mr("(a−e)"), _mv("S", "w"))) + _mv("", "", "2"))
                + _mr(f" = {c.get('f_ru_w_N_mm',0):.1f} N/mm  |  aw={aw_s:.0f} mm ≥ 5/8·{tp:.0f}={0.625*tp:.2f} mm"),
                f"cap={0.75*0.6*fue*0.707*aw_s:.1f} N/mm",
                c.get("f_ru_w_N_mm", 0) <= 0.75 * 0.6 * fue * 0.707 * aw_s + 1e-6,
            ),
        ]
        b.add_mathcad_block(steps2)

    elif ct == "BOLT_DBL_PLATE":
        h_pl = float(g.get("h_mm", 250.0))
        b_pl = float(g.get("b_mm", 175.0))
        t_pl = float(g.get("t_mm", 10.0))
        f2 = float(g.get("F2_mm", 95.0))
        nr = int(g.get("n_bolts_per_col", 4))
        ecc = c.get("ecc", {})
        bs = c.get("block_shear_plates", {})
        b.add_step_banner("گام ۲: طراحی دوورقه پیچی دوبرشه + سخت‌کننده عمودی جان تیر اصلی", "بندهای 10-2-9-3 و 10-2-9-4 مبحث ۱۰")
        steps2 = [
            (
                "نیروی پیچ‌های دوبرشه (هر ستون n ردیف)",
                _mv("r", "u,plane") + _mr(" = ") + _mfrac(_mv("r", "u,bolt"), _mr("2"))
                + _mr(f" = {ecc.get('r_u_kN',0):.2f} / 2 = {0.5*ecc.get('r_u_kN',0):.2f} kN/plane  (e = F2/2 = {0.5*f2:.1f} mm)"),
                f"2×{nr} {g.get('bolt_name','')}",
                0.5 * ecc.get("r_u_kN", 0) <= 0.75 * rn_sh + 1e-6,
            ),
            (
                "تسلیم و گسیختگی برشی دو ورق (2×PL-1)",
                _mv("φV", "n,y") + _mr(f" = 0.6·{fy:.0f}×(2×{t_pl:.0f}×{h_pl:.0f})×10⁻³ = {0.6*fy*2*t_pl*h_pl/1000:.1f} kN  |  ")
                + _mv("φR", "n,BS") + _mr(f" = {bs.get('phi_rn_kN',0):.1f} kN"),
                f"2×PL {h_pl:.0f}×{b_pl:.0f}×{t_pl:.0f}",
                ru <= min(0.6 * fy * 2 * t_pl * h_pl / 1000.0, bs.get("phi_rn_kN", 1e9)) + 1e-6,
            ),
            (
                "جوش دوطرفه ورق سخت‌کننده به جان تیر اصلی",
                _mv("f", "ru,st") + _mr(" = ") + _mfrac(_mv("R", "u"), _mr("2") + _mv("h", "st"))
                + _mr(f" = {c.get('f_ru_stiff_N_mm',0):.1f} N/mm  |  t_stiff = {g.get('t_stiff_mm',0):.0f} mm  |  2×aw = {g.get('aw_stiff_mm',0):.0f} mm"),
                f"cap={0.75*0.6*fue*0.707*float(g.get('aw_stiff_mm',6)):.1f} N/mm",
                True,
            ),
        ]
        b.add_mathcad_block(steps2)

    elif ct in ("BOLT_2L_ALL", "BOLT_2L_WB", "BOLT_1L", "BOLT_TEE", "BOLT_ENDPLATE"):
        b.add_step_banner(f"گام ۲: کنترل‌های اختصاصی {_ctype_short(ct)}", "بندهای ۱۰-۲-۹-۲ تا ۱۰-۲-۹-۴ مبحث ۱۰ / AISC Part 10")
        steps2 = []
        if ct == "BOLT_2L_WB" and g.get("variant") == "WELD_SUP_BOLT_WEB":
            awB = float(g.get("awB_mm", 6.0))
            f_b = float(c.get("f_ru_b_N_mm", 0.0))
            steps2.append((
                "جوش B به تکیه‌گاه (روش بلاجت — AISC Part 10)",
                _mv("f", "r") + _mr(" = ") + _mfrac(_mv("R", "u"), _mr("2L")) + _msqrt(_mr("1 + ") + _mfrac(_mr("12.96") + _mv("e", "2", "2"), _mv("L", "", "2")))
                + _mr(f" = {f_b:.2f} N/mm  ≤  {0.75*0.6*fue*0.707*awB:.2f} N/mm (aw={awB:.0f}, Ret={g.get('return_c_mm',0):.0f}mm)"),
                f"2{g.get('angle_name','')}",
                f_b <= 0.75 * 0.6 * fue * 0.707 * awB + 1e-6,
            ))
        elif ct == "BOLT_TEE":
            steps2.append((
                "ضوابط شکل‌پذیری دورانی سپری (AISC Part 10)",
                _mv("a", "w,min") + _mr(f" = {c.get('awB_duct_mm',0):.2f} mm ≤ aw={g.get('awB_mm',0):.0f} mm  |  ")
                + _mv("t", "s") + _mr(f" = {g.get('ts_mm',0):.1f} mm ≤ ") + _mfrac(_mv("d", "b"), _mr("2")) + _mr(f" + 2 = {0.5*d_b+2:.1f} mm"),
                g.get("tee_name", ""),
                float(g.get("ts_mm", 0)) <= 0.5 * d_b + 2.0 + 1e-6,
            ))
        elif ct == "BOLT_ENDPLATE":
            awW = float(g.get("aw_web_mm", 6.0))
            steps2.append((
                "جوش دوطرفه به جان تیر (برش خالص بدون برگشت)",
                _mv("f", "ru,w") + _mr(" = ") + _mfrac(_mv("R", "u"), _mr("2L"))
                + _mr(f" = {c.get('f_ru_w_N_mm',0):.1f} N/mm  ≤  {0.75*0.6*fue*0.707*awW:.1f} N/mm (g={g.get('g_mm',80):.0f} mm)"),
                f"aw={awW:.0f}mm",
                c.get("f_ru_w_N_mm", 0) <= 0.75 * 0.6 * fue * 0.707 * awW + 1e-6,
            ))
        if not steps2:
            top_ck = max(dr.checks, key=lambda x: x.dcr) if dr.checks else None
            if top_ck:
                steps2.append((
                    f"کنترل حاکم: {top_ck.name}",
                    _mr(f"Demand = {top_ck.demand:.2f} {top_ck.unit}  ≤  Capacity = {top_ck.capacity:.2f} {top_ck.unit}"),
                    f"D/C = {top_ck.dcr:.3f}",
                    top_ck.is_ok,
                ))
        b.add_mathcad_block(steps2)

    else:
        brg = c.get("bearing_N", {})
        b.add_step_banner("گام ۲: طول تماس نشیمن (N)، سخت‌کننده / ساق نشیمن و پیچ‌های مهار", "بندهای ۱۰-۲-۹-۱۰ و ۱۰-۲-۹-۳ مبحث ۱۰ / AISC J10")
        steps2 = [
            (
                "حداقل طول تماس نشیمن (تسلیم و چروکیدگی جان)",
                _mv("N", "req") + _mr(f" = max(k={d.k_mm:.1f}, N_y={brg.get('N_yield_mm',0):.1f}, N_cr={brg.get('N_crip_mm',0):.1f}) = {brg.get('N_mm',0):.1f} mm"),
                brg.get("mode", ""),
                None,
            ),
        ]
        if ct == "BOLT_STIFF_SEAT":
            ns = int(g.get("n_stiffeners", 1))
            hs = float(g.get("hs_mm", 350.0))
            bs = float(g.get("bs_mm", 220.0))
            ts = float(g.get("ts_mm", 20.0))
            awC = float(g.get("aw_col_mm", 10.0))
            steps2.append((
                "جوش سخت‌کننده ذوزنقه‌ای به ستون و ورق نشیمن",
                _mv("f", "ru") + _mr(" = ") + _mfrac(_mv("R", "u"), _mr(f"2.4·{ns}·") + _mv("h", "s"))
                + _msqrt(_mr("1 + ") + _mfrac(_mr("16") + _mv("e", "s", "2"), _mv("h", "s", "2")))
                + _mr(f" = {c.get('f_ru_N_mm',0):.1f} N/mm  ≤  {0.75*0.6*fue*0.707*awC:.1f} N/mm (aw={awC:.0f}mm)"),
                f"{ns}×PL {hs:.0f}×{bs:.0f}×{ts:.0f}",
                c.get("f_ru_N_mm", 0) <= 0.75 * 0.6 * fue * 0.707 * awC + 1e-6,
            ))
        else:
            steps2.append((
                "خروج از مرکزیت و نیروی پیچ‌های نشیمن",
                _mv("e", "f") + _mr(f" = x + N/2 = {g.get('ef_mm',0):.1f} mm  |  ")
                + _mv("e", "1") + _mr(f" = e_f − t − r1 = {g.get('e1_mm',0):.1f} mm  |  ")
                + _mv("M", "u") + _mr(f" = {c.get('M_u_kNm',0):.2f} kN·m"),
                dr.bolt_spec,
                dr.all_checks_ok,
            ))
        b.add_mathcad_block(steps2)


def _pick_representative_bolted_types(types: List[Any], max_detailed: int = 20) -> List[Any]:
    if len(types) <= max_detailed:
        return list(types)
    selected: List[Any] = []
    seen = set()
    by_ct: Dict[str, List[Any]] = {}
    for g in types:
        by_ct.setdefault(g.conn_type, []).append(g)
    for _, grp_list in sorted(by_ct.items()):
        top = max(grp_list, key=lambda x: (x.max_ru_kN, x.end_count))
        if top.type_id not in seen:
            selected.append(top)
            seen.add(top.type_id)
    for g in sorted(types, key=lambda x: (-x.end_count, -x.max_ru_kN)):
        if len(selected) >= max_detailed:
            break
        if g.type_id not in seen:
            selected.append(g)
            seen.add(g.type_id)
    return selected


def add_simple_bolted_chapter(
    b: _CalcDocBuilder,
    bolted_summary: Any,
    chapter_num: int = 9,
    max_detailed_types: int = 20,
    embed_schematics: bool = True,
    start_on_new_page: bool = True,
) -> None:
    if bolted_summary is None or not getattr(bolted_summary, "types", None):
        return
    if start_on_new_page:
        b.doc.add_page_break()

    cfg = bolted_summary.config
    beh_fa = "لغزش بحرانی (Slip-Critical — کلاس A)" if cfg.bolt_behavior == "SLIP_CRITICAL" else "اتکایی پیش‌تنیده (Bearing-Type Pretensioned)"
    b.add_h(f"{chapter_num}. طراحی تشریحی و تیپ‌بندی اتصالات ساده (مفصلی) پیچی — روش LRFD", level=1, size=14.5)
    b.add_p(
        f"کل انتهاهای مفصلی طراحی‌شده: {bolted_summary.total_pinned_ends:,d} انتها "
        f"(تیر به ستون/دیوار: {bolted_summary.total_beam_to_col_ends:,d} | تیر فرعی به تیر اصلی: {bolted_summary.total_beam_to_beam_ends:,d} | "
        f"اتصالات مورب: {bolted_summary.total_skewed_ends:,d}) — "
        f"تیپ‌بندی در {bolted_summary.total_types} تیپ اجرایی ({bolted_summary.reduction_pct:.1f}% کاهش تنوع | "
        f"قبول: {bolted_summary.passed_types} | نیازمند بررسی: {bolted_summary.failed_types}).",
        bold=True,
    )
    b.add_p(
        f"مشخصات مبنای طراحی: پیچ پرمقاومت رده {cfg.bolt_grade} | رفتار اتصال: {beh_fa} | نوع سوراخ: {cfg.hole_type} | "
        f"الکترود جوش‌های کارخانه‌ای: {cfg.electrode} | فولاد قطعات اتصال: {cfg.steel_grade} — "
        "مراجع: مبحث دهم مقررات ملی ساختمان (ویرایش ۱۴۰۱ — بندهای ۱۰-۲-۹-۳، ۱۰-۲-۹-۴، ۱۰-۳-۲-۱۱-۲ و ۱۰-۳-۴-۲-۶-۲) و آیین‌نامه AISC 360 (فصل J و بخش ۱۰).",
        size=9.4, color=b.SLATE,
    )

    b.add_h(f"{chapter_num}-۱. جدول جامع فهرست تیپ‌های اتصال مفصلی پیچی کل ساختمان", level=2, size=12.5)
    idx_rows = []
    for g in bolted_summary.types:
        dr = g.design_result
        if dr is None:
            continue
        idx_rows.append([
            g.type_id,
            _ctype_short(g.conn_type),
            g.beam_section,
            _sup_fa(g.support_kind),
            str(g.end_count),
            f"{g.max_ru_kN:.1f}",
            dr.primary_spec,
            dr.bolt_spec,
            f"{dr.max_dcr:.3f}",
            "OK" if dr.all_checks_ok else "CHECK",
        ])
    b.make_table(
        ["شناسه", "خانواده اتصال", "مقطع تیر", "تکیه‌گاه", "تعداد", "Ru (kN)", "قطعه اصلی", "مشخصات پیچ", "Max DCR", "وضعیت"],
        idx_rows,
        status_col=9,
    )

    b.add_h(f"{chapter_num}-۲. خلاصه برآورد تعداد کل پیچ‌های پرمقاومت اتصالات مفصلی", level=2, size=12.5)
    bolt_totals: Dict[str, int] = {}
    for g in bolted_summary.types:
        dr = g.design_result
        if dr is None:
            continue
        for bi in (dr.bom_items or []):
            nm = str(bi.get("item", ""))
            if "پیچ" in nm:
                bolt_totals[nm] = bolt_totals.get(nm, 0) + int(bi.get("qty", 0)) * g.end_count
    if bolt_totals:
        bom_rows = [[k, f"{v:,d} عدد"] for k, v in sorted(bolt_totals.items(), key=lambda kv: -kv[1])]
        bom_rows.append(["جمع کل پیچ‌های اتصالات مفصلی", f"{sum(bolt_totals.values()):,d} عدد"])
        b.make_table(["شرح و رده پیچ پرمقاومت", "تعداد کل در ساختمان"], bom_rows)

    detailed = _pick_representative_bolted_types(bolted_summary.types, max_detailed=max_detailed_types)
    b.add_h(
        f"{chapter_num}-۳. محاسبات تشریحی گام‌به‌گام تیپ‌های شاخص اتصال مفصلی پیچی ({len(detailed)} تیپ از {bolted_summary.total_types} تیپ)",
        level=2, size=12.5,
    )
    with tempfile.TemporaryDirectory() as tmpdir:
        for grp in detailed:
            dr = grp.design_result
            if dr is None:
                continue
            b.doc.add_page_break()
            b.add_h(f"تیپ {grp.type_id} — {grp.conn_title_fa} | مقطع {grp.beam_section}", level=2, size=12.5)
            b.add_p(
                f"تعداد تکرار: {grp.end_count} انتها  |  تکیه‌گاه: {_sup_fa(grp.support_kind)} ({dr.demand.support_section})  |  "
                f"برش طرح LRFD: {grp.min_ru_kN:.1f} تا {grp.max_ru_kN:.1f} kN  |  پیچ: {dr.bolt_spec}  |  جوش: {dr.weld_spec}"
            )
            if embed_schematics:
                png_p = _draw_bolted_schematic_png(grp, Path(tmpdir) / f"{grp.type_id}.png")
                if png_p and png_p.exists():
                    p_img = b.doc.add_paragraph()
                    p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
                    p_img.add_run().add_picture(str(png_p), width=Inches(5.8))

            _add_bolted_mathcad_omml(b, grp)

            b.add_step_banner("جمع‌بندی تمام کنترل‌های آیین‌نامه‌ای LRFD این تیپ", f"Max D/C = {dr.max_dcr:.3f}")
            chk_rows = [
                [ck.name, ck.clause, f"{ck.demand:.2f}", f"{ck.capacity:.2f} {ck.unit}", f"{ck.dcr:.3f}", "OK" if ck.is_ok else "NG"]
                for ck in dr.checks
            ]
            b.make_table(["عنوان کنترل", "بند آیین‌نامه", "نیاز", "ظرفیت", "D/C", "وضعیت"], chk_rows, status_col=5)
            for w in (dr.warnings or []) + (dr.seismic_notes or []):
                b.add_p(f"• {w}", size=9.2, color=b.SLATE)

    b.add_h(f"{chapter_num}-۴. الزامات اجرایی و ضوابط لرزه‌ای اتصالات مفصلی پیچی (مبحث دهم — ۱۴۰۱)", level=2, size=12.5)
    for nt in [
        "بند ۱۰-۳-۲-۱۱-۲ مبحث دهم: کلیه پیچ‌های پرمقاومت در سیستم‌های باربر لرزه‌ای باید از نوع پیش‌تنیده (PT) یا لغزش بحرانی (SC) با شرایط سطحی حداقل کلاس A (μ ≥ 0.30، عاری از رنگ، روغن و پوسته نورد) اجرا و با آچار ترک‌متر کالیبره تا نیروی پیش‌تنیدگی Tb سفت شوند.",
        "بند ۱۰-۳-۲-۱۱-۱-ب مبحث دهم: مشارکت هم‌زمان پیچ و جوش در تحمل یک مؤلفه نیروی مشترک در یک سمت اتصال مجاز نیست.",
        "ضوابط اجرایی ورق انتهایی و نشیمن (AISC Part 10 / مبحث ۱۰): در اتصالات ورق انتهایی برشی، استفاده از ورق‌های پرکننده انگشتی تا ضخامت کل 6mm بدون کاهش مقاومت مجاز است. در اتصالات نشیمنی پیچی، سوراخ ساق قائم نبشی فوقانی باید حتماً به‌صورت لوبیایی قائم (Vertical Slot) اجرا شود.",
        "بند M2.2 آیین‌نامه AISC 360: در تیرهای فرعی با برش بال فوقانی (Cope)، گوشه داخلی برش باید با شعاع انحنای حداقل R ≥ 15 mm (پیش‌مته‌کاری و سنگ‌زنی) اجرا گردد.",
    ]:
        b.add_p(f"• {nt}", size=9.5)


def export_simple_bolted_word_docx(
    bolted_summary: Any,
    output_path: str | Path,
    project_name: str = "SteelConnPro_Project",
    max_detailed_types: int = 25,
    embed_schematics: bool = True,
) -> Path:
    """تولید دفترچه محاسبات مستقل و تشریحی اتصالات ساده (مفصلی) پیچی (.docx با معادلات بومی OMML و شماتیک ۲بعدی)."""
    log = get_logger("SimpleBoltedWord")
    out_path = Path(output_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    with debug_step(f"تولید دفترچه محاسبات Word اتصالات مفصلی پیچی: {out_path.name}", "SimpleBoltedWord"):
        doc = Document()
        b = _CalcDocBuilder(doc)
        b.add_h(f"دفترچه محاسبات تشریحی اتصالات ساده (مفصلی) پیچی — پروژه {project_name}", level=0, size=16.5)
        b.add_p(
            f"تاریخ تولید: {datetime.now().strftime('%Y-%m-%d  %H:%M')}  |  نرم‌افزار: SteelConnPro v2.0  |  روش طراحی: LRFD (مبحث دهم مقررات ملی ساختمان و AISC 360)",
            size=9.5, color=b.SLATE,
        )
        add_simple_bolted_chapter(
            b, bolted_summary, chapter_num=1,
            max_detailed_types=max_detailed_types,
            embed_schematics=embed_schematics,
            start_on_new_page=False,
        )
        doc.save(out_path)
        log.info(f"✔ دفترچه محاسبات Word اتصالات مفصلی پیچی ذخیره شد: {out_path}")
    return out_path
