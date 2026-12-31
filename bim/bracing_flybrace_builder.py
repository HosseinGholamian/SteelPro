# -*- coding: utf-8 -*-
"""
bim/bracing_flybrace_builder.py
گام ۵ — سازنده سه‌بعدی دقیق اتصالات مهاربندها (ورق‌های گاست چندضلعی واقعی) و مهار جانبی بال تیر (Fly-Brace):

  ۱. ورق‌های گاست مهاربندها (Brace Gusset Plates — منطبق با مبحث ۱۰-۳ و روش وایتمور/تورنتون):
     - تشخیص خودکار دو حالت هندسی در هر انتهای مهاربند:
       • گاست گوشه (Corner Gusset — تلاقی مهاربند با ستون و تیر): ورق چندضلعی ۵/۶رأسی تمیز بین بر ستون و
         زیر بال تیر (با لحاظ دقیق T.O.S. و عمق تیر) امتدادیافته به اندازه طول جوش + خط مفصل 2t.
       • گاست میانی تیر (Chevron / V / Inverted-V / EBF Mid-Beam Gusset): ورق ذوزنقه‌ای/پنج‌ضلعی متصل به
         بال پایین یا بالای تیر در نقطه تلاقی دو مهاربند هم‌نقطه.
     - پشتیبانی از داده‌های دقیق GussetPlateDesignResult (ضخامت واقعی، طول جوش، عرض وایتمور، خط مفصل 2t)
       و همچنین فال‌بک هوشمند هندسی اگر کاربر هنوز اسکن منوی ۷ را نزده باشد.

  ۲. مهار جانبی بال فشاری تیرها (Fly-Brace — مطابق design/beam_bracing.py و پیوست ۶ / AISC Appendix 6):
     - در تک‌تک موقعیت‌های محاسبه‌شده (brace_positions_m):
       • جفت سخت‌کننده عرضی جان تیر (Transverse Web Stiffeners) در صورت نیاز (stiffener_needed)
       • نبشی مایل واقعی L-شکل (یک‌طرفه یا جفتی دوطرفه) از پایین سخت‌کننده تا زیر دال سقف
       • ورق اتصال پایینی روی سخت‌کننده + صفحه کاشت فوقانی (Embed Plate) زیر دال + گل‌میخ‌های برش‌گیر (Headed Studs)

تمام اجزای هر گاست یا ایستگاه Fly-Brace در یک IfcElementAssembly مستقل با Pset مهندسی کامل ذخیره می‌شوند.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence, Tuple

from core.models import StructuralModelSnapshot
from bim.geometry_engine import (
    ResolvedBeam3D,
    ResolvedBrace3D,
    ResolvedColumn3D,
    Vec3,
    beam_local_basis,
    v_add,
    v_cross,
    v_len,
    v_norm,
    v_scale,
    v_sub,
)
from bim.step_writer import IFC4StepWriter


@dataclass
class BracingFlyBraceStats:
    gusset_assemblies: int = 0
    gusset_plates: int = 0
    flybrace_assemblies: int = 0
    flybrace_members: int = 0
    flybrace_plates: int = 0
    flybrace_studs: int = 0


def _parse_angle_profile(profile_str: str) -> Tuple[float, float]:
    """استخراج (عرض ساق، ضخامت) از نام پروفیل نبشی مانند 'L60x6' یا 'L80×8'."""
    m = re.search(r"L\s*(\d+(?:\.\d+)?)\s*[xX×]\s*(\d+(?:\.\d+)?)", str(profile_str or ""))
    if m:
        return max(35.0, float(m.group(1))), max(4.0, float(m.group(2)))
    return 60.0, 6.0


def _find_nearest_beam_depth_mm(
    pt_mm: Vec3,
    story: str,
    resolved_beams: Dict[str, ResolvedBeam3D],
) -> float:
    """یافتن عمق تیر متصل به گره مهاربند (جهت تراز دقیق لبه افقی ورق گاست زیر بال تیر بدون تداخل)."""
    best_d = 0.0
    for rb in resolved_beams.values():
        if rb.story != story:
            continue
        # بررسی نزدیکی به انتهای I/J یا وسط تیر
        for ep in (rb.cl_p_i_mm, rb.cl_p_j_mm):
            if math.hypot(pt_mm[0] - ep[0], pt_mm[1] - ep[1]) <= 600.0 and abs(pt_mm[2] - rb.tos_z_i_mm) <= 500.0:
                best_d = max(best_d, rb.d_mm)
        # بررسی نزدیکی به طول تیر (برای شورون میانی)
        vx = rb.cl_p_j_mm[0] - rb.cl_p_i_mm[0]
        vy = rb.cl_p_j_mm[1] - rb.cl_p_i_mm[1]
        l2 = vx * vx + vy * vy
        if l2 > 1e4 and abs(pt_mm[2] - rb.tos_z_i_mm) <= 450.0:
            t = max(0.0, min(1.0, ((pt_mm[0] - rb.cl_p_i_mm[0]) * vx + (pt_mm[1] - rb.cl_p_i_mm[1]) * vy) / l2))
            cx = rb.cl_p_i_mm[0] + t * vx
            cy = rb.cl_p_i_mm[1] + t * vy
            if math.hypot(pt_mm[0] - cx, pt_mm[1] - cy) <= 350.0:
                best_d = max(best_d, rb.d_mm)
    return best_d if best_d >= 120.0 else 360.0


def _find_col_half_width_mm(
    pt_mm: Vec3,
    u_horiz: Tuple[float, float],
    story: str,
    resolved_columns: Dict[str, ResolvedColumn3D],
) -> Tuple[bool, float]:
    """بررسی وجود ستون در گره مهاربند و بازگشت (has_column, half_width_mm)."""
    best_dist = 1e9
    best_hw = 0.0
    for rc in resolved_columns.values():
        cx = 0.5 * (rc.p_bot_mm[0] + rc.p_top_mm[0])
        cy = 0.5 * (rc.p_bot_mm[1] + rc.p_top_mm[1])
        d_xy = math.hypot(pt_mm[0] - cx, pt_mm[1] - cy)
        tol = max(250.0, 0.55 * max(rc.d_mm, rc.bf_mm) + 60.0)
        if d_xy <= tol and d_xy < best_dist and (rc.p_bot_mm[2] - 400.0 <= pt_mm[2] <= rc.p_top_mm[2] + 400.0):
            best_dist = d_xy
            # تصویر ابعاد ستون در راستای افقی مهاربند
            rx, ry, _ = rc.ref_x
            lyx, lyy = -ry, rx
            ux, uy = u_horiz
            c_bf = abs(ux * rx + uy * ry)
            c_d = abs(ux * lyx + uy * lyy)
            tx = (0.5 * rc.bf_mm / c_bf) if c_bf > 1e-3 else 1e9
            ty = (0.5 * rc.d_mm / c_d) if c_d > 1e-3 else 1e9
            best_hw = min(tx, ty)
    return (best_hw > 10.0), best_hw


def _build_corner_gusset_for_brace_end(
    w: IFC4StepWriter,
    rbr: ResolvedBrace3D,
    end_idx: int,
    gus_res: Optional[Any],
    storey_pl: int,
    storey_z_mm: float,
    resolved_columns: Dict[str, ResolvedColumn3D],
    resolved_beams: Dict[str, ResolvedBeam3D],
    stats: BracingFlyBraceStats,
) -> Optional[int]:
    """
    ساخت ورق گاست چندضلعی ۵رأسی واقعی در یک انتهای مهاربند (معمولاً گره گوشه ستون-تیر):
      - صفحه ۲بعدی گاست دقیقاً در صفحه قائم مهاربند قرار دارد:
          • محور X محلی گاست = u_h (افقی به سمت داخل دهانه مهاربند)
          • محور Y محلی گاست = sgn_z * (0, 0, 1) (عمودی به سمت داخل دهانه مهاربند)
          • محور Z محلی گاست (ضخامت ورق) = عمود بر صفحه مهاربند
      - لبه عمودی گاست دقیقاً روی بر ستون و لبه افقی گاست دقیقاً روی وجه بال تیر می‌نشیند!
    """
    if end_idx == 0:
        p_node = rbr.cl_p_i_mm
        p_other = rbr.cl_p_j_mm
        u_in = rbr.u_axis
        pb_mm = rbr.pullback_i_mm
        end_lbl = "I"
    else:
        p_node = rbr.cl_p_j_mm
        p_other = rbr.cl_p_i_mm
        u_in = v_scale(rbr.u_axis, -1.0)
        pb_mm = rbr.pullback_j_mm
        end_lbl = "J"

    # جهت افقی و قائم مهاربند به سمت داخل دهانه
    h_len = math.hypot(u_in[0], u_in[1])
    if h_len < 0.08 or abs(u_in[2]) < 0.08:
        return None
    u_h: Vec3 = (u_in[0] / h_len, u_in[1] / h_len, 0.0)
    sgn_z = 1.0 if u_in[2] >= 0.0 else -1.0
    u_v: Vec3 = (0.0, 0.0, sgn_z)
    # محور عمود بر صفحه گاست (راست‌دست: n_pl = u_h × u_v)
    n_pl = v_norm(v_cross(u_h, u_v))

    # بررسی بر ستون و تراز بال تیر
    has_col, col_hw = _find_col_half_width_mm(p_node, (u_h[0], u_h[1]), rbr.story, resolved_columns)
    d_bm = _find_nearest_beam_depth_mm(p_node, rbr.story, resolved_beams)

    # افست شروع گاست از نقطه تلاقی محورها (Work Point):
    # - اگر انتهای بالایی مهاربند است (sgn_z < 0، مهاربند به سمت پایین می‌رود): بال پایین تیر در فاصله d_bm زیر Work Point است
    # - اگر انتهای پایینی مهاربند است (sgn_z > 0، مهاربند به سمت بالا می‌رود): روی بال تیر (T.O.S.) دقیقاً در y0 = 0 است
    x0 = col_hw if has_col else 0.0
    y0 = d_bm if (sgn_z < 0.0 and d_bm > 100.0) else 0.0

    # استخراج پارامترهای طراحی گاست (یا فال‌بک مهندسی از مقطع مهاربند)
    if gus_res is not None:
        t_g = max(10.0, float(getattr(gus_res, "gusset_thickness_mm", 15.0) or 15.0))
        l_w = max(160.0, float(getattr(gus_res, "weld_length_mm", 260.0) or 260.0))
        hinge_2t = max(2.0 * t_g, float(getattr(gus_res, "hinge_clearance_2t_mm", 2.0 * t_g) or (2.0 * t_g)))
        whit_w = float(getattr(gus_res, "whitmore_width_mm", 0.0) or 0.0)
    else:
        t_g = max(12.0, min(30.0, round(max(12.0, 0.08 * rbr.d_mm) / 2.0) * 2.0))
        l_w = max(180.0, min(420.0, round(1.4 * rbr.d_mm / 10.0) * 10.0))
        hinge_2t = 2.0 * t_g
        whit_w = rbr.d_mm + 2.0 * l_w * math.tan(math.radians(30.0))

    # محدودکردن طول همپوشانی تا هرگز از ۳۵٪ طول خالص مهاربند بیشتر نشود
    l_w = min(l_w, max(140.0, 0.35 * rbr.length_net_mm))

    # مختصات دو نقطه کلیدی محور مهاربند در صفحه ۲بعدی گاست (x به سمت u_h، y به سمت u_v):
    # s_end = pb_mm (انتهای کوتاه‌شده مهاربند)، s_tip = pb_mm + l_w (انتهای همپوشانی جوش روی مهاربند)
    cos_a = h_len
    sin_a = abs(u_in[2])
    s_tip = min(0.45 * rbr.length_cc_mm, pb_mm + l_w)
    tip_x = s_tip * cos_a
    tip_y = s_tip * sin_a

    # نیم‌عرض مهاربند در صفحه گاست + حاشیه جوش 35mm
    hw_br = 0.5 * rbr.d_mm + 35.0
    # بردار عمود بر محور مهاربند داخل صفحه (x, y)
    nx_2d, ny_2d = -sin_a, cos_a

    # دو گوشه آزاد گاست در انتهای همپوشانی مهاربند (دقیقاً پخ‌دار و عمود بر محور مهاربند!)
    p_top_tip = (tip_x + nx_2d * hw_br, tip_y + ny_2d * hw_br)   # سمت نزدیک به ستون (y بیشتر، x کمتر)
    p_bot_tip = (tip_x - nx_2d * hw_br, tip_y - ny_2d * hw_br)   # سمت نزدیک به تیر (x بیشتر، y کمتر)

    # محاسبه طول اتصال روی بر ستون (y_col_end) و روی بال تیر (x_bm_end) با حاشیه ایمن برای خط مفصل 2t
    y_col_end = max(y0 + 180.0, p_top_tip[1] + 25.0)
    x_bm_end = max(x0 + 180.0, p_bot_tip[0] + 25.0)

    # چندضلعی ۵رأسی تمیز گاست گوشه (یا ذوزنقه متقارن در حالت اتصال میانی تیر بدون ستون)
    if has_col:
        pts_g = [
            (x0, y0),
            (x_bm_end, y0),
            (max(x0 + 60.0, p_bot_tip[0]), max(y0 + 40.0, p_bot_tip[1])),
            (max(x0 + 40.0, p_top_tip[0]), max(y0 + 60.0, p_top_tip[1])),
            (x0, y_col_end),
        ]
    else:
        # گره روی تیر بدون ستون (مثلاً تک‌مهاربند به تیر پیوند EBF)
        x_left = max(-450.0, min(p_top_tip[0] - 50.0, x0 - 120.0))
        pts_g = [
            (x_left, y0),
            (x_bm_end, y0),
            (p_bot_tip[0], max(y0 + 40.0, p_bot_tip[1])),
            (p_top_tip[0], max(y0 + 60.0, p_top_tip[1])),
        ]

    # نقطه مبدأ ورق گاست در مختصات نسبی طبقه (مرکز ضخامت ورق دقیقاً روی محور مهاربند)
    org_rel = (
        p_node[0] - 0.5 * t_g * n_pl[0],
        p_node[1] - 0.5 * t_g * n_pl[1],
        p_node[2] - 0.5 * t_g * n_pl[2] - storey_z_mm,
    )
    mat_g = "GUSSET_ST52" if (rbr.brace.material and rbr.brace.material.fy_mpa >= 310.0) else "GUSSET_ST37"

    g_id = w.create_plate_polygon(
        name=f"BraceGusset_{rbr.brace.label}_{end_lbl}",
        tag=f"{rbr.brace.label}_{end_lbl}_GUS",
        mat_key=mat_g,
        pts_2d=pts_g,
        thickness_mm=t_g,
        origin_mm=org_rel,
        axis_z=n_pl,
        ref_x=u_h,
        pset_kv=(
            ("Brace", f"{rbr.brace.label} ({rbr.brace.section_name})"),
            ("End", end_lbl),
            ("GussetKind", "CORNER" if has_col else "MID_BEAM"),
            ("Thickness_mm", t_g),
            ("WeldLength_mm", round(l_w, 1)),
            ("WhitmoreWidth_mm", round(whit_w, 1)),
            ("HingeClearance_2t_mm", round(hinge_2t, 1)),
        ),
        pset_name="Pset_SteelConnPro_Gusset",
        rel_placement=storey_pl,
    )
    stats.gusset_plates += 1

    asm_id = w.create_assembly(
        name=f"GussetAsm_{rbr.brace.label}_{end_lbl}",
        tag=f"GUS_{rbr.brace.label}_{end_lbl}",
        storey_pl=storey_pl,
        child_ids=[g_id],
        pset_kv=(
            ("Brace", rbr.brace.label),
            ("End", end_lbl),
            ("Thickness_mm", t_g),
            ("WeldLength_mm", round(l_w, 1)),
        ),
    )
    stats.gusset_assemblies += 1
    return asm_id


def _build_chevron_double_gusset(
    w: IFC4StepWriter,
    rbr1: ResolvedBrace3D,
    end1: int,
    rbr2: ResolvedBrace3D,
    end2: int,
    gus_map: Dict[str, Any],
    storey_pl: int,
    storey_z_mm: float,
    resolved_beams: Dict[str, ResolvedBeam3D],
    stats: BracingFlyBraceStats,
) -> Optional[int]:
    """ساخت یک ورق گاست مشترک ذوزنقه‌ای/پنج‌ضلعی تمیز برای دو مهاربند هم‌گره (شورون ۷/۸ یا X)."""
    p_node = rbr1.cl_p_i_mm if end1 == 0 else rbr1.cl_p_j_mm
    u1 = rbr1.u_axis if end1 == 0 else v_scale(rbr1.u_axis, -1.0)
    u2 = rbr2.u_axis if end2 == 0 else v_scale(rbr2.u_axis, -1.0)
    h1 = math.hypot(u1[0], u1[1])
    h2 = math.hypot(u2[0], u2[1])
    if h1 < 0.08 or h2 < 0.08:
        return None
    u_h: Vec3 = (u1[0] / h1, u1[1] / h1, 0.0)
    sgn_z = 1.0 if (u1[2] + u2[2]) >= 0.0 else -1.0
    u_v: Vec3 = (0.0, 0.0, sgn_z)
    n_pl = v_norm(v_cross(u_h, u_v))

    d_bm = _find_nearest_beam_depth_mm(p_node, rbr1.story, resolved_beams)
    y0 = d_bm if (sgn_z < 0.0 and d_bm > 100.0) else 0.0

    g1 = gus_map.get(rbr1.brace.name)
    g2 = gus_map.get(rbr2.brace.name)
    t_g = max(
        12.0,
        float(getattr(g1, "gusset_thickness_mm", 0.0) or 0.0),
        float(getattr(g2, "gusset_thickness_mm", 0.0) or 0.0),
        round(max(12.0, 0.09 * max(rbr1.d_mm, rbr2.d_mm)) / 2.0) * 2.0,
    )
    l_w = max(
        180.0,
        float(getattr(g1, "weld_length_mm", 0.0) or 0.0),
        float(getattr(g2, "weld_length_mm", 0.0) or 0.0),
        1.3 * max(rbr1.d_mm, rbr2.d_mm),
    )

    # تصویر نقاط انتهای همپوشانی هر دو مهاربند روی صفحه ۲بعدی گاست
    xs_all, ys_all = [], []
    for rbr_k, end_k, u_k in ((rbr1, end1, u1), (rbr2, end2, u2)):
        pb_k = rbr_k.pullback_i_mm if end_k == 0 else rbr_k.pullback_j_mm
        s_t = min(0.42 * rbr_k.length_cc_mm, pb_k + min(l_w, 0.35 * rbr_k.length_net_mm))
        dx_k = u_k[0] * u_h[0] + u_k[1] * u_h[1]
        dy_k = u_k[2] * sgn_z
        hw_k = 0.5 * rbr_k.d_mm + 35.0
        tx, ty = s_t * dx_k, s_t * dy_k
        # عمود ۲بعدی
        ll = max(1e-6, math.hypot(dx_k, dy_k))
        nx, ny = -dy_k / ll, dx_k / ll
        xs_all.extend([tx + nx * hw_k, tx - nx * hw_k])
        ys_all.extend([ty + ny * hw_k, ty - ny * hw_k])

    x_min = min(xs_all) - 40.0
    x_max = max(xs_all) + 40.0
    y_max = max(y0 + 220.0, max(ys_all) + 25.0)
    # ذوزنقه متقارن (قاعده عریض روی تیر، دو ضلع شیب‌دار تمیز)
    pts_ch = [
        (x_min, y0),
        (x_max, y0),
        (x_max - 0.14 * (x_max - x_min), y_max),
        (x_min + 0.14 * (x_max - x_min), y_max),
    ]
    org_rel = (
        p_node[0] - 0.5 * t_g * n_pl[0],
        p_node[1] - 0.5 * t_g * n_pl[1],
        p_node[2] - 0.5 * t_g * n_pl[2] - storey_z_mm,
    )
    mat_g = "GUSSET_ST52" if (rbr1.brace.material and rbr1.brace.material.fy_mpa >= 310.0) else "GUSSET_ST37"
    g_id = w.create_plate_polygon(
        name=f"ChevronGusset_{rbr1.brace.label}_{rbr2.brace.label}",
        tag=f"CHV_{rbr1.brace.label}_{rbr2.brace.label}",
        mat_key=mat_g,
        pts_2d=pts_ch,
        thickness_mm=t_g,
        origin_mm=org_rel,
        axis_z=n_pl,
        ref_x=u_h,
        pset_kv=(
            ("GussetKind", "CHEVRON_DOUBLE_BRACE"),
            ("Braces", f"{rbr1.brace.label} + {rbr2.brace.label}"),
            ("Thickness_mm", t_g),
            ("Width_mm", round(x_max - x_min, 1)),
            ("Height_mm", round(y_max - y0, 1)),
        ),
        pset_name="Pset_SteelConnPro_Gusset",
        rel_placement=storey_pl,
    )
    stats.gusset_plates += 1
    asm_id = w.create_assembly(
        name=f"ChevronGussetAsm_{rbr1.brace.label}_{rbr2.brace.label}",
        tag=f"CHVG_{rbr1.brace.label}",
        storey_pl=storey_pl,
        child_ids=[g_id],
        pset_kv=(("Kind", "CHEVRON_GUSSET"), ("Thickness_mm", t_g)),
    )
    stats.gusset_assemblies += 1
    return asm_id


def build_all_bracing_gussets(
    w: IFC4StepWriter,
    resolved_braces: Dict[str, ResolvedBrace3D],
    resolved_columns: Dict[str, ResolvedColumn3D],
    resolved_beams: Dict[str, ResolvedBeam3D],
    gusset_results: Optional[Sequence[Any]],
    storey_ids: Dict[str, int],
    storey_pls: Dict[str, int],
    storey_z: Dict[str, float],
    storey_elems: Dict[str, List[int]],
    stats: Optional[BracingFlyBraceStats] = None,
    bracing_summary: Optional[Any] = None,
) -> BracingFlyBraceStats:
    """تولید ورق‌های گاست چندضلعی واقعی (گوشه و شورون دومهاربنده) با ابعاد دقیق تیپ‌های لرزه‌ای برای کل مهاربندها."""
    st_out = stats if stats is not None else BracingFlyBraceStats()
    if not resolved_braces:
        return st_out

    gus_map = {getattr(g, "brace_name", ""): g for g in (gusset_results or ())}
    if bracing_summary is not None and getattr(bracing_summary, "types", None):
        for btg in bracing_summary.types:
            bdr = getattr(btg, "design_result", None)
            if bdr is None:
                continue
            for mr in (getattr(btg, "member_records", None) or []):
                bn = str(mr.get("brace_name", "") or "")
                if bn:
                    gus_map[bn] = bdr

    # دسته‌بندی انتهاهای مهاربندها بر اساس مختصات گره (برای تشخیص خودکار گره‌های شورون دومهاربنده!)
    node_buckets: Dict[Tuple[str, int, int, int], List[Tuple[ResolvedBrace3D, int]]] = {}
    for rbr in resolved_braces.values():
        if rbr.story not in storey_ids or rbr.is_inclined_column or rbr.is_dummy_rigid:
            continue
        for end_idx, pt in ((0, rbr.cl_p_i_mm), (1, rbr.cl_p_j_mm)):
            key = (rbr.story, int(round(pt[0] / 80.0)), int(round(pt[1] / 80.0)), int(round(pt[2] / 80.0)))
            node_buckets.setdefault(key, []).append((rbr, end_idx))

    handled_ends = set()

    # ۱) ابتدا گره‌های شورون دومهاربنده (۲ مهاربند روی وسط تیر بدون ستون)
    for (st_nm, _, _, _), items in node_buckets.items():
        if len(items) == 2:
            (r1, e1), (r2, e2) = items[0], items[1]
            p_nd = r1.cl_p_i_mm if e1 == 0 else r1.cl_p_j_mm
            u1 = r1.u_axis if e1 == 0 else v_scale(r1.u_axis, -1.0)
            u2 = r2.u_axis if e2 == 0 else v_scale(r2.u_axis, -1.0)
            # هم‌جهت عمودی (هر دو به سمت بالا یا هر دو به سمت پایین => شورون ۷ یا ۸!)
            if u1[2] * u2[2] > 0.0:
                h1 = max(1e-6, math.hypot(u1[0], u1[1]))
                has_col, _ = _find_col_half_width_mm(p_nd, (u1[0] / h1, u1[1] / h1), st_nm, resolved_columns)
                if not has_col:
                    asm = _build_chevron_double_gusset(
                        w, r1, e1, r2, e2, gus_map, storey_pls[st_nm], storey_z[st_nm], resolved_beams, st_out
                    )
                    if asm is not None:
                        storey_elems[st_nm].append(asm)
                        handled_ends.add((r1.brace.name, e1))
                        handled_ends.add((r2.brace.name, e2))

    # ۲) سایر انتهاهای مهاربند (گاست‌های گوشه ستون-تیر یا تک‌مهاربند به تیر)
    for rbr in resolved_braces.values():
        st_nm = rbr.story
        if st_nm not in storey_ids or rbr.is_inclined_column or rbr.is_dummy_rigid:
            continue
        gres = gus_map.get(rbr.brace.name)
        for end_idx in (0, 1):
            if (rbr.brace.name, end_idx) in handled_ends:
                continue
            asm = _build_corner_gusset_for_brace_end(
                w, rbr, end_idx, gres, storey_pls[st_nm], storey_z[st_nm],
                resolved_columns, resolved_beams, st_out,
            )
            if asm is not None:
                storey_elems[st_nm].append(asm)

    return st_out


# ==============================================================================
# ۲. سازنده سه‌بعدی مهار جانبی بال تیر (Fly-Brace)
# ==============================================================================
def build_all_beam_fly_braces(
    w: IFC4StepWriter,
    resolved_beams: Dict[str, ResolvedBeam3D],
    beam_bracing_results: Optional[Sequence[Any]],
    storey_ids: Dict[str, int],
    storey_pls: Dict[str, int],
    storey_z: Dict[str, float],
    storey_elems: Dict[str, List[int]],
    stats: Optional[BracingFlyBraceStats] = None,
) -> BracingFlyBraceStats:
    """
    ساخت کامل سه‌بعدی مهار جانبی بال تیرها (Fly-Brace) بر اساس خروجی منوی ۸ (design/beam_bracing.py):
      - سخت‌کننده عرضی جان تیر در محل مهار (stiffener_needed)
      - عضو مایل L-شکل واقعی از بال پایین تیر تا صفحه کاشت زیر دال سقف (یک‌طرفه یا جفتی دوطرفه)
      - ورق اتصال پایینی + صفحه کاشت فوقانی (Embed Plate) + گل‌میخ‌های برش‌گیر (Headed Studs)
    """
    st_out = stats if stats is not None else BracingFlyBraceStats()
    if not beam_bracing_results:
        return st_out

    for fb_res in beam_bracing_results:
        if not getattr(fb_res, "bracing_needed", False):
            continue
        positions_m = getattr(fb_res, "brace_positions_m", None) or []
        if not positions_m:
            continue
        bnm = getattr(fb_res, "beam_name", "")
        rb = resolved_beams.get(bnm)
        if rb is None or rb.story not in storey_ids:
            continue

        st_nm = rb.story
        spl = storey_pls[st_nm]
        z_st = storey_z[st_nm]
        u = rb.u_axis
        vx = rb.vx_width
        vy = rb.vy_up

        def _pt_rel(s_mm: float, x_w: float, y_up: float) -> Vec3:
            p = rb.point_from_end("I", s_mm, x_w, y_up)
            return (p[0], p[1], p[2] - z_st)

        leg_mm, t_leg = _parse_angle_profile(getattr(fb_res, "selected_profile", "L60x6"))
        paired = int(getattr(fb_res, "paired_sides", 1) or 1)
        sides = (("L", 1.0), ("R", -1.0)) if paired >= 2 else (("L", 1.0),)

        dx_mm = max(250.0, float(getattr(fb_res, "brace_dx_mm", 0.0) or 0.0))
        dy_mm = max(200.0, float(getattr(fb_res, "brace_dy_mm", 0.0) or 0.0))
        if dx_mm < 260.0 or dy_mm < 210.0:
            ang_rad = math.radians(max(25.0, min(65.0, float(getattr(fb_res, "brace_angle_deg", 45.0) or 45.0))))
            dy_mm = max(220.0, rb.d_mm - 2.0 * rb.tf_mm - 20.0)
            dx_mm = dy_mm / math.tan(ang_rad)

        stiff_need = bool(getattr(fb_res, "stiffener_needed", False))
        t_st = max(8.0, float(getattr(fb_res, "stiffener_thickness_mm", 10.0) or 10.0))
        b_st = max(35.0, min(0.5 * (rb.bf_mm - rb.tw_mm) - 4.0, float(getattr(fb_res, "stiffener_width_each_mm", 65.0) or 65.0)))
        h_st = max(60.0, rb.d_mm - 2.0 * rb.tf_mm - 4.0)

        emb_l = max(100.0, float(getattr(fb_res, "embed_plate_l_mm", 150.0) or 150.0))
        emb_w = max(100.0, float(getattr(fb_res, "embed_plate_w_mm", 150.0) or 150.0))
        emb_t = max(8.0, float(getattr(fb_res, "embed_plate_t_mm", 10.0) or 10.0))
        stud_n = min(4, max(2, int(getattr(fb_res, "stud_count", 4) or 4)))
        stud_d = max(12.0, float(getattr(fb_res, "stud_diam_mm", 16.0) or 16.0))
        stud_h = max(60.0, float(getattr(fb_res, "stud_hef_mm", 100.0) or 100.0))
        prof_name = str(getattr(fb_res, "selected_profile", f"L{int(leg_mm)}x{int(t_leg)}"))

        for idx_p, s_m in enumerate(positions_m):
            s_mm = float(s_m) * 1000.0
            if s_mm < rb.end_i.cutback_mm + 80.0 or s_mm > rb.length_cc_mm - rb.end_j.cutback_mm - 80.0:
                continue

            parts: List[int] = []

            # ۱) سخت‌کننده عرضی جان تیر در ایستگاه مهار جانبی (برای جلوگیری از اعوجاج جان β_sec)
            if stiff_need:
                for s_lbl, sx in (("L", 1.0), ("R", -1.0)):
                    parts.append(
                        w.create_plate_box(
                            name=f"FlyBrace_WebStiff_{rb.beam.label}_{idx_p+1}{s_lbl}",
                            tag=f"{rb.beam.label}_FB{idx_p+1}_WS{s_lbl}",
                            mat_key="WEB_STIFF",
                            origin_mm=_pt_rel(s_mm - 0.5 * t_st, sx * (0.5 * rb.tw_mm + 0.5 * b_st), 0.0),
                            axis_z=u,
                            ref_x=vx,
                            size_x_mm=b_st,
                            size_y_mm=h_st,
                            extrude_z_mm=t_st,
                            pset_kv=(("Beam", rb.beam.label), ("Part", "FlyBraceWebStiffener"), ("t_mm", t_st)),
                            rel_placement=spl,
                        )
                    )
                    st_out.flybrace_plates += 1

            # ۲) عضو(های) مایل Fly-Brace + صفحه کاشت زیر دال + گل‌میخ‌های برش‌گیر
            for s_lbl, sx in sides:
                # نقطه پایینی اتصال روی بال پایین / سخت‌کننده و نقطه بالایی زیر صفحه کاشت دال
                x_bot = sx * (0.5 * rb.tw_mm + 0.65 * b_st)
                y_bot = -0.5 * rb.d_mm + rb.tf_mm + 25.0
                x_top = sx * (0.5 * rb.bf_mm + dx_mm)
                y_top = 0.5 * rb.d_mm - emb_t

                p_bot = _pt_rel(s_mm, x_bot, y_bot)
                p_top = _pt_rel(s_mm, x_top, y_top)
                u_fb, vx_fb, _, L_fb = beam_local_basis(p_bot, p_top)
                if L_fb < 120.0:
                    continue

                # نبشی مایل واقعی L-شکل Fly-Brace
                parts.append(
                    w.create_angle_member(
                        name=f"FlyBrace_{prof_name}_{rb.beam.label}_{idx_p+1}{s_lbl}",
                        tag=f"{rb.beam.label}_FB{idx_p+1}{s_lbl}",
                        mat_key="FLY_BRACE",
                        leg_x_mm=leg_mm,
                        leg_y_mm=leg_mm,
                        t_mm=t_leg,
                        length_mm=L_fb,
                        origin_mm=p_bot,
                        axis_z=u_fb,
                        ref_x=u,
                        pset_kv=(
                            ("Beam", rb.beam.label),
                            ("Profile", prof_name),
                            ("Length_mm", round(L_fb, 1)),
                            ("Pu_kN", round(float(getattr(fb_res, "pu_axial_kN", 0.0) or 0.0), 2)),
                            ("Angle_deg", round(float(getattr(fb_res, "brace_angle_deg", 45.0) or 45.0), 1)),
                        ),
                        rel_placement=spl,
                    )
                )
                st_out.flybrace_members += 1

                # گوشواره کوچک اتصال پایینی روی بال پایین تیر
                parts.append(
                    w.create_plate_box(
                        name=f"FlyBrace_BotTab_{rb.beam.label}_{idx_p+1}{s_lbl}",
                        tag=f"{rb.beam.label}_FB{idx_p+1}_BT{s_lbl}",
                        mat_key="FLY_BRACE",
                        origin_mm=_pt_rel(s_mm - 5.0, sx * (0.5 * rb.tw_mm + 45.0), -0.5 * rb.d_mm + rb.tf_mm + 45.0),
                        axis_z=u,
                        ref_x=vx,
                        size_x_mm=90.0,
                        size_y_mm=90.0,
                        extrude_z_mm=10.0,
                        rel_placement=spl,
                    )
                )
                st_out.flybrace_plates += 1

                # صفحه کاشت فوقانی (Embed Plate) در تراز زیر دال (روی بال بالای تیر)
                parts.append(
                    w.create_plate_box(
                        name=f"FlyBrace_EmbedPL_{rb.beam.label}_{idx_p+1}{s_lbl}",
                        tag=f"{rb.beam.label}_FB{idx_p+1}_EMB{s_lbl}",
                        mat_key="FLY_BRACE",
                        origin_mm=_pt_rel(s_mm, x_top, 0.5 * rb.d_mm - emb_t),
                        axis_z=vy,
                        ref_x=u,
                        size_x_mm=emb_l,
                        size_y_mm=emb_w,
                        extrude_z_mm=emb_t,
                        pset_kv=(
                            ("Part", "SlabEmbedPlate"),
                            ("L_mm", emb_l), ("W_mm", emb_w), ("t_mm", emb_t),
                            ("Studs", f"{stud_n}xD{int(stud_d)} L={int(stud_h)}"),
                        ),
                        rel_placement=spl,
                    )
                )
                st_out.flybrace_plates += 1

                # گل‌میخ‌های برش‌گیر (Headed Studs) روی صفحه کاشت به سمت داخل دال بتنی (+vy)
                stud_offs = [(-0.28 * emb_l, -0.28 * emb_w), (0.28 * emb_l, -0.28 * emb_w), (-0.28 * emb_l, 0.28 * emb_w), (0.28 * emb_l, 0.28 * emb_w)]
                for i_st, (ds_u, ds_x) in enumerate(stud_offs[:stud_n]):
                    p_st = _pt_rel(s_mm + ds_u, x_top + ds_x, 0.5 * rb.d_mm)
                    # ساق استوانه‌ای گل‌میخ به ارتفاع stud_h به سمت بالا (+vy)
                    prof_st = w.profile_circle(f"STUD_D{int(stud_d)}", 0.5 * stud_d)
                    shp_st = w.make_extruded_shape(prof_st, stud_h, w.style_id("BOLT_88"))
                    pl_st = w.local_placement(p_st, vy, u, rel_to=spl)
                    from bim.step_writer import new_guid, step_esc, step_f
                    sid_e = w.add(
                        f"IFCMECHANICALFASTENER({step_esc(new_guid())},#{w.owner_hist},{step_esc(f'ShearStud_D{int(stud_d)}')},$,'HeadedStud',"
                        f"#{pl_st},#{shp_st},{step_esc(f'ST_{idx_p+1}_{i_st+1}')},{step_f(stud_d)},{step_f(stud_h)},.SHEARCONNECTOR.)"
                    )
                    w.bind_material("BOLT_88", sid_e)
                    parts.append(sid_e)
                    st_out.flybrace_studs += 1

            if parts:
                asm_id = w.create_assembly(
                    name=f"FlyBraceAsm_{rb.beam.label}_{idx_p+1}",
                    tag=f"FB_{rb.beam.label}_{idx_p+1}",
                    storey_pl=spl,
                    child_ids=parts,
                    pset_kv=(
                        ("Beam", f"{rb.beam.label} ({rb.beam.section_name})"),
                        ("Station_m", round(float(s_m), 2)),
                        ("Profile", prof_name),
                        ("PairedSides", paired),
                        ("StiffenerIncluded", stiff_need),
                        ("MaxDCR", round(float(getattr(fb_res, "max_dcr", 0.0) or 0.0), 3)),
                    ),
                )
                storey_elems[st_nm].append(asm_id)
                st_out.flybrace_assemblies += 1

    return st_out
