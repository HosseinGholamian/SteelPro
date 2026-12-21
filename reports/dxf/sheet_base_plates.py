# -*- coding: utf-8 -*-
"""
reports/dxf/sheet_base_plates.py
تولید شیت‌های اجرایی استاندارد A1 اتوکد برای کف‌ستون‌ها (شیت‌های S-10A, S-10B — واحد mm، مقیاس ۱:۱۰).
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any, List

from core.logger import debug_step, get_logger
from reports.dxf.cad_standards import (
    A1SheetManager,
    add_detail_title,
    add_fillet_weld_symbol,
    add_leader_callout,
    add_linear_dim,
    add_rect_hatch,
    add_text,
    create_standard_dxf_doc,
    draw_cad_table,
)


def _rect(msp: Any, x: float, y: float, w: float, h: float, layer: str = "S-PLATE") -> None:
    msp.add_lwpolyline([(x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y)], dxfattribs={"layer": layer})


def _draw_one_base_plate_detail(msp: Any, grp: Any, cx: float, cy_plan: float, cy_elev: float) -> None:
    r = grp.design_result
    B = max(350.0, float(r.B_mm))
    D = max(350.0, float(r.D_mm))
    sc = min(1.0, 920.0 / max(B, D))
    Bs, Ds = B * sc, D * sc
    dcs = max(80.0, float(r.col_d_mm) * sc)
    bfcs = max(80.0, float(r.col_bf_mm) * sc)
    tfcs = max(10.0, float(r.col_tf_mm) * sc)
    twcs = max(10.0, float(r.col_tw_mm) * sc)
    eds = max(30.0, float(r.edge_dist_mm) * sc)

    # ۱) پلان کف‌ستون
    x0, y0 = cx - Bs / 2.0, cy_plan - Ds / 2.0
    _rect(msp, x0, y0, Bs, Ds, layer="S-PLATE")
    if str(r.shape_family).upper() in ("BOX", "CFT", "HSS"):
        _rect(msp, cx - dcs / 2, cy_plan - bfcs / 2, dcs, bfcs, layer="S-STEEL-COL")
        _rect(msp, cx - dcs / 2 + twcs, cy_plan - bfcs / 2 + tfcs, max(20, dcs - 2 * twcs), max(20, bfcs - 2 * tfcs), layer="S-STEEL-COL")
        if r.is_cft:
            add_rect_hatch(msp, cx - dcs / 2 + twcs + 4, cy_plan - bfcs / 2 + tfcs + 4,
                           max(12, dcs - 2 * twcs - 8), max(12, bfcs - 2 * tfcs - 8),
                           pattern="AR-CONC", scale=8.0, layer="S-HATCH", color=8)
    else:
        _rect(msp, cx - dcs / 2, cy_plan - bfcs / 2, tfcs, bfcs, layer="S-STEEL-COL")
        _rect(msp, cx + dcs / 2 - tfcs, cy_plan - bfcs / 2, tfcs, bfcs, layer="S-STEEL-COL")
        _rect(msp, cx - dcs / 2 + tfcs, cy_plan - twcs / 2, max(10, dcs - 2 * tfcs), twcs, layer="S-STEEL-COL")

    if r.has_stiffeners:
        tss = max(10.0, float(r.stiffener_thk_mm) * sc)
        b1s = max(20.0, 0.5 * (Bs - dcs))
        d1s = max(20.0, 0.5 * (Ds - bfcs))
        _sy_raw = list(getattr(r, "stiffener_y_positions_mm", None) or [])
        y_sts = [v * sc for v in _sy_raw] if _sy_raw else ([-(bfcs / 2 - tss / 2), 0.0, (bfcs / 2 - tss / 2)] if r.stiffener_count_critical >= 3 else [-(bfcs / 2 - tss / 2), (bfcs / 2 - tss / 2)])
        for yoff in y_sts:
            _rect(msp, x0, cy_plan + yoff - tss / 2, b1s, tss, layer="S-STIFF")
            _rect(msp, cx + dcs / 2, cy_plan + yoff - tss / 2, b1s, tss, layer="S-STIFF")
        _sx_raw = list(getattr(r, "stiffener_x_positions_mm", None) or [])
        if _sx_raw and d1s >= 20.0:
            for xoff in (v * sc for v in _sx_raw):
                _rect(msp, cx + xoff - tss / 2, y0, tss, d1s, layer="S-STIFF")
                _rect(msp, cx + xoff - tss / 2, cy_plan + bfcs / 2, tss, d1s, layer="S-STIFF")

    rad = max(12.0, 0.5 * float(r.anchor_diam_draw_mm or 20.0) * sc)
    _coords = list(getattr(r, 'anchor_coords_mm', None) or [])
    if not _coords:
        from design.base_plate import compute_anchor_coords_mm
        _coords = compute_anchor_coords_mm(B, D, float(r.edge_dist_mm or 60.0), int(r.n_anchors_total or 4), getattr(r, 'anchor_layout_pattern', 'TWO_SIDED'))[0]
    for xm, ym in _coords:
        bx, by = cx + xm * sc, cy_plan + ym * sc
        msp.add_circle((bx, by), radius=rad, dxfattribs={"layer": "S-BOLT"})
        msp.add_circle((bx, by), radius=rad * 1.45, dxfattribs={"layer": "S-WELD-DIM"})

    if r.air_vent_hole_mm >= 40.0:
        msp.add_circle((cx, cy_plan), radius=25.0 * sc, dxfattribs={"layer": "S-WELD-DIM"})

    add_linear_dim(msp, (x0, y0 + Ds), (x0 + Bs, y0 + Ds), distance=110.0, angle=0.0, override_text=f"B={B:.0f}")
    add_linear_dim(msp, (x0, y0), (x0, y0 + Ds), distance=-120.0, angle=90.0, override_text=f"D={D:.0f}")
    add_detail_title(
        msp, f"{grp.type_id} PLAN — PL {B:.0f}x{D:.0f}x{r.tp_mm:.0f}",
        f"{grp.section_name} ({grp.member_count}x)", cx, y0 - 110.0, 1050.0, title_h=30.0,
    )

    # ۲) مقطع قائم کف‌ستون
    tps = max(18.0, float(r.tp_mm) * sc)
    grs = max(28.0, float(r.grout_mm) * sc)
    embs = max(240.0, min(380.0, float(r.anchor_embed_mm or 500.0) * sc * 0.65))
    hss = max(0.0, float(r.stiffener_height_mm) * sc) if r.has_stiffeners else 0.0
    colh = max(260.0, hss + 110.0)

    _rect(msp, cx - Bs * 0.68, cy_elev - grs - embs - 70, Bs * 1.36, embs + 70, layer="S-CONCRETE")
    add_rect_hatch(msp, cx - Bs * 0.68 + 8, cy_elev - grs - embs - 62, Bs * 1.36 - 16, embs + 54, pattern="AR-CONC", scale=10.0, layer="S-HATCH", color=8)
    msp.add_lwpolyline([
        (cx - Bs / 2 - 20, cy_elev - grs), (cx + Bs / 2 + 20, cy_elev - grs),
        (cx + Bs / 2, cy_elev), (cx - Bs / 2, cy_elev), (cx - Bs / 2 - 20, cy_elev - grs),
    ], dxfattribs={"layer": "S-WELD-DIM"})
    _rect(msp, cx - Bs / 2, cy_elev, Bs, tps, layer="S-PLATE")
    _rect(msp, cx - dcs / 2, cy_elev + tps, dcs, colh, layer="S-STEEL-COL")
    if r.has_stiffeners and hss > 20.0:
        b1s = max(20.0, 0.5 * (Bs - dcs))
        tw_top = min(45.0, 0.35 * b1s)
        msp.add_lwpolyline([(cx - Bs / 2, cy_elev + tps), (cx - dcs / 2, cy_elev + tps), (cx - dcs / 2, cy_elev + tps + hss), (cx - dcs / 2 - tw_top, cy_elev + tps + hss), (cx - Bs / 2, cy_elev + tps + 0.25 * hss), (cx - Bs / 2, cy_elev + tps)], dxfattribs={"layer": "S-STIFF"})
        msp.add_lwpolyline([(cx + dcs / 2, cy_elev + tps), (cx + Bs / 2, cy_elev + tps), (cx + Bs / 2, cy_elev + tps + 0.25 * hss), (cx + dcs / 2 + tw_top, cy_elev + tps + hss), (cx + dcs / 2, cy_elev + tps + hss), (cx + dcs / 2, cy_elev + tps)], dxfattribs={"layer": "S-STIFF"})
        add_fillet_weld_symbol(msp, (cx + dcs / 2, cy_elev + tps + hss * 0.55), dir_x=1.0, dir_y=1.0, aw_mm=r.weld_stiff_to_col_mm)

    if r.has_shear_key:
        sk_ls = min(embs * 0.85, max(120.0, float(r.shear_key_length_mm or 220.0) * sc))
        sk_ws = min(dcs * 0.55, 140.0)
        _rect(msp, cx - sk_ws / 2, cy_elev - sk_ls, sk_ws, sk_ls, layer="S-STEEL-COL")
        add_leader_callout(msp, (cx + sk_ws / 2, cy_elev - sk_ls * 0.6), (cx + Bs * 0.72, cy_elev - sk_ls * 0.7), 340.0, f"SHEAR KEY {r.shear_key_profile} L={r.shear_key_length_mm:.0f}", text_h=22.0)

    for sx in (-1.0, 1.0):
        ax = cx + sx * (Bs / 2 - eds)
        msp.add_line((ax, cy_elev - grs - embs * 0.85), (ax, cy_elev + tps + 85), dxfattribs={"layer": "S-BOLT"})
        if r.anchor_end_type.startswith("HEADED"):
            _rect(msp, ax - 30, cy_elev - grs - embs * 0.85 - 12, 60, 12, layer="S-BOLT")
        else:
            msp.add_line((ax, cy_elev - grs - embs * 0.85), (ax - sx * 55, cy_elev - grs - embs * 0.85), dxfattribs={"layer": "S-BOLT"})

    add_leader_callout(msp, (cx - Bs / 2 + eds, cy_elev + tps + 55), (cx - Bs * 0.72, cy_elev + tps + 185), 360.0, f"{r.n_anchors_total}x D{r.anchor_diam_draw_mm:.0f} ({r.anchor_grade}) L_emb={r.anchor_embed_mm:.0f}", text_h=22.0)
    add_leader_callout(msp, (cx + Bs / 2, cy_elev - grs * 0.5), (cx + Bs * 0.72, cy_elev + 15), 340.0, f"GROUT t={r.grout_mm:.0f}mm (C>={r.grout_fc_min_mpa:.0f})", text_h=22.0)
    add_detail_title(
        msp, f"{grp.type_id} ELEVATION ({r.fixity_mode})",
        f"Ties: {r.confinement_ties_spec.split('(')[0].strip()}", cx, cy_elev - grs - embs - 165.0, 1050.0, title_h=28.0,
    )


def build_base_plate_dxf_sheets(
    sheet_mgr: A1SheetManager,
    bp_summary: Any,
    sheet_code_prefix: str = "S-10",
) -> int:
    if bp_summary is None or not getattr(bp_summary, "types", None):
        return 0
    types = list(bp_summary.types)
    n_sheets = 0

    per_sheet = 3
    for s_idx in range(0, min(len(types), 6), per_sheet):
        chunk = types[s_idx:s_idx + per_sheet]
        sfx = chr(ord("A") + (s_idx // per_sheet))
        box = sheet_mgr.add_sheet(
            sheet_title=f"COLUMN BASE PLATE DETAILS — {chunk[0].type_id} TO {chunk[-1].type_id} (MABHAS 10 / AISC DG1)",
            sheet_code=f"{sheet_code_prefix}{sfx}",
            scale_label="1:10 / N.T.S",
        )
        msp = sheet_mgr.msp
        n_sheets += 1
        w_tot = box["x_max"] - box["x_min"]
        slot_w = w_tot / max(1, len(chunk))
        cy_plan = box["y_max"] - 980.0
        cy_elev = box["y_min"] + 1350.0
        for ci, grp in enumerate(chunk):
            cx = box["x_min"] + slot_w * (ci + 0.5)
            _draw_one_base_plate_detail(msp, grp, cx, cy_plan, cy_elev)
            if ci > 0:
                x_div = box["x_min"] + slot_w * ci
                msp.add_line((x_div, box["y_min"] + 100), (x_div, box["y_max"] - 100), dxfattribs={"layer": "S-WELD-DIM"})

    sfx_t = chr(ord("A") + n_sheets)
    box2 = sheet_mgr.add_sheet(
        sheet_title="COLUMN BASE PLATES SCHEDULE & CONSTRUCTION NOTES (MABHAS 9 & 10)",
        sheet_code=f"{sheet_code_prefix}{sfx_t}",
        scale_label="N.T.S",
    )
    msp2 = sheet_mgr.msp
    n_sheets += 1

    rows = []
    for grp in types[:30]:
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
        title=f"TYPIFIED COLUMN BASE PLATES SCHEDULE ({bp_summary.total_base_columns} COLUMNS | TOTAL STEEL {bp_summary.total_steel_weight_kg:,.0f} KG)",
        headers=["TYPE", "COLUMN SEC", "QTY", "BASE PLATE", "ANCHOR RODS", "STIFFENERS", "SHEAR KEY", "GROUT", "STATUS"],
        rows=rows,
        col_widths=[420, 1180, 320, 960, 1280, 1020, 920, 480, 620],
        row_h=88.0, hdr_h=120.0, title_h=105.0, text_h=24.0,
    )
    notes_y = box2["y_min"] + 880.0
    notes = [
        "GENERAL BASE PLATE NOTES (MABHAS 10-1401 SEC. 10-3-2-14 & MABHAS 9):",
        "1. NON-SHRINK GROUT THICKNESS SHALL BE 40mm TO 80mm WITH COMPRESSIVE STRENGTH f'cg >= 2.0 * f'c.",
        "2. PROVIDE MIN. D=50mm CENTER AIR-VENT / GROUTING HOLE FOR ALL BASE PLATES WITH B OR D > 500mm.",
        "3. STANDARD ANCHOR BOLT HOLE DIAMETER IN BASE PLATE = db + 6mm; IF OVERSIZED, WELD THICK PLATE WASHERS ALL AROUND.",
        "4. CONFINE ANCHOR RODS IN FOUNDATION OVER TOP >=300mm WITH CLOSED TIES MIN. D8 @ MIN(8*db, 24*dt, 300mm) (MABHAS 9).",
        "5. ALL FIXED COLUMN-TO-BASE-PLATE WELDS ARE SEISMIC DEMAND-CRITICAL (E7018, CHARPY 54J @ 20C — SEC. 10-3-2-1-6-B).",
    ]
    for i, nt in enumerate(notes):
        add_text(msp2, nt, box2["x_min"] + 150.0, notes_y - i * 80.0, height=28.0 if i == 0 else 23.0, layer="S-TEXT-NOTE")
    return n_sheets


def export_base_plates_dxf(
    bp_summary: Any,
    filepath: str | Path,
    project_name: str = "SteelPro",
) -> Path:
    log = get_logger("BasePlateDXF")
    out_p = Path(filepath)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    with debug_step(f"تولید نقشه‌های اتوکد کف‌ستون (S-10): {out_p.name}", "BasePlateDXF"):
        doc = create_standard_dxf_doc(units_mm=True)
        mgr = A1SheetManager(doc, scale=10.0, project_name=project_name)
        n = build_base_plate_dxf_sheets(mgr, bp_summary, sheet_code_prefix="S-10")
        doc.saveas(out_p)
        log.info(f"✔ نقشه‌های اتوکد کف‌ستون ({n} شیت) ذخیره شد: {out_p}")
    return out_p
