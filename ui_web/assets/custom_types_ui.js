/* ui_web/assets/custom_types_ui.js — فاز ۷-۱: تیپ‌بندی تعاملی روی پلان و مدیریت تیپ‌های دستی (Check / As-Specified) */
window.CustomTypesUI = (() => {
  const $ = (id) => document.getElementById(id);

  const CAT_TABS = [
    { id: 'BASE_PLATE',      label: '۱. کف‌ستون (BP)' },
    { id: 'RIGID_MOMENT',    label: '۲. صلب (Moment)' },
    { id: 'SIMPLE_WELDED',   label: '۳. مفصلی جوشی' },
    { id: 'SIMPLE_BOLTED',   label: '۴. مفصلی پیچی' },
    { id: 'COLUMN_SPLICE',   label: '۵. وصله ستون' },
    { id: 'PANEL_ZONE',      label: '۶. چشمه اتصال' },
    { id: 'CONTINUOUS_BEAM', label: '۷. پیوسته تیر' },
    { id: 'BRACING_GUSSET',  label: '۸. مهاربند و گاست' },
  ];

  let _cat = 'BASE_PLATE';
  let _story = '';
  let _data = null;              // آخرین پاسخ build_plan_view_data
  let _activeTypeId = '';
  let _editingOldTypeId = '';
  let _selected = new Set();     // member_ids انتخاب‌شده (می‌تواند شامل چند طبقه باشد!)
  let _hoverObj = null;

  // وضعیت Viewport پلان ۲بعدی (تبدیل مختصات متر <-> پیکسل)
  let _cam = { scale: 40, cx: 0, cy: 0, fitted: false };
  let _drag = null;              // { kind: 'BOX'|'PAN', x0, y0, x1, y1, moved, shift, alt }
  let _canvasBound = false;
  let _paintMode = false;
  let _heatmapMode = false;
  let _undoStack = [];
  let _keysBound = false;

  // هوک‌های ادیتور جزئیات برای فازهای ۷-۲ تا ۷-۶ (ثبت پلاگین بدون تغییر هسته ۷-۱)
  const _specRenderers = {};
  function registerSpecRenderer(category, fn) {
    _specRenderers[String(category || '').toUpperCase()] = fn;
  }

  function _toast(msg, kind = 'ok') {
    if (window.App && typeof window.App.toast === 'function') {
      window.App.toast(msg, kind);
      return;
    }
    const box = $('toastBox');
    if (!box) return;
    box.textContent = msg;
    box.className = 'toast ' + kind;
    box.style.display = 'block';
    clearTimeout(box._tm);
    box._tm = setTimeout(() => { box.style.display = 'none'; }, 4000);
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
        _toast('✖ ' + ((res && res.error) || 'خطا در عملیات تیپ‌بندی'), 'err');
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

  async function onPageOpen(targetCat) {
    if (targetCat && CAT_TABS.some((c) => c.id === targetCat)) {
      _cat = targetCat;
    } else {
      try {
        const savedCat = window.localStorage && window.localStorage.getItem('steelconnpro_v2_ct_cat');
        if (savedCat && CAT_TABS.some((c) => c.id === savedCat)) _cat = savedCat;
      } catch (_e) {}
    }
    _renderCatTabs();
    _bindCanvasEvents();
    await reloadPlan(true);
  }

  function _renderCatTabs() {
    const host = $('ctCatTabs');
    if (!host) return;
    host.innerHTML = CAT_TABS.map((c) =>
      `<button class="subtab-btn ${c.id === _cat ? 'active' : ''}" onclick="CustomTypesUI.selectCategory('${c.id}')">${c.label}</button>`
    ).join('');
  }

  async function selectCategory(catId) {
    try { if (window.localStorage) window.localStorage.setItem('steelconnpro_v2_ct_cat', String(catId)); } catch (_e) {}
    if (_cat !== catId) {
      _cat = catId;
      _activeTypeId = '';
      _editingOldTypeId = '';
      _selected.clear();
      _story = ''; // برای BASE_PLATE خودکار روی طبقه پایه می‌نشیند
    }
    _renderCatTabs();
    await reloadPlan(true);
  }

  async function reloadPlan(refit = false) {
    const d = await _call('ct_get_plan_data', [_story, _cat], 'در حال بارگذاری پلان تیپ‌بندی...');
    if (!d) return;
    if (!d.has_snapshot) {
      _data = null;
      if ($('ctPlanEmpty')) $('ctPlanEmpty').style.display = 'flex';
      if ($('ctTypesList')) $('ctTypesList').innerHTML = '<div style="padding:10px;color:var(--muted);font-size:12px;">ابتدا در منوی ۱ مدل ETABS را استخراج یا Snapshot آفلاین بارگذاری کنید.</div>';
      return;
    }
    if ($('ctPlanEmpty')) $('ctPlanEmpty').style.display = 'none';
    _data = d;
    _story = d.story || '';

    // تنظیم کمبوباکس طبقات (از پایین به بالا)
    const stSel = $('ctStorySelect');
    if (stSel) {
      const elevs = d.story_elevations || [];
      stSel.innerHTML = elevs.map((it) => {
        const isBase = (d.base_stories || []).includes(it.story);
        return `<option value="${it.story}" ${it.story === _story ? 'selected' : ''}>${it.story} (z=${Number(it.z_m).toFixed(1)}m)${isBase ? ' ★پایه' : ''}</option>`;
      }).join('');
    }

    // تنظیم فیلتر مقاطع و نمایش/مخفی کردن فیلترهای وابسته به تیر/ستون
    const ek = (d.category_meta && d.category_meta.entity_kind) || 'COLUMN';
    const isCol = (ek === 'COLUMN');
    const isBrace = (ek === 'BRACE');
    const secSel = $('ctFilterSection');
    if (secSel) {
      const prevSec = secSel.value || 'ALL';
      const secs = d.sections_all || [];
      secSel.innerHTML = '<option value="ALL">همه مقاطع</option>' +
        secs.map((s) => `<option value="${s}">${s}</option>`).join('');
      if ([...secSel.options].some((o) => o.value === prevSec)) secSel.value = prevSec;
    }
    if ($('ctFilterPinWrap')) $('ctFilterPinWrap').style.display = (isCol || isBrace) ? 'none' : '';
    if ($('ctFilterBaseWrap')) $('ctFilterBaseWrap').style.display = isCol ? '' : 'none';
    _syncBeamAuxBar();
    if ($('ctFilterBaseOnly') && !d._keepBaseFlag) {
      $('ctFilterBaseOnly').checked = Boolean(d.category_meta && d.category_meta.default_base_only);
    }

    // تنظیم زیرتیپ‌های فرم
    const subSel = $('ctFormSubType');
    if (subSel && d.category_meta && d.category_meta.sub_types) {
      const prevSub = subSel.value;
      subSel.innerHTML = d.category_meta.sub_types.map(([v, t]) => `<option value="${v}">${t}</option>`).join('');
      if ([...subSel.options].some((o) => o.value === prevSub)) subSel.value = prevSub;
    }

    // انتخاب تیپ فعال پیش‌فرض
    const tlist = d.types || [];
    if (!_activeTypeId || !tlist.some((t) => t.type_id === _activeTypeId)) {
      _activeTypeId = tlist.length ? tlist[0].type_id : '';
    }
    if (_activeTypeId) {
      const curT = tlist.find((t) => t.type_id === _activeTypeId);
      if (curT) _fillTypeForm(curT);
    } else {
      prepareNewType(false);
    }

    _updateStatsBadges();
    _renderTypesList();
    _renderSpecSlot();
    if (refit || !_cam.fitted) {
      fitPlan();
    } else {
      drawPlan();
    }
  }

  function _updateStatsBadges() {
    if (!$('ctSelCount')) return;
    $('ctSelCount').textContent = `انتخاب‌شده: ${_selected.size}`;
    $('ctSelCount').className = 'pill ' + (_selected.size > 0 ? 'warn' : 'info');
    if (_data && $('ctCoverageBadge')) {
      const cov = _data.coverage || { assigned: 0, universe: 0 };
      $('ctCoverageBadge').textContent = `پوشش تیپ‌بندی: ${cov.assigned} / ${cov.universe}`;
      $('ctCoverageBadge').className = 'pill ' + (cov.assigned > 0 && cov.assigned >= cov.universe ? 'ok' : 'info');
    }
    if ($('ctActiveTypeBadge')) {
      $('ctActiveTypeBadge').textContent = _activeTypeId ? `تیپ فعال: ${_activeTypeId}` : 'تیپ فعال: تعریف نشده';
    }
  }

  function _fillTypeForm(t) {
    _editingOldTypeId = t.type_id;
    if ($('ctFormTypeId')) $('ctFormTypeId').value = t.type_id;
    if ($('ctFormSubType')) $('ctFormSubType').value = t.sub_type;
    if ($('ctFormMode')) $('ctFormMode').value = t.mode || 'CHECK';
    if ($('ctFormColor')) $('ctFormColor').value = t.color || '#0284c7';
    if ($('ctFormNotes')) $('ctFormNotes').value = t.notes || '';
  }

  function toggleTypeFormPanel(forceOpen) {
    const w = $('ctTypeFormWrap');
    if (!w) return;
    const next = (typeof forceOpen === 'boolean') ? forceOpen : (w.style.display === 'none');
    w.style.display = next ? 'block' : 'none';
  }

  async function _pushUndo() {
    const snap = await _call('ct_get_registry_snapshot', [], '');
    if (!snap) return;
    _undoStack.push(snap);
    if (_undoStack.length > 15) _undoStack.shift();
    if ($('ctUndoBtn')) $('ctUndoBtn').disabled = (_undoStack.length === 0);
  }

  async function undoLastAction() {
    if (!_undoStack.length) {
      _toast('تغییری برای بازگردانی (Undo) وجود ندارد.', 'warn');
      return;
    }
    const prev = _undoStack.pop();
    if ($('ctUndoBtn')) $('ctUndoBtn').disabled = (_undoStack.length === 0);
    const r = await _call('ct_restore_registry_snapshot', [prev], 'در حال بازگردانی آخرین تغییر (Undo)...');
    if (!r) return;
    _toast('↶ آخرین تغییر با موفقیت بازگردانی شد.');
    await reloadPlan(false);
  }

  function prepareNewType(focusInput = true) {
    _editingOldTypeId = '';
    if (focusInput) toggleTypeFormPanel(true);
    const pref = (_data && _data.category_meta && _data.category_meta.prefix) ? _data.category_meta.prefix : 'T-';
    const existing = new Set(((_data && _data.types) || []).map((t) => t.type_id));
    let n = 1;
    while (existing.has(`${pref}${n}`)) n += 1;
    const pal = (_data && _data.palette) || ['#0284c7', '#059669', '#d97706', '#dc2626', '#7c3aed'];
    const col = pal[(existing.size) % pal.length];
    if ($('ctFormTypeId')) {
      $('ctFormTypeId').value = `${pref}${n}`;
      if (focusInput) $('ctFormTypeId').focus();
    }
    if ($('ctFormMode')) $('ctFormMode').value = 'CHECK';
    if ($('ctFormColor')) $('ctFormColor').value = col;
    if ($('ctFormNotes')) $('ctFormNotes').value = '';
  }

  function selectType(typeId, alsoSelectMembers = false) {
    _activeTypeId = typeId;
    const t = ((_data && _data.types) || []).find((x) => x.type_id === typeId);
    if (t) {
      _fillTypeForm(t);
      if (alsoSelectMembers) {
        _selected = new Set(t.member_ids || []);
      }
    }
    _updateStatsBadges();
    _renderTypesList();
    _renderSpecSlot();
    drawPlan();
  }

  async function saveTypeForm() {
    if (!_data) { _toast('ابتدا مدل ETABS یا Snapshot را بارگذاری کنید.', 'warn'); return; }
    const payload = {
      category: _cat,
      type_id: ($('ctFormTypeId') ? $('ctFormTypeId').value : '').trim(),
      old_type_id: _editingOldTypeId,
      sub_type: $('ctFormSubType') ? $('ctFormSubType').value : '',
      mode: $('ctFormMode') ? $('ctFormMode').value : 'CHECK',
      color: $('ctFormColor') ? $('ctFormColor').value : '#0284c7',
      notes: $('ctFormNotes') ? $('ctFormNotes').value : '',
    };
    const r = await _call('ct_save_type', [payload], 'در حال ذخیره تیپ...');
    if (!r) return;
    _activeTypeId = r.type_id;
    _editingOldTypeId = r.type_id;
    toggleTypeFormPanel(false);
    _toast(`✔ تیپ «${r.type_id}» (${r.mode === 'AS_SPECIFIED' ? 'قفل مصوب CAD/Tekla' : 'حالت کنترل ناظر'}) ذخیره شد.`);
    await reloadPlan(false);
  }

  async function toggleTypeMode(typeId) {
    const t = ((_data && _data.types) || []).find((x) => x.type_id === typeId);
    if (!t) return;
    const nextMode = (t.mode === 'AS_SPECIFIED') ? 'CHECK' : 'AS_SPECIFIED';
    const r = await _call('ct_set_type_mode', [typeId, nextMode], '');
    if (!r) return;
    _toast(`حالت تیپ «${typeId}» تغییر کرد به: ${nextMode === 'AS_SPECIFIED' ? '🔒 قفل مصوب (CAD/Tekla)' : '🔍 کنترل با ETABS (CHECK)'}`);
    await reloadPlan(false);
  }

  async function deleteType(typeId) {
    await _pushUndo();
    const r = await _call('ct_delete_type', [typeId], 'در حال حذف تیپ...');
    if (!r) return;
    if (_activeTypeId === typeId) _activeTypeId = '';
    if (_editingOldTypeId === typeId) _editingOldTypeId = '';
    _toast(`تیپ «${typeId}» حذف شد (برای بازگردانی Ctrl+Z بزنید).`, 'warn');
    await reloadPlan(false);
  }

  async function assignSelectedToActive() {
    if (!_data) return;
    if (!_selected.size) {
      _toast('ابتدا یک یا چند عضو را روی پلان (با کلیک، کادر کشیدن یا فیلتر) انتخاب کنید.', 'warn');
      return;
    }
    if (!_activeTypeId) {
      await saveTypeForm();
      if (!_activeTypeId) return;
    }
    await _pushUndo();
    const r = await _call('ct_assign_members', [_activeTypeId, [..._selected], true], 'در حال انتساب اعضا به تیپ...');
    if (!r) return;
    _toast(`✔ ${r.added} عضو جدید به تیپ «${r.type_id}» منتسب شد (جمع اعضای تیپ: ${r.total_members}${r.moved_from_other_types ? ` | انتقال از تیپ دیگر: ${r.moved_from_other_types}` : ''}).`);
    await reloadPlan(false);
  }

  async function unassignSelected() {
    if (!_data || !_selected.size) {
      _toast('ابتدا اعضایی را برای لغو انتساب انتخاب کنید.', 'warn');
      return;
    }
    await _pushUndo();
    const r = await _call('ct_unassign_members', [[..._selected], _cat, ''], 'در حال لغو انتساب...');
    if (!r) return;
    _toast(`انتساب ${r.removed || 0} عضو در این خانواده لغو شد.`, 'warn');
    await reloadPlan(false);
  }

  function clearSelection() {
    _selected.clear();
    _updateStatsBadges();
    drawPlan();
  }

  async function applyFilterSelect(scope) {
    if (!_data) return;
    const flt = {
      category: _cat,
      story: (scope === 'STORY') ? _story : 'ALL',
      section: $('ctFilterSection') ? $('ctFilterSection').value : 'ALL',
      pin_status: $('ctFilterPin') ? $('ctFilterPin').value : 'ALL',
      base_only: $('ctFilterBaseOnly') ? $('ctFilterBaseOnly').checked : false,
      unassigned_only: $('ctFilterUnassigned') ? $('ctFilterUnassigned').checked : false,
    };
    const r = await _call('ct_select_by_filter', [flt], 'در حال انتخاب اعضا با فیلتر...');
    if (!r) return;
    const ids = r.member_ids || [];
    _selected = new Set(ids);
    _updateStatsBadges();
    drawPlan();
    _toast(`✔ ${ids.length} عضو با فیلتر انتخاب شد (${scope === 'STORY' ? `طبقه ${_story}` : 'کل ساختمان'}). حالا روی «➕ انتساب به تیپ فعال» کلیک کنید.`);
  }

  async function onStoryChange() {
    const sel = $('ctStorySelect');
    if (!sel) return;
    _story = sel.value;
    await reloadPlan(false);
  }

  async function saveJsonDialog() {
    const d = await _call('ct_save_json_dialog', [], 'در حال ذخیره فایل تیپ‌بندی JSON...');
    if (d && !d.cancelled && d.path) {
      _toast(`✔ فایل تیپ‌بندی ذخیره شد (${d.types_count} تیپ): ${d.path}`);
    }
  }

  async function loadJsonDialog() {
    const d = await _call('ct_load_json_dialog', [], 'در حال بارگذاری فایل تیپ‌بندی JSON...');
    if (d && !d.cancelled) {
      _activeTypeId = '';
      _selected.clear();
      _toast(`✔ فایل تیپ‌بندی بارگذاری شد (${d.types_count} تیپ).`);
      await reloadPlan(false);
    }
  }

  function _renderTypesList() {
    const host = $('ctTypesList');
    if (!host || !_data) return;
    const list = _data.types || [];
    if (!list.length) {
      host.innerHTML = `<div style="padding:10px;color:var(--muted);font-size:11.5px;text-align:center;">
        هنوز تیپی برای این خانواده تعریف نشده است.<br/>نام تیپ را بالا بنویسید و «💾 ذخیره تیپ» را بزنید.
      </div>`;
      return;
    }
    const catW = (_data.category_weight_summary || {});
    if ($('ctCatWeightBadge')) {
      const cKg = Number(catW.category_total_weight_kg || 0);
      const aKg = Number(catW.all_categories_weight_kg || 0);
      $('ctCatWeightBadge').textContent = cKg >= 1000
        ? `⚖️ وزن خانواده: ${(cKg / 1000).toFixed(2)} تن (کل: ${(aKg / 1000).toFixed(2)} تن)`
        : `⚖️ وزن خانواده: ${cKg.toFixed(0)} kg (کل: ${(aKg / 1000).toFixed(2)} تن)`;
    }
    const _fmtW = (kg) => (kg >= 1000 ? `${(kg / 1000).toFixed(2)}t` : `${Number(kg || 0).toFixed(0)}kg`);
    host.innerHTML = list.map((t) => {
      const active = (t.type_id === _activeTypeId);
      const isLock = (t.mode === 'AS_SPECIFIED');
      const aud = t.audit_summary || {};
      const isNG = Boolean(aud.checked_count && !aud.is_ok);
      const wi = t.weight_info || {};
      const uKg = Number(wi.unit_weight_kg || 0);
      const totKg = Number(wi.total_weight_kg || 0);
      const audPill = aud.checked_count
        ? `<span class="pill ${aud.is_ok ? 'ok' : 'bad'}" style="font-size:10px;">${aud.is_ok ? '✔' : '✖'} ${aud.max_dcr}</span>`
        : '';
      const wtBadge = uKg > 0
        ? `<span class="pill info ltr" style="font-size:9.8px;background:rgba(14,165,233,0.12);color:#38bdf8;" title="وزن تقریبی هر اتصال: ${uKg} kg | وزن کل تیپ (${wi.multiplier || 0} اتصال): ${totKg} kg">⚖️ ${uKg.toFixed(1)}kg/u · ${_fmtW(totKg)}</span>`
        : '';
      const fixBtn = (isNG && !isLock)
        ? `<button class="btn btn-sm btn-warn" style="padding:2px 6px;font-size:10.5px;" onclick="event.stopPropagation();CustomTypesUI.autoFixType('${t.type_id}')" title="اصلاح حداقلی پارامتر بحرانی این تیپ بدون دست‌کاری سایر ابعاد مصوب">⚡ Auto-Fix</button>`
        : '';
      return `<div class="ct-type-item ${active ? 'active' : ''}" onclick="CustomTypesUI.selectType('${t.type_id}', false)">
        <div style="display:flex;align-items:center;justify-content:space-between;gap:6px;">
          <div style="display:flex;align-items:center;gap:6px;">
            <span class="ct-swatch" style="background:${t.color};"></span>
            <strong class="ltr" style="font-size:12.5px;">${t.type_id}</strong>
            <span style="font-size:10.5px;color:var(--muted);">${t.sub_type}</span>
          </div>
          <div style="display:flex;align-items:center;gap:4px;">${audPill}<span class="pill info">${t.member_count || 0} عضو</span></div>
        </div>
        <div style="display:flex;align-items:center;justify-content:space-between;gap:5px;margin-top:5px;flex-wrap:wrap;">
          <div style="display:flex;align-items:center;gap:4px;flex-wrap:wrap;">
            <button class="btn btn-sm ${isLock ? 'btn-warn' : 'btn-outline'}" onclick="event.stopPropagation();CustomTypesUI.toggleTypeMode('${t.type_id}')" title="تغییر بین حالت کنترل ناظر (CHECK) و قفل ابعاد مصوب (AS_SPECIFIED)">
              ${isLock ? '🔒 مصوب CAD/Tekla' : '🔍 کنترل ETABS'}
            </button>
            ${fixBtn}
          </div>
          <div style="display:flex;gap:4px;">
            <button class="btn btn-sm btn-outline" onclick="event.stopPropagation();CustomTypesUI.selectType('${t.type_id}', true)" title="انتخاب اعضای این تیپ روی پلان">🎯</button>
            <button class="btn btn-sm btn-outline" onclick="event.stopPropagation();CustomTypesUI.editTypeMeta('${t.type_id}')" title="ویرایش نام، رنگ یا زیرتیپ">✏️</button>
            <button class="btn btn-sm btn-outline" onclick="event.stopPropagation();CustomTypesUI.duplicateType('${t.type_id}')" title="ساخت کپی فوری از این تیپ (Duplicate)">📄</button>
            <button class="btn btn-sm btn-outline" onclick="event.stopPropagation();CustomTypesUI.deleteType('${t.type_id}')" title="حذف تیپ">🗑</button>
          </div>
        </div>
        ${wtBadge ? `<div style="display:flex;align-items:center;justify-content:space-between;margin-top:4px;gap:6px;">${wtBadge}<span style="font-size:10px;color:var(--muted);">${wi.steel_grade || ''}</span></div>` : ''}
      </div>`;
    }).join('');
  }

  function _renderSpecSlot() {
    const slot = $('ctSpecEditorSlot');
    if (!slot || !_data) return;
    const t = (_data.types || []).find((x) => x.type_id === _activeTypeId);
    if (!t) {
      slot.innerHTML = '<div style="font-size:11.5px;color:var(--muted);padding:8px;">یک تیپ بسازید یا انتخاب کنید تا مشخصات اجرایی آن نمایش داده شود.</div>';
      return;
    }
    const customRenderer = _specRenderers[_cat];
    if (typeof customRenderer === 'function') {
      customRenderer(slot, t, _data);
      return;
    }
    const specKeys = Object.keys(t.spec || {});
    slot.innerHTML = `
      <div style="font-size:11.5px;line-height:1.65;">
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:5px;">
          <strong>مشخصات اجرایی تیپ <span class="ltr">${t.type_id}</span></strong>
          <span class="pill ${t.mode === 'AS_SPECIFIED' ? 'warn' : 'info'}">${t.mode === 'AS_SPECIFIED' ? '🔒 قفل مصوب CAD/Tekla' : '🔍 کنترل با ETABS'}</span>
        </div>
        <div style="color:var(--muted);font-size:11px;">
          زیرتیپ: <strong class="ltr">${t.sub_type}</strong> | اعضای منتسب‌شده: <strong>${t.member_count || 0}</strong><br/>
          ${specKeys.length
            ? `فیلدهای ثبت‌شده: <span class="ltr">${specKeys.join(', ')}</span>`
            : 'ادیتور جزئیات دقیق مهندسی این خانواده (ابعاد ورق، مختصات (0,0) میل‌مهار و سخت‌کننده، نوع و طول جوش در هر راستا) در زیرفاز اختصاصی همین خانواده به این پنل متصل می‌شود.'}
        </div>
      </div>`;
  }

  // ============================================================================
  // موتور رندر ۲بعدی Canvas تعاملی (پشتیبانی کامل تم روشن/تیره، کلیک، Marquee، Zoom/Pan)
  // ============================================================================
  function _worldToScreen(wx, wy, w, h) {
    const sx = w * 0.5 + (wx - _cam.cx) * _cam.scale;
    const sy = h * 0.5 - (wy - _cam.cy) * _cam.scale;
    return [sx, sy];
  }

  function _screenToWorld(sx, sy, w, h) {
    const wx = _cam.cx + (sx - w * 0.5) / Math.max(1e-6, _cam.scale);
    const wy = _cam.cy - (sy - h * 0.5) / Math.max(1e-6, _cam.scale);
    return [wx, wy];
  }

  function fitPlan() {
    const cv = $('ctPlanCanvas');
    if (!cv || !_data || !_data.bounds) return;
    const rect = cv.getBoundingClientRect();
    const w = Math.max(300, rect.width || cv.clientWidth || 700);
    const h = Math.max(260, rect.height || cv.clientHeight || 460);
    const b = _data.bounds;
    const spanX = Math.max(2.0, (b.max_x - b.min_x));
    const spanY = Math.max(2.0, (b.max_y - b.min_y));
    const pad = 0.80;
    _cam.cx = 0.5 * (b.min_x + b.max_x);
    _cam.cy = 0.5 * (b.min_y + b.max_y);
    _cam.scale = Math.min((w * pad) / spanX, (h * pad) / spanY);
    _cam.fitted = true;
    drawPlan();
  }

  function _distPtSeg(px, py, x1, y1, x2, y2) {
    const dx = x2 - x1, dy = y2 - y1;
    const l2 = dx * dx + dy * dy;
    if (l2 < 1e-6) return Math.hypot(px - x1, py - y1);
    let t = ((px - x1) * dx + (py - y1) * dy) / l2;
    t = Math.max(0, Math.min(1, t));
    return Math.hypot(px - (x1 + t * dx), py - (y1 + t * dy));
  }

  function _hitTest(sx, sy, w, h) {
    if (!_data) return null;
    const ek = (_data.category_meta && _data.category_meta.entity_kind) || 'COLUMN';
    if (ek === 'COLUMN') {
      let best = null, bestD = 16;
      for (const c of (_data.columns || [])) {
        const [cx, cy] = _worldToScreen(c.x, c.y, w, h);
        const d = Math.hypot(sx - cx, sy - cy);
        if (d < bestD) { bestD = d; best = { kind: 'COLUMN', obj: c }; }
      }
      return best;
    } else if (ek === 'BRACE') {
      let best = null, bestD = 14;
      for (const br of (_data.braces || [])) {
        const [x1, y1] = _worldToScreen(br.x1, br.y1, w, h);
        const [x2, y2] = _worldToScreen(br.x2, br.y2, w, h);
        const d = _distPtSeg(sx, sy, x1, y1, x2, y2);
        if (d < bestD) { bestD = d; best = { kind: 'BRACE', obj: br }; }
      }
      return best;
    } else {
      let best = null, bestD = 10;
      for (const b of (_data.beams || [])) {
        const [x1, y1] = _worldToScreen(b.x1, b.y1, w, h);
        const [x2, y2] = _worldToScreen(b.x2, b.y2, w, h);
        const d = _distPtSeg(sx, sy, x1, y1, x2, y2);
        if (d < bestD) { bestD = d; best = { kind: 'BEAM', obj: b }; }
      }
      return best;
    }
  }

  function _boxSelectIds(rx1, ry1, rx2, ry2, w, h) {
    if (!_data) return [];
    const loX = Math.min(rx1, rx2), hiX = Math.max(rx1, rx2);
    const loY = Math.min(ry1, ry2), hiY = Math.max(ry1, ry2);
    const ek = (_data.category_meta && _data.category_meta.entity_kind) || 'COLUMN';
    const hits = [];
    if (ek === 'COLUMN') {
      for (const c of (_data.columns || [])) {
        const [cx, cy] = _worldToScreen(c.x, c.y, w, h);
        if (cx >= loX && cx <= hiX && cy >= loY && cy <= hiY) hits.push(c.id);
      }
    } else if (ek === 'BRACE') {
      for (const br of (_data.braces || [])) {
        if (br.is_valid === false) continue;
        const [x1, y1] = _worldToScreen(br.x1, br.y1, w, h);
        const [x2, y2] = _worldToScreen(br.x2, br.y2, w, h);
        const mx = 0.5 * (x1 + x2), my = 0.5 * (y1 + y2);
        if ((mx >= loX && mx <= hiX && my >= loY && my <= hiY) ||
            (x1 >= loX && x1 <= hiX && y1 >= loY && y1 <= hiY && x2 >= loX && x2 <= hiX && y2 >= loY && y2 <= hiY)) {
          hits.push(br.id);
        }
      }
    } else {
      for (const b of (_data.beams || [])) {
        if (b.is_steel === false) continue;
        const [x1, y1] = _worldToScreen(b.x1, b.y1, w, h);
        const [x2, y2] = _worldToScreen(b.x2, b.y2, w, h);
        const mx = 0.5 * (x1 + x2), my = 0.5 * (y1 + y2);
        if ((mx >= loX && mx <= hiX && my >= loY && my <= hiY) ||
            (x1 >= loX && x1 <= hiX && y1 >= loY && y1 <= hiY && x2 >= loX && x2 <= hiX && y2 >= loY && y2 <= hiY)) {
          hits.push(b.id);
        }
      }
    }
    return hits;
  }

  function _bindCanvasEvents() {
    const cv = $('ctPlanCanvas');
    if (!cv || _canvasBound) return;
    _canvasBound = true;

    const getPos = (ev) => {
      const r = cv.getBoundingClientRect();
      return [ev.clientX - r.left, ev.clientY - r.top, r.width, r.height];
    };

    cv.addEventListener('contextmenu', (e) => e.preventDefault());

    cv.addEventListener('mousedown', (ev) => {
      if (!_data) return;
      const [sx, sy] = getPos(ev);
      if (ev.button === 1 || ev.button === 2) {
        _drag = { kind: 'PAN', x0: sx, y0: sy, cx0: _cam.cx, cy0: _cam.cy, moved: false };
      } else if (ev.button === 0) {
        _drag = { kind: 'BOX', x0: sx, y0: sy, x1: sx, y1: sy, moved: false, shift: ev.shiftKey, alt: ev.altKey };
      }
    });

    window.addEventListener('mousemove', (ev) => {
      if (!_data) return;
      const [sx, sy, w, h] = getPos(ev);
      if (_drag) {
        if (Math.hypot(sx - _drag.x0, sy - _drag.y0) > 4) _drag.moved = true;
        if (_drag.kind === 'PAN') {
          _cam.cx = _drag.cx0 - (sx - _drag.x0) / Math.max(1e-6, _cam.scale);
          _cam.cy = _drag.cy0 + (sy - _drag.y0) / Math.max(1e-6, _cam.scale);
          drawPlan();
        } else if (_drag.kind === 'BOX') {
          _drag.x1 = sx; _drag.y1 = sy;
          drawPlan();
        }
        return;
      }
      if (sx >= 0 && sy >= 0 && sx <= w && sy <= h) {
        const hit = _hitTest(sx, sy, w, h);
        const prevId = _hoverObj ? _hoverObj.obj.id : '';
        const newId = hit ? hit.obj.id : '';
        _hoverObj = hit;
        const tip = $('ctPlanHover');
        if (tip) {
          if (hit) {
            const o = hit.obj;
            tip.textContent = hit.kind === 'COLUMN'
              ? `ستون ${o.label} (${o.id}) | مقطع: ${o.section} | ${o.is_base ? '★ستون پایه' : o.story} | تیپ: ${o.type_id || 'تعیین‌نشده'}`
              : (hit.kind === 'BRACE'
                  ? `مهاربند ${o.label} (${o.id}) | مقطع: ${o.section} | L=${o.length_m}m | θ=${o.angle_deg}° | تیپ: ${o.type_id || 'تعیین‌نشده'}`
                  : (o.is_steel === false
                      ? `تیر ${o.label} (${o.id}) | مقطع: ${o.section} | ⚠ بتنی/غیرفولادی (غیرقابل انتخاب برای اتصال فولادی)`
                      : `تیر ${o.label} (${o.id}) | مقطع: ${o.section} (${o.d_mm}×${o.bf_mm}) | ${o.pin_status} | L=${o.length_m}m | تیپ: ${o.type_id || 'تعیین‌نشده'}`));
          } else {
            tip.textContent = 'کلیک: انتخاب/لغو | درگ چپ: کادر انتخاب (Shift افزودن / Alt کم‌کردن) | درگ راست: جابه‌جایی | اسکرول: زوم';
          }
        }
        if (prevId !== newId) drawPlan();
      }
    });

    window.addEventListener('mouseup', async (ev) => {
      if (!_drag || !_data) return;
      const [sx, sy, w, h] = getPos(ev);
      const d = _drag;
      _drag = null;
      if (d.kind === 'BOX') {
        let hitIds = [];
        if (!d.moved) {
          const hit = _hitTest(sx, sy, w, h);
          if (hit) {
            if (hit.kind === 'BEAM' && hit.obj.is_steel === false) {
              _toast(`تیر ${hit.obj.label} (${hit.obj.section}) مقطع بتنی/غیرفولادی است و در اتصال فولادی قابل انتخاب نیست.`, 'warn');
            } else {
              hitIds = [hit.obj.id];
            }
          }
        } else {
          hitIds = _boxSelectIds(d.x0, d.y0, sx, sy, w, h);
        }

        if (_paintMode && hitIds.length > 0) {
          if (d.alt) {
            await _pushUndo();
            const ru = await _call('ct_unassign_members', [hitIds, _cat, ''], '');
            if (ru) {
              _toast(`🖌️ انتساب ${ru.removed || 0} عضو با قلم‌مو لغو شد.`, 'warn');
              await reloadPlan(false);
            }
          } else {
            if (!_activeTypeId) {
              _toast('ابتدا یک تیپ را انتخاب یا ایجاد کنید تا قلم‌مو روی آن اعمال شود.', 'warn');
            } else {
              await _pushUndo();
              const ra = await _call('ct_assign_members', [_activeTypeId, hitIds, true], '');
              if (ra) {
                _toast(`🖌️ ${hitIds.length} عضو فوراً به «${ra.type_id}» منسوب شد (جمع: ${ra.total_members}).`);
                await reloadPlan(false);
              }
            }
          }
          return;
        }

        if (!d.moved) {
          if (hitIds.length) {
            const id = hitIds[0];
            if (_selected.has(id)) _selected.delete(id);
            else _selected.add(id);
          }
        } else {
          if (d.alt) {
            hitIds.forEach((id) => _selected.delete(id));
          } else {
            if (!d.shift) _selected.clear();
            hitIds.forEach((id) => _selected.add(id));
          }
        }
        _updateStatsBadges();
        drawPlan();
      }
    });

    if (!_keysBound) {
      _keysBound = true;
      window.addEventListener('keydown', (ev) => {
        const pg = $('page-custom-types');
        if (!pg || !pg.classList.contains('active')) return;
        const tag = (document.activeElement && document.activeElement.tagName) ? document.activeElement.tagName.toUpperCase() : '';
        if (tag === 'INPUT' || tag === 'SELECT' || tag === 'TEXTAREA') return;
        if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === 'z') {
          ev.preventDefault();
          undoLastAction();
        } else if (ev.key === 'Enter') {
          if (_selected.size > 0) { ev.preventDefault(); assignSelectedToActive(); }
        } else if (ev.key === 'Delete' || ev.key === 'Backspace') {
          if (_selected.size > 0) { ev.preventDefault(); unassignSelected(); }
        } else if (ev.key === 'Escape') {
          if (_selected.size > 0) clearSelection();
          else if (_paintMode) togglePaintMode();
        } else if (ev.key.toLowerCase() === 'f') {
          ev.preventDefault(); fitPlan();
        } else if (ev.key.toLowerCase() === 'p') {
          ev.preventDefault(); togglePaintMode();
        }
      });
    }

    cv.addEventListener('wheel', (ev) => {
      if (!_data) return;
      ev.preventDefault();
      const [sx, sy, w, h] = getPos(ev);
      const [wx, wy] = _screenToWorld(sx, sy, w, h);
      const fac = ev.deltaY < 0 ? 1.15 : (1.0 / 1.15);
      _cam.scale = Math.max(4, Math.min(600, _cam.scale * fac));
      const [nx, ny] = _worldToScreen(wx, wy, w, h);
      _cam.cx += (nx - sx) / _cam.scale;
      _cam.cy -= (ny - sy) / _cam.scale;
      drawPlan();
    }, { passive: false });

    window.addEventListener('resize', () => {
      if (_data && $('page-custom-types') && $('page-custom-types').classList.contains('active')) {
        drawPlan();
      }
    });
  }

  function drawPlan() {
    const cv = $('ctPlanCanvas');
    if (!cv || !_data) return;
    const dpr = window.devicePixelRatio || 1;
    const rect = cv.getBoundingClientRect();
    const w = Math.max(300, Math.round(rect.width || 700));
    const h = Math.max(260, Math.round(rect.height || 460));
    if (cv.width !== Math.round(w * dpr) || cv.height !== Math.round(h * dpr)) {
      cv.width = Math.round(w * dpr);
      cv.height = Math.round(h * dpr);
    }
    const ctx = cv.getContext('2d');
    ctx.save();
    ctx.scale(dpr, dpr);

    const isLight = document.body.classList.contains('light');
    ctx.fillStyle = isLight ? '#f8fafc' : '#0f172a';
    ctx.fillRect(0, 0, w, h);

    const ekDraw = (_data.category_meta && _data.category_meta.entity_kind) || 'COLUMN';
    const isColCat = (ekDraw === 'COLUMN');
    const isBraceCat = (ekDraw === 'BRACE');

    // 1. شبکه آکس‌بندی (Grid)
    ctx.save();
    ctx.strokeStyle = isLight ? 'rgba(100,116,139,0.28)' : 'rgba(148,163,184,0.18)';
    ctx.lineWidth = 1;
    ctx.setLineDash([5, 5]);
    ctx.font = 'bold 11px monospace';
    ctx.fillStyle = isLight ? '#475569' : '#94a3b8';
    for (const gx of (_data.grid_x || [])) {
      const [sx] = _worldToScreen(gx.coord, 0, w, h);
      ctx.beginPath(); ctx.moveTo(sx, 22); ctx.lineTo(sx, h - 10); ctx.stroke();
      ctx.textAlign = 'center';
      ctx.fillText(gx.label, sx, 14);
    }
    for (const gy of (_data.grid_y || [])) {
      const [, sy] = _worldToScreen(0, gy.coord, w, h);
      ctx.beginPath(); ctx.moveTo(24, sy); ctx.lineTo(w - 10, sy); ctx.stroke();
      ctx.textAlign = 'left';
      ctx.fillText(gy.label, 6, sy + 4);
    }
    ctx.restore();

    // 2. تیرها (در حالت مهاربند یا ستون، کمرنگ پس‌زمینه؛ در حالت تیر، فعال)
    const isBeamCat = (!isColCat && !isBraceCat);
    for (const b of (_data.beams || [])) {
      const [x1, y1] = _worldToScreen(b.x1, b.y1, w, h);
      const [x2, y2] = _worldToScreen(b.x2, b.y2, w, h);
      const isSel = isBeamCat && _selected.has(b.id);
      const isHov = isBeamCat && _hoverObj && _hoverObj.kind === 'BEAM' && _hoverObj.obj.id === b.id;
      const isFixed = (b.pin_status || 'Fixed') === 'Fixed';

      if (isSel) {
        ctx.strokeStyle = '#f59e0b';
        ctx.lineWidth = 8;
        ctx.globalAlpha = 0.45;
        ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); ctx.stroke();
        ctx.globalAlpha = 1.0;
      }

      const isConcB = (isBeamCat && b.is_steel === false);
      ctx.save();
      if (isConcB) {
        ctx.setLineDash([4, 4]);
        ctx.strokeStyle = isLight ? '#cbd5e1' : '#334155';
        ctx.lineWidth = 1.4;
      } else if (isBeamCat && _heatmapMode) {
        ctx.strokeStyle = !b.type_id
          ? (isLight ? '#94a3b8' : '#475569')
          : (b.audit_ok === true ? '#16a34a' : (b.audit_ok === false ? '#dc2626' : '#f59e0b'));
        ctx.lineWidth = b.type_id ? (isSel || isHov ? 5.0 : 3.8) : 1.8;
      } else if (isBeamCat && b.type_color) {
        ctx.strokeStyle = b.type_color;
        ctx.lineWidth = isSel || isHov ? 4.8 : 3.6;
      } else if (isSel) {
        ctx.strokeStyle = '#f59e0b';
        ctx.lineWidth = 4.2;
      } else if (isHov) {
        ctx.strokeStyle = isLight ? '#0284c7' : '#38bdf8';
        ctx.lineWidth = 3.6;
      } else {
        ctx.strokeStyle = !isBeamCat
          ? (isLight ? '#cbd5e1' : '#334155')
          : (isFixed ? (isLight ? '#334155' : '#94a3b8') : (isLight ? '#94a3b8' : '#475569'));
        ctx.lineWidth = !isBeamCat ? 1.4 : (isFixed ? 2.4 : 1.6);
      }
      ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); ctx.stroke();
      ctx.restore();

      if (isBeamCat && b.type_id) {
        const mx = 0.5 * (x1 + x2), my = 0.5 * (y1 + y2);
        const tagTxt = b.audit_ok === true ? `${b.type_id} ✔` : (b.audit_ok === false ? `${b.type_id} ✖` : b.type_id);
        const tagCol = _heatmapMode
          ? (b.audit_ok === true ? '#16a34a' : (b.audit_ok === false ? '#dc2626' : '#d97706'))
          : b.type_color;
        _drawTag(ctx, mx, my - 6, tagTxt, tagCol, isLight);
      }
    }

    // 3. مهاربندها (در خانواده BRACING_GUSSET کاملاً تعاملی، ضخیم و رنگی؛ در سایر خانواده‌ها خط‌چین پس‌زمینه)
    if ((_data.braces || []).length) {
      for (const br of _data.braces) {
        const [x1, y1] = _worldToScreen(br.x1, br.y1, w, h);
        const [x2, y2] = _worldToScreen(br.x2, br.y2, w, h);
        if (!isBraceCat) {
          ctx.save();
          ctx.strokeStyle = isLight ? 'rgba(148,163,184,0.55)' : 'rgba(148,163,184,0.30)';
          ctx.lineWidth = 1.2;
          ctx.setLineDash([3, 3]);
          ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); ctx.stroke();
          ctx.restore();
          continue;
        }
        const isSelB = _selected.has(br.id);
        const isHovB = _hoverObj && _hoverObj.kind === 'BRACE' && _hoverObj.obj.id === br.id;
        if (isSelB) {
          ctx.save();
          ctx.strokeStyle = '#f59e0b';
          ctx.lineWidth = 10;
          ctx.globalAlpha = 0.42;
          ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); ctx.stroke();
          ctx.restore();
        }
        ctx.save();
        if (_heatmapMode) {
          ctx.strokeStyle = !br.type_id
            ? (isLight ? '#64748b' : '#94a3b8')
            : (br.audit_ok === true ? '#16a34a' : (br.audit_ok === false ? '#dc2626' : '#f59e0b'));
          ctx.lineWidth = br.type_id ? (isSelB || isHovB ? 5.8 : 4.6) : 3.2;
        } else if (br.type_color) {
          ctx.strokeStyle = br.type_color;
          ctx.lineWidth = isSelB || isHovB ? 5.8 : 4.6;
        } else if (isSelB) {
          ctx.strokeStyle = '#f59e0b';
          ctx.lineWidth = 5.0;
        } else if (isHovB) {
          ctx.strokeStyle = '#38bdf8';
          ctx.lineWidth = 5.0;
        } else {
          ctx.strokeStyle = isLight ? '#0369a1' : '#38bdf8';
          ctx.lineWidth = 3.4;
        }
        ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); ctx.stroke();
        // نقاط پایانی مهاربند برای تمایز واضح از تیرها
        ctx.fillStyle = ctx.strokeStyle;
        for (const [px, py] of [[x1, y1], [x2, y2]]) {
          ctx.beginPath(); ctx.arc(px, py, 3.6, 0, Math.PI * 2); ctx.fill();
        }
        ctx.restore();

        if (br.type_id) {
          const mx = 0.5 * (x1 + x2), my = 0.5 * (y1 + y2);
          const tagTxt = br.audit_ok === true ? `${br.type_id} ✔` : (br.audit_ok === false ? `${br.type_id} ✖` : br.type_id);
          const tagCol = _heatmapMode
            ? (br.audit_ok === true ? '#16a34a' : (br.audit_ok === false ? '#dc2626' : '#d97706'))
            : br.type_color;
          _drawTag(ctx, mx, my - 8, tagTxt, tagCol, isLight);
        }
      }
    }

    // 4. ستون‌ها
    for (const c of (_data.columns || [])) {
      const [cx, cy] = _worldToScreen(c.x, c.y, w, h);
      const isSel = isColCat && _selected.has(c.id);
      const isHov = _hoverObj && _hoverObj.kind === 'COLUMN' && _hoverObj.obj.id === c.id;
      const sz = Math.max(7, Math.min(18, (c.d_mm / 1000.0) * _cam.scale * 1.25));

      if (isSel) {
        ctx.fillStyle = 'rgba(245, 158, 11, 0.35)';
        ctx.beginPath(); ctx.arc(cx, cy, sz * 0.95 + 5, 0, Math.PI * 2); ctx.fill();
      }

      ctx.save();
      ctx.translate(cx, cy);
      ctx.rotate(-(c.angle_deg || 0) * Math.PI / 180);
      if (isColCat && _heatmapMode) {
        ctx.fillStyle = !c.type_id
          ? (isLight ? '#94a3b8' : '#475569')
          : (c.audit_ok === true ? '#16a34a' : (c.audit_ok === false ? '#dc2626' : '#f59e0b'));
      } else if (isColCat && c.type_color) {
        ctx.fillStyle = c.type_color;
      } else if (isSel) {
        ctx.fillStyle = '#f59e0b';
      } else if (isHov) {
        ctx.fillStyle = isLight ? '#0284c7' : '#38bdf8';
      } else {
        ctx.fillStyle = isColCat
          ? (c.is_base ? (isLight ? '#1e293b' : '#e2e8f0') : (isLight ? '#94a3b8' : '#475569'))
          : (isLight ? '#475569' : '#64748b');
      }
      ctx.fillRect(-sz * 0.5, -sz * 0.5, sz, sz);
      ctx.strokeStyle = isSel ? '#f59e0b' : (isLight ? '#0f172a' : '#f8fafc');
      ctx.lineWidth = isSel ? 2.2 : 1;
      ctx.strokeRect(-sz * 0.5, -sz * 0.5, sz, sz);
      ctx.restore();

      if (isColCat && c.type_id) {
        const cTag = c.audit_ok === true ? `${c.type_id} ✔` : (c.audit_ok === false ? `${c.type_id} ✖` : c.type_id);
        const cCol = _heatmapMode
          ? (c.audit_ok === true ? '#16a34a' : (c.audit_ok === false ? '#dc2626' : '#d97706'))
          : c.type_color;
        _drawTag(ctx, cx, cy - sz * 0.5 - 9, cTag, cCol, isLight);
      } else if (isColCat && _cam.scale >= 22) {
        ctx.font = '10px monospace';
        ctx.fillStyle = isLight ? '#475569' : '#94a3b8';
        ctx.textAlign = 'center';
        ctx.fillText(c.label, cx, cy + sz * 0.5 + 11);
      }
    }

    // 5. کادر انتخاب Marquee (Box Select)
    if (_drag && _drag.kind === 'BOX' && _drag.moved) {
      const rx = Math.min(_drag.x0, _drag.x1), ry = Math.min(_drag.y0, _drag.y1);
      const rw = Math.abs(_drag.x1 - _drag.x0), rh = Math.abs(_drag.y1 - _drag.y0);
      ctx.save();
      ctx.fillStyle = _drag.alt ? 'rgba(239,68,68,0.16)' : 'rgba(56,189,248,0.18)';
      ctx.strokeStyle = _drag.alt ? '#ef4444' : '#0284c7';
      ctx.lineWidth = 1.5;
      ctx.setLineDash([5, 3]);
      ctx.fillRect(rx, ry, rw, rh);
      ctx.strokeRect(rx, ry, rw, rh);
      ctx.restore();
    }

    ctx.restore();
  }

  function _drawTag(ctx, x, y, text, color, isLight) {
    ctx.save();
    ctx.font = 'bold 10px monospace';
    const tw = ctx.measureText(text).width + 8;
    const th = 14;
    ctx.fillStyle = color || '#0284c7';
    ctx.beginPath();
    ctx.roundRect ? ctx.roundRect(x - tw * 0.5, y - th * 0.5, tw, th, 4) : ctx.rect(x - tw * 0.5, y - th * 0.5, tw, th);
    ctx.fill();
    ctx.fillStyle = '#ffffff';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillText(text, x, y + 0.5);
    ctx.restore();
  }

  function syncAuditStatus(typeId, auditObj) {
    if (!_data || !typeId) return;
    const t = (_data.types || []).find((x) => x.type_id === typeId);
    if (t) {
      t.audit_summary = auditObj ? { ...auditObj } : {};
    }
    const okVal = (auditObj && auditObj.checked_count) ? Boolean(auditObj.is_ok) : null;
    for (const c of (_data.columns || [])) {
      if (c.type_id === typeId) c.audit_ok = okVal;
    }
    for (const b of (_data.beams || [])) {
      if (b.type_id === typeId) b.audit_ok = okVal;
    }
    for (const br of (_data.braces || [])) {
      if (br.type_id === typeId) br.audit_ok = okVal;
    }
    _renderTypesList();
    drawPlan();
    // همگام‌سازی برچسب بالای ادیتور فعال بدون بازنویسی جدول نتیجه
    const slot = $('ctSpecEditorSlot');
    if (slot && auditObj && auditObj.checked_count) {
      const hdrPill = slot.querySelector('.pill');
      if (hdrPill) {
        hdrPill.className = 'pill ' + (auditObj.is_ok ? 'ok' : 'bad');
        hdrPill.textContent = `${auditObj.is_ok ? '✔ OK' : '✖ NG'} | Max D/C=${auditObj.max_dcr} (${auditObj.ok_count}/${auditObj.checked_count})`;
      }
    }
  }

  function closeBatchPanel() {
    const p = $('ctBatchReportPanel');
    if (p) p.style.display = 'none';
  }

  async function jumpToType(catId, typeId) {
    if (catId && catId !== _cat) {
      _cat = catId;
      _activeTypeId = typeId || '';
      _editingOldTypeId = typeId || '';
      _selected.clear();
      _renderCatTabs();
      await reloadPlan(true);
    }
    if (typeId) {
      selectType(typeId, true);
    }
  }

  async function checkAllTypes(catFilter = 'ALL') {
    if (!_data) { _toast('ابتدا در منوی ۱ مدل ETABS یا Snapshot را بارگذاری کنید.', 'warn'); return; }
    const r = await _call('ct_check_all_types', [catFilter], 'در حال کنترل یکجای تمام تیپ‌های دستی تحت نیروهای ETABS...');
    if (!r) return;
    const panel = $('ctBatchReportPanel');
    if (panel) {
      const okAll = Boolean(r.all_ok);
      const rows = (r.type_rows || []).map((row) => {
        const stCls = row.status === 'OK' ? 'ok' : (row.status === 'SKIPPED' ? 'info' : 'bad');
        const modeTxt = row.mode === 'AS_SPECIFIED' ? '🔒 مصوب' : '🔍 کنترل';
        return `<tr>
          <td><strong class="ltr">${row.type_id}</strong></td>
          <td>${row.category_fa}</td>
          <td class="ltr">${row.sub_type}</td>
          <td>${modeTxt}</td>
          <td class="ltr">${row.checked_count ? `${row.ok_count}/${row.checked_count}` : row.member_count}</td>
          <td class="ltr"><strong>${row.checked_count ? Number(row.max_dcr || 0).toFixed(3) : '-'}</strong></td>
          <td><span class="pill ${stCls}">${row.status}</span></td>
          <td class="ltr" style="font-size:10.5px;">${Number(row.unit_weight_kg || 0).toFixed(1)} / <b>${Number(row.total_weight_kg || 0).toFixed(0)}</b></td>
          <td style="font-size:10.5px;">${row.governing_check || '-'}</td>
          <td style="white-space:nowrap;">
            ${(row.status === 'NG' && row.mode !== 'AS_SPECIFIED') ? `<button class="btn btn-sm btn-warn" onclick="CustomTypesUI.autoFixType('${row.type_id}')" title="اصلاح حداقلی پارامتر بحرانی">⚡ اصلاح</button>` : ''}
            <button class="btn btn-sm btn-outline" onclick="CustomTypesUI.jumpToType('${row.category}','${row.type_id}')">🎯</button>
          </td>
        </tr>`;
      }).join('');
      const gKg = Number(r.grand_total_weight_kg || 0);
      panel.style.display = 'block';
      panel.innerHTML = `
        <div class="ct-batch-head">
          <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
            <strong style="color:${okAll ? '#16a34a' : '#d97706'};font-size:12.5px;">${okAll ? '✔ ممیزی کل تیپ‌های دستی قبول شد' : '⚠ نتیجه ممیزی یکجای کل تیپ‌های دستی'}</strong>
            <span class="pill info">کل: ${r.total_types} تیپ</span>
            <span class="pill ok">قبول: ${r.ok_types}</span>
            ${r.ng_types > 0 ? `<span class="pill bad">نیاز به اصلاح: ${r.ng_types}</span>` : ''}
            ${r.error_types > 0 ? `<span class="pill bad">خطا: ${r.error_types}</span>` : ''}
            ${r.skipped_types > 0 ? `<span class="pill warn">بدون عضو: ${r.skipped_types}</span>` : ''}
            <span class="pill info ltr">⚖️ وزن کل: ${gKg >= 1000 ? (gKg / 1000).toFixed(2) + ' تن' : gKg.toFixed(0) + ' kg'}</span>
            <span class="pill ${r.overall_max_dcr <= 1.001 ? 'ok' : 'bad'} ltr">Max D/C = ${Number(r.overall_max_dcr || 0).toFixed(3)}</span>
          </div>
          <div style="display:flex;gap:5px;">
            ${r.ng_types > 0 ? `<button class="btn btn-sm btn-warn" onclick="CustomTypesUI.autoFixAllNG('ALL')">⚡ Auto-Fix همه NGها</button>` : ''}
            <button class="btn btn-sm btn-outline" onclick="CustomTypesUI.closeBatchPanel()">✕ بستن</button>
          </div>
        </div>
        <div style="max-height:220px;overflow:auto;border:1px solid var(--border);border-radius:6px;">
          <table style="width:100%;font-size:11px;border-collapse:collapse;">
            <thead><tr><th>کد تیپ</th><th>خانواده</th><th>زیرتیپ</th><th>حالت</th><th>قبول/کل</th><th>D/C</th><th>وضعیت</th><th>وزن واحد/کل (kg)</th><th>کنترل حاکم</th><th>عملیات</th></tr></thead>
            <tbody>${rows || '<tr><td colspan="10" style="text-align:center;color:var(--muted);padding:10px;">هنوز تیپی تعریف نشده است.</td></tr>'}</tbody>
          </table>
        </div>`;
    }
    await reloadPlan(false);
    _toast(
      `${r.all_ok ? '✔' : '⚠'} کنترل یکجا کامل شد: ${r.ok_types}/${r.checked_types} تیپ قبول | Max D/C = ${Number(r.overall_max_dcr || 0).toFixed(3)}`,
      r.all_ok ? 'ok' : 'warn'
    );
  }

  async function applyAllCategoriesToProject() {
    if (!_data) { _toast('ابتدا در منوی ۱ مدل ETABS یا Snapshot را بارگذاری کنید.', 'warn'); return; }
    const r = await _call('ct_apply_all_to_project', [], 'در حال اعمال یکجای کل ۷ خانواده تیپ دستی روی پروژه (DXF، Word و Tekla)...');
    if (!r) return;
    const panel = $('ctBatchReportPanel');
    if (panel) {
      const rows = (r.categories || []).map((c) => {
        const cls = c.status === 'APPLIED' ? 'ok' : (c.status === 'ERROR' ? 'bad' : 'info');
        const stFa = c.status === 'APPLIED' ? '✔ اعمال شد' : (c.status === 'ERROR' ? '✖ خطا' : '— بدون تیپ');
        return `<tr>
          <td><strong>${c.title_fa}</strong></td>
          <td><span class="pill ${cls}">${stFa}</span></td>
          <td class="ltr">${c.applied_types}</td>
          <td class="ltr">${c.applied_members}</td>
          <td style="font-size:10.5px;">${c.message}</td>
        </tr>`;
      }).join('');
      panel.style.display = 'block';
      panel.innerHTML = `
        <div class="ct-batch-head">
          <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
            <strong style="color:#16a34a;font-size:12.5px;">🚀 اعمال یکجای تیپ‌های دستی روی پروژه تکمیل شد</strong>
            <span class="pill ok">${r.applied_categories} خانواده فعال</span>
            <span class="pill info">${r.applied_types_total} تیپ (${r.applied_members_total} عضو/گره)</span>
            ${r.error_categories > 0 ? `<span class="pill bad">${r.error_categories} خطا</span>` : ''}
          </div>
          <button class="btn btn-sm btn-outline" onclick="CustomTypesUI.closeBatchPanel()">✕ بستن</button>
        </div>
        <div style="max-height:200px;overflow:auto;border:1px solid var(--border);border-radius:6px;">
          <table style="width:100%;font-size:11px;border-collapse:collapse;">
            <thead><tr><th>خانواده اتصال</th><th>وضعیت</th><th>تعداد تیپ</th><th>تعداد عضو/گره</th><th>نتیجه</th></tr></thead>
            <tbody>${rows}</tbody>
          </table>
        </div>`;
    }
    await reloadPlan(false);
    _toast(`🚀 ${r.applied_categories} خانواده (${r.applied_types_total} تیپ / ${r.applied_members_total} عضو) روی پروژه اعمال شد — خروجی DXF، Word و Tekla آماده است!`);
  }

  async function exportAuditWord() {
    const r = await _call('ct_export_audit_word_dialog', [], 'در حال تولید دفترچه ممیزی Word کل تیپ‌های دستی...');
    if (!r || r.cancelled) return;
    _toast('📄 دفترچه ممیزی Word ذخیره شد: ' + r.path);
  }

  async function exportAuditExcel() {
    const r = await _call('ct_export_audit_excel_dialog', [], 'در حال تولید گزارش اکسل ممیزی کل تیپ‌های دستی...');
    if (!r || r.cancelled) return;
    _toast('📊 گزارش ممیزی Excel ذخیره شد: ' + r.path);
  }

  function editTypeMeta(typeId) {
    selectType(typeId, false);
    toggleTypeFormPanel(true);
    if ($('ctFormTypeId')) $('ctFormTypeId').focus();
  }

  async function duplicateType(typeId) {
    await _pushUndo();
    const r = await _call('ct_duplicate_type', [typeId, ''], 'در حال کپی‌کردن تیپ...');
    if (!r) return;
    _activeTypeId = r.type_id;
    _editingOldTypeId = r.type_id;
    _toast(`📄 تیپ جدید «${r.type_id}» از روی «${typeId}» ساخته شد.`);
    await reloadPlan(false);
  }

  function togglePaintMode() {
    _paintMode = !_paintMode;
    const btn = $('ctPaintModeBtn');
    const wrap = document.querySelector('.ct-canvas-wrap');
    if (btn) {
      btn.className = 'btn btn-sm ' + (_paintMode ? 'btn-success' : 'btn-outline');
      btn.textContent = _paintMode ? '🖌️ قلم‌مو: روشن (کلیک=انتساب)' : '🖌️ قلم‌مو: خاموش';
    }
    if (wrap) wrap.classList.toggle('paint-active', _paintMode);
    if (_paintMode) {
      _toast(_activeTypeId
        ? `🖌️ حالت قلم‌مو روی تیپ «${_activeTypeId}» روشن شد (کلیک/کادر = انتساب | Alt+کلیک = لغو).`
        : '🖌️ حالت قلم‌مو روشن شد — یک تیپ را انتخاب کنید.', 'ok');
    }
  }

  function toggleHeatmapMode() {
    _heatmapMode = !_heatmapMode;
    const btn = $('ctHeatmapBtn');
    if (btn) {
      btn.className = 'btn btn-sm ' + (_heatmapMode ? 'btn-warn' : 'btn-outline');
      btn.textContent = _heatmapMode ? '🌡️ نمایش: وضعیت OK/NG' : '🌡️ نمایش: رنگ تیپ';
    }
    drawPlan();
  }

  function searchAndFocusMember() {
    if (!_data) return;
    const inp = $('ctSearchMemberInput');
    const q = (inp ? inp.value : '').trim().toUpperCase();
    if (!q) return;
    const ekS = (_data.category_meta && _data.category_meta.entity_kind) || 'COLUMN';
    const isColCat = (ekS === 'COLUMN');
    const list = isColCat ? (_data.columns || []) : (ekS === 'BRACE' ? (_data.braces || []) : (_data.beams || []));
    const found = list.find((o) => String(o.label || '').toUpperCase() === q || String(o.id || '').toUpperCase() === q)
      || list.find((o) => String(o.label || '').toUpperCase().includes(q) || String(o.id || '').toUpperCase().includes(q));
    if (!found) {
      _toast(`عضو «${q}» در طبقه فعلی (${_story}) یافت نشد.`, 'warn');
      return;
    }
    _selected.clear();
    _selected.add(found.id);
    const tx = isColCat ? found.x : 0.5 * (found.x1 + found.x2);
    const ty = isColCat ? found.y : 0.5 * (found.y1 + found.y2);
    _cam.cx = tx;
    _cam.cy = ty;
    _cam.scale = Math.max(_cam.scale, 55);
    _updateStatsBadges();
    drawPlan();
    _toast(`🔎 عضو «${found.label}» (${found.section}) پیدا و انتخاب شد.`);
  }

  function toggleCopyStoryPanel(forceOpen) {
    const p = $('ctCopyStoryPanel');
    if (!p || !_data) return;
    const open = (typeof forceOpen === 'boolean') ? forceOpen : (p.style.display === 'none');
    if (!open) { p.style.display = 'none'; return; }
    const others = (_data.stories || []).filter((s) => s !== _story);
    if (!others.length) {
      _toast('طبقه دیگری در مدل برای کپی کردن وجود ندارد.', 'warn');
      return;
    }
    p.style.display = 'block';
    p.innerHTML = `
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;flex-wrap:wrap;gap:6px;">
        <strong style="font-size:11.5px;color:var(--accent);">📋 کپی تیپ‌بندی طبقه «<span class="ltr">${_story}</span>» به طبقات مقصد (بر اساس مختصات X,Y):</strong>
        <div style="display:flex;gap:4px;">
          <button class="btn btn-sm btn-outline" onclick="CustomTypesUI.selectCopyStories('ALL')">همه</button>
          <button class="btn btn-sm btn-outline" onclick="CustomTypesUI.selectCopyStories('NONE')">هیچ‌کدام</button>
          <button class="btn btn-sm btn-outline" onclick="CustomTypesUI.toggleCopyStoryPanel(false)">✕</button>
        </div>
      </div>
      <div class="ct-copy-story-grid">
        ${others.map((s) => `<label class="chk" style="font-size:11px;"><input type="checkbox" class="ct-cp-st" value="${s}"/> <span class="ltr">${s}</span></label>`).join('')}
      </div>
      <div style="display:flex;justify-content:space-between;align-items:center;margin-top:7px;flex-wrap:wrap;gap:6px;">
        <label class="chk" style="font-size:11px;"><input type="checkbox" id="ctCopyOverwrite" checked/> بازنویسی تیپ قبلی در طبقات مقصد</label>
        <button class="btn btn-sm btn-success" onclick="CustomTypesUI.runCopyStory()">✔ اجرای کپی به طبقات انتخابی</button>
      </div>`;
  }

  function selectCopyStories(mode) {
    document.querySelectorAll('.ct-cp-st').forEach((cb) => { cb.checked = (mode === 'ALL'); });
  }

  async function runCopyStory() {
    const targets = [...document.querySelectorAll('.ct-cp-st:checked')].map((cb) => cb.value);
    if (!targets.length) {
      _toast('حداقل یک طبقه مقصد را تیک بزنید.', 'warn');
      return;
    }
    const ov = $('ctCopyOverwrite') ? $('ctCopyOverwrite').checked : true;
    await _pushUndo();
    const r = await _call('ct_copy_story_assignments', [_cat, _story, targets, ov], `در حال کپی تیپ‌بندی طبقه ${_story} به ${targets.length} طبقه...`);
    if (!r) return;
    toggleCopyStoryPanel(false);
    _toast(`📋 تیپ‌بندی طبقه «${r.source_story}» به ${r.target_stories.length} طبقه کپی شد (${r.total_matched} عضو تطبیق یافت).`);
    await reloadPlan(false);
  }

  async function importFromAutoDesign() {
    if (!_data) { _toast('ابتدا در منوی ۱ مدل ETABS یا Snapshot را بارگذاری کنید.', 'warn'); return; }
    await _pushUndo();
    const r = await _call('ct_import_from_auto_design', [_cat, false], 'در حال ایمپورت تیپ‌ها از طراحی خودکار...');
    if (!r) return;
    _toast(`📥 ${r.imported_count} تیپ از طراحی خودکار وارد پلان شد. اکنون می‌توانید روی پلان ویرایش یا قفل کنید.`);
    await reloadPlan(false);
  }

  function _syncBeamAuxBar() {
    const bar = $('ctBeamAuxBar');
    if (!bar || !_data) return;
    const ek = (_data.category_meta && _data.category_meta.entity_kind) || 'COLUMN';
    const showAux = (ek === 'BEAM' || ek === 'BRACE');
    bar.style.display = showAux ? 'flex' : 'none';
    if (!showAux) return;
    const t = (_data.types || []).find((x) => x.type_id === _activeTypeId);
    const sp = (t && t.spec) ? t.spec : {};
    if ($('ctAuxFlyBrace')) $('ctAuxFlyBrace').checked = (sp.enable_fly_brace !== false);
    if ($('ctAuxWebStiff')) $('ctAuxWebStiff').checked = (sp.enable_web_stiffener !== false);
  }

  async function saveBeamAuxToggles() {
    if (!_activeTypeId) {
      _toast('ابتدا یک تیپ را انتخاب کنید.', 'warn');
      return;
    }
    const fb = $('ctAuxFlyBrace') ? !!$('ctAuxFlyBrace').checked : true;
    const ws = $('ctAuxWebStiff') ? !!$('ctAuxWebStiff').checked : true;
    const r = await _call('ct_set_beam_aux_toggles', [_activeTypeId, fb, ws], '');
    if (r) {
      const t = (_data && _data.types || []).find((x) => x.type_id === _activeTypeId);
      if (t) {
        t.spec = { ...(t.spec || {}), enable_fly_brace: fb, enable_web_stiffener: ws };
      }
      _toast(`✔ تنظیمات تکمیلی تیپ «${_activeTypeId}» ثبت شد (Fly-Brace: ${fb ? 'فعال' : 'خاموش'} | سخت‌کننده جان: ${ws ? 'فعال' : 'خاموش'}).`);
    }
  }

  async function exportCurrentCategoryDXF() {
    if (!_data) { _toast('ابتدا در منوی ۱ مدل ETABS یا Snapshot را بارگذاری کنید.', 'warn'); return; }
    const catLbl = (_data.category_meta && _data.category_meta.title_fa) || _cat;
    const r = await _call('ct_export_category_dxf_dialog', [_cat], `در حال اعمال و تولید مستقیم نقشه AutoCAD DXF خانواده ${catLbl}...`);
    if (!r || r.cancelled) return;
    _toast(`📐 نقشه DXF خانواده ${catLbl} ذخیره شد (${r.sheets || '-'} شیت): ${r.path}`);
  }

  function openTeklaPanel() {
    const btn = document.querySelector('.nav-btn[data-page="tekla"]') || document.querySelector('.cad-tree-btn[data-page="tekla"]');
    if (btn) btn.click();
    else _toast('از نوار ابزار بالا منوی Tekla Structures را باز کنید.', 'info');
  }

  async function autoFixType(typeId) {
    if (!_data || !typeId) return;
    await _pushUndo();
    const r = await _call('ct_autofix_type', [typeId], `⚡ در حال اصلاح حداقلی پارامتر بحرانی تیپ ${typeId}...`);
    if (!r) return;
    const wd = r.weight_delta || {};
    const panel = $('ctBatchReportPanel');
    if (panel) {
      const chHtml = (r.changes || []).length
        ? (r.changes || []).map((c) => `<span class="pill info" style="font-size:10.5px;">${c}</span>`).join(' ')
        : '<span style="color:var(--muted);">تغییری اعمال نشد</span>';
      panel.style.display = 'block';
      panel.innerHTML = `
        <div class="ct-batch-head">
          <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
            <strong style="color:${r.fixed ? '#16a34a' : '#d97706'};font-size:12.5px;">⚡ نتیجه Auto-Fix تیپ <span class="ltr">${r.type_id}</span></strong>
            <span class="pill ${r.fixed ? 'ok' : 'warn'} ltr">D/C: ${Number(r.before_dcr || 0).toFixed(3)} → ${Number(r.after_dcr || 0).toFixed(3)}</span>
            <span class="pill info ltr">⚖️ Δوزن واحد: ${Number(wd.delta_unit_kg || 0) >= 0 ? '+' : ''}${wd.delta_unit_kg || 0} kg | Δکل: ${Number(wd.delta_total_kg || 0) >= 0 ? '+' : ''}${wd.delta_total_kg || 0} kg (${Number(wd.delta_pct || 0) >= 0 ? '+' : ''}${wd.delta_pct || 0}%)</span>
          </div>
          <button class="btn btn-sm btn-outline" onclick="CustomTypesUI.closeBatchPanel()">✕ بستن</button>
        </div>
        <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;padding:6px 4px;font-size:11px;">
          <strong>پارامترهای اصلاح‌شده (سایر ابعاد مصوب دست‌نخورده ماندند):</strong> ${chHtml}
        </div>`;
    }
    _toast(r.message || `⚡ اصلاح تیپ «${typeId}» انجام شد.`, r.fixed ? 'ok' : 'warn');
    await reloadPlan(false);
  }

  async function autoFixAllNG(catFilter = 'ALL') {
    if (!_data) { _toast('ابتدا در منوی ۱ مدل ETABS یا Snapshot را بارگذاری کنید.', 'warn'); return; }
    await _pushUndo();
    const r = await _call('ct_autofix_all_ng', [catFilter], '⚡ در حال اصلاح حداقلی تمام تیپ‌های NG و مقایسه اقتصادی وزن...');
    if (!r) return;
    const panel = $('ctBatchReportPanel');
    if (panel) {
      const rows = (r.items || []).map((it) => {
        const wd = it.weight_delta || {};
        const stCls = (it.status === 'FIXED' || it.status === 'ALREADY_OK') ? 'ok' : (it.status === 'IMPROVED' ? 'warn' : 'bad');
        return `<tr>
          <td><strong class="ltr">${it.type_id}</strong></td>
          <td>${it.category_fa || it.category}</td>
          <td class="ltr">${Number(it.before_dcr || 0).toFixed(3)} → <b>${Number(it.after_dcr || 0).toFixed(3)}</b></td>
          <td class="ltr">${Number(wd.delta_total_kg || 0) >= 0 ? '+' : ''}${wd.delta_total_kg || 0} kg (${Number(wd.delta_pct || 0) >= 0 ? '+' : ''}${wd.delta_pct || 0}%)</td>
          <td><span class="pill ${stCls}">${it.status}</span></td>
          <td style="font-size:10.5px;">${(it.changes || []).join(' | ') || 'بدون تغییر'}</td>
        </tr>`;
      }).join('');
      panel.style.display = 'block';
      panel.innerHTML = `
        <div class="ct-batch-head">
          <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
            <strong style="color:#16a34a;font-size:12.5px;">⚡ گزارش اصلاح حداقلی NG و مقایسه اقتصادی وزن</strong>
            <span class="pill ok">اصلاح و قبول: ${r.fixed_count}</span>
            ${r.improved_count > 0 ? `<span class="pill warn">بهبودیافته: ${r.improved_count}</span>` : ''}
            <span class="pill info">قبلاً OK: ${r.already_ok_count}</span>
            <span class="pill info ltr">⚖️ وزن: ${r.total_weight_before_kg} → ${r.total_weight_after_kg} kg (${r.total_weight_delta_kg >= 0 ? '+' : ''}${r.total_weight_delta_kg} kg / ${r.total_weight_delta_pct >= 0 ? '+' : ''}${r.total_weight_delta_pct}%)</span>
          </div>
          <button class="btn btn-sm btn-outline" onclick="CustomTypesUI.closeBatchPanel()">✕ بستن</button>
        </div>
        <div style="max-height:220px;overflow:auto;border:1px solid var(--border);border-radius:6px;">
          <table style="width:100%;font-size:11px;border-collapse:collapse;">
            <thead><tr><th>کد تیپ</th><th>خانواده</th><th>تغییر D/C</th><th>Δ وزن کل</th><th>وضعیت</th><th>پارامترهای اصلاح‌شده</th></tr></thead>
            <tbody>${rows || '<tr><td colspan="6" style="text-align:center;color:var(--muted);padding:10px;">تیپ NG در حالت CHECK یافت نشد.</td></tr>'}</tbody>
          </table>
        </div>`;
    }
    _toast(`⚡ Auto-Fix کامل شد: ${r.fixed_count} تیپ قبول شد | Δوزن کل: ${r.total_weight_delta_kg >= 0 ? '+' : ''}${r.total_weight_delta_kg} kg`, r.fixed_count > 0 ? 'ok' : 'info');
    await reloadPlan(false);
  }

  return {
    onPageOpen, selectCategory, reloadPlan, onStoryChange,
    prepareNewType, selectType, saveTypeForm, toggleTypeMode, deleteType,
    assignSelectedToActive, unassignSelected, clearSelection, applyFilterSelect,
    saveJsonDialog, loadJsonDialog, fitPlan, drawPlan, syncAuditStatus,
    checkAllTypes, applyAllCategoriesToProject, exportAuditWord, exportAuditExcel,
    exportCurrentCategoryDXF, saveBeamAuxToggles,
    autoFixType, autoFixAllNG,
    jumpToType, closeBatchPanel,
    toggleTypeFormPanel, editTypeMeta, duplicateType, undoLastAction,
    togglePaintMode, toggleHeatmapMode, searchAndFocusMember,
    toggleCopyStoryPanel, selectCopyStories, runCopyStory,
    importFromAutoDesign, openTeklaPanel,
    registerSpecRenderer,
  };
})();
