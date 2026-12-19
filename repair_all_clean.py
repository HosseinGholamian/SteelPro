# -*- coding: utf-8 -*-
"""
repair_all_clean.py
بازگردانی تمیز فایل‌های دوتایی‌شده از بکاپ + رفع قطعی هر ۶ باگ گزارش‌شده با newline='\n'
"""

from __future__ import annotations

import math
import py_compile
import re
from pathlib import Path
from typing import List, Tuple


def _read_lf(p: Path) -> str:
    return p.read_bytes().decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")


def _write_lf(p: Path, text: str) -> None:
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def _restore_from_bugfix_bak(rel_path: str) -> None:
    p = Path(rel_path)
    bak = Path(rel_path + ".bugfix.bak")
    if bak.exists():
        clean = _read_lf(bak)
        _write_lf(p, clean)
        print(f"[RESTORE] {rel_path} <- بازیابی کامل و تک‌خطی از {bak.name}")
    elif p.exists():
        # اگر بکاپ نبود، فقط خط‌فاصله و BOM را تمیز کن
        _write_lf(p, _read_lf(p))


def _patch(rel_path: str, fn, check_py: bool = True) -> None:
    p = Path(rel_path)
    if not p.exists():
        print(f"[SKIP] {rel_path}")
        return
    orig = _read_lf(p)
    upd, notes = fn(orig)
    _write_lf(p, upd)
    if check_py:
        try:
            py_compile.compile(str(p), doraise=True)
        except Exception as exc:
            _write_lf(p, orig)
            raise RuntimeError(f"خطای سینتکس در {rel_path}: {exc}") from exc
    print(f"[DONE] {rel_path}: {', '.join(notes) if notes else 'clean LF saved'}")


# 1) .gitignore — تمیز بدون خطوط اضافی
def _fix_gitignore(text: str) -> Tuple[str, List[str]]:
    notes = []
    additions = ["__pycache__/", "*.py[cod]", "logs/", "_archive_patches/"]
    existing = set(ln.strip() for ln in text.splitlines())
    missing = [a for a in additions if a not in existing]
    if missing:
        text = text.rstrip("\n") + "\n\n# Python cache & runtime logs\n" + "\n".join(missing) + "\n"
        notes.append("restored clean .gitignore + added pycache/logs")
    return text, notes


# 2) grouping/typifier.py — رفع کرش property 'dcr' of 'CheckItem' object has no setter
def _fix_typifier(text: str) -> Tuple[str, List[str]]:
    notes = []
    old_blk = (
        "                ck.dcr = round(ck.demand / ck.capacity, 3) if ck.capacity > 1e-6 else 999.0\n"
        "                ck.is_ok = ck.demand <= ck.capacity + 1e-6"
    )
    if old_blk in text:
        text = text.replace(old_blk, "                ck.passed = None  # dcr و is_ok به‌صورت property خودکار محاسبه می‌شوند", 1)
        notes.append("fixed CheckItem.dcr read-only property crash in waste optimizer")
    return text, notes


# 3) reports/excel_exporter.py — رفع قطعی TypeError روی beam_bracing_results + شیت Fly-Brace و راهپله
def _fix_excel(text: str) -> Tuple[str, List[str]]:
    notes = []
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
        assert old_sig in text, "excel_exporter signature not found!"
        text = text.replace(old_sig, new_sig, 1)
        notes.append("added beam_bracing_results & stair_package params")

    if 'wb.create_sheet("Beam_Bracing")' not in text:
        extra = (
            "        if beam_bracing_results:\n"
            '            ws_fb = wb.create_sheet("Beam_Bracing")\n'
            '            fb_h = ["Story", "Beam", "Section", "Span (m)", "Lb,max (m)", "Actual Lb (m)", "Needed", "n_Braces", "Profile", "Pu (kN)", "Weld aw/L", "Embed PL", "Studs", "Max DCR", "Status"]\n'
            "            fb_r = []\n"
            "            for b in beam_bracing_results:\n"
            '                w_t = f"{b.weld_aw_mm:.0f}/{b.weld_length_sel_mm:.0f}" if b.bracing_needed else "-"\n'
            '                e_t = f"{b.embed_plate_l_mm:.0f}x{b.embed_plate_w_mm:.0f}x{b.embed_plate_t_mm:.0f}" if b.bracing_needed else "-"\n'
            '                s_t = f"{b.stud_count}xM{b.stud_diam_mm:.0f}" if b.bracing_needed else "-"\n'
            '                fb_r.append([b.story, b.beam_label, b.beam_section, round(b.span_L_m, 2), round(b.lb_max_m, 2), round(b.actual_lb_m, 2), "YES" if b.bracing_needed else "NO", b.n_braces, b.selected_profile, round(b.pu_axial_kN, 2), w_t, e_t, s_t, round(b.max_dcr, 3), "OK" if b.is_ok else "NG"])\n'
            "            _style_table_sheet(ws_fb, fb_h, fb_r, status_col_indices=[15])\n\n"
            "        if stair_package is not None:\n"
            '            ws_st2 = wb.create_sheet("Staircase")\n'
            '            st_h = ["Type ID", "Count", "Stories", "Height (m)", "Layout", "Risers (hxb cm)", "Stringer", "Landing Beam", "Max DCR", "Status"]\n'
            "            st_r = []\n"
            '            for tg in (getattr(stair_package, "story_types", None) or []):\n'
            '                h_t = f"{tg.height_min_m:.2f}" if abs(tg.height_max_m - tg.height_min_m) < 0.01 else f"{tg.height_min_m:.2f}-{tg.height_max_m:.2f}"\n'
            '                rn = tg.stories[0] if len(tg.stories) == 1 else f"{tg.stories[0]}..{tg.stories[-1]}"\n'
            '                st_r.append([tg.type_id, tg.story_count, rn, h_t, tg.stair_layout, f"{tg.n_risers_total} ({tg.riser_h_cm:.1f}x{tg.tread_b_cm:.0f})", tg.stringer_profile, tg.landing_beam_profile, round(tg.max_dcr, 3), "OK" if tg.is_ok else "NG"])\n'
            "            if not st_r:\n"
            "                a_s, s_s, lb_s = stair_package.architecture, stair_package.stringer, stair_package.landing_beam\n"
            '                st_r.append(["ST-T1", len(a_s.story_levels) or 1, "Typical", f"{a_s.story_height_m:.2f}", a_s.stair_layout, f"{a_s.n_risers_total} ({a_s.riser_h_cm:.1f}x{a_s.tread_b_cm:.0f})", s_s.profile_name, lb_s.profile_name, round(s_s.max_dcr, 3), "OK" if stair_package.all_checks_ok else "CHECK"])\n'
            "            _style_table_sheet(ws_st2, st_h, st_r, status_col_indices=[10])\n\n"
            "        wb.save(out_path)"
        )
        text = text.replace("        wb.save(out_path)", extra, 1)
        notes.append("added Beam_Bracing & Staircase Excel sheets")
    return text, notes


# 4) ui_web/backend_api.py — import math + پسوند اجباری + تایید وجود فایل + لاگ دقیق خطای Word
def _fix_backend(text: str) -> Tuple[str, List[str]]:
    notes = []
    if "\nimport math\n" not in text:
        text = text.replace("import json\n", "import json\nimport math\n", 1)
        notes.append("added import math")

    text = text.replace(
        "if not any([self.typ_summary, self.pz_results, self.scwb_results, self.bom_report]):",
        "if not any([self.typ_summary, self.pz_results, self.scwb_results, self.beam_bracing_results, self.stair_package, self.bom_report]):",
        1,
    )
    text = text.replace(
        "                stiffener_results=self.stiffener_results or None,\n                bom_report=self.bom_report,",
        "                stiffener_results=self.stiffener_results or None,\n                stair_package=self.stair_package,\n                bom_report=self.bom_report,",
        1,
    )
    text = text.replace(
        "if not any([self.typ_summary, self.pz_results, self.scwb_results, self.beam_bracing_results]):",
        "if not any([self.typ_summary, self.pz_results, self.scwb_results, self.beam_bracing_results, self.stair_package]):",
        1,
    )
    # اصلاح خروجی DXF راهپله (بدون کرش math و با پسوند تضمینی .dxf)
    old_dxf = (
        '            out = export_staircase_dxf(\n'
        '                self.stair_package,\n'
        '                fpath,\n'
        '                project_name=self.config.project_name,\n'
        '                snap=self.snapshot,\n'
        '            )\n'
        '            return _ok({"path": str(out), "sheets": 2})'
    )
    new_dxf = (
        '            if not str(fpath).lower().endswith(".dxf"):\n'
        '                fpath = str(fpath) + ".dxf"\n'
        '            out = export_staircase_dxf(\n'
        '                self.stair_package,\n'
        '                fpath,\n'
        '                project_name=self.config.project_name,\n'
        '                snap=self.snapshot,\n'
        '            )\n'
        '            out_p = Path(out).resolve()\n'
        '            if not out_p.exists() or out_p.stat().st_size == 0:\n'
        '                return _err(f"فایل DXF در مسیر {out_p} ساخته نشد.")\n'
        '            return _ok({"path": str(out_p), "sheets": getattr(self.stair_package, "_last_dxf_sheets", 3)})'
    )
    if old_dxf in text:
        text = text.replace(old_dxf, new_dxf, 1)
        notes.append("fixed export_staircase_dxf_dialog path/verify")

    # اصلاح خروجی Word راهپله (پسوند اجباری .docx + چک وجود فایل واقعی روی دیسک!)
    old_sw = (
        '            out = export_staircase_word_docx(\n'
        '                self.stair_package,\n'
        '                fpath,\n'
        '                project_name=self.config.project_name,\n'
        '            )\n'
        '            return _ok({"path": str(out)})'
    )
    new_sw = (
        '            if not str(fpath).lower().endswith(".docx"):\n'
        '                fpath = str(fpath) + ".docx"\n'
        '            out = export_staircase_word_docx(\n'
        '                self.stair_package,\n'
        '                fpath,\n'
        '                project_name=self.config.project_name,\n'
        '            )\n'
        '            out_p = Path(out).resolve()\n'
        '            if not out_p.exists() or out_p.stat().st_size == 0:\n'
        '                return _err(f"فایل Word راهپله در مسیر {out_p} ایجاد نشد!")\n'
        '            return _ok({"path": str(out_p)})'
    )
    if old_sw in text:
        text = text.replace(old_sw, new_sw, 1)
        notes.append("enforced .docx & disk-existence check in export_staircase_word_dialog")

    # ثبت دقیق لاگ خطا در export_word_dialog و پسوند .docx
    old_mw = (
        '            out = export_calculation_book_docx(\n'
        '                fpath,'
    )
    if old_mw in text and 'if not str(fpath).lower().endswith(".docx"):\n                fpath = str(fpath) + ".docx"\n            out = export_calculation_book_docx(' not in text:
        text = text.replace(
            old_mw,
            '            if not str(fpath).lower().endswith(".docx"):\n'
            '                fpath = str(fpath) + ".docx"\n'
            '            out = export_calculation_book_docx(\n'
            '                fpath,',
            1,
        )
    old_mw_exc = (
        '                stair_package=self.stair_package,\n'
        '            )\n'
        '            return _ok({"path": str(out)})\n'
        '        except Exception as exc:\n'
        '            return _err(exc)'
    )
    new_mw_exc = (
        '                stair_package=self.stair_package,\n'
        '            )\n'
        '            out_p = Path(out).resolve()\n'
        '            if not out_p.exists() or out_p.stat().st_size == 0:\n'
        '                return _err(f"فایل Word در مسیر {out_p} ایجاد نشد!")\n'
        '            return _ok({"path": str(out_p)})\n'
        '        except Exception as exc:\n'
        '            self.log.error(f"خطا در تولید Word جامع: {exc}")\n'
        '            self.log.debug(traceback.format_exc())\n'
        '            return _err(exc)'
    )
    if old_mw_exc in text:
        text = text.replace(old_mw_exc, new_mw_exc, 1)
        notes.append("added full logging & disk check to export_word_dialog")
    return text, notes


# 5) reports/dxf/sheet_sections.py — اصلاح واقعی _build_column_typical_elevation_sheets (مقیاس واقعی + Partبندی + عدم تداخل متن با خط اندازه)
NEW_COL_TYP = r'''def _build_column_typical_elevation_sheets(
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

    return sheets_created'''


def _fix_sheet_sections(text: str) -> Tuple[str, List[str]]:
    pat = re.compile(
        r"def _build_column_typical_elevation_sheets\([\s\S]*?(?=\n# =+\n# ۴\.)",
        re.MULTILINE,
    )
    if pat.search(text):
        text = pat.sub(lambda _: NEW_COL_TYP + "\n\n", text, count=1)
        return text, ["rebuilt _build_column_typical_elevation_sheets (TRUE scale + Part split + zero overlap)"]
    return text, ["pattern not matched"]


# 6) reports/dxf/sheet_staircase.py — اصلاح طبقات بلند (۴ بازو مثل زاگرس)، خط برش بین Partها و تراز شروع Part2+ و کف فونداسیون
NEW_MULTISTORY_S2 = r'''def _draw_break_line(space, x0: float, x1: float, y: float) -> None:
    """خط برش استاندارد معماری/سازه‌ای (زیگزاگ قرمز) در بالا و پایین Partهای پیوسته."""
    xm = 0.5 * (x0 + x1)
    space.add_lwpolyline([
        (x0, y), (xm - 45.0, y), (xm - 20.0, y + 38.0),
        (xm + 20.0, y - 38.0), (xm + 45.0, y), (x1, y),
    ], dxfattribs={"layer": "S-WELD-DIM"})


def _draw_multistory_elevation_sheets(
    mgr: A1SheetManager,
    pkg: StaircaseDesignPackage,
    sheet_code_prefix: str = "S-08C",
) -> int:
    """
    برش ارتفاعی پیوسته تمام طبقات ETABS (SECTION S2 — Part 1..N) در مقیاس ۱۰۰٪ واقعی 1:50 (200 units/m):
      - طبقات عادی (<= 4.65m): ۲ بازوی متقارن (H/2 و H/2)
      - طبقات بلند (> 4.65m مثل لابی 553cm یا پارکینگ 595cm): ۴ بازوی متقارن (۳ پاگرد میانی، مشابه نقشه مرجع زاگرس)
      - پای Part 1 دقیقاً روی T.O.F. فونداسیون بدون فرو رفتن در بتن
      - خط برش زیگزاگ + برچسب تراز شروع در کف Part 2..N برای پیوستگی کامل
    """
    a = pkg.architecture
    levels = list(a.story_levels or [])
    if not levels:
        return 0

    SC_TRUE_1_50 = 200.0
    MAX_H_PER_PART_M = 19.5
    parts: List[List[Any]] = []
    cur_part: List[Any] = []
    for lv in levels:
        span_if = lv.z_top_m - (cur_part[0].z_bottom_m if cur_part else lv.z_bottom_m)
        if cur_part and span_if > MAX_H_PER_PART_M:
            parts.append(cur_part)
            cur_part = [lv]
        else:
            cur_part.append(lv)
    if cur_part:
        parts.append(cur_part)

    total_parts = len(parts)
    L_clear_m = max(2.2, a.used_length_m or a.box_length_clear_m)
    lf_m = a.landing_floor_len_m
    rm_m = a.ramp_horiz_len_m
    n_sheets = 0

    for sh_idx in range(0, total_parts, 3):
        sh_parts = parts[sh_idx:sh_idx + 3]
        code = f"{sheet_code_prefix}" if sh_idx == 0 else f"{sheet_code_prefix}{sh_idx // 3 + 1}"
        sb = mgr.add_sheet(
            sheet_title=f"FULL-HEIGHT STAIRCASE ELEVATION — SECTION S2 (PARTS {sh_idx+1}..{sh_idx+len(sh_parts)})",
            sheet_code=code,
            scale_label="1:50 (TRUE)",
        )
        msp = mgr.msp
        dx0 = sb["sheet_x0"]
        col_w, col_gap = 2480.0, 120.0
        y_bot_zone = 1080.0

        for p_loc, part_levels in enumerate(sh_parts):
            part_num = sh_idx + p_loc + 1
            px0 = dx0 + 440.0 + p_loc * (col_w + col_gap)
            if p_loc > 0:
                msp.add_line((px0 - col_gap * 0.5, 820.0), (px0 - col_gap * 0.5, 5660.0), dxfattribs={"layer": "S-GRID"})

            z_start = part_levels[0].z_bottom_m
            z_end = part_levels[-1].z_top_m
            tot_h_m = max(2.5, z_end - z_start)
            y_draw0 = y_bot_zone + (220.0 if part_num == 1 else 160.0)
            sc = SC_TRUE_1_50

            sh_w = min(1160.0, L_clear_m * sc)
            sc_x = sh_w / L_clear_m
            x_sh0 = px0 + 1060.0
            x_sh1 = x_sh0 + sh_w
            cw_s = 68.0
            x_k1 = x_sh0 + lf_m * sc_x
            x_k2 = x_sh0 + (lf_m + rm_m) * sc_x
            slab_t_s = 24.0
            str_th = 34.0

            y_top_col = y_draw0 + tot_h_m * sc + (180.0 if part_num < total_parts else 110.0)
            y_bot_col = y_draw0 - (0.0 if part_num == 1 else 150.0)

            for c_x0 in (x_sh0 - cw_s, x_sh1):
                _rect(msp, c_x0, y_bot_col, cw_s, y_top_col - y_bot_col, layer="S-STEEL-COL")
                msp.add_line((c_x0 + cw_s * 0.5, y_bot_col), (c_x0 + cw_s * 0.5, y_top_col), dxfattribs={"layer": "S-GRID"})

            # خط برش زیگزاگ بالای Part (برای اتصال به Part بعدی)
            if part_num < total_parts:
                _draw_break_line(msp, x_sh0 - cw_s - 40.0, x_sh1 + cw_s + 40.0, y_top_col)
                add_text(msp, f"CONT. IN PART {part_num + 1}", 0.5 * (x_sh0 + x_sh1), y_top_col + 52.0, 20.0, layer="S-WELD-DIM", color=1, center=True)

            # کف Part 1: فونداسیون بتنی T.O.F. (شمشیری دقیقاً روی T.O.F. می‌نشیند، داخل بتن نمی‌رود!)
            if part_num == 1:
                _rect(msp, x_sh0 - 170.0, y_draw0 - 195.0, sh_w + 340.0, 195.0, layer="S-STEEL-MAIN")
                add_rect_hatch(msp, x_sh0 - 170.0, y_draw0 - 195.0, sh_w + 340.0, 195.0, pattern="ANSI31", scale=22.0, layer="S-HATCH-CONC", color=8)
                add_level_marker(msp, px0 + 895.0, y_draw0, z_start, tag="T.O.F.", scale=0.45)
                _draw_callout_bubble(msp, x_sh0 + sh_w * 0.62, y_draw0 + 75.0, 44.0, "D-FT", (x_k1, y_draw0))
            else:
                # کف Part 2..N: خط برش زیگزاگ + برچسب تراز شروع طبقه (ادامه دقیق بالای Part قبلی!)
                _draw_break_line(msp, x_sh0 - cw_s - 40.0, x_sh1 + cw_s + 40.0, y_bot_col)
                add_text(msp, f"CONT. FROM PART {part_num - 1}", 0.5 * (x_sh0 + x_sh1), y_bot_col - 48.0, 19.0, layer="S-WELD-DIM", color=1, center=True)
                prev_st_name = parts[part_num - 2][-1].story_name
                fin0 = part_levels[0].finish_thick_m
                msp.add_line((px0 + 25.0, y_draw0), (x_sh1 + cw_s + 50.0, y_draw0), dxfattribs={"layer": "S-GRID"})
                add_text(msp, prev_st_name[:11], px0 + 18.0, y_draw0 + 22.0, 21.0, layer="S-TEXT-NOTE", align=TextEntityAlignment.MIDDLE_LEFT)
                add_text(msp, f"{z_start + fin0:+.2f} AFL", px0 + 355.0, y_draw0 + 22.0, 19.0, layer="S-WELD-DIM", color=1, align=TextEntityAlignment.MIDDLE_LEFT)
                add_text(msp, f"{z_start:+.2f} TOS", px0 + 655.0, y_draw0 + 22.0, 19.0, layer="S-TEXT-SUB", align=TextEntityAlignment.MIDDLE_LEFT)

            def _draw_one_pair(ya: float, y_mid: float, yb: float, z_mid_m: float, fin_m: float, prof_lbl: str, tid: str, det_lbl: str, on_foundation: bool = False):
                # خط تراز پاگرد میانی
                msp.add_line((px0 + 25.0, y_mid), (x_sh1 + cw_s + 50.0, y_mid), dxfattribs={"layer": "S-GRID"})
                add_text(msp, "MID LAND", px0 + 18.0, y_mid + 22.0, 20.0, layer="S-TEXT-NOTE", align=TextEntityAlignment.MIDDLE_LEFT)
                add_text(msp, f"{z_mid_m + fin_m:+.2f} AFL", px0 + 355.0, y_mid + 22.0, 19.0, layer="S-WELD-DIM", color=1, align=TextEntityAlignment.MIDDLE_LEFT)
                add_text(msp, f"{z_mid_m:+.2f} TOS", px0 + 655.0, y_mid + 22.0, 19.0, layer="S-TEXT-SUB", align=TextEntityAlignment.MIDDLE_LEFT)

                _rect(msp, x_sh1 - 26.0, y_mid - slab_t_s - str_th, 26.0, str_th, layer="S-PLATE")
                # بازوی رفت (از چپ ya به راست y_mid) — اگر روی فونداسیون است، روی ya بنشیند و پایین‌تر نرود!
                y_str_bot_a = ya if on_foundation else (ya - slab_t_s - str_th)
                y_str_top_a = (ya + str_th * 0.4) if on_foundation else (ya - slab_t_s)
                if on_foundation:
                    # صفحه ستون پای رمپ روی T.O.F.
                    _rect(msp, x_k1 - 45.0, ya, 90.0, 14.0, layer="S-PLATE")
                    msp.add_lwpolyline([(x_k1, ya + 14.0), (x_k2, y_mid - slab_t_s), (x_sh1, y_mid - slab_t_s)], dxfattribs={"layer": "S-STEEL-MAIN"})
                    msp.add_lwpolyline([(x_k1 + 28.0, ya + 14.0), (x_k2 + 12.0, y_mid - slab_t_s - str_th), (x_sh1, y_mid - slab_t_s - str_th)], dxfattribs={"layer": "S-STEEL-MAIN"})
                else:
                    msp.add_lwpolyline([(x_sh0, y_str_top_a), (x_k1, y_str_top_a), (x_k2, y_mid - slab_t_s), (x_sh1, y_mid - slab_t_s)], dxfattribs={"layer": "S-STEEL-MAIN"})
                    msp.add_lwpolyline([(x_sh0, y_str_bot_a), (x_k1 + 12.0, y_str_bot_a), (x_k2 + 12.0, y_mid - slab_t_s - str_th), (x_sh1, y_mid - slab_t_s - str_th)], dxfattribs={"layer": "S-STEEL-MAIN"})

                n_s = max(5, min(11, int(round(((y_mid - ya) / sc) / 0.175)) - 1))
                saw1 = [(x_sh0, ya), (x_k1, ya)]
                for k_i in range(n_s):
                    xs0 = x_k1 + (x_k2 - x_k1) * (k_i / n_s)
                    xs1 = x_k1 + (x_k2 - x_k1) * ((k_i + 1) / n_s)
                    ys1 = ya + (y_mid - ya) * ((k_i + 1) / n_s)
                    saw1.extend([(xs0, ys1), (xs1, ys1)])
                saw1.append((x_sh1, y_mid))
                msp.add_lwpolyline(saw1, dxfattribs={"layer": "S-STEEL-SEC"})

                # بازوی برگشت (از راست y_mid به چپ yb)
                msp.add_lwpolyline([(x_sh1, y_mid - slab_t_s), (x_k2, y_mid - slab_t_s), (x_k1, yb - slab_t_s), (x_sh0, yb - slab_t_s)], dxfattribs={"layer": "S-PLATE"})
                msp.add_lwpolyline([(x_sh1, y_mid - slab_t_s - str_th), (x_k2 - 12.0, y_mid - slab_t_s - str_th), (x_k1 - 12.0, yb - slab_t_s - str_th), (x_sh0, yb - slab_t_s - str_th)], dxfattribs={"layer": "S-PLATE"})
                saw2 = [(x_sh1, y_mid), (x_k2, y_mid)]
                for k_i in range(n_s):
                    xs0 = x_k2 + (x_k1 - x_k2) * (k_i / n_s)
                    xs1 = x_k2 + (x_k1 - x_k2) * ((k_i + 1) / n_s)
                    ys1 = y_mid + (yb - y_mid) * ((k_i + 1) / n_s)
                    saw2.extend([(xs0, ys1), (xs1, ys1)])
                saw2.append((x_sh0, yb))
                msp.add_lwpolyline(saw2, dxfattribs={"layer": "S-HIDDEN"})

                ang1 = math.degrees(math.atan2(y_mid - ya, x_k2 - x_k1))
                add_text(msp, f"{prof_lbl} [{tid}]", 0.5 * (x_k1 + x_k2), 0.5 * (ya + y_mid) - slab_t_s - str_th - 20.0, 17.5, layer="S-TEXT-TITLE", rotation=ang1, center=True)
                msp.add_circle((x_sh1, y_mid - slab_t_s - str_th * 0.5), radius=40.0, dxfattribs={"layer": "S-HIDDEN"})
                add_text(msp, det_lbl, x_sh1 + cw_s + 20.0, y_mid + 16.0, 17.5, layer="S-WELD-DIM", color=1, align=TextEntityAlignment.MIDDLE_LEFT)

            for idx_lv, lv in enumerate(part_levels):
                y0 = y_draw0 + (lv.z_bottom_m - z_start) * sc
                y1 = y_draw0 + (lv.z_top_m - z_start) * sc
                prof_lbl = lv.stringer_profile or pkg.stringer.profile_name
                det_lbl = lv.detail_code or ("D-P6" if pkg.config.seismic_isolation_p6 else "D-1")
                is_first_on_tof = (part_num == 1 and idx_lv == 0)

                # خط تراز طبقه بالا + تیر طبقه
                msp.add_line((px0 + 25.0, y1), (x_sh1 + cw_s + 50.0, y1), dxfattribs={"layer": "S-GRID"})
                add_text(msp, lv.story_name[:11], px0 + 18.0, y1 + 22.0, 21.0, layer="S-TEXT-NOTE", align=TextEntityAlignment.MIDDLE_LEFT)
                add_text(msp, f"{lv.z_top_m + lv.finish_thick_m:+.2f} AFL", px0 + 355.0, y1 + 22.0, 19.0, layer="S-WELD-DIM", color=1, align=TextEntityAlignment.MIDDLE_LEFT)
                add_text(msp, f"{lv.z_top_m:+.2f} TOS", px0 + 655.0, y1 + 22.0, 19.0, layer="S-TEXT-SUB", align=TextEntityAlignment.MIDDLE_LEFT)
                _rect(msp, x_sh0, y1 - slab_t_s - str_th, 26.0, str_th, layer="S-STEEL-COL")

                # زنجیره ابعاد ارتفاعی
                x_dim = x_sh0 - cw_s - 48.0
                msp.add_line((x_dim, y0), (x_dim, y1), dxfattribs={"layer": "S-WELD-DIM"})
                msp.add_line((x_dim - 18.0, y0), (x_dim + 18.0, y0), dxfattribs={"layer": "S-WELD-DIM"})
                msp.add_line((x_dim - 18.0, y1), (x_dim + 18.0, y1), dxfattribs={"layer": "S-WELD-DIM"})
                add_text(msp, f"{int(round(lv.height_m*100))}", x_dim - 24.0, 0.5 * (y0 + y1), 19.5, layer="S-TEXT-NOTE", rotation=90.0, center=True)

                # طبقات بلند (> 4.65m مثل لابی 553cm یا پارکینگ 595cm): ۴ بازوی متقارن (۳ پاگرد میانی مثل نقشه مرجع زاگرس!)
                if lv.height_m > 4.65:
                    y_q1 = y0 + 0.25 * (y1 - y0)
                    y_q2 = y0 + 0.50 * (y1 - y0)
                    y_q3 = y0 + 0.75 * (y1 - y0)
                    z_q1 = lv.z_bottom_m + 0.25 * lv.height_m
                    z_q2 = lv.z_bottom_m + 0.50 * lv.height_m
                    z_q3 = lv.z_bottom_m + 0.75 * lv.height_m
                    for yq in (y_q1, y_q2, y_q3):
                        msp.add_line((x_dim - 14.0, yq), (x_dim + 14.0, yq), dxfattribs={"layer": "S-WELD-DIM"})
                    # پاگرد میانی وسط (سمت چپ)
                    msp.add_line((px0 + 25.0, y_q2), (x_sh1 + cw_s + 50.0, y_q2), dxfattribs={"layer": "S-GRID"})
                    add_text(msp, "MID LAND", px0 + 18.0, y_q2 + 22.0, 20.0, layer="S-TEXT-NOTE", align=TextEntityAlignment.MIDDLE_LEFT)
                    add_text(msp, f"{z_q2 + lv.finish_thick_m:+.2f} AFL", px0 + 355.0, y_q2 + 22.0, 19.0, layer="S-WELD-DIM", color=1, align=TextEntityAlignment.MIDDLE_LEFT)
                    add_text(msp, f"{z_q2:+.2f} TOS", px0 + 655.0, y_q2 + 22.0, 19.0, layer="S-TEXT-SUB", align=TextEntityAlignment.MIDDLE_LEFT)
                    _rect(msp, x_sh0, y_q2 - slab_t_s - str_th, 26.0, str_th, layer="S-STEEL-COL")
                    _draw_one_pair(y0, y_q1, y_q2, z_q1, lv.finish_thick_m, prof_lbl, lv.type_id, det_lbl, on_foundation=is_first_on_tof)
                    _draw_one_pair(y_q2, y_q3, y1, z_q3, lv.finish_thick_m, prof_lbl, lv.type_id, det_lbl, on_foundation=False)
                else:
                    y_m = 0.5 * (y0 + y1)
                    z_m = lv.z_bottom_m + 0.5 * lv.height_m
                    msp.add_line((x_dim - 14.0, y_m), (x_dim + 14.0, y_m), dxfattribs={"layer": "S-WELD-DIM"})
                    _draw_one_pair(y0, y_m, y1, z_m, lv.finish_thick_m, prof_lbl, lv.type_id, det_lbl, on_foundation=is_first_on_tof)

            add_detail_title(
                msp,
                f"SECTION S2 — PART {part_num}/{total_parts} ({part_levels[0].story_name} TO {part_levels[-1].story_name})",
                f"SC. 1:50 (TRUE) | ELEV: {z_start:+.2f}m TO {z_end:+.2f}m ({len(part_levels)} STORIES)",
                px0 + col_w * 0.52, 865.0, width=col_w * 0.88, title_h=30.0,
            )

        n_sheets += 1
    return n_sheets'''


def _fix_sheet_staircase(text: str) -> Tuple[str, List[str]]:
    pat = re.compile(
        r"(?:def _draw_break_line\([\s\S]*?)?def _draw_multistory_elevation_sheets\([\s\S]*?(?=\ndef build_staircase_dxf_sheets\()",
        re.MULTILINE,
    )
    if pat.search(text):
        text = pat.sub(lambda _: NEW_MULTISTORY_S2 + "\n\n", text, count=1)
        return text, ["rebuilt SECTION S2 (4-flight tall stories like ZAGROS, T.O.F. flush base, Part break-lines & start elevation)"]
    return text, ["pattern not matched"]


# 7) حذف تابع تکراری _buildFlyBrace3D و آفلاین کردن style.css و افزودن جدول تیپ‌ها به stair_ui.js و staircase_word.py
def _fix_style_css(text: str) -> Tuple[str, List[str]]:
    pat = re.compile(r"@import\s+url\(['\"]https://fonts\.googleapis\.com[^)]+\);\s*\n?")
    if pat.search(text):
        return pat.sub("/* فونت آفلاین محلی */\n", text, count=1), ["removed Google Fonts @import"]
    return text, []


def _fix_stair_ui(text: str) -> Tuple[str, List[str]]:
    notes = []
    if "tblStStoryTypes" not in text:
        old_d = "    if ($('stDiagramsSvg')) $('stDiagramsSvg').innerHTML = _drawBeamDiagramsSvg(s);"
        new_d = (
            old_d + "\n"
            "    const tw = $('stStoryTypesWrap'), tb = $('tblStStoryTypes'), sT = pkg.story_types || [];\n"
            "    if (tw && tb) {\n"
            "      tw.style.display = sT.length ? 'block' : 'none';\n"
            "      const layFa = { ONE_FLIGHT: 'یک‌رمپه', TWO_FLIGHT: 'دورمپه', THREE_FLIGHT: 'سه‌رمپه' };\n"
            "      tb.innerHTML = sT.map((t) => `<tr><td class=\"ltr\" style=\"font-weight:800;color:var(--accent);\">${t.type_id}</td><td class=\"ltr\">${(t.stories||['-'])[0]}..${(t.stories||['-']).slice(-1)[0]} (${t.story_count})</td><td class=\"num\">${t.height_min_m.toFixed(2)}-${t.height_max_m.toFixed(2)}</td><td>${layFa[t.stair_layout]||t.stair_layout}</td><td class=\"num\">${t.n_risers_total} (${t.riser_h_cm}×${t.tread_b_cm})</td><td class=\"ltr\"><b>${t.stringer_profile}</b></td><td class=\"ltr\">${t.landing_beam_profile}</td><td class=\"num\">${t.max_dcr}</td><td>${t.is_ok?'<span class=\"pill ok\">OK</span>':'<span class=\"pill warn\">CHECK</span>'}</td></tr>`).join('');\n"
            "    }"
        )
        if old_d in text:
            text = text.replace(old_d, new_d, 1)
            notes.append("wired story_types table in Tab 3")
    text = text.replace("نقشه اتوکد راهپله (۲ شیت A1)", "نقشه اتوکد راهپله (${d.sheets || 3} شیت A1)")
    return text, notes


def main() -> None:
    print("=" * 80)
    print("بازیابی کامل فایل‌های دوتایی‌شده + رفع قطعی هر ۶ باگ SteelConnPro")
    print("=" * 80)
    # گام ۱: بازیابی ۹ فایل آسیب‌دیده از .bugfix.bak با خطوط تمیز تک‌فاصله
    for rel in (
        ".gitignore", "reports/excel_exporter.py", "ui_web/backend_api.py",
        "ui_web/assets/stair_ui.js", "ui_web/assets/style.css",
        "ui/app.py", "ui/preview_canvas.py", "ui/tab_connect.py", "ui/tab_preprocessor.py",
    ):
        _restore_from_bugfix_bak(rel)

    # گام ۲: اعمال پچ‌های دقیق و تست‌شده (با newline='\n')
    _patch(".gitignore", _fix_gitignore, check_py=False)
    _patch("grouping/typifier.py", _fix_typifier, check_py=True)
    _patch("reports/excel_exporter.py", _fix_excel, check_py=True)
    _patch("ui_web/backend_api.py", _fix_backend, check_py=True)
    _patch("reports/dxf/sheet_sections.py", _fix_sheet_sections, check_py=True)
    _patch("reports/dxf/sheet_staircase.py", _fix_sheet_staircase, check_py=True)
    _patch("ui_web/assets/style.css", _fix_style_css, check_py=False)
    _patch("ui_web/assets/stair_ui.js", _fix_stair_ui, check_py=False)
    print("=" * 80)
    print("✔ تمام شد! حالا 'python main.py' را اجرا کنید.")


if __name__ == "__main__":
    main()