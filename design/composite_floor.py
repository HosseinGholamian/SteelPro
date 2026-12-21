# -*- coding: utf-8 -*-
"""
design/composite_floor.py
موتور کامل طراحی و کنترل اعضای مختلط سقف و ستون‌های پرشده با بتن (CFT)
مطابق بخش ۱۰-۲-۸-۱۰ مبحث دهم مقررات ملی ساختمان (ویرایش ۱۴۰۱ — روش LRFD):
  ۱) طراحی و کنترل تیرهای مختلط سقف با عرشه فولادی یا دال بتنی توپر (بند ۱۰-۲-۸-۱۰-۳ و ۱۰-۲-۸-۱۰-۸):
       • پهنای مؤثر دال بتنی (be) با تشخیص خودکار فاصله تیرهای مجاور در پلان
       • کنترل‌های مصالح و هندسه عرشه (hr<=75، wr>=50، t_top>=55/80، پوشش>=15، ارتفاع گل‌میخ بالای عرشه>=40)
       • کنترل مرحله حین اجرا (بدون پایه موقت / با پایه موقت) برای وزن بتن تر + بار اجرایی + خیز بتن تر
       • مقاومت خمشی مثبت φb·Mn+ (جان فشرده: توزیع پلاستیک کامل و ناقص با PNA در دال/بال/جان؛
         جان لاغر: مقطع تبدیل‌یافته الاستیک با/بدون پایه موقت روابط ۱۰-۲-۸-۱۰-۱۸ و ۱۹ و Seff)
       • مقاومت برشی جان (بند ۱۰-۲-۸-۱۰-۴-الف) و کنترل خیز سرویس (بند ۱۰-۲-۸-۱۰-۳-۴ با Ieq و Ipos,eff)
       • طراحی برشگیرهای گل‌میخ کلاهک‌دار (جدول ۱۰-۲-۸-۱۰-۴ با Rg, Rp) و ناودانی (رابطه ۱۰-۲-۸-۱۰-۳۷ + ۴ نسبت هندسی)
       • تولید نقشه دقیق چیدمان برشگیر هر تیر (خارج از ناحیه حفاظت‌شده بند ۱۰-۳-۲-۱۷-پ) برای ارسال مستقیم به Tekla!
  ۲) کنترل‌های تکمیلی ستون‌های مختلط پرشده با بتن CFT (بندهای ۱۰-۲-۸-۱۰-۱-۳، ۲-۲، ۶ و ۱۰):
       • طبقه‌بندی فشرده/غیرفشرده/لاغر (جدول‌های ۱۰-۲-۸-۱۰-۱ و ۲)
       • مقاومت فشاری φc·Pn، سختی مؤثر (EI)eff، انتقال بار طولی (چسبندگی Fin)
       • کنترل فشار هیدرواستاتیک بتن‌ریزی داخل ستون‌های قوطی (روابط ۱۰-۲-۸-۱۰-۴۲ و ۴۳ + حداکثر ارتفاع مجاز هر مرحله بتن‌ریزی)
"""

from __future__ import annotations

import math
import re
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

from config.project_config import DesignParameters
from core.models import BeamData, ColumnData, SectionGeometry, StructuralModelSnapshot
from design.base import (
    CheckItem,
    compute_beam_web_shear_capacity,
    get_beam_sec_and_mat,
)

E_STEEL_MPA = 200_000.0

# مشخصات استاندارد ناودانی‌های برشگیر (mm)
CHANNEL_CONNECTOR_CATALOG: Dict[str, Dict[str, float]] = {
    "UNP80":  {"H": 80.0,  "bf": 45.0, "tw": 6.0, "tf": 8.0,  "r": 8.0,  "tekla": "UPN80"},
    "UNP100": {"H": 100.0, "bf": 50.0, "tw": 6.0, "tf": 8.5,  "r": 8.5,  "tekla": "UPN100"},
    "UNP120": {"H": 120.0, "bf": 55.0, "tw": 7.0, "tf": 9.0,  "r": 9.0,  "tekla": "UPN120"},
    "UNP140": {"H": 140.0, "bf": 60.0, "tw": 7.0, "tf": 10.0, "r": 10.0, "tekla": "UPN140"},
}


@dataclass
class CompositeFloorParams:
    """پارامترهای قابل تنظیم طراحی سقف مختلط و کنترل CFT (بخش ۱۰-۲-۸-۱۰ مبحث دهم ۱۴۰۱)."""
    slab_system: str = "COMPOSITE_DECK"       # "COMPOSITE_DECK" | "SOLID_SLAB"
    fc_mpa: float = 25.0                      # مقاومت فشاری مشخصه بتن دال (MPa)
    wc_kg_m3: float = 2400.0                  # جرم مخصوص بتن (kg/m3)
    is_lightweight: bool = False

    # هندسه دال و عرشه فولادی (mm)
    slab_top_mm: float = 60.0                 # ضخامت بتن بالای کنگره (عرشه >= 55) یا کل دال توپر (>= 80)
    deck_hr_mm: float = 70.0                  # ارتفاع اسمی کنگره عرشه (<= 75mm؛ S.A.P.75 = 70mm)
    deck_wr_mm: float = 120.0                 # پهنای متوسط کنگره پرشده با بتن (>= 50mm)
    deck_pitch_mm: float = 305.0              # گام کنگره‌ها (mm)
    deck_orientation: str = "AUTO"            # "AUTO" | "PERPENDICULAR" | "PARALLEL"
    strong_side_stud: bool = False            # آیا فاصله جانبی نیم‌ارتفاع کنگره >= 50mm رعایت شده (Rp=0.75 vs 0.60)?

    # بارگذاری ثقلی پشتیبان (برای حالت بدون نیروی استخراج‌شده و بار حین اجرا)
    super_dead_kn_m2: float = 2.0             # بار مرده غیرسازه‌ای (کف‌سازی، تیغه‌بندی، تأسیسات)
    live_kn_m2: float = 2.5                   # بار زنده بهره‌برداری
    construction_live_kn_m2: float = 1.0      # بار زنده حین بتن‌ریزی
    is_shored: bool = False                   # False = بدون پایه موقت (رایج در ایران)

    # مشخصات برشگیرها (گل‌میخ یا ناودانی)
    connector_type: str = "STUD"              # "STUD" | "CHANNEL"
    stud_diam_mm: float = 19.0                # قطر گل‌میخ (<= 20mm در تیر مختلط)
    stud_height_mm: float = 115.0             # ارتفاع کل گل‌میخ پس از نصب
    stud_fu_mpa: float = 450.0                # مقاومت کششی نهایی فولاد گل‌میخ (MPa)
    studs_per_rib: int = 1                    # تعداد گل‌میخ در عرض کنگره (1، 2 یا 3)
    channel_profile: str = "UNP100"           # پروفیل ناودانی برشگیر
    channel_length_mm: float = 100.0          # طول برش ناودانی la (mm)
    target_composite_ratio: float = 1.0       # درجه اختلاط هدف (0.25 .. 1.0)

    # میلگرد طولی دال در ناحیه لنگر منفی (تیرهای پیوسته/قاب خمشی)
    neg_rebar_ratio_pct: float = 0.0
    fyr_mpa: float = 400.0

    # پارامترهای کنترل ستون‌های مختلط پرشده با بتن CFT (بند ۱۰-۲-۸-۱۰-۱۰)
    cft_fc_mpa: float = 35.0                  # بتن پیش‌فرض CFT (اگر در نام مقطع مثل -C50 درج نشده باشد)
    cft_pour_height_m: float = 0.0            # 0 = ارتفاع کامل هر طبقه ستون
    cft_gamma_c_kn_m3: float = 24.0           # وزن مخصوص بتن تر داخل CFT (kN/m3)
    story_filter: str = "ALL"

    @classmethod
    def from_dict(cls, d: Optional[Dict[str, Any]]) -> "CompositeFloorParams":
        if not d:
            return cls()
        clean = {k: v for k, v in d.items() if k in cls.__dataclass_fields__}
        return cls(**clean)


@dataclass
class CompositeBeamDesignResult:
    beam_name: str
    beam_label: str
    story: str
    beam_section: str
    pin_status: str
    length_m: float
    s_left_m: float
    s_right_m: float
    b_eff_mm: float
    deck_orientation: str                     # "PERPENDICULAR" | "PARALLEL" | "SOLID_SLAB"
    web_class: str                            # "COMPACT_PLASTIC" | "SLENDER_ELASTIC"
    composite_action: str                     # "FULL" | "PARTIAL" | "NON_COMPOSITE"
    composite_ratio: float                    # ΣQn / Vh
    pna_location: str                         # "SLAB" | "TOP_FLANGE" | "WEB" | "ELASTIC_TR"

    # تقاضاها و ظرفیت‌ها
    mu_const_kNm: float
    phi_mn_bare_kNm: float
    dcr_const: float
    mu_pos_kNm: float
    phi_mn_pos_kNm: float
    dcr_flexure: float
    vu_kN: float
    phi_vn_kN: float
    dcr_shear: float
    deflection_live_mm: float
    deflection_live_lim_mm: float
    deflection_tot_mm: float
    deflection_tot_lim_mm: float
    dcr_deflection: float

    # طراحی برشگیرها (خوراک مستقیم Tekla و نقشه‌ها!)
    connector_type: str                       # "STUD" | "CHANNEL"
    connector_label: str                      # e.g. "Ø19×105" or "UNP100 L=100"
    qn_single_kN: float
    rg: float
    rp: float
    vh_full_kN: float
    n_half_req: int
    n_total_beam: int
    spacing_mm: float
    studs_per_rib: int
    protected_zone_end_mm: float
    i_eq_cm4: float
    y_bar_tr_mm: float
    a_conc_block_mm: float

    checks: List[CheckItem] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    governing_check: str = ""
    d_mm: float = 0.0
    bf_mm: float = 0.0
    tf_mm: float = 0.0
    tw_mm: float = 0.0
    max_dcr: float = 0.0
    is_ok: bool = True

    def to_dict(self) -> Dict[str, Any]:
        return {
            "beam_name": self.beam_name,
            "beam_label": self.beam_label,
            "story": self.story,
            "beam_section": self.beam_section,
            "pin_status": self.pin_status,
            "length_m": self.length_m,
            "s_left_m": self.s_left_m,
            "s_right_m": self.s_right_m,
            "b_eff_mm": self.b_eff_mm,
            "deck_orientation": self.deck_orientation,
            "web_class": self.web_class,
            "composite_action": self.composite_action,
            "composite_ratio": self.composite_ratio,
            "pna_location": self.pna_location,
            "mu_const_kNm": self.mu_const_kNm,
            "phi_mn_bare_kNm": self.phi_mn_bare_kNm,
            "dcr_const": self.dcr_const,
            "mu_pos_kNm": self.mu_pos_kNm,
            "phi_mn_pos_kNm": self.phi_mn_pos_kNm,
            "dcr_flexure": self.dcr_flexure,
            "vu_kN": self.vu_kN,
            "phi_vn_kN": self.phi_vn_kN,
            "dcr_shear": self.dcr_shear,
            "deflection_live_mm": self.deflection_live_mm,
            "deflection_live_lim_mm": self.deflection_live_lim_mm,
            "deflection_tot_mm": self.deflection_tot_mm,
            "deflection_tot_lim_mm": self.deflection_tot_lim_mm,
            "dcr_deflection": self.dcr_deflection,
            "connector_type": self.connector_type,
            "connector_label": self.connector_label,
            "qn_single_kN": self.qn_single_kN,
            "rg": self.rg,
            "rp": self.rp,
            "vh_full_kN": self.vh_full_kN,
            "n_half_req": self.n_half_req,
            "n_total_beam": self.n_total_beam,
            "spacing_mm": self.spacing_mm,
            "studs_per_rib": self.studs_per_rib,
            "protected_zone_end_mm": self.protected_zone_end_mm,
            "i_eq_cm4": self.i_eq_cm4,
            "y_bar_tr_mm": self.y_bar_tr_mm,
            "a_conc_block_mm": self.a_conc_block_mm,
            "checks": [c.to_dict() for c in self.checks],
            "warnings": list(self.warnings),
            "governing_check": self.governing_check,
            "d_mm": self.d_mm,
            "bf_mm": self.bf_mm,
            "tf_mm": self.tf_mm,
            "tw_mm": self.tw_mm,
            "max_dcr": self.max_dcr,
            "is_ok": self.is_ok,
        }


@dataclass
class CftColumnCheckResult:
    col_name: str
    col_label: str
    story: str
    section_name: str
    shape_kind: str                           # "BOX" | "CIRCULAR"
    h_mm: float
    b_mm: float
    t_mm: float
    fc_mpa: float
    fy_mpa: float
    as_ratio_pct: float                       # As / Ag (%) >= 1%
    axial_class: str                          # "COMPACT" | "NONCOMPACT" | "SLENDER" | "EXCEEDS_MAX"
    flexure_class: str
    phi_pn_kN: float
    phi_pt_kN: float
    ei_eff_kNm2: float
    c3_factor: float
    # انتقال بار طولی (چسبندگی)
    fin_mpa: float
    lin_mm: float
    phi_rn_bond_kN: float
    # فشار هیدرواستاتیک بتن‌ریزی (بند ۱۰-۲-۸-۱۰-۱۰)
    pour_height_m: float
    p_hydro_mpa: float
    sigma_max_mpa: float
    sigma_allow_mpa: float
    dcr_hydro_stress: float
    delta_max_mm: float
    delta_allow_mm: float
    dcr_hydro_defl: float
    max_safe_pour_height_m: float
    checks: List[CheckItem] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    is_ok: bool = True

    def to_dict(self) -> Dict[str, Any]:
        return {
            "col_name": self.col_name,
            "col_label": self.col_label,
            "story": self.story,
            "section_name": self.section_name,
            "shape_kind": self.shape_kind,
            "h_mm": self.h_mm,
            "b_mm": self.b_mm,
            "t_mm": self.t_mm,
            "fc_mpa": self.fc_mpa,
            "fy_mpa": self.fy_mpa,
            "as_ratio_pct": self.as_ratio_pct,
            "axial_class": self.axial_class,
            "flexure_class": self.flexure_class,
            "phi_pn_kN": self.phi_pn_kN,
            "phi_pt_kN": self.phi_pt_kN,
            "ei_eff_kNm2": self.ei_eff_kNm2,
            "c3_factor": self.c3_factor,
            "fin_mpa": self.fin_mpa,
            "lin_mm": self.lin_mm,
            "phi_rn_bond_kN": self.phi_rn_bond_kN,
            "pour_height_m": self.pour_height_m,
            "p_hydro_mpa": self.p_hydro_mpa,
            "sigma_max_mpa": self.sigma_max_mpa,
            "sigma_allow_mpa": self.sigma_allow_mpa,
            "dcr_hydro_stress": self.dcr_hydro_stress,
            "delta_max_mm": self.delta_max_mm,
            "delta_allow_mm": self.delta_allow_mm,
            "dcr_hydro_defl": self.dcr_hydro_defl,
            "max_safe_pour_height_m": self.max_safe_pour_height_m,
            "checks": [c.to_dict() for c in self.checks],
            "warnings": list(self.warnings),
            "is_ok": self.is_ok,
        }


@dataclass
class CompositeFloorProjectReport:
    params: CompositeFloorParams
    beams: List[CompositeBeamDesignResult] = field(default_factory=list)
    cft_columns: List[CftColumnCheckResult] = field(default_factory=list)
    # نقشه سریع برای انتقال مستقیم به Tekla (beam_name -> layout dict)
    beam_connector_layouts: Dict[str, Dict[str, Any]] = field(default_factory=dict)

    def summary_dict(self) -> Dict[str, Any]:
        n_b = len(self.beams)
        n_b_ok = sum(1 for x in self.beams if x.is_ok)
        n_c = len(self.cft_columns)
        n_c_ok = sum(1 for x in self.cft_columns if x.is_ok)
        tot_conn = sum(x.n_total_beam for x in self.beams)
        return {
            "params": asdict(self.params),
            "beams_total": n_b,
            "beams_ok": n_b_ok,
            "beams_ng": n_b - n_b_ok,
            "total_shear_connectors": tot_conn,
            "cft_total": n_c,
            "cft_ok": n_c_ok,
            "cft_ng": n_c - n_c_ok,
            "beams": [b.to_dict() for b in self.beams],
            "cft_columns": [c.to_dict() for c in self.cft_columns],
        }

    def ui_summary_dict(self, max_beams: int = 500) -> Dict[str, Any]:
        """خلاصه فوق‌سبک (< 300 KB به‌جای 42 MB!) برای ارسال سریع به رابط کاربری PyWebView."""
        n_b = len(self.beams)
        n_b_ok = sum(1 for x in self.beams if x.is_ok)
        n_c = len(self.cft_columns)
        n_c_ok = sum(1 for x in self.cft_columns if x.is_ok)
        tot_conn = sum(x.n_total_beam for x in self.beams)
        # تمام تیرهای ردشده در اولویت + بقیه تا سقف max_beams بدون آرایه حجیم checks (به‌جز تیر اول)
        ng_b = [b for b in self.beams if not b.is_ok]
        ok_b = [b for b in self.beams if b.is_ok]
        sel_b = (ng_b + ok_b)[:max(100, int(max_beams))]
        compact_beams = []
        for idx, b in enumerate(sel_b):
            row = {
                "beam_name": b.beam_name,
                "beam_label": b.beam_label,
                "story": b.story,
                "beam_section": b.beam_section,
                "pin_status": b.pin_status,
                "length_m": b.length_m,
                "s_left_m": b.s_left_m,
                "s_right_m": b.s_right_m,
                "b_eff_mm": b.b_eff_mm,
                "deck_orientation": b.deck_orientation,
                "composite_action": b.composite_action,
                "composite_ratio": b.composite_ratio,
                "pna_location": b.pna_location,
                "mu_pos_kNm": b.mu_pos_kNm,
                "phi_mn_pos_kNm": b.phi_mn_pos_kNm,
                "connector_type": b.connector_type,
                "connector_label": b.connector_label,
                "qn_single_kN": b.qn_single_kN,
                "rg": b.rg,
                "rp": b.rp,
                "n_total_beam": b.n_total_beam,
                "spacing_mm": b.spacing_mm,
                "studs_per_rib": b.studs_per_rib,
                "protected_zone_end_mm": b.protected_zone_end_mm,
                "i_eq_cm4": b.i_eq_cm4,
                "a_conc_block_mm": b.a_conc_block_mm,
                "governing_check": b.governing_check,
                "d_mm": b.d_mm,
                "bf_mm": b.bf_mm,
                "tf_mm": b.tf_mm,
                "tw_mm": b.tw_mm,
                "max_dcr": b.max_dcr,
                "is_ok": b.is_ok,
            }
            if idx == 0:
                row["checks"] = [c.to_dict() for c in b.checks]
                row["warnings"] = list(b.warnings)
            compact_beams.append(row)
        return {
            "params": asdict(self.params),
            "beams_total": n_b,
            "beams_shown": len(compact_beams),
            "beams_ok": n_b_ok,
            "beams_ng": n_b - n_b_ok,
            "total_shear_connectors": tot_conn,
            "cft_total": n_c,
            "cft_ok": n_c_ok,
            "cft_ng": n_c - n_c_ok,
            "beams": compact_beams,
            "cft_columns": [c.to_dict() for c in self.cft_columns],
        }


# ==============================================================================
# ۱) توابع مکانیکی پایه (Ec، ظرفیت برشگیر، مقطع پلاستیک و تبدیل‌یافته الاستیک)
# ==============================================================================
def calc_concrete_ec_mpa(fc_mpa: float, wc_kg_m3: float = 2400.0) -> float:
    """مدول الاستیسیته بتن (MPa) مطابق بند ۱۰-۲-۸-۱۰-۲-۲-۱-ب: Ec = 0.043 * wc^1.5 * sqrt(f'c)."""
    return 0.043 * (max(1400.0, float(wc_kg_m3)) ** 1.5) * math.sqrt(max(10.0, float(fc_mpa)))


def calc_stud_rg_rp(
    has_deck: bool,
    deck_orientation: str,
    wr_mm: float,
    hr_mm: float,
    studs_per_rib: int = 1,
    strong_side_stud: bool = False,
) -> Tuple[float, float]:
    """ضرایب Rg و Rp مطابق جدول ۱۰-۲-۸-۱۰-۴ مبحث دهم ۱۴۰۱."""
    if not has_deck or deck_orientation == "SOLID_SLAB":
        return 1.0, 0.75
    if deck_orientation == "PARALLEL":
        ratio = wr_mm / max(1.0, hr_mm)
        rg = 1.0 if ratio >= 1.5 else 0.85
        return rg, 0.75
    # PERPENDICULAR
    n = max(1, int(studs_per_rib))
    rg = 1.0 if n == 1 else (0.85 if n == 2 else 0.70)
    rp = 0.75 if strong_side_stud else 0.60
    return rg, rp


def calc_single_connector_qn(
    cparams: CompositeFloorParams,
    ec_mpa: float,
    deck_orientation: str,
) -> Tuple[float, float, float, str, List[CheckItem]]:
    """
    محاسبه مقاومت برشی اسمی تک برشگیر Qn (kN) و کنترل‌های هندسی بند ۱۰-۲-۸-۱۰-۸:
      - STUD   : رابطه ۱۰-۲-۸-۱۰-۳۶ (Qn = min(0.5*Asa*sqrt(f'c*Ec), Rg*Rp*Asa*Fu))
      - CHANNEL: رابطه ۱۰-۲-۸-۱۰-۳۷ (Qn = 0.3*(tf + 0.5*tw)*la*sqrt(f'c*Ec) + ۴ نسبت هندسی)
    """
    has_deck = (cparams.slab_system == "COMPOSITE_DECK")
    fc = cparams.fc_mpa
    checks: List[CheckItem] = []

    if str(cparams.connector_type).upper() == "CHANNEL":
        ch_name = str(cparams.channel_profile or "UNP100").upper().replace(" ", "")
        ch = CHANNEL_CONNECTOR_CATALOG.get(ch_name, CHANNEL_CONNECTOR_CATALOG["UNP100"])
        la = max(40.0, float(cparams.channel_length_mm or 100.0))
        tf_c, tw_c, h_c, r_c = ch["tf"], ch["tw"], ch["H"], ch["r"]
        qn_kn = 0.3 * (tf_c + 0.5 * tw_c) * la * math.sqrt(fc * ec_mpa) * 1e-3

        # کنترل ۴ نسبت هندسی عدم نیاز به لحاظ خروج‌ازمرکزیت جوش ناودانی (بند ۱۰-۲-۸-۱۰-۸-پ)
        r1 = tf_c / tw_c
        r2 = h_c / tw_c
        r3 = la / tf_c
        r4 = r_c / tw_c
        ratios_ok = (1.0 <= r1 <= 5.5) and (r2 > 8.0) and (r3 > 6.0) and (0.5 <= r4 <= 1.6)
        checks.append(CheckItem(
            "نسبت‌های هندسی ناودانی برشگیر (حذف خروج‌ازمرکزیت)",
            "10-2-8-10-8-پ",
            0.0, 1.0, "-",
            f"tf/tw={r1:.2f}∈[1,5.5], H/tw={r2:.1f}>8, la/tf={r3:.1f}>6, r/tw={r4:.2f}∈[0.5,1.6]",
            passed=ratios_ok,
        ))
        t_tot = (cparams.slab_top_mm + cparams.deck_hr_mm) if has_deck else cparams.slab_top_mm
        cov_c = t_tot - h_c
        checks.append(CheckItem(
            "پوشش بتن روی برشگیر ناودانی (≥ 20mm)",
            "10-2-8-10-8-الف",
            20.0, max(0.0, cov_c), "mm",
            f"t_tot={t_tot:.0f} - H={h_c:.0f} = {cov_c:.1f}mm",
            passed=(cov_c >= 20.0 - 1e-6),
        ))
        return qn_kn, 1.0, 1.0, f"{ch_name} L={la:.0f}", checks

    # گل‌میخ کلاهک‌دار (STUD)
    d = max(10.0, float(cparams.stud_diam_mm or 19.0))
    hs = max(50.0, float(cparams.stud_height_mm or 105.0))
    asa = 0.25 * math.pi * d * d
    rg, rp = calc_stud_rg_rp(
        has_deck=has_deck,
        deck_orientation=deck_orientation,
        wr_mm=cparams.deck_wr_mm,
        hr_mm=cparams.deck_hr_mm,
        studs_per_rib=cparams.studs_per_rib,
        strong_side_stud=cparams.strong_side_stud,
    )
    q_conc = 0.5 * asa * math.sqrt(fc * ec_mpa) * 1e-3
    q_steel = rg * rp * asa * cparams.stud_fu_mpa * 1e-3
    qn_kn = min(q_conc, q_steel)

    # کنترل‌های هندسی گل‌میخ (بند ۱۰-۲-۸-۱۰-۳-۳-پ و ۱۰-۲-۸-۱۰-۸-الف)
    checks.append(CheckItem(
        "حداکثر قطر گل‌میخ در تیر مختلط (d ≤ 20mm)",
        "10-2-8-10-8-الف",
        d, 20.0, "mm",
        f"Ø{d:.0f}mm",
    ))
    checks.append(CheckItem(
        "حداقل طول گل‌میخ (Hs ≥ 4d)",
        "10-2-8-10-8-الف",
        4.0 * d, hs, "mm",
        f"Hs={hs:.0f}mm ≥ {4.0*d:.0f}mm",
        passed=(hs >= 4.0 * d - 1e-6),
    ))
    if has_deck:
        above_deck = hs - cparams.deck_hr_mm
        min_above = max(40.0, 0.5 * cparams.slab_top_mm)
        checks.append(CheckItem(
            "ارتفاع گل‌میخ بالای عرشه (≥ max(40, 0.5·t_top))",
            "10-2-8-10-3-3-پ",
            min_above, max(0.0, above_deck), "mm",
            f"Hs-hr = {above_deck:.0f}mm ≥ {min_above:.0f}mm",
            passed=(above_deck >= min_above - 1e-6),
        ))
        cov_s = (cparams.deck_hr_mm + cparams.slab_top_mm) - hs
    else:
        checks.append(CheckItem(
            "ارتفاع گل‌میخ در دال توپر (Hs ≥ 0.5·t_slab)",
            "10-2-8-10-8-الف",
            0.5 * cparams.slab_top_mm, hs, "mm",
            f"Hs={hs:.0f}mm ≥ {0.5*cparams.slab_top_mm:.0f}mm",
            passed=(hs >= 0.5 * cparams.slab_top_mm - 1e-6),
        ))
        cov_s = cparams.slab_top_mm - hs

    checks.append(CheckItem(
        "پوشش بتن روی گل‌میخ (≥ 15mm)",
        "10-2-8-10-8-الف",
        15.0, max(0.0, cov_s), "mm",
        f"cover = {cov_s:.1f}mm ≥ 15mm",
        passed=(cov_s >= 15.0 - 1e-6),
    ))
    return qn_kn, rg, rp, f"Ø{d:.0f}×{hs:.0f}", checks


def calc_plastic_composite_mn_pos(
    d_mm: float,
    bf_mm: float,
    tf_mm: float,
    tw_mm: float,
    fy_mpa: float,
    fc_mpa: float,
    b_eff_mm: float,
    t_top_mm: float,
    hr_mm: float,
    c_conc_kN: float,
) -> Tuple[float, str, float]:
    """
    محاسبه تحلیلی دقیق مقاومت خمشی پلاستیک مثبت Mn+ (kN·m) برای مقطع I متقارن + دال بتنی
    (حالت مختلط کامل و ناقص — بند ۱۰-۲-۸-۱۰-۳-۳-الف-۱، شکل‌های ۱۰-۲-۸-۱۰-۲ و ۳).
    برگشت: (Mn_pos_kNm, pna_location, a_block_mm)
    """
    h_w = max(1.0, d_mm - 2.0 * tf_mm)
    a_f = bf_mm * tf_mm
    a_w = h_w * tw_mm
    a_s = 2.0 * a_f + a_w

    py_kN = a_s * fy_mpa * 1e-3
    pyf_kN = a_f * fy_mpa * 1e-3
    c_eff = max(0.0, min(py_kN, float(c_conc_kN)))

    # عمق بلوک فشاری بتن a (از بالاترین تار دال بتنی)
    a_mm = (c_eff * 1e3) / max(1.0, 0.85 * fc_mpa * b_eff_mm)
    a_mm = min(a_mm, t_top_mm)
    # فاصله مرکز بلوک فشاری بتن تا روی بال فوقانی تیر فولادی
    y_c_above_steel = hr_mm + t_top_mm - 0.5 * a_mm

    # ۱) محور خنثی پلاستیک در دال بتنی (Cc >= Py)
    if c_eff >= py_kN - 1e-6:
        mn_kNm = py_kN * (0.5 * d_mm + y_c_above_steel) * 1e-3
        return mn_kNm, "SLAB", a_mm

    # نیروی فشاری موردنیاز در بخش فولادی: Cs = (Py - Cc) / 2
    cs_kN = 0.5 * (py_kN - c_eff)

    # ۲) محور خنثی پلاستیک در بال فوقانی تیر فولادی
    if cs_kN <= pyf_kN + 1e-6:
        yp = (cs_kN * 1e3) / max(1.0, bf_mm * fy_mpa)  # عمق زیر روی بال فوقانی
        yp = min(tf_mm, max(0.0, yp))
        c_fl_kN = bf_mm * yp * fy_mpa * 1e-3
        t_fl_rem_kN = bf_mm * (tf_mm - yp) * fy_mpa * 1e-3
        t_web_kN = a_w * fy_mpa * 1e-3
        t_bot_kN = pyf_kN

        # لنگر حول محور خنثی پلاستیک (در عمق yp زیر روی بال بالا)
        m_conc = c_eff * (y_c_above_steel + yp)
        m_cfl = c_fl_kN * (0.5 * yp)
        m_tfl = t_fl_rem_kN * (0.5 * (tf_mm - yp))
        m_web = t_web_kN * ((tf_mm - yp) + 0.5 * h_w)
        m_bot = t_bot_kN * ((d_mm - 0.5 * tf_mm) - yp)
        return (m_conc + m_cfl + m_tfl + m_web + m_bot) * 1e-3, "TOP_FLANGE", a_mm

    # ۳) محور خنثی پلاستیک در جان تیر فولادی
    c_web_kN = cs_kN - pyf_kN
    yw_c = (c_web_kN * 1e3) / max(1.0, tw_mm * fy_mpa)
    yw_c = min(h_w, max(0.0, yw_c))
    yp = tf_mm + yw_c
    yw_t = h_w - yw_c

    t_web_kN = tw_mm * yw_t * fy_mpa * 1e-3
    t_bot_kN = pyf_kN

    m_conc = c_eff * (y_c_above_steel + yp)
    m_cfl = pyf_kN * (yp - 0.5 * tf_mm)
    m_cweb = c_web_kN * (0.5 * yw_c)
    m_tweb = t_web_kN * (0.5 * yw_t)
    m_bot = t_bot_kN * ((d_mm - 0.5 * tf_mm) - yp)
    return (m_conc + m_cfl + m_cweb + m_tweb + m_bot) * 1e-3, "WEB", a_mm


def calc_transformed_section_props(
    d_mm: float,
    bf_mm: float,
    tf_mm: float,
    tw_mm: float,
    as_mm2: float,
    is_mm4: float,
    b_eff_mm: float,
    t_top_mm: float,
    hr_mm: float,
    n_modular: float,
    include_rib_conc: bool = False,
    wr_mm: float = 120.0,
    pitch_mm: float = 305.0,
) -> Dict[str, float]:
    """محاسبه خواص مقطع تبدیل‌یافته الاستیک (y_bar_tr، I_tr، S_tr_bot، S_tr_top)."""
    # بتن بالای عرشه (یا کل دال توپر)
    ac_top = b_eff_mm * t_top_mm
    yc_top = d_mm + hr_mm + 0.5 * t_top_mm
    ic_top = (b_eff_mm * (t_top_mm ** 3)) / 12.0

    ac_rib = 0.0
    yc_rib = d_mm + 0.5 * hr_mm
    ic_rib = 0.0
    if include_rib_conc and hr_mm > 1.0:
        b_rib_eq = b_eff_mm * min(1.0, wr_mm / max(1.0, pitch_mm))
        ac_rib = b_rib_eq * hr_mm
        ic_rib = (b_rib_eq * (hr_mm ** 3)) / 12.0

    a_c_tr = (ac_top + ac_rib) / max(1.0, n_modular)
    y_s = 0.5 * d_mm
    a_tot = as_mm2 + a_c_tr
    y_bar = (as_mm2 * y_s + (ac_top / n_modular) * yc_top + (ac_rib / n_modular) * yc_rib) / max(1.0, a_tot)

    i_tr = (
        is_mm4 + as_mm2 * ((y_bar - y_s) ** 2)
        + (ic_top / n_modular) + (ac_top / n_modular) * ((yc_top - y_bar) ** 2)
        + (ic_rib / n_modular) + (ac_rib / n_modular) * ((yc_rib - y_bar) ** 2)
    )
    h_tot = d_mm + hr_mm + t_top_mm
    s_bot = i_tr / max(1.0, y_bar)
    s_top = i_tr / max(1.0, h_tot - y_bar)
    s_steel_bot = is_mm4 / max(1.0, 0.5 * d_mm)
    return {
        "y_bar_tr_mm": y_bar,
        "I_tr_mm4": i_tr,
        "S_tr_bot_mm3": s_bot,
        "S_tr_top_mm3": s_top,
        "S_s_bot_mm3": s_steel_bot,
        "A_c_mm2": ac_top + ac_rib,
    }


# ==============================================================================
# ۲) تشخیص خودکار فاصله تیرهای مجاور و جهت عرشه روی پلان
# ==============================================================================
def _pt_in_poly_xy(px: float, py: float, poly: Sequence[Tuple[float, float]]) -> bool:
    n = len(poly)
    if n < 3:
        return False
    inside = False
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if ((yi > py) != (yj > py)) and (px < (xj - xi) * (py - yi) / ((yj - yi) or 1e-12) + xi):
            inside = not inside
        j = i
    return inside


def _precomp_story_beams(story_beams: Sequence[BeamData]) -> List[Tuple[str, float, float, float, float, float, float, float, float]]:
    out = []
    for ob in story_beams:
        if ob.section is None or not ob.section.is_valid_geometry:
            continue
        sn = (ob.section_name or "").upper().strip()
        if sn in ("B0", "NONE", "NULL", "DUMMY", "WALL") or sn.startswith("D800"):
            continue
        ox1, oy1 = ob.coord_i[0], ob.coord_i[1]
        ox2, oy2 = ob.coord_j[0], ob.coord_j[1]
        oL = math.hypot(ox2 - ox1, oy2 - oy1)
        if oL < 0.4:
            continue
        out.append((ob.name, ox1, oy1, ox2, oy2, (ox2 - ox1) / oL, (oy2 - oy1) / oL, 0.5 * (ox1 + ox2), 0.5 * (oy1 + oy2)))
    return out


def _compute_beam_tributary_and_deck_dir(
    bm: BeamData,
    story_beams: Sequence[BeamData],
    cparams: CompositeFloorParams,
    story_slabs: Sequence[Any] = (),
    precomp_beams: Optional[Sequence[Tuple[str, float, float, float, float, float, float, float, float]]] = None,
) -> Tuple[float, float, str]:
    """
    یافتن فاصله تا نزدیک‌ترین تیر موازی در سمت چپ و راست (s_left, s_right برحسب متر)
    و تشخیص جهت عرشه فولادی نسبت به محور تیر (PERPENDICULAR یا PARALLEL).
    """
    x1, y1 = bm.coord_i[0], bm.coord_i[1]
    x2, y2 = bm.coord_j[0], bm.coord_j[1]
    L = math.hypot(x2 - x1, y2 - y1)
    if L < 0.2:
        return 2.0, 2.0, ("SOLID_SLAB" if cparams.slab_system == "SOLID_SLAB" else "PERPENDICULAR")

    ux, uy = (x2 - x1) / L, (y2 - y1) / L
    nx, ny = -uy, ux
    xm, ym = 0.5 * (x1 + x2), 0.5 * (y1 + y2)
    b_name = bm.name
    l_lo, l_hi = 0.15 * L, 0.85 * L
    items = precomp_beams if precomp_beams is not None else _precomp_story_beams(story_beams)

    s_left = 1e6
    s_right = 1e6
    for oname, ox1, oy1, ox2, oy2, oux, ouy, oxm, oym in items:
        if oname == b_name:
            continue
        if abs(ux * oux + uy * ouy) < 0.978:
            continue
        d_perp = (oxm - xm) * nx + (oym - ym) * ny
        ad = abs(d_perp)
        if ad < 0.35 or ad > 12.0:
            continue
        if (d_perp > 0.0 and ad >= s_left) or (d_perp < 0.0 and ad >= s_right):
            continue
        t1 = (ox1 - x1) * ux + (oy1 - y1) * uy
        t2 = (ox2 - x1) * ux + (oy2 - y1) * uy
        if (t1 if t1 > t2 else t2) < l_lo or (t1 if t1 < t2 else t2) > l_hi:
            continue
        if d_perp > 0.0:
            s_left = ad
        else:
            s_right = ad

    s_l_out = s_left if s_left < 100.0 else 0.50
    s_r_out = s_right if s_right < 100.0 else 0.50
    if s_left > 100.0 and s_right > 100.0:
        s_l_out = s_r_out = min(2.4, 0.35 * L)
    # کنترل وجود دال واقعی و نبود بازشو در دو سمت تیر با کمک snap.slabs (در صورت وجود)
    if story_slabs:
        solid_polys = [sl.points_xy_m for sl in story_slabs if not getattr(sl, 'is_opening', False) and len(getattr(sl, 'points_xy_m', ())) >= 3]
        open_polys  = [sl.points_xy_m for sl in story_slabs if getattr(sl, 'is_opening', False) and len(getattr(sl, 'points_xy_m', ())) >= 3]
        if solid_polys:
            plx, ply = xm + 0.45 * nx, ym + 0.45 * ny
            prx, pry = xm - 0.45 * nx, ym - 0.45 * ny
            if (not any(_pt_in_poly_xy(plx, ply, p) for p in solid_polys)) or any(_pt_in_poly_xy(plx, ply, p) for p in open_polys):
                s_l_out = 0.25
            if (not any(_pt_in_poly_xy(prx, pry, p) for p in solid_polys)) or any(_pt_in_poly_xy(prx, pry, p) for p in open_polys):
                s_r_out = 0.25

    if cparams.slab_system == "SOLID_SLAB":
        return round(s_l_out, 3), round(s_r_out, 3), "SOLID_SLAB"

    ori = str(cparams.deck_orientation or "AUTO").upper()
    if ori in ("PERPENDICULAR", "PARALLEL"):
        return round(s_l_out, 3), round(s_r_out, 3), ori

    # تشخیص خودکار: تیرهایی که فاصله موازی آن‌ها کوچک‌تر از طولشان است (تیرچه‌های فرعی مثل J70/IPE)
    # عمود بر عرشه عمل می‌کنند (عرشه بین آن‌ها می‌نشیند => PERPENDICULAR)؛
    # تیرهای اصلی که تیرهای فرعی به آن‌ها تکیه می‌کنند، معمولاً عرشه موازی آن‌ها است (PARALLEL).
    s_avg = 0.5 * (s_l_out + s_r_out)
    auto_ori = "PERPENDICULAR" if (s_avg <= 0.65 * L or bm.pin_status == "Pinned-Pinned") else "PARALLEL"
    return round(s_l_out, 3), round(s_r_out, 3), auto_ori


# ==============================================================================
# ۳) طراحی و کنترل کامل یک تیر مختلط سقف (بندهای ۱۰-۲-۸-۱۰-۳، ۴ و ۸)
# ==============================================================================
def design_composite_beam(
    beam: BeamData,
    story_beams: Sequence[BeamData],
    snap: StructuralModelSnapshot,
    design_params: DesignParameters,
    cparams: CompositeFloorParams,
    protected_zone_override_mm: Optional[float] = None,
    precomp_beams: Optional[Sequence[Any]] = None,
    story_slabs: Optional[Sequence[Any]] = None,
) -> Optional[CompositeBeamDesignResult]:
    try:
        sec, mat = get_beam_sec_and_mat(beam, design_params)
    except Exception:
        return None
    if sec is None or not sec.is_valid_geometry or sec.tf <= 1e-4 or sec.tw <= 1e-4:
        return None
    L_m = max(0.5, float(beam.length_real or beam.length_geom or 0.0))
    if L_m < 0.8:
        return None

    d_mm = sec.d * 1000.0
    bf_mm = sec.bf * 1000.0
    tf_mm = sec.tf * 1000.0
    tw_mm = sec.tw * 1000.0
    h_w_mm = max(10.0, d_mm - 2.0 * tf_mm)
    fy_mpa = mat.fy / 1000.0
    as_mm2 = (sec.area * 1e6) if sec.area > 0 else (2.0 * bf_mm * tf_mm + h_w_mm * tw_mm)
    is_mm4 = (sec.i33 * 1e12) if sec.i33 > 0 else (
        (tw_mm * (h_w_mm ** 3)) / 12.0 + 2.0 * ((bf_mm * (tf_mm ** 3)) / 12.0 + bf_mm * tf_mm * ((0.5 * (d_mm - tf_mm)) ** 2))
    )
    zx_mm3 = (sec.z33 * 1e9) if sec.z33 > 0 else (
        bf_mm * tf_mm * (d_mm - tf_mm) + 0.25 * tw_mm * (h_w_mm ** 2)
    )

    has_deck = (cparams.slab_system == "COMPOSITE_DECK")
    hr_mm = cparams.deck_hr_mm if has_deck else 0.0
    t_top_mm = cparams.slab_top_mm
    t_tot_mm = t_top_mm + hr_mm
    ec_mpa = calc_concrete_ec_mpa(cparams.fc_mpa, cparams.wc_kg_m3)
    n_mod = E_STEEL_MPA / max(1000.0, ec_mpa)

    st_slabs = story_slabs if story_slabs is not None else [sl for sl in (getattr(snap, 'slabs', None) or {}).values() if (sl.story or '').upper() == (beam.story or '').upper()]
    s_l_m, s_r_m, deck_ori = _compute_beam_tributary_and_deck_dir(beam, story_beams, cparams, story_slabs=st_slabs, precomp_beams=precomp_beams)
    trib_w_m = 0.5 * (s_l_m + s_r_m)
    be_l_mm = min(L_m * 1000.0 / 8.0, 0.5 * s_l_m * 1000.0)
    be_r_mm = min(L_m * 1000.0 / 8.0, 0.5 * s_r_m * 1000.0)
    b_eff_mm = max(bf_mm, be_l_mm + be_r_mm)

    checks: List[CheckItem] = []
    warnings: List[str] = []

    # ۱) کنترل محدودیت‌های مصالح و عرشه فولادی (بند ۱۰-۲-۸-۱۰-۱-۲ و ۱۰-۲-۸-۱۰-۳-۳-پ)
    fc_max = 40.0 if cparams.is_lightweight else 70.0
    checks.append(CheckItem("محدوده مقاومت فشاری بتن (20 ≤ f'c ≤ max)", "10-2-8-10-1-2", cparams.fc_mpa, fc_max, "MPa", passed=(20.0 <= cparams.fc_mpa <= fc_max)))
    checks.append(CheckItem("حداکثر تنش تسلیم فولاد (Fy ≤ 460 MPa)", "10-2-8-10-1-2", fy_mpa, 460.0, "MPa"))
    if has_deck:
        checks.append(CheckItem("حداکثر ارتفاع کنگره عرشه (hr ≤ 75mm)", "10-2-8-10-3-3-پ", hr_mm, 75.0, "mm"))
        checks.append(CheckItem("حداقل ضخامت بتن روی عرشه (t_top ≥ 55mm)", "10-2-8-10-3-3-پ", 55.0, t_top_mm, "mm", passed=(t_top_mm >= 55.0 - 1e-6)))
        wr_min = 50.0 + (4.0 * cparams.stud_diam_mm * max(0, cparams.studs_per_rib - 1) if (deck_ori == "PARALLEL" and hr_mm >= 40.0) else 0.0)
        checks.append(CheckItem("حداقل پهنای متوسط کنگره عرشه (wr ≥ min)", "10-2-8-10-3-3-پ", wr_min, cparams.deck_wr_mm, "mm", passed=(cparams.deck_wr_mm >= wr_min - 1e-6)))
    else:
        checks.append(CheckItem("حداقل ضخامت دال بتنی توپر (≥ 80mm)", "10-2-8-10-3-1-ب", 80.0, t_top_mm, "mm", passed=(t_top_mm >= 80.0 - 1e-6)))

    # ۲) برآورد بارهای حین اجرا و بهره‌برداری (از ETABS اگر استخراج شده، وگرنه از بار سطحی × عرض بارگیر!)
    w_steel = (as_mm2 * 1e-6) * 78.5  # kN/m
    t_conc_avg_m = ((t_top_mm + 0.5 * hr_mm) if has_deck else t_top_mm) / 1000.0
    gamma_c_kn_m3 = (cparams.wc_kg_m3 * 9.81) / 1000.0
    w_wet_conc = gamma_c_kn_m3 * t_conc_avg_m * trib_w_m
    w_deck = (0.12 if has_deck else 0.0) * trib_w_m
    w_const_live = cparams.construction_live_kn_m2 * trib_w_m
    q_d_const = w_steel + w_wet_conc + w_deck
    q_u_const = max(1.4 * q_d_const, 1.2 * q_d_const + 1.6 * w_const_live)

    # بارهای بهره‌برداری (ETABS یا سطحی)
    lm = snap.load_mapping
    q_d_etabs = sum(abs(beam.gravity_q_by_case.get(c, 0.0)) for c in lm.dead_cases)
    q_l_etabs = sum(abs(beam.gravity_q_by_case.get(c, 0.0)) for c in (lm.live_full_cases + lm.live_reduced_cases))
    q_s_etabs = sum(abs(beam.gravity_q_by_case.get(c, 0.0)) for c in lm.snow_cases)
    if (q_d_etabs + q_l_etabs) > 0.5:
        q_dead_tot = max(q_d_const, q_d_etabs)
        q_live_tot = q_l_etabs
        q_snow_tot = q_s_etabs
    else:
        q_dead_tot = q_d_const + cparams.super_dead_kn_m2 * trib_w_m
        q_live_tot = cparams.live_kn_m2 * trib_w_m
        q_snow_tot = 0.0

    q_u_final = max(1.4 * q_dead_tot, 1.2 * q_dead_tot + 1.6 * q_live_tot + 0.5 * q_snow_tot)
    is_pinned = (beam.pin_status == "Pinned-Pinned")
    # ضریب لنگر مثبت وسط دهانه (wL²/8 برای ساده؛ wL²/11 برای تیر گیردار تحت بار ثقلی)
    m_coef = 8.0 if is_pinned else 11.0
    mu_const_kNm = q_u_const * (L_m ** 2) / 8.0
    mu_pos_kNm = q_u_final * (L_m ** 2) / m_coef
    vu_kN = max(beam.vu_lrfd_i, beam.vu_lrfd_j, 0.5 * q_u_final * L_m)

    # ۳) کنترل مرحله حین اجرا (بند ۱۰-۲-۸-۱۰-۳-۲-۳)
    phi_b = 0.90
    mp_bare_kNm = zx_mm3 * fy_mpa * 1e-6
    phi_mn_bare_kNm = phi_b * mp_bare_kNm
    dcr_const = 0.0 if cparams.is_shored else (mu_const_kNm / max(1e-6, phi_mn_bare_kNm))
    checks.append(CheckItem(
        "مقاومت خمشی حین اجرا (قبل از گیرش بتن)" if not cparams.is_shored else "مرحله اجرا (با پایه موقت — Shored)",
        "10-2-8-10-3-2-3",
        0.0 if cparams.is_shored else mu_const_kNm,
        phi_mn_bare_kNm,
        "kN·m",
        f"q_u0={q_u_const:.1f} kN/m",
        passed=(cparams.is_shored or mu_const_kNm <= phi_mn_bare_kNm + 1e-6),
    ))

    # ۴) طراحی برشگیرها (گل‌میخ یا ناودانی — بند ۱۰-۲-۸-۱۰-۸)
    qn_single, rg, rp, conn_lbl, conn_chks = calc_single_connector_qn(cparams, ec_mpa, deck_ori)
    checks.extend(conn_chks)
    if str(cparams.connector_type).upper() == "STUD" and cparams.stud_diam_mm > 2.5 * tf_mm + 1e-6:
        warnings.append(f"قطر گل‌میخ ({cparams.stud_diam_mm:.0f}mm) از 2.5×tf ({2.5*tf_mm:.1f}mm) بیشتر است؛ گل‌میخ باید دقیقاً در امتداد جان تیر جوش شود (بند ۱۰-۲-۸-۱۰-۸-الف).")

    # مساحت بتن مؤثر Ac (عمود بر عرشه: فقط بالای کنگره؛ موازی: شامل داخل کنگره)
    tr_props = calc_transformed_section_props(
        d_mm, bf_mm, tf_mm, tw_mm, as_mm2, is_mm4, b_eff_mm, t_top_mm, hr_mm, n_mod,
        include_rib_conc=(has_deck and deck_ori == "PARALLEL"),
        wr_mm=cparams.deck_wr_mm, pitch_mm=cparams.deck_pitch_mm,
    )
    ac_eff_mm2 = tr_props["A_c_mm2"]
    vh_conc = 0.85 * cparams.fc_mpa * ac_eff_mm2 * 1e-3
    vh_steel = fy_mpa * as_mm2 * 1e-3
    vh_full = min(vh_conc, vh_steel)

    # ناحیه حفاظت‌شده در دو انتهای تیر (بند ۱۰-۳-۲-۱۷-پ و ۱۰-۳-۷-۱-پ)
    if protected_zone_override_mm is not None and protected_zone_override_mm > 0:
        pz_end_mm = float(protected_zone_override_mm)
    else:
        pz_end_mm = max(350.0, d_mm) if not is_pinned else 200.0
    l_eff_half_mm = max(250.0, 0.5 * L_m * 1000.0 - pz_end_mm)

    # حدود فاصله مجاز برشگیرها (بند ۱۰-۲-۸-۱۰-۸-ث)
    if str(cparams.connector_type).upper() == "CHANNEL":
        ch_spec = CHANNEL_CONNECTOR_CATALOG.get(str(cparams.channel_profile).upper(), CHANNEL_CONNECTOR_CATALOG["UNP100"])
        s_min_mm = 4.0 * ch_spec["bf"]
    else:
        s_min_mm = 6.0 * cparams.stud_diam_mm
    s_max_mm = min(8.0 * t_tot_mm, 900.0)
    if has_deck and deck_ori == "PERPENDICULAR":
        s_max_mm = min(s_max_mm, 800.0)
    if has_deck:
        s_max_mm = min(s_max_mm, 450.0)  # مهار عرشه <= 450mm (یا ترکیب با جوش نقطه‌ای)

    target_eta = max(0.25, min(1.0, float(cparams.target_composite_ratio or 1.0)))
    n_half_target = max(1, int(math.ceil((target_eta * vh_full) / max(1e-6, qn_single))))
    # حداقل تعداد برای رعایت حداکثر فاصله s_max
    n_per_loc = max(1, int(cparams.studs_per_rib)) if (str(cparams.connector_type).upper() == "STUD") else 1
    n_locs_min = max(1, int(math.ceil(l_eff_half_mm / max(100.0, s_max_mm))))
    n_locs_max = max(1, int(math.floor(l_eff_half_mm / max(50.0, s_min_mm))))
    n_locs_req = max(n_locs_min, int(math.ceil(n_half_target / float(n_per_loc))))
    n_locs_act = min(n_locs_max, n_locs_req)
    n_half_act = n_locs_act * n_per_loc
    n_total_beam = 2 * n_half_act
    spacing_act_mm = round(l_eff_half_mm / max(1, n_locs_act), 1)
    # در عرشه عمود، گام بر مضرب گام کنگره (305 یا 610) هم‌تراز نمایش داده می‌شود
    if has_deck and deck_ori == "PERPENDICULAR" and cparams.deck_pitch_mm >= 150.0:
        p_dk = cparams.deck_pitch_mm
        mult = max(1, int(round(spacing_act_mm / p_dk)))
        if mult * p_dk <= s_max_mm + 5.0 and mult * p_dk >= s_min_mm:
            spacing_act_mm = round(mult * p_dk, 1)

    sum_qn_kN = n_half_act * qn_single
    eta_act = min(1.0, sum_qn_kN / max(1e-6, vh_full))
    if eta_act >= 1.0 - 1e-4:
        comp_action = "FULL"
    elif eta_act >= 0.25 - 1e-4:
        comp_action = "PARTIAL"
    else:
        comp_action = "NON_COMPOSITE"
        warnings.append(f"نسبت اختلاط ({eta_act:.2f}) از حداقل 0.25 کمتر شد؛ تیر به‌صورت غیرمختلط (فولادی تنها) کنترل می‌شود.")

    # ۵) محاسبه مقاومت خمشی مثبت φb·Mn+ (جان فشرده پلاستیک vs جان لاغر الاستیک!)
    web_lim = 3.76 * math.sqrt(E_STEEL_MPA / max(100.0, fy_mpa))
    is_compact_web = (h_w_mm / tw_mm) <= web_lim + 1e-6
    web_cls = "COMPACT_PLASTIC" if is_compact_web else "SLENDER_ELASTIC"

    if comp_action == "NON_COMPOSITE":
        mn_pos_kNm = mp_bare_kNm
        pna_loc = "BARE_STEEL"
        a_block_mm = 0.0
    elif is_compact_web:
        mn_pos_kNm, pna_loc, a_block_mm = calc_plastic_composite_mn_pos(
            d_mm, bf_mm, tf_mm, tw_mm, fy_mpa, cparams.fc_mpa, b_eff_mm, t_top_mm, hr_mm, min(vh_full, sum_qn_kN),
        )
    else:
        # بند ۱۰-۲-۸-۱۰-۳-۳-الف-۲: روی هم‌گذاری تنش‌های الاستیک در مقطع تبدیل‌یافته
        s_tr_bot = tr_props["S_tr_bot_mm3"]
        s_tr_top = tr_props["S_tr_top_mm3"]
        s_s_bot = tr_props["S_s_bot_mm3"]
        if eta_act < 1.0:
            s_eff_bot = s_s_bot + math.sqrt(eta_act) * (s_tr_bot - s_s_bot)
            s_eff_top = s_tr_top * (s_eff_bot / max(1.0, s_tr_bot))
        else:
            s_eff_bot, s_eff_top = s_tr_bot, s_tr_top

        if cparams.is_shored:
            mn1 = fy_mpa * s_eff_bot * 1e-6
            mn2 = 0.7 * cparams.fc_mpa * n_mod * s_eff_top * 1e-6
        else:
            mr0 = mu_const_kNm / phi_b
            f_rem_steel = max(0.0, fy_mpa - (mr0 * 1e6) / max(1.0, s_s_bot))
            mn1 = mr0 + f_rem_steel * s_eff_bot * 1e-6
            mn2 = mr0 + 0.7 * cparams.fc_mpa * n_mod * s_eff_top * 1e-6
        mn_pos_kNm = min(mn1, mn2)
        pna_loc = "ELASTIC_TR"
        a_block_mm = 0.0

    phi_mn_pos_kNm = phi_b * mn_pos_kNm
    dcr_flex = mu_pos_kNm / max(1e-6, phi_mn_pos_kNm)
    checks.append(CheckItem(
        f"مقاومت خمشی مثبت مقطع مختلط ({comp_action} / {web_cls})",
        "10-2-8-10-3-3-الف",
        mu_pos_kNm, phi_mn_pos_kNm, "kN·m",
        f"η={eta_act*100:.0f}%, be={b_eff_mm:.0f}mm, PNA={pna_loc}",
    ))

    # ۶) کنترل برش جان (بند ۱۰-۲-۸-۱۰-۴-الف: مقطع فولادی تنها)
    vn_kN, cv1, _ = compute_beam_web_shear_capacity(sec, mat)
    phi_vn_kN = (1.0 if cv1 >= 0.999 else 0.9) * vn_kN
    dcr_shear = vu_kN / max(1e-6, phi_vn_kN)
    checks.append(CheckItem("مقاومت برشی جان تیر مختلط (فولادی تنها)", "10-2-8-10-4-الف", vu_kN, phi_vn_kN, "kN", f"Cv1={cv1:.2f}"))

    # ۷) کنترل خیز سرویس (بند ۱۰-۲-۸-۱۰-۳-۴ — روابط ۲۳ و ۲۴)
    i_tr = tr_props["I_tr_mm4"]
    if comp_action == "FULL":
        i_pos_use = i_tr
    elif comp_action == "PARTIAL":
        i_pos_use = 0.70 * (is_mm4 + math.sqrt(eta_act) * (i_tr - is_mm4))
    else:
        i_pos_use = is_mm4
    alpha_i, beta_i = (1.0, 0.0) if is_pinned else (0.6, 0.4)
    i_eq_mm4 = 0.75 * (alpha_i * i_pos_use + beta_i * is_mm4)
    i_eq_mm4 = max(0.5 * is_mm4, i_eq_mm4)

    l_mm = L_m * 1000.0
    # q برحسب N/mm = kN/m! پس 5 * q * L^4 / (384 * E_mpa * I_mm4) مستقیماً برحسب mm است!
    defl_coef = (5.0 / 384.0) if is_pinned else (2.0 / 384.0)
    defl_live_mm = defl_coef * q_live_tot * (l_mm ** 4) / (E_STEEL_MPA * i_eq_mm4)
    defl_wet_mm = 0.0 if cparams.is_shored else (defl_coef * q_d_const * (l_mm ** 4) / (E_STEEL_MPA * is_mm4))
    q_post = max(0.0, q_dead_tot - q_d_const) + q_live_tot + q_snow_tot
    defl_tot_mm = defl_wet_mm + defl_coef * q_post * (l_mm ** 4) / (E_STEEL_MPA * i_eq_mm4)
    lim_l_mm = l_mm / 360.0
    lim_tot_mm = l_mm / 240.0
    dcr_defl = max(defl_live_mm / max(1e-6, lim_l_mm), defl_tot_mm / max(1e-6, lim_tot_mm))
    checks.append(CheckItem("خیز بار زنده سرویس (ΔL ≤ L/360)", "10-2-8-10-3-4", defl_live_mm, lim_l_mm, "mm", f"Ieq={i_eq_mm4/1e4:.0f} cm⁴"))
    checks.append(CheckItem("خیز کل سرویس (Δtot ≤ L/240)", "10-2-8-10-3-4", defl_tot_mm, lim_tot_mm, "mm", f"Δwet={defl_wet_mm:.1f}mm"))

    dcr_pairs = [
        (dcr_const, "حین اجرا (بتن تر)"),
        (dcr_flex,  "خمش مختلط+"),
        (dcr_shear, "برش جان"),
        (dcr_defl,  "خیز سرویس"),
    ]
    max_dcr, gov_chk = max(dcr_pairs, key=lambda x: x[0])
    failed_geom = [c.name for c in checks if not c.is_ok]
    if failed_geom and max_dcr <= 1.0:
        gov_chk = failed_geom[0]
    is_ok = all(c.is_ok for c in checks) and (max_dcr <= 1.0 + 1e-6)

    return CompositeBeamDesignResult(
        beam_name=beam.name,
        beam_label=beam.label,
        story=beam.story,
        beam_section=beam.section_name,
        pin_status=beam.pin_status,
        length_m=round(L_m, 3),
        s_left_m=s_l_m,
        s_right_m=s_r_m,
        b_eff_mm=round(b_eff_mm, 1),
        deck_orientation=deck_ori,
        web_class=web_cls,
        composite_action=comp_action,
        composite_ratio=round(eta_act, 3),
        pna_location=pna_loc,
        mu_const_kNm=round(mu_const_kNm, 2),
        phi_mn_bare_kNm=round(phi_mn_bare_kNm, 2),
        dcr_const=round(dcr_const, 3),
        mu_pos_kNm=round(mu_pos_kNm, 2),
        phi_mn_pos_kNm=round(phi_mn_pos_kNm, 2),
        dcr_flexure=round(dcr_flex, 3),
        vu_kN=round(vu_kN, 2),
        phi_vn_kN=round(phi_vn_kN, 2),
        dcr_shear=round(dcr_shear, 3),
        deflection_live_mm=round(defl_live_mm, 2),
        deflection_live_lim_mm=round(lim_l_mm, 2),
        deflection_tot_mm=round(defl_tot_mm, 2),
        deflection_tot_lim_mm=round(lim_tot_mm, 2),
        dcr_deflection=round(dcr_defl, 3),
        connector_type=str(cparams.connector_type).upper(),
        connector_label=conn_lbl,
        qn_single_kN=round(qn_single, 2),
        rg=round(rg, 2),
        rp=round(rp, 2),
        vh_full_kN=round(vh_full, 2),
        n_half_req=n_half_act,
        n_total_beam=n_total_beam,
        spacing_mm=spacing_act_mm,
        studs_per_rib=n_per_loc,
        protected_zone_end_mm=round(pz_end_mm, 1),
        i_eq_cm4=round(i_eq_mm4 / 1e4, 1),
        y_bar_tr_mm=round(tr_props["y_bar_tr_mm"], 1),
        a_conc_block_mm=round(a_block_mm, 1),
        checks=checks,
        warnings=warnings,
        governing_check=gov_chk,
        d_mm=round(d_mm, 1),
        bf_mm=round(bf_mm, 1),
        tf_mm=round(tf_mm, 1),
        tw_mm=round(tw_mm, 1),
        max_dcr=round(max_dcr, 3),
        is_ok=is_ok,
    )


# ==============================================================================
# ۴) کنترل ستون‌های مختلط پرشده با بتن CFT (بندهای ۱۰-۲-۸-۱۰-۱-۳، ۲-۲، ۶ و ۱۰)
# ==============================================================================
def _detect_cft_fc_from_name(sec_name: str, default_fc: float) -> float:
    m = re.search(r"[-_\s]C(\d{2})\b", str(sec_name or "").upper())
    if m:
        val = float(m.group(1))
        if 20.0 <= val <= 80.0:
            return val
    return float(default_fc)


def check_cft_column(
    col: ColumnData,
    design_params: DesignParameters,
    cparams: CompositeFloorParams,
) -> Optional[CftColumnCheckResult]:
    sec = col.section
    if sec is None or not sec.is_valid_geometry:
        return None
    up = str(col.section_name or "").upper()
    is_cft_name = ("CFT" in up) or ("CFST" in up) or ("FILLED" in up)
    if not is_cft_name:
        return None

    is_circ = (str(sec.shape_family).upper() == "PIPE") or ("PIPE" in up) or ("CHS" in up)
    shape_kind = "CIRCULAR" if is_circ else "BOX"
    h_mm = max(sec.d, sec.bf) * 1000.0
    b_mm = min(sec.d, sec.bf) * 1000.0 if not is_circ else h_mm
    t_mm = max(4.0, min(sec.tf, sec.tw) * 1000.0 if min(sec.tf, sec.tw) > 1e-4 else max(sec.tf, sec.tw) * 1000.0)
    if h_mm < 100.0 or b_mm < 100.0:
        return None

    fy_mpa = (col.material.fy / 1000.0) if (col.material and col.material.fy > 0) else design_params.beam_fy_mpa
    fc_mpa = _detect_cft_fc_from_name(col.section_name, cparams.cft_fc_mpa)
    ec_mpa = calc_concrete_ec_mpa(fc_mpa, cparams.wc_kg_m3)
    L_col_m = max(1.5, float(col.length_real or col.length_geom or 3.6))

    checks: List[CheckItem] = []
    warnings: List[str] = []

    if is_circ:
        d_in = max(10.0, h_mm - 2.0 * t_mm)
        ag = 0.25 * math.pi * (h_mm ** 2)
        ac = 0.25 * math.pi * (d_in ** 2)
        a_s = max(1.0, ag - ac)
        i_g = math.pi * (h_mm ** 4) / 64.0
        i_c = math.pi * (d_in ** 4) / 64.0
        i_s = max(1.0, i_g - i_c)
        lam = h_mm / t_mm
        lp_a, lr_a, lmax_a = 0.15 * E_STEEL_MPA / fy_mpa, 0.19 * E_STEEL_MPA / fy_mpa, 0.31 * E_STEEL_MPA / fy_mpa
        lp_f, lr_f, lmax_f = 0.09 * E_STEEL_MPA / fy_mpa, 0.31 * E_STEEL_MPA / fy_mpa, 0.31 * E_STEEL_MPA / fy_mpa
        c2 = 0.95
        pb_mm = math.pi * d_in
        fin_mpa = min(1.4, 5300.0 * t_mm / (h_mm ** 2))
    else:
        hc_mm = max(10.0, h_mm - 2.0 * t_mm)
        bc_mm = max(10.0, b_mm - 2.0 * t_mm)
        ag = h_mm * b_mm
        ac = hc_mm * bc_mm
        a_s = max(1.0, ag - ac)
        i_g = (b_mm * (h_mm ** 3)) / 12.0
        i_c = (bc_mm * (hc_mm ** 3)) / 12.0
        i_s = max(1.0, i_g - i_c)
        lam = max(hc_mm, bc_mm) / t_mm
        sq = math.sqrt(E_STEEL_MPA / max(100.0, fy_mpa))
        lp_a, lr_a, lmax_a = 2.26 * sq, 3.0 * sq, 5.0 * sq
        lp_f, lr_f, lmax_f = 2.26 * sq, 3.0 * sq, 5.0 * sq
        c2 = 0.85
        pb_mm = 2.0 * (hc_mm + bc_mm)
        fin_mpa = min(0.7, 2100.0 * t_mm / (h_mm ** 2))

    as_pct = 100.0 * a_s / max(1.0, ag)
    checks.append(CheckItem("حداقل نسبت فولاد CFT (As/Ag ≥ 1%)", "10-2-8-10-2-2", 1.0, as_pct, "%", passed=(as_pct >= 1.0)))

    def _cls(v: float, lp: float, lr: float, lm: float) -> str:
        if v <= lp:
            return "COMPACT"
        if v <= lr:
            return "NONCOMPACT"
        if v <= lm:
            return "SLENDER"
        return "EXCEEDS_MAX"

    ax_cls = _cls(lam, lp_a, lr_a, lmax_a)
    fl_cls = _cls(lam, lp_f, lr_f, lmax_f)
    checks.append(CheckItem(f"نسبت پهنا به ضخامت CFT ({ax_cls})", "جدول 10-2-8-10-1", lam, lmax_a, "-", f"λp={lp_a:.1f}, λr={lr_a:.1f}"))

    # ظرفیت محوری فشاری و کششی (روابط ۱۰-۲-۸-۹ تا ۱۷)
    pp = (fy_mpa * a_s + c2 * fc_mpa * ac) * 1e-3
    py_cft = (fy_mpa * a_s + 0.7 * fc_mpa * ac) * 1e-3
    if ax_cls == "COMPACT":
        pno = pp
    elif ax_cls == "NONCOMPACT":
        pno = pp - ((lam - lp_a) / max(1e-6, lr_a - lp_a)) ** 2 * (pp - py_cft)
    else:
        fcr = (0.72 * fy_mpa / ((lam * fy_mpa / E_STEEL_MPA) ** 0.2)) if is_circ else (9.0 * E_STEEL_MPA / (lam ** 2))
        pno = (min(fy_mpa, fcr) * a_s + 0.7 * fc_mpa * ac) * 1e-3

    c3 = min(0.9, 0.45 + 3.0 * (a_s / max(1.0, ac + a_s)))
    ei_eff_Nmm2 = E_STEEL_MPA * i_s + c3 * ec_mpa * i_c
    ei_eff_kNm2 = ei_eff_Nmm2 * 1e-9
    pe_kN = (math.pi ** 2) * ei_eff_Nmm2 / ((L_col_m * 1000.0) ** 2) * 1e-3
    ratio_p = pno / max(1e-6, pe_kN)
    pn_kN = (pno * (0.658 ** ratio_p)) if ratio_p <= 2.25 else (0.877 * pe_kN)
    phi_pn_kN = 0.75 * pn_kN
    phi_pt_kN = 0.90 * fy_mpa * a_s * 1e-3

    # انتقال بار طولی از طریق چسبندگی در طول مقرر بار (بند ۱۰-۲-۸-۱۰-۶-۳-الف)
    lin_mm = 600.0 + 4.0 * b_mm
    phi_rn_bond_kN = 0.50 * pb_mm * lin_mm * fin_mpa * 1e-3

    # کنترل فشار هیدرواستاتیک بتن‌ریزی داخل مقاطع مستطیلی پرشده با بتن (بند ۱۰-۲-۸-۱۰-۱۰ — روابط ۴۲ و ۴۳)
    pour_h_m = float(cparams.cft_pour_height_m or 0.0)
    if pour_h_m <= 0.2:
        pour_h_m = L_col_m
    p_hydro_mpa = (cparams.cft_gamma_c_kn_m3 * pour_h_m) * 1e-3  # kN/m2 -> MPa
    if is_circ:
        sigma_max = p_hydro_mpa * (h_mm - 2.0 * t_mm) / (2.0 * t_mm)
        delta_max = (p_hydro_mpa * ((h_mm - 2.0 * t_mm) ** 2)) / (4.0 * E_STEEL_MPA * t_mm)
        c_sig = (h_mm - 2.0 * t_mm) / (2.0 * t_mm)
        c_del = ((h_mm - 2.0 * t_mm) ** 2) / (4.0 * E_STEEL_MPA * t_mm)
    else:
        hc_mm = max(10.0, h_mm - 2.0 * t_mm)
        bc_mm = max(10.0, b_mm - 2.0 * t_mm)
        k1 = (2.0 * hc_mm) / (bc_mm + 4.0 * hc_mm)
        k2 = (1.0 / 3.0) * (3.0 * bc_mm + 4.0 * hc_mm) / (bc_mm + 4.0 * hc_mm)
        c_sig = max(k1, k2) * ((hc_mm / t_mm) ** 2)
        c_del = (1.0 / 32.0) * ((5.0 * bc_mm + 4.0 * hc_mm) / (bc_mm + 4.0 * hc_mm)) * ((hc_mm ** 4) / (E_STEEL_MPA * (t_mm ** 3)))
        sigma_max = c_sig * p_hydro_mpa
        delta_max = c_del * p_hydro_mpa

    sigma_allow = 0.5 * fy_mpa
    delta_allow = (pour_h_m * 1000.0) / 2000.0
    dcr_hs = sigma_max / max(1e-6, sigma_allow)
    dcr_hd = delta_max / max(1e-6, delta_allow)

    # حداکثر ارتفاع مجاز بتن‌ریزی یک‌مرحله‌ای:
    # از شرط تنش: H <= (0.5*Fy / c_sig) / (gamma*1e-3)
    # از شرط تغییرشکل: c_del * gamma * 1e-3 * H <= H*1000/2000 => مستقل از H است مگر آنکه p محدود شود!
    h_max_stress = (sigma_allow / max(1e-9, c_sig)) / (cparams.cft_gamma_c_kn_m3 * 1e-3)
    max_safe_pour_m = round(min(15.0, h_max_stress), 2)
    checks.append(CheckItem("تنش جداره تحت فشار هیدرواستاتیک بتن‌ریزی (σ ≤ 0.5Fy)", "10-2-8-10-10", sigma_max, sigma_allow, "MPa", f"H_pour={pour_h_m:.2f}m, p={p_hydro_mpa*1000:.1f} kPa"))
    checks.append(CheckItem("تغییرشکل جداره تحت فشار هیدرواستاتیک (δ ≤ L/2000)", "10-2-8-10-10", delta_max, delta_allow, "mm", f"H_max={max_safe_pour_m:.2f}m"))
    if dcr_hs > 1.0 or dcr_hd > 1.0:
        warnings.append(f"فشار هیدرواستاتیک بتن‌ریزی بحرانی است؛ ارتفاع بتن‌ریزی هر مرحله به حداکثر {max_safe_pour_m:.2f}m محدود شود یا از بست بیرونی استفاده گردد.")

    return CftColumnCheckResult(
        col_name=col.name,
        col_label=col.label,
        story=col.story,
        section_name=col.section_name,
        shape_kind=shape_kind,
        h_mm=round(h_mm, 1),
        b_mm=round(b_mm, 1),
        t_mm=round(t_mm, 1),
        fc_mpa=round(fc_mpa, 1),
        fy_mpa=round(fy_mpa, 1),
        as_ratio_pct=round(as_pct, 2),
        axial_class=ax_cls,
        flexure_class=fl_cls,
        phi_pn_kN=round(phi_pn_kN, 1),
        phi_pt_kN=round(phi_pt_kN, 1),
        ei_eff_kNm2=round(ei_eff_kNm2, 1),
        c3_factor=round(c3, 3),
        fin_mpa=round(fin_mpa, 3),
        lin_mm=round(lin_mm, 1),
        phi_rn_bond_kN=round(phi_rn_bond_kN, 1),
        pour_height_m=round(pour_h_m, 2),
        p_hydro_mpa=round(p_hydro_mpa, 4),
        sigma_max_mpa=round(sigma_max, 2),
        sigma_allow_mpa=round(sigma_allow, 2),
        dcr_hydro_stress=round(dcr_hs, 3),
        delta_max_mm=round(delta_max, 3),
        delta_allow_mm=round(delta_allow, 3),
        dcr_hydro_defl=round(dcr_hd, 3),
        max_safe_pour_height_m=max_safe_pour_m,
        checks=checks,
        warnings=warnings,
        is_ok=all(c.is_ok for c in checks),
    )


def analyze_composite_floor_project(
    snap: StructuralModelSnapshot,
    design_params: DesignParameters,
    cparams: Optional[CompositeFloorParams] = None,
    typ_summary: Optional[Any] = None,
) -> CompositeFloorProjectReport:
    """اجرای جامع تحلیل و طراحی تیرهای مختلط سقف + کنترل‌های CFT روی کل پروژه یا طبقه انتخابی."""
    cp = cparams or CompositeFloorParams()
    sf = str(cp.story_filter or "ALL").strip().upper()

    # استخراج طول دقیق ناحیه حفاظت‌شده تیرهای گیردار از typ_summary (در صورت طراحی قبلی منوی ۳)
    pz_by_beam: Dict[str, float] = {}
    if typ_summary is not None and getattr(typ_summary, "types", None):
        tmap = {g.type_id: g.design_result for g in typ_summary.types}
        for bnm, tid in (getattr(typ_summary, "beam_to_type_id", None) or {}).items():
            dr = tmap.get(tid)
            bm_o = snap.beams.get(bnm)
            if dr is None or bm_o is None or bm_o.section is None:
                continue
            d_m = bm_o.section.d
            ct = str(dr.conn_type).upper()
            if ct == "RBS":
                a_m = float((dr.geometry or {}).get("a_mm", 0.0)) / 1000.0
                b_m = float((dr.geometry or {}).get("b_mm", 0.0)) / 1000.0
                pz_by_beam[bnm] = (a_m + b_m) * 1000.0
            elif ct == "BFP":
                pz_by_beam[bnm] = (float(dr.sh_m or 0.0) + d_m) * 1000.0
            elif ct == "WFP":
                pz_by_beam[bnm] = (float(dr.sh_m or 0.0) + 0.5 * d_m) * 1000.0
            elif ct == "TREE_SPLICE":
                stub_m = float((dr.flange_connection or {}).get("stub_length_mm", 0.0)) / 1000.0
                pz_by_beam[bnm] = max(d_m, stub_m) * 1000.0

    beams_by_st: Dict[str, List[BeamData]] = {}
    for bm in snap.beams.values():
        st = bm.story or "STORY1"
        if sf != "ALL" and st.upper() != sf:
            continue
        sn = (bm.section_name or "").upper().strip()
        if sn in ("B0", "NONE", "NULL", "DUMMY", "WALL") or sn.startswith("D800"):
            continue
        beams_by_st.setdefault(st, []).append(bm)

    beam_results: List[CompositeBeamDesignResult] = []
    layouts: Dict[str, Dict[str, Any]] = {}
    slabs_by_st: Dict[str, List[Any]] = {}
    for _sl in (getattr(snap, "slabs", None) or {}).values():
        slabs_by_st.setdefault((_sl.story or "").upper(), []).append(_sl)
    for st, b_list in sorted(beams_by_st.items()):
        _pc_bms = _precomp_story_beams(b_list)
        _st_sls = slabs_by_st.get(st.upper(), [])
        for bm in b_list:
            res = design_composite_beam(
                bm, b_list, snap, design_params, cp,
                protected_zone_override_mm=pz_by_beam.get(bm.name),
                precomp_beams=_pc_bms,
                story_slabs=_st_sls,
            )
            if res is None:
                continue
            beam_results.append(res)
            ch_spec = CHANNEL_CONNECTOR_CATALOG.get(str(cp.channel_profile).upper(), CHANNEL_CONNECTOR_CATALOG["UNP100"])
            layouts[bm.name] = {
                "connector_type": res.connector_type,
                "stud_diam_mm": cp.stud_diam_mm,
                "stud_height_mm": cp.stud_height_mm,
                "channel_tekla_profile": ch_spec["tekla"],
                "channel_length_mm": cp.channel_length_mm,
                "channel_h_mm": ch_spec["H"],
                "spacing_mm": res.spacing_mm,
                "studs_per_rib": res.studs_per_rib,
                "protected_zone_end_mm": res.protected_zone_end_mm,
            }

    # کنترل ستون‌های CFT (یک نمونه بحرانی به ازای هر (طبقه، مقطع) + گزارش کل ستون‌های CFT)
    cft_results: List[CftColumnCheckResult] = []
    seen_cft = set()
    for col in snap.columns.values():
        st = col.story or "STORY1"
        if sf != "ALL" and st.upper() != sf:
            continue
        key = (st, col.section_name)
        if key in seen_cft:
            continue
        cr = check_cft_column(col, design_params, cp)
        if cr is not None:
            seen_cft.add(key)
            cft_results.append(cr)

    beam_results.sort(key=lambda r: (-r.max_dcr, r.story, r.beam_label))
    cft_results.sort(key=lambda r: (-max(r.dcr_hydro_stress, r.dcr_hydro_defl), r.story, r.section_name))
    return CompositeFloorProjectReport(
        params=cp,
        beams=beam_results,
        cft_columns=cft_results,
        beam_connector_layouts=layouts,
    )
