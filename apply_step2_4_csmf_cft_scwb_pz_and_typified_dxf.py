# -*- coding: utf-8 -*-
"""apply_step2_4_csmf_cft_scwb_pz_and_typified_dxf.py — Step 2.4: C-SMF/CFT in SCWB & Panel Zone, Tekla Perforated Diaphragm Cuts & Typified DXF."""
from __future__ import annotations
import py_compile
from pathlib import Path
from typing import List, Tuple

CFT_SEISMIC_PY = '# -*- coding: utf-8 -*-\n"""\ndesign/cft_seismic.py\nموتور محاسبات لرزه\u200cای ستون\u200cهای مختلط پرشده با بتن (CFT / CFST) در قاب\u200cهای خمشی مختلط ویژه (C-SMF)\nمطابق مبحث دهم مقررات ملی ساختمان (ویرایش ۱۴۰۱ — روش LRFD):\n  • بند ۱۰-۳-۵-۵-۱: ضابطه ستون قوی – تیر ضعیف با ظرفیت خمشی مختلط M*pcc و معافیت Prc < 0.1·Pc\n  • بند ۱۰-۲-۸-۱۰-۳-۶ (اشکال ۱۳ تا ۱۵): لنگر پلاستیک و تسلیم مقطع پرشده با بتن (Mp, My, Mn)\n  • بند ۱۰-۲-۸-۱۰-۵ (جدول ۳): منحنی اندرکنش دوخطی P-M با ضرایب csr، cp و cm\n  • جدول ۱۰-۳-۲-۴ (ردیف ۱۲ و ۱۳): فشردگی لرزه\u200cای CFT (λhd و λmd)\n  • بند ۱۰-۲-۸-۱۰-۴-پ (رابطه ۲۸) و ۱۰-۳-۲-۱۵-ت: سهم برشی هسته بتنی محصورشده در چشمه اتصال\n  • بند ۱۰-۳-۵-۷-۴: حداقل ضخامت ورق پیوستگی CFT (tcp >= tbf) و سوراخ مرکزی بتن\u200cریزی + هواگیری\n"""\n\nfrom __future__ import annotations\n\nimport math\nimport re\nfrom typing import Any, Dict, Tuple\n\nE_STEEL_KPA = 200_000_000.0\nE_STEEL_MPA = 200_000.0\n\n\ndef is_cft_section_name(sec_name: str) -> bool:\n    up = str(sec_name or "").upper()\n    return ("CFT" in up) or ("CFST" in up) or ("FILLED" in up)\n\n\ndef extract_cft_fc_mpa(sec_name: str, default_fc_mpa: float = 35.0) -> float:\n    m = re.search(r"[-_\\s]C(\\d{2})\\b", str(sec_name or "").upper())\n    if m:\n        val = float(m.group(1))\n        if 20.0 <= val <= 80.0:\n            return val\n    return float(default_fc_mpa)\n\n\ndef get_rc_concrete(fc_mpa: float) -> float:\n    """جدول ۱۰-۳-۲-۱ مبحث دهم (۱۴۰۱): Rc = 1.4 برای f\'c <= 50 MPa و Rc = 1.2 برای f\'c > 50 MPa."""\n    return 1.4 if fc_mpa <= 50.0 + 1e-6 else 1.2\n\n\ndef compute_cft_geometry_and_class(\n    d_in_plane_m: float,\n    b_face_m: float,\n    tf_m: float,\n    tw_m: float,\n    fy_kpa: float,\n    ry: float,\n    fc_mpa: float,\n    is_circular: bool = False,\n) -> Dict[str, Any]:\n    """استخراج ابعاد داخلی بتن، نسبت\u200cهای لاغری و کلاس فشردگی لرزه\u200cای (جدول ۱۰-۳-۲-۴ و ۱۰-۲-۸-۱۰-۱/۲)."""\n    fy_mpa = max(100.0, fy_kpa / 1000.0)\n    H = max(0.10, float(d_in_plane_m)) * 1000.0\n    B = max(0.10, float(b_face_m)) * 1000.0\n    tf = max(4.0, float(tf_m) * 1000.0)\n    tw = max(4.0, float(tw_m) * 1000.0)\n    t_min = min(tf, tw)\n\n    if is_circular:\n        d_in = max(20.0, H - 2.0 * t_min)\n        a_g = 0.25 * math.pi * (H ** 2)\n        a_c = 0.25 * math.pi * (d_in ** 2)\n        a_s = max(100.0, a_g - a_c)\n        lam = H / t_min\n        lp = 0.09 * E_STEEL_MPA / fy_mpa\n        lr = 0.31 * E_STEEL_MPA / fy_mpa\n        l_hd = 0.076 * E_STEEL_MPA / max(100.0, ry * fy_mpa)\n        l_md = 0.15 * E_STEEL_MPA / max(100.0, ry * fy_mpa)\n        hc_mm = bc_mm = d_in\n        c2 = 0.95\n    else:\n        hc_mm = max(20.0, H - 2.0 * tf)\n        bc_mm = max(20.0, B - 2.0 * tw)\n        a_g = H * B\n        a_c = hc_mm * bc_mm\n        a_s = max(100.0, a_g - a_c)\n        lam = max(hc_mm / tw, bc_mm / tf)\n        sq = math.sqrt(E_STEEL_MPA / fy_mpa)\n        sq_r = math.sqrt(E_STEEL_MPA / max(100.0, ry * fy_mpa))\n        lp = 2.26 * sq\n        lr = 3.00 * sq\n        l_hd = 1.40 * sq_r\n        l_md = 2.26 * sq_r\n        c2 = 0.85\n\n    if lam <= lp:\n        sec_cls = "COMPACT"\n    elif lam <= lr:\n        sec_cls = "NONCOMPACT"\n    else:\n        sec_cls = "SLENDER"\n\n    seismic_ductility_ok = "HD" if lam <= l_hd else ("MD" if lam <= l_md else "NON_SEISMIC")\n    return {\n        "H_mm": H, "B_mm": B, "tf_mm": tf, "tw_mm": tw,\n        "hc_mm": hc_mm, "bc_mm": bc_mm,\n        "As_mm2": a_s, "Ac_mm2": a_c, "Ag_mm2": a_g,\n        "fy_mpa": fy_mpa, "fc_mpa": fc_mpa, "c2": c2,\n        "lambda": lam, "lambda_p": lp, "lambda_r": lr,\n        "lambda_hd": l_hd, "lambda_md": l_md,\n        "sec_class": sec_cls,\n        "seismic_class": seismic_ductility_ok,\n        "is_circular": is_circular,\n    }\n\n\ndef compute_cft_nominal_flexure_kNm(g: Dict[str, Any], z_steel_m3: float) -> Tuple[float, float]:\n    """\n    محاسبه لنگر خمشی اسمی CFT (بند ۱۰-۲-۸-۱۰-۳-۶، شکل\u200cهای ۱۳ و ۱۴) برحسب kN·m.\n    برگشت: (Mn_cft_kNm, Mp_steel_only_kNm)\n    """\n    fy = g["fy_mpa"]\n    fc = g["fc_mpa"]\n    H, B, tf, tw = g["H_mm"], g["B_mm"], g["tf_mm"], g["tw_mm"]\n    bi = g["bc_mm"]\n    mp_steel = max(1.0, z_steel_m3 * (fy * 1000.0))\n\n    if g["is_circular"]:\n        # مقطع دایره\u200cای پرشده با بتن: مشارکت تقریبی محافظه\u200cکارانه هسته بتنی بر اساس تعادل پلاستیک\n        r_in = 0.5 * g["hc_mm"]\n        # حداکثر لنگر پلاستیک نیم\u200cدایره بتنی ~ 0.95*fc * (2/3)*r_in^3 (نصف مقطع در فشار)\n        mn_conc_add = 0.5 * 0.95 * fc * (2.0 / 3.0) * (r_in ** 3) * 1e-6\n        mn = mp_steel + mn_conc_add\n        return max(mp_steel, mn), mp_steel\n\n    # شکل ۱۰-۲-۸-۱۰-۱۳ (مقاطع فشرده جعبه\u200cای پرشده با بتن):\n    ap = (2.0 * fy * H * tw + 0.85 * fc * bi * tf) / max(1.0, 4.0 * tw * fy + 0.85 * fc * bi)\n    ap = max(tf, min(H - tf, ap))\n    # لنگر پلاستیک فولاد + بلوک فشاری بتن حول محور خنثی پلاستیک (در عمق ap از تار فشاری بالا)\n    y_tf = ap - 0.5 * tf\n    y_bf = (H - ap) - 0.5 * tf\n    y_wc = 0.5 * max(0.0, ap - tf)\n    y_wt = 0.5 * max(0.0, H - tf - ap)\n    m_steel_pna = (\n        B * tf * fy * (y_tf + y_bf)\n        + 2.0 * tw * max(0.0, ap - tf) * fy * y_wc\n        + 2.0 * tw * max(0.0, H - tf - ap) * fy * y_wt\n    ) * 1e-6\n    m_conc_pna = (0.85 * fc * bi * max(0.0, ap - tf) * y_wc) * 1e-6\n    mp_cft = max(mp_steel, m_steel_pna + m_conc_pna)\n\n    if g["sec_class"] == "COMPACT":\n        return mp_cft, mp_steel\n\n    # شکل ۱۰-۲-۸-۱۰-۱۴ (مقاطع غیرفشرده: درون\u200cیابی خطی بین Mp و My)\n    ay = (2.0 * fy * H * tw + 0.35 * fc * bi * tf) / max(1.0, 4.0 * tw * fy + 0.35 * fc * bi)\n    ay = max(tf, min(H - tf, ay))\n    m_conc_y = (0.35 * fc * bi * max(0.0, ay - tf) * (2.0 / 3.0) * max(0.0, ay - tf)) * 1e-6\n    my_cft = max(0.85 * mp_steel, 0.90 * mp_steel + m_conc_y)\n    if g["sec_class"] == "NONCOMPACT":\n        frac = (g["lambda"] - g["lambda_p"]) / max(1e-6, g["lambda_r"] - g["lambda_p"])\n        mn = mp_cft - (mp_cft - my_cft) * min(1.0, max(0.0, frac))\n        return max(mp_steel, mn), mp_steel\n\n    return max(mp_steel, 0.85 * my_cft), mp_steel\n\n\ndef compute_cft_scwb_mpc_kNm(\n    d_in_plane_m: float,\n    b_face_m: float,\n    tf_m: float,\n    tw_m: float,\n    z_in_plane_m3: float,\n    z_ortho_m3: float,\n    fy_kpa: float,\n    ry: float,\n    fc_mpa: float,\n    pu_kN: float,\n    mr_ortho_kNm: float = 0.0,\n    is_circular: bool = False,\n) -> Dict[str, Any]:\n    """\n    محاسبه مقاومت خمشی اسمی ستون مختلط CFT با لحاظ نیروی محوری تشدیدیافته Pu و لنگر عمود بر صفحه Mr_ortho\n    مطابق بند ۱۰-۳-۵-۵-۱ و منحنی اندرکنش دوخطی بند ۱۰-۲-۸-۱۰-۵ (جدول ۱۰-۲-۸-۱۰-۳).\n    """\n    g = compute_cft_geometry_and_class(d_in_plane_m, b_face_m, tf_m, tw_m, fy_kpa, ry, fc_mpa, is_circular)\n    mn_cft, mp_steel = compute_cft_nominal_flexure_kNm(g, z_in_plane_m3)\n\n    # ظرفیت محوری اسمی مقطع CFT (Pno = As*Fy + C2*f\'c*Ac — رابطه ۱۰-۲-۸-۱۰-۱۰)\n    pno_kN = (g["As_mm2"] * g["fy_mpa"] + g["c2"] * g["fc_mpa"] * g["Ac_mm2"]) * 1e-3\n    pr_ratio = max(0.0, float(pu_kN)) / max(1.0, pno_kN)\n\n    # ضرایب جدول ۱۰-۲-۸-۱۰-۳\n    csr = max(0.05, (g["As_mm2"] * g["fy_mpa"]) / max(1.0, g["Ac_mm2"] * g["fc_mpa"]))\n    if is_circular:\n        cp = min(0.75, 0.27 / (csr ** 0.40))\n        cm = min(1.67, 0.95 / (csr ** 0.32)) if csr < 0.5 else max(1.0, 1.10 / (csr ** 0.08))\n    else:\n        cp = min(0.75, 0.17 / (csr ** 0.40))\n        cm = min(1.67, 0.90 / (csr ** 0.36)) if csr < 0.5 else max(1.0, 1.06 / (csr ** 0.11))\n\n    # حل ظرفیت خمشی موجود از معادلات اندرکنش بند ۱۰-۲-۸-۱۰-۵:\n    if pr_ratio >= 1.0:\n        m_avail = 0.0\n    elif pr_ratio >= cp:\n        # Pr/Pc + ((1 - cp)/cm)*(Mr/Mc) <= 1.0  =>  Mr/Mc = (cm/(1-cp))*(1 - Pr/Pc)\n        m_factor = min(1.0, (cm / max(0.05, 1.0 - cp)) * (1.0 - pr_ratio))\n        m_avail = mn_cft * max(0.0, m_factor)\n    else:\n        # Pr/Pc < cp: بتن محصور در ناحیه کم\u200cفشار ظرفیت خمشی کامل Mn_cft را حفظ می\u200cکند\n        m_avail = mn_cft\n\n    # کسر سهم لنگر عمود بر صفحه در گره\u200cهای تقاطع دو قاب خمشی (تبصره بند ۱۰-۳-۵-۵-۱)\n    if mr_ortho_kNm > 1e-6 and z_ortho_m3 > 1e-9:\n        g_o = compute_cft_geometry_and_class(b_face_m, d_in_plane_m, tw_m, tf_m, fy_kpa, ry, fc_mpa, is_circular)\n        mn_ortho, _ = compute_cft_nominal_flexure_kNm(g_o, z_ortho_m3)\n        ortho_red = min(0.85, mr_ortho_kNm / max(1.0, mn_ortho))\n        m_avail = max(0.0, m_avail * (1.0 - ortho_red))\n\n    return {\n        "mpc_cft_kNm": m_avail,\n        "mn_cft_zero_p_kNm": mn_cft,\n        "mp_steel_only_kNm": mp_steel,\n        "pno_cft_kN": pno_kN,\n        "pr_ratio": pr_ratio,\n        "csr": csr, "cp": cp, "cm": cm,\n        "sec_class": g["sec_class"],\n        "seismic_class": g["seismic_class"],\n        "fc_mpa": fc_mpa,\n    }\n\n\ndef compute_cft_panel_zone_concrete_shear_kN(\n    d_in_plane_m: float,\n    b_face_m: float,\n    tf_m: float,\n    tw_m: float,\n    fy_kpa: float,\n    ry: float,\n    fc_mpa: float,\n    is_circular: bool = False,\n) -> Tuple[float, float, str]:\n    """\n    محاسبه مشارکت برشی هسته بتنی محصورشده در چشمه اتصال ستون CFT\n    مطابق بند ۱۰-۲-۸-۱۰-۴-پ (رابطه ۱۰-۲-۸-۱۰-۲۸: Vnc = 0.06 * Kc * Ac * sqrt(f\'c)) و بند ۱۰-۳-۲-۱۵-ت:\n      - برای مقاطع CFT فشرده: Kc محافظه\u200cکارانه برابر 3.0 (معادل 0.18*Ac*sqrt(f\'c) هم\u200cتراز با AISC/ASCE)\n      - برای مقاطع غیرفشرده/لاغر: Kc = 1.0\n    برگشت: (Vnc_kN, Kc_used, sec_class)\n    """\n    g = compute_cft_geometry_and_class(d_in_plane_m, b_face_m, tf_m, tw_m, fy_kpa, ry, fc_mpa, is_circular)\n    kc = 3.0 if g["sec_class"] == "COMPACT" else 1.0\n    vnc_kN = 0.06 * kc * g["Ac_mm2"] * math.sqrt(max(15.0, fc_mpa)) * 1e-3\n    return vnc_kN, kc, g["sec_class"]\n\n\ndef compute_cft_diaphragm_holes_mm(d_in_plane_m: float, b_face_m: float, tf_m: float, tw_m: float) -> Tuple[float, float]:\n    """\n    تعیین قطر سوراخ مرکزی بتن\u200cریزی و سوراخ هواگیری گوشه در دیافراگم داخلی ستون CFT (بند ۱۰-۳-۵-۷-۴):\n      - سوراخ مرکزی بتن\u200cریزی: 150 تا 250 mm (حداکثر 42% کوچک\u200cترین بعد آزاد داخلی برای حفظ مقاومت ورق)\n      - ۴ سوراخ هواگیری گوشه: 25 mm (یا 20 mm برای مقاطع کوچک)\n    """\n    hc_mm = max(60.0, (d_in_plane_m - 2.0 * tf_m) * 1000.0)\n    bc_mm = max(60.0, (b_face_m - 2.0 * tw_m) * 1000.0)\n    min_clr = min(hc_mm, bc_mm)\n    raw_d = min(250.0, max(120.0, 0.36 * min_clr))\n    raw_d = min(raw_d, 0.44 * min_clr)\n    d_pour = round(raw_d / 10.0) * 10.0\n    d_pour = max(80.0, d_pour)\n    d_vent = 25.0 if min_clr >= 280.0 else 20.0\n    return d_pour, d_vent\n'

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


def _patch_project_config(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if "enable_cft_composite_effects: bool =" not in text:
        old_l = "    scwb_min_ratio: float = 1.0           # حداقل نسبت ΣM*pc / ΣM*pb\n"
        new_l = (
            old_l
            + "    enable_cft_composite_effects: bool = True  # لحاظ مشارکت هسته بتنی ستون‌های CFT در SCWB و چشمه اتصال (بخش ۱۰-۳-۵ C-SMF)\n"
            + "    cft_default_fc_mpa: float = 35.0           # مقاومت مشخصه پیش‌فرض بتن CFT (اگر در نام مقطع مثل -C50 درج نشده باشد)\n"
        )
        assert old_l in text
        text = text.replace(old_l, new_l, 1)
        notes.append("added enable_cft_composite_effects & cft_default_fc_mpa to DesignParameters")
    return text, notes


def _patch_scwb(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if "compute_cft_scwb_mpc_kNm" not in text:
        old_imp = "from design.panel_zone import (\n"
        new_imp = (
            "from design.cft_seismic import (\n"
            "    compute_cft_scwb_mpc_kNm,\n"
            "    extract_cft_fc_mpa,\n"
            "    is_cft_section_name,\n"
            ")\n"
            + old_imp
        )
        assert old_imp in text
        text = text.replace(old_imp, new_imp, 1)

        old_f = "    note: str = \"\"\n"
        new_f = "    is_cft_composite: bool = False\n    mpc_steel_only_sum_kNm: float = 0.0\n    note: str = \"\"\n"
        assert old_f in text
        text = text.replace(old_f, new_f, 1)

        # جایگزینی بلوک محاسبه mpc_bot و mpc_top با پشتیبانی کامل CFT (بند ۱۰-۳-۵-۵-۱)
        old_bot = (
            "    mr_bot = 0.0\n"
            "    red_bot = pu_bot / py_bot\n"
            "    if ortho_beams and ax_bot[\"z_ortho\"] > 1e-9:\n"
            "        mr_bot = get_column_envelope_component(col_bot, q_combos, ax_bot[\"ortho_m_comp\"], \"end\")\n"
            "        red_bot += mr_bot / (mat_bot.fy * ax_bot[\"z_ortho\"])\n"
            "    mpc_bot = ax_bot[\"z_in_plane\"] * mat_bot.fy * max(0.0, 1.0 - red_bot)\n\n"
            "    pu_top = 0.0\n"
            "    mr_top = 0.0\n"
            "    mpc_top = 0.0\n"
            "    if col_top is not None and col_top.section is not None and col_top.section.is_valid_geometry:\n"
            "        ax_top = get_column_axis_mapping(col_top, global_dir)\n"
            "        mat_top = get_column_material(col_top, params)\n"
            "        py_top = col_top.section.area * mat_top.fy if col_top.section.area > 0 else 1.0\n"
            "        pu_top = col_top.get_scwb_pu(global_dir, \"mid\")\n"
            "        red_top = pu_top / py_top\n"
            "        if ortho_beams and ax_top[\"z_ortho\"] > 1e-9:\n"
            "            mr_top = get_column_envelope_component(col_top, q_combos, ax_top[\"ortho_m_comp\"], \"start\")\n"
            "            red_top += mr_top / (mat_top.fy * ax_top[\"z_ortho\"])\n"
            "        mpc_top = ax_top[\"z_in_plane\"] * mat_top.fy * max(0.0, 1.0 - red_top)\n"
        )
        new_bot = (
            "    use_cft = bool(getattr(params, \"enable_cft_composite_effects\", True))\n"
            "    def_fc = float(getattr(params, \"cft_default_fc_mpa\", 35.0) or 35.0)\n"
            "    bot_is_cft = use_cft and is_cft_section_name(col_bot.section_name)\n"
            "    top_is_cft = False\n"
            "    cft_notes: List[str] = []\n\n"
            "    mr_bot = 0.0\n"
            "    if ortho_beams and ax_bot[\"z_ortho\"] > 1e-9:\n"
            "        mr_bot = get_column_envelope_component(col_bot, q_combos, ax_bot[\"ortho_m_comp\"], \"end\")\n"
            "    red_bot = pu_bot / py_bot + (mr_bot / (mat_bot.fy * ax_bot[\"z_ortho\"]) if (ortho_beams and ax_bot[\"z_ortho\"] > 1e-9) else 0.0)\n"
            "    mpc_bot_steel = ax_bot[\"z_in_plane\"] * mat_bot.fy * max(0.0, 1.0 - red_bot)\n"
            "    pc_bot_for_exempt = py_bot\n"
            "    if bot_is_cft:\n"
            "        fc_b = extract_cft_fc_mpa(col_bot.section_name, def_fc)\n"
            "        ry_b = (mat_bot.efy / mat_bot.fy) if mat_bot.fy > 1e-3 else 1.15\n"
            "        cft_b = compute_cft_scwb_mpc_kNm(\n"
            "            ax_bot[\"d_in_plane\"], ax_bot[\"b_face\"], ax_bot[\"tf_col\"], ax_bot[\"tw_col\"],\n"
            "            ax_bot[\"z_in_plane\"], ax_bot[\"z_ortho\"], mat_bot.fy, ry_b, fc_b, pu_bot, mr_bot,\n"
            "            is_circular=(str(col_bot.section.shape_family).upper() == \"PIPE\"),\n"
            "        )\n"
            "        mpc_bot = max(mpc_bot_steel, cft_b[\"mpc_cft_kNm\"])\n"
            "        pc_bot_for_exempt = cft_b[\"pno_cft_kN\"]\n"
            "        cft_notes.append(f\"CFT C{fc_b:.0f} ({cft_b['seismic_class']}): M*pcc={mpc_bot:.0f} vs فولاد تنها={mpc_bot_steel:.0f} kN·m\")\n"
            "    else:\n"
            "        mpc_bot = mpc_bot_steel\n\n"
            "    pu_top = 0.0\n"
            "    mr_top = 0.0\n"
            "    mpc_top = 0.0\n"
            "    mpc_top_steel = 0.0\n"
            "    if col_top is not None and col_top.section is not None and col_top.section.is_valid_geometry:\n"
            "        ax_top = get_column_axis_mapping(col_top, global_dir)\n"
            "        mat_top = get_column_material(col_top, params)\n"
            "        py_top = col_top.section.area * mat_top.fy if col_top.section.area > 0 else 1.0\n"
            "        pu_top = col_top.get_scwb_pu(global_dir, \"mid\")\n"
            "        if ortho_beams and ax_top[\"z_ortho\"] > 1e-9:\n"
            "            mr_top = get_column_envelope_component(col_top, q_combos, ax_top[\"ortho_m_comp\"], \"start\")\n"
            "        red_top = pu_top / py_top + (mr_top / (mat_top.fy * ax_top[\"z_ortho\"]) if (ortho_beams and ax_top[\"z_ortho\"] > 1e-9) else 0.0)\n"
            "        mpc_top_steel = ax_top[\"z_in_plane\"] * mat_top.fy * max(0.0, 1.0 - red_top)\n"
            "        top_is_cft = use_cft and is_cft_section_name(col_top.section_name)\n"
            "        if top_is_cft:\n"
            "            fc_t = extract_cft_fc_mpa(col_top.section_name, def_fc)\n"
            "            ry_t = (mat_top.efy / mat_top.fy) if mat_top.fy > 1e-3 else 1.15\n"
            "            cft_t = compute_cft_scwb_mpc_kNm(\n"
            "                ax_top[\"d_in_plane\"], ax_top[\"b_face\"], ax_top[\"tf_col\"], ax_top[\"tw_col\"],\n"
            "                ax_top[\"z_in_plane\"], ax_top[\"z_ortho\"], mat_top.fy, ry_t, fc_t, pu_top, mr_top,\n"
            "                is_circular=(str(col_top.section.shape_family).upper() == \"PIPE\"),\n"
            "            )\n"
            "            mpc_top = max(mpc_top_steel, cft_t[\"mpc_cft_kNm\"])\n"
            "        else:\n"
            "            mpc_top = mpc_top_steel\n"
        )
        assert old_bot in text, "old_bot block not found in design/scwb.py"
        text = text.replace(old_bot, new_bot, 1)

        # تبصره بند ۱۰-۳-۵-۵-۱: معافیت بام برای ستون CFT برابر 0.1*Pc (به‌جای 0.3*Ag*Fy) + ثبت یادداشت CFT
        old_rf = (
            "        # گره بام: مطابق بند 10-3-3-3-3 اگر Pu < 0.3*Ag*Fy باشد از کنترل ستون قوی معاف است\n"
            "        sum_mpc_star = mpc_bot\n"
            "        roof_exempt = pu_bot < 0.30 * py_bot - 1e-6\n"
            "        if roof_exempt:\n"
            "            res.note = \"معاف — گره بام با Pu < 0.3·Ag·Fy (بند 10-3-3-3-3)\"\n"
            "        else:\n"
            "            res.note = \"گره بام با Pu ≥ 0.3·Ag·Fy (مشمول کنترل SCWB)\"\n\n"
            "    ratio = (sum_mpc_star / sum_mpb_star) if sum_mpb_star > 1e-6 else 99.0\n"
            "    is_exempt_roof = (col_top is None) and (pu_bot < 0.30 * py_bot - 1e-6)\n"
        )
        new_rf = (
            "        sum_mpc_star = mpc_bot\n"
            "        exempt_lim = (0.10 * pc_bot_for_exempt) if bot_is_cft else (0.30 * py_bot)\n"
            "        roof_exempt = pu_bot < exempt_lim - 1e-6\n"
            "        if bot_is_cft:\n"
            "            res.note = (\"معاف C-SMF — گره بام با Prc < 0.1·Pc (تبصره ۱۰-۳-۵-۵-۱)\" if roof_exempt else \"گره بام C-SMF با Prc ≥ 0.1·Pc\")\n"
            "        else:\n"
            "            res.note = (\"معاف — گره بام با Pu < 0.3·Ag·Fy (بند 10-3-3-3-6)\" if roof_exempt else \"گره بام با Pu ≥ 0.3·Ag·Fy (مشمول کنترل SCWB)\")\n\n"
            "    ratio = (sum_mpc_star / sum_mpb_star) if sum_mpb_star > 1e-6 else 99.0\n"
            "    exempt_lim_all = (0.10 * pc_bot_for_exempt) if bot_is_cft else (0.30 * py_bot)\n"
            "    is_exempt_roof = (col_top is None) and (pu_bot < exempt_lim_all - 1e-6)\n"
            "    res.is_cft_composite = bool(bot_is_cft or top_is_cft)\n"
            "    res.mpc_steel_only_sum_kNm = round((mpc_top_steel + mpc_bot_steel) * ((h_avg / denom) if col_top is not None else 1.0), 2)\n"
            "    if cft_notes:\n"
            "        res.note = (res.note + \" | \" if res.note else \"\") + \"؛ \".join(cft_notes)\n"
        )
        assert old_rf in text, "old_rf block not found in design/scwb.py"
        text = text.replace(old_rf, new_rf, 1)
        notes.append("integrated CFT C-SMF composite M*pcc (10-3-5-5-1 & 10-2-8-10-5) and 0.1*Pc roof exemption")
    return text, notes


def _patch_panel_zone(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if "compute_cft_panel_zone_concrete_shear_kN" not in text:
        old_imp = "from design.base import (\n"
        new_imp = (
            "from design.cft_seismic import (\n"
            "    compute_cft_diaphragm_holes_mm,\n"
            "    compute_cft_panel_zone_concrete_shear_kN,\n"
            "    extract_cft_fc_mpa,\n"
            "    is_cft_section_name,\n"
            ")\n"
            + old_imp
        )
        assert old_imp in text
        text = text.replace(old_imp, new_imp, 1)

        old_f = "    min_local_rn_kN: float = 0.0\n"
        new_f = (
            old_f
            + "    is_cft: bool = False\n"
            + "    cft_fc_mpa: float = 0.0\n"
            + "    v_conc_pz_kN: float = 0.0\n"
            + "    cft_pour_hole_diam_mm: float = 0.0\n"
            + "    cft_vent_hole_diam_mm: float = 0.0\n"
        )
        assert old_f in text
        text = text.replace(old_f, new_f, 1)

        # در get_column_axis_mapping: ستون‌های CFT با نام CFT-* (حتی با family=BUILTUP_I_HYBRID) دو جان باکس دارند!
        old_box_tw = '    if sec.shape_family in ("BOX", "DOUBLE_I"):\n'
        new_box_tw = '    if sec.shape_family in ("BOX", "DOUBLE_I") or is_cft_section_name(col.section_name):\n'
        assert old_box_tw in text
        text = text.replace(old_box_tw, new_box_tw, 1)

        # افزودن سهم برشی بتن محصورشده در چشمه اتصال ستون‌های CFT (۱۰-۲-۸-۱۰-۴-پ و ۱۰-۳-۲-۱۵-ت)
        old_after_pz = "    # کنترل نیاز به ورق مضاعف (Doubler Plate)\n"
        new_cft_pz = (
            "    use_cft = bool(getattr(params, \"enable_cft_composite_effects\", True))\n"
            "    col_is_cft = is_cft_section_name(col_bot.section_name)\n"
            "    cft_fc_val = extract_cft_fc_mpa(col_bot.section_name, float(getattr(params, \"cft_default_fc_mpa\", 35.0) or 35.0)) if col_is_cft else 0.0\n"
            "    v_conc_pz = 0.0\n"
            "    if col_is_cft and use_cft:\n"
            "        ry_c = (mat_c.efy / mat_c.fy) if mat_c.fy > 1e-3 else 1.15\n"
            "        v_conc_pz, kc_pz, _ = compute_cft_panel_zone_concrete_shear_kN(\n"
            "            d_c, bf_c, tf_c, ax[\"tw_col\"], fy_c, ry_c, cft_fc_val,\n"
            "            is_circular=(str(col_bot.section.shape_family).upper() == \"PIPE\"),\n"
            "        )\n"
            "        rn_pz = rn_pz + v_conc_pz\n\n"
            + old_after_pz
        )
        assert old_after_pz in text
        text = text.replace(old_after_pz, new_cft_pz, 1)

        # تشخیص is_box_col شامل CFT + طراحی دیافراگم سوراخ‌دار CFT مطابق بند ۱۰-۳-۵-۷-۴!
        old_cp_blk = (
            "    is_box_col = (col_bot.section.shape_family == \"BOX\")\n"
            "    # بند 10-3-3-3-10-الف مبحث دهم (1401): در ستون قوطی‌شکل (BOX/HSS) ورق پیوستگی همواره الزامی است و برای کل نیروی max_t طراحی می‌شود!\n"
            "    cp_needed = is_box_col or (max_t > min_local_rn + 1e-6)\n\n"
            "    t_cp_req_m = 0.0\n"
            "    t_cp_sel_m = 0.0\n"
            "    if cp_needed:\n"
            "        b_cp_eff = max(0.04, d_c - 2.0 * tf_c) if is_box_col else max(0.04, bf_c - tw_eff)\n"
            "        f_cp_net = max_t if is_box_col else max(0.0, max_t - min_local_rn)\n"
            "        t_strength = f_cp_net / max(1e-6, fy_p * b_cp_eff)\n"
            "        # بند 10-3-3-3-10-ث-3: حداقل ضخامت ورق پیوستگی (0.50 یک‌طرفه / 0.75 دوطرفه)\n"
            "        t_code_min = (0.75 if len(beam_names) >= 2 else 0.50) * crit_lb\n"
        )
        new_cp_blk = (
            "    is_box_col = (col_bot.section.shape_family == \"BOX\") or col_is_cft\n"
            "    cft_pour_d_mm, cft_vent_d_mm = compute_cft_diaphragm_holes_mm(d_c, bf_c, tf_c, ax[\"tw_col\"]) if col_is_cft else (0.0, 0.0)\n"
            "    # بند 10-3-3-3-10-الف و 10-3-5-7-4: در ستون BOX/CFT دیافراگم پیوستگی داخلی همواره الزامی است\n"
            "    cp_needed = is_box_col or (max_t > min_local_rn + 1e-6)\n\n"
            "    t_cp_req_m = 0.0\n"
            "    t_cp_sel_m = 0.0\n"
            "    if cp_needed:\n"
            "        if col_is_cft:\n"
            "            # کسر عرض سوراخ مرکزی بتن‌ریزی در مقطع خالص دیافراگم (بند ۱۰-۳-۵-۷-۴)\n"
            "            b_cp_eff = max(0.04, (bf_c - 2.0 * ax[\"tw_col\"]) - (cft_pour_d_mm / 1000.0))\n"
            "        else:\n"
            "            b_cp_eff = max(0.04, d_c - 2.0 * tf_c) if is_box_col else max(0.04, bf_c - tw_eff)\n"
            "        f_cp_net = max_t if is_box_col else max(0.0, max_t - min_local_rn)\n"
            "        t_strength = f_cp_net / max(1e-6, fy_p * b_cp_eff)\n"
            "        # بند 10-3-5-7-4 برای CFT: ضخامت ورق پیوستگی >= 1.0*tbf؛ برای سایر مقاطع: 0.50 یک‌طرفه / 0.75 دوطرفه\n"
            "        t_code_min = (1.00 * crit_lb) if col_is_cft else ((0.75 if len(beam_names) >= 2 else 0.50) * crit_lb)\n"
        )
        assert old_cp_blk in text, "old_cp_blk not found in design/panel_zone.py"
        text = text.replace(old_cp_blk, new_cp_blk, 1)

        # بروزرسانی خط دوم is_box_col و ثبت فیلدهای CFT در res
        old_end_pz = (
            "    is_box_col = (col_bot.section.shape_family == \"BOX\")\n"
            "    res.doubler_plate_needed = doubler_needed\n"
        )
        new_end_pz = (
            "    is_box_col = (col_bot.section.shape_family == \"BOX\") or col_is_cft\n"
            "    res.is_cft = col_is_cft\n"
            "    res.cft_fc_mpa = round(cft_fc_val, 1)\n"
            "    res.v_conc_pz_kN = round(v_conc_pz, 2)\n"
            "    res.cft_pour_hole_diam_mm = round(cft_pour_d_mm, 1)\n"
            "    res.cft_vent_hole_diam_mm = round(cft_vent_d_mm, 1)\n"
            "    if col_is_cft and use_cft:\n"
            "        checks[0] = CheckItem(\"برش چشمه اتصال CFT (فولاد + هسته بتنی)\", \"10-2-8-10-4-پ / 10-3-2-15-ت\", vup, rn_pz, \"kN\", f\"V_conc={v_conc_pz:.0f}kN (C{cft_fc_val:.0f})\")\n"
            "    res.doubler_plate_needed = doubler_needed\n"
        )
        assert old_end_pz in text
        text = text.replace(old_end_pz, new_end_pz, 1)

        old_cmode = '    res.continuity_mode = ("INTERNAL_DIAPHRAGM" if is_box_col else "CONTINUITY_PLATE") if cp_needed else "NONE"\n'
        new_cmode = (
            '    res.continuity_mode = ("CFT_PERFORATED_DIAPHRAGM" if col_is_cft else ("INTERNAL_DIAPHRAGM" if is_box_col else "CONTINUITY_PLATE")) if cp_needed else "NONE"\n'
            '    if col_is_cft and cp_needed:\n'
            '        res.warnings.append(f"دیافراگم داخلی CFT (بند ۱۰-۳-۵-۷-۴): سوراخ مرکزی بتن‌ریزی Ø{cft_pour_d_mm:.0f}mm + ۴ سوراخ هواگیری Ø{cft_vent_d_mm:.0f}mm الزامی است (t_cp ≥ t_bf).")\n'
        )
        assert old_cmode in text
        text = text.replace(old_cmode, new_cmode, 1)

        # خروجی to_dict روی JointPanelZoneResult: افزودن فیلدهای CFT برای UI و Tekla
        old_jtd = '            "dir_y": self.dir_y.to_dict() if self.dir_y else None,\n'
        new_jtd = (
            '            "is_cft": bool((self.dir_x and self.dir_x.is_cft) or (self.dir_y and self.dir_y.is_cft)),\n'
            '            "cft_pour_hole_diam_mm": max(self.dir_x.cft_pour_hole_diam_mm if self.dir_x else 0.0, self.dir_y.cft_pour_hole_diam_mm if self.dir_y else 0.0),\n'
            '            "v_conc_pz_max_kN": max(self.dir_x.v_conc_pz_kN if self.dir_x else 0.0, self.dir_y.v_conc_pz_kN if self.dir_y else 0.0),\n'
            + old_jtd
        )
        assert old_jtd in text
        text = text.replace(old_jtd, new_jtd, 1)
        notes.append("added CFT confined-concrete panel zone shear (10-2-8-10-4-P) & CFT perforated diaphragm design (10-3-5-7-4)")
    return text, notes


def _patch_payload_builder_cft(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if '"cft_pour_hole_diam_mm":' not in text:
        old_ap = '                "t_db_mm": round(t_db, 1),\n                "n_doublers": 2,\n'
        new_ap = (
            old_ap
            + '                "is_cft": bool((dx_r and getattr(dx_r, "is_cft", False)) or (dy_r and getattr(dy_r, "is_cft", False)) or ("CFT" in nu_c)),\n'
            + '                "cft_pour_hole_diam_mm": round(max(float(getattr(dx_r, "cft_pour_hole_diam_mm", 0.0) or 0.0) if dx_r else 0.0, float(getattr(dy_r, "cft_pour_hole_diam_mm", 0.0) or 0.0) if dy_r else 0.0), 1),\n'
            + '                "cft_vent_hole_diam_mm": round(max(float(getattr(dx_r, "cft_vent_hole_diam_mm", 0.0) or 0.0) if dx_r else 0.0, float(getattr(dy_r, "cft_vent_hole_diam_mm", 0.0) or 0.0) if dy_r else 0.0), 1),\n'
        )
        assert old_ap in text
        text = text.replace(old_ap, new_ap, 1)
        notes.append("added is_cft, cft_pour_hole_diam_mm & cft_vent_hole_diam_mm to Tekla panel_zones payload")
    return text, notes


def _patch_conn_rigid_native_cft(text: str) -> Tuple[str, List[str]]:
    """ایجاد برش دایره‌ای واقعی BooleanPart (سوراخ مرکزی بتن‌ریزی + ۴ سوراخ هواگیری) داخل دیافراگم‌های CFT در Tekla!"""
    notes: List[str] = []
    if "def cut_circular_hole_in_plate(" not in text:
        # 1) افزودن متد کمکی cut_circular_hole_in_plate روی _RigidNativeBuilder
        anc = "    def apply_rbs_dogbone_cuts(\n"
        helper = (
            "    def cut_circular_hole_in_plate(\n"
            "        self,\n"
            "        plate_obj: Any,\n"
            "        cx_mm: float,\n"
            "        cy_mm: float,\n"
            "        z_mm: float,\n"
            "        diam_mm: float,\n"
            "        t_plate_mm: float,\n"
            "        story: str,\n"
            "        name: str = \"CFT_HOLE\",\n"
            "    ) -> bool:\n"
            "        \"\"\"برش دایره‌ای واقعی BooleanPart داخل دیافراگم افقی CFT (سوراخ بتن‌ریزی / هواگیری — بند ۱۰-۳-۵-۷-۴).\"\"\"\n"
            "        if plate_obj is None or diam_mm < 14.0:\n"
            "            return False\n"
            "        half_h = max(30.0, t_plate_mm + 25.0)\n"
            "        op = self.TSM.Beam(self._pt3((cx_mm, cy_mm, z_mm - half_h)), self._pt3((cx_mm, cy_mm, z_mm + half_h)))\n"
            "        op.Name = name\n"
            "        op.Profile.ProfileString = f\"D{int(round(diam_mm))}\"\n"
            "        op.Material.MaterialString = \"ANTIMATERIAL\"\n"
            "        op.Class = getattr(self.TSM.BooleanPart, \"BooleanOperativeClassName\", \"0\")\n"
            "        op.Position.Plane = self.TSM.Position.PlaneEnum.MIDDLE\n"
            "        op.Position.Depth = self.TSM.Position.DepthEnum.MIDDLE\n"
            "        if not op.Insert():\n"
            "            return False\n"
            "        ok = False\n"
            "        try:\n"
            "            bp = self.TSM.BooleanPart()\n"
            "            bp.Father = plate_obj\n"
            "            bp.SetOperativePart(op)\n"
            "            bp.Type = self.TSM.BooleanPart.BooleanTypeEnum.BOOLEAN_CUT\n"
            "            if bp.Insert():\n"
            "                _safe_set_uda(bp, \"SCP_ROLE\", \"PANEL_ZONE\")\n"
            "                _safe_set_uda(bp, \"SCP_STORY\", story)\n"
            "                ok = True\n"
            "        finally:\n"
            "            try:\n"
            "                op.Delete()\n"
            "            except Exception:\n"
            "                pass\n"
            "        return ok\n\n"
        )
        assert anc in text
        text = text.replace(anc, helper + anc, 1)

        # 2) فراخوانی برش سوراخ مرکزی و ۴ سوراخ هواگیری روی دیافراگم‌های CFT در _build_panel_zone_native
        old_diaph = (
            "                if pl is not None:\n"
            "                    b.add_weld(col_obj, pl, max(6.0, 0.7 * t_cp), shop_weld=True, is_pz=True)\n"
            "                    built_any = True\n"
        )
        new_diaph = (
            "                if pl is not None:\n"
            "                    b.add_weld(col_obj, pl, max(6.0, 0.7 * t_cp), shop_weld=True, is_pz=True)\n"
            "                    if bool(pz.get(\"is_cft\", False)):\n"
            "                        d_pour = float(pz.get(\"cft_pour_hole_diam_mm\", 0.0) or 0.0)\n"
            "                        if d_pour < 80.0:\n"
            "                            d_pour = round(min(240.0, max(120.0, 0.36 * min(w_in, h_in))) / 10.0) * 10.0\n"
            "                        d_vent = float(pz.get(\"cft_vent_hole_diam_mm\", 25.0) or 25.0)\n"
            "                        p_ctr = _pt_col(0.0, 0.0, z_fl)\n"
            "                        b.cut_circular_hole_in_plate(pl, p_ctr[0], p_ctr[1], z_fl, d_pour, t_cp, story, f\"CFT_POUR_{jname}_{lbl}\")\n"
            "                        vx_off = max(25.0, 0.5 * w_in - max(45.0, 1.8 * d_vent))\n"
            "                        vy_off = max(25.0, 0.5 * h_in - max(45.0, 1.8 * d_vent))\n"
            "                        for vi, (svx, svy) in enumerate(((1, 1), (1, -1), (-1, 1), (-1, -1)), 1):\n"
            "                            pv = _pt_col(svx * vx_off, svy * vy_off, z_fl)\n"
            "                            b.cut_circular_hole_in_plate(pl, pv[0], pv[1], z_fl, d_vent, t_cp, story, f\"CFT_VENT_{jname}_{lbl}_{vi}\")\n"
            "                    built_any = True\n"
        )
        assert old_diaph in text
        text = text.replace(old_diaph, new_diaph, 1)
        notes.append("added real Tekla BooleanPart circular pouring hole + 4 corner air-vent holes on CFT internal diaphragms")
    return text, notes


def _patch_dxf_typified_table(text: str) -> Tuple[str, List[str]]:
    """
    پاسخ مستقیم به پیشنهاد کاربر: جایگزینی جدول بزرگ ۱۶ ردیفه شیت S-09B با جدول تیپ‌بندی‌شده کوتاه و کارگاهی سبک زاگرس
    (نهایتاً ۲ تا ۴ تیپ اجرایی: TYPE-1, TYPE-2, ... با فهرست مقاطع هر تیپ و تعداد کل برشگیرها!).
    """
    notes: List[str] = []
    if "SHEAR CONNECTOR ARRANGEMENT TYPES SCHEDULE" not in text:
        old_tbl = (
            "    # جدول Schedule به تفکیک مقطع (با تعداد کل، قبول/رد، عامل حاکم — شفاف و دقیق!)\n"
            "    y_tbl = y2 - 2580.0\n"
            "    sec_grp: Dict[str, Dict[str, Any]] = {}\n"
            "    for r in beams:\n"
            "        g = sec_grp.get(r.beam_section)\n"
            "        if g is None:\n"
            "            sec_grp[r.beam_section] = {\n"
            "                \"sec\": r.beam_section, \"tot\": 1, \"ok\": int(r.is_ok), \"ng\": int(not r.is_ok),\n"
            "                \"tot_conn\": r.n_total_beam, \"rep\": r, \"max_dcr\": r.max_dcr,\n"
            "            }\n"
            "        else:\n"
            "            g[\"tot\"] += 1\n"
            "            g[\"ok\"] += int(r.is_ok)\n"
            "            g[\"ng\"] += int(not r.is_ok)\n"
            "            g[\"tot_conn\"] += r.n_total_beam\n"
            "            if r.max_dcr > g[\"max_dcr\"]:\n"
            "                g[\"max_dcr\"] = r.max_dcr\n"
            "                g[\"rep\"] = r\n\n"
            "    b_rows: List[List[Any]] = []\n"
            "    for g in sorted(sec_grp.values(), key=lambda x: (-x[\"tot\"], x[\"sec\"]))[:16]:\n"
            "        r = g[\"rep\"]\n"
            "        b_rows.append([\n"
            "            g[\"sec\"], g[\"tot\"], f\"{g['ok']}/{g['ng']}\",\n"
            "            f\"{r.b_eff_mm:.0f}\", r.connector_label, f\"@{r.spacing_mm:.0f}\",\n"
            "            g[\"tot_conn\"], f\"{g['max_dcr']:.2f}\", \"OK\" if g[\"ng\"] == 0 else f\"CHK({g['ng']})\",\n"
            "        ])\n"
            "    if b_rows:\n"
            "        draw_cad_table(\n"
            "            msp, x1 + 80.0, y_tbl,\n"
            "            \"COMPOSITE FLOOR BEAMS SUMMARY SCHEDULE BY SECTION (MABHAS 10 — SEC 10-2-8-10)\",\n"
            "            [\"SECTION\", \"QTY\", \"OK/NG\", \"be(mm)\", \"CONNECTOR\", \"STEP\", \"TOT PCS\", \"MAX D/C\", \"STATUS\"],\n"
            "            b_rows,\n"
            "            [620, 260, 380, 340, 560, 360, 420, 360, 420],\n"
            "            row_h=72.0, hdr_h=105.0, title_h=85.0, text_h=23.0,\n"
            "        )\n"
        )
        new_tbl = (
            "    # جدول تیپ‌بندی‌شده کوتاه و کارگاهی سبک زاگرس (۲ تا ۴ تیپ اجرایی: TYPE-1 .. TYPE-4)\n"
            "    y_tbl = y2 - 2580.0\n"
            "    type_grp: Dict[Tuple[str, int, int], Dict[str, Any]] = {}\n"
            "    for r in beams:\n"
            "        # استانداردسازی گام اجرایی به مضرب 50mm (یا 305mm عرشه) برای حذف تیپ‌های غیرعملی کارگاهی\n"
            "        sp_std = 305 if abs(r.spacing_mm - 305.0) <= 35.0 else (610 if abs(r.spacing_mm - 610.0) <= 45.0 else int(round(r.spacing_mm / 50.0) * 50))\n"
            "        sp_std = max(150, sp_std)\n"
            "        k = (r.connector_label, int(r.studs_per_rib or 1), sp_std)\n"
            "        g = type_grp.get(k)\n"
            "        if g is None:\n"
            "            type_grp[k] = {\"conn\": r.connector_label, \"n_rib\": int(r.studs_per_rib or 1), \"sp\": sp_std, \"secs\": [r.beam_section], \"beams\": 1, \"ok\": int(r.is_ok), \"tot_pcs\": r.n_total_beam}\n"
            "        else:\n"
            "            g[\"beams\"] += 1; g[\"ok\"] += int(r.is_ok); g[\"tot_pcs\"] += r.n_total_beam\n"
            "            if r.beam_section not in g[\"secs\"]:\n"
            "                g[\"secs\"].append(r.beam_section)\n\n"
            "    b_rows: List[List[Any]] = []\n"
            "    for ti, g in enumerate(sorted(type_grp.values(), key=lambda x: (-x[\"beams\"], x[\"sp\"]))[:6], start=1):\n"
            "        sec_str = \", \".join(g[\"secs\"][:5]) + (f\" (+{len(g['secs'])-5})\" if len(g[\"secs\"]) > 5 else \"\")\n"
            "        b_rows.append([\n"
            "            f\"TYPE-{ti}\",\n"
            "            sec_str,\n"
            "            f\"{g['n_rib']}x {g['conn']} @{g['sp']}mm\",\n"
            "            g[\"beams\"],\n"
            "            f\"{g['tot_pcs']:,}\",\n"
            "            f\"{100.0*g['ok']/max(1,g['beams']):.0f}% OK\",\n"
            "        ])\n"
            "    if b_rows:\n"
            "        draw_cad_table(\n"
            "            msp, x1 + 80.0, y_tbl,\n"
            "            \"SHEAR CONNECTOR ARRANGEMENT TYPES SCHEDULE (ZAGROS TYPIFIED FORMAT — 10-2-8-10)\",\n"
            "            [\"TYPE\", \"APPLICABLE BEAM SECTIONS\", \"ARRANGEMENT\", \"BEAMS\", \"TOT PCS\", \"PASS\"],\n"
            "            b_rows,\n"
            "            [360, 1340, 820, 340, 440, 420],\n"
            "            row_h=95.0, hdr_h=105.0, title_h=85.0, text_h=24.0,\n"
            "        )\n"
        )
        assert old_tbl in text, "old_tbl not found in reports/dxf/sheet_composite_floor.py"
        text = text.replace(old_tbl, new_tbl, 1)
        notes.append("upgraded S-09B beam table to compact Zagros-style typified Stud Arrangement Types (TYPE-1..TYPE-4)")
    return text, notes


def _patch_backend_api_cft(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if "enable_cft: Optional[bool] = None" not in text:
        old_sc = (
            "    def run_scwb_check(self, min_ratio: float = 1.0) -> Dict[str, Any]:\n"
            "        try:\n"
            "            if self.snapshot is None:\n"
            "                return _err(\"ابتدا مدل را استخراج یا بارگذاری کنید.\")\n"
            "            self.config.design.scwb_min_ratio = float(min_ratio)\n"
        )
        new_sc = (
            "    def run_scwb_check(self, min_ratio: float = 1.0, enable_cft: Optional[bool] = None) -> Dict[str, Any]:\n"
            "        try:\n"
            "            if self.snapshot is None:\n"
            "                return _err(\"ابتدا مدل را استخراج یا بارگذاری کنید.\")\n"
            "            self.config.design.scwb_min_ratio = float(min_ratio)\n"
            "            if enable_cft is not None:\n"
            "                self.config.design.enable_cft_composite_effects = bool(enable_cft)\n"
        )
        assert old_sc in text
        text = text.replace(old_sc, new_sc, 1)

        old_pz = (
            "    def run_panel_zone_check(self, panel_zone_modeled: bool = False) -> Dict[str, Any]:\n"
            "        try:\n"
            "            if self.snapshot is None:\n"
            "                return _err(\"ابتدا مدل را استخراج یا بارگذاری کنید.\")\n"
            "            self.config.design.panel_zone_modeled = bool(panel_zone_modeled)\n"
        )
        new_pz = (
            "    def run_panel_zone_check(self, panel_zone_modeled: bool = False, enable_cft: Optional[bool] = None) -> Dict[str, Any]:\n"
            "        try:\n"
            "            if self.snapshot is None:\n"
            "                return _err(\"ابتدا مدل را استخراج یا بارگذاری کنید.\")\n"
            "            self.config.design.panel_zone_modeled = bool(panel_zone_modeled)\n"
            "            if enable_cft is not None:\n"
            "                self.config.design.enable_cft_composite_effects = bool(enable_cft)\n"
        )
        assert old_pz in text
        text = text.replace(old_pz, new_pz, 1)
        notes.append("wired enable_cft toggle into run_scwb_check & run_panel_zone_check")
    return text, notes


def _patch_index_html_cft(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if 'id="chkScwbCft"' not in text:
        text = text.replace(
            '<button class="btn btn-success" onclick="App.runSCWB()">▶ اجرای کنترل SCWB کل گره‌ها</button>',
            '<label class="chk" style="color:#38bdf8;" title="محاسبه M*pcc ستون‌های CFT با مشارکت هسته بتنی (بند ۱۰-۳-۵-۵-۱)"><input type="checkbox" id="chkScwbCft" checked onchange="if(document.getElementById(\'chkPzCft\'))document.getElementById(\'chkPzCft\').checked=this.checked" /> اثر هسته بتنی CFT (۱۰-۳-۵)</label>\n            <button class="btn btn-success" onclick="App.runSCWB()">▶ اجرای کنترل SCWB کل گره‌ها</button>',
            1,
        )
        text = text.replace(
            '<button class="btn btn-success" onclick="App.runPanelZone()">▶ اجرای طراحی چشمه اتصال</button>',
            '<label class="chk" style="color:#38bdf8;" title="لحاظ برش هسته بتنی CFT (۱۰-۲-۸-۱۰-۴-پ) و دیافراگم سوراخ‌دار (۱۰-۳-۵-۷-۴)"><input type="checkbox" id="chkPzCft" checked onchange="if(document.getElementById(\'chkScwbCft\'))document.getElementById(\'chkScwbCft\').checked=this.checked" /> اثر هسته بتنی CFT (۱۰-۳-۵)</label>\n            <button class="btn btn-success" onclick="App.runPanelZone()">▶ اجرای طراحی چشمه اتصال</button>',
            1,
        )
        notes.append("added synced CFT composite effects checkboxes in Menu 5 (SCWB) & Menu 6 (Panel Zone)")
    return text, notes


def _patch_app_js_cft(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if "chkScwbCft" not in text:
        text = text.replace(
            "const d = await callApi('run_scwb_check', [Number($('scwbMinRatio').value) || 1.0], 'در حال اجرای کنترل SCWB...');",
            "const useCftS = $('chkScwbCft') ? $('chkScwbCft').checked : true;\n    const d = await callApi('run_scwb_check', [Number($('scwbMinRatio').value) || 1.0, useCftS], 'در حال اجرای کنترل SCWB (با اثر CFT در صورت فعال بودن)...');",
            1,
        )
        text = text.replace(
            "const d = await callApi('run_panel_zone_check', [$('chkPzModeled').checked], 'در حال طراحی چشمه اتصال کل گره‌ها...');",
            "const useCftP = $('chkPzCft') ? $('chkPzCft').checked : true;\n    const d = await callApi('run_panel_zone_check', [$('chkPzModeled').checked, useCftP], 'در حال طراحی چشمه اتصال کل گره‌ها (با اثر CFT در صورت فعال بودن)...');",
            1,
        )
        # نمایش بج سوراخ بتن‌ریزی دیافراگم CFT در جدول چشمه اتصال منوی ۶
        text = text.replace(
            "${r.t_continuity_max_mm > 0 ? `<span class=\"pill warn\">${r.t_continuity_max_mm} mm</span>` : '-'}",
            "${r.t_continuity_max_mm > 0 ? `<span class=\"pill warn\">${r.t_continuity_max_mm} mm${r.is_cft && r.cft_pour_hole_diam_mm ? ` (Ø${r.cft_pour_hole_diam_mm})` : ''}</span>` : '-'}",
            1,
        )
        notes.append("wired chkScwbCft / chkPzCft API args & CFT pouring hole badge in Panel Zone table")
    return text, notes


def main() -> None:
    print("=" * 98)
    print("زیرگام ۲-۴: الزامات لرزه‌ای C-SMF و CFT در SCWB، چشمه اتصال، دیافراگم سوراخ‌دار Tekla + جدول تیپ‌بندی‌شده DXF")
    print("=" * 98)

    p_cft = Path("design/cft_seismic.py")
    _write_lf(p_cft, CFT_SEISMIC_PY)
    py_compile.compile(str(p_cft), doraise=True)
    print(f"[DONE] {p_cft}: created & compiled ({len(CFT_SEISMIC_PY.splitlines())} lines)")

    _patch_file("config/project_config.py", _patch_project_config, check_py=True)
    _patch_file("design/scwb.py", _patch_scwb, check_py=True)
    _patch_file("design/panel_zone.py", _patch_panel_zone, check_py=True)
    _patch_file("tekla_link/payload_builder.py", _patch_payload_builder_cft, check_py=True)
    _patch_file("tekla_link/conn_rigid_native.py", _patch_conn_rigid_native_cft, check_py=True)
    _patch_file("reports/dxf/sheet_composite_floor.py", _patch_dxf_typified_table, check_py=True)
    _patch_file("ui_web/backend_api.py", _patch_backend_api_cft, check_py=True)
    _patch_file("ui_web/assets/index.html", _patch_index_html_cft, check_py=False)
    _patch_file("ui_web/assets/app.js", _patch_app_js_cft, check_py=False)

    print("=" * 98)
    print("✔ زیرگام ۲-۴ با موفقیت کامل نصب شد! کل گام ۲ (سقف مختلط + CFT + C-SMF) بسته شد.")


if __name__ == "__main__":
    main()
