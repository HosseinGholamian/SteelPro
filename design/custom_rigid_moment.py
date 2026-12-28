# -*- coding: utf-8 -*-
"""
design/custom_rigid_moment.py
فاز ۷-۳: تیپ‌ساز و کنترلر دقیق اتصالات صلب (WFP / BFP / RBS / TREE_SPLICE):
  • ورود کامل و دستی جزئیات هر ۴ خانواده صلب:
      - WFP: ورق بالا (b1, b2 پخ ۳۰°، t, L, lp, aw، طول مؤثر جوش طولی)، ورق پایین (b3, t, L, x_gap, aw، طول جوش) و نبشی دوبل جان (ساق، ضخامت، طول، جوش سمت تیر awA و ستون awB)
      - BFP: ورق بال (t, b_beam, b_col, b_bot, L)، پیچ‌های بال (سایز، رده، تعداد ردیف، گام، گیج، فاصله لبه) و ورق جان پیچی + جوش به ستون
      - RBS: ابعاد برش کاهشی (a, b, c, R)، سوراخ دسترسی جوش و اتصال جان (پیچی ۱ یا ۲ ستونه / جوشی CJP)
      - TREE_SPLICE: طول دستک، ورق بال بیرونی و ۲ ورق داخلی، پیچ‌های بال هر سمت و وصله جان + ورق اتصال به ستون
  • کنترل دسته‌ای تک‌تک تیرهای منتسب به تیپ با طول آزاد، بار ثقلی و مشخصات واقعی ETABS (حالت ظرفیتی Mpr یا نیروی مستقیم LRFD)
  • تزریق مستقیم به TypificationSummary پروژه جهت خروجی بی‌واسطه DXF (sheet_connections.py)، Word، BOM و مدل بومی Tekla (conn_rigid_native.py)
"""

from __future__ import annotations

import copy
import math
from typing import Any, Dict, List, Optional, Tuple

from config.catalogs import BOLT_CATALOG, get_fillet_weld_limits_m
from config.project_config import DesignParameters
from core.custom_types import CustomTypeRegistry, CustomTypeSpec
from core.models import BeamData, StructuralModelSnapshot
from design.base import (
    CheckItem,
    ConnectionDesignResult,
    calc_bolt_bearing_tearout,
    calc_bolt_shear_capacity,
    calc_fillet_weld_strength_per_m,
    compute_beam_seismic_demands,
    compute_beam_web_shear_capacity,
    get_beam_sec_and_mat,
    get_bolt_properties,
    get_plate_fy_fu,
    get_weld_fue,
    round_up_mm,
)
from grouping.typifier import (
    ConnectionTypeGroup,
    ConnectionTypifier,
    TypificationSummary,
)


def _r5(val: float, min_v: float = 0.0) -> float:
    return max(min_v, round(float(val) / 5.0) * 5.0)


def _check_flange_net_f13(sec_b: Any, mat_b: Any, dh_std_m: float, mf_knm: float, is_seismic: bool) -> CheckItem:
    afg = sec_b.bf * sec_b.tf
    dh_net = dh_std_m + 0.002
    afn = max(1e-6, (sec_b.bf - 2.0 * dh_net) * sec_b.tf)
    yt = 1.0 if (mat_b.fy / max(1.0, mat_b.fu)) <= 0.80 + 1e-6 else 1.1
    lhs = mat_b.fu * afn
    rhs = yt * mat_b.fy * afg
    if is_seismic:
        return CheckItem(
            "ضابطه عدم گسیختگی مقطع خالص بال تیر (Yt·Fy·Afg ≤ Fu·Afn)",
            "10-2-6-13-1 / F13.1",
            round(rhs, 1), round(lhs, 1), "kN",
            f"Fu·Afn/Yt·Fy·Afg = {lhs/max(1e-6, rhs):.2f} (Afn/Afg={afn/afg:.2f})",
        )
    if lhs >= rhs - 1e-6:
        phi_mn = 0.90 * mat_b.fy * sec_b.z33
        return CheckItem("گسیختگی مقطع خالص بال کششی تیر (F13.1)", "10-2-6-13-1", round(mf_knm, 1), round(phi_mn, 1), "kN·m", "بدون کاهش مقطع")
    phi_mn_red = 0.90 * (mat_b.fu * afn / max(1e-9, afg)) * sec_b.s33
    return CheckItem("گسیختگی مقطع خالص بال کششی تیر (F13.1)", "10-2-6-13-1", round(mf_knm, 1), round(phi_mn_red, 1), "kN·m", f"Afn/Afg={afn/afg:.2f}")


def _calc_flange_block_shear(sec_b: Any, mat_b: Any, n_rows: int, s_m: float, le_l_m: float, le_t_m: float, dh_std_m: float, phi_u: float) -> float:
    len_sh = (max(1, n_rows) - 1) * s_m + le_l_m
    agv = 2.0 * len_sh * sec_b.tf
    anv = 2.0 * max(0.0, len_sh - (max(1, n_rows) - 0.5) * dh_std_m) * sec_b.tf
    ant = 2.0 * max(0.0, le_t_m - 0.5 * dh_std_m) * sec_b.tf
    return phi_u * (min(0.6 * mat_b.fy * agv, 0.6 * mat_b.fu * anv) + 1.0 * mat_b.fu * ant)


def default_rigid_spec(
    sub_type: str = "WFP",
    d_mm: float = 360.0,
    bf_mm: float = 170.0,
    tf_mm: float = 12.7,
    tw_mm: float = 8.0,
) -> Dict[str, Any]:
    """تولید مشخصات اجرایی اولیه متناسب با مقطع تیر برای هر ۴ نوع اتصال صلب."""
    st = str(sub_type or "WFP").strip().upper()
    d = max(140.0, float(d_mm or 360.0))
    bf = max(80.0, float(bf_mm or 170.0))
    tf = max(6.0, float(tf_mm or 12.7))
    tw = max(4.5, float(tw_mm or 8.0))
    h_web = max(100.0, _r5(d - 2.0 * tf - 50.0, 100.0))

    common: Dict[str, Any] = {
        "sub_type": st,
        "ductility": "IMF" if st == "WFP" else "SMF",
        "plate_steel": "ST37",
        "electrode": "E70",
        "bolt_grade": "10.9",
        "capacity_design": True,
        "direct_Mu_kNm": round(0.65 * 0.90 * 240.0 * (bf * tf * (d - tf)) / 1e6, 1),
        "direct_Vu_kN": round(0.30 * 0.60 * 240.0 * d * tw / 1000.0, 1),
    }

    if st == "WFP":
        b1 = max(60.0, _r5(bf - 30.0, 60.0))
        b2 = _r5(1.33 * bf, b1 + 20.0)
        b3 = _r5(bf + 40.0, bf + 20.0)
        lp = _r5(((b2 - b1) * 0.5) / math.tan(math.radians(30.0)) + 25.0, 45.0)
        L_pl = max(240.0, _r5(max(lp + 200.0, 0.90 * d), 240.0))
        aw_f = max(6.0, min(14.0, math.floor(tf - 1.0)))
        common.update({
            "t_top_mm": max(12.0, _r5(tf + 4.0, 12.0)),
            "b1_mm": b1,
            "b2_mm": b2,
            "L_top_mm": L_pl,
            "lp_mm": lp,
            "aw_top_mm": aw_f,
            "lw_top_mm": round(max(100.0, L_pl - lp), 1),
            "weld_top_to_col": "CJP",
            "t_bot_mm": max(12.0, _r5(tf + 4.0, 12.0)),
            "b3_mm": b3,
            "L_bot_mm": L_pl,
            "x_gap_bot_mm": 20.0,
            "aw_bot_mm": aw_f,
            "lw_bot_mm": round(max(100.0, L_pl - 20.0), 1),
            "weld_bot_to_col": "CJP",
            "web_leg_mm": 80.0,
            "web_t_mm": 8.0,
            "web_L_mm": max(120.0, _r5(0.65 * d, 120.0)),
            "web_awa_mm": 6.0,
            "web_awb_mm": 6.0,
        })
    elif st == "BFP":
        db = 24.0 if bf >= 160.0 else 20.0
        b_sz = "M24" if db >= 24.0 else "M20"
        s_r = _r5(3.0 * db, 60.0)
        le_l = _r5(max(1.75 * db, 35.0), 35.0)
        n_rows = 4
        L_pl = _r5(15.0 + 2.0 * le_l + (n_rows - 1) * s_r, 240.0)
        g_cols = _r5(max(tw + 70.0, 0.55 * bf), 75.0)
        common.update({
            "t_plate_mm": max(15.0, _r5(tf + 6.0, 15.0)),
            "b_top_beam_mm": round(bf, 1),
            "b_top_col_mm": round(bf, 1),
            "b_bot_mm": round(bf, 1),
            "L_plate_mm": L_pl,
            "bolt_type": b_sz,
            "bolt_rows": n_rows,
            "s_rows_mm": s_r,
            "gage_cols_mm": min(bf - 45.0, g_cols),
            "le_long_mm": le_l,
            "plate_weld_to_col": "CJP",
            "web_h_mm": h_web,
            "web_b_mm": 120.0,
            "web_t_mm": max(10.0, math.ceil(tw / 2.0) * 2.0),
            "web_bolt_type": "M20",
            "web_bolt_rows": max(2, min(6, int((h_web - 70.0) // 65.0) + 1)),
            "web_bolt_cols": 1,
            "web_s_mm": 65.0,
            "web_le_mm": 35.0,
            "web_aw_mm": 8.0,
        })
    elif st == "RBS":
        a_mm = _r5(0.60 * bf, 50.0)
        b_mm = _r5(0.75 * d, 120.0)
        c_mm = _r5(0.20 * bf, 15.0)
        common.update({
            "a_mm": a_mm,
            "b_mm": b_mm,
            "c_mm": c_mm,
            "flange_weld_to_col": "CJP",
            "wah_h_mm": max(20.0, _r5(max(tf, 20.0), 20.0)),
            "wah_l_mm": max(40.0, _r5(max(1.5 * tf, 40.0), 40.0)),
            "web_mode": "BOLTED_1COL",
            "web_h_mm": h_web,
            "web_b_mm": 115.0,
            "web_t_mm": max(10.0, math.ceil(tw / 2.0) * 2.0),
            "web_bolt_type": "M20",
            "web_bolt_rows": max(2, min(6, int((h_web - 70.0) // 65.0) + 1)),
            "web_bolt_cols": 1,
            "web_s_mm": 65.0,
            "web_le_mm": 35.0,
            "web_aw_mm": 8.0,
        })
    else:
        # TREE_SPLICE
        db = 22.0 if bf >= 150.0 else 20.0
        b_sz = "M22" if db >= 22.0 else "M20"
        w_in = max(35.0, _r5(0.5 * (bf - tw - 24.0), 35.0))
        common.update({
            "stub_length_mm": max(600.0, _r5(d + 400.0, 600.0)),
            "tp_top_mm": max(12.0, _r5(tf + 2.0, 12.0)),
            "width_top_mm": round(bf, 1),
            "tp_bottom_mm": max(10.0, _r5(tf, 10.0)),
            "width_bottom_each_mm": w_in,
            "bolt_type": b_sz,
            "rows_per_side": 4,
            "s_bolt_mm": _r5(3.0 * db, 60.0),
            "le_bolt_mm": _r5(1.75 * db, 35.0),
            "web_splice_t_mm": max(8.0, math.ceil(tw / 2.0) * 2.0),
            "web_splice_h_mm": h_web,
            "web_bolt_type": "M20",
            "web_bolt_rows": max(2, min(6, int((h_web - 70.0) // 65.0) + 1)),
            "web_bolt_cols": 2,
            "web_s_mm": 65.0,
            "web_le_mm": 35.0,
            "col_tab_t_mm": max(10.0, math.ceil(tw / 2.0) * 2.0),
            "col_tab_aw_mm": 8.0,
        })

    return common


def normalize_rigid_spec(
    raw: Optional[Dict[str, Any]],
    sub_type: str = "WFP",
    d_mm: float = 360.0,
    bf_mm: float = 170.0,
    tf_mm: float = 12.7,
    tw_mm: float = 8.0,
) -> Dict[str, Any]:
    st = str(sub_type or (raw.get("sub_type") if isinstance(raw, dict) else "WFP") or "WFP").strip().upper()
    if st not in ("WFP", "BFP", "RBS", "TREE_SPLICE"):
        st = "WFP"
    out = default_rigid_spec(st, d_mm, bf_mm, tf_mm, tw_mm)
    if not raw or not isinstance(raw, dict):
        return out

    str_keys = ("ductility", "plate_steel", "electrode", "bolt_grade", "bolt_type", "web_bolt_type",
                "weld_top_to_col", "weld_bot_to_col", "plate_weld_to_col", "flange_weld_to_col", "web_mode")
    int_keys = ("bolt_rows", "web_bolt_rows", "web_bolt_cols", "rows_per_side")
    bool_keys = ("capacity_design",)

    for k, v in raw.items():
        if k not in out or v is None or v == "":
            continue
        if k in bool_keys:
            out[k] = bool(v)
        elif k in str_keys:
            out[k] = str(v).strip().upper()
        elif k in int_keys:
            try:
                out[k] = max(1, int(float(v)))
            except Exception:
                pass
        else:
            try:
                out[k] = max(0.0, float(v))
            except Exception:
                pass

    out["sub_type"] = st
    return out


def _check_single_rigid_beam(
    beam: BeamData,
    design_params: DesignParameters,
    spec: Dict[str, Any],
    type_id: str,
) -> ConnectionDesignResult:
    """کنترل کامل آیین‌نامه‌ای یک تیر تحت مشخصات دستی اتصال صلب (WFP / BFP / RBS / TREE_SPLICE)."""
    sec, mat = get_beam_sec_and_mat(beam, design_params)
    dp = copy.deepcopy(design_params)
    st_pl = str(spec.get("plate_steel", "ST37")).upper()
    if "52" in st_pl or "360" in st_pl:
        dp.plate_material_name = "ST52"
        dp.plate_fy_mpa, dp.plate_fu_mpa = 360.0, 520.0
    else:
        dp.plate_material_name = "ST37"
        dp.plate_fy_mpa, dp.plate_fu_mpa = 240.0, 370.0
    dp.electrode = str(spec.get("electrode", "E70")).upper()
    dp.bolt_grade = str(spec.get("bolt_grade", "10.9")).upper()

    fy_p, fu_p = get_plate_fy_fu(dp)
    fue = get_weld_fue(dp)
    fy_b, fu_b = mat.fy, mat.fu
    d_m, bf_m, tf_m, tw_m = sec.d, sec.bf, sec.tf, sec.tw
    duc = str(spec.get("ductility", "SMF")).upper()
    cap_design = bool(spec.get("capacity_design", True))
    phi_y = 1.00 if cap_design else 0.90
    phi_u = 0.90 if cap_design else 0.75
    vn_beam, cv1, _ = compute_beam_web_shear_capacity(sec, mat)

    conn_type = str(spec.get("sub_type", "WFP")).upper()
    checks: List[CheckItem] = []
    warnings: List[str] = []
    if not cap_design:
        warnings.append("حالت نیروی مستقیم (LRFD فصل ۱۰-۲: φy=0.90, φu=0.75) روی این تیپ فعال است.")

    def _eval_bolted_web_tab(
        vf_kn: float,
        h_mm: float, b_mm: float, t_mm: float,
        b_sz: str, n_rows: int, n_cols: int, s_mm: float, le_mm: float, aw_mm: float,
        web_mode: str = "BOLTED_1COL",
    ) -> Tuple[Dict[str, Any], List[CheckItem]]:
        h_m = max(0.08, h_mm / 1000.0)
        b_m = max(0.07, b_mm / 1000.0)
        t_m = max(0.006, t_mm / 1000.0)
        aw_m = max(0.004, aw_mm / 1000.0)
        n_c = max(1, min(2, int(n_cols)))
        n_r = max(2, int(n_rows))
        n_tot = n_r * n_c
        bp = get_bolt_properties(b_sz, dp.bolt_grade, slip_critical=False)
        d_b, d_h = bp["d_m"], bp["hole_m"]
        s_m, le_m = max(0.045, s_mm / 1000.0), max(0.025, le_mm / 1000.0)
        w_chks: List[CheckItem] = []

        if web_mode == "CJP_WELDED_WEB":
            vn_cjp = (1.0 if cap_design else 0.90) * 0.60 * fy_b * (d_m - 2.0 * tf_m) * tw_m
            w_chks.append(CheckItem("جوش نفوذ کامل مستقیم جان تیر به ستون (CJP)", "10-3-7-3", round(vf_kn, 1), round(vn_cjp, 1), "kN"))
            w_dict = {
                "web_mode": "CJP_WELDED_WEB",
                "plate_height_mm": round(h_mm, 1), "plate_width_mm": round(b_mm, 1), "plate_thickness_mm": round(t_mm, 1),
                "bolt_type": f"{b_sz}(نصب)", "bolt_grade": dp.bolt_grade,
                "bolt_diameter_mm": round(d_b * 1000.0, 1), "bolt_hole_mm": round(d_h * 1000.0, 1),
                "bolt_count": n_tot, "bolt_rows": n_r, "bolt_cols": 1,
                "bolt_spacing_mm": round(s_mm, 1), "bolt_edge_mm": round(le_mm, 1),
                "weld_aw_mm": round(aw_mm, 1), "weld_spec": "CJP مستقیم جان + ورق نصب",
            }
            return w_dict, w_chks

        ex_m = max(0.04, 0.5 * b_m)
        # تحلیل الاستیک گروه پیچ جان تحت برش Vf و پیچش Vf*ex
        xs = [(-0.5 * s_m if i == 0 else 0.5 * s_m) for i in range(n_c)] if n_c == 2 else [0.0]
        ys = [(j - 0.5 * (n_r - 1)) * s_m for j in range(n_r)]
        ip = sum(x * x + y * y for x in xs for y in ys)
        ru_max = vf_kn / max(1, n_tot)
        if ip > 1e-7:
            tu_m = vf_kn * ex_m
            ru_max = max(
                math.hypot(tu_m * abs(y) / ip, (vf_kn / n_tot) + tu_m * abs(x) / ip)
                for x in xs for y in ys
            )
        rn_v = calc_bolt_shear_capacity(bp["area_m2"], bp["fnv_kn_m2"], ns=1, phi=phi_u)
        rn_bw, rn_tw, _ = calc_bolt_bearing_tearout(d_b, d_h, tw_m, fu_b, s_m, le_m, phi=phi_u)
        rn_bp, rn_tp, _ = calc_bolt_bearing_tearout(d_b, d_h, t_m, fu_p, s_m, le_m, phi=phi_u)
        rn_vy = (1.0 if cap_design else 1.0) * 0.60 * fy_p * h_m * t_m
        rn_vr = phi_u * 0.60 * fu_p * max(1e-5, (h_m - n_r * (d_h + 0.002)) * t_m)
        fv_w = vf_kn / max(0.05, 2.0 * h_m)
        fb_w = (3.0 * vf_kn * ex_m) / max(1e-4, h_m ** 2)
        fr_w = math.hypot(fv_w, fb_w)
        cap_w = calc_fillet_weld_strength_per_m(aw_m, fue, phi=phi_u)

        w_chks.extend([
            CheckItem(f"برش پیچ جان ({n_r}×{n_c} {b_sz}-{dp.bolt_grade})", "10-2-9-3", round(ru_max, 1), round(rn_v, 1), "kN/bolt", f"ex={ex_m*1000:.0f}mm"),
            CheckItem("لهیدگی و پارگی جان تیر / ورق جان", "10-2-9-3-10", round(ru_max, 1), round(min(rn_bw, rn_tw, rn_bp, rn_tp), 1), "kN/bolt"),
            CheckItem("تسلیم و گسیختگی برشی ورق جان", "10-2-9-4", round(vf_kn, 1), round(min(rn_vy, rn_vr), 1), "kN", f"PL {h_mm:.0f}×{b_mm:.0f}×{t_mm:.0f}"),
            CheckItem(f"جوش دوطرفه ورق جان به ستون (aw={aw_mm:.0f}mm)", "10-2-9-2", round(fr_w, 1), round(cap_w, 1), "kN/m", f"2×L={h_mm:.0f}mm"),
        ])
        w_dict = {
            "web_mode": "BOLTED_2COL" if n_c >= 2 else "BOLTED_1COL",
            "plate_steel": dp.plate_material_name,
            "plate_height_mm": round(h_mm, 1), "plate_width_mm": round(b_mm, 1), "plate_thickness_mm": round(t_mm, 1),
            "bolt_type": b_sz, "bolt_grade": dp.bolt_grade,
            "bolt_diameter_mm": round(d_b * 1000.0, 1), "bolt_hole_mm": round(d_h * 1000.0, 1),
            "bolt_count": n_tot, "bolt_rows": n_r, "bolt_cols": n_c,
            "bolt_gage_mm": round(s_mm, 1), "bolt_spacing_mm": round(s_mm, 1), "bolt_edge_mm": round(le_mm, 1),
            "weld_aw_mm": round(aw_mm, 1), "weld_ok": fr_w <= cap_w + 1e-6,
        }
        return w_dict, w_chks

    # ==========================================================================
    # ۱) WFP (ورق روسری جوشی با کنترل جداگانه جوش هر راستا + نبشی دوبل جان)
    # ==========================================================================
    if conn_type == "WFP":
        t_top = max(0.006, float(spec["t_top_mm"]) / 1000.0)
        b1 = max(0.050, float(spec["b1_mm"]) / 1000.0)
        b2 = max(b1, float(spec["b2_mm"]) / 1000.0)
        L_top = max(0.120, float(spec["L_top_mm"]) / 1000.0)
        lp = max(0.025, float(spec["lp_mm"]) / 1000.0)
        aw_top = max(0.004, float(spec["aw_top_mm"]) / 1000.0)
        lw_top_in = float(spec.get("lw_top_mm", 0.0) or 0.0) / 1000.0
        lw_top = min(max(0.02, L_top - 0.02), lw_top_in) if lw_top_in > 0.01 else max(0.02, L_top - lp)

        t_bot = max(0.006, float(spec["t_bot_mm"]) / 1000.0)
        b3 = max(bf_m + 0.010, float(spec["b3_mm"]) / 1000.0)
        L_bot = max(0.120, float(spec["L_bot_mm"]) / 1000.0)
        x_gap = max(0.010, float(spec["x_gap_bot_mm"]) / 1000.0)
        aw_bot = max(0.004, float(spec["aw_bot_mm"]) / 1000.0)
        lw_bot_in = float(spec.get("lw_bot_mm", 0.0) or 0.0) / 1000.0
        lw_bot = min(max(0.02, L_bot - 0.01), lw_bot_in) if lw_bot_in > 0.01 else max(0.02, L_bot - x_gap)

        sh = max(L_top, L_bot)
        dem = compute_beam_seismic_demands(beam, dp, sh_m=sh, ductility=duc)
        mf = dem.mf if cap_design else max(10.0, float(spec["direct_Mu_kNm"]))
        vf = dem.vf if cap_design else max(10.0, float(spec["direct_Vu_kN"]))
        tu = mf / max(0.05, d_m)

        w_cap_t = calc_fillet_weld_strength_per_m(aw_top, fue, phi=phi_u)
        w_cap_b = calc_fillet_weld_strength_per_m(aw_bot, fue, phi=phi_u)
        f_bm_t = min(1.0 * 0.6 * min(fy_p, fy_b) * min(tf_m, t_top), phi_u * 0.6 * min(fu_p, fu_b) * min(tf_m, t_top))
        f_bm_b = min(1.0 * 0.6 * min(fy_p, fy_b) * min(tf_m, t_bot), phi_u * 0.6 * min(fu_p, fu_b) * min(tf_m, t_bot))
        aw_min_t, aw_max_t = get_fillet_weld_limits_m(min(t_top, tf_m), max(t_top, tf_m))
        aw_min_b, aw_max_b = get_fillet_weld_limits_m(min(t_bot, tf_m), max(t_bot, tf_m))

        checks.extend([
            CheckItem("ظرفیت برشی جان تیر", "10-2-7-2", round(vf, 1), round(vn_beam, 1), "kN", f"Cv1={cv1:.2f}"),
            CheckItem("تسلیم کششی ورق بال بالا (Plate A)", "10-3-7-5 / 10-2-4-2", round(tu, 1), round(phi_y * fy_p * b1 * t_top, 1), "kN", f"PL {b1*1000:.0f}→{b2*1000:.0f}×{t_top*1000:.0f}"),
            CheckItem("تسلیم کششی ورق بال پایین (Plate B)", "10-3-7-5 / 10-2-4-2", round(tu, 1), round(phi_y * fy_p * b3 * t_bot, 1), "kN", f"PL {b3*1000:.0f}×{t_bot*1000:.0f}"),
            CheckItem("جوش طولی ورق بالا (۲ خط، بدون جوش عرضی)", "10-2-9-2", round(tu, 1), round(2.0 * lw_top * w_cap_t, 1), "kN", f"2×Lw={lw_top*1000:.0f}mm, aw={aw_top*1000:.0f}mm"),
            CheckItem("جوش طولی ورق پایین (۲ خط)", "10-2-9-2", round(tu, 1), round(2.0 * lw_bot * w_cap_b, 1), "kN", f"2×Lw={lw_bot*1000:.0f}mm, aw={aw_bot*1000:.0f}mm"),
            CheckItem("برش فلز پایه بال در امتداد جوش ورق بالا", "10-2-9-4", round(tu / (2.0 * lw_top), 1), round(f_bm_t, 1), "kN/m"),
            CheckItem("برش فلز پایه بال در امتداد جوش ورق پایین", "10-2-9-4", round(tu / (2.0 * lw_bot), 1), round(f_bm_b, 1), "kN/m"),
            CheckItem("حدود بعد جوش گوشه ورق بالا/پایین", "جدول ۱۰-۲-۹-۱", round(max(aw_top, aw_bot) * 1000.0, 1), round(min(aw_max_t, aw_max_b) * 1000.0, 1), "mm",
                      f"بالا:{aw_min_t*1000:.0f}..{aw_max_t*1000:.1f} | پایین:{aw_min_b*1000:.0f}..{aw_max_b*1000:.1f}",
                      passed=(aw_min_t - 1e-4 <= aw_top <= aw_max_t + 1e-4) and (aw_min_b - 1e-4 <= aw_bot <= aw_max_b + 1e-4)),
        ])

        # کنترل نبشی دوبل جان (جوش سمت تیر awA و جوش سمت ستون awB)
        leg_a = max(0.050, float(spec["web_leg_mm"]) / 1000.0)
        t_a = max(0.005, float(spec["web_t_mm"]) / 1000.0)
        L_a = max(0.080, float(spec["web_L_mm"]) / 1000.0)
        aw_wa = max(0.004, float(spec["web_awa_mm"]) / 1000.0)
        aw_wb = max(0.004, float(spec["web_awb_mm"]) / 1000.0)
        vn_ang = 2.0 * (1.0 if cap_design else 1.0) * 0.60 * fy_p * L_a * t_a
        # جوش سمت تیر (C-شکل تقریبی با خروج از مرکزیت leg/2) و سمت ستون (بلاجت)
        b_hor = max(0.030, leg_a - 0.015)
        lw_a_tot = L_a + 2.0 * b_hor
        fr_a = math.hypot((0.5 * vf) / lw_a_tot, (0.5 * vf * (0.65 * leg_a)) / max(1e-4, (L_a ** 2) / 4.0))
        fr_b = (vf / max(0.05, 2.0 * L_a)) * math.sqrt(1.0 + 12.96 * ((leg_a / max(0.05, L_a)) ** 2))
        cap_wa = calc_fillet_weld_strength_per_m(aw_wa, fue, phi=phi_u)
        cap_wb = calc_fillet_weld_strength_per_m(aw_wb, fue, phi=phi_u)
        checks.extend([
            CheckItem(f"تسلیم برشی نبشی دوبل جان (2L{leg_a*1000:.0f}×{t_a*1000:.0f}, L={L_a*1000:.0f})", "10-2-9-4", round(vf, 1), round(vn_ang, 1), "kN"),
            CheckItem(f"جوش نبشی جان به تیر (awA={aw_wa*1000:.0f}mm)", "10-2-9-2", round(fr_a, 1), round(cap_wa, 1), "kN/m"),
            CheckItem(f"جوش نبشی جان به ستون (awB={aw_wb*1000:.0f}mm)", "10-2-9-2", round(fr_b, 1), round(cap_wb, 1), "kN/m"),
        ])

        fl_dict = {
            "plate_steel": dp.plate_material_name,
            "plate_top": {
                "t_mm": round(t_top * 1000.0, 1), "b1_mm": round(b1 * 1000.0, 1), "b2_mm": round(b2 * 1000.0, 1),
                "L_req_mm": round(L_top * 1000.0, 1), "L_final_mm": round(L_top * 1000.0, 1),
                "lp_mm": round(lp * 1000.0, 1), "lw_eff_mm": round(lw_top * 1000.0, 1),
                "weld_aw_mm": round(aw_top * 1000.0, 1), "weld_to_col": str(spec.get("weld_top_to_col", "CJP")),
            },
            "plate_bottom": {
                "t_mm": round(t_bot * 1000.0, 1), "b3_mm": round(b3 * 1000.0, 1),
                "L_req_mm": round(L_bot * 1000.0, 1), "L_final_mm": round(L_bot * 1000.0, 1),
                "x_gap_mm": round(x_gap * 1000.0, 1), "lw_eff_mm": round(lw_bot * 1000.0, 1),
                "weld_aw_mm": round(aw_bot * 1000.0, 1), "weld_to_col": str(spec.get("weld_bot_to_col", "CJP")),
            },
        }
        wb_dict = {
            "selected_profile": f"L{int(round(leg_a*1000))}x{int(round(leg_a*1000))}x{int(round(t_a*1000))}",
            "leg_mm": round(leg_a * 1000.0, 1), "t_mm": round(t_a * 1000.0, 1),
            "length_mm": round(L_a * 1000.0, 1), "Vn_kN": round(vn_ang, 1),
            "awa_mm": round(aw_wa * 1000.0, 1), "awb_mm": round(aw_wb * 1000.0, 1),
            "weld_aw_mm": round(max(aw_wa, aw_wb) * 1000.0, 1),
        }
        geom_dict = {"L_real_m": round(dem.l_real, 3), "Lh_m": round(dem.lh, 3), "sh_mm": round(sh * 1000.0, 1)}

    # ==========================================================================
    # ۲) BFP (ورق روسری پیچی)
    # ==========================================================================
    elif conn_type == "BFP":
        t_pl = max(0.008, float(spec["t_plate_mm"]) / 1000.0)
        b_tb = max(0.070, float(spec["b_top_beam_mm"]) / 1000.0)
        b_tc = max(b_tb, float(spec["b_top_col_mm"]) / 1000.0)
        b_bt = max(0.070, float(spec["b_bot_mm"]) / 1000.0)
        L_pl = max(0.150, float(spec["L_plate_mm"]) / 1000.0)
        b_sz = str(spec["bolt_type"]).upper()
        n_rows = max(2, int(spec["bolt_rows"]))
        n_bolts = 2 * n_rows
        s_rows = max(0.045, float(spec["s_rows_mm"]) / 1000.0)
        g_cols = max(0.055, float(spec["gage_cols_mm"]) / 1000.0)
        le_long = max(0.025, float(spec["le_long_mm"]) / 1000.0)
        le_trans = max(0.020, 0.5 * (bf_m - g_cols))

        bp = get_bolt_properties(b_sz, dp.bolt_grade, slip_critical=False)
        d_b, d_h_std = bp["d_m"], bp["hole_m"]
        d_h_net = d_h_std + 0.002
        sh = min(max(0.10, L_pl - le_long), 0.015 + le_long + (n_rows - 1) * s_rows)

        dem = compute_beam_seismic_demands(beam, dp, sh_m=sh, ductility=duc)
        mf = dem.mf if cap_design else max(10.0, float(spec["direct_Mu_kNm"]))
        vf = dem.vf if cap_design else max(10.0, float(spec["direct_Vu_kN"]))
        tu = mf / max(0.05, d_m)
        ru_b = tu / max(1, n_bolts)

        rn_sh = calc_bolt_shear_capacity(bp["area_m2"], bp["fnv_kn_m2"], ns=1, phi=phi_u)
        rn_bm_b, rn_bm_t, _ = calc_bolt_bearing_tearout(d_b, d_h_std, tf_m, fu_b, s_rows, le_long, phi=phi_u)
        rn_pl_b, rn_pl_t, _ = calc_bolt_bearing_tearout(d_b, d_h_std, t_pl, fu_p, s_rows, le_long, phi=phi_u)
        rn_blk = _calc_flange_block_shear(sec, mat, n_rows, s_rows, le_long, le_trans, d_h_std, phi_u=phi_u)
        ag_pl = b_tb * t_pl
        an_pl = max(1e-5, (b_tb - 2.0 * d_h_net) * t_pl)

        checks.extend([
            CheckItem("ظرفیت برشی جان تیر", "10-2-7-2", round(vf, 1), round(vn_beam, 1), "kN", f"Cv1={cv1:.2f}"),
            CheckItem("طول گروه پیچ‌ها (sh ≤ d)", "10-3-7-4", round(sh * 1000.0, 1), round(d_m * 1000.0, 1), "mm"),
            CheckItem("تسلیم کششی ورق بال (BFP)", "10-3-7-4", round(tu, 1), round(phi_y * fy_p * ag_pl, 1), "kN", f"PL {b_tb*1000:.0f}×{t_pl*1000:.0f}"),
            CheckItem("گسیختگی کششی مقطع خالص ورق بال", "10-3-7-4", round(tu, 1), round(phi_u * fu_p * an_pl, 1), "kN"),
            _check_flange_net_f13(sec, mat, d_h_std, mf, is_seismic=cap_design),
            CheckItem(f"برش پیچ‌های بال ({n_bolts}×{b_sz}-{dp.bolt_grade})", "10-2-9-3", round(ru_b, 1), round(rn_sh, 1), "kN/bolt"),
            CheckItem("لهیدگی و پارگی در بال تیر", "10-2-9-3-10", round(ru_b, 1), round(min(rn_bm_b, rn_bm_t), 1), "kN/bolt"),
            CheckItem("لهیدگی و پارگی در ورق بال", "10-2-9-3-10", round(ru_b, 1), round(min(rn_pl_b, rn_pl_t), 1), "kN/bolt"),
            CheckItem("گسیختگی قالبی در بال تیر", "10-2-9-4-3", round(tu, 1), round(rn_blk, 1), "kN"),
        ])

        wb_dict, wb_chks = _eval_bolted_web_tab(
            vf, float(spec["web_h_mm"]), float(spec["web_b_mm"]), float(spec["web_t_mm"]),
            str(spec["web_bolt_type"]), int(spec["web_bolt_rows"]), int(spec["web_bolt_cols"]),
            float(spec["web_s_mm"]), float(spec["web_le_mm"]), float(spec["web_aw_mm"]),
            web_mode="BOLTED_2COL" if int(spec["web_bolt_cols"]) >= 2 else "BOLTED_1COL",
        )
        checks.extend(wb_chks)

        fl_dict = {
            "plate_steel": dp.plate_material_name,
            "top_plate_width_beam_mm": round(b_tb * 1000.0, 1),
            "top_plate_width_col_mm": round(b_tc * 1000.0, 1),
            "bottom_plate_width_mm": round(b_bt * 1000.0, 1),
            "plate_width_mm": round(b_tb * 1000.0, 1),
            "plate_thickness_mm": round(t_pl * 1000.0, 1),
            "plate_length_mm": round(L_pl * 1000.0, 1),
            "bolt_type": b_sz, "bolt_grade": dp.bolt_grade,
            "bolt_diameter_mm": round(d_b * 1000.0, 1), "bolt_hole_mm": round(d_h_std * 1000.0, 1),
            "total_bolt_count": n_bolts, "bolt_rows": n_rows,
            "spacing_rows_mm": round(s_rows * 1000.0, 1), "gage_cols_mm": round(g_cols * 1000.0, 1),
            "edge_long_mm": round(le_long * 1000.0, 1), "edge_trans_mm": round(le_trans * 1000.0, 1),
            "sh_mm": round(sh * 1000.0, 1),
            "plate_weld_to_col": str(spec.get("plate_weld_to_col", "CJP")),
        }
        geom_dict = {"L_real_m": round(dem.l_real, 3), "Lh_m": round(dem.lh, 3), "sh_mm": round(sh * 1000.0, 1)}

    # ==========================================================================
    # ۳) RBS (مقطع کاهش‌یافته)
    # ==========================================================================
    elif conn_type == "RBS":
        a_m = max(0.030, float(spec["a_mm"]) / 1000.0)
        b_m = max(0.080, float(spec["b_mm"]) / 1000.0)
        c_m = max(0.010, float(spec["c_mm"]) / 1000.0)
        R_m = (4.0 * (c_m ** 2) + (b_m ** 2)) / max(1e-6, 8.0 * c_m)
        sh = a_m + 0.5 * b_m
        z_rbs = max(1e-6, sec.z33 - 2.0 * c_m * tf_m * (d_m - tf_m))

        dem = compute_beam_seismic_demands(beam, dp, sh_m=sh, ductility=duc, ze_override=z_rbs)
        mf = dem.mf if cap_design else max(10.0, float(spec["direct_Mu_kNm"]))
        vf = dem.vf if cap_design else max(10.0, float(spec["direct_Vu_kN"]))
        mpe = mat.ry * fy_b * sec.z33

        ok_a = (0.50 * bf_m - 1e-4) <= a_m <= (0.75 * bf_m + 1e-4)
        ok_b = (0.65 * d_m - 1e-4) <= b_m <= (0.85 * d_m + 1e-4)
        ok_c = (0.10 * bf_m - 1e-4) <= c_m <= (0.25 * bf_m + 1e-4)
        checks.extend([
            CheckItem("ضابطه هندسی فاصله a (0.5bf..0.75bf)", "10-3-7-2-2", round(a_m * 1000.0, 1), round(0.75 * bf_m * 1000.0, 1), "mm", f"مجاز: {0.5*bf_m*1000:.0f}..{0.75*bf_m*1000:.0f}", passed=ok_a),
            CheckItem("ضابطه هندسی طول b (0.65d..0.85d)", "10-3-7-2-2", round(b_m * 1000.0, 1), round(0.85 * d_m * 1000.0, 1), "mm", f"مجاز: {0.65*d_m*1000:.0f}..{0.85*d_m*1000:.0f}", passed=ok_b),
            CheckItem("ضابطه عمق برش c (0.10bf..0.25bf)", "10-3-7-2-2", round(c_m * 1000.0, 1), round(0.25 * bf_m * 1000.0, 1), "mm", f"مجاز: {0.10*bf_m*1000:.0f}..{0.25*bf_m*1000:.0f}", passed=ok_c),
        ])
        if cap_design:
            checks.append(CheckItem("لنگر در بر ستون نسبت به Mpe (Mf ≤ 1.0 Mpe)", "AISC 358-5.8", round(mf, 1), round(mpe, 1), "kN·m", f"Z_RBS={z_rbs*1e6:.0f} cm³"))
        else:
            mu_rbs = max(0.35 * mf, mf - vf * sh + 0.5 * dem.qu * (sh ** 2))
            checks.append(CheckItem("ظرفیت خمشی مقطع کاهش‌یافته RBS", "10-2-6", round(mu_rbs, 1), round(0.90 * fy_b * z_rbs, 1), "kN·m"))
            checks.append(CheckItem("ظرفیت خمشی مقطع کامل تیر در بر ستون", "10-2-6", round(mf, 1), round(0.90 * fy_b * sec.z33, 1), "kN·m"))
        checks.append(CheckItem("ظرفیت برشی جان تیر", "10-2-7-2", round(vf, 1), round(vn_beam, 1), "kN", f"Cv1={cv1:.2f}"))

        wb_dict, wb_chks = _eval_bolted_web_tab(
            vf, float(spec["web_h_mm"]), float(spec["web_b_mm"]), float(spec["web_t_mm"]),
            str(spec["web_bolt_type"]), int(spec["web_bolt_rows"]), int(spec["web_bolt_cols"]),
            float(spec["web_s_mm"]), float(spec["web_le_mm"]), float(spec["web_aw_mm"]),
            web_mode=str(spec.get("web_mode", "BOLTED_1COL")).upper(),
        )
        checks.extend(wb_chks)

        wah = {"required": True, "h_mm": float(spec.get("wah_h_mm", 25.0)), "l_mm": float(spec.get("wah_l_mm", 50.0)), "R_mm": 10.0}
        fl_dict = {
            "flange_weld_to_col": str(spec.get("flange_weld_to_col", "CJP")),
            "flange_weld_to_column": str(spec.get("flange_weld_to_col", "CJP")),
            "cut_a_mm": round(a_m * 1000.0, 1), "cut_b_mm": round(b_m * 1000.0, 1),
            "cut_c_mm": round(c_m * 1000.0, 1), "cut_R_mm": round(R_m * 1000.0, 1),
        }
        geom_dict = {
            "a_mm": round(a_m * 1000.0, 1), "b_mm": round(b_m * 1000.0, 1),
            "c_mm": round(c_m * 1000.0, 1), "R_mm": round(R_m * 1000.0, 1),
            "sh_mm": round(sh * 1000.0, 1), "Lh_m": round(dem.lh, 3),
            "dims_in_range": ok_a and ok_b and ok_c, "weld_access_hole": wah,
        }

    # ==========================================================================
    # ۴) TREE_SPLICE (اتصال درختی پیچی — ۱ ورق بیرونی + ۲ ورق داخلی + وصله جان)
    # ==========================================================================
    else:
        stub_m = max(0.30, float(spec["stub_length_mm"]) / 1000.0)
        tp_top = max(0.006, float(spec["tp_top_mm"]) / 1000.0)
        w_top = max(0.070, float(spec["width_top_mm"]) / 1000.0)
        tp_bot = max(0.006, float(spec["tp_bottom_mm"]) / 1000.0)
        w_bot = max(0.030, float(spec["width_bottom_each_mm"]) / 1000.0)
        b_sz = str(spec["bolt_type"]).upper()
        n_rows_side = max(2, int(spec["rows_per_side"]))
        n_side = 2 * n_rows_side
        s_bolt = max(0.045, float(spec["s_bolt_mm"]) / 1000.0)
        le_bolt = max(0.025, float(spec["le_bolt_mm"]) / 1000.0)

        bp = get_bolt_properties(b_sz, dp.bolt_grade, slip_critical=False)
        d_b, d_h_std = bp["d_m"], bp["hole_m"]
        len_one = 2.0 * le_bolt + (n_rows_side - 1) * s_bolt
        L_tot = round_up_mm(2.0 * len_one + 0.015, 10.0)

        sh = 0.0
        dem = compute_beam_seismic_demands(beam, dp, sh_m=0.0, ductility=duc, is_wuf_w=True)
        mp_beam = fy_b * sec.z33
        # تطبیق کامل با design/tree_splice.py (بند ۱۰-۳-۳-۳-۱۲): فاصله مرکز وصله و تفکیک دقیق لهیدگی ۳ قطعه
        x_sp_eff = max(stub_m, min(0.28 * max(1.0, dem.l_real), max(d_m + 0.35, 0.16 * max(1.0, dem.l_real))))
        if cap_design:
            m_fbd = max(0.0, dem.mpr - dem.vh * x_sp_eff + 0.5 * dem.qu * (x_sp_eff ** 2))
            mf_sp = max(mp_beam, min(dem.mf, m_fbd))
            vf_sp = max(abs(dem.vh - dem.qu * x_sp_eff), 0.75 * 0.60 * fy_b * (d_m - 2.0 * tf_m) * tw_m)
            mf, vf = dem.mf, dem.vf
        else:
            mf = max(10.0, float(spec["direct_Mu_kNm"]))
            vf = max(10.0, float(spec["direct_Vu_kN"]))
            m_fbd = abs(mf - vf * stub_m + 0.5 * dem.qu * (stub_m ** 2))
            mf_sp = max(0.35 * mf, min(mf, m_fbd))
            vf_sp = max(0.35 * vf, abs(vf - dem.qu * stub_m))

        f_fl = mf_sp / max(0.05, d_m - tf_m)
        a_top, a_bot = w_top * tp_top, w_bot * tp_bot
        denom = max(1e-9, a_top + 2.0 * a_bot)
        f_top = (a_top / denom) * f_fl
        f_bot = (a_bot / denom) * f_fl
        an_top = max(1e-6, (w_top - 2.0 * d_h_std) * tp_top)
        an_bot = max(1e-6, (w_bot - 1.0 * d_h_std) * tp_bot)

        rn_sh1 = calc_bolt_shear_capacity(bp["area_m2"], bp["fnv_kn_m2"], ns=1, phi=phi_u)
        ru_top = f_top / n_side
        ru_bot = f_bot / max(1.0, n_side / 2.0)
        ru_bm = ru_top + ru_bot
        rn_tb, rn_tt, _ = calc_bolt_bearing_tearout(d_b, d_h_std, tp_top, fu_p, s_bolt, le_bolt, phi=phi_u)
        rn_bb, rn_bt, _ = calc_bolt_bearing_tearout(d_b, d_h_std, tp_bot, fu_p, s_bolt, le_bolt, phi=phi_u)
        rn_mb, rn_mt, _ = calc_bolt_bearing_tearout(d_b, d_h_std, tf_m, fu_b, s_bolt, le_bolt, phi=phi_u)
        len_bs_tr = le_bolt + (n_rows_side - 1) * s_bolt
        agv_tr = 2.0 * len_bs_tr * tf_m
        anv_tr = 2.0 * max(0.0, len_bs_tr - (n_rows_side - 0.5) * d_h_std) * tf_m
        ant_tr = 2.0 * max(0.0, (w_bot / 2.0) - 0.5 * d_h_std) * tf_m
        rn_blk = phi_u * (min(0.6 * fy_b * agv_tr, 0.6 * fu_b * anv_tr) + 1.0 * fu_b * ant_tr)

        checks.extend([
            CheckItem("ظرفیت برشی جان تیر در بر ستون", "10-2-7-2", round(vf, 1), round(vn_beam, 1), "kN"),
            CheckItem("تسلیم کششی ورق بال بیرونی (درختی)", "10-2-9-4", round(f_top, 1), round(phi_y * fy_p * a_top, 1), "kN"),
            CheckItem("تسلیم کششی ورق بال داخلی (هر قطعه)", "10-2-9-4", round(f_bot, 1), round(phi_y * fy_p * a_bot, 1), "kN"),
            CheckItem("گسیختگی کششی ورق بال بیرونی", "10-2-9-4", round(f_top, 1), round(phi_u * fu_p * an_top, 1), "kN"),
            CheckItem("گسیختگی کششی ورق بال داخلی", "10-2-9-4", round(f_bot, 1), round(phi_u * fu_p * an_bot, 1), "kN"),
            CheckItem(f"برش پیچ‌های بال ({n_side}×{b_sz}/سمت — دوبرشه)", "10-2-9-3", round(max(ru_top, ru_bot), 1), round(rn_sh1, 1), "kN/bolt", f"x_sp={x_sp_eff*1000:.0f}mm"),
            CheckItem("لهیدگی و پارگی ورق بال بیرونی", "10-2-9-3", round(ru_top, 1), round(min(rn_tb, rn_tt), 1), "kN/bolt"),
            CheckItem("لهیدگی و پارگی ورق بال داخلی", "10-2-9-3", round(ru_bot, 1), round(min(rn_bb, rn_bt), 1), "kN/bolt"),
            CheckItem("لهیدگی و پارگی در بال تیر", "10-2-9-3", round(ru_bm, 1), round(min(rn_mb, rn_mt), 1), "kN/bolt"),
            CheckItem("گسیختگی قالبی بال تیر در وصله", "10-2-9-4", round(f_fl, 1), round(rn_blk, 1), "kN"),
        ])

        # کنترل ورق وصله جان (دوطرفه) + ورق برشی اتصال دستک به ستون
        tp_w = max(0.006, float(spec["web_splice_t_mm"]) / 1000.0)
        hw_sp = max(0.080, float(spec["web_splice_h_mm"]) / 1000.0)
        wb_sz = str(spec["web_bolt_type"]).upper()
        wb_r = max(2, int(spec["web_bolt_rows"]))
        wb_c = max(1, int(spec["web_bolt_cols"]))
        wb_n = wb_r * wb_c
        wb_s = max(0.045, float(spec["web_s_mm"]) / 1000.0)
        wb_le = max(0.025, float(spec["web_le_mm"]) / 1000.0)
        bw_one = 2.0 * wb_le + (wb_c - 1) * wb_s
        bp_w = get_bolt_properties(wb_sz, dp.bolt_grade, slip_critical=False)
        rn_wsh2 = calc_bolt_shear_capacity(bp_w["area_m2"], bp_w["fnv_kn_m2"], ns=2, phi=phi_u)
        vu1 = 0.5 * vf_sp
        ecc_w = 0.0075 + wb_le + 0.5 * (wb_c - 1) * wb_s
        checks.append(CheckItem("تسلیم برشی ورق‌های وصله جان (۲ طرف)", "10-2-9-4", round(vf_sp, 1), round(2.0 * 0.60 * fy_p * hw_sp * tp_w, 1), "kN"))
        checks.append(CheckItem(f"برش پیچ‌های وصله جان ({wb_n}×{wb_sz}/سمت دوبرشه)", "10-2-9-3", round(vf_sp / max(1, wb_n), 1), round(rn_wsh2, 1), "kN/bolt"))

        t_ctab = max(0.008, float(spec["col_tab_t_mm"]) / 1000.0)
        aw_ctab = max(0.005, float(spec["col_tab_aw_mm"]) / 1000.0)
        checks.append(CheckItem(f"جوش ورق جان دستک به ستون (aw={aw_ctab*1000:.0f}mm)", "10-2-9-2", round(vf / max(0.05, 2.0 * hw_sp), 1), round(calc_fillet_weld_strength_per_m(aw_ctab, fue, phi=phi_u), 1), "kN/m"))

        fl_dict = {
            "plate_steel": dp.plate_material_name,
            "tp_top_mm": round(tp_top * 1000.0, 1), "width_top_mm": round(w_top * 1000.0, 1),
            "tp_bottom_mm": round(tp_bot * 1000.0, 1), "width_bottom_each_mm": round(w_bot * 1000.0, 1),
            "plate_total_length_mm": round(L_tot * 1000.0, 1),
            "bolt_type": b_sz, "bolt_grade": dp.bolt_grade,
            "bolt_diameter_mm": round(d_b * 1000.0, 1), "bolt_hole_mm": round(d_h_std * 1000.0, 1),
            "n_bolts_per_side": n_side, "rows_per_side": n_rows_side,
            "spacing_s_mm": round(s_bolt * 1000.0, 1), "edge_le_mm": round(le_bolt * 1000.0, 1),
            "stub_length_cm": round(stub_m * 100.0, 1), "stub_length_mm": round(stub_m * 1000.0, 1),
            "F_flange_kN": round(f_fl, 1), "F_top_kN": round(f_top, 1), "F_bottom_each_kN": round(f_bot, 1),
        }
        wb_dict = {
            "plate_steel": dp.plate_material_name,
            "splice_plate_thickness_mm": round(tp_w * 1000.0, 1),
            "splice_plate_height_mm": round(hw_sp * 1000.0, 1),
            "splice_plate_width_one_side_mm": round(bw_one * 1000.0, 1),
            "splice_plate_total_width_mm": round((2.0 * bw_one + 0.015) * 1000.0, 1),
            "eccentricity_mm": round(ecc_w * 1000.0, 1),
            "Vu1_per_plate_kN": round(vu1, 1),
            "bolt_type": wb_sz, "bolt_grade": dp.bolt_grade,
            "bolt_diameter_mm": round(bp_w["d_m"] * 1000.0, 1),
            "bolt_count_per_side": wb_n, "bolt_cols_per_side": wb_c, "bolt_rows_per_side": wb_r,
            "bolt_spacing_mm": round(wb_s * 1000.0, 1), "bolt_edge_mm": round(wb_le * 1000.0, 1),
            "col_shear_tab_height_mm": round(hw_sp * 1000.0, 1),
            "col_shear_tab_thickness_mm": round(t_ctab * 1000.0, 1),
            "col_shear_tab_weld_mm": round(aw_ctab * 1000.0, 1),
        }
        geom_dict = {
            "L_real_m": round(dem.l_real, 3), "Lh_m": round(dem.lh, 3), "sh_mm": 0.0,
            "stub_length_cm": round(stub_m * 100.0, 1),
            "weld_access_hole": {"required": True, "h_mm": 25.0, "l_mm": 50.0, "R_mm": 10.0},
        }

    return ConnectionDesignResult(
        beam_name=beam.name, beam_label=beam.label, story=beam.story,
        beam_section=beam.section_name, direction=beam.direction,
        conn_type=conn_type, ductility=duc, sh_m=sh,
        demands={
            "qu_kN_m": round(dem.qu, 2), "Mpr_kNm": round(dem.mpr, 2),
            "Vh_kN": round(dem.vh, 2), "Mf_kNm": round(mf, 2), "Vf_kN": round(vf, 2),
            "demand_mode": "CAPACITY" if cap_design else "DIRECT",
        },
        prequalification={},
        geometry=geom_dict,
        flange_connection=fl_dict,
        web_connection=wb_dict,
        checks=checks,
        warnings=warnings,
        type_id=type_id,
    )


def evaluate_custom_rigid_type(
    snap: StructuralModelSnapshot,
    design_params: DesignParameters,
    custom_type: CustomTypeSpec,
    spec_override: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """کنترل دسته‌ای یک تیپ دستی اتصال صلب روی تک‌تک تیرهای منتسب‌شده در مدل ETABS."""
    def _is_valid_steel_beam(b: BeamData) -> bool:
        s = b.section
        return bool(s is not None and getattr(s, "is_valid_geometry", False) and float(s.tf or 0.0) > 1e-4 and float(s.tw or 0.0) > 1e-4 and float(s.d or 0.0) > 2.0 * float(s.tf or 0.0) + 0.01)

    all_found = [snap.beams[bid] for bid in (custom_type.member_ids or []) if bid in snap.beams]
    beams_valid: List[BeamData] = [b for b in all_found if _is_valid_steel_beam(b)]
    skipped_non_steel = [f"{b.label}({b.section_name})" for b in all_found if not _is_valid_steel_beam(b)]
    if not beams_valid:
        if skipped_non_steel:
            raise ValueError(
                f"اعضای منتسب به تیپ «{custom_type.type_id}» تیر بتنی/غیرفولادی هستند ({', '.join(skipped_non_steel[:5])}). "
                "لطفاً روی طبقات فولادی، تیرهای با مقطع بال‌دار فولادی (IPE / PG / HEB) را انتخاب کنید."
            )
        raise ValueError(f"هیچ تیر فولادی معتبری به تیپ «{custom_type.type_id}» منتسب نشده است. ابتدا تیرها را روی پلان انتخاب و منتسب کنید.")

    ref_s = beams_valid[0].section
    assert ref_s is not None
    spec = normalize_rigid_spec(
        spec_override if spec_override is not None else custom_type.spec,
        sub_type=custom_type.sub_type,
        d_mm=ref_s.d * 1000.0, bf_mm=ref_s.bf * 1000.0, tf_mm=ref_s.tf * 1000.0, tw_mm=ref_s.tw * 1000.0,
    )

    member_results: List[Dict[str, Any]] = []
    gov_res: Optional[ConnectionDesignResult] = None
    gov_bm: Optional[BeamData] = None
    gov_score = -1.0
    n_ok = 0
    n_ng = 0

    for bm in beams_valid:
        res = _check_single_rigid_beam(bm, design_params, spec, custom_type.type_id)
        is_ok = bool(res.all_checks_ok)
        dcr = round(float(res.max_dcr), 3)
        worst_c = max(res.checks, key=lambda c: (0 if c.is_ok else 100.0) + float(c.dcr)) if res.checks else None
        gov_chk_name = worst_c.name if worst_c else "-"

        if is_ok:
            n_ok += 1
        else:
            n_ng += 1

        member_results.append({
            "beam_name": bm.name, "beam_label": bm.label, "story": bm.story,
            "section": bm.section_name, "direction": bm.direction,
            "L_real_m": round(float(bm.length_real or bm.length_geom or 0.0), 2),
            "qu_kN_m": round(float(bm.qu_seismic or 0.0), 1),
            "Mf_kNm": round(float(res.demands.get("Mf_kNm", 0.0)), 1),
            "Vf_kN": round(float(res.demands.get("Vf_kN", 0.0)), 1),
            "max_dcr": dcr, "is_ok": is_ok, "governing": gov_chk_name,
        })
        score = (0.0 if is_ok else 100.0) + dcr
        if score > gov_score:
            gov_score = score
            gov_res = res
            gov_bm = bm

    assert gov_res is not None and gov_bm is not None
    audit = {
        "checked_count": len(member_results),
        "ok_count": n_ok,
        "ng_count": n_ng,
        "max_dcr": round(max(m["max_dcr"] for m in member_results), 3),
        "is_ok": (n_ng == 0),
        "governing_beam": gov_bm.name,
        "governing_label": gov_bm.label,
        "governing_check": (max(gov_res.checks, key=lambda c: (0 if c.is_ok else 100.0) + float(c.dcr)).name if gov_res.checks else "-"),
    }
    custom_type.audit_summary = audit

    return {
        "type_id": custom_type.type_id,
        "sub_type": spec["sub_type"],
        "mode": custom_type.mode,
        "spec": spec,
        "audit": audit,
        "member_results": sorted(member_results, key=lambda r: (r["is_ok"], -r["max_dcr"])),
        "governing_checks": [c.to_dict() for c in gov_res.checks],
        "warnings": (
            ([f"⚠ {len(skipped_non_steel)} تیر غیرفولادی/بتنی نادیده گرفته شد: {', '.join(skipped_non_steel[:6])}"] if skipped_non_steel else [])
            + list(gov_res.warnings or [])
        ),
        "design_result_obj": gov_res,
    }


def seed_rigid_spec_from_auto_designer(
    snap: StructuralModelSnapshot,
    design_params: DesignParameters,
    custom_type: CustomTypeSpec,
) -> Dict[str, Any]:
    """اجرای مستقیم طراح اصلی پروژه (design/wfp.py | bfp.py | rbs.py | tree_splice.py) روی عضو بحرانی تیپ و استخراج ابعاد برای ادیتور دستی."""
    from design.bfp import design_bfp
    from design.rbs import design_rbs
    from design.tree_splice import design_tree_splice
    from design.wfp import design_wfp

    beams_valid = [
        snap.beams[bid] for bid in (custom_type.member_ids or [])
        if bid in snap.beams and snap.beams[bid].section is not None
        and float(snap.beams[bid].section.tf or 0.0) > 1e-4 and float(snap.beams[bid].section.tw or 0.0) > 1e-4
    ]
    if not beams_valid:
        raise ValueError(f"هیچ تیر فولادی معتبری به تیپ «{custom_type.type_id}» منتسب نشده است.")

    # انتخاب تیر بحرانی (بیشترین Z33 و کمترین دهانه)
    gov_b = max(beams_valid, key=lambda b: (float(b.section.z33 or 0.0), float(b.qu_seismic or 0.0), -float(b.length_real or 5.0)))
    st = str(custom_type.sub_type or "WFP").upper()
    duc = "IMF" if st == "WFP" else "SMF"
    s = gov_b.section
    assert s is not None
    sp = default_rigid_spec(st, s.d * 1000.0, s.bf * 1000.0, s.tf * 1000.0, s.tw * 1000.0)
    sp["ductility"] = duc

    if st == "WFP":
        r = design_wfp(gov_b, design_params, ductility="IMF")
        pt = r.flange_connection.get("plate_top") or {}
        pb = r.flange_connection.get("plate_bottom") or {}
        wb = r.web_connection or {}
        sp.update({
            "plate_steel": "ST52" if any("ST52" in w for w in (r.warnings or [])) else "ST37",
            "t_top_mm": pt.get("t_mm", sp["t_top_mm"]), "b1_mm": pt.get("b1_mm", sp["b1_mm"]),
            "b2_mm": pt.get("b2_mm", sp["b2_mm"]), "L_top_mm": pt.get("L_final_mm", sp["L_top_mm"]),
            "lp_mm": pt.get("lp_mm", sp["lp_mm"]), "aw_top_mm": pt.get("weld_aw_mm", sp["aw_top_mm"]),
            "lw_top_mm": round(max(40.0, float(pt.get("L_final_mm", 300)) - float(pt.get("lp_mm", 60))), 1),
            "t_bot_mm": pb.get("t_mm", sp["t_bot_mm"]), "b3_mm": pb.get("b3_mm", sp["b3_mm"]),
            "L_bot_mm": pb.get("L_final_mm", sp["L_bot_mm"]), "x_gap_bot_mm": pb.get("x_gap_mm", 20.0),
            "aw_bot_mm": pb.get("weld_aw_mm", sp["aw_bot_mm"]),
            "lw_bot_mm": round(max(40.0, float(pb.get("L_final_mm", 300)) - float(pb.get("x_gap_mm", 20))), 1),
            "web_leg_mm": wb.get("leg_mm", sp["web_leg_mm"]), "web_t_mm": wb.get("t_mm", sp["web_t_mm"]),
            "web_L_mm": wb.get("length_mm", sp["web_L_mm"]),
            "web_awa_mm": wb.get("awa_mm", sp["web_awa_mm"]), "web_awb_mm": wb.get("awb_mm", sp["web_awb_mm"]),
        })
    elif st == "BFP":
        r = design_bfp(gov_b, design_params, ductility=duc)
        fl = r.flange_connection or {}
        wb = r.web_connection or {}
        sp.update({
            "plate_steel": "ST52" if "52" in str(fl.get("plate_steel", "")) else "ST37",
            "t_plate_mm": fl.get("plate_thickness_mm", sp["t_plate_mm"]),
            "b_top_beam_mm": fl.get("top_plate_width_beam_mm", sp["b_top_beam_mm"]),
            "b_top_col_mm": fl.get("top_plate_width_col_mm", sp["b_top_col_mm"]),
            "b_bot_mm": fl.get("bottom_plate_width_mm", sp["b_bot_mm"]),
            "L_plate_mm": fl.get("plate_length_mm", sp["L_plate_mm"]),
            "bolt_type": fl.get("bolt_type", sp["bolt_type"]),
            "bolt_rows": fl.get("bolt_rows", sp["bolt_rows"]),
            "s_rows_mm": fl.get("spacing_rows_mm", sp["s_rows_mm"]),
            "gage_cols_mm": fl.get("gage_cols_mm", sp["gage_cols_mm"]),
            "le_long_mm": fl.get("edge_long_mm", sp["le_long_mm"]),
            "web_h_mm": wb.get("plate_height_mm", sp["web_h_mm"]),
            "web_b_mm": wb.get("plate_width_mm", sp["web_b_mm"]),
            "web_t_mm": wb.get("plate_thickness_mm", sp["web_t_mm"]),
            "web_bolt_type": wb.get("bolt_type", sp["web_bolt_type"]),
            "web_bolt_rows": wb.get("bolt_rows", sp["web_bolt_rows"]),
            "web_bolt_cols": wb.get("bolt_cols", sp["web_bolt_cols"]),
            "web_s_mm": wb.get("bolt_spacing_mm", sp["web_s_mm"]),
            "web_le_mm": wb.get("bolt_edge_mm", sp["web_le_mm"]),
            "web_aw_mm": wb.get("weld_aw_mm", sp["web_aw_mm"]),
        })
    elif st == "RBS":
        r = design_rbs(gov_b, design_params, ductility=duc)
        gm = r.geometry or {}
        wb = r.web_connection or {}
        sp.update({
            "a_mm": gm.get("a_mm", sp["a_mm"]), "b_mm": gm.get("b_mm", sp["b_mm"]), "c_mm": gm.get("c_mm", sp["c_mm"]),
            "web_mode": wb.get("web_mode", sp["web_mode"]),
            "web_h_mm": wb.get("plate_height_mm", sp["web_h_mm"]),
            "web_b_mm": wb.get("plate_width_mm", sp["web_b_mm"]),
            "web_t_mm": wb.get("plate_thickness_mm", sp["web_t_mm"]),
            "web_bolt_type": str(wb.get("bolt_type", sp["web_bolt_type"])).split("(")[0],
            "web_bolt_rows": wb.get("bolt_rows", sp["web_bolt_rows"]),
            "web_bolt_cols": wb.get("bolt_cols", sp["web_bolt_cols"]),
            "web_s_mm": wb.get("bolt_spacing_mm", sp["web_s_mm"]),
            "web_le_mm": wb.get("bolt_edge_mm", sp["web_le_mm"]),
            "web_aw_mm": wb.get("weld_aw_mm", sp["web_aw_mm"]),
        })
    else:
        r = design_tree_splice(gov_b, design_params, ductility=duc)
        fl = r.flange_connection or {}
        wb = r.web_connection or {}
        sp.update({
            "plate_steel": "ST52" if "52" in str(fl.get("plate_steel", "")) else "ST37",
            "stub_length_mm": fl.get("stub_length_mm", sp["stub_length_mm"]),
            "tp_top_mm": fl.get("tp_top_mm", sp["tp_top_mm"]),
            "width_top_mm": fl.get("width_top_mm", sp["width_top_mm"]),
            "tp_bottom_mm": fl.get("tp_bottom_mm", sp["tp_bottom_mm"]),
            "width_bottom_each_mm": fl.get("width_bottom_each_mm", sp["width_bottom_each_mm"]),
            "bolt_type": fl.get("bolt_type", sp["bolt_type"]),
            "rows_per_side": fl.get("rows_per_side", sp["rows_per_side"]),
            "s_bolt_mm": fl.get("spacing_s_mm", sp["s_bolt_mm"]),
            "le_bolt_mm": fl.get("edge_le_mm", sp["le_bolt_mm"]),
            "web_splice_t_mm": wb.get("splice_plate_thickness_mm", sp["web_splice_t_mm"]),
            "web_splice_h_mm": wb.get("splice_plate_height_mm", sp["web_splice_h_mm"]),
            "web_bolt_type": wb.get("bolt_type", sp["web_bolt_type"]),
            "web_bolt_rows": wb.get("bolt_rows_per_side", sp["web_bolt_rows"]),
            "web_bolt_cols": wb.get("bolt_cols_per_side", sp["web_bolt_cols"]),
            "web_s_mm": wb.get("bolt_spacing_mm", sp["web_s_mm"]),
            "web_le_mm": wb.get("bolt_edge_mm", sp["web_le_mm"]),
            "col_tab_t_mm": wb.get("col_shear_tab_thickness_mm", sp["col_tab_t_mm"]),
            "col_tab_aw_mm": wb.get("col_shear_tab_weld_mm", sp["col_tab_aw_mm"]),
        })
    return sp


def apply_custom_rigid_types_to_summary(
    snap: StructuralModelSnapshot,
    design_params: DesignParameters,
    registry: CustomTypeRegistry,
    existing_summary: Optional[TypificationSummary] = None,
) -> Tuple[TypificationSummary, Dict[str, Any]]:
    """
    تزریق تمام تیپ‌های دستی اتصالات صلب (RIGID_MOMENT) به TypificationSummary پروژه:
      • تیرهای عضو تیپ دستی از تیپ‌های خودکار قبلی جدا می‌شوند تا هیچ تکراری در DXF و Tekla رخ ندهد.
      • هم `beam_to_type_id`، هم `beam_results` و هم `types` کاملاً همگام می‌شوند.
    """
    rig_customs = [t for t in registry.types.values() if t.category == "RIGID_MOMENT" and t.member_ids]
    if not rig_customs:
        raise ValueError("هیچ تیپ دستی اتصال صلبی با تیرهای منتسب‌شده تعریف نشده است.")

    if existing_summary is None:
        summary = TypificationSummary()
    else:
        summary = copy.deepcopy(existing_summary)

    custom_groups: List[ConnectionTypeGroup] = []
    claimed_beams: set = set()
    applied_info: List[Dict[str, Any]] = []

    for ct in rig_customs:
        ev = evaluate_custom_rigid_type(snap, design_params, ct)
        gov_res: ConnectionDesignResult = ev["design_result_obj"]
        spec = ev["spec"]
        if ct.mode == "AS_SPECIFIED":
            gov_res.warnings.insert(0, f"تیپ «{ct.type_id}» در حالت قفل ابعاد مصوب (AS_SPECIFIED) برای خروجی مستقیم CAD و Tekla ثبت شده است.")

        valid_bms = [
            snap.beams[b] for b in ct.member_ids
            if b in snap.beams and snap.beams[b].section is not None
            and float(snap.beams[b].section.tf or 0.0) > 1e-4 and float(snap.beams[b].section.tw or 0.0) > 1e-4
        ]
        if not valid_bms:
            continue
        rep_b = valid_bms[0]
        dirs = {b.direction for b in valid_bms if b.direction in ("X", "Y")}
        dir_lbl = "X/Y" if len(dirs) > 1 else (next(iter(dirs)) if dirs else "X")
        lens = [float(b.length_real or b.length_geom or 0.0) for b in valid_bms]
        qus = [float(b.qu_seismic or 0.0) for b in valid_bms]
        stories = sorted({b.story for b in valid_bms if b.story})

        grp = ConnectionTypeGroup(
            type_id=ct.type_id,
            conn_type=spec["sub_type"],
            ductility=str(spec.get("ductility", "SMF")),
            beam_section=rep_b.section_name,
            direction=dir_lbl,
            member_names=[b.name for b in valid_bms],
            member_tags=[f"{b.story}:{b.label}" for b in valid_bms],
            stories=stories,
            governing_beam_name=ev["audit"]["governing_beam"],
            governing_beam_tag=f"{gov_res.story}:{gov_res.beam_label}",
            min_length_real_m=min(lens) if lens else 0.0,
            max_length_real_m=max(lens) if lens else 0.0,
            max_qu_kN_m=max(qus) if qus else 0.0,
            envelope_qu_used_kN_m=max(qus) if qus else 0.0,
            design_result=gov_res,
        )
        custom_groups.append(grp)
        for b in valid_bms:
            claimed_beams.add(b.name)
            summary.beam_to_type_id[b.name] = ct.type_id
            summary.beam_results[b.name] = gov_res

        applied_info.append({
            "type_id": ct.type_id,
            "sub_type": spec["sub_type"],
            "mode": ct.mode,
            "member_count": len(valid_bms),
            "max_dcr": ev["audit"]["max_dcr"],
            "is_ok": ev["audit"]["is_ok"],
        })

    # حذف تیرهای تحت پوشش تیپ‌های دستی از گروه‌های خودکار قبلی (صفر تکرار در DXF/Tekla)
    custom_tids = {g.type_id for g in custom_groups}
    rem_auto: List[ConnectionTypeGroup] = []
    for old_g in (summary.types or []):
        if old_g.type_id in custom_tids:
            continue
        keep_idx = [i for i, bn in enumerate(old_g.member_names) if bn not in claimed_beams]
        if not keep_idx:
            continue
        old_g.member_names = [old_g.member_names[i] for i in keep_idx]
        if len(old_g.member_tags) >= len(keep_idx):
            old_g.member_tags = [old_g.member_tags[i] for i in keep_idx if i < len(old_g.member_tags)]
        old_g.stories = sorted({snap.beams[bn].story for bn in old_g.member_names if bn in snap.beams})
        rem_auto.append(old_g)

    summary.types = custom_groups + rem_auto
    return summary, {
        "applied_custom_types": applied_info,
        "custom_beams_count": len(claimed_beams),
        "remaining_auto_types": len(rem_auto),
        "total_types": len(summary.types),
        "total_beams_designed": summary.total_beams_designed,
    }
