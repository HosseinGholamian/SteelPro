/* ui_web/assets/column_splice_ui.js — کنترلر کامل صفحه طراحی، تیپ‌بندی، ویرایش تکی و ماشین‌حساب دستی وصله ستون‌ها */
window.ColumnSpliceUI = (() => {
  let _summary = null;
  let _selectedTypeId = null;
  let _bottomTab = 'types';
  let _manualRes = null;

  const $ = id => document.getElementById(id);
  const _api = () => (window.pywebview && window.pywebview.api) ? window.pywebview.api : null;

  function _num(id, defVal) {
    const el = $(id);
    if (!el) return defVal;
    const v = parseFloat(el.value);
    return Number.isFinite(v) ? v : defVal;
  }

  function _val(id, defVal) {
    const el = $(id);
    return el ? el.value : defVal;
  }

  function _chk(id, defVal) {
    const el = $(id);
    return el ? !!el.checked : !!defVal;
  }

  function _toast(msg, level) {
    if (window.App && App.toast) App.toast(msg, level || 'info');
    else alert(msg);
  }

  function _methodBadge(m) {
    if (m === 'DIRECT_CJP') return '<span class="pill info">CJP مستقیم</span>';
    if (m === 'INDIRECT_BOLTED') return '<span class="pill warn">پوششی پیچی</span>';
    return '<span class="pill ok">پوششی جوشی</span>';
  }

  async function onPageOpen() {
    await refreshStories();
    if (_summary && _summary.types && _summary.types.length) {
      renderAll();
    }
  }

  async function refreshStories() {
    const api = _api();
    const sel = $('csStoryFilter');
    if (!api || !sel || !api.get_column_splice_stories) return;
    try {
      const r = await api.get_column_splice_stories();
      if (r && r.ok && Array.isArray(r.data)) {
        const prev = sel.value || 'ALL';
        sel.innerHTML = '<option value="ALL">همه طبقات</option>' + r.data.map(s => `<option value="${s}">${s}</option>`).join('');
        sel.value = r.data.includes(prev) ? prev : 'ALL';
      }
    } catch (_) {}
  }

  function collectParams() {
    const fy = _num('csPlateSteel', 240);
    return {
      splice_method: _val('csMethod', 'AUTO'),
      seismic_system: _val('csSeismicSys', 'SMF'),
      design_basis: _val('csDesignBasis', 'EXACT'),
      splice_location: _val('csLocation', 'FIELD'),
      taper_threshold_mm: _num('csTaperThresh', 25),
      plate_fy_mpa: fy,
      plate_fu_mpa: fy >= 340 ? 510 : 370,
      electrode_grade: _val('csElectrode', 'E70'),
      bolt_grade: _val('csBoltGrade', '10.9'),
      bolt_connection_mode: _val('csBoltMode', 'SLIP_CRITICAL'),
      include_periodic_12m: _chk('csInclude12m', false),
      allow_direct_bearing: _chk('csAllowBearing', false),
      story_filter: _val('csStoryFilter', 'ALL'),
    };
  }

  async function runDesign() {
    const api = _api();
    if (!api || !api.run_column_splice_design) return _toast('اتصال Backend برقرار نیست.', 'error');
    const btn = $('btnRunCsDesign');
    if (btn) { btn.disabled = true; btn.textContent = '⏳ در حال اسکن شاخه‌های ستون و طراحی وصله‌ها...'; }
    try {
      const r = await api.run_column_splice_design(collectParams());
      if (!r || !r.ok) {
        _toast(r ? r.error : 'خطا در طراحی وصله ستون‌ها', 'error');
        return;
      }
      _summary = r.data;
      _selectedTypeId = (_summary.types && _summary.types.length) ? _summary.types[0].type_id : null;
      renderAll();
      _toast(`✔ طراحی وصله ستون تکمیل شد: ${_summary.total_splices} وصله در ${_summary.total_types} تیپ (${_summary.total_ok} قبول)`, 'ok');
    } catch (e) {
      _toast('خطا: ' + e, 'error');
    } finally {
      if (btn) { btn.disabled = false; btn.textContent = '▶ اسکن و طراحی وصله ستون‌ها'; }
    }
  }

  function renderAll() {
    if (!_summary) return;
    $('csKpiTotal').textContent = _summary.total_splices;
    $('csKpiTypes').textContent = _summary.total_types;
    $('csKpiTaper').textContent = _summary.total_taper_1_6;
    $('csKpiCft').textContent = _summary.total_cft_to_steel || 0;
    $('csKpiOk').textContent = `${_summary.total_ok} / ${_summary.total_ng}`;
    $('csKpiWeight').textContent = `${Math.round(_summary.total_steel_weight_kg || 0).toLocaleString()} kg`;

    renderTable();
    const grp = (_summary.types || []).find(g => g.type_id === _selectedTypeId) || (_summary.types || [])[0];
    if (grp) selectType(grp.type_id);
  }

  function switchBottomTab(tab) {
    _bottomTab = tab;
    $('btnCsTabTypes').className = 'btn ' + (tab === 'types' ? 'btn-primary' : 'btn-outline');
    $('btnCsTabMembers').className = 'btn ' + (tab === 'members' ? 'btn-primary' : 'btn-outline');
    renderTable();
  }

  function renderTable() {
    const thead = $('csTableHead'), tbody = $('csTableBody');
    if (!thead || !tbody || !_summary) return;
    const q = String(_val('csSearch', '')).trim().toLowerCase();

    if (_bottomTab === 'types') {
      thead.innerHTML = '<tr><th>تیپ</th><th>تعداد</th><th>ستون پایین → بالا</th><th>روش اجرا</th><th>سیستم</th><th>تبدیل مقطع / کله‌قندی</th><th>بال / CJP</th><th>جان / پیچ</th><th>تراز (mm)</th><th>وزن (kg)</th><th>D/C</th><th>وضعیت</th></tr>';
      const rows = (_summary.types || []).filter(g => !q || g.type_id.toLowerCase().includes(q) || g.bot_section.toLowerCase().includes(q) || g.top_section.toLowerCase().includes(q));
      tbody.innerHTML = rows.map(g => {
        const r = g.design_result || {};
        const selCls = g.type_id === _selectedTypeId ? 'style="background:rgba(56,189,248,0.16);cursor:pointer;"' : 'style="cursor:pointer;"';
        const trTxt = r.has_taper_1_6 ? `کله‌قندی ۱:۶ (L=${Math.round(r.taper_length_mm)})` : (r.flange_filler_t_mm > 0 ? r.flange_filler_spec : 'هم‌سایز');
        const webTxt = r.splice_method === 'INDIRECT_BOLTED' ? `${r.total_bolts_per_splice}×${r.bolt_name}-${r.bolt_grade}` : (r.web_plate_spec || '-');
        const ovTag = g.is_custom_override ? ' <span class="pill warn" style="font-size:10px;">دستی</span>' : '';
        const rotTag = g.is_rotated_90 ? ' <span class="pill info" style="font-size:10px;">90°</span>' : '';
        const gravTag = g.is_gravity_only ? ' <span class="pill" style="font-size:10px;">ثقلی</span>' : '';
        return `<tr ${selCls} onclick="ColumnSpliceUI.selectType('${g.type_id}')">
          <td class="ltr"><strong>${g.type_id}</strong>${ovTag}${rotTag}${gravTag}</td>
          <td>${g.member_count}</td>
          <td class="ltr">${g.bot_section} → ${g.top_section}</td>
          <td>${_methodBadge(r.splice_method)}</td>
          <td class="ltr">${r.seismic_system || '-'}</td>
          <td>${trTxt}</td>
          <td class="ltr">${r.flange_plate_spec || '-'}</td>
          <td class="ltr">${webTxt}</td>
          <td class="ltr">${Math.round(r.splice_elev_above_floor_mm || 0)}</td>
          <td class="ltr">${Number(r.weight_steel_kg || 0).toFixed(1)}</td>
          <td class="ltr"><strong>${Number(r.max_dcr || 0).toFixed(3)}</strong></td>
          <td><span class="pill ${r.is_ok ? 'ok' : 'err'}">${r.is_ok ? 'OK' : 'NG'}</span></td>
        </tr>`;
      }).join('') || '<tr><td colspan="12" style="text-align:center;color:var(--muted);">موردی یافت نشد.</td></tr>';
    } else {
      thead.innerHTML = '<tr><th>تیپ</th><th>برچسب ستون</th><th>طبقه پایین → بالا</th><th>مختصات (X, Y)</th><th>تراز کف / درز (m)</th><th>Nu (kN)</th><th>Mu (kN·m)</th><th>Vu (kN)</th><th>D/C</th><th>وضعیت</th></tr>';
      const recs = [];
      for (const g of (_summary.types || [])) {
        for (const m of (g.member_records || [])) {
          if (!q || g.type_id.toLowerCase().includes(q) || String(m.label || '').toLowerCase().includes(q) || String(m.story_top || '').toLowerCase().includes(q)) {
            recs.push({ tid: g.type_id, ...m });
          }
        }
      }
      tbody.innerHTML = recs.slice(0, 400).map(m => `<tr style="cursor:pointer;" onclick="ColumnSpliceUI.selectType('${m.tid}')">
        <td class="ltr"><strong>${m.tid}</strong></td>
        <td class="ltr">${m.label}</td>
        <td class="ltr">${m.story_bot} → ${m.story_top}</td>
        <td class="ltr">(${m.x_m}, ${m.y_m})</td>
        <td class="ltr">${m.z_floor_m} → <strong>${m.z_splice_m}</strong></td>
        <td class="ltr">${m.Nu_kN}</td><td class="ltr">${m.Mu_kNm}</td><td class="ltr">${m.Vu_kN}</td>
        <td class="ltr">${Number(m.dcr || 0).toFixed(3)}</td>
        <td><span class="pill ${m.is_ok ? 'ok' : 'err'}">${m.is_ok ? 'OK' : 'NG'}</span></td>
      </tr>`).join('') || '<tr><td colspan="10" style="text-align:center;color:var(--muted);">موردی یافت نشد.</td></tr>';
    }
  }

  function selectType(typeId) {
    if (!_summary) return;
    const grp = (_summary.types || []).find(g => g.type_id === typeId);
    if (!grp || !grp.design_result) return;
    _selectedTypeId = typeId;
    const r = grp.design_result;

    $('csSelTitle').textContent = `${grp.type_id} — ${grp.bot_section} → ${grp.top_section} (${grp.member_count} موقعیت)`;
    $('csSelSubtitle').textContent = `روش: ${r.splice_method} | سیستم: ${r.seismic_system} | Fcr=${r.Fcr_col_mpa} MPa | Puf=${r.Puf_kN} kN | تراز درز=${Math.round(r.splice_elev_above_floor_mm)}mm`;

    // پر کردن پنل ویرایش تکی
    $('csOvMethod').value = r.splice_method || 'DIRECT_CJP';
    $('csOvLoc').value = r.splice_location || 'FIELD';
    $('csOvElec').value = r.flange_weld_electrode || 'E70';
    $('csOvBoltGrade').value = r.bolt_grade || '10.9';
    $('csOvFlT').value = r.flange_plate_t_mm ? Math.round(r.flange_plate_t_mm) : '';
    $('csOvFlAw').value = r.flange_weld_aw_mm ? Math.round(r.flange_weld_aw_mm) : '';
    $('csOvWebT').value = r.web_plate_t_mm ? Math.round(r.web_plate_t_mm) : '';
    $('csOvBoltName').value = r.bolt_name || '';

    _renderChecks($('csChecksBody'), $('csWarningsBox'), r);
    if (window.ColumnSplice3D) ColumnSplice3D.render($('cs3dHost'), r);
    renderTable();
  }

  function _renderChecks(tbody, warnBox, r) {
    if (tbody) {
      tbody.innerHTML = (r.checks || []).map(c => `<tr>
        <td>${c.name}</td>
        <td class="ltr">${c.code_ref || '-'}</td>
        <td class="ltr">${Number(c.demand || 0).toFixed(2)}</td>
        <td class="ltr">${Number(c.capacity || 0).toFixed(2)} ${c.unit || ''}</td>
        <td class="ltr"><strong>${Number(c.dcr || 0).toFixed(3)}</strong></td>
        <td><span class="pill ${c.is_ok ? 'ok' : 'err'}">${c.is_ok ? 'OK' : 'NG'}</span></td>
        <td style="font-size:11px;color:var(--muted);">${c.formula_note || ''}</td>
      </tr>`).join('');
    }
    if (warnBox) {
      const ws = r.warnings || [];
      warnBox.style.display = ws.length ? 'block' : 'none';
      warnBox.innerHTML = ws.map(w => `<div>⚠ ${w}</div>`).join('');
    }
  }

  async function applySingleOverride() {
    const api = _api();
    if (!api || !_selectedTypeId) return;
    const ov = {
      splice_method: _val('csOvMethod', 'DIRECT_CJP'),
      splice_location: _val('csOvLoc', 'FIELD'),
      electrode_grade: _val('csOvElec', 'E70'),
      bolt_grade: _val('csOvBoltGrade', '10.9'),
      override_flange_t_mm: _num('csOvFlT', 0),
      override_flange_aw_mm: _num('csOvFlAw', 0),
      override_web_t_mm: _num('csOvWebT', 0),
      override_bolt_name: _val('csOvBoltName', ''),
    };
    const r = await api.override_column_splice_type(_selectedTypeId, ov, false);
    if (!r || !r.ok) return _toast(r ? r.error : 'خطا در ویرایش تیپ', 'error');
    _summary = r.data;
    renderAll();
    selectType(_selectedTypeId);
    _toast(`✔ تیپ ${_selectedTypeId} با مشخصات دستی بازکنترل شد.`, 'ok');
  }

  async function resetSingleOverride() {
    const api = _api();
    if (!api || !_selectedTypeId) return;
    const r = await api.override_column_splice_type(_selectedTypeId, {}, true);
    if (!r || !r.ok) return _toast(r ? r.error : 'خطا در بازنشانی تیپ', 'error');
    _summary = r.data;
    renderAll();
    selectType(_selectedTypeId);
    _toast(`↺ تیپ ${_selectedTypeId} به طراحی خودکار بازگشت.`, 'info');
  }

  function loadAsghariPreset(key) {
    const set = (id, v) => { const el = $(id); if (el) el.value = v; };
    if (key === '15-40') {
      set('csmShape', 'I'); set('csmMethod', 'INDIRECT_WELDED'); set('csmSys', 'NON_SEISMIC'); set('csmBasis', 'EXACT');
      set('csmDBot', 340); set('csmBfBot', 300); set('csmTfBot', 21.5); set('csmTwBot', 12);
      set('csmDTop', 300); set('csmBfTop', 300); set('csmTfTop', 19); set('csmTwTop', 11);
      set('csmNu', 1500); set('csmMu', 180); set('csmVu', 240); set('csmH', 4.0); set('csmFyCol', 240); set('csmElec', 'E60');
    } else if (key === '15-41') {
      set('csmShape', 'BOX'); set('csmMethod', 'INDIRECT_WELDED'); set('csmSys', 'NON_SEISMIC'); set('csmBasis', 'EXACT');
      set('csmDBot', 500); set('csmBfBot', 500); set('csmTfBot', 40); set('csmTwBot', 40);
      set('csmDTop', 500); set('csmBfTop', 500); set('csmTfTop', 30); set('csmTwTop', 30);
      set('csmNu', 6000); set('csmMu', 1200); set('csmVu', 600); set('csmH', 4.0); set('csmFyCol', 240); set('csmElec', 'E60');
    } else if (key === '15-42') {
      set('csmShape', 'I'); set('csmMethod', 'INDIRECT_WELDED'); set('csmSys', 'NON_SEISMIC'); set('csmBasis', 'APPROX_CAPACITY');
      set('csmDBot', 360); set('csmBfBot', 300); set('csmTfBot', 30); set('csmTwBot', 20);
      set('csmDTop', 350); set('csmBfTop', 300); set('csmTfTop', 25); set('csmTwTop', 20);
      set('csmNu', 0); set('csmMu', 0); set('csmVu', 0); set('csmH', 4.0); set('csmFyCol', 240); set('csmElec', 'E60');
    } else if (key === 'bolted-imf') {
      set('csmShape', 'I'); set('csmMethod', 'INDIRECT_BOLTED'); set('csmSys', 'IMF'); set('csmBasis', 'EXACT');
      set('csmDBot', 340); set('csmBfBot', 300); set('csmTfBot', 21.5); set('csmTwBot', 12);
      set('csmDTop', 300); set('csmBfTop', 300); set('csmTfTop', 19); set('csmTwTop', 11);
      set('csmNu', 1500); set('csmMu', 180); set('csmVu', 240); set('csmH', 4.0); set('csmFyCol', 240); set('csmElec', 'E70');
    } else if (key === 'cjp-taper') {
      set('csmShape', 'BOX'); set('csmMethod', 'DIRECT_CJP'); set('csmSys', 'C_SMF'); set('csmBasis', 'EXACT');
      set('csmDBot', 1250); set('csmBfBot', 500); set('csmTfBot', 50); set('csmTwBot', 50);
      set('csmDTop', 1000); set('csmBfTop', 500); set('csmTfTop', 50); set('csmTwTop', 50);
      set('csmNu', 12000); set('csmMu', 3500); set('csmVu', 900); set('csmH', 4.0); set('csmFyCol', 340); set('csmElec', 'E70');
    }
    runManualCalc();
  }

  async function runManualCalc() {
    const api = _api();
    if (!api || !api.run_column_splice_manual) return _toast('اتصال Backend برقرار نیست.', 'error');
    const payload = {
      shape_family: _val('csmShape', 'I'),
      splice_method: _val('csmMethod', 'INDIRECT_WELDED'),
      seismic_system: _val('csmSys', 'NON_SEISMIC'),
      design_basis: _val('csmBasis', 'EXACT'),
      d_bot_mm: _num('csmDBot', 340), bf_bot_mm: _num('csmBfBot', 300), tf_bot_mm: _num('csmTfBot', 21.5), tw_bot_mm: _num('csmTwBot', 12),
      d_top_mm: _num('csmDTop', 300), bf_top_mm: _num('csmBfTop', 300), tf_top_mm: _num('csmTfTop', 19), tw_top_mm: _num('csmTwTop', 11),
      Nu_kN: _num('csmNu', 1500), Mu_kNm: _num('csmMu', 180), Vu_kN: _num('csmVu', 240),
      col_height_m: _num('csmH', 4.0), fy_col_mpa: _num('csmFyCol', 240),
      electrode_grade: _val('csmElec', 'E70'), bolt_grade: _val('csmBoltGrade', '10.9'),
      bolt_connection_mode: _val('csmBoltMode', 'SLIP_CRITICAL'),
    };
    const r = await api.run_column_splice_manual(payload);
    if (!r || !r.ok) return _toast(r ? r.error : 'خطا در محاسبه دستی', 'error');
    _manualRes = r.data;
    const d = _manualRes;
    $('csmSummaryBanner').innerHTML =
      `<strong>نتیجه:</strong> ${_methodBadge(d.splice_method)} | ` +
      `بال: <span class="ltr">${d.flange_plate_spec}</span> | جان: <span class="ltr">${d.web_plate_spec}</span> | ` +
      `پرکننده: <span class="ltr">${d.flange_filler_spec || 'ندارد'}</span> | ` +
      `${d.has_taper_1_6 ? `کله‌قندی ۱:۶ (L=${Math.round(d.taper_length_mm)}mm) | ` : ''}` +
      `Fcr=${d.Fcr_col_mpa} MPa | Puf=${d.Puf_kN} kN | D/C=<strong>${Number(d.max_dcr || 0).toFixed(3)}</strong> ` +
      `<span class="pill ${d.is_ok ? 'ok' : 'err'}">${d.is_ok ? 'OK' : 'NG'}</span>`;
    _renderChecks($('csmChecksBody'), $('csmWarningsBox'), d);
    if (window.ColumnSplice3D) ColumnSplice3D.render($('csm3dHost'), d);
  }

  async function exportWord() {
    const api = _api(); if (!api) return;
    const r = await api.export_column_splice_word_dialog(true);
    if (r && r.ok && !r.data.cancelled) _toast('✔ دفترچه Word وصله ستون ذخیره شد: ' + r.data.path, 'ok');
    else if (r && !r.ok) _toast(r.error, 'error');
  }

  async function exportExcel() {
    const api = _api(); if (!api) return;
    const r = await api.export_column_splice_excel_dialog();
    if (r && r.ok && !r.data.cancelled) _toast('✔ فایل Excel وصله ستون ذخیره شد: ' + r.data.path, 'ok');
    else if (r && !r.ok) _toast(r.error, 'error');
  }

  async function exportDXF() {
    const api = _api(); if (!api) return;
    const r = await api.export_column_splice_dxf_dialog();
    if (r && r.ok && !r.data.cancelled) _toast(`✔ فایل DXF وصله ستون ذخیره شد (${r.data.sheets} شیت A1): ${r.data.path}`, 'ok');
    else if (r && !r.ok) _toast(r.error, 'error');
  }

  return {
    onPageOpen, refreshStories, runDesign, selectType, switchBottomTab, renderTable,
    applySingleOverride, resetSingleOverride, loadAsghariPreset, runManualCalc,
    exportWord, exportExcel, exportDXF,
  };
})();
