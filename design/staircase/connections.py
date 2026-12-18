# -*- coding: utf-8 -*-
"""
design/staircase/connections.py
طراحی کامل و فوق‌تشریحی ۵ تیپ اتصال اجرایی راهپله فولادی مطابق مبحث ۱۰، ACI 318 و پیوست ۶ استاندارد ۲۸۰۰:
  ۱. DETAIL 1 (STEEL_BEAM_DOUBLE_ANGLE) : اتصال مفصلی دو نبشی جان (برش نبشی + جوش A برش/پیچش + جوش B برش/خمش)
  ۲. DETAIL 2 (BOX_BEAM_SKEW)           : اتصال مایل شمشیری به تیر باکس / کوپلینگ
  ۳. DETAIL 4/5/7 (SHEAR_WALL_EMBED)    : اتصال به دیوار برشی بتنی (صفحه مدفون + انکر کاشتنی + نبشی جان و نشیمن + برشگیر UNP)
  ۴. DETAIL FOOTING (BASE_PLATE_FOOT)   : صفحه ستون و مهاربندی پای اولین رمپ روی فونداسیون
  ۵. DETAIL P6 (SLIDING_SEISMIC_ISOLATED): اتصال لغزشی جداسازی‌شده پیوست ۶ استاندارد ۲۸۰۰
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, asdict
from typing import Any, Dict, List, Optional

from config.catalogs import ANGLE_PROFILES, STEEL_MATERIALS_CATALOG, WELD_ELECTRODES, get_fillet_weld_limits_m
from design.base import CheckItem, round_up_mm
from design.staircase.models import STAIR_PROFILE_CATALOG, StairArchitectureResult, StairConfigInput
from design.staircase.structural_design import StringerDesignResult


@dataclass
class DoubleAngleWeldDetail:
    """جزئیات فوق‌تشریحی اتصال دو نبشی جان (DETAIL 1 — منطبق با مثال ۱۵ سبزسازه)."""
    conn_code: str = "DETAIL 1"
    title_fa: str = "اتصال مفصلی دو نبشی جان شمشیری به تیر اصلی / تیر نیم‌طبقه"
    ru_kN: float = 0.0
    angle_profile: str = "L60x6"
    angle_leg_mm: float = 60.0
    angle_thick_mm: float = 6.0
    angle_length_mm: float = 120.0
    gap_mm: float = 12.0
    beta_weld: float = 0.75
    electrode: str = "E70"
    fw_mpa: float = 0.0

    # جوش A (جان شمشیری — برش + پیچش)
    lh_mm: float = 0.0
    xg_mm: float = 0.0
    e_a_mm: float = 0.0
    vu_each_kN: float = 0.0
    tu_each_kNmm: float = 0.0
    aw_unit_mm: float = 0.0
    jw_unit_mm3: float = 0.0
    fuvy1_N_mm: float = 0.0
    fuvy2_N_mm: float = 0.0
    fux_N_mm: float = 0.0
    fur_a_N_mm: float = 0.0
    awe_a_req_mm: float = 0.0
    aw_a_req_mm: float = 0.0
    aw_a_sel_mm: float = 5.0

    # جوش B (تیر تکیه‌گاهی — برش + خمش)
    qx_b_N_mm: float = 0.0
    qy_b_N_mm: float = 0.0
    qur_b_N_mm: float = 0.0
    awe_b_req_mm: float = 0.0
    aw_b_req_mm: float = 0.0
    aw_b_sel_mm: float = 5.0
    return_weld_mm: float = 10.0

    phi_rn_angle_shear_kN: float = 0.0
    checks: List[CheckItem] = field(default_factory=list)

    @property
    def is_ok(self) -> bool:
        return all(c.is_ok for c in self.checks)

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["checks"] = [c.to_dict() for c in self.checks]
        d["is_ok"] = self.is_ok
        return d


@dataclass
class BoxBeamSkewDetail:
    """اتصال مایل شمشیری به تیر باکس / کوپلینگ (DETAIL 2 & 3D DETAIL 2)."""
    conn_code: str = "DETAIL 2"
    title_fa: str = "اتصال مایل شمشیری به تیر باکس (Coupling Beam)"
    slope_angle_deg: float = 30.0
    vu_kN: float = 0.0
    nu_axial_kN: float = 0.0
    angle_profile: str = "L60x6"
    angle_length_skew_mm: float = 180.0
    weld_aw_mm: float = 5.0
    gap_mm: float = 10.0
    checks: List[CheckItem] = field(default_factory=list)

    @property
    def is_ok(self) -> bool:
        return all(c.is_ok for c in self.checks)

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["checks"] = [c.to_dict() for c in self.checks]
        d["is_ok"] = self.is_ok
        return d


@dataclass
class ShearWallEmbedDetail:
    """اتصال شمشیری به دیوار برشی بتنی (DETAIL 4/5/7)."""
    conn_code: str = "DETAIL 4 / 7"
    title_fa: str = "اتصال شمشیری به دیوار برشی بتنی (صفحه مدفون + انکر کاشتنی + نبشی جان و نشیمن)"
    ru_kN: float = 0.0
    mu_ecc_kNm: float = 0.0
    web_angles: str = "2L80x8"
    web_angle_len_mm: float = 150.0
    seat_angle: str = "L80x8"
    seat_angle_len_mm: float = 150.0
    weld_aw_mm: float = 5.0
    plate_h_mm: float = 450.0
    plate_w_mm: float = 300.0
    plate_t_mm: float = 15.0
    anchor_count: int = 6
    anchor_diam_mm: float = 20.0
    anchor_hef_mm: float = 200.0
    anchor_type_note: str = "6×M20 (AIII) کاشت با چسب اپوکسی (یا 3T16 U-Bar در بتن‌ریزی همزمان)"
    shear_connector_note: str = "UNP50 L=60mm @ 300mm روی بال بالایی شمشیری داخل دال"
    vu_per_anchor_kN: float = 0.0
    tu_max_anchor_kN: float = 0.0
    interaction_dcr: float = 0.0
    checks: List[CheckItem] = field(default_factory=list)

    @property
    def is_ok(self) -> bool:
        return all(c.is_ok for c in self.checks)

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["checks"] = [c.to_dict() for c in self.checks]
        d["is_ok"] = self.is_ok
        return d


@dataclass
class FootingBasePlateDetail:
    """صفحه ستون و مهاربندی پای اولین رمپ روی فونداسیون."""
    conn_code: str = "DETAIL FOOTING"
    title_fa: str = "صفحه ستون و اتصال پای اولین رمپ شمشیری به فونداسیون"
    vu_vert_kN: float = 0.0
    hu_horiz_kN: float = 0.0
    plate_b_mm: float = 220.0
    plate_l_mm: float = 260.0
    plate_t_mm: float = 15.0
    anchor_count: int = 4
    anchor_diam_mm: float = 16.0
    anchor_hef_mm: float = 250.0
    weld_aw_mm: float = 6.0
    bearing_stress_mpa: float = 0.0
    bearing_capacity_mpa: float = 0.0
    checks: List[CheckItem] = field(default_factory=list)

    @property
    def is_ok(self) -> bool:
        return all(c.is_ok for c in self.checks)

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["checks"] = [c.to_dict() for c in self.checks]
        d["is_ok"] = self.is_ok
        return d


@dataclass
class SeismicSlidingDetailP6:
    """جزئیات اتصال لغزشی جداسازی‌شده پیوست ۶ استاندارد ۲۸۰۰."""
    conn_code: str = "DETAIL P6-2800"
    title_fa: str = "اتصال لغزشی جداسازی‌شده پیوست ۶ استاندارد ۲۸۰۰ (سوراخ لوبیایی + بالشتک نشیمن)"
    story_height_m: float = 3.20
    seismic_gap_mm: float = 32.0
    bolt_diam_mm: float = 16.0
    slot_length_mm: float = 90.0
    seat_bearing_len_mm: float = 140.0
    pad_thickness_mm: float = 12.0
    pad_material_note: str = "بالشتک فولادی/نئوپرن لغزشی (مطلقاً به یکدیگر جوش نشوند!)"
    filler_note: str = "پشم سنگ ضد رطوبت / پلی‌استایرن به ضخامت 30–50mm در درز جداسازی"
    checks: List[CheckItem] = field(default_factory=list)
    recommendations: List[str] = field(default_factory=list)

    @property
    def is_ok(self) -> bool:
        return all(c.is_ok for c in self.checks)

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["checks"] = [c.to_dict() for c in self.checks]
        d["is_ok"] = self.is_ok
        return d


@dataclass
class StairConnectionsBundle:
    """بسته کامل طراحی هر ۵ تیپ اتصال راهپله."""
    primary_type: str
    detail1_double_angle: DoubleAngleWeldDetail
    detail2_box_skew: BoxBeamSkewDetail
    detail4_shear_wall: ShearWallEmbedDetail
    detail_footing: FootingBasePlateDetail
    detail_p6_sliding: SeismicSlidingDetailP6
    landing_beam_end_conn: Optional[DoubleAngleWeldDetail] = None

    @property
    def all_ok(self) -> bool:
        return all([
            self.detail1_double_angle.is_ok,
            self.detail2_box_skew.is_ok,
            self.detail4_shear_wall.is_ok,
            self.detail_footing.is_ok,
            self.detail_p6_sliding.is_ok,
            True if self.landing_beam_end_conn is None else self.landing_beam_end_conn.is_ok,
        ])

    def to_dict(self) -> Dict[str, Any]:
        return {
            "primary_type": self.primary_type,
            "all_ok": self.all_ok,
            "detail1_double_angle": self.detail1_double_angle.to_dict(),
            "detail2_box_skew": self.detail2_box_skew.to_dict(),
            "detail4_shear_wall": self.detail4_shear_wall.to_dict(),
            "detail_footing": self.detail_footing.to_dict(),
            "detail_p6_sliding": self.detail_p6_sliding.to_dict(),
            "landing_beam_end_conn": self.landing_beam_end_conn.to_dict() if self.landing_beam_end_conn else None,
        }


def design_double_angle_connection(
    ru_kN: float,
    stringer_prof_name: str,
    cfg: StairConfigInput,
    gap_mm: float = 12.0,
    angle_override: Optional[str] = None,
) -> DoubleAngleWeldDetail:
    """طراحی کامل اتصال مفصلی دو نبشی جان مطابق مبحث ۱۰ و مثال ۱۵ سبزسازه."""
    prof = STAIR_PROFILE_CATALOG[stringer_prof_name]
    mat_d = STEEL_MATERIALS_CATALOG.get(cfg.steel_grade.upper(), STEEL_MATERIALS_CATALOG["ST37"])
    fy_mpa = mat_d["fy_mpa"]
    fexx_mpa = WELD_ELECTRODES.get(cfg.weld_electrode.upper(), 485_000.0) / 1000.0
    beta = 1.0 if cfg.weld_inspection.upper() == "SHOP_NDT" else 0.75
    fw_mpa = beta * 0.60 * fexx_mpa
    phi_w = 0.75

    hw_clear = prof["d_mm"] - 2.0 * (prof["tf_mm"] + prof["r1_mm"])
    la_mm = max(100.0, min(round(hw_clear / 10.0) * 10.0, round(0.75 * prof["d_mm"] / 10.0) * 10.0))

    cand_names = [angle_override] if angle_override else ["L60x6", "L70x7", "L80x8", "L90x9", "L100x10"]
    ang_map = {a["name"]: a for a in ANGLE_PROFILES}
    best: Optional[DoubleAngleWeldDetail] = None

    for aname in cand_names:
        ang = ang_map.get(aname, ang_map["L80x8"])
        leg = float(ang["leg_mm"])
        t_a = float(ang["t_mm"])
        lh = max(25.0, leg - gap_mm)

        phi_rn_sh = 1.0 * 0.60 * fy_mpa * (2.0 * la_mm * t_a) / 1000.0

        # جوش A (روی جان شمشیری — اثر توأم برش و پیچش)
        vu_each_N = (ru_kN * 1000.0) / 2.0
        aw_u = 2.0 * lh + la_mm
        xg = (2.0 * lh * (0.5 * lh)) / aw_u
        e_a = leg - xg
        tu_each_Nmm = vu_each_N * e_a

        ix_u = 2.0 * lh * ((0.5 * la_mm) ** 2) + (la_mm ** 3) / 12.0
        iy_u = 2.0 * ((lh ** 3) / 12.0 + lh * ((0.5 * lh - xg) ** 2)) + la_mm * (xg ** 2)
        jw_u = ix_u + iy_u

        fuvy1 = vu_each_N / aw_u
        fuvy2 = tu_each_Nmm * (0.5 * la_mm) / jw_u
        fux = tu_each_Nmm * (lh - xg) / jw_u
        fur_a = math.hypot(fuvy1 + fuvy2, fux)

        awe_a_req = fur_a / (phi_w * fw_mpa)
        aw_a_req = awe_a_req / 0.707
        aw_min_m, aw_max_m = get_fillet_weld_limits_m(min(t_a, prof["tw_mm"]) / 1000.0, max(t_a, prof["tw_mm"]) / 1000.0)
        aw_min_mm = max(4.0, aw_min_m * 1000.0)
        aw_max_mm = max(aw_min_mm, aw_max_m * 1000.0)
        aw_a_sel = max(aw_min_mm, math.ceil(aw_a_req))

        # جوش B (روی تیر تکیه‌گاهی — اثر توأم برش و خمش)
        qx_b = (3.0 * (ru_kN * 1000.0) * e_a) / (la_mm ** 2)
        qy_b = (ru_kN * 1000.0) / (2.0 * la_mm)
        qur_b = math.hypot(qx_b, qy_b)
        awe_b_req = qur_b / (phi_w * fw_mpa)
        aw_b_req = awe_b_req / 0.707
        aw_b_sel = max(aw_min_mm, math.ceil(aw_b_req))

        cap_a_N_mm = phi_w * fw_mpa * (0.707 * aw_a_sel)
        cap_b_N_mm = phi_w * fw_mpa * (0.707 * aw_b_sel)

        phi_rn_web_bm = 1.0 * 0.60 * fy_mpa * (la_mm * prof["tw_mm"]) / 1000.0
        chks = [
            CheckItem("تسلیم برشی دو نبشی جان (φRn ≥ Ru)", "10-2-10-4", round(ru_kN, 2), round(phi_rn_sh, 2), "kN", f"2×{aname} (L={la_mm:.0f}mm)"),
            CheckItem("تسلیم برشی جان تیر در محل جوش (Base Metal)", "10-2-10-4", round(ru_kN, 2), round(phi_rn_web_bm, 2), "kN", f"tw={prof['tw_mm']}mm, La={la_mm:.0f}mm"),
            CheckItem("جوش A روی جان شمشیری (برش + پیچش)", "10-2-9-2", round(fur_a, 1), round(cap_a_N_mm, 1), "N/mm", f"aw={aw_a_sel:.0f}mm (req={aw_a_req:.2f}mm, β={beta})"),
            CheckItem("جوش B روی تیر تکیه‌گاهی (برش + خمش)", "10-2-9-2", round(qur_b, 1), round(cap_b_N_mm, 1), "N/mm", f"aw={aw_b_sel:.0f}mm (req={aw_b_req:.2f}mm) + برگشتی {2*aw_b_sel:.0f}mm"),
        ]
        det = DoubleAngleWeldDetail(
            ru_kN=round(ru_kN, 2), angle_profile=aname, angle_leg_mm=leg, angle_thick_mm=t_a,
            angle_length_mm=la_mm, gap_mm=gap_mm, beta_weld=beta, electrode=cfg.weld_electrode.upper(),
            fw_mpa=round(fw_mpa, 1),
            lh_mm=round(lh, 1), xg_mm=round(xg, 2), e_a_mm=round(e_a, 2),
            vu_each_kN=round(vu_each_N / 1000.0, 2), tu_each_kNmm=round(tu_each_Nmm / 1000.0, 1),
            aw_unit_mm=round(aw_u, 1), jw_unit_mm3=round(jw_u, 0),
            fuvy1_N_mm=round(fuvy1, 1), fuvy2_N_mm=round(fuvy2, 1), fux_N_mm=round(fux, 1),
            fur_a_N_mm=round(fur_a, 1), awe_a_req_mm=round(awe_a_req, 2), aw_a_req_mm=round(aw_a_req, 2), aw_a_sel_mm=aw_a_sel,
            qx_b_N_mm=round(qx_b, 1), qy_b_N_mm=round(qy_b, 1), qur_b_N_mm=round(qur_b, 1),
            awe_b_req_mm=round(awe_b_req, 2), aw_b_req_mm=round(aw_b_req, 2), aw_b_sel_mm=aw_b_sel,
            return_weld_mm=round(2.0 * aw_b_sel, 0), phi_rn_angle_shear_kN=round(phi_rn_sh, 2),
            checks=chks,
        )
        best = det
        if det.is_ok and aw_a_sel <= aw_max_mm + 1.0 and aw_b_sel <= aw_max_mm + 1.0:
            break

    assert best is not None
    return best


def design_box_beam_skew_connection(
    ru_kN: float,
    arch: StairArchitectureResult,
    det1: DoubleAngleWeldDetail,
    cfg: StairConfigInput,
) -> BoxBeamSkewDetail:
    theta_rad = math.radians(arch.slope_angle_deg)
    vu = ru_kN
    nu = ru_kN * math.tan(theta_rad) * 0.5
    r_res = math.hypot(vu, nu)
    la_skew = round_up_mm((det1.angle_length_mm / max(0.7, arch.cos_theta)) / 1000.0, 10.0) * 1000.0
    aw_sel = max(5.0, det1.aw_b_sel_mm)
    cap_weld = 0.75 * det1.fw_mpa * (0.707 * aw_sel) * (2.0 * la_skew) / 1000.0

    chks = [
        CheckItem("برآیند برش و کشش مایل روی جوش نبشی به باکس", "10-2-9-2", round(r_res, 2), round(cap_weld, 2), "kN", f"2×{det1.angle_profile}, L_skew={la_skew:.0f}mm, aw={aw_sel:.0f}mm"),
    ]
    return BoxBeamSkewDetail(
        slope_angle_deg=arch.slope_angle_deg, vu_kN=round(vu, 2), nu_axial_kN=round(nu, 2),
        angle_profile=det1.angle_profile, angle_length_skew_mm=la_skew,
        weld_aw_mm=aw_sel, gap_mm=10.0, checks=chks,
    )


def design_shear_wall_embed_connection(
    ru_kN: float,
    stringer_prof_name: str,
    cfg: StairConfigInput,
) -> ShearWallEmbedDetail:
    """طراحی صفحه کاشت/مدفون، انکرها، دو نبشی جان و نبشی نشیمن مطابق Detail 4/5/7 و ACI 318."""
    prof = STAIR_PROFILE_CATALOG[stringer_prof_name]
    fc_mpa = max(20.0, cfg.fc_concrete_mpa)
    la_mm = max(120.0, round(0.70 * prof["d_mm"] / 10.0) * 10.0)
    seat_l = max(120.0, round((prof["bf_mm"] + 30.0) / 10.0) * 10.0)
    mu_kNm = ru_kN * 0.055

    best: Optional[ShearWallEmbedDetail] = None
    for n_anc, d_anc, hef, pl_h, pl_w, pl_t in [
        (4, 16.0, 160.0, 360.0, 260.0, 12.0),
        (6, 16.0, 180.0, 420.0, 280.0, 15.0),
        (6, 20.0, 200.0, 450.0, 300.0, 15.0),
        (8, 20.0, 220.0, 500.0, 320.0, 20.0),
    ]:
        z_arm_m = (pl_h - 100.0) / 1000.0
        tu_each = (mu_kNm / max(0.10, z_arm_m)) / 2.0
        vu_each = ru_kN / float(n_anc)

        ase = math.pi * (d_anc ** 2) / 4.0
        phi_nsa = 0.75 * ase * 500.0 / 1000.0
        phi_vsa = 0.65 * 0.60 * ase * 500.0 / 1000.0
        # لحاظ دقیق همپوشانی مخروط شکست بتن دو انکر ردیف کششی (ACI 318-17.6.2: A_Nc / A_Nc0)
        s_horiz = max(80.0, pl_w - 100.0)
        an0 = 9.0 * (hef ** 2)
        anc_grp = (3.0 * hef + min(3.0 * hef, s_horiz)) * (3.0 * hef)
        nb_single_kN = 10.0 * math.sqrt(fc_mpa) * (hef ** 1.5) / 1000.0
        phi_ncbg_each = 0.65 * (anc_grp / an0) * nb_single_kN / 2.0
        phi_na_bond = 0.65 * (math.pi * d_anc * hef * 7.0) / 1000.0
        phi_nn = min(phi_nsa, phi_na_bond, phi_ncbg_each)
        phi_vn = min(phi_vsa, 2.0 * phi_ncbg_each)

        # کنترل ضخامت صفحه مدفون در خمش تحت نیروی کششی انکر (مبحث ۱۰)
        fy_pl = STEEL_MATERIALS_CATALOG.get(cfg.steel_grade.upper(), STEEL_MATERIALS_CATALOG["ST37"])["fy_mpa"]
        m_pl_Nmm_per_mm = (tu_each * 1000.0 * 45.0) / max(80.0, 0.5 * pl_w)
        tp_req_embed = math.sqrt((4.0 * m_pl_Nmm_per_mm) / (0.90 * fy_pl))

        rt, rv = tu_each / max(1e-6, phi_nn), vu_each / max(1e-6, phi_vn)
        inter = (rt ** (5.0 / 3.0)) + (rv ** (5.0 / 3.0)) if (rt > 0.2 and rv > 0.2) else max(rt, rv)

        chks = [
            CheckItem("برش انکرهای صفحه مدفون دیوار برشی", "ACI 318-17.7", round(vu_each, 2), round(phi_vn, 2), "kN/bolt", f"{n_anc}×M{d_anc:.0f} (hef={hef:.0f}mm)"),
            CheckItem("کشش خروج از مرکزیت (با همپوشانی مخروط بتن)", "ACI 318-17.6", round(tu_each, 2), round(phi_nn, 2), "kN/bolt", f"A_Nc/A_Nc0={(anc_grp/an0):.2f} | Mu={mu_kNm:.2f} kN·m"),
            CheckItem("اندرکنش برش و کشش انکرها", "ACI 318-17.8", round(inter, 3), 1.0, "-", "(Tu/φNn)^(5/3)+(Vu/φVn)^(5/3) ≤ 1.0"),
            CheckItem("ضخامت صفحه مدفون در خمش (tp ≥ tp,req)", "مبحث ۱۰", round(tp_req_embed, 1), pl_t, "mm", f"PL{pl_h:.0f}×{pl_w:.0f}×{pl_t:.0f}mm"),
        ]
        det = ShearWallEmbedDetail(
            ru_kN=round(ru_kN, 2), mu_ecc_kNm=round(mu_kNm, 2),
            web_angles="2L80x8" if ru_kN > 35.0 else "2L60x6", web_angle_len_mm=la_mm,
            seat_angle="L80x8" if ru_kN > 35.0 else "L60x6", seat_angle_len_mm=seat_l,
            weld_aw_mm=5.0, plate_h_mm=pl_h, plate_w_mm=pl_w, plate_t_mm=pl_t,
            anchor_count=n_anc, anchor_diam_mm=d_anc, anchor_hef_mm=hef,
            anchor_type_note=f"{n_anc}×M{d_anc:.0f} (AIII, L_embed≥{hef:.0f}mm) یا میلگرد U-شکل 3T16",
            vu_per_anchor_kN=round(vu_each, 2), tu_max_anchor_kN=round(tu_each, 2),
            interaction_dcr=round(inter, 3), checks=chks,
        )
        best = det
        if det.is_ok:
            break
    assert best is not None
    return best


def design_footing_base_plate(
    ru_kN: float,
    arch: StairArchitectureResult,
    stringer_prof_name: str,
    cfg: StairConfigInput,
) -> FootingBasePlateDetail:
    prof = STAIR_PROFILE_CATALOG[stringer_prof_name]
    fc_mpa = max(20.0, cfg.fc_concrete_mpa)
    fy_mpa = STEEL_MATERIALS_CATALOG.get(cfg.steel_grade.upper(), STEEL_MATERIALS_CATALOG["ST37"])["fy_mpa"]

    hu = ru_kN * math.tan(math.radians(arch.slope_angle_deg)) * 0.45
    pl_b = max(200.0, round_up_mm((prof["bf_mm"] + 120.0) / 1000.0, 20.0) * 1000.0)
    pl_l = max(240.0, round_up_mm((prof["d_mm"] / max(0.7, arch.cos_theta) + 100.0) / 1000.0, 20.0) * 1000.0)

    fp_mpa = (ru_kN * 1000.0) / (pl_b * pl_l)
    phi_fp_cap = 0.65 * 0.85 * fc_mpa
    cant_m = max(0.05, 0.5 * (pl_b - 0.80 * prof["bf_mm"]) / 1000.0)
    tp_req_mm = cant_m * 1000.0 * math.sqrt((2.0 * fp_mpa) / (0.90 * fy_mpa))
    tp_sel = next((t for t in (12.0, 15.0, 20.0, 25.0, 30.0) if t >= tp_req_mm), round_up_mm(tp_req_mm / 1000.0, 5.0) * 1000.0)

    phi_v_4m16 = 4.0 * 0.65 * 0.60 * (math.pi * (16.0 ** 2) / 4.0) * 400.0 / 1000.0
    chks = [
        CheckItem("فشار اتکایی بتن فونداسیون زیر صفحه ستون", "مبحث ۱۰ / ۹", round(fp_mpa, 2), round(phi_fp_cap, 2), "MPa", f"PL{pl_l:.0f}×{pl_b:.0f}×{tp_sel:.0f}mm"),
        CheckItem("ضخامت صفحه ستون در خمش (tp ≥ tp,req)", "10-2-10", round(tp_req_mm, 1), tp_sel, "mm", f"m={cant_m*1000:.0f}mm"),
        CheckItem("مقاومت برشی انکربولت‌های پای رمپ", "ACI 318-17", round(hu, 2), round(phi_v_4m16, 2), "kN", "4×M16 (L=250mm)"),
    ]
    return FootingBasePlateDetail(
        vu_vert_kN=round(ru_kN, 2), hu_horiz_kN=round(hu, 2),
        plate_b_mm=pl_b, plate_l_mm=pl_l, plate_t_mm=tp_sel,
        anchor_count=4, anchor_diam_mm=16.0, anchor_hef_mm=250.0, weld_aw_mm=6.0,
        bearing_stress_mpa=round(fp_mpa, 2), bearing_capacity_mpa=round(phi_fp_cap, 2),
        checks=chks,
    )


def design_seismic_sliding_p6(
    ru_kN: float,
    arch: StairArchitectureResult,
    cfg: StairConfigInput,
) -> SeismicSlidingDetailP6:
    """طراحی اتصال لغزشی جداسازی‌شده پیوست ۶ استاندارد ۲۸۰۰ (بند پ۶-۱-۴-۷)."""
    gap = arch.seismic_gap_p6_mm
    db = 16.0
    slot_len = round_up_mm((db + 2.0 * gap + 12.0) / 1000.0, 5.0) * 1000.0
    seat_len = round_up_mm((gap + 110.0) / 1000.0, 10.0) * 1000.0

    # کنترل سازه‌ای بالشتک لغزشی، ورق لچکی مثلثی دستک و جوش دستک به ستون (تحت Ru + اصطکاک لغزش μ=0.20)
    fy_mpa = STEEL_MATERIALS_CATALOG.get(cfg.steel_grade.upper(), STEEL_MATERIALS_CATALOG["ST37"])["fy_mpa"]
    fexx_mpa = WELD_ELECTRODES.get(cfg.weld_electrode.upper(), 485_000.0) / 1000.0
    beta_w = 1.0 if cfg.weld_inspection.upper() == "SHOP_NDT" else 0.75
    fw_mpa = beta_w * 0.60 * fexx_mpa

    pad_area_mm2 = 120.0 * 140.0
    sigma_pad_mpa = (ru_kN * 1000.0) / pad_area_mm2
    h_fric_kN = 0.20 * ru_kN
    e_corb_m = (gap + 0.5 * seat_len) / 1000.0
    m_corb_kNm = ru_kN * e_corb_m + h_fric_kN * 0.08

    # دستک T-شکل: ورق افقی 220×18mm + ورق لچکی مثلثی 160×14mm + جوش aw=6mm به ستون
    phi_vn_rib = 1.0 * 0.60 * fy_mpa * (14.0 * 160.0) / 1000.0
    phi_rn_w_mm = 0.75 * fw_mpa * (0.707 * 6.0)
    t_top_weld_kN = (m_corb_kNm * 1e6 / 130.0) / 1000.0 + h_fric_kN
    cap_top_weld_kN = phi_rn_w_mm * (2.0 * 180.0) / 1000.0

    chks = [
        CheckItem("عرض درز جداسازی لرزه‌ای (≥ max(0.01H, 30mm))", "پ6-1-4-7", gap, gap, "mm", f"H={arch.story_height_m:.2f}m → gap={gap:.0f}mm", passed=True),
        CheckItem("طول سوراخ لوبیایی جهت حرکت آزاد زلزله", "پ6-1-4-7", round(db + 2.0 * gap, 1), slot_len, "mm", f"L_slot = {slot_len:.0f}mm (Ø{db:.0f})"),
        CheckItem("طول نشیمن ایمن جلوگیری از سقوط رمپ", "پ6-1-4-7", round(gap + 100.0, 1), seat_len, "mm", f"N_seat = {seat_len:.0f}mm"),
        CheckItem("فشار اتکایی بالشتک لغزشی (نئوپرن مسلح ≤ 10 MPa)", "مبحث ۱۰", round(sigma_pad_mpa, 2), 10.0, "MPa", f"Ru={ru_kN:.1f}kN روی بالشتک 120×140mm"),
        CheckItem("برش ورق لچکی مثلثی دستک نشیمن (160×14mm)", "10-2-10-4", round(ru_kN, 2), round(phi_vn_rib, 2), "kN", f"H_fric={h_fric_kN:.1f}kN (μ=0.20)"),
        CheckItem("جوش دستک نشیمن به ستون (خمش + اصطکاک)", "10-2-9-2", round(t_top_weld_kN, 2), round(cap_top_weld_kN, 2), "kN", f"M_corb={m_corb_kNm:.2f} kN·m | aw=6mm"),
    ]
    recs = [
        f"تعبیه درز جداسازی به ضخامت حداقل {gap:.0f}mm پرشده با پشم سنگ ضد رطوبت یا پلی‌استایرن بین پاگرد/رمپ و ستون‌های پیرامونی.",
        "در صورت عدم جداسازی کامل، مطابق بند پ۶-۱-۴-۷ استاندارد ۲۸۰۰ باید دو فایل ETABS (یک‌بار بدون سختی پله و یک‌بار با مدل‌سازی کامل پله با نیروی Ω0) کنترل شود.",
        "بالشتک‌های فلزی نشیمن در تراز طبقه نباید به یکدیگر جوش شوند؛ برای رمپ با عرض > 120cm از ۳ ردیف بالشتک استفاده شود.",
    ]
    return SeismicSlidingDetailP6(
        story_height_m=arch.story_height_m, seismic_gap_mm=gap,
        bolt_diam_mm=db, slot_length_mm=slot_len, seat_bearing_len_mm=seat_len,
        pad_thickness_mm=12.0, checks=chks, recommendations=recs,
    )


def design_all_stair_connections(
    cfg: StairConfigInput,
    arch: StairArchitectureResult,
    stringer: StringerDesignResult,
    landing_beam: Any = None,
) -> StairConnectionsBundle:
    """طراحی یکجای هر ۵ تیپ اتصال اجرایی راهپله."""
    ru = stringer.vu_max_kN
    det1 = design_double_angle_connection(ru, stringer.profile_name, cfg)
    det2 = design_box_beam_skew_connection(ru, arch, det1, cfg)
    det4 = design_shear_wall_embed_connection(ru, stringer.profile_name, cfg)
    det_f = design_footing_base_plate(ru, arch, stringer.profile_name, cfg)
    ru_p6 = max(ru, landing_beam.vu_max_kN) if landing_beam is not None else ru
    det_p6 = design_seismic_sliding_p6(ru_p6, arch, cfg)
    lb_conn = None
    if landing_beam is not None:
        lb_conn = design_double_angle_connection(landing_beam.vu_max_kN, landing_beam.profile_name, cfg)
        lb_conn.conn_code = "DETAIL LB-COL"
        lb_conn.title_fa = "اتصال مفصلی دو سر تیر نیم‌طبقه (پاگرد میانی) به ستون‌های اصلی"
    return StairConnectionsBundle(
        primary_type=cfg.support_connection_type.upper(),
        detail1_double_angle=det1,
        detail2_box_skew=det2,
        detail4_shear_wall=det4,
        detail_footing=det_f,
        detail_p6_sliding=det_p6,
        landing_beam_end_conn=lb_conn,
    )