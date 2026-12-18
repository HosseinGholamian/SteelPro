# -*- coding: utf-8 -*-
"""
reports/dxf/sheet_cutmaps.py
تولید نقشه برش ۲بعدی کارگاهی (CNC Nesting Cut-Map) در مقیاس دقیق ۱:۱ (میلی‌متر):
  - لایه CNC-CUT: پلی‌لاین بسته دقیق هر قطعه آماده ورود مستقیم به نرم‌افزارهای برش هواگاز/پلاسما
  - لایه CNC-SHEET: مرز شیت خام (6000×1500 یا 12000×2000)
  - لایه CNC-TEXT: کد قطعه و ابعاد آن جهت مارکینگ روی ورق
"""

from __future__ import annotations

from grouping.nesting_optimizer import ProjectBOMReport
from reports.dxf.cad_standards import add_linear_dim, add_text


def build_cnc_cutmaps_layout(
    doc,
    bom_report: ProjectBOMReport,
    origin_x: float = 0.0,
    origin_y: float = 0.0,
    max_sheets_per_thickness: int = 12,
) -> int:
    """چیدمان شیت‌های برش ۲بعدی در مقیاس دقیق ۱:۱ (میلی‌متر) در فضای مدل."""
    msp = doc.modelspace()
    total_drawn = 0
    cur_y = origin_y
    gap_x = 1200.0
    gap_y = 1400.0

    for thick_grp in bom_report.nesting_by_thickness:
        if not thick_grp.sheets:
            continue

        add_text(
            msp,
            f"PLATE THICKNESS: PL {thick_grp.thickness_mm:.0f}mm  |  "
            f"TOTAL SHEETS: {thick_grp.sheets_required} ({thick_grp.sheet_length_mm:.0f}x{thick_grp.sheet_width_mm:.0f}mm)  |  "
            f"NET: {thick_grp.net_weight_kg:,.0f} kg  |  GROSS: {thick_grp.gross_weight_kg:,.0f} kg  |  WASTE: {thick_grp.waste_pct:.1f}%",
            origin_x,
            cur_y + thick_grp.sheet_width_mm + 450.0,
            150.0,
            layer="S-TEXT-TITLE",
            style="STYLE_TITLE",
        )

        cur_x = origin_x
        for sh in thick_grp.sheets[:max_sheets_per_thickness]:
            L = sh.sheet_length_mm
            W = sh.sheet_width_mm

            msp.add_lwpolyline(
                [(cur_x, cur_y), (cur_x + L, cur_y), (cur_x + L, cur_y + W), (cur_x, cur_y + W)],
                close=True,
                dxfattribs={"layer": "CNC-SHEET"},
            )

            for pl in sh.placements:
                px = cur_x + pl.x_mm
                py = cur_y + pl.y_mm
                msp.add_lwpolyline(
                    [(px, py), (px + pl.w_mm, py), (px + pl.w_mm, py + pl.h_mm), (px, py + pl.h_mm)],
                    close=True,
                    dxfattribs={"layer": "CNC-CUT"},
                )
                txt_h = max(24.0, min(65.0, min(pl.w_mm, pl.h_mm) * 0.22, pl.w_mm * 0.10))
                short_code = pl.part_code.split(":")[-1]
                add_text(msp, short_code, px + pl.w_mm / 2.0, py + pl.h_mm * 0.58, txt_h, layer="CNC-TEXT", center=True)
                add_text(msp, f"{pl.w_mm:.0f}x{pl.h_mm:.0f}", px + pl.w_mm / 2.0, py + pl.h_mm * 0.36, txt_h * 0.85, layer="CNC-TEXT", center=True)

            add_linear_dim(msp, (cur_x, cur_y), (cur_x + L, cur_y), distance=-280.0, angle=0.0, dimstyle="DIM_CNC_1_1")
            add_linear_dim(msp, (cur_x, cur_y), (cur_x, cur_y + W), distance=-280.0, angle=90.0, dimstyle="DIM_CNC_1_1")
            add_text(
                msp,
                f"Sheet #{sh.sheet_index} | PL{sh.thickness_mm:.0f}mm | Pieces: {len(sh.placements)} | Used: {sh.utilization_pct:.1f}% | Waste: {sh.waste_pct:.1f}%",
                cur_x + L / 2.0, cur_y + W + 160.0, 95.0, layer="S-TEXT-SUB", center=True,
            )

            cur_x += L + gap_x
            total_drawn += 1

        cur_y -= (thick_grp.sheet_width_mm + gap_y + 500.0)

    return total_drawn