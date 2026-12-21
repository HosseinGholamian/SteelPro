# -*- coding: utf-8 -*-
"""
reports/composite_word.py
دفترچه محاسبات تشریحی فارسی (به سبک MathCAD با معادلات بومی OMML و شماتیک‌های ۱۸۰ DPI)
برای اعضای مختلط سقف (تیرهای مختلط با عرشه فولادی/دال توپر، برشگیر گل‌میخ و ناودانی)
و ستون‌های مختلط پرشده با بتن (CFT و کنترل فشار هیدرواستاتیک بتن‌ریزی)
منطبق با بخش ۱۰-۲-۸-۱۰ مبحث دهم مقررات ملی ساختمان (ویرایش ۱۴۰۱ — روش LRFD).
"""

from __future__ import annotations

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
    _mr,
    _mv,
)


def _draw_composite_beam_png(beam_res: Any, cparams: Any, out_png: Path) -> Optional[Path]:
    """ترسیم شماتیک ۲بعدی ۱۸۰ DPI از برش عرضی تیر مختلط سقف (دال + عرشه/توپر + برشگیر + بلوک فشاری بتن + PNA)."""
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from matplotlib.patches import Polygon, Rectangle
    except Exception:
        return None

    has_deck = (str(cparams.slab_system).upper() == "COMPOSITE_DECK")
    t_top = float(cparams.slab_top_mm or 60.0)
    hr = float(cparams.deck_hr_mm or 70.0) if has_deck else 0.0
    t_tot = t_top + hr
    be_vis = 4.6
    d_vis = 2.6
    bf_vis = 1.35
    tf_vis = 0.22
    tw_vis = 0.16
    s_scale = 1.25 / max(80.0, t_tot)
    hr_v = hr * s_scale
    tt_v = t_top * s_scale
    y_tos = d_vis

    fig, ax = plt.subplots(figsize=(7.2, 3.8), dpi=180)
    fig.patch.set_facecolor("#ffffff")
    ax.set_facecolor("#f8fafc")

    # ۱) مقطع تیر فولادی I
    ax.add_patch(Rectangle((-bf_vis / 2, 0.0), bf_vis, tf_vis, fc="#0284c7", ec="#0f172a", lw=1.2))
    ax.add_patch(Rectangle((-tw_vis / 2, tf_vis), tw_vis, d_vis - 2 * tf_vis, fc="#38bdf8", ec="#0f172a", lw=1.1))
    ax.add_patch(Rectangle((-bf_vis / 2, d_vis - tf_vis), bf_vis, tf_vis, fc="#0284c7", ec="#0f172a", lw=1.2))

    # ۲) دال بتنی + کنگره‌های عرشه
    ax.add_patch(Rectangle((-be_vis / 2, y_tos + hr_v), be_vis, tt_v, fc="#cbd5e1", ec="#334155", lw=1.2, hatch="..."))
    if has_deck and hr_v > 0.05:
        n_ribs = 5
        pitch = be_vis / n_ribs
        pts = []
        for i in range(n_ribs):
            x0 = -be_vis / 2 + i * pitch
            pts.extend([
                (x0, y_tos + hr_v),
                (x0 + 0.16 * pitch, y_tos),
                (x0 + 0.56 * pitch, y_tos),
                (x0 + 0.72 * pitch, y_tos + hr_v),
            ])
        pts.append((be_vis / 2, y_tos + hr_v))
        xs_d, ys_d = zip(*pts)
        ax.plot(xs_d, ys_d, color="#475569", lw=2.0)
        # پر کردن بتن داخل کنگره مرکزی روی تیر
        ax.add_patch(Polygon([(-0.42, y_tos), (0.42, y_tos), (0.58, y_tos + hr_v), (-0.58, y_tos + hr_v)], fc="#e2e8f0", ec="#64748b", lw=0.8, alpha=0.8))

    # ۳) بلوک فشاری بتن a (در حالت پلاستیک)
    a_mm = float(getattr(beam_res, "a_conc_block_mm", 0.0) or 0.0)
    if a_mm > 1.0:
        a_v = min(tt_v, a_mm * s_scale)
        ax.add_patch(Rectangle((-be_vis / 2, y_tos + hr_v + tt_v - a_v), be_vis, a_v, fc="#fb923c", ec="#c2410c", lw=1.0, alpha=0.45))
        ax.text(be_vis / 2 + 0.12, y_tos + hr_v + tt_v - 0.5 * a_v, f"0.85 f'c\na={a_mm:.1f}mm", va="center", ha="left", fontsize=7.5, color="#9a3412", fontweight="bold")

    # ۴) برشگیر (گل‌میخ یا ناودانی)
    if str(beam_res.connector_type).upper() == "CHANNEL":
        ch_h = min(hr_v + tt_v - 0.12, 0.75 * (hr_v + tt_v))
        ax.add_patch(Rectangle((-0.26, y_tos), 0.52, ch_h, fc="#f59e0b", ec="#78350f", lw=1.3))
        ax.text(0.0, y_tos + 0.5 * ch_h, "UPN", ha="center", va="center", fontsize=7.0, fontweight="bold", color="#451a03")
    else:
        st_h = min(hr_v + tt_v - 0.12, float(cparams.stud_height_mm or 115.0) * s_scale)
        offs = (0.0,) if int(beam_res.studs_per_rib or 1) == 1 else (-0.18, 0.18)
        for ox in offs:
            ax.add_patch(Rectangle((ox - 0.055, y_tos), 0.11, max(0.25, st_h - 0.09), fc="#facc15", ec="#713f12", lw=1.0))
            ax.add_patch(Rectangle((ox - 0.11, y_tos + max(0.25, st_h - 0.09)), 0.22, 0.09, fc="#eab308", ec="#713f12", lw=1.0))

    # ۵) خط محور خنثی (PNA / ENA)
    pna = str(beam_res.pna_location or "SLAB")
    if pna == "SLAB":
        y_na = y_tos + hr_v + tt_v - min(tt_v * 0.9, max(0.15, a_mm * s_scale))
    elif pna == "TOP_FLANGE":
        y_na = d_vis - 0.5 * tf_vis
    else:
        y_na = 0.65 * d_vis
    ax.plot([-be_vis * 0.56, be_vis * 0.56], [y_na, y_na], color="#dc2626", ls="--", lw=1.4)
    ax.text(-be_vis * 0.55, y_na + 0.07, f"PNA ({pna})", color="#dc2626", fontsize=7.5, fontweight="bold")

    # ۶) خطوط اندازه کلیدی
    y_top_slab = y_tos + hr_v + tt_v
    ax.annotate("", xy=(-be_vis / 2, y_top_slab + 0.26), xytext=(be_vis / 2, y_top_slab + 0.26), arrowprops=dict(arrowstyle="<->", color="#0f172a", lw=1.0))
    ax.text(0.0, y_top_slab + 0.34, f"b_eff = {beam_res.b_eff_mm:.0f} mm  |  f'c = {cparams.fc_mpa:.0f} MPa", ha="center", va="bottom", fontsize=8.5, fontweight="bold", color="#0f172a")

    ax.text(0.0, -0.34, f"{beam_res.beam_label} ({beam_res.beam_section}) | L={beam_res.length_m:.2f}m | {beam_res.connector_label} @{beam_res.spacing_mm:.0f}mm ({beam_res.composite_action} {beam_res.composite_ratio*100:.0f}%)",
            ha="center", va="top", fontsize=8.5, fontweight="bold", color="#1e3a8a")

    ax.set_xlim(-be_vis * 0.68, be_vis * 0.78)
    ax.set_ylim(-0.65, y_top_slab + 0.75)
    ax.set_aspect("equal")
    ax.axis("off")
    plt.tight_layout(pad=0.25)
    fig.savefig(out_png, dpi=180, bbox_inches="tight")
    plt.close(fig)
    return out_png


def add_composite_floor_chapter(
    b: _CalcDocBuilder,
    report: Any,
    chapter_num: int = 11,
    max_detailed_beams: int = 12,
    max_detailed_cft: int = 12,
    embed_schematics: bool = True,
    start_on_new_page: bool = True,
) -> None:
    """افزودن فصل جامع طراحی اعضای مختلط سقف و ستون‌های CFT (بخش ۱۰-۲-۸-۱۰) به دفترچه محاسبات Word."""
    if report is None:
        return
    if start_on_new_page:
        b.doc.add_page_break()

    cp = report.params
    beams = list(getattr(report, "beams", None) or [])
    cfts = list(getattr(report, "cft_columns", None) or [])

    b.add_h(f"فصل {chapter_num}: طراحی و کنترل اعضای مختلط سقف و ستون‌های CFT (بخش ۱۰-۲-۸-۱۰ مبحث دهم ۱۴۰۱)", level=1, size=14.5)
    b.add_p(
        "در این فصل، عملکرد مختلط تیرهای فولادی سقف با دال بتنی متکی بر آن (عرشه فولادی یا دال بتنی توپر)، "
        "طراحی برشگیرهای گل‌میخ کلاهک‌دار یا ناودانی، کنترل مرحله حین اجرا و خیز سرویس، و همچنین کنترل "
        "مقاطع مختلط پرشده با بتن (CFT) شامل کنترل فشار هیدرواستاتیک بتن‌ریزی مطابق بخش ۱۰-۲-۸-۱۰ "
        "مبحث دهم مقررات ملی ساختمان (ویرایش ۱۴۰۱ — روش LRFD) ارائه می‌شود.",
        size=10.0,
    )

    # جدول ۱: پارامترها و مبانی طراحی سقف مختلط
    b.add_step_banner(f"{chapter_num}-۱  مشخصات مصالح، هندسه سقف و مبانی طراحی", "بند ۱۰-۲-۸-۱۰-۱ تا ۱۰-۲-۸-۱۰-۳")
    sys_lbl = "عرشه فولادی مختلط (Composite Deck)" if cp.slab_system == "COMPOSITE_DECK" else "دال بتنی توپر (Solid Slab)"
    conn_lbl = f"گل‌میخ کلاهک‌دار Ø{cp.stud_diam_mm:.0f}×{cp.stud_height_mm:.0f}mm (Fu={cp.stud_fu_mpa:.0f} MPa)" if cp.connector_type == "STUD" else f"ناودانی {cp.channel_profile} به طول la={cp.channel_length_mm:.0f}mm"
    b.make_table(
        ["پارامتر طراحی", "مقدار", "بند آیین‌نامه"],
        [
            ["سیستم سقف و وضعیت اجرای موقت", f"{sys_lbl} | {'با پایه موقت (Shored)' if cp.is_shored else 'بدون پایه موقت (Unshored)'}", "۱۰-۲-۸-۱۰-۳-۲"],
            ["بتن دال (f'c / wc)", f"f'c = {cp.fc_mpa:.0f} MPa  |  wc = {cp.wc_kg_m3:.0f} kg/m³", "۱۰-۲-۸-۱۰-۱-۲"],
            ["ضخامت بتن و هندسه عرشه", f"t_top = {cp.slab_top_mm:.0f} mm  |  hr = {cp.deck_hr_mm:.0f} mm  |  wr = {cp.deck_wr_mm:.0f} mm  |  Pitch = {cp.deck_pitch_mm:.0f} mm", "۱۰-۲-۸-۱۰-۳-۳-پ"],
            ["مشخصات برشگیر و درجه اختلاط هدف", f"{conn_lbl}  |  η_target = {cp.target_composite_ratio*100:.0f}%", "۱۰-۲-۸-۱۰-۸"],
            ["آمار کلی تیرهای مختلط بررسی‌شده", f"کل: {len(beams)} تیر | قبول: {sum(1 for x in beams if x.is_ok)} | نیازمند اصلاح: {sum(1 for x in beams if not x.is_ok)} | جمع برشگیرها: {sum(x.n_total_beam for x in beams):,}", "۱۰-۲-۸-۱۰-۳"],
            ["آمار کلی ستون‌های CFT بررسی‌شده", f"کل: {len(cfts)} تیپ (طبقه/مقطع) | قبول: {sum(1 for x in cfts if x.is_ok)} | نیازمند اصلاح: {sum(1 for x in cfts if not x.is_ok)}", "۱۰-۲-۸-۱۰-۱۰"],
        ],
    )

    # بخش ۲: تیرهای مختلط سقف (جدول خلاصه + شماتیک + محاسبات OMML تیپ‌های شاخص)
    if beams:
        b.add_step_banner(f"{chapter_num}-۲  خلاصه نتایج طراحی تیرهای مختلط سقف و برشگیرها", "بند ۱۰-۲-۸-۱۰-۳ و ۱۰-۲-۸-۱۰-۸")

        # ۱) جدول خلاصه نتایج تیرهای مختلط به تفکیک مقطع (شفاف و واقعی برای کل سازه!)
        sec_stats = {}
        for r in beams:
            g = sec_stats.get(r.beam_section)
            if g is None:
                sec_stats[r.beam_section] = {"sec": r.beam_section, "tot": 1, "ok": int(r.is_ok), "ng": int(not r.is_ok), "max_dcr": r.max_dcr, "rep": r, "conn": r.n_total_beam}
            else:
                g["tot"] += 1; g["ok"] += int(r.is_ok); g["ng"] += int(not r.is_ok); g["conn"] += r.n_total_beam
                if r.max_dcr > g["max_dcr"]:
                    g["max_dcr"] = r.max_dcr; g["rep"] = r
        b.add_p("جدول زیر خلاصه نتایج تیرهای مختلط را به تفکیک هر مقطع فولادی (تعداد قبول و رد در کل سازه) نمایش می‌دهد:", size=9.5)
        sec_rows = []
        for g in sorted(sec_stats.values(), key=lambda x: (-x["tot"], x["sec"]))[:30]:
            r = g["rep"]
            pct_ok = 100.0 * g["ok"] / max(1, g["tot"])
            sec_rows.append([
                g["sec"], str(g["tot"]), str(g["ok"]), str(g["ng"]), f"{pct_ok:.1f}%",
                f"{r.connector_label} @{r.spacing_mm:.0f}", f"{g['conn']:,}",
                f"{g['max_dcr']:.2f}", getattr(r, "governing_check", "") or "-",
                "قبول" if g["ng"] == 0 else f"نیاز به بازبینی ({g['ng']})",
            ])
        b.make_table(
            ["مقطع", "تعداد کل", "قبول", "رد", "درصد قبولی", "برشگیر تیپ", "جمع برشگیر", "حداکثر D/C", "عامل حاکم", "وضعیت مقطع"],
            sec_rows,
            status_col=9,
        )

        # ۲) جدول مجزای تیرهای نیازمند بازبینی (در صورت وجود) با ذکر علت دقیق رد شدن
        ng_beams = [r for r in beams if not r.is_ok]
        if ng_beams:
            b.add_p(f"تیرهای نیازمند اصلاح یا کنترل تکمیلی ({len(ng_beams)} تیر از کل {len(beams)} تیر):", bold=True, size=9.5)
            ng_rows = []
            for r in ng_beams[:15]:
                ng_rows.append([
                    f"{r.story} / {r.beam_label}", r.beam_section, f"{r.length_m:.2f}",
                    f"{r.dcr_const:.2f}", f"{r.dcr_flexure:.2f}", f"{r.dcr_deflection:.2f}",
                    f"{r.max_dcr:.2f}", getattr(r, "governing_check", "") or "-", "رد",
                ])
            b.make_table(
                ["طبقه / تیر", "مقطع", "L (m)", "حین اجرا", "خمش+", "خیز", "D/C کل", "عامل حاکم", "وضعیت"],
                ng_rows,
                status_col=8,
            )

        # انتخاب نمایندگان شاخص (ترکیب مقاطع قبول پرکاربرد + بحرانی‌ترین‌ها) برای MathCAD
        rep_beams: List[Any] = [g["rep"] for g in sorted(sec_stats.values(), key=lambda x: (-x["tot"], x["sec"]))]

        # شماتیک + دفترچه تشریحی OMML MathCAD برای تیرهای شاخص
        b.add_step_banner(f"{chapter_num}-۳  کنترل تشریحی (MathCAD) تیرهای مختلط بحرانی و شاخص", "بند ۱۰-۲-۸-۱۰-۳-۳ تا ۸")
        tmp_dir = tempfile.mkdtemp(prefix="scp_comp_word_") if embed_schematics else None
        for idx, r in enumerate(rep_beams[:max_detailed_beams], start=1):
            b.add_h(f"{chapter_num}-۳-{idx}  تیر {r.beam_label} طبقه {r.story} — مقطع {r.beam_section} (L={r.length_m:.2f}m | {r.deck_orientation})", level=2, size=11.5)
            if embed_schematics and tmp_dir is not None and idx <= 4:
                png_p = _draw_composite_beam_png(r, cp, Path(tmp_dir) / f"comp_beam_{idx}.png")
                if png_p and png_p.exists():
                    p_img = b.doc.add_paragraph()
                    p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
                    p_img.add_run().add_picture(str(png_p), width=Inches(5.6))

            steps = [
                (
                    "پهنای مؤثر دال بتنی (بند ۱۰-۲-۸-۱۰-۳-۱)",
                    _mv("b", "e") + _mr(f" = min(L/8, s_L/2) + min(L/8, s_R/2) = {r.b_eff_mm:.0f} mm  (s_L={r.s_left_m:.2f}m, s_R={r.s_right_m:.2f}m)"),
                    f"جهت عرشه: {r.deck_orientation}", None,
                ),
                (
                    "کنترل خمش حین اجرا قبل از گیرش بتن (بند ۱۰-۲-۸-۱۰-۳-۲)",
                    _mv("M", "u,0") + _mr(f" = {r.mu_const_kNm:.2f} kN·m  {'≤' if r.dcr_const <= 1.0 else '>'}  ")
                    + _mv("ϕ", "b") + _mv("M", "n,bare") + _mr(f" = {r.phi_mn_bare_kNm:.2f} kN·m"),
                    f"D/C = {r.dcr_const:.2f}" + (" (Shored)" if cp.is_shored else " (Unshored)"),
                    r.dcr_const <= 1.0 + 1e-6,
                ),
                (
                    "مقاومت اسمی برشگیر و تعداد کل (بند ۱۰-۲-۸-۱۰-۸)",
                    _mv("Q", "n") + _mr(f" = {r.qn_single_kN:.2f} kN  (Rg={r.rg:.2f}, Rp={r.rp:.2f})  |  ")
                    + _mv("V", "h") + _mr(f" = {r.vh_full_kN:.1f} kN  ⇒  N_tot = 2×{r.n_half_req} = {r.n_total_beam}"),
                    f"{r.connector_label} @{r.spacing_mm:.0f}mm (خارج از PZ={r.protected_zone_end_mm:.0f}mm)",
                    None,
                ),
                (
                    f"مقاومت خمشی مثبت مقطع مختلط ({r.composite_action} — {r.web_class})",
                    _mv("M", "u") + _mr(f" = {r.mu_pos_kNm:.2f} kN·m  {'≤' if r.dcr_flexure <= 1.0 else '>'}  ")
                    + _mv("ϕ", "b") + _mv("M", "n") + _mr(f"⁺ = {r.phi_mn_pos_kNm:.2f} kN·m  (η={r.composite_ratio*100:.0f}%, PNA={r.pna_location})"),
                    f"D/C = {r.dcr_flexure:.2f}",
                    r.dcr_flexure <= 1.0 + 1e-6,
                ),
                (
                    "مقاومت برشی جان مقطع فولادی تنها (بند ۱۰-۲-۸-۱۰-۴-الف)",
                    _mv("V", "u") + _mr(f" = {r.vu_kN:.1f} kN  {'≤' if r.dcr_shear <= 1.0 else '>'}  ")
                    + _mv("ϕ", "v") + _mv("V", "n") + _mr(f" = {r.phi_vn_kN:.1f} kN"),
                    f"D/C = {r.dcr_shear:.2f}",
                    r.dcr_shear <= 1.0 + 1e-6,
                ),
                (
                    "کنترل خیز سرویس با ممان اینرسی مؤثر (بند ۱۰-۲-۸-۱۰-۳-۴)",
                    _mv("Δ", "L") + _mr(f" = {r.deflection_live_mm:.2f} mm ≤ {r.deflection_live_lim_mm:.1f} mm  |  ")
                    + _mv("Δ", "tot") + _mr(f" = {r.deflection_tot_mm:.2f} mm ≤ {r.deflection_tot_lim_mm:.1f} mm  (I_eq={r.i_eq_cm4:.0f} cm⁴)"),
                    f"D/C = {r.dcr_deflection:.2f}",
                    r.dcr_deflection <= 1.0 + 1e-6,
                ),
            ]
            b.add_mathcad_block(steps)

    # بخش ۴: ستون‌های مختلط پرشده با بتن CFT و فشار هیدرواستاتیک بتن‌ریزی (بند ۱۰-۲-۸-۱۰-۱۰)
    if cfts:
        b.add_step_banner(f"{chapter_num}-۴  کنترل ستون‌های مختلط پرشده با بتن (CFT) و فشار هیدرواستاتیک بتن‌ریزی", "بند ۱۰-۲-۸-۱۰-۲، ۶ و ۱۰")
        cft_rows = []
        for c in cfts[:30]:
            cft_rows.append([
                f"{c.story}",
                c.section_name,
                f"{c.h_mm:.0f}×{c.b_mm:.0f}×{c.t_mm:.0f}",
                f"C{c.fc_mpa:.0f}",
                c.axial_class,
                f"{c.phi_pn_kN:,.0f}",
                f"{c.phi_rn_bond_kN:,.0f}",
                f"{c.sigma_max_mpa:.1f} / {c.sigma_allow_mpa:.0f}",
                f"{c.delta_max_mm:.2f} / {c.delta_allow_mm:.2f}",
                f"{c.max_safe_pour_height_m:.2f} m",
                "قبول" if c.is_ok else "رد",
            ])
        b.make_table(
            ["طبقه", "مقطع CFT", "H×B×t", "بتن", "کلاس", "φPn (kN)", "φRn,bond (kN)", "σ / 0.5Fy (MPa)", "δ / L/2000 (mm)", "H_pour,max", "وضعیت"],
            cft_rows,
            status_col=10,
        )

        # معادلات OMML برای بحرانی‌ترین ستون‌های CFT
        seen_csec = set()
        det_cfts = []
        for c in cfts:
            if c.section_name not in seen_csec:
                seen_csec.add(c.section_name)
                det_cfts.append(c)
        for c in det_cfts[:max_detailed_cft]:
            b.add_mathcad_block([
                (
                    f"مقطع {c.section_name} ({c.story}) — ظرفیت محوری و سختی مؤثر (بند ۱۰-۲-۸-۱۰-۲-۲)",
                    _mv("ϕ", "c") + _mv("P", "n") + _mr(f" = {c.phi_pn_kN:,.1f} kN  |  ")
                    + _mv("(EI)", "eff") + _mr(f" = {c.ei_eff_kNm2:,.0f} kN·m²  (C3={c.c3_factor:.2f})  |  As/Ag = {c.as_ratio_pct:.1f}%"),
                    f"کلاس: {c.axial_class} | چسبندگی φRn={c.phi_rn_bond_kN:,.0f} kN",
                    c.as_ratio_pct >= 1.0 and c.axial_class != "EXCEEDS_MAX",
                ),
                (
                    "کنترل فشار هیدرواستاتیک بتن‌ریزی داخل قوطی (روابط ۱۰-۲-۸-۱۰-۴۲ و ۴۳)",
                    _mv("σ", "max") + _mr(f" = {c.sigma_max_mpa:.2f} MPa ≤ 0.5Fy = {c.sigma_allow_mpa:.1f} MPa  |  ")
                    + _mv("δ", "max") + _mr(f" = {c.delta_max_mm:.2f} mm ≤ L/2000 = {c.delta_allow_mm:.2f} mm  (H_pour={c.pour_height_m:.2f}m)"),
                    f"حداکثر ارتفاع بتن‌ریزی مجاز: {c.max_safe_pour_height_m:.2f} m",
                    (c.dcr_hydro_stress <= 1.0 and c.dcr_hydro_defl <= 1.0),
                ),
            ])


def export_composite_floor_word(
    report: Any,
    output_path: str | Path,
    project_name: str = "SteelConnPro_Project",
    embed_schematics: bool = True,
) -> Path:
    """تولید دفترچه محاسبات مستقل Word (OMML MathCAD) برای اعضای مختلط سقف و ستون‌های CFT."""
    log = get_logger("CompositeWord")
    out_p = Path(output_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    with debug_step(f"تولید دفترچه محاسبات Word اعضای مختلط: {out_p.name}", "CompositeWord"):
        doc = Document()
        b = _CalcDocBuilder(doc)
        b.add_h(f"دفترچه محاسبات اعضای مختلط سقف و ستون‌های CFT — پروژه {project_name}", level=1, size=16.0)
        b.add_p(f"تاریخ تولید: {datetime.now().strftime('%Y-%m-%d %H:%M')}  |  آیین‌نامه: مبحث دهم مقررات ملی ساختمان (ویرایش ۱۴۰۱ — بخش ۱۰-۲-۸-۱۰، روش LRFD)", size=10.0)
        add_composite_floor_chapter(b, report, chapter_num=1, embed_schematics=embed_schematics, start_on_new_page=False)
        doc.save(out_p)
        log.info(f"✔ دفترچه محاسبات Word اعضای مختلط ذخیره شد: {out_p}")
    return out_p
