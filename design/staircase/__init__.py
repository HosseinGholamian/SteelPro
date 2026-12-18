# -*- coding: utf-8 -*-
"""پکیج طراحی جامع راهپله فولادی (SteelConnPro v2.0)."""

from design.staircase.models import (
    IPE_STAIR_ORDER,
    STAIR_PROFILE_CATALOG,
    UNP_STAIR_ORDER,
    LayerLoadBreakdown,
    StairArchitectureResult,
    StairBoxExtraction,
    StairConfigInput,
    StairLoadingResult,
    StairMaterialLayer,
    StairStoryLevel,
    SupportReactionItem,
)
from design.staircase.geometry_loads import (
    compute_stair_architecture,
    compute_stair_loading,
    extract_stair_box_from_plan,
    get_default_material_layers,
)
from design.staircase.structural_design import (
    KinkPlateDesign,
    LTBCheckDetails,
    LandingBeamDesignResult,
    StringerDesignResult,
    design_landing_beam,
    design_stringer,
)
from design.staircase.connections import (
    BoxBeamSkewDetail,
    DoubleAngleWeldDetail,
    FootingBasePlateDetail,
    SeismicSlidingDetailP6,
    ShearWallEmbedDetail,
    StairConnectionsBundle,
    design_all_stair_connections,
    design_double_angle_connection,
)
from design.staircase.engine import StaircaseDesignPackage, run_full_staircase_design