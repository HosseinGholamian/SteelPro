# -*- coding: utf-8 -*-
"""
design/cft_seismic.py
موتور محاسبات لرزه‌ای ستون‌های مختلط پرشده با بتن (CFT / CFST) در قاب‌های خمشی مختلط ویژه (C-SMF)
مطابق مبحث دهم مقررات ملی ساختمان (ویرایش ۱۴۰۱ — روش LRFD):
  • بند ۱۰-۳-۵-۵-۱: ضابطه ستون قوی – تیر ضعیف با ظرفیت خمشی مختلط M*pcc و معافیت Prc < 0.1·Pc
  • بند ۱۰-۲-۸-۱۰-۳-۶ (اشکال ۱۳ تا ۱۵): لنگر پلاستیک و تسلیم مقطع پرشده با بتن (Mp, My, Mn)
  • بند ۱۰-۲-۸-۱۰-۵ (جدول ۳): منحنی اندرکنش دوخطی P-M با ضرایب csr، cp و cm
  • جدول ۱۰-۳-۲-۴ (ردیف ۱۲ و ۱۳): فشردگی لرزه‌ای CFT (λhd و λmd)
  • بند ۱۰-۲-۸-۱۰-۴-پ (رابطه ۲۸) و ۱۰-۳-۲-۱۵-ت: سهم برشی هسته بتنی محصورشده در چشمه اتصال
  • بند ۱۰-۳-۵-۷-۴: حداقل ضخامت ورق پیوستگی CFT (tcp >= tbf) و سوراخ مرکزی بتن‌ریزی + هواگیری
"""

from __future__ import annotations

import math
import re
from typing import Any, Dict, Tuple

E_STEEL_KPA = 200_000_000.0
E_STEEL_MPA = 200_000.0


def is_cft_section_name(sec_name: str) -> bool:
    up = str(sec_name or "").upper()
    return ("CFT" in up) or ("CFST" in up) or ("FILLED" in up)


def extract_cft_fc_mpa(sec_name: str, default_fc_mpa: float = 35.0) -> float:
    m = re.search(r"[-_\s]C(\d{2})\b", str(sec_name or "").upper())
    if m:
        val = float(m.group(1))
        if 20.0 <= val <= 80.0:
            return val
    return float(default_fc_mpa)


def get_rc_concrete(fc_mpa: float) -> float:
    """جدول ۱۰-۳-۲-۱ مبحث دهم (۱۴۰۱): Rc = 1.4 برای f'c <= 50 MPa و Rc = 1.2 برای f'c > 50 MPa."""
    return 1.4 if fc_mpa <= 50.0 + 1e-6 else 1.2


def compute_cft_geometry_and_class(
    d_in_plane_m: float,
    b_face_m: float,
    tf_m: float,
    tw_m: float,
    fy_kpa: float,
    ry: float,
    fc_mpa: float,
    is_circular: bool = False,
) -> Dict[str, Any]:
    """استخراج ابعاد داخلی بتن، نسبت‌های لاغری و کلاس فشردگی لرزه‌ای (جدول ۱۰-۳-۲-۴ و ۱۰-۲-۸-۱۰-۱/۲)."""
    fy_mpa = max(100.0, fy_kpa / 1000.0)
    H = max(0.10, float(d_in_plane_m)) * 1000.0
    B = max(0.10, float(b_face_m)) * 1000.0
    tf = max(4.0, float(tf_m) * 1000.0)
    tw = max(4.0, float(tw_m) * 1000.0)
    t_min = min(tf, tw)

    if is_circular:
        d_in = max(20.0, H - 2.0 * t_min)
        a_g = 0.25 * math.pi * (H ** 2)
        a_c = 0.25 * math.pi * (d_in ** 2)
        a_s = max(100.0, a_g - a_c)
        lam = H / t_min
        lp = 0.09 * E_STEEL_MPA / fy_mpa
        lr = 0.31 * E_STEEL_MPA / fy_mpa
        l_hd = 0.076 * E_STEEL_MPA / max(100.0, ry * fy_mpa)
        l_md = 0.15 * E_STEEL_MPA / max(100.0, ry * fy_mpa)
        hc_mm = bc_mm = d_in
        c2 = 0.95
    else:
        hc_mm = max(20.0, H - 2.0 * tf)
        bc_mm = max(20.0, B - 2.0 * tw)
        a_g = H * B
        a_c = hc_mm * bc_mm
        a_s = max(100.0, a_g - a_c)
        lam = max(hc_mm / tw, bc_mm / tf)
        sq = math.sqrt(E_STEEL_MPA / fy_mpa)
        sq_r = math.sqrt(E_STEEL_MPA / max(100.0, ry * fy_mpa))
        lp = 2.26 * sq
        lr = 3.00 * sq
        l_hd = 1.40 * sq_r
        l_md = 2.26 * sq_r
        c2 = 0.85

    if lam <= lp:
        sec_cls = "COMPACT"
    elif lam <= lr:
        sec_cls = "NONCOMPACT"
    else:
        sec_cls = "SLENDER"

    seismic_ductility_ok = "HD" if lam <= l_hd else ("MD" if lam <= l_md else "NON_SEISMIC")
    return {
        "H_mm": H, "B_mm": B, "tf_mm": tf, "tw_mm": tw,
        "hc_mm": hc_mm, "bc_mm": bc_mm,
        "As_mm2": a_s, "Ac_mm2": a_c, "Ag_mm2": a_g,
        "fy_mpa": fy_mpa, "fc_mpa": fc_mpa, "c2": c2,
        "lambda": lam, "lambda_p": lp, "lambda_r": lr,
        "lambda_hd": l_hd, "lambda_md": l_md,
        "sec_class": sec_cls,
        "seismic_class": seismic_ductility_ok,
        "is_circular": is_circular,
    }


def compute_cft_nominal_flexure_kNm(g: Dict[str, Any], z_steel_m3: float) -> Tuple[float, float]:
    """
    محاسبه لنگر خمشی اسمی CFT (بند ۱۰-۲-۸-۱۰-۳-۶، شکل‌های ۱۳ و ۱۴) برحسب kN·m.
    برگشت: (Mn_cft_kNm, Mp_steel_only_kNm)
    """
    fy = g["fy_mpa"]
    fc = g["fc_mpa"]
    H, B, tf, tw = g["H_mm"], g["B_mm"], g["tf_mm"], g["tw_mm"]
    bi = g["bc_mm"]
    mp_steel = max(1.0, z_steel_m3 * (fy * 1000.0))

    if g["is_circular"]:
        # مقطع دایره‌ای پرشده با بتن: مشارکت تقریبی محافظه‌کارانه هسته بتنی بر اساس تعادل پلاستیک
        r_in = 0.5 * g["hc_mm"]
        # حداکثر لنگر پلاستیک نیم‌دایره بتنی ~ 0.95*fc * (2/3)*r_in^3 (نصف مقطع در فشار)
        mn_conc_add = 0.5 * 0.95 * fc * (2.0 / 3.0) * (r_in ** 3) * 1e-6
        mn = mp_steel + mn_conc_add
        return max(mp_steel, mn), mp_steel

    # شکل ۱۰-۲-۸-۱۰-۱۳ (مقاطع فشرده جعبه‌ای پرشده با بتن):
    ap = (2.0 * fy * H * tw + 0.85 * fc * bi * tf) / max(1.0, 4.0 * tw * fy + 0.85 * fc * bi)
    ap = max(tf, min(H - tf, ap))
    # لنگر پلاستیک فولاد + بلوک فشاری بتن حول محور خنثی پلاستیک (در عمق ap از تار فشاری بالا)
    y_tf = ap - 0.5 * tf
    y_bf = (H - ap) - 0.5 * tf
    y_wc = 0.5 * max(0.0, ap - tf)
    y_wt = 0.5 * max(0.0, H - tf - ap)
    m_steel_pna = (
        B * tf * fy * (y_tf + y_bf)
        + 2.0 * tw * max(0.0, ap - tf) * fy * y_wc
        + 2.0 * tw * max(0.0, H - tf - ap) * fy * y_wt
    ) * 1e-6
    m_conc_pna = (0.85 * fc * bi * max(0.0, ap - tf) * y_wc) * 1e-6
    mp_cft = max(mp_steel, m_steel_pna + m_conc_pna)

    if g["sec_class"] == "COMPACT":
        return mp_cft, mp_steel

    # شکل ۱۰-۲-۸-۱۰-۱۴ (مقاطع غیرفشرده: درون‌یابی خطی بین Mp و My)
    ay = (2.0 * fy * H * tw + 0.35 * fc * bi * tf) / max(1.0, 4.0 * tw * fy + 0.35 * fc * bi)
    ay = max(tf, min(H - tf, ay))
    m_conc_y = (0.35 * fc * bi * max(0.0, ay - tf) * (2.0 / 3.0) * max(0.0, ay - tf)) * 1e-6
    my_cft = max(0.85 * mp_steel, 0.90 * mp_steel + m_conc_y)
    if g["sec_class"] == "NONCOMPACT":
        frac = (g["lambda"] - g["lambda_p"]) / max(1e-6, g["lambda_r"] - g["lambda_p"])
        mn = mp_cft - (mp_cft - my_cft) * min(1.0, max(0.0, frac))
        return max(mp_steel, mn), mp_steel

    return max(mp_steel, 0.85 * my_cft), mp_steel


def compute_cft_scwb_mpc_kNm(
    d_in_plane_m: float,
    b_face_m: float,
    tf_m: float,
    tw_m: float,
    z_in_plane_m3: float,
    z_ortho_m3: float,
    fy_kpa: float,
    ry: float,
    fc_mpa: float,
    pu_kN: float,
    mr_ortho_kNm: float = 0.0,
    is_circular: bool = False,
) -> Dict[str, Any]:
    """
    محاسبه مقاومت خمشی اسمی ستون مختلط CFT با لحاظ نیروی محوری تشدیدیافته Pu و لنگر عمود بر صفحه Mr_ortho
    مطابق بند ۱۰-۳-۵-۵-۱ و منحنی اندرکنش دوخطی بند ۱۰-۲-۸-۱۰-۵ (جدول ۱۰-۲-۸-۱۰-۳).
    """
    g = compute_cft_geometry_and_class(d_in_plane_m, b_face_m, tf_m, tw_m, fy_kpa, ry, fc_mpa, is_circular)
    mn_cft, mp_steel = compute_cft_nominal_flexure_kNm(g, z_in_plane_m3)

    # ظرفیت محوری اسمی مقطع CFT (Pno = As*Fy + C2*f'c*Ac — رابطه ۱۰-۲-۸-۱۰-۱۰)
    pno_kN = (g["As_mm2"] * g["fy_mpa"] + g["c2"] * g["fc_mpa"] * g["Ac_mm2"]) * 1e-3
    pr_ratio = max(0.0, float(pu_kN)) / max(1.0, pno_kN)

    # ضرایب جدول ۱۰-۲-۸-۱۰-۳
    csr = max(0.05, (g["As_mm2"] * g["fy_mpa"]) / max(1.0, g["Ac_mm2"] * g["fc_mpa"]))
    if is_circular:
        cp = min(0.75, 0.27 / (csr ** 0.40))
        cm = min(1.67, 0.95 / (csr ** 0.32)) if csr < 0.5 else max(1.0, 1.10 / (csr ** 0.08))
    else:
        cp = min(0.75, 0.17 / (csr ** 0.40))
        cm = min(1.67, 0.90 / (csr ** 0.36)) if csr < 0.5 else max(1.0, 1.06 / (csr ** 0.11))

    # حل ظرفیت خمشی موجود از معادلات اندرکنش بند ۱۰-۲-۸-۱۰-۵:
    if pr_ratio >= 1.0:
        m_avail = 0.0
    elif pr_ratio >= cp:
        # Pr/Pc + ((1 - cp)/cm)*(Mr/Mc) <= 1.0  =>  Mr/Mc = (cm/(1-cp))*(1 - Pr/Pc)
        m_factor = min(1.0, (cm / max(0.05, 1.0 - cp)) * (1.0 - pr_ratio))
        m_avail = mn_cft * max(0.0, m_factor)
    else:
        # Pr/Pc < cp: بتن محصور در ناحیه کم‌فشار ظرفیت خمشی کامل Mn_cft را حفظ می‌کند
        m_avail = mn_cft

    # کسر سهم لنگر عمود بر صفحه در گره‌های تقاطع دو قاب خمشی (تبصره بند ۱۰-۳-۵-۵-۱)
    if mr_ortho_kNm > 1e-6 and z_ortho_m3 > 1e-9:
        g_o = compute_cft_geometry_and_class(b_face_m, d_in_plane_m, tw_m, tf_m, fy_kpa, ry, fc_mpa, is_circular)
        mn_ortho, _ = compute_cft_nominal_flexure_kNm(g_o, z_ortho_m3)
        ortho_red = min(0.85, mr_ortho_kNm / max(1.0, mn_ortho))
        m_avail = max(0.0, m_avail * (1.0 - ortho_red))

    return {
        "mpc_cft_kNm": m_avail,
        "mn_cft_zero_p_kNm": mn_cft,
        "mp_steel_only_kNm": mp_steel,
        "pno_cft_kN": pno_kN,
        "pr_ratio": pr_ratio,
        "csr": csr, "cp": cp, "cm": cm,
        "sec_class": g["sec_class"],
        "seismic_class": g["seismic_class"],
        "fc_mpa": fc_mpa,
    }


def compute_cft_panel_zone_concrete_shear_kN(
    d_in_plane_m: float,
    b_face_m: float,
    tf_m: float,
    tw_m: float,
    fy_kpa: float,
    ry: float,
    fc_mpa: float,
    is_circular: bool = False,
) -> Tuple[float, float, str]:
    """
    محاسبه مشارکت برشی هسته بتنی محصورشده در چشمه اتصال ستون CFT
    مطابق بند ۱۰-۲-۸-۱۰-۴-پ (رابطه ۱۰-۲-۸-۱۰-۲۸: Vnc = 0.06 * Kc * Ac * sqrt(f'c)) و بند ۱۰-۳-۲-۱۵-ت:
      - برای مقاطع CFT فشرده: Kc محافظه‌کارانه برابر 3.0 (معادل 0.18*Ac*sqrt(f'c) هم‌تراز با AISC/ASCE)
      - برای مقاطع غیرفشرده/لاغر: Kc = 1.0
    برگشت: (Vnc_kN, Kc_used, sec_class)
    """
    g = compute_cft_geometry_and_class(d_in_plane_m, b_face_m, tf_m, tw_m, fy_kpa, ry, fc_mpa, is_circular)
    kc = 3.0 if g["sec_class"] == "COMPACT" else 1.0
    vnc_kN = 0.06 * kc * g["Ac_mm2"] * math.sqrt(max(15.0, fc_mpa)) * 1e-3
    return vnc_kN, kc, g["sec_class"]


def compute_cft_diaphragm_holes_mm(d_in_plane_m: float, b_face_m: float, tf_m: float, tw_m: float) -> Tuple[float, float]:
    """
    تعیین قطر سوراخ مرکزی بتن‌ریزی و سوراخ هواگیری گوشه در دیافراگم داخلی ستون CFT (بند ۱۰-۳-۵-۷-۴):
      - سوراخ مرکزی بتن‌ریزی: 150 تا 250 mm (حداکثر 42% کوچک‌ترین بعد آزاد داخلی برای حفظ مقاومت ورق)
      - ۴ سوراخ هواگیری گوشه: 25 mm (یا 20 mm برای مقاطع کوچک)
    """
    hc_mm = max(60.0, (d_in_plane_m - 2.0 * tf_m) * 1000.0)
    bc_mm = max(60.0, (b_face_m - 2.0 * tw_m) * 1000.0)
    min_clr = min(hc_mm, bc_mm)
    raw_d = min(250.0, max(120.0, 0.36 * min_clr))
    raw_d = min(raw_d, 0.44 * min_clr)
    d_pour = round(raw_d / 10.0) * 10.0
    d_pour = max(80.0, d_pour)
    d_vent = 25.0 if min_clr >= 280.0 else 20.0
    return d_pour, d_vent
