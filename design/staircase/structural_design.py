# -*- coding: utf-8 -*-
"""
design/staircase/structural_design.py
تحلیل دقیق سازه‌ای و طراحی تیر شمشیری Z-شکل، ورق تقویتی گوشه شکستگی و تیر نیم‌طبقه (تیر پاگرد)
مطابق مبحث دهم مقررات ملی ساختمان / AISC 360 فصل‌های F2, G2, H1
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, asdict
from typing import Any, Dict, List, Optional, Tuple

from config.catalogs import STEEL_MATERIALS_CATALOG
from design.base import CheckItem, round_up_mm
from design.staircase.models import (
    IPE_STAIR_ORDER,
    STAIR_PROFILE_CATALOG,
    StairArchitectureResult,
    StairConfigInput,
    StairLoadingResult,
)


# ==============================================================================
# ۱. دیتامدل‌های خروجی طراحی سازه‌ای (شمشیری، گوشه شکستگی و تیر پاگرد)
# ==============================================================================
@dataclass
class LTBCheckDetails:
    """جزئیات کامل محاسبات کمانش جانبی-پیچشی (LTB) برای چاپ تشریحی MathCAD در Word."""
    case_label: str
    lb_cm: float
    lp_cm: float
    lr_cm: float
    rts_cm: float
    j_cm4: float
    h0_cm: float
    cb: float
    zone: str                             # "ZONE_1_PLASTIC" | "ZONE_2_INELASTIC" | "ZONE_3_ELASTIC"
    fcr_mpa: float
    mp_kNm: float
    mn_kNm: float
    phi_mn_kNm: float
    mu_kNm: float
    dcr: float
    is_ok: bool

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class KinkPlateDesign:
    """طراحی ورق تقویتی جان در گوشه‌های شکستگی Z-شکل شمشیری."""
    bend_angle_deg: float
    m_kink_kNm: float
    f_kick_kN: float                      # نیروی عمود بر بال در محل شکستگی: 2*(M_kink/h0)*sin(θ/2)
    plate_needed: bool
    plate_sides: int
    plate_thickness_mm: float
    plate_height_mm: float
    plate_length_mm: float
    weld_aw_mm: float
    cjp_flange_note: str = "جوش نفوذی کامل (CJP) در محل اتصال دو قطعه بال پس از برش لچکی"

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class StringerDesignResult:
    """نتیجه کامل تحلیل و طراحی یک تیر شمشیری Z-شکل راهپله فولادی."""
    profile_name: str
    steel_grade: str
    fy_mpa: float
    fu_mpa: float
    e_mpa: float

    l1_m: float
    l2_m: float
    l3_m: float
    total_span_L_m: float
    slope_angle_deg: float

    r_left_dead_kN: float
    r_right_dead_kN: float
    r_left_live_kN: float
    r_right_live_kN: float
    r_left_u_kN: float
    r_right_u_kN: float
    vu_max_kN: float
    mu_max_kNm: float
    x_mmax_m: float
    ma_kNm: float
    mb_kNm: float
    mc_kNm: float
    nu_axial_kN: float

    ltb_unbraced: LTBCheckDetails
    ltb_kink_braced: LTBCheckDetails
    lateral_bracing_recommended: bool
    governing_ltb: LTBCheckDetails

    phi_vn_kN: float
    phi_pn_axial_kN: float
    pm_interaction_dcr: float
    delta_live_mm: float
    delta_live_limit_mm: float
    delta_total_mm: float
    delta_total_limit_mm: float

    kink_plate: KinkPlateDesign

    diagram_x_m: List[float] = field(default_factory=list)
    diagram_v_kN: List[float] = field(default_factory=list)
    diagram_m_kNm: List[float] = field(default_factory=list)
    diagram_defl_live_mm: List[float] = field(default_factory=list)

    checks: List[CheckItem] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)

    @property
    def max_dcr(self) -> float:
        vals = [c.dcr for c in self.checks if c.capacity > 0]
        return round(max(vals), 3) if vals else 0.0

    @property
    def is_ok(self) -> bool:
        return all(c.is_ok for c in self.checks)

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["ltb_unbraced"] = self.ltb_unbraced.to_dict()
        d["ltb_kink_braced"] = self.ltb_kink_braced.to_dict()
        d["governing_ltb"] = self.governing_ltb.to_dict()
        d["kink_plate"] = self.kink_plate.to_dict()
        d["checks"] = [c.to_dict() for c in self.checks]
        d["max_dcr"] = self.max_dcr
        d["is_ok"] = self.is_ok
        return d


@dataclass
class LandingBeamDesignResult:
    """نتیجه طراحی تیر نیم‌طبقه (تیر پاگرد میانی) تحت بارهای نقطه‌ای شمشیری‌ها."""
    profile_name: str
    span_m: float
    n_stringer_loads: int
    p_dead_each_kN: float
    p_live_each_kN: float
    p_u_each_kN: float
    wall_dead_kN_m: float
    vu_max_kN: float
    mu_max_kNm: float
    phi_mn_kNm: float
    phi_vn_kN: float
    delta_live_mm: float
    delta_live_limit_mm: float
    checks: List[CheckItem] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)

    @property
    def max_dcr(self) -> float:
        vals = [c.dcr for c in self.checks if c.capacity > 0]
        return round(max(vals), 3) if vals else 0.0

    @property
    def is_ok(self) -> bool:
        return all(c.is_ok for c in self.checks)

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["checks"] = [c.to_dict() for c in self.checks]
        d["max_dcr"] = self.max_dcr
        d["is_ok"] = self.is_ok
        return d


# ==============================================================================
# ۲. حل‌گر دقیق منطقه‌ای تیر با سه ناحیه بار گسترده (L1, L2, L3)
# ==============================================================================
def _solve_3zone_beam(
    l1: float,
    l2: float,
    l3: float,
    q1: float,
    q2: float,
    q3: float,
    n_pts: int = 61,
) -> Tuple[float, float, List[float], List[float], List[float], float, float]:
    """حل دقیق تعادل استاتیکی تیر دوسرمفصل با ۳ ناحیه بار گسترده (پاگرد ۱، رمپ، پاگرد ۲)."""
    L = max(0.2, l1 + l2 + l3)
    w1, x1 = q1 * l1, 0.5 * l1
    w2, x2 = q2 * l2, l1 + 0.5 * l2
    w3, x3 = q3 * l3, l1 + l2 + 0.5 * l3
    w_tot = w1 + w2 + w3

    r_right = (w1 * x1 + w2 * x2 + w3 * x3) / L
    r_left = w_tot - r_right

    def eval_vm(x: float) -> Tuple[float, float]:
        if x <= l1:
            v = r_left - q1 * x
            m = r_left * x - 0.5 * q1 * (x ** 2)
        elif x <= l1 + l2:
            xr = x - l1
            v = r_left - q1 * l1 - q2 * xr
            m = r_left * x - q1 * l1 * (x - 0.5 * l1) - 0.5 * q2 * (xr ** 2)
        else:
            x3r = x - (l1 + l2)
            v = r_left - q1 * l1 - q2 * l2 - q3 * x3r
            m = (
                r_left * x
                - q1 * l1 * (x - 0.5 * l1)
                - q2 * l2 * (x - l1 - 0.5 * l2)
                - 0.5 * q3 * (x3r ** 2)
            )
        return v, max(0.0, m)

    x_zero = 0.5 * L
    v_at_l1 = r_left - q1 * l1
    v_at_l12 = v_at_l1 - q2 * l2
    if v_at_l1 <= 0.0 and q1 > 1e-9:
        x_zero = max(0.0, min(l1, r_left / q1))
    elif v_at_l12 <= 0.0 and q2 > 1e-9:
        x_zero = max(l1, min(l1 + l2, l1 + v_at_l1 / q2))
    elif q3 > 1e-9:
        x_zero = max(l1 + l2, min(L, l1 + l2 + v_at_l12 / q3))

    _, m_max = eval_vm(x_zero)

    xs = [L * i / float(n_pts - 1) for i in range(n_pts)]
    vs, ms = [], []
    for x in xs:
        v, m = eval_vm(x)
        vs.append(round(v, 3))
        ms.append(round(m, 3))
    return r_left, r_right, xs, vs, ms, m_max, x_zero


def _integrate_deflection_mm(xs: List[float], ms_kNm: List[float], e_mpa: float, ix_cm4: float) -> Tuple[List[float], float]:
    """انتگرال‌گیری عددی دقیق معادله اویلر-برنولی (M / EI) با شرط مرزی Δ(0)=Δ(L)=0."""
    n = len(xs)
    ei_kN_m2 = (e_mpa * 1000.0) * (ix_cm4 * 1e-8)
    if ei_kN_m2 <= 1e-6 or n < 3:
        return [0.0] * n, 0.0

    theta = [0.0] * n
    for i in range(1, n):
        dx = xs[i] - xs[i - 1]
        theta[i] = theta[i - 1] + 0.5 * (ms_kNm[i - 1] + ms_kNm[i]) * dx / ei_kN_m2

    w_raw = [0.0] * n
    for i in range(1, n):
        dx = xs[i] - xs[i - 1]
        w_raw[i] = w_raw[i - 1] + 0.5 * (theta[i - 1] + theta[i]) * dx

    L = xs[-1]
    defl_mm = []
    for i in range(n):
        w_corr_m = (w_raw[-1] * (xs[i] / L)) - w_raw[i]
        defl_mm.append(round(max(0.0, w_corr_m * 1000.0), 3))
    return defl_mm, max(defl_mm)


# ==============================================================================
# ۳. کنترل دقیق کمانش جانبی-پیچشی (LTB) مطابق مبحث ۱۰ / AISC 360-F2
# ==============================================================================
def _eval_ltb_section(
    prof: Dict[str, Any],
    fy_mpa: float,
    e_mpa: float,
    lb_m: float,
    mu_kNm: float,
    cb: float,
    case_label: str,
) -> LTBCheckDetails:
    """محاسبه کامل Lp, Lr, rts, Fcr و φMn برای مقطع IPE یا UNP در طول مهارنشده Lb."""
    d_cm = prof["d_mm"] / 10.0
    tf_cm = prof["tf_mm"] / 10.0
    h0_cm = max(1.0, d_cm - tf_cm)
    ry_cm = prof["ry_cm"]
    iy_cm4 = prof["Iy_cm4"]
    sx_cm3 = prof["Sx_cm3"]
    zx_cm3 = prof["Zx_cm3"]
    j_cm4 = prof["J_cm4"]
    lb_cm = max(1.0, lb_m * 100.0)

    if prof["family"] == "UNP":
        bf_cm = prof["bf_mm"] / 10.0
        tw_cm = prof["tw_mm"] / 10.0
        cw_exact = (tf_cm * (bf_cm ** 3) * (h0_cm ** 2) / 12.0) * (
            (3.0 * bf_cm * tf_cm + 2.0 * h0_cm * tw_cm) / max(1e-6, 6.0 * bf_cm * tf_cm + h0_cm * tw_cm)
        )
        c_fac = (h0_cm / 2.0) * math.sqrt(iy_cm4 / max(1.0, cw_exact))
    else:
        c_fac = 1.0

    lp_cm = 1.76 * ry_cm * math.sqrt(e_mpa / fy_mpa)
    rts_cm = math.sqrt((iy_cm4 * h0_cm) / (2.0 * sx_cm3))
    jc_sxh0 = (j_cm4 * c_fac) / (sx_cm3 * h0_cm)
    term_07 = 0.7 * fy_mpa / e_mpa
    lr_cm = 1.95 * rts_cm * (e_mpa / (0.7 * fy_mpa)) * math.sqrt(
        jc_sxh0 + math.sqrt((jc_sxh0 ** 2) + 6.76 * (term_07 ** 2))
    )

    mp_kNm = fy_mpa * zx_cm3 * 1e-3
    mr_lim_kNm = 0.7 * fy_mpa * sx_cm3 * 1e-3

    if lb_cm <= lp_cm:
        zone = "ZONE_1_PLASTIC"
        fcr_mpa = fy_mpa
        mn_kNm = mp_kNm
    elif lb_cm <= lr_cm:
        zone = "ZONE_2_INELASTIC"
        mn_raw = cb * (mp_kNm - (mp_kNm - mr_lim_kNm) * ((lb_cm - lp_cm) / max(1e-6, lr_cm - lp_cm)))
        mn_kNm = min(mp_kNm, mn_raw)
        fcr_mpa = (mn_kNm * 1e3) / sx_cm3
    else:
        zone = "ZONE_3_ELASTIC"
        slend = lb_cm / rts_cm
        fcr_mpa = (cb * (math.pi ** 2) * e_mpa / (slend ** 2)) * math.sqrt(
            1.0 + 0.078 * jc_sxh0 * (slend ** 2)
        )
        mn_kNm = min(mp_kNm, fcr_mpa * sx_cm3 * 1e-3)

    phi_mn_kNm = 0.90 * mn_kNm
    dcr = mu_kNm / max(1e-6, phi_mn_kNm)
    return LTBCheckDetails(
        case_label=case_label,
        lb_cm=round(lb_cm, 1), lp_cm=round(lp_cm, 1), lr_cm=round(lr_cm, 1),
        rts_cm=round(rts_cm, 2), j_cm4=round(j_cm4, 2), h0_cm=round(h0_cm, 2),
        cb=round(cb, 3), zone=zone, fcr_mpa=round(fcr_mpa, 1),
        mp_kNm=round(mp_kNm, 2), mn_kNm=round(mn_kNm, 2), phi_mn_kNm=round(phi_mn_kNm, 2),
        mu_kNm=round(mu_kNm, 2), dcr=round(dcr, 3), is_ok=(dcr <= 1.0 + 1e-6),
    )


# ==============================================================================
# ۴. طراحی کامل تیر شمشیری Z-شکل (با انتخاب خودکار بهینه و ورق گوشه شکستگی)
# ==============================================================================
def _evaluate_stringer_candidate(
    prof_name: str,
    cfg: StairConfigInput,
    arch: StairArchitectureResult,
    load: StairLoadingResult,
) -> StringerDesignResult:
    """ارزیابی کامل یک پروفیل شمشیری مشخص تحت بارهای واقعی رمپ و پاگرد."""
    prof = STAIR_PROFILE_CATALOG[prof_name]
    mat_d = STEEL_MATERIALS_CATALOG.get(cfg.steel_grade.upper(), STEEL_MATERIALS_CATALOG["ST37"])
    fy_mpa, fu_mpa, e_mpa = mat_d["fy_mpa"], mat_d["fu_mpa"], mat_d["e_mpa"]

    l1 = 0.0 if cfg.floor_landing_built_with_slab else arch.landing_floor_len_m
    l2 = arch.ramp_horiz_len_m
    l3 = arch.landing_mid_len_m
    L_tot = max(0.5, l1 + l2 + l3)

    rl_d, rr_d, xs, _, ms_d, _, _ = _solve_3zone_beam(l1, l2, l3, load.q_dead_landing_per_stringer_kN_m, load.q_dead_ramp_per_stringer_kN_m, load.q_dead_landing_per_stringer_kN_m)
    rl_l, rr_l, _, _, ms_l, _, _ = _solve_3zone_beam(l1, l2, l3, load.q_live_landing_per_stringer_kN_m, load.q_live_ramp_per_stringer_kN_m, load.q_live_landing_per_stringer_kN_m)
    rl_u, rr_u, _, vs_u, ms_u, mu_max, x_mmax = _solve_3zone_beam(l1, l2, l3, load.q_u_landing_per_stringer_kN_m, load.q_u_ramp_per_stringer_kN_m, load.q_u_landing_per_stringer_kN_m)

    vu_max = max(abs(rl_u), abs(rr_u))
    theta_rad = math.radians(arch.slope_angle_deg)
    nu_axial = vu_max * math.sin(theta_rad)

    def interp_m(x_q: float) -> float:
        idx_f = (x_q / L_tot) * (len(xs) - 1)
        i0 = max(0, min(len(xs) - 2, int(idx_f)))
        frac = idx_f - i0
        return ms_u[i0] * (1.0 - frac) + ms_u[i0 + 1] * frac

    ma, mb, mc = interp_m(0.25 * L_tot), interp_m(0.50 * L_tot), interp_m(0.75 * L_tot)
    cb = min(2.5, (12.5 * mu_max) / max(1e-6, 2.5 * mu_max + 3.0 * ma + 4.0 * mb + 3.0 * mc))

    ltb_unb = _eval_ltb_section(prof, fy_mpa, e_mpa, lb_m=L_tot, mu_kNm=mu_max, cb=cb, case_label="مهارنشده (کل دهانه)")
    lb_braced_m = max(l1, arch.ramp_slope_len_m, l3) if (l1 > 0.1 or l3 > 0.1) else arch.ramp_slope_len_m
    ltb_brc = _eval_ltb_section(prof, fy_mpa, e_mpa, lb_m=lb_braced_m, mu_kNm=mu_max, cb=cb, case_label="مهارشده در دو سر رمپ (با تیرک عرضی)")

    use_braced = cfg.lateral_bracing_at_kinks or (not ltb_unb.is_ok and ltb_brc.is_ok)
    gov_ltb = ltb_brc if use_braced else ltb_unb
    bracing_rec = (not ltb_unb.is_ok) and ltb_brc.is_ok

    d_mm, tw_mm = prof["d_mm"], prof["tw_mm"]
    phi_v = 1.0 if prof["family"] == "IPE" else 0.90
    phi_vn_kN = phi_v * 0.60 * fy_mpa * (d_mm * tw_mm) / 1000.0

    area_mm2 = prof["A_cm2"] * 100.0
    lb_ax_mm = gov_ltb.lb_cm * 10.0  # طول مهارنشده واقعی (حالت مهارنشده یا مهارشده در دو سر رمپ)
    klr_ax = lb_ax_mm / max(1.0, prof["ry_cm"] * 10.0)
    fe_ax = (math.pi ** 2) * e_mpa / max(1.0, klr_ax ** 2)
    fcr_ax = ((0.658 ** (fy_mpa / fe_ax)) * fy_mpa) if klr_ax <= 4.71 * math.sqrt(e_mpa / fy_mpa) else (0.877 * fe_ax)
    phi_pn_kN = 0.90 * fcr_ax * area_mm2 / 1000.0
    pr_ratio = nu_axial / max(1e-6, phi_pn_kN)
    mr_ratio = mu_max / max(1e-6, gov_ltb.phi_mn_kNm)
    pm_dcr = (pr_ratio + (8.0 / 9.0) * mr_ratio) if pr_ratio >= 0.2 else (0.5 * pr_ratio + mr_ratio)

    defl_l_arr, delta_l_mm = _integrate_deflection_mm(xs, ms_l, e_mpa, prof["Ix_cm4"])
    _, delta_tot_mm = _integrate_deflection_mm(xs, [ms_d[i] + ms_l[i] for i in range(len(xs))], e_mpa, prof["Ix_cm4"])
    lim_l_mm = round((L_tot * 1000.0) / 360.0, 2)
    lim_tot_mm = round((L_tot * 1000.0) / 240.0, 2)

    m_kink = max(interp_m(l1) if l1 > 0.05 else 0.0, interp_m(l1 + l2) if l3 > 0.05 else 0.0)
    h0_m = max(0.08, (d_mm - prof["tf_mm"]) / 1000.0)
    f_kick_kN = 2.0 * (m_kink / h0_m) * math.sin(0.5 * theta_rad)
    t_kp_mm = max(8.0, round_up_mm((tw_mm + 2.0) / 1000.0, 2.0) * 1000.0)
    h_kp_mm = round(max(80.0, d_mm - 2.0 * prof["tf_mm"] - 10.0), 0)
    l_kp_mm = round(max(200.0, 1.5 * d_mm), 0)
    aw_kp_mm = max(5.0, min(t_kp_mm - 2.0, round(tw_mm, 0)))
    kink_plate = KinkPlateDesign(
        bend_angle_deg=arch.slope_angle_deg, m_kink_kNm=round(m_kink, 2), f_kick_kN=round(f_kick_kN, 2),
        plate_needed=(l1 > 0.05 or l3 > 0.05), plate_sides=2,
        plate_thickness_mm=t_kp_mm, plate_height_mm=h_kp_mm, plate_length_mm=l_kp_mm, weld_aw_mm=aw_kp_mm,
    )

    checks: List[CheckItem] = [
        CheckItem(f"خمش و کمانش جانبی-پیچشی ({gov_ltb.case_label})", "10-2-6-2", round(mu_max, 2), round(gov_ltb.phi_mn_kNm, 2), "kN·m", f"Lb={gov_ltb.lb_cm}cm, Cb={gov_ltb.cb}, {gov_ltb.zone}"),
        CheckItem("مقاومت برشی جان شمشیری (φvVn ≥ Vu)", "10-2-7-2", round(vu_max, 2), round(phi_vn_kN, 2), "kN", f"Aw={d_mm:.0f}×{tw_mm:.1f}mm"),
        CheckItem("اثر توأم نیروی محوری و خمش (P-M Interaction)", "10-2-8-1", round(pm_dcr, 3), 1.0, "-", f"Nu={nu_axial:.1f}kN, Mu={mu_max:.1f}kN·m (KL/r={klr_ax:.1f})"),
        CheckItem("کنترل خیز بار زنده (ΔL ≤ L/360)", "مبحث ۱۰", round(delta_l_mm, 2), lim_l_mm, "mm", f"ΔL={delta_l_mm:.2f} ≤ {lim_l_mm:.2f} mm"),
        CheckItem("کنترل خیز بار کل D+L (Δtot ≤ L/240)", "مبحث ۱۰", round(delta_tot_mm, 2), lim_tot_mm, "mm", f"Δtot={delta_tot_mm:.2f} ≤ {lim_tot_mm:.2f} mm"),
    ]

    if kink_plate.plate_needed and f_kick_kN > 0.5:
        phi_rn_kp_yield = 0.90 * fy_mpa * (2.0 * t_kp_mm * (0.5 * l_kp_mm)) / 1000.0
        phi_rn_kp_weld = 0.75 * (0.75 * 0.60 * 485.0) * (0.707 * aw_kp_mm) * (2.0 * l_kp_mm) / 1000.0
        checks.append(
            CheckItem(
                "ورق تقویتی و جوش گوشه شکستگی Z (F_kick)", "10-2-10",
                round(f_kick_kN, 2), round(min(phi_rn_kp_yield, phi_rn_kp_weld), 2), "kN",
                f"2×PL({h_kp_mm:.0f}×{l_kp_mm:.0f}×{t_kp_mm:.0f}mm) | aw={aw_kp_mm:.0f}mm",
            )
        )

    if use_braced:
        # کنترل تیرک عرضی مهار جانبی IPE120 در دو سر رمپ (AISC 360 App.6 — مهار نقطه‌ای)
        tie_p = STAIR_PROFILE_CATALOG["IPE120"]
        p_br_kN = 0.02 * mu_max / h0_m
        beta_br_req = (1.0 / 0.75) * (10.0 * mu_max) / max(0.3, (lb_braced_m * h0_m))
        l_tie_mm = max(500.0, (arch.flight_width_m - prof["bf_mm"] / 1000.0) * 1000.0)
        klr_t = l_tie_mm / (tie_p["ry_cm"] * 10.0)
        fe_t = (math.pi ** 2) * e_mpa / max(1.0, klr_t ** 2)
        fcr_t = ((0.658 ** (fy_mpa / fe_t)) * fy_mpa) if klr_t <= 4.71 * math.sqrt(e_mpa / fy_mpa) else (0.877 * fe_t)
        phi_pc_tie = 0.90 * fcr_t * (tie_p["A_cm2"] * 100.0) / 1000.0
        beta_prov_tie = (e_mpa * (tie_p["A_cm2"] * 100.0)) / l_tie_mm  # N/mm == kN/m
        checks.append(
            CheckItem(
                "تیرک عرضی مهار جانبی (IPE120 — مقاومت و سختی)", "AISC 360 App.6",
                round(p_br_kN, 2), round(phi_pc_tie, 2), "kN",
                f"Pbr={p_br_kN:.2f}kN | βreq={beta_br_req:.0f} ≤ βprov={beta_prov_tie:.0f} kN/m",
                passed=(p_br_kN <= phi_pc_tie and beta_br_req <= beta_prov_tie),
            )
        )

    warnings: List[str] = []
    if bracing_rec and not cfg.lateral_bracing_at_kinks:
        warnings.append(
            f"مقطع {prof_name} در حالت مهارنشده (Lb={ltb_unb.lb_cm:.0f}cm) جواب نمی‌دهد (φMn={ltb_unb.phi_mn_kNm:.1f} < Mu={mu_max:.1f})؛ "
            f"اجرای تیرک عرضی مهار جانبی در ابتدا و انتهای رمپ (Lb={ltb_brc.lb_cm:.0f}cm) الزامی است."
        )

    return StringerDesignResult(
        profile_name=prof_name, steel_grade=cfg.steel_grade.upper(),
        fy_mpa=fy_mpa, fu_mpa=fu_mpa, e_mpa=e_mpa,
        l1_m=round(l1, 3), l2_m=round(l2, 3), l3_m=round(l3, 3), total_span_L_m=round(L_tot, 3),
        slope_angle_deg=arch.slope_angle_deg,
        r_left_dead_kN=round(rl_d, 2), r_right_dead_kN=round(rr_d, 2),
        r_left_live_kN=round(rl_l, 2), r_right_live_kN=round(rr_l, 2),
        r_left_u_kN=round(rl_u, 2), r_right_u_kN=round(rr_u, 2),
        vu_max_kN=round(vu_max, 2), mu_max_kNm=round(mu_max, 2), x_mmax_m=round(x_mmax, 3),
        ma_kNm=round(ma, 2), mb_kNm=round(mb, 2), mc_kNm=round(mc, 2),
        nu_axial_kN=round(nu_axial, 2),
        ltb_unbraced=ltb_unb, ltb_kink_braced=ltb_brc,
        lateral_bracing_recommended=bracing_rec, governing_ltb=gov_ltb,
        phi_vn_kN=round(phi_vn_kN, 2), phi_pn_axial_kN=round(phi_pn_kN, 2),
        pm_interaction_dcr=round(pm_dcr, 3),
        delta_live_mm=round(delta_l_mm, 2), delta_live_limit_mm=lim_l_mm,
        delta_total_mm=round(delta_tot_mm, 2), delta_total_limit_mm=lim_tot_mm,
        kink_plate=kink_plate,
        diagram_x_m=[round(x, 3) for x in xs],
        diagram_v_kN=vs_u, diagram_m_kNm=ms_u, diagram_defl_live_mm=defl_l_arr,
        checks=checks, warnings=warnings,
    )


def design_stringer(
    cfg: StairConfigInput,
    arch: StairArchitectureResult,
    load: StairLoadingResult,
) -> StringerDesignResult:
    """انتخاب خودکار اقتصادی‌ترین مقطع IPE یا بررسی دقیق مقطع انتخابی کاربر."""
    ov = cfg.stringer_profile_override.upper()
    if ov != "AUTO" and ov in STAIR_PROFILE_CATALOG:
        return _evaluate_stringer_candidate(ov, cfg, arch, load)

    best: Optional[StringerDesignResult] = None
    for pname in IPE_STAIR_ORDER:
        cand = _evaluate_stringer_candidate(pname, cfg, arch, load)
        best = cand
        if cand.is_ok:
            return cand
    assert best is not None
    return best


# ==============================================================================
# ۵. طراحی تیر نیم‌طبقه (تیر پاگرد میانی) تحت بارهای نقطه‌ای شمشیری‌ها
# ==============================================================================
def design_landing_beam(
    cfg: StairConfigInput,
    arch: StairArchitectureResult,
    stringer: StringerDesignResult,
    wall_dead_kN_m: float = 4.5,
) -> LandingBeamDesignResult:
    """طراحی تیر افقی نیم‌طبقه (تکیه‌گاه پاگرد میانی) با اتصال مفصلی دو سر به ستون/ستونک."""
    span = max(1.0, arch.used_width_m if arch.used_width_m > 0.5 else arch.box_width_clear_m)
    n_str_tot = max(2, int(cfg.stringers_per_flight) * (2 if arch.n_flights >= 2 else 1))
    mat_d = STEEL_MATERIALS_CATALOG.get(cfg.steel_grade.upper(), STEEL_MATERIALS_CATALOG["ST37"])
    fy_mpa, e_mpa = mat_d["fy_mpa"], mat_d["e_mpa"]

    p_d, p_l, p_u = stringer.r_right_dead_kN, stringer.r_right_live_kN, stringer.r_right_u_kN
    q_wall_u = 1.2 * wall_dead_kN_m

    if arch.n_flights >= 2 and n_str_tot == 4:
        pts_x = [0.08, arch.flight_width_m - 0.05, span - arch.flight_width_m + 0.05, span - 0.08]
    else:
        pts_x = [span * (i + 1) / float(n_str_tot + 1) for i in range(n_str_tot)]

    r_u = 0.5 * (n_str_tot * p_u + q_wall_u * span)
    mu_max = round(sum(p_u * min(x, span - x) for x in pts_x) * 0.5 + q_wall_u * (span ** 2) / 8.0, 2)
    vu_max = round(r_u, 2)

    ov = cfg.landing_beam_profile_override.upper()
    candidates = [ov] if (ov != "AUTO" and ov in STAIR_PROFILE_CATALOG) else IPE_STAIR_ORDER

    best_res: Optional[LandingBeamDesignResult] = None
    for pname in candidates:
        prof = STAIR_PROFILE_CATALOG[pname]
        sw_kN_m = prof["w_kg_m"] * 9.80665 / 1000.0
        q_dist_d = wall_dead_kN_m + sw_kN_m
        q_dist_u = 1.2 * q_dist_d
        vu_cand = round(0.5 * (n_str_tot * p_u + q_dist_u * span), 2)
        mu_cand = round(sum(p_u * min(x, span - x) for x in pts_x) * 0.5 + q_dist_u * (span ** 2) / 8.0, 2)

        lb_m = min(span, max(0.8, arch.flight_width_m))
        ltb = _eval_ltb_section(prof, fy_mpa, e_mpa, lb_m=lb_m, mu_kNm=mu_cand, cb=1.14, case_label="تیر نیم‌طبقه")
        phi_v_lb = 1.0 if prof["family"] == "IPE" else 0.90
        phi_vn = phi_v_lb * 0.60 * fy_mpa * (prof["d_mm"] * prof["tw_mm"]) / 1000.0

        ei = (e_mpa * 1000.0) * (prof["Ix_cm4"] * 1e-8)
        delta_l_mm = round(
            sum(
                (p_l * min(x, span - x) * (3.0 * (span ** 2) - 4.0 * (min(x, span - x) ** 2))) / (48.0 * max(1.0, ei))
                for x in pts_x
            ) * 1000.0,
            2,
        )
        delta_d_pts = sum(
            (p_d * min(x, span - x) * (3.0 * (span ** 2) - 4.0 * (min(x, span - x) ** 2))) / (48.0 * max(1.0, ei))
            for x in pts_x
        )
        delta_d_wall = (5.0 * q_dist_d * (span ** 4)) / (384.0 * max(1.0, ei))
        delta_tot_mm = round((delta_d_pts + delta_d_wall) * 1000.0 + delta_l_mm, 2)
        lim_mm = round((span * 1000.0) / 360.0, 2)
        lim_tot_mm = round((span * 1000.0) / 240.0, 2)

        chks = [
            CheckItem("مقاومت خمشی تیر نیم‌طبقه (φMn ≥ Mu)", "10-2-6", mu_cand, ltb.phi_mn_kNm, "kN·m", f"{pname} (Lb={lb_m:.2f}m)"),
            CheckItem("مقاومت برشی تیر نیم‌طبقه (φvVn ≥ Vu)", "10-2-7", vu_cand, round(phi_vn, 2), "kN", f"{pname}"),
            CheckItem("کنترل خیز بار زنده تیر پاگرد (ΔL ≤ L/360)", "مبحث ۱۰", delta_l_mm, lim_mm, "mm", f"L={span:.2f}m"),
            CheckItem("کنترل خیز کل D+L تیر پاگرد (Δtot ≤ L/240)", "مبحث ۱۰", delta_tot_mm, lim_tot_mm, "mm", f"با لحاظ دیوار + وزن مقطع"),
        ]
        vu_max, mu_max = vu_cand, mu_cand
        res = LandingBeamDesignResult(
            profile_name=pname, span_m=round(span, 3), n_stringer_loads=n_str_tot,
            p_dead_each_kN=p_d, p_live_each_kN=p_l, p_u_each_kN=p_u,
            wall_dead_kN_m=wall_dead_kN_m, vu_max_kN=vu_max, mu_max_kNm=mu_max,
            phi_mn_kNm=ltb.phi_mn_kNm, phi_vn_kN=round(phi_vn, 2),
            delta_live_mm=delta_l_mm, delta_live_limit_mm=lim_mm,
            checks=chks,
            notes=[
                "اتصال تیر نیم‌طبقه به ستون‌های اصلی باید کاملاً مفصلی (یا با درز جداسازی پیوست ۶ روی ستونک) اجرا شود تا پدیده ستون کوتاه رخ ندهد.",
                f"شامل بار دیوار پیرامونی به میزان {wall_dead_kN_m:.1f} kN/m روی تیر نیم‌طبقه.",
            ],
        )
        best_res = res
        if res.is_ok:
            break
    assert best_res is not None
    return best_res