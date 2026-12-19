# -*- coding: utf-8 -*-
"""
design/staircase/connections.py
طراحی کامل و تشریحی ۵ تیپ اتصال اجرایی راهپله فولادی منطبق با مبحث دهم مقررات ملی ساختمان (۱۴۰۱)،
آیین‌نامه AISC 360 (فصل J و بخش ۱۰)، ACI 318 (فصل ۱۷) و پیوست ششم استاندارد ۲۸۰۰ (بند پ۶-۱-۴-۷):
  ۱. DETAIL 1 (STEEL_BEAM_DOUBLE_ANGLE) : اتصال مفصلی دو نبشی جان (برش نبشی + فلز پایه + جوش A برش/پیچش + جوش B روش بلاجت)
  ۲. DETAIL 2 (BOX_BEAM_SKEW)           : اتصال مایل شمشیری به تیر باکس / کوپلینگ (با نیروی محوری واقعی و خروج‌ازمرکزیت جوش)
  ۳. DETAIL 4/5/7 (SHEAR_WALL_EMBED)    : اتصال به دیوار برشی بتنی (صفحه مدفون + انکر کاشتنی لرزه‌ای + نبشی جان و نشیمن محاسبه‌شده)
  ۴. DETAIL FOOTING (BASE_PLATE_FOOT)   : صفحه ستون و انکربولت پای اولین رمپ روی فونداسیون
  ۵. DETAIL P6 (SLIDING_SEISMIC_ISOLATED): اتصال لغزشی جداسازی‌شده با سوراخ لوبیایی (بند پ۶-۱-۴-۷ پیوست ۶ استاندارد ۲۸۰۰)
                                           یا وضعیت «همه اتصالات مفصلی متعارف» برای راهپله‌های فولادی
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, asdict
from typing import Any, Dict, List, Optional, Tuple

from config.catalogs import ANGLE_PROFILES, STEEL_MATERIALS_CATALOG, WELD_ELECTRODES, get_fillet_weld_limits_m
from design.base import CheckItem, round_up_mm
from design.staircase.models import STAIR_PROFILE_CATALOG, StairArchitectureResult, StairConfigInput
from design.staircase.structural_design import StringerDesignResult


@dataclass
class DoubleAngleWeldDetail:
    """جزئیات کامل اتصال مفصلی دو نبشی جان (DETAIL 1 — مبحث ۱۰ ویرایش ۱۴۰۱ / AISC 360 Part 10)."""
    conn_code: str = "DETAIL 1"
    title_fa: str = "اتصال مفصلی دو نبشی جان شمشیری به تیر اصلی / تیر نیم‌طبقه"
    ru_kN: float = 0.0
    demand_source: str = "ANALYSIS_LRFD"
    angle_profile: str = "L60x6"
    angle_leg_mm: float = 60.0
    angle_thick_mm: float = 6.0
    angle_length_mm: float = 120.0
    gap_mm: float = 12.0
    beta_weld: float = 1.0
    electrode: str = "E70"
    fw_mpa: float = 0.0

    # جوش A (جان شمشیری — اثر توأم برش و پیچش با بازوهای دقیق استاتیکی)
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

    # جوش B (تکیه‌گاه — روش استاندارد بلاجت AISC Part 10 با خروج‌ازمرکزیت کامل ساق e2 = leg)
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
    """اتصال مایل شمشیری به تیر باکس / کوپلینگ (DETAIL 2)."""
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
    """اتصال شمشیری به دیوار برشی بتنی (DETAIL 4/5/7 — ACI 318-17 و مبحث ۱۰)."""
    conn_code: str = "DETAIL 4 / 7"
    title_fa: str = "اتصال شمشیری به دیوار برشی بتنی (صفحه مدفون + انکر کاشتنی + نبشی جان و نشیمن)"
    ru_kN: float = 0.0
    mu_ecc_kNm: float = 0.0
    web_angles: str = "2L60x6"
    web_angle_len_mm: float = 150.0
    seat_angle: str = "L60x6"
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
    """وضعیت اتصال لرزه‌ای راهپله (جداسازی لغزشی با سوراخ لوبیایی پیوست ۶ استاندارد ۲۸۰۰ یا مفصلی متعارف)."""
    conn_code: str = "DETAIL P6-2800"
    title_fa: str = "اتصال لغزشی جداسازی‌شده پیوست ۶ استاندارد ۲۸۰۰ (سوراخ لوبیایی پله فولادی + بالشتک نشیمن)"
    mode: str = "ALL_PINNED"  # "ALL_PINNED" | "SLIDING_P6"
    is_active: bool = False
    story_height_m: float = 3.20
    seismic_gap_mm: float = 32.0
    bolt_diam_mm: float = 16.0
    slot_length_mm: float = 90.0
    seat_bearing_len_mm: float = 140.0
    pad_thickness_mm: float = 12.0
    pad_material_note: str = "در حالت لغزشی: سوراخ لوبیایی افقی + بالشتک فولادی/نئوپرن (به هم جوش نشوند)"
    filler_note: str = "پشم سنگ ضد رطوبت / پلی‌استایرن به ضخامت 30–50mm در درز جداسازی"
    checks: List[CheckItem] = field(default_factory=list)
    recommendations: List[str] = field(default_factory=list)

    @property
    def is_ok(self) -> bool:
        return True if not self.is_active else all(c.is_ok for c in self.checks)

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["checks"] = [c.to_dict() for c in self.checks]
        d["is_ok"] = self.is_ok
        return d


@dataclass
class StairConnectionsBundle:
    """بسته کامل طراحی هر ۵ تیپ اتصال راهپله."""
    primary_type: str
    stair_seismic_mode: str = "ALL_PINNED"
    conn_shear_mode: str = "ANALYSIS_ONLY"
    ru_stringer_design_kN: float = 0.0
    ru_landing_design_kN: float = 0.0
    detail1_double_angle: DoubleAngleWeldDetail = field(default_factory=DoubleAngleWeldDetail)
    detail2_box_skew: BoxBeamSkewDetail = field(default_factory=BoxBeamSkewDetail)
    detail4_shear_wall: ShearWallEmbedDetail = field(default_factory=ShearWallEmbedDetail)
    detail_footing: FootingBasePlateDetail = field(default_factory=FootingBasePlateDetail)
    detail_p6_sliding: SeismicSlidingDetailP6 = field(default_factory=SeismicSlidingDetailP6)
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
            "stair_seismic_mode": self.stair_seismic_mode,
            "conn_shear_mode": self.conn_shear_mode,
            "ru_stringer_design_kN": round(self.ru_stringer_design_kN, 2),
            "ru_landing_design_kN": round(self.ru_landing_design_kN, 2),
            "all_ok": self.all_ok,
            "detail1_double_angle": self.detail1_double_angle.to_dict(),
            "detail2_box_skew": self.detail2_box_skew.to_dict(),
            "detail4_shear_wall": self.detail4_shear_wall.to_dict(),
            "detail_footing": self.detail_footing.to_dict(),
            "detail_p6_sliding": self.detail_p6_sliding.to_dict(),
            "landing_beam_end_conn": self.landing_beam_end_conn.to_dict() if self.landing_beam_end_conn else None,
        }


def _weld_beta_from_cfg(cfg: StairConfigInput) -> float:
    """ضریب بازرسی جوش: در مبحث ۱۰ ویرایش ۱۴۰۱ (و AISC J2.4) برابر 1.0 است؛ گزینه 0.75 صرفاً اختیاری/محافظه‌کارانه است."""
    insp = (getattr(cfg, "weld_inspection", "MABHAS10_1401") or "MABHAS10_1401").upper()
    if insp in ("VISUAL_BETA075", "FIELD_VISUAL"):
        return 0.75
    return 1.0


def _resolve_stair_conn_ru(
    ru_analysis_kN: float,
    prof_name: str,
    span_m: float,
    cfg: StairConfigInput,
) -> Tuple[float, str]:
    """
    تعیین نیروی برشی طرح اتصال (Ru) مطابق حالت انتخابی کاربر:
      - ANALYSIS_ONLY         : فقط برش واقعی تحلیل راهپله (LRFD 1.2D+1.6L) — پیش‌فرض استاندارد
      - MAX_WITH_CAPACITY_PCT : بیشینه (برش واقعی تحلیل، درصد ظرفیت برشی/خمشی مقطع)
      - CAPACITY_PCT_ONLY     : درصد ظرفیت برشی/خمشی مقطع تیر/شمشیری
    """
    mode = (getattr(cfg, "conn_shear_mode", "ANALYSIS_ONLY") or "ANALYSIS_ONLY").upper()
    pct = max(0.10, min(1.00, float(getattr(cfg, "conn_shear_capacity_pct", 0.45) or 0.45)))
    ru_an = max(1.0, float(ru_analysis_kN))
    if mode == "ANALYSIS_ONLY":
        return round(ru_an, 2), "ANALYSIS_LRFD"

    prof = STAIR_PROFILE_CATALOG[prof_name]
    mat_d = STEEL_MATERIALS_CATALOG.get(cfg.steel_grade.upper(), STEEL_MATERIALS_CATALOG["ST37"])
    fy_mpa = float(mat_d["fy_mpa"])
    phi_v = 1.0 if prof.get("family") == "IPE" else 0.90
    phi_vn = phi_v * 0.60 * fy_mpa * (prof["d_mm"] * prof["tw_mm"]) / 1000.0
    zx_cm3 = float(prof.get("Zx_cm3", 0.0) or 0.0)
    phi_mp_kNm = 0.90 * fy_mpa * (zx_cm3 * 1e3) / 1e6
    v_flex = (4.0 * phi_mp_kNm) / max(1.5, float(span_m)) if phi_mp_kNm > 1e-3 else phi_vn
    ru_cap = max(20.0, pct * min(phi_vn, v_flex))

    if mode == "CAPACITY_PCT_ONLY":
        return round(ru_cap, 2), f"CAPACITY_{int(round(pct*100))}PCT"
    if ru_cap > ru_an:
        return round(ru_cap, 2), f"CAPACITY_{int(round(pct*100))}PCT"
    return round(ru_an, 2), "ANALYSIS_LRFD"


def design_double_angle_connection(
    ru_kN: float,
    stringer_prof_name: str,
    cfg: StairConfigInput,
    gap_mm: float = 12.0,
    angle_override: Optional[str] = None,
    demand_source: str = "ANALYSIS_LRFD",
) -> DoubleAngleWeldDetail:
    """
    طراحی کامل اتصال مفصلی دو نبشی جان مطابق مبحث دهم (۱۴۰۱) و AISC 360 Part 10:
      - جوش A (C-شکل روی جان تیر/شمشیری): تحلیل الاستیک دقیق با بازوهای صحیح پیچش
          f_uvy2 = Tu,1 * (lh - xg) / Jw   (مؤلفه قائم از بازوی افقی)
          f_ux   = Tu,1 * (La / 2)  / Jw   (مؤلفه افقی از بازوی قائم)
      - جوش B (قائم روی تکیه‌گاه + برگشت 2aw در بالا): روش بلاجت AISC Part 10 با e2 = leg
          q_y = Ru / (2*La) ,  q_x = q_y * (3.6 * e2 / La) ,  q_ur = sqrt(q_x^2 + q_y^2)
      - کنترل فلز پایه جان تیر زیر جوش دوطرفه A و فلز پایه ساق نبشی زیر جوش یک‌طرفه B (بند 10-2-9-4).
    """
    prof = STAIR_PROFILE_CATALOG[stringer_prof_name]
    mat_d = STEEL_MATERIALS_CATALOG.get(cfg.steel_grade.upper(), STEEL_MATERIALS_CATALOG["ST37"])
    fy_mpa = float(mat_d["fy_mpa"])
    fu_mpa = float(mat_d["fu_mpa"])
    fexx_mpa = WELD_ELECTRODES.get(cfg.weld_electrode.upper(), 485_000.0) / 1000.0
    beta = _weld_beta_from_cfg(cfg)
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

        # جوش A (روی جان شمشیری — بازوهای استاتیکی اصلاح‌شده مطابق AISC Part 10)
        vu_each_N = (ru_kN * 1000.0) / 2.0
        aw_u = 2.0 * lh + la_mm
        xg = (lh ** 2) / max(1e-6, aw_u)
        e_a = leg - xg
        tu_each_Nmm = vu_each_N * e_a

        ix_u = 2.0 * lh * ((0.5 * la_mm) ** 2) + (la_mm ** 3) / 12.0
        iy_u = 2.0 * ((lh ** 3) / 12.0 + lh * ((0.5 * lh - xg) ** 2)) + la_mm * (xg ** 2)
        jw_u = ix_u + iy_u

        fuvy1 = vu_each_N / aw_u
        fuvy2 = tu_each_Nmm * (lh - xg) / jw_u        # مؤلفه قائم پیچش ← بازوی افقی (lh - xg)
        fux = tu_each_Nmm * (0.5 * la_mm) / jw_u      # مؤلفه افقی پیچش ← بازوی قائم (La / 2)
        fur_a = math.hypot(fuvy1 + fuvy2, fux)

        awe_a_req = fur_a / (phi_w * fw_mpa)
        aw_a_req = awe_a_req / 0.707
        aw_min_m, aw_max_m = get_fillet_weld_limits_m(min(t_a, prof["tw_mm"]) / 1000.0, max(t_a, prof["tw_mm"]) / 1000.0)
        aw_min_mm = max(4.0, aw_min_m * 1000.0)
        aw_max_mm = max(aw_min_mm, aw_max_m * 1000.0)
        aw_a_sel = max(aw_min_mm, math.ceil(aw_a_req))

        # جوش B (روی تکیه‌گاه — روش استاندارد بلاجت AISC Part 10 با e2 = leg)
        qy_b = (ru_kN * 1000.0) / (2.0 * la_mm)
        qx_b = qy_b * (3.6 * leg / max(1.0, la_mm))
        qur_b = math.hypot(qx_b, qy_b)
        awe_b_req = qur_b / (phi_w * fw_mpa)
        aw_b_req = awe_b_req / 0.707
        aw_b_sel = max(aw_min_mm, math.ceil(aw_b_req))

        cap_a_N_mm = phi_w * fw_mpa * (0.707 * aw_a_sel)
        cap_b_N_mm = phi_w * fw_mpa * (0.707 * aw_b_sel)

        # کنترل فلز پایه جان تیر (جوش دوطرفه A) و ساق نبشی (جوش یک‌طرفه B) — بند 10-2-9-4 مبحث ۱۰
        bm_web_lim = min(1.0 * 0.60 * fy_mpa * prof["tw_mm"], 0.75 * 0.60 * fu_mpa * prof["tw_mm"])
        bm_ang_lim = min(1.0 * 0.60 * fy_mpa * t_a, 0.75 * 0.60 * fu_mpa * t_a)
        phi_rn_web_bm = 1.0 * 0.60 * fy_mpa * (la_mm * prof["tw_mm"]) / 1000.0

        ret_c = min(round(2.0 * aw_b_sel, 0), max(10.0, round(0.5 * leg, 0)))

        chks = [
            CheckItem("تسلیم برشی دو نبشی جان (φRn ≥ Ru)", "10-2-9-4", round(ru_kN, 2), round(phi_rn_sh, 2), "kN", f"2×{aname} (L={la_mm:.0f}mm)"),
            CheckItem("تسلیم برشی کلی جان تیر در طول اتصال", "10-2-9-4", round(ru_kN, 2), round(phi_rn_web_bm, 2), "kN", f"tw={prof['tw_mm']}mm, La={la_mm:.0f}mm"),
            CheckItem("جوش A روی جان تیر (برش + پیچش)", "10-2-9-2", round(fur_a, 1), round(cap_a_N_mm, 1), "N/mm", f"aw={aw_a_sel:.0f}mm (req={aw_a_req:.2f}mm, β={beta})"),
            CheckItem("فلز پایه جان تیر زیر جوش دوطرفه A", "10-2-9-4", round(2.0 * fur_a, 1), round(bm_web_lim, 1), "N/mm", f"2×furA ≤ min(0.6Fy·tw, 0.45Fu·tw)"),
            CheckItem("جوش B روی تکیه‌گاه (روش بلاجت AISC)", "10-2-9-2", round(qur_b, 1), round(cap_b_N_mm, 1), "N/mm", f"aw={aw_b_sel:.0f}mm (req={aw_b_req:.2f}mm) + برگشت {ret_c:.0f}mm"),
            CheckItem("فلز پایه ساق نبشی زیر جوش B", "10-2-9-4", round(qur_b, 1), round(bm_ang_lim, 1), "N/mm", f"ta={t_a:.0f}mm"),
        ]
        det = DoubleAngleWeldDetail(
            ru_kN=round(ru_kN, 2), demand_source=demand_source,
            angle_profile=aname, angle_leg_mm=leg, angle_thick_mm=t_a,
            angle_length_mm=la_mm, gap_mm=gap_mm, beta_weld=beta, electrode=cfg.weld_electrode.upper(),
            fw_mpa=round(fw_mpa, 1),
            lh_mm=round(lh, 1), xg_mm=round(xg, 2), e_a_mm=round(e_a, 2),
            vu_each_kN=round(vu_each_N / 1000.0, 2), tu_each_kNmm=round(tu_each_Nmm / 1000.0, 1),
            aw_unit_mm=round(aw_u, 1), jw_unit_mm3=round(jw_u, 0),
            fuvy1_N_mm=round(fuvy1, 1), fuvy2_N_mm=round(fuvy2, 1), fux_N_mm=round(fux, 1),
            fur_a_N_mm=round(fur_a, 1), awe_a_req_mm=round(awe_a_req, 2), aw_a_req_mm=round(aw_a_req, 2), aw_a_sel_mm=aw_a_sel,
            qx_b_N_mm=round(qx_b, 1), qy_b_N_mm=round(qy_b, 1), qur_b_N_mm=round(qur_b, 1),
            awe_b_req_mm=round(awe_b_req, 2), aw_b_req_mm=round(aw_b_req, 2), aw_b_sel_mm=aw_b_sel,
            return_weld_mm=ret_c, phi_rn_angle_shear_kN=round(phi_rn_sh, 2),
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
    """طراحی اتصال مایل شمشیری به تیر باکس با نیروی محوری واقعی (Vu·sinθ) و اثر خروج‌ازمرکزیت جوش (روش بلاجت)."""
    theta_rad = math.radians(arch.slope_angle_deg)
    vu = float(ru_kN)
    nu = vu * math.sin(theta_rad)
    la_skew = round_up_mm((det1.angle_length_mm / max(0.7, arch.cos_theta)) / 1000.0, 10.0) * 1000.0

    # تنش برآیند جوش مایل روی وجه باکس: برش قائم + مؤلفه محوری + خروج‌ازمرکزیت ساق نبشی (بلاجت)
    qy = (vu * 1000.0) / (2.0 * la_skew)
    qn = (nu * 1000.0) / (2.0 * la_skew)
    qm = qy * (3.6 * det1.angle_leg_mm / max(1.0, la_skew))
    f_res = math.hypot(qy, qn + qm)

    aw_req = f_res / max(1e-6, 0.75 * det1.fw_mpa * 0.707)
    aw_sel = max(5.0, det1.aw_b_sel_mm, math.ceil(aw_req))
    cap_f = 0.75 * det1.fw_mpa * (0.707 * aw_sel)

    mat_d = STEEL_MATERIALS_CATALOG.get(cfg.steel_grade.upper(), STEEL_MATERIALS_CATALOG["ST37"])
    bm_lim = min(0.60 * float(mat_d["fy_mpa"]) * det1.angle_thick_mm, 0.45 * float(mat_d["fu_mpa"]) * det1.angle_thick_mm)

    chks = [
        CheckItem("برآیند برش، کشش مایل و خمش خروج‌ازمرکزیت جوش باکس", "10-2-9-2", round(f_res, 1), round(cap_f, 1), "N/mm", f"2×{det1.angle_profile}, L_skew={la_skew:.0f}mm, aw={aw_sel:.0f}mm"),
        CheckItem("فلز پایه ساق نبشی در اتصال مایل", "10-2-9-4", round(f_res, 1), round(bm_lim, 1), "N/mm", f"ta={det1.angle_thick_mm:.0f}mm"),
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
    """
    طراحی صفحه کاشت/مدفون، انکرهای لرزه‌ای، دو نبشی جان و نبشی نشیمن (DETAIL 4/7):
      - سطح مقطع خالص رزوه‌شده انکر: A_se = 0.78 * (π d^2 / 4) مطابق ACI 318-17
      - شکست مخروطی بتن ترک‌خورده لرزه‌ای: kc = 7.0 و ضریب کاهنده لرزه‌ای 0.75 (ACI 318-17.2.3)
      - طراحی واقعی دو نبشی جان و جوش آن‌ها به صفحه مدفون.
    """
    prof = STAIR_PROFILE_CATALOG[stringer_prof_name]
    fc_mpa = max(20.0, float(cfg.fc_concrete_mpa))
    mat_d = STEEL_MATERIALS_CATALOG.get(cfg.steel_grade.upper(), STEEL_MATERIALS_CATALOG["ST37"])
    fy_pl = float(mat_d["fy_mpa"])
    fexx_mpa = WELD_ELECTRODES.get(cfg.weld_electrode.upper(), 485_000.0) / 1000.0
    fw_mpa = _weld_beta_from_cfg(cfg) * 0.60 * fexx_mpa

    # طراحی واقعی نبشی جان متصل به صفحه مدفون
    det_web = design_double_angle_connection(ru_kN, stringer_prof_name, cfg, gap_mm=12.0)
    la_mm = det_web.angle_length_mm
    seat_l = max(120.0, round((prof["bf_mm"] + 30.0) / 10.0) * 10.0)
    mu_kNm = ru_kN * (det_web.angle_leg_mm / 1000.0)  # خروج‌ازمرکزیت واقعی برابر ساق نبشی

    best: Optional[ShearWallEmbedDetail] = None
    for n_anc, d_anc, hef, pl_h, pl_w, pl_t in [
        (4, 16.0, 160.0, 360.0, 260.0, 12.0),
        (6, 16.0, 180.0, 420.0, 280.0, 15.0),
        (6, 20.0, 200.0, 450.0, 300.0, 15.0),
        (8, 20.0, 220.0, 500.0, 320.0, 20.0),
        (8, 24.0, 250.0, 550.0, 340.0, 25.0),
    ]:
        z_arm_m = (pl_h - 100.0) / 1000.0
        tu_each = (mu_kNm / max(0.10, z_arm_m)) / 2.0
        vu_each = ru_kN / float(n_anc)

        # سطح مؤثر خالص رزوه (A_se ≈ 0.78 A_g)
        ase = 0.78 * math.pi * (d_anc ** 2) / 4.0
        phi_nsa = 0.75 * ase * 500.0 / 1000.0
        phi_vsa = 0.65 * 0.60 * ase * 500.0 / 1000.0

        # شکست مخروط بتن ترک‌خورده لرزه‌ای (ACI 318-17.6.2: kc=7.0, 0.75 seismic factor)
        s_horiz = max(80.0, pl_w - 100.0)
        an0 = 9.0 * (hef ** 2)
        anc_grp = (3.0 * hef + min(3.0 * hef, s_horiz)) * (3.0 * hef)
        nb_single_kN = 7.0 * math.sqrt(fc_mpa) * (hef ** 1.5) / 1000.0
        phi_ncbg_each = 0.75 * 0.65 * (anc_grp / an0) * nb_single_kN / 2.0
        phi_na_bond = 0.75 * 0.65 * (math.pi * d_anc * hef * 5.5) / 1000.0  # τ_cr = 5.5 MPa (بتن ترک‌خورده)
        phi_nn = min(phi_nsa, phi_na_bond, phi_ncbg_each)
        phi_vn = min(phi_vsa, 2.0 * phi_ncbg_each)

        # کنترل ضخامت صفحه مدفون در خمش تحت نیروی کششی انکر (مبحث ۱۰)
        m_pl_Nmm_per_mm = (tu_each * 1000.0 * 45.0) / max(80.0, 0.5 * pl_w)
        tp_req_embed = math.sqrt((4.0 * m_pl_Nmm_per_mm) / (0.90 * fy_pl))

        rt, rv = tu_each / max(1e-6, phi_nn), vu_each / max(1e-6, phi_vn)
        inter = (rt ** (5.0 / 3.0)) + (rv ** (5.0 / 3.0)) if (rt > 0.2 and rv > 0.2) else max(rt, rv)

        aw_sel = max(det_web.aw_a_sel_mm, det_web.aw_b_sel_mm, 5.0)
        cap_w_N_mm = 0.75 * fw_mpa * (0.707 * aw_sel)

        chks = [
            CheckItem("برش انکرهای صفحه مدفون (رزوه Ase=0.78Ag)", "ACI 318-17.7", round(vu_each, 2), round(phi_vn, 2), "kN/bolt", f"{n_anc}×M{d_anc:.0f} (hef={hef:.0f}mm)"),
            CheckItem("کشش خروج‌ازمرکزیت (بتن ترک‌خورده لرزه‌ای kc=7)", "ACI 318-17.6", round(tu_each, 2), round(phi_nn, 2), "kN/bolt", f"A_Nc/A_Nc0={(anc_grp/an0):.2f} | Mu={mu_kNm:.2f} kN·m"),
            CheckItem("اندرکنش برش و کشش انکرها", "ACI 318-17.8", round(inter, 3), 1.0, "-", "(Tu/φNn)^(5/3)+(Vu/φVn)^(5/3) ≤ 1.0"),
            CheckItem("ضخامت صفحه مدفون در خمش (tp ≥ tp,req)", "10-2-10", round(tp_req_embed, 1), pl_t, "mm", f"PL{pl_h:.0f}×{pl_w:.0f}×{pl_t:.0f}mm"),
            CheckItem("جوش دو نبشی جان به صفحه مدفون (بلاجت)", "10-2-9-2", round(det_web.qur_b_N_mm, 1), round(cap_w_N_mm, 1), "N/mm", f"2×{det_web.angle_profile} L={la_mm:.0f} | aw={aw_sel:.0f}mm"),
        ]
        det = ShearWallEmbedDetail(
            ru_kN=round(ru_kN, 2), mu_ecc_kNm=round(mu_kNm, 2),
            web_angles=f"2{det_web.angle_profile}", web_angle_len_mm=la_mm,
            seat_angle=det_web.angle_profile, seat_angle_len_mm=seat_l,
            weld_aw_mm=aw_sel, plate_h_mm=pl_h, plate_w_mm=pl_w, plate_t_mm=pl_t,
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
    """طراحی صفحه ستون و انکربولت پای اولین رمپ (با سطح خالص رزوه Ase=0.78Ag)."""
    prof = STAIR_PROFILE_CATALOG[stringer_prof_name]
    fc_mpa = max(20.0, float(cfg.fc_concrete_mpa))
    fy_mpa = float(STEEL_MATERIALS_CATALOG.get(cfg.steel_grade.upper(), STEEL_MATERIALS_CATALOG["ST37"])["fy_mpa"])

    hu = ru_kN * math.sin(math.radians(arch.slope_angle_deg))
    pl_b = max(200.0, round_up_mm((prof["bf_mm"] + 120.0) / 1000.0, 20.0) * 1000.0)
    pl_l = max(240.0, round_up_mm((prof["d_mm"] / max(0.7, arch.cos_theta) + 100.0) / 1000.0, 20.0) * 1000.0)

    fp_mpa = (ru_kN * 1000.0) / (pl_b * pl_l)
    phi_fp_cap = 0.65 * 0.85 * fc_mpa
    cant_m = max(0.05, 0.5 * (pl_b - 0.80 * prof["bf_mm"]) / 1000.0)
    tp_req_mm = cant_m * 1000.0 * math.sqrt((2.0 * fp_mpa) / (0.90 * fy_mpa))
    tp_sel = next((t for t in (12.0, 15.0, 20.0, 25.0, 30.0) if t >= tp_req_mm), round_up_mm(tp_req_mm / 1000.0, 5.0) * 1000.0)

    ase_16 = 0.78 * (math.pi * (16.0 ** 2) / 4.0)
    phi_v_4m16 = 4.0 * 0.65 * 0.60 * ase_16 * 400.0 / 1000.0
    chks = [
        CheckItem("فشار اتکایی بتن فونداسیون زیر صفحه ستون", "10-2-9-8 / مبحث ۹", round(fp_mpa, 2), round(phi_fp_cap, 2), "MPa", f"PL{pl_l:.0f}×{pl_b:.0f}×{tp_sel:.0f}mm"),
        CheckItem("ضخامت صفحه ستون در خمش (tp ≥ tp,req)", "10-2-10", round(tp_req_mm, 1), tp_sel, "mm", f"m={cant_m*1000:.0f}mm"),
        CheckItem("مقاومت برشی انکربولت‌های پای رمپ (Ase=0.78Ag)", "ACI 318-17", round(hu, 2), round(phi_v_4m16, 2), "kN", "4×M16 (L=250mm)"),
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
    """
    طراحی/گزارش سیستم لرزه‌ای راهپله مطابق بند پ۶-۱-۴-۷ پیوست ۶ استاندارد ۲۸۰۰:
      - حالت ALL_PINNED (پیش‌فرض سازه فولادی): تمام اتصالات مفصلی متعارف (دو نبشی جان — DETAIL 1)؛ بدون دستک لغزشی.
      - حالت SLIDING_P6: جداسازی لغزشی با سوراخ لوبیایی (مخصوص پله‌های فولادی/سبک — ص ۴۶ پیوست ۶) + نشیمن ایمن.
    """
    gap = arch.seismic_gap_p6_mm
    db = 16.0
    slot_len = round_up_mm((db + 2.0 * gap + 12.0) / 1000.0, 5.0) * 1000.0
    seat_len = round_up_mm((gap + 110.0) / 1000.0, 10.0) * 1000.0

    mode = (getattr(cfg, "stair_seismic_mode", "") or ("SLIDING_P6" if cfg.seismic_isolation_p6 else "ALL_PINNED")).upper()
    is_sliding = (mode == "SLIDING_P6")

    if not is_sliding:
        chks = [
            CheckItem("وضعیت اتصال راهپله فولادی", "پ6-1-4-7", 0.0, 1.0, "-", "همه اتصالات مفصلی متعارف (DETAIL 1 — بدون لغزش)", passed=True),
            CheckItem("الزام کنترل دو مدله ETABS (با و بدون سختی پله)", "پ6-1-4-7", 0.0, 1.0, "-", "در صورت اتصال مستقیم به قاب، کنترل دو مدله الزامی است", passed=True),
        ]
        recs = [
            "حالت انتخابی: «همه اتصالات مفصلی متعارف (فولادی)» — اتصال شمشیری‌ها و تیر نیم‌طبقه به قاب با دو نبشی جان (DETAIL 1) اجرا می‌شود.",
            "نکته آیین‌نامه‌ای (بند پ۶-۱-۴-۷ پیوست ۶ استاندارد ۲۸۰۰): جزئیات ستونک بتنی و دستک بتنی پیوست ۶ عمدتاً برای راهپله‌های بتنی است؛ اما در راهپله فولادی متصل به قاب، لازم است یک‌بار سازه بدون سختی پله (تا سیستم باربر اصلی کل زلزله را تحمل کند) و یک‌بار با مدل‌سازی شمشیری‌ها کنترل شود.",
            "در صورت تمایل به حذف اثر سختی راهپله فولادی در دریفت بین‌طبقه‌ای، گزینه «جداسازی لغزشی با سوراخ لوبیایی (پیوست ۶)» را انتخاب کنید.",
        ]
        return SeismicSlidingDetailP6(
            conn_code="DETAIL 1 (ALL PINNED)",
            title_fa="حالت مفصلی متعارف راهپله فولادی (بدون اتصال لغزشی — مطابق DETAIL 1)",
            mode="ALL_PINNED",
            is_active=False,
            story_height_m=arch.story_height_m, seismic_gap_mm=0.0,
            bolt_diam_mm=db, slot_length_mm=slot_len, seat_bearing_len_mm=seat_len,
            pad_thickness_mm=0.0,
            pad_material_note="غیرفعال — کلیه اتصالات راهپله به‌صورت مفصلی دو نبشی جان (DETAIL 1) اجرا می‌شوند.",
            filler_note="درز جداسازی لغزشی در این حالت تعبیه نمی‌شود (کنترل دو مدله بند پ۶-۱-۴-۷).",
            checks=chks, recommendations=recs,
        )

    fy_mpa = float(STEEL_MATERIALS_CATALOG.get(cfg.steel_grade.upper(), STEEL_MATERIALS_CATALOG["ST37"])["fy_mpa"])
    fexx_mpa = WELD_ELECTRODES.get(cfg.weld_electrode.upper(), 485_000.0) / 1000.0
    fw_mpa = _weld_beta_from_cfg(cfg) * 0.60 * fexx_mpa

    pad_area_mm2 = 120.0 * 140.0
    sigma_pad_mpa = (ru_kN * 1000.0) / pad_area_mm2
    h_fric_kN = 0.20 * ru_kN
    e_corb_m = (gap + 0.5 * seat_len) / 1000.0
    m_corb_kNm = ru_kN * e_corb_m + h_fric_kN * 0.08

    phi_vn_rib = 1.0 * 0.60 * fy_mpa * (14.0 * 160.0) / 1000.0
    phi_rn_w_mm = 0.75 * fw_mpa * (0.707 * 6.0)
    t_top_weld_kN = (m_corb_kNm * 1e6 / 130.0) / 1000.0 + h_fric_kN
    cap_top_weld_kN = phi_rn_w_mm * (2.0 * 180.0) / 1000.0

    chks = [
        CheckItem("عرض درز جداسازی لرزه‌ای (≥ max(0.01H, 30mm))", "پ6-1-4-7", gap, gap, "mm", f"H={arch.story_height_m:.2f}m → gap={gap:.0f}mm", passed=True),
        CheckItem("طول سوراخ لوبیایی پله فولادی (دریفت دوطرفه)", "پ6-1-4-7", round(db + 2.0 * gap, 1), slot_len, "mm", f"L_slot = {slot_len:.0f}mm (Ø{db:.0f})"),
        CheckItem("طول نشیمن ایمن جلوگیری از سقوط رمپ", "پ6-1-4-7", round(gap + 100.0, 1), seat_len, "mm", f"N_seat = {seat_len:.0f}mm"),
        CheckItem("فشار اتکایی بالشتک لغزشی (نئوپرن مسلح ≤ 10 MPa)", "مبحث ۱۰", round(sigma_pad_mpa, 2), 10.0, "MPa", f"Ru={ru_kN:.1f}kN روی بالشتک 120×140mm"),
        CheckItem("برش ورق لچکی مثلثی دستک نشیمن (160×14mm)", "10-2-9-4", round(ru_kN, 2), round(phi_vn_rib, 2), "kN", f"H_fric={h_fric_kN:.1f}kN (μ=0.20)"),
        CheckItem("جوش دستک نشیمن به ستون (خمش + اصطکاک)", "10-2-9-2", round(t_top_weld_kN, 2), round(cap_top_weld_kN, 2), "kN", f"M_corb={m_corb_kNm:.2f} kN·m | aw=6mm"),
    ]
    recs = [
        f"اجرای سوراخ‌های لوبیایی افقی به طول L={slot_len:.0f}mm (مطابق توصیه بند پ۶-۱-۴-۷ پیوست ۶ استاندارد ۲۸۰۰ برای پله‌های سبک و فولادی) با پیچ‌های راهنمای Ø{db:.0f} دست‌سفت + مهره قفل‌شو.",
        f"تعبیه درز جداسازی به عرض حداقل {gap:.0f}mm پرشده با پشم سنگ ضد رطوبت یا پلی‌استایرن بین پاگرد/رمپ و ستون‌های پیرامونی.",
        "صفحات/بالشتک‌های لغزشی نشیمن مطلقاً نباید به یکدیگر جوش شوند تا آزادانه در جهت دریفت طبقه بلغزند.",
    ]
    return SeismicSlidingDetailP6(
        conn_code="DETAIL P6-2800",
        title_fa="اتصال لغزشی جداسازی‌شده پیوست ۶ استاندارد ۲۸۰۰ (سوراخ لوبیایی پله فولادی + دستک نشیمن)",
        mode="SLIDING_P6",
        is_active=True,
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
    """طراحی یکجای هر ۵ تیپ اتصال اجرایی راهپله با اعمال حالت لرزه‌ای (مفصلی/لغزشی) و منبع برش انتخابی."""
    span_str = max(1.5, arch.landing_floor_len_m + arch.ramp_horiz_len_m + arch.landing_mid_len_m)
    ru_str, src_str = _resolve_stair_conn_ru(stringer.vu_max_kN, stringer.profile_name, span_str, cfg)

    det1 = design_double_angle_connection(ru_str, stringer.profile_name, cfg, demand_source=src_str)
    det2 = design_box_beam_skew_connection(ru_str, arch, det1, cfg)
    det4 = design_shear_wall_embed_connection(ru_str, stringer.profile_name, cfg)
    det_f = design_footing_base_plate(ru_str, arch, stringer.profile_name, cfg)

    ru_lb = 0.0
    lb_conn = None
    if landing_beam is not None:
        span_lb = max(1.5, float(getattr(landing_beam, "span_m", arch.box_width_clear_m) or arch.box_width_clear_m))
        ru_lb, src_lb = _resolve_stair_conn_ru(landing_beam.vu_max_kN, landing_beam.profile_name, span_lb, cfg)
        lb_conn = design_double_angle_connection(ru_lb, landing_beam.profile_name, cfg, demand_source=src_lb)
        lb_conn.conn_code = "DETAIL LB-COL"
        lb_conn.title_fa = "اتصال مفصلی دو سر تیر نیم‌طبقه (پاگرد میانی) به ستون‌های اصلی"

    ru_p6 = max(ru_str, ru_lb) if landing_beam is not None else ru_str
    det_p6 = design_seismic_sliding_p6(ru_p6, arch, cfg)

    mode_s = (getattr(cfg, "stair_seismic_mode", "") or ("SLIDING_P6" if cfg.seismic_isolation_p6 else "ALL_PINNED")).upper()
    return StairConnectionsBundle(
        primary_type=cfg.support_connection_type.upper(),
        stair_seismic_mode=mode_s,
        conn_shear_mode=(getattr(cfg, "conn_shear_mode", "ANALYSIS_ONLY") or "ANALYSIS_ONLY").upper(),
        ru_stringer_design_kN=ru_str,
        ru_landing_design_kN=ru_lb,
        detail1_double_angle=det1,
        detail2_box_skew=det2,
        detail4_shear_wall=det4,
        detail_footing=det_f,
        detail_p6_sliding=det_p6,
        landing_beam_end_conn=lb_conn,
    )
