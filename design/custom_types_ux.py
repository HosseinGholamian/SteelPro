# -*- coding: utf-8 -*-
"""
design/custom_types_ux.py
فاز ۷-۸: ابزارهای هوشمند تسریع کار مهندس در صفحه تیپ‌بندی روی پلان:
  1. duplicate_custom_type(): کپی فوری یک تیپ (مشخصات، زیرتیپ، حالت و یادداشت) با نام و رنگ جدید
  2. copy_story_assignments(): کپی هوشمند تیپ‌بندی یک طبقه به طبقات تیپ دیگر بر اساس هم‌مختصاتی (X, Y)
  3. import_auto_design_to_custom_types(): وارد کردن تیپ‌های طراحی خودکار به مخزن تیپ‌های دستی روی پلان
     تا مهندس به‌جای شروع از صفر، فقط روی پلان اصلاح/ادغام/قفل کند.
"""

from __future__ import annotations

import copy
import math
from datetime import datetime
from typing import Any, Dict, List, Optional, Sequence, Tuple

from config.project_config import DesignParameters
from core.custom_types import CUSTOM_TYPE_CATEGORIES, CustomTypeRegistry, CustomTypeSpec, _norm_category
from core.models import BeamData, ColumnData, StructuralModelSnapshot


def duplicate_custom_type(
    registry: CustomTypeRegistry,
    source_type_id: str,
    new_type_id: str = "",
) -> CustomTypeSpec:
    """ایجاد یک کپی تمیز از تیپ موجود (بدون اعضا و با وضعیت کنترل تازه) برای تغییر سریع یک یا دو پارامتر."""
    src_key = str(source_type_id or "").strip().upper()
    if src_key not in registry.types:
        raise KeyError(f"تیپ مبدأ «{source_type_id}» یافت نشد.")
    src = registry.types[src_key]
    tid = str(new_type_id or "").strip().upper() or registry._next_type_id(src.category)
    if tid in registry.types:
        raise ValueError(f"تیپ با نام «{tid}» از قبل وجود دارد.")
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    dup = CustomTypeSpec(
        type_id=tid,
        category=src.category,
        sub_type=src.sub_type,
        mode=src.mode,
        color=registry._next_color(src.category),
        member_ids=[],
        spec=copy.deepcopy(src.spec or {}),
        notes=(f"کپی از {src.type_id}" + (f" — {src.notes}" if src.notes else "")),
        audit_summary={},
        updated_at=now,
    )
    registry.types[tid] = dup
    return dup


def _col_xy(c: ColumnData) -> Tuple[float, float]:
    return (0.5 * (c.coord_i[0] + c.coord_j[0]), 0.5 * (c.coord_i[1] + c.coord_j[1]))


def _beam_sig(b: BeamData) -> Tuple[float, float, float, float]:
    """(mx, my, dx, dy) نرمال‌شده جهت تطبیق دو تیر هم‌موقعیت در دو طبقه مختلف."""
    mx = 0.5 * (b.coord_i[0] + b.coord_j[0])
    my = 0.5 * (b.coord_i[1] + b.coord_j[1])
    dx = b.coord_j[0] - b.coord_i[0]
    dy = b.coord_j[1] - b.coord_i[1]
    L = math.hypot(dx, dy)
    if L < 1e-6:
        return (mx, my, 1.0, 0.0)
    ux, uy = dx / L, dy / L
    if ux < -1e-6 or (abs(ux) <= 1e-6 and uy < 0):
        ux, uy = -ux, -uy
    return (mx, my, ux, uy)


def _is_steel_beam(b: BeamData) -> bool:
    s = b.section
    return bool(
        s is not None
        and getattr(s, "is_valid_geometry", False)
        and float(s.tf or 0.0) > 1e-4
        and float(s.tw or 0.0) > 1e-4
        and float(s.d or 0.0) > 2.0 * float(s.tf or 0.0) + 0.01
    )


def copy_story_assignments(
    snap: StructuralModelSnapshot,
    registry: CustomTypeRegistry,
    category: str,
    source_story: str,
    target_stories: Sequence[str],
    overwrite: bool = True,
    tol_m: float = 0.35,
) -> Dict[str, Any]:
    """
    کپی تیپ‌بندی طبقه مبدأ (source_story) به یک یا چند طبقه مقصد (target_stories) بر اساس هم‌مختصاتی (X, Y).
    بسیار کاربردی برای طبقات تیپ در ساختمان‌های چندطبقه و برج‌ها.
    """
    cat = _norm_category(category)
    meta = CUSTOM_TYPE_CATEGORIES[cat]
    ek = meta["entity_kind"]
    is_col = (ek == "COLUMN")
    is_brace = (ek == "BRACE")
    src_st = str(source_story or "").strip()
    targets = [str(s).strip() for s in (target_stories or []) if str(s).strip() and str(s).strip() != src_st]
    if not src_st:
        raise ValueError("طبقه مبدأ مشخص نشده است.")
    if not targets:
        raise ValueError("حداقل یک طبقه مقصد (متفاوت از طبقه مبدأ) انتخاب کنید.")

    mem_to_type = registry.get_member_type_map(cat)
    tol2 = float(tol_m) ** 2

    assigned_total = 0
    matched_by_story: Dict[str, int] = {}
    affected_types: set = set()

    if is_col:
        src_items: List[Tuple[float, float, str]] = []
        for c in snap.columns.values():
            if (c.story or "") != src_st:
                continue
            ct = mem_to_type.get(c.name)
            if ct is None:
                continue
            x, y = _col_xy(c)
            src_items.append((x, y, ct.type_id))
        if not src_items:
            raise ValueError(f"در طبقه «{src_st}» هیچ ستون تیپ‌بندی‌شده‌ای در خانواده {meta['title_fa']} یافت نشد.")

        for tst in targets:
            cnt = 0
            to_assign_by_tid: Dict[str, List[str]] = {}
            for c in snap.columns.values():
                if (c.story or "") != tst:
                    continue
                if (not overwrite) and (c.name in mem_to_type):
                    continue
                cx, cy = _col_xy(c)
                best_tid = ""
                best_d2 = tol2
                for sx, sy, tid in src_items:
                    d2 = (cx - sx) ** 2 + (cy - sy) ** 2
                    if d2 <= best_d2:
                        best_d2 = d2
                        best_tid = tid
                if best_tid:
                    to_assign_by_tid.setdefault(best_tid, []).append(c.name)
            for tid, ids in to_assign_by_tid.items():
                r = registry.assign_members(tid, ids, exclusive_in_category=True)
                cnt += len(ids)
                assigned_total += r["added"] + r["moved_from_other_types"]
                affected_types.add(tid)
            matched_by_story[tst] = cnt
    elif is_brace:
        src_brs: List[Tuple[float, float, float, float, str]] = []
        for br in snap.braces.values():
            if (br.story or "") != src_st:
                continue
            ct = mem_to_type.get(br.name)
            if ct is None:
                continue
            mx = 0.5 * (float(br.coord_i[0]) + float(br.coord_j[0]))
            my = 0.5 * (float(br.coord_i[1]) + float(br.coord_j[1]))
            dx = abs(float(br.coord_j[0]) - float(br.coord_i[0]))
            dy = abs(float(br.coord_j[1]) - float(br.coord_i[1]))
            src_brs.append((mx, my, dx, dy, ct.type_id))
        if not src_brs:
            raise ValueError(f"در طبقه «{src_st}» هیچ مهاربند تیپ‌بندی‌شده‌ای یافت نشد.")

        for tst in targets:
            cnt = 0
            to_assign_by_tid: Dict[str, List[str]] = {}
            for br in snap.braces.values():
                if (br.story or "") != tst:
                    continue
                if (not overwrite) and (br.name in mem_to_type):
                    continue
                mx = 0.5 * (float(br.coord_i[0]) + float(br.coord_j[0]))
                my = 0.5 * (float(br.coord_i[1]) + float(br.coord_j[1]))
                dx = abs(float(br.coord_j[0]) - float(br.coord_i[0]))
                dy = abs(float(br.coord_j[1]) - float(br.coord_i[1]))
                best_tid = ""
                best_d2 = tol2
                for smx, smy, sdx, sdy, tid in src_brs:
                    d2 = (mx - smx) ** 2 + (my - smy) ** 2
                    if d2 <= best_d2 and abs(dx - sdx) <= float(tol_m) and abs(dy - sdy) <= float(tol_m):
                        best_d2 = d2
                        best_tid = tid
                if best_tid:
                    to_assign_by_tid.setdefault(best_tid, []).append(br.name)
            for tid, ids in to_assign_by_tid.items():
                r = registry.assign_members(tid, ids, exclusive_in_category=True)
                cnt += len(ids)
                assigned_total += r["added"] + r["moved_from_other_types"]
                affected_types.add(tid)
            matched_by_story[tst] = cnt
    else:
        src_beams: List[Tuple[float, float, float, float, float, str]] = []
        for b in snap.beams.values():
            if (b.story or "") != src_st:
                continue
            ct = mem_to_type.get(b.name)
            if ct is None:
                continue
            mx, my, ux, uy = _beam_sig(b)
            L = math.hypot(b.coord_j[0] - b.coord_i[0], b.coord_j[1] - b.coord_i[1])
            src_beams.append((mx, my, ux, uy, L, ct.type_id))
        if not src_beams:
            raise ValueError(f"در طبقه «{src_st}» هیچ تیر تیپ‌بندی‌شده‌ای در خانواده {meta['title_fa']} یافت نشد.")

        for tst in targets:
            cnt = 0
            to_assign_by_tid: Dict[str, List[str]] = {}
            for b in snap.beams.values():
                if (b.story or "") != tst or not _is_steel_beam(b):
                    continue
                if (not overwrite) and (b.name in mem_to_type):
                    continue
                mx, my, ux, uy = _beam_sig(b)
                L = math.hypot(b.coord_j[0] - b.coord_i[0], b.coord_j[1] - b.coord_i[1])
                best_tid = ""
                best_d2 = max(tol2, 0.45 ** 2)
                for smx, smy, sux, suy, sL, tid in src_beams:
                    d2 = (mx - smx) ** 2 + (my - smy) ** 2
                    if d2 <= best_d2 and abs(ux * sux + uy * suy) >= 0.92 and abs(L - sL) <= max(0.60, 0.25 * max(L, sL)):
                        best_d2 = d2
                        best_tid = tid
                if best_tid:
                    to_assign_by_tid.setdefault(best_tid, []).append(b.name)
            for tid, ids in to_assign_by_tid.items():
                r = registry.assign_members(tid, ids, exclusive_in_category=True)
                cnt += len(ids)
                assigned_total += r["added"] + r["moved_from_other_types"]
                affected_types.add(tid)
            matched_by_story[tst] = cnt

    return {
        "category": cat,
        "source_story": src_st,
        "target_stories": targets,
        "matched_by_story": matched_by_story,
        "total_matched": sum(matched_by_story.values()),
        "affected_types": sorted(affected_types),
    }


def import_auto_design_to_custom_types(
    snap: StructuralModelSnapshot,
    design_params: DesignParameters,
    registry: CustomTypeRegistry,
    category: str,
    existing_summaries: Dict[str, Any],
    overwrite_existing: bool = False,
) -> Dict[str, Any]:
    """
    وارد کردن تیپ‌های تولیدشده در موتور طراحی خودکار پروژه به صفحه تیپ‌بندی دستی روی پلان.
    با این ابزار مهندس دیگر نیازی به ساخت از صفر ندارد و فقط تیپ‌های مدنظرش را ویرایش یا قفل می‌کند.
    """
    cat = _norm_category(category)
    meta = CUSTOM_TYPE_CATEGORIES[cat]
    imported: List[Dict[str, Any]] = []
    skipped = 0

    def _safe_tid(raw_id: str) -> str:
        base = str(raw_id or "").strip().upper()
        if not base:
            return registry._next_type_id(cat)
        if base not in registry.types:
            return base
        if overwrite_existing and registry.types[base].category == cat:
            return base
        # افزودن پسوند عددی در صورت تداخل نام
        i = 2
        while f"{base}-{i}" in registry.types:
            i += 1
        return f"{base}-{i}"

    if cat == "BASE_PLATE":
        bp_s = existing_summaries.get("base_plate_summary")
        if bp_s is None or not getattr(bp_s, "types", None):
            raise ValueError("ابتدا در منوی کف‌ستون، طراحی خودکار کف‌ستون را اجرا کنید تا تیپ‌ها برای ایمپورت آماده باشند.")
        from design.custom_base_plate import default_base_plate_spec, normalize_base_plate_spec
        bpp = getattr(bp_s, "params", None)
        for g in bp_s.types:
            r = g.design_result
            cids = [str(c) for c in (getattr(g, "member_col_names", None) or []) if str(c) in snap.columns] or [
                str(m.get("col_name") or m.get("name") or "") for m in (g.member_records or [])
                if (m.get("col_name") or m.get("name")) in snap.columns
            ]
            if not cids or r is None:
                skipped += 1
                continue
            tid = _safe_tid(g.type_id)
            fm = str(getattr(r, "fixity_mode", "BIAXIAL_FIXED") or "BIAXIAL_FIXED").upper()
            sub = "PINNED" if "PIN" in fm else ("UNIAXIAL_FIXED" if "UNI" in fm else "BIAXIAL_FIXED")
            col_d = float(getattr(r, "col_d_mm", 400.0) or 400.0)
            col_bf = float(getattr(r, "col_bf_mm", col_d) or col_d)
            env_sp = (getattr(g, "envelope_demands", None) or {}).get("custom_spec")
            if isinstance(env_sp, dict) and env_sp:
                sp = normalize_base_plate_spec(env_sp, col_d_mm=col_d, col_bf_mm=col_bf, sub_type=sub)
            else:
                segs: List[Dict[str, float]] = []
                if getattr(r, "has_stiffeners", False):
                    hx_i, hx_o = round(0.5 * col_d, 1), round(0.5 * float(r.B_mm), 1)
                    hy_i, hy_o = round(0.5 * col_bf, 1), round(0.5 * float(r.D_mm), 1)
                    ts = round(float(getattr(r, "stiffener_thk_mm", 15.0) or 15.0), 1)
                    hs = round(float(getattr(r, "stiffener_height_mm", 250.0) or 250.0), 1)
                    aw = round(float(getattr(r, "weld_stiff_to_col_mm", 8.0) or 8.0), 1)
                    for ym in (getattr(r, "stiffener_y_positions_mm", None) or []):
                        for sgn in (-1.0, 1.0):
                            segs.append({"x1": round(sgn * hx_i, 1), "y1": round(float(ym), 1), "x2": round(sgn * hx_o, 1), "y2": round(float(ym), 1), "t_mm": ts, "h_mm": hs, "aw_mm": aw})
                    for xm in (getattr(r, "stiffener_x_positions_mm", None) or []):
                        for sgn in (-1.0, 1.0):
                            segs.append({"x1": round(float(xm), 1), "y1": round(sgn * hy_i, 1), "x2": round(float(xm), 1), "y2": round(sgn * hy_o, 1), "t_mm": ts, "h_mm": hs, "aw_mm": aw})
                sp = default_base_plate_spec(col_d_mm=col_d, col_bf_mm=col_bf, sub_type=sub)
                sp.update({
                    "B_mm": round(float(r.B_mm), 1),
                    "D_mm": round(float(r.D_mm), 1),
                    "tp_mm": round(float(r.tp_mm), 1),
                    "grout_mm": round(float(getattr(r, "grout_mm", 50.0) or 50.0), 1),
                    "fc_mpa": round(float(getattr(bpp, "fc_mpa", 25.0) if bpp else 25.0), 1),
                    "plate_steel": "ST52" if float(getattr(bpp, "plate_fy_mpa", 240.0) if bpp else 240.0) >= 340.0 else "ST37",
                    "override_is_cft": "YES" if getattr(r, "is_cft", False) else "NO",
                    "air_vent_hole_mm": round(float(getattr(r, "air_vent_hole_mm", 0.0) or 0.0), 1),
                    "anchor_grade": str(getattr(r, "anchor_grade", "CK45") or "CK45"),
                    "anchor_diam_mm": round(float(getattr(r, "anchor_diam_draw_mm", 24.0) or 24.0), 1),
                    "anchor_embed_mm": round(float(getattr(r, "anchor_embed_mm", 600.0) or 600.0), 1),
                    "anchor_end_type": str(getattr(r, "anchor_end_type", "HOOK_90") or "HOOK_90"),
                    "anchors": [[round(float(p[0]), 1), round(float(p[1]), 1)] for p in (getattr(r, "anchor_coords_mm", None) or [])] or sp["anchors"],
                    "stiffeners": segs,
                    "has_shear_key": bool(getattr(r, "has_shear_key", False)),
                    "shear_key_profile": str(getattr(r, "shear_key_profile", "IPE180") or "IPE180"),
                    "shear_key_length_mm": round(float(getattr(r, "shear_key_length_mm", 250.0) or 250.0), 1),
                    "weld_col_to_plate_mm": round(float(getattr(r, "weld_col_to_plate_mm", 10.0) or 10.0), 1),
                })
                sp = normalize_base_plate_spec(sp, col_d_mm=col_d, col_bf_mm=col_bf, sub_type=sub)
            ct = registry.create_or_update(cat, tid, sub, mode="CHECK", notes=f"ایمپورت از طراحی خودکار ({getattr(g, 'section_name', '')})", spec=sp)
            registry.assign_members(ct.type_id, cids, exclusive_in_category=True)
            imported.append({"type_id": ct.type_id, "sub_type": sub, "members": len(cids)})

    elif cat == "RIGID_MOMENT":
        ts = existing_summaries.get("typ_summary")
        if ts is None or not getattr(ts, "types", None):
            raise ValueError("ابتدا در منوی ۲، طراحی و تیپ‌بندی خودکار اتصالات صلب را اجرا کنید.")
        from design.custom_rigid_moment import seed_rigid_spec_from_auto_designer
        for g in ts.types:
            bids = [b for b in (getattr(g, "member_names", None) or []) if b in snap.beams]
            if not bids:
                skipped += 1
                continue
            tid = _safe_tid(g.type_id)
            sub = str(g.conn_type or "WFP").upper()
            ct = registry.create_or_update(cat, tid, sub, mode="CHECK", notes=f"ایمپورت از طراحی خودکار ({getattr(g, 'beam_section', '')})")
            registry.assign_members(ct.type_id, bids, exclusive_in_category=True)
            try:
                ct.spec = seed_rigid_spec_from_auto_designer(snap, design_params, ct)
            except Exception:
                pass
            imported.append({"type_id": ct.type_id, "sub_type": sub, "members": len(bids)})

    elif cat == "SIMPLE_WELDED":
        ss = existing_summaries.get("simple_summary")
        if ss is None or not getattr(ss, "types", None):
            raise ValueError("ابتدا در منوی ۳، طراحی و تیپ‌بندی خودکار اتصالات مفصلی جوشی را اجرا کنید.")
        from design.custom_simple_welded import default_simple_welded_spec
        for g in ss.types:
            bids = list(dict.fromkeys(ek.rsplit("@", 1)[0] for ek in (g.member_end_keys or []) if "@" in ek and ek.rsplit("@", 1)[0] in snap.beams))
            if not bids or g.design_result is None:
                skipped += 1
                continue
            dr = g.design_result
            tid = _safe_tid(g.type_id)
            sub = str(g.conn_type or "SIMPLE_2L").upper()
            sp = default_simple_welded_spec(sub, dr.demand.d_mm, dr.demand.bf_mm, dr.demand.tf_mm, dr.demand.tw_mm)
            for k in list(sp.keys()):
                if k in (dr.geometry or {}) and dr.geometry[k] is not None:
                    sp[k] = dr.geometry[k]
            ct = registry.create_or_update(cat, tid, sub, mode="CHECK", notes=f"ایمپورت از طراحی خودکار ({g.beam_section})", spec=sp)
            registry.assign_members(ct.type_id, bids, exclusive_in_category=True)
            imported.append({"type_id": ct.type_id, "sub_type": sub, "members": len(bids)})

    elif cat == "SIMPLE_BOLTED":
        sbs = existing_summaries.get("simple_bolted_summary")
        if sbs is None or not getattr(sbs, "types", None):
            raise ValueError("ابتدا در منوی ۳ب، طراحی و تیپ‌بندی خودکار اتصالات مفصلی پیچی را اجرا کنید.")
        from design.custom_simple_bolted import default_simple_bolted_spec
        for g in sbs.types:
            bids = list(dict.fromkeys(ek.rsplit("@", 1)[0] for ek in (g.member_end_keys or []) if "@" in ek and ek.rsplit("@", 1)[0] in snap.beams))
            if not bids or g.design_result is None:
                skipped += 1
                continue
            dr = g.design_result
            tid = _safe_tid(g.type_id)
            sub = str(g.conn_type or "BOLT_SHEAR_TAB").upper()
            sp = default_simple_bolted_spec(sub, dr.demand.d_mm, dr.demand.bf_mm, dr.demand.tf_mm, dr.demand.tw_mm)
            for k in list(sp.keys()):
                if k in (dr.geometry or {}) and dr.geometry[k] is not None:
                    sp[k] = dr.geometry[k]
            ct = registry.create_or_update(cat, tid, sub, mode="CHECK", notes=f"ایمپورت از طراحی خودکار ({g.beam_section})", spec=sp)
            registry.assign_members(ct.type_id, bids, exclusive_in_category=True)
            imported.append({"type_id": ct.type_id, "sub_type": sub, "members": len(bids)})

    elif cat == "COLUMN_SPLICE":
        cs_s = existing_summaries.get("column_splice_summary")
        if cs_s is None or not getattr(cs_s, "types", None):
            raise ValueError("ابتدا در منوی وصله ستون، طراحی خودکار وصله ستون‌ها را اجرا کنید.")
        from design.custom_splice_pz_continuous import seed_col_splice_spec_from_auto_designer
        for g in cs_s.types:
            cids = list(dict.fromkeys(str(m.get("col_top_name", "")) for m in (g.member_records or []) if m.get("col_top_name") in snap.columns))
            if not cids or g.design_result is None:
                skipped += 1
                continue
            tid = _safe_tid(g.type_id)
            sub = str(g.design_result.splice_method or "INDIRECT_WELDED").upper()
            ct = registry.create_or_update(cat, tid, sub, mode="CHECK", notes=f"ایمپورت از طراحی خودکار ({g.bot_section}→{g.top_section})")
            registry.assign_members(ct.type_id, cids, exclusive_in_category=True)
            try:
                ct.spec = seed_col_splice_spec_from_auto_designer(snap, design_params, ct)
            except Exception:
                pass
            imported.append({"type_id": ct.type_id, "sub_type": sub, "members": len(cids)})

    elif cat == "PANEL_ZONE":
        pzs = existing_summaries.get("pz_results") or []
        if not pzs:
            raise ValueError("ابتدا در منوی چشمه اتصال، تحلیل خودکار چشمه اتصال را اجرا کنید.")
        from design.custom_splice_pz_continuous import default_panel_zone_spec
        buckets: Dict[Tuple[float, float, float, str], List[str]] = {}
        for j in pzs:
            if j.bottom_col_name not in snap.columns:
                continue
            tdb_x = round(float(j.max_t_doubler_x_mm or 0.0), 0)
            tdb_y = round(float(j.max_t_doubler_y_mm or 0.0), 0)
            tcp = round(float(j.max_t_continuity_mm or 0.0), 0)
            if tdb_x <= 0 and tdb_y <= 0 and tcp <= 0:
                continue
            c_obj = snap.columns[j.bottom_col_name]
            sub = "INTERNAL_DIAPHRAGM" if (c_obj.section and c_obj.section.shape_family == "BOX") else "CONTINUITY_DOUBLER"
            buckets.setdefault((tdb_x, tdb_y, tcp, sub), []).append(j.bottom_col_name)
        for (tdb_x, tdb_y, tcp, sub), cids in sorted(buckets.items(), key=lambda kv: -len(kv[1])):
            tid = registry._next_type_id(cat)
            sp = default_panel_zone_spec(sub)
            sp.update({"t_doubler_x_mm": tdb_x, "t_doubler_y_mm": tdb_y, "t_continuity_mm": tcp})
            ct = registry.create_or_update(cat, tid, sub, mode="CHECK", notes=f"ایمپورت خودکار (db={tdb_x:.0f}/{tdb_y:.0f}, cp={tcp:.0f})", spec=sp)
            registry.assign_members(ct.type_id, list(dict.fromkeys(cids)), exclusive_in_category=True)
            imported.append({"type_id": ct.type_id, "sub_type": sub, "members": len(set(cids))})

    elif cat == "BRACING_GUSSET":
        br_s = existing_summaries.get("bracing_summary")
        if br_s is None or not getattr(br_s, "types", None):
            raise ValueError("ابتدا در منوی ۷ (مهاربندها)، طراحی و تیپ‌بندی لرزه‌ای مهاربندها را اجرا کنید.")
        from design.custom_bracing import default_bracing_spec
        for g in br_s.types:
            r = g.design_result
            if r is None:
                skipped += 1
                continue
            mids = list(dict.fromkeys(
                str(m.get("brace_name", "")) for m in (g.member_records or [])
                if m.get("brace_name") in snap.braces
            ))
            if not mids:
                skipped += 1
                continue
            tid = _safe_tid(g.type_id)
            sub = f"{r.seismic_system}_{'BOLTED' if r.conn_method != 'WELDED' else 'WELDED'}"
            valid_subs = {x[0] for x in CUSTOM_TYPE_CATEGORIES["BRACING_GUSSET"]["sub_types"]}
            if sub not in valid_subs:
                sub = "SCBF_WELDED"
            sp = default_bracing_spec(sub)
            sp.update({
                "seismic_system": r.seismic_system,
                "conn_method": r.conn_method,
                "gusset_to_col_method": r.gusset_to_col_method,
                "topology_kind": g.topology_kind,
                "plate_steel": r.plate_steel,
                "electrode_grade": r.electrode_grade,
                "t_gusset_mm": round(float(r.gusset_thickness_mm), 1),
                "L_beam_mm": round(float(r.L_beam_mm), 1),
                "L_col_mm": round(float(r.L_col_mm), 1),
                "aw_brace_mm": round(float(r.weld_aw_mm or 8.0), 1),
                "L_weld_brace_mm": round(float(r.weld_length_mm or 360.0), 1),
                "aw_beam_mm": round(float(r.aw_beam_mm or 10.0), 1),
                "aw_col_mm": round(float(r.aw_col_mm or 8.0), 1),
                "bolt_grade": r.bolt_grade or "10.9",
                "bolt_name": r.bolt_name or "M22",
                "bolt_rows_flange": int(r.flange_bolt_rows or 5),
                "bolt_rows_web": int(r.web_bolt_rows or 2),
                "col_bolt_rows": int(r.col_bolt_rows or 6),
            })
            ct = registry.create_or_update(cat, tid, sub, mode="CHECK", notes=f"ایمپورت خودکار ({g.brace_section} | PL{r.gusset_thickness_mm:.0f})", spec=sp)
            registry.assign_members(ct.type_id, mids, exclusive_in_category=True)
            imported.append({"type_id": ct.type_id, "sub_type": sub, "members": len(mids)})

    else:  # CONTINUOUS_BEAM
        cb_s = existing_summaries.get("continuous_summary")
        if cb_s is None or not getattr(cb_s, "types", None):
            raise ValueError("ابتدا در منوی اتصال پیوسته تیر، طراحی خودکار را اجرا کنید.")
        from design.custom_splice_pz_continuous import default_continuous_spec
        for g in cb_s.types:
            bids = list(dict.fromkeys(
                cb_s.crossings_raw[cid].cross_beam_name
                for cid in (g.crossing_ids or [])
                if cid in (cb_s.crossings_raw or {}) and cb_s.crossings_raw[cid].cross_beam_name in snap.beams
            ))
            if not bids or g.design_result is None:
                skipped += 1
                continue
            dr = g.design_result
            tid = _safe_tid(g.type_id)
            sub = "ALT2" if str(g.alt_mode).upper() == "ALT2" else "ALT1"
            sp = default_continuous_spec(sub, dr.demand.cross_d_mm, dr.demand.cross_bf_mm, dr.demand.cross_tf_mm)
            for k in list(sp.keys()):
                if k in (dr.geometry or {}) and dr.geometry[k] is not None:
                    sp[k] = dr.geometry[k]
            ct = registry.create_or_update(cat, tid, sub, mode="CHECK", notes=f"ایمپورت از طراحی خودکار ({g.main_section}×{g.cross_section})", spec=sp)
            registry.assign_members(ct.type_id, bids, exclusive_in_category=True)
            imported.append({"type_id": ct.type_id, "sub_type": sub, "members": len(bids)})

    if not imported:
        raise ValueError(f"هیچ تیپ قابل ایمپورتی از طراحی خودکار خانواده {meta['title_fa']} یافت نشد.")

    return {
        "category": cat,
        "imported_count": len(imported),
        "skipped_count": skipped,
        "imported_types": imported,
    }
