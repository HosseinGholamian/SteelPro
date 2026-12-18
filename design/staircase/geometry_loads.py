# -*- coding: utf-8 -*-
"""
design/staircase/geometry_loads.py
موتور یکپارچه:
  ۱. استخراج هوشمند باکس راهپله از پلان واقعی ETABS (کسر عرض تیرها، خواندن ارتفاع طبقات، تشخیص نوع تکیه‌گاه)
  ۲. طراحی و کنترل معماری راهپله مطابق مباحث ۳ و ۴ (با قابلیت ویرایش دستی ابعاد در مرحله تأیید)
  ۳. کتابخانه ۴ تیپ دیتیل لایه‌ای قابل‌ویرایش (عرشه فولادی، کامپوزیت، طاق ضربی، فلزی سبک)
  ۴. محاسبه دقیق بار مرده رمپ و پاگرد (با 1/cosθ و وزن شمشیری)، بار زنده مبحث ۶ و توزیع بار ETABS
"""

from __future__ import annotations

import math
from typing import Dict, List, Optional

from core.models import BeamData, ColumnData, StructuralModelSnapshot
from design.base import CheckItem
from design.staircase.models import (
    LayerLoadBreakdown,
    STAIR_PROFILE_CATALOG,
    StairArchitectureResult,
    StairBoxExtraction,
    StairConfigInput,
    StairLoadingResult,
    StairMaterialLayer,
    StairStoryLevel,
    SupportReactionItem,
)

G_ACC = 9.80665


# ==============================================================================
# ۱. استخراج خودکار باکس راهپله از روی پلان مدل ETABS
# ==============================================================================
def extract_stair_box_from_plan(
    snap: StructuralModelSnapshot,
    x_min_m: float,
    x_max_m: float,
    y_min_m: float,
    y_max_m: float,
    story_ref: Optional[str] = None,
    ramp_along_axis: str = "AUTO",
) -> StairBoxExtraction:
    """استخراج دقیق مشخصات باکس راهپله از مستطیل انتخابی کاربر روی پلان مدل ETABS."""
    x0, x1 = min(x_min_m, x_max_m), max(x_min_m, x_max_m)
    y0, y1 = min(y_min_m, y_max_m), max(y_min_m, y_max_m)
    span_x = max(1.0, x1 - x0)
    span_y = max(1.0, y1 - y0)

    along_x = (ramp_along_axis.upper() == "X") or (ramp_along_axis.upper() == "AUTO" and span_x >= span_y)
    box_len_cc = span_x if along_x else span_y
    box_wid_cc = span_y if along_x else span_x

    z_by_story: Dict[str, List[float]] = {}
    for bm in snap.beams.values():
        z_by_story.setdefault(bm.story, []).append(0.5 * (bm.coord_i[2] + bm.coord_j[2]))
    if not z_by_story:
        for col in snap.columns.values():
            z_by_story.setdefault(col.story, []).append(max(col.coord_i[2], col.coord_j[2]))

    ordered_stories = sorted(
        ((st, sum(zs) / len(zs)) for st, zs in z_by_story.items() if zs),
        key=lambda kv: kv[1],
    )

    ref_st = story_ref if (story_ref and story_ref in z_by_story) else (ordered_stories[0][0] if ordered_stories else "")
    tol = 0.45

    perim_beams: List[BeamData] = []
    bf_along: List[float] = []
    bf_across: List[float] = []
    depths: List[float] = []

    for bm in snap.beams.values():
        if ref_st and bm.story != ref_st:
            continue
        mx = 0.5 * (bm.coord_i[0] + bm.coord_j[0])
        my = 0.5 * (bm.coord_i[1] + bm.coord_j[1])
        on_x_edge = (abs(my - y0) <= tol or abs(my - y1) <= tol) and (x0 - tol <= mx <= x1 + tol)
        on_y_edge = (abs(mx - x0) <= tol or abs(mx - x1) <= tol) and (y0 - tol <= my <= y1 + tol)
        if on_x_edge or on_y_edge:
            perim_beams.append(bm)
            if bm.section and bm.section.is_valid_geometry:
                depths.append(bm.section.d)
                is_edge_parallel_to_ramp = (on_x_edge and along_x) or (on_y_edge and not along_x)
                if is_edge_parallel_to_ramp:
                    bf_across.append(bm.section.bf)
                else:
                    bf_along.append(bm.section.bf)

    corner_cols: List[ColumnData] = []
    for col in snap.columns.values():
        if ref_st and col.story != ref_st:
            continue
        cx, cy = col.coord_i[0], col.coord_i[1]
        if (abs(cx - x0) <= tol or abs(cx - x1) <= tol) and (abs(cy - y0) <= tol or abs(cy - y1) <= tol):
            corner_cols.append(col)

    deduct_len = round(sum(bf_along[:2]) / 2.0, 3) if len(bf_along) >= 2 else (round(bf_along[0], 3) if bf_along else 0.20)
    deduct_wid = round(sum(bf_across[:2]) / 2.0, 3) if len(bf_across) >= 2 else (round(bf_across[0], 3) if bf_across else 0.20)
    top_bm_d = round(max(depths), 3) if depths else 0.40

    stories_out: List[StairStoryLevel] = []
    z_base = 0.0
    if snap.columns:
        z_mins = [min(c.coord_i[2], c.coord_j[2]) for c in snap.columns.values()]
        if z_mins:
            z_base = min(z_mins)

    prev_z = z_base
    for st_name, z_top in ordered_stories:
        h_st = round(max(2.0, z_top - prev_z), 3)
        stories_out.append(
            StairStoryLevel(
                story_name=st_name,
                z_bottom_m=round(prev_z, 3),
                z_top_m=round(z_top, 3),
                height_m=h_st,
                z_mid_landing_m=round(prev_z + 0.5 * h_st, 3),
            )
        )
        prev_z = z_top

    notes: List[str] = [
        f"باکس انتخابی در طبقه '{ref_st}': مرکزبه‌مرکز {box_len_cc:.2f}×{box_wid_cc:.2f} m (راستای رمپ: محور {'X' if along_x else 'Y'}).",
        f"کسر عرض تیرهای پیرامونی: طول {deduct_len*100:.0f}cm و عرض {deduct_wid*100:.0f}cm | عمق تیر بالا برای سرگیری: {top_bm_d*100:.0f}cm.",
    ]
    if len(corner_cols) < 4:
        notes.append(f"توجه: در گوشه‌های باکس {len(corner_cols)} ستون شناسایی شد؛ برای پاگرد بدون ستون، ضوابط طره (<=1.5m) یا ستونک پیوست ۶ بررسی شود.")

    return StairBoxExtraction(
        source="ETABS_PLAN",
        story_ref=ref_st,
        x_min_m=round(x0, 3), x_max_m=round(x1, 3),
        y_min_m=round(y0, 3), y_max_m=round(y1, 3),
        box_length_cc_m=round(box_len_cc, 3),
        box_width_cc_m=round(box_wid_cc, 3),
        deduct_length_m=deduct_len,
        deduct_width_m=deduct_wid,
        box_length_clear_m=round(max(1.2, box_len_cc - deduct_len), 3),
        box_width_clear_m=round(max(1.0, box_wid_cc - deduct_wid), 3),
        perimeter_beam_depth_m=top_bm_d,
        perimeter_beam_names=[b.label for b in perim_beams[:8]],
        corner_column_names=[c.label for c in corner_cols[:6]],
        stories=stories_out,
        notes=notes,
    )


# ==============================================================================
# ۲. کتابخانه پیش‌فرض لایه‌های دیتیل مصالح (قابل ویرایش کامل توسط کاربر در UI)
# ==============================================================================
def get_default_material_layers(deck_system: str = "METAL_DECK") -> List[StairMaterialLayer]:
    """برگشت لیست پیش‌فرض لایه‌های قابل‌ویرایش دیتیل برای ۴ سیستم اجرایی رایج ایران."""
    sys_key = deck_system.upper()

    if sys_key == "METAL_DECK":
        return [
            StairMaterialLayer("tread_stone", "سنگ گرانیت کف پله", "TREAD_STONE", thickness_cm=3.0, density_kg_m3=2800, nosing_cm=3.0, apply_on_ramp=True, apply_on_landing=True),
            StairMaterialLayer("riser_stone", "سنگ گرانیت پیشانی پله", "RISER_STONE", thickness_cm=1.5, density_kg_m3=2800, apply_on_ramp=True, apply_on_landing=False),
            StairMaterialLayer("step_infill", "آجرکاری با آجر فشاری و ملات ماسه سیمان (پله)", "STEP_INFILL", thickness_cm=0.0, density_kg_m3=1850, apply_on_ramp=True, apply_on_landing=False),
            StairMaterialLayer("slab_conc", "بتن دال روی عرشه فولادی", "SLOPED_LAYER", thickness_cm=10.0, density_kg_m3=2500, apply_on_ramp=True, apply_on_landing=True),
            StairMaterialLayer("deck_rib", "چاله بتنی ورق عرشه فولادی (ارتفاع موج 7.5cm)", "DECK_RIB", thickness_cm=7.5, density_kg_m3=2500, apply_on_ramp=True, apply_on_landing=True),
            StairMaterialLayer("galv_sheet", "ورق گالوانیزه عرشه فولادی (t=1mm)", "FLAT_AREA", area_load_kg_m2=11.0, apply_on_ramp=True, apply_on_landing=True),
            StairMaterialLayer("false_ceil", "سقف کاذب زیر پله با اندود گچی", "FLAT_AREA", area_load_kg_m2=50.0, apply_on_ramp=True, apply_on_landing=True),
        ]

    if sys_key == "COMPOSITE":
        return [
            StairMaterialLayer("tread_stone", "سنگ گرانیت کف پله", "TREAD_STONE", thickness_cm=3.0, density_kg_m3=2800, nosing_cm=3.0, apply_on_ramp=True, apply_on_landing=True),
            StairMaterialLayer("riser_stone", "سنگ گرانیت پیشانی پله", "RISER_STONE", thickness_cm=1.5, density_kg_m3=2800, apply_on_ramp=True, apply_on_landing=False),
            StairMaterialLayer("step_infill", "بتن با خرده‌آجر (بدنه مثلثی پله)", "STEP_INFILL", thickness_cm=0.0, density_kg_m3=1700, apply_on_ramp=True, apply_on_landing=False),
            StairMaterialLayer("slab_conc", "دال بتن آرمه کامپوزیت", "SLOPED_LAYER", thickness_cm=10.0, density_kg_m3=2500, apply_on_ramp=True, apply_on_landing=True),
            StairMaterialLayer("false_ceil", "سقف کاذب با اندود گچی", "FLAT_AREA", area_load_kg_m2=50.0, apply_on_ramp=True, apply_on_landing=True),
        ]

    if sys_key == "JACK_ARCH":
        return [
            StairMaterialLayer("tread_stone", "سنگ تراورتن کف پله", "TREAD_STONE", thickness_cm=2.0, density_kg_m3=2500, nosing_cm=3.0, apply_on_ramp=True, apply_on_landing=True),
            StairMaterialLayer("riser_stone", "سنگ تراورتن پیشانی پله", "RISER_STONE", thickness_cm=1.0, density_kg_m3=2500, apply_on_ramp=True, apply_on_landing=False),
            StairMaterialLayer("step_infill", "بتن با خرده‌آجر (پله)", "STEP_INFILL", thickness_cm=0.0, density_kg_m3=1700, apply_on_ramp=True, apply_on_landing=False),
            StairMaterialLayer("bed_mortar", "ملات رگلاژ ماسه سیمان", "SLOPED_LAYER", thickness_cm=3.0, density_kg_m3=2100, apply_on_ramp=True, apply_on_landing=True),
            StairMaterialLayer("brick_arch", "آجرکاری طاق ضربی با ملات گچ و خاک", "SLOPED_LAYER", thickness_cm=10.0, density_kg_m3=1750, apply_on_ramp=True, apply_on_landing=True),
            StairMaterialLayer("gach_khak", "اندود گچ و خاک زیر پله", "SLOPED_LAYER", thickness_cm=2.0, density_kg_m3=1600, apply_on_ramp=True, apply_on_landing=True),
            StairMaterialLayer("gach", "سفیدکاری گچ زیر پله", "SLOPED_LAYER", thickness_cm=1.0, density_kg_m3=1300, apply_on_ramp=True, apply_on_landing=True),
        ]

    return [
        StairMaterialLayer("steel_tread", "ورق آجدار فولادی کف و پیشانی پله (t=6mm)", "SLOPED_LAYER", thickness_cm=0.8, density_kg_m3=7850, apply_on_ramp=True, apply_on_landing=True),
        StairMaterialLayer("railing_misc", "نرده، پاشنه و متعلقات فلزی معادل", "FLAT_AREA", area_load_kg_m2=25.0, apply_on_ramp=True, apply_on_landing=True),
    ]


# ==============================================================================
# ۳. موتور خودکار معماری و کنترل ضوابط مباحث ۳ و ۴ (با پشتیبانی از ویرایش کاربر)
# ==============================================================================
def compute_stair_architecture(
    cfg: StairConfigInput,
    extracted_stories: Optional[List[StairStoryLevel]] = None,
) -> StairArchitectureResult:
    """
    الگوریتم هوشمند طراحی و کنترل معماری راهپله (یک‌رمپه، دورمپه و سه‌رمپه U-شکل):
      - دو حالت جانمایی: OPTIMAL (بهینه استاندارد داخل باکس) و FILL_BOX (استفاده کامل از کل فضا)
      - جستجوی سراسری روی تمام ترکیب‌های (تعداد پله، تقسیم بازوها، کف پله) برای تضمین قبولی مبحث ۴
    """
    layout = cfg.stair_layout.upper()
    fit_mode = str(getattr(cfg, "fit_mode", "OPTIMAL") or "OPTIMAL").upper()
    nf_cnt = 1 if layout == "ONE_FLIGHT" else (3 if layout == "THREE_FLIGHT" else 2)

    L_box = max(1.2, cfg.box_length_clear_m)
    W_box = max(0.9, cfg.box_width_clear_m)
    H_st = max(2.2, cfg.story_height_m)
    min_fw = 1.20 if cfg.occupancy.upper() in ("HOSPITAL", "EDUCATIONAL") else 1.10

    if nf_cnt == 1:
        if cfg.flight_width_override_m > 0:
            flight_w = cfg.flight_width_override_m
        elif fit_mode == "OPTIMAL":
            flight_w = round(min(W_box, max(min_fw, 1.25)), 2)
        else:
            flight_w = round(min(W_box, 2.00), 2)
        eye_max = 0.0
    elif nf_cnt == 2:
        if cfg.flight_width_override_m > 0:
            flight_w = cfg.flight_width_override_m
        elif fit_mode == "OPTIMAL":
            flight_w = round(min(1.25, max(0.85, (W_box - 0.15) / 2.0)), 2)
            if W_box >= 2.0 * min_fw + 0.15:
                flight_w = max(min_fw, flight_w)
        else:
            flight_w = round(min(1.65, max(0.85, (W_box - 0.15) / 2.0)), 2)
        eye_max = max(0.05, W_box - 2.0 * flight_w)
    else:
        if cfg.flight_width_override_m > 0:
            flight_w = cfg.flight_width_override_m
        elif fit_mode == "OPTIMAL":
            flight_w = round(min(1.20, max(0.85, W_box * 0.30)), 2)
            if W_box >= 2.0 * min_fw + 0.90:
                flight_w = max(min_fw, flight_w)
        else:
            flight_w = round(min(1.50, max(0.85, W_box * 0.28)), 2)
        eye_max = max(0.20, W_box - 2.0 * flight_w)

    min_land_req = 0.0 if nf_cnt == 1 else max(flight_w, min_fw)
    lf_ov = float(cfg.landing_floor_len_override_m or 0.0)
    lm_ov = float(cfg.landing_mid_len_override_m or 0.0)
    ramp_ov = float(getattr(cfg, "ramp_horiz_override_m", 0.0) or 0.0)

    floor_outside = bool(cfg.floor_landing_built_with_slab)
    n_landings_in_box = 0 if nf_cnt == 1 else (1 if floor_outside else 2)
    if floor_outside:
        lf_ov = 0.0
    if lf_ov > 0 and lm_ov > 0:
        avail_L_ramp = max(0.5, L_box - lf_ov - lm_ov)
    elif lf_ov > 0:
        avail_L_ramp = max(0.5, L_box - lf_ov - min_land_req)
    elif lm_ov > 0:
        avail_L_ramp = max(0.5, L_box - lm_ov - (0.0 if floor_outside else min_land_req))
    else:
        avail_L_ramp = max(0.5, L_box - n_landings_in_box * min_land_req)

    if cfg.n_risers_override > 0:
        n_candidates = [max(nf_cnt * 2, int(cfg.n_risers_override))]
    elif cfg.riser_h_override_cm > 0:
        n_candidates = [max(nf_cnt * 2, int(round((H_st * 100.0) / cfg.riser_h_override_cm)))]
    else:
        n_min = max(nf_cnt * 2, int(math.floor((H_st * 100.0) / 19.5)))
        n_max = max(n_min + 2, int(math.ceil((H_st * 100.0) / 14.5)))
        n_candidates = list(range(n_min, n_max + 1))

    best_sol = None
    best_score = 1e12

    for n_tot in n_candidates:
        h_cm = cfg.riser_h_override_cm if cfg.riser_h_override_cm > 0 else (H_st * 100.0) / float(n_tot)
        splits = []
        if nf_cnt == 1:
            splits.append((n_tot, 0, 0))
        elif nf_cnt == 2:
            f1 = n_tot // 2
            f2 = n_tot - f1
            splits.append((f1, f2, 0))
            if f2 != f1:
                splits.append((f2, f1, 0))
        else:
            for f2 in range(2, min(12, n_tot - 3) + 1):
                rem = n_tot - f2
                f1 = rem // 2
                f3 = rem - f1
                if f1 >= 2 and f3 >= 2:
                    splits.append((f1, f2, f3))

        for (f1, f2, f3) in splits:
            nt1 = max(1, max(f1, f3) - 1) if nf_cnt == 3 else (max(1, max(f1, f2) - 1) if nf_cnt == 2 else max(1, f1 - 1))
            nt2 = max(1, f2 - 1) if nf_cnt == 3 else 0
            max_arm = max(f1, f2, f3)

            if ramp_ov > 0.30:
                b_cands = [round((ramp_ov * 100.0) / float(nt1), 1)]
            elif cfg.tread_b_override_cm > 0:
                b_cands = [float(cfg.tread_b_override_cm)]
            else:
                b_bl = round(63.5 - 2.0 * h_cm, 1)
                b_fit = math.floor(((avail_L_ramp * 100.0) / float(nt1)) * 2.0) / 2.0
                b_set = {28.0, 28.5, 29.0, 29.5, 30.0, 30.5, 31.0, 32.0}
                if 28.0 <= b_bl <= 33.0:
                    b_set.add(b_bl)
                if 28.0 <= b_fit <= 33.0:
                    b_set.add(b_fit)
                b_cands = sorted(b_set)

            for b_cm in b_cands:
                ramp_h = round(ramp_ov, 3) if ramp_ov > 0.30 else round((nt1 * b_cm) / 100.0, 3)
                ramp_mid = round((nt2 * b_cm) / 100.0, 3) if nf_cnt == 3 else 0.0
                bl = 2.0 * h_cm + b_cm

                pen = 0.0
                if b_cm < 28.0:
                    pen += 1000.0 + (28.0 - b_cm) * 100.0
                if max_arm > 12:
                    pen += 800.0 + (max_arm - 12) * 200.0
                if h_cm > 19.5:
                    pen += 500.0 + (h_cm - 19.5) * 100.0
                if h_cm < 14.5:
                    pen += 400.0 + (14.5 - h_cm) * 80.0
                if not (61.5 <= bl <= 65.5):
                    pen += 600.0 + abs(bl - 63.5) * 40.0
                elif not (63.0 <= bl <= 64.0):
                    pen += 15.0 + abs(bl - 63.5) * 10.0
                if ramp_h > avail_L_ramp + 1e-3:
                    pen += 900.0 + (ramp_h - avail_L_ramp) * 400.0
                if nf_cnt == 3 and ramp_mid > eye_max + 1e-3:
                    pen += 900.0 + (ramp_mid - eye_max) * 400.0

                pen += abs(bl - 63.5) * 4.0 + abs(h_cm - 17.5) * 2.0
                if nf_cnt == 2 and f1 != f2:
                    pen += 8.0
                if nf_cnt == 3:
                    pen += abs(f1 - f2) * 1.5 + abs(f1 - f3) * 3.0
                    if fit_mode == "FILL_BOX":
                        pen += abs(eye_max - ramp_mid) * 5.0

                if pen < best_score:
                    best_score = pen
                    best_sol = (n_tot, f1, f2, f3, round(h_cm, 2), round(b_cm, 1), ramp_h, ramp_mid, nt1)

    n_risers_tot, nf1, nf2, nf3, riser_h_cm, tread_b_cm, ramp_horiz_m, ramp_mid_horiz_m, n_treads_fl = best_sol
    n_risers_fl = max(nf1, nf2, nf3)

    rem_L = max(0.0, L_box - ramp_horiz_m)
    if nf_cnt == 1:
        if fit_mode == "OPTIMAL":
            l_floor = round(lf_ov, 3) if lf_ov > 0 else round(min(1.20, rem_L * 0.5), 3)
            l_mid = round(lm_ov, 3) if lm_ov > 0 else round(min(1.20, max(0.0, rem_L - l_floor)), 3)
        else:
            l_floor = round(lf_ov, 3) if lf_ov > 0 else round(rem_L * 0.5, 3)
            l_mid = round(lm_ov, 3) if lm_ov > 0 else round(max(0.0, rem_L - l_floor), 3)
        eye_gap = 0.0
        used_W = round(flight_w, 3)
    elif nf_cnt == 2:
        if floor_outside:
            l_floor = 0.0
            if lm_ov > 0:
                l_mid = round(lm_ov, 3)
            elif fit_mode == "OPTIMAL":
                t_land = round(max(flight_w, 1.25), 2)
                l_mid = t_land if rem_L >= t_land else round(rem_L, 3)
            else:
                l_mid = round(rem_L, 3)
        elif lf_ov > 0 and lm_ov > 0:
            l_floor, l_mid = round(lf_ov, 3), round(lm_ov, 3)
        elif lf_ov > 0:
            l_floor = round(lf_ov, 3)
            l_mid = round(min(max(flight_w, 1.20), max(0.0, rem_L - l_floor)) if fit_mode == "OPTIMAL" else max(0.0, rem_L - l_floor), 3)
        elif lm_ov > 0:
            l_mid = round(lm_ov, 3)
            l_floor = round(min(max(flight_w, 1.20), max(0.0, rem_L - l_mid)) if fit_mode == "OPTIMAL" else max(0.0, rem_L - l_mid), 3)
        elif fit_mode == "OPTIMAL":
            t_land = round(max(flight_w, 1.20), 2)
            if rem_L >= 2.0 * t_land:
                l_floor = l_mid = t_land
            else:
                l_floor = round(rem_L * 0.5, 3)
                l_mid = round(max(0.0, rem_L - l_floor), 3)
        else:
            l_floor = round(rem_L * 0.5, 3)
            l_mid = round(max(0.0, rem_L - l_floor), 3)

        if cfg.eye_gap_override_m > 0:
            eye_gap = round(cfg.eye_gap_override_m, 3)
            used_W = round(2.0 * flight_w + eye_gap, 3)
        elif fit_mode == "OPTIMAL":
            eye_gap = round(min(eye_max, 0.20) if eye_max >= 0.20 else eye_max, 2)
            used_W = round(2.0 * flight_w + eye_gap, 3)
        else:
            eye_gap = round(eye_max, 3)
            used_W = round(W_box, 3)
    else:
        if lf_ov > 0 and lm_ov > 0:
            l_floor, l_mid = round(lf_ov, 3), round(lm_ov, 3)
        elif lf_ov > 0:
            l_floor = round(lf_ov, 3)
            l_mid = round(min(max(flight_w, 1.20), max(0.0, rem_L - l_floor)) if fit_mode == "OPTIMAL" else max(0.0, rem_L - l_floor), 3)
        elif lm_ov > 0:
            l_mid = round(lm_ov, 3)
            l_floor = round(min(max(flight_w, 1.20), max(0.0, rem_L - l_mid)) if fit_mode == "OPTIMAL" else max(0.0, rem_L - l_mid), 3)
        elif fit_mode == "OPTIMAL":
            t_land = round(max(flight_w, 1.20), 2)
            if rem_L >= 2.0 * t_land:
                l_floor = l_mid = t_land
            else:
                l_floor = round(rem_L * 0.5, 3)
                l_mid = round(max(0.0, rem_L - l_floor), 3)
        else:
            l_mid = round(min(max(flight_w, 1.25), rem_L * 0.5), 3)
            l_floor = round(max(0.0, rem_L - l_mid), 3)

        if cfg.eye_gap_override_m > 0:
            eye_gap = round(cfg.eye_gap_override_m, 3)
            used_W = round(2.0 * flight_w + eye_gap, 3)
        elif fit_mode == "OPTIMAL":
            eye_gap = round(min(eye_max, max(0.20, ramp_mid_horiz_m)), 3)
            used_W = round(2.0 * flight_w + eye_gap, 3)
        else:
            eye_gap = round(eye_max, 3)
            used_W = round(W_box, 3)

    used_L = round(l_floor + ramp_horiz_m + l_mid, 3)
    unused_L = round(max(0.0, L_box - used_L), 3)
    unused_W = round(max(0.0, W_box - used_W), 3)

    flight_rise_m = (nf1 * riser_h_cm) / 100.0
    ramp_slope_m = round(math.hypot(ramp_horiz_m, flight_rise_m), 3)
    slope_rad = math.atan2(flight_rise_m, max(0.1, ramp_horiz_m))
    slope_deg = round(math.degrees(slope_rad), 2)
    cos_th = max(0.5, math.cos(slope_rad))
    inv_cos = round(1.0 / cos_th, 3)
    blondel = round(2.0 * riser_h_cm + tread_b_cm, 2)

    slab_and_beam_drop_cm = (cfg.top_beam_depth_m + cfg.finish_thick_m) * 100.0
    if nf_cnt >= 2:
        drop_steps = max(0, int(math.floor((l_floor * 100.0) / max(1.0, tread_b_cm))))
        headroom_cm = round(H_st * 100.0 - slab_and_beam_drop_cm - riser_h_cm, 1)
        if l_floor < 1.0:
            headroom_cm = round(H_st * 100.0 - slab_and_beam_drop_cm - (drop_steps + 2) * riser_h_cm, 1)
    else:
        headroom_cm = round(H_st * 100.0 - slab_and_beam_drop_cm - 2.0 * riser_h_cm, 1)

    seismic_gap_mm = round(max(30.0, 0.01 * H_st * 1000.0), 1)

    levels_out: List[StairStoryLevel] = []
    if extracted_stories:
        for st in extracted_stories:
            nr_tot = max(nf_cnt * 2, int(round((st.height_m * 100.0) / max(14.0, riser_h_cm))))
            nr_1 = nr_tot // nf_cnt
            nr_2 = nr_tot - nr_1 if nf_cnt == 2 else nr_1
            levels_out.append(
                StairStoryLevel(
                    story_name=st.story_name, z_bottom_m=st.z_bottom_m, z_top_m=st.z_top_m,
                    height_m=st.height_m, z_mid_landing_m=round(st.z_bottom_m + (nr_1 * (st.height_m / nr_tot)), 3),
                    finish_thick_m=cfg.finish_thick_m, risers_total=nr_tot, risers_flight1=nr_1, risers_flight2=nr_2,
                    riser_h_cm=round((st.height_m * 100.0) / nr_tot, 2), tread_b_cm=tread_b_cm,
                )
            )
    else:
        levels_out.append(
            StairStoryLevel(
                story_name="Typical Story", z_bottom_m=0.0, z_top_m=H_st, height_m=H_st,
                z_mid_landing_m=round(flight_rise_m, 3), finish_thick_m=cfg.finish_thick_m,
                risers_total=n_risers_tot, risers_flight1=nf1, risers_flight2=nf2,
                riser_h_cm=riser_h_cm, tread_b_cm=tread_b_cm,
            )
        )

    min_box_w = 2.40 if nf_cnt >= 2 else min_fw
    blondel_ok = (61.5 <= blondel <= 65.5)

    checks: List[CheckItem] = [
        CheckItem("حداقل عمق کف پله (b ≥ 28cm)", "4-5-1-7-1", 28.0, tread_b_cm, "cm", f"b = {tread_b_cm:.1f} cm ≥ 28 cm", passed=(tread_b_cm >= 28.0 - 1e-3)),
        CheckItem("ضابطه راحتی پله (63 ≤ 2h+b ≤ 64cm)", "4-5-1-7-1", blondel, 64.0, "cm", f"2×{riser_h_cm:.2f} + {tread_b_cm:.1f} = {blondel:.2f} cm", passed=blondel_ok),
        CheckItem(f"حداقل عرض مفید رمپ (≥ {min_fw*100:.0f}cm)", "4-5-1-7-3", round(min_fw * 100, 1), round(flight_w * 100, 1), "cm", f"W_flight = {flight_w*100:.1f} cm", passed=(flight_w >= min_fw - 1e-3)),
        CheckItem("حداقل عرض پاگرد (≥ عرض رمپ)", "4-5-1-7-4", round(flight_w * 100, 1), round((l_mid if floor_outside else min(l_floor, l_mid)) * 100, 1) if nf_cnt >= 2 else round(flight_w * 100, 1), "cm", f"پاگرد طبقه روی دال سقف | L_mid={l_mid*100:.0f} cm" if floor_outside else f"L_floor={l_floor*100:.0f}, L_mid={l_mid*100:.0f} cm", passed=(nf_cnt == 1 or (l_mid if floor_outside else min(l_floor, l_mid)) >= flight_w - 0.05)),
        CheckItem("حداکثر تعداد پله بین دو پاگرد (≤ 12)", "4-5-1-7-5", float(n_risers_fl), 12.0, "پله", f"max_flight = {n_risers_fl} ≤ 12"),
        CheckItem("جای‌گیری طولی پله درون باکس", "هندسه پلان", used_L, round(L_box, 3), "m", f"Used={used_L:.2f}m ≤ Box={L_box:.2f}m (آزاد: {unused_L:.2f}m)"),
        CheckItem("جای‌گیری عرضی پله درون باکس", "هندسه پلان", used_W, round(W_box, 3), "m", f"Used={used_W:.2f}m ≤ Box={W_box:.2f}m (آزاد: {unused_W:.2f}m)"),
        CheckItem("ارتفاع مفید سرگیری زیر تیر طبقه (≥ 205cm)", "مبحث ۴", 205.0, headroom_cm, "cm", f"H_clear = {headroom_cm:.1f} cm ≥ 205 cm", passed=(headroom_cm >= 205.0 - 1e-3)),
    ]
    if nf_cnt >= 2:
        checks.append(CheckItem("حداقل عرض قفسه پله دارای پاگرد (≥ 240cm)", "4-5-1-7-3", round(min_box_w * 100, 1), round(used_W * 100, 1), "cm", f"W_used = {used_W*100:.1f} cm", passed=(used_W >= min_box_w - 1e-3)))
    if nf_cnt == 3:
        checks.append(CheckItem("تطابق بازوی میانی سه‌رمپه با عرض چشم پله", "هندسه سه‌رمپه", round(ramp_mid_horiz_m, 2), round(eye_gap, 2), "m", f"MidRamp={ramp_mid_horiz_m:.2f}m ≤ Eye={eye_gap:.2f}m"))

    warnings: List[str] = []
    if fit_mode == "OPTIMAL" and (unused_L > 0.30 or unused_W > 0.30):
        warnings.append(f"چیدمان بهینه: پله فضای {used_L:.2f}×{used_W:.2f}m را اشغال کرد و باقیمانده دهانه ({unused_L:.2f}m طول / {unused_W:.2f}m عرض) برای دال/لابی یا آسانسور آزاد ماند.")
    if nf_cnt == 1 and n_risers_fl > 12:
        warnings.append("پله یک‌رمپه برای این ارتفاع بیش از ۱۲ پله دارد؛ چیدمان را به دورمپه یا سه‌رمپه تغییر دهید.")
    land_ok_flag = True if nf_cnt == 1 else ((l_mid if floor_outside else min(l_floor, l_mid)) >= flight_w - 0.05)
    if used_L > L_box + 0.02 or not land_ok_flag:
        min_need_L = round(ramp_horiz_m + n_landings_in_box * max(flight_w, min_fw), 2)
        hint = "اگر پاگرد تراز طبقه بیرون از بازشو (روی دال راهرو) است، تیک «پاگرد طبقه خارج از بازشو» را بزنید تا کل فضا به پاگرد میانی برسد." if not floor_outside else "چیدمان سه‌رمپه را امتحان کنید."
        warnings.append(f"طول باکس ({L_box:.2f}m) برای این ارتفاع کم است (حداقل {min_need_L:.2f}m). {hint}")

    return StairArchitectureResult(
        stair_layout=layout, box_length_clear_m=round(L_box, 3), box_width_clear_m=round(W_box, 3),
        story_height_m=round(H_st, 3), n_flights=nf_cnt, flight_width_m=round(flight_w, 3),
        eye_gap_m=round(eye_gap, 3), landing_floor_len_m=round(l_floor, 3), landing_mid_len_m=round(l_mid, 3),
        ramp_horiz_len_m=ramp_horiz_m, ramp_slope_len_m=ramp_slope_m, slope_angle_deg=slope_deg,
        cos_theta=round(cos_th, 4), inv_cos_theta=inv_cos,
        n_risers_total=n_risers_tot, n_risers_per_flight=n_risers_fl, n_treads_per_flight=n_treads_fl,
        riser_h_cm=riser_h_cm, tread_b_cm=tread_b_cm, blondel_2h_plus_b_cm=blondel,
        headroom_clear_cm=headroom_cm, seismic_gap_p6_mm=seismic_gap_mm,
        fit_mode=fit_mode, used_length_m=used_L, used_width_m=used_W,
        unused_length_m=unused_L, unused_width_m=unused_W,
        n_risers_f1=nf1, n_risers_f2=nf2, n_risers_f3=nf3, ramp_mid_horiz_m=ramp_mid_horiz_m,
        story_levels=levels_out, checks=checks, warnings=warnings,
    )


# ==============================================================================
# ۴. موتور بارگذاری لایه‌به‌لایه قابل‌ویرایش و توزیع بار روی تکیه‌گاه‌های ETABS
# ==============================================================================
def compute_stair_loading(
    cfg: StairConfigInput,
    arch: StairArchitectureResult,
    stringer_profile_name: Optional[str] = None,
) -> StairLoadingResult:
    """محاسبه دقیق بار مرده رمپ و پاگرد از روی لایه‌های قابل‌ویرایش کاربر + توزیع بار ETABS."""
    layers = cfg.custom_layers if (cfg.custom_layers is not None and len(cfg.custom_layers) > 0) else get_default_material_layers(cfg.deck_system)
    inv_cos = arch.inv_cos_theta
    h_m = arch.riser_h_cm / 100.0
    b_m = max(0.20, arch.tread_b_cm / 100.0)

    ramp_rows: List[LayerLoadBreakdown] = []
    land_rows: List[LayerLoadBreakdown] = []

    for ly in layers:
        if not ly.enabled:
            continue
        t_m = ly.thickness_cm / 100.0
        gam = ly.density_kg_m3

        if ly.apply_on_ramp:
            if ly.kind == "TREAD_STONE":
                cf = (b_m + ly.nosing_cm / 100.0) / b_m
                w_kg = t_m * gam * cf
                ramp_rows.append(LayerLoadBreakdown(ly.id, ly.name_fa, round(t_m, 4), gam, round(cf, 3), f"({b_m*100:.0f}+{ly.nosing_cm:.0f})/{b_m*100:.0f}", round(w_kg, 2), round(w_kg * G_ACC / 1000.0, 3)))
            elif ly.kind == "RISER_STONE":
                cf = t_m / b_m
                w_kg = h_m * gam * cf
                ramp_rows.append(LayerLoadBreakdown(ly.id, ly.name_fa, round(h_m, 4), gam, round(cf, 4), f"{ly.thickness_cm:.1f}/{b_m*100:.0f}", round(w_kg, 2), round(w_kg * G_ACC / 1000.0, 3)))
            elif ly.kind == "STEP_INFILL":
                t_eq = 0.5 * h_m
                w_kg = t_eq * gam
                ramp_rows.append(LayerLoadBreakdown(ly.id, ly.name_fa, round(t_eq, 4), gam, 1.0, "h/2 (مثلثی)", round(w_kg, 2), round(w_kg * G_ACC / 1000.0, 3)))
            elif ly.kind == "SLOPED_LAYER":
                w_kg = t_m * gam * inv_cos
                ramp_rows.append(LayerLoadBreakdown(ly.id, ly.name_fa, round(t_m, 4), gam, inv_cos, "1/cosθ", round(w_kg, 2), round(w_kg * G_ACC / 1000.0, 3)))
            elif ly.kind == "DECK_RIB":
                t_eq = 0.5 * t_m
                w_kg = t_eq * gam * inv_cos
                ramp_rows.append(LayerLoadBreakdown(ly.id, ly.name_fa, round(t_eq, 4), gam, inv_cos, "0.5×h_rib / cosθ", round(w_kg, 2), round(w_kg * G_ACC / 1000.0, 3)))
            elif ly.kind == "FLAT_AREA":
                w_kg = ly.area_load_kg_m2 * inv_cos
                ramp_rows.append(LayerLoadBreakdown(ly.id, ly.name_fa, 0.0, 0.0, inv_cos, f"{ly.area_load_kg_m2:.0f}/cosθ", round(w_kg, 2), round(w_kg * G_ACC / 1000.0, 3)))

        if ly.apply_on_landing:
            if ly.kind in ("TREAD_STONE", "SLOPED_LAYER", "LANDING_ONLY"):
                w_kg = t_m * gam
                land_rows.append(LayerLoadBreakdown(ly.id, ly.name_fa, round(t_m, 4), gam, 1.0, "1.0 (افقی)", round(w_kg, 2), round(w_kg * G_ACC / 1000.0, 3)))
            elif ly.kind == "DECK_RIB":
                t_eq = 0.5 * t_m
                w_kg = t_eq * gam
                land_rows.append(LayerLoadBreakdown(ly.id, ly.name_fa, round(t_eq, 4), gam, 1.0, "0.5×h_rib", round(w_kg, 2), round(w_kg * G_ACC / 1000.0, 3)))
            elif ly.kind == "FLAT_AREA":
                w_kg = ly.area_load_kg_m2
                land_rows.append(LayerLoadBreakdown(ly.id, ly.name_fa, 0.0, 0.0, 1.0, "1.0 (افقی)", round(w_kg, 2), round(w_kg * G_ACC / 1000.0, 3)))

    prof_name = stringer_profile_name or (cfg.stringer_profile_override if cfg.stringer_profile_override != "AUTO" else "IPE160")
    if prof_name not in STAIR_PROFILE_CATALOG:
        prof_name = "IPE160"
    w_prof = float(STAIR_PROFILE_CATALOG[prof_name]["w_kg_m"])
    n_str = max(2, int(cfg.stringers_per_flight))
    ramp_steel_kg_m2 = round((w_prof * n_str * inv_cos * 1.12) / max(0.5, arch.flight_width_m), 2)
    land_steel_kg_m2 = round((w_prof * n_str * 1.12) / max(0.5, arch.flight_width_m), 2)

    ramp_rows.append(
        LayerLoadBreakdown(
            "steel_stringers", f"پروفیل‌های فولادی شمشیری ({n_str}×{prof_name} + 12% متعلقات)",
            0.0, w_prof, inv_cos, f"({n_str}×{w_prof}×1.12)/{arch.flight_width_m:.2f}×{inv_cos:.2f}",
            ramp_steel_kg_m2, round(ramp_steel_kg_m2 * G_ACC / 1000.0, 3),
        )
    )
    land_rows.append(
        LayerLoadBreakdown(
            "steel_landing", f"پروفیل‌های فولادی زیر پاگرد ({n_str}×{prof_name} + 12% متعلقات)",
            0.0, w_prof, 1.0, f"({n_str}×{w_prof}×1.12)/{arch.flight_width_m:.2f}",
            land_steel_kg_m2, round(land_steel_kg_m2 * G_ACC / 1000.0, 3),
        )
    )

    ramp_no_steel = sum(r.load_kg_m2 for r in ramp_rows[:-1])
    land_no_steel = sum(r.load_kg_m2 for r in land_rows[:-1])
    ramp_dead_kg = round(ramp_no_steel + ramp_steel_kg_m2, 2)
    land_dead_kg = round(ramp_dead_kg if cfg.use_ramp_load_for_landing else (land_no_steel + land_steel_kg_m2), 2)

    ramp_dead_kN = round(ramp_dead_kg * G_ACC / 1000.0, 3)
    land_dead_kN = round(land_dead_kg * G_ACC / 1000.0, 3)
    live_kN = round(cfg.live_load_kN_m2, 3)
    live_kg = round(live_kN * 1000.0 / G_ACC, 1)

    w_trib_flight = arch.flight_width_m + (0.5 * arch.eye_gap_m if (cfg.include_eye_in_load and arch.n_flights >= 2) else 0.0)
    w_per_str = w_trib_flight / float(n_str)

    q_d_ramp = round(ramp_dead_kN * w_per_str, 3)
    q_l_ramp = round(live_kN * w_per_str, 3)
    q_u_ramp = round(max(1.4 * q_d_ramp, 1.2 * q_d_ramp + 1.6 * q_l_ramp), 3)

    q_d_land = round(land_dead_kN * w_per_str, 3)
    q_l_land = round(live_kN * w_per_str, 3)
    q_u_land = round(max(1.4 * q_d_land, 1.2 * q_d_land + 1.6 * q_l_land), 3)

    supports: List[SupportReactionItem] = []
    l_fl_eff = 0.0 if cfg.floor_landing_built_with_slab else arch.landing_floor_len_m
    l_mid_eff = arch.landing_mid_len_m
    w_stair_act = arch.used_width_m if arch.used_width_m > 0.5 else arch.box_width_clear_m
    w_box_eff = w_stair_act if cfg.include_eye_in_load else (arch.n_flights * arch.flight_width_m if arch.n_flights == 2 else arch.flight_width_m)

    if arch.n_flights == 1:
        a_half = 0.5 * (l_fl_eff + arch.ramp_horiz_len_m + l_mid_eff) * arch.flight_width_m
        d_half = (0.5 * arch.ramp_horiz_len_m * ramp_dead_kN + 0.5 * (l_fl_eff + l_mid_eff) * land_dead_kN) * arch.flight_width_m
        l_half = a_half * live_kN
        u_half = max(1.4 * d_half, 1.2 * d_half + 1.6 * l_half)
        for sid, title, lvl in [("SUP-1", "تیر تراز طبقه پایین (ابتدای رمپ)", "تراز طبقه پایین"), ("SUP-2", "تیر تراز طبقه بالا (انتهای رمپ)", "تراز طبقه بالا")]:
            supports.append(SupportReactionItem(
                sid, title, lvl, round(a_half, 2), round(arch.flight_width_m, 2),
                round(d_half, 2), round(l_half, 2), round(u_half, 2),
                round(d_half / max(0.5, arch.flight_width_m), 2),
                round(l_half / max(0.5, arch.flight_width_m), 2),
                round(u_half / max(0.5, arch.flight_width_m), 2),
                f"اعمال بار خطی روی عرض {arch.flight_width_m:.2f}m یا {n_str} بار نقطه‌ای (D={d_half/n_str:.1f} kN)",
            ))
    else:
        a_floor_side = (l_fl_eff + 0.5 * arch.ramp_horiz_len_m) * w_box_eff
        d_floor = (l_fl_eff * land_dead_kN + 0.5 * arch.ramp_horiz_len_m * ramp_dead_kN) * w_box_eff
        l_floor_kN = a_floor_side * live_kN
        u_floor = max(1.4 * d_floor, 1.2 * d_floor + 1.6 * l_floor_kN)

        a_mid_side = (l_mid_eff + 0.5 * arch.ramp_horiz_len_m) * w_box_eff
        d_mid = (l_mid_eff * land_dead_kN + 0.5 * arch.ramp_horiz_len_m * ramp_dead_kN) * w_box_eff
        l_mid_kN = a_mid_side * live_kN
        u_mid = max(1.4 * d_mid, 1.2 * d_mid + 1.6 * l_mid_kN)

        n_pts_edge = n_str * 2
        supports.append(SupportReactionItem(
            "SUP-FLOOR", "تیر تراز طبقه (یا لبه دال پاگرد اجراشده)", "تراز طبقه",
            round(a_floor_side, 2), round(w_stair_act, 2),
            round(d_floor, 2), round(l_floor_kN, 2), round(u_floor, 2),
            round(d_floor / max(0.5, w_stair_act), 2),
            round(l_floor_kN / max(0.5, w_stair_act), 2),
            round(u_floor / max(0.5, w_stair_act), 2),
            f"تیر طبقه در ETABS: خطی یا {n_pts_edge} بار نقطه‌ای (هر شمشیری: D={d_floor/n_pts_edge:.1f}, L={l_floor_kN/n_pts_edge:.1f} kN)",
        ))
        supports.append(SupportReactionItem(
            "SUP-MID", "تیر نیم‌طبقه (پاگرد میانی)", "تراز نیم‌طبقه",
            round(a_mid_side, 2), round(w_stair_act, 2),
            round(d_mid, 2), round(l_mid_kN, 2), round(u_mid, 2),
            round(d_mid / max(0.5, w_stair_act), 2),
            round(l_mid_kN / max(0.5, w_stair_act), 2),
            round(u_mid / max(0.5, w_stair_act), 2),
            f"تیر نیم‌طبقه (اتصال مفصلی برای حذف ستون کوتاه): {n_pts_edge} بار نقطه‌ای (هر شمشیری: D={d_mid/n_pts_edge:.1f}, L={l_mid_kN/n_pts_edge:.1f} kN)",
        ))

    return StairLoadingResult(
        deck_system=cfg.deck_system.upper(),
        stringer_profile_assumed=prof_name,
        layers_used=layers,
        ramp_breakdown=ramp_rows,
        landing_breakdown=land_rows,
        ramp_dead_without_steel_kg_m2=round(ramp_no_steel, 2),
        ramp_steel_kg_m2=ramp_steel_kg_m2,
        ramp_dead_total_kg_m2=ramp_dead_kg,
        ramp_dead_total_kN_m2=ramp_dead_kN,
        landing_dead_without_steel_kg_m2=round(land_no_steel, 2),
        landing_steel_kg_m2=land_steel_kg_m2,
        landing_dead_total_kg_m2=land_dead_kg,
        landing_dead_total_kN_m2=land_dead_kN,
        live_load_kN_m2=live_kN,
        live_load_kg_m2=live_kg,
        stringer_tributary_width_m=round(w_per_str, 3),
        q_dead_ramp_per_stringer_kN_m=q_d_ramp,
        q_live_ramp_per_stringer_kN_m=q_l_ramp,
        q_u_ramp_per_stringer_kN_m=q_u_ramp,
        q_dead_landing_per_stringer_kN_m=q_d_land,
        q_live_landing_per_stringer_kN_m=q_l_land,
        q_u_landing_per_stringer_kN_m=q_u_land,
        supports=supports,
        total_dead_weight_per_story_kN=round(sum(s.dead_point_kN for s in supports), 2),
        total_live_load_per_story_kN=round(sum(s.live_point_kN for s in supports), 2),
    )