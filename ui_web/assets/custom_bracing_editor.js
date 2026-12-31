/* ui_web/assets/custom_bracing_editor.js
 * فاز ۸-۵: ادیتور تخصصی خانواده ۸ام «مهاربند و ورق گاست (BRACING_GUSSET)» در صفحه تیپ‌بندی روی پلان
 * شامل: ویرایش ضخامت گاست، وجوه تیر/ستون، جوش‌ها، آرایش پیچ‌ها، سوییچ Fly-Brace/Web Stiffener،
 * پیش‌نمایش ۳بعدی زنده (Bracing3D)، کنترل دسته‌ای با ETABS و تزریق مستقیم به DXF و Tekla.
 */
window.CustomBracingEditor = (() => {
  const $ = (id) => document.getElementById(id);

  let _type = null;
  let _spec = null;
  let _planData = null;

  function _toast(msg, kind = 'ok') {
    if (window.App && typeof window.App.toast === 'function') {
      window.App.toast(msg, kind);
      return;
    }
    const box = $('toastBox');
    if (!box) return;
    box.textContent = msg;
    box.className = 'toast show ' + (kind === 'err' ? 'err' : 'ok');
    clearTimeout(box._t);
    box._t = setTimeout(() => box.classList.remove('show'), 4000);
  }

  async function _call(fn, args = [], busyMsg = '') {
    if (!window.pywebview || !window.pywebview.api || !window.pywebview.api[fn]) {
      _toast('ارتباط با هسته پایتون برقرار نیست.', 'err');
      return null;
    }
    const bEl = $('busyIndicator'), bTxt = $('busyText');
    if (busyMsg && bEl) bEl.classList.add('busy');
    if (busyMsg && bTxt) bTxt.textContent = busyMsg;
    try {
      const res = await window.pywebview.api[fn](...args);
      if (!res || !res.ok) {
        _toast('✖ ' + ((res && res.error) || 'خطا در عملیات تیپ مهاربند'), 'err');
        return null;
      }
      return res.data;
    } catch (e) {
      _toast('✖ خطا: ' + e, 'err');
      return null;
    } finally {
      if (busyMsg && bEl) bEl.classList.remove('busy');
      if (busyMsg && bTxt) bTxt.textContent = 'آماده به کار';
    }
  }

  function _defaultSpec(subType) {
    const st = String(subType || 'SCBF_WELDED').toUpperCase();
    const isBolt = st.includes('BOLT');
    const sys = st.includes('OCBF') ? 'OCBF' : (st.includes('EBF') ? 'EBF' : 'SCBF');
    return {
      seismic_system: sys,
      conn_method: isBolt ? 'BOLTED' : 'WELDED',
      gusset_to_col_method: isBolt ? 'BOLTED_2L' : 'WELDED',
      topology_kind: 'AUTO',
      plate_steel: 'ST37',
      electrode_grade: 'E70',
      t_gusset_mm: 20,
      L_beam_mm: 620,
      L_col_mm: 500,
      aw_brace_mm: 8,
      L_weld_brace_mm: 380,
      aw_beam_mm: 10,
      aw_col_mm: 8,
      bolt_grade: '10.9',
      bolt_name: 'M22',
      bolt_mode: 'BEARING_N',
      bolt_rows_flange: 5,
      bolt_rows_web: 2,
      col_bolt_rows: 6,
      omega_0: 2.0,
      enforce_2t_clearance: true,
      apply_richard_1_4: true,
      detail_style: 'AUTO',
      enable_fly_brace: true,
      enable_web_stiffener: true,
    };
  }

  function _num(id, def) {
    const el = $(id);
    if (!el) return def;
    const v = parseFloat(el.value);
    return Number.isFinite(v) ? v : def;
  }
  function _val(id, def) { const el = $(id); return el ? el.value : def; }
  function _chk(id, def) { const el = $(id); return el ? !!el.checked : def; }

  function _readForm() {
    return {
      seismic_system: _val('cbeSys', 'SCBF'),
      conn_method: _val('cbeConnM', 'WELDED'),
      gusset_to_col_method: _val('cbeColM', 'WELDED'),
      topology_kind: _val('cbeTopo', 'AUTO'),
      plate_steel: _val('cbeSteel', 'ST37'),
      electrode_grade: _val('cbeElec', 'E70'),
      t_gusset_mm: _num('cbeTg', 20),
      L_beam_mm: _num('cbeLb', 620),
      L_col_mm: _num('cbeLc', 500),
      aw_brace_mm: _num('cbeAwBr', 8),
      L_weld_brace_mm: _num('cbeLBr', 380),
      aw_beam_mm: _num('cbeAwB', 10),
      aw_col_mm: _num('cbeAwC', 8),
      bolt_grade: _val('cbeBoltG', '10.9'),
      bolt_name: _val('cbeBoltN', 'M22'),
      bolt_mode: _val('cbeBoltMode', 'BEARING_N'),
      bolt_rows_flange: Math.round(_num('cbeRowsF', 5)),
      bolt_rows_web: Math.round(_num('cbeRowsW', 2)),
      col_bolt_rows: Math.round(_num('cbeRowsC', 6)),
      omega_0: _num('cbeOm0', 2.0),
      enforce_2t_clearance: _chk('cbe2t', true),
      apply_richard_1_4: _chk('cbeRich', true),
      detail_style: _val('cbeStyle', 'AUTO'),
      enable_fly_brace: _chk('cbeFly', true),
      enable_web_stiffener: _chk('cbeStiff', true),
    };
  }

  function _guessRefBrace() {
    if (!_planData || !_type) return { section: 'BOX200x10', angle_deg: 45 };
    const mids = new Set(_type.member_ids || []);
    const found = (_planData.braces || []).find((b) => mids.has(b.id)) || (_planData.braces || [])[0];
    return {
      section: (found && found.section) ? found.section : 'BOX200x10',
      angle_deg: (found && found.angle_deg) ? found.angle_deg : 45,
    };
  }

  function updatePreview(govRes = null) {
    if (!window.Bracing3D || !$('cbePreviewHost')) return;
    const sp = _spec || _readForm();
    const ref = _guessRefBrace();
    const dObj = govRes || {
      brace_section: ref.section,
      seismic_system: sp.seismic_system,
      conn_method: sp.conn_method,
      gusset_to_col_method: sp.gusset_to_col_method,
      topology_kind: sp.topology_kind === 'AUTO' ? 'CORNER' : sp.topology_kind,
      plate_steel: sp.plate_steel,
      electrode_grade: sp.electrode_grade,
      gusset_thickness_mm: sp.t_gusset_mm,
      L_beam_mm: sp.L_beam_mm,
      L_col_mm: sp.L_col_mm,
      weld_aw_mm: sp.aw_brace_mm,
      weld_length_mm: sp.L_weld_brace_mm,
      aw_beam_mm: sp.aw_beam_mm,
      aw_col_mm: sp.aw_col_mm,
      hinge_clearance_2t_mm: sp.enforce_2t_clearance ? (2 * sp.t_gusset_mm) : 0,
      bolt_name: sp.bolt_name,
      bolt_grade: sp.bolt_grade,
      bolt_d_mm: parseInt(String(sp.bolt_name || 'M22').replace(/\D/g, ''), 10) || 22,
      flange_bolt_rows: sp.bolt_rows_flange,
      col_bolt_rows: sp.col_bolt_rows,
      col_t_plate_mm: Math.max(15, sp.t_gusset_mm),
      theta_from_vert_deg: ref.angle_deg,
      t_demand_kN: 1800,
      c_demand_kN: 1400,
      whitmore_width_mm: Math.round(sp.L_weld_brace_mm * 1.15 + 220),
      detail_style: sp.detail_style || 'AUTO',
    };
    dObj.detail_style = sp.detail_style || 'AUTO';
    Bracing3D.showGusset('cbePreviewHost', dObj);
  }

  function onFieldEdit() {
    _spec = _readForm();
    const isB = _spec.conn_method !== 'WELDED';
    if ($('cbeBoltRow')) $('cbeBoltRow').style.display = isB ? 'grid' : 'none';
    updatePreview();
  }

  function render(slot, typeObj, planData) {
    _type = typeObj;
    _planData = planData;
    _spec = { ..._defaultSpec(typeObj.sub_type), ...(typeObj.spec || {}) };
    const sp = _spec;
    const aud = typeObj.audit_summary || {};
    const isLock = (typeObj.mode === 'AS_SPECIFIED');
    const audBadge = aud.checked_count
      ? `<span class="pill ${aud.is_ok ? 'ok' : 'bad'}">${aud.is_ok ? '✔ OK' : '✖ NG'} | D/C=${aud.max_dcr} (${aud.ok_count}/${aud.checked_count})</span>`
      : `<span class="pill ${isLock ? 'warn' : 'info'}">${isLock ? '🔒 مصوب CAD/Tekla' : '🔍 آماده کنترل'}</span>`;

    slot.innerHTML = `
      <div style="display:flex;flex-direction:column;gap:8px;font-size:11.5px;">
        <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:6px;">
          <strong>⚙️ ادیتور مهندسی مهاربند و گاست: <span class="ltr">${typeObj.type_id}</span> (${typeObj.member_count || 0} مهاربند)</strong>
          ${audBadge}
        </div>

        <div id="cbePreviewHost" class="svg-box" style="height:240px;min-height:220px;"></div>

        <div style="display:grid;grid-template-columns:repeat(3,1fr);gap:6px;">
          <div class="field"><label>سیستم:</label>
            <select id="cbeSys" onchange="CustomBracingEditor.onFieldEdit()">
              ${['SCBF', 'OCBF', 'EBF', 'NON_SEISMIC'].map((v) => `<option value="${v}" ${sp.seismic_system === v ? 'selected' : ''}>${v}</option>`).join('')}
            </select>
          </div>
          <div class="field"><label>اجرا:</label>
            <select id="cbeConnM" onchange="CustomBracingEditor.onFieldEdit()">
              <option value="WELDED" ${sp.conn_method === 'WELDED' ? 'selected' : ''}>جوشی</option>
              <option value="BOLTED" ${sp.conn_method === 'BOLTED' ? 'selected' : ''}>پیچی</option>
            </select>
          </div>
          <div class="field"><label>وجه ستون:</label>
            <select id="cbeColM" onchange="CustomBracingEditor.onFieldEdit()">
              <option value="WELDED" ${sp.gusset_to_col_method === 'WELDED' ? 'selected' : ''}>جوش دوطرفه</option>
              <option value="BOLTED_2L" ${sp.gusset_to_col_method === 'BOLTED_2L' ? 'selected' : ''}>پیچی 2L</option>
              <option value="BOLTED_T_PLATE" ${sp.gusset_to_col_method === 'BOLTED_T_PLATE' ? 'selected' : ''}>سپری T-Plate</option>
            </select>
          </div>
          <div class="field"><label>توپولوژی:</label>
            <select id="cbeTopo" onchange="CustomBracingEditor.onFieldEdit()">
              <option value="AUTO" ${sp.topology_kind === 'AUTO' ? 'selected' : ''}>خودکار مدل</option>
              <option value="CORNER" ${sp.topology_kind === 'CORNER' ? 'selected' : ''}>گوشه تیر-ستون</option>
              <option value="CHEVRON" ${sp.topology_kind === 'CHEVRON' ? 'selected' : ''}>شورون ۷/۸</option>
              <option value="COL_ONLY" ${sp.topology_kind === 'COL_ONLY' ? 'selected' : ''}>فقط ستون (۱۵-۱۱۲)</option>
            </select>
          </div>
          <div class="field"><label>فولاد ورق:</label>
            <select id="cbeSteel" onchange="CustomBracingEditor.onFieldEdit()">
              <option value="ST37" ${sp.plate_steel === 'ST37' ? 'selected' : ''}>ST37</option>
              <option value="ST52" ${sp.plate_steel === 'ST52' ? 'selected' : ''}>ST52</option>
            </select>
          </div>
          <div class="field"><label>الکترود:</label>
            <select id="cbeElec" onchange="CustomBracingEditor.onFieldEdit()">
              <option value="E70" ${sp.electrode_grade === 'E70' ? 'selected' : ''}>E70</option>
              <option value="E80" ${sp.electrode_grade === 'E80' ? 'selected' : ''}>E80</option>
            </select>
          </div>
        </div>

        <div style="display:grid;grid-template-columns:repeat(4,1fr);gap:6px;">
          <div class="field"><label>t گاست(mm):</label><input type="number" id="cbeTg" class="ltr" value="${sp.t_gusset_mm}" onchange="CustomBracingEditor.onFieldEdit()"/></div>
          <div class="field"><label>L_beam:</label><input type="number" id="cbeLb" class="ltr" value="${sp.L_beam_mm}" onchange="CustomBracingEditor.onFieldEdit()"/></div>
          <div class="field"><label>L_col:</label><input type="number" id="cbeLc" class="ltr" value="${sp.L_col_mm}" onchange="CustomBracingEditor.onFieldEdit()"/></div>
          <div class="field"><label>Ω0:</label><input type="number" step="0.25" id="cbeOm0" class="ltr" value="${sp.omega_0}" onchange="CustomBracingEditor.onFieldEdit()"/></div>
          <div class="field"><label>aw مهاربند:</label><input type="number" id="cbeAwBr" class="ltr" value="${sp.aw_brace_mm}" onchange="CustomBracingEditor.onFieldEdit()"/></div>
          <div class="field"><label>L مهاربند:</label><input type="number" id="cbeLBr" class="ltr" value="${sp.L_weld_brace_mm}" onchange="CustomBracingEditor.onFieldEdit()"/></div>
          <div class="field"><label>aw تیر:</label><input type="number" id="cbeAwB" class="ltr" value="${sp.aw_beam_mm}" onchange="CustomBracingEditor.onFieldEdit()"/></div>
          <div class="field"><label>aw ستون:</label><input type="number" id="cbeAwC" class="ltr" value="${sp.aw_col_mm}" onchange="CustomBracingEditor.onFieldEdit()"/></div>
        </div>

        <div id="cbeBoltRow" style="display:${sp.conn_method !== 'WELDED' ? 'grid' : 'none'};grid-template-columns:repeat(3,1fr);gap:6px;padding:6px;border:1px solid var(--border);border-radius:6px;">
          <div class="field"><label>قطر پیچ:</label>
            <select id="cbeBoltN" onchange="CustomBracingEditor.onFieldEdit()">
              ${['M20', 'M22', 'M24', 'M27', 'M30'].map((b) => `<option value="${b}" ${sp.bolt_name === b ? 'selected' : ''}>${b}</option>`).join('')}
            </select>
          </div>
          <div class="field"><label>رده پیچ:</label>
            <select id="cbeBoltG" onchange="CustomBracingEditor.onFieldEdit()">
              ${['10.9', '8.8', 'A325', 'A490'].map((g) => `<option value="${g}" ${sp.bolt_grade === g ? 'selected' : ''}>${g}</option>`).join('')}
            </select>
          </div>
          <div class="field"><label>عملکرد:</label>
            <select id="cbeBoltMode" onchange="CustomBracingEditor.onFieldEdit()">
              <option value="BEARING_N" ${sp.bolt_mode === 'BEARING_N' ? 'selected' : ''}>اتکایی (N)</option>
              <option value="BEARING_X" ${sp.bolt_mode === 'BEARING_X' ? 'selected' : ''}>اتکایی (X)</option>
              <option value="SLIP_CRITICAL" ${sp.bolt_mode === 'SLIP_CRITICAL' ? 'selected' : ''}>لغزش بحرانی</option>
            </select>
          </div>
          <div class="field"><label>ردیف بال:</label><input type="number" id="cbeRowsF" class="ltr" value="${sp.bolt_rows_flange}" onchange="CustomBracingEditor.onFieldEdit()"/></div>
          <div class="field"><label>ردیف جان:</label><input type="number" id="cbeRowsW" class="ltr" value="${sp.bolt_rows_web}" onchange="CustomBracingEditor.onFieldEdit()"/></div>
          <div class="field"><label>ردیف ستون:</label><input type="number" id="cbeRowsC" class="ltr" value="${sp.col_bolt_rows}" onchange="CustomBracingEditor.onFieldEdit()"/></div>
        </div>

        <div class="toolbar" style="flex-wrap:wrap;gap:8px;font-size:11px;">
          <div class="field"><label>نمای ۳بعدی:</label>
            <select id="cbeStyle" style="width:128px;" onchange="CustomBracingEditor.onFieldEdit()">
              <option value="AUTO" ${sp.detail_style === 'AUTO' ? 'selected' : ''}>استاندارد (۱۵-۱۰۹)</option>
              <option value="END_PLATE_16_57" ${sp.detail_style === 'END_PLATE_16_57' ? 'selected' : ''}>فلنجی (۱۶-۵۷)</option>
              <option value="BASE_PLATE_15_109B" ${sp.detail_style === 'BASE_PLATE_15_109B' ? 'selected' : ''}>پای ستون (۱۵-۱۰۹ب)</option>
              <option value="COL_WEB_15_113" ${sp.detail_style === 'COL_WEB_15_113' ? 'selected' : ''}>جان ستون (۱۵-۱۱۳)</option>
              <option value="DOUBLE_2UNP" ${sp.detail_style === 'DOUBLE_2UNP' ? 'selected' : ''}>دوبل ناودانی 2UNP</option>
            </select>
          </div>
          <label class="chk"><input type="checkbox" id="cbe2t" ${sp.enforce_2t_clearance ? 'checked' : ''} onchange="CustomBracingEditor.onFieldEdit()"/> خط مفصل 2t</label>
          <label class="chk"><input type="checkbox" id="cbeRich" ${sp.apply_richard_1_4 ? 'checked' : ''} onchange="CustomBracingEditor.onFieldEdit()"/> ×1.4 ریچارد</label>
          <label class="chk" style="color:#38bdf8;"><input type="checkbox" id="cbeFly" ${sp.enable_fly_brace !== false ? 'checked' : ''} onchange="CustomBracingEditor.onFieldEdit()"/> مهار جانبی Fly-Brace</label>
          <label class="chk" style="color:#10b981;"><input type="checkbox" id="cbeStiff" ${sp.enable_web_stiffener !== false ? 'checked' : ''} onchange="CustomBracingEditor.onFieldEdit()"/> سخت‌کننده جان تیر</label>
        </div>

        <div class="toolbar" style="flex-wrap:wrap;gap:5px;">
          <button class="btn btn-sm btn-outline" onclick="CustomBracingEditor.seedFromAuto()">📥 بارگذاری از طراح خودکار</button>
          <button class="btn btn-sm btn-primary" onclick="CustomBracingEditor.saveSpec()">💾 ذخیره ابعاد</button>
          <button class="btn btn-sm btn-warn" onclick="CustomBracingEditor.runBatchCheck()">🔍 کنترل با ETABS</button>
          <button class="btn btn-sm btn-success" onclick="CustomBracingEditor.applyToProject()">🚀 اعمال روی پروژه</button>
        </div>

        <div id="cbeCheckBox" style="font-size:11px;"></div>
      </div>`;

    setTimeout(() => updatePreview(), 20);
  }

  async function seedFromAuto() {
    if (!_type) return;
    const r = await _call('ct_seed_from_auto_design', [_type.type_id], `بارگذاری خودکار ابعاد تیپ ${_type.type_id}...`);
    if (!r || !r.spec) return;
    _type.spec = r.spec;
    render($('ctSpecEditorSlot'), _type, _planData);
    _toast(`📥 ابعاد بهینه تیپ «${_type.type_id}» از طراح لرزه‌ای بارگذاری شد.`);
  }

  async function saveSpec() {
    if (!_type) return;
    _spec = _readForm();
    const r = await _call('ct_save_type', [{
      type_id: _type.type_id,
      old_type_id: _type.type_id,
      category: 'BRACING_GUSSET',
      sub_type: _type.sub_type,
      mode: _type.mode,
      color: _type.color,
      notes: _type.notes || '',
      spec: _spec,
    }], '');
    if (r) {
      _type.spec = { ..._spec };
      _toast(`💾 مشخصات تیپ مهاربند «${_type.type_id}» ذخیره شد.`);
    }
  }

  async function runBatchCheck() {
    if (!_type) return;
    _spec = _readForm();
    const r = await _call('ct_check_bracing_type', [_type.type_id, _spec], `کنترل لرزه‌ای تیپ ${_type.type_id} روی تمام مهاربندهای عضو...`);
    if (!r) return;
    const aud = r.audit || {};
    const box = $('cbeCheckBox');
    if (box) {
      const rows = (r.members || []).slice(0, 60).map((m) => `
        <tr>
          <td class="ltr">${m.brace_label}</td>
          <td class="ltr">${m.story}</td>
          <td class="ltr">${m.section}</td>
          <td class="num">${m.T_kN}/${m.C_kN}</td>
          <td class="num"><b>${m.max_dcr}</b></td>
          <td>${m.is_ok ? '<span class="pill ok">OK</span>' : '<span class="pill bad">NG</span>'}</td>
        </tr>`).join('');
      box.innerHTML = `
        <div style="margin-bottom:4px;font-weight:700;color:${aud.is_ok ? '#16a34a' : '#dc2626'};">
          ${aud.is_ok ? '✔ قبول' : '✖ نیازمند اصلاح'} | قبول: ${aud.ok_count}/${aud.checked_count} | Max D/C = ${aud.max_dcr} | وزن میانگین: ${aud.weight_kg_avg} kg (کل: ${aud.weight_kg_total} kg)
        </div>
        <div style="max-height:165px;overflow:auto;border:1px solid var(--border);border-radius:6px;">
          <table style="width:100%;font-size:10.5px;">
            <thead><tr><th>مهاربند</th><th>طبقه</th><th>مقطع</th><th>T/C</th><th>D/C</th><th>وضعیت</th></tr></thead>
            <tbody>${rows || '<tr><td colspan="6" style="text-align:center;color:var(--muted);">عضوی منتسب نشده است.</td></tr>'}</tbody>
          </table>
        </div>`;
    }
    if (r.governing_result) updatePreview(r.governing_result);
    if (window.CustomTypesUI && typeof CustomTypesUI.syncAuditStatus === 'function') {
      CustomTypesUI.syncAuditStatus(_type.type_id, aud);
    }
    _toast(`${aud.is_ok ? '✔' : '⚠'} کنترل تیپ «${_type.type_id}»: ${aud.ok_count}/${aud.checked_count} قبول | Max D/C = ${aud.max_dcr}`, aud.is_ok ? 'ok' : 'warn');
  }

  async function applyToProject() {
    if (!_type) return;
    await saveSpec();
    const r = await _call('ct_apply_bracing_to_project', [], 'در حال تزریق تیپ‌های دستی مهاربند روی پروژه (DXF، Word، Nesting و Tekla)...');
    if (!r) return;
    _toast(`🚀 ${(r.applied_custom_types || []).length} تیپ دستی مهاربند (${r.custom_braces_count} عضو) روی پروژه اعمال شد!`);
  }

  if (window.CustomTypesUI && typeof window.CustomTypesUI.registerSpecRenderer === 'function') {
    window.CustomTypesUI.registerSpecRenderer('BRACING_GUSSET', (slot, t, d) => render(slot, t, d));
  }

  return { render, onFieldEdit, updatePreview, seedFromAuto, saveSpec, runBatchCheck, applyToProject };
})();
