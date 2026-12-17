# -*- coding: utf-8 -*-
"""
test_phase4a.py
تست کامل فاز ۴A: تولید Excel جامع چندشیتی + Word دفترچه محاسبات با شماتیک ۲بعدی + نقشه برش شیت PNG
"""

from pathlib import Path

from config.project_config import DesignParameters, ProjectConfig
from core.injector import SectionSpec
from core.logger import setup_logging
from core.models import StructuralModelSnapshot
from design.beam_stiffeners import analyze_beam_stiffeners_all
from design.panel_zone import design_panel_zone_all_joints
from design.scwb import check_scwb_all_joints
from grouping.nesting_optimizer import NestingOptimizer
from grouping.typifier import ConnectionTypifier
from reports.excel_exporter import export_full_excel_report
from reports.word_exporter import export_calculation_book_docx
from ui.preview_canvas import (
    draw_section_preview,
    draw_sheet_nesting_layout,
    save_figure_png,
)


def main() -> None:
    setup_logging()
    snap = StructuralModelSnapshot.load_json(Path("Report") / "snapshot_phase1_test.json")

    params = DesignParameters(
        conn_type_x="RBS",
        ductility_x="SMF",
        conn_type_y="TREE_SPLICE",
        ductility_y="IMF",
        allowed_bolts=["M20", "M22", "M24", "M27", "M30"],
        available_plate_thicknesses_mm=[8, 10, 12, 15, 20, 25, 30, 35, 40, 45, 50],
        sheet_length_mm=6000.0,
        sheet_width_mm=1500.0,
    )
    cfg = ProjectConfig(project_name="ZAGROS_Sample_200", design=params)

    sample_beams = [
        b.name for b in snap.beams.values()
        if b.pin_status == "Fixed" and b.direction in ("X", "Y") and b.section and b.section.is_valid_geometry
    ][:200]

    typ_summary = ConnectionTypifier(cfg).run(snap, beam_filter=sample_beams)
    pz_res = design_panel_zone_all_joints(snap, params, typ_summary.beam_results)[:150]
    scwb_res = check_scwb_all_joints(snap, params, typ_summary.beam_results)[:150]
    stiff_res = analyze_beam_stiffeners_all(snap, params, typ_summary.beam_results, beam_filter=sample_beams)
    bom_rep = NestingOptimizer(params).run(typ_summary=typ_summary, pz_results=pz_res, snap=snap)

    out_dir = Path("Report") / "Phase4A_Output"
    out_dir.mkdir(parents=True, exist_ok=True)

    # ۱) اکسل جامع ۷شیتی
    xlsx_path = export_full_excel_report(
        out_dir / "SteelConnPro_FullReport.xlsx",
        project_name=cfg.project_name,
        typ_summary=typ_summary,
        pz_results=pz_res,
        scwb_results=scwb_res,
        stiffener_results=stiff_res,
        bom_report=bom_rep,
    )

    # ۲) دفترچه محاسبات Word با شماتیک‌های ۲بعدی
    docx_path = export_calculation_book_docx(
        out_dir / "SteelConnPro_CalcBook.docx",
        project_name=cfg.project_name,
        typ_summary=typ_summary,
        snap=snap,
        pz_results=pz_res,
        scwb_results=scwb_res,
        bom_report=bom_rep,
        embed_schematics=True,
    )

    # ۳) ذخیره نمونه تصویر پیش‌نمایش مقطع و نقشه برش ۲بعدی شیت
    fig_sec = draw_section_preview(SectionSpec("CRS_400x200x15x10", "CRS_GENERAL", d_mm=400, bf_mm=200, tf_mm=15, tw_mm=10))
    sec_png = save_figure_png(fig_sec, out_dir / "preview_section_CRS.png")

    cut_png = None
    for thick_sum in bom_rep.nesting_by_thickness:
        if thick_sum.sheets:
            fig_sh = draw_sheet_nesting_layout(thick_sum.sheets[0])
            cut_png = save_figure_png(fig_sh, out_dir / f"cutmap_PL{thick_sum.thickness_mm:.0f}mm_sheet1.png")
            break

    print("=" * 80)
    print("فاز ۴A با موفقیت کامل شد! خروجی‌ها:")
    print("  1) Excel Report :", xlsx_path.resolve())
    print("  2) Word Book    :", docx_path.resolve())
    print("  3) Section PNG  :", sec_png.resolve())
    if cut_png:
        print("  4) Cut-Map PNG  :", cut_png.resolve())
    print("=" * 80)


if __name__ == "__main__":
    main()