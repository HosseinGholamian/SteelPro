# -*- coding: utf-8 -*-
"""
bim/panel_zone_builder.py
گام ۲ — سازنده دقیق سه‌بعدی چشمه اتصال ستون (Panel Zone) مطابق مبحث دهم (بند ۱۰-۳-۳-۳-۹ و ۱۰-۳-۳-۳-۱۰):
  - هم‌ترازی دقیق ورق‌های پیوستگی / دیافراگم با محور بال بالا و بال پایین تیرهای هم‌جوار (با لحاظ T.O.S.!)
  - تفکیک هندسی دقیق ۳ خانواده مقطع ستون:
      ۱) ستون BOX / CFT (INTERNAL_DIAPHRAGM): دیافراگم افقی کامل داخل قوطی (با پخ گوشه ۴۵ درجه برای جوشکاری)
         + ثبت ضخامت افزایش‌یافته جداره در صورت نیاز (BOX_THICKER_WALL)
      ۲) ستون H / IPB / HEB (CONTINUITY_PLATE + WEB_DOUBLER_PLATE):
         - ۲ جفت ورق پیوستگی افقی (سمت چپ و راست جان ستون) در تراز بال بالا و پایین تیر
         - ۱ یا ۲ ورق مضاعف جان (Doubler Plates) روی چشمه اتصال با گسترش آیین‌نامه‌ای ۱۵۰mm بالا و پایین بال‌ها
      ۳) ستون صلیبی CRS: ۴ ورق پیوستگی ربع‌صفحه‌ای در هر تراز (مجموعاً ۸ ورق در گره)
  - بسته‌بندی هر گره چشمه اتصال در یک IfcElementAssembly مستقل برای مدیریت تمیز در Tekla و Revit.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

from core.models import StructuralModelSnapshot
from bim.geometry_engine import ResolvedBeam3D, ResolvedColumn3D, column_ref_x
from bim.step_writer import IFC4StepWriter


def _chamfered_rect_2d(w_mm: float, h_mm: float, clip_mm: float = 12.0) -> List[Tuple[float, float]]:
    """مستطیل با پخ ۴۵ درجه در چهار گوشه (دقیقاً مطابق دیتیل اجرایی دیافراگم و ورق پیوستگی کارگاهی)."""
    hw = 0.5 * w_mm
    hh = 0.5 * h_mm
    c = max(0.0, min(clip_mm, 0.25 * min(w_mm, h_mm)))
    if c < 2.0:
        return [(-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh)]
    return [
        (-hw + c, -hh), (hw - c, -hh),
        (hw, -hh + c), (hw, hh - c),
        (hw - c, hh), (-hw + c, hh),
        (-hw, hh - c), (-hw, -hh + c),
    ]


def _beam_flange_elevations_at_joint(
    jnt: Any,
    snap: StructuralModelSnapshot,
    resolved_beams: Dict[str, ResolvedBeam3D],
) -> Tuple[float, float, float]:
    """
    استخراج دقیق تراز بال فوقانی و تحتانی تیر حاکم در گره (mm جهانی):
    خروجی: (z_top_flange_center_mm, z_bot_flange_center_mm, d_beam_max_mm)
    """
    j_z = jnt.coord[2] * 1000.0
    max_d = 0.0
    best_tf = 14.0
    best_tos = j_z

    for bnm in list(jnt.x_beams) + list(jnt.y_beams):
        rb = resolved_beams.get(bnm)
        if rb is not None:
            if rb.d_mm > max_d:
                max_d = rb.d_mm
                best_tf = rb.tf_mm
                best_tos = 0.5 * (rb.tos_z_i_mm + rb.tos_z_j_mm)
        else:
            bm = snap.beams.get(bnm)
            if bm and bm.section and bm.section.d > 0:
                d_mm = bm.section.d * 1000.0
                if d_mm > max_d:
                    max_d = d_mm
                    best_tf = max(8.0, bm.section.tf * 1000.0)
                    best_tos = 0.5 * (bm.coord_i[2] + bm.coord_j[2]) * 1000.0

    if max_d < 100.0:
        max_d = 400.0
    z_top_center = best_tos - 0.5 * best_tf
    z_bot_center = best_tos - max_d + 0.5 * best_tf
    return z_top_center, z_bot_center, max_d


def build_panel_zone_for_joint(
    w: IFC4StepWriter,
    snap: StructuralModelSnapshot,
    pz_res: Any,
    storey_pl: int,
    storey_z_mm: float,
    resolved_columns: Dict[str, ResolvedColumn3D],
    resolved_beams: Dict[str, ResolvedBeam3D],
) -> Tuple[List[int], int]:
    """
    ساخت کامل ورق‌های پیوستگی / دیافراگم و ورق‌های مضاعف چشمه اتصال برای یک گره ستون.
    خروجی: (لیست المان‌های سطح طبقه شامل Assembly، تعداد ورق ساخته‌شده)
    """
    jnt = snap.joints.get(pz_res.joint_name)
    if jnt is None:
        return [], 0

    col_name = getattr(pz_res, "bottom_col_name", "") or jnt.column_below or jnt.column_above
    col = snap.columns.get(col_name) if col_name else None
    if col is None or col.section is None or not col.section.is_valid_geometry:
        return [], 0

    dx_res = getattr(pz_res, "dir_x", None)
    dy_res = getattr(pz_res, "dir_y", None)

    t_cp = max(
        float(getattr(dx_res, "t_continuity_selected_mm", 0.0) or 0.0) if dx_res else 0.0,
        float(getattr(dy_res, "t_continuity_selected_mm", 0.0) or 0.0) if dy_res else 0.0,
    )
    t_db_x = float(getattr(dx_res, "t_doubler_each_mm", 0.0) or 0.0) if dx_res else 0.0
    t_db_y = float(getattr(dy_res, "t_doubler_each_mm", 0.0) or 0.0) if dy_res else 0.0
    dm_x = (getattr(dx_res, "doubler_mode", "NONE") or "NONE") if dx_res else "NONE"
    dm_y = (getattr(dy_res, "doubler_mode", "NONE") or "NONE") if dy_res else "NONE"
    t_db = max(t_db_x if dm_x == "WEB_DOUBLER_PLATE" else 0.0, t_db_y if dm_y == "WEB_DOUBLER_PLATE" else 0.0)

    if t_cp < 6.0 and t_db < 4.0:
        return [], 0

    sec = col.section
    fam = (sec.shape_family or "I").upper()
    nu = (sec.name or "").upper()
    is_box = (fam == "BOX") or nu.startswith(("BOX", "CFT", "HSS"))
    is_crs = (fam in ("CRS", "CRS_ASYM")) or nu.startswith("CRS")

    d_c = max(120.0, sec.d * 1000.0)
    bf_c = max(120.0, (sec.bf if sec.bf > 0 else sec.d) * 1000.0)
    tw_c = max(8.0, sec.tw * 1000.0)
    tf_c = max(10.0, sec.tf * 1000.0)

    cx = jnt.coord[0] * 1000.0
    cy = jnt.coord[1] * 1000.0
    z_top_c, z_bot_c, d_bm = _beam_flange_elevations_at_joint(jnt, snap, resolved_beams)

    # دستگاه محور محلی مقطع ستون
    rx = column_ref_x(col.local_angle_deg)              # راستای عرض بال ستون (bf_c)
    ly = (-rx[1], rx[0], 0.0)                           # راستای عمق ستون (d_c) = (0,0,1) × rx
    uz = (0.0, 0.0, 1.0)

    def _pt_col(x_bf: float, y_dc: float, z_glob: float) -> Tuple[float, float, float]:
        return (
            cx + rx[0] * x_bf + ly[0] * y_dc,
            cy + rx[1] * x_bf + ly[1] * y_dc,
            z_glob - storey_z_mm,
        )

    parts: List[int] = []

    # ------------------------------------------------------------------
    # ۱) ورق‌های پیوستگی افقی / دیافراگم داخلی
    # ------------------------------------------------------------------
    if t_cp >= 6.0:
        if is_box:
            # دیافراگم داخلی داخل ستون BOX با پخ گوشه 15mm برای جوشکاری درز قوطی
            w_in = max(50.0, bf_c - 2.0 * tw_c - 2.0)
            h_in = max(50.0, d_c - 2.0 * tf_c - 2.0)
            pts_d = _chamfered_rect_2d(w_in, h_in, clip_mm=15.0)
            for lbl, z_fl in (("Top", z_top_c), ("Bot", z_bot_c)):
                parts.append(
                    w.create_plate_polygon(
                        name=f"PZ_Diaphragm_{jnt.name}_{lbl}",
                        tag=f"PZ_{jnt.name}_D{lbl[0]}",
                        mat_key="PZ_STIFF",
                        pts_2d=pts_d,
                        thickness_mm=t_cp,
                        origin_mm=_pt_col(0.0, 0.0, z_fl - 0.5 * t_cp),
                        axis_z=uz,
                        ref_x=rx,
                        pset_kv=(
                            ("Joint", jnt.name),
                            ("Column", col.label),
                            ("Mode", "INTERNAL_DIAPHRAGM"),
                            ("Level", lbl),
                            ("Thickness_mm", t_cp),
                        ),
                        rel_placement=storey_pl,
                    )
                )
        elif is_crs:
            # ۴ ورق ربع‌صفحه‌ای در هر تراز (بین دو جان متعامد مقطع صلیبی CRS)
            q_w = max(35.0, 0.5 * (bf_c - tw_c) - 4.0)
            q_h = max(35.0, 0.5 * (d_c - 2.0 * tf_c - tw_c) - 4.0)
            for lbl, z_fl in (("Top", z_top_c), ("Bot", z_bot_c)):
                for sx_lbl, sx in (("P", 1.0), ("N", -1.0)):
                    for sy_lbl, sy in (("P", 1.0), ("N", -1.0)):
                        parts.append(
                            w.create_plate_box(
                                name=f"PZ_CRS_CP_{jnt.name}_{lbl}_{sx_lbl}{sy_lbl}",
                                tag=f"PZ_{jnt.name}_C{lbl[0]}{sx_lbl}{sy_lbl}",
                                mat_key="PZ_STIFF",
                                origin_mm=_pt_col(sx * (0.5 * tw_c + 0.5 * q_w + 1.0), sy * (0.5 * tw_c + 0.5 * q_h + 1.0), z_fl - 0.5 * t_cp),
                                axis_z=uz,
                                ref_x=rx,
                                size_x_mm=q_w,
                                size_y_mm=q_h,
                                extrude_z_mm=t_cp,
                                rel_placement=storey_pl,
                            )
                        )
        else:
            # ستون H / IPB / HEB: ۲ ورق پیوستگی (چپ و راست جان) در تراز بال بالا و پایین تیر
            w_side = max(35.0, 0.5 * (bf_c - tw_c) - 4.0)
            h_web = max(60.0, d_c - 2.0 * tf_c - 2.0)
            pts_cp = _chamfered_rect_2d(w_side, h_web, clip_mm=12.0)
            for lbl, z_fl in (("Top", z_top_c), ("Bot", z_bot_c)):
                for sgn_lbl, sgn in (("L", 1.0), ("R", -1.0)):
                    parts.append(
                        w.create_plate_polygon(
                            name=f"PZ_ContPL_{jnt.name}_{lbl}_{sgn_lbl}",
                            tag=f"PZ_{jnt.name}_CP{lbl[0]}{sgn_lbl}",
                            mat_key="PZ_STIFF",
                            pts_2d=pts_cp,
                            thickness_mm=t_cp,
                            origin_mm=_pt_col(sgn * (0.5 * tw_c + 0.5 * w_side + 1.0), 0.0, z_fl - 0.5 * t_cp),
                            axis_z=uz,
                            ref_x=rx,
                            pset_kv=(
                                ("Joint", jnt.name),
                                ("Column", col.label),
                                ("Mode", "CONTINUITY_PLATE"),
                                ("Level", lbl),
                                ("Thickness_mm", t_cp),
                            ),
                            rel_placement=storey_pl,
                        )
                    )

    # ------------------------------------------------------------------
    # ۲) ورق‌های مضاعف جان ستون H (Web Doubler Plates با گسترش 150mm بالا و پایین)
    # ------------------------------------------------------------------
    if (not is_box) and t_db >= 4.0:
        ext_mm = 150.0
        h_pz_tot = d_bm + 2.0 * ext_mm
        z_pz_bot = (z_bot_c - ext_mm)
        w_db = max(60.0, d_c - 2.0 * tf_c - 24.0)  # فاصله تمیز از ماهیچه بال‌های ستون
        for sgn_lbl, sgn in (("L", 1.0), ("R", -1.0)):
            # صفحه ورق موازی جان ستون: اکستروژن در راستای Z به طول h_pz_tot
            parts.append(
                w.create_plate_box(
                    name=f"PZ_Doubler_{jnt.name}_{sgn_lbl}",
                    tag=f"PZ_{jnt.name}_DB{sgn_lbl}",
                    mat_key="PZ_STIFF",
                    origin_mm=_pt_col(sgn * (0.5 * tw_c + 0.5 * t_db + 0.5), 0.0, z_pz_bot),
                    axis_z=uz,
                    ref_x=rx,
                    size_x_mm=t_db,
                    size_y_mm=w_db,
                    extrude_z_mm=h_pz_tot,
                    pset_kv=(
                        ("Joint", jnt.name),
                        ("Column", col.label),
                        ("Mode", "WEB_DOUBLER_PLATE"),
                        ("Thickness_mm", t_db),
                        ("Height_mm", round(h_pz_tot, 1)),
                    ),
                    rel_placement=storey_pl,
                )
            )

    if not parts:
        return [], 0

    # گروه‌بندی کل ورق‌های چشمه اتصال این گره در یک IfcElementAssembly
    box_wall_mm = max(
        float(getattr(dx_res, "box_pz_wall_thickness_mm", 0.0) or 0.0) if dx_res else 0.0,
        float(getattr(dy_res, "box_pz_wall_thickness_mm", 0.0) or 0.0) if dy_res else 0.0,
    )
    dcr_max = max(
        float(getattr(dx_res, "pz_dcr", 0.0) or 0.0) if dx_res else 0.0,
        float(getattr(dy_res, "pz_dcr", 0.0) or 0.0) if dy_res else 0.0,
    )
    asm_id = w.create_assembly(
        name=f"PanelZone_{jnt.name}_{col.label}",
        tag=f"PZ_{jnt.name}",
        storey_pl=storey_pl,
        child_ids=parts,
        pset_kv=(
            ("Joint", jnt.name),
            ("Column", f"{col.label} ({col.section_name})"),
            ("Continuity_mm", t_cp),
            ("DoublerEach_mm", t_db),
            ("BoxPZWall_mm", box_wall_mm),
            ("MaxDCR", round(dcr_max, 3)),
        ),
    )
    return [asm_id], len(parts)


def build_all_panel_zones(
    w: IFC4StepWriter,
    snap: StructuralModelSnapshot,
    pz_results: Sequence[Any],
    storey_ids: Dict[str, int],
    storey_pls: Dict[str, int],
    storey_z: Dict[str, float],
    storey_elems: Dict[str, List[int]],
    resolved_columns: Dict[str, ResolvedColumn3D],
    resolved_beams: Dict[str, ResolvedBeam3D],
) -> int:
    """تولید سه‌بعدی چشمه اتصال تمام گره‌های مدل (در طبقات انتخاب‌شده) و بازگشت تعداد کل ورق‌های ایجادشده."""
    total_plates = 0
    for pzr in pz_results or ():
        st = getattr(pzr, "story", "") or ""
        if st not in storey_ids:
            continue
        asm_list, n_pl = build_panel_zone_for_joint(
            w, snap, pzr, storey_pls[st], storey_z[st], resolved_columns, resolved_beams
        )
        if asm_list:
            storey_elems[st].extend(asm_list)
            total_plates += n_pl
    return total_plates
