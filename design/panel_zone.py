# -*- coding: utf-8 -*-
"""
design/panel_zone.py
کنترل چشمه اتصال ستون (ورق مضاعف جان + ورق پیوستگی) در هر دو راستای X و Y
مطابق بندهای 10-2-9-10 و 10-3-3-3-9 مبحث دهم (کاملاً مستقل از ETABS)
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, asdict
from typing import Any, Dict, List, Optional, Tuple

from config.project_config import DesignParameters
from core.models import (
    BeamData,
    ColumnData,
    JointData,
    LoadMapping,
    MaterialProps,
    SectionGeometry,
    StructuralModelSnapshot,
)
from design.cft_seismic import (
    compute_cft_diaphragm_holes_mm,
    compute_cft_panel_zone_concrete_shear_kN,
    extract_cft_fc_mpa,
    is_cft_section_name,
)
from design.base import (
    CheckItem,
    ConnectionDesignResult,
    compute_beam_seismic_demands,
    get_plate_fy_fu,
    snap_plate_thickness_m,
)


@dataclass
class PanelZoneDirectionResult:
    """نتیجه کامل کنترل چشمه اتصال و ورق پیوستگی در یک جهت (X یا Y)."""
    direction: str
    has_beams: bool = False
    beam_names: List[str] = field(default_factory=list)
    sum_T_kN: float = 0.0
    max_T_kN: float = 0.0
    critical_beam: str = ""
    crit_lb_mm: float = 0.0
    col_shear_kN: float = 0.0
    vup_kN: float = 0.0
    pu_col_kN: float = 0.0
    mr_ortho_kNm: float = 0.0
    rn_panel_zone_kN: float = 0.0
    pz_dcr: float = 0.0
    doubler_plate_needed: bool = False
    t_doubler_each_mm: float = 0.0
    doubler_mode: str = "NONE"           # NONE | WEB_DOUBLER_PLATE | BOX_THICKER_WALL
    box_pz_wall_thickness_mm: float = 0.0
    continuity_mode: str = "NONE"        # NONE | CONTINUITY_PLATE | INTERNAL_DIAPHRAGM

    continuity_plate_needed: bool = False
    t_continuity_req_mm: float = 0.0
    t_continuity_selected_mm: float = 0.0
    min_local_rn_kN: float = 0.0
    is_cft: bool = False
    cft_fc_mpa: float = 0.0
    v_conc_pz_kN: float = 0.0
    cft_pour_hole_diam_mm: float = 0.0
    cft_vent_hole_diam_mm: float = 0.0

    checks: List[CheckItem] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["checks"] = [c.to_dict() for c in self.checks]
        return d


@dataclass
class JointPanelZoneResult:
    """خروجی تجمیعی چشمه اتصال یک گره در هر دو راستای X و Y."""
    joint_name: str
    story: str
    is_roof: bool
    bottom_col_name: str
    bottom_col_label: str
    bottom_col_section: str
    above_col_name: str = ""
    above_col_label: str = ""
    above_col_section: str = ""
    dir_x: Optional[PanelZoneDirectionResult] = None
    dir_y: Optional[PanelZoneDirectionResult] = None

    @property
    def max_t_continuity_mm(self) -> float:
        tx = self.dir_x.t_continuity_selected_mm if self.dir_x else 0.0
        ty = self.dir_y.t_continuity_selected_mm if self.dir_y else 0.0
        return max(tx, ty)

    @property
    def max_t_doubler_x_mm(self) -> float:
        return self.dir_x.t_doubler_each_mm if self.dir_x else 0.0

    @property
    def max_t_doubler_y_mm(self) -> float:
        return self.dir_y.t_doubler_each_mm if self.dir_y else 0.0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "joint_name": self.joint_name,
            "story": self.story,
            "is_roof": self.is_roof,
            "bottom_col_name": self.bottom_col_name,
            "bottom_col_label": self.bottom_col_label,
            "bottom_col_section": self.bottom_col_section,
            "above_col_name": self.above_col_name,
            "above_col_label": self.above_col_label,
            "above_col_section": self.above_col_section,
            "t_doubler_each_X_mm": self.max_t_doubler_x_mm,
            "t_doubler_each_Y_mm": self.max_t_doubler_y_mm,
            "doubler_mode_X": self.dir_x.doubler_mode if self.dir_x else "NONE",
            "doubler_mode_Y": self.dir_y.doubler_mode if self.dir_y else "NONE",
            "box_pz_wall_X_mm": self.dir_x.box_pz_wall_thickness_mm if self.dir_x else 0.0,
            "box_pz_wall_Y_mm": self.dir_y.box_pz_wall_thickness_mm if self.dir_y else 0.0,
            "continuity_mode": (self.dir_x.continuity_mode if (self.dir_x and self.dir_x.continuity_plate_needed) else (self.dir_y.continuity_mode if (self.dir_y and self.dir_y.continuity_plate_needed) else "NONE")),
            "t_continuity_X_mm": self.dir_x.t_continuity_selected_mm if self.dir_x else 0.0,
            "t_continuity_Y_mm": self.dir_y.t_continuity_selected_mm if self.dir_y else 0.0,
            "t_continuity_max_mm": self.max_t_continuity_mm,
            "dir_x": self.dir_x.to_dict() if self.dir_x else None,
            "is_cft": bool((self.dir_x and self.dir_x.is_cft) or (self.dir_y and self.dir_y.is_cft)),
            "cft_pour_hole_diam_mm": max(self.dir_x.cft_pour_hole_diam_mm if self.dir_x else 0.0, self.dir_y.cft_pour_hole_diam_mm if self.dir_y else 0.0),
            "v_conc_pz_max_kN": max(self.dir_x.v_conc_pz_kN if self.dir_x else 0.0, self.dir_y.v_conc_pz_kN if self.dir_y else 0.0),
            "dir_y": self.dir_y.to_dict() if self.dir_y else None,
        }


# ==============================================================================
# توابع کمکی مشترک محورهای محلی ستون و نیروهای ستون
# ==============================================================================
def get_column_axis_mapping(col: ColumnData, global_dir: str) -> Dict[str, Any]:
    """
    نگاشت دقیق جهت سراسری X یا Y به محورهای محلی 2 و 3 ستون با لحاظ زاویه چرخش ستون
    و پشتیبانی کامل از ستون صلیبی متقارن (CRS) و نامتقارن (CRS_ASYM).
    """
    sec = col.section
    if sec is None or not sec.is_valid_geometry:
        raise ValueError(f"مقطع ستون '{col.name}' ({col.section_name}) ابعاد هندسی معتبر ندارد.")

    ang = abs(col.local_angle_deg) % 180.0
    is_rot_90 = 45.0 <= ang <= 135.0
    uses_strong_33 = (global_dir == "X" and not is_rot_90) or (global_dir == "Y" and is_rot_90)
    is_crs = sec.shape_family in ("CRS", "CRS_ASYM")

    if uses_strong_33:
        d_in_plane = sec.d
        b_face = sec.bf
        tf_active = sec.tf if sec.tf > 0 else sec.tw
        tw_active = sec.tw if sec.tw > 0 else sec.tf
        tw_other = sec.tw_sec2 if sec.tw_sec2 > 0 else tw_active
        z_in_plane = sec.z33
        z_ortho = sec.z22
        shear_comp = "V2"
        ortho_m_comp = "M2"
        local_shear_axis = "V2"
    else:
        if is_crs:
            d_in_plane = sec.d_sec2
            b_face = sec.bf_sec2
            tf_active = sec.tf_sec2 if sec.tf_sec2 > 0 else sec.tw_sec2
            tw_active = sec.tw_sec2 if sec.tw_sec2 > 0 else sec.tf_sec2
            tw_other = sec.tw if sec.tw > 0 else tw_active
        else:
            d_in_plane = sec.bf
            b_face = sec.d
            tf_active = sec.tf if sec.tf > 0 else sec.tw
            tw_active = sec.tw if sec.tw > 0 else sec.tf
            tw_other = tw_active
        z_in_plane = sec.z22
        z_ortho = sec.z33
        shear_comp = "V3"
        ortho_m_comp = "M3"
        local_shear_axis = "V3"

    if sec.shape_family in ("BOX", "DOUBLE_I") or is_cft_section_name(col.section_name):
        tw_eff = 2.0 * tw_active
        h_clear = max(0.02, d_in_plane - 2.0 * tf_active)
        n_doubler_sides = 2
    elif is_crs:
        tw_eff = tw_active
        h_clear = max(0.02, (d_in_plane - 2.0 * tf_active) / 2.0 - tw_other / 2.0)
        n_doubler_sides = 2
    else:
        tw_eff = tw_active
        h_clear = max(0.02, d_in_plane - 2.0 * tf_active)
        n_doubler_sides = 2

    k_val = (tf_active + sec.r_fillet) if sec.r_fillet > 0 else tf_active
    return {
        "uses_strong_33": uses_strong_33,
        "d_in_plane": d_in_plane,
        "b_face": b_face,
        "tf_col": tf_active,
        "tw_col": tw_active,
        "tw_eff": max(1e-4, tw_eff),
        "k_col": k_val,
        "h_clear": h_clear,
        "z_in_plane": z_in_plane,
        "z_ortho": z_ortho,
        "av_pz": sec.effective_shear_area(local_shear_axis),
        "shear_comp": shear_comp,
        "ortho_m_comp": ortho_m_comp,
        "n_doubler_sides": n_doubler_sides,
    }


def get_column_material(col: ColumnData, params: DesignParameters) -> MaterialProps:
    if col.material is not None:
        return col.material
    return MaterialProps(
        name=params.plate_material_name,
        fy=params.plate_fy_mpa * 1000.0,
        fu=params.plate_fu_mpa * 1000.0,
        efy=params.plate_fy_mpa * params.plate_ry * 1000.0,
        efu=params.plate_fu_mpa * params.plate_rt * 1000.0,
    )


def get_column_gravity_component(col: ColumnData, lm: LoadMapping, comp: str, position: str) -> float:
    vals = {
        cname: col.forces_by_combo[cname].get_abs(comp, position)
        for cname in lm.all_gravity_cases()
        if cname in col.forces_by_combo
    }
    return lm.compute_seismic_gravity(vals) if vals else 0.0


def get_column_envelope_component(col: ColumnData, combos: List[str], comp: str, position: str) -> float:
    vals = [col.forces_by_combo[cb].get_abs(comp, position) for cb in combos if cb in col.forces_by_combo]
    return max(vals) if vals else 0.0


# ==============================================================================
# ارزیابی چشمه اتصال در یک جهت (X یا Y)
# ==============================================================================
def _evaluate_panel_zone_direction(
    snap: StructuralModelSnapshot,
    joint: JointData,
    global_dir: str,
    params: DesignParameters,
    conn_results: Optional[Dict[str, ConnectionDesignResult]] = None,
) -> PanelZoneDirectionResult:
    beam_names = joint.x_beams if global_dir == "X" else joint.y_beams
    ortho_beams = joint.y_beams if global_dir == "X" else joint.x_beams

    res = PanelZoneDirectionResult(direction=global_dir, has_beams=bool(beam_names), beam_names=list(beam_names))
    if not beam_names or not joint.column_below:
        return res

    col_bot = snap.columns.get(joint.column_below)
    col_top = snap.columns.get(joint.column_above) if joint.column_above else None
    if col_bot is None or col_bot.section is None or not col_bot.section.is_valid_geometry:
        res.warnings.append(f"ستون پایینی '{joint.column_below}' یا مقطع آن نامعتبر است.")
        return res

    ax = get_column_axis_mapping(col_bot, global_dir)
    mat_col = get_column_material(col_bot, params)
    fy_c, e_c = mat_col.fy, mat_col.e
    fy_p, _ = get_plate_fy_fu(params)
    lm = snap.load_mapping

    # ۱) محاسبه نیروی کششی/فشاری بال هر تیر در بر ستون (T_i = Mf_i / d_eff_i)
    duc = params.ductility_x if global_dir == "X" else params.ductility_y
    beam_forces_t: List[Tuple[str, float, float, float]] = []  # (beam_name, T_kN, d_eff, lb_m)

    for bname in beam_names:
        bm = snap.beams.get(bname)
        if bm is None or bm.section is None or not bm.section.is_valid_geometry or bm.section.tf <= 1e-4 or bm.section.tw <= 1e-4 or bm.section.z33 <= 0:
            continue
        cr = conn_results.get(bname) if conn_results else None
        if cr is not None:
            sh = cr.sh_m
            mf = float(cr.demands.get("Mf_kNm", 0.0))
            # تعیین طول اتکایی lb (ضخامت ورق بال در WFP/BFP یا ضخامت بال تیر در RBS/WUF-W)
            lb = bm.section.tf
            if cr.conn_type == "WFP":
                tp_top = cr.flange_connection.get("plate_top", {}).get("t_mm", 0.0) / 1000.0
                lb = max(lb, tp_top)
            elif cr.conn_type == "BFP":
                tp_fl = cr.flange_connection.get("plate_thickness_mm", 0.0) / 1000.0
                lb = max(lb, tp_fl)
        else:
            dem = compute_beam_seismic_demands(bm, params, sh_m=0.0, ductility=duc)
            mf = dem.mf
            lb = bm.section.tf

        d_eff = max(0.05, bm.section.d - bm.section.tf)
        t_force = mf / d_eff
        beam_forces_t.append((bname, t_force, d_eff, lb, mf))

    if not beam_forces_t:
        res.has_beams = False
        return res

    total_t = sum(x[1] for x in beam_forces_t)
    sum_mf = sum(x[4] for x in beam_forces_t)
    crit_name, max_t, crit_deff, crit_lb, _ = max(beam_forces_t, key=lambda x: x[1])
    avg_deff = sum(x[2] for x in beam_forces_t) / len(beam_forces_t)

    # ۲) برش ظرفیتی ستون (مخالف جهت کوپل تیرها مطابق بند 10-3-3-3-9: V_col = ΣMf / H_avg در گره میانی؛ 0 در بام)
    if col_top is not None:
        h_avg_col = max(1.0, 0.5 * (col_top.length_real + col_bot.length_real))
        v_col = sum_mf / h_avg_col
    else:
        v_col = 0.0

    vup = max(0.0, total_t - abs(v_col))

    # ۳) نیروی محوری ستون و لنگر عمود بر صفحه برای کاهش ظرفیت برشی چشمه اتصال (10-3-3-3-9)
    q_combos = lm.quake_x_combos if global_dir == "X" else lm.quake_y_combos
    pu_col = get_column_envelope_component(col_bot, q_combos, "P", "end")
    if pu_col <= 1e-6:
        pu_col = col_bot.get_scwb_pu(global_dir, "end")

    py_col = col_bot.section.area * fy_c if col_bot.section.area > 0 else 1.0
    mr_ortho = 0.0
    interaction = pu_col / py_col

    if ortho_beams and ax["z_ortho"] > 1e-9:
        mr_ortho = get_column_envelope_component(col_bot, q_combos, ax["ortho_m_comp"], "end")
        interaction += mr_ortho / (fy_c * ax["z_ortho"])

    av_pz = ax["av_pz"]
    bf_c, tf_c, d_c = ax["b_face"], ax["tf_col"], ax["d_in_plane"]

    if av_pz <= 1e-9:
        res.warnings.append(f"مساحت برشی چشمه اتصال برای ستون '{col_bot.section_name}' صفر محاسبه شد.")
        rn_pz = 0.0
    else:
        if not params.panel_zone_modeled:
            if interaction <= 0.40:
                rn_pz = 0.6 * fy_c * av_pz
            else:
                rn_pz = 0.6 * fy_c * av_pz * max(0.0, 1.4 - interaction)
        else:
            flange_boost = 1.0 + (3.0 * bf_c * (tf_c ** 2)) / max(1e-6, avg_deff * av_pz)
            if interaction <= 0.75:
                rn_pz = 0.6 * fy_c * av_pz * flange_boost
            else:
                rn_pz = 0.6 * fy_c * av_pz * flange_boost * max(0.0, 1.9 - 1.2 * interaction)

    use_cft = bool(getattr(params, "enable_cft_composite_effects", True))
    col_is_cft = is_cft_section_name(col_bot.section_name)
    cft_fc_val = extract_cft_fc_mpa(col_bot.section_name, float(getattr(params, "cft_default_fc_mpa", 35.0) or 35.0)) if col_is_cft else 0.0
    v_conc_pz = 0.0
    if col_is_cft and use_cft:
        ry_c = (mat_col.efy / mat_col.fy) if mat_col.fy > 1e-3 else 1.15
        v_conc_pz, kc_pz, _ = compute_cft_panel_zone_concrete_shear_kN(
            d_c, bf_c, tf_c, ax["tw_col"], fy_c, ry_c, cft_fc_val,
            is_circular=(str(col_bot.section.shape_family).upper() == "PIPE"),
        )
        rn_pz = rn_pz + v_conc_pz

    # کنترل نیاز به ورق مضاعف (Doubler Plate)
    doubler_needed = vup > rn_pz + 1e-6
    t_doubler_each_m = 0.0
    if doubler_needed:
        t_tot_req = (vup - rn_pz) / max(1e-6, 0.6 * fy_p * d_c)
        wz = max(0.05, d_c - 2.0 * tf_c)
        dz = max(0.05, avg_deff)
        t_compact_min = (wz + dz) / 90.0  # ضابطه فشردگی جان چشمه اتصال (10-3-3-3-9)
        t_each_req = max(t_tot_req / ax["n_doubler_sides"], t_compact_min - ax["tw_eff"] / ax["n_doubler_sides"])
        if (
            t_each_req * 1000.0 > params.max_plate_thickness_mm
            and getattr(params, "auto_upgrade_plate_to_st52", True)
            and fy_p < 350_000.0
        ):
            t_tot_52 = (vup - rn_pz) / max(1e-6, 0.6 * 360_000.0 * d_c)
            t_each_req = max(t_tot_52 / ax["n_doubler_sides"], t_compact_min - ax["tw_eff"] / ax["n_doubler_sides"])
            res.warnings.append("ورق مضاعف چشمه اتصال به ST52 ارتقا یافت تا از سقف ضخامت کارگاه تجاوز نکند.")
        t_doubler_each_m = snap_plate_thickness_m(
            max(0.006, t_each_req),
            min_t_m=0.006,
            available_mm=params.available_plate_thicknesses_mm,
            max_t_mm=params.max_plate_thickness_mm,
        )

    # ۴) کنترل‌های موضعی بال و جان ستون جهت تعیین نیاز به ورق پیوستگی (بند 10-2-9-10)
    is_roof = joint.is_roof
    tw_eff = ax["tw_eff"]
    k_c = ax["k_col"]
    h_c = ax["h_clear"]

    # ۴-۱: خمش موضعی بال ستون (10-2-9-10-1)
    rn_flange_bend = 6.25 * fy_c * (tf_c ** 2) * (0.5 if is_roof else 1.0)

    # ۴-۲: تسلیم موضعی جان ستون (10-2-9-10-2)
    rn_web_yield = fy_c * tw_eff * ((2.5 * k_c + crit_lb) if is_roof else (5.0 * k_c + crit_lb))

    # ۴-۳: چروکیدگی جان ستون (10-2-9-10-3؛ φ=0.9 در طراحی ظرفیتی)
    ratio_lb_d = crit_lb / max(0.05, d_c)
    shape_fac = (tw_eff / max(1e-4, tf_c)) ** 1.5
    base_crip = math.sqrt(e_c * fy_c * tf_c / max(1e-4, tw_eff))
    if not is_roof:
        rn_web_crip = 0.9 * 0.80 * (tw_eff ** 2) * (1.0 + 3.0 * ratio_lb_d * shape_fac) * base_crip
    elif ratio_lb_d <= 0.20:
        rn_web_crip = 0.9 * 0.40 * (tw_eff ** 2) * (1.0 + 3.0 * ratio_lb_d * shape_fac) * base_crip
    else:
        rn_web_crip = 0.9 * 0.40 * (tw_eff ** 2) * (1.0 + (4.0 * ratio_lb_d - 0.2) * shape_fac) * base_crip

    # ۴-۴: کمانش فشاری جان ستون (10-2-9-10-5)
    rn_web_buck = (24.0 * (tw_eff ** 3) * math.sqrt(e_c * fy_c)) / max(0.02, h_c)
    if is_roof:
        rn_web_buck *= 0.5

    min_local_rn = min(rn_flange_bend, rn_web_yield, rn_web_crip, rn_web_buck)
    is_box_col = (col_bot.section.shape_family == "BOX") or col_is_cft
    cft_pour_d_mm, cft_vent_d_mm = compute_cft_diaphragm_holes_mm(d_c, bf_c, tf_c, ax["tw_col"]) if col_is_cft else (0.0, 0.0)
    # بند 10-3-3-3-10-الف و 10-3-5-7-4: در ستون BOX/CFT دیافراگم پیوستگی داخلی همواره الزامی است
    cp_needed = is_box_col or (max_t > min_local_rn + 1e-6)

    t_cp_req_m = 0.0
    t_cp_sel_m = 0.0
    if cp_needed:
        if col_is_cft:
            # کسر عرض سوراخ مرکزی بتن‌ریزی در مقطع خالص دیافراگم (بند ۱۰-۳-۵-۷-۴)
            b_cp_eff = max(0.04, (bf_c - 2.0 * ax["tw_col"]) - (cft_pour_d_mm / 1000.0))
        else:
            b_cp_eff = max(0.04, d_c - 2.0 * tf_c) if is_box_col else max(0.04, bf_c - tw_eff)
        f_cp_net = max_t if is_box_col else max(0.0, max_t - min_local_rn)
        t_strength = f_cp_net / max(1e-6, fy_p * b_cp_eff)
        # بند 10-3-5-7-4 برای CFT: ضخامت ورق پیوستگی >= 1.0*tbf؛ برای سایر مقاطع: 0.50 یک‌طرفه / 0.75 دوطرفه
        t_code_min = (1.00 * crit_lb) if col_is_cft else ((0.75 if len(beam_names) >= 2 else 0.50) * crit_lb)
        # بند 10-3-3-3-10-ث-6: نسبت پهنا به ضخامت با Ry*Fy (0.56 برای یک لبه مقید H و 1.49 برای دو لبه مقید BOX)
        ry_pl = getattr(params, "plate_ry", 1.15)
        if is_box_col:
            b_sl = max(0.04, bf_c - 2.0 * tw_eff)
            t_slender_min = b_sl / (1.49 * math.sqrt(e_c / (ry_pl * fy_p)))
        else:
            b_sl = max(0.02, (bf_c - tw_eff) / 2.0)
            t_slender_min = b_sl / (0.56 * math.sqrt(e_c / (ry_pl * fy_p)))

        t_cp_req_m = max(t_strength, t_code_min, t_slender_min)
        if (
            t_cp_req_m * 1000.0 > params.max_plate_thickness_mm
            and getattr(params, "auto_upgrade_plate_to_st52", True)
            and fy_p < 350_000.0
        ):
            t_strength_52 = f_cp_net / max(1e-6, 360_000.0 * b_cp_eff)
            k_sl = 1.49 if is_box_col else 0.56
            t_slender_52 = b_sl / (k_sl * math.sqrt(e_c / (ry_pl * 360_000.0)))
            t_cp_req_m = max(t_strength_52, t_code_min, t_slender_52)
            res.warnings.append("ورق پیوستگی به ST52 ارتقا یافت تا از سقف ضخامت کارگاه تجاوز نکند.")
        t_cp_sel_m = snap_plate_thickness_m(
            t_cp_req_m,
            min_t_m=0.008,
            available_mm=params.available_plate_thicknesses_mm,
            max_t_mm=params.max_plate_thickness_mm,
        )

    checks = [
        CheckItem("برش چشمه اتصال (Panel Zone)", "10-3-3-3-9", vup, rn_pz, "kN"),
        CheckItem("خمش موضعی بال ستون", "10-2-9-10-1", max_t, rn_flange_bend, "kN"),
        CheckItem("تسلیم موضعی جان ستون", "10-2-9-10-2", max_t, rn_web_yield, "kN"),
        CheckItem("چروکیدگی جان ستون", "10-2-9-10-3", max_t, rn_web_crip, "kN"),
        CheckItem("کمانش فشاری جان ستون", "10-2-9-10-5", max_t, rn_web_buck, "kN"),
    ]

    res.sum_T_kN = round(total_t, 2)
    res.max_T_kN = round(max_t, 2)
    res.critical_beam = crit_name
    res.crit_lb_mm = round(crit_lb * 1000.0, 1)
    res.col_shear_kN = round(v_col, 2)
    res.vup_kN = round(vup, 2)
    res.pu_col_kN = round(pu_col, 2)
    res.mr_ortho_kNm = round(mr_ortho, 2)
    res.rn_panel_zone_kN = round(rn_pz, 2)
    res.pz_dcr = round(vup / rn_pz, 3) if rn_pz > 1e-6 else 999.0
    is_box_col = (col_bot.section.shape_family == "BOX") or col_is_cft
    res.is_cft = col_is_cft
    res.cft_fc_mpa = round(cft_fc_val, 1)
    res.v_conc_pz_kN = round(v_conc_pz, 2)
    res.cft_pour_hole_diam_mm = round(cft_pour_d_mm, 1)
    res.cft_vent_hole_diam_mm = round(cft_vent_d_mm, 1)
    if col_is_cft and use_cft:
        checks[0] = CheckItem("برش چشمه اتصال CFT (فولاد + هسته بتنی)", "10-2-8-10-4-پ / 10-3-2-15-ت", vup, rn_pz, "kN", f"V_conc={v_conc_pz:.0f}kN (C{cft_fc_val:.0f})")
    res.doubler_plate_needed = doubler_needed
    if doubler_needed and is_box_col:
        res.doubler_mode = "BOX_THICKER_WALL"
        tw_box_mm = round(ax["tw_col"] * 1000.0, 1)
        req_wall_m = ax["tw_col"] + t_each_req
        new_wall_mm = round(snap_plate_thickness_m(req_wall_m, min_t_m=ax["tw_col"], available_mm=params.available_plate_thicknesses_mm) * 1000.0, 1)
        res.box_pz_wall_thickness_mm = new_wall_mm
        res.t_doubler_each_mm = round(max(0.0, new_wall_mm - tw_box_mm), 1)
        res.warnings.append(
            f"در ستون BOX چسباندن ورق مضاعف بیرونی مجاز نیست؛ ضخامت جداره باکس در ناحیه چشمه اتصال از {tw_box_mm:.0f}mm به {new_wall_mm:.0f}mm افزایش یابد."
        )
    elif doubler_needed:
        res.doubler_mode = "WEB_DOUBLER_PLATE"
        res.t_doubler_each_mm = round(t_doubler_each_m * 1000.0, 1)
    else:
        res.doubler_mode = "NONE"
        res.t_doubler_each_mm = 0.0

    res.continuity_plate_needed = cp_needed
    res.continuity_mode = ("CFT_PERFORATED_DIAPHRAGM" if col_is_cft else ("INTERNAL_DIAPHRAGM" if is_box_col else "CONTINUITY_PLATE")) if cp_needed else "NONE"
    if col_is_cft and cp_needed:
        res.warnings.append(f"دیافراگم داخلی CFT (بند ۱۰-۳-۵-۷-۴): سوراخ مرکزی بتن‌ریزی Ø{cft_pour_d_mm:.0f}mm + ۴ سوراخ هواگیری Ø{cft_vent_d_mm:.0f}mm الزامی است (t_cp ≥ t_bf).")
    res.t_continuity_req_mm = round(t_cp_req_m * 1000.0, 2)
    res.t_continuity_selected_mm = round(t_cp_sel_m * 1000.0, 1)
    res.min_local_rn_kN = round(min_local_rn, 2)
    res.checks = checks
    return res


def design_panel_zone_all_joints(
    snap: StructuralModelSnapshot,
    params: DesignParameters,
    conn_results: Optional[Dict[str, ConnectionDesignResult]] = None,
) -> List[JointPanelZoneResult]:
    """اجرای کنترل چشمه اتصال و ورق پیوستگی روی تمام گره‌های مدل (بدون کرش روی گره‌های یک‌طرفه)."""
    results: List[JointPanelZoneResult] = []
    for joint in snap.joints.values():
        if not joint.column_below or (not joint.x_beams and not joint.y_beams):
            continue
        col_bot = snap.columns.get(joint.column_below)
        col_top = snap.columns.get(joint.column_above) if joint.column_above else None
        if col_bot is None:
            continue

        rx = _evaluate_panel_zone_direction(snap, joint, "X", params, conn_results)
        ry = _evaluate_panel_zone_direction(snap, joint, "Y", params, conn_results)

        results.append(
            JointPanelZoneResult(
                joint_name=joint.name,
                story=joint.story or col_bot.story,
                is_roof=joint.is_roof,
                bottom_col_name=col_bot.name,
                bottom_col_label=col_bot.label,
                bottom_col_section=col_bot.section_name,
                above_col_name=col_top.name if col_top else "Roof",
                above_col_label=col_top.label if col_top else "Roof",
                above_col_section=col_top.section_name if col_top else "Roof",
                dir_x=rx,
                dir_y=ry,
            )
        )
    return results