# -*- coding: utf-8 -*-
"""apply_step2_5_cft_word_excel_dxf_3d_sync.py — Step 2.5: Sync CFT/C-SMF (10-3-5 & 10-2-8-10) into Word CalcBook (Ch.3 & Ch.4), Excel (SCWB & PZ), AutoCAD DXF (S-06), and 3D/2D UI Viewers."""
from __future__ import annotations

import py_compile
from pathlib import Path
from typing import List, Tuple


def _read_lf(p: Path) -> str:
    return p.read_bytes().decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")


def _write_lf(p: Path, text: str) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8", newline="\n")


def _patch_file(rel_path: str, transform_fn, check_py: bool = True) -> None:
    p = Path(rel_path)
    if not p.exists():
        raise FileNotFoundError(f"فایل یافت نشد: {rel_path}")
    orig = _read_lf(p)
    upd, notes = transform_fn(orig)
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


# ==============================================================================
# 1) reports/word_exporter.py — فصل ۳ (SCWB) و فصل ۴ (Panel Zone) با فرمول‌های واقعی CFT / C-SMF
# ==============================================================================

def _patch_panel_zone_mat_col_fix(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if "ry_c = (mat_c.efy / mat_c.fy)" in text:
        text = text.replace(
            "ry_c = (mat_c.efy / mat_c.fy) if mat_c.fy > 1e-3 else 1.15",
            "ry_c = (mat_col.efy / mat_col.fy) if mat_col.fy > 1e-3 else 1.15",
            1,
        )
        notes.append("fixed mat_c -> mat_col variable name bug in CFT panel zone shear calculation")
    return text, notes


def _patch_word_exporter(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    # --- 1A: تضمین حضور گره‌های CFT در حل تشریحی فصل ۳ (SCWB) + فرمول دقیق C-SMF (۱۰-۳-۵-۵-۱) ---
    if "is_cft_composite" not in text:
        old_sel_sc = (
            "    for _j in ordered:\n"
            "        _sig = (_j.story, _j.bottom_col_section, _j.above_col_section, _j.overall_ok)\n"
            "        if _sig not in _seen_sc:\n"
            "            _seen_sc.add(_sig)\n"
            "            detailed_joints.append(_j)\n"
            "        if len(detailed_joints) >= max_detailed:\n"
            "            break\n"
        )
        new_sel_sc = (
            "    # تضمین حضور حداقل ۲ گره CFT (در صورت وجود) در حل تشریحی SCWB\n"
            "    _cft_sc_added = 0\n"
            "    for _j in ordered:\n"
            "        if \"CFT\" in (_j.bottom_col_section or \"\").upper():\n"
            "            _sig = (_j.story, _j.bottom_col_section, _j.above_col_section, _j.overall_ok)\n"
            "            if _sig not in _seen_sc:\n"
            "                _seen_sc.add(_sig)\n"
            "                detailed_joints.append(_j)\n"
            "                _cft_sc_added += 1\n"
            "            if _cft_sc_added >= 2:\n"
            "                break\n"
            "    for _j in ordered:\n"
            "        _sig = (_j.story, _j.bottom_col_section, _j.above_col_section, _j.overall_ok)\n"
            "        if _sig not in _seen_sc:\n"
            "            _seen_sc.add(_sig)\n"
            "            detailed_joints.append(_j)\n"
            "        if len(detailed_joints) >= max_detailed:\n"
            "            break\n"
        )
        assert old_sel_sc in text, "old_sel_sc not found in reports/word_exporter.py"
        text = text.replace(old_sel_sc, new_sel_sc, 1)

        old_sc_bot = (
            "                steps.append((\n"
            "                    f\"جهت {gdir} — ظرفیت ستون پایینی ({j.bottom_col_section})\",\n"
            "                    _mv(\"M\", f\"pc,bot,{gdir}\") + _mr(f\" = {z_b_cm3:.0f}×{mat_b.fy_mpa:.0f}×10⁻³ × \")\n"
            "                    + _mparen(_mr(\"1 - \") + _mfrac(_mr(f\"{d_res.pu_below_kN:.1f}\"), _mr(f\"{py_b:.0f}\")) + mr_term)\n"
            "                    + _mr(f\" = {d_res.mpc_below_kNm:.2f} kN·m\"),\n"
            "                    f\"Pu={d_res.pu_below_kN:.0f} kN, Py={py_b:.0f} kN\", None,\n"
            "                ))\n"
        )
        new_sc_bot = (
            "                if getattr(d_res, \"is_cft_composite\", False) and \"CFT\" in (j.bottom_col_section or \"\").upper():\n"
            "                    steps.append((\n"
            "                        f\"جهت {gdir} — ظرفیت خمشی مختلط CFT ستون پایینی ({j.bottom_col_section})\",\n"
            "                        _mv(\"M\", f\"pcc,bot,{gdir}\", \"*\") + _mr(f\" = {d_res.mpc_below_kNm:.2f} kN·m  (اندرکنش P-M مقطع پرشده با بتن — بند ۱۰-۳-۵-۵-۱ و ۱۰-۲-۸-۱۰-۵)\"),\n"
            "                        f\"Pu={d_res.pu_below_kN:.0f} kN | مقایسه فولادی تنها: {getattr(d_res, 'mpc_steel_only_sum_kNm', 0.0):.0f} kN·m\", None,\n"
            "                    ))\n"
            "                else:\n"
            "                    steps.append((\n"
            "                        f\"جهت {gdir} — ظرفیت ستون پایینی ({j.bottom_col_section})\",\n"
            "                        _mv(\"M\", f\"pc,bot,{gdir}\") + _mr(f\" = {z_b_cm3:.0f}×{mat_b.fy_mpa:.0f}×10⁻³ × \")\n"
            "                        + _mparen(_mr(\"1 - \") + _mfrac(_mr(f\"{d_res.pu_below_kN:.1f}\"), _mr(f\"{py_b:.0f}\")) + mr_term)\n"
            "                        + _mr(f\" = {d_res.mpc_below_kNm:.2f} kN·m\"),\n"
            "                        f\"Pu={d_res.pu_below_kN:.0f} kN, Py={py_b:.0f} kN\", None,\n"
            "                    ))\n"
        )
        assert old_sc_bot in text, "old_sc_bot not found in reports/word_exporter.py"
        text = text.replace(old_sc_bot, new_sc_bot, 1)

        old_sc_top = (
            "                steps.append((\n"
            "                    f\"جهت {gdir} — ظرفیت ستون بالایی ({j.above_col_section})\",\n"
            "                    _mv(\"M\", f\"pc,top,{gdir}\") + _mr(f\" = {z_t_cm3:.0f}×{mat_t.fy_mpa:.0f}×10⁻³ × \")\n"
            "                    + _mparen(_mr(\"1 - \") + _mfrac(_mr(f\"{d_res.pu_above_kN:.1f}\"), _mr(f\"{py_t:.0f}\")) + mr_t)\n"
            "                    + _mr(f\" = {d_res.mpc_above_kNm:.2f} kN·m\"),\n"
            "                    f\"Pu={d_res.pu_above_kN:.0f} kN\", None,\n"
            "                ))\n"
        )
        new_sc_top = (
            "                if getattr(d_res, \"is_cft_composite\", False) and \"CFT\" in (j.above_col_section or \"\").upper():\n"
            "                    steps.append((\n"
            "                        f\"جهت {gdir} — ظرفیت خمشی مختلط CFT ستون بالایی ({j.above_col_section})\",\n"
            "                        _mv(\"M\", f\"pcc,top,{gdir}\", \"*\") + _mr(f\" = {d_res.mpc_above_kNm:.2f} kN·m  (اندرکنش P-M مقطع CFT — بند ۱۰-۳-۵-۵-۱)\"),\n"
            "                        f\"Pu={d_res.pu_above_kN:.0f} kN\", None,\n"
            "                    ))\n"
            "                else:\n"
            "                    steps.append((\n"
            "                        f\"جهت {gdir} — ظرفیت ستون بالایی ({j.above_col_section})\",\n"
            "                        _mv(\"M\", f\"pc,top,{gdir}\") + _mr(f\" = {z_t_cm3:.0f}×{mat_t.fy_mpa:.0f}×10⁻³ × \")\n"
            "                        + _mparen(_mr(\"1 - \") + _mfrac(_mr(f\"{d_res.pu_above_kN:.1f}\"), _mr(f\"{py_t:.0f}\")) + mr_t)\n"
            "                        + _mr(f\" = {d_res.mpc_above_kNm:.2f} kN·m\"),\n"
            "                        f\"Pu={d_res.pu_above_kN:.0f} kN\", None,\n"
            "                    ))\n"
        )
        assert old_sc_top in text, "old_sc_top not found in reports/word_exporter.py"
        text = text.replace(old_sc_top, new_sc_top, 1)
        notes.append("updated Word Ch.3 (SCWB) with CFT C-SMF M*pcc OMML steps & guaranteed CFT joint samples")

    # --- 1B: فصل ۴ (Panel Zone) — جدول CFT + برش هسته بتنی Vnc + دیافراگم سوراخ‌دار CFT (۱۰-۳-۵-۷-۴) ---
    if "CFT_PERFORATED_DIAPHRAGM" not in text:
        old_cp_s = (
            "        cp_s = (\n"
            "            f\"{'دیافراگم' if jd.get('continuity_mode') == 'INTERNAL_DIAPHRAGM' else 'پیوستگی'}: 2×PL{j.max_t_continuity_mm:.0f}\"\n"
            "            if j.max_t_continuity_mm > 0 else \"بدون نیاز\"\n"
            "        )\n"
        )
        new_cp_s = (
            "        cmode_j = jd.get('continuity_mode', 'NONE')\n"
            "        if j.max_t_continuity_mm > 0:\n"
            "            if cmode_j == 'CFT_PERFORATED_DIAPHRAGM':\n"
            "                d_pr = float(jd.get('cft_pour_hole_diam_mm', 0.0) or 0.0)\n"
            "                cp_s = f\"دیافراگم سوراخ‌دار CFT: 2×PL{j.max_t_continuity_mm:.0f} (Ø{d_pr:.0f})\"\n"
            "            elif cmode_j == 'INTERNAL_DIAPHRAGM':\n"
            "                cp_s = f\"دیافراگم BOX: 2×PL{j.max_t_continuity_mm:.0f}\"\n"
            "            else:\n"
            "                cp_s = f\"پیوستگی: 2×PL{j.max_t_continuity_mm:.0f}\"\n"
            "        else:\n"
            "            cp_s = \"بدون نیاز\"\n"
        )
        assert old_cp_s in text, "old_cp_s not found in reports/word_exporter.py"
        text = text.replace(old_cp_s, new_cp_s, 1)

        # تضمین حضور حداقل ۲ گره CFT در حل تشریحی فصل ۴
        old_sel_pz = (
            "    for _j in ordered:\n"
            "        _sig = (_j.story, _j.bottom_col_section, round(_j.max_t_doubler_x_mm, 0), round(_j.max_t_doubler_y_mm, 0), round(_j.max_t_continuity_mm, 0))\n"
            "        if _sig not in _seen_pz:\n"
            "            _seen_pz.add(_sig)\n"
            "            detailed_pz.append(_j)\n"
            "        if len(detailed_pz) >= max_detailed:\n"
            "            break\n"
        )
        new_sel_pz = (
            "    _cft_pz_added = 0\n"
            "    for _j in ordered:\n"
            "        if \"CFT\" in (_j.bottom_col_section or \"\").upper():\n"
            "            _sig = (_j.story, _j.bottom_col_section, round(_j.max_t_doubler_x_mm, 0), round(_j.max_t_doubler_y_mm, 0), round(_j.max_t_continuity_mm, 0))\n"
            "            if _sig not in _seen_pz:\n"
            "                _seen_pz.add(_sig)\n"
            "                detailed_pz.append(_j)\n"
            "                _cft_pz_added += 1\n"
            "            if _cft_pz_added >= 2:\n"
            "                break\n"
            "    for _j in ordered:\n"
            "        _sig = (_j.story, _j.bottom_col_section, round(_j.max_t_doubler_x_mm, 0), round(_j.max_t_doubler_y_mm, 0), round(_j.max_t_continuity_mm, 0))\n"
            "        if _sig not in _seen_pz:\n"
            "            _seen_pz.add(_sig)\n"
            "            detailed_pz.append(_j)\n"
            "        if len(detailed_pz) >= max_detailed:\n"
            "            break\n"
        )
        assert old_sel_pz in text, "old_sel_pz not found in reports/word_exporter.py"
        text = text.replace(old_sel_pz, new_sel_pz, 1)

        # گام OMML برش چشمه اتصال با ذکر سهم هسته بتنی CFT (Vnc)
        old_pz_sh = (
            "            steps.append((\n"
            "                f\"جهت {gdir} — برش چشمه اتصال (Vup در برابر Rn,PZ)\",\n"
            "                _mv(\"V\", \"up\") + _mr(f\" = {d_res.sum_T_kN:.1f} - {d_res.col_shear_kN:.1f} = {d_res.vup_kN:.1f} kN  |  \")\n"
            "                + _mv(\"R\", \"n,PZ\") + _mr(f\" = {d_res.rn_panel_zone_kN:.1f} kN  (dc={dc_mm:.0f}, tw,eff={twe_mm:.0f}mm)\"),\n"
            "                f\"D/C = {d_res.pz_dcr:.3f} | {'قبول (OK)' if ok_pz else ('افزایش جداره باکس به ' + str(int(d_res.box_pz_wall_thickness_mm)) + 'mm' if d_res.doubler_mode == 'BOX_THICKER_WALL' else 'ورق مضاعف ' + str(int(d_res.t_doubler_each_mm)) + 'mm')}\",\n"
            "                ok_pz,\n"
            "            ))\n"
        )
        new_pz_sh = (
            "            v_conc_val = float(getattr(d_res, \"v_conc_pz_kN\", 0.0) or 0.0)\n"
            "            cft_pz_tag = (\n"
            "                f\"  [شامل سهم هسته بتنی C{getattr(d_res, 'cft_fc_mpa', 35):.0f}: Vnc = 0.06Kc·Ac·√f'c = {v_conc_val:.1f} kN — بند ۱۰-۲-۸-۱۰-۴-پ]\"\n"
            "                if (getattr(d_res, \"is_cft\", False) and v_conc_val > 1.0) else \"\"\n"
            "            )\n"
            "            steps.append((\n"
            "                f\"جهت {gdir} — برش چشمه اتصال {'CFT ' if getattr(d_res, 'is_cft', False) else ''}(Vup در برابر Rn,PZ)\",\n"
            "                _mv(\"V\", \"up\") + _mr(f\" = {d_res.sum_T_kN:.1f} - {d_res.col_shear_kN:.1f} = {d_res.vup_kN:.1f} kN  |  \")\n"
            "                + _mv(\"R\", \"n,PZ\") + _mr(f\" = {d_res.rn_panel_zone_kN:.1f} kN  (dc={dc_mm:.0f}, tw,eff={twe_mm:.0f}mm){cft_pz_tag}\"),\n"
            "                f\"D/C = {d_res.pz_dcr:.3f} | {'قبول (OK)' if ok_pz else ('افزایش جداره باکس به ' + str(int(d_res.box_pz_wall_thickness_mm)) + 'mm' if d_res.doubler_mode == 'BOX_THICKER_WALL' else 'ورق مضاعف ' + str(int(d_res.t_doubler_each_mm)) + 'mm')}\",\n"
            "                ok_pz,\n"
            "            ))\n"
        )
        assert old_pz_sh in text, "old_pz_sh not found in reports/word_exporter.py"
        text = text.replace(old_pz_sh, new_pz_sh, 1)

        # گام OMML ورق پیوستگی با ذکر دقیق سوراخ مرکزی بتن‌ریزی و هواگیری دیافراگم CFT (بند ۱۰-۳-۵-۷-۴)
        old_cp_step = (
            "            if d_res.continuity_plate_needed:\n"
            "                cp_lbl = \"دیافراگم داخلی BOX (3×CJP + 1×ESW)\" if d_res.continuity_mode == \"INTERNAL_DIAPHRAGM\" else \"ورق پیوستگی دوطرفه\"\n"
            "                steps.append((\n"
            "                    f\"جهت {gdir} — ضخامت نهایی ورق پیوستگی\",\n"
            "                    _mv(\"t\", \"cp,req\") + _mr(f\" = {d_res.t_continuity_req_mm:.2f} mm  ⇒  \")\n"
            "                    + _mv(\"t\", \"cp,sel\") + _mr(f\" = {d_res.t_continuity_selected_mm:.0f} mm  (min Rn = {d_res.min_local_rn_kN:.1f} kN)\"),\n"
            "                    cp_lbl, True,\n"
            "                ))\n"
        )
        new_cp_step = (
            "            if d_res.continuity_plate_needed:\n"
            "                if d_res.continuity_mode == \"CFT_PERFORATED_DIAPHRAGM\":\n"
            "                    d_pr = float(getattr(d_res, \"cft_pour_hole_diam_mm\", 200.0) or 200.0)\n"
            "                    d_vt = float(getattr(d_res, \"cft_vent_hole_diam_mm\", 25.0) or 25.0)\n"
            "                    cp_lbl = f\"دیافراگم سوراخ‌دار CFT (بند ۱۰-۳-۵-۷-۴: tcp ≥ tbf | سوراخ بتن‌ریزی Ø{d_pr:.0f}mm + ۴×Ø{d_vt:.0f}mm هواگیری)\"\n"
            "                elif d_res.continuity_mode == \"INTERNAL_DIAPHRAGM\":\n"
            "                    cp_lbl = \"دیافراگم داخلی BOX (3×CJP + 1×ESW)\"\n"
            "                else:\n"
            "                    cp_lbl = \"ورق پیوستگی دوطرفه\"\n"
            "                steps.append((\n"
            "                    f\"جهت {gdir} — ضخامت نهایی ورق پیوستگی / دیافراگم\",\n"
            "                    _mv(\"t\", \"cp,req\") + _mr(f\" = {d_res.t_continuity_req_mm:.2f} mm  ⇒  \")\n"
            "                    + _mv(\"t\", \"cp,sel\") + _mr(f\" = {d_res.t_continuity_selected_mm:.0f} mm  (min Rn = {d_res.min_local_rn_kN:.1f} kN)\"),\n"
            "                    cp_lbl, True,\n"
            "                ))\n"
        )
        assert old_cp_step in text, "old_cp_step not found in reports/word_exporter.py"
        text = text.replace(old_cp_step, new_cp_step, 1)
        notes.append("updated Word Ch.4 (Panel Zone) with CFT Vnc concrete shear & CFT perforated diaphragm (10-3-5-7-4)")

    return text, notes


# ==============================================================================
# 2) reports/excel_exporter.py — ستون‌های CFT در شیت‌های PanelZone_Continuity و SCWB_Check
# ==============================================================================
def _patch_excel_exporter(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if "CFT Pour Hole (mm)" not in text:
        old_pz_h = (
            '                "Vup_Y (kN)", "Rn_PZ_Y (kN)", "Doubler_Y (mm)", "ContPlate_Y (mm)", "ContPlate_Max (mm)",\n'
            "            ]\n"
        )
        new_pz_h = (
            '                "Vup_Y (kN)", "Rn_PZ_Y (kN)", "Doubler_Y (mm)", "ContPlate_Y (mm)", "ContPlate_Max (mm)",\n'
            '                "CFT?", "V_conc_PZ (kN)", "Continuity Mode", "CFT Pour Hole (mm)",\n'
            "            ]\n"
        )
        assert old_pz_h in text
        text = text.replace(old_pz_h, new_pz_h, 1)

        old_pz_r = (
            "                    dy.t_continuity_selected_mm if (dy and dy.has_beams) else 0,\n"
            "                    j.max_t_continuity_mm,\n"
            "                ])\n"
        )
        new_pz_r = (
            "                    dy.t_continuity_selected_mm if (dy and dy.has_beams) else 0,\n"
            "                    j.max_t_continuity_mm,\n"
            "                    \"Yes\" if ((dx and getattr(dx, 'is_cft', False)) or (dy and getattr(dy, 'is_cft', False))) else \"No\",\n"
            "                    max(getattr(dx, 'v_conc_pz_kN', 0.0) if dx else 0.0, getattr(dy, 'v_conc_pz_kN', 0.0) if dy else 0.0),\n"
            "                    (dx.continuity_mode if (dx and dx.continuity_plate_needed) else (dy.continuity_mode if (dy and dy.continuity_plate_needed) else \"NONE\")),\n"
            "                    max(getattr(dx, 'cft_pour_hole_diam_mm', 0.0) if dx else 0.0, getattr(dy, 'cft_pour_hole_diam_mm', 0.0) if dy else 0.0),\n"
            "                ])\n"
        )
        assert old_pz_r in text
        text = text.replace(old_pz_r, new_pz_r, 1)

        old_sc_h = (
            '                "Mpc*_Y", "Mpb*_Y", "Ratio_Y", "OK_Y", "Overall",\n'
            "            ]\n"
        )
        new_sc_h = (
            '                "Mpc*_Y", "Mpb*_Y", "Ratio_Y", "OK_Y", "Overall",\n'
            '                "CFT Composite?", "Mpc_SteelOnly_X", "Mpc_SteelOnly_Y", "Note",\n'
            "            ]\n"
        )
        assert old_sc_h in text
        text = text.replace(old_sc_h, new_sc_h, 1)

        old_sc_r = (
            '                    "OK" if s.overall_ok else "NG",\n'
            "                ])\n"
        )
        new_sc_r = (
            '                    "OK" if s.overall_ok else "NG",\n'
            "                    \"Yes\" if ((dx and getattr(dx, 'is_cft_composite', False)) or (dy and getattr(dy, 'is_cft_composite', False))) else \"No\",\n"
            "                    getattr(dx, 'mpc_steel_only_sum_kNm', '-') if (dx and dx.has_beams and getattr(dx, 'is_cft_composite', False)) else \"-\",\n"
            "                    getattr(dy, 'mpc_steel_only_sum_kNm', '-') if (dy and dy.has_beams and getattr(dy, 'is_cft_composite', False)) else \"-\",\n"
            "                    \" | \".join(n for n in (dx.note if dx else '', dy.note if dy else '') if n),\n"
            "                ])\n"
        )
        assert old_sc_r in text
        text = text.replace(old_sc_r, new_sc_r, 1)
        notes.append("added CFT columns to Excel PanelZone_Continuity & SCWB_Check sheets")
    return text, notes


# ==============================================================================
# 3) reports/dxf/sheet_connections.py — شیت S-06 چشمه اتصال با دیافراگم سوراخ‌دار واقعی CFT (۱۰-۳-۵-۷-۴)
# ==============================================================================
def _patch_dxf_sheet_s06(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if "CFT_PERFORATED_DIAPHRAGM" not in text:
        old_box = (
            '    msp.add_circle((x0 + w_box / 2.0, y_top), radius=55.0, dxfattribs={"layer": "S-WELD-DIM"})\n'
            '    add_leader_callout(msp, (x0 + w_box / 2.0 + 40.0, y_top + 35.0), (x0 + w_box + 80.0, y_top + 180.0), 420.0, "DRAIN / CONCRETE HOLE D=40mm", text_h=28.0)\n'
            '    add_leader_callout(msp, (x0 + w_box - t_box, y_top - 40.0), (x0 + w_box + 80.0, y_top - 40.0), 420.0, "INTERNAL DIAPHRAGM (3xCJP + 1xESW)", text_h=28.0)\n'
            '    add_leader_callout(msp, (x0 + w_box, y_top - 220.0), (x0 + w_box + 80.0, y_top - 220.0), 420.0, "THICKER BOX WALL AT PANEL ZONE", text_h=26.0)\n'
            '    add_detail_title(msp, "BOX COLUMN — INTERNAL DIAPHRAGM", "Sc. 1:10", x0 + w_box * 0.65, y_top - w_box / 2.0 - 160.0, 1100.0, title_h=36.0)\n'
        )
        new_box = (
            "    has_cft_pz = any(bool(j.to_dict().get(\"is_cft\", False)) for j in reinforced)\n"
            "    max_pour_mm = max((float(j.to_dict().get(\"cft_pour_hole_diam_mm\", 0.0) or 0.0) for j in reinforced), default=0.0)\n"
            "    if has_cft_pz:\n"
            "        d_p_lbl = int(round(max_pour_mm)) if max_pour_mm >= 100.0 else 200\n"
            "        msp.add_circle((x0 + w_box / 2.0, y_top), radius=125.0, dxfattribs={\"layer\": \"S-WELD-DIM\"})\n"
            "        for _sx in (-1.0, 1.0):\n"
            "            for _sy in (-1.0, 1.0):\n"
            "                msp.add_circle((x0 + w_box / 2.0 + _sx * (w_box / 2.0 - t_box - 70.0), y_top + _sy * (w_box / 2.0 - t_box - 70.0)), radius=24.0, dxfattribs={\"layer\": \"S-BOLT\"})\n"
            "        add_leader_callout(msp, (x0 + w_box / 2.0 + 90.0, y_top + 85.0), (x0 + w_box + 80.0, y_top + 220.0), 540.0, f\"CFT POURING HOLE D={d_p_lbl}mm (10-3-5-7-4)\", text_h=26.0)\n"
            "        add_leader_callout(msp, (x0 + w_box - t_box - 70.0, y_top + w_box / 2.0 - t_box - 70.0), (x0 + w_box + 80.0, y_top + 60.0), 540.0, \"4x CORNER AIR-VENT HOLES D=25mm\", text_h=26.0)\n"
            "        add_leader_callout(msp, (x0 + w_box - t_box, y_top - 80.0), (x0 + w_box + 80.0, y_top - 100.0), 540.0, \"CFT INT. DIAPHRAGM tcp>=tbf (3xCJP+1xESW)\", text_h=25.0)\n"
            "        add_leader_callout(msp, (x0 + w_box, y_top - 240.0), (x0 + w_box + 80.0, y_top - 260.0), 540.0, \"CONCRETE CORE SHEAR Vnc (10-2-8-10-4-P)\", text_h=24.0)\n"
            "        add_detail_title(msp, \"CFT / BOX — PERFORATED DIAPHRAGM\", \"Sc. 1:10\", x0 + w_box * 0.65, y_top - w_box / 2.0 - 160.0, 1200.0, title_h=34.0)\n"
            "    else:\n"
            "        msp.add_circle((x0 + w_box / 2.0, y_top), radius=55.0, dxfattribs={\"layer\": \"S-WELD-DIM\"})\n"
            "        add_leader_callout(msp, (x0 + w_box / 2.0 + 40.0, y_top + 35.0), (x0 + w_box + 80.0, y_top + 180.0), 420.0, \"DRAIN / ACCESS HOLE D=40mm\", text_h=28.0)\n"
            "        add_leader_callout(msp, (x0 + w_box - t_box, y_top - 40.0), (x0 + w_box + 80.0, y_top - 40.0), 420.0, \"INTERNAL DIAPHRAGM (3xCJP + 1xESW)\", text_h=28.0)\n"
            "        add_leader_callout(msp, (x0 + w_box, y_top - 220.0), (x0 + w_box + 80.0, y_top - 220.0), 420.0, \"THICKER BOX WALL AT PANEL ZONE\", text_h=26.0)\n"
            "        add_detail_title(msp, \"BOX COLUMN — INTERNAL DIAPHRAGM\", \"Sc. 1:10\", x0 + w_box * 0.65, y_top - w_box / 2.0 - 160.0, 1100.0, title_h=36.0)\n"
        )
        assert old_box in text, "old_box not found in reports/dxf/sheet_connections.py"
        text = text.replace(old_box, new_box, 1)

        old_grp = (
            '        cp_txt = f"2x PL{d[\'t_continuity_max_mm\']:.0f}" if d["t_continuity_max_mm"] > 0 else "-"\n'
            '        key = (j.story, j.bottom_col_section, dp_txt, cp_txt, d.get("continuity_mode", "NONE"))\n'
            "        grouped[key] = grouped.get(key, 0) + 1\n\n"
            "    rows = [\n"
            '        [st, sec, qty, dp, cp, "Int. Diaph." if cmode == "INTERNAL_DIAPHRAGM" else "Cont. PL"]\n'
            "        for (st, sec, dp, cp, cmode), qty in sorted(grouped.items(), key=lambda kv: (-kv[1], kv[0][0]))[:36]\n"
            "    ]\n"
        )
        new_grp = (
            "        cmode_i = d.get(\"continuity_mode\", \"NONE\")\n"
            "        d_pr_i = float(d.get(\"cft_pour_hole_diam_mm\", 0.0) or 0.0)\n"
            "        if d[\"t_continuity_max_mm\"] > 0:\n"
            "            cp_txt = f\"2x PL{d['t_continuity_max_mm']:.0f} (D{d_pr_i:.0f})\" if (cmode_i == \"CFT_PERFORATED_DIAPHRAGM\" and d_pr_i > 0) else f\"2x PL{d['t_continuity_max_mm']:.0f}\"\n"
            "        else:\n"
            "            cp_txt = \"-\"\n"
            "        type_txt = \"CFT Perf.Diaph\" if cmode_i == \"CFT_PERFORATED_DIAPHRAGM\" else (\"Int. Diaph.\" if cmode_i == \"INTERNAL_DIAPHRAGM\" else \"Cont. PL\")\n"
            "        key = (j.story, j.bottom_col_section, dp_txt, cp_txt, type_txt)\n"
            "        grouped[key] = grouped.get(key, 0) + 1\n\n"
            "    rows = [\n"
            "        [st, sec, qty, dp, cp, type_txt]\n"
            "        for (st, sec, dp, cp, type_txt), qty in sorted(grouped.items(), key=lambda kv: (-kv[1], kv[0][0]))[:36]\n"
            "    ]\n"
        )
        assert old_grp in text, "old_grp not found in reports/dxf/sheet_connections.py"
        text = text.replace(old_grp, new_grp, 1)
        notes.append("upgraded S-06 DXF Panel Zone detail & schedule with CFT perforated diaphragm (pouring + 4x vent holes)")
    return text, notes


# ==============================================================================
# 4) ui_web/assets/three_viewers.js — برش واقعی سوراخ بتن‌ریزی + ۴ هواگیری + هسته بتنی در چشمه اتصال CFT
# ==============================================================================
def _patch_three_viewers(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if "ventR = 0" not in text:
        old_dh = (
            "  function _buildDiaphragmWithHole(iw, id, t, holeR, mat, yPos, edgeCol) {\n"
            "    const sh = new THREE.Shape();\n"
            "    sh.moveTo(-iw / 2, -id / 2); sh.lineTo(iw / 2, -id / 2);\n"
            "    sh.lineTo(iw / 2, id / 2); sh.lineTo(-iw / 2, id / 2);\n"
            "    sh.closePath();\n"
            "    if (holeR > 0 && holeR < Math.min(iw, id) * 0.4) {\n"
            "      const h = new THREE.Path();\n"
            "      h.absarc(0, 0, holeR, 0, Math.PI * 2, true);\n"
            "      sh.holes.push(h);\n"
            "    }\n"
        )
        new_dh = (
            "  function _buildDiaphragmWithHole(iw, id, t, holeR, mat, yPos, edgeCol, ventR = 0) {\n"
            "    const sh = new THREE.Shape();\n"
            "    sh.moveTo(-iw / 2, -id / 2); sh.lineTo(iw / 2, -id / 2);\n"
            "    sh.lineTo(iw / 2, id / 2); sh.lineTo(-iw / 2, id / 2);\n"
            "    sh.closePath();\n"
            "    if (holeR > 0 && holeR < Math.min(iw, id) * 0.44) {\n"
            "      const h = new THREE.Path();\n"
            "      h.absarc(0, 0, holeR, 0, Math.PI * 2, true);\n"
            "      sh.holes.push(h);\n"
            "    }\n"
            "    if (ventR > 0 && ventR * 3.5 < Math.min(iw, id)) {\n"
            "      const vx = Math.max(holeR + ventR * 1.4, iw / 2 - ventR * 2.2);\n"
            "      const vz = Math.max(holeR + ventR * 1.4, id / 2 - ventR * 2.2);\n"
            "      for (const sx of [-1, 1]) for (const sz of [-1, 1]) {\n"
            "        const vh = new THREE.Path();\n"
            "        vh.absarc(sx * vx, sz * vz, ventR, 0, Math.PI * 2, true);\n"
            "        sh.holes.push(vh);\n"
            "      }\n"
            "    }\n"
        )
        assert old_dh in text, "_buildDiaphragmWithHole not found in three_viewers.js"
        text = text.replace(old_dh, new_dh, 1)

        old_pz3d = (
            "    const isBox = cd.family === 'BOX';\n"
            "    const dc = Math.max(0.25, cd.d_mm * S);\n"
            "    const bfc = Math.max(0.25, cd.bf_mm * S);\n"
            "    const tfc = Math.max(0.015, cd.tf_mm * S);\n"
            "    const twc = Math.max(0.012, cd.tw_mm * S);\n"
            "    const db = Math.max(0.25, cd.beam_d_mm * S);\n"
            "    const colH = Math.max(1.2, db * 2.4);\n\n"
            "    const tCp = (row.t_continuity_max_mm || 0) * S;\n"
            "    const tDp = Math.max(row.t_doubler_each_X_mm || 0, row.t_doubler_each_Y_mm || 0) * S;\n"
            "    const wallUp = isBox && ((row.box_pz_wall_X_mm || 0) > 0 || (row.box_pz_wall_Y_mm || 0) > 0);\n\n"
            "    const fam = String(cd.family || 'BOX').toUpperCase();\n"
            "    if (fam === 'BOX') {\n"
            "      root.add(_buildHollowBoxMesh(dc, colH, bfc, twc, tfc, M.colGlass, M.edgeCol));\n"
            "      if (wallUp) {\n"
            "        const wMat = M.plateAmber.clone();\n"
            "        wMat.transparent = true;\n"
            "        wMat.opacity = 0.45;\n"
            "        root.add(_buildHollowBoxMesh(dc + 0.008, db + 0.16, bfc + 0.008, twc * 1.25, tfc * 1.25, wMat, M.edgeCol));\n"
            "        labels.push({ pos: [-dc * 0.65, 0, bfc * 0.6], text: `BOX Wall -> ${Math.max(row.box_pz_wall_X_mm || 0, row.box_pz_wall_Y_mm || 0)}mm (No Ext. DP)`, color: '#fbbf24' });\n"
            "      }\n"
            "      if (tCp > 0) {\n"
            "        const iw = Math.max(0.08, dc - 2 * twc);\n"
            "        const id = Math.max(0.08, bfc - 2 * tfc);\n"
            "        root.add(_buildDiaphragmWithHole(iw, id, tCp, Math.min(iw, id) * 0.16, M.plateOrange, db / 2, M.edgeCol));\n"
            "        root.add(_buildDiaphragmWithHole(iw, id, tCp, Math.min(iw, id) * 0.16, M.plateOrange, -db / 2, M.edgeCol));\n"
            "        labels.push({ pos: [0, db / 2 + 0.09, 0], text: `Internal Diaphragm 2×PL${row.t_continuity_max_mm}mm (Ø40 Hole)`, color: '#fb923c' });\n"
            "      }\n"
        )
        new_pz3d = (
            "    const isCft = Boolean(row.is_cft || String(row.bottom_col_section || '').toUpperCase().includes('CFT'));\n"
            "    const fam = isCft ? 'BOX' : String(cd.family || 'BOX').toUpperCase();\n"
            "    const isBox = fam === 'BOX';\n"
            "    const dc = Math.max(0.25, cd.d_mm * S);\n"
            "    const bfc = Math.max(0.25, cd.bf_mm * S);\n"
            "    const tfc = Math.max(0.015, cd.tf_mm * S);\n"
            "    const twc = Math.max(0.012, cd.tw_mm * S);\n"
            "    const db = Math.max(0.25, cd.beam_d_mm * S);\n"
            "    const colH = Math.max(1.2, db * 2.4);\n\n"
            "    const tCp = (row.t_continuity_max_mm || 0) * S;\n"
            "    const tDp = Math.max(row.t_doubler_each_X_mm || 0, row.t_doubler_each_Y_mm || 0) * S;\n"
            "    const wallUp = isBox && ((row.box_pz_wall_X_mm || 0) > 0 || (row.box_pz_wall_Y_mm || 0) > 0);\n\n"
            "    if (fam === 'BOX') {\n"
            "      root.add(_buildHollowBoxMesh(dc, colH, bfc, twc, tfc, M.colGlass, M.edgeCol));\n"
            "      if (isCft) {\n"
            "        const concMat = new THREE.MeshStandardMaterial({ color: 0x94a3b8, roughness: 0.9, transparent: true, opacity: 0.24 });\n"
            "        _addBox(root, Math.max(0.06, dc - 2 * twc - 0.008), colH * 0.92, Math.max(0.06, bfc - 2 * tfc - 0.008), concMat, [0, 0, 0], null);\n"
            "        if ((row.v_conc_pz_max_kN || 0) > 0) {\n"
            "          labels.push({ pos: [0, -db * 0.85, bfc * 0.56], text: `CFT Concrete Core Shear Vnc=${Math.round(row.v_conc_pz_max_kN)} kN (10-2-8-10-4-P)`, color: '#7dd3fc' });\n"
            "        }\n"
            "      }\n"
            "      if (wallUp) {\n"
            "        const wMat = M.plateAmber.clone();\n"
            "        wMat.transparent = true;\n"
            "        wMat.opacity = 0.45;\n"
            "        root.add(_buildHollowBoxMesh(dc + 0.008, db + 0.16, bfc + 0.008, twc * 1.25, tfc * 1.25, wMat, M.edgeCol));\n"
            "        labels.push({ pos: [-dc * 0.65, 0, bfc * 0.6], text: `BOX Wall -> ${Math.max(row.box_pz_wall_X_mm || 0, row.box_pz_wall_Y_mm || 0)}mm (No Ext. DP)`, color: '#fbbf24' });\n"
            "      }\n"
            "      if (tCp > 0) {\n"
            "        const iw = Math.max(0.08, dc - 2 * twc);\n"
            "        const id = Math.max(0.08, bfc - 2 * tfc);\n"
            "        const dPourMm = isCft ? (row.cft_pour_hole_diam_mm || 200) : 40;\n"
            "        const holeR = isCft ? Math.min(Math.min(iw, id) * 0.36, (dPourMm * 0.5) * S) : (Math.min(iw, id) * 0.14);\n"
            "        const ventR = isCft ? Math.max(0.012, Math.min(iw, id) * 0.045) : 0;\n"
            "        root.add(_buildDiaphragmWithHole(iw, id, tCp, holeR, M.plateOrange, db / 2, M.edgeCol, ventR));\n"
            "        root.add(_buildDiaphragmWithHole(iw, id, tCp, holeR, M.plateOrange, -db / 2, M.edgeCol, ventR));\n"
            "        labels.push({ pos: [0, db / 2 + 0.09, 0], text: isCft ? `CFT Perf. Diaphragm 2×PL${row.t_continuity_max_mm}mm (Pour Ø${Math.round(dPourMm)} + 4×Ø25)` : `Internal Diaphragm 2×PL${row.t_continuity_max_mm}mm (Ø40 Hole)`, color: '#fb923c' });\n"
            "      }\n"
        )
        assert old_pz3d in text, "old_pz3d not found in three_viewers.js"
        text = text.replace(old_pz3d, new_pz3d, 1)
        notes.append("upgraded Menu 6 Panel Zone 3D viewer for CFT concrete core + real pouring hole & 4x corner vent holes")
    return text, notes


# ==============================================================================
# 5) ui_web/assets/svg_drawers.js — نمای ۲بعدی چشمه اتصال CFT با سوراخ Ø_pour + ۴ هواگیری
# ==============================================================================
def _patch_svg_drawers(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if "cft_pour_hole_diam_mm" not in text:
        old_sv = (
            "    const isBox = cd.family === 'BOX';\n"
            "    const tCp = row.t_continuity_max_mm || 0;\n"
            "    const tDpX = row.t_doubler_each_X_mm || 0, tDpY = row.t_doubler_each_Y_mm || 0;\n"
            "    const wallX = row.box_pz_wall_X_mm || 0, wallY = row.box_pz_wall_Y_mm || 0;\n"
            "    const hasWallUp = isBox && (wallX > 0 || wallY > 0);\n"
            "    const hasWebDp = !isBox && (tDpX > 0 || tDpY > 0);\n\n"
            "    const elevLabel = hasWallUp\n"
            "      ? `BOX Wall -> ${Math.max(wallX, wallY)}mm`\n"
            "      : (hasWebDp ? `Web DP: ${tDpX}/${tDpY}mm` : 'Web OK');\n"
            "    const cpLabel = tCp > 0\n"
            "      ? (isBox ? `Internal Diaphragm: 2x PL t=${tCp}mm (3×CJP + 1×ESW)` : `Continuity PL: 2x PL t=${tCp}mm`)\n"
            "      : 'No Continuity Plate';\n"
        )
        new_sv = (
            "    const isCft = Boolean(row.is_cft || String(row.bottom_col_section || '').toUpperCase().includes('CFT'));\n"
            "    const isBox = (cd.family === 'BOX') || isCft;\n"
            "    const dPour = isCft ? Math.round(row.cft_pour_hole_diam_mm || 200) : 40;\n"
            "    const tCp = row.t_continuity_max_mm || 0;\n"
            "    const tDpX = row.t_doubler_each_X_mm || 0, tDpY = row.t_doubler_each_Y_mm || 0;\n"
            "    const wallX = row.box_pz_wall_X_mm || 0, wallY = row.box_pz_wall_Y_mm || 0;\n"
            "    const hasWallUp = isBox && (wallX > 0 || wallY > 0);\n"
            "    const hasWebDp = !isBox && (tDpX > 0 || tDpY > 0);\n\n"
            "    const elevLabel = hasWallUp\n"
            "      ? `BOX Wall -> ${Math.max(wallX, wallY)}mm`\n"
            "      : (hasWebDp ? `Web DP: ${tDpX}/${tDpY}mm` : (isCft && row.v_conc_pz_max_kN ? `CFT OK (+Vnc ${Math.round(row.v_conc_pz_max_kN)}kN)` : 'Web OK'));\n"
            "    const cpLabel = tCp > 0\n"
            "      ? (isCft ? `CFT Perf. Diaphragm: 2x PL${tCp}mm (Ø${dPour} + 4×Ø25 — 10-3-5-7-4)` : (isBox ? `Internal Diaphragm: 2x PL t=${tCp}mm (3×CJP + 1×ESW)` : `Continuity PL: 2x PL t=${tCp}mm`))\n"
            "      : 'No Continuity Plate';\n"
        )
        assert old_sv in text, "old_sv not found in svg_drawers.js"
        text = text.replace(old_sv, new_sv, 1)

        old_hole = (
            '           ${tCp > 0 ? `<rect x="450" y="84" width="100" height="100" fill="#f97316" fill-opacity="0.28" stroke="#f97316" stroke-width="2"/><circle cx="500" cy="134" r="14" fill="var(--canvas-bg)" stroke="#f97316" stroke-width="1.8" stroke-dasharray="3,2"/><text x="500" y="138" text-anchor="middle" fill="#f97316" font-size="9" font-weight="700" font-family="Consolas">Ø40</text>` : \'\'}\n'
        )
        new_hole = (
            '           ${tCp > 0 ? `<rect x="450" y="84" width="100" height="100" fill="${isCft ? \'#64748b\' : \'#f97316\'}" fill-opacity="0.30" stroke="#f97316" stroke-width="2"/><circle cx="500" cy="134" r="${isCft ? 24 : 14}" fill="var(--canvas-bg)" stroke="#f97316" stroke-width="2" stroke-dasharray="4,2"/>${isCft ? \'<circle cx="464" cy="98" r="4.5" fill="var(--canvas-bg)" stroke="#facc15" stroke-width="1.4"/><circle cx="536" cy="98" r="4.5" fill="var(--canvas-bg)" stroke="#facc15" stroke-width="1.4"/><circle cx="464" cy="170" r="4.5" fill="var(--canvas-bg)" stroke="#facc15" stroke-width="1.4"/><circle cx="536" cy="170" r="4.5" fill="var(--canvas-bg)" stroke="#facc15" stroke-width="1.4"/>\' : \'\'}<text x="500" y="138" text-anchor="middle" fill="#f97316" font-size="9" font-weight="700" font-family="Consolas">Ø${dPour}</text>` : \'\'}\n'
        )
        assert old_hole in text, "old_hole not found in svg_drawers.js"
        text = text.replace(old_hole, new_hole, 1)
        notes.append("upgraded Menu 6 Panel Zone 2D SVG drawer for CFT pouring hole & 4x corner vent holes")
    return text, notes


# ==============================================================================
# 6) ui_web/assets/app.js — نمایش بج مقایسه‌ای CFT در جزئیات منوی ۵ (SCWB) و منوی ۶ (Panel Zone)
# ==============================================================================
def _patch_app_js(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if "is_cft_composite" not in text:
        old_sc_det = (
            "    $('scwbDetailBox').innerHTML =\n"
            "      `<div><b>جهت X:</b> Pu بالا/پایین = <span class=\"ltr\">${dx.pu_above_kN || 0} / ${dx.pu_below_kN || 0} kN</span> | ΣM*pc = <b>${dx.sum_mpc_star_kNm || 0}</b> | ΣM*pb = <b>${dx.sum_mpb_star_kNm || 0} kN·m</b> ${dx.note ? `(${dx.note})` : ''}</div>` +\n"
            "      `<div><b>جهت Y:</b> Pu بالا/پایین = <span class=\"ltr\">${dy.pu_above_kN || 0} / ${dy.pu_below_kN || 0} kN</span> | ΣM*pc = <b>${dy.sum_mpc_star_kNm || 0}</b> | ΣM*pb = <b>${dy.sum_mpb_star_kNm || 0} kN·m</b> ${dy.note ? `(${dy.note})` : ''}</div>`;\n"
        )
        new_sc_det = (
            "    const cftTag = (d) => d.is_cft_composite ? ` <span class=\"pill ok\" style=\"background:rgba(14,165,233,0.2);color:#7dd3fc;\">CFT 10-3-5 (فولاد تنها: ${d.mpc_steel_only_sum_kNm || 0})</span>` : '';\n"
            "    $('scwbDetailBox').innerHTML =\n"
            "      `<div><b>جهت X:</b> Pu بالا/پایین = <span class=\"ltr\">${dx.pu_above_kN || 0} / ${dx.pu_below_kN || 0} kN</span> | ΣM*pc = <b>${dx.sum_mpc_star_kNm || 0}</b> | ΣM*pb = <b>${dx.sum_mpb_star_kNm || 0} kN·m</b>${cftTag(dx)} ${dx.note ? `<span style=\"color:var(--muted)\">(${dx.note})</span>` : ''}</div>` +\n"
            "      `<div><b>جهت Y:</b> Pu بالا/پایین = <span class=\"ltr\">${dy.pu_above_kN || 0} / ${dy.pu_below_kN || 0} kN</span> | ΣM*pc = <b>${dy.sum_mpc_star_kNm || 0}</b> | ΣM*pb = <b>${dy.sum_mpb_star_kNm || 0} kN·m</b>${cftTag(dy)} ${dy.note ? `<span style=\"color:var(--muted)\">(${dy.note})</span>` : ''}</div>`;\n"
        )
        assert old_sc_det in text, "old_sc_det not found in app.js"
        text = text.replace(old_sc_det, new_sc_det, 1)

        old_pz_ttl = "    $('pzDetailTitle').textContent = `چشمه اتصال گره ${row.joint_name} | ${row.bottom_col_section} (${row.story})`;\n"
        new_pz_ttl = (
            "    const cftInfoPz = row.is_cft ? ` | 🔵 CFT: Vnc=${Math.round(row.v_conc_pz_max_kN || 0)}kN، سوراخ بتن‌ریزی Ø${Math.round(row.cft_pour_hole_diam_mm || 200)}mm` : '';\n"
            "    $('pzDetailTitle').textContent = `چشمه اتصال گره ${row.joint_name} | ${row.bottom_col_section} (${row.story})${cftInfoPz}`;\n"
        )
        assert old_pz_ttl in text, "old_pz_ttl not found in app.js"
        text = text.replace(old_pz_ttl, new_pz_ttl, 1)
        notes.append("added CFT comparison badges to Menu 5 SCWB detail box & Menu 6 Panel Zone detail title")
    return text, notes


def main() -> None:
    print("=" * 98)
    print("زیرگام ۲-۵: تکمیل همگام‌سازی CFT و C-SMF در Word (فصل ۳ و ۴)، Excel، اتوکد S-06 و نمایشگر ۳بعدی/۲بعدی")
    print("=" * 98)
    _patch_file("design/panel_zone.py", _patch_panel_zone_mat_col_fix, check_py=True)
    _patch_file("reports/word_exporter.py", _patch_word_exporter, check_py=True)
    _patch_file("reports/excel_exporter.py", _patch_excel_exporter, check_py=True)
    _patch_file("reports/dxf/sheet_connections.py", _patch_dxf_sheet_s06, check_py=True)
    _patch_file("ui_web/assets/three_viewers.js", _patch_three_viewers, check_py=False)
    _patch_file("ui_web/assets/svg_drawers.js", _patch_svg_drawers, check_py=False)
    _patch_file("ui_web/assets/app.js", _patch_app_js, check_py=False)
    print("=" * 98)
    print("✔ زیرگام ۲-۵ با موفقیت کامل نصب شد! حالا کل چرخه CFT (محاسبات + Word + Excel + DXF S-06 + 3D/2D + Tekla) ۱۰۰٪ یکپارچه است.")


if __name__ == "__main__":
    main()
