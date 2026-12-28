# -*- coding: utf-8 -*-
"""
grouping/bracing_typifier.py
فاز ۸-۱: تیپ‌بندی هوشمند و جامع اتصالات مهاربندهای پروژه (BR-1, BR-2, ...):
  • پوشش هر ۵ توپولوژی (CORNER / CHEVRON_INV_V / CHEVRON_V / X_CENTER / EBF_LINK)
  • گروه‌بندی مهندسی بر اساس (نوع توپولوژی، مقطع مهاربند، روش اجرا، بازه زاویه)
  • طراحی پوش بحرانی هر تیپ با موتور لرزه‌ای design/bracing.py + قابلیت ویرایش دستی تک‌تیپ
  • اجرای همزمان کنترل تیرهای شورون ۷/۸، وصله وسط ضربدری X، تیر پیوند EBF و تعادل ۳۰–۷۰٪ محورها
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field, asdict
from typing import Any, Dict, List, Optional, Tuple

from config.project_config import DesignParameters
from core.models import BraceData, StructuralModelSnapshot
from design.bracing import (
    BracingDesignConfig,
    CBFChevronResult,
    EBFLinkDesignResult,
    GussetPlateDesignResult,
    XBraceSpliceResult,
    check_brace_seismic_member,
    compute_brace_connection_demands,
    design_cbf_chevron_beam,
    design_ebf_link,
    design_seismic_brace_connection,
    design_x_brace_center_splice,
    detect_all_braced_topologies,
)


@dataclass
class BracingTypeGroup:
    """یک تیپ نهایی اتصال مهاربند و ورق گاست (پوش مجموعه مهاربندهای همسان)."""
    type_id: str
    topology_kind: str                           # "CORNER" | "CHEVRON" | "BEAM_ONLY" | "COL_ONLY"
    brace_section: str
    conn_method: str                             # "WELDED" | "BOLTED" | "HYBRID"
    seismic_system: str = "SCBF"
    angle_band_deg: int = 45
    stories: List[str] = field(default_factory=list)
    story_counts: Dict[str, int] = field(default_factory=dict)
    member_records: List[Dict[str, Any]] = field(default_factory=list)
    member_count: int = 0
    is_custom_override: bool = False
    design_result: Optional[GussetPlateDesignResult] = None
    governing_brace_name: str = ""
    governing_col_name: str = ""
    governing_beam_name: str = ""
    custom_overrides: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "type_id": self.type_id,
            "topology_kind": self.topology_kind,
            "brace_section": self.brace_section,
            "conn_method": self.conn_method,
            "seismic_system": self.seismic_system,
            "angle_band_deg": self.angle_band_deg,
            "stories": list(self.stories),
            "story_counts": dict(self.story_counts),
            "member_records": list(self.member_records),
            "member_count": self.member_count,
            "is_custom_override": self.is_custom_override,
            "governing_brace_name": self.governing_brace_name,
            "design_result": self.design_result.to_dict() if self.design_result else None,
        }


@dataclass
class BracingProjectSummary:
    """خلاصه جامع طراحی و تیپ‌بندی کل مهاربندهای پروژه (آماده برای UI، 3D، Word، Excel، DXF و Tekla)."""
    config: BracingDesignConfig = field(default_factory=BracingDesignConfig)
    story_filter: str = "ALL"
    types: List[BracingTypeGroup] = field(default_factory=list)
    chevron_beams: List[CBFChevronResult] = field(default_factory=list)
    ebf_links: List[EBFLinkDesignResult] = field(default_factory=list)
    x_splices: List[XBraceSpliceResult] = field(default_factory=list)
    axis_balance: List[Dict[str, Any]] = field(default_factory=list)
    member_audits: List[Dict[str, Any]] = field(default_factory=list)
    brace_to_type_id: Dict[str, str] = field(default_factory=dict)

    total_braces: int = 0
    total_connections: int = 0
    total_ok: int = 0
    total_ng: int = 0
    total_bolts: int = 0
    total_steel_weight_kg: float = 0.0
    total_x_intersections: int = 0
    total_chevron_beams: int = 0
    total_ebf_links: int = 0

    def recompute_totals(self) -> None:
        self.total_connections = sum(g.member_count for g in self.types)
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
            self.total_bolts += int(r.total_bolts_per_conn or 0) * g.member_count
            self.total_steel_weight_kg += float(r.weight_steel_kg or 0.0) * g.member_count
        for xs in self.x_splices:
            self.total_steel_weight_kg += float(xs.weight_steel_kg or 0.0)
        self.total_x_intersections = len(self.x_splices)
        self.total_chevron_beams = len(self.chevron_beams)
        self.total_ebf_links = len(self.ebf_links)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "config": self.config.to_dict(),
            "story_filter": self.story_filter,
            "total_braces": self.total_braces,
            "total_types": len(self.types),
            "total_connections": self.total_connections,
            "total_ok": self.total_ok,
            "total_ng": self.total_ng,
            "total_bolts": self.total_bolts,
            "total_steel_weight_kg": round(self.total_steel_weight_kg, 1),
            "total_x_intersections": self.total_x_intersections,
            "total_chevron_beams": self.total_chevron_beams,
            "total_ebf_links": self.total_ebf_links,
            "types": [t.to_dict() for t in self.types],
            "chevron_beams": [c.to_dict() for c in self.chevron_beams],
            "ebf_links": [e.to_dict() for e in self.ebf_links],
            "x_splices": [x.to_dict() for x in self.x_splices],
            "axis_balance": list(self.axis_balance),
            "member_audits": list(self.member_audits[:200]),
        }


def run_bracing_typification(
    snap: StructuralModelSnapshot,
    design_params: DesignParameters,
    config: Optional[BracingDesignConfig] = None,
    story_filter: str = "ALL",
) -> BracingProjectSummary:
    """اجرای جامع تحلیل توپولوژی، کنترل اعضا، طراحی گاست‌ها و تیپ‌بندی کل مهاربندهای مدل."""
    cfg = config or BracingDesignConfig(
        plate_steel="ST52" if float(design_params.plate_fy_mpa or 240.0) >= 320.0 else "ST37"
    )
    sf = str(story_filter or "ALL").strip().upper()
    topo = detect_all_braced_topologies(snap, story_filter=sf)
    x_set = set(topo["x_brace_names"])

    valid_braces = [
        b for b in (snap.braces or {}).values()
        if b.section is not None and b.section.area > 0
        and (sf in ("", "ALL") or (b.story or "").upper() == sf)
    ]

    # ۱) ممیزی اعضا (یک‌بار به ازای هر مهاربند معتبر)
    member_audits: List[Dict[str, Any]] = []
    chevron_br_names = set()
    for ch in topo["chevron_nodes"]:
        chevron_br_names.update(ch.brace_names)
    for br in valid_braces:
        ma = check_brace_seismic_member(
            br, cfg, design_params,
            is_chevron=(br.name in chevron_br_names),
            is_x_brace=(br.name in x_set),
        )
        member_audits.append({
            "brace_name": br.name, "brace_label": br.label, "story": br.story,
            "section_name": br.section_name, "ry": ma["ry"], "kl_over_r": ma["kl_over_r"],
            "charpy_required": ma["charpy_required"], "is_ok": ma["is_ok"],
            "stitch_note": ma["stitch_info"].get("note", "") if ma.get("stitch_info", {}).get("needed") else "-",
            "failed_checks": [c.name for c in ma.get("checks", []) if not c.is_ok],
        })

    # ۲) طراحی تیرهای شورون (۷ و ۸)
    chevron_results: List[CBFChevronResult] = []
    seen_ch_bm = set()
    for nd in topo["chevron_nodes"]:
        bm = snap.beams.get(nd.beam_name)
        if bm is None or bm.section is None or not bm.section.is_valid_geometry or bm.name in seen_ch_bm:
            continue
        br0 = next((snap.braces[bn] for bn in nd.brace_names if bn in snap.braces and snap.braces[bn].section and snap.braces[bn].section.area > 0), None)
        if br0 is None:
            continue
        seen_ch_bm.add(bm.name)
        try:
            chevron_results.append(design_cbf_chevron_beam(
                bm, br0, design_params, k_brace=cfg.k_brace,
                brace_is_inverted_v=(nd.pattern_type == "CBF_CHEVRON"),
                seismic_system=cfg.seismic_system, omega_0=cfg.omega_0,
            ))
        except Exception:
            pass

    # ۳) طراحی تیر پیوندهای EBF تشخیص‌داده‌شده
    ebf_results: List[EBFLinkDesignResult] = []
    seen_ebf_bm = set()
    for nd in topo["ebf_candidates"]:
        bm = snap.beams.get(nd.beam_name)
        if bm is None or bm.section is None or not bm.section.is_valid_geometry or bm.name in seen_ebf_bm:
            continue
        seen_ebf_bm.add(bm.name)
        e_m = nd.link_length_e_m if nd.link_length_e_m > 0.2 else max(0.6, min(1.5, 0.25 * (bm.length_real or 4.0)))
        mat_bm = bm.material or snap.columns[next(iter(snap.columns))].material if snap.columns else None
        from core.models import MaterialProps
        if mat_bm is None:
            mat_bm = MaterialProps(name="ST37", fy=240_000.0, fu=370_000.0)
        try:
            ebf_results.append(design_ebf_link(
                link_name=f"{bm.label} ({bm.story})", sec=bm.section, mat=mat_bm,
                link_length_e_m=e_m, params=design_params,
                vu_analysis_kN=abs(bm.vu_envelope) if hasattr(bm, "vu_envelope") else 0.0,
            ))
        except Exception:
            pass

    # ۴) طراحی وصله وسط مهاربندهای ضربدری X
    x_splices: List[XBraceSpliceResult] = []
    for xi in topo["x_intersections"]:
        br0 = next((snap.braces[bn] for bn in xi["brace_names"] if bn in snap.braces and snap.braces[bn].section and snap.braces[bn].section.area > 0), None)
        if br0 is None:
            continue
        try:
            x_splices.append(design_x_brace_center_splice(br0, design_params, cfg, brace_labels=xi.get("brace_labels")))
        except Exception:
            pass

    # ۵) گروه‌بندی و تیپ‌بندی اتصالات گاست (گوشه + شورون)
    buckets: Dict[Tuple[str, str, int], List[Dict[str, Any]]] = {}
    for cn in topo["corner_nodes"]:
        br = snap.braces.get(cn["brace_name"])
        if br is None or br.section is None or br.section.area <= 0:
            continue
        ang_band = int(round(float(br.angle_deg_vertical or 45.0) / 10.0) * 10)
        t_kind = "CHEVRON" if (br.name in chevron_br_names and cn["topology_kind"] == "BEAM_ONLY") else cn["topology_kind"]
        buckets.setdefault((t_kind, br.section_name, ang_band), []).append(cn)

    # اگر مهاربندی در مدل هست که هیچ گره تیر/ستون پیدا نکرده، باز هم در تیپ‌بندی لحاظ شود
    covered_brs = {cn["brace_name"] for cn in topo["corner_nodes"]}
    for br in valid_braces:
        if br.name not in covered_brs:
            ang_band = int(round(float(br.angle_deg_vertical or 45.0) / 10.0) * 10)
            buckets.setdefault(("CORNER", br.section_name, ang_band), []).append({
                "brace_name": br.name, "brace_label": br.label, "end_tag": "I",
                "story": br.story, "point": br.point_i,
                "coord_xyz_m": [round(br.coord_i[0], 3), round(br.coord_i[1], 3), round(br.coord_i[2], 3)],
                "col_name": "", "col_label": "", "col_section": "",
                "beam_name": "", "beam_label": "", "beam_section": "",
                "is_x_brace": br.name in x_set, "topology_kind": "CORNER",
            })

    # مرتب‌سازی تیپ‌ها از پرتعدادترین / سنگین‌ترین به سبک‌ترین
    sorted_keys = sorted(buckets.keys(), key=lambda k: (-len(buckets[k]), k[0], k[1]))
    groups: List[BracingTypeGroup] = []
    brace_to_tid: Dict[str, str] = {}

    for idx, (t_kind, sec_name, ang_band) in enumerate(sorted_keys, start=1):
        recs = buckets[(t_kind, sec_name, ang_band)]
        tid = f"BR-{idx}"

        # انتخاب عضو بحرانی (بیشترین تقاضای طراحی)
        best_rec = recs[0]
        best_p = -1.0
        for r_item in recs:
            br = snap.braces[r_item["brace_name"]]
            dm = compute_brace_connection_demands(br, cfg, design_params, is_x_brace=bool(r_item.get("is_x_brace")))
            if float(dm["P_gov_kN"]) > best_p:
                best_p = float(dm["P_gov_kN"])
                best_rec = r_item

        gov_br = snap.braces[best_rec["brace_name"]]
        gov_col = snap.columns.get(best_rec.get("col_name", ""))
        gov_bm = snap.beams.get(best_rec.get("beam_name", ""))
        res = design_seismic_brace_connection(
            brace=gov_br, params=design_params, cfg=cfg,
            col=gov_col, beam=gov_bm, topology_kind=t_kind,
            is_x_brace=bool(best_rec.get("is_x_brace")),
        )

        st_counts: Dict[str, int] = {}
        m_recs: List[Dict[str, Any]] = []
        for r_item in recs:
            st = str(r_item.get("story", ""))
            st_counts[st] = st_counts.get(st, 0) + 1
            brace_to_tid[r_item["brace_name"]] = tid
            m_recs.append({
                "brace_name": r_item["brace_name"],
                "brace_label": r_item["brace_label"],
                "end_tag": r_item.get("end_tag", "I"),
                "story": st,
                "col_name": r_item.get("col_name", ""),
                "col_label": r_item.get("col_label", ""),
                "beam_name": r_item.get("beam_name", ""),
                "beam_label": r_item.get("beam_label", ""),
                "coord_xyz_m": r_item.get("coord_xyz_m", [0.0, 0.0, 0.0]),
                "dcr": res.max_dcr,
                "is_ok": res.is_ok,
            })

        groups.append(BracingTypeGroup(
            type_id=tid, topology_kind=t_kind, brace_section=sec_name,
            conn_method=res.conn_method, seismic_system=res.seismic_system,
            angle_band_deg=ang_band, stories=sorted(st_counts.keys()),
            story_counts=st_counts, member_records=m_recs, member_count=len(m_recs),
            is_custom_override=False, design_result=res,
            governing_brace_name=gov_br.name,
            governing_col_name=gov_col.name if gov_col else "",
            governing_beam_name=gov_bm.name if gov_bm else "",
        ))

    summary = BracingProjectSummary(
        config=cfg,
        story_filter=sf,
        types=groups,
        chevron_beams=chevron_results,
        ebf_links=ebf_results,
        x_splices=x_splices,
        axis_balance=topo["axis_balance"],
        member_audits=member_audits,
        brace_to_type_id=brace_to_tid,
        total_braces=len(valid_braces),
    )
    summary.recompute_totals()
    return summary


def override_bracing_type(
    snap: StructuralModelSnapshot,
    design_params: DesignParameters,
    summary: BracingProjectSummary,
    type_id: str,
    overrides: Dict[str, Any],
) -> BracingTypeGroup:
    """بازنویسی دستی ابعاد/جوش/پیچ یک تیپ مهاربند (BR-k) و بازمحاسبه لحظه‌ای کنترل‌ها و وزن کل پروژه."""
    grp = next((g for g in summary.types if g.type_id == type_id), None)
    if grp is None:
        raise KeyError(f"تیپ مهاربند «{type_id}» یافت نشد.")
    br = snap.braces.get(grp.governing_brace_name)
    if br is None:
        raise ValueError(f"مهاربند شاخص تیپ «{type_id}» در مدل یافت نشد.")

    cfg_d = summary.config.to_dict()
    cfg_d.update({k: v for k, v in (overrides or {}).items() if v is not None})
    cfg_ov = BracingDesignConfig.from_dict(cfg_d)

    col = snap.columns.get(grp.governing_col_name) if grp.governing_col_name else None
    bm = snap.beams.get(grp.governing_beam_name) if grp.governing_beam_name else None
    res = design_seismic_brace_connection(
        brace=br, params=design_params, cfg=cfg_ov,
        col=col, beam=bm, topology_kind=grp.topology_kind,
    )
    res.is_custom_override = True
    grp.design_result = res
    grp.conn_method = res.conn_method
    grp.seismic_system = res.seismic_system
    grp.is_custom_override = True
    grp.custom_overrides = dict(overrides or {})
    for m in grp.member_records:
        m["dcr"] = res.max_dcr
        m["is_ok"] = res.is_ok
    summary.recompute_totals()
    return grp
