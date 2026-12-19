# -*- coding: utf-8 -*-
"""
upgrade_simple_dxf_v2.py
ارتقای حرفه‌ای شیت‌های اتوکد اتصالات مفصلی (S-05S v2 — ایزومتریک ۲.۵بعدی + دیتیل کامل + Schedule تخصصی + راهنمای S-04):
  ۱. reports/dxf/iso_engine.py    : افزودن draw_iso_simple_connection برای تمام ۶ خانواده اتصال ساده (2.5D 30-deg)
  ۲. reports/dxf/sheet_framing.py : افزودن راهنمای علائم اتصالات صلب و مفصلی (Legend) روی شیت‌های پلان تیرریزی S-04
  ۳. ui_web/assets/simple_3d.js   : همسان‌سازی دقیق نسبت شکست ذوزنقه‌ای سخت‌کننده (hs1=0.40·hs, bs1=0.40·bs) با نقشه اتوکد
"""

from __future__ import annotations

import py_compile
from pathlib import Path
from typing import List, Tuple

ISO_SIMPLE_CODE = '\n\n# ==============================================================================\n# ایزومتریک ۲.۵بعدی (۳۰ درجه اتوکد) برای تمام ۶ خانواده اتصال ساده (مفصلی) جوشی\n# ==============================================================================\ndef _draw_iso_polygon_extruded_y(\n    space,\n    ox: float, oy: float,\n    xz_pts: List[Tuple[float, float]],\n    y0: float, y1: float,\n    layer: str = "S-PLATE",\n) -> None:\n    """اکسترود یک چندضلعی (x, z) در امتداد محور Y از y0 تا y1 در نمای ایزومتریک (برای سخت\u200cکننده ذوزنقه\u200cای)."""\n    front = [iso_pt(x, y0, z, ox, oy) for (x, z) in xz_pts]\n    back = [iso_pt(x, y1, z, ox, oy) for (x, z) in xz_pts]\n    space.add_lwpolyline(front, close=True, dxfattribs={"layer": layer})\n    space.add_lwpolyline(back, close=True, dxfattribs={"layer": layer})\n    for pf, pb in zip(front, back):\n        space.add_line(pf, pb, dxfattribs={"layer": layer})\n\n\ndef _draw_iso_rotated_box(\n    space,\n    ox: float, oy: float,\n    x_piv: float, y_piv: float,\n    th_rad: float,\n    lx0: float, lx1: float,\n    ly0: float, ly1: float,\n    z0: float, z1: float,\n    layer: str = "S-STEEL-MAIN",\n) -> None:\n    """مکعب\u200cمستطیل چرخیده به زاویه th_rad در صفحه XY (برای تیر و سپری مورب ایزومتریک)."""\n    ct, st = math.cos(th_rad), math.sin(th_rad)\n\n    def rp(lx: float, ly: float, z: float) -> Tuple[float, float]:\n        gx = x_piv + lx * ct - ly * st\n        gy = y_piv + lx * st + ly * ct\n        return iso_pt(gx, gy, z, ox, oy)\n\n    v000, v100, v110, v010 = rp(lx0, ly0, z0), rp(lx1, ly0, z0), rp(lx1, ly1, z0), rp(lx0, ly1, z0)\n    v001, v101, v111, v011 = rp(lx0, ly0, z1), rp(lx1, ly0, z1), rp(lx1, ly1, z1), rp(lx0, ly1, z1)\n    space.add_lwpolyline([v001, v101, v111, v011], close=True, dxfattribs={"layer": layer})\n    space.add_lwpolyline([v000, v100, v101, v001], close=True, dxfattribs={"layer": layer})\n    space.add_lwpolyline([v000, v010, v011, v001], close=True, dxfattribs={"layer": layer})\n    space.add_line(v100, v110, dxfattribs={"layer": layer})\n    space.add_line(v110, v111, dxfattribs={"layer": layer})\n\n\ndef draw_iso_simple_connection(\n    space,\n    ox: float, oy: float,\n    conn_type: str,\n    support_kind: str = "BEAM_WEB",\n    is_coped: bool = True,\n    skew_deg: float = 30.0,\n    n_stiffeners: int = 2,\n) -> None:\n    """ترسیم نمای ایزومتریک ۲.۵بعدی (۳۰ درجه استاندارد اتوکد) برای هر ۶ خانواده اتصال ساده جوشی."""\n    bm_d = 420.0\n    bm_bf = 210.0\n    bm_tf = 20.0\n    bm_tw = 14.0\n    yb = bm_bf / 2.0\n    tw2 = bm_tw / 2.0\n    zt, zb = bm_d / 2.0, -bm_d / 2.0\n    gap = 26.0\n    L_bm = 960.0\n\n    # ۱) تکیه\u200cگاه در x <= 0\n    if support_kind == "BEAM_WEB":\n        p_d, p_bf, p_tf, p_tw = 560.0, 240.0, 26.0, 16.0\n        p_y0, p_y1 = -520.0, 520.0\n        pz_top = zt\n        pz_bot = zt - p_d\n        px_c = -p_tw / 2.0\n        draw_iso_box(space, ox, oy, px_c - p_bf / 2.0, px_c + p_bf / 2.0, p_y0, p_y1, pz_top - p_tf, pz_top, layer="S-STEEL-COL")\n        draw_iso_box(space, ox, oy, px_c - p_bf / 2.0, px_c + p_bf / 2.0, p_y0, p_y1, pz_bot, pz_bot + p_tf, layer="S-STEEL-COL")\n        draw_iso_box(space, ox, oy, -p_tw, 0.0, p_y0, p_y1, pz_bot + p_tf, pz_top - p_tf, layer="S-STEEL-COL")\n        tx, ty = iso_pt(px_c - 60.0, p_y1 - 90.0, pz_top + 65.0, ox, oy)\n        add_text(space, "PRIMARY BEAM", tx, ty, 28.0, layer="S-TEXT-SUB", style="STYLE_TITLE", rotation=-30.0, center=True)\n    else:\n        col_fam = "I" if support_kind in ("COL_FLANGE", "COL_WEB") else "BOX"\n        draw_iso_column(space, ox, oy, col_d=320.0, col_bf=320.0, col_t=26.0, col_h=1100.0, family=col_fam)\n\n    # ۲) سپری مورب ایزومتریک\n    if conn_type == "SIMPLE_SKEW_TEE":\n        th = math.radians(max(18.0, min(40.0, abs(skew_deg or 30.0))))\n        tf_t, bf_t, ts_t, L_t = 18.0, 185.0, 16.0, 250.0\n        zc = -24.0\n        draw_iso_box(space, ox, oy, 0.0, tf_t, -bf_t / 2.0, bf_t / 2.0, zc - L_t / 2.0, zc + L_t / 2.0, layer="S-PLATE")\n        for sy in (-bf_t / 2.0, bf_t / 2.0):\n            space.add_line(iso_pt(2.0, sy, zc - L_t / 2.0, ox, oy), iso_pt(2.0, sy, zc + L_t / 2.0, ox, oy), dxfattribs={"layer": "S-WELD-DIM"})\n            ret_dir = -1.0 if sy > 0 else 1.0\n            space.add_line(iso_pt(2.0, sy, zc + L_t / 2.0, ox, oy), iso_pt(2.0, sy + ret_dir * 38.0, zc + L_t / 2.0, ox, oy), dxfattribs={"layer": "S-WELD-DIM"})\n\n        stem_l, x_b0, cope_l, cope_d = 250.0, 88.0, 240.0, 68.0\n        _draw_iso_rotated_box(space, ox, oy, tf_t, 0.0, th, 0.0, stem_l, -tw2 - ts_t, -tw2, zc - L_t / 2.0, zc + L_t / 2.0, layer="S-PLATE")\n        _draw_iso_rotated_box(space, ox, oy, tf_t, 0.0, th, x_b0, x_b0 + L_bm, -yb, yb, zb, zb + bm_tf, layer="S-STEEL-MAIN")\n        _draw_iso_rotated_box(space, ox, oy, tf_t, 0.0, th, x_b0 + cope_l, x_b0 + L_bm, -yb, yb, zt - bm_tf, zt, layer="S-STEEL-MAIN")\n        _draw_iso_rotated_box(space, ox, oy, tf_t, 0.0, th, x_b0, x_b0 + cope_l, -tw2, tw2, zb + bm_tf, zt - cope_d, layer="S-STEEL-MAIN")\n        _draw_iso_rotated_box(space, ox, oy, tf_t, 0.0, th, x_b0 + cope_l, x_b0 + L_bm, -tw2, tw2, zb + bm_tf, zt - bm_tf, layer="S-STEEL-MAIN")\n        ct, st = math.cos(th), math.sin(th)\n        r3 = lambda lx, ly, z: iso_pt(tf_t + lx * ct - ly * st, lx * st + ly * ct, z, ox, oy)\n        space.add_lwpolyline(\n            [r3(x_b0, -tw2 - ts_t, zc + L_t / 2.0), r3(stem_l, -tw2 - ts_t, zc + L_t / 2.0), r3(stem_l, -tw2 - ts_t, zc - L_t / 2.0), r3(x_b0, -tw2 - ts_t, zc - L_t / 2.0)],\n            dxfattribs={"layer": "S-WELD-DIM"},\n        )\n        add_leader_callout(space, r3(stem_l * 0.55, -tw2 - ts_t, zc - L_t * 0.3), iso_pt(300.0, -390.0, zb - 120.0, ox, oy), 260.0, "SKEW TEE PL (A + B + S-F)", text_h=24.0)\n        bx, by = r3(x_b0 + L_bm * 0.72, 0.0, zt + 55.0)\n        add_text(space, "SKEWED BEAM", bx, by, 30.0, layer="S-TEXT-NOTE", style="STYLE_TITLE", rotation=12.0, center=True)\n        return\n\n    # ۳) تیر افقی عمود (با برش بال در صورت Coped)\n    cope_l = 220.0 if is_coped else 0.0\n    cope_d = 68.0 if is_coped else 0.0\n    draw_iso_box(space, ox, oy, gap, gap + L_bm, -yb, yb, zb, zb + bm_tf, layer="S-STEEL-MAIN")\n    if is_coped:\n        draw_iso_box(space, ox, oy, gap + cope_l, gap + L_bm, -yb, yb, zt - bm_tf, zt, layer="S-STEEL-MAIN")\n        draw_iso_box(space, ox, oy, gap, gap + cope_l, -tw2, tw2, zb + bm_tf, zt - cope_d, layer="S-STEEL-MAIN")\n        draw_iso_box(space, ox, oy, gap + cope_l, gap + L_bm, -tw2, tw2, zb + bm_tf, zt - bm_tf, layer="S-STEEL-MAIN")\n    else:\n        draw_iso_box(space, ox, oy, gap, gap + L_bm, -yb, yb, zt - bm_tf, zt, layer="S-STEEL-MAIN")\n        draw_iso_box(space, ox, oy, gap, gap + L_bm, -tw2, tw2, zb + bm_tf, zt - bm_tf, layer="S-STEEL-MAIN")\n\n    # ۴) قطعات اتصال مفصلی\n    if conn_type in ("SIMPLE_2L", "SIMPLE_1L"):\n        leg, ta, L_a = 145.0, 16.0, 260.0\n        zc = -24.0 if is_coped else 0.0\n        draw_iso_box(space, ox, oy, 0.0, leg, -tw2 - ta, -tw2, zc - L_a / 2.0, zc + L_a / 2.0, layer="S-PLATE")\n        draw_iso_box(space, ox, oy, 0.0, ta, -tw2 - leg, -tw2 - ta, zc - L_a / 2.0, zc + L_a / 2.0, layer="S-PLATE")\n        space.add_lwpolyline(\n            [iso_pt(gap, -tw2 - ta, zc + L_a / 2.0, ox, oy), iso_pt(leg, -tw2 - ta, zc + L_a / 2.0, ox, oy), iso_pt(leg, -tw2 - ta, zc - L_a / 2.0, ox, oy), iso_pt(gap, -tw2 - ta, zc - L_a / 2.0, ox, oy)],\n            dxfattribs={"layer": "S-WELD-DIM"},\n        )\n        space.add_lwpolyline(\n            [iso_pt(2.0, -tw2 - leg + 38.0, zc + L_a / 2.0, ox, oy), iso_pt(2.0, -tw2 - leg, zc + L_a / 2.0, ox, oy), iso_pt(2.0, -tw2 - leg, zc - L_a / 2.0, ox, oy)],\n            dxfattribs={"layer": "S-WELD-DIM"},\n        )\n        if conn_type == "SIMPLE_1L":\n            space.add_line(iso_pt(2.0, -tw2 - leg, zc - L_a / 2.0, ox, oy), iso_pt(2.0, -tw2, zc - L_a / 2.0, ox, oy), dxfattribs={"layer": "S-WELD-DIM"})\n        else:\n            draw_iso_box(space, ox, oy, 0.0, leg, tw2, tw2 + ta, zc - L_a / 2.0, zc + L_a / 2.0, layer="S-PLATE")\n            draw_iso_box(space, ox, oy, 0.0, ta, tw2 + ta, tw2 + leg, zc - L_a / 2.0, zc + L_a / 2.0, layer="S-PLATE")\n        lbl_a = "DOUBLE WEB ANGLES (2L)" if conn_type == "SIMPLE_2L" else "SINGLE WEB ANGLE (1L)"\n        add_leader_callout(space, iso_pt(leg * 0.7, -tw2 - ta, zc - L_a * 0.3, ox, oy), iso_pt(leg + 180.0, -yb - 200.0, zb - 130.0, ox, oy), 260.0, lbl_a, text_h=24.0)\n\n    elif conn_type == "SIMPLE_TEE":\n        bf_t, tf_t, ts_t, stem_l, L_t = 200.0, 18.0, 15.0, 180.0, 260.0\n        zc = -24.0 if is_coped else 0.0\n        yc = -tw2 - ts_t / 2.0\n        draw_iso_box(space, ox, oy, 0.0, tf_t, yc - bf_t / 2.0, yc + bf_t / 2.0, zc - L_t / 2.0, zc + L_t / 2.0, layer="S-PLATE")\n        draw_iso_box(space, ox, oy, tf_t, stem_l, -tw2 - ts_t, -tw2, zc - L_t / 2.0, zc + L_t / 2.0, layer="S-PLATE")\n        space.add_lwpolyline(\n            [iso_pt(gap, -tw2 - ts_t, zc + L_t / 2.0, ox, oy), iso_pt(stem_l, -tw2 - ts_t, zc + L_t / 2.0, ox, oy), iso_pt(stem_l, -tw2 - ts_t, zc - L_t / 2.0, ox, oy), iso_pt(gap, -tw2 - ts_t, zc - L_t / 2.0, ox, oy)],\n            dxfattribs={"layer": "S-WELD-DIM"},\n        )\n        add_leader_callout(space, iso_pt(stem_l * 0.65, -tw2 - ts_t, zc - L_t * 0.3, ox, oy), iso_pt(stem_l + 180.0, -yb - 200.0, zb - 130.0, ox, oy), 260.0, "WEB TEE (1/2 IPE OR PL)", text_h=24.0)\n\n    else:\n        cl_leg, cl_t, cl_w = 95.0, 14.0, 110.0\n        draw_iso_box(space, ox, oy, 0.0, cl_t, -cl_w / 2.0, cl_w / 2.0, zt, zt + cl_leg, layer="S-STEEL-SEC")\n        draw_iso_box(space, ox, oy, 0.0, cl_leg, -cl_w / 2.0, cl_w / 2.0, zt, zt + cl_t, layer="S-STEEL-SEC")\n        space.add_line(iso_pt(cl_leg, -cl_w / 2.0, zt + cl_t, ox, oy), iso_pt(cl_leg, cl_w / 2.0, zt + cl_t, ox, oy), dxfattribs={"layer": "S-WELD-DIM"})\n        add_leader_callout(space, iso_pt(cl_leg * 0.8, -cl_w / 2.0, zt + cl_t, ox, oy), iso_pt(210.0, -yb - 120.0, zt + 260.0, ox, oy), 260.0, "TOP CLIP (WELD TOE ONLY)", text_h=24.0)\n\n        if conn_type == "SIMPLE_SEAT":\n            s_leg, s_t, s_w = 180.0, 18.0, 260.0\n            draw_iso_box(space, ox, oy, 0.0, s_leg, -s_w / 2.0, s_w / 2.0, zb - s_t, zb, layer="S-PLATE")\n            draw_iso_box(space, ox, oy, 0.0, s_t, -s_w / 2.0, s_w / 2.0, zb - s_leg, zb - s_t, layer="S-PLATE")\n            space.add_lwpolyline(\n                [iso_pt(2.0, -s_w / 2.0 + 44.0, zb, ox, oy), iso_pt(2.0, -s_w / 2.0, zb, ox, oy), iso_pt(2.0, -s_w / 2.0, zb - s_leg, ox, oy)],\n                dxfattribs={"layer": "S-WELD-DIM"},\n            )\n            add_leader_callout(space, iso_pt(s_leg * 0.6, -s_w / 2.0, zb - s_t * 0.5, ox, oy), iso_pt(s_leg + 180.0, -yb - 170.0, zb - 150.0, ox, oy), 260.0, "UNSTIFFENED SEAT ANGLE", text_h=24.0)\n        else:\n            bs_v, tp_v, w_s, hs_v, ts_v = 240.0, 22.0, 290.0, 320.0, 20.0\n            draw_iso_box(space, ox, oy, 0.0, bs_v, -w_s / 2.0, w_s / 2.0, zb - tp_v, zb, layer="S-PLATE")\n            hs1 = 0.40 * hs_v\n            bs1 = 0.40 * bs_v\n            trap_xz = [(0.0, zb - tp_v), (bs_v - 10.0, zb - tp_v), (bs_v - 10.0, zb - tp_v - hs1), (bs1, zb - tp_v - hs_v), (0.0, zb - tp_v - hs_v)]\n            ys_list = [-72.0, 72.0] if n_stiffeners >= 2 else [0.0]\n            for yc_s in ys_list:\n                _draw_iso_polygon_extruded_y(space, ox, oy, trap_xz, yc_s - ts_v / 2.0, yc_s + ts_v / 2.0, layer="S-PLATE")\n                space.add_line(iso_pt(2.0, yc_s - ts_v / 2.0, zb - tp_v, ox, oy), iso_pt(2.0, yc_s - ts_v / 2.0, zb - tp_v - hs_v, ox, oy), dxfattribs={"layer": "S-WELD-DIM"})\n            draw_iso_box(space, ox, oy, gap + 65.0, gap + 82.0, -yb + 10.0, -tw2, zb + bm_tf, zt - bm_tf, layer="S-STEEL-SEC")\n            add_leader_callout(space, iso_pt(bs_v * 0.65, -72.0, zb - tp_v - hs1 * 0.6, ox, oy), iso_pt(bs_v + 180.0, -yb - 170.0, zb - 180.0, ox, oy), 280.0, "STIFFENED SEAT + TRAPEZOID STIFF.", text_h=24.0)\n\n    bx, by = iso_pt(gap + L_bm * 0.78, 0.0, zt + 55.0, ox, oy)\n    add_text(space, "BEAM", bx, by, 34.0, layer="S-TEXT-NOTE", style="STYLE_TITLE", rotation=30.0, center=True)\n'
FRAMING_LEGEND_BLOCK = '        # ۴) راهنمای علائم اتصالات صلب و مفصلی (Legend) بالای گوشه چپ کادر پایین\n        lx0 = box["x_min"] + 0.8 * scale_ratio\n        ly0 = box["full_y_min"] + 3.6 * scale_ratio\n        add_text(msp, "LEGEND: [RBS/BFP/WFP/TREE]=RIGID CONN. | [S2L/S1L/STEE/SSKW/SSEAT/SSTF]=SIMPLE PINNED (O=PIN)", lx0, ly0, 0.22 * scale_ratio, layer="S-TEXT-NOTE", align=TextEntityAlignment.MIDDLE_LEFT)\n'


def _read_lf(p: Path) -> str:
    return p.read_bytes().decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")


def _write_lf(p: Path, text: str) -> None:
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def _patch(rel_path: str, transform_fn, check_python: bool = False) -> None:
    p = Path(rel_path)
    if not p.exists():
        print(f"[SKIP] فایل یافت نشد: {rel_path}")
        return
    orig = _read_lf(p)
    upd, notes = transform_fn(orig)
    if upd == orig:
        print(f"[OK  ] {rel_path}: قبلاً اعمال شده است.")
        return
    bak = p.with_suffix(p.suffix + ".dxfv2.bak")
    if not bak.exists():
        bak.write_bytes(p.read_bytes())
    _write_lf(p, upd)
    if check_python:
        try:
            py_compile.compile(str(p), doraise=True)
        except Exception as exc:
            _write_lf(p, orig)
            raise RuntimeError(f"خطای سینتکس در {rel_path} (بازگردانی شد): {exc}") from exc
    print(f"[DONE] {rel_path}: {', '.join(notes)}")


def _patch_iso_engine(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if "def draw_iso_simple_connection(" not in text:
        text = text.rstrip() + "\n" + ISO_SIMPLE_CODE
        notes.append("added draw_iso_simple_connection() for all 6 simple welded families (2.5D 30-deg CAD iso)")
    return text, notes


def _patch_sheet_framing(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if "from ezdxf.enums import TextEntityAlignment" not in text:
        old_imp = "import ezdxf\n"
        if old_imp in text:
            text = text.replace(old_imp, old_imp + "from ezdxf.enums import TextEntityAlignment\n", 1)
    if "LEGEND: [RBS/BFP/WFP/TREE]" not in text:
        old_end = "        sheets_created += 1\n"
        if old_end in text:
            text = text.replace(old_end, FRAMING_LEGEND_BLOCK + "\n" + old_end, 1)
            notes.append("added Rigid/Simple connection legend on S-04 framing plan sheets")
    return text, notes


def _patch_simple_3d(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    old_tr = "    sh.lineTo(bsM, -hsM * 0.36);\n    sh.lineTo(bsM * 0.38, -hsM);"
    new_tr = "    sh.lineTo(bsM, -hsM * 0.40);\n    sh.lineTo(bsM * 0.40, -hsM);"
    if old_tr in text:
        text = text.replace(old_tr, new_tr, 1)
        notes.append("synced trapezoid stiffener bevel (hs1=0.40*hs, bs1=0.40*bs) with AutoCAD DXF S-05S")
    return text, notes


def main() -> None:
    print("=" * 84)
    print("ارتقای نسخه ۲ نقشه‌های اتوکد اتصالات مفصلی (S-05S ایزومتریک + دیتیل کامل + Schedule + S-04)")
    print("=" * 84)
    _patch("reports/dxf/iso_engine.py", _patch_iso_engine, check_python=True)
    _patch("reports/dxf/sheet_framing.py", _patch_sheet_framing, check_python=True)
    _patch("ui_web/assets/simple_3d.js", _patch_simple_3d, check_python=False)
    print("=" * 84)
    print("✔ تمام شد! فایل 'reports/dxf/sheet_simple_connections.py' را جایگزین و 'python main.py' را اجرا کنید.")


if __name__ == "__main__":
    main()
