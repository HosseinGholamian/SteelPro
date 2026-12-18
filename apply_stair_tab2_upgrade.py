# -*- coding: utf-8 -*-
"""
apply_stair_tab2_upgrade.py
۱. پشتیبانی از «پاگرد طبقه خارج از بازشو (روی دال راهرو)» در موتور معماری و تب ۱
۲. بازطراحی گرافیکی تب ۲ با شماتیک زنده نیمرخ لایه‌ها، نوار سهم وزنی، جدول یکپارچه فارسی و شماتیک سطوح بارگیر ETABS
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

    bak = p.with_suffix(p.suffix + ".t2up.bak")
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


# ==============================================================================
# ۱. اصلاح geometry_loads.py برای «پاگرد طبقه خارج از بازشو (روی دال راهرو)»
# ==============================================================================
def _patch_geometry(text: str):
    notes = []

    old_avail = (
        "    if lf_ov > 0 and lm_ov > 0:\n"
        "        avail_L_ramp = max(0.5, L_box - lf_ov - lm_ov)\n"
        "    elif lf_ov > 0:\n"
        "        avail_L_ramp = max(0.5, L_box - lf_ov - min_land_req)\n"
        "    elif lm_ov > 0:\n"
        "        avail_L_ramp = max(0.5, L_box - lm_ov - min_land_req)\n"
        "    else:\n"
        "        avail_L_ramp = max(0.5, L_box - (0.0 if nf_cnt == 1 else 2.0 * min_land_req))"
    )
    new_avail = (
        "    floor_outside = bool(cfg.floor_landing_built_with_slab)\n"
        "    n_landings_in_box = 0 if nf_cnt == 1 else (1 if floor_outside else 2)\n"
        "    if floor_outside:\n"
        "        lf_ov = 0.0\n"
        "    if lf_ov > 0 and lm_ov > 0:\n"
        "        avail_L_ramp = max(0.5, L_box - lf_ov - lm_ov)\n"
        "    elif lf_ov > 0:\n"
        "        avail_L_ramp = max(0.5, L_box - lf_ov - min_land_req)\n"
        "    elif lm_ov > 0:\n"
        "        avail_L_ramp = max(0.5, L_box - lm_ov - (0.0 if floor_outside else min_land_req))\n"
        "    else:\n"
        "        avail_L_ramp = max(0.5, L_box - n_landings_in_box * min_land_req)"
    )
    if "floor_outside = bool(cfg.floor_landing_built_with_slab)" not in text and old_avail in text:
        text = text.replace(old_avail, new_avail, 1)
        notes.append("handled floor_landing_built_with_slab in avail_L_ramp")

    old_rem = (
        "    elif nf_cnt == 2:\n"
        "        if lf_ov > 0 and lm_ov > 0:\n"
        "            l_floor, l_mid = round(lf_ov, 3), round(lm_ov, 3)\n"
        "        elif lf_ov > 0:\n"
        "            l_floor = round(lf_ov, 3)\n"
        '            l_mid = round(min(max(flight_w, 1.20), max(0.0, rem_L - l_floor)) if fit_mode == "OPTIMAL" else max(0.0, rem_L - l_floor), 3)\n'
        "        elif lm_ov > 0:\n"
        "            l_mid = round(lm_ov, 3)\n"
        '            l_floor = round(min(max(flight_w, 1.20), max(0.0, rem_L - l_mid)) if fit_mode == "OPTIMAL" else max(0.0, rem_L - l_mid), 3)\n'
        '        elif fit_mode == "OPTIMAL":\n'
        "            t_land = round(max(flight_w, 1.20), 2)\n"
        "            if rem_L >= 2.0 * t_land:\n"
        "                l_floor = l_mid = t_land\n"
        "            else:\n"
        "                l_floor = round(rem_L * 0.5, 3)\n"
        "                l_mid = round(max(0.0, rem_L - l_floor), 3)\n"
        "        else:\n"
        "            l_floor = round(rem_L * 0.5, 3)\n"
        "            l_mid = round(max(0.0, rem_L - l_floor), 3)"
    )
    new_rem = (
        "    elif nf_cnt == 2:\n"
        "        if floor_outside:\n"
        "            l_floor = 0.0\n"
        "            if lm_ov > 0:\n"
        "                l_mid = round(lm_ov, 3)\n"
        '            elif fit_mode == "OPTIMAL":\n'
        "                t_land = round(max(flight_w, 1.25), 2)\n"
        "                l_mid = t_land if rem_L >= t_land else round(rem_L, 3)\n"
        "            else:\n"
        "                l_mid = round(rem_L, 3)\n"
        "        elif lf_ov > 0 and lm_ov > 0:\n"
        "            l_floor, l_mid = round(lf_ov, 3), round(lm_ov, 3)\n"
        "        elif lf_ov > 0:\n"
        "            l_floor = round(lf_ov, 3)\n"
        '            l_mid = round(min(max(flight_w, 1.20), max(0.0, rem_L - l_floor)) if fit_mode == "OPTIMAL" else max(0.0, rem_L - l_floor), 3)\n'
        "        elif lm_ov > 0:\n"
        "            l_mid = round(lm_ov, 3)\n"
        '            l_floor = round(min(max(flight_w, 1.20), max(0.0, rem_L - l_mid)) if fit_mode == "OPTIMAL" else max(0.0, rem_L - l_mid), 3)\n'
        '        elif fit_mode == "OPTIMAL":\n'
        "            t_land = round(max(flight_w, 1.20), 2)\n"
        "            if rem_L >= 2.0 * t_land:\n"
        "                l_floor = l_mid = t_land\n"
        "            else:\n"
        "                l_floor = round(rem_L * 0.5, 3)\n"
        "                l_mid = round(max(0.0, rem_L - l_floor), 3)\n"
        "        else:\n"
        "            l_floor = round(rem_L * 0.5, 3)\n"
        "            l_mid = round(max(0.0, rem_L - l_floor), 3)"
    )
    if old_rem in text:
        text = text.replace(old_rem, new_rem, 1)
        notes.append("allocated full remaining length to L_mid when floor landing is on corridor slab")

    old_chk = (
        '        CheckItem("حداقل عرض پاگرد (≥ عرض رمپ)", "4-5-1-7-4", round(flight_w * 100, 1), round(min(l_floor, l_mid) * 100, 1) if nf_cnt >= 2 else round(flight_w * 100, 1), "cm", f"L_floor={l_floor*100:.0f}, L_mid={l_mid*100:.0f} cm", passed=(nf_cnt == 1 or min(l_floor, l_mid) >= flight_w - 0.05)),'
    )
    new_chk = (
        '        CheckItem("حداقل عرض پاگرد (≥ عرض رمپ)", "4-5-1-7-4", round(flight_w * 100, 1), round((l_mid if floor_outside else min(l_floor, l_mid)) * 100, 1) if nf_cnt >= 2 else round(flight_w * 100, 1), "cm", f"پاگرد طبقه روی دال سقف | L_mid={l_mid*100:.0f} cm" if floor_outside else f"L_floor={l_floor*100:.0f}, L_mid={l_mid*100:.0f} cm", passed=(nf_cnt == 1 or (l_mid if floor_outside else min(l_floor, l_mid)) >= flight_w - 0.05)),'
    )
    if old_chk in text:
        text = text.replace(old_chk, new_chk, 1)
        notes.append("updated landing width check for floor-landing-outside-opening")

    old_warn = (
        '    if used_L > L_box + 0.02 or (nf_cnt >= 2 and min(l_floor, l_mid) < flight_w - 0.05):\n'
        '        min_need_L = round(ramp_horiz_m + 2.0 * max(flight_w, min_fw), 2)\n'
        '        warnings.append(f"طول باکس ({L_box:.2f}m) برای این ارتفاع کم است؛ حداقل طول پیشنهادی {min_need_L:.2f}m است (یا چیدمان سه‌رمپه را امتحان کنید).")'
    )
    new_warn = (
        '    land_ok_flag = True if nf_cnt == 1 else ((l_mid if floor_outside else min(l_floor, l_mid)) >= flight_w - 0.05)\n'
        '    if used_L > L_box + 0.02 or not land_ok_flag:\n'
        '        min_need_L = round(ramp_horiz_m + n_landings_in_box * max(flight_w, min_fw), 2)\n'
        '        hint = "اگر پاگرد تراز طبقه بیرون از بازشو (روی دال راهرو) است، تیک «پاگرد طبقه خارج از بازشو» را بزنید تا کل فضا به پاگرد میانی برسد." if not floor_outside else "چیدمان سه‌رمپه را امتحان کنید."\n'
        '        warnings.append(f"طول باکس ({L_box:.2f}m) برای این ارتفاع کم است (حداقل {min_need_L:.2f}m). {hint}")'
    )
    if old_warn in text:
        text = text.replace(old_warn, new_warn, 1)
        notes.append("improved warning with actionable corridor-slab hint")

    return text, notes


# ==============================================================================
# ۲. بازطراحی مدرن و بدون بریدگی زیرتب ۲ + افزودن تیک پاگرد راهرو به زیرتب ۱
# ==============================================================================
NEW_ST_LOADS_PANE = '''          <div id="st-loads" class="subtab-pane">
            <div class="kpi-row" style="margin-bottom:10px;">
              <div class="kpi info"><div class="k-lbl">بار مرده رمپ شیبدار (با شمشیری)</div><div class="k-val" id="kpiStRampD">-</div></div>
              <div class="kpi"><div class="k-lbl">بار مرده پاگرد افقی</div><div class="k-val" id="kpiStLandD">-</div></div>
              <div class="kpi warn"><div class="k-lbl">بار زنده مبحث ۶ (قابل کاهش)</div><div class="k-val" id="kpiStLive">-</div></div>
              <div class="kpi ok"><div class="k-lbl">بار ضریب‌دار هر شمشیری (رمپ)</div><div class="k-val" id="kpiStQuStr">-</div></div>
            </div>

            <div class="toolbar" style="justify-content:space-between;background:var(--bg);border:1px solid var(--border);border-radius:9px;padding:7px 11px;margin-bottom:10px;">
              <div class="toolbar">
                <div class="field"><label>بار زنده (kN/m²):</label><input type="number" step="0.5" id="stLiveLoad" value="5.0" class="ltr" style="width:62px;" onchange="StairUI.previewArchitecture(false)" /></div>
                <label class="chk"><input type="checkbox" id="stLandWithSlab" onchange="StairUI.syncFloorLandingFlag(this.checked)" /> پاگرد طبقه روی دال راهرو</label>
                <label class="chk"><input type="checkbox" id="stIncludeEye" checked onchange="StairUI.previewArchitecture(false)" /> لحاظ چشم پله جهت اطمینان</label>
                <label class="chk"><input type="checkbox" id="stSameLoad" onchange="StairUI.previewArchitecture(false)" /> اعمال بار رمپ برای پاگرد</label>
              </div>
              <div class="toolbar">
                <button class="btn btn-sm btn-primary" onclick="StairUI.addCustomLayer()">+ افزودن لایه مصالح</button>
                <button class="btn btn-sm" onclick="StairUI.loadDefaultLayers(true)">↺ پیش‌فرض سیستم سقف</button>
              </div>
            </div>

            <div class="grid-5-7" style="margin-bottom:10px;">
              <div style="display:flex;flex-direction:column;gap:8px;">
                <div style="display:flex;justify-content:space-between;align-items:center;">
                  <strong style="font-size:12px;color:var(--accent);">شماتیک زنده نیمرخ دیتیل لایه‌های پله</strong>
                  <span id="stDetailDeckBadge" class="pill info">عرشه فولادی</span>
                </div>
                <div id="stDetailSectionSvg" class="svg-box" style="height:260px;"></div>
                <div style="background:var(--bg);border:1px solid var(--border);border-radius:8px;padding:8px 10px;">
                  <div style="font-size:11px;color:var(--muted);margin-bottom:5px;display:flex;justify-content:space-between;">
                    <span>توزیع درصدی بار مرده رمپ شیبدار:</span>
                    <span id="stDeadTotalMini" class="ltr" style="color:var(--accent);font-weight:800;">-</span>
                  </div>
                  <div id="stLoadStackedBar" style="height:14px;border-radius:6px;overflow:hidden;display:flex;background:var(--bg-elev);"></div>
                  <div id="stLoadLegend" style="display:flex;flex-wrap:wrap;gap:8px;margin-top:6px;font-size:10.5px;color:var(--muted);"></div>
                </div>
              </div>

              <div style="display:flex;flex-direction:column;gap:6px;">
                <div style="font-size:12px;font-weight:700;color:var(--text);">جدول یکپارچه ویرایش لایه‌ها و محاسبه آنی بار مرده</div>
                <div class="table-wrap" style="max-height:345px;">
                  <table style="font-size:11.5px;">
                    <thead>
                      <tr>
                        <th style="width:26px;">#</th>
                        <th style="width:32px;">فعال</th>
                        <th>نام لایه مصالح</th>
                        <th style="width:76px;">نقش لایه</th>
                        <th style="width:66px;">ضخامت cm</th>
                        <th style="width:70px;">γ یا kg/m²</th>
                        <th style="width:52px;">ضریب</th>
                        <th style="width:68px;">رمپ kg/m²</th>
                        <th style="width:32px;"></th>
                      </tr>
                    </thead>
                    <tbody id="tblStLayersBody"></tbody>
                  </table>
                </div>
                <div style="font-size:10.8px;color:var(--muted);" id="stSteelWeightNote"></div>
              </div>
            </div>

            <div class="card" style="background:var(--bg);padding:10px;">
              <div style="font-weight:800;font-size:12px;margin-bottom:8px;color:var(--accent);">خروجی آماده اعمال مستقیم در ETABS (سطوح بارگیر، بار نقطه‌ای و خطی تکیه‌گاه‌ها)</div>
              <div class="grid-5-7">
                <div id="stEtabsTribSvg" class="svg-box" style="height:150px;"></div>
                <div class="table-wrap" style="max-height:150px;">
                  <table>
                    <thead><tr><th>شناسه</th><th>تکیه‌گاه</th><th>مساحت</th><th>نقطه‌ای D/L (kN)</th><th>خطی D/L (kN/m)</th><th>توضیح ETABS</th></tr></thead>
                    <tbody id="tblStSupportsEtabs"></tbody>
                  </table>
                </div>
              </div>
            </div>
          </div>'''


def _patch_html(text: str):
    notes = []

    if 'id="stFloorOutside1"' not in text:
        old_cb = '<label class="chk"><input type="checkbox" id="stAutoBalance" checked onchange="StairUI.onParamChanged(\'rampL\')" /> محاسبه خودکار پاگردها از باقیمانده باکس</label>'
        new_cb = (
            old_cb + "\n"
            '                    <label class="chk" title="اگر باکس انتخابی فقط بازشوی پله است و پاگرد طبقه روی دال راهرو قرار دارد، این تیک را بزنید تا کل فضای باقیمانده به پاگرد میانی برسد."><input type="checkbox" id="stFloorOutside1" onchange="StairUI.syncFloorLandingFlag(this.checked)" /> پاگرد طبقه خارج از بازشو (روی دال راهرو)</label>'
        )
        if old_cb in text:
            text = text.replace(old_cb, new_cb, 1)
            notes.append("added stFloorOutside1 checkbox in Tab 1")

    pat_loads = re.compile(
        r'          <div id="st-loads" class="subtab-pane">[\s\S]*?(?=\n          <div id="st-struct" class="subtab-pane">)',
        re.MULTILINE,
    )
    if 'id="stDetailSectionSvg"' not in text and pat_loads.search(text):
        text = pat_loads.sub(lambda _: NEW_ST_LOADS_PANE + "\n", text, count=1)
        notes.append("redesigned Tab 2 with Live Detail SVG + Unified Persian Table + ETABS Tributary SVG")

    return text, notes


# ==============================================================================
# ۳. ارتقای ui_web/assets/stair_ui.js
# ==============================================================================
NEW_LOADS_JS = r'''  // =========================================================================
  // ویرایشگر یکپارچه لایه‌های بار مرده + شماتیک زنده نیمرخ دیتیل + سطوح بارگیر ETABS
  // =========================================================================
  function syncFloorLandingFlag(val) {
    if ($('stFloorOutside1')) $('stFloorOutside1').checked = !!val;
    if ($('stLandWithSlab')) $('stLandWithSlab').checked = !!val;
    _lastEditedField = 'reset';
    previewArchitecture(false);
  }

  const _KIND_FA = {
    TREAD_STONE:  { lbl: 'سنگ کف',     col: '#eab308' },
    RISER_STONE:  { lbl: 'سنگ پیشانی', col: '#f59e0b' },
    STEP_INFILL:  { lbl: 'پرکننده پله', col: '#fb923c' },
    SLOPED_LAYER: { lbl: 'دال / لایه', col: '#38bdf8' },
    DECK_RIB:     { lbl: 'چاله عرشه',  col: '#0ea5e9' },
    FLAT_AREA:    { lbl: 'سطحی مستقیم', col: '#a855f7' },
    LANDING_ONLY: { lbl: 'فقط پاگرد',  col: '#10b981' },
  };

  function renderLayersTable() {
    const body = $('tblStLayersBody');
    if (!body) return;
    const mapLoad = new Map();
    if (st.loadPreview && st.loadPreview.ramp_breakdown) {
      for (const r of st.loadPreview.ramp_breakdown) mapLoad.set(r.layer_id, r);
    }

    body.innerHTML = st.layers.map((ly, idx) => {
      const kInfo = _KIND_FA[ly.kind] || { lbl: ly.kind, col: '#94a3b8' };
      const bd = mapLoad.get(ly.id);
      const isFlat = (ly.kind === 'FLAT_AREA');
      const isInfill = (ly.kind === 'STEP_INFILL');
      const thickInput = isFlat || isInfill
        ? `<span style="color:var(--muted);font-size:10.5px;">${isInfill ? 'h/2 خودکار' : 'سطحی'}</span>`
        : `<input type="number" step="0.5" value="${ly.thickness_cm}" class="ltr" style="width:56px;" onchange="StairUI.editLayer(${idx}, 'thickness_cm', Number(this.value))" />`;
      const valInput = isFlat
        ? `<input type="number" step="5" value="${ly.area_load_kg_m2}" class="ltr" style="width:62px;" title="بار سطحی (kg/m²)" onchange="StairUI.editLayer(${idx}, 'area_load_kg_m2', Number(this.value))" />`
        : `<input type="number" step="50" value="${ly.density_kg_m3}" class="ltr" style="width:62px;" title="وزن مخصوص (kg/m³)" onchange="StairUI.editLayer(${idx}, 'density_kg_m3', Number(this.value))" />`;

      return `<tr style="${ly.enabled ? '' : 'opacity:0.45;'}">
        <td class="num" style="font-weight:800;color:${kInfo.col};">${idx + 1}</td>
        <td><input type="checkbox" ${ly.enabled ? 'checked' : ''} onchange="StairUI.editLayer(${idx}, 'enabled', this.checked)" /></td>
        <td><input type="text" value="${ly.name_fa}" style="width:100%;min-width:130px;font-size:11px;" onchange="StairUI.editLayer(${idx}, 'name_fa', this.value)" /></td>
        <td><span class="pill" style="background:${kInfo.col}22;color:${kInfo.col};border:1px solid ${kInfo.col}55;font-size:10px;">${kInfo.lbl}</span></td>
        <td>${thickInput}</td>
        <td>${valInput}</td>
        <td class="ltr" style="font-size:10.5px;color:var(--muted);">${bd ? bd.correction_factor : '-'}</td>
        <td class="num" style="font-weight:800;color:var(--text);">${ly.enabled && bd ? bd.load_kg_m2 : '0'}</td>
        <td><button class="btn btn-sm btn-danger" style="padding:2px 6px;" onclick="StairUI.removeLayer(${idx})" title="حذف لایه">✕</button></td>
      </tr>`;
    }).join('');
  }

  function editLayer(idx, key, val) { if (st.layers[idx]) { st.layers[idx][key] = val; previewArchitecture(false); } }
  function addCustomLayer() {
    st.layers.push({ id: 'custom_' + Date.now(), name_fa: 'لایه اندود / کفسازی اضافی', kind: 'SLOPED_LAYER', thickness_cm: 2.0, density_kg_m3: 2000, area_load_kg_m2: 0, nosing_cm: 0, apply_on_ramp: true, apply_on_landing: true, enabled: true });
    renderLayersTable(); previewArchitecture(false);
  }
  function removeLayer(idx) { st.layers.splice(idx, 1); renderLayersTable(); previewArchitecture(false); }

  function renderLoadingResults(ld) {
    if (!ld) return;
    $('kpiStRampD').textContent = `${ld.ramp_dead_total_kg_m2} kg/m²`;
    $('kpiStLandD').textContent = `${ld.landing_dead_total_kg_m2} kg/m²`;
    $('kpiStLive').textContent = `${ld.live_load_kN_m2} kN/m²`;
    $('kpiStQuStr').textContent = `${ld.q_u_ramp_per_stringer_kN_m} kN/m`;

    const deckNames = { METAL_DECK: 'عرشه فولادی', COMPOSITE: 'کامپوزیت بتنی', JACK_ARCH: 'طاق ضربی', LIGHT_STEEL: 'فلزی سبک' };
    if ($('stDetailDeckBadge')) $('stDetailDeckBadge').textContent = `${deckNames[ld.deck_system] || ld.deck_system} | شمشیری ${ld.stringer_profile_assumed}`;
    if ($('stDeadTotalMini')) $('stDeadTotalMini').textContent = `جمع کل رمپ: ${ld.ramp_dead_total_kg_m2} kg/m² (${ld.ramp_dead_total_kN_m2} kN/m²)`;
    if ($('stSteelWeightNote')) {
      $('stSteelWeightNote').innerHTML = `+ وزن معادل پروفیل‌های شمشیری (<b>${ld.stringer_profile_assumed}</b> + ۱۲٪ متعلقات اتصال): <b class="ltr" style="color:var(--accent);">${ld.ramp_steel_kg_m2} kg/m²</b> در رمپ و <b class="ltr">${ld.landing_steel_kg_m2} kg/m²</b> در پاگرد به جمع فوق اضافه شده است.`;
    }

    renderLayersTable();

    const bar = $('stLoadStackedBar'), leg = $('stLoadLegend');
    if (bar && leg && ld.ramp_breakdown) {
      const palette = ['#eab308', '#f59e0b', '#fb923c', '#38bdf8', '#0ea5e9', '#a855f7', '#ec4899', '#10b981'];
      const tot = Math.max(1, ld.ramp_dead_total_kg_m2);
      bar.innerHTML = ld.ramp_breakdown.map((r, i) => {
        const pct = Math.max(2, (r.load_kg_m2 / tot) * 100);
        const col = palette[i % palette.length];
        return `<div style="width:${pct.toFixed(1)}%;background:${col};height:100%;" title="${r.name_fa}: ${r.load_kg_m2} kg/m² (${pct.toFixed(0)}%)"></div>`;
      }).join('');
      leg.innerHTML = ld.ramp_breakdown.map((r, i) => {
        const pct = Math.round((r.load_kg_m2 / tot) * 100);
        const col = palette[i % palette.length];
        return `<span style="display:inline-flex;align-items:center;gap:4px;"><span style="width:8px;height:8px;border-radius:2px;background:${col};display:inline-block;"></span>${r.name_fa.split('(')[0].trim()} (${pct}%)</span>`;
      }).join('');
    }

    if ($('stDetailSectionSvg') && st.archPreview) {
      $('stDetailSectionSvg').innerHTML = _drawDetailSectionSvg(st.archPreview, ld);
    }
    if ($('stEtabsTribSvg') && st.archPreview) {
      $('stEtabsTribSvg').innerHTML = _drawEtabsTributarySvg(st.archPreview, ld);
    }

    $('tblStSupportsEtabs').innerHTML = (ld.supports || []).map((s) => `<tr>
      <td class="ltr" style="font-weight:700;">${s.support_id}</td><td>${s.title_fa}</td>
      <td class="num">${s.tributary_area_m2} m²</td>
      <td class="num">${s.dead_point_kN} / ${s.live_point_kN}</td>
      <td class="num" style="color:var(--accent);font-weight:700;">${s.dead_line_kN_m} / ${s.live_line_kN_m}</td>
      <td style="font-size:10.5px;color:var(--muted);">${s.etabs_note}</td>
    </tr>`).join('');
  }

  function _drawDetailSectionSvg(arch, ld) {
    const active = st.layers.filter((l) => l.enabled);
    const has = (k) => active.find((l) => l.kind === k);
    const lTread = has('TREAD_STONE'), lRiser = has('RISER_STONE'), lInfill = has('STEP_INFILL');
    const lSlab = active.find((l) => l.kind === 'SLOPED_LAYER');
    const lRib = has('DECK_RIB'), lCeil = active.find((l) => l.kind === 'FLAT_AREA' && l.area_load_kg_m2 >= 20);
    const isLight = (ld.deck_system === 'LIGHT_STEEL');
    const isJack = (ld.deck_system === 'JACK_ARCH');

    const thRad = Math.max(0.35, Math.min(0.75, (arch.slope_angle_deg || 32) * Math.PI / 180));
    const stepW = 74, stepH = Math.round(stepW * Math.tan(thRad));
    const x0 = 112, y0 = 205;
    const nx = -Math.sin(thRad), ny = Math.cos(thRad);

    const slabT = isLight ? 8 : Math.max(14, Math.min(34, (lSlab ? lSlab.thickness_cm : 10) * 2.1));
    const ribT = lRib ? Math.max(8, Math.min(18, lRib.thickness_cm * 1.4)) : 0;
    const strH = 26;

    const pA = [x0, y0], pB = [x0 + 3 * stepW, y0 - 3 * stepH];
    const off = (pt, d) => [pt[0] + nx * d, pt[1] + ny * d];

    const s1 = pA, s2 = pB, s3 = off(pB, slabT), s4 = off(pA, slabT);
    const slabFill = isLight ? '#64748b' : (isJack ? 'rgba(217,119,6,0.45)' : 'rgba(56,189,248,0.28)');
    const slabStroke = isLight ? '#cbd5e1' : (isJack ? '#f59e0b' : '#38bdf8');
    let svg = `<polygon points="${s1[0]},${s1[1]} ${s2[0]},${s2[1]} ${s3[0].toFixed(1)},${s3[1].toFixed(1)} ${s4[0].toFixed(1)},${s4[1].toFixed(1)}" fill="${slabFill}" stroke="${slabStroke}" stroke-width="1.8"/>`;

    if (lRib) {
      let ribPath = '';
      const nWaves = 7;
      for (let i = 0; i < nWaves; i++) {
        const t0 = i / nWaves, t1 = (i + 0.35) / nWaves, t2 = (i + 0.65) / nWaves, t3 = (i + 1) / nWaves;
        const lerp = (t, d) => [pA[0] + (pB[0] - pA[0]) * t + nx * d, pA[1] + (pB[1] - pA[1]) * t + ny * d];
        const q0 = lerp(t0, slabT), q1 = lerp(t1, slabT + ribT), q2 = lerp(t2, slabT + ribT), q3 = lerp(t3, slabT);
        ribPath += (i === 0 ? `M ${q0[0].toFixed(1)} ${q0[1].toFixed(1)}` : '') + ` L ${q1[0].toFixed(1)} ${q1[1].toFixed(1)} L ${q2[0].toFixed(1)} ${q2[1].toFixed(1)} L ${q3[0].toFixed(1)} ${q3[1].toFixed(1)}`;
      }
      svg += `<path d="${ribPath}" fill="rgba(14,165,233,0.22)" stroke="#ef4444" stroke-width="2.2"/>`;
    }

    const dTop = slabT + ribT;
    const b1 = off(pA, dTop), b2 = off(pB, dTop), b3 = off(pB, dTop + strH), b4 = off(pA, dTop + strH);
    svg += `<polygon points="${b1[0].toFixed(1)},${b1[1].toFixed(1)} ${b2[0].toFixed(1)},${b2[1].toFixed(1)} ${b3[0].toFixed(1)},${b3[1].toFixed(1)} ${b4[0].toFixed(1)},${b4[1].toFixed(1)}" fill="rgba(30,64,175,0.45)" stroke="#60a5fa" stroke-width="1.8"/>`;
    const mStr = [(b1[0] + b2[0] + b3[0] + b4[0]) / 4, (b1[1] + b2[1] + b3[1] + b4[1]) / 4];
    svg += `<text x="${mStr[0].toFixed(1)}" y="${mStr[1].toFixed(1)}" text-anchor="middle" fill="#e2e8f0" font-size="9.5" font-weight="800" font-family="Consolas" transform="rotate(${(-arch.slope_angle_deg).toFixed(1)} ${mStr[0].toFixed(1)} ${mStr[1].toFixed(1)})">${ld.stringer_profile_assumed}</text>`;

    if (lCeil) {
      const c1 = off(pA, dTop + strH + 6), c2 = off(pB, dTop + strH + 6);
      svg += `<line x1="${c1[0].toFixed(1)}" y1="${c1[1].toFixed(1)}" x2="${c2[0].toFixed(1)}" y2="${c2[1].toFixed(1)}" stroke="#a855f7" stroke-width="2.8" stroke-dasharray="6,3"/>`;
    }

    const tSt = lTread ? Math.max(4, Math.min(10, lTread.thickness_cm * 2.2)) : 0;
    const tRs = lRiser ? Math.max(3, Math.min(7, lRiser.thickness_cm * 2.2)) : 0;
    for (let i = 0; i < 3; i++) {
      const sx = x0 + i * stepW, sy = y0 - i * stepH;
      if (lInfill) {
        svg += `<polygon points="${sx},${sy} ${sx},${sy - stepH} ${sx + stepW},${sy - stepH}" fill="rgba(251,146,60,0.34)" stroke="#fb923c" stroke-width="1.2"/>`;
      }
      if (lRiser) {
        svg += `<rect x="${(sx - tRs).toFixed(1)}" y="${sy - stepH}" width="${tRs.toFixed(1)}" height="${stepH}" fill="#f59e0b" stroke="#78350f" stroke-width="0.8"/>`;
      }
      if (lTread) {
        svg += `<rect x="${(sx - tRs - 5).toFixed(1)}" y="${(sy - stepH - tSt).toFixed(1)}" width="${(stepW + tRs + 5).toFixed(1)}" height="${tSt.toFixed(1)}" fill="#eab308" stroke="#713f12" stroke-width="0.9"/>`;
      }
    }

    const tags = [
      lTread ? { y: 28, col: '#eab308', txt: `سنگ کف (${lTread.thickness_cm}cm)` } : null,
      lRiser ? { y: 46, col: '#f59e0b', txt: `پیشانی (${lRiser.thickness_cm}cm)` } : null,
      lInfill ? { y: 64, col: '#fb923c', txt: `پرکننده مثلثی (h=${arch.riser_h_cm}cm)` } : null,
      lSlab ? { y: 82, col: '#38bdf8', txt: `دال/لایه (${lSlab.thickness_cm}cm)` } : null,
      lRib ? { y: 100, col: '#ef4444', txt: `ورق عرشه موج ${lRib.thickness_cm}cm` } : null,
      lCeil ? { y: 118, col: '#a855f7', txt: `سقف کاذب (${lCeil.area_load_kg_m2} kg/m²)` } : null,
    ].filter(Boolean);

    const callouts = tags.map((t) =>
      `<rect x="10" y="${t.y - 9}" width="8" height="8" rx="2" fill="${t.col}"/><text x="23" y="${t.y - 2}" fill="var(--text)" font-size="9.5" font-family="Tahoma">${t.txt}</text>`
    ).join('');

    return `<svg viewBox="0 0 430 250">
      <rect width="430" height="250" fill="var(--canvas-bg)"/>
      ${svg}
      ${callouts}
      <text x="418" y="239" text-anchor="end" fill="#10b981" font-size="10" font-weight="800" font-family="Consolas">θ=${arch.slope_angle_deg}° | 1/cosθ=${arch.inv_cos_theta} | D_ramp=${ld.ramp_dead_total_kg_m2} kg/m²</text>
    </svg>`;
  }

  function _drawEtabsTributarySvg(arch, ld) {
    const s1 = ld.supports[0], s2 = ld.supports[1];
    return `<svg viewBox="0 0 360 142">
      <rect width="360" height="142" fill="var(--canvas-bg)"/>
      <rect x="44" y="26" width="132" height="86" fill="rgba(56,189,248,0.22)" stroke="#38bdf8" stroke-width="1.8"/>
      <rect x="176" y="26" width="140" height="86" fill="rgba(249,115,22,0.22)" stroke="#f97316" stroke-width="1.8"/>
      <line x1="44" y1="22" x2="44" y2="116" stroke="#38bdf8" stroke-width="5"/>
      <line x1="316" y1="22" x2="316" y2="116" stroke="#f97316" stroke-width="5"/>
      <line x1="176" y1="22" x2="176" y2="116" stroke="#94a3b8" stroke-dasharray="4,3"/>
      <text x="110" y="64" text-anchor="middle" fill="#38bdf8" font-size="10.5" font-weight="800" font-family="Consolas">SUP-FLOOR</text>
      <text x="110" y="81" text-anchor="middle" fill="var(--text)" font-size="9.5" font-family="Consolas">${s1 ? `D=${s1.dead_line_kN_m} | L=${s1.live_line_kN_m} kN/m` : '-'}</text>
      <text x="246" y="64" text-anchor="middle" fill="#fb923c" font-size="10.5" font-weight="800" font-family="Consolas">SUP-MID</text>
      <text x="246" y="81" text-anchor="middle" fill="var(--text)" font-size="9.5" font-family="Consolas">${s2 ? `D=${s2.dead_line_kN_m} | L=${s2.live_line_kN_m} kN/m` : '-'}</text>
      <text x="180" y="133" text-anchor="middle" fill="var(--muted)" font-size="9.5" font-family="Consolas">Tributary Areas on W=${arch.used_width_m || arch.box_width_clear_m}m (ETABS)</text>
    </svg>`;
  }'''


def _patch_stair_js(text: str):
    notes = []
    pat = re.compile(
        r"  // =========================================================================\n  // ویرایشگر لایه‌های بار مرده، طراحی سازه‌ای و ۵ تیپ اتصال[\s\S]*?(?=\n  async function confirmAndRunFullDesign\()",
        re.MULTILINE,
    )
    if "_drawDetailSectionSvg" not in text and pat.search(text):
        text = pat.sub(lambda _: NEW_LOADS_JS + "\n\n", text, count=1)
        notes.append("installed Live Detail SVG + Stacked Bar + ETABS Tributary SVG + syncFloorLandingFlag")

    if "syncFloorLandingFlag," not in text:
        text = text.replace(
            "    confirmAndRunFullDesign, selectConnView,",
            "    syncFloorLandingFlag, confirmAndRunFullDesign, selectConnView,",
            1,
        )
        notes.append("exported syncFloorLandingFlag in StairUI")
    return text, notes


def main() -> None:
    print("=" * 76)
    print("اصلاح کنترل پاگرد بازشو + بازطراحی گرافیکی تب ۲ با شماتیک زنده دیتیل")
    print("=" * 76)
    patch_file("design/staircase/geometry_loads.py", _patch_geometry, check_python=True)
    patch_file("ui_web/assets/index.html", _patch_html, check_python=False)
    patch_file("ui_web/assets/stair_ui.js", _patch_stair_js, check_python=False)
    print("=" * 76)
    print("تمام! حالا 'python main.py' را اجرا کنید.")


if __name__ == "__main__":
    main()