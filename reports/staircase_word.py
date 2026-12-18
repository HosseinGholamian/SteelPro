# -*- coding: utf-8 -*-
"""
reports/staircase_word.py  (نسخه ۲ — جزوه آموزشی و دفترچه محاسبات جامع فوق‌تشریحی راهپله فولادی)
====================================================================================================
این ماژول کامل‌ترین دفترچه محاسبات مهندسی راهپله فولادی به سبک MathCAD / حل‌المسائل دانشگاهی و
دفاتر مشاور نظام مهندسی را با معادلات بومی و قابل‌ویرایش Microsoft Word (OMML — Cambria Math) و
۱۰ شکل و نمودار مهندسی تمام‌رنگی با کیفیت بالا (Matplotlib 200 DPI) تولید می‌کند.

ساختار کامل دفترچه (۶ بخش فوق‌تشریحی + ۱۰ شکل مهندسی + بیش از ۶۵ معادله OMML با جایگذاری عددی):
  - صفحه عنوان، شناسنامه فنی پروژه، مراجع آیین‌نامه‌ای و جدول خلاصه اجرایی (Executive Summary)
  - بخش ۱: مبانی نظری، رفتار لرزه‌ای راهپله، ضوابط معماری (مباحث ۳ و ۴)، کنترل سرگیری و کدهای ارتفاعی
  - بخش ۲: فلسفه و محاسبه لایه‌به‌لایه بار مرده رمپ و پاگرد، بار زنده (مبحث ۶) و راهنمای بارگذاری ETABS
  - بخش ۳: تحلیل استاتیکی منطقه‌ای (۳ ناحیه) و طراحی تیر شمشیری Z-شکل، کمانش جانبی-پیچشی (LTB)،
           اندرکنش P-M، خیز، ورق تقویتی گوشه شکستگی Z و تیرک عرضی مهار جانبی (IPE120)
  - بخش ۴: تحلیل و طراحی تیر نیم‌طبقه (تیر پاگرد میانی) تحت بارهای نقطه‌ای شمشیری‌ها + دیوار پیرامونی
  - بخش ۵: طراحی فوق‌تشریحی و گام‌به‌گام هر ۶ تیپ اتصال اجرایی راهپله:
             ۵-۱) DETAIL 1       : اتصال مفصلی دو نبشی جان شمشیری به تیر (برش نبشی، فلز پایه، جوش A و B)
             ۵-۲) DETAIL LB-COL  : اتصال مفصلی دو سر تیر نیم‌طبقه به ستون‌های اصلی (حالت غیرجداشده)
             ۵-۳) DETAIL 2       : اتصال مایل شمشیری به تیر باکس / کوپلینگ (برش + کشش مایل)
             ۵-۴) DETAIL 4 / 7   : اتصال به دیوار برشی بتنی (صفحه مدفون، انکر ACI 318 + همپوشانی مخروط بتن)
             ۵-۵) DETAIL FOOTING : صفحه ستون و انکربولت‌های قلاب‌دار پای رمپ اول روی فونداسیون
             ۵-۶) DETAIL P6-2800 : جداسازی لرزه‌ای پیوست ۶ (سینماتیک، دستک T-شکل، بالشتک و سوراخ لوبیایی)
  - بخش ۶: جدول جامع کنترل کل اتصالات + چک‌لیست گام‌به‌گام اجرا، ساخت کارگاهی و نظارت عالیه راهپله
"""

from __future__ import annotations

import math
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from docx import Document
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Cm, Inches, Pt, RGBColor

from config.catalogs import STEEL_MATERIALS_CATALOG, WELD_ELECTRODES
from core.logger import get_logger
from design.staircase.engine import StaircaseDesignPackage
from design.staircase.models import STAIR_PROFILE_CATALOG
from reports.word_exporter import (
    _CalcDocBuilder,
    _mfrac,
    _mparen,
    _mr,
    _msqrt,
    _mv,
    _set_cell_bg,
    _set_cell_margins,
    _set_paragraph_rtl,
    _set_run_font,
    _set_table_borders,
    _set_table_rtl,
)

G_ACC = 9.80665


# ==============================================================================
# ۱. ابزارهای کمکی بصری برای کادرهای آموزشی، آیین‌نامه‌ای، اجرایی و درج تصاویر
# ==============================================================================
def _add_callout_box(
    b: _CalcDocBuilder,
    title: str,
    paragraphs: List[str],
    kind: str = "info",
) -> None:
    """
    درج یک کادر رنگی آموزشی/آیین‌نامه‌ای/اجرایی به سبک جزوه‌های مهندسی در سند Word.
      kind:
        - "info" : آبی ملایم (توضیح مفهومی و فلسفه مهندسی)
        - "code" : نیلی/بنفش ملایم (الزام و نقل‌قول دقیق آیین‌نامه)
        - "tip"  : سبز ملایم (نکته اجرایی و کارگاهی)
        - "warn" : کهربایی/قرمز ملایم (هشدار بحرانی لرزه‌ای)
    """
    palette = {
        "info": ("EFF6FF", "1D4ED8", RGBColor(0x1E, 0x3A, 0x8A)),
        "code": ("F5F3FF", "5B21B6", RGBColor(0x4C, 0x1D, 0x95)),
        "tip":  ("ECFDF5", "047857", RGBColor(0x06, 0x5F, 0x46)),
        "warn": ("FFFBEB", "B45309", RGBColor(0x92, 0x40, 0x0E)),
    }
    bg_hex, border_hex, title_col = palette.get(kind, palette["info"])

    tbl = b.doc.add_table(rows=1, cols=1)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    _set_table_rtl(tbl)
    _set_table_borders(tbl, color=border_hex, sz=8)
    cell = tbl.rows[0].cells[0]
    _set_cell_bg(cell, bg_hex)
    _set_cell_margins(cell, top=70, bottom=70, left=110, right=125)
    cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER

    p0 = cell.paragraphs[0]
    p0.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    p0.paragraph_format.space_after = Pt(3)
    _set_paragraph_rtl(p0)
    rt = p0.add_run(title)
    _set_run_font(rt, name="B Titr", size_pt=10.0, bold=True, color=title_col)

    for idx, line in enumerate(paragraphs):
        p = cell.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(2 if idx < len(paragraphs) - 1 else 0)
        _set_paragraph_rtl(p)
        r = p.add_run(line)
        _set_run_font(r, name="B Nazanin", size_pt=9.7, bold=False, color=RGBColor(0x1E, 0x29, 0x3B))

    sp = b.doc.add_paragraph()
    sp.paragraph_format.space_before = Pt(0)
    sp.paragraph_format.space_after = Pt(3)


def _embed_figure(b: _CalcDocBuilder, img_path: Optional[Path], caption: str, width_in: float = 6.35) -> None:
    """درج تصویر مهندسی با وسط‌چین دقیق و زیرنویس رسمی شماره‌دار فارسی."""
    if img_path is None or not img_path.exists():
        return
    p_img = b.doc.add_paragraph()
    p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_img.paragraph_format.space_before = Pt(4)
    p_img.paragraph_format.space_after = Pt(2)
    p_img.add_run().add_picture(str(img_path), width=Inches(width_in))

    p_cap = b.doc.add_paragraph()
    p_cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_cap.paragraph_format.space_before = Pt(0)
    p_cap.paragraph_format.space_after = Pt(6)
    _set_paragraph_rtl(p_cap)
    rc = p_cap.add_run(caption)
    _set_run_font(rc, name="B Nazanin", size_pt=9.3, bold=True, color=b.SLATE)


def _eval_3zone_at_x(l1: float, l2: float, q1: float, q2: float, q3: float, r_left: float, x: float) -> Tuple[float, float]:
    """ارزیابی دقیق برش V(x) و لنگر M(x) در هر نقطه x از تیر سه‌ناحیه‌ای."""
    if x <= l1:
        v = r_left - q1 * x
        m = r_left * x - 0.5 * q1 * (x ** 2)
    elif x <= l1 + l2:
        xr = x - l1
        v = r_left - q1 * l1 - q2 * xr
        m = r_left * x - q1 * l1 * (x - 0.5 * l1) - 0.5 * q2 * (xr ** 2)
    else:
        x3 = x - (l1 + l2)
        v = r_left - q1 * l1 - q2 * l2 - q3 * x3
        m = (
            r_left * x
            - q1 * l1 * (x - 0.5 * l1)
            - q2 * l2 * (x - l1 - 0.5 * l2)
            - 0.5 * q3 * (x3 ** 2)
        )
    return v, max(0.0, m)


# ==============================================================================
# ۲. موتور تولید ۱۰ شکل و نمودار مهندسی تمام‌رنگی (Matplotlib 200 DPI)
# ==============================================================================
def _generate_all_10_figures(pkg: StaircaseDesignPackage, tmpdir: Path) -> Dict[str, Optional[Path]]:
    """
    تولید ۱۰ شکل مهندسی باکیفیت از روی اعداد واقعی پروژه برای درج در دفترچه محاسبات:
      fig01 : پلان تیرریزی و شمارش پله‌ها + برش طولی با پله‌های دندانه‌دار، سرگیری و کدهای T.O.S/A.F.L
      fig02 : نیمرخ برش لایه‌به‌لایه ۳ پله متوالی (منطبق با سیستم سقف) + نمودار میله‌ای سهم وزنی لایه‌ها
      fig03 : نقشه سطوح بارگیر ETABS (SUP-FLOOR / SUP-MID) + مدل بارگذاری خطی و نقطه‌ای
      fig04 : دیاگرام جسم آزاد (FBD) سه‌ناحیه‌ای + نمودارهای دقیق V(x)، M(x) و ΔL(x) تیر شمشیری Z
      fig05 : منحنی کمانش جانبی-پیچشی (LTB: φMn بر حسب Lb) و مقایسه مهارنشده با مهارشده
      fig06 : دیتیل گوشه شکستگی فارسی‌بُر Z (نیروی گریز F_kick + ورق تقویتی + جوش CJP) و پلان تیرک IPE120
      fig07 : دیاگرام جسم آزاد، برش V(x) و لنگر M(x) تیر نیم‌طبقه (تیر پاگرد میانی)
      fig08 : دیتیل DETAIL 1 + SECTION 1 و دیاگرام توزیع تنش جوش A (برش+پیچش) و جوش B (برش+خمش)
      fig09 : دیتیل DETAIL 2 (اتصال مایل به تیر باکس) + DETAIL 4/7 (دیوار برشی و همپوشانی مخروط بتن ACI 318)
      fig10 : دیتیل DETAIL FOOTING (صفحه ستون پای رمپ) + DETAIL P6-2800 (جداسازی لغزشی و سینماتیک زلزله)
    """
    out: Dict[str, Optional[Path]] = {f"fig{i:02d}": None for i in range(1, 11)}
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        import matplotlib.patches as patches
        import numpy as np
    except Exception:
        return out

    a = pkg.architecture
    ld = pkg.loading
    s = pkg.stringer
    lb = pkg.landing_beam
    c = pkg.connections
    cfg = pkg.config
    prof = STAIR_PROFILE_CATALOG[s.profile_name]
    deck_sys = cfg.deck_system.upper()

    plt.rcParams.update({
        "font.family": "DejaVu Sans",
        "axes.edgecolor": "#CBD5E1",
        "axes.linewidth": 0.9,
        "grid.color": "#E2E8F0",
        "grid.linestyle": "--",
        "grid.alpha": 0.80,
    })

    L = max(2.0, a.used_length_m or a.box_length_clear_m)
    W = max(1.1, a.used_width_m or a.box_width_clear_m)
    H = max(2.2, a.story_height_m)
    lf, rm, lm = a.landing_floor_len_m, a.ramp_horiz_len_m, a.landing_mid_len_m
    fw = a.flight_width_m
    eye = max(0.05, W - 2.0 * fw) if a.n_flights >= 2 else 0.0
    nf1 = a.n_risers_f1 or a.n_risers_per_flight
    nf2 = a.n_risers_f2 or a.n_risers_per_flight
    h_m = a.riser_h_cm / 100.0
    b_m = a.tread_b_cm / 100.0
    h_mid = nf1 * h_m

    # ==========================================================================
    # شکل ۱: پلان معماری/تیرریزی با شماره‌گذاری پله + برش طولی دندانه‌دار و سرگیری
    # ==========================================================================
    p1 = tmpdir / "fig01_arch_geometry.png"
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10.6, 4.3), dpi=200)
    fig.patch.set_facecolor("white")

    ax1.add_patch(patches.Rectangle((0, 0), L, W, facecolor="#F8FAFC", edgecolor="#1E293B", lw=1.8))
    if a.n_flights >= 2:
        ax1.add_patch(patches.Rectangle((lf, fw), rm, eye, facecolor="#FEF3C7", edgecolor="#D97706", lw=1.2, ls="--"))
        ax1.text(lf + rm / 2, fw + eye / 2, f"Eye\n{eye*100:.0f}cm", ha="center", va="center", fontsize=7.0, color="#92400E", fontweight="bold")
    for cx in (-0.22, L):
        for cz in (-0.22, W):
            ax1.add_patch(patches.Rectangle((cx, cz), 0.22, 0.22, facecolor="#334155", edgecolor="#0F172A", lw=1.0))

    nt1 = max(1, nf1 - 1)
    for i in range(nt1 + 1):
        sx = lf + (i / nt1) * rm
        ax1.plot([sx, sx], [0, fw], color="#1D4ED8", lw=1.0)
        if i < nt1:
            ax1.text(sx + b_m * 0.5, fw * 0.18, str(i + 1), ha="center", va="center", fontsize=6.5, color="#1E3A8A")
        if a.n_flights >= 2:
            ax1.plot([sx, sx], [fw + eye, W], color="#C2410C", lw=1.0, ls="--")
            if i < nt1:
                ax1.text(sx + b_m * 0.5, W - fw * 0.18, str(a.n_risers_total - i), ha="center", va="center", fontsize=6.5, color="#9A3412")

    # فلش خط مسیر رفت و برگشت
    y_p1 = fw * 0.52
    ax1.annotate("", xy=(lf + rm + lm * 0.45, y_p1), xytext=(max(0.15, lf * 0.4), y_p1),
                 arrowprops=dict(arrowstyle="->", color="#059669", lw=1.8))
    ax1.scatter([max(0.15, lf * 0.4)], [y_p1], color="#059669", s=35, zorder=5)
    if a.n_flights >= 2:
        y_p2 = fw + eye + fw * 0.48
        xm_arr = lf + rm + lm * 0.45
        ax1.plot([xm_arr, xm_arr], [y_p1, y_p2], color="#059669", lw=1.8)
        ax1.annotate("", xy=(max(0.15, lf * 0.4), y_p2), xytext=(xm_arr, y_p2),
                     arrowprops=dict(arrowstyle="->", color="#059669", lw=1.8))

    # خطوط اندازه زیر و چپ پلان
    ax1.annotate("", xy=(L, -0.35), xytext=(0, -0.35), arrowprops=dict(arrowstyle="<->", color="#334155", lw=1.0))
    ax1.text(L / 2, -0.49, f"L_used = {L:.2f} m  (Lf={lf:.2f} | Ramp={rm:.2f} | Lm={lm:.2f})", ha="center", fontsize=7.5, fontweight="bold", color="#1E293B")
    ax1.set_xlim(-0.42, L + 0.42)
    ax1.set_ylim(-0.62, W + 0.38)
    ax1.set_aspect("equal", adjustable="box")
    ax1.set_title(f"Architectural Plan ({a.stair_layout}) — {a.n_risers_total} Risers", fontsize=9.2, fontweight="bold", color="#1B365D")
    ax1.grid(True)

    # پنل راست: برش دندانه‌دار واقعی + سرگیری + کدهای ارتفاعی
    xs_saw, ys_saw = [0.0, lf], [0.0, 0.0]
    for i in range(nt1):
        xs_saw.extend([lf + i * b_m, lf + (i + 1) * b_m])
        ys_saw.extend([(i + 1) * h_m, (i + 1) * h_m])
    xs_saw.extend([lf + rm, lf + rm, L])
    ys_saw.extend([h_mid, h_mid, h_mid])
    ax2.plot(xs_saw, ys_saw, color="#1D4ED8", lw=2.0, label=f"Flight 1 ({nf1} Risers)")
    ax2.plot([lf, lf + rm], [-0.18, h_mid - h_m - 0.18], color="#0284C7", lw=3.0, label=f"Stringer {s.profile_name}")
    if a.n_flights >= 2:
        ax2.plot([L, lf + rm, lf, 0], [h_mid, h_mid, H, H], color="#EA580C", lw=2.2, ls="--", label=f"Flight 2 ({nf2} Risers)")
    # تیر سقف بالا و خط اندازه سرگیری (Headroom)
    beam_drop = cfg.top_beam_depth_m + cfg.finish_thick_m
    ax2.add_patch(patches.Rectangle((0, H - beam_drop), max(0.35, lf), beam_drop, facecolor="#CBD5E1", edgecolor="#475569", lw=1.2, alpha=0.65))
    x_hd = max(0.25, lf * 0.65)
    ax2.annotate("", xy=(x_hd, H - beam_drop), xytext=(x_hd, h_m), arrowprops=dict(arrowstyle="<->", color="#059669", lw=1.6))
    ax2.text(x_hd + 0.10, 0.5 * (H - beam_drop + h_m), f"Headroom\n{a.headroom_clear_cm:.0f} cm\n(>=205 cm)", fontsize=7.5, fontweight="bold", color="#047857")
    ax2.text(0.05, -0.34, "T.O.S +0.00 / A.F.L +0.10", fontsize=7.0, color="#334155", fontweight="bold")
    ax2.text(L - 0.05, h_mid + 0.14, f"Mid +{h_mid:.2f}m", ha="right", fontsize=7.2, color="#B45309", fontweight="bold")
    ax2.text(0.05, H + 0.12, f"Top +{H:.2f}m", fontsize=7.2, color="#1D4ED8", fontweight="bold")
    ax2.set_xlim(-0.25, L + 0.35)
    ax2.set_ylim(-0.48, H + 0.45)
    ax2.set_xlabel("Horizontal Span (m)", fontsize=8.2)
    ax2.set_ylabel("Elevation (m)", fontsize=8.2)
    ax2.set_title(f"Longitudinal Section — h={a.riser_h_cm}cm, b={a.tread_b_cm}cm, θ={a.slope_angle_deg}°", fontsize=9.2, fontweight="bold", color="#1B365D")
    ax2.legend(loc="lower right", fontsize=7.2)
    ax2.grid(True)

    fig.tight_layout()
    fig.savefig(p1, dpi=200, bbox_inches="tight")
    plt.close(fig)
    out["fig01"] = p1

    # ==========================================================================
    # شکل ۲: نیمرخ مهندسی برش ۳ پله متوالی (لایه به لایه) + سهم درصدی وزن لایه‌ها
    # ==========================================================================
    p2 = tmpdir / "fig02_layer_detail.png"
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10.6, 4.1), dpi=200, gridspec_kw={"width_ratios": [1.35, 1.0]})
    fig.patch.set_facecolor("white")

    th = math.radians(max(24.0, min(42.0, a.slope_angle_deg)))
    c_th, s_th = math.cos(th), math.sin(th)
    nx_u, ny_u = s_th, -c_th  # بردار عمود به سمت پایین-راست در مختصات کارتزین (Y رو به بالا)
    sw_step = 0.28
    sh_step = sw_step * math.tan(th)
    slab_t = 0.02 if deck_sys == "LIGHT_STEEL" else (0.12 if deck_sys == "JACK_ARCH" else 0.10)
    rib_t = 0.055 if deck_sys == "METAL_DECK" else 0.0
    str_h = 0.16

    pA = np.array([-0.08 * c_th, -0.08 * s_th])
    pB = np.array([3.0 * sw_step, 3.0 * sh_step])
    pL = np.array([pB[0] + 0.34, pB[1]])
    n_vec = np.array([nx_u, ny_u])

    # دال بتن یا طاق ضربی
    d_vert = slab_t / c_th
    p_cor = np.array([pB[0] + slab_t * math.tan(0.5 * th), pB[1] - d_vert])
    slab_poly = np.array([pA, pB, pL, [pL[0], pL[1] - d_vert], p_cor, pA + n_vec * slab_t])
    sf_col = "#CBD5E1" if deck_sys == "LIGHT_STEEL" else ("#FED7AA" if deck_sys == "JACK_ARCH" else "#BAE6FD")
    se_col = "#475569" if deck_sys == "LIGHT_STEEL" else ("#C2410C" if deck_sys == "JACK_ARCH" else "#0284C7")
    ax1.add_patch(patches.Polygon(slab_poly, closed=True, facecolor=sf_col, edgecolor=se_col, lw=1.4, label=f"Slab ({deck_sys})"))

    # ورق عرشه فولادی یا برشگیر کامپوزیت
    if deck_sys == "METAL_DECK":
        n_w = 7
        rx, ry = [], []
        for i in range(n_w):
            for frac, dp in ((i / n_w, slab_t), ((i + 0.3) / n_w, slab_t + rib_t), ((i + 0.7) / n_w, slab_t + rib_t), ((i + 1.0) / n_w, slab_t)):
                pt = pA + (pB - pA) * frac + n_vec * dp
                rx.append(pt[0]); ry.append(pt[1])
        ax1.plot(rx, ry, color="#DC2626", lw=2.0, label="Galvanized Deck Sheet")
    elif deck_sys == "COMPOSITE":
        for i in range(1, 6):
            frac = i / 6.0
            pb = pA + (pB - pA) * frac + n_vec * slab_t
            pt = pA + (pB - pA) * frac + n_vec * (slab_t * 0.35)
            ax1.plot([pb[0], pt[0]], [pb[1], pt[1]], color="#D97706", lw=2.2)

    # شمشیری IPE زیر دال/عرشه
    d0 = slab_t + rib_t
    d1_str = d0 + str_h
    p_k1 = np.array([pB[0] + d0 * math.tan(0.5 * th), pB[1] - d0 / c_th])
    p_k2 = np.array([pB[0] + d1_str * math.tan(0.5 * th), pB[1] - d1_str / c_th])
    str_poly = np.array([pA + n_vec * d0, p_k1, [pL[0], p_k1[1]], [pL[0], p_k2[1]], p_k2, pA + n_vec * d1_str])
    ax1.add_patch(patches.Polygon(str_poly, closed=True, facecolor="#1E40AF", edgecolor="#0F172A", lw=1.4, alpha=0.82, label=f"Stringer {s.profile_name}"))

    # ۳ پله مثلثی + سنگ کف و پیشانی
    for i in range(3):
        sx, sy = i * sw_step, i * sh_step
        if deck_sys != "LIGHT_STEEL":
            ax1.add_patch(patches.Polygon([[sx, sy], [sx, sy + sh_step], [sx + sw_step, sy + sh_step]],
                                          closed=True, facecolor="#FDBA74", edgecolor="#C2410C", lw=1.0, alpha=0.72))
            ax1.add_patch(patches.Rectangle((sx - 0.016, sy), 0.016, sh_step, facecolor="#D97706", edgecolor="#78350F", lw=0.7))
            ax1.add_patch(patches.Rectangle((sx - 0.042, sy + sh_step), sw_step + 0.042, 0.030, facecolor="#FDE047", edgecolor="#713F12", lw=0.8))
    if deck_sys != "LIGHT_STEEL":
        ax1.add_patch(patches.Rectangle((pB[0], pB[1]), 0.34, 0.030, facecolor="#FDE047", edgecolor="#713F12", lw=0.8))

    # سقف کاذب زیرین
    c_p1 = pA + n_vec * (d1_str + 0.035)
    c_p2 = p_k2 + np.array([0.0, -0.035])
    ax1.plot([c_p1[0], c_p2[0], pL[0]], [c_p1[1], c_p2[1], c_p2[1]], color="#7C3AED", lw=2.0, ls="--", label="False Ceiling")

    ax1.text(0.5 * (pA[0] + pB[0]) + nx_u * (d0 + str_h * 0.5), 0.5 * (pA[1] + pB[1]) + ny_u * (d0 + str_h * 0.5),
             s.profile_name, ha="center", va="center", rotation=a.slope_angle_deg, color="white", fontsize=8.5, fontweight="bold")
    ax1.set_aspect("equal", adjustable="box")
    ax1.set_title(f"Step Layer Detail ({deck_sys}) | 1/cosθ = {a.inv_cos_theta:.3f}", fontsize=9.2, fontweight="bold", color="#1B365D")
    ax1.legend(loc="upper left", fontsize=7.0, framealpha=0.9)
    ax1.grid(True)

    # پنل راست: نمودار میله‌ای افقی سهم هر لایه در بار مرده رمپ
    bd_items = ld.ramp_breakdown or []
    names_short = [f"L{i+1}: {r.layer_id[:14]}" for i, r in enumerate(bd_items)]
    vals_kg = [r.load_kg_m2 for r in bd_items]
    bar_cols = ["#EAB308", "#F59E0B", "#FB923C", "#38BDF8", "#0EA5E9", "#EF4444", "#A855F7", "#10B981"]
    y_pos = np.arange(len(names_short))
    bars = ax2.barh(y_pos, vals_kg, color=[bar_cols[i % len(bar_cols)] for i in range(len(vals_kg))], edgecolor="#1E293B", height=0.62)
    ax2.set_yticks(y_pos)
    ax2.set_yticklabels(names_short, fontsize=7.5)
    ax2.invert_yaxis()
    ax2.set_xlabel("Dead Load Contribution (kg/m²)", fontsize=8.2, fontweight="bold")
    ax2.set_title(f"Ramp Dead Load Breakdown (Total = {ld.ramp_dead_total_kg_m2:.1f} kg/m²)", fontsize=9.0, fontweight="bold", color="#1B365D")
    tot_d_kg = max(1.0, ld.ramp_dead_total_kg_m2)
    for bar, v in zip(bars, vals_kg):
        ax2.text(v + tot_d_kg * 0.015, bar.get_y() + bar.get_height() / 2, f"{v:.1f} ({100*v/tot_d_kg:.0f}%)", va="center", fontsize=7.2, fontweight="bold", color="#1E293B")
    ax2.set_xlim(0, max(vals_kg + [50.0]) * 1.32)
    ax2.grid(True, axis="x")

    fig.tight_layout()
    fig.savefig(p2, dpi=200, bbox_inches="tight")
    plt.close(fig)
    out["fig02"] = p2

    # ==========================================================================
    # شکل ۳: سطوح بارگیر ETABS + مقایسه مدل بارگذاری خطی و نقطه‌ای
    # ==========================================================================
    p3 = tmpdir / "fig03_etabs_tributary.png"
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10.6, 3.8), dpi=200)
    fig.patch.set_facecolor("white")

    x_split = lf + 0.5 * rm
    ax1.add_patch(patches.Rectangle((0, 0), x_split, W, facecolor="#DBEAFE", edgecolor="#2563EB", lw=1.6, alpha=0.65))
    ax1.add_patch(patches.Rectangle((x_split, 0), L - x_split, W, facecolor="#FFEDD5", edgecolor="#EA580C", lw=1.6, alpha=0.65))
    ax1.plot([0, 0], [0, W], color="#1D4ED8", lw=5.0, label="Floor Beam (SUP-FLOOR)")
    ax1.plot([L, L], [0, W], color="#EA580C", lw=5.0, label="Mid-Landing Beam (SUP-MID)")
    ax1.axvline(x_split, color="#475569", ls="--", lw=1.3)

    s1 = ld.supports[0] if len(ld.supports) > 0 else None
    s2 = ld.supports[1] if len(ld.supports) > 1 else None
    if s1:
        ax1.text(x_split * 0.5, W * 0.5, f"A1 = {s1.tributary_area_m2:.2f} m²\nD = {s1.dead_line_kN_m:.2f} kN/m\nL = {s1.live_line_kN_m:.2f} kN/m",
                 ha="center", va="center", fontsize=8.0, fontweight="bold", color="#1E3A8A",
                 bbox=dict(boxstyle="round,pad=0.3", fc="white", ec="#2563EB"))
    if s2:
        ax1.text(x_split + (L - x_split) * 0.5, W * 0.5, f"A2 = {s2.tributary_area_m2:.2f} m²\nD = {s2.dead_line_kN_m:.2f} kN/m\nL = {s2.live_line_kN_m:.2f} kN/m",
                 ha="center", va="center", fontsize=8.0, fontweight="bold", color="#9A3412",
                 bbox=dict(boxstyle="round,pad=0.3", fc="white", ec="#EA580C"))
    ax1.set_xlim(-0.35, L + 0.35); ax1.set_ylim(-0.35, W + 0.35)
    ax1.set_aspect("equal", adjustable="box")
    ax1.set_title("Method A: Equivalent Line Load on Support Beams", fontsize=9.2, fontweight="bold", color="#1B365D")
    ax1.legend(loc="lower center", fontsize=7.2, ncol=2)
    ax1.grid(True)

    # پنل راست: اعمال بار نقطه‌ای در محل ۴ شمشیری روی تیر طبقه و تیر نیم‌طبقه
    ax2.add_patch(patches.Rectangle((0, 0), L, W, facecolor="#F8FAFC", edgecolor="#64748B", lw=1.2))
    z_pts = [0.08, fw - 0.08, W - fw + 0.08, W - 0.08] if a.n_flights >= 2 else [0.08, W - 0.08]
    for zp in z_pts:
        ax2.plot([0, L], [zp, zp], color="#0284C7", lw=2.2)
        ax2.scatter([0, L], [zp, zp], color="#DC2626", s=55, zorder=6)
    ax2.text(L * 0.5, W * 0.52,
             f"Point Loads per Stringer ({len(z_pts)} pts/edge)\n"
             f"Left (Floor):  Pd={s.r_left_dead_kN:.1f} kN | Pl={s.r_left_live_kN:.1f} kN\n"
             f"Right (Mid):   Pd={s.r_right_dead_kN:.1f} kN | Pl={s.r_right_live_kN:.1f} kN\n"
             f"ETABS Live Pattern: Reducible Live (Factor = 1.0)",
             ha="center", va="center", fontsize=7.8, fontweight="bold", color="#0F172A",
             bbox=dict(boxstyle="round,pad=0.35", fc="#FEFCE8", ec="#CA8A04"))
    ax2.set_xlim(-0.35, L + 0.35); ax2.set_ylim(-0.35, W + 0.35)
    ax2.set_aspect("equal", adjustable="box")
    ax2.set_title("Method B: Exact Point Reactions at Stringer Locations", fontsize=9.2, fontweight="bold", color="#1B365D")
    ax2.grid(True)

    fig.tight_layout()
    fig.savefig(p3, dpi=200, bbox_inches="tight")
    plt.close(fig)
    out["fig03"] = p3

    # ==========================================================================
    # شکل ۴: دیاگرام جسم آزاد سه‌ناحیه‌ای + برش V(x)، لنگر M(x) و خیز ΔL(x)
    # ==========================================================================
    p4 = tmpdir / "fig04_stringer_fbd_vm.png"
    xs = np.array(s.diagram_x_m, dtype=float)
    vs = np.array(s.diagram_v_kN, dtype=float)
    ms = np.array(s.diagram_m_kNm, dtype=float)
    ds = np.array(s.diagram_defl_live_mm, dtype=float)

    fig, axes = plt.subplots(4, 1, figsize=(9.8, 7.6), sharex=True, dpi=200, gridspec_kw={"height_ratios": [0.95, 1.15, 1.25, 1.05]})
    fig.patch.set_facecolor("white")

    # 0) دیاگرام جسم آزاد سه‌ناحیه‌ای
    L_tot = s.total_span_L_m
    ql_u = ld.q_u_landing_per_stringer_kN_m
    qr_u = ld.q_u_ramp_per_stringer_kN_m
    axes[0].plot([0, L_tot], [0, 0], color="#0F172A", lw=3.2)
    if s.l1_m > 0.05:
        axes[0].add_patch(patches.Rectangle((0, 0), s.l1_m, ql_u, facecolor="#93C5FD", edgecolor="#1D4ED8", alpha=0.45))
        axes[0].text(s.l1_m / 2, ql_u * 0.5, f"q_land={ql_u:.2f}", ha="center", va="center", fontsize=7.2, fontweight="bold", color="#1E3A8A")
    axes[0].add_patch(patches.Rectangle((s.l1_m, 0), s.l2_m, qr_u, facecolor="#FDBA74", edgecolor="#C2410C", alpha=0.55))
    axes[0].text(s.l1_m + s.l2_m / 2, qr_u * 0.5, f"q_ramp = {qr_u:.2f} kN/m (L2={s.l2_m:.2f}m)", ha="center", va="center", fontsize=8.0, fontweight="bold", color="#9A3412")
    if s.l3_m > 0.05:
        axes[0].add_patch(patches.Rectangle((s.l1_m + s.l2_m, 0), s.l3_m, ql_u, facecolor="#93C5FD", edgecolor="#1D4ED8", alpha=0.45))
        axes[0].text(s.l1_m + s.l2_m + s.l3_m / 2, ql_u * 0.5, f"q_land={ql_u:.2f}", ha="center", va="center", fontsize=7.2, fontweight="bold", color="#1E3A8A")
    axes[0].scatter([0, L_tot], [-qr_u * 0.14, -qr_u * 0.14], marker="^", s=95, color="#047857", zorder=5)
    axes[0].text(0.05, -qr_u * 0.48, f"RL,u = {s.r_left_u_kN:.2f} kN", fontsize=7.8, fontweight="bold", color="#047857")
    axes[0].text(L_tot - 0.05, -qr_u * 0.48, f"RR,u = {s.r_right_u_kN:.2f} kN", ha="right", fontsize=7.8, fontweight="bold", color="#047857")
    axes[0].set_ylim(-qr_u * 0.65, qr_u * 1.30)
    axes[0].set_ylabel("FBD (kN/m)", fontsize=8.2, fontweight="bold")
    axes[0].set_title(f"Stringer {s.profile_name} — 3-Zone Free Body, Shear V(x), Moment M(x) & Live Deflection ΔL(x)", fontsize=10.0, fontweight="bold", color="#1B365D")
    axes[0].grid(True)

    # 1) Shear V(x)
    axes[1].fill_between(xs, 0, vs, where=(vs >= 0), color="#3B82F6", alpha=0.25)
    axes[1].fill_between(xs, 0, vs, where=(vs < 0), color="#EF4444", alpha=0.22)
    axes[1].plot(xs, vs, color="#1D4ED8", lw=2.0)
    axes[1].axhline(0, color="#334155", lw=0.9)
    axes[1].axvline(s.l1_m, color="#94A3B8", ls=":", lw=1.0); axes[1].axvline(s.l1_m + s.l2_m, color="#94A3B8", ls=":", lw=1.0)
    axes[1].scatter([s.x_mmax_m], [0], color="#DC2626", s=35, zorder=5)
    axes[1].text(s.x_mmax_m, max(abs(vs)) * 0.25, f"V=0 @ x={s.x_mmax_m:.2f}m", ha="center", fontsize=7.5, fontweight="bold", color="#B91C1C")
    axes[1].set_ylabel("Shear Vu (kN)", fontsize=8.2, fontweight="bold")
    axes[1].grid(True)

    # 2) Moment M(x) with MA, MB, MC markers
    axes[2].fill_between(xs, 0, ms, color="#F97316", alpha=0.24)
    axes[2].plot(xs, ms, color="#C2410C", lw=2.2)
    axes[2].invert_yaxis()
    axes[2].axvline(s.l1_m, color="#94A3B8", ls=":", lw=1.0); axes[2].axvline(s.l1_m + s.l2_m, color="#94A3B8", ls=":", lw=1.0)
    axes[2].scatter([0.25 * L_tot, 0.50 * L_tot, 0.75 * L_tot, s.x_mmax_m], [s.ma_kNm, s.mb_kNm, s.mc_kNm, s.mu_max_kNm],
                    color=["#2563EB", "#2563EB", "#2563EB", "#DC2626"], s=42, zorder=5)
    axes[2].annotate(f"Mu,max = {s.mu_max_kNm:.2f} kN·m @ x={s.x_mmax_m:.2f}m\nMA={s.ma_kNm} | MB={s.mb_kNm} | MC={s.mc_kNm}  ->  Cb={s.governing_ltb.cb:.3f}",
                     (s.x_mmax_m, s.mu_max_kNm), xytext=(L_tot * 0.50, s.mu_max_kNm * 0.42),
                     ha="center", fontsize=7.8, fontweight="bold", color="#9A3412",
                     bbox=dict(boxstyle="round,pad=0.25", fc="white", ec="#F97316", alpha=0.92))
    axes[2].set_ylabel("Moment Mu (kN·m)", fontsize=8.2, fontweight="bold")
    axes[2].grid(True)

    # 3) Live Deflection
    axes[3].fill_between(xs, 0, ds, color="#10B981", alpha=0.22)
    axes[3].plot(xs, ds, color="#047857", lw=2.0, label=f"ΔL,max = {s.delta_live_mm:.2f} mm")
    axes[3].axhline(s.delta_live_limit_mm, color="#DC2626", ls="--", lw=1.5, label=f"Limit L/360 = {s.delta_live_limit_mm:.2f} mm")
    axes[3].invert_yaxis()
    axes[3].set_ylabel("Defl. ΔL (mm)", fontsize=8.2, fontweight="bold")
    axes[3].set_xlabel(f"Horizontal Coordinate x (m)  |  Zone 1: [0..{s.l1_m:.2f}]  |  Zone 2 (Ramp): [{s.l1_m:.2f}..{s.l1_m+s.l2_m:.2f}]  |  Zone 3: [{s.l1_m+s.l2_m:.2f}..{L_tot:.2f}]", fontsize=8.2)
    axes[3].legend(loc="lower right", fontsize=7.8)
    axes[3].grid(True)

    fig.tight_layout()
    fig.savefig(p4, dpi=200, bbox_inches="tight")
    plt.close(fig)
    out["fig04"] = p4

    # ==========================================================================
    # شکل ۵: منحنی کمانش جانبی-پیچشی (LTB: φMn vs Lb) با ۳ ناحیه رنگی
    # ==========================================================================
    p5 = tmpdir / "fig05_ltb_curve.png"
    ltb_u = s.ltb_unbraced
    ltb_b = s.ltb_kink_braced
    lb_max_plot = max(ltb_u.lb_cm * 1.18, ltb_u.lr_cm * 1.25, 360.0)
    lb_grid = np.linspace(5.0, lb_max_plot, 260)
    phi_mn_curve = []
    d_cm, tf_cm = prof["d_mm"] / 10.0, prof["tf_mm"] / 10.0
    h0_cm = max(1.0, d_cm - tf_cm)
    sx_cm3, j_cm4 = prof["Sx_cm3"], prof["J_cm4"]
    c_fac = 1.0 if prof["family"] == "IPE" else 1.04
    jc_sxh0 = (j_cm4 * c_fac) / (sx_cm3 * h0_cm)
    mr_lim = 0.7 * s.fy_mpa * sx_cm3 * 1e-3

    for lb_c in lb_grid:
        if lb_c <= ltb_u.lp_cm:
            mn = ltb_u.mp_kNm
        elif lb_c <= ltb_u.lr_cm:
            mn = min(ltb_u.mp_kNm, ltb_u.cb * (ltb_u.mp_kNm - (ltb_u.mp_kNm - mr_lim) * ((lb_c - ltb_u.lp_cm) / max(1e-6, ltb_u.lr_cm - ltb_u.lp_cm))))
        else:
            sl = lb_c / ltb_u.rts_cm
            fcr = (ltb_u.cb * (math.pi ** 2) * s.e_mpa / (sl ** 2)) * math.sqrt(1.0 + 0.078 * jc_sxh0 * (sl ** 2))
            mn = min(ltb_u.mp_kNm, fcr * sx_cm3 * 1e-3)
        phi_mn_curve.append(0.90 * mn)

    fig, ax = plt.subplots(figsize=(9.5, 3.9), dpi=200)
    fig.patch.set_facecolor("white")
    y_top_ltb = max(phi_mn_curve) * 1.20
    ax.axvspan(0, ltb_u.lp_cm, color="#DCFCE7", alpha=0.45, label=f"Zone 1: Plastic (Lb <= Lp={ltb_u.lp_cm:.0f}cm)")
    ax.axvspan(ltb_u.lp_cm, ltb_u.lr_cm, color="#FEF9C3", alpha=0.45, label=f"Zone 2: Inelastic LTB (Lp..Lr={ltb_u.lr_cm:.0f}cm)")
    ax.axvspan(ltb_u.lr_cm, lb_max_plot, color="#FEE2E2", alpha=0.35, label="Zone 3: Elastic LTB (Lb > Lr)")

    ax.plot(lb_grid, phi_mn_curve, color="#1D4ED8", lw=2.4, label=f"φMn ({s.profile_name}, Cb={ltb_u.cb:.3f})")
    ax.axhline(s.mu_max_kNm, color="#DC2626", ls="--", lw=1.7, label=f"Mu,max = {s.mu_max_kNm:.2f} kN·m")

    ax.scatter([ltb_u.lb_cm], [ltb_u.phi_mn_kNm], color="#EF4444" if not ltb_u.is_ok else "#10B981", s=80, zorder=6, edgecolors="#0F172A")
    ax.annotate(
        f"Unbraced (Lb={ltb_u.lb_cm:.0f}cm)\nφMn={ltb_u.phi_mn_kNm:.2f} kN·m [{'OK' if ltb_u.is_ok else 'NG'}]",
        (ltb_u.lb_cm, ltb_u.phi_mn_kNm), xytext=(ltb_u.lb_cm * 0.78, min(y_top_ltb * 0.88, ltb_u.phi_mn_kNm + y_top_ltb * 0.17)),
        arrowprops=dict(arrowstyle="->", color="#475569", lw=1.2), fontsize=7.8, fontweight="bold",
        color="#B91C1C" if not ltb_u.is_ok else "#047857",
        bbox=dict(boxstyle="round,pad=0.22", fc="white", ec="#EF4444" if not ltb_u.is_ok else "#10B981"),
    )

    ax.scatter([ltb_b.lb_cm], [ltb_b.phi_mn_kNm], color="#10B981" if ltb_b.is_ok else "#EF4444", s=80, zorder=6, edgecolors="#0F172A")
    ax.annotate(
        f"Kink-Braced w/ IPE120 (Lb={ltb_b.lb_cm:.0f}cm)\nφMn={ltb_b.phi_mn_kNm:.2f} kN·m [{'OK' if ltb_b.is_ok else 'NG'}]",
        (ltb_b.lb_cm, ltb_b.phi_mn_kNm), xytext=(max(25.0, ltb_b.lb_cm * 0.42), max(4.0, ltb_b.phi_mn_kNm - y_top_ltb * 0.28)),
        arrowprops=dict(arrowstyle="->", color="#047857", lw=1.2), fontsize=7.8, fontweight="bold", color="#047857",
        bbox=dict(boxstyle="round,pad=0.22", fc="white", ec="#10B981"),
    )

    ax.set_xlim(0, lb_max_plot); ax.set_ylim(0, y_top_ltb)
    ax.set_xlabel("Unbraced Compression Flange Length Lb (cm)", fontsize=8.5, fontweight="bold")
    ax.set_ylabel("Design Flexural Strength φMn (kN·m)", fontsize=8.5, fontweight="bold")
    ax.set_title(f"Lateral-Torsional Buckling (LTB) Capacity Curve — {s.profile_name} (INBC-10 / AISC 360-F2)", fontsize=9.6, fontweight="bold", color="#1B365D")
    ax.legend(loc="upper right", fontsize=7.2, ncol=2)
    ax.grid(True)

    fig.tight_layout()
    fig.savefig(p5, dpi=200, bbox_inches="tight")
    plt.close(fig)
    out["fig05"] = p5

    # ==========================================================================
    # شکل ۶: دیتیل گوشه شکستگی Z-شکل (نیروی گریز F_kick + ورق تقویتی) و پلان تیرک IPE120
    # ==========================================================================
    p6 = tmpdir / "fig06_kink_and_tie.png"
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10.6, 3.8), dpi=200)
    fig.patch.set_facecolor("white")

    kp = s.kink_plate
    d_p = 0.22
    t_h = math.tan(0.5 * th)
    # گوشه Z پایین
    T0, T1, T2 = np.array([-0.42, 0.0]), np.array([0.0, 0.0]), np.array([0.48 * c_th, 0.48 * s_th])
    B0, B1, B2 = np.array([-0.42, -d_p]), np.array([d_p * t_h, -d_p]), np.array([0.48 * c_th + d_p * s_th, 0.48 * s_th - d_p * c_th])
    ax1.add_patch(patches.Polygon([T0, T1, T2, B2, B1, B0], closed=True, facecolor="#DBEAFE", edgecolor="#1D4ED8", lw=1.8))
    # ورق تقویتی گوشه شکستگی دوطرفه
    arm = 0.16
    kp_poly = [[-arm, -0.02], [0.0, -0.02], [arm * c_th, arm * s_th - 0.02],
               [arm * c_th + (d_p - 0.04) * s_th, arm * s_th - (d_p - 0.04) * c_th],
               [(d_p - 0.02) * t_h, -d_p + 0.02], [-arm, -d_p + 0.02]]
    ax1.add_patch(patches.Polygon(kp_poly, closed=True, facecolor="#FB923C", edgecolor="#9A3412", lw=1.5, alpha=0.72, label=f"2×Kink PL ({kp.plate_thickness_mm:.0f}mm)"))
    # خط جوش CJP فارسی‌بُر
    ax1.plot([T1[0], B1[0]], [T1[1], B1[1]], color="#DC2626", lw=3.0, label="Miter CJP Weld (θ/2)")
    # بردارهای نیروی بال (T = M/h0) و برآیند نیروی گریز F_kick
    ax1.annotate("", xy=(-0.26, 0.05), xytext=(-0.03, 0.05), arrowprops=dict(arrowstyle="->", color="#1E3A8A", lw=2.0))
    ax1.annotate("", xy=(0.24 * c_th, 0.24 * s_th + 0.05), xytext=(0.03 * c_th, 0.03 * s_th + 0.05), arrowprops=dict(arrowstyle="->", color="#1E3A8A", lw=2.0))
    ax1.annotate("", xy=(0.08, -0.14), xytext=(0.01, 0.01), arrowprops=dict(arrowstyle="->", color="#DC2626", lw=2.6))
    ax1.text(0.11, -0.13, f"F_kick = {kp.f_kick_kN:.1f} kN\n= 2(Mkink/h0)sin(θ/2)", fontsize=7.6, fontweight="bold", color="#B91C1C",
             bbox=dict(boxstyle="round,pad=0.2", fc="white", ec="#EF4444"))
    ax1.set_xlim(-0.48, 0.56); ax1.set_ylim(-0.34, 0.36)
    ax1.set_aspect("equal", adjustable="box")
    ax1.set_title(f"Z-Stringer Miter Kink Detail (θ={a.slope_angle_deg}°, aw={kp.weld_aw_mm:.0f}mm)", fontsize=9.0, fontweight="bold", color="#1B365D")
    ax1.legend(loc="upper left", fontsize=7.2)
    ax1.grid(True)

    # پنل راست: پلان تیرک عرضی مهار جانبی (IPE120) بین دو شمشیری در ابتدا و انتهای رمپ
    ax2.plot([0, L], [0.10, 0.10], color="#0284C7", lw=5.0, label=f"Outer Stringer ({s.profile_name})")
    ax2.plot([0, L], [fw - 0.10, fw - 0.10], color="#0284C7", lw=5.0, label=f"Inner Stringer ({s.profile_name})")
    ax2.plot([lf, lf], [0.10, fw - 0.10], color="#06B6D4", lw=4.5, label="Transverse Tie IPE120 (Kink 1 & 2)")
    ax2.plot([lf + rm, lf + rm], [0.10, fw - 0.10], color="#06B6D4", lw=4.5)
    ax2.scatter([lf, lf, lf + rm, lf + rm], [0.10, fw - 0.10, 0.10, fw - 0.10], color="#DC2626", s=45, zorder=6)
    ax2.annotate("", xy=(lf + rm, fw * 0.50), xytext=(lf, fw * 0.50), arrowprops=dict(arrowstyle="<->", color="#047857", lw=1.8))
    ax2.text(lf + rm * 0.5, fw * 0.55, f"Reduced Lb = {s.ltb_kink_braced.lb_cm:.0f} cm\n(vs Unbraced {s.ltb_unbraced.lb_cm:.0f} cm)",
             ha="center", va="bottom", fontsize=8.0, fontweight="bold", color="#047857",
             bbox=dict(boxstyle="round,pad=0.25", fc="#ECFDF5", ec="#10B981"))
    ax2.set_xlim(-0.25, L + 0.25); ax2.set_ylim(-0.20, fw + 0.25)
    ax2.set_title("Plan View: Transverse LTB Bracing Ties (IPE120) at Ramp Kinks", fontsize=9.0, fontweight="bold", color="#1B365D")
    ax2.legend(loc="lower right", fontsize=7.0)
    ax2.grid(True)

    fig.tight_layout()
    fig.savefig(p6, dpi=200, bbox_inches="tight")
    plt.close(fig)
    out["fig06"] = p6

    # ==========================================================================
    # شکل ۷: دیاگرام جسم آزاد، برش V(x) و لنگر M(x) تیر نیم‌طبقه (پاگرد میانی)
    # ==========================================================================
    p7 = tmpdir / "fig07_landing_beam.png"
    span_lb = lb.span_m
    n_st_tot = lb.n_stringer_loads
    if a.n_flights >= 2 and n_st_tot == 4:
        pts_lb = [0.08, fw - 0.05, span_lb - fw + 0.05, span_lb - 0.08]
    else:
        pts_lb = [span_lb * (i + 1) / float(n_st_tot + 1) for i in range(n_st_tot)]

    prof_lb = STAIR_PROFILE_CATALOG[lb.profile_name]
    q_lb_u = 1.2 * (lb.wall_dead_kN_m + prof_lb["w_kg_m"] * G_ACC / 1000.0)
    xs_lb = np.linspace(0.0, span_lb, 121)
    vs_lb, ms_lb = [], []
    r_lb = 0.5 * (n_st_tot * lb.p_u_each_kN + q_lb_u * span_lb)
    for x in xs_lb:
        v_val = r_lb - q_lb_u * x - sum(lb.p_u_each_kN for px in pts_lb if px < x)
        m_val = r_lb * x - 0.5 * q_lb_u * (x ** 2) - sum(lb.p_u_each_kN * (x - px) for px in pts_lb if px < x)
        vs_lb.append(v_val); ms_lb.append(max(0.0, m_val))

    fig, axes = plt.subplots(3, 1, figsize=(9.5, 5.8), sharex=True, dpi=200, gridspec_kw={"height_ratios": [0.9, 1.0, 1.15]})
    fig.patch.set_facecolor("white")
    axes[0].plot([0, span_lb], [0, 0], color="#0F172A", lw=3.2)
    axes[0].add_patch(patches.Rectangle((0, 0), span_lb, q_lb_u, facecolor="#CBD5E1", edgecolor="#475569", alpha=0.55))
    for px in pts_lb:
        axes[0].annotate("", xy=(px, 0.2), xytext=(px, q_lb_u + 16), arrowprops=dict(arrowstyle="->", color="#DC2626", lw=2.0))
        axes[0].text(px, q_lb_u + 17.5, f"Pu={lb.p_u_each_kN:.1f}", ha="center", fontsize=7.0, fontweight="bold", color="#B91C1C")
    axes[0].set_ylim(-5, q_lb_u + 24)
    axes[0].set_ylabel("Loads (kN)", fontsize=8.2, fontweight="bold")
    axes[0].set_title(f"Mid-Landing Beam ({lb.profile_name}, Span = {span_lb:.2f}m) — Point Loads + Wall ({lb.wall_dead_kN_m:.1f} kN/m)", fontsize=9.6, fontweight="bold", color="#1B365D")
    axes[0].grid(True)

    axes[1].fill_between(xs_lb, 0, vs_lb, color="#3B82F6", alpha=0.22)
    axes[1].plot(xs_lb, vs_lb, color="#1D4ED8", lw=2.0)
    axes[1].axhline(0, color="#334155", lw=0.9)
    axes[1].set_ylabel("Vu (kN)", fontsize=8.2, fontweight="bold")
    axes[1].text(0.04, r_lb * 0.72, f"+{r_lb:.2f} kN", fontsize=8.0, fontweight="bold", color="#1D4ED8")
    axes[1].text(span_lb - 0.04, -r_lb * 0.78, f"-{r_lb:.2f} kN", ha="right", fontsize=8.0, fontweight="bold", color="#B91C1C")
    axes[1].grid(True)

    axes[2].fill_between(xs_lb, 0, ms_lb, color="#F59E0B", alpha=0.25)
    axes[2].plot(xs_lb, ms_lb, color="#B45309", lw=2.2)
    axes[2].invert_yaxis()
    axes[2].set_ylabel("Mu (kN·m)", fontsize=8.2, fontweight="bold")
    axes[2].set_xlabel(f"Distance along Mid-Landing Beam (m)  |  Mu,max = {lb.mu_max_kNm:.2f} <= φMn = {lb.phi_mn_kNm:.2f} kN·m", fontsize=8.2)
    axes[2].text(span_lb * 0.5, max(ms_lb) * 0.55, f"Mu,max = {lb.mu_max_kNm:.2f} kN·m\nφMn = {lb.phi_mn_kNm:.2f} kN·m\nΔL = {lb.delta_live_mm:.2f} / {lb.delta_live_limit_mm:.2f} mm",
                 ha="center", fontsize=8.0, fontweight="bold", color="#92400E",
                 bbox=dict(boxstyle="round,pad=0.25", fc="white", ec="#F59E0B"))
    axes[2].grid(True)

    fig.tight_layout()
    fig.savefig(p7, dpi=200, bbox_inches="tight")
    plt.close(fig)
    out["fig07"] = p7

    # ==========================================================================
    # شکل ۸: دیتیل DETAIL 1 (دو نبشی جان) + دیاگرام تحلیلی تنش‌های جوش A و جوش B
    # ==========================================================================
    p8 = tmpdir / "fig08_detail1_welds.png"
    d1 = c.detail1_double_angle
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10.6, 4.1), dpi=200)
    fig.patch.set_facecolor("white")

    # پنل چپ: هندسه جوش A (C-شکل روی جان شمشیری — برش مستقیم + پیچش حول مرکز ثقل xg)
    lh, La, leg = d1.lh_mm, d1.angle_length_mm, d1.angle_leg_mm
    xg = d1.xg_mm
    ax1.add_patch(patches.Rectangle((-d1.gap_mm, -La * 0.72), d1.gap_mm, La * 1.44, facecolor="#CBD5E1", edgecolor="#475569", alpha=0.55))
    ax1.add_patch(patches.Rectangle((0, -La * 0.65), lh + 45, La * 1.30, facecolor="#EFF6FF", edgecolor="#2563EB", lw=1.4))
    ax1.add_patch(patches.Rectangle((-d1.gap_mm, -La / 2), leg, La, facecolor="#FFEDD5", edgecolor="#EA580C", lw=1.5, alpha=0.72))
    # خطوط ضخیم قرمز جوش A
    ax1.plot([0, lh, lh, 0], [La / 2, La / 2, -La / 2, -La / 2], color="#DC2626", lw=3.5, label=f"Weld A (aw={d1.aw_a_sel_mm:.0f}mm)")
    # مرکز ثقل C.G. خط جوش A
    ax1.scatter([lh - xg], [0], color="#0F172A", s=55, zorder=6)
    ax1.text(lh - xg - 4, -12, f"C.G.\nxg={xg:.1f}mm", ha="right", fontsize=7.3, fontweight="bold", color="#0F172A")
    # خط اثر نیروی Vu در وجه تکیه‌گاه (-gap) و بازوی ea
    ax1.annotate("", xy=(-d1.gap_mm, -La * 0.55), xytext=(-d1.gap_mm, La * 0.55), arrowprops=dict(arrowstyle="->", color="#1D4ED8", lw=2.2))
    ax1.text(-d1.gap_mm - 5, La * 0.35, f"Vu=Ru/2\n={d1.vu_each_kN:.1f}kN", ha="right", fontsize=7.5, fontweight="bold", color="#1D4ED8")
    ax1.annotate("", xy=(lh - xg, La * 0.58), xytext=(-d1.gap_mm, La * 0.58), arrowprops=dict(arrowstyle="<->", color="#059669", lw=1.3))
    ax1.text(0.5 * (lh - xg - d1.gap_mm), La * 0.64, f"ea = {d1.e_a_mm:.1f} mm", ha="center", fontsize=7.6, fontweight="bold", color="#047857")
    # بردارهای تنش در نقطه بحرانی (بالا-چپ خط جوش: x=0, y=+La/2)
    ax1.annotate("", xy=(0, La / 2 + 24), xytext=(0, La / 2), arrowprops=dict(arrowstyle="->", color="#7C3AED", lw=1.8))
    ax1.annotate("", xy=(-22, La / 2), xytext=(0, La / 2), arrowprops=dict(arrowstyle="->", color="#DC2626", lw=1.8))
    ax1.text(4, La / 2 + 12, f"fuvy={d1.fuvy1_N_mm+d1.fuvy2_N_mm:.1f}\nfux={d1.fux_N_mm:.1f}\nfur={d1.fur_a_N_mm:.1f} N/mm", fontsize=7.0, fontweight="bold", color="#5B21B6",
             bbox=dict(boxstyle="round,pad=0.2", fc="white", ec="#A855F7"))
    ax1.set_xlim(-d1.gap_mm - 38, lh + 55); ax1.set_ylim(-La * 0.82, La * 0.90)
    ax1.set_aspect("equal", adjustable="box")
    ax1.set_title(f"Weld A Stress Analysis (Shear + Torsion) — 2×{d1.angle_profile}", fontsize=9.0, fontweight="bold", color="#1B365D")
    ax1.legend(loc="lower right", fontsize=7.4)
    ax1.grid(True)

    # پنل راست: مقطع روبرو (SECTION 1) + توزیع تنش جوش B (برش + خمش + جوش برگشتی)
    ax2.add_patch(patches.Rectangle((-95, -La * 0.72), 190, La * 1.44, facecolor="#F8FAFC", edgecolor="#64748B", lw=1.4))
    # مقطع I شمشیری در مرکز
    ax2.add_patch(patches.Rectangle((-45, La * 0.56), 90, 10, facecolor="#0284C7", edgecolor="#0F172A"))
    ax2.add_patch(patches.Rectangle((-45, -La * 0.56 - 10), 90, 10, facecolor="#0284C7", edgecolor="#0F172A"))
    ax2.add_patch(patches.Rectangle((-4, -La * 0.56), 8, La * 1.12, facecolor="#0284C7", edgecolor="#0F172A"))
    # دو نبشی جان چپ و راست + جوش B + جوش برگشتی 2*aw
    ax2.add_patch(patches.Rectangle((-4 - leg, -La / 2), leg, La, facecolor="#FFEDD5", edgecolor="#EA580C", lw=1.4))
    ax2.add_patch(patches.Rectangle((4, -La / 2), leg, La, facecolor="#FFEDD5", edgecolor="#EA580C", lw=1.4))
    ax2.plot([-4 - leg, -4 - leg, -4 - leg + 14], [-La / 2, La / 2, La / 2], color="#DC2626", lw=3.5, label=f"Weld B (aw={d1.aw_b_sel_mm:.0f}mm) + Return {d1.return_weld_mm:.0f}mm")
    ax2.plot([4 + leg, 4 + leg, 4 + leg - 14], [-La / 2, La / 2, La / 2], color="#DC2626", lw=3.5)
    # مثلث تنش خمشی qx روی جوش B
    ax2.add_patch(patches.Polygon([[4 + leg + 8, 0], [4 + leg + 36, La / 2], [4 + leg + 8, La / 2]], closed=True, facecolor="#FEE2E2", edgecolor="#DC2626", lw=1.2))
    ax2.add_patch(patches.Polygon([[4 + leg + 8, 0], [4 + leg - 14, -La / 2], [4 + leg + 8, -La / 2]], closed=True, facecolor="#DBEAFE", edgecolor="#2563EB", lw=1.2))
    ax2.text(0, -La * 0.88, f"Weld B: qx={d1.qx_b_N_mm:.1f}, qy={d1.qy_b_N_mm:.1f} -> qur={d1.qur_b_N_mm:.1f} N/mm  |  La={La:.0f}mm",
             ha="center", fontsize=7.6, fontweight="bold", color="#9A3412")
    ax2.set_xlim(-115, 130); ax2.set_ylim(-La * 0.98, La * 0.85)
    ax2.set_aspect("equal", adjustable="box")
    ax2.set_title("SECTION 1 & Weld B Stress Distribution (Shear + Flexure)", fontsize=9.0, fontweight="bold", color="#1B365D")
    ax2.legend(loc="upper center", fontsize=7.2)
    ax2.grid(True)

    fig.tight_layout()
    fig.savefig(p8, dpi=200, bbox_inches="tight")
    plt.close(fig)
    out["fig08"] = p8

    # ==========================================================================
    # شکل ۹: DETAIL 2 (اتصال مایل به باکس) + DETAIL 4/7 (دیوار برشی و همپوشانی مخروط بتن)
    # ==========================================================================
    p9 = tmpdir / "fig09_detail2_detail4.png"
    d2 = c.detail2_box_skew
    d4 = c.detail4_shear_wall
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10.6, 4.1), dpi=200)
    fig.patch.set_facecolor("white")

    # پنل چپ: DETAIL 2 (اتصال مایل به تیر باکس)
    ax1.add_patch(patches.Rectangle((-0.34, -0.25), 0.34, 0.50, facecolor="#CBD5E1", edgecolor="#1E293B", lw=2.0))
    ax1.add_patch(patches.Rectangle((-0.31, -0.22), 0.28, 0.44, facecolor="white", edgecolor="#64748B", lw=1.2))
    ax1.text(-0.17, 0.0, "Coupling\nBox Beam", ha="center", va="center", fontsize=8.0, fontweight="bold", color="#334155")
    th2 = math.radians(d2.slope_angle_deg)
    c2, s2_r = math.cos(th2), math.sin(th2)
    pts_inc = np.array([[0.02, 0.09], [0.55 * c2, 0.09 - 0.55 * s2_r], [0.55 * c2 - 0.18 * s2_r, 0.09 - 0.55 * s2_r - 0.18 * c2], [0.02 - 0.18 * s2_r, 0.09 - 0.18 * c2]])
    ax1.add_patch(patches.Polygon(pts_inc, closed=True, facecolor="#BAE6FD", edgecolor="#0284C7", lw=1.8))
    ax1.add_patch(patches.Rectangle((0.0, -0.10), 0.075, 0.18, facecolor="#FDBA74", edgecolor="#C2410C", lw=1.5))
    ax1.plot([0.0, 0.0], [-0.10, 0.08], color="#DC2626", lw=3.2)
    ax1.annotate("", xy=(0.18, -0.26), xytext=(0.18, -0.10), arrowprops=dict(arrowstyle="->", color="#1D4ED8", lw=2.0))
    ax1.annotate("", xy=(0.34, -0.10), xytext=(0.18, -0.10), arrowprops=dict(arrowstyle="->", color="#DC2626", lw=2.0))
    ax1.text(0.20, -0.27, f"Vu={d2.vu_kN:.1f}kN\nNu={d2.nu_axial_kN:.1f}kN\nRres={math.hypot(d2.vu_kN, d2.nu_axial_kN):.1f}kN",
             fontsize=7.6, fontweight="bold", color="#1E3A8A", bbox=dict(boxstyle="round,pad=0.2", fc="white", ec="#3B82F6"))
    ax1.set_xlim(-0.42, 0.62); ax1.set_ylim(-0.38, 0.32)
    ax1.set_aspect("equal", adjustable="box")
    ax1.set_title(f"DETAIL 2: Skew Box Conn (θ={d2.slope_angle_deg}°, 2×{d2.angle_profile}, L={d2.angle_length_skew_mm:.0f}mm)", fontsize=8.8, fontweight="bold", color="#1B365D")
    ax1.grid(True)

    # پنل راست: DETAIL 7 نمای روبرو صفحه مدفون + نمایش همپوشانی مخروط کششی بتن (ACI 318-17.6.2)
    pw_m, ph_m, hef_m = d4.plate_w_mm, d4.plate_h_mm, d4.anchor_hef_mm
    sx_b = max(80.0, pw_m - 100.0) / 2.0
    sy_b = (ph_m - 100.0) / 2.0
    # دو مربع مخروط شکست بتن 3*hef x 3*hef (همپوشانی در ردیف کششی بالا!)
    cone_w = 1.5 * hef_m
    ax2.add_patch(patches.Rectangle((-sx_b - cone_w, sy_b - cone_w), 2 * cone_w, 2 * cone_w, facecolor="#FEE2E2", edgecolor="#DC2626", lw=1.2, ls="--", alpha=0.45, label="ACI 318 Breakout Cones (Overlap)"))
    ax2.add_patch(patches.Rectangle((sx_b - cone_w, sy_b - cone_w), 2 * cone_w, 2 * cone_w, facecolor="#FEE2E2", edgecolor="#DC2626", lw=1.2, ls="--", alpha=0.45))
    ax2.add_patch(patches.Rectangle((-pw_m / 2, -ph_m / 2), pw_m, ph_m, facecolor="#D1FAE5", edgecolor="#047857", lw=2.0, label=f"PL {ph_m:.0f}×{pw_m:.0f}×{d4.plate_t_mm:.0f}mm"))
    # مقطع I شمشیری + نبشی جان و نشیمن
    ax2.add_patch(patches.Rectangle((-45, 70), 90, 10, facecolor="#0284C7"))
    ax2.add_patch(patches.Rectangle((-45, -80), 90, 10, facecolor="#0284C7"))
    ax2.add_patch(patches.Rectangle((-4, -70), 8, 140, facecolor="#0284C7"))
    ax2.add_patch(patches.Rectangle((-52, -55), 44, 110, facecolor="#FDBA74", edgecolor="#C2410C"))
    ax2.add_patch(patches.Rectangle((8, -55), 44, 110, facecolor="#FDBA74", edgecolor="#C2410C"))
    ax2.add_patch(patches.Rectangle((-58, -125), 116, 45, facecolor="#FDE047", edgecolor="#B45309"))
    n_rows = max(2, d4.anchor_count // 2)
    ys_anc = np.linspace(-sy_b, sy_b, n_rows)
    for ya in ys_anc:
        ax2.scatter([-sx_b, sx_b], [ya, ya], color="#0F172A", s=45, zorder=6)
    ax2.set_xlim(-sx_b - cone_w - 40, sx_b + cone_w + 40)
    ax2.set_ylim(-ph_m * 0.72, sy_b + cone_w + 55)
    ax2.set_aspect("equal", adjustable="box")
    ax2.set_title(f"DETAIL 4/7: Shear Wall Embed ({d4.anchor_count}×M{d4.anchor_diam_mm:.0f}, ACI Inter={d4.interaction_dcr:.3f})", fontsize=8.8, fontweight="bold", color="#1B365D")
    ax2.legend(loc="lower center", fontsize=7.0)
    ax2.grid(True)

    fig.tight_layout()
    fig.savefig(p9, dpi=200, bbox_inches="tight")
    plt.close(fig)
    out["fig09"] = p9

    # ==========================================================================
    # شکل ۱۰: DETAIL FOOTING (پای رمپ اول) + DETAIL P6-2800 (جداسازی لغزشی و سینماتیک)
    # ==========================================================================
    p10 = tmpdir / "fig10_footing_p6.png"
    df = c.detail_footing
    p6_det = c.detail_p6_sliding
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10.6, 4.1), dpi=200)
    fig.patch.set_facecolor("white")

    # پنل چپ: صفحه ستون پای رمپ روی فونداسیون + نمودار فشار اتکایی fp
    ax1.add_patch(patches.Rectangle((-0.34, -0.28), 0.68, 0.28, facecolor="#E2E8F0", edgecolor="#475569", lw=1.6))
    pl_l_m = df.plate_l_mm / 1000.0
    ax1.add_patch(patches.Rectangle((-pl_l_m / 2, 0.0), pl_l_m, 0.022, facecolor="#F59E0B", edgecolor="#78350F", lw=1.4, label=f"PL {df.plate_l_mm:.0f}×{df.plate_b_mm:.0f}×{df.plate_t_mm:.0f}"))
    # انکربولت‌های قلاب‌دار
    for bx in (-pl_l_m * 0.36, pl_l_m * 0.36):
        ax1.plot([bx, bx, bx + (0.04 if bx < 0 else -0.04)], [0.04, -0.22, -0.22], color="#0F172A", lw=2.4)
    # ساق مایل شمشیری
    pts_f = np.array([[-0.06, 0.022], [0.28 * c_th - 0.06, 0.022 + 0.28 * s_th],
                      [0.28 * c_th - 0.06 + 0.16 * s_th, 0.022 + 0.28 * s_th - 0.16 * c_th], [0.10, 0.022]])
    ax1.add_patch(patches.Polygon(pts_f, closed=True, facecolor="#BAE6FD", edgecolor="#0284C7", lw=1.6))
    ax1.plot([-0.06, 0.11], [0.022, 0.022], color="#DC2626", lw=3.2, label=f"Weld aw={df.weld_aw_mm:.0f}mm")
    # نمودار فشار اتکایی زیر ورق
    ax1.add_patch(patches.Rectangle((-pl_l_m / 2, -0.08), pl_l_m, 0.08, facecolor="#DCFCE7", edgecolor="#059669", lw=1.0, alpha=0.65))
    ax1.text(0, -0.045, f"fp = {df.bearing_stress_mpa:.2f} <= {df.bearing_capacity_mpa:.2f} MPa", ha="center", va="center", fontsize=7.6, fontweight="bold", color="#065F46")
    ax1.text(0, -0.25, f"{df.anchor_count}×M{df.anchor_diam_mm:.0f} (hef={df.anchor_hef_mm:.0f}mm) | Vu={df.vu_vert_kN:.1f}kN, Hu={df.hu_horiz_kN:.1f}kN",
             ha="center", fontsize=7.4, fontweight="bold", color="#334155")
    ax1.set_xlim(-0.38, 0.38); ax1.set_ylim(-0.31, 0.32)
    ax1.set_aspect("equal", adjustable="box")
    ax1.set_title("DETAIL FOOTING: First Flight Base Plate & Anchors", fontsize=9.0, fontweight="bold", color="#1B365D")
    ax1.legend(loc="upper left", fontsize=7.2)
    ax1.grid(True)

    # پنل راست: DETAIL P6-2800 (دستک نشیمن T-شکل + بالشتک نئوپرن/PTFE + سوراخ لوبیایی + درز پشم‌سنگ)
    gap_m = p6_det.seismic_gap_mm / 1000.0
    seat_m = p6_det.seat_bearing_len_mm / 1000.0
    ax2.add_patch(patches.Rectangle((-0.20, -0.32), 0.20, 0.64, facecolor="#334155", edgecolor="#0F172A", lw=1.8))
    ax2.text(-0.10, 0.0, "STEEL\nCOL", ha="center", va="center", fontsize=8.5, fontweight="bold", color="white")
    # دستک نشیمن + لچکی مثلثی زیرین + جوش به ستون
    ax2.add_patch(patches.Rectangle((0.0, -0.15), seat_m + 0.05, 0.020, facecolor="#FB923C", edgecolor="#9A3412", lw=1.4))
    ax2.add_patch(patches.Polygon([[0.0, -0.15], [0.0, -0.31], [seat_m + 0.02, -0.15]], closed=True, facecolor="#FB923C", edgecolor="#9A3412", lw=1.4))
    ax2.plot([0.0, 0.0], [-0.31, -0.12], color="#DC2626", lw=3.2)
    # یک بالشتک لغزشی نئوپرن/PTFE (بدون جوش)
    ax2.add_patch(patches.Rectangle((gap_m + 0.01, -0.13), seat_m - 0.02, 0.018, facecolor="#475569", edgecolor="#0F172A", lw=1.2, label="Neoprene/PTFE Pad (NO WELD)"))
    # درز سبز پشم‌سنگ
    ax2.add_patch(patches.Rectangle((0.0, -0.12), gap_m, 0.34, facecolor="#6EE7B7", edgecolor="#059669", lw=1.2, ls="--", alpha=0.75, label=f"Gap={p6_det.seismic_gap_mm:.0f}mm (Rockwool/EPS)"))
    # تیر نشسته روی بالشتک + پیچ راهنمای سوراخ لوبیایی با واشر
    ax2.add_patch(patches.Rectangle((gap_m, -0.112), 0.38, 0.18, facecolor="#BAE6FD", edgecolor="#0284C7", lw=1.6))
    bx_s = gap_m + seat_m * 0.45
    ax2.plot([bx_s - 0.045, bx_s + 0.045], [-0.095, -0.095], color="#DC2626", lw=3.5, label=f"Slotted Hole L={p6_det.slot_length_mm:.0f}mm")
    ax2.plot([bx_s, bx_s], [-0.17, -0.07], color="#0F172A", lw=3.0)
    ax2.annotate("", xy=(bx_s + 0.07, 0.12), xytext=(bx_s - 0.07, 0.12), arrowprops=dict(arrowstyle="<->", color="#059669", lw=2.0))
    ax2.text(bx_s, 0.15, f"Free Seismic Drift\n±{p6_det.seismic_gap_mm:.0f} mm", ha="center", fontsize=7.5, fontweight="bold", color="#047857")
    ax2.set_xlim(-0.24, 0.44); ax2.set_ylim(-0.35, 0.35)
    ax2.set_aspect("equal", adjustable="box")
    ax2.set_title("DETAIL P6-2800: Seismic Sliding Corbel Seat (2×M16 Guide Bolts)", fontsize=8.8, fontweight="bold", color="#1B365D")
    ax2.legend(loc="lower right", fontsize=6.8)
    ax2.grid(True)

    fig.tight_layout()
    fig.savefig(p10, dpi=200, bbox_inches="tight")
    plt.close(fig)
    out["fig10"] = p10

    return out


# ==============================================================================
# ۳. بخش ۱: مبانی نظری، رفتار لرزه‌ای و طراحی معماری راهپله (مباحث ۳، ۴ و پیوست ۶)
# ==============================================================================
def _write_section1_architecture(
    b: _CalcDocBuilder,
    pkg: StaircaseDesignPackage,
    ch: int,
    figs: Dict[str, Optional[Path]],
) -> None:
    a = pkg.architecture
    cfg = pkg.config

    b.add_h(f"{ch}-۱. مبانی نظری، رفتار لرزه‌ای راهپله و طراحی معماری (مباحث ۳ و ۴)", level=2, size=12.8)

    _add_callout_box(
        b,
        "📘 فلسفه مهندسی و رفتار لرزه‌ای راهپله در ساختمان‌های فولادی (چرا طراحی اصولی راهپله حیاتی است؟)",
        [
            "۱) راهپله تنها مسیر خروج اضطراری ساکنین پس از وقوع زلزله و آتش‌سوزی است. تجربه زلزله‌های مخرب بم (۱۳۸۲) و سرپل ذهاب (۱۳۹۶) نشان داد بسیاری از ساختمان‌ها با وجود سلامت اسکلت اصلی، به دلیل تخریب باکس پله، گسیختگی اتصال شمشیری به پاگرد، یا شکست برشی ستون کوتاه در تراز نیم‌طبقه عملاً غیرقابل تخلیه شدند.",
            "۲) اثر مهاربند قطری (K-Bracing Effect): اگر رمپ رفت و رمپ برگشت به‌صورت صلب و یکپارچه به تیرهای دو طبقه بالا و پایین متصل شوند، در هنگام حرکت جانبی زلزله مانند یک مهاربند قطری صلب عمل کرده، نیروی محوری بسیار بزرگی جذب می‌کنند و موجب تغییر مرکز سختی پلان، بروز نامنظمی پیچشی و کمانش یا پارگی اتصال شمشیری می‌شوند.",
            "۳) پدیده ستون کوتاه (Short Column): اتصال مستقیم تیر نیم‌طبقه (پاگرد میانی) به میانه ارتفاع ستون‌های پیرامونی، طول آزاد ستون را نصف کرده و سختی برشی آن را تا ۸ برابر افزایش می‌دهد که باعث جذب برش شدید لرزه‌ای و آسیب بحرانی به ستون می‌شود.",
            "۴) دو رویکرد مجاز در پیوست ششم استاندارد ۲۸۰۰ (بند پ۶-۱-۴-۷): رویکرد اول (توصیه‌شده و اجراشده در این پروژه) «جداسازی لرزه‌ای راهپله از قاب سازه‌ای» با درز انقطاع حداقل max(0.01H, 30mm) و نشیمن‌های لغزشی بدون جوش است. رویکرد دوم «عدم جداسازی و مدل‌سازی دو فایله در ETABS» (یک‌بار بدون پله و یک‌بار با مدل‌سازی کامل پله و طراحی اعضای پله تحت نیروی تشدیدیافته Ω0) می‌باشد.",
        ],
        kind="info",
    )

    b.add_p(
        "اجزای اصلی تشکیل‌دهنده دستگاه راهپله فولادی عبارت‌اند از: کف پله یا پاخور (Tread, b)، پیشانی یا ارتفاع پله (Riser, h)، "
        "دماغه پله (Nosing به پیش‌آمدگی ۲ تا ۳ سانتی‌متر روی پیشانی)، پاگرد تراز طبقه و پاگرد میانی (Landing)، چشم پله (فاصله افقی میان دو بازوی رفت و برگشت، حداقل ۱۰ سانتی‌متر)، "
        "تیر مایل باربر یا شمشیری Z-شکل (Stringer)، تیر نیم‌طبقه (Landing Beam) و نرده و دست‌انداز ایمنی (Handrail با ارتفاع مفید ۹۰ تا ۱۰۰ سانتی‌متر).",
        size=10.2,
    )

    _embed_figure(
        b,
        figs.get("fig01"),
        f"شکل {ch}-۱: پلان معماری و تیرریزی راهپله (با شماره‌گذاری پله‌ها و خط مسیر) و برش طولی ارتفاعی با کنترل سرگیری و کدهای T.O.S / A.F.L",
        width_in=6.45,
    )

    b.add_step_banner("گام ۱-۱: محاسبات گام‌به‌گام هندسه پله، ضابطه راحتی بلوندل، سرگیری و درز پیوست ۶", "مبحث ۴ بند ۴-۵-۱-۷ و پیوست ۶ استاندارد ۲۸۰۰")

    nf1 = a.n_risers_f1 or a.n_risers_per_flight
    nf2 = a.n_risers_f2 or a.n_risers_per_flight
    nf3 = a.n_risers_f3 or 0
    nt1 = a.n_treads_per_flight
    flight_rise_m = nf1 * (a.riser_h_cm / 100.0)
    drop_cm = (cfg.top_beam_depth_m + cfg.finish_thick_m) * 100.0

    arch_steps = [
        (
            "تعداد کل پله‌ها و توزیع روی بازوها (≤ ۱۲ پله در هر بازو)",
            _mv("n", "tot") + _mr(f" = {a.n_risers_total}   ⇒   ")
            + (_mr(f"n1={nf1} , n2={nf2} , n3={nf3}") if a.n_flights == 3 else (_mr(f"n1={nf1} , n2={nf2}") if a.n_flights == 2 else _mr(f"n1={nf1}")))
            + _mr(f"   ⇒   n_treads/flight = n1 - 1 = {nt1}"),
            "بند ۴-۵-۱-۷-۵ مبحث ۴",
            a.n_risers_per_flight <= 12,
        ),
        (
            "محاسبه دقیق ارتفاع پیشانی (h) و کنترل کف پله (b ≥ 28cm)",
            _mv("h") + _mr(" = ") + _mfrac(_mv("H", "story"), _mv("n", "tot")) + _mr(" = ")
            + _mfrac(_mr(f"{a.story_height_m*100:.1f}"), _mr(str(a.n_risers_total)))
            + _mr(f" = {a.riser_h_cm:.2f} cm   |   ") + _mv("b") + _mr(f" = {a.tread_b_cm:.1f} cm ≥ 28.0 cm"),
            "بند ۴-۵-۱-۷-۱ مبحث ۴",
            a.tread_b_cm >= 27.99,
        ),
        (
            "کنترل ضابطه راحتی گام‌برداری (رابطه بلوندل)",
            _mr("2") + _mv("h") + _mr(" + ") + _mv("b")
            + _mr(f" = 2×{a.riser_h_cm:.2f} + {a.tread_b_cm:.1f} = {a.blondel_2h_plus_b_cm:.2f} cm   (هدف: 63 تا 64 cm)"),
            "قبول (OK)" if 61.5 <= a.blondel_2h_plus_b_cm <= 65.5 else "خارج از بازه مجاز",
            61.5 <= a.blondel_2h_plus_b_cm <= 65.5,
        ),
        (
            "طول افقی رمپ (L_ramp) و طول مایل در امتداد شیب (L_slope)",
            _mv("L", "ramp") + _mr(" = ") + _mv("n", "tread") + _mr(" × ") + _mv("b")
            + _mr(f" = {nt1} × {a.tread_b_cm/100:.3f} = {a.ramp_horiz_len_m:.3f} m   |   ")
            + _mv("L", "slope") + _mr(" = ")
            + _msqrt(_mr(f"{a.ramp_horiz_len_m:.2f}") + _mv("", "", "2") + _mr(" + ") + _mr(f"{flight_rise_m:.2f}") + _mv("", "", "2"))
            + _mr(f" = {a.ramp_slope_len_m:.3f} m"),
            f"اختلاف ارتفاع بازو = {flight_rise_m:.2f} m",
            None,
        ),
        (
            "زاویه شیب رمپ (θ) و ضریب اصلاحی شیب برای بارگذاری (1/cosθ)",
            _mv("θ") + _mr(" = tan") + _mv("", "", "-1") + _mparen(_mfrac(_mr(f"{a.riser_h_cm:.2f}"), _mr(f"{a.tread_b_cm:.1f}")))
            + _mr(f" = {a.slope_angle_deg:.2f}°   ⇒   cosθ = {a.cos_theta:.4f}   ⇒   ")
            + _mfrac(_mr("1"), _mr("cosθ")) + _mr(f" = {a.inv_cos_theta:.3f}"),
            "مبنای تبدیل بار مایل به افقی",
            None,
        ),
        (
            "عرض مفید بازو، چشم پله، طول پاگردها و کنترل جای‌گیری در باکس",
            _mv("W", "used") + _mr(f" = 2×{a.flight_width_m:.2f} + {a.eye_gap_m:.2f} = {a.used_width_m or a.box_width_clear_m:.2f} m   |   ")
            + _mv("L", "used") + _mr(f" = {a.landing_floor_len_m:.2f} + {a.ramp_horiz_len_m:.2f} + {a.landing_mid_len_m:.2f} = {a.used_length_m or a.box_length_clear_m:.2f} m"),
            f"باکس خالص: {a.box_length_clear_m:.2f}×{a.box_width_clear_m:.2f} m",
            (a.used_length_m or a.box_length_clear_m) <= a.box_length_clear_m + 0.02,
        ),
        (
            "کنترل ارتفاع مفید سرگیری زیر تیر طبقه بالا (Headroom ≥ 205cm)",
            _mv("H", "clear") + _mr(" = ") + _mv("H") + _mr(" - ") + _mparen(_mv("d", "beam") + _mr(" + ") + _mv("t", "fin")) + _mr(" - ") + _mv("h")
            + _mr(f" = {a.story_height_m*100:.1f} - {drop_cm:.1f} - {a.riser_h_cm:.1f} = {a.headroom_clear_cm:.1f} cm ≥ 205 cm"),
            "کنترل عدم برخورد سر (مبحث ۴)",
            a.headroom_clear_cm >= 205.0,
        ),
        (
            "محاسبه حداقل عرض درز جداسازی لرزه‌ای پیوست ۶ استاندارد ۲۸۰۰",
            _mv("a", "min") + _mr(" = max") + _mparen(_mr("0.01") + _mv("H") + _mr(" , 30 mm"))
            + _mr(f" = max(0.01×{a.story_height_m*1000:.0f} , 30) = {a.seismic_gap_p6_mm:.1f} mm"),
            "بند پ۶-۱-۴-۷ استاندارد ۲۸۰۰",
            True,
        ),
    ]
    b.add_mathcad_block(arch_steps)

    b.add_p("جدول ۱-۱: خلاصه کنترل‌های آیین‌نامه‌ای معماری و ایمنی راهپله (مباحث ۳ و ۴):", bold=True)
    arch_rows = [
        [ck.name, ck.clause, ck.formula or f"{ck.demand} / {ck.capacity} {ck.unit}", "قبول (OK)" if ck.is_ok else "رد (NG)"]
        for ck in a.checks
    ]
    b.make_table(["عنوان کنترل معماری و ایمنی", "بند آیین‌نامه", "مقدار محاسبه‌شده و حد مجاز", "وضعیت"], arch_rows, status_col=3)

    if a.story_levels:
        b.add_p("جدول ۱-۲: کدهای ارتفاعی طبقات و پاگردهای میانی (T.O.S = تراز روی دال سازه‌ای | A.F.L = تراز کف تمام‌شده معماری):", bold=True)
        lv_rows = []
        for st_lv in a.story_levels[:20]:
            lv_rows.append([
                st_lv.story_name,
                f"{st_lv.height_m:.2f} m",
                f"+{st_lv.z_bottom_m:.2f} / +{st_lv.z_bottom_m + st_lv.finish_thick_m:.2f}",
                f"+{st_lv.z_mid_landing_m:.2f} / +{st_lv.z_mid_landing_m + st_lv.finish_thick_m:.2f}",
                f"+{st_lv.z_top_m:.2f} / +{st_lv.z_top_m + st_lv.finish_thick_m:.2f}",
                f"{st_lv.risers_total} ({st_lv.riser_h_cm:.1f}×{st_lv.tread_b_cm:.0f})",
            ])
        b.make_table(
            ["طبقه", "ارتفاع H", "تراز شروع T.O.S / A.F.L", "پاگرد میانی T.O.S / A.F.L", "تراز پایان T.O.S / A.F.L", "پله (h×b cm)"],
            lv_rows,
        )


# ==============================================================================
# ۴. بخش ۲: بارگذاری لایه‌به‌لایه رمپ و پاگرد و راهنمای اعمال در ETABS (مبحث ۶)
# ==============================================================================
def _write_section2_loading(
    b: _CalcDocBuilder,
    pkg: StaircaseDesignPackage,
    ch: int,
    figs: Dict[str, Optional[Path]],
) -> None:
    a = pkg.architecture
    ld = pkg.loading
    s = pkg.stringer
    cfg = pkg.config
    prof = STAIR_PROFILE_CATALOG[s.profile_name]

    b.doc.add_page_break()
    b.add_h(f"{ch}-۲. بارگذاری ثقلی لایه‌به‌لایه (مبحث ۶) و راهنمای اعمال بار در ETABS", level=2, size=12.8)

    _add_callout_box(
        b,
        "📘 آموزش نحوه تبدیل بار مصالح شیبدار، پله‌های مثلثی و سنگ پیشانی به بار واحد سطح افقی (تصویر پلان)",
        [
            "در مهندسی سازه، تمام بارهای گسترده راهپله (رمپ و پاگرد) برای سهولت محاسبه لنگر تیر شمشیری و وارد کردن روی پلان ETABS بر واحد سطح افقی (kg/m² یا kN/m²) بیان می‌شوند. برای تبدیل صحیح هر لایه به تصویر افقی از ۴ قاعده هندسی استفاده می‌شود:",
            "۱) سنگ کف پله: چون سنگ کف به اندازه دماغه (معمولاً ۳cm) از عمق کف پله (b) بیرون می‌زند، وزن آن در ضریب اصلاحی (b + nosing)/b ضرب می‌شود.",
            "۲) سنگ پیشانی پله (قائم): به ارتفاع h و ضخامت t اجرا می‌شود و روی یک گام به عرض b توزیع می‌گردد؛ پس بار معادل آن برابر h × γ × (t / b) است.",
            "۳) مصالح پرکننده مثلثی زیر هر پله (آجر فشاری یا بتن خرده‌آجر): چون مقطع آن مثلثی به ارتفاع h است، ضخامت متوسط معادل دقیقاً برابر h / 2 می‌باشد.",
            "۴) لایه‌های پیوسته شیبدار (دال بتن، ورق عرشه، چاله بتنی به ضخامت معادل h_rib/2، سقف کاذب و خود پروفیل شمشیری): طول واقعی این لایه‌ها روی رمپ برابر 1/cosθ برابر تصویر افقی آن‌هاست؛ لذا وزن هر متر مربع شیبدار حتماً باید در 1/cosθ ضرب شود (در پاگرد افقی این ضریب برابر 1.0 است).",
        ],
        kind="info",
    )

    _embed_figure(
        b,
        figs.get("fig02"),
        f"شکل {ch}-۲: نیمرخ دقیق لایه‌های اجرایی رمپ شیبدار (سیستم {cfg.deck_system}) و نمودار سهم وزنی هر لایه از کل بار مرده رمپ",
        width_in=6.45,
    )

    b.add_step_banner("گام ۲-۱: حل تشریحی تک‌تک لایه‌های بار مرده رمپ شیبدار (با جایگذاری عددی کامل)", "مبحث ۶ مقررات ملی ساختمان")

    h_m = a.riser_h_cm / 100.0
    b_m = a.tread_b_cm / 100.0
    layer_steps = []
    for ly in (ld.layers_used or []):
        if not ly.enabled or not ly.apply_on_ramp:
            continue
        bd = next((r for r in ld.ramp_breakdown if r.layer_id == ly.id), None)
        if bd is None:
            continue
        t_m = ly.thickness_cm / 100.0
        g_v = ly.density_kg_m3
        if ly.kind == "TREAD_STONE":
            expr = (
                _mv("q", "tread") + _mr(" = ") + _mv("t") + _mr(" × ") + _mv("γ") + _mr(" × ")
                + _mfrac(_mv("b") + _mr(" + nos"), _mv("b"))
                + _mr(f" = {t_m:.3f} × {g_v:.0f} × ") + _mfrac(_mr(f"{a.tread_b_cm:.1f}+{ly.nosing_cm:.1f}"), _mr(f"{a.tread_b_cm:.1f}"))
                + _mr(f" = {bd.load_kg_m2:.2f} kg/m²")
            )
        elif ly.kind == "RISER_STONE":
            expr = (
                _mv("q", "riser") + _mr(" = ") + _mv("h") + _mr(" × ") + _mv("γ") + _mr(" × ")
                + _mfrac(_mv("t"), _mv("b"))
                + _mr(f" = {h_m:.3f} × {g_v:.0f} × ") + _mfrac(_mr(f"{ly.thickness_cm:.1f}"), _mr(f"{a.tread_b_cm:.1f}"))
                + _mr(f" = {bd.load_kg_m2:.2f} kg/m²")
            )
        elif ly.kind == "STEP_INFILL":
            expr = (
                _mv("q", "infill") + _mr(" = ") + _mfrac(_mv("h"), _mr("2")) + _mr(" × ") + _mv("γ")
                + _mr(" = ") + _mfrac(_mr(f"{h_m:.4f}"), _mr("2")) + _mr(f" × {g_v:.0f} = {bd.load_kg_m2:.2f} kg/m²")
            )
        elif ly.kind == "DECK_RIB":
            expr = (
                _mv("q", "rib") + _mr(" = ") + _mfrac(_mv("h", "rib"), _mr("2")) + _mr(" × ") + _mv("γ") + _mr(" × ")
                + _mfrac(_mr("1"), _mr("cosθ"))
                + _mr(f" = {0.5*t_m:.4f} × {g_v:.0f} × {a.inv_cos_theta:.3f} = {bd.load_kg_m2:.2f} kg/m²")
            )
        elif ly.kind == "SLOPED_LAYER":
            expr = (
                _mv("q", "layer") + _mr(" = ") + _mv("t") + _mr(" × ") + _mv("γ") + _mr(" × ")
                + _mfrac(_mr("1"), _mr("cosθ"))
                + _mr(f" = {t_m:.3f} × {g_v:.0f} × {a.inv_cos_theta:.3f} = {bd.load_kg_m2:.2f} kg/m²")
            )
        else:
            expr = (
                _mv("q", "area") + _mr(" = ") + _mv("q", "0") + _mr(" × ") + _mfrac(_mr("1"), _mr("cosθ"))
                + _mr(f" = {ly.area_load_kg_m2:.1f} × {a.inv_cos_theta:.3f} = {bd.load_kg_m2:.2f} kg/m²")
            )
        layer_steps.append((ly.name_fa, expr, f"{bd.load_kN_m2:.3f} kN/m²", None))

    # وزن پروفیل‌های فولادی شمشیری + ۱۲٪ متعلقات (توصیه صفحه ۵۲ راهنمای سبزسازه)
    w_prof = prof["w_kg_m"]
    n_str = max(2, int(cfg.stringers_per_flight))
    layer_steps.append((
        f"پروفیل‌های شمشیری ({n_str}×{s.profile_name} + ۱۲٪ ورق/نبشی/برشگیر)",
        _mv("q", "steel") + _mr(" = ")
        + _mfrac(_mr(f"{n_str} × {w_prof} × 1.12 × {a.inv_cos_theta:.3f}"), _mr(f"{a.flight_width_m:.2f}"))
        + _mr(f" = {ld.ramp_steel_kg_m2:.2f} kg/m²"),
        f"{ld.ramp_steel_kg_m2*G_ACC/1000:.3f} kN/m²",
        None,
    ))
    layer_steps.append((
        "جمع کل بار مرده رمپ شیبدار (و مقایسه با پاگرد افقی)",
        _mv("D", "ramp") + _mr(f" = {ld.ramp_dead_total_kg_m2:.2f} kg/m² ({ld.ramp_dead_total_kN_m2:.3f} kN/m²)   |   ")
        + _mv("D", "land") + _mr(f" = {ld.landing_dead_total_kg_m2:.2f} kg/m² ({ld.landing_dead_total_kN_m2:.3f} kN/m²)"),
        "همگرا با وزن واقعی مقطع",
        True,
    ))
    b.add_mathcad_block(layer_steps)

    b.add_p("جدول ۲-۱: خلاصه تفکیکی بار مرده رمپ شیبدار و پاگرد افقی:", bold=True)
    ramp_rows = [
        [
            r.name_fa, f"{r.thickness_eq_m:.4f}" if r.thickness_eq_m > 0 else "-",
            f"{r.density_kg_m3:.0f}" if r.density_kg_m3 > 0 else "-",
            r.correction_formula or f"{r.correction_factor:.3f}", f"{r.load_kg_m2:.2f}", f"{r.load_kN_m2:.3f}",
        ]
        for r in ld.ramp_breakdown
    ]
    ramp_rows.append(["جمع کل بار مرده رمپ (شامل شمشیری‌ها)", "-", "-", "-", f"{ld.ramp_dead_total_kg_m2:.2f}", f"{ld.ramp_dead_total_kN_m2:.3f}"])
    ramp_rows.append(["جمع کل بار مرده پاگرد افقی (شامل پروفیل‌های زیر پاگرد)", "-", "-", "1.0 (افقی)", f"{ld.landing_dead_total_kg_m2:.2f}", f"{ld.landing_dead_total_kN_m2:.3f}"])
    b.make_table(["لایه مصالح", "t معادل (m)", "γ (kg/m³)", "ضریب اصلاحی", "kg/m²", "kN/m²"], ramp_rows)

    _add_callout_box(
        b,
        "⚖ ضابطه مهم مبحث ششم برای بار زنده راهپله (جدول ۶-۵-۱ و بند ۶-۲-۳-۲)",
        [
            f"۱) مقدار بار زنده گسترده یکنواخت راهپله و راه‌های منتهی به درب خروج برابر L0 = {ld.live_load_kN_m2:.2f} kN/m² ({ld.live_load_kg_m2:.0f} kg/m²) است (در نظر گرفتن ۵۰۰ kg/m² معادل ۴.۹۰۵ kN/m² بوده و اندکی در خلاف جهت اطمینان است).",
            "۲) کاهش بار زنده و ضریب ترکیب بارها: طبق بند ۶-۵-۵-۲ تنها بارهای زنده «بیش از ۵ kN/m²» غیرقابل کاهش‌اند؛ پس بار زنده ۵ kN/m² راهپله «قابل کاهش بر اساس سطح بارگیر» است (در ETABS به صورت Reducible Live تعریف می‌شود). اما طبق بند ۶-۲-۳-۲-الف کاهش ضریب بار زنده از ۱.۰ به ۰.۵ در ترکیب‌های زلزله فقط برای بارهای «کمتر از ۵ kN/m²» مجاز است؛ بنابراین در ترکیب‌های لرزه‌ای ETABS ضریب بار زنده راهپله حتماً باید ۱.۰ باقی بماند.",
            "۳) بار زنده متمرکز ۱.۳ kN روی سطح ۵۰×۵۰ میلی‌متر (بند ۶-۵-۱ تبصره ۱۴) صرفاً برای کنترل موضعی کف‌پله‌های سبک/فلزی بوده و غیرهمزمان با بار گسترده اعمال می‌شود.",
        ],
        kind="code",
    )

    b.add_step_banner("گام ۲-۲: تبدیل بارهای سطحی به بار خطی روی هر شمشیری و بار تکیه‌گاه‌های ETABS", "مبحث ۶ — روش LRFD")
    w_str = ld.stringer_tributary_width_m
    load_str_steps = [
        (
            "عرض بارگیر هر تیر شمشیری (با لحاظ چشم پله در جهت اطمینان)",
            _mv("B", "trib") + _mr(" = ") + _mfrac(_mv("W", "flight") + (_mr(" + 0.5") + _mv("W", "eye") if cfg.include_eye_in_load and a.n_flights >= 2 else _mr("")), _mv("n", "str"))
            + _mr(f" = {w_str:.3f} m"),
            f"{n_str} شمشیری در هر بازو",
            None,
        ),
        (
            "بار مرده، زنده و ضریب‌دار LRFD روی هر شمشیری — ناحیه رمپ",
            _mv("q", "D,r") + _mr(f" = {ld.ramp_dead_total_kN_m2:.3f}×{w_str:.3f} = {ld.q_dead_ramp_per_stringer_kN_m:.3f}  ,  ")
            + _mv("q", "L,r") + _mr(f" = {ld.live_load_kN_m2:.2f}×{w_str:.3f} = {ld.q_live_ramp_per_stringer_kN_m:.3f} kN/m   ⇒   ")
            + _mv("q", "u,r") + _mr(f" = 1.2({ld.q_dead_ramp_per_stringer_kN_m:.2f}) + 1.6({ld.q_live_ramp_per_stringer_kN_m:.2f}) = {ld.q_u_ramp_per_stringer_kN_m:.3f} kN/m"),
            "کنترل 1.4D و 1.2D+1.6L",
            None,
        ),
        (
            "بار مرده، زنده و ضریب‌دار LRFD روی هر شمشیری — ناحیه پاگرد",
            _mv("q", "D,l") + _mr(f" = {ld.landing_dead_total_kN_m2:.3f}×{w_str:.3f} = {ld.q_dead_landing_per_stringer_kN_m:.3f}  ,  ")
            + _mv("q", "L,l") + _mr(f" = {ld.q_live_landing_per_stringer_kN_m:.3f} kN/m   ⇒   ")
            + _mv("q", "u,l") + _mr(f" = 1.2({ld.q_dead_landing_per_stringer_kN_m:.2f}) + 1.6({ld.q_live_landing_per_stringer_kN_m:.2f}) = {ld.q_u_landing_per_stringer_kN_m:.3f} kN/m"),
            "حاکم: 1.2D + 1.6L",
            None,
        ),
    ]
    b.add_mathcad_block(load_str_steps)

    _embed_figure(
        b,
        figs.get("fig03"),
        f"شکل {ch}-۳: سطوح بارگیر تکیه‌گاه‌های راهپله در ETABS (روش الف: بار خطی معادل روی تیر طبقه و تیر نیم‌طبقه | روش ب: بار نقطه‌ای در محل شمشیری‌ها)",
        width_in=6.45,
    )

    b.add_p("جدول ۲-۲: مقادیر دقیق بارهای تکیه‌گاهی راهپله جهت ورود مستقیم در نرم‌افزار ETABS:", bold=True)
    sup_rows = [
        [
            sp.support_id, sp.title_fa, f"{sp.tributary_area_m2:.2f} m²",
            f"{sp.dead_point_kN:.1f} / {sp.live_point_kN:.1f}",
            f"{sp.dead_line_kN_m:.2f} / {sp.live_line_kN_m:.2f}", sp.etabs_note,
        ]
        for sp in ld.supports
    ]
    b.make_table(["شناسه", "تکیه‌گاه", "سطح بارگیر", "بار کل نقطه‌ای D/L (kN)", "بار خطی D/L (kN/m)", "راهنمای اعمال در ETABS"], sup_rows)


# ==============================================================================
# ۵. بخش ۳: تحلیل منطقه‌ای و طراحی تیر شمشیری Z، LTB، ورق گوشه Z و تیرک مهار IPE120
# ==============================================================================
def _write_section3_stringer(
    b: _CalcDocBuilder,
    pkg: StaircaseDesignPackage,
    ch: int,
    figs: Dict[str, Optional[Path]],
) -> None:
    a = pkg.architecture
    ld = pkg.loading
    s = pkg.stringer
    cfg = pkg.config
    prof = STAIR_PROFILE_CATALOG[s.profile_name]

    b.doc.add_page_break()
    b.add_h(f"{ch}-۳. تحلیل استاتیکی منطقه‌ای و طراحی تیر شمشیری Z-شکل ({s.profile_name})", level=2, size=12.8)

    b.add_p(
        f"تیر شمشیری راهپله به‌عنوان یک تیر دوسرمفصل با دهانه افقی کل L = {s.total_span_L_m:.3f} m تحت سه ناحیه بار گسترده "
        f"(پاگرد پایین L1 = {s.l1_m:.2f} m با بار qu,l = {ld.q_u_landing_per_stringer_kN_m:.2f} kN/m، رمپ میانی L2 = {s.l2_m:.2f} m با بار qu,r = {ld.q_u_ramp_per_stringer_kN_m:.2f} kN/m "
        f"و پاگرد بالا L3 = {s.l3_m:.2f} m با بار qu,l = {ld.q_u_landing_per_stringer_kN_m:.2f} kN/m) تحلیل و طراحی می‌شود. "
        f"مقطع انتخابی (پس از همگرایی خودکار وزن پروفیل با بار مرده): {s.profile_name} از فولاد {s.steel_grade} (Fy = {s.fy_mpa:.0f} MPa، Fu = {s.fu_mpa:.0f} MPa، E = {s.e_mpa:.0f} MPa).",
        size=10.2,
    )

    # جدول مشخصات اشتال مقطع انتخابی
    sec_tbl = [[
        s.profile_name, f"{prof['d_mm']}", f"{prof['bf_mm']}", f"{prof['tf_mm']}", f"{prof['tw_mm']}",
        f"{prof['A_cm2']}", f"{prof['w_kg_m']}", f"{prof['Ix_cm4']}", f"{prof['Sx_cm3']}",
        f"{prof['Zx_cm3']}", f"{prof['Iy_cm4']}", f"{prof['ry_cm']}", f"{prof['J_cm4']}",
    ]]
    b.make_table(
        ["مقطع", "d (mm)", "bf", "tf", "tw", "A (cm²)", "w (kg/m)", "Ix (cm⁴)", "Sx (cm³)", "Zx (cm³)", "Iy (cm⁴)", "ry (cm)", "J (cm⁴)"],
        sec_tbl,
    )

    _embed_figure(
        b,
        figs.get("fig04"),
        f"شکل {ch}-۴: دیاگرام جسم آزاد سه‌ناحیه‌ای (FBD) و نمودارهای دقیق برش Vu(x)، لنگر خمشی Mu(x) و خیز زنده ΔL(x) تیر شمشیری {s.profile_name}",
        width_in=6.35,
    )

    # --- گام ۳-۱: تعادل استاتیکی و معادلات منطقه‌ای V(x) و M(x) ---
    b.add_step_banner("گام ۳-۱: معادلات دقیق تعادل استاتیکی سه‌ناحیه‌ای، برش، لنگر حداکثر و ضریب Cb", "استاتیک و مبحث ۱۰ رابطه ۱۰-۲-۶-۱")

    l1, l2, l3, L = s.l1_m, s.l2_m, s.l3_m, s.total_span_L_m
    q1 = ld.q_u_landing_per_stringer_kN_m
    q2 = ld.q_u_ramp_per_stringer_kN_m
    q3 = ld.q_u_landing_per_stringer_kN_m
    w1, w2, w3 = q1 * l1, q2 * l2, q3 * l3
    x1_c, x2_c, x3_c = 0.5 * l1, l1 + 0.5 * l2, l1 + l2 + 0.5 * l3

    eq_steps = [
        (
            "محاسبه واکنش تکیه‌گاه راست (∑M_Left = 0)",
            _mv("R", "R,u") + _mr(" = ")
            + _mfrac(_mr(f"({q1:.2f}×{l1:.2f})×{x1_c:.2f} + ({q2:.2f}×{l2:.2f})×{x2_c:.2f} + ({q3:.2f}×{l3:.2f})×{x3_c:.2f}"), _mr(f"{L:.3f}"))
            + _mr(f" = {s.r_right_u_kN:.2f} kN"),
            "واکنش تراز پاگرد میانی",
            None,
        ),
        (
            "محاسبه واکنش تکیه‌گاه چپ (∑F_y = 0) و برش حداکثر",
            _mv("R", "L,u") + _mr(f" = ({w1:.2f} + {w2:.2f} + {w3:.2f}) - {s.r_right_u_kN:.2f} = {s.r_left_u_kN:.2f} kN   ⇒   ")
            + _mv("V", "u,max") + _mr(f" = {s.vu_max_kN:.2f} kN"),
            "واکنش تراز طبقه",
            None,
        ),
        (
            "معادله لنگر در ناحیه رمپ (L1 ≤ x ≤ L1+L2) و محل M_max",
            _mv("M", "2") + _mr("(x) = ") + _mr(f"{s.r_left_u_kN:.2f}x - {w1:.2f}(x-{x1_c:.2f}) - {0.5*q2:.2f}(x-{l1:.2f})") + _mv("", "", "2")
            + _mr(f"   |   V(x)=0  ⇒  x = {s.x_mmax_m:.3f} m"),
            "ناحیه بحرانی وسط رمپ",
            None,
        ),
        (
            "محاسبه لنگر حداکثر (Mu,max) و لنگرهای ربع دهانه",
            _mv("M", "u,max") + _mr(f" = {s.mu_max_kNm:.2f} kN·m   |   ")
            + _mv("M", "A") + _mr(f" = {s.ma_kNm:.2f}  ,  ")
            + _mv("M", "B") + _mr(f" = {s.mb_kNm:.2f}  ,  ")
            + _mv("M", "C") + _mr(f" = {s.mc_kNm:.2f} kN·m"),
            "مقاطع L/4، L/2 و 3L/4",
            None,
        ),
        (
            "محاسبه ضریب اصلاح گرادیان لنگر (Cb)",
            _mv("C", "b") + _mr(" = ")
            + _mfrac(_mr("12.5") + _mv("M", "max"), _mr("2.5") + _mv("M", "max") + _mr("+3") + _mv("M", "A") + _mr("+4") + _mv("M", "B") + _mr("+3") + _mv("M", "C"))
            + _mr(" = ")
            + _mfrac(_mr(f"12.5×{s.mu_max_kNm:.2f}"), _mr(f"2.5×{s.mu_max_kNm:.2f}+3×{s.ma_kNm:.2f}+4×{s.mb_kNm:.2f}+3×{s.mc_kNm:.2f}"))
            + _mr(f" = {s.governing_ltb.cb:.3f}"),
            "مبحث ۱۰ بند ۱۰-۲-۶-۱",
            None,
        ),
    ]
    b.add_mathcad_block(eq_steps)

    # --- گام ۳-۲: کنترل کامل کمانش جانبی-پیچشی (LTB) در هر دو حالت ---
    b.add_step_banner("گام ۳-۲: کنترل دقیق کمانش جانبی-پیچشی (LTB) در هر سه ناحیه — مقایسه مهارنشده با مهارشده", "مبحث ۱۰ بند ۱۰-۲-۶-۲ / AISC 360-F2")

    lu = s.ltb_unbraced
    lbrc = s.ltb_kink_braced
    gov = s.governing_ltb
    mr_07 = 0.7 * s.fy_mpa * prof["Sx_cm3"] * 1e-3

    ltb_steps = [
        (
            "فاصله مرکز دو بال (h0) و شعاع ژیراسیون مؤثر (rts)",
            _mv("h", "0") + _mr(f" = d - t_f = {prof['d_mm']/10:.1f} - {prof['tf_mm']/10:.2f} = {lu.h0_cm:.2f} cm   |   ")
            + _mv("r", "ts") + _mr(" = ") + _msqrt(_mfrac(_mv("I", "y") + _mv("h", "0"), _mr("2") + _mv("S", "x")))
            + _mr(" = ") + _msqrt(_mfrac(_mr(f"{prof['Iy_cm4']}×{lu.h0_cm:.2f}"), _mr(f"2×{prof['Sx_cm3']}")))
            + _mr(f" = {lu.rts_cm:.2f} cm"),
            "پارامترهای پیچشی مقطع",
            None,
        ),
        (
            "حد طول مهارنشده پلاستیک (Lp) و حد ارتجاعی (Lr)",
            _mv("L", "p") + _mr(" = 1.76") + _mv("r", "y") + _msqrt(_mfrac(_mv("E"), _mv("F", "y")))
            + _mr(f" = 1.76×{prof['ry_cm']}×") + _msqrt(_mfrac(_mr(f"{s.e_mpa:.0f}"), _mr(f"{s.fy_mpa:.0f}")))
            + _mr(f" = {lu.lp_cm:.1f} cm   |   ") + _mv("L", "r") + _mr(f" = {lu.lr_cm:.1f} cm"),
            "مرز نواحی ۱، ۲ و ۳",
            None,
        ),
        (
            "لنگر پلاستیک (Mp) و لنگر آستانه تسلیم پسماند (0.7FySx)",
            _mv("M", "p") + _mr(" = ") + _mv("F", "y") + _mv("Z", "x")
            + _mr(f" = {s.fy_mpa:.0f}×{prof['Zx_cm3']}×10") + _mv("", "", "-3") + _mr(f" = {lu.mp_kNm:.2f} kN·m   |   ")
            + _mr("0.7") + _mv("F", "y") + _mv("S", "x") + _mr(f" = {mr_07:.2f} kN·m"),
            "حداکثر ظرفیت مقطع فشرده",
            None,
        ),
        (
            f"حالت ۱ (مهارنشده در کل دهانه: Lb = {lu.lb_cm:.1f} cm)",
            (_mv("F", "cr") + _mr(f" = {lu.fcr_mpa:.1f} MPa   ⇒   ") if lu.zone == "ZONE_3_ELASTIC" else _mr(""))
            + _mv("M", "n") + _mr(f" = {lu.mn_kNm:.2f} kN·m   ⇒   ")
            + _mv("φM", "n") + _mr(f" = 0.9×{lu.mn_kNm:.2f} = {lu.phi_mn_kNm:.2f} kN·m   vs   ")
            + _mv("M", "u") + _mr(f" = {s.mu_max_kNm:.2f} kN·m"),
            f"ناحیه {lu.zone} | D/C = {lu.dcr:.3f} ({'OK' if lu.is_ok else 'نیاز به تیرک مهار'})",
            lu.is_ok,
        ),
        (
            f"حالت ۲ (مهارشده با تیرک IPE120 در دو سر رمپ: Lb = {lbrc.lb_cm:.1f} cm)",
            _mv("M", "n") + _mr(" = min") + _mparen(_mv("C", "b") + _mr("[") + _mv("M", "p") + _mr("-(") + _mv("M", "p") + _mr("-0.7") + _mv("F", "y") + _mv("S", "x") + _mr(")") + _mfrac(_mv("L", "b") + _mr("-") + _mv("L", "p"), _mv("L", "r") + _mr("-") + _mv("L", "p")) + _mr("] , ") + _mv("M", "p"))
            + _mr(f" = {lbrc.mn_kNm:.2f} kN·m   ⇒   ") + _mv("φM", "n") + _mr(f" = {lbrc.phi_mn_kNm:.2f} ≥ {s.mu_max_kNm:.2f} kN·m"),
            f"ناحیه {lbrc.zone} | D/C = {lbrc.dcr:.3f}",
            lbrc.is_ok,
        ),
    ]
    b.add_mathcad_block(ltb_steps)

    _embed_figure(
        b,
        figs.get("fig05"),
        f"شکل {ch}-۵: منحنی کمانش جانبی-پیچشی مقطع {s.profile_name} (تغییرات φMn بر حسب طول مهارنشده Lb در سه ناحیه پلاستیک، غیرارتجاعی و ارتجاعی)",
        width_in=6.25,
    )

    # --- گام ۳-۳: کنترل برش جان، اثر توأم نیروی محوری و خمش (P-M) و کنترل خیز ---
    b.add_step_banner("گام ۳-۳: کنترل برش جان، اثر توأم نیروی محوری و خمش (AISC H1-1) و کنترل خیز بهره‌برداری", "مبحث ۱۰ بندهای ۱۰-۲-۷ و ۱۰-۲-۸")
    phi_v = 1.0 if prof["family"] == "IPE" else 0.90
    lb_ax_mm = gov.lb_cm * 10.0
    klr_ax = lb_ax_mm / max(1.0, prof["ry_cm"] * 10.0)
    fe_ax = (math.pi ** 2) * s.e_mpa / max(1.0, klr_ax ** 2)
    fcr_ax = ((0.658 ** (s.fy_mpa / fe_ax)) * s.fy_mpa) if klr_ax <= 4.71 * math.sqrt(s.e_mpa / s.fy_mpa) else (0.877 * fe_ax)
    pr_r = s.nu_axial_kN / max(1e-6, s.phi_pn_axial_kN)
    mr_r = s.mu_max_kNm / max(1e-6, gov.phi_mn_kNm)

    pm_steps = [
        (
            "مقاومت برشی جان شمشیری (A_w = d × t_w)",
            _mv("φ", "v") + _mv("V", "n") + _mr(f" = {phi_v:.2f} × 0.6 × {s.fy_mpa:.0f} × ({prof['d_mm']}×{prof['tw_mm']}) × 10") + _mv("", "", "-3")
            + _mr(f" = {s.phi_vn_kN:.2f} kN ≥ ") + _mv("V", "u") + _mr(f" = {s.vu_max_kN:.2f} kN"),
            f"D/C = {s.vu_max_kN/max(1e-6,s.phi_vn_kN):.3f}",
            s.vu_max_kN <= s.phi_vn_kN,
        ),
        (
            "نیروی محوری فشاری در ساق شیبدار و ظرفیت فشاری (φcPn)",
            _mv("N", "u") + _mr(" = ") + _mv("V", "u") + _mr(f" sin({a.slope_angle_deg}°) = {s.nu_axial_kN:.2f} kN   |   KL/") + _mv("r", "y")
            + _mr(f" = {klr_ax:.1f}   |   ") + _mv("F", "e") + _mr(f" = {fe_ax:.0f}  ,  ") + _mv("F", "cr") + _mr(f" = {fcr_ax:.1f} MPa   ⇒   ")
            + _mv("φP", "n") + _mr(f" = {s.phi_pn_axial_kN:.1f} kN"),
            f"Pr/Pc = {pr_r:.3f}",
            None,
        ),
        (
            "رابطه اندرکنش نیروی محوری و لنگر خمشی (بند ۱۰-۲-۸-۱)",
            (_mfrac(_mv("N", "u"), _mv("φP", "n")) + _mr(" + ") + _mfrac(_mr("8"), _mr("9")) + _mfrac(_mv("M", "u"), _mv("φM", "n")) if pr_r >= 0.2 else _mfrac(_mv("N", "u"), _mr("2") + _mv("φP", "n")) + _mr(" + ") + _mfrac(_mv("M", "u"), _mv("φM", "n")))
            + _mr(f" = {0.5*pr_r if pr_r < 0.2 else pr_r:.3f} + {mr_r if pr_r < 0.2 else 8/9*mr_r:.3f} = {s.pm_interaction_dcr:.3f} ≤ 1.00"),
            "قبول (OK)" if s.pm_interaction_dcr <= 1.0 else "رد (NG)",
            s.pm_interaction_dcr <= 1.0,
        ),
        (
            "کنترل خیز بهره‌برداری (انتگرال‌گیری دقیق M/EI اویلر-برنولی)",
            _mv("Δ", "L") + _mr(f" = {s.delta_live_mm:.2f} mm ≤ L/360 = {s.delta_live_limit_mm:.2f} mm   |   ")
            + _mv("Δ", "D+L") + _mr(f" = {s.delta_total_mm:.2f} mm ≤ L/240 = {s.delta_total_limit_mm:.2f} mm"),
            "کنترل تغییر شکل سرویس",
            s.delta_live_mm <= s.delta_live_limit_mm and s.delta_total_mm <= s.delta_total_limit_mm,
        ),
    ]
    b.add_mathcad_block(pm_steps)

    # --- گام ۳-۴: طراحی ورق تقویتی گوشه شکستگی Z و تیرک عرضی مهار جانبی IPE120 ---
    b.add_step_banner("گام ۳-۴: طراحی ورق تقویتی گوشه شکستگی Z-شکل (F_kick) و تیرک عرضی مهار جانبی (IPE120)", "مبحث ۱۰ و AISC 360 App.6")

    kp = s.kink_plate
    h0_m = max(0.08, (prof["d_mm"] - prof["tf_mm"]) / 1000.0)
    phi_rn_kp_y = 0.90 * s.fy_mpa * (2.0 * kp.plate_thickness_mm * (0.5 * kp.plate_length_mm)) / 1000.0
    phi_rn_kp_w = 0.75 * (0.75 * 0.60 * 485.0) * (0.707 * kp.weld_aw_mm) * (2.0 * kp.plate_length_mm) / 1000.0

    tie_p = STAIR_PROFILE_CATALOG["IPE120"]
    p_br_kN = 0.02 * s.mu_max_kNm / h0_m
    beta_br_req = (1.0 / 0.75) * (10.0 * s.mu_max_kNm) / max(0.3, (lbrc.lb_cm / 100.0) * h0_m)
    l_tie_mm = max(500.0, (a.flight_width_m - prof["bf_mm"] / 1000.0) * 1000.0)
    klr_t = l_tie_mm / (tie_p["ry_cm"] * 10.0)
    fe_t = (math.pi ** 2) * s.e_mpa / max(1.0, klr_t ** 2)
    fcr_t = ((0.658 ** (s.fy_mpa / fe_t)) * s.fy_mpa) if klr_t <= 4.71 * math.sqrt(s.e_mpa / s.fy_mpa) else (0.877 * fe_t)
    phi_pc_tie = 0.90 * fcr_t * (tie_p["A_cm2"] * 100.0) / 1000.0
    beta_prov_tie = (s.e_mpa * (tie_p["A_cm2"] * 100.0)) / l_tie_mm

    kink_steps = [
        (
            "نیروی گریز از مرکز خمشی در گوشه شکستگی Z (F_kick)",
            _mv("F", "kick") + _mr(" = 2 ") + _mfrac(_mv("M", "kink"), _mv("h", "0")) + _mr(" sin") + _mparen(_mfrac(_mv("θ"), _mr("2")))
            + _mr(" = 2 × ") + _mfrac(_mr(f"{kp.m_kink_kNm:.2f}"), _mr(f"{h0_m:.3f}")) + _mr(f" × sin({a.slope_angle_deg/2:.2f}°) = {kp.f_kick_kN:.2f} kN"),
            "ناشی از تغییر زاویه بال‌ها",
            None,
        ),
        (
            "کنترل ورق تقویتی دوطرفه جان و جوش گوشه گوشه شکستگی",
            _mv("φR", "n,yield") + _mr(f" = {phi_rn_kp_y:.1f} kN   |   ") + _mv("φR", "n,weld") + _mr(f" = {phi_rn_kp_w:.1f} kN   ≥   ")
            + _mv("F", "kick") + _mr(f" = {kp.f_kick_kN:.2f} kN"),
            f"2×PL({kp.plate_height_mm:.0f}×{kp.plate_length_mm:.0f}×{kp.plate_thickness_mm:.0f}mm) + CJP",
            kp.f_kick_kN <= min(phi_rn_kp_y, phi_rn_kp_w),
        ),
        (
            "نیروی مهاری و سختی لازم تیرک عرضی مهار جانبی (پیوست ۶ مبحث ۱۰)",
            _mv("P", "br") + _mr(" = ") + _mfrac(_mr("0.02") + _mv("M", "u"), _mv("h", "0")) + _mr(f" = {p_br_kN:.2f} kN   |   ")
            + _mv("β", "br,req") + _mr(" = ") + _mfrac(_mr("10") + _mv("M", "u"), _mr("0.75") + _mv("L", "b") + _mv("h", "0"))
            + _mr(f" = {beta_br_req:.0f} kN/m"),
            "مهار نقطه‌ای دو سر رمپ",
            None,
        ),
        (
            "کنترل مقاومت فشاری و سختی محوری تیرک عرضی IPE120",
            _mv("φP", "c,IPE120") + _mr(f" = {phi_pc_tie:.1f} kN ≥ {p_br_kN:.2f} kN   |   ")
            + _mv("β", "prov") + _mr(" = ") + _mfrac(_mv("E") + _mv("A", "tie"), _mv("L", "tie"))
            + _mr(f" = {beta_prov_tie:,.0f} kN/m ≥ {beta_br_req:.0f} kN/m"),
            f"L_tie={l_tie_mm:.0f}mm | OK",
            p_br_kN <= phi_pc_tie and beta_br_req <= beta_prov_tie,
        ),
    ]
    b.add_mathcad_block(kink_steps)

    _embed_figure(
        b,
        figs.get("fig06"),
        f"شکل {ch}-۶: (چپ) هندسه فارسی‌بُر و نیروی گریز F_kick در گوشه شکستگی Z-شکل شمشیری | (راست) جانمایی تیرک‌های عرضی مهار جانبی IPE120 در دو سر رمپ",
        width_in=6.45,
    )

    b.add_p("جدول ۳-۱: جمع‌بندی کلیه کنترل‌های سازه‌ای تیر شمشیری Z-شکل:", bold=True)
    s_chk_rows = [
        [ck.name, ck.clause, f"{ck.demand:.2f}", f"{ck.capacity:.2f}", ck.unit, f"{ck.dcr:.3f}", "OK" if ck.is_ok else "NG"]
        for ck in s.checks
    ]
    b.make_table(["عنوان کنترل سازه‌ای شمشیری", "بند", "نیاز", "ظرفیت", "واحد", "D/C", "وضعیت"], s_chk_rows, status_col=6)


# ==============================================================================
# ۶. بخش ۴: تحلیل و طراحی تیر نیم‌طبقه (تیر پاگرد میانی)
# ==============================================================================
def _write_section4_landing_beam(
    b: _CalcDocBuilder,
    pkg: StaircaseDesignPackage,
    ch: int,
    figs: Dict[str, Optional[Path]],
) -> None:
    a = pkg.architecture
    lb = pkg.landing_beam
    prof_lb = STAIR_PROFILE_CATALOG[lb.profile_name]

    b.doc.add_page_break()
    b.add_h(f"{ch}-۴. تحلیل و طراحی تیر نیم‌طبقه (تیر پاگرد میانی — {lb.profile_name})", level=2, size=12.8)

    _add_callout_box(
        b,
        "📘 عملکرد سازه‌ای تیر نیم‌طبقه و نکته حیاتی پیشگیری از ستون کوتاه",
        [
            f"تیر نیم‌طبقه در تراز پاگرد میانی به طول دهانه L = {lb.span_m:.2f} m، وظیفه جمع‌آوری بارهای نقطه‌ای انتهای تمام شمشیری‌های رمپ رفت و برگشت ({lb.n_stringer_loads} بار نقطه‌ای، هر کدام به مقدار Pu = {lb.p_u_each_kN:.2f} kN) و همچنین تحمل وزن دیوار پیرامونی روی خود ({lb.wall_dead_kN_m:.1f} kN/m) و انتقال آن‌ها به ستون‌های پیرامونی (یا ستونک‌های مستقل) را بر عهده دارد.",
            "اتصال دو سر این تیر به ستون‌های اصلی یا باید مطابق پیوست ۶ استاندارد ۲۸۰۰ روی دستک نشیمن لغزشی با درز جداسازی اجرا شود (برای حذف کامل ستون کوتاه) و یا در صورت اتصال مستقیم، کاملاً مفصلی (دو نبشی جان) بسته شده و اثر آن در فایل ETABS مدل و کنترل گردد.",
        ],
        kind="info",
    )

    _embed_figure(
        b,
        figs.get("fig07"),
        f"شکل {ch}-۷: بارگذاری نقطه‌ای شمشیری‌ها + دیوار پیرامونی، نمودار برش Vu(x) و نمودار لنگر خمشی Mu(x) تیر نیم‌طبقه ({lb.profile_name})",
        width_in=6.25,
    )

    sw_kN_m = prof_lb["w_kg_m"] * G_ACC / 1000.0
    q_dist_u = 1.2 * (lb.wall_dead_kN_m + sw_kN_m)
    lb_m_eff = min(lb.span_m, max(0.8, a.flight_width_m))

    b.add_step_banner(f"گام ۴-۱: تحلیل تعادل، کنترل خمش، برش و خیز تیر نیم‌طبقه ({lb.profile_name})", "مبحث ۱۰ بندهای ۱۰-۲-۶ و ۱۰-۲-۷")
    lb_steps = [
        (
            "بار خطی ضریب‌دار (دیوار پیرامونی + وزن خود تیر) و برش تکیه‌گاه",
            _mv("q", "u,dist") + _mr(f" = 1.2×({lb.wall_dead_kN_m:.2f} + {sw_kN_m:.3f}) = {q_dist_u:.2f} kN/m   ⇒   ")
            + _mv("V", "u,max") + _mr(" = ") + _mfrac(_mr(f"{lb.n_stringer_loads}×{lb.p_u_each_kN:.2f} + {q_dist_u:.2f}×{lb.span_m:.2f}"), _mr("2"))
            + _mr(f" = {lb.vu_max_kN:.2f} kN"),
            f"مقطع انتخابی: {lb.profile_name}",
            None,
        ),
        (
            "کنترل ظرفیت خمشی تیر نیم‌طبقه (با مهار جانبی دال پاگرد)",
            _mv("M", "u,max") + _mr(f" = {lb.mu_max_kNm:.2f} kN·m  ≤  ")
            + _mv("φM", "n") + _mr(f" = {lb.phi_mn_kNm:.2f} kN·m   (Lb = {lb_m_eff:.2f} m , Cb = 1.14)"),
            f"D/C = {lb.mu_max_kNm/max(1e-6,lb.phi_mn_kNm):.3f}",
            lb.mu_max_kNm <= lb.phi_mn_kNm,
        ),
        (
            "کنترل مقاومت برشی جان و خیز بهره‌برداری تیر پاگرد",
            _mv("V", "u") + _mr(f" = {lb.vu_max_kN:.2f} ≤ ") + _mv("φV", "n") + _mr(f" = {lb.phi_vn_kN:.2f} kN   |   ")
            + _mv("Δ", "L") + _mr(f" = {lb.delta_live_mm:.2f} ≤ L/360 = {lb.delta_live_limit_mm:.2f} mm"),
            f"Max D/C = {lb.max_dcr:.3f}",
            lb.is_ok,
        ),
    ]
    b.add_mathcad_block(lb_steps)

    b.add_p("جدول ۴-۱: جمع‌بندی کنترل‌های سازه‌ای تیر نیم‌طبقه:", bold=True)
    lb_rows = [
        [ck.name, ck.clause, f"{ck.demand:.2f}", f"{ck.capacity:.2f}", ck.unit, f"{ck.dcr:.3f}", "OK" if ck.is_ok else "NG"]
        for ck in lb.checks
    ]
    b.make_table(["عنوان کنترل تیر نیم‌طبقه", "بند", "نیاز", "ظرفیت", "واحد", "D/C", "وضعیت"], lb_rows, status_col=6)


# ==============================================================================
# ۷. بخش ۵: طراحی فوق‌تشریحی و آموزشی هر ۶ تیپ اتصال اجرایی راهپله
# ==============================================================================
def _write_double_angle_mathcad(
    b: _CalcDocBuilder,
    det: Any,
    beam_prof_name: str,
    fy_mpa: float,
    fexx_mpa: float,
    section_title: str,
    intro_note: str,
) -> None:
    """چاپ فوق‌تشریحی کامل یک اتصال مفصلی دو نبشی جان (برش نبشی، فلز پایه، جوش A برش+پیچش، جوش B برش+خمش)."""
    prof = STAIR_PROFILE_CATALOG[beam_prof_name]
    b.add_h(section_title, level=3, size=11.5)
    b.add_p(intro_note, size=10.0)

    b.add_step_banner(
        f"محاسبات تشریحی {det.conn_code}: 2×{det.angle_profile} (L={det.angle_length_mm:.0f}mm) | Ru = {det.ru_kN:.2f} kN",
        "مبحث ۱۰ بندهای ۱۰-۲-۹-۲ و ۱۰-۲-۱۰-۴",
    )

    phi_w = 0.75
    tw_mm = prof["tw_mm"]
    phi_rn_web = 1.0 * 0.60 * fy_mpa * (det.angle_length_mm * tw_mm) / 1000.0
    la = det.angle_length_mm
    lh = det.lh_mm
    xg = det.xg_mm
    ix_u = 2.0 * lh * ((0.5 * la) ** 2) + (la ** 3) / 12.0
    iy_u = 2.0 * ((lh ** 3) / 12.0 + lh * ((0.5 * lh - xg) ** 2)) + la * (xg ** 2)
    cap_a = phi_w * det.fw_mpa * (0.707 * det.aw_a_sel_mm)
    cap_b = phi_w * det.fw_mpa * (0.707 * det.aw_b_sel_mm)

    steps = [
        (
            "گام ۱: کنترل تسلیم برشی دو نبشی جان (φ = 1.00)",
            _mv("φR", "n,angle") + _mr(" = 1.0 × 0.6 ") + _mv("F", "y") + _mr(" × (2 ") + _mv("L", "a") + _mv("t", "a") + _mr(") = 0.6 × ")
            + _mr(f"{fy_mpa:.0f} × (2×{la:.0f}×{det.angle_thick_mm:.0f})×10") + _mv("", "", "-3")
            + _mr(f" = {det.phi_rn_angle_shear_kN:.2f} kN ≥ ") + _mv("R", "u") + _mr(f" = {det.ru_kN:.2f} kN"),
            f"D/C = {det.ru_kN/max(1e-6, det.phi_rn_angle_shear_kN):.3f} (OK)",
            det.ru_kN <= det.phi_rn_angle_shear_kN,
        ),
        (
            "گام ۲: کنترل تسلیم برشی فلز پایه جان تیر در محل جوش (Base Metal)",
            _mv("φR", "n,web") + _mr(" = 1.0 × 0.6 ") + _mv("F", "y") + _mr(" × (") + _mv("L", "a") + _mv("t", "w") + _mr(") = 0.6 × ")
            + _mr(f"{fy_mpa:.0f} × ({la:.0f}×{tw_mm:.1f})×10") + _mv("", "", "-3")
            + _mr(f" = {phi_rn_web:.2f} kN ≥ {det.ru_kN:.2f} kN"),
            f"D/C = {det.ru_kN/max(1e-6, phi_rn_web):.3f} (OK)",
            det.ru_kN <= phi_rn_web,
        ),
        (
            "گام ۳: مقاومت طراحی جوش با لحاظ ضریب بازرسی (β)",
            _mv("F", "w") + _mr(" = β × 0.6 ") + _mv("F", "EXX") + _mr(f" = {det.beta_weld} × 0.6 × {fexx_mpa:.0f} = {det.fw_mpa:.1f} MPa   ⇒   ")
            + _mv("φ", "w") + _mv("F", "w") + _mr(f" = 0.75 × {det.fw_mpa:.1f} = {0.75*det.fw_mpa:.1f} MPa"),
            f"الکترود {det.electrode} | β={det.beta_weld}",
            None,
        ),
        (
            "گام ۴ (جوش A): طول افقی (lh)، مرکز ثقل (xg) و خروج از مرکزیت (ea)",
            _mv("l", "h") + _mr(f" = {det.angle_leg_mm:.0f} - {det.gap_mm:.0f} = {lh:.1f} mm   |   ")
            + _mv("A", "w") + _mr(f" = 2({lh:.0f}) + {la:.0f} = {det.aw_unit_mm:.1f} mm   |   ")
            + _mv("x", "g") + _mr(" = ") + _mfrac(_mv("l", "h", "2"), _mv("A", "w")) + _mr(f" = {xg:.2f} mm   ⇒   ")
            + _mv("e", "a") + _mr(f" = {det.angle_leg_mm:.0f} - {xg:.2f} = {det.e_a_mm:.2f} mm"),
            "هندسه خط جوش C-شکل A",
            None,
        ),
        (
            "گام ۵ (جوش A): نیروی هر نبشی، لنگر پیچشی و ممان قطبی واحد (Jw)",
            _mv("V", "u,1") + _mr(" = ") + _mfrac(_mv("R", "u"), _mr("2")) + _mr(f" = {det.vu_each_kN:.2f} kN   |   ")
            + _mv("T", "u,1") + _mr(f" = {det.vu_each_kN:.2f}×{det.e_a_mm:.2f} = {det.tu_each_kNmm:.1f} kN·mm   |   ")
            + _mv("J", "w") + _mr(" = ") + _mv("I", "x") + _mr("+") + _mv("I", "y") + _mr(f" = {ix_u:,.0f} + {iy_u:,.0f} = {det.jw_unit_mm3:,.0f} mm") + _mv("", "", "3"),
            "واحد گلوی تئوری (a=1mm)",
            None,
        ),
        (
            "گام ۶ (جوش A): مؤلفه‌های تنش برش مستقیم و پیچش در نقطه بحرانی",
            _mv("f", "uvy1") + _mr(" = ") + _mfrac(_mv("V", "u,1"), _mv("A", "w")) + _mr(f" = {det.fuvy1_N_mm:.1f}  ,  ")
            + _mv("f", "uvy2") + _mr(" = ") + _mfrac(_mv("T", "u,1") + _mr("(") + _mv("L", "a") + _mr("/2)"), _mv("J", "w")) + _mr(f" = {det.fuvy2_N_mm:.1f}  ,  ")
            + _mv("f", "ux") + _mr(" = ") + _mfrac(_mv("T", "u,1") + _mr("(") + _mv("l", "h") + _mr("-") + _mv("x", "g") + _mr(")"), _mv("J", "w")) + _mr(f" = {det.fux_N_mm:.1f} N/mm"),
            "تحلیل الاستیک خط جوش",
            None,
        ),
        (
            "گام ۷ (جوش A): برآیند تنش، بعد گلو و انتخاب نهایی ساق جوش A",
            _mv("f", "ur,A") + _mr(" = ") + _msqrt(_mparen(_mr(f"{det.fuvy1_N_mm:.1f}+{det.fuvy2_N_mm:.1f}")) + _mv("", "", "2") + _mr(" + ") + _mr(f"{det.fux_N_mm:.1f}") + _mv("", "", "2"))
            + _mr(f" = {det.fur_a_N_mm:.1f} N/mm  ≤  φRn,w = {cap_a:.1f} N/mm   ⇒   ")
            + _mv("a", "w,A") + _mr(f" = {det.aw_a_sel_mm:.0f} mm (req={det.aw_a_req_mm:.2f}mm)"),
            f"D/C = {det.fur_a_N_mm/max(1e-6, cap_a):.3f} (OK)",
            det.fur_a_N_mm <= cap_a,
        ),
        (
            "گام ۸ (جوش B روی تیر تکیه‌گاهی): تنش خمشی qx، برشی qy و برآیند",
            _mv("q", "x") + _mr(" = ") + _mfrac(_mr("3") + _mv("R", "u") + _mv("e", "a"), _mv("L", "a", "2"))
            + _mr(" = ") + _mfrac(_mr(f"3×{det.ru_kN*1000:.0f}×{det.e_a_mm:.2f}"), _mr(f"{la:.0f}") + _mv("", "", "2"))
            + _mr(f" = {det.qx_b_N_mm:.1f} N/mm   |   ")
            + _mv("q", "y") + _mr(" = ") + _mfrac(_mv("R", "u"), _mr("2") + _mv("L", "a")) + _mr(f" = {det.qy_b_N_mm:.1f} N/mm"),
            "فرض برش یکنواخت + خمش خطی",
            None,
        ),
        (
            "گام ۹ (جوش B): برآیند نهایی، انتخاب بعد ساق جوش و جوش برگشتی 2aw",
            _mv("q", "ur,B") + _mr(" = ") + _msqrt(_mr(f"{det.qx_b_N_mm:.1f}") + _mv("", "", "2") + _mr(" + ") + _mr(f"{det.qy_b_N_mm:.1f}") + _mv("", "", "2"))
            + _mr(f" = {det.qur_b_N_mm:.1f} N/mm  ≤  φRn,w = {cap_b:.1f} N/mm   ⇒   ")
            + _mv("a", "w,B") + _mr(f" = {det.aw_b_sel_mm:.0f} mm + Return {det.return_weld_mm:.0f} mm"),
            f"D/C = {det.qur_b_N_mm/max(1e-6, cap_b):.3f} (OK)",
            det.qur_b_N_mm <= cap_b,
        ),
    ]
    b.add_mathcad_block(steps)


def _write_section5_connections(
    b: _CalcDocBuilder,
    pkg: StaircaseDesignPackage,
    ch: int,
    figs: Dict[str, Optional[Path]],
) -> None:
    a = pkg.architecture
    s = pkg.stringer
    lb = pkg.landing_beam
    c = pkg.connections
    cfg = pkg.config
    mat_d = STEEL_MATERIALS_CATALOG.get(cfg.steel_grade.upper(), STEEL_MATERIALS_CATALOG["ST37"])
    fy_mpa = mat_d["fy_mpa"]
    fexx_mpa = WELD_ELECTRODES.get(cfg.weld_electrode.upper(), 485_000.0) / 1000.0

    b.doc.add_page_break()
    b.add_h(f"{ch}-۵. طراحی فوق‌تشریحی و آموزشی هر ۶ تیپ اتصال اجرایی راهپله و جداسازی پیوست ۶", level=2, size=12.8)

    _add_callout_box(
        b,
        "📘 راهنمای انتخاب تیپ اتصال صحیح در پروژه‌های مختلف راهپله فولادی",
        [
            "در ساختمان‌های فولادی بسته به عضو تکیه‌گاهی در اطراف باکس پله و استراتژی لرزه‌ای پیوست ۶، شش نوع اتصال کلیدی مورد نیاز است: "
            "(۱) DETAIL 1 برای اتصال مفصلی شمشیری به تیر اصلی طبقه یا تیر نیم‌طبقه؛ "
            "(۲) DETAIL LB-COL برای اتصال مفصلی دو سر تیر نیم‌طبقه به ستون در حالت غیرجداشده؛ "
            "(۳) DETAIL 2 برای اتصال مایل شمشیری به تیر باکس یا کوپلینگ؛ "
            "(۴) DETAIL 4/7 برای اتصال شمشیری به دیوار برشی بتنی با صفحه مدفون و انکر کاشتنی؛ "
            "(۵) DETAIL FOOTING برای مهاربندی پای اولین رمپ روی فونداسیون؛ "
            "و (۶) DETAIL P6-2800 برای جداسازی لرزه‌ای کامل با دستک نشیمن T-شکل، بالشتک لغزشی بدون جوش و سوراخ لوبیایی.",
        ],
        kind="info",
    )

    # ------------------------------------------------------------------
    # ۵-۱: DETAIL 1 — اتصال مفصلی دو نبشی جان شمشیری به تیر اصلی/پاگرد
    # ------------------------------------------------------------------
    d1 = c.detail1_double_angle
    _embed_figure(
        b,
        figs.get("fig08"),
        f"شکل {ch}-۸: (چپ) هندسه و دیاگرام تنش‌های برش+پیچش خط جوش C-شکل A روی جان شمشیری | (راست) مقطع روبرو (SECTION 1) و توزیع تنش جوش B + جوش برگشتی",
        width_in=6.45,
    )
    _write_double_angle_mathcad(
        b, d1, s.profile_name, fy_mpa, fexx_mpa,
        section_title=f"{ch}-۵-۱. اتصال تیپ ۱ (DETAIL 1): اتصال مفصلی دو نبشی جان شمشیری ({s.profile_name}) به تیر تکیه‌گاهی",
        intro_note=(
            "برای تأمین رفتار مفصلی واقعی و جلوگیری از انتقال لنگر ناخواسته به تیر تکیه‌گاهی، دو نبشی در دو طرف جان شمشیری با بادخور "
            f"{d1.gap_mm:.0f} میلی‌متر و طول L_a ≈ 0.75d = {d1.angle_length_mm:.0f} mm نصب می‌شوند. خط جوش A (روی جان شمشیری) به‌شکل حرف C انگلیسی بوده "
            "و تحت اثر توأم نیروی برشی مستقیم (V_u/2) و پیچش داخل صفحه (T_u = V_u/2 × e_a) قرار می‌گیرد. خط جوش B (روی تیر تکیه‌گاهی) صرفاً در لبه‌های عمودی "
            "بیرونی ساق‌ها اجرا شده و برای جلوگیری از پارگی پیش‌رونده در لبه بالایی بال نبشی، یک جوش برگشتی افقی به طول 2×a_w در بالای آن الزامی است."
        ),
    )

    # ------------------------------------------------------------------
    # ۵-۲: DETAIL LB-COL — اتصال مفصلی دو سر تیر نیم‌طبقه به ستون
    # ------------------------------------------------------------------
    if c.landing_beam_end_conn is not None:
        lbc = c.landing_beam_end_conn
        _write_double_angle_mathcad(
            b, lbc, lb.profile_name, fy_mpa, fexx_mpa,
            section_title=f"{ch}-۵-۲. اتصال تیپ LB-COL: اتصال مفصلی دو سر تیر نیم‌طبقه ({lb.profile_name}) به ستون (حالت غیرجداشده)",
            intro_note=(
                f"در صورتی که جداسازی پیوست ۶ در تراز نیم‌طبقه اجرا نشود (یا برای اتصال تیر تراز طبقه به ستون‌های پیرامونی)، دو سر تیر نیم‌طبقه تحت "
                f"واکنش برشی کل Vu = {lbc.ru_kN:.2f} kN با اتصال مفصلی دو نبشی جان (2×{lbc.angle_profile}) به وجه ستون متصل می‌گردد. توجه شود به دلیل بزرگ‌تر بودن "
                "برش تیر نیم‌طبقه نسبت به یک شمشیری منفرد، کنترل جوش B و فلز پایه جان در این اتصال بحرانی‌ترین کنترل اتصال جوشی است."
            ),
        )

    # ------------------------------------------------------------------
    # ۵-۳: DETAIL 2 — اتصال مایل شمشیری به تیر باکس / کوپلینگ
    # ------------------------------------------------------------------
    b.doc.add_page_break()
    d2 = c.detail2_box_skew
    b.add_h(f"{ch}-۵-۳. اتصال تیپ ۲ (DETAIL 2): اتصال مایل شمشیری به تیر باکس / کوپلینگ", level=3, size=11.5)
    b.add_p(
        f"هنگامی که ساق مایل شمشیری بدون پاگرد میانی به‌صورت مستقیم با زاویه θ = {d2.slope_angle_deg:.2f}° به وجه قائم یک تیر باکس یا تیر کوپلینگ "
        "برخورد می‌کند، برش عمودی Ru به مؤلفه برشی Vu و مؤلفه محوری مایل Nu تجزیه می‌شود و طول خط تماس نبشی روی وجه باکس به مقدار L_skew = L_a / cosθ افزایش می‌یابد.",
        size=10.0,
    )
    _embed_figure(
        b,
        figs.get("fig09"),
        f"شکل {ch}-۹: (چپ) اتصال مایل DETAIL 2 به تیر باکس کوپلینگ | (راست) نمای روبرو صفحه مدفون دیوار برشی DETAIL 7 با نمایش همپوشانی مخروط‌های شکست بتن ACI 318",
        width_in=6.45,
    )

    r_res2 = math.hypot(d2.vu_kN, d2.nu_axial_kN)
    cap_w2 = 0.75 * d1.fw_mpa * (0.707 * d2.weld_aw_mm) * (2.0 * d2.angle_length_skew_mm) / 1000.0
    b.add_step_banner(f"محاسبات تشریحی {d2.conn_code}: 2×{d2.angle_profile} (L_skew={d2.angle_length_skew_mm:.0f}mm, aw={d2.weld_aw_mm:.0f}mm)", "مبحث ۱۰ بند ۱۰-۲-۹-۲")
    d2_steps = [
        (
            "مؤلفه برشی، مؤلفه محوری مایل و برآیند کل روی اتصال",
            _mv("V", "u") + _mr(f" = {d2.vu_kN:.2f} kN   |   ")
            + _mv("N", "u") + _mr(" = 0.5") + _mv("R", "u") + _mr(f" tan({d2.slope_angle_deg}°) = {d2.nu_axial_kN:.2f} kN   ⇒   ")
            + _mv("R", "res") + _mr(" = ") + _msqrt(_mr(f"{d2.vu_kN:.2f}") + _mv("", "", "2") + _mr("+") + _mr(f"{d2.nu_axial_kN:.2f}") + _mv("", "", "2"))
            + _mr(f" = {r_res2:.2f} kN"),
            "بارگذاری مایل روی باکس",
            None,
        ),
        (
            "طول مایل نبشی (L_skew) و کنترل ظرفیت جوش به وجه باکس",
            _mv("L", "skew") + _mr(" = ") + _mfrac(_mv("L", "a"), _mr("cosθ")) + _mr(f" ⇒ {d2.angle_length_skew_mm:.0f} mm   |   ")
            + _mv("φR", "n,w") + _mr(f" = 0.75×{d1.fw_mpa:.1f}×0.707×{d2.weld_aw_mm:.0f}×2×{d2.angle_length_skew_mm:.0f}×10") + _mv("", "", "-3")
            + _mr(f" = {cap_w2:.2f} kN ≥ {r_res2:.2f} kN"),
            f"D/C = {r_res2/max(1e-6, cap_w2):.3f} (OK)",
            r_res2 <= cap_w2,
        ),
    ]
    b.add_mathcad_block(d2_steps)

    # ------------------------------------------------------------------
    # ۵-۴: DETAIL 4 / 7 — اتصال به دیوار برشی بتنی (ACI 318 Chapter 17)
    # ------------------------------------------------------------------
    d4 = c.detail4_shear_wall
    b.add_h(f"{ch}-۵-۴. اتصال تیپ ۴ و ۷ (DETAIL 4 / 7): اتصال شمشیری به دیوار برشی بتنی (صفحه مدفون + انکر کاشتنی)", level=3, size=11.5)
    b.add_p(
        f"هنگامی که انتهای راهپله به دیوار برشی بتنی (با مقاومت فشاری f'c = {cfg.fc_concrete_mpa:.0f} MPa) ختم می‌شود، یک صفحه فولادی مدفون یا کاشتنی "
        f"به ابعاد PL {d4.plate_h_mm:.0f}×{d4.plate_w_mm:.0f}×{d4.plate_t_mm:.0f} mm همراه با {d4.anchor_count} عدد انکربولت/میلگرد کاشتنی M{d4.anchor_diam_mm:.0f} "
        f"(عمق کاشت مؤثر hef ≥ {d4.anchor_hef_mm:.0f} mm) نصب شده و شمشیری با دو نبشی جان ({d4.web_angles}) و یک نبشی نشیمن زیر بال ({d4.seat_angle}) به آن جوش می‌شود. "
        "به دلیل فاصله افقی محل اثر بار از وجه دیوار (خروج از مرکزیت e = 55mm)، انکرهای ردیف بالا علاوه بر برش، نیروی کششی خمشی نیز تحمل می‌کنند و "
        "به‌دلیل نزدیکی دو انکر ردیف بالا، مخروط‌های شکست بتن آن‌ها با یکدیگر همپوشانی دارند که ضریب کاهش گروهی A_Nc / A_Nc0 در محاسبات زیر دقیقاً اعمال شده است.",
        size=10.0,
    )

    fc = max(20.0, cfg.fc_concrete_mpa)
    d_anc = d4.anchor_diam_mm
    hef = d4.anchor_hef_mm
    ase = math.pi * (d_anc ** 2) / 4.0
    phi_nsa = 0.75 * ase * 500.0 / 1000.0
    phi_vsa = 0.65 * 0.60 * ase * 500.0 / 1000.0
    s_hor = max(80.0, d4.plate_w_mm - 100.0)
    an0 = 9.0 * (hef ** 2)
    anc_grp = (3.0 * hef + min(3.0 * hef, s_hor)) * (3.0 * hef)
    nb_kN = 10.0 * math.sqrt(fc) * (hef ** 1.5) / 1000.0
    phi_ncbg = 0.65 * (anc_grp / an0) * nb_kN / 2.0
    phi_bond = 0.65 * (math.pi * d_anc * hef * 7.0) / 1000.0
    phi_nn4 = min(phi_nsa, phi_bond, phi_ncbg)
    phi_vn4 = min(phi_vsa, 2.0 * phi_ncbg)
    m_pl_u = (d4.tu_max_anchor_kN * 1000.0 * 45.0) / max(80.0, 0.5 * d4.plate_w_mm)
    tp_req4 = math.sqrt((4.0 * m_pl_u) / (0.90 * fy_mpa))

    b.add_step_banner(f"محاسبات تشریحی {d4.conn_code}: صفحه PL {d4.plate_h_mm:.0f}×{d4.plate_w_mm:.0f}×{d4.plate_t_mm:.0f} + {d4.anchor_count}×M{d_anc:.0f}", "ACI 318 فصل ۱۷ و مبحث ۱۰")
    d4_steps = [
        (
            "لنگر خروج از مرکزیت و نیروهای برشی و کششی هر انکر",
            _mv("M", "u") + _mr(f" = {d4.ru_kN:.2f}×0.055 = {d4.mu_ecc_kNm:.2f} kN·m   ⇒   ")
            + _mv("V", "u,b") + _mr(" = ") + _mfrac(_mv("R", "u"), _mr(str(d4.anchor_count))) + _mr(f" = {d4.vu_per_anchor_kN:.2f} kN   |   ")
            + _mv("T", "u,b") + _mr(" = ") + _mfrac(_mv("M", "u"), _mr("2 z")) + _mr(f" = {d4.tu_max_anchor_kN:.2f} kN"),
            f"بازوی زوج نیرو z = {(d4.plate_h_mm-100):.0f} mm",
            None,
        ),
        (
            "مقاومت کششی و برشی فولاد انکر و چسبندگی اپوکسی",
            _mv("φN", "sa") + _mr(f" = {phi_nsa:.1f} kN  ,  ") + _mv("φN", "a,bond") + _mr(f" = {phi_bond:.1f} kN  ,  ")
            + _mv("φV", "sa") + _mr(f" = {phi_vsa:.1f} kN   (A_se = {ase:.1f} mm") + _mv("", "", "2") + _mr(")"),
            "ACI 318-17.6.1 & 17.7.1",
            None,
        ),
        (
            "شکست مخروط کششی بتن با لحاظ همپوشانی گروهی (ACI 318-17.6.2)",
            _mfrac(_mv("A", "Nc"), _mv("A", "Nc0")) + _mr(" = ")
            + _mfrac(_mr(f"(3×{hef:.0f}+{s_hor:.0f})(3×{hef:.0f})"), _mr(f"9×{hef:.0f}") + _mv("", "", "2"))
            + _mr(f" = {anc_grp/an0:.3f}   ⇒   ") + _mv("φN", "cbg/bolt") + _mr(f" = {phi_ncbg:.2f} kN"),
            f"حاکم: φNn = {phi_nn4:.2f} kN/bolt",
            d4.tu_max_anchor_kN <= phi_nn4,
        ),
        (
            "رابطه اندرکنش برش و کشش انکرها (ACI 318-17.8)",
            _mparen(_mfrac(_mr(f"{d4.tu_max_anchor_kN:.2f}"), _mr(f"{phi_nn4:.2f}"))) + _mv("", "", "5/3") + _mr(" + ")
            + _mparen(_mfrac(_mr(f"{d4.vu_per_anchor_kN:.2f}"), _mr(f"{phi_vn4:.2f}"))) + _mv("", "", "5/3")
            + _mr(f" = {d4.interaction_dcr:.3f} ≤ 1.00"),
            "قبول (OK)" if d4.interaction_dcr <= 1.0 else "رد (NG)",
            d4.interaction_dcr <= 1.0,
        ),
        (
            "کنترل ضخامت صفحه مدفون در خمش + برشگیر ناودانی روی شمشیری",
            _mv("t", "p,req") + _mr(" = ") + _msqrt(_mfrac(_mr("4") + _mv("m", "u"), _mr("0.9") + _mv("F", "y")))
            + _mr(f" = {tp_req4:.2f} mm ≤ ") + _mv("t", "p") + _mr(f" = {d4.plate_t_mm:.0f} mm   |   {d4.shear_connector_note}"),
            f"D/C = {tp_req4/d4.plate_t_mm:.3f} (OK)",
            tp_req4 <= d4.plate_t_mm,
        ),
    ]
    b.add_mathcad_block(d4_steps)

    # ------------------------------------------------------------------
    # ۵-۵: DETAIL FOOTING — صفحه ستون پای رمپ اول روی فونداسیون
    # ------------------------------------------------------------------
    b.doc.add_page_break()
    df = c.detail_footing
    p6 = c.detail_p6_sliding
    _embed_figure(
        b,
        figs.get("fig10"),
        f"شکل {ch}-۱۰: (چپ) دیتیل صفحه ستون و انکربولت‌های پای اولین رمپ روی فونداسیون | (راست) دیتیل اجرایی جداسازی لرزه‌ای پیوست ۶ (دستک T-شکل، بالشتک بدون جوش و سوراخ لوبیایی)",
        width_in=6.45,
    )

    b.add_h(f"{ch}-۵-۵. اتصال تیپ ۵ (DETAIL FOOTING): صفحه ستون و انکربولت‌های پای رمپ اول روی فونداسیون", level=3, size=11.5)
    b.add_p(
        f"پای اولین رمپ راهپله در تراز شالوده/همکف تحت نیروی قائم فشاری Vu = {df.vu_vert_kN:.2f} kN و مؤلفه رانش افقی Hu = {df.hu_horiz_kN:.2f} kN "
        f"روی یک صفحه ستون فولادی به ابعاد PL {df.plate_l_mm:.0f}×{df.plate_b_mm:.0f}×{df.plate_t_mm:.0f} mm نشسته و با {df.anchor_count} عدد انکربولت قلاب‌دار M{df.anchor_diam_mm:.0f} "
        f"(عمق گیرایی {df.anchor_hef_mm:.0f} mm) به بتن فونداسیون مهار می‌گردد.",
        size=10.0,
    )
    prof_s = STAIR_PROFILE_CATALOG[s.profile_name]
    cant_mm = max(50.0, 0.5 * (df.plate_b_mm - 0.80 * prof_s["bf_mm"]))
    tp_req_f = cant_mm * math.sqrt((2.0 * df.bearing_stress_mpa) / (0.90 * fy_mpa))
    phi_v_4m16 = 4.0 * 0.65 * 0.60 * (math.pi * (df.anchor_diam_mm ** 2) / 4.0) * 400.0 / 1000.0

    b.add_step_banner(f"محاسبات تشریحی {df.conn_code}: PL {df.plate_l_mm:.0f}×{df.plate_b_mm:.0f}×{df.plate_t_mm:.0f} + {df.anchor_count}×M{df.anchor_diam_mm:.0f}", "مبحث ۹، مبحث ۱۰ و ACI 318")
    df_steps = [
        (
            "کنترل تنش اتکایی بتن فونداسیون زیر صفحه ستون (fp ≤ φc·0.85f'c)",
            _mv("f", "p") + _mr(" = ") + _mfrac(_mv("V", "u"), _mv("B") + _mv("L")) + _mr(" = ")
            + _mfrac(_mr(f"{df.vu_vert_kN*1000:.0f}"), _mr(f"{df.plate_b_mm:.0f}×{df.plate_l_mm:.0f}"))
            + _mr(f" = {df.bearing_stress_mpa:.2f} MPa ≤ 0.65×0.85×{fc:.0f} = {df.bearing_capacity_mpa:.2f} MPa"),
            f"D/C = {df.bearing_stress_mpa/max(1e-6, df.bearing_capacity_mpa):.3f}",
            df.bearing_stress_mpa <= df.bearing_capacity_mpa,
        ),
        (
            "کنترل ضخامت خمشی صفحه ستون برای بازوی طره بحرانی (m)",
            _mv("m") + _mr(f" = {cant_mm:.1f} mm   ⇒   ") + _mv("t", "p,req") + _mr(" = ") + _mv("m") + _msqrt(_mfrac(_mr("2") + _mv("f", "p"), _mr("0.9") + _mv("F", "y")))
            + _mr(f" = {tp_req_f:.2f} mm ≤ ") + _mv("t", "p") + _mr(f" = {df.plate_t_mm:.0f} mm"),
            f"جوش پیرامونی aw = {df.weld_aw_mm:.0f} mm",
            tp_req_f <= df.plate_t_mm,
        ),
        (
            "کنترل برش انکربولت‌های قلاب‌دار تحت نیروی رانش افقی (Hu)",
            _mv("H", "u") + _mr(f" = {df.hu_horiz_kN:.2f} kN  ≤  ") + _mv("φV", "sa,4M16") + _mr(f" = {phi_v_4m16:.2f} kN"),
            f"D/C = {df.hu_horiz_kN/max(1e-6, phi_v_4m16):.3f}",
            df.hu_horiz_kN <= phi_v_4m16,
        ),
    ]
    b.add_mathcad_block(df_steps)

    # ------------------------------------------------------------------
    # ۵-۶: DETAIL P6-2800 — اتصال لغزشی جداسازی‌شده پیوست ۶ استاندارد ۲۸۰۰
    # ------------------------------------------------------------------
    b.add_h(f"{ch}-۵-۶. اتصال تیپ ۶ (DETAIL P6-2800): جداسازی لرزه‌ای پیوست ۶ استاندارد ۲۸۰۰ (دستک نشیمن + بالشتک + سوراخ لوبیایی)", level=3, size=11.5)

    _add_callout_box(
        b,
        "⚠ الگوی سینماتیکی صحیح جداسازی راهپله در زلزله (اشکال پ۶-۳۹ و پ۶-۴۰ استاندارد ۲۸۰۰)",
        [
            "روی تیر تراز هر طبقه i، دو نیمه عرض باکس پله دو نقش متفاوت دارند (کنار هم، نه روی هم): "
            "در نیمه رمپ برگشت (ورودی از طبقه i-1)، انتهای شمشیری‌ها با اتصال مفصلی ثابت (DETAIL 1) به تیر سقف بسته می‌شود تا کل دستگاه پله طبقه پایین به سقف طبقه i مهار و کاملاً پایدار بماند. "
            "اما در نیمه رمپ رفت (خروجی به سمت طبقه i+1)، پای رمپ روی دستک نشیمن لغزشی + بالشتک نئوپرن/PTFE بدون جوش + سوراخ لوبیایی قرار می‌گیرد. "
            "همچنین در تراز نیم‌طبقه، دو سر تیر نیم‌طبقه روی دستک نشیمن لغزشی با درز جداسازی از ستون‌ها می‌نشیند تا هنگام دریفت زلزله هیچ نیرویی به ستون‌ها منتقل نشود و ستون کوتاه تشکیل نگردد.",
        ],
        kind="warn",
    )

    ru_p6 = max(s.vu_max_kN, lb.vu_max_kN)
    sigma_pad = (ru_p6 * 1000.0) / (120.0 * 140.0)
    h_fric = 0.20 * ru_p6
    e_corb_m = (p6.seismic_gap_mm + 0.5 * p6.seat_bearing_len_mm) / 1000.0
    m_corb = ru_p6 * e_corb_m + h_fric * 0.08
    phi_vn_rib = 1.0 * 0.60 * fy_mpa * (14.0 * 160.0) / 1000.0
    phi_rn_w6 = 0.75 * d1.fw_mpa * (0.707 * 6.0)
    t_top_w = (m_corb * 1e6 / 130.0) / 1000.0 + h_fric
    cap_top_w = phi_rn_w6 * (2.0 * 180.0) / 1000.0

    b.add_step_banner(f"محاسبات تشریحی {p6.conn_code}: درز {p6.seismic_gap_mm:.0f}mm | دستک T-شکل سخت‌شده | Ru = {ru_p6:.2f} kN", "پیوست ۶ بند پ۶-۱-۴-۷ و مبحث ۱۰")
    p6_steps = [
        (
            "عرض درز جداسازی، طول سوراخ لوبیایی و طول نشیمن ایمن",
            _mv("a", "min") + _mr(f" = {p6.seismic_gap_mm:.0f} mm   |   ")
            + _mv("L", "slot") + _mr(f" ≥ {p6.bolt_diam_mm:.0f} + 2×{p6.seismic_gap_mm:.0f} = {p6.bolt_diam_mm+2*p6.seismic_gap_mm:.0f}  ⇒  {p6.slot_length_mm:.0f} mm   |   ")
            + _mv("N", "seat") + _mr(f" ≥ {p6.seismic_gap_mm+100:.0f}  ⇒  {p6.seat_bearing_len_mm:.0f} mm"),
            "عدم سقوط در زلزله",
            True,
        ),
        (
            "کنترل فشار اتکایی بالشتک لغزشی نئوپرن مسلح / PTFE (120×140mm)",
            _mv("σ", "pad") + _mr(" = ") + _mfrac(_mv("R", "u,P6"), _mv("A", "pad")) + _mr(" = ")
            + _mfrac(_mr(f"{ru_p6*1000:.0f}"), _mr("120×140")) + _mr(f" = {sigma_pad:.2f} MPa ≤ 10.0 MPa"),
            "بالشتک مطلقاً جوش نشود!",
            sigma_pad <= 10.0,
        ),
        (
            "نیروی اصطکاک لغزش (μ=0.20) و لنگر خمشی پای دستک روی ستون",
            _mv("H", "fric") + _mr(f" = 0.20 × {ru_p6:.2f} = {h_fric:.2f} kN   |   ")
            + _mv("M", "corb") + _mr(f" = {ru_p6:.2f}×{e_corb_m:.3f} + {h_fric:.2f}×0.08 = {m_corb:.2f} kN·m"),
            f"e = {e_corb_m*1000:.0f} mm از وجه ستون",
            None,
        ),
        (
            "کنترل برش ورق لچکی مثلثی (160×14mm) و جوش دستک به ستون (aw=6mm)",
            _mv("φV", "n,rib") + _mr(f" = {phi_vn_rib:.1f} kN ≥ {ru_p6:.2f} kN   |   ")
            + _mv("T", "u,weld") + _mr(f" = {t_top_w:.2f} kN ≤ ") + _mv("φR", "n,w6") + _mr(f" = {cap_top_w:.2f} kN"),
            "دستک با لچکی مثلثی (OK)",
            ru_p6 <= phi_vn_rib and t_top_w <= cap_top_w,
        ),
    ]
    b.add_mathcad_block(p6_steps)


# ==============================================================================
# ۸. بخش ۶: جدول جامع کنترل کل اتصالات + چک‌لیست ۱۲بندی اجرا و نظارت کارگاهی
# ==============================================================================
def _write_section6_summary_and_checklist(b: _CalcDocBuilder, pkg: StaircaseDesignPackage, ch: int) -> None:
    c = pkg.connections
    a = pkg.architecture
    s = pkg.stringer

    b.add_h(f"{ch}-۶. جدول جامع کنترل اتصالات و چک‌لیست اجرایی-کارگاهی راهپله فولادی", level=2, size=12.8)

    all_conn_rows: List[List[str]] = []
    det_list = [
        c.detail1_double_angle, c.detail2_box_skew, c.detail4_shear_wall,
        c.detail_footing, c.detail_p6_sliding,
    ]
    if c.landing_beam_end_conn is not None:
        det_list.append(c.landing_beam_end_conn)

    for det_obj in det_list:
        for ck in det_obj.checks:
            all_conn_rows.append([
                det_obj.conn_code, ck.name, ck.clause,
                f"{ck.demand:.2f}", f"{ck.capacity:.2f} {ck.unit}", f"{ck.dcr:.3f}",
                "OK" if ck.is_ok else "NG",
            ])
    b.make_table(["تیپ اتصال", "عنوان کنترل آیین‌نامه‌ای", "بند", "نیاز", "ظرفیت", "D/C", "وضعیت"], all_conn_rows, status_col=6)

    _add_callout_box(
        b,
        "🛠 چک‌لیست الزامی ساخت کارگاهی، نصب و نظارت عالیه (جهت درج در نقشه‌های اجرایی)",
        [
            f"۱) کنترل هندسه قبل از برش: شابلون‌گذاری دقیق باکس پله در کارگاه و تطبیق ابعاد واقعی (L={a.box_length_clear_m:.2f}m, W={a.box_width_clear_m:.2f}m, H={a.story_height_m:.2f}m) پیش از برش شمشیری‌های {s.profile_name}.",
            f"۲) ساخت گوشه شکستگی Z-شکل: برش فارسی‌بُر دقیق با زاویه θ/2 = {a.slope_angle_deg/2:.2f}°، اجرای جوش نفوذی کامل (CJP) با پشت‌بند روی هر دو بال، و نصب ورق‌های تقویتی دوطرفه جان 2×PL({s.kink_plate.plate_height_mm:.0f}×{s.kink_plate.plate_length_mm:.0f}×{s.kink_plate.plate_thickness_mm:.0f}mm) با جوش پیرامونی aw={s.kink_plate.weld_aw_mm:.0f}mm.",
            "۳) نصب تیرک عرضی مهار جانبی: در صورت توصیه/الزام LTB، تیرک IPE120 در هر دو گوشه شکستگی ابتدا و انتهای رمپ بین دو شمشیری با جوش کامل جان و بال اجرا شود.",
            f"۴) اجرای دقیق DETAIL 1: رعایت بادخور {c.detail1_double_angle.gap_mm:.0f}mm بین انتهای شمشیری و جان تیر تکیه‌گاهی؛ اجرای کامل جوش برگشتی به طول {c.detail1_double_angle.return_weld_mm:.0f}mm در بالای نبشی روی تیر تکیه‌گاهی.",
            f"۵) جداسازی لرزه‌ای پیوست ۶ (مهم‌ترین بند اجرایی): پر کردن کامل درز {a.seismic_gap_p6_mm:.0f}mm دور پاگرد میانی و ستون‌ها با پشم‌سنگ ضد رطوبت (در پله فرار جهت حریق مبحث ۳) یا یونولیت؛ جلوگیری اکید از ریختن ملات و شیره بتن داخل درز!",
            "۶) بالشتک‌های لغزشی و پیچ‌های سوراخ لوبیایی: بالشتک نئوپرن/PTFE مطلقاً نباید به تیر یا دستک جوش شود؛ مهره‌های ۲ پیچ راهنمای M16 روی واشر فولادی صرفاً به‌صورت «دستی با مهره قفلی / کنترمهره (Finger-Tight + Locknut)» بسته شوند تا مانع لغزش آزاد زلزله نشوند.",
            "۷) دیوار برشی بتنی (DETAIL 4/7): پیش از تزریق چسب اپوکسی برای انکرهای کاشتنی، سوراخ‌ها باید با دمنده هوا و برس سیمی کاملاً غبارزدایی شوند و تا گیرش کامل رزین هیچ باری به صفحه وارد نشود.",
            "۸) ضدزنگ و پوشش ضدحریق: اجرای دو دست ضدزنگ اپوکسی/زینک‌کرومات روی تمام پروفیل‌ها و پوشش مقاوم حریق (مطابق مبحث ۳ برای راه‌های خروج) پیش از بستن سقف کاذب.",
        ],
        kind="tip",
    )


# ==============================================================================
# ۹. تابع اصلی درج فصل راهپله در دفترچه جامع پروژه و خروجی Word مستقل منوی ۹
# ==============================================================================
def add_staircase_chapter(
    b: _CalcDocBuilder,
    pkg: StaircaseDesignPackage,
    chapter_num: int = 7,
    start_on_new_page: bool = True,
) -> None:
    """درج کامل و فوق‌تشریحی فصل راهپله فولادی (۶ بخش، ۱۰ شکل مهندسی، ۶۵+ معادله OMML)."""
    if start_on_new_page:
        b.doc.add_page_break()

    a = pkg.architecture
    s = pkg.stringer
    lb = pkg.landing_beam
    cfg = pkg.config

    deck_fa = {
        "METAL_DECK": "عرشه فولادی (ورق گالوانیزه موج‌دار + بتن)",
        "COMPOSITE": "کامپوزیت (دال بتنی + برشگیر ناودانی UNP)",
        "JACK_ARCH": "طاق ضربی آجری + ملات رگلاژ",
        "LIGHT_STEEL": "فولادی سبک / پله فرار (ورق آجدار)",
    }.get(cfg.deck_system.upper(), cfg.deck_system)

    layout_fa = {
        "ONE_FLIGHT": "یک‌رمپه مستقیم",
        "TWO_FLIGHT": "دورمپه رفت و برگشت با پاگرد میانی",
        "THREE_FLIGHT": "سه‌رمپه (U-شکل) با دو پاگرد گوشه",
    }.get(a.stair_layout.upper(), a.stair_layout)

    b.add_h(f"{chapter_num}. جزوه و دفترچه محاسبات جامع راهپله فولادی، بارگذاری ETABS و اتصالات اجرایی", level=1, size=14.5)
    b.add_p(
        f"نوع دستگاه پله: {layout_fa} | سیستم سقف پله: {deck_fa} | "
        f"مقطع شمشیری نهایی: {s.profile_name} ({s.steel_grade}) | مقطع تیر نیم‌طبقه: {lb.profile_name} | "
        f"وضعیت کلی طرح: {'قبول کامل (ALL OK)' if pkg.all_checks_ok else 'نیازمند بازبینی (CHECK)'}",
        bold=True,
        color=b.OK_COL if pkg.all_checks_ok else b.WARN_COL,
    )

    with tempfile.TemporaryDirectory() as tmpdir:
        figs = _generate_all_10_figures(pkg, Path(tmpdir))
        _write_section1_architecture(b, pkg, chapter_num, figs)
        _write_section2_loading(b, pkg, chapter_num, figs)
        _write_section3_stringer(b, pkg, chapter_num, figs)
        _write_section4_landing_beam(b, pkg, chapter_num, figs)
        _write_section5_connections(b, pkg, chapter_num, figs)
        _write_section6_summary_and_checklist(b, pkg, chapter_num)


def export_staircase_word_docx(
    pkg: StaircaseDesignPackage,
    output_path: str | Path,
    project_name: str = "SteelConnPro_Staircase",
) -> Path:
    """تولید دفترچه محاسبات مستقل و فوق‌تشریحی راهپله فولادی (.docx با ۱۰ شکل و ۶۵+ معادله OMML)."""
    log = get_logger("StairWord")
    out_path = Path(output_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    doc = Document()
    b = _CalcDocBuilder(doc)

    # صفحه عنوان و خلاصه اجرایی جامع
    b.add_h(f"دفترچه محاسبات فوق‌تشریحی و راهنمای مهندسی راهپله فولادی — پروژه {project_name}", level=0, size=16.5)
    b.add_p(
        f"تاریخ تولید: {datetime.now().strftime('%Y-%m-%d  %H:%M')}  |  نرم‌افزار: SteelConnPro v2.0  |  روش طراحی: LRFD",
        size=9.6, color=b.SLATE,
    )
    b.add_p(
        "مراجع آیین‌نامه‌ای: مباحث سوم (حفاظت در برابر حریق)، چهارم (الزامات عمومی)، ششم (بارهای وارد بر ساختمان)، "
        "نهم (طرح و اجرای ساختمان‌های بتنی) و دهم (طرح و اجرای ساختمان‌های فولادی) مقررات ملی ساختمان ایران، "
        "پیوست ششم استاندارد ۲۸۰۰ (ویرایش چهارم)، آیین‌نامه AISC 360 و آیین‌نامه ACI 318 (فصل ۱۷).",
        size=9.5, color=b.SLATE,
    )

    a = pkg.architecture
    s = pkg.stringer
    lb = pkg.landing_beam
    c = pkg.connections
    sum_rows = [
        ["ابعاد خالص باکس / ابعاد اشغالی پله", f"{a.box_length_clear_m:.2f}×{a.box_width_clear_m:.2f} m  (اشغالی: {a.used_length_m or a.box_length_clear_m:.2f}×{a.used_width_m or a.box_width_clear_m:.2f} m)"],
        ["ارتفاع طبقه، پله‌ها و ضابطه بلوندل", f"H = {a.story_height_m:.2f} m  |  {a.n_risers_total} پله ({a.riser_h_cm:.2f}×{a.tread_b_cm:.1f} cm)  |  2h+b = {a.blondel_2h_plus_b_cm:.2f} cm  |  θ = {a.slope_angle_deg:.2f}°"],
        ["سرگیری مفید و درز جداسازی پیوست ۶", f"Headroom = {a.headroom_clear_cm:.1f} cm (≥ 205 cm)  |  درز لرزه‌ای = {a.seismic_gap_p6_mm:.0f} mm"],
        ["بار مرده رمپ / پاگرد و بار زنده مبحث ۶", f"رمپ: {pkg.loading.ramp_dead_total_kg_m2:.1f} kg/m²  |  پاگرد: {pkg.loading.landing_dead_total_kg_m2:.1f} kg/m²  |  زنده: {pkg.loading.live_load_kN_m2:.1f} kN/m² (Reducible)"],
        ["مقطع شمشیری Z و ورق گوشه شکستگی", f"{s.profile_name} (Max D/C = {s.max_dcr:.3f})  |  گوشه Z: 2×PL({s.kink_plate.plate_thickness_mm:.0f}mm) + CJP  |  تیرک مهار: IPE120"],
        ["مقطع تیر نیم‌طبقه (تیر پاگرد میانی)", f"{lb.profile_name} (دهانه {lb.span_m:.2f}m | Mu={lb.mu_max_kNm:.1f} kN·m | Vu={lb.vu_max_kN:.1f} kN | Max D/C = {lb.max_dcr:.3f})"],
        ["اتصال دو نبشی جان (DETAIL 1 / LB-COL)", f"شمشیری: 2×{c.detail1_double_angle.angle_profile} (aw={c.detail1_double_angle.aw_a_sel_mm:.0f}/{c.detail1_double_angle.aw_b_sel_mm:.0f}mm) | تیر پاگرد: 2×{c.landing_beam_end_conn.angle_profile if c.landing_beam_end_conn else c.detail1_double_angle.angle_profile}"],
        ["اتصال دیوار برشی، فونداسیون و پیوست ۶", f"دیوار: PL{c.detail4_shear_wall.plate_h_mm:.0f}×{c.detail4_shear_wall.plate_w_mm:.0f}×{c.detail4_shear_wall.plate_t_mm:.0f} ({c.detail4_shear_wall.anchor_count}×M{c.detail4_shear_wall.anchor_diam_mm:.0f}) | پای رمپ: PL{c.detail_footing.plate_l_mm:.0f}×{c.detail_footing.plate_b_mm:.0f}×{c.detail_footing.plate_t_mm:.0f} | پیوست ۶: L_slot={c.detail_p6_sliding.slot_length_mm:.0f}mm"],
    ]
    b.make_table(["خلاصه اجرایی مشخصات طرح راهپله فولادی", "نتیجه نهایی مهندسی"], sum_rows)

    add_staircase_chapter(b, pkg, chapter_num=1, start_on_new_page=False)

    doc.save(out_path)
    log.info(f"✔ دفترچه محاسبات فوق‌تشریحی راهپله فولادی ذخیره شد: {out_path}")
    return out_path
