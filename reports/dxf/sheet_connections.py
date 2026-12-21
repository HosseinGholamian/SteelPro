# -*- coding: utf-8 -*-
"""
reports/dxf/sheet_connections.py
تولید شیت‌های اجرایی دیتیل اتصالات گیردار و چشمه اتصال ستون (مشابه شیت‌های مرجع مشاور):
  ۱. شیت اختصاصی برای هر خانواده اتصال (RBS / TREE_SPLICE / BFP / WFP):
       ایزومتریک ۳بعدی + پلان TOP VIEW + نمای جانبی SIDE VIEW + جدول RIGID CONNECTIONS SCHEDULE
  ۲. شیت چشمه اتصال ستون‌ها (Panel Zone & Continuity Plates):
       دیتیل دیافراگم داخلی BOX (همراه با سوراخ تخلیه آب Ø40) و ورق مضاعف/پیوستگی H + جدول گره‌ها
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Tuple

from core.models import StructuralModelSnapshot
from design.panel_zone import JointPanelZoneResult
from grouping.typifier import ConnectionTypeGroup, TypificationSummary
from reports.dxf.cad_standards import (
    A1SheetManager,
    add_bevel_weld_symbol,
    add_detail_title,
    add_fillet_weld_symbol,
    add_leader_callout,
    add_linear_dim,
    add_rect_hatch,
    draw_cad_table,
)
from reports.dxf.iso_engine import draw_iso_beam_connection


def _draw_rect(space, x: float, y: float, w: float, h: float, layer: str = "S-STEEL-MAIN") -> None:
    space.add_lwpolyline([(x, y), (x + w, y), (x + w, y + h), (x, y + h)], close=True, dxfattribs={"layer": layer})


def _draw_2d_plan_and_elev(
    space,
    conn_type: str,
    x0: float,
    y_plan: float,
    y_elev: float,
    col_family: str = "BOX",
    bfp_web_cols: int = 1,
) -> None:
    """ترسیم پلان (TOP VIEW) و نمای جانبی (SIDE VIEW) استاندارد با ابعاد پارامتریک."""
    cw, cd, ct = 520.0, 520.0, 35.0
    bd, bbf, btf = 520.0, 260.0, 22.0
    blen = 1550.0

    # --- پلان اتصال (TOP VIEW) ---
    if col_family == "BOX":
        _draw_rect(space, x0, y_plan - cd / 2.0, cw, cd, layer="S-STEEL-COL")
        _draw_rect(space, x0 + ct, y_plan - cd / 2.0 + ct, cw - 2 * ct, cd - 2 * ct, layer="S-STEEL-COL")
        add_rect_hatch(space, x0, y_plan - cd / 2.0, ct, cd, pattern="ANSI31", scale=12.0, layer="S-HATCH-STEEL", color=1)
        add_rect_hatch(space, x0 + cw - ct, y_plan - cd / 2.0, ct, cd, pattern="ANSI31", scale=12.0, layer="S-HATCH-STEEL", color=1)
        space.add_circle((x0 + cw / 2.0, y_plan), radius=35.0, dxfattribs={"layer": "S-WELD-DIM"})
    else:
        _draw_rect(space, x0, y_plan - cd / 2.0, ct, cd, layer="S-STEEL-COL")
        _draw_rect(space, x0 + cw - ct, y_plan - cd / 2.0, ct, cd, layer="S-STEEL-COL")
        _draw_rect(space, x0 + ct, y_plan - ct / 2.0, cw - 2 * ct, ct, layer="S-STEEL-COL")

    space.add_line((x0 - 100.0, y_plan), (x0 + cw + blen + 100.0, y_plan), dxfattribs={"layer": "S-GRID"})

    bx0 = x0 + cw
    if conn_type == "RBS":
        a, b, c = 180.0, 420.0, 58.0
        pts_top = [(bx0, y_plan + bbf / 2.0), (bx0 + a, y_plan + bbf / 2.0)]
        for i in range(1, 10):
            t = i / 10.0
            pts_top.append((bx0 + a + t * b, y_plan + bbf / 2.0 - c * math.sin(math.pi * t)))
        pts_top.extend([(bx0 + a + b, y_plan + bbf / 2.0), (bx0 + blen, y_plan + bbf / 2.0)])
        pts_bot = [(x, 2.0 * y_plan - y) for (x, y) in reversed(pts_top)]
        space.add_lwpolyline(pts_top + pts_bot, close=True, dxfattribs={"layer": "S-STEEL-MAIN"})

        add_linear_dim(space, (bx0, y_plan + bbf / 2.0), (bx0 + a, y_plan + bbf / 2.0), distance=95.0, angle=0.0, dimstyle="DIM_1_10", override_text="a")
        add_linear_dim(space, (bx0 + a, y_plan + bbf / 2.0), (bx0 + a + b, y_plan + bbf / 2.0), distance=95.0, angle=0.0, dimstyle="DIM_1_10", override_text="b")
        add_leader_callout(space, (bx0 + a + b / 2.0, y_plan + bbf / 2.0 - c), (bx0 + a + b / 2.0 + 90.0, y_plan + bbf / 2.0 + 185.0), 180.0, "c , R (See Table)", text_h=24.0)
    else:
        _draw_rect(space, bx0, y_plan - bbf / 2.0, blen, bbf, layer="S-STEEL-MAIN")
        if conn_type == "TREE_SPLICE":
            xs, lsp = bx0 + 680.0, 520.0
            _draw_rect(space, xs - lsp / 2.0, y_plan - bbf / 2.0 - 10.0, lsp, bbf + 20.0, layer="S-PLATE")
            space.add_line((xs, y_plan - bbf / 2.0 - 20.0), (xs, y_plan + bbf / 2.0 + 20.0), dxfattribs={"layer": "S-WELD-DIM"})
            for dx in (-180.0, -90.0, 90.0, 180.0):
                for dy in (-bbf * 0.28, bbf * 0.28):
                    space.add_blockref("BLK_BOLT", (xs + dx, y_plan + dy), dxfattribs={"xscale": 28.0, "yscale": 28.0, "layer": "S-BOLT"})
            add_linear_dim(space, (bx0, y_plan + bbf / 2.0), (xs, y_plan + bbf / 2.0), distance=140.0, angle=0.0, dimstyle="DIM_1_10", override_text="L_stub")
            add_linear_dim(space, (xs - lsp / 2.0, y_plan + bbf / 2.0), (xs + lsp / 2.0, y_plan + bbf / 2.0), distance=75.0, angle=0.0, dimstyle="DIM_1_10", override_text="L_splice")
        elif conn_type == "BFP":
            lp = 620.0
            _draw_rect(space, bx0, y_plan - bbf / 2.0 - 10.0, lp, bbf + 20.0, layer="S-PLATE")
            for dx in (110.0, 250.0, 390.0, 530.0):
                for dy in (-bbf * 0.28, bbf * 0.28):
                    space.add_blockref("BLK_BOLT", (bx0 + dx, y_plan + dy), dxfattribs={"xscale": 28.0, "yscale": 28.0, "layer": "S-BOLT"})
            add_linear_dim(space, (bx0, y_plan + bbf / 2.0), (bx0 + lp, y_plan + bbf / 2.0), distance=95.0, angle=0.0, dimstyle="DIM_1_10", override_text="L_plate")
        else:  # WFP
            lp = 620.0
            b1, b2 = bbf * 0.65, bbf * 0.95
            space.add_lwpolyline(
                [(bx0, y_plan - b2 / 2.0), (bx0 + 160.0, y_plan - b1 / 2.0), (bx0 + lp, y_plan - b1 / 2.0),
                 (bx0 + lp, y_plan + b1 / 2.0), (bx0 + 160.0, y_plan + b1 / 2.0), (bx0, y_plan + b2 / 2.0)],
                close=True, dxfattribs={"layer": "S-PLATE"},
            )
            add_linear_dim(space, (bx0, y_plan + b2 / 2.0), (bx0 + lp, y_plan + b2 / 2.0), distance=95.0, angle=0.0, dimstyle="DIM_1_10", override_text="L_final")

    add_leader_callout(space, (x0 + cw / 2.0, y_plan + cd / 2.0 - ct), (x0 - 80.0, y_plan + cd / 2.0 + 120.0), -220.0, "CONTINUITY PLATE", text_h=24.0)
    add_detail_title(space, "TOP VIEW (PLAN)", "Sc. 1:10", x0 + (cw + blen) * 0.45, y_plan - cd / 2.0 - 150.0, 700.0, title_h=34.0)

    # --- نمای جانبی اتصال (SIDE VIEW / ELEVATION) ---
    col_h = 1180.0
    _draw_rect(space, x0, y_elev - col_h / 2.0, cw, col_h, layer="S-STEEL-COL")
    space.add_line((x0 + ct, y_elev - col_h / 2.0), (x0 + ct, y_elev + col_h / 2.0), dxfattribs={"layer": "S-HIDDEN"})
    space.add_line((x0 + cw - ct, y_elev - col_h / 2.0), (x0 + cw - ct, y_elev + col_h / 2.0), dxfattribs={"layer": "S-HIDDEN"})
    _draw_rect(space, x0 + ct, y_elev + bd / 2.0 - btf, cw - 2 * ct, btf, layer="S-PLATE")
    _draw_rect(space, x0 + ct, y_elev - bd / 2.0, cw - 2 * ct, btf, layer="S-PLATE")

    _draw_rect(space, bx0, y_elev - bd / 2.0, blen, bd, layer="S-STEEL-MAIN")
    _draw_rect(space, bx0, y_elev + bd / 2.0 - btf, blen, btf, layer="S-STEEL-MAIN")
    _draw_rect(space, bx0, y_elev - bd / 2.0, blen, btf, layer="S-STEEL-MAIN")
    add_bevel_weld_symbol(space, (bx0, y_elev + bd / 2.0), dir_x=1.0, dir_y=1.0, scale=0.95)
    add_bevel_weld_symbol(space, (bx0, y_elev - bd / 2.0), dir_x=1.0, dir_y=-1.0, scale=0.95)

    if conn_type == "TREE_SPLICE":
        xs, lsp = bx0 + 680.0, 520.0
        _draw_rect(space, xs - lsp / 2.0, y_elev + bd / 2.0, lsp, 24.0, layer="S-PLATE")
        _draw_rect(space, xs - lsp / 2.0, y_elev + bd / 2.0 - btf - 20.0, lsp, 20.0, layer="S-PLATE")
        _draw_rect(space, xs - lsp / 2.0, y_elev - bd / 2.0 - 24.0, lsp, 24.0, layer="S-PLATE")
        _draw_rect(space, xs - lsp / 2.0, y_elev - bd / 2.0 + btf, lsp, 20.0, layer="S-PLATE")
        _draw_rect(space, xs - 160.0, y_elev - bd * 0.34, 320.0, bd * 0.68, layer="S-STEEL-SEC")
        for dx in (-110.0, -50.0, 50.0, 110.0):
            for dy in (-110.0, -37.0, 37.0, 110.0):
                space.add_blockref("BLK_BOLT", (xs + dx, y_elev + dy), dxfattribs={"xscale": 24.0, "yscale": 24.0, "layer": "S-BOLT"})
        # سوراخ‌های دسترسی جوشکاری دستک به ستون (بند ۱۰-۳-۲-۱۱-۵ — شکل ۱۰-۳-۲-۱)
        for _sy in (1.0, -1.0):
            _yi = y_elev + _sy * (bd / 2.0 - btf)
            _pts_wah = [(bx0, _yi), (bx0 + 24.0, _yi), (bx0 + 62.0, _yi - _sy * 26.0), (bx0 + 52.0, _yi - _sy * 36.0), (bx0, _yi - _sy * 36.0)]
            space.add_lwpolyline(_pts_wah, close=True, dxfattribs={"layer": "S-WELD-DIM"})
        add_leader_callout(space, (bx0 + 42.0, y_elev + bd / 2.0 - btf - 20.0), (bx0 + 170.0, y_elev + bd / 2.0 + 165.0), 320.0, "WELD ACCESS HOLE (10-3-2-11-5)", text_h=20.0)
        add_linear_dim(space, (bx0, y_elev - bd / 2.0 - 24.0), (xs, y_elev - bd / 2.0 - 24.0), distance=-120.0, angle=0.0, dimstyle="DIM_1_10", override_text="L_stub")
    elif conn_type in ("BFP", "WFP"):
        lp = 620.0
        _draw_rect(space, bx0, y_elev + bd / 2.0, lp, 24.0, layer="S-PLATE")
        _draw_rect(space, bx0, y_elev - bd / 2.0 - 24.0, lp, 24.0, layer="S-PLATE")
        wb_vis_w = 185.0 if (conn_type == "BFP" and bfp_web_cols >= 2) else 140.0
        _draw_rect(space, bx0, y_elev - bd * 0.36, wb_vis_w, bd * 0.72, layer="S-STEEL-SEC")
        if conn_type == "BFP":
            xs_b_vis = (bx0 + 70.0, bx0 + 135.0) if bfp_web_cols >= 2 else (bx0 + 80.0,)
            for dx_b in xs_b_vis:
                for dy in (-125.0, -62.0, 0.0, 62.0, 125.0):
                    space.add_blockref("BLK_BOLT", (dx_b, y_elev + dy), dxfattribs={"xscale": 22.0, "yscale": 22.0, "layer": "S-BOLT"})
        else:
            add_fillet_weld_symbol(space, (bx0 + lp * 0.5, y_elev + bd / 2.0), dir_x=1.0, dir_y=1.0, aw_mm=10.0, scale=0.85)
    else:  # RBS
        _draw_rect(space, bx0, y_elev - bd * 0.31, 145.0, bd * 0.62, layer="S-STEEL-SEC")
        for dy in (-100.0, -34.0, 34.0, 100.0):
            space.add_blockref("BLK_BOLT", (bx0 + 85.0, y_elev + dy), dxfattribs={"xscale": 24.0, "yscale": 24.0, "layer": "S-BOLT"})
        # سوراخ‌های دسترسی جوشکاری بال به ستون (بند ۱۰-۲-۹-۱-۴ — شکل ۱۰-۲-۹-۷)
        for _sy in (1.0, -1.0):
            _yi = y_elev + _sy * (bd / 2.0 - btf)
            _pts_wah = [(bx0, _yi), (bx0 + 18.0, _yi), (bx0 + 48.0, _yi - _sy * 22.0), (bx0 + 38.0, _yi - _sy * 32.0), (bx0, _yi - _sy * 32.0)]
            space.add_lwpolyline(_pts_wah, close=True, dxfattribs={"layer": "S-WELD-DIM"})
        add_leader_callout(space, (bx0 + 35.0, y_elev + bd / 2.0 - btf - 18.0), (bx0 + 165.0, y_elev + bd / 2.0 + 165.0), 320.0, "WELD ACCESS HOLE (10-2-9-1-4)", text_h=20.0)

    add_detail_title(space, "SIDE VIEW (ELEVATION)", "Sc. 1:10", x0 + (cw + blen) * 0.45, y_elev - col_h / 2.0 - 140.0, 740.0, title_h=34.0)


def build_connection_detail_sheets(
    sheet_mgr: A1SheetManager,
    typ_summary: TypificationSummary,
    snap: Optional[StructuralModelSnapshot] = None,
    sheet_code_prefix: str = "S-05",
) -> int:
    """تولید شیت(های) دیتیل اتصالات گیردار به تفکیک خانواده اتصال (ایزومتریک + ۲بعدی + جدول Schedule)."""
    if not typ_summary or not typ_summary.types:
        return 0

    col_family = "BOX"
    if snap and snap.columns:
        fams = [c.section.shape_family for c in snap.columns.values() if c.section and c.section.is_valid_geometry]
        if fams and fams.count("I") > fams.count("BOX"):
            col_family = "I"

    by_conn: Dict[str, List[ConnectionTypeGroup]] = {}
    for grp in typ_summary.types:
        if grp.design_result is not None:
            by_conn.setdefault(grp.conn_type, []).append(grp)

    sheets_created = 0
    rows_per_sheet = 34

    for ctype, grp_list in by_conn.items():
        headers, col_widths, all_rows = _build_schedule_rows_for_conn_type(ctype, grp_list)

        for page_idx, start in enumerate(range(0, len(all_rows), rows_per_sheet), start=1):
            chunk_rows = all_rows[start : start + rows_per_sheet]
            sheets_created += 1
            code = f"{sheet_code_prefix}-{sheets_created:02d}"
            box = sheet_mgr.add_sheet(
                sheet_title=f"{ctype} RIGID CONNECTION DETAILS & SCHEDULE (P.{page_idx})",
                sheet_code=code,
                scale_label="1:10 / N.T.S",
            )
            msp = sheet_mgr.msp

            x_left_origin = box["x_min"] + 420.0
            draw_iso_beam_connection(
                msp,
                ox=x_left_origin + 680.0,
                oy=box["y_max"] - 1150.0,
                conn_type=ctype,
                col_family=col_family,
                bfp_web_cols=max((int((g.design_result.web_connection or {}).get("bolt_cols", 1) or 1) for g in grp_list), default=1) if ctype == "BFP" else 1,
            )
            add_detail_title(
                msp,
                title=f"BEAM RIGID CONNECTION TO COLUMN ({ctype})",
                scale_text="SC. N.T.S (3D ISOMETRIC)",
                x_center=x_left_origin + 950.0,
                y_line=box["y_max"] - 2160.0,
                width=1650.0,
                title_h=40.0,
            )
            _draw_2d_plan_and_elev(
                msp, conn_type=ctype,
                x0=x_left_origin,
                y_plan=box["y_max"] - 2920.0,
                y_elev=box["y_min"] + 780.0,
                col_family=col_family,
            )

            x_sep = box["x_min"] + 2860.0
            msp.add_line((x_sep, box["full_y_min"]), (x_sep, box["y_max"]), dxfattribs={"layer": "S-WELD-DIM"})

            draw_cad_table(
                msp,
                x0=x_sep + 180.0,
                y_top=box["y_max"],
                title=f"RIGID CONNECTIONS SCHEDULE — {ctype} ({len(grp_list)} TYPES)",
                headers=headers,
                rows=chunk_rows,
                col_widths=col_widths,
                row_h=95.0,
                hdr_h=145.0,
                title_h=115.0,
                text_h=28.0,
            )

    return sheets_created


def _nat_sec_key(sec: str):
    import re
    s = (sec or "").upper().strip()
    fam = 0 if s.startswith("IPE") else (1 if s.startswith(("IPB", "HEB", "HEA")) else (2 if s.startswith("J") else (3 if s.startswith("PG") else 4)))
    return (fam, tuple((0, int(p)) if p.isdigit() else (1, p) for p in re.split(r"(\d+)", s) if p))


def _build_schedule_rows_for_conn_type(
    ctype: str, grp_list: List[ConnectionTypeGroup]
) -> Tuple[List[str], List[float], List[List[Any]]]:
    grp_list = sorted(grp_list, key=lambda g: (_nat_sec_key(g.beam_section), g.type_id))
    rows: List[List[Any]] = []

    if ctype == "RBS":
        headers = ["TYPE ID", "BEAM SEC", "QTY", "a(mm)", "b(mm)", "c(mm)", "R(mm)", "sh(mm)", "WEB PL", "WEB BOLTS", "WELD", "ACCESS HOLE"]
        widths = [480, 560, 250, 310, 310, 290, 360, 340, 480, 480, 380, 560]
        for g in grp_list:
            r = g.design_result
            gm, wb = r.geometry, r.web_connection
            rows.append([
                g.type_id, g.beam_section, g.member_count,
                f"{gm.get('a_mm', 0):.0f}", f"{gm.get('b_mm', 0):.0f}", f"{gm.get('c_mm', 0):.0f}",
                f"{gm.get('R_mm', 0):.0f}", f"{gm.get('sh_mm', 0):.0f}",
                f"PL{wb.get('plate_height_mm', 0):.0f}x{wb.get('plate_thickness_mm', 0):.0f}",
                f"{wb.get('bolt_count', 0)}x{wb.get('bolt_type', '')}",
                "CJP" if wb.get("web_mode") == "CJP_WELDED_WEB" else f"2x{wb.get('weld_aw_mm', 0):.0f}",
                (lambda _w: f"{_w.get('l_mm',0):.0f}x{_w.get('h_mm',0):.0f} R{_w.get('R_mm',10):.0f}" if _w.get("required") else "-")(gm.get("weld_access_hole") or {}),
            ])

    elif ctype == "TREE_SPLICE":
        headers = ["TYPE ID", "BEAM SEC", "QTY", "STUB(cm)", "L_SP(mm)", "OUT/IN PL", "STEEL", "FL BOLTS/S", "WEB PL", "WEB BOLTS/S", "ACCESS HOLE"]
        widths = [480, 540, 250, 370, 390, 460, 340, 460, 440, 490, 580]
        for g in grp_list:
            r = g.design_result
            fl, wb = r.flange_connection, r.web_connection
            st_lbl = "ST52" if "ST52" in str(fl.get("plate_steel", "")) else "ST37"
            rows.append([
                g.type_id, g.beam_section, g.member_count,
                f"{fl.get('stub_length_cm', 0):.0f}",
                f"{fl.get('plate_total_length_mm', 0):.0f}",
                f"t={fl.get('tp_top_mm', 0):.0f}/{fl.get('tp_bottom_mm', 0):.0f}",
                st_lbl,
                f"{fl.get('n_bolts_per_side', 0)}x{fl.get('bolt_type', '')}",
                f"2xPL{wb.get('splice_plate_thickness_mm', 0):.0f}",
                f"{wb.get('bolt_rows_per_side', 0)}x{wb.get('bolt_cols_per_side', 0)} {wb.get('bolt_type', '')}",
                (lambda _w: f"{_w.get('l_mm',0):.0f}x{_w.get('h_mm',0):.0f} R{_w.get('R_mm',10):.0f}" if _w.get("required") else "-")((r.geometry or {}).get("weld_access_hole") or {}),
            ])

    elif ctype == "BFP":
        headers = ["TYPE ID", "BEAM SEC", "QTY", "FL PL t", "FL PL L", "sh(mm)", "FL BOLTS", "WEB PL", "WEB BOLTS", "WELD(mm)"]
        widths = [540, 640, 300, 420, 450, 420, 560, 560, 500, 410]
        for g in grp_list:
            r = g.design_result
            fl, wb = r.flange_connection, r.web_connection
            rows.append([
                g.type_id, g.beam_section, g.member_count,
                f"{fl.get('plate_thickness_mm', 0):.0f}",
                f"{fl.get('plate_length_mm', 0):.0f}",
                f"{fl.get('sh_mm', 0):.0f}",
                f"{fl.get('total_bolt_count', 0)}x{fl.get('bolt_type', '')}",
                f"PL{wb.get('plate_height_mm', 0):.0f}x{wb.get('plate_width_mm', 0):.0f}x{wb.get('plate_thickness_mm', 0):.0f}",
                f"{wb.get('bolt_rows', wb.get('bolt_count', 0))}x{wb.get('bolt_cols', 1)} {wb.get('bolt_type', '')}",
                f"2x{wb.get('weld_aw_mm', 0):.0f}",
            ])

    else:  # WFP
        headers = ["TYPE ID", "BEAM SEC", "QTY", "TOP PL", "BOT PL", "L=sh(mm)", "WELD A/B", "WEB ANGLE", "L_ANG(mm)"]
        widths = [540, 640, 310, 640, 640, 450, 480, 640, 460]
        for g in grp_list:
            r = g.design_result
            pt = r.flange_connection.get("plate_top", {})
            pb = r.flange_connection.get("plate_bottom", {})
            wb = r.web_connection
            rows.append([
                g.type_id, g.beam_section, g.member_count,
                f"t={pt.get('t_mm', 0):.0f} b={pt.get('b1_mm', 0):.0f}/{pt.get('b2_mm', 0):.0f}",
                f"t={pb.get('t_mm', 0):.0f} b={pb.get('b3_mm', 0):.0f}",
                f"{pt.get('L_final_mm', 0):.0f}",
                f"{pt.get('weld_aw_mm', 0):.0f}/{pb.get('weld_aw_mm', 0):.0f}",
                f"2{wb.get('selected_profile', '')}",
                f"{wb.get('length_mm', 0):.0f}",
            ])

    return headers, widths, rows


def build_panel_zone_detail_sheet(
    sheet_mgr: A1SheetManager,
    pz_results: List[JointPanelZoneResult],
    sheet_code: str = "S-06",
) -> int:
    """تولید شیت اجرایی چشمه اتصال ستون (دیتیل BOX + دیتیل H + جدول گره‌های نیازمند تقویت)."""
    reinforced = [
        j for j in pz_results
        if j.max_t_continuity_mm > 0 or j.max_t_doubler_x_mm > 0 or j.max_t_doubler_y_mm > 0
    ]
    if not reinforced:
        return 0

    box = sheet_mgr.add_sheet(
        sheet_title="COLUMN PANEL ZONE & CONTINUITY PLATE DETAILS",
        sheet_code=sheet_code,
        scale_label="1:10 / N.T.S",
    )
    msp = sheet_mgr.msp

    x0 = box["x_min"] + 450.0
    y_top = box["y_max"] - 900.0
    w_box, t_box = 700.0, 45.0
    _draw_rect(msp, x0, y_top - w_box / 2.0, w_box, w_box, layer="S-STEEL-COL")
    _draw_rect(msp, x0 + t_box, y_top - w_box / 2.0 + t_box, w_box - 2 * t_box, w_box - 2 * t_box, layer="S-STEEL-COL")
    add_rect_hatch(msp, x0 + t_box + 8.0, y_top - w_box / 2.0 + t_box + 8.0, w_box - 2 * t_box - 16.0, w_box - 2 * t_box - 16.0, pattern="ANSI31", scale=25.0, layer="S-HATCH", color=8)
    has_cft_pz = any(bool(j.to_dict().get("is_cft", False)) for j in reinforced)
    max_pour_mm = max((float(j.to_dict().get("cft_pour_hole_diam_mm", 0.0) or 0.0) for j in reinforced), default=0.0)
    if has_cft_pz:
        d_p_lbl = int(round(max_pour_mm)) if max_pour_mm >= 100.0 else 200
        msp.add_circle((x0 + w_box / 2.0, y_top), radius=125.0, dxfattribs={"layer": "S-WELD-DIM"})
        for _sx in (-1.0, 1.0):
            for _sy in (-1.0, 1.0):
                msp.add_circle((x0 + w_box / 2.0 + _sx * (w_box / 2.0 - t_box - 70.0), y_top + _sy * (w_box / 2.0 - t_box - 70.0)), radius=24.0, dxfattribs={"layer": "S-BOLT"})
        add_leader_callout(msp, (x0 + w_box / 2.0 + 90.0, y_top + 85.0), (x0 + w_box + 80.0, y_top + 220.0), 540.0, f"CFT POURING HOLE D={d_p_lbl}mm (10-3-5-7-4)", text_h=26.0)
        add_leader_callout(msp, (x0 + w_box - t_box - 70.0, y_top + w_box / 2.0 - t_box - 70.0), (x0 + w_box + 80.0, y_top + 60.0), 540.0, "4x CORNER AIR-VENT HOLES D=25mm", text_h=26.0)
        add_leader_callout(msp, (x0 + w_box - t_box, y_top - 80.0), (x0 + w_box + 80.0, y_top - 100.0), 540.0, "CFT INT. DIAPHRAGM tcp>=tbf (3xCJP+1xESW)", text_h=25.0)
        add_leader_callout(msp, (x0 + w_box, y_top - 240.0), (x0 + w_box + 80.0, y_top - 260.0), 540.0, "CONCRETE CORE SHEAR Vnc (10-2-8-10-4-P)", text_h=24.0)
        add_detail_title(msp, "CFT / BOX — PERFORATED DIAPHRAGM", "Sc. 1:10", x0 + w_box * 0.65, y_top - w_box / 2.0 - 160.0, 1200.0, title_h=34.0)
    else:
        msp.add_circle((x0 + w_box / 2.0, y_top), radius=55.0, dxfattribs={"layer": "S-WELD-DIM"})
        add_leader_callout(msp, (x0 + w_box / 2.0 + 40.0, y_top + 35.0), (x0 + w_box + 80.0, y_top + 180.0), 420.0, "DRAIN / ACCESS HOLE D=40mm", text_h=28.0)
        add_leader_callout(msp, (x0 + w_box - t_box, y_top - 40.0), (x0 + w_box + 80.0, y_top - 40.0), 420.0, "INTERNAL DIAPHRAGM (3xCJP + 1xESW)", text_h=28.0)
        add_leader_callout(msp, (x0 + w_box, y_top - 220.0), (x0 + w_box + 80.0, y_top - 220.0), 420.0, "THICKER BOX WALL AT PANEL ZONE", text_h=26.0)
        add_detail_title(msp, "BOX COLUMN — INTERNAL DIAPHRAGM", "Sc. 1:10", x0 + w_box * 0.65, y_top - w_box / 2.0 - 160.0, 1100.0, title_h=36.0)

    y_bot = box["y_min"] + 950.0
    _draw_rect(msp, x0, y_bot + w_box / 2.0 - 45.0, w_box, 45.0, layer="S-STEEL-COL")
    _draw_rect(msp, x0, y_bot - w_box / 2.0, w_box, 45.0, layer="S-STEEL-COL")
    _draw_rect(msp, x0 + w_box / 2.0 - 20.0, y_bot - w_box / 2.0 + 45.0, 40.0, w_box - 90.0, layer="S-STEEL-COL")
    _draw_rect(msp, x0 + w_box / 2.0 + 20.0, y_bot - w_box / 2.0 + 55.0, 26.0, w_box - 110.0, layer="S-PLATE")
    _draw_rect(msp, x0 + w_box / 2.0 - 46.0, y_bot - w_box / 2.0 + 55.0, 26.0, w_box - 110.0, layer="S-PLATE")
    add_leader_callout(msp, (x0 + w_box / 2.0 + 46.0, y_bot + 80.0), (x0 + w_box + 80.0, y_bot + 160.0), 420.0, "WEB DOUBLER PLATE (CJP TO FLANGES)", text_h=28.0)
    add_leader_callout(msp, (x0 + w_box * 0.78, y_bot - 40.0), (x0 + w_box + 80.0, y_bot - 80.0), 420.0, "CONTINUITY PLATE (BOTH SIDES)", text_h=28.0)
    add_detail_title(msp, "H-COLUMN — DOUBLER & CONTINUITY PL.", "Sc. 1:10", x0 + w_box * 0.65, y_bot - w_box / 2.0 - 160.0, 1100.0, title_h=36.0)

    x_sep = box["x_min"] + 2500.0
    msp.add_line((x_sep, box["full_y_min"]), (x_sep, box["y_max"]), dxfattribs={"layer": "S-WELD-DIM"})

    grouped: Dict[tuple, int] = {}
    for j in reinforced:
        d = j.to_dict()
        dp_txt = (
            f"Wall:{d['box_pz_wall_X_mm']:.0f}/{d['box_pz_wall_Y_mm']:.0f}"
            if (d.get("doubler_mode_X") == "BOX_THICKER_WALL" or d.get("doubler_mode_Y") == "BOX_THICKER_WALL")
            else f"DP:{d['t_doubler_each_X_mm']:.0f}/{d['t_doubler_each_Y_mm']:.0f}"
        )
        cmode_i = d.get("continuity_mode", "NONE")
        d_pr_i = float(d.get("cft_pour_hole_diam_mm", 0.0) or 0.0)
        if d["t_continuity_max_mm"] > 0:
            cp_txt = f"2x PL{d['t_continuity_max_mm']:.0f} (D{d_pr_i:.0f})" if (cmode_i == "CFT_PERFORATED_DIAPHRAGM" and d_pr_i > 0) else f"2x PL{d['t_continuity_max_mm']:.0f}"
        else:
            cp_txt = "-"
        type_txt = "CFT Perf.Diaph" if cmode_i == "CFT_PERFORATED_DIAPHRAGM" else ("Int. Diaph." if cmode_i == "INTERNAL_DIAPHRAGM" else "Cont. PL")
        key = (j.story, j.bottom_col_section, dp_txt, cp_txt, type_txt)
        grouped[key] = grouped.get(key, 0) + 1

    rows = [
        [st, sec, qty, dp, cp, type_txt]
        for (st, sec, dp, cp, type_txt), qty in sorted(grouped.items(), key=lambda kv: (-kv[1], kv[0][0]))[:36]
    ]
    draw_cad_table(
        msp,
        x0=x_sep + 180.0,
        y_top=box["y_max"],
        title=f"PANEL ZONE & CONTINUITY SCHEDULE ({len(reinforced)} REINFORCED JOINTS)",
        headers=["STORY", "COLUMN SEC", "JOINTS", "PANEL ZONE (mm)", "CONT. PLATE", "TYPE"],
        rows=rows,
        col_widths=[950, 1050, 450, 980, 720, 750],
        row_h=92.0, hdr_h=130.0, title_h=110.0, text_h=28.0,
    )
    return 1