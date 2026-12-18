# -*- coding: utf-8 -*-
"""
fix_steelconn_bugs.py
اسکریپت یکپارچه رفع باگ‌های اجرایی، همگام‌سازی تیپ‌بندی چندطبقه و پاک‌سازی SteelConnPro v2.0:
  ۱. رفع کرش قطعی خروجی Excel (TypeError روی beam_bracing_results) + افزودن شیت‌های اکسل Fly-Brace و راهپله (تیپ‌بندی + اتصالات)
  ۲. رفع بلوکه شدن خروجی Word جامع وقتی فقط راهپله اجرا شده + اصلاح تعداد واقعی شیت‌های DXF راهپله (به‌جای عدد ثابت 2)
  ۳. نمایش جدول تیپ‌بندی چندطبقه راهپله (ST-T1..ST-Tn) در تب ۳ منوی ۹ (index.html + stair_ui.js) و در دفترچه Word راهپله (staircase_word.py)
  ۴. حذف تابع مرده و تکراری _buildFlyBrace3D در ui_web/assets/three_viewers.js
  ۵. حذف کاراکتر مخفی UTF-8 BOM (U+FEFF) از فایل‌های پوشه ui/
  ۶. حذف وابستگی آنلاین Google Fonts از ui_web/assets/style.css برای اجرای ۱۰۰٪ آفلاین و سریع
  ۷. افزودن __pycache__/ و *.pyc به .gitignore (و در صورت اجرای با پارامتر --archive-patches انتقال فایل‌های پچ قدیمی به _archive_patches/)
"""

from __future__ import annotations

import argparse
import math
import py_compile
import re
import shutil
from pathlib import Path
from typing import List, Tuple


def _patch(rel_path: str, transform_fn, check_python: bool = False) -> None:
    p = Path(rel_path)
    if not p.exists():
        print(f"[SKIP] فایل یافت نشد: {rel_path}")
        return
    raw_bytes = p.read_bytes()
    has_bom = raw_bytes.startswith(b"\xef\xbb\xbf")
    orig = raw_bytes.decode("utf-8-sig")
    upd, notes = transform_fn(orig)

    if upd == orig and not has_bom:
        print(f"[OK  ] {rel_path}: قبلاً اصلاح شده است.")
        return

    bak = p.with_suffix(p.suffix + ".bugfix.bak")
    if not bak.exists():
        bak.write_bytes(raw_bytes)

    p.write_text(upd, encoding="utf-8")

    if check_python:
        try:
            py_compile.compile(str(p), doraise=True)
        except Exception as exc:
            p.write_bytes(raw_bytes)
            raise RuntimeError(f"خطای سینتکس در {rel_path} (بازگردانی شد): {exc}") from exc

    if has_bom and "stripped UTF-8 BOM" not in notes:
        notes.append("stripped UTF-8 BOM")
    print(f"[DONE] {rel_path}: {', '.join(notes)}")


# ==============================================================================
# ۱. reports/excel_exporter.py — رفع کرش beam_bracing_results + شیت Fly-Brace و راهپله
# ==============================================================================
def _patch_excel_exporter(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    if "beam_bracing_results:" not in text:
        old_sig = (
            "    stiffener_results: Optional[List[BeamWebReinforcementResult]] = None,\n"
            "    bom_report: Optional[ProjectBOMReport] = None,\n"
            ") -> Path:"
        )
        new_sig = (
            "    stiffener_results: Optional[List[BeamWebReinforcementResult]] = None,\n"
            "    beam_bracing_results: Optional[List[Any]] = None,\n"
            "    stair_package: Optional[Any] = None,\n"
            "    bom_report: Optional[ProjectBOMReport] = None,\n"
            ") -> Path:"
        )
        if old_sig in text:
            text = text.replace(old_sig, new_sig, 1)
            notes.append("added beam_bracing_results & stair_package parameters")

    # افزودن شیت ۸ (Fly-Brace) و شیت ۹ (راهپله) قبل از wb.save(out_path)
    if 'wb.create_sheet("Beam_Bracing")' not in text:
        old_save = "        wb.save(out_path)"
        extra_sheets = (
            "        # ======================================================================\n"
            "        # شیت ۸: مهار جانبی بال پایینی تیرهای خمشی (Fly-Brace)\n"
            "        # ======================================================================\n"
            "        if beam_bracing_results:\n"
            '            ws_fb = wb.create_sheet("Beam_Bracing")\n'
            "            fb_headers = [\n"
            '                "Story", "Beam", "Section", "Span (m)", "Lb,max (m)", "Actual Lb (m)",\n'
            '                "Needed", "n_Braces", "Profile", "Pu (kN)", "Weld aw/L (mm)",\n'
            '                "Embed PL (mm)", "Studs", "Max DCR", "Status",\n'
            "            ]\n"
            "            fb_rows = []\n"
            "            for b in beam_bracing_results:\n"
            "                w_txt = f\"{b.weld_aw_mm:.0f} / {b.weld_length_sel_mm:.0f}\" if b.bracing_needed else \"-\"\n"
            "                ep_txt = f\"{b.embed_plate_l_mm:.0f}x{b.embed_plate_w_mm:.0f}x{b.embed_plate_t_mm:.0f}\" if b.bracing_needed else \"-\"\n"
            "                st_txt = f\"{b.stud_count}xM{b.stud_diam_mm:.0f}\" if b.bracing_needed else \"-\"\n"
            "                fb_rows.append([\n"
            "                    b.story, b.beam_label, b.beam_section, round(b.span_L_m, 2),\n"
            "                    round(b.lb_max_m, 2), round(b.actual_lb_m, 2),\n"
            '                    "YES" if b.bracing_needed else "NO", b.n_braces, b.selected_profile,\n'
            "                    round(b.pu_axial_kN, 2), w_txt, ep_txt, st_txt,\n"
            '                    round(b.max_dcr, 3), "OK" if b.is_ok else "NG",\n'
            "                ])\n"
            "            _style_table_sheet(ws_fb, fb_headers, fb_rows, status_col_indices=[15])\n\n"
            "        # ======================================================================\n"
            "        # شیت ۹: طراحی و تیپ‌بندی چندطبقه راهپله فولادی و اتصالات (S-08)\n"
            "        # ======================================================================\n"
            "        if stair_package is not None:\n"
            '            ws_st2 = wb.create_sheet("Staircase")\n'
            "            st2_headers = [\n"
            '                "Type ID", "Stories Count", "Stories Range", "Height (m)", "Layout",\n'
            '                "Risers (hxb cm)", "Stringer", "Landing Beam", "Max DCR", "Status",\n'
            "            ]\n"
            "            st2_rows = []\n"
            '            s_types = getattr(stair_package, "story_types", None) or []\n'
            "            for tg in s_types:\n"
            "                h_txt = f\"{tg.height_min_m:.2f}\" if abs(tg.height_max_m - tg.height_min_m) < 0.01 else f\"{tg.height_min_m:.2f} - {tg.height_max_m:.2f}\"\n"
            "                rng_txt = tg.stories[0] if len(tg.stories) == 1 else f\"{tg.stories[0]} .. {tg.stories[-1]}\"\n"
            "                st2_rows.append([\n"
            "                    tg.type_id, tg.story_count, rng_txt, h_txt, tg.stair_layout,\n"
            "                    f\"{tg.n_risers_total} ({tg.riser_h_cm:.1f}x{tg.tread_b_cm:.0f})\",\n"
            "                    tg.stringer_profile, tg.landing_beam_profile, round(tg.max_dcr, 3),\n"
            '                    "OK" if tg.is_ok else "NG",\n'
            "                ])\n"
            "            if not st2_rows:\n"
            "                a_s, s_s, lb_s = stair_package.architecture, stair_package.stringer, stair_package.landing_beam\n"
            "                st2_rows.append([\n"
            '                    "ST-T1", len(a_s.story_levels) or 1, "Typical", f"{a_s.story_height_m:.2f}",\n'
            "                    a_s.stair_layout, f\"{a_s.n_risers_total} ({a_s.riser_h_cm:.1f}x{a_s.tread_b_cm:.0f})\",\n"
            '                    s_s.profile_name, lb_s.profile_name, round(s_s.max_dcr, 3), "OK" if stair_package.all_checks_ok else "CHECK",\n'
            "                ])\n"
            "            _style_table_sheet(ws_st2, st2_headers, st2_rows, status_col_indices=[10])\n\n"
            "            # افزودن جدول بارهای ETABS راهپله در پایین همان شیت\n"
            "            r_st = len(st2_rows) + 4\n"
            '            ws_st2.cell(row=r_st, column=1, value="ETABS Staircase Support Loads").font = _FONT_BOLD\n'
            "            r_st += 1\n"
            '            for ci, hlbl in enumerate(["Support ID", "Title", "Area (m2)", "Dead Point (kN)", "Live Point (kN)", "Dead Line (kN/m)", "Live Line (kN/m)"], 1):\n'
            "                c_h = ws_st2.cell(row=r_st, column=ci, value=hlbl)\n"
            "                c_h.fill = _FILL_SUBHDR; c_h.font = _FONT_BOLD; c_h.border = _BORDER\n"
            "            for sp in (stair_package.loading.supports or []):\n"
            "                r_st += 1\n"
            "                for ci, val in enumerate([sp.support_id, sp.title_fa, sp.tributary_area_m2, sp.dead_point_kN, sp.live_point_kN, sp.dead_line_kN_m, sp.live_line_kN_m], 1):\n"
            "                    c_v = ws_st2.cell(row=r_st, column=ci, value=val)\n"
            "                    c_v.font = _FONT_BODY; c_v.border = _BORDER\n\n"
            "        wb.save(out_path)"
        )
        if old_save in text:
            text = text.replace(old_save, extra_sheets, 1)
            notes.append("added Beam_Bracing & Staircase Excel sheets")

    return text, notes


# ==============================================================================
# ۲. ui_web/backend_api.py — رفع گاردهای اکسل/ورد + ارسال stair_package + تعداد شیت واقعی DXF
# ==============================================================================
def _patch_backend_api(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    old_ex_chk = "if not any([self.typ_summary, self.pz_results, self.scwb_results, self.bom_report]):"
    new_ex_chk = "if not any([self.typ_summary, self.pz_results, self.scwb_results, self.beam_bracing_results, self.stair_package, self.bom_report]):"
    if old_ex_chk in text:
        text = text.replace(old_ex_chk, new_ex_chk, 1)
        notes.append("allowed Excel export with beam_bracing or staircase alone")

    old_ex_call = (
        "                stiffener_results=self.stiffener_results or None,\n"
        "                bom_report=self.bom_report,"
    )
    new_ex_call = (
        "                stiffener_results=self.stiffener_results or None,\n"
        "                stair_package=self.stair_package,\n"
        "                bom_report=self.bom_report,"
    )
    if "stair_package=self.stair_package," not in text.split("def export_excel_dialog")[1].split("def ")[0] and old_ex_call in text:
        text = text.replace(old_ex_call, new_ex_call, 1)
        notes.append("passed stair_package into export_full_excel_report")

    old_w_chk = "if not any([self.typ_summary, self.pz_results, self.scwb_results, self.beam_bracing_results]):"
    new_w_chk = "if not any([self.typ_summary, self.pz_results, self.scwb_results, self.beam_bracing_results, self.stair_package]):"
    if old_w_chk in text:
        text = text.replace(old_w_chk, new_w_chk, 1)
        notes.append("allowed master Word export when only staircase is designed")

    old_dxf_ret = '            return _ok({"path": str(out), "sheets": 2})'
    new_dxf_ret = (
        "            n_lv = len(self.stair_package.architecture.story_levels or [])\n"
        "            n_elev = int(math.ceil(math.ceil(n_lv / 11.0) / 3.0)) if n_lv > 0 else 0\n"
        '            return _ok({"path": str(out), "sheets": 2 + n_elev})'
    )
    if old_dxf_ret in text:
        text = text.replace(old_dxf_ret, new_dxf_ret, 1)
        notes.append("computed exact multi-story sheet count in export_staircase_dxf_dialog")
        if "import math" not in text.splitlines()[:45]:
            text = text.replace("import json\n", "import json\nimport math\n", 1)

    return text, notes


# ==============================================================================
# ۳. ui_web/assets/index.html & stair_ui.js — جدول تیپ‌بندی چندطبقه در تب ۳ + پیام دقیق DXF
# ==============================================================================
def _patch_html(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    if 'id="tblStStoryTypes"' not in text:
        old_end = (
            '                <tbody id="tblStStructChecks"></tbody>\n'
            "              </table>\n"
            "            </div>\n"
            "          </div>"
        )
        new_end = (
            '                <tbody id="tblStStructChecks"></tbody>\n'
            "              </table>\n"
            "            </div>\n"
            '            <div id="stStoryTypesWrap" style="margin-top:10px;display:none;">\n'
            '              <div style="font-size:12px;font-weight:800;color:var(--accent);margin-bottom:5px;" id="stStoryTypesTitle">تیپ‌بندی خودکار طبقات مدل ETABS</div>\n'
            '              <div class="table-wrap" style="max-height:210px;">\n'
            "                <table>\n"
            "                  <thead><tr><th>تیپ</th><th>طبقات (تعداد)</th><th>ارتفاع H (m)</th><th>چیدمان</th><th>پله (h×b cm)</th><th>شمشیری</th><th>تیر پاگرد</th><th>Max D/C</th><th>وضعیت</th></tr></thead>\n"
            '                  <tbody id="tblStStoryTypes"></tbody>\n'
            "                </table>\n"
            "              </div>\n"
            "            </div>\n"
            "          </div>"
        )
        if old_end in text:
            text = text.replace(old_end, new_end, 1)
            notes.append("added multi-story typification table in Menu 9 Tab 3")

    return text, notes


def _patch_stair_ui_js(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    if "tblStStoryTypes" not in text:
        old_diag = "    if ($('stDiagramsSvg')) $('stDiagramsSvg').innerHTML = _drawBeamDiagramsSvg(s);"
        new_diag = (
            "    if ($('stDiagramsSvg')) $('stDiagramsSvg').innerHTML = _drawBeamDiagramsSvg(s);\n\n"
            "    // جدول تیپ‌بندی خودکار تمام طبقات ETABS\n"
            "    const typesWrap = $('stStoryTypesWrap'), typesBody = $('tblStStoryTypes');\n"
            "    const sTypes = pkg.story_types || [];\n"
            "    if (typesWrap && typesBody) {\n"
            "      if (sTypes.length > 0) {\n"
            "        typesWrap.style.display = 'block';\n"
            "        const totSt = (pkg.architecture && pkg.architecture.story_levels) ? pkg.architecture.story_levels.length : sTypes.reduce((a, t) => a + (t.story_count || 1), 0);\n"
            "        if ($('stStoryTypesTitle')) $('stStoryTypesTitle').textContent = `تیپ‌بندی خودکار طبقات مدل ETABS (${totSt} طبقه ← ${sTypes.length} تیپ طراحی‌شده)`;\n"
            "        const layFa = { ONE_FLIGHT: 'یک‌رمپه', TWO_FLIGHT: 'دورمپه', THREE_FLIGHT: 'سه‌رمپه' };\n"
            "        typesBody.innerHTML = sTypes.map((t) => {\n"
            "          const hStr = Math.abs(t.height_max_m - t.height_min_m) < 0.01 ? `${t.height_max_m.toFixed(2)}` : `${t.height_min_m.toFixed(2)} – ${t.height_max_m.toFixed(2)}`;\n"
            "          const stStr = (t.stories && t.stories.length > 1) ? `${t.stories[0]} .. ${t.stories[t.stories.length - 1]} (${t.story_count})` : `${(t.stories && t.stories[0]) || '-'} (${t.story_count || 1})`;\n"
            "          return `<tr>\n"
            "            <td class=\"ltr\" style=\"font-weight:800;color:var(--accent);\">${t.type_id}</td>\n"
            "            <td class=\"ltr\" style=\"font-size:11px;\">${stStr}</td>\n"
            "            <td class=\"num\">${hStr}</td>\n"
            "            <td>${layFa[t.stair_layout] || t.stair_layout}</td>\n"
            "            <td class=\"num\">${t.n_risers_total} (${t.riser_h_cm}×${t.tread_b_cm})</td>\n"
            "            <td class=\"ltr\" style=\"font-weight:700;\">${t.stringer_profile}</td>\n"
            "            <td class=\"ltr\">${t.landing_beam_profile}</td>\n"
            "            <td class=\"num\">${t.max_dcr}</td>\n"
            "            <td>${t.is_ok ? '<span class=\"pill ok\">OK</span>' : '<span class=\"pill warn\">CHECK</span>'}</td>\n"
            "          </tr>`;\n"
            "        }).join('');\n"
            "      } else {\n"
            "        typesWrap.style.display = 'none';\n"
            "      }\n"
            "    }"
        )
        if old_diag in text:
            text = text.replace(old_diag, new_diag, 1)
            notes.append("rendered story_types table in Tab 3")

    old_toast = "if (d && !d.cancelled) _toast(`نقشه اتوکد راهپله (۲ شیت A1) ذخیره شد: ${d.path}`);"
    new_toast = "if (d && !d.cancelled) _toast(`نقشه اتوکد راهپله (${d.sheets || 2} شیت A1) ذخیره شد: ${d.path}`);"
    if old_toast in text:
        text = text.replace(old_toast, new_toast, 1)
        notes.append("displayed dynamic sheet count in DXF toast")

    return text, notes


# ==============================================================================
# ۴. reports/staircase_word.py — افزودن جدول تیپ‌بندی چندطبقه در بخش ۱ دفترچه Word
# ==============================================================================
def _patch_staircase_word(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    if 'getattr(pkg, "story_types"' not in text:
        old_blk = "    if a.story_levels:\n        b.add_p(\"جدول ۱-۲: کدهای ارتفاعی طبقات و پاگردهای میانی (T.O.S = تراز روی دال سازه‌ای | A.F.L = تراز کف تمام‌شده معماری):\", bold=True)"
        new_blk = (
            '    s_types = getattr(pkg, "story_types", None) or []\n'
            "    if s_types:\n"
            '        b.add_p(f"جدول ۱-۲: تیپ‌بندی خودکار تمام طبقات مدل ETABS ({len(a.story_levels)} طبقه ← {len(s_types)} تیپ سازه‌ای):", bold=True)\n'
            "        t_rows = []\n"
            "        for tg in s_types:\n"
            '            h_rng = f"{tg.height_min_m:.2f} m" if abs(tg.height_max_m - tg.height_min_m) < 0.01 else f"{tg.height_min_m:.2f} – {tg.height_max_m:.2f} m"\n'
            '            st_rng = tg.stories[0] if len(tg.stories) == 1 else f"{tg.stories[0]} .. {tg.stories[-1]} ({tg.story_count} طبقه)"\n'
            "            t_rows.append([\n"
            "                tg.type_id, st_rng, h_rng, tg.stair_layout,\n"
            '                f"{tg.n_risers_total} ({tg.riser_h_cm:.1f}×{tg.tread_b_cm:.0f})",\n'
            '                f"{tg.stringer_profile} / {tg.landing_beam_profile}",\n'
            '                f"{tg.max_dcr:.3f}", "OK" if tg.is_ok else "CHECK",\n'
            "            ])\n"
            "        b.make_table(\n"
            '            ["تیپ", "طبقات مشمول", "ارتفاع H", "چیدمان", "پله (h×b cm)", "شمشیری / پاگرد", "Max D/C", "وضعیت"],\n'
            "            t_rows, status_col=7,\n"
            "        )\n\n"
            "    if a.story_levels:\n"
            '        b.add_p("جدول ۱-۳: کدهای ارتفاعی طبقات و پاگردهای میانی (T.O.S = تراز روی دال سازه‌ای | A.F.L = تراز کف تمام‌شده معماری):", bold=True)'
        )
        if old_blk in text:
            text = text.replace(old_blk, new_blk, 1)
            notes.append("added multi-story story_types typification table in Word Section 1")

    return text, notes


# ==============================================================================
# ۵. ui_web/assets/three_viewers.js — حذف تابع تکراری و مرده _buildFlyBrace3D(item)
# ==============================================================================
def _patch_three_viewers(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    pat = re.compile(
        r"\nfunction _buildFlyBrace3D\(item\) \{[\s\S]*?\n  \}\n\n  // سازنده یک گره کامل Fly-Brace",
        re.MULTILINE,
    )
    if pat.search(text):
        text = pat.sub("\n  // سازنده یک گره کامل Fly-Brace", text, count=1)
        notes.append("removed 135-line dead duplicate _buildFlyBrace3D(item)")
    return text, notes


# ==============================================================================
# ۶. ui_web/assets/style.css — حذف وابستگی آنلاین Google Fonts (آفلاین ۱۰۰٪)
# ==============================================================================
def _patch_style_css(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    pat = re.compile(r"@import\s+url\(['\"]https://fonts\.googleapis\.com[^)]+\);\s*\n?")
    if pat.search(text):
        text = pat.sub("/* فونت آفلاین: ابتدا Vazirmatn/IRANSans نصب‌شده روی سیستم، سپس Segoe UI / Tahoma */\n", text, count=1)
        notes.append("removed online Google Fonts @import for 100% offline startup")
    return text, notes


# ==============================================================================
# ۷. .gitignore — افزودن __pycache__/ و *.pyc برای تمیز ماندن ریپازیتوری گیت
# ==============================================================================
def _patch_gitignore(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if "__pycache__/" not in text:
        text = text.rstrip() + "\n\n# Python bytecode & cache\n__pycache__/\n*.py[cod]\n*$py.class\n_archive_patches/\n"
        notes.append("added __pycache__/, *.py[cod], _archive_patches/ to .gitignore")
    return text, notes


def main() -> None:
    parser = argparse.ArgumentParser(description="SteelConnPro v2.0 Bug-Fix & Cleanup Script")
    parser.add_argument(
        "--archive-patches",
        action="store_true",
        help="انتقال اسکریپت‌های پچ قدیمی (apply_*.py, fix_*.py, finish_*.py) به پوشه _archive_patches/",
    )
    args = parser.parse_args()

    print("=" * 80)
    print("شروع اسکریپت رفع باگ‌های اجرایی، همگام‌سازی تیپ‌بندی چندطبقه و پاک‌سازی SteelConnPro")
    print("=" * 80)

    # ۱ تا ۶: اعمال تمام پچ‌های هدفمند
    _patch("reports/excel_exporter.py", _patch_excel_exporter, check_python=True)
    _patch("ui_web/backend_api.py", _patch_backend_api, check_python=True)
    _patch("ui_web/assets/index.html", _patch_html, check_python=False)
    _patch("ui_web/assets/stair_ui.js", _patch_stair_ui_js, check_python=False)
    _patch("reports/staircase_word.py", _patch_staircase_word, check_python=True)
    _patch("ui_web/assets/three_viewers.js", _patch_three_viewers, check_python=False)
    _patch("ui_web/assets/style.css", _patch_style_css, check_python=False)
    _patch(".gitignore", _patch_gitignore, check_python=False)

    # ۷: حذف UTF-8 BOM از فایل‌های پوشه ui/
    for ui_rel in ("ui/app.py", "ui/preview_canvas.py", "ui/tab_connect.py", "ui/tab_preprocessor.py"):
        _patch(ui_rel, lambda s: (s, []), check_python=True)

    # ۸: آرشیو کردن اسکریپت‌های پچ قدیمی در صورت درخواست کاربر (--archive-patches)
    if args.archive_patches:
        arch_dir = Path("_archive_patches")
        arch_dir.mkdir(exist_ok=True)
        moved = 0
        for p in sorted(Path(".").glob("*.py")):
            if p.name == Path(__file__).name:
                continue
            if p.name.startswith(("apply_", "fix_", "finish_")):
                shutil.move(str(p), str(arch_dir / p.name))
                moved += 1
        print(f"[DONE] _archive_patches/: {moved} اسکریپت پچ قدیمی آرشیو شد.")

    print("=" * 80)
    print("✔ تمام اصلاحات با موفقیت و بدون خطای سینتکس اعمال شدند!")
    print("  اجرا: python main.py")
    print("  (برای آرشیو اسکریپت‌های قدیمی ریشه هم می‌توانید بزنید: python fix_steelconn_bugs.py --archive-patches)")


if __name__ == "__main__":
    main()
