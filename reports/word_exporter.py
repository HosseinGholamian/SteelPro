# -*- coding: utf-8 -*-
"""
reports/word_exporter.py  (نسخه ۲ — دفترچه محاسبات تشریحی به سبک MathCAD / حل‌المسائل مهندسی)
ویژگی‌ها:
  - فرمول‌های بومی و قابل‌ویرایش Microsoft Word (Office Math / OMML) با کسر، رادیکال، توان و زیرنویس واقعی
  - جایگذاری عددی کامل گام‌به‌گام (عین MathCAD و حل‌المسائل دانشجو) همراه با بند آیین‌نامه و نتیجه [OK / NG]
  - پوشش کامل ۵ فصل محاسباتی:
      فصل ۱: مبانی طراحی، مصالح و فهرست خلاصه تیپ‌ها
      فصل ۲: محاسبات تشریحی گام‌به‌گام اتصالات تیر به ستون (RBS / WFP / BFP / TREE_SPLICE) + شماتیک ۲بعدی
      فصل ۳: محاسبات تشریحی کنترل ستون قوی – تیر ضعیف (SCWB — بند ۱۰-۳-۳-۳-۳) + جدول کل گره‌ها
      فصل ۴: محاسبات تشریحی چشمه اتصال، ورق مضاعف (یا جداره باکس) و ورق پیوستگی (بندهای ۱۰-۲-۹-۱۰ و ۱۰-۳-۳-۳-۹)
      فصل ۵: خلاصه لیستوفر اجرایی (BOM)، بهینه‌سازی شیت ورق و پیچ‌ها
"""

from __future__ import annotations

import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any, List, Optional, Tuple
from xml.sax.saxutils import escape as xml_escape

from docx import Document
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls
from docx.shared import Cm, Inches, Pt, RGBColor

from config.project_config import DesignParameters
from core.logger import debug_step, get_logger
from core.models import BeamData, ColumnData, MaterialProps, SectionGeometry, StructuralModelSnapshot
from design.base import ConnectionDesignResult, compute_beam_web_shear_capacity
from design.panel_zone import (
    JointPanelZoneResult,
    get_column_axis_mapping,
    get_column_material,
)
from design.scwb import JointSCWBResult
from grouping.nesting_optimizer import ProjectBOMReport
from grouping.typifier import ConnectionTypeGroup, TypificationSummary


# ==============================================================================
# ۱. موتور ساخت معادلات بومی Word (OMML — Office Math Markup Language)
# ==============================================================================
M_NS = 'xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math"'
W_NS = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


def _mr(text: str, italic: bool = False) -> str:
    """یک Run ریاضی (Cambria Math) داخل OMML."""
    sty = "" if italic else '<m:rPr><m:sty m:val="p"/></m:rPr>'
    return (
        f'<m:r>{sty}<w:rPr>'
        f'<w:rFonts w:ascii="Cambria Math" w:hAnsi="Cambria Math"/>'
        f'<w:sz w:val="19"/></w:rPr>'
        f'<m:t>{xml_escape(str(text))}</m:t></m:r>'
    )


def _mv(base: str, sub: str = "", sup: str = "") -> str:
    """متغیر ریاضی با زیرنویس/توان واقعی Word."""
    b = _mr(base, italic=True)
    if sub and sup:
        return f"<m:sSubSup><m:e>{b}</m:e><m:sub>{_mr(sub)}</m:sub><m:sup>{_mr(sup)}</m:sup></m:sSubSup>"
    if sub:
        return f"<m:sSub><m:e>{b}</m:e><m:sub>{_mr(sub)}</m:sub></m:sSub>"
    if sup:
        return f"<m:sSup><m:e>{b}</m:e><m:sup>{_mr(sup)}</m:sup></m:sSup>"
    return b


def _mfrac(num_xml: str, den_xml: str) -> str:
    return f"<m:f><m:num>{num_xml}</m:num><m:den>{den_xml}</m:den></m:f>"


def _msqrt(inner_xml: str) -> str:
    return f'<m:rad><m:radPr><m:degHide m:val="1"/></m:radPr><m:deg/><m:e>{inner_xml}</m:e></m:rad>'


def _mparen(inner_xml: str) -> str:
    return f"<m:d><m:e>{inner_xml}</m:e></m:d>"


def _append_omml(paragraph, inner_omml: str) -> None:
    omath_xml = f"<m:oMath {M_NS} {W_NS}>{inner_omml}</m:oMath>"
    paragraph._p.append(parse_xml(omath_xml))


# ==============================================================================
# ۲. ابزارهای قالب‌بندی سند فارسی Word (RTL + کادرهای MathCAD)
# ==============================================================================
def _set_cell_bg(cell, hex_color: str) -> None:
    shading = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{hex_color}"/>')
    cell._tc.get_or_add_tcPr().append(shading)


def _set_cell_margins(cell, top: int = 55, bottom: int = 55, left: int = 90, right: int = 90) -> None:
    tcPr = cell._tc.get_or_add_tcPr()
    tcMar = parse_xml(
        f'<w:tcMar {nsdecls("w")}>'
        f'<w:top w:w="{top}" w:type="dxa"/>'
        f'<w:bottom w:w="{bottom}" w:type="dxa"/>'
        f'<w:left w:w="{left}" w:type="dxa"/>'
        f'<w:right w:w="{right}" w:type="dxa"/>'
        f"</w:tcMar>"
    )
    tcPr.append(tcMar)


def _set_table_borders(table, color: str = "CBD5E1", sz: int = 4) -> None:
    tblPr = table._tbl.tblPr
    borders = parse_xml(
        f'<w:tblBorders {nsdecls("w")}>'
        f'<w:top w:val="single" w:sz="{sz}" w:space="0" w:color="{color}"/>'
        f'<w:bottom w:val="single" w:sz="{sz}" w:space="0" w:color="{color}"/>'
        f'<w:left w:val="single" w:sz="{sz}" w:space="0" w:color="{color}"/>'
        f'<w:right w:val="single" w:sz="{sz}" w:space="0" w:color="{color}"/>'
        f'<w:insideH w:val="single" w:sz="{sz}" w:space="0" w:color="{color}"/>'
        f'<w:insideV w:val="single" w:sz="{sz}" w:space="0" w:color="{color}"/>'
        f"</w:tblBorders>"
    )
    tblPr.append(borders)


def _set_paragraph_rtl(p) -> None:
    p._p.get_or_add_pPr().append(OxmlElement("w:bidi"))


def _set_paragraph_ltr(p) -> None:
    bidi = OxmlElement("w:bidi")
    bidi.set("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}val", "0")
    p._p.get_or_add_pPr().append(bidi)


def _set_table_rtl(table) -> None:
    table._tbl.tblPr.append(OxmlElement("w:bidiVisual"))


def _set_run_font(
    run, name: str = "B Nazanin", size_pt: float = 10.5, bold: bool = False, color: Optional[RGBColor] = None
) -> None:
    run.font.name = name
    run.font.size = Pt(size_pt)
    run.bold = bold
    if color is not None:
        run.font.color.rgb = color
    rPr = run._r.get_or_add_rPr()
    rFonts = rPr.find("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}rFonts")
    if rFonts is None:
        rFonts = OxmlElement("w:rFonts")
        rPr.insert(0, rFonts)
    rFonts.set("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}cs", name)
    rFonts.set("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}ascii", name)
    rFonts.set("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}hAnsi", name)


class _CalcDocBuilder:
    """سازنده ساختاریافته دفترچه محاسبات به سبک MathCAD."""

    NAVY = RGBColor(0x1B, 0x36, 0x5D)
    SLATE = RGBColor(0x33, 0x41, 0x55)
    OK_COL = RGBColor(0x0F, 0x76, 0x6E)
    NG_COL = RGBColor(0xB9, 0x1C, 0x1C)
    WARN_COL = RGBColor(0xB4, 0x53, 0x09)

    def __init__(self, doc: Document) -> None:
        self.doc = doc
        for sec in doc.sections:
            sec.page_width = Cm(21.0)
            sec.page_height = Cm(29.7)
            sec.top_margin = Cm(1.7)
            sec.bottom_margin = Cm(1.7)
            sec.left_margin = Cm(1.7)
            sec.right_margin = Cm(1.7)

        normal = doc.styles["Normal"]
        normal.font.name = "B Nazanin"
        normal.font.size = Pt(10.5)
        normal.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        normal.paragraph_format.space_after = Pt(4)

    def add_h(self, text: str, level: int = 1, size: float = 14.0, color: Optional[RGBColor] = None):
        h = self.doc.add_heading("", level=level)
        h.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        h.paragraph_format.space_before = Pt(9 if level <= 1 else 6)
        h.paragraph_format.space_after = Pt(4)
        _set_paragraph_rtl(h)
        r = h.add_run(text)
        _set_run_font(r, name="B Titr", size_pt=size, bold=True, color=color or self.NAVY)
        return h

    def add_p(self, text: str, bold: bool = False, size: float = 10.5, color: Optional[RGBColor] = None):
        p = self.doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        _set_paragraph_rtl(p)
        r = p.add_run(text)
        _set_run_font(r, name="B Nazanin", size_pt=size, bold=bold, color=color)
        return p

    def add_step_banner(self, title: str, clause: str = "") -> None:
        tbl = self.doc.add_table(rows=1, cols=1)
        tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        _set_table_rtl(tbl)
        _set_table_borders(tbl, color="1B365D", sz=6)
        c = tbl.rows[0].cells[0]
        _set_cell_bg(c, "EFF6FF")
        _set_cell_margins(c, top=42, bottom=42, left=95, right=110)
        p = c.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        p.paragraph_format.space_after = Pt(0)
        _set_paragraph_rtl(p)
        lbl = f"{title}   [{clause}]" if clause else title
        r = p.add_run(lbl)
        _set_run_font(r, name="B Titr", size_pt=10.2, bold=True, color=self.NAVY)

    def add_mathcad_block(self, steps: List[Tuple[str, str, str, Optional[bool]]]) -> None:
        """
        کادر محاسباتی دو‌ستونه MathCAD:
          ستون راست: شرح مهندسی مرحله + بند آیین‌نامه / وضعیت [OK/NG]
          ستون چپ: فرمول پارامتریک + جایگذاری عددی + پاسخ نهایی (OMML واقعی چپ‌به‌راست)
        """
        if not steps:
            return
        tbl = self.doc.add_table(rows=len(steps), cols=2)
        tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        _set_table_rtl(tbl)
        _set_table_borders(tbl, color="CBD5E1", sz=4)

        for idx, (desc_fa, omml_expr, status_txt, is_ok) in enumerate(steps):
            row = tbl.rows[idx]
            c_desc, c_math = row.cells[0], row.cells[1]
            c_desc.width = Cm(5.5)
            c_math.width = Cm(12.1)
            bg = "FFFFFF" if idx % 2 == 0 else "F8FAFC"
            _set_cell_bg(c_desc, bg)
            _set_cell_bg(c_math, bg)
            _set_cell_margins(c_desc, top=50, bottom=50, left=75, right=90)
            _set_cell_margins(c_math, top=50, bottom=50, left=90, right=75)
            c_desc.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            c_math.vertical_alignment = WD_ALIGN_VERTICAL.CENTER

            pd = c_desc.paragraphs[0]
            pd.alignment = WD_ALIGN_PARAGRAPH.RIGHT
            pd.paragraph_format.space_after = Pt(0)
            _set_paragraph_rtl(pd)
            rd = pd.add_run(desc_fa)
            _set_run_font(rd, name="B Nazanin", size_pt=9.6, bold=True, color=self.SLATE)

            if status_txt:
                pd2 = c_desc.add_paragraph()
                pd2.alignment = WD_ALIGN_PARAGRAPH.RIGHT
                pd2.paragraph_format.space_after = Pt(0)
                _set_paragraph_rtl(pd2)
                st_col = self.OK_COL if is_ok is True else (self.NG_COL if is_ok is False else self.NAVY)
                rs = pd2.add_run(status_txt)
                _set_run_font(rs, name="B Nazanin", size_pt=9.0, bold=True, color=st_col)
                if is_ok is True:
                    _set_cell_bg(c_desc, "ECFDF5")
                elif is_ok is False:
                    _set_cell_bg(c_desc, "FEF2F2")

            pm = c_math.paragraphs[0]
            pm.alignment = WD_ALIGN_PARAGRAPH.LEFT
            pm.paragraph_format.space_after = Pt(0)
            _set_paragraph_ltr(pm)
            _append_omml(pm, omml_expr)

        sp = self.doc.add_paragraph()
        sp.paragraph_format.space_before = Pt(0)
        sp.paragraph_format.space_after = Pt(3)

    def make_table(self, headers: List[str], rows: List[List[str]], status_col: Optional[int] = None):
        tbl = self.doc.add_table(rows=1, cols=len(headers))
        tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        _set_table_rtl(tbl)
        _set_table_borders(tbl, color="CBD5E1", sz=4)

        hdr_cells = tbl.rows[0].cells
        for i, htxt in enumerate(headers):
            _set_cell_bg(hdr_cells[i], "1B365D")
            _set_cell_margins(hdr_cells[i], top=60, bottom=60, left=55, right=55)
            hdr_cells[i].vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            p = hdr_cells[i].paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.space_after = Pt(0)
            _set_paragraph_rtl(p)
            r = p.add_run(str(htxt))
            _set_run_font(r, name="B Nazanin", size_pt=9.3, bold=True, color=RGBColor(0xFF, 0xFF, 0xFF))

        for r_idx, row_vals in enumerate(rows):
            rc = tbl.add_row().cells
            row_bg = "FFFFFF" if r_idx % 2 == 0 else "F8FAFC"
            for i, v in enumerate(row_vals):
                s_val = str(v)
                cell_bg = row_bg
                txt_col = None
                is_b = False
                if status_col is not None and i == status_col:
                    up = s_val.upper()
                    if "OK" in up or "قبول" in s_val:
                        cell_bg, txt_col, is_b = "DCFCE7", self.OK_COL, True
                    elif "NG" in up or "رد" in s_val or "بررسی" in s_val or "تقویت" in s_val:
                        cell_bg, txt_col, is_b = "FEE2E2", self.NG_COL, True
                _set_cell_bg(rc[i], cell_bg)
                _set_cell_margins(rc[i], top=42, bottom=42, left=50, right=50)
                rc[i].vertical_alignment = WD_ALIGN_VERTICAL.CENTER
                p = rc[i].paragraphs[0]
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                p.paragraph_format.space_after = Pt(0)
                r = p.add_run(s_val)
                _set_run_font(r, name="B Nazanin", size_pt=9.1, bold=is_b, color=txt_col)
        return tbl


# ==============================================================================
# ۳. سازنده گام‌های تشریحی MathCAD برای اتصالات تیر به ستون
# ==============================================================================
def _build_connection_mathcad_sections(
    b: _CalcDocBuilder,
    grp: ConnectionTypeGroup,
    r: ConnectionDesignResult,
    snap: Optional[StructuralModelSnapshot],
    params: DesignParameters,
) -> None:
    sec: Optional[SectionGeometry] = snap.sections.get(grp.beam_section) if snap else None
    bm_obj: Optional[BeamData] = snap.beams.get(grp.governing_beam_name) if snap else None
    mat: Optional[MaterialProps] = bm_obj.material if (bm_obj and bm_obj.material) else None

    d_mm = (sec.d * 1000.0) if sec else 400.0
    bf_mm = (sec.bf * 1000.0) if sec else 200.0
    tf_mm = (sec.tf * 1000.0) if sec else 15.0
    tw_mm = (sec.tw * 1000.0) if sec else 10.0
    zx_cm3 = (sec.z33 * 1e6) if sec else 1500.0
    fy_mpa = mat.fy_mpa if mat else params.plate_fy_mpa
    fu_mpa = mat.fu_mpa if mat else params.plate_fu_mpa
    ry = float(r.demands.get("Ry", mat.ry if mat else params.plate_ry))
    cpr = float(r.demands.get("Cpr", min(1.2, (fy_mpa + fu_mpa) / max(1.0, 2.0 * fy_mpa))))
    l_real = float(r.geometry.get("L_real_m", grp.min_length_real_m))
    sh_m = float(r.sh_m)
    lh_m = float(r.geometry.get("Lh_m", max(0.1, l_real - 2.0 * sh_m)))
    qu = float(r.demands.get("qu_kN_m", grp.envelope_qu_used_kN_m))
    mpr = float(r.demands.get("Mpr_RBS_kNm", r.demands.get("Mpr_kNm", 0.0)))
    vh = float(r.demands.get("Vh_kN", 0.0))
    mf = float(r.demands.get("Mf_kNm", 0.0))
    vf = float(r.demands.get("Vf_kN", 0.0))

    # --- گام ۱: مشخصات مقطع و مصالح + پیش‌تأییدیه ---
    b.add_step_banner("گام ۱: مشخصات هندسی مقطع تیر، مصالح و ضوابط پیش‌تأییدیه", "فصل ۱۰-۳-۷ مبحث دهم")
    b.make_table(
        ["مقطع تیر", "d (mm)", "bf (mm)", "tf (mm)", "tw (mm)", "Zx (cm³)", "Fy / Fu (MPa)", "Ry / Cpr"],
        [[
            grp.beam_section, f"{d_mm:.0f}", f"{bf_mm:.0f}", f"{tf_mm:.1f}", f"{tw_mm:.1f}",
            f"{zx_cm3:,.1f}", f"{fy_mpa:.0f} / {fu_mpa:.0f}", f"{ry:.2f} / {cpr:.2f}",
        ]],
    )
    min_ld = 7.0 if r.ductility == "SMF" else 5.0
    ld_ratio = (l_real * 1000.0 / d_mm) if d_mm > 0 else 0.0
    b.add_mathcad_block([
        (
            "ضریب سخت‌شوندگی کرنشی (Cpr)",
            (_mv("C", "pr") + _mr(f" = {cpr:.2f}  (مقدار ثابت آیین‌نامه‌ای برای قاب خمشی متوسط IMF)"))
            if r.ductility == "IMF" else (
                (_mv("C", "pr") + _mr(f" = {cpr:.2f}  (اتصال جوشی تقویت‌نشده ویژه WUF-W)"))
                if (r.conn_type == "TREE_SPLICE" and abs(cpr - 1.40) < 0.05) else (
                    _mv("C", "pr") + _mr(" = ") + _mfrac(_mv("F", "y") + _mr(" + ") + _mv("F", "u"), _mr("2") + _mv("F", "y"))
                    + _mr(" = ") + _mfrac(_mr(f"{fy_mpa:.0f} + {fu_mpa:.0f}"), _mr(f"2×{fy_mpa:.0f}"))
                    + _mr(f" → min(…, 1.20) = {cpr:.2f}")
                )
            ),
            "بند ۱۰-۳-۷", None,
        ),
        (
            f"نسبت دهانه آزاد به عمق تیر ({r.ductility})",
            _mfrac(_mv("L", "real"), _mv("d")) + _mr(" = ") + _mfrac(_mr(f"{l_real*1000:.0f}"), _mr(f"{d_mm:.0f}"))
            + _mr(f" = {ld_ratio:.2f} {'≥' if ld_ratio >= min_ld else '<'} {min_ld:.0f}"),
            "قبول (OK)" if ld_ratio >= min_ld else "خارج از محدوده پیش‌تأییدیه", ld_ratio >= min_ld,
        ),
    ])

    # --- گام ۲: نیروهای ظرفیتی در مفصل پلاستیک و بر ستون + برش جان تیر ---
    b.add_step_banner("گام ۲: محاسبه لنگر پلاستیک محتمل، نیروهای بر ستون و برش جان تیر", "مبحث دهم / AISC 358")
    f_steps: List[Tuple[str, str, str, Optional[bool]]] = []

    if r.conn_type == "RBS":
        a_mm = float(r.geometry.get("a_mm", 0.0))
        b_mm = float(r.geometry.get("b_mm", 0.0))
        c_mm = float(r.geometry.get("c_mm", 0.0))
        R_mm = float(r.geometry.get("R_mm", 0.0))
        z_rbs_cm3 = float(r.demands.get("Z_RBS_cm3", zx_cm3))
        f_steps.extend([
            (
                "ابعاد و شعاع برش قوسی RBS",
                _mv("a") + _mr(f" = {a_mm:.0f}, ") + _mv("b") + _mr(f" = {b_mm:.0f}, ") + _mv("c") + _mr(f" = {c_mm:.0f} mm  ⇒  ")
                + _mv("R") + _mr(" = ") + _mfrac(_mr("4") + _mv("c", sup="2") + _mr(" + ") + _mv("b", sup="2"), _mr("8") + _mv("c"))
                + _mr(" = ") + _mfrac(_mr(f"4×{c_mm:.0f}² + {b_mm:.0f}²"), _mr(f"8×{c_mm:.0f}"))
                + _mr(f" = {R_mm:.1f} mm"),
                "بند ۱۰-۳-۷-۳", bool(r.geometry.get("dims_in_range", True)),
            ),
            (
                "اساس مقطع پلاستیک کاهش‌یافته (ZRBS)",
                _mv("Z", "RBS") + _mr(" = ") + _mv("Z", "x") + _mr(" - 2") + _mv("c") + _mv("t", "f")
                + _mparen(_mv("d") + _mr(" - ") + _mv("t", "f"))
                + _mr(f" = {zx_cm3:.1f} - 2×{c_mm/10:.1f}×{tf_mm/10:.2f}×({d_mm/10:.1f}-{tf_mm/10:.2f}) = {z_rbs_cm3:.1f} cm³"),
                "بند ۱۰-۳-۷-۳", None,
            ),
            (
                "فاصله مرکز مفصل پلاستیک از بر ستون",
                _mv("s", "h") + _mr(" = ") + _mv("a") + _mr(" + ") + _mfrac(_mv("b"), _mr("2"))
                + _mr(f" = {a_mm:.0f} + {b_mm:.0f}/2 = {sh_m*1000:.0f} mm"),
                "", None,
            ),
            (
                "لنگر پلاستیک محتمل در مقطع RBS",
                _mv("M", "pr") + _mr(" = ") + _mv("C", "pr") + _mv("R", "y") + _mv("F", "y") + _mv("Z", "RBS")
                + _mr(f" = {cpr:.2f}×{ry:.2f}×{fy_mpa:.0f}×{z_rbs_cm3:.1f}×10⁻³ = {mpr:.2f} kN·m"),
                "بند ۱۰-۳-۷-۳", None,
            ),
        ])
    else:
        f_steps.append((
            "لنگر پلاستیک محتمل تیر (Mpr)",
            _mv("M", "pr") + _mr(" = ") + _mv("C", "pr") + _mv("R", "y") + _mv("F", "y") + _mv("Z", "x")
            + _mr(f" = {cpr:.2f}×{ry:.2f}×{fy_mpa:.0f}×{zx_cm3:.1f}×10⁻³ = {mpr:.2f} kN·m"),
            "بند ۱۰-۳-۷", None,
        ))

    f_steps.extend([
        (
            "فاصله بین دو مفصل پلاستیک (Lh)",
            _mv("L", "h") + _mr(" = ") + _mv("L", "real") + _mr(" - 2") + _mv("s", "h")
            + _mr(f" = {l_real:.3f} - 2×{sh_m:.3f} = {lh_m:.3f} m"),
            "", None,
        ),
        (
            "برش در محل مفصل پلاستیک (Vh)",
            _mv("V", "h") + _mr(" = ") + _mfrac(_mr("2") + _mv("M", "pr"), _mv("L", "h"))
            + _mr(" + ") + _mfrac(_mv("q", "u") + _mv("L", "h"), _mr("2"))
            + _mr(" = ") + _mfrac(_mr(f"2×{mpr:.1f}"), _mr(f"{lh_m:.3f}"))
            + _mr(f" + {qu:.2f}×{lh_m:.3f}/2 = {vh:.2f} kN"),
            f"qu = {qu:.2f} kN/m", None,
        ),
        (
            "لنگر و برش طراحی در بر ستون (Mf, Vf)",
            _mv("M", "f") + _mr(" = ") + _mv("M", "pr") + _mr(" + ") + _mv("V", "h") + _mv("s", "h")
            + _mr(" + 0.5") + _mv("q", "u") + _mv("s", "h", "2")
            + _mr(f" = {mpr:.1f} + {vh:.1f}×{sh_m:.3f} + 0.5×{qu:.2f}×{sh_m:.3f}² = {mf:.2f} kN·m  |  ")
            + _mv("V", "f") + _mr(f" = {vf:.2f} kN"),
            "نیروهای بر ستون", None,
        ),
    ])

    if sec and mat:
        vn_b, cv1, aw_m2 = compute_beam_web_shear_capacity(sec, mat)
        ok_vn = vf <= vn_b + 1e-3
        f_steps.append((
            "کنترل ظرفیت برشی جان تیر (بند ۱۰-۲-۷-۲)",
            _mv("V", "n") + _mr(" = 0.6") + _mv("F", "y") + _mv("A", "w") + _mv("C", "v1")
            + _mr(f" = 0.6×{fy_mpa:.0f}×{aw_m2*1e4:.1f}×10⁻¹×{cv1:.2f} = {vn_b:.1f} kN  {'≥' if ok_vn else '<'}  ")
            + _mv("V", "f") + _mr(f" = {vf:.1f} kN"),
            f"D/C = {vf/max(1e-6, vn_b):.3f} | {'قبول' if ok_vn else 'رد'}", ok_vn,
        ))

    if r.conn_type == "RBS":
        mpe = float(r.demands.get("Mpe_beam_kNm", 0.0))
        ok_mpe = mf <= mpe + 1e-3
        f_steps.append((
            "کنترل ظرفیت خمشی تیر در بر ستون (Mf ≤ Mpe)",
            _mv("M", "pe") + _mr(" = ") + _mv("R", "y") + _mv("F", "y") + _mv("Z", "x")
            + _mr(f" = {ry:.2f}×{fy_mpa:.0f}×{zx_cm3:.1f}×10⁻³ = {mpe:.2f} kN·m  ⇒  ")
            + _mv("M", "f") + _mr(f" = {mf:.1f} {'≤' if ok_mpe else '>'} {mpe:.1f}"),
            f"D/C = {mf/max(1e-6, mpe):.3f} | {'قبول' if ok_mpe else 'رد'}", ok_mpe,
        ))

    b.add_mathcad_block(f_steps)

    # --- گام ۳: طراحی و کنترل‌های مقاومتی اجزای اتصال بال و جان ---
    b.add_step_banner(f"گام ۳: طراحی و کنترل‌های مقاومتی اجزای اتصال {r.conn_type}", "بندهای ۱۰-۲-۹ و ۱۰-۳-۷")
    fl = r.flange_connection or {}
    wb = r.web_connection or {}
    d_steps: List[Tuple[str, str, str, Optional[bool]]] = []
    is_st52_pl = "ST52" in str(fl.get("plate_steel", ""))
    fy_p_mpa = 360.0 if is_st52_pl else params.plate_fy_mpa
    fu_p_mpa = 520.0 if is_st52_pl else params.plate_fu_mpa

    if r.conn_type == "WFP":
        pt, pb = fl.get("plate_top", {}), fl.get("plate_bottom", {})
        tu = float(r.demands.get("Tu_flange_kN", mf / max(0.05, d_mm / 1000.0)))
        ta, b1, lf = float(pt.get("t_mm", 0)), float(pt.get("b1_mm", 0)), float(pt.get("L_final_mm", 0))
        tb, b3 = float(pb.get("t_mm", 0)), float(pb.get("b3_mm", 0))
        d_steps.extend([
            (
                "نیروی کششی/فشاری ورق‌های بال",
                _mv("T", "u") + _mr(" = ") + _mfrac(_mv("M", "f"), _mv("d"))
                + _mr(" = ") + _mfrac(_mr(f"{mf:.2f}"), _mr(f"{d_mm/1000:.3f}")) + _mr(f" = {tu:.2f} kN"),
                "بند ۱۰-۳-۷-۵", None,
            ),
            (
                "ضخامت و تسلیم ورق بال بالا (Plate A)",
                _mv("R", "n,A") + _mr(" = ") + _mv("F", "yp") + _mv("b", "1") + _mv("t", "a")
                + _mr(f" = {fy_p_mpa:.0f}×{b1:.0f}×{ta:.0f}×10⁻³ = {fy_p_mpa*b1*ta/1000:.1f} kN ≥ {tu:.1f} kN"),
                f"PL {lf:.0f}×{b1:.0f}/{pt.get('b2_mm', 0):.0f}×{ta:.0f} | aw={pt.get('weld_aw_mm', 0):.0f}mm",
                tu <= fy_p_mpa * b1 * ta / 1000.0 + 1e-3,
            ),
            (
                "ضخامت و تسلیم ورق بال پایین (Plate B)",
                _mv("R", "n,B") + _mr(" = ") + _mv("F", "yp") + _mv("b", "3") + _mv("t", "b")
                + _mr(f" = {fy_p_mpa:.0f}×{b3:.0f}×{tb:.0f}×10⁻³ = {fy_p_mpa*b3*tb/1000:.1f} kN ≥ {tu:.1f} kN"),
                f"PL {lf:.0f}×{b3:.0f}×{tb:.0f} | aw={pb.get('weld_aw_mm', 0):.0f}mm",
                tu <= fy_p_mpa * b3 * tb / 1000.0 + 1e-3,
            ),
            (
                "نبشی دوبل جوشی اتصال جان تیر",
                _mr(f"2 × {wb.get('selected_profile', '-')}  |  L = {wb.get('length_mm', 0):.0f} mm  |  aw = {wb.get('weld_aw_mm', 0):.0f} mm"),
                f"Vf = {vf:.1f} kN", None,
            ),
        ])

    elif r.conn_type == "BFP":
        tu = float(r.demands.get("Tu_flange_kN", mf / max(0.05, d_mm / 1000.0)))
        tp = float(fl.get("plate_thickness_mm", 0))
        bfa = float(fl.get("plate_width_mm", bf_mm))
        sh_bfp = float(fl.get("sh_mm", 0))
        d_steps.extend([
            (
                "نیروی کششی/فشاری ورق‌های بال",
                _mv("T", "u") + _mr(" = ") + _mfrac(_mv("M", "f"), _mv("d"))
                + _mr(" = ") + _mfrac(_mr(f"{mf:.2f}"), _mr(f"{d_mm/1000:.3f}")) + _mr(f" = {tu:.2f} kN"),
                "بند ۱۰-۳-۷-۶", None,
            ),
            (
                "تسلیم کششی ورق بال و کنترل طول گروه پیچ (sh ≤ d)",
                _mv("R", "ny") + _mr(f" = {fy_p_mpa:.0f}×{bfa:.0f}×{tp:.0f}×10⁻³ = {fy_p_mpa*bfa*tp/1000:.1f} kN  |  ")
                + _mv("s", "h") + _mr(f" = {sh_bfp:.0f} mm {'≤' if sh_bfp <= d_mm + 1e-3 else '>'} d = {d_mm:.0f} mm"),
                f"{fl.get('total_bolt_count', 0)}×{fl.get('bolt_type', '')} ({fl.get('bolt_grade', '')})",
                sh_bfp <= d_mm + 1e-3,
            ),
            (
                f"ورق تکی جان و پیچ‌ها ({wb.get('bolt_rows', wb.get('bolt_count', 0))}×{wb.get('bolt_cols', 1)} — خروج از مرکز و جوش توأم)",
                _mr(f"PL {wb.get('plate_height_mm', 0):.0f}×{wb.get('plate_width_mm', 0):.0f}×{wb.get('plate_thickness_mm', 0):.0f} mm  |  "
                    f"{wb.get('bolt_rows', wb.get('bolt_count', 0))}×{wb.get('bolt_cols', 1)} {wb.get('bolt_type', '')} @{wb.get('bolt_spacing_mm', 0):.0f}mm  |  "
                    f"ex={wb.get('eccentricity_mm', 0):.0f}mm ⇒ ")
                + _mv("M", "u,w") + _mr(f" = {wb.get('Mu_web_kNm', 0):.1f} kN·m  |  ")
                + _mv("R", "u,max") + _mr(f" = {wb.get('critical_bolt_ru_kN', 0):.1f} kN  |  2×aw={wb.get('weld_aw_mm', 0):.0f}mm"),
                f"Vf = {vf:.1f} kN | Ubs={wb.get('block_shear_ubs', 1.0):.1f}", None,
            ),
        ])

    elif r.conn_type == "TREE_SPLICE":
        mf_sp = float(r.demands.get("Mf_splice_kNm", mf))
        x_sp = float(r.demands.get("x_splice_m", float(fl.get("stub_length_cm", 120.0)) / 100.0))
        f_fl = float(fl.get("F_flange_kN", mf_sp / max(0.05, (d_mm - tf_mm) / 1000.0)))
        f_top = float(fl.get("F_top_kN", 0.0))
        f_bot = float(fl.get("F_bottom_each_kN", 0.0))
        tp_t, w_t = float(fl.get("tp_top_mm", 0.0)), float(fl.get("width_top_mm", bf_mm))
        tp_b, w_b = float(fl.get("tp_bottom_mm", 0.0)), float(fl.get("width_bottom_each_mm", 0.0))
        dh_mm = float(fl.get("bolt_hole_mm", 26.0))
        a_top_cm2, a_bot_cm2 = (tp_t * w_t) / 100.0, (tp_b * w_b) / 100.0
        rn_y_top = fy_p_mpa * tp_t * w_t / 1000.0
        rn_r_top = 0.9 * fu_p_mpa * max(1.0, w_t - 2.0 * dh_mm) * tp_t / 1000.0
        rn_r_bot = 0.9 * fu_p_mpa * max(1.0, w_b - dh_mm) * tp_b / 1000.0
        d_steps.extend([
            (
                f"نیروی کل بال در محل وصله (x={x_sp:.2f}m — بند ۱۰-۳-۳-۳-۱۲)",
                _mv("F", "flange") + _mr(" = ") + _mfrac(_mv("M", "u,sp"), _mv("d") + _mr(" - ") + _mv("t", "f"))
                + _mr(" = ") + _mfrac(_mr(f"{mf_sp:.2f}"), _mr(f"{(d_mm - tf_mm)/1000:.3f}")) + _mr(f" = {f_fl:.2f} kN"),
                f"Stub = {fl.get('stub_length_cm', 0):.0f} cm", None,
            ),
            (
                "توزیع نیرو بین ورق بیرونی و دو ورق داخلی بال",
                _mv("F", "top") + _mr(" = ") + _mfrac(_mr(f"{a_top_cm2:.1f}"), _mr(f"{a_top_cm2:.1f} + 2×{a_bot_cm2:.1f}"))
                + _mr(f"×{f_fl:.1f} = {f_top:.1f} kN   |   ")
                + _mv("F", "bot,each") + _mr(f" = {f_bot:.1f} kN"),
                f"فولاد ورق: {fl.get('plate_steel', 'ST37')}", None,
            ),
            (
                "کنترل تسلیم و گسیختگی کششی ورق بیرونی بال",
                _mv("R", "ny") + _mr(f" = {fy_p_mpa:.0f}×{w_t:.0f}×{tp_t:.0f}×10⁻³ = {rn_y_top:.1f} kN  |  ")
                + _mv("R", "nu") + _mr(f" = 0.9×{fu_p_mpa:.0f}×({w_t:.0f}-2×{dh_mm:.0f})×{tp_t:.0f}×10⁻³ = {rn_r_top:.1f} kN"),
                f"Ftop = {f_top:.1f} kN | {'قبول' if f_top <= min(rn_y_top, rn_r_top) + 1e-2 else 'رد'}",
                f_top <= min(rn_y_top, rn_r_top) + 1e-2,
            ),
            (
                "کنترل گسیختگی کششی هر ورق داخلی بال و پیچ‌های بال",
                _mv("R", "nu,bot") + _mr(f" = 0.9×{fu_p_mpa:.0f}×({w_b:.0f}-{dh_mm:.0f})×{tp_b:.0f}×10⁻³ = {rn_r_bot:.1f} kN  |  ")
                + _mr(f"{fl.get('n_bolts_per_side', 0)}×{fl.get('bolt_type', '')}/side (L={fl.get('plate_total_length_mm', 0):.0f}mm)"),
                f"Fbot = {f_bot:.1f} kN | {'قبول' if f_bot <= rn_r_bot + 1e-2 else 'رد'}",
                f_bot <= rn_r_bot + 1e-2,
            ),
            (
                "وصله پیچی دوطرفه جان (برش + لنگر خروج از مرکز)",
                _mv("V", "u1") + _mr(f" = {wb.get('Vu1_per_plate_kN', 0):.1f} kN ,  ")
                + _mv("M", "u1") + _mr(" = ") + _mv("V", "u1") + _mr("·") + _mv("e")
                + _mr(f" = {wb.get('Vu1_per_plate_kN', 0):.1f}×{wb.get('eccentricity_mm', 0)/1000:.3f} = {wb.get('Mu1_per_plate_kNm', 0):.2f} kN·m  ⇒  ")
                + _mv("R", "u,bolt") + _mr(f" = {wb.get('critical_bolt_ru_kN', 0):.1f} kN"),
                f"2×PL {wb.get('splice_plate_height_mm', 0):.0f}×{wb.get('splice_plate_total_width_mm', 0):.0f}×{wb.get('splice_plate_thickness_mm', 0):.0f} | "
                f"{wb.get('bolt_rows_per_side', 0)}×{wb.get('bolt_cols_per_side', 0)} {wb.get('bolt_type', '')}/side", None,
            ),
        ])
        wah_t = r.geometry.get("weld_access_hole") or {}
        if wah_t.get("required"):
            d_steps.append((
                f"سوراخ دسترسی جوشکاری دستک به ستون ({wah_t.get('detail_fig', 'شکل ۱۰-۳-۲-۱')})",
                _mv("l") + _mr(f" = {wah_t.get('l_mm', 0):.0f} mm ,  ")
                + _mv("l", "2") + _mr(f" = {wah_t.get('l2_mm', 0):.0f} mm ,  ")
                + _mv("h", "2") + _mr(f" = {wah_t.get('h_mm', 0):.0f} mm ,  R = {wah_t.get('R_mm', 0):.0f} mm ,  α = {wah_t.get('alpha_deg', 0):.1f}° ≤ 25°"),
                f"بند {wah_t.get('clause', '10-3-2-11-5')} | Ra≤{wah_t.get('roughness_max_um', 13):.0f}µm",
                bool(wah_t.get("is_ok", True)),
            ))

    elif r.conn_type == "RBS":
        d_steps.append((
            "اتصال جان تیر به ستون (ورق برشی / جوش)",
            _mr(f"Mode: {wb.get('web_mode', '-')}  |  PL {wb.get('plate_height_mm', 0):.0f}×{wb.get('plate_width_mm', 0):.0f}×{wb.get('plate_thickness_mm', 0):.0f} mm  |  "
                f"{wb.get('bolt_count', 0)}×{wb.get('bolt_type', '')}  |  Weld aw={wb.get('weld_aw_mm', 0):.0f} mm"),
            f"Vf = {vf:.1f} kN", None,
        ))
        wah_r = r.geometry.get("weld_access_hole") or {}
        if wah_r.get("required"):
            d_steps.append((
                f"سوراخ دسترسی جوشکاری بال به ستون ({wah_r.get('detail_fig', 'شکل ۱۰-۲-۹-۷')})",
                _mv("l", "1") + _mr(f" = {wah_r.get('l_mm', 0):.0f} mm ,  ")
                + _mv("h", "1") + _mr(f" = {wah_r.get('h_mm', 0):.0f} mm ,  R = {wah_r.get('R_mm', 0):.0f} mm")
                + _mr("  |  سنگ‌زنی لبه‌ها (t>40mm) الزامی" if wah_r.get("heavy_section_gt40mm") else ""),
                f"بند {wah_r.get('clause', '10-2-9-1-4')}",
                bool(wah_r.get("is_ok", True)),
            ))

    if d_steps:
        b.add_mathcad_block(d_steps)


# ==============================================================================
# ۴. فصل ۳: محاسبات تشریحی کنترل ستون قوی – تیر ضعیف (SCWB — بند ۱۰-۳-۳-۳-۳)
# ==============================================================================

def _draw_scwb_mechanism_png(out_path: Path) -> Path:
    """ترسیم شماتیک آموزشی-مهندسی مکانیزم انتقال نیروها و لنگرها در کنترل ستون قوی – تیر ضعیف (SCWB)."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import matplotlib.patches as patches

    fig, ax = plt.subplots(figsize=(8.6, 5.4), dpi=180)
    ax.set_xlim(-5.2, 5.2)
    ax.set_ylim(-3.6, 3.6)
    ax.set_aspect("equal")
    ax.axis("off")
    fig.patch.set_facecolor("#FFFFFF")
    ax.set_facecolor("#FFFFFF")

    dc, db, sh, Lb, Hc = 0.90, 0.80, 1.15, 3.45, 2.65

    # بدنه ستون بالا/پایین، تیرهای چپ/راست و چشمه اتصال مرکزی
    ax.add_patch(patches.Rectangle((-dc/2, -Hc), dc, 2*Hc, facecolor="#E2E8F0", edgecolor="#1E293B", lw=1.6, zorder=2))
    ax.add_patch(patches.Rectangle((-Lb, -db/2), Lb - dc/2, db, facecolor="#DBEAFE", edgecolor="#1D4ED8", lw=1.5, zorder=2))
    ax.add_patch(patches.Rectangle((dc/2, -db/2), Lb - dc/2, db, facecolor="#DBEAFE", edgecolor="#1D4ED8", lw=1.5, zorder=2))
    ax.add_patch(patches.Rectangle((-dc/2, -db/2), dc, db, facecolor="#FEF3C7", edgecolor="#D97706", lw=1.6, ls="--", zorder=3))

    # محورهای تقارن و مرکز گره
    ax.plot([0, 0], [-Hc - 0.35, Hc + 0.35], color="#64748B", ls="-.", lw=0.9, zorder=4)
    ax.plot([-Lb - 0.25, Lb + 0.25], [0, 0], color="#64748B", ls="-.", lw=0.9, zorder=4)
    ax.plot(0, 0, "o", color="#DC2626", ms=5.5, zorder=6)

    # نقاط عطف میانه ارتفاع ستون بالا و پایین + نیروهای محوری و برشی ستون
    for y_inf, lbl in [(Hc, "Inflection Pt. (H_top / 2)"), (-Hc, "Inflection Pt. (H_bot / 2)")]:
        ax.plot(0, y_inf, "o", mfc="#FFFFFF", mec="#0F172A", mew=1.8, ms=7.5, zorder=6)
        ax.text(0.55, y_inf + (0.12 if y_inf > 0 else -0.18), lbl, fontsize=8.2, color="#334155", fontweight="bold", va="center")

    ax.annotate("", xy=(0, Hc + 0.08), xytext=(0, Hc + 0.72), arrowprops=dict(arrowstyle="-|>", color="#DC2626", lw=2.0))
    ax.text(-0.18, Hc + 0.45, r"$P_{uc,top}$", fontsize=10, color="#DC2626", ha="right", fontweight="bold")
    ax.annotate("", xy=(0, -Hc - 0.08), xytext=(0, -Hc - 0.72), arrowprops=dict(arrowstyle="-|>", color="#DC2626", lw=2.0))
    ax.text(-0.18, -Hc - 0.48, r"$P_{uc,bot}$", fontsize=10, color="#DC2626", ha="right", fontweight="bold")

    ax.annotate("", xy=(0.85, Hc), xytext=(0.08, Hc), arrowprops=dict(arrowstyle="-|>", color="#0F766E", lw=1.8))
    ax.text(0.92, Hc - 0.16, r"$V_{col}$", fontsize=9.5, color="#0F766E", fontweight="bold")
    ax.annotate("", xy=(-0.85, -Hc), xytext=(-0.08, -Hc), arrowprops=dict(arrowstyle="-|>", color="#0F766E", lw=1.8))
    ax.text(-0.92, -Hc + 0.14, r"$V_{col}$", fontsize=9.5, color="#0F766E", ha="right", fontweight="bold")

    # مفاصل پلاستیک تیرها در فاصله sh از بر ستون + Mpr، Vh و qu
    xh = dc / 2.0 + sh
    for sx, side_lbl in [(-1, "L"), (1, "R")]:
        ax.plot([sx * xh, sx * xh], [-db/2 - 0.22, db/2 + 0.22], color="#DC2626", ls="--", lw=1.3, zorder=5)
        ax.add_patch(patches.Circle((sx * xh, 0), 0.16, facecolor="#FCA5A5", edgecolor="#DC2626", lw=1.8, zorder=6))
        ax.text(sx * xh, -db/2 - 0.36, f"Plastic Hinge ({side_lbl})", fontsize=8, color="#B91C1C", ha="center", fontweight="bold")

        rad_arc = patches.FancyArrowPatch(
            (sx * (xh + 0.35), -0.30 if sx > 0 else 0.30),
            (sx * (xh + 0.35), 0.30 if sx > 0 else -0.30),
            connectionstyle=f"arc3,rad={0.55 if sx > 0 else -0.55}",
            arrowstyle="-|>", mutation_scale=12, color="#B91C1C", lw=1.8, zorder=7,
        )
        ax.add_patch(rad_arc)
        ax.text(sx * (xh + 0.78), 0.05, rf"$M_{{pr,{side_lbl}}}$", fontsize=10, color="#B91C1C", ha="center", fontweight="bold")

        y_arr1, y_arr2 = (0.15, 0.92) if sx > 0 else (-0.15, -0.92)
        ax.annotate("", xy=(sx * xh, y_arr2), xytext=(sx * xh, y_arr1), arrowprops=dict(arrowstyle="-|>", color="#1D4ED8", lw=1.9), zorder=7)
        ax.text(sx * (xh + 0.14), y_arr2 + (0.08 if sx > 0 else -0.14), rf"$V_{{h,{side_lbl}}}$", fontsize=9.5, color="#1D4ED8", ha="left" if sx > 0 else "right", fontweight="bold")

        x_q0, x_q1 = (dc/2 + 0.12, xh - 0.12) if sx > 0 else (-xh + 0.12, -dc/2 - 0.12)
        ax.plot([x_q0, x_q1], [db/2 + 0.45, db/2 + 0.45], color="#7C3AED", lw=1.3)
        for k in range(4):
            xq = x_q0 + (x_q1 - x_q0) * (k / 3.0)
            ax.annotate("", xy=(xq, db/2 + 0.03), xytext=(xq, db/2 + 0.45), arrowprops=dict(arrowstyle="-|>", color="#7C3AED", lw=1.0))
        ax.text((x_q0 + x_q1)/2, db/2 + 0.56, r"$q_u$", fontsize=9.2, color="#7C3AED", ha="center", fontweight="bold")

    # لنگرهای ستون در تراز بال بالا و پایین تیر
    ax.annotate("", xy=(dc/2 + 0.12, db/2 + 0.15), xytext=(-dc/2 - 0.12, db/2 + 0.15),
                arrowprops=dict(arrowstyle="-|>", connectionstyle="arc3,rad=-0.25", color="#0F766E", lw=1.8), zorder=7)
    ax.text(-dc/2 - 0.18, db/2 + 0.34, r"$M_{pc,top}$", fontsize=9.8, color="#0F766E", ha="right", fontweight="bold")

    ax.annotate("", xy=(-dc/2 - 0.12, -db/2 - 0.15), xytext=(dc/2 + 0.12, -db/2 - 0.15),
                arrowprops=dict(arrowstyle="-|>", connectionstyle="arc3,rad=-0.25", color="#0F766E", lw=1.8), zorder=7)
    ax.text(dc/2 + 0.18, -db/2 - 0.34, r"$M_{pc,bot}$", fontsize=9.8, color="#0F766E", ha="left", fontweight="bold")

    # خطوط اندازه‌گذاری کلیدی
    def _dim_h(x1, x2, y, txt, col="#334155"):
        ax.annotate("", xy=(x1, y), xytext=(x2, y), arrowprops=dict(arrowstyle="<->", color=col, lw=1.1))
        ax.plot([x1, x1], [y - 0.08, y + 0.08], color=col, lw=0.9)
        ax.plot([x2, x2], [y - 0.08, y + 0.08], color=col, lw=0.9)
        ax.text((x1 + x2)/2, y - 0.14, txt, fontsize=8.8, color=col, ha="center", va="top", fontweight="bold")

    def _dim_v(x, y1, y2, txt, col="#334155"):
        ax.annotate("", xy=(x, y1), xytext=(x, y2), arrowprops=dict(arrowstyle="<->", color=col, lw=1.1))
        ax.plot([x - 0.08, x + 0.08], [y1, y1], color=col, lw=0.9)
        ax.plot([x - 0.08, x + 0.08], [y2, y2], color=col, lw=0.9)
        ax.text(x + 0.12, (y1 + y2)/2, txt, fontsize=8.8, color=col, ha="left", va="center", fontweight="bold")

    _dim_h(0, dc/2, -1.35, r"$d_c/2$", "#0F172A")
    _dim_h(dc/2, xh, -1.35, r"$s_h$", "#B91C1C")
    _dim_h(0, xh, -1.92, r"$s_h + d_c/2$", "#1D4ED8")
    _dim_v(Lb + 0.30, -db/2, db/2, r"$d_b$", "#1D4ED8")
    _dim_v(-Lb - 0.65, -Hc, Hc, r"$H_{avg}$", "#0F766E")
    _dim_v(-Lb - 1.25, db/2, Hc, r"$\frac{H_{top}-d_b}{2}$", "#334155")

    box_txt = (
        "Moment Transfer to Joint Centerline (Clause 10-3-3-3-3):\n"
        r"$\Sigma M^*_{pc} = (M_{pc,top} + M_{pc,bot}) \cdot \frac{H_{avg}}{H_{avg} - d_b}$" + "\n"
        r"$\Sigma M^*_{pb} = \Sigma M_{pr} + \Sigma V_h (s_h + d_c/2) + \Delta M_q$" + "\n"
        r"Check: $\Sigma M^*_{pc} / \Sigma M^*_{pb} \geq 1.0$"
    )
    ax.text(
        2.95, -2.55, box_txt, fontsize=8.3, color="#0F172A", ha="center", va="center",
        bbox=dict(boxstyle="round,pad=0.45", facecolor="#F8FAFC", edgecolor="#1B365D", lw=1.2),
    )

    ax.set_title("Strong-Column / Weak-Beam (SCWB) Free-Body & Moment Transfer Schematic", fontsize=10.5, fontweight="bold", color="#1B365D", pad=8)
    fig.tight_layout()
    fig.savefig(out_path, dpi=180, bbox_inches="tight")
    plt.close(fig)
    return out_path


def _add_scwb_chapter(
    b: _CalcDocBuilder,
    scwb_results: List[JointSCWBResult],
    snap: Optional[StructuralModelSnapshot],
    params: DesignParameters,
    max_detailed: int = 6,
) -> None:
    b.doc.add_page_break()
    b.add_h("۳. کنترل ضابطه تیر ضعیف – ستون قوی (SCWB)", level=1, size=14.5)
    n_tot = len(scwb_results)
    n_ok = sum(1 for s in scwb_results if s.overall_ok)
    n_ng = n_tot - n_ok
    b.add_p(
        f"مطابق بند ۱۰-۳-۳-۳-۳ مبحث دهم، در تمامی گره‌های قاب خمشی ویژه باید مجموع مقاومت خمشی کاهش‌یافته ستون‌های "
        f"بالا و پایین در محور تلاقی گره (ΣM*pc) حداقل برابر {params.scwb_min_ratio:.2f} برابر مجموع لنگرهای پلاستیک "
        f"محتمل تیرهای متصل منتقل‌شده به محور ستون (ΣM*pb) باشد. "
        f"نتیجه اسکن کل سازه ({n_tot} گره): {n_ok} گره قبول و {n_ng} گره ردشده.",
        bold=True,
    )

    # درج شماتیک مکانیزم انتقال نیروها و لنگرها به مرکز گره
    try:
        with tempfile.TemporaryDirectory() as _sc_tmp:
            img_scwb = _draw_scwb_mechanism_png(Path(_sc_tmp) / "scwb_mechanism.png")
            p_sc = b.doc.add_paragraph()
            p_sc.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p_sc.add_run().add_picture(str(img_scwb), width=Inches(5.8))
    except Exception:
        pass

    b.add_step_banner("روابط مبنای آیین‌نامه‌ای کنترل ستون قوی – تیر ضعیف", "بند ۱۰-۳-۳-۳-۳ مبحث دهم")
    b.add_mathcad_block([
        (
            "مقاومت خمشی کاهش‌یافته ستون تحت Pu تشدیدیافته و خمش عمود بر صفحه",
            _mv("M", "pc") + _mr(" = ") + _mv("Z", "c") + _mv("F", "yc")
            + _mparen(_mr("1 - ") + _mfrac(_mv("P", "uc"), _mv("A", "g") + _mv("F", "yc")) + _mr(" - ") + _mfrac(_mv("M", "r,⊥"), _mv("Z", "⊥") + _mv("F", "yc"))),
            "نیروی محوری Ω0", None,
        ),
        (
            "انتقال مقاومت ستون‌ها به محور تلاقی تیر-ستون",
            _mr("Σ") + _mv("M", "pc", "*") + _mr(" = ")
            + _mparen(_mv("M", "pc,top") + _mr(" + ") + _mv("M", "pc,bot")) + _mr("·")
            + _mfrac(_mv("H", "avg"), _mv("H", "avg") + _mr(" - ") + _mv("d", "b")),
            "گره میانی", None,
        ),
        (
            "انتقال لنگرهای تیر به محور ستون و کنترل نسبت نهایی",
            _mr("Σ") + _mv("M", "pb", "*") + _mr(" = Σ") + _mv("M", "pr") + _mr(" + Σ")
            + _mv("V", "h") + _mparen(_mv("s", "h") + _mr(" + ") + _mfrac(_mv("d", "c"), _mr("2")))
            + _mr(" + Δ") + _mv("M", "q") + _mr("   ⇒   ")
            + _mfrac(_mr("Σ") + _mv("M", "pc", "*"), _mr("Σ") + _mv("M", "pb", "*")) + _mr(f" ≥ {params.scwb_min_ratio:.2f}"),
            "شرط قبولی", None,
        ),
    ])

    def _min_ratio(s: JointSCWBResult) -> float:
        vals = [d.ratio for d in (s.dir_x, s.dir_y) if (d is not None and d.ratio is not None)]
        return min(vals) if vals else 99.0

    ordered = sorted(scwb_results, key=_min_ratio)

    b.add_h("۳-۱. جدول خلاصه نتایج SCWB (بحرانی‌ترین گره‌های سازه)", level=2, size=12)
    t_rows = []
    for s in ordered[:40]:
        rx = f"{s.dir_x.ratio:.2f}" if (s.dir_x and s.dir_x.ratio is not None) else "-"
        ry = f"{s.dir_y.ratio:.2f}" if (s.dir_y and s.dir_y.ratio is not None) else "-"
        mx_c = f"{s.dir_x.sum_mpc_star_kNm:.0f}/{s.dir_x.sum_mpb_star_kNm:.0f}" if (s.dir_x and s.dir_x.has_beams) else "-"
        my_c = f"{s.dir_y.sum_mpc_star_kNm:.0f}/{s.dir_y.sum_mpb_star_kNm:.0f}" if (s.dir_y and s.dir_y.has_beams) else "-"
        t_rows.append([
            s.joint_name, s.story, s.bottom_col_section, s.above_col_section,
            mx_c, rx, my_c, ry, "قبول (OK)" if s.overall_ok else "رد (NG)",
        ])
    b.make_table(
        ["گره", "طبقه", "ستون پایین", "ستون بالا", "ΣM*pc/ΣM*pb (X)", "نسبت X", "ΣM*pc/ΣM*pb (Y)", "نسبت Y", "وضعیت"],
        t_rows, status_col=8,
    )

    b.add_h(f"۳-۲. حل تشریحی گام‌به‌گام کنترل SCWB برای {min(max_detailed, len(ordered))} گره شاخص و بحرانی", level=2, size=12)
    # انتخاب گره‌های شاخص غیرتکراری (بر اساس طبقه، مقطع ستون پایین/بالا و وضعیت)
    detailed_joints = []
    _seen_sc = set()
    # تضمین حضور حداقل ۲ گره CFT (در صورت وجود) در حل تشریحی SCWB
    _cft_sc_added = 0
    for _j in ordered:
        if "CFT" in (_j.bottom_col_section or "").upper():
            _sig = (_j.story, _j.bottom_col_section, _j.above_col_section, _j.overall_ok)
            if _sig not in _seen_sc:
                _seen_sc.add(_sig)
                detailed_joints.append(_j)
                _cft_sc_added += 1
            if _cft_sc_added >= 2:
                break
    for _j in ordered:
        _sig = (_j.story, _j.bottom_col_section, _j.above_col_section, _j.overall_ok)
        if _sig not in _seen_sc:
            _seen_sc.add(_sig)
            detailed_joints.append(_j)
        if len(detailed_joints) >= max_detailed:
            break
    for j in detailed_joints:
        b.add_step_banner(
            f"گره {j.joint_name} — طبقه {j.story} | ستون پایین: {j.bottom_col_section} | ستون بالا: {j.above_col_section}",
            "قبول (OK)" if j.overall_ok else "ردشده — نیازمند بازنگری ستون (NG)",
        )
        col_bot: Optional[ColumnData] = snap.columns.get(j.bottom_col_name) if snap else None
        col_top: Optional[ColumnData] = snap.columns.get(j.above_col_name) if (snap and j.above_col_name in snap.columns) else None

        steps: List[Tuple[str, str, str, Optional[bool]]] = []
        for gdir, d_res in (("X", j.dir_x), ("Y", j.dir_y)):
            if d_res is None or not d_res.has_beams:
                continue
            beam_lbls = [
                f"{snap.beams[bn].label}({snap.beams[bn].section_name})"
                for bn in d_res.beam_names if (snap and bn in snap.beams)
            ]
            beam_depths = [
                snap.beams[bn].section.d
                for bn in d_res.beam_names if (snap and bn in snap.beams and snap.beams[bn].section and snap.beams[bn].section.d > 0)
            ]
            mean_db = (sum(beam_depths) / len(beam_depths)) if beam_depths else 0.5

            if col_bot and col_bot.section and col_bot.section.is_valid_geometry:
                ax_b = get_column_axis_mapping(col_bot, gdir)
                mat_b = get_column_material(col_bot, params)
                z_b_cm3 = ax_b["z_in_plane"] * 1e6
                py_b = col_bot.section.area * mat_b.fy
                mr_term = (
                    _mr(" - ") + _mfrac(_mr(f"{d_res.mr_ortho_below_kNm:.1f}"), _mr(f"{mat_b.fy * ax_b['z_ortho']:.0f}"))
                    if (d_res.mr_ortho_below_kNm > 0.1 and ax_b["z_ortho"] > 1e-9) else _mr("")
                )
                if getattr(d_res, "is_cft_composite", False) and "CFT" in (j.bottom_col_section or "").upper():
                    steps.append((
                        f"جهت {gdir} — ظرفیت خمشی مختلط CFT ستون پایینی ({j.bottom_col_section})",
                        _mv("M", f"pcc,bot,{gdir}", "*") + _mr(f" = {d_res.mpc_below_kNm:.2f} kN·m  (اندرکنش P-M مقطع پرشده با بتن — بند ۱۰-۳-۵-۵-۱ و ۱۰-۲-۸-۱۰-۵)"),
                        f"Pu={d_res.pu_below_kN:.0f} kN | مقایسه فولادی تنها: {getattr(d_res, 'mpc_steel_only_sum_kNm', 0.0):.0f} kN·m", None,
                    ))
                else:
                    steps.append((
                        f"جهت {gdir} — ظرفیت ستون پایینی ({j.bottom_col_section})",
                        _mv("M", f"pc,bot,{gdir}") + _mr(f" = {z_b_cm3:.0f}×{mat_b.fy_mpa:.0f}×10⁻³ × ")
                        + _mparen(_mr("1 - ") + _mfrac(_mr(f"{d_res.pu_below_kN:.1f}"), _mr(f"{py_b:.0f}")) + mr_term)
                        + _mr(f" = {d_res.mpc_below_kNm:.2f} kN·m"),
                        f"Pu={d_res.pu_below_kN:.0f} kN, Py={py_b:.0f} kN", None,
                    ))

            if col_top and col_top.section and col_top.section.is_valid_geometry:
                ax_t = get_column_axis_mapping(col_top, gdir)
                mat_t = get_column_material(col_top, params)
                z_t_cm3 = ax_t["z_in_plane"] * 1e6
                py_t = col_top.section.area * mat_t.fy
                mr_t = (
                    _mr(" - ") + _mfrac(_mr(f"{d_res.mr_ortho_above_kNm:.1f}"), _mr(f"{mat_t.fy * ax_t['z_ortho']:.0f}"))
                    if (d_res.mr_ortho_above_kNm > 0.1 and ax_t["z_ortho"] > 1e-9) else _mr("")
                )
                if getattr(d_res, "is_cft_composite", False) and "CFT" in (j.above_col_section or "").upper():
                    steps.append((
                        f"جهت {gdir} — ظرفیت خمشی مختلط CFT ستون بالایی ({j.above_col_section})",
                        _mv("M", f"pcc,top,{gdir}", "*") + _mr(f" = {d_res.mpc_above_kNm:.2f} kN·m  (اندرکنش P-M مقطع CFT — بند ۱۰-۳-۵-۵-۱)"),
                        f"Pu={d_res.pu_above_kN:.0f} kN", None,
                    ))
                else:
                    steps.append((
                        f"جهت {gdir} — ظرفیت ستون بالایی ({j.above_col_section})",
                        _mv("M", f"pc,top,{gdir}") + _mr(f" = {z_t_cm3:.0f}×{mat_t.fy_mpa:.0f}×10⁻³ × ")
                        + _mparen(_mr("1 - ") + _mfrac(_mr(f"{d_res.pu_above_kN:.1f}"), _mr(f"{py_t:.0f}")) + mr_t)
                        + _mr(f" = {d_res.mpc_above_kNm:.2f} kN·m"),
                        f"Pu={d_res.pu_above_kN:.0f} kN", None,
                    ))

            if col_bot and col_top:
                h_avg = 0.5 * (col_top.length_real + col_bot.length_real)
                steps.append((
                    f"جهت {gdir} — انتقال مجموع مقاومت ستون‌ها به محور گره",
                    _mr("Σ") + _mv("M", "pc", "*") + _mr(f" = ({d_res.mpc_above_kNm:.1f} + {d_res.mpc_below_kNm:.1f}) × ")
                    + _mfrac(_mr(f"{h_avg:.2f}"), _mr(f"{h_avg:.2f} - {mean_db:.2f}"))
                    + _mr(f" = {d_res.sum_mpc_star_kNm:.2f} kN·m"),
                    f"تیرها: {', '.join(beam_lbls[:2])}", None,
                ))

            ok_d = bool(d_res.is_ok)
            ratio_v = d_res.ratio if d_res.ratio is not None else 0.0
            num_pass = ratio_v >= params.scwb_min_ratio - 1e-6
            exempt_tag = "  (معاف بام)" if (ok_d and not num_pass) else ""
            steps.append((
                f"جهت {gdir} — کنترل نسبت نهایی SCWB",
                _mfrac(_mr("Σ") + _mv("M", "pc", "*"), _mr("Σ") + _mv("M", "pb", "*"))
                + _mr(" = ") + _mfrac(_mr(f"{d_res.sum_mpc_star_kNm:.2f}"), _mr(f"{d_res.sum_mpb_star_kNm:.2f}"))
                + _mr(f" = {ratio_v:.3f} {'≥' if num_pass else '<'} {params.scwb_min_ratio:.2f}{exempt_tag}"),
                f"{'قبول (OK)' if ok_d else 'رد (NG)'}" + (f" — {d_res.note}" if d_res.note else ""),
                ok_d,
            ))

        b.add_mathcad_block(steps)


# ==============================================================================
# ۵. فصل ۴: محاسبات تشریحی چشمه اتصال، ورق مضاعف و ورق پیوستگی (Panel Zone)
# ==============================================================================
def _add_panel_zone_chapter(
    b: _CalcDocBuilder,
    pz_results: List[JointPanelZoneResult],
    snap: Optional[StructuralModelSnapshot],
    params: DesignParameters,
    max_detailed: int = 6,
) -> None:
    b.doc.add_page_break()
    b.add_h("۴. طراحی چشمه اتصال ستون، ورق مضاعف جان و ورق پیوستگی", level=1, size=14.5)
    n_dp = sum(1 for j in pz_results if j.max_t_doubler_x_mm > 0 or j.max_t_doubler_y_mm > 0)
    n_cp = sum(1 for j in pz_results if j.max_t_continuity_mm > 0)
    b.add_p(
        f"مطابق بندهای ۱۰-۲-۹-۱۰ و ۱۰-۳-۳-۳-۹ مبحث دهم، در تمامی {len(pz_results)} گره سازه پنج کنترل برش چشمه اتصال، "
        f"خمش موضعی بال ستون، تسلیم موضعی جان، چروکیدگی جان و کمانش فشاری جان انجام شد. "
        f"نتیجه: {n_dp} گره نیازمند تقویت برشی چشمه اتصال (ورق مضاعف در ستون H یا افزایش ضخامت جداره در ستون BOX) و "
        f"{n_cp} گره نیازمند ورق پیوستگی / دیافراگم داخلی می‌باشند.",
        bold=True,
    )

    b.add_step_banner("روابط آیین‌نامه‌ای چشمه اتصال و ۴ کنترل موضعی بال و جان ستون", "بندهای ۱۰-۲-۹-۱۰ و ۱۰-۳-۳-۳-۹")
    b.add_mathcad_block([
        (
            "برش طراحی و مقاومت اسمی چشمه اتصال",
            _mv("V", "up") + _mr(" = Σ") + _mv("T", "f") + _mr(" - ") + _mv("V", "col") + _mr("   |   ")
            + _mv("R", "n,PZ") + _mr(" = 0.6") + _mv("F", "yc") + _mv("d", "c") + _mv("t", "w")
            + _mparen(_mr("1 + ") + _mfrac(_mr("3") + _mv("b", "cf") + _mv("t", "cf", "2"), _mv("d", "b") + _mv("d", "c") + _mv("t", "w"))),
            "بند ۱۰-۳-۳-۳-۹", None,
        ),
        (
            "ضابطه فشردگی جان چشمه اتصال و ضخامت ورق مضاعف",
            _mv("t", "pz") + _mr(" ≥ ") + _mfrac(_mv("d", "z") + _mr(" + ") + _mv("w", "z"), _mr("90")) + _mr("   |   ")
            + _mv("t", "dp,tot") + _mr(" = ") + _mfrac(_mv("V", "up") + _mr(" - ") + _mv("R", "n,PZ"), _mr("0.6") + _mv("F", "yp") + _mv("d", "c")),
            "کنترل کمانش برشی", None,
        ),
        (
            "خمش موضعی بال (Rn1) و تسلیم موضعی جان (Rn2)",
            _mv("R", "n1") + _mr(" = 6.25") + _mv("F", "yc") + _mv("t", "cf", "2") + _mr("   |   ")
            + _mv("R", "n2") + _mr(" = ") + _mv("F", "yc") + _mv("t", "w,eff") + _mparen(_mr("5") + _mv("k", "c") + _mr(" + ") + _mv("l", "b")),
            "بند ۱۰-۲-۹-۱۰-۱ و ۲", None,
        ),
        (
            "چروکیدگی جان (Rn3) و کمانش فشاری جان (Rn4)",
            _mv("R", "n3") + _mr(" = 0.72") + _mv("t", "w,eff", "2")
            + _mparen(_mr("1 + 3") + _mfrac(_mv("l", "b"), _mv("d", "c")) + _mparen(_mfrac(_mv("t", "w,eff"), _mv("t", "cf"))) + _mr("^1.5"))
            + _msqrt(_mfrac(_mv("E") + _mv("F", "yc") + _mv("t", "cf"), _mv("t", "w,eff")))
            + _mr("   |   ") + _mv("R", "n4") + _mr(" = ") + _mfrac(_mr("24") + _mv("t", "w,eff", "3") + _msqrt(_mv("E") + _mv("F", "yc")), _mv("h", "c")),
            "بند ۱۰-۲-۹-۱۰-۳ و ۵", None,
        ),
    ])

    def _pz_priority(j: JointPanelZoneResult) -> Tuple[int, float, float]:
        has_dp = 1 if (j.max_t_doubler_x_mm > 0 or j.max_t_doubler_y_mm > 0) else 0
        has_cp = 1 if j.max_t_continuity_mm > 0 else 0
        max_dcr = max(
            (j.dir_x.pz_dcr if (j.dir_x and j.dir_x.has_beams) else 0.0),
            (j.dir_y.pz_dcr if (j.dir_y and j.dir_y.has_beams) else 0.0),
        )
        return (-(has_dp * 2 + has_cp), -max_dcr, -j.max_t_continuity_mm)

    ordered = sorted(pz_results, key=_pz_priority)

    b.add_h("۴-۱. جدول خلاصه طراحی چشمه اتصال و ورق پیوستگی (بحرانی‌ترین گره‌ها)", level=2, size=12)
    p_rows = []
    for j in ordered[:40]:
        jd = j.to_dict()
        dcr_x = f"{j.dir_x.pz_dcr:.2f}" if (j.dir_x and j.dir_x.has_beams) else "-"
        dcr_y = f"{j.dir_y.pz_dcr:.2f}" if (j.dir_y and j.dir_y.has_beams) else "-"
        if jd.get("doubler_mode_X") == "BOX_THICKER_WALL" or jd.get("doubler_mode_Y") == "BOX_THICKER_WALL":
            dp_s = f"جداره باکس: {jd['box_pz_wall_X_mm']:.0f}/{jd['box_pz_wall_Y_mm']:.0f}mm"
        elif j.max_t_doubler_x_mm > 0 or j.max_t_doubler_y_mm > 0:
            dp_s = f"مضاعف: {j.max_t_doubler_x_mm:.0f}/{j.max_t_doubler_y_mm:.0f}mm"
        else:
            dp_s = "بدون نیاز"
        cmode_j = jd.get('continuity_mode', 'NONE')
        if j.max_t_continuity_mm > 0:
            if cmode_j == 'CFT_PERFORATED_DIAPHRAGM':
                d_pr = float(jd.get('cft_pour_hole_diam_mm', 0.0) or 0.0)
                cp_s = f"دیافراگم سوراخ‌دار CFT: 2×PL{j.max_t_continuity_mm:.0f} (Ø{d_pr:.0f})"
            elif cmode_j == 'INTERNAL_DIAPHRAGM':
                cp_s = f"دیافراگم BOX: 2×PL{j.max_t_continuity_mm:.0f}"
            else:
                cp_s = f"پیوستگی: 2×PL{j.max_t_continuity_mm:.0f}"
        else:
            cp_s = "بدون نیاز"
        need_any = (dp_s != "بدون نیاز" or cp_s != "بدون نیاز")
        p_rows.append([
            j.joint_name, j.story, j.bottom_col_section,
            f"{dcr_x} / {dcr_y}", dp_s, cp_s,
            "نیاز به تقویت" if need_any else "قبول (OK)",
        ])
    b.make_table(
        ["گره", "طبقه", "مقطع ستون", "DCR چشمه X/Y", "تقویت برشی چشمه", "ورق پیوستگی", "وضعیت"],
        p_rows, status_col=6,
    )

    detailed_pz = []
    _seen_pz = set()
    _cft_pz_added = 0
    for _j in ordered:
        if "CFT" in (_j.bottom_col_section or "").upper():
            _sig = (_j.story, _j.bottom_col_section, round(_j.max_t_doubler_x_mm, 0), round(_j.max_t_doubler_y_mm, 0), round(_j.max_t_continuity_mm, 0))
            if _sig not in _seen_pz:
                _seen_pz.add(_sig)
                detailed_pz.append(_j)
                _cft_pz_added += 1
            if _cft_pz_added >= 2:
                break
    for _j in ordered:
        _sig = (_j.story, _j.bottom_col_section, round(_j.max_t_doubler_x_mm, 0), round(_j.max_t_doubler_y_mm, 0), round(_j.max_t_continuity_mm, 0))
        if _sig not in _seen_pz:
            _seen_pz.add(_sig)
            detailed_pz.append(_j)
        if len(detailed_pz) >= max_detailed:
            break
    b.add_h(f"۴-۲. حل تشریحی گام‌به‌گام چشمه اتصال برای {len(detailed_pz)} تیپ گره شاخص", level=2, size=12)
    for j in detailed_pz:
        col_bot: Optional[ColumnData] = snap.columns.get(j.bottom_col_name) if snap else None
        fam = col_bot.section.shape_family if (col_bot and col_bot.section) else "BOX"
        b.add_step_banner(
            f"گره {j.joint_name} — طبقه {j.story} | ستون {j.bottom_col_section} ({fam})",
            f"پیوستگی: {j.max_t_continuity_mm:.0f}mm | مضاعف X/Y: {j.max_t_doubler_x_mm:.0f}/{j.max_t_doubler_y_mm:.0f}mm",
        )
        steps: List[Tuple[str, str, str, Optional[bool]]] = []
        for gdir, d_res in (("X", j.dir_x), ("Y", j.dir_y)):
            if d_res is None or not d_res.has_beams:
                continue

            dc_mm = tfc_mm = twe_mm = kc_mm = hc_mm = lb_mm = db_mm = 0.0
            fy_c_mpa, e_c_mpa = 240.0, 200000.0
            if col_bot and col_bot.section and col_bot.section.is_valid_geometry:
                ax = get_column_axis_mapping(col_bot, gdir)
                mc = get_column_material(col_bot, params)
                dc_mm = ax["d_in_plane"] * 1000.0
                tfc_mm = ax["tf_col"] * 1000.0
                twe_mm = ax["tw_eff"] * 1000.0
                kc_mm = ax["k_col"] * 1000.0
                hc_mm = ax["h_clear"] * 1000.0
                fy_c_mpa, e_c_mpa = mc.fy_mpa, mc.e / 1000.0
            if snap and d_res.critical_beam in snap.beams and snap.beams[d_res.critical_beam].section:
                bs = snap.beams[d_res.critical_beam].section
                lb_mm, db_mm = bs.tf * 1000.0, bs.d * 1000.0
            if getattr(d_res, "crit_lb_mm", 0.0) > 1e-3:
                lb_mm = float(d_res.crit_lb_mm)
            elif len(d_res.checks) >= 3 and fy_c_mpa > 0 and twe_mm > 0:
                k_f_num = 2.5 if j.is_roof else 5.0
                lb_est = (d_res.checks[2].capacity * 1000.0) / (fy_c_mpa * twe_mm) - k_f_num * kc_mm
                if lb_est > 1.0:
                    lb_mm = round(lb_est, 1)

            ok_pz = not d_res.doubler_plate_needed
            v_conc_val = float(getattr(d_res, "v_conc_pz_kN", 0.0) or 0.0)
            cft_pz_tag = (
                f"  [شامل سهم هسته بتنی C{getattr(d_res, 'cft_fc_mpa', 35):.0f}: Vnc = 0.06Kc·Ac·√f'c = {v_conc_val:.1f} kN — بند ۱۰-۲-۸-۱۰-۴-پ]"
                if (getattr(d_res, "is_cft", False) and v_conc_val > 1.0) else ""
            )
            steps.append((
                f"جهت {gdir} — برش چشمه اتصال {'CFT ' if getattr(d_res, 'is_cft', False) else ''}(Vup در برابر Rn,PZ)",
                _mv("V", "up") + _mr(f" = {d_res.sum_T_kN:.1f} - {d_res.col_shear_kN:.1f} = {d_res.vup_kN:.1f} kN  |  ")
                + _mv("R", "n,PZ") + _mr(f" = {d_res.rn_panel_zone_kN:.1f} kN  (dc={dc_mm:.0f}, tw,eff={twe_mm:.0f}mm){cft_pz_tag}"),
                f"D/C = {d_res.pz_dcr:.3f} | {'قبول (OK)' if ok_pz else ('افزایش جداره باکس به ' + str(int(d_res.box_pz_wall_thickness_mm)) + 'mm' if d_res.doubler_mode == 'BOX_THICKER_WALL' else 'ورق مضاعف ' + str(int(d_res.t_doubler_each_mm)) + 'mm')}",
                ok_pz,
            ))

            if d_res.doubler_plate_needed and dc_mm > 0:
                wz_mm = max(50.0, dc_mm - 2.0 * tfc_mm)
                dz_mm = max(50.0, db_mm)
                t_comp_mm = (wz_mm + dz_mm) / 90.0
                steps.append((
                    f"جهت {gdir} — کنترل فشردگی جان و ضخامت تقویتی چشمه اتصال",
                    _mv("t", "comp") + _mr(" = ") + _mfrac(_mr(f"{dz_mm:.0f} + {wz_mm:.0f}"), _mr("90"))
                    + _mr(f" = {t_comp_mm:.1f} mm  ⇒  ")
                    + (_mr(f"Box Wall → {d_res.box_pz_wall_thickness_mm:.0f} mm (بدون ورق بیرونی)")
                       if d_res.doubler_mode == "BOX_THICKER_WALL"
                       else _mv("t", "dp,each") + _mr(f" = {d_res.t_doubler_each_mm:.0f} mm")),
                    "بند ۱۰-۳-۳-۳-۹", True,
                ))

            if len(d_res.checks) >= 5 and tfc_mm > 0 and twe_mm > 0:
                ck1, ck2, ck3, ck4 = d_res.checks[1], d_res.checks[2], d_res.checks[3], d_res.checks[4]
                roof_fac = "0.5×" if j.is_roof else ""
                k_fac = "2.5" if j.is_roof else "5"
                steps.extend([
                    (
                        f"جهت {gdir} — ۱) خمش موضعی بال ستون",
                        _mv("R", "n1") + _mr(f" = {roof_fac}6.25×{fy_c_mpa:.0f}×{tfc_mm:.1f}²×10⁻³ = {ck1.capacity:.1f} kN  {'≥' if ck1.is_ok else '<'}  {ck1.demand:.1f} kN"),
                        f"بند ۱۰-۲-۹-۱۰-۱ | D/C={ck1.dcr:.3f}", ck1.is_ok,
                    ),
                    (
                        f"جهت {gdir} — ۲) تسلیم موضعی جان ستون",
                        _mv("R", "n2") + _mr(f" = {fy_c_mpa:.0f}×{twe_mm:.1f}×({k_fac}×{kc_mm:.1f}+{lb_mm:.1f})×10⁻³ = {ck2.capacity:.1f} kN  {'≥' if ck2.is_ok else '<'}  {ck2.demand:.1f} kN"),
                        f"بند ۱۰-۲-۹-۱۰-۲ | D/C={ck2.dcr:.3f}", ck2.is_ok,
                    ),
                    (
                        f"جهت {gdir} — ۳) چروکیدگی جان ستون",
                        _mv("R", "n3") + _mr(f" = {ck3.capacity:.1f} kN  {'≥' if ck3.is_ok else '<'}  ") + _mv("T", "max") + _mr(f" = {ck3.demand:.1f} kN"),
                        f"بند ۱۰-۲-۹-۱۰-۳ | D/C={ck3.dcr:.3f}", ck3.is_ok,
                    ),
                    (
                        f"جهت {gdir} — ۴) کمانش فشاری جان ستون",
                        _mv("R", "n4") + _mr(f" = {roof_fac}") + _mfrac(_mr(f"24×{twe_mm:.1f}³×") + _msqrt(_mr(f"{e_c_mpa:.0f}×{fy_c_mpa:.0f}")), _mr(f"{hc_mm:.0f}×10³"))
                        + _mr(f" = {ck4.capacity:.1f} kN  {'≥' if ck4.is_ok else '<'}  {ck4.demand:.1f} kN"),
                        f"بند ۱۰-۲-۹-۱۰-۵ | D/C={ck4.dcr:.3f}", ck4.is_ok,
                    ),
                ])

            if d_res.continuity_plate_needed:
                if d_res.continuity_mode == "CFT_PERFORATED_DIAPHRAGM":
                    d_pr = float(getattr(d_res, "cft_pour_hole_diam_mm", 200.0) or 200.0)
                    d_vt = float(getattr(d_res, "cft_vent_hole_diam_mm", 25.0) or 25.0)
                    cp_lbl = f"دیافراگم سوراخ‌دار CFT (بند ۱۰-۳-۵-۷-۴: tcp ≥ tbf | سوراخ بتن‌ریزی Ø{d_pr:.0f}mm + ۴×Ø{d_vt:.0f}mm هواگیری)"
                elif d_res.continuity_mode == "INTERNAL_DIAPHRAGM":
                    cp_lbl = "دیافراگم داخلی BOX (3×CJP + 1×ESW)"
                else:
                    cp_lbl = "ورق پیوستگی دوطرفه"
                steps.append((
                    f"جهت {gdir} — ضخامت نهایی ورق پیوستگی / دیافراگم",
                    _mv("t", "cp,req") + _mr(f" = {d_res.t_continuity_req_mm:.2f} mm  ⇒  ")
                    + _mv("t", "cp,sel") + _mr(f" = {d_res.t_continuity_selected_mm:.0f} mm  (min Rn = {d_res.min_local_rn_kN:.1f} kN)"),
                    cp_lbl, True,
                ))
        b.add_mathcad_block(steps)


# ==============================================================================
# ۶. نقطه ورود اصلی تولید دفترچه محاسبات Word
# ==============================================================================

def _add_beam_bracing_chapter(
    b: _CalcDocBuilder,
    bracing_results: List[Any],
    max_detailed: int = 5,
) -> None:
    need_list = [r for r in bracing_results if getattr(r, "bracing_needed", False)]
    b.doc.add_page_break()
    b.add_h("۶. طراحی مهار جانبی و پیچشی تیرهای فولادی (Beam Bracing / Fly-Brace)", level=1, size=14.5)
    b.add_p(
        f"مطابق بندهای ۱۰-۳-۲-۸-۱ (IMF) و ۱۰-۳-۲-۸-۲ (SMF) مبحث دهم و پیوست ۶ آیین‌نامه AISC 360، "
        f"تعداد {len(bracing_results)} تیر قاب خمشی کنترل شد که از این میان {len(need_list)} تیر دارای دهانه بیشتر از "
        f"حداکثر فاصله مجاز (Lb,max) بوده و در مجموع نیازمند {sum(r.n_braces for r in need_list)} نقطه مهار جانبی/پیچشی هستند.",
        bold=True,
    )

    b.add_step_banner("روابط مبنای آیین‌نامه‌ای مهار پیچشی نقطه‌ای (Fly-Brace به دال بتنی)", "مبحث ۱۰ / AISC 360 App.6")
    b.add_mathcad_block([
        (
            "حداکثر فاصله مجاز مهار جانبی لرزه‌ای (Lb,max)",
            _mv("L", "b,max") + _mr(" = ") + _mv("k", "b") + _mv("r", "y") + _mfrac(_mv("E"), _mv("R", "y") + _mv("F", "y"))
            + _mr("    (IMF: k_b = 0.19  |  SMF: k_b = 0.095)"),
            "بند ۱۰-۳-۲-۸", None,
        ),
        (
            "لنگر مهاربندی و سختی ایده‌آل سیستم (βT)",
            _mv("M", "br") + _mr(" = 0.02") + _mv("M", "r") + _mr("   |   ")
            + _mv("β", "T") + _mr(" = ") + _mfrac(_mr("1"), _mr("φ")) + _mfrac(_mr("2.4") + _mv("L") + _mv("M", "r", "2"), _mv("n") + _mv("E") + _mv("I", "y,eff") + _mv("C", "b", "2")),
            "φ = 0.75", None,
        ),
        (
            "سختی اعوجاجی جان با سخت‌کننده و سختی مورد نیاز مهاربند",
            _mv("β", "sec") + _mr(" = ") + _mfrac(_mr("3.3") + _mv("E"), _mv("h", "0"))
            + _mparen(_mfrac(_mr("1.5") + _mv("h", "0") + _mv("t", "w", "3"), _mr("12")) + _mr(" + ") + _mfrac(_mv("t", "st") + _mv("b", "s", "3"), _mr("12")))
            + _mr("   ⇒   ") + _mv("β", "br") + _mr(" = ") + _mfrac(_mv("β", "T"), _mr("1 - ") + _mfrac(_mv("β", "T"), _mv("β", "sec"))),
            "AISC 360 App.6", None,
        ),
        (
            "نیروی محوری عضو مایل (Fly-Brace) و سختی تأمین‌شده",
            _mv("P", "u") + _mr(" = ") + _mfrac(_mv("M", "br"), _mv("h", "0") + _mr("·cosθ")) + _mr("   |   ")
            + _mv("β", "br,prov") + _mr(" = ") + _mfrac(_mv("E") + _mv("A", "g") + _mv("h", "0", "2") + _mr("cos²θ"), _mv("L", "brace")),
            "کنترل مقاومت + سختی", None,
        ),
    ])

    if not need_list:
        b.add_p("تمامی تیرهای مدل دارای طول آزاد کمتر از حد مجاز Lb,max هستند و نیازی به مهار میانی ندارند.", bold=True)
        return

    b.add_h("۶-۱. جدول خلاصه طراحی مهار جانبی تیرهای نیازمند مهار", level=2, size=12)
    rows = [
        [
            r.story, r.beam_label, r.beam_section, f"{r.span_L_m:.2f} / {r.lb_max_m:.2f}",
            f"{r.n_braces} ({', '.join(str(p) for p in r.brace_positions_m[:3])})", r.selected_profile,
            f"2×{r.stiffener_width_each_mm:.0f}×{r.stiffener_thickness_mm:.0f}" if r.stiffener_needed else "-",
            f"PL{r.embed_plate_l_mm:.0f}×{r.embed_plate_t_mm:.0f} ({r.stud_count}×Ø{r.stud_diam_mm:.0f})",
            "قبول (OK)" if r.is_ok else "رد (NG)",
        ]
        for r in need_list[:35]
    ]
    b.make_table(
        ["طبقه", "تیر", "مقطع", "L / Lb,max (m)", "n (محل نصب m)", "نبشی مایل", "سخت‌کننده جان", "صفحه مدفون / گل‌میخ", "وضعیت"],
        rows, status_col=8,
    )

    detailed = []
    seen = set()
    for r in need_list:
        sig = (r.beam_section, r.ductility, r.n_braces, r.selected_profile)
        if sig not in seen:
            seen.add(sig)
            detailed.append(r)
        if len(detailed) >= max_detailed:
            break

    b.add_h(f"۶-۲. حل تشریحی گام‌به‌گام برای {len(detailed)} تیپ شاخص مهار جانبی تیر", level=2, size=12)
    for r in detailed:
        b.add_step_banner(
            f"تیر {r.beam_label} ({r.beam_section} — {r.ductility}) | طبقه {r.story} | L = {r.span_L_m} m",
            f"نبشی {r.selected_profile} | n={r.n_braces} | Max D/C = {r.max_dcr:.3f}",
        )
        steps = [
            (
                "کنترل طول مهارنشده و تعیین تعداد مهار (n)",
                _mv("L", "b,max") + _mr(f" = {r.lb_max_m:.2f} m < L = {r.span_L_m:.2f} m  ⇒  n = {r.n_braces}  ⇒  ")
                + _mv("L", "b,act") + _mr(f" = {r.actual_lb_m:.2f} m ≤ {r.lb_max_m:.2f} m"),
                "بند ۱۰-۳-۲-۸", r.actual_lb_m <= r.lb_max_m + 1e-3,
            ),
            (
                "لنگر و نیروی مهاربندی بال فشاری",
                _mv("M", "r") + _mr(f" = {r.mr_kNm:.1f} kN·m  ⇒  ") + _mv("M", "br") + _mr(f" = {r.mbr_kNm:.2f} kN·m  ⇒  ")
                + _mv("P", "u") + _mr(" = ") + _mfrac(_mr(f"{r.mbr_kNm:.2f}"), _mr(f"{r.h0_mm/1000:.3f}×cos{r.brace_angle_deg:.0f}°"))
                + _mr(f" = {r.pu_axial_kN:.2f} kN"),
                f"Fh = {r.pbr_horiz_kN:.2f} kN", None,
            ),
            (
                "سختی سیستم (βT)، جان با سخت‌کننده (βsec) و سختی مهاربند (βbr)",
                _mv("β", "T") + _mr(f" = {r.beta_t_kNm_rad:.1f} ,  ") + _mv("β", "sec")
                + _mr(f" = {r.beta_sec_unstiff_kNm_rad:.1f} → {r.beta_sec_final_kNm_rad:.1f}  ⇒  ")
                + _mv("β", "br,req") + _mr(f" = {r.beta_br_req_kNm_rad:.1f} ≤ {r.beta_br_prov_kNm_rad:.1f} kN·m/rad"),
                f"سخت‌کننده: 2×{r.stiffener_width_each_mm:.0f}×{r.stiffener_thickness_mm:.0f}" if r.stiffener_needed else "بدون سخت‌کننده",
                r.beta_br_prov_kNm_rad >= r.beta_br_req_kNm_rad,
            ),
            (
                "کنترل عضو مهاربند، جوش و گل‌میخ‌های صفحه مدفون",
                _mr(f"{r.selected_profile} (L={r.brace_length_mm:.0f}mm, KL/r={r.slenderness_klr:.1f}, φPc={r.phi_pn_comp_kN:.1f}kN)  |  "
                    f"Weld aw={r.weld_aw_mm:.0f}/L={r.weld_length_sel_mm:.0f}mm  |  {r.stud_count}×Ø{r.stud_diam_mm:.0f} (Inter={r.stud_interaction_dcr:.3f})"),
                "قبول (OK)" if r.is_ok else "رد (NG)", r.is_ok,
            ),
        ]
        b.add_mathcad_block(steps)


def export_calculation_book_docx(
    filepath: str | Path,
    project_name: str,
    typ_summary: Optional[TypificationSummary] = None,
    snap: Optional[StructuralModelSnapshot] = None,
    pz_results: Optional[List[JointPanelZoneResult]] = None,
    scwb_results: Optional[List[JointSCWBResult]] = None,
    bom_report: Optional[ProjectBOMReport] = None,
    beam_bracing_results: Optional[List[Any]] = None,
    embed_schematics: bool = True,
    params: Optional[DesignParameters] = None,
    stair_package: Any = None,
    simple_summary: Any = None,
    simple_bolted_summary: Any = None,
    continuous_summary: Any = None,
    composite_floor_report: Any = None,
    base_plate_summary: Any = None,
    column_splice_summary: Any = None,
    bracing_summary: Any = None,
    max_detailed_scwb: int = 6,
    max_detailed_pz: int = 6,
) -> Path:
    """تولید دفترچه محاسبات تشریحی کامل پروژه (به سبک MathCAD با معادلات بومی OMML) در قالب فایل Word."""
    log = get_logger("WordExporter")
    out_path = Path(filepath)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    des_params = params or DesignParameters()

    with debug_step(f"تولید دفترچه محاسبات تشریحی Word (MathCAD): {out_path.name}", "WordExporter"):
        doc = Document()
        b = _CalcDocBuilder(doc)

        # صفحه جلد و شناسنامه دفترچه محاسبات
        b.add_h("دفترچه محاسبات تشریحی طراحی اتصالات و کنترل‌های لرزه‌ای اسکلت فولادی", level=0, size=17.5)
        b.add_p(f"نام پروژه: {project_name}", bold=True, size=13, color=b.NAVY)
        b.add_p(f"تاریخ تولید: {datetime.now().strftime('%Y-%m-%d  %H:%M')}  |  نرم‌افزار: SteelConnPro v2.0", size=10.5)
        b.add_p("مراجع آیین‌نامه‌ای: مبحث دهم مقررات ملی ساختمان (طرح و اجرای ساختمان‌های فولادی)، مبحث ششم، استاندارد ۲۸۰۰ و AISC 358.")

        sum_rows = [
            ["فولاد ورق‌های اتصال (پیش‌فرض)", f"{des_params.plate_material_name} (Fy={des_params.plate_fy_mpa:.0f}, Fu={des_params.plate_fu_mpa:.0f} MPa)"],
            ["سقف ضخامت ورق کارگاه / ارتقا به ST52", f"{des_params.max_plate_thickness_mm:.0f} mm  |  {'فعال' if des_params.auto_upgrade_plate_to_st52 else 'غیرفعال'}"],
            ["گرید پیچ / الکترود جوش", f"{des_params.bolt_grade}  /  {des_params.weld_electrode}"],
        ]
        if typ_summary:
            sum_rows.append([
                "تیپ‌بندی اتصالات تیر به ستون",
                f"{typ_summary.total_beams_designed} تیر گیردار → {typ_summary.total_types_created} تیپ نهایی (کاهش {typ_summary.reduction_ratio_pct:.1f}%)",
            ])
        if scwb_results:
            n_ok_s = sum(1 for s in scwb_results if s.overall_ok)
            sum_rows.append(["کنترل ستون قوی – تیر ضعیف (SCWB)", f"{len(scwb_results)} گره ({n_ok_s} قبول / {len(scwb_results) - n_ok_s} رد)"])
        if pz_results:
            n_dp_p = sum(1 for j in pz_results if j.max_t_doubler_x_mm > 0 or j.max_t_doubler_y_mm > 0)
            n_cp_p = sum(1 for j in pz_results if j.max_t_continuity_mm > 0)
            sum_rows.append(["چشمه اتصال ستون‌ها (Panel Zone)", f"{len(pz_results)} گره (تقویت برشی: {n_dp_p} | ورق پیوستگی: {n_cp_p})"])
        b.make_table(["عنوان پارامتر", "مقدار / خلاصه وضعیت"], sum_rows)

        # فصل ۱ و ۲: اتصالات تیر به ستون
        if typ_summary and typ_summary.types:
            b.add_h("۱. فهرست خلاصه تیپ‌های طراحی‌شده اتصالات تیر به ستون", level=1, size=14.5)
            idx_rows = [
                [
                    grp.type_id, grp.conn_type, grp.ductility, grp.beam_section,
                    str(grp.member_count), f"{grp.design_result.sh_m*1000:.0f} mm", f"{grp.design_result.max_dcr:.3f}",
                    "قبول (OK)" if grp.design_result.all_checks_ok else "نیاز به بررسی (NG)",
                ]
                for grp in typ_summary.types if grp.design_result is not None
            ]
            b.make_table(
                ["شناسه تیپ", "نوع اتصال", "شکل‌پذیری", "مقطع تیر", "تعداد عضو", "sh", "Max DCR", "وضعیت"],
                idx_rows, status_col=7,
            )

            b.add_h("۲. محاسبات تشریحی گام‌به‌گام اتصالات تیر به ستون (به سبک MathCAD)", level=1, size=14.5)

            draw_fn = save_fn = None
            if embed_schematics:
                try:
                    from ui.preview_canvas import draw_connection_schematic, save_figure_png
                    draw_fn, save_fn = draw_connection_schematic, save_figure_png
                except Exception as exc:
                    log.warning(f"رسم شماتیک ۲بعدی در Word غیرفعال شد: {exc}")

            with tempfile.TemporaryDirectory() as tmpdir:
                for grp in typ_summary.types:
                    r = grp.design_result
                    if r is None:
                        continue
                    doc.add_page_break()
                    b.add_h(f"تیپ {grp.type_id} — اتصال {grp.conn_type} ({grp.ductility}) | مقطع {grp.beam_section}", level=2, size=13)
                    b.add_p(
                        f"تعداد اعضا: {grp.member_count} تیر | عضو حاکم: {grp.governing_beam_tag} | "
                        f"حداقل طول خالص: {grp.min_length_real_m:.2f} m | بار پوش ثقلی qu: {grp.envelope_qu_used_kN_m:.2f} kN/m"
                    )
                    tags_preview = "، ".join(grp.member_tags[:16]) + (" ..." if len(grp.member_tags) > 16 else "")
                    b.add_p(f"اعضای مشمول: {tags_preview}", size=9.5, color=b.SLATE)

                    if draw_fn and save_fn:
                        b_sec = snap.sections.get(grp.beam_section) if snap else None
                        fig = draw_fn(r, beam_sec=b_sec)
                        img_path = save_fn(fig, Path(tmpdir) / f"{grp.type_id}.png", dpi=150)
                        p_img = doc.add_paragraph()
                        p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
                        p_img.add_run().add_picture(str(img_path), width=Inches(5.5))

                    _build_connection_mathcad_sections(b, grp, r, snap, des_params)

                    b.add_step_banner("گام ۴: جدول جمع‌بندی کنترل‌های آیین‌نامه‌ای این تیپ", f"Max D/C = {r.max_dcr:.3f}")
                    chk_rows = [
                        [c.name, c.clause, f"{c.demand:.2f}", f"{c.capacity:.2f}", c.unit, f"{c.dcr:.3f}", "OK" if c.is_ok else "NG"]
                        for c in r.checks
                    ]
                    b.make_table(["عنوان کنترل", "بند", "نیاز", "ظرفیت", "واحد", "D/C", "وضعیت"], chk_rows, status_col=6)

                    if r.warnings:
                        b.add_p("نکات اجرایی و هشدارها:", bold=True, color=b.WARN_COL)
                        for w in r.warnings:
                            b.add_p(f"• {w}", size=9.6, color=b.WARN_COL)

        # فصل ۳: کنترل تشریحی ستون قوی – تیر ضعیف (SCWB)
        if scwb_results:
            _add_scwb_chapter(b, scwb_results, snap, des_params, max_detailed=max_detailed_scwb)

        # فصل ۴: طراحی تشریحی چشمه اتصال، ورق مضاعف و ورق پیوستگی (Panel Zone)
        if pz_results:
            _add_panel_zone_chapter(b, pz_results, snap, des_params, max_detailed=max_detailed_pz)

        # فصل ۵: لیستوفر اجرایی (BOM) و چیدمان شیت ورق
        if bom_report:
            doc.add_page_break()
            b.add_h("۵. لیستوفر اجرایی (BOM)، چیدمان ۲بعدی شیت ورق و پیچ‌ها", level=1, size=14.5)
            b.add_p(
                f"شیت کارگاهی {bom_report.sheet_length_mm:.0f}×{bom_report.sheet_width_mm:.0f} mm: "
                f"{bom_report.total_sheets:,d} شیت | وزن خالص {bom_report.total_net_plate_kg:,.0f} kg | "
                f"وزن خرید {bom_report.total_gross_plate_kg:,.0f} kg | پرت کل {bom_report.overall_waste_pct:.1f}%",
                bold=True,
            )
            b_rows = [
                [
                    f"{n.thickness_mm:.0f} mm", str(n.total_pieces), str(n.sheets_required),
                    f"{n.net_weight_kg:,.0f}", f"{n.gross_weight_kg:,.0f}", f"{n.waste_pct:.1f}%",
                ]
                for n in bom_report.nesting_by_thickness
            ]
            b.make_table(["ضخامت ورق", "تعداد قطعه", "تعداد شیت", "وزن خالص (kg)", "وزن خرید (kg)", "پرت"], b_rows)

            if bom_report.bolts_summary:
                b.add_h("۵-۱. خلاصه پیچ‌های مصرفی پروژه", level=2, size=12)
                bolt_rows = [[str(k), f"{v:,d}"] for k, v in bom_report.bolts_summary.items()]
                b.make_table(["مشخصات پیچ", "تعداد کل (عدد)"], bolt_rows)

            if bom_report.consolidation_suggestions:
                b.add_p("پیشنهادهای اقتصادی تجمیع ضخامت ورق برای کاهش پرت:", bold=True)
                for s in bom_report.consolidation_suggestions:
                    b.add_p(f"• {s.note}")

        if beam_bracing_results:
            _add_beam_bracing_chapter(b, beam_bracing_results)

        # فصل ۷: طراحی تشریحی راهپله فولادی و اتصالات اجرایی (در صورت اجرا در منوی ۹)
        if stair_package is not None:
            from reports.staircase_word import add_staircase_chapter
            add_staircase_chapter(b, stair_package, chapter_num=7, start_on_new_page=True)

        # فصل ۸: طراحی تشریحی و تیپ‌بندی اتصالات ساده (مفصلی) جوشی (در صورت اجرا در منوی ۳)
        if simple_summary is not None and getattr(simple_summary, 'types', None):
            from reports.simple_word import add_simple_connections_chapter
            add_simple_connections_chapter(
                b, simple_summary, chapter_num=8,
                max_detailed_types=18, embed_schematics=embed_schematics, start_on_new_page=True,
            )

        # فصل ۹: طراحی تشریحی و تیپ‌بندی اتصالات ساده (مفصلی) پیچی (در صورت اجرا در منوی ۳)
        if simple_bolted_summary is not None and getattr(simple_bolted_summary, 'types', None):
            from reports.simple_bolted_word import add_simple_bolted_chapter
            add_simple_bolted_chapter(
                b, simple_bolted_summary, chapter_num=9,
                max_detailed_types=18, embed_schematics=embed_schematics, start_on_new_page=True,
            )

        # فصل ۱۰: طراحی تشریحی و تیپ‌بندی اتصالات پیوسته تیر روی تیر (Alt 1 & Alt 2)
        if continuous_summary is not None and getattr(continuous_summary, 'types', None):
            from reports.continuous_word import add_continuous_beam_chapter
            add_continuous_beam_chapter(
                b, continuous_summary, chapter_num=10,
                max_detailed_types=25, embed_schematics=embed_schematics, start_on_new_page=True,
            )

        # فصل ۱۱: طراحی و کنترل اعضای مختلط سقف و ستون‌های CFT (بخش ۱۰-۲-۸-۱۰)
        if composite_floor_report is not None:
            from reports.composite_word import add_composite_floor_chapter
            add_composite_floor_chapter(
                b, composite_floor_report, chapter_num=11,
                embed_schematics=embed_schematics, start_on_new_page=True,
            )

        # فصل ۱۲: تحلیل و طراحی کف‌ستون‌های سازه (Base Plate — بند ۱۰-۳-۲-۱۴ و AISC DG1)
        if base_plate_summary is not None:
            from reports.base_plate_word import add_base_plate_chapter
            add_base_plate_chapter(
                b, base_plate_summary, chapter_num=12,
                embed_schematics=embed_schematics, start_on_new_page=True,
            )

        # فصل ۱۳: تحلیل و طراحی وصله ستون‌ها (Column Splices — بند ۱۰-۳-۲-۱۲ و اصغری)
        if column_splice_summary is not None:
            from reports.column_splice_word import add_column_splice_chapter
            add_column_splice_chapter(
                b, column_splice_summary, chapter_num=13,
                embed_schematics=embed_schematics, start_on_new_page=True,
            )

        # فصل ۱۴: تحلیل و طراحی لرزه‌ای مهاربندها (SCBF / OCBF / EBF — فصل ۱۰-۳-۴ و اصغری)
        if bracing_summary is not None:
            from reports.bracing_word import add_bracing_chapter
            add_bracing_chapter(
                b, bracing_summary, chapter_num=14,
                embed_schematics=embed_schematics, start_on_new_page=True,
            )

        doc.save(out_path)
        log.info(f"✔ دفترچه محاسبات تشریحی Word ذخیره شد: {out_path}")
    return out_path