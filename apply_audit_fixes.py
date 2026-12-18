# -*- coding: utf-8 -*-
"""
apply_audit_fixes.py
اصلاح یکجا و ایمن (همراه با بکاپ .aud.bak و تست سینتکس) موارد کشف‌شده در ممیزی دفترچه محاسبات:
  ۱. design/panel_zone.py    : محاسبه صحیح برش ستون V_col = ΣMf / H_avg در گره‌های میانی (و 0 در بام) + ذخیره crit_lb_mm واقعی
  ۲. design/scwb.py          : اعمال خودکار معافیت گره بام (بند ۱۰-۳-۳-۳-۳ در صورت Pu < 0.3·Ag·Fy)
  ۳. design/bfp.py           : ارتقای هوشمند ورق بال BFP به ST52 هنگام عبور ضخامت از 30mm یا 1.8·tf + ثبت plate_steel
  ۴. reports/word_exporter.py:
       - رفع تناقض فرمول Cpr در حالت IMF و WUF-W
       - رفع تناقض عدد lb در فرمول Rn2 (استفاده از crit_lb_mm واقعی)
       - اصلاح علامت '+' جاافتاده در (dz + wz)/90 و (5kc + lb)
       - حذف تکرار گره‌های کپی هم در حل تشریحی بخش‌های ۳-۲ (SCWB) و ۴-۲ (چشمه اتصال)
       - اطمینان از اصلاح mc.e به‌جای mc.e_modulus
"""

from __future__ import annotations

import py_compile
from pathlib import Path


def patch_file(rel_path: str, transform_fn) -> None:
    p = Path(rel_path)
    if not p.exists():
        print(f"[SKIP] فایل یافت نشد: {rel_path}")
        return
    orig = p.read_text(encoding="utf-8")
    upd, notes = transform_fn(orig)
    if upd == orig:
        print(f"[OK  ] {rel_path}: قبلاً اعمال شده است.")
        return

    bak = p.with_suffix(p.suffix + ".aud.bak")
    if not bak.exists():
        bak.write_text(orig, encoding="utf-8")
    p.write_text(upd, encoding="utf-8")

    try:
        py_compile.compile(str(p), doraise=True)
    except Exception as exc:
        p.write_text(orig, encoding="utf-8")
        raise RuntimeError(f"خطای سینتکس در {rel_path} (بازگردانی شد): {exc}") from exc
    print(f"[DONE] {rel_path}: {', '.join(notes)}")


# ==============================================================================
# ۱. design/panel_zone.py
# ==============================================================================
def _patch_panel_zone(text: str):
    notes = []

    if "crit_lb_mm:" not in text:
        old_f = '    critical_beam: str = ""\n    col_shear_kN: float = 0.0'
        new_f = '    critical_beam: str = ""\n    crit_lb_mm: float = 0.0\n    col_shear_kN: float = 0.0'
        if old_f in text:
            text = text.replace(old_f, new_f, 1)
            notes.append("added crit_lb_mm field")

    old_vcol = (
        "        d_eff = max(0.05, bm.section.d - bm.section.tf)\n"
        "        t_force = mf / d_eff\n"
        "        beam_forces_t.append((bname, t_force, d_eff, lb))\n\n"
        "    if not beam_forces_t:\n"
        "        res.has_beams = False\n"
        "        return res\n\n"
        "    total_t = sum(x[1] for x in beam_forces_t)\n"
        "    crit_name, max_t, crit_deff, crit_lb = max(beam_forces_t, key=lambda x: x[1])\n"
        "    avg_deff = sum(x[2] for x in beam_forces_t) / len(beam_forces_t)\n\n"
        "    # ۲) برش ستون (مخالف جهت کوپل تیرها) و برش طراحی چشمه اتصال Vup\n"
        "    if col_top is not None:\n"
        '        v_col = get_column_gravity_component(col_top, lm, ax["shear_comp"], "start")\n'
        "    else:\n"
        '        v_col = get_column_gravity_component(col_bot, lm, ax["shear_comp"], "end")\n\n'
        "    vup = max(0.0, total_t - abs(v_col))"
    )
    new_vcol = (
        "        d_eff = max(0.05, bm.section.d - bm.section.tf)\n"
        "        t_force = mf / d_eff\n"
        "        beam_forces_t.append((bname, t_force, d_eff, lb, mf))\n\n"
        "    if not beam_forces_t:\n"
        "        res.has_beams = False\n"
        "        return res\n\n"
        "    total_t = sum(x[1] for x in beam_forces_t)\n"
        "    sum_mf = sum(x[4] for x in beam_forces_t)\n"
        "    crit_name, max_t, crit_deff, crit_lb, _ = max(beam_forces_t, key=lambda x: x[1])\n"
        "    avg_deff = sum(x[2] for x in beam_forces_t) / len(beam_forces_t)\n\n"
        "    # ۲) برش ظرفیتی ستون (مخالف جهت کوپل تیرها مطابق بند 10-3-3-3-9: V_col = ΣMf / H_avg در گره میانی؛ 0 در بام)\n"
        "    if col_top is not None:\n"
        "        h_avg_col = max(1.0, 0.5 * (col_top.length_real + col_bot.length_real))\n"
        "        v_col = sum_mf / h_avg_col\n"
        "    else:\n"
        "        v_col = 0.0\n\n"
        "    vup = max(0.0, total_t - abs(v_col))"
    )
    if old_vcol in text:
        text = text.replace(old_vcol, new_vcol, 1)
        notes.append("fixed V_col = sum_Mf / H_avg (seismic capacity shear)")

    old_set = "    res.critical_beam = crit_name\n    res.col_shear_kN = round(v_col, 2)"
    new_set = "    res.critical_beam = crit_name\n    res.crit_lb_mm = round(crit_lb * 1000.0, 1)\n    res.col_shear_kN = round(v_col, 2)"
    if "res.crit_lb_mm =" not in text and old_set in text:
        text = text.replace(old_set, new_set, 1)
        notes.append("stored res.crit_lb_mm")

    return text, notes


# ==============================================================================
# ۲. design/scwb.py
# ==============================================================================
def _patch_scwb(text: str):
    notes = []
    old_roof = (
        "    else:\n"
        "        # گره بام: فقط ستون پایینی وجود دارد (مطابق مبحث ۱۰ گره بام در شرایطی از این کنترل معاف است)\n"
        "        sum_mpc_star = mpc_bot\n"
        '        res.note = "گره بام (بررسی معافیت بند 10-3-3-3-3)"\n\n'
        "    ratio = (sum_mpc_star / sum_mpb_star) if sum_mpb_star > 1e-6 else 99.0\n\n"
        "    res.pu_above_kN = round(pu_top, 2)\n"
        "    res.pu_below_kN = round(pu_bot, 2)\n"
        "    res.mr_ortho_above_kNm = round(mr_top, 2)\n"
        "    res.mr_ortho_below_kNm = round(mr_bot, 2)\n"
        "    res.mpc_above_kNm = round(mpc_top, 2)\n"
        "    res.mpc_below_kNm = round(mpc_bot, 2)\n"
        "    res.sum_mpc_star_kNm = round(sum_mpc_star, 2)\n"
        "    res.sum_mpb_star_kNm = round(sum_mpb_star, 2)\n"
        "    res.ratio = round(ratio, 3)\n"
        "    res.is_ok = ratio >= params.scwb_min_ratio - 1e-6"
    )
    new_roof = (
        "    else:\n"
        "        # گره بام: مطابق بند 10-3-3-3-3 اگر Pu < 0.3*Ag*Fy باشد از کنترل ستون قوی معاف است\n"
        "        sum_mpc_star = mpc_bot\n"
        "        roof_exempt = pu_bot < 0.30 * py_bot - 1e-6\n"
        "        if roof_exempt:\n"
        '            res.note = "معاف — گره بام با Pu < 0.3·Ag·Fy (بند 10-3-3-3-3)"\n'
        "        else:\n"
        '            res.note = "گره بام با Pu ≥ 0.3·Ag·Fy (مشمول کنترل SCWB)"\n\n'
        "    ratio = (sum_mpc_star / sum_mpb_star) if sum_mpb_star > 1e-6 else 99.0\n"
        "    is_exempt_roof = (col_top is None) and (pu_bot < 0.30 * py_bot - 1e-6)\n\n"
        "    res.pu_above_kN = round(pu_top, 2)\n"
        "    res.pu_below_kN = round(pu_bot, 2)\n"
        "    res.mr_ortho_above_kNm = round(mr_top, 2)\n"
        "    res.mr_ortho_below_kNm = round(mr_bot, 2)\n"
        "    res.mpc_above_kNm = round(mpc_top, 2)\n"
        "    res.mpc_below_kNm = round(mpc_bot, 2)\n"
        "    res.sum_mpc_star_kNm = round(sum_mpc_star, 2)\n"
        "    res.sum_mpb_star_kNm = round(sum_mpb_star, 2)\n"
        "    res.ratio = round(ratio, 3)\n"
        "    res.is_ok = True if is_exempt_roof else (ratio >= params.scwb_min_ratio - 1e-6)"
    )
    if old_roof in text:
        text = text.replace(old_roof, new_roof, 1)
        notes.append("applied Clause 10-3-3-3-3 roof exemption (Pu < 0.3 Ag Fy)")
    return text, notes


# ==============================================================================
# ۳. design/bfp.py
# ==============================================================================
def _patch_bfp(text: str):
    notes = []
    old_up = (
        "            if (\n"
        "                max(tp_yield, tp_rupt) * 1000.0 > params.max_plate_thickness_mm\n"
        '                and getattr(params, "auto_upgrade_plate_to_st52", True)\n'
        "                and fy_p < 350_000.0\n"
        "            ):\n"
        "                fy_p, fu_p = get_plate_fy_fu(params, upgraded_st52=True)\n"
        "                tp_yield = tu / (fy_p * bfa)\n"
        "                tp_rupt = tu / (0.9 * fu_p * bfn)\n"
        "                if not st52_upgraded:\n"
        "                    st52_upgraded = True\n"
        "                    warnings.append(\n"
        '                        f"برای رعایت سقف ضخامت ورق ({params.max_plate_thickness_mm:.0f}mm)، ورق‌های بال BFP به ST52 ارتقا یافتند."\n'
        "                    )"
    )
    new_up = (
        "            st52_trigger_mm = min(params.max_plate_thickness_mm, max(30.0, 1.8 * tf * 1000.0))\n"
        "            if (\n"
        "                max(tp_yield, tp_rupt) * 1000.0 > st52_trigger_mm\n"
        '                and getattr(params, "auto_upgrade_plate_to_st52", True)\n'
        "                and fy_p < 350_000.0\n"
        "            ):\n"
        "                fy_p, fu_p = get_plate_fy_fu(params, upgraded_st52=True)\n"
        "                tp_yield = tu / (fy_p * bfa)\n"
        "                tp_rupt = tu / (0.9 * fu_p * bfn)\n"
        "                if not st52_upgraded:\n"
        "                    st52_upgraded = True\n"
        "                    warnings.append(\n"
        '                        f"برای جلوگیری از ضخامت بیش‌ازحد ورق بال (>{st52_trigger_mm:.0f}mm)، ورق‌های بال BFP به ST52 ارتقا یافتند."\n'
        "                    )"
    )
    if old_up in text:
        text = text.replace(old_up, new_up, 1)
        notes.append("smart ST52 upgrade (>30mm or >1.8*tf)")

    old_fl = '            "plate_weld_to_col": "CJP (جوش شیاری با نفوذ کامل)",'
    new_fl = (
        '            "plate_steel": "ST52 (ارتقای خودکار)" if st52_upgraded else params.plate_material_name,\n'
        '            "plate_weld_to_col": "CJP (جوش شیاری با نفوذ کامل)",'
    )
    if '"plate_steel":' not in text and old_fl in text:
        text = text.replace(old_fl, new_fl, 1)
        notes.append("added plate_steel key to BFP flange_connection")

    return text, notes


# ==============================================================================
# ۴. reports/word_exporter.py
# ==============================================================================
def _patch_word_exporter(text: str):
    notes = []

    if "mc.e_modulus" in text:
        text = text.replace("mc.e_modulus", "mc.e")
        notes.append("fixed mc.e")

    # الف) اصلاح فرمول Cpr برای حالت IMF و WUF-W
    old_cpr = (
        "        (\n"
        '            "ضریب سخت‌شوندگی کرنشی (Cpr)",\n'
        '            _mv("C", "pr") + _mr(" = ") + _mfrac(_mv("F", "y") + _mr(" + ") + _mv("F", "u"), _mr("2") + _mv("F", "y"))\n'
        '            + _mr(" = ") + _mfrac(_mr(f"{fy_mpa:.0f} + {fu_mpa:.0f}"), _mr(f"2×{fy_mpa:.0f}"))\n'
        '            + _mr(f" → min(…, 1.20) = {cpr:.2f}"),\n'
        '            "بند ۱۰-۳-۷", None,\n'
        "        ),"
    )
    new_cpr = (
        "        (\n"
        '            "ضریب سخت‌شوندگی کرنشی (Cpr)",\n'
        '            (_mv("C", "pr") + _mr(f" = {cpr:.2f}  (مقدار ثابت آیین‌نامه‌ای برای قاب خمشی متوسط IMF)"))\n'
        '            if r.ductility == "IMF" else (\n'
        '                (_mv("C", "pr") + _mr(f" = {cpr:.2f}  (اتصال جوشی تقویت‌نشده ویژه WUF-W)"))\n'
        '                if (r.conn_type == "TREE_SPLICE" and abs(cpr - 1.40) < 0.05) else (\n'
        '                    _mv("C", "pr") + _mr(" = ") + _mfrac(_mv("F", "y") + _mr(" + ") + _mv("F", "u"), _mr("2") + _mv("F", "y"))\n'
        '                    + _mr(" = ") + _mfrac(_mr(f"{fy_mpa:.0f} + {fu_mpa:.0f}"), _mr(f"2×{fy_mpa:.0f}"))\n'
        '                    + _mr(f" → min(…, 1.20) = {cpr:.2f}")\n'
        "                )\n"
        "            ),\n"
        '            "بند ۱۰-۳-۷", None,\n'
        "        ),"
    )
    if old_cpr in text:
        text = text.replace(old_cpr, new_cpr, 1)
        notes.append("fixed Cpr formula for IMF/WUF-W")

    # ب) اصلاح علامت '+' جاافتاده در فرمول‌های (dz + wz)/90 و (5kc + lb)
    old_tpz = '_mfrac(_mv("d", "z") + _mv("w", "z"), _mr("90"))'
    new_tpz = '_mfrac(_mv("d", "z") + _mr(" + ") + _mv("w", "z"), _mr("90"))'
    if old_tpz in text:
        text = text.replace(old_tpz, new_tpz, 1)
        notes.append("fixed (dz + wz)/90 plus sign")

    old_rn2_base = '_mparen(_mr("5") + _mv("k", "c") + _mv("l", "b"))'
    new_rn2_base = '_mparen(_mr("5") + _mv("k", "c") + _mr(" + ") + _mv("l", "b"))'
    if old_rn2_base in text:
        text = text.replace(old_rn2_base, new_rn2_base, 1)
        notes.append("fixed (5kc + lb) plus sign")

    # ج) استفاده از طول اتکایی واقعی lb_mm در فرمول عددی Rn2 (برای BFP/WFP)
    old_lb = (
        "            if snap and d_res.critical_beam in snap.beams and snap.beams[d_res.critical_beam].section:\n"
        "                bs = snap.beams[d_res.critical_beam].section\n"
        "                lb_mm, db_mm = bs.tf * 1000.0, bs.d * 1000.0"
    )
    new_lb = (
        "            if snap and d_res.critical_beam in snap.beams and snap.beams[d_res.critical_beam].section:\n"
        "                bs = snap.beams[d_res.critical_beam].section\n"
        "                lb_mm, db_mm = bs.tf * 1000.0, bs.d * 1000.0\n"
        '            if getattr(d_res, "crit_lb_mm", 0.0) > 1e-3:\n'
        "                lb_mm = float(d_res.crit_lb_mm)\n"
        "            elif len(d_res.checks) >= 3 and fy_c_mpa > 0 and twe_mm > 0:\n"
        "                k_f_num = 2.5 if j.is_roof else 5.0\n"
        "                lb_est = (d_res.checks[2].capacity * 1000.0) / (fy_c_mpa * twe_mm) - k_f_num * kc_mm\n"
        "                if lb_est > 1.0:\n"
        "                    lb_mm = round(lb_est, 1)"
    )
    if 'getattr(d_res, "crit_lb_mm"' not in text and old_lb in text:
        text = text.replace(old_lb, new_lb, 1)
        notes.append("fixed Rn2 exact lb_mm printing")

    # د) انتخاب گره‌های غیرتکراری در بخش ۳-۲ (SCWB)
    old_sc_sel = (
        "    detailed_joints = ordered[:max_detailed]\n"
        "    if detailed_joints and all(not j.overall_ok for j in detailed_joints):\n"
        "        first_ok = next((j for j in ordered if j.overall_ok), None)\n"
        "        if first_ok is not None:\n"
        "            detailed_joints = detailed_joints[:-1] + [first_ok]"
    )
    new_sc_sel = (
        "    # انتخاب گره‌های شاخص غیرتکراری (بر اساس طبقه، مقطع ستون پایین/بالا و وضعیت)\n"
        "    detailed_joints = []\n"
        "    _seen_sc = set()\n"
        "    for _j in ordered:\n"
        "        _sig = (_j.story, _j.bottom_col_section, _j.above_col_section, _j.overall_ok)\n"
        "        if _sig not in _seen_sc:\n"
        "            _seen_sc.add(_sig)\n"
        "            detailed_joints.append(_j)\n"
        "        if len(detailed_joints) >= max_detailed:\n"
        "            break"
    )
    if old_sc_sel in text:
        text = text.replace(old_sc_sel, new_sc_sel, 1)
        notes.append("deduplicated SCWB detailed examples")

    # هـ) انتخاب گره‌های غیرتکراری در بخش ۴-۲ (Panel Zone)
    old_pz_loop = (
        '    b.add_h(f"۴-۲. حل تشریحی گام‌به‌گام چشمه اتصال برای {min(max_detailed, len(ordered))} گره شاخص", level=2, size=12)\n'
        "    for j in ordered[:max_detailed]:"
    )
    new_pz_loop = (
        "    detailed_pz = []\n"
        "    _seen_pz = set()\n"
        "    for _j in ordered:\n"
        "        _sig = (_j.story, _j.bottom_col_section, round(_j.max_t_doubler_x_mm, 0), round(_j.max_t_doubler_y_mm, 0), round(_j.max_t_continuity_mm, 0))\n"
        "        if _sig not in _seen_pz:\n"
        "            _seen_pz.add(_sig)\n"
        "            detailed_pz.append(_j)\n"
        "        if len(detailed_pz) >= max_detailed:\n"
        "            break\n"
        '    b.add_h(f"۴-۲. حل تشریحی گام‌به‌گام چشمه اتصال برای {len(detailed_pz)} تیپ گره شاخص", level=2, size=12)\n'
        "    for j in detailed_pz:"
    )
    if old_pz_loop in text:
        text = text.replace(old_pz_loop, new_pz_loop, 1)
        notes.append("deduplicated PanelZone detailed examples")

    return text, notes


def main() -> None:
    print("=" * 74)
    print("اعمال اصلاحات ممیزی محاسباتی و دفترچه محاسبات Word")
    print("=" * 74)
    patch_file("design/panel_zone.py", _patch_panel_zone)
    patch_file("design/scwb.py", _patch_scwb)
    patch_file("design/bfp.py", _patch_bfp)
    patch_file("reports/word_exporter.py", _patch_word_exporter)
    print("=" * 74)
    print("تمام! حالا 'python main.py' را اجرا کرده و دفترچه Word جدید را تولید کنید.")


if __name__ == "__main__":
    main()