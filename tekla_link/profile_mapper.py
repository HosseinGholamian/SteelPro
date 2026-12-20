# -*- coding: utf-8 -*-
"""
tekla_link/profile_mapper.py
تبدیل دقیق مقاطع ایرانی / ETABS (SectionGeometry) به رشته‌های پروفیل بومی و پارامتریک Tekla Structures:
  - مقاطع نورد استاندارد اروپا/خاورمیانه: IPE140..600، HEB/IPB، HEA/IPBL، HEM، UPN/UNP، L
  - تیرورق‌های ساخته‌شده (PG100-3, J60-1, J50-1, ...): پروفیل پارامتریک جهانی Tekla -> HI{d}-{tw}-{tf}*{bf}
  - ستون‌ها و تیرهای باکس/قوطی (BOX, CFT, JB): پروفیل پارامتریک جهانی -> RHS{d}*{bf}*{t} (یا B_BUILT{d}*{bf}*{tw}*{tf})
  - لوله‌های فولادی (PIPE): پروفیل پارامتریک جهانی -> PD{d}*{t}
  - مقاطع صلیبی (CRS): تفکیک به ۲ مقطع عمودبرهم (زاویه 0° و 90°) با جوش کارگاهی برای ساخت بومی در همه نسخه‌های Tekla
  - نگاشت رده فولاد ایرانی به کاتالوگ استاندارد Tekla (ST37 -> S235JR، ST52 -> S355JR، بتن -> C25/30)
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

from core.models import SectionGeometry


_STD_IPE_DEPTHS = {80, 100, 120, 140, 160, 180, 200, 220, 240, 270, 300, 330, 360, 400, 450, 500, 550, 600}
_STD_HE_DEPTHS = {100, 120, 140, 160, 180, 200, 220, 240, 260, 280, 300, 320, 340, 360, 400, 450, 500, 550, 600}
_STD_UPN_DEPTHS = {80, 100, 120, 140, 160, 180, 200, 220, 240, 260, 280, 300}


@dataclass
class TeklaProfileSpec:
    profile_string: str
    material_string: str
    part_class: str
    is_cruciform: bool = False
    cross_profile_string: str = ""
    original_name: str = ""


def _fmt_mm(v: float) -> str:
    rv = round(float(v), 1)
    if abs(rv - round(rv)) < 1e-4:
        return str(int(round(rv)))
    return f"{rv:.1f}".rstrip("0").rstrip(".")


def map_steel_grade_to_tekla(mat_name: str, sec_name: str = "", fy_mpa: float = 240.0) -> str:
    mu = (mat_name or "").upper()
    su = (sec_name or "").upper()
    if (mu.startswith("C") and fy_mpa < 100.0) or "CONC" in mu:
        return "C25/30"
    if ("52" in mu) or ("52" in su) or ("355" in mu) or (fy_mpa >= 310.0):
        return "S355JR"
    if ("44" in mu) or ("275" in mu) or (265.0 <= fy_mpa < 310.0):
        return "S275JR"
    return "S235JR"


def map_role_to_tekla_class(role: str, is_st52: bool = False) -> str:
    r = role.upper()
    if r == "COLUMN":
        return "3" if is_st52 else "2"
    if r == "INCLINED_COLUMN":
        return "13"
    if r == "BEAM_RIGID":
        return "4"
    if r == "BEAM_SIMPLE":
        return "7"
    if r == "BRACE":
        return "6"
    if r == "PLATE":
        return "5"
    if r == "CAP_PLATE":
        return "9"
    return "1"


def map_section_to_tekla_profile(
    sec: Optional[SectionGeometry],
    fallback_name: str = "IPE200",
    mat_name: str = "ST37",
    fy_mpa: float = 240.0,
    role: str = "BEAM_RIGID",
) -> TeklaProfileSpec:
    nm = (sec.name if sec else "") or fallback_name
    nu = nm.upper().strip()
    tek_mat = map_steel_grade_to_tekla(mat_name, nm, fy_mpa)
    is_st52 = (tek_mat == "S355JR")
    cls_str = map_role_to_tekla_class(role, is_st52=is_st52)

    if sec is None or not sec.is_valid_geometry:
        return TeklaProfileSpec(profile_string="IPE200", material_string=tek_mat, part_class=cls_str, original_name=nm)

    d = max(40.0, round(sec.d * 1000.0, 1))
    bf = max(30.0, round((sec.bf if sec.bf > 0 else sec.d) * 1000.0, 1))
    tw = max(3.0, round((sec.tw if sec.tw > 0 else max(0.006, sec.d * 0.04)) * 1000.0, 1))
    tf = max(4.0, round((sec.tf if sec.tf > 0 else tw / 1000.0) * 1000.0, 1))
    fam = (sec.shape_family or "I").upper()

    if fam in ("CRS", "CRS_ASYM") or nu.startswith("CRS"):
        p1 = f"HI{_fmt_mm(d)}-{_fmt_mm(tw)}-{_fmt_mm(tf)}*{_fmt_mm(bf)}"
        d2 = round(sec.d2 * 1000.0, 1) if getattr(sec, "d2", 0.0) > 0.05 else d
        bf2 = round(sec.bf2 * 1000.0, 1) if getattr(sec, "bf2", 0.0) > 0.04 else bf
        tf2 = round(sec.tf2 * 1000.0, 1) if getattr(sec, "tf2", 0.0) > 0.003 else tf
        tw2 = round(sec.tw2 * 1000.0, 1) if getattr(sec, "tw2", 0.0) > 0.003 else tw
        p2 = f"HI{_fmt_mm(d2)}-{_fmt_mm(tw2)}-{_fmt_mm(tf2)}*{_fmt_mm(bf2)}"
        return TeklaProfileSpec(
            profile_string=p1, material_string=tek_mat, part_class=cls_str,
            is_cruciform=True, cross_profile_string=p2, original_name=nm,
        )

    if fam == "BOX" or nu.startswith(("BOX", "CFT", "JB", "HSS")):
        if abs(tf - tw) >= 1.5:
            prof = f"B_BUILT{_fmt_mm(d)}*{_fmt_mm(bf)}*{_fmt_mm(tw)}*{_fmt_mm(tf)}"
        else:
            t_eq = max(tw, tf)
            prof = f"RHS{_fmt_mm(d)}*{_fmt_mm(bf)}*{_fmt_mm(t_eq)}"
        return TeklaProfileSpec(profile_string=prof, material_string=tek_mat, part_class=cls_str, original_name=nm)

    if fam == "PIPE" or nu.startswith(("PIPE", "TUBE", "CHS")):
        prof = f"PD{_fmt_mm(d)}*{_fmt_mm(max(tw, tf))}"
        return TeklaProfileSpec(profile_string=prof, material_string=tek_mat, part_class=cls_str, original_name=nm)

    if fam == "CHANNEL" or nu.startswith(("UNP", "UPN", "UPE")):
        m_u = re.match(r"^(UNP|UPN|UPE)\s*(\d{2,3})$", nu)
        if m_u and int(m_u.group(2)) in _STD_UPN_DEPTHS:
            prefix = "UPE" if m_u.group(1) == "UPE" else "UPN"
            prof = f"{prefix}{m_u.group(2)}"
        else:
            prof = f"UU{_fmt_mm(d)}*{_fmt_mm(bf)}*{_fmt_mm(tw)}"
        return TeklaProfileSpec(profile_string=prof, material_string=tek_mat, part_class=cls_str, original_name=nm)

    if fam == "ANGLE" or re.match(r"^L\d+", nu):
        prof = f"L{_fmt_mm(d)}*{_fmt_mm(bf)}*{_fmt_mm(max(tw, tf))}"
        return TeklaProfileSpec(profile_string=prof, material_string=tek_mat, part_class=cls_str, original_name=nm)

    m_ipe = re.match(r"^IPE\s*(\d{2,3})$", nu)
    if m_ipe and int(m_ipe.group(1)) in _STD_IPE_DEPTHS:
        return TeklaProfileSpec(profile_string=f"IPE{m_ipe.group(1)}", material_string=tek_mat, part_class=cls_str, original_name=nm)

    m_he = re.match(r"^(HEB|HEA|HEM|IPB|IPBL|IPBV)\s*(\d{3})$", nu)
    if m_he and int(m_he.group(2)) in _STD_HE_DEPTHS:
        code = m_he.group(1)
        tek_code = {"IPB": "HEB", "IPBL": "HEA", "IPBV": "HEM"}.get(code, code)
        return TeklaProfileSpec(profile_string=f"{tek_code}{m_he.group(2)}", material_string=tek_mat, part_class=cls_str, original_name=nm)

    if fam == "RECT" or tek_mat.startswith("C"):
        prof = f"{_fmt_mm(d)}*{_fmt_mm(bf)}"
        return TeklaProfileSpec(profile_string=prof, material_string=tek_mat, part_class=cls_str, original_name=nm)

    prof = f"HI{_fmt_mm(d)}-{_fmt_mm(tw)}-{_fmt_mm(tf)}*{_fmt_mm(bf)}"
    return TeklaProfileSpec(profile_string=prof, material_string=tek_mat, part_class=cls_str, original_name=nm)
