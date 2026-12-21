# -*- coding: utf-8 -*-
"""
tekla_link/staircase_native.py
فاز ۵ پل زنده Tekla Structures Open API — مدل‌سازی بومی و کارگاهی دستگاه(های) راهپله فولادی (منوی ۹):
  ۱) پشتیبانی کامل از هر ۳ تیپ معماری (یک‌بازویی، دوبازویی برگشتی U، سه‌بازویی دورچشم) و چند دستگاه راهپله هم‌زمان
  ۲) شمشیری‌های Z-شکل واقعی (۳ قطعه افقی-مایل-افقی) با برش فارسی دقیق روی نیم‌ساز زاویه (TSM.CutPlane جهتی) + جوش CJP
  ۳) ورق‌های تقویتی دوطرفه خمیده گوشه شکستگی (Bent Dogleg Kink Plates — ۶رأسی، محصور در ارتفاع خالص جان)
  ۴) تیرهای نیم‌طبقه (Landing Beams — IPE/UPN) با اتصالات دو انتها:
       • حالت متعارف: جفت نبشی جان واقعی DETAIL 1 (2×L60*60*6 دوورقی فلاش + جوش کارگاهی)
       • حالت جداسازی لرزه‌ای پیوست ششم (SLIDING_P6): نشیمن کشویی PL18 + ورق لغزنده تفلون + پیچ لوبیایی M16 (SlottedHoleX=50)
  ۵) تیرک‌های مهار جانبی عرضی در شکستگی‌ها (Kink Tie Beams — IPE140)
  ۶) دال‌های پاگرد طبقه و میانی + دال شیب‌دار رمپ (با برش فارسی تمیز) + سینی فولادی تاشده پله (PolyBeam) + منشورهای مثلثی پله (صفر Z-fighting!)
  ۷) نرده فولادی کامل سمت چشم پله و پاگرد (پایه‌های لوله‌ای + پلاک پایه + دست‌انداز مایل و افقی + ریل میانی)
  ۸) کاملاً ضد تکرار (Idempotent): برچسب SCP_ROLE='TEKLA_P4_STAIR' پیش از بازسازی روی BEAM/CONTOURPLATE/POLYBEAM/BOLT_ARRAY پاکسازی می‌شود.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from bim.geometry_engine import Vec3, beam_local_basis, v_add, v_scale
from design.staircase.models import STAIR_PROFILE_CATALOG
from tekla_link.conn_simple_native import _safe_get_uda_str, _safe_set_uda
from tekla_link.runtime_loader import TeklaRuntimeHandle


@dataclass
class TeklaStaircaseStats:
    staircases_built: int = 0
    story_flights_built: int = 0
    stringer_segments: int = 0
    miter_cuts: int = 0
    landing_beams: int = 0
    plates_and_angles: int = 0
    slabs_and_steps: int = 0
    railing_members: int = 0
    bolts_and_welds: int = 0
    replaced_old: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "staircases_built": self.staircases_built,
            "story_flights_built": self.story_flights_built,
            "stringer_segments": self.stringer_segments,
            "miter_cuts": self.miter_cuts,
            "landing_beams": self.landing_beams,
            "plates_and_angles": self.plates_and_angles,
            "slabs_and_steps": self.slabs_and_steps,
            "railing_members": self.railing_members,
            "bolts_and_welds": self.bolts_and_welds,
            "replaced_old": self.replaced_old,
        }


def _v_norm(v: Vec3) -> Vec3:
    n = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])
    return (v[0] / n, v[1] / n, v[2] / n) if n > 1e-9 else (1.0, 0.0, 0.0)


def _v_cross(a: Vec3, b: Vec3) -> Vec3:
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _v_dot(a: Vec3, b: Vec3) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _stair_tekla_profile(prof_name: str) -> Tuple[str, Dict[str, float]]:
    """نگاشت نام پروفیل راهپله (مثلاً IPE180 یا UNP200) به فرمت کاتالوگ Tekla + ابعاد mm."""
    p = STAIR_PROFILE_CATALOG.get(prof_name, STAIR_PROFILE_CATALOG["IPE180"])
    nm = str(prof_name or "IPE180").upper().strip().replace(" ", "")
    m_u = re.match(r"^(UNP|UPN|UPE)(\d{2,3})$", nm)
    if m_u:
        pfx = "UPE" if m_u.group(1) == "UPE" else "UPN"
        return f"{pfx}{m_u.group(2)}", p
    m_i = re.match(r"^(IPE|HEB|HEA|IPB)(\d{2,3})$", nm)
    if m_i:
        pfx = "HEB" if m_i.group(1) == "IPB" else m_i.group(1)
        return f"{pfx}{m_i.group(2)}", p
    return f"HI{int(round(p['d_mm']))}-{int(round(p['tw_mm']))}-{int(round(p['tf_mm']))}*{int(round(p['bf_mm']))}", p


class _WorldStairFrame:
    """تبدیل مختصات محلی چاه‌پله (u ∈ [0..L], v ∈ [0..W], z_up) به مختصات جهانی Tekla (mm)."""

    def __init__(
        self,
        cx_mm: float,
        cy_mm: float,
        L_mm: float,
        W_mm: float,
        z_bot_world_mm: float,
        rot_deg: float,
        flip_v: bool,
    ) -> None:
        self.cx = cx_mm
        self.cy = cy_mm
        self.L = L_mm
        self.W = W_mm
        self.z0 = z_bot_world_mm
        th = math.radians(rot_deg)
        self.eu: Vec3 = (math.cos(th), math.sin(th), 0.0)
        v_raw: Vec3 = (-math.sin(th), math.cos(th), 0.0)
        self.ev: Vec3 = v_scale(v_raw, -1.0) if flip_v else v_raw
        self.ez: Vec3 = (0.0, 0.0, 1.0)

    def pt(self, u: float, v: float, z_rel: float) -> List[float]:
        du = u - 0.5 * self.L
        dv = v - 0.5 * self.W
        return [
            round(self.cx + self.eu[0] * du + self.ev[0] * dv, 2),
            round(self.cy + self.eu[1] * du + self.ev[1] * dv, 2),
            round(self.z0 + z_rel, 2),
        ]


def _bent_kink_plate_pts_2d(is_low_kink: bool, theta_rad: float, h_half_mm: float, arm_len_mm: float) -> List[Tuple[float, float]]:
    c_th = math.cos(theta_rad)
    s_th = math.sin(theta_rad)
    dx_m = h_half_mm * math.tan(0.5 * theta_rad)
    arm = max(arm_len_mm, dx_m + 35.0)
    if is_low_kink:
        return [
            (-arm, -h_half_mm),
            (dx_m, -h_half_mm),
            (arm * c_th + h_half_mm * s_th, arm * s_th - h_half_mm * c_th),
            (arm * c_th - h_half_mm * s_th, arm * s_th + h_half_mm * c_th),
            (-dx_m, h_half_mm),
            (-arm, h_half_mm),
        ]
    return [
        (-arm * c_th + h_half_mm * s_th, -arm * s_th - h_half_mm * c_th),
        (dx_m, -h_half_mm),
        (arm, -h_half_mm),
        (arm, h_half_mm),
        (-dx_m, h_half_mm),
        (-arm * c_th - h_half_mm * s_th, -arm * s_th + h_half_mm * c_th),
    ]


# ==============================================================================
# ۱) ساخت Payload JSON دقیق راهپله‌ها (مختصات جهانی mm، ضد همپوشانی پله‌های تکراری)
# ==============================================================================
def extract_stairwell_opening_boxes_mm(
    stair_package: Optional[Any] = None,
    stair_packages: Optional[Sequence[Any]] = None,
) -> List[Tuple[float, float, float, float]]:
    """استخراج مستطیل چاه‌پله تمام دستگاه‌های راهپله (در مختصات جهانی mm) جهت برش خودکار از بتن سقف طبقات."""
    boxes: List[Tuple[float, float, float, float]] = []
    pkgs: List[Any] = []
    if stair_packages:
        for it in stair_packages:
            pkg = it.get("package") if isinstance(it, dict) else it
            if pkg is not None:
                pkgs.append(pkg)
    elif stair_package is not None:
        pkgs.append(stair_package)

    for pkg in pkgs:
        ext = getattr(pkg, "extraction", None)
        if ext is not None:
            x0 = float(getattr(ext, "x_min_m", 0.0) or 0.0) * 1000.0
            x1 = float(getattr(ext, "x_max_m", 0.0) or 0.0) * 1000.0
            y0 = float(getattr(ext, "y_min_m", 0.0) or 0.0) * 1000.0
            y1 = float(getattr(ext, "y_max_m", 0.0) or 0.0) * 1000.0
            if x1 > x0 + 500.0 and y1 > y0 + 500.0:
                boxes.append((x0 - 80.0, y0 - 80.0, x1 + 80.0, y1 + 80.0))
                continue
        bx = getattr(pkg, "well_bbox_mm", None)
        if bx and len(bx) == 4:
            boxes.append((float(bx[0]), float(bx[1]), float(bx[2]), float(bx[3])))
    return boxes


def build_staircases_tekla_payload(
    story_elevs_all: Sequence[Tuple[str, float]],
    valid_stories: Sequence[str],
    stair_package: Optional[Any] = None,
    stair_packages: Optional[Sequence[Any]] = None,
) -> List[Dict[str, Any]]:
    """تولید لیست دیکشنری‌های JSON-پاک برای ارسال تمام دستگاه‌های راهپله در طبقات انتخاب‌شده به Tekla."""
    entries: List[Tuple[str, Any, str, str]] = []
    if stair_packages:
        for idx, item in enumerate(stair_packages, 1):
            if isinstance(item, dict):
                pkg = item.get("package")
                if pkg is None:
                    continue
                entries.append((
                    str(item.get("stair_id") or f"STAIR-{idx}"),
                    pkg,
                    str(item.get("story_start") or "ALL"),
                    str(item.get("story_end") or "ALL"),
                ))
            else:
                entries.append((f"STAIR-{idx}", item, "ALL", "ALL"))
    elif stair_package is not None:
        entries.append(("STAIR-1", stair_package, "ALL", "ALL"))

    if not entries:
        return []

    valid_set = set(valid_stories)
    elev_by_name = {s: float(z) for s, z in story_elevs_all}
    prev_z_by_story: Dict[str, float] = {}
    for idx_s, (st_nm, z_top) in enumerate(story_elevs_all):
        if idx_s > 0:
            prev_z_by_story[st_nm] = float(story_elevs_all[idx_s - 1][1])
        else:
            prev_z_by_story[st_nm] = float(z_top) - 3400.0

    # ضدهمپوشانی هوشمند: اگر دو دستگاه پله مختصات چاه‌پله یکسان روی یک طبقه داشتند (مثلاً نسخه کپی P6)، آخرین نسخه جایگزین می‌شود!
    by_slot: Dict[Tuple[int, int, str], Dict[str, Any]] = {}

    for stair_id, pkg, s_start, s_end in entries:
        cfg = getattr(pkg, "config", None)
        arch_ref = getattr(pkg, "architecture", None)
        str_ref = getattr(pkg, "stringer", None)
        lb_ref = getattr(pkg, "landing_beam", None)
        conns_ref = getattr(pkg, "connections", None)
        ext = getattr(pkg, "extraction", None)
        if cfg is None or arch_ref is None or str_ref is None:
            continue

        z_min_allow = elev_by_name.get(s_start, -1e12) if (s_start and s_start.upper() != "ALL") else -1e12
        z_max_allow = elev_by_name.get(s_end, 1e12) if (s_end and s_end.upper() != "ALL") else 1e12
        if z_min_allow > z_max_allow:
            z_min_allow, z_max_allow = z_max_allow, z_min_allow

        L_clear = max(2000.0, float(arch_ref.box_length_clear_m) * 1000.0)
        W_clear = max(1100.0, float(arch_ref.box_width_clear_m) * 1000.0)
        base_rot = 0.0
        if ext is not None and (float(getattr(ext, "x_max_m", 0.0) or 0.0) > float(getattr(ext, "x_min_m", 0.0) or 0.0) + 0.5):
            x0 = float(ext.x_min_m) * 1000.0
            x1 = float(ext.x_max_m) * 1000.0
            y0 = float(ext.y_min_m) * 1000.0
            y1 = float(ext.y_max_m) * 1000.0
            cx_mm = 0.5 * (x0 + x1)
            cy_mm = 0.5 * (y0 + y1)
            if (y1 - y0) > (x1 - x0) + 50.0:
                base_rot = 90.0
        else:
            cx_mm = 0.5 * L_clear
            cy_mm = 0.5 * W_clear

        total_rot_deg = (base_rot + float(getattr(cfg, "rotation_deg", 0) or 0)) % 360.0
        flip_v = bool(getattr(cfg, "flip_direction", False))

        type_by_story: Dict[str, Any] = {}
        for tg in getattr(pkg, "story_types", None) or ():
            for s_nm in getattr(tg, "stories", None) or ():
                type_by_story[s_nm] = tg

        for st_nm, z_top_mm in story_elevs_all:
            if st_nm not in valid_set:
                continue
            if z_top_mm < z_min_allow - 5.0 or z_top_mm > z_max_allow + 5.0:
                continue

            tg = type_by_story.get(st_nm)
            arch = getattr(tg, "architecture", None) or arch_ref
            str_res = getattr(tg, "stringer", None) or str_ref
            lb_res = getattr(tg, "landing_beam", None) or lb_ref
            conns = getattr(tg, "connections", None) or conns_ref

            z_bot_mm = prev_z_by_story.get(st_nm, z_top_mm - float(arch.story_height_m) * 1000.0)
            H_mm = max(2200.0, z_top_mm - z_bot_mm)

            str_tk_prof, str_dims = _stair_tekla_profile(str_res.profile_name)
            lb_name = lb_res.profile_name if lb_res else "IPE200"
            lb_tk_prof, lb_dims = _stair_tekla_profile(lb_name)

            d1_conn = getattr(conns, "detail1_double_angle", None) if conns else None
            lb_conn = (getattr(conns, "landing_beam_end_conn", None) or d1_conn) if conns else None
            kink_pl = getattr(str_res, "kink_plate", None)

            deck_sys = (getattr(cfg, "deck_system", "METAL_DECK") or "METAL_DECK").upper()
            is_light = (deck_sys == "LIGHT_STEEL")
            land_t_mm = 20.0 if is_light else (145.0 if deck_sys == "METAL_DECK" else 110.0)
            is_sliding_p6 = bool(getattr(cfg, "seismic_isolation_p6", False))
            gap_p6_mm = max(30.0, float(getattr(arch, "seismic_gap_p6_mm", 40.0) or 40.0)) if is_sliding_p6 else 0.0

            n_flights = int(getattr(arch, "n_flights", 2) or 2)
            nf1 = int(getattr(arch, "n_risers_f1", 0) or getattr(arch, "n_risers_per_flight", 9) or 9)
            nf2 = int(getattr(arch, "n_risers_f2", 0) or getattr(arch, "n_risers_per_flight", 9) or 9)
            nf3 = int(getattr(arch, "n_risers_f3", 0) or 0)

            slot_key = (int(round(cx_mm / 300.0)), int(round(cy_mm / 300.0)), st_nm)
            by_slot[slot_key] = {
                "stair_id": stair_id,
                "story": st_nm,
                "layout": str(getattr(arch, "stair_layout", "TWO_FLIGHT") or "TWO_FLIGHT").upper(),
                "n_flights": n_flights,
                "cx_mm": round(cx_mm, 1),
                "cy_mm": round(cy_mm, 1),
                "L_clear_mm": round(L_clear, 1),
                "W_clear_mm": round(W_clear, 1),
                "z_bot_mm": round(z_bot_mm, 1),
                "z_top_mm": round(z_top_mm, 1),
                "H_mm": round(H_mm, 1),
                "rot_deg": round(total_rot_deg, 2),
                "flip_v": flip_v,
                "flight_width_mm": round(max(900.0, float(arch.flight_width_m) * 1000.0), 1),
                "landing_floor_len_mm": round(max(0.0, float(arch.landing_floor_len_m) * 1000.0), 1),
                "ramp_horiz_len_mm": round(max(900.0, float(arch.ramp_horiz_len_m) * 1000.0), 1),
                "h_riser_mm": round(float(arch.riser_h_cm) * 10.0, 1),
                "b_tread_mm": round(float(arch.tread_b_cm) * 10.0, 1),
                "nf1": nf1,
                "nf2": nf2,
                "nf3": nf3,
                "n_stringers": max(2, int(getattr(cfg, "stringers_per_flight", 2) or 2)),
                "floor_landing_with_slab": bool(getattr(cfg, "floor_landing_built_with_slab", False)),
                "deck_system": deck_sys,
                "is_light_steel": is_light,
                "land_t_mm": round(land_t_mm, 1),
                "is_sliding_p6": is_sliding_p6,
                "gap_p6_mm": round(gap_p6_mm, 1),
                "has_kink_brace": bool(getattr(cfg, "lateral_bracing_at_kinks", False) or getattr(str_res, "lateral_bracing_recommended", False)),
                "stringer_profile": str_tk_prof,
                "stringer_dims": {k: round(float(v), 2) for k, v in str_dims.items() if isinstance(v, (int, float))},
                "landing_beam_profile": lb_tk_prof,
                "landing_beam_dims": {k: round(float(v), 2) for k, v in lb_dims.items() if isinstance(v, (int, float))},
                "kink_plate_t_mm": round(max(8.0, float(getattr(kink_pl, "plate_thickness_mm", 8.0) or 8.0)), 1),
                "kink_plate_len_mm": round(float(getattr(kink_pl, "plate_length_mm", 1.3 * str_dims["d_mm"]) or (1.3 * str_dims["d_mm"])), 1),
                "d1_leg_mm": round(max(50.0, float(getattr(d1_conn, "angle_leg_mm", 60.0) or 60.0)), 1),
                "d1_t_mm": round(max(6.0, float(getattr(d1_conn, "angle_thick_mm", 6.0) or 6.0)), 1),
                "d1_len_mm": round(max(80.0, float(getattr(d1_conn, "angle_length_mm", 120.0) or 120.0)), 1),
                "lb_leg_mm": round(max(50.0, float(getattr(lb_conn, "angle_leg_mm", 60.0) or 60.0)), 1),
                "lb_t_mm": round(max(6.0, float(getattr(lb_conn, "angle_thick_mm", 6.0) or 6.0)), 1),
                "lb_len_mm": round(max(80.0, float(getattr(lb_conn, "angle_length_mm", 120.0) or 120.0)), 1),
            }

    return list(by_slot.values())


# ==============================================================================
# ۲) پاکسازی ضد تکرار + کاوشگر زنده Tekla + سازنده بومی سه‌بعدی راهپله
# ==============================================================================
def cleanup_previous_staircase_objects(rt: TeklaRuntimeHandle, story_filter: str = "ALL") -> int:
    """پاکسازی تمام اجزای راهپله قبلی (BEAM / CONTOURPLATE / POLYBEAM / BOLT_ARRAY با SCP_ROLE='TEKLA_P4_STAIR')."""
    TSM = rt.TSM
    sf = (story_filter or "ALL").strip().upper()
    removed = 0
    sel = rt.model.GetModelObjectSelector()
    to_delete: List[Any] = []

    for attr in ("BOLT_ARRAY", "CONTOURPLATE", "POLYBEAM", "BEAM"):
        et = getattr(TSM.ModelObject.ModelObjectEnum, attr, None)
        if et is None:
            continue
        try:
            en = sel.GetAllObjectsWithType(et)
            while en.MoveNext():
                obj = en.Current
                if obj is None:
                    continue
                if _safe_get_uda_str(obj, "SCP_ROLE") != "TEKLA_P4_STAIR":
                    continue
                if sf != "ALL":
                    st_u = _safe_get_uda_str(obj, "SCP_STORY").upper()
                    if st_u and st_u != sf:
                        continue
                to_delete.append(obj)
        except Exception:
            pass

    for obj in to_delete:
        try:
            if obj.Delete():
                removed += 1
        except Exception:
            pass
    return removed


def _probe_stair_concrete_and_pan(rt: TeklaRuntimeHandle) -> Tuple[str, str, bool, bool, str, bool]:
    """
    کاوش زنده در پنجره باز Tekla برای راهپله:
      (conc_pfx, conc_mat, thick_tri_ok, use_poly_pan, pan_rot_nm, pan_w_first)
    """
    TSM, TSG = rt.TSM, rt.TSG
    conc_pfx, conc_mat = "PL", "S235JR"
    for pfx in ("", "PL"):
        found = False
        for mat in ("C25/30", "C30/37", "C20/25", "C30", "C25", "3000", "Concrete_Undefined", "CONCRETE", "S235JR"):
            try:
                pl = TSM.ContourPlate()
                pl.Name = "_SCP_ST_PROBE"
                pl.Profile.ProfileString = f"{pfx}120"
                pl.Material.MaterialString = mat
                pl.Class = "1"
                if mat != "S235JR":
                    try:
                        pl.CastUnitType = TSM.Part.CastUnitTypeEnum.CAST_IN_PLACE
                    except Exception:
                        pass
                for px, py in ((0.0, 0.0), (400.0, 0.0), (400.0, 400.0), (0.0, 400.0)):
                    pl.AddContourPoint(TSM.ContourPoint(TSG.Point(px, py, 0.0), None))
                if pl.Insert():
                    try:
                        pl.Delete()
                    except Exception:
                        pass
                    conc_pfx, conc_mat, found = pfx, mat, True
                    break
            except Exception:
                continue
        if found:
            break

    # تست ساخت منشور مثلثی پله با ضخامت 1200mm (عرض رمپ)
    thick_tri_ok = False
    try:
        tp = TSM.ContourPlate()
        tp.Name = "_SCP_ST_TRIPROBE"
        tp.Profile.ProfileString = f"{conc_pfx}1200"
        tp.Material.MaterialString = conc_mat
        tp.Class = "1"
        for px, pz in ((0.0, 0.0), (300.0, 175.0), (0.0, 175.0)):
            tp.AddContourPoint(TSM.ContourPoint(TSG.Point(px, 0.0, pz), None))
        if tp.Insert():
            thick_tri_ok = True
            try:
                tp.Delete()
            except Exception:
                pass
    except Exception:
        thick_tri_ok = False

    # تست جهت PolyBeam برای سینی فولادی پله (PL4*1000)
    use_pan = hasattr(TSM, "PolyBeam")
    pan_rot, pan_wf = "TOP", False
    if use_pan:
        pts_p = [(0.0, 0.0, 0.0), (0.0, 0.0, 175.0), (0.0, 300.0, 175.0), (0.0, 300.0, 350.0)]
        for wf in (False, True):
            prof = "PL1000*4" if wf else "PL4*1000"
            for rnm in ("TOP", "FRONT"):
                try:
                    pb = TSM.PolyBeam()
                    pb.Name = "_SCP_ST_PANPROBE"
                    pb.Profile.ProfileString = prof
                    pb.Material.MaterialString = "S235JR"
                    pb.Class = "5"
                    pb.Position.Plane = TSM.Position.PlaneEnum.MIDDLE
                    pb.Position.Depth = TSM.Position.DepthEnum.MIDDLE
                    pb.Position.Rotation = getattr(TSM.Position.RotationEnum, rnm)
                    for px, py, pz in pts_p:
                        pb.AddContourPoint(TSM.ContourPoint(TSG.Point(px, py, pz), None))
                    if not pb.Insert():
                        continue
                    ok_o = False
                    try:
                        sol = pb.GetSolid()
                        if sol is not None and sol.MaximumPoint is not None and sol.MinimumPoint is not None:
                            dx = abs(float(sol.MaximumPoint.X) - float(sol.MinimumPoint.X))
                            if dx >= 750.0:
                                ok_o = True
                    except Exception:
                        if not wf and rnm == "TOP":
                            ok_o = True
                    try:
                        pb.Delete()
                    except Exception:
                        pass
                    if ok_o:
                        pan_rot, pan_wf = rnm, wf
                        break
                except Exception:
                    continue
            else:
                continue
            break

    return conc_pfx, conc_mat, thick_tri_ok, use_pan, pan_rot, pan_wf


class _StairNativeBuilder:
    def __init__(
        self,
        rt: TeklaRuntimeHandle,
        stats: TeklaStaircaseStats,
        conc_pfx: str,
        conc_mat: str,
        thick_tri_ok: bool,
        use_pan: bool,
        pan_rot: str,
        pan_wf: bool,
    ) -> None:
        self.rt = rt
        self.TSM = rt.TSM
        self.TSG = rt.TSG
        self.stats = stats
        self.conc_pfx = conc_pfx
        self.conc_mat = conc_mat
        self.thick_tri_ok = thick_tri_ok
        self.use_pan = use_pan
        self.pan_rot = pan_rot
        self.pan_wf = pan_wf

    def _pt3(self, v: Sequence[float]) -> Any:
        return self.TSG.Point(float(v[0]), float(v[1]), float(v[2]))

    def _vec3(self, v: Sequence[float]) -> Any:
        return self.TSG.Vector(float(v[0]), float(v[1]), float(v[2]))

    def add_beam(
        self,
        name: str,
        profiles: Sequence[str],
        p1: Sequence[float],
        p2: Sequence[float],
        is_conc: bool,
        story: str,
        sub_role: str,
        part_class: str = "6",
        asm_prefix: str = "ST",
    ) -> Optional[Any]:
        L = math.sqrt((p2[0] - p1[0]) ** 2 + (p2[1] - p1[1]) ** 2 + (p2[2] - p1[2]) ** 2)
        if L < 20.0:
            return None
        mat_use = self.conc_mat if is_conc else "S235JR"
        for prf in profiles:
            try:
                bm = self.TSM.Beam(self._pt3(p1), self._pt3(p2))
                bm.Name = name
                bm.Profile.ProfileString = prf
                bm.Material.MaterialString = mat_use
                bm.Class = str(part_class)
                bm.AssemblyNumber.Prefix = asm_prefix
                bm.PartNumber.Prefix = asm_prefix.lower()
                bm.Position.Plane = self.TSM.Position.PlaneEnum.MIDDLE
                bm.Position.Depth = self.TSM.Position.DepthEnum.MIDDLE
                bm.Position.Rotation = self.TSM.Position.RotationEnum.TOP
                if is_conc and mat_use != "S235JR":
                    try:
                        bm.CastUnitType = self.TSM.Part.CastUnitTypeEnum.CAST_IN_PLACE
                    except Exception:
                        pass
                if bm.Insert():
                    _safe_set_uda(bm, "SCP_ROLE", "TEKLA_P4_STAIR")
                    _safe_set_uda(bm, "SCP_SUBROLE", sub_role)
                    _safe_set_uda(bm, "SCP_STORY", story)
                    return bm
            except Exception:
                continue
        return None

    def add_plate(
        self,
        name: str,
        t_mm: float,
        pts_world: Sequence[Sequence[float]],
        is_conc: bool,
        story: str,
        sub_role: str,
        part_class: str = "5",
    ) -> Optional[Any]:
        if len(pts_world) < 3:
            return None
        t_int = int(round(max(3.0, float(t_mm))))
        mat_use = self.conc_mat if is_conc else "S235JR"
        profs = [f"{self.conc_pfx}{t_int}", f"PL{t_int}"] if is_conc else [f"PL{t_int}"]
        for prf in profs:
            try:
                pl = self.TSM.ContourPlate()
                pl.Name = name
                pl.Profile.ProfileString = prf
                pl.Material.MaterialString = mat_use
                pl.Class = str(part_class)
                pl.AssemblyNumber.Prefix = "SL" if is_conc else "SP"
                pl.PartNumber.Prefix = "sl" if is_conc else "sp"
                pl.Position.Depth = self.TSM.Position.DepthEnum.MIDDLE
                if is_conc and mat_use != "S235JR":
                    try:
                        pl.CastUnitType = self.TSM.Part.CastUnitTypeEnum.CAST_IN_PLACE
                    except Exception:
                        pass
                for p in pts_world:
                    pl.AddContourPoint(self.TSM.ContourPoint(self._pt3(p), None))
                if pl.Insert():
                    _safe_set_uda(pl, "SCP_ROLE", "TEKLA_P4_STAIR")
                    _safe_set_uda(pl, "SCP_SUBROLE", sub_role)
                    _safe_set_uda(pl, "SCP_STORY", story)
                    return pl
            except Exception:
                continue
        return None

    def add_polybeam(
        self,
        name: str,
        prof: str,
        pts_world: Sequence[Sequence[float]],
        rot_nm: str,
        story: str,
        sub_role: str,
        part_class: str = "5",
        bend_r: float = 4.0,
    ) -> Optional[Any]:
        if len(pts_world) < 2 or not hasattr(self.TSM, "PolyBeam"):
            return None
        try:
            pb = self.TSM.PolyBeam()
            pb.Name = name
            pb.Profile.ProfileString = prof
            pb.Material.MaterialString = "S235JR"
            pb.Class = str(part_class)
            pb.AssemblyNumber.Prefix = "SP"
            pb.PartNumber.Prefix = "sp"
            pb.Position.Plane = self.TSM.Position.PlaneEnum.MIDDLE
            pb.Position.Depth = self.TSM.Position.DepthEnum.MIDDLE
            pb.Position.Rotation = getattr(self.TSM.Position.RotationEnum, rot_nm, self.TSM.Position.RotationEnum.TOP)
            ch_r = None
            if bend_r > 0.5:
                try:
                    ch_r = self.TSM.Chamfer(float(bend_r), 0.0, self.TSM.Chamfer.ChamferTypeEnum.CHAMFER_ROUNDING)
                except Exception:
                    ch_r = None
            n_p = len(pts_world)
            for k_p, pt in enumerate(pts_world):
                pb.AddContourPoint(self.TSM.ContourPoint(self._pt3(pt), ch_r if (ch_r and 0 < k_p < n_p - 1) else None))
            if pb.Insert():
                _safe_set_uda(pb, "SCP_ROLE", "TEKLA_P4_STAIR")
                _safe_set_uda(pb, "SCP_SUBROLE", sub_role)
                _safe_set_uda(pb, "SCP_STORY", story)
                return pb
        except Exception:
            pass
        return None

    def add_cut_plane(
        self,
        father_obj: Any,
        origin_world: Sequence[float],
        tangent_a: Vec3,
        tangent_b: Vec3,
        desired_cut_normal: Vec3,
        story: str,
    ) -> bool:
        """برش فارسی جهتی (TSM.CutPlane) با تضمین ۱۰۰٪ جهت نرمال به سمت قسمت اضافی جهت حذف!"""
        if father_obj is None:
            return False
        cut_cls = getattr(self.TSM, "CutPlane", None) or getattr(self.TSM, "Fitting", None)
        if cut_cls is None:
            return False
        try:
            ta = _v_norm(tangent_a)
            tb = _v_norm(tangent_b)
            n_cur = _v_cross(ta, tb)
            if _v_dot(n_cur, desired_cut_normal) < 0.0:
                ax_v, ay_v = tb, ta
            else:
                ax_v, ay_v = ta, tb
            cp = cut_cls()
            cp.Father = father_obj
            cp.Plane = self.TSM.Plane()
            cp.Plane.Origin = self._pt3(origin_world)
            cp.Plane.AxisX = self._vec3(ax_v)
            cp.Plane.AxisY = self._vec3(ay_v)
            if cp.Insert():
                _safe_set_uda(cp, "SCP_ROLE", "TEKLA_P4_STAIR")
                _safe_set_uda(cp, "SCP_SUBROLE", "MITER_CUT")
                _safe_set_uda(cp, "SCP_STORY", story)
                self.stats.miter_cuts += 1
                return True
        except Exception:
            pass
        return False

    def add_weld(self, main_obj: Any, sec_obj: Any, aw_mm: float = 5.0, shop_weld: bool = True, is_cjp: bool = False) -> bool:
        if main_obj is None or sec_obj is None:
            return False
        try:
            w = self.TSM.Weld()
            w.MainObject = main_obj
            w.SecondaryObject = sec_obj
            sz = max(4.0, round(float(aw_mm or 5.0), 1))
            w.SizeAbove = sz
            w.SizeBelow = sz
            w.ShopWeld = bool(shop_weld)
            w.AroundWeld = True
            try:
                wt = (
                    self.TSM.BaseWeld.WeldTypeEnum.WELD_TYPE_BEVEL_GROOVE_SINGLE_BEVEL_BUTT
                    if is_cjp else self.TSM.BaseWeld.WeldTypeEnum.WELD_TYPE_FILLET
                )
                w.TypeAbove = wt
                w.TypeBelow = wt
            except Exception:
                pass
            if w.Insert():
                self.stats.bolts_and_welds += 1
                return True
        except Exception:
            pass
        return False

    def add_double_angle_end(
        self,
        name_pfx: str,
        host_obj: Any,
        p_face: Sequence[float],
        u_in: Vec3,
        vx_w: Vec3,
        vy_up: Vec3,
        tw_mm: float,
        leg_mm: float,
        t_a: float,
        L_a: float,
        story: str,
    ) -> None:
        """ساخت جفت نبشی جان واقعی DETAIL 1 (۲ ورق فلاش در هر نبشی — صفر خطای RotationOffset!)."""
        u_n = _v_norm(u_in)
        vx_n = _v_norm(vx_w)
        vy_n = _v_norm(vy_up)
        pf = (float(p_face[0]), float(p_face[1]), float(p_face[2]))

        for s_lbl, sgn in (("L", 1.0), ("R", -1.0)):
            d_out = v_scale(vx_n, sgn)
            p_c0 = v_add(v_add(pf, v_scale(d_out, 0.5 * tw_mm)), v_scale(vy_n, -0.5 * L_a))
            p_c1 = v_add(v_add(pf, v_scale(d_out, 0.5 * tw_mm)), v_scale(vy_n, +0.5 * L_a))

            # ساق ۱ روی جان شمشیری/تیر
            off1 = v_scale(d_out, 0.5 * t_a)
            pts1 = [
                v_add(p_c0, off1),
                v_add(v_add(p_c0, off1), v_scale(u_n, leg_mm)),
                v_add(v_add(p_c1, off1), v_scale(u_n, leg_mm)),
                v_add(p_c1, off1),
            ]
            l1 = self.add_plate(f"{name_pfx}_{s_lbl}1", t_a, pts1, False, story, "STAIR_2L", part_class="11")

            # ساق ۲ روی تکیه‌گاه
            off2 = v_scale(u_n, 0.5 * t_a)
            pts2 = [
                v_add(v_add(p_c0, off2), v_scale(d_out, t_a)),
                v_add(v_add(p_c0, off2), v_scale(d_out, leg_mm)),
                v_add(v_add(p_c1, off2), v_scale(d_out, leg_mm)),
                v_add(v_add(p_c1, off2), v_scale(d_out, t_a)),
            ]
            l2 = self.add_plate(f"{name_pfx}_{s_lbl}2", t_a, pts2, False, story, "STAIR_2L", part_class="11")
            if l1 is not None:
                self.stats.plates_and_angles += 1
                if host_obj is not None:
                    self.add_weld(host_obj, l1, max(4.0, t_a - 1.0), shop_weld=True)
                if l2 is not None:
                    self.stats.plates_and_angles += 1
                    self.add_weld(l1, l2, max(4.0, t_a), shop_weld=True)

    def add_p6_slotted_bolt(
        self,
        beam_obj: Any,
        seat_obj: Any,
        center_pt: Sequence[float],
        u_slot: Vec3,
        vx_w: Vec3,
        story: str,
    ) -> None:
        """پیچ M16 با سوراخ لوبیایی ۵۰mm (جداسازی لرزه‌ای پیوست ششم استاندارد ۲۸۰۰)."""
        if beam_obj is None or seat_obj is None or not hasattr(self.TSM, "BoltArray"):
            return
        try:
            u_n = _v_norm(u_slot)
            c = (float(center_pt[0]), float(center_pt[1]), float(center_pt[2]))
            p1 = v_add(c, v_scale(u_n, -30.0))
            p2 = v_add(c, v_scale(u_n, +30.0))
            ba = self.TSM.BoltArray()
            ba.PartToBeBolted = beam_obj
            ba.PartToBoltTo = seat_obj
            ba.FirstPosition = self._pt3(p1)
            ba.SecondPosition = self._pt3(p2)
            ba.BoltSize = 16.0
            ba.BoltStandard = "8.8XOX"
            try:
                ba.BoltType = self.TSM.BoltGroup.BoltTypeEnum.BOLT_TYPE_SITE
            except Exception:
                pass
            try:
                ba.SlottedHoleX = 50.0
                ba.SlottedHoleY = 0.0
                ba.Hole1 = True
            except Exception:
                pass
            ba.Position.Plane = self.TSM.Position.PlaneEnum.MIDDLE
            ba.Position.Depth = self.TSM.Position.DepthEnum.MIDDLE
            ba.Position.Rotation = self.TSM.Position.RotationEnum.TOP
            ba.AddBoltDistX(0.0)
            ba.AddBoltDistY(0.0)
            try:
                ba.StartPointOffset.Dx = 30.0
            except Exception:
                pass
            if ba.Insert():
                _safe_set_uda(ba, "SCP_ROLE", "TEKLA_P4_STAIR")
                _safe_set_uda(ba, "SCP_SUBROLE", "P6_SLOTTED_BOLT")
                _safe_set_uda(ba, "SCP_STORY", story)
                self.stats.bolts_and_welds += 1
        except Exception:
            pass


def _build_flight_native(
    b: _StairNativeBuilder,
    frame: _WorldStairFrame,
    st_item: Dict[str, Any],
    flight_idx: int,
    u_low_sup: float,
    u_low_kink: float,
    u_up_kink: float,
    u_up_sup: float,
    v_center: float,
    width_mm: float,
    z_low_top: float,
    z_up_top: float,
    n_risers: int,
    rail_v_sign: float,
) -> None:
    """ساخت یک رمپ کامل در Tekla: شمشیری Z فارسی‌بُر + ورق‌های گوشه خمیده + 2L + دال رمپ + سینی پله + منشور پله + نرده."""
    sid = st_item["stair_id"]
    story = st_item["story"]
    str_prof = st_item["stringer_profile"]
    sd = st_item["stringer_dims"]
    d_s, bf_s, tw_s, tf_s = sd["d_mm"], sd["bf_mm"], sd["tw_mm"], sd["tf_mm"]
    land_t_mm = float(st_item["land_t_mm"])
    is_light = bool(st_item["is_light_steel"])
    n_str = int(st_item["n_stringers"])

    du_ramp = u_up_kink - u_low_kink
    du_dir = 1.0 if du_ramp >= 0.0 else -1.0
    dz_ramp = max(100.0, z_up_top - z_low_top)
    theta_rad = math.atan2(dz_ramp, max(100.0, abs(du_ramp)))
    tan_half = math.tan(0.5 * theta_rad)
    miter_ext = 0.5 * d_s * tan_half + 18.0

    z_str_low = z_low_top - land_t_mm - 0.5 * d_s
    z_str_up = z_up_top - land_t_mm - 0.5 * d_s

    inset = max(65.0, 0.72 * bf_s)
    if n_str <= 2:
        v_offs = [v_center - 0.5 * width_mm + inset, v_center + 0.5 * width_mm - inset]
    else:
        v_offs = [v_center - 0.5 * width_mm + inset, v_center, v_center + 0.5 * width_mm - inset]

    kp_t = float(st_item["kink_plate_t_mm"])
    kp_h_half = max(30.0, 0.5 * d_s - tf_s - 4.0)
    kp_arm = max(85.0, min(160.0, 0.55 * float(st_item["kink_plate_len_mm"])))
    leg_d1 = float(st_item["d1_leg_mm"])
    ta_d1 = float(st_item["d1_t_mm"])
    la_d1 = min(d_s - 2.0 * tf_s - 12.0, float(st_item["d1_len_mm"]))

    has_low_h = abs(u_low_kink - u_low_sup) > 65.0
    has_up_h = abs(u_up_sup - u_up_kink) > 65.0

    # بردارهای پایه صفحه رمپ و نیم‌ساز فارسی
    eu_fl: Vec3 = v_scale(frame.eu, du_dir)
    ez: Vec3 = (0.0, 0.0, 1.0)
    n_web_rh: Vec3 = (eu_fl[1], -eu_fl[0], 0.0)  # eu_fl × ez
    t_bis: Vec3 = _v_norm(v_add(v_scale(eu_fl, -math.sin(0.5 * theta_rad)), v_scale(ez, math.cos(0.5 * theta_rad))))
    n_bis_fwd: Vec3 = _v_norm(v_add(v_scale(eu_fl, math.cos(0.5 * theta_rad)), v_scale(ez, math.sin(0.5 * theta_rad))))

    pts_kp_low_2d = _bent_kink_plate_pts_2d(True, theta_rad, kp_h_half, kp_arm)
    pts_kp_up_2d = _bent_kink_plate_pts_2d(False, theta_rad, kp_h_half, kp_arm)

    # ── ۱) ساخت شمشیری‌های Z-شکل با برش فارسی TSM.CutPlane + ورق گوشه خمیده + 2L انتها ──
    str_ramp_objs: List[Any] = []
    for s_idx, v_s in enumerate(v_offs, start=1):
        p_lsup = tuple(frame.pt(u_low_sup, v_s, z_str_low))
        p_lk = tuple(frame.pt(u_low_kink, v_s, z_str_low))
        p_uk = tuple(frame.pt(u_up_kink, v_s, z_str_up))
        p_usup = tuple(frame.pt(u_up_sup, v_s, z_str_up))
        u_ramp, vx_r, vy_r, _ = beam_local_basis(p_lk, p_uk)

        low_obj = None
        if has_low_h:
            p_lk_ext = v_add(p_lk, v_scale(eu_fl, miter_ext))
            low_obj = b.add_beam(f"STR_{sid}_F{flight_idx}S{s_idx}_LOW", (str_prof,), p_lsup, p_lk_ext, False, story, "STAIR_STRINGER", part_class="6")
            if low_obj is not None:
                b.stats.stringer_segments += 1
                b.add_cut_plane(low_obj, p_lk, n_web_rh, t_bis, n_bis_fwd, story)

        p_r0 = v_add(p_lk, v_scale(u_ramp, -miter_ext)) if has_low_h else p_lk
        p_r1 = v_add(p_uk, v_scale(u_ramp, +miter_ext)) if has_up_h else p_uk
        ramp_obj = b.add_beam(f"STR_{sid}_F{flight_idx}S{s_idx}_RAMP", (str_prof,), p_r0, p_r1, False, story, "STAIR_STRINGER", part_class="6")
        if ramp_obj is not None:
            b.stats.stringer_segments += 1
            str_ramp_objs.append(ramp_obj)
            if has_low_h:
                b.add_cut_plane(ramp_obj, p_lk, n_web_rh, t_bis, v_scale(n_bis_fwd, -1.0), story)
                if low_obj is not None:
                    b.add_weld(low_obj, ramp_obj, max(6.0, tf_s), shop_weld=True, is_cjp=True)
            if has_up_h:
                b.add_cut_plane(ramp_obj, p_uk, n_web_rh, t_bis, n_bis_fwd, story)

        up_obj = None
        if has_up_h:
            p_uk_ext = v_add(p_uk, v_scale(eu_fl, -miter_ext))
            up_obj = b.add_beam(f"STR_{sid}_F{flight_idx}S{s_idx}_UP", (str_prof,), p_uk_ext, p_usup, False, story, "STAIR_STRINGER", part_class="6")
            if up_obj is not None:
                b.stats.stringer_segments += 1
                b.add_cut_plane(up_obj, p_uk, n_web_rh, t_bis, v_scale(n_bis_fwd, -1.0), story)
                if ramp_obj is not None:
                    b.add_weld(ramp_obj, up_obj, max(6.0, tf_s), shop_weld=True, is_cjp=True)

        # ورق‌های تقویتی دوطرفه خمیده (Bent Dogleg Kink Plates — ۶ رأسی دقیق فلاش روی دو وجه جان)
        for k_lbl, p_k, pts_2d, cond, host_k in (
            ("L", p_lk, pts_kp_low_2d, has_low_h, low_obj or ramp_obj),
            ("U", p_uk, pts_kp_up_2d, has_up_h, up_obj or ramp_obj),
        ):
            if not cond:
                continue
            for s_lbl, sgn in (("A", 1.0), ("B", -1.0)):
                off_n = sgn * (0.5 * tw_s + 0.5 * kp_t)
                pts_w = [
                    [
                        round(p_k[0] + eu_fl[0] * px + n_web_rh[0] * off_n, 2),
                        round(p_k[1] + eu_fl[1] * px + n_web_rh[1] * off_n, 2),
                        round(p_k[2] + py, 2),
                    ]
                    for px, py in pts_2d
                ]
                kp_obj = b.add_plate(f"KINKPL_{sid}_F{flight_idx}S{s_idx}_{k_lbl}{s_lbl}", kp_t, pts_w, False, story, "STAIR_KINKPL", part_class="5")
                if kp_obj is not None:
                    b.stats.plates_and_angles += 1
                    if host_k is not None:
                        b.add_weld(host_k, kp_obj, max(5.0, kp_t - 2.0), shop_weld=True)

        # اتصالات جفت نبشی DETAIL 1 در دو انتهای شمشیری
        p_s0, p_s1 = (p_lsup, p_lk) if has_low_h else (p_lk, p_uk)
        u0, vx0, vy0, _ = beam_local_basis(p_s0, p_s1)
        b.add_double_angle_end(f"D1_{sid}_F{flight_idx}S{s_idx}I", low_obj or ramp_obj, p_s0, u0, vx0, vy0, tw_s, leg_d1, ta_d1, la_d1, story)

        p_e0, p_e1 = (p_uk, p_usup) if has_up_h else (p_lk, p_uk)
        u1, vx1, vy1, _ = beam_local_basis(p_e1, p_e0)
        b.add_double_angle_end(f"D1_{sid}_F{flight_idx}S{s_idx}J", up_obj or ramp_obj, p_e1, u1, vx1, vy1, tw_s, leg_d1, ta_d1, la_d1, story)

    # ── ۲) تیرک‌های مهار جانبی عرضی در دو شکستگی (Kink Tie Beams — IPE140) ──
    if st_item.get("has_kink_brace") and len(v_offs) >= 2:
        for k_lbl, uk_mm, zk_mm in (("LOW", u_low_kink, z_str_low), ("UP", u_up_kink, z_str_up)):
            pa_t = frame.pt(uk_mm, v_offs[0] + 0.5 * tw_s, zk_mm)
            pb_t = frame.pt(uk_mm, v_offs[-1] - 0.5 * tw_s, zk_mm)
            t_obj = b.add_beam(f"KINKTIE_{sid}_F{flight_idx}_{k_lbl}", ("IPE140", "IPE120"), pa_t, pb_t, False, story, "STAIR_TIE", part_class="8")
            if t_obj is not None:
                b.stats.stringer_segments += 1
                if str_ramp_objs:
                    b.add_weld(str_ramp_objs[0], t_obj, 5.0, shop_weld=True)

    # ── ۳) دال شیب‌دار رمپ + سینی فولادی تاشده پله (PolyBeam) + پله‌های مثلثی بدون Z-Fighting ──
    n_steps = max(2, min(22, int(n_risers)))
    step_tread = abs(du_ramp) / float(n_steps)
    step_h = dz_ramp / float(n_steps)

    if is_light:
        # پله فولادی سبک: کف‌پله‌های ورق عاج‌دار PL12 + پیشانی PL6 + نبشی نشیمن L40 روی شمشیری‌ها
        for k in range(n_steps):
            u_k0 = u_low_kink + du_dir * (k * step_tread)
            u_k1 = u_low_kink + du_dir * ((k + 1) * step_tread + 15.0)
            z_tk = z_low_top + (k + 1) * step_h
            tread_pts = [
                frame.pt(u_k0, v_center - 0.5 * width_mm, z_tk - 6.0),
                frame.pt(u_k1, v_center - 0.5 * width_mm, z_tk - 6.0),
                frame.pt(u_k1, v_center + 0.5 * width_mm, z_tk - 6.0),
                frame.pt(u_k0, v_center + 0.5 * width_mm, z_tk - 6.0),
            ]
            if b.add_plate(f"TREAD_{sid}_F{flight_idx}_{k+1}", 12.0, tread_pts, False, story, "STAIR_STEP", part_class="7") is not None:
                b.stats.slabs_and_steps += 1
            riser_pts = [
                frame.pt(u_k0, v_center - 0.5 * width_mm, z_tk - step_h),
                frame.pt(u_k0, v_center + 0.5 * width_mm, z_tk - step_h),
                frame.pt(u_k0, v_center + 0.5 * width_mm, z_tk - 12.0),
                frame.pt(u_k0, v_center - 0.5 * width_mm, z_tk - 12.0),
            ]
            if b.add_plate(f"RISER_{sid}_F{flight_idx}_{k+1}", 6.0, riser_pts, False, story, "STAIR_STEP", part_class="7") is not None:
                b.stats.slabs_and_steps += 1
    else:
        # الف) دال شیب‌دار رمپ (Waist Slab) دقیقاً زیر پله‌ها و مماس روی بال فوقانی شمشیری‌ها
        waist_t = max(70.0, land_t_mm * math.cos(theta_rad))
        p_sl_a = tuple(frame.pt(u_low_kink, v_center, z_low_top))
        p_sl_b = tuple(frame.pt(u_up_kink, v_center, z_up_top))
        u_sl, vx_sl, vy_sl, L_sl = beam_local_basis(p_sl_a, p_sl_b)
        if L_sl > 100.0:
            off_w = -(0.5 * waist_t + 3.0)
            p_w0 = v_add(v_add(p_sl_a, v_scale(vy_sl, off_w)), v_scale(u_sl, -45.0))
            p_w1 = v_add(v_add(p_sl_b, v_scale(vy_sl, off_w)), v_scale(u_sl, +45.0))
            w_int, h_int = int(round(width_mm)), int(round(waist_t))
            w_obj = b.add_beam(f"WAIST_{sid}_F{flight_idx}", (f"{h_int}*{w_int}", f"PL{h_int}*{w_int}"), p_w0, p_w1, True, story, "STAIR_WAIST", part_class="1")
            if w_obj is not None:
                b.stats.slabs_and_steps += 1
                # برش عمودی تمیز دو سر دال شیب‌دار در u_low_kink و u_up_kink
                b.add_cut_plane(w_obj, p_sl_a, n_web_rh, ez, v_scale(eu_fl, -1.0), story)
                b.add_cut_plane(w_obj, p_sl_b, n_web_rh, ez, eu_fl, story)

        # ب) سینی فولادی تاشده پیوسته پله (Folded Steel Stair Pan — PL4 PolyBeam با نمایش تمیز پیشانی و کف‌پله!)
        if b.use_pan:
            pan_pts: List[List[float]] = []
            for k in range(n_steps):
                u_k0 = u_low_kink + du_dir * (k * step_tread)
                u_k1 = u_low_kink + du_dir * ((k + 1) * step_tread)
                z_k0 = z_low_top + k * step_h
                z_k1 = z_low_top + (k + 1) * step_h
                if k == 0:
                    pan_pts.append(frame.pt(u_k0, v_center, z_k0 + 2.0))
                pan_pts.append(frame.pt(u_k0, v_center, z_k1 + 2.0))
                pan_pts.append(frame.pt(u_k1, v_center, z_k1 + 2.0))
            w_pan = int(round(width_mm))
            prof_pan = f"PL{w_pan}*4" if b.pan_wf else f"PL4*{w_pan}"
            pan_obj = b.add_polybeam(f"STAIRPAN_{sid}_F{flight_idx}", prof_pan, pan_pts, b.pan_rot, story, "STAIR_PAN", part_class="7", bend_r=3.0)
            if pan_obj is not None:
                b.stats.plates_and_angles += 1

        # پ) پله‌های بتنی مثلثی واقعی (ContourPlate ۳رأسی دقیق — صفر همپوشانی با دال شیب‌دار و سینی!)
        if b.thick_tri_ok:
            for k in range(n_steps):
                u_k0 = u_low_kink + du_dir * (k * step_tread + 2.0)
                u_k1 = u_low_kink + du_dir * ((k + 1) * step_tread - 2.0)
                z_k0 = z_low_top + k * step_h + 2.0
                z_k1 = z_low_top + (k + 1) * step_h - 2.0
                tri_pts = [
                    frame.pt(u_k0, v_center, z_k0),
                    frame.pt(u_k1, v_center, z_k1),
                    frame.pt(u_k0, v_center, z_k1),
                ]
                if b.add_plate(f"STEP_{sid}_F{flight_idx}_{k+1}", width_mm - 10.0, tri_pts, True, story, "STAIR_STEP", part_class="1") is not None:
                    b.stats.slabs_and_steps += 1

    # ── ۴) نرده فولادی کامل سمت چشم پله (پایه‌ها + پلاک پایه + دست‌انداز مایل + ریل میانی) ──
    v_rail = v_center + rail_v_sign * (0.5 * width_mm - 55.0)
    rail_h = 950.0
    n_posts = max(3, min(6, n_steps // 2 + 1))
    for ip in range(n_posts):
        frac = ip / float(max(1, n_posts - 1))
        up = u_low_kink + frac * du_ramp
        zp = z_low_top + frac * dz_ramp
        # پلاک پایه PL8×75×75
        bp_pts = [
            frame.pt(up - 37.5, v_rail - 37.5, zp + 4.0),
            frame.pt(up + 37.5, v_rail - 37.5, zp + 4.0),
            frame.pt(up + 37.5, v_rail + 37.5, zp + 4.0),
            frame.pt(up - 37.5, v_rail + 37.5, zp + 4.0),
        ]
        bp_o = b.add_plate(f"RBASE_{sid}_F{flight_idx}_{ip+1}", 8.0, bp_pts, False, story, "STAIR_RAIL", part_class="3")
        post_o = b.add_beam(f"RPOST_{sid}_F{flight_idx}_{ip+1}", ("PD34*3", "D32"), frame.pt(up, v_rail, zp + 8.0), frame.pt(up, v_rail, zp + rail_h), False, story, "STAIR_RAIL", part_class="3")
        if post_o is not None:
            b.stats.railing_members += 1
            if bp_o is not None:
                b.add_weld(bp_o, post_o, 4.0, shop_weld=True)

    for r_lbl, r_profs, z_off in (("TOPRAIL", ("PD48*3", "D44"), rail_h), ("MIDRAIL", ("PD22*2.5", "D20"), 0.52 * rail_h)):
        if b.add_beam(f"{r_lbl}_{sid}_F{flight_idx}", r_profs, frame.pt(u_low_kink, v_rail, z_low_top + z_off), frame.pt(u_up_kink, v_rail, z_up_top + z_off), False, story, "STAIR_RAIL", part_class="3") is not None:
            b.stats.railing_members += 1


def apply_all_staircases_native(
    rt: TeklaRuntimeHandle,
    stair_items: List[Dict[str, Any]],
    replace_existing: bool = True,
    story_filter: str = "ALL",
    progress_cb: Optional[Callable[[int, str], None]] = None,
    pct_start: int = 92,
    pct_end: int = 96,
) -> TeklaStaircaseStats:
    """ساخت بومی و کامل تمام دستگاه‌های راهپله در پنجره باز Tekla Structures."""
    stats = TeklaStaircaseStats()
    if replace_existing:
        stats.replaced_old = cleanup_previous_staircase_objects(rt, story_filter=story_filter)
    if not stair_items:
        return stats

    conc_pfx, conc_mat, thick_tri_ok, use_pan, pan_rot, pan_wf = _probe_stair_concrete_and_pan(rt)
    b = _StairNativeBuilder(rt, stats, conc_pfx, conc_mat, thick_tri_ok, use_pan, pan_rot, pan_wf)
    seen_ids = set()
    total = max(1, len(stair_items))

    for idx, st_item in enumerate(stair_items, start=1):
        sid = str(st_item["stair_id"])
        story = str(st_item["story"])
        seen_ids.add(sid)

        L_clear = float(st_item["L_clear_mm"])
        W_clear = float(st_item["W_clear_mm"])
        H_mm = float(st_item["H_mm"])
        frame = _WorldStairFrame(
            float(st_item["cx_mm"]), float(st_item["cy_mm"]),
            L_clear, W_clear, float(st_item["z_bot_mm"]),
            float(st_item["rot_deg"]), bool(st_item["flip_v"]),
        )

        n_flights = int(st_item["n_flights"])
        fw_mm = float(st_item["flight_width_mm"])
        lf_mm = float(st_item["landing_floor_len_mm"])
        ramp_h_mm = float(st_item["ramp_horiz_len_mm"])
        land_t_mm = float(st_item["land_t_mm"])
        is_light = bool(st_item["is_light_steel"])
        is_p6 = bool(st_item["is_sliding_p6"])
        gap_p6 = float(st_item["gap_p6_mm"])

        lb_prof = st_item["landing_beam_profile"]
        lbd = st_item["landing_beam_dims"]
        sd = st_item["stringer_dims"]

        nf1, nf2, nf3 = int(st_item["nf1"]), int(st_item["nf2"]), int(st_item["nf3"])
        tot_r = max(1, nf1 + (nf2 if n_flights >= 2 else 0) + (nf3 if n_flights == 3 else 0))
        h_mid1 = H_mm * (nf1 / float(tot_r))
        h_mid2 = H_mm * ((nf1 + nf2) / float(tot_r)) if n_flights == 3 else h_mid1

        # ── الف) تیر نیم‌طبقه (Mid Landing Beam) + اتصال 2L یا نشیمن کشویی P6 ──
        u_mid_face = L_clear - 0.5 * lbd["bf_mm"]
        if n_flights >= 2:
            z_lb_c = h_mid1 - land_t_mm - 0.5 * lbd["d_mm"]
            p_lb1 = frame.pt(L_clear, gap_p6, z_lb_c)
            p_lb2 = frame.pt(L_clear, W_clear - gap_p6, z_lb_c)
            lb_obj = b.add_beam(f"LANDINGBM_{sid}_{story}", (lb_prof,), p_lb1, p_lb2, False, story, "STAIR_LANDING_BM", part_class="6")
            if lb_obj is not None:
                stats.landing_beams += 1
            u_lb, vx_lb, vy_lb, _ = beam_local_basis(tuple(p_lb1), tuple(p_lb2))

            if is_p6:
                for p_end, u_dir, e_lbl in ((tuple(p_lb1), u_lb, "I"), (tuple(p_lb2), v_scale(u_lb, -1.0), "J")):
                    z_seat = p_end[2] - 0.5 * lbd["d_mm"] - 9.0
                    p_s_base = (p_end[0], p_end[1], z_seat)
                    s_pts = [
                        v_add(v_add(p_s_base, v_scale(vx_lb, -90.0)), v_scale(u_dir, -20.0)),
                        v_add(v_add(p_s_base, v_scale(vx_lb, +90.0)), v_scale(u_dir, -20.0)),
                        v_add(v_add(p_s_base, v_scale(vx_lb, +90.0)), v_scale(u_dir, +140.0)),
                        v_add(v_add(p_s_base, v_scale(vx_lb, -90.0)), v_scale(u_dir, +140.0)),
                    ]
                    seat_pl = b.add_plate(f"P6_SEAT_{sid}_{story}_{e_lbl}", 18.0, s_pts, False, story, "STAIR_P6_SEAT", part_class="5")
                    if seat_pl is not None:
                        stats.plates_and_angles += 1
                        b.add_p6_slotted_bolt(lb_obj, seat_pl, v_add(p_end, v_scale(u_dir, 65.0)), u_dir, vx_lb, story)
            else:
                la_lb = min(lbd["d_mm"] - 2.0 * lbd["tf_mm"] - 12.0, float(st_item["lb_len_mm"]))
                b.add_double_angle_end(f"D1_LB_{sid}_{story}_I", lb_obj, p_lb1, u_lb, vx_lb, vy_lb, lbd["tw_mm"], float(st_item["lb_leg_mm"]), float(st_item["lb_t_mm"]), la_lb, story)
                b.add_double_angle_end(f"D1_LB_{sid}_{story}_J", lb_obj, p_lb2, v_scale(u_lb, -1.0), v_scale(vx_lb, -1.0), vy_lb, lbd["tw_mm"], float(st_item["lb_leg_mm"]), float(st_item["lb_t_mm"]), la_lb, story)

        # ── ب) دال پاگرد تراز طبقه (در صورت جدا بودن از دال سقف) ──
        if lf_mm > 150.0 and not bool(st_item.get("floor_landing_with_slab", False)):
            fl_pts = [
                frame.pt(0.0, 0.0, -0.5 * land_t_mm),
                frame.pt(lf_mm, 0.0, -0.5 * land_t_mm),
                frame.pt(lf_mm, W_clear, -0.5 * land_t_mm),
                frame.pt(0.0, W_clear, -0.5 * land_t_mm),
            ]
            if b.add_plate(f"FLAND_{sid}_{story}", land_t_mm, fl_pts, not is_light, story, "STAIR_LANDING", part_class="1" if not is_light else "7") is not None:
                stats.slabs_and_steps += 1

        # ── پ) رمپ ۱ (رفت) ──
        v_f1 = (0.5 * W_clear) if n_flights == 1 else (W_clear - 0.5 * fw_mm)
        u_end_f1 = (L_clear - 20.0) if n_flights == 1 else u_mid_face
        z_top_f1 = H_mm if n_flights == 1 else h_mid1
        u_mid_start = min(L_clear - 550.0, lf_mm + ramp_h_mm)
        _build_flight_native(
            b, frame, st_item, 1,
            u_low_sup=15.0, u_low_kink=lf_mm, u_up_kink=min(L_clear - 200.0, lf_mm + ramp_h_mm), u_up_sup=u_end_f1,
            v_center=v_f1, width_mm=fw_mm, z_low_top=0.0, z_up_top=z_top_f1,
            n_risers=nf1, rail_v_sign=-1.0,
        )

        # ── ت) پاگرد میانی + نرده دور چشم پله + رمپ برگشت (۲ یا ۳ بازویی) ──
        if n_flights >= 2:
            mid_len_act = max(550.0, L_clear - u_mid_start - gap_p6)
            if n_flights == 2:
                ml_pts = [
                    frame.pt(u_mid_start, gap_p6, h_mid1 - 0.5 * land_t_mm),
                    frame.pt(u_mid_start + mid_len_act, gap_p6, h_mid1 - 0.5 * land_t_mm),
                    frame.pt(u_mid_start + mid_len_act, W_clear - gap_p6, h_mid1 - 0.5 * land_t_mm),
                    frame.pt(u_mid_start, W_clear - gap_p6, h_mid1 - 0.5 * land_t_mm),
                ]
                if b.add_plate(f"MLAND_{sid}_{story}", land_t_mm, ml_pts, not is_light, story, "STAIR_LANDING", part_class="1" if not is_light else "7") is not None:
                    stats.slabs_and_steps += 1

                # نرده افقی اتصال دست‌انداز رمپ ۱ به رمپ ۲ روی لبه چشم پله در پاگرد میانی
                v_r1 = v_f1 - (0.5 * fw_mm - 55.0)
                v_r2 = 0.5 * fw_mm + (0.5 * fw_mm - 55.0)
                if abs(v_r1 - v_r2) > 40.0:
                    for r_lbl, r_profs, z_off in (("ML_TOPRAIL", ("PD48*3", "D44"), 950.0), ("ML_MIDRAIL", ("PD22*2.5", "D20"), 495.0)):
                        if b.add_beam(f"{r_lbl}_{sid}_{story}", r_profs, frame.pt(u_mid_start, v_r1, h_mid1 + z_off), frame.pt(u_mid_start, v_r2, h_mid1 + z_off), False, story, "STAIR_RAIL", part_class="3") is not None:
                            stats.railing_members += 1

                _build_flight_native(
                    b, frame, st_item, 2,
                    u_low_sup=u_mid_face, u_low_kink=u_mid_start, u_up_kink=lf_mm, u_up_sup=15.0,
                    v_center=0.5 * fw_mm, width_mm=fw_mm, z_low_top=h_mid1, z_up_top=H_mm,
                    n_risers=nf2, rail_v_sign=1.0,
                )
            else:
                # سه‌بازویی: پاگرد ۱ + رمپ میانی ۲ + پاگرد ۲ + رمپ برگشت ۳
                for ml_lbl, v0_m, v1_m, zm_top in (("ML1", W_clear - fw_mm, W_clear, h_mid1), ("ML2", 0.0, fw_mm, h_mid2)):
                    m_pts = [
                        frame.pt(u_mid_start, v0_m, zm_top - 0.5 * land_t_mm),
                        frame.pt(u_mid_start + mid_len_act, v0_m, zm_top - 0.5 * land_t_mm),
                        frame.pt(u_mid_start + mid_len_act, v1_m, zm_top - 0.5 * land_t_mm),
                        frame.pt(u_mid_start, v1_m, zm_top - 0.5 * land_t_mm),
                    ]
                    if b.add_plate(f"{ml_lbl}_{sid}_{story}", land_t_mm, m_pts, not is_light, story, "STAIR_LANDING", part_class="1" if not is_light else "7") is not None:
                        stats.slabs_and_steps += 1

                for u_off_m in (-0.35 * mid_len_act, 0.35 * mid_len_act):
                    pa_m = frame.pt(u_mid_start + 0.5 * mid_len_act + u_off_m, W_clear - fw_mm, h_mid1 - land_t_mm - 0.5 * sd["d_mm"])
                    pb_m = frame.pt(u_mid_start + 0.5 * mid_len_act + u_off_m, fw_mm, h_mid2 - land_t_mm - 0.5 * sd["d_mm"])
                    if b.add_beam(f"STR_{sid}_F2_MID", (st_item["stringer_profile"],), pa_m, pb_m, False, story, "STAIR_STRINGER", part_class="6") is not None:
                        stats.stringer_segments += 1

                p_m_ta = tuple(frame.pt(u_mid_start + 0.5 * mid_len_act, W_clear - fw_mm, h_mid1 - 0.5 * land_t_mm))
                p_m_tb = tuple(frame.pt(u_mid_start + 0.5 * mid_len_act, fw_mm, h_mid2 - 0.5 * land_t_mm))
                w_m, h_m = int(round(mid_len_act)), int(round(land_t_mm))
                if b.add_beam(f"WAIST_{sid}_F2", (f"{h_m}*{w_m}", f"PL{h_m}*{w_m}"), p_m_ta, p_m_tb, not is_light, story, "STAIR_WAIST", part_class="1") is not None:
                    stats.slabs_and_steps += 1

                _build_flight_native(
                    b, frame, st_item, 3,
                    u_low_sup=u_mid_face, u_low_kink=u_mid_start, u_up_kink=lf_mm, u_up_sup=15.0,
                    v_center=0.5 * fw_mm, width_mm=fw_mm, z_low_top=h_mid2, z_up_top=H_mm,
                    n_risers=max(2, nf3), rail_v_sign=1.0,
                )

        stats.story_flights_built += 1
        if progress_cb:
            pct = pct_start + int((pct_end - pct_start) * idx / total)
            progress_cb(pct, f"ساخت بومی راهپله فولادی ({sid} — طبقه {story}: {idx}/{total})...")

    stats.staircases_built = len(seen_ids)
    return stats
