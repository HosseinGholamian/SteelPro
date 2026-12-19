# -*- coding: utf-8 -*-
"""
reports/dxf/sheet_framing.py
تولید شیت‌های استاندارد AutoCAD پلان ستون‌گذاری (S-03) و پلان تیرریزی طبقات (S-04) — واحد cm:
  ۱. تشخیص خودکار آکس‌بندی (Grid Lines) با نام‌گذاری هوشمند A, B, B1... و 1, 2, 2a... + زنجیره ابعاد cm
  ۲. انتخاب خودکار جهت شیت A1 (عمودی/افقی) و مقیاس استاندارد (1:50 تا 1:250) متناسب با ابعاد پلان
  ۳. شیت پلان ستون‌گذاری (Column Layout Plan — S-03):
       مقاطع واقعی ستون‌ها با زاویه چرخش + شناسه تیپ ارتفاعی (C-1, C-2, ...) و مقطع پایه
  ۴. شیت‌های پلان تیرریزی طبقات (Floor Framing Plans — S-04):
       تیرهای دوخطی با عرض بال واقعی، تفکیک تیر اصلی گیردار (با نشانگر گیرداری) از تیر فرعی مفصلی،
       و درج شناسه تیپ اتصال طراحی‌شده روی هر تیر (مثلاً PG90-3 [RBS-T2])
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Tuple

import ezdxf
from ezdxf.enums import TextEntityAlignment

from core.models import BeamData, ColumnData, SectionGeometry, StructuralModelSnapshot
from grouping.typifier import TypificationSummary
from reports.dxf.cad_standards import (
    A1SheetManager,
    add_detail_title,
    add_linear_dim,
    add_plan_level_marker,
    add_text,
)
from reports.dxf.sheet_sections import _is_real_structural_section, _typify_columns_by_stack


# ==============================================================================
# ۱. موتور تشخیص خودکار آکس‌بندی (Grid Inference) و انتخاب مقیاس بهینه A1
# ==============================================================================
def _cluster_axis_coords(values_m: List[float], tol_m: float = 0.30, min_members: int = 2) -> List[float]:
    if not values_m:
        return []
    s = sorted(values_m)
    clusters: List[List[float]] = [[s[0]]]
    for v in s[1:]:
        if v - clusters[-1][-1] <= tol_m:
            clusters[-1].append(v)
        else:
            clusters.append([v])
    centers = [round(sum(c) / len(c), 3) for c in clusters if len(c) >= min_members]
    if len(centers) < 2:
        centers = [round(sum(c) / len(c), 3) for c in clusters]
    return centers


def _make_axis_labels(coords_m: List[float], alpha: bool = True, sub_gap_m: float = 1.6) -> List[Tuple[str, float]]:
    """
    نام‌گذاری استاندارد آکس‌ها:
      - آکس‌های اصلی: A, B, C, ... یا 1, 2, 3, ...
      - آکس‌های فرعی نزدیک (فاصله کمتر از 1.6m): A1, B1 یا 1a, 2a
    """
    if not coords_m:
        return []
    out: List[Tuple[str, float]] = []
    main_idx = 0
    sub_idx = 0
    last_main_val: Optional[float] = None

    def _alpha_name(idx: int) -> str:
        res = ""
        n = idx
        while True:
            res = chr(ord("A") + (n % 26)) + res
            n = n // 26 - 1
            if n < 0:
                break
        return res

    for v in coords_m:
        if last_main_val is not None and (v - last_main_val) < sub_gap_m:
            sub_idx += 1
            base = _alpha_name(main_idx - 1) if alpha else str(main_idx)
            lbl = f"{base}{sub_idx}" if alpha else f"{base}{chr(ord('a') + sub_idx - 1)}"
        else:
            main_idx += 1
            sub_idx = 0
            last_main_val = v
            lbl = _alpha_name(main_idx - 1) if alpha else str(main_idx)
        out.append((lbl, v))
    return out


def infer_building_grids_cm(
    snap: StructuralModelSnapshot,
    explicit_grids_x_m: Optional[List[Tuple[str, float]]] = None,
    explicit_grids_y_m: Optional[List[Tuple[str, float]]] = None,
) -> Tuple[List[Tuple[str, float]], List[Tuple[str, float]], Tuple[float, float, float, float]]:
    """استخراج یا تشخیص خودکار آکس‌های X و Y بر حسب سانتی‌متر + کادر کلی پلان (min_x, max_x, min_y, max_y)."""
    col_pts: List[Tuple[float, float]] = []
    seen = set()
    for col in snap.columns.values():
        if not _is_real_structural_section(col.section, for_beam=False):
            continue
        k = (round(col.coord_i[0], 2), round(col.coord_i[1], 2))
        if k not in seen:
            seen.add(k)
            col_pts.append(k)

    all_x = [p[0] for p in col_pts]
    all_y = [p[1] for p in col_pts]
    for bm in snap.beams.values():
        if _is_real_structural_section(bm.section, for_beam=True):
            all_x.extend([bm.coord_i[0], bm.coord_j[0]])
            all_y.extend([bm.coord_i[1], bm.coord_j[1]])

    if not all_x:
        all_x, all_y = [0.0, 20.0], [0.0, 20.0]

    if explicit_grids_x_m:
        gx_m = explicit_grids_x_m
    else:
        gx_vals = _cluster_axis_coords([p[0] for p in col_pts] or all_x, tol_m=0.30, min_members=2)
        gx_m = _make_axis_labels(gx_vals, alpha=True)

    if explicit_grids_y_m:
        gy_m = explicit_grids_y_m
    else:
        gy_vals = _cluster_axis_coords([p[1] for p in col_pts] or all_y, tol_m=0.30, min_members=2)
        gy_m = _make_axis_labels(gy_vals, alpha=False)

    gx_cm = [(lbl, round(v * 100.0, 1)) for lbl, v in gx_m]
    gy_cm = [(lbl, round(v * 100.0, 1)) for lbl, v in gy_m]
    bounds_cm = (
        round(min(all_x) * 100.0, 1),
        round(max(all_x) * 100.0, 1),
        round(min(all_y) * 100.0, 1),
        round(max(all_y) * 100.0, 1),
    )
    return gx_cm, gy_cm, bounds_cm


def _choose_optimal_plan_sheet_params(span_x_cm: float, span_y_cm: float) -> Tuple[bool, float]:
    """انتخاب خودکار جهت شیت A1 (Portrait/Landscape) و کوچک‌ترین مقیاس استاندارد (1:50 تا 1:300)."""
    portrait = span_y_cm > span_x_cm * 1.12
    paper_w_cm = 50.0 if portrait else 74.0
    paper_h_cm = 66.0 if portrait else 45.0

    need_x = span_x_cm + max(650.0, span_x_cm * 0.16)
    need_y = span_y_cm + max(750.0, span_y_cm * 0.16)

    req_scale = max(need_x / paper_w_cm, need_y / paper_h_cm)
    for std_sc in (50.0, 75.0, 100.0, 125.0, 150.0, 200.0, 250.0, 300.0):
        if std_sc >= req_scale:
            return portrait, std_sc
    return portrait, math.ceil(req_scale / 50.0) * 50.0


class PlanSheetManager(A1SheetManager):
    """نسخه توسعه‌یافته A1SheetManager با پشتیبانی از شیت عمودی (Portrait A1) و واحد سانتی‌متر."""

    def __init__(
        self,
        doc: ezdxf.document.Drawing,
        scale: float = 100.0,
        portrait: bool = False,
        project_name: str = "SteelConnPro Project",
        consultant_name: str = "SteelConnPro Engineering",
        origin_x: float = 0.0,
        origin_y: float = 0.0,
    ) -> None:
        super().__init__(
            doc=doc,
            scale=scale / 10.0,  # در واحد cm: 84.1cm × (scale/10) = 841 × (scale/10)
            project_name=project_name,
            consultant_name=consultant_name,
            origin_x=origin_x,
            origin_y=origin_y,
        )
        self.plan_scale_ratio = float(scale)
        if portrait:
            self.sheet_w, self.sheet_h = self.sheet_h, self.sheet_w


# ==============================================================================
# ۲. ترسیم‌گرهای مشترک پلان: آکس‌بندی، زنجیره ابعاد cm، ستون واقعی و تیر دوخطی
# ==============================================================================
def _ensure_plan_dimstyle(doc: ezdxf.document.Drawing, scale_ratio: float) -> str:
    name = f"DIM_PLAN_1_{int(round(scale_ratio))}"
    if name not in doc.dimstyles:
        txt_h = 0.22 * scale_ratio
        tick = 0.16 * scale_ratio
        doc.dimstyles.add(
            name,
            dxfattribs={
                "dimtxt": txt_h,
                "dimasz": tick,
                "dimtsz": tick * 0.72,
                "dimdle": tick * 0.50,
                "dimexo": 0.12 * scale_ratio,
                "dimexe": 0.16 * scale_ratio,
                "dimgap": txt_h * 0.28,
                "dimclrd": 1,
                "dimclre": 1,
                "dimclrt": 2,
                "dimdec": 0,
                "dimtad": 1,
                "dimtih": 0,
                "dimtoh": 0,
                "dimtxsty": "STYLE_ENG",
            },
        )
    return name


def _draw_plan_grids_and_dims(
    msp,
    gx_cm: List[Tuple[str, float]],
    gy_cm: List[Tuple[str, float]],
    bounds_cm: Tuple[float, float, float, float],
    off_x: float,
    off_y: float,
    scale_ratio: float,
    dimstyle: str,
) -> None:
    """ترسیم خطوط آکس، حباب‌های آکس (بالا و چپ) و زنجیره ابعاد دوطبقه (فاصله آکس + عرض کل)."""
    min_x, max_x, min_y, max_y = bounds_cm
    ext_line = 2.6 * scale_ratio
    dim_off_1 = 1.6 * scale_ratio
    dim_off_2 = 2.8 * scale_ratio
    bub_off = 3.8 * scale_ratio
    bub_r = 0.62 * scale_ratio
    txt_h = 0.42 * scale_ratio

    x0_g, x1_g = min_x + off_x - ext_line, max_x + off_x + ext_line * 0.7
    y0_g, y1_g = min_y + off_y - ext_line * 0.7, max_y + off_y + ext_line

    # آکس‌های عمودی (X: A, B, C...) + حباب بالا
    for lbl, xv in gx_cm:
        x = xv + off_x
        msp.add_line((x, y0_g), (x, y1_g), dxfattribs={"layer": "S-GRID"})
        yb = max_y + off_y + bub_off
        msp.add_line((x, y1_g), (x, yb - bub_r), dxfattribs={"layer": "S-GRID"})
        msp.add_circle((x, yb), radius=bub_r, dxfattribs={"layer": "S-STEEL-MAIN"})
        add_text(msp, lbl, x, yb, txt_h, layer="S-TEXT-SUB", center=True)

    # آکس‌های افقی (Y: 1, 2, 3...) + حباب چپ
    for lbl, yv in gy_cm:
        y = yv + off_y
        msp.add_line((x0_g, y), (x1_g, y), dxfattribs={"layer": "S-GRID"})
        xb = min_x + off_x - bub_off
        msp.add_line((xb + bub_r, y), (x0_g, y), dxfattribs={"layer": "S-GRID"})
        msp.add_circle((xb, y), radius=bub_r, dxfattribs={"layer": "S-STEEL-MAIN"})
        add_text(msp, lbl, xb, y, txt_h, layer="S-TEXT-SUB", center=True)

    # زنجیره ابعاد افقی بالا
    if len(gx_cm) >= 2:
        y_top = max_y + off_y
        for i in range(len(gx_cm) - 1):
            xa, xb = gx_cm[i][1] + off_x, gx_cm[i + 1][1] + off_x
            if abs(xb - xa) >= 20.0:
                add_linear_dim(msp, (xa, y_top), (xb, y_top), distance=dim_off_1, angle=0.0, dimstyle=dimstyle)
        add_linear_dim(
            msp, (gx_cm[0][1] + off_x, y_top), (gx_cm[-1][1] + off_x, y_top),
            distance=dim_off_2, angle=0.0, dimstyle=dimstyle,
        )

    # زنجیره ابعاد عمودی چپ
    if len(gy_cm) >= 2:
        x_left = min_x + off_x
        for i in range(len(gy_cm) - 1):
            ya, yb = gy_cm[i][1] + off_y, gy_cm[i + 1][1] + off_y
            if abs(yb - ya) >= 20.0:
                add_linear_dim(msp, (x_left, ya), (x_left, yb), distance=-dim_off_1, angle=90.0, dimstyle=dimstyle)
        add_linear_dim(
            msp, (x_left, gy_cm[0][1] + off_y), (x_left, gy_cm[-1][1] + off_y),
            distance=-dim_off_2, angle=90.0, dimstyle=dimstyle,
        )


def _rot_pt(x: float, y: float, cx: float, cy: float, angle_deg: float) -> Tuple[float, float]:
    rad = math.radians(angle_deg)
    ca, sa = math.cos(rad), math.sin(rad)
    dx, dy = x - cx, y - cy
    return cx + dx * ca - dy * sa, cy + dx * sa + dy * ca

def _draw_column_on_plan(
    msp,
    cx: float,
    cy: float,
    sec: Optional[SectionGeometry],
    angle_deg: float = 0.0,
    emphasize_min_cm: float = 28.0,
    layer: str = "S-STEEL-COL",
) -> float:
    """ترسیم مقطع واقعی ستون با هاشور جداره و آکس قرمز ستون (بعلاوه مرکزی)."""
    d_cm = max(emphasize_min_cm, (sec.d * 100.0) if (sec and sec.d > 0) else 40.0)
    bf_cm = max(emphasize_min_cm, (sec.bf * 100.0) if (sec and sec.bf > 0) else 40.0)
    fam = sec.shape_family if sec else "BOX"

    if fam in ("CRS", "CRS_ASYM"):
        d2_cm = max(emphasize_min_cm, (sec.d_sec2 * 100.0) if sec else d_cm)
        bf2_cm = max(8.0, (sec.bf_sec2 * 100.0) if sec else bf_cm * 0.35)
        for pts in [
            [(-bf_cm / 2.0, -d_cm / 2.0), (bf_cm / 2.0, -d_cm / 2.0), (bf_cm / 2.0, d_cm / 2.0), (-bf_cm / 2.0, d_cm / 2.0)],
            [(-d2_cm / 2.0, -bf2_cm / 2.0), (d2_cm / 2.0, -bf2_cm / 2.0), (d2_cm / 2.0, bf2_cm / 2.0), (-d2_cm / 2.0, bf2_cm / 2.0)],
        ]:
            rpts = [_rot_pt(cx + px, cy + py, cx, cy, angle_deg) for px, py in pts]
            msp.add_lwpolyline(rpts, close=True, dxfattribs={"layer": layer})
    else:
        outer = [
            _rot_pt(cx + px, cy + py, cx, cy, angle_deg)
            for px, py in [(-bf_cm / 2.0, -d_cm / 2.0), (bf_cm / 2.0, -d_cm / 2.0), (bf_cm / 2.0, d_cm / 2.0), (-bf_cm / 2.0, d_cm / 2.0)]
        ]
        msp.add_lwpolyline(outer, close=True, dxfattribs={"layer": layer})
        if fam == "BOX":
            tw_cm = max(4.0, (sec.tw * 100.0) if (sec and sec.tw > 0) else 4.0)
            iw = max(8.0, bf_cm - 2.0 * tw_cm)
            ih = max(8.0, d_cm - 2.0 * tw_cm)
            inner = [
                _rot_pt(cx + px, cy + py, cx, cy, angle_deg)
                for px, py in [(-iw / 2.0, -ih / 2.0), (iw / 2.0, -ih / 2.0), (iw / 2.0, ih / 2.0), (-iw / 2.0, ih / 2.0)]
            ]
            msp.add_lwpolyline(inner, close=True, dxfattribs={"layer": layer})
            h = msp.add_hatch(color=8, dxfattribs={"layer": "S-HATCH"})
            h.set_pattern_fill("ANSI31", scale=max(2.0, tw_cm * 0.45), angle=0.0)
            h.paths.add_polyline_path(outer, is_closed=True)
            h.paths.add_polyline_path(inner, is_closed=True)
        else:
            p1 = _rot_pt(cx, cy - d_cm / 2.0, cx, cy, angle_deg)
            p2 = _rot_pt(cx, cy + d_cm / 2.0, cx, cy, angle_deg)
            msp.add_line(p1, p2, dxfattribs={"layer": layer})

    # آکس قرمز ستون
    ext_x, ext_y = bf_cm * 0.65, d_cm * 0.65
    msp.add_line(_rot_pt(cx - ext_x, cy, cx, cy, angle_deg), _rot_pt(cx + ext_x, cy, cx, cy, angle_deg), dxfattribs={"layer": "S-WELD-DIM"})
    msp.add_line(_rot_pt(cx, cy - ext_y, cx, cy, angle_deg), _rot_pt(cx, cy + ext_y, cx, cy, angle_deg), dxfattribs={"layer": "S-WELD-DIM"})
    return max(d_cm, bf_cm)


def _draw_column_tag_box(msp, cx: float, cy: float, tag: str, txt_h: float) -> None:
    """کادر زرد جمع‌وجور دور تیپ ستون (مشابه C-2 در نقشه مشاور) با متن سبز خوانا."""
    bw = max(txt_h * 2.8, (len(tag) + 1.4) * txt_h * 0.72)
    bh = txt_h * 1.85
    ch = min(bw, bh) * 0.25
    x0, y0 = cx - bw / 2.0, cy - bh / 2.0
    x1, y1 = cx + bw / 2.0, cy + bh / 2.0
    pts = [(x0, y0), (x1 - ch, y0), (x1, y0 + ch), (x1, y1), (x0 + ch, y1), (x0, y1 - ch)]
    msp.add_lwpolyline(pts, close=True, dxfattribs={"layer": "S-PLATE"})
    add_text(msp, tag, cx, cy, txt_h, layer="S-TEXT-TITLE", style="STYLE_TITLE", center=True)


def _draw_double_line_beam_on_plan(
    msp,
    bm: BeamData,
    off_x: float,
    off_y: float,
    scale_ratio: float,
    type_id: str = "",
    col_half_by_xy: Optional[Dict[Tuple[int, int], float]] = None,
    simple_type_i: str = "",
    simple_type_j: str = "",
    show_rigid_type: bool = False,
    show_simple_i: bool = False,
    show_simple_j: bool = False,
) -> None:
    """
    ترسیم تیر دوخطی تمیز تا بر ستون (سبک پلان زاگرس):
      - وسط دهانه: فقط نام مقطع (با تنظیم خودکار ارتفاع فونت نسبت به طول آزاد دهانه تا به ستون برخورد نکند)
      - در صورت چندتیپه بودن (تفکیک نیرو در دهانه کوتاه/بلند) یا مورب بودن یک انتها: درج کد تیپ دقیقاً پای همان انتهای چپ/راست (بدون ابهام I/J!)
    """
    x1, y1 = bm.coord_i[0] * 100.0 + off_x, bm.coord_i[1] * 100.0 + off_y
    x2, y2 = bm.coord_j[0] * 100.0 + off_x, bm.coord_j[1] * 100.0 + off_y
    dx, dy = x2 - x1, y2 - y1
    L = math.hypot(dx, dy)
    if L < 15.0:
        return

    ux, uy = dx / L, dy / L
    nx, ny = -uy, ux
    ang_deg = math.degrees(math.atan2(dy, dx))

    ki = (int(round(bm.coord_i[0] * 5.0)), int(round(bm.coord_i[1] * 5.0)))
    kj = (int(round(bm.coord_j[0] * 5.0)), int(round(bm.coord_j[1] * 5.0)))
    trim_i = (col_half_by_xy.get(ki, 0.0) + 1.5) if (col_half_by_xy and ki in col_half_by_xy) else min(L * 0.08, 12.0)
    trim_j = (col_half_by_xy.get(kj, 0.0) + 1.5) if (col_half_by_xy and kj in col_half_by_xy) else min(L * 0.08, 12.0)
    if trim_i + trim_j >= L * 0.85:
        trim_i = trim_j = L * 0.15

    sx1, sy1 = x1 + ux * trim_i, y1 + uy * trim_i
    sx2, sy2 = x2 - ux * trim_j, y2 - uy * trim_j
    L_clear = max(10.0, math.hypot(sx2 - sx1, sy2 - sy1))

    is_fixed_i = bm.pin_status in ("Fixed", "Pinned-End")
    is_fixed_j = bm.pin_status in ("Fixed", "Pinned-Start")
    is_main = is_fixed_i or is_fixed_j

    bf_cm = (bm.section.bf * 100.0) if (bm.section and bm.section.bf > 0) else 20.0
    half_w = max(bf_cm / 2.0, 0.07 * scale_ratio)

    layer = "S-STEEL-MAIN" if is_main else "S-STEEL-SEC"
    msp.add_line((sx1 + nx * half_w, sy1 + ny * half_w), (sx2 + nx * half_w, sy2 + ny * half_w), dxfattribs={"layer": layer})
    msp.add_line((sx1 - nx * half_w, sy1 - ny * half_w), (sx2 - nx * half_w, sy2 - ny * half_w), dxfattribs={"layer": layer})
    if is_main:
        msp.add_line((sx1, sy1), (sx2, sy2), dxfattribs={"layer": "S-HIDDEN"})

    sym_w = max(bf_cm, 18.0)
    sym_l = min(max(bf_cm * 1.45, 36.0), L_clear * 0.32)
    if col_half_by_xy and ki in col_half_by_xy:
        blk = "BLK_RIGID_CONN" if is_fixed_i else "BLK_PIN_CONN"
        msp.add_blockref(blk, (sx1, sy1), dxfattribs={"xscale": sym_l, "yscale": sym_w, "rotation": ang_deg})
    if col_half_by_xy and kj in col_half_by_xy:
        blk = "BLK_RIGID_CONN" if is_fixed_j else "BLK_PIN_CONN"
        msp.add_blockref(blk, (sx2, sy2), dxfattribs={"xscale": sym_l, "yscale": sym_w, "rotation": ang_deg + 180.0})

    pin_r = max(5.0, 0.075 * scale_ratio)
    pin_off = min(L_clear * 0.12, max(14.0, 0.22 * scale_ratio))
    if (not is_fixed_i) and (not (col_half_by_xy and ki in col_half_by_xy)) and L_clear > pin_off * 2.5:
        msp.add_circle((sx1 + ux * pin_off, sy1 + uy * pin_off), radius=pin_r, dxfattribs={"layer": "S-WELD-DIM"})
    if (not is_fixed_j) and (not (col_half_by_xy and kj in col_half_by_xy)) and L_clear > pin_off * 2.5:
        msp.add_circle((sx2 - ux * pin_off, sy2 - uy * pin_off), radius=pin_r, dxfattribs={"layer": "S-WELD-DIM"})

    if L_clear >= 0.65 * scale_ratio:
        rot = ang_deg
        tx_nx, tx_ny = nx, ny
        if rot > 90.0:
            rot -= 180.0
            tx_nx, tx_ny = -nx, -ny
        elif rot <= -90.0:
            rot += 180.0
            tx_nx, tx_ny = -nx, -ny

        mx, my = (sx1 + sx2) / 2.0, (sy1 + sy2) / 2.0
        lbl = f"{bm.section_name} [{type_id}]" if (type_id and is_main and show_rigid_type) else bm.section_name

        # تنظیم خودکار اندازه فونت متناسب با طول آزاد دهانه (جلوگیری ۱۰۰٪ از برخورد متن با ستون‌ها!)
        base_h = (0.165 if is_main else 0.130) * scale_ratio
        est_chars = max(3.0, len(lbl) * 0.68)
        fit_h = (L_clear * 0.80) / est_chars
        txt_h = max(0.062 * scale_ratio, min(base_h, fit_h))
        txt_off = half_w + txt_h * 0.72
        add_text(
            msp, lbl,
            mx + tx_nx * txt_off, my + tx_ny * txt_off,
            txt_h,
            layer=("S-TEXT-SUB" if is_main else "S-TEXT-NOTE"),
            center=True, rotation=rot,
        )

        # برچسب‌گذاری دقیق پای هر انتها (فقط برای انتهاهای چندتیپه/مورب تا ابهام چپ و راست صفر شود!)
        if L_clear >= 1.5 * scale_ratio:
            end_h = max(0.058 * scale_ratio, min(0.088 * scale_ratio, (L_clear * 0.24) / 7.0))
            end_off = half_w + end_h * 0.85
            d_end = min(L_clear * 0.22, max(sym_l + end_h * 2.2, 0.55 * scale_ratio))
            if show_simple_i and simple_type_i:
                px_i = sx1 + ux * d_end - tx_nx * end_off
                py_i = sy1 + uy * d_end - tx_ny * end_off
                add_text(msp, simple_type_i, px_i, py_i, end_h, layer="S-WELD-DIM", center=True, rotation=rot)
            if show_simple_j and simple_type_j:
                px_j = sx2 - ux * d_end - tx_nx * end_off
                py_j = sy2 - uy * d_end - tx_ny * end_off
                add_text(msp, simple_type_j, px_j, py_j, end_h, layer="S-WELD-DIM", center=True, rotation=rot)

# ==============================================================================
# ۳. شیت پلان ستون‌گذاری (Column Layout Plan — S-03)
# ==============================================================================
def build_column_layout_plan_sheet(
    doc: ezdxf.document.Drawing,
    snap: StructuralModelSnapshot,
    project_name: str = "SteelConnPro Project",
    consultant_name: str = "SteelConnPro Engineering",
    origin_x: float = 0.0,
    origin_y: float = 0.0,
    sheet_code: str = "S-03",
) -> Tuple[int, float]:
    """
    تولید شیت کامل پلان ستون‌گذاری (Column Layout Plan — S-03):
      - آکس‌بندی کامل و زنجیره ابعاد دوطبقه (cm)
      - مقطع واقعی تمام ستون‌ها با زاویه چرخش
      - برچسب شناسه تیپ ارتفاعی ستون (C-1, C-2, ...) هماهنگ با شیت COLUMN TYPICAL + نام مقطع پایه
    """
    gx_cm, gy_cm, bounds_cm = infer_building_grids_cm(snap)
    span_x = max(100.0, bounds_cm[1] - bounds_cm[0])
    span_y = max(100.0, bounds_cm[3] - bounds_cm[2])
    portrait, scale_ratio = _choose_optimal_plan_sheet_params(span_x, span_y)
    dimstyle = _ensure_plan_dimstyle(doc, scale_ratio)

    mgr = PlanSheetManager(
        doc, scale=scale_ratio, portrait=portrait,
        project_name=project_name, consultant_name=consultant_name,
        origin_x=origin_x, origin_y=origin_y,
    )
    box = mgr.add_sheet(
        sheet_title="COLUMN LAYOUT PLAN (STAKES & TYPICAL TAGS)",
        sheet_code=sheet_code,
        scale_label=f"1:{int(scale_ratio)}",
    )
    msp = doc.modelspace()

    # نگاشت O(N) هر پشته ستون به شناسه تیپ (C-1, C-2, ...) هماهنگ با sheet_sections.py
    col_stacks = _typify_columns_by_stack(snap)
    sig_to_tid = {
        tuple((c.story, c.section_name) for c in st["cols"]): st["type_id"]
        for st in col_stacks
    }
    by_xy: Dict[Tuple[int, int], List[ColumnData]] = {}
    for col in snap.columns.values():
        if not _is_real_structural_section(col.section, for_beam=False):
            continue
        k = (int(round(col.coord_i[0] * 5.0)), int(round(col.coord_i[1] * 5.0)))
        by_xy.setdefault(k, []).append(col)

    xy_to_type: Dict[Tuple[int, int], Tuple[str, ColumnData]] = {}
    for k, clist in by_xy.items():
        clist.sort(key=lambda c: min(c.coord_i[2], c.coord_j[2]))
        sig = tuple((c.story, c.section_name) for c in clist)
        tid = sig_to_tid.get(sig, "C-?")
        xy_to_type[k] = (tid, clist[0])

    # مرکزچینی پلان داخل کادر A1
    plan_cx = 0.5 * (bounds_cm[0] + bounds_cm[1])
    plan_cy = 0.5 * (bounds_cm[2] + bounds_cm[3])
    box_cx = 0.5 * (box["x_min"] + box["x_max"]) + 1.2 * scale_ratio
    box_cy = 0.5 * (box["y_min"] + box["y_max"]) - 0.8 * scale_ratio
    off_x, off_y = box_cx - plan_cx, box_cy - plan_cy

    _draw_plan_grids_and_dims(msp, gx_cm, gy_cm, bounds_cm, off_x, off_y, scale_ratio, dimstyle)

    txt_h = 0.11 * scale_ratio
    for _k, (tid, base_col) in xy_to_type.items():
        cx = base_col.coord_i[0] * 100.0 + off_x
        cy = base_col.coord_i[1] * 100.0 + off_y
        sz = _draw_column_on_plan(
            msp, cx, cy, base_col.section, base_col.local_angle_deg,
            emphasize_min_cm=max(30.0, 0.18 * scale_ratio),
        )
        _draw_column_tag_box(msp, cx - sz * 0.75 - txt_h * 1.4, cy - sz * 0.75 - txt_h * 0.8, tid, txt_h)
    add_detail_title(
        msp,
        title=f"COLUMN LAYOUT PLAN — {len(xy_to_type)} COLUMNS ({len(col_stacks)} TYPES)",
        scale_text=f"Sc. 1:{int(scale_ratio)} (Dim: cm)",
        x_center=box_cx - 1.0 * scale_ratio,
        y_line=box["full_y_min"] + 2.2 * scale_ratio,
        width=min(span_x * 0.85, 36.0 * scale_ratio),
        title_h=0.55 * scale_ratio,
    )

    next_x = origin_x + mgr.sheet_w + mgr.sheet_gap
    return 1, next_x


# ==============================================================================
# ۴. شیت‌های پلان تیرریزی طبقات (Floor Framing Plans — S-04)
# ==============================================================================
def _group_stories_for_framing(snap: StructuralModelSnapshot, group_typical: bool = True) -> List[Dict[str, Any]]:
    by_story: Dict[str, List[BeamData]] = {}
    z_by_story: Dict[str, List[float]] = {}
    for bm in snap.beams.values():
        if not _is_real_structural_section(bm.section, for_beam=True):
            continue
        by_story.setdefault(bm.story, []).append(bm)
        z_by_story.setdefault(bm.story, []).append(0.5 * (bm.coord_i[2] + bm.coord_j[2]))

    ordered_stories = sorted(
        by_story.keys(),
        key=lambda st: sum(z_by_story[st]) / max(1, len(z_by_story[st])),
    )
    if not group_typical:
        return [{"stories": [st], "rep_story": st, "beams": by_story[st]} for st in ordered_stories]

    groups: List[Dict[str, Any]] = []
    for st in ordered_stories:
        bms = by_story[st]
        sig = tuple(sorted(
            (
                round(bm.coord_i[0], 1), round(bm.coord_i[1], 1),
                round(bm.coord_j[0], 1), round(bm.coord_j[1], 1),
                bm.section_name, bm.pin_status,
            )
            for bm in bms
        ))
        if groups and groups[-1]["_sig"] == sig:
            groups[-1]["stories"].append(st)
        else:
            groups.append({"stories": [st], "rep_story": st, "beams": bms, "_sig": sig})
    return groups


def build_framing_plan_sheets(
    doc: ezdxf.document.Drawing,
    snap: StructuralModelSnapshot,
    typ_summary: Optional[TypificationSummary] = None,
    simple_summary: Optional[Any] = None,
    simple_bolted_summary: Optional[Any] = None,
    project_name: str = "SteelConnPro Project",
    consultant_name: str = "SteelConnPro Engineering",
    origin_x: float = 0.0,
    origin_y: float = 0.0,
    group_typical_stories: bool = True,
    max_sheets: int = 0,
    story_filter: Optional[List[str]] = None,
    sheet_code_prefix: str = "S-04",
) -> Tuple[int, float]:
    """
    تولید شیت‌های پلان تیرریزی طبقات (max_sheets=0 یعنی رسم تمام طبقات غیرتکراری).
    برگشت: (تعداد شیت ساخته‌شده، مختصات X بعدی).
    """
    gx_cm, gy_cm, bounds_cm = infer_building_grids_cm(snap)
    span_x = max(100.0, bounds_cm[1] - bounds_cm[0])
    span_y = max(100.0, bounds_cm[3] - bounds_cm[2])
    portrait, scale_ratio = _choose_optimal_plan_sheet_params(span_x, span_y)
    dimstyle = _ensure_plan_dimstyle(doc, scale_ratio)

    story_groups = _group_stories_for_framing(snap, group_typical=group_typical_stories)
    if story_filter:
        fset = set(story_filter)
        story_groups = [g for g in story_groups if any(s in fset for s in g["stories"])]
    if not story_groups:
        return 0, origin_x

    if max_sheets > 0 and len(story_groups) > max_sheets:
        # انتخاب نماینده‌های متوازن از کل ارتفاع ساختمان (پایین، میانه، بام)
        step = len(story_groups) / float(max_sheets)
        selected = [story_groups[min(len(story_groups) - 1, int(round(i * step)))] for i in range(max_sheets)]
        # حذف تکراری‌های احتمالی با حفظ ترتیب
        seen_rep = set()
        dedup = []
        for g in selected:
            if g["rep_story"] not in seen_rep:
                seen_rep.add(g["rep_story"])
                dedup.append(g)
        selected = dedup
    else:
        selected = story_groups

    mgr = PlanSheetManager(
        doc, scale=scale_ratio, portrait=portrait,
        project_name=project_name, consultant_name=consultant_name,
        origin_x=origin_x, origin_y=origin_y,
    )
    msp = doc.modelspace()
    beam_type_map = typ_summary.beam_to_type_id if typ_summary else {}
    _eff_simp = simple_summary if (simple_summary and getattr(simple_summary, 'types', None)) else simple_bolted_summary
    simple_end_map = _eff_simp.beam_to_end_types if (_eff_simp and hasattr(_eff_simp, 'beam_to_end_types')) else {}

    # تشخیص مقاطعی که بیش از یک تیپ دارند (فقط برای آن‌ها کد تیپ روی پلان چاپ می‌شود؛ بقیه تمیز مثل زاگرس!)
    ambiguous_rigid_secs = set()
    if typ_summary and getattr(typ_summary, "types", None):
        _r_by_sec: Dict[str, set] = {}
        for _g in typ_summary.types:
            _r_by_sec.setdefault(_g.beam_section, set()).add(_g.type_id)
        ambiguous_rigid_secs = {s for s, tids in _r_by_sec.items() if len(tids) > 1}

    ambiguous_simple_tids = set()
    if _eff_simp and getattr(_eff_simp, "types", None):
        _s_by_key: Dict[Tuple[str, str, bool], set] = {}
        for _g in _eff_simp.types:
            _sg = "BEAM_WEB" if _g.support_kind == "BEAM_WEB" else "COLUMN"
            _is_sk = bool(getattr(_g, "skew_bucket_deg", 0) > 0)
            _s_by_key.setdefault((_g.beam_section, _sg, _is_sk), set()).add(_g.type_id)
            if _is_sk:
                ambiguous_simple_tids.add(_g.type_id)
        for _tids in _s_by_key.values():
            if len(_tids) > 1:
                ambiguous_simple_tids.update(_tids)

    cols_by_story: Dict[str, List[ColumnData]] = {}
    for col in snap.columns.values():
        if _is_real_structural_section(col.section, for_beam=False):
            cols_by_story.setdefault(col.story, []).append(col)

    plan_cx = 0.5 * (bounds_cm[0] + bounds_cm[1])
    plan_cy = 0.5 * (bounds_cm[2] + bounds_cm[3])

    sheets_created = 0
    for idx, grp in enumerate(selected, start=1):
        stories = grp["stories"]
        rep_st = grp["rep_story"]
        st_label = rep_st if len(stories) == 1 else f"{stories[0]} .. {stories[-1]} ({len(stories)} Fl.)"
        code = f"{sheet_code_prefix}-{idx:02d}"

        box = mgr.add_sheet(
            sheet_title=f"FRAMING PLAN — {st_label}",
            sheet_code=code,
            scale_label=f"1:{int(scale_ratio)}",
        )
        box_cx = 0.5 * (box["x_min"] + box["x_max"]) + 1.2 * scale_ratio
        box_cy = 0.5 * (box["y_min"] + box["y_max"]) - 0.8 * scale_ratio
        off_x, off_y = box_cx - plan_cx, box_cy - plan_cy

        _draw_plan_grids_and_dims(msp, gx_cm, gy_cm, bounds_cm, off_x, off_y, scale_ratio, dimstyle)

        # ۱) ابتدا ترسیم ستون‌های طبقه و ثبت نصف ابعاد واقعی هر ستون برای قطع دقیق تیرها روی بر ستون
        story_cols = cols_by_story.get(rep_st, [])
        col_half_by_xy: Dict[Tuple[int, int], float] = {}
        for col in story_cols:
            cx = col.coord_i[0] * 100.0 + off_x
            cy = col.coord_i[1] * 100.0 + off_y
            sz = _draw_column_on_plan(msp, cx, cy, col.section, col.local_angle_deg, emphasize_min_cm=max(26.0, 0.18 * scale_ratio))
            ck = (int(round(col.coord_i[0] * 5.0)), int(round(col.coord_i[1] * 5.0)))
            col_half_by_xy[ck] = max(col_half_by_xy.get(ck, 0.0), sz / 2.0)

        # ۲) ترسیم تیرها دقیقاً تا بر ستون
        beams_list: List[BeamData] = grp["beams"]
        for bm in sorted(beams_list, key=lambda b: b.pin_status == "Fixed"):
            tid = beam_type_map.get(bm.name, "")
            se = simple_end_map.get(bm.name, {})
            si_t = se.get("I", "")
            sj_t = se.get("J", "")
            _draw_double_line_beam_on_plan(
                msp, bm, off_x, off_y, scale_ratio, type_id=tid, col_half_by_xy=col_half_by_xy,
                simple_type_i=si_t, simple_type_j=sj_t,
                show_rigid_type=(bm.section_name in ambiguous_rigid_secs),
                show_simple_i=(si_t in ambiguous_simple_tids),
                show_simple_j=(sj_t in ambiguous_simple_tids),
            )

        # ۳) درج علامت تراز ارتفاعی طبقه (T.O.S.) کنار تیتر پلان
        elev_m = sum(0.5 * (b.coord_i[2] + b.coord_j[2]) for b in beams_list) / max(1, len(beams_list))
        add_plan_level_marker(
            msp,
            cx=box["x_min"] + 2.2 * scale_ratio,
            cy=box["full_y_min"] + 2.3 * scale_ratio,
            elev_m=elev_m,
            tag="T.O.S.",
            radius=0.58 * scale_ratio,
        )

        n_fixed = sum(1 for b in beams_list if b.pin_status == "Fixed")
        add_detail_title(
            msp,
            title=f'FRAMING PLAN — "{st_label}"',
            scale_text=f"Sc. 1:{int(scale_ratio)} | Beams: {len(beams_list)} (Fixed: {n_fixed} | Pinned: {len(beams_list) - n_fixed})",
            x_center=box_cx - 1.0 * scale_ratio,
            y_line=box["full_y_min"] + 2.2 * scale_ratio,
            width=min(span_x * 0.88, 38.0 * scale_ratio),
            title_h=0.55 * scale_ratio,
        )
        # ۴) راهنمای علائم اتصالات صلب و مفصلی (Legend) بالای گوشه چپ کادر پایین
        lx0 = box["x_min"] + 0.8 * scale_ratio
        ly0 = box["full_y_min"] + 3.6 * scale_ratio
        add_text(msp, "LEGEND: SEE SCHEDULES S-05 (RIGID) & S-05S (SIMPLE) BY BEAM SECTION | END TAGS SHOWN ONLY FOR SPLIT/SKEWED ENDS | O=PIN", lx0, ly0, 0.22 * scale_ratio, layer="S-TEXT-NOTE", align=TextEntityAlignment.MIDDLE_LEFT)

        sheets_created += 1

    next_x = origin_x + sheets_created * (mgr.sheet_w + mgr.sheet_gap)
    return sheets_created, next_x