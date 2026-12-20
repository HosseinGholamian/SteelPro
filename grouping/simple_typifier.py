# -*- coding: utf-8 -*-
"""
grouping/simple_typifier.py
موتور تشخیص خودکار توپولوژی دو سر تیرهای مفصلی از مدل ETABS + تیپ‌بندی هوشمند اتصالات ساده جوشی:
  - بررسی مستقل هر دو انتهای I و J تیرها (پشتیبانی کامل از Pinned-Pinned، Pinned-Start و Pinned-End)
  - تشخیص سریع (O(N) با Spatial Hash per Story) تکیه‌گاه هر انتها:
      * ستون (COL_FLANGE / COL_WEB / COL_BOX) با لحاظ زاویه چرخش واقعی ستون و زاویه تیر
      * تیر اصلی (BEAM_WEB) با تشخیص خودکار برش بال فوقانی (Coped Beam)، زاویه مورب واقعی (θ) و اتصال دوطرفه جان
      * تشخیص مجاورت با مهاربند (in_braced_bay) برای اعمال یادداشت‌های لرزه‌ای بند ۱۰-۳-۴-۲-۶-۲ مبحث ۱۰
  - استخراج نیروی برش طرح LRFD (یا درصد ایمن از ظرفیت برشی/خمشی تیر در Snapshotهای بدون نیرو)
  - تیپ‌بندی هوشمند با شناسه‌های استاندارد (S2L-T1, S1L-T1, STEE-T1, SSKW-T1, SSEAT-T1, SSTF-T1) + ادغام دستی (Merge)
"""

from __future__ import annotations

import copy
import math
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from core.logger import debug_step, get_logger
from core.models import BeamData, ColumnData, StructuralModelSnapshot
from design.base import compute_beam_web_shear_capacity
from design.simple_welded import (
    SimpleConnectionDemand,
    SimpleWeldedConfig,
    SimpleWeldedResult,
    choose_simple_conn_type,
    design_simple_welded_connection,
)


SIMPLE_TYPE_PREFIX: Dict[str, str] = {
    "SIMPLE_2L": "S2L",
    "SIMPLE_1L": "S1L",
    "SIMPLE_TEE": "STEE",
    "SIMPLE_SKEW_TEE": "SSKW",
    "SIMPLE_SEAT": "SSEAT",
    "SIMPLE_STIFF_SEAT": "SSTF",
}


@dataclass
class SimpleTypeGroup:
    """یک تیپ نهایی اتصال ساده جوشی (پوش محافظه‌کارانه مجموعه انتهاهای همسان)."""
    type_id: str
    conn_type: str
    conn_title_fa: str
    beam_section: str
    support_kind: str                     # COL_FLANGE | COL_WEB | COL_BOX | BEAM_WEB
    is_coped_top: bool
    skew_bucket_deg: int                  # 0 برای عمود، یا مضرب ۵ درجه برای مورب
    member_end_keys: List[str] = field(default_factory=list)   # ["B864@I", "B864@J", ...] (beam_name@end)
    member_tags: List[str] = field(default_factory=list)       # ["GF+0.20:B864(I)", ...]
    stories: List[str] = field(default_factory=list)
    story_counts: Dict[str, int] = field(default_factory=dict)
    member_audit: Optional[Dict[str, Any]] = None
    member_combos: List[Dict[str, Any]] = field(default_factory=list)
    governing_end_key: str = ""
    governing_tag: str = ""
    min_ru_kN: float = 0.0
    max_ru_kN: float = 0.0
    design_result: Optional[SimpleWeldedResult] = None

    @property
    def end_count(self) -> int:
        return len(self.member_end_keys)

    def to_dict(self) -> Dict[str, Any]:
        dr = self.design_result
        return {
            "type_id": self.type_id,
            "conn_type": self.conn_type,
            "conn_title_fa": self.conn_title_fa,
            "beam_section": self.beam_section,
            "support_kind": self.support_kind,
            "is_coped_top": self.is_coped_top,
            "skew_bucket_deg": self.skew_bucket_deg,
            "end_count": self.end_count,
            "stories": self.stories,
            "story_counts": self.story_counts,
            "member_audit": self.member_audit,
            "member_combos": self.member_combos,
            "governing_end_key": self.governing_end_key,
            "governing_tag": self.governing_tag,
            "min_ru_kN": round(self.min_ru_kN, 2),
            "max_ru_kN": round(self.max_ru_kN, 2),
            "primary_spec": dr.primary_spec if dr else "-",
            "weld_spec": dr.weld_spec if dr else "-",
            "max_dcr": dr.max_dcr if dr else 0.0,
            "all_checks_ok": dr.all_checks_ok if dr else False,
            "design_result": dr.to_dict() if dr else None,
        }


@dataclass
class SimpleTypificationSummary:
    """خروجی یکپارچه طراحی و تیپ‌بندی اتصالات مفصلی کل پروژه (قابل استفاده در UI، پلان، Word، Excel و DXF)."""
    config: SimpleWeldedConfig
    total_pinned_ends: int = 0
    total_beam_to_col_ends: int = 0
    total_beam_to_beam_ends: int = 0
    total_skewed_ends: int = 0
    total_braced_bay_ends: int = 0
    total_types: int = 0
    passed_types: int = 0
    failed_types: int = 0
    types: List[SimpleTypeGroup] = field(default_factory=list)
    end_to_type_id: Dict[str, str] = field(default_factory=dict)          # f"{beam_name}@{I|J}" -> "S2L-T1"
    beam_to_end_types: Dict[str, Dict[str, str]] = field(default_factory=dict)  # beam_name -> {"I": "S2L-T1", "J": "S2L-T1"}
    end_demands: Dict[str, SimpleConnectionDemand] = field(default_factory=dict)

    @property
    def reduction_pct(self) -> float:
        if self.total_pinned_ends <= 0:
            return 0.0
        return round(100.0 * (1.0 - self.total_types / max(1, self.total_pinned_ends)), 1)

    def get_type(self, type_id: str) -> Optional[SimpleTypeGroup]:
        for t in self.types:
            if t.type_id == type_id:
                return t
        return None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "config": self.config.to_dict(),
            "total_pinned_ends": self.total_pinned_ends,
            "total_beam_to_col_ends": self.total_beam_to_col_ends,
            "total_beam_to_beam_ends": self.total_beam_to_beam_ends,
            "total_skewed_ends": self.total_skewed_ends,
            "total_braced_bay_ends": self.total_braced_bay_ends,
            "total_types": self.total_types,
            "passed_types": self.passed_types,
            "failed_types": self.failed_types,
            "reduction_pct": self.reduction_pct,
            "types": [t.to_dict() for t in self.types],
        }


# ==============================================================================
# ۱. استخراج سریع و دقیق توپولوژی دو سر تیرهای مفصلی از Snapshot مدل ETABS
# ==============================================================================
def _is_end_pinned(bm: BeamData, end_tag: str) -> bool:
    ps = (bm.pin_status or "Fixed").strip()
    if ps == "Pinned-Pinned":
        return True
    if ps == "Pinned-Start" and end_tag == "I":
        return True
    if ps == "Pinned-End" and end_tag == "J":
        return True
    rel = bm.releases_i if end_tag == "I" else bm.releases_j
    if len(rel) >= 6 and (bool(rel[4]) or bool(rel[5])):
        return True
    return False


def _point_to_seg_dist_2d(px: float, py: float, x1: float, y1: float, x2: float, y2: float) -> Tuple[float, float]:
    """فاصله نقطه (px,py) تا پاره‌خط (x1,y1)-(x2,y2) و پارامتر t in [0,1]."""
    dx, dy = x2 - x1, y2 - y1
    l2 = dx * dx + dy * dy
    if l2 < 1e-9:
        return math.hypot(px - x1, py - y1), 0.0
    t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / l2))
    return math.hypot(px - (x1 + t * dx), py - (y1 + t * dy)), t


def _estimate_beam_capacity_shear_kN(bm: BeamData, pct: float = 0.50) -> float:
    """تخمین ایمن برش طرح از درصد ظرفیت برشی و خمشی تیر (بر اساس حداقل ظرفیت برشی و خمشی تیر)."""
    sec = bm.section
    mat = bm.material
    if sec is None or not sec.is_valid_geometry:
        return 60.0
    fy_kpa = mat.fy if (mat and mat.fy > 1000.0) else 240_000.0
    # ۱) ظرفیت برشی طراحی جان تیر: phi_v * 0.6 * Fy * d * tw * Cv1
    if mat and sec.d > 0:
        vn_kn, _, _ = compute_beam_web_shear_capacity(sec, mat)
        phi_vn = 0.9 * vn_kn
    else:
        phi_vn = 0.9 * 0.6 * fy_kpa * sec.d * sec.tw
    # ۲) برش نظیر ظرفیت خمشی تیر دوسر ساده تحت بار گسترده: V_M = 4 * phi_b * Mp / L (ظرفیت خمشی تیر دوسر مفصل)
    span_m = max(1.5, bm.length_real or bm.length_geom or 5.0)
    z33 = sec.z33 if sec.z33 > 0 else (sec.bf * sec.tf * max(0.05, sec.d - sec.tf) + 0.25 * sec.tw * (max(0.05, sec.d - 2 * sec.tf) ** 2))
    v_flex = (4.0 * 0.9 * fy_kpa * z33) / span_m
    v_gov_cap = min(phi_vn, v_flex) if v_flex > 1e-3 else phi_vn
    return max(25.0, round(pct * v_gov_cap, 2))


def detect_all_pinned_beam_ends(
    snap: StructuralModelSnapshot,
    cfg: SimpleWeldedConfig,
    limit_beams: int = 0,
    excluded_beams: Optional[List[str]] = None,
) -> List[SimpleConnectionDemand]:
    """
    شناسایی تمام انتهاهای مفصلی (I و J) در کل مدل ETABS همراه با تشخیص دقیق تکیه‌گاه،
    وضعیت برش بال فوقانی (Coped)، زاویه مورب، دوطرفه بودن جان و مجاورت با مهاربند.
    """
    excl = set(excluded_beams or [])

    # ۱) ایندکس فضایی ستون‌ها در هر تراز/گره (دقت 15cm)
    cell_sz = 0.30
    col_grid: Dict[Tuple[int, int, int], List[ColumnData]] = {}
    for col in snap.columns.values():
        for crd in (col.coord_i, col.coord_j):
            key = (int(round(crd[0] / cell_sz)), int(round(crd[1] / cell_sz)), int(round(crd[2] / 0.50)))
            col_grid.setdefault(key, []).append(col)

    # ۲) ایندکس گره‌های دارای مهاربند (برای کنترل بند ۱۰-۳-۴-۲-۶-۲ مبحث ۱۰)
    braced_pts: set = set()
    for br in snap.braces.values():
        for crd in (br.coord_i, br.coord_j):
            braced_pts.add((int(round(crd[0] / 0.25)), int(round(crd[1] / 0.25)), int(round(crd[2] / 0.40))))

    # ۳) ایندکس تیرها در هر طبقه (برای یافتن تیر اصلی پشتیبان تیر فرعی + تشخیص دوطرفه بودن اتصال جان)
    beams_by_story: Dict[str, List[BeamData]] = {}
    pin_hit_counts: Dict[Tuple[str, int, int], int] = {}
    for bm in snap.beams.values():
        beams_by_story.setdefault(bm.story, []).append(bm)
        for end_tag, crd in (("I", bm.coord_i), ("J", bm.coord_j)):
            if _is_end_pinned(bm, end_tag):
                hk = (bm.story, int(round(crd[0] / 0.15)), int(round(crd[1] / 0.15)))
                pin_hit_counts[hk] = pin_hit_counts.get(hk, 0) + 1

    # ایندکس شبکه‌ای تیرها بر حسب سلول 2m×2m در هر طبقه برای جستجوی O(1) تیر اصلی حامی
    story_beam_cells: Dict[str, Dict[Tuple[int, int], List[BeamData]]] = {}
    for st_name, st_bms in beams_by_story.items():
        grid: Dict[Tuple[int, int], List[BeamData]] = {}
        for b in st_bms:
            ix0 = int(math.floor(min(b.coord_i[0], b.coord_j[0]) / 2.0)) - 1
            ix1 = int(math.floor(max(b.coord_i[0], b.coord_j[0]) / 2.0)) + 1
            iy0 = int(math.floor(min(b.coord_i[1], b.coord_j[1]) / 2.0)) - 1
            iy1 = int(math.floor(max(b.coord_i[1], b.coord_j[1]) / 2.0)) + 1
            for ix in range(ix0, ix1 + 1):
                for iy in range(iy0, iy1 + 1):
                    grid.setdefault((ix, iy), []).append(b)
        story_beam_cells[st_name] = grid

    demands: List[SimpleConnectionDemand] = []
    beams_iter = list(snap.beams.values())
    if limit_beams and limit_beams > 0:
        beams_iter = beams_iter[:limit_beams]

    for bm in beams_iter:
        if bm.name in excl or bm.label in excl:
            continue
        if bm.section_name.upper().strip() in ("B0", "NONE", "NULL", "DUMMY", "WALL"):
            continue
        sec = bm.section
        if sec is None or not sec.is_valid_geometry:
            continue
        if sec.shape_family not in ("I", "DOUBLE_I", "CHANNEL", "DOUBLE_CHANNEL", "BOX"):
            continue

        mat = bm.material
        fy_b = (mat.fy / 1000.0) if (mat and mat.fy > 1000.0) else 240.0
        fu_b = (mat.fu / 1000.0) if (mat and mat.fu > 1000.0) else 370.0
        e_b = (mat.e / 1000.0) if (mat and mat.e > 1000.0) else 200_000.0
        is_builtup = sec.d * 1000.0 > 605.0 or any(tag in bm.section_name.upper() for tag in ("PG", "JB", "J", "BUILT", "PL"))
        if bm.section_name.upper().startswith(("IPE", "IPB", "HEA", "HEB", "W")):
            is_builtup = False

        bx_dir = bm.coord_j[0] - bm.coord_i[0]
        by_dir = bm.coord_j[1] - bm.coord_i[1]
        blen_2d = max(1e-6, math.hypot(bx_dir, by_dir))
        ux_b, uy_b = bx_dir / blen_2d, by_dir / blen_2d

        v_cap_floor = _estimate_beam_capacity_shear_kN(bm, pct=cfg.min_shear_capacity_pct)

        for end_tag, crd in (("I", bm.coord_i), ("J", bm.coord_j)):
            if not _is_end_pinned(bm, end_tag):
                continue

            px, py, pz = crd[0], crd[1], crd[2]
            in_braced = False
            bk = (int(round(px / 0.25)), int(round(py / 0.25)), int(round(pz / 0.40)))
            if bk in braced_pts:
                in_braced = True

            # الف) بررسی برخورد با ستون در همین مختصات
            col_hit: Optional[ColumnData] = None
            ck0 = (int(round(px / cell_sz)), int(round(py / cell_sz)), int(round(pz / 0.50)))
            for dx_i in (-1, 0, 1):
                for dy_i in (-1, 0, 1):
                    for dz_i in (-1, 0, 1):
                        for c_cand in col_grid.get((ck0[0] + dx_i, ck0[1] + dy_i, ck0[2] + dz_i), ()):
                            d_xy = math.hypot(px - c_cand.coord_i[0], py - c_cand.coord_i[1])
                            z_lo = min(c_cand.coord_i[2], c_cand.coord_j[2]) - 0.35
                            z_hi = max(c_cand.coord_i[2], c_cand.coord_j[2]) + 0.35
                            if d_xy <= 0.25 and z_lo <= pz <= z_hi:
                                col_hit = c_cand
                                break
                        if col_hit:
                            break
                    if col_hit:
                        break
                if col_hit:
                    break

            hk = (bm.story, int(round(px / 0.15)), int(round(py / 0.15)))
            two_sided = pin_hit_counts.get(hk, 1) >= 2

            support_kind = "COL_FLANGE"
            sup_name = ""
            sup_label = ""
            sup_sec_name = ""
            sup_t_mm = 12.0
            sup_clear_h = 0.0
            sup_clear_w = 260.0
            sup_d_mm = 0.0
            sup_bf_mm = 0.0
            sup_tf_mm = 0.0
            sup_fy = 240.0
            sup_fu = 370.0
            is_coped = False
            skew_deg = 0.0
            is_cant_tip = False

            if col_hit is not None:
                csec = col_hit.section
                cmat = col_hit.material
                sup_name = col_hit.name
                sup_label = col_hit.label
                sup_sec_name = col_hit.section_name
                sup_d_mm = round(csec.d * 1000.0, 1) if (csec and csec.d > 0) else 350.0
                sup_bf_mm = round(csec.bf * 1000.0, 1) if (csec and csec.bf > 0) else 350.0
                sup_tf_mm = round(csec.tf * 1000.0, 1) if (csec and csec.tf > 0) else 20.0
                sup_fy = (cmat.fy / 1000.0) if (cmat and cmat.fy > 1000.0) else 240.0
                sup_fu = (cmat.fu / 1000.0) if (cmat and cmat.fu > 1000.0) else 370.0
                fam = csec.shape_family if csec else "BOX"
                if fam in ("BOX", "PIPE"):
                    support_kind = "COL_BOX"
                    sup_t_mm = (csec.tw * 1000.0) if (csec and csec.tw > 0) else 15.0
                    sup_clear_w = max(140.0, (csec.bf * 1000.0 - 2.0 * sup_t_mm) if csec else 300.0)
                else:
                    # تشخیص اتصال به بال ستون (COL_FLANGE) یا جان ستون (COL_WEB) از زاویه چرخش ستون و تیر
                    ang_diff = abs((bm.angle_deg - getattr(col_hit, "local_angle_deg", 0.0)) % 180.0)
                    if ang_diff > 90.0:
                        ang_diff = 180.0 - ang_diff
                    if ang_diff <= 45.0:
                        support_kind = "COL_FLANGE"
                        sup_t_mm = (csec.tf * 1000.0) if (csec and csec.tf > 0) else 16.0
                        sup_clear_w = max(140.0, (csec.bf * 1000.0 - 30.0) if csec else 260.0)
                        skew_deg = ang_diff if ang_diff > 3.0 else 0.0
                    else:
                        support_kind = "COL_WEB"
                        sup_t_mm = (csec.tw * 1000.0) if (csec and csec.tw > 0) else 11.0
                        sup_clear_w = max(120.0, ((csec.d - 2.0 * csec.tf - 0.04) * 1000.0) if csec else 200.0)
                        skew_deg = abs(90.0 - ang_diff) if abs(90.0 - ang_diff) > 3.0 else 0.0
            else:
                # ب) اتصال تیر فرعی به تیر اصلی در همان طبقه (فقط تیرهای واقعی با عمق >= 0.72 عمق تیر واردشونده؛ حذف تیرهای مجازی/دیوار مثل b0!)
                cell_key = (int(math.floor(px / 2.0)), int(math.floor(py / 2.0)))
                best_sup: Optional[Tuple[float, BeamData, float, float, float]] = None
                for sb in story_beam_cells.get(bm.story, {}).get(cell_key, ()):
                    if sb.name == bm.name:
                        continue
                    s_nm_up = sb.section_name.upper().strip()
                    if s_nm_up in ("B0", "NONE", "NULL", "DUMMY", "WALL"):
                        continue
                    d_sb = sb.section.d if sb.section else 0.0
                    if d_sb < 0.72 * sec.d:
                        continue
                    dist, t_par = _point_to_seg_dist_2d(px, py, sb.coord_i[0], sb.coord_i[1], sb.coord_j[0], sb.coord_j[1])
                    if dist <= 0.25:
                        sx_d = sb.coord_j[0] - sb.coord_i[0]
                        sy_d = sb.coord_j[1] - sb.coord_i[1]
                        sl = max(1e-6, math.hypot(sx_d, sy_d))
                        dot = abs(ux_b * (sx_d / sl) + uy_b * (sy_d / sl))
                        if dot > 0.94:
                            continue
                        sk = math.degrees(math.asin(min(1.0, dot)))
                        rank = dist - 0.25 * d_sb - (0.06 if sb.pin_status == "Fixed" else 0.0)
                        if best_sup is None or rank < best_sup[0]:
                            best_sup = (rank, sb, sk, t_par, sl)

                if best_sup is not None:
                    support_kind = "BEAM_WEB"
                    is_coped = True
                    _, sb, sk, t_par_s, sl_s = best_sup
                    # تشخیص دقیق نوک آزاد تیر کنسول (فاصله تا انتهای sb < 18cm و نبود تیر هم‌امتداد)
                    d_end_s = min(t_par_s, 1.0 - t_par_s) * sl_s
                    if d_end_s < 0.18:
                        end_pt = sb.coord_i if t_par_s <= 0.5 else sb.coord_j
                        sb_ux = (sb.coord_j[0] - sb.coord_i[0]) / max(1e-6, sl_s)
                        sb_uy = (sb.coord_j[1] - sb.coord_i[1]) / max(1e-6, sl_s)
                        has_cont = False
                        for ob in story_beam_cells.get(bm.story, {}).get(cell_key, ()):
                            if ob.name in (bm.name, sb.name) or not ob.section:
                                continue
                            d_min_e = min(
                                math.hypot(ob.coord_i[0] - end_pt[0], ob.coord_i[1] - end_pt[1]),
                                math.hypot(ob.coord_j[0] - end_pt[0], ob.coord_j[1] - end_pt[1]),
                            )
                            if d_min_e <= 0.15:
                                ol_c = max(1e-6, math.hypot(ob.coord_j[0] - ob.coord_i[0], ob.coord_j[1] - ob.coord_i[1]))
                                if abs(sb_ux * ((ob.coord_j[0] - ob.coord_i[0]) / ol_c) + sb_uy * ((ob.coord_j[1] - ob.coord_i[1]) / ol_c)) > 0.96:
                                    has_cont = True
                                    break
                        if not has_cont:
                            is_cant_tip = True
                    ssec = sb.section
                    smat = sb.material
                    sup_name = sb.name
                    sup_label = sb.label
                    sup_sec_name = sb.section_name
                    sup_d_mm = round(ssec.d * 1000.0, 1) if (ssec and ssec.d > 0) else 0.0
                    sup_bf_mm = round(ssec.bf * 1000.0, 1) if (ssec and ssec.bf > 0) else 0.0
                    sup_tf_mm = round(ssec.tf * 1000.0, 1) if (ssec and ssec.tf > 0) else 0.0
                    sup_t_mm = (ssec.tw * 1000.0) if (ssec and ssec.tw > 0) else 8.0
                    sup_clear_h = ((ssec.d - 2.0 * ssec.tf) * 1000.0) if (ssec and ssec.d > 0) else 0.0
                    sup_fy = (smat.fy / 1000.0) if (smat and smat.fy > 1000.0) else 240.0
                    sup_fu = (smat.fu / 1000.0) if (smat and smat.fu > 1000.0) else 370.0
                    skew_deg = round(sk, 1) if sk > 3.0 else 0.0
                else:
                    support_kind = "COL_BOX"
                    is_coped = False
                    sup_sec_name = "WALL_EMBED"
                    sup_t_mm = max(15.0, round(sec.tw * 1000.0 * 1.25, 1))
                    sup_clear_h = 0.0
                    sup_clear_w = max(250.0, sec.bf * 1000.0 + 100.0)
                    two_sided = False

            # تعیین نیروی برش طرح نهایی Ru (kN)
            v_etabs_end = float(getattr(bm, "vu_lrfd_i" if end_tag == "I" else "vu_lrfd_j", 0.0) or 0.0)
            if v_etabs_end <= 1e-3:
                v_etabs_end = float(bm.vu_max_gravity or 0.0)
            if v_etabs_end <= 1e-3 and (bm.qu_seismic or 0.0) > 1e-3:
                v_etabs_end = 0.5 * bm.qu_seismic * max(1.0, bm.length_real)

            mode = (cfg.min_shear_mode or "MAX_WITH_CAPACITY_PCT").upper()
            if mode == "ETABS_ONLY" and v_etabs_end > 1e-3:
                ru_final, d_src = v_etabs_end, "ETABS_LRFD"
            elif mode == "CAPACITY_PCT_ONLY" or v_etabs_end <= 1e-3:
                ru_final, d_src = v_cap_floor, "CAPACITY_PCT"
            else:
                if v_etabs_end >= v_cap_floor:
                    ru_final, d_src = v_etabs_end, "ETABS_LRFD"
                else:
                    ru_final, d_src = v_cap_floor, "CAPACITY_PCT"

            demands.append(SimpleConnectionDemand(
                beam_name=bm.name, beam_label=bm.label, story=bm.story, end_tag=end_tag,
                beam_section=bm.section_name,
                d_mm=round(sec.d * 1000.0, 1), bf_mm=round(sec.bf * 1000.0, 1),
                tf_mm=round(sec.tf * 1000.0, 1), tw_mm=round(sec.tw * 1000.0, 1),
                fy_b_mpa=fy_b, fu_b_mpa=fu_b, e_mpa=e_b, is_builtup=is_builtup,
                beam_span_m=round(bm.length_real or bm.length_geom or 5.0, 2),
                support_kind=support_kind, support_name=sup_name, support_label=sup_label,
                support_section=sup_sec_name, support_t_mm=round(sup_t_mm, 1),
                support_clear_h_mm=round(sup_clear_h, 1), support_clear_w_mm=round(sup_clear_w, 1),
                support_d_mm=sup_d_mm, support_bf_mm=sup_bf_mm, support_tf_mm=sup_tf_mm,
                support_fy_mpa=sup_fy, support_fu_mpa=sup_fu,
                is_coped_top=is_coped, skew_angle_deg=round(skew_deg, 1),
                is_two_sided_web=two_sided, in_braced_bay=in_braced,
                is_cantilever_tip=is_cant_tip,
                ru_kN=round(ru_final, 2), demand_source=d_src,
            ))

    return demands


# ==============================================================================
# ۲. موتور تیپ‌بندی هوشمند اتصالات ساده جوشی + ادغام دستی (Manual Merge)
# ==============================================================================
class SimpleWeldedTypifier:
    """تیپ‌بندی و طراحی پوش تمام انتهاهای مفصلی ساختمان در کسری از ثانیه."""

    def __init__(self, cfg: Optional[SimpleWeldedConfig] = None) -> None:
        self.cfg = cfg or SimpleWeldedConfig()
        self.log = get_logger("SimpleTypifier")

    def run(
        self,
        snap: StructuralModelSnapshot,
        limit_beams: int = 0,
        excluded_beams: Optional[List[str]] = None,
    ) -> SimpleTypificationSummary:
        with debug_step("تشخیص توپولوژی و تیپ‌بندی اتصالات مفصلی جوشی", "SimpleTypifier"):
            demands = detect_all_pinned_beam_ends(snap, self.cfg, limit_beams=limit_beams, excluded_beams=excluded_beams)
            summary = SimpleTypificationSummary(config=self.cfg, total_pinned_ends=len(demands))
            if not demands:
                return summary

            summary.total_beam_to_col_ends = sum(1 for d in demands if d.support_kind != "BEAM_WEB")
            summary.total_beam_to_beam_ends = sum(1 for d in demands if d.support_kind == "BEAM_WEB")
            summary.total_skewed_ends = sum(1 for d in demands if abs(d.skew_angle_deg) > 3.0)
            summary.total_braced_bay_ends = sum(1 for d in demands if d.in_braced_bay)

            # ۱) گروه‌بندی عملیاتی کارگاهی: تجمیع ستون‌ها + سطل زاویه ۱۵°/۳۰°/۴۵°
            buckets: Dict[Tuple[str, str, bool, int], List[SimpleConnectionDemand]] = {}
            for d in demands:
                ekey = f"{d.beam_name}@{d.end_tag}"
                summary.end_demands[ekey] = d
                sup_grp = ("CANT_TIP" if getattr(d, "is_cantilever_tip", False) else "BEAM_WEB") if d.support_kind == "BEAM_WEB" else "COLUMN"
                ang = abs(d.skew_angle_deg)
                sk_bkt = 0 if ang <= 3.0 else (15 if ang <= 18.0 else (30 if ang <= 35.0 else 45))
                bkey = (sup_grp, d.beam_section, d.is_coped_top, sk_bkt)
                buckets.setdefault(bkey, []).append(d)

            tol = max(0.35, float(self.cfg.force_ratio_merge_tol))
            max_k = max(1, min(4, int(self.cfg.max_types_per_group)))
            raw_groups: List[Tuple[Tuple[str, str, bool, int], List[SimpleConnectionDemand], SimpleWeldedResult]] = []

            for bkey in sorted(buckets.keys()):
                sup_grp, bsec, is_coped, sk_bkt = bkey
                items = sorted(buckets[bkey], key=lambda x: x.ru_kN)
                clusters: List[List[SimpleConnectionDemand]] = []
                for it in items:
                    if not clusters:
                        clusters.append([it])
                    else:
                        base_ru = max(1.0, clusters[-1][0].ru_kN)
                        if (it.ru_kN - base_ru) / base_ru <= tol or len(clusters) >= max_k:
                            clusters[-1].append(it)
                        else:
                            clusters.append([it])

                for cl in clusters:
                    gov = max(cl, key=lambda x: x.ru_kN)
                    env = copy.deepcopy(gov)
                    env.ru_kN = max(x.ru_kN for x in cl)
                    sup_ts = sorted(x.support_t_mm for x in cl)
                    env.support_t_mm = sup_ts[min(len(sup_ts) - 1, int(0.10 * len(sup_ts)))]
                    sup_ws = sorted(x.support_clear_w_mm for x in cl)
                    env.support_clear_w_mm = sup_ws[min(len(sup_ws) - 1, int(0.10 * len(sup_ws)))]
                    valid_hs = sorted(x.support_clear_h_mm for x in cl if x.support_clear_h_mm >= 0.70 * env.d_mm)
                    if valid_hs:
                        env.support_clear_h_mm = valid_hs[min(len(valid_hs) - 1, int(0.10 * len(valid_hs)))]
                    elif env.support_kind != "BEAM_WEB":
                        env.support_clear_h_mm = 0.0
                    env.skew_angle_deg = max(x.skew_angle_deg for x in cl)
                    env.is_two_sided_web = any(x.is_two_sided_web for x in cl)
                    env.in_braced_bay = any(x.in_braced_bay for x in cl)

                    res = design_simple_welded_connection(env, self.cfg, conn_type_override=None)
                    raw_groups.append((bkey, cl, res))

            # ۲) تجمیع هوشمند کارگاهی (Shop Detail Consolidation):
            # هر دو گروه با جزئیات اجرایی دقیقاً یکسان (نوع، مشخصات قطعه، جوش، برش بال و سطل زاویه) در یک دیتیل واحد ادغام می‌شوند!
            consolidated: Dict[Tuple[str, str, bool, int, str, str], Tuple[List[SimpleConnectionDemand], SimpleWeldedResult]] = {}
            for (sup_grp, bsec, is_coped, sk_bkt), cl, res in raw_groups:
                ckey = (res.conn_type, sup_grp, bsec, is_coped, sk_bkt, res.primary_spec, res.weld_spec)
                if ckey in consolidated:
                    prev_cl, prev_res = consolidated[ckey]
                    merged_cl = prev_cl + cl
                    keep_res = res if res.demand.ru_kN >= prev_res.demand.ru_kN else prev_res
                    consolidated[ckey] = (merged_cl, keep_res)
                else:
                    consolidated[ckey] = (list(cl), res)

            prefix_counters: Dict[str, int] = {}
            ordered_items = sorted(consolidated.items(), key=lambda kv: (-len(kv[1][0]), kv[0][0], kv[0][4]))
            for (actual_ctype, sup_grp, _bsec, is_coped, sk_bkt, _, _), (cl, res) in ordered_items:
                pref = SIMPLE_TYPE_PREFIX.get(actual_ctype, "SIMP")
                prefix_counters[pref] = prefix_counters.get(pref, 0) + 1
                tid = f"{pref}-T{prefix_counters[pref]}"
                res.type_id = tid
                gov = max(cl, key=lambda x: x.ru_kN)
                secs_u = sorted(set(x.beam_section for x in cl))
                sec_lbl = secs_u[0] if len(secs_u) == 1 else f"{secs_u[0]} (+{len(secs_u)-1})"
                end_keys = [f"{x.beam_name}@{x.end_tag}" for x in cl]
                tags = [f"{x.story}:{x.beam_label}({x.end_tag})" for x in cl]
                stories_u = sorted(set(x.story for x in cl))
                st_cnts = {}
                for x in cl:
                    st_cnts[x.story] = st_cnts.get(x.story, 0) + 1
                st_cnts = dict(sorted(st_cnts.items(), key=lambda kv: (-kv[1], kv[0])))

                grp = SimpleTypeGroup(
                    type_id=tid, conn_type=actual_ctype, conn_title_fa=res.conn_title_fa,
                    beam_section=sec_lbl, support_kind=res.demand.support_kind, is_coped_top=is_coped,
                    skew_bucket_deg=sk_bkt,
                    member_end_keys=end_keys, member_tags=tags, stories=stories_u, story_counts=st_cnts,
                    member_combos=self._build_member_combos(cl),
                    governing_end_key=f"{gov.beam_name}@{gov.end_tag}",
                    governing_tag=f"{gov.story}:{gov.beam_label}({gov.end_tag})",
                    min_ru_kN=min(x.ru_kN for x in cl),
                    max_ru_kN=max(x.ru_kN for x in cl),
                    design_result=res,
                )
                summary.types.append(grp)
                for x in cl:
                    ek = f"{x.beam_name}@{x.end_tag}"
                    summary.end_to_type_id[ek] = tid
                    summary.beam_to_end_types.setdefault(x.beam_name, {})[x.end_tag] = tid

            summary.types.sort(key=lambda g: (-g.end_count, g.type_id))
            summary.total_types = len(summary.types)
            summary.passed_types = sum(1 for g in summary.types if g.design_result and g.design_result.all_checks_ok)
            summary.failed_types = summary.total_types - summary.passed_types
            self.log.info(
                f"تیپ‌بندی اتصالات مفصلی کامل شد -> {summary.total_pinned_ends} انتهای مفصلی "
                f"(ستون/دیوار: {summary.total_beam_to_col_ends} | تیر-تیر: {summary.total_beam_to_beam_ends} | مورب: {summary.total_skewed_ends}) "
                f"=> {summary.total_types} تیپ ({summary.reduction_pct:.1f}% کاهش تنوع | قبول: {summary.passed_types} | بررسی: {summary.failed_types})"
            )
            return summary

    def merge_types(self, summary: SimpleTypificationSummary, type_ids: List[str]) -> SimpleTypeGroup:
        """ادغام دستی دو یا چند تیپ اتصال مفصلی هم‌خانواده در یک تیپ پوش واحد."""
        targets = [g for g in summary.types if g.type_id in type_ids]
        if len(targets) < 2:
            raise ValueError("برای ادغام دستی حداقل ۲ تیپ اتصال مفصلی انتخاب کنید.")
        if len(set(g.beam_section for g in targets)) > 1:
            raise ValueError("تیپ‌های انتخابی باید دارای مقطع تیر یکسان باشند.")
        sup_grps = set('BEAM_WEB' if g.support_kind == 'BEAM_WEB' else 'COLUMN' for g in targets)
        if len(sup_grps) > 1:
            raise ValueError("ادغام اتصال «تیر به تیر» با «تیر به ستون» مجاز نیست؛ لطفاً فقط تیپ‌های هم‌نوع تکیه‌گاه را ادغام کنید.")

        all_dems = [summary.end_demands[ek] for g in targets for ek in g.member_end_keys if ek in summary.end_demands]
        gov = max(all_dems, key=lambda x: x.ru_kN)
        env = copy.deepcopy(gov)
        env.ru_kN = max(x.ru_kN for x in all_dems)
        env.support_t_mm = min(x.support_t_mm for x in all_dems)
        env.skew_angle_deg = max(x.skew_angle_deg for x in all_dems)
        env.is_coped_top = any(x.is_coped_top for x in all_dems)
        env.is_two_sided_web = any(x.is_two_sided_web for x in all_dems)

        base_grp = max(targets, key=lambda g: g.end_count)
        res = design_simple_welded_connection(env, self.cfg, conn_type_override=base_grp.conn_type)
        res.type_id = base_grp.type_id

        merged = SimpleTypeGroup(
            type_id=base_grp.type_id, conn_type=res.conn_type, conn_title_fa=res.conn_title_fa,
            beam_section=base_grp.beam_section, support_kind=base_grp.support_kind,
            is_coped_top=env.is_coped_top, skew_bucket_deg=max(g.skew_bucket_deg for g in targets),
            member_end_keys=[f"{x.beam_name}@{x.end_tag}" for x in all_dems],
            member_tags=[f"{x.story}:{x.beam_label}({x.end_tag})" for x in all_dems],
            stories=sorted(set(x.story for x in all_dems)),
            story_counts=self._compute_story_counts(summary, [f"{x.beam_name}@{x.end_tag}" for x in all_dems]),
            member_combos=self._build_member_combos(all_dems),
            governing_end_key=f"{gov.beam_name}@{gov.end_tag}",
            governing_tag=f"{gov.story}:{gov.beam_label}({gov.end_tag})",
            min_ru_kN=min(x.ru_kN for x in all_dems), max_ru_kN=max(x.ru_kN for x in all_dems),
            design_result=res,
        )
        drop_ids = set(type_ids)
        summary.types = [g for g in summary.types if g.type_id not in drop_ids] + [merged]
        summary.types.sort(key=lambda g: (-g.end_count, g.type_id))
        for x in all_dems:
            ek = f"{x.beam_name}@{x.end_tag}"
            summary.end_to_type_id[ek] = merged.type_id
            summary.beam_to_end_types.setdefault(x.beam_name, {})[x.end_tag] = merged.type_id
        summary.total_types = len(summary.types)
        summary.passed_types = sum(1 for g in summary.types if g.design_result and g.design_result.all_checks_ok)
        summary.failed_types = summary.total_types - summary.passed_types
        return merged

    def _build_member_combos(self, cl: List[SimpleConnectionDemand]) -> List[Dict[str, Any]]:
        """خلاصه تمام ترکیب‌های واقعی (تیر متصل‌شونده ← تکیه‌گاه) موجود در این تیپ برای انتخاب تعاملی در ۳بعدی."""
        by_pair: Dict[Tuple[str, str, str], List[SimpleConnectionDemand]] = {}
        for x in cl:
            pk = (x.beam_section, x.support_kind, x.support_section or x.support_kind)
            by_pair.setdefault(pk, []).append(x)
        combos: List[Dict[str, Any]] = []
        for (bsec, skind, ssec), items in sorted(by_pair.items(), key=lambda kv: (-len(kv[1]), -max(i.ru_kN for i in kv[1]))):
            rep = max(items, key=lambda i: i.ru_kN)
            combos.append({
                "beam_section": bsec,
                "support_kind": skind,
                "support_section": ssec,
                "count": len(items),
                "max_ru_kN": round(rep.ru_kN, 1),
                "sample_tag": f"{rep.story}:{rep.beam_label}({rep.end_tag})",
                "is_coped_top": rep.is_coped_top,
                "skew_angle_deg": rep.skew_angle_deg,
                "beam_dims": {"d_mm": rep.d_mm, "bf_mm": rep.bf_mm, "tf_mm": rep.tf_mm, "tw_mm": rep.tw_mm},
                "support_dims": {
                    "d_mm": rep.support_d_mm, "bf_mm": rep.support_bf_mm, "tf_mm": rep.support_tf_mm,
                    "support_clear_h_mm": rep.support_clear_h_mm, "support_t_mm": rep.support_t_mm, "support_clear_w_mm": rep.support_clear_w_mm,
                },
            })
        return combos[:25]

    def _compute_story_counts(self, summary: SimpleTypificationSummary, end_keys: List[str]) -> Dict[str, int]:
        counts: Dict[str, int] = {}
        for ek in end_keys:
            dm = summary.end_demands.get(ek)
            if dm:
                counts[dm.story] = counts.get(dm.story, 0) + 1
        return dict(sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])))

    def _audit_group_members(self, summary: SimpleTypificationSummary, grp: SimpleTypeGroup) -> Dict[str, Any]:
        from design.simple_welded import verify_fixed_simple_design_on_member
        res = grp.design_result
        if res is None:
            return {"total": 0, "passed": 0, "failed": 0, "rows": []}
        rows = []
        for ek in grp.member_end_keys:
            dm = summary.end_demands.get(ek)
            if dm is None:
                continue
            rows.append(verify_fixed_simple_design_on_member(res, dm))
        rows.sort(key=lambda r: (r["is_ok"], -r["dcr"]))
        n_fail = sum(1 for r in rows if not r["is_ok"])
        return {
            "total": len(rows),
            "passed": len(rows) - n_fail,
            "failed": n_fail,
            "rows": rows[:150],
            "failed_keys": [f"{r['beam_name']}@{r['end_tag']}" for r in rows if not r["is_ok"]],
        }

    def override_type_connection(
        self,
        summary: SimpleTypificationSummary,
        type_id: str,
        new_conn_type: str,
        steel_grade: str = "AUTO",
    ) -> SimpleTypeGroup:
        """
        تغییر دستی نوع اتصال یک تیپ (بدون سوییچ اجباری!) + کنترل دقیق طراحی جدید روی تک‌تک اعضای متصل به این تیپ.
        """
        grp = summary.get_type(type_id)
        if grp is None:
            raise ValueError(f"تیپ '{type_id}' یافت نشد.")
        all_dems = [summary.end_demands[ek] for ek in grp.member_end_keys if ek in summary.end_demands]
        if not all_dems:
            raise ValueError(f"هیچ عضوی در تیپ '{type_id}' یافت نشد.")

        gov = max(all_dems, key=lambda x: x.ru_kN)
        env = copy.deepcopy(gov)
        env.ru_kN = max(x.ru_kN for x in all_dems)
        sup_ts = sorted(x.support_t_mm for x in all_dems)
        env.support_t_mm = sup_ts[min(len(sup_ts) - 1, int(0.10 * len(sup_ts)))]
        sup_ws = sorted(x.support_clear_w_mm for x in all_dems)
        env.support_clear_w_mm = sup_ws[min(len(sup_ws) - 1, int(0.10 * len(sup_ws)))]
        valid_hs = sorted(x.support_clear_h_mm for x in all_dems if x.support_clear_h_mm >= 0.70 * env.d_mm)
        if valid_hs:
            env.support_clear_h_mm = valid_hs[min(len(valid_hs) - 1, int(0.10 * len(valid_hs)))]
        elif env.support_kind != "BEAM_WEB":
            env.support_clear_h_mm = 0.0
        env.skew_angle_deg = max(x.skew_angle_deg for x in all_dems)
        env.is_two_sided_web = any(x.is_two_sided_web for x in all_dems)

        cfg_use = copy.deepcopy(summary.config)
        sg = (steel_grade or "AUTO").upper()
        if sg == "ST37":
            cfg_use.steel_grade, cfg_use.fy_conn_mpa, cfg_use.fu_conn_mpa = "ST37", 240.0, 370.0
        elif sg == "ST52":
            cfg_use.steel_grade, cfg_use.fy_conn_mpa, cfg_use.fu_conn_mpa = "ST52", 360.0, 520.0

        req_ct = (new_conn_type or grp.conn_type).upper()
        if req_ct == "AUTO":
            res = design_simple_welded_connection(env, cfg_use, conn_type_override=None)
        else:
            res = design_simple_welded_connection(env, cfg_use, conn_type_override=req_ct)
        res.type_id = grp.type_id

        grp.conn_type = res.conn_type
        grp.conn_title_fa = res.conn_title_fa
        grp.design_result = res
        grp.member_audit = self._audit_group_members(summary, grp)
        grp.story_counts = self._compute_story_counts(summary, grp.member_end_keys)

        # اگر کاربر نوع دیگری را اجبار کرده و حتی 1 عضو رد شده باشد، وضعیت کلی را صادقانه نشان می‌دهیم
        summary.passed_types = sum(1 for g in summary.types if g.design_result and g.design_result.all_checks_ok and (not g.member_audit or g.member_audit["failed"] == 0))
        summary.failed_types = summary.total_types - summary.passed_types
        return grp

    def split_failed_from_type(self, summary: SimpleTypificationSummary, type_id: str) -> Tuple[SimpleTypeGroup, Optional[SimpleTypeGroup]]:
        """جداسازی اعضای ردشده از یک تیپ به یک تیپ جدید خودکار (تا اعضای قبول روی طراحی دلخواه کاربر بمانند)."""
        grp = summary.get_type(type_id)
        if grp is None:
            raise ValueError(f"تیپ '{type_id}' یافت نشد.")
        audit = self._audit_group_members(summary, grp)
        fail_set = set(audit.get("failed_keys", []))
        if not fail_set:
            grp.member_audit = audit
            return grp, None
        pass_keys = [ek for ek in grp.member_end_keys if ek not in fail_set]
        if not pass_keys:
            # همه رد شده‌اند — کل تیپ را به AUTO برگردان
            return self.override_type_connection(summary, type_id, "AUTO", "AUTO"), None

        # بروزرسانی تیپ اول فقط با اعضای قبول
        pass_dems = [summary.end_demands[ek] for ek in pass_keys if ek in summary.end_demands]
        grp.member_end_keys = pass_keys
        grp.member_tags = [f"{x.story}:{x.beam_label}({x.end_tag})" for x in pass_dems]
        grp.stories = sorted(set(x.story for x in pass_dems))
        grp.story_counts = self._compute_story_counts(summary, pass_keys)
        grp.member_combos = self._build_member_combos(pass_dems)
        grp.min_ru_kN = min(x.ru_kN for x in pass_dems)
        grp.max_ru_kN = max(x.ru_kN for x in pass_dems)
        gov_p = max(pass_dems, key=lambda x: x.ru_kN)
        grp.governing_end_key = f"{gov_p.beam_name}@{gov_p.end_tag}"
        grp.governing_tag = f"{gov_p.story}:{gov_p.beam_label}({gov_p.end_tag})"
        grp.member_audit = self._audit_group_members(summary, grp)

        # ساخت تیپ جدید برای اعضای ردشده با AUTO
        fail_dems = [summary.end_demands[ek] for ek in sorted(fail_set) if ek in summary.end_demands]
        gov_f = max(fail_dems, key=lambda x: x.ru_kN)
        env_f = copy.deepcopy(gov_f)
        env_f.ru_kN = max(x.ru_kN for x in fail_dems)
        res_f = design_simple_welded_connection(env_f, summary.config, conn_type_override=None)
        pref = SIMPLE_TYPE_PREFIX.get(res_f.conn_type, "SIMP")
        existing_ids = set(g.type_id for g in summary.types)
        n_idx = 1
        while f"{pref}-T{n_idx}" in existing_ids:
            n_idx += 1
        new_tid = f"{pref}-T{n_idx}"
        res_f.type_id = new_tid
        f_keys = [f"{x.beam_name}@{x.end_tag}" for x in fail_dems]
        new_grp = SimpleTypeGroup(
            type_id=new_tid, conn_type=res_f.conn_type, conn_title_fa=res_f.conn_title_fa,
            beam_section=grp.beam_section, support_kind=res_f.demand.support_kind,
            is_coped_top=any(x.is_coped_top for x in fail_dems),
            skew_bucket_deg=grp.skew_bucket_deg,
            member_end_keys=f_keys,
            member_tags=[f"{x.story}:{x.beam_label}({x.end_tag})" for x in fail_dems],
            stories=sorted(set(x.story for x in fail_dems)),
            story_counts=self._compute_story_counts(summary, f_keys),
            member_combos=self._build_member_combos(fail_dems),
            governing_end_key=f"{gov_f.beam_name}@{gov_f.end_tag}",
            governing_tag=f"{gov_f.story}:{gov_f.beam_label}({gov_f.end_tag})",
            min_ru_kN=min(x.ru_kN for x in fail_dems),
            max_ru_kN=max(x.ru_kN for x in fail_dems),
            design_result=res_f,
        )
        new_grp.member_audit = self._audit_group_members(summary, new_grp)
        summary.types.append(new_grp)
        for x in fail_dems:
            ek = f"{x.beam_name}@{x.end_tag}"
            summary.end_to_type_id[ek] = new_tid
            summary.beam_to_end_types.setdefault(x.beam_name, {})[x.end_tag] = new_tid
        summary.types.sort(key=lambda g: (-g.end_count, g.type_id))
        summary.total_types = len(summary.types)
        summary.passed_types = sum(1 for g in summary.types if g.design_result and g.design_result.all_checks_ok and (not g.member_audit or g.member_audit["failed"] == 0))
        summary.failed_types = summary.total_types - summary.passed_types
        return grp, new_grp
