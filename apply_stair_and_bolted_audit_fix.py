# -*- coding: utf-8 -*-
"""
apply_stair_and_bolted_audit_fix.py
پچ یکپارچه و ممیزی‌شده برای:
  ۱. اتصالات مفصلی پیچی: افزودن کشویی «منبع نیروی برش Ru»، «بادخور»، «تلرانس ادغام (%)» و «تیک لرزه‌ای» + چک‌باکس DXF S-05B
  ۲. اتصالات راهپله فولادی: اصلاح کامل ۶ خطای محاسباتی (بازوهای پیچش جوش A، روش بلاجت جوش B، β=1.0 مبحث ۱۰-۱۴۰۱،
     فلز پایه بند ۱۰-۲-۹-۴، اتصال مایل باکس، و سطح خالص رزوه Ase=0.78Ag + kc=7 لرزه‌ای ACI 318-17 در انکرها)
  ۳. سوییچ سیستم لرزه‌ای راهپله: «همه اتصالات مفصلی متعارف (فولادی — پیش‌فرض)» در برابر «جداسازی لغزشی لوبیایی (پیوست ۶ - ۲۸۰۰)»
  ۴. کشویی اختیاری «منبع برش اتصالات Ru» در راهپله (پیش‌فرض: برش واقعی تحلیل راهپله + گزینه‌های % ظرفیت تیر)
"""

from __future__ import annotations

import py_compile
from pathlib import Path
from typing import List, Tuple

NEW_STAIR_CONNECTIONS_PY = '# -*- coding: utf-8 -*-\n"""\ndesign/staircase/connections.py\nطراحی کامل و تشریحی ۵ تیپ اتصال اجرایی راهپله فولادی منطبق با مبحث دهم مقررات ملی ساختمان (۱۴۰۱)،\nآیین\u200cنامه AISC 360 (فصل J و بخش ۱۰)، ACI 318 (فصل ۱۷) و پیوست ششم استاندارد ۲۸۰۰ (بند پ۶-۱-۴-۷):\n  ۱. DETAIL 1 (STEEL_BEAM_DOUBLE_ANGLE) : اتصال مفصلی دو نبشی جان (برش نبشی + فلز پایه + جوش A برش/پیچش + جوش B روش بلاجت)\n  ۲. DETAIL 2 (BOX_BEAM_SKEW)           : اتصال مایل شمشیری به تیر باکس / کوپلینگ (با نیروی محوری واقعی و خروج\u200cازمرکزیت جوش)\n  ۳. DETAIL 4/5/7 (SHEAR_WALL_EMBED)    : اتصال به دیوار برشی بتنی (صفحه مدفون + انکر کاشتنی لرزه\u200cای + نبشی جان و نشیمن محاسبه\u200cشده)\n  ۴. DETAIL FOOTING (BASE_PLATE_FOOT)   : صفحه ستون و انکربولت پای اولین رمپ روی فونداسیون\n  ۵. DETAIL P6 (SLIDING_SEISMIC_ISOLATED): اتصال لغزشی جداسازی\u200cشده با سوراخ لوبیایی (بند پ۶-۱-۴-۷ پیوست ۶ استاندارد ۲۸۰۰)\n                                           یا وضعیت «همه اتصالات مفصلی متعارف» برای راهپله\u200cهای فولادی\n"""\n\nfrom __future__ import annotations\n\nimport math\nfrom dataclasses import dataclass, field, asdict\nfrom typing import Any, Dict, List, Optional, Tuple\n\nfrom config.catalogs import ANGLE_PROFILES, STEEL_MATERIALS_CATALOG, WELD_ELECTRODES, get_fillet_weld_limits_m\nfrom design.base import CheckItem, round_up_mm\nfrom design.staircase.models import STAIR_PROFILE_CATALOG, StairArchitectureResult, StairConfigInput\nfrom design.staircase.structural_design import StringerDesignResult\n\n\n@dataclass\nclass DoubleAngleWeldDetail:\n    """جزئیات کامل اتصال مفصلی دو نبشی جان (DETAIL 1 — مبحث ۱۰ ویرایش ۱۴۰۱ / AISC 360 Part 10)."""\n    conn_code: str = "DETAIL 1"\n    title_fa: str = "اتصال مفصلی دو نبشی جان شمشیری به تیر اصلی / تیر نیم\u200cطبقه"\n    ru_kN: float = 0.0\n    demand_source: str = "ANALYSIS_LRFD"\n    angle_profile: str = "L60x6"\n    angle_leg_mm: float = 60.0\n    angle_thick_mm: float = 6.0\n    angle_length_mm: float = 120.0\n    gap_mm: float = 12.0\n    beta_weld: float = 1.0\n    electrode: str = "E70"\n    fw_mpa: float = 0.0\n\n    # جوش A (جان شمشیری — اثر توأم برش و پیچش با بازوهای دقیق استاتیکی)\n    lh_mm: float = 0.0\n    xg_mm: float = 0.0\n    e_a_mm: float = 0.0\n    vu_each_kN: float = 0.0\n    tu_each_kNmm: float = 0.0\n    aw_unit_mm: float = 0.0\n    jw_unit_mm3: float = 0.0\n    fuvy1_N_mm: float = 0.0\n    fuvy2_N_mm: float = 0.0\n    fux_N_mm: float = 0.0\n    fur_a_N_mm: float = 0.0\n    awe_a_req_mm: float = 0.0\n    aw_a_req_mm: float = 0.0\n    aw_a_sel_mm: float = 5.0\n\n    # جوش B (تکیه\u200cگاه — روش استاندارد بلاجت AISC Part 10 با خروج\u200cازمرکزیت کامل ساق e2 = leg)\n    qx_b_N_mm: float = 0.0\n    qy_b_N_mm: float = 0.0\n    qur_b_N_mm: float = 0.0\n    awe_b_req_mm: float = 0.0\n    aw_b_req_mm: float = 0.0\n    aw_b_sel_mm: float = 5.0\n    return_weld_mm: float = 10.0\n\n    phi_rn_angle_shear_kN: float = 0.0\n    checks: List[CheckItem] = field(default_factory=list)\n\n    @property\n    def is_ok(self) -> bool:\n        return all(c.is_ok for c in self.checks)\n\n    def to_dict(self) -> Dict[str, Any]:\n        d = asdict(self)\n        d["checks"] = [c.to_dict() for c in self.checks]\n        d["is_ok"] = self.is_ok\n        return d\n\n\n@dataclass\nclass BoxBeamSkewDetail:\n    """اتصال مایل شمشیری به تیر باکس / کوپلینگ (DETAIL 2)."""\n    conn_code: str = "DETAIL 2"\n    title_fa: str = "اتصال مایل شمشیری به تیر باکس (Coupling Beam)"\n    slope_angle_deg: float = 30.0\n    vu_kN: float = 0.0\n    nu_axial_kN: float = 0.0\n    angle_profile: str = "L60x6"\n    angle_length_skew_mm: float = 180.0\n    weld_aw_mm: float = 5.0\n    gap_mm: float = 10.0\n    checks: List[CheckItem] = field(default_factory=list)\n\n    @property\n    def is_ok(self) -> bool:\n        return all(c.is_ok for c in self.checks)\n\n    def to_dict(self) -> Dict[str, Any]:\n        d = asdict(self)\n        d["checks"] = [c.to_dict() for c in self.checks]\n        d["is_ok"] = self.is_ok\n        return d\n\n\n@dataclass\nclass ShearWallEmbedDetail:\n    """اتصال شمشیری به دیوار برشی بتنی (DETAIL 4/5/7 — ACI 318-17 و مبحث ۱۰)."""\n    conn_code: str = "DETAIL 4 / 7"\n    title_fa: str = "اتصال شمشیری به دیوار برشی بتنی (صفحه مدفون + انکر کاشتنی + نبشی جان و نشیمن)"\n    ru_kN: float = 0.0\n    mu_ecc_kNm: float = 0.0\n    web_angles: str = "2L60x6"\n    web_angle_len_mm: float = 150.0\n    seat_angle: str = "L60x6"\n    seat_angle_len_mm: float = 150.0\n    weld_aw_mm: float = 5.0\n    plate_h_mm: float = 450.0\n    plate_w_mm: float = 300.0\n    plate_t_mm: float = 15.0\n    anchor_count: int = 6\n    anchor_diam_mm: float = 20.0\n    anchor_hef_mm: float = 200.0\n    anchor_type_note: str = "6×M20 (AIII) کاشت با چسب اپوکسی (یا 3T16 U-Bar در بتن\u200cریزی همزمان)"\n    shear_connector_note: str = "UNP50 L=60mm @ 300mm روی بال بالایی شمشیری داخل دال"\n    vu_per_anchor_kN: float = 0.0\n    tu_max_anchor_kN: float = 0.0\n    interaction_dcr: float = 0.0\n    checks: List[CheckItem] = field(default_factory=list)\n\n    @property\n    def is_ok(self) -> bool:\n        return all(c.is_ok for c in self.checks)\n\n    def to_dict(self) -> Dict[str, Any]:\n        d = asdict(self)\n        d["checks"] = [c.to_dict() for c in self.checks]\n        d["is_ok"] = self.is_ok\n        return d\n\n\n@dataclass\nclass FootingBasePlateDetail:\n    """صفحه ستون و مهاربندی پای اولین رمپ روی فونداسیون."""\n    conn_code: str = "DETAIL FOOTING"\n    title_fa: str = "صفحه ستون و اتصال پای اولین رمپ شمشیری به فونداسیون"\n    vu_vert_kN: float = 0.0\n    hu_horiz_kN: float = 0.0\n    plate_b_mm: float = 220.0\n    plate_l_mm: float = 260.0\n    plate_t_mm: float = 15.0\n    anchor_count: int = 4\n    anchor_diam_mm: float = 16.0\n    anchor_hef_mm: float = 250.0\n    weld_aw_mm: float = 6.0\n    bearing_stress_mpa: float = 0.0\n    bearing_capacity_mpa: float = 0.0\n    checks: List[CheckItem] = field(default_factory=list)\n\n    @property\n    def is_ok(self) -> bool:\n        return all(c.is_ok for c in self.checks)\n\n    def to_dict(self) -> Dict[str, Any]:\n        d = asdict(self)\n        d["checks"] = [c.to_dict() for c in self.checks]\n        d["is_ok"] = self.is_ok\n        return d\n\n\n@dataclass\nclass SeismicSlidingDetailP6:\n    """وضعیت اتصال لرزه\u200cای راهپله (جداسازی لغزشی با سوراخ لوبیایی پیوست ۶ استاندارد ۲۸۰۰ یا مفصلی متعارف)."""\n    conn_code: str = "DETAIL P6-2800"\n    title_fa: str = "اتصال لغزشی جداسازی\u200cشده پیوست ۶ استاندارد ۲۸۰۰ (سوراخ لوبیایی پله فولادی + بالشتک نشیمن)"\n    mode: str = "ALL_PINNED"  # "ALL_PINNED" | "SLIDING_P6"\n    is_active: bool = False\n    story_height_m: float = 3.20\n    seismic_gap_mm: float = 32.0\n    bolt_diam_mm: float = 16.0\n    slot_length_mm: float = 90.0\n    seat_bearing_len_mm: float = 140.0\n    pad_thickness_mm: float = 12.0\n    pad_material_note: str = "در حالت لغزشی: سوراخ لوبیایی افقی + بالشتک فولادی/نئوپرن (به هم جوش نشوند)"\n    filler_note: str = "پشم سنگ ضد رطوبت / پلی\u200cاستایرن به ضخامت 30–50mm در درز جداسازی"\n    checks: List[CheckItem] = field(default_factory=list)\n    recommendations: List[str] = field(default_factory=list)\n\n    @property\n    def is_ok(self) -> bool:\n        return True if not self.is_active else all(c.is_ok for c in self.checks)\n\n    def to_dict(self) -> Dict[str, Any]:\n        d = asdict(self)\n        d["checks"] = [c.to_dict() for c in self.checks]\n        d["is_ok"] = self.is_ok\n        return d\n\n\n@dataclass\nclass StairConnectionsBundle:\n    """بسته کامل طراحی هر ۵ تیپ اتصال راهپله."""\n    primary_type: str\n    stair_seismic_mode: str = "ALL_PINNED"\n    conn_shear_mode: str = "ANALYSIS_ONLY"\n    ru_stringer_design_kN: float = 0.0\n    ru_landing_design_kN: float = 0.0\n    detail1_double_angle: DoubleAngleWeldDetail = field(default_factory=DoubleAngleWeldDetail)\n    detail2_box_skew: BoxBeamSkewDetail = field(default_factory=BoxBeamSkewDetail)\n    detail4_shear_wall: ShearWallEmbedDetail = field(default_factory=ShearWallEmbedDetail)\n    detail_footing: FootingBasePlateDetail = field(default_factory=FootingBasePlateDetail)\n    detail_p6_sliding: SeismicSlidingDetailP6 = field(default_factory=SeismicSlidingDetailP6)\n    landing_beam_end_conn: Optional[DoubleAngleWeldDetail] = None\n\n    @property\n    def all_ok(self) -> bool:\n        return all([\n            self.detail1_double_angle.is_ok,\n            self.detail2_box_skew.is_ok,\n            self.detail4_shear_wall.is_ok,\n            self.detail_footing.is_ok,\n            self.detail_p6_sliding.is_ok,\n            True if self.landing_beam_end_conn is None else self.landing_beam_end_conn.is_ok,\n        ])\n\n    def to_dict(self) -> Dict[str, Any]:\n        return {\n            "primary_type": self.primary_type,\n            "stair_seismic_mode": self.stair_seismic_mode,\n            "conn_shear_mode": self.conn_shear_mode,\n            "ru_stringer_design_kN": round(self.ru_stringer_design_kN, 2),\n            "ru_landing_design_kN": round(self.ru_landing_design_kN, 2),\n            "all_ok": self.all_ok,\n            "detail1_double_angle": self.detail1_double_angle.to_dict(),\n            "detail2_box_skew": self.detail2_box_skew.to_dict(),\n            "detail4_shear_wall": self.detail4_shear_wall.to_dict(),\n            "detail_footing": self.detail_footing.to_dict(),\n            "detail_p6_sliding": self.detail_p6_sliding.to_dict(),\n            "landing_beam_end_conn": self.landing_beam_end_conn.to_dict() if self.landing_beam_end_conn else None,\n        }\n\n\ndef _weld_beta_from_cfg(cfg: StairConfigInput) -> float:\n    """ضریب بازرسی جوش: در مبحث ۱۰ ویرایش ۱۴۰۱ (و AISC J2.4) برابر 1.0 است؛ گزینه 0.75 صرفاً اختیاری/محافظه\u200cکارانه است."""\n    insp = (getattr(cfg, "weld_inspection", "MABHAS10_1401") or "MABHAS10_1401").upper()\n    if insp in ("VISUAL_BETA075", "FIELD_VISUAL"):\n        return 0.75\n    return 1.0\n\n\ndef _resolve_stair_conn_ru(\n    ru_analysis_kN: float,\n    prof_name: str,\n    span_m: float,\n    cfg: StairConfigInput,\n) -> Tuple[float, str]:\n    """\n    تعیین نیروی برشی طرح اتصال (Ru) مطابق حالت انتخابی کاربر:\n      - ANALYSIS_ONLY         : فقط برش واقعی تحلیل راهپله (LRFD 1.2D+1.6L) — پیش\u200cفرض استاندارد\n      - MAX_WITH_CAPACITY_PCT : بیشینه (برش واقعی تحلیل، درصد ظرفیت برشی/خمشی مقطع)\n      - CAPACITY_PCT_ONLY     : درصد ظرفیت برشی/خمشی مقطع تیر/شمشیری\n    """\n    mode = (getattr(cfg, "conn_shear_mode", "ANALYSIS_ONLY") or "ANALYSIS_ONLY").upper()\n    pct = max(0.10, min(1.00, float(getattr(cfg, "conn_shear_capacity_pct", 0.45) or 0.45)))\n    ru_an = max(1.0, float(ru_analysis_kN))\n    if mode == "ANALYSIS_ONLY":\n        return round(ru_an, 2), "ANALYSIS_LRFD"\n\n    prof = STAIR_PROFILE_CATALOG[prof_name]\n    mat_d = STEEL_MATERIALS_CATALOG.get(cfg.steel_grade.upper(), STEEL_MATERIALS_CATALOG["ST37"])\n    fy_mpa = float(mat_d["fy_mpa"])\n    phi_v = 1.0 if prof.get("family") == "IPE" else 0.90\n    phi_vn = phi_v * 0.60 * fy_mpa * (prof["d_mm"] * prof["tw_mm"]) / 1000.0\n    zx_cm3 = float(prof.get("Zx_cm3", 0.0) or 0.0)\n    phi_mp_kNm = 0.90 * fy_mpa * (zx_cm3 * 1e3) / 1e6\n    v_flex = (4.0 * phi_mp_kNm) / max(1.5, float(span_m)) if phi_mp_kNm > 1e-3 else phi_vn\n    ru_cap = max(20.0, pct * min(phi_vn, v_flex))\n\n    if mode == "CAPACITY_PCT_ONLY":\n        return round(ru_cap, 2), f"CAPACITY_{int(round(pct*100))}PCT"\n    if ru_cap > ru_an:\n        return round(ru_cap, 2), f"CAPACITY_{int(round(pct*100))}PCT"\n    return round(ru_an, 2), "ANALYSIS_LRFD"\n\n\ndef design_double_angle_connection(\n    ru_kN: float,\n    stringer_prof_name: str,\n    cfg: StairConfigInput,\n    gap_mm: float = 12.0,\n    angle_override: Optional[str] = None,\n    demand_source: str = "ANALYSIS_LRFD",\n) -> DoubleAngleWeldDetail:\n    """\n    طراحی کامل اتصال مفصلی دو نبشی جان مطابق مبحث دهم (۱۴۰۱) و AISC 360 Part 10:\n      - جوش A (C-شکل روی جان تیر/شمشیری): تحلیل الاستیک دقیق با بازوهای صحیح پیچش\n          f_uvy2 = Tu,1 * (lh - xg) / Jw   (مؤلفه قائم از بازوی افقی)\n          f_ux   = Tu,1 * (La / 2)  / Jw   (مؤلفه افقی از بازوی قائم)\n      - جوش B (قائم روی تکیه\u200cگاه + برگشت 2aw در بالا): روش بلاجت AISC Part 10 با e2 = leg\n          q_y = Ru / (2*La) ,  q_x = q_y * (3.6 * e2 / La) ,  q_ur = sqrt(q_x^2 + q_y^2)\n      - کنترل فلز پایه جان تیر زیر جوش دوطرفه A و فلز پایه ساق نبشی زیر جوش یک\u200cطرفه B (بند 10-2-9-4).\n    """\n    prof = STAIR_PROFILE_CATALOG[stringer_prof_name]\n    mat_d = STEEL_MATERIALS_CATALOG.get(cfg.steel_grade.upper(), STEEL_MATERIALS_CATALOG["ST37"])\n    fy_mpa = float(mat_d["fy_mpa"])\n    fu_mpa = float(mat_d["fu_mpa"])\n    fexx_mpa = WELD_ELECTRODES.get(cfg.weld_electrode.upper(), 485_000.0) / 1000.0\n    beta = _weld_beta_from_cfg(cfg)\n    fw_mpa = beta * 0.60 * fexx_mpa\n    phi_w = 0.75\n\n    hw_clear = prof["d_mm"] - 2.0 * (prof["tf_mm"] + prof["r1_mm"])\n    la_mm = max(100.0, min(round(hw_clear / 10.0) * 10.0, round(0.75 * prof["d_mm"] / 10.0) * 10.0))\n\n    cand_names = [angle_override] if angle_override else ["L60x6", "L70x7", "L80x8", "L90x9", "L100x10"]\n    ang_map = {a["name"]: a for a in ANGLE_PROFILES}\n    best: Optional[DoubleAngleWeldDetail] = None\n\n    for aname in cand_names:\n        ang = ang_map.get(aname, ang_map["L80x8"])\n        leg = float(ang["leg_mm"])\n        t_a = float(ang["t_mm"])\n        lh = max(25.0, leg - gap_mm)\n\n        phi_rn_sh = 1.0 * 0.60 * fy_mpa * (2.0 * la_mm * t_a) / 1000.0\n\n        # جوش A (روی جان شمشیری — بازوهای استاتیکی اصلاح\u200cشده مطابق AISC Part 10)\n        vu_each_N = (ru_kN * 1000.0) / 2.0\n        aw_u = 2.0 * lh + la_mm\n        xg = (lh ** 2) / max(1e-6, aw_u)\n        e_a = leg - xg\n        tu_each_Nmm = vu_each_N * e_a\n\n        ix_u = 2.0 * lh * ((0.5 * la_mm) ** 2) + (la_mm ** 3) / 12.0\n        iy_u = 2.0 * ((lh ** 3) / 12.0 + lh * ((0.5 * lh - xg) ** 2)) + la_mm * (xg ** 2)\n        jw_u = ix_u + iy_u\n\n        fuvy1 = vu_each_N / aw_u\n        fuvy2 = tu_each_Nmm * (lh - xg) / jw_u        # مؤلفه قائم پیچش ← بازوی افقی (lh - xg)\n        fux = tu_each_Nmm * (0.5 * la_mm) / jw_u      # مؤلفه افقی پیچش ← بازوی قائم (La / 2)\n        fur_a = math.hypot(fuvy1 + fuvy2, fux)\n\n        awe_a_req = fur_a / (phi_w * fw_mpa)\n        aw_a_req = awe_a_req / 0.707\n        aw_min_m, aw_max_m = get_fillet_weld_limits_m(min(t_a, prof["tw_mm"]) / 1000.0, max(t_a, prof["tw_mm"]) / 1000.0)\n        aw_min_mm = max(4.0, aw_min_m * 1000.0)\n        aw_max_mm = max(aw_min_mm, aw_max_m * 1000.0)\n        aw_a_sel = max(aw_min_mm, math.ceil(aw_a_req))\n\n        # جوش B (روی تکیه\u200cگاه — روش استاندارد بلاجت AISC Part 10 با e2 = leg)\n        qy_b = (ru_kN * 1000.0) / (2.0 * la_mm)\n        qx_b = qy_b * (3.6 * leg / max(1.0, la_mm))\n        qur_b = math.hypot(qx_b, qy_b)\n        awe_b_req = qur_b / (phi_w * fw_mpa)\n        aw_b_req = awe_b_req / 0.707\n        aw_b_sel = max(aw_min_mm, math.ceil(aw_b_req))\n\n        cap_a_N_mm = phi_w * fw_mpa * (0.707 * aw_a_sel)\n        cap_b_N_mm = phi_w * fw_mpa * (0.707 * aw_b_sel)\n\n        # کنترل فلز پایه جان تیر (جوش دوطرفه A) و ساق نبشی (جوش یک\u200cطرفه B) — بند 10-2-9-4 مبحث ۱۰\n        bm_web_lim = min(1.0 * 0.60 * fy_mpa * prof["tw_mm"], 0.75 * 0.60 * fu_mpa * prof["tw_mm"])\n        bm_ang_lim = min(1.0 * 0.60 * fy_mpa * t_a, 0.75 * 0.60 * fu_mpa * t_a)\n        phi_rn_web_bm = 1.0 * 0.60 * fy_mpa * (la_mm * prof["tw_mm"]) / 1000.0\n\n        ret_c = min(round(2.0 * aw_b_sel, 0), max(10.0, round(0.5 * leg, 0)))\n\n        chks = [\n            CheckItem("تسلیم برشی دو نبشی جان (φRn ≥ Ru)", "10-2-9-4", round(ru_kN, 2), round(phi_rn_sh, 2), "kN", f"2×{aname} (L={la_mm:.0f}mm)"),\n            CheckItem("تسلیم برشی کلی جان تیر در طول اتصال", "10-2-9-4", round(ru_kN, 2), round(phi_rn_web_bm, 2), "kN", f"tw={prof[\'tw_mm\']}mm, La={la_mm:.0f}mm"),\n            CheckItem("جوش A روی جان تیر (برش + پیچش)", "10-2-9-2", round(fur_a, 1), round(cap_a_N_mm, 1), "N/mm", f"aw={aw_a_sel:.0f}mm (req={aw_a_req:.2f}mm, β={beta})"),\n            CheckItem("فلز پایه جان تیر زیر جوش دوطرفه A", "10-2-9-4", round(2.0 * fur_a, 1), round(bm_web_lim, 1), "N/mm", f"2×furA ≤ min(0.6Fy·tw, 0.45Fu·tw)"),\n            CheckItem("جوش B روی تکیه\u200cگاه (روش بلاجت AISC)", "10-2-9-2", round(qur_b, 1), round(cap_b_N_mm, 1), "N/mm", f"aw={aw_b_sel:.0f}mm (req={aw_b_req:.2f}mm) + برگشت {ret_c:.0f}mm"),\n            CheckItem("فلز پایه ساق نبشی زیر جوش B", "10-2-9-4", round(qur_b, 1), round(bm_ang_lim, 1), "N/mm", f"ta={t_a:.0f}mm"),\n        ]\n        det = DoubleAngleWeldDetail(\n            ru_kN=round(ru_kN, 2), demand_source=demand_source,\n            angle_profile=aname, angle_leg_mm=leg, angle_thick_mm=t_a,\n            angle_length_mm=la_mm, gap_mm=gap_mm, beta_weld=beta, electrode=cfg.weld_electrode.upper(),\n            fw_mpa=round(fw_mpa, 1),\n            lh_mm=round(lh, 1), xg_mm=round(xg, 2), e_a_mm=round(e_a, 2),\n            vu_each_kN=round(vu_each_N / 1000.0, 2), tu_each_kNmm=round(tu_each_Nmm / 1000.0, 1),\n            aw_unit_mm=round(aw_u, 1), jw_unit_mm3=round(jw_u, 0),\n            fuvy1_N_mm=round(fuvy1, 1), fuvy2_N_mm=round(fuvy2, 1), fux_N_mm=round(fux, 1),\n            fur_a_N_mm=round(fur_a, 1), awe_a_req_mm=round(awe_a_req, 2), aw_a_req_mm=round(aw_a_req, 2), aw_a_sel_mm=aw_a_sel,\n            qx_b_N_mm=round(qx_b, 1), qy_b_N_mm=round(qy_b, 1), qur_b_N_mm=round(qur_b, 1),\n            awe_b_req_mm=round(awe_b_req, 2), aw_b_req_mm=round(aw_b_req, 2), aw_b_sel_mm=aw_b_sel,\n            return_weld_mm=ret_c, phi_rn_angle_shear_kN=round(phi_rn_sh, 2),\n            checks=chks,\n        )\n        best = det\n        if det.is_ok and aw_a_sel <= aw_max_mm + 1.0 and aw_b_sel <= aw_max_mm + 1.0:\n            break\n\n    assert best is not None\n    return best\n\n\ndef design_box_beam_skew_connection(\n    ru_kN: float,\n    arch: StairArchitectureResult,\n    det1: DoubleAngleWeldDetail,\n    cfg: StairConfigInput,\n) -> BoxBeamSkewDetail:\n    """طراحی اتصال مایل شمشیری به تیر باکس با نیروی محوری واقعی (Vu·sinθ) و اثر خروج\u200cازمرکزیت جوش (روش بلاجت)."""\n    theta_rad = math.radians(arch.slope_angle_deg)\n    vu = float(ru_kN)\n    nu = vu * math.sin(theta_rad)\n    la_skew = round_up_mm((det1.angle_length_mm / max(0.7, arch.cos_theta)) / 1000.0, 10.0) * 1000.0\n\n    # تنش برآیند جوش مایل روی وجه باکس: برش قائم + مؤلفه محوری + خروج\u200cازمرکزیت ساق نبشی (بلاجت)\n    qy = (vu * 1000.0) / (2.0 * la_skew)\n    qn = (nu * 1000.0) / (2.0 * la_skew)\n    qm = qy * (3.6 * det1.angle_leg_mm / max(1.0, la_skew))\n    f_res = math.hypot(qy, qn + qm)\n\n    aw_req = f_res / max(1e-6, 0.75 * det1.fw_mpa * 0.707)\n    aw_sel = max(5.0, det1.aw_b_sel_mm, math.ceil(aw_req))\n    cap_f = 0.75 * det1.fw_mpa * (0.707 * aw_sel)\n\n    mat_d = STEEL_MATERIALS_CATALOG.get(cfg.steel_grade.upper(), STEEL_MATERIALS_CATALOG["ST37"])\n    bm_lim = min(0.60 * float(mat_d["fy_mpa"]) * det1.angle_thick_mm, 0.45 * float(mat_d["fu_mpa"]) * det1.angle_thick_mm)\n\n    chks = [\n        CheckItem("برآیند برش، کشش مایل و خمش خروج\u200cازمرکزیت جوش باکس", "10-2-9-2", round(f_res, 1), round(cap_f, 1), "N/mm", f"2×{det1.angle_profile}, L_skew={la_skew:.0f}mm, aw={aw_sel:.0f}mm"),\n        CheckItem("فلز پایه ساق نبشی در اتصال مایل", "10-2-9-4", round(f_res, 1), round(bm_lim, 1), "N/mm", f"ta={det1.angle_thick_mm:.0f}mm"),\n    ]\n    return BoxBeamSkewDetail(\n        slope_angle_deg=arch.slope_angle_deg, vu_kN=round(vu, 2), nu_axial_kN=round(nu, 2),\n        angle_profile=det1.angle_profile, angle_length_skew_mm=la_skew,\n        weld_aw_mm=aw_sel, gap_mm=10.0, checks=chks,\n    )\n\n\ndef design_shear_wall_embed_connection(\n    ru_kN: float,\n    stringer_prof_name: str,\n    cfg: StairConfigInput,\n) -> ShearWallEmbedDetail:\n    """\n    طراحی صفحه کاشت/مدفون، انکرهای لرزه\u200cای، دو نبشی جان و نبشی نشیمن (DETAIL 4/7):\n      - سطح مقطع خالص رزوه\u200cشده انکر: A_se = 0.78 * (π d^2 / 4) مطابق ACI 318-17\n      - شکست مخروطی بتن ترک\u200cخورده لرزه\u200cای: kc = 7.0 و ضریب کاهنده لرزه\u200cای 0.75 (ACI 318-17.2.3)\n      - طراحی واقعی دو نبشی جان و جوش آن\u200cها به صفحه مدفون.\n    """\n    prof = STAIR_PROFILE_CATALOG[stringer_prof_name]\n    fc_mpa = max(20.0, float(cfg.fc_concrete_mpa))\n    mat_d = STEEL_MATERIALS_CATALOG.get(cfg.steel_grade.upper(), STEEL_MATERIALS_CATALOG["ST37"])\n    fy_pl = float(mat_d["fy_mpa"])\n    fexx_mpa = WELD_ELECTRODES.get(cfg.weld_electrode.upper(), 485_000.0) / 1000.0\n    fw_mpa = _weld_beta_from_cfg(cfg) * 0.60 * fexx_mpa\n\n    # طراحی واقعی نبشی جان متصل به صفحه مدفون\n    det_web = design_double_angle_connection(ru_kN, stringer_prof_name, cfg, gap_mm=12.0)\n    la_mm = det_web.angle_length_mm\n    seat_l = max(120.0, round((prof["bf_mm"] + 30.0) / 10.0) * 10.0)\n    mu_kNm = ru_kN * (det_web.angle_leg_mm / 1000.0)  # خروج\u200cازمرکزیت واقعی برابر ساق نبشی\n\n    best: Optional[ShearWallEmbedDetail] = None\n    for n_anc, d_anc, hef, pl_h, pl_w, pl_t in [\n        (4, 16.0, 160.0, 360.0, 260.0, 12.0),\n        (6, 16.0, 180.0, 420.0, 280.0, 15.0),\n        (6, 20.0, 200.0, 450.0, 300.0, 15.0),\n        (8, 20.0, 220.0, 500.0, 320.0, 20.0),\n        (8, 24.0, 250.0, 550.0, 340.0, 25.0),\n    ]:\n        z_arm_m = (pl_h - 100.0) / 1000.0\n        tu_each = (mu_kNm / max(0.10, z_arm_m)) / 2.0\n        vu_each = ru_kN / float(n_anc)\n\n        # سطح مؤثر خالص رزوه (A_se ≈ 0.78 A_g)\n        ase = 0.78 * math.pi * (d_anc ** 2) / 4.0\n        phi_nsa = 0.75 * ase * 500.0 / 1000.0\n        phi_vsa = 0.65 * 0.60 * ase * 500.0 / 1000.0\n\n        # شکست مخروط بتن ترک\u200cخورده لرزه\u200cای (ACI 318-17.6.2: kc=7.0, 0.75 seismic factor)\n        s_horiz = max(80.0, pl_w - 100.0)\n        an0 = 9.0 * (hef ** 2)\n        anc_grp = (3.0 * hef + min(3.0 * hef, s_horiz)) * (3.0 * hef)\n        nb_single_kN = 7.0 * math.sqrt(fc_mpa) * (hef ** 1.5) / 1000.0\n        phi_ncbg_each = 0.75 * 0.65 * (anc_grp / an0) * nb_single_kN / 2.0\n        phi_na_bond = 0.75 * 0.65 * (math.pi * d_anc * hef * 5.5) / 1000.0  # τ_cr = 5.5 MPa (بتن ترک\u200cخورده)\n        phi_nn = min(phi_nsa, phi_na_bond, phi_ncbg_each)\n        phi_vn = min(phi_vsa, 2.0 * phi_ncbg_each)\n\n        # کنترل ضخامت صفحه مدفون در خمش تحت نیروی کششی انکر (مبحث ۱۰)\n        m_pl_Nmm_per_mm = (tu_each * 1000.0 * 45.0) / max(80.0, 0.5 * pl_w)\n        tp_req_embed = math.sqrt((4.0 * m_pl_Nmm_per_mm) / (0.90 * fy_pl))\n\n        rt, rv = tu_each / max(1e-6, phi_nn), vu_each / max(1e-6, phi_vn)\n        inter = (rt ** (5.0 / 3.0)) + (rv ** (5.0 / 3.0)) if (rt > 0.2 and rv > 0.2) else max(rt, rv)\n\n        aw_sel = max(det_web.aw_a_sel_mm, det_web.aw_b_sel_mm, 5.0)\n        cap_w_N_mm = 0.75 * fw_mpa * (0.707 * aw_sel)\n\n        chks = [\n            CheckItem("برش انکرهای صفحه مدفون (رزوه Ase=0.78Ag)", "ACI 318-17.7", round(vu_each, 2), round(phi_vn, 2), "kN/bolt", f"{n_anc}×M{d_anc:.0f} (hef={hef:.0f}mm)"),\n            CheckItem("کشش خروج\u200cازمرکزیت (بتن ترک\u200cخورده لرزه\u200cای kc=7)", "ACI 318-17.6", round(tu_each, 2), round(phi_nn, 2), "kN/bolt", f"A_Nc/A_Nc0={(anc_grp/an0):.2f} | Mu={mu_kNm:.2f} kN·m"),\n            CheckItem("اندرکنش برش و کشش انکرها", "ACI 318-17.8", round(inter, 3), 1.0, "-", "(Tu/φNn)^(5/3)+(Vu/φVn)^(5/3) ≤ 1.0"),\n            CheckItem("ضخامت صفحه مدفون در خمش (tp ≥ tp,req)", "10-2-10", round(tp_req_embed, 1), pl_t, "mm", f"PL{pl_h:.0f}×{pl_w:.0f}×{pl_t:.0f}mm"),\n            CheckItem("جوش دو نبشی جان به صفحه مدفون (بلاجت)", "10-2-9-2", round(det_web.qur_b_N_mm, 1), round(cap_w_N_mm, 1), "N/mm", f"2×{det_web.angle_profile} L={la_mm:.0f} | aw={aw_sel:.0f}mm"),\n        ]\n        det = ShearWallEmbedDetail(\n            ru_kN=round(ru_kN, 2), mu_ecc_kNm=round(mu_kNm, 2),\n            web_angles=f"2{det_web.angle_profile}", web_angle_len_mm=la_mm,\n            seat_angle=det_web.angle_profile, seat_angle_len_mm=seat_l,\n            weld_aw_mm=aw_sel, plate_h_mm=pl_h, plate_w_mm=pl_w, plate_t_mm=pl_t,\n            anchor_count=n_anc, anchor_diam_mm=d_anc, anchor_hef_mm=hef,\n            anchor_type_note=f"{n_anc}×M{d_anc:.0f} (AIII, L_embed≥{hef:.0f}mm) یا میلگرد U-شکل 3T16",\n            vu_per_anchor_kN=round(vu_each, 2), tu_max_anchor_kN=round(tu_each, 2),\n            interaction_dcr=round(inter, 3), checks=chks,\n        )\n        best = det\n        if det.is_ok:\n            break\n    assert best is not None\n    return best\n\n\ndef design_footing_base_plate(\n    ru_kN: float,\n    arch: StairArchitectureResult,\n    stringer_prof_name: str,\n    cfg: StairConfigInput,\n) -> FootingBasePlateDetail:\n    """طراحی صفحه ستون و انکربولت پای اولین رمپ (با سطح خالص رزوه Ase=0.78Ag)."""\n    prof = STAIR_PROFILE_CATALOG[stringer_prof_name]\n    fc_mpa = max(20.0, float(cfg.fc_concrete_mpa))\n    fy_mpa = float(STEEL_MATERIALS_CATALOG.get(cfg.steel_grade.upper(), STEEL_MATERIALS_CATALOG["ST37"])["fy_mpa"])\n\n    hu = ru_kN * math.sin(math.radians(arch.slope_angle_deg))\n    pl_b = max(200.0, round_up_mm((prof["bf_mm"] + 120.0) / 1000.0, 20.0) * 1000.0)\n    pl_l = max(240.0, round_up_mm((prof["d_mm"] / max(0.7, arch.cos_theta) + 100.0) / 1000.0, 20.0) * 1000.0)\n\n    fp_mpa = (ru_kN * 1000.0) / (pl_b * pl_l)\n    phi_fp_cap = 0.65 * 0.85 * fc_mpa\n    cant_m = max(0.05, 0.5 * (pl_b - 0.80 * prof["bf_mm"]) / 1000.0)\n    tp_req_mm = cant_m * 1000.0 * math.sqrt((2.0 * fp_mpa) / (0.90 * fy_mpa))\n    tp_sel = next((t for t in (12.0, 15.0, 20.0, 25.0, 30.0) if t >= tp_req_mm), round_up_mm(tp_req_mm / 1000.0, 5.0) * 1000.0)\n\n    ase_16 = 0.78 * (math.pi * (16.0 ** 2) / 4.0)\n    phi_v_4m16 = 4.0 * 0.65 * 0.60 * ase_16 * 400.0 / 1000.0\n    chks = [\n        CheckItem("فشار اتکایی بتن فونداسیون زیر صفحه ستون", "10-2-9-8 / مبحث ۹", round(fp_mpa, 2), round(phi_fp_cap, 2), "MPa", f"PL{pl_l:.0f}×{pl_b:.0f}×{tp_sel:.0f}mm"),\n        CheckItem("ضخامت صفحه ستون در خمش (tp ≥ tp,req)", "10-2-10", round(tp_req_mm, 1), tp_sel, "mm", f"m={cant_m*1000:.0f}mm"),\n        CheckItem("مقاومت برشی انکربولت\u200cهای پای رمپ (Ase=0.78Ag)", "ACI 318-17", round(hu, 2), round(phi_v_4m16, 2), "kN", "4×M16 (L=250mm)"),\n    ]\n    return FootingBasePlateDetail(\n        vu_vert_kN=round(ru_kN, 2), hu_horiz_kN=round(hu, 2),\n        plate_b_mm=pl_b, plate_l_mm=pl_l, plate_t_mm=tp_sel,\n        anchor_count=4, anchor_diam_mm=16.0, anchor_hef_mm=250.0, weld_aw_mm=6.0,\n        bearing_stress_mpa=round(fp_mpa, 2), bearing_capacity_mpa=round(phi_fp_cap, 2),\n        checks=chks,\n    )\n\n\ndef design_seismic_sliding_p6(\n    ru_kN: float,\n    arch: StairArchitectureResult,\n    cfg: StairConfigInput,\n) -> SeismicSlidingDetailP6:\n    """\n    طراحی/گزارش سیستم لرزه\u200cای راهپله مطابق بند پ۶-۱-۴-۷ پیوست ۶ استاندارد ۲۸۰۰:\n      - حالت ALL_PINNED (پیش\u200cفرض سازه فولادی): تمام اتصالات مفصلی متعارف (دو نبشی جان — DETAIL 1)؛ بدون دستک لغزشی.\n      - حالت SLIDING_P6: جداسازی لغزشی با سوراخ لوبیایی (مخصوص پله\u200cهای فولادی/سبک — ص ۴۶ پیوست ۶) + نشیمن ایمن.\n    """\n    gap = arch.seismic_gap_p6_mm\n    db = 16.0\n    slot_len = round_up_mm((db + 2.0 * gap + 12.0) / 1000.0, 5.0) * 1000.0\n    seat_len = round_up_mm((gap + 110.0) / 1000.0, 10.0) * 1000.0\n\n    mode = (getattr(cfg, "stair_seismic_mode", "") or ("SLIDING_P6" if cfg.seismic_isolation_p6 else "ALL_PINNED")).upper()\n    is_sliding = (mode == "SLIDING_P6")\n\n    if not is_sliding:\n        chks = [\n            CheckItem("وضعیت اتصال راهپله فولادی", "پ6-1-4-7", 0.0, 1.0, "-", "همه اتصالات مفصلی متعارف (DETAIL 1 — بدون لغزش)", passed=True),\n            CheckItem("الزام کنترل دو مدله ETABS (با و بدون سختی پله)", "پ6-1-4-7", 0.0, 1.0, "-", "در صورت اتصال مستقیم به قاب، کنترل دو مدله الزامی است", passed=True),\n        ]\n        recs = [\n            "حالت انتخابی: «همه اتصالات مفصلی متعارف (فولادی)» — اتصال شمشیری\u200cها و تیر نیم\u200cطبقه به قاب با دو نبشی جان (DETAIL 1) اجرا می\u200cشود.",\n            "نکته آیین\u200cنامه\u200cای (بند پ۶-۱-۴-۷ پیوست ۶ استاندارد ۲۸۰۰): جزئیات ستونک بتنی و دستک بتنی پیوست ۶ عمدتاً برای راهپله\u200cهای بتنی است؛ اما در راهپله فولادی متصل به قاب، لازم است یک\u200cبار سازه بدون سختی پله (تا سیستم باربر اصلی کل زلزله را تحمل کند) و یک\u200cبار با مدل\u200cسازی شمشیری\u200cها کنترل شود.",\n            "در صورت تمایل به حذف اثر سختی راهپله فولادی در دریفت بین\u200cطبقه\u200cای، گزینه «جداسازی لغزشی با سوراخ لوبیایی (پیوست ۶)» را انتخاب کنید.",\n        ]\n        return SeismicSlidingDetailP6(\n            conn_code="DETAIL 1 (ALL PINNED)",\n            title_fa="حالت مفصلی متعارف راهپله فولادی (بدون اتصال لغزشی — مطابق DETAIL 1)",\n            mode="ALL_PINNED",\n            is_active=False,\n            story_height_m=arch.story_height_m, seismic_gap_mm=0.0,\n            bolt_diam_mm=db, slot_length_mm=slot_len, seat_bearing_len_mm=seat_len,\n            pad_thickness_mm=0.0,\n            pad_material_note="غیرفعال — کلیه اتصالات راهپله به\u200cصورت مفصلی دو نبشی جان (DETAIL 1) اجرا می\u200cشوند.",\n            filler_note="درز جداسازی لغزشی در این حالت تعبیه نمی\u200cشود (کنترل دو مدله بند پ۶-۱-۴-۷).",\n            checks=chks, recommendations=recs,\n        )\n\n    fy_mpa = float(STEEL_MATERIALS_CATALOG.get(cfg.steel_grade.upper(), STEEL_MATERIALS_CATALOG["ST37"])["fy_mpa"])\n    fexx_mpa = WELD_ELECTRODES.get(cfg.weld_electrode.upper(), 485_000.0) / 1000.0\n    fw_mpa = _weld_beta_from_cfg(cfg) * 0.60 * fexx_mpa\n\n    pad_area_mm2 = 120.0 * 140.0\n    sigma_pad_mpa = (ru_kN * 1000.0) / pad_area_mm2\n    h_fric_kN = 0.20 * ru_kN\n    e_corb_m = (gap + 0.5 * seat_len) / 1000.0\n    m_corb_kNm = ru_kN * e_corb_m + h_fric_kN * 0.08\n\n    phi_vn_rib = 1.0 * 0.60 * fy_mpa * (14.0 * 160.0) / 1000.0\n    phi_rn_w_mm = 0.75 * fw_mpa * (0.707 * 6.0)\n    t_top_weld_kN = (m_corb_kNm * 1e6 / 130.0) / 1000.0 + h_fric_kN\n    cap_top_weld_kN = phi_rn_w_mm * (2.0 * 180.0) / 1000.0\n\n    chks = [\n        CheckItem("عرض درز جداسازی لرزه\u200cای (≥ max(0.01H, 30mm))", "پ6-1-4-7", gap, gap, "mm", f"H={arch.story_height_m:.2f}m → gap={gap:.0f}mm", passed=True),\n        CheckItem("طول سوراخ لوبیایی پله فولادی (دریفت دوطرفه)", "پ6-1-4-7", round(db + 2.0 * gap, 1), slot_len, "mm", f"L_slot = {slot_len:.0f}mm (Ø{db:.0f})"),\n        CheckItem("طول نشیمن ایمن جلوگیری از سقوط رمپ", "پ6-1-4-7", round(gap + 100.0, 1), seat_len, "mm", f"N_seat = {seat_len:.0f}mm"),\n        CheckItem("فشار اتکایی بالشتک لغزشی (نئوپرن مسلح ≤ 10 MPa)", "مبحث ۱۰", round(sigma_pad_mpa, 2), 10.0, "MPa", f"Ru={ru_kN:.1f}kN روی بالشتک 120×140mm"),\n        CheckItem("برش ورق لچکی مثلثی دستک نشیمن (160×14mm)", "10-2-9-4", round(ru_kN, 2), round(phi_vn_rib, 2), "kN", f"H_fric={h_fric_kN:.1f}kN (μ=0.20)"),\n        CheckItem("جوش دستک نشیمن به ستون (خمش + اصطکاک)", "10-2-9-2", round(t_top_weld_kN, 2), round(cap_top_weld_kN, 2), "kN", f"M_corb={m_corb_kNm:.2f} kN·m | aw=6mm"),\n    ]\n    recs = [\n        f"اجرای سوراخ\u200cهای لوبیایی افقی به طول L={slot_len:.0f}mm (مطابق توصیه بند پ۶-۱-۴-۷ پیوست ۶ استاندارد ۲۸۰۰ برای پله\u200cهای سبک و فولادی) با پیچ\u200cهای راهنمای Ø{db:.0f} دست\u200cسفت + مهره قفل\u200cشو.",\n        f"تعبیه درز جداسازی به عرض حداقل {gap:.0f}mm پرشده با پشم سنگ ضد رطوبت یا پلی\u200cاستایرن بین پاگرد/رمپ و ستون\u200cهای پیرامونی.",\n        "صفحات/بالشتک\u200cهای لغزشی نشیمن مطلقاً نباید به یکدیگر جوش شوند تا آزادانه در جهت دریفت طبقه بلغزند.",\n    ]\n    return SeismicSlidingDetailP6(\n        conn_code="DETAIL P6-2800",\n        title_fa="اتصال لغزشی جداسازی\u200cشده پیوست ۶ استاندارد ۲۸۰۰ (سوراخ لوبیایی پله فولادی + دستک نشیمن)",\n        mode="SLIDING_P6",\n        is_active=True,\n        story_height_m=arch.story_height_m, seismic_gap_mm=gap,\n        bolt_diam_mm=db, slot_length_mm=slot_len, seat_bearing_len_mm=seat_len,\n        pad_thickness_mm=12.0, checks=chks, recommendations=recs,\n    )\n\n\ndef design_all_stair_connections(\n    cfg: StairConfigInput,\n    arch: StairArchitectureResult,\n    stringer: StringerDesignResult,\n    landing_beam: Any = None,\n) -> StairConnectionsBundle:\n    """طراحی یکجای هر ۵ تیپ اتصال اجرایی راهپله با اعمال حالت لرزه\u200cای (مفصلی/لغزشی) و منبع برش انتخابی."""\n    span_str = max(1.5, arch.landing_floor_len_m + arch.ramp_horiz_len_m + arch.landing_mid_len_m)\n    ru_str, src_str = _resolve_stair_conn_ru(stringer.vu_max_kN, stringer.profile_name, span_str, cfg)\n\n    det1 = design_double_angle_connection(ru_str, stringer.profile_name, cfg, demand_source=src_str)\n    det2 = design_box_beam_skew_connection(ru_str, arch, det1, cfg)\n    det4 = design_shear_wall_embed_connection(ru_str, stringer.profile_name, cfg)\n    det_f = design_footing_base_plate(ru_str, arch, stringer.profile_name, cfg)\n\n    ru_lb = 0.0\n    lb_conn = None\n    if landing_beam is not None:\n        span_lb = max(1.5, float(getattr(landing_beam, "span_m", arch.box_width_clear_m) or arch.box_width_clear_m))\n        ru_lb, src_lb = _resolve_stair_conn_ru(landing_beam.vu_max_kN, landing_beam.profile_name, span_lb, cfg)\n        lb_conn = design_double_angle_connection(ru_lb, landing_beam.profile_name, cfg, demand_source=src_lb)\n        lb_conn.conn_code = "DETAIL LB-COL"\n        lb_conn.title_fa = "اتصال مفصلی دو سر تیر نیم\u200cطبقه (پاگرد میانی) به ستون\u200cهای اصلی"\n\n    ru_p6 = max(ru_str, ru_lb) if landing_beam is not None else ru_str\n    det_p6 = design_seismic_sliding_p6(ru_p6, arch, cfg)\n\n    mode_s = (getattr(cfg, "stair_seismic_mode", "") or ("SLIDING_P6" if cfg.seismic_isolation_p6 else "ALL_PINNED")).upper()\n    return StairConnectionsBundle(\n        primary_type=cfg.support_connection_type.upper(),\n        stair_seismic_mode=mode_s,\n        conn_shear_mode=(getattr(cfg, "conn_shear_mode", "ANALYSIS_ONLY") or "ANALYSIS_ONLY").upper(),\n        ru_stringer_design_kN=ru_str,\n        ru_landing_design_kN=ru_lb,\n        detail1_double_angle=det1,\n        detail2_box_skew=det2,\n        detail4_shear_wall=det4,\n        detail_footing=det_f,\n        detail_p6_sliding=det_p6,\n        landing_beam_end_conn=lb_conn,\n    )\n'

def _read_lf(p: Path) -> str:
    return p.read_bytes().decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")


def _write_lf(p: Path, text: str) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def _patch(rel_path: str, transform_fn, check_python: bool = False) -> None:
    p = Path(rel_path)
    if not p.exists():
        raise FileNotFoundError(f"فایل یافت نشد: {rel_path}")
    orig = _read_lf(p)
    upd, notes = transform_fn(orig)
    if upd == orig:
        print(f"[OK  ] {rel_path}: قبلاً اعمال شده است.")
        return
    bak = p.with_suffix(p.suffix + ".auditfix.bak")
    if not bak.exists():
        bak.write_bytes(p.read_bytes())
    _write_lf(p, upd)
    if check_python:
        try:
            py_compile.compile(str(p), doraise=True)
        except Exception as exc:
            _write_lf(p, orig)
            raise RuntimeError(f"خطای سینتکس در {rel_path} (بازگردانی شد): {exc}") from exc
    print(f"[DONE] {rel_path}: {', '.join(notes)}")


def _patch_stair_models(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if 'weld_inspection: str = "SHOP_VISUAL"' in text:
        text = text.replace('weld_inspection: str = "SHOP_VISUAL"', 'weld_inspection: str = "MABHAS10_1401"', 1)
        notes.append("default weld_inspection -> MABHAS10_1401 (beta=1.0)")
    if "stair_seismic_mode: str" not in text:
        old_blk = (
            '    fc_concrete_mpa: float = 25.0\n'
            '    seismic_isolation_p6: bool = True\n'
            '    lateral_bracing_at_kinks: bool = False\n'
        )
        new_blk = (
            '    fc_concrete_mpa: float = 25.0\n'
            '    stair_seismic_mode: str = "ALL_PINNED"        # "ALL_PINNED" (مفصلی متعارف فولادی) | "SLIDING_P6" (لغزشی پیوست ۶)\n'
            '    seismic_isolation_p6: bool = False\n'
            '    conn_shear_mode: str = "ANALYSIS_ONLY"        # "ANALYSIS_ONLY" | "MAX_WITH_CAPACITY_PCT" | "CAPACITY_PCT_ONLY"\n'
            '    conn_shear_capacity_pct: float = 0.45\n'
            '    lateral_bracing_at_kinks: bool = False\n'
        )
        if old_blk in text:
            text = text.replace(old_blk, new_blk, 1)
            notes.append("added stair_seismic_mode, conn_shear_mode & conn_shear_capacity_pct to StairConfigInput")
    return text, notes


def _patch_staircase_word(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    # 1. Clean textbook/site reference
    if "توصیه صفحه ۵۲ راهنمای سبزسازه" in text:
        text = text.replace("توصیه صفحه ۵۲ راهنمای سبزسازه", "متعلقات اتصال، ورق‌ها و برشگیرها")
        notes.append("removed external guide name")
    # 2. Fix Weld A OMML torsion arms to match corrected statics!
    old_wa = (
        '            + _mv("f", "uvy2") + _mr(" = ") + _mfrac(_mv("T", "u,1") + _mr("(") + _mv("L", "a") + _mr("/2)"), _mv("J", "w")) + _mr(f" = {det.fuvy2_N_mm:.1f}  ,  ")\n'
        '            + _mv("f", "ux") + _mr(" = ") + _mfrac(_mv("T", "u,1") + _mr("(") + _mv("l", "h") + _mr("-") + _mv("x", "g") + _mr(")"), _mv("J", "w")) + _mr(f" = {det.fux_N_mm:.1f} N/mm"),'
    )
    new_wa = (
        '            + _mv("f", "uvy2") + _mr(" = ") + _mfrac(_mv("T", "u,1") + _mr("(") + _mv("l", "h") + _mr("-") + _mv("x", "g") + _mr(")"), _mv("J", "w")) + _mr(f" = {det.fuvy2_N_mm:.1f}  ,  ")\n'
        '            + _mv("f", "ux") + _mr(" = ") + _mfrac(_mv("T", "u,1") + _mr("(") + _mv("L", "a") + _mr("/2)"), _mv("J", "w")) + _mr(f" = {det.fux_N_mm:.1f} N/mm"),'
    )
    if old_wa in text:
        text = text.replace(old_wa, new_wa, 1)
        notes.append("fixed Weld A OMML torsion arms")

    # 3. Fix Weld B OMML formula to Blodgett AISC Part 10!
    old_wb = (
        '            "گام ۸ (جوش B روی تیر تکیه‌گاهی): تنش خمشی qx، برشی qy و برآیند",\n'
        '            _mv("q", "x") + _mr(" = ") + _mfrac(_mr("3") + _mv("R", "u") + _mv("e", "a"), _mv("L", "a", "2"))\n'
        '            + _mr(" = ") + _mfrac(_mr(f"3×{det.ru_kN*1000:.0f}×{det.e_a_mm:.2f}"), _mr(f"{la:.0f}") + _mv("", "", "2"))\n'
        '            + _mr(f" = {det.qx_b_N_mm:.1f} N/mm   |   ")\n'
        '            + _mv("q", "y") + _mr(" = ") + _mfrac(_mv("R", "u"), _mr("2") + _mv("L", "a")) + _mr(f" = {det.qy_b_N_mm:.1f} N/mm"),\n'
        '            "فرض برش یکنواخت + خمش خطی",'
    )
    new_wb = (
        '            "گام ۸ (جوش B روی تکیه‌گاه — روش بلاجت AISC Part 10): مؤلفه‌های qx و qy",\n'
        '            _mv("q", "y") + _mr(" = ") + _mfrac(_mv("R", "u"), _mr("2") + _mv("L", "a")) + _mr(f" = {det.qy_b_N_mm:.1f} N/mm   |   ")\n'
        '            + _mv("q", "x") + _mr(" = ") + _mv("q", "y") + _mr(" × ") + _mfrac(_mr("3.6") + _mv("e", "2"), _mv("L", "a"))\n'
        '            + _mr(f" = {det.qy_b_N_mm:.1f}×(3.6×{det.angle_leg_mm:.0f}/{la:.0f}) = {det.qx_b_N_mm:.1f} N/mm"),\n'
        '            "روش بلاجت (AISC Part 10 | e2=leg)",'
    )
    if old_wb in text:
        text = text.replace(old_wb, new_wb, 1)
        notes.append("updated Weld B OMML to Blodgett AISC Part 10")
    return text, notes


def _patch_backend_api(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    # 1. Bolted config: wire min_shear_mode, merge_tolerance_pct
    old_bc = '            min_shear_capacity_pct=float(d.get("min_shear_capacity_pct", 0.45)),\n'
    new_bc = (
        '            min_shear_mode=str(d.get("min_shear_mode", "MAX_WITH_CAPACITY_PCT")).upper(),\n'
        '            min_shear_capacity_pct=float(d.get("min_shear_capacity_pct", 0.45)),\n'
        '            merge_tolerance_pct=float(d.get("merge_tolerance_pct", 0.45)),\n'
    )
    if 'min_shear_mode=str(d.get("min_shear_mode"' not in text and old_bc in text:
        text = text.replace(old_bc, new_bc, 1)
        notes.append("wired min_shear_mode & merge_tolerance_pct in _dict_to_bolted_cfg")

    # 2. Staircase config: wire stair_seismic_mode, conn_shear_mode, conn_shear_capacity_pct, weld_inspection default
    old_sc = (
        '            weld_inspection=str(req.get("weld_inspection", "SHOP_VISUAL")),\n'
        '            support_connection_type=str(req.get("support_connection_type", "STEEL_BEAM_DOUBLE_ANGLE")),\n'
        '            fc_concrete_mpa=float(req.get("fc_concrete_mpa", 25.0)),\n'
        '            seismic_isolation_p6=bool(req.get("seismic_isolation_p6", True)),\n'
    )
    new_sc = (
        '            weld_inspection=str(req.get("weld_inspection", "MABHAS10_1401")),\n'
        '            support_connection_type=str(req.get("support_connection_type", "STEEL_BEAM_DOUBLE_ANGLE")),\n'
        '            fc_concrete_mpa=float(req.get("fc_concrete_mpa", 25.0)),\n'
        '            stair_seismic_mode=str(req.get("stair_seismic_mode", "SLIDING_P6" if req.get("seismic_isolation_p6", False) else "ALL_PINNED")).upper(),\n'
        '            seismic_isolation_p6=(str(req.get("stair_seismic_mode", "SLIDING_P6" if req.get("seismic_isolation_p6", False) else "ALL_PINNED")).upper() == "SLIDING_P6"),\n'
        '            conn_shear_mode=str(req.get("conn_shear_mode", "ANALYSIS_ONLY")).upper(),\n'
        '            conn_shear_capacity_pct=float(req.get("conn_shear_capacity_pct", 0.45)),\n'
    )
    if 'stair_seismic_mode=str(req.get(' not in text and old_sc in text:
        text = text.replace(old_sc, new_sc, 1)
        notes.append("wired stair_seismic_mode & conn_shear_mode in _dict_to_stair_config")

    # 3. DXF package options: wire include_simple_bolted
    old_dxf = '                include_simple_connections=bool(od.get("include_simple_connections", True)),\n'
    new_dxf = (
        old_dxf
        + '                include_simple_bolted=bool(od.get("include_simple_bolted", True)),\n'
    )
    if 'include_simple_bolted=bool(od.get(' not in text and old_dxf in text:
        text = text.replace(old_dxf, new_dxf, 1)
        notes.append("wired include_simple_bolted in export_dxf_package_dialog")

    return text, notes


def _patch_html(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    # 1. Bolted tab: add bsShearMode, bsGap, bsMergeTol, bsSeismic matching welded tab!
    if 'id="bsShearMode"' not in text:
        old_bs = (
            '                <div class="field"><label>سقف تیپ/مقطع:</label>\n'
            '                  <input type="number" id="bsMaxTypes" min="1" max="4" value="1" class="ltr" style="width:52px;" />\n'
            '                </div>\n'
            '                <div class="field"><label>حداقل برش %:</label>\n'
            '                  <input type="number" id="bsMinPct" min="0" max="100" value="45" class="ltr" style="width:58px;" />\n'
            '                </div>'
        )
        new_bs = (
            '                <div class="field"><label>بادخور (mm):</label>\n'
            '                  <input type="number" id="bsGap" min="10" max="25" value="15" class="ltr" style="width:54px;" />\n'
            '                </div>\n'
            '                <div class="field"><label>منبع نیروی برش Ru:</label>\n'
            '                  <select id="bsShearMode" style="width:195px;">\n'
            '                    <option value="MAX_WITH_CAPACITY_PCT" selected>بیشینه (ETABS ، درصد ظرفیت تیر)</option>\n'
            '                    <option value="ETABS_ONLY">فقط برش ثقلی LRFD ایتبس</option>\n'
            '                    <option value="CAPACITY_PCT_ONLY">درصد ظرفیت برشی/خمشی تیر</option>\n'
            '                  </select>\n'
            '                </div>\n'
            '                <div class="field"><label>حداقل % ظرفیت:</label>\n'
            '                  <input type="number" id="bsMinPct" min="0" max="100" value="45" class="ltr" style="width:54px;" />\n'
            '                </div>\n'
            '                <div class="field"><label>تلرانس ادغام (%):</label>\n'
            '                  <input type="number" id="bsMergeTol" min="10" max="100" value="45" class="ltr" style="width:54px;" />\n'
            '                </div>\n'
            '                <div class="field"><label>سقف تیپ/گروه:</label>\n'
            '                  <input type="number" id="bsMaxTypes" min="1" max="4" value="1" class="ltr" style="width:50px;" />\n'
            '                </div>\n'
            '                <label class="chk"><input type="checkbox" id="bsSeismic" checked /> کنترل یادداشت‌های لرزه‌ای مبحث ۱۰</label>'
        )
        if old_bs in text:
            text = text.replace(old_bs, new_bs, 1)
            notes.append("added bsShearMode, bsGap, bsMergeTol & bsSeismic to des-bolted")

    # 2. Staircase tab: replace stIsoP6 checkbox + update stWeldInsp + add stSeismicMode & stShearMode!
    if 'id="stSeismicMode"' not in text:
        old_st = (
            '              <div class="field"><label>بازرسی جوش:</label><select id="stWeldInsp"><option value="SHOP_VISUAL">چشمی (β=0.75)</option><option value="SHOP_NDT">NDT (β=1.0)</option></select></div>\n'
            '              <div class="field"><label>بار دیوار پاگرد(kN/m):</label><input type="number" step="0.5" id="stWallOnLand" value="4.5" class="ltr" style="width:56px;" /></div>\n'
            '              <div class="field"><label>f\'c بتن:</label><input type="number" id="stFc" value="25" class="ltr" style="width:52px;" /></div>\n'
            '              <label class="chk"><input type="checkbox" id="stKinkBrace" /> مهار جانبی دو سر رمپ</label>\n'
            '              <label class="chk"><input type="checkbox" id="stIsoP6" checked /> جداسازی پیوست ۶</label>'
        )
        new_st = (
            '              <div class="field"><label>ضریب جوش:</label><select id="stWeldInsp"><option value="MABHAS10_1401" selected>مبحث ۱۰-۱۴۰۱ (β=1.0)</option><option value="VISUAL_BETA075">چشمی محافظه‌کارانه (β=0.75)</option></select></div>\n'
            '              <div class="field"><label>بار دیوار پاگرد(kN/m):</label><input type="number" step="0.5" id="stWallOnLand" value="4.5" class="ltr" style="width:56px;" /></div>\n'
            '              <div class="field"><label>f\'c بتن:</label><input type="number" id="stFc" value="25" class="ltr" style="width:52px;" /></div>\n'
            '              <div class="field"><label>سیستم لرزه‌ای اتصالات:</label>\n'
            '                <select id="stSeismicMode" style="width:205px;">\n'
            '                  <option value="ALL_PINNED" selected>همه اتصالات مفصلی متعارف (فولادی)</option>\n'
            '                  <option value="SLIDING_P6">جداسازی لغزشی لوبیایی (پیوست ۶ - ۲۸۰۰)</option>\n'
            '                </select>\n'
            '              </div>\n'
            '              <div class="field"><label>منبع برش اتصالات Ru:</label>\n'
            '                <select id="stShearMode" style="width:185px;">\n'
            '                  <option value="ANALYSIS_ONLY" selected>فقط برش واقعی تحلیل راهپله</option>\n'
            '                  <option value="MAX_WITH_CAPACITY_PCT">بیشینه (تحلیل ، % ظرفیت تیر)</option>\n'
            '                  <option value="CAPACITY_PCT_ONLY">درصد ظرفیت برشی/خمشی تیر</option>\n'
            '                </select>\n'
            '              </div>\n'
            '              <div class="field"><label>% ظرفیت:</label><input type="number" id="stShearPct" min="15" max="100" value="45" class="ltr" style="width:50px;" /></div>\n'
            '              <label class="chk"><input type="checkbox" id="stKinkBrace" /> مهار جانبی دو سر رمپ</label>'
        )
        if old_st in text:
            text = text.replace(old_st, new_st, 1)
            notes.append("replaced stIsoP6 with stSeismicMode (ALL_PINNED / SLIDING_P6), stShearMode & MABHAS10_1401 weld option")

    # 3. DXF page: add dxfSimpleBolted checkbox
    if 'id="dxfSimpleBolted"' not in text:
        old_cb = '<label class="chk"><input type="checkbox" id="dxfSimple" checked /> اتصالات مفصلی جوشی (S-05S)</label>'
        new_cb = old_cb + '\n            <label class="chk"><input type="checkbox" id="dxfSimpleBolted" checked /> اتصالات مفصلی پیچی (S-05B)</label>'
        if old_cb in text:
            text = text.replace(old_cb, new_cb, 1)
            notes.append("added dxfSimpleBolted checkbox to DXF export page")

    return text, notes


def _patch_bolted_ui_js(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    old_fn = (
        "      max_types_per_group:   Number($('bsMaxTypes') ? $('bsMaxTypes').value : 1) || 1,\n"
        "      min_shear_capacity_pct: (Number($('bsMinPct') ? $('bsMinPct').value : 45) || 45) / 100.0,\n"
        "      seismic_project:       true,"
    )
    new_fn = (
        "      gap_mm:                Number($('bsGap') ? $('bsGap').value : 15) || 15,\n"
        "      min_shear_mode:        $('bsShearMode') ? $('bsShearMode').value : 'MAX_WITH_CAPACITY_PCT',\n"
        "      min_shear_capacity_pct: (Number($('bsMinPct') ? $('bsMinPct').value : 45) || 45) / 100.0,\n"
        "      merge_tolerance_pct:   (Number($('bsMergeTol') ? $('bsMergeTol').value : 45) || 45) / 100.0,\n"
        "      max_types_per_group:   Number($('bsMaxTypes') ? $('bsMaxTypes').value : 1) || 1,\n"
        "      seismic_project:       $('bsSeismic') ? !!$('bsSeismic').checked : true,"
    )
    if "min_shear_mode:" not in text and old_fn in text:
        text = text.replace(old_fn, new_fn, 1)
        notes.append("wired bsShearMode, bsGap, bsMergeTol & bsSeismic in simple_bolted_ui.js")
    return text, notes


def _patch_stair_ui_js(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    old_cfg = "      seismic_isolation_p6: $('stIsoP6').checked,"
    new_cfg = (
        "      stair_seismic_mode: $('stSeismicMode') ? $('stSeismicMode').value : 'ALL_PINNED',\n"
        "      seismic_isolation_p6: ($('stSeismicMode') ? $('stSeismicMode').value === 'SLIDING_P6' : false),\n"
        "      conn_shear_mode: $('stShearMode') ? $('stShearMode').value : 'ANALYSIS_ONLY',\n"
        "      conn_shear_capacity_pct: (Number($('stShearPct') ? $('stShearPct').value : 45) || 45) / 100.0,"
    )
    if "stair_seismic_mode:" not in text and old_cfg in text:
        text = text.replace(old_cfg, new_cfg, 1)
        notes.append("wired stSeismicMode & stShearMode in stair_ui.js")

    old_full = "descHtml = `<div><b>نمای کل دستگاه پله (${pkg.architecture.stair_layout}):</b> ${pkg.architecture.n_risers_total} پله | شمشیری <b>${pkg.stringer.profile_name}</b> | تیر پاگرد <b>${pkg.landing_beam.profile_name}</b> | درز پیوست ۶: <b>${pkg.architecture.seismic_gap_p6_mm}mm</b></div>`;"
    new_full = "descHtml = `<div><b>نمای کل دستگاه پله (${pkg.architecture.stair_layout}):</b> ${pkg.architecture.n_risers_total} پله | شمشیری <b>${pkg.stringer.profile_name}</b> | تیر پاگرد <b>${pkg.landing_beam.profile_name}</b> | سیستم اتصال: <b>${pkg.config.seismic_isolation_p6 ? ('جداسازی لغزشی لوبیایی پیوست ۶ (' + pkg.architecture.seismic_gap_p6_mm + 'mm)') : 'همه اتصالات مفصلی متعارف (فولادی)'}</b> | Ru طرح اتصال: <b>${c.ru_stringer_design_kN || pkg.stringer.vu_max_kN} kN</b></div>`;"
    if old_full in text:
        text = text.replace(old_full, new_full, 1)
        notes.append("updated FULL summary line for ALL_PINNED vs SLIDING_P6")

    old_p6 = "descHtml = `<div><b>${d.conn_code}:</b> درز جداسازی <b>${d.seismic_gap_mm}mm</b> | سوراخ لوبیایی <b>L=${d.slot_length_mm}mm</b> | نشیمن ایمن <b>${d.seat_bearing_len_mm}mm</b></div>`;"
    new_p6 = "descHtml = d.is_active ? `<div><b>${d.conn_code}:</b> درز جداسازی <b>${d.seismic_gap_mm}mm</b> | سوراخ لوبیایی <b>L=${d.slot_length_mm}mm</b> | نشیمن ایمن <b>${d.seat_bearing_len_mm}mm</b></div>` : `<div><b>${d.conn_code}:</b> <span style=\"color:#4ade80;\">${d.title_fa}</span> — ${d.pad_material_note}</div>`;"
    if old_p6 in text:
        text = text.replace(old_p6, new_p6, 1)
        notes.append("updated P6 summary display for ALL_PINNED mode")
    return text, notes


def _patch_app_js(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    old_ln = "      include_simple_connections: $('dxfSimple') ? $('dxfSimple').checked : true,\n"
    new_ln = old_ln + "      include_simple_bolted: $('dxfSimpleBolted') ? $('dxfSimpleBolted').checked : true,\n"
    if "include_simple_bolted:" not in text and old_ln in text:
        text = text.replace(old_ln, new_ln, 1)
        notes.append("wired dxfSimpleBolted in app.js")
    return text, notes


def main() -> None:
    print("=" * 88)
    print("اصلاح کامل محاسبات اتصالات راهپله + سوییچ مفصلی/لغزشی ۲۸۰۰ + منبع نیروی برش Ru (پیچی و راهپله)")
    print("=" * 88)
    _write_lf(Path("design/staircase/connections.py"), NEW_STAIR_CONNECTIONS_PY)
    py_compile.compile("design/staircase/connections.py", doraise=True)
    print("[DONE] design/staircase/connections.py: rewritten with exact AISC/Mabhas10-1401/ACI318-17 & ALL_PINNED/SLIDING_P6")

    _patch("design/staircase/models.py", _patch_stair_models, check_python=True)
    _patch("reports/staircase_word.py", _patch_staircase_word, check_python=True)
    _patch("ui_web/backend_api.py", _patch_backend_api, check_python=True)
    _patch("ui_web/assets/index.html", _patch_html, check_python=False)
    _patch("ui_web/assets/simple_bolted_ui.js", _patch_bolted_ui_js, check_python=False)
    _patch("ui_web/assets/stair_ui.js", _patch_stair_ui_js, check_python=False)
    _patch("ui_web/assets/app.js", _patch_app_js, check_python=False)
    print("=" * 88)
    print("✔ تمام اصلاحات راهپله و مفصلی پیچی با موفقیت نصب شد! 'python main.py' را اجرا کنید.")


if __name__ == "__main__":
    main()
