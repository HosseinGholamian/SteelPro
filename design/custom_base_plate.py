# -*- coding: utf-8 -*-
"""
design/custom_base_plate.py
فاز ۷-۲: تیپ‌ساز و کنترلر دقیق کف‌ستون با مبدأ مختصات محلی (0,0) در مرکز ستون:
  • تعریف ابعاد ورق (B, D, tp)، گروت، f'c، فولاد، کلید برشی و سوراخ هواگیری
  • ورود مختصات دقیق تک‌تک میل‌مهارها [x_mm, y_mm] نسبت به مرکز ستون (0, 0) + مولد الگوهای آماده
  • ورود مختصات دقیق تک‌تک سخت‌کننده‌ها (لچکی‌ها) {x1, y1, x2, y2, t_mm, h_mm, aw_mm} نسبت به (0, 0)
  • کنترل دسته‌ای تمام ستون‌های منتسب به تیپ تحت نیروهای واقعی ETABS (extract_column_base_demands + design_single_base_plate)
    + کنترل‌های اختصاصی مختصات دستی (فاصله لبه، تداخل با ستون، فاصله پیچ تا پیچ ≥ 3db، کشش دو‌محوره گروه میل‌مهار روی مختصات واقعی و جوش سخت‌کننده‌های دستی)
  • تزریق مستقیم به BasePlateProjectSummary جهت تولید بی‌واسطه نقشه DXF و مدل Tekla با همان مختصات دقیق (0,0)
"""

from __future__ import annotations

import copy
import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

from config.project_config import DesignParameters
from core.custom_types import CustomTypeRegistry, CustomTypeSpec
from core.models import BraceData, ColumnData, StructuralModelSnapshot
from design.base import CheckItem
from design.base_plate import (
    ANCHOR_ROD_GRADES,
    BasePlateDesignResult,
    BasePlateParams,
    design_single_base_plate,
    extract_column_base_demands,
)
from grouping.base_plate_typifier import (
    BasePlateProjectSummary,
    BasePlateTypeGroup,
    _detect_col_is_cft,
    _find_braces_at_column_bottom,
    run_base_plate_typification,
)


def generate_anchor_coords_preset(
    B_mm: float,
    D_mm: float,
    edge_mm: float = 65.0,
    n_x: int = 3,
    n_y: int = 3,
    pattern: str = "FOUR_SIDED",
) -> List[List[float]]:
    """تولید آرایه مختصات [x, y] میل‌مهارها نسبت به مرکز ستون (0, 0) بر حسب میلی‌متر."""
    B = max(200.0, float(B_mm or 600.0))
    D = max(200.0, float(D_mm or 600.0))
    e = max(35.0, min(0.40 * min(B, D), float(edge_mm or 65.0)))
    hx = round(0.5 * B - e, 1)
    hy = round(0.5 * D - e, 1)
    nx = max(2, min(12, int(n_x or 3)))
    ny = max(2, min(12, int(n_y or 3)))
    pat = str(pattern or "FOUR_SIDED").strip().upper()

    pts: List[List[float]] = []
    seen = set()

    def _add(px: float, py: float) -> None:
        rx, ry = round(float(px), 1), round(float(py), 1)
        if abs(rx) < 0.05:
            rx = 0.0
        if abs(ry) < 0.05:
            ry = 0.0
        key = (rx, ry)
        if key not in seen:
            seen.add(key)
            pts.append([rx, ry])

    if pat == "CORNERS_4":
        for sx in (-1.0, 1.0):
            for sy in (-1.0, 1.0):
                _add(sx * hx, sy * hy)
    elif pat == "TWO_SIDED_X":
        # دو ردیف در چپ و راست (x = ±hx) با ny عدد در هر ردیف
        ys = [(-hy + i * (2.0 * hy) / max(1, ny - 1)) for i in range(ny)]
        for sx in (-1.0, 1.0):
            for yv in ys:
                _add(sx * hx, yv)
    elif pat == "TWO_SIDED_Y":
        # دو ردیف در پایین و بالا (y = ±hy) با nx عدد در هر ردیف
        xs = [(-hx + i * (2.0 * hx) / max(1, nx - 1)) for i in range(nx)]
        for sy in (-1.0, 1.0):
            for xv in xs:
                _add(xv, sy * hy)
    else:
        # پیرامونی چهارطرفه (FOUR_SIDED)
        xs = [(-hx + i * (2.0 * hx) / max(1, nx - 1)) for i in range(nx)]
        ys = [(-hy + i * (2.0 * hy) / max(1, ny - 1)) for i in range(ny)]
        for xv in xs:
            _add(xv, -hy)
            _add(xv, +hy)
        for yv in ys:
            _add(-hx, yv)
            _add(+hx, yv)

    pts.sort(key=lambda p: (p[0], p[1]))
    return pts


def generate_stiffener_segments_preset(
    B_mm: float,
    D_mm: float,
    col_d_mm: float = 400.0,
    col_bf_mm: float = 400.0,
    t_mm: float = 15.0,
    h_mm: float = 250.0,
    aw_mm: float = 8.0,
    preset: str = "BOX_8_SIDES",
) -> List[Dict[str, float]]:
    """تولید آرایه خطوط سخت‌کننده {x1, y1, x2, y2, t_mm, h_mm, aw_mm} نسبت به مرکز ستون (0, 0)."""
    B = max(250.0, float(B_mm or 700.0))
    D = max(250.0, float(D_mm or 700.0))
    dc = max(100.0, min(B - 40.0, float(col_d_mm or 400.0)))
    bfc = max(100.0, min(D - 40.0, float(col_bf_mm or 400.0)))
    ts = max(8.0, float(t_mm or 15.0))
    hs = max(100.0, float(h_mm or 250.0))
    aw = max(5.0, float(aw_mm or 8.0))
    pr = str(preset or "BOX_8_SIDES").strip().upper()

    if pr == "NONE":
        return []

    hx_in, hx_out = round(0.5 * dc, 1), round(0.5 * B, 1)
    hy_in, hy_out = round(0.5 * bfc, 1), round(0.5 * D, 1)
    y_fl = round(max(20.0, 0.5 * bfc - 0.5 * ts), 1)
    x_fl = round(max(20.0, 0.5 * dc - 0.5 * ts), 1)

    segs: List[Dict[str, float]] = []

    def _add(x1: float, y1: float, x2: float, y2: float) -> None:
        if math.hypot(x2 - x1, y2 - y1) >= 20.0:
            segs.append({
                "x1": round(x1, 1), "y1": round(y1, 1),
                "x2": round(x2, 1), "y2": round(y2, 1),
                "t_mm": round(ts, 1), "h_mm": round(hs, 1), "aw_mm": round(aw, 1),
            })

    if pr == "FLANGE_EXT_X":
        for ys in (-y_fl, +y_fl):
            _add(-hx_in, ys, -hx_out, ys)
            _add(+hx_in, ys, +hx_out, ys)
    elif pr == "FOUR_SIDES_RADIAL":
        _add(-hx_in, 0.0, -hx_out, 0.0)
        _add(+hx_in, 0.0, +hx_out, 0.0)
        _add(0.0, -hy_in, 0.0, -hy_out)
        _add(0.0, +hy_in, 0.0, +hy_out)
    else:
        # BOX_8_SIDES: امتداد وجوه ستون در هر دو جهت X و Y (۸ لچکی کلاسیک)
        for ys in (-y_fl, +y_fl):
            _add(-hx_in, ys, -hx_out, ys)
            _add(+hx_in, ys, +hx_out, ys)
        for xs in (-x_fl, +x_fl):
            _add(xs, -hy_in, xs, -hy_out)
            _add(xs, +hy_in, xs, +hy_out)

    return segs


def default_base_plate_spec(
    col_d_mm: float = 400.0,
    col_bf_mm: float = 400.0,
    sub_type: str = "BIAXIAL_FIXED",
) -> Dict[str, Any]:
    """تولید مشخصات اولیه تمیز با مختصات (0,0) متناسب با ابعاد ستون مرجع."""
    dc = max(160.0, float(col_d_mm or 400.0))
    bfc = max(160.0, float(col_bf_mm or 400.0))
    B = math.ceil((dc + 260.0) / 50.0) * 50.0
    D = math.ceil((bfc + 260.0) / 50.0) * 50.0
    is_pin = (str(sub_type or "").upper() == "PINNED")
    anchors = generate_anchor_coords_preset(
        B, D, edge_mm=65.0,
        n_x=2 if is_pin else 3,
        n_y=2 if is_pin else 3,
        pattern="CORNERS_4" if is_pin else "FOUR_SIDED",
    )
    stiffeners = [] if is_pin else generate_stiffener_segments_preset(
        B, D, dc, bfc, t_mm=15.0, h_mm=250.0, aw_mm=8.0, preset="BOX_8_SIDES",
    )
    return {
        "B_mm": B,
        "D_mm": D,
        "tp_mm": 25.0 if is_pin else 35.0,
        "grout_mm": 50.0,
        "fc_mpa": 25.0,
        "plate_steel": "ST37",
        "override_is_cft": "AUTO",
        "air_vent_hole_mm": 120.0 if max(B, D) >= 550.0 else 0.0,
        "anchor_grade": "CK45",
        "anchor_diam_mm": 24.0 if is_pin else 28.0,
        "anchor_embed_mm": 500.0 if is_pin else 650.0,
        "anchor_end_type": "HOOK_90",
        "anchors": anchors,
        "stiffeners": stiffeners,
        "has_shear_key": False,
        "shear_key_profile": "IPE180",
        "shear_key_length_mm": 250.0,
        "weld_col_to_plate_mm": 10.0,
    }


def normalize_base_plate_spec(raw: Optional[Dict[str, Any]], col_d_mm: float = 400.0, col_bf_mm: float = 400.0, sub_type: str = "BIAXIAL_FIXED") -> Dict[str, Any]:
    """نرمال‌سازی و اعتبارسنجی مقادیر ورودی spec کف‌ستون دستی."""
    base = default_base_plate_spec(col_d_mm, col_bf_mm, sub_type)
    if not raw or not isinstance(raw, dict):
        return base
    out = dict(base)
    for k in ("B_mm", "D_mm", "tp_mm", "grout_mm", "fc_mpa", "air_vent_hole_mm",
              "anchor_diam_mm", "anchor_embed_mm", "shear_key_length_mm", "weld_col_to_plate_mm"):
        if k in raw and raw[k] is not None and raw[k] != "":
            try:
                out[k] = float(raw[k])
            except Exception:
                pass
    out["B_mm"] = max(200.0, out["B_mm"])
    out["D_mm"] = max(200.0, out["D_mm"])
    out["tp_mm"] = max(10.0, out["tp_mm"])
    out["grout_mm"] = max(20.0, out["grout_mm"])
    out["fc_mpa"] = max(15.0, out["fc_mpa"])
    out["anchor_diam_mm"] = max(16.0, out["anchor_diam_mm"])
    out["anchor_embed_mm"] = max(250.0, out["anchor_embed_mm"])

    for k in ("plate_steel", "override_is_cft", "anchor_grade", "anchor_end_type", "shear_key_profile"):
        if k in raw and raw[k]:
            out[k] = str(raw[k]).strip().upper()
    if "has_shear_key" in raw:
        out["has_shear_key"] = bool(raw["has_shear_key"])

    if "anchors" in raw and isinstance(raw["anchors"], list):
        clean_a: List[List[float]] = []
        for pt in raw["anchors"]:
            if isinstance(pt, (list, tuple)) and len(pt) >= 2:
                try:
                    clean_a.append([round(float(pt[0]), 1), round(float(pt[1]), 1)])
                except Exception:
                    pass
            elif isinstance(pt, dict) and "x" in pt and "y" in pt:
                try:
                    clean_a.append([round(float(pt["x"]), 1), round(float(pt["y"]), 1)])
                except Exception:
                    pass
        out["anchors"] = clean_a

    if "stiffeners" in raw and isinstance(raw["stiffeners"], list):
        clean_s: List[Dict[str, float]] = []
        for s in raw["stiffeners"]:
            if not isinstance(s, dict):
                continue
            try:
                x1, y1 = round(float(s.get("x1", 0.0)), 1), round(float(s.get("y1", 0.0)), 1)
                x2, y2 = round(float(s.get("x2", 0.0)), 1), round(float(s.get("y2", 0.0)), 1)
                if math.hypot(x2 - x1, y2 - y1) < 10.0:
                    continue
                clean_s.append({
                    "x1": x1, "y1": y1, "x2": x2, "y2": y2,
                    "t_mm": max(6.0, round(float(s.get("t_mm", 15.0) or 15.0), 1)),
                    "h_mm": max(60.0, round(float(s.get("h_mm", 250.0) or 250.0), 1)),
                    "aw_mm": max(4.0, round(float(s.get("aw_mm", 8.0) or 8.0), 1)),
                })
            except Exception:
                pass
        out["stiffeners"] = clean_s

    return out


def _custom_geometry_and_anchor_checks(
    spec: Dict[str, Any],
    col_d_mm: float,
    col_bf_mm: float,
    Pu_comp_min_kN: float,
    Pu_tension_kN: float,
    Mux_kNm: float,
    Muy_kNm: float,
    Veq_kN: float,
) -> Tuple[List[CheckItem], List[str]]:
    """کنترل‌های دقیق هندسی و مکانیکی روی مختصات دستی (0,0) میل‌مهارها و سخت‌کننده‌ها."""
    checks: List[CheckItem] = []
    warns: List[str] = []

    B = float(spec["B_mm"])
    D = float(spec["D_mm"])
    db = float(spec["anchor_diam_mm"])
    anchors: List[List[float]] = list(spec.get("anchors") or [])
    stiffeners: List[Dict[str, float]] = list(spec.get("stiffeners") or [])

    # ۱) کنترل تعداد، فاصله از لبه ورق و عدم تداخل میل‌مهار با بدنه ستون
    e_min_req = max(35.0, 1.5 * db)
    half_b, half_d = 0.5 * B, 0.5 * D
    half_col_x, half_col_y = 0.5 * col_d_mm, 0.5 * col_bf_mm

    if len(anchors) < 4:
        warns.append(f"تعداد میل‌مهارهای تعریف‌شده ({len(anchors)}) کمتر از حداقل ۴ عدد آیین‌نامه‌ای (بند ۱۰-۳-۲-۱۴) است.")

    min_edge_found = 9999.0
    n_outside = 0
    n_inside_col = 0
    for ax, ay in anchors:
        ex = half_b - abs(ax)
        ey = half_d - abs(ay)
        e_pt = min(ex, ey)
        if e_pt < min_edge_found:
            min_edge_found = e_pt
        if e_pt < 0.0:
            n_outside += 1
        if (abs(ax) < half_col_x + 0.5 * db) and (abs(ay) < half_col_y + 0.5 * db):
            n_inside_col += 1

    if anchors:
        edge_ok = (n_outside == 0) and (min_edge_found >= e_min_req - 0.5)
        checks.append(CheckItem(
            "فاصله لبه مختصات دستی میل‌مهارها (e ≥ 1.5·db)",
            "10-2-9-3 / جدول ۱۰-۲-۹-۵",
            round(e_min_req, 1),
            round(max(0.1, min_edge_found), 1),
            "mm",
            f"حداقل فاصله لبه={min_edge_found:.1f}mm" + (f" | {n_outside} نقطه بیرون ورق!" if n_outside else ""),
            passed=edge_ok,
        ))
        if n_inside_col > 0:
            checks.append(CheckItem(
                "عدم تداخل مختصات میل‌مهار با مقطع ستون",
                "اجرایی / آچارخور",
                float(n_inside_col), 0.0, "عدد",
                f"{n_inside_col} میل‌مهار داخل محدوده ستون ({col_d_mm:.0f}×{col_bf_mm:.0f}mm) قرار دارد!",
                passed=False,
            ))

        # حداقل فاصله میل‌مهار تا میل‌مهار (s ≥ 3·db)
        min_sp = 9999.0
        for i in range(len(anchors)):
            for j in range(i + 1, len(anchors)):
                dij = math.hypot(anchors[i][0] - anchors[j][0], anchors[i][1] - anchors[j][1])
                if dij < min_sp:
                    min_sp = dij
        if len(anchors) >= 2:
            s_min_req = max(60.0, 3.0 * db)
            checks.append(CheckItem(
                "حداقل فاصله مرکز‌به‌مرکز میل‌مهارها (s ≥ 3·db)",
                "10-2-9-3-3",
                round(s_min_req, 1), round(max(0.1, min_sp), 1), "mm",
                f"حداقل فاصله واقعی بین نقاط={min_sp:.1f}mm",
                passed=(min_sp >= s_min_req - 0.5),
            ))

        # ۲) کنترل کشش دو‌محوره گروه میل‌مهار روی مختصات دقیق (x_i, y_i)
        #    T_i = max(0, P_t/n + Mux·|x_i|/Σx² + Muy·|y_i|/Σy² - 0.9·P_comp_min/n)  [معادله صلب الاستیک دو‌محوره]
        n_a = len(anchors)
        sum_x2 = sum((float(p[0]) ** 2) for p in anchors)
        sum_y2 = sum((float(p[1]) ** 2) for p in anchors)
        t_max_anchor = 0.0
        crit_pt = anchors[0]
        # حالت ۱: کشش خالص + لنگر دو‌محوره  |  حالت ۲: حداقل فشار + لنگر دو‌محوره
        p_net_uplift = max(float(Pu_tension_kN), -0.90 * float(Pu_comp_min_kN))
        for p in anchors:
            ax, ay = float(p[0]), float(p[1])
            t_axial = p_net_uplift / max(1, n_a)
            # Mux حول محور Y (بازو x_i) و Muy حول محور X (بازو y_i) مطابق قرارداد base_plate.py (B در راستای X، D در راستای Y)
            t_mx = (abs(float(Mux_kNm)) * 1000.0 * abs(ax) / sum_x2) if sum_x2 > 1.0 else 0.0
            t_my = (abs(float(Muy_kNm)) * 1000.0 * abs(ay) / sum_y2) if sum_y2 > 1.0 else 0.0
            t_pt = max(0.0, t_axial + t_mx + t_my)
            if t_pt > t_max_anchor:
                t_max_anchor = t_pt
                crit_pt = p

        grd = ANCHOR_ROD_GRADES.get(str(spec.get("anchor_grade", "CK45")).upper(), ANCHOR_ROD_GRADES["CK45"])
        fu_a = float(grd["fu"])
        ab_mm2 = 0.25 * math.pi * (db ** 2)
        # مقاومت کششی طراحی میل‌مهار: φ·0.75·Fu·Ab (بند ۱۰-۲-۹-۳-۶ / AISC J3.6، φ=0.75)
        phi_rnt = 0.75 * 0.75 * fu_a * ab_mm2 / 1000.0
        checks.append(CheckItem(
            f"کشش بحرانی میل‌مهار روی مختصات دستی ({n_a}Ø{db:.0f})",
            "10-2-9-3-6 / مختصات (0,0)",
            round(t_max_anchor, 1), round(phi_rnt, 1), "kN/bolt",
            f"بحرانی‌ترین نقطه: ({crit_pt[0]:.0f}, {crit_pt[1]:.0f}) mm | Σx²={sum_x2/1e6:.3f}×10⁶, Σy²={sum_y2/1e6:.3f}×10⁶",
        ))

    # ۳) کنترل محدوده و طول سخت‌کننده‌های دستی
    if stiffeners:
        n_st_out = 0
        min_ts = min(s["t_mm"] for s in stiffeners)
        max_len = 0.0
        for s in stiffeners:
            if max(abs(s["x1"]), abs(s["x2"])) > half_b + 2.0 or max(abs(s["y1"]), abs(s["y2"])) > half_d + 2.0:
                n_st_out += 1
            seg_l = math.hypot(s["x2"] - s["x1"], s["y2"] - s["y1"])
            if seg_l > max_len:
                max_len = seg_l
        fy_st = 360.0 if "52" in str(spec.get("plate_steel", "ST37")).upper() else 240.0
        slend_lim = 0.56 * math.sqrt(200_000.0 / fy_st)
        slend_act = max_len / max(1.0, min_ts)
        checks.append(CheckItem(
            f"محدوده و لاغری {len(stiffeners)} سخت‌کننده دستی (b/ts ≤ {slend_lim:.1f})",
            "جدول ۱۰-۲-۲-۱",
            round(slend_act, 2), round(slend_lim, 2), "-",
            f"طول بیشینه={max_len:.0f}mm، ts_min={min_ts:.0f}mm" + (f" | {n_st_out} خط بیرون ورق!" if n_st_out else ""),
            passed=(n_st_out == 0) and (slend_act <= slend_lim + 0.05),
        ))

    return checks, warns


def evaluate_custom_base_plate_type(
    snap: StructuralModelSnapshot,
    design_params: DesignParameters,
    custom_type: CustomTypeSpec,
    spec_override: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    کنترل دسته‌ای یک تیپ دستی کف‌ستون روی کل ستون‌های منتسب‌شده با نیروهای واقعی ETABS.
    خروجی شامل:
      - نتیجه تک‌تک ستون‌ها (member_results)
      - ستون بحرانی و کنترل‌های کامل آن (governing_checks, design_result)
      - به‌روزرسانی خودکار custom_type.audit_summary
    """
    cols_valid: List[ColumnData] = [
        snap.columns[cid] for cid in (custom_type.member_ids or [])
        if cid in snap.columns and snap.columns[cid].section is not None
    ]
    if not cols_valid:
        raise ValueError(f"هیچ ستون معتبری به تیپ «{custom_type.type_id}» منتسب نشده است. ابتدا ستون‌ها را روی پلان انتخاب و منتسب کنید.")

    ref_sec = cols_valid[0].section
    assert ref_sec is not None
    ref_d = ref_sec.d * 1000.0
    ref_bf = (ref_sec.bf if ref_sec.bf > 0 else ref_sec.d) * 1000.0
    spec = normalize_base_plate_spec(spec_override if spec_override is not None else custom_type.spec, ref_d, ref_bf, custom_type.sub_type)

    is_52 = "52" in str(spec.get("plate_steel", "ST37")).upper()
    anchors = list(spec.get("anchors") or [])
    stiffeners = list(spec.get("stiffeners") or [])
    has_stiff = len(stiffeners) > 0
    avg_ts = max((s["t_mm"] for s in stiffeners), default=0.0) if has_stiff else 0.0
    avg_hs = max((s["h_mm"] for s in stiffeners), default=0.0) if has_stiff else 0.0
    avg_aw = max((s["aw_mm"] for s in stiffeners), default=8.0) if has_stiff else 0.0

    # محاسبه edge_dist واقعی از مختصات میل‌مهارها
    e_calc = 65.0
    if anchors:
        es = [min(0.5 * spec["B_mm"] - abs(p[0]), 0.5 * spec["D_mm"] - abs(p[1])) for p in anchors]
        e_calc = max(35.0, round(min(es), 1))

    bpp = BasePlateParams(
        fixity_mode=str(custom_type.sub_type or "BIAXIAL_FIXED").upper(),
        anchor_layout_pattern="PERIMETER_4" if len(anchors) >= 6 else "TWO_SIDED",
        bearing_method="UNIFORM",
        fc_mpa=float(spec["fc_mpa"]),
        plate_fy_mpa=360.0 if is_52 else 240.0,
        plate_fu_mpa=520.0 if is_52 else 370.0,
        anchor_grade=str(spec["anchor_grade"]),
        grout_thickness_mm=float(spec["grout_mm"]),
        stiffener_mode="ALWAYS" if has_stiff else "NEVER",
        shear_key_mode="ALWAYS" if bool(spec.get("has_shear_key", False)) else "NEVER",
        override_is_cft=str(spec.get("override_is_cft", "AUTO")).upper(),
        override_B_mm=float(spec["B_mm"]),
        override_D_mm=float(spec["D_mm"]),
        override_tp_mm=float(spec["tp_mm"]),
        override_edge_dist_mm=e_calc,
        override_n_anchors=max(4, len(anchors)),
        override_anchor_diam_mm=float(spec["anchor_diam_mm"]),
        override_stiffener_thk_mm=avg_ts if has_stiff else 0.0,
        override_stiffener_height_mm=avg_hs if has_stiff else 0.0,
        override_shear_key_profile=str(spec.get("shear_key_profile", "")) if bool(spec.get("has_shear_key", False)) else "",
        override_shear_key_length_mm=float(spec.get("shear_key_length_mm", 0.0)) if bool(spec.get("has_shear_key", False)) else 0.0,
    )

    member_results: List[Dict[str, Any]] = []
    gov_res: Optional[BasePlateDesignResult] = None
    gov_col: Optional[ColumnData] = None
    gov_dcr = -1.0
    n_ok = 0
    n_ng = 0

    for col in cols_valid:
        sec = col.section
        assert sec is not None
        braces = _find_braces_at_column_bottom(col, snap)
        dm = extract_column_base_demands(col, snap, design_params, bpp, connected_braces=braces)
        pu_c = float(dm["pu_comp_kN"])
        pu_t = float(dm["pu_tens_kN"])
        pu_min = float(dm.get("pu_comp_min_kN", pu_c) or 0.0)
        pu_in = -pu_t if (pu_c < 1.0 and pu_t > 1.0) else pu_c

        cd_mm = sec.d * 1000.0
        cbf_mm = (sec.bf if sec.bf > 0 else sec.d) * 1000.0
        ctf_mm = max(6.0, sec.tf * 1000.0)
        ctw_mm = max(6.0, sec.tw * 1000.0)
        h_eff = float(dm.get("story_height_m", col.length_real or col.length_geom or 4.0))

        res = design_single_base_plate(
            col_name=col.name, col_label=col.label, story=col.story,
            section_name=col.section_name, shape_family=sec.shape_family,
            col_d_mm=cd_mm, col_bf_mm=cbf_mm, col_tf_mm=ctf_mm, col_tw_mm=ctw_mm,
            Pu_kN=pu_in, Mux_kNm=float(dm["mux_kNm"]), Muy_kNm=float(dm["muy_kNm"]),
            Vx_kN=float(dm["vx_kN"]), Vy_kN=float(dm["vy_kN"]),
            bp_params=bpp, Pu_tension_kN=pu_t, Pu_comp_min_kN=pu_min,
            col_height_m=h_eff, brace_horiz_kN=float(dm["brace_h_kN"]),
            gov_combo=dm["gov_combo"], demand_source=dm["source"],
            is_demand_critical_weld=dm["is_demand_critical_weld"],
            detected_is_cft=_detect_col_is_cft(col),
        )

        # اعمال دقیق مختصات دستی (0,0) روی خروجی res تا DXF و Tekla دقیقاً همان‌ها را بسازند!
        res.B_mm = float(spec["B_mm"])
        res.D_mm = float(spec["D_mm"])
        res.tp_mm = float(spec["tp_mm"])
        res.grout_mm = float(spec["grout_mm"])
        res.air_vent_hole_mm = float(spec.get("air_vent_hole_mm", 0.0))
        res.anchor_diam_draw_mm = float(spec["anchor_diam_mm"])
        res.anchor_embed_mm = float(spec["anchor_embed_mm"])
        res.anchor_end_type = str(spec["anchor_end_type"])
        res.anchor_coords_mm = [list(p) for p in anchors]
        res.n_anchors_total = len(anchors)
        res.has_stiffeners = has_stiff
        res.stiffener_thk_mm = avg_ts
        res.stiffener_height_mm = avg_hs
        res.stiffener_count_total = len(stiffeners)
        res.weld_stiff_to_col_mm = avg_aw
        res.weld_stiff_to_plate_mm = avg_aw
        res.custom_stiffener_segments_mm = [dict(s) for s in stiffeners]
        res.has_shear_key = bool(spec.get("has_shear_key", False))
        if res.has_shear_key:
            res.shear_key_profile = str(spec.get("shear_key_profile", "IPE180"))
            res.shear_key_length_mm = float(spec.get("shear_key_length_mm", 250.0))

        # افزودن کنترل‌های اختصاصی مختصات دستی (0,0)
        extra_chks, extra_warns = _custom_geometry_and_anchor_checks(
            spec, cd_mm, cbf_mm, pu_min, pu_t,
            float(dm["mux_kNm"]), float(dm["muy_kNm"]),
            math.hypot(float(dm["vx_kN"]), float(dm["vy_kN"])),
        )
        res.checks.extend(extra_chks)
        res.warnings.extend(extra_warns)

        # بازمحاسبه وضعیت نهایی با لحاظ کنترل‌های مختصات دستی
        dcr_vals = [float(c.dcr) for c in res.checks if c.capacity > 1e-9 and c.passed is None]
        if not dcr_vals:
            dcr_vals = [float(c.dcr) for c in res.checks if c.capacity > 1e-9]
        res.max_dcr = round(max(dcr_vals), 3) if dcr_vals else 0.0
        res.is_ok = all(c.is_ok for c in res.checks)
        worst_c = max(res.checks, key=lambda c: (0 if c.is_ok else 100.0) + float(c.dcr)) if res.checks else None
        res.governing_check = worst_c.name if worst_c else "-"

        if res.is_ok:
            n_ok += 1
        else:
            n_ng += 1

        member_results.append({
            "col_name": col.name,
            "col_label": col.label,
            "story": col.story,
            "section": col.section_name,
            "Pu_comp_kN": round(pu_c, 1),
            "Pu_tens_kN": round(pu_t, 1),
            "Mux_kNm": round(float(dm["mux_kNm"]), 1),
            "Muy_kNm": round(float(dm["muy_kNm"]), 1),
            "Veq_kN": round(math.hypot(float(dm["vx_kN"]), float(dm["vy_kN"])), 1),
            "max_dcr": res.max_dcr,
            "is_ok": res.is_ok,
            "governing": res.governing_check,
        })

        score = (0.0 if res.is_ok else 100.0) + float(res.max_dcr)
        if score > gov_dcr:
            gov_dcr = score
            gov_res = res
            gov_col = col

    assert gov_res is not None and gov_col is not None
    overall_ok = (n_ng == 0)
    max_dcr_all = max(m["max_dcr"] for m in member_results)

    audit = {
        "checked_count": len(member_results),
        "ok_count": n_ok,
        "ng_count": n_ng,
        "max_dcr": round(max_dcr_all, 3),
        "is_ok": overall_ok,
        "governing_col": gov_col.name,
        "governing_label": gov_col.label,
        "governing_check": gov_res.governing_check,
    }
    custom_type.audit_summary = audit

    return {
        "type_id": custom_type.type_id,
        "mode": custom_type.mode,
        "spec": spec,
        "audit": audit,
        "member_results": sorted(member_results, key=lambda r: (r["is_ok"], -r["max_dcr"])),
        "governing_checks": [c.to_dict() for c in gov_res.checks],
        "warnings": list(gov_res.warnings or []),
        "design_result_obj": gov_res,
        "params_obj": bpp,
    }


def apply_custom_base_plates_to_summary(
    snap: StructuralModelSnapshot,
    design_params: DesignParameters,
    registry: CustomTypeRegistry,
    existing_summary: Optional[BasePlateProjectSummary] = None,
) -> Tuple[BasePlateProjectSummary, Dict[str, Any]]:
    """
    تزریق تمام تیپ‌های دستی کف‌ستون (BASE_PLATE) به BasePlateProjectSummary پروژه:
      • در حالت AS_SPECIFIED و CHECK، مختصات دقیق (0,0) میل‌مهارها و سخت‌کننده‌ها مستقیماً روی
        BasePlateDesignResult ثبت می‌شود تا خروجی DXF و مدل Tekla دقیقاً همان نقشه مصوب را ترسیم کنند!
      • ستون‌های پایه‌ای که هنوز تیپ دستی ندارند از خلاصه خودکار پروژه حفظ می‌شوند.
    """
    bp_customs = [t for t in registry.types.values() if t.category == "BASE_PLATE" and t.member_ids]
    if not bp_customs:
        raise ValueError("هیچ تیپ دستی کف‌ستونی با ستون‌های منتسب‌شده تعریف نشده است.")

    if existing_summary is None:
        summary = run_base_plate_typification(snap, design_params)
    else:
        summary = copy.deepcopy(existing_summary)

    custom_groups: List[BasePlateTypeGroup] = []
    claimed_cols: set = set()
    applied_info: List[Dict[str, Any]] = []

    for ct in bp_customs:
        ev = evaluate_custom_base_plate_type(snap, design_params, ct)
        gov_res: BasePlateDesignResult = ev["design_result_obj"]
        spec = ev["spec"]

        # اگر حالت AS_SPECIFIED باشد، یادداشت قفل مصوب اضافه می‌کنیم (خروجی DXF/Tekla با ابعاد دقیق مصوب)
        if ct.mode == "AS_SPECIFIED":
            gov_res.warnings.insert(0, f"تیپ «{ct.type_id}» در حالت قفل ابعاد مصوب (AS_SPECIFIED) برای تحویل مستقیم CAD/Tekla ثبت شده است.")

        valid_cols = [snap.columns[c] for c in ct.member_ids if c in snap.columns and snap.columns[c].section is not None]
        if not valid_cols:
            continue
        rep_c = valid_cols[0]
        st_counts: Dict[str, int] = {}
        m_recs: List[Dict[str, Any]] = []
        ev_by_col = {m["col_name"]: m for m in ev["member_results"]}
        for c in valid_cols:
            claimed_cols.add(c.name)
            st_counts[c.story] = st_counts.get(c.story, 0) + 1
            bx, by, bz = c.coord_i if c.coord_i[2] <= c.coord_j[2] else c.coord_j
            mr = ev_by_col.get(c.name, {})
            m_recs.append({
                "name": c.name, "label": c.label, "story": c.story,
                "x_m": round(float(bx), 3), "y_m": round(float(by), 3), "z_bot_m": round(float(bz), 3),
                "height_m": round(float(c.length_geom or 4.0), 2),
                "pu_comp_kN": float(mr.get("Pu_comp_kN", 0.0)),
                "pu_tens_kN": float(mr.get("Pu_tens_kN", 0.0)),
                "mux_kNm": float(mr.get("Mux_kNm", 0.0)),
                "muy_kNm": float(mr.get("Muy_kNm", 0.0)),
                "vx_kN": float(mr.get("Veq_kN", 0.0)),
                "vy_kN": 0.0,
                "max_dcr": float(mr.get("max_dcr", gov_res.max_dcr)),
                "is_ok": bool(mr.get("is_ok", gov_res.is_ok)),
            })

        grp = BasePlateTypeGroup(
            type_id=ct.type_id,
            section_name=rep_c.section_name,
            shape_family=rep_c.section.shape_family if rep_c.section else "BOX",
            is_cft=_detect_col_is_cft(rep_c),
            stories=sorted(st_counts.keys()),
            story_counts=st_counts,
            member_col_names=[c.name for c in valid_cols],
            member_col_labels=[c.label for c in valid_cols],
            member_records=m_recs,
            member_count=len(valid_cols),
            is_custom_override=True,
            design_result=gov_res,
            envelope_demands={
                "custom_spec": spec,
                "custom_mode": ct.mode,
            },
        )
        custom_groups.append(grp)
        applied_info.append({
            "type_id": ct.type_id,
            "mode": ct.mode,
            "member_count": len(valid_cols),
            "anchors": len(spec.get("anchors") or []),
            "stiffeners": len(spec.get("stiffeners") or []),
            "max_dcr": ev["audit"]["max_dcr"],
            "is_ok": ev["audit"]["is_ok"],
        })

    # حذف ستون‌های پوشش‌داده‌شده از تیپ‌های خودکار قبلی (جلوگیری از تکرار ستون در DXF و Tekla!)
    remaining_auto: List[BasePlateTypeGroup] = []
    for old_g in (summary.types or []):
        if old_g.type_id in {g.type_id for g in custom_groups}:
            continue
        rem_names = [cn for cn in old_g.member_col_names if cn not in claimed_cols]
        if not rem_names:
            continue
        rem_set = set(rem_names)
        old_g.member_col_names = rem_names
        old_g.member_records = [m for m in old_g.member_records if m.get("name") in rem_set]
        old_g.member_col_labels = [m.get("label", "") for m in old_g.member_records]
        st_c: Dict[str, int] = {}
        for m in old_g.member_records:
            st = str(m.get("story", ""))
            st_c[st] = st_c.get(st, 0) + 1
        old_g.story_counts = st_c
        old_g.stories = sorted(st_c.keys())
        old_g.member_count = len(rem_names)
        remaining_auto.append(old_g)

    summary.types = custom_groups + remaining_auto
    summary.col_to_type_id = {}
    for g in summary.types:
        for cn in g.member_col_names:
            summary.col_to_type_id[cn] = g.type_id
    summary.recompute_totals()

    return summary, {
        "applied_custom_types": applied_info,
        "custom_columns_count": len(claimed_cols),
        "remaining_auto_types": len(remaining_auto),
        "total_types": len(summary.types),
        "total_base_columns": summary.total_base_columns,
    }


def seed_bp_spec_from_auto_designer(
    snap: StructuralModelSnapshot,
    design_params: DesignParameters,
    custom_type: CustomTypeSpec,
) -> Dict[str, Any]:
    """اجرای مستقیم طراح اصلی design/base_plate.py (design_single_base_plate) روی ستون بحرانی تیپ و استخراج مختصات (0,0)."""
    cols_valid = [
        snap.columns[cid] for cid in (custom_type.member_ids or [])
        if cid in snap.columns and snap.columns[cid].section is not None
    ]
    if not cols_valid:
        raise ValueError(f"هیچ ستون معتبری به تیپ «{custom_type.type_id}» منتسب نشده است.")

    bpp = BasePlateParams(fixity_mode=str(custom_type.sub_type or "BIAXIAL_FIXED").upper())
    best_col = cols_valid[0]
    best_dm = None
    best_score = -1.0
    for c in cols_valid:
        brs = _find_braces_at_column_bottom(c, snap)
        dm = extract_column_base_demands(c, snap, design_params, bpp, connected_braces=brs)
        sc = float(dm["meq_kNm"]) * 3.0 + float(dm["veq_kN"]) + 0.1 * float(dm["pu_comp_kN"])
        if sc > best_score:
            best_score = sc
            best_col = c
            best_dm = dm
    assert best_dm is not None and best_col.section is not None
    sec = best_col.section
    pu_c, pu_t = float(best_dm["pu_comp_kN"]), float(best_dm["pu_tens_kN"])
    pu_min = float(best_dm.get("pu_comp_min_kN", pu_c) or 0.0)
    pu_in = -pu_t if (pu_c < 1.0 and pu_t > 1.0) else pu_c

    r = design_single_base_plate(
        col_name=best_col.name, col_label=best_col.label, story=best_col.story,
        section_name=best_col.section_name, shape_family=sec.shape_family,
        col_d_mm=sec.d * 1000.0, col_bf_mm=(sec.bf if sec.bf > 0 else sec.d) * 1000.0,
        col_tf_mm=max(6.0, sec.tf * 1000.0), col_tw_mm=max(6.0, sec.tw * 1000.0),
        Pu_kN=pu_in, Mux_kNm=float(best_dm["mux_kNm"]), Muy_kNm=float(best_dm["muy_kNm"]),
        Vx_kN=float(best_dm["vx_kN"]), Vy_kN=float(best_dm["vy_kN"]),
        bp_params=bpp, Pu_tension_kN=pu_t, Pu_comp_min_kN=pu_min,
        col_height_m=float(best_dm.get("story_height_m", best_col.length_geom or 4.0)),
        brace_horiz_kN=float(best_dm["brace_h_kN"]),
        gov_combo=best_dm["gov_combo"], demand_source=best_dm["source"],
        is_demand_critical_weld=best_dm["is_demand_critical_weld"],
        detected_is_cft=_detect_col_is_cft(best_col),
    )

    # تبدیل موقعیت سخت‌کننده‌های طراح اصلی به خطوط مختصاتی (x1,y1)->(x2,y2)
    segs: List[Dict[str, float]] = []
    if r.has_stiffeners:
        hx_i, hx_o = round(0.5 * r.col_d_mm, 1), round(0.5 * r.B_mm, 1)
        hy_i, hy_o = round(0.5 * r.col_bf_mm, 1), round(0.5 * r.D_mm, 1)
        ts, hs, aw = round(float(r.stiffener_thk_mm or 15.0), 1), round(float(r.stiffener_height_mm or 250.0), 1), round(float(r.weld_stiff_to_col_mm or 8.0), 1)
        for ym in (r.stiffener_y_positions_mm or []):
            for sgn in (-1.0, 1.0):
                segs.append({"x1": round(sgn * hx_i, 1), "y1": round(float(ym), 1), "x2": round(sgn * hx_o, 1), "y2": round(float(ym), 1), "t_mm": ts, "h_mm": hs, "aw_mm": aw})
        for xm in (r.stiffener_x_positions_mm or []):
            for sgn in (-1.0, 1.0):
                segs.append({"x1": round(float(xm), 1), "y1": round(sgn * hy_i, 1), "x2": round(float(xm), 1), "y2": round(sgn * hy_o, 1), "t_mm": ts, "h_mm": hs, "aw_mm": aw})

    return {
        "B_mm": round(float(r.B_mm), 1),
        "D_mm": round(float(r.D_mm), 1),
        "tp_mm": round(float(r.tp_mm), 1),
        "grout_mm": round(float(r.grout_mm or 50.0), 1),
        "fc_mpa": round(float(bpp.fc_mpa), 1),
        "plate_steel": "ST52" if float(bpp.plate_fy_mpa) >= 340.0 else "ST37",
        "override_is_cft": "YES" if r.is_cft else "NO",
        "air_vent_hole_mm": round(float(r.air_vent_hole_mm or 0.0), 1),
        "anchor_grade": str(bpp.anchor_grade),
        "anchor_diam_mm": round(float(r.anchor_diam_draw_mm or 24.0), 1),
        "anchor_embed_mm": round(float(r.anchor_embed_mm or 600.0), 1),
        "anchor_end_type": str(r.anchor_end_type or "HOOK_90"),
        "anchors": [[round(float(p[0]), 1), round(float(p[1]), 1)] for p in (r.anchor_coords_mm or [])],
        "stiffeners": segs,
        "has_shear_key": bool(r.has_shear_key),
        "shear_key_profile": str(r.shear_key_profile or "IPE180"),
        "shear_key_length_mm": round(float(r.shear_key_length_mm or 250.0), 1),
        "weld_col_to_plate_mm": 10.0,
    }
