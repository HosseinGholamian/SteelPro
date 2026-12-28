# -*- coding: utf-8 -*-
"""
reports/dxf/sheet_base_plates.py
تولید شیت‌های اجرایی استاندارد A1 اتوکد برای کف‌ستون‌ها (سبک برج زاگرس — شیت‌های S-10):
  • شیت S-10-PLAN : پلان موقعیت کل کف‌ستون‌ها با آکس‌بندی، حباب آکس، زنجیره ابعاد، برچسب‌های دوکادره C-xx / BP-xx و تراز T.O.F.
  • شیت‌های S-10A, S-10B, ... : دیتیل کامل تمام تیپ‌های کف‌ستون (۲ تیپ بزرگ در هر شیت، بدون حذف حتی یک تیپ!):
      ۱) پلان اجرایی با زنجیره ابعاد کامل پیچ‌ها و لچکی‌ها، مهره‌های شش‌گوش + سوراخ + محور قرمز،
         مثلث‌های جوش قرمز و هاشور جوش، میلگردها و خاموت‌های CFT (مربعی+لوزی) + راهنمای خاموت‌ها
      ۲) مقطع قائم SECTION A-A با ستون، لچکی ذوزنقه‌ای، ورق کف‌ستون هاشورخورده، گروت پخ‌دار،
         میل‌مهارها با مهره دوبل و ورق انتهایی/قلاب، خاموت دورپیچ، کلید برشی و بتن مگر
      ۳) برش قطعه سخت‌کننده (STIFFENER PLATE) با ابعاد کارگاهی دقیق
      ۴) نمای ایزومتریک ۳بعدی (3D ISO VIEW) با موتور iso_engine.py
  • شیت پایانی S-10-SCH : جدول جامع تیپ‌بندی تمام کف‌ستون‌ها + نکات اجرایی مبحث ۹ و ۱۰
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from core.logger import debug_step, get_logger
from reports.dxf.cad_standards import (
    A1SheetManager,
    add_detail_title,
    add_fillet_weld_symbol,
    add_leader_callout,
    add_linear_dim,
    add_plan_level_marker,
    add_rect_hatch,
    add_section_circle_title,
    add_text,
    create_standard_dxf_doc,
    draw_cad_table,
)
from reports.dxf.iso_engine import draw_iso_box, iso_pt


def _rect(msp: Any, x: float, y: float, w: float, h: float, layer: str = "S-PLATE", color: Optional[int] = None) -> None:
    attr: Dict[str, Any] = {"layer": layer}
    if color is not None:
        attr["color"] = int(color)
    msp.add_lwpolyline([(x, y), (x + w, y), (x + w, y + h), (x, y + h)], close=True, dxfattribs=attr)


def _filled_tri(msp: Any, p1: Tuple[float, float], p2: Tuple[float, float], p3: Tuple[float, float], layer: str = "S-WELD-DIM", color: int = 1) -> None:
    try:
        msp.add_solid([p1, p2, p3], dxfattribs={"layer": layer, "color": color})
    except Exception:
        msp.add_lwpolyline([p1, p2, p3], close=True, dxfattribs={"layer": layer, "color": color})


def _hex_poly(cx: float, cy: float, r: float) -> List[Tuple[float, float]]:
    return [(cx + r * math.cos(math.radians(60 * k)), cy + r * math.sin(math.radians(60 * k))) for k in range(6)]


def _draw_concrete_dots(msp: Any, x0: float, y0: float, w: float, h: float, step: float = 42.0, layer: str = "S-HATCH") -> None:
    """ترسیم بافت تمیز سنگدانه بتن بدون مشکل مقیاس بزرگ AR-CONC در اتوکد."""
    if w < 12.0 or h < 12.0:
        return
    nx = max(2, min(16, int(w / max(15.0, step))))
    ny = max(2, min(14, int(h / max(15.0, step))))
    dx = w / (nx + 1)
    dy = h / (ny + 1)
    for i in range(1, nx + 1):
        for j in range(1, ny + 1):
            px = x0 + i * dx + (((i * 7 + j * 13) % 5) - 2) * dx * 0.14
            py = y0 + j * dy + (((i * 11 + j * 5) % 5) - 2) * dy * 0.14
            if (i + j) % 3 == 0:
                s = max(3.5, min(9.0, min(dx, dy) * 0.16))
                msp.add_lwpolyline([(px, py + s), (px - s, py - s * 0.7), (px + s, py - s * 0.7)], close=True, dxfattribs={"layer": layer, "color": 8})
            else:
                msp.add_circle((px, py), radius=max(1.5, min(3.2, min(dx, dy) * 0.055)), dxfattribs={"layer": layer, "color": 8})


def _draw_cut_break_line(msp: Any, x1: float, x2: float, y: float, amp: float = 16.0) -> None:
    xm = 0.5 * (x1 + x2)
    pts = [(x1 - 24.0, y), (xm - 22.0, y), (xm - 8.0, y + amp), (xm + 8.0, y - amp), (xm + 22.0, y), (x2 + 24.0, y)]
    msp.add_lwpolyline(pts, dxfattribs={"layer": "S-WELD-DIM", "color": 1})


def _draw_section_cut_arrow(msp: Any, x: float, y: float, label: str, point_up: bool = True) -> None:
    r = 42.0
    msp.add_circle((x, y), radius=r, dxfattribs={"layer": "S-STEEL-MAIN", "color": 3})
    s = 1.0 if point_up else -1.0
    p_tip = (x, y + s * (r * 1.48))
    p_l = (x - r * 0.85, y + s * (r * 0.55))
    p_r = (x + r * 0.85, y + s * (r * 0.55))
    msp.add_lwpolyline([p_l, p_tip, p_r], dxfattribs={"layer": "S-STEEL-MAIN", "color": 3})
    add_text(msp, label, x, y, 22.0, layer="S-TEXT-TITLE", center=True, color=3)


def _draw_iso_base_plate(msp: Any, ox: float, oy: float, r: Any, type_id: str) -> None:
    """نمای ایزومتریک ۳بعدی (۳۰ درجه) کف‌ستون: ورق کف‌ستون + ستون + سخت‌کننده‌ها + میل‌مهارها + کلید برشی."""
    B = max(350.0, float(r.B_mm))
    D = max(350.0, float(r.D_mm))
    tp = max(20.0, float(r.tp_mm))
    dc = max(140.0, float(r.col_d_mm))
    bfc = max(140.0, float(r.col_bf_mm))
    tfc = max(12.0, float(r.col_tf_mm))
    twc = max(10.0, float(r.col_tw_mm))
    hs = max(160.0, float(r.stiffener_height_mm or 250.0)) if r.has_stiffeners else 0.0
    ts = max(12.0, float(r.stiffener_thk_mm or 15.0)) if r.has_stiffeners else 0.0
    is_box = str(r.shape_family or "I").upper() in ("BOX", "CFT", "HSS")

    # مقیاس‌گذاری تمیز تا نمای ایزومتریک کاملاً داخل کادر بنشیند
    sc = min(0.42, 460.0 / max(B, D, hs + 260.0))
    Bs, Ds, tps = B * sc, D * sc, max(16.0, tp * sc)
    dcs, bfcs = dc * sc, bfc * sc
    tfcs, twcs = max(8.0, tfc * sc), max(6.0, twc * sc)
    hss, tss = hs * sc, max(7.0, ts * sc)
    col_h = max(280.0, hss + 140.0)

    # ۱) پایه بتنی / گروت زیرین
    draw_iso_box(msp, ox, oy, -Bs * 0.62, Bs * 0.62, -Ds * 0.62, Ds * 0.62, -95.0, -24.0, layer="S-CONCRETE")
    draw_iso_box(msp, ox, oy, -Bs * 0.52, Bs * 0.52, -Ds * 0.52, Ds * 0.52, -24.0, 0.0, layer="S-HATCH")

    # ۲) کلید برشی زیر ورق (در صورت وجود)
    if r.has_shear_key:
        sk_h = min(140.0, max(70.0, float(r.shear_key_length_mm or 220.0) * sc))
        draw_iso_box(msp, ox, oy, -dcs * 0.22, dcs * 0.22, -bfcs * 0.22, bfcs * 0.22, -sk_h, 0.0, layer="S-STEEL-COL", draw_hidden=True)

    # ۳) ورق کف‌ستون
    draw_iso_box(msp, ox, oy, -Bs / 2, Bs / 2, -Ds / 2, Ds / 2, 0.0, tps, layer="S-PLATE")

    # ۴) ستون (BOX/CFT یا H)
    if is_box:
        draw_iso_box(msp, ox, oy, -dcs / 2, dcs / 2, -bfcs / 2, bfcs / 2, tps, tps + col_h, layer="S-STEEL-MAIN")
        in_top = [
            iso_pt(-dcs / 2 + twcs, -bfcs / 2 + tfcs, tps + col_h, ox, oy),
            iso_pt(dcs / 2 - twcs, -bfcs / 2 + tfcs, tps + col_h, ox, oy),
            iso_pt(dcs / 2 - twcs, bfcs / 2 - tfcs, tps + col_h, ox, oy),
            iso_pt(-dcs / 2 + twcs, bfcs / 2 - tfcs, tps + col_h, ox, oy),
        ]
        msp.add_lwpolyline(in_top, close=True, dxfattribs={"layer": "S-STEEL-MAIN"})
    else:
        draw_iso_box(msp, ox, oy, -dcs / 2, -dcs / 2 + tfcs, -bfcs / 2, bfcs / 2, tps, tps + col_h, layer="S-STEEL-MAIN")
        draw_iso_box(msp, ox, oy, dcs / 2 - tfcs, dcs / 2, -bfcs / 2, bfcs / 2, tps, tps + col_h, layer="S-STEEL-MAIN")
        draw_iso_box(msp, ox, oy, -dcs / 2 + tfcs, dcs / 2 - tfcs, -twcs / 2, twcs / 2, tps, tps + col_h, layer="S-STEEL-MAIN")

    # ۵) سخت‌کننده‌های ذوزنقه‌ای (پشتیبانی از مختصات دستی custom_stiffener_segments_mm + حالت خودکار)
    _c_segs_iso = list(getattr(r, "custom_stiffener_segments_mm", None) or [])
    if _c_segs_iso:
        for _sg in _c_segs_iso:
            x1s, y1s = float(_sg.get("x1", 0.0)) * sc, float(_sg.get("y1", 0.0)) * sc
            x2s, y2s = float(_sg.get("x2", 0.0)) * sc, float(_sg.get("y2", 0.0)) * sc
            hs_s = max(20.0, float(_sg.get("h_mm", r.stiffener_height_mm or 250.0)) * sc)
            ts_s = max(6.0, float(_sg.get("t_mm", r.stiffener_thk_mm or 15.0)) * sc)
            if abs(x2s - x1s) >= abs(y2s - y1s):
                ym_s = 0.5 * (y1s + y2s)
                draw_iso_box(msp, ox, oy, min(x1s, x2s), max(x1s, x2s), ym_s - ts_s / 2, ym_s + ts_s / 2, tps, tps + hs_s * 0.72, layer="S-STIFF")
            else:
                xm_s = 0.5 * (x1s + x2s)
                draw_iso_box(msp, ox, oy, xm_s - ts_s / 2, xm_s + ts_s / 2, min(y1s, y2s), max(y1s, y2s), tps, tps + hs_s * 0.72, layer="S-STIFF")
    elif r.has_stiffeners and hss > 20.0:
        y_sts = [float(v) * sc for v in (getattr(r, "stiffener_y_positions_mm", None) or [])]
        if not y_sts:
            y_sts = [-(bfcs / 2 - tss / 2), (bfcs / 2 - tss / 2)]
        for ys in y_sts:
            for sgn in (-1.0, 1.0):
                x_a, x_b = (dcs / 2, Bs / 2) if sgn > 0 else (-Bs / 2, -dcs / 2)
                draw_iso_box(msp, ox, oy, x_a, x_b, ys - tss / 2, ys + tss / 2, tps, tps + hss * 0.72, layer="S-STIFF")
        x_sts = [float(v) * sc for v in (getattr(r, "stiffener_x_positions_mm", None) or [])]
        for xs in x_sts:
            for sgn in (-1.0, 1.0):
                y_a, y_b = (bfcs / 2, Ds / 2) if sgn > 0 else (-Ds / 2, -bfcs / 2)
                draw_iso_box(msp, ox, oy, xs - tss / 2, xs + tss / 2, y_a, y_b, tps, tps + hss * 0.72, layer="S-STIFF")

    # ۶) میل‌مهارها با مهره بالایی
    coords = list(getattr(r, "anchor_coords_mm", None) or [])
    br = max(6.0, 0.55 * float(r.anchor_diam_draw_mm or 24.0) * sc)
    for xm, ym in coords:
        ax, ay = float(xm) * sc, float(ym) * sc
        draw_iso_box(msp, ox, oy, ax - br, ax + br, ay - br, ay + br, tps, tps + 42.0, layer="S-BOLT")
        p_top = iso_pt(ax, ay, tps, ox, oy)
        p_bot = iso_pt(ax, ay, -120.0, ox, oy)
        msp.add_line(p_top, p_bot, dxfattribs={"layer": "S-HIDDEN"})

    iso_bot_y = iso_pt(-Bs * 0.62, -Ds * 0.62, -120.0, ox, oy)[1]
    add_detail_title(msp, f"{type_id} — 3D ISO VIEW", "N.T.S.", ox, iso_bot_y - 115.0, 640.0, title_h=24.0)


def _draw_one_base_plate_pro(msp: Any, grp: Any, slot_x0: float, slot_x1: float, y_min: float, y_max: float) -> None:
    """
    ترسیم یک تیپ کف‌ستون با استاندارد اجرایی برج زاگرس در نیم‌شیت A1:
      • بالا-چپ : پلان دقیق با زنجیره ابعاد پیچ‌ها و لچکی‌ها + جوش قرمز + میلگرد/خاموت CFT + راهنمای خاموت‌ها
      • پایین-چپ: برش SECTION A-A با ستون، لچکی، هاشور ورق، گروت، میل‌مهار کامل، خاموت، کلید برشی و بتن مگر
      • بالا-راست: قطعه کارگاهی سخت‌کننده (STIFFENER PLATE)
      • پایین-راست: نمای ایزومتریک ۳بعدی (3D ISO VIEW)
    """
    r = grp.design_result
    B = max(350.0, float(r.B_mm))
    D = max(350.0, float(r.D_mm))
    dc = max(120.0, float(r.col_d_mm))
    bfc = max(120.0, float(r.col_bf_mm))
    tfc = max(10.0, float(r.col_tf_mm))
    twc = max(8.0, float(r.col_tw_mm))
    tp = max(15.0, float(r.tp_mm))
    gr = max(40.0, float(r.grout_mm))
    edge = max(40.0, float(r.edge_dist_mm or 60.0))
    is_box = str(r.shape_family or "I").upper() in ("BOX", "CFT", "HSS")

    # مقیاس یکنواخت پلان و مقطع تا با حاشیه ابعاد و لیدرها کاملاً داخل نیم‌شیت جا شود
    slot_w = slot_x1 - slot_x0
    sc = min(0.85, 1180.0 / max(B, D))
    Bs, Ds = B * sc, D * sc
    dcs, bfcs = dc * sc, bfc * sc
    tfcs, twcs = max(10.0, tfc * sc), max(8.0, twc * sc)

    cx_plan = slot_x0 + slot_w * 0.34
    cy_plan = y_max - 1220.0
    x0, y0 = cx_plan - Bs / 2.0, cy_plan - Ds / 2.0

    # ── ۱) آکس‌های تقارن (Dash-Dot) ──
    msp.add_line((x0 - 210.0, cy_plan), (x0 + Bs + 210.0, cy_plan), dxfattribs={"layer": "S-GRID"})
    msp.add_line((cx_plan, y0 - 180.0), (cx_plan, y0 + Ds + 210.0), dxfattribs={"layer": "S-GRID"})

    # ── ۲) کانتور ورق کف‌ستون (فیروزه‌ای) + کانتور داخلی ──
    _rect(msp, x0, y0, Bs, Ds, layer="S-PLATE", color=4)

    # ── ۳) مقطع ستون (سبز) + نوار جوش پیرامونی قرمز + هسته بتنی/آرماتور CFT ──
    if is_box:
        _rect(msp, cx_plan - dcs / 2, cy_plan - bfcs / 2, dcs, bfcs, layer="S-STEEL-MAIN", color=3)
        in_x, in_y = cx_plan - dcs / 2 + twcs, cy_plan - bfcs / 2 + tfcs
        in_w, in_h = max(24.0, dcs - 2 * twcs), max(24.0, bfcs - 2 * tfcs)
        _rect(msp, in_x, in_y, in_w, in_h, layer="S-STEEL-MAIN", color=3)
        # هاشور قرمز روی جداره مقطع باکس (مطابق پلان زاگرس!)
        add_rect_hatch(msp, cx_plan - dcs / 2, cy_plan - bfcs / 2, dcs, tfcs, pattern="ANSI31", scale=4.0, layer="S-WELD-DIM", color=1)
        add_rect_hatch(msp, cx_plan - dcs / 2, cy_plan + bfcs / 2 - tfcs, dcs, tfcs, pattern="ANSI31", scale=4.0, layer="S-WELD-DIM", color=1)
        add_rect_hatch(msp, cx_plan - dcs / 2, in_y, twcs, in_h, pattern="ANSI31", scale=4.0, layer="S-WELD-DIM", color=1)
        add_rect_hatch(msp, cx_plan + dcs / 2 - twcs, in_y, twcs, in_h, pattern="ANSI31", scale=4.0, layer="S-WELD-DIM", color=1)
        # مثلث‌های جوش گوشه در ۴ کنج ستون
        wsz = max(14.0, min(28.0, tfcs * 0.9))
        for sx in (-1.0, 1.0):
            for sy in (-1.0, 1.0):
                px = cx_plan + sx * dcs / 2
                py = cy_plan + sy * bfcs / 2
                _filled_tri(msp, (px, py), (px - sx * wsz, py), (px, py - sy * wsz), color=1)
        if r.is_cft:
            _draw_concrete_dots(msp, in_x + 6, in_y + 6, in_w - 12, in_h - 12, step=38.0)
            # میلگردهای طولی و خاموت‌های مربعی + لوزی داخل CFT (سبک برج زاگرس!)
            cov = max(24.0, min(in_w, in_h) * 0.16)
            rx0, ry0 = in_x + cov, in_y + cov
            rw, rh = max(30.0, in_w - 2 * cov), max(30.0, in_h - 2 * cov)
            _rect(msp, rx0, ry0, rw, rh, layer="S-STEEL-COL", color=5)  # خاموت پیرامونی آبی
            # خاموت لوزی داخلی (زرد)
            msp.add_lwpolyline([
                (rx0 + rw / 2, ry0), (rx0 + rw, ry0 + rh / 2),
                (rx0 + rw / 2, ry0 + rh), (rx0, ry0 + rh / 2),
            ], close=True, dxfattribs={"layer": "S-STIFF", "color": 2})
            n_bx = max(3, min(6, int(round(dc / 180.0))))
            n_by = max(3, min(6, int(round(bfc / 180.0))))
            bar_r = max(5.0, 8.0 * sc)
            for ix in range(n_bx):
                bx = rx0 + ix * rw / max(1, n_bx - 1)
                for iy in range(n_by):
                    if 0 < ix < n_bx - 1 and 0 < iy < n_by - 1:
                        continue
                    by = ry0 + iy * rh / max(1, n_by - 1)
                    msp.add_circle((bx, by), radius=bar_r, dxfattribs={"layer": "S-STIFF", "color": 2})
            # راهنمای تیپ خاموت‌ها بالای پلان (مطابق ردیف بالای image_26c0e4.png)
            leg_y = y0 + Ds + 255.0
            for k_l in range(3):
                lx = x0 + 90.0 + k_l * 240.0
                lw_s, lh_s = 135.0, 115.0
                if k_l == 0:
                    _rect(msp, lx, leg_y, lw_s, lh_s, layer="S-STEEL-COL", color=5)
                elif k_l == 1:
                    msp.add_lwpolyline([(lx + lw_s / 2, leg_y), (lx + lw_s, leg_y + lh_s / 2), (lx + lw_s / 2, leg_y + lh_s), (lx, leg_y + lh_s / 2)], close=True, dxfattribs={"layer": "S-STIFF", "color": 2})
                else:
                    msp.add_line((lx, leg_y + lh_s * 0.5), (lx + lw_s, leg_y + lh_s * 0.5), dxfattribs={"layer": "S-STIFF", "color": 2})
                    msp.add_line((lx + lw_s * 0.5, leg_y), (lx + lw_s * 0.5, leg_y + lh_s), dxfattribs={"layer": "S-STIFF", "color": 2})
    else:
        _rect(msp, cx_plan - dcs / 2, cy_plan - bfcs / 2, tfcs, bfcs, layer="S-STEEL-MAIN", color=3)
        _rect(msp, cx_plan + dcs / 2 - tfcs, cy_plan - bfcs / 2, tfcs, bfcs, layer="S-STEEL-MAIN", color=3)
        _rect(msp, cx_plan - dcs / 2 + tfcs, cy_plan - twcs / 2, max(10.0, dcs - 2 * tfcs), twcs, layer="S-STEEL-MAIN", color=3)

    # ── ۴) سخت‌کننده‌ها (زرد) — پشتیبانی از خطوط مختصاتی دستی custom_stiffener_segments_mm + حالت خودکار ──
    _c_segs_plan = list(getattr(r, "custom_stiffener_segments_mm", None) or [])
    y_sts_mm = [float(v) for v in (getattr(r, "stiffener_y_positions_mm", None) or [])]
    x_sts_mm = [float(v) for v in (getattr(r, "stiffener_x_positions_mm", None) or [])]
    if _c_segs_plan:
        for _sg in _c_segs_plan:
            px1, py1 = cx_plan + float(_sg.get("x1", 0.0)) * sc, cy_plan + float(_sg.get("y1", 0.0)) * sc
            px2, py2 = cx_plan + float(_sg.get("x2", 0.0)) * sc, cy_plan + float(_sg.get("y2", 0.0)) * sc
            L_s = math.hypot(px2 - px1, py2 - py1)
            if L_s < 2.0:
                continue
            ht = max(5.0, 0.5 * float(_sg.get("t_mm", 15.0)) * sc)
            nx_s, ny_s = -(py2 - py1) / L_s * ht, (px2 - px1) / L_s * ht
            poly_s = [(px1 + nx_s, py1 + ny_s), (px2 + nx_s, py2 + ny_s), (px2 - nx_s, py2 - ny_s), (px1 - nx_s, py1 - ny_s)]
            msp.add_lwpolyline(poly_s, close=True, dxfattribs={"layer": "S-STIFF", "color": 2})
    elif r.has_stiffeners:
        ts_mm = max(10.0, float(r.stiffener_thk_mm or 15.0))
        tss = max(10.0, ts_mm * sc)
        b1s = max(20.0, 0.5 * (Bs - dcs))
        d1s = max(20.0, 0.5 * (Ds - bfcs))
        if not y_sts_mm:
            y_sts_mm = [-(bfc / 2 - ts_mm / 2), (bfc / 2 - ts_mm / 2)]
        wt = max(10.0, min(20.0, tss * 1.15))
        for ym in y_sts_mm:
            yoff = ym * sc
            # چپ
            _rect(msp, x0, cy_plan + yoff - tss / 2, b1s, tss, layer="S-STIFF", color=2)
            _filled_tri(msp, (cx_plan - dcs / 2, cy_plan + yoff + tss / 2), (cx_plan - dcs / 2 - wt, cy_plan + yoff + tss / 2), (cx_plan - dcs / 2, cy_plan + yoff + tss / 2 + wt), color=1)
            _filled_tri(msp, (cx_plan - dcs / 2, cy_plan + yoff - tss / 2), (cx_plan - dcs / 2 - wt, cy_plan + yoff - tss / 2), (cx_plan - dcs / 2, cy_plan + yoff - tss / 2 - wt), color=1)
            # راست
            _rect(msp, cx_plan + dcs / 2, cy_plan + yoff - tss / 2, b1s, tss, layer="S-STIFF", color=2)
            _filled_tri(msp, (cx_plan + dcs / 2, cy_plan + yoff + tss / 2), (cx_plan + dcs / 2 + wt, cy_plan + yoff + tss / 2), (cx_plan + dcs / 2, cy_plan + yoff + tss / 2 + wt), color=1)
            _filled_tri(msp, (cx_plan + dcs / 2, cy_plan + yoff - tss / 2), (cx_plan + dcs / 2 + wt, cy_plan + yoff - tss / 2), (cx_plan + dcs / 2, cy_plan + yoff - tss / 2 - wt), color=1)
        if x_sts_mm and d1s >= 24.0:
            for xm in x_sts_mm:
                xoff = xm * sc
                # پایین
                _rect(msp, cx_plan + xoff - tss / 2, y0, tss, d1s, layer="S-STIFF", color=2)
                _filled_tri(msp, (cx_plan + xoff + tss / 2, cy_plan - bfcs / 2), (cx_plan + xoff + tss / 2, cy_plan - bfcs / 2 - wt), (cx_plan + xoff + tss / 2 + wt, cy_plan - bfcs / 2), color=1)
                _filled_tri(msp, (cx_plan + xoff - tss / 2, cy_plan - bfcs / 2), (cx_plan + xoff - tss / 2, cy_plan - bfcs / 2 - wt), (cx_plan + xoff - tss / 2 - wt, cy_plan - bfcs / 2), color=1)
                # بالا
                _rect(msp, cx_plan + xoff - tss / 2, cy_plan + bfcs / 2, tss, d1s, layer="S-STIFF", color=2)
                _filled_tri(msp, (cx_plan + xoff + tss / 2, cy_plan + bfcs / 2), (cx_plan + xoff + tss / 2, cy_plan + bfcs / 2 + wt), (cx_plan + xoff + tss / 2 + wt, cy_plan + bfcs / 2), color=1)
                _filled_tri(msp, (cx_plan + xoff - tss / 2, cy_plan + bfcs / 2), (cx_plan + xoff - tss / 2, cy_plan + bfcs / 2 + wt), (cx_plan + xoff - tss / 2 - wt, cy_plan + bfcs / 2), color=1)

    # ── ۵) میل‌مهارها با مهره شش‌گوش + سوراخ + محور قرمز ──
    coords = list(getattr(r, "anchor_coords_mm", None) or [])
    if not coords:
        from design.base_plate import compute_anchor_coords_mm
        coords = compute_anchor_coords_mm(B, D, edge, int(r.n_anchors_total or 4), getattr(r, "anchor_layout_pattern", "TWO_SIDED"))[0]
    rad_b = max(9.0, 0.5 * float(r.anchor_diam_draw_mm or 24.0) * sc)
    for xm, ym in coords:
        bx, by = cx_plan + float(xm) * sc, cy_plan + float(ym) * sc
        msp.add_circle((bx, by), radius=rad_b * 1.25, dxfattribs={"layer": "S-BOLT", "color": 8})
        msp.add_lwpolyline(_hex_poly(bx, by, rad_b * 1.65), close=True, dxfattribs={"layer": "S-BOLT", "color": 7})
        msp.add_circle((bx, by), radius=rad_b * 0.72, dxfattribs={"layer": "S-BOLT", "color": 1})
        msp.add_line((bx - rad_b * 2.1, by), (bx + rad_b * 2.1, by), dxfattribs={"layer": "S-WELD-DIM", "color": 1})
        msp.add_line((bx, by - rad_b * 2.1), (bx, by + rad_b * 2.1), dxfattribs={"layer": "S-WELD-DIM", "color": 1})

    # سوراخ هواگیری میانی (اگر CFT نیست و B یا D > 500)
    if (not r.is_cft) and float(r.air_vent_hole_mm or 0.0) >= 40.0:
        msp.add_circle((cx_plan, cy_plan), radius=max(16.0, 25.0 * sc), dxfattribs={"layer": "S-WELD-DIM", "color": 1})

    # ── ۶) زنجیره ابعاد کامل (بالا: X پیچ‌ها + کل B | چپ: Y پیچ‌ها + کل D) ──
    xs_u = sorted({round(float(xm), 1) for xm, _ in coords})
    ys_u = sorted({round(float(ym), 1) for _, ym in coords})
    # زنجیره افقی بالا
    chain_x_mm = [-0.5 * B] + xs_u + [0.5 * B]
    for i in range(len(chain_x_mm) - 1):
        dx_mm = chain_x_mm[i + 1] - chain_x_mm[i]
        if dx_mm >= 15.0:
            p1 = (cx_plan + chain_x_mm[i] * sc, y0 + Ds)
            p2 = (cx_plan + chain_x_mm[i + 1] * sc, y0 + Ds)
            add_linear_dim(msp, p1, p2, distance=78.0, angle=0.0, override_text=f"{dx_mm:.0f}")
    add_linear_dim(msp, (x0, y0 + Ds), (x0 + Bs, y0 + Ds), distance=155.0, angle=0.0, override_text=f"{B:.0f}")

    # زنجیره عمودی چپ
    chain_y_mm = [-0.5 * D] + ys_u + [0.5 * D]
    for i in range(len(chain_y_mm) - 1):
        dy_mm = chain_y_mm[i + 1] - chain_y_mm[i]
        if dy_mm >= 15.0:
            p1 = (x0, cy_plan + chain_y_mm[i] * sc)
            p2 = (x0, cy_plan + chain_y_mm[i + 1] * sc)
            add_linear_dim(msp, p1, p2, distance=-82.0, angle=90.0, override_text=f"{dy_mm:.0f}")
    add_linear_dim(msp, (x0, y0), (x0, y0 + Ds), distance=-165.0, angle=90.0, override_text=f"{D:.0f}")

    # حباب برش SECTION A-A
    _draw_section_cut_arrow(msp, x0 - 245.0, cy_plan, "A", point_up=True)
    _draw_section_cut_arrow(msp, x0 + Bs + 135.0, cy_plan, "A", point_up=True)

    # لیدرهای منظم سمت راست پلان (بدون روی‌هم‌افتادگی!)
    lx_knee = x0 + Bs + 255.0
    l_shelf = 520.0
    b_top_r = max(coords, key=lambda c: (c[0], c[1]))
    add_leader_callout(
        msp, (cx_plan + b_top_r[0] * sc, cy_plan + b_top_r[1] * sc),
        (lx_knee, y0 + Ds - 10.0), l_shelf,
        f"{r.n_anchors_total}T{r.anchor_diam_draw_mm:.0f}({r.anchor_grade}) / {r.n_anchors_total}D{r.hole_diam_mm:.0f} HOLES", text_h=20.0,
    )
    if r.has_stiffeners:
        add_leader_callout(
            msp, (x0 + Bs - 15.0, cy_plan + (y_sts_mm[-1] * sc if y_sts_mm else 0.0)),
            (lx_knee, y0 + Ds - 175.0), l_shelf,
            f"{r.stiffener_count_total}x STIFFENER PL{r.stiffener_thk_mm:.0f} (h={r.stiffener_height_mm:.0f}) aw={r.weld_stiff_to_col_mm:.0f}", text_h=20.0,
        )
    add_leader_callout(
        msp, (cx_plan + dcs / 2, cy_plan - bfcs * 0.25),
        (lx_knee, y0 + Ds * 0.36), l_shelf,
        f"COL: {grp.section_name} ({r.col_d_mm:.0f}x{r.col_bf_mm:.0f})", text_h=20.0,
    )
    add_leader_callout(
        msp, (x0 + Bs, y0 + Ds * 0.14),
        (lx_knee, y0 + Ds * 0.12), l_shelf,
        f"BASE PLATE PL {B:.0f}x{D:.0f}x{tp:.0f} (Fy={240 if tp <= 40 else 355})", text_h=20.0,
    )
    if r.is_cft:
        add_leader_callout(
            msp, (cx_plan + dcs * 0.18, cy_plan + bfcs * 0.18),
            (lx_knee, y0 + Ds - 335.0), l_shelf,
            "CFT DOWELS T20 + T12@200 STIRRUPS", text_h=19.0, dot_head=True,
        )

    add_detail_title(
        msp, f'BASE PLATE "{grp.type_id}" ({grp.member_count}x)',
        f"Sc. 1:10 | PL {B:.0f}x{D:.0f}x{tp:.0f} | D/C={r.max_dcr:.2f} ({'OK' if r.is_ok else 'NG'})",
        cx_plan, y0 - 155.0, 980.0, title_h=28.0,
    )

    # ── ۷) مقطع قائم SECTION A-A (پایین-چپ) ──
    cy_elev = y_min + 1240.0
    tps = max(24.0, tp * sc)
    grs = max(32.0, gr * sc)
    embs = min(460.0, max(280.0, float(r.anchor_embed_mm or 600.0) * sc * 0.62))
    hss = max(0.0, float(r.stiffener_height_mm or 0.0) * sc) if r.has_stiffeners else 0.0
    col_h = max(340.0, hss + 190.0)

    # فونداسیون بتنی + لایه بتن مگر کف
    fnd_w = Bs * 1.48
    fnd_y_bot = cy_elev - grs - embs - 115.0
    _rect(msp, cx_plan - fnd_w / 2, fnd_y_bot, fnd_w, embs + 115.0, layer="S-CONCRETE", color=8)
    _rect(msp, cx_plan - fnd_w / 2, fnd_y_bot - 42.0, fnd_w, 42.0, layer="S-HATCH", color=8)
    _draw_concrete_dots(msp, cx_plan - fnd_w / 2 + 8, fnd_y_bot - 38.0, fnd_w - 16, 34.0, step=22.0)

    # خط آکس عمودی
    msp.add_line((cx_plan, fnd_y_bot - 60.0), (cx_plan, cy_elev + tps + col_h + 75.0), dxfattribs={"layer": "S-GRID"})

    # ملات گروت پخ ۴۵ درجه
    msp.add_lwpolyline([
        (cx_plan - Bs / 2 - 28.0, cy_elev - grs), (cx_plan + Bs / 2 + 28.0, cy_elev - grs),
        (cx_plan + Bs / 2, cy_elev), (cx_plan - Bs / 2, cy_elev),
    ], close=True, dxfattribs={"layer": "S-WELD-DIM", "color": 4})
    _draw_concrete_dots(msp, cx_plan - Bs / 2, cy_elev - grs + 3, Bs, grs - 6, step=24.0)

    # ورق کف‌ستون با هاشور فولاد ANSI31 قرمز
    _rect(msp, cx_plan - Bs / 2, cy_elev, Bs, tps, layer="S-PLATE", color=4)
    add_rect_hatch(msp, cx_plan - Bs / 2 + 2, cy_elev + 2, Bs - 4, tps - 4, pattern="ANSI31", scale=4.0, layer="S-HATCH-STEEL", color=1)

    # جداره ستون + خط برش بالایی قرمز
    _rect(msp, cx_plan - dcs / 2, cy_elev + tps, tfcs, col_h, layer="S-STEEL-MAIN", color=3)
    _rect(msp, cx_plan + dcs / 2 - tfcs, cy_elev + tps, tfcs, col_h, layer="S-STEEL-MAIN", color=3)
    _draw_cut_break_line(msp, cx_plan - dcs / 2, cx_plan + dcs / 2, cy_elev + tps + col_h)

    # آرماتور انتظار CFT در مقطع قائم (100cm داخل ستون + 100cm داخل فونداسیون)
    if r.is_cft:
        n_d = 5
        dw_w = max(40.0, dcs - 2 * tfcs - 40.0)
        y_dt = cy_elev + tps + col_h * 0.85
        y_db = cy_elev - grs - embs * 0.82
        for idw in range(n_d):
            xd = cx_plan - dw_w / 2 + idw * dw_w / max(1, n_d - 1)
            msp.add_line((xd, y_db), (xd, y_dt), dxfattribs={"layer": "S-STIFF", "color": 2})
        # خاموت‌های افقی CFT
        for k_t in range(7):
            yt = y_db + 35.0 + k_t * (y_dt - y_db - 70.0) / 6.0
            msp.add_line((cx_plan - dw_w / 2 - 8, yt), (cx_plan + dw_w / 2 + 8, yt), dxfattribs={"layer": "S-STEEL-COL", "color": 5})

    # سخت‌کننده‌های ذوزنقه‌ای در نما + جوش
    if r.has_stiffeners and hss > 20.0:
        b1s = max(22.0, 0.5 * (Bs - dcs))
        tw_top = min(55.0, 0.38 * b1s)
        msp.add_lwpolyline([
            (cx_plan - Bs / 2, cy_elev + tps), (cx_plan - dcs / 2, cy_elev + tps),
            (cx_plan - dcs / 2, cy_elev + tps + hss), (cx_plan - dcs / 2 - tw_top, cy_elev + tps + hss),
            (cx_plan - Bs / 2, cy_elev + tps + 0.30 * hss),
        ], close=True, dxfattribs={"layer": "S-STIFF", "color": 2})
        msp.add_lwpolyline([
            (cx_plan + dcs / 2, cy_elev + tps), (cx_plan + Bs / 2, cy_elev + tps),
            (cx_plan + Bs / 2, cy_elev + tps + 0.30 * hss), (cx_plan + dcs / 2 + tw_top, cy_elev + tps + hss),
            (cx_plan + dcs / 2, cy_elev + tps + hss),
        ], close=True, dxfattribs={"layer": "S-STIFF", "color": 2})
        add_fillet_weld_symbol(msp, (cx_plan + dcs / 2, cy_elev + tps + hss * 0.55), dir_x=1.0, dir_y=1.0, aw_mm=r.weld_stiff_to_col_mm, scale=0.85)
        add_linear_dim(msp, (cx_plan + Bs / 2, cy_elev + tps), (cx_plan + Bs / 2, cy_elev + tps + hss), distance=75.0, angle=90.0, override_text=f"{r.stiffener_height_mm:.0f}")

    # کلید برشی زیر ورق
    if r.has_shear_key:
        sk_ls = min(embs * 0.80, max(110.0, float(r.shear_key_length_mm or 220.0) * sc))
        sk_ws = min(dcs * 0.52, 130.0)
        _rect(msp, cx_plan - sk_ws / 2, cy_elev - sk_ls, sk_ws, sk_ls, layer="S-STEEL-MAIN", color=3)
        add_leader_callout(msp, (cx_plan + sk_ws / 2, cy_elev - sk_ls * 0.55), (cx_plan + Bs * 0.72, cy_elev - sk_ls * 0.65), 440.0, f"SHEAR KEY {r.shear_key_profile} L={r.shear_key_length_mm:.0f}", text_h=19.0)

    # میل‌مهارها در نما (تمام محورهای X متمایز) با مهره دوبل + ورق انتهایی/قلاب
    rod_w = max(8.0, float(r.anchor_diam_draw_mm or 24.0) * sc * 0.65)
    for xm in xs_u:
        ax = cx_plan + xm * sc
        y_rt = cy_elev + tps + 95.0
        y_rb = cy_elev - grs - embs * 0.88
        _rect(msp, ax - rod_w / 2, y_rb, rod_w, y_rt - y_rb, layer="S-STIFF", color=2)
        # مهره و واشر بالا و زیر ورق
        _rect(msp, ax - rod_w * 1.4, cy_elev + tps, rod_w * 2.8, 18.0, layer="S-WELD-DIM", color=1)
        _rect(msp, ax - rod_w * 1.25, cy_elev - 16.0, rod_w * 2.5, 16.0, layer="S-WELD-DIM", color=1)
        if str(r.anchor_end_type or "").startswith("HEADED"):
            _rect(msp, ax - rod_w * 2.4, y_rb - 16.0, rod_w * 4.8, 16.0, layer="S-WELD-DIM", color=1)
        else:
            hk_dir = -1.0 if xm < 0 else 1.0
            msp.add_line((ax, y_rb), (ax + hk_dir * 45.0, y_rb), dxfattribs={"layer": "S-STIFF", "color": 2})

    # ابعاد عمودی مقطع قائم (عمق دفن + گروت + ضخامت ورق)
    add_linear_dim(msp, (cx_plan - fnd_w / 2, cy_elev - grs - embs * 0.88), (cx_plan - fnd_w / 2, cy_elev - grs), distance=-75.0, angle=90.0, override_text=f"L={r.anchor_embed_mm:.0f}")
    add_leader_callout(msp, (cx_plan + Bs / 2 + 12.0, cy_elev - grs * 0.5), (cx_plan + Bs * 0.72, cy_elev - 15.0), 420.0, f"GROUT t={gr:.0f}mm (C>={r.grout_fc_min_mpa:.0f})", text_h=19.0)
    add_section_circle_title(msp, "A-A", f"Ties: {r.confinement_ties_spec.split('(')[0].strip()}", "Sc. 1:10", cx_plan, fnd_y_bot - 145.0, 960.0, title_h=26.0)

    # ── ۸) ستون سمت راست نیم‌شیت: دیتیل قطعه سخت‌کننده + نمای ایزومتریک ۳بعدی ──
    cx_rt = slot_x0 + slot_w * 0.82
    if r.has_stiffeners:
        b1_mm = max(60.0, 0.5 * (B - dc))
        hs_mm = max(150.0, float(r.stiffener_height_mm or 250.0))
        tw_mm = round(min(50.0, 0.38 * b1_mm), 0)
        sc_st = min(1.0, 340.0 / max(b1_mm, hs_mm))
        bw_s, hs_s, tw_s = b1_mm * sc_st, hs_mm * sc_st, tw_mm * sc_st
        sx0, sy0 = cx_rt - bw_s / 2, y_max - 1150.0
        msp.add_lwpolyline([
            (sx0, sy0), (sx0 + bw_s, sy0), (sx0 + bw_s, sy0 + 0.30 * hs_s),
            (sx0 + tw_s, sy0 + hs_s), (sx0, sy0 + hs_s),
        ], close=True, dxfattribs={"layer": "S-STIFF", "color": 2})
        add_linear_dim(msp, (sx0, sy0), (sx0 + bw_s, sy0), distance=-65.0, angle=0.0, override_text=f"{b1_mm:.0f}")
        add_linear_dim(msp, (sx0, sy0), (sx0, sy0 + hs_s), distance=-65.0, angle=90.0, override_text=f"{hs_mm:.0f}")
        add_linear_dim(msp, (sx0, sy0 + hs_s), (sx0 + tw_s, sy0 + hs_s), distance=55.0, angle=0.0, override_text=f"{tw_mm:.0f}")
        add_text(msp, f"THK = {r.stiffener_thk_mm:.0f} mm", sx0 + bw_s * 0.45, sy0 + hs_s * 0.42, 20.0, layer="S-TEXT-NOTE", center=True)
        add_detail_title(msp, f"STIFFENER ({grp.type_id})", f"{r.stiffener_count_total}x PL{r.stiffener_thk_mm:.0f}", cx_rt, sy0 - 155.0, 480.0, title_h=22.0)

    # نمای ایزومتریک ۳بعدی (پایین-راست)
    _draw_iso_base_plate(msp, cx_rt, y_min + 1060.0, r, grp.type_id)


def _draw_base_plate_key_plan_sheet(sheet_mgr: A1SheetManager, bp_summary: Any, snap: Optional[Any] = None, sheet_code: str = "S-10-PLAN") -> int:
    """شیت پلان جانمایی کل کف‌ستون‌ها (سبک image_26c143.png: آکس‌بندی + زنجیره ابعاد + باکس C-xx/BP-xx + تراز T.O.F.)."""
    recs: List[Dict[str, Any]] = []
    for grp in (getattr(bp_summary, "types", None) or []):
        for m in (grp.member_records or []):
            recs.append({"type_id": grp.type_id, "B_mm": grp.design_result.B_mm, "D_mm": grp.design_result.D_mm, **m})
    if not recs:
        return 0

    box = sheet_mgr.add_sheet(
        sheet_title="FOUNDATION & BASE PLATES KEY PLAN (COLUMN LOCATIONS, TYPES & T.O.F. ELEVATIONS)",
        sheet_code=sheet_code,
        scale_label="1:100 / FIT",
    )
    msp = sheet_mgr.msp
    xs = [float(m["x_m"]) for m in recs]
    ys = [float(m["y_m"]) for m in recs]
    xmin, xmax = min(xs), max(xs)
    ymin, ymax = min(ys), max(ys)
    span_x = max(5.0, xmax - xmin)
    span_y = max(5.0, ymax - ymin)

    avail_w = (box["x_max"] - box["x_min"]) - 1250.0
    avail_h = (box["y_max"] - box["y_min"]) - 1150.0
    sc = min(avail_w / span_x, avail_h / span_y)
    ox = box["x_min"] + 680.0 + 0.5 * (avail_w - span_x * sc) - xmin * sc
    oy = box["y_min"] + 580.0 + 0.5 * (avail_h - span_y * sc) - ymin * sc

    # استخراج خطوط آکس (از snap یا از خوشه‌بندی مختصات ستون‌ها با تلرانس 0.35m)
    def _cluster(vals: List[float], tol: float = 0.35) -> List[float]:
        out: List[float] = []
        for v in sorted(vals):
            if not out or abs(v - out[-1]) > tol:
                out.append(v)
            else:
                out[-1] = 0.5 * (out[-1] + v)
        return out

    gx = _cluster(xs)
    gy = _cluster(ys)
    px0, px1 = ox + xmin * sc, ox + xmax * sc
    py0, py1 = oy + ymin * sc, oy + ymax * sc

    # ۱) خطوط آکس عمودی (حروف A, B, C...) + حباب فیروزه‌ای + زنجیره ابعاد
    for idx, x_m in enumerate(gx):
        gx_p = ox + x_m * sc
        msp.add_line((gx_p, py0 - 240.0), (gx_p, py1 + 260.0), dxfattribs={"layer": "S-GRID"})
        lbl = chr(ord("A") + (idx % 26)) + (str(idx // 26) if idx >= 26 else "")
        msp.add_circle((gx_p, py1 + 335.0), radius=70.0, dxfattribs={"layer": "S-PLATE", "color": 4})
        add_text(msp, lbl, gx_p, py1 + 335.0, 34.0, layer="S-TEXT-TITLE", center=True, color=4)
        if idx > 0:
            dx_cm = (x_m - gx[idx - 1]) * 100.0
            add_linear_dim(msp, (ox + gx[idx - 1] * sc, py1 + 210.0), (gx_p, py1 + 210.0), distance=45.0, angle=0.0, dimstyle="DIM_1_20", override_text=f"{dx_cm:.0f}")

    # ۲) خطوط آکس افقی (اعداد 1, 2, 3...) + حباب + زنجیره ابعاد
    for idx, y_m in enumerate(gy):
        gy_p = oy + y_m * sc
        msp.add_line((px0 - 260.0, gy_p), (px1 + 220.0, gy_p), dxfattribs={"layer": "S-GRID"})
        lbl = str(idx + 1)
        msp.add_circle((px0 - 340.0, gy_p), radius=70.0, dxfattribs={"layer": "S-PLATE", "color": 4})
        add_text(msp, lbl, px0 - 340.0, gy_p, 34.0, layer="S-TEXT-TITLE", center=True, color=4)
        if idx > 0:
            dy_cm = (y_m - gy[idx - 1]) * 100.0
            add_linear_dim(msp, (px0 - 205.0, oy + gy[idx - 1] * sc), (px0 - 205.0, gy_p), distance=-45.0, angle=90.0, dimstyle="DIM_1_20", override_text=f"{dy_cm:.0f}")

    # کادر تقریبی فونداسیون گسترده (سبز + خط‌چین زرد)
    _rect(msp, px0 - 160.0, py0 - 160.0, (px1 - px0) + 320.0, (py1 - py0) + 320.0, layer="S-STEEL-MAIN", color=3)

    # ۳) ترسیم تک‌تک ستون‌های پایه + کادرهای دوطبقه C-xx / BP-xx (دقیقاً سبک image_26c143.png)
    z_levels: Dict[float, Tuple[float, float]] = {}
    for m in recs:
        px = ox + float(m["x_m"]) * sc
        py = oy + float(m["y_m"]) * sc
        bw = max(55.0, min(140.0, (float(m.get("B_mm", 800.0)) / 1000.0) * sc))
        bh = max(55.0, min(140.0, (float(m.get("D_mm", 800.0)) / 1000.0) * sc))
        _rect(msp, px - bw / 2, py - bh / 2, bw, bh, layer="S-STIFF", color=2)
        _rect(msp, px - bw * 0.30, py - bh * 0.30, bw * 0.60, bh * 0.60, layer="S-WELD-DIM", color=1)
        # برچسب دوکادره سمت چپ-پایین ستون
        tx, ty = px - bw / 2 - 145.0, py - 10.0
        _rect(msp, tx - 62.0, ty - 20.0, 124.0, 40.0, layer="S-STEEL-MAIN", color=3)
        add_text(msp, str(m.get("label", "")), tx, ty, 22.0, layer="S-TEXT-NOTE", center=True, color=2)
        _rect(msp, tx - 62.0, ty - 64.0, 124.0, 40.0, layer="S-STEEL-MAIN", color=3)
        add_text(msp, str(m.get("type_id", "")), tx, ty - 44.0, 22.0, layer="S-TEXT-TITLE", center=True, color=3)
        z_r = round(float(m.get("z_bot_m", 0.0)), 2)
        if z_r not in z_levels:
            z_levels[z_r] = (px + 180.0, py - 120.0)

    # ۴) نشانگرهای تراز روی پی (T.O.F.)
    for z_val, (lx, ly) in list(z_levels.items())[:6]:
        add_plan_level_marker(msp, lx, ly, float(z_val), tag="T.O.F.", radius=48.0)

    add_detail_title(
        msp, f"BASE PLATES KEY PLAN ({len(recs)} FOUNDATION COLUMNS — {len(bp_summary.types)} TYPES)",
        "DIMENSIONS ON GRIDS IN CM | ALL BASE PLATES REFER TO SHEETS S-10A..S-10H",
        0.5 * (box["x_min"] + box["x_max"]), box["y_min"] + 120.0, 2600.0, title_h=34.0,
    )
    return 1


def build_base_plate_dxf_sheets(
    sheet_mgr: A1SheetManager,
    bp_summary: Any,
    sheet_code_prefix: str = "S-10",
    snap: Optional[Any] = None,
) -> int:
    """تولید کامل شیت‌های کف‌ستون: ۱ شیت پلان جانمایی + دیتیل تمام تیپ‌ها (۲ تیپ در هر شیت A1 بدون حذف) + شیت جدول و نکات."""
    if bp_summary is None or not getattr(bp_summary, "types", None):
        return 0
    types = list(bp_summary.types)
    n_sheets = 0

    # ۱) شیت پلان موقعیت کف‌ستون‌ها
    n_sheets += _draw_base_plate_key_plan_sheet(sheet_mgr, bp_summary, snap=snap, sheet_code=f"{sheet_code_prefix}-PLAN")

    # ۲) دیتیل تمام تیپ‌ها (۲ تیپ بزرگ و پرجزئیات در هر شیت — هیچ تیپی حذف نمی‌شود!)
    per_sheet = 2
    for s_idx in range(0, len(types), per_sheet):
        chunk = types[s_idx : s_idx + per_sheet]
        page_no = (s_idx // per_sheet) + 1
        sfx = chr(ord("A") + page_no - 1) if page_no <= 26 else str(page_no)
        box = sheet_mgr.add_sheet(
            sheet_title=f"COLUMN BASE PLATE DETAILS — {chunk[0].type_id} TO {chunk[-1].type_id} (MABHAS 10 / AISC DG1)",
            sheet_code=f"{sheet_code_prefix}{sfx}",
            scale_label="1:10 / ISO",
        )
        msp = sheet_mgr.msp
        n_sheets += 1
        w_tot = box["x_max"] - box["x_min"]
        slot_w = w_tot / max(1, len(chunk))
        for ci, grp in enumerate(chunk):
            sx0 = box["x_min"] + slot_w * ci
            sx1 = sx0 + slot_w
            _draw_one_base_plate_pro(msp, grp, sx0, sx1, box["y_min"], box["y_max"])
            if ci > 0:
                msp.add_line((sx0, box["y_min"] + 80.0), (sx0, box["y_max"] - 80.0), dxfattribs={"layer": "S-WELD-DIM"})

    # ۳) شیت جدول جامع تمام تیپ‌ها + نکات اجرایی
    box2 = sheet_mgr.add_sheet(
        sheet_title="COLUMN BASE PLATES SCHEDULE & CONSTRUCTION NOTES (MABHAS 9 & 10)",
        sheet_code=f"{sheet_code_prefix}-SCH",
        scale_label="N.T.S",
    )
    msp2 = sheet_mgr.msp
    n_sheets += 1

    rows = []
    for grp in types[:34]:
        r = grp.design_result
        st_s = f"{r.stiffener_count_total}xPL{r.stiffener_thk_mm:.0f}(h={r.stiffener_height_mm:.0f})" if r.has_stiffeners else "NONE"
        sk_s = f"{r.shear_key_profile} L={r.shear_key_length_mm:.0f}" if r.has_shear_key else "-"
        rows.append([
            grp.type_id, grp.section_name, grp.member_count,
            f"PL {r.B_mm:.0f}x{r.D_mm:.0f}x{r.tp_mm:.0f}",
            f"{r.n_anchors_total}D{r.anchor_diam_draw_mm:.0f} {r.anchor_grade} (L={r.anchor_embed_mm:.0f})",
            st_s, sk_s, f"{r.grout_mm:.0f}mm", f"{r.max_dcr:.2f} {'OK' if r.is_ok else 'CHK'}",
        ])
    draw_cad_table(
        msp2, x0=box2["x_min"] + 120.0, y_top=box2["y_max"] - 100.0,
        title=f"TYPIFIED COLUMN BASE PLATES SCHEDULE ({bp_summary.total_base_columns} COLUMNS | {len(types)} TYPES | STEEL {bp_summary.total_steel_weight_kg:,.0f} KG)",
        headers=["TYPE", "COLUMN SEC", "QTY", "BASE PLATE", "ANCHOR RODS", "STIFFENERS", "SHEAR KEY", "GROUT", "STATUS"],
        rows=rows,
        col_widths=[420, 1180, 320, 960, 1280, 1020, 920, 480, 620],
        row_h=82.0, hdr_h=110.0, title_h=98.0, text_h=23.0,
    )
    notes_y = box2["y_min"] + 780.0
    notes = [
        "GENERAL BASE PLATE NOTES (MABHAS 10-1401 SEC. 10-3-2-14 & MABHAS 9):",
        "1. NON-SHRINK GROUT THICKNESS SHALL BE 40mm TO 80mm WITH COMPRESSIVE STRENGTH f'cg >= 2.0 * f'c.",
        "2. PROVIDE MIN. D=50mm CENTER AIR-VENT / GROUTING HOLE FOR ALL BASE PLATES WITH B OR D > 500mm.",
        "3. STANDARD ANCHOR BOLT HOLE DIAMETER IN BASE PLATE = db + 6mm; IF OVERSIZED, WELD THICK PLATE WASHERS ALL AROUND.",
        "4. CONFINE ANCHOR RODS IN FOUNDATION OVER TOP >=300mm WITH CLOSED TIES MIN. D8 @ MIN(8*db, 24*dt, 300mm) (MABHAS 9).",
        "5. ALL FIXED COLUMN-TO-BASE-PLATE WELDS ARE SEISMIC DEMAND-CRITICAL (E7018, CHARPY 54J @ 20C — SEC. 10-3-2-1-6-B).",
    ]
    for i, nt in enumerate(notes):
        add_text(msp2, nt, box2["x_min"] + 150.0, notes_y - i * 76.0, height=26.0 if i == 0 else 22.0, layer="S-TEXT-NOTE")
    return n_sheets


def export_base_plates_dxf(
    bp_summary: Any,
    filepath: str | Path,
    project_name: str = "SteelPro",
    snap: Optional[Any] = None,
) -> Path:
    log = get_logger("BasePlateDXF")
    out_p = Path(filepath)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    with debug_step(f"تولید نقشه‌های اتوکد کف‌ستون (S-10): {out_p.name}", "BasePlateDXF"):
        doc = create_standard_dxf_doc(units_mm=True)
        mgr = A1SheetManager(doc, scale=10.0, project_name=project_name)
        n = build_base_plate_dxf_sheets(mgr, bp_summary, sheet_code_prefix="S-10", snap=snap)
        doc.saveas(out_p)
        log.info(f"✔ نقشه‌های اتوکد کف‌ستون ({n} شیت) ذخیره شد: {out_p}")
    return out_p
