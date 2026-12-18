# -*- coding: utf-8 -*-
"""
ui/preview_canvas.py
موتور رسم ۲بعدی مهندسی با Matplotlib (مستقل از GUI؛ قابل جاسازی در CustomTkinter و ذخیره در Word):
  ۱. پیش‌نمایش برش عرضی مقاطع (I, BOX, PIPE, CRS, CHANNEL, 2UNP)
  ۲. شماتیک مهندسی اتصالات طراحی‌شده (RBS, BFP, WFP, TREE_SPLICE)
  ۳. نقشه برش ۲بعدی شیت ورق کارگاهی (2D Nesting Cut-Map)
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Optional, Tuple

import matplotlib
matplotlib.use("Agg")  # بک‌اند امن برای تولید تصویر؛ در GUI با FigureCanvasTkAgg رندر می‌شود
import matplotlib.patches as patches
from matplotlib.figure import Figure
import numpy as np

from core.injector import SectionSpec
from core.models import SectionGeometry
from design.base import ConnectionDesignResult
from grouping.nesting_optimizer import SheetLayout


# پالت رنگی مهندسی و خوانا برای پس‌زمینه روشن (مناسب هم برای GUI و هم چاپ Word)
COLOR_STEEL = "#4A6FA5"
COLOR_PLATE = "#E07A5F"
COLOR_WEB_TAB = "#3D8B7A"
COLOR_BOLT = "#1D2D44"
COLOR_WELD = "#C1121F"
COLOR_DIM = "#2B2D42"
COLOR_COL = "#6C757D"


def save_figure_png(fig: Figure, filepath: str | Path, dpi: int = 160) -> Path:
    p = Path(filepath)
    p.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(p, dpi=dpi, bbox_inches="tight", facecolor="white")
    return p


# ==============================================================================
# ۱. پیش‌نمایش ۲بعدی مقطع (برای تب Pre-Processor)
# ==============================================================================
def draw_section_preview(spec: SectionSpec, figsize: Tuple[float, float] = (4.2, 4.0)) -> Figure:
    """رسم برش عرضی دقیق یک مقطع با اندازه‌گذاری d, bf, tf, tw."""
    fig = Figure(figsize=figsize, dpi=100, facecolor="white")
    ax = fig.add_subplot(111)
    ax.set_aspect("equal")
    ax.grid(True, linestyle=":", alpha=0.4)

    d = max(10.0, float(spec.d_mm))
    bf = max(10.0, float(spec.bf_mm))
    tf = max(2.0, float(spec.tf_mm))
    tw = max(2.0, float(spec.tw_mm))
    bf_bot = float(spec.bf_bot_mm) if spec.bf_bot_mm else bf
    tf_bot = float(spec.tf_bot_mm) if spec.tf_bot_mm else tf

    def _rect(x: float, y: float, w: float, h: float, color: str = COLOR_STEEL) -> None:
        ax.add_patch(patches.Rectangle((x, y), w, h, facecolor=color, edgecolor="#1B263B", linewidth=1.2, alpha=0.88))

    if spec.shape == "I":
        hw = max(2.0, d - tf - tf_bot)
        _rect(-bf / 2.0, d / 2.0 - tf, bf, tf)
        _rect(-bf_bot / 2.0, -d / 2.0, bf_bot, tf_bot)
        _rect(-tw / 2.0, -d / 2.0 + tf_bot, tw, hw)
        lim = max(d, bf, bf_bot) * 0.72

    elif spec.shape == "BOX":
        _rect(-bf / 2.0, -d / 2.0, bf, d)
        iw = max(0.0, bf - 2.0 * tw)
        ih = max(0.0, d - 2.0 * tf)
        if iw > 0 and ih > 0:
            ax.add_patch(patches.Rectangle((-iw / 2.0, -ih / 2.0), iw, ih, facecolor="white", edgecolor="#1B263B", linewidth=1.0))
        lim = max(d, bf) * 0.72

    elif spec.shape == "PIPE":
        r_out = d / 2.0
        r_in = max(0.0, r_out - tw)
        ax.add_patch(patches.Circle((0, 0), r_out, facecolor=COLOR_STEEL, edgecolor="#1B263B", linewidth=1.2, alpha=0.88))
        if r_in > 0:
            ax.add_patch(patches.Circle((0, 0), r_in, facecolor="white", edgecolor="#1B263B", linewidth=1.0))
        lim = d * 0.72

    elif spec.shape == "CRS_GENERAL":
        hw = max(2.0, d - 2.0 * tf)
        # I عمودی
        _rect(-bf / 2.0, d / 2.0 - tf, bf, tf)
        _rect(-bf / 2.0, -d / 2.0, bf, tf)
        _rect(-tw / 2.0, -d / 2.0 + tf, tw, hw)
        # I افقی
        _rect(d / 2.0 - tf, -bf / 2.0, tf, bf)
        _rect(-d / 2.0, -bf / 2.0, tf, bf)
        _rect(-d / 2.0 + tf, -tw / 2.0, hw, tw)
        lim = d * 0.72

    elif spec.shape == "DOUBLE_CHANNEL":
        gap = max(0.0, float(spec.back_to_back_mm))
        hw = max(2.0, d - 2.0 * tf)
        # ناودانی راست
        x0 = gap / 2.0
        _rect(x0, -d / 2.0, tw, d)
        _rect(x0, d / 2.0 - tf, bf, tf)
        _rect(x0, -d / 2.0, bf, tf)
        # ناودانی چپ
        _rect(-x0 - tw, -d / 2.0, tw, d)
        _rect(-x0 - bf, d / 2.0 - tf, bf, tf)
        _rect(-x0 - bf, -d / 2.0, bf, tf)
        lim = max(d, 2.0 * bf + gap) * 0.72

    else:  # CHANNEL
        _rect(-bf / 2.0, -d / 2.0, tw, d)
        _rect(-bf / 2.0, d / 2.0 - tf, bf, tf)
        _rect(-bf / 2.0, -d / 2.0, bf, tf)
        lim = max(d, bf) * 0.72

    ax.set_xlim(-lim, lim)
    ax.set_ylim(-lim, lim)
    ax.set_xlabel("mm", fontsize=8, color=COLOR_DIM)
    ax.set_ylabel("mm", fontsize=8, color=COLOR_DIM)
    ax.tick_params(labelsize=8)
    ax.set_title(
        f"{spec.name} ({spec.shape})\nd={d:.0f}  bf={bf:.0f}  tf={tf:.1f}  tw={tw:.1f} mm\n"
        f"A={spec.calc_area_cm2():.1f} cm² | w={spec.calc_weight_kg_m():.1f} kg/m",
        fontsize=9, fontweight="bold", color="#1B263B", pad=8,
    )
    fig.tight_layout()
    return fig


# ==============================================================================
# ۲. شماتیک ۲بعدی اتصالات طراحی‌شده (نمای جانبی + پلان بال برای RBS/WFP/BFP/TREE)
# ==============================================================================
def draw_connection_schematic(
    res: ConnectionDesignResult,
    beam_sec: Optional[SectionGeometry] = None,
    figsize: Tuple[float, float] = (6.8, 3.8),
) -> Figure:
    """رسم شماتیک مهندسی اتصال طراحی‌شده (نمای جانبی کنار ستون + جزئیات کلیدی)."""
    fig = Figure(figsize=figsize, dpi=110, facecolor="white")
    ax = fig.add_subplot(111)
    ax.set_aspect("equal")
    ax.axis("off")

    d = (beam_sec.d * 1000.0) if (beam_sec and beam_sec.d > 0) else 400.0
    bf = (beam_sec.bf * 1000.0) if (beam_sec and beam_sec.bf > 0) else 200.0
    tf = (beam_sec.tf * 1000.0) if (beam_sec and beam_sec.tf > 0) else 15.0

    col_w = max(260.0, d * 0.55)
    col_h = d * 2.1
    beam_vis_len = max(d * 2.4, res.sh_m * 1000.0 + d * 1.1)

    # ۱) رسم ستون در سمت چپ (x از -col_w تا 0)
    ax.add_patch(patches.Rectangle((-col_w, -col_h / 2.0), col_w, col_h, facecolor=COLOR_COL, edgecolor="#222", lw=1.3, alpha=0.45))
    ax.plot([0, 0], [-col_h / 2.0, col_h / 2.0], color="#111", lw=2.0)
    # ورق پیوستگی نمایشی داخل ستون
    ax.add_patch(patches.Rectangle((-col_w + 15, d / 2.0 - tf), col_w - 30, tf, facecolor=COLOR_PLATE, edgecolor="#222", lw=0.8, alpha=0.7))
    ax.add_patch(patches.Rectangle((-col_w + 15, -d / 2.0), col_w - 30, tf, facecolor=COLOR_PLATE, edgecolor="#222", lw=0.8, alpha=0.7))

    # ۲) رسم بدنه تیر در سمت راست (x از 0 تا beam_vis_len)
    gap_start = 15.0 if res.conn_type in ("WFP", "BFP") else 0.0
    ax.add_patch(patches.Rectangle((gap_start, -d / 2.0), beam_vis_len - gap_start, d, facecolor="#DCE6F2", edgecolor="#1B263B", lw=1.2))
    ax.add_patch(patches.Rectangle((gap_start, d / 2.0 - tf), beam_vis_len - gap_start, tf, facecolor=COLOR_STEEL, edgecolor="#1B263B", lw=1.0))
    ax.add_patch(patches.Rectangle((gap_start, -d / 2.0), beam_vis_len - gap_start, tf, facecolor=COLOR_STEEL, edgecolor="#1B263B", lw=1.0))

    fl = res.flange_connection
    wb = res.web_connection

    # ۳) رسم جزئیات اختصاصی هر نوع اتصال
    if res.conn_type == "RBS":
        a = float(res.geometry.get("a_mm", 0.6 * bf))
        b = float(res.geometry.get("b_mm", 0.7 * d))
        c = float(res.geometry.get("c_mm", 0.2 * bf))
        # نمایش ناحیه برش RBS روی بال‌ها (به‌صورت سایه و قوس نمایشی)
        xs = np.linspace(a, a + b, 40)
        dip = (tf * 0.75) * np.sin(np.pi * (xs - a) / max(1.0, b))
        ax.fill_between(xs, d / 2.0 - dip, d / 2.0, color="white", edgecolor=COLOR_WELD, lw=1.2)
        ax.fill_between(xs, -d / 2.0, -d / 2.0 + dip, color="white", edgecolor=COLOR_WELD, lw=1.2)
        # خط‌چین محل مفصل پلاستیک sh
        sh_mm = a + 0.5 * b
        ax.plot([sh_mm, sh_mm], [-d * 0.68, d * 0.68], color=COLOR_WELD, ls="--", lw=1.1)
        ax.text(sh_mm, d * 0.71, f"sh={sh_mm:.0f}mm\n(a={a:.0f}, b={b:.0f}, c={c:.0f})", ha="center", va="bottom", fontsize=7.5, color=COLOR_WELD, fontweight="bold")

        # ورق تکی جان + پیچ‌ها
        h_wp = float(wb.get("plate_height_mm", d * 0.75))
        w_wp = float(wb.get("plate_width_mm", 120.0))
        ax.add_patch(patches.Rectangle((0, -h_wp / 2.0), w_wp, h_wp, facecolor=COLOR_WEB_TAB, edgecolor="#111", lw=1.0, alpha=0.82))
        n_rows = int(wb.get("bolt_rows", wb.get("bolt_count", 4)))
        n_cols = int(wb.get("bolt_cols", 1))
        if n_rows > 0:
            ys = np.linspace(-h_wp * 0.36, h_wp * 0.36, n_rows)
            xs_b = np.linspace(w_wp * 0.35, w_wp * 0.75, n_cols) if n_cols > 1 else [w_wp * 0.55]
            for bx in xs_b:
                for by in ys:
                    ax.add_patch(patches.Circle((bx, by), max(7.0, d * 0.018), facecolor=COLOR_BOLT))

        ax.text(beam_vis_len * 0.68, -d * 0.75, f"Web: {wb.get('web_mode','')} | {wb.get('bolt_count',0)}x{wb.get('bolt_type','')}", ha="center", fontsize=8, color=COLOR_DIM)

    elif res.conn_type == "BFP":
        tp = float(fl.get("plate_thickness_mm", 20.0))
        lp = float(fl.get("plate_length_mm", d * 0.8))
        n_rows = int(fl.get("bolt_rows", 4))
        sh_mm = float(fl.get("sh_mm", lp - 50.0))

        # ورق‌های بال بالا و پایین
        ax.add_patch(patches.Rectangle((0, d / 2.0), lp, tp, facecolor=COLOR_PLATE, edgecolor="#111", lw=1.0))
        ax.add_patch(patches.Rectangle((0, -d / 2.0 - tp), lp, tp, facecolor=COLOR_PLATE, edgecolor="#111", lw=1.0))
        # پیچ‌های بال (ردیف‌ها در امتداد تیر)
        if n_rows > 0:
            xs_b = np.linspace(min(lp * 0.2, 70.0), lp - min(lp * 0.12, 50.0), n_rows)
            for bx in xs_b:
                ax.plot([bx, bx], [d / 2.0 - tf - 10, d / 2.0 + tp + 10], color=COLOR_BOLT, lw=2.0)
                ax.plot([bx, bx], [-d / 2.0 - tp - 10, -d / 2.0 + tf + 10], color=COLOR_BOLT, lw=2.0)

        ax.plot([sh_mm, sh_mm], [-d * 0.72, d * 0.72], color=COLOR_WELD, ls="--", lw=1.1)
        ax.text(sh_mm, d * 0.75, f"sh={sh_mm:.0f}mm | L={lp:.0f}, t={tp:.0f}mm\n{fl.get('total_bolt_count',0)}x{fl.get('bolt_type','')}", ha="center", va="bottom", fontsize=7.5, color=COLOR_WELD, fontweight="bold")

        # ورق تکی جان
        h_wp = float(wb.get("plate_height_mm", d * 0.75))
        w_wp = float(wb.get("plate_width_mm", 120.0))
        ax.add_patch(patches.Rectangle((0, -h_wp / 2.0), w_wp, h_wp, facecolor=COLOR_WEB_TAB, edgecolor="#111", lw=1.0, alpha=0.82))
        n_wb = int(wb.get("bolt_count", 4))
        for by in np.linspace(-h_wp * 0.35, h_wp * 0.35, max(1, n_wb)):
            ax.add_patch(patches.Circle((w_wp * 0.58, by), max(7.0, d * 0.018), facecolor=COLOR_BOLT))

    elif res.conn_type == "WFP":
        pt = fl.get("plate_top", {})
        pb = fl.get("plate_bottom", {})
        ta = float(pt.get("t_mm", 15.0))
        tb = float(pb.get("t_mm", 15.0))
        lf = float(pt.get("L_final_mm", d * 0.8))

        ax.add_patch(patches.Rectangle((0, d / 2.0), lf, ta, facecolor=COLOR_PLATE, edgecolor="#111", lw=1.0))
        ax.add_patch(patches.Rectangle((0, -d / 2.0 - tb), lf, tb, facecolor=COLOR_PLATE, edgecolor="#111", lw=1.0))
        # خطوط جوش قرمز
        ax.plot([25, lf], [d / 2.0, d / 2.0], color=COLOR_WELD, lw=2.6)
        ax.plot([20, lf], [-d / 2.0, -d / 2.0], color=COLOR_WELD, lw=2.6)
        ax.plot([lf, lf], [-d * 0.70, d * 0.70], color=COLOR_WELD, ls="--", lw=1.1)
        ax.text(lf, d * 0.73, f"sh=L={lf:.0f}mm | tA={ta:.0f}, tB={tb:.0f}mm", ha="center", va="bottom", fontsize=7.5, color=COLOR_WELD, fontweight="bold")

        # نبشی جان
        h_ang = float(wb.get("length_mm", d * 0.65))
        leg = float(wb.get("leg_mm", 80.0))
        ax.add_patch(patches.Rectangle((0, -h_ang / 2.0), leg, h_ang, facecolor=COLOR_WEB_TAB, edgecolor="#111", lw=1.0, alpha=0.85))
        ax.text(beam_vis_len * 0.65, -d * 0.75, f"Web Angle: 2{wb.get('selected_profile','')} L={h_ang:.0f}mm", ha="center", fontsize=8, color=COLOR_DIM)

    else:  # TREE_SPLICE
        stub_mm = float(fl.get("stub_length_mm", d * 1.5))
        beam_vis_len = max(beam_vis_len, stub_mm + float(fl.get("plate_total_length_mm", 600.0)) * 0.8)
        # خط جداکننده دستک از تیر اصلی
        ax.plot([stub_mm, stub_mm], [-d / 2.0, d / 2.0], color="white", lw=3.0)
        ax.plot([stub_mm, stub_mm], [-d / 2.0, d / 2.0], color="#222", ls=":", lw=1.0)

        l_sp = float(fl.get("plate_total_length_mm", 500.0))
        tp_t = float(fl.get("tp_top_mm", 20.0))
        tp_b = float(fl.get("tp_bottom_mm", 20.0))
        x_sp = stub_mm - l_sp / 2.0

        # ورق‌های وصله بال بالا و پایین (بیرونی + داخلی)
        ax.add_patch(patches.Rectangle((x_sp, d / 2.0), l_sp, tp_t, facecolor=COLOR_PLATE, edgecolor="#111", lw=1.0))
        ax.add_patch(patches.Rectangle((x_sp, d / 2.0 - tf - tp_b), l_sp, tp_b, facecolor=COLOR_PLATE, edgecolor="#111", lw=0.8, alpha=0.85))
        ax.add_patch(patches.Rectangle((x_sp, -d / 2.0 - tp_t), l_sp, tp_t, facecolor=COLOR_PLATE, edgecolor="#111", lw=1.0))
        ax.add_patch(patches.Rectangle((x_sp, -d / 2.0 + tf), l_sp, tp_b, facecolor=COLOR_PLATE, edgecolor="#111", lw=0.8, alpha=0.85))

        # ورق وصله جان
        h_ws = float(wb.get("splice_plate_height_mm", d * 0.7))
        w_ws = float(wb.get("splice_plate_total_width_mm", 320.0))
        ax.add_patch(patches.Rectangle((stub_mm - w_ws / 2.0, -h_ws / 2.0), w_ws, h_ws, facecolor=COLOR_WEB_TAB, edgecolor="#111", lw=1.0, alpha=0.85))

        # پیچ‌های وصله جان
        nr = int(wb.get("bolt_rows_per_side", 4))
        nc = int(wb.get("bolt_cols_per_side", 2))
        for side in (-1, 1):
            xs_side = np.linspace(stub_mm + side * 35.0, stub_mm + side * (w_ws * 0.42), max(1, nc))
            ys_side = np.linspace(-h_ws * 0.36, h_ws * 0.36, max(1, nr))
            for bx in xs_side:
                for by in ys_side:
                    ax.add_patch(patches.Circle((bx, by), max(6.0, d * 0.015), facecolor=COLOR_BOLT))

        ax.text(stub_mm, d * 0.72, f"Stub={stub_mm/10:.0f}cm | Splice L={l_sp:.0f}mm\n{fl.get('n_bolts_per_side',0)}x{fl.get('bolt_type','')} / side", ha="center", va="bottom", fontsize=7.5, color=COLOR_WELD, fontweight="bold")

    ax.set_xlim(-col_w * 1.1, beam_vis_len * 1.05)
    ax.set_ylim(-col_h * 0.56, col_h * 0.58)
    status_txt = "PASS" if res.all_checks_ok else "CHECK"
    ax.set_title(
        f"{res.type_id or res.beam_label} | {res.conn_type} ({res.ductility}) | {res.beam_section} | Max DCR={res.max_dcr:.2f} [{status_txt}]",
        fontsize=9.5, fontweight="bold", color=("#1B4332" if res.all_checks_ok else "#9B2226"), pad=8,
    )
    fig.tight_layout()
    return fig


# ==============================================================================
# ۳. نقشه برش ۲بعدی شیت کارگاهی (2D Nesting Cut-Map)
# ==============================================================================
def draw_sheet_nesting_layout(sheet: SheetLayout, figsize: Tuple[float, float] = (8.0, 2.8)) -> Figure:
    """رسم نقشه برش دقیق یک شیت کارگاهی با تفکیک رنگی قطعات و نمایش درصد پرت."""
    fig = Figure(figsize=figsize, dpi=110, facecolor="white")
    ax = fig.add_subplot(111)
    ax.set_aspect("equal")

    # پس‌زمینه شیت خام (نمایشگر پرت)
    ax.add_patch(
        patches.Rectangle(
            (0, 0), sheet.sheet_length_mm, sheet.sheet_width_mm,
            facecolor="#F1F3F5", edgecolor="#212529", linewidth=1.6, hatch="///", alpha=0.9,
        )
    )

    palette = ["#4A6FA5", "#E07A5F", "#3D8B7A", "#81B29A", "#F2CC8F", "#5C6B73", "#9D4EDD", "#E76F51"]
    code_color = {}

    for pl in sheet.placements:
        if pl.part_code not in code_color:
            code_color[pl.part_code] = palette[len(code_color) % len(palette)]
        col = code_color[pl.part_code]
        ax.add_patch(
            patches.Rectangle(
                (pl.x_mm, pl.y_mm), pl.w_mm, pl.h_mm,
                facecolor=col, edgecolor="#111111", linewidth=0.7, alpha=0.88,
            )
        )
        # نمایش متن داخل قطعات به اندازه کافی بزرگ
        if pl.w_mm >= 360 and pl.h_mm >= 140:
            short_lbl = pl.part_code.split(":")[-1][:10]
            ax.text(
                pl.x_mm + pl.w_mm / 2.0, pl.y_mm + pl.h_mm / 2.0,
                f"{short_lbl}\n{pl.w_mm:.0f}x{pl.h_mm:.0f}",
                ha="center", va="center", fontsize=6.5, color="white", fontweight="bold",
            )

    ax.set_xlim(-60, sheet.sheet_length_mm + 60)
    ax.set_ylim(-60, sheet.sheet_width_mm + 60)
    ax.set_xlabel("Sheet Length (mm)", fontsize=8)
    ax.set_ylabel("Width (mm)", fontsize=8)
    ax.tick_params(labelsize=8)
    ax.set_title(
        f"Sheet #{sheet.sheet_index} | PL {sheet.thickness_mm:.0f}mm ({sheet.sheet_length_mm:.0f}x{sheet.sheet_width_mm:.0f} mm) "
        f"| Pieces: {len(sheet.placements)} | Used: {sheet.utilization_pct:.1f}% | Waste: {sheet.waste_pct:.1f}%",
        fontsize=9, fontweight="bold", color="#1B263B", pad=6,
    )
    fig.tight_layout()
    return fig
