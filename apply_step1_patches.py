# -*- coding: utf-8 -*-
"""
apply_step1_patches.py
اعمال خودکار، ایمن و قابل‌تکرار (Idempotent) پچ‌های گام ۱ روی کدهای SteelConnPro
"""

from __future__ import annotations

import py_compile
import re
from pathlib import Path


def patch_file(rel_path: str, transform_fn) -> None:
    p = Path(rel_path)
    if not p.exists():
        print(f"[SKIP] فایل یافت نشد: {rel_path}")
        return
    original = p.read_text(encoding="utf-8")
    updated, notes = transform_fn(original)
    if updated == original:
        print(f"[OK  ] {rel_path}: تغییری لازم نبود (قبلاً اعمال شده).")
        return

    # ذخیره بکاپ امن قبل از تغییر
    bak = p.with_suffix(p.suffix + ".bak")
    if not bak.exists():
        bak.write_text(original, encoding="utf-8")

    p.write_text(updated, encoding="utf-8")
    try:
        py_compile.compile(str(p), doraise=True)
        print(f"[DONE] {rel_path}: پچ اعمال و سینتکس تأیید شد -> {', '.join(notes)}")
    except Exception as exc:
        p.write_text(original, encoding="utf-8")
        raise RuntimeError(
            f"خطای سینتکس در {rel_path}؛ فایل به حالت قبل برگردانده شد: {exc}"
        ) from exc


def _patch_panel_zone(text: str):
    notes = []

    # ۱) ورق مضاعف چشمه اتصال
    if "max_t_mm=params.max_plate_thickness_mm" not in text:
        pat_dp = re.compile(
            r'([ \t]*)t_doubler_each_m\s*=\s*snap_plate_thickness_m\(\s*max\(0\.006,\s*t_each_req\)[^\n]*\)'
        )
        m_dp = pat_dp.search(text)
        if m_dp:
            ind = m_dp.group(1)
            rep_dp = (
                f'{ind}if (\n'
                f'{ind}    t_each_req * 1000.0 > params.max_plate_thickness_mm\n'
                f'{ind}    and getattr(params, "auto_upgrade_plate_to_st52", True)\n'
                f'{ind}    and fy_p < 350_000.0\n'
                f'{ind}):\n'
                f'{ind}    t_tot_52 = (vup - rn_pz) / max(1e-6, 0.6 * 360_000.0 * d_c)\n'
                f'{ind}    t_each_req = max(t_tot_52 / ax["n_doubler_sides"], t_compact_min - ax["tw_eff"] / ax["n_doubler_sides"])\n'
                f'{ind}    res.warnings.append("ورق مضاعف چشمه اتصال به ST52 ارتقا یافت تا از سقف ضخامت کارگاه تجاوز نکند.")\n'
                f'{ind}t_doubler_each_m = snap_plate_thickness_m(\n'
                f'{ind}    max(0.006, t_each_req),\n'
                f'{ind}    min_t_m=0.006,\n'
                f'{ind}    available_mm=params.available_plate_thicknesses_mm,\n'
                f'{ind}    max_t_mm=params.max_plate_thickness_mm,\n'
                f'{ind})'
            )
            text = pat_dp.sub(lambda _: rep_dp, text, count=1)
            notes.append("Doubler ST52+Cap")

    # ۲) ورق پیوستگی ستون
    if "t_strength_52" not in text:
        pat_cp = re.compile(
            r'([ \t]*)t_cp_sel_m\s*=\s*snap_plate_thickness_m\(\s*t_cp_req_m[^\n]*\)'
        )
        m_cp = pat_cp.search(text)
        if m_cp:
            ind = m_cp.group(1)
            rep_cp = (
                f'{ind}if (\n'
                f'{ind}    t_cp_req_m * 1000.0 > params.max_plate_thickness_mm\n'
                f'{ind}    and getattr(params, "auto_upgrade_plate_to_st52", True)\n'
                f'{ind}    and fy_p < 350_000.0\n'
                f'{ind}):\n'
                f'{ind}    t_strength_52 = (max_t - min_local_rn) / max(1e-6, 360_000.0 * b_cp_eff)\n'
                f'{ind}    t_slender_52 = b_st_half / (0.56 * math.sqrt(e_c / 360_000.0))\n'
                f'{ind}    t_cp_req_m = max(t_strength_52, t_code_min, t_slender_52)\n'
                f'{ind}    res.warnings.append("ورق پیوستگی به ST52 ارتقا یافت تا از سقف ضخامت کارگاه تجاوز نکند.")\n'
                f'{ind}t_cp_sel_m = snap_plate_thickness_m(\n'
                f'{ind}    t_cp_req_m,\n'
                f'{ind}    min_t_m=0.008,\n'
                f'{ind}    available_mm=params.available_plate_thicknesses_mm,\n'
                f'{ind}    max_t_mm=params.max_plate_thickness_mm,\n'
                f'{ind})'
            )
            text = pat_cp.sub(lambda _: rep_cp, text, count=1)
            notes.append("Continuity ST52+Cap")

    return text, notes


def _patch_wfp(text: str):
    notes = []

    # ۱) افزودن فیلتر نبشی‌های مجاز کارگاه
    if "allowed_angles" not in text:
        text = text.replace(
            "    fue: float,\n) -> Tuple[Dict[str, Any], List[CheckItem], List[str]]:",
            "    fue: float,\n    allowed_angles: Optional[List[str]] = None,\n) -> Tuple[Dict[str, Any], List[CheckItem], List[str]]:",
            1,
        )
        text = text.replace(
            "    for prof in ANGLE_PROFILES:",
            '    profiles = [p for p in ANGLE_PROFILES if (not allowed_angles or p["name"] in allowed_angles)] or ANGLE_PROFILES\n    for prof in profiles:',
            1,
        )
        text = text.replace(
            "        fy_plate=fy_p, fu_plate=fu_p, fy_beam=mat.fy, fu_beam=mat.fu, fue=fue,\n    )",
            "        fy_plate=fy_p, fu_plate=fu_p, fy_beam=mat.fy, fu_beam=mat.fu, fue=fue,\n        allowed_angles=params.allowed_angles,\n    )",
            1,
        )
        notes.append("allowed_angles")

    # ۲) قید سقف ضخامت ورق + ارتقای خودکار به ST52
    if "max_t_mm=params.max_plate_thickness_mm" not in text:
        text = text.replace(
            "    for _it in range(15):",
            "    st52_upgraded = False\n    for _it in range(15):",
            1,
        )
        pat_wfp = re.compile(
            r'([ \t]*)ta_req\s*=\s*tu\s*/\s*\(fy_p\s*\*\s*b1\)\s*\n'
            r'[ \t]*tb_req\s*=\s*tu\s*/\s*\(fy_p\s*\*\s*b3\)\s*\n'
            r'[ \t]*ta\s*=\s*snap_plate_thickness_m\([^\n]*\)\s*\n'
            r'[ \t]*tb\s*=\s*snap_plate_thickness_m\([^\n]*\)'
        )
        m = pat_wfp.search(text)
        if m:
            ind = m.group(1)
            rep = (
                f'{ind}ta_req = tu / (fy_p * b1)\n'
                f'{ind}tb_req = tu / (fy_p * b3)\n'
                f'{ind}if (\n'
                f'{ind}    max(ta_req, tb_req) * 1000.0 > params.max_plate_thickness_mm\n'
                f'{ind}    and getattr(params, "auto_upgrade_plate_to_st52", True)\n'
                f'{ind}    and fy_p < 350_000.0\n'
                f'{ind}):\n'
                f'{ind}    fy_p, fu_p = get_plate_fy_fu(params, upgraded_st52=True)\n'
                f'{ind}    ta_req = tu / (fy_p * b1)\n'
                f'{ind}    tb_req = tu / (fy_p * b3)\n'
                f'{ind}    if not st52_upgraded:\n'
                f'{ind}        st52_upgraded = True\n'
                f'{ind}        warnings.append(\n'
                f'{ind}            f"برای رعایت سقف ضخامت ورق ({{params.max_plate_thickness_mm:.0f}}mm)، ورق‌های بال WFP به ST52 ارتقا یافتند."\n'
                f'{ind}        )\n'
                f'{ind}ta = snap_plate_thickness_m(\n'
                f'{ind}    ta_req, min_t_m=0.008,\n'
                f'{ind}    available_mm=params.available_plate_thicknesses_mm,\n'
                f'{ind}    max_t_mm=params.max_plate_thickness_mm,\n'
                f'{ind})\n'
                f'{ind}tb = snap_plate_thickness_m(\n'
                f'{ind}    tb_req, min_t_m=0.008,\n'
                f'{ind}    available_mm=params.available_plate_thicknesses_mm,\n'
                f'{ind}    max_t_mm=params.max_plate_thickness_mm,\n'
                f'{ind})'
            )
            text = pat_wfp.sub(lambda _: rep, text, count=1)
            notes.append("WFP ST52+Cap")

    return text, notes


def _patch_bfp(text: str):
    notes = []
    if "max_t_mm=params.max_plate_thickness_mm" not in text:
        # ۱) ورق جان BFP
        pat_twp1 = re.compile(
            r'([ \t]*)t_wp\s*=\s*snap_plate_thickness_m\(\s*tw_beam[^\n]*\)'
        )
        text, c1 = pat_twp1.subn(
            r'\1t_wp = snap_plate_thickness_m(tw_beam, min_t_m=0.008, available_mm=params.available_plate_thicknesses_mm, max_t_mm=params.max_plate_thickness_mm)',
            text,
            count=1,
        )
        pat_twp2 = re.compile(
            r'([ \t]*)t_wp\s*=\s*snap_plate_thickness_m\(\s*t_wp\s*\+\s*0\.002[^\n]*\)'
        )
        text, c2 = pat_twp2.subn(
            r'\1t_next = snap_plate_thickness_m(t_wp + 0.002, min_t_m=0.008, available_mm=params.available_plate_thicknesses_mm, max_t_mm=params.max_plate_thickness_mm)\n\1if t_next <= t_wp + 1e-6:\n\1    break\n\1t_wp = t_next',
            text,
            count=1,
        )
        if c1 or c2:
            notes.append("BFP Web Cap")

        # ۲) ورق بال BFP + ارتقای خودکار ST52
        text = text.replace(
            "    for b_name in get_allowed_bolts(",
            "    st52_upgraded = False\n    for b_name in get_allowed_bolts(",
            1,
        )
        pat_tfl = re.compile(
            r'([ \t]*)tp_yield\s*=\s*tu\s*/\s*\(fy_p\s*\*\s*bfa\)\s*\n'
            r'[ \t]*tp_rupt\s*=\s*tu\s*/\s*\(0\.9\s*\*\s*fu_p\s*\*\s*bfn\)\s*\n'
            r'[ \t]*t_plate\s*=\s*snap_plate_thickness_m\([^\n]*\)'
        )
        m = pat_tfl.search(text)
        if m:
            ind = m.group(1)
            rep = (
                f'{ind}tp_yield = tu / (fy_p * bfa)\n'
                f'{ind}tp_rupt = tu / (0.9 * fu_p * bfn)\n'
                f'{ind}if (\n'
                f'{ind}    max(tp_yield, tp_rupt) * 1000.0 > params.max_plate_thickness_mm\n'
                f'{ind}    and getattr(params, "auto_upgrade_plate_to_st52", True)\n'
                f'{ind}    and fy_p < 350_000.0\n'
                f'{ind}):\n'
                f'{ind}    fy_p, fu_p = get_plate_fy_fu(params, upgraded_st52=True)\n'
                f'{ind}    tp_yield = tu / (fy_p * bfa)\n'
                f'{ind}    tp_rupt = tu / (0.9 * fu_p * bfn)\n'
                f'{ind}    if not st52_upgraded:\n'
                f'{ind}        st52_upgraded = True\n'
                f'{ind}        warnings.append(\n'
                f'{ind}            f"برای رعایت سقف ضخامت ورق ({{params.max_plate_thickness_mm:.0f}}mm)، ورق‌های بال BFP به ST52 ارتقا یافتند."\n'
                f'{ind}        )\n'
                f'{ind}t_plate = snap_plate_thickness_m(\n'
                f'{ind}    max(tp_yield, tp_rupt, tf),\n'
                f'{ind}    min_t_m=tf,\n'
                f'{ind}    available_mm=params.available_plate_thicknesses_mm,\n'
                f'{ind}    max_t_mm=params.max_plate_thickness_mm,\n'
                f'{ind})'
            )
            text = pat_tfl.sub(lambda _: rep, text, count=1)
            notes.append("BFP Flange ST52+Cap")

    return text, notes


def _patch_typifier(text: str):
    notes = []
    if "bm.section.tf <= 1e-4" not in text:
        pat = re.compile(
            r'([ \t]*)if bm\.section is None or not bm\.section\.is_valid_geometry or bm\.section\.z33 <= 0:\s*\n'
            r'[ \t]*summary\.skipped_beams\.append\([^\n]*\)\s*\n'
            r'[ \t]*continue'
        )
        m = pat.search(text)
        if m:
            ind = m.group(1)
            rep = (
                f'{ind}if (\n'
                f'{ind}    bm.section is None\n'
                f'{ind}    or not bm.section.is_valid_geometry\n'
                f'{ind}    or bm.section.z33 <= 0\n'
                f'{ind}    or bm.section.tf <= 1e-4\n'
                f'{ind}    or bm.section.tw <= 1e-4\n'
                f'{ind}):\n'
                f'{ind}    summary.skipped_beams.append((bname, f"مقطع غیرفولادی یا ناقص ({{bm.section_name}})"))\n'
                f'{ind}    continue'
            )
            text = pat.sub(lambda _: rep, text, count=1)
            notes.append("Filter non-steel/invalid tf,tw")
    return text, notes


def _patch_generic_max_t(text: str):
    notes = []
    if "max_t_mm=params.max_plate_thickness_mm" in text:
        return text, notes
    new_text, n = re.subn(
        r'available_mm\s*=\s*params\.available_plate_thicknesses_mm(\s*,?)(\s*\))',
        r'available_mm=params.available_plate_thicknesses_mm, max_t_mm=params.max_plate_thickness_mm\2',
        text,
    )
    if n > 0:
        notes.append(f"added max_t_mm ({n} calls)")
    return new_text, notes


def check_step1_status() -> None:
    print("\n--- بررسی وضعیت کل پیش‌نیازهای گام ۱ ---")
    checks = [
        ("config/project_config.py", "max_plate_thickness_mm"),
        ("design/base.py", "select_plate_thickness_capped"),
        ("design/tree_splice.py", "select_plate_thickness_capped"),
        ("grouping/typifier.py", "optimize_typification_for_waste"),
        ("core/injector.py", "get_full_iranian_section_catalog"),
    ]
    missing = []
    for fpath, token in checks:
        p = Path(fpath)
        ok = p.exists() and (token in p.read_text(encoding="utf-8"))
        print(f"  [{'OK  ' if ok else 'MISS'}] {fpath} ({token})")
        if not ok:
            missing.append(fpath)
    if missing:
        print(f"\nتوجه: موارد [MISS] هنوز اعمال نشده‌اند ({', '.join(missing)}).")
    else:
        print("\nهمه فایل‌های گام ۱ کامل‌اند! می‌توانید 'python test_v2_core.py' را اجرا کنید.")


def main() -> None:
    print("=" * 72)
    print("اعمال خودکار پچ‌های گام ۱ روی SteelConnPro")
    print("=" * 72)
    patch_file("design/panel_zone.py", _patch_panel_zone)
    patch_file("design/wfp.py", _patch_wfp)
    patch_file("design/bfp.py", _patch_bfp)
    patch_file("grouping/typifier.py", _patch_typifier)
    patch_file("design/rbs.py", _patch_generic_max_t)
    patch_file("design/beam_stiffeners.py", _patch_generic_max_t)
    patch_file("design/bracing.py", _patch_generic_max_t)
    check_step1_status()
    print("=" * 72)


if __name__ == "__main__":
    main()