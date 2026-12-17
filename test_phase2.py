# -*- coding: utf-8 -*-
"""
test_phase2.py
تست جامع آفلاین کل فاز ۲ روی Snapshot ذخیره‌شده:
  - طراحی اتصالات X و Y (WFP / RBS / BFP / TREE_SPLICE)
  - کنترل چشمه اتصال (ورق پیوستگی + ورق مضاعف)
  - کنترل ستون قوی - تیر ضعیف (SCWB)
"""

from pathlib import Path

from config.project_config import DesignParameters
from core.logger import setup_logging
from core.models import StructuralModelSnapshot
from design.bfp import design_bfp
from design.panel_zone import design_panel_zone_all_joints
from design.rbs import design_rbs
from design.scwb import check_scwb_all_joints
from design.tree_splice import design_tree_splice
from design.wfp import design_wfp


DESIGNERS = {
    "WFP": design_wfp,
    "RBS": design_rbs,
    "BFP": design_bfp,
    "TREE_SPLICE": design_tree_splice,
}


def main() -> None:
    setup_logging()
    snap_path = Path("Report") / "snapshot_phase1_test.json"
    snap = StructuralModelSnapshot.load_json(snap_path)
    params = DesignParameters(
        conn_type_x="RBS",
        ductility_x="SMF",
        conn_type_y="BFP",
        ductility_y="SMF",
    )

    # انتخاب نمونه حداکثر ۵۰ تیر گیردار معتبر برای تست سریع روی مدل‌های غول‌پیکر
    fixed_beams = [
        b for b in snap.beams.values()
        if b.pin_status == "Fixed" and b.direction in ("X", "Y") and b.section and b.section.is_valid_geometry
    ][:50]

    conn_results = {}
    ok_cnt = 0
    for bm in fixed_beams:
        ctype = params.conn_type_x if bm.direction == "X" else params.conn_type_y
        duc = params.ductility_x if bm.direction == "X" else params.ductility_y
        res = DESIGNERS[ctype](bm, params, ductility=duc)
        conn_results[bm.name] = res
        if res.all_checks_ok:
            ok_cnt += 1

    print("=" * 70)
    print(f"۱. طراحی اتصالات ({len(conn_results)} تیر نمونه) -> قبول: {ok_cnt} | نیاز به بررسی: {len(conn_results) - ok_cnt}")
    for r in list(conn_results.values())[:5]:
        print(
            f"   {r.story:10s} | {r.beam_label:6s} | {r.beam_section:12s} | {r.direction} | "
            f"{r.conn_type:11s} | sh={r.sh_m*1000:5.0f}mm | DCR={r.max_dcr:.3f} | OK={r.all_checks_ok}"
        )

    # ۲. کنترل چشمه اتصال (ورق پیوستگی و مضاعف)
    pz_results = design_panel_zone_all_joints(snap, params, conn_results)
    need_dp = sum(1 for j in pz_results if j.max_t_doubler_x_mm > 0 or j.max_t_doubler_y_mm > 0)
    need_cp = sum(1 for j in pz_results if j.max_t_continuity_mm > 0)
    print("\n" + "=" * 70)
    print(f"۲. چشمه اتصال ({len(pz_results)} گره) -> نیاز به ورق مضاعف: {need_dp} | نیاز به ورق پیوستگی: {need_cp}")
    for j in pz_results[:5]:
        print(
            f"   Joint {j.joint_name:6s} | {j.story:10s} | {j.bottom_col_section:14s} | "
            f"Doubler(X/Y)={j.max_t_doubler_x_mm:.0f}/{j.max_t_doubler_y_mm:.0f}mm | "
            f"ContPlate={j.max_t_continuity_mm:.0f}mm"
        )

    # ۳. کنترل ستون قوی - تیر ضعیف (SCWB)
    scwb_results = check_scwb_all_joints(snap, params, conn_results)
    scwb_ok = sum(1 for s in scwb_results if s.overall_ok)
    print("\n" + "=" * 70)
    print(f"۳. ستون قوی SCWB ({len(scwb_results)} گره) -> قبول: {scwb_ok} | ردشده: {len(scwb_results) - scwb_ok}")
    for s in scwb_results[:5]:
        rx_s = f"{s.dir_x.ratio:.2f}" if (s.dir_x and s.dir_x.ratio is not None) else "-"
        ry_s = f"{s.dir_y.ratio:.2f}" if (s.dir_y and s.dir_y.ratio is not None) else "-"
        print(
            f"   Joint {s.joint_name:6s} | {s.story:10s} | {s.bottom_col_section:14s} | "
            f"Ratio X={rx_s:6s} | Ratio Y={ry_s:6s} | OK={s.overall_ok}"
        )


if __name__ == "__main__":
    main()