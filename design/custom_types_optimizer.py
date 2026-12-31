# -*- coding: utf-8 -*-
"""
design/custom_types_optimizer.py
فاز ۹-۱:
  ۱) برآورد وزن لحظه‌ای و مقایسه اقتصادی (Steel Weight & Economic Estimator) برای کل ۸ خانواده تیپ دستی:
     - محاسبه وزن واحد هر اتصال (ورق‌ها + نبشی/سپری + سخت‌کننده + پیچ/میل‌مهار) و وزن کل تیپ (kg / ton)
     - گزارش دقیق تغییرات وزن (Δkg و Δ%) پیش و پس از اصلاح خودکار یا ویرایش دستی
  ۲) موتور ⚡ Auto-Fix NG (اصلاح حداقلی پارامتر بحرانی تیپ‌های NG بدون دست‌کاری سایر ابعاد مصوب کاربر):
     - شناسایی دقیق کنترل(های) مردود عضو بحرانی در هر یک از ۸ خانواده
     - ارتقای گام‌به‌گام و حداقلیِ صرفاً پارامتر مرتبط با کنترل حاکم (ضخامت ورق، بعد/طول جوش، قطر/تعداد پیچ،
       ابعاد کف‌ستون یا سخت‌کننده) با حفظ ۱۰۰٪ سایر پارامترهای مصوب کاربر
     - پذیرش صرفاً گام‌هایی که D/C یا تعداد اعضای NG را بهبود دهند + ثبت گزارش دقیق تغییرات
"""

from __future__ import annotations

import copy
import math
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

from config.project_config import DesignParameters
from core.custom_types import CUSTOM_TYPE_CATEGORIES, CustomTypeRegistry, CustomTypeSpec
from core.models import StructuralModelSnapshot

RHO_STEEL = 7850.0  # kg/m^3

STD_PLATE_THK: Tuple[float, ...] = (
    6.0, 8.0, 10.0, 12.0, 15.0, 18.0, 20.0, 22.0, 25.0, 30.0, 35.0, 40.0, 45.0, 50.0, 60.0, 70.0, 80.0
)
STD_WELD_AW: Tuple[float, ...] = (5.0, 6.0, 7.0, 8.0, 10.0, 12.0, 14.0, 16.0, 18.0, 20.0)
STD_BOLTS: Tuple[str, ...] = ("M16", "M20", "M22", "M24", "M27", "M30", "M36")
STD_ANCHOR_D: Tuple[float, ...] = (20.0, 22.0, 24.0, 27.0, 30.0, 36.0, 42.0, 48.0)
STD_ANGLES: Tuple[str, ...] = ("L70x7", "L80x8", "L90x9", "L100x10", "L120x12", "L140x14")
STD_SHEAR_KEYS: Tuple[str, ...] = ("IPE180", "IPE200", "IPE220", "IPE240", "IPE270", "IPE300", "HEB200", "HEB240", "HEB300")

_BOLT_UNIT_KG: Dict[str, float] = {
    "M16": 0.22,
    "M20": 0.36,
    "M22": 0.46,
    "M24": 0.58,
    "M27": 0.78,
    "M30": 1.05,
    "M36": 1.65,
}

_PARAM_LABELS_FA: Dict[str, str] = {
    "B_mm": "عرض کف‌ستون B",
    "D_mm": "طول کف‌ستون D",
    "tp_mm": "ضخامت ورق",
    "anchor_diam_mm": "قطر میل‌مهار",
    "anchor_grade": "رده میل‌مهار",
    "anchor_embed_mm": "طول دفن میل‌مهار",
    "has_shear_key": "کلید برشی",
    "shear_key_length_mm": "طول کلید برشی",
    "weld_col_to_plate_mm": "جوش پای ستون",
    "plate_steel": "گرید فولاد ورق",
    "steel_grade": "گرید فولاد ورق",
    "t_top_mm": "ضخامت ورق بال بالا",
    "t_bot_mm": "ضخامت ورق بال پایین",
    "aw_top_mm": "جوش بال بالا",
    "aw_bot_mm": "جوش بال پایین",
    "L_top_mm": "طول ورق بال بالا",
    "L_bot_mm": "طول ورق بال پایین",
    "lw_top_mm": "طول جوش بال بالا",
    "lw_bot_mm": "طول جوش بال پایین",
    "t_plate_mm": "ضخامت ورق بال BFP",
    "L_plate_mm": "طول ورق بال BFP",
    "bolt_type": "قطر پیچ",
    "bolt_name": "قطر پیچ",
    "bolt_grade": "رده پیچ",
    "bolt_rows": "ردیف پیچ بال",
    "rows_per_side": "ردیف پیچ بال در هر سمت",
    "tp_top_mm": "ضخامت ورق بال بالا",
    "tp_bottom_mm": "ضخامت ورق بال پایین",
    "web_t_mm": "ضخامت ورق/نبشی جان",
    "web_L_mm": "طول اتصال جان",
    "web_awa_mm": "جوش جان به تیر",
    "web_awb_mm": "جوش جان به ستون",
    "web_aw_mm": "جوش ورق جان",
    "web_bolt_rows": "ردیف پیچ جان",
    "web_splice_t_mm": "ضخامت ورق وصله جان",
    "col_tab_aw_mm": "جوش ورق جان به ستون",
    "t_mm": "ضخامت نبشی/ورق",
    "t_a_mm": "ضخامت نبشی",
    "t_ep_mm": "ضخامت ورق انتهایی",
    "L_mm": "طول اتصال",
    "awA_mm": "جوش A (تیر)",
    "awB_mm": "جوش B (تکیه‌گاه)",
    "aw_sup_mm": "جوش به تکیه‌گاه",
    "n_rows": "تعداد ردیف پیچ",
    "n_cols": "تعداد ستون پیچ",
    "flange_t_mm": "ضخامت ورق بال وصله",
    "flange_L_half_mm": "نیم‌طول ورق بال وصله",
    "flange_aw_mm": "جوش ورق بال وصله",
    "flange_bolt_rows": "ردیف پیچ بال وصله",
    "web_L_half_mm": "نیم‌طول ورق جان وصله",
    "electrode_grade": "الکترود جوش",
    "t_doubler_x_mm": "ضخامت ورق مضاعف X",
    "t_doubler_y_mm": "ضخامت ورق مضاعف Y",
    "t_continuity_mm": "ضخامت ورق پیوستگی/دیافراگم",
    "top_plate_thk_mm": "ضخامت ورق بال فوقانی",
    "top_plate_ext_mm": "طول همپوشانی ورق بالا",
    "aw_top_mm": "جوش ورق بالا",
    "bot_plate_thk_mm": "ضخامت ورق بال تحتانی",
    "bot_plate_ext_mm": "طول همپوشانی ورق پایین",
    "seat_thk_mm": "ضخامت ورق نشیمن",
    "stiff_thk_mm": "ضخامت سخت‌کننده نشیمن",
    "aw_stiff_mm": "جوش سخت‌کننده",
    "angle_name": "مقطع نبشی جان",
    "angle_length_mm": "طول نبشی جان",
    "aw_angle_mm": "جوش نبشی به جان",
    "aw_angle_sup_mm": "جوش نبشی به تکیه‌گاه",
    "t_gusset_mm": "ضخامت ورق گاست",
    "L_beam_mm": "طول وجه تیر گاست",
    "L_col_mm": "طول وجه ستون گاست",
    "aw_brace_mm": "جوش مهاربند به گاست",
    "L_weld_brace_mm": "طول جوش مهاربند",
    "aw_beam_mm": "جوش گاست به تیر",
    "aw_col_mm": "جوش گاست به ستون",
    "bolt_rows_flange": "ردیف پیچ بال مهاربند",
    "bolt_rows_web": "ردیف پیچ جان مهاربند",
    "col_bolt_rows": "ردیف پیچ ستون",
}


def _f(sp: Dict[str, Any], key: str, default: float = 0.0) -> float:
    try:
        v = sp.get(key, default)
        return float(default if v is None or v == "" else v)
    except Exception:
        return float(default)


def _i(sp: Dict[str, Any], key: str, default: int = 0) -> int:
    try:
        v = sp.get(key, default)
        return int(round(float(default if v is None or v == "" else v)))
    except Exception:
        return int(default)


def _next_val(cur: float, ladder: Sequence[float], max_val: Optional[float] = None) -> Optional[float]:
    for v in ladder:
        if v > cur + 1e-6:
            if max_val is not None and v > max_val + 1e-6:
                return None
            return float(v)
    return None


def _next_bolt(cur_bolt: str, max_bolt: str = "M30") -> Optional[str]:
    u = str(cur_bolt or "M20").strip().upper()
    if u not in STD_BOLTS:
        m = re.search(r"(\d+)", u)
        d = int(m.group(1)) if m else 20
        u = f"M{d}"
    idx = STD_BOLTS.index(u) if u in STD_BOLTS else 1
    max_idx = STD_BOLTS.index(max_bolt) if max_bolt in STD_BOLTS else (len(STD_BOLTS) - 1)
    if idx + 1 <= max_idx:
        return STD_BOLTS[idx + 1]
    return None


def _next_angle(cur_ang: str) -> Optional[str]:
    u = str(cur_ang or "L80x8").strip().upper().replace("×", "X")
    for idx, a in enumerate(STD_ANGLES):
        if a.upper() == u and idx + 1 < len(STD_ANGLES):
            return STD_ANGLES[idx + 1]
    return "L100x10" if u != "L100X10" else "L120x12"


def _plate_kg(l_mm: float, b_mm: float, t_mm: float, qty: float = 1.0) -> float:
    if l_mm <= 0 or b_mm <= 0 or t_mm <= 0 or qty <= 0:
        return 0.0
    return (l_mm * b_mm * t_mm * 1e-9) * RHO_STEEL * qty


def _angle_kg(leg_mm: float, t_mm: float, l_mm: float, qty: float = 1.0) -> float:
    if leg_mm <= 0 or t_mm <= 0 or l_mm <= 0 or qty <= 0:
        return 0.0
    area_mm2 = (2.0 * leg_mm - t_mm) * t_mm
    return (area_mm2 * l_mm * 1e-9) * RHO_STEEL * qty


def _bolt_kg(bolt_name: str, qty: int) -> float:
    if qty <= 0:
        return 0.0
    u = str(bolt_name or "M20").strip().upper()
    return float(_BOLT_UNIT_KG.get(u, 0.42)) * int(qty)


def _ref_member_dims(ct: CustomTypeSpec, snap: Optional[StructuralModelSnapshot]) -> Tuple[float, float, float, float]:
    """ابعاد مرجع (d, bf, tf, tw بر حسب mm) از اولین عضو معتبر منتسب‌شده به تیپ."""
    if snap is None:
        return (400.0, 400.0, 20.0, 15.0) if CUSTOM_TYPE_CATEGORIES[ct.category]["entity_kind"] == "COLUMN" else (300.0, 150.0, 11.0, 7.5)
    ek = CUSTOM_TYPE_CATEGORIES[ct.category]["entity_kind"]
    coll = snap.columns if ek == "COLUMN" else (snap.braces if ek == "BRACE" else snap.beams)
    for mid in (ct.member_ids or []):
        m = coll.get(mid)
        if m is not None and getattr(m, "section", None) is not None:
            s = m.section
            d = float(getattr(s, "d", 0.0) or 0.0) * 1000.0
            bf = float(getattr(s, "bf", 0.0) or 0.0) * 1000.0
            tf = float(getattr(s, "tf", 0.0) or 0.0) * 1000.0
            tw = float(getattr(s, "tw", 0.0) or 0.0) * 1000.0
            if d > 50.0:
                return (d, bf or d, tf or 12.0, tw or 8.0)
    return (400.0, 400.0, 20.0, 15.0) if ek == "COLUMN" else (300.0, 150.0, 11.0, 7.5)


def estimate_custom_type_weight(
    ct: CustomTypeSpec,
    snap: Optional[StructuralModelSnapshot] = None,
) -> Dict[str, Any]:
    """
    برآورد سریع، شفاف و دقیق وزن فولاد هر اتصال (kg/unit) و وزن کل تیپ (kg) برای کل ۸ خانواده.
    مناسب برای نمایش زنده در سایدبار، گزارش ممیزی Word/Excel و مقایسه اقتصادی پیش/پس از Auto-Fix.
    """
    cat = ct.category
    sp = dict(ct.spec or {})
    aud = dict(ct.audit_summary or {})
    m_cnt = len(ct.member_ids or [])
    ref_d, ref_bf, ref_tf, ref_tw = _ref_member_dims(ct, snap)

    plate_kg = 0.0
    profile_kg = 0.0
    bolts_kg = 0.0
    unit_bolts = 0
    steel_grade = str(sp.get("plate_steel") or sp.get("steel_grade") or "ST37").upper()
    multiplier = m_cnt

    if cat == "BASE_PLATE":
        B = _f(sp, "B_mm", max(500.0, ref_d + 240.0))
        D = _f(sp, "D_mm", max(500.0, ref_bf + 240.0))
        tp = _f(sp, "tp_mm", 35.0)
        plate_kg += _plate_kg(B, D, tp, 1.0)
        for stf in (sp.get("stiffeners") or []):
            x1, y1 = float(stf.get("x1", 0.0) or 0.0), float(stf.get("y1", 0.0) or 0.0)
            x2, y2 = float(stf.get("x2", 0.0) or 0.0), float(stf.get("y2", 0.0) or 0.0)
            ls = math.hypot(x2 - x1, y2 - y1)
            hs = float(stf.get("h_mm", 250.0) or 250.0)
            ts = float(stf.get("t_mm", 15.0) or 15.0)
            plate_kg += _plate_kg(ls, hs, ts, 0.78)  # ذوزنقه/مثلث لچکی
        if sp.get("has_shear_key"):
            sk_l = _f(sp, "shear_key_length_mm", 250.0)
            profile_kg += (sk_l / 1000.0) * 24.0
        ancs = sp.get("anchors") or []
        unit_bolts = len(ancs) if ancs else (4 if ct.sub_type == "PINNED" else 8)
        d_a = _f(sp, "anchor_diam_mm", 28.0)
        emb = _f(sp, "anchor_embed_mm", 600.0) + tp + 140.0
        bolts_kg += unit_bolts * (math.pi * (d_a * 0.5) ** 2 * emb * 1e-9) * RHO_STEEL
        multiplier = m_cnt

    elif cat == "RIGID_MOMENT":
        st = str(ct.sub_type or "WFP").upper()
        if st == "WFP":
            b_avg_t = 0.5 * (_f(sp, "b1_mm", ref_bf * 0.85) + _f(sp, "b2_mm", ref_bf * 1.25))
            plate_kg += _plate_kg(_f(sp, "L_top_mm", 320.0), b_avg_t, _f(sp, "t_top_mm", 18.0), 1.0)
            plate_kg += _plate_kg(_f(sp, "L_bot_mm", 320.0), _f(sp, "b3_mm", ref_bf + 40.0), _f(sp, "t_bot_mm", 18.0), 1.0)
            profile_kg += _angle_kg(_f(sp, "web_leg_mm", 80.0), _f(sp, "web_t_mm", 8.0), _f(sp, "web_L_mm", 220.0), 2.0)
        elif st == "BFP":
            tp = _f(sp, "t_plate_mm", 20.0)
            lp = _f(sp, "L_plate_mm", 360.0)
            plate_kg += _plate_kg(lp, _f(sp, "b_top_beam_mm", ref_bf), tp, 2.0)
            plate_kg += _plate_kg(_f(sp, "web_h_mm", 240.0), _f(sp, "web_b_mm", 120.0), _f(sp, "web_t_mm", 10.0), 1.0)
            nb_f = _i(sp, "bolt_rows", 4) * 4  # 2 ستون × 2 بال
            nb_w = _i(sp, "web_bolt_rows", 3) * _i(sp, "web_bolt_cols", 1)
            unit_bolts = nb_f + nb_w
            bolts_kg += _bolt_kg(str(sp.get("bolt_type", "M24")), nb_f) + _bolt_kg(str(sp.get("web_bolt_type", "M20")), nb_w)
        elif st == "RBS":
            plate_kg += _plate_kg(_f(sp, "web_h_mm", 240.0), _f(sp, "web_b_mm", 115.0), _f(sp, "web_t_mm", 10.0), 1.0)
            unit_bolts = _i(sp, "web_bolt_rows", 3) * _i(sp, "web_bolt_cols", 1)
            bolts_kg += _bolt_kg(str(sp.get("web_bolt_type", "M20")), unit_bolts)
        else:  # TREE_SPLICE
            n_r = _i(sp, "rows_per_side", 4)
            s_b = _f(sp, "s_bolt_mm", 65.0)
            l_sp = 2.0 * (2.0 * _f(sp, "le_bolt_mm", 35.0) + max(1, n_r - 1) * s_b) + 20.0
            plate_kg += _plate_kg(l_sp, _f(sp, "width_top_mm", ref_bf), _f(sp, "tp_top_mm", 16.0), 2.0)
            plate_kg += _plate_kg(l_sp, _f(sp, "width_bottom_each_mm", ref_bf * 0.4), _f(sp, "tp_bottom_mm", 12.0), 4.0)
            plate_kg += _plate_kg(_f(sp, "web_splice_h_mm", 240.0), 240.0, _f(sp, "web_splice_t_mm", 10.0), 2.0)
            nb_f = n_r * 8
            nb_w = _i(sp, "web_bolt_rows", 3) * _i(sp, "web_bolt_cols", 2) * 2
            unit_bolts = nb_f + nb_w
            bolts_kg += _bolt_kg(str(sp.get("bolt_type", "M22")), nb_f) + _bolt_kg(str(sp.get("web_bolt_type", "M20")), nb_w)
        multiplier = m_cnt * 2  # هر تیر دو سر اتصال صلب دارد

    elif cat == "SIMPLE_WELDED":
        st = str(ct.sub_type or "SIMPLE_2L").upper()
        L_mm = _f(sp, "L_mm", max(140.0, 0.65 * ref_d))
        if st in ("SIMPLE_2L", "SIMPLE_1L"):
            qty_a = 2.0 if st == "SIMPLE_2L" else 1.0
            profile_kg += _angle_kg(_f(sp, "leg_mm", 80.0), _f(sp, "t_mm", 8.0), L_mm, qty_a)
        elif st in ("SIMPLE_TEE", "SIMPLE_SKEW_TEE"):
            plate_kg += _plate_kg(L_mm, _f(sp, "bf_mm", 100.0), _f(sp, "tf_mm", 10.0), 1.0)
            plate_kg += _plate_kg(L_mm, _f(sp, "stem_len_mm", 90.0), _f(sp, "ts_mm", 10.0), 1.0)
        elif st == "SIMPLE_SEAT":
            profile_kg += _angle_kg(_f(sp, "leg_v_mm", 120.0), _f(sp, "t_mm", 12.0), _f(sp, "L_seat_mm", ref_bf + 40.0), 1.0)
        else:  # SIMPLE_STIFF_SEAT
            w_s = _f(sp, "w_seat_mm", ref_bf + 40.0)
            b_s = _f(sp, "b_seat_mm", 140.0)
            plate_kg += _plate_kg(w_s, b_s, _f(sp, "tp_mm", 15.0), 1.0)
            plate_kg += _plate_kg(_f(sp, "h_stiff_mm", 220.0), b_s, _f(sp, "ts_mm", 12.0), max(1.0, _f(sp, "n_stiff", 1.0)) * 0.65)
        multiplier = int(aud.get("checked_count") or (m_cnt * 2))

    elif cat == "SIMPLE_BOLTED":
        st = str(ct.sub_type or "BOLT_SHEAR_TAB").upper()
        L_mm = _f(sp, "L_mm", max(140.0, 0.65 * ref_d))
        nr = _i(sp, "n_rows", 3)
        nc = _i(sp, "n_cols", 1)
        b_nm = str(sp.get("bolt_name", "M20"))
        if st in ("BOLT_SHEAR_TAB", "BOLT_DBL_PLATE"):
            qty_p = 2.0 if st == "BOLT_DBL_PLATE" else 1.0
            plate_kg += _plate_kg(L_mm, _f(sp, "b_pl_mm", 100.0), _f(sp, "tp_mm", 10.0), qty_p)
            unit_bolts = nr * nc
        elif st in ("BOLT_2L_WB", "BOLT_2L_ALL", "BOLT_1L"):
            qty_a = 1.0 if st == "BOLT_1L" else 2.0
            profile_kg += _angle_kg(_f(sp, "leg_mm", 80.0), _f(sp, "t_a_mm", 8.0), L_mm, qty_a)
            unit_bolts = nr * (3 if st == "BOLT_2L_ALL" else 1)
        elif st == "BOLT_ENDPLATE":
            plate_kg += _plate_kg(L_mm, _f(sp, "b_ep_mm", 160.0), _f(sp, "t_ep_mm", 10.0), 1.0)
            unit_bolts = nr * 2
        elif st == "BOLT_TEE":
            plate_kg += _plate_kg(L_mm, _f(sp, "bf_mm", 140.0), _f(sp, "tf_mm", 12.0), 1.0)
            plate_kg += _plate_kg(L_mm, _f(sp, "stem_len_mm", 90.0), _f(sp, "ts_mm", 10.0), 1.0)
            unit_bolts = nr * 3
        else:  # SEAT / STIFF_SEAT
            plate_kg += _plate_kg(_f(sp, "w_seat_mm", ref_bf + 40.0), _f(sp, "b_seat_mm", 140.0), _f(sp, "tp_mm", 15.0), 1.5)
            unit_bolts = max(4, nr * 2)
        bolts_kg += _bolt_kg(b_nm, unit_bolts)
        multiplier = int(aud.get("checked_count") or (m_cnt * 2))

    elif cat == "COLUMN_SPLICE":
        st = str(ct.sub_type or "INDIRECT_WELDED").upper()
        if st == "DIRECT_CJP":
            # ورق پشت‌بند داخلی CJP
            plate_kg += _plate_kg(4.0 * ref_d, 40.0, 10.0, 1.0)
        else:
            plate_kg += _plate_kg(2.0 * _f(sp, "flange_L_half_mm", 340.0), _f(sp, "flange_b_mm", ref_bf - 40.0), _f(sp, "flange_t_mm", 18.0), 2.0)
            plate_kg += _plate_kg(2.0 * _f(sp, "web_L_half_mm", 280.0), _f(sp, "web_b_mm", max(140.0, ref_d - 100.0)), _f(sp, "web_t_mm", 12.0), 2.0)
            if st == "INDIRECT_BOLTED":
                nb = (
                    _i(sp, "flange_bolt_rows", 4) * _i(sp, "flange_bolt_cols", 2) * 4
                    + _i(sp, "web_bolt_rows", 3) * _i(sp, "web_bolt_cols", 2) * 2
                )
                unit_bolts = nb
                bolts_kg += _bolt_kg(str(sp.get("bolt_name", "M24")), nb)
        multiplier = int(aud.get("checked_count") or m_cnt)

    elif cat == "PANEL_ZONE":
        t_cp = _f(sp, "t_continuity_mm", 20.0)
        t_dx = _f(sp, "t_doubler_x_mm", 0.0)
        t_dy = _f(sp, "t_doubler_y_mm", 0.0)
        # ۲ ورق پیوستگی یا دیافراگم داخلی + ورق مضاعف ارتفاع چشمه (~500mm)
        plate_kg += _plate_kg(ref_d - 20.0, ref_bf - 20.0, t_cp, 2.0)
        if t_dx > 0:
            plate_kg += _plate_kg(500.0, ref_d - 40.0, t_dx, 2.0)
        if t_dy > 0:
            plate_kg += _plate_kg(500.0, ref_bf - 40.0, t_dy, 2.0)
        multiplier = int(aud.get("checked_count") or m_cnt)

    elif cat == "CONTINUOUS_BEAM":
        alt = str(ct.sub_type or "ALT1").upper()
        l_top = 2.0 * _f(sp, "top_plate_ext_mm", 300.0) + 220.0
        plate_kg += _plate_kg(l_top, _f(sp, "top_plate_width_mm", 140.0), _f(sp, "top_plate_thk_mm", 20.0), 1.0)
        ang_s = str(sp.get("angle_name", "L100x10")).upper().replace("×", "X")
        m_a = re.search(r"L(\d+)X(\d+)", ang_s)
        a_leg = float(m_a.group(1)) if m_a else 100.0
        a_thk = float(m_a.group(2)) if m_a else 10.0
        profile_kg += _angle_kg(a_leg, a_thk, _f(sp, "angle_length_mm", 200.0), 4.0)
        if alt == "ALT2":
            l_bot = 2.0 * _f(sp, "bot_plate_ext_mm", 300.0) + 220.0
            plate_kg += _plate_kg(l_bot, _f(sp, "bot_plate_width_mm", 140.0), _f(sp, "bot_plate_thk_mm", 15.0), 1.0)
        else:
            plate_kg += _plate_kg(_f(sp, "seat_length_mm", 320.0), _f(sp, "seat_width_mm", 180.0), _f(sp, "seat_thk_mm", 15.0), 2.0)
            plate_kg += _plate_kg(220.0, 150.0, _f(sp, "stiff_thk_mm", 15.0), 2.0)
        multiplier = int(aud.get("checked_count") or m_cnt)

    elif cat == "BRACING_GUSSET":
        if aud.get("weight_kg_avg"):
            # اگر قبلاً توسط موتور دقیق bracing.py ارزیابی شده باشد از همان وزن دقیق استفاده می‌کنیم
            unit_w = float(aud.get("weight_kg_avg") or 0.0)
            mult_b = int(aud.get("checked_count") or m_cnt)
            return {
                "unit_weight_kg": round(unit_w, 1),
                "total_weight_kg": round(unit_w * mult_b, 1),
                "multiplier": mult_b,
                "unit_bolt_count": int(
                    (_i(sp, "bolt_rows_flange", 5) * 4 + _i(sp, "col_bolt_rows", 6) * 2)
                    if str(sp.get("conn_method", "WELDED")).upper() != "WELDED" else 0
                ),
                "steel_grade": steel_grade,
                "plate_kg": round(unit_w * 0.88, 1),
                "profile_kg": round(unit_w * 0.08, 1),
                "bolts_kg": round(unit_w * 0.04, 1),
            }
        tg = _f(sp, "t_gusset_mm", 20.0)
        Lb = _f(sp, "L_beam_mm", 620.0)
        Lc = _f(sp, "L_col_mm", 500.0)
        plate_kg += _plate_kg(Lb, max(Lc, 420.0), tg, 0.76)  # گاست ۵رأسی پخ‌خورده
        conn_m = str(sp.get("conn_method", "WELDED")).upper()
        col_m = str(sp.get("gusset_to_col_method", "WELDED")).upper()
        if conn_m != "WELDED":
            nb_br = _i(sp, "bolt_rows_flange", 5) * 4 + _i(sp, "bolt_rows_web", 2) * 4
            unit_bolts += nb_br
            profile_kg += _angle_kg(100.0, 10.0, _f(sp, "L_weld_brace_mm", 380.0) * 1.8, 4.0)
        if col_m != "WELDED":
            nb_c = _i(sp, "col_bolt_rows", 6) * 2
            unit_bolts += nb_c
            plate_kg += _plate_kg(Lc, 240.0, max(16.0, tg), 1.0)
        bolts_kg += _bolt_kg(str(sp.get("bolt_name", "M22")), unit_bolts)
        multiplier = int(aud.get("checked_count") or m_cnt)

    unit_total = plate_kg + profile_kg + bolts_kg
    return {
        "unit_weight_kg": round(unit_total, 1),
        "total_weight_kg": round(unit_total * max(0, multiplier), 1),
        "multiplier": max(0, int(multiplier)),
        "unit_bolt_count": int(unit_bolts),
        "steel_grade": steel_grade,
        "plate_kg": round(plate_kg, 1),
        "profile_kg": round(profile_kg, 1),
        "bolts_kg": round(bolts_kg, 1),
    }


def compare_weight_delta(before_w: Dict[str, Any], after_w: Dict[str, Any]) -> Dict[str, Any]:
    u0 = float(before_w.get("unit_weight_kg", 0.0) or 0.0)
    u1 = float(after_w.get("unit_weight_kg", 0.0) or 0.0)
    t0 = float(before_w.get("total_weight_kg", 0.0) or 0.0)
    t1 = float(after_w.get("total_weight_kg", 0.0) or 0.0)
    du = round(u1 - u0, 1)
    dt = round(t1 - t0, 1)
    pct = round((dt / t0) * 100.0, 1) if t0 > 1e-6 else 0.0
    return {
        "before_unit_kg": round(u0, 1),
        "after_unit_kg": round(u1, 1),
        "delta_unit_kg": du,
        "before_total_kg": round(t0, 1),
        "after_total_kg": round(t1, 1),
        "delta_total_kg": dt,
        "delta_pct": pct,
    }


def _describe_spec_diff(before_sp: Dict[str, Any], after_sp: Dict[str, Any]) -> List[str]:
    """تولید لیست خوانا و دقیق فارسی صرفاً از پارامترهایی که تغییر کرده‌اند."""
    changes: List[str] = []
    keys = sorted(set(before_sp.keys()) | set(after_sp.keys()))
    for k in keys:
        v0 = before_sp.get(k)
        v1 = after_sp.get(k)
        if v0 == v1:
            continue
        if k in ("anchors", "stiffeners"):
            if k == "stiffeners" and isinstance(v1, list) and isinstance(v0, list) and len(v1) == len(v0) and v1:
                t0 = v0[0].get("t_mm"); t1 = v1[0].get("t_mm")
                h0 = v0[0].get("h_mm"); h1 = v1[0].get("h_mm")
                a0 = v0[0].get("aw_mm"); a1 = v1[0].get("aw_mm")
                if t0 != t1:
                    changes.append(f"ضخامت لچکی: {t0} → {t1} mm")
                if h0 != h1:
                    changes.append(f"ارتفاع لچکی: {h0} → {h1} mm")
                if a0 != a1:
                    changes.append(f"جوش لچکی: {a0} → {a1} mm")
                if any((p0.get("x2") != p1.get("x2") or p0.get("y2") != p1.get("y2")) for p0, p1 in zip(v0, v1)):
                    changes.append(f"هم‌ترازی x2,y2 لچکی‌ها با ابعاد ورق ({len(v1)} عدد)")
            elif k == "anchors" and isinstance(v1, list):
                changes.append(f"چیدمان میل‌مهارها هم‌تراز ابعاد جدید شد ({len(v1)} عدد)")
            continue
        lbl = _PARAM_LABELS_FA.get(k, k)
        if isinstance(v0, float) and isinstance(v1, float):
            if abs(v0 - v1) < 1e-6:
                continue
            changes.append(f"{lbl}: {v0:g} → {v1:g}")
        else:
            changes.append(f"{lbl}: {v0} → {v1}")
    return changes


def _propose_minimal_candidates(
    cat: str,
    sub_type: str,
    sp: Dict[str, Any],
    gov_check_name: str,
    failing_checks: List[str],
) -> List[Tuple[str, Dict[str, Any]]]:
    """
    تولید کاندیداهای ارتقای حداقلی (هر کاندیدا فقط ۱ پارامتر مرتبط با کنترل مردود را یک پله بالا می‌برد).
    ترتیب کاندیداها از کم‌هزینه‌ترین / موضعی‌ترین اصلاح به اصلاحات بزرگ‌تر است.
    """
    text = (" ".join([gov_check_name] + failing_checks)).lower()
    cands: List[Tuple[str, Dict[str, Any]]] = []

    _seen_tags: set = set()

    def _add(tag: str, patch: Dict[str, Any]) -> None:
        if tag in _seen_tags:
            return
        nxt = copy.deepcopy(sp)
        nxt.update(patch)
        if nxt != sp:
            _seen_tags.add(tag)
            cands.append((tag, nxt))

    # ── ۱. BASE_PLATE ──
    if cat == "BASE_PLATE":
        def _align_stiffeners_to_plate(stfs_in: List[Dict[str, Any]], B_tgt: float, D_tgt: float) -> List[Dict[str, Any]]:
            """هم‌ترازی خودکار انتهای بیرونی (x2, y2) لچکی‌ها با لبه ورق کف‌ستون (B/2, D/2) بدون دست‌کاری سر داخلی روی ستون."""
            hb = max(50.0, 0.5 * float(B_tgt))
            hd = max(50.0, 0.5 * float(D_tgt))
            out_s = copy.deepcopy(stfs_in)
            for it in out_s:
                x1 = float(it.get("x1", 0.0) or 0.0)
                y1 = float(it.get("y1", 0.0) or 0.0)
                x2 = float(it.get("x2", 0.0) or 0.0)
                y2 = float(it.get("y2", 0.0) or 0.0)
                dx, dy = (x2 - x1), (y2 - y1)
                if abs(dx) >= abs(dy) and abs(dx) > 1.0:
                    # لچکی افقی (امتداد محور X): چسباندن دقیق x2 به ±B/2 و محدود کردن y1,y2 به ±D/2
                    x2_new = math.copysign(hb, x2 if abs(x2) > 1e-3 else dx)
                    y_cl = max(-hd + 10.0, min(hd - 10.0, y1))
                    it["x1"] = round(max(-hb + 10.0, min(hb - 10.0, x1)), 1)
                    it["x2"] = round(x2_new, 1)
                    it["y1"] = round(y_cl, 1)
                    it["y2"] = round(y_cl, 1)
                elif abs(dy) > 1.0:
                    # لچکی عمودی (امتداد محور Y): چسباندن دقیق y2 به ±D/2 و محدود کردن x1,x2 به ±B/2
                    y2_new = math.copysign(hd, y2 if abs(y2) > 1e-3 else dy)
                    x_cl = max(-hb + 10.0, min(hb - 10.0, x1))
                    it["y1"] = round(max(-hd + 10.0, min(hd - 10.0, y1)), 1)
                    it["y2"] = round(y2_new, 1)
                    it["x1"] = round(x_cl, 1)
                    it["x2"] = round(x_cl, 1)
                else:
                    it["x2"] = round(max(-hb, min(hb, x2)), 1)
                    it["y2"] = round(max(-hd, min(hd, y2)), 1)
            return out_s

        # ۱-الف-۰: اگر لچکی‌ها بیرون از محدوده ورق (B/2, D/2) هستند، بلافاصله هم‌ترازشان کن!
        stfs_cur = sp.get("stiffeners") or []
        if stfs_cur and any(k in text for k in ("محدوده", "بیرون", "لاغری", "لچکی", "سخت", "stiff")):
            B_c = _f(sp, "B_mm", 600.0); D_c = _f(sp, "D_mm", 600.0)
            stfs_aligned = _align_stiffeners_to_plate(stfs_cur, B_c, D_c)
            if stfs_aligned != stfs_cur:
                _add("align stiffeners x2,y2", {"stiffeners": stfs_aligned})

        # ۱-الف: فاصله لبه میل‌مهارها (e >= 1.5*db) یا فشار اتکایی بتن
        if any(k in text for k in ("فاصله لبه", "لبه", "edge")):
            B0 = _f(sp, "B_mm", 600.0); D0 = _f(sp, "D_mm", 600.0)
            db0 = _f(sp, "anchor_diam_mm", 24.0)
            min_e = max(65.0, math.ceil(1.8 * db0 / 5.0) * 5.0)
            hx_max = max(80.0, 0.5 * B0 - min_e)
            hy_max = max(80.0, 0.5 * D0 - min_e)
            clamped = []
            for a in (sp.get("anchors") or []):
                ax, ay = (float(a.get("x", 0.0)), float(a.get("y", 0.0))) if isinstance(a, dict) else (float(a[0]), float(a[1]))
                clamped.append([round(max(-hx_max, min(hx_max, ax)), 1), round(max(-hy_max, min(hy_max, ay)), 1)])
            if clamped:
                _add("clamp anchor edge", {"anchors": clamped})
            if B0 < 1800.0 or D0 < 1800.0:
                B1 = min(1800.0, B0 + 100.0); D1 = min(1800.0, D0 + 100.0)
                patch_e: Dict[str, Any] = {"B_mm": B1, "D_mm": D1}
                if stfs_cur:
                    patch_e["stiffeners"] = _align_stiffeners_to_plate(stfs_cur, B1, D1)
                _add("B/D +100mm (keep anchors)", patch_e)
        if any(k in text for k in ("اتکا", "بتن", "bearing", "fup", "fp", "میل‌مهار", "anchor")):
            B0 = _f(sp, "B_mm", 600.0); D0 = _f(sp, "D_mm", 600.0)
            db0 = _f(sp, "anchor_diam_mm", 24.0)
            min_e = max(65.0, math.ceil(1.8 * db0 / 5.0) * 5.0)
            if B0 < 1800.0 or D0 < 1800.0:
                B1 = min(1800.0, B0 + 100.0); D1 = min(1800.0, D0 + 100.0)
                hx_lim = max(80.0, 0.5 * B1 - min_e); hy_lim = max(80.0, 0.5 * D1 - min_e)
                sx = B1 / max(1.0, B0); sy = D1 / max(1.0, D0)
                new_anc = []
                for a in (sp.get("anchors") or []):
                    ax, ay = (float(a.get("x", 0.0)), float(a.get("y", 0.0))) if isinstance(a, dict) else (float(a[0]), float(a[1]))
                    new_anc.append([round(max(-hx_lim, min(hx_lim, ax * sx)), 1), round(max(-hy_lim, min(hy_lim, ay * sy)), 1)])
                patch = {"B_mm": B1, "D_mm": D1}
                if new_anc:
                    patch["anchors"] = new_anc
                if stfs_cur:
                    patch["stiffeners"] = _align_stiffeners_to_plate(stfs_cur, B1, D1)
                _add("B/D +100mm", patch)
        # ۱-ب: میل‌مهار (کشش/برش/اندرکنش/دفن)
        if any(k in text for k in ("میل‌مهار", "میل مهار", "anchor", "انکربولت", "کشش", "برش", "کلید", "دفن", "embed")):
            nd = _next_val(_f(sp, "anchor_diam_mm", 24.0), STD_ANCHOR_D)
            if nd is not None:
                _add(f"anchor Ø{nd:g}", {"anchor_diam_mm": nd})
            ag = str(sp.get("anchor_grade", "CK45")).upper()
            if ag in ("S240", "F1554-36", "4.6", "5.6"):
                _add("anchor_grade=CK45", {"anchor_grade": "CK45"})
            if ag != "F1554-105":
                _add("anchor_grade=F1554-105", {"anchor_grade": "F1554-105"})
            # اگر تعداد میل‌مهار کم است، یک پله تعداد پیرامونی اضافه کن (مثلاً 8 → 12 → 16)
            anc_cur = sp.get("anchors") or []
            if len(anc_cur) < 16:
                try:
                    from design.custom_base_plate import generate_anchor_coords_preset
                    n_side = 3 if len(anc_cur) < 8 else (4 if len(anc_cur) < 12 else 5)
                    new_a = generate_anchor_coords_preset(_f(sp, "B_mm", 800.0), _f(sp, "D_mm", 800.0), edge_mm=65.0, n_x=n_side, n_y=n_side, pattern="FOUR_SIDED")
                    if len(new_a) > len(anc_cur):
                        _add(f"anchors={len(new_a)}", {"anchors": new_a})
                except Exception:
                    pass
            if any(k in text for k in ("برش", "کلید", "خمش موضعی", "اندرکنش", "shear", "لغزش")):
                if not sp.get("has_shear_key"):
                    _add("enable shear_key", {"has_shear_key": True, "shear_key_profile": "IPE220", "shear_key_length_mm": 300.0})
                else:
                    cur_sk = str(sp.get("shear_key_profile", "IPE200")).upper()
                    idx_sk = next((i for i, p in enumerate(STD_SHEAR_KEYS) if p == cur_sk), 1)
                    if idx_sk + 1 < len(STD_SHEAR_KEYS):
                        _add(f"shear_key={STD_SHEAR_KEYS[idx_sk+1]}", {"shear_key_profile": STD_SHEAR_KEYS[idx_sk + 1]})
                    _add("shear_key_L +60", {"shear_key_length_mm": min(650.0, _f(sp, "shear_key_length_mm", 250.0) + 60.0)})
            if any(k in text for k in ("دفن", "embed", "طول")):
                _add("embed +100", {"anchor_embed_mm": min(1400.0, _f(sp, "anchor_embed_mm", 600.0) + 100.0)})
        # ۱-پ: لچکی / سخت‌کننده
        if any(k in text for k in ("لچکی", "سخت", "stiff", "چشمه", "جریان برش")):
            stfs = sp.get("stiffeners") or []
            if stfs:
                t_s0 = float(stfs[0].get("t_mm", 15.0) or 15.0)
                nt_s = _next_val(t_s0, STD_PLATE_THK, 40.0)
                if nt_s is not None:
                    s_copy = copy.deepcopy(stfs)
                    for it in s_copy:
                        it["t_mm"] = nt_s
                    _add(f"stiff t={nt_s:g}", {"stiffeners": s_copy})
                h_s0 = float(stfs[0].get("h_mm", 250.0) or 250.0)
                if h_s0 < 550.0:
                    s_copy = copy.deepcopy(stfs)
                    for it in s_copy:
                        it["h_mm"] = h_s0 + 50.0
                    _add(f"stiff h={h_s0 + 50:g}", {"stiffeners": s_copy})
                aw_s0 = float(stfs[0].get("aw_mm", 8.0) or 8.0)
                naw_s = _next_val(aw_s0, STD_WELD_AW, 16.0)
                if naw_s is not None:
                    s_copy = copy.deepcopy(stfs)
                    for it in s_copy:
                        it["aw_mm"] = naw_s
                    _add(f"stiff aw={naw_s:g}", {"stiffeners": s_copy})
        # ۱-ت: ضخامت ورق کف‌ستون (همیشه به‌عنوان گزینه اصلی یا ثانویه)
        ntp = _next_val(_f(sp, "tp_mm", 30.0), STD_PLATE_THK, 80.0)
        if ntp is not None:
            _add(f"tp={ntp:g}", {"tp_mm": ntp})
        if str(sp.get("plate_steel", "ST37")).upper() != "ST52":
            _add("ST52", {"plate_steel": "ST52"})
        naw_c = _next_val(_f(sp, "weld_col_to_plate_mm", 10.0), STD_WELD_AW, 18.0)
        if naw_c is not None and any(k in text for k in ("جوش", "weld")):
            _add(f"weld_col={naw_c:g}", {"weld_col_to_plate_mm": naw_c})
        return cands

    # ── ۲. RIGID_MOMENT ──
    if cat == "RIGID_MOMENT":
        st = str(sub_type or "WFP").upper()
        if st == "WFP":
            if any(k in text for k in ("جوش", "weld")):
                nt_aw = _next_val(_f(sp, "aw_top_mm", 8.0), STD_WELD_AW, 16.0)
                nb_aw = _next_val(_f(sp, "aw_bot_mm", 8.0), STD_WELD_AW, 16.0)
                if nt_aw: _add(f"aw_top={nt_aw:g}", {"aw_top_mm": nt_aw})
                if nb_aw: _add(f"aw_bot={nb_aw:g}", {"aw_bot_mm": nb_aw})
                _add("L_top+40", {"L_top_mm": _f(sp, "L_top_mm", 300.0) + 40.0, "lw_top_mm": _f(sp, "lw_top_mm", 220.0) + 40.0})
                _add("L_bot+40", {"L_bot_mm": _f(sp, "L_bot_mm", 300.0) + 40.0, "lw_bot_mm": _f(sp, "lw_bot_mm", 260.0) + 40.0})
            if any(k in text for k in ("جان", "برش", "نبشی", "web")):
                nwa = _next_val(_f(sp, "web_awa_mm", 6.0), STD_WELD_AW, 14.0)
                nwb = _next_val(_f(sp, "web_awb_mm", 6.0), STD_WELD_AW, 14.0)
                nwt = _next_val(_f(sp, "web_t_mm", 8.0), STD_PLATE_THK, 20.0)
                if nwa: _add(f"web_awa={nwa:g}", {"web_awa_mm": nwa})
                if nwb: _add(f"web_awb={nwb:g}", {"web_awb_mm": nwb})
                if nwt: _add(f"web_t={nwt:g}", {"web_t_mm": nwt})
            nt1 = _next_val(_f(sp, "t_top_mm", 15.0), STD_PLATE_THK, 45.0)
            nt2 = _next_val(_f(sp, "t_bot_mm", 15.0), STD_PLATE_THK, 45.0)
            if nt1: _add(f"t_top={nt1:g}", {"t_top_mm": nt1})
            if nt2: _add(f"t_bot={nt2:g}", {"t_bot_mm": nt2})
            if str(sp.get("plate_steel", "ST37")).upper() != "ST52":
                _add("ST52", {"plate_steel": "ST52"})
        elif st == "BFP":
            if any(k in text for k in ("پیچ", "bolt", "برش پیچ", "اتکا", "لهیدگی")):
                nr = _i(sp, "bolt_rows", 4)
                if nr < 8:
                    s_r = _f(sp, "s_rows_mm", 75.0)
                    _add(f"bolt_rows={nr+1}", {"bolt_rows": nr + 1, "L_plate_mm": _f(sp, "L_plate_mm", 320.0) + s_r})
                nb = _next_bolt(str(sp.get("bolt_type", "M22")), "M30")
                if nb: _add(f"bolt={nb}", {"bolt_type": nb})
            if any(k in text for k in ("جان", "web")):
                nwr = _i(sp, "web_bolt_rows", 3)
                if nwr < 8: _add(f"web_rows={nwr+1}", {"web_bolt_rows": nwr + 1})
                nwt = _next_val(_f(sp, "web_t_mm", 10.0), STD_PLATE_THK, 25.0)
                if nwt: _add(f"web_t={nwt:g}", {"web_t_mm": nwt})
                nwaw = _next_val(_f(sp, "web_aw_mm", 8.0), STD_WELD_AW, 16.0)
                if nwaw: _add(f"web_aw={nwaw:g}", {"web_aw_mm": nwaw})
            ntp = _next_val(_f(sp, "t_plate_mm", 18.0), STD_PLATE_THK, 45.0)
            if ntp: _add(f"t_plate={ntp:g}", {"t_plate_mm": ntp})
            if str(sp.get("plate_steel", "ST37")).upper() != "ST52":
                _add("ST52", {"plate_steel": "ST52"})
        elif st == "RBS":
            nwr = _i(sp, "web_bolt_rows", 3)
            if nwr < 8: _add(f"web_rows={nwr+1}", {"web_bolt_rows": nwr + 1})
            nwt = _next_val(_f(sp, "web_t_mm", 10.0), STD_PLATE_THK, 25.0)
            if nwt: _add(f"web_t={nwt:g}", {"web_t_mm": nwt})
            nwaw = _next_val(_f(sp, "web_aw_mm", 8.0), STD_WELD_AW, 16.0)
            if nwaw: _add(f"web_aw={nwaw:g}", {"web_aw_mm": nwaw})
            c0 = _f(sp, "c_mm", 35.0)
            _add("c_mm+5", {"c_mm": round(c0 + 5.0, 1)})
            if c0 > 18.0:
                _add("c_mm-5", {"c_mm": round(c0 - 5.0, 1)})
        else:  # TREE_SPLICE
            nr = _i(sp, "rows_per_side", 4)
            if nr < 8: _add(f"rows={nr+1}", {"rows_per_side": nr + 1})
            nb = _next_bolt(str(sp.get("bolt_type", "M22")), "M30")
            if nb: _add(f"bolt={nb}", {"bolt_type": nb})
            nt1 = _next_val(_f(sp, "tp_top_mm", 15.0), STD_PLATE_THK, 40.0)
            if nt1: _add(f"tp_top={nt1:g}", {"tp_top_mm": nt1})
            nt2 = _next_val(_f(sp, "tp_bottom_mm", 12.0), STD_PLATE_THK, 35.0)
            if nt2: _add(f"tp_bot={nt2:g}", {"tp_bottom_mm": nt2})
            nwt = _next_val(_f(sp, "web_splice_t_mm", 10.0), STD_PLATE_THK, 25.0)
            if nwt: _add(f"web_splice_t={nwt:g}", {"web_splice_t_mm": nwt})
            if str(sp.get("plate_steel", "ST37")).upper() != "ST52":
                _add("ST52", {"plate_steel": "ST52"})
        return cands

    # ── ۳. SIMPLE_WELDED ──
    if cat == "SIMPLE_WELDED":
        if any(k in text for k in ("جا شدن", "فضای آزاد", "کوتاه", "ارتفاع")):
            if "L_mm" in sp and _f(sp, "L_mm", 160.0) > 100.0:
                _add("L_mm-20 (fit web)", {"L_mm": max(100.0, _f(sp, "L_mm", 160.0) - 20.0)})
        if any(k in text for k in ("جوش a", "awa", "جان تیر", "تیر")):
            na = _next_val(_f(sp, "awA_mm", 5.0), STD_WELD_AW, 14.0)
            if na: _add(f"awA={na:g}", {"awA_mm": na})
        if any(k in text for k in ("جوش b", "awb", "تکیه‌گاه", "ستون")):
            nb = _next_val(_f(sp, "awB_mm", 6.0), STD_WELD_AW, 16.0)
            if nb: _add(f"awB={nb:g}", {"awB_mm": nb})
        if "awB_mm" in sp:
            nb = _next_val(_f(sp, "awB_mm", 6.0), STD_WELD_AW, 16.0)
            if nb: _add(f"awB={nb:g}", {"awB_mm": nb})
        if "awA_mm" in sp:
            na = _next_val(_f(sp, "awA_mm", 5.0), STD_WELD_AW, 14.0)
            if na: _add(f"awA={na:g}", {"awA_mm": na})
        for tk in ("t_mm", "tp_mm", "ts_mm", "tf_mm"):
            if tk in sp:
                nt = _next_val(_f(sp, tk, 8.0), STD_PLATE_THK, 30.0)
                if nt: _add(f"{tk}={nt:g}", {tk: nt})
        if "L_mm" in sp and _f(sp, "L_mm", 160.0) < 420.0 and not any(k in text for k in ("جا شدن", "فضای آزاد")):
            _add("L_mm+20", {"L_mm": _f(sp, "L_mm", 160.0) + 20.0})
        if "leg_mm" in sp and _f(sp, "leg_mm", 80.0) < 120.0:
            _add("leg+10", {"leg_mm": _f(sp, "leg_mm", 80.0) + 10.0, "b_hor_mm": _f(sp, "b_hor_mm", 65.0) + 10.0})
        if str(sp.get("electrode", "E70")).upper() != "E80":
            _add("E80", {"electrode": "E80"})
        if str(sp.get("steel_grade", "ST37")).upper() != "ST52":
            _add("ST52", {"steel_grade": "ST52"})
        return cands

    # ── ۴. SIMPLE_BOLTED ──
    if cat == "SIMPLE_BOLTED":
        if any(k in text for k in ("جا شدن", "فضای آزاد", "ارتفاع ورق")):
            nr = _i(sp, "n_rows", 3)
            s_m = _f(sp, "s_mm", 65.0)
            if nr > 2 and "n_rows" in sp:
                nr_new = nr - 1
                patch = {"n_rows": nr_new}
                if "L_mm" in sp:
                    patch["L_mm"] = max(120.0, _f(sp, "L_mm", 200.0) - s_m)
                _add(f"n_rows={nr_new} (fit web)", patch)
            if "L_mm" in sp and _f(sp, "L_mm", 200.0) > 130.0:
                _add("L_mm-20 (fit web)", {"L_mm": max(120.0, _f(sp, "L_mm", 200.0) - 20.0)})
        # اولویت با افزایش ضخامت ورق / قطر پیچ / رده پیچ / ستون دوم (بدون افزایش طول L_mm)
        for tk in ("tp_mm", "t_a_mm", "t_ep_mm", "tf_mm", "ts_mm"):
            if tk in sp:
                nt = _next_val(_f(sp, tk, 10.0), STD_PLATE_THK, 30.0)
                if nt: _add(f"{tk}={nt:g}", {tk: nt})
        nb = _next_bolt(str(sp.get("bolt_name", "M20")), "M27")
        if nb and "bolt_name" in sp:
            _add(f"bolt={nb}", {"bolt_name": nb})
        if str(sp.get("bolt_grade", "10.9")).upper() != "10.9":
            _add("grade=10.9", {"bolt_grade": "10.9"})
        if "n_cols" in sp and _i(sp, "n_cols", 1) == 1:
            _add("n_cols=2", {"n_cols": 2, "b_pl_mm": max(160.0, _f(sp, "b_pl_mm", 100.0) + 60.0)})
        for wk in ("aw_sup_mm", "awB_mm", "awA_mm"):
            if wk in sp:
                nw = _next_val(_f(sp, wk, 6.0), STD_WELD_AW, 16.0)
                if nw: _add(f"{wk}={nw:g}", {wk: nw})
        if not any(k in text for k in ("جا شدن", "فضای آزاد", "ارتفاع ورق")):
            nr = _i(sp, "n_rows", 3)
            s_m = _f(sp, "s_mm", 65.0)
            if nr < 8 and "n_rows" in sp:
                patch = {"n_rows": nr + 1}
                if "L_mm" in sp:
                    patch["L_mm"] = _f(sp, "L_mm", 180.0) + s_m
                _add(f"n_rows={nr+1}", patch)
        return cands

    # ── ۵. COLUMN_SPLICE ──
    if cat == "COLUMN_SPLICE":
        st = str(sub_type or "INDIRECT_WELDED").upper()
        if any(k in text for k in ("جان", "web", "برش")):
            nwt = _next_val(_f(sp, "web_t_mm", 12.0), STD_PLATE_THK, 40.0)
            if nwt: _add(f"web_t={nwt:g}", {"web_t_mm": nwt})
            if st == "INDIRECT_BOLTED":
                _add("web_bolt_rows+1", {"web_bolt_rows": min(8, _i(sp, "web_bolt_rows", 3) + 1)})
            else:
                nwaw = _next_val(_f(sp, "web_aw_mm", 8.0), STD_WELD_AW, 16.0)
                if nwaw: _add(f"web_aw={nwaw:g}", {"web_aw_mm": nwaw})
                _add("web_L+50", {"web_L_half_mm": min(650.0, _f(sp, "web_L_half_mm", 250.0) + 50.0)})
        nft = _next_val(_f(sp, "flange_t_mm", 18.0), STD_PLATE_THK, 50.0)
        if nft: _add(f"flange_t={nft:g}", {"flange_t_mm": nft})
        if st == "INDIRECT_BOLTED":
            _add("flange_bolt_rows+1", {"flange_bolt_rows": min(10, _i(sp, "flange_bolt_rows", 4) + 1), "flange_L_half_mm": _f(sp, "flange_L_half_mm", 320.0) + 70.0})
            nb = _next_bolt(str(sp.get("bolt_name", "M24")), "M30")
            if nb: _add(f"bolt={nb}", {"bolt_name": nb})
        else:
            nfaw = _next_val(_f(sp, "flange_aw_mm", 10.0), STD_WELD_AW, 18.0)
            if nfaw: _add(f"flange_aw={nfaw:g}", {"flange_aw_mm": nfaw})
            _add("flange_L+60", {"flange_L_half_mm": min(750.0, _f(sp, "flange_L_half_mm", 320.0) + 60.0)})
        if str(sp.get("plate_steel", "ST37")).upper() != "ST52":
            _add("ST52", {"plate_steel": "ST52"})
        if str(sp.get("electrode_grade", "E70")).upper() != "E80":
            _add("E80", {"electrode_grade": "E80"})
        return cands

    # ── ۶. PANEL_ZONE ──
    if cat == "PANEL_ZONE":
        if any(k in text for k in ("پیوستگی", "دیافراگم", "continuity", "diaphragm")):
            ncp = _next_val(_f(sp, "t_continuity_mm", 15.0), STD_PLATE_THK, 50.0)
            if ncp: _add(f"t_cp={ncp:g}", {"t_continuity_mm": ncp})
        if "x" in text or "برش" in text or "مضاعف" in text or "چشمه" in text:
            ndx = _next_val(_f(sp, "t_doubler_x_mm", 0.0), STD_PLATE_THK, 45.0)
            if ndx: _add(f"t_db_x={ndx:g}", {"t_doubler_x_mm": ndx})
        if "y" in text or "برش" in text or "مضاعف" in text or "چشمه" in text:
            ndy = _next_val(_f(sp, "t_doubler_y_mm", 0.0), STD_PLATE_THK, 45.0)
            if ndy: _add(f"t_db_y={ndy:g}", {"t_doubler_y_mm": ndy})
        ncp = _next_val(_f(sp, "t_continuity_mm", 15.0), STD_PLATE_THK, 50.0)
        if ncp: _add(f"t_cp={ncp:g}", {"t_continuity_mm": ncp})
        return cands

    # ── ۷. CONTINUOUS_BEAM ──
    if cat == "CONTINUOUS_BEAM":
        alt = str(sub_type or "ALT1").upper()
        if any(k in text for k in ("فوقانی", "بالا", "top", "خمش", "کشش")):
            nt = _next_val(_f(sp, "top_plate_thk_mm", 20.0), STD_PLATE_THK, 45.0)
            if nt: _add(f"top_t={nt:g}", {"top_plate_thk_mm": nt})
            naw = _next_val(_f(sp, "aw_top_mm", 8.0), STD_WELD_AW, 16.0)
            if naw: _add(f"aw_top={naw:g}", {"aw_top_mm": naw})
            _add("top_ext+50", {"top_plate_ext_mm": min(650.0, _f(sp, "top_plate_ext_mm", 300.0) + 50.0)})
        if any(k in text for k in ("تحتانی", "پایین", "نشیمن", "سخت", "bot", "seat")):
            if alt == "ALT2":
                nb = _next_val(_f(sp, "bot_plate_thk_mm", 15.0), STD_PLATE_THK, 40.0)
                if nb: _add(f"bot_t={nb:g}", {"bot_plate_thk_mm": nb})
                naw = _next_val(_f(sp, "aw_bot_mm", 8.0), STD_WELD_AW, 16.0)
                if naw: _add(f"aw_bot={naw:g}", {"aw_bot_mm": naw})
            else:
                ns = _next_val(_f(sp, "seat_thk_mm", 15.0), STD_PLATE_THK, 35.0)
                if ns: _add(f"seat_t={ns:g}", {"seat_thk_mm": ns})
                nst = _next_val(_f(sp, "stiff_thk_mm", 15.0), STD_PLATE_THK, 35.0)
                if nst: _add(f"stiff_t={nst:g}", {"stiff_thk_mm": nst})
                naw = _next_val(_f(sp, "aw_stiff_mm", 8.0), STD_WELD_AW, 16.0)
                if naw: _add(f"aw_stiff={naw:g}", {"aw_stiff_mm": naw})
        if any(k in text for k in ("نبشی", "برش", "جان", "angle")):
            na1 = _next_val(_f(sp, "aw_angle_mm", 8.0), STD_WELD_AW, 14.0)
            na2 = _next_val(_f(sp, "aw_angle_sup_mm", 10.0), STD_WELD_AW, 16.0)
            if na1: _add(f"aw_ang={na1:g}", {"aw_angle_mm": na1})
            if na2: _add(f"aw_ang_sup={na2:g}", {"aw_angle_sup_mm": na2})
            n_ang = _next_angle(str(sp.get("angle_name", "L80x8")))
            if n_ang: _add(f"angle={n_ang}", {"angle_name": n_ang})
        if str(sp.get("steel_grade", "ST37")).upper() != "ST52":
            _add("ST52", {"steel_grade": "ST52"})
        return cands

    # ── ۸. BRACING_GUSSET ──
    if cat == "BRACING_GUSSET":
        conn_m = str(sp.get("conn_method", "WELDED")).upper()
        col_m = str(sp.get("gusset_to_col_method", "WELDED")).upper()
        tg0 = _f(sp, "t_gusset_mm", 20.0)
        gov_l = str(gov_check_name or "").lower()

        def _add_beam():
            naw_b = _next_val(_f(sp, "aw_beam_mm", 10.0), STD_WELD_AW, min(20.0, max(14.0, tg0 * 0.95)))
            if naw_b: _add(f"aw_beam={naw_b:g}", {"aw_beam_mm": naw_b})
            _add("L_beam+150", {"L_beam_mm": min(2400.0, _f(sp, "L_beam_mm", 620.0) + 150.0)})
            _add("L_beam+300", {"L_beam_mm": min(2400.0, _f(sp, "L_beam_mm", 620.0) + 300.0)})

        def _add_col():
            if col_m == "WELDED":
                naw_c = _next_val(_f(sp, "aw_col_mm", 8.0), STD_WELD_AW, min(20.0, max(14.0, tg0 * 0.95)))
                if naw_c: _add(f"aw_col={naw_c:g}", {"aw_col_mm": naw_c})
                _add("L_col+150", {"L_col_mm": min(2000.0, _f(sp, "L_col_mm", 500.0) + 150.0)})
                _add("L_col+300", {"L_col_mm": min(2000.0, _f(sp, "L_col_mm", 500.0) + 300.0)})
            else:
                cr = _i(sp, "col_bolt_rows", 6)
                if cr < 14:
                    _add(f"col_rows={cr+1}", {"col_bolt_rows": cr + 1, "L_col_mm": max(_f(sp, "L_col_mm", 500.0), (cr + 1) * 75.0 + 90.0)})
                nb = _next_bolt(str(sp.get("bolt_name", "M22")), "M30")
                if nb: _add(f"bolt={nb}", {"bolt_name": nb})

        def _add_brace():
            if conn_m == "WELDED":
                naw_br = _next_val(_f(sp, "aw_brace_mm", 8.0), STD_WELD_AW, 20.0)
                if naw_br: _add(f"aw_brace={naw_br:g}", {"aw_brace_mm": naw_br})
                _add("L_weld_brace+150", {"L_weld_brace_mm": min(2000.0, _f(sp, "L_weld_brace_mm", 380.0) + 150.0)})
                _add("L_weld_brace+300", {"L_weld_brace_mm": min(2000.0, _f(sp, "L_weld_brace_mm", 380.0) + 300.0)})
            else:
                fr = _i(sp, "bolt_rows_flange", 5)
                if fr < 12: _add(f"rows_flange={fr+1}", {"bolt_rows_flange": fr + 1})
                wr = _i(sp, "bolt_rows_web", 2)
                if wr < 6: _add(f"rows_web={wr+1}", {"bolt_rows_web": wr + 1})
                nb = _next_bolt(str(sp.get("bolt_name", "M22")), "M30")
                if nb: _add(f"bolt={nb}", {"bolt_name": nb})

        if any(k in gov_l for k in ("مهاربند", "جوش طولی", "brace")):
            _add_brace()
        if any(k in gov_l for k in ("به تیر", "وجه تیر", "beam")):
            _add_beam()
        if any(k in gov_l for k in ("به ستون", "وجه ستون", "ستون", "اهرم", "سپری", "col")):
            _add_col()
        if any(k in text for k in ("به تیر", "وجه تیر", "beam")):
            _add_beam()
        if any(k in text for k in ("به ستون", "وجه ستون", "ستون", "اهرم", "سپری", "col")):
            _add_col()
        if any(k in text for k in ("مهاربند", "جوش طولی", "پیچ", "بال", "جان", "brace")):
            _add_brace()
        # در مدل UFM بزرگ‌کردن هم‌زمان وجوه تیر و ستون، تعادل لنگر/برش ورق را حفظ کرده و بدون ضخیم‌کردن افراطی t_g جواب می‌دهد
        if any(k in text for k in ("به تیر", "به ستون", "ستون", "وجه", "ufm", "ریچارد")):
            _add("L_beam+L_col+150", {
                "L_beam_mm": min(2400.0, _f(sp, "L_beam_mm", 620.0) + 150.0),
                "L_col_mm": min(2000.0, _f(sp, "L_col_mm", 500.0) + 150.0),
            })
            _add("L_beam+L_col+300", {
                "L_beam_mm": min(2400.0, _f(sp, "L_beam_mm", 620.0) + 300.0),
                "L_col_mm": min(2000.0, _f(sp, "L_col_mm", 500.0) + 300.0),
            })
        ntg = _next_val(tg0, STD_PLATE_THK, 60.0)
        if ntg: _add(f"t_g={ntg:g}", {"t_gusset_mm": ntg})
        if str(sp.get("plate_steel", "ST37")).upper() != "ST52":
            _add("ST52", {"plate_steel": "ST52"})
        if str(sp.get("electrode_grade", "E70")).upper() != "E80":
            _add("E80", {"electrode_grade": "E80"})
        return cands

    return cands


def _calc_sum_excess_dcr(ev: Dict[str, Any]) -> float:
    """مجموع اضافه‌تنش کنترل‌های مردود (Σ max(0, D/C - 1)) برای شکستن بن‌بست تساوی چند کنترل هم‌زمان."""
    tot = 0.0
    cks = list(ev.get("governing_checks") or [])
    gr = ev.get("governing_result")
    if isinstance(gr, dict) and gr.get("checks"):
        cks = list(gr.get("checks") or [])
    for ck in cks:
        if isinstance(ck, dict):
            d = float(ck.get("dcr", 0.0) or 0.0)
            if d > 1.0:
                tot += (d - 1.0)
            elif not ck.get("is_ok", True):
                tot += 0.5
    return round(tot, 4)


def _extract_failing_checks(ev: Dict[str, Any]) -> Tuple[str, List[str]]:
    aud = ev.get("audit") or {}
    gov_chk = str(aud.get("governing_check") or "")
    fails: List[str] = []
    for ck in (ev.get("governing_checks") or []):
        if isinstance(ck, dict) and (not ck.get("is_ok", True) or float(ck.get("dcr", 0.0) or 0.0) > 1.0):
            fails.append(str(ck.get("name") or ""))
    gr = ev.get("governing_result")
    if isinstance(gr, dict):
        for ck in (gr.get("checks") or []):
            if isinstance(ck, dict) and (not ck.get("is_ok", True) or float(ck.get("dcr", 0.0) or 0.0) > 1.0):
                fails.append(str(ck.get("name") or ""))
    return gov_chk, fails


def _pick_governing_member_ids(
    ct: CustomTypeSpec,
    ev: Dict[str, Any],
    snap: Optional[StructuralModelSnapshot] = None,
    limit: int = 5,
) -> List[str]:
    """استخراج اعضای بحرانی (بیشترین D/C + نماینده مقاطع مختلف) برای جست‌وجوی فوق‌سریع و دقیق داخلی."""
    all_mids = list(ct.member_ids or [])
    if len(all_mids) <= limit:
        return all_mids
    rows = list(ev.get("member_results") or ev.get("members") or [])
    scored: List[Tuple[float, str, str]] = []
    id_set = set(all_mids)
    for r in rows:
        if not isinstance(r, dict):
            continue
        dcr = float(r.get("max_dcr", 0.0) or 0.0)
        cand_id = str(
            r.get("col_name") or r.get("beam_name") or r.get("brace_name")
            or r.get("cross_beam_name") or r.get("col_top_name") or ""
        )
        sec = str(r.get("section") or "")
        if cand_id in id_set:
            scored.append((dcr, cand_id, sec))
    scored.sort(key=lambda x: -x[0])
    picked: List[str] = []
    seen_sec: set = set()
    # ابتدا بحرانی‌ترین عضو هر مقطع متمایز (تا هم بیشترین نیرو و هم کوچک‌ترین ارتفاع تیر دیده شود!)
    for _, mid, sec in scored:
        if mid not in picked and (sec not in seen_sec or len(picked) == 0):
            picked.append(mid)
            seen_sec.add(sec)
            if len(picked) >= limit:
                break
    # همیشه کم‌ارتفاع‌ترین تیر (کوچک‌ترین d_mm) را هم در اعضای نمونه نگه دار تا قید «جا شدن در فضای آزاد جان» در حلقه رعایت شود!
    if snap is not None and ct.category in ("SIMPLE_WELDED", "SIMPLE_BOLTED", "RIGID_MOMENT"):
        shallowest_id = ""
        min_d = 1e9
        for mid in all_mids:
            bm = snap.beams.get(mid)
            if bm is not None and bm.section is not None and float(bm.section.d or 0.0) > 0.05:
                if float(bm.section.d) < min_d:
                    min_d = float(bm.section.d)
                    shallowest_id = mid
        if shallowest_id and shallowest_id not in picked:
            if len(picked) >= limit:
                picked[-1] = shallowest_id
            else:
                picked.append(shallowest_id)
    for _, mid, _ in scored:
        if len(picked) >= limit:
            break
        if mid not in picked:
            picked.append(mid)
    return picked if picked else all_mids[:limit]


def _make_fast_evaluator(
    snap: StructuralModelSnapshot,
    design_params: DesignParameters,
    ct: CustomTypeSpec,
    gov_mids: List[str],
    sp_initial: Dict[str, Any],
    conn_results: Optional[Dict[str, Any]] = None,
    shared_cache: Optional[Dict[str, Any]] = None,
):
    """
    سازنده ارزیاب فوق‌سریع برای حلقه داخلی Auto-Fix در کل ۸ خانواده:
      • BRACING_GUSSET: توپولوژی کل سازه (detect_all_braced_topologies) فقط ۱ بار محاسبه و کش می‌شود (۱۰۰× سریع‌تر!)
      • SIMPLE_WELDED / SIMPLE_BOLTED: تقاضای انتهاها فقط ۱ بار استخراج شده و در حلقه مستقیم کنترل می‌شود (۱۰۰× سریع‌تر!)
      • سایر خانواده‌ها: کنترل داخلی روی ۱–۲ عضو بحرانی اجرا شده و در انتها روی ۱۰۰٪ اعضا تأیید می‌گردد.
    """
    from design.custom_types_batch import _evaluate_one_custom_type
    cache = shared_cache if shared_cache is not None else {}

    if ct.category == "BRACING_GUSSET":
        from design.bracing import design_seismic_brace_connection, detect_all_braced_topologies
        from design.custom_bracing import _find_brace_hosts, _spec_to_config, default_bracing_spec

        if "bracing_topo" not in cache:
            cache["bracing_topo"] = detect_all_braced_topologies(snap, story_filter="ALL")
        topo_cached = cache["bracing_topo"]
        host_tuples = []
        for mid in gov_mids:
            br = snap.braces.get(mid)
            if br is None or br.section is None or br.section.area <= 0:
                continue
            col_o, bm_o, auto_tk, is_x = _find_brace_hosts(snap, br, topo_cached)
            host_tuples.append((br, col_o, bm_o, auto_tk, is_x))

        def _eval_br_fast(cand_sp: Dict[str, Any]) -> Dict[str, Any]:
            sp = default_bracing_spec(ct.sub_type)
            sp.update({k: v for k, v in cand_sp.items() if v is not None})
            cfg = _spec_to_config(sp, use_overrides=True)
            tk_cfg = str(sp.get("topology_kind", "AUTO") or "AUTO").upper()
            gov_res = None
            gov_dcr = -1.0
            ok_c, ng_c = 0, 0
            tot_w = 0.0
            for br, col_o, bm_o, auto_tk, is_x in host_tuples:
                tk_use = auto_tk if tk_cfg == "AUTO" else tk_cfg
                res = design_seismic_brace_connection(
                    brace=br, params=design_params, cfg=cfg,
                    col=None if tk_use == "CHEVRON" else col_o,
                    beam=None if tk_use == "COL_ONLY" else bm_o,
                    topology_kind=tk_use, is_x_brace=is_x,
                )
                tot_w += float(res.weight_steel_kg or 0.0)
                if res.is_ok:
                    ok_c += 1
                else:
                    ng_c += 1
                if float(res.max_dcr) > gov_dcr or gov_res is None:
                    gov_dcr = float(res.max_dcr)
                    gov_res = res
            n_ch = len(host_tuples)
            all_ok = (n_ch > 0 and ng_c == 0)
            return {
                "spec": sp,
                "audit": {
                    "checked_count": n_ch,
                    "ok_count": ok_c,
                    "ng_count": ng_c,
                    "max_dcr": round(max(0.0, gov_dcr), 3),
                    "is_ok": all_ok,
                    "real_is_ok": all_ok,
                    "governing_check": gov_res.governing_check if gov_res else "-",
                    "weight_kg_avg": round(tot_w / max(1, n_ch), 1),
                },
                "governing_result": gov_res.to_dict() if gov_res else None,
            }
        return _eval_br_fast

    if ct.category == "SIMPLE_WELDED":
        from design.custom_simple_welded import (
            _collect_demands_for_custom_type,
            _is_valid_steel_beam,
            build_fixed_simple_welded_result,
            normalize_simple_welded_spec,
        )
        from design.simple_welded import verify_fixed_simple_design_on_member

        tmp_sub = copy.deepcopy(ct)
        tmp_sub.member_ids = list(gov_mids)
        first_bm = next((snap.beams[bid] for bid in gov_mids if bid in snap.beams and _is_valid_steel_beam(snap.beams[bid])), None)
        if first_bm is not None and first_bm.section is not None:
            s0 = first_bm.section
            d0, bf0, tf0, tw0 = s0.d * 1000.0, s0.bf * 1000.0, s0.tf * 1000.0, s0.tw * 1000.0
        else:
            d0, bf0, tf0, tw0 = 240.0, 120.0, 9.8, 6.2
        sp0_norm = normalize_simple_welded_spec(sp_initial, sub_type=ct.sub_type, d_mm=d0, bf_mm=bf0, tf_mm=tf0, tw_mm=tw0)
        cached_demands, _ = _collect_demands_for_custom_type(snap, tmp_sub, sp0_norm)

        def _eval_sw_fast(cand_sp: Dict[str, Any]) -> Dict[str, Any]:
            sp_n = normalize_simple_welded_spec(cand_sp, sub_type=ct.sub_type, d_mm=d0, bf_mm=bf0, tf_mm=tf0, tw_mm=tw0)
            gov_res = None
            gov_dcr = -1.0
            gov_txt = "-"
            n_ok, n_ng = 0, 0
            for dm in cached_demands:
                res_i = build_fixed_simple_welded_result(dm, sp_n, type_id=ct.type_id)
                v_i = verify_fixed_simple_design_on_member(res_i, dm)
                dcr_i = round(max(float(res_i.max_dcr), float(v_i["dcr"])), 3)
                ok_i = bool(res_i.all_checks_ok) and bool(v_i["is_ok"])
                if ok_i:
                    n_ok += 1
                else:
                    n_ng += 1
                if dcr_i > gov_dcr or gov_res is None:
                    gov_dcr = dcr_i
                    gov_res = res_i
                    wc = max(res_i.checks, key=lambda c: (0 if c.is_ok else 100.0) + float(c.dcr)) if res_i.checks else None
                    gov_txt = v_i["fail_reason"] or (wc.name if wc else "-")
            n_ch = len(cached_demands)
            all_ok = (n_ch > 0 and n_ng == 0)
            return {
                "spec": sp_n,
                "audit": {
                    "checked_count": n_ch, "ok_count": n_ok, "ng_count": n_ng,
                    "max_dcr": round(max(0.0, gov_dcr), 3), "is_ok": all_ok, "real_is_ok": all_ok,
                    "governing_check": gov_txt,
                },
                "governing_checks": [c.to_dict() for c in gov_res.checks] if gov_res else [],
            }
        return _eval_sw_fast

    if ct.category == "SIMPLE_BOLTED":
        from design.custom_simple_bolted import (
            _collect_demands_for_bolted_type,
            _is_valid_steel_beam,
            build_fixed_simple_bolted_result,
            normalize_simple_bolted_spec,
        )
        from design.simple_bolted import verify_fixed_bolted_design_on_member

        tmp_sub = copy.deepcopy(ct)
        tmp_sub.member_ids = list(gov_mids)
        first_bm = next((snap.beams[bid] for bid in gov_mids if bid in snap.beams and _is_valid_steel_beam(snap.beams[bid])), None)
        if first_bm is not None and first_bm.section is not None:
            s0 = first_bm.section
            d0, bf0, tf0, tw0 = s0.d * 1000.0, s0.bf * 1000.0, s0.tf * 1000.0, s0.tw * 1000.0
        else:
            d0, bf0, tf0, tw0 = 240.0, 120.0, 9.8, 6.2
        sp0_norm = normalize_simple_bolted_spec(sp_initial, sub_type=ct.sub_type, d_mm=d0, bf_mm=bf0, tf_mm=tf0, tw_mm=tw0)
        cached_demands, _ = _collect_demands_for_bolted_type(snap, tmp_sub, sp0_norm)

        def _eval_sb_fast(cand_sp: Dict[str, Any]) -> Dict[str, Any]:
            sp_n = normalize_simple_bolted_spec(cand_sp, sub_type=ct.sub_type, d_mm=d0, bf_mm=bf0, tf_mm=tf0, tw_mm=tw0)
            gov_res = None
            gov_dcr = -1.0
            gov_txt = "-"
            n_ok, n_ng = 0, 0
            for dm in cached_demands:
                res_i = build_fixed_simple_bolted_result(dm, sp_n, type_id=ct.type_id)
                v_i = verify_fixed_bolted_design_on_member(res_i, dm)
                dcr_i = round(max(float(res_i.max_dcr), float(v_i["dcr"])), 3)
                ok_i = bool(res_i.all_checks_ok) and bool(v_i["ok"])
                if ok_i:
                    n_ok += 1
                else:
                    n_ng += 1
                if dcr_i > gov_dcr or gov_res is None:
                    gov_dcr = dcr_i
                    gov_res = res_i
                    wc = max(res_i.checks, key=lambda c: (0 if c.is_ok else 100.0) + float(c.dcr)) if res_i.checks else None
                    gov_txt = (v_i["reasons"][0] if v_i.get("reasons") else "") or (wc.name if wc else "-")
            n_ch = len(cached_demands)
            all_ok = (n_ch > 0 and n_ng == 0)
            return {
                "spec": sp_n,
                "audit": {
                    "checked_count": n_ch, "ok_count": n_ok, "ng_count": n_ng,
                    "max_dcr": round(max(0.0, gov_dcr), 3), "is_ok": all_ok, "real_is_ok": all_ok,
                    "governing_check": gov_txt,
                },
                "governing_checks": [c.to_dict() for c in gov_res.checks] if gov_res else [],
            }
        return _eval_sb_fast

    def _eval_generic_fast(cand_sp: Dict[str, Any]) -> Dict[str, Any]:
        tmp_ct = copy.deepcopy(ct)
        tmp_ct.mode = "CHECK"
        tmp_ct.member_ids = list(gov_mids)
        tmp_ct.spec = copy.deepcopy(cand_sp)
        return _evaluate_one_custom_type(snap, design_params, tmp_ct, conn_results=conn_results)

    return _eval_generic_fast


def autofix_custom_type_ng(
    snap: StructuralModelSnapshot,
    design_params: DesignParameters,
    ct: CustomTypeSpec,
    conn_results: Optional[Dict[str, Any]] = None,
    max_iters: int = 42,
    shared_cache: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    ⚡ Auto-Fix NG:
      اصلاح حداقلی و فوق‌سریع پارامتر بحرانی یک تیپ NG بدون دست‌کاری بقیه ابعاد مصوب کاربر!
      • کش یک‌باره توپولوژی مهاربندها و تقاضای تیرهای مفصلی + جست‌وجوی داخلی روی ۱–۲ عضو بحرانی
      • تأیید نهایی روی ۱۰۰٪ اعضای منتسب‌شده به تیپ + گزارش دقیق پارامترهای اصلاح‌شده و Δوزن اقتصادی
    """
    from design.custom_types_batch import _evaluate_one_custom_type

    if not (ct.member_ids or []):
        return {
            "type_id": ct.type_id,
            "category": ct.category,
            "status": "SKIPPED",
            "fixed": False,
            "message": "هیچ عضوی به این تیپ منتسب نشده است.",
            "changes": [],
        }

    orig_mode = ct.mode
    ev0 = _evaluate_one_custom_type(snap, design_params, ct, conn_results=conn_results)
    sp_before = copy.deepcopy(ev0.get("spec") if isinstance(ev0.get("spec"), dict) else dict(ct.spec or {}))
    aud0 = dict(ev0.get("audit") or {})
    dcr0 = round(float(aud0.get("max_dcr", 0.0) or 0.0), 3)
    ok0 = bool(aud0.get("real_is_ok", aud0.get("is_ok", False)))
    ng0 = int(aud0.get("ng_count", 0) or 0)

    ct.spec = copy.deepcopy(sp_before)
    ct.audit_summary = copy.deepcopy(aud0)
    w_before = estimate_custom_type_weight(ct, snap)

    if ok0 and dcr0 <= 1.0005:
        return {
            "type_id": ct.type_id,
            "category": ct.category,
            "category_fa": CUSTOM_TYPE_CATEGORIES[ct.category]["title_fa"],
            "status": "ALREADY_OK",
            "fixed": True,
            "before_dcr": dcr0,
            "after_dcr": dcr0,
            "before_ok_count": int(aud0.get("ok_count", 0) or 0),
            "after_ok_count": int(aud0.get("ok_count", 0) or 0),
            "checked_count": int(aud0.get("checked_count", 0) or 0),
            "changes": [],
            "weight_before": w_before,
            "weight_after": w_before,
            "weight_delta": compare_weight_delta(w_before, w_before),
            "spec": sp_before,
            "audit": aud0,
            "message": f"تیپ «{ct.type_id}» هم‌اکنون قبول است (Max D/C = {dcr0:.3f}).",
        }

    gov_mids = _pick_governing_member_ids(ct, ev0, snap=snap, limit=5)
    fast_eval = _make_fast_evaluator(
        snap, design_params, ct, gov_mids, sp_before,
        conn_results=conn_results, shared_cache=shared_cache,
    )

    cur_sp = copy.deepcopy(sp_before)
    cur_ev = fast_eval(cur_sp)
    cur_aud = dict(cur_ev.get("audit") or {})
    cur_dcr = round(float(cur_aud.get("max_dcr", dcr0) or dcr0), 3)
    cur_ng = int(cur_aud.get("ng_count", ng0) or 0)
    cur_ok = bool(cur_aud.get("real_is_ok", cur_aud.get("is_ok", False)))
    cur_sum_ex = _calc_sum_excess_dcr(cur_ev)
    steps_taken = 0

    for _it in range(max(1, int(max_iters))):
        if cur_ok and cur_dcr <= 1.0005:
            break
        gov_name, fail_names = _extract_failing_checks(cur_ev)
        cands = _propose_minimal_candidates(ct.category, ct.sub_type, cur_sp, gov_name, fail_names)
        if not cands:
            break

        best_cand = None
        best_score = None
        best_ev = None

        for _tag, cand_sp in cands[:18]:
            try:
                ev_c = fast_eval(cand_sp)
            except Exception:
                continue
            aud_c = dict(ev_c.get("audit") or {})
            dcr_c = round(float(aud_c.get("max_dcr", 999.0) or 999.0), 3)
            ng_c = int(aud_c.get("ng_count", 999) or 0)
            ok_c = bool(aud_c.get("real_is_ok", aud_c.get("is_ok", False)))
            sum_ex_c = _calc_sum_excess_dcr(ev_c)

            improved = (
                (ok_c and not cur_ok)
                or (ng_c < cur_ng)
                or (dcr_c < cur_dcr - 0.001)
                or (dcr_c <= cur_dcr + 0.005 and sum_ex_c < cur_sum_ex - 0.001)
            )
            if not improved:
                continue

            tmp_w_ct = copy.deepcopy(ct)
            tmp_w_ct.spec = cand_sp
            tmp_w_ct.audit_summary = aud_c
            w_c = estimate_custom_type_weight(tmp_w_ct, snap)
            score = (
                0 if ok_c else 1,
                ng_c,
                round(dcr_c, 3),
                round(sum_ex_c, 3),
                float(w_c.get("unit_weight_kg", 0.0)),
            )
            if best_score is None or score < best_score:
                best_score = score
                best_cand = (cand_sp, dcr_c, ng_c, ok_c, sum_ex_c)
                best_ev = ev_c

        if best_cand is None or best_ev is None:
            break

        cur_sp, cur_dcr, cur_ng, cur_ok, cur_sum_ex = best_cand
        cur_ev = best_ev
        steps_taken += 1

    # تأیید نهایی روی ۱۰۰٪ اعضای منتسب‌شده به تیپ (با حفظ mode اصلی کاربر)
    ct.mode = orig_mode
    ct.spec = copy.deepcopy(cur_sp)
    ev_final = _evaluate_one_custom_type(snap, design_params, ct, conn_results=conn_results)
    aud_final = dict(ev_final.get("audit") or {})
    ct.spec = dict(ev_final.get("spec") or cur_sp)
    ct.audit_summary = aud_final
    w_after = estimate_custom_type_weight(ct, snap)
    w_delta = compare_weight_delta(w_before, w_after)
    changes = _describe_spec_diff(sp_before, ct.spec)
    after_dcr = round(float(aud_final.get("max_dcr", cur_dcr) or cur_dcr), 3)
    fixed_ok = bool(aud_final.get("real_is_ok", aud_final.get("is_ok", False)))

    status = "FIXED" if fixed_ok else ("IMPROVED" if (after_dcr < dcr0 - 0.005 or len(changes) > 0) else "UNCHANGED")
    return {
        "type_id": ct.type_id,
        "category": ct.category,
        "category_fa": CUSTOM_TYPE_CATEGORIES[ct.category]["title_fa"],
        "status": status,
        "fixed": fixed_ok,
        "steps": steps_taken,
        "before_dcr": dcr0,
        "after_dcr": after_dcr,
        "before_ok_count": int(aud0.get("ok_count", 0) or 0),
        "after_ok_count": int(aud_final.get("ok_count", 0) or 0),
        "checked_count": int(aud_final.get("checked_count", 0) or 0),
        "governing_check_after": str(aud_final.get("governing_check") or "-"),
        "changes": changes,
        "weight_before": w_before,
        "weight_after": w_after,
        "weight_delta": w_delta,
        "spec": ct.spec,
        "audit": aud_final,
        "message": (
            f"✔ تیپ «{ct.type_id}» با {len(changes)} اصلاح حداقلی قبول شد (D/C: {dcr0:.3f} → {after_dcr:.3f} | Δوزن: {w_delta['delta_total_kg']:+.1f} kg)."
            if fixed_ok
            else (
                f"⚠ تیپ «{ct.type_id}» بهبود یافت (D/C: {dcr0:.3f} → {after_dcr:.3f}) ولی هنوز نیازمند بررسی دستی است."
                if status == "IMPROVED"
                else f"ℹ پارامتر قابل ارتقای بیشتری برای تیپ «{ct.type_id}» در محدوده استاندارد یافت نشد."
            )
        ),
    }


def autofix_all_ng_custom_types(
    snap: StructuralModelSnapshot,
    design_params: DesignParameters,
    registry: CustomTypeRegistry,
    category_filter: str = "ALL",
    conn_results: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """اجرای یکجای ⚡ Auto-Fix NG روی تمام تیپ‌های NG در خانواده فعال یا کل ۸ خانواده (با کش مشترک)."""
    cf = str(category_filter or "ALL").strip().upper()
    shared_cache: Dict[str, Any] = {}
    results: List[Dict[str, Any]] = []
    fixed_cnt = 0
    improved_cnt = 0
    already_ok_cnt = 0
    unchanged_cnt = 0
    tot_before_kg = 0.0
    tot_after_kg = 0.0

    for ct in sorted(registry.types.values(), key=lambda x: (x.category, x.type_id)):
        if cf not in ("", "ALL") and ct.category != cf:
            continue
        if not (ct.member_ids or []):
            continue
        if str(ct.mode or "CHECK").upper() == "AS_SPECIFIED":
            continue
        r = autofix_custom_type_ng(
            snap, design_params, ct,
            conn_results=conn_results, shared_cache=shared_cache,
        )
        results.append(r)
        st = r.get("status", "")
        if st == "FIXED":
            fixed_cnt += 1
        elif st == "IMPROVED":
            improved_cnt += 1
        elif st == "ALREADY_OK":
            already_ok_cnt += 1
        else:
            unchanged_cnt += 1
        tot_before_kg += float((r.get("weight_before") or {}).get("total_weight_kg", 0.0) or 0.0)
        tot_after_kg += float((r.get("weight_after") or {}).get("total_weight_kg", 0.0) or 0.0)

    dt = round(tot_after_kg - tot_before_kg, 1)
    dp = round((dt / tot_before_kg) * 100.0, 1) if tot_before_kg > 1e-6 else 0.0
    return {
        "category_filter": cf,
        "processed_count": len(results),
        "fixed_count": fixed_cnt,
        "improved_count": improved_cnt,
        "already_ok_count": already_ok_cnt,
        "unchanged_count": unchanged_cnt,
        "total_weight_before_kg": round(tot_before_kg, 1),
        "total_weight_after_kg": round(tot_after_kg, 1),
        "total_weight_delta_kg": dt,
        "total_weight_delta_pct": dp,
        "items": results,
    }
