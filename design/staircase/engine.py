# -*- coding: utf-8 -*-
"""
design/staircase/engine.py
هماهنگ‌کننده یکپارچه طراحی راهپله فولادی با همگرایی خودکار وزن پروفیل شمشیری در ۲ چرخه
"""

from __future__ import annotations
from dataclasses import dataclass, field, replace
from typing import Any, Dict, List, Optional

from design.staircase.connections import StairConnectionsBundle, design_all_stair_connections
from design.staircase.geometry_loads import compute_stair_architecture, compute_stair_loading
from design.staircase.models import (
    StairArchitectureResult,
    StairBoxExtraction,
    StairConfigInput,
    StairLoadingResult,
    StairStoryLevel,
)
from design.staircase.structural_design import (
    LandingBeamDesignResult,
    StringerDesignResult,
    design_landing_beam,
    design_stringer,
)


@dataclass
class StairStoryTypeGroup:
    """یک تیپ طراحی‌شده راهپله شامل گروهی از طبقات با ارتفاع همسان/نزدیک در مدل ETABS."""
    type_id: str
    stories: List[str]
    story_count: int
    height_min_m: float
    height_max_m: float
    governing_height_m: float
    stair_layout: str
    n_risers_total: int
    riser_h_cm: float
    tread_b_cm: float
    stringer_profile: str
    landing_beam_profile: str
    max_dcr: float
    is_ok: bool
    architecture: StairArchitectureResult
    loading: StairLoadingResult
    stringer: StringerDesignResult
    landing_beam: LandingBeamDesignResult
    connections: StairConnectionsBundle

    def to_dict(self) -> Dict[str, Any]:
        return {
            "type_id": self.type_id,
            "stories": list(self.stories),
            "story_count": self.story_count,
            "height_min_m": self.height_min_m,
            "height_max_m": self.height_max_m,
            "governing_height_m": self.governing_height_m,
            "stair_layout": self.stair_layout,
            "n_risers_total": self.n_risers_total,
            "riser_h_cm": self.riser_h_cm,
            "tread_b_cm": self.tread_b_cm,
            "stringer_profile": self.stringer_profile,
            "landing_beam_profile": self.landing_beam_profile,
            "max_dcr": self.max_dcr,
            "is_ok": self.is_ok,
        }


@dataclass
class StaircaseDesignPackage:
    """بسته کامل خروجی یک دستگاه راهپله فولادی (شامل تیپ‌بندی تمام طبقات ETABS)."""
    config: StairConfigInput
    extraction: Optional[StairBoxExtraction]
    architecture: StairArchitectureResult
    loading: StairLoadingResult
    stringer: StringerDesignResult
    landing_beam: LandingBeamDesignResult
    connections: StairConnectionsBundle
    story_types: List[StairStoryTypeGroup] = field(default_factory=list)

    @property
    def all_checks_ok(self) -> bool:
        return (
            self.architecture.all_checks_ok
            and self.stringer.is_ok
            and self.landing_beam.is_ok
            and self.connections.all_ok
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "all_checks_ok": self.all_checks_ok,
            "config": self.config.to_dict(),
            "extraction": self.extraction.to_dict() if self.extraction else None,
            "architecture": self.architecture.to_dict(),
            "loading": self.loading.to_dict(),
            "stringer": self.stringer.to_dict(),
            "landing_beam": self.landing_beam.to_dict(),
            "connections": self.connections.to_dict(),
            "story_types": [t.to_dict() for t in self.story_types],
        }


def _design_single_story_case(
    cfg: StairConfigInput,
    extracted_stories: Optional[List[StairStoryLevel]],
    wall_dead_on_landing_beam_kN_m: float,
):
    arch = compute_stair_architecture(cfg, extracted_stories=extracted_stories)
    assumed_prof = cfg.stringer_profile_override if cfg.stringer_profile_override != "AUTO" else "IPE160"
    for _ in range(3):
        load = compute_stair_loading(cfg, arch, stringer_profile_name=assumed_prof)
        stringer = design_stringer(cfg, arch, load)
        if stringer.profile_name == load.stringer_profile_assumed:
            break
        assumed_prof = stringer.profile_name
    landing_beam = design_landing_beam(cfg, arch, stringer, wall_dead_kN_m=wall_dead_on_landing_beam_kN_m)
    connections = design_all_stair_connections(cfg, arch, stringer, landing_beam=landing_beam)
    return arch, load, stringer, landing_beam, connections


def run_full_staircase_design(
    cfg: StairConfigInput,
    extracted_box: Optional[StairBoxExtraction] = None,
    wall_dead_on_landing_beam_kN_m: float = 4.5,
    height_cluster_tol_m: float = 0.15,
) -> StaircaseDesignPackage:
    """طراحی و تیپ‌بندی خودکار تمام طبقات مدل ETABS + ثبت مقطع و دیتیل واقعی روی هر طبقه."""
    stories = extracted_box.stories if (extracted_box and extracted_box.stories) else None
    arch, load, stringer, landing_beam, connections = _design_single_story_case(
        cfg, stories, wall_dead_on_landing_beam_kN_m
    )

    story_types: List[StairStoryTypeGroup] = []
    if stories:
        sorted_by_h = sorted(stories, key=lambda st: st.height_m)
        clusters: List[List[StairStoryLevel]] = []
        for st in sorted_by_h:
            if not clusters or (st.height_m - clusters[-1][0].height_m) > height_cluster_tol_m:
                clusters.append([st])
            else:
                clusters[-1].append(st)
        clusters.sort(key=lambda g: min(x.z_bottom_m for x in g))

        story_meta_map: Dict[str, StairStoryTypeGroup] = {}
        for idx, grp in enumerate(clusters, 1):
            tid = f"ST-T{idx}"
            h_min = round(min(x.height_m for x in grp), 3)
            h_max = round(max(x.height_m for x in grp), 3)
            lay_t = "THREE_FLIGHT" if (h_max > 4.65 and cfg.stair_layout == "TWO_FLIGHT") else cfg.stair_layout
            cfg_t = replace(cfg, story_height_m=h_max, stair_layout=lay_t, n_risers_override=0, riser_h_override_cm=0.0)
            a_t, l_t, s_t, lb_t, c_t = _design_single_story_case(cfg_t, grp, wall_dead_on_landing_beam_kN_m)
            t_obj = StairStoryTypeGroup(
                type_id=tid,
                stories=[x.story_name for x in grp],
                story_count=len(grp),
                height_min_m=h_min,
                height_max_m=h_max,
                governing_height_m=h_max,
                stair_layout=lay_t,
                n_risers_total=a_t.n_risers_total,
                riser_h_cm=a_t.riser_h_cm,
                tread_b_cm=a_t.tread_b_cm,
                stringer_profile=s_t.profile_name,
                landing_beam_profile=lb_t.profile_name,
                max_dcr=max(s_t.max_dcr, lb_t.max_dcr),
                is_ok=bool(s_t.is_ok and lb_t.is_ok and c_t.all_ok),
                architecture=a_t, loading=l_t, stringer=s_t, landing_beam=lb_t, connections=c_t,
            )
            story_types.append(t_obj)
            for x in grp:
                story_meta_map[x.story_name] = t_obj

        det_tag = "Detail P6" if cfg.seismic_isolation_p6 else ("Detail 4" if cfg.support_connection_type.upper() == "SHEAR_WALL_EMBED" else "Detail 1")
        for st_idx, lv in enumerate(arch.story_levels):
            tg = story_meta_map.get(lv.story_name)
            if tg is not None:
                nf_div = 3 if tg.stair_layout == "THREE_FLIGHT" else (2 if tg.stair_layout == "TWO_FLIGHT" else 1)
                nr_tot = max(nf_div * 2, int(round((lv.height_m * 100.0) / max(15.0, tg.riser_h_cm))))
                nr_1 = nr_tot // nf_div
                nr_2 = nr_tot - nr_1 if nf_div == 2 else nr_1
                lv.type_id = tg.type_id
                lv.stair_layout = tg.stair_layout
                lv.stringer_profile = tg.stringer_profile
                lv.landing_beam_profile = tg.landing_beam_profile
                lv.risers_total = nr_tot
                lv.risers_flight1 = nr_1
                lv.risers_flight2 = nr_2
                lv.riser_h_cm = round((lv.height_m * 100.0) / nr_tot, 2)
                lv.tread_b_cm = tg.tread_b_cm
                lv.z_mid_landing_m = round(lv.z_bottom_m + (nr_1 * (lv.height_m / nr_tot)), 3)
                lv.max_dcr = tg.max_dcr
                lv.is_ok = tg.is_ok
                lv.detail_code = "Detail 7" if st_idx == 0 else det_tag
    else:
        t_single = StairStoryTypeGroup(
            type_id="ST-T1", stories=["Typical Story"], story_count=1,
            height_min_m=arch.story_height_m, height_max_m=arch.story_height_m,
            governing_height_m=arch.story_height_m, stair_layout=arch.stair_layout,
            n_risers_total=arch.n_risers_total, riser_h_cm=arch.riser_h_cm, tread_b_cm=arch.tread_b_cm,
            stringer_profile=stringer.profile_name, landing_beam_profile=landing_beam.profile_name,
            max_dcr=max(stringer.max_dcr, landing_beam.max_dcr), is_ok=bool(stringer.is_ok and landing_beam.is_ok),
            architecture=arch, loading=load, stringer=stringer, landing_beam=landing_beam, connections=connections,
        )
        story_types.append(t_single)
        for lv in arch.story_levels:
            lv.type_id = "ST-T1"
            lv.stringer_profile = stringer.profile_name
            lv.landing_beam_profile = landing_beam.profile_name
            lv.max_dcr = t_single.max_dcr

    return StaircaseDesignPackage(
        config=cfg,
        extraction=extracted_box,
        architecture=arch,
        loading=load,
        stringer=stringer,
        landing_beam=landing_beam,
        connections=connections,
        story_types=story_types,
    )