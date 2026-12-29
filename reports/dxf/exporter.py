# -*- coding: utf-8 -*-
"""
reports/dxf/exporter.py
مدیر یکپارچه تولید پکیج کامل نقشه‌های اجرایی AutoCAD (DXF) از هسته SteelConnPro:
  1) 01_Sections_Beams_Columns.dxf        (واحد mm — مقاطع تیر، ستون، تیپ‌بندی ارتفاعی و جزئیات وصله)
  2) 02_Column_And_Framing_Plans_cm.dxf   (واحد cm — پلان ستون‌گذاری + پلان تیرریزی همه طبقات با کد تیپ)
  3) 03_Connections_And_PanelZone.dxf     (واحد mm — دیتیل ایزومتریک ۳بعدی + ۲بعدی + Schedule + چشمه اتصال)
  4) 04_CNC_CutMaps_1to1.dxf              (واحد mm — نقشه برش کارگاهی ۱:۱ شیت‌های ورق آماده CNC)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from core.logger import debug_step, get_logger
from core.models import StructuralModelSnapshot
from design.panel_zone import JointPanelZoneResult
from grouping.nesting_optimizer import ProjectBOMReport
from grouping.typifier import TypificationSummary
from reports.dxf.cad_standards import A1SheetManager, create_standard_dxf_doc
from reports.dxf.sheet_beam_bracing import build_beam_bracing_detail_sheet
from reports.dxf.sheet_staircase import build_staircase_dxf_sheets
from reports.dxf.sheet_simple_connections import build_simple_connection_detail_sheets
from reports.dxf.sheet_simple_bolted import build_simple_bolted_detail_sheets
from reports.dxf.sheet_continuous_beams import build_continuous_beam_detail_sheets
from reports.dxf.sheet_connections import (
    build_connection_detail_sheets,
    build_panel_zone_detail_sheet,
)
from reports.dxf.sheet_cutmaps import build_cnc_cutmaps_layout
from reports.dxf.sheet_framing import (
    build_column_layout_plan_sheet,
    build_framing_plan_sheets,
)
from reports.dxf.sheet_sections import (
    build_beam_sections_sheets,
    build_column_sections_and_schedule_sheets,
)


@dataclass
class DXFPackageOptions:
    include_sections: bool = True
    include_plans: bool = True
    include_connections: bool = True
    include_simple_connections: bool = True
    include_simple_bolted: bool = True
    include_continuous_beams: bool = True
    include_panel_zone: bool = True
    include_beam_bracing: bool = True
    include_staircase: bool = True
    include_composite_floor: bool = True
    include_base_plates: bool = True
    include_column_splices: bool = True
    include_bracing: bool = True
    include_cnc: bool = True
    group_typical_stories: bool = True
    max_framing_sheets: int = 0          # 0 = ترسیم تمام طبقات غیرتکراری
    max_typical_col_elevs: int = 16
    max_cnc_sheets_per_thick: int = 10
    consultant_name: str = "SteelConnPro Engineering"


@dataclass
class DXFExportResult:
    output_dir: str
    files: List[Dict[str, Any]] = field(default_factory=list)
    total_sheets: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "output_dir": self.output_dir,
            "files": self.files,
            "total_sheets": self.total_sheets,
        }


def export_dxf_package(
    output_dir: str | Path,
    project_name: str,
    snap: StructuralModelSnapshot,
    typ_summary: Optional[TypificationSummary] = None,
    simple_summary: Optional[Any] = None,
    simple_bolted_summary: Optional[Any] = None,
    continuous_summary: Optional[Any] = None,
    pz_results: Optional[List[JointPanelZoneResult]] = None,
    beam_bracing_results: Optional[List[Any]] = None,
    stair_package: Optional[Any] = None,
    composite_floor_report: Optional[Any] = None,
    base_plate_summary: Optional[Any] = None,
    column_splice_summary: Optional[Any] = None,
    bracing_summary: Optional[Any] = None,
    bom_report: Optional[ProjectBOMReport] = None,
    options: Optional[DXFPackageOptions] = None,
) -> DXFExportResult:
    """تولید پکیج کامل و لایه‌بندی‌شده نقشه‌های اتوکد (.dxf) داخل پوشه انتخابی کاربر."""
    log = get_logger("DXFExporter")
    opts = options or DXFPackageOptions()
    out_path = Path(output_dir)
    out_path.mkdir(parents=True, exist_ok=True)
    res = DXFExportResult(output_dir=str(out_path.resolve()))

    with debug_step(f"تولید پکیج کامل نقشه‌های اتوکد (DXF) در {out_path.name}", "DXFExporter"):
        # ۱) شیت مقاطع تیرها + مقاطع ستون‌ها + تیپ‌های ارتفاعی + جزئیات وصله (mm)
        if opts.include_sections:
            doc_sec = create_standard_dxf_doc(units_mm=True)
            mgr_sec = A1SheetManager(doc_sec, scale=10.0, project_name=project_name, consultant_name=opts.consultant_name)
            n1 = build_beam_sections_sheets(mgr_sec, snap, sheet_code_prefix="S-01")
            n2 = build_column_sections_and_schedule_sheets(
                mgr_sec, snap, sheet_code_prefix="S-02", max_typical_elevations=opts.max_typical_col_elevs
            )
            if (n1 + n2) > 0:
                fp = out_path / "01_Sections_Beams_Columns.dxf"
                doc_sec.saveas(fp)
                res.files.append({"name": fp.name, "path": str(fp), "sheets": n1 + n2, "desc": "مقاطع تیرها، ستون‌ها، تیپ‌بندی و وصله ستون (mm)"})
                res.total_sheets += (n1 + n2)
                log.info(f"✔ {fp.name} ({n1 + n2} شیت)")

        # ۲) پلان ستون‌گذاری + پلان تیرریزی تمام طبقات (cm)
        if opts.include_plans:
            doc_pl = create_standard_dxf_doc(units_mm=False)
            n_cp, next_x = build_column_layout_plan_sheet(
                doc_pl, snap, project_name=project_name, consultant_name=opts.consultant_name,
                origin_x=0.0, sheet_code="S-03",
            )
            n_fp, _ = build_framing_plan_sheets(
                doc_pl, snap, typ_summary=typ_summary, simple_summary=simple_summary, simple_bolted_summary=simple_bolted_summary, project_name=project_name, consultant_name=opts.consultant_name,
                origin_x=next_x, group_typical_stories=opts.group_typical_stories,
                max_sheets=opts.max_framing_sheets, sheet_code_prefix="S-04",
            )
            if (n_cp + n_fp) > 0:
                fp = out_path / "02_Column_And_Framing_Plans_cm.dxf"
                doc_pl.saveas(fp)
                res.files.append({"name": fp.name, "path": str(fp), "sheets": n_cp + n_fp, "desc": f"پلان ستون‌گذاری + {n_fp} پلان تیرریزی طبقات (cm)"})
                res.total_sheets += (n_cp + n_fp)
                log.info(f"✔ {fp.name} ({n_cp + n_fp} شیت)")

        # ۳) دیتیل اتصالات گیردار (ایزومتریک + ۲بعدی + Schedule) + چشمه اتصال (mm)
        has_simp = bool(opts.include_simple_connections and simple_summary and getattr(simple_summary, 'types', None))
        has_bolt = bool(opts.include_simple_bolted and simple_bolted_summary and getattr(simple_bolted_summary, 'types', None))
        has_cont = bool(opts.include_continuous_beams and continuous_summary and getattr(continuous_summary, 'types', None))
        if (opts.include_connections and typ_summary and typ_summary.types) or has_simp or has_bolt or has_cont or (opts.include_panel_zone and pz_results) or opts.include_beam_bracing:
            doc_cn = create_standard_dxf_doc(units_mm=True)
            mgr_cn = A1SheetManager(doc_cn, scale=10.0, project_name=project_name, consultant_name=opts.consultant_name)
            n_conn = build_connection_detail_sheets(mgr_cn, typ_summary, snap=snap, sheet_code_prefix="S-05") if (opts.include_connections and typ_summary and typ_summary.types) else 0
            n_simp = build_simple_connection_detail_sheets(mgr_cn, simple_summary, sheet_code_prefix="S-05S") if has_simp else 0
            n_bolt = build_simple_bolted_detail_sheets(mgr_cn, simple_bolted_summary, sheet_code_prefix="S-05B") if has_bolt else 0
            n_cont = build_continuous_beam_detail_sheets(mgr_cn, continuous_summary, sheet_code_prefix="S-05C") if has_cont else 0
            n_pz = build_panel_zone_detail_sheet(mgr_cn, pz_results, sheet_code="S-06") if (opts.include_panel_zone and pz_results) else 0
            n_fb = build_beam_bracing_detail_sheet(mgr_cn, snap, bracing_results=beam_bracing_results, sheet_code="S-07") if opts.include_beam_bracing else 0
            tot_cn = n_conn + n_simp + n_bolt + n_cont + n_pz + n_fb
            if tot_cn > 0:
                fp = out_path / "03_Connections_And_PanelZone.dxf"
                doc_cn.saveas(fp)
                res.files.append({"name": fp.name, "path": str(fp), "sheets": tot_cn, "desc": "دیتیل اتصالات (صلب S-05 + مفصلی جوشی S-05S + مفصلی پیچی S-05B + پیوسته تیر S-05C) + چشمه اتصال + مهار جانبی (mm)"})
                res.total_sheets += tot_cn
                log.info(f"✔ {fp.name} ({tot_cn} شیت)")

        # ۴) نقشه برش کارگاهی CNC 1:1 (mm)
        if opts.include_cnc and bom_report and bom_report.total_sheets > 0:
            doc_cnc = create_standard_dxf_doc(units_mm=True)
            n_cnc = build_cnc_cutmaps_layout(doc_cnc, bom_report, max_sheets_per_thickness=opts.max_cnc_sheets_per_thick)
            if n_cnc > 0:
                fp = out_path / "04_CNC_CutMaps_1to1.dxf"
                doc_cnc.saveas(fp)
                res.files.append({"name": fp.name, "path": str(fp), "sheets": n_cnc, "desc": "نقشه برش کارگاهی CNC مقیاس ۱:۱ (mm)"})
                res.total_sheets += n_cnc
                log.info(f"✔ {fp.name} ({n_cnc} شیت)")

        # ۵) شیت‌های اجرایی راهپله فولادی و اتصالات (S-08A & S-08B — واحد mm)
        if opts.include_staircase and stair_package is not None:
            doc_st = create_standard_dxf_doc(units_mm=True)
            mgr_st = A1SheetManager(doc_st, scale=10.0, project_name=project_name, consultant_name=opts.consultant_name)
            n_st = build_staircase_dxf_sheets(mgr_st, stair_package, sheet_code_prefix="S-08", snap=snap)
            if n_st > 0:
                fp = out_path / "05_Staircase_Details_S08.dxf"
                doc_st.saveas(fp)
                res.files.append({"name": fp.name, "path": str(fp), "sheets": n_st, "desc": "پلان تیرریزی، برش طولی، دیتیل لایه‌ها و ۶ تیپ اتصال راهپله (S-08A/B)"})
                res.total_sheets += n_st
                log.info(f"✔ {fp.name} ({n_st} شیت)")

        # ۶) شیت اجرایی اعضای مختلط سقف، برشگیرها و ستون‌های CFT (S-09 — واحد mm)
        if opts.include_composite_floor and composite_floor_report is not None:
            from reports.dxf.sheet_composite_floor import build_composite_floor_dxf_sheets
            doc_cf = create_standard_dxf_doc(units_mm=True)
            mgr_cf = A1SheetManager(doc_cf, scale=10.0, project_name=project_name, consultant_name=opts.consultant_name)
            n_cf = build_composite_floor_dxf_sheets(mgr_cf, composite_floor_report, sheet_code_prefix="S-09")
            if n_cf > 0:
                fp = out_path / "06_Composite_Floor_S09.dxf"
                doc_cf.saveas(fp)
                res.files.append({"name": fp.name, "path": str(fp), "sheets": n_cf, "desc": "جزئیات سقف مختلط، برشگیر گل‌میخ/ناودانی و ستون‌های CFT (S-09)"})
                res.total_sheets += n_cf
                log.info(f"✔ {fp.name} ({n_cf} شیت)")

        # ۷) شیت اجرایی کف‌ستون‌ها (S-10 — واحد mm)
        if opts.include_base_plates and base_plate_summary is not None:
            from reports.dxf.sheet_base_plates import build_base_plate_dxf_sheets
            doc_bp = create_standard_dxf_doc(units_mm=True)
            mgr_bp = A1SheetManager(doc_bp, scale=10.0, project_name=project_name, consultant_name=opts.consultant_name)
            n_bp = build_base_plate_dxf_sheets(mgr_bp, base_plate_summary, sheet_code_prefix="S-10", snap=snap)
            if n_bp > 0:
                fp = out_path / "07_Base_Plates_S10.dxf"
                doc_bp.saveas(fp)
                res.files.append({"name": fp.name, "path": str(fp), "sheets": n_bp, "desc": "جزئیات اجرایی کف‌ستون‌ها، میل‌مهارها، لچکی‌ها و کلید برشی (S-10)"})
                res.total_sheets += n_bp
                log.info(f"✔ {fp.name} ({n_bp} شیت)")

        # ۸) شیت اجرایی وصله ستون‌ها (S-11 — واحد mm)
        if opts.include_column_splices and column_splice_summary is not None:
            from reports.dxf.sheet_column_splices import build_column_splice_dxf_sheets
            doc_cs = create_standard_dxf_doc(units_mm=True)
            mgr_cs = A1SheetManager(doc_cs, scale=10.0, project_name=project_name, consultant_name=opts.consultant_name)
            n_cs = build_column_splice_dxf_sheets(mgr_cs, column_splice_summary, sheet_code_prefix="S-11")
            if n_cs > 0:
                fp = out_path / "08_Column_Splices_S11.dxf"
                doc_cs.saveas(fp)
                res.files.append({"name": fp.name, "path": str(fp), "sheets": n_cs, "desc": "جزئیات اجرایی وصله ستون‌ها (CJP / پوششی جوشی و پیچی / کله‌قندی ۱:۶ — S-11)"})
                res.total_sheets += n_cs
                log.info(f"✔ {fp.name} ({n_cs} شیت)")

        # ۹) شیت اجرایی اتصالات لرزه‌ای مهاربندها (S-12 — واحد mm)
        if opts.include_bracing and bracing_summary is not None:
            from reports.dxf.sheet_bracing import build_bracing_dxf_sheets
            doc_br = create_standard_dxf_doc(units_mm=True)
            mgr_br = A1SheetManager(doc_br, scale=10.0, project_name=project_name, consultant_name=opts.consultant_name)
            n_br = build_bracing_dxf_sheets(mgr_br, bracing_summary, sheet_code_prefix="S-12")
            if n_br > 0:
                fp = out_path / "09_Bracing_Details_S12.dxf"
                doc_br.saveas(fp)
                res.files.append({"name": fp.name, "path": str(fp), "sheets": n_br, "desc": "جزئیات اجرایی اتصالات لرزه‌ای مهاربندها، ورق گاست، خط 2t و جدول تیپ‌ها (S-12)"})
                res.total_sheets += n_br
                log.info(f"✔ {fp.name} ({n_br} شیت)")

    return res