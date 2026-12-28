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
    const isCol = d.category_meta && d.category_meta.entity_kind === 'COLUMN';
    const secSel = $('ctFilterSection');
    if (secSel) {
      const prevSec = secSel.value || 'ALL';
      const secs = d.sections_all || [];
      secSel.innerHTML = '<option value="ALL">همه مقاطع</option>' +
        secs.map((s) => `<option value="${s}">${s}</option>`).join('');
      if ([...secSel.options].some((o) => o.value === prevSec)) secSel.value = prevSec;
    }
    if ($('ctFilterPinWrap')) $('ctFilterPinWrap').style.display = isCol ? 'none' : '';
    if ($('ctFilterBaseWrap')) $('ctFilterBaseWrap').style.display = isCol ? '' : 'none';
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

  function prepareNewType(focusInput = true) {
    _editingOldTypeId = '';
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
    const r = await _call('ct_delete_type', [typeId], 'در حال حذف تیپ...');
    if (!r) return;
    if (_activeTypeId === typeId) _activeTypeId = '';
    if (_editingOldTypeId === typeId) _editingOldTypeId = '';
    _toast(`تیپ «${typeId}» حذف شد.`, 'warn');
    await reloadPlan(false);
  }

  async function assignSelectedToActive() {
    if (!_data) return;
    if (!_selected.size) {
      _toast('ابتدا یک یا چند عضو را روی پلان (با کلیک، کادر کشیدن یا فیلتر) انتخاب کنید.', 'warn');
      return;
    }
    if (!_activeTypeId) {
      // ساخت خودکار تیپ از فرم فعلی
      await saveTypeForm();
      if (!_activeTypeId) return;
    }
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
    host.innerHTML = list.map((t) => {
      const active = (t.type_id === _activeTypeId);
      const isLock = (t.mode === 'AS_SPECIFIED');
      const specKeys = Object.keys(t.spec || {}).length;
      return `<div class="ct-type-item ${active ? 'active' : ''}" onclick="CustomTypesUI.selectType('${t.type_id}', false)">
        <div style="display:flex;align-items:center;justify-content:space-between;gap:6px;">
          <div style="display:flex;align-items:center;gap:6px;">
            <span class="ct-swatch" style="background:${t.color};"></span>
            <strong class="ltr" style="font-size:12.5px;">${t.type_id}</strong>
            <span style="font-size:10.5px;color:var(--muted);">${t.sub_type}</span>
          </div>
          <span class="pill info">${t.member_count || 0} عضو</span>
        </div>
        <div style="display:flex;align-items:center;justify-content:space-between;gap:5px;margin-top:5px;flex-wrap:wrap;">
          <button class="btn btn-sm ${isLock ? 'btn-warn' : 'btn-outline'}" onclick="event.stopPropagation();CustomTypesUI.toggleTypeMode('${t.type_id}')" title="تغییر بین حالت کنترل ناظر (CHECK) و قفل ابعاد مصوب (AS_SPECIFIED)">
            ${isLock ? '🔒 مصوب CAD/Tekla' : '🔍 کنترل ETABS'}
          </button>
          <div style="display:flex;gap:4px;">
            <button class="btn btn-sm btn-outline" onclick="event.stopPropagation();CustomTypesUI.selectType('${t.type_id}', true)" title="انتخاب اعضای این تیپ روی پلان">🎯</button>
            <button class="btn btn-sm btn-outline" onclick="event.stopPropagation();CustomTypesUI.deleteType('${t.type_id}')" title="حذف تیپ">🗑</button>
          </div>
        </div>
        ${specKeys > 0 ? `<div style="font-size:10.5px;color:var(--muted);margin-top:3px;">پارامترهای فنی ثبت‌شده: ${specKeys} فیلد</div>` : ''}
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
    const isCol = _data.category_meta && _data.category_meta.entity_kind === 'COLUMN';
    if (isCol) {
      let best = null, bestD = 16;
      for (const c of (_data.columns || [])) {
        const [cx, cy] = _worldToScreen(c.x, c.y, w, h);
        const d = Math.hypot(sx - cx, sy - cy);
        if (d < bestD) { bestD = d; best = { kind: 'COLUMN', obj: c }; }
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
    const isCol = _data.category_meta && _data.category_meta.entity_kind === 'COLUMN';
    const hits = [];
    if (isCol) {
      for (const c of (_data.columns || [])) {
        const [cx, cy] = _worldToScreen(c.x, c.y, w, h);
        if (cx >= loX && cx <= hiX && cy >= loY && cy <= hiY) hits.push(c.id);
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
              : (o.is_steel === false
                  ? `تیر ${o.label} (${o.id}) | مقطع: ${o.section} | ⚠ بتنی/غیرفولادی (غیرقابل انتخاب برای اتصال فولادی)`
                  : `تیر ${o.label} (${o.id}) | مقطع: ${o.section} (${o.d_mm}×${o.bf_mm}) | ${o.pin_status} | L=${o.length_m}m | تیپ: ${o.type_id || 'تعیین‌نشده'}`);
          } else {
            tip.textContent = 'کلیک: انتخاب/لغو | درگ چپ: کادر انتخاب (Shift افزودن / Alt کم‌کردن) | درگ راست: جابه‌جایی | اسکرول: زوم';
          }
        }
        if (prevId !== newId) drawPlan();
      }
    });

    window.addEventListener('mouseup', (ev) => {
      if (!_drag || !_data) return;
      const [sx, sy, w, h] = getPos(ev);
      const d = _drag;
      _drag = null;
      if (d.kind === 'BOX') {
        if (!d.moved) {
          const hit = _hitTest(sx, sy, w, h);
          if (hit) {
            if (hit.kind === 'BEAM' && hit.obj.is_steel === false) {
              _toast(`تیر ${hit.obj.label} (${hit.obj.section}) مقطع بتنی/غیرفولادی است و در اتصال فولادی قابل انتخاب نیست.`, 'warn');
            } else {
              const id = hit.obj.id;
              if (_selected.has(id)) _selected.delete(id);
              else _selected.add(id);
            }
          }
        } else {
          const ids = _boxSelectIds(d.x0, d.y0, sx, sy, w, h);
          if (d.alt) {
            ids.forEach((id) => _selected.delete(id));
          } else {
            if (!d.shift) _selected.clear();
            ids.forEach((id) => _selected.add(id));
          }
        }
        _updateStatsBadges();
        drawPlan();
      }
    });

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

    const isColCat = _data.category_meta && _data.category_meta.entity_kind === 'COLUMN';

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

    // 2. مهاربندها (خط‌چین پس‌زمینه)
    if ((_data.braces || []).length) {
      ctx.save();
      ctx.strokeStyle = isLight ? 'rgba(148,163,184,0.55)' : 'rgba(148,163,184,0.30)';
      ctx.lineWidth = 1.2;
      ctx.setLineDash([3, 3]);
      for (const br of _data.braces) {
        const [x1, y1] = _worldToScreen(br.x1, br.y1, w, h);
        const [x2, y2] = _worldToScreen(br.x2, br.y2, w, h);
        ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); ctx.stroke();
      }
      ctx.restore();
    }

    // 3. تیرها
    for (const b of (_data.beams || [])) {
      const [x1, y1] = _worldToScreen(b.x1, b.y1, w, h);
      const [x2, y2] = _worldToScreen(b.x2, b.y2, w, h);
      const isSel = !isColCat && _selected.has(b.id);
      const isHov = _hoverObj && _hoverObj.kind === 'BEAM' && _hoverObj.obj.id === b.id;
      const isFixed = (b.pin_status || 'Fixed') === 'Fixed';

      if (isSel) {
        ctx.strokeStyle = '#f59e0b';
        ctx.lineWidth = 8;
        ctx.globalAlpha = 0.45;
        ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); ctx.stroke();
        ctx.globalAlpha = 1.0;
      }

      const isConcB = (!isColCat && b.is_steel === false);
      ctx.save();
      if (isConcB) {
        ctx.setLineDash([4, 4]);
        ctx.strokeStyle = isLight ? '#cbd5e1' : '#334155';
        ctx.lineWidth = 1.4;
      } else if (!isColCat && b.type_color) {
        ctx.strokeStyle = b.type_color;
        ctx.lineWidth = isSel || isHov ? 4.8 : 3.6;
      } else if (isSel) {
        ctx.strokeStyle = '#f59e0b';
        ctx.lineWidth = 4.2;
      } else if (isHov) {
        ctx.strokeStyle = isLight ? '#0284c7' : '#38bdf8';
        ctx.lineWidth = 3.6;
      } else {
        ctx.strokeStyle = isColCat
          ? (isLight ? '#cbd5e1' : '#334155')
          : (isFixed ? (isLight ? '#334155' : '#94a3b8') : (isLight ? '#94a3b8' : '#475569'));
        ctx.lineWidth = isColCat ? 1.5 : (isFixed ? 2.4 : 1.6);
      }
      ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); ctx.stroke();
      ctx.restore();

      // برچسب تیپ روی تیر (+ نشانگر ✔/✖ پس از کنترل)
      if (!isColCat && b.type_id) {
        const mx = 0.5 * (x1 + x2), my = 0.5 * (y1 + y2);
        const tagTxt = b.audit_ok === true ? `${b.type_id} ✔` : (b.audit_ok === false ? `${b.type_id} ✖` : b.type_id);
        _drawTag(ctx, mx, my - 6, tagTxt, b.type_color, isLight);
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
      if (isColCat && c.type_color) {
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
        _drawTag(ctx, cx, cy - sz * 0.5 - 9, cTag, c.type_color, isLight);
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

  return {
    onPageOpen, selectCategory, reloadPlan, onStoryChange,
    prepareNewType, selectType, saveTypeForm, toggleTypeMode, deleteType,
    assignSelectedToActive, unassignSelected, clearSelection, applyFilterSelect,
    saveJsonDialog, loadJsonDialog, fitPlan, drawPlan,
    registerSpecRenderer,
  };
})();
