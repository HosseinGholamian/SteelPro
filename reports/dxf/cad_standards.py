# -*- coding: utf-8 -*-
"""
reports/dxf/cad_standards.py  (نسخه ۲ — استاندارد کامل دفتر مشاور)
  - لایه‌بندی کامل با رنگ‌های ACI و ضخامت قلم (CTB-Ready)
  - استایل‌های اندازه‌گذاری واقعی با خط‌تیک مورب سازه‌ای (Architectural Tick)
  - هاشور فولاد ۴۵ درجه (ANSI31) و بتن CFT/دال (AR-CONC)
  - علامت جوش گوشه، جوش شیاری ۴۵ درجه گوشه باکس (Bevel Groove)، علامت تراز (T.O.S./T.O.F.)
  - تیتر زیرشکل دایره‌قرمز (مشابه SECTION [CF11] / SC. 1:10 / ST52)
  - کادر شیت استاندارد A1، کارتوش و جدول‌ساز مهندسی
"""

from __future__ import annotations

import math
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

import ezdxf
from ezdxf.enums import TextEntityAlignment


STANDARD_LAYERS: Dict[str, Tuple[int, int, str]] = {
    "S-STEEL-MAIN":        (3,   35, "Continuous"),  # سبز — تیرها و مقاطع اصلی
    "S-STEEL-SEC":         (4,   25, "Continuous"),  # فیروزه‌ای — تیرهای فرعی و جزئیات درجه ۲
    "S-STEEL-COL":         (2,   35, "Continuous"),  # زرد — ستون‌های باکس و نماهای ستون
    "S-PLATE":             (2,   30, "Continuous"),  # زرد — ورق‌های اتصال، پیوستگی، مضاعف و گاست
    "S-WELD-DIM":          (1,   13, "Continuous"),  # قرمز — اندازه‌گذاری، لیدر و علائم جوش
    "S-BOLT":              (7,   18, "Continuous"),  # سفید — پیچ‌ها و سوراخ‌ها
    "S-HIDDEN":            (8,   15, "DASHED"),      # خاکستری — خطوط مخفی
    "S-GRID":              (8,    9, "CENTER"),      # خاکستری — محورهای تقارن و آکس‌بندی
    "S-TEXT-TITLE":        (3,   25, "Continuous"),  # سبز — تیترها
    "S-TEXT-SUB":          (4,   20, "Continuous"),  # فیروزه‌ای — خط زیرتیتر و کد تیر اصلی
    "S-TEXT-NOTE":         (2,   15, "Continuous"),  # زرد — نوشته‌ها، لیدرها و اعداد جدول
    "S-HATCH-STEEL":       (1,    9, "Continuous"),  # قرمز — هاشور ۴۵ درجه جداره ورق فولادی
    "S-HATCH-CONC":        (8,    9, "Continuous"),  # خاکستری — هاشور بتن داخل CFT و دال سقف
    "S-HATCH":             (8,    9, "Continuous"),  # خاکستری — هاشور عمومی
    "S-FRAME-OUTER":       (1,   25, "Continuous"),  # قرمز — کادر بیرونی چاپ A1
    "S-FRAME-INNER":       (7,   35, "Continuous"),  # سفید — کادر اصلی شیت
    "S-TITLEBLOCK":        (3,   20, "Continuous"),  # سبز — خطوط کارتوش
    "S-TABLE-BORDER":      (1,   18, "Continuous"),  # قرمز — خطوط جدول Schedule
    "S-TABLE-HDR":         (3,   25, "Continuous"),  # سبز — هدر جدول
    "CNC-SHEET":           (7,   25, "Continuous"),  # سفید — مرز شیت خام کارگاه (1:1 mm)
    "CNC-CUT":             (3,   30, "Continuous"),  # سبز — مسیر برش بسته CNC
    "CNC-TEXT":            (2,   15, "Continuous"),  # زرد — مارکینگ قطعه
}


def create_standard_dxf_doc(units_mm: bool = True) -> ezdxf.document.Drawing:
    """ایجاد سند DXF نسخه R2018 همراه با لایه‌ها، انواع خط، استایل متن و DimStyle استاندارد."""
    doc = ezdxf.new("R2018", setup=True)
    doc.units = ezdxf.units.MM if units_mm else ezdxf.units.CM

    for lt_name, pattern in [
        ("DASHED", [0.6, 0.4, -0.2]),
        ("CENTER", [1.2, 0.8, -0.15, 0.1, -0.15]),
    ]:
        if lt_name not in doc.linetypes:
            try:
                doc.linetypes.add(lt_name, pattern=pattern)
            except Exception:
                pass

    for lname, (color, lw, ltype) in STANDARD_LAYERS.items():
        if lname not in doc.layers:
            doc.layers.add(
                lname,
                color=color,
                lineweight=lw,
                linetype=ltype if ltype in doc.linetypes else "Continuous",
            )

    if "STYLE_ENG" not in doc.styles:
        doc.styles.add("STYLE_ENG", font="arial.ttf")
    if "STYLE_TITLE" not in doc.styles:
        doc.styles.add("STYLE_TITLE", font="times.ttf")

    _add_dimstyle(doc, "DIM_1_10", txt_h=22.0, tick_sz=15.0, ext_off=10.0, ext_ext=14.0, dec=0, use_tick=True)
    _add_dimstyle(doc, "DIM_1_20", txt_h=38.0, tick_sz=24.0, ext_off=16.0, ext_ext=20.0, dec=0, use_tick=True)
    _add_dimstyle(doc, "DIM_ELEV", txt_h=44.0, tick_sz=26.0, ext_off=18.0, ext_ext=22.0, dec=0, use_tick=True)
    _add_dimstyle(doc, "DIM_1_100_CM", txt_h=16.0, tick_sz=11.0, ext_off=10.0, ext_ext=12.0, dec=0, use_tick=True)
    _add_dimstyle(doc, "DIM_CNC_1_1", txt_h=85.0, tick_sz=65.0, ext_off=35.0, ext_ext=45.0, dec=0, use_tick=False)

    _ensure_standard_blocks(doc)
    return doc


def _add_dimstyle(
    doc: ezdxf.document.Drawing,
    name: str,
    txt_h: float,
    tick_sz: float,
    ext_off: float,
    ext_ext: float,
    dec: int = 0,
    use_tick: bool = True,
) -> None:
    if name in doc.dimstyles:
        return
    attribs: Dict[str, Any] = {
        "dimtxt": txt_h,
        "dimasz": tick_sz,
        "dimexo": ext_off,
        "dimexe": ext_ext,
        "dimgap": txt_h * 0.28,
        "dimclrd": 1,
        "dimclre": 1,
        "dimclrt": 2,
        "dimdec": dec,
        "dimtad": 1,
        "dimtih": 0,
        "dimtoh": 0,
        "dimtxsty": "STYLE_ENG",
    }
    if use_tick:
        attribs["dimtsz"] = tick_sz * 0.72
        attribs["dimdle"] = tick_sz * 0.55
    doc.dimstyles.add(name, dxfattribs=attribs)


def _ensure_standard_blocks(doc: ezdxf.document.Drawing) -> None:
    # ذوزنقه استاندارد اتصال گیردار (شروع دقیق از بر ستون — طول ۱ در جهت تیر)
    if "BLK_RIGID_CONN" not in doc.blocks:
        blk = doc.blocks.new("BLK_RIGID_CONN")
        pts = [(0.0, -0.50), (0.35, -0.50), (1.0, -0.26), (1.0, 0.26), (0.35, 0.50), (0.0, 0.50)]
        h = blk.add_hatch(color=253, dxfattribs={"layer": "S-HATCH"})
        h.paths.add_polyline_path(pts, is_closed=True)
        blk.add_lwpolyline(pts, close=True, dxfattribs={"layer": "S-PLATE", "color": 2})

    # مثلث کوچک قرمز اتصال مفصلی (شروع از بر ستون)
    if "BLK_PIN_CONN" not in doc.blocks:
        blk = doc.blocks.new("BLK_PIN_CONN")
        pts = [(0.0, -0.45), (0.55, 0.0), (0.0, 0.45)]
        h = blk.add_hatch(color=8, dxfattribs={"layer": "S-HATCH"})
        h.paths.add_polyline_path(pts, is_closed=True)
        blk.add_lwpolyline(pts, close=True, dxfattribs={"layer": "S-WELD-DIM", "color": 1})

    if "BLK_BOLT" not in doc.blocks:
        blk = doc.blocks.new("BLK_BOLT")
        blk.add_circle((0.0, 0.0), radius=0.5, dxfattribs={"layer": "S-BOLT"})
        blk.add_line((-0.7, 0.0), (0.7, 0.0), dxfattribs={"layer": "S-WELD-DIM"})
        blk.add_line((0.0, -0.7), (0.0, 0.7), dxfattribs={"layer": "S-WELD-DIM"})


class A1SheetManager:
    """مدیریت چیدمان شیت‌های استاندارد A1 کنار هم در Model Space."""

    def __init__(
        self,
        doc: ezdxf.document.Drawing,
        scale: float = 10.0,
        project_name: str = "SteelConnPro Project",
        consultant_name: str = "SteelConnPro Engineering",
        origin_x: float = 0.0,
        origin_y: float = 0.0,
    ) -> None:
        self.doc = doc
        self.msp = doc.modelspace()
        self.scale = float(scale)
        self.project_name = project_name
        self.consultant_name = consultant_name
        self.origin_x = float(origin_x)
        self.origin_y = float(origin_y)

        self.sheet_w = 841.0 * self.scale
        self.sheet_h = 594.0 * self.scale
        self.sheet_gap = 80.0 * self.scale
        self.sheet_index = 0

    def add_sheet(self, sheet_title: str, sheet_code: str, scale_label: str = "1:10") -> Dict[str, float]:
        idx = self.sheet_index
        self.sheet_index += 1

        x0 = self.origin_x + idx * (self.sheet_w + self.sheet_gap)
        y0 = self.origin_y
        w, h = self.sheet_w, self.sheet_h
        m_out = 10.0 * self.scale
        m_left = 25.0 * self.scale
        m_in = 12.0 * self.scale

        self.msp.add_lwpolyline([(x0, y0), (x0 + w, y0), (x0 + w, y0 + h), (x0, y0 + h)], close=True, dxfattribs={"layer": "S-FRAME-OUTER"})
        ix0, iy0 = x0 + m_left, y0 + m_out
        ix1, iy1 = x0 + w - m_out, y0 + h - m_out
        self.msp.add_lwpolyline([(ix0, iy0), (ix1, iy0), (ix1, iy1), (ix0, iy1)], close=True, dxfattribs={"layer": "S-FRAME-INNER"})

        tk = 6.0 * self.scale
        mx, my = (ix0 + ix1) / 2.0, (iy0 + iy1) / 2.0
        self.msp.add_line((mx, iy0), (mx, iy0 + tk), dxfattribs={"layer": "S-PLATE"})
        self.msp.add_line((mx, iy1), (mx, iy1 - tk), dxfattribs={"layer": "S-PLATE"})
        self.msp.add_line((ix0, my), (ix0 + tk, my), dxfattribs={"layer": "S-PLATE"})
        self.msp.add_line((ix1, my), (ix1 - tk, my), dxfattribs={"layer": "S-PLATE"})

        tb_w, tb_h = 185.0 * self.scale, 68.0 * self.scale
        tx0, ty0 = ix1 - tb_w, iy0
        self._draw_titleblock(tx0, ty0, tb_w, tb_h, sheet_title, sheet_code, scale_label)

        return {
            "sheet_x0": x0, "sheet_y0": y0,
            "x_min": ix0 + m_in, "x_max": ix1 - m_in,
            "y_min": iy0 + tb_h + m_in, "y_max": iy1 - m_in,
            "tb_x0": tx0, "tb_y0": ty0, "tb_w": tb_w, "tb_h": tb_h,
            "full_y_min": iy0 + m_in,
        }

    def _draw_titleblock(self, x0: float, y0: float, w: float, h: float, sheet_title: str, sheet_code: str, scale_label: str) -> None:
        msp = self.msp
        s = self.scale
        msp.add_lwpolyline([(x0, y0), (x0 + w, y0), (x0 + w, y0 + h), (x0, y0 + h)], close=True, dxfattribs={"layer": "S-TITLEBLOCK"})
        for f in (0.20, 0.42, 0.64, 0.82):
            msp.add_line((x0, y0 + h * f), (x0 + w, y0 + h * f), dxfattribs={"layer": "S-TITLEBLOCK"})
        msp.add_line((x0 + w * 0.58, y0), (x0 + w * 0.58, y0 + h * 0.42), dxfattribs={"layer": "S-TITLEBLOCK"})
        msp.add_line((x0 + w * 0.30, y0), (x0 + w * 0.30, y0 + h * 0.20), dxfattribs={"layer": "S-TITLEBLOCK"})

        date_str = datetime.now().strftime("%Y-%m-%d")
        add_text(msp, self.consultant_name, x0 + w * 0.50, y0 + h * 0.91, 4.2 * s, "S-TEXT-SUB", "STYLE_TITLE", center=True)
        add_text(msp, f"PROJECT: {self.project_name}", x0 + w * 0.50, y0 + h * 0.73, 3.6 * s, "S-TEXT-NOTE", "STYLE_ENG", center=True)
        add_text(msp, sheet_title, x0 + w * 0.50, y0 + h * 0.53, 3.8 * s, "S-TEXT-TITLE", "STYLE_ENG", center=True)
        add_text(msp, f"DATE: {date_str}", x0 + w * 0.29, y0 + h * 0.31, 2.6 * s, "S-TEXT-NOTE", "STYLE_ENG", center=True)
        add_text(msp, f"SCALE: {scale_label}", x0 + w * 0.79, y0 + h * 0.31, 2.8 * s, "S-TEXT-NOTE", "STYLE_ENG", center=True)
        add_text(msp, "CODE: MABHAS 10", x0 + w * 0.15, y0 + h * 0.10, 2.3 * s, "S-TEXT-NOTE", "STYLE_ENG", center=True)
        add_text(msp, "SteelConnPro v2", x0 + w * 0.44, y0 + h * 0.10, 2.3 * s, "S-TEXT-SUB", "STYLE_ENG", center=True)
        add_text(msp, sheet_code, x0 + w * 0.79, y0 + h * 0.10, 3.8 * s, "S-TEXT-TITLE", "STYLE_TITLE", center=True)


def add_text(
    space,
    text: str,
    x: float,
    y: float,
    height: float,
    layer: str = "S-TEXT-NOTE",
    style: str = "STYLE_ENG",
    center: bool = False,
    rotation: float = 0.0,
    align: Optional[TextEntityAlignment] = None,
    color: Optional[int] = None,
):
    attribs: Dict[str, Any] = {
        "height": float(height),
        "layer": layer,
        "style": style,
        "rotation": float(rotation),
    }
    if color is not None:
        attribs["color"] = int(color)
    ent = space.add_text(str(text), dxfattribs=attribs)
    target_align = align or (TextEntityAlignment.MIDDLE_CENTER if center else TextEntityAlignment.MIDDLE_LEFT)
    ent.set_placement((float(x), float(y)), align=target_align)
    return ent


def add_linear_dim(
    space,
    p1: Tuple[float, float],
    p2: Tuple[float, float],
    distance: float,
    angle: float = 0.0,
    dimstyle: str = "DIM_1_10",
    override_text: Optional[str] = None,
) -> None:
    d = math.hypot(p2[0] - p1[0], p2[1] - p1[1])
    if d < 1e-6:
        return
    if angle == 0.0:
        base_pt = (
            (p1[0] + p2[0]) / 2.0,
            max(p1[1], p2[1]) + distance if distance >= 0 else min(p1[1], p2[1]) + distance,
        )
    else:
        base_pt = (
            min(p1[0], p2[0]) + distance if distance <= 0 else max(p1[0], p2[0]) + distance,
            (p1[1] + p2[1]) / 2.0,
        )

    dim = space.add_linear_dim(
        base=base_pt, p1=p1, p2=p2, angle=angle, dimstyle=dimstyle, dxfattribs={"layer": "S-WELD-DIM"}
    )
    if override_text is not None:
        dim.dimension.dxf.text = str(override_text)
    dim.render()


def add_rect_hatch(
    space,
    x: float,
    y: float,
    w: float,
    h: float,
    pattern: str = "ANSI31",
    scale: float = 12.0,
    angle: float = 0.0,
    layer: str = "S-HATCH-STEEL",
    color: int = 1,
) -> None:
    """هاشور مهندسی مستطیل (ANSI31 قرمز برای ورق فولادی یا AR-CONC خاکستری برای بتن)."""
    if w <= 1e-3 or h <= 1e-3:
        return
    hatch = space.add_hatch(color=color, dxfattribs={"layer": layer})
    hatch.set_pattern_fill(pattern, scale=scale, angle=angle)
    hatch.paths.add_polyline_path([(x, y), (x + w, y), (x + w, y + h), (x, y + h)], is_closed=True)


def add_leader_callout(
    space,
    pt_target: Tuple[float, float],
    pt_knee: Tuple[float, float],
    shelf_len: float,
    label: str,
    text_h: float = 24.0,
    dot_head: bool = False,
) -> None:
    """لیدر قرمز با فلش یا نقطه قرمز (dot_head=True برای لیدر بتن CFT) و متن زرد بالای خط."""
    x0, y0 = pt_target
    x1, y1 = pt_knee
    x2 = x1 + shelf_len

    if dot_head:
        r_dot = text_h * 0.42
        space.add_circle(pt_target, radius=r_dot, dxfattribs={"layer": "S-WELD-DIM", "color": 1})
        h = space.add_hatch(color=1, dxfattribs={"layer": "S-WELD-DIM"})
        ep = h.paths.add_edge_path()
        ep.add_arc(center=pt_target, radius=r_dot, start_angle=0, end_angle=360)
    else:
        dx, dy = x1 - x0, y1 - y0
        L = max(1e-6, math.hypot(dx, dy))
        ux, uy = dx / L, dy / L
        arr_l, arr_w = text_h * 0.78, text_h * 0.24
        ax1 = (x0 + ux * arr_l - uy * arr_w, y0 + uy * arr_l + ux * arr_w)
        ax2 = (x0 + ux * arr_l + uy * arr_w, y0 + uy * arr_l - ux * arr_w)
        space.add_solid([pt_target, ax1, ax2], dxfattribs={"layer": "S-WELD-DIM", "color": 1})

    space.add_lwpolyline([pt_target, pt_knee, (x2, y1)], dxfattribs={"layer": "S-WELD-DIM"})
    align = TextEntityAlignment.BOTTOM_LEFT if shelf_len >= 0 else TextEntityAlignment.BOTTOM_RIGHT
    tx = x1 + (text_h * 0.35 if shelf_len >= 0 else -text_h * 0.35)
    add_text(space, label, tx, y1 + text_h * 0.22, text_h, layer="S-TEXT-NOTE", align=align)


def add_fillet_weld_symbol(
    space,
    pt_weld: Tuple[float, float],
    dir_x: float = -1.0,
    dir_y: float = -1.0,
    aw_mm: float = 10.0,
    scale: float = 1.0,
) -> None:
    """علامت استاندارد جوش گوشه دوطرفه + عدد بعد جوش."""
    x0, y0 = pt_weld
    lx = 60.0 * scale * (1.0 if dir_x >= 0 else -1.0)
    ly = 60.0 * scale * (1.0 if dir_y >= 0 else -1.0)
    x1, y1 = x0 + lx, y0 + ly
    shelf = 85.0 * scale * (1.0 if dir_x >= 0 else -1.0)
    x2 = x1 + shelf

    space.add_lwpolyline([(x0, y0), (x1, y1), (x2, y1)], dxfattribs={"layer": "S-WELD-DIM"})
    tri_s = 22.0 * scale
    xm = (x1 + x2) / 2.0
    space.add_lwpolyline([(xm, y1), (xm, y1 + tri_s), (xm + tri_s, y1)], close=True, dxfattribs={"layer": "S-WELD-DIM"})
    space.add_lwpolyline([(xm, y1), (xm, y1 - tri_s), (xm + tri_s, y1)], close=True, dxfattribs={"layer": "S-WELD-DIM"})
    add_text(space, f"{int(round(aw_mm))}", xm - tri_s * 0.7, y1, 22.0 * scale, layer="S-TEXT-NOTE", align=TextEntityAlignment.MIDDLE_RIGHT)


def add_bevel_weld_symbol(
    space,
    pt_weld: Tuple[float, float],
    dir_x: float = 1.0,
    dir_y: float = 1.0,
    scale: float = 1.0,
) -> None:
    """علامت استاندارد جوش شیاری تک‌لبه ۴۵ درجه (Bevel Groove CJP) برای گوشه‌های باکس و وصله ستون."""
    x0, y0 = pt_weld
    sx = 1.0 if dir_x >= 0 else -1.0
    sy = 1.0 if dir_y >= 0 else -1.0
    x1, y1 = x0 + 55.0 * scale * sx, y0 + 55.0 * scale * sy
    x2 = x1 + 80.0 * scale * sx
    space.add_lwpolyline([(x0, y0), (x1, y1), (x2, y1)], dxfattribs={"layer": "S-WELD-DIM"})
    xm = (x1 + x2) / 2.0
    s_g = 24.0 * scale
    space.add_line((xm, y1), (xm, y1 - s_g), dxfattribs={"layer": "S-WELD-DIM"})
    space.add_line((xm, y1), (xm + s_g * 0.9, y1 - s_g), dxfattribs={"layer": "S-WELD-DIM"})


def add_level_marker(
    space,
    x_tip: float,
    y_level: float,
    elev_m: float,
    tag: str = "T.O.S.",
    scale: float = 1.0,
) -> None:
    """علامت استاندارد تراز ارتفاعی (مشابه -24.30 T.O.S. و -32.30 T.O.F.)."""
    sz = 36.0 * scale
    space.add_line((x_tip - sz * 3.8, y_level + sz * 1.15), (x_tip + sz * 0.7, y_level + sz * 1.15), dxfattribs={"layer": "S-PLATE"})
    space.add_line((x_tip, y_level), (x_tip, y_level + sz * 1.6), dxfattribs={"layer": "S-PLATE"})
    space.add_lwpolyline([(x_tip, y_level), (x_tip - sz * 0.75, y_level + sz * 0.9), (x_tip + sz * 0.75, y_level + sz * 0.9)], close=True, dxfattribs={"layer": "S-PLATE"})
    space.add_solid([(x_tip, y_level), (x_tip, y_level + sz * 0.9), (x_tip + sz * 0.75, y_level + sz * 0.9)], dxfattribs={"layer": "S-WELD-DIM", "color": 1})

    sign_str = f"{elev_m:+.2f}" if abs(elev_m) > 1e-4 else "±0.00"
    add_text(space, sign_str, x_tip - sz * 1.0, y_level + sz * 1.75, 42.0 * scale, layer="S-WELD-DIM", color=1, align=TextEntityAlignment.MIDDLE_RIGHT)
    add_text(space, tag, x_tip - sz * 1.0, y_level + sz * 0.55, 36.0 * scale, layer="S-WELD-DIM", color=1, align=TextEntityAlignment.MIDDLE_RIGHT)
def add_plan_level_marker(
    space,
    cx: float,
    cy: float,
    elev_m: float,
    tag: str = "T.O.S.",
    radius: float = 55.0,
) -> None:
    """علامت استاندارد تراز طبقه در پلان (مشابه -32.300 T.O.F.)."""
    space.add_circle((cx, cy), radius=radius, dxfattribs={"layer": "S-PLATE"})
    space.add_line((cx, cy - radius * 1.45), (cx, cy + radius * 1.45), dxfattribs={"layer": "S-PLATE"})
    space.add_line((cx - radius * 1.55, cy), (cx + radius * 5.8, cy), dxfattribs={"layer": "S-PLATE"})

    for start_deg in (0.0, 180.0):
        pts = [(cx, cy)]
        for k in range(13):
            ang = math.radians(start_deg + k * (90.0 / 12.0))
            pts.append((cx + radius * 0.94 * math.cos(ang), cy + radius * 0.94 * math.sin(ang)))
        h = space.add_hatch(color=2, dxfattribs={"layer": "S-PLATE"})
        h.set_pattern_fill("ANSI31", scale=max(1.5, radius * 0.12), angle=45.0)
        h.paths.add_polyline_path(pts, is_closed=True)

    sign_str = f"{elev_m:+.3f}" if abs(elev_m) > 1e-4 else "±0.000"
    add_text(space, sign_str, cx + radius * 1.35, cy + radius * 0.62, radius * 0.92, layer="S-WELD-DIM", color=1, align=TextEntityAlignment.MIDDLE_LEFT)
    add_text(space, tag, cx + radius * 1.35, cy - radius * 0.62, radius * 0.78, layer="S-WELD-DIM", color=1, align=TextEntityAlignment.MIDDLE_LEFT)

def add_detail_title(
    space,
    title: str,
    scale_text: str,
    x_center: float,
    y_line: float,
    width: float,
    title_h: float = 42.0,
    right_note: str = "",
) -> None:
    x_left = x_center - width / 2.0
    x_right = x_center + width / 2.0
    add_text(space, title, x_center, y_line + title_h * 0.85, title_h, layer="S-TEXT-TITLE", style="STYLE_TITLE", center=True)
    space.add_lwpolyline([(x_left, y_line), (x_right, y_line)], dxfattribs={"layer": "S-TEXT-SUB", "const_width": title_h * 0.24})
    space.add_line((x_left, y_line - title_h * 0.35), (x_right, y_line - title_h * 0.35), dxfattribs={"layer": "S-WELD-DIM"})
    add_text(space, scale_text, x_left, y_line - title_h * 0.95, title_h * 0.55, layer="S-TEXT-NOTE", style="STYLE_ENG", align=TextEntityAlignment.MIDDLE_LEFT)
    if right_note:
        add_text(space, right_note, x_right, y_line - title_h * 0.95, title_h * 0.52, layer="S-TEXT-NOTE", style="STYLE_ENG", align=TextEntityAlignment.MIDDLE_RIGHT)


def add_section_circle_title(
    space,
    sec_name: str,
    steel_grade: str,
    scale_text: str,
    x_center: float,
    y_line: float,
    width: float,
    title_h: float = 44.0,
) -> None:
    """تیتر استاندارد ستون: برای نام کوتاه دایره قرمز (CF11) و برای نام طولانی تیتر خطی جمع‌وجور."""
    x_left = x_center - width * 0.52

    if len(sec_name) <= 7:
        r_circ = title_h * 1.55
        cx_circ = x_center + width * 0.34
        x_right = cx_circ + r_circ
        add_text(space, "SECTION", x_left + width * 0.30, y_line + title_h * 0.82, title_h, layer="S-TEXT-TITLE", style="STYLE_TITLE", center=True)
        space.add_circle((cx_circ, y_line), radius=r_circ, dxfattribs={"layer": "S-WELD-DIM"})
        space.add_line((cx_circ, y_line), (cx_circ, y_line - r_circ), dxfattribs={"layer": "S-WELD-DIM"})
        name_h = min(title_h * 0.82, (r_circ * 1.55) / max(3, len(sec_name)) * 1.4)
        add_text(space, sec_name, cx_circ, y_line + r_circ * 0.35, name_h, layer="S-TEXT-TITLE", style="STYLE_TITLE", center=True)
        space.add_lwpolyline([(x_left, y_line), (x_right, y_line)], dxfattribs={"layer": "S-TEXT-SUB", "const_width": title_h * 0.18})
        space.add_line((x_left, y_line - title_h * 0.28), (cx_circ - r_circ * 0.95, y_line - title_h * 0.28), dxfattribs={"layer": "S-WELD-DIM"})
    else:
        name_h = min(title_h * 0.88, (width * 1.05) / max(8, len(sec_name) + 8) * 1.55)
        x_right = x_center + width * 0.52
        add_text(space, f'SECTION "{sec_name}"', x_center, y_line + title_h * 0.78, name_h, layer="S-TEXT-TITLE", style="STYLE_TITLE", center=True)
        space.add_lwpolyline([(x_left, y_line), (x_right, y_line)], dxfattribs={"layer": "S-TEXT-SUB", "const_width": title_h * 0.18})
        space.add_line((x_left, y_line - title_h * 0.28), (x_right, y_line - title_h * 0.28), dxfattribs={"layer": "S-WELD-DIM"})

    add_text(space, scale_text, x_left, y_line - title_h * 0.88, title_h * 0.54, layer="S-TEXT-NOTE", align=TextEntityAlignment.MIDDLE_LEFT)
    add_text(space, steel_grade, x_left + width * 0.48, y_line - title_h * 0.88, title_h * 0.56, layer="S-WELD-DIM", color=1, style="STYLE_TITLE", align=TextEntityAlignment.MIDDLE_CENTER)
def draw_cad_table(
    space,
    x0: float,
    y_top: float,
    title: str,
    headers: List[str],
    rows: List[List[Any]],
    col_widths: List[float],
    row_h: float = 70.0,
    hdr_h: float = 110.0,
    title_h: float = 85.0,
    text_h: float = 28.0,
) -> float:
    total_w = sum(col_widths)
    y_cur = y_top

    if title:
        space.add_lwpolyline([(x0, y_cur), (x0 + total_w, y_cur), (x0 + total_w, y_cur - title_h), (x0, y_cur - title_h)], close=True, dxfattribs={"layer": "S-TABLE-BORDER"})
        add_text(space, title, x0 + total_w / 2.0, y_cur - title_h / 2.0, text_h * 1.25, layer="S-TEXT-TITLE", style="STYLE_TITLE", center=True)
        y_cur -= title_h

    space.add_lwpolyline([(x0, y_cur), (x0 + total_w, y_cur), (x0 + total_w, y_cur - hdr_h), (x0, y_cur - hdr_h)], close=True, dxfattribs={"layer": "S-TABLE-BORDER"})
    cx = x0
    for htxt, cw in zip(headers, col_widths):
        space.add_line((cx, y_cur), (cx, y_cur - hdr_h), dxfattribs={"layer": "S-TABLE-BORDER"})
        add_text(space, str(htxt), cx + cw / 2.0, y_cur - hdr_h / 2.0, text_h * 0.92, layer="S-TEXT-SUB", style="STYLE_ENG", center=True)
        cx += cw
    space.add_line((x0 + total_w, y_cur), (x0 + total_w, y_cur - hdr_h), dxfattribs={"layer": "S-TABLE-BORDER"})
    y_cur -= hdr_h

    for r_vals in rows:
        space.add_line((x0, y_cur - row_h), (x0 + total_w, y_cur - row_h), dxfattribs={"layer": "S-TABLE-BORDER"})
        cx = x0
        for val, cw in zip(r_vals, col_widths):
            space.add_line((cx, y_cur), (cx, y_cur - row_h), dxfattribs={"layer": "S-TABLE-BORDER"})
            add_text(space, str(val), cx + cw / 2.0, y_cur - row_h / 2.0, text_h * 0.88, layer="S-TEXT-NOTE", style="STYLE_ENG", center=True)
            cx += cw
        space.add_line((x0 + total_w, y_cur), (x0 + total_w, y_cur - row_h), dxfattribs={"layer": "S-TABLE-BORDER"})
        y_cur -= row_h

    return y_cur