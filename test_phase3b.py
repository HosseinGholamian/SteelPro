# -*- coding: utf-8 -*-
"""
test_phase3b.py
تست آفلاین فاز ۳B: لیستوفر کامل (BOM)، چیدمان ۲بعدی شیت کارگاهی و پیشنهادهای کاهش پرت
"""

from pathlib import Path

from config.project_config import DesignParameters, ProjectConfig
from core.logger import setup_logging
from core.models import StructuralModelSnapshot
from design.panel_zone import design_panel_zone_all_joints
from grouping.nesting_optimizer import NestingOptimizer
from grouping.typifier import ConnectionTypifier


def main() -> None:
    setup_logging()
    snap = StructuralModelSnapshot.load_json(Path("Report") / "snapshot_phase1_test.json")

    params = DesignParameters(
        conn_type_x="RBS",
        ductility_x="SMF",
        conn_type_y="TREE_SPLICE",
        ductility_y="IMF",
        allowed_bolts=["M20", "M22", "M24", "M27", "M30"],
        available_plate_thicknesses_mm=[8, 10, 12, 15, 20, 25, 30, 35, 40],
        sheet_length_mm=6000.0,
        sheet_width_mm=1500.0,
    )
    cfg = ProjectConfig(project_name="Nesting_Test", design=params)

    sample_beams = [
        b.name for b in snap.beams.values()
        if b.pin_status == "Fixed" and b.direction in ("X", "Y") and b.section and b.section.is_valid_geometry
    ][:200]

    typ_summary = ConnectionTypifier(cfg).run(snap, beam_filter=sample_beams)
    # برای تست سریع، ۲۰۰ گره اول را در BOM چشمه اتصال می‌آوریم
    pz_all = design_panel_zone_all_joints(snap, params, typ_summary.beam_results)[:200]

    opt = NestingOptimizer(params, kerf_mm=5.0, margin_mm=10.0)
    bom = opt.run(typ_summary=typ_summary, pz_results=pz_all, snap=snap, ends_per_beam=2)

    print("=" * 95)
    print(
        f"خلاصه کل ورق‌ها (شیت {bom.sheet_length_mm:.0f}x{bom.sheet_width_mm:.0f}mm): "
        f"{bom.total_sheets} شیت | خالص: {bom.total_net_plate_kg:,.0f} kg | "
        f"خرید: {bom.total_gross_plate_kg:,.0f} kg | پرت کل: {bom.overall_waste_pct:.1f}%"
    )
    print("=" * 95)
    print(f"{'ضخامت':7s} | {'قطعات':6s} | {'شیت':4s} | {'خالص(kg)':10s} | {'خرید(kg)':10s} | {'پرت%':6s} | {'شیت آخر%':9s} | {'پیشنهاد سایز شیت'}")
    print("-" * 95)
    for n in bom.nesting_by_thickness:
        print(
            f"{n.thickness_mm:5.0f}mm | {n.total_pieces:6d} | {n.sheets_required:4d} | "
            f"{n.net_weight_kg:10,.1f} | {n.gross_weight_kg:10,.1f} | {n.waste_pct:5.1f}% | "
            f"{n.last_sheet_util_pct:8.1f}% | {n.best_alt_sheet_note}"
        )

    print("\n--- لیستوفر پیچ‌ها ---")
    for k, qty in bom.bolts_summary.items():
        print(f"  {k:18s}: {qty:,d} عدد")

    print("\n--- پیشنهادهای هوشمند تجمیع ضخامت برای کاهش پرت ---")
    if not bom.consolidation_suggestions:
        print("  (در این نمونه نیاز به تجمیع ضخامت شناسایی نشد.)")
    for s in bom.consolidation_suggestions:
        print(f"  ★ {s.note}")

    out_path = bom.save_json(Path("Report") / "bom_nesting_phase3b.json", include_placements=True)
    print("\nفایل کامل نقشه برش و لیستوفر ذخیره شد:", out_path.resolve())


if __name__ == "__main__":
    main()