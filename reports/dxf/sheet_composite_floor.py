# -*- coding: utf-8 -*-
"""
reports/dxf/sheet_composite_floor.py
تولید شیت اجرایی استاندارد A1 اتوکد (S-09 — واحد mm، مقیاس ۱:۱۰) برای سقف مختلط و ستون‌های CFT:
  • دیتیل ۱: برش عرضی دال بتنی + عرشه فولادی (یا دال توپر) + برشگیر گل‌میخ یا ناودانی UPN روی تیر فولادی
  • دیتیل ۲: نمای طولی چیدمان برشگیرها با رعایت دقیق «ناحیه حفاظت‌شده» (بند ۱۰-۳-۲-۱۷) و مهار عرشه (<= 450mm)
  • دیتیل ۳: برش عرضی ستون CFT جعبه‌ای و یادداشت‌های اجرایی بتن‌ریزی هیدرواستاتیک (بند ۱۰-۲-۸-۱۰-۱۰)
  • جداول Schedule کامل تیرهای مختلط (گروه‌بندی‌شده) و ستون‌های CFT
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Tuple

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


def _rect(space, x: float, y: float, w: float, h: float, layer: str = "S-STEEL-MAIN") -> None:
    space.add_lwpolyline([(x, y), (x + w, y), (x + w, y + h), (x, y + h)], close=True, dxfattribs={"layer": layer})


def _draw_composite_cross_section_detail(space, xc: float, y_tos: float, cp: Any) -> None:
    """دیتیل ۱: برش عرضی مقطع مختلط (دال + عرشه/توپر + گل‌میخ یا ناودانی + تیر I)."""
    has_deck = (str(cp.slab_system).upper() == "COMPOSITE_DECK")
    t_top = max(55.0, float(cp.slab_top_mm or 60.0))
    hr = float(cp.deck_hr_mm or 70.0) if has_deck else 0.0
    wr = max(50.0, float(cp.deck_wr_mm or 120.0))
    pitch = max(200.0, float(cp.deck_pitch_mm or 305.0))
    t_tot = t_top + hr

    # مقیاس بزرگنمایی 2.2x برای خوانایی عالی روی شیت A1 مقیاس 1:10
    sc = 2.2
    d_b, bf_b, tf_b, tw_b = 340.0 * sc, 170.0 * sc, 16.0 * sc, 10.0 * sc
    slab_w = 1150.0 * sc
    tt_s, hr_s, tot_s = t_top * sc, hr * sc, t_tot * sc

    # ۱) تیر فولادی I
    _rect(space, xc - bf_b / 2.0, y_tos - tf_b, bf_b, tf_b, "S-STEEL-MAIN")
    _rect(space, xc - tw_b / 2.0, y_tos - d_b + tf_b, tw_b, d_b - 2.0 * tf_b, "S-STEEL-MAIN")
    _rect(space, xc - bf_b / 2.0, y_tos - d_b, bf_b, tf_b, "S-STEEL-MAIN")

    # ۲) دال بتنی + عرشه فولادی ذوزنقه‌ای + مش آرماتور حرارتی
    x_l, x_r = xc - slab_w / 2.0, xc + slab_w / 2.0
    y_top_slab = y_tos + tot_s
    space.add_line((x_l, y_top_slab), (x_r, y_top_slab), dxfattribs={"layer": "S-STEEL-MAIN"})
    space.add_line((x_l, y_tos), (x_l, y_top_slab), dxfattribs={"layer": "S-WELD-DIM"})
    space.add_line((x_r, y_tos), (x_r, y_top_slab), dxfattribs={"layer": "S-WELD-DIM"})
    add_rect_hatch(space, x_l, y_tos + hr_s, slab_w, tt_s, pattern="AR-CONC", scale=3.0, layer="S-HATCH-CONC", color=8)

    if has_deck and hr_s > 5.0:
        n_ribs = max(3, int(slab_w // (pitch * sc)))
        p_s = slab_w / n_ribs
        pts = []
        for i in range(n_ribs):
            rx0 = x_l + i * p_s
            pts.extend([
                (rx0, y_tos + hr_s),
                (rx0 + 0.18 * p_s, y_tos),
                (rx0 + 0.56 * p_s, y_tos),
                (rx0 + 0.74 * p_s, y_tos + hr_s),
            ])
        pts.append((x_r, y_tos + hr_s))
        space.add_lwpolyline(pts, close=False, dxfattribs={"layer": "S-PLATE"})
    else:
        space.add_line((x_l, y_tos), (x_r, y_tos), dxfattribs={"layer": "S-PLATE"})

    # مش آرماتور حرارتی در میانه دال
    y_mesh = y_top_slab - 0.45 * tt_s
    space.add_line((x_l + 25.0, y_mesh), (x_r - 25.0, y_mesh), dxfattribs={"layer": "S-HIDDEN"})
    mx = x_l + 90.0
    while mx < x_r - 50.0:
        space.add_circle((mx, y_mesh - 10.0), radius=7.0, dxfattribs={"layer": "S-BOLT"})
        mx += 170.0

    # ۳) برشگیر (گل‌میخ یا ناودانی UPN)
    if str(cp.connector_type).upper() == "CHANNEL":
        ch_h = min(tot_s - 20.0 * sc, 100.0 * sc)
        ch_w = 50.0 * sc
        _rect(space, xc - ch_w / 2.0, y_tos, ch_w, ch_h, "S-BOLT")
        add_fillet_weld_symbol(space, (xc - ch_w / 2.0, y_tos), dir_x=-1.0, dir_y=1.0, aw_mm=6.0, scale=0.85)
        add_leader_callout(
            space, (xc, y_tos + 0.65 * ch_h), (xc + 380.0, y_top_slab + 210.0), 580.0,
            f"SHEAR CHANNEL {cp.channel_profile} L={cp.channel_length_mm:.0f}mm (10-2-8-10-8)", text_h=24.0,
        )
    else:
        d_s = float(cp.stud_diam_mm or 19.0) * sc
        h_s = min(tot_s - 15.0 * sc, float(cp.stud_height_mm or 115.0) * sc)
        offs = (0.0,) if int(cp.studs_per_rib or 1) == 1 else (-38.0 * sc, 38.0 * sc)
        for ox in offs:
            _rect(space, xc + ox - d_s / 2.0, y_tos, d_s, max(35.0, h_s - 12.0 * sc), "S-BOLT")
            _rect(space, xc + ox - 0.85 * d_s, y_tos + max(35.0, h_s - 12.0 * sc), 1.7 * d_s, 12.0 * sc, "S-BOLT")
        add_leader_callout(
            space, (xc, y_tos + 0.78 * h_s), (xc + 360.0, y_top_slab + 210.0), 620.0,
            f"HEADED STUD D{cp.stud_diam_mm:.0f}x{cp.stud_height_mm:.0f}mm (COV>=15mm, ABOVE DECK>=40mm)", text_h=24.0,
        )

    # ۴) اندازه‌گذاری‌های آیین‌نامه‌ای
    add_linear_dim(space, (x_r, y_tos), (x_r, y_top_slab), distance=180.0, angle=90.0, dimstyle="DIM_1_10", override_text=f"t_tot={t_tot:.0f}")
    if has_deck and hr_s > 5.0:
        add_linear_dim(space, (x_l, y_tos + hr_s), (x_l, y_top_slab), distance=-180.0, angle=90.0, dimstyle="DIM_1_10", override_text=f"t_top={t_top:.0f}>=55")
        add_linear_dim(space, (x_l, y_tos), (x_l, y_tos + hr_s), distance=-180.0, angle=90.0, dimstyle="DIM_1_10", override_text=f"hr={hr:.0f}<=75")

    add_detail_title(
        space,
        "COMPOSITE SLAB & SHEAR CONNECTOR CROSS-SECTION" if has_deck else "SOLID COMPOSITE SLAB CROSS-SECTION",
        "N.T.S. (SEC 10-2-8-10)", xc, y_tos - d_b - 180.0, 1450.0, title_h=34.0,
    )


def _draw_longitudinal_stud_layout_detail(space, x0: float, y_tos: float, cp: Any) -> None:
    """دیتیل ۲: نمای طولی توزیع برشگیرها با رعایت ناحیه حفاظت‌شده در دو انتهای تیر قاب خمشی."""
    col_w = 240.0
    l_span = 1950.0
    d_b = 340.0
    tf_b = 22.0
    pz_len = 360.0
    slab_h = 190.0

    # ستون‌های چپ و راست
    _rect(space, x0, y_tos - d_b - 280.0, col_w, d_b + slab_h + 520.0, "S-STEEL-COL")
    _rect(space, x0 + col_w + l_span, y_tos - d_b - 280.0, col_w, d_b + slab_h + 520.0, "S-STEEL-COL")

    # تیر فولادی + دال بتنی
    bx0 = x0 + col_w
    _rect(space, bx0, y_tos - d_b, l_span, d_b, "S-STEEL-MAIN")
    space.add_line((bx0, y_tos - tf_b), (bx0 + l_span, y_tos - tf_b), dxfattribs={"layer": "S-STEEL-MAIN"})
    space.add_line((bx0, y_tos - d_b + tf_b), (bx0 + l_span, y_tos - d_b + tf_b), dxfattribs={"layer": "S-STEEL-MAIN"})
    _rect(space, bx0, y_tos, l_span, slab_h, "S-PLATE")
    add_rect_hatch(space, bx0, y_tos + 75.0, l_span, slab_h - 75.0, pattern="AR-CONC", scale=3.5, layer="S-HATCH-CONC", color=8)

    # هاشور ناحیه حفاظت‌شده دو انتها (ممنوعیت جوش گل‌میخ — بند ۱۰-۳-۲-۱۷)
    for x_pz in (bx0, bx0 + l_span - pz_len):
        add_rect_hatch(space, x_pz, y_tos - d_b, pz_len, d_b, pattern="ANSI31", scale=8.0, layer="S-WELD-DIM", color=1)
        space.add_line((x_pz + (pz_len if x_pz == bx0 else 0.0), y_tos - d_b - 60.0),
                       (x_pz + (pz_len if x_pz == bx0 else 0.0), y_tos + slab_h + 70.0), dxfattribs={"layer": "S-CENTER"})

    # ترسیم برشگیرها فقط در محدوده میانی خارج از PZ
    x_s = bx0 + pz_len + 90.0
    x_e = bx0 + l_span - pz_len - 90.0
    n_vis = 8
    step_v = (x_e - x_s) / max(1, n_vis - 1)
    for k in range(n_vis):
        sx = x_s + k * step_v
        if str(cp.connector_type).upper() == "CHANNEL":
            _rect(space, sx - 24.0, y_tos, 48.0, 120.0, "S-BOLT")
        else:
            _rect(space, sx - 10.0, y_tos, 20.0, 120.0, "S-BOLT")
            _rect(space, sx - 18.0, y_tos + 120.0, 36.0, 14.0, "S-BOLT")

    add_linear_dim(space, (bx0, y_tos + slab_h), (bx0 + pz_len, y_tos + slab_h), distance=140.0, angle=0.0, dimstyle="DIM_1_10", override_text="PROTECTED ZONE (NO STUDS)")
    add_linear_dim(space, (x_s, y_tos + slab_h), (x_s + step_v, y_tos + slab_h), distance=140.0, angle=0.0, dimstyle="DIM_1_10", override_text="@ s (PER SCHEDULE)")
    add_leader_callout(
        space, (bx0 + 0.5 * pz_len, y_tos - 0.3 * d_b), (bx0 + 180.0, y_tos - d_b - 180.0), 540.0,
        "NO SHEAR STUDS / PUDDLE WELDS IN PROTECTED ZONE (10-3-2-17)", text_h=22.0,
    )
    add_detail_title(
        space, "LONGITUDINAL SHEAR CONNECTOR LAYOUT & PROTECTED ZONE",
        "N.T.S.", bx0 + l_span * 0.5, y_tos - d_b - 330.0, 1750.0, title_h=34.0,
    )


def _draw_cft_hydrostatic_detail(space, xc: float, yc: float, gov_cft: Any) -> None:
    """دیتیل ۳: برش عرضی ستون CFT جعبه‌ای و کنترل فشار هیدرواستاتیک بتن‌ریزی."""
    b_vis = 620.0
    h_vis = 760.0
    t_vis = 52.0
    _rect(space, xc - b_vis / 2.0, yc - h_vis / 2.0, b_vis, h_vis, "S-STEEL-COL")
    _rect(space, xc - b_vis / 2.0 + t_vis, yc - h_vis / 2.0 + t_vis, b_vis - 2.0 * t_vis, h_vis - 2.0 * t_vis, "S-STEEL-MAIN")
    add_rect_hatch(
        space, xc - b_vis / 2.0 + t_vis, yc - h_vis / 2.0 + t_vis,
        b_vis - 2.0 * t_vis, h_vis - 2.0 * t_vis, pattern="AR-CONC", scale=3.5, layer="S-HATCH-CONC", color=8,
    )
    # فلش‌های فشار هیدرواستاتیک بتن تر به جداره‌ها
    for dy in (-180.0, 0.0, 180.0):
        space.add_line((xc - b_vis / 2.0 + t_vis + 110.0, yc + dy), (xc - b_vis / 2.0 + t_vis + 10.0, yc + dy), dxfattribs={"layer": "S-WELD-DIM"})
        space.add_line((xc + b_vis / 2.0 - t_vis - 110.0, yc + dy), (xc + b_vis / 2.0 - t_vis - 10.0, yc + dy), dxfattribs={"layer": "S-WELD-DIM"})

    sec_txt = gov_cft.section_name if gov_cft is not None else "CFT BOX COLUMN"
    h_max_txt = f"H_pour,max={gov_cft.max_safe_pour_height_m:.2f}m" if gov_cft is not None else "CHECK 10-2-8-10-10"
    add_leader_callout(
        space, (xc + b_vis / 2.0, yc + 120.0), (xc + b_vis / 2.0 + 180.0, yc + 280.0), 460.0,
        f"{sec_txt} | {h_max_txt}", text_h=22.0,
    )
    add_detail_title(
        space, "CFT HYDROSTATIC POURING DETAIL",
        "SEC 10-2-8-10-10", xc, yc - h_vis / 2.0 - 190.0, 960.0, title_h=34.0,
    )


def build_composite_floor_dxf_sheets(
    mgr: A1SheetManager,
    report: Any,
    sheet_code_prefix: str = "S-09",
) -> int:
    """ترسیم شیت کامل جزئیات اجرایی سقف مختلط، برشگیرها و ستون‌های CFT."""
    if report is None:
        return 0

    cp = report.params
    beams = list(getattr(report, "beams", None) or [])
    cfts = list(getattr(report, "cft_columns", None) or [])
    if not beams and not cfts:
        return 0

    area = mgr.add_sheet("COMPOSITE FLOOR BEAMS, SHEAR CONNECTORS & CFT DETAILS", f"{sheet_code_prefix}A", "1:10")
    msp = mgr.msp
    x_min, x_max = area["x_min"], area["x_max"]
    y_min, y_max = area["y_min"], area["y_max"]

    # ۱) ردیف بالا: ۳ دیتیل اجرایی کلیدی در کنار هم
    y_det = y_max - 1150.0
    _draw_composite_cross_section_detail(msp, x_min + 1500.0, y_det, cp)
    _draw_longitudinal_stud_layout_detail(msp, x_min + 3150.0, y_det, cp)
    _draw_cft_hydrostatic_detail(msp, x_max - 920.0, y_det - 140.0, cfts[0] if cfts else None)

    # ۲) ردیف پایین چپ: جدول Schedule گروه‌بندی‌شده تیرهای مختلط و برشگیرها
    y_tbl = y_max - 2450.0
    grouped_b: Dict[Tuple[str, str, str, float], Dict[str, Any]] = {}
    for r in beams:
        k = (r.beam_section, r.deck_orientation, r.connector_label, r.spacing_mm)
        cur = grouped_b.get(k)
        if cur is None:
            grouped_b[k] = {"rep": r, "cnt": 1, "tot_conn": r.n_total_beam}
        else:
            cur["cnt"] += 1
            cur["tot_conn"] += r.n_total_beam
            if r.max_dcr > cur["rep"].max_dcr:
                cur["rep"] = r

    b_rows: List[List[Any]] = []
    for item in sorted(grouped_b.values(), key=lambda x: (-x["cnt"], x["rep"].beam_section))[:18]:
        r = item["rep"]
        b_rows.append([
            r.beam_section,
            item["cnt"],
            f"{r.b_eff_mm:.0f}",
            r.deck_orientation[:4],
            f"{r.composite_action[:4]} {r.composite_ratio*100:.0f}%",
            r.connector_label,
            f"@{r.spacing_mm:.0f}mm",
            item["tot_conn"],
            f"{r.max_dcr:.2f}",
            "OK" if r.is_ok else "CHECK",
        ])

    if b_rows:
        draw_cad_table(
            msp, x_min + 80.0, y_tbl,
            "COMPOSITE FLOOR BEAMS & SHEAR CONNECTORS SCHEDULE (MABHAS 10 - SEC 10-2-8-10)",
            ["SECTION", "QTY", "be(mm)", "DECK", "ACTION", "CONNECTOR", "SPACING", "TOT PCS", "D/C", "STATUS"],
            b_rows,
            [560, 260, 340, 300, 440, 560, 420, 380, 280, 340],
            row_h=72.0, hdr_h=105.0, title_h=85.0, text_h=24.0,
        )

    # ۳) ردیف پایین راست: جدول ستون‌های CFT یا یادداشت‌های اجرایی مختلط
    x_r_tbl = x_min + 4120.0
    if cfts:
        seen_c = {}
        for c in cfts:
            if c.section_name not in seen_c or max(c.dcr_hydro_stress, c.dcr_hydro_defl) > max(seen_c[c.section_name].dcr_hydro_stress, seen_c[c.section_name].dcr_hydro_defl):
                seen_c[c.section_name] = c
        c_rows = []
        for c in list(seen_c.values())[:14]:
            c_rows.append([
                c.section_name[:22],
                f"C{c.fc_mpa:.0f}",
                c.axial_class[:7],
                f"{c.phi_pn_kN:,.0f}",
                f"{c.sigma_max_mpa:.1f}/{c.sigma_allow_mpa:.0f}",
                f"{c.delta_max_mm:.2f}/{c.delta_allow_mm:.2f}",
                f"{c.max_safe_pour_height_m:.1f}m",
                "OK" if c.is_ok else "NG",
            ])
        draw_cad_table(
            msp, x_r_tbl, y_tbl,
            "CFT COLUMNS CAPACITY & HYDROSTATIC POURING SCHEDULE (10-2-8-10-10)",
            ["CFT SECTION", "CONC", "CLASS", "phiPn(kN)", "SIG(MPa)", "DEL(mm)", "H_MAX", "ST"],
            c_rows,
            [860, 260, 360, 460, 480, 480, 320, 240],
            row_h=72.0, hdr_h=105.0, title_h=85.0, text_h=22.0,
        )
    else:
        notes_rows = [
            ["1", f"SLAB SYSTEM: {cp.slab_system} | CONCRETE f'c={cp.fc_mpa:.0f}MPa | t_top={cp.slab_top_mm:.0f}mm >= 55mm"],
            ["2", f"STEEL DECK: hr={cp.deck_hr_mm:.0f}mm <= 75mm | wr={cp.deck_wr_mm:.0f}mm >= 50mm | ANCHORAGE <= 450mm"],
            ["3", f"SHEAR CONNECTOR: {cp.connector_type} | COVER >= 15mm (STUD) / 20mm (CHANNEL)"],
            ["4", "STRICTLY PROHIBITED TO WELD STUDS INSIDE PROTECTED ZONES OF SMF/IMF BEAMS (10-3-2-17)"],
            ["5", "UNSHORED CONSTRUCTION: VERIFY STEEL BEAM BEFORE CONCRETE REACHES 0.75 f'c (10-2-8-10-3-2)"],
        ]
        draw_cad_table(
            msp, x_r_tbl, y_tbl,
            "GENERAL COMPOSITE FLOOR EXECUTION NOTES (MABHAS 10 - 1401)",
            ["NO", "SPECIFICATION & CODE REQUIREMENT"],
            notes_rows,
            [200, 3200],
            row_h=88.0, hdr_h=100.0, title_h=85.0, text_h=23.0,
        )

    return 1


def export_composite_floor_dxf(
    report: Any,
    output_path: str | Path,
    project_name: str = "SteelConnPro_Project",
    consultant_name: str = "SteelConnPro Engineering",
) -> Path:
    """تولید فایل مستقل AutoCAD DXF شیت S-09 اعضای مختلط سقف و ستون‌های CFT."""
    log = get_logger("CompositeDXF")
    out_p = Path(output_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    with debug_step(f"تولید نقشه اتوکد اعضای مختلط (S-09): {out_p.name}", "CompositeDXF"):
        doc = create_standard_dxf_doc(units_mm=True)
        mgr = A1SheetManager(doc, scale=10.0, project_name=project_name, consultant_name=consultant_name)
        n = build_composite_floor_dxf_sheets(mgr, report, sheet_code_prefix="S-09")
        if n <= 0:
            raise ValueError("داده‌ای برای ترسیم شیت اعضای مختلط موجود نیست.")
        doc.saveas(out_p)
        log.info(f"✔ نقشه اتوکد اعضای مختلط ذخیره شد: {out_p}")
    return out_p
