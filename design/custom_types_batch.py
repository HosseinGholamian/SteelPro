# -*- coding: utf-8 -*-
"""
design/custom_types_batch.py
فاز ۷-۷: موتور یکپارچه اجرای دسته‌ای کل ۷ خانواده تیپ‌بندی دستی روی پلان:
  • run_check_all_custom_types(): کنترل یکجای تمام تیپ‌های دستی (یا یک خانواده خاص) تحت نیروهای ETABS،
    با مدیریت ایمن خطای تک‌تیپ (بدون توقف کل فرآیند) و تولید داشبورد تجمیعی D/C و وضعیت هر عضو.
  • run_apply_all_custom_types(): اعمال یکجای کل ۷ خانواده تیپ دستی روی خلاصه‌های پروژه به ترتیب وابستگی
    (ابتدا اتصالات صلب سپس چشمه اتصال) تا خروجی‌های DXF، Word، Excel، BOM و Tekla با یک کلیک همگام شوند.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from config.project_config import DesignParameters
from core.custom_types import CUSTOM_TYPE_CATEGORIES, CustomTypeRegistry, CustomTypeSpec
from core.models import StructuralModelSnapshot

CATEGORY_EXEC_ORDER: Tuple[str, ...] = (
    "BASE_PLATE",
    "RIGID_MOMENT",
    "SIMPLE_WELDED",
    "SIMPLE_BOLTED",
    "COLUMN_SPLICE",
    "PANEL_ZONE",
    "CONTINUOUS_BEAM",
    "BRACING_GUSSET",
)


def _evaluate_one_custom_type(
    snap: StructuralModelSnapshot,
    design_params: DesignParameters,
    ct: CustomTypeSpec,
    conn_results: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """فراخوانی کنترلر دقیق متناظر با خانواده هر تیپ دستی."""
    cat = ct.category
    if cat == "BASE_PLATE":
        from design.custom_base_plate import evaluate_custom_base_plate_type
        return evaluate_custom_base_plate_type(snap, design_params, ct)
    if cat == "RIGID_MOMENT":
        from design.custom_rigid_moment import evaluate_custom_rigid_type
        return evaluate_custom_rigid_type(snap, design_params, ct)
    if cat == "SIMPLE_WELDED":
        from design.custom_simple_welded import evaluate_custom_simple_welded_type
        return evaluate_custom_simple_welded_type(snap, design_params, ct)
    if cat == "SIMPLE_BOLTED":
        from design.custom_simple_bolted import evaluate_custom_simple_bolted_type
        return evaluate_custom_simple_bolted_type(snap, design_params, ct)
    if cat == "COLUMN_SPLICE":
        from design.custom_splice_pz_continuous import evaluate_custom_col_splice_type
        return evaluate_custom_col_splice_type(snap, design_params, ct)
    if cat == "PANEL_ZONE":
        from design.custom_splice_pz_continuous import evaluate_custom_panel_zone_type
        return evaluate_custom_panel_zone_type(snap, design_params, ct, conn_results=conn_results)
    if cat == "CONTINUOUS_BEAM":
        from design.custom_splice_pz_continuous import evaluate_custom_continuous_type
        return evaluate_custom_continuous_type(snap, design_params, ct)
    if cat == "BRACING_GUSSET":
        from design.custom_bracing import evaluate_custom_bracing_type
        return evaluate_custom_bracing_type(snap, design_params, ct)
    raise ValueError(f"خانواده تیپ نامعتبر: {cat}")


def run_check_all_custom_types(
    snap: StructuralModelSnapshot,
    design_params: DesignParameters,
    registry: CustomTypeRegistry,
    category_filter: str = "ALL",
    conn_results: Optional[Dict[str, Any]] = None,
    include_details: bool = False,
) -> Dict[str, Any]:
    """
    کنترل یکجای تمام تیپ‌های دستی تعریف‌شده روی پلان (در کل ۷ خانواده یا خانواده انتخابی).
    """
    cf = str(category_filter or "ALL").strip().upper()
    target_cats = CATEGORY_EXEC_ORDER if cf in ("", "ALL") else tuple(c for c in CATEGORY_EXEC_ORDER if c == cf)

    type_rows: List[Dict[str, Any]] = []
    cat_stats: Dict[str, Dict[str, Any]] = {}
    detailed_by_type: Dict[str, Dict[str, Any]] = {}

    for cat in target_cats:
        meta = CUSTOM_TYPE_CATEGORIES[cat]
        cat_stats[cat] = {
            "category": cat,
            "title_fa": meta["title_fa"],
            "total_types": 0,
            "checked_types": 0,
            "ok_types": 0,
            "ng_types": 0,
            "error_types": 0,
            "skipped_types": 0,
            "member_count": 0,
            "max_dcr": 0.0,
            "total_weight_kg": 0.0,
        }

    from design.custom_types_optimizer import estimate_custom_type_weight
    grand_total_weight_kg = 0.0
    total_types = 0
    checked_types = 0
    ok_types = 0
    ng_types = 0
    error_types = 0
    skipped_types = 0
    total_members_checked = 0
    total_members_ok = 0
    total_members_ng = 0
    overall_max_dcr = 0.0

    for cat in target_cats:
        cat_types = [t for t in registry.types.values() if t.category == cat]
        cat_types.sort(key=lambda x: x.type_id)
        cs = cat_stats[cat]
        meta = CUSTOM_TYPE_CATEGORIES[cat]

        for ct in cat_types:
            total_types += 1
            cs["total_types"] += 1
            m_cnt = len(ct.member_ids or [])
            cs["member_count"] += m_cnt

            if m_cnt == 0:
                skipped_types += 1
                cs["skipped_types"] += 1
                type_rows.append({
                    "type_id": ct.type_id,
                    "category": cat,
                    "category_fa": meta["title_fa"],
                    "sub_type": ct.sub_type,
                    "mode": ct.mode,
                    "member_count": 0,
                    "checked_count": 0,
                    "ok_count": 0,
                    "ng_count": 0,
                    "max_dcr": 0.0,
                    "is_ok": None,
                    "status": "SKIPPED",
                    "governing_label": "-",
                    "governing_check": "بدون عضو منتسب روی پلان",
                    "unit_weight_kg": 0.0,
                    "total_weight_kg": 0.0,
                    "error_msg": "",
                })
                continue

            try:
                ev = _evaluate_one_custom_type(snap, design_params, ct, conn_results=conn_results)
                if isinstance(ev.get("spec"), dict):
                    ct.spec = dict(ev["spec"])
                aud = dict(ev.get("audit") or {})
                ct.audit_summary = aud

                c_cnt = int(aud.get("checked_count", 0) or 0)
                c_ok = int(aud.get("ok_count", 0) or 0)
                c_ng = int(aud.get("ng_count", 0) or 0)
                dcr = round(float(aud.get("max_dcr", 0.0) or 0.0), 3)
                is_ok = bool(aud.get("is_ok", False))

                checked_types += 1
                cs["checked_types"] += 1
                total_members_checked += c_cnt
                total_members_ok += c_ok
                total_members_ng += c_ng
                overall_max_dcr = max(overall_max_dcr, dcr)
                cs["max_dcr"] = max(cs["max_dcr"], dcr)

                if is_ok:
                    ok_types += 1
                    cs["ok_types"] += 1
                    st_lbl = "OK"
                else:
                    ng_types += 1
                    cs["ng_types"] += 1
                    st_lbl = "NG"

                gov_lbl = str(
                    aud.get("governing_label")
                    or aud.get("governing_col_label")
                    or aud.get("governing_beam_label")
                    or aud.get("governing_end")
                    or "-"
                )
                gov_chk = str(aud.get("governing_check") or "-")
                w_est = estimate_custom_type_weight(ct, snap)
                u_kg = float(w_est.get("unit_weight_kg", 0.0) or 0.0)
                t_kg = float(w_est.get("total_weight_kg", 0.0) or 0.0)
                cs["total_weight_kg"] = round(cs["total_weight_kg"] + t_kg, 1)
                grand_total_weight_kg += t_kg

                type_rows.append({
                    "type_id": ct.type_id,
                    "category": cat,
                    "category_fa": meta["title_fa"],
                    "sub_type": str(ev.get("sub_type") or ct.sub_type),
                    "mode": ct.mode,
                    "member_count": m_cnt,
                    "checked_count": c_cnt,
                    "ok_count": c_ok,
                    "ng_count": c_ng,
                    "max_dcr": dcr,
                    "is_ok": is_ok,
                    "status": st_lbl,
                    "governing_label": gov_lbl,
                    "governing_check": gov_chk,
                    "unit_weight_kg": round(u_kg, 1),
                    "total_weight_kg": round(t_kg, 1),
                    "error_msg": "",
                })
                if include_details:
                    detailed_by_type[ct.type_id] = {
                        "category": cat,
                        "category_fa": meta["title_fa"],
                        "sub_type": str(ev.get("sub_type") or ct.sub_type),
                        "mode": ct.mode,
                        "spec": dict(ev.get("spec") or {}),
                        "audit": aud,
                        "member_results": list(ev.get("member_results") or []),
                        "governing_checks": list(ev.get("governing_checks") or []),
                        "warnings": list(ev.get("warnings") or []),
                    }
            except Exception as exc:
                error_types += 1
                cs["error_types"] += 1
                type_rows.append({
                    "type_id": ct.type_id,
                    "category": cat,
                    "category_fa": meta["title_fa"],
                    "sub_type": ct.sub_type,
                    "mode": ct.mode,
                    "member_count": m_cnt,
                    "checked_count": 0,
                    "ok_count": 0,
                    "ng_count": 0,
                    "max_dcr": 0.0,
                    "is_ok": False,
                    "status": "ERROR",
                    "governing_label": "-",
                    "governing_check": str(exc)[:140],
                    "unit_weight_kg": 0.0,
                    "total_weight_kg": 0.0,
                    "error_msg": str(exc),
                })

    # مرتب‌سازی اولویت‌دار برای مهندس: اول خطاها و NGها با بیشترین D/C، سپس OKها و در آخر بدون‌عضوها
    prio = {"ERROR": 0, "NG": 1, "OK": 2, "SKIPPED": 3}
    type_rows.sort(key=lambda r: (prio.get(r["status"], 9), -float(r["max_dcr"]), r["type_id"]))

    res: Dict[str, Any] = {
        "checked_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "category_filter": cf,
        "total_types": total_types,
        "checked_types": checked_types,
        "ok_types": ok_types,
        "ng_types": ng_types,
        "error_types": error_types,
        "skipped_types": skipped_types,
        "total_members_checked": total_members_checked,
        "total_members_ok": total_members_ok,
        "total_members_ng": total_members_ng,
        "overall_max_dcr": round(overall_max_dcr, 3),
        "grand_total_weight_kg": round(grand_total_weight_kg, 1),
        "all_ok": (checked_types > 0 and ng_types == 0 and error_types == 0),
        "category_breakdown": [cat_stats[c] for c in target_cats],
        "type_rows": type_rows,
    }
    if include_details:
        res["detailed_by_type"] = detailed_by_type
    return res


def run_apply_all_custom_types(
    snap: StructuralModelSnapshot,
    design_params: DesignParameters,
    registry: CustomTypeRegistry,
    existing_summaries: Optional[Dict[str, Any]] = None,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """
    اعمال یکجای تمام خانواده‌های دارای تیپ دستی (تا کل ۷ خانواده) روی خلاصه‌های پروژه:
      • ترتیب اجرا هوشمند است (ابتدا RIGID_MOMENT و سپس PANEL_ZONE تا چشمه اتصال از نتایج به‌روز اتصالات صلب بخواند).
      • خروجی اول: دیکشنری خلاصه‌های به‌روزرسانی‌شده جهت جایگزینی روی SteelConnBridgeAPI.
      • خروجی دوم: گزارش تجمیعی جهت نمایش در UI.
    """
    sums = dict(existing_summaries or {})
    cat_reports: List[Dict[str, Any]] = []
    applied_categories = 0
    applied_types_total = 0
    applied_members_total = 0
    error_categories = 0

    for cat in CATEGORY_EXEC_ORDER:
        meta = CUSTOM_TYPE_CATEGORIES[cat]
        active_types = [t for t in registry.types.values() if t.category == cat and t.member_ids]
        if not active_types:
            cat_reports.append({
                "category": cat,
                "title_fa": meta["title_fa"],
                "status": "SKIPPED",
                "applied_types": 0,
                "applied_members": 0,
                "message": "تیپ دارای عضو در این خانواده تعریف نشده است.",
            })
            continue

        try:
            if cat == "BASE_PLATE":
                from design.custom_base_plate import apply_custom_base_plates_to_summary
                s_new, info = apply_custom_base_plates_to_summary(
                    snap, design_params, registry, existing_summary=sums.get("base_plate_summary")
                )
                sums["base_plate_summary"] = s_new
                n_m = int(info.get("custom_columns_count", 0))
            elif cat == "RIGID_MOMENT":
                from design.custom_rigid_moment import apply_custom_rigid_types_to_summary
                s_new, info = apply_custom_rigid_types_to_summary(
                    snap, design_params, registry, existing_summary=sums.get("typ_summary")
                )
                sums["typ_summary"] = s_new
                n_m = int(info.get("custom_beams_count", 0))
            elif cat == "SIMPLE_WELDED":
                from design.custom_simple_welded import apply_custom_simple_welded_to_summary
                s_new, info = apply_custom_simple_welded_to_summary(
                    snap, design_params, registry, existing_summary=sums.get("simple_summary")
                )
                sums["simple_summary"] = s_new
                n_m = int(info.get("custom_ends_count", 0))
            elif cat == "SIMPLE_BOLTED":
                from design.custom_simple_bolted import apply_custom_simple_bolted_to_summary
                s_new, info = apply_custom_simple_bolted_to_summary(
                    snap, design_params, registry, existing_summary=sums.get("simple_bolted_summary")
                )
                sums["simple_bolted_summary"] = s_new
                n_m = int(info.get("custom_ends_count", 0))
            elif cat == "COLUMN_SPLICE":
                from design.custom_splice_pz_continuous import apply_custom_col_splices_to_summary
                s_new, info = apply_custom_col_splices_to_summary(
                    snap, design_params, registry, existing_summary=sums.get("column_splice_summary")
                )
                sums["column_splice_summary"] = s_new
                n_m = int(info.get("custom_splices_count", 0))
            elif cat == "PANEL_ZONE":
                from design.custom_splice_pz_continuous import apply_custom_panel_zones_to_results
                typ_s = sums.get("typ_summary")
                conn_map = typ_s.beam_results if (typ_s is not None and hasattr(typ_s, "beam_results")) else None
                res_list, info = apply_custom_panel_zones_to_results(
                    snap, design_params, registry, existing_results=sums.get("pz_results"), conn_results=conn_map
                )
                sums["pz_results"] = res_list
                n_m = int(info.get("custom_joints_count", 0))
            elif cat == "CONTINUOUS_BEAM":
                from design.custom_splice_pz_continuous import apply_custom_continuous_to_summary
                s_new, info = apply_custom_continuous_to_summary(
                    snap, design_params, registry, existing_summary=sums.get("continuous_summary")
                )
                sums["continuous_summary"] = s_new
                n_m = int(info.get("custom_crossings_count", 0))
            else:  # BRACING_GUSSET
                from design.custom_bracing import apply_custom_bracing_to_summary
                s_new, info = apply_custom_bracing_to_summary(
                    snap, design_params, registry, existing_summary=sums.get("bracing_summary")
                )
                sums["bracing_summary"] = s_new
                sums["gusset_results"] = [g.design_result for g in s_new.types if g.design_result is not None]
                n_m = int(info.get("custom_braces_count", 0))

            n_t = len(info.get("applied_custom_types") or [])
            applied_categories += 1
            applied_types_total += n_t
            applied_members_total += n_m
            cat_reports.append({
                "category": cat,
                "title_fa": meta["title_fa"],
                "status": "APPLIED",
                "applied_types": n_t,
                "applied_members": n_m,
                "types": list(info.get("applied_custom_types") or []),
                "message": f"{n_t} تیپ ({n_m} عضو/گره) با موفقیت روی پروژه اعمال شد.",
            })
        except Exception as exc:
            error_categories += 1
            cat_reports.append({
                "category": cat,
                "title_fa": meta["title_fa"],
                "status": "ERROR",
                "applied_types": 0,
                "applied_members": 0,
                "message": str(exc),
            })

    if applied_categories == 0 and error_categories == 0:
        raise ValueError("هیچ تیپ دستیِ دارای عضوی در هیچ‌یک از ۷ خانواده برای اعمال روی پروژه تعریف نشده است.")

    report = {
        "applied_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "applied_categories": applied_categories,
        "error_categories": error_categories,
        "applied_types_total": applied_types_total,
        "applied_members_total": applied_members_total,
        "categories": cat_reports,
    }
    return sums, report
