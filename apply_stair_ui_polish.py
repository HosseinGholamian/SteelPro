# -*- coding: utf-8 -*-
"""
apply_stair_ui_polish.py
بازطراحی کامل و خلوت‌سازی منوی ۹ (راهپله فولادی) + پلان تمام‌صفحه با زوم/اسنپ + سه‌رمپه واقعی U-شکل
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

    bak = p.with_suffix(p.suffix + ".st2p.bak")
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

    if "n_risers_f1:" not in text:
        old_ar = "    n_treads_per_flight: int"
        new_ar = (
            "    n_treads_per_flight: int\n"
            "    n_risers_f1: int = 0\n"
            "    n_risers_f2: int = 0\n"
            "    n_risers_f3: int = 0\n"
            "    ramp_mid_horiz_m: float = 0.0"
        )
        if old_ar in text:
            text = text.replace(old_ar, new_ar, 1)
            notes.append("added 3-flight riser counts & ramp_mid_horiz_m")
    return text, notes


NEW_COMPUTE_ARCH = '''def compute_stair_architecture(
    cfg: StairConfigInput,
    extracted_stories: Optional[List[StairStoryLevel]] = None,
) -> StairArchitectureResult:
    """محاسبه و کنترل معماری یک‌رمپه، دورمپه و سه‌رمپه واقعی U-شکل با بالانس خودکار پاگردها."""
    layout = cfg.stair_layout.upper()
    n_flights = 1 if layout == "ONE_FLIGHT" else (3 if layout == "THREE_FLIGHT" else 2)
    L_box = max(1.5, cfg.box_length_clear_m)
    W_box = max(1.0, cfg.box_width_clear_m)
    H_st = max(2.2, cfg.story_height_m)

    if n_flights == 1:
        flight_w = cfg.flight_width_override_m if cfg.flight_width_override_m > 0 else round(min(1.50, W_box), 2)
        eye_gap = 0.0
    elif n_flights == 2:
        fw_def = round(max(0.90, min(1.45, (W_box - 0.15) / 2.0)), 2)
        flight_w = cfg.flight_width_override_m if cfg.flight_width_override_m > 0 else fw_def
        eye_gap = cfg.eye_gap_override_m if cfg.eye_gap_override_m > 0 else round(max(0.05, W_box - 2.0 * flight_w), 2)
    else:
        fw_def = round(max(0.95, min(1.30, W_box * 0.30)), 2)
        flight_w = cfg.flight_width_override_m if cfg.flight_width_override_m > 0 else fw_def
        eye_gap = cfg.eye_gap_override_m if cfg.eye_gap_override_m > 0 else round(max(0.30, W_box - 2.0 * flight_w), 2)

    if cfg.n_risers_override > 0:
        n_risers_tot = max(n_flights * 2, int(cfg.n_risers_override))
    elif cfg.riser_h_override_cm > 0:
        n_risers_tot = max(n_flights * 2, int(round((H_st * 100.0) / cfg.riser_h_override_cm)))
    else:
        n_risers_tot = max(n_flights * 3, int(round((H_st * 100.0) / 17.5)))
        if n_flights == 2 and n_risers_tot % 2 != 0:
            n_risers_tot += 1

    if n_flights == 1:
        nf1, nf2, nf3 = n_risers_tot, 0, 0
    elif n_flights == 2:
        nf1 = n_risers_tot // 2
        nf2 = n_risers_tot - nf1
        nf3 = 0
    else:
        max_f2_treads = max(1, int(math.floor((eye_gap * 100.0) / 28.0)))
        nf2 = min(max(2, n_risers_tot // 3), max_f2_treads + 1)
        rem_r = max(4, n_risers_tot - nf2)
        nf1 = rem_r // 2
        nf3 = rem_r - nf1
        n_risers_tot = nf1 + nf2 + nf3

    n_risers_fl = max(nf1, nf2, nf3)
    n_treads_fl = max(1, nf1 - 1)
    n_treads_mid = max(1, nf2 - 1) if n_flights == 3 else 0
    riser_h_cm = cfg.riser_h_override_cm if cfg.riser_h_override_cm > 0 else round((H_st * 100.0) / float(n_risers_tot), 2)

    ramp_ov = float(getattr(cfg, "ramp_horiz_override_m", 0.0) or 0.0)
    if ramp_ov > 0.30:
        ramp_horiz_m = round(ramp_ov, 3)
        tread_b_cm = round((ramp_horiz_m * 100.0) / float(n_treads_fl), 1)
    elif cfg.tread_b_override_cm > 0:
        tread_b_cm = float(cfg.tread_b_override_cm)
        ramp_horiz_m = round((n_treads_fl * tread_b_cm) / 100.0, 3)
    else:
        b_ideal = round(max(28.0, min(32.0, 63.5 - 2.0 * riser_h_cm)), 1)
        max_ramp_avail = max(0.80, L_box - (0.0 if n_flights == 1 else 2.0 * min(flight_w, 1.15)))
        b_fit = (max_ramp_avail * 100.0) / float(n_treads_fl)
        tread_b_cm = round(min(b_ideal, b_fit) if b_fit >= 27.0 else b_ideal, 1)
        ramp_horiz_m = round((n_treads_fl * tread_b_cm) / 100.0, 3)

    rem_len = max(0.0, L_box - ramp_horiz_m)
    lf_ov, lm_ov = cfg.landing_floor_len_override_m, cfg.landing_mid_len_override_m
    if lf_ov > 0 and lm_ov > 0:
        l_floor, l_mid = round(lf_ov, 3), round(lm_ov, 3)
    elif lf_ov > 0:
        l_floor = round(lf_ov, 3)
        l_mid = round(max(0.0, rem_len - l_floor), 3)
    elif lm_ov > 0:
        l_mid = round(lm_ov, 3)
        l_floor = round(max(0.0, rem_len - l_mid), 3)
    elif n_flights == 3:
        l_mid = round(min(flight_w, max(1.10, rem_len * 0.5)), 3)
        l_floor = round(max(0.0, rem_len - l_mid), 3)
    else:
        l_floor = round(rem_len * 0.5, 3)
        l_mid = round(max(0.0, rem_len - l_floor), 3)

    ramp_mid_horiz_m = round((n_treads_mid * tread_b_cm) / 100.0, 3) if n_flights == 3 else 0.0
    flight_rise_m = (nf1 * riser_h_cm) / 100.0
    ramp_slope_m = round(math.hypot(ramp_horiz_m, flight_rise_m), 3)
    slope_rad = math.atan2(flight_rise_m, max(0.1, ramp_horiz_m))
    slope_deg = round(math.degrees(slope_rad), 2)
    cos_th = max(0.5, math.cos(slope_rad))
    inv_cos = round(1.0 / cos_th, 3)
    blondel = round(2.0 * riser_h_cm + tread_b_cm, 2)

    slab_and_beam_drop_cm = (cfg.top_beam_depth_m + cfg.finish_thick_m) * 100.0
    if n_flights >= 2:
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
            nr_tot = max(n_flights * 2, int(round((st.height_m * 100.0) / max(14.0, riser_h_cm))))
            nr_1 = nr_tot // n_flights
            nr_2 = nr_tot - nr_1 if n_flights == 2 else nr_1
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

    min_flight_w = 1.20 if cfg.occupancy.upper() in ("HOSPITAL", "EDUCATIONAL") else 1.10
    min_box_w = 2.40 if n_flights >= 2 else min_flight_w
    blondel_ok = (61.5 <= blondel <= 65.5)

    checks: List[CheckItem] = [
        CheckItem("حداقل عمق کف پله (b ≥ 28cm)", "4-5-1-7-1", 28.0, tread_b_cm, "cm", f"b = {tread_b_cm:.1f} cm ≥ 28 cm", passed=(tread_b_cm >= 28.0 - 1e-3)),
        CheckItem("ضابطه راحتی پله (63 ≤ 2h+b ≤ 64cm)", "4-5-1-7-1", blondel, 64.0, "cm", f"2×{riser_h_cm:.2f} + {tread_b_cm:.1f} = {blondel:.2f} cm", passed=blondel_ok),
        CheckItem(f"حداقل عرض مفید رمپ (≥ {min_flight_w*100:.0f}cm)", "4-5-1-7-3", round(min_flight_w * 100, 1), round(flight_w * 100, 1), "cm", f"W_flight = {flight_w*100:.1f} cm", passed=(flight_w >= min_flight_w - 1e-3)),
        CheckItem("حداقل عرض پاگرد (≥ عرض رمپ)", "4-5-1-7-4", round(flight_w * 100, 1), round(min(l_floor, l_mid) * 100, 1) if n_flights >= 2 else round(flight_w * 100, 1), "cm", f"L_floor={l_floor*100:.0f}, L_mid={l_mid*100:.0f} cm", passed=(n_flights == 1 or min(l_floor, l_mid) >= flight_w - 0.05)),
        CheckItem("حداکثر تعداد پله بین دو پاگرد (≤ 12)", "4-5-1-7-5", float(n_risers_fl), 12.0, "پله", f"max_flight = {n_risers_fl} ≤ 12"),
        CheckItem("تطابق طول رمپ و پاگردها با طول خالص باکس", "هندسه پلان", round(l_floor + ramp_horiz_m + l_mid, 3), round(L_box, 3), "m", f"{l_floor:.2f} + {ramp_horiz_m:.2f} + {l_mid:.2f} ≤ {L_box:.2f} m"),
        CheckItem("ارتفاع مفید سرگیری زیر تیر طبقه (≥ 205cm)", "مبحث ۴", 205.0, headroom_cm, "cm", f"H_clear = {headroom_cm:.1f} cm ≥ 205 cm", passed=(headroom_cm >= 205.0 - 1e-3)),
    ]
    if n_flights >= 2:
        checks.append(CheckItem("حداقل عرض قفسه پله دارای پاگرد (≥ 240cm)", "4-5-1-7-3", round(min_box_w * 100, 1), round(W_box * 100, 1), "cm", f"W_box = {W_box*100:.1f} cm", passed=(W_box >= min_box_w - 1e-3)))
    if n_flights == 3:
        checks.append(CheckItem("تطابق بازوی میانی سه‌رمپه با عرض چشم پله", "هندسه سه‌رمپه", round(ramp_mid_horiz_m, 2), round(eye_gap, 2), "m", f"MidRamp={ramp_mid_horiz_m:.2f}m ≤ Eye={eye_gap:.2f}m"))

    warnings: List[str] = []
    if not (63.0 <= blondel <= 64.0) and blondel_ok:
        warnings.append(f"مقدار 2h+b = {blondel:.2f}cm کمی خارج از بازه دقیق 63–64 است.")
    if l_floor + ramp_horiz_m + l_mid > L_box + 0.02:
        warnings.append(f"مجموع رمپ و پاگردها ({l_floor + ramp_horiz_m + l_mid:.2f}m) از طول باکس ({L_box:.2f}m) بیشتر است.")

    return StairArchitectureResult(
        stair_layout=layout, box_length_clear_m=round(L_box, 3), box_width_clear_m=round(W_box, 3),
        story_height_m=round(H_st, 3), n_flights=n_flights, flight_width_m=round(flight_w, 3),
        eye_gap_m=round(eye_gap, 3), landing_floor_len_m=round(l_floor, 3), landing_mid_len_m=round(l_mid, 3),
        ramp_horiz_len_m=ramp_horiz_m, ramp_slope_len_m=ramp_slope_m, slope_angle_deg=slope_deg,
        cos_theta=round(cos_th, 4), inv_cos_theta=inv_cos,
        n_risers_total=n_risers_tot, n_risers_per_flight=n_risers_fl, n_treads_per_flight=n_treads_fl,
        n_risers_f1=nf1, n_risers_f2=nf2, n_risers_f3=nf3, ramp_mid_horiz_m=ramp_mid_horiz_m,
        riser_h_cm=riser_h_cm, tread_b_cm=tread_b_cm, blondel_2h_plus_b_cm=blondel,
        headroom_clear_cm=headroom_cm, seismic_gap_p6_mm=seismic_gap_mm,
        story_levels=levels_out, checks=checks, warnings=warnings,
    )'''


def _patch_geometry(text: str):
    notes = []
    pat = re.compile(
        r"def compute_stair_architecture\([\s\S]*?(?=\n# ={10,}\n# ۴\. موتور بارگذاری)",
        re.MULTILINE,
    )
    if "ramp_mid_horiz_m=" not in text and pat.search(text):
        text = pat.sub(lambda _: NEW_COMPUTE_ARCH + "\n\n", text, count=1)
        notes.append("upgraded compute_stair_architecture (auto-balancing + true 3-flight U-stair)")
    return text, notes


def _patch_backend(text: str):
    notes = []
    if "ramp_horiz_override_m=" not in text:
        old_l = '            n_risers_override=int(req.get("n_risers_override", 0) or 0),'
        new_l = (
            '            n_risers_override=int(req.get("n_risers_override", 0) or 0),\n'
            '            ramp_horiz_override_m=float(req.get("ramp_horiz_override_m", 0.0) or 0.0),\n'
            '            rotation_deg=int(req.get("rotation_deg", 0) or 0),\n'
            '            flip_direction=bool(req.get("flip_direction", False)),'
        )
        if old_l in text:
            text = text.replace(old_l, new_l, 1)
            notes.append("passed ramp_horiz_override_m, rotation_deg, flip_direction")
    return text, notes


NEW_ST_PLAN_PANE = '''          <div id="st-plan" class="subtab-pane active">
            <div class="toolbar" style="justify-content:space-between;background:var(--bg);border:1px solid var(--border);border-radius:9px;padding:8px 12px;margin-bottom:10px;">
              <div class="toolbar">
                <button class="btn btn-primary" onclick="StairUI.openPlanModal()">🗺 انتخاب باکس پله روی پلان ETABS (تمام‌صفحه + زوم + اسنپ)</button>
                <span id="stExtractInfo" style="font-size:11.5px;color:var(--accent);">می‌توانید روی پلان انتخاب کنید یا ابعاد را مستقیم زیر وارد کنید.</span>
              </div>
              <span id="stArchBadge" class="pill info">-</span>
            </div>

            <div class="grid-5-7">
              <div style="display:flex;flex-direction:column;gap:10px;">
                <div class="card" style="background:var(--bg);padding:10px;display:flex;flex-direction:column;gap:8px;">
                  <div style="font-size:12px;font-weight:800;color:var(--accent);">۱) ابعاد باکس و نوع راهپله</div>
                  <div class="toolbar">
                    <div class="field" style="flex:1;"><label>چیدمان:</label>
                      <select id="stLayout" onchange="StairUI.onParamChanged('reset')" style="flex:1;">
                        <option value="TWO_FLIGHT">دورمپه (رفت و برگشت)</option>
                        <option value="ONE_FLIGHT">یک‌رمپه مستقیم</option>
                        <option value="THREE_FLIGHT">سه‌رمپه (U-شکل با ۲ پاگرد گوشه)</option>
                      </select>
                    </div>
                    <div class="field" style="flex:1;"><label>سقف پله:</label>
                      <select id="stDeckSys" onchange="StairUI.loadDefaultLayers(true)" style="flex:1;">
                        <option value="METAL_DECK">عرشه فولادی</option>
                        <option value="COMPOSITE">کامپوزیت بتنی</option>
                        <option value="JACK_ARCH">طاق ضربی</option>
                        <option value="LIGHT_STEEL">فلزی سبک / فرار</option>
                      </select>
                    </div>
                  </div>
                  <div class="toolbar">
                    <div class="field"><label>طول خالص L (m):</label><input type="number" step="0.05" id="stBoxL" value="4.80" class="ltr" style="width:72px;" onchange="StairUI.onParamChanged('reset')" /></div>
                    <div class="field"><label>عرض خالص W (m):</label><input type="number" step="0.05" id="stBoxW" value="2.50" class="ltr" style="width:72px;" onchange="StairUI.onParamChanged('reset')" /></div>
                    <div class="field"><label>ارتفاع طبقه H (m):</label><input type="number" step="0.05" id="stStoryH" value="3.20" class="ltr" style="width:72px;" onchange="StairUI.onParamChanged('reset')" /></div>
                  </div>
                </div>

                <div class="card" style="background:var(--bg);padding:10px;display:flex;flex-direction:column;gap:8px;">
                  <div class="toolbar" style="justify-content:space-between;">
                    <span style="font-size:12px;font-weight:800;color:var(--accent);">۲) ویرایش هوشمند ابعاد (خودتنظیم)</span>
                    <button class="btn btn-sm" onclick="StairUI.resetAutoDims()">↺ محاسبه خودکار بهینه</button>
                  </div>
                  <div class="toolbar">
                    <div class="field"><label>طول افقی رمپ (m):</label><input type="number" step="0.05" id="stEdRampL" value="2.24" class="ltr" style="width:68px;" onchange="StairUI.onParamChanged('rampL')" /></div>
                    <div class="field"><label>عرض هر بازو (m):</label><input type="number" step="0.05" id="stEdFlightW" value="1.18" class="ltr" style="width:68px;" onchange="StairUI.onParamChanged('flightW')" /></div>
                    <div class="field"><label>تعداد کل پله:</label><input type="number" step="1" id="stEdNRisers" value="18" class="ltr" style="width:58px;" onchange="StairUI.onParamChanged('nRisers')" /></div>
                    <div class="field"><label>کف پله b (cm):</label><input type="number" step="0.5" id="stEdTreadB" value="28.0" class="ltr" style="width:60px;" onchange="StairUI.onParamChanged('treadB')" /></div>
                  </div>
                  <div class="toolbar">
                    <label class="chk"><input type="checkbox" id="stAutoBalance" checked onchange="StairUI.onParamChanged('rampL')" /> محاسبه خودکار پاگردها از باقیمانده باکس</label>
                    <div class="field"><label>پاگرد طبقه (m):</label><input type="number" step="0.05" id="stEdLandF" value="1.28" class="ltr" style="width:64px;" onchange="document.getElementById('stAutoBalance').checked=false;StairUI.onParamChanged('landF')" /></div>
                    <div class="field"><label>پاگرد میانی (m):</label><input type="number" step="0.05" id="stEdLandM" value="1.28" class="ltr" style="width:64px;" onchange="document.getElementById('stAutoBalance').checked=false;StairUI.onParamChanged('landM')" /></div>
                  </div>
                  <details style="font-size:11px;color:var(--muted);padding-top:4px;border-top:1px solid var(--border);">
                    <summary style="cursor:pointer;font-weight:700;color:var(--text);">تنظیمات پیشرفته (کاربری، عمق تیر سرگیری، کفسازی)</summary>
                    <div class="toolbar" style="margin-top:6px;">
                      <div class="field"><label>کاربری:</label>
                        <select id="stOccupancy" onchange="StairUI.previewArchitecture(false)">
                          <option value="RESIDENTIAL">مسکونی</option><option value="COMMERCIAL">تجاری/اداری</option>
                          <option value="HOSPITAL">درمانی</option><option value="EDUCATIONAL">آموزشی</option>
                        </select>
                      </div>
                      <div class="field"><label>عمق تیر بالا (m):</label><input type="number" step="0.05" id="stTopBmD" value="0.40" class="ltr" style="width:60px;" onchange="StairUI.previewArchitecture(false)" /></div>
                      <div class="field"><label>کفسازی (m):</label><input type="number" step="0.01" id="stFinishT" value="0.10" class="ltr" style="width:56px;" onchange="StairUI.previewArchitecture(false)" /></div>
                    </div>
                  </details>
                </div>
              </div>

              <div style="display:flex;flex-direction:column;gap:8px;">
                <div class="toolbar" style="justify-content:space-between;">
                  <div class="toolbar">
                    <button class="btn btn-sm" onclick="StairUI.rotateStair()">↻ چرخش ۹۰° (افقی / عمودی)</button>
                    <button class="btn btn-sm" onclick="StairUI.flipStair()">⇄ معکوس کردن جهت شروع پله</button>
                  </div>
                  <span id="stOrientBadge" style="font-size:11px;color:var(--muted);">زاویه: 0° | جهت استاندارد</span>
                </div>
                <div id="stArchPreviewSvg" class="svg-box" style="height:245px;"></div>
                <div id="stArchSummary" style="background:var(--bg);border:1px solid var(--border);border-radius:8px;padding:8px 10px;font-size:11.5px;line-height:1.7;"></div>
                <div class="table-wrap" style="max-height:185px;">
                  <table>
                    <thead><tr><th>کنترل معماری و ایمنی (مباحث ۳ و ۴)</th><th>بند</th><th>مقدار محاسبه‌شده</th><th>وضعیت</th></tr></thead>
                    <tbody id="tblStArchChecks"></tbody>
                  </table>
                </div>
              </div>
            </div>
          </div>'''

PLAN_MODAL_HTML = '''
<!-- پنجره تمام‌صفحه انتخاب باکس راهپله روی پلان ETABS (زوم + پَن + اسنپ مغناطیسی) -->
<div id="stPlanModal" class="modal-bg" onclick="if(event.target===this)StairUI.closePlanModal()">
  <div class="modal-box" style="width:94vw;height:90vh;max-width:96vw;max-height:92vh;gap:8px;padding:12px;">
    <div class="toolbar" style="justify-content:space-between;border-bottom:1px solid var(--border);padding-bottom:8px;">
      <div class="toolbar">
        <strong style="color:var(--accent);font-size:14px;">🗺 انتخاب باکس راهپله روی پلان ETABS</strong>
        <div class="field"><label>طبقه:</label><select id="stPlanStory" onchange="StairUI.loadPlan(false)"></select></div>
        <button class="btn btn-sm btn-primary" id="btnStToolBox" onclick="StairUI.setPickTool('BOX')">⬚ ابزار انتخاب باکس (درگ چپ)</button>
        <button class="btn btn-sm" id="btnStToolPan" onclick="StairUI.setPickTool('PAN')">✋ جابجایی پلان (یا راست‌کلیک)</button>
        <button class="btn btn-sm" onclick="StairUI.zoomPlanModal(0.75)">+ زوم</button>
        <button class="btn btn-sm" onclick="StairUI.zoomPlanModal(1.30)">− زوم</button>
        <button class="btn btn-sm" onclick="StairUI.resetPlanModal()">⟲ نمای کل پلان</button>
      </div>
      <button class="btn btn-sm btn-danger" onclick="StairUI.closePlanModal()">✕ بستن</button>
    </div>
    <div id="stModalPlanHost" class="svg-box" style="flex:1;min-height:0;width:100%;"></div>
    <div class="toolbar" style="justify-content:space-between;font-size:11.5px;color:var(--muted);">
      <span id="stModalLiveCoords" class="ltr" style="color:var(--accent);font-weight:700;">اسکرول ماوس = زوم دقیق | راست‌کلیک = جابجایی (Pan) | درگ چپ = رسم باکس پله (اسنپ مغناطیسی به ستون‌ها و گره‌های تیر)</span>
      <span>نقطه سبز = اسنپ قفل‌شده | مربع نارنجی = ستون | خط آبی = تیر گیردار</span>
    </div>
  </div>
</div>
'''


def _patch_html(text: str):
    notes = []
    pat_pane = re.compile(
        r'          <div id="st-plan" class="subtab-pane active">[\s\S]*?(?=\n          <div id="st-loads" class="subtab-pane">)',
        re.MULTILINE,
    )
    if 'id="stEdRampL"' not in text and pat_pane.search(text):
        text = pat_pane.sub(lambda _: NEW_ST_PLAN_PANE + "\n", text, count=1)
        notes.append("replaced cluttered st-plan with clean auto-balancing UI")

    if 'id="stPlanModal"' not in text:
        anchor = "<!-- پنجره مودال دیباگ -->"
        if anchor in text:
            text = text.replace(anchor, PLAN_MODAL_HTML + "\n" + anchor, 1)
            notes.append("added Fullscreen Interactive Plan Picker Modal")
    return text, notes


def main() -> None:
    print("=" * 76)
    print("بهینه‌سازی کامل UI راهپله (پنجره تمام‌صفحه پلان + زوم/اسنپ + خودتنظیم + سه‌رمپه)")
    print("=" * 76)
    patch_file("design/staircase/models.py", _patch_models, check_python=True)
    patch_file("design/staircase/geometry_loads.py", _patch_geometry, check_python=True)
    patch_file("ui_web/backend_api.py", _patch_backend, check_python=True)
    patch_file("ui_web/assets/index.html", _patch_html, check_python=False)
    print("=" * 76)
    print("تمام! حالا 'python main.py' را اجرا کرده و دکمه «🗺 انتخاب باکس پله روی پلان ETABS» را بزنید.")


if __name__ == "__main__":
    main()