# -*- coding: utf-8 -*-
"""
reports/simple_word.py
دفترچه محاسبات تشریحی اتصالات ساده (مفصلی) جوشی به سبک MathCAD با معادلات بومی Word (OMML — Cambria Math)
و نمودارهای مهندسی ۲بعدی (Matplotlib 180 DPI) — منطبق با مبحث دهم مقررات ملی ساختمان (۱۴۰۱) و آیین‌نامه AISC 360.

قابلیت اجرا به‌صورت:
  ۱. فصل مستقل (فصل ۸) در دفترچه محاسبات جامع پروژه (`add_simple_connections_chapter`)
  ۲. دفترچه محاسبات اختصاصی اتصالات مفصلی جوشی از منوی ۳ (`export_simple_word_docx`)
"""

from __future__ import annotations

import math
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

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
        "COL_FLANGE": "بال ستون H",
        "COL_WEB": "جان ستون H",
        "COL_BOX": "ستون قوطی/باکس یا پلیت دیوار",
        "BEAM_WEB": "جان تیر اصلی",
    }.get(kind, kind or "-")


def _ctype_fa(ct: str) -> str:
    return {
        "SIMPLE_2L": "نبشی دوبل در جان (2L)",
        "SIMPLE_1L": "نبشی تک در جان (1L)",
        "SIMPLE_TEE": "سپری در جان (½IPE / ورقی)",
        "SIMPLE_SKEW_TEE": "سپری مورب ساخته‌شده از ورق",
        "SIMPLE_SEAT": "نبشی نشیمن تقویت‌نشده",
        "SIMPLE_STIFF_SEAT": "نشیمن تقویت‌شده ذوزنقه‌ای",
    }.get(ct, ct)


# ==============================================================================
# ۱. موتور رسم شماتیک ۲بعدی مهندسی برای درج در دفترچه Word (Matplotlib 180 DPI)
# ==============================================================================
def _draw_simple_schematic_png(grp: Any, out_path: Path) -> Optional[Path]:
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        import matplotlib.patches as patches
    except Exception:
        return None

    dr = grp.design_result
    if dr is None:
        return None
    g = dr.geometry or {}
    ct = grp.conn_type
    is_coped = bool(grp.is_coped_top)

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(8.2, 3.3), dpi=180)
    fig.patch.set_facecolor("#FFFFFF")
    for ax in (ax1, ax2):
        ax.set_facecolor("#F8FAFC")
        ax.set_aspect("equal")
        ax.axis("off")

    c_sup = "#64748B"
    c_beam = "#1D4ED8"
    c_beam_fill = "#DBEAFE"
    c_conn = "#EA580C"
    c_conn_fill = "#FFEDD5"
    c_weld = "#DC2626"
    c_clip = "#059669"

    if ct in ("SIMPLE_2L", "SIMPLE_1L", "SIMPLE_TEE", "SIMPLE_SKEW_TEE"):
        # --- نمای جانبی (ax1) ---
        ax1.set_xlim(0, 10)
        ax1.set_ylim(0, 6.2)
        ax1.set_title(f"Side View — {grp.type_id} ({grp.beam_section})", fontsize=8.5, fontweight="bold", color="#0F172A")

        if grp.support_kind == "BEAM_WEB":
            ax1.add_patch(patches.Rectangle((0.6, 4.9), 2.1, 0.35, fc="#CBD5E1", ec=c_sup, lw=1.2))
            ax1.add_patch(patches.Rectangle((0.6, 0.6), 2.1, 0.35, fc="#CBD5E1", ec=c_sup, lw=1.2))
            ax1.add_patch(patches.Rectangle((1.5, 0.95), 0.3, 3.95, fc="#94A3B8", ec=c_sup, lw=1.2))
            x_face = 1.8
        else:
            ax1.add_patch(patches.Rectangle((0.6, 0.5), 1.2, 5.1, fc="#CBD5E1", ec=c_sup, lw=1.3))
            x_face = 1.8

        x_gap = x_face + 0.45
        y_top, y_bot = 5.15, 1.35
        cope_d = 0.85 if is_coped else 0.0
        cope_l = 1.65 if is_coped else 0.0

        if is_coped:
            # برش بال فوقانی با گوشه قوسی R >= 10-15mm (AISC M2.2)
            r_c = 0.22
            pts = [
                (x_gap, y_top - cope_d),
                (x_gap + cope_l - r_c, y_top - cope_d),
                (x_gap + cope_l - r_c * 0.3, y_top - cope_d + r_c * 0.3),
                (x_gap + cope_l, y_top - cope_d + r_c),
                (x_gap + cope_l, y_top),
                (9.3, y_top),
                (9.3, y_bot),
                (x_gap, y_bot),
            ]
            ax1.add_patch(patches.Polygon(pts, closed=True, fc=c_beam_fill, ec=c_beam, lw=1.4))
            ax1.add_patch(patches.Rectangle((x_gap + cope_l, y_top - 0.28), 9.3 - (x_gap + cope_l), 0.28, fc="#93C5FD", ec=c_beam, lw=0.9))
            ax1.add_patch(patches.Rectangle((x_gap, y_bot), 9.3 - x_gap, 0.28, fc="#93C5FD", ec=c_beam, lw=0.9))
            ax1.text(x_gap + cope_l * 0.5, y_top - cope_d + 0.45, f"Cope R≥15mm\n{g.get('cope_depth_mm',35):.0f}×{g.get('cope_length_mm',80):.0f}", fontsize=6.5, ha="center", color="#B45309", fontweight="bold")
        else:
            ax1.add_patch(patches.Rectangle((x_gap, y_bot), 9.3 - x_gap, y_top - y_bot, fc=c_beam_fill, ec=c_beam, lw=1.4))
            ax1.add_patch(patches.Rectangle((x_gap, y_top - 0.28), 9.3 - x_gap, 0.28, fc="#93C5FD", ec=c_beam, lw=0.9))
            ax1.add_patch(patches.Rectangle((x_gap, y_bot), 9.3 - x_gap, 0.28, fc="#93C5FD", ec=c_beam, lw=0.9))

        y_a0 = y_bot + 0.55
        y_a1 = y_top - cope_d - 0.40
        w_a = 1.95
        ax1.add_patch(patches.Rectangle((x_face, y_a0), w_a, y_a1 - y_a0, fc=c_conn_fill, ec=c_conn, lw=1.5))
        # جوش Cشکل A
        ax1.plot([x_gap, x_face + w_a, x_face + w_a, x_gap], [y_a1, y_a1, y_a0, y_a0], color=c_weld, lw=2.6)
        ax1.plot([x_face + 0.05, x_face + 0.05], [y_a0, y_a1], color=c_weld, lw=2.2, ls="--")
        ax1.text(x_face + w_a + 0.25, 0.5 * (y_a0 + y_a1), f"L={g.get('L_mm',140):.0f}mm\nWeld A: aw={g.get('awA_mm',5):.0f}mm", fontsize=7.0, va="center", color="#991B1B", fontweight="bold")
        ax1.text(x_face + 0.2, y_top + 0.35, f"gap x={g.get('gap_mm',15):.0f}mm", fontsize=6.8, color="#334155")
        ax1.text(5.0, 0.25, f"{dr.primary_spec}  |  Ru={grp.max_ru_kN:.1f} kN  |  {dr.electrode}", fontsize=7.2, ha="center", fontweight="bold", color="#0F172A")

        # --- نمای دوم (ax2): پلان مورب برای SKEW، یا مقطع 1-1 برای عمود ---
        ax2.set_xlim(0, 10)
        ax2.set_ylim(0, 6.2)
        if ct == "SIMPLE_SKEW_TEE":
            ang = float(g.get("skew_angle_deg", 30.0))
            rad = math.radians(min(65.0, ang))
            ax2.set_title(f"Plan View — Skew θ = {ang:.1f}°", fontsize=8.5, fontweight="bold", color="#0F172A")
            ax2.add_patch(patches.Rectangle((1.2, 0.6), 0.55, 5.0, fc="#CBD5E1", ec=c_sup, lw=1.3))
            ax2.add_patch(patches.Rectangle((1.75, 1.9), 0.28, 2.4, fc=c_conn_fill, ec=c_conn, lw=1.4))
            cx, cy = 2.03, 3.1
            lx, ly = math.cos(rad) * 5.8, math.sin(rad) * 5.8
            nx, ny = -math.sin(rad) * 0.45, math.cos(rad) * 0.45
            x0b, y0b = cx + math.cos(rad) * 0.65, cy + math.sin(rad) * 0.65
            bpts = [(x0b + nx, y0b + ny), (x0b + lx + nx, y0b + ly + ny), (x0b + lx - nx, y0b + ly - ny), (x0b - nx, y0b - ny)]
            ax2.add_patch(patches.Polygon(bpts, closed=True, fc=c_beam_fill, ec=c_beam, lw=1.3))
            sx, sy = math.cos(rad) * 3.1, math.sin(rad) * 3.1
            ax2.plot([cx, cx + sx], [cy, cy + sy], color=c_conn, lw=4.0)
            ax2.plot([cx, cx + sx], [cy, cy + sy], color=c_weld, lw=1.6, ls="--")
            ax2.text(5.2, 0.35, f"Weld B: aw={g.get('awB_mm',6):.0f} (+Ret {g.get('return_c_mm',12):.0f}) | S-F: 2×{g.get('aw_stem_flange_mm',6):.0f}mm", fontsize=6.8, ha="center", color="#991B1B", fontweight="bold")
        else:
            ax2.set_title("Section 1-1 (Support Face)", fontsize=8.5, fontweight="bold", color="#0F172A")
            ax2.add_patch(patches.Rectangle((1.4, 0.7), 7.2, 4.8, fc="#E2E8F0", ec="#94A3B8", lw=1.0, ls="--"))
            xc = 5.0
            ax2.add_patch(patches.Rectangle((xc - 1.5, y_top - 0.28), 3.0, 0.28, fc="#93C5FD", ec=c_beam, lw=1.1))
            ax2.add_patch(patches.Rectangle((xc - 1.5, y_bot), 3.0, 0.28, fc="#93C5FD", ec=c_beam, lw=1.1))
            ax2.add_patch(patches.Rectangle((xc - 0.16, y_bot + 0.28), 0.32, (y_top - y_bot) - 0.56, fc="#93C5FD", ec=c_beam, lw=1.1))
            if ct == "SIMPLE_2L":
                ax2.add_patch(patches.Rectangle((xc - 1.65, y_a0), 1.48, y_a1 - y_a0, fc=c_conn_fill, ec=c_conn, lw=1.4))
                ax2.add_patch(patches.Rectangle((xc + 0.17, y_a0), 1.48, y_a1 - y_a0, fc=c_conn_fill, ec=c_conn, lw=1.4))
                ax2.plot([xc - 1.65, xc - 1.65, xc - 0.95], [y_a0, y_a1, y_a1], color=c_weld, lw=2.6)
                ax2.plot([xc + 1.65, xc + 1.65, xc + 0.95], [y_a0, y_a1, y_a1], color=c_weld, lw=2.6)
            elif ct == "SIMPLE_1L":
                ax2.add_patch(patches.Rectangle((xc - 1.80, y_a0), 1.63, y_a1 - y_a0, fc=c_conn_fill, ec=c_conn, lw=1.4))
                ax2.plot([xc - 1.0, xc - 1.80, xc - 1.80, xc - 0.18], [y_a1, y_a1, y_a0, y_a0], color=c_weld, lw=2.6)
            else:
                ax2.add_patch(patches.Rectangle((xc - 1.55, y_a0), 3.10, y_a1 - y_a0, fc=c_conn_fill, ec=c_conn, lw=1.4))
                ax2.plot([xc - 1.55, xc - 1.55, xc - 0.95], [y_a0, y_a1, y_a1], color=c_weld, lw=2.6)
                ax2.plot([xc + 1.55, xc + 1.55, xc + 0.95], [y_a0, y_a1, y_a1], color=c_weld, lw=2.6)
            ret_v = g.get("return_c_mm", g.get("return_b_mm", 10))
            ax2.text(5.0, 0.25, f"Weld B: aw={g.get('awB_mm',6):.0f}mm  |  Top Return={ret_v:.0f}mm", fontsize=7.2, ha="center", color="#991B1B", fontweight="bold")
    else:
        # --- SIMPLE_SEAT & SIMPLE_STIFF_SEAT ---
        is_stiff = (ct == "SIMPLE_STIFF_SEAT")
        n_s = int(g.get("n_stiffeners", 1))
        ax1.set_xlim(0, 10)
        ax1.set_ylim(0, 6.2)
        ax1.set_title(f"Side View — {grp.type_id} ({grp.beam_section})", fontsize=8.5, fontweight="bold", color="#0F172A")
        ax1.add_patch(patches.Rectangle((0.6, 0.4), 1.25, 5.4, fc="#CBD5E1", ec=c_sup, lw=1.3))
        x_face, x_gap = 1.85, 2.25
        y_top, y_bot = 4.8, 2.6
        ax1.add_patch(patches.Rectangle((x_gap, y_bot), 7.1, y_top - y_bot, fc=c_beam_fill, ec=c_beam, lw=1.4))
        ax1.add_patch(patches.Rectangle((x_gap, y_top - 0.25), 7.1, 0.25, fc="#93C5FD", ec=c_beam, lw=0.9))
        ax1.add_patch(patches.Rectangle((x_gap, y_bot), 7.1, 0.25, fc="#93C5FD", ec=c_beam, lw=0.9))

        # نبشی مهار فوقانی (Weld Toe Only)
        ax1.plot([x_face, x_face, x_face + 0.95], [y_top + 0.75, y_top + 0.04, y_top + 0.04], color=c_clip, lw=3.0)
        ax1.scatter([x_face + 0.06, x_face + 0.95], [y_top + 0.75, y_top + 0.08], color=c_weld, s=26, zorder=5)
        ax1.text(x_face + 1.15, y_top + 0.55, f"Top {g.get('top_angle','L60x6')} (Weld Toe Only)", fontsize=6.6, color="#047857", fontweight="bold")

        if is_stiff:
            bs_obj = g.get("beam_bearing_stiffeners")
            if bs_obj and bs_obj.get("needed"):
                ax1.add_patch(patches.Rectangle((x_gap + 0.55, y_bot + 0.25), 0.22, y_top - y_bot - 0.50, fc="#FDE047", ec="#CA8A04", lw=1.0))
                if bs_obj.get("n_pairs", 1) >= 2:
                    ax1.add_patch(patches.Rectangle((x_gap + 1.45, y_bot + 0.25), 0.22, y_top - y_bot - 0.50, fc="#FDE047", ec="#CA8A04", lw=1.0))
            ax1.add_patch(patches.Rectangle((x_face, y_bot - 0.26), 2.8, 0.26, fc=c_conn_fill, ec=c_conn, lw=1.4))
            ax1.add_patch(patches.Polygon([(x_face, y_bot - 0.26), (x_face + 2.65, y_bot - 0.26), (x_face + 2.65, y_bot - 0.95), (x_face + 1.05, y_bot - 1.95), (x_face, y_bot - 1.95)], closed=True, fc="#FDBA74", ec=c_conn, lw=1.4))
            ax1.plot([x_face + 0.04, x_face + 0.04], [y_bot - 0.26, y_bot - 1.95], color=c_weld, lw=2.8)
            ax1.plot([x_face, x_face + 2.65], [y_bot - 0.28, y_bot - 0.28], color=c_weld, lw=2.0)
            ax1.text(5.2, 0.25, f"bs={g.get('bs_mm',200):.0f} | hs={g.get('hs_mm',300):.0f} | {n_s}×Stiff t={g.get('ts_mm',15):.0f}mm | aw={g.get('aw_col_mm',8):.0f}mm", fontsize=6.8, ha="center", fontweight="bold")
        else:
            ax1.add_patch(patches.Polygon([(x_face, y_bot), (x_face + 2.1, y_bot), (x_face + 2.1, y_bot - 0.28), (x_face + 0.28, y_bot - 0.28), (x_face + 0.28, y_bot - 1.75), (x_face, y_bot - 1.75)], closed=True, fc=c_conn_fill, ec=c_conn, lw=1.4))
            ax1.plot([x_face + 0.04, x_face + 0.04], [y_bot, y_bot - 1.75], color=c_weld, lw=2.8)
            ax1.text(5.2, 0.25, f"Seat {g.get('seat_angle','L120x10')} (L={g.get('L_seat_mm',200):.0f}mm) | N={g.get('N_mm',30):.1f}mm | aw={g.get('aw_col_mm',8):.0f}mm", fontsize=6.8, ha="center", fontweight="bold")

        # --- مقطع 1-1 (ax2) ---
        ax2.set_xlim(0, 10)
        ax2.set_ylim(0, 6.2)
        ax2.set_title("Section 1-1 (Front View)", fontsize=8.5, fontweight="bold", color="#0F172A")
        xc = 5.0
        ax2.add_patch(patches.Rectangle((1.5, 0.5), 7.0, 5.2, fc="#E2E8F0", ec="#94A3B8", lw=1.0, ls="--"))
        ax2.add_patch(patches.Rectangle((xc - 1.4, y_top - 0.25), 2.8, 0.25, fc="#93C5FD", ec=c_beam, lw=1.0))
        ax2.add_patch(patches.Rectangle((xc - 1.4, y_bot), 2.8, 0.25, fc="#93C5FD", ec=c_beam, lw=1.0))
        ax2.add_patch(patches.Rectangle((xc - 0.15, y_bot + 0.25), 0.30, y_top - y_bot - 0.50, fc="#93C5FD", ec=c_beam, lw=1.0))
        ax2.add_patch(patches.Rectangle((xc - 0.7, y_top), 1.4, 0.65, fc="#A7F3D0", ec=c_clip, lw=1.2))
        if is_stiff:
            ax2.add_patch(patches.Rectangle((xc - 2.3, y_bot - 0.26), 4.6, 0.26, fc=c_conn_fill, ec=c_conn, lw=1.4))
            if n_s == 2:
                ax2.add_patch(patches.Rectangle((xc - 1.2, y_bot - 1.95), 0.35, 1.69, fc="#FDBA74", ec=c_conn, lw=1.3))
                ax2.add_patch(patches.Rectangle((xc + 0.85, y_bot - 1.95), 0.35, 1.69, fc="#FDBA74", ec=c_conn, lw=1.3))
                ax2.plot([xc - 2.0, xc + 2.0], [y_bot - 0.28, y_bot - 0.28], color=c_weld, lw=2.3)
                for xw in (xc - 1.22, xc - 0.83, xc + 0.83, xc + 1.22):
                    ax2.plot([xw, xw], [y_bot - 0.28, y_bot - 1.95], color=c_weld, lw=1.8)
            else:
                ax2.add_patch(patches.Rectangle((xc - 0.20, y_bot - 1.95), 0.40, 1.69, fc="#FDBA74", ec=c_conn, lw=1.3))
                ax2.plot([xc - 1.6, xc + 1.6], [y_bot - 0.28, y_bot - 0.28], color=c_weld, lw=2.4)
                ax2.plot([xc - 0.22, xc - 0.22], [y_bot - 0.28, y_bot - 1.95], color=c_weld, lw=2.2)
                ax2.plot([xc + 0.22, xc + 0.22], [y_bot - 0.28, y_bot - 1.95], color=c_weld, lw=2.2)
            ax2.text(5.0, 0.22, f"w={g.get('w_seat_mm',240):.0f}mm | tp={g.get('tp_mm',15):.0f}mm | {n_s}×Stiff", fontsize=7.0, ha="center", color="#991B1B", fontweight="bold")
        else:
            ax2.add_patch(patches.Rectangle((xc - 2.1, y_bot - 1.75), 4.2, 1.75, fc=c_conn_fill, ec=c_conn, lw=1.4))
            ax2.plot([xc - 2.1, xc - 2.1, xc - 1.3], [y_bot - 1.75, y_bot, y_bot], color=c_weld, lw=2.6)
            ax2.plot([xc + 2.1, xc + 2.1, xc + 1.3], [y_bot - 1.75, y_bot, y_bot], color=c_weld, lw=2.6)
            ax2.text(5.0, 0.22, f"L_seat={g.get('L_seat_mm',200):.0f}mm | Top Return={g.get('return_c_mm',16):.0f}mm", fontsize=7.0, ha="center", color="#991B1B", fontweight="bold")

    fig.tight_layout(pad=0.6)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=180, bbox_inches="tight")
    plt.close(fig)
    return out_path


# ==============================================================================
# ۲. بلوک‌های معادلات MathCAD (OMML) گام‌به‌گام برای هر ۶ تیپ اتصال ساده جوشی
# ==============================================================================
def _add_type_mathcad_omml(b: _CalcDocBuilder, grp: Any) -> None:
    dr = grp.design_result
    if dr is None:
        return
    d = dr.demand
    g = dr.geometry or {}
    c = dr.calcs or {}
    ct = grp.conn_type
    ru = d.ru_kN
    fue = dr.fue_mpa
    fy = dr.fy_conn_mpa
    fu = dr.fu_conn_mpa

    if ct == "SIMPLE_2L":
        wA = c.get("weld_A", {})
        wB = c.get("weld_B", {})
        L = g.get("L_mm", 140.0)
        t_a = g.get("t_mm", 8.0)
        a_leg = g.get("leg_mm", 80.0)
        b_hor = g.get("b_hor_mm", 65.0)
        awA = g.get("awA_mm", 5.0)
        awB = g.get("awB_mm", 6.0)
        c_ret = g.get("return_c_mm", 12.0)

        b.add_step_banner("گام ۱: کنترل برش قائم نبشی‌های دوبل و طراحی جوش A (متصل به جان تیر)", "بندهای 10-2-9-2 و 10-2-9-4 / AISC J2")
        steps1 = [
            (
                "برش قائم هر نبشی",
                _mv("V", "u,1") + _mr(" = ") + _mfrac(_mv("R", "u"), _mr("2")) + _mr(f" = {0.5*ru:.2f} kN ≤ φ·0.6·")
                + _mv("F", "y") + _mr("·L·t = ") + _mr(f"{0.6*fy*L*t_a/1000:.2f} kN"),
                f"D/C = {(0.5*ru)/max(1e-6, 0.6*fy*L*t_a/1000):.3f}",
                (0.5 * ru) <= (0.6 * fy * L * t_a / 1000.0 + 1e-6),
            ),
            (
                "مرکز هندسی جوش Cشکل A",
                _mv("x̄") + _mr(" = ") + _mfrac(_mv("b", "hor", "2"), _mr("L + 2") + _mv("b", "hor"))
                + _mr(f" = {b_hor:.0f}² / ({L:.0f} + 2×{b_hor:.0f}) = {wA.get('x_bar_mm', 0):.2f} mm  |  ")
                + _mv("e", "1") + _mr(f" = a − x̄ = {wA.get('e1_mm', 0):.2f} mm"),
                f"Aw={wA.get('Aw_mm',0):.0f} mm",
                None,
            ),
            (
                "تنش برآیند جوش A",
                _mv("f", "ruA") + _mr(" = ")
                + _msqrt(_mv("f", "Tx", "2") + _mr(" + ") + _mparen(_mv("f", "vy") + _mr(" + ") + _mv("f", "Ty")) + _mv("", "", "2"))
                + _mr(f" = √({wA.get('f_Tx',0):.1f}² + ({wA.get('f_vy',0):.1f}+{wA.get('f_Ty',0):.1f})²) = {wA.get('f_ruA',0):.2f} N/mm"),
                f"awA={awA:.0f} mm (req={wA.get('awA_req_mm',0):.2f})",
                wA.get("f_ruA", 0) <= 0.75 * 0.6 * fue * 0.707 * awA + 1e-6,
            ),
        ]
        b.add_mathcad_block(steps1)

        b.add_step_banner("گام ۲: طراحی جوش B (متصل به تکیه‌گاه — روش بلاجت) و کنترل فلز پایه", "بندهای 10-2-9-2 و 10-2-9-4 / AISC Part 10")
        capB = 0.75 * 0.6 * fue * 0.707 * awB
        steps2 = [
            (
                "تنش برآیند جوش B (بلاجت)",
                _mv("f", "ruB") + _mr(" = ") + _mfrac(_mv("R", "u"), _mr("2L"))
                + _msqrt(_mr("1 + ") + _mfrac(_mr("12.96") + _mv("e", "2", "2"), _mv("L", "", "2")))
                + _mr(f" = {wB.get('f_ruB', 0):.2f} N/mm  ≤  φ·0.6·") + _mv("F", "ue") + _mr(f"·0.707·{awB:.0f} = {capB:.2f} N/mm"),
                f"برگشت بالا c={c_ret:.0f}mm",
                wB.get("f_ruB", 0) <= capB + 1e-6,
            ),
            (
                "کنترل فلز پایه جان تیر (دوطرفه)",
                _mr("2") + _mv("f", "ruA") + _mr(f" = {2*wA.get('f_ruA',0):.1f} N/mm  ≤  min(0.6")
                + _mv("F", "y") + _mv("t", "w") + _mr(", 0.45") + _mv("F", "u") + _mv("t", "w")
                + _mr(f") = {min(0.6*d.fy_b_mpa*d.tw_mm, 0.45*d.fu_b_mpa*d.tw_mm):.1f} N/mm"),
                "بند 10-2-9-4",
                2 * wA.get("f_ruA", 0) <= min(0.6 * d.fy_b_mpa * d.tw_mm, 0.45 * d.fu_b_mpa * d.tw_mm) + 1e-6,
            ),
        ]
        bs = c.get("block_shear")
        if bs:
            steps2.append((
                "گسیختگی قالبی (تیر بریده‌شده)",
                _mr("φ") + _mv("R", "n") + _mr(" = 0.75·[min(0.6") + _mv("F", "y") + _mv("A", "gv") + _mr(", 0.6")
                + _mv("F", "u") + _mv("A", "nv") + _mr(") + ") + _mv("U", "bs") + _mv("F", "u") + _mv("A", "nt")
                + _mr(f"] = {bs['phi_Rn_kN']:.2f} kN  ≥  {ru:.2f} kN"),
                f"D/C={ru/max(1e-6, bs['phi_Rn_kN']):.3f}",
                ru <= bs["phi_Rn_kN"] + 1e-6,
            ))
        b.add_mathcad_block(steps2)

    elif ct == "SIMPLE_1L":
        wA = c.get("weld_A", {})
        wB = c.get("weld_B", {})
        awA, awB = g.get("awA_mm", 5.0), g.get("awB_mm", 6.0)
        b_ret = g.get("return_b_mm", 12.0)
        b.add_step_banner("گام ۱: تحلیل جوش A (جان تیر) و جوش B نامتقارن سه‌ضلعی (تکیه‌گاه)", "بندهای 10-2-9-2 و 10-2-9-4 / AISC Part 10")
        steps = [
            (
                "جوش Cشکل A (کل بار Ru)",
                _mv("f", "ruA") + _mr(f" = {wA.get('f_ruA',0):.2f} N/mm (e1={wA.get('e1_mm',0):.1f}mm) ≤ {0.75*0.6*fue*0.707*awA:.2f} N/mm"),
                f"awA={awA:.0f} mm",
                wA.get("f_ruA", 0) <= 0.75 * 0.6 * fue * 0.707 * awA + 1e-6,
            ),
            (
                "جوش B سه‌ضلعی نامتقارن (رئوس واقعی)",
                _mv("f", "ruB") + _mr(f" = {wB.get('f_ruB',0):.2f} N/mm (x̄={wB.get('x_bar_mm',0):.1f}, ȳ={wB.get('y_bar_mm',0):.1f}, eB={wB.get('eB_mm',0):.1f}mm) ≤ {0.75*0.6*fue*0.707*awB:.2f} N/mm"),
                f"awB={awB:.0f} (Ret {b_ret:.0f})",
                wB.get("f_ruB", 0) <= 0.75 * 0.6 * fue * 0.707 * awB + 1e-6,
            ),
        ]
        bs = c.get("block_shear")
        if bs:
            steps.append((
                "گسیختگی قالبی (Block Shear)",
                _mr("φ") + _mv("R", "n") + _mr(f" = {bs['phi_Rn_kN']:.2f} kN ≥ {ru:.2f} kN"),
                f"D/C={ru/max(1e-6, bs['phi_Rn_kN']):.3f}",
                ru <= bs["phi_Rn_kN"] + 1e-6,
            ))
        b.add_mathcad_block(steps)

    elif ct in ("SIMPLE_TEE", "SIMPLE_SKEW_TEE"):
        wA = c.get("weld_A", {})
        wB = c.get("weld_B", {})
        awA, awB = g.get("awA_mm", 5.0), g.get("awB_mm", 6.0)
        awSF = g.get("aw_stem_flange_mm", 0.0)
        L = g.get("L_mm", 140.0)
        ts = g.get("ts_mm", 8.0)
        b.add_step_banner("گام ۱: کنترل شرط انعطاف‌پذیری جوش B (برش خالص) و تحلیل جوش A سپری", "بندهای 10-2-9-2 و 10-2-9-4 / AISC Part 10")
        steps = [
            (
                "برش خالص جوش B (به شرط انعطاف‌پذیری)",
                _mv("f", "uB") + _mr(" = ") + _mfrac(_mv("R", "u"), _mr("2L"))
                + _mr(f" = {wB.get('f_uB',0):.2f} N/mm ≤ {0.75*0.6*fue*0.707*awB:.2f} N/mm  |  ")
                + _mv("a", "wB") + _mr(f"={awB:.0f}mm ≥ 5/8·ts={0.625*ts:.2f}mm"),
                f"برگشت {g.get('return_c_mm', 2*awB):.0f}mm",
                wB.get("f_uB", 0) <= 0.75 * 0.6 * fue * 0.707 * awB + 1e-6,
            ),
            (
                "جوش Cشکل A (برش + پیچش روی جان تیر)",
                _mv("f", "ruA") + _mr(" = ")
                + _msqrt(_mv("f", "Tx", "2") + _mr(" + ") + _mparen(_mv("f", "vy") + _mr(" + ") + _mv("f", "Ty")) + _mv("", "", "2"))
                + _mr(f" = {wA.get('f_ruA',0):.2f} N/mm ≤ {0.75*0.6*fue*0.707*awA:.2f} N/mm"),
                f"awA={awA:.0f} mm",
                wA.get("f_ruA", 0) <= 0.75 * 0.6 * fue * 0.707 * awA + 1e-6,
            ),
        ]
        if awSF > 0:
            steps.append((
                "جوش دوطرفه تمام‌قدرت جان به بال سپری",
                _mr("2·φ·0.6") + _mv("F", "ue") + _mr(f"·0.707·{awSF:.0f} = {2*0.75*0.6*fue*0.707*awSF:.1f} N/mm ≥ 0.6")
                + _mv("F", "y") + _mv("t", "s") + _mr(f" = {0.6*fy*ts:.1f} N/mm"),
                f"2×aw={awSF:.0f} mm",
                2 * 0.75 * 0.6 * fue * 0.707 * awSF >= 0.6 * fy * ts - 1e-3,
            ))
        bs = c.get("block_shear")
        if bs:
            steps.append((
                "گسیختگی قالبی (Block Shear)",
                _mr("φ") + _mv("R", "n") + _mr(f" = {bs['phi_Rn_kN']:.2f} kN ≥ {ru:.2f} kN"),
                f"D/C={ru/max(1e-6, bs['phi_Rn_kN']):.3f}",
                ru <= bs["phi_Rn_kN"] + 1e-6,
            ))
        b.add_mathcad_block(steps)

    elif ct == "SIMPLE_SEAT":
        bn = c.get("bearing_N", {})
        ac = c.get("angle_critical", {})
        wc = c.get("weld_col", {})
        t_a = g.get("t_mm", 10.0)
        h_leg = g.get("leg_mm", 120.0)
        aw_c = g.get("aw_col_mm", 8.0)
        b.add_step_banner("گام ۱: طول تماس نشیمن (N)، ضخامت مقطع بحرانی a-a و جوش به ستون", "بندهای 10-2-9-2 و 10-2-9-10 / AISC Part 10")
        steps = [
            (
                "طول تماس نشیمن (تسلیم و چروکیدگی جان)",
                _mr("N = max(") + _mv("N", "yield") + _mr(", ") + _mv("N", "crip")
                + _mr(f", k) = max({bn.get('N_yield_mm',0):.1f}, {bn.get('N_crippling_mm',0):.1f}, {d.k_mm:.1f}) = {bn.get('N_mm',0):.1f} mm"),
                f"حاکم: {bn.get('governing','')}",
                (bn.get("N_mm", 0) + dr.gap_mm) <= h_leg + 1e-6,
            ),
            (
                "ضخامت ساق افقی در مقطع بحرانی a-a",
                _mv("t", "req,b") + _mr(" = ") + _msqrt(_mfrac(_mr("4") + _mv("R", "u") + _mr("e"), _mr("0.9") + _mv("F", "y") + _mr("L")))
                + _mr(f" = {ac.get('t_req_bend_mm',0):.2f} mm  (e={ac.get('e_mm',0):.2f}mm)  ≤  t={t_a:.0f} mm"),
                f"ef={ac.get('ef_mm',0):.1f} mm",
                ac.get("t_req_bend_mm", 0) <= t_a + 1e-6,
            ),
            (
                "جوش اتصال نبشی نشیمن به ستون (سالمون)",
                _mv("f", "ru") + _mr(" = ") + _mfrac(_mv("R", "u"), _mr("2h"))
                + _msqrt(_mr("1 + ") + _mfrac(_mr("20.25") + _mv("e", "f", "2"), _mv("h", "", "2")))
                + _mr(f" = {wc.get('f_ru',0):.2f} N/mm ≤ {0.75*0.6*fue*0.707*aw_c:.2f} N/mm"),
                f"aw={aw_c:.0f} (+Ret {g.get('return_c_mm', 2*aw_c):.0f}mm)",
                wc.get("f_ru", 0) <= 0.75 * 0.6 * fue * 0.707 * aw_c + 1e-6,
            ),
        ]
        b.add_mathcad_block(steps)

    else:  # SIMPLE_STIFF_SEAT
        bn = c.get("bearing_N", {})
        sp = c.get("stiffener_plate", {})
        wc = c.get("weld_col", {})
        bs_st = c.get("beam_bearing_stiffeners")
        ts = g.get("ts_mm", 15.0)
        aw_c = g.get("aw_col_mm", 8.0)
        b.add_step_banner("گام ۱: کنترل ضخامت ورق سخت‌کننده ذوزنقه‌ای (کمانش موضعی و اتکا) و جوش به ستون", "بندهای 10-2-9-2 و 10-2-9-8 / AISC Part 10")
        steps = [
            (
                "حداقل ضخامت سخت‌کننده (کمانش موضعی و اتکا)",
                _mv("t", "s,req") + _mr(" = max(")
                + _mfrac(_mv("b", "s"), _mr("0.56") + _msqrt(_mfrac(_mr("E"), _mv("F", "y"))))
                + _mr(", ") + _mfrac(_mr("2.8") + _mv("R", "u"), _mr("1.35") + _mv("n", "s") + _mv("b", "s") + _mv("F", "y"))
                + _mr(f") = max({sp.get('ts_buck_mm',0):.2f}, {sp.get('ts_bear_mm',0):.2f}) ≤ {ts:.0f} mm"),
                f"bs={g.get('bs_mm',200):.0f}, ns={g.get('n_stiffeners',1)}",
                max(sp.get("ts_buck_mm", 0), sp.get("ts_bear_mm", 0)) <= ts + 1e-6,
            ),
            (
                "جوش اتصال نشیمن و سخت‌کننده(ها) به ستون",
                _mv("f", "ru") + _mr(" = ") + _msqrt(_mv("f", "vy", "2") + _mr(" + ") + _mv("f", "bz", "2"))
                + _mr(f" = √({wc.get('f_vy',0):.1f}² + {wc.get('f_bz',0):.1f}²) = {wc.get('f_ru',0):.2f} N/mm ≤ {0.75*0.6*fue*0.707*aw_c:.2f} N/mm"),
                f"aw={aw_c:.0f} mm (2-side)",
                wc.get("f_ru", 0) <= 0.75 * 0.6 * fue * 0.707 * aw_c + 1e-6,
            ),
        ]
        if bs_st and bs_st.get("needed"):
            steps.append((
                "سخت‌کننده عرضی اتکایی داخل جان تیر",
                _mr("φ") + _mv("R", "n,brg") + _mr(f" = {bs_st['phi_Rn_bearing_kN']:.1f} kN  |  φ")
                + _mv("R", "n,col") + _mr(f" = {bs_st['phi_Rn_column_kN']:.1f} kN  ≥  {ru:.1f} kN  (KL/r={bs_st['kl_r']:.1f})"),
                f"{bs_st['n_pairs']}×2 PL{bs_st['width_mm']:.0f}×{bs_st['t_mm']:.0f}",
                min(bs_st["phi_Rn_bearing_kN"], bs_st["phi_Rn_column_kN"]) >= ru - 1e-3,
            ))
        b.add_mathcad_block(steps)


# ==============================================================================
# ۳. انتخاب هوشمند تیپ‌های نماینده برای شرح تشریحی (پوشش ۱۰۰٪ خانواده‌ها + پرتکرارترین‌ها)
# ==============================================================================
def _pick_representative_simple_types(types: List[Any], max_detailed: int = 20) -> List[Any]:
    if len(types) <= max_detailed:
        return list(types)
    selected: List[Any] = []
    seen_ids = set()
    # اولویت ۱: حداقل یک نماینده از هر خانواده فعال اتصال (2L, 1L, TEE, SKEW, SEAT, STIFF_SEAT)
    for ct in ("SIMPLE_2L", "SIMPLE_1L", "SIMPLE_TEE", "SIMPLE_SKEW_TEE", "SIMPLE_SEAT", "SIMPLE_STIFF_SEAT"):
        for g in types:
            if g.conn_type == ct and g.type_id not in seen_ids:
                selected.append(g)
                seen_ids.add(g.type_id)
                break
    # اولویت ۲: هر تیپ ردشده (CHECK) برای مستندسازی دقیق
    for g in types:
        if g.type_id not in seen_ids and g.design_result and not g.design_result.all_checks_ok:
            selected.append(g)
            seen_ids.add(g.type_id)
            if len(selected) >= max_detailed:
                return selected
    # اولویت ۳: پرتکرارترین و پربارترین تیپ‌های باقی‌مانده
    for g in types:
        if g.type_id not in seen_ids:
            selected.append(g)
            seen_ids.add(g.type_id)
            if len(selected) >= max_detailed:
                break
    return selected


# ==============================================================================
# ۴. افزودن فصل اتصالات ساده جوشی به دفترچه محاسبات Word جامع یا مستقل
# ==============================================================================
def add_simple_connections_chapter(
    b: _CalcDocBuilder,
    simple_summary: Any,
    chapter_num: int = 8,
    max_detailed_types: int = 20,
    embed_schematics: bool = True,
    start_on_new_page: bool = True,
) -> None:
    if simple_summary is None or not getattr(simple_summary, "types", None):
        return
    if start_on_new_page:
        b.doc.add_page_break()

    b.add_h(f"{chapter_num}. طراحی تشریحی و تیپ‌بندی اتصالات ساده (مفصلی) جوشی — روش LRFD", level=1, size=14.5)
    b.add_p(
        f"کل انتهاهای مفصلی تحلیل‌شده در مدل: {simple_summary.total_pinned_ends:,d} انتها "
        f"(تیر به ستون/دیوار: {simple_summary.total_beam_to_col_ends:,d} | تیر فرعی به تیر اصلی: {simple_summary.total_beam_to_beam_ends:,d} | "
        f"اتصالات مورب: {simple_summary.total_skewed_ends:,d}) — "
        f"تیپ‌بندی در {simple_summary.total_types} تیپ اجرایی ({simple_summary.reduction_pct:.1f}% کاهش تنوع | "
        f"قبول: {simple_summary.passed_types} | نیازمند بررسی: {simple_summary.failed_types}).",
        bold=True,
    )
    b.add_p(
        "مراجع آیین‌نامه‌ای: مبحث دهم مقررات ملی ساختمان ایران (ویرایش ۱۴۰۱ — بندهای ۱۰-۲-۹-۲، ۱۰-۲-۹-۴، ۱۰-۲-۹-۸، ۱۰-۲-۹-۱۰ و فصل ۱۰-۳)، "
        "مبحث ششم مقررات ملی ساختمان (ترکیبات بار ثقلی LRFD) و آیین‌نامه AISC 360 (فصل J و بخش ۱۰ راهنمای اتصالات ساده جوشی).",
        size=9.5, color=b.SLATE,
    )

    # جدول فهرست جامع کل تیپ‌های مفصلی
    b.add_h(f"{chapter_num}-۱. جدول جامع فهرست تیپ‌های اتصال مفصلی جوشی کل ساختمان", level=2, size=12.5)
    idx_rows = []
    for g in simple_summary.types:
        dr = g.design_result
        if dr is None:
            continue
        flags = []
        if g.is_coped_top:
            flags.append("Coped")
        if g.skew_bucket_deg > 0:
            flags.append(f"{g.skew_bucket_deg}°")
        f_txt = f" ({', '.join(flags)})" if flags else ""
        idx_rows.append([
            g.type_id,
            _ctype_fa(g.conn_type) + f_txt,
            g.beam_section,
            _sup_fa(g.support_kind),
            str(g.end_count),
            f"{g.max_ru_kN:.1f}",
            dr.primary_spec,
            dr.weld_spec,
            f"{dr.max_dcr:.3f}",
            "OK" if dr.all_checks_ok else "CHECK",
        ])
    b.make_table(
        ["شناسه", "نوع اتصال", "مقطع تیر", "تکیه‌گاه", "تعداد", "Ru (kN)", "مشخصات قطعه اصلی", "مشخصات جوش", "Max DCR", "وضعیت"],
        idx_rows,
        status_col=9,
    )

    # شرح محاسبات تشریحی تیپ‌های نماینده
    detailed = _pick_representative_simple_types(simple_summary.types, max_detailed=max_detailed_types)
    b.add_h(
        f"{chapter_num}-۲. محاسبات تشریحی گام‌به‌گام تیپ‌های شاخص اتصال مفصلی ({len(detailed)} تیپ از {simple_summary.total_types} تیپ)",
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
                f"بازه برش طرح LRFD: {grp.min_ru_kN:.1f} تا {grp.max_ru_kN:.1f} kN  |  الکترود: {dr.electrode}  |  فولاد اتصال: {dr.steel_grade}  |  بادخور: {dr.gap_mm:.0f} mm"
            )
            combos = getattr(grp, "member_combos", None) or []
            if combos:
                c_preview = " ، ".join(f"{c['beam_section']}←{c['support_section']}({c['count']})" for c in combos[:6])
                b.add_p(f"ترکیب‌های واقعی مشمول این تیپ: {c_preview}" + (" ..." if len(combos) > 6 else ""), size=9.2, color=b.SLATE)

            if embed_schematics:
                png_p = _draw_simple_schematic_png(grp, Path(tmpdir) / f"{grp.type_id}.png")
                if png_p and png_p.exists():
                    p_img = b.doc.add_paragraph()
                    p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
                    p_img.add_run().add_picture(str(png_p), width=Inches(5.8))

            _add_type_mathcad_omml(b, grp)

            b.add_step_banner("جمع‌بندی تمام کنترل‌های آیین‌نامه‌ای این تیپ", f"Max D/C = {dr.max_dcr:.3f}")
            chk_rows = [
                [ck.name, ck.clause, f"{ck.demand:.2f}", f"{ck.capacity:.2f} {ck.unit}", f"{ck.dcr:.3f}", "OK" if ck.is_ok else "NG"]
                for ck in dr.checks
            ]
            b.make_table(["عنوان کنترل", "بند آیین‌نامه", "نیاز", "ظرفیت", "D/C", "وضعیت"], chk_rows, status_col=5)
            for w in (dr.warnings or []) + (dr.seismic_notes or []):
                b.add_p(f"• {w}", size=9.2, color=b.SLATE)

    # چک‌لیست اجرایی و لرزه‌ای اتصالات مفصلی جوشی (مبحث دهم و AISC M2.2)
    b.add_h(f"{chapter_num}-۳. الزامات اجرایی و ضوابط ساخت کارگاهی اتصالات مفصلی جوشی", level=2, size=12.5)
    exec_notes = [
        "گوشه داخلی برش بال تیر فرعی (Cope Re-entrant Corner — بند M2.2 آیین‌نامه AISC 360 و فصل ۱۰-۴ مبحث دهم): ایجاد گوشه تیز ۹۰ درجه در برش حرارتی بال و جان تیر اکیداً ممنوع است؛ شعاع انحنای گوشه داخلی باید حداقل R ≥ 10 mm (توصیه کارگاهی R = 15 mm یا پیش‌مته‌کاری سوراخ به قطر 25 mm و برش مماس بر آن) همراه با سنگ‌زنی یکنواخت اجرا شود.",
        "حفظ انعطاف‌پذیری مفصلی (بند ۱۰-۲-۹-۱-۲ مبحث دهم): در اتصالات نبشی دوبل و سپری جان، جوش قائم سمت تکیه‌گاه (جوش B) باید در بالا به اندازه 2aw (حداکثر min(4aw, b/2)) برگشت داده شود و لبه پایین بدون جوش بماند. در نبشی تک جان، جوش کامل لبه پایین مطابق دیتیل مجاز است.",
        "اتصالات نشیمنی (نبشی نشیمن و نشیمن تقویت‌شده): نبشی فوقانی مهار جانبی صرفاً غیرمحاسباتی بوده و باید فقط در دو پنجه بیرونی جوش شود (Weld Toe Only)؛ همچنین جوش تثبیت بال تحتانی تیر روی نشیمن با حداقل بعد جوش و طول محدود اجرا گردد تا از ایجاد گیرداری ناخواسته جلوگیری شود.",
        "الزامات لرزه‌ای (جداول ۱۰-۳-۲-۲ و بند ۱۰-۳-۴-۲-۶-۲ مبحث دهم): در گره‌های واقع در سیستم باربر جانبی لرزه‌ای (از جمله دهانه‌های مهاربندی‌شده SCBF/EBF)، مصرف الکترود رده E70 یا E80، تأمین قابلیت دوران حداقل 0.025 رادیان و عدم مشارکت هم‌زمان پیچ و جوش در یک سمت اتصال الزامی است.",
    ]
    for nt in exec_notes:
        b.add_p(f"• {nt}", size=9.6)


def export_simple_word_docx(
    simple_summary: Any,
    output_path: str | Path,
    project_name: str = "SteelConnPro_Project",
    max_detailed_types: int = 25,
    embed_schematics: bool = True,
) -> Path:
    """تولید دفترچه محاسبات مستقل و تشریحی اتصالات ساده (مفصلی) جوشی (.docx با معادلات بومی OMML و شماتیک ۲بعدی)."""
    log = get_logger("SimpleWord")
    out_path = Path(output_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    with debug_step(f"تولید دفترچه محاسبات Word اتصالات مفصلی: {out_path.name}", "SimpleWord"):
        doc = Document()
        b = _CalcDocBuilder(doc)
        b.add_h(f"دفترچه محاسبات تشریحی اتصالات ساده (مفصلی) جوشی — پروژه {project_name}", level=0, size=16.5)
        b.add_p(
            f"تاریخ تولید: {datetime.now().strftime('%Y-%m-%d  %H:%M')}  |  نرم‌افزار: SteelConnPro v2.0  |  روش طراحی: LRFD",
            size=9.6, color=b.SLATE,
        )
        add_simple_connections_chapter(
            b, simple_summary, chapter_num=1,
            max_detailed_types=max_detailed_types,
            embed_schematics=embed_schematics,
            start_on_new_page=False,
        )
        doc.save(out_path)
        log.info(f"✔ دفترچه محاسبات Word اتصالات مفصلی ذخیره شد: {out_path}")
    return out_path
