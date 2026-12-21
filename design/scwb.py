# -*- coding: utf-8 -*-
"""
design/scwb.py
کنترل ضابطه تیر ضعیف - ستون قوی (SCWB: ΣM*pc / ΣM*pb >= 1.0)
مطابق بند 10-3-3-3-3 مبحث دهم (با پشتیبانی از چرخش محور ستون، گره‌های یک‌طرفه و ترکیب تشدید Ω0)
"""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any, Dict, List, Optional

from config.project_config import DesignParameters
from core.models import JointData, StructuralModelSnapshot
from design.base import ConnectionDesignResult, compute_beam_seismic_demands
from design.cft_seismic import (
    compute_cft_scwb_mpc_kNm,
    extract_cft_fc_mpa,
    is_cft_section_name,
)
from design.panel_zone import (
    get_column_axis_mapping,
    get_column_envelope_component,
    get_column_material,
)


@dataclass
class SCWBDirectionResult:
    """نتیجه کنترل ستون قوی در یک جهت (X یا Y)."""
    direction: str
    has_beams: bool = False
    beam_names: List[str] = field(default_factory=list)
    pu_above_kN: float = 0.0
    pu_below_kN: float = 0.0
    mr_ortho_above_kNm: float = 0.0
    mr_ortho_below_kNm: float = 0.0
    mpc_above_kNm: float = 0.0
    mpc_below_kNm: float = 0.0
    sum_mpc_star_kNm: float = 0.0
    sum_mpb_star_kNm: float = 0.0
    ratio: Optional[float] = None
    is_ok: Optional[bool] = None
    is_cft_composite: bool = False
    mpc_steel_only_sum_kNm: float = 0.0
    note: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class JointSCWBResult:
    """نتیجه تجمیعی کنترل SCWB برای یک گره در هر دو راستای X و Y."""
    joint_name: str
    story: str
    is_roof: bool
    bottom_col_name: str
    bottom_col_label: str
    bottom_col_section: str
    above_col_name: str = "Roof"
    above_col_label: str = "Roof"
    above_col_section: str = "Roof"
    dir_x: Optional[SCWBDirectionResult] = None
    dir_y: Optional[SCWBDirectionResult] = None

    @property
    def overall_ok(self) -> bool:
        ok_x = True if (self.dir_x is None or self.dir_x.is_ok is None) else self.dir_x.is_ok
        ok_y = True if (self.dir_y is None or self.dir_y.is_ok is None) else self.dir_y.is_ok
        return ok_x and ok_y

    def to_dict(self) -> Dict[str, Any]:
        return {
            "joint_name": self.joint_name,
            "story": self.story,
            "is_roof": self.is_roof,
            "bottom_col_label": self.bottom_col_label,
            "bottom_col_section": self.bottom_col_section,
            "above_col_label": self.above_col_label,
            "above_col_section": self.above_col_section,
            "ratio_X": self.dir_x.ratio if self.dir_x else None,
            "Mpc_star_X_kNm": self.dir_x.sum_mpc_star_kNm if self.dir_x else 0.0,
            "Mpb_star_X_kNm": self.dir_x.sum_mpb_star_kNm if self.dir_x else 0.0,
            "ok_X": self.dir_x.is_ok if self.dir_x else None,
            "ratio_Y": self.dir_y.ratio if self.dir_y else None,
            "Mpc_star_Y_kNm": self.dir_y.sum_mpc_star_kNm if self.dir_y else 0.0,
            "Mpb_star_Y_kNm": self.dir_y.sum_mpb_star_kNm if self.dir_y else 0.0,
            "ok_Y": self.dir_y.is_ok if self.dir_y else None,
            "overall_ok": self.overall_ok,
        }


def _check_scwb_direction(
    snap: StructuralModelSnapshot,
    joint: JointData,
    global_dir: str,
    params: DesignParameters,
    conn_results: Optional[Dict[str, ConnectionDesignResult]] = None,
) -> SCWBDirectionResult:
    beam_names = joint.x_beams if global_dir == "X" else joint.y_beams
    ortho_beams = joint.y_beams if global_dir == "X" else joint.x_beams

    res = SCWBDirectionResult(direction=global_dir, has_beams=bool(beam_names), beam_names=list(beam_names))
    if not beam_names or not joint.column_below:
        res.note = "بدون تیر گیردار در این جهت"
        return res

    col_bot = snap.columns.get(joint.column_below)
    col_top = snap.columns.get(joint.column_above) if joint.column_above else None
    if col_bot is None or col_bot.section is None or not col_bot.section.is_valid_geometry:
        res.note = "مقطع ستون پایینی نامعتبر است"
        return res

    ax_bot = get_column_axis_mapping(col_bot, global_dir)
    mat_bot = get_column_material(col_bot, params)
    py_bot = col_bot.section.area * mat_bot.fy if col_bot.section.area > 0 else 1.0

    # ۱) استخراج نیروی محوری تشدیدیافته Pu و لنگر عمود بر صفحه Mr (رفع باگ M_EX در جهت Y!)
    lm = snap.load_mapping
    q_combos = lm.quake_x_combos if global_dir == "X" else lm.quake_y_combos
    pu_bot = col_bot.get_scwb_pu(global_dir, "mid")

    use_cft = bool(getattr(params, "enable_cft_composite_effects", True))
    def_fc = float(getattr(params, "cft_default_fc_mpa", 35.0) or 35.0)
    bot_is_cft = use_cft and is_cft_section_name(col_bot.section_name)
    top_is_cft = False
    cft_notes: List[str] = []

    mr_bot = 0.0
    if ortho_beams and ax_bot["z_ortho"] > 1e-9:
        mr_bot = get_column_envelope_component(col_bot, q_combos, ax_bot["ortho_m_comp"], "end")
    red_bot = pu_bot / py_bot + (mr_bot / (mat_bot.fy * ax_bot["z_ortho"]) if (ortho_beams and ax_bot["z_ortho"] > 1e-9) else 0.0)
    mpc_bot_steel = ax_bot["z_in_plane"] * mat_bot.fy * max(0.0, 1.0 - red_bot)
    pc_bot_for_exempt = py_bot
    if bot_is_cft:
        fc_b = extract_cft_fc_mpa(col_bot.section_name, def_fc)
        ry_b = (mat_bot.efy / mat_bot.fy) if mat_bot.fy > 1e-3 else 1.15
        cft_b = compute_cft_scwb_mpc_kNm(
            ax_bot["d_in_plane"], ax_bot["b_face"], ax_bot["tf_col"], ax_bot["tw_col"],
            ax_bot["z_in_plane"], ax_bot["z_ortho"], mat_bot.fy, ry_b, fc_b, pu_bot, mr_bot,
            is_circular=(str(col_bot.section.shape_family).upper() == "PIPE"),
        )
        mpc_bot = max(mpc_bot_steel, cft_b["mpc_cft_kNm"])
        pc_bot_for_exempt = cft_b["pno_cft_kN"]
        cft_notes.append(f"CFT C{fc_b:.0f} ({cft_b['seismic_class']}): M*pcc={mpc_bot:.0f} vs فولاد تنها={mpc_bot_steel:.0f} kN·m")
    else:
        mpc_bot = mpc_bot_steel

    pu_top = 0.0
    mr_top = 0.0
    mpc_top = 0.0
    mpc_top_steel = 0.0
    if col_top is not None and col_top.section is not None and col_top.section.is_valid_geometry:
        ax_top = get_column_axis_mapping(col_top, global_dir)
        mat_top = get_column_material(col_top, params)
        py_top = col_top.section.area * mat_top.fy if col_top.section.area > 0 else 1.0
        pu_top = col_top.get_scwb_pu(global_dir, "mid")
        if ortho_beams and ax_top["z_ortho"] > 1e-9:
            mr_top = get_column_envelope_component(col_top, q_combos, ax_top["ortho_m_comp"], "start")
        red_top = pu_top / py_top + (mr_top / (mat_top.fy * ax_top["z_ortho"]) if (ortho_beams and ax_top["z_ortho"] > 1e-9) else 0.0)
        mpc_top_steel = ax_top["z_in_plane"] * mat_top.fy * max(0.0, 1.0 - red_top)
        top_is_cft = use_cft and is_cft_section_name(col_top.section_name)
        if top_is_cft:
            fc_t = extract_cft_fc_mpa(col_top.section_name, def_fc)
            ry_t = (mat_top.efy / mat_top.fy) if mat_top.fy > 1e-3 else 1.15
            cft_t = compute_cft_scwb_mpc_kNm(
                ax_top["d_in_plane"], ax_top["b_face"], ax_top["tf_col"], ax_top["tw_col"],
                ax_top["z_in_plane"], ax_top["z_ortho"], mat_top.fy, ry_t, fc_t, pu_top, mr_top,
                is_circular=(str(col_top.section.shape_family).upper() == "PIPE"),
            )
            mpc_top = max(mpc_top_steel, cft_t["mpc_cft_kNm"])
        else:
            mpc_top = mpc_top_steel

    # ۲) محاسبه ΣM*pb تیرهای متصل به گره (انتقال از محل مفصل پلاستیک به محور ستون)
    duc = params.ductility_x if global_dir == "X" else params.ductility_y
    d_col = ax_bot["d_in_plane"]
    beam_depths: List[float] = []
    beam_items = []

    for bname in beam_names:
        bm = snap.beams.get(bname)
        if bm is None or bm.section is None or not bm.section.is_valid_geometry or bm.section.tf <= 1e-4 or bm.section.tw <= 1e-4 or bm.section.z33 <= 0:
            continue
        beam_depths.append(bm.section.d)
        cr = conn_results.get(bname) if conn_results else None
        sh = cr.sh_m if cr is not None else 0.0
        if cr is not None and cr.conn_type == "RBS":
            z_rbs_cm3 = cr.demands.get("Z_RBS_cm3", 0.0)
            ze_ov = (z_rbs_cm3 / 1e6) if z_rbs_cm3 > 0 else None
        else:
            ze_ov = None
        dem = compute_beam_seismic_demands(
            bm, params, sh_m=sh, ductility=duc, ze_override=ze_ov,
            is_wuf_w=(cr is not None and cr.conn_type == "TREE_SPLICE"),
        )
        beam_items.append((dem.mpr, dem.vh, dem.qu, sh))

    if not beam_items:
        res.has_beams = False
        return res

    mean_d_beam = sum(beam_depths) / len(beam_depths)

    # انتقال لنگرها به مرکز ستون (در گره میانی دوطرفه، ترم ثقلی دو طرف در جهت مخالف هم عمل می‌کنند)
    if len(beam_items) >= 2:
        mpr_sum = sum(it[0] for it in beam_items)
        vh_moment_sum = sum(abs(it[1]) * (it[3] + 0.5 * d_col) for it in beam_items)
        q_terms = [0.5 * it[2] * ((it[3] + 0.5 * d_col) ** 2) for it in beam_items]
        sum_mpb_star = mpr_sum + vh_moment_sum + abs(q_terms[0] - q_terms[1])
    else:
        mpr_0, vh_0, qu_0, sh_0 = beam_items[0]
        dist_c = sh_0 + 0.5 * d_col
        sum_mpb_star = mpr_0 + abs(vh_0) * dist_c + 0.5 * qu_0 * (dist_c ** 2)

    # ۳) انتقال مقاومت خمشی ستون‌ها به محور تلاقی تیر-ستون (ΣM*pc)
    if col_top is not None:
        h_avg = 0.5 * (col_top.length_real + col_bot.length_real)
        denom = max(0.2 * h_avg, h_avg - mean_d_beam)
        sum_mpc_star = (mpc_top + mpc_bot) * (h_avg / denom)
    else:
        sum_mpc_star = mpc_bot
        exempt_lim = (0.10 * pc_bot_for_exempt) if bot_is_cft else (0.30 * py_bot)
        roof_exempt = pu_bot < exempt_lim - 1e-6
        if bot_is_cft:
            res.note = ("معاف C-SMF — گره بام با Prc < 0.1·Pc (تبصره ۱۰-۳-۵-۵-۱)" if roof_exempt else "گره بام C-SMF با Prc ≥ 0.1·Pc")
        else:
            res.note = ("معاف — گره بام با Pu < 0.3·Ag·Fy (بند 10-3-3-3-6)" if roof_exempt else "گره بام با Pu ≥ 0.3·Ag·Fy (مشمول کنترل SCWB)")

    ratio = (sum_mpc_star / sum_mpb_star) if sum_mpb_star > 1e-6 else 99.0
    exempt_lim_all = (0.10 * pc_bot_for_exempt) if bot_is_cft else (0.30 * py_bot)
    is_exempt_roof = (col_top is None) and (pu_bot < exempt_lim_all - 1e-6)
    res.is_cft_composite = bool(bot_is_cft or top_is_cft)
    res.mpc_steel_only_sum_kNm = round((mpc_top_steel + mpc_bot_steel) * ((h_avg / denom) if col_top is not None else 1.0), 2)
    if cft_notes:
        res.note = (res.note + " | " if res.note else "") + "؛ ".join(cft_notes)

    res.pu_above_kN = round(pu_top, 2)
    res.pu_below_kN = round(pu_bot, 2)
    res.mr_ortho_above_kNm = round(mr_top, 2)
    res.mr_ortho_below_kNm = round(mr_bot, 2)
    res.mpc_above_kNm = round(mpc_top, 2)
    res.mpc_below_kNm = round(mpc_bot, 2)
    res.sum_mpc_star_kNm = round(sum_mpc_star, 2)
    res.sum_mpb_star_kNm = round(sum_mpb_star, 2)
    res.ratio = round(ratio, 3)
    res.is_ok = True if is_exempt_roof else (ratio >= params.scwb_min_ratio - 1e-6)
    return res


def check_scwb_all_joints(
    snap: StructuralModelSnapshot,
    params: DesignParameters,
    conn_results: Optional[Dict[str, ConnectionDesignResult]] = None,
) -> List[JointSCWBResult]:
    """اجرای کنترل تیر ضعیف - ستون قوی روی تمام گره‌های قاب مدل."""
    results: List[JointSCWBResult] = []
    for joint in snap.joints.values():
        if not joint.column_below or (not joint.x_beams and not joint.y_beams):
            continue
        col_bot = snap.columns.get(joint.column_below)
        col_top = snap.columns.get(joint.column_above) if joint.column_above else None
        if col_bot is None:
            continue

        rx = _check_scwb_direction(snap, joint, "X", params, conn_results)
        ry = _check_scwb_direction(snap, joint, "Y", params, conn_results)

        results.append(
            JointSCWBResult(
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