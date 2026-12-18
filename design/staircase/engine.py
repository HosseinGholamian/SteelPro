# -*- coding: utf-8 -*-
"""
design/staircase/engine.py
هماهنگ‌کننده یکپارچه طراحی راهپله فولادی با همگرایی خودکار وزن پروفیل شمشیری در ۲ چرخه
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Optional

from design.staircase.connections import StairConnectionsBundle, design_all_stair_connections
from design.staircase.geometry_loads import compute_stair_architecture, compute_stair_loading
from design.staircase.models import (
    StairArchitectureResult,
    StairBoxExtraction,
    StairConfigInput,
    StairLoadingResult,
)
from design.staircase.structural_design import (
    LandingBeamDesignResult,
    StringerDesignResult,
    design_landing_beam,
    design_stringer,
)


@dataclass
class StaircaseDesignPackage:
    """بسته کامل خروجی یک دستگاه راهپله فولادی (آماده برای UI، 3D، Word و DXF)."""
    config: StairConfigInput
    extraction: Optional[StairBoxExtraction]
    architecture: StairArchitectureResult
    loading: StairLoadingResult
    stringer: StringerDesignResult
    landing_beam: LandingBeamDesignResult
    connections: StairConnectionsBundle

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
        }


def run_full_staircase_design(
    cfg: StairConfigInput,
    extracted_box: Optional[StairBoxExtraction] = None,
    wall_dead_on_landing_beam_kN_m: float = 4.5,
) -> StaircaseDesignPackage:
    """اجرای چرخه کامل طراحی راهپله با همگرایی دقیق وزن پروفیل شمشیری."""
    stories = extracted_box.stories if extracted_box else None
    arch = compute_stair_architecture(cfg, extracted_stories=stories)

    init_prof = cfg.stringer_profile_override if cfg.stringer_profile_override != "AUTO" else "IPE160"
    load = compute_stair_loading(cfg, arch, stringer_profile_name=init_prof)
    stringer = design_stringer(cfg, arch, load)

    if stringer.profile_name != load.stringer_profile_assumed:
        load = compute_stair_loading(cfg, arch, stringer_profile_name=stringer.profile_name)
        stringer = design_stringer(cfg, arch, load)

    landing_beam = design_landing_beam(cfg, arch, stringer, wall_dead_kN_m=wall_dead_on_landing_beam_kN_m)
    connections = design_all_stair_connections(cfg, arch, stringer, landing_beam=landing_beam)

    return StaircaseDesignPackage(
        config=cfg,
        extraction=extracted_box,
        architecture=arch,
        loading=load,
        stringer=stringer,
        landing_beam=landing_beam,
        connections=connections,
    )