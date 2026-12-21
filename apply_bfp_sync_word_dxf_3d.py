# -*- coding: utf-8 -*-
"""
apply_bfp_web_sync_all_outputs.py
همگام‌سازی کامل آرایش ردیف×ستون پیچ جان اتصال BFP (تک‌ستونه و دو‌ستونه) و خمش خروج‌از‌مرکز در تمام خروجی‌ها:
  1. reports/word_exporter.py       (کادر MathCAD/OMML: نمایش rows×cols، ex، Mu=Vf·ex، Ru_max، Ubs و ابعاد h×w×t)
  2. ui/preview_canvas.py           (شماتیک Matplotlib درون Word: ترسیم دقیق آرایش rows×cols پیچ جان)
  3. reports/dxf/sheet_connections.py (اتوکد DXF S-05: جدول Schedule با PL h×w×t و rows×cols + ترسیم ۲ستونه در نمای جانبی)
  4. reports/excel_exporter.py      (اکسل Connection_Types: نمایش PL h×w×t و rows×cols @s)
  5. ui_web/assets/three_viewers.js (نمای سه‌بعدی Three.js: ترسیم دقیق rows×cols پیچ روی ورق جان BFP)
  6. ui_web/assets/svg_drawers.js   (نمای دوبعدی SVG: ترسیم دقیق rows×cols پیچ روی ورق جان BFP)
"""

from __future__ import annotations

import py_compile
from pathlib import Path
from typing import List, Tuple


def _read_lf(p: Path) -> str:
    return p.read_bytes().decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")


def _write_lf(p: Path, text: str) -> None:
    p.write_text(text, encoding="utf-8", newline="\n")


def _patch_file(rel_path: str, fn, check_py: bool = True) -> None:
    p = Path(rel_path)
    if not p.exists():
        raise FileNotFoundError(f"فایل یافت نشد: {rel_path}")
    orig = _read_lf(p)
    upd, notes = fn(orig)
    if upd == orig:
        print(f"[OK  ] {rel_path}: قبلاً به‌روز است.")
        return
    _write_lf(p, upd)
    if check_py:
        try:
            py_compile.compile(str(p), doraise=True)
        except Exception as exc:
            _write_lf(p, orig)
            raise RuntimeError(f"خطای سینتکس در {rel_path} (بازگردانی شد): {exc}") from exc
    print(f"[DONE] {rel_path}: {', '.join(notes)}")


def _patch_word_exporter(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    old_w = (
        '            (\n'
        '                "ورق تکی جان و جوش به بال ستون",\n'
        '                _mr(f"PL {wb.get(\'plate_height_mm\', 0):.0f}×{wb.get(\'plate_width_mm\', 0):.0f}×{wb.get(\'plate_thickness_mm\', 0):.0f} mm  |  "\n'
        '                    f"{wb.get(\'bolt_count\', 0)}×{wb.get(\'bolt_type\', \'\')}  |  Weld 2×aw={wb.get(\'weld_aw_mm\', 0):.0f} mm"),\n'
        '                f"Vf = {vf:.1f} kN", None,\n'
        '            ),\n'
    )
    new_w = (
        '            (\n'
        '                f"ورق تکی جان و پیچ‌ها ({wb.get(\'bolt_rows\', wb.get(\'bolt_count\', 0))}×{wb.get(\'bolt_cols\', 1)} — خروج از مرکز و جوش توأم)",\n'
        '                _mr(f"PL {wb.get(\'plate_height_mm\', 0):.0f}×{wb.get(\'plate_width_mm\', 0):.0f}×{wb.get(\'plate_thickness_mm\', 0):.0f} mm  |  "\n'
        '                    f"{wb.get(\'bolt_rows\', wb.get(\'bolt_count\', 0))}×{wb.get(\'bolt_cols\', 1)} {wb.get(\'bolt_type\', \'\')} @{wb.get(\'bolt_spacing_mm\', 0):.0f}mm  |  "\n'
        '                    f"ex={wb.get(\'eccentricity_mm\', 0):.0f}mm ⇒ ")\n'
        '                + _mv("M", "u,w") + _mr(f" = {wb.get(\'Mu_web_kNm\', 0):.1f} kN·m  |  ")\n'
        '                + _mv("R", "u,max") + _mr(f" = {wb.get(\'critical_bolt_ru_kN\', 0):.1f} kN  |  2×aw={wb.get(\'weld_aw_mm\', 0):.0f}mm"),\n'
        '                f"Vf = {vf:.1f} kN | Ubs={wb.get(\'block_shear_ubs\', 1.0):.1f}", None,\n'
        '            ),\n'
    )
    if "Mu_web_kNm" not in text:
        assert old_w in text, "BFP web block not found in reports/word_exporter.py"
        text = text.replace(old_w, new_w, 1)
        notes.append("synced BFP web rows×cols, ex, Mu_web, Ru_max & Ubs in Word OMML MathCAD block")
    return text, notes


def _patch_preview_canvas(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    old_p = (
        '        # ورق تکی جان\n'
        '        h_wp = float(wb.get("plate_height_mm", d * 0.75))\n'
        '        w_wp = float(wb.get("plate_width_mm", 120.0))\n'
        '        ax.add_patch(patches.Rectangle((0, -h_wp / 2.0), w_wp, h_wp, facecolor=COLOR_WEB_TAB, edgecolor="#111", lw=1.0, alpha=0.82))\n'
        '        n_wb = int(wb.get("bolt_count", 4))\n'
        '        for by in np.linspace(-h_wp * 0.35, h_wp * 0.35, max(1, n_wb)):\n'
        '            ax.add_patch(patches.Circle((w_wp * 0.58, by), max(7.0, d * 0.018), facecolor=COLOR_BOLT))\n'
    )
    new_p = (
        '        # ورق تکی جان (با نمایش دقیق آرایش ۱ یا ۲ ستونه پیچ‌ها)\n'
        '        h_wp = float(wb.get("plate_height_mm", d * 0.75))\n'
        '        w_wp = float(wb.get("plate_width_mm", 120.0))\n'
        '        ax.add_patch(patches.Rectangle((0, -h_wp / 2.0), w_wp, h_wp, facecolor=COLOR_WEB_TAB, edgecolor="#111", lw=1.0, alpha=0.82))\n'
        '        n_wcols = max(1, int(wb.get("bolt_cols", 1) or 1))\n'
        '        n_wrows = int(wb.get("bolt_rows", 0) or 0) or max(2, int((int(wb.get("bolt_count", 4) or 4) + n_wcols - 1) // n_wcols))\n'
        '        xs_w = [w_wp * 0.58] if n_wcols == 1 else list(np.linspace(w_wp * 0.36, w_wp * 0.76, n_wcols))\n'
        '        ys_w = list(np.linspace(-h_wp * 0.40, h_wp * 0.40, max(2, n_wrows)))\n'
        '        for bx_w in xs_w:\n'
        '            for by in ys_w:\n'
        '                ax.add_patch(patches.Circle((bx_w, by), max(7.0, d * 0.016), facecolor=COLOR_BOLT))\n'
        '        ax.text(w_wp + 25.0, -h_wp * 0.32, f"Web: {n_wrows}x{n_wcols} {wb.get(\'bolt_type\',\'\')}\\nPL{h_wp:.0f}x{w_wp:.0f}x{wb.get(\'plate_thickness_mm\',0):.0f}", ha="left", va="center", fontsize=7.2, color=COLOR_DIM)\n'
    )
    if "n_wcols = max(1," not in text:
        assert old_p in text, "BFP web schematic block not found in ui/preview_canvas.py"
        text = text.replace(old_p, new_p, 1)
        notes.append("rendered exact bolt_rows×bolt_cols matrix in Word Matplotlib schematic")
    return text, notes


def _patch_dxf_sheet_connections(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    # ۱) افزودن پارامتر اختیاری bfp_web_cols به _draw_connection_2d_views برای نمایش ۲ ستون پیچ در دیتیل SIDE VIEW وقتی تیپ ۲ستونه وجود دارد
    old_sig = '    col_family: str = "BOX",\n) -> None:\n'
    new_sig = '    col_family: str = "BOX",\n    bfp_web_cols: int = 1,\n) -> None:\n'
    if "bfp_web_cols: int = 1," not in text and old_sig in text:
        text = text.replace(old_sig, new_sig, 1)
        notes.append("added bfp_web_cols param to _draw_connection_2d_views")

    old_draw = (
        '        _draw_rect(space, bx0, y_elev - bd * 0.35, 140.0, bd * 0.70, layer="S-STEEL-SEC")\n'
        '        if conn_type == "BFP":\n'
        '            for dy in (-110.0, -37.0, 37.0, 110.0):\n'
        '                space.add_blockref("BLK_BOLT", (bx0 + 80.0, y_elev + dy), dxfattribs={"xscale": 24.0, "yscale": 24.0, "layer": "S-BOLT"})\n'
    )
    new_draw = (
        '        wb_vis_w = 185.0 if (conn_type == "BFP" and bfp_web_cols >= 2) else 140.0\n'
        '        _draw_rect(space, bx0, y_elev - bd * 0.36, wb_vis_w, bd * 0.72, layer="S-STEEL-SEC")\n'
        '        if conn_type == "BFP":\n'
        '            xs_b_vis = (bx0 + 70.0, bx0 + 135.0) if bfp_web_cols >= 2 else (bx0 + 80.0,)\n'
        '            for dx_b in xs_b_vis:\n'
        '                for dy in (-125.0, -62.0, 0.0, 62.0, 125.0):\n'
        '                    space.add_blockref("BLK_BOLT", (dx_b, y_elev + dy), dxfattribs={"xscale": 22.0, "yscale": 22.0, "layer": "S-BOLT"})\n'
    )
    if "wb_vis_w =" not in text and old_draw in text:
        text = text.replace(old_draw, new_draw, 1)
        notes.append("updated BFP SIDE VIEW web bolts in DXF to support 1-col & 2-col layouts")

    old_call = '                col_family=col_family,\n            )\n'
    new_call = (
        '                col_family=col_family,\n'
        '                bfp_web_cols=max((int((g.design_result.web_connection or {}).get("bolt_cols", 1) or 1) for g in grp_list), default=1) if ctype == "BFP" else 1,\n'
        '            )\n'
    )
    if "bfp_web_cols=max(" not in text and old_call in text:
        text = text.replace(old_call, new_call, 1)

    # ۲) به‌روزرسانی جدول Schedule اتصال BFP (محدود به بلوک BFP با تکیه‌گاه total_bolt_count تا با RBS تداخل نکند!)
    old_sch = (
        '                f"{fl.get(\'total_bolt_count\', 0)}x{fl.get(\'bolt_type\', \'\')}",\n'
        '                f"PL{wb.get(\'plate_height_mm\', 0):.0f}x{wb.get(\'plate_thickness_mm\', 0):.0f}",\n'
        '                f"{wb.get(\'bolt_count\', 0)}x{wb.get(\'bolt_type\', \'\')}",\n'
    )
    new_sch = (
        '                f"{fl.get(\'total_bolt_count\', 0)}x{fl.get(\'bolt_type\', \'\')}",\n'
        '                f"PL{wb.get(\'plate_height_mm\', 0):.0f}x{wb.get(\'plate_width_mm\', 0):.0f}x{wb.get(\'plate_thickness_mm\', 0):.0f}",\n'
        '                f"{wb.get(\'bolt_rows\', wb.get(\'bolt_count\', 0))}x{wb.get(\'bolt_cols\', 1)} {wb.get(\'bolt_type\', \'\')}",\n'
    )
    if "wb.get('bolt_rows', wb.get('bolt_count', 0))}x{wb.get('bolt_cols', 1)}" not in text:
        assert old_sch in text, "BFP schedule row not found in reports/dxf/sheet_connections.py"
        text = text.replace(old_sch, new_sch, 1)
        notes.append("synced BFP DXF Schedule to show PL h×w×t and exact rows×cols web bolt layout")

    return text, notes


def _patch_excel_exporter(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    old_ex = '                    wb_txt = f"PL {wb_d.get(\'plate_height_mm\',0):.0f}x{wb_d.get(\'plate_thickness_mm\',0):.0f} | {wb_d.get(\'bolt_count\',0)}x{wb_d.get(\'bolt_type\',\'\')} aw={wb_d.get(\'weld_aw_mm\',0):.0f}"\n'
    new_ex = '                    wb_txt = f"PL {wb_d.get(\'plate_height_mm\',0):.0f}x{wb_d.get(\'plate_width_mm\',0):.0f}x{wb_d.get(\'plate_thickness_mm\',0):.0f} | {wb_d.get(\'bolt_rows\',wb_d.get(\'bolt_count\',0))}x{wb_d.get(\'bolt_cols\',1)} {wb_d.get(\'bolt_type\',\'\')} @{wb_d.get(\'bolt_spacing_mm\',0):.0f} aw={wb_d.get(\'weld_aw_mm\',0):.0f}"\n'
    if "wb_d.get('bolt_cols',1)" not in text:
        assert old_ex in text, "BFP excel row not found in reports/excel_exporter.py"
        text = text.replace(old_ex, new_ex, 1)
        notes.append("synced BFP web rows×cols & full plate dims in Excel Connection_Types")
    return text, notes


def _patch_three_viewers(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    old_3d = (
        "      for (const by of _lin(-hwp * 0.36, hwp * 0.36, wb.bolt_count || 4)) {\n"
        "        _addBolt(root, wwp * 0.6, by, tw / 2 + twp / 2, 0.013, tw + twp + 0.032, 'z', M.boltMat);\n"
        "      }\n"
        "      labels.push(\n"
        "        { pos: [lp * 0.55, d / 2 + tp + 0.09, 0], text: `BFP: PL ${fl.plate_length_mm}×${fl.plate_thickness_mm}mm | ${fl.total_bolt_count}×${fl.bolt_type}`, color: '#fb923c' },\n"
        "        { pos: [wwp * 0.7, 0, bf * 0.6], text: `Web: ${wb.bolt_count || 0}×${wb.bolt_type || '-'} PL${wb.plate_thickness_mm || 0}mm`, color: '#34d399' }\n"
        "      );\n"
    )
    new_3d = (
        "      const wCols = Math.max(1, wb.bolt_cols || 1);\n"
        "      const wRows = wb.bolt_rows || Math.max(2, Math.ceil((wb.bolt_count || 4) / wCols));\n"
        "      const wXs = wCols === 1 ? [wwp * 0.58] : _lin(wwp * 0.36, wwp * 0.78, wCols);\n"
        "      for (const bxw of wXs) {\n"
        "        for (const by of _lin(-hwp * 0.40, hwp * 0.40, wRows)) {\n"
        "          _addBolt(root, bxw, by, tw / 2 + twp / 2, 0.013, tw + twp + 0.032, 'z', M.boltMat);\n"
        "        }\n"
        "      }\n"
        "      labels.push(\n"
        "        { pos: [lp * 0.55, d / 2 + tp + 0.09, 0], text: `BFP: PL ${fl.plate_length_mm}×${fl.plate_thickness_mm}mm | ${fl.total_bolt_count}×${fl.bolt_type}`, color: '#fb923c' },\n"
        "        { pos: [wwp * 0.7, 0, bf * 0.6], text: `Web: ${wRows}×${wCols} ${wb.bolt_type || '-'} PL${wb.plate_height_mm || 0}×${wb.plate_width_mm || 0}×${wb.plate_thickness_mm || 0}`, color: '#34d399' }\n"
        "      );\n"
    )
    if "const wCols = Math.max(1, wb.bolt_cols || 1);" not in text:
        assert old_3d in text, "BFP web 3D block not found in ui_web/assets/three_viewers.js"
        text = text.replace(old_3d, new_3d, 1)
        notes.append("rendered exact rows×cols BFP web bolts in Three.js 3D viewer")
    return text, notes


def _patch_svg_drawers(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    old_2d = (
        "      parts += drawBolts([wwp * 0.56], lin(-hwp * 0.35, hwp * 0.35, wb.bolt_count || 4), Math.max(7, d * 0.017));\n"
        "      parts += _leader(wwp * 0.6, hwp * 0.3, wwp + d * 0.25, d / 2 + tp + fs * 1.8, wwp + d * 0.5, `Web Tab: PL ${hwp}x${wwp}x${wb.plate_thickness_mm} | ${wb.bolt_count}x${wb.bolt_type} | aw=${wb.weld_aw_mm}mm`, fs * 0.85, '#10b981');\n"
    )
    new_2d = (
        "      const wCols2d = Math.max(1, wb.bolt_cols || 1);\n"
        "      const wRows2d = wb.bolt_rows || Math.max(2, Math.ceil((wb.bolt_count || 4) / wCols2d));\n"
        "      const wXs2d = wCols2d === 1 ? [wwp * 0.58] : lin(wwp * 0.36, wwp * 0.78, wCols2d);\n"
        "      parts += drawBolts(wXs2d, lin(-hwp * 0.40, hwp * 0.40, wRows2d), Math.max(7, d * 0.016));\n"
        "      parts += _leader(wwp * 0.6, hwp * 0.3, wwp + d * 0.25, d / 2 + tp + fs * 1.8, wwp + d * 0.5, `Web Tab: PL ${hwp}x${wwp}x${wb.plate_thickness_mm} | ${wRows2d}x${wCols2d} ${wb.bolt_type} | aw=${wb.weld_aw_mm}mm`, fs * 0.85, '#10b981');\n"
    )
    if "const wCols2d = Math.max(1, wb.bolt_cols || 1);" not in text:
        assert old_2d in text, "BFP web 2D SVG block not found in ui_web/assets/svg_drawers.js"
        text = text.replace(old_2d, new_2d, 1)
        notes.append("rendered exact rows×cols BFP web bolts in 2D SVG viewer")
    return text, notes


def main() -> None:
    print("=" * 92)
    print("همگام‌سازی کامل آرایش پیچ جان BFP (تک‌ستونه و دو‌ستونه) در Word، DXF، Excel و نمای 2D/3D")
    print("=" * 92)
    _patch_file("reports/word_exporter.py", _patch_word_exporter, check_py=True)
    _patch_file("ui/preview_canvas.py", _patch_preview_canvas, check_py=True)
    _patch_file("reports/dxf/sheet_connections.py", _patch_dxf_sheet_connections, check_py=True)
    _patch_file("reports/excel_exporter.py", _patch_excel_exporter, check_py=True)
    _patch_file("ui_web/assets/three_viewers.js", _patch_three_viewers, check_py=False)
    _patch_file("ui_web/assets/svg_drawers.js", _patch_svg_drawers, check_py=False)
    print("=" * 92)
    print("✔ هر ۶ خروجی (Word، شماتیک Word، اتوکد DXF، اکسل، Three.js 3D و SVG 2D) با طراحی جدید BFP همگام شدند!")


if __name__ == "__main__":
    main()
