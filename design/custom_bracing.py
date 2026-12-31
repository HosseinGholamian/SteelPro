# -*- coding: utf-8 -*-
"""
design/custom_bracing.py
فاز ۸-۵: موتور ارزیابی (CHECK)، قفل مصوب (AS_SPECIFIED)، بارگذاری از طراح خودکار (Seed)
و تزریق تیپ‌های دستی مهاربند و ورق گاست (خانواده ۸ام BRACING_GUSSET) به پروژه (DXF، Word، Excel، Nesting و Tekla).
"""

from __future__ import annotations

import copy
from typing import Any, Dict, List, Optional, Tuple

from config.project_config import DesignParameters
from core.custom_types import CustomTypeRegistry, CustomTypeSpec
from core.models import BraceData, StructuralModelSnapshot
from design.bracing import (
    BracingDesignConfig,
    GussetPlateDesignResult,
    compute_brace_connection_demands,
    design_seismic_brace_connection,
    detect_all_braced_topologies,
)
from grouping.bracing_typifier import (
    BracingProjectSummary,
    BracingTypeGroup,
    run_bracing_typification,
)


def default_bracing_spec(sub_type: str = "SCBF_WELDED") -> Dict[str, Any]:
    """پیش‌فرض کامل مشخصات فنی یک تیپ دستی مهاربند و ورق گاست."""
    st = str(sub_type or "SCBF_WELDED").strip().upper()
    if "OCBF" in st:
        sys_u = "OCBF"
    elif "EBF" in st:
        sys_u = "EBF"
    elif "NON" in st:
        sys_u = "NON_SEISMIC"
    else:
        sys_u = "SCBF"
    is_bolt = "BOLT" in st
    return {
        "seismic_system": sys_u,
        "conn_method": "BOLTED" if is_bolt else "WELDED",
        "gusset_to_col_method": "BOLTED_2L" if is_bolt else "WELDED",
        "topology_kind": "AUTO",              # AUTO | CORNER | CHEVRON | COL_ONLY
        "plate_steel": "ST37",
        "electrode_grade": "E70",
        "t_gusset_mm": 20.0,
        "L_beam_mm": 620.0,
        "L_col_mm": 500.0,
        "aw_brace_mm": 8.0,
        "L_weld_brace_mm": 380.0,
        "aw_beam_mm": 10.0,
        "aw_col_mm": 8.0,
        "bolt_grade": "10.9",
        "bolt_name": "M22",
        "bolt_mode": "BEARING_N",
        "bolt_rows_flange": 5,
        "bolt_rows_web": 2,
        "col_bolt_rows": 6,
        "omega_0": 2.0,
        "enforce_2t_clearance": True,
        "apply_richard_1_4": True,
        "auto_upgrade_st52": False,
        "detail_style": "AUTO",               # AUTO | END_PLATE_16_57 | BASE_PLATE_15_109B | COL_WEB_15_113 | DOUBLE_2UNP
        # سوییچ‌های تکمیلی فاز ۸-۵ روی تیرهای قاب مهاربندی
        "enable_fly_brace": True,
        "enable_web_stiffener": True,
    }


def _spec_to_config(sp: Dict[str, Any], use_overrides: bool = True) -> BracingDesignConfig:
    def _f(k: str, d: float = 0.0) -> float:
        try:
            return float(sp.get(k, d) or 0.0)
        except Exception:
            return d

    def _i(k: str, d: int = 0) -> int:
        try:
            return int(round(float(sp.get(k, d) or 0)))
        except Exception:
            return d

    conn_m = str(sp.get("conn_method", "WELDED") or "WELDED").upper()
    col_m = str(sp.get("gusset_to_col_method", "WELDED" if conn_m == "WELDED" else "BOLTED_2L") or "WELDED").upper()
    return BracingDesignConfig(
        seismic_system=str(sp.get("seismic_system", "SCBF") or "SCBF").upper(),
        conn_method=conn_m,
        gusset_to_col_method=col_m,
        bolt_grade=str(sp.get("bolt_grade", "10.9") or "10.9").upper(),
        bolt_name=str(sp.get("bolt_name", "M22") or "M22").upper(),
        bolt_mode=str(sp.get("bolt_mode", "BEARING_N") or "BEARING_N").upper(),
        electrode_grade=str(sp.get("electrode_grade", "E70") or "E70").upper(),
        plate_steel=str(sp.get("plate_steel", "ST37") or "ST37").upper(),
        omega_0=max(1.0, _f("omega_0", 2.0)),
        enforce_2t_clearance=bool(sp.get("enforce_2t_clearance", True)),
        apply_richard_1_4=bool(sp.get("apply_richard_1_4", True)),
        auto_upgrade_st52=bool(sp.get("auto_upgrade_st52", False)),
        override_t_gusset_mm=_f("t_gusset_mm", 0.0) if use_overrides else 0.0,
        override_L_beam_mm=_f("L_beam_mm", 0.0) if use_overrides else 0.0,
        override_L_col_mm=_f("L_col_mm", 0.0) if use_overrides else 0.0,
        override_weld_brace_aw_mm=_f("aw_brace_mm", 0.0) if use_overrides else 0.0,
        override_weld_brace_L_mm=_f("L_weld_brace_mm", 0.0) if use_overrides else 0.0,
        override_weld_beam_aw_mm=_f("aw_beam_mm", 0.0) if use_overrides else 0.0,
        override_weld_col_aw_mm=_f("aw_col_mm", 0.0) if use_overrides else 0.0,
        override_bolt_name=str(sp.get("bolt_name", "") or "") if (use_overrides and conn_m != "WELDED") else "",
        override_bolt_rows_flange=_i("bolt_rows_flange", 0) if (use_overrides and conn_m != "WELDED") else 0,
        override_bolt_rows_web=_i("bolt_rows_web", 0) if (use_overrides and conn_m != "WELDED") else 0,
        override_col_bolt_rows=_i("col_bolt_rows", 0) if (use_overrides and col_m != "WELDED") else 0,
    )


def _find_brace_hosts(
    snap: StructuralModelSnapshot,
    brace: BraceData,
    topo_cache: Dict[str, Any],
) -> Tuple[Optional[Any], Optional[Any], str, bool]:
    """یافتن ستون میزبان، تیر میزبان، توپولوژی واقعی (CORNER/CHEVRON/COL_ONLY) و عضویت در ضربدری X."""
    x_set = set(topo_cache.get("x_brace_names") or [])
    chev_set = set()
    for ch in (topo_cache.get("chevron_nodes") or []):
        chev_set.update(getattr(ch, "brace_names", []) or [])
    cns = [cn for cn in (topo_cache.get("corner_nodes") or []) if cn.get("brace_name") == brace.name]
    col_obj = None
    bm_obj = None
    t_kind = "CORNER"
    if cns:
        # ترجیح گره گوشه دارای ستون و تیر؛ در غیر این صورت اولین گره
        pref = next((x for x in cns if x.get("col_name") and x.get("beam_name")), cns[0])
        col_obj = snap.columns.get(pref.get("col_name", "")) if pref.get("col_name") else None
        bm_obj = snap.beams.get(pref.get("beam_name", "")) if pref.get("beam_name") else None
        t_kind = str(pref.get("topology_kind", "CORNER") or "CORNER").upper()
        if brace.name in chev_set and t_kind == "BEAM_ONLY":
            t_kind = "CHEVRON"
    elif brace.name in chev_set:
        t_kind = "CHEVRON"
    return col_obj, bm_obj, t_kind, (brace.name in x_set)


def seed_bracing_spec_from_auto_designer(
    snap: StructuralModelSnapshot,
    design_params: DesignParameters,
    ct: CustomTypeSpec,
) -> Dict[str, Any]:
    """بارگذاری خودکار ابعاد پیشنهادی از موتور لرزه‌ای design/bracing.py روی بحرانی‌ترین مهاربند عضو تیپ."""
    base = default_bracing_spec(ct.sub_type)
    base.update({k: v for k, v in (ct.spec or {}).items() if v is not None})
    topo = detect_all_braced_topologies(snap, story_filter="ALL")

    cand_brs = [
        snap.braces[mid] for mid in (ct.member_ids or [])
        if mid in snap.braces and snap.braces[mid].section is not None and snap.braces[mid].section.area > 0
    ]
    if not cand_brs:
        cand_brs = [b for b in snap.braces.values() if b.section is not None and b.section.area > 0][:1]
    if not cand_brs:
        raise ValueError("هیچ مهاربند معتبری در مدل برای بارگذاری خودکار ابعاد یافت نشد.")

    cfg_auto = _spec_to_config(base, use_overrides=False)
    cfg_auto.auto_upgrade_st52 = True

    gov_br = cand_brs[0]
    best_p = -1.0
    for br in cand_brs:
        dm = compute_brace_connection_demands(br, cfg_auto, design_params)
        if float(dm["P_gov_kN"]) > best_p:
            best_p = float(dm["P_gov_kN"])
            gov_br = br

    col_o, bm_o, auto_tk, is_x = _find_brace_hosts(snap, gov_br, topo)
    tk_use = auto_tk if str(base.get("topology_kind", "AUTO")).upper() == "AUTO" else str(base["topology_kind"]).upper()
    res = design_seismic_brace_connection(
        brace=gov_br, params=design_params, cfg=cfg_auto,
        col=None if tk_use == "CHEVRON" else col_o,
        beam=None if tk_use == "COL_ONLY" else bm_o,
        topology_kind=tk_use, is_x_brace=is_x,
    )
    base.update({
        "seismic_system": res.seismic_system,
        "conn_method": res.conn_method,
        "gusset_to_col_method": res.gusset_to_col_method,
        "plate_steel": res.plate_steel,
        "electrode_grade": res.electrode_grade,
        "t_gusset_mm": round(float(res.gusset_thickness_mm), 1),
        "L_beam_mm": round(float(res.L_beam_mm), 1),
        "L_col_mm": round(float(res.L_col_mm), 1),
        "aw_brace_mm": round(float(res.weld_aw_mm or 8.0), 1),
        "L_weld_brace_mm": round(float(res.weld_length_mm or 350.0), 1),
        "aw_beam_mm": round(float(res.aw_beam_mm or 10.0), 1),
        "aw_col_mm": round(float(res.aw_col_mm or 8.0), 1),
        "bolt_grade": res.bolt_grade or base["bolt_grade"],
        "bolt_name": res.bolt_name or base["bolt_name"],
        "bolt_mode": res.bolt_mode or base["bolt_mode"],
        "bolt_rows_flange": int(res.flange_bolt_rows or base["bolt_rows_flange"]),
        "bolt_rows_web": int(res.web_bolt_rows or base["bolt_rows_web"]),
        "col_bolt_rows": int(res.col_bolt_rows or base["col_bolt_rows"]),
    })
    return base


def evaluate_custom_bracing_type(
    snap: StructuralModelSnapshot,
    design_params: DesignParameters,
    ct: CustomTypeSpec,
    spec_override: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """کنترل آیین‌نامه‌ای (مبحث ۱۰ ۱۴۰۱ + اصغری) یک تیپ دستی مهاربند روی تک‌تک مهاربندهای منتسب‌شده."""
    sp = default_bracing_spec(ct.sub_type)
    sp.update({k: v for k, v in (ct.spec or {}).items() if v is not None})
    if spec_override:
        sp.update({k: v for k, v in spec_override.items() if v is not None})

    cfg = _spec_to_config(sp, use_overrides=True)
    topo = detect_all_braced_topologies(snap, story_filter="ALL")
    tk_cfg = str(sp.get("topology_kind", "AUTO") or "AUTO").upper()

    member_rows: List[Dict[str, Any]] = []
    gov_res: Optional[GussetPlateDesignResult] = None
    gov_dcr = -1.0
    ok_cnt = 0
    ng_cnt = 0
    tot_wt = 0.0

    for mid in (ct.member_ids or []):
        br = snap.braces.get(mid)
        if br is None or br.section is None or br.section.area <= 0:
            continue
        col_o, bm_o, auto_tk, is_x = _find_brace_hosts(snap, br, topo)
        tk_use = auto_tk if tk_cfg == "AUTO" else tk_cfg
        res = design_seismic_brace_connection(
            brace=br, params=design_params, cfg=cfg,
            col=None if tk_use == "CHEVRON" else col_o,
            beam=None if tk_use == "COL_ONLY" else bm_o,
            topology_kind=tk_use, is_x_brace=is_x,
        )
        res.is_custom_override = True
        tot_wt += float(res.weight_steel_kg or 0.0)
        if res.is_ok:
            ok_cnt += 1
        else:
            ng_cnt += 1
        if float(res.max_dcr) > gov_dcr or gov_res is None:
            gov_dcr = float(res.max_dcr)
            gov_res = res

        member_rows.append({
            "brace_name": br.name,
            "brace_label": br.label or br.name,
            "story": br.story or "",
            "section": br.section_name or "",
            "topology": tk_use,
            "T_kN": round(float(res.t_demand_kN), 1),
            "C_kN": round(float(res.c_demand_kN), 1),
            "t_g_mm": round(float(res.gusset_thickness_mm), 1),
            "max_dcr": round(float(res.max_dcr), 3),
            "governing_check": res.governing_check,
            "is_ok": bool(res.is_ok),
            "weight_kg": round(float(res.weight_steel_kg), 1),
        })

    checked_n = len(member_rows)
    is_locked = (str(ct.mode or "CHECK").upper() == "AS_SPECIFIED")
    all_ok_real = (checked_n > 0 and ng_cnt == 0)
    audit = {
        "checked_count": checked_n,
        "ok_count": ok_cnt,
        "ng_count": ng_cnt,
        "max_dcr": round(max(0.0, gov_dcr), 3),
        "is_ok": True if (is_locked and checked_n > 0) else all_ok_real,
        "real_is_ok": all_ok_real,
        "mode": ct.mode,
        "governing_check": gov_res.governing_check if gov_res else "-",
        "weight_kg_avg": round(tot_wt / max(1, checked_n), 1),
        "weight_kg_total": round(tot_wt, 1),
    }
    ct.spec = dict(sp)
    ct.audit_summary = dict(audit)

    vd = gov_res.to_dict() if gov_res else None
    if vd is not None:
        vd["detail_style"] = str(sp.get("detail_style", "AUTO") or "AUTO")
        vd["type_id"] = ct.type_id
        vd["member_count"] = checked_n

    return {
        "type_id": ct.type_id,
        "mode": ct.mode,
        "spec": sp,
        "audit": audit,
        "members": member_rows,
        "governing_result": vd,
    }


def apply_custom_bracing_to_summary(
    snap: StructuralModelSnapshot,
    design_params: DesignParameters,
    registry: CustomTypeRegistry,
    existing_summary: Optional[BracingProjectSummary] = None,
) -> Tuple[BracingProjectSummary, Dict[str, Any]]:
    """
    تزریق تمام تیپ‌های دستی BRACING_GUSSET به BracingProjectSummary پروژه:
      • مهاربندهای منتسب‌شده به تیپ دستی از تیپ‌های خودکار جدا شده و در BracingTypeGroup اختصاصی قرار می‌گیرند.
      • کل خروجی‌های Word (OMML)، Excel (BOM)، AutoCAD DXF (S-12)، Nesting CNC، IFC4 و Tekla بلافاصله آن را می‌بینند!
    """
    custom_list = [
        ct for ct in registry.types.values()
        if ct.category == "BRACING_GUSSET" and (ct.member_ids or [])
    ]
    if existing_summary is None:
        summ = run_bracing_typification(snap, design_params, story_filter="ALL")
    else:
        summ = existing_summary

    if not custom_list:
        return summ, {"applied_custom_types": [], "custom_braces_count": 0}

    topo = detect_all_braced_topologies(snap, story_filter="ALL")
    custom_brace_ids = {mid for ct in custom_list for mid in (ct.member_ids or [])}

    # ۱) حذف اعضای منتسب‌شده به تیپ‌های دستی از گروه‌های قبلی (و حذف گروه‌های دستی قدیمی یا خالی)
    kept_groups: List[BracingTypeGroup] = []
    for grp in (summ.types or []):
        if grp.is_custom_override and grp.type_id in registry.types:
            continue
        rem_recs = [m for m in (grp.member_records or []) if m.get("brace_name") not in custom_brace_ids]
        if not rem_recs:
            continue
        grp.member_records = rem_recs
        grp.member_count = len(rem_recs)
        st_cnt: Dict[str, int] = {}
        for m in rem_recs:
            st_k = str(m.get("story", ""))
            st_cnt[st_k] = st_cnt.get(st_k, 0) + 1
        grp.story_counts = st_cnt
        grp.stories = sorted(st_cnt.keys())
        kept_groups.append(grp)

    # ۲) ساخت BracingTypeGroup برای هر تیپ دستی
    applied_tids: List[str] = []
    custom_braces_applied = 0

    for ct in custom_list:
        ev = evaluate_custom_bracing_type(snap, design_params, ct)
        sp = ev["spec"]
        cfg = _spec_to_config(sp, use_overrides=True)
        tk_cfg = str(sp.get("topology_kind", "AUTO") or "AUTO").upper()

        valid_mids = [
            mid for mid in (ct.member_ids or [])
            if mid in snap.braces and snap.braces[mid].section is not None and snap.braces[mid].section.area > 0
        ]
        if not valid_mids:
            continue

        # یافتن مهاربند بحرانی برای design_result شاخص تیپ
        gov_br = snap.braces[valid_mids[0]]
        gov_col, gov_bm, gov_tk, gov_x = _find_brace_hosts(snap, gov_br, topo)
        best_p = -1.0
        for mid in valid_mids:
            br = snap.braces[mid]
            dm = compute_brace_connection_demands(br, cfg, design_params)
            if float(dm["P_gov_kN"]) > best_p:
                best_p = float(dm["P_gov_kN"])
                gov_br = br
                gov_col, gov_bm, gov_tk, gov_x = _find_brace_hosts(snap, br, topo)

        tk_final = gov_tk if tk_cfg == "AUTO" else tk_cfg
        res = design_seismic_brace_connection(
            brace=gov_br, params=design_params, cfg=cfg,
            col=None if tk_final == "CHEVRON" else gov_col,
            beam=None if tk_final == "COL_ONLY" else gov_bm,
            topology_kind=tk_final, is_x_brace=gov_x,
        )
        res.is_custom_override = True
        if str(ct.mode or "CHECK").upper() == "AS_SPECIFIED":
            res.notes.insert(0, f"🔒 تیپ دستی مصوب نقشه ({ct.type_id} — AS_SPECIFIED) جهت تولید مستقیم DXF و Tekla.")

        # ساخت رکوردهای اعضای تیپ (هر انتها برای تطابق با کل شمارش اتصالات گاست)
        m_recs: List[Dict[str, Any]] = []
        st_cnt: Dict[str, int] = {}
        cn_by_br: Dict[str, List[Dict[str, Any]]] = {}
        for cn in (topo.get("corner_nodes") or []):
            cn_by_br.setdefault(cn.get("brace_name", ""), []).append(cn)

        for mid in valid_mids:
            br = snap.braces[mid]
            summ.brace_to_type_id[mid] = ct.type_id
            custom_braces_applied += 1
            nodes_b = cn_by_br.get(mid) or [{
                "brace_name": br.name, "brace_label": br.label, "end_tag": "I",
                "story": br.story, "col_name": "", "col_label": "", "beam_name": "", "beam_label": "",
                "coord_xyz_m": [round(br.coord_i[0], 3), round(br.coord_i[1], 3), round(br.coord_i[2], 3)],
            }]
            for nd in nodes_b:
                st = str(nd.get("story", br.story or ""))
                st_cnt[st] = st_cnt.get(st, 0) + 1
                m_recs.append({
                    "brace_name": br.name,
                    "brace_label": br.label or br.name,
                    "end_tag": nd.get("end_tag", "I"),
                    "story": st,
                    "col_name": nd.get("col_name", ""),
                    "col_label": nd.get("col_label", ""),
                    "beam_name": nd.get("beam_name", ""),
                    "beam_label": nd.get("beam_label", ""),
                    "coord_xyz_m": nd.get("coord_xyz_m", [0.0, 0.0, 0.0]),
                    "dcr": res.max_dcr,
                    "is_ok": True if str(ct.mode).upper() == "AS_SPECIFIED" else res.is_ok,
                })

        kept_groups.insert(0, BracingTypeGroup(
            type_id=ct.type_id,
            topology_kind=tk_final,
            brace_section=gov_br.section_name,
            conn_method=res.conn_method,
            seismic_system=res.seismic_system,
            angle_band_deg=int(round(float(gov_br.angle_deg_vertical or 45.0) / 10.0) * 10),
            stories=sorted(st_cnt.keys()),
            story_counts=st_cnt,
            member_records=m_recs,
            member_count=len(m_recs),
            is_custom_override=True,
            design_result=res,
            governing_brace_name=gov_br.name,
            governing_col_name=gov_col.name if gov_col else "",
            governing_beam_name=gov_bm.name if gov_bm else "",
            custom_overrides=dict(sp),
        ))
        applied_tids.append(ct.type_id)

    summ.types = kept_groups
    summ.recompute_totals()
    return summ, {
        "applied_custom_types": applied_tids,
        "custom_braces_count": custom_braces_applied,
        "total_types": len(summ.types),
        "total_connections": summ.total_connections,
    }
