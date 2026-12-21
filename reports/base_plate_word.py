# -*- coding: utf-8 -*-
"""
reports/base_plate_word.py
دفترچه محاسبات تشریحی فارسی (به سبک MathCAD با معادلات بومی OMML و شماتیک ۱۸۰ DPI)
برای طراحی کف‌ستون‌های فولادی و CFT (روش LRFD)
مطابق مبحث دهم (بندهای ۱۰-۲-۹-۸ و ۱۰-۳-۲-۱۴)، راهنمای AISC Design Guide 1 و فصل ۱۷ کتاب دکتر اصغری.
"""

from __future__ import annotations

import math
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any, List, Optional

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


def _draw_base_plate_png(r: Any, type_id: str, out_png: Path) -> Optional[Path]:
    """ترسیم شماتیک ۲بعدی ۱۸۰ DPI از پلان و نمای جانبی کف‌ستون (ورق، ستون، لچکی، میل‌مهار، گروت، بلوک اتکا Y و کلید برشی)."""
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from matplotlib.patches import Circle, Polygon, Rectangle
    except Exception:
        return None

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(9.2, 4.0), dpi=180)
    B = max(300.0, float(r.B_mm))
    D = max(300.0, float(r.D_mm))
    dc = max(120.0, float(r.col_d_mm))
    bfc = max(120.0, float(r.col_bf_mm))
    tfc = max(10.0, float(r.col_tf_mm))
    twc = max(8.0, float(r.col_tw_mm))
    edge = max(40.0, float(r.edge_dist_mm))
    tp = max(15.0, float(r.tp_mm))
    gr = max(40.0, float(r.grout_mm))
    Y = float(r.Y_mm or 0.0)

    # ── چپ: پلان کف‌ستون ──
    ax1.add_patch(Rectangle((-B / 2, -D / 2), B, D, fc="#e2e8f0", ec="#0f172a", lw=1.8))
    if Y > 1.0:
        ax1.add_patch(Rectangle((B / 2 - min(B, Y), -D / 2), min(B, Y), D, fc="#bbf7d0", ec="none", alpha=0.55))
    if str(r.shape_family).upper() in ("BOX", "CFT", "HSS"):
        ax1.add_patch(Rectangle((-dc / 2, -bfc / 2), dc, bfc, fc="#93c5fd" if r.is_cft else "#38bdf8", ec="#1e3a8a", lw=1.6))
        ax1.add_patch(Rectangle((-dc / 2 + twc, -bfc / 2 + tfc), max(20, dc - 2 * twc), max(20, bfc - 2 * tfc),
                                fc="#cbd5e1" if r.is_cft else "#ffffff", ec="#1e3a8a", lw=1.0))
    else:
        ax1.add_patch(Rectangle((-dc / 2, -bfc / 2), tfc, bfc, fc="#38bdf8", ec="#1e3a8a", lw=1.2))
        ax1.add_patch(Rectangle((dc / 2 - tfc, -bfc / 2), tfc, bfc, fc="#38bdf8", ec="#1e3a8a", lw=1.2))
        ax1.add_patch(Rectangle((-dc / 2 + tfc, -twc / 2), max(10, dc - 2 * tfc), twc, fc="#38bdf8", ec="#1e3a8a", lw=1.2))

    if r.has_stiffeners:
        ts = max(10.0, float(r.stiffener_thk_mm))
        b1 = max(20.0, 0.5 * (B - dc))
        d1 = max(20.0, 0.5 * (D - bfc))
        y_st = list(getattr(r, "stiffener_y_positions_mm", None) or [])
        if not y_st:
            y_st = [-(bfc / 2 - ts / 2), 0.0, (bfc / 2 - ts / 2)] if r.stiffener_count_critical >= 3 else [-(bfc / 2 - ts / 2), (bfc / 2 - ts / 2)]
        for ys in y_st:
            ax1.add_patch(Rectangle((-B / 2, ys - ts / 2), b1, ts, fc="#f97316", ec="#7c2d12", lw=0.9))
            ax1.add_patch(Rectangle((dc / 2, ys - ts / 2), b1, ts, fc="#f97316", ec="#7c2d12", lw=0.9))
        x_st = list(getattr(r, "stiffener_x_positions_mm", None) or [])
        if x_st and d1 >= 45.0:
            for xs in x_st:
                ax1.add_patch(Rectangle((xs - ts / 2, -D / 2), ts, d1, fc="#f97316", ec="#7c2d12", lw=0.9))
                ax1.add_patch(Rectangle((xs - ts / 2, bfc / 2), ts, d1, fc="#f97316", ec="#7c2d12", lw=0.9))

    rb = max(10.0, 0.5 * float(r.anchor_diam_draw_mm or 20.0))
    _coords = list(getattr(r, 'anchor_coords_mm', None) or [])
    if not _coords:
        from design.base_plate import compute_anchor_coords_mm
        _coords = compute_anchor_coords_mm(B, D, edge, int(r.n_anchors_total or 4), getattr(r, 'anchor_layout_pattern', 'TWO_SIDED'))[0]
    for ax_x, ay_y in _coords:
        ax1.add_patch(Circle((ax_x, ay_y), rb, fc="#dc2626", ec="#7f1d1d", lw=1.0))

    if r.air_vent_hole_mm >= 40.0:
        ax1.add_patch(Circle((0.0, 0.0), 25.0, fc="#ffffff", ec="#0284c7", lw=1.2, ls="--"))

    pad = 0.22 * max(B, D)
    ax1.set_xlim(-B / 2 - pad, B / 2 + pad)
    ax1.set_ylim(-D / 2 - pad, D / 2 + pad)
    ax1.set_aspect("equal")
    ax1.set_title(f"Plan: {type_id} — PL {B:.0f}x{D:.0f}x{tp:.0f} | {r.n_anchors_total}D{r.anchor_diam_draw_mm:.0f} ({r.anchor_grade})", fontsize=8.5, fontweight="bold")
    ax1.set_xlabel(f"B = {B:.0f} mm (Y = {Y:.0f} mm)", fontsize=8)
    ax1.set_ylabel(f"D = {D:.0f} mm", fontsize=8)
    ax1.grid(True, ls=":", alpha=0.35)

    # ── راست: نمای جانبی ──
    emb = min(500.0, max(260.0, float(r.anchor_embed_mm or 500.0) * 0.6))
    hs = float(r.stiffener_height_mm or 0.0) if r.has_stiffeners else 0.0
    col_h = max(320.0, hs + 140.0)
    ax2.add_patch(Rectangle((-B * 0.72, -gr - emb - 80), B * 1.44, emb + 80, fc="#cbd5e1", ec="#475569", lw=1.2, hatch="///", alpha=0.55))
    ax2.add_patch(Polygon([(-B / 2 - 20, -gr), (B / 2 + 20, -gr), (B / 2, 0), (-B / 2, 0)], fc="#fde68a", ec="#b45309", lw=1.1))
    ax2.add_patch(Rectangle((-B / 2, 0), B, tp, fc="#64748b", ec="#0f172a", lw=1.6))
    ax2.add_patch(Rectangle((-dc / 2, tp), dc, col_h, fc="#38bdf8", ec="#1e3a8a", lw=1.5, alpha=0.85))
    if r.has_stiffeners and hs > 20.0:
        b1 = max(20.0, 0.5 * (B - dc))
        top_w = min(50.0, 0.35 * b1)
        ax2.add_patch(Polygon([(-B / 2, tp), (-dc / 2, tp), (-dc / 2, tp + hs), (-dc / 2 - top_w, tp + hs), (-B / 2, tp + 0.28 * hs)], fc="#fb923c", ec="#9a3412", lw=1.2))
        ax2.add_patch(Polygon([(dc / 2, tp), (B / 2, tp), (B / 2, tp + 0.28 * hs), (dc / 2 + top_w, tp + hs), (dc / 2, tp + hs)], fc="#fb923c", ec="#9a3412", lw=1.2))
    if r.has_shear_key:
        sk_l = min(emb * 0.85, max(160.0, float(r.shear_key_length_mm or 220.0)))
        sk_w = min(dc * 0.55, 180.0)
        ax2.add_patch(Rectangle((-sk_w / 2, -sk_l), sk_w, sk_l, fc="#0ea5e9", ec="#0369a1", lw=1.4))
        ax2.text(0, -sk_l - 35, f"SK: {r.shear_key_profile} L={r.shear_key_length_mm:.0f}", ha="center", va="top", fontsize=7.5, color="#0369a1", fontweight="bold")
    for sx in (-1.0, 1.0):
        ax_x = sx * (B / 2 - edge)
        ax2.plot([ax_x, ax_x], [-gr - emb * 0.85, tp + 95], color="#dc2626", lw=2.6)
        if r.anchor_end_type.startswith("HEADED"):
            ax2.add_patch(Rectangle((ax_x - 36, -gr - emb * 0.85 - 12), 72, 14, fc="#dc2626", ec="#7f1d1d", lw=0.9))
        else:
            ax2.plot([ax_x, ax_x - sx * 55], [-gr - emb * 0.85, -gr - emb * 0.85], color="#dc2626", lw=2.6)
    if Y > 1.0 and r.fup_mpa > 0.1:
        y_len = min(B, Y)
        h_blk = 65.0
        if str(r.bearing_method).upper() == "TRIANGULAR" and r.regime != "PURE_AXIAL":
            pts = [(B / 2 - y_len, -gr - emb - 80), (B / 2, -gr - emb - 80), (B / 2, -gr - emb - 80 + h_blk)]
        else:
            pts = [(B / 2 - y_len, -gr - emb - 80), (B / 2, -gr - emb - 80), (B / 2, -gr - emb - 80 + h_blk), (B / 2 - y_len, -gr - emb - 80 + h_blk)]
        ax2.add_patch(Polygon(pts, fc="#16a34a", ec="#14532d", alpha=0.45, lw=1.1))
        ax2.text(B / 2 - y_len / 2, -gr - emb - 45, f"fup={r.fup_mpa:.1f} MPa", ha="center", va="center", fontsize=7, color="#14532d", fontweight="bold")

    ax2.set_xlim(-B * 0.78, B * 0.78)
    ax2.set_ylim(-gr - emb - 105, tp + col_h + 45)
    ax2.set_aspect("equal")
    ax2.set_title(f"Elevation ({r.fixity_mode} / {r.bearing_method} | Grout={gr:.0f}mm)", fontsize=8.5, fontweight="bold")
    ax2.grid(True, ls=":", alpha=0.35)

    plt.tight_layout()
    fig.savefig(out_png, dpi=180)
    plt.close(fig)
    return out_png


def add_base_plate_chapter(
    b: _CalcDocBuilder,
    bp_summary: Any,
    chapter_num: int = 12,
    embed_schematics: bool = True,
    start_on_new_page: bool = True,
    max_detailed_types: int = 12,
) -> None:
    """افزودن فصل جامع طراحی و کنترل کف‌ستون‌ها (Base Plate — LRFD) به دفترچه Word."""
    if bp_summary is None or not getattr(bp_summary, "types", None):
        return
    if start_on_new_page:
        b.doc.add_page_break()

    p = bp_summary.params
    b.add_h(f"{chapter_num}. تحلیل و طراحی کف‌ستون‌های سازه (Base Plate — روش LRFD)", level=1, size=14.5)
    b.add_p(
        f"در این فصل کلیه ستون‌های متکی بر پی پروژه ({bp_summary.total_base_columns} ستون در قالب {len(bp_summary.types)} تیپ کارگاهی) "
        f"مطابق مبحث دهم مقررات ملی ساختمان (ویرایش ۱۴۰۱ — بندهای ۱۰-۲-۹-۸ و ۱۰-۳-۲-۱۴)، راهنمای طراحی AISC Design Guide 1 و فصل ۱۷ کتاب دکتر اصغری "
        f"با روش توزیع تنش اتکایی «{'یکنواخت (اصلی)' if p.bearing_method == 'UNIFORM' else 'مثلثی (ضمیمه B)'}» و تکیه‌گاه «{'گیردار (FIXED)' if p.fixity_mode == 'FIXED' else 'مفصلی (PINNED)'}» طراحی شده‌اند.",
        size=10.0,
    )

    b.make_table(
        ["پارامتر مبنای طرح کف‌ستون", "مقدار", "مرجع آیین‌نامه‌ای"],
        [
            ["بتن پی (f'c) و ضخامت پی (h)", f"C{p.fc_mpa:.0f} (f'c={p.fc_mpa:.0f} MPa) | h={p.pedestal_height_mm:.0f} mm", "مبحث ۹ و بند ۱۰-۲-۹-۸"],
            ["ملات گروت زیر کف‌ستون", f"ضخامت {p.grout_thickness_mm:.0f} mm (40–80mm) | حداقل f'cg ≥ {2*p.fc_mpa:.0f} MPa", "مبحث ۱۰ (صفحه ۴۶۹–۴۷۰)"],
            ["مصالح ورق کف‌ستون و الکترود جوش", f"Fy = {p.plate_fy_mpa:.0f} MPa | الکترود E7018 (Fue = {p.electrode_fu_mpa:.0f} MPa)", "بند ۱۰-۳-۲-۱-۶"],
            ["رده میل‌مهار (Anchor Rod)", f"{p.anchor_grade} | حداقل ۴Ø۲۰ | سوراخ استاندارد db+6 mm", "جدول ۱۷-۱ و مبحث ۱۰"],
            ["الزامات لرزه‌ای بند ۱۰-۳-۲-۱۴", "فعال (Ω0E، سقف 1.1RyFyZ و 2RyFyZ/H، کف FyZ/H + مهاربند)" if p.apply_seismic_10_3_2_14 else "غیرفعال", "بند ۱۰-۳-۲-۱۴ مبحث دهم"],
            ["آمار تجمیعی پروژه", f"{bp_summary.total_base_columns} ستون | {bp_summary.total_anchors:,} میل‌مهار | وزن کل ≈ {bp_summary.total_steel_weight_kg:,.0f} kg", "لیستوفر کارگاهی"],
        ],
    )

    b.add_h(f"{chapter_num}-۱. جدول خلاصه تیپ‌بندی اجرایی کف‌ستون‌ها (BP-1 تا BP-{len(bp_summary.types)})", level=2, size=12)
    t_rows = []
    for grp in bp_summary.types:
        r = grp.design_result
        st_txt = f"{r.stiffener_count_total}×PL{r.stiffener_thk_mm:.0f} (h={r.stiffener_height_mm:.0f})" if r.has_stiffeners else "بدون لچکی"
        sk_txt = f"{r.shear_key_profile} (L={r.shear_key_length_mm:.0f})" if r.has_shear_key else "-"
        t_rows.append([
            grp.type_id, grp.section_name, str(grp.member_count),
            f"PL {r.B_mm:.0f}×{r.D_mm:.0f}×{r.tp_mm:.0f}",
            f"{r.n_anchors_total}Ø{r.anchor_diam_draw_mm:.0f} ({r.anchor_grade})",
            st_txt, sk_txt, f"{r.max_dcr:.2f}",
            "قبول (OK)" if r.is_ok else "نیاز به بازنگری (NG)",
        ])
    b.make_table(
        ["تیپ", "مقطع ستون", "تعداد", "ورق کف‌ستون (mm)", "میل‌مهارها", "سخت‌کننده (لچکی)", "کلید برشی", "Max D/C", "وضعیت"],
        t_rows, status_col=8,
    )

    b.add_h(f"{chapter_num}-۲. محاسبات تشریحی گام‌به‌گام تیپ‌های شاخص کف‌ستون (LRFD)", level=2, size=12)
    with tempfile.TemporaryDirectory() as td:
        for grp in bp_summary.types[:max_detailed_types]:
            r = grp.design_result
            b.add_step_banner(
                f"تیپ {grp.type_id} — ستون {grp.section_name} ({grp.member_count} عدد | شاخص: {r.col_label} در {r.story})",
                f"PL {r.B_mm:.0f}×{r.D_mm:.0f}×{r.tp_mm:.0f} | {r.n_anchors_total}Ø{r.anchor_diam_draw_mm:.0f} ({r.anchor_grade}) | {'قبول (OK)' if r.is_ok else 'رد (NG)'}",
            )
            if embed_schematics:
                png_p = _draw_base_plate_png(r, grp.type_id, Path(td) / f"bp_{grp.type_id}.png")
                if png_p and png_p.exists():
                    par = b.doc.add_paragraph()
                    par.alignment = WD_ALIGN_PARAGRAPH.CENTER
                    par.add_run().add_picture(str(png_p), width=Inches(6.2))

            steps = [
                (
                    "۱) نیروهای طراحی پای ستون (بند ۱۰-۳-۲-۱۴ و معادل‌سازی دومحوره شکل ۱۷-۴۴)",
                    _mv("P", "u") + _mr(f" = {r.pu_design_kN:.1f} kN  |  ")
                    + _mv("M", "eq") + _mr(f" = {r.beta_biaxial:.3f}·√({r.mux_design_kNm:.1f}²+{r.muy_design_kNm:.1f}²) = {r.meq_design_kNm:.1f} kN·m  |  ")
                    + _mv("V", "eq") + _mr(f" = {r.veq_design_kN:.1f} kN"),
                    f"منبع: {r.demand_source}", None,
                ),
                (
                    "۲) مقاومت اتکایی تکیه‌گاه بتنی (بند ۱۰-۲-۹-۸ و رابطه ۱۷-۱)",
                    _mv("F", "p") + _mr(f" = 0.85·{p.fc_mpa:.0f}·") + _msqrt(_mfrac(_mr(f"{r.A2_mm2:.0f}"), _mr(f"{r.A1_mm2:.0f}")))
                    + _mr(f" ≤ 1.7·{p.fc_mpa:.0f}  ⇒  φc·Fp = 0.65×{r.Fp_mpa:.2f} = {r.phi_Fp_mpa:.2f} MPa"),
                    f"A1={r.B_mm:.0f}×{r.D_mm:.0f} mm²", True,
                ),
                (
                    f"۳) تعادل استاتیکی اتکا ({r.bearing_method} — رژیم {r.regime})",
                    _mr(f"e = {r.e_mm:.1f} mm  |  ") + _mv("e", "crit") + _mr(f" = {r.e_crit_mm:.1f} mm  ⇒  ")
                    + _mr(f"Y = {r.Y_mm:.1f} mm  |  ") + _mv("f", "up") + _mr(f" = {r.fup_mpa:.2f} ≤ {r.phi_Fp_mpa:.2f} MPa  |  ")
                    + _mv("T", "u") + _mr(f" = {r.Tu_kN:.1f} kN"),
                    f"D/C اتکا = {(r.fup_mpa / max(0.1, r.phi_Fp_mpa)):.3f}", r.fup_mpa <= r.phi_Fp_mpa + 1e-6,
                ),
            ]
            if not r.has_stiffeners:
                steps.append((
                    "۴) ضخامت ورق کف‌ستون بدون سخت‌کننده (LRFD — φ=0.9)",
                    _mv("t", "p,req") + _mr(f" = {r.tp_unstiffened_req_mm:.2f} mm  ⇒  ")
                    + _mv("t", "p,sel") + _mr(f" = {r.tp_mm:.0f} mm  (m={r.m_mm:.1f}, n={r.n_mm:.1f}, int={r.lambda_n_prime_mm:.1f} mm)"),
                    "قبول (OK)" if r.tp_mm >= r.tp_unstiffened_req_mm - 1e-6 else "رد (NG)",
                    r.tp_mm >= r.tp_unstiffened_req_mm - 1e-6,
                ))
            else:
                steps.append((
                    "۴) طراحی سخت‌کننده‌ها (لچکی‌ها — تئوری خطوط تسلیم و مقطع مرکب T، گام ۱۰)",
                    _mr(f"tp = {r.tp_mm:.0f} mm (به‌جای {r.tp_unstiffened_req_mm:.1f} mm) | {r.stiffener_count_total}×PL{r.stiffener_thk_mm:.0f} (hs={r.stiffener_height_mm:.0f} mm) | awc={r.weld_stiff_to_col_mm:.0f}, awp={r.weld_stiff_to_plate_mm:.0f} mm"),
                    f"D/C چشمه‌ها={r.stiffener_dcr_plate:.2f} | برش={r.stiffener_dcr_shear:.2f} | خمش={r.stiffener_dcr_flexure:.2f} | جریان برش={r.stiffener_dcr_shearflow:.2f}",
                    max(r.stiffener_dcr_plate, r.stiffener_dcr_shear, r.stiffener_dcr_flexure, r.stiffener_dcr_shearflow) <= 1.0 + 1e-6,
                ))
            steps.append((
                "۵) کنترل اندرکنش برش، کشش و خمش موضعی میل‌مهارها (شکل ۱۷-۲۰)",
                _mr(f"{r.n_anchors_total}Ø{r.anchor_diam_draw_mm:.0f} ({r.anchor_grade}, Fu={r.anchor_fu_mpa:.0f} MPa) | ")
                + _mv("f", "uv") + _mr(f"={r.anchor_fuv_mpa:.1f} | ")
                + _mv("f", "ut") + _mr(f"={r.anchor_fta_mpa:.1f}+{r.anchor_ftb_mpa:.1f}={r.anchor_fut_mpa:.1f} MPa"),
                f"D/C_t={r.anchor_dcr_t:.3f} | D/C_v={r.anchor_dcr_v:.3f} | دفن {r.anchor_embed_mm:.0f}mm ({r.anchor_end_plate_mm})",
                max(r.anchor_dcr_t, r.anchor_dcr_v) <= 1.0 + 1e-6,
            ))
            if r.has_shear_key:
                steps.append((
                    "۶) طراحی کلید برشی زیر ورق کف‌ستون (گام ۹، شکل ۱۷-۲۶)",
                    _mr(f"مقطع {r.shear_key_profile} به طول L={r.shear_key_length_mm:.0f} mm (گروت G={r.grout_mm:.0f} mm)"),
                    f"D/C اتکا={r.shear_key_dcr_bearing:.2f} | برش={r.shear_key_dcr_shear:.2f} | خمش={r.shear_key_dcr_flexure:.2f}",
                    max(r.shear_key_dcr_bearing, r.shear_key_dcr_shear, r.shear_key_dcr_flexure) <= 1.0 + 1e-6,
                ))
            steps.append((
                "۷) جزئیات اجرایی مبحث ۹ و ۱۰ (جوش پای ستون، سوراخ هواگیری و خاموت دورپیچ)",
                _mr(f"سوراخ میل‌مهار Ø{r.hole_diam_mm:.0f}mm | هواگیری {'Ø50mm' if r.air_vent_hole_mm >= 40 else 'ندارد'} | {r.confinement_ties_spec}"),
                r.weld_col_to_plate_spec, True,
            ))
            b.add_mathcad_block(steps)


def export_base_plate_word_docx(
    bp_summary: Any,
    filepath: str | Path,
    project_name: str = "SteelPro",
    embed_schematics: bool = True,
) -> Path:
    """تولید دفترچه محاسبات مستقل Word برای کف‌ستون‌های پروژه."""
    log = get_logger("BasePlateWord")
    out_p = Path(filepath)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    with debug_step(f"تولید دفترچه محاسبات Word کف‌ستون‌ها: {out_p.name}", "BasePlateWord"):
        doc = Document()
        b = _CalcDocBuilder(doc)
        b.add_h(f"دفترچه محاسبات طراحی کف‌ستون‌ها (Base Plate — LRFD) — پروژه {project_name}", level=1, size=16.0)
        b.add_p(
            f"تاریخ تولید: {datetime.now().strftime('%Y-%m-%d %H:%M')}  |  آیین‌نامه: مبحث دهم مقررات ملی ساختمان (ویرایش ۱۴۰۱ — بندهای ۱۰-۲-۹-۸ و ۱۰-۳-۲-۱۴) و AISC Design Guide 1",
            size=10.0,
        )
        add_base_plate_chapter(b, bp_summary, chapter_num=1, embed_schematics=embed_schematics, start_on_new_page=False)
        doc.save(out_p)
        log.info(f"✔ دفترچه محاسبات کف‌ستون ذخیره شد: {out_p}")
    return out_p
