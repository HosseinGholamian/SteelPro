# -*- coding: utf-8 -*-
"""
reports/continuous_word.py
دفترچه محاسبات تشریحی فارسی برای «اتصالات پیوسته تیر روی تیر (Alt 1 و Alt 2)»
به سبک MathCAD با معادلات بومی Word (OMML — Cambria Math) و شماتیک‌های ۲بعدی مهندسی (Matplotlib 180 DPI)
منطبق با مبحث دهم مقررات ملی ساختمان ایران (ویرایش ۱۴۰۱) و آیین‌نامه AISC 360-16.
"""

from __future__ import annotations

import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Inches

from core.logger import debug_step, get_logger
from reports.word_exporter import (
    _CalcDocBuilder,
    _mfrac,
    _mparen,
    _mr,
    _mv,
)


def _draw_continuous_schematic_png(grp: Any, out_png: Path) -> Optional[Path]:
    """ترسیم شماتیک ۲بعدی تمیز (۱۸۰ DPI) برای نمای جانبی اتصال پیوسته تیر (Alt 1 یا Alt 2)."""
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from matplotlib.patches import Polygon, Rectangle
    except Exception:
        return None

    dr = grp.design_result
    if dr is None:
        return None
    g = dr.geometry or {}
    alt = str(grp.alt_mode or "ALT1").upper()

    fig, ax = plt.subplots(figsize=(7.0, 3.6), dpi=180)
    fig.patch.set_facecolor("#ffffff")
    ax.set_facecolor("#f8fafc")

    # تیر اصلی (وسط — مقطع برش‌خورده I)
    bf_m = 1.6
    d_m = 3.6
    tf_m = 0.24
    tw_m = 0.20
    y_tos = 3.8
    d_c = d_m if alt == "ALT2" else 2.25
    tf_c = 0.20

    # مقطع تیر اصلی
    ax.add_patch(Rectangle((-bf_m / 2, y_tos - tf_m), bf_m, tf_m, fc="#475569", ec="#0f172a", lw=1.2, hatch="///"))
    ax.add_patch(Rectangle((-tw_m / 2, y_tos - d_m + tf_m), tw_m, d_m - 2 * tf_m, fc="#475569", ec="#0f172a", lw=1.2, hatch="///"))
    ax.add_patch(Rectangle((-bf_m / 2, y_tos - d_m), bf_m, tf_m, fc="#475569", ec="#0f172a", lw=1.2, hatch="///"))

    # دو تکه تیر عبوری
    for sgn in (-1.0, 1.0):
        x_in = sgn * (tw_m / 2 + 0.14)
        x_out = sgn * 4.4
        xl0, xl1 = min(x_in, x_out), max(x_in, x_out)
        ax.add_patch(Rectangle((xl0, y_tos - d_c), xl1 - xl0, d_c, fc="#bae6fd", ec="#0369a1", lw=1.2, alpha=0.55))
        # خط بال‌ها
        x_fl_in = sgn * (bf_m / 2 + 0.12)
        xf0, xf1 = min(x_fl_in, x_out), max(x_fl_in, x_out)
        ax.add_patch(Rectangle((xf0, y_tos - tf_c), xf1 - xf0, tf_c, fc="#0284c7", ec="#0f172a", lw=1.0))
        ax.add_patch(Rectangle((xl0 if alt == "ALT1" else xf0, y_tos - d_c), (xl1 - xl0) if alt == "ALT1" else (xf1 - xf0), tf_c, fc="#0284c7", ec="#0f172a", lw=1.0))

    # ورق پیوستگی بال فوقانی
    l_top_p = bf_m + 3.0
    t_top_p = 0.24
    ax.add_patch(Rectangle((-l_top_p / 2, y_tos), l_top_p, t_top_p, fc="#facc15", ec="#854d0e", lw=1.3))
    ax.text(
        0.0, y_tos + t_top_p + 0.22,
        f"Top PL {int(g.get('top_plate_length_mm', 900))}x{int(g.get('top_plate_width_mm', 200))}x{int(g.get('top_plate_thk_mm', 30))}  (E70 aw={int(g.get('aw_top_mm', 8))}mm)",
        ha="center", va="bottom", fontsize=8.5, fontweight="bold", color="#713f12",
    )

    # ۴ نبشی جان Lx
    ang_h = d_c - 0.65
    y_am = y_tos - 0.5 * d_c
    for sgn in (-1.0, 1.0):
        ax0 = (tw_m / 2) if sgn > 0 else (-tw_m / 2 - 0.55)
        ax.add_patch(Rectangle((ax0, y_am - ang_h / 2), 0.55, ang_h, fc="#34d399", ec="#065f46", lw=1.1, alpha=0.85))
    ax.text(
        2.4, y_am,
        f"4x {g.get('angle_name', 'L120x120x12')}\nL={int(g.get('angle_length_mm', 400))}mm",
        ha="left", va="center", fontsize=8.0, fontweight="bold", color="#065f46",
    )

    # مسیر بال تحتانی
    if alt == "ALT1":
        y_sb = y_tos - d_c - 0.16
        y_mb = y_tos - d_m + tf_m
        for sgn in (-1.0, 1.0):
            sx0 = (tw_m / 2) if sgn > 0 else (-tw_m / 2 - 1.55)
            ax.add_patch(Rectangle((sx0, y_sb), 1.55, 0.16, fc="#fb923c", ec="#9a3412", lw=1.1))
            pts = [(sgn * tw_m / 2, y_sb), (sgn * (tw_m / 2 + 1.55), y_sb), (sgn * (bf_m / 2 - 0.08), y_mb), (sgn * tw_m / 2, y_mb)]
            ax.add_patch(Polygon(pts, closed=True, fc="#fdba74", ec="#9a3412", lw=1.1, alpha=0.85))
        ax.text(
            0.0, y_tos - d_m - 0.35,
            f"Alt 1: 2x Seat PL {int(g.get('seat_length_mm', 300))}x{int(g.get('seat_width_mm', 200))}x{int(g.get('seat_thk_mm', 10))} + {int(g.get('n_stiff_per_side', 1))}x Stiffener Thk={int(g.get('stiff_thk_mm', 10))}mm",
            ha="center", va="top", fontsize=8.3, fontweight="bold", color="#9a3412",
        )
    else:
        ax.add_patch(Rectangle((-l_top_p / 2, y_tos - d_m - 0.22), l_top_p, 0.22, fc="#fb923c", ec="#9a3412", lw=1.3))
        ax.text(
            0.0, y_tos - d_m - 0.45,
            f"Alt 2: Bot PL {int(g.get('bot_plate_length_mm', 900))}x{int(g.get('bot_plate_width_mm', 200))}x{int(g.get('bot_plate_thk_mm', 20))}",
            ha="center", va="top", fontsize=8.3, fontweight="bold", color="#9a3412",
        )

    ax.set_title(f"{grp.type_id}  |  {grp.main_section} x {grp.cross_section}  ({alt})  |  Mu={grp.governing_mu_kNm:.1f} kN.m, Vu={grp.governing_vu_kN:.1f} kN", fontsize=9.5, fontweight="bold", color="#0f172a")
    ax.set_xlim(-4.8, 4.8)
    ax.set_ylim(-0.65, 4.75)
    ax.set_aspect("equal")
    ax.axis("off")
    plt.tight_layout()
    fig.savefig(str(out_png), dpi=180, bbox_inches="tight")
    plt.close(fig)
    return out_png


def _add_continuous_omml_calcs(b: _CalcDocBuilder, grp: Any) -> None:
    """درج معادلات مهندسی بومی Word (OMML — Cambria Math) در کادر دو‌ستونه MathCAD."""
    dr = grp.design_result
    if dr is None:
        return
    g = dr.geometry or {}
    c = dr.calcs or {}
    d_eff = float(c.get("d_eff_mm", 500.0) or 500.0)
    ff = float(c.get("ff_flange_kN", 100.0) or 100.0)
    mu = float(grp.governing_mu_kNm or 0.0)
    b_top = float(g.get("top_plate_width_mm", 200.0) or 200.0)
    t_top = float(g.get("top_plate_thk_mm", 30.0) or 30.0)
    fy_p = float(dr.fy_plate_mpa or 240.0)
    phi_pn = 0.90 * fy_p * b_top * t_top / 1000.0
    aw_t = float(g.get("aw_top_mm", 8.0) or 8.0)
    lw_t = float(g.get("top_plate_ext_mm", 300.0) or 300.0)
    fue = float(dr.fue_main_mpa or 480.0)
    phi_rw = 0.75 * 0.60 * fue * 0.707 * aw_t * (2.0 * lw_t + b_top) / 1000.0

    b.add_step_banner("۱. نیروی کششی/فشاری بال و طراحی ورق پیوستگی بال فوقانی (مبحث ۱۰ — LRFD)", f"Ff = {ff:.1f} kN")
    b.add_mathcad_block([
        (
            "نیروی کششی/فشاری بال تیر عبوری (مبحث ۱۰)",
            _mv("F", "f") + _mr(" = ") + _mfrac(_mv("M", "u"), _mv("d", "eff"))
            + _mr(" = ") + _mfrac(_mr(f"{mu:.1f}×1000"), _mr(f"{d_eff:.1f}"))
            + _mr(f" = {ff:.2f} kN"),
            f"Ff = {ff:.1f} kN",
            None,
        ),
        (
            "تسلیم کششی ورق پیوستگی بال فوقانی (AISC J4.1)",
            _mr("φ") + _mv("P", "n") + _mr(f" = 0.90×{fy_p:.0f}×({b_top:.0f}×{t_top:.0f})×10⁻³ = {phi_pn:.1f} kN"),
            f"D/C = {ff / max(1e-6, phi_pn):.3f}",
            phi_pn >= ff,
        ),
        (
            f"مقاومت جوش گوشه ورق بال فوقانی ({dr.electrode_main}, aw={aw_t:.0f}mm)",
            _mr("φ") + _mv("R", "nw") + _mr(f" = 0.75×0.60×{fue:.0f}×0.707×{aw_t:.0f}×")
            + _mparen(_mr(f"2×{lw_t:.0f} + {b_top:.0f}")) + _mr(f" = {phi_rw:.1f} kN"),
            f"D/C = {ff / max(1e-6, phi_rw):.3f}",
            phi_rw >= ff,
        ),
    ])

def add_continuous_beam_chapter(
    b: _CalcDocBuilder,
    continuous_summary: Any,
    chapter_num: int = 1,
    max_detailed_types: int = 30,
    embed_schematics: bool = True,
    start_on_new_page: bool = True,
) -> None:
    """افزودن فصل کامل اتصالات پیوسته تیر روی تیر (Alt 1 & Alt 2) به دفترچه محاسبات Word."""
    if continuous_summary is None or not getattr(continuous_summary, "types", None):
        return

    if start_on_new_page:
        b.doc.add_page_break()

    b.add_h(f"فصل {chapter_num}: طراحی و کنترل LRFD اتصالات پیوسته تیر روی تیر (Alt 1 و Alt 2)", level=1, size=14.5)
    b.add_p(
        f"تعداد کل تقاطع‌های پیوسته شناسایی‌شده: {continuous_summary.total_crossings} تقاطع "
        f"(عمق متفاوت Alt 1: {continuous_summary.total_alt1} مورد  |  هم‌عمق Alt 2: {continuous_summary.total_alt2} مورد)  |  "
        f"تعداد تیپ‌های کارگاهی: {continuous_summary.total_types} تیپ  |  قبول: {continuous_summary.ok_types}  |  بررسی: {continuous_summary.ng_types}",
        size=10.0,
    )

    # جدول خلاصه کلی تیپ‌ها
    b.add_h(f"{chapter_num}-۱. جدول خلاصه تیپ‌های اتصال پیوسته تیر روی تیر", level=2, size=12.0)
    sum_rows = []
    for grp in continuous_summary.types:
        dr = grp.design_result
        c = dr.calcs if dr else {}
        sum_rows.append([
            grp.type_id,
            "Alt 1" if grp.alt_mode == "ALT1" else "Alt 2",
            f"{grp.main_section} × {grp.cross_section}",
            str(len(grp.crossing_ids)),
            f"{grp.governing_mu_kNm:.1f} / {grp.governing_vu_kN:.1f}",
            dr.primary_spec if dr else "-",
            f"{c.get('total_weight_kg', 0):.1f}",
            f"{dr.max_dcr:.3f}" if dr else "-",
            "OK" if (dr and dr.all_checks_ok) else "NG",
        ])
    b.make_table(
        ["شناسه تیپ", "دیتیل", "تیر اصلی × عبوری", "تعداد", "Mu / Vu", "مشخصات قطعات", "وزن (kg)", "Max D/C", "وضعیت"],
        sum_rows,
        status_col=8,
    )

    # محاسبات تفصیلی هر تیپ
    b.add_h(f"{chapter_num}-۲. محاسبات تفصیلی LRFD و لیستوفر قطعات هر تیپ", level=2, size=12.0)
    with tempfile.TemporaryDirectory() as tmpdir:
        for grp in continuous_summary.types[:max_detailed_types]:
            dr = grp.design_result
            if dr is None:
                continue
            b.doc.add_page_break()
            b.add_h(f"تیپ {grp.type_id} — {grp.main_section} × {grp.cross_section} ({grp.alt_mode})", level=2, size=12.5)
            b.add_p(
                f"{grp.conn_title_fa}\n"
                f"تعداد تکرار: {len(grp.crossing_ids)} تقاطع  |  زاویه بحرانی: {dr.demand.angle_deg:.1f}°  |  "
                f"لنگر طرح: {grp.governing_mu_kNm:.1f} kN·m  |  برش طرح: {grp.governing_vu_kN:.1f} kN  |  "
                f"جوش‌ها: {dr.weld_spec}",
                size=9.5,
            )

            if embed_schematics:
                png_p = _draw_continuous_schematic_png(grp, Path(tmpdir) / f"{grp.type_id}.png")
                if png_p and png_p.exists():
                    p_img = b.doc.add_paragraph()
                    p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
                    p_img.add_run().add_picture(str(png_p), width=Inches(5.6))

            _add_continuous_omml_calcs(b, grp)

            b.add_step_banner("جمع‌بندی کنترل‌های آیین‌نامه‌ای LRFD (مبحث ۱۰ / AISC 360)", f"Max D/C = {dr.max_dcr:.3f}")
            chk_rows = [
                [ck.name, ck.clause, f"{ck.demand:.2f}", f"{ck.capacity:.2f} {ck.unit}", f"{ck.dcr:.3f}", "OK" if ck.is_ok else "NG"]
                for ck in dr.checks
            ]
            b.make_table(["عنوان کنترل", "بند آیین‌نامه", "تقاضا", "ظرفیت", "D/C", "وضعیت"], chk_rows, status_col=5)

            if dr.bom_items:
                bom_rows = [
                    [it["part"], it["profile"], str(it["length_mm"]), str(it["qty"]), it["steel"], f"{it['weight_kg']:.2f}"]
                    for it in dr.bom_items
                ]
                b.make_table(["قطعه", "مقطع/ورق", "طول (mm)", "تعداد", "فولاد", "وزن (kg)"], bom_rows)

            for w in (dr.warnings or []):
                b.add_p(f"• {w}", size=9.2, color=b.SLATE)


def export_continuous_beam_word_docx(
    continuous_summary: Any,
    output_path: str | Path,
    project_name: str = "SteelConnPro_Project",
    max_detailed_types: int = 30,
    embed_schematics: bool = True,
) -> Path:
    """تولید دفترچه محاسبات مستقل اتصالات پیوسته تیر روی تیر (.docx با معادلات OMML و شماتیک)."""
    log = get_logger("ContinuousWord")
    out_path = Path(output_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with debug_step(f"تولید دفترچه Word اتصالات پیوسته تیر: {out_path.name}", "ContinuousWord"):
        doc = Document()
        b = _CalcDocBuilder(doc)
        b.add_h(f"دفترچه محاسبات اتصالات پیوسته تیر روی تیر (Alt 1 & Alt 2) — پروژه {project_name}", level=0, size=16.0)
        b.add_p(
            f"تاریخ تولید: {datetime.now().strftime('%Y-%m-%d  %H:%M')}  |  نرم‌افزار: SteelConnPro v2.0  |  روش طراحی: LRFD (مبحث دهم ویرایش ۱۴۰۱ / AISC 360-16)",
            size=9.5, color=b.SLATE,
        )
        add_continuous_beam_chapter(
            b, continuous_summary, chapter_num=1,
            max_detailed_types=max_detailed_types,
            embed_schematics=embed_schematics,
            start_on_new_page=False,
        )
        doc.save(out_path)
        log.info(f"✔ دفترچه Word اتصالات پیوسته تیر ذخیره شد: {out_path}")
    return out_path
