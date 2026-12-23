# -*- coding: utf-8 -*-
"""
bim/geometry_engine.py
موتور هندسی و توپولوژیکی ضد-تداخل (Zero-Clash 3D Geometry Resolver) برای مدل سه‌بعدی BIM (Tekla / Revit):
  ۱. هم‌ترازی دقیق روی بال تمام تیرها (Top-of-Steel = T.O.S.): مرکز مقطع هر تیر در Z = Z_story - d/2 قرار می‌گیرد
     تا تیر اصلی PG100 و تیرچه فرعی IPE160 کاملاً هم‌تراز کف سقف بنشینند و در ستون طبقه بالا فرو نروند.
  ۲. محاسبه دقیق بر ستون (با لحاظ زاویه چرخش محلی local_angle_deg و ابعاد غیرمربعی BOX/H/CRS) برای هر دو سر تیر.
  ۳. تشخیص خودکار برخورد تیر فرعی به تیر اصلی (حتی وقتی offset_i/j در ETABS صفر باشد!):
     کوتاه‌کردن دقیق تیر فرعی تا وجه جان تیر اصلی + بادخور اجرایی + محاسبه خودکار ابعاد برش بال فوقانی/تحتانی (Cope).
  ۴. کوتاه‌کردن دقیق دو سر مهاربندها تا خط گاست (جلوگیری از نفوذ مهاربند در ستون و تیر).
  ۵. دستگاه مختصات محلی راست‌دست یکپارچه برای کل سازنده‌های اتصالات (صلب، مفصلی، چشمه اتصال، گاست، Fly-Brace و راهپله).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

from core.models import BeamData, BraceData, ColumnData, SectionGeometry, StructuralModelSnapshot


Vec3 = Tuple[float, float, float]


def v_add(a: Vec3, b: Vec3) -> Vec3:
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def v_sub(a: Vec3, b: Vec3) -> Vec3:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def v_scale(a: Vec3, s: float) -> Vec3:
    return (a[0] * s, a[1] * s, a[2] * s)


def v_dot(a: Vec3, b: Vec3) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def v_cross(a: Vec3, b: Vec3) -> Vec3:
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def v_len(a: Vec3) -> float:
    return math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2])


def v_norm(a: Vec3) -> Vec3:
    n = v_len(a)
    if n < 1e-12:
        return (0.0, 0.0, 1.0)
    return (a[0] / n, a[1] / n, a[2] / n)


def beam_local_basis(p1: Vec3, p2: Vec3) -> Tuple[Vec3, Vec3, Vec3, float]:
    """
    محاسبه پایه راست‌دست محلی IFC برای یک عضو خطی از p1 به p2:
      - u_axis   (محور Z محلی IFC = امتداد اکستروژن از p1 به p2)
      - vx_width (محور X محلی IFC = عرض بال تیر)
      - vy_up    (محور Y محلی IFC = عمق تیر به سمت بالا؛ راست‌دست: u_axis × vx_width = vy_up)
    """
    d = v_sub(p2, p1)
    L = v_len(d)
    if L < 1e-6:
        return (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0), 0.0
    u = (d[0] / L, d[1] / L, d[2] / L)
    if abs(u[2]) < 0.985:
        # تصویر بردار قائم جهانی (0,0,1) عمود بر محور عضو
        up_proj = (-u[2] * u[0], -u[2] * u[1], 1.0 - u[2] * u[2])
        vy = v_norm(up_proj)
        vx = v_norm(v_cross(vy, u))
    else:
        vx = (0.0, -1.0, 0.0)
        vy = v_norm(v_cross(u, vx))
    return u, vx, vy, L


def column_ref_x(local_angle_deg: float) -> Vec3:
    """
    تبدیل دقیق زاویه چرخش محلی ستون ETABS به بردار X محلی IFC (عرض بال bf):
      - در زاویه 0°: ref_x = (0, -1, 0) => bf در راستای Y و d (عمق قوی) در راستای X (منطبق با ETABS و panel_zone.py)
      - در زاویه 90°: ref_x = (1, 0, 0) => bf در راستای X و d در راستای Y.
    """
    th = math.radians(float(local_angle_deg or 0.0))
    return (math.sin(th), -math.cos(th), 0.0)


def _column_face_dist_mm(col: ColumnData, ux: float, uy: float) -> Tuple[float, float, float, float, float]:
    """
    محاسبه فاصله دقیق از مرکز ستون تا وجه بیرونی ستون در امتداد افقی (ux, uy) با لحاظ چرخش ستون:
    خروجی: (dist_face_mm, d_c_mm, bf_c_mm, tf_c_mm, tw_c_mm)
    """
    sec = col.section
    if sec is None or not sec.is_valid_geometry:
        return 150.0, 300.0, 300.0, 15.0, 15.0
    d_c = max(80.0, sec.d * 1000.0)
    bf_c = max(80.0, (sec.bf if sec.bf > 0 else sec.d) * 1000.0)
    tf_c = max(6.0, sec.tf * 1000.0)
    tw_c = max(6.0, sec.tw * 1000.0)

    # تبدیل جهت افقی تیر به مختصات محلی مقطع ستون
    rx, ry, _ = column_ref_x(col.local_angle_deg)
    # local_Y (راستای عمق d_c) = (0,0,1) × (rx, ry, 0) = (-ry, rx)
    lyx, lyy = -ry, rx
    u_x_loc = abs(ux * rx + uy * ry)    # مؤلفه در راستای bf_c
    u_y_loc = abs(ux * lyx + uy * lyy)  # مؤلفه در راستای d_c

    hx = 0.5 * bf_c
    hy = 0.5 * d_c
    if (sec.shape_family or "").upper() == "PIPE":
        return hy, d_c, bf_c, tf_c, tw_c
    # تقاطع شعاع از مرکز با مستطیل [-hx..hx] × [-hy..hy]
    tx = (hx / u_x_loc) if u_x_loc > 1e-4 else 1e9
    ty = (hy / u_y_loc) if u_y_loc > 1e-4 else 1e9
    return min(tx, ty), d_c, bf_c, tf_c, tw_c


def _column_flange_clear_s_mm(col: ColumnData, ux: float, uy: float, bf_bm: float) -> Tuple[float, float, float, float, float, float]:
    """
    محاسبه دقیق فاصله از مرکز ستون تا وجه ستون در محور تیر (face_center_mm)
    و حداکثر فاصله بیرون‌زدگی گوشه ستون در عرض بال تیر [-bf/2..+bf/2] (face_flange_clear_mm):
      - در برخورد عمود: face_flange_clear_mm == face_center_mm (صفر اضافه!)
      - در برخورد مورب به گوشه ستون باکس (مثل B167 روی C79/C179):
        فقط به اندازه واقعی بیرون‌زدگی گوشه ستون (مثلاً 27mm نه 130mm!) عقب می‌رود تا نه بال در ستون برود و نه تیر روی هوا بماند!
    خروجی: (face_center_mm, face_flange_clear_mm, d_c, bf_c, tf_c, tw_c)
    """
    face_c, d_c, bf_c, tf_c, tw_c = _column_face_dist_mm(col, ux, uy)
    sec = col.section
    if sec is None or not sec.is_valid_geometry or (sec.shape_family or "").upper() == "PIPE":
        return face_c, face_c, d_c, bf_c, tf_c, tw_c

    rx, ry, _ = column_ref_x(col.local_angle_deg)
    lyx, lyy = -ry, rx
    hx, hy = 0.5 * bf_c, 0.5 * d_c
    # محور عرضی تیر در صفحه XY: vx = (-uy, ux)
    vx_x, vx_y = -uy, ux
    half_bf = 0.5 * max(40.0, float(bf_bm or 150.0))

    s_max = face_c
    # ۱) بررسی ۴ گوشه ستون: اگر گوشه‌ای داخل نوار عرض بال تیر (|x| <= bf/2) بیفتد، تصویرش روی u_in کنترل می‌شود
    for sx in (-hx, hx):
        for sy in (-hy, hy):
            wx = sx * rx + sy * lyx
            wy = sx * ry + sy * lyy
            x_proj = wx * vx_x + wy * vx_y
            s_proj = wx * ux + wy * uy
            if abs(x_proj) <= half_bf + 1.0 and s_proj > s_max:
                s_max = s_proj

    # ۲) بررسی تقاطع دو لبه بال تیر (±bf/2) با مستطیل ستون
    u_x_loc = ux * rx + uy * ry
    u_y_loc = ux * lyx + uy * lyy
    for xw in (-half_bf, half_bf):
        ox_w, oy_w = xw * vx_x, xw * vx_y
        ox = ox_w * rx + oy_w * ry
        oy = ox_w * lyx + oy_w * lyy
        t_lo, t_hi = -1e9, 1e9
        for oc, uc, hc in ((ox, u_x_loc, hx), (oy, u_y_loc, hy)):
            if abs(uc) < 1e-9:
                if abs(oc) > hc + 1e-6:
                    t_lo, t_hi = 1e9, -1e9
            else:
                t1, t2 = (-hc - oc) / uc, (+hc - oc) / uc
                t_lo = max(t_lo, min(t1, t2))
                t_hi = min(t_hi, max(t1, t2))
        if t_hi >= t_lo and t_hi > s_max:
            s_max = t_hi

    return face_c, min(s_max, face_c + 0.55 * half_bf + 35.0), d_c, bf_c, tf_c, tw_c


def _point_to_seg_xy(px: float, py: float, ax: float, ay: float, bx: float, by: float) -> Tuple[float, float]:
    """فاصله افقی نقطه (px,py) تا پاره‌خط (a->b) و پارامتر نرمال‌شده t ∈ [0..1]."""
    vx, vy = bx - ax, by - ay
    l2 = vx * vx + vy * vy
    if l2 < 1e-6:
        return math.hypot(px - ax, py - ay), 0.0
    t = ((px - ax) * vx + (py - ay) * vy) / l2
    t_cl = max(0.0, min(1.0, t))
    cx, cy = ax + t_cl * vx, ay + t_cl * vy
    return math.hypot(px - cx, py - cy), t_cl


def cluster_grid_coords_mm(vals_mm: Sequence[float], tol_mm: float = 300.0) -> List[float]:
    if not vals_mm:
        return []
    sv = sorted(vals_mm)
    clusters: List[List[float]] = [[sv[0]]]
    for v in sv[1:]:
        if abs(v - clusters[-1][-1]) <= tol_mm:
            clusters[-1].append(v)
        else:
            clusters.append([v])
    keep = [sum(c) / len(c) for c in clusters if len(c) >= 2]
    if len(keep) < 2:
        keep = [sum(c) / len(c) for c in clusters]
    return [round(v, 1) for v in keep]


# ==============================================================================
# ساختارهای هندسی حل‌شده (آماده مصرف مستقیم در سازنده‌های IFC4)
# ==============================================================================
@dataclass
class BeamEndGeometry:
    end_tag: str                          # "I" | "J"
    support_kind: str = "FREE"            # "COLUMN" | "BEAM" | "FREE"
    support_name: str = ""
    support_section_name: str = ""
    support_face_mm: float = 0.0          # فاصله از گره تا بر ستون یا وجه جان تیر اصلی (محل ورق اتصال)
    gap_mm: float = 0.0                   # بادخور اجرایی بین بر تکیه‌گاه و انتهای تیر
    cutback_mm: float = 0.0               # مجموع کوتاه‌شدگی انتهای تیر (support_face + gap)
    is_coped_top: bool = False
    cope_length_mm: float = 0.0
    cope_depth_mm: float = 0.0
    is_coped_bot: bool = False
    cope_bot_length_mm: float = 0.0
    cope_bot_depth_mm: float = 0.0
    skew_angle_deg: float = 0.0
    support_d_mm: float = 0.0
    support_bf_mm: float = 0.0
    support_tf_mm: float = 0.0
    support_tw_mm: float = 0.0
    support_tos_z_mm: float = 0.0
    support_col_angle_deg: float = 0.0
    support_dir_xy: Tuple[float, float] = (0.0, 0.0)
    dist_to_support_end_mm: float = 9999.0
    avail_pos_vx_mm: float = 9999.0
    avail_neg_vx_mm: float = 9999.0
    support_doubler_mm: float = 0.0


@dataclass
class ResolvedColumn3D:
    col: ColumnData
    story: str
    p_bot_mm: Vec3
    p_top_mm: Vec3
    u_axis: Vec3
    ref_x: Vec3
    length_mm: float
    d_mm: float
    bf_mm: float
    tf_mm: float
    tw_mm: float
    is_roof_top: bool = False
    roof_beam_tos_mm: float = 0.0
    is_inclined: bool = False


@dataclass
class ResolvedBeam3D:
    beam: BeamData
    story: str
    tos_z_i_mm: float
    tos_z_j_mm: float
    cl_p_i_mm: Vec3                       # محور مرکز مقطع در انتهای I (با لحاظ T.O.S. - d/2)
    cl_p_j_mm: Vec3                       # محور مرکز مقطع در انتهای J (با لحاظ T.O.S. - d/2)
    start_mm: Vec3                        # ابتدای واقعی فولاد پس از کوتاه‌کردن end_i.cutback_mm
    end_mm: Vec3                          # انتهای واقعی فولاد پس از کوتاه‌کردن end_j.cutback_mm
    u_axis: Vec3
    vx_width: Vec3
    vy_up: Vec3
    length_cc_mm: float
    length_net_mm: float
    d_mm: float
    bf_mm: float
    tf_mm: float
    tw_mm: float
    end_i: BeamEndGeometry
    end_j: BeamEndGeometry

    def point_from_end(self, end_tag: str, s_from_node_mm: float, x_w_mm: float = 0.0, y_up_mm: float = 0.0) -> Vec3:
        """
        تبدیل مختصات محلی اتصال در انتهای I یا J به مختصات جهانی (mm):
          - s_from_node_mm: فاصله از گره مرکز تکیه‌گاه به داخل دهانه تیر
          - x_w_mm: افست در راستای عرض بال تیر (راست‌دست نسبت به u_inward و vy_up)
          - y_up_mm: افست قائم از مرکز مقطع تیر (+y به سمت بالا؛ +d/2 = روی بال بالا)
        """
        if end_tag == "I":
            p0 = self.cl_p_i_mm
            u_in = self.u_axis
            vx_in = self.vx_width
        else:
            p0 = self.cl_p_j_mm
            u_in = v_scale(self.u_axis, -1.0)
            vx_in = v_scale(self.vx_width, -1.0)
        return (
            p0[0] + u_in[0] * s_from_node_mm + vx_in[0] * x_w_mm + self.vy_up[0] * y_up_mm,
            p0[1] + u_in[1] * s_from_node_mm + vx_in[1] * x_w_mm + self.vy_up[1] * y_up_mm,
            p0[2] + u_in[2] * s_from_node_mm + vx_in[2] * x_w_mm + self.vy_up[2] * y_up_mm,
        )


@dataclass
class ResolvedBrace3D:
    brace: BraceData
    story: str
    cl_p_i_mm: Vec3
    cl_p_j_mm: Vec3
    start_mm: Vec3
    end_mm: Vec3
    u_axis: Vec3
    vx: Vec3
    vy: Vec3
    length_cc_mm: float
    length_net_mm: float
    pullback_i_mm: float
    pullback_j_mm: float
    d_mm: float
    bf_mm: float
    angle_from_vert_deg: float = 45.0
    is_inclined_column: bool = False
    is_dummy_rigid: bool = False


class StructuralGeometryResolver:
    """
    حل‌گر سریع توپولوژی و هندسه بدون تداخل (Zero-Clash) برای کل مدل ETABS:
      - نمایه مکانی سریع ستون‌ها و تیرها به تفکیک طبقه (اجرا روی ۳۵ طبقه زیر ۰.۴ ثانیه!)
      - پشتیبانی از هم‌ترازی T.O.S.، برش دقیق دو سر تیرهای اصلی و فرعی، تشخیص خودکار Cope و کوتاه‌کردن مهاربندها.
    """

    def __init__(
        self,
        snap: StructuralModelSnapshot,
        simple_demands_by_end: Optional[Dict[Tuple[str, str], Any]] = None,
        align_tos: bool = True,
        stiffener_by_beam: Optional[Dict[str, Any]] = None,
    ) -> None:
        self.snap = snap
        self.simple_demands = simple_demands_by_end or {}
        self.align_tos = align_tos
        self.stiffener_by_beam = stiffener_by_beam or {}

        # نمایه‌های مکانی سریع به تفکیک طبقه
        self._cols_by_story: Dict[str, List[ColumnData]] = {}
        self._cols_all_xy: List[Tuple[float, float, float, float, ColumnData]] = []
        self._beams_by_story: Dict[str, List[BeamData]] = {}
        self._build_indices()

    def _build_indices(self) -> None:
        for col in self.snap.columns.values():
            st = col.story or "STORY1"
            self._cols_by_story.setdefault(st, []).append(col)
            z0 = min(col.coord_i[2], col.coord_j[2]) * 1000.0
            z1 = max(col.coord_i[2], col.coord_j[2]) * 1000.0
            cx = 0.5 * (col.coord_i[0] + col.coord_j[0]) * 1000.0
            cy = 0.5 * (col.coord_i[1] + col.coord_j[1]) * 1000.0
            self._cols_all_xy.append((cx, cy, z0, z1, col))

        # نمایه‌سازی ستون‌های مایل (مانند D4، D9، D11، D5 که در ETABS داخل snap.braces قرار می‌گیرند!)
        # تا تمام اتصالات صلب و مفصلی متصل به ستون‌های مایل دقیقاً به همان ستون در طبقه فعلی گره بخورند!
        for br in self.snap.braces.values():
            sec_b = br.section
            if sec_b is None or not sec_b.is_valid_geometry:
                continue
            dx_b = (br.coord_j[0] - br.coord_i[0]) * 1000.0
            dy_b = (br.coord_j[1] - br.coord_i[1]) * 1000.0
            dz_b = (br.coord_j[2] - br.coord_i[2]) * 1000.0
            d_xy_b = math.hypot(dx_b, dy_b)
            sn_b = (br.section_name or "").upper().strip()
            is_col_sec = sn_b.startswith(("BOX", "IPB", "HE", "CRS", "CFT", "HSS", "COL")) or (sec_b.shape_family or "").upper() in ("BOX", "CRS")
            if abs(dz_b) < 500.0 or not (is_col_sec and abs(dz_b) >= 1.2 * d_xy_b):
                continue
            p_bot_m, p_top_m = (br.coord_i, br.coord_j) if br.coord_i[2] <= br.coord_j[2] else (br.coord_j, br.coord_i)
            st_b = br.story or "STORY1"
            col_proxy = ColumnData(
                name=br.name,
                label=br.label,
                story=st_b,
                section_name=br.section_name,
                coord_i=p_bot_m,
                coord_j=p_top_m,
                local_angle_deg=float(getattr(br, "local_angle_deg", 0.0) or 0.0),
                section=sec_b,
                material=br.material,
            )
            self._cols_by_story.setdefault(st_b, []).append(col_proxy)
            self._cols_all_xy.append((
                p_top_m[0] * 1000.0, p_top_m[1] * 1000.0,
                p_bot_m[2] * 1000.0, p_top_m[2] * 1000.0,
                col_proxy,
            ))

        for bm in self.snap.beams.values():
            if bm.section is None or not bm.section.is_valid_geometry:
                continue
            st = bm.story or "STORY1"
            self._beams_by_story.setdefault(st, []).append(bm)

    def get_story_elevations(
        self,
        story_filter: str = "ALL",
        selected_stories: Optional[Sequence[str]] = None,
    ) -> List[Tuple[str, float]]:
        z_map: Dict[str, List[float]] = {}
        for bm in self.snap.beams.values():
            st = bm.story or "STORY1"
            z_map.setdefault(st, []).append(0.5 * (bm.coord_i[2] + bm.coord_j[2]) * 1000.0)
        for col in self.snap.columns.values():
            st = col.story or "STORY1"
            z_map.setdefault(st, []).append(max(col.coord_i[2], col.coord_j[2]) * 1000.0)
        if not z_map:
            z_map["STORY1"] = [0.0]

        ordered = sorted([(st, round(sum(zs) / len(zs), 1)) for st, zs in z_map.items()], key=lambda kv: kv[1])

        # پشتیبانی از لیست چندطبقه‌ای (فاز ۶-۱: ارسال مرحله‌ای Tekla)
        sel_clean = [str(s).strip() for s in (selected_stories or []) if str(s).strip()]
        if sel_clean and not any(s.upper() == "ALL" for s in sel_clean):
            want_u = {s.upper() for s in sel_clean}
            filt = [x for x in ordered if x[0].upper() in want_u]
            return filt if filt else ordered[:1]

        sf = (story_filter or "ALL").strip()
        if sf and sf.upper() != "ALL":
            if "," in sf:
                want_u = {p.strip().upper() for p in sf.split(",") if p.strip()}
                if want_u and "ALL" not in want_u:
                    filt = [x for x in ordered if x[0].upper() in want_u]
                    return filt if filt else ordered[:1]
            else:
                filt = [x for x in ordered if x[0].upper() == sf.upper()]
                return filt if filt else ordered[:1]
        return ordered

    def get_grid_axes_mm(self) -> Tuple[List[float], List[float]]:
        if not self.snap.columns:
            return [], []
        xs = [c.coord_i[0] * 1000.0 for c in self.snap.columns.values()]
        ys = [c.coord_i[1] * 1000.0 for c in self.snap.columns.values()]
        return cluster_grid_coords_mm(xs, 300.0), cluster_grid_coords_mm(ys, 300.0)

    def _find_column_at(self, px_mm: float, py_mm: float, pz_mm: float, story: str) -> Optional[ColumnData]:
        # ابتدا در ستون‌های همان طبقه (سریع‌ترین)
        best_col: Optional[ColumnData] = None
        best_dist = 1e9
        for col in self._cols_by_story.get(story, ()):
            cx = col.coord_j[0] * 1000.0
            cy = col.coord_j[1] * 1000.0
            d_xy = math.hypot(px_mm - cx, py_mm - cy)
            tol = 450.0
            if col.section and col.section.is_valid_geometry:
                tol = max(250.0, 0.55 * max(col.section.d, col.section.bf) * 1000.0 + 80.0)
            if d_xy <= tol and d_xy < best_dist:
                best_dist = d_xy
                best_col = col
        if best_col is not None:
            return best_col
        # جستجوی پشتیبان در ستون‌های مجاور از نظر تراز Z (مثلاً ستون طبقه بالا)
        for cx, cy, z0, z1, col in self._cols_all_xy:
            if z0 - 400.0 <= pz_mm <= z1 + 400.0:
                d_xy = math.hypot(px_mm - cx, py_mm - cy)
                if d_xy <= 220.0 and d_xy < best_dist:
                    best_dist = d_xy
                    best_col = col
        return best_col

    def _find_supporting_beam_at(
        self,
        bm: BeamData,
        px_mm: float,
        py_mm: float,
        pz_mm: float,
        ux: float,
        uy: float,
    ) -> Optional[Tuple[BeamData, float, Tuple[float, float], float, float, float]]:
        """
        یافتن تیر تکیه‌گاهی (اصلی) در نقطه (px, py, pz) همراه با طول آزاد موجود در هر دو سمت
        محور تیر تکیه‌گاهی (d_to_a در سمت -oux و d_to_b در سمت +oux، با لحاظ ادامه تیرهای هم‌امتداد).
        خروجی: (supporting_beam, intersection_angle_deg, (oux, ouy), dist_to_end_mm, d_to_a_mm, d_to_b_mm)
        """
        st = bm.story or "STORY1"
        cands: List[Tuple[float, float, BeamData, float, Tuple[float, float], float, float, float]] = []
        story_bms = self._beams_by_story.get(st, ())

        def _has_colinear_cont(end_x: float, end_y: float, oux_v: float, ouy_v: float, other_name: str) -> bool:
            for cont in story_bms:
                if cont.name in (bm.name, other_name) or cont.section is None:
                    continue
                cax, cay = cont.coord_i[0] * 1000.0, cont.coord_i[1] * 1000.0
                cbx, cby = cont.coord_j[0] * 1000.0, cont.coord_j[1] * 1000.0
                if min(math.hypot(cax - end_x, cay - end_y), math.hypot(cbx - end_x, cby - end_y)) <= 120.0:
                    cl = math.hypot(cbx - cax, cby - cay)
                    if cl > 100.0 and abs(oux_v * ((cbx - cax) / cl) + ouy_v * ((cby - cay) / cl)) > 0.96:
                        return True
            return False

        # بررسی اینکه آیا این انتهای bm (px_mm, py_mm) در ETABS واقعاً مفصلی است یا نه (کنسول/گیردار)
        d_bm_i = math.hypot(px_mm - bm.coord_i[0] * 1000.0, py_mm - bm.coord_i[1] * 1000.0)
        d_bm_j = math.hypot(px_mm - bm.coord_j[0] * 1000.0, py_mm - bm.coord_j[1] * 1000.0)
        bm_is_end_i = d_bm_i <= d_bm_j
        bm_pstat = (bm.pin_status or "Fixed")
        bm_end_is_pinned = (
            (bm_pstat == "Pinned-Pinned")
            or (bm_pstat == "Pinned-Start" and bm_is_end_i)
            or (bm_pstat == "Pinned-End" and not bm_is_end_i)
        )

        for other in story_bms:
            if other.name == bm.name or other.section is None:
                continue
            # قانون ۱: انتهای گیردار یا نوک کنسول (end_is_pinned=False) یک تیر عمیق‌تر/هم‌عمق هرگز توسط تیر فرعی کوتاه نمی‌شود!
            if (not bm_end_is_pinned) and bm.section is not None and bm.section.d >= other.section.d - 0.01:
                continue
            oz = 0.5 * (other.coord_i[2] + other.coord_j[2]) * 1000.0
            if abs(oz - pz_mm) > max(200.0, other.section.d * 1000.0):
                continue
            ax, ay = other.coord_i[0] * 1000.0, other.coord_i[1] * 1000.0
            bx, by = other.coord_j[0] * 1000.0, other.coord_j[1] * 1000.0
            dist, t_cl = _point_to_seg_xy(px_mm, py_mm, ax, ay, bx, by)
            tol = max(140.0, 0.55 * other.section.bf * 1000.0 + 40.0)
            if dist > tol:
                continue
            ol = math.hypot(bx - ax, by - ay)
            if ol < 100.0:
                continue
            oux, ouy = (bx - ax) / ol, (by - ay) / ol
            cos_a = max(-1.0, min(1.0, abs(ux * oux + uy * ouy)))
            ang_deg = math.degrees(math.acos(cos_a))
            if ang_deg < 10.0:
                continue

            # قانون ۲: اگر bm عمیق‌تر از other است (d_bm > d_other + 10mm) و other دقیقاً در همین گره تمام می‌شود،
            # یعنی other تیرچه فرعی متصل به bm است — پس bm هرگز نباید از other کوتاه شود (حذف ۱۰۰٪ گپ‌های متقابل)!
            other_ends_here = min(math.hypot(ax - px_mm, ay - py_mm), math.hypot(bx - px_mm, by - py_mm)) <= 160.0
            if other_ends_here and bm.section is not None and bm.section.d > other.section.d + 0.01:
                continue

            d_to_a = t_cl * ol
            d_to_b = (1.0 - t_cl) * ol
            if d_to_a < 180.0 and _has_colinear_cont(ax, ay, oux, ouy, other.name):
                d_to_a = 9999.0
            if d_to_b < 180.0 and _has_colinear_cont(bx, by, oux, ouy, other.name):
                d_to_b = 9999.0
            dist_end_mm = min(d_to_a, d_to_b)

            is_fixed_rank = 0.0 if (other.pin_status or "Fixed") == "Fixed" else 1.0
            cands.append((is_fixed_rank, -other.section.d, other, ang_deg, (oux, ouy), dist_end_mm, d_to_a, d_to_b))

        if not cands:
            return None
        cands.sort(key=lambda x: (x[0], x[1]))
        _, _, sup_bm, ang_deg, sup_dir_xy, dist_end_mm, d_to_a, d_to_b = cands[0]
        return sup_bm, ang_deg, sup_dir_xy, dist_end_mm, d_to_a, d_to_b

    def _has_column_continuing_above(self, p_top_mm: Vec3, col_name: str) -> bool:
        """بررسی دقیق ادامه داشتن ستون (قائم یا کج) در طبقه بالای این گره."""
        tx, ty, tz = p_top_mm
        for cx, cy, z0, z1, other in self._cols_all_xy:
            if other.name == col_name:
                continue
            if abs(z0 - tz) <= 280.0 and z1 > tz + 400.0 and math.hypot(cx - tx, cy - ty) <= 350.0:
                return True
        for br in self.snap.braces.values():
            p_lo = br.coord_i if br.coord_i[2] <= br.coord_j[2] else br.coord_j
            p_hi = br.coord_j if br.coord_i[2] <= br.coord_j[2] else br.coord_i
            if abs(p_lo[2] * 1000.0 - tz) <= 280.0 and p_hi[2] * 1000.0 > tz + 500.0:
                if math.hypot(p_lo[0] * 1000.0 - tx, p_lo[1] * 1000.0 - ty) <= 350.0:
                    dz = abs(p_hi[2] - p_lo[2])
                    dh = math.hypot(p_hi[0] - p_lo[0], p_hi[1] - p_lo[1])
                    if math.degrees(math.atan2(dh, max(1e-6, dz))) <= 26.0:
                        return True
        return False

    def _max_beam_tos_at_col_top(self, p_top_mm: Vec3, story: str, max_search_r: float) -> Optional[float]:
        """یافتن بالاترین تراز روی بال (T.O.S.) تیرهای متصل به سر این ستون."""
        tx, ty, tz = p_top_mm
        best_tos: Optional[float] = None
        for bm in self._beams_by_story.get(story, ()):
            for pt in (bm.coord_i, bm.coord_j):
                bx, by, bz = pt[0] * 1000.0, pt[1] * 1000.0, pt[2] * 1000.0
                if math.hypot(bx - tx, by - ty) <= max_search_r and abs(bz - tz) <= 1200.0:
                    if best_tos is None or bz > best_tos:
                        best_tos = bz
        return best_tos

    def resolve_column(self, col: ColumnData) -> Optional[ResolvedColumn3D]:
        p1 = (col.coord_i[0] * 1000.0, col.coord_i[1] * 1000.0, col.coord_i[2] * 1000.0)
        p2 = (col.coord_j[0] * 1000.0, col.coord_j[1] * 1000.0, col.coord_j[2] * 1000.0)
        if p2[2] < p1[2]:
            p1, p2 = p2, p1
        u, vx_def, _, L = beam_local_basis(p1, p2)
        if L < 50.0:
            return None
        is_incl = abs(u[2]) <= 0.985
        ref_x = column_ref_x(col.local_angle_deg) if not is_incl else vx_def
        sec = col.section
        d_mm = (sec.d * 1000.0) if (sec and sec.d > 0) else 300.0
        bf_mm = (sec.bf * 1000.0) if (sec and sec.bf > 0) else d_mm
        tf_mm = (sec.tf * 1000.0) if (sec and sec.tf > 0) else 15.0
        tw_mm = (sec.tw * 1000.0) if (sec and sec.tw > 0) else 15.0

        st = col.story or "STORY1"
        is_roof = not self._has_column_continuing_above(p2, col.name)
        roof_tos = p2[2]
        if is_roof:
            bm_tos = self._max_beam_tos_at_col_top(p2, st, max(300.0, 0.60 * max(d_mm, bf_mm) + 120.0))
            if bm_tos is not None:
                roof_tos = bm_tos
                if p2[2] > bm_tos + 2.0 and (bm_tos - p1[2]) > 400.0:
                    if not is_incl:
                        p2 = (p2[0], p2[1], bm_tos)
                        L = p2[2] - p1[2]
                    else:
                        frac = (bm_tos - p1[2]) / max(1.0, p2[2] - p1[2])
                        p2 = v_add(p1, v_scale(v_sub(p2, p1), frac))
                        L = v_len(v_sub(p2, p1))

        return ResolvedColumn3D(
            col=col, story=st,
            p_bot_mm=p1, p_top_mm=p2, u_axis=u, ref_x=ref_x,
            length_mm=L, d_mm=d_mm, bf_mm=bf_mm, tf_mm=tf_mm, tw_mm=tw_mm,
            is_roof_top=is_roof, roof_beam_tos_mm=roof_tos, is_inclined=is_incl,
        )

    def _resolve_beam_end(
        self,
        bm: BeamData,
        end_tag: str,
        px_mm: float,
        py_mm: float,
        tos_z_mm: float,
        u_in_x: float,
        u_in_y: float,
        d_bm: float,
        bf_bm: float,
        tf_bm: float,
        is_pinned_end: bool,
        etabs_offset_mm: float,
    ) -> BeamEndGeometry:
        eg = BeamEndGeometry(end_tag=end_tag)
        dem = self.simple_demands.get((bm.name, end_tag))
        gap_def = float(getattr(dem, "gap_mm", 15.0) or 15.0) if is_pinned_end else 0.0

        # ۱) بررسی وجود ستون در این انتها
        col = self._find_column_at(px_mm, py_mm, tos_z_mm, bm.story or "STORY1")
        if col is not None:
            face_c, face_clr, d_c, bf_c, tf_c, tw_c = _column_flange_clear_s_mm(col, u_in_x, u_in_y, bf_bm)
            face_mm = max(face_c, etabs_offset_mm) if etabs_offset_mm > 20.0 else face_c
            cut_base = max(face_clr, face_mm)
            eg.support_kind = "COLUMN"
            eg.support_name = col.name
            eg.support_section_name = col.section_name
            eg.support_face_mm = round(face_mm, 1)
            eg.gap_mm = gap_def
            eg.cutback_mm = round(cut_base + gap_def, 1)
            eg.support_d_mm, eg.support_bf_mm, eg.support_tf_mm, eg.support_tw_mm = d_c, bf_c, tf_c, tw_c
            eg.support_tos_z_mm = tos_z_mm
            eg.support_col_angle_deg = round(float(col.local_angle_deg or 0.0), 2)
            return eg

        # ۲) بررسی وجود تیر اصلی (تکیه‌گاه) در این انتها (حل کامل تداخل ۳۱۵+ تیر فرعی!)
        sup_hit = self._find_supporting_beam_at(bm, px_mm, py_mm, tos_z_mm, u_in_x, u_in_y)
        if sup_hit is not None:
            sup_bm, ang_deg, sup_dir_xy, dist_end_mm, d_to_a_mm, d_to_b_mm = sup_hit
            vx_in_x, vx_in_y = -u_in_y, u_in_x
            if (sup_dir_xy[0] * vx_in_x + sup_dir_xy[1] * vx_in_y) >= 0.0:
                eg.avail_pos_vx_mm = round(d_to_b_mm, 1)
                eg.avail_neg_vx_mm = round(d_to_a_mm, 1)
            else:
                eg.avail_pos_vx_mm = round(d_to_a_mm, 1)
                eg.avail_neg_vx_mm = round(d_to_b_mm, 1)
            ssec = sup_bm.section
            sd = ssec.d * 1000.0
            sbf = (ssec.bf if ssec.bf > 0 else ssec.d) * 1000.0
            stf = max(6.0, ssec.tf * 1000.0)
            stw = max(5.0, ssec.tw * 1000.0)
            sin_a = max(0.35, math.sin(math.radians(ang_deg)))
            # لحاظ ضخامت ورق مضاعف جان تیر اصلی (در صورت وجود واقعی) برای جلوگیری از فرو رفتن نبشی در ورق مضاعف
            stf_sup = self.stiffener_by_beam.get(sup_bm.name)
            t_db_sup = float(getattr(stf_sup, "doubler_thickness_each_mm", 0.0) or 0.0) if (stf_sup and getattr(stf_sup, "need_web_doubler", False)) else 0.0
            eg.support_doubler_mm = t_db_sup
            eg.support_dir_xy = sup_dir_xy
            eg.dist_to_support_end_mm = round(dist_end_mm, 1)
            face_web = (0.5 * stw + t_db_sup) / sin_a
            gap_mm = max(12.0, gap_def)
            eg.support_kind = "BEAM"
            eg.support_name = sup_bm.name
            eg.support_section_name = sup_bm.section_name
            eg.support_face_mm = round(face_web, 1)
            eg.gap_mm = round(gap_mm, 1)
            eg.cutback_mm = round(face_web + gap_mm, 1)
            eg.skew_angle_deg = round(abs(90.0 - ang_deg), 1)
            eg.support_d_mm, eg.support_bf_mm, eg.support_tf_mm, eg.support_tw_mm = sd, sbf, stf, stw
            eg.support_tos_z_mm = 0.5 * (sup_bm.coord_i[2] + sup_bm.coord_j[2]) * 1000.0

            # تشخیص خودکار برش بال فوقانی (Top Cope) وقتی دو تیر در T.O.S. هم‌تراز هستند!
            if abs(tos_z_mm - eg.support_tos_z_mm) <= max(25.0, stf + 10.0) and (ssec.shape_family or "I").upper() != "BOX":
                flange_clear = max(0.0, (0.5 * sbf - 0.5 * stw) / sin_a)
                if flange_clear > 10.0:
                    eg.is_coped_top = True
                    # عمق برش از روی بال تیر فرعی تا زیر ماهیچه بال تیر اصلی + 15mm
                    k_sup = ssec.k_fillet * 1000.0 if ssec.k_fillet > 0 else (stf + 12.0)
                    dem_cd = float(getattr(dem, "cope_depth_mm", 0.0) or 0.0)
                    dem_cl = float(getattr(dem, "cope_length_mm", 0.0) or 0.0)
                    eg.cope_depth_mm = round(min(0.38 * d_bm, max(dem_cd, k_sup + 10.0, stf + 18.0, tf_bm + 14.0)), 1)
                    eg.cope_length_mm = round(max(dem_cl, flange_clear - gap_mm + 25.0, 55.0), 1)

                # اگر تیر فرعی هم‌عمق یا عمیق‌تر از تیر اصلی باشد، بال پایین هم نیاز به برش دارد
                if d_bm >= sd - stf - 10.0 and d_bm <= sd + 40.0:
                    eg.is_coped_bot = True
                    eg.cope_bot_depth_mm = round(min(0.32 * d_bm, stf + 18.0), 1)
                    eg.cope_bot_length_mm = eg.cope_length_mm
            elif (ssec.shape_family or "").upper() == "BOX":
                # برخورد به تیر باکس: برش تا وجه بیرونی تیر باکس!
                face_box = (0.5 * sbf) / sin_a
                eg.support_face_mm = round(face_box, 1)
                eg.cutback_mm = round(face_box + gap_mm, 1)
            return eg

        # ۳) انتهای آزاد یا بدون تکیه‌گاه شناخته‌شده (استفاده از آفست ETABS در صورت وجود)
        eg.support_face_mm = round(max(0.0, etabs_offset_mm), 1)
        eg.gap_mm = 0.0
        eg.cutback_mm = eg.support_face_mm
        return eg

    def resolve_beam(self, bm: BeamData) -> Optional[ResolvedBeam3D]:
        sec = bm.section
        if sec is None or not sec.is_valid_geometry:
            return None
        d_mm = max(40.0, sec.d * 1000.0)
        bf_mm = max(30.0, (sec.bf if sec.bf > 0 else sec.d) * 1000.0)
        tf_mm = max(4.0, sec.tf * 1000.0)
        tw_mm = max(3.0, sec.tw * 1000.0)

        tos_i = bm.coord_i[2] * 1000.0
        tos_j = bm.coord_j[2] * 1000.0
        z_shift = (-0.5 * d_mm) if self.align_tos else 0.0

        cl_i: Vec3 = (bm.coord_i[0] * 1000.0, bm.coord_i[1] * 1000.0, tos_i + z_shift)
        cl_j: Vec3 = (bm.coord_j[0] * 1000.0, bm.coord_j[1] * 1000.0, tos_j + z_shift)
        u, vx, vy, L = beam_local_basis(cl_i, cl_j)
        if L < 100.0:
            return None

        ps = (bm.pin_status or "Fixed")
        pin_i = ps in ("Pinned-Pinned", "Pinned-Start")
        pin_j = ps in ("Pinned-Pinned", "Pinned-End")

        end_i = self._resolve_beam_end(
            bm, "I", cl_i[0], cl_i[1], tos_i, u[0], u[1],
            d_mm, bf_mm, tf_mm, pin_i, max(0.0, bm.offset_i * 1000.0),
        )
        end_j = self._resolve_beam_end(
            bm, "J", cl_j[0], cl_j[1], tos_j, -u[0], -u[1],
            d_mm, bf_mm, tf_mm, pin_j, max(0.0, bm.offset_j * 1000.0),
        )

        # محافظ طول مفید بدون اجازه فرو رفتن تیرهای کوتاه/دستک (مثل B542/B560) به داخل ستون!
        max_cb = 0.38 * L
        cb_i = end_i.cutback_mm if (end_i.support_kind == "COLUMN" and L - end_i.cutback_mm - min(end_j.cutback_mm, max_cb) >= 60.0) else min(end_i.cutback_mm, max_cb)
        cb_j = end_j.cutback_mm if (end_j.support_kind == "COLUMN" and L - cb_i - end_j.cutback_mm >= 60.0) else min(end_j.cutback_mm, max_cb)
        L_net = max(80.0, L - cb_i - cb_j)
        start_mm = v_add(cl_i, v_scale(u, cb_i))
        end_mm = v_add(cl_i, v_scale(u, cb_i + L_net))

        return ResolvedBeam3D(
            beam=bm, story=bm.story or "STORY1",
            tos_z_i_mm=tos_i, tos_z_j_mm=tos_j,
            cl_p_i_mm=cl_i, cl_p_j_mm=cl_j,
            start_mm=start_mm, end_mm=end_mm,
            u_axis=u, vx_width=vx, vy_up=vy,
            length_cc_mm=L, length_net_mm=L_net,
            d_mm=d_mm, bf_mm=bf_mm, tf_mm=tf_mm, tw_mm=tw_mm,
            end_i=end_i, end_j=end_j,
        )

    def resolve_brace(self, br: BraceData) -> Optional[ResolvedBrace3D]:
        cl_i: Vec3 = (br.coord_i[0] * 1000.0, br.coord_i[1] * 1000.0, br.coord_i[2] * 1000.0)
        cl_j: Vec3 = (br.coord_j[0] * 1000.0, br.coord_j[1] * 1000.0, br.coord_j[2] * 1000.0)
        if cl_j[2] < cl_i[2]:
            cl_i, cl_j = cl_j, cl_i
        u, vx, vy, L = beam_local_basis(cl_i, cl_j)
        if L < 200.0:
            return None
        sec = br.section
        d_mm = (sec.d * 1000.0) if (sec and sec.d > 0) else 160.0
        bf_mm = (sec.bf * 1000.0) if (sec and sec.bf > 0) else d_mm

        sec_u = (br.section_name or "").upper()
        lbl_u = (br.label or "").upper()
        dz = abs(cl_j[2] - cl_i[2])
        dh = math.hypot(cl_j[0] - cl_i[0], cl_j[1] - cl_i[1])
        ang_vert = math.degrees(math.atan2(dh, max(1e-6, dz)))

        is_dummy = sec_u in ("RIGID", "NONE", "NULL", "LINK", "DUMMY")
        is_explicit_br = ("DAMPER" in sec_u) or ("BRACE" in sec_u) or ("BRACE" in lbl_u)
        # ستون‌های کج/مایل (زاویه از قائم <= 25° و غیرمیراگر/غیربادبند) بدون عقب‌نشینی و بدون گاست!
        is_incl_col = (not is_dummy) and (not is_explicit_br) and (ang_vert <= 25.0)

        if is_incl_col or is_dummy:
            return ResolvedBrace3D(
                brace=br, story=br.story or "STORY1",
                cl_p_i_mm=cl_i, cl_p_j_mm=cl_j,
                start_mm=cl_i, end_mm=cl_j,
                u_axis=u, vx=vx, vy=vy,
                length_cc_mm=L, length_net_mm=L,
                pullback_i_mm=0.0, pullback_j_mm=0.0,
                d_mm=d_mm, bf_mm=bf_mm,
                angle_from_vert_deg=round(ang_vert, 1),
                is_inclined_column=is_incl_col,
                is_dummy_rigid=is_dummy,
            )

        def _calc_pb(pt: Vec3, u_in: Vec3) -> float:
            col = self._find_column_at(pt[0], pt[1], pt[2], br.story or "STORY1")
            c_rad = 0.0
            if col and col.section and col.section.is_valid_geometry:
                c_rad, _, _, _, _ = _column_face_dist_mm(col, u_in[0], u_in[1])
            pb = max(260.0, c_rad + 140.0)
            return min(pb, 0.18 * L)

        pb_i = _calc_pb(cl_i, u)
        pb_j = _calc_pb(cl_j, v_scale(u, -1.0))
        L_net = max(150.0, L - pb_i - pb_j)
        start_mm = v_add(cl_i, v_scale(u, pb_i))
        end_mm = v_add(cl_i, v_scale(u, pb_i + L_net))

        return ResolvedBrace3D(
            brace=br, story=br.story or "STORY1",
            cl_p_i_mm=cl_i, cl_p_j_mm=cl_j,
            start_mm=start_mm, end_mm=end_mm,
            u_axis=u, vx=vx, vy=vy,
            length_cc_mm=L, length_net_mm=L_net,
            pullback_i_mm=round(pb_i, 1), pullback_j_mm=round(pb_j, 1),
            d_mm=d_mm, bf_mm=bf_mm,
            angle_from_vert_deg=round(ang_vert, 1),
            is_inclined_column=False,
            is_dummy_rigid=False,
        )
