# -*- coding: utf-8 -*-
"""
test_dxf_step2a.py
تست گام ۲A: تولید فایل DXF شیت مقاطع تیر و ستون (+ جدول تیپ/وصله ستون) و فایل DXF نقشه برش CNC (1:1)
"""

from pathlib import Path

from config.project_config import DesignParameters, ProjectConfig
from core.logger import setup_logging
from core.models import StructuralModelSnapshot
from grouping.nesting_optimizer import NestingOptimizer
from grouping.typifier import ConnectionTypifier
from reports.dxf.cad_standards import A1SheetManager, create_standard_dxf_doc
from reports.dxf.sheet_cutmaps import build_cnc_cutmaps_layout
from reports.dxf.sheet_sections import (
    build_beam_sections_sheets,
    build_column_sections_and_schedule_sheets,
)


def main() -> None:
    setup_logging()
    snap = StructuralModelSnapshot.load_json(Path("Report") / "snapshot_phase1_test.json")
    out_dir = Path("Report") / "DXF_Output"
    out_dir.mkdir(parents=True, exist_ok=True)

    # ۱) فایل DXF شیت مقاطع تیرها + شیت مقاطع ستون‌ها + جدول تیپ‌بندی و وصله ستون‌ها
    doc_sec = create_standard_dxf_doc(units_mm=True)
    mgr = A1SheetManager(doc_sec, scale=10.0, project_name="ZAGROS TOWER", consultant_name="SteelConnPro Engineering")
    n_bm_sh = build_beam_sections_sheets(mgr, snap, sheet_code_prefix="S-01")
    n_col_sh = build_column_sections_and_schedule_sheets(mgr, snap, sheet_code_prefix="S-02")
    sec_dxf = out_dir / "01_Sections_Beams_Columns.dxf"
    doc_sec.saveas(sec_dxf)

    # ۲) فایل DXF نقشه برش CNC (نمونه ۲۰۰ تیر برای تست سریع)
    params = DesignParameters(
        conn_type_x="RBS", ductility_x="SMF",
        conn_type_y="TREE_SPLICE", ductility_y="IMF",
        allowed_bolts=["M20", "M22", "M24", "M27", "M30"],
        max_plate_thickness_mm=40.0, auto_upgrade_plate_to_st52=True,
    )
    cfg = ProjectConfig(project_name="ZAGROS", design=params)
    sample_beams = [
        b.name for b in snap.beams.values()
        if b.pin_status == "Fixed" and b.direction in ("X", "Y") and b.section and b.section.is_valid_geometry and b.section.tf > 1e-4
    ][:200]
    typ_sum = ConnectionTypifier(cfg).run(snap, beam_filter=sample_beams)
    bom = NestingOptimizer(params).run(typ_summary=typ_sum, snap=snap)

    doc_cnc = create_standard_dxf_doc(units_mm=True)
    n_cnc = build_cnc_cutmaps_layout(doc_cnc, bom, max_sheets_per_thickness=5)
    cnc_dxf = out_dir / "02_CNC_CutMaps_1to1.dxf"
    doc_cnc.saveas(cnc_dxf)

    print("=" * 80)
    print(f"✔ شیت مقاطع تیر و ستون ساخته شد ({n_bm_sh} شیت تیر + {n_col_sh} شیت ستون/جدول):")
    print(f"  -> {sec_dxf.resolve()}")
    print(f"✔ نقشه برش CNC 1:1 ساخته شد ({n_cnc} شیت کارگاهی):")
    print(f"  -> {cnc_dxf.resolve()}")
    print("=" * 80)


if __name__ == "__main__":
    main()