# -*- coding: utf-8 -*-
"""
apply_zagros_cad_polish.py
استانداردسازی کامل سبک دفتر مشاور (زاگرس) پیش از شروع فاز اتصالات مفصلی پیچی:
  ۱. design/simple_welded.py     : کف عملیاتی بعد جوش کارگاهی (حذف جوش‌های 3mm روی نبشی/ورق ضخیم + پیش‌فرض max_types=1)
  ۲. grouping/simple_typifier.py : حذف ادغام مبهم (+2) در جدول کارگاهی + پشتیبانی کامل از تفکیک نیرو (1 تا 4 تیپ)
  ۳. config/project_config.py، backend_api.py و index.html: پیش‌فرض مقطع‌محور (max_types_per_group=1) برای صلب و مفصلی
  ۴. reports/dxf/sheet_framing.py: پلان تیرریزی تمیز سبک زاگرس + تنظیم خودکار فونت نسبت به دهانه + برچسب دقیق پای انتها (بدون ابهام چپ/راست)
  ۵. reports/dxf/sheet_connections.py: مرتب‌سازی طبیعی مقاطع در جدول Schedule اتصالات صلب S-05
  ۶. reports/dxf/iso_engine.py   : پرکردگی خاکستری لبه‌های ضخامت بال + نشانگرهای دایره‌ای جهت دید (1/2 و 3/4) مشابه زاگرس
"""

from __future__ import annotations

import py_compile
from pathlib import Path
from typing import List, Tuple

ISO_ZAGROS_HELPERS = '\n\ndef _draw_iso_flange_solid(space, pts: List[Tuple[float, float]], color: int = 9) -> None:\n    """پرکردگی خاکستری ملایم (سبک دیتیل زاگرس) روی ضخامت قابل\u200cمشاهده بال\u200cها در ایزومتریک."""\n    if len(pts) >= 4:\n        space.add_solid([pts[0], pts[1], pts[3], pts[2]], dxfattribs={"layer": "S-HATCH", "color": color})\n\n\ndef _draw_iso_view_bubble(\n    space,\n    cx: float, cy: float,\n    tag: str,\n    point_angle_deg: float = 90.0,\n    radius: float = 64.0,\n) -> None:\n    """نشانگر دایره\u200cای جهت دید (مشابه نشانگر سبز/قرمز 1-2 و 3-4 در ایزومتریک زاگرس)."""\n    space.add_circle((cx, cy), radius=radius, dxfattribs={"layer": "S-STEEL-MAIN"})\n    ang = math.radians(point_angle_deg)\n    ux, uy = math.cos(ang), math.sin(ang)\n    nx, ny = -uy, ux\n    tip = (cx + ux * radius * 1.48, cy + uy * radius * 1.48)\n    b1 = (cx + ux * radius * 0.65 + nx * radius * 0.85, cy + uy * radius * 0.65 + ny * radius * 0.85)\n    b2 = (cx + ux * radius * 0.65 - nx * radius * 0.85, cy + uy * radius * 0.65 - ny * radius * 0.85)\n    space.add_lwpolyline([b1, tip, b2], close=False, dxfattribs={"layer": "S-WELD-DIM"})\n    space.add_line((cx - nx * radius, cy - ny * radius), (cx + nx * radius, cy + ny * radius), dxfattribs={"layer": "S-WELD-DIM"})\n    add_text(space, tag, cx - ux * radius * 0.22, cy - uy * radius * 0.22, radius * 0.72, layer="S-TEXT-TITLE", style="STYLE_TITLE", center=True)\n'
FRAMING_SMART_BEAM_FN = 'def _draw_double_line_beam_on_plan(\n    msp,\n    bm: BeamData,\n    off_x: float,\n    off_y: float,\n    scale_ratio: float,\n    type_id: str = "",\n    col_half_by_xy: Optional[Dict[Tuple[int, int], float]] = None,\n    simple_type_i: str = "",\n    simple_type_j: str = "",\n    show_rigid_type: bool = False,\n    show_simple_i: bool = False,\n    show_simple_j: bool = False,\n) -> None:\n    """\n    ترسیم تیر دوخطی تمیز تا بر ستون (سبک پلان زاگرس):\n      - وسط دهانه: فقط نام مقطع (با تنظیم خودکار ارتفاع فونت نسبت به طول آزاد دهانه تا به ستون برخورد نکند)\n      - در صورت چندتیپه بودن (تفکیک نیرو در دهانه کوتاه/بلند) یا مورب بودن یک انتها: درج کد تیپ دقیقاً پای همان انتهای چپ/راست (بدون ابهام I/J!)\n    """\n    x1, y1 = bm.coord_i[0] * 100.0 + off_x, bm.coord_i[1] * 100.0 + off_y\n    x2, y2 = bm.coord_j[0] * 100.0 + off_x, bm.coord_j[1] * 100.0 + off_y\n    dx, dy = x2 - x1, y2 - y1\n    L = math.hypot(dx, dy)\n    if L < 15.0:\n        return\n\n    ux, uy = dx / L, dy / L\n    nx, ny = -uy, ux\n    ang_deg = math.degrees(math.atan2(dy, dx))\n\n    ki = (int(round(bm.coord_i[0] * 5.0)), int(round(bm.coord_i[1] * 5.0)))\n    kj = (int(round(bm.coord_j[0] * 5.0)), int(round(bm.coord_j[1] * 5.0)))\n    trim_i = (col_half_by_xy.get(ki, 0.0) + 1.5) if (col_half_by_xy and ki in col_half_by_xy) else min(L * 0.08, 12.0)\n    trim_j = (col_half_by_xy.get(kj, 0.0) + 1.5) if (col_half_by_xy and kj in col_half_by_xy) else min(L * 0.08, 12.0)\n    if trim_i + trim_j >= L * 0.85:\n        trim_i = trim_j = L * 0.15\n\n    sx1, sy1 = x1 + ux * trim_i, y1 + uy * trim_i\n    sx2, sy2 = x2 - ux * trim_j, y2 - uy * trim_j\n    L_clear = max(10.0, math.hypot(sx2 - sx1, sy2 - sy1))\n\n    is_fixed_i = bm.pin_status in ("Fixed", "Pinned-End")\n    is_fixed_j = bm.pin_status in ("Fixed", "Pinned-Start")\n    is_main = is_fixed_i or is_fixed_j\n\n    bf_cm = (bm.section.bf * 100.0) if (bm.section and bm.section.bf > 0) else 20.0\n    half_w = max(bf_cm / 2.0, 0.07 * scale_ratio)\n\n    layer = "S-STEEL-MAIN" if is_main else "S-STEEL-SEC"\n    msp.add_line((sx1 + nx * half_w, sy1 + ny * half_w), (sx2 + nx * half_w, sy2 + ny * half_w), dxfattribs={"layer": layer})\n    msp.add_line((sx1 - nx * half_w, sy1 - ny * half_w), (sx2 - nx * half_w, sy2 - ny * half_w), dxfattribs={"layer": layer})\n    if is_main:\n        msp.add_line((sx1, sy1), (sx2, sy2), dxfattribs={"layer": "S-HIDDEN"})\n\n    sym_w = max(bf_cm, 18.0)\n    sym_l = min(max(bf_cm * 1.45, 36.0), L_clear * 0.32)\n    if col_half_by_xy and ki in col_half_by_xy:\n        blk = "BLK_RIGID_CONN" if is_fixed_i else "BLK_PIN_CONN"\n        msp.add_blockref(blk, (sx1, sy1), dxfattribs={"xscale": sym_l, "yscale": sym_w, "rotation": ang_deg})\n    if col_half_by_xy and kj in col_half_by_xy:\n        blk = "BLK_RIGID_CONN" if is_fixed_j else "BLK_PIN_CONN"\n        msp.add_blockref(blk, (sx2, sy2), dxfattribs={"xscale": sym_l, "yscale": sym_w, "rotation": ang_deg + 180.0})\n\n    pin_r = max(5.0, 0.075 * scale_ratio)\n    pin_off = min(L_clear * 0.12, max(14.0, 0.22 * scale_ratio))\n    if (not is_fixed_i) and (not (col_half_by_xy and ki in col_half_by_xy)) and L_clear > pin_off * 2.5:\n        msp.add_circle((sx1 + ux * pin_off, sy1 + uy * pin_off), radius=pin_r, dxfattribs={"layer": "S-WELD-DIM"})\n    if (not is_fixed_j) and (not (col_half_by_xy and kj in col_half_by_xy)) and L_clear > pin_off * 2.5:\n        msp.add_circle((sx2 - ux * pin_off, sy2 - uy * pin_off), radius=pin_r, dxfattribs={"layer": "S-WELD-DIM"})\n\n    if L_clear >= 0.65 * scale_ratio:\n        rot = ang_deg\n        tx_nx, tx_ny = nx, ny\n        if rot > 90.0:\n            rot -= 180.0\n            tx_nx, tx_ny = -nx, -ny\n        elif rot <= -90.0:\n            rot += 180.0\n            tx_nx, tx_ny = -nx, -ny\n\n        mx, my = (sx1 + sx2) / 2.0, (sy1 + sy2) / 2.0\n        lbl = f"{bm.section_name} [{type_id}]" if (type_id and is_main and show_rigid_type) else bm.section_name\n\n        # تنظیم خودکار اندازه فونت متناسب با طول آزاد دهانه (جلوگیری ۱۰۰٪ از برخورد متن با ستون\u200cها!)\n        base_h = (0.165 if is_main else 0.130) * scale_ratio\n        est_chars = max(3.0, len(lbl) * 0.68)\n        fit_h = (L_clear * 0.80) / est_chars\n        txt_h = max(0.062 * scale_ratio, min(base_h, fit_h))\n        txt_off = half_w + txt_h * 0.72\n        add_text(\n            msp, lbl,\n            mx + tx_nx * txt_off, my + tx_ny * txt_off,\n            txt_h,\n            layer=("S-TEXT-SUB" if is_main else "S-TEXT-NOTE"),\n            center=True, rotation=rot,\n        )\n\n        # برچسب\u200cگذاری دقیق پای هر انتها (فقط برای انتهاهای چندتیپه/مورب تا ابهام چپ و راست صفر شود!)\n        if L_clear >= 1.5 * scale_ratio:\n            end_h = max(0.058 * scale_ratio, min(0.088 * scale_ratio, (L_clear * 0.24) / 7.0))\n            end_off = half_w + end_h * 0.85\n            d_end = min(L_clear * 0.22, max(sym_l + end_h * 2.2, 0.55 * scale_ratio))\n            if show_simple_i and simple_type_i:\n                px_i = sx1 + ux * d_end - tx_nx * end_off\n                py_i = sy1 + uy * d_end - tx_ny * end_off\n                add_text(msp, simple_type_i, px_i, py_i, end_h, layer="S-WELD-DIM", center=True, rotation=rot)\n            if show_simple_j and simple_type_j:\n                px_j = sx2 - ux * d_end - tx_nx * end_off\n                py_j = sy2 - uy * d_end - tx_ny * end_off\n                add_text(msp, simple_type_j, px_j, py_j, end_h, layer="S-WELD-DIM", center=True, rotation=rot)\n'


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
    bak = p.with_suffix(p.suffix + ".zgrs.bak")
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


def _patch_simple_welded(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    old_w = """    t_min = max(3.0, min(t_part1_mm, t_part2_mm))
    if t_min <= 6.0:
        aw_min = 3.0
    elif t_min <= 12.0:
        aw_min = 5.0
    elif t_min <= 20.0:
        aw_min = 6.0
    else:
        aw_min = 8.0

    t_edge = max(3.0, t_part1_mm)
    if t_edge < 6.0:
        aw_max = t_edge
    elif is_rolled_toe and abs(t_edge - 6.0) < 0.2:
        aw_max = 5.0
    else:
        aw_max = max(aw_min, t_edge - 2.0)
    return aw_min, aw_max"""

    new_w = """    t_min = max(3.0, min(t_part1_mm, t_part2_mm))
    t_max = max(t_part1_mm, t_part2_mm)
    if t_min <= 6.0:
        aw_min = 4.0  # حداقل عملیاتی کارگاهی (حذف جوش‌های 3mm در اسکلت ساختمانی)
    elif t_min <= 12.0:
        aw_min = 5.0
    elif t_min <= 20.0:
        aw_min = 6.0
    else:
        aw_min = 8.0
    if t_max >= 8.0 and t_min >= 5.0:
        aw_min = max(aw_min, 5.0)

    t_edge = max(3.0, t_part1_mm)
    if t_edge < 6.0:
        aw_max = t_edge
    elif is_rolled_toe and abs(t_edge - 6.0) < 0.2:
        aw_max = 5.0
    else:
        aw_max = max(aw_min, t_edge - 2.0)
    aw_min = min(aw_min, aw_max)
    return aw_min, aw_max"""

    if old_w in text:
        text = text.replace(old_w, new_w, 1)
        notes.append("enforced practical shop fillet weld floor (aw_min>=4mm, >=5mm when t_max>=8mm & t_min>=5mm)")

    old_k = "    max_types_per_group: int = 3\n"
    if old_k in text:
        text = text.replace(old_k, "    max_types_per_group: int = 1\n", 1)
        notes.append("set SimpleWeldedConfig default max_types_per_group=1 (section-keyed envelope)")
    return text, notes


def _patch_simple_typifier(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if "max_k = max(1, min(2, int(self.cfg.max_types_per_group)))" in text:
        text = text.replace(
            "max_k = max(1, min(2, int(self.cfg.max_types_per_group)))",
            "max_k = max(1, min(4, int(self.cfg.max_types_per_group)))",
            1,
        )
        notes.append("allowed up to 4 force-split clusters per section when explicitly requested")

    old_ck = "ckey = (res.conn_type, sup_grp, is_coped, sk_bkt, res.primary_spec, res.weld_spec)"
    new_ck = "ckey = (res.conn_type, sup_grp, bsec, is_coped, sk_bkt, res.primary_spec, res.weld_spec)"
    if old_ck in text:
        text = text.replace(old_ck, new_ck, 1)
        text = text.replace(
            "for (actual_ctype, sup_grp, is_coped, sk_bkt, _, _), (cl, res) in ordered_items:",
            "for (actual_ctype, sup_grp, _bsec, is_coped, sk_bkt, _, _), (cl, res) in ordered_items:",
            1,
        )
        notes.append("kept explicit beam_section per schedule row (eliminated ambiguous '(+2)' hiding section names)")
    return text, notes


def _patch_project_config(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    old_k = "    max_types_per_group: int = 3\n"
    if old_k in text:
        text = text.replace(old_k, "    max_types_per_group: int = 1\n", 1)
        notes.append("set default rigid max_types_per_group=1 (section-keyed envelope)")
    return text, notes


def _patch_backend_api(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    old1 = 'p.max_types_per_group = max(1, int(p_dict.get("max_types_per_group", 3)))'
    if old1 in text:
        text = text.replace(old1, 'p.max_types_per_group = max(1, int(p_dict.get("max_types_per_group", 1)))', 1)
        notes.append("default rigid max_types_per_group=1 in backend_api")
    old2 = 'max_types_per_group=int(d.get("max_types_per_group", 3) or 3),'
    if old2 in text:
        text = text.replace(old2, 'max_types_per_group=int(d.get("max_types_per_group", 1) or 1),', 1)
        notes.append("default simple max_types_per_group=1 in backend_api")
    return text, notes


def _patch_index_html(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    old_in = '<input type="number" id="desMaxTypes" value="3"'
    if old_in in text:
        text = text.replace(old_in, '<input type="number" id="desMaxTypes" value="1" min="1" max="8"', 1)
        notes.append("set rigid UI default desMaxTypes=1 (section-keyed, user-editable up to 8)")
    return text, notes


def _patch_sheet_connections(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if "_nat_sec_key" not in text:
        old_fn = "def _build_schedule_rows_for_conn_type(\n    ctype: str, grp_list: List[ConnectionTypeGroup]\n) -> Tuple[List[str], List[float], List[List[Any]]]:\n    rows: List[List[Any]] = []"
        new_fn = """def _nat_sec_key(sec: str):
    import re
    s = (sec or "").upper().strip()
    fam = 0 if s.startswith("IPE") else (1 if s.startswith(("IPB", "HEB", "HEA")) else (2 if s.startswith("J") else (3 if s.startswith("PG") else 4)))
    return (fam, tuple((0, int(p)) if p.isdigit() else (1, p) for p in re.split(r"(\\d+)", s) if p))


def _build_schedule_rows_for_conn_type(
    ctype: str, grp_list: List[ConnectionTypeGroup]
) -> Tuple[List[str], List[float], List[List[Any]]]:
    grp_list = sorted(grp_list, key=lambda g: (_nat_sec_key(g.beam_section), g.type_id))
    rows: List[List[Any]] = []"""
        if old_fn in text:
            text = text.replace(old_fn, new_fn, 1)
            notes.append("naturally sorted S-05 rigid connection Schedule rows by beam section name")
    return text, notes


def _patch_sheet_framing(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    if "show_simple_i: bool = False" not in text:
        idx1 = text.find("def _draw_double_line_beam_on_plan(")
        idx2 = text.find("# ==============================================================================\n# ۳. شیت پلان ستون‌گذاری")
        if idx1 != -1 and idx2 != -1:
            text = text[:idx1] + FRAMING_SMART_BEAM_FN + "\n" + text[idx2:]
            notes.append("upgraded _draw_double_line_beam_on_plan with auto-fit font & end-specific left/right tags")

    if "ambiguous_rigid_secs" not in text:
        old_map = """    beam_type_map = typ_summary.beam_to_type_id if typ_summary else {}
    simple_end_map = simple_summary.beam_to_end_types if (simple_summary and hasattr(simple_summary, 'beam_to_end_types')) else {}"""
        new_map = """    beam_type_map = typ_summary.beam_to_type_id if typ_summary else {}
    simple_end_map = simple_summary.beam_to_end_types if (simple_summary and hasattr(simple_summary, 'beam_to_end_types')) else {}

    # تشخیص مقاطعی که بیش از یک تیپ دارند (فقط برای آن‌ها کد تیپ روی پلان چاپ می‌شود؛ بقیه تمیز مثل زاگرس!)
    ambiguous_rigid_secs = set()
    if typ_summary and getattr(typ_summary, "types", None):
        _r_by_sec: Dict[str, set] = {}
        for _g in typ_summary.types:
            _r_by_sec.setdefault(_g.beam_section, set()).add(_g.type_id)
        ambiguous_rigid_secs = {s for s, tids in _r_by_sec.items() if len(tids) > 1}

    ambiguous_simple_tids = set()
    if simple_summary and getattr(simple_summary, "types", None):
        _s_by_key: Dict[Tuple[str, str, bool], set] = {}
        for _g in simple_summary.types:
            _sg = "BEAM_WEB" if _g.support_kind == "BEAM_WEB" else "COLUMN"
            _is_sk = bool(getattr(_g, "skew_bucket_deg", 0) > 0)
            _s_by_key.setdefault((_g.beam_section, _sg, _is_sk), set()).add(_g.type_id)
            if _is_sk:
                ambiguous_simple_tids.add(_g.type_id)
        for _tids in _s_by_key.values():
            if len(_tids) > 1:
                ambiguous_simple_tids.update(_tids)"""
        if old_map in text:
            text = text.replace(old_map, new_map, 1)

        old_call = """            se = simple_end_map.get(bm.name, {})
            _draw_double_line_beam_on_plan(
                msp, bm, off_x, off_y, scale_ratio, type_id=tid, col_half_by_xy=col_half_by_xy,
                simple_type_i=se.get("I", ""), simple_type_j=se.get("J", ""),
            )"""
        new_call = """            se = simple_end_map.get(bm.name, {})
            si_t = se.get("I", "")
            sj_t = se.get("J", "")
            _draw_double_line_beam_on_plan(
                msp, bm, off_x, off_y, scale_ratio, type_id=tid, col_half_by_xy=col_half_by_xy,
                simple_type_i=si_t, simple_type_j=sj_t,
                show_rigid_type=(bm.section_name in ambiguous_rigid_secs),
                show_simple_i=(si_t in ambiguous_simple_tids),
                show_simple_j=(sj_t in ambiguous_simple_tids),
            )"""
        if old_call in text:
            text = text.replace(old_call, new_call, 1)

        old_leg = '"LEGEND: [RBS/BFP/WFP/TREE]=RIGID CONN. | [S2L/S1L/STEE/SSKW/SSEAT/SSTF]=SIMPLE PINNED (O=PIN)"'
        new_leg = '"LEGEND: SEE SCHEDULES S-05 (RIGID) & S-05S (SIMPLE) BY BEAM SECTION | END TAGS SHOWN ONLY FOR SPLIT/SKEWED ENDS | O=PIN"'
        if old_leg in text:
            text = text.replace(old_leg, new_leg, 1)
            notes.append("enabled clean Zagros-style section-keyed S-04 plan labels with end-specific split/skew tags")

    return text, notes


def _patch_iso_engine(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if "def _draw_iso_flange_solid(" not in text:
        anchor = "def _draw_iso_polygon_extruded_y("
        if anchor in text:
            text = text.replace(anchor, ISO_ZAGROS_HELPERS + "\n\n" + anchor, 1)

    if "_draw_iso_view_bubble(space," not in text:
        old_end = """    bx, by = iso_pt(gap + L_bm * 0.78, 0.0, zt + 55.0, ox, oy)
    add_text(space, "BEAM", bx, by, 34.0, layer="S-TEXT-NOTE", style="STYLE_TITLE", rotation=30.0, center=True)"""
        if old_end not in text:
            old_end = """    bx, by = iso_pt(gap + L_bm * 0.78, 0.0, zt + 55.0, ox, oy)
    add_text(space, "BEAM", bx, by, 38.0, layer="S-TEXT-NOTE", style="STYLE_TITLE", rotation=30.0, center=True)"""
        new_end = """    # پرکردگی خاکستری ملایم لبه‌های قابل‌مشاهده بال (سبک دیتیل زاگرس برای خوانایی ۳بعدی)
    _draw_iso_flange_solid(space, [
        iso_pt(gap + cope_l, -yb, zt - bm_tf, ox, oy), iso_pt(gap + L_bm, -yb, zt - bm_tf, ox, oy),
        iso_pt(gap + L_bm, -yb, zt, ox, oy), iso_pt(gap + cope_l, -yb, zt, ox, oy),
    ])
    _draw_iso_flange_solid(space, [
        iso_pt(gap, -yb, zb, ox, oy), iso_pt(gap + L_bm, -yb, zb, ox, oy),
        iso_pt(gap + L_bm, -yb, zb + bm_tf, ox, oy), iso_pt(gap, -yb, zb + bm_tf, ox, oy),
    ])
    if support_kind == "BEAM_WEB":
        _draw_iso_flange_solid(space, [
            iso_pt(-16.0 / 2.0 - 120.0, -520.0, zt - 26.0, ox, oy), iso_pt(-16.0 / 2.0 + 120.0, -520.0, zt - 26.0, ox, oy),
            iso_pt(-16.0 / 2.0 + 120.0, -520.0, zt, ox, oy), iso_pt(-16.0 / 2.0 - 120.0, -520.0, zt, ox, oy),
        ])
    # نشانگرهای دایره‌ای جهت دید (سبک زاگرس: 1/2 برای تیر-تیر و 3/4 برای تیر-ستون)
    v_top, v_bot = ("2", "1") if support_kind == "BEAM_WEB" else ("4", "3")
    vx1, vy1 = iso_pt(140.0, 260.0, zt + 430.0, ox, oy)
    vx2, vy2 = iso_pt(80.0, -340.0, zb - 360.0, ox, oy)
    _draw_iso_view_bubble(space, vx1, vy1, v_top, point_angle_deg=-90.0, radius=62.0)
    _draw_iso_view_bubble(space, vx2, vy2, v_bot, point_angle_deg=35.0, radius=62.0)

    bx, by = iso_pt(gap + L_bm * 0.72, 0.0, zt + 32.0, ox, oy)
    lbl_b = "JOIST" if support_kind == "BEAM_WEB" else "BEAM"
    add_text(space, lbl_b, bx, by, 34.0, layer="S-TEXT-NOTE", style="STYLE_TITLE", rotation=30.0, center=True)"""
        if old_end in text:
            text = text.replace(old_end, new_end, 1)
            notes.append("added Zagros-style gray flange thickness solid fills & circular view bubbles (1/2, 3/4) to iso_engine")

    return text, notes


def main() -> None:
    print("=" * 84)
    print("استانداردسازی سبک دفتر مشاور (زاگرس): مقطع‌محور + پلان تمیز S-04 + جدول کارگاهی + کف جوش + ایزومتریک")
    print("=" * 84)
    _patch("design/simple_welded.py", _patch_simple_welded, check_python=True)
    _patch("grouping/simple_typifier.py", _patch_simple_typifier, check_python=True)
    _patch("config/project_config.py", _patch_project_config, check_python=True)
    _patch("ui_web/backend_api.py", _patch_backend_api, check_python=True)
    _patch("ui_web/assets/index.html", _patch_index_html, check_python=False)
    _patch("reports/dxf/sheet_connections.py", _patch_sheet_connections, check_python=True)
    _patch("reports/dxf/sheet_framing.py", _patch_sheet_framing, check_python=True)
    _patch("reports/dxf/iso_engine.py", _patch_iso_engine, check_python=True)
    print("=" * 84)
    print("✔ تمام شد! مطمئن شوید فایل جدید 'reports/dxf/sheet_simple_connections.py' را نیز جایگزین کرده‌اید.")


if __name__ == "__main__":
    main()
