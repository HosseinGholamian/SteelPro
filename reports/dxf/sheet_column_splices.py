# -*- coding: utf-8 -*-
"""
reports/dxf/sheet_column_splices.py
تولید شیت‌های اجرایی استاندارد A1 اتوکد برای وصله ستون‌ها (شیت‌های S-11A, S-11B — واحد mm، مقیاس ۱:۱۰).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, List, Tuple

from core.logger import debug_step, get_logger
from reports.dxf.cad_standards import (
    A1SheetManager,
    add_detail_title,
    add_fillet_weld_symbol,
    add_leader_callout,
    add_linear_dim,
    add_rect_hatch,
    create_standard_dxf_doc,
    draw_cad_table,
)


def _rect(msp: Any, x: float, y: float, w: float, h: float, layer: str = "S-PLATE") -> None:
    msp.add_lwpolyline([(x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y)], dxfattribs={"layer": layer})


def _draw_one_splice_detail(msp: Any, grp: Any, cx: float, cy_elev: float, cy_sec: float) -> None:
    r = grp.design_result
    db = max(180.0, float(r.d_bot_mm))
    dt = max(150.0, float(r.d_top_mm))
    bfb = max(160.0, float(r.bf_bot_mm))
    bft = max(140.0, float(r.bf_top_mm))
    tft = max(10.0, float(r.tf_top_mm))
    twt = max(8.0, float(r.tw_top_mm))
    meth = str(r.splice_method or "DIRECT_CJP").upper()
    is_box = str(r.shape_family or "I").upper() == "BOX"
    has_tap = bool(r.has_taper_1_6)
    tap_L = float(r.taper_length_mm or 0.0) if has_tap else 0.0

    sc = min(0.85, 820.0 / max(db, dt, bfb, bft, tap_L + 400.0))
    dbs, dts = db * sc, dt * sc
    bfbs, bfts = bfb * sc, bft * sc
    tfts, twts = max(8.0, tft * sc), max(6.0, twt * sc)
    taps = tap_L * sc

    # ۱) نمای قائم درز وصله
    h_seg = 360.0
    _rect(msp, cx - dbs / 2, cy_elev - taps - h_seg, dbs, h_seg, layer="S-STEEL-COL")
    if has_tap and taps > 15.0:
        msp.add_lwpolyline([
            (cx - dbs / 2, cy_elev - taps), (cx + dbs / 2, cy_elev - taps),
            (cx + dts / 2, cy_elev), (cx - dts / 2, cy_elev), (cx - dbs / 2, cy_elev - taps),
        ], dxfattribs={"layer": "S-STIFF"})
        add_leader_callout(msp, (cx + 0.5 * (dbs + dts) / 2, cy_elev - 0.5 * taps), (cx + dbs * 0.72, cy_elev - 0.5 * taps), 340.0, f"1:6 TAPER L={tap_L:.0f}mm (SHOP)", text_h=20.0)
    _rect(msp, cx - dts / 2, cy_elev, dts, h_seg, layer="S-STEEL-COL")
    msp.add_line((cx - max(dbs, dts) * 0.7, cy_elev), (cx + max(dbs, dts) * 0.7, cy_elev), dxfattribs={"layer": "S-GRID"})

    if meth == "DIRECT_CJP":
        _rect(msp, cx - dts / 2 + tfts, cy_elev - 24.0, max(16.0, dts - 2 * tfts), 48.0, layer="S-PLATE")
        add_leader_callout(
            msp, (cx + dts / 2, cy_elev), (cx + max(dbs, dts) * 0.72, cy_elev + 120.0), 380.0,
            f"CJP 45° ({r.flange_weld_electrode}18) 100% UT {'[DC]' if r.is_demand_critical_weld else ''}", text_h=20.0,
        )
    else:
        lf_h = max(110.0, float(r.flange_plate_L_half_mm or 250.0) * sc)
        tf_p = max(14.0, float(r.flange_plate_t_mm or 25.0) * sc)
        lw_h = max(90.0, float(r.web_plate_L_half_mm or 200.0) * sc)
        bw_p = min(dts - 2 * tfts - 12.0, max(60.0, float(r.web_plate_b_mm or 180.0) * sc))
        x_ref = dts / 2 if has_tap else max(dbs, dts) / 2
        _rect(msp, cx + x_ref, cy_elev - lf_h, tf_p, 2 * lf_h, layer="S-PLATE")
        _rect(msp, cx - x_ref - tf_p, cy_elev - lf_h, tf_p, 2 * lf_h, layer="S-PLATE")
        _rect(msp, cx - bw_p / 2, cy_elev - lw_h, bw_p, 2 * lw_h, layer="S-PLATE")
        if meth == "INDIRECT_WELDED":
            add_fillet_weld_symbol(msp, (cx + x_ref + tf_p, cy_elev + lf_h * 0.5), dir_x=1.0, dir_y=1.0, aw_mm=r.flange_weld_aw_mm)
            add_leader_callout(msp, (cx + x_ref + tf_p, cy_elev - lf_h * 0.4), (cx + max(dbs, dts) * 0.75, cy_elev - lf_h * 0.5), 360.0, f"FL: {r.flange_plate_spec} (aw={r.flange_weld_aw_mm:.0f})", text_h=20.0)
        else:
            nr_w = max(2, int(r.web_bolt_rows or 3))
            nc_w = max(2, int(r.web_bolt_cols or 2))
            pws = max(22.0, float(r.web_bolt_pitch_mm or 75.0) * sc)
            ews = max(16.0, float(r.web_bolt_edge_mm or 40.0) * sc)
            gws = (bw_p - 2 * ews) / max(1, nc_w - 1) if nc_w > 1 else 0.0
            for sgn in (-1.0, 1.0):
                for ir in range(nr_w):
                    yy = cy_elev + sgn * (ews + ir * pws)
                    if abs(yy - cy_elev) < lw_h - 8.0:
                        for ic in range(nc_w):
                            xx = cx + ((-0.5 * (nc_w - 1) * gws + ic * gws) if nc_w > 1 else 0.0)
                            msp.add_circle((xx, yy), radius=max(6.0, 0.45 * float(r.bolt_d_mm or 22.0) * sc), dxfattribs={"layer": "S-BOLT"})
            add_leader_callout(msp, (cx + x_ref + tf_p, cy_elev + lf_h * 0.4), (cx + max(dbs, dts) * 0.75, cy_elev + lf_h * 0.5), 380.0, f"{r.total_bolts_per_splice}x {r.bolt_name}-{r.bolt_grade} ({r.bolt_mode})", text_h=20.0)

    add_linear_dim(msp, (cx - dts / 2, cy_elev + h_seg), (cx + dts / 2, cy_elev + h_seg), distance=85.0, angle=0.0, override_text=f"TOP d={dt:.0f}")
    add_detail_title(msp, f"{grp.type_id} — {meth} ({grp.member_count}x)", f"{grp.bot_section} -> {grp.top_section} | Elev={r.splice_elev_above_floor_mm:.0f}mm", cx, cy_elev - taps - h_seg - 105.0, 960.0, title_h=26.0)

    # ۲) مقطع عرضی
    if is_box:
        _rect(msp, cx - dts / 2, cy_sec - bfts / 2, dts, bfts, layer="S-STEEL-COL")
        _rect(msp, cx - dts / 2 + twts, cy_sec - bfts / 2 + tfts, max(16, dts - 2 * twts), max(16, bfts - 2 * tfts), layer="S-STEEL-COL")
        if r.is_cft:
            add_rect_hatch(msp, cx - dts / 2 + twts + 4, cy_sec - bfts / 2 + tfts + 4, max(10, dts - 2 * twts - 8), max(10, bfts - 2 * tfts - 8), pattern="AR-CONC", scale=8.0, layer="S-HATCH", color=8)
    else:
        _rect(msp, cx - dts / 2, cy_sec - bfts / 2, tfts, bfts, layer="S-STEEL-COL")
        _rect(msp, cx + dts / 2 - tfts, cy_sec - bfts / 2, tfts, bfts, layer="S-STEEL-COL")
        _rect(msp, cx - dts / 2 + tfts, cy_sec - twts / 2, max(10, dts - 2 * tfts), twts, layer="S-STEEL-COL")
    add_detail_title(msp, f"{grp.type_id} SECTION", f"D/C={r.max_dcr:.2f} | {'OK' if r.is_ok else 'NG'}", cx, cy_sec - bfts / 2 - 95.0, 760.0, title_h=22.0)


def build_column_splice_dxf_sheets(
    mgr: A1SheetManager,
    cs_summary: Any,
    sheet_code_prefix: str = "S-11",
) -> int:
    """ترسیم تمام تیپ‌های وصله ستون + جدول تیپ‌بندی + نکات اجرایی روی شیت‌های استاندارد A1 (S-11)."""
    types = list(getattr(cs_summary, "types", None) or [])
    if not types:
        return 0
    n_sheets = 0
    per_sheet = 4
    for s_idx in range(0, len(types), per_sheet):
        chunk = types[s_idx : s_idx + per_sheet]
        code = f"{sheet_code_prefix}{chr(ord('A') + n_sheets)}"
        ox, oy = mgr.add_sheet(code, f"COLUMN SPLICE SHOP DETAILS ({chunk[0].type_id}..{chunk[-1].type_id})", scale_text="1:10")
        msp = mgr.msp
        n_sheets += 1
        col_x = [ox + 1250.0, ox + 3050.0, ox + 4850.0, ox + 6650.0]
        for j, grp in enumerate(chunk):
            _draw_one_splice_detail(msp, grp, col_x[j], oy + 3650.0, oy + 1500.0)

        if s_idx == 0:
            t_rows: List[List[str]] = []
            for g in types[:26]:
                r = g.design_result
                tr_s = f"TAPER 1:6 L={r.taper_length_mm:.0f}" if r.has_taper_1_6 else (r.flange_filler_spec if r.flange_filler_t_mm > 0 else "EQUAL")
                t_rows.append([
                    g.type_id, f"{g.bot_section} -> {g.top_section}", str(g.member_count),
                    r.splice_method, tr_s, r.flange_plate_spec,
                    f"{r.total_bolts_per_splice}x{r.bolt_name}" if r.splice_method == "INDIRECT_BOLTED" else r.web_plate_spec,
                    f"{r.splice_elev_above_floor_mm:.0f}", "OK" if r.is_ok else "NG",
                ])
            draw_cad_table(
                msp, ox + 420.0, oy + 960.0,
                headers=["TYPE", "BOT -> TOP SECTION", "QTY", "METHOD", "TRANSITION", "FLANGE / CJP", "WEB / BOLTS", "ELEV(mm)", "STATUS"],
                rows=t_rows,
                col_widths=[420.0, 1450.0, 320.0, 760.0, 960.0, 1050.0, 920.0, 460.0, 420.0],
                row_h=66.0, text_h=20.0, title="COLUMN SPLICE SCHEDULE (INBC 10-1401 LRFD)",
            )
    return n_sheets


def export_column_splices_dxf(
    cs_summary: Any,
    filepath: str | Path,
    project_name: str = "SteelPro",
    consultant_name: str = "SteelConnPro Engineering",
) -> Tuple[Path, int]:
    """تولید فایل DXF مستقل وصله ستون‌ها (S-11)."""
    log = get_logger("ColumnSpliceDXF")
    out_p = Path(filepath)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    with debug_step(log, "تولید شیت اتوکد DXF وصله ستون‌ها (S-11)"):
        doc = create_standard_dxf_doc(units_mm=True)
        mgr = A1SheetManager(doc, scale=10.0, project_name=project_name, consultant_name=consultant_name)
        n_sh = build_column_splice_dxf_sheets(mgr, cs_summary, sheet_code_prefix="S-11")
        doc.saveas(out_p)
    return out_p, n_sh
