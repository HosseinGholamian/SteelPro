# -*- coding: utf-8 -*-
"""
reports/excel_exporter.py
تولید گزارش اکسل یکپارچه و حرفه‌ای (چندشیتی، استایل‌دار، فیلتردار و رنگی)
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from core.logger import debug_step, get_logger
from design.beam_stiffeners import BeamWebReinforcementResult
from design.panel_zone import JointPanelZoneResult
from design.scwb import JointSCWBResult
from grouping.nesting_optimizer import ProjectBOMReport
from grouping.typifier import TypificationSummary


# استایل‌های استاندارد اکسل
_FILL_HEADER = PatternFill("solid", fgColor="1B365D")
_FILL_SUBHDR = PatternFill("solid", fgColor="D9E2EC")
_FILL_OK = PatternFill("solid", fgColor="D8F3DC")
_FILL_FAIL = PatternFill("solid", fgColor="FFD6D6")
_FILL_WARN = PatternFill("solid", fgColor="FFF3CD")
_FILL_ZEBRA = PatternFill("solid", fgColor="F8FAFC")

_FONT_HEADER = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
_FONT_BOLD = Font(name="Calibri", size=10, bold=True, color="102A43")
_FONT_BODY = Font(name="Calibri", size=10, color="102A43")
_FONT_OK = Font(name="Calibri", size=10, bold=True, color="1B4332")
_FONT_FAIL = Font(name="Calibri", size=10, bold=True, color="9B2226")

_THIN_SIDE = Side(style="thin", color="CBD5E1")
_BORDER = Border(left=_THIN_SIDE, right=_THIN_SIDE, top=_THIN_SIDE, bottom=_THIN_SIDE)
_ALIGN_CENTER = Alignment(horizontal="center", vertical="center", wrap_text=True)
_ALIGN_LEFT = Alignment(horizontal="left", vertical="center", wrap_text=True)


def _style_table_sheet(ws, headers: List[str], rows: List[List[Any]], status_col_indices: Optional[List[int]] = None, warn_gt0_cols: Optional[List[int]] = None) -> None:
    """نوشتن هدر و سطرها با فرمت‌بندی تمیز، فریز ردیف اول و عرض ستون خودکار."""
    ws.append(headers)
    for c_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=c_idx)
        cell.fill = _FILL_HEADER
        cell.font = _FONT_HEADER
        cell.alignment = _ALIGN_CENTER
        cell.border = _BORDER
    ws.row_dimensions[1].height = 26

    status_set = set(status_col_indices or [])
    warn_set = set(warn_gt0_cols or [])

    for r_i, row_vals in enumerate(rows, start=2):
        ws.append(row_vals)
        is_zebra = (r_i % 2 == 1)
        for c_idx, val in enumerate(row_vals, start=1):
            cell = ws.cell(row=r_i, column=c_idx)
            cell.font = _FONT_BODY
            cell.border = _BORDER
            cell.alignment = _ALIGN_CENTER if not isinstance(val, str) or len(val) < 28 else _ALIGN_LEFT
            if is_zebra:
                cell.fill = _FILL_ZEBRA

            if c_idx in status_set:
                sval = str(val).upper()
                if sval in ("OK", "PASS", "TRUE", "NONE"):
                    cell.fill = _FILL_OK
                    cell.font = _FONT_OK
                elif sval in ("NG", "FAIL", "FALSE", "CHECK", "RESIZE_WEB_EBF"):
                    cell.fill = _FILL_FAIL
                    cell.font = _FONT_FAIL
                elif sval in ("TRANSVERSE_STIFFENER", "WEB_DOUBLER"):
                    cell.fill = _FILL_WARN
                    cell.font = _FONT_BOLD

            if c_idx in warn_set:
                try:
                    if float(val) > 0:
                        cell.fill = _FILL_WARN
                        cell.font = _FONT_BOLD
                except (ValueError, TypeError):
                    pass

    ws.freeze_panes = "A2"
    if rows:
        ws.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{len(rows) + 1}"

    # تنظیم هوشمند عرض ستون‌ها
    for c_idx in range(1, len(headers) + 1):
        col_letter = get_column_letter(c_idx)
        max_len = len(str(headers[c_idx - 1]))
        for r_i in range(2, min(len(rows) + 2, 200)):
            v = ws.cell(row=r_i, column=c_idx).value
            if v is not None:
                max_len = max(max_len, min(48, len(str(v))))
        ws.column_dimensions[col_letter].width = max(11, max_len + 4)


def export_full_excel_report(
    filepath: str | Path,
    project_name: str = "SteelConnPro_Project",
    typ_summary: Optional[TypificationSummary] = None,
    pz_results: Optional[List[JointPanelZoneResult]] = None,
    scwb_results: Optional[List[JointSCWBResult]] = None,
    stiffener_results: Optional[List[BeamWebReinforcementResult]] = None,
    beam_bracing_results: Optional[List[Any]] = None,
    stair_package: Optional[Any] = None,
    simple_summary: Optional[Any] = None,
    simple_bolted_summary: Optional[Any] = None,
    continuous_summary: Optional[Any] = None,
    composite_floor_report: Optional[Any] = None,
    base_plate_summary: Optional[Any] = None,
    column_splice_summary: Optional[Any] = None,
    bracing_summary: Optional[Any] = None,
    bom_report: Optional[ProjectBOMReport] = None,
) -> Path:
    """تولید فایل اکسل جامع پروژه با شیت‌های مجزا برای تیپ‌ها، اعضا، چشمه اتصال، SCWB، سخت‌کننده و BOM."""
    log = get_logger("ExcelExporter")
    out_path = Path(filepath)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    with debug_step(f"تولید فایل اکسل جامع: {out_path.name}", "ExcelExporter"):
        wb = Workbook()

        # ======================================================================
        # شیت ۱: داشبورد خلاصه پروژه
        # ======================================================================
        ws_sum = wb.active
        ws_sum.title = "Summary"
        sum_rows = [
            ["Project Name", project_name],
            ["Total Beams Designed", typ_summary.total_beams_designed if typ_summary else 0],
            ["Final Connection Types", typ_summary.total_types_created if typ_summary else 0],
            ["Typification Reduction (%)", typ_summary.reduction_ratio_pct if typ_summary else 0.0],
            ["Simple Pinned Ends Designed", simple_summary.total_pinned_ends if simple_summary else 0],
            ["Simple Connection Types", simple_summary.total_types if simple_summary else 0],
            ["Simple Types Passed", simple_summary.passed_types if simple_summary else 0],
            ["Simple Bolted Types", simple_bolted_summary.total_types if simple_bolted_summary else 0],
            ["Simple Bolted Types Passed", simple_bolted_summary.passed_types if simple_bolted_summary else 0],
            ["Panel Zone Joints Checked", len(pz_results) if pz_results else 0],
            ["Joints Needing Doubler Plate", sum(1 for j in (pz_results or []) if j.max_t_doubler_x_mm > 0 or j.max_t_doubler_y_mm > 0)],
            ["Joints Needing Continuity Plate", sum(1 for j in (pz_results or []) if j.max_t_continuity_mm > 0)],
            ["SCWB Joints Checked", len(scwb_results) if scwb_results else 0],
            ["SCWB Passed", sum(1 for s in (scwb_results or []) if s.overall_ok)],
            ["SCWB Failed", sum(1 for s in (scwb_results or []) if not s.overall_ok)],
            ["Total Plate Sheets", bom_report.total_sheets if bom_report else 0],
            ["Total Net Plate Weight (kg)", bom_report.total_net_plate_kg if bom_report else 0.0],
            ["Total Gross Plate Weight (kg)", bom_report.total_gross_plate_kg if bom_report else 0.0],
            ["Overall Plate Waste (%)", bom_report.overall_waste_pct if bom_report else 0.0],
            ["Total Bolts Count", sum(bom_report.bolts_summary.values()) if bom_report else 0],
        ]
        _style_table_sheet(ws_sum, ["Metric", "Value"], sum_rows)

        # ======================================================================
        # شیت ۲: خلاصه تیپ‌های اتصال
        # ======================================================================
        if typ_summary and typ_summary.types:
            ws_types = wb.create_sheet("Connection_Types")
            headers = [
                "Type ID", "Conn Type", "Ductility", "Beam Section", "Dir", "Qty",
                "Governing Beam", "L_min (m)", "qu_env (kN/m)", "Mf (kN·m)", "Vf (kN)",
                "sh (mm)", "Max DCR", "Status", "Flange Details", "Web Details", "Warnings",
            ]
            rows = []
            for grp in typ_summary.types:
                r = grp.design_result
                if r is None:
                    continue
                fl, wb_d = r.flange_connection, r.web_connection
                if r.conn_type == "RBS":
                    fl_txt = f"a={r.geometry['a_mm']:.0f}, b={r.geometry['b_mm']:.0f}, c={r.geometry['c_mm']:.0f}, R={r.geometry['R_mm']:.0f} mm"
                    wb_txt = f"{wb_d.get('web_mode','')}: {wb_d.get('bolt_count',0)}x{wb_d.get('bolt_type','')} t={wb_d.get('plate_thickness_mm',0):.0f}mm"
                elif r.conn_type == "BFP":
                    fl_txt = f"PL t={fl['plate_thickness_mm']:.0f} L={fl['plate_length_mm']:.0f} | {fl['total_bolt_count']}x{fl['bolt_type']}"
                    wb_txt = f"PL {wb_d.get('plate_height_mm',0):.0f}x{wb_d.get('plate_width_mm',0):.0f}x{wb_d.get('plate_thickness_mm',0):.0f} | {wb_d.get('bolt_rows',wb_d.get('bolt_count',0))}x{wb_d.get('bolt_cols',1)} {wb_d.get('bolt_type','')} @{wb_d.get('bolt_spacing_mm',0):.0f} aw={wb_d.get('weld_aw_mm',0):.0f}"
                elif r.conn_type == "WFP":
                    pt, pb = fl["plate_top"], fl["plate_bottom"]
                    fl_txt = f"Top: t={pt['t_mm']:.0f} b1={pt['b1_mm']:.0f}/b2={pt['b2_mm']:.0f} | Bot: t={pb['t_mm']:.0f} b3={pb['b3_mm']:.0f} | L={pt['L_final_mm']:.0f}"
                    wb_txt = f"2{wb_d.get('selected_profile','')} L={wb_d.get('length_mm',0):.0f} aw={wb_d.get('awa_mm',0):.0f}/{wb_d.get('awb_mm',0):.0f}"
                else:
                    fl_txt = f"Top t={fl['tp_top_mm']:.0f}, Bot t={fl['tp_bottom_mm']:.0f}, L={fl['plate_total_length_mm']:.0f} | {fl['n_bolts_per_side']}x{fl['bolt_type']}/side | Stub={fl['stub_length_cm']:.0f}cm"
                    wb_txt = f"Splice t={wb_d.get('splice_plate_thickness_mm',0):.0f} ({wb_d.get('bolt_count_per_side',0)}x{wb_d.get('bolt_type','')}/side) | ColTab t={wb_d.get('col_shear_tab_thickness_mm',0):.0f}"

                rows.append([
                    grp.type_id, grp.conn_type, grp.ductility, grp.beam_section, grp.direction, grp.member_count,
                    grp.governing_beam_tag, round(grp.min_length_real_m, 2), round(grp.envelope_qu_used_kN_m, 2),
                    r.demands.get("Mf_kNm", 0), r.demands.get("Vf_kN", 0), round(r.sh_m * 1000.0, 1),
                    r.max_dcr, "PASS" if r.all_checks_ok else "CHECK",
                    fl_txt, wb_txt, " | ".join(r.warnings),
                ])
            _style_table_sheet(ws_types, headers, rows, status_col_indices=[14])

            # شیت ۳: نگاشت تک‌تک تیرها به تیپ‌ها
            ws_asg = wb.create_sheet("Beam_Assignment")
            asg_headers = ["Story", "Beam Label", "Unique Name", "Section", "Dir", "Type ID", "Conn Type", "sh (mm)", "Status"]
            asg_rows = []
            for bm_name, r in typ_summary.beam_results.items():
                asg_rows.append([
                    r.story, r.beam_label, bm_name, r.beam_section, r.direction,
                    r.type_id, r.conn_type, round(r.sh_m * 1000.0, 1),
                    "PASS" if r.all_checks_ok else "CHECK",
                ])
            asg_rows.sort(key=lambda x: (str(x[0]), str(x[5]), str(x[1])))
            _style_table_sheet(ws_asg, asg_headers, asg_rows, status_col_indices=[9])

        # ======================================================================
        # شیت ۴: چشمه اتصال (ورق مضاعف و ورق پیوستگی)
        # ======================================================================
        if pz_results:
            ws_pz = wb.create_sheet("PanelZone_Continuity")
            pz_headers = [
                "Joint", "Story", "Roof?", "Bottom Col", "Bottom Section", "Above Section",
                "Vup_X (kN)", "Rn_PZ_X (kN)", "Doubler_X (mm)", "ContPlate_X (mm)",
                "Vup_Y (kN)", "Rn_PZ_Y (kN)", "Doubler_Y (mm)", "ContPlate_Y (mm)", "ContPlate_Max (mm)",
                "CFT?", "V_conc_PZ (kN)", "Continuity Mode", "CFT Pour Hole (mm)",
            ]
            pz_rows = []
            for j in pz_results:
                dx, dy = j.dir_x, j.dir_y
                pz_rows.append([
                    j.joint_name, j.story, "Yes" if j.is_roof else "No",
                    j.bottom_col_label, j.bottom_col_section, j.above_col_section,
                    dx.vup_kN if (dx and dx.has_beams) else 0,
                    dx.rn_panel_zone_kN if (dx and dx.has_beams) else 0,
                    j.max_t_doubler_x_mm,
                    dx.t_continuity_selected_mm if (dx and dx.has_beams) else 0,
                    dy.vup_kN if (dy and dy.has_beams) else 0,
                    dy.rn_panel_zone_kN if (dy and dy.has_beams) else 0,
                    j.max_t_doubler_y_mm,
                    dy.t_continuity_selected_mm if (dy and dy.has_beams) else 0,
                    j.max_t_continuity_mm,
                    "Yes" if ((dx and getattr(dx, 'is_cft', False)) or (dy and getattr(dy, 'is_cft', False))) else "No",
                    max(getattr(dx, 'v_conc_pz_kN', 0.0) if dx else 0.0, getattr(dy, 'v_conc_pz_kN', 0.0) if dy else 0.0),
                    (dx.continuity_mode if (dx and dx.continuity_plate_needed) else (dy.continuity_mode if (dy and dy.continuity_plate_needed) else "NONE")),
                    max(getattr(dx, 'cft_pour_hole_diam_mm', 0.0) if dx else 0.0, getattr(dy, 'cft_pour_hole_diam_mm', 0.0) if dy else 0.0),
                ])
            _style_table_sheet(ws_pz, pz_headers, pz_rows, warn_gt0_cols=[9, 10, 13, 14, 15])

        # ======================================================================
        # شیت ۵: کنترل تیر ضعیف - ستون قوی (SCWB)
        # ======================================================================
        if scwb_results:
            ws_sc = wb.create_sheet("SCWB_Check")
            sc_headers = [
                "Joint", "Story", "Roof?", "Bottom Col", "Bottom Section", "Above Section",
                "Mpc*_X", "Mpb*_X", "Ratio_X", "OK_X",
                "Mpc*_Y", "Mpb*_Y", "Ratio_Y", "OK_Y", "Overall",
                "CFT Composite?", "Mpc_SteelOnly_X", "Mpc_SteelOnly_Y", "Note",
            ]
            sc_rows = []
            for s in scwb_results:
                dx, dy = s.dir_x, s.dir_y
                sc_rows.append([
                    s.joint_name, s.story, "Yes" if s.is_roof else "No",
                    s.bottom_col_label, s.bottom_col_section, s.above_col_section,
                    dx.sum_mpc_star_kNm if (dx and dx.has_beams) else "-",
                    dx.sum_mpb_star_kNm if (dx and dx.has_beams) else "-",
                    dx.ratio if (dx and dx.ratio is not None) else "-",
                    ("OK" if dx.is_ok else "NG") if (dx and dx.is_ok is not None) else "-",
                    dy.sum_mpc_star_kNm if (dy and dy.has_beams) else "-",
                    dy.sum_mpb_star_kNm if (dy and dy.has_beams) else "-",
                    dy.ratio if (dy and dy.ratio is not None) else "-",
                    ("OK" if dy.is_ok else "NG") if (dy and dy.is_ok is not None) else "-",
                    "OK" if s.overall_ok else "NG",
                    "Yes" if ((dx and getattr(dx, 'is_cft_composite', False)) or (dy and getattr(dy, 'is_cft_composite', False))) else "No",
                    getattr(dx, 'mpc_steel_only_sum_kNm', '-') if (dx and dx.has_beams and getattr(dx, 'is_cft_composite', False)) else "-",
                    getattr(dy, 'mpc_steel_only_sum_kNm', '-') if (dy and dy.has_beams and getattr(dy, 'is_cft_composite', False)) else "-",
                    " | ".join(n for n in (dx.note if dx else '', dy.note if dy else '') if n),
                ])
            _style_table_sheet(ws_sc, sc_headers, sc_rows, status_col_indices=[10, 14, 15])

        # ======================================================================
        # شیت ۶: کنترل سخت‌کننده عرضی و ورق مضاعف تیرها
        # ======================================================================
        if stiffener_results:
            ws_st = wb.create_sheet("Beam_Stiffeners")
            st_headers = [
                "Story", "Beam Label", "Section", "h/tw", "Cv1", "Vu (kN)", "Vn_unstiff (kN)",
                "Recommendation", "Stiffener (b×t @ a mm)", "Doubler (sides×t mm)", "Notes",
            ]
            st_rows = []
            for r in stiffener_results:
                st_spec = f"{r.stiffener_width_mm:.0f}x{r.stiffener_thickness_mm:.0f} @ {r.stiffener_spacing_mm:.0f}" if r.need_transverse_stiffener else "-"
                dp_spec = f"{r.doubler_sides}x PL{r.doubler_thickness_each_mm:.0f}" if r.need_web_doubler else "-"
                st_rows.append([
                    r.story, r.beam_label, r.beam_section, r.h_over_tw, r.cv1_unstiffened,
                    r.vu_demand_kN, r.vn_unstiffened_kN, r.recommendation, st_spec, dp_spec, " | ".join(r.notes),
                ])
            _style_table_sheet(ws_st, st_headers, st_rows, status_col_indices=[8])

        # ======================================================================
        # شیت ۷: لیستوفر ورق‌ها، شیت‌ها، پیچ‌ها و پیشنهادهای کاهش پرت
        # ======================================================================
        if bom_report:
            ws_bom = wb.create_sheet("BOM_Nesting")
            bom_headers = [
                "Thickness (mm)", "Sheet Size (mm)", "Pieces", "Sheets",
                "Net Weight (kg)", "Gross Weight (kg)", "Waste (kg)", "Waste (%)",
                "Last Sheet Util (%)", "Alternative Sheet Suggestion",
            ]
            bom_rows = [
                [
                    n.thickness_mm, f"{n.sheet_length_mm:.0f}x{n.sheet_width_mm:.0f}",
                    n.total_pieces, n.sheets_required, n.net_weight_kg, n.gross_weight_kg,
                    n.waste_weight_kg, n.waste_pct, n.last_sheet_util_pct, n.best_alt_sheet_note,
                ]
                for n in bom_report.nesting_by_thickness
            ]
            bom_rows.append([
                "TOTAL", f"{bom_report.sheet_length_mm:.0f}x{bom_report.sheet_width_mm:.0f}",
                sum(n.total_pieces for n in bom_report.nesting_by_thickness),
                bom_report.total_sheets, bom_report.total_net_plate_kg, bom_report.total_gross_plate_kg,
                bom_report.total_waste_kg, bom_report.overall_waste_pct, "-", "",
            ])
            _style_table_sheet(ws_bom, bom_headers, bom_rows)

            # جدول پیچ‌ها و پیشنهادهای تجمیع در پایین همان شیت
            r_cur = len(bom_rows) + 4
            ws_bom.cell(row=r_cur, column=1, value="Bolts Summary").font = _FONT_BOLD
            r_cur += 1
            for b_key, b_qty in bom_report.bolts_summary.items():
                ws_bom.cell(row=r_cur, column=1, value=b_key).font = _FONT_BODY
                ws_bom.cell(row=r_cur, column=2, value=b_qty).font = _FONT_BOLD
                r_cur += 1

            if bom_report.consolidation_suggestions:
                r_cur += 1
                ws_bom.cell(row=r_cur, column=1, value="Thickness Consolidation Suggestions").font = _FONT_BOLD
                r_cur += 1
                for sug in bom_report.consolidation_suggestions:
                    ws_bom.cell(row=r_cur, column=1, value=f"{sug.from_thickness_mm:.0f}mm -> {sug.to_thickness_mm:.0f}mm").font = _FONT_BOLD
                    ws_bom.cell(row=r_cur, column=2, value=f"-{sug.sheets_saved} sheet / -{sug.gross_weight_saved_kg:.0f} kg").font = _FONT_OK
                    ws_bom.cell(row=r_cur, column=3, value=sug.note).font = _FONT_BODY
                    r_cur += 1

        if beam_bracing_results:
            ws_fb = wb.create_sheet("Beam_Bracing")
            fb_h = ["Story", "Beam", "Section", "Span (m)", "Lb,max (m)", "Actual Lb (m)", "Needed", "n_Braces", "Profile", "Pu (kN)", "Weld aw/L", "Embed PL", "Studs", "Max DCR", "Status"]
            fb_r = []
            for b in beam_bracing_results:
                w_t = f"{b.weld_aw_mm:.0f}/{b.weld_length_sel_mm:.0f}" if b.bracing_needed else "-"
                e_t = f"{b.embed_plate_l_mm:.0f}x{b.embed_plate_w_mm:.0f}x{b.embed_plate_t_mm:.0f}" if b.bracing_needed else "-"
                s_t = f"{b.stud_count}xM{b.stud_diam_mm:.0f}" if b.bracing_needed else "-"
                fb_r.append([b.story, b.beam_label, b.beam_section, round(b.span_L_m, 2), round(b.lb_max_m, 2), round(b.actual_lb_m, 2), "YES" if b.bracing_needed else "NO", b.n_braces, b.selected_profile, round(b.pu_axial_kN, 2), w_t, e_t, s_t, round(b.max_dcr, 3), "OK" if b.is_ok else "NG"])
            _style_table_sheet(ws_fb, fb_h, fb_r, status_col_indices=[15])

        if stair_package is not None:
            ws_st2 = wb.create_sheet("Staircase")
            st_h = ["Type ID", "Count", "Stories", "Height (m)", "Layout", "Risers (hxb cm)", "Stringer", "Landing Beam", "Max DCR", "Status"]
            st_r = []
            for tg in (getattr(stair_package, "story_types", None) or []):
                h_t = f"{tg.height_min_m:.2f}" if abs(tg.height_max_m - tg.height_min_m) < 0.01 else f"{tg.height_min_m:.2f}-{tg.height_max_m:.2f}"
                rn = tg.stories[0] if len(tg.stories) == 1 else f"{tg.stories[0]}..{tg.stories[-1]}"
                st_r.append([tg.type_id, tg.story_count, rn, h_t, tg.stair_layout, f"{tg.n_risers_total} ({tg.riser_h_cm:.1f}x{tg.tread_b_cm:.0f})", tg.stringer_profile, tg.landing_beam_profile, round(tg.max_dcr, 3), "OK" if tg.is_ok else "NG"])
            if not st_r:
                a_s, s_s, lb_s = stair_package.architecture, stair_package.stringer, stair_package.landing_beam
                st_r.append(["ST-T1", len(a_s.story_levels) or 1, "Typical", f"{a_s.story_height_m:.2f}", a_s.stair_layout, f"{a_s.n_risers_total} ({a_s.riser_h_cm:.1f}x{a_s.tread_b_cm:.0f})", s_s.profile_name, lb_s.profile_name, round(s_s.max_dcr, 3), "OK" if stair_package.all_checks_ok else "CHECK"])
            _style_table_sheet(ws_st2, st_h, st_r, status_col_indices=[10])


        # ======================================================================
        # شیت اتصالات ساده (مفصلی) جوشی: خلاصه تیپ‌ها + فهرست کل انتهاهای مفصلی
        # ======================================================================
        if simple_summary is not None and getattr(simple_summary, "types", None):
            ws_st = wb.create_sheet("Simple_Types")
            st_headers = [
                "Type ID", "Conn Type", "Beam Section", "Support", "Coped", "Skew (deg)",
                "Qty (Ends)", "Ru Min (kN)", "Ru Max (kN)", "Primary Spec", "Weld Spec",
                "Electrode", "Steel", "Max DCR", "Status", "Notes",
            ]
            st_rows = []
            for g in simple_summary.types:
                dr = g.design_result
                if dr is None:
                    continue
                aud = getattr(g, "member_audit", None)
                ok_all = dr.all_checks_ok and (not aud or aud.get("failed", 0) == 0)
                notes_txt = " | ".join((dr.warnings or [])[:2])
                st_rows.append([
                    g.type_id, g.conn_type, g.beam_section, g.support_kind,
                    "YES" if g.is_coped_top else "NO", g.skew_bucket_deg,
                    g.end_count, round(g.min_ru_kN, 1), round(g.max_ru_kN, 1),
                    dr.primary_spec, dr.weld_spec, dr.electrode, dr.steel_grade,
                    round(dr.max_dcr, 3), "OK" if ok_all else "CHECK", notes_txt,
                ])
            _style_table_sheet(ws_st, st_headers, st_rows, status_col_indices=[15])

            ws_sm = wb.create_sheet("Simple_Members")
            sm_headers = [
                "Story", "Beam Label", "End", "Beam Section", "Support Kind",
                "Support Section", "Coped", "Skew (deg)", "Ru (kN)", "Demand Source",
                "Type ID", "Conn Type", "Status",
            ]
            sm_rows = []
            type_map = {g.type_id: g for g in simple_summary.types}
            for ekey, dm in sorted(simple_summary.end_demands.items(), key=lambda kv: (kv[1].story, kv[1].beam_label, kv[1].end_tag)):
                tid = simple_summary.end_to_type_id.get(ekey, "-")
                grp = type_map.get(tid)
                ok_m = bool(grp and grp.design_result and grp.design_result.all_checks_ok)
                sm_rows.append([
                    dm.story, dm.beam_label, dm.end_tag, dm.beam_section,
                    dm.support_kind, dm.support_section or "-",
                    "YES" if dm.is_coped_top else "NO", round(dm.skew_angle_deg, 1),
                    round(dm.ru_kN, 1), dm.demand_source,
                    tid, grp.conn_type if grp else "-", "OK" if ok_m else "CHECK",
                ])
            _style_table_sheet(ws_sm, sm_headers, sm_rows, status_col_indices=[13])

        _append_simple_bolted_sheets(wb, simple_bolted_summary)
        _append_continuous_sheets(wb, continuous_summary)
        _append_composite_floor_sheets(wb, composite_floor_report)
        _append_base_plate_sheets(wb, base_plate_summary)
        _append_column_splice_sheets(wb, column_splice_summary)
        _append_bracing_sheets(wb, bracing_summary)

        wb.save(out_path)
        log.info(f"✔ فایل اکسل جامع ذخیره شد: {out_path}")
    return out_path


def _append_simple_bolted_sheets(wb: Any, simple_bolted_summary: Any) -> None:
    """افزودن ۳ شیت تخصصی اتصالات مفصلی پیچی (Bolted_Types، Bolted_Members و Bolted_BOM) به Workbook اکسل."""
    if simple_bolted_summary is None or not getattr(simple_bolted_summary, "types", None):
        return

    ws_bt = wb.create_sheet("Bolted_Types")
    bt_headers = [
        "Type ID", "Conn Type", "Beam Section", "Support", "Coped", "Skew (deg)",
        "Qty (Ends)", "Ru Min (kN)", "Ru Max (kN)", "Primary Spec", "Bolt Spec",
        "Behavior", "Hole", "Weld Spec", "Steel", "Max DCR", "Audit Failed", "Status",
    ]
    bt_rows = []
    bom_agg: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for g in simple_bolted_summary.types:
        dr = g.design_result
        if dr is None:
            continue
        ok_all = dr.all_checks_ok and (getattr(g, "audit_failed_count", 0) == 0)
        bt_rows.append([
            g.type_id, g.conn_type, g.beam_section, g.support_kind,
            "YES" if g.is_coped_top else "NO", g.skew_bucket_deg,
            g.end_count, round(g.min_ru_kN, 1), round(g.max_ru_kN, 1),
            dr.primary_spec, dr.bolt_spec, dr.bolt_behavior, dr.hole_type,
            dr.weld_spec, dr.steel_grade, round(dr.max_dcr, 3),
            getattr(g, "audit_failed_count", 0), "OK" if ok_all else "CHECK",
        ])
        for bi in (dr.bom_items or []):
            nm = str(bi.get("item", ""))
            mat = str(bi.get("material", dr.steel_grade))
            qty = int(bi.get("qty", 0)) * g.end_count
            ln = float(bi.get("length_mm", 0.0) or 0.0)
            key = (nm, mat)
            if key not in bom_agg:
                bom_agg[key] = {"qty": 0, "total_len_m": 0.0}
            bom_agg[key]["qty"] += qty
            bom_agg[key]["total_len_m"] += (qty * ln) / 1000.0
    _style_table_sheet(ws_bt, bt_headers, bt_rows, status_col_indices=[18])

    ws_bm = wb.create_sheet("Bolted_Members")
    bm_headers = [
        "Story", "Beam Label", "End", "Beam Section", "Support Kind",
        "Support Section", "Coped", "Skew (deg)", "Ru (kN)", "Demand Source",
        "Type ID", "Conn Type", "Bolt Spec", "Status",
    ]
    bm_rows = []
    type_map = {g.type_id: g for g in simple_bolted_summary.types}
    for ekey, dm in sorted(simple_bolted_summary.end_demands.items(), key=lambda kv: (kv[1].story, kv[1].beam_label, kv[1].end_tag)):
        tid = simple_bolted_summary.end_to_type_id.get(ekey, "-")
        grp = type_map.get(tid)
        dr = grp.design_result if grp else None
        ok_m = bool(dr and dr.all_checks_ok)
        bm_rows.append([
            dm.story, dm.beam_label, dm.end_tag, dm.beam_section,
            dm.support_kind, dm.support_section or "-",
            "YES" if dm.is_coped_top else "NO", round(dm.skew_angle_deg, 1),
            round(dm.ru_kN, 1), dm.demand_source,
            tid, grp.conn_type if grp else "-", dr.bolt_spec if dr else "-",
            "OK" if ok_m else "CHECK",
        ])
    _style_table_sheet(ws_bm, bm_headers, bm_rows, status_col_indices=[14])

    ws_bb = wb.create_sheet("Bolted_BOM")
    bb_headers = ["Item / Bolt / Plate", "Material / Grade", "Total Qty (pcs)", "Total Length (m)"]
    bb_rows = [
        [nm, mat, val["qty"], round(val["total_len_m"], 2)]
        for (nm, mat), val in sorted(bom_agg.items(), key=lambda kv: ("پیچ" not in kv[0][0], -kv[1]["qty"]))
    ]
    _style_table_sheet(ws_bb, bb_headers, bb_rows)


def export_simple_bolted_excel(
    simple_bolted_summary: Any,
    output_path: str | Path,
    project_name: str = "SteelConnPro_Project",
) -> Path:
    """تولید فایل اکسل مستقل و کامل اتصالات مفصلی پیچی (خلاصه تیپ‌ها، لیست اعضا و متره پیچ و ورق)."""
    log = get_logger("ExcelExporter")
    out_path = Path(output_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with debug_step(f"تولید فایل Excel اتصالات مفصلی پیچی: {out_path.name}", "ExcelExporter"):
        wb = Workbook()
        ws0 = wb.active
        ws0.title = "Bolted_Summary"
        cfg = simple_bolted_summary.config
        s_rows = [
            ["Project Name", project_name],
            ["Design Code", "Mabhas 10 (1401) / AISC 360 LRFD (Part 10)"],
            ["Bolt Grade / Behavior / Hole", f"{cfg.bolt_grade} / {cfg.bolt_behavior} / {cfg.hole_type}"],
            ["Electrode / Steel Grade", f"{cfg.electrode} / {cfg.steel_grade}"],
            ["Total Pinned Ends", simple_bolted_summary.total_pinned_ends],
            ["Beam-to-Column Ends", simple_bolted_summary.total_beam_to_col_ends],
            ["Beam-to-Beam Ends", simple_bolted_summary.total_beam_to_beam_ends],
            ["Skewed Ends (>3 deg)", simple_bolted_summary.total_skewed_ends],
            ["Total Bolted Types", simple_bolted_summary.total_types],
            ["Types Passed (OK)", simple_bolted_summary.passed_types],
            ["Types Check (NG)", simple_bolted_summary.failed_types],
            ["Typification Reduction (%)", f"{simple_bolted_summary.reduction_pct:.1f}%"],
        ]
        _style_table_sheet(ws0, ["Parameter", "Value"], s_rows)
        _append_simple_bolted_sheets(wb, simple_bolted_summary)
        wb.save(out_path)
        log.info(f"✔ فایل اکسل اتصالات مفصلی پیچی ذخیره شد: {out_path}")
    return out_path

def _append_continuous_sheets(wb: Any, continuous_summary: Any) -> None:
    """افزودن ۳ شیت تخصصی اتصالات پیوسته تیر روی تیر (Continuous_Types, Continuous_Crossings, Continuous_BOM)."""
    if continuous_summary is None or not getattr(continuous_summary, "types", None):
        return

    ws_t = wb.create_sheet("Continuous_Types")
    t_headers = [
        "Type ID", "Alt Mode", "Main Section", "Cross Section", "Count",
        "Angle (deg)", "Mu (kN.m)", "Vu (kN)", "Steel", "Primary Spec", "Weld Spec",
        "Weight/Conn (kg)", "Total Weight (kg)", "Max D/C", "Status",
    ]
    t_rows = []
    for g in continuous_summary.types:
        dr = g.design_result
        if dr is None:
            continue
        w_one = float((dr.calcs or {}).get("total_weight_kg", 0.0) or 0.0)
        cnt = len(g.crossing_ids)
        t_rows.append([
            g.type_id, g.alt_mode, g.main_section, g.cross_section, cnt,
            round(dr.demand.angle_deg, 1), round(g.governing_mu_kNm, 2), round(g.governing_vu_kN, 2),
            dr.steel_grade, dr.primary_spec, dr.weld_spec,
            round(w_one, 2), round(w_one * cnt, 2), round(dr.max_dcr, 3),
            "OK" if dr.all_checks_ok else "CHECK",
        ])
    _style_table_sheet(ws_t, t_headers, t_rows, status_col_indices=[15])

    ws_c = wb.create_sheet("Continuous_Crossings")
    c_headers = [
        "Crossing ID", "Story", "Type ID", "Alt Mode",
        "Main Beam", "Main Section", "Cross Beam", "Cross Section",
        "Angle (deg)", "Mu (kN.m)", "Vu (kN)", "Source",
    ]
    c_rows = []
    for cid, dm in sorted(continuous_summary.crossing_demands.items(), key=lambda kv: (kv[1].story, kv[1].cross_beam_label)):
        tid = continuous_summary.crossing_to_type_id.get(cid, "-")
        c_rows.append([
            cid, dm.story, tid, dm.alt_mode,
            dm.main_beam_label, dm.main_section, dm.cross_beam_label, dm.cross_section,
            round(dm.angle_deg, 1), round(dm.mu_kNm, 2), round(dm.vu_kN, 2), dm.demand_source,
        ])
    _style_table_sheet(ws_c, c_headers, c_rows)

    ws_b = wb.create_sheet("Continuous_BOM")
    b_headers = ["Type ID", "Conn Count", "Part", "Profile", "Length (mm)", "Qty/Conn", "Total Qty", "Steel", "Total Weight (kg)"]
    b_rows = []
    for g in continuous_summary.types:
        dr = g.design_result
        if dr is None:
            continue
        cnt = len(g.crossing_ids)
        for it in (dr.bom_items or []):
            b_rows.append([
                g.type_id, cnt, it["part"], it["profile"], int(it["length_mm"]),
                int(it["qty"]), int(it["qty"]) * cnt, it["steel"], round(float(it["weight_kg"]) * cnt, 2),
            ])
    _style_table_sheet(ws_b, b_headers, b_rows)


def export_continuous_beam_excel(
    continuous_summary: Any,
    output_path: str | Path,
    project_name: str = "SteelConnPro_Project",
) -> Path:
    """تولید فایل Excel مستقل اتصالات پیوسته تیر روی تیر (تیپ‌ها، تقاطع‌ها و لیستوفر BOM)."""
    log = get_logger("ExcelExporter")
    out_p = Path(output_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    with debug_step(f"تولید فایل Excel اتصالات پیوسته تیر: {out_p.name}", "ExcelExporter"):
        wb = Workbook()
        ws0 = wb.active
        ws0.title = "Continuous_Summary"
        s_rows = [
            ["Project Name", project_name],
            ["Design Code", "Mabhas 10 (1401) / AISC 360 LRFD"],
            ["Total Continuous Crossings", continuous_summary.total_crossings],
            ["Alt 1 (Different Depth)", continuous_summary.total_alt1],
            ["Alt 2 (Equal Depth)", continuous_summary.total_alt2],
            ["Total Types", continuous_summary.total_types],
            ["Types Passed (OK)", continuous_summary.ok_types],
            ["Types Check (NG)", continuous_summary.ng_types],
        ]
        _style_table_sheet(ws0, ["Parameter", "Value"], s_rows)
        _append_continuous_sheets(wb, continuous_summary)
        wb.save(out_p)
        log.info(f"✔ فایل اکسل اتصالات پیوسته تیر ذخیره شد: {out_p}")
    return out_p
def _append_composite_floor_sheets(wb: Any, composite_floor_report: Any) -> None:
    """افزودن ۲ شیت تخصصی اعضای مختلط سقف و ستون‌های CFT (بخش ۱۰-۲-۸-۱۰)."""
    if composite_floor_report is None:
        return
    beams = list(getattr(composite_floor_report, "beams", None) or [])
    cfts = list(getattr(composite_floor_report, "cft_columns", None) or [])

    if beams:
        ws_cb = wb.create_sheet("Composite_Beams")
        headers = [
            "Story", "Beam", "Section", "Support", "L (m)", "be (mm)", "Deck Dir",
            "Web Class", "Action", "Composite %", "PNA",
            "Mu_const (kN.m)", "phiMn_bare (kN.m)", "DCR_const",
            "Mu+ (kN.m)", "phiMn+ (kN.m)", "DCR_flex",
            "Vu (kN)", "phiVn (kN)", "DCR_shear",
            "dL (mm)", "dL_lim (mm)", "dTot (mm)", "dTot_lim (mm)", "DCR_defl",
            "Connector", "Qn (kN)", "N_total", "Spacing (mm)", "PZ_end (mm)",
            "Ieq (cm4)", "Max D/C", "Status",
        ]
        rows = []
        for r in beams:
            rows.append([
                r.story, r.beam_label, r.beam_section, r.pin_status, r.length_m, r.b_eff_mm, r.deck_orientation,
                r.web_class, r.composite_action, round(r.composite_ratio * 100.0, 1), r.pna_location,
                r.mu_const_kNm, r.phi_mn_bare_kNm, r.dcr_const,
                r.mu_pos_kNm, r.phi_mn_pos_kNm, r.dcr_flexure,
                r.vu_kN, r.phi_vn_kN, r.dcr_shear,
                r.deflection_live_mm, r.deflection_live_lim_mm, r.deflection_tot_mm, r.deflection_tot_lim_mm, r.dcr_deflection,
                r.connector_label, r.qn_single_kN, r.n_total_beam, r.spacing_mm, r.protected_zone_end_mm,
                r.i_eq_cm4, r.max_dcr, "OK" if r.is_ok else "NG",
            ])
        _style_table_sheet(ws_cb, headers, rows, status_col_indices=[32])

    if cfts:
        ws_cf = wb.create_sheet("CFT_Columns")
        c_headers = [
            "Story", "Column", "Section", "Shape", "H (mm)", "B (mm)", "t (mm)",
            "f'c (MPa)", "Fy (MPa)", "As/Ag (%)", "Axial Class", "phiPn (kN)", "phiPt (kN)",
            "EIeff (kN.m2)", "C3", "phiRn_bond (kN)",
            "H_pour (m)", "p_hydro (kPa)", "Sigma_max (MPa)", "0.5Fy (MPa)", "DCR_stress",
            "Delta_max (mm)", "L/2000 (mm)", "DCR_defl", "H_pour_max (m)", "Status",
        ]
        c_rows = []
        for c in cfts:
            c_rows.append([
                c.story, c.col_label, c.section_name, c.shape_kind, c.h_mm, c.b_mm, c.t_mm,
                c.fc_mpa, c.fy_mpa, c.as_ratio_pct, c.axial_class, c.phi_pn_kN, c.phi_pt_kN,
                c.ei_eff_kNm2, c.c3_factor, c.phi_rn_bond_kN,
                c.pour_height_m, round(c.p_hydro_mpa * 1000.0, 2), c.sigma_max_mpa, c.sigma_allow_mpa, c.dcr_hydro_stress,
                c.delta_max_mm, c.delta_allow_mm, c.dcr_hydro_defl, c.max_safe_pour_height_m, "OK" if c.is_ok else "NG",
            ])
        _style_table_sheet(ws_cf, c_headers, c_rows, status_col_indices=[25])


def export_composite_floor_excel(
    composite_floor_report: Any,
    output_path: str | Path,
    project_name: str = "SteelConnPro_Project",
) -> Path:
    """تولید فایل اکسل مستقل اعضای مختلط سقف (Composite_Beams) و ستون‌های CFT (CFT_Columns)."""
    log = get_logger("ExcelExporter")
    out_p = Path(output_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    with debug_step(f"تولید فایل Excel اعضای مختلط سقف و CFT: {out_p.name}", "ExcelExporter"):
        wb = Workbook()
        ws0 = wb.active
        ws0.title = "Composite_Summary"
        s = composite_floor_report.summary_dict()
        cp = composite_floor_report.params
        s_rows = [
            ["Project Name", project_name],
            ["Design Code", "Mabhas 10 (1401) — Sec 10-2-8-10 (LRFD)"],
            ["Slab System", cp.slab_system],
            ["Concrete f'c (MPa)", cp.fc_mpa],
            ["Slab Top / Deck hr (mm)", f"{cp.slab_top_mm} / {cp.deck_hr_mm}"],
            ["Shear Connector Type", cp.connector_type],
            ["Composite Beams (OK / Total)", f"{s['beams_ok']} / {s['beams_total']}"],
            ["Total Shear Connectors", s["total_shear_connectors"]],
            ["CFT Columns (OK / Total)", f"{s['cft_ok']} / {s['cft_total']}"],
        ]
        _style_table_sheet(ws0, ["Parameter", "Value"], s_rows)
        _append_composite_floor_sheets(wb, composite_floor_report)
        wb.save(out_p)
        log.info(f"✔ فایل اکسل اعضای مختلط ذخیره شد: {out_p}")
    return out_p


def _append_base_plate_sheets(wb: Any, bp_summary: Any) -> None:
    """افزودن ۲ شیت تخصصی کف‌ستون‌ها (BasePlate_Types و BasePlate_Columns) به Workbook اکسل."""
    if bp_summary is None or not getattr(bp_summary, "types", None):
        return
    ws_t = wb.create_sheet("BasePlate_Types")
    t_hdr = [
        "Type ID", "Column Section", "Qty", "Fixity", "Method", "Regime",
        "Pu (kN)", "Meq (kN·m)", "Veq (kN)", "B×D×tp (mm)", "Fp (MPa)", "Y (mm)", "Tu (kN)",
        "Anchors", "Embed (mm)", "Stiffeners", "Shear Key", "Grout (mm)", "Weight/ea (kg)", "Max D/C", "Status",
    ]
    t_rows = []
    for grp in bp_summary.types:
        r = grp.design_result
        t_rows.append([
            grp.type_id, grp.section_name, grp.member_count, r.fixity_mode, r.bearing_method, r.regime,
            r.pu_design_kN, r.meq_design_kNm, r.veq_design_kN,
            f"{r.B_mm:.0f}×{r.D_mm:.0f}×{r.tp_mm:.0f}", r.Fp_mpa, r.Y_mm, r.Tu_kN,
            f"{r.n_anchors_total}Ø{r.anchor_diam_draw_mm:.0f} ({r.anchor_grade})", r.anchor_embed_mm,
            f"{r.stiffener_count_total}×PL{r.stiffener_thk_mm:.0f} (h={r.stiffener_height_mm:.0f})" if r.has_stiffeners else "-",
            f"{r.shear_key_profile} L={r.shear_key_length_mm:.0f}" if r.has_shear_key else "-",
            r.grout_mm, r.weight_steel_kg, r.max_dcr, "OK" if r.is_ok else "NG",
        ])
    _style_table_sheet(ws_t, t_hdr, t_rows, status_col_indices=[21])

    ws_c = wb.create_sheet("BasePlate_Columns")
    c_hdr = ["Type ID", "Column Label", "Column Name", "Column Section", "Stories", "Base Plate", "Anchors", "Status"]
    c_rows = []
    for grp in bp_summary.types:
        r = grp.design_result
        st_str = ", ".join(grp.stories[:4])
        for cn, cl in zip(grp.member_col_names, grp.member_col_labels):
            c_rows.append([
                grp.type_id, cl, cn, grp.section_name, st_str,
                f"PL {r.B_mm:.0f}×{r.D_mm:.0f}×{r.tp_mm:.0f}",
                f"{r.n_anchors_total}Ø{r.anchor_diam_draw_mm:.0f} ({r.anchor_grade})",
                "OK" if r.is_ok else "NG",
            ])
    _style_table_sheet(ws_c, c_hdr, c_rows, status_col_indices=[8])


def export_base_plate_excel(
    bp_summary: Any,
    filepath: str | Path,
    project_name: str = "SteelPro",
) -> Path:
    """تولید فایل Excel مستقل کف‌ستون‌ها."""
    from openpyxl import Workbook
    out_p = Path(filepath)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    ws0 = wb.active
    ws0.title = "BasePlate_Summary"
    p = bp_summary.params
    rows = [
        ["پروژه", project_name],
        ["تعداد کل ستون‌های پایه", bp_summary.total_base_columns],
        ["تعداد تیپ‌های کف‌ستون", len(bp_summary.types)],
        ["ستون‌های قبول / رد", f"{bp_summary.total_ok} / {bp_summary.total_ng}"],
        ["تعداد کل میل‌مهارها", bp_summary.total_anchors],
        ["وزن کل فولاد کف‌ستون‌ها (kg)", round(bp_summary.total_steel_weight_kg, 1)],
        ["روش تحلیل و تکیه‌گاه", f"{p.bearing_method} / {p.fixity_mode} | f'c={p.fc_mpa} MPa"],
    ]
    _style_table_sheet(ws0, ["پارامتر", "مقدار"], rows)
    _append_base_plate_sheets(wb, bp_summary)
    wb.save(out_p)
    return out_p
def _append_column_splice_sheets(wb: Any, cs_summary: Any) -> None:
    if cs_summary is None or not getattr(cs_summary, "types", None):
        return
    ws_t = wb.create_sheet("Column_Splice_Types")
    t_hdr = [
        "تیپ", "تعداد", "مقطع پایین", "مقطع بالا", "روش اجرا", "سیستم",
        "تبدیل مقطع / کله‌قندی", "ورق بال / CJP", "جوش بال", "ورق جان", "پیچ‌ها",
        "تراز درز (mm)", "Nu (kN)", "Mu (kN·m)", "Vu (kN)", "وزن واحد (kg)", "D/C", "وضعیت",
    ]
    t_rows = []
    for g in cs_summary.types:
        r = g.design_result
        if r is None:
            continue
        tr_s = f"کله‌قندی 1:6 L={r.taper_length_mm:.0f}" if r.has_taper_1_6 else (r.flange_filler_spec if r.flange_filler_t_mm > 0 else "هم‌سایز")
        t_rows.append([
            g.type_id, g.member_count, g.bot_section, g.top_section,
            r.splice_method, r.seismic_system, tr_s,
            r.flange_plate_spec,
            f"aw={r.flange_weld_aw_mm:.0f} ({r.flange_weld_electrode})" if r.splice_method == "INDIRECT_WELDED" else r.flange_weld_electrode,
            r.web_plate_spec,
            f"{r.total_bolts_per_splice}×{r.bolt_name}-{r.bolt_grade}" if r.splice_method == "INDIRECT_BOLTED" else "-",
            round(r.splice_elev_above_floor_mm, 0),
            round(r.Nu_design_kN, 1), round(r.Mu_design_kNm, 1), round(r.Vu_design_kN, 1),
            round(r.weight_steel_kg, 1), round(r.max_dcr, 3), "OK" if r.is_ok else "NG",
        ])
    _style_table_sheet(ws_t, t_hdr, t_rows, status_col_indices=[17])

    ws_m = wb.create_sheet("Column_Splice_Members")
    m_hdr = ["تیپ", "برچسب ستون", "طبقه پایین", "طبقه بالا", "X (m)", "Y (m)", "تراز کف (m)", "تراز درز (m)", "Nu (kN)", "Mu (kN·m)", "Vu (kN)", "D/C", "وضعیت"]
    m_rows = []
    for g in cs_summary.types:
        for m in (g.member_records or []):
            m_rows.append([
                g.type_id, m.get("label", ""), m.get("story_bot", ""), m.get("story_top", ""),
                m.get("x_m", 0), m.get("y_m", 0), m.get("z_floor_m", 0), m.get("z_splice_m", 0),
                m.get("Nu_kN", 0), m.get("Mu_kNm", 0), m.get("Vu_kN", 0),
                m.get("dcr", 0), "OK" if m.get("is_ok", True) else "NG",
            ])
    _style_table_sheet(ws_m, m_hdr, m_rows, status_col_indices=[12])


def export_column_splice_excel(
    cs_summary: Any,
    filepath: str | Path,
    project_name: str = "SteelPro",
) -> Path:
    """تولید فایل Excel مستقل وصله ستون‌ها."""
    from openpyxl import Workbook
    out_p = Path(filepath)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    ws0 = wb.active
    ws0.title = "ColumnSplice_Summary"
    p = cs_summary.params
    rows = [
        ["پروژه", project_name],
        ["تعداد کل موقعیت‌های وصله ستون", cs_summary.total_splices],
        ["تعداد تیپ‌های وصله ستون (CS)", len(cs_summary.types)],
        ["تغییر مقطع / شاخه ۱۲m", f"{cs_summary.total_section_changes} / {cs_summary.total_periodic_12m}"],
        ["تعداد کله‌قندی ۱:۶", cs_summary.total_taper_1_6],
        ["انتقال CFT به باکس خالی", getattr(cs_summary, "total_cft_to_steel", 0)],
        ["قبول / رد", f"{cs_summary.total_ok} / {cs_summary.total_ng}"],
        ["تعداد کل پیچ‌ها", cs_summary.total_bolts],
        ["وزن کل فولاد وصله‌ها (kg)", round(cs_summary.total_steel_weight_kg, 1)],
        ["سیستم و روش مبنا", f"{p.seismic_system} / {p.splice_method} ({p.design_basis})"],
    ]
    _style_table_sheet(ws0, ["پارامتر", "مقدار"], rows)
    _append_column_splice_sheets(wb, cs_summary)
    wb.save(out_p)
    return out_p

def _append_bracing_sheets(wb: Any, bracing_summary: Any) -> None:
    """افزودن ۵ شیت تخصصی مهاربندهای لرزه‌ای (Types, Members, BOM, Chevron/X/EBF, Audit/Balance) به Workbook."""
    if bracing_summary is None or not getattr(bracing_summary, "types", None):
        return

    # ۱) Bracing_Types
    ws_t = wb.create_sheet("Bracing_Types")
    t_hdr = [
        "تیپ", "سیستم", "توپولوژی", "مقطع مهاربند", "تعداد", "روش اجرا",
        "T (kN)", "C (kN)", "Hub (kN)", "Vub (kN)", "Mub (kN·m)", "Huc (kN)", "Vuc (kN)",
        "گاست", "Lb (mm)", "Lc (mm)", "خط 2t (mm)", "اتصال مهاربند", "اتصال به ستون",
        "تقویتی Ae", "پیچ/اتصال", "وزن واحد (kg)", "وزن کل (kg)", "Max D/C", "وضعیت",
    ]
    t_rows = []
    plate_bom: Dict[Tuple[float, str], List[float]] = {}  # (t_mm, steel) -> [qty, total_kg]
    bolt_bom: Dict[Tuple[str, str], int] = {}             # (bolt_name, grade) -> qty

    for g in bracing_summary.types:
        r = g.design_result
        if r is None:
            continue
        u = r.ufm or {}
        br_conn_s = (
            f"4×L={r.weld_length_mm:.0f}, aw={r.weld_aw_mm:.0f} ({r.electrode_grade})"
            if r.conn_method == "WELDED"
            else f"{r.flange_angle_spec} | {r.web_plate_spec or '-'}"
        )
        wt_tot = round(float(r.weight_steel_kg or 0.0) * g.member_count, 1)
        t_rows.append([
            g.type_id, r.seismic_system, g.topology_kind, g.brace_section, g.member_count, r.conn_method,
            round(r.t_demand_kN, 1), round(r.c_demand_kN, 1),
            round(float(u.get("Hub_kN", 0.0) or 0.0), 1), round(float(u.get("Vub_kN", 0.0) or 0.0), 1),
            round(float(u.get("Mub_kNm", 0.0) or 0.0), 1), round(float(u.get("Huc_kN", 0.0) or 0.0), 1),
            round(float(u.get("Vuc_kN", 0.0) or 0.0), 1),
            f"PL{r.gusset_thickness_mm:.0f} ({r.plate_steel})",
            round(r.L_beam_mm, 0), round(r.L_col_mm, 0), round(r.hinge_clearance_2t_mm, 0),
            br_conn_s, r.col_conn_spec,
            r.reinf_plate_spec if r.needs_net_section_reinf else "-",
            int(r.total_bolts_per_conn or 0), round(r.weight_steel_kg, 1), wt_tot,
            round(r.max_dcr, 3), "OK" if r.is_ok else "NG",
        ])
        pk = (float(r.gusset_thickness_mm or 15.0), str(r.plate_steel or "ST37"))
        if pk not in plate_bom:
            plate_bom[pk] = [0.0, 0.0]
        plate_bom[pk][0] += float(g.member_count)
        plate_bom[pk][1] += float(r.weight_steel_kg or 0.0) * g.member_count
        if int(r.total_bolts_per_conn or 0) > 0:
            bk = (str(r.bolt_name or "M22"), str(r.bolt_grade or "10.9"))
            bolt_bom[bk] = bolt_bom.get(bk, 0) + int(r.total_bolts_per_conn) * g.member_count
    _style_table_sheet(ws_t, t_hdr, t_rows, status_col_indices=[25])

    # ۲) Bracing_Members
    ws_m = wb.create_sheet("Bracing_Members")
    m_hdr = ["تیپ", "طبقه", "برچسب مهاربند", "انتها", "ستون میزبان", "تیر میزبان", "X (m)", "Y (m)", "Z (m)", "D/C", "وضعیت"]
    m_rows = []
    for g in bracing_summary.types:
        for m in (g.member_records or []):
            crd = m.get("coord_xyz_m") or [0.0, 0.0, 0.0]
            m_rows.append([
                g.type_id, m.get("story", ""), m.get("brace_label", ""), m.get("end_tag", ""),
                m.get("col_label", "") or "-", m.get("beam_label", "") or "-",
                crd[0] if len(crd) > 0 else 0, crd[1] if len(crd) > 1 else 0, crd[2] if len(crd) > 2 else 0,
                m.get("dcr", 0), "OK" if m.get("is_ok", True) else "NG",
            ])
    _style_table_sheet(ws_m, m_hdr, m_rows, status_col_indices=[11])

    # ۳) Bracing_BOM
    ws_b = wb.create_sheet("Bracing_BOM")
    b_hdr = ["نوع قلم", "مشخصات", "گرید / رده", "تعداد کل", "وزن کل (kg)"]
    b_rows = []
    for (t_mm, st_g), (qty, w_kg) in sorted(plate_bom.items()):
        b_rows.append(["ورق گاست و متعلقات", f"PL {t_mm:.0f} mm", st_g, int(qty), round(w_kg, 1)])
    for xs in (getattr(bracing_summary, "x_splices", None) or []):
        b_rows.append(["وصله وسط ضربدری X", f"{xs.mid_plate_spec} + {xs.cover_plate_spec}", bracing_summary.config.plate_steel, 1, round(xs.weight_steel_kg, 1)])
    for (bn, bg), qty in sorted(bolt_bom.items()):
        b_rows.append(["پیچ پرمقاومت", bn, bg, int(qty), round(qty * 0.42, 1)])
    _style_table_sheet(ws_b, b_hdr, b_rows)

    # ۴) Bracing_Chevron_X_EBF
    ws_s = wb.create_sheet("Bracing_Chevron_X_EBF")
    s_hdr = ["دسته", "طبقه / نام", "عضو", "مقطع", "پارامتر ۱", "پارامتر ۲", "پارامتر ۳", "وضعیت"]
    s_rows = []
    for c in (getattr(bracing_summary, "chevron_beams", None) or []):
        s_rows.append([
            "تیر شورون ۷/۸", c.story or "-", c.beam_label or c.beam_name, f"{c.beam_section} / {c.brace_section}",
            f"P_unb={c.p_unbalanced_vertical_kN:.1f} kN", f"Mu={c.mu_midspan_kNm:.1f} kN·m",
            f"H1-1 D/C={c.interaction_dcr:.3f}", "OK" if c.is_ok else "NG",
        ])
    for x in (getattr(bracing_summary, "x_splices", None) or []):
        s_rows.append([
            "وصله وسط ضربدری X", x.story, " × ".join(x.brace_labels or []), x.brace_section,
            x.mid_plate_spec, x.cover_plate_spec,
            f"I_sp={x.i_splice_cm4:.0f} / I_br={x.i_brace_cm4:.0f} cm⁴", "OK" if x.is_ok else "NG",
        ])
    for e in (getattr(bracing_summary, "ebf_links", None) or []):
        s_rows.append([
            "تیر پیوند EBF", e.link_name, e.link_class, e.section_name,
            f"e={e.link_length_e_m:.2f}m", f"φVn={e.phi_vn_design_kN:.1f} kN",
            f"Vu_out={e.vu_outside_brace_beam_kN:.1f} kN", "OK" if e.is_ok else "NG",
        ])
    _style_table_sheet(ws_s, s_hdr, s_rows, status_col_indices=[8])

    # ۵) Bracing_Audit_Balance
    ws_a = wb.create_sheet("Bracing_Audit_Balance")
    a_hdr = ["نوع کنترل", "طبقه", "عضو / محور", "مقطع / تعداد", "پارامتر لرزه‌ای", "توضیح", "وضعیت"]
    a_rows = []
    for bl in (getattr(bracing_summary, "axis_balance", None) or []):
        a_rows.append([
            "تعادل ۳۰–۷۰٪ محور", bl["story"], bl["axis"], str(bl["brace_count"]),
            f"{bl['tension_pct_pos_dir']}% / {bl['tension_pct_neg_dir']}%",
            bl.get("note", ""), "OK" if bl["is_ok"] else "NG",
        ])
    for m in (getattr(bracing_summary, "member_audits", None) or [])[:300]:
        a_rows.append([
            "ممیزی عضو مهاربند", m.get("story", ""), m.get("brace_label", ""), m.get("section_name", ""),
            f"Ry={m.get('ry', 1.15)} | KL/r={m.get('kl_over_r', 0)}",
            ("شارپی 27J | " if m.get("charpy_required") else "") + str(m.get("stitch_note", "-")),
            "OK" if m.get("is_ok", True) else "NG",
        ])
    _style_table_sheet(ws_a, a_hdr, a_rows, status_col_indices=[7])


def export_bracing_excel(
    bracing_summary: Any,
    filepath: str | Path,
    project_name: str = "SteelPro",
) -> Path:
    """تولید فایل اکسل مستقل و کامل اتصالات مهاربندها و BOM."""
    from openpyxl import Workbook
    out_p = Path(filepath)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    ws0 = wb.active
    ws0.title = "Bracing_Summary"
    cfg = bracing_summary.config
    rows = [
        ["پروژه", project_name],
        ["سیستم باربر لرزه‌ای", f"{cfg.seismic_system} ({cfg.conn_method} / ستون: {cfg.gusset_to_col_method})"],
        ["فولاد ورق و الکترود", f"{cfg.plate_steel} (ارتقای خودکار ST52: {'فعال' if cfg.auto_upgrade_st52 else 'غیرفعال'}) | {cfg.electrode_grade}"],
        ["تعداد کل مهاربندهای مدل", bracing_summary.total_braces],
        ["تعداد تیپ نهایی (BR)", len(bracing_summary.types)],
        ["کل اتصالات گاست (قبول / رد)", f"{bracing_summary.total_connections} ({bracing_summary.total_ok} / {bracing_summary.total_ng})"],
        ["تیرهای شورون ۷/۸", bracing_summary.total_chevron_beams],
        ["تقاطع‌های وصله وسط ضربدری X", bracing_summary.total_x_intersections],
        ["تیر پیوندهای EBF", bracing_summary.total_ebf_links],
        ["تعداد کل پیچ‌ها", bracing_summary.total_bolts],
        ["وزن کل فولاد اتصالات (kg)", round(bracing_summary.total_steel_weight_kg, 1)],
    ]
    _style_table_sheet(ws0, ["پارامتر", "مقدار"], rows)
    _append_bracing_sheets(wb, bracing_summary)
    wb.save(out_p)
    return out_p
