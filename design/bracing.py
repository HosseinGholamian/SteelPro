# -*- coding: utf-8 -*-
"""
design/bracing.py
ماژول جامع مهاربندهای فولادی (منطبق با مبحث دهم):
  ۱. تشخیص خودکار توپولوژی دهانه‌های مهاربند (CBF Chevron و EBF Link)
  ۲. طراحی تیر پیوند مهاربند واگرا (EBF) + سخت‌کننده‌های انتهایی و میانی + نیروهای ظرفیتی
  ۳. سازنده خودکار زیرمدل تحلیل ظرفیتی نصف‌دهانه EBF در ETABS (با پیش‌نمایش Dry-Run)
  ۴. کنترل تیر مهاربند همگرا هفتی/هشتی (CBF Chevron) تحت نیروی نامتعادل عمودی
  ۵. طراحی ورق گاست اتصال مهاربند (روش Whitmore و Thornton)
"""

from __future__ import annotations

import math
import shutil
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from config.project_config import DesignParameters
from core.etabs_client import EtabsClient
from core.logger import check_oapi_ret, debug_step, get_diagnostics, get_logger
from core.models import (
    BeamData,
    BraceData,
    MaterialProps,
    SectionGeometry,
    StructuralModelSnapshot,
)
from design.base import (
    CheckItem,
    calc_fillet_weld_strength_per_m,
    get_plate_fy_fu,
    get_weld_fue,
    round_down_mm,
    round_up_mm,
    select_fillet_weld_size,
    snap_plate_thickness_m,
)
from design.beam_stiffeners import BearingStiffenerResult, check_bearing_stiffener


# ==============================================================================
# ۱. توابع مشترک مقاومت فشاری ستون/مهاربند (AISC E3 / مبحث ۱۰-۲-۵)
# ==============================================================================
def compute_fcr_compression(fy: float, e: float, kl_over_r: float) -> float:
    """تنش بحرانی کمانش خمشی Fcr (kN/m²) مطابق بند 10-2-5-2 مبحث ۱۰."""
    slend = max(1.0, float(kl_over_r))
    fe = (math.pi ** 2) * e / (slend ** 2)
    if slend <= 4.71 * math.sqrt(e / fy):
        return (0.658 ** (fy / fe)) * fy
    return 0.877 * fe


def _get_brace_mat(brace: BraceData, params: DesignParameters) -> MaterialProps:
    if brace.material is not None:
        return brace.material
    return MaterialProps(
        name=params.plate_material_name,
        fy=params.plate_fy_mpa * 1000.0,
        fu=params.plate_fu_mpa * 1000.0,
        efy=params.plate_fy_mpa * params.plate_ry * 1000.0,
        efu=params.plate_fu_mpa * params.plate_rt * 1000.0,
    )


# ==============================================================================
# ۲. تشخیص خودکار توپولوژی دهانه‌های مهاربند در Snapshot
# ==============================================================================
@dataclass
class DetectedBracedNode:
    """نقطه تلاقی مهاربند با تیر (تشخیص خودکار Chevron یا کاندید EBF)."""
    story: str
    beam_name: str
    beam_label: str
    beam_section: str
    pattern_type: str                 # "CBF_CHEVRON" | "EBF_LINK_CANDIDATE" | "DIAGONAL_AT_BEAM"
    intersect_point: str
    brace_names: List[str] = field(default_factory=list)
    dist_from_i_m: float = 0.0
    dist_from_j_m: float = 0.0


def detect_braced_bays(snap: StructuralModelSnapshot, tol_m: float = 0.05) -> List[DetectedBracedNode]:
    """شناسایی نقاط اتصال مهاربندها به طول تیرها (تفکیک خودکار شورون CBF از تیر پیوند EBF)."""
    if not snap.braces or not snap.beams:
        return []

    # گره‌های بالایی مهاربندها (نقطه اتصال مهاربند به تیر فوقانی)
    braces_at_top_pt: Dict[str, List[Tuple[str, Tuple[float, float, float]]]] = {}
    for dname, br in snap.braces.items():
        if br.coord_j[2] >= br.coord_i[2]:
            top_pt, top_crd = br.point_j, br.coord_j
        else:
            top_pt, top_crd = br.point_i, br.coord_i
        braces_at_top_pt.setdefault(top_pt, []).append((dname, top_crd))

    # مجموعه گره‌های ستون برای تشخیص اتصال میانی تیر (غیرستونی)
    col_pts = set()
    for col in snap.columns.values():
        col_pts.add(col.point_i)
        col_pts.add(col.point_j)

    detected: List[DetectedBracedNode] = []

    for pt, br_list in braces_at_top_pt.items():
        if pt in col_pts:
            continue  # اتصال مستقیم در گره ستون (مهاربند ضربدری یا قطری معمولی)
        px, py, pz = br_list[0][1]
        bnames = [x[0] for x in br_list]

        # یافتن تیری که این نقطه روی پاره‌خط آن (یا در انتهای آزاد قطعه تیر پیوند) قرار دارد
        for bm in snap.beams.values():
            if abs(bm.coord_i[2] - pz) > tol_m and abs(bm.coord_j[2] - pz) > tol_m:
                continue
            xi, yi, _ = bm.coord_i
            xj, yj, _ = bm.coord_j
            vx, vy = xj - xi, yj - yi
            l_xy = math.hypot(vx, vy)
            if l_xy < 0.1:
                continue
            # تصویر نقطه روی خط تیر
            t_param = ((px - xi) * vx + (py - yi) * vy) / (l_xy ** 2)
            proj_x = xi + t_param * vx
            proj_y = yi + t_param * vy
            perp_dist = math.hypot(px - proj_x, py - proj_y)

            if perp_dist <= tol_m and (-0.02 <= t_param <= 1.02):
                di = max(0.0, t_param * l_xy)
                dj = max(0.0, (1.0 - t_param) * l_xy)
                if len(bnames) >= 2:
                    ptype = "CBF_CHEVRON"
                elif bm.point_i == pt or bm.point_j == pt:
                    ptype = "EBF_LINK_CANDIDATE"
                else:
                    ptype = "DIAGONAL_AT_BEAM"

                detected.append(
                    DetectedBracedNode(
                        story=bm.story,
                        beam_name=bm.name,
                        beam_label=bm.label,
                        beam_section=bm.section_name,
                        pattern_type=ptype,
                        intersect_point=pt,
                        brace_names=bnames,
                        dist_from_i_m=round(di, 3),
                        dist_from_j_m=round(dj, 3),
                    )
                )
                break

    return detected


# ==============================================================================
# ۳. طراحی تیر پیوند مهاربند واگرا (EBF Link) و سخت‌کننده‌های آن (بند 10-3-12)
# ==============================================================================
@dataclass
class EBFLinkDesignResult:
    """خروجی کامل طراحی تیر پیوند مهاربند واگرا + نیروهای ظرفیتی برای زیرمدل نصف‌دهانه."""
    link_name: str
    section_name: str
    link_length_e_m: float
    link_class: str                    # "SHORT_SHEAR" | "INTERMEDIATE" | "LONG_FLEXURAL"
    rho_e: float                       # e / (Mp / Vp)
    gamma_p_limit_rad: float           # حداکثر دوران غیرالاستیک مجاز

    vp_kN: float
    mp_kNm: float
    vn_link_kN: float                  # min(Vp, 2*Mp/e)
    phi_vn_design_kN: float            # 0.9 * Vn

    # نیروهای ظرفیتی برای طراحی اعضای خارج از تیر پیوند (اعمال در زیرمدل نصف‌دهانه!)
    vu_outside_brace_beam_kN: float    # 1.25 * Ry * Vn
    mu_outside_end_kNm: float          # لنگر انتهایی تیر پیوند برای اعمال روی تیر/مهاربند
    vu_column_capacity_kN: float       # 1.10 * Ry * Vn

    # جزئیات سخت‌کننده‌های تیر پیوند
    end_stiffener_width_mm: float
    end_stiffener_thickness_mm: float
    end_stiffener_sides: int           # همیشه 2 (دوطرفه)
    inter_stiffener_needed: bool
    inter_stiffener_spacing_mm: float
    inter_stiffener_width_mm: float
    inter_stiffener_thickness_mm: float
    inter_stiffener_sides: int         # 2 اگر d>=635mm وگرنه 1
    stiffener_weld_mm: float

    checks: List[CheckItem] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["checks"] = [c.to_dict() for c in self.checks]
        return d


def design_ebf_link(
    link_name: str,
    sec: SectionGeometry,
    mat: MaterialProps,
    link_length_e_m: float,
    params: DesignParameters,
    vu_analysis_kN: float = 0.0,
    pu_analysis_kN: float = 0.0,
    gamma_p_rad: Optional[float] = None,
) -> EBFLinkDesignResult:
    """
    طراحی کامل تیر پیوند مهاربند واگرا مطابق فصل 10-3-12 مبحث دهم.
    واحدهای ورودی: متر و kN.
    """
    fy_p, _ = get_plate_fy_fu(params)
    fue = get_weld_fue(params)
    d, bf, tf, tw = sec.d, sec.bf, sec.tf, sec.tw
    e_len = max(0.20, float(link_length_e_m))

    # ۱) کنترل فشردگی لرزه‌ای بال و جان تیر پیوند (جدول 10-3-1)
    lam_f = (bf / 2.0) / max(1e-5, tf)
    lam_hd_f = 0.30 * math.sqrt(mat.e / mat.fy)
    h_w = max(0.02, d - 2.0 * tf)
    lam_w = h_w / max(1e-5, tw)
    py = sec.area * mat.fy if sec.area > 0 else (2 * bf * tf + h_w * tw) * mat.fy
    ca = abs(pu_analysis_kN) / max(1e-6, 0.9 * py)
    lam_hd_w = (2.45 * math.sqrt(mat.e / mat.fy) * (1.0 - 0.93 * ca)) if ca <= 0.125 else (
        max(1.49 * math.sqrt(mat.e / mat.fy), 0.77 * math.sqrt(mat.e / mat.fy) * (2.93 - ca))
    )

    # ۲) مقاومت برشی و خمشی پلاستیک تیر پیوند (با لحاظ کاهش ناشی از نیروی محوری اگر Pu/Py > 0.15)
    a_lw = h_w * tw
    vp0 = 0.6 * mat.fy * a_lw
    mp0 = mat.fy * (sec.z33 if sec.z33 > 0 else (bf * tf * (d - tf) + 0.25 * tw * h_w ** 2))

    axial_ratio = abs(pu_analysis_kN) / max(1e-6, py)
    if axial_ratio > 0.15:
        vp = vp0 * math.sqrt(max(0.05, 1.0 - axial_ratio ** 2))
        mp = min(mp0, 1.18 * mp0 * max(0.05, 1.0 - axial_ratio))
    else:
        vp, mp = vp0, mp0

    rho_e = e_len / max(1e-6, mp / vp)
    if rho_e <= 1.6:
        link_cls = "SHORT_SHEAR"
        gp_lim = 0.08
    elif rho_e < 2.6:
        link_cls = "INTERMEDIATE"
        gp_lim = 0.08 - (rho_e - 1.6) * (0.06 / 1.0)
    else:
        link_cls = "LONG_FLEXURAL"
        gp_lim = 0.02

    gp_used = float(gamma_p_rad) if gamma_p_rad is not None else gp_lim

    # ۳) مقاومت برشی اسمی و نیروهای ظرفیتی اعضای خارج از تیر پیوند (بند 10-3-12-4)
    vn_link = min(vp, 2.0 * mp / e_len)
    phi_vn = 0.9 * vn_link

    vu_out_brace = 1.25 * mat.ry * vn_link
    mu_out_end = min(1.25 * mat.ry * mp, 0.5 * e_len * vu_out_brace)
    vu_col_cap = 1.10 * mat.ry * vn_link

    # ۴) طراحی سخت‌کننده‌های انتهایی (همیشه تمام‌عمق و دوطرفه در دو سر تیر پیوند)
    b_end = max(0.04, round_up_mm(0.5 * (bf - tw), 5.0))
    t_end = snap_plate_thickness_m(
        max(0.75 * tw, 0.010),
        min_t_m=0.010,
        available_mm=params.available_plate_thicknesses_mm, max_t_mm=params.max_plate_thickness_mm
    )

    # ۵) طراحی سخت‌کننده‌های میانی (بند 10-3-12-5)
    inter_sides = 2 if d >= 0.635 else 1
    b_int = max(0.04, round_up_mm(0.5 * bf - tw, 5.0))
    t_int = snap_plate_thickness_m(
        max(tw, 0.010),
        min_t_m=0.010,
        available_mm=params.available_plate_thicknesses_mm, max_t_mm=params.max_plate_thickness_mm
    )

    notes: List[str] = [
        "طبق بند 10-3-12 مبحث دهم، استفاده از ورق مضاعف روی جان تیر پیوند و ایجاد سوراخ در جان تیر پیوند اکیداً ممنوع است."
    ]
    inter_needed = True
    s_inter = 0.0

    if rho_e <= 1.6:
        # درون‌یابی خطی بین s = 30*tw - d/5 (برای gp=0.08) و s = 52*tw - d/5 (برای gp<=0.02)
        gp_clamped = max(0.02, min(0.08, gp_used))
        coeff = 52.0 - ((gp_clamped - 0.02) / 0.06) * (52.0 - 30.0)
        s_inter = max(0.10, round_down_mm(coeff * tw - d / 5.0, 10.0))
        notes.append(f"تیر پیوند کوتاه (برشی): نصب سخت‌کننده‌های میانی با حداکثر فاصله {s_inter*1000:.0f}mm الزامی است.")
    elif rho_e < 2.6:
        gp_clamped = max(0.02, min(0.08, gp_used))
        coeff = 52.0 - ((gp_clamped - 0.02) / 0.06) * (52.0 - 30.0)
        s_inter = max(0.10, round_down_mm(coeff * tw - d / 5.0, 10.0))
        notes.append(
            f"تیر پیوند میانی: سخت‌کننده در فاصله 1.5*bf={1.5*bf*1000:.0f}mm از دو انتها + سخت‌کننده‌های میانی با فاصله {s_inter*1000:.0f}mm."
        )
    elif rho_e <= 5.0:
        s_inter = round_down_mm(1.5 * bf, 10.0)
        notes.append(f"تیر پیوند بلند (خمشی): نصب یک سخت‌کننده در فاصله 1.5*bf={s_inter*1000:.0f}mm از هر انتها الزامی است.")
    else:
        inter_needed = False
        notes.append("تیر پیوند بسیار بلند (e > 5*Mp/Vp): سخت‌کننده میانی الزامی نیست اما کارایی لرزه‌ای کاهش می‌یابد.")

    # جوش سخت‌کننده به جان و بال (حداقل مقاومت کششی سخت‌کننده)
    aw_st, _, _, _ = select_fillet_weld_size(
        (b_end * t_end * fy_p) / max(0.1, 2.0 * h_w), t_end, tw, fue, min_override_m=0.006
    )

    checks = [
        CheckItem("فشردگی لرزه‌ای بال تیر پیوند (bf/2tf)", "10-3-1", lam_f, lam_hd_f, "-"),
        CheckItem("فشردگی لرزه‌ای جان تیر پیوند (h/tw)", "10-3-1", lam_w, lam_hd_w, "-"),
    ]
    if vu_analysis_kN > 0:
        checks.append(CheckItem("ظرفیت برشی طراحی تیر پیوند (0.9*Vn)", "10-3-12-3", vu_analysis_kN, phi_vn, "kN"))
    if axial_ratio > 0.15:
        notes.append(f"نسبت نیروی محوری تیر پیوند (Pu/Py={axial_ratio:.2f} > 0.15) است و ظرفیت برشی/خمشی کاهش داده شد.")

    return EBFLinkDesignResult(
        link_name=link_name,
        section_name=sec.name,
        link_length_e_m=round(e_len, 3),
        link_class=link_cls,
        rho_e=round(rho_e, 2),
        gamma_p_limit_rad=round(gp_lim, 3),
        vp_kN=round(vp, 2),
        mp_kNm=round(mp, 2),
        vn_link_kN=round(vn_link, 2),
        phi_vn_design_kN=round(phi_vn, 2),
        vu_outside_brace_beam_kN=round(vu_out_brace, 2),
        mu_outside_end_kNm=round(mu_out_end, 2),
        vu_column_capacity_kN=round(vu_col_cap, 2),
        end_stiffener_width_mm=round(b_end * 1000.0, 1),
        end_stiffener_thickness_mm=round(t_end * 1000.0, 1),
        end_stiffener_sides=2,
        inter_stiffener_needed=inter_needed,
        inter_stiffener_spacing_mm=round(s_inter * 1000.0, 1),
        inter_stiffener_width_mm=round(b_int * 1000.0, 1),
        inter_stiffener_thickness_mm=round(t_int * 1000.0, 1),
        inter_stiffener_sides=inter_sides,
        stiffener_weld_mm=round(aw_st * 1000.0, 1),
        checks=checks,
        notes=notes,
    )


# ==============================================================================
# ۴. سازنده خودکار زیرمدل نصف‌دهانه تحلیل ظرفیتی EBF در ETABS
# ==============================================================================
@dataclass
class EBFSubModelSpec:
    """مشخصات ساخت زیرمدل نصف‌دهانه EBF (مشابه زیرمدل تکی ستون+مهاربند+قطعه تیر)."""
    submodel_name: str
    keep_frame_names: List[str]            # نام فریم‌های ستون + مهاربند + قطعه تیر خارج از پیوند
    pinned_support_points: List[str]       # گره‌های ستون که در زیرمدل تکیه‌گاه مفصلی (UX,UY,UZ) می‌گیرند
    # نقاط نوک آزاد تیر پیوند برای اعمال بار متمرکز: (point_name, Fz_kN, Mx_kNm, My_kNm)
    link_tip_loads: List[Tuple[str, float, float, float]] = field(default_factory=list)
    load_pattern_name: str = "EBF_LINK_CAP"
    run_analysis: bool = False


class EBFSubModelBuilder:
    """ساخت خودکار فایل .edb زیرمدل نصف‌دهانه EBF با پاکسازی بقیه سازه و اعمال بارهای ظرفیتی تیر پیوند."""

    def __init__(self, client: EtabsClient) -> None:
        self.client = client
        self.log = get_logger("EBFSubModel")

    @staticmethod
    def preview_plan(spec: EBFSubModelSpec) -> str:
        lines = [
            f"پیش‌نمایش ساخت زیرمدل ظرفیتی EBF: '{spec.submodel_name}'",
            f"  - اعضای باقی‌مانده (ستون + مهاربند + قطعه تیر): {len(spec.keep_frame_names)} عضو -> {spec.keep_frame_names[:8]}",
            f"  - گره‌های تکیه‌گاه مفصلی روی ستون: {len(spec.pinned_support_points)} گره",
            f"  - الگوی بار ظرفیتی جدید: {spec.load_pattern_name}",
        ]
        for pt, fz, mx, my in spec.link_tip_loads:
            lines.append(f"    * گره نوک تیر '{pt}': Fz={fz:.1f} kN | Mx={mx:.1f} kN·m | My={my:.1f} kN·m")
        return "\n".join(lines)

    def build_submodel(
        self, spec: EBFSubModelSpec, output_dir: Optional[str | Path] = None
    ) -> str:
        """کپی فایل اصلی، ایزوله‌سازی نصف‌دهانه EBF، تکیه‌گاه‌گذاری مفصلی و اعمال بار ظرفیت تیر پیوند."""
        src_str = self.client.get_model_filename()
        if not src_str or not Path(src_str).exists():
            raise RuntimeError("فایل اصلی ETABS برای ساخت زیرمدل EBF روی دیسک یافت نشد.")

        src_path = Path(src_str).resolve()
        out_folder = Path(output_dir).resolve() if output_dir else (src_path.parent / "ebf_submodels")
        out_folder.mkdir(parents=True, exist_ok=True)
        dst_path = out_folder / f"{src_path.stem}_{spec.submodel_name}{src_path.suffix}"
        shutil.copy2(src_path, dst_path)

        keep_set = set(spec.keep_frame_names)
        bg = EtabsClient()
        with debug_step(f"ساخت زیرمدل نصف‌دهانه EBF: {dst_path.name}", "EBFSubModel"):
            try:
                bg.open_file_in_background(dst_path, visible=False)
                bg.set_model_locked(False)
                sap = bg.sap_model

                # ۱) حذف تمام فریم‌های خارج از نصف‌دهانه انتخابی
                all_frames = bg.get_all_frame_names()
                for fn in all_frames:
                    if fn not in keep_set:
                        sap.FrameObj.Delete(fn)

                # ۲) حذف تمام دال‌ها و دیوارها برای سبک شدن کامل زیرمدل
                try:
                    a_res = sap.AreaObj.GetNameList()
                    if a_res[-1] == 0 and a_res[1]:
                        for an in a_res[1]:
                            sap.AreaObj.Delete(str(an))
                except Exception:
                    pass

                # ۳) اختصاص تکیه‌گاه مفصلی (UX=UY=UZ=True, RX=RY=RZ=False) به گره‌های ستون
                for pt in spec.pinned_support_points:
                    sap.PointObj.SetRestraint(pt, [True, True, True, False, False, False])

                # ۴) تعریف Load Pattern جدید برای بار ظرفیتی تیر پیوند و اعمال بار متمرکز روی نوک آزاد تیر
                sap.LoadPatterns.Add(spec.load_pattern_name, 8, 0.0, True)  # 8 = Other
                for pt, fz, mx, my in spec.link_tip_loads:
                    # [Fx, Fy, Fz, Mx, My, Mz]
                    sap.PointObj.SetLoadForce(pt, spec.load_pattern_name, [0.0, 0.0, float(fz), float(mx), float(my), 0.0], True)

                sap.File.Save(str(dst_path))
                if spec.run_analysis:
                    bg.run_analysis()
                    sap.File.Save(str(dst_path))
            finally:
                bg.close(save=False)

        self.log.info(f"✔ زیرمدل نصف‌دهانه EBF با موفقیت ذخیره شد: {dst_path}")
        return str(dst_path)


# ==============================================================================
# ۵. کنترل تیر مهاربند همگرا هفتی/هشتی (CBF Chevron) تحت نیروی نامتعادل عمودی
# ==============================================================================
@dataclass
class CBFChevronResult:
    """نتیجه کنترل تیر وسط مهاربند هفتی/هشتی (بند 10-3-10-4 مبحث ۱۰)."""
    beam_name: str
    beam_section: str
    brace_section: str
    brace_angle_horiz_deg: float
    t_brace_expected_kN: float         # Ry * Fy * Ag
    c_brace_buckling_kN: float         # 1.14 * Fcre * Ag
    c_brace_postbuckling_kN: float     # 0.3 * 1.14 * Fcre * Ag
    p_unbalanced_vertical_kN: float    # (T - 0.3*C) * sin(theta)
    p_beam_axial_kN: float             # 0.5 * (T + 0.3*C) * cos(theta)
    mu_midspan_kNm: float
    vu_beam_kN: float
    interaction_dcr: float
    is_ok: bool
    bearing_stiffener: Optional[BearingStiffenerResult] = None
    checks: List[CheckItem] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["checks"] = [c.to_dict() for c in self.checks]
        if self.bearing_stiffener:
            d["bearing_stiffener"] = self.bearing_stiffener.to_dict()
        return d


def design_cbf_chevron_beam(
    beam: BeamData,
    brace: BraceData,
    params: DesignParameters,
    k_brace: float = 1.0,
    brace_is_inverted_v: bool = True,
) -> CBFChevronResult:
    """
    کنترل تیر در مهاربند همگرا هفتی/هشتی (CBF Chevron) پس از کمانش مهاربند فشاری:
      - نیروی نامتعادل عمودی در وسط تیر: P_unb = (T_exp - 0.3 * C_exp) * sin(theta)
      - اندرکنش خمش و نیروی محوری تیر (AISC H1-1) + کنترل سخت‌کننده اتکایی در گره وسط
    """
    if beam.section is None or not beam.section.is_valid_geometry:
        raise ValueError(f"مقطع تیر '{beam.name}' نامعتبر است.")
    if brace.section is None or brace.section.area <= 0:
        raise ValueError(f"مقطع مهاربند '{brace.name}' نامعتبر است.")

    b_sec = beam.section
    b_mat = beam.material or MaterialProps(name=params.plate_material_name, fy=params.plate_fy_mpa * 1000.0, fu=params.plate_fu_mpa * 1000.0)
    br_sec = brace.section
    br_mat = _get_brace_mat(brace, params)

    # زاویه مهاربند نسبت به افق
    theta_deg = max(15.0, min(75.0, 90.0 - brace.angle_deg_vertical))
    theta_rad = math.radians(theta_deg)

    # ظرفیت مورد انتظار مهاربند در کشش و فشار (بند 10-3-10-4)
    ag_br = br_sec.area
    t_exp = br_mat.ry * br_mat.fy * ag_br

    r_min = min(x for x in (br_sec.r22, br_sec.r33) if x > 1e-6) if (br_sec.r22 > 0 or br_sec.r33 > 0) else 0.05
    kl_r = (k_brace * max(0.5, brace.length_geom)) / r_min
    fcre = compute_fcr_compression(br_mat.ry * br_mat.fy, br_mat.e, kl_r)
    c_exp = 1.14 * fcre * ag_br
    c_post = 0.30 * c_exp

    p_unb = max(0.0, (t_exp - c_post) * math.sin(theta_rad))
    p_axial = 0.5 * (t_exp + c_post) * math.cos(theta_rad)

    # لنگر و برش وسط دهانه تیر (با فرض دو سر ساده محافظه‌کارانه برای بار متمرکز + بار ثقلی qu)
    l_bm = max(0.5, beam.length_real)
    qu = max(0.0, beam.qu_seismic)
    mu_mid = (p_unb * l_bm / 4.0) + (qu * (l_bm ** 2) / 8.0)
    vu_bm = (p_unb / 2.0) + (qu * l_bm / 2.0)

    # کنترل اندرکنش خمش و محور (H1-1) و برش تیر
    phi_mn = 0.9 * b_mat.fy * b_sec.z33
    r_bm_min = min(x for x in (b_sec.r22, b_sec.r33) if x > 1e-6) if (b_sec.r22 > 0 or b_sec.r33 > 0) else 0.05
    fcr_bm = compute_fcr_compression(b_mat.fy, b_mat.e, (0.5 * l_bm) / r_bm_min)
    phi_pn = 0.9 * fcr_bm * (b_sec.area if b_sec.area > 0 else (2 * b_sec.bf * b_sec.tf + b_sec.d * b_sec.tw))
    vn_bm = 0.9 * 0.6 * b_mat.fy * b_sec.d * b_sec.tw

    pr_ratio = p_axial / max(1e-6, phi_pn)
    mr_ratio = mu_mid / max(1e-6, phi_mn)
    dcr_h1 = (pr_ratio + (8.0 / 9.0) * mr_ratio) if pr_ratio >= 0.2 else (0.5 * pr_ratio + mr_ratio)

    # کنترل نیاز به سخت‌کننده اتکایی در محل اتصال ورق گاست به بال تیر
    lb_gusset = max(0.25, 1.5 * br_sec.d)
    bear_res = check_bearing_stiffener(
        target_name=f"Chevron_{beam.label}",
        sec=b_sec, mat=b_mat,
        pu_concentrated_kN=p_unb, lb_m=lb_gusset, params=params, is_near_end=False,
    )

    checks = [
        CheckItem("اندرکنش خمش و نیروی محوری تیر شورون (H1-1)", "10-3-10-4", dcr_h1, 1.0, "-"),
        CheckItem("ظرفیت برشی تیر شورون", "10-2-7-2", vu_bm, vn_bm, "kN"),
    ] + bear_res.checks

    notes = []
    if dcr_h1 > 1.0:
        notes.append(f"تیر '{beam.label}' در برابر نیروی نامتعادل شورون (P_unb={p_unb:.0f} kN) کم می‌آورد (DCR={dcr_h1:.2f}).")
    if bear_res.stiffener_needed:
        notes.append("نصب سخت‌کننده اتکایی تمام‌عمق در وسط دهانه تیر (محل اتصال گاست مهاربند) الزامی است.")

    return CBFChevronResult(
        beam_name=beam.name,
        beam_section=beam.section_name,
        brace_section=brace.section_name,
        brace_angle_horiz_deg=round(theta_deg, 1),
        t_brace_expected_kN=round(t_exp, 1),
        c_brace_buckling_kN=round(c_exp, 1),
        c_brace_postbuckling_kN=round(c_post, 1),
        p_unbalanced_vertical_kN=round(p_unb, 1),
        p_beam_axial_kN=round(p_axial, 1),
        mu_midspan_kNm=round(mu_mid, 1),
        vu_beam_kN=round(vu_bm, 1),
        interaction_dcr=round(dcr_h1, 3),
        is_ok=(dcr_h1 <= 1.0 and vu_bm <= vn_bm),
        bearing_stiffener=bear_res,
        checks=checks,
        notes=notes,
    )


# ==============================================================================
# ۶. طراحی ورق گاست اتصال مهاربند (روش Whitmore و Thornton)
# ==============================================================================
@dataclass
class GussetPlateDesignResult:
    """خروجی کامل طراحی ورق گاست اتصال مهاربند به قاب."""
    brace_name: str
    brace_label: str
    story: str
    brace_section: str
    t_demand_kN: float                # ظرفیت کششی مورد انتظار مهاربند Ry*Fy*Ag
    c_demand_kN: float                # ظرفیت فشاری مورد انتظار 1.14*Fcre*Ag

    weld_lines: int
    weld_aw_mm: float
    weld_length_mm: float
    whitmore_width_mm: float
    gusset_thickness_mm: float
    gusset_length_approx_mm: float
    gusset_width_approx_mm: float
    hinge_clearance_2t_mm: float      # فاصله آزاد خط مفصل خمشی (2*t_g برای چرخش خارج از صفحه)

    is_ok: bool
    checks: List[CheckItem] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["checks"] = [c.to_dict() for c in self.checks]
        return d


def design_gusset_plate(
    brace: BraceData,
    params: DesignParameters,
    k_brace: float = 1.0,
    unbraced_avg_len_m: float = 0.25,
    k_gusset: float = 0.65,
) -> GussetPlateDesignResult:
    """
    طراحی ورق گاست اتصال مهاربند (جوشی) تحت نیروهای ظرفیتی لرزه‌ای (مبحث ۱۰-۳-۱۰):
      - طراحی ۴ خط جوش طولی مهاربند به ورق گاست
      - عرض موثر وایتمور (زاویه پخش ۳۰ درجه)
      - کنترل تسلیم کششی، گسیختگی و کمانش ورق گاست به روش تورنتون (K*L_avg/r)
      - تعیین خط مفصل ۲t برای قابلیت کمانش خارج از صفحه مهاربند
    """
    if brace.section is None or brace.section.area <= 0:
        raise ValueError(f"مقطع مهاربند '{brace.name}' ({brace.section_name}) سطح مقطع معتبر ندارد.")

    sec = brace.section
    mat = _get_brace_mat(brace, params)
    fy_p, fu_p = get_plate_fy_fu(params)
    fue = get_weld_fue(params)

    # ۱) نیروهای ظرفیتی مهاربند
    ag = sec.area
    tu_cap = mat.ry * mat.fy * ag
    r_min = min(x for x in (sec.r22, sec.r33) if x > 1e-6) if (sec.r22 > 0 or sec.r33 > 0) else 0.05
    fcre = compute_fcr_compression(mat.ry * mat.fy, mat.e, (k_brace * max(0.5, brace.length_geom)) / r_min)
    cu_cap = 1.14 * fcre * ag

    # ۲) طراحی جوش مهاربند به گاست (معمولاً ۴ خط جوش گوشه برای 2UNP، باکس یا مقطع I)
    n_weld_lines = 4
    t_brace_wall = max(0.006, min(x for x in (sec.tf, sec.tw) if x > 0) if (sec.tf > 0 or sec.tw > 0) else 0.010)
    # انتخاب بعد جوش حداکثر مجاز روی جداره مهاربند برای کوتاه‌ترین طول گاست
    aw_opt = max(0.006, min(0.014, round_down_mm(t_brace_wall - 0.002, 1.0) if t_brace_wall >= 0.008 else t_brace_wall))
    w_cap_per_m = calc_fillet_weld_strength_per_m(aw_opt, fue, phi=0.9)
    l_weld = round_up_mm(tu_cap / max(1e-6, n_weld_lines * w_cap_per_m), 10.0)
    # حداقل طول جوش برابر عمق مهاربند برای جلوگیری از افت ضریب تاخیر برشی U
    l_weld = max(l_weld, round_up_mm(max(0.15, sec.d), 10.0))

    # ۳) عرض موثر وایتمور (Whitmore Section — پخش ۳۰ درجه از ابتدای جوش)
    b_brace_conn = max(0.08, sec.bf if sec.bf > 0 else sec.d)
    b_whitmore = b_brace_conn + 2.0 * l_weld * math.tan(math.radians(30.0))

    # ۴) طراحی ضخامت ورق گاست (تسلیم کششی وایتمور + کمانش فشاری تورنتون + برش فلز پایه)
    t_g = snap_plate_thickness_m(0.010, min_t_m=0.010, available_mm=params.available_plate_thicknesses_mm, max_t_mm=params.max_plate_thickness_mm)
    phi_tn = phi_cn = rn_base_shear = 0.0
    is_ok = False

    for _ in range(15):
        # تسلیم کششی در مقطع وایتمور (φ=0.9)
        phi_tn = 0.9 * fy_p * b_whitmore * t_g

        # کمانش فشاری در مقطع وایتمور به روش تورنتون (r = t_g / sqrt(12))
        r_g = t_g / math.sqrt(12.0)
        kl_r_g = (k_gusset * unbraced_avg_len_m) / max(1e-5, r_g)
        fcr_g = compute_fcr_compression(fy_p, mat.e, kl_r_g)
        phi_cn = 0.9 * fcr_g * b_whitmore * t_g

        # تسلیم و گسیختگی برشی فلز پایه در امتداد خطوط جوش
        rn_base_shear = n_weld_lines * l_weld * min(0.6 * fy_p * t_g, 0.9 * 0.6 * fu_p * t_g)

        if tu_cap <= phi_tn and cu_cap <= phi_cn and tu_cap <= rn_base_shear:
            is_ok = True
            break
        t_next = snap_plate_thickness_m(t_g + 0.002, min_t_m=0.010, available_mm=params.available_plate_thicknesses_mm, max_t_mm=params.max_plate_thickness_mm)
        if t_next <= t_g + 1e-6:
            break
        t_g = t_next

    hinge_2t = 2.0 * t_g
    l_gusset = round_up_mm(l_weld + hinge_2t + 0.15, 10.0)
    w_gusset = round_up_mm(max(b_whitmore * 0.85, b_brace_conn + 0.20), 10.0)

    checks = [
        CheckItem("جوش مهاربند به ورق گاست", "10-2-9-2", tu_cap, n_weld_lines * l_weld * w_cap_per_m, "kN", f"{n_weld_lines}x L={l_weld*1000:.0f}mm, aw={aw_opt*1000:.0f}mm"),
        CheckItem("تسلیم کششی ورق گاست (Whitmore)", "10-3-10", tu_cap, phi_tn, "kN", f"bw={b_whitmore*1000:.0f}mm, t={t_g*1000:.0f}mm"),
        CheckItem("کمانش فشاری ورق گاست (Thornton)", "10-3-10", cu_cap, phi_cn, "kN", f"K*Lavg={k_gusset*unbraced_avg_len_m*1000:.0f}mm"),
        CheckItem("برش فلز پایه در خط جوش گاست", "10-2-9-4", tu_cap, rn_base_shear, "kN"),
    ]
    notes = [
        f"رعایت فاصله آزاد خط مفصل (2*t_g = {hinge_2t*1000:.0f}mm) از انتهای مهاربند تا لبه جوش گاست برای کمانش آزاد خارج از صفحه الزامی است."
    ]
    if not is_ok:
        notes.append("حداکثر ضخامت ورق موجود پاسخگوی نیروی ظرفیتی مهاربند نبود؛ طول جوش یا ضخامت ورق را افزایش دهید.")

    return GussetPlateDesignResult(
        brace_name=brace.name,
        brace_label=brace.label,
        story=brace.story,
        brace_section=brace.section_name,
        t_demand_kN=round(tu_cap, 1),
        c_demand_kN=round(cu_cap, 1),
        weld_lines=n_weld_lines,
        weld_aw_mm=round(aw_opt * 1000.0, 1),
        weld_length_mm=round(l_weld * 1000.0, 1),
        whitmore_width_mm=round(b_whitmore * 1000.0, 1),
        gusset_thickness_mm=round(t_g * 1000.0, 1),
        gusset_length_approx_mm=round(l_gusset * 1000.0, 1),
        gusset_width_approx_mm=round(w_gusset * 1000.0, 1),
        hinge_clearance_2t_mm=round(hinge_2t * 1000.0, 1),
        is_ok=is_ok,
        checks=checks,
        notes=notes,
    )