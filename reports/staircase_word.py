# -*- coding: utf-8 -*-
"""
reports/staircase_word.py  (گام ۳ — دفترچه محاسبات فوق‌تشریحی راهپله فولادی به سبک MathCAD)
ویژگی‌ها:
  - فرمول‌های بومی و قابل‌ویرایش Microsoft Word (OMML — Cambria Math) با کسر، رادیکال، توان و زیرنویس واقعی
  - جایگذاری عددی کامل گام‌به‌گام (مباحث ۳، ۴، ۶، ۱۰، ACI 318 فصل ۱۷ و پیوست ۶ استاندارد ۲۸۰۰)
  - تولید و درج خودکار ۳ نمودار مهندسی باکیفیت (Matplotlib 180 DPI):
      ۱) پلان تیرریزی، برش طولی و سطوح بارگیر ETABS
      ۲) نمودارهای دقیق برش V(x)، لنگر M(x) و خیز زنده Δ(x) تیر شمشیری Z
      ۳) منحنی کمانش جانبی-پیچشی (LTB: φMn بر حسب Lb) و مقایسه حالت مهارنشده با مهارشده
"""

from __future__ import annotations

import math
import tempfile
from datetime import datetime
from pathlib import Path
from typing import List, Optional, Tuple

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Inches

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
)


# ==============================================================================
# ۱. تولید ۳ نمودار مهندسی باکیفیت (Matplotlib 180 DPI) برای درج در دفترچه Word
# ==============================================================================
def _generate_stair_figures(pkg: StaircaseDesignPackage, tmpdir: Path) -> Tuple[Optional[Path], Optional[Path], Optional[Path]]:
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        import matplotlib.patches as patches
        import numpy as np
    except Exception:
        return None, None, None

    a = pkg.architecture
    s = pkg.stringer
    ld = pkg.loading
    lb = pkg.landing_beam

    plt.rcParams.update({
        "font.family": "DejaVu Sans",
        "axes.edgecolor": "#CBD5E1",
        "axes.linewidth": 0.9,
        "grid.color": "#E2E8F0",
        "grid.linestyle": "--",
        "grid.alpha": 0.85,
    })

    # ------------------------------------------------------------------
    # شکل ۱: پلان تیرریزی و سطوح بارگیر ETABS + برش طولی ارتفاعی
    # ------------------------------------------------------------------
    p1 = tmpdir / "stair_fig1_arch_trib.png"
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10.5, 4.0), dpi=180)
    fig.patch.set_facecolor("white")

    L = max(2.0, a.used_length_m or a.box_length_clear_m)
    W = max(1.1, a.used_width_m or a.box_width_clear_m)
    lf, rm = a.landing_floor_len_m, a.ramp_horiz_len_m
    fw = a.flight_width_m
    eye = max(0.05, W - 2.0 * fw) if a.n_flights >= 2 else 0.0

    x_mid = lf + 0.5 * rm
    ax1.add_patch(patches.Rectangle((0, 0), x_mid, W, facecolor="#DBEAFE", edgecolor="#2563EB", lw=1.2, alpha=0.55))
    ax1.add_patch(patches.Rectangle((x_mid, 0), L - x_mid, W, facecolor="#FFEDD5", edgecolor="#EA580C", lw=1.2, alpha=0.55))
    ax1.add_patch(patches.Rectangle((0, 0), L, W, facecolor="none", edgecolor="#1E293B", lw=1.8))

    if a.n_flights >= 2:
        ax1.add_patch(patches.Rectangle((lf, fw), rm, eye, facecolor="white", edgecolor="#D97706", lw=1.2, ls="--"))
    nt = max(1, a.n_treads_per_flight)
    for i in range(nt + 1):
        sx = lf + (i / nt) * rm
        ax1.plot([sx, sx], [0, fw], color="#1D4ED8", lw=0.9)
        if a.n_flights >= 2:
            ax1.plot([sx, sx], [fw + eye, W], color="#C2410C", lw=0.9, ls="--")
    for cx in (-0.18, L):
        for cz in (-0.18, W):
            ax1.add_patch(patches.Rectangle((cx, cz), 0.18, 0.18, facecolor="#334155", edgecolor="#0F172A", lw=1))
    z_strs = [0.08, fw - 0.08, fw + eye + 0.08, W - 0.08] if a.n_flights >= 2 else [0.08, W - 0.08]
    for zs in z_strs:
        ax1.plot([0, L], [zs, zs], color="#059669", lw=1.7)

    s1 = ld.supports[0] if len(ld.supports) > 0 else None
    s2 = ld.supports[1] if len(ld.supports) > 1 else None
    if s1:
        ax1.text(
            x_mid * 0.5, W * 0.5, f"SUP-FLOOR\nD={s1.dead_line_kN_m} kN/m\nL={s1.live_line_kN_m} kN/m",
            ha="center", va="center", fontsize=7.8, fontweight="bold", color="#1E3A8A",
            bbox=dict(boxstyle="round,pad=0.25", fc="white", ec="#3B82F6", alpha=0.88),
        )
    if s2:
        ax1.text(
            x_mid + (L - x_mid) * 0.5, W * 0.5, f"SUP-MID ({lb.profile_name})\nD={s2.dead_line_kN_m} kN/m\nL={s2.live_line_kN_m} kN/m",
            ha="center", va="center", fontsize=7.8, fontweight="bold", color="#9A3412",
            bbox=dict(boxstyle="round,pad=0.25", fc="white", ec="#F97316", alpha=0.88),
        )

    ax1.set_xlim(-0.35, L + 0.35)
    ax1.set_ylim(-0.35, W + 0.35)
    ax1.set_aspect("equal", adjustable="box")
    ax1.set_xlabel("X along Ramp (m)", fontsize=8.5)
    ax1.set_ylabel("Width Y (m)", fontsize=8.5)
    ax1.set_title(f"Framing Plan & ETABS Tributary Areas ({L:.2f} x {W:.2f} m)", fontsize=9.5, fontweight="bold", color="#1B365D")
    ax1.grid(True)

    H = a.story_height_m
    nf1 = a.n_risers_f1 or a.n_risers_per_flight
    h_mid = nf1 * (a.riser_h_cm / 100.0)
    ax2.plot([0, lf, lf + rm, L], [0, 0, h_mid, h_mid], color="#1D4ED8", lw=3.2, label=f"Flight 1 ({s.profile_name})")
    if a.n_flights >= 2:
        ax2.plot([L, lf + rm, lf, 0], [h_mid, h_mid, H, H], color="#EA580C", lw=2.6, ls="--", label="Flight 2 (Return)")
    ax2.scatter([0, L, 0], [0, h_mid, H], s=55, c=["#10B981", "#F59E0B", "#2563EB"], zorder=5, edgecolors="#0F172A")
    ax2.annotate("T.O.S +0.00m\n(P6 Sliding)", (0, 0), xytext=(0.25, -0.35), fontsize=7.5, color="#047857", fontweight="bold")
    ax2.annotate(f"Mid +{h_mid:.2f}m\n(Gap={a.seismic_gap_p6_mm:.0f}mm)", (L, h_mid), xytext=(L - 1.35, h_mid + 0.25), fontsize=7.5, color="#B45309", fontweight="bold")
    ax2.annotate(f"Top +{H:.2f}m\n(2L Hinged)", (0, H), xytext=(0.30, H - 0.35), fontsize=7.5, color="#1D4ED8", fontweight="bold")
    ax2.set_xlim(-0.3, L + 0.4)
    ax2.set_ylim(-0.55, H + 0.45)
    ax2.set_xlabel("Horizontal Span (m)", fontsize=8.5)
    ax2.set_ylabel("Elevation (m)", fontsize=8.5)
    ax2.set_title(f"Longitudinal Section (H={H:.2f}m, θ={a.slope_angle_deg}°, {a.n_risers_total} Risers)", fontsize=9.5, fontweight="bold", color="#1B365D")
    ax2.legend(loc="lower right", fontsize=7.5)
    ax2.grid(True)

    fig.tight_layout()
    fig.savefig(p1, dpi=180, bbox_inches="tight")
    plt.close(fig)

    # ------------------------------------------------------------------
    # شکل ۲: نمودارهای برش V(x)، لنگر M(x) و خیز زنده Δ(x) شمشیری
    # ------------------------------------------------------------------
    p2 = tmpdir / "stair_fig2_vm_defl.png"
    xs = np.array(s.diagram_x_m, dtype=float)
    vs = np.array(s.diagram_v_kN, dtype=float)
    ms = np.array(s.diagram_m_kNm, dtype=float)
    ds = np.array(s.diagram_defl_live_mm, dtype=float)

    fig, axes = plt.subplots(3, 1, figsize=(9.6, 6.2), sharex=True, dpi=180)
    fig.patch.set_facecolor("white")

    axes[0].fill_between(xs, 0, vs, where=(vs >= 0), color="#3B82F6", alpha=0.25)
    axes[0].fill_between(xs, 0, vs, where=(vs < 0), color="#EF4444", alpha=0.22)
    axes[0].plot(xs, vs, color="#1D4ED8", lw=2.0)
    axes[0].axhline(0, color="#334155", lw=0.9)
    axes[0].axvline(s.l1_m, color="#94A3B8", ls=":", lw=1.0)
    axes[0].axvline(s.l1_m + s.l2_m, color="#94A3B8", ls=":", lw=1.0)
    axes[0].set_ylabel("Shear Vu (kN)", fontsize=8.5, fontweight="bold")
    axes[0].set_title(f"Stringer {s.profile_name} — Factored Shear V(x), Moment M(x) & Live Deflection ΔL(x)  (L = {s.total_span_L_m:.2f} m)", fontsize=10, fontweight="bold", color="#1B365D")
    axes[0].text(xs[0] + 0.05, s.r_left_u_kN * 0.72, f"+{s.r_left_u_kN:.2f} kN", fontsize=8, fontweight="bold", color="#1D4ED8")
    axes[0].text(xs[-1] - 0.05, -s.r_right_u_kN * 0.78, f"-{s.r_right_u_kN:.2f} kN", ha="right", fontsize=8, fontweight="bold", color="#B91C1C")
    axes[0].grid(True)

    axes[1].fill_between(xs, 0, ms, color="#F97316", alpha=0.24)
    axes[1].plot(xs, ms, color="#C2410C", lw=2.2)
    axes[1].invert_yaxis()
    axes[1].axvline(s.l1_m, color="#94A3B8", ls=":", lw=1.0)
    axes[1].axvline(s.l1_m + s.l2_m, color="#94A3B8", ls=":", lw=1.0)
    axes[1].scatter([s.x_mmax_m], [s.mu_max_kNm], color="#DC2626", s=45, zorder=5)
    axes[1].annotate(
        f"Mu,max = {s.mu_max_kNm:.2f} kN·m @ x={s.x_mmax_m:.2f}m\n(MA={s.ma_kNm}, MB={s.mb_kNm}, MC={s.mc_kNm} -> Cb={s.governing_ltb.cb})",
        (s.x_mmax_m, s.mu_max_kNm), xytext=(s.x_mmax_m, s.mu_max_kNm * 0.55),
        ha="center", fontsize=8, fontweight="bold", color="#9A3412",
        bbox=dict(boxstyle="round,pad=0.25", fc="white", ec="#F97316", alpha=0.92),
    )
    axes[1].set_ylabel("Moment Mu (kN·m)", fontsize=8.5, fontweight="bold")
    axes[1].grid(True)

    axes[2].fill_between(xs, 0, ds, color="#10B981", alpha=0.22)
    axes[2].plot(xs, ds, color="#047857", lw=2.0, label=f"ΔL,max = {s.delta_live_mm:.2f} mm")
    axes[2].axhline(s.delta_live_limit_mm, color="#DC2626", ls="--", lw=1.5, label=f"Limit L/360 = {s.delta_live_limit_mm:.2f} mm")
    axes[2].invert_yaxis()
    axes[2].set_ylabel("Defl. ΔL (mm)", fontsize=8.5, fontweight="bold")
    axes[2].set_xlabel("Distance along Horizontal Span x (m)  [Landing 1 | Ramp | Landing 2]", fontsize=8.5)
    axes[2].legend(loc="lower right", fontsize=8)
    axes[2].grid(True)

    fig.tight_layout()
    fig.savefig(p2, dpi=180, bbox_inches="tight")
    plt.close(fig)

    # ------------------------------------------------------------------
    # شکل ۳: منحنی کمانش جانبی-پیچشی (LTB Curve: φMn vs Lb)
    # ------------------------------------------------------------------
    p3 = tmpdir / "stair_fig3_ltb.png"
    prof = STAIR_PROFILE_CATALOG[s.profile_name]
    ltb_u = s.ltb_unbraced
    ltb_b = s.ltb_kink_braced

    lb_max_plot = max(ltb_u.lb_cm * 1.18, ltb_u.lr_cm * 1.25, 350.0)
    lb_grid = np.linspace(10.0, lb_max_plot, 240)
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

    fig, ax = plt.subplots(figsize=(9.2, 3.6), dpi=180)
    fig.patch.set_facecolor("white")
    ax.plot(lb_grid, phi_mn_curve, color="#1D4ED8", lw=2.3, label=f"Design Capacity φMn ({s.profile_name}, Cb={ltb_u.cb})")
    ax.axhline(s.mu_max_kNm, color="#DC2626", ls="--", lw=1.6, label=f"Factored Demand Mu = {s.mu_max_kNm:.2f} kN·m")
    ax.axvline(ltb_u.lp_cm, color="#10B981", ls=":", lw=1.2)
    ax.axvline(ltb_u.lr_cm, color="#F59E0B", ls=":", lw=1.2)
    ax.text(ltb_u.lp_cm, max(phi_mn_curve) * 0.14, f" Lp={ltb_u.lp_cm:.0f}cm", color="#047857", fontsize=8, fontweight="bold")
    ax.text(ltb_u.lr_cm, max(phi_mn_curve) * 0.14, f" Lr={ltb_u.lr_cm:.0f}cm", color="#B45309", fontsize=8, fontweight="bold")

    ax.scatter([ltb_u.lb_cm], [ltb_u.phi_mn_kNm], color="#EF4444" if not ltb_u.is_ok else "#10B981", s=70, zorder=6, edgecolors="#0F172A")
    ax.annotate(
        f"Unbraced (Lb={ltb_u.lb_cm:.0f}cm)\nφMn={ltb_u.phi_mn_kNm:.1f} [{'OK' if ltb_u.is_ok else 'NG'}]",
        (ltb_u.lb_cm, ltb_u.phi_mn_kNm), xytext=(ltb_u.lb_cm * 0.82, ltb_u.phi_mn_kNm + max(phi_mn_curve) * 0.15),
        arrowprops=dict(arrowstyle="->", color="#475569"), fontsize=7.8, fontweight="bold",
        color="#B91C1C" if not ltb_u.is_ok else "#047857",
    )

    ax.scatter([ltb_b.lb_cm], [ltb_b.phi_mn_kNm], color="#10B981" if ltb_b.is_ok else "#EF4444", s=70, zorder=6, edgecolors="#0F172A")
    ax.annotate(
        f"Kink-Braced (Lb={ltb_b.lb_cm:.0f}cm)\nφMn={ltb_b.phi_mn_kNm:.1f} [{'OK' if ltb_b.is_ok else 'NG'}]",
        (ltb_b.lb_cm, ltb_b.phi_mn_kNm), xytext=(ltb_b.lb_cm * 0.50, max(2.0, ltb_b.phi_mn_kNm - max(phi_mn_curve) * 0.26)),
        arrowprops=dict(arrowstyle="->", color="#047857"), fontsize=7.8, fontweight="bold", color="#047857",
    )

    ax.set_xlabel("Unbraced Length Lb (cm)", fontsize=8.5, fontweight="bold")
    ax.set_ylabel("Design Flexural Strength φMn (kN·m)", fontsize=8.5, fontweight="bold")
    ax.set_title(f"Lateral-Torsional Buckling (LTB) Curve — {s.profile_name} (AISC 360-F2 / INBC-10)", fontsize=9.8, fontweight="bold", color="#1B365D")
    ax.set_ylim(0, max(phi_mn_curve) * 1.18)
    ax.legend(loc="upper right", fontsize=8)
    ax.grid(True)

    fig.tight_layout()
    fig.savefig(p3, dpi=180, bbox_inches="tight")
    plt.close(fig)

    return p1, p2, p3


# ==============================================================================
# ۲. افزودن فصل فوق‌تشریحی طراحی راهپله فولادی به هر _CalcDocBuilder
# ==============================================================================
def add_staircase_chapter(
    b: _CalcDocBuilder,
    pkg: StaircaseDesignPackage,
    chapter_num: int = 7,
    start_on_new_page: bool = True,
) -> None:
    """درج کامل فصل طراحی معماری، بارگذاری، شمشیری Z، تیر پاگرد و ۶ تیپ اتصال راهپله (OMML + نمودارها)."""
    doc = b.doc
    if start_on_new_page:
        doc.add_page_break()

    a = pkg.architecture
    ld = pkg.loading
    s = pkg.stringer
    lb = pkg.landing_beam
    c = pkg.connections
    cfg = pkg.config
    prof = STAIR_PROFILE_CATALOG[s.profile_name]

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

    b.add_h(f"{chapter_num}. طراحی جامع راهپله فولادی، بارگذاری ETABS و اتصالات اجرایی", level=1, size=14.5)
    b.add_p(
        f"نوع دستگاه پله: {layout_fa} | سیستم سقف پله: {deck_fa} | "
        f"مقطع شمشیری نهایی: {s.profile_name} ({s.steel_grade}) | مقطع تیر نیم‌طبقه: {lb.profile_name} | "
        f"وضعیت کلی طرح: {'قبول (OK)' if pkg.all_checks_ok else 'نیازمند بازبینی (CHECK)'}",
        bold=True,
        color=b.OK_COL if pkg.all_checks_ok else b.WARN_COL,
    )

    with tempfile.TemporaryDirectory() as tmpdir:
        fig1, fig2, fig3 = _generate_stair_figures(pkg, Path(tmpdir))

        # ------------------------------------------------------------------
        # بخش ۱: معماری، هندسه و کدهای ارتفاعی طبقات (مباحث ۳ و ۴ + پیوست ۶)
        # ------------------------------------------------------------------
        b.add_h(f"{chapter_num}-۱. طراحی و کنترل ضوابط معماری، سرگیری و جداسازی لرزه‌ای", level=2, size=12.5)
        b.add_step_banner("گام ۱: روابط هندسی راهپله، ضابطه بلوندل و درز جداسازی پیوست ۶", "مبحث ۴ و پیوست ۶ استاندارد ۲۸۰۰")

        arch_steps = [
            (
                "ارتفاع پیشانی (h) و عمق کف پله (b)",
                _mv("h") + _mr(" = ") + _mfrac(_mv("H"), _mv("n", "tot")) + _mr(" = ")
                + _mfrac(_mr(f"{a.story_height_m*100:.1f}"), _mr(str(a.n_risers_total)))
                + _mr(f" = {a.riser_h_cm:.2f} cm   |   ") + _mv("b") + _mr(f" = {a.tread_b_cm:.1f} cm ≥ 28 cm"),
                "بند ۴-۵-۱-۷-۱",
                a.tread_b_cm >= 27.99,
            ),
            (
                "کنترل ضابطه راحتی پله (رابطه بلوندل)",
                _mr("2") + _mv("h") + _mr(" + ") + _mv("b") + _mr(f" = 2×{a.riser_h_cm:.2f} + {a.tread_b_cm:.1f} = {a.blondel_2h_plus_b_cm:.2f} cm   (63–64 cm)"),
                "قبول (OK)" if 61.5 <= a.blondel_2h_plus_b_cm <= 65.5 else "خارج از بازه",
                61.5 <= a.blondel_2h_plus_b_cm <= 65.5,
            ),
            (
                "زاویه شیب رمپ (θ) و ضریب تبدیل سطحی (1/cosθ)",
                _mv("θ") + _mr(" = ") + _mr("tan") + _mv("", "", "-1")
                + _mparen(_mfrac(_mr(f"{a.riser_h_cm:.2f}"), _mr(f"{a.tread_b_cm:.1f}")))
                + _mr(f" = {a.slope_angle_deg:.2f}°   ⇒   ") + _mfrac(_mr("1"), _mr("cosθ"))
                + _mr(f" = {a.inv_cos_theta:.3f}"),
                f"L_slope = {a.ramp_slope_len_m:.2f} m",
                None,
            ),
            (
                "درز جداسازی لرزه‌ای پیوست ۶ استاندارد ۲۸۰۰",
                _mv("a", "min") + _mr(" = max") + _mparen(_mr("0.01") + _mv("H") + _mr(" , 30 mm"))
                + _mr(f" = max({0.01*a.story_height_m*1000:.1f} , 30) = {a.seismic_gap_p6_mm:.1f} mm"),
                "بند پ۶-۱-۴-۷",
                True,
            ),
        ]
        b.add_mathcad_block(arch_steps)

        arch_rows = [
            [ck.name, ck.clause, ck.formula or f"{ck.demand} / {ck.capacity} {ck.unit}", "قبول (OK)" if ck.is_ok else "رد (NG)"]
            for ck in a.checks
        ]
        b.make_table(["عنوان کنترل معماری و ایمنی", "بند آیین‌نامه", "مقدار محاسبه‌شده و حد مجاز", "وضعیت"], arch_rows, status_col=3)

        if a.story_levels:
            b.add_p("جدول کدهای ارتفاعی طبقات و پاگردهای میانی (کف تمام‌شده A.F.L. و روی سازه T.O.S.):", bold=True)
            lv_rows = []
            for st_lv in a.story_levels[:18]:
                lv_rows.append([
                    st_lv.story_name,
                    f"{st_lv.height_m:.2f} m",
                    f"+{st_lv.z_bottom_m:.2f} / +{st_lv.z_bottom_m + st_lv.finish_thick_m:.2f}",
                    f"+{st_lv.z_mid_landing_m:.2f} / +{st_lv.z_mid_landing_m + st_lv.finish_thick_m:.2f}",
                    f"+{st_lv.z_top_m:.2f} / +{st_lv.z_top_m + st_lv.finish_thick_m:.2f}",
                    f"{st_lv.risers_total} ({st_lv.riser_h_cm:.1f}×{st_lv.tread_b_cm:.0f})",
                ])
            b.make_table(
                ["طبقه", "ارتفاع H", "شروع T.O.S / A.F.L", "پاگرد میانی T.O.S / A.F.L", "پایان T.O.S / A.F.L", "تعداد پله (h×b cm)"],
                lv_rows,
            )

        # ------------------------------------------------------------------
        # بخش ۲: بارگذاری ثقلی لایه‌به‌لایه و خروجی ETABS
        # ------------------------------------------------------------------
        b.add_h(f"{chapter_num}-۲. بارگذاری ثقلی لایه‌به‌لایه (مبحث ۶) و جدول بارهای تکیه‌گاهی ETABS", level=2, size=12.5)
        if fig1 and fig1.exists():
            p_img = doc.add_paragraph()
            p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p_img.add_run().add_picture(str(fig1), width=Inches(6.4))

        b.add_p(f"الف) ریز محاسبه بار مرده رمپ شیبدار (سیستم {deck_fa} با ضریب شیب 1/cosθ = {a.inv_cos_theta:.3f}):", bold=True)
        ramp_rows = [
            [
                r.name_fa, f"{r.thickness_eq_m:.4f}" if r.thickness_eq_m > 0 else "-",
                f"{r.density_kg_m3:.0f}" if r.density_kg_m3 > 0 else "-",
                r.correction_formula or f"{r.correction_factor:.3f}", f"{r.load_kg_m2:.2f}", f"{r.load_kN_m2:.3f}",
            ]
            for r in ld.ramp_breakdown
        ]
        ramp_rows.append(["جمع کل بار مرده رمپ (با پروفیل‌های شمشیری)", "-", "-", "-", f"{ld.ramp_dead_total_kg_m2:.2f}", f"{ld.ramp_dead_total_kN_m2:.3f}"])
        b.make_table(["لایه مصالح", "ضخامت معادل (m)", "γ (kg/m³)", "ضریب اصلاحی", "بار (kg/m²)", "بار (kN/m²)"], ramp_rows)

        b.add_p("ب) ریز محاسبه بار مرده پاگرد افقی (بدون ضریب شیب و بدون پرکننده مثلثی پله):", bold=True)
        land_rows = [
            [
                r.name_fa, f"{r.thickness_eq_m:.4f}" if r.thickness_eq_m > 0 else "-",
                f"{r.density_kg_m3:.0f}" if r.density_kg_m3 > 0 else "-",
                f"{r.load_kg_m2:.2f}", f"{r.load_kN_m2:.3f}",
            ]
            for r in ld.landing_breakdown
        ]
        land_rows.append(["جمع کل بار مرده پاگرد", "-", "-", f"{ld.landing_dead_total_kg_m2:.2f}", f"{ld.landing_dead_total_kN_m2:.3f}"])
        b.make_table(["لایه مصالح", "ضخامت معادل (m)", "γ (kg/m³)", "بار (kg/m²)", "بار (kN/m²)"], land_rows)

        b.add_step_banner("گام ۲: وزن معادل شمشیری‌ها، بار زنده مبحث ۶ و ترکیب بارهای LRFD هر شمشیری", "مبحث ۶ جدول ۶-۵-۱")
        w_prof = prof["w_kg_m"]
        n_str = max(2, int(cfg.stringers_per_flight))
        load_steps = [
            (
                "بار معادل پروفیل‌های شمشیری (+۱۲٪ متعلقات)",
                _mv("ρ", "p,ramp") + _mr(" = ")
                + _mfrac(_mr(f"{n_str} × {w_prof} × 1.12 × {a.inv_cos_theta:.3f}"), _mr(f"{a.flight_width_m:.2f}"))
                + _mr(f" = {ld.ramp_steel_kg_m2:.2f} kg/m²"),
                f"{n_str}×{s.profile_name} در هر بازو",
                None,
            ),
            (
                "بار زنده راهپله (قابل کاهش با ضریب ۱.۰ لرزه‌ای)",
                _mv("L", "0") + _mr(f" = {ld.live_load_kN_m2:.2f} kN/m²  ({ld.live_load_kg_m2:.0f} kg/m²)   ⇒   ETABS: Reducible Live"),
                "جدول ۶-۵-۱ مبحث ۶",
                True,
            ),
            (
                "بار ضریب‌دار LRFD روی هر شمشیری در ناحیه رمپ",
                _mv("q", "u,ramp") + _mr(" = max")
                + _mparen(_mr(f"1.4×{ld.q_dead_ramp_per_stringer_kN_m:.2f} , 1.2×{ld.q_dead_ramp_per_stringer_kN_m:.2f} + 1.6×{ld.q_live_ramp_per_stringer_kN_m:.2f}"))
                + _mr(f" = {ld.q_u_ramp_per_stringer_kN_m:.3f} kN/m"),
                f"عرض بارگیر = {ld.stringer_tributary_width_m:.3f} m",
                None,
            ),
            (
                "بار ضریب‌دار LRFD روی هر شمشیری در ناحیه پاگرد",
                _mv("q", "u,land") + _mr(" = max")
                + _mparen(_mr(f"1.4×{ld.q_dead_landing_per_stringer_kN_m:.2f} , 1.2×{ld.q_dead_landing_per_stringer_kN_m:.2f} + 1.6×{ld.q_live_landing_per_stringer_kN_m:.2f}"))
                + _mr(f" = {ld.q_u_landing_per_stringer_kN_m:.3f} kN/m"),
                "حاکم: 1.2D + 1.6L",
                None,
            ),
        ]
        b.add_mathcad_block(load_steps)

        b.add_p("جدول بارهای تکیه‌گاهی آماده اعمال مستقیم در نرم‌افزار ETABS (نقطه‌ای و خطی):", bold=True)
        sup_rows = [
            [
                sp.support_id, sp.title_fa, f"{sp.tributary_area_m2:.2f} m²",
                f"{sp.dead_point_kN:.1f} / {sp.live_point_kN:.1f}",
                f"{sp.dead_line_kN_m:.2f} / {sp.live_line_kN_m:.2f}", sp.etabs_note,
            ]
            for sp in ld.supports
        ]
        b.make_table(["شناسه", "تکیه‌گاه", "سطح بارگیر", "کل نقطه‌ای D/L (kN)", "بار خطی D/L (kN/m)", "راهنمای ETABS"], sup_rows)

        # ------------------------------------------------------------------
        # بخش ۳: تحلیل و طراحی تیر شمشیری Z-شکل، LTB، ورق گوشه و تیرک مهار
        # ------------------------------------------------------------------
        doc.add_page_break()
        b.add_h(f"{chapter_num}-۳. تحلیل منطقه‌ای و طراحی تیر شمشیری Z-شکل ({s.profile_name}) و مهار جانبی", level=2, size=12.5)
        b.add_p(
            f"مشخصات مقطع {s.profile_name} ({s.steel_grade}: Fy={s.fy_mpa:.0f}, E={s.e_mpa:.0f} MPa): "
            f"d={prof['d_mm']}mm، bf={prof['bf_mm']}mm، tf={prof['tf_mm']}mm، tw={prof['tw_mm']}mm، "
            f"Ix={prof['Ix_cm4']}cm⁴، Sx={prof['Sx_cm3']}cm³، Zx={prof['Zx_cm3']}cm³، Iy={prof['Iy_cm4']}cm⁴، ry={prof['ry_cm']}cm، J={prof['J_cm4']}cm⁴."
        )

        if fig2 and fig2.exists():
            p_img2 = doc.add_paragraph()
            p_img2.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p_img2.add_run().add_picture(str(fig2), width=Inches(6.2))

        b.add_step_banner("گام ۳: تعادل استاتیکی سه‌ناحیه‌ای، ضریب گرادیان لنگر (Cb) و کمانش جانبی-پیچشی (LTB)", "مبحث ۱۰ بند ۱۰-۲-۶-۲")
        lu = s.ltb_unbraced
        lbrc = s.ltb_kink_braced
        gov = s.governing_ltb

        str_steps = [
            (
                "واکنش تکیه‌گاه‌ها، برش و لنگر حداکثر (۳ ناحیه)",
                _mv("R", "L,u") + _mr(f" = {s.r_left_u_kN:.2f} kN  |  ") + _mv("R", "R,u") + _mr(f" = {s.r_right_u_kN:.2f} kN  |  ")
                + _mv("M", "u,max") + _mr(f" = {s.mu_max_kNm:.2f} kN·m  @ x = {s.x_mmax_m:.2f} m"),
                f"L = {s.l1_m:.2f} + {s.l2_m:.2f} + {s.l3_m:.2f} = {s.total_span_L_m:.2f} m",
                None,
            ),
            (
                "ضریب اصلاح گرادیان لنگر (Cb)",
                _mv("C", "b") + _mr(" = ")
                + _mfrac(_mr("12.5") + _mv("M", "max"), _mr("2.5") + _mv("M", "max") + _mr("+3") + _mv("M", "A") + _mr("+4") + _mv("M", "B") + _mr("+3") + _mv("M", "C"))
                + _mr(" = ")
                + _mfrac(_mr(f"12.5×{s.mu_max_kNm:.1f}"), _mr(f"2.5×{s.mu_max_kNm:.1f}+3×{s.ma_kNm:.1f}+4×{s.mb_kNm:.1f}+3×{s.mc_kNm:.1f}"))
                + _mr(f" = {gov.cb:.3f}"),
                "مبحث ۱۰ رابطه ۱۰-۲-۶-۱",
                None,
            ),
            (
                "طول‌های حدی کمانش جانبی-پیچشی (Lp, rts, Lr)",
                _mv("L", "p") + _mr(" = 1.76") + _mv("r", "y") + _msqrt(_mfrac(_mv("E"), _mv("F", "y")))
                + _mr(f" = {lu.lp_cm:.1f} cm   |   ") + _mv("r", "ts") + _mr(f" = {lu.rts_cm:.2f} cm   |   ")
                + _mv("L", "r") + _mr(f" = {lu.lr_cm:.1f} cm"),
                f"Mp = {lu.mp_kNm:.2f} kN·m",
                None,
            ),
            (
                "کنترل خمش حالت ۱ — مهارنشده در کل دهانه",
                _mv("L", "b") + _mr(f" = {lu.lb_cm:.1f} cm  ({lu.zone})  ⇒  ")
                + _mv("φM", "n") + _mr(f" = {lu.phi_mn_kNm:.2f} kN·m  vs  ") + _mv("M", "u") + _mr(f" = {s.mu_max_kNm:.2f} kN·m"),
                f"D/C = {lu.dcr:.3f} ({'قبول' if lu.is_ok else 'نیاز به مهار جانبی'})",
                lu.is_ok,
            ),
            (
                "کنترل خمش حالت ۲ — مهارشده در دو سر رمپ (IPE120)",
                _mv("L", "b") + _mr(f" = {lbrc.lb_cm:.1f} cm  ({lbrc.zone})  ⇒  ")
                + _mv("φM", "n") + _mr(f" = {lbrc.phi_mn_kNm:.2f} kN·m  ≥  ") + _mv("M", "u") + _mr(f" = {s.mu_max_kNm:.2f} kN·m"),
                f"D/C = {lbrc.dcr:.3f} ({'قبول OK' if lbrc.is_ok else 'رد NG'})",
                lbrc.is_ok,
            ),
            (
                "کنترل برش جان و اثر توأم محوری-خمشی (P-M)",
                _mv("φV", "n") + _mr(f" = {s.phi_vn_kN:.1f} kN ≥ {s.vu_max_kN:.2f} kN   |   ")
                + _mv("N", "u") + _mr(f" = {s.nu_axial_kN:.2f} kN   ⇒   P-M Inter = {s.pm_interaction_dcr:.3f} ≤ 1.0"),
                "بند ۱۰-۲-۷ و ۱۰-۲-۸",
                s.vu_max_kN <= s.phi_vn_kN and s.pm_interaction_dcr <= 1.0,
            ),
            (
                "کنترل خیز بهره‌برداری (بار زنده و بار کل)",
                _mv("Δ", "L") + _mr(f" = {s.delta_live_mm:.2f} mm ≤ L/360 = {s.delta_live_limit_mm:.2f} mm   |   ")
                + _mv("Δ", "tot") + _mr(f" = {s.delta_total_mm:.2f} mm ≤ L/240 = {s.delta_total_limit_mm:.2f} mm"),
                "قبول (OK)" if (s.delta_live_mm <= s.delta_live_limit_mm and s.delta_total_mm <= s.delta_total_limit_mm) else "رد (NG)",
                s.delta_live_mm <= s.delta_live_limit_mm and s.delta_total_mm <= s.delta_total_limit_mm,
            ),
            (
                "نیروی گریز گوشه شکستگی Z و ورق تقویتی دوطرفه",
                _mv("F", "kick") + _mr(" = 2") + _mfrac(_mv("M", "kink"), _mv("h", "0")) + _mr("sin") + _mparen(_mfrac(_mv("θ"), _mr("2")))
                + _mr(f" = {s.kink_plate.f_kick_kN:.2f} kN   ⇒   2×PL({s.kink_plate.plate_height_mm:.0f}×{s.kink_plate.plate_length_mm:.0f}×{s.kink_plate.plate_thickness_mm:.0f}mm) + CJP"),
                f"aw = {s.kink_plate.weld_aw_mm:.0f} mm",
                True,
            ),
        ]
        b.add_mathcad_block(str_steps)

        if fig3 and fig3.exists():
            p_img3 = doc.add_paragraph()
            p_img3.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p_img3.add_run().add_picture(str(fig3), width=Inches(6.0))

        s_chk_rows = [
            [ck.name, ck.clause, f"{ck.demand:.2f}", f"{ck.capacity:.2f}", ck.unit, f"{ck.dcr:.3f}", "OK" if ck.is_ok else "NG"]
            for ck in s.checks
        ]
        b.make_table(["کنترل سازه‌ای شمشیری", "بند", "نیاز", "ظرفیت", "واحد", "D/C", "وضعیت"], s_chk_rows, status_col=6)

        # ------------------------------------------------------------------
        # بخش ۴: طراحی تیر نیم‌طبقه (تیر پاگرد میانی)
        # ------------------------------------------------------------------
        b.add_h(f"{chapter_num}-۴. طراحی تیر نیم‌طبقه (تیر پاگرد میانی — {lb.profile_name})", level=2, size=12.5)
        b.add_step_banner("گام ۴: تحلیل و کنترل خمش، برش و خیز تیر نیم‌طبقه تحت بار نقطه‌ای شمشیری‌ها + دیوار پیرامونی", "مبحث ۱۰")
        lb_steps = [
            (
                "بارهای نقطه‌ای شمشیری‌ها و دیوار پیرامونی",
                _mv("n", "str") + _mr(f" = {lb.n_stringer_loads}  ×  ") + _mv("P", "u") + _mr(f" = {lb.p_u_each_kN:.2f} kN   |   ")
                + _mv("q", "wall,D") + _mr(f" = {lb.wall_dead_kN_m:.2f} kN/m   |   L = {lb.span_m:.2f} m"),
                f"مقطع: {lb.profile_name}",
                None,
            ),
            (
                "کنترل مقاومت خمشی و برشی تیر نیم‌طبقه",
                _mv("M", "u") + _mr(f" = {lb.mu_max_kNm:.2f} ≤ ") + _mv("φM", "n") + _mr(f" = {lb.phi_mn_kNm:.2f} kN·m   |   ")
                + _mv("V", "u") + _mr(f" = {lb.vu_max_kN:.2f} ≤ ") + _mv("φV", "n") + _mr(f" = {lb.phi_vn_kN:.2f} kN"),
                f"Max D/C = {lb.max_dcr:.3f}",
                lb.is_ok,
            ),
        ]
        b.add_mathcad_block(lb_steps)
        lb_rows = [
            [ck.name, ck.clause, f"{ck.demand:.2f}", f"{ck.capacity:.2f}", ck.unit, f"{ck.dcr:.3f}", "OK" if ck.is_ok else "NG"]
            for ck in lb.checks
        ]
        b.make_table(["کنترل تیر نیم‌طبقه", "بند", "نیاز", "ظرفیت", "واحد", "D/C", "وضعیت"], lb_rows, status_col=6)

        # ------------------------------------------------------------------
        # بخش ۵: طراحی فوق‌تشریحی هر ۶ تیپ اتصال راهپله و جداسازی پیوست ۶
        # ------------------------------------------------------------------
        doc.add_page_break()
        b.add_h(f"{chapter_num}-۵. طراحی فوق‌تشریحی اتصالات اجرایی راهپله و جداسازی لرزه‌ای پیوست ۶", level=2, size=12.5)

        d1 = c.detail1_double_angle
        b.add_step_banner(f"الف) {d1.conn_code}: {d1.title_fa} — 2×{d1.angle_profile} (L={d1.angle_length_mm:.0f}mm)", "مبحث ۱۰ بند ۱۰-۲-۹ و ۱۰-۲-۱۰")
        d1_steps = [
            (
                "تسلیم برشی دو نبشی جان (φ = 1.0)",
                _mv("φR", "n") + _mr(" = 1.0 × 0.6 ") + _mv("F", "y") + _mparen(_mr(f"2×{d1.angle_length_mm:.0f}×{d1.angle_thick_mm:.0f}"))
                + _mr(f" = {d1.phi_rn_angle_shear_kN:.2f} kN ≥ ") + _mv("R", "u") + _mr(f" = {d1.ru_kN:.2f} kN"),
                "قبول (OK)" if d1.ru_kN <= d1.phi_rn_angle_shear_kN else "رد (NG)",
                d1.ru_kN <= d1.phi_rn_angle_shear_kN,
            ),
            (
                "مرکز ثقل (xg)، مساحت (Aw) و ممان قطبی (Jw) جوش A",
                _mv("l", "h") + _mr(f" = {d1.angle_leg_mm:.0f} - {d1.gap_mm:.0f} = {d1.lh_mm:.1f} mm   |   ")
                + _mv("x", "g") + _mr(" = ") + _mfrac(_mr("2") + _mv("l", "h", "2") + _mr("/2"), _mr("2") + _mv("l", "h") + _mr("+") + _mv("L", "a"))
                + _mr(f" = {d1.xg_mm:.2f} mm   |   ") + _mv("e", "a") + _mr(f" = {d1.e_a_mm:.2f} mm"),
                f"Aw={d1.aw_unit_mm:.0f}mm | Jw={d1.jw_unit_mm3:,.0f}mm³",
                None,
            ),
            (
                "تنش برآیند جوش A روی جان شمشیری (برش + پیچش)",
                _mv("f", "ur,A") + _mr(" = ")
                + _msqrt(_mparen(_mr(f"{d1.fuvy1_N_mm:.1f}+{d1.fuvy2_N_mm:.1f}")) + _mv("", "", "2") + _mr(" + ") + _mr(f"{d1.fux_N_mm:.1f}") + _mv("", "", "2"))
                + _mr(f" = {d1.fur_a_N_mm:.1f} N/mm   ⇒   ") + _mv("a", "w,req") + _mr(f" = {d1.aw_a_req_mm:.2f} mm  ⇒  ")
                + _mv("a", "w,A") + _mr(f" = {d1.aw_a_sel_mm:.0f} mm"),
                f"الکترود {d1.electrode} | β={d1.beta_weld}",
                True,
            ),
            (
                "تنش برآیند جوش B روی تیر تکیه‌گاهی (برش + خمش)",
                _mv("q", "x") + _mr(" = ") + _mfrac(_mr("3") + _mv("R", "u") + _mv("e", "a"), _mv("L", "a", "2"))
                + _mr(f" = {d1.qx_b_N_mm:.1f}  ,  ") + _mv("q", "y") + _mr(f" = {d1.qy_b_N_mm:.1f}   ⇒   ")
                + _mv("q", "ur,B") + _mr(f" = {d1.qur_b_N_mm:.1f} N/mm   ⇒   ") + _mv("a", "w,B") + _mr(f" = {d1.aw_b_sel_mm:.0f} mm"),
                f"جوش برگشتی = {d1.return_weld_mm:.0f} mm",
                d1.is_ok,
            ),
        ]
        b.add_mathcad_block(d1_steps)

        d2 = c.detail2_box_skew
        b.add_step_banner(f"ب) {d2.conn_code}: {d2.title_fa}  و  اتصال دو سر تیر نیم‌طبقه به ستون", "مبحث ۱۰ بند ۱۰-۲-۹-۲")
        d2_steps = [
            (
                "برآیند برش و کشش مایل روی تیر باکس (DETAIL 2)",
                _mv("R", "res") + _mr(" = ") + _msqrt(_mr(f"{d2.vu_kN:.2f}") + _mv("", "", "2") + _mr(" + ") + _mr(f"{d2.nu_axial_kN:.2f}") + _mv("", "", "2"))
                + _mr(f" = {math.hypot(d2.vu_kN, d2.nu_axial_kN):.2f} kN   ⇒   2×{d2.angle_profile} (L_skew={d2.angle_length_skew_mm:.0f}mm, aw={d2.weld_aw_mm:.0f}mm)"),
                f"θ = {d2.slope_angle_deg}° | {'OK' if d2.is_ok else 'NG'}",
                d2.is_ok,
            ),
        ]
        if c.landing_beam_end_conn is not None:
            lbc = c.landing_beam_end_conn
            d2_steps.append((
                "اتصال مفصلی دو سر تیر نیم‌طبقه به ستون (حالت غیرجداشده)",
                _mv("V", "u,LB") + _mr(f" = {lbc.ru_kN:.2f} kN   ⇒   2×{lbc.angle_profile} (L={lbc.angle_length_mm:.0f}mm)   |   ")
                + _mv("a", "w,A") + _mr(f" = {lbc.aw_a_sel_mm:.0f} mm  ,  ") + _mv("a", "w,B") + _mr(f" = {lbc.aw_b_sel_mm:.0f} mm"),
                "DETAIL LB-COL (OK)" if lbc.is_ok else "NG",
                lbc.is_ok,
            ))
        b.add_mathcad_block(d2_steps)

        d4 = c.detail4_shear_wall
        b.add_step_banner(f"پ) {d4.conn_code}: {d4.title_fa}", "ACI 318 فصل ۱۷ و مبحث نهم")
        d4_steps = [
            (
                "صفحه مدفون، انکرها، دو نبشی جان و نشیمن زیر بال",
                _mr(f"PL {d4.plate_h_mm:.0f}×{d4.plate_w_mm:.0f}×{d4.plate_t_mm:.0f} mm   |   {d4.anchor_count}×M{d4.anchor_diam_mm:.0f} (hef ≥ {d4.anchor_hef_mm:.0f} mm)   |   Web {d4.web_angles} + Seat {d4.seat_angle}"),
                f"برشگیر: {d4.shear_connector_note}",
                None,
            ),
            (
                "اندرکنش برش و کشش انکرها (با همپوشانی مخروط بتن)",
                _mv("V", "u,b") + _mr(f" = {d4.vu_per_anchor_kN:.2f} kN  ,  ") + _mv("T", "u,b") + _mr(f" = {d4.tu_max_anchor_kN:.2f} kN   ⇒   ")
                + _mparen(_mfrac(_mv("T", "u"), _mv("φN", "n"))) + _mv("", "", "5/3") + _mr(" + ")
                + _mparen(_mfrac(_mv("V", "u"), _mv("φV", "n"))) + _mv("", "", "5/3")
                + _mr(f" = {d4.interaction_dcr:.3f} ≤ 1.0"),
                "قبول (OK)" if d4.is_ok else "رد (NG)",
                d4.is_ok,
            ),
        ]
        b.add_mathcad_block(d4_steps)

        df = c.detail_footing
        p6 = c.detail_p6_sliding
        b.add_step_banner("ت) صفحه ستون پای رمپ روی فونداسیون  و  اتصال لغزشی جداسازی‌شده پیوست ۶ استاندارد ۲۸۰۰", "مبحث ۱۰ و پیوست ۶")
        fp6_steps = [
            (
                "صفحه ستون و انکربولت‌های پای اولین رمپ (DETAIL FOOTING)",
                _mr(f"PL {df.plate_l_mm:.0f}×{df.plate_b_mm:.0f}×{df.plate_t_mm:.0f} mm  |  {df.anchor_count}×M{df.anchor_diam_mm:.0f} (L={df.anchor_hef_mm:.0f}mm)  |  ")
                + _mv("f", "p") + _mr(f" = {df.bearing_stress_mpa:.2f} ≤ {df.bearing_capacity_mpa:.2f} MPa"),
                "قبول (OK)" if df.is_ok else "رد (NG)",
                df.is_ok,
            ),
            (
                "مشخصات اتصال لغزشی پیوست ۶ (دستک + بالشتک + سوراخ لوبیایی)",
                _mr(f"Gap = {p6.seismic_gap_mm:.0f} mm  |  ") + _mv("L", "slot") + _mr(f" = {p6.slot_length_mm:.0f} mm (2×M{p6.bolt_diam_mm:.0f})  |  ")
                + _mv("N", "seat") + _mr(f" = {p6.seat_bearing_len_mm:.0f} mm  |  Pad t = {p6.pad_thickness_mm:.0f} mm"),
                "پیوست ۶ بند پ۶-۱-۴-۷",
                p6.is_ok,
            ),
        ]
        b.add_mathcad_block(fp6_steps)

        all_conn_rows: List[List[str]] = []
        for det_obj in [d1, d2, d4, df, p6] + ([c.landing_beam_end_conn] if c.landing_beam_end_conn else []):
            for ck in det_obj.checks:
                all_conn_rows.append([
                    det_obj.conn_code, ck.name, ck.clause,
                    f"{ck.demand:.2f}", f"{ck.capacity:.2f} {ck.unit}", f"{ck.dcr:.3f}",
                    "OK" if ck.is_ok else "NG",
                ])
        b.make_table(["تیپ اتصال", "عنوان کنترل آیین‌نامه‌ای", "بند", "نیاز", "ظرفیت", "D/C", "وضعیت"], all_conn_rows, status_col=6)

        if p6.recommendations:
            b.add_p("الزامات اجرایی الزامی جداسازی لرزه‌ای راهپله (پیوست ۶ استاندارد ۲۸۰۰):", bold=True, color=b.NAVY)
            for rec in p6.recommendations:
                b.add_p(f"• {rec}", size=9.6, color=b.SLATE)


# ==============================================================================
# ۳. تولید فایل Word مستقل و آماده چاپ برای راهپله فولادی (دکمه Word در منوی ۹)
# ==============================================================================
def export_staircase_word_docx(
    pkg: StaircaseDesignPackage,
    output_path: str | Path,
    project_name: str = "SteelConnPro_Staircase",
) -> Path:
    """تولید دفترچه محاسبات مستقل و فوق‌تشریحی راهپله فولادی (.docx با OMML و نمودارهای Matplotlib)."""
    log = get_logger("StairWord")
    out_path = Path(output_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    doc = Document()
    b = _CalcDocBuilder(doc)

    b.add_h(f"دفترچه محاسبات تشریحی راهپله فولادی — پروژه {project_name}", level=0, size=17)
    b.add_p(
        f"تاریخ تولید: {datetime.now().strftime('%Y-%m-%d  %H:%M')}  |  نرم‌افزار: SteelConnPro v2.0",
        size=9.5, color=b.SLATE,
    )
    b.add_p(
        "مراجع آیین‌نامه‌ای: مباحث سوم، چهارم، ششم، نهم و دهم مقررات ملی ساختمان، پیوست ششم استاندارد ۲۸۰۰ (ویرایش چهارم)، AISC 360 و ACI 318.",
        size=9.5, color=b.SLATE,
    )

    a = pkg.architecture
    s = pkg.stringer
    lb = pkg.landing_beam
    sum_rows = [
        ["ابعاد خالص باکس / ابعاد اشغالی پله", f"{a.box_length_clear_m:.2f}×{a.box_width_clear_m:.2f} m  (اشغالی: {a.used_length_m or a.box_length_clear_m:.2f}×{a.used_width_m or a.box_width_clear_m:.2f} m)"],
        ["ارتفاع طبقه و چیدمان پله", f"H = {a.story_height_m:.2f} m  |  {a.n_risers_total} پله ({a.riser_h_cm:.2f}×{a.tread_b_cm:.1f} cm)  |  2h+b = {a.blondel_2h_plus_b_cm:.2f} cm"],
        ["بار مرده رمپ / پاگرد / زنده", f"رمپ: {pkg.loading.ramp_dead_total_kg_m2:.1f} kg/m²  |  پاگرد: {pkg.loading.landing_dead_total_kg_m2:.1f} kg/m²  |  زنده: {pkg.loading.live_load_kN_m2:.1f} kN/m²"],
        ["مقطع شمشیری نهایی و تیر نیم‌طبقه", f"شمشیری: {s.profile_name} (Max D/C = {s.max_dcr:.3f})  |  تیر پاگرد: {lb.profile_name} (Max D/C = {lb.max_dcr:.3f})"],
        ["اتصال دو نبشی جان (DETAIL 1)", f"2×{pkg.connections.detail1_double_angle.angle_profile} (L={pkg.connections.detail1_double_angle.angle_length_mm:.0f}mm) | جوش A={pkg.connections.detail1_double_angle.aw_a_sel_mm:.0f}, B={pkg.connections.detail1_double_angle.aw_b_sel_mm:.0f} mm"],
        ["جداسازی لرزه‌ای پیوست ۶ استاندارد ۲۸۰۰", f"درز جداسازی = {a.seismic_gap_p6_mm:.0f} mm | سوراخ لوبیایی = {pkg.connections.detail_p6_sliding.slot_length_mm:.0f} mm | نشیمن = {pkg.connections.detail_p6_sliding.seat_bearing_len_mm:.0f} mm"],
    ]
    b.make_table(["خلاصه مشخصات طرح راهپله", "مقدار نهایی"], sum_rows)

    add_staircase_chapter(b, pkg, chapter_num=1, start_on_new_page=False)

    doc.save(out_path)
    log.info(f"✔ دفترچه محاسبات راهپله فولادی ذخیره شد: {out_path}")
    return out_path