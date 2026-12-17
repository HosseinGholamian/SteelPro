# -*- coding: utf-8 -*-
"""
test_v2_core.py
راستی‌آزمایی گام ۱ نسخه ۲ روی کل تیرهای گیردار پروژه زاگرس:
  ۱. صفر بودن خطای float division by zero روی کل ۲۸۵۳ تیر
  ۲. رعایت قید سخت ضخامت ورق <= 40mm و ارتقای خودکار به ST52
  ۳. تست دکمه بهینه‌سازی پرت تیپ‌بندی (optimize_typification_for_waste)
  ۴. بررسی کاتالوگ ۷گروهی Pre-Processor ایرانی
"""

from pathlib import Path

from config.project_config import DesignParameters, ProjectConfig
from core.injector import EtabsInjector
from core.logger import get_diagnostics, setup_logging
from core.models import StructuralModelSnapshot
from grouping.nesting_optimizer import NestingOptimizer
from grouping.typifier import ConnectionTypifier, optimize_typification_for_waste


def main() -> None:
    setup_logging()
    snap = StructuralModelSnapshot.load_json(Path("Report") / "snapshot_phase1_test.json")

    params = DesignParameters(
        conn_type_x="TREE_SPLICE",
        ductility_x="IMF",
        conn_type_y="TREE_SPLICE",
        ductility_y="SMF",
        allowed_bolts=["M20", "M22", "M24", "M27", "M30"],
        available_plate_thicknesses_mm=[6, 8, 10, 12, 15, 20, 25, 30, 35, 40],
        max_plate_thickness_mm=40.0,
        auto_upgrade_plate_to_st52=True,
        sheet_length_mm=6000.0,
        sheet_width_mm=1500.0,
    )
    cfg = ProjectConfig(project_name="ZAGROS_V2_Test", design=params)

    # ۱) طراحی و تیپ‌بندی روی کل تیرهای گیردار مدل (۲۸۵۳ تیر!)
    typ = ConnectionTypifier(cfg)
    summary = typ.run(snap)

    # بررسی سقف ضخامت ورق و تعداد تیپ‌های ارتقایافته به ST52
    bom0 = NestingOptimizer(params).run(typ_summary=summary, snap=snap)
    max_t_used = max((n.thickness_mm for n in bom0.nesting_by_thickness), default=0.0)
    st52_types = [
        g.type_id for g in summary.types
        if g.design_result and "ST52" in str(g.design_result.flange_connection.get("plate_steel", ""))
    ]

    print("=" * 90)
    print(f"۱. کل تیرهای طراحی‌شده: {summary.total_beams_designed} -> {summary.total_types_created} تیپ | تیرهای ردشده (غیرفولادی/ناقص): {len(summary.skipped_beams)}")
    print(f"۲. حداکثر ضخامت ورق تولیدشده: {max_t_used:.0f} mm (سقف مجاز: {params.max_plate_thickness_mm:.0f} mm) | تیپ‌های ارتقایافته به ST52: {len(st52_types)}")
    print(f"۳. گزارش دیباگ: {get_diagnostics().summary_text()}")

    # ۲) تست بهینه‌سازی پرت روی تیپ‌ها (روی ۲۰۰ تیر اول برای سرعت بالا در تست)
    sample_names = list(summary.beam_results.keys())[:250]
    sub_sum = typ.run(snap, beam_filter=sample_names)
    opt_rep = optimize_typification_for_waste(sub_sum, snap, cfg)
    print("\n" + "=" * 90)
    print(
        f"۴. تست بهینه‌ساز پرت تیپ‌بندی (نمونه ۲۵۰ تیر): "
        f"تیپ‌ها {opt_rep.types_before}->{opt_rep.types_after} | "
        f"شیت‌ها {opt_rep.sheets_before}->{opt_rep.sheets_after} | "
        f"وزن خرید {opt_rep.gross_kg_before:,.0f}->{opt_rep.gross_kg_after:,.0f} kg (صرفه‌جویی {opt_rep.gross_kg_saved:,.0f} kg) | "
        f"پرت {opt_rep.waste_pct_before:.1f}%->{opt_rep.waste_pct_after:.1f}%"
    )
    for act in opt_rep.actions:
        print(f"   ★ {act}")

    # ۳) بررسی کاتالوگ کامل Pre-Processor ایرانی
    cat = EtabsInjector.get_full_iranian_section_catalog("ST37")
    print("\n" + "=" * 90)
    print(f"۵. کاتالوگ کامل Pre-Processor ایرانی ({sum(len(v) for v in cat.values())} مقطع در {len(cat)} گروه):")
    for grp_name, specs in cat.items():
        print(f"   • {grp_name}: {len(specs)} مقطع (نمونه: {[s.name for s in specs[:4]]})")


if __name__ == "__main__":
    main()