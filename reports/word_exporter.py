# -*- coding: utf-8 -*-
"""
reports/word_exporter.py
تولید دفترچه محاسبات Word رسمی و تیپ‌بندی‌شده (راست‌چین فارسی + درج خودکار شماتیک ۲بعدی اتصالات)
"""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import List, Optional

from docx import Document
from docx.enum.table import WD_ALIGN_VERTICAL
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Inches, Pt, RGBColor

from core.logger import debug_step, get_logger
from core.models import StructuralModelSnapshot
from design.panel_zone import JointPanelZoneResult
from design.scwb import JointSCWBResult
from grouping.nesting_optimizer import ProjectBOMReport
from grouping.typifier import ConnectionTypeGroup, TypificationSummary
from ui.preview_canvas import draw_connection_schematic, save_figure_png


def _set_cell_bg(cell, hex_color: str) -> None:
    shading = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{hex_color}"/>')
    cell._tc.get_or_add_tcPr().append(shading)


def _set_paragraph_rtl(p) -> None:
    pPr = p._p.get_or_add_pPr()
    bidi = OxmlElement("w:bidi")
    pPr.append(bidi)


def _set_table_rtl(table) -> None:
    tblPr = table._tbl.tblPr
    bidi = OxmlElement("w:bidiVisual")
    tblPr.append(bidi)


def export_calculation_book_docx(
    filepath: str | Path,
    project_name: str,
    typ_summary: TypificationSummary,
    snap: Optional[StructuralModelSnapshot] = None,
    pz_results: Optional[List[JointPanelZoneResult]] = None,
    scwb_results: Optional[List[JointSCWBResult]] = None,
    bom_report: Optional[ProjectBOMReport] = None,
    embed_schematics: bool = True,
) -> Path:
    """تولید دفترچه محاسبات کامل پروژه در قالب فایل Word (.docx)."""
    log = get_logger("WordExporter")
    out_path = Path(filepath)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    with debug_step(f"تولید دفترچه محاسبات Word: {out_path.name}", "WordExporter"):
        doc = Document()

        # تنظیمات پایه سند فارسی (راست‌چین)
        normal = doc.styles["Normal"]
        normal.font.name = "B Nazanin"
        normal.font.size = Pt(11)
        normal.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.RIGHT

        def add_h(text: str, level: int = 1, size: int = 14, color=RGBColor(0x1B, 0x36, 0x5D)):
            h = doc.add_heading(text, level=level)
            h.alignment = WD_ALIGN_PARAGRAPH.RIGHT
            _set_paragraph_rtl(h)
            for run in h.runs:
                run.font.name = "B Titr"
                run.font.size = Pt(size)
                run.font.color.rgb = color
            return h

        def add_p(text: str, bold: bool = False):
            p = doc.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
            _set_paragraph_rtl(p)
            r = p.add_run(text)
            r.font.name = "B Nazanin"
            r.font.size = Pt(11)
            r.bold = bold
            return p

        def make_table(headers: List[str], rows: List[List[str]]):
            tbl = doc.add_table(rows=1, cols=len(headers))
            tbl.style = "Table Grid"
            _set_table_rtl(tbl)
            hdr_cells = tbl.rows[0].cells
            for i, htxt in enumerate(headers):
                hdr_cells[i].text = str(htxt)
                _set_cell_bg(hdr_cells[i], "1B365D")
                hdr_cells[i].vertical_alignment = WD_ALIGN_VERTICAL.CENTER
                p = hdr_cells[i].paragraphs[0]
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                for run in p.runs:
                    run.font.name = "B Nazanin"
                    run.font.size = Pt(10)
                    run.font.bold = True
                    run.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
            for row_vals in rows:
                rc = tbl.add_row().cells
                for i, v in enumerate(row_vals):
                    rc[i].text = str(v)
                    rc[i].vertical_alignment = WD_ALIGN_VERTICAL.CENTER
                    p = rc[i].paragraphs[0]
                    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                    for run in p.runs:
                        run.font.name = "B Nazanin"
                        run.font.size = Pt(10)
            return tbl

        # ======================================================================
        # عنوان و خلاصه مدیریتی پروژه
        # ======================================================================
        add_h(f"دفترچه محاسبات طراحی و تیپ‌بندی اتصالات فولادی — {project_name}", level=0, size=17)
        add_p("مرجع محاسبات: مبحث دهم مقررات ملی ساختمان (طرح و اجرای ساختمان‌های فولادی) و AISC 358.")
        add_p(
            f"خلاصه تیپ‌بندی: تعداد {typ_summary.total_beams_designed} تیر گیردار در قالب "
            f"{typ_summary.total_types_created} تیپ اجرایی طراحی شدند (کاهش {typ_summary.reduction_ratio_pct:.1f}% تنوع کارگاهی).",
            bold=True,
        )

        # جدول فهرست کل تیپ‌ها
        add_h("۱. فهرست خلاصه تیپ‌های طراحی‌شده", level=1)
        idx_rows = []
        for grp in typ_summary.types:
            r = grp.design_result
            if r is None:
                continue
            idx_rows.append([
                grp.type_id, grp.conn_type, grp.ductility, grp.beam_section,
                str(grp.member_count), f"{r.sh_m*1000:.0f} mm", f"{r.max_dcr:.3f}",
                "قبول" if r.all_checks_ok else "نیاز به بررسی",
            ])
        make_table(["شناسه تیپ", "نوع اتصال", "شکل‌پذیری", "مقطع تیر", "تعداد عضو", "sh", "Max DCR", "وضعیت"], idx_rows)

        # ======================================================================
        # ۲. ریز محاسبات هر تیپ به همراه شماتیک ۲بعدی
        # ======================================================================
        add_h("۲. جزئیات طراحی و کنترل‌های آیین‌نامه‌ای تیپ‌ها", level=1)

        with tempfile.TemporaryDirectory() as tmpdir:
            for grp in typ_summary.types:
                r = grp.design_result
                if r is None:
                    continue
                doc.add_page_break()
                add_h(f"تیپ {grp.type_id} — اتصال {grp.conn_type} ({grp.ductility}) | مقطع {grp.beam_section}", level=2, size=13)
                add_p(
                    f"تعداد اعضای مشمول: {grp.member_count} تیر | عضو حاکم: {grp.governing_beam_tag} | "
                    f"حداقل طول خالص: {grp.min_length_real_m:.2f} m | بار پوش qu: {grp.envelope_qu_used_kN_m:.2f} kN/m"
                )
                tags_preview = "، ".join(grp.member_tags[:18]) + (" ..." if len(grp.member_tags) > 18 else "")
                add_p(f"اعضا: {tags_preview}")

                # درج شماتیک ۲بعدی اتصال
                if embed_schematics:
                    b_sec = snap.sections.get(grp.beam_section) if snap else None
                    fig = draw_connection_schematic(r, beam_sec=b_sec)
                    img_path = save_figure_png(fig, Path(tmpdir) / f"{grp.type_id}.png", dpi=150)
                    p_img = doc.add_paragraph()
                    p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
                    p_img.add_run().add_picture(str(img_path), width=Inches(5.8))

                # جدول نیروهای طراحی و مشخصات هندسی
                dem_rows = [[str(k), str(v)] for k, v in r.demands.items()]
                add_p("نیروهای ظرفیتی طراحی:", bold=True)
                make_table(["پارامتر نیرو", "مقدار"], dem_rows)

                # جدول خلاصه کنترل‌های مقاومتی (CheckItems)
                add_p("جدول کنترل‌های آیین‌نامه‌ای:", bold=True)
                chk_rows = [
                    [
                        c.name, c.clause, f"{c.demand:.2f}", f"{c.capacity:.2f}",
                        c.unit, f"{c.dcr:.3f}", "OK" if c.is_ok else "NG",
                    ]
                    for c in r.checks
                ]
                make_table(["عنوان کنترل", "بند", "نیاز", "ظرفیت", "واحد", "D/C", "وضعیت"], chk_rows)

                if r.warnings:
                    add_p("هشدارها و نکات اجرایی:", bold=True)
                    for w in r.warnings:
                        add_p(f"• {w}")

        # ======================================================================
        # ۳. خلاصه چشمه اتصال، ستون قوی و لیستوفر ورق/پیچ
        # ======================================================================
        if pz_results or scwb_results or bom_report:
            doc.add_page_break()
            add_h("۳. خلاصه کنترل ستون‌ها، چشمه اتصال و لیستوفر اجرایی (BOM)", level=1)

            if pz_results:
                n_dp = sum(1 for j in pz_results if j.max_t_doubler_x_mm > 0 or j.max_t_doubler_y_mm > 0)
                n_cp = sum(1 for j in pz_results if j.max_t_continuity_mm > 0)
                add_p(f"چشمه اتصال ({len(pz_results)} گره): {n_dp} گره نیازمند ورق مضاعف و {n_cp} گره نیازمند ورق پیوستگی.", bold=True)

            if scwb_results:
                n_ok = sum(1 for s in scwb_results if s.overall_ok)
                add_p(f"ستون قوی - تیر ضعیف ({len(scwb_results)} گره): {n_ok} گره قبول و {len(scwb_results) - n_ok} گره نیازمند بازنگری.", bold=True)

            if bom_report:
                add_p(
                    f"لیستوفر ورق‌ها (شیت {bom_report.sheet_length_mm:.0f}×{bom_report.sheet_width_mm:.0f} mm): "
                    f"{bom_report.total_sheets} شیت | وزن خالص {bom_report.total_net_plate_kg:,.0f} kg | "
                    f"وزن خرید {bom_report.total_gross_plate_kg:,.0f} kg | پرت کل {bom_report.overall_waste_pct:.1f}%",
                    bold=True,
                )
                b_rows = [
                    [f"{n.thickness_mm:.0f} mm", str(n.total_pieces), str(n.sheets_required),
                     f"{n.net_weight_kg:,.0f}", f"{n.gross_weight_kg:,.0f}", f"{n.waste_pct:.1f}%"]
                    for n in bom_report.nesting_by_thickness
                ]
                make_table(["ضخامت", "تعداد قطعه", "تعداد شیت", "خالص (kg)", "خرید (kg)", "پرت"], b_rows)

                if bom_report.consolidation_suggestions:
                    add_p("پیشنهادهای اقتصادی تجمیع ضخامت:", bold=True)
                    for s in bom_report.consolidation_suggestions:
                        add_p(f"• {s.note}")

        doc.save(out_path)
        log.info(f"✔ دفترچه محاسبات Word ذخیره شد: {out_path}")
    return out_path