# -*- coding: utf-8 -*-
"""
test_phase3a.py
تست آفلاین فاز ۳A: محدودیت موجودی پیچ/ورق بازار + موتور تیپ‌بندی هوشمند روی Snapshot
"""

from pathlib import Path

from config.project_config import DesignParameters, ProjectConfig
from core.logger import get_diagnostics, setup_logging
from core.models import StructuralModelSnapshot
from grouping.typifier import ConnectionTypifier


def main() -> None:
    setup_logging()
    snap = StructuralModelSnapshot.load_json(Path("Report") / "snapshot_phase1_test.json")

    # تعریف محدودیت‌های واقعی بازار و تنظیمات تیپ‌بندی
    params = DesignParameters(
        conn_type_x="RBS",
        ductility_x="SMF",
        conn_type_y="TREE_SPLICE",
        ductility_y="IMF",
        allowed_bolts=["M20", "M22", "M24", "M27", "M30"],  # حذف M36 گران و M16
        available_plate_thicknesses_mm=[8, 10, 12, 15, 20, 25, 30, 35, 40],
        enable_typification=True,
        max_types_per_group=3,
        force_ratio_merge_tol=0.15,
    )
    cfg = ProjectConfig(project_name="Typification_Test", design=params)

    # انتخاب حداکثر ۲۰۰ تیر گیردار اول برای تست سریع (روی پروژه‌های عادی کل تیرها زیر ۱ ثانیه است)
    sample_beams = [
        b.name for b in snap.beams.values()
        if b.pin_status == "Fixed" and b.direction in ("X", "Y") and b.section and b.section.is_valid_geometry
    ][:200]

    typifier = ConnectionTypifier(cfg)
    summary = typifier.run(snap, beam_filter=sample_beams)

    print("=" * 95)
    print(
        f"نتیجه تیپ‌بندی: {summary.total_beams_designed} تیر گیردار  --->  "
        f"{summary.total_types_created} تیپ نهایی (کاهش {summary.reduction_ratio_pct:.1f}%)"
    )
    print("=" * 95)
    print(f"{'Type ID':10s} | {'Conn':11s} | {'Section':14s} | {'Dir':3s} | {'Qty':4s} | {'sh(mm)':6s} | {'DCR':5s} | {'OK':5s} | {'جزئیات کلیدی'}")
    print("-" * 95)

    for grp in summary.types[:20]:
        r = grp.design_result
        if r is None:
            continue
        if r.conn_type == "RBS":
            det = f"a={r.geometry['a_mm']:.0f}, b={r.geometry['b_mm']:.0f}, c={r.geometry['c_mm']:.0f}, R={r.geometry['R_mm']:.0f} | web:{r.web_connection['bolt_count']}x{r.web_connection['bolt_type']}"
        elif r.conn_type == "TREE_SPLICE":
            det = f"fl:{r.flange_connection['n_bolts_per_side']}x{r.flange_connection['bolt_type']} t={r.flange_connection['tp_top_mm']:.0f}/{r.flange_connection['tp_bottom_mm']:.0f} | stub={r.geometry['stub_length_cm']:.0f}cm"
        elif r.conn_type == "BFP":
            det = f"fl:{r.flange_connection['total_bolt_count']}x{r.flange_connection['bolt_type']} t={r.flange_connection['plate_thickness_mm']:.0f}mm L={r.flange_connection['plate_length_mm']:.0f}"
        else:
            det = f"tA={r.flange_connection['plate_top']['t_mm']:.0f}, tB={r.flange_connection['plate_bottom']['t_mm']:.0f} L={r.flange_connection['plate_top']['L_final_mm']:.0f}"

        print(
            f"{grp.type_id:10s} | {grp.conn_type:11s} | {grp.beam_section:14s} | {grp.direction:3s} | "
            f"{grp.member_count:4d} | {r.sh_m*1000:6.0f} | {r.max_dcr:5.3f} | {str(r.all_checks_ok):5s} | {det}"
        )
        

    out_json = summary.save_json(Path("Report") / "typified_connections_phase3a.json")
    if not r.all_checks_ok:
            bad_pre = [k for k, v in r.prequalification.items() if not v]
            print(f"           ↳ علت بررسی: prequal={bad_pre} | warns={r.warnings}")
    print("\nذخیره خروجی تیپ‌بندی:", out_json.resolve())
    print(get_diagnostics().summary_text())


if __name__ == "__main__":
    main()