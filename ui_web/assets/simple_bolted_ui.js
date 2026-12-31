/* ui_web/assets/simple_bolted_ui.js
 * کنترلر کامل زیرتب «۳. اتصالات مفصلی پیچی (Bolted)» در منوی ۳ — SteelConnPro v2.0
 */

window.SimpleBoltedUI = (() => {
  const $ = (id) => document.getElementById(id);

  const st = {
    summary: null,
    types: [],
    selectedTypeId: null,
    mergeIds: new Set(),
  };

  function _setBusy(busy, msg) {
    const ind = $('busyIndicator');
    const txt = $('busyText');
    if (ind) ind.classList.toggle('busy', !!busy);
    if (txt && msg) txt.textContent = msg;
  }

  function _toast(msg, kind = 'ok') {
    const box = $('toastBox');
    if (!box) return;
    box.textContent = msg;
    box.className = 'toast show ' + (kind === 'err' ? 'err' : 'ok');
    clearTimeout(box._t);
    box._t = setTimeout(() => box.classList.remove('show'), 4200);
  }

  async function _api(method, args = [], busyMsg = 'در حال طراحی اتصالات مفصلی پیچی...') {
    if (!window.pywebview || !window.pywebview.api) {
      _toast('ارتباط با هسته پایتون برقرار نیست.', 'err');
      return null;
    }
    _setBusy(true, busyMsg);
    try {
      const res = await window.pywebview.api[method](...args);
      if (!res || !res.ok) {
        _toast((res && res.error) ? res.error : 'خطا در اجرای عملیات اتصالات پیچی', 'err');
        return null;
      }
      return res.data;
    } catch (e) {
      _toast('خطای ارتباطی: ' + e, 'err');
      return null;
    } finally {
      _setBusy(false, 'آماده');
    }
  }

  function _supFa(kind) {
    const m = { COL_BOX: 'ستون باکس', COL_FLANGE: 'بال ستون H', COL_WEB: 'جان ستون H', BEAM_WEB: 'جان تیر اصلی' };
    return m[kind] || kind || '-';
  }

  function _ctBadge(ct) {
    const m = {
      BOLT_SHEAR_TAB:  ['ورق تکی', 'info'],
      BOLT_DBL_PLATE:  ['دوورقه پیچی', 'ok'],
      BOLT_2L_ALL:     ['2L تمام‌پیچی', 'info'],
      BOLT_2L_WB:      ['2L جوشی-پیچی', 'info'],
      BOLT_1L:         ['نبشی تک', 'warn'],
      BOLT_TEE:        ['سپری ½IPE', 'info'],
      BOLT_ENDPLATE:   ['ورق انتهایی', 'info'],
      BOLT_SEAT:       ['نبشی نشیمن', 'warn'],
      BOLT_STIFF_SEAT: ['نشیمن سخت‌شده', 'ok'],
      BOLT_SKEW_TAB:   ['مورب پیچی', 'warn'],
    };
    const it = m[ct] || [ct, 'info'];
    return `<span class="pill ${it[1]}" style="font-size:10.5px;">${it[0]}</span>`;
  }

  function _readConfig() {
    const steel = $('bsSteelGrade') ? $('bsSteelGrade').value : 'ST37';
    return {
      strategy_beam_to_col:  $('bsStratCol') ? $('bsStratCol').value : 'AUTO',
      strategy_beam_to_beam: $('bsStratBeam') ? $('bsStratBeam').value : 'AUTO',
      strategy_skewed:       'BOLT_SKEW_TAB',
      bolt_grade:            $('bsBoltGrade') ? $('bsBoltGrade').value : '10.9',
      bolt_behavior:         $('bsBoltBehavior') ? $('bsBoltBehavior').value : 'BEARING_PT',
      hole_type:             $('bsHoleType') ? $('bsHoleType').value : 'STD',
      electrode:             $('bsElectrode') ? $('bsElectrode').value : 'E70',
      steel_grade:           steel,
      fy_conn_mpa:           steel === 'ST52' ? 360.0 : 240.0,
      fu_conn_mpa:           steel === 'ST52' ? 520.0 : 370.0,
      gap_mm:                Number($('bsGap') ? $('bsGap').value : 15) || 15,
      min_shear_mode:        $('bsShearMode') ? $('bsShearMode').value : 'MAX_WITH_CAPACITY_PCT',
      min_shear_capacity_pct: (Number($('bsMinPct') ? $('bsMinPct').value : 45) || 45) / 100.0,
      merge_tolerance_pct:   (Number($('bsMergeTol') ? $('bsMergeTol').value : 45) || 45) / 100.0,
      max_types_per_group:   Number($('bsMaxTypes') ? $('bsMaxTypes').value : 1) || 1,
      seismic_project:       $('bsSeismic') ? !!$('bsSeismic').checked : true,
    };
  }

  function _applySummary(d) {
    st.summary = d;
    st.types = d.types || [];
    st.mergeIds.clear();
    if ($('kpiBsEnds'))  $('kpiBsEnds').textContent  = d.total_pinned_ends || 0;
    if ($('kpiBsTypes')) $('kpiBsTypes').textContent = d.total_types || 0;
    if ($('kpiBsRed'))   $('kpiBsRed').textContent   = (d.reduction_pct || 0) + '%';
    if ($('kpiBsPass'))  $('kpiBsPass').textContent  = d.passed_types || 0;
    if ($('kpiBsFail'))  $('kpiBsFail').textContent  = d.failed_types || 0;
    renderTypesTable();
    if (st.types.length) {
      const keep = st.types.find((t) => t.type_id === st.selectedTypeId) || st.types[0];
      selectType(keep.type_id);
    }
  }

  async function runDesign() {
    const cfg = _readConfig();
    const d = await _api('run_simple_bolted_design', [cfg, 0], 'در حال طراحی و تیپ‌بندی اتصالات مفصلی پیچی...');
    if (!d) return;
    _applySummary(d);
    _toast(`طراحی مفصلی پیچی کامل شد: ${d.total_pinned_ends} انتها ← ${d.total_types} تیپ (${d.passed_types} قبول).`);
    if (window.App && typeof App.refreshFloorPlanIfLoaded === 'function') App.refreshFloorPlanIfLoaded();
  }

  function renderTypesTable() {
    const body = $('tblBoltedTypesBody');
    if (!body) return;
    const fCt = $('filterBoltedType') ? $('filterBoltedType').value : 'ALL';
    const q = ($('searchBoltedTypes') ? $('searchBoltedTypes').value : '').toLowerCase();
    const list = st.types.filter((t) => {
      if (fCt !== 'ALL' && t.conn_type !== fCt) return false;
      if (q && !t.type_id.toLowerCase().includes(q) && !t.beam_section.toLowerCase().includes(q)) return false;
      return true;
    });
    if (!list.length) {
      body.innerHTML = '<tr><td colspan="10" style="text-align:center;color:var(--muted)">تیپ پیچی مطابق فیلتر یافت نشد.</td></tr>';
      return;
    }
    body.innerHTML = list.map((t) => {
      const dr = t.design || {};
      const sel = t.type_id === st.selectedTypeId ? 'selected' : '';
      const chk = st.mergeIds.has(t.type_id) ? 'checked' : '';
      const okAll = !!dr.all_checks_ok && (t.audit_failed_count || 0) === 0;
      const audStr = t.audit_failed_count ? ` <span style="font-size:10px;color:var(--danger);">(-${t.audit_failed_count})</span>` : '';
      return `<tr class="${sel}" id="tr-bs-${t.type_id}" onclick="SimpleBoltedUI.selectType('${t.type_id}')">
        <td onclick="event.stopPropagation()"><input type="checkbox" ${chk} onchange="SimpleBoltedUI.toggleMerge('${t.type_id}', this.checked)"/></td>
        <td class="ltr" style="font-weight:800;color:var(--accent);">${t.type_id}</td>
        <td>${_ctBadge(t.conn_type)}</td>
        <td class="ltr" style="font-size:11.5px;">${t.beam_section}</td>
        <td style="font-size:11px;">${_supFa(t.support_kind)}</td>
        <td class="num">${t.end_count}</td>
        <td class="num">${t.max_ru_kN}</td>
        <td class="num">${(dr.max_dcr || 0).toFixed(3)}</td>
        <td>${okAll ? '<span class="pill ok">PASS</span>' : '<span class="pill bad">CHECK</span>'}${audStr}</td>
        <td onclick="event.stopPropagation()" style="text-align:center;"><button class="btn btn-sm" style="padding:2px 6px;font-size:11px;" title="مشاهده روی پلان" onclick="SimpleBoltedUI.locateOnPlan('${t.type_id}')">📍</button></td>
      </tr>`;
    }).join('');
  }

  function toggleMerge(tid, checked) {
    if (checked) st.mergeIds.add(tid);
    else st.mergeIds.delete(tid);
  }

  function selectType(tid) {
    const grp = st.types.find((t) => t.type_id === tid);
    if (!grp) return;
    st.selectedTypeId = tid;
    document.querySelectorAll('#tblBoltedTypesBody tr').forEach((tr) => tr.classList.remove('selected'));
    const row = $('tr-bs-' + tid);
    if (row) row.classList.add('selected');

    const dr = grp.design || {};
    if ($('selBoltedTitle')) $('selBoltedTitle').textContent = `${grp.type_id} — ${grp.conn_title_fa} | مقطع ${grp.beam_section}`;
    if ($('selBoltedMeta')) {
      $('selBoltedMeta').textContent = `${grp.end_count} انتها | ${_supFa(grp.support_kind)} | Ru=${grp.max_ru_kN} kN | ${dr.primary_spec || ''} | ${dr.bolt_spec || ''} | ${dr.weld_spec || ''}`;
    }
    if ($('ovBsConnType')) $('ovBsConnType').value = grp.conn_type;
    if ($('ovBsSteel'))    $('ovBsSteel').value = 'AUTO';
    if ($('ovBsBehavior')) $('ovBsBehavior').value = dr.bolt_behavior || 'BEARING_PT';

    const btnSplit = $('btnBsSplitFailed');
    if (btnSplit) btnSplit.style.display = (grp.audit_failed_count > 0) ? '' : 'none';

    if (window.SimpleBolted3D) SimpleBolted3D.show('boltedSimple3dBox', grp);

    if ($('tblBoltedChecks')) {
      $('tblBoltedChecks').innerHTML = (dr.checks || []).map((c) => `<tr>
        <td>${c.name}</td><td class="ltr">${c.clause}</td>
        <td class="num">${c.demand}</td><td class="num">${c.capacity} ${c.unit}</td>
        <td class="num">${c.dcr}</td>
        <td>${c.is_ok ? '<span class="pill ok">OK</span>' : '<span class="pill bad">NG</span>'}</td>
      </tr>`).join('');
    }

    const warns = [];
    (dr.warnings || []).forEach((w) => warns.push(`<li style="color:#fbbf24;">⚠ ${w}</li>`));
    (dr.seismic_notes || []).forEach((n) => warns.push(`<li style="color:#38bdf8;">📘 ${n}</li>`));
    if (grp.audit_failed_count > 0) {
      warns.push(`<li style="color:#f87171;">❌ ممیزی اعضا: ${grp.audit_failed_count} عضو در این تیپ نیازمند تفکیک هستند: ${(grp.audit_failed_samples || []).slice(0, 3).join(' | ')}</li>`);
    }
    if ($('boltedWarnsList')) $('boltedWarnsList').innerHTML = warns.join('');

    if ($('boltedCombosBar')) {
      const cbs = grp.member_combos || [];
      $('boltedCombosBar').innerHTML = cbs.slice(0, 6).map((c) =>
        `<button class="btn btn-sm" style="font-size:10.5px;padding:2px 7px;" onclick="SimpleBoltedUI.locateOnPlan('${grp.type_id}','${c.sample_story}','${c.sample_beam_name}')" title="پرش به ${c.sample_tag} روی پلان">📍 ${c.beam_section} ← ${c.support_section} (${c.count})</button>`
      ).join(' ');
    }
  }

  async function overrideSelectedType() {
    if (!st.selectedTypeId) { _toast('ابتدا یک تیپ پیچی از جدول انتخاب کنید.', 'err'); return; }
    const ct = $('ovBsConnType') ? $('ovBsConnType').value : 'BOLT_SHEAR_TAB';
    const sg = $('ovBsSteel') ? $('ovBsSteel').value : 'AUTO';
    const bb = $('ovBsBehavior') ? $('ovBsBehavior').value : 'AUTO';
    const d = await _api('override_simple_bolted_type', [st.selectedTypeId, ct, sg, bb], `در حال تغییر تیپ ${st.selectedTypeId} به ${ct}...`);
    if (!d) return;
    _applySummary(d.summary);
    selectType(d.updated_type.type_id);
    _toast(`تیپ ${st.selectedTypeId} با موفقیت به ${ct} تغییر یافت.`);
    if (window.App && typeof App.refreshFloorPlanIfLoaded === 'function') App.refreshFloorPlanIfLoaded();
  }

  async function splitFailedSelected() {
    if (!st.selectedTypeId) return;
    const d = await _api('split_failed_simple_bolted_type', [st.selectedTypeId], 'در حال تفکیک اعضای ردشده به تیپ مستقل...');
    if (!d) return;
    _applySummary(d.summary);
    if (d.new_type) {
      selectType(d.new_type.type_id);
      _toast(`اعضای ردشده در تیپ مستقل ${d.new_type.type_id} جدا شدند.`);
    } else {
      _toast('عضو ردشده‌ای برای تفکیک وجود نداشت.');
    }
  }

  async function mergeSelected() {
    const ids = Array.from(st.mergeIds);
    if (ids.length < 2) { _toast('برای ادغام حداقل ۲ تیپ پیچی را تیک بزنید.', 'err'); return; }
    const d = await _api('merge_simple_bolted_types', [ids], 'در حال ادغام تیپ‌های پیچی...');
    if (!d) return;
    _applySummary(d);
    _toast(`ادغام انجام شد! تعداد تیپ‌های پیچی: ${d.total_types}`);
    if (window.App && typeof App.refreshFloorPlanIfLoaded === 'function') App.refreshFloorPlanIfLoaded();
  }

  function locateOnPlan(tid, storyOverride = '', focusBeamName = '') {
    const grp = st.types.find((t) => t.type_id === (tid || st.selectedTypeId));
    if (!grp) { _toast('ابتدا یک تیپ پیچی از جدول انتخاب کنید.', 'err'); return; }
    const dr = grp.design || {};
    const stories = storyOverride ? [storyOverride] : (grp.stories || []);
    if (window.App && typeof App.locateTypeOnPlan === 'function') {
      App.locateTypeOnPlan(
        grp.type_id,
        stories,
        'bolted',
        `${grp.conn_title_fa} | ${dr.primary_spec || ''} | ${grp.end_count} انتها`,
        grp.story_counts || {},
        focusBeamName || ''
      );
    }
  }

  function setBottomViewMode(mode) {
    const cChecks = $('boltedChecksCard');
    const cTypes = $('boltedTypesCard');
    if (cChecks) cChecks.style.display = (mode === 'types') ? 'none' : 'flex';
    if (cTypes) cTypes.style.display = (mode === 'checks') ? 'none' : 'block';
    ['btnBsViewBoth', 'btnBsViewChecks', 'btnBsViewTypes'].forEach((id) => {
      if ($(id)) $(id).classList.remove('btn-primary');
    });
    const act = mode === 'checks' ? 'btnBsViewChecks' : (mode === 'types' ? 'btnBsViewTypes' : 'btnBsViewBoth');
    if ($(act)) $(act).classList.add('btn-primary');
  }

  async function exportWord() {
    if (!st.types || !st.types.length) {
      _toast('ابتدا دکمه «▶ اجرای طراحی و تیپ‌بندی مفصلی پیچی» را بزنید.', 'err');
      return;
    }
    const d = await _api('export_simple_bolted_word_dialog', [true], 'در حال تولید دفترچه محاسبات تشریحی Word پیچی (OMML + شماتیک)...');
    if (d && !d.cancelled && d.path) {
      _toast(`دفترچه محاسبات Word اتصالات پیچی ذخیره شد: ${d.path}`);
    }
  }

  async function exportExcel() {
    if (!st.types || !st.types.length) {
      _toast('ابتدا دکمه «▶ اجرای طراحی و تیپ‌بندی مفصلی پیچی» را بزنید.', 'err');
      return;
    }
    const d = await _api('export_simple_bolted_excel_dialog', [], 'در حال تولید فایل Excel و متره پیچ/ورق اتصالات مفصلی پیچی...');
    if (d && !d.cancelled && d.path) {
      _toast(`فایل Excel اتصالات مفصلی پیچی ذخیره شد: ${d.path}`);
    }
  }

  async function exportDXF() {
    if (!st.types || !st.types.length) {
      _toast('ابتدا دکمه «▶ اجرای طراحی و تیپ‌بندی مفصلی پیچی» را بزنید.', 'err');
      return;
    }
    const d = await _api('export_simple_bolted_dxf_dialog', [], 'در حال تولید نقشه اتوکد DXF اتصالات مفصلی پیچی (S-05B)...');
    if (d && !d.cancelled && d.path) {
      _toast(`نقشه اتوکد DXF اتصالات پیچی ذخیره شد (${d.sheets || 1} شیت S-05B): ${d.path}`);
    }
  }

  return {
    runDesign, applyData: _applySummary, renderTypesTable, toggleMerge, selectType,
    overrideSelectedType, splitFailedSelected, mergeSelected, locateOnPlan,
    setBottomViewMode, exportWord, exportExcel, exportDXF,
  };
})();
