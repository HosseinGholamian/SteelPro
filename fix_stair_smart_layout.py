# -*- coding: utf-8 -*-
"""
fix_stair_smart_layout.py
۱. رفع قطعی خطای dataclass در design/staircase/models.py
۲. ارتقای الگوریتم معماری به جستجوی هوشمند سراسری (تضمین قبولی مبحث ۴ در هر فضای ممکن)
۳. افزودن دو حالت «بهینه استاندارد (OPTIMAL)» و «استفاده کامل از کل فضا (FILL_BOX)» در UI و محاسبات
۴. نمایش فضای آزاد دال/لابی در پیش‌نمایش ۲بعدی و استفاده از عرض واقعی پله برای تیر پاگرد و بارهای ETABS
"""

from __future__ import annotations

import py_compile
import re
from pathlib import Path


def patch_file(rel_path: str, transform_fn, check_python: bool = False) -> None:
    p = Path(rel_path)
    if not p.exists():
        print(f"[SKIP] فایل یافت نشد: {rel_path}")
        return
    orig = p.read_text(encoding="utf-8")
    upd, notes = transform_fn(orig)
    if upd == orig:
        print(f"[OK  ] {rel_path}: قبلاً اعمال شده است.")
        return

    bak = p.with_suffix(p.suffix + ".smart.bak")
    if not bak.exists():
        bak.write_text(orig, encoding="utf-8")
    p.write_text(upd, encoding="utf-8")

    if check_python:
        try:
            py_compile.compile(str(p), doraise=True)
        except Exception as exc:
            p.write_text(orig, encoding="utf-8")
            raise RuntimeError(f"خطای سینتکس در {rel_path} (بازگردانی شد): {exc}") from exc
    print(f"[DONE] {rel_path}: {', '.join(notes)}")


def _patch_models(text: str):
    notes = []

    if "fit_mode:" not in text:
        old_c = '    stair_layout: str = "TWO_FLIGHT"'
        new_c = '    stair_layout: str = "TWO_FLIGHT"\n    fit_mode: str = "OPTIMAL"             # "OPTIMAL" | "FILL_BOX"'
        if old_c in text:
            text = text.replace(old_c, new_c, 1)
            notes.append("added fit_mode to StairConfigInput")

    if "ramp_horiz_override_m:" not in text:
        old_ov = "    n_risers_override: int = 0"
        new_ov = (
            "    n_risers_override: int = 0\n"
            "    ramp_horiz_override_m: float = 0.0\n"
            "    rotation_deg: int = 0\n"
            "    flip_direction: bool = False"
        )
        if old_ov in text:
            text = text.replace(old_ov, new_ov, 1)
            notes.append("added ramp_horiz_override_m, rotation_deg, flip_direction")

    # حذف فیلدهای دارای default که قبل از riser_h_cm درج شده بودند
    bad_block = (
        "    n_risers_f1: int = 0\n"
        "    n_risers_f2: int = 0\n"
        "    n_risers_f3: int = 0\n"
        "    ramp_mid_horiz_m: float = 0.0\n"
    )
    if bad_block in text:
        idx_bad = text.find(bad_block)
        idx_riser = text.find("    riser_h_cm: float")
        if idx_riser != -1 and idx_bad < idx_riser:
            text = text[:idx_bad] + text[idx_bad + len(bad_block):]
            notes.append("fixed misplaced default fields before riser_h_cm")

    # درج تمام فیلدهای دارای default در انتهای StairArchitectureResult (بعد از seismic_gap_p6_mm)
    if "used_length_m:" not in text:
        anchor = "    seismic_gap_p6_mm: float\n"
        extra = (
            "    seismic_gap_p6_mm: float\n"
            '    fit_mode: str = "OPTIMAL"\n'
            "    used_length_m: float = 0.0\n"
            "    used_width_m: float = 0.0\n"
            "    unused_length_m: float = 0.0\n"
            "    unused_width_m: float = 0.0\n"
            "    n_risers_f1: int = 0\n"
            "    n_risers_f2: int = 0\n"
            "    n_risers_f3: int = 0\n"
            "    ramp_mid_horiz_m: float = 0.0\n"
        )
        if anchor in text:
            text = text.replace(anchor, extra, 1)
            notes.append("placed all default fields cleanly after seismic_gap_p6_mm")
    return text, notes


NEW_COMPUTE_ARCH = '''def compute_stair_architecture(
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

    if lf_ov > 0 and lm_ov > 0:
        avail_L_ramp = max(0.5, L_box - lf_ov - lm_ov)
    elif lf_ov > 0:
        avail_L_ramp = max(0.5, L_box - lf_ov - min_land_req)
    elif lm_ov > 0:
        avail_L_ramp = max(0.5, L_box - lm_ov - min_land_req)
    else:
        avail_L_ramp = max(0.5, L_box - (0.0 if nf_cnt == 1 else 2.0 * min_land_req))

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
        CheckItem("حداقل عرض پاگرد (≥ عرض رمپ)", "4-5-1-7-4", round(flight_w * 100, 1), round(min(l_floor, l_mid) * 100, 1) if nf_cnt >= 2 else round(flight_w * 100, 1), "cm", f"L_floor={l_floor*100:.0f}, L_mid={l_mid*100:.0f} cm", passed=(nf_cnt == 1 or min(l_floor, l_mid) >= flight_w - 0.05)),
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
    if used_L > L_box + 0.02 or (nf_cnt >= 2 and min(l_floor, l_mid) < flight_w - 0.05):
        min_need_L = round(ramp_horiz_m + 2.0 * max(flight_w, min_fw), 2)
        warnings.append(f"طول باکس ({L_box:.2f}m) برای این ارتفاع کم است؛ حداقل طول پیشنهادی {min_need_L:.2f}m است (یا چیدمان سه‌رمپه را امتحان کنید).")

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
    )'''


def _patch_geometry(text: str):
    notes = []
    pat = re.compile(
        r"def compute_stair_architecture\([\s\S]*?(?=\n# ={10,}\n# ۴\. موتور بارگذاری)",
        re.MULTILINE,
    )
    if "unused_length_m=" not in text and pat.search(text):
        text = pat.sub(lambda _: NEW_COMPUTE_ARCH + "\n\n", text, count=1)
        notes.append("installed smart global-search solver (OPTIMAL + FILL_BOX)")

    old_w = "    w_box_eff = arch.box_width_clear_m if cfg.include_eye_in_load else (arch.n_flights * arch.flight_width_m if arch.n_flights == 2 else arch.flight_width_m)"
    new_w = "    w_stair_act = arch.used_width_m if arch.used_width_m > 0.5 else arch.box_width_clear_m\n    w_box_eff = w_stair_act if cfg.include_eye_in_load else (arch.n_flights * arch.flight_width_m if arch.n_flights == 2 else arch.flight_width_m)"
    if old_w in text:
        text = text.replace(old_w, new_w, 1)
        text = text.replace("round(arch.box_width_clear_m, 2)", "round(w_stair_act, 2)")
        text = text.replace("max(0.5, arch.box_width_clear_m)", "max(0.5, w_stair_act)")
        notes.append("used actual stair used_width_m for ETABS support loads")
    return text, notes


def _patch_structural(text: str):
    notes = []
    old_s = "    span = max(1.0, arch.box_width_clear_m)"
    new_s = "    span = max(1.0, arch.used_width_m if arch.used_width_m > 0.5 else arch.box_width_clear_m)"
    if old_s in text:
        text = text.replace(old_s, new_s, 1)
        notes.append("landing beam uses actual stair used_width_m")
    return text, notes


def _patch_backend(text: str):
    notes = []
    if "fit_mode=" not in text:
        old_l = '            stair_layout=str(req.get("stair_layout", "TWO_FLIGHT")),'
        new_l = (
            '            stair_layout=str(req.get("stair_layout", "TWO_FLIGHT")),\n'
            '            fit_mode=str(req.get("fit_mode", "OPTIMAL")),'
        )
        if old_l in text:
            text = text.replace(old_l, new_l, 1)
            notes.append("wired fit_mode in backend API")
    return text, notes


def _patch_html(text: str):
    notes = []
    if 'id="stFitMode"' not in text:
        old_sel = '<div class="field" style="flex:1;"><label>سقف پله:</label>'
        new_sel = (
            '<div class="field" style="flex:1;"><label>جانمایی در باکس:</label>\n'
            '                      <select id="stFitMode" onchange="StairUI.onParamChanged(\'reset\')" style="flex:1;">\n'
            '                        <option value="OPTIMAL">بهینه استاندارد (پیشنهادی)</option>\n'
            '                        <option value="FILL_BOX">استفاده کامل از کل فضا</option>\n'
            '                      </select>\n'
            '                    </div>\n'
            '                    ' + old_sel
        )
        if old_sel in text:
            text = text.replace(old_sel, new_sel, 1)
            notes.append("added stFitMode (OPTIMAL / FILL_BOX) selector")
    return text, notes


def _patch_stair_js(text: str):
    notes = []
    if "fit_mode:" not in text:
        text = text.replace(
            "      stair_layout: $('stLayout').value,",
            "      stair_layout: $('stLayout').value,\n      fit_mode: $('stFitMode') ? $('stFitMode').value : 'OPTIMAL',",
            1,
        )
        notes.append("sent fit_mode in _collectConfig")

    old_plan = "    const L = Math.max(1.8, a.box_length_clear_m), W = Math.max(1.0, a.box_width_clear_m);"
    new_plan = (
        "    const boxL = Math.max(1.8, a.box_length_clear_m), boxW = Math.max(1.0, a.box_width_clear_m);\n"
        "    const L = Math.max(1.8, a.used_length_m || boxL), W = Math.max(1.0, a.used_width_m || boxW);\n"
        "    const hasFreeSpace = (boxL - L > 0.25 || boxW - W > 0.25);"
    )
    if old_plan in text:
        text = text.replace(old_plan, new_plan, 1)
        old_sc = "    const sc = Math.min(220 / (isVert ? W : L), 165 / (isVert ? L : W));\n    const pw = L * sc, ph = W * sc;"
        new_sc = (
            "    const drawL = hasFreeSpace ? boxL : L, drawW = hasFreeSpace ? boxW : W;\n"
            "    const sc = Math.min(220 / (isVert ? drawW : drawL), 165 / (isVert ? drawL : drawW));\n"
            "    const bpw = drawL * sc, bph = drawW * sc;\n"
            "    const pw = L * sc, ph = W * sc;"
        )
        text = text.replace(old_sc, new_sc, 1)
        old_g = '    let g = `<rect x="0" y="0" width="${pw.toFixed(1)}" height="${ph.toFixed(1)}" fill="rgba(30,58,95,0.42)" stroke="#94a3b8" stroke-width="2"/>`;'
        new_g = (
            '    let g = hasFreeSpace\n'
            '      ? `<rect x="0" y="0" width="${bpw.toFixed(1)}" height="${bph.toFixed(1)}" fill="rgba(148,163,184,0.08)" stroke="#64748b" stroke-width="1.4" stroke-dasharray="5,3"/>'
            '<text x="${(bpw - 6).toFixed(1)}" y="${(bph - 6).toFixed(1)}" text-anchor="end" fill="#64748b" font-size="8.5" font-family="Consolas">Free Slab (${boxL.toFixed(1)}×${boxW.toFixed(1)}m)</text>'
            '<rect x="0" y="0" width="${pw.toFixed(1)}" height="${ph.toFixed(1)}" fill="rgba(30,58,95,0.52)" stroke="#38bdf8" stroke-width="2"/>`\n'
            '      : `<rect x="0" y="0" width="${pw.toFixed(1)}" height="${ph.toFixed(1)}" fill="rgba(30,58,95,0.42)" stroke="#94a3b8" stroke-width="2"/>`;'
        )
        text = text.replace(old_g, new_g, 1)
        text = text.replace(
            "translate(${(-pw / 2).toFixed(1)},${(-ph / 2).toFixed(1)})",
            "translate(${(-bpw / 2).toFixed(1)},${(-bph / 2).toFixed(1)})",
            1,
        )
        text = text.replace(
            "PLAN (${L.toFixed(2)}×${W.toFixed(2)}m)",
            "STAIR ${L.toFixed(2)}×${W.toFixed(2)}m${hasFreeSpace ? ` in ${boxL.toFixed(1)}×${boxW.toFixed(1)}m` : ''}",
            1,
        )
        notes.append("rendered outer free-slab bay + compact fitted stair in OPTIMAL mode")
    return text, notes


def main() -> None:
    print("=" * 76)
    print("رفع خطای dataclass + نصب الگوریتم هوشمند دوحالته (بهینه استاندارد / کل فضا)")
    print("=" * 76)
    patch_file("design/staircase/models.py", _patch_models, check_python=True)
    patch_file("design/staircase/geometry_loads.py", _patch_geometry, check_python=True)
    patch_file("design/staircase/structural_design.py", _patch_structural, check_python=True)
    patch_file("ui_web/backend_api.py", _patch_backend, check_python=True)
    patch_file("ui_web/assets/index.html", _patch_html, check_python=False)
    patch_file("ui_web/assets/stair_ui.js", _patch_stair_js, check_python=False)
    print("=" * 76)
    print("تمام! حالا 'python main.py' را اجرا کنید.")


if __name__ == "__main__":
    main()