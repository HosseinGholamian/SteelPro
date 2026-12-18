# -*- coding: utf-8 -*-
"""
test_dxf_step2b.py
تست گام ۲B: تولید فایل DXF پلان ستون‌گذاری (S-03) و شیت‌های پلان تیرریزی طبقات (S-04) با کد تیپ اتصال
"""

from pathlib import Path

from config.project_config import DesignParameters, ProjectConfig
from core.logger import setup_logging
from core.models import StructuralModelSnapshot
from grouping.typifier import ConnectionTypifier
from reports.dxf.cad_standards import create_standard_dxf_doc
from reports.dxf.sheet_framing import (
    build_column_layout_plan_sheet,
    build_framing_plan_sheets,
)


def main() -> None:
    setup_logging()
    snap = StructuralModelSnapshot.load_json(Path("Report") / "snapshot_phase1_test.json")

    # اجرای سریع تیپ‌بندی کل تیرهای گیردار برای درج کد تیپ (RBS-T1 / TREE-T1) روی پلان تیرریزی
    params = DesignParameters(
        conn_type_x="RBS", ductility_x="SMF",
        conn_type_y="TREE_SPLICE", ductility_y="IMF",
        allowed_bolts=["M20", "M22", "M24", "M27", "M30"],
        max_plate_thickness_mm=40.0, auto_upgrade_plate_to_st52=True,
    )
    cfg = ProjectConfig(project_name="ZAGROS TOWER", design=params)
    typ_sum = ConnectionTypifier(cfg).run(snap)

    out_dir = Path("Report") / "DXF_Output"
    out_dir.mkdir(parents=True, exist_ok=True)

    # سند پلان‌ها با واحد سانتی‌متر (cm)
    doc_plans = create_standard_dxf_doc(units_mm=False)

    # ۱) شیت پلان ستون‌گذاری (S-03)
    n_col_plan, next_x = build_column_layout_plan_sheet(
        doc_plans, snap,
        project_name="ZAGROS TOWER",
        consultant_name="SteelConnPro Engineering",
        origin_x=0.0,
        sheet_code="S-03",
    )

    # ۲) شیت‌های پلان تیرریزی طبقات (در تست 8 طبقه نمونه؛ برای کل طبقات max_sheets=0 بگذارید)
    n_fr_plans, _ = build_framing_plan_sheets(
        doc_plans, snap,
        typ_summary=typ_sum,
        project_name="ZAGROS TOWER",
        consultant_name="SteelConnPro Engineering",
        origin_x=next_x,
        group_typical_stories=True,
        max_sheets=8,
        sheet_code_prefix="S-04",
    )

    out_dxf = out_dir / "03_Column_And_Framing_Plans.dxf"
    doc_plans.saveas(out_dxf)

    print("=" * 82)
    print(f"✔ فایل پلان‌ها با موفقیت ساخته شد ({n_col_plan} پلان ستون‌گذاری + {n_fr_plans} پلان تیرریزی):")
    print(f"  -> {out_dxf.resolve()}")
    print("=" * 82)


if __name__ == "__main__":
    main()