/* ui_web/assets/app.js
   کنترلر کامل ۸ منوی مستقل دسکتاپ SteelConnPro v2 متصل به PyWebView Backend API
*/

window.App = (() => {
  const $ = (id) => document.getElementById(id);

  const state = {
    logSeq: 0,
    hasSnap: false,
    cases: [],
    combos: [],
    catalog: [],
    selectedSections: new Map(),
    typesData: [],
    selectedMergeIds: new Set(),
    scwbRows: [],
    pzRows: [],
    gussetsData: [],
    fbRows: [],
    bomData: null,
    planData: null,
    planBaseVB: null,
    planCurVB: null,
    planHighlight: null, // { typeId, stories, kind, meta }
    sdSections: [],
    sdActiveName: null,
  };

  function setBusy(busy, text = 'آماده به کار') {
    const el = $('busyIndicator');
    el.classList.toggle('busy', busy);
    $('busyText').textContent = text;
  }

  let _toastTimer = null;
  function toast(msg, type = 'ok') {
    if (window.UXPro && typeof window.UXPro.showToast === 'function') {
      window.UXPro.showToast(msg, type);
      return;
    }
    const box = $('toastBox');
    if (!box) return;
    box.textContent = msg;
    box.className = 'toast ' + type;
    box.style.display = 'block';
    clearTimeout(_toastTimer);
    _toastTimer = setTimeout(() => { box.style.display = 'none'; }, 4200);
  }

  async function callApi(method, args = [], busyMsg = 'در حال پردازش...') {
    if (!window.pywebview || !window.pywebview.api) {
      toast('ارتباط با هسته پایتون برقرار نیست.', 'err');
      return null;
    }
    setBusy(true, busyMsg);
    try {
      const res = await window.pywebview.api[method](...args);
      if (!res || !res.ok) {
        toast((res && res.error) ? res.error : 'خطای نامشخص در اجرا', 'err');
        return null;
      }
      return res.data;
    } catch (e) {
      toast(String(e), 'err');
      return null;
    } finally {
      setBusy(false, 'آماده به کار');
      if (window.ProjectHealthUI && typeof window.ProjectHealthUI.scheduleRefresh === 'function') {
        window.ProjectHealthUI.scheduleRefresh(220);
      }
    }
  }

  function bindTooltips(container) {
    const tip = $('floatingTip');
    container.querySelectorAll('[data-tip]').forEach((el) => {
      el.addEventListener('mouseenter', (ev) => {
        tip.innerHTML = el.getAttribute('data-tip');
        tip.style.display = 'block';
        moveTip(ev);
      });
      el.addEventListener('mousemove', moveTip);
      el.addEventListener('mouseleave', () => { tip.style.display = 'none'; });
    });
  }
  function moveTip(ev) {
    const tip = $('floatingTip');
    tip.style.left = Math.min(window.innerWidth - 320, ev.clientX + 14) + 'px';
    tip.style.top = Math.min(window.innerHeight - 130, ev.clientY + 14) + 'px';
  }

  function initNav() {
    document.querySelectorAll('.nav-btn').forEach((btn) => {
      btn.addEventListener('click', () => {
        const key = btn.dataset.page;
        document.querySelectorAll('.nav-btn').forEach((b) => b.classList.remove('active'));
        btn.classList.add('active');
        document.querySelectorAll('.page').forEach((p) => p.classList.remove('active'));
        $('page-' + key).classList.add('active');
        if (key === 'floorplan' && !state.planData && state.hasSnap && !state.skipNextAutoPlan) loadFloorPlan();
        if (key === 'staircase' && window.StairUI) StairUI.onPageOpen();
        if (key === 'composite' && window.CompositeUI) CompositeUI.onPageOpen();
        if (key === 'baseplate' && window.BasePlateUI) BasePlateUI.onPageOpen();
        if (key === 'colsplice' && window.ColumnSpliceUI) ColumnSpliceUI.onPageOpen();
        if (key === 'standalone' && window.StandaloneUI) StandaloneUI.onPageOpen();
        if (key === 'custom-types' && window.CustomTypesUI) CustomTypesUI.onPageOpen();
        if (window.CadWorkbench) CadWorkbench.syncNavUI(key);
        if (window.UXPro && typeof UXPro.updateBreadcrumb === 'function') UXPro.updateBreadcrumb(key);
        setTimeout(() => window.dispatchEvent(new Event('resize')), 40);
      });
    });
  }

  function switchSubtab(btn, paneId) {
    const parent = btn.closest('.card');
    parent.querySelectorAll(':scope > .subtabs > .subtab-btn').forEach((b) => b.classList.remove('active'));
    parent.querySelectorAll(':scope > .subtab-pane').forEach((p) => { p.classList.remove('active'); p.style.display = 'none'; });
    btn.classList.add('active');
    const target = $(paneId);
    if (target) {
      target.classList.add('active');
      target.style.display = (paneId === 'des-rigid' || paneId === 'des-simple' || paneId === 'des-bolted' || paneId === 'des-continuous') ? 'flex' : 'block';
    }
    if (window.UXPro && typeof UXPro.updateBreadcrumb === 'function') {
      UXPro.updateBreadcrumb(null, btn ? btn.textContent.trim() : '');
    }
    setTimeout(() => window.dispatchEvent(new Event('resize')), 45);
  }

  function toggleTheme() {
    if (window.CadWorkbench && typeof CadWorkbench.toggleThemeMode === 'function') { CadWorkbench.toggleThemeMode(); return; }
    document.body.classList.toggle('light');
    if (window.Building3D) Building3D.syncTheme();
  }
  function toggleLogDock() { $('logDock').classList.toggle('collapsed'); }

  async function pollLogs() {
    if (!window.pywebview || !window.pywebview.api) return;
    try {
      const res = await window.pywebview.api.poll_logs(state.logSeq);
      if (res && res.ok && res.data.items.length) {
        const body = $('logBody');
        for (const it of res.data.items) {
          const div = document.createElement('div');
          div.className = 'log-line ' + it.level;
          div.textContent = it.text;
          body.appendChild(div);
        }
        state.logSeq = res.data.last_seq;
        body.scrollTop = body.scrollHeight;
      }
    } catch (_) {}
  }

  async function clearLogs() {
    await callApi('clear_logs', [], 'پاک کردن لاگ...');
    $('logBody').innerHTML = '';
  }

  async function showDiagnostics() {
    const d = await callApi('get_diagnostics_report', [], 'دریافت گزارش دیباگ...');
    if (!d) return;
    $('diagText').textContent = d.summary_text;
    $('diagModal').classList.add('open');
  }

  async function saveConfig() {
    const d = await callApi('save_session_config', [], 'ذخیره تنظیمات...');
    if (d && !d.cancelled) toast('تنظیمات پروژه ذخیره شد.');
  }

  async function loadConfig() {
    const d = await callApi('load_session_config', [], 'بارگذاری تنظیمات...');
    if (d && !d.cancelled) {
      applyConfigToUI(d.config);
      toast('تنظیمات پروژه بارگذاری شد.');
    }
  }

  function applyConfigToUI(cfg) {
    const p = cfg.design || {};
    if (p.conn_type_x) $('desConnX').value = p.conn_type_x;
    if (p.ductility_x) $('desDucX').value = p.ductility_x;
    if (p.conn_type_y) $('desConnY').value = p.conn_type_y;
    if (p.ductility_y) $('desDucY').value = p.ductility_y;
    if (p.bolt_grade) $('desBoltGrade').value = p.bolt_grade;
    if (p.weld_electrode) $('desWeld').value = p.weld_electrode;
    if (p.max_plate_thickness_mm) $('desMaxPlate').value = p.max_plate_thickness_mm;
    $('desAutoST52').checked = p.auto_upgrade_plate_to_st52 !== false;
    if (p.available_plate_thicknesses_mm) $('desPlates').value = p.available_plate_thicknesses_mm.join(',');
    if (p.max_types_per_group) $('desMaxTypes').value = p.max_types_per_group;
    if (p.force_ratio_merge_tol != null) $('desTolPct').value = Math.round(p.force_ratio_merge_tol * 100);
  }

  async function boot() {
    initNav();
    const d = await callApi('get_initial_state', [], 'راه‌اندازی هسته...');
    if (!d) return;

    const bHost = $('boltCheckboxes');
    const allowed = new Set(d.config.design.allowed_bolts || []);
    bHost.innerHTML = d.bolt_order.map((b) =>
      `<label class="chk"><input type="checkbox" class="bolt-chk" value="${b}" ${allowed.has(b) ? 'checked' : ''}/> ${b}</label>`
    ).join('');

    applyConfigToUI(d.config);
    await loadPreprocessorCatalog();
    previewCustomSection();
    setInterval(pollLogs, 700);
    if (window.CadWorkbench && typeof CadWorkbench.restoreSavedPage === 'function') {
      setTimeout(() => CadWorkbench.restoreSavedPage(), 40);
    }
  }

  // ==================== منوی ۱: اتصال و نگاشت بارها ====================
  function updateSnapshotUI(summary) {
    if (!summary) return;
    state.hasSnap = true;
    const badge = $('modelBadge');
    badge.classList.add('ready');
    $('badgeTitle').textContent = summary.filename;
    $('badgeMeta').textContent = `تیر گیردار: ${summary.beams_fixed} | ستون: ${summary.columns_total} | ${summary.stories.length} طبقه`;

    $('kpiBeams').textContent = `${summary.beams_total} (${summary.beams_fixed})`;
    $('kpiCols').textContent = summary.columns_total;
    $('kpiBraces').textContent = summary.braces_total;
    $('kpiJoints').textContent = summary.joints_total;
    $('kpiSecs').textContent = `${summary.sections_valid}/${summary.sections_total}`;
    $('kpiStories').textContent = summary.stories.length;

    const sel = $('selPlanStory');
    sel.innerHTML = summary.stories.map((s) => `<option value="${s}">${s}</option>`).join('');
    if ($('stPlanStory')) $('stPlanStory').innerHTML = summary.stories.map((s) => `<option value="${s}">${s}</option>`).join('');
    if ($('compStory')) $('compStory').innerHTML = '<option value="ALL">همه طبقات</option>' + summary.stories.map((s) => `<option value="${s}">${s}</option>`).join('');
    if ($('bpStory')) $('bpStory').innerHTML = '<option value="ALL">همه طبقات پایه</option>' + summary.stories.map((s) => `<option value="${s}">${s}</option>`).join('');
    if ($('brStoryFilter')) $('brStoryFilter').innerHTML = '<option value="ALL">همه طبقات</option>' + summary.stories.map((s) => `<option value="${s}">${s}</option>`).join('');
    _populateIfcStories(summary.stories);
    _updateTashdidBadge(summary);
    state.planData = null;
    if (window.CadWorkbench) CadWorkbench.onModelLoaded(summary);
  }

  function applyLoadsPayload(lp) {
    if (!lp) return;
    state.cases = lp.cases || [];
    state.combos = lp.combos || [];
    $('facDead').value = lp.factors.dead;
    $('facLFull').value = lp.factors.live_full;
    $('facLRed').value = lp.factors.live_reduced;
    $('facSnow').value = lp.factors.snow;
    if ($('selTashdidMode')) $('selTashdidMode').value = lp.tashdid_mode || 'SAME_MODEL_COMBO';
    if ($('entTashPath')) $('entTashPath').value = lp.tashdid_edb_path || '';
    if ($('selTashdidEtabs') && lp.tashdid_pid) $('selTashdidEtabs').value = String(lp.tashdid_pid);
    if ($('selPrimaryEtabs') && lp.primary_etabs_pid) $('selPrimaryEtabs').value = String(lp.primary_etabs_pid);
    onTashdidModeChange();
    renderGravityTable();
    renderComboTable();
  }

  function renderGravityTable() {
    const q = ($('searchGrav').value || '').toLowerCase();
    const list = state.cases.filter((c) => !q || c.name.toLowerCase().includes(q));
    list.sort((a, b) => (a.role === 'IGNORE') - (b.role === 'IGNORE'));
    const body = $('tblGravBody');
    if (!list.length) { body.innerHTML = '<tr><td colspan="3" style="text-align:center;color:var(--muted)">موردی یافت نشد.</td></tr>'; return; }
    body.innerHTML = list.slice(0, 150).map((c) => `<tr>
      <td class="ltr">${c.name}</td><td>${c.ptype}</td>
      <td><select onchange="App.setCaseRole('${c.name.replace(/'/g, "\\'")}', this.value)">
        <option value="IGNORE" ${c.role === 'IGNORE' ? 'selected' : ''}>نادیده</option>
        <option value="DEAD" ${c.role === 'DEAD' ? 'selected' : ''}>Dead (مرده)</option>
        <option value="LIVE_FULL" ${c.role === 'LIVE_FULL' ? 'selected' : ''}>Live 100% (پارکینگ/انبار)</option>
        <option value="LIVE_RED" ${c.role === 'LIVE_RED' ? 'selected' : ''}>Live 50% (مسکونی/اداری)</option>
        <option value="SNOW" ${c.role === 'SNOW' ? 'selected' : ''}>Snow (برف)</option>
      </select></td></tr>`).join('');
  }

  function renderComboTable() {
    const q = ($('searchCombo').value || '').toLowerCase();
    const only = $('chkOnlyAssigned').checked;
    const list = state.combos.filter((c) => (!q || c.name.toLowerCase().includes(q)) && (!only || c.role !== 'IGNORE'));
    list.sort((a, b) => (a.role === 'IGNORE') - (b.role === 'IGNORE'));
    const body = $('tblComboBody');
    if (!list.length) { body.innerHTML = '<tr><td colspan="2" style="text-align:center;color:var(--muted)">موردی یافت نشد.</td></tr>'; return; }
    body.innerHTML = list.slice(0, 150).map((c) => `<tr>
      <td class="ltr">${c.name}</td>
      <td><select onchange="App.setComboRole('${c.name.replace(/'/g, "\\'")}', this.value)">
        <option value="IGNORE" ${c.role === 'IGNORE' ? 'selected' : ''}>نادیده</option>
        <option value="QUAKE_X" ${c.role === 'QUAKE_X' ? 'selected' : ''}>Quake X</option>
        <option value="QUAKE_Y" ${c.role === 'QUAKE_Y' ? 'selected' : ''}>Quake Y</option>
        <option value="TASHDID_X" ${c.role === 'TASHDID_X' ? 'selected' : ''}>Tashdid X (Ω0)</option>
        <option value="TASHDID_Y" ${c.role === 'TASHDID_Y' ? 'selected' : ''}>Tashdid Y (Ω0)</option>
      </select></td></tr>`).join('');
  }

  function setCaseRole(name, role) { const x = state.cases.find((c) => c.name === name); if (x) x.role = role; }
  function setComboRole(name, role) { const x = state.combos.find((c) => c.name === name); if (x) x.role = role; }


  function _fillEtabsDropdowns(instances) {
    const list = Array.isArray(instances) ? instances : [];
    const pSel = $('selPrimaryEtabs');
    const tSel = $('selTashdidEtabs');
    if (pSel) {
      const prev = pSel.value || '0';
      pSel.innerHTML = '<option value="0">تشخیص خودکار (Auto)</option>' +
        list.map((x) => `<option value="${x.pid}">${x.display}</option>`).join('');
      if ([...pSel.options].some((o) => o.value === prev)) pSel.value = prev;
    }
    if (tSel) {
      const prev = tSel.value || '0';
      tSel.innerHTML = '<option value="0">-- انتخاب پنجره تشدید --</option>' +
        list.map((x) => `<option value="${x.pid}">${x.display}</option>`).join('');
      if ([...tSel.options].some((o) => o.value === prev)) tSel.value = prev;
    }
  }

  async function refreshEtabsInstances(silent = false) {
    if (!window.pywebview || !window.pywebview.api) return;
    const d = silent
      ? await window.pywebview.api.list_open_etabs_instances().then((r) => (r && r.ok ? r.data : null)).catch(() => null)
      : await callApi('list_open_etabs_instances', [], 'در حال اسکن پنجره‌های باز ETABS...');
    if (!d) return;
    _fillEtabsDropdowns(d.instances || []);
    if (!silent) {
      const n = (d.instances || []).length;
      toast(n > 0 ? `${n} پنجره باز ETABS شناسایی شد.` : 'هیچ پنجره باز ETABS پیدا نشد.', n > 0 ? 'ok' : 'warn');
    }
  }

  function onTashdidModeChange() {
    const m = $('selTashdidMode') ? $('selTashdidMode').value : 'SAME_MODEL_COMBO';
    if ($('selTashdidEtabs')) $('selTashdidEtabs').style.display = (m === 'ACTIVE_INSTANCE') ? '' : 'none';
    const isFile = (m === 'SEPARATE_EDB' || m === 'SEPARATE_SNAPSHOT');
    if ($('entTashPath')) {
      $('entTashPath').style.display = isFile ? '' : 'none';
      $('entTashPath').placeholder = (m === 'SEPARATE_SNAPSHOT') ? 'مسیر tashdid_snapshot.json...' : 'مسیر tashdid.edb...';
    }
    if ($('btnBrowseTash')) $('btnBrowseTash').style.display = isFile ? '' : 'none';
    if (m === 'ACTIVE_INSTANCE' && $('selTashdidEtabs') && $('selTashdidEtabs').options.length <= 1) {
      refreshEtabsInstances(true);
    }
  }

  function _updateTashdidBadge(summary) {
    const b = $('tashdidBadge');
    if (!b || !summary) return;
    const ti = summary.tashdid_source_info || {};
    const nRec = Number(summary.tashdid_records_total || 0);
    const nBase = Number(summary.base_columns_total || 0);
    if (nRec > 0) {
      const modeLbl = ti.mode === 'ACTIVE_INSTANCE' ? `پنجره PID ${ti.pid}` : (ti.mode === 'SEPARATE_EDB' ? 'فایل .edb جدا' : (ti.mode === 'SEPARATE_SNAPSHOT' ? 'اسنپ‌شات جدا' : 'همین مدل'));
      b.textContent = `تشدید: ${modeLbl} | ${nBase} ستون پی (${nRec} رکورد)`;
      b.className = ti.is_fallback_normal_quake ? 'pill warn' : 'pill ok';
    } else {
      b.textContent = 'تشدید: بدون رکورد پای ستون';
      b.className = 'pill warn';
    }
  }

  async function importTashdidOnly() {
    const mode = $('selTashdidMode') ? $('selTashdidMode').value : 'ACTIVE_INSTANCE';
    const pid = Number($('selTashdidEtabs') ? $('selTashdidEtabs').value : 0) || 0;
    const path = $('entTashPath') ? $('entTashPath').value : '';
    const d = await callApi('import_tashdid_into_loaded_snapshot', [mode, pid, path], 'در حال وارد کردن نیروهای علامت‌دار تشدید و رکوردهای پای ستون...');
    if (!d) return;
    updateSnapshotUI(d.snapshot_summary);
    if (d.loads_payload) applyLoadsPayload(d.loads_payload);
    toast(`✔ نیروهای تشدید ثبت شد (${(d.tashdid_info && d.tashdid_info.base_records_count) || 0} رکورد پای ستون — برای ماندگاری «ذخیره Snapshot» را بزنید).`);
  }

  async function connectEtabs() {
    const pPid = Number($('selPrimaryEtabs') ? $('selPrimaryEtabs').value : 0) || null;
    const d = await callApi('connect_etabs_and_inspect', [pPid], 'در حال اتصال به ETABS و خواندن بارها...');
    if (!d) return;
    if (d.open_instances) _fillEtabsDropdowns(d.open_instances);
    if ($('selPrimaryEtabs') && d.etabs_info.pid) $('selPrimaryEtabs').value = String(d.etabs_info.pid);
    const pidTxt = d.etabs_info.pid ? `PID ${d.etabs_info.pid} | ` : '';
    $('etabsStatusTxt').textContent = `متصل به ETABS ${d.etabs_info.version} | ${pidTxt}${d.etabs_info.filename} (${d.etabs_info.locked ? 'تحلیل‌شده' : 'تحلیل‌نشده'})`;
    $('chkExtractForces').checked = !!d.etabs_info.locked;
    applyLoadsPayload(d.loads_payload);
    toast('اتصال موفق بود. نگاشت بارها را بررسی کرده و استخراج کامل را بزنید.');
  }

  async function saveLoadMapping() {
    const payload = {
      cases: state.cases, combos: state.combos,
      factors: { dead: $('facDead').value, live_full: $('facLFull').value, live_reduced: $('facLRed').value, snow: $('facSnow').value },
      tashdid_mode: $('selTashdidMode') ? $('selTashdidMode').value : 'SAME_MODEL_COMBO',
      tashdid_edb_path: $('entTashPath') ? $('entTashPath').value : '',
      tashdid_pid: Number($('selTashdidEtabs') ? $('selTashdidEtabs').value : 0) || 0,
      primary_etabs_pid: Number($('selPrimaryEtabs') ? $('selPrimaryEtabs').value : 0) || 0,
    };
    const d = await callApi('save_load_mapping', [payload], 'ثبت نگاشت بارها...');
    if (d) toast('نگاشت بارها با موفقیت ثبت شد.');
  }

  async function browseTashdid() {
    const m = $('selTashdidMode') ? $('selTashdidMode').value : 'SEPARATE_EDB';
    const apiFn = (m === 'SEPARATE_SNAPSHOT') ? 'browse_tashdid_snapshot' : 'browse_tashdid_edb';
    const d = await callApi(apiFn, [], 'انتخاب فایل تشدید...');
    if (d && d.path) { $('entTashPath').value = d.path; if ($('selTashdidMode')) $('selTashdidMode').value = (m === 'SEPARATE_SNAPSHOT') ? 'SEPARATE_SNAPSHOT' : 'SEPARATE_EDB'; onTashdidModeChange(); }
  }

  async function extractEtabs() {
    await saveLoadMapping();
    const pPid = Number($('selPrimaryEtabs') ? $('selPrimaryEtabs').value : 0) || null;
    const d = await callApi('extract_full_from_etabs', [$('chkExtractForces').checked, pPid], 'در حال استخراج کامل مدل از ETABS...');
    if (!d) return;
    updateSnapshotUI(d.snapshot_summary);
    applyLoadsPayload(d.loads_payload);
    applySectionsReviewPayload(d.sections_review, true);
    toast('مدل با موفقیت از ETABS استخراج شد.');
  }

  async function loadSnapshot() {
    const d = await callApi('load_snapshot_dialog', [], 'در حال بارگذاری Snapshot آفلاین...');
    if (!d || d.cancelled) return;
    $('etabsStatusTxt').textContent = `حالت آفلاین | ${d.snapshot_summary.filename} (ETABS ${d.snapshot_summary.etabs_version})`;
    updateSnapshotUI(d.snapshot_summary);
    applyLoadsPayload(d.loads_payload);
    applySectionsReviewPayload(d.sections_review, true);
    toast('Snapshot آفلاین بارگذاری شد.');
  }


  // ==================== پنجره بررسی و تأیید مقاطع Section Designer ====================
  function applySectionsReviewPayload(sr, autoOpen = false) {
    if (!sr) return;
    state.sdSections = (sr.sections || []).map((s) => ({ ...s }));
    const unv = Number(sr.unverified_sd_count || 0);
    const totSd = Number(sr.sd_count || 0);
    const cntEl = $('sdBtnCount');
    if (cntEl) {
      cntEl.textContent = unv > 0 ? `${unv} نیازمند تأیید` : `${totSd} SD`;
      cntEl.className = unv > 0 ? 'pill bad' : 'pill ok';
    }
    if (autoOpen && unv > 0) {
      openSectionReview(true);
      toast(`${unv} مقطع Section Designer / نیازمند بررسی شناسایی شد — لطفاً نوع و ابعاد را تأیید کنید.`, 'ok');
    }
  }

  async function openSectionReview(onlyNeedsDefault = true) {
    if (!state.sdSections || !state.sdSections.length) {
      const d = await callApi('get_sections_for_review', [], 'بارگذاری لیست مقاطع مدل...');
      if (!d) return;
      applySectionsReviewPayload(d, false);
    }
    if ($('sdOnlyNeeds')) $('sdOnlyNeeds').checked = Boolean(onlyNeedsDefault && state.sdSections.some((s) => s.needs_review));
    $('sdReviewModal').classList.add('open');
    renderSdReviewTable();
    const first = _getFilteredSdSections()[0] || state.sdSections[0];
    if (first) requestAnimationFrame(() => selectSdSection(first.name));
  }

  function closeSectionReview() {
    $('sdReviewModal').classList.remove('open');
  }

  function _getFilteredSdSections() {
    const q = ($('sdSearch') ? $('sdSearch').value : '').toLowerCase();
    const onlyNeeds = $('sdOnlyNeeds') ? $('sdOnlyNeeds').checked : false;
    return (state.sdSections || []).filter((s) =>
      (!onlyNeeds || s.needs_review || (!s.verified && s.is_sd)) &&
      (!q || s.name.toLowerCase().includes(q) || s.shape_family.toLowerCase().includes(q))
    );
  }

  function renderSdReviewTable() {
    const list = _getFilteredSdSections();
    const unv = (state.sdSections || []).filter((s) => s.needs_review && !s.verified).length;
    if ($('sdModalBadge')) {
      $('sdModalBadge').textContent = unv > 0 ? `${unv} مقطع در انتظار تأیید` : 'همه مقاطع SD تأیید شدند';
      $('sdModalBadge').className = unv > 0 ? 'pill warn' : 'pill ok';
    }
    const body = $('tblSdReviewBody');
    if (!body) return;
    if (!list.length) {
      body.innerHTML = '<tr><td colspan="5" style="text-align:center;color:var(--muted)">مقطع نیازمند بررسی یافت نشد (تیک فیلتر را بردارید تا همه مقاطع را ببینید).</td></tr>';
      return;
    }
    body.innerHTML = list.map((s) => {
      const st = s.verified
        ? '<span class="pill ok">تأییدشده</span>'
        : (s.is_incomplete ? '<span class="pill bad">ناقص</span>' : (s.needs_review ? '<span class="pill warn">بررسی SD</span>' : '<span class="pill info">عادی</span>'));
      const selCls = (state.sdActiveName === s.name) ? 'selected' : '';
      return `<tr class="${selCls}" onclick="App.selectSdSection('${s.name.replace(/'/g, "\'")}')">
        <td class="ltr" style="font-weight:700;">${s.name}</td>
        <td class="ltr">${s.shape_family}</td>
        <td class="num">${s.d_mm}×${s.bf_mm} (${s.tf_mm}/${s.tw_mm})</td>
        <td class="num">${s.total_used}</td>
        <td>${st}</td>
      </tr>`;
    }).join('');
  }

  function _renderSdPreview(sec) {
    const isAsym = sec.shape_family === 'CRS_ASYM';
    const spec = {
      name: sec.name,
      shape: sec.shape_family === 'CRS' ? 'CRS_GENERAL' : sec.shape_family,
      d_mm: sec.d_mm, bf_mm: sec.bf_mm, tf_mm: sec.tf_mm, tw_mm: sec.tw_mm,
      d2_mm: isAsym ? (sec.d2_mm || sec.d_mm) : sec.d_mm,
      bf2_mm: isAsym ? (sec.bf2_mm || sec.bf_mm) : sec.bf_mm,
      tf2_mm: isAsym ? (sec.tf2_mm || sec.tf_mm) : sec.tf_mm,
      tw2_mm: isAsym ? (sec.tw2_mm || sec.tw_mm) : sec.tw_mm,
      back_to_back_mm: 20, weight_kg_m: '-',
    };
    if (typeof ThreeViewers !== 'undefined') {
      ThreeViewers.showSection('sdPreviewBox', spec);
    } else if ($('sdPreviewBox')) {
      $('sdPreviewBox').innerHTML = SVGDrawers.drawSection(spec);
    }
  }

  function selectSdSection(name) {
    const sec = (state.sdSections || []).find((s) => s.name === name);
    if (!sec) return;
    state.sdActiveName = name;
    $('sdSelTitle').textContent = `${sec.name}  (ETABS Type=${sec.prop_type_code} | ${sec.source})`;
    $('sdSelUsage').textContent = `تیر: ${sec.beams_cnt} | ستون: ${sec.cols_cnt} | مهاربند: ${sec.braces_cnt}`;

    const famSel = $('sdEditFam');
    const validOpts = Array.from(famSel.options).map((o) => o.value);
    famSel.value = validOpts.includes(sec.shape_family) ? sec.shape_family : 'I';
    $('sdEditD').value = sec.d_mm;
    $('sdEditBf').value = sec.bf_mm;
    $('sdEditTf').value = sec.tf_mm;
    $('sdEditTw').value = sec.tw_mm;
    const row2 = $('sdEditRow2');
    if (row2) {
      const isAsym = famSel.value === 'CRS_ASYM';
      row2.style.display = isAsym ? 'flex' : 'none';
      $('sdEditD2').value = sec.d2_mm || sec.d_mm;
      $('sdEditBf2').value = sec.bf2_mm || sec.bf_mm;
      $('sdEditTf2').value = sec.tf2_mm || sec.tf_mm;
      $('sdEditTw2').value = sec.tw2_mm || sec.tw_mm;
    }

    _renderSdPreview(sec);
    renderSdReviewTable();
  }

  function onSdFieldEdit() {
    const sec = (state.sdSections || []).find((s) => s.name === state.sdActiveName);
    if (!sec) return;
    sec.shape_family = $('sdEditFam').value;
    sec.d_mm = Number($('sdEditD').value) || 0;
    sec.bf_mm = Number($('sdEditBf').value) || 0;
    sec.tf_mm = Number($('sdEditTf').value) || 0;
    sec.tw_mm = Number($('sdEditTw').value) || 0;
    const row2 = $('sdEditRow2');
    if (row2) {
      const isAsym = sec.shape_family === 'CRS_ASYM';
      if (isAsym && row2.style.display === 'none') {
        $('sdEditD2').value = sec.d2_mm || sec.d_mm;
        $('sdEditBf2').value = sec.bf2_mm || sec.bf_mm;
        $('sdEditTf2').value = sec.tf2_mm || sec.tf_mm;
        $('sdEditTw2').value = sec.tw2_mm || sec.tw_mm;
      }
      row2.style.display = isAsym ? 'flex' : 'none';
      if (isAsym) {
        sec.d2_mm = Number($('sdEditD2').value) || 0;
        sec.bf2_mm = Number($('sdEditBf2').value) || 0;
        sec.tf2_mm = Number($('sdEditTf2').value) || 0;
        sec.tw2_mm = Number($('sdEditTw2').value) || 0;
      }
    }
    sec.is_incomplete = !(sec.d_mm > 0 && sec.bf_mm > 0 && (sec.shape_family === 'RECT' || (sec.tf_mm > 0 && sec.tw_mm > 0)) && (sec.shape_family !== 'CRS_ASYM' || (sec.d2_mm > 0 && sec.bf2_mm > 0 && sec.tf2_mm > 0 && sec.tw2_mm > 0)));
    sec._dirty = true;
    _renderSdPreview(sec);
    renderSdReviewTable();
  }

  function confirmCurrentSdSection() {
    const sec = (state.sdSections || []).find((s) => s.name === state.sdActiveName);
    if (!sec) return;
    sec.verified = true;
    sec._dirty = true;
    renderSdReviewTable();
    const nextUnv = _getFilteredSdSections().find((s) => !s.verified);
    if (nextUnv) {
      selectSdSection(nextUnv.name);
    } else {
      toast('همه مقاطع این لیست تأیید شدند؛ برای اعمال نهایی «تأیید و ثبت همه در مدل» را بزنید.');
    }
  }

  async function saveAllSdSections() {
    const toSend = (state.sdSections || [])
      .filter((s) => s._dirty || s.needs_review || s.verified)
      .map((s) => ({
        name: s.name, shape_family: s.shape_family,
        d_mm: s.d_mm, bf_mm: s.bf_mm, tf_mm: s.tf_mm, tw_mm: s.tw_mm,
        d2_mm: s.d2_mm || 0, bf2_mm: s.bf2_mm || 0, tf2_mm: s.tf2_mm || 0, tw2_mm: s.tw2_mm || 0,
        verified: true,
      }));
    const d = await callApi('update_sections_geometry', [toSend], 'در حال ثبت نوع و ابعاد تأییدشده مقاطع در مدل...');
    if (!d) return;
    updateSnapshotUI(d.snapshot_summary);
    applySectionsReviewPayload(d.sections_review, false);
    closeSectionReview();
    toast(`تأیید شد: ${d.verified_count} مقطع ثبت و ${d.changed_count} مقطع ویرایش شدند. (برای ذخیره دائمی «ذخیره Snapshot» را بزنید)`);
  }

  async function saveSnapshot() {
    const d = await callApi('save_snapshot_dialog', [], 'ذخیره Snapshot...');
    if (d && !d.cancelled) toast('Snapshot با موفقیت ذخیره شد.');
  }

  // ==================== منوی ۲: Pre-Processor ====================
  async function loadPreprocessorCatalog() {
    const mat = $('selCatMat').value;
    const d = await callApi('get_preprocessor_catalog', [mat], 'بارگذاری کاتالوگ مقاطع...');
    if (!d) return;
    state.catalog = d.catalog;
    $('selCatGroup').innerHTML = state.catalog.map((g, idx) => `<option value="${idx}">${g.group} (${g.items.length})</option>`).join('');
    renderCatalogGroup();
  }

  function renderCatalogGroup() {
    const idx = Number($('selCatGroup').value) || 0;
    const grp = state.catalog[idx];
    if (!grp) return;
    const host = $('catalogChips');
    host.innerHTML = grp.items.map((it, i) => {
      const ch = state.selectedSections.has(it.name);
      return `<div class="cat-chip ${ch ? 'checked' : ''}" onclick="App.clickCatalogItem(${idx}, ${i})">
        <span class="ltr" style="font-weight:700;">${it.name}</span>
        <span class="w">${it.weight_kg_m}kg/m</span>
      </div>`;
    }).join('');
    updateSecCount();
  }

  function clickCatalogItem(gIdx, iIdx) {
    const it = state.catalog[gIdx].items[iIdx];
    if (state.selectedSections.has(it.name)) state.selectedSections.delete(it.name);
    else state.selectedSections.set(it.name, it);
    ThreeViewers.showSection('secPreviewSvg', it);
    renderCatalogGroup();
  }

  function toggleGroupAll(selectAll) {
    const idx = Number($('selCatGroup').value) || 0;
    const grp = state.catalog[idx];
    if (!grp) return;
    for (const it of grp.items) {
      if (selectAll) state.selectedSections.set(it.name, it);
      else state.selectedSections.delete(it.name);
    }
    renderCatalogGroup();
  }

  function readCustomSpec() {
    const d = Number($('custD').value) || 400, bf = Number($('custBf').value) || 200;
    const tf = Number($('custTf').value) || 15, tw = Number($('custTw').value) || 10;
    return {
      name: ($('custName').value || 'CUSTOM').trim(),
      shape: $('custShape').value,
      material: $('selCatMat').value,
      d_mm: d, bf_mm: bf, tf_mm: tf, tw_mm: tw, back_to_back_mm: 0,
      weight_kg_m: '-',
    };
  }

  function previewCustomSection() { ThreeViewers.showSection('secPreviewSvg', readCustomSpec()); }

  function addCustomSection() {
    const sp = readCustomSpec();
    state.selectedSections.set(sp.name, sp);
    previewCustomSection();
    updateSecCount();
    toast(`مقطع ${sp.name} به لیست تزریق اضافه شد.`);
  }

  function clearSelectedSections() { state.selectedSections.clear(); renderCatalogGroup(); }
  function updateSecCount() { $('lblSelectedSecCount').textContent = `${state.selectedSections.size} مقطع انتخاب شده برای تزریق`; }

  async function injectSections() {
    const items = Array.from(state.selectedSections.values());
    const d = await callApi('inject_selected_sections', [items], 'در حال تزریق مصالح و مقاطع به ETABS...');
    if (d) toast(`تزریق کامل شد: ${d.sections_summary}`);
  }

  function getComboReq() {
    return {
      ex_cases: $('cmbEx').value, ey_cases: $('cmbEy').value,
      omega_x: $('cmbOx').value, omega_y: $('cmbOy').value,
      rho_x: $('cmbRx').value, rho_y: $('cmbRy').value,
      ev_factor: $('cmbEv').value, overwrite: $('cmbOverwrite').checked,
    };
  }

  async function previewCombos() {
    const d = await callApi('preview_inbc6_combos', [getComboReq()], 'تولید ترکیب‌بارها...');
    if (!d) return;
    $('tblInbcBody').innerHTML = d.combos.map((c) => `<tr><td class="ltr" style="font-weight:700;">${c.name}</td><td class="ltr">${c.expr}</td></tr>`).join('');
  }

  async function injectCombos() {
    const d = await callApi('inject_inbc6_combos', [getComboReq()], 'در حال تزریق ترکیب‌بارهای مبحث ۶ به ETABS...');
    if (d) toast(d.summary);
  }

  function getClonerReq() {
    return {
      mk_drift: $('clnDrift').checked, mk_tashdid: $('clnTash').checked, mk_ro: $('clnRo').checked,
      drift_x: $('clnDx').value, drift_y: $('clnDy').value,
      omega_x: $('clnOx').value, omega_y: $('clnOy').value,
      rho_x: $('clnRx').value, rho_y: $('clnRy').value, run_analysis: $('clnRun').checked,
    };
  }

  async function previewCloner() {
    const d = await callApi('preview_cloner_2800', [getClonerReq()], 'خواندن ضرایب زلزله از ETABS...');
    if (!d) return;
    let out = '--- بارهای زلزله شناسایی‌شده در مدل ---\n';
    for (const l of d.loads) out += `  ${l.name} | ${l.kind} | dir=${l.direction} | C=${l.value} | k=${l.k}\n`;
    out += '\n--- پیش‌نمایش تغییرات زیرمدل‌ها (Dry-Run) ---\n';
    for (const [k, lines] of Object.entries(d.plan)) {
      out += `\n[${k}/]:\n` + lines.map((x) => '  • ' + x).join('\n') + '\n';
    }
    $('clonerOut').textContent = out;
  }

  async function executeCloner() {
    const d = await callApi('execute_cloner_2800', [getClonerReq()], 'در حال ساخت زیرمدل‌های ۲۸۰۰ در پس‌زمینه...');
    if (!d) return;
    $('clonerOut').textContent = 'زیرمدل‌ها با موفقیت ساخته شدند:\n' + d.created.map((c) => `✔ ${c.type}: ${c.path}`).join('\n');
    toast('زیرمدل‌های ۲۸۰۰ ساخته شدند.');
  }

  // ==================== منوی ۳: طراحی و تیپ‌بندی ====================
  async function runDesign() {
    const bolts = Array.from(document.querySelectorAll('.bolt-chk:checked')).map((el) => el.value);
    const pDict = {
      conn_type_x: $('desConnX').value, ductility_x: $('desDucX').value,
      conn_type_y: $('desConnY').value, ductility_y: $('desDucY').value,
      bolt_grade: $('desBoltGrade').value, weld_electrode: $('desWeld').value,
      max_plate_thickness_mm: Number($('desMaxPlate').value) || 40,
      auto_upgrade_plate_to_st52: $('desAutoST52').checked,
      allowed_bolts: bolts,
      available_plate_thicknesses_mm: $('desPlates').value,
      max_types_per_group: Number($('desMaxTypes').value) || 3,
      force_ratio_merge_tol_pct: Number($('desTolPct').value) || 15,
      beam_limit: Number($('desLimit').value) || 0,
      enable_typification: true,
    };
    const d = await callApi('run_connection_design', [pDict], 'در حال طراحی و تیپ‌بندی اتصالات...');
    if (!d) return;
    $('wasteOptBanner').style.display = 'none';
    updateDesignResults(d);
    toast(`طراحی کامل شد: ${d.total_beams_designed} تیر در ${d.total_types_created} تیپ.`);
  }

  function updateDesignResults(d, preserveTypeId = null) {
    state.typesData = d.types || [];
    state.selectedMergeIds.clear();
    if ($('kpiDesBeams')) $('kpiDesBeams').textContent = d.total_beams_designed;
    if ($('kpiDesTypes')) $('kpiDesTypes').textContent = d.total_types_created;
    if ($('kpiDesRed')) $('kpiDesRed').textContent = d.reduction_ratio_pct + '%';
    if ($('kpiDesPass')) $('kpiDesPass').textContent = d.types_pass;
    if ($('kpiDesCheck')) $('kpiDesCheck').textContent = d.types_check;
    renderTypesTable();
    const tgt = preserveTypeId && state.typesData.some((g) => g.type_id === preserveTypeId)
      ? preserveTypeId
      : (state.typesData.length ? state.typesData[0].type_id : null);
    if (tgt) selectType(tgt);
  }

  function renderTypesTable() {
    const q = ($('searchTypes').value || '').toLowerCase();
    const list = state.typesData.filter((g) => !q || g.type_id.toLowerCase().includes(q) || g.beam_section.toLowerCase().includes(q));
    const body = $('tblTypesBody');
    if (!list.length) { body.innerHTML = '<tr><td colspan="7" style="text-align:center;color:var(--muted)">تیپی یافت نشد.</td></tr>'; return; }
    body.innerHTML = list.map((g) => {
      const r = g.design;
      const pill = r.all_checks_ok ? '<span class="pill ok">PASS</span>' : '<span class="pill bad">CHECK</span>';
      return `<tr onclick="App.selectType('${g.type_id}')" id="tr-type-${g.type_id}">
        <td onclick="event.stopPropagation()"><input type="checkbox" ${state.selectedMergeIds.has(g.type_id) ? 'checked' : ''} onchange="App.toggleMerge('${g.type_id}', this.checked)"/></td>
        <td class="ltr" style="font-weight:700;">${g.type_id}</td>
        <td class="ltr">${g.conn_type}</td>
        <td class="ltr">${g.beam_section}</td>
        <td class="num">${g.member_count}</td>
        <td class="num">${r.max_dcr.toFixed(3)}</td>
        <td>${pill} <button class="btn btn-sm" style="padding:1px 5px;font-size:10px;" onclick="event.stopPropagation();App.locateRigidTypeById('${g.type_id}')" title="مشاهده روی پلان">📍</button></td>
      </tr>`;
    }).join('');
  }

  function toggleMerge(tid, checked) {
    if (checked) state.selectedMergeIds.add(tid); else state.selectedMergeIds.delete(tid);
  }

  function selectType(tid) {
    const grp = state.typesData.find((g) => g.type_id === tid);
    if (!grp) return;
    state.selectedTypeId = tid;
    if ($('overrideRigidConnType')) $('overrideRigidConnType').value = grp.conn_type;
    if ($('overrideRigidDuc')) $('overrideRigidDuc').value = grp.ductility;
    document.querySelectorAll('#tblTypesBody tr').forEach((tr) => tr.classList.remove('selected'));
    const rowEl = $('tr-type-' + tid);
    if (rowEl) rowEl.classList.add('selected');

    const r = grp.design;
    $('selTypeTitle').textContent = `${grp.type_id} — ${grp.conn_type} (${grp.ductility}) | ${grp.beam_section}`;
    $('selTypeMeta').textContent = `${grp.member_count} عضو | حاکم: ${grp.governing_beam_tag} | L_min=${grp.min_length_real_m}m`;
    ThreeViewers.showConnection('connSvgBox', grp);

    $('tblChecksBody').innerHTML = (r.checks || []).map((c) => `<tr>
      <td>${c.name}</td><td class="ltr">${c.clause}</td>
      <td class="num">${c.demand}</td><td class="num">${c.capacity} ${c.unit}</td>
      <td class="num">${c.dcr}</td>
      <td>${c.is_ok ? '<span class="pill ok">OK</span>' : '<span class="pill bad">NG</span>'}</td>
    </tr>`).join('');

    $('typeWarnsList').innerHTML = (r.warnings || []).map((w) => `<li>⚠ ${w}</li>`).join('');
  }

  async function mergeSelectedTypes() {
    const ids = Array.from(state.selectedMergeIds);
    if (ids.length < 2) { toast('حداقل ۲ تیپ هم‌مقطع و هم‌اتصال را تیک بزنید.', 'err'); return; }
    const d = await callApi('merge_connection_types', [ids], 'در حال ادغام تیپ‌ها...');
    if (!d) return;
    updateDesignResults(d);
    if (d.merged_type_id) selectType(d.merged_type_id);
    toast(`تیپ‌های انتخابی در ${d.merged_type_id} ادغام شدند.`);
  }

  async function optimizeWaste() {
    const d = await callApi('optimize_types_for_waste', [], 'در حال بهینه‌سازی تیپ‌بندی برای کاهش پرت ورق...');
    if (!d) return;
    updateDesignResults(d);
    const rep = d.waste_opt_report;
    const b = $('wasteOptBanner');
    b.style.display = 'block';
    b.innerHTML = `<strong>نتیجه بهینه‌ساز پرت تیپ‌بندی:</strong>
      تیپ‌ها: <b>${rep.types_before} → ${rep.types_after}</b> |
      شیت‌ها: <b>${rep.sheets_before} → ${rep.sheets_after}</b> (صرفه‌جویی ${rep.sheets_saved} شیت / ${rep.gross_kg_saved.toLocaleString()} kg) |
      پرت: <b>${rep.waste_pct_before}% → ${rep.waste_pct_after}%</b>` +
      (rep.actions.length ? `<ul style="margin-top:6px;padding-right:16px;">${rep.actions.map((a) => `<li>${a}</li>`).join('')}</ul>` : '<div style="margin-top:4px;color:var(--muted);">تیپ‌بندی فعلی در محدوده بهینه قرار دارد.</div>');
    toast('بهینه‌سازی پرت تیپ‌ها کامل شد.');
  }

  // ==================== منوی ۴: نقشه پلان طبقات (Zoom & Pan) ====================
  async function loadFloorPlan(story = null) {
    const st = story || $('selPlanStory').value || null;
    const d = await callApi('get_floor_plan', [st], 'در حال ساخت نقشه پلان طبقه...');
    if (!d) return;
    state.planData = d;
    if ($('selPlanStory').options.length !== d.stories.length) {
      $('selPlanStory').innerHTML = d.stories.map((s) => `<option value="${s}" ${s === d.story ? 'selected' : ''}>${s}</option>`).join('');
      _populateIfcStories(d.stories);
    }
    renderFloorPlan();
    if (window.Building3D) Building3D.syncActiveStory(d.story, state.planHighlight);
  }

  function _getHighlightedBeamsOnStory() {
    if (!state.planData || !state.planHighlight) return [];
    const hlId = state.planHighlight.typeId;
    const fBeam = state.planHighlight.focusBeamName || '';
    const list = state.planData.beams.filter((b) =>
      b.type_id === hlId || b.simple_type_i === hlId || b.simple_type_j === hlId || b.bolted_type_i === hlId || b.bolted_type_j === hlId || (fBeam && b.name === fBeam)
    );
    return list;
  }

  function _zoomToPlanBeam(bm) {
    if (!bm || !state.planData || !state.planBaseVB) return;
    const b = state.planData.bounds;
    const ty = (y) => (b.max_y + b.min_y) - y;
    const x1 = bm.x1, y1 = ty(bm.y1), x2 = bm.x2, y2 = ty(bm.y2);
    const cx = (x1 + x2) / 2, cy = (y1 + y2) / 2;
    const span = Math.max(4.5, Math.hypot(x2 - x1, y2 - y1) * 2.1);
    const ratio = state.planBaseVB.w / Math.max(1, state.planBaseVB.h);
    const vw = Math.max(span, span * ratio);
    const vh = vw / Math.max(0.5, ratio);
    const vb = { x: cx - vw / 2, y: cy - vh / 2, w: vw, h: vh };
    state.planCurVB = vb;
    if (window.ThreeViewers && typeof ThreeViewers.setViewBox === 'function') {
      ThreeViewers.setViewBox('floorPlanSvg', vb);
    }
  }

  function renderFloorPlan(autoZoomFocused = false) {
    if (!state.planData) return;
    const mode = $('selPlanColorMode') ? $('selPlanColorMode').value : 'type';
    const bFilter = $('selPlanBeamFilter') ? $('selPlanBeamFilter').value : 'ALL';
    const hlId = state.planHighlight ? state.planHighlight.typeId : '';
    const hlList = _getHighlightedBeamsOnStory();
    let activeBm = null;
    if (state.planHighlight && hlList.length) {
      if (state.planHighlight.focusBeamName) {
        const fi = hlList.findIndex((b) => b.name === state.planHighlight.focusBeamName);
        if (fi >= 0) state.planHighlight.focusIdx = fi;
      }
      const idx = Math.max(0, Math.min(hlList.length - 1, state.planHighlight.focusIdx || 0));
      state.planHighlight.focusIdx = idx;
      activeBm = hlList[idx];
    }

    const res = SVGDrawers.drawFloorPlan(state.planData, mode, bFilter, hlId, activeBm ? activeBm.name : '');
    state.planBaseVB = { ...res.viewBox };
    state.planCurVB = { ...res.viewBox };
    ThreeViewers.show2DZoomable('floorPlanSvg', res.html, (el) => bindTooltips(el));

    const nRigid = state.planData.beams.filter((b) => b.type_id).length;
    const nSimp = state.planData.beams.filter((b) => b.simple_type_label).length;
    $('planLegendStats').textContent = `طبقه ${state.planData.story} | تیرها: ${state.planData.beams.length} (صلب: ${nRigid} | مفصلی: ${nSimp}) | گره‌ها: ${state.planData.joints.length}`;

    const ban = $('planHighlightBanner');
    if (ban) {
      if (state.planHighlight) {
        ban.style.display = 'block';
        const onStoryEnds = state.planData.beams.reduce((acc, b) => {
          if (b.type_id === hlId) return acc + 1;
          return acc + ((b.simple_type_i === hlId || b.bolted_type_i === hlId) ? 1 : 0) + ((b.simple_type_j === hlId || b.bolted_type_j === hlId) ? 1 : 0);
        }, 0);
        const focusNote = activeBm ? ` | فوکوس: ${activeBm.label} (${activeBm.section})` : '';
        $('planHlTitle').textContent = `📍 تیپ ${hlId} (${state.planHighlight.meta || ''}) — در ${state.planData.story}: ${onStoryEnds} مورد${focusNote}`;
        if ($('planHlCounter')) {
          $('planHlCounter').textContent = hlList.length ? `${(state.planHighlight.focusIdx || 0) + 1} / ${hlList.length}` : '0 / 0';
        }
        const sc = state.planHighlight.storyCounts || {};
        const stList = (state.planHighlight.stories && state.planHighlight.stories.length) ? state.planHighlight.stories : Object.keys(sc);
        // مرتب‌سازی طبقات بر اساس بیشترین تعداد ocorrência
        const ordered = [...stList].sort((a, b) => (sc[b] || 0) - (sc[a] || 0));
        $('planHlStories').innerHTML = ordered.slice(0, 10).map((s) => {
          const cnt = sc[s] ? ` (${sc[s]})` : '';
          const esc = s.split('\\').join('\\\\').split("'").join("\\'");
          return `<button class="btn btn-sm ${s === state.planData.story ? 'btn-warn' : ''}" style="padding:2px 7px;font-size:11px;" onclick="App.jumpHighlightStory('${esc}')">${s}${cnt}</button>`;
        }).join('') + (ordered.length > 10 ? `<span style="font-size:11px;color:var(--muted);">+${ordered.length - 10} طبقه دیگر (از کشویی طبقه انتخاب کنید)</span>` : '');
      } else {
        ban.style.display = 'none';
      }
    }
    if (autoZoomFocused && activeBm) {
      setTimeout(() => _zoomToPlanBeam(activeBm), 40);
    }
  }

  async function jumpHighlightStory(story) {
    if (state.planHighlight) {
      state.planHighlight.focusIdx = 0;
      state.planHighlight.focusBeamName = '';
    }
    await loadFloorPlan(story);
    if ($('selPlanStory')) $('selPlanStory').value = story;
  }

  function focusPlanInstance(delta) {
    if (!state.planHighlight || !state.planData) return;
    const hlList = _getHighlightedBeamsOnStory();
    if (!hlList.length) { toast('این تیپ در طبقه فعلی وجود ندارد.', 'err'); return; }
    const n = hlList.length;
    const nextIdx = (((state.planHighlight.focusIdx || 0) + delta) % n + n) % n;
    state.planHighlight.focusIdx = nextIdx;
    state.planHighlight.focusBeamName = hlList[nextIdx].name;
    renderFloorPlan(true);
  }

  async function locateTypeOnPlan(typeId, stories = [], kind = 'simple', meta = '', storyCounts = {}, focusBeamName = '') {
    state.planHighlight = { typeId, stories, kind, meta, storyCounts: storyCounts || {}, focusIdx: 0, focusBeamName: focusBeamName || '' };
    state.skipNextAutoPlan = true;
    const navBtn = document.querySelector('.nav-btn[data-page="floorplan"]');
    if (navBtn) navBtn.click();
    state.skipNextAutoPlan = false;
    if ($('selPlanBeamFilter')) $('selPlanBeamFilter').value = 'ALL';
    // اگر هیچ طبقه‌ای مشخص نبود، طبقه‌ای با بیشترین تعداد انتخاب شود
    const scKeys = Object.keys(storyCounts || {}).sort((a, b) => storyCounts[b] - storyCounts[a]);
    const targetStory = (stories && stories.length === 1) ? stories[0] : (scKeys[0] || (stories && stories[0]) || null);
    await loadFloorPlan(targetStory);
    if ($('selPlanStory') && targetStory) $('selPlanStory').value = targetStory;
    if (focusBeamName) {
      renderFloorPlan(true);
    }
    toast(`تیپ ${typeId} روی پلان طبقه ${targetStory || ''} هایلایت شد.`);
  }

  function locateRigidTypeById(tid) {
    const grp = state.typesData.find((t) => t.type_id === tid);
    if (!grp) { toast('ابتدا یک تیپ صلب از جدول انتخاب کنید.', 'err'); return; }
    state.selectedTypeId = tid;
    locateTypeOnPlan(
      grp.type_id,
      grp.stories || [],
      'rigid',
      `${grp.conn_type} (${grp.ductility}) | ${grp.beam_section} | ${grp.member_count} تیر`,
      grp.story_counts || {}
    );
  }

  function locateSelectedRigidOnPlan() {
    if (!state.selectedTypeId) { toast('ابتدا یک تیپ صلب از جدول انتخاب کنید.', 'err'); return; }
    locateRigidTypeById(state.selectedTypeId);
  }

  async function overrideSelectedRigidType() {
    if (!state.selectedTypeId) { toast('ابتدا یک تیپ صلب از جدول انتخاب کنید.', 'err'); return; }
    const ct = $('overrideRigidConnType') ? $('overrideRigidConnType').value : 'RBS';
    const duc = $('overrideRigidDuc') ? $('overrideRigidDuc').value : 'SMF';
    const d = await callApi('override_rigid_type_connection', [state.selectedTypeId, ct, duc], `در حال طراحی مجدد تیپ ${state.selectedTypeId} به ${ct} (${duc})...`);
    if (!d) return;
    updateDesignResults(d);
    if (d.updated_type_id) selectType(d.updated_type_id);
    if (state.planData && state.hasSnap) refreshFloorPlanIfLoaded();
    toast(`تیپ با موفقیت به ${d.updated_type_id || ct} (${ct}/${duc}) تغییر یافت.`);
  }

  function clearPlanHighlight() {
    state.planHighlight = null;
    renderFloorPlan(false);
    if (window.Building3D && state.planData) Building3D.syncActiveStory(state.planData.story, null);
  }

  function refreshFloorPlanIfLoaded() {
    if (state.planData && state.hasSnap) {
      loadFloorPlan(state.planData.story);
    }
  }

  function resetPlanZoom() {
    ThreeViewers.resetView('floorPlanSvg');
  }

  function applyPlanVB() {
    const svg = $('floorSvgEl');
    const v = state.planCurVB;
    if (svg && v) svg.setAttribute('viewBox', `${v.x.toFixed(3)} ${v.y.toFixed(3)} ${v.w.toFixed(3)} ${v.h.toFixed(3)}`);
  }

  function attachPlanPanZoom(host) {
    let dragging = false, sx = 0, sy = 0, startVB = null;
    host.onwheel = (ev) => {
      ev.preventDefault();
      if (!state.planCurVB) return;
      const scale = ev.deltaY > 0 ? 1.15 : 0.87;
      const v = state.planCurVB;
      const nw = v.w * scale, nh = v.h * scale;
      v.x += (v.w - nw) / 2; v.y += (v.h - nh) / 2; v.w = nw; v.h = nh;
      applyPlanVB();
    };
    host.onmousedown = (ev) => { dragging = true; sx = ev.clientX; sy = ev.clientY; startVB = { ...state.planCurVB }; };
    window.onmouseup = () => { dragging = false; };
    host.onmousemove = (ev) => {
      if (!dragging || !startVB) return;
      const rect = host.getBoundingClientRect();
      const dx = (ev.clientX - sx) * (startVB.w / rect.width);
      const dy = (ev.clientY - sy) * (startVB.h / rect.height);
      state.planCurVB.x = startVB.x - dx;
      state.planCurVB.y = startVB.y - dy;
      applyPlanVB();
    };
  }

  // ==================== منوی ۵: ستون قوی – تیر ضعیف (SCWB) ====================
  async function runSCWB() {
    const useCftS = $('chkScwbCft') ? $('chkScwbCft').checked : true;
    const d = await callApi('run_scwb_check', [Number($('scwbMinRatio').value) || 1.0, useCftS], 'در حال اجرای کنترل SCWB (با اثر CFT در صورت فعال بودن)...');
    if (!d) return;
    state.scwbRows = d.rows;
    $('kpiScwbTotal').textContent = d.total;
    $('kpiScwbPass').textContent = d.passed;
    $('kpiScwbFail').textContent = d.failed;
    renderScwbTable();
    if (d.rows.length) selectScwbRow(d.rows[0].joint_name);
    toast(`کنترل SCWB روی ${d.total} گره انجام شد (${d.failed} گره ردشده).`);
  }

  function renderScwbTable() {
    const q = ($('searchScwb').value || '').toLowerCase();
    const failOnly = $('chkScwbFailOnly').checked;
    const list = state.scwbRows.filter((r) =>
      (!failOnly || !r.overall_ok) &&
      (!q || r.story.toLowerCase().includes(q) || r.bottom_col_section.toLowerCase().includes(q) || r.joint_name.toLowerCase().includes(q))
    );
    const body = $('tblScwbBody');
    if (!list.length) { body.innerHTML = '<tr><td colspan="6" style="text-align:center;color:var(--muted)">گره‌ای مطابق فیلتر یافت نشد.</td></tr>'; return; }
    body.innerHTML = list.slice(0, 250).map((r) => `<tr onclick="App.selectScwbRow('${r.joint_name}')" id="tr-scwb-${r.joint_name}">
      <td class="ltr">${r.joint_name}</td><td class="ltr">${r.story}</td><td class="ltr">${r.bottom_col_section}</td>
      <td class="num">${r.dir_x && r.dir_x.ratio != null ? r.dir_x.ratio.toFixed(2) : '-'}</td>
      <td class="num">${r.dir_y && r.dir_y.ratio != null ? r.dir_y.ratio.toFixed(2) : '-'}</td>
      <td>${r.overall_ok ? '<span class="pill ok">OK</span>' : '<span class="pill bad">NG</span>'}</td>
    </tr>`).join('');
  }

  function selectScwbRow(jname) {
    const row = state.scwbRows.find((r) => r.joint_name === jname);
    if (!row) return;
    document.querySelectorAll('#tblScwbBody tr').forEach((tr) => tr.classList.remove('selected'));
    const el = $('tr-scwb-' + jname); if (el) el.classList.add('selected');
    $('scwbDetailTitle').textContent = `گره ${row.joint_name} | طبقه ${row.story} | ستون ${row.bottom_col_section}`;
    ThreeViewers.showSCWB('scwbSvgBox', row);
    const dx = row.dir_x || {}, dy = row.dir_y || {};
    const cftTag = (d) => d.is_cft_composite ? ` <span class="pill ok" style="background:rgba(14,165,233,0.2);color:#7dd3fc;">CFT 10-3-5 (فولاد تنها: ${d.mpc_steel_only_sum_kNm || 0})</span>` : '';
    $('scwbDetailBox').innerHTML =
      `<div><b>جهت X:</b> Pu بالا/پایین = <span class="ltr">${dx.pu_above_kN || 0} / ${dx.pu_below_kN || 0} kN</span> | ΣM*pc = <b>${dx.sum_mpc_star_kNm || 0}</b> | ΣM*pb = <b>${dx.sum_mpb_star_kNm || 0} kN·m</b>${cftTag(dx)} ${dx.note ? `<span style="color:var(--muted)">(${dx.note})</span>` : ''}</div>` +
      `<div><b>جهت Y:</b> Pu بالا/پایین = <span class="ltr">${dy.pu_above_kN || 0} / ${dy.pu_below_kN || 0} kN</span> | ΣM*pc = <b>${dy.sum_mpc_star_kNm || 0}</b> | ΣM*pb = <b>${dy.sum_mpb_star_kNm || 0} kN·m</b>${cftTag(dy)} ${dy.note ? `<span style="color:var(--muted)">(${dy.note})</span>` : ''}</div>`;
  }

  // ==================== منوی ۶: چشمه اتصال (Panel Zone) ====================
  async function runPanelZone() {
    const useCftP = $('chkPzCft') ? $('chkPzCft').checked : true;
    const d = await callApi('run_panel_zone_check', [$('chkPzModeled').checked, useCftP], 'در حال طراحی چشمه اتصال کل گره‌ها (با اثر CFT در صورت فعال بودن)...');
    if (!d) return;
    state.pzRows = d.rows;
    $('kpiPzTotal').textContent = d.total;
    $('kpiPzDp').textContent = d.need_doubler;
    $('kpiPzCp').textContent = d.need_continuity;
    renderPzTable();
    if (d.rows.length) selectPzRow(d.rows[0].joint_name);
    toast(`چشمه اتصال ${d.total} گره بررسی شد.`);
  }

  function renderPzTable() {
    const q = ($('searchPz').value || '').toLowerCase();
    const needOnly = $('chkPzNeedOnly').checked;
    const list = state.pzRows.filter((r) =>
      (!needOnly || r.t_doubler_each_X_mm > 0 || r.t_doubler_each_Y_mm > 0 || r.t_continuity_max_mm > 0) &&
      (!q || r.story.toLowerCase().includes(q) || r.bottom_col_section.toLowerCase().includes(q) || r.joint_name.toLowerCase().includes(q))
    );
    const body = $('tblPzBody');
    if (!list.length) { body.innerHTML = '<tr><td colspan="5" style="text-align:center;color:var(--muted)">گره‌ای یافت نشد.</td></tr>'; return; }
    body.innerHTML = list.slice(0, 250).map((r) => `<tr onclick="App.selectPzRow('${r.joint_name}')" id="tr-pz-${r.joint_name}">
      <td class="ltr">${r.joint_name}</td><td class="ltr">${r.story}</td><td class="ltr">${r.bottom_col_section}</td>
      <td class="num">${(r.doubler_mode_X === "BOX_THICKER_WALL" || r.doubler_mode_Y === "BOX_THICKER_WALL") ? `<span class="pill warn">Wall:${r.box_pz_wall_X_mm||"-"}/${r.box_pz_wall_Y_mm||"-"}mm</span>` : `${r.t_doubler_each_X_mm}/${r.t_doubler_each_Y_mm} mm`}</td>
      <td class="num">${r.t_continuity_max_mm > 0 ? `<span class="pill warn">${r.t_continuity_max_mm} mm${r.is_cft && r.cft_pour_hole_diam_mm ? ` (Ø${r.cft_pour_hole_diam_mm})` : ''}</span>` : '-'}</td>
    </tr>`).join('');
  }

  function selectPzRow(jname) {
    const row = state.pzRows.find((r) => r.joint_name === jname);
    if (!row) return;
    document.querySelectorAll('#tblPzBody tr').forEach((tr) => tr.classList.remove('selected'));
    const el = $('tr-pz-' + jname); if (el) el.classList.add('selected');
    const cftInfoPz = row.is_cft ? ` | 🔵 CFT: Vnc=${Math.round(row.v_conc_pz_max_kN || 0)}kN، سوراخ بتن‌ریزی Ø${Math.round(row.cft_pour_hole_diam_mm || 200)}mm` : '';
    $('pzDetailTitle').textContent = `چشمه اتصال گره ${row.joint_name} | ${row.bottom_col_section} (${row.story})${cftInfoPz}`;
    ThreeViewers.showPanelZone('pzSvgBox', row);

    const chks = [];
    if (row.dir_x && row.dir_x.has_beams) for (const c of row.dir_x.checks) chks.push({ dir: 'X', ...c });
    if (row.dir_y && row.dir_y.has_beams) for (const c of row.dir_y.checks) chks.push({ dir: 'Y', ...c });
    $('tblPzChecksBody').innerHTML = chks.map((c) => `<tr>
      <td class="ltr">${c.dir}</td><td>${c.name}</td><td class="num">${c.demand}</td><td class="num">${c.capacity}</td><td class="num">${c.dcr}</td>
      <td>${c.is_ok ? '<span class="pill ok">OK</span>' : '<span class="pill warn">نیاز به تقویت</span>'}</td>
    </tr>`).join('');
  }

  // ==================== منوی ۷: سخت‌کننده تیر و مهاربندها ====================
  async function runStiffenersBracing() {
    const d = await callApi('run_stiffeners_and_bracing', [], 'در حال اسکن سخت‌کننده‌های تیر و مهاربندها...');
    if (!d) return;
    $('stiffBadge').textContent = `کل: ${d.stiffeners_total} | نیازمند تقویت: ${d.stiffeners_needed_count}`;
    $('tblStiffBody').innerHTML = d.stiffeners_rows.map((r) => {
      let rec = '<span class="pill ok">بدون نیاز</span>';
      if (r.need_transverse_stiffener) rec = `<span class="pill warn">سخت‌کننده ${r.stiffener_width_mm}×${r.stiffener_thickness_mm} @ ${r.stiffener_spacing_mm}</span>`;
      else if (r.need_web_doubler) rec = `<span class="pill bad">ورق مضاعف ${r.doubler_sides}×PL${r.doubler_thickness_each_mm}</span>`;
      return `<tr><td class="ltr">${r.story}</td><td class="ltr">${r.beam_label}</td><td class="ltr">${r.beam_section}</td>
        <td class="num">${r.h_over_tw}</td><td class="num">${r.vu_demand_kN}</td><td>${rec}</td></tr>`;
    }).join('');

    state.gussetsData = d.gussets || [];
    $('braceBadge').textContent = `مهاربندهای مدل: ${d.braces_total} | گره‌های میانی: ${d.braced_nodes.length}`;
    $('tblGussetBody').innerHTML = state.gussetsData.map((g, idx) => `<tr onclick="App.selectGusset(${idx})" id="tr-gus-${idx}">
      <td class="ltr">${g.story}</td><td class="ltr">${g.brace_label}</td><td class="ltr">${g.brace_section}</td>
      <td class="num">${g.t_demand_kN}</td><td class="num">PL ${g.gusset_thickness_mm}mm</td>
      <td>${g.is_ok ? '<span class="pill ok">OK</span>' : '<span class="pill bad">CHECK</span>'}</td>
    </tr>`).join('');
    if (state.gussetsData.length) selectGusset(0);
  }

  function selectGusset(idx) {
    const g = state.gussetsData[idx];
    if (!g) return;
    document.querySelectorAll('#tblGussetBody tr').forEach((tr) => tr.classList.remove('selected'));
    const rowEl = $('tr-gus-' + idx); if (rowEl) rowEl.classList.add('selected');
    $('gussetViewTitle').textContent = `ورق گاست مهاربند ${g.brace_label} (${g.brace_section}) — طبقه ${g.story}`;
    if ($('gussetSvgBox')) ThreeViewers.showGusset('gussetSvgBox', g);
  }

  async function calcEbfQuick() {
    const req = {
      d_mm: $('ebfD').value, bf_mm: $('ebfBf').value, tf_mm: $('ebfTf').value,
      tw_mm: $('ebfTw').value, e_m: $('ebfE').value, vu_kN: $('ebfVu').value,
    };
    const d = await callApi('calc_ebf_link_quick', [req], 'محاسبه تیر پیوند EBF...');
    if (!d) return;
    if ($('ebfSvgBox')) ThreeViewers.showEBFLink('ebfSvgBox', d, req);
    $('ebfResultBox').innerHTML = `
      <div><b>کلاس تیر پیوند:</b> <span class="pill info">${d.link_class}</span> (ρ = ${d.rho_e} | γp_max = ${d.gamma_p_limit_rad} rad)</div>
      <div><b>ظرفیت طراحی:</b> φVn = <b>${d.phi_vn_design_kN} kN</b> (Vp=${d.vp_kN}, Mp=${d.mp_kNm} kN·m)</div>
      <div><b>نیروی زیرمدل نصف‌دهانه EBF:</b> Vu_out = <b style="color:var(--warn)">${d.vu_outside_brace_beam_kN} kN</b> | Mu_end = <b style="color:var(--warn)">${d.mu_outside_end_kNm} kN·m</b></div>
      <div><b>سخت‌کننده انتهایی:</b> ${d.end_stiffener_sides} طرفه ${d.end_stiffener_width_mm}×${d.end_stiffener_thickness_mm} mm (جوش aw=${d.stiffener_weld_mm}mm)</div>
      <div><b>سخت‌کننده میانی:</b> ${d.inter_stiffener_needed ? `${d.inter_stiffener_sides} طرفه ${d.inter_stiffener_width_mm}×${d.inter_stiffener_thickness_mm} mm با فاصله <b>${d.inter_stiffener_spacing_mm} mm</b>` : 'الزامی نیست'}</div>
      <div style="margin-top:6px;color:var(--warn);font-size:11px;">${(d.notes || []).join('<br>')}</div>`;
  }


  // ==================== منوی ۸: مهار جانبی و پیچشی تیرها (Fly-Brace) ====================
  async function runBeamBracingScan() {
    const req = {
      bracing_type: $('fbType').value,
      brace_angle_deg: Number($('fbAngle').value) || 45,
      fc_slab_mpa: Number($('fbFc').value) || 25,
      at_plastic_hinge: $('fbHinge').checked,
      consider_secondary_beams: $('fbUseSec') ? $('fbUseSec').checked : true,
      fixed_only: true,
    };
    const d = await callApi('run_beam_bracing_scan', [req], 'در حال اسکن و طراحی مهار جانبی کل تیرهای مدل...');
    if (!d) return;
    state.fbRows = d.rows || [];
    $('kpiFbTot').textContent = d.total;
    $('kpiFbNeed').textContent = d.need_count;
    $('kpiFbQty').textContent = d.total_braces_qty;
    $('kpiFbOk').textContent = d.passed;
    $('kpiFbNg').textContent = d.failed;
    renderBeamBracingTable();
    if (state.fbRows.length) selectBeamBracingRow(0);
    toast(`کنترل مهار جانبی ${d.total} تیر کامل شد (${d.need_count} تیر نیازمند ${d.total_braces_qty} نقطه مهار).`);
  }

  async function calcBeamBracingQuick() {
    const req = {
      d_mm: Number($('fbQD').value) || 400,
      bf_mm: Number($('fbQBf').value) || 180,
      tf_mm: Number($('fbQTf').value) || 13.5,
      tw_mm: Number($('fbQTw').value) || 8.6,
      span_L_m: Number($('fbQL').value) || 7.5,
      fy_mpa: Number($('fbQFy').value) || 240,
      ductility: $('fbQDuc').value,
      n_braces: Number($('fbQN').value) || 0,
      bracing_type: $('fbType').value,
      brace_angle_deg: Number($('fbAngle').value) || 45,
      fc_slab_mpa: Number($('fbFc').value) || 25,
      at_plastic_hinge: $('fbHinge').checked,
    };
    const item = await callApi('calc_beam_bracing_quick', [req], 'در حال طراحی مهار جانبی تک‌تیر...');
    if (!item) return;
    renderBeamBracingDetail(item);
    toast(`طراحی تک‌تیر انجام شد: ${item.selected_profile} | n=${item.n_braces} | Max DCR=${item.max_dcr}`);
  }

  function renderBeamBracingTable() {
    const q = ($('searchFb') ? $('searchFb').value : '').toLowerCase();
    const onlyNeed = $('chkFbOnlyNeed') ? $('chkFbOnlyNeed').checked : false;
    const list = (state.fbRows || []).map((r, i) => ({ r, i })).filter(({ r }) =>
      (!onlyNeed || r.bracing_needed) &&
      (!q || r.beam_label.toLowerCase().includes(q) || r.beam_section.toLowerCase().includes(q) || r.story.toLowerCase().includes(q))
    );
    const body = $('tblFbBody');
    if (!body) return;
    if (!list.length) {
      body.innerHTML = '<tr><td colspan="8" style="text-align:center;color:var(--muted)">موردی برای نمایش وجود ندارد.</td></tr>';
      return;
    }
    body.innerHTML = list.slice(0, 250).map(({ r, i }) => `<tr onclick="App.selectBeamBracingRow(${i})" id="tr-fb-${i}">
      <td class="ltr">${r.story}</td>
      <td class="ltr" style="font-weight:700;">${r.beam_label}</td>
      <td class="ltr">${r.beam_section}</td>
      <td class="num">${r.span_L_m} / ${r.lb_max_m}m</td>
      <td class="num">${r.n_braces}</td>
      <td class="ltr">${r.selected_profile}</td>
      <td class="ltr">${r.stiffener_needed ? `2×${r.stiffener_width_each_mm}×${r.stiffener_thickness_mm}` : '-'}</td>
      <td>${!r.bracing_needed ? '<span class="pill info">بی‌نیاز</span>' : (r.is_ok ? '<span class="pill ok">OK</span>' : '<span class="pill bad">NG</span>')}</td>
    </tr>`).join('');
  }

  function selectBeamBracingRow(idx) {
    const item = (state.fbRows || [])[idx];
    if (!item) return;
    document.querySelectorAll('#tblFbBody tr').forEach((tr) => tr.classList.remove('selected'));
    const el = $('tr-fb-' + idx);
    if (el) el.classList.add('selected');
    renderBeamBracingDetail(item);
  }

  function renderBeamBracingDetail(it) {
    $('fbDetailTitle').textContent = `مهار جانبی تیر ${it.beam_label} (${it.beam_section} — ${it.ductility}) | ${it.story}`;
    $('fbDetailMeta').textContent = `L=${it.span_L_m}m | Lb,max=${it.lb_max_m}m | n=${it.n_braces} | Max DCR=${it.max_dcr}`;
    if (typeof ThreeViewers !== 'undefined') ThreeViewers.showBeamBracing('fbViewBox', it);
    else if ($('fbViewBox')) $('fbViewBox').innerHTML = SVGDrawers.drawBeamBracing(it);

    $('fbSummaryStrip').innerHTML =
      `<div><b>نیاز مهاربندی:</b> Mr = <span class="ltr">${it.mr_kNm} kN·m</span> | Mbr = <span class="ltr">${it.mbr_kNm} kN·m</span> | نیروی افقی Fh = <b>${it.pbr_horiz_kN} kN</b> | نیروی محوری عضو مایل Pu = <b>${it.pu_axial_kN} kN</b></div>` +
      `<div><b>سختی و سخت‌کننده:</b> βT = <span class="ltr">${it.beta_t_kNm_rad}</span> | βsec = <span class="ltr">${it.beta_sec_unstiff_kNm_rad} → ${it.beta_sec_final_kNm_rad}</span> | βbr = <b>${it.beta_br_req_kNm_rad}</b> (تأمین‌شده: <b>${it.beta_br_prov_kNm_rad}</b>) | سخت‌کننده: <b>${it.stiffener_needed ? `2×(${it.stiffener_width_each_mm}×${it.stiffener_thickness_mm}mm)` : 'نیاز ندارد'}</b></div>` +
      `<div><b>عضو و صفحه مدفون:</b> نبشی <b>${it.selected_profile}</b> (L=${it.brace_length_mm}mm، جوش aw=${it.weld_aw_mm}/L=${it.weld_length_sel_mm}mm) | صفحه مدفون <b>PL${it.embed_plate_l_mm}×${it.embed_plate_w_mm}×${it.embed_plate_t_mm}</b> با <b>${it.stud_count}×Ø${it.stud_diam_mm}</b> (Vu=${it.stud_vu_kN}, Tu=${it.stud_tu_kN} kN)</div>` +
      `<div><b>محل نصب روی دهانه (از بر ستون ابتدا):</b> <span class="ltr" style="color:var(--accent);font-weight:700;">${(it.brace_positions_m && it.brace_positions_m.length) ? it.brace_positions_m.map((p) => p + 'm').join(' , ') : 'نیاز به نصب ندارد'}</span>` +
      `${(it.secondary_brace_positions_m && it.secondary_brace_positions_m.length) ? ` | <span style="color:var(--ok)">مهار طبیعی توسط تیرهای فرعی در: <span class="ltr">${it.secondary_brace_positions_m.map((p) => p + 'm').join(', ')}</span></span>` : ''}</div>`;

    $('tblFbChecksBody').innerHTML = (it.checks || []).map((c) => `<tr>
      <td>${c.name}</td><td class="ltr">${c.clause}</td>
      <td class="num">${c.demand}</td><td class="num">${c.capacity} ${c.unit}</td>
      <td class="num">${c.dcr}</td>
      <td>${c.is_ok ? '<span class="pill ok">OK</span>' : '<span class="pill bad">NG</span>'}</td>
    </tr>`).join('');
  }

  // ==================== منوی ۸: BOM، نقشه برش و گزارش‌ها ====================
  async function runBOM() {
    const d = await callApi('run_bom_and_nesting', [$('selSheetSize').value, $('chkBomIncludePz').checked], 'در حال تولید BOM و چیدمان ۲بعدی شیت‌ها...');
    if (!d) return;
    state.bomData = d;
    $('kpiBomSheets').textContent = d.summary.total_sheets.toLocaleString();
    $('kpiBomNet').textContent = d.summary.total_net_plate_kg.toLocaleString();
    $('kpiBomGross').textContent = d.summary.total_gross_plate_kg.toLocaleString();
    $('kpiBomWaste').textContent = d.summary.overall_waste_pct + '%';
    $('kpiBomBolts').textContent = d.summary.total_bolts.toLocaleString();

    $('tblBomThickBody').innerHTML = d.thickness_rows.map((r) => `<tr onclick="App.jumpToCutThick(${r.thickness_mm})">
      <td class="num" style="font-weight:700;">${r.thickness_mm} mm</td>
      <td class="num">${r.total_pieces}</td><td class="num">${r.sheets_required}</td>
      <td class="num">${r.net_weight_kg.toLocaleString()}</td><td class="num">${r.gross_weight_kg.toLocaleString()}</td>
      <td class="num">${r.waste_pct > 30 ? `<span class="pill bad">${r.waste_pct}%</span>` : `<span class="pill ok">${r.waste_pct}%</span>`}</td>
    </tr>`).join('');

    $('bomSugList').innerHTML = d.consolidation_suggestions.length
      ? d.consolidation_suggestions.map((s) => `<li>★ ${s.note}</li>`).join('')
      : '<li style="background:var(--bg);border-color:var(--border);color:var(--muted);">نیاز به تجمیع ضخامت شناسایی نشد.</li>';

    $('bomBoltsBox').innerHTML = Object.entries(d.bolts_summary || {}).map(([k, v]) =>
      `<span class="pill info">${k}: ${v.toLocaleString()}</span>`
    ).join('');

    renderBomPiecesTable();

    const selT = $('selCutThick');
    selT.innerHTML = d.thickness_rows.filter((r) => r.sheets_required > 0).map((r) =>
      `<option value="${r.thickness_mm}">${r.thickness_mm} mm (${r.sheets_required} شیت)</option>`
    ).join('');
    if (selT.options.length) onCutThickChange();
    toast('لیستوفر و چیدمان ۲بعدی شیت‌ها آماده شد.');
  }

  function renderBomPiecesTable() {
    if (!state.bomData) return;
    const q = ($('searchBom').value || '').toLowerCase();
    const list = (state.bomData.plate_bom || []).filter((p) => !q || p.part_code.toLowerCase().includes(q) || p.category.toLowerCase().includes(q));
    $('tblBomPiecesBody').innerHTML = list.slice(0, 250).map((p) => `<tr>
      <td class="ltr" style="font-weight:600;">${p.part_code}</td>
      <td class="ltr" style="font-size:11px;color:var(--muted);">${p.category}</td>
      <td class="num">${p.thickness_mm} mm</td>
      <td class="num">${p.length_mm} × ${p.width_mm}</td>
      <td class="num">${p.quantity}</td>
      <td class="num">${p.total_weight_kg.toLocaleString()}</td>
    </tr>`).join('');
  }

  function jumpToCutThick(tMm) { $('selCutThick').value = String(tMm); onCutThickChange(); }

  function onCutThickChange() {
    if (!state.bomData) return;
    const t = Number($('selCutThick').value);
    const row = state.bomData.thickness_rows.find((r) => Math.abs(r.thickness_mm - t) < 0.2);
    if (!row) return;
    const cnt = Math.min(row.sheets_required, 150);
    $('selCutSheet').innerHTML = Array.from({ length: cnt }, (_, i) => `<option value="${i + 1}">شیت #${i + 1}</option>`).join('');
    loadCutMap();
  }

  async function loadCutMap() {
    const t = Number($('selCutThick').value), s = Number($('selCutSheet').value) || 1;
    const d = await callApi('get_sheet_cutmap', [t, s], 'رسم نقشه برش شیت...');
    if (!d) return;
    $('cutMapMeta').textContent = `پرشدگی: ${d.utilization_pct}% | پرت: ${d.waste_pct}% | ${d.placements.length} قطعه`;
    ThreeViewers.show2DZoomable('cutMapSvg', SVGDrawers.drawCutMap(d), (el) => bindTooltips(el));
  }

  async function exportExcel() {
    const d = await callApi('export_excel_dialog', [], 'در حال تولید فایل Excel جامع...');
    if (d && !d.cancelled) toast(`فایل اکسل ذخیره شد: ${d.path}`);
  }

  async function exportWord() {
    const d = await callApi('export_word_dialog', [true], 'در حال تولید دفترچه محاسبات Word...');
    if (d && !d.cancelled) toast(`دفترچه محاسبات Word ذخیره شد: ${d.path}`);
  }

  let _ifc4PollTimer = null;

  async function exportIFC4() {
    if (!window.pywebview || !window.pywebview.api) {
      toast('ارتباط با هسته پایتون برقرار نیست.', 'err');
      return;
    }
    if (_ifc4PollTimer) {
      toast('خروجی BIM (IFC4) هم‌اکنون در حال اجرا است...', 'warn');
      return;
    }
    const opts = {
      story_filter: $('ifcStoryFilter') ? $('ifcStoryFilter').value : 'ALL',
      include_frame: true,
      include_grid: $('ifcGrid') ? $('ifcGrid').checked : true,
      include_cope_rbs_cuts: $('ifcCopeRbs') ? $('ifcCopeRbs').checked : true,
      include_web_stiffeners: $('ifcWebStiff') ? $('ifcWebStiff').checked : true,
      include_slabs: $('ifcSlabs') ? $('ifcSlabs').checked : false,
      slab_system: $('ifcSlabType') ? $('ifcSlabType').value : 'COMPOSITE_DECK',
      include_rigid_connections: $('ifcRigid') ? $('ifcRigid').checked : true,
      include_simple_connections: $('ifcSimple') ? $('ifcSimple').checked : true,
      include_panel_zone: $('ifcPz') ? $('ifcPz').checked : true,
      include_gussets: $('ifcGusset') ? $('ifcGusset').checked : true,
      include_fly_brace: $('ifcFlyBrace') ? $('ifcFlyBrace').checked : true,
      include_bolts: $('ifcBolts') ? $('ifcBolts').checked : true,
      include_welds: $('ifcWelds') ? $('ifcWelds').checked : true,
      include_staircase: $('ifcStair') ? $('ifcStair').checked : true,
      include_base_plates: $('ifcBasePlates') ? $('ifcBasePlates').checked : true,
      include_column_splices: $('ifcColumnSplices') ? $('ifcColumnSplices').checked : true,
      include_clash_markers: $('ifcClashMarkers') ? $('ifcClashMarkers').checked : false,
    };

    const startRes = await callApi('start_ifc4_export_dialog', [opts], 'انتخاب مسیر ذخیره فایل BIM (IFC4)...');
    if (!startRes || startRes.cancelled || !startRes.started) return;

    const dock = $('logDock');
    if (dock && dock.classList.contains('collapsed')) dock.classList.remove('collapsed');

    const wrap = $('ifcProgressWrap');
    const bar = $('ifcProgressBar');
    const txt = $('ifcProgressText');
    const pctEl = $('ifcProgressPct');
    if (wrap) wrap.style.display = 'block';
    if (bar) bar.style.width = '2%';
    if (pctEl) pctEl.textContent = '2%';
    if (txt) txt.textContent = 'شروع تولید مدل سه‌بعدی IFC4 حرفه‌ای...';
    setBusy(true, 'خروجی BIM (IFC4): 2% — در حال ساخت مدل...');

    _ifc4PollTimer = setInterval(async () => {
      try {
        await pollLogs();
        const r = await window.pywebview.api.poll_ifc4_export();
        if (!r || !r.ok || !r.data) return;
        const j = r.data;
        const p = Math.max(0, Math.min(100, Number(j.pct || 0)));
        if (bar) bar.style.width = p + '%';
        if (pctEl) pctEl.textContent = p + '%';
        if (txt && j.msg) txt.textContent = j.msg;
        setBusy(true, `خروجی BIM (IFC4): ${p}% — ${j.msg || 'در حال پردازش...'}`);

        if (j.done || !j.running) {
          clearInterval(_ifc4PollTimer);
          _ifc4PollTimer = null;
          setBusy(false, 'آماده به کار');
          await pollLogs();
          if (j.error) {
            toast('خطا در تولید مدل IFC4: ' + j.error, 'err');
            if (txt) txt.textContent = 'خطا: ' + j.error;
          } else if (j.stats) {
            const d = j.stats;
            if (bar) bar.style.width = '100%';
            if (pctEl) pctEl.textContent = '100%';
            const sumTxt = `✔ تکمیل شد (${d.file_size_kb} KB در ${d.elapsed_sec}s) — ستون:${d.columns}، تیر:${d.beams}، Cope/RBS:${d.cope_cuts || 0}/${d.rbs_cuts || 0}، ورق:${d.plates}، گاست:${d.gussets || 0}، FlyBrace:${d.fly_braces || 0}،پیچ:${d.bolts}، جوش:${d.welds || 0}، پله::${d.stair_elements || 0}`;
            if (txt) txt.textContent = sumTxt;
            toast(`مدل سه‌بعدی BIM (IFC4) ذخیره شد (${d.file_size_kb} KB): ${d.path}`);
          }
        }
      } catch (e) {
        clearInterval(_ifc4PollTimer);
        _ifc4PollTimer = null;
        setBusy(false, 'آماده به کار');
        toast('خطای ارتباطی حین خروجی IFC4: ' + e, 'err');
      }
    }, 320);
  }
  async function runBimClashCheck() {
    const stInfo = _getSelectedTeklaStories();
    let sf = $('ifcStoryFilter') ? $('ifcStoryFilter').value : 'ALL';
    if (stInfo && stInfo.all && stInfo.all.length > 0 && stInfo.picked.length > 0) {
      sf = (stInfo.picked.length < stInfo.all.length) ? stInfo.picked.join(',') : 'ALL';
    }
    const d = await callApi('run_bim_clash_check', [sf], 'در حال اسکن تداخل‌های سه‌بعدی و ناحیه حفاظت‌شده...');
    if (!d) return;
    const bdg = $('bimClashBadge');
    const box = $('bimClashReportBox');
    const tb  = $('bimClashTbody');
    if (bdg) {
      bdg.style.display = 'inline-block';
      bdg.textContent = d.total_clashes === 0 ? '✔ بدون تداخل (0 Clash)' : `⚠ بحرانی: ${d.critical_count} | هشدار: ${d.warning_count}`;
      bdg.className = 'pill ' + (d.critical_count > 0 ? 'bad' : (d.warning_count > 0 ? 'warn' : 'ok'));
    }
    if (tb && box) {
      box.style.display = 'block';
      if (!d.items || !d.items.length) {
        tb.innerHTML = '<tr><td colspan="6" style="text-align:center;color:#34d399;padding:10px;">✔ هیچ تداخلی در محدوده انتخاب‌شده یافت نشد.</td></tr>';
      } else {
        tb.innerHTML = d.items.map((it) => `
          <tr style="border-bottom:1px solid rgba(148,163,184,0.12);">
            <td class="ltr">${it.clash_id}</td>
            <td><span class="pill ${it.severity === 'CRITICAL' ? 'bad' : 'warn'}">${it.severity === 'CRITICAL' ? 'بحرانی' : 'هشدار'}</span></td>
            <td class="ltr">${it.story}</td>
            <td>${it.category_fa}</td>
            <td class="ltr" style="font-size:11px;">${it.primary_elem}<br/>↔ ${it.secondary_elem}</td>
            <td style="line-height:1.5;">${it.description}<br/><span style="color:#38bdf8;">پیشنهاد: ${it.recommendation}</span></td>
          </tr>`).join('');
      }
    }
    toast(`بررسی تداخل‌ها انجام شد: ${d.critical_count} بحرانی و ${d.warning_count} هشدار.`, d.critical_count > 0 ? 'warn' : 'ok');
  }

  async function pingTeklaLive() {
    const d = await callApi('ping_tekla_live_api', [''], 'در حال جستجو و اتصال به پنجره باز Tekla Structures...');
    if (d && d.connected) {
      toast(`✔ متصل به Tekla ${d.tekla_version} | مدل باز: ${d.model_name}`);
    }
  }

  let _teklaPollTimer = null;

  function onSlabTypeChange() {
    const sys = $('ifcSlabType') ? $('ifcSlabType').value : 'COMPOSITE_DECK';
    const bar = $('slabParamBar');
    if (bar) {
      bar.querySelectorAll('[data-slabsys]').forEach((el) => {
        const list = (el.getAttribute('data-slabsys') || '').split(',');
        el.style.display = list.includes(sys) ? '' : 'none';
      });
    }
    if ($('spToppingMm')) {
      const defTop = { COMPOSITE_DECK: 60, CHROMITE_JOIST: 60, CONCRETE_JOIST: 50, WAFFLE_SLAB: 70, SOLID_SLAB: 150 };
      $('spToppingMm').value = defTop[sys] || 60;
    }
    if ($('spJoistPitch')) $('spJoistPitch').value = (sys === 'CHROMITE_JOIST') ? 700 : 500;
    if ($('spJoistH')) $('spJoistH').value = (sys === 'CHROMITE_JOIST') ? 180 : 200;
    if ($('spJoistZzBar')) $('spJoistZzBar').value = (sys === 'CHROMITE_JOIST') ? '10' : '8';
  }

  function _readSlabParams() {
    return {
      topping_mm: Number($('spToppingMm') ? $('spToppingMm').value : 0) || 0,
      stud_diam_mm: Number($('spStudDiam') ? $('spStudDiam').value : 19) || 19,
      stud_spacing_mm: Number($('spStudSpace') ? $('spStudSpace').value : 305) || 305,
      stud_len_mm: Number($('spStudLen') ? $('spStudLen').value : 115) || 115,
      joist_pitch_mm: Number($('spJoistPitch') ? $('spJoistPitch').value : 500) || 500,
      joist_height_mm: Number($('spJoistH') ? $('spJoistH').value : 200) || 200,
      joist_top_bar_mm: Number($('spJoistTopBar') ? $('spJoistTopBar').value : 12) || 12,
      joist_bot_bar_mm: Number($('spJoistTopBar') ? $('spJoistTopBar').value : 12) || 12,
      joist_zz_bar_mm: Number($('spJoistZzBar') ? $('spJoistZzBar').value : 8) || 8,
      waffle_pitch_mm: Number($('spWafflePitch') ? $('spWafflePitch').value : 800) || 800,
      waffle_rib_w_mm: Number($('spWaffleW') ? $('spWaffleW').value : 150) || 150,
      waffle_rib_h_mm: Number($('spWaffleH') ? $('spWaffleH').value : 220) || 220,
    };
  }

  function onUseCompMenuToggle() {
    const useC = $('spUseCompMenu') ? $('spUseCompMenu').checked : false;
    ['spStudSpace'].forEach((id) => {
      const el = $(id);
      if (el) { el.disabled = useC; el.style.opacity = useC ? '0.45' : '1'; }
    });
  }

  async function updateSlabsOnlyTekla() {
    await sendToTeklaLive(true);
  }

  function selectAllTeklaChecks(val) {
    ['ifcGrid', 'tkColumns', 'tkBeams', 'tkBraces', 'ifcRigid', 'ifcPz', 'ifcSimple', 'tkContinuous',
     'ifcGusset', 'ifcFlyBrace', 'ifcWebStiff', 'ifcBasePlates', 'ifcColumnSplices', 'ifcStair'].forEach((id) => {
      if ($(id)) $(id).checked = Boolean(val);
    });
  }

  let _lastTeklaChipIdx = -1;

  function onTeklaSyncModeChange() {
    const mode = $('tkSyncMode') ? $('tkSyncMode').value : 'UPDATE_UNLOCKED';
    const hint = $('tkSyncHint');
    if (!hint) return;
    hint.style.color = '';
    if (mode === 'APPEND_ONLY') {
      hint.className = 'tk-sync-hint mode-append';
      hint.textContent = '🟢 حالت امن افزودن (APPEND_ONLY): صفر حذف از مدل باز Tekla؛ بهترین حالت پس از اصلاحات دستی روی طبقات قبلی برای افزودن طبقات جدید.';
    } else if (mode === 'REPLACE_SELECTED') {
      hint.className = 'tk-sync-hint mode-replace';
      hint.textContent = '🟠 بازسازی طبقات انتخابی (REPLACE_SELECTED): فقط اتصالات/جزئیات طبقات تیک‌خورده بازسازی می‌شوند؛ سایر طبقات ۱۰۰٪ دست‌نخورده می‌مانند.';
    } else {
      hint.className = 'tk-sync-hint mode-update';
      hint.textContent = '🔵 فقط طبقات تیک‌خورده آپدیت می‌شوند؛ سایر طبقات و قطعات قفل‌شده (SCP_LOCKED=1) کاملاً دست‌نخورده می‌مانند.';
    }
  }

  function _getSelectedTeklaStories() {
    const cbs = document.querySelectorAll('#tkStoryChips input[type="checkbox"][data-story]');
    if (!cbs || !cbs.length) return [];
    const all = [];
    const picked = [];
    cbs.forEach((cb) => {
      const s = cb.getAttribute('data-story');
      if (s) {
        all.push(s);
        if (cb.checked) picked.push(s);
      }
    });
    return { all, picked };
  }

  function _syncHiddenStoryFilter() {
    const cbs = [...document.querySelectorAll('#tkStoryChips input[type="checkbox"][data-story]')];
    cbs.forEach((cb) => {
      const lbl = cb.closest('label.tk-story-chip');
      if (lbl) lbl.classList.toggle('is-checked', Boolean(cb.checked));
    });
    const info = _getSelectedTeklaStories();
    const cntEl = $('tkStoryCountBadge');
    if (cntEl && info && info.all) {
      cntEl.textContent = `انتخاب‌شده: ${info.picked.length} از ${info.all.length} طبقه`;
      cntEl.className = 'pill ' + (info.picked.length === 0 ? 'warn' : (info.picked.length === info.all.length ? 'ok' : 'info'));
    }
    const sel = $('ifcStoryFilter');
    if (!sel || !info || !info.all) return;
    if (info.picked.length === 0 || info.picked.length === info.all.length) {
      sel.value = 'ALL';
    } else {
      sel.value = info.picked[0];
    }
  }

  function setTeklaStoriesPreset(preset) {
    const cbs = [...document.querySelectorAll('#tkStoryChips input[type="checkbox"][data-story]')];
    if (!cbs.length) return;
    if (preset === 'NEXT3') {
      let lastIdx = -1;
      cbs.forEach((cb, i) => { if (cb.checked) lastIdx = i; });
      const start = (lastIdx < 0 || lastIdx >= cbs.length - 1) ? 0 : (lastIdx + 1);
      const end = Math.min(cbs.length - 1, start + 2);
      cbs.forEach((cb, i) => { cb.checked = (i >= start && i <= end); });
      if ($('tkRangeFrom')) $('tkRangeFrom').value = String(start);
      if ($('tkRangeTo')) $('tkRangeTo').value = String(end);
    } else {
      cbs.forEach((cb, idx) => {
        if (preset === 'ALL') cb.checked = true;
        else if (preset === 'NONE') cb.checked = false;
        else if (preset === 'FIRST3') cb.checked = (idx < 3);
      });
    }
    _syncHiddenStoryFilter();
  }

  function applyTeklaStoryRange() {
    const cbs = [...document.querySelectorAll('#tkStoryChips input[type="checkbox"][data-story]')];
    if (!cbs.length) return;
    const i1 = parseInt($('tkRangeFrom') ? $('tkRangeFrom').value : '0', 10) || 0;
    const i2 = parseInt($('tkRangeTo') ? $('tkRangeTo').value : String(cbs.length - 1), 10) || 0;
    const lo = Math.min(i1, i2);
    const hi = Math.max(i1, i2);
    cbs.forEach((cb, idx) => { cb.checked = (idx >= lo && idx <= hi); });
    _syncHiddenStoryFilter();
  }

  async function sendToTeklaLive(slabsOnly = false) {
    if (!window.pywebview || !window.pywebview.api) return;
    if (_teklaPollTimer) { toast('ارسال به Tekla هم‌اکنون در حال اجرا است...', 'warn'); return; }
    const stInfo = _getSelectedTeklaStories();
    let selectedStories = [];
    let storyFilterStr = $('ifcStoryFilter') ? $('ifcStoryFilter').value : 'ALL';
    if (stInfo && stInfo.all && stInfo.all.length > 0) {
      if (stInfo.picked.length === 0) {
        toast('حداقل یک طبقه را از نوار طبقات انتخاب کنید (یا دکمه «همه طبقات» را بزنید).', 'warn');
        return;
      }
      if (stInfo.picked.length < stInfo.all.length) {
        selectedStories = stInfo.picked;
        storyFilterStr = stInfo.picked.join(',');
      } else {
        selectedStories = [];
        storyFilterStr = 'ALL';
      }
    }
    const opts = {
      story_filter: storyFilterStr,
      selected_stories: selectedStories,
      sync_mode: $('tkSyncMode') ? $('tkSyncMode').value : 'UPDATE_UNLOCKED',
      respect_manual_locks: $('tkRespectLocks') ? $('tkRespectLocks').checked : true,
      include_grid: $('ifcGrid') ? $('ifcGrid').checked : true,
      include_columns: $('tkColumns') ? $('tkColumns').checked : true,
      include_beams: $('tkBeams') ? $('tkBeams').checked : true,
      include_braces: $('tkBraces') ? $('tkBraces').checked : true,
      include_simple_connections: $('ifcSimple') ? $('ifcSimple').checked : true,
      include_rigid_connections: $('ifcRigid') ? $('ifcRigid').checked : true,
      include_panel_zones: $('ifcPz') ? $('ifcPz').checked : true,
      include_continuous_connections: $('tkContinuous') ? $('tkContinuous').checked : true,
      include_gussets: $('ifcGusset') ? $('ifcGusset').checked : true,
      include_fly_braces: $('ifcFlyBrace') ? $('ifcFlyBrace').checked : true,
      include_web_stiffeners: $('ifcWebStiff') ? $('ifcWebStiff').checked : true,
      include_staircase: $('ifcStair') ? $('ifcStair').checked : true,
      include_base_plates: $('ifcBasePlates') ? $('ifcBasePlates').checked : true,
      include_column_splices: $('ifcColumnSplices') ? $('ifcColumnSplices').checked : true,
      include_slabs: $('ifcSlabs') ? $('ifcSlabs').checked : false,
      slab_system: $('ifcSlabType') ? $('ifcSlabType').value : 'COMPOSITE_DECK',
      slab_params: _readSlabParams(),
      use_composite_menu_layouts: $('spUseCompMenu') ? $('spUseCompMenu').checked : true,
      slabs_only: Boolean(slabsOnly),
    };
    const startRes = await callApi('start_send_to_tekla_live', [opts], 'آماده‌سازی اسکلت و اتصالات بومی جهت ارسال به Tekla...');
    if (!startRes || !startRes.started) return;

    const wrap = $('ifcProgressWrap'), bar = $('ifcProgressBar'), txt = $('ifcProgressText'), pctEl = $('ifcProgressPct');
    if (wrap) wrap.style.display = 'block';
    if (bar) bar.style.width = '3%';
    if (pctEl) pctEl.textContent = '3%';
    if (txt) {
      const cnts = startRes.counts || {};
      txt.textContent = `شروع ارسال به Tekla (ستون:${cnts.columns || 0}، تیر:${cnts.beams || 0}، اتصال مفصلی:${cnts.simple_connections || 0}، سقف:${cnts.floor_slabs || 0})...`;
    }
    setBusy(true, 'در حال ارسال بومی به Tekla Structures...');

    _teklaPollTimer = setInterval(async () => {
      try {
        await pollLogs();
        const r = await window.pywebview.api.poll_tekla_live_job();
        if (!r || !r.ok || !r.data) return;
        const j = r.data;
        const p = Math.max(0, Math.min(100, Number(j.pct || 0)));
        if (bar) bar.style.width = p + '%';
        if (pctEl) pctEl.textContent = p + '%';
        if (txt && j.msg) txt.textContent = j.msg;
        setBusy(true, `Tekla Open API: ${p}% — ${j.msg || ''}`);
        if (j.done || !j.running) {
          clearInterval(_teklaPollTimer); _teklaPollTimer = null;
          setBusy(false, 'آماده به کار'); await pollLogs();
          if (j.error) { toast('خطای Tekla: ' + j.error, 'err'); }
          else if (j.stats) {
            const s = j.stats;
            const sc = s.simple_connections || {};
            const rc = s.rigid_and_pz || {};
            const cc = s.continuous_connections || {};
            const bf = s.bracing_and_flybrace || {};
            const sl = s.floor_slabs || {};
            const stc = s.staircases || {};
            const bp = s.base_plates || {};
            const cs = s.column_splices || {};
            if (bar) bar.style.width = '100%'; if (pctEl) pctEl.textContent = '100%';
            if ($('teklaStatsGrid')) {
              $('teklaStatsGrid').style.display = '';
              if ($('tkStatFrame')) $('tkStatFrame').textContent = `${s.columns || 0} / ${s.beams || 0} / ${s.braces || 0}`;
              if ($('tkStatConns')) $('tkStatConns').textContent = `${rc.rigid_built || 0} / ${sc.built_ends || 0} / ${cc.built_crossings || 0}`;
              if ($('tkStatBpCs')) $('tkStatBpCs').textContent = `${bp.built || 0} / ${cs.built || 0}`;
              if ($('tkStatSpec')) $('tkStatSpec').textContent = `${bf.gussets_built || 0} / ${bf.flybraces_built || 0} / ${sl.concrete_plates || 0} / ${stc.story_flights_built || 0}`;
              if ($('tkStatTime')) $('tkStatTime').textContent = `🔒${s.skipped_locked || 0} / ⏭${s.skipped_existing_append || 0} / ${s.elapsed_sec}s`;
            }
            const bh = s.boundary_handoff || {};
            const bhNote = (bh.requested || (bh.missing && bh.missing.length))
              ? ` | مرز فازها: متصل=${bh.matched || 0}، تنظیم ارتفاع=${bh.trimmed || 0}${bh.missing && bh.missing.length ? `، ⚠ ستون مرزی ناموجود=${bh.missing.length}` : ''}`
              : '';
            toast(`✔ همگام‌سازی Tekla ${s.tekla_version} (${s.sync_mode || 'UPDATE_UNLOCKED'}) تکمیل شد (${s.elapsed_sec}s | صلب:${rc.rigid_built || 0}، مفصلی:${sc.built_ends || 0}، پیوسته:${cc.built_crossings || 0}، کف‌ستون:${bp.built || 0}، وصله:${cs.built || 0} | قفل حفظ‌شده:${s.skipped_locked || 0}${bhNote})`, (bh.missing && bh.missing.length) ? 'warn' : 'ok');
          }
        }
      } catch (e) {
        clearInterval(_teklaPollTimer); _teklaPollTimer = null; setBusy(false, 'آماده به کار');
        toast('خطای ارتباطی Tekla: ' + e, 'err');
      }
    }, 320);
  }

  function _populateIfcStories(stories) {
    // _get_sorted_stories از بالا به پایین (بام تا پایه) می‌آید؛ برای فازبندی اجرا در Tekla از پایین به بالا (طبقه اول تا آخر) نمایش می‌دهیم
    const bottomUp = Array.isArray(stories) ? [...stories].reverse() : [];
    const sel = $('ifcStoryFilter');
    if (sel && bottomUp.length) {
      const prev = sel.value || 'ALL';
      sel.innerHTML = '<option value="ALL">کل ساختمان (همه طبقات)</option>' +
        bottomUp.map((s) => `<option value="${s}">فقط طبقه ${s}</option>`).join('');
      if ([...sel.options].some((o) => o.value === prev)) sel.value = prev;
    }
    const rFrom = $('tkRangeFrom');
    const rTo = $('tkRangeTo');
    if (rFrom && rTo && bottomUp.length) {
      const optHtml = bottomUp.map((s, i) => `<option value="${i}">${i + 1}. ${s}</option>`).join('');
      rFrom.innerHTML = optHtml;
      rTo.innerHTML = optHtml;
      rFrom.value = '0';
      rTo.value = String(Math.min(2, bottomUp.length - 1));
    }
    const chips = $('tkStoryChips');
    if (chips && bottomUp.length) {
      const prevChecked = new Set(
        [...chips.querySelectorAll('input[type="checkbox"][data-story]:checked')].map((el) => el.getAttribute('data-story'))
      );
      const keepPrev = prevChecked.size > 0;
      chips.innerHTML = bottomUp.map((s, idx) => {
        const isChk = keepPrev ? prevChecked.has(s) : true;
        return `<label class="tk-story-chip ${isChk ? 'is-checked' : ''}" data-idx="${idx}" onclick="App.onTeklaStoryChipClick(event, ${idx})"><input type="checkbox" data-story="${s}" data-idx="${idx}" ${isChk ? 'checked' : ''} onchange="App.onTeklaStoryChipChange()"/> <span class="ltr">${s}</span></label>`;
      }).join('');
      _lastTeklaChipIdx = -1;
      _syncHiddenStoryFilter();
    }
  }

  function onTeklaStoryChipClick(ev, idx) {
    if (ev && ev.shiftKey && _lastTeklaChipIdx >= 0 && _lastTeklaChipIdx !== idx) {
      const cbs = [...document.querySelectorAll('#tkStoryChips input[type="checkbox"][data-story]')];
      const curCb = cbs[idx];
      const targetVal = curCb ? curCb.checked : true;
      const lo = Math.min(_lastTeklaChipIdx, idx);
      const hi = Math.max(_lastTeklaChipIdx, idx);
      for (let i = lo; i <= hi; i++) {
        if (cbs[i]) cbs[i].checked = targetVal;
      }
      _syncHiddenStoryFilter();
    }
    _lastTeklaChipIdx = idx;
  }

  function onTeklaStoryChipChange() {
    _syncHiddenStoryFilter();
  }

  async function scanTeklaManualEdits(action = 'SCAN') {
    const stInfo = _getSelectedTeklaStories();
    let selStories = [];
    if (stInfo && stInfo.all && stInfo.all.length > 0 && stInfo.picked.length > 0 && stInfo.picked.length < stInfo.all.length) {
      selStories = stInfo.picked;
    }
    if ((action === 'LOCK_STORIES' || action === 'UNLOCK_STORIES') && stInfo && stInfo.all && stInfo.all.length > 0 && stInfo.picked.length === 0) {
      toast('ابتدا حداقل یک طبقه را از نوار طبقات انتخاب کنید.', 'warn');
      return;
    }
    const labels = {
      SCAN: 'در حال اسکن اصلاحات دستی در پنجره باز Tekla...',
      LOCK_MODIFIED: 'در حال شناسایی و قفل خودکار قطعات ویرایش‌شده در Tekla...',
      LOCK_STORIES: 'در حال قفل کردن کل طبقات انتخابی در Tekla (SCP_LOCKED=1)...',
      UNLOCK_STORIES: 'در حال باز کردن قفل طبقات انتخابی در Tekla...',
      LOCK_SELECTED: 'در حال قفل کردن قطعات انتخاب‌شده در پنجره باز Tekla...',
      UNLOCK_SELECTED: 'در حال باز کردن قفل قطعات انتخاب‌شده در پنجره باز Tekla...',
    };
    const d = await callApi('scan_or_lock_tekla_edits', [action, selStories], labels[action] || labels.SCAN);
    if (!d) return;

    const badge = $('tkAuditBadge');
    if (badge) {
      badge.style.display = '';
      badge.className = 'pill ' + (d.modified_count > 0 ? 'warn' : 'ok');
      badge.textContent = `Tekla: ${d.total_members_in_tekla || 0} عضو | 🔒 ${d.total_locked || 0} قفل | ✏ ${d.modified_count || 0} ویرایش دستی`;
    }
    const box = $('tkAuditBox');
    const stBar = $('tkAuditStoriesBar');
    const tbody = $('tkAuditTbody');
    if (box) box.style.display = 'block';
    if (stBar) {
      const stMap = d.stories_in_tekla || {};
      const keys = Object.keys(stMap);
      stBar.innerHTML = keys.length
        ? keys.map((k) => {
            const v = stMap[k] || {};
            return `<span class="pill ${v.locked > 0 ? 'warn' : 'info'}">${k}: عضو ${v.members || 0} | جزئیات ${v.details || 0} | 🔒${v.locked || 0}${v.modified ? ` | ✏${v.modified}` : ''}</span>`;
          }).join('')
        : '<span style="color:var(--muted);">هیچ قطعه‌ای با برچسب SteelConnPro در مدل باز Tekla یافت نشد.</span>';
    }
    if (tbody) {
      const items = d.modified_items || [];
      const reasonFa = {
        PROFILE_CHANGED: 'تغییر پروفیل',
        MATERIAL_CHANGED: 'تغییر مصالح',
        MOVED_OR_TRIMMED: 'جابه‌جایی/تغییر طول',
      };
      tbody.innerHTML = items.length
        ? items.map((it) => `<tr>
            <td class="ltr">${it.id}</td>
            <td class="ltr">${it.name || '-'}</td>
            <td>${it.story || '-'}</td>
            <td class="ltr">${it.live_profile || '-'} <span style="color:var(--muted);">(${it.expected_profile || '-'})</span></td>
            <td class="ltr">${Number(it.shift_mm || 0).toFixed(1)}</td>
            <td>${(it.reasons || []).map((r) => reasonFa[r] || r).join(' + ')}</td>
            <td><span class="pill ${it.is_locked ? 'warn' : 'info'}">${it.is_locked ? '🔒 قفل' : 'آزاد'}</span></td>
          </tr>`).join('')
        : '<tr><td colspan="7" style="text-align:center;color:var(--ok, #16a34a);font-weight:600;">✔ هیچ اختلاف دستی نسبت به مدل مرجع روی اعضای اسکلت در Tekla شناسایی نشد.</td></tr>';
    }

    if (action === 'LOCK_MODIFIED') {
      toast(`🔒 قفل خودکار اصلاحات دستی تکمیل شد: ${d.newly_locked || 0} عضو جدید قفل شد (جمع قفل‌ها: ${d.total_locked || 0}).`);
    } else if (action === 'LOCK_STORIES') {
      toast(`🛡️ طبقات انتخابی در Tekla قفل شدند (+${d.newly_locked || 0} قطعه قفل جدید | جمع قفل‌ها: ${d.total_locked || 0}).`);
    } else if (action === 'UNLOCK_STORIES') {
      toast(`🔓 قفل طبقات انتخابی برداشته شد (${d.newly_unlocked || 0} قطعه آزاد شد).`);
    } else if (action === 'LOCK_SELECTED') {
      if (!d.selected_in_tekla) {
        toast('هیچ قطعه‌ای در پنجره Tekla انتخاب نشده است! ابتدا قطعات موردنظر را در Tekla انتخاب (Select) کرده و دوباره بزنید.', 'warn');
      } else {
        toast(`📌 ${d.selected_in_tekla} قطعه انتخاب‌شده در Tekla قفل شدند (+${d.newly_locked || 0} جدید | جمع قفل‌ها: ${d.total_locked || 0}).`);
      }
    } else if (action === 'UNLOCK_SELECTED') {
      if (!d.selected_in_tekla) {
        toast('هیچ قطعه‌ای در پنجره Tekla انتخاب نشده است!', 'warn');
      } else {
        toast(`🔓 قفل ${d.selected_in_tekla} قطعه انتخاب‌شده در Tekla برداشته شد (${d.newly_unlocked || 0} آزاد شد).`);
      }
    } else {
      toast(`🔎 اسکن Tekla تکمیل شد (${d.elapsed_sec}s): ${d.modified_count || 0} عضو ویرایش‌شده دستی | ${d.total_locked || 0} قطعه قفل‌شده.`);
    }
  }

  async function exportDXFPackage() {
    const opts = {
      include_sections: $('dxfSec') ? $('dxfSec').checked : true,
      include_plans: $('dxfPlans') ? $('dxfPlans').checked : true,
      include_connections: $('dxfConn') ? $('dxfConn').checked : true,
      include_simple_connections: $('dxfSimple') ? $('dxfSimple').checked : true,
      include_simple_bolted: $('dxfSimpleBolted') ? $('dxfSimpleBolted').checked : true,
      include_panel_zone: $('dxfPz') ? $('dxfPz').checked : true,
      include_beam_bracing: $('dxfFb') ? $('dxfFb').checked : true,
      include_staircase: $('dxfStair') ? $('dxfStair').checked : true,
      include_cnc: $('dxfCnc') ? $('dxfCnc').checked : true,
      group_typical_stories: $('dxfGrpTyp') ? $('dxfGrpTyp').checked : true,
      max_framing_sheets: 0,
    };
    const d = await callApi('export_dxf_package_dialog', [opts], 'در حال تولید پکیج کامل نقشه‌های اتوکد (DXF)...');
    if (d && !d.cancelled) {
      const names = (d.files || []).map((f) => `${f.name} (${f.sheets} شیت)`).join(' | ');
      toast(`پکیج اتوکد ساخته شد (${d.total_sheets} شیت): ${names}`);
    }
  }

  function hydratePipelineData(stepId, d) {
    if (!d) return;
    if (stepId === 'rigid') {
      updateDesignResults(d);
    } else if (stepId === 'scwb') {
      state.scwbRows = d.rows || [];
      if ($('kpiScwbTotal')) $('kpiScwbTotal').textContent = d.total;
      if ($('kpiScwbPass')) $('kpiScwbPass').textContent = d.passed;
      if ($('kpiScwbFail')) $('kpiScwbFail').textContent = d.failed;
      renderScwbTable();
      if (state.scwbRows.length) selectScwbRow(state.scwbRows[0].joint_name);
    } else if (stepId === 'panel_zone') {
      state.pzRows = d.rows || [];
      if ($('kpiPzTotal')) $('kpiPzTotal').textContent = d.total;
      if ($('kpiPzDp')) $('kpiPzDp').textContent = d.need_doubler;
      if ($('kpiPzCp')) $('kpiPzCp').textContent = d.need_continuity;
      renderPzTable();
      if (state.pzRows.length) selectPzRow(state.pzRows[0].joint_name);
    } else if (stepId === 'beam_bracing') {
      state.fbRows = d.rows || [];
      if ($('kpiFbTot')) $('kpiFbTot').textContent = d.total;
      if ($('kpiFbNeed')) $('kpiFbNeed').textContent = d.need_count;
      if ($('kpiFbQty')) $('kpiFbQty').textContent = d.total_braces_qty;
      if ($('kpiFbOk')) $('kpiFbOk').textContent = d.passed;
      renderBeamBracingTable();
      if (state.fbRows.length) selectBeamBracingRow(state.fbRows[0].beam_name);
    } else if (stepId === 'bom' && d.summary) {
      state.bomData = d;
      if ($('kpiBomSheets')) $('kpiBomSheets').textContent = d.summary.total_sheets.toLocaleString();
      if ($('kpiBomNet')) $('kpiBomNet').textContent = d.summary.total_net_plate_kg.toLocaleString();
      if ($('kpiBomGross')) $('kpiBomGross').textContent = d.summary.total_gross_plate_kg.toLocaleString();
      if ($('kpiBomWaste')) $('kpiBomWaste').textContent = d.summary.overall_waste_pct + '%';
      if ($('kpiBomBolts')) $('kpiBomBolts').textContent = d.summary.total_bolts.toLocaleString();
      if ($('tblBomThickBody') && Array.isArray(d.thickness_rows)) {
        $('tblBomThickBody').innerHTML = d.thickness_rows.map((r) => `<tr onclick="App.jumpToCutThick(${r.thickness_mm})">
          <td class="num" style="font-weight:700;">${r.thickness_mm} mm</td>
          <td class="num">${r.total_pieces}</td><td class="num">${r.sheets_required}</td>
          <td class="num">${r.net_weight_kg.toLocaleString()}</td><td class="num">${r.gross_weight_kg.toLocaleString()}</td>
          <td class="num">${r.waste_pct > 30 ? `<span class="pill bad">${r.waste_pct}%</span>` : `<span class="pill ok">${r.waste_pct}%</span>`}</td>
        </tr>`).join('');
      }
      renderBomPiecesTable();
    }
  }

  window.addEventListener('pywebviewready', boot);

  return {
    toast, switchSubtab, toggleTheme, toggleLogDock, clearLogs, showDiagnostics, saveConfig, loadConfig,
    connectEtabs, refreshEtabsInstances, onTashdidModeChange, importTashdidOnly, saveLoadMapping, browseTashdid, extractEtabs, loadSnapshot, saveSnapshot,
    openSectionReview, closeSectionReview, renderSdReviewTable, selectSdSection, onSdFieldEdit, confirmCurrentSdSection, saveAllSdSections,
    renderGravityTable, renderComboTable, setCaseRole, setComboRole,
    loadPreprocessorCatalog, renderCatalogGroup, clickCatalogItem, toggleGroupAll,
    previewCustomSection, addCustomSection, clearSelectedSections, injectSections,
    previewCombos, injectCombos, previewCloner, executeCloner,
    runDesign, updateDesignResults, hydratePipelineData, renderTypesTable, toggleMerge, selectType, mergeSelectedTypes, optimizeWaste,
    loadFloorPlan, renderFloorPlan, resetPlanZoom, refreshFloorPlanIfLoaded, locateTypeOnPlan, locateRigidTypeById, locateSelectedRigidOnPlan, overrideSelectedRigidType, clearPlanHighlight, focusPlanInstance, jumpHighlightStory,
    runSCWB, renderScwbTable, selectScwbRow,
    runPanelZone, renderPzTable, selectPzRow,
    runStiffenersBracing, selectGusset, calcEbfQuick,
    runBeamBracingScan, calcBeamBracingQuick, renderBeamBracingTable, selectBeamBracingRow,
    selectAllTeklaChecks, onTeklaSyncModeChange, setTeklaStoriesPreset, applyTeklaStoryRange, onTeklaStoryChipClick, onTeklaStoryChipChange, scanTeklaManualEdits, runBOM, renderBomPiecesTable, jumpToCutThick, onCutThickChange, loadCutMap, exportExcel, exportWord, exportDXFPackage, exportIFC4, runBimClashCheck, pingTeklaLive, sendToTeklaLive, onSlabTypeChange, onUseCompMenuToggle, updateSlabsOnlyTekla
  };
})();