# -*- coding: utf-8 -*-
"""
reports/dxf/sheet_sections.py  (نسخه ۲ — منطبق با نقشه‌های اجرایی دفاتر مشاور)
  ۱. شیت مقاطع تیرها (فیلتر خودکار میراگرها/PIPE/RIGID + ابعاد کامل، جوش و لیدر)
  ۲. شیت مقاطع ستون‌ها (BOX و CFT دقیقاً مطابق الگوی CF11/CF6a)
  ۳. شیت تیپ‌بندی ارتفاعی ستون‌ها (COLUMN TYPICAL "C-1", "C-2", ... با T.O.S./T.O.F.، دال سقف و وصله 130cm)
  ۴. شیت جزئیات وصله ستون‌ها (Detail C2 و Detail C2a با شیب ۱:۶ + ایزومتریک ۳بعدی + جدول خلاصه تیپ‌ها)
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from ezdxf.enums import TextEntityAlignment

from core.models import ColumnData, SectionGeometry, StructuralModelSnapshot
from reports.dxf.cad_standards import (
    A1SheetManager,
    add_bevel_weld_symbol,
    add_detail_title,
    add_fillet_weld_symbol,
    add_leader_callout,
    add_level_marker,
    add_linear_dim,
    add_rect_hatch,
    add_section_circle_title,
    add_text,
    draw_cad_table,
)


_NON_STRUCTURAL_RE = re.compile(
    r"^(B0$|NONE|NULL|RIGID|LINK|DUMMY|DAMPER|D\d+KN|BRB|FVD)",
    re.IGNORECASE,
)


def _is_real_structural_section(sec: Optional[SectionGeometry], for_beam: bool = False) -> bool:
    if sec is None or not sec.is_valid_geometry:
        return False
    name_up = sec.name.strip().upper()
    if _NON_STRUCTURAL_RE.search(name_up) or "DAMPER" in name_up or "RIGID" in name_up:
        return False
    if for_beam:
        if sec.shape_family == "PIPE":
            return False
        if sec.tf <= 1e-4 or sec.tw <= 1e-4:
            return False
    return True


def _detect_steel_grade(sec: SectionGeometry, snap: Optional[StructuralModelSnapshot] = None) -> str:
    mname = (sec.material_name or "").upper()
    if "52" in mname or "A992" in mname:
        return "ST52"
    if "37" in mname or "A36" in mname:
        return "ST37"
    if snap and sec.material_name in snap.materials:
        return "ST52" if snap.materials[sec.material_name].fy_mpa >= 320.0 else "ST37"
    return "ST37"


def _weld_size_for_flange(tf_mm: float, tw_mm: float) -> float:
    t_max, t_min = max(tf_mm, tw_mm), min(tf_mm, tw_mm)
    aw_min = 5.0 if t_max <= 12 else (6.0 if t_max <= 20 else (8.0 if t_max <= 35 else 10.0))
    return max(aw_min, min(14.0, round(0.7 * t_min)))


def _draw_rect_poly(space, x: float, y: float, w: float, h: float, layer: str = "S-STEEL-MAIN") -> None:
    space.add_lwpolyline([(x, y), (x + w, y), (x + w, y + h), (x, y + h)], close=True, dxfattribs={"layer": layer})


# ==============================================================================
# ۱. رسم برش عرضی یک مقطع (تیر یا ستون با استاندارد کامل CF11 / PG90)
# ==============================================================================
def draw_single_section_detail(
    space,
    sec: SectionGeometry,
    cx: float,
    cy: float,
    is_column: bool = False,
    dimstyle: str = "DIM_1_10",
    snap: Optional[StructuralModelSnapshot] = None,
) -> None:
    d = max(60.0, sec.d * 1000.0)
    bf = max(50.0, sec.bf * 1000.0)
    tf = max(4.0, sec.tf * 1000.0)
    tw = max(4.0, sec.tw * 1000.0)
    bf_bot = (sec.bf_bot * 1000.0) if sec.bf_bot > 1e-4 else bf
    tf_bot = (sec.tf_bot * 1000.0) if sec.tf_bot > 1e-4 else tf
    hw = max(10.0, d - tf - tf_bot)

    fam = sec.shape_family
    steel_grade = _detect_steel_grade(sec, snap)
    is_cft = any(k in sec.name.upper() for k in ("CFT", "CF"))
    has_inner_web = "+PL" in sec.name.upper()

    if fam == "BOX":
        ext = 110.0
        space.add_line((cx, cy - d / 2.0 - ext), (cx, cy + d / 2.0 + ext), dxfattribs={"layer": "S-GRID"})
        space.add_line((cx - bf / 2.0 - ext, cy), (cx + bf / 2.0 + ext, cy), dxfattribs={"layer": "S-GRID"})

        xL, xR = cx - bf / 2.0, cx + bf / 2.0
        yB, yT = cy - d / 2.0, cy + d / 2.0
        iw = max(10.0, bf - 2.0 * tw)
        ih = max(10.0, d - 2.0 * tf)

        if is_cft:
            add_rect_hatch(space, xL + tw, yB + tf, iw, ih, pattern="AR-CONC", scale=3.8, layer="S-HATCH-CONC", color=8)

        # ۴ ورق بدنه باکس با کادر زرد + هاشور ۴۵ درجه قرمز ANSI31
        h_sc = max(4.0, min(14.0, min(tf, tw) * 0.45))
        _draw_rect_poly(space, xL + tw, yT - tf, iw, tf, layer="S-STEEL-COL")
        _draw_rect_poly(space, xL + tw, yB, iw, tf, layer="S-STEEL-COL")
        add_rect_hatch(space, xL + tw, yT - tf, iw, tf, pattern="ANSI31", scale=h_sc, layer="S-HATCH-STEEL", color=1)
        add_rect_hatch(space, xL + tw, yB, iw, tf, pattern="ANSI31", scale=h_sc, layer="S-HATCH-STEEL", color=1)

        _draw_rect_poly(space, xL, yB, tw, d, layer="S-STEEL-COL")
        _draw_rect_poly(space, xR - tw, yB, tw, d, layer="S-STEEL-COL")
        add_rect_hatch(space, xL, yB, tw, d, pattern="ANSI31", scale=h_sc, layer="S-HATCH-STEEL", color=1)
        add_rect_hatch(space, xR - tw, yB, tw, d, pattern="ANSI31", scale=h_sc, layer="S-HATCH-STEEL", color=1)

        if has_inner_web and ih > 3.0 * tf:
            t_mid = min(tf, max(12.0, tw * 0.85))
            _draw_rect_poly(space, xL + tw, cy - t_mid / 2.0, iw, t_mid, layer="S-STEEL-COL")
            add_rect_hatch(space, xL + tw, cy - t_mid / 2.0, iw, t_mid, pattern="ANSI31", scale=h_sc, layer="S-HATCH-STEEL", color=1)

        # ۴ مثلث قرمز جوش شیاری ۴۵ درجه گوشه‌ها
        wb = min(tw, tf) * 0.92
        for tri in [
            [(xL + tw, yT - tf), (xL + tw - wb * 0.55, yT), (xL + tw + wb * 0.55, yT)],
            [(xR - tw, yT - tf), (xR - tw - wb * 0.55, yT), (xR - tw + wb * 0.55, yT)],
            [(xL + tw, yB + tf), (xL + tw - wb * 0.55, yB), (xL + tw + wb * 0.55, yB)],
            [(xR - tw, yB + tf), (xR - tw - wb * 0.55, yB), (xR - tw + wb * 0.55, yB)],
        ]:
            space.add_solid(tri, dxfattribs={"layer": "S-WELD-DIM", "color": 1})

        # نماد جوش پخ ۴۵ درجه + برچسب 45° گوشه پایین-چپ
        add_bevel_weld_symbol(space, (xR - tw, yT), dir_x=1.0, dir_y=1.0, scale=0.85)
        add_bevel_weld_symbol(space, (xR - tw, yB), dir_x=1.0, dir_y=-1.0, scale=0.85)
        space.add_line((xL + tw, yB), (xL + tw - 55.0, yB - 95.0), dxfattribs={"layer": "S-WELD-DIM"})
        space.add_line((xL + tw, yB), (xL + tw + 55.0, yB - 95.0), dxfattribs={"layer": "S-WELD-DIM"})
        space.add_arc((xL + tw, yB), radius=82.0, start_angle=240.0, end_angle=300.0, dxfattribs={"layer": "S-WELD-DIM"})
        add_text(space, "45°", xL + tw, yB - 62.0, 26.0, layer="S-TEXT-NOTE", center=True)

        # زنجیره کامل ابعاد بالا و چپ
        add_linear_dim(space, (xL, yT), (xR, yT), distance=115.0, angle=0.0, dimstyle=dimstyle)
        add_linear_dim(space, (xL, yT), (xL + tw, yT), distance=55.0, angle=0.0, dimstyle=dimstyle)
        add_linear_dim(space, (xL + tw, yT), (xR - tw, yT), distance=55.0, angle=0.0, dimstyle=dimstyle)
        add_linear_dim(space, (xR - tw, yT), (xR, yT), distance=55.0, angle=0.0, dimstyle=dimstyle)

        add_linear_dim(space, (xL, yB), (xL, yT), distance=-125.0, angle=90.0, dimstyle=dimstyle)
        add_linear_dim(space, (xL, yT - tf), (xL, yT), distance=-60.0, angle=90.0, dimstyle=dimstyle)
        add_linear_dim(space, (xL, yB + tf), (xL, yT - tf), distance=-60.0, angle=90.0, dimstyle=dimstyle)
        add_linear_dim(space, (xL, yB), (xL, yB + tf), distance=-60.0, angle=90.0, dimstyle=dimstyle)

        # لیدرهای سمت راست (خط رابط دوفلشه + 2PL + بتن CFT)
        x_tie = cx + iw * 0.16
        space.add_line((x_tie, yB + tf), (x_tie, yT - tf), dxfattribs={"layer": "S-WELD-DIM"})
        space.add_solid([(x_tie, yT - tf), (x_tie - 7, yT - tf - 22), (x_tie + 7, yT - tf - 22)], dxfattribs={"layer": "S-WELD-DIM", "color": 1})
        space.add_solid([(x_tie, yB + tf), (x_tie - 7, yB + tf + 22), (x_tie + 7, yB + tf + 22)], dxfattribs={"layer": "S-WELD-DIM", "color": 1})

        add_leader_callout(space, (x_tie, cy + ih * 0.22), (xR + 40.0, cy + ih * 0.22), 290.0, f"2PL {iw:.0f}x{tf:.0f}")
        add_leader_callout(space, (xR, cy + ih * 0.04), (xR + 40.0, cy + ih * 0.04), 290.0, f"2PL {d:.0f}x{tw:.0f}")
        if is_cft:
            fc_m = re.search(r"C(\d{2})", sec.name.upper())
            fc_lbl = fc_m.group(1) if fc_m else "30"
            add_leader_callout(space, (cx + iw * 0.26, cy - ih * 0.16), (xR + 40.0, cy - ih * 0.16), 290.0, f"Concrete f'c={fc_lbl}", dot_head=True)

        add_section_circle_title(
            space, sec_name=sec.name, steel_grade=steel_grade, scale_text="SC. 1:10",
            x_center=cx, y_line=yB - 185.0, width=max(560.0, bf * 0.95), title_h=44.0,
        )
        return

    layer_steel = "S-STEEL-COL" if is_column else "S-STEEL-MAIN"
    is_builtup = any(sec.name.upper().startswith(p) for p in ("PG", "PLG", "CRS", "J", "H")) or fam == "CRS"
    aw = _weld_size_for_flange(tf, tw)

    if fam in ("CRS", "CRS_ASYM"):
        d2 = max(60.0, sec.d_sec2 * 1000.0)
        bf2 = max(40.0, sec.bf_sec2 * 1000.0)
        tf2 = max(4.0, sec.tf_sec2 * 1000.0)
        tw2 = max(4.0, sec.tw_sec2 * 1000.0)
        hw2 = max(10.0, d2 - 2.0 * tf2)
        _draw_rect_poly(space, cx - bf / 2.0, cy + d / 2.0 - tf, bf, tf, layer=layer_steel)
        _draw_rect_poly(space, cx - bf / 2.0, cy - d / 2.0, bf, tf, layer=layer_steel)
        _draw_rect_poly(space, cx - tw / 2.0, cy - d / 2.0 + tf, tw, hw, layer=layer_steel)
        _draw_rect_poly(space, cx - d2 / 2.0, cy - bf2 / 2.0, tf2, bf2, layer=layer_steel)
        _draw_rect_poly(space, cx + d2 / 2.0 - tf2, cy - bf2 / 2.0, tf2, bf2, layer=layer_steel)
        _draw_rect_poly(space, cx - d2 / 2.0 + tf2, cy - tw2 / 2.0, hw2, tw2, layer=layer_steel)
        add_linear_dim(space, (cx - d2 / 2.0, cy + d / 2.0), (cx + d2 / 2.0, cy + d / 2.0), distance=75.0, angle=0.0, dimstyle=dimstyle)
        add_linear_dim(space, (cx - d2 / 2.0, cy - d / 2.0), (cx - d2 / 2.0, cy + d / 2.0), distance=-95.0, angle=90.0, dimstyle=dimstyle)
        x_r = cx + max(d2, bf) / 2.0 + 50.0
        add_leader_callout(space, (cx + bf / 2.0, cy + d / 2.0 - tf / 2.0), (x_r, cy + d / 2.0 - tf / 2.0), 250.0, f"I1: {d:.0f}x{bf:.0f} ({tf:.0f}/{tw:.0f})")
        add_leader_callout(space, (cx + d2 / 2.0, cy), (x_r, cy - d * 0.12), 250.0, f"I2: {d2:.0f}x{bf2:.0f} ({tf2:.0f}/{tw2:.0f})")
        add_section_circle_title(space, sec.name, steel_grade, "SC. 1:10", cx, cy - d / 2.0 - 170.0, max(540.0, max(d, d2) * 0.9), 42.0)

    elif fam == "DOUBLE_I":
        gap = 20.0
        for ox in (-(gap / 2.0 + bf), gap / 2.0):
            _draw_rect_poly(space, cx + ox, cy + d / 2.0 - tf, bf, tf, layer=layer_steel)
            _draw_rect_poly(space, cx + ox, cy - d / 2.0, bf, tf, layer=layer_steel)
            _draw_rect_poly(space, cx + ox + bf / 2.0 - tw / 2.0, cy - d / 2.0 + tf, tw, hw, layer=layer_steel)
        tot_w = 2.0 * bf + gap
        add_linear_dim(space, (cx - tot_w / 2.0, cy + d / 2.0), (cx + tot_w / 2.0, cy + d / 2.0), distance=75.0, angle=0.0, dimstyle=dimstyle)
        add_linear_dim(space, (cx - tot_w / 2.0, cy - d / 2.0), (cx - tot_w / 2.0, cy + d / 2.0), distance=-95.0, angle=90.0, dimstyle=dimstyle)
        add_leader_callout(space, (cx + tot_w / 2.0, cy), (cx + tot_w / 2.0 + 55.0, cy), 200.0, f"2x ({d:.0f}x{bf:.0f})")
        add_section_circle_title(space, sec.name, steel_grade, "SC. 1:10", cx, cy - d / 2.0 - 170.0, max(520.0, tot_w), 42.0)

    else:
        _draw_rect_poly(space, cx - bf / 2.0, cy + d / 2.0 - tf, bf, tf, layer=layer_steel)
        _draw_rect_poly(space, cx - bf_bot / 2.0, cy - d / 2.0, bf_bot, tf_bot, layer=layer_steel)
        _draw_rect_poly(space, cx - tw / 2.0, cy - d / 2.0 + tf_bot, tw, hw, layer=layer_steel)

        add_linear_dim(space, (cx - bf / 2.0, cy + d / 2.0), (cx + bf / 2.0, cy + d / 2.0), distance=65.0, angle=0.0, dimstyle=dimstyle)
        x_left = cx - max(bf, bf_bot) / 2.0
        add_linear_dim(space, (x_left, cy - d / 2.0), (x_left, cy + d / 2.0), distance=-145.0, angle=90.0, dimstyle=dimstyle)
        add_linear_dim(space, (x_left, cy - d / 2.0 + tf_bot), (x_left, cy + d / 2.0 - tf), distance=-75.0, angle=90.0, dimstyle=dimstyle)
        add_linear_dim(space, (x_left, cy + d / 2.0 - tf), (x_left, cy + d / 2.0), distance=-75.0, angle=90.0, dimstyle=dimstyle)
        add_linear_dim(space, (x_left, cy - d / 2.0), (x_left, cy - d / 2.0 + tf_bot), distance=-75.0, angle=90.0, dimstyle=dimstyle)
        add_linear_dim(space, (cx - tw / 2.0, cy - hw * 0.08), (cx + tw / 2.0, cy - hw * 0.08), distance=0.0, angle=0.0, dimstyle=dimstyle)

        if is_builtup:
            add_fillet_weld_symbol(space, (cx - tw / 2.0, cy + d / 2.0 - tf), dir_x=-1.0, dir_y=-1.0, aw_mm=aw, scale=0.85)
            add_fillet_weld_symbol(space, (cx - tw / 2.0, cy - d / 2.0 + tf_bot), dir_x=-1.0, dir_y=1.0, aw_mm=aw, scale=0.85)

        x_right = cx + max(bf, bf_bot) / 2.0
        add_leader_callout(space, (cx + tw / 2.0, cy + hw * 0.14), (x_right + 40.0, cy + hw * 0.14), 230.0, f"PL{hw:.0f}x{tw:.0f}")
        if abs(bf - bf_bot) < 1.0 and abs(tf - tf_bot) < 1.0:
            x_tie = cx + bf * 0.34
            space.add_line((x_tie, cy - d / 2.0 + tf_bot), (x_tie, cy + d / 2.0 - tf), dxfattribs={"layer": "S-WELD-DIM"})
            add_leader_callout(space, (x_tie, cy - hw * 0.18), (x_right + 40.0, cy - hw * 0.18), 230.0, f"2PL{bf:.0f}x{tf:.0f}")
        else:
            add_leader_callout(space, (cx + bf / 2.0, cy + d / 2.0 - tf / 2.0), (x_right + 40.0, cy + d / 2.0 - tf / 2.0), 230.0, f"TOP PL{bf:.0f}x{tf:.0f}")
            add_leader_callout(space, (cx + bf_bot / 2.0, cy - d / 2.0 + tf_bot / 2.0), (x_right + 40.0, cy - d / 2.0 + tf_bot / 2.0), 230.0, f"BOT PL{bf_bot:.0f}x{tf_bot:.0f}")

        if is_column:
            add_section_circle_title(space, sec.name, steel_grade, "SC. 1:10", cx, cy - d / 2.0 - 170.0, max(540.0, bf + 220.0), 42.0)
        else:
            add_detail_title(space, f'SECTION "{sec.name}"', "Sc. 1:10", cx, cy - d / 2.0 - 155.0, max(580.0, bf + 260.0), 44.0, right_note=steel_grade)


# ==============================================================================
# ۲. شیت مقاطع تیرها (با حذف خودکار میراگرها و PIPEهای غیرتیر)
# ==============================================================================
def build_beam_sections_sheets(
    sheet_mgr: A1SheetManager,
    snap: StructuralModelSnapshot,
    sheet_code_prefix: str = "S-01",
) -> int:
    used_names = sorted({
        bm.section_name for bm in snap.beams.values()
        if _is_real_structural_section(bm.section, for_beam=True)
    })
    secs = [snap.sections[n] for n in used_names if n in snap.sections]
    if not secs:
        return 0
    return _layout_sections_on_a1_sheets(
        sheet_mgr, secs, is_column=False,
        title_prefix="BEAM SECTIONS DETAIL",
        sheet_code_prefix=sheet_code_prefix,
        snap=snap,
    )


# ==============================================================================
# ۳. شیت‌های کامل ستون: (A) مقاطع ستون  (B) تیپ‌های ارتفاعی  (C) جزئیات وصله C2/C2a
# ==============================================================================
def build_column_sections_and_schedule_sheets(
    sheet_mgr: A1SheetManager,
    snap: StructuralModelSnapshot,
    sheet_code_prefix: str = "S-02",
    max_typical_elevations: int = 12,
) -> int:
    count = 0
    used_col_names = sorted({
        col.section_name for col in snap.columns.values()
        if _is_real_structural_section(col.section, for_beam=False)
    })
    secs = [snap.sections[n] for n in used_col_names if n in snap.sections]
    if secs:
        count += _layout_sections_on_a1_sheets(
            sheet_mgr, secs, is_column=True,
            title_prefix="COLUMN SECTIONS DETAIL",
            sheet_code_prefix=f"{sheet_code_prefix}A",
            snap=snap, cols_per_row=5, rows_per_sheet=3,
        )

    col_stacks = _typify_columns_by_stack(snap)
    if col_stacks:
        count += _build_column_typical_elevation_sheets(
            sheet_mgr, col_stacks[:max_typical_elevations], snap, sheet_code_prefix=f"{sheet_code_prefix}B"
        )

    count += _build_column_splice_detail_sheet(sheet_mgr, col_stacks, sheet_code=f"{sheet_code_prefix}C")
    return count


def _typify_columns_by_stack(snap: StructuralModelSnapshot) -> List[Dict[str, Any]]:
    stacks: Dict[Tuple[int, int], List[ColumnData]] = {}
    for col in snap.columns.values():
        if not _is_real_structural_section(col.section, for_beam=False):
            continue
        key = (int(round(col.coord_i[0] * 5.0)), int(round(col.coord_i[1] * 5.0)))
        stacks.setdefault(key, []).append(col)

    groups: Dict[Tuple[Tuple[str, str], ...], List[List[ColumnData]]] = {}
    for _xy, cols in stacks.items():
        cols.sort(key=lambda c: min(c.coord_i[2], c.coord_j[2]))
        sig = tuple((c.story, c.section_name) for c in cols)
        groups.setdefault(sig, []).append(cols)

    out = []
    for idx, (_sig, grp_list) in enumerate(sorted(groups.items(), key=lambda kv: (-len(kv[1]), -len(kv[1][0]))), start=1):
        rep_cols = grp_list[0]
        transitions = []
        for i in range(1, len(rep_cols)):
            if rep_cols[i].section_name != rep_cols[i - 1].section_name:
                transitions.append(f"{rep_cols[i].story}: {rep_cols[i-1].section_name}->{rep_cols[i].section_name}")
        out.append({
            "type_id": f"C-{idx}",
            "count": len(grp_list),
            "labels": sorted(set(s[0].label for s in grp_list)),
            "cols": rep_cols,
            "base_section": rep_cols[0].section_name,
            "top_section": rep_cols[-1].section_name,
            "splice_summary": " | ".join(transitions[:3]) + ("..." if len(transitions) > 3 else "") if transitions else "Continuous",
        })
    return out


def _build_column_typical_elevation_sheets(
    sheet_mgr: A1SheetManager,
    col_stacks: List[Dict[str, Any]],
    snap: StructuralModelSnapshot,
    sheet_code_prefix: str = "S-02B",
) -> int:
    """تیپ‌بندی ارتفاعی ستون‌ها با مقیاس ۱۰۰٪ واقعی (Ver 1:50 یا Ver 1:100 برای برج‌ها / Hor 1:25) و بدون تداخل متن."""
    per_sheet = 4
    sheets_created = 0

    render_slots: List[Dict[str, Any]] = []
    for st in col_stacks:
        cols_all: List[ColumnData] = st["cols"]
        z_bot_all = min(min(c.coord_i[2], c.coord_j[2]) for c in cols_all)
        z_top_all = max(max(c.coord_i[2], c.coord_j[2]) for c in cols_all)
        tot_h = max(0.5, z_top_all - z_bot_all)

        if tot_h <= 20.5:
            render_slots.append({
                "type_id": st["type_id"], "count": st["count"], "cols": cols_all,
                "part_num": 1, "total_parts": 1,
                "v_scale": 200.0, "h_scale": 0.40, "scale_lbl": "Ver 1:50  Hor 1:25",
                "is_base_part": True,
            })
        else:
            parts: List[List[ColumnData]] = []
            cur_p: List[ColumnData] = []
            for col in cols_all:
                z1_p = min(col.coord_i[2], col.coord_j[2])
                z2_p = max(col.coord_i[2], col.coord_j[2])
                z0_cur = min(cur_p[0].coord_i[2], cur_p[0].coord_j[2]) if cur_p else z1_p
                if cur_p and (z2_p - z0_cur) > 39.5:
                    parts.append(cur_p)
                    cur_p = [col]
                else:
                    cur_p.append(col)
            if cur_p:
                parts.append(cur_p)

            for pi, p_cols in enumerate(parts, 1):
                render_slots.append({
                    "type_id": st["type_id"], "count": st["count"], "cols": p_cols,
                    "part_num": pi, "total_parts": len(parts),
                    "v_scale": 100.0, "h_scale": 0.40, "scale_lbl": "Ver 1:100  Hor 1:25",
                    "is_base_part": (pi == 1),
                })

    for start in range(0, len(render_slots), per_sheet):
        chunk = render_slots[start : start + per_sheet]
        sheets_created += 1
        code = sheet_code_prefix if len(render_slots) <= per_sheet else f"{sheet_code_prefix}-{sheets_created}"
        box = sheet_mgr.add_sheet(
            sheet_title=f"COLUMN TYPICAL ELEVATIONS ({chunk[0]['type_id']} .. {chunk[-1]['type_id']})",
            sheet_code=code,
            scale_label=chunk[0]["scale_lbl"],
        )
        msp = sheet_mgr.msp
        usable_w = box["x_max"] - box["x_min"]
        col_slot_w = usable_w / per_sheet

        for idx, slot in enumerate(chunk):
            cols: List[ColumnData] = slot["cols"]
            v_scale = slot["v_scale"]
            h_scale = slot["h_scale"]
            cx = box["x_min"] + (idx + 0.56) * col_slot_w
            y_base = box["y_min"] + 260.0
            z_min = min(min(c.coord_i[2], c.coord_j[2]) for c in cols)
            z_max = max(max(c.coord_i[2], c.coord_j[2]) for c in cols)

            def zy(z_m: float) -> float:
                return y_base + (z_m - z_min) * v_scale

            msp.add_line((cx, y_base - 90.0), (cx, zy(z_max) + 120.0), dxfattribs={"layer": "S-GRID"})

            sec0 = cols[0].section
            w0 = (sec0.bf * 1000.0 if sec0 else 400.0) * h_scale
            if slot["is_base_part"]:
                msp.add_lwpolyline(
                    [(cx - w0 * 0.72, y_base), (cx + w0 * 0.72, y_base), (cx + w0 * 0.65, y_base + 24.0), (cx - w0 * 0.65, y_base + 24.0)],
                    close=True, dxfattribs={"layer": "S-STEEL-MAIN"},
                )

            # فاصله آزاد کافی بین نام مقطع سمت چپ ستون، خط اندازه قرمز (x_dim) و تراز (x_lvl)
            x_dim = cx - max(420.0, w0 * 0.5 + 310.0)
            x_lvl = x_dim - 155.0
            msp.add_line((x_lvl - 40.0, y_base), (cx + w0 * 0.8 + 150.0, y_base), dxfattribs={"layer": "S-GRID"})
            add_level_marker(msp, x_lvl, y_base, z_min, tag="T.O.F." if slot["is_base_part"] else "T.O.S.", scale=0.55)

            prev_sec_name = ""
            prev_w = w0
            for i, col in enumerate(cols):
                z1 = min(col.coord_i[2], col.coord_j[2])
                z2 = max(col.coord_i[2], col.coord_j[2])
                y1, y2 = zy(z1), zy(z2)
                h_story_cm = round((z2 - z1) * 100.0)

                sec = col.section
                d_mm = (sec.d * 1000.0) if sec else 400.0
                bf_mm = (sec.bf * 1000.0) if sec else 400.0
                tf_mm = (sec.tf * 1000.0) if sec else 20.0
                tw_mm = (sec.tw * 1000.0) if sec else 20.0
                w_vis = bf_mm * h_scale
                t_vis = max(7.0, tw_mm * h_scale)

                dy_st = y2 - y1
                has_splice = (i > 0 and col.section_name != prev_sec_name)
                if has_splice and dy_st > 40.0:
                    y_sp = y1 + min(1.30, (z2 - z1) * 0.35) * v_scale
                    y_tap = y_sp + min(0.45, (z2 - z1) * 0.14) * v_scale
                    for sx in (-1.0, 1.0):
                        msp.add_line((cx + sx * prev_w / 2.0, y1), (cx + sx * prev_w / 2.0, y_sp), dxfattribs={"layer": "S-STEEL-COL"})
                        msp.add_line((cx + sx * prev_w / 2.0, y_sp), (cx + sx * w_vis / 2.0, y_tap), dxfattribs={"layer": "S-STEEL-COL"})
                        msp.add_line((cx + sx * w_vis / 2.0, y_tap), (cx + sx * w_vis / 2.0, y2), dxfattribs={"layer": "S-STEEL-COL"})
                    msp.add_line((cx - prev_w / 2.0, y_sp), (cx + prev_w / 2.0, y_sp), dxfattribs={"layer": "S-STEEL-COL"})
                    msp.add_line((cx - w_vis / 2.0, y_tap), (cx + w_vis / 2.0, y_tap), dxfattribs={"layer": "S-STEEL-COL"})

                    r_sp = min(max(prev_w, w_vis) * 0.48, max(28.0, dy_st * 0.22))
                    ym_sp = (y_sp + y_tap) / 2.0
                    msp.add_circle((cx, ym_sp), radius=r_sp, dxfattribs={"layer": "S-WELD-DIM"})
                    det_tag = "Detail C2a" if abs(w_vis - prev_w) > 4.0 else "Detail C1"
                    add_leader_callout(msp, (cx + r_sp, ym_sp), (cx + max(prev_w, w_vis) / 2.0 + 48.0, ym_sp), 165.0, det_tag, text_h=20.0)
                    add_text(msp, "130", cx - prev_w / 2.0 - 24.0, (y1 + y_sp) / 2.0, 17.0, layer="S-TEXT-NOTE", rotation=90.0, center=True)
                else:
                    for sx in (-1.0, 1.0):
                        msp.add_line((cx + sx * w_vis / 2.0, y1), (cx + sx * w_vis / 2.0, y2), dxfattribs={"layer": "S-STEEL-COL"})
                        msp.add_line((cx + sx * (w_vis / 2.0 - t_vis), y1), (cx + sx * (w_vis / 2.0 - t_vis), y2), dxfattribs={"layer": "S-STEEL-COL"})

                slab_h = max(14.0, min(28.0, 0.15 * v_scale))
                slab_w = w_vis * 0.55 + 70.0
                msp.add_line((x_lvl - 25.0, y2), (cx + slab_w + 35.0, y2), dxfattribs={"layer": "S-GRID"})
                _draw_rect_poly(msp, cx - slab_w, y2 - slab_h, 2.0 * slab_w, slab_h, layer="S-HIDDEN")
                br_h = min(32.0, dy_st * 0.14)
                msp.add_line((cx - slab_w * 0.85, y2 - slab_h), (cx - w_vis / 2.0, y2 - slab_h - br_h), dxfattribs={"layer": "S-WELD-DIM"})
                msp.add_line((cx + slab_w * 0.85, y2 - slab_h), (cx + w_vis / 2.0, y2 - slab_h - br_h), dxfattribs={"layer": "S-WELD-DIM"})

                add_level_marker(msp, x_lvl, y2, z2, tag="T.O.S.", scale=0.52)
                add_linear_dim(msp, (x_dim, y1), (x_dim, y2), distance=0.0, angle=90.0, dimstyle="DIM_1_10", override_text=f"{h_story_cm}")

                ym_st = (y1 + dy_st * 0.72) if has_splice else (y1 + y2) / 2.0
                if (i == 0 or has_splice or i == len(cols) - 1) and dy_st >= 90.0:
                    tx_l = cx - w_vis / 2.0 - 16.0
                    msp.add_solid([(tx_l - 16, ym_st - 7), (tx_l - 6, ym_st + 5), (tx_l + 4, ym_st - 7)], dxfattribs={"layer": "S-PLATE", "color": 2})
                    add_text(msp, col.section_name, tx_l - 20.0, ym_st, 17.0, layer="S-TEXT-NOTE", align=TextEntityAlignment.MIDDLE_RIGHT)

                    iw_mm = max(10.0, bf_mm - 2.0 * tw_mm)
                    add_leader_callout(msp, (cx + w_vis / 2.0, ym_st + 18.0), (cx + w_vis / 2.0 + 40.0, ym_st + 18.0), 195.0, f"2PL {d_mm:.0f}x{tw_mm:.0f}", text_h=17.0)
                    add_leader_callout(msp, (cx + w_vis * 0.2, ym_st - 18.0), (cx + w_vis / 2.0 + 40.0, ym_st - 18.0), 195.0, f"2PL {iw_mm:.0f}x{tf_mm:.0f}", text_h=17.0, dot_head=True)

                prev_sec_name = col.section_name
                prev_w = w_vis

            part_sfx = f" — PART {slot['part_num']}/{slot['total_parts']}" if slot["total_parts"] > 1 else ""
            add_detail_title(
                msp,
                title=f'COLUMN TYPICAL "{slot["type_id"]}"{part_sfx}',
                scale_text=f"SC. {slot['scale_lbl']} (TRUE)",
                x_center=cx,
                y_line=box["y_min"] + 95.0,
                width=col_slot_w * 0.84,
                title_h=34.0,
                right_note=f"NO: {slot['count']}",
            )

    return sheets_created


# ==============================================================================
# ۴. شیت جزئیات وصله ستون‌ها (Detail C2 & Detail C2a با ایزومتریک ۳بعدی + جدول تیپ‌ها)
# ==============================================================================
def _iso(x: float, y: float, z: float, ox: float, oy: float) -> Tuple[float, float]:
    c30, s30 = 0.8660254, 0.5
    return ox + (x - y) * c30, oy + (x + y) * s30 + z


def _draw_iso_box_frustum(
    space, ox: float, oy: float, w_bot: float, w_top: float, z0: float, z1: float, layer: str = "S-STEEL-MAIN"
) -> None:
    hb, ht = w_bot / 2.0, w_top / 2.0
    pb = [_iso(*p, ox, oy) for p in [(-hb, -hb, z0), (hb, -hb, z0), (hb, hb, z0), (-hb, hb, z0)]]
    pt = [_iso(*p, ox, oy) for p in [(-ht, -ht, z1), (ht, -ht, z1), (ht, ht, z1), (-ht, ht, z1)]]
    space.add_lwpolyline(pb, close=True, dxfattribs={"layer": layer})
    space.add_lwpolyline(pt, close=True, dxfattribs={"layer": layer})
    for i in range(4):
        space.add_line(pb[i], pt[i], dxfattribs={"layer": layer})


def _build_column_splice_detail_sheet(
    sheet_mgr: A1SheetManager,
    col_stacks: List[Dict[str, Any]],
    sheet_code: str = "S-02C",
) -> int:
    box = sheet_mgr.add_sheet(
        sheet_title="COLUMN SPLICE DETAILS (C2 / C2a) & COLUMN SCHEDULE",
        sheet_code=sheet_code,
        scale_label="N.T.S",
    )
    msp = sheet_mgr.msp
    y_mid = box["y_max"] - 1450.0

    # Detail C2a: برش ۲بعدی شیب ۱:۶ + ایزومتریک ۳بعدی
    x_2d = box["x_min"] + 650.0
    wb, wt, t_w = 520.0, 380.0, 42.0
    h_bot, h_tap, h_top = 480.0, 420.0, 480.0

    for sx in (-1.0, 1.0):
        xb = x_2d + (sx * wb / 2.0 if sx < 0 else sx * wb / 2.0 - t_w)
        xt = x_2d + (sx * wt / 2.0 if sx < 0 else sx * wt / 2.0 - t_w)
        _draw_rect_poly(msp, xb, y_mid - h_bot, t_w, h_bot, layer="S-STEEL-MAIN")
        add_rect_hatch(msp, xb, y_mid - h_bot, t_w, h_bot, pattern="ANSI31", scale=12.0, layer="S-HATCH-STEEL", color=1)
        _draw_rect_poly(msp, xt, y_mid + h_tap, t_w, h_top, layer="S-STEEL-MAIN")
        add_rect_hatch(msp, xt, y_mid + h_tap, t_w, h_top, pattern="ANSI31", scale=12.0, layer="S-HATCH-STEEL", color=1)
        msp.add_lwpolyline([
            (x_2d + sx * wb / 2.0, y_mid),
            (x_2d + sx * wt / 2.0, y_mid + h_tap),
            (x_2d + sx * (wt / 2.0 - t_w), y_mid + h_tap),
            (x_2d + sx * (wb / 2.0 - t_w), y_mid),
        ], close=True, dxfattribs={"layer": "S-STEEL-MAIN"})

    msp.add_line((x_2d - wb / 2.0, y_mid), (x_2d + wb / 2.0, y_mid), dxfattribs={"layer": "S-WELD-DIM"})
    msp.add_line((x_2d - wt / 2.0, y_mid + h_tap), (x_2d + wt / 2.0, y_mid + h_tap), dxfattribs={"layer": "S-WELD-DIM"})

    sx0 = x_2d - wb / 2.0 - 170.0
    msp.add_lwpolyline([(sx0, y_mid), (sx0, y_mid + 360.0), (sx0 + 60.0, y_mid)], close=True, dxfattribs={"layer": "S-WELD-DIM"})
    add_text(msp, "6", sx0 - 35.0, y_mid + 180.0, 34.0, layer="S-TEXT-NOTE", center=True)
    add_text(msp, "1", sx0 + 30.0, y_mid + 395.0, 34.0, layer="S-TEXT-NOTE", center=True)
    add_bevel_weld_symbol(msp, (x_2d + wb / 2.0, y_mid), dir_x=1.0, dir_y=-1.0, scale=1.2)
    add_bevel_weld_symbol(msp, (x_2d + wt / 2.0, y_mid + h_tap), dir_x=1.0, dir_y=-1.0, scale=1.2)

    ox_iso1, oy_iso1 = x_2d + 1150.0, y_mid - 260.0
    _draw_iso_box_frustum(msp, ox_iso1, oy_iso1, 520.0, 520.0, 0.0, 440.0)
    _draw_iso_box_frustum(msp, ox_iso1, oy_iso1, 520.0, 380.0, 440.0, 820.0)
    _draw_iso_box_frustum(msp, ox_iso1, oy_iso1, 380.0, 380.0, 820.0, 1260.0)
    _draw_iso_box_frustum(msp, ox_iso1, oy_iso1, 300.0, 300.0, 1260.0, 1260.0)
    add_bevel_weld_symbol(msp, _iso(260.0, -260.0, 440.0, ox_iso1, oy_iso1), dir_x=1.0, dir_y=-1.0, scale=1.1)
    add_bevel_weld_symbol(msp, _iso(190.0, -190.0, 820.0, ox_iso1, oy_iso1), dir_x=1.0, dir_y=-1.0, scale=1.1)

    add_detail_title(
        msp, title="DETAIL C2a — TAPERED BOX COLUMN SPLICE (SLOPE 1:6)",
        scale_text="N.T.S", x_center=x_2d + 600.0, y_line=y_mid - 640.0, width=1850.0, title_h=44.0,
    )

    # Detail C2: وصله باکس با سخت‌کننده گوشه قرمز
    ox_iso2 = ox_iso1 + 1600.0
    _draw_iso_box_frustum(msp, ox_iso2, oy_iso1, 520.0, 520.0, 0.0, 440.0)
    _draw_iso_box_frustum(msp, ox_iso2, oy_iso1, 520.0, 380.0, 440.0, 820.0)
    _draw_iso_box_frustum(msp, ox_iso2, oy_iso1, 380.0, 380.0, 820.0, 1260.0)
    for sx, sy in [(-1, -1), (1, -1), (1, 1), (-1, 1)]:
        pts = [
            _iso(sx * 260.0, sy * 260.0, 440.0, ox_iso2, oy_iso1),
            _iso(sx * 315.0, sy * 315.0, 440.0, ox_iso2, oy_iso1),
            _iso(sx * 245.0, sy * 245.0, 820.0, ox_iso2, oy_iso1),
            _iso(sx * 245.0, sy * 245.0, 1200.0, ox_iso2, oy_iso1),
            _iso(sx * 190.0, sy * 190.0, 1200.0, ox_iso2, oy_iso1),
            _iso(sx * 190.0, sy * 190.0, 820.0, ox_iso2, oy_iso1),
        ]
        msp.add_lwpolyline(pts, close=True, dxfattribs={"layer": "S-WELD-DIM"})

    add_detail_title(
        msp, title="DETAIL C2 — REINFORCED BOX COLUMN SPLICE",
        scale_text="N.T.S", x_center=ox_iso2, y_line=y_mid - 640.0, width=1300.0, title_h=44.0,
    )

    # جدول کامل تیپ‌بندی ستون‌ها در نیمه پایین شیت
    if col_stacks:
        headers = ["COL TYPE", "QTY", "LABELS (SAMPLE)", "BASE SECTION", "TOP SECTION", "SPLICE / TRANSITION LEVELS"]
        col_widths = [750.0, 420.0, 1250.0, 1150.0, 1150.0, 2950.0]
        rows = [
            [
                ct["type_id"], ct["count"],
                ", ".join(ct["labels"][:4]) + ("..." if len(ct["labels"]) > 4 else ""),
                ct["base_section"], ct["top_section"], ct["splice_summary"],
            ]
            for ct in col_stacks[:24]
        ]
        draw_cad_table(
            msp, x0=box["x_min"], y_top=y_mid - 840.0,
            title="COLUMN SCHEDULE & SPLICE TRANSITIONS SUMMARY",
            headers=headers, rows=rows, col_widths=col_widths,
            row_h=72.0, hdr_h=100.0, title_h=88.0, text_h=26.0,
        )
    return 1


def _layout_sections_on_a1_sheets(
    sheet_mgr: A1SheetManager,
    secs: List[SectionGeometry],
    is_column: bool,
    title_prefix: str,
    sheet_code_prefix: str,
    snap: Optional[StructuralModelSnapshot] = None,
    cols_per_row: int = 7,
    rows_per_sheet: int = 3,
) -> int:
    per_sheet = cols_per_row * rows_per_sheet
    sheets_created = 0
    for start in range(0, len(secs), per_sheet):
        chunk = secs[start : start + per_sheet]
        sheets_created += 1
        code = sheet_code_prefix if len(secs) <= per_sheet else f"{sheet_code_prefix}-{sheets_created}"
        box = sheet_mgr.add_sheet(
            sheet_title=f"{title_prefix} ({start + 1}..{start + len(chunk)})",
            sheet_code=code,
            scale_label="1:10",
        )
        usable_w = box["x_max"] - box["x_min"]
        usable_h = box["y_max"] - box["y_min"]
        cell_w = usable_w / cols_per_row
        cell_h = usable_h / rows_per_sheet

        for idx, sec in enumerate(chunk):
            r = idx // cols_per_row
            c = idx % cols_per_row
            cx = box["x_min"] + (c + 0.42) * cell_w
            cy = box["y_max"] - (r + 0.46) * cell_h
            draw_single_section_detail(sheet_mgr.msp, sec, cx, cy, is_column=is_column, dimstyle="DIM_1_10", snap=snap)
    return sheets_created