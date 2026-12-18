# -*- coding: utf-8 -*-
"""
design/beam_bracing.py  (نسخه ۲ — تکمیل‌شده)
طراحی و کنترل کامل مهار جانبی و پیچشی تیرهای فولادی (Beam Lateral & Torsional Bracing / Fly-Brace)
مطابق پیوست ۶ آیین‌نامه AISC 360، بندهای ۱۰-۳-۲-۸-۱ (IMF) و ۱۰-۳-۲-۸-۲ (SMF) مبحث دهم (ویرایش ۱۴۰۱)
و فصل ۱۷ آیین‌نامه ACI 318 / مبحث نهم (صفحه مدفون و گل‌میخ‌های اتصال به دال بتنی)
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, asdict
from typing import Any, Dict, List, Optional, Tuple

from config.catalogs import ANGLE_PROFILES, get_fillet_weld_limits_m
from config.project_config import DesignParameters
from core.models import BeamData, MaterialProps, SectionGeometry, StructuralModelSnapshot
from design.base import (
    CheckItem,
    calc_fillet_weld_strength_per_m,
    get_beam_sec_and_mat,
    get_plate_fy_fu,
    get_weld_fue,
    round_up_mm,
    snap_plate_thickness_m,
)


_ANGLE_MECH_PROPS: Dict[str, Tuple[float, float]] = {
    "L40x4":   (308.0,   7.8),
    "L50x5":   (480.0,   9.8),
    "L50x6":   (569.0,   9.7),
    "L60x6":   (691.0,  11.7),
    "L70x7":   (940.0,  13.7),
    "L80x8":   (1230.0, 15.6),
    "L90x9":   (1550.0, 17.6),
    "L100x8":  (1550.0, 19.6),
    "L100x10": (1920.0, 19.5),
    "L120x12": (2750.0, 23.5),
    "L150x15": (4300.0, 29.3),
    "L180x18": (6190.0, 35.2),
}


@dataclass
class BeamBracingResult:
    """خروجی کامل طراحی و کنترل مهار جانبی/پیچشی یک تیر فولادی."""
    beam_name: str
    beam_label: str
    story: str
    beam_section: str
    ductility: str
    bracing_type: str
    at_plastic_hinge: bool = False

    span_L_m: float = 0.0
    max_unbraced_before_m: float = 0.0
    d_mm: float = 0.0
    bf_mm: float = 0.0
    tf_mm: float = 0.0
    tw_mm: float = 0.0
    h0_mm: float = 0.0
    ry_mm: float = 0.0
    iy_eff_cm4: float = 0.0
    zx_cm3: float = 0.0
    fy_mpa: float = 240.0
    ry_factor: float = 1.15

    lb_max_m: float = 0.0
    bracing_needed: bool = False
    n_braces: int = 0
    paired_sides: int = 1
    actual_lb_m: float = 0.0
    brace_positions_m: List[float] = field(default_factory=list)
    secondary_brace_positions_m: List[float] = field(default_factory=list)

    mr_kNm: float = 0.0
    mbr_kNm: float = 0.0
    pbr_horiz_kN: float = 0.0
    beta_t_kNm_rad: float = 0.0
    beta_sec_unstiff_kNm_rad: float = 0.0
    beta_sec_final_kNm_rad: float = 0.0
    beta_br_req_kNm_rad: float = 0.0
    beta_br_prov_kNm_rad: float = 0.0

    stiffener_needed: bool = False
    stiffener_sides: int = 2
    stiffener_width_each_mm: float = 0.0
    stiffener_bs_total_mm: float = 0.0
    stiffener_thickness_mm: float = 0.0
    stiffener_height_mm: float = 0.0

    brace_angle_deg: float = 45.0
    brace_dx_mm: float = 0.0
    brace_dy_mm: float = 0.0
    brace_length_mm: float = 0.0
    pu_axial_kN: float = 0.0
    selected_profile: str = "-"
    profile_area_mm2: float = 0.0
    profile_rmin_mm: float = 0.0
    slenderness_klr: float = 0.0
    phi_pn_comp_kN: float = 0.0
    phi_pn_tens_kN: float = 0.0

    weld_aw_mm: float = 0.0
    weld_length_req_mm: float = 0.0
    weld_length_sel_mm: float = 0.0

    embed_plate_l_mm: float = 150.0
    embed_plate_w_mm: float = 150.0
    embed_plate_t_mm: float = 10.0
    stud_vu_kN: float = 0.0
    stud_tu_kN: float = 0.0
    stud_count: int = 4
    stud_diam_mm: float = 16.0
    stud_hef_mm: float = 100.0
    stud_interaction_dcr: float = 0.0

    checks: List[CheckItem] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)

    @property
    def max_dcr(self) -> float:
        vals = [c.dcr for c in self.checks if c.capacity > 0]
        return round(max(vals), 3) if vals else 0.0

    @property
    def is_ok(self) -> bool:
        return all(c.is_ok for c in self.checks) if self.checks else True

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["checks"] = [c.to_dict() for c in self.checks]
        d["max_dcr"] = self.max_dcr
        d["is_ok"] = self.is_ok
        return d


def _calc_angle_compression_capacity_kN(
    area_mm2: float,
    r_min_mm: float,
    length_mm: float,
    fy_mpa: float,
    e_mpa: float = 200_000.0,
    k_eff: float = 1.0,
) -> Tuple[float, float, float, float]:
    klr = (k_eff * length_mm) / max(1.0, r_min_mm)
    fe_mpa = (math.pi ** 2) * e_mpa / max(1.0, klr ** 2)
    slend_lim = 4.71 * math.sqrt(e_mpa / max(1.0, fy_mpa))
    if klr <= slend_lim:
        fcr_mpa = (0.658 ** (fy_mpa / max(1e-6, fe_mpa))) * fy_mpa
    else:
        fcr_mpa = 0.877 * fe_mpa
    phi_pn_kN = 0.90 * fcr_mpa * area_mm2 / 1000.0
    return klr, fe_mpa, fcr_mpa, phi_pn_kN


def _design_embed_plate_and_studs(
    vu_kN: float,
    tu_kN: float,
    weld_len_mm: float,
    fc_mpa: float = 25.0,
) -> Tuple[float, float, float, int, float, float, float, bool, List[CheckItem]]:
    fu_stud = 450.0
    best = None

    for n_studs, d_stud, hef, sp_mm in [
        (4, 16.0, 100.0, 100.0),
        (4, 19.0, 110.0, 110.0),
        (4, 22.0, 125.0, 120.0),
        (6, 19.0, 125.0, 110.0),
        (6, 22.0, 125.0, 120.0),
        (8, 22.0, 125.0, 120.0),
    ]:
        ase = math.pi * (d_stud ** 2) / 4.0
        phi_nsa_kN = 0.75 * n_studs * ase * fu_stud / 1000.0
        phi_vsa_kN = 0.65 * n_studs * 0.60 * ase * fu_stud / 1000.0

        an0 = 9.0 * (hef ** 2)
        n_cols = 2 if n_studs == 4 else (3 if n_studs == 6 else 4)
        anc = (3.0 * hef + sp_mm) * (3.0 * hef + (n_cols - 1) * sp_mm)
        nb_N = 10.0 * math.sqrt(max(15.0, fc_mpa)) * (hef ** 1.5)
        phi_ncb_kN = 0.65 * (anc / an0) * nb_N / 1000.0

        k_cp = 2.0 if hef >= 65.0 else 1.0
        phi_vcp_kN = 0.70 * k_cp * (anc / an0) * nb_N / 1000.0

        phi_nn = min(phi_nsa_kN, phi_ncb_kN)
        phi_vn = min(phi_vsa_kN, phi_vcp_kN)

        rt = tu_kN / max(1e-6, phi_nn)
        rv = vu_kN / max(1e-6, phi_vn)
        inter = (rt ** (5.0 / 3.0)) + (rv ** (5.0 / 3.0)) if (rt > 0.2 and rv > 0.2) else max(rt, rv)

        lp = max(
            150.0,
            round_up_mm((sp_mm * (n_cols - 1) + 90.0) / 1000.0, 10.0) * 1000.0,
            round_up_mm((weld_len_mm + 60.0) / 1000.0, 10.0) * 1000.0,
        )
        wp = max(150.0, round_up_mm((sp_mm + 90.0) / 1000.0, 10.0) * 1000.0)
        tp = 10.0 if (tu_kN <= 35.0 and d_stud <= 16.0) else (12.0 if tu_kN <= 70.0 else 15.0)
        passed = (inter <= 1.0 + 1e-6) and (rt <= 1.0 + 1e-6) and (rv <= 1.0 + 1e-6)

        chks = [
            CheckItem("کشش فولادی و مخروطی گل‌میخ‌ها", "ACI 318-17.6", round(tu_kN, 2), round(phi_nn, 2), "kN", f"{n_studs}×Ø{d_stud:.0f} (hef={hef:.0f}mm)"),
            CheckItem("برش فولادی و کنده‌شدگی گل‌میخ‌ها", "ACI 318-17.7", round(vu_kN, 2), round(phi_vn, 2), "kN", f"min(φVsa={phi_vsa_kN:.1f}, φVcp={phi_vcp_kN:.1f})"),
            CheckItem("اندرکنش کشش و برش گل‌میخ‌ها", "ACI 318-17.8", round(inter, 3), 1.0, "-", "(Tu/φNn)^(5/3) + (Vu/φVn)^(5/3) ≤ 1.0"),
        ]
        best = (lp, wp, tp, n_studs, d_stud, hef, round(inter, 3), passed, chks)
        if passed:
            break

    assert best is not None
    return best


def _find_secondary_beam_hits(fb: BeamData, story_beams: List[BeamData], tol_m: float = 0.22) -> List[float]:
    """یافتن فواصل دقیق (از ابتدای تیر) محل اتصال تیرهای فرعی/متعامد به تیر اصلی در همان طبقه."""
    x1, y1 = fb.coord_i[0], fb.coord_i[1]
    x2, y2 = fb.coord_j[0], fb.coord_j[1]
    dx, dy = x2 - x1, y2 - y1
    L2 = dx * dx + dy * dy
    if L2 < 1e-4:
        return []
    L_geom = math.sqrt(L2)
    L_ref = fb.length_real if fb.length_real > 0.1 else L_geom
    hits: List[float] = []

    for ob in story_beams:
        if ob.name == fb.name:
            continue
        for pt in (ob.coord_i, ob.coord_j):
            t = ((pt[0] - x1) * dx + (pt[1] - y1) * dy) / L2
            if 0.04 < t < 0.96:
                px, py = x1 + t * dx, y1 + t * dy
                if math.hypot(pt[0] - px, pt[1] - py) <= tol_m:
                    hits.append(round(t * L_ref, 2))

    hits.sort()
    dedup: List[float] = []
    for h in hits:
        if not dedup or (h - dedup[-1]) > 0.25:
            dedup.append(h)
    return dedup


def _compute_brace_layout(
    span_L_m: float,
    lb_max_m: float,
    secondary_hits_m: Optional[List[float]] = None,
    n_override: int = 0,
) -> Tuple[float, List[float], float]:
    sec_pts = sorted(p for p in (secondary_hits_m or []) if 0.05 < p < span_L_m - 0.05)
    nodes = [0.0] + sec_pts + [span_L_m]
    segs = [(nodes[i], nodes[i + 1], nodes[i + 1] - nodes[i]) for i in range(len(nodes) - 1)]
    max_before = max((s[2] for s in segs), default=span_L_m)

    if n_override > 0:
        positions = [round(span_L_m * (i / float(n_override + 1)), 2) for i in range(1, n_override + 1)]
        all_pts = sorted(set([0.0] + sec_pts + positions + [span_L_m]))
        max_after = max(all_pts[i + 1] - all_pts[i] for i in range(len(all_pts) - 1))
        return round(max_before, 2), positions, round(max_after, 2)

    positions: List[float] = []
    max_after = 0.0
    for x0, x1, seg_len in segs:
        if seg_len > lb_max_m + 1e-4:
            k_need = max(1, int(math.ceil(seg_len / max(0.15, lb_max_m))) - 1)
            sub_len = seg_len / float(k_need + 1)
            for j in range(1, k_need + 1):
                positions.append(round(x0 + j * sub_len, 2))
            max_after = max(max_after, sub_len)
        else:
            max_after = max(max_after, seg_len)

    return round(max_before, 2), sorted(positions), round(max_after, 2)


def design_beam_bracing_single(
    beam_name: str,
    beam_label: str,
    story: str,
    sec: SectionGeometry,
    mat: MaterialProps,
    span_L_m: float,
    params: DesignParameters,
    ductility: str = "SMF",
    bracing_type: str = "NODAL_TORSIONAL",
    n_braces_override: int = 0,
    brace_angle_deg: float = 45.0,
    cb: float = 1.0,
    at_plastic_hinge: bool = False,
    fc_slab_mpa: float = 25.0,
    cd_factor: float = 1.0,
    secondary_hits_m: Optional[List[float]] = None,
    allow_paired_double_sided: bool = True,
) -> BeamBracingResult:
    """طراحی و کنترل کامل مهار جانبی/پیچشی یک تیر فولادی مطابق AISC 360 پیوست ۶ و مبحث ۱۰ ویرایش ۱۴۰۱."""
    duc = ductility.upper()
    btype = bracing_type.upper()

    d_mm = sec.d * 1000.0
    bf_mm = sec.bf * 1000.0
    tf_mm = sec.tf * 1000.0
    tw_mm = sec.tw * 1000.0
    hw_mm = max(10.0, d_mm - 2.0 * tf_mm)
    h0_mm = max(20.0, d_mm - tf_mm)

    area_mm2 = (sec.area * 1e6) if sec.area > 1e-6 else (2.0 * bf_mm * tf_mm + hw_mm * tw_mm)
    iy_mm4 = (sec.i22 * 1e12) if sec.i22 > 1e-9 else (2.0 * tf_mm * (bf_mm ** 3) / 12.0 + hw_mm * (tw_mm ** 3) / 12.0)
    ry_mm = (sec.r22 * 1000.0) if sec.r22 > 1e-6 else math.sqrt(iy_mm4 / max(1.0, area_mm2))
    zx_mm3 = (sec.z33 * 1e9) if sec.z33 > 1e-9 else (bf_mm * tf_mm * (d_mm - tf_mm) + 0.25 * tw_mm * (hw_mm ** 2))
    iy_eff_mm4 = 2.0 * tf_mm * (bf_mm ** 3) / 12.0

    fy_mpa = mat.fy_mpa if mat.fy_mpa > 0 else 240.0
    e_mpa = (mat.e / 1000.0) if mat.e > 1e5 else 200_000.0
    ry_fac = mat.ry if mat.ry > 0 else 1.15
    fue_kN_m2 = get_weld_fue(params)
    fy_p_kN_m2, _ = get_plate_fy_fu(params)
    fy_p_mpa = fy_p_kN_m2 / 1000.0

    k_lb = 0.095 if duc == "SMF" else 0.19
    lb_max_m = k_lb * (ry_mm / 1000.0) * (e_mpa / max(1.0, ry_fac * fy_mpa))

    sec_hits = list(secondary_hits_m or [])
    max_before_m, brace_positions, actual_lb_m = _compute_brace_layout(
        span_L_m, lb_max_m, secondary_hits_m=sec_hits, n_override=int(n_braces_override or 0)
    )
    bracing_needed = (max_before_m > lb_max_m + 1e-4) or (n_braces_override > 0)
    n_braces = len(brace_positions)

    mr_kNm = ry_fac * fy_mpa * zx_mm3 * 1e-6
    alpha_br = 0.06 if at_plastic_hinge else 0.02

    res = BeamBracingResult(
        beam_name=beam_name, beam_label=beam_label, story=story, beam_section=sec.name,
        ductility=duc, bracing_type=btype, at_plastic_hinge=at_plastic_hinge,
        span_L_m=round(span_L_m, 3), max_unbraced_before_m=max_before_m,
        d_mm=round(d_mm, 1), bf_mm=round(bf_mm, 1), tf_mm=round(tf_mm, 1), tw_mm=round(tw_mm, 1),
        h0_mm=round(h0_mm, 1), ry_mm=round(ry_mm, 2), iy_eff_cm4=round(iy_eff_mm4 / 1e4, 1),
        zx_cm3=round(zx_mm3 / 1e3, 1), fy_mpa=round(fy_mpa, 1), ry_factor=round(ry_fac, 2),
        lb_max_m=round(lb_max_m, 2), bracing_needed=bracing_needed,
        n_braces=n_braces, paired_sides=1, actual_lb_m=actual_lb_m,
        brace_positions_m=brace_positions, secondary_brace_positions_m=sec_hits,
        mr_kNm=round(mr_kNm, 2), brace_angle_deg=round(brace_angle_deg, 1),
    )

    checks: List[CheckItem] = [
        CheckItem(
            f"فاصله مهارهای جانبی (Lb ≤ Lb,max — {duc})",
            "10-3-2-8-2" if duc == "SMF" else "10-3-2-8-1",
            round(actual_lb_m, 3), round(lb_max_m, 3), "m",
            f"{k_lb}*ry*E/(Ry*Fy) | n={n_braces} (تیرفرعی: {len(sec_hits)})",
        )
    ]
    warnings: List[str] = []

    if n_braces <= 0:
        res.checks = checks
        res.warnings = warnings
        return res

    L_mm = span_L_m * 1000.0
    Lbr_mm = actual_lb_m * 1000.0
    mr_Nmm = mr_kNm * 1e6
    theta_rad = math.radians(max(20.0, min(70.0, brace_angle_deg)))
    n_eff_torsion = max(1, n_braces + len(sec_hits))

    if btype == "NODAL_TORSIONAL":
        mbr_kNm = alpha_br * mr_kNm
        fh_total_kN = mbr_kNm / (h0_mm / 1000.0)
        beta_t_Nmm = (1.0 / 0.75) * (2.4 * L_mm * (mr_Nmm ** 2)) / max(1.0, float(n_eff_torsion) * e_mpa * iy_eff_mm4 * (cb ** 2))
        beta_sec0_Nmm = (3.3 * e_mpa / h0_mm) * (1.5 * h0_mm * (tw_mm ** 3) / 12.0)

        stiff_needed = beta_sec0_Nmm <= 1.25 * beta_t_Nmm
        t_st_mm = b_each_mm = bs_tot_mm = 0.0
        beta_sec_Nmm = beta_sec0_Nmm

        if stiff_needed:
            b_avail_each = max(35.0, math.floor(((bf_mm - tw_mm) / 2.0 - 5.0) / 5.0) * 5.0)
            t_st_mm = snap_plate_thickness_m(
                max(tw_mm, 8.0) / 1000.0,
                min_t_m=0.008,
                available_mm=params.available_plate_thicknesses_mm,
                max_t_mm=params.max_plate_thickness_mm,
            ) * 1000.0
            target_beta_sec = 1.50 * beta_t_Nmm
            i_web = 1.5 * h0_mm * (tw_mm ** 3) / 12.0
            i_st_req = max(0.0, (target_beta_sec * h0_mm / (3.3 * e_mpa)) - i_web)
            bs_req = (12.0 * i_st_req / max(1.0, t_st_mm)) ** (1.0 / 3.0) if i_st_req > 0 else 80.0
            b_each_mm = min(b_avail_each, max(50.0, round_up_mm((bs_req / 2.0) / 1000.0, 5.0) * 1000.0))
            bs_tot_mm = 2.0 * b_each_mm
            beta_sec_Nmm = (3.3 * e_mpa / h0_mm) * (i_web + t_st_mm * (bs_tot_mm ** 3) / 12.0)

            if beta_sec_Nmm <= 1.25 * beta_t_Nmm:
                t_need = 12.0 * max(1.0, (1.50 * beta_t_Nmm * h0_mm / (3.3 * e_mpa)) - i_web) / max(1.0, bs_tot_mm ** 3)
                t_st_mm = snap_plate_thickness_m(
                    max(t_need, t_st_mm) / 1000.0,
                    min_t_m=0.008,
                    available_mm=params.available_plate_thicknesses_mm,
                    max_t_mm=params.max_plate_thickness_mm,
                ) * 1000.0
                beta_sec_Nmm = (3.3 * e_mpa / h0_mm) * (i_web + t_st_mm * (bs_tot_mm ** 3) / 12.0)

        if beta_sec_Nmm <= beta_t_Nmm + 1e-3:
            beta_br_req_Nmm = 1e15
            warnings.append("سختی اعوجاجی جان (β_sec) حتی با سخت‌کننده از β_T کمتر است؛ تعداد نقاط مهار (n) را افزایش دهید.")
        else:
            beta_br_req_Nmm = beta_t_Nmm / (1.0 - (beta_t_Nmm / beta_sec_Nmm))

        checks.append(
            CheckItem(
                "سختی اعوجاجی جان و سخت‌کننده (βsec > βT)",
                "AISC 360 App.6",
                round(beta_t_Nmm / 1e6, 1), round(beta_sec_Nmm / 1e6, 1), "kN·m/rad",
                f"Stiff: 2×{b_each_mm:.0f}×{t_st_mm:.0f}mm" if stiff_needed else "جان بدون سخت‌کننده کافی است",
            )
        )

        dy_mm = d_mm
        dx_mm = round(dy_mm / math.tan(theta_rad), 1)
        L_brace_mm = round_up_mm(math.hypot(dx_mm, dy_mm) / 1000.0, 10.0) * 1000.0

        side_candidates = (1, 2) if allow_paired_double_sided else (1,)
        final_sol = None

        for sides in side_candidates:
            fh_each_kN = fh_total_kN / float(sides)
            pu_each_kN = fh_each_kN / max(0.25, math.cos(theta_rad))

            chosen_ang = None
            for prof in ANGLE_PROFILES:
                pname = prof["name"]
                if pname not in _ANGLE_MECH_PROPS:
                    continue
                a_mm2, rmin = _ANGLE_MECH_PROPS[pname]
                klr, _fe, _fcr, phi_pc = _calc_angle_compression_capacity_kN(a_mm2, rmin, L_brace_mm, fy_p_mpa, e_mpa, k_eff=1.0)
                phi_pt = 0.90 * fy_p_mpa * a_mm2 / 1000.0
                beta_prov_Nmm = float(sides) * (e_mpa * a_mm2 * (math.cos(theta_rad) ** 2) / max(1.0, L_brace_mm)) * (h0_mm ** 2)
                chosen_ang = (prof, a_mm2, rmin, klr, phi_pc, phi_pt, beta_prov_Nmm)
                if klr <= 200.0 and phi_pc >= pu_each_kN and phi_pt >= pu_each_kN and beta_prov_Nmm >= beta_br_req_Nmm:
                    break

            prof, a_mm2, rmin, klr, phi_pc, phi_pt, beta_prov_Nmm = chosen_ang

            t_ang_mm = float(prof["t_mm"])
            aw_min_m, aw_max_m = get_fillet_weld_limits_m(t_ang_mm / 1000.0, 0.010)
            aw_mm = max(3.0, min(aw_max_m * 1000.0, max(aw_min_m * 1000.0, t_ang_mm - 1.0)))
            phi_rn_weld_kN_m = calc_fillet_weld_strength_per_m(aw_mm / 1000.0, fue_kN_m2, phi=0.75)
            lw_req_mm = (pu_each_kN / max(1e-6, phi_rn_weld_kN_m)) * 1000.0
            lw_sel_mm = max(40.0, round_up_mm(lw_req_mm / 1000.0, 5.0) * 1000.0)
            weld_cap_kN = phi_rn_weld_kN_m * (lw_sel_mm / 1000.0)

            vu_stud = pu_each_kN * math.cos(theta_rad)
            tu_stud = pu_each_kN * math.sin(theta_rad)
            lp_m, wp_m, tp_m, n_st, d_st, hef_st, inter_dcr, studs_ok, stud_chks = _design_embed_plate_and_studs(
                vu_stud, tu_stud, lw_sel_mm, fc_mpa=fc_slab_mpa
            )
            ang_ok = (klr <= 200.0) and (phi_pc >= pu_each_kN) and (phi_pt >= pu_each_kN) and (beta_prov_Nmm >= beta_br_req_Nmm)
            final_sol = (
                sides, pu_each_kN, prof, a_mm2, rmin, klr, phi_pc, phi_pt, beta_prov_Nmm,
                aw_mm, lw_req_mm, lw_sel_mm, weld_cap_kN,
                vu_stud, tu_stud, lp_m, wp_m, tp_m, n_st, d_st, hef_st, inter_dcr, stud_chks,
            )
            if studs_ok and ang_ok:
                break

        (
            sides, pu_each_kN, prof, a_mm2, rmin, klr, phi_pc, phi_pt, beta_prov_Nmm,
            aw_mm, lw_req_mm, lw_sel_mm, weld_cap_kN,
            vu_stud, tu_stud, lp_m, wp_m, tp_m, n_st, d_st, hef_st, inter_dcr, stud_chks,
        ) = final_sol

        if sides == 2:
            warnings.append("به‌علت نیروی کششی زیاد در دال بتنی، مهاربند به‌صورت جفتی دوطرفه (چپ و راست بال پایین) طراحی شد.")

        prof_tag = f"2×{prof['name']} (دوطرفه)" if sides == 2 else prof["name"]
        checks.extend([
            CheckItem("سختی پیچشی عضو مهاربند (βbr,prov ≥ βbr,req)", "AISC 360 App.6", round(beta_br_req_Nmm / 1e6, 1), round(beta_prov_Nmm / 1e6, 1), "kN·m/rad", f"{prof_tag} (L={L_brace_mm:.0f}mm)"),
            CheckItem("لاغری عضو مهاربند (KL/r ≤ 200)", "10-2-5", round(klr, 1), 200.0, "-", f"r_min={rmin:.1f}mm"),
            CheckItem("مقاومت فشاری هر عضو مهاربند (φcPn ≥ Pu)", "10-2-5-2", round(pu_each_kN, 2), round(phi_pc, 2), "kN", prof_tag),
            CheckItem("مقاومت کششی هر عضو مهاربند (φtPn ≥ Pu)", "10-2-4-2", round(pu_each_kN, 2), round(phi_pt, 2), "kN", "0.9*Fy*Ag"),
            CheckItem("جوش گوشه نبشی به صفحه مدفون و بال", "10-2-9-2", round(pu_each_kN, 2), round(weld_cap_kN, 2), "kN", f"aw={aw_mm:.0f}mm, L={lw_sel_mm:.0f}mm"),
        ])
        checks.extend(stud_chks)

        res.paired_sides = sides
        res.mbr_kNm = round(mbr_kNm, 2)
        res.pbr_horiz_kN = round(fh_total_kN, 2)
        res.beta_t_kNm_rad = round(beta_t_Nmm / 1e6, 1)
        res.beta_sec_unstiff_kNm_rad = round(beta_sec0_Nmm / 1e6, 1)
        res.beta_sec_final_kNm_rad = round(beta_sec_Nmm / 1e6, 1)
        res.beta_br_req_kNm_rad = round(min(1e9, beta_br_req_Nmm / 1e6), 1)
        res.beta_br_prov_kNm_rad = round(beta_prov_Nmm / 1e6, 1)
        res.stiffener_needed = stiff_needed
        res.stiffener_width_each_mm = round(b_each_mm, 1)
        res.stiffener_bs_total_mm = round(bs_tot_mm, 1)
        res.stiffener_thickness_mm = round(t_st_mm, 1)
        res.stiffener_height_mm = round(hw_mm, 1)
        res.brace_dx_mm = round(dx_mm, 1)
        res.brace_dy_mm = round(dy_mm, 1)
        res.brace_length_mm = round(L_brace_mm, 1)
        res.pu_axial_kN = round(pu_each_kN, 2)
        res.selected_profile = prof_tag
        res.profile_area_mm2 = a_mm2
        res.profile_rmin_mm = rmin
        res.slenderness_klr = round(klr, 1)
        res.phi_pn_comp_kN = round(phi_pc, 2)
        res.phi_pn_tens_kN = round(phi_pt, 2)
        res.weld_aw_mm = round(aw_mm, 1)
        res.weld_length_req_mm = round(lw_req_mm, 1)
        res.weld_length_sel_mm = round(lw_sel_mm, 1)
        res.embed_plate_l_mm = lp_m
        res.embed_plate_w_mm = wp_m
        res.embed_plate_t_mm = tp_m
        res.stud_vu_kN = round(vu_stud, 2)
        res.stud_tu_kN = round(tu_stud, 2)
        res.stud_count = n_st
        res.stud_diam_mm = d_st
        res.stud_hef_mm = hef_st
        res.stud_interaction_dcr = inter_dcr

    else:
        is_panel = (btype == "PANEL_LATERAL")
        pbr_kN = alpha_br * (mr_kNm / (h0_mm / 1000.0)) * cd_factor
        k_stiff = 4.0 if is_panel else 10.0
        beta_lat_kN_m = (1.0 / 0.75) * (k_stiff * mr_kNm * cd_factor) / ((Lbr_mm / 1000.0) * (h0_mm / 1000.0))

        L_lat_mm = 1500.0
        chosen_ang = None
        for prof in ANGLE_PROFILES:
            pname = prof["name"]
            if pname not in _ANGLE_MECH_PROPS:
                continue
            a_mm2, rmin = _ANGLE_MECH_PROPS[pname]
            klr, _fe, _fcr, phi_pc = _calc_angle_compression_capacity_kN(a_mm2, rmin, L_lat_mm, fy_p_mpa, e_mpa, k_eff=1.0)
            phi_pt = 0.90 * fy_p_mpa * a_mm2 / 1000.0
            beta_prov_kN_m = (e_mpa * a_mm2 / max(1.0, L_lat_mm))
            chosen_ang = (prof, a_mm2, rmin, klr, phi_pc, phi_pt, beta_prov_kN_m)
            if klr <= 200.0 and phi_pc >= pbr_kN and phi_pt >= pbr_kN and beta_prov_kN_m >= beta_lat_kN_m:
                break

        prof, a_mm2, rmin, klr, phi_pc, phi_pt, beta_prov_kN_m = chosen_ang
        checks.extend([
            CheckItem(f"سختی جانبی ({'پانلی' if is_panel else 'نقطه‌ای'})", "AISC 360 App.6", round(beta_lat_kN_m, 1), round(beta_prov_kN_m, 1), "kN/m", f"k={k_stiff:.0f}, Cd={cd_factor}"),
            CheckItem("لاغری عضو مهار جانبی (KL/r ≤ 200)", "10-2-5", round(klr, 1), 200.0, "-", f"{prof['name']} (L={L_lat_mm:.0f}mm)"),
            CheckItem("مقاومت فشاری مهار جانبی", "10-2-5-2", round(pbr_kN, 2), round(phi_pc, 2), "kN", prof["name"]),
            CheckItem("مقاومت کششی مهار جانبی", "10-2-4-2", round(pbr_kN, 2), round(phi_pt, 2), "kN", "0.9*Fy*Ag"),
        ])

        res.pbr_horiz_kN = round(pbr_kN, 2)
        res.pu_axial_kN = round(pbr_kN, 2)
        res.beta_br_req_kNm_rad = round(beta_lat_kN_m, 1)
        res.beta_br_prov_kNm_rad = round(beta_prov_kN_m, 1)
        res.brace_length_mm = L_lat_mm
        res.selected_profile = prof["name"]
        res.profile_area_mm2 = a_mm2
        res.profile_rmin_mm = rmin
        res.slenderness_klr = round(klr, 1)
        res.phi_pn_comp_kN = round(phi_pc, 2)
        res.phi_pn_tens_kN = round(phi_pt, 2)

    res.checks = checks
    res.warnings = warnings
    return res


def design_beam_bracing_all(
    snap: StructuralModelSnapshot,
    params: DesignParameters,
    bracing_type: str = "NODAL_TORSIONAL",
    brace_angle_deg: float = 45.0,
    at_plastic_hinge: bool = False,
    fc_slab_mpa: float = 25.0,
    fixed_only: bool = True,
    consider_secondary_beams: bool = True,
) -> List[BeamBracingResult]:
    """اسکن و طراحی یکجای مهار جانبی/پیچشی روی کل تیرهای قاب خمشی مدل ETABS (با تشخیص خودکار تیرهای فرعی)."""
    by_story: Dict[str, List[BeamData]] = {}
    for b in snap.beams.values():
        by_story.setdefault(b.story, []).append(b)

    results: List[BeamBracingResult] = []
    for bm in snap.beams.values():
        if fixed_only and bm.pin_status != "Fixed":
            continue
        if bm.section is None or not bm.section.is_valid_geometry:
            continue
        if bm.section.tf <= 1e-4 or bm.section.tw <= 1e-4 or bm.section.shape_family in ("PIPE", "RECT"):
            continue
        if bm.length_real <= 0.2:
            continue

        duc = params.ductility_x if bm.direction == "X" else params.ductility_y
        sec_hits = _find_secondary_beam_hits(bm, by_story.get(bm.story, [])) if consider_secondary_beams else []
        try:
            sec, mat = get_beam_sec_and_mat(bm, params)
            r = design_beam_bracing_single(
                beam_name=bm.name, beam_label=bm.label, story=bm.story,
                sec=sec, mat=mat, span_L_m=bm.length_real, params=params,
                ductility=duc, bracing_type=bracing_type,
                brace_angle_deg=brace_angle_deg, at_plastic_hinge=at_plastic_hinge,
                fc_slab_mpa=fc_slab_mpa, secondary_hits_m=sec_hits,
            )
            results.append(r)
        except Exception:
            continue

    # اولویت مرتب‌سازی: ۱) نیازمند مهار، ۲) ردشده‌ها (NG) همیشه در صدر، ۳) بیشترین DCR، ۴) بیشترین تعداد مهار
    results.sort(key=lambda x: (not x.bracing_needed, x.is_ok, -x.max_dcr, -x.n_braces, x.story, x.beam_label))
    return results