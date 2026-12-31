# -*- coding: utf-8 -*-
"""
reports/custom_types_audit_report.py
فاز ۷-۷: تولید دفترچه ممیزی Word (.docx) و گزارش جامع Excel (.xlsx) برای تمام تیپ‌های دستی روی پلان (کل ۷ خانواده):
  • Word: سبک یکپارچه SteelConnPro (_CalcDocBuilder) با جدول خلاصه کل، تفکیک ۷ خانواده و جداول کنترل عضو بحرانی هر تیپ
  • Excel: ۳ شیت راست‌به‌چپ (خلاصه ممیزی تیپ‌ها | جزئیات کنترل تک‌تک اعضا | کنترل‌های آیین‌نامه‌ای حاکم) با رنگ‌بندی OK/NG
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from docx import Document
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from config.project_config import DesignParameters
from core.custom_types import CustomTypeRegistry
from core.logger import debug_step, get_logger
from core.models import StructuralModelSnapshot
from design.custom_types_batch import run_check_all_custom_types
from reports.word_exporter import _CalcDocBuilder


def _member_label_and_demand(cat: str, m: Dict[str, Any]) -> Tuple[str, str]:
    """استخراج برچسب خوانا و تقاضای کلیدی هر عضو/گره/انتها بر حسب خانواده اتصال."""
    if cat == "BASE_PLATE":
        lbl = f"{m.get('label', m.get('col_name', '-'))} ({m.get('story', '')})"
        dem = f"Pu={m.get('pu_comp_kN', 0)} | Meq={m.get('meq_kNm', 0)} | V={m.get('veq_kN', 0)}"
        return lbl, dem
    if cat == "RIGID_MOMENT":
        lbl = f"{m.get('beam_label', m.get('beam_name', '-'))} ({m.get('story', '')}) [{m.get('section', '')}]"
        dem = f"Mf={m.get('Mf_kNm', 0)} kN·m | Vf={m.get('Vf_kN', 0)} kN"
        return lbl, dem
    if cat in ("SIMPLE_WELDED", "SIMPLE_BOLTED"):
        lbl = f"{m.get('beam_label', '-')}({m.get('end_tag', '')}) {m.get('story', '')}"
        dem = f"Vu={m.get('ru_kN', 0)} kN | {m.get('support_kind', '')}"
        return lbl, dem
    if cat == "COLUMN_SPLICE":
        lbl = f"{m.get('col_label', '-')} ({m.get('story_pair', '')})"
        dem = f"{m.get('sections', '')} | Nu={m.get('Nu_kN', 0)}, Mu={m.get('Mu_kNm', 0)}"
        return lbl, dem
    if cat == "PANEL_ZONE":
        lbl = f"{m.get('col_label', '-')} ({m.get('story', '')}) [{m.get('section', '')}]"
        dem = f"Req db X/Y={m.get('req_db_xy', '-')} | cp={m.get('req_cp', 0)}mm"
        return lbl, dem
    if cat == "BRACING_GUSSET":
        lbl = f"{m.get('brace_label', m.get('brace_name', '-'))} ({m.get('story', '')}) [{m.get('section', '')}]"
        dem = f"T={m.get('T_kN', 0)} / C={m.get('C_kN', 0)} kN | PL{m.get('t_g_mm', 0)}mm ({m.get('topology', '')})"
        return lbl, dem
    lbl = f"{m.get('pair', m.get('crossing_id', '-'))} ({m.get('story', '')})"
    dem = f"Mu={m.get('mu_kNm', 0)} kN·m | Vu={m.get('vu_kN', 0)} kN"
    return lbl, dem


def export_custom_types_audit_word(
    snap: StructuralModelSnapshot,
    design_params: DesignParameters,
    registry: CustomTypeRegistry,
    filepath: str | Path,
    project_name: str = "SteelPro",
    conn_results: Optional[Dict[str, Any]] = None,
) -> Path:
    """تولید دفترچه ممیزی Word (.docx) برای کل تیپ‌های دستی تعریف‌شده در پروژه."""
    log = get_logger("CustomTypesWord")
    out_p = Path(filepath)
    out_p.parent.mkdir(parents=True, exist_ok=True)

    with debug_step(f"تولید دفترچه ممیزی Word تیپ‌های دستی: {out_p.name}", "CustomTypesWord"):
        batch = run_check_all_custom_types(
            snap, design_params, registry, category_filter="ALL",
            conn_results=conn_results, include_details=True,
        )
        doc = Document()
        b = _CalcDocBuilder(doc)

        b.add_h(f"گزارش جامع ممیزی و کنترل تیپ‌های دستی روی پلان — پروژه {project_name}", level=1, size=15.5)
        b.add_p(
            f"تاریخ ممیزی: {batch['checked_at']}  |  فایل مدل: {getattr(snap, 'model_filename', '-') or '-'}  |  "
            f"مبنا: مبحث دهم مقررات ملی ساختمان (ویرایش ۱۴۰۱ — LRFD) و AISC 360 / 341",
            size=9.5,
        )

        # ۱) جدول KPI کلی
        b.add_h("۱. خلاصه مدیریتی ممیزی تیپ‌های دستی کل پروژه", level=2, size=12.5)
        b.make_table(
            ["شاخص ممیزی", "مقدار"],
            [
                ["تعداد کل تیپ‌های تعریف‌شده", f"{batch['total_types']} تیپ"],
                ["تیپ‌های کنترل‌شده / بدون عضو", f"{batch['checked_types']} کنترل‌شده | {batch['skipped_types']} بدون عضو"],
                ["وضعیت قبولی تیپ‌ها", f"قبول (OK): {batch['ok_types']}  |  نیاز به اصلاح (NG): {batch['ng_types']}  |  خطا: {batch['error_types']}"],
                ["آمار تک‌تک اعضای کنترل‌شده", f"{batch['total_members_ok']} قبول از {batch['total_members_checked']} عضو/گره (مردود: {batch['total_members_ng']})"],
                ["حداکثر نسبت تنش (Max D/C کل)", f"{batch['overall_max_dcr']:.3f}  ({'✔ کل تیپ‌ها قبول' if batch['all_ok'] else '⚠ نیازمند بازنگری'})"],
                ["برآورد کل وزن فولاد اتصالات دستی", f"{batch.get('grand_total_weight_kg', 0.0):,.1f} kg  ({batch.get('grand_total_weight_kg', 0.0) / 1000.0:.2f} تن)"],
            ],
        )

        # ۲) جدول تفکیک ۸ خانواده
        b.add_h("۲. پوشش، وزن و وضعیت ممیزی به تفکیک ۸ خانواده اتصال", level=2, size=12.5)
        cat_rows: List[List[str]] = []
        for cs in batch["category_breakdown"]:
            st_txt = "OK" if (cs["checked_types"] > 0 and cs["ng_types"] == 0 and cs["error_types"] == 0) else (
                "NG" if (cs["ng_types"] > 0 or cs["error_types"] > 0) else "-"
            )
            cat_rows.append([
                str(cs["title_fa"]),
                str(cs["total_types"]),
                str(cs["member_count"]),
                str(cs["ok_types"]),
                str(cs["ng_types"] + cs["error_types"]),
                f"{float(cs.get('total_weight_kg', 0.0)):,.1f}",
                f"{cs['max_dcr']:.3f}" if cs["checked_types"] > 0 else "-",
                st_txt,
            ])
        b.make_table(
            ["خانواده اتصال", "کل تیپ‌ها", "اعضا", "قبول", "NG / خطا", "وزن کل (kg)", "Max D/C", "وضعیت"],
            cat_rows,
            status_col=7,
        )

        # ۳) جدول جامع تک‌تک تیپ‌ها به همراه وزن واحد و کل
        b.add_h("۳. جدول جامع ممیزی و برآورد وزن تمام تیپ‌های دستی", level=2, size=12.5)
        t_rows: List[List[str]] = []
        for r in batch["type_rows"]:
            mode_fa = "🔒 مصوب CAD" if r["mode"] == "AS_SPECIFIED" else "🔍 کنترل ناظر"
            t_rows.append([
                str(r["type_id"]),
                str(r["category_fa"]),
                str(r["sub_type"]),
                mode_fa,
                f"{r['ok_count']}/{r['checked_count']}" if r["checked_count"] else str(r["member_count"]),
                f"{float(r.get('unit_weight_kg', 0.0)):.1f} / {float(r.get('total_weight_kg', 0.0)):,.0f}",
                f"{r['max_dcr']:.3f}" if r["checked_count"] else "-",
                str(r["governing_check"])[:48],
                str(r["status"]),
            ])
        if t_rows:
            b.make_table(
                ["کد تیپ", "خانواده", "زیرتیپ", "حالت", "قبول/کل", "وزن واحد/کل (kg)", "Max D/C", "کنترل حاکم / تذکر", "وضعیت"],
                t_rows,
                status_col=8,
            )
        else:
            b.add_p("هیچ تیپ دستی در این پروژه ثبت نشده است.", size=10.0)

        # ۴) تشریح کنترل‌های هر تیپ کنترل‌شده
        details = batch.get("detailed_by_type") or {}
        if details:
            b.doc.add_page_break()
            b.add_h("۴. جزئیات کنترل‌های آیین‌نامه‌ای و اعضای بحرانی هر تیپ", level=2, size=12.5)
            for row in batch["type_rows"]:
                tid = row["type_id"]
                det = details.get(tid)
                if not det:
                    continue
                b.add_step_banner(
                    f"تیپ {tid} — {det['category_fa']} ({det['sub_type']})",
                    f"حالت: {det['mode']} | قبول: {row['ok_count']}/{row['checked_count']} | Max D/C = {row['max_dcr']:.3f}",
                )
                # جدول اعضا (تا ۱۵ عضو بحرانی اول)
                m_rows: List[List[str]] = []
                for m in (det.get("member_results") or [])[:15]:
                    mlbl, mdem = _member_label_and_demand(det["category"], m)
                    m_rows.append([
                        mlbl, mdem,
                        f"{float(m.get('max_dcr', 0.0)):.3f}",
                        str(m.get("governing", "-"))[:46],
                        "OK" if m.get("is_ok") else "NG",
                    ])
                if m_rows:
                    b.make_table(["عضو / گره", "تقاضا / مشخصات", "D/C", "کنترل حاکم", "وضعیت"], m_rows, status_col=4)

                # جدول کنترل‌های عضو بحرانی
                c_rows: List[List[str]] = []
                for c in (det.get("governing_checks") or []):
                    c_rows.append([
                        str(c.get("name", "-")),
                        str(c.get("clause", c.get("code_ref", "-"))),
                        f"{float(c.get('demand', 0.0)):.2f}",
                        f"{float(c.get('capacity', 0.0)):.2f} {c.get('unit', '')}".strip(),
                        f"{float(c.get('dcr', 0.0)):.3f}",
                        "OK" if c.get("is_ok") else "NG",
                    ])
                if c_rows:
                    b.make_table(["کنترل آیین‌نامه‌ای (عضو بحرانی)", "مرجع", "تقاضا", "ظرفیت", "D/C", "وضعیت"], c_rows, status_col=5)
                if det.get("warnings"):
                    b.add_p("تذکرات: " + " | ".join(str(w) for w in det["warnings"]), size=9.0)

        doc.save(out_p)
        log.info(f"✔ دفترچه ممیزی Word تیپ‌های دستی ذخیره شد: {out_p}")
    return out_p


def export_custom_types_audit_excel(
    snap: StructuralModelSnapshot,
    design_params: DesignParameters,
    registry: CustomTypeRegistry,
    filepath: str | Path,
    project_name: str = "SteelPro",
    conn_results: Optional[Dict[str, Any]] = None,
) -> Path:
    """تولید گزارش اکسل چندشیته (.xlsx) ممیزی کل تیپ‌های دستی (خلاصه | اعضا | کنترل‌های حاکم)."""
    log = get_logger("CustomTypesExcel")
    out_p = Path(filepath)
    out_p.parent.mkdir(parents=True, exist_ok=True)

    with debug_step(f"تولید گزارش اکسل ممیزی تیپ‌های دستی: {out_p.name}", "CustomTypesExcel"):
        batch = run_check_all_custom_types(
            snap, design_params, registry, category_filter="ALL",
            conn_results=conn_results, include_details=True,
        )
        wb = Workbook()
        thin = Side(style="thin", color="CBD5E1")
        bdr = Border(left=thin, right=thin, top=thin, bottom=thin)
        f_title = Font(name="Tahoma", size=12, bold=True, color="FFFFFF")
        f_hdr = Font(name="Tahoma", size=10, bold=True, color="FFFFFF")
        f_body = Font(name="Tahoma", size=9.5, color="0F172A")
        f_bold = Font(name="Tahoma", size=9.5, bold=True, color="0F172A")
        fill_title = PatternFill("solid", fgColor="0F172A")
        fill_hdr = PatternFill("solid", fgColor="1E3A5F")
        fill_ok = PatternFill("solid", fgColor="DCFCE7")
        fill_ng = PatternFill("solid", fgColor="FEE2E2")
        fill_warn = PatternFill("solid", fgColor="FEF3C7")
        al_c = Alignment(horizontal="center", vertical="center", wrap_text=True)
        al_r = Alignment(horizontal="right", vertical="center", wrap_text=True)

        def _style_sheet(ws, headers: List[str], widths: List[float], title_text: str) -> int:
            ws.views.sheetView[0].rightToLeft = True
            ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(headers))
            c1 = ws.cell(1, 1, title_text)
            c1.font = f_title; c1.fill = fill_title; c1.alignment = al_c
            ws.row_dimensions[1].height = 28
            for ci, h in enumerate(headers, start=1):
                cell = ws.cell(2, ci, h)
                cell.font = f_hdr; cell.fill = fill_hdr; cell.alignment = al_c; cell.border = bdr
                ws.column_dimensions[get_column_letter(ci)].width = widths[ci - 1]
            ws.row_dimensions[2].height = 24
            ws.freeze_panes = "A3"
            return 3

        # ── شیت ۱: خلاصه ممیزی کل تیپ‌ها ──
        ws1 = wb.active
        ws1.title = "خلاصه ممیزی تیپ‌ها"
        r1 = _style_sheet(
            ws1,
            ["کد تیپ", "خانواده اتصال", "زیرتیپ", "حالت (Mode)", "کل اعضا", "کنترل‌شده", "قبول", "مردود", "وزن واحد (kg)", "وزن کل (kg)", "Max D/C", "وضعیت", "عضو بحرانی", "کنترل حاکم / خطا"],
            [14, 18, 20, 16, 10, 11, 9, 9, 13, 14, 11, 11, 22, 38],
            f"ممیزی کل تیپ‌های دستی پروژه {project_name} — {batch['checked_at']} | قبول: {batch['ok_types']}/{batch['checked_types']} | وزن کل: {batch.get('grand_total_weight_kg', 0.0):,.1f} kg | Max D/C={batch['overall_max_dcr']:.3f}",
        )
        for row in batch["type_rows"]:
            vals = [
                row["type_id"], row["category_fa"], row["sub_type"], row["mode"],
                row["member_count"], row["checked_count"], row["ok_count"], row["ng_count"],
                round(float(row.get("unit_weight_kg", 0.0) or 0.0), 1),
                round(float(row.get("total_weight_kg", 0.0) or 0.0), 1),
                row["max_dcr"], row["status"], row["governing_label"], row["governing_check"],
            ]
            for ci, v in enumerate(vals, start=1):
                cell = ws1.cell(r1, ci, v)
                cell.font = f_bold if ci in (1, 10, 11, 12) else f_body
                cell.alignment = al_r if ci in (2, 14) else al_c
                cell.border = bdr
                if ci == 12:
                    cell.fill = fill_ok if v == "OK" else (fill_ng if v in ("NG", "ERROR") else fill_warn)
                elif ci == 4 and v == "AS_SPECIFIED":
                    cell.fill = fill_warn
            r1 += 1

        # ── شیت ۲: جزئیات تک‌تک اعضا ──
        ws2 = wb.create_sheet("جزئیات کنترل اعضا")
        r2 = _style_sheet(
            ws2,
            ["کد تیپ", "خانواده", "زیرتیپ", "عضو / گره / انتها", "تقاضا / مشخصات", "Max D/C", "وضعیت", "کنترل حاکم"],
            [14, 18, 18, 28, 36, 11, 10, 38],
            f"جزئیات ممیزی تک‌تک اعضای منتسب به تیپ‌های دستی — پروژه {project_name}",
        )
        details = batch.get("detailed_by_type") or {}
        for trow in batch["type_rows"]:
            tid = trow["type_id"]
            det = details.get(tid)
            if not det:
                continue
            for m in det.get("member_results") or []:
                mlbl, mdem = _member_label_and_demand(det["category"], m)
                st_m = "OK" if m.get("is_ok") else "NG"
                vals = [tid, det["category_fa"], det["sub_type"], mlbl, mdem, round(float(m.get("max_dcr", 0.0)), 3), st_m, str(m.get("governing", "-"))]
                for ci, v in enumerate(vals, start=1):
                    cell = ws2.cell(r2, ci, v)
                    cell.font = f_bold if ci in (1, 6, 7) else f_body
                    cell.alignment = al_r if ci in (4, 5, 8) else al_c
                    cell.border = bdr
                    if ci == 7:
                        cell.fill = fill_ok if v == "OK" else fill_ng
                r2 += 1

        # ── شیت ۳: کنترل‌های آیین‌نامه‌ای حاکم ──
        ws3 = wb.create_sheet("کنترل‌های آیین‌نامه‌ای")
        r3 = _style_sheet(
            ws3,
            ["کد تیپ", "خانواده", "کنترل آیین‌نامه‌ای", "مرجع / بند", "تقاضا", "ظرفیت", "واحد", "D/C", "وضعیت"],
            [14, 18, 42, 22, 13, 13, 10, 11, 10],
            f"ریز کنترل‌های آیین‌نامه‌ای عضو بحرانی هر تیپ دستی — پروژه {project_name}",
        )
        for trow in batch["type_rows"]:
            tid = trow["type_id"]
            det = details.get(tid)
            if not det:
                continue
            for c in det.get("governing_checks") or []:
                st_c = "OK" if c.get("is_ok") else "NG"
                vals = [
                    tid, det["category_fa"], str(c.get("name", "-")),
                    str(c.get("clause", c.get("code_ref", "-"))),
                    round(float(c.get("demand", 0.0)), 2), round(float(c.get("capacity", 0.0)), 2),
                    str(c.get("unit", "")), round(float(c.get("dcr", 0.0)), 3), st_c,
                ]
                for ci, v in enumerate(vals, start=1):
                    cell = ws3.cell(r3, ci, v)
                    cell.font = f_bold if ci in (1, 8, 9) else f_body
                    cell.alignment = al_r if ci in (3, 4) else al_c
                    cell.border = bdr
                    if ci == 9:
                        cell.fill = fill_ok if v == "OK" else fill_ng
                r3 += 1

        wb.save(out_p)
        log.info(f"✔ گزارش اکسل ممیزی تیپ‌های دستی ذخیره شد: {out_p}")
    return out_p
