# -*- coding: utf-8 -*-
"""
grouping/continuous_typifier.py
موتور تشخیص تقاضاها و تیپ‌بندی هوشمند اتصالات پیوسته تیر روی تیر (Alt 1 & Alt 2):
  - خواندن خودکار تقاطع‌های واقعی فولادی از snap.beam_crossings (شناسایی‌شده در core/models.py)
  - محاسبه پوش محافظه‌کارانه لنگر و برش (Mu, Vu) برای هر تقاطع (از نیروهای ETABS یا درصد ظرفیت مقطع)
  - تیپ‌بندی کارگاهی با شناسه‌های استاندارد:
      • CONT1-T1, CONT1-T2, ...  (Alt 1 — عمق متفاوت)
      • CONT2-T1, CONT2-T2, ...  (Alt 2 — هم‌عمق)
  - پشتیبانی از ادغام دستی تیپ‌ها (Merge) و بازطراحی با پارامترهای سفارشی کاربر (Override)
"""

from __future__ import annotations

import copy
import math
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from core.logger import debug_step, get_logger
from core.models import BeamCrossingData, BeamData, StructuralModelSnapshot
from design.base import compute_beam_web_shear_capacity
from design.continuous_beam import (
    ContinuousBeamConfig,
    ContinuousBeamDemand,
    ContinuousBeamResult,
    design_continuous_beam_connection,
)


@dataclass
class ContinuousTypeGroup:
    """یک تیپ نهایی اتصال پیوسته تیر روی تیر (پوش مجموعه تقاطع‌های همسان)."""
    type_id: str
    alt_mode: str                             # "ALT1" | "ALT2"
    conn_title_fa: str
    main_section: str
    cross_section: str
    crossing_ids: List[str] = field(default_factory=list)
    member_tags: List[str] = field(default_factory=list)
    stories: List[str] = field(default_factory=list)
    story_counts: Dict[str, int] = field(default_factory=dict)
    governing_crossing_id: str = ""
    governing_mu_kNm: float = 0.0
    governing_vu_kN: float = 0.0
    design_result: Optional[ContinuousBeamResult] = None
    is_manually_merged: bool = False
    is_custom_edited: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "type_id": self.type_id,
            "alt_mode": self.alt_mode,
            "conn_title_fa": self.conn_title_fa,
            "main_section": self.main_section,
            "cross_section": self.cross_section,
            "count": len(self.crossing_ids),
            "crossing_ids": list(self.crossing_ids),
            "member_tags": list(self.member_tags),
            "stories": list(self.stories),
            "story_counts": dict(self.story_counts),
            "governing_crossing_id": self.governing_crossing_id,
            "governing_mu_kNm": round(self.governing_mu_kNm, 2),
            "governing_vu_kN": round(self.governing_vu_kN, 2),
            "is_manually_merged": self.is_manually_merged,
            "is_custom_edited": self.is_custom_edited,
            "design_result": self.design_result.to_dict() if self.design_result else None,
        }


@dataclass
class ContinuousTypificationSummary:
    config: ContinuousBeamConfig = field(default_factory=ContinuousBeamConfig)
    total_crossings: int = 0
    total_alt1: int = 0
    total_alt2: int = 0
    total_types: int = 0
    ok_types: int = 0
    ng_types: int = 0
    types: List[ContinuousTypeGroup] = field(default_factory=list)
    crossing_to_type_id: Dict[str, str] = field(default_factory=dict)
    crossing_demands: Dict[str, ContinuousBeamDemand] = field(default_factory=dict)
    crossings_raw: Dict[str, BeamCrossingData] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "config": self.config.to_dict(),
            "total_crossings": self.total_crossings,
            "total_alt1": self.total_alt1,
            "total_alt2": self.total_alt2,
            "total_types": self.total_types,
            "ok_types": self.ok_types,
            "ng_types": self.ng_types,
            "types": [t.to_dict() for t in self.types],
            "crossing_to_type_id": dict(self.crossing_to_type_id),
        }


def _estimate_crossing_demands(
    cr: BeamCrossingData,
    main_bm: BeamData,
    cross_bm: BeamData,
    cfg: ContinuousBeamConfig,
) -> ContinuousBeamDemand:
    msec, csec = main_bm.section, cross_bm.section
    mmat, cmat = main_bm.material, cross_bm.material

    m_fy = (mmat.fy / 1000.0) if (mmat and mmat.fy > 1000.0) else 240.0
    m_fu = (mmat.fu / 1000.0) if (mmat and mmat.fu > 1000.0) else 370.0
    c_fy = (cmat.fy / 1000.0) if (cmat and cmat.fy > 1000.0) else 240.0
    c_fu = (cmat.fu / 1000.0) if (cmat and cmat.fu > 1000.0) else 370.0

    # ظرفیت خمشی پلاستیک و برشی مقطع عبوری (kN.m و kN)
    zx_val = float(getattr(csec, "z3", 0.0) or getattr(csec, "zx", 0.0) or 0.0)
    zx_m3 = zx_val if zx_val > 1e-8 else (
        csec.bf * csec.tf * (csec.d - csec.tf) + 0.25 * csec.tw * (csec.d - 2.0 * csec.tf) ** 2
    )
    phi_mp_kNm = 0.90 * (c_fy * 1000.0) * zx_m3
    if cmat is not None:
        _, _, phi_vn_kN = compute_beam_web_shear_capacity(csec, cmat)
    else:
        phi_vn_kN = 1.00 * 0.60 * c_fy * (csec.d * 1000.0) * (csec.tw * 1000.0) / 1000.0

    mu_cap_floor = max(cfg.min_moment_kNm, cfg.moment_capacity_pct * phi_mp_kNm)
    vu_cap_floor = max(cfg.min_shear_kN, cfg.shear_capacity_pct * phi_vn_kN)

    # برآورد برش و لنگر از نیروهای استخراج‌شده ETABS در صورت وجود
    v_etabs = max(
        float(getattr(cross_bm, "vu_lrfd_i", 0.0) or 0.0),
        float(getattr(cross_bm, "vu_lrfd_j", 0.0) or 0.0),
        float(getattr(cross_bm, "vu_max_gravity", 0.0) or 0.0),
    )
    L_span = max(1.0, float(cross_bm.length_real or cross_bm.length_geom or 5.0))
    qu_kN_m = float(getattr(cross_bm, "qu_seismic", 0.0) or 0.0)
    if v_etabs <= 1e-3 and qu_kN_m > 1e-3:
        v_etabs = 0.5 * qu_kN_m * L_span

    # لنگر منفی روی تکیه‌گاه میانی (طول کنسول یا دهانه مجاور):
    L_cant = min(cr.cross_t_param, 1.0 - cr.cross_t_param) * L_span
    mu_etabs = 0.5 * qu_kN_m * (L_cant ** 2) if qu_kN_m > 1e-3 else (0.5 * v_etabs * max(1.0, L_cant) if v_etabs > 1e-3 else 0.0)

    if mu_etabs >= mu_cap_floor and v_etabs >= vu_cap_floor:
        mu_use, vu_use, src = mu_etabs, v_etabs, "ETABS_LRFD"
    else:
        mu_use = max(mu_etabs, mu_cap_floor)
        vu_use = max(v_etabs, vu_cap_floor)
        src = "CAPACITY_PCT" if (mu_etabs < mu_cap_floor or v_etabs < vu_cap_floor) else "ETABS_LRFD"

    m_fam = (msec.shape_family or "I").upper()
    m_is_box = (m_fam == "BOX") or (main_bm.section_name or "").upper().startswith(("BOX", "JB", "CFT", "HSS"))
    d_m_mm = round(msec.d * 1000.0, 1)
    d_c_mm = round(csec.d * 1000.0, 1)
    alt = "ALT2" if abs(d_m_mm - d_c_mm) <= cfg.alt2_depth_tol_mm else "ALT1"

    return ContinuousBeamDemand(
        crossing_id=cr.crossing_id,
        story=cr.story,
        alt_mode=alt,
        intersection_xy_m=cr.intersection_xy_m,
        intersection_z_m=cr.intersection_z_m,
        angle_deg=round(cr.angle_deg, 1),
        main_beam_name=main_bm.name,
        main_beam_label=main_bm.label,
        main_section=main_bm.section_name,
        main_d_mm=d_m_mm,
        main_bf_mm=round((msec.bf if msec.bf > 0 else msec.d) * 1000.0, 1),
        main_tf_mm=round(max(6.0, msec.tf * 1000.0), 1),
        main_tw_mm=round(max(5.0, msec.tw * 1000.0), 1),
        main_fy_mpa=m_fy,
        main_fu_mpa=m_fu,
        main_is_box=m_is_box,
        cross_beam_name=cross_bm.name,
        cross_beam_label=cross_bm.label,
        cross_section=cross_bm.section_name,
        cross_d_mm=d_c_mm,
        cross_bf_mm=round((csec.bf if csec.bf > 0 else csec.d) * 1000.0, 1),
        cross_tf_mm=round(max(6.0, csec.tf * 1000.0), 1),
        cross_tw_mm=round(max(4.5, csec.tw * 1000.0), 1),
        cross_fy_mpa=c_fy,
        cross_fu_mpa=c_fu,
        cross_span_m=round(L_span, 2),
        cross_t_param=round(cr.cross_t_param, 4),
        mu_kNm=round(mu_use, 2),
        vu_kN=round(vu_use, 2),
        demand_source=src,
    )


class ContinuousBeamTypifier:
    """تیپ‌بندی و طراحی پوش تمام تقاطع‌های پیوسته تیر روی تیر (Alt 1 & Alt 2) در کل ساختمان."""

    def __init__(self, cfg: Optional[ContinuousBeamConfig] = None) -> None:
        self.cfg = cfg or ContinuousBeamConfig()
        self.log = get_logger("ContinuousTypifier")

    def run(self, snap: StructuralModelSnapshot) -> ContinuousTypificationSummary:
        with debug_step("تشخیص و تیپ‌بندی اتصالات پیوسته تیر روی تیر (Alt 1 / Alt 2)", "ContinuousTypifier"):
            if not getattr(snap, "beam_crossings", None):
                snap.detect_beam_crossings()
            crossings = list(getattr(snap, "beam_crossings", None) or ())
            summary = ContinuousTypificationSummary(config=self.cfg, total_crossings=len(crossings))
            if not crossings:
                return summary

            buckets: Dict[Tuple[str, str, str], List[ContinuousBeamDemand]] = {}
            for cr in crossings:
                main_bm = snap.beams.get(cr.main_beam_name)
                cross_bm = snap.beams.get(cr.cross_beam_name)
                if not main_bm or not cross_bm or not main_bm.section or not cross_bm.section:
                    continue
                dem = _estimate_crossing_demands(cr, main_bm, cross_bm, self.cfg)
                summary.crossing_demands[cr.crossing_id] = dem
                summary.crossings_raw[cr.crossing_id] = cr
                bkey = (dem.alt_mode, dem.main_section, dem.cross_section)
                buckets.setdefault(bkey, []).append(dem)

            summary.total_crossings = len(summary.crossing_demands)
            summary.total_alt1 = sum(1 for d in summary.crossing_demands.values() if d.alt_mode == "ALT1")
            summary.total_alt2 = sum(1 for d in summary.crossing_demands.values() if d.alt_mode == "ALT2")

            tol = max(0.30, float(self.cfg.force_ratio_merge_tol))
            max_k = max(1, min(3, int(self.cfg.max_types_per_group)))
            counters = {"ALT1": 0, "ALT2": 0}

            for bkey in sorted(buckets.keys()):
                alt_m, msec_nm, csec_nm = bkey
                items = sorted(buckets[bkey], key=lambda x: (x.mu_kNm, x.vu_kN))
                clusters: List[List[ContinuousBeamDemand]] = []
                for it in items:
                    if not clusters:
                        clusters.append([it])
                    else:
                        base_m = max(1.0, clusters[-1][0].mu_kNm)
                        if (it.mu_kNm - base_m) / base_m <= tol or len(clusters) >= max_k:
                            clusters[-1].append(it)
                        else:
                            clusters.append([it])

                for cl in clusters:
                    counters[alt_m] += 1
                    tid = f"CONT{1 if alt_m == 'ALT1' else 2}-T{counters[alt_m]}"
                    gov = max(cl, key=lambda x: (x.mu_kNm, x.vu_kN))
                    env = copy.deepcopy(gov)
                    env.mu_kNm = max(x.mu_kNm for x in cl)
                    env.vu_kN = max(x.vu_kN for x in cl)
                    # محافظه‌کارانه: کوچک‌ترین زاویه (بیشترین A') در گروه
                    env.angle_deg = min(x.angle_deg for x in cl)

                    res = design_continuous_beam_connection(env, self.cfg)
                    res.type_id = tid

                    sc_map: Dict[str, int] = {}
                    tags: List[str] = []
                    cids: List[str] = []
                    for x in cl:
                        cids.append(x.crossing_id)
                        tags.append(f"{x.story}:{x.cross_beam_label}×{x.main_beam_label}")
                        sc_map[x.story] = sc_map.get(x.story, 0) + 1
                        summary.crossing_to_type_id[x.crossing_id] = tid

                    grp = ContinuousTypeGroup(
                        type_id=tid,
                        alt_mode=alt_m,
                        conn_title_fa=res.conn_title_fa,
                        main_section=msec_nm,
                        cross_section=csec_nm,
                        crossing_ids=cids,
                        member_tags=tags,
                        stories=sorted(sc_map.keys()),
                        story_counts=sc_map,
                        governing_crossing_id=gov.crossing_id,
                        governing_mu_kNm=env.mu_kNm,
                        governing_vu_kN=env.vu_kN,
                        design_result=res,
                    )
                    summary.types.append(grp)

            summary.total_types = len(summary.types)
            summary.ok_types = sum(1 for g in summary.types if g.design_result and g.design_result.all_checks_ok)
            summary.ng_types = summary.total_types - summary.ok_types
            self.log.info(
                f"تیپ‌بندی اتصالات پیوسته تیر کامل شد -> {summary.total_crossings} تقاطع "
                f"(Alt1:{summary.total_alt1} | Alt2:{summary.total_alt2}) => {summary.total_types} تیپ "
                f"(قبول:{summary.ok_types} | بررسی:{summary.ng_types})"
            )
            return summary

    def redesign_single_type(
        self,
        summary: ContinuousTypificationSummary,
        type_id: str,
        overrides: Dict[str, Any],
    ) -> ContinuousTypeGroup:
        """بازطراحی یک تیپ با پارامترهای دستی کاربر (ورق بالا، نبشی جان، ورق پایین/نشیمن)."""
        grp = next((g for g in summary.types if g.type_id == type_id), None)
        if grp is None or grp.design_result is None:
            raise ValueError(f"تیپ {type_id} یافت نشد.")
        dem = copy.deepcopy(grp.design_result.demand)
        res = design_continuous_beam_connection(dem, summary.config, overrides=overrides)
        res.type_id = grp.type_id
        grp.alt_mode = res.alt_mode
        grp.conn_title_fa = res.conn_title_fa
        grp.design_result = res
        grp.is_custom_edited = True
        summary.ok_types = sum(1 for g in summary.types if g.design_result and g.design_result.all_checks_ok)
        summary.ng_types = summary.total_types - summary.ok_types
        return grp
