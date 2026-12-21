# -*- coding: utf-8 -*-
"""
grouping/column_splice_typifier.py
اسکنر دقیق گراف فضایی ستون‌های مدل ETABS (بدون خطای رُند کردن سطلی)، تشخیص خودکار ستون‌های لرزه‌ای در برابر
ستون‌های صرفاً ثقلی، محاسبه ارتفاع آزاد واقعی Hc از عمق تیرهای متصل، تشخیص چرخش ۹۰ درجه و انتقال CFT→Steel،
و تیپ‌بندی کارگاهی حرفه‌ای (CS-1..CS-N) با قابلیت ویرایش تکی هر تیپ.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, asdict
from typing import Any, Dict, List, Optional, Set, Tuple

from config.project_config import DesignParameters
from core.models import ColumnData, StructuralModelSnapshot
from design.column_splice import (
    ColumnSpliceDesignResult,
    ColumnSpliceParams,
    design_single_column_splice,
    extract_column_splice_demands,
)


@dataclass
class ColumnSpliceTypeGroup:
    type_id: str
    bot_section: str
    top_section: str
    shape_family: str
    is_cft: bool
    is_gravity_only: bool = False
    is_rotated_90: bool = False
    splice_reason: str = "SECTION_CHANGE"
    stories: List[str] = field(default_factory=list)
    story_counts: Dict[str, int] = field(default_factory=dict)
    member_records: List[Dict[str, Any]] = field(default_factory=list)
    member_count: int = 0
    is_custom_override: bool = False
    design_result: Optional[ColumnSpliceDesignResult] = None
    envelope_demands: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "type_id": self.type_id,
            "bot_section": self.bot_section,
            "top_section": self.top_section,
            "shape_family": self.shape_family,
            "is_cft": self.is_cft,
            "is_gravity_only": self.is_gravity_only,
            "is_rotated_90": self.is_rotated_90,
            "splice_reason": self.splice_reason,
            "stories": list(self.stories),
            "story_counts": dict(self.story_counts),
            "member_records": list(self.member_records),
            "member_count": self.member_count,
            "is_custom_override": self.is_custom_override,
            "design_result": self.design_result.to_dict() if self.design_result else None,
        }


@dataclass
class ColumnSpliceProjectSummary:
    params: ColumnSpliceParams
    story_filter: str = "ALL"
    types: List[ColumnSpliceTypeGroup] = field(default_factory=list)
    total_splices: int = 0
    total_section_changes: int = 0
    total_periodic_12m: int = 0
    total_taper_1_6: int = 0
    total_cft_to_steel: int = 0
    total_gravity_only: int = 0
    total_ok: int = 0
    total_ng: int = 0
    total_bolts: int = 0
    total_steel_weight_kg: float = 0.0

    def recompute_totals(self) -> None:
        self.total_splices = sum(g.member_count for g in self.types)
        self.total_section_changes = sum(g.member_count for g in self.types if g.splice_reason == "SECTION_CHANGE")
        self.total_periodic_12m = sum(g.member_count for g in self.types if g.splice_reason == "STOCK_12M")
        self.total_taper_1_6 = 0
        self.total_cft_to_steel = 0
        self.total_gravity_only = 0
        self.total_ok = 0
        self.total_ng = 0
        self.total_bolts = 0
        self.total_steel_weight_kg = 0.0
        for g in self.types:
            r = g.design_result
            if r is None:
                continue
            if r.is_ok:
                self.total_ok += g.member_count
            else:
                self.total_ng += g.member_count
            if r.has_taper_1_6:
                self.total_taper_1_6 += g.member_count
            if r.is_cft_to_steel:
                self.total_cft_to_steel += g.member_count
            if r.is_gravity_only:
                self.total_gravity_only += g.member_count
            self.total_bolts += r.total_bolts_per_splice * g.member_count
            self.total_steel_weight_kg += r.weight_steel_kg * g.member_count

    def to_dict(self) -> Dict[str, Any]:
        return {
            "params": asdict(self.params),
            "story_filter": self.story_filter,
            "total_types": len(self.types),
            "total_splices": self.total_splices,
            "total_section_changes": self.total_section_changes,
            "total_periodic_12m": self.total_periodic_12m,
            "total_taper_1_6": self.total_taper_1_6,
            "total_cft_to_steel": self.total_cft_to_steel,
            "total_gravity_only": self.total_gravity_only,
            "total_ok": self.total_ok,
            "total_ng": self.total_ng,
            "total_bolts": self.total_bolts,
            "total_steel_weight_kg": round(self.total_steel_weight_kg, 1),
            "types": [t.to_dict() for t in self.types],
        }


def _build_column_topology_index(snap: StructuralModelSnapshot) -> Tuple[Set[str], Dict[str, float]]:
    """
    تشخیص سریع (O(N) با Spatial Hash 1m) ستون‌های باربر جانبی (LFRS) در برابر ستون‌های صرفاً ثقلی،
    و استخراج بیشینه عمق تیر متصل به انتهای بالای هر ستون برای محاسبه ارتفاع آزاد دقیق Hc!
    """
    lfrs_cols: Set[str] = set()
    max_beam_d_by_col: Dict[str, float] = {}

    # ایندکس فضایی دو سر ستون‌ها در سلول‌های ۱ متری برای جلوگیری از O(N^2)
    cell_cols: Dict[Tuple[int, int, int], List[Tuple[str, float, float, float, float]]] = {}
    for c in snap.columns.values():
        p_bot = c.coord_i if c.coord_i[2] <= c.coord_j[2] else c.coord_j
        p_top = c.coord_j if c.coord_i[2] <= c.coord_j[2] else c.coord_i
        for px, py, pz, is_top in (
            (p_bot[0], p_bot[1], p_bot[2], 0.0),
            (p_top[0], p_top[1], p_top[2], 1.0),
        ):
            gx, gy, gz = int(math.floor(px)), int(math.floor(py)), int(math.floor(pz))
            cell_cols.setdefault((gx, gy, gz), []).append((c.name, px, py, pz, is_top))

    def _visit_endpoint(ex: float, ey: float, ez: float, is_lfrs_elem: bool, beam_d_m: float) -> None:
        gx, gy, gz = int(math.floor(ex)), int(math.floor(ey)), int(math.floor(ez))
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for dz in (-1, 0, 1):
                    for cname, px, py, pz, is_top in cell_cols.get((gx + dx, gy + dy, gz + dz), ()):
                        if abs(pz - ez) <= 0.45 and ((px - ex) ** 2 + (py - ey) ** 2) <= 0.45 ** 2:
                            if is_lfrs_elem:
                                lfrs_cols.add(cname)
                            if beam_d_m > 0.0 and is_top > 0.5:
                                if beam_d_m > max_beam_d_by_col.get(cname, 0.0):
                                    max_beam_d_by_col[cname] = beam_d_m

    for bm in snap.beams.values():
        is_fixed = (str(bm.pin_status or "").upper() != "PINNED")
        d_m = float(bm.section.d) if (bm.section and bm.section.d > 0) else 0.45
        _visit_endpoint(bm.coord_i[0], bm.coord_i[1], bm.coord_i[2], is_fixed, d_m)
        _visit_endpoint(bm.coord_j[0], bm.coord_j[1], bm.coord_j[2], is_fixed, d_m)

    for br in snap.braces.values():
        _visit_endpoint(br.coord_i[0], br.coord_i[1], br.coord_i[2], True, 0.0)
        _visit_endpoint(br.coord_j[0], br.coord_j[1], br.coord_j[2], True, 0.0)

    return lfrs_cols, max_beam_d_by_col


def find_column_splice_locations(
    snap: StructuralModelSnapshot,
    include_periodic_12m: bool = False,
    stock_length_m: float = 12.0,
    story_filter: str = "ALL",
    xy_tol_m: float = 0.25,
    z_tol_m: float = 0.30,
) -> List[Tuple[ColumnData, ColumnData, str]]:
    """
    اسکنر دقیق مبتنی بر گراف اتصال فضایی (Exact Euclidean Endpoint Matching — صفر خطای مرزی رُند کردن):
      • هر ستون را از طریق اتصال دقیق سر بالایی (coord_top) به پای ستون بالایی (coord_bot) زنجیره‌سازی می‌کند.
      • هم تغییر مقطع (SECTION_CHANGE) و هم شاخه‌بندی دوره‌ای ۱۲ متری (STOCK_12M) را ردیابی می‌کند.
    """
    _SKIP_SECS = ("RIGID", "DUMMY", "NONE", "NULL", "B0", "WALL", "LINK")
    valid_cols: List[ColumnData] = []
    for col in snap.columns.values():
        if col.section is None or not col.section.is_valid_geometry:
            continue
        sn = (col.section_name or "").upper().strip()
        if sn in _SKIP_SECS or sn.startswith("RIGID"):
            continue
        if abs(col.coord_j[0] - col.coord_i[0]) > 0.35 or abs(col.coord_j[1] - col.coord_i[1]) > 0.35:
            continue
        valid_cols.append(col)

    # ایندکس فضایی پای ستون‌ها (bottom endpoints) در شبکه 1m
    bot_grid: Dict[Tuple[int, int, int], List[Tuple[ColumnData, float, float, float]]] = {}
    for c in valid_cols:
        pb = c.coord_i if c.coord_i[2] <= c.coord_j[2] else c.coord_j
        gx, gy, gz = int(math.floor(pb[0])), int(math.floor(pb[1])), int(math.floor(pb[2]))
        bot_grid.setdefault((gx, gy, gz), []).append((c, pb[0], pb[1], pb[2]))

    next_above: Dict[str, ColumnData] = {}
    has_below: Set[str] = set()
    xy2 = xy_tol_m * xy_tol_m

    for c_bot in valid_cols:
        pt = c_bot.coord_j if c_bot.coord_j[2] >= c_bot.coord_i[2] else c_bot.coord_i
        gx, gy, gz = int(math.floor(pt[0])), int(math.floor(pt[1])), int(math.floor(pt[2]))
        best_c: Optional[ColumnData] = None
        best_d2 = 1e9
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for dz in (-1, 0, 1):
                    for c_top, bx, by, bz in bot_grid.get((gx + dx, gy + dy, gz + dz), ()):
                        if c_top.name == c_bot.name:
                            continue
                        if abs(bz - pt[2]) <= z_tol_m:
                            d2 = (bx - pt[0]) ** 2 + (by - pt[1]) ** 2
                            if d2 <= xy2 and d2 < best_d2:
                                best_d2 = d2
                                best_c = c_top
        if best_c is not None:
            next_above[c_bot.name] = best_c
            has_below.add(best_c.name)

    # استخراج ریشه‌های هر شاخه ستون و پیمایش از پایین به بالا
    roots = [c for c in valid_cols if c.name not in has_below]
    roots.sort(key=lambda c: (round(min(c.coord_i[2], c.coord_j[2]), 2), c.label))

    sf = str(story_filter or "ALL").strip().upper()
    out: List[Tuple[ColumnData, ColumnData, str]] = []
    max_stock = max(6.0, float(stock_length_m or 12.0))
    visited: Set[str] = set()

    for r_col in roots:
        chain: List[ColumnData] = []
        cur: Optional[ColumnData] = r_col
        while cur is not None and cur.name not in visited:
            visited.add(cur.name)
            chain.append(cur)
            cur = next_above.get(cur.name)

        run_len = 0.0
        for i in range(len(chain) - 1):
            c_bot = chain[i]
            c_top = chain[i + 1]
            run_len += abs(c_bot.coord_j[2] - c_bot.coord_i[2])
            reason = ""
            if c_bot.section_name != c_top.section_name:
                reason = "SECTION_CHANGE"
                run_len = 0.0
            elif include_periodic_12m and (run_len + abs(c_top.coord_j[2] - c_top.coord_i[2])) > max_stock + 0.15:
                reason = "STOCK_12M"
                run_len = 0.0

            if reason:
                if sf not in ("", "ALL") and (c_top.story or "").upper() != sf and (c_bot.story or "").upper() != sf:
                    continue
                out.append((c_bot, c_top, reason))

    return out


def run_column_splice_typification(
    snap: StructuralModelSnapshot,
    design_params: DesignParameters,
    cs_params: Optional[ColumnSpliceParams] = None,
    story_filter: str = "ALL",
) -> ColumnSpliceProjectSummary:
    csp = cs_params or ColumnSpliceParams()
    locs = find_column_splice_locations(
        snap,
        include_periodic_12m=csp.include_periodic_12m,
        stock_length_m=csp.stock_length_m,
        story_filter=story_filter,
    )
    summary = ColumnSpliceProjectSummary(params=csp, story_filter=story_filter)
    if not locs:
        return summary

    lfrs_cols, max_beam_d_by_col = _build_column_topology_index(snap)

    # گروه‌بندی حرفه‌ای بر اساس: (مقطع پایین، مقطع بالا، دلیل وصله، چرخش ۹۰ درجه، ثقلی/لرزه‌ای)
    groups_map: Dict[Tuple[str, str, str, bool, bool], List[Tuple[ColumnData, ColumnData, Dict[str, Any]]]] = {}
    for c_bot, c_top, reason in locs:
        is_grav = (c_top.name not in lfrs_cols) and (c_bot.name not in lfrs_cols)
        ang_diff = abs((float(getattr(c_bot, "local_angle_deg", 0.0) or 0.0) - float(getattr(c_top, "local_angle_deg", 0.0) or 0.0)) % 180.0)
        is_rot90 = (45.0 <= ang_diff <= 135.0)
        h_geom = abs(c_top.coord_j[2] - c_top.coord_i[2])
        d_bm = max_beam_d_by_col.get(c_top.name, 0.0)
        hc_real = max(1.6, h_geom - d_bm) if d_bm > 0.1 else None
        dem = extract_column_splice_demands(
            c_bot, c_top, snap, design_params, csp,
            is_gravity_only=is_grav, clear_height_override_m=hc_real,
        )
        groups_map.setdefault((c_bot.section_name, c_top.section_name, reason, is_rot90, is_grav), []).append((c_bot, c_top, dem))

    ordered_keys = sorted(
        groups_map.keys(),
        key=lambda k: (-len(groups_map[k]), k[2], k[4], k[0], k[1]),
    )

    for idx, (s_bot_name, s_top_name, reason, is_rot90, is_grav) in enumerate(ordered_keys, start=1):
        tid = f"CS-{idx}"
        items = groups_map[(s_bot_name, s_top_name, reason, is_rot90, is_grav)]
        rep_bot, rep_top, _ = items[0]
        sb = rep_bot.section
        st = rep_top.section
        assert sb is not None and st is not None

        gov_bot, gov_top, gov_d = max(items, key=lambda x: (abs(x[2]["Mu_kNm"]), abs(x[2]["Nu_kN"]), abs(x[2]["Vu_kN"])))
        max_nu = max(items, key=lambda x: abs(x[2]["Nu_kN"]))[2]["Nu_kN"]
        max_mu = max(abs(x[2]["Mu_kNm"]) for x in items)
        max_vu = max(abs(x[2]["Vu_kN"]) for x in items)
        any_ecl = any(bool(x[2].get("ecl_governs", False)) for x in items)

        d_b, bf_b = sb.d * 1000.0, (sb.bf if sb.bf > 0 else sb.d) * 1000.0
        tf_b, tw_b = max(6.0, sb.tf * 1000.0), max(6.0, sb.tw * 1000.0)
        d_t, bf_t = st.d * 1000.0, (st.bf if st.bf > 0 else st.d) * 1000.0
        tf_t, tw_t = max(6.0, st.tf * 1000.0), max(6.0, st.tw * 1000.0)
        ang_b = float(getattr(gov_bot, "local_angle_deg", 0.0) or 0.0)
        ang_t = float(getattr(gov_top, "local_angle_deg", 0.0) or 0.0)

        res = design_single_column_splice(
            col_bot_name=gov_bot.name, col_top_name=gov_top.name, col_label=gov_top.label,
            story_bot=gov_bot.story, story_top=gov_top.story,
            bot_section=s_bot_name, top_section=s_top_name, shape_family=st.shape_family,
            d_bot_mm=d_b, bf_bot_mm=bf_b, tf_bot_mm=tf_b, tw_bot_mm=tw_b,
            d_top_mm=d_t, bf_top_mm=bf_t, tf_top_mm=tf_t, tw_top_mm=tw_t,
            Nu_kN=max_nu, Mu_kNm=max_mu, Vu_kN=max_vu, cs_params=csp,
            col_height_m=float(gov_d["H_m"]), clear_height_m=float(gov_d["Hc_m"]),
            fy_col_mpa=float(gov_d["fy_col_mpa"]), ry_col=float(gov_d["ry_col"]),
            gov_combo=str(gov_d["gov_combo"]), demand_source=str(gov_d["source"]),
            is_gravity_only=is_grav, bot_angle_deg=ang_b, top_angle_deg=ang_t,
            ecl_governs=any_ecl,
        )

        st_counts: Dict[str, int] = {}
        m_recs: List[Dict[str, Any]] = []
        for cb, ct, dm in items:
            st_counts[ct.story] = st_counts.get(ct.story, 0) + 1
            x_m = round(0.5 * (ct.coord_i[0] + ct.coord_j[0]), 3)
            y_m = round(0.5 * (ct.coord_i[1] + ct.coord_j[1]), 3)
            z_joint = round(min(ct.coord_i[2], ct.coord_j[2]), 3)
            m_recs.append({
                "col_bot_name": cb.name, "col_top_name": ct.name,
                "label": ct.label, "story_bot": cb.story, "story_top": ct.story,
                "x_m": x_m, "y_m": y_m,
                "z_floor_m": z_joint,
                "z_splice_m": round(z_joint + res.splice_elev_above_floor_mm / 1000.0, 3),
                "Nu_kN": round(float(dm["Nu_kN"]), 1),
                "Mu_kNm": round(float(dm["Mu_kNm"]), 1),
                "Vu_kN": round(float(dm["Vu_kN"]), 1),
                "dcr": round(float(res.max_dcr), 3),
                "is_ok": bool(res.is_ok),
            })

        grp = ColumnSpliceTypeGroup(
            type_id=tid, bot_section=s_bot_name, top_section=s_top_name,
            shape_family=res.shape_family, is_cft=res.is_cft,
            is_gravity_only=is_grav, is_rotated_90=is_rot90,
            splice_reason=reason,
            stories=sorted(st_counts.keys()), story_counts=st_counts,
            member_records=m_recs, member_count=len(items),
            is_custom_override=False, design_result=res,
            envelope_demands={
                "col_bot_name": gov_bot.name, "col_top_name": gov_top.name, "col_label": gov_top.label,
                "story_bot": gov_bot.story, "story_top": gov_top.story, "shape_family": st.shape_family,
                "d_bot_mm": d_b, "bf_bot_mm": bf_b, "tf_bot_mm": tf_b, "tw_bot_mm": tw_b,
                "d_top_mm": d_t, "bf_top_mm": bf_t, "tf_top_mm": tf_t, "tw_top_mm": tw_t,
                "Nu_kN": max_nu, "Mu_kNm": max_mu, "Vu_kN": max_vu,
                "col_height_m": float(gov_d["H_m"]), "clear_height_m": float(gov_d["Hc_m"]),
                "fy_col_mpa": float(gov_d["fy_col_mpa"]), "ry_col": float(gov_d["ry_col"]),
                "gov_combo": str(gov_d["gov_combo"]), "demand_source": str(gov_d["source"]),
                "is_gravity_only": is_grav, "bot_angle_deg": ang_b, "top_angle_deg": ang_t,
                "ecl_governs": any_ecl,
            },
        )
        summary.types.append(grp)

    summary.recompute_totals()
    return summary


def override_column_splice_type(
    summary: ColumnSpliceProjectSummary,
    type_id: str,
    overrides: Optional[Dict[str, Any]] = None,
    reset_to_auto: bool = False,
) -> ColumnSpliceTypeGroup:
    grp = next((g for g in summary.types if g.type_id == type_id), None)
    if grp is None:
        raise ValueError(f"تیپ وصله ستون '{type_id}' یافت نشد.")
    env = grp.envelope_demands
    base_d = asdict(summary.params)
    if not reset_to_auto and overrides:
        for k, v in overrides.items():
            if v is not None and k in ColumnSpliceParams.__dataclass_fields__:
                base_d[k] = v
        fy_v = float(base_d.get("plate_fy_mpa", 240.0) or 240.0)
        base_d["plate_fu_mpa"] = 510.0 if fy_v >= 340.0 else 370.0
    else:
        for k in list(base_d.keys()):
            if k.startswith("override_"):
                base_d[k] = "" if "name" in k else 0

    csp = ColumnSpliceParams.from_dict(base_d)
    new_res = design_single_column_splice(
        col_bot_name=str(env["col_bot_name"]), col_top_name=str(env["col_top_name"]),
        col_label=str(env["col_label"]), story_bot=str(env["story_bot"]), story_top=str(env["story_top"]),
        bot_section=grp.bot_section, top_section=grp.top_section, shape_family=str(env["shape_family"]),
        d_bot_mm=float(env["d_bot_mm"]), bf_bot_mm=float(env["bf_bot_mm"]),
        tf_bot_mm=float(env["tf_bot_mm"]), tw_bot_mm=float(env["tw_bot_mm"]),
        d_top_mm=float(env["d_top_mm"]), bf_top_mm=float(env["bf_top_mm"]),
        tf_top_mm=float(env["tf_top_mm"]), tw_top_mm=float(env["tw_top_mm"]),
        Nu_kN=float(env["Nu_kN"]), Mu_kNm=float(env["Mu_kNm"]), Vu_kN=float(env["Vu_kN"]),
        cs_params=csp, col_height_m=float(env["col_height_m"]), clear_height_m=float(env["clear_height_m"]),
        fy_col_mpa=float(env["fy_col_mpa"]), ry_col=float(env["ry_col"]),
        gov_combo=str(env["gov_combo"]), demand_source=str(env["demand_source"]),
        is_gravity_only=bool(env.get("is_gravity_only", False)),
        bot_angle_deg=float(env.get("bot_angle_deg", 0.0)),
        top_angle_deg=float(env.get("top_angle_deg", 0.0)),
        ecl_governs=bool(env.get("ecl_governs", False)),
    )
    new_res.is_custom_override = (not reset_to_auto)
    grp.design_result = new_res
    grp.is_custom_override = (not reset_to_auto)
    for m in grp.member_records:
        m["dcr"] = round(float(new_res.max_dcr), 3)
        m["is_ok"] = bool(new_res.is_ok)
        m["z_splice_m"] = round(float(m["z_floor_m"]) + new_res.splice_elev_above_floor_mm / 1000.0, 3)
    summary.recompute_totals()
    return grp
