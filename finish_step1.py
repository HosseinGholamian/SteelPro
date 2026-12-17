# -*- coding: utf-8 -*-
"""
finish_step1.py
تکمیل آخرین مورد گام ۱ (افزودن optimize_typification_for_waste به grouping/typifier.py)
+ بهینه‌سازی سرعت چیدمان ۲بعدی شیت در grouping/nesting_optimizer.py
"""

from __future__ import annotations

import py_compile
from pathlib import Path


WASTE_OPT_BLOCK = '''

@dataclass
class WasteOptimizationReport:
    """گزارش دقیق مقایسه قبل و بعد از اجرای بهینه‌ساز پرت روی تیپ‌بندی."""
    types_before: int
    types_after: int
    sheets_before: int
    sheets_after: int
    gross_kg_before: float
    gross_kg_after: float
    waste_pct_before: float
    waste_pct_after: float
    actions: List[str] = field(default_factory=list)

    @property
    def sheets_saved(self) -> int:
        return self.sheets_before - self.sheets_after

    @property
    def gross_kg_saved(self) -> float:
        return round(self.gross_kg_before - self.gross_kg_after, 1)


def _upgrade_plate_thickness_in_result(res: ConnectionDesignResult, t_from_mm: float, t_to_mm: float) -> bool:
    """ارتقای امن ضخامت یک قطعه از t_from به t_to داخل نتیجه طراحی (تنها در جهت ایمن‌تر/ضخیم‌تر)."""
    changed = False
    fl = res.flange_connection
    wb = res.web_connection

    def _hit(val: Any) -> bool:
        try:
            return abs(float(val) - t_from_mm) < 0.2
        except (TypeError, ValueError):
            return False

    if res.conn_type == "WFP":
        for key in ("plate_top", "plate_bottom"):
            pl = fl.get(key, {})
            if _hit(pl.get("t_mm")):
                pl["t_mm"] = t_to_mm
                changed = True
    elif res.conn_type == "BFP":
        if _hit(fl.get("plate_thickness_mm")):
            fl["plate_thickness_mm"] = t_to_mm
            changed = True
        if _hit(wb.get("plate_thickness_mm")):
            wb["plate_thickness_mm"] = t_to_mm
            changed = True
    elif res.conn_type == "RBS":
        if _hit(wb.get("plate_thickness_mm")):
            wb["plate_thickness_mm"] = t_to_mm
            changed = True
    elif res.conn_type == "TREE_SPLICE":
        if _hit(fl.get("tp_top_mm")):
            fl["tp_top_mm"] = t_to_mm
            changed = True
        if _hit(fl.get("tp_bottom_mm")):
            fl["tp_bottom_mm"] = t_to_mm
            changed = True
        if _hit(wb.get("splice_plate_thickness_mm")):
            wb["splice_plate_thickness_mm"] = t_to_mm
            changed = True
        if _hit(wb.get("col_shear_tab_thickness_mm")):
            wb["col_shear_tab_thickness_mm"] = t_to_mm
            changed = True

    if changed:
        res.warnings.append(
            f"[بهینه‌ساز پرت] ضخامت ورق {t_from_mm:.0f}mm به {t_to_mm:.0f}mm تجمیع شد (حداقل بعد جوش aw_min کنترل شود)."
        )
    return changed


def optimize_typification_for_waste(
    summary: TypificationSummary,
    snap: StructuralModelSnapshot,
    config: ProjectConfig,
    pz_results: Optional[List[Any]] = None,
) -> WasteOptimizationReport:
    """
    بهینه‌ساز هوشمند تیپ‌بندی برای کاهش پرت ورق کارگاهی:
      مرحله ۱: ادغام تیپ‌های کوچک و هم‌مقطع در صورتی که شیت یا وزن خرید را کاهش دهد.
      مرحله ۲: اعمال خودکار تجمیع ضخامت‌های کم‌مصرف (Thickness Consolidation) که شیت کامل حذف می‌کنند.
    """
    from grouping.nesting_optimizer import NestingOptimizer

    log = get_logger("WasteOptimizer")
    params = config.design
    opt = NestingOptimizer(params)

    bom_before = opt.run(typ_summary=summary, pz_results=pz_results, snap=snap)
    types_before = summary.total_types_created
    sheets_before = bom_before.total_sheets
    gross_before = bom_before.total_gross_plate_kg
    waste_before = bom_before.overall_waste_pct

    actions: List[str] = []
    typifier = ConnectionTypifier(config)

    # مرحله ۱: ادغام تیپ‌های هم‌مقطع کم‌تعداد اگر باعث کاهش تعداد شیت یا وزن خرید شود
    by_bucket: Dict[Tuple[str, str], List[ConnectionTypeGroup]] = {}
    for grp in list(summary.types):
        by_bucket.setdefault((grp.conn_type, grp.beam_section), []).append(grp)

    for (ctype, sec_name), grp_list in by_bucket.items():
        if len(grp_list) < 2:
            continue
        grp_list.sort(key=lambda g: g.member_count)
        small = grp_list[0]
        target = grp_list[1]
        if small.member_count > 10:
            continue

        backup_types = copy.deepcopy(summary.types)
        backup_beam_res = copy.deepcopy(summary.beam_results)
        backup_map = dict(summary.beam_to_type_id)
        try:
            merged = typifier.merge_types(summary, [target.type_id, small.type_id], snap, new_type_id=target.type_id)
            bom_try = opt.run(typ_summary=summary, pz_results=pz_results, snap=snap)
            if (
                merged.design_result is not None
                and (merged.design_result.all_checks_ok or not (small.design_result and small.design_result.all_checks_ok))
                and bom_try.total_gross_plate_kg <= bom_before.total_gross_plate_kg + 1e-6
                and bom_try.total_sheets <= bom_before.total_sheets
            ):
                actions.append(
                    f"ادغام تیپ کم‌تعداد {small.type_id} ({small.member_count} عضو) با {target.type_id} -> کاهش تنوع اجرایی بدون افزایش خرید"
                )
                bom_before = bom_try
            else:
                summary.types = backup_types
                summary.beam_results = backup_beam_res
                summary.beam_to_type_id = backup_map
        except Exception:
            summary.types = backup_types
            summary.beam_results = backup_beam_res
            summary.beam_to_type_id = backup_map

    # مرحله ۲: اعمال پیشنهادهای تجمیع ضخامت ورق (تا ۳ دور) که واقعاً شیت کامل و وزن خرید کم می‌کنند
    for _round in range(3):
        cur_bom = opt.run(typ_summary=summary, pz_results=pz_results, snap=snap)
        if not cur_bom.consolidation_suggestions:
            break
        best_sug = cur_bom.consolidation_suggestions[0]
        if best_sug.to_thickness_mm > float(getattr(params, "max_plate_thickness_mm", 40.0)) + 1e-6:
            break

        touched_types = []
        for grp in summary.types:
            if grp.design_result and _upgrade_plate_thickness_in_result(
                grp.design_result, best_sug.from_thickness_mm, best_sug.to_thickness_mm
            ):
                touched_types.append(grp.type_id)
                for bn in grp.member_names:
                    if bn in summary.beam_results:
                        _upgrade_plate_thickness_in_result(
                            summary.beam_results[bn], best_sug.from_thickness_mm, best_sug.to_thickness_mm
                        )

        if not touched_types:
            break
        actions.append(
            f"تجمیع ورق {best_sug.from_thickness_mm:.0f}mm -> {best_sug.to_thickness_mm:.0f}mm در تیپ‌های {touched_types[:6]} "
            f"(حذف {best_sug.sheets_saved} شیت، صرفه‌جویی ~{best_sug.gross_weight_saved_kg:.0f} kg)"
        )

    bom_after = opt.run(typ_summary=summary, pz_results=pz_results, snap=snap)
    rep = WasteOptimizationReport(
        types_before=types_before,
        types_after=summary.total_types_created,
        sheets_before=sheets_before,
        sheets_after=bom_after.total_sheets,
        gross_kg_before=gross_before,
        gross_kg_after=bom_after.total_gross_plate_kg,
        waste_pct_before=waste_before,
        waste_pct_after=bom_after.overall_waste_pct,
        actions=actions,
    )
    log.info(
        f"بهینه‌سازی پرت تیپ‌بندی کامل شد: شیت {rep.sheets_before} -> {rep.sheets_after} | "
        f"وزن خرید {rep.gross_kg_before:,.0f} -> {rep.gross_kg_after:,.0f} kg | پرت {rep.waste_pct_before:.1f}% -> {rep.waste_pct_after:.1f}%"
    )
    return rep
'''


OLD_PACK = '''        # ۱) تلاش برای جا دادن در یکی از ردیف‌های باز (کمترین اختلاف ارتفاع با ردیف)
        best_slot: Optional[Tuple[float, int, int, float, float, bool]] = None
        for s_idx, (sh_layout, shelves) in enumerate(sheets_meta):
            for sh_i, shelf in enumerate(shelves):
                y_s, sh_h, x_cur = shelf
                for w, h, rot in valid_orients:
                    step_x = w + (kerf if x_cur > margin + 1e-6 else 0.0)
                    if h <= sh_h + 1e-6 and (x_cur + step_x) <= (sheet_l - margin + 1e-6):
                        waste_h = sh_h - h
                        if best_slot is None or waste_h < best_slot[0]:
                            best_slot = (waste_h, s_idx, sh_i, w, h, rot)'''

FAST_PACK = '''        # ۱) تلاش برای جا دادن در یکی از ردیف‌های باز (پنجره فعال برای سرعت بالا روی مدل‌های سنگین)
        best_slot: Optional[Tuple[float, int, int, float, float, bool]] = None
        start_idx = max(0, len(sheets_meta) - 16)
        for s_idx in range(start_idx, len(sheets_meta)):
            sh_layout, shelves = sheets_meta[s_idx]
            for sh_i, shelf in enumerate(shelves):
                y_s, sh_h, x_cur = shelf
                for w, h, rot in valid_orients:
                    step_x = w + (kerf if x_cur > margin + 1e-6 else 0.0)
                    if h <= sh_h + 1e-6 and (x_cur + step_x) <= (sheet_l - margin + 1e-6):
                        waste_h = sh_h - h
                        if best_slot is None or waste_h < best_slot[0]:
                            best_slot = (waste_h, s_idx, sh_i, w, h, rot)
                            if waste_h <= 1e-6:
                                break
                if best_slot is not None and best_slot[0] <= 1e-6:
                    break
            if best_slot is not None and best_slot[0] <= 1e-6:
                break'''


def main() -> None:
    # ۱) افزودن optimize_typification_for_waste به grouping/typifier.py
    tp = Path("grouping/typifier.py")
    t_orig = tp.read_text(encoding="utf-8")
    if "def optimize_typification_for_waste(" not in t_orig:
        tp.write_text(t_orig.rstrip() + "\n" + WASTE_OPT_BLOCK, encoding="utf-8")
        try:
            py_compile.compile(str(tp), doraise=True)
            print("[DONE] grouping/typifier.py: تابع optimize_typification_for_waste اضافه و تأیید شد.")
        except Exception as exc:
            tp.write_text(t_orig, encoding="utf-8")
            raise RuntimeError(f"خطا در typifier.py: {exc}") from exc
    else:
        print("[OK  ] grouping/typifier.py: قبلاً اضافه شده است.")

    # ۲) بهینه‌سازی سرعت چیدمان ۲بعدی در grouping/nesting_optimizer.py
    np_f = Path("grouping/nesting_optimizer.py")
    n_orig = np_f.read_text(encoding="utf-8")
    if OLD_PACK in n_orig:
        n_new = n_orig.replace(OLD_PACK, FAST_PACK, 1).replace(
            "            for sh_layout, shelves in sheets_meta:",
            "            for sh_layout, shelves in sheets_meta[start_idx:]:",
            1,
        )
        np_f.write_text(n_new, encoding="utf-8")
        try:
            py_compile.compile(str(np_f), doraise=True)
            print("[DONE] grouping/nesting_optimizer.py: بهینه‌سازی سرعت چیدمان شیت اعمال شد.")
        except Exception as exc:
            np_f.write_text(n_orig, encoding="utf-8")
            raise RuntimeError(f"خطا در nesting_optimizer.py: {exc}") from exc
    else:
        print("[OK  ] grouping/nesting_optimizer.py: قبلاً بهینه‌سازی شده است.")


if __name__ == "__main__":
    main()