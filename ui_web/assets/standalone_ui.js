/* ui_web/assets/standalone_ui.js — استودیوی مستقل طراحی و کنترل تکی (بدون نیاز به ETABS) — آپدیت زنده ۳بعدی + تیک طراحی ظرفیتی */
window.StandaloneUI = (() => {
  const $ = (id) => document.getElementById(id);

  let _mod = 'RIGID_MOMENT';
  let _mode = 'DESIGN'; // 'DESIGN' | 'CHECK'
  let _catalog = { beams: [], columns: [] };
  let _lastResult = null;
  let _initialized = false;
  let _liveTimer = null;
  let _reqSeq = 0;

  const MODULES = [
    { id: 'RIGID_MOMENT',    label: '۱. صلب (WFP/BFP/RBS/Tree)', hasCheck: true },
    { id: 'SIMPLE_WELDED',   label: '۲. مفصلی جوشی',             hasCheck: true },
    { id: 'SIMPLE_BOLTED',   label: '۳. مفصلی پیچی',             hasCheck: true },
    { id: 'CONTINUOUS_BEAM', label: '۴. پیوسته تیر',             hasCheck: true },
    { id: 'BASE_PLATE',      label: '۵. کف‌ستون',                hasCheck: true },
    { id: 'COLUMN_SPLICE',   label: '۶. وصله ستون',              hasCheck: true },
    { id: 'PANEL_ZONE',      label: '۷. چشمه اتصال',             hasCheck: true },
    { id: 'SCWB',            label: '۸. ستون قوی SCWB',          hasCheck: false },
    { id: 'GUSSET_PLATE',    label: '۹. گاست مهاربند',           hasCheck: true },
    { id: 'COMPOSITE_CFT',   label: '۱۰. مختلط و CFT',           hasCheck: false },
  ];

  function _getTV() {
    if (typeof ThreeViewers !== 'undefined') return ThreeViewers;
    if (window.ThreeViewers) return window.ThreeViewers;
    return null;
  }

  function _toast(msg, kind = 'ok') {
    const body = $('logBody');
    if (body) {
      const div = document.createElement('div');
      div.className = 'log-line ' + (kind === 'err' ? 'ERROR' : (kind === 'warn' ? 'WARNING' : 'INFO'));
      div.textContent = msg;
      body.appendChild(div);
      body.scrollTop = body.scrollHeight;
    }
    const box = $('toastBox');
    if (!box) return;
    box.textContent = msg;
    box.className = 'toast ' + kind;
    box.style.display = 'block';
    clearTimeout(box._tm);
    box._tm = setTimeout(() => { box.style.display = 'none'; }, 4200);
  }

  function _setBusy(busy, msg = 'آماده به کار') {
    if ($('busyIndicator')) $('busyIndicator').classList.toggle('busy', Boolean(busy));
    if ($('busyText')) $('busyText').textContent = msg;
  }

  async function _call(fn, args, msg, silent = false) {
    if (!window.pywebview || !window.pywebview.api || !window.pywebview.api[fn]) {
      if (!silent) _toast('ارتباط با هسته پایتون برقرار نیست.', 'err');
      return null;
    }
    if (!silent) _setBusy(true, msg || 'در حال محاسبه...');
    try {
      const res = await window.pywebview.api[fn](...(args || []));
      if (!res || !res.ok) {
        _toast('✖ ' + ((res && res.error) || 'خطا در محاسبه'), 'err');
        return null;
      }
      return res.data;
    } catch (e) {
      _toast('✖ خطا: ' + e, 'err');
      return null;
    } finally {
      if (!silent) _setBusy(false, 'آماده به کار');
    }
  }

  function _isLiveEnabled() {
    const el = $('stLiveUpdate');
    return el ? Boolean(el.checked) : true;
  }

  function _scheduleLiveCalc(delayMs = 180) {
    if (!_isLiveEnabled()) return;
    clearTimeout(_liveTimer);
    _liveTimer = setTimeout(() => {
      runCalc(true);
    }, delayMs);
  }

  function _bindLiveListeners() {
    const host = $('stFormHost');
    if (!host || host.dataset.liveBound === '1') return;
    host.dataset.liveBound = '1';
    host.addEventListener('input', (ev) => {
      const t = ev.target;
      if (!t || !t.tagName) return;
      if (t.tagName === 'INPUT' && t.type !== 'checkbox') {
        _scheduleLiveCalc(220);
      }
    });
    host.addEventListener('change', (ev) => {
      const t = ev.target;
      if (!t || !t.tagName) return;
      if (t.id === 'stCapDesign') _updateCapacityInputsState();
      _scheduleLiveCalc(35);
    });
  }

  async function onPageOpen(targetMod) {
    _bindLiveListeners();
    if (!_initialized) {
      _initialized = true;
      const cat = await _call('get_standalone_catalog', [], 'بارگذاری کاتالوگ مقاطع...', false);
      if (cat) _catalog = cat;
      _renderModTabs();
    }
    if (targetMod && MODULES.some((m) => m.id === targetMod)) {
      selectModule(targetMod);
    } else if (!$('stFormHost').innerHTML.trim()) {
      selectModule(_mod);
    }
  }

  function _renderModTabs() {
    const host = $('stModTabs');
    if (!host) return;
    host.innerHTML = MODULES.map((m) =>
      `<button class="subtab-btn ${m.id === _mod ? 'active' : ''}" data-stmod="${m.id}" onclick="StandaloneUI.selectModule('${m.id}')">${m.label}</button>`
    ).join('');
  }

  function setMode(m) {
    _mode = (m === 'CHECK') ? 'CHECK' : 'DESIGN';
    if ($('stBtnModeDesign')) $('stBtnModeDesign').className = 'btn ' + (_mode === 'DESIGN' ? 'btn-primary' : 'btn-outline');
    if ($('stBtnModeCheck')) $('stBtnModeCheck').className = 'btn ' + (_mode === 'CHECK' ? 'btn-warn' : 'btn-outline');
    const chkSec = $('stCheckSection');
    if (chkSec) chkSec.style.display = (_mode === 'CHECK') ? '' : 'none';
    if (_initialized) _scheduleLiveCalc(25);
  }

  function selectModule(modId) {
    _mod = modId;
    _renderModTabs();
    const meta = MODULES.find((x) => x.id === modId) || MODULES[0];
    if (!meta.hasCheck && _mode === 'CHECK') _mode = 'DESIGN';
    if ($('stBtnModeCheck')) $('stBtnModeCheck').style.display = meta.hasCheck ? '' : 'none';
    _renderFormForModule(modId);
    _updateCapacityInputsState();
    setMode(_mode);
    runCalc(false);
  }

  function _opts(list, sel) {
    return list.map(([v, t]) => `<option value="${v}" ${v === sel ? 'selected' : ''}>${t}</option>`).join('');
  }
  function _beamPicker(idPrefix, defName) {
    const list = (_catalog.beams || []).map((b) => `<option value="${b.name}" ${b.name === defName ? 'selected' : ''}>${b.name}</option>`).join('');
    return `<div class="field"><label>مقطع تیر:</label><select id="${idPrefix}Pick" style="width:118px;" onchange="StandaloneUI.applyCatalogPick('beam','${idPrefix}')">${list}<option value="__CUSTOM__">سفارشی...</option></select></div>`;
  }
  function _colPicker(idPrefix, defName) {
    const list = (_catalog.columns || []).map((c) => `<option value="${c.name}" ${c.name === defName ? 'selected' : ''}>${c.name}</option>`).join('');
    return `<div class="field"><label>مقطع ستون:</label><select id="${idPrefix}Pick" style="width:138px;" onchange="StandaloneUI.applyCatalogPick('col','${idPrefix}')">${list}<option value="__CUSTOM__">سفارشی...</option></select></div>`;
  }

  function applyCatalogPick(kind, idPrefix) {
    const sel = $(idPrefix + 'Pick');
    if (!sel || sel.value === '__CUSTOM__') return;
    const arr = (kind === 'beam') ? (_catalog.beams || []) : (_catalog.columns || []);
    const item = arr.find((x) => x.name === sel.value);
    if (!item) return;
    const set = (s, v) => { if ($(idPrefix + s)) $(idPrefix + s).value = v; };
    set('Sec', item.name); set('D', item.d_mm); set('Bf', item.bf_mm); set('Tf', item.tf_mm); set('Tw', item.tw_mm);
    if ($(idPrefix + 'Fam')) $(idPrefix + 'Fam').value = item.family;
    _scheduleLiveCalc(30);
  }

  function _fld(id, lbl, val, w = 62, step = 'any', type = 'number') {
    return `<div class="field"><label>${lbl}:</label><input type="${type}" id="${id}" value="${val}" ${type === 'number' ? `step="${step}"` : ''} class="ltr" style="width:${w}px;"/></div>`;
  }
  function _sel(id, lbl, pairs, defVal, w = 115, onch = '') {
    return `<div class="field"><label>${lbl}:</label><select id="${id}" style="width:${w}px;" ${onch ? `onchange="${onch}"` : ''}>${_opts(pairs, defVal)}</select></div>`;
  }

  function _updateCapacityInputsState() {
    const capEl = $('stCapDesign');
    if (!capEl) return;
    const isCap = Boolean(capEl.checked);
    const setDis = (id, dis, defVal) => {
      const el = $(id);
      if (!el) return;
      el.disabled = dis;
      el.style.opacity = dis ? '0.48' : '1';
      if (!dis && defVal !== undefined && (!parseFloat(el.value) || parseFloat(el.value) <= 0)) {
        el.value = defVal;
      }
    };
    if (_mod === 'RIGID_MOMENT') {
      setDis('stDirMu', isCap, 220);
      setDis('stDirVu', isCap, 140);
    } else if (_mod === 'PANEL_ZONE') {
      setDis('stPzMf', isCap, 260);
    } else if (_mod === 'GUSSET_PLATE') {
      setDis('stGusTu', isCap, 850);
      setDis('stGusCu', isCap, 650);
    }
  }

  function onBrSysChange() {
    const sys = $('stBrSys') ? $('stBrSys').value : 'SCBF';
    const capEl = $('stCapDesign');
    if (capEl) capEl.checked = (sys === 'SCBF' || sys === 'EBF');
    onCapDesignChange();
    _scheduleLiveCalc(30);
  }

  function onRigidTypeChange() {
    const ct = $('stRigType') ? $('stRigType').value : 'WFP';
    ['WFP', 'BFP', 'RBS', 'TREE_SPLICE'].forEach((k) => {
      const el = $('stChk_' + k);
      if (el) el.style.display = (k === ct) ? 'flex' : 'none';
    });
    _scheduleLiveCalc(30);
  }

  function onCompSubChange() {
    const k = $('stCompSub') ? $('stCompSub').value : 'COMPOSITE_BEAM';
    if ($('stCompBeamBox')) $('stCompBeamBox').style.display = (k === 'COMPOSITE_BEAM') ? 'flex' : 'none';
    if ($('stCompCftBox')) $('stCompCftBox').style.display = (k === 'CFT_COLUMN') ? 'flex' : 'none';
    _scheduleLiveCalc(30);
  }

  function _renderFormForModule(m) {
    const host = $('stFormHost');
    if (!host) return;
    const steelOpts = [['ST37', 'ST37 (240)'], ['ST52', 'ST52 (360)']];
    const elecOpts = [['E70', 'E70'], ['E60', 'E60'], ['E80', 'E80']];
    const boltG = [['10.9', '10.9'], ['8.8', '8.8'], ['A490', 'A490'], ['A325', 'A325']];
    const boltSz = [['M16', 'M16'], ['M20', 'M20'], ['M22', 'M22'], ['M24', 'M24'], ['M27', 'M27'], ['M30', 'M30'], ['M36', 'M36']];

    let html = '';
    if (m === 'RIGID_MOMENT') {
      html = `
        <div class="toolbar" style="flex-wrap:wrap;gap:7px;">
          ${_sel('stRigType', 'نوع اتصال', [['WFP', 'WFP (ورق روسری جوشی)'], ['BFP', 'BFP (ورق روسری پیچی)'], ['RBS', 'RBS (کاهش‌یافته)'], ['TREE_SPLICE', 'درختی (Tree Splice)']], 'WFP', 165, 'StandaloneUI.onRigidTypeChange()')}
          ${_sel('stDuc', 'شکل‌پذیری', [['SMF', 'ویژه (SMF)'], ['IMF', 'متوسط (IMF)'], ['OMF', 'معمولی (OMF)']], 'SMF', 112)}
          ${_sel('stSteel', 'فولاد', steelOpts, 'ST37', 96)}
          ${_sel('stElec', 'الکترود', elecOpts, 'E70', 68)}
          ${_sel('stBoltG', 'پیچ', boltG, '10.9', 70)}
          ${_fld('stSpan', 'دهانه خالص L(m)', 6.0, 60, '0.2')}
          ${_fld('stQu', 'بار ثقلی qu(kN/m)', 32.0, 64, '1')}
          <label class="chk" style="color:#38bdf8;font-weight:700;padding:2px 6px;border:1px solid rgba(56,189,248,0.35);border-radius:6px;background:rgba(56,189,248,0.08);"><input type="checkbox" id="stCapDesign" checked/> طراحی ظرفیتی (Mpr)</label>
          ${_fld('stDirMu', 'Mu دستی(kN·m)', 220, 68, '10')}
          ${_fld('stDirVu', 'Vu دستی(kN)', 140, 64, '10')}
        </div>
        <div class="toolbar" style="flex-wrap:wrap;gap:7px;margin-top:6px;">
          ${_beamPicker('stB', 'IPE360')}
          <input type="hidden" id="stBSec" value="IPE360"/>
          ${_fld('stBD', 'd', 360, 56)} ${_fld('stBBf', 'bf', 170, 54)} ${_fld('stBTf', 'tf', 12.7, 50, '0.1')} ${_fld('stBTw', 'tw', 8.0, 48, '0.1')}
          ${_colPicker('stC', 'BOX450x450x25')}
          <input type="hidden" id="stCSec" value="BOX450x450x25"/>
          ${_sel('stCFam', 'ستون', [['BOX', 'BOX/CFT'], ['I', 'I / H']], 'BOX', 84)}
          ${_fld('stCD', 'dc', 450, 56)} ${_fld('stCBf', 'bfc', 450, 56)} ${_fld('stCTf', 'tfc', 25, 48)} ${_fld('stCTw', 'twc', 25, 48)}
        </div>
        <div id="stCheckSection" style="display:none;margin-top:8px;padding:8px 10px;border:1px solid rgba(245,158,11,0.45);border-radius:8px;background:rgba(245,158,11,0.08);">
          <div style="font-size:11.5px;font-weight:700;color:#fbbf24;margin-bottom:6px;">🔍 ابعاد نقشه موجود برای کنترل ناظر (Check Mode — تغییر هر عدد نمای ۳بعدی و جدول را زنده آپدیت می‌کند):</div>
          <div id="stChk_WFP" class="toolbar" style="flex-wrap:wrap;gap:7px;">
            ${_fld('chkWfpTtop', 't بالا(mm)', 20, 58)} ${_fld('chkWfpB1', 'b1 بالا', 130, 58)} ${_fld('chkWfpB2', 'b2 بالا', 165, 58)}
            ${_fld('chkWfpL', 'L ورق(mm)', 320, 62)} ${_fld('chkWfpAwT', 'aw بالا', 10, 52)}
            ${_fld('chkWfpTbot', 't پایین', 20, 58)} ${_fld('chkWfpB3', 'b3 پایین', 210, 58)} ${_fld('chkWfpAwB', 'aw پایین', 10, 52)}
          </div>
          <div id="stChk_BFP" class="toolbar" style="display:none;flex-wrap:wrap;gap:7px;">
            ${_fld('chkBfpT', 't ورق(mm)', 20, 58)} ${_fld('chkBfpB', 'b ورق', 170, 58)} ${_fld('chkBfpL', 'L ورق', 380, 62)}
            ${_sel('chkBfpBolt', 'سایز پیچ', boltSz, 'M24', 72)} ${_fld('chkBfpN', 'تعداد پیچ هر بال', 8, 56, '2')}
          </div>
          <div id="stChk_RBS" class="toolbar" style="display:none;flex-wrap:wrap;gap:7px;">
            ${_fld('chkRbsA', 'a (mm)', 105, 62)} ${_fld('chkRbsB', 'b (mm)', 270, 62)} ${_fld('chkRbsC', 'c (mm)', 35, 58)}
          </div>
          <div id="stChk_TREE_SPLICE" class="toolbar" style="display:none;flex-wrap:wrap;gap:7px;">
            ${_fld('chkTrStub', 'طول دستک(mm)', 750, 68)} ${_fld('chkTrTfl', 't بیرونی(mm)', 12, 58)} ${_fld('chkTrTbot', 't داخلی(mm)', 10, 58)}
            ${_sel('chkTrBolt', 'پیچ بال', boltSz, 'M24', 72)} ${_fld('chkTrNside', 'تعداد پیچ/سمت', 6, 56, '2')}
          </div>
        </div>`;
    } else if (m === 'SIMPLE_WELDED') {
      html = `
        <div class="toolbar" style="flex-wrap:wrap;gap:7px;">
          ${_sel('stSwType', 'تیپ جوشی', [['SIMPLE_2L', 'نبشی دوبل جان (2L)'], ['SIMPLE_1L', 'نبشی تک جان (1L)'], ['SIMPLE_TEE', 'سپری جان (Tee)'], ['SIMPLE_SKEW_TEE', 'سپری مورب (Skew Tee)'], ['SIMPLE_SEAT', 'نشیمن تقویت‌نشده'], ['SIMPLE_STIFF_SEAT', 'نشیمن تقویت‌شده']], 'SIMPLE_2L', 158)}
          ${_beamPicker('stB', 'IPE240')} <input type="hidden" id="stBSec" value="IPE240"/>
          ${_fld('stBD', 'd', 240, 54)} ${_fld('stBBf', 'bf', 120, 52)} ${_fld('stBTf', 'tf', 9.8, 48, '0.1')} ${_fld('stBTw', 'tw', 6.2, 48, '0.1')}
          ${_fld('stRu', 'برش Ru(kN)', 120, 64)}
          <label class="chk" style="color:#38bdf8;font-weight:700;"><input type="checkbox" id="stCapDesign"/> ظرفیتی (حداقل ۵۰٪ جان)</label>
          ${_sel('stSupK', 'تکیه‌گاه', [['COL_FLANGE', 'بال ستون'], ['COL_BOX', 'باکس ستون'], ['BEAM_WEB', 'جان تیر اصلی'], ['COL_WEB', 'جان ستون']], 'COL_FLANGE', 108)}
          ${_fld('stSupT', 't تکیه‌گاه', 14, 52)} ${_fld('stSkew', 'زاویه°', 0, 48)}
          ${_sel('stSteel', 'فولاد', steelOpts, 'ST37', 92)} ${_sel('stElec', 'الکترود', elecOpts, 'E70', 66)}
          <label class="chk"><input type="checkbox" id="stCoped"/> برش بال بالا (Coped)</label>
        </div>
        <div id="stCheckSection" style="display:none;margin-top:8px;padding:8px 10px;border:1px solid rgba(245,158,11,0.45);border-radius:8px;background:rgba(245,158,11,0.08);">
          <div class="toolbar" style="flex-wrap:wrap;gap:8px;">
            <span style="font-size:11.5px;font-weight:700;color:#fbbf24;">🔍 کنترل ابعاد نقشه (ناظر):</span>
            ${_fld('chkSwL', 'طول L(mm)', 160, 62)} ${_fld('chkSwT', 'ضخامت t(mm)', 8, 56)}
            ${_fld('chkSwAwA', 'جوش A (awA)', 5, 52)} ${_fld('chkSwAwB', 'جوش B (awB)', 6, 52)}
          </div>
        </div>`;
    } else if (m === 'SIMPLE_BOLTED') {
      html = `
        <div class="toolbar" style="flex-wrap:wrap;gap:7px;">
          ${_sel('stSbType', 'تیپ پیچی', [['BOLT_SHEAR_TAB', 'ورق برشی تکی (Shear Tab)'], ['BOLT_2L_WB', 'نبشی دوبل جوشی-پیچی'], ['BOLT_2L_ALL', 'نبشی دوبل تمام‌پیچی'], ['BOLT_1L', 'نبشی تک پیچی'], ['BOLT_TEE', 'سپری پیچی'], ['BOLT_ENDPLATE', 'ورق انتهایی'], ['BOLT_SEAT', 'نشیمن پیچی'], ['BOLT_STIFF_SEAT', 'نشیمن تقویت‌شده'], ['BOLT_DBL_PLATE', 'دو ورق به سخت‌کننده']], 'BOLT_SHEAR_TAB', 172)}
          ${_beamPicker('stB', 'IPE270')} <input type="hidden" id="stBSec" value="IPE270"/>
          ${_fld('stBD', 'd', 270, 54)} ${_fld('stBBf', 'bf', 135, 52)} ${_fld('stBTf', 'tf', 10.2, 48, '0.1')} ${_fld('stBTw', 'tw', 6.6, 48, '0.1')}
          ${_fld('stRu', 'برش Ru(kN)', 140, 64)}
          <label class="chk" style="color:#38bdf8;font-weight:700;"><input type="checkbox" id="stCapDesign"/> ظرفیتی (حداقل ۵۰٪ جان)</label>
          ${_sel('stBoltG', 'رده پیچ', boltG, '10.9', 72)}
          ${_sel('stBoltBeh', 'عملکرد', [['BEARING_PT', 'اتکایی پیش‌تنیده'], ['SLIP_CRITICAL', 'لغزش بحرانی']], 'BEARING_PT', 124)}
          ${_sel('stSupK', 'تکیه‌گاه', [['COL_FLANGE', 'بال ستون'], ['COL_BOX', 'باکس'], ['BEAM_WEB', 'جان تیر']], 'COL_FLANGE', 96)}
          ${_sel('stSteel', 'فولاد', steelOpts, 'ST37', 92)}
        </div>
        <div id="stCheckSection" style="display:none;margin-top:8px;padding:8px 10px;border:1px solid rgba(245,158,11,0.45);border-radius:8px;background:rgba(245,158,11,0.08);">
          <div class="toolbar" style="flex-wrap:wrap;gap:8px;">
            <span style="font-size:11.5px;font-weight:700;color:#fbbf24;">🔍 کنترل ابعاد نقشه (ناظر):</span>
            ${_sel('chkSbBolt', 'پیچ', boltSz, 'M20', 72)} ${_fld('chkSbRows', 'ردیف', 3, 48)} ${_fld('chkSbCols', 'ستون', 1, 48)}
            ${_fld('chkSbT', 'ضخامت t(mm)', 10, 56)} ${_fld('chkSbL', 'ارتفاع L(mm)', 210, 62)} ${_fld('chkSbAw', 'جوش aw', 6, 52)}
          </div>
        </div>`;
    } else if (m === 'CONTINUOUS_BEAM') {
      html = `
        <div class="toolbar" style="flex-wrap:wrap;gap:7px;">
          ${_beamPicker('stM', 'PG500x220x15x10')} <input type="hidden" id="stMSec" value="PG500x220x15x10"/>
          ${_fld('stMD', 'd اصلی', 500, 56)} ${_fld('stMBf', 'bf', 220, 54)} ${_fld('stMTf', 'tf', 15, 48)} ${_fld('stMTw', 'tw', 10, 48)}
          ${_beamPicker('stB', 'IPE360')} <input type="hidden" id="stBSec" value="IPE360"/>
          ${_fld('stBD', 'd عبوری', 360, 56)} ${_fld('stBBf', 'bf', 170, 54)} ${_fld('stBTf', 'tf', 12.7, 48, '0.1')} ${_fld('stBTw', 'tw', 8.0, 48, '0.1')}
          ${_fld('stMu', 'Mu(kN·m)', 180, 66)} ${_fld('stVu', 'Vu(kN)', 140, 62)} ${_sel('stSteel', 'ورق', steelOpts, 'ST37', 92)} ${_sel('stElec', 'الکترود', elecOpts, 'E70', 66)}
        </div>
        <div id="stCheckSection" style="display:none;margin-top:8px;padding:8px 10px;border:1px solid rgba(245,158,11,0.45);border-radius:8px;background:rgba(245,158,11,0.08);">
          <div class="toolbar" style="flex-wrap:wrap;gap:8px;">
            <span style="font-size:11.5px;font-weight:700;color:#fbbf24;">🔍 کنترل ورق پیوستگی نقشه (ناظر):</span>
            ${_fld('chkCbT', 't ورق بالا', 20, 58)} ${_fld('chkCbB', 'عرض b', 150, 58)} ${_fld('chkCbL', 'امتداد L(mm)', 300, 64)} ${_fld('chkCbAw', 'جوش aw', 8, 52)}
          </div>
        </div>`;
    } else if (m === 'BASE_PLATE') {
      html = `
        <div class="toolbar" style="flex-wrap:wrap;gap:7px;">
          ${_colPicker('stC', 'CFT-60x60x2.5-C40')} <input type="hidden" id="stCSec" value="CFT-60x60x2.5-C40"/>
          ${_sel('stCFam', 'خانواده', [['BOX', 'BOX/CFT'], ['I', 'I / H']], 'BOX', 84)}
          ${_fld('stCD', 'dc', 600, 56)} ${_fld('stCBf', 'bfc', 600, 56)} ${_fld('stCTf', 'tf', 25, 48)} ${_fld('stCTw', 'tw', 25, 48)}
          ${_fld('stPu', 'Pu(+فشار/-کشش)', 4500, 74)} ${_fld('stMx', 'Mux', 950, 64)} ${_fld('stMy', 'Muy', 450, 60)} ${_fld('stVx', 'Vx', 320, 58)} ${_fld('stVy', 'Vy', 150, 54)}
          ${_fld('stFc', "f'c", 25, 48)}
          ${_sel('stBpFix', 'تکیه‌گاه', [['BIAXIAL_FIXED', 'گیردار دوطرفه'], ['FIXED', 'گیردار یک‌طرفه'], ['PINNED', 'مفصلی']], 'BIAXIAL_FIXED', 112)}
          ${_sel('stBpGrade', 'میل‌مهار', [['CK45', 'CK45'], ['S400', 'S400'], ['S340', 'S340'], ['S240', 'S240']], 'CK45', 74)}
          ${_sel('stBpCft', 'هسته CFT', [['AUTO', 'خودکار'], ['YES', 'بله'], ['NO', 'خیر']], 'AUTO', 74)}
          ${_sel('stBpStiff', 'لچکی', [['AUTO', 'خودکار'], ['ALWAYS', 'بله'], ['NEVER', 'خیر']], 'AUTO', 72)}
          ${_sel('stBpSk', 'کلید برشی', [['AUTO', 'خودکار'], ['ALWAYS', 'بله'], ['NEVER', 'خیر']], 'AUTO', 72)}
        </div>
        <div id="stCheckSection" style="display:none;margin-top:8px;padding:8px 10px;border:1px solid rgba(245,158,11,0.45);border-radius:8px;background:rgba(245,158,11,0.08);">
          <div class="toolbar" style="flex-wrap:wrap;gap:8px;">
            <span style="font-size:11.5px;font-weight:700;color:#fbbf24;">🔍 کنترل ابعاد کف‌ستون نقشه (ناظر):</span>
            ${_fld('chkBpB', 'B(mm)', 950, 62)} ${_fld('chkBpD', 'D(mm)', 950, 62)} ${_fld('chkBpTp', 'tp(mm)', 40, 56)}
            ${_fld('chkBpN', 'تعداد میل‌مهار', 16, 56, '2')} ${_fld('chkBpDb', 'قطر Ø', 30, 54)}
            ${_fld('chkBpTs', 'ts لچکی', 20, 52)} ${_fld('chkBpHs', 'hs لچکی', 350, 58)}
          </div>
        </div>`;
    } else if (m === 'COLUMN_SPLICE') {
      html = `
        <div class="toolbar" style="flex-wrap:wrap;gap:7px;">
          ${_sel('stCsMeth', 'روش وصله', [['INDIRECT_WELDED', 'پوششی جوشی'], ['INDIRECT_BOLTED', 'پوششی پیچی'], ['DIRECT_CJP', 'مستقیم CJP']], 'INDIRECT_WELDED', 124)}
          ${_sel('stCsSys', 'سیستم', [['SMF', 'SMF / C-SMF'], ['IMF', 'IMF'], ['OMF', 'OMF'], ['NON_SEISMIC', 'غیرلرزه‌ای']], 'SMF', 105)}
          ${_sel('stCFam', 'خانواده', [['BOX', 'BOX/CFT'], ['I', 'I / H']], 'BOX', 84)}
          ${_fld('stCsDB', 'd پایین', 500, 56)} ${_fld('stCsBfB', 'bf پایین', 500, 56)} ${_fld('stCsTfB', 'tf پایین', 25, 48)}
          ${_fld('stCsDT', 'd بالا', 450, 56)} ${_fld('stCsBfT', 'bf بالا', 450, 56)} ${_fld('stCsTfT', 'tf بالا', 20, 48)}
          ${_fld('stCsNu', 'Nu(kN)', 3500, 68)} ${_fld('stCsMu', 'Mu(kN·m)', 420, 62)} ${_fld('stCsVu', 'Vu(kN)', 260, 58)}
          ${_sel('stElec', 'الکترود', elecOpts, 'E70', 66)} ${_sel('stBoltG', 'پیچ', boltG, '10.9', 68)}
        </div>
        <div id="stCheckSection" style="display:none;margin-top:8px;padding:8px 10px;border:1px solid rgba(245,158,11,0.45);border-radius:8px;background:rgba(245,158,11,0.08);">
          <div class="toolbar" style="flex-wrap:wrap;gap:8px;">
            <span style="font-size:11.5px;font-weight:700;color:#fbbf24;">🔍 کنترل مشخصات وصله نقشه (ناظر):</span>
            ${_fld('chkCsFlT', 't ورق بال', 25, 56)} ${_fld('chkCsFlAw', 'aw بال', 10, 52)} ${_fld('chkCsWebT', 't ورق جان', 15, 56)}
            ${_sel('chkCsBolt', 'سایز پیچ', [['', 'خودکار'], ...boltSz], '', 76)}
          </div>
        </div>`;
    } else if (m === 'PANEL_ZONE') {
      html = `
        <div class="toolbar" style="flex-wrap:wrap;gap:7px;">
          ${_colPicker('stC', 'BOX450x450x25')} <input type="hidden" id="stCSec" value="BOX450x450x25"/>
          ${_sel('stCFam', 'ستون', [['BOX', 'BOX/CFT'], ['I', 'I / H']], 'BOX', 84)}
          ${_fld('stCD', 'dc', 450, 54)} ${_fld('stCBf', 'bfc', 450, 54)} ${_fld('stCTf', 'tfc', 25, 48)} ${_fld('stCTw', 'twc', 25, 48)}
          ${_beamPicker('stB', 'IPE400')} <input type="hidden" id="stBSec" value="IPE400"/>
          ${_fld('stBD', 'db', 400, 54)} ${_fld('stBBf', 'bfb', 180, 52)} ${_fld('stBTf', 'tfb', 13.5, 48, '0.1')} ${_fld('stBTw', 'twb', 8.6, 48, '0.1')}
          ${_fld('stPuCol', 'Pu ستون(kN)', 2800, 68)} ${_fld('stHcol', 'H ستون(m)', 3.6, 52, '0.1')}
          ${_sel('stSteel', 'فولاد', steelOpts, 'ST37', 92)}
          <label class="chk" style="color:#38bdf8;font-weight:700;"><input type="checkbox" id="stCapDesign" checked/> ظرفیتی (از Mpr تیر)</label>
          ${_fld('stPzMf', 'Mf دستی(kN·m)', 260, 64, '10')}
          <label class="chk"><input type="checkbox" id="stTwoSided" checked/> گره دوطرفه (۲ تیر)</label>
        </div>
        <div id="stCheckSection" style="display:none;margin-top:8px;padding:8px 10px;border:1px solid rgba(245,158,11,0.45);border-radius:8px;background:rgba(245,158,11,0.08);">
          <div class="toolbar" style="flex-wrap:wrap;gap:8px;">
            <span style="font-size:11.5px;font-weight:700;color:#fbbf24;">🔍 کنترل ورق‌های چشمه اتصال نقشه (ناظر):</span>
            ${_fld('chkPzCp', 't ورق پیوستگی/دیافراگم', 15, 62)} ${_fld('chkPzDp', 't ورق مضاعف هر طرف', 10, 62)}
          </div>
        </div>`;
    } else if (m === 'SCWB') {
      html = `
        <div class="toolbar" style="flex-wrap:wrap;gap:7px;">
          ${_colPicker('stC', 'BOX450x450x25')} <input type="hidden" id="stCSec" value="BOX450x450x25"/>
          ${_sel('stCFam', 'ستون', [['BOX', 'BOX/CFT'], ['I', 'I / H']], 'BOX', 84)}
          ${_fld('stCD', 'dc', 450, 54)} ${_fld('stCBf', 'bfc', 450, 54)} ${_fld('stCTf', 'tfc', 25, 48)} ${_fld('stCTw', 'twc', 25, 48)}
          ${_beamPicker('stB', 'IPE400')} <input type="hidden" id="stBSec" value="IPE400"/>
          ${_fld('stBD', 'db', 400, 54)} ${_fld('stBBf', 'bfb', 180, 52)} ${_fld('stBTf', 'tfb', 13.5, 48, '0.1')} ${_fld('stBTw', 'twb', 8.6, 48, '0.1')}
          ${_fld('stPuBot', 'Pu پایین(kN)', 2800, 68)} ${_fld('stPuTop', 'Pu بالا(kN)', 2400, 68)} ${_fld('stHcol', 'H ستون(m)', 3.6, 52, '0.1')}
          ${_fld('stSpan', 'L تیر(m)', 6.0, 52, '0.2')} ${_fld('stQu', 'qu(kN/m)', 30, 54)} ${_fld('stSh', 'sh(mm)', 300, 56)}
          ${_sel('stSteel', 'فولاد', steelOpts, 'ST37', 92)}
          <label class="chk"><input type="checkbox" id="stTwoSided" checked/> گره دوطرفه (۲ تیر)</label>
        </div>`;
    } else if (m === 'GUSSET_PLATE') {
      html = `
        <div class="toolbar" style="flex-wrap:wrap;gap:7px;">
          ${_sel('stBrSys', 'سیستم لرزه‌ای', [['SCBF', 'SCBF (ویژه)'], ['OCBF', 'OCBF (معمولی)'], ['EBF', 'EBF (واگرا)'], ['NON_SEISMIC', 'غیرلرزه‌ای']], 'SCBF', 112, 'StandaloneUI.onBrSysChange()')}
          ${_sel('stBrConnM', 'اجرا', [['WELDED', 'جوشی'], ['BOLTED', 'پیچی']], 'WELDED', 74)}
          ${_sel('stBrTopo', 'توپولوژی', [['CORNER', 'گوشه تیر-ستون'], ['CHEVRON', 'شورون ۷/۸'], ['COL_ONLY', 'فقط ستون (۱۵-۱۱۲)']], 'CORNER', 120)}
          ${_sel('stBrStyle', 'دیتیل', [['AUTO', 'استاندارد'], ['END_PLATE_16_57', 'فلنجی (۱۶-۵۷)'], ['BASE_PLATE_15_109B', 'پای ستون (۱۵-۱۰۹ب)'], ['COL_WEB_15_113', 'جان ستون (۱۵-۱۱۳)']], 'AUTO', 124)}
          ${_colPicker('stC', 'BOX200x200x10')} <input type="hidden" id="stCSec" value="BOX200x200x10"/>
          ${_sel('stCFam', 'مقطع مهاربند', [['BOX', 'BOX / 2UNP'], ['I', 'I / H']], 'BOX', 92)}
          ${_fld('stCD', 'd', 200, 52)} ${_fld('stCBf', 'bf', 200, 52)} ${_fld('stCTf', 'tf', 10, 46)} ${_fld('stCTw', 'tw', 10, 46)}
          ${_fld('stBrLen', 'L(m)', 4.5, 52, '0.2')} ${_fld('stBrTheta', 'θ(°)', 45, 48)} ${_fld('stBrLavg', 'L_avg', 250, 56)}
          ${_sel('stSteel', 'فولاد', steelOpts, 'ST37', 86)} ${_sel('stElec', 'الکترود', elecOpts, 'E70', 64)}
          ${_sel('stBrBoltG', 'پیچ', [['10.9', '10.9'], ['8.8', '8.8'], ['A325', 'A325']], '10.9', 64)}
          <label class="chk" style="color:#38bdf8;font-weight:700;"><input type="checkbox" id="stCapDesign" checked/> ظرفیت‌محور</label>
          ${_fld('stGusTu', 'Tu(kN)', 850, 58, '25')} ${_fld('stGusCu', 'Cu(kN)', 650, 58, '25')}
        </div>
        <div id="stCheckSection" style="display:none;margin-top:8px;padding:8px 10px;border:1px solid rgba(245,158,11,0.45);border-radius:8px;background:rgba(245,158,11,0.08);">
          <div class="toolbar" style="flex-wrap:wrap;gap:8px;">
            <span style="font-size:11.5px;font-weight:700;color:#fbbf24;">🔍 کنترل ورق گاست نقشه (ناظر):</span>
            ${_fld('chkGusT', 't گاست', 20, 52)} ${_fld('chkGusLw', 'L مهاربند', 380, 58)} ${_fld('chkGusAw', 'aw مهاربند', 8, 48)}
            ${_fld('chkGusLb', 'L_beam', 620, 58)} ${_fld('chkGusLc', 'L_col', 480, 56)} ${_fld('chkGusAwB', 'aw تیر', 10, 48)} ${_fld('chkGusAwC', 'aw ستون', 8, 48)}
          </div>
        </div>`;
    } else if (m === 'COMPOSITE_CFT') {
      html = `
        <div class="toolbar" style="flex-wrap:wrap;gap:7px;">
          ${_sel('stCompSub', 'عضو مختلط', [['COMPOSITE_BEAM', 'تیر مختلط سقف (+ برشگیر و Camber)'], ['CFT_COLUMN', 'ستون CFT (+ فشار هیدرواستاتیک)']], 'COMPOSITE_BEAM', 230, 'StandaloneUI.onCompSubChange()')}
          ${_fld('stFc', "f'c بتن(MPa)", 25, 56)} ${_sel('stSteel', 'فولاد', steelOpts, 'ST37', 92)}
        </div>
        <div id="stCompBeamBox" class="toolbar" style="flex-wrap:wrap;gap:7px;margin-top:6px;">
          ${_beamPicker('stB', 'IPE240')} <input type="hidden" id="stBSec" value="IPE240"/>
          ${_fld('stBD', 'd', 240, 54)} ${_fld('stBBf', 'bf', 120, 52)} ${_fld('stBTf', 'tf', 9.8, 48, '0.1')} ${_fld('stBTw', 'tw', 6.2, 48, '0.1')}
          ${_fld('stSpan', 'دهانه L(m)', 6.0, 56, '0.2')} ${_fld('stTrib', 'عرض بارگیر(m)', 2.5, 56, '0.1')}
          ${_sel('stSlabSys', 'سقف', [['COMPOSITE_DECK', 'عرشه فولادی'], ['SOLID_SLAB', 'دال توپر']], 'COMPOSITE_DECK', 110)}
          ${_fld('stTopMm', 'بتن رویه(mm)', 60, 54)} ${_fld('stSdl', 'SDL(kN/m²)', 2.0, 54, '0.2')} ${_fld('stLive', 'Live(kN/m²)', 2.5, 54, '0.2')}
        </div>
        <div id="stCompCftBox" class="toolbar" style="display:none;flex-wrap:wrap;gap:7px;margin-top:6px;">
          ${_colPicker('stC', 'CFT-60x60x2.5-C40')} <input type="hidden" id="stCSec" value="CFT-60x60x2.5-C40"/>
          ${_fld('stCD', 'h(mm)', 600, 56)} ${_fld('stCBf', 'b(mm)', 600, 56)} ${_fld('stCTf', 't(mm)', 25, 48)}
          ${_fld('stPourH', 'ارتفاع بتن‌ریزی(m)', 4.0, 62, '0.2')}
        </div>`;
    }
    host.innerHTML = html;
    if (m === 'RIGID_MOMENT') onRigidTypeChange();
    if (m === 'COMPOSITE_CFT') onCompSubChange();
  }

  function _num(id, def = 0) { const el = $(id); const v = el ? parseFloat(el.value) : NaN; return Number.isFinite(v) ? v : def; }
  function _val(id, def = '') { const el = $(id); return el ? el.value : def; }
  function _chk(id, def = false) { const el = $(id); return el ? Boolean(el.checked) : def; }

  function _collectPayload() {
    const base = {
      mode: _mode,
      capacity_design: _chk('stCapDesign', true),
      steel_grade: _val('stSteel', 'ST37'),
      plate_steel: _val('stSteel', 'ST37'),
      electrode: _val('stElec', 'E70'),
      bolt_grade: _val('stBoltG', '10.9'),
      beam_section: _val('stBSec', _val('stBPick', 'IPE360')),
      beam_d_mm: _num('stBD', 360), beam_bf_mm: _num('stBBf', 170), beam_tf_mm: _num('stBTf', 12.7), beam_tw_mm: _num('stBTw', 8.0),
      col_section: _val('stCSec', _val('stCPick', 'BOX450x450x25')),
      col_family: _val('stCFam', 'BOX'),
      col_d_mm: _num('stCD', 450), col_bf_mm: _num('stCBf', 450), col_tf_mm: _num('stCTf', 25), col_tw_mm: _num('stCTw', 25),
    };
    if (_mod === 'RIGID_MOMENT') {
      return {
        ...base, conn_type: _val('stRigType', 'WFP'), ductility: _val('stDuc', 'SMF'),
        span_m: _num('stSpan', 6.0), qu_kN_m: _num('stQu', 32.0),
        direct_Mu_kNm: _num('stDirMu', 220), direct_Vu_kN: _num('stDirVu', 140),
        chk_t_top_mm: _num('chkWfpTtop', 20), chk_b1_mm: _num('chkWfpB1', 130), chk_b2_mm: _num('chkWfpB2', 165),
        chk_L_pl_mm: _num('chkWfpL', 320), chk_aw_top_mm: _num('chkWfpAwT', 10),
        chk_t_bot_mm: _num('chkWfpTbot', 20), chk_b3_mm: _num('chkWfpB3', 210), chk_aw_bot_mm: _num('chkWfpAwB', 10),
        chk_bfp_t_mm: _num('chkBfpT', 20), chk_bfp_b_mm: _num('chkBfpB', 170), chk_bfp_L_mm: _num('chkBfpL', 380),
        chk_bfp_bolt: _val('chkBfpBolt', 'M24'), chk_bfp_nbolts: _num('chkBfpN', 8),
        chk_rbs_a_mm: _num('chkRbsA', 105), chk_rbs_b_mm: _num('chkRbsB', 270), chk_rbs_c_mm: _num('chkRbsC', 35),
        chk_tree_stub_mm: _num('chkTrStub', 750), chk_tree_tfl_mm: _num('chkTrTfl', 12), chk_tree_tbot_mm: _num('chkTrTbot', 10),
        chk_tree_bolt: _val('chkTrBolt', 'M24'), chk_tree_nside: _num('chkTrNside', 6),
      };
    }
    if (_mod === 'SIMPLE_WELDED') {
      return {
        ...base, capacity_design: _chk('stCapDesign', false),
        conn_type: _val('stSwType', 'SIMPLE_2L'), ru_kN: _num('stRu', 120),
        support_kind: _val('stSupK', 'COL_FLANGE'), support_t_mm: _num('stSupT', 14),
        skew_angle_deg: _num('stSkew', 0), is_coped_top: _chk('stCoped', false),
        chk_L_mm: _num('chkSwL', 160), chk_t_mm: _num('chkSwT', 8), chk_aw_a_mm: _num('chkSwAwA', 5), chk_aw_b_mm: _num('chkSwAwB', 6),
      };
    }
    if (_mod === 'SIMPLE_BOLTED') {
      return {
        ...base, capacity_design: _chk('stCapDesign', false),
        conn_type: _val('stSbType', 'BOLT_SHEAR_TAB'), ru_kN: _num('stRu', 140),
        bolt_behavior: _val('stBoltBeh', 'BEARING_PT'), support_kind: _val('stSupK', 'COL_FLANGE'),
        chk_bolt_name: _val('chkSbBolt', 'M20'), chk_n_rows: _num('chkSbRows', 3), chk_n_cols: _num('chkSbCols', 1),
        chk_t_mm: _num('chkSbT', 10), chk_L_mm: _num('chkSbL', 210), chk_aw_mm: _num('chkSbAw', 6),
      };
    }
    if (_mod === 'CONTINUOUS_BEAM') {
      return {
        ...base, main_section: _val('stMSec', 'PG500x220x15x10'),
        main_d_mm: _num('stMD', 500), main_bf_mm: _num('stMBf', 220), main_tf_mm: _num('stMTf', 15), main_tw_mm: _num('stMTw', 10),
        cross_section: base.beam_section, cross_d_mm: base.beam_d_mm, cross_bf_mm: base.beam_bf_mm, cross_tf_mm: base.beam_tf_mm, cross_tw_mm: base.beam_tw_mm,
        mu_kNm: _num('stMu', 180), vu_kN: _num('stVu', 140),
        chk_t_top_mm: _num('chkCbT', 20), chk_b_top_mm: _num('chkCbB', 150), chk_L_ext_mm: _num('chkCbL', 300), chk_aw_mm: _num('chkCbAw', 8),
      };
    }
    if (_mod === 'BASE_PLATE') {
      return {
        ...base, Pu_kN: _num('stPu', 4500), Mux_kNm: _num('stMx', 950), Muy_kNm: _num('stMy', 450),
        Vx_kN: _num('stVx', 320), Vy_kN: _num('stVy', 150), fc_mpa: _num('stFc', 25),
        fixity_mode: _val('stBpFix', 'BIAXIAL_FIXED'), anchor_grade: _val('stBpGrade', 'CK45'),
        override_is_cft: _val('stBpCft', 'AUTO'), stiffener_mode: _val('stBpStiff', 'AUTO'), shear_key_mode: _val('stBpSk', 'AUTO'),
        chk_B_mm: _num('chkBpB', 950), chk_D_mm: _num('chkBpD', 950), chk_tp_mm: _num('chkBpTp', 40),
        chk_n_anchors: _num('chkBpN', 16), chk_db_mm: _num('chkBpDb', 30), chk_ts_mm: _num('chkBpTs', 20), chk_hs_mm: _num('chkBpHs', 350),
      };
    }
    if (_mod === 'COLUMN_SPLICE') {
      return {
        ...base, splice_method: _val('stCsMeth', 'INDIRECT_WELDED'), seismic_system: _val('stCsSys', 'SMF'),
        bot_section: `COL-${Math.round(_num('stCsDB', 500))}x${Math.round(_num('stCsTfB', 25))}`,
        top_section: `COL-${Math.round(_num('stCsDT', 450))}x${Math.round(_num('stCsTfT', 20))}`,
        d_bot_mm: _num('stCsDB', 500), bf_bot_mm: _num('stCsBfB', 500), tf_bot_mm: _num('stCsTfB', 25), tw_bot_mm: _num('stCsTfB', 25),
        d_top_mm: _num('stCsDT', 450), bf_top_mm: _num('stCsBfT', 450), tf_top_mm: _num('stCsTfT', 20), tw_top_mm: _num('stCsTfT', 20),
        Nu_kN: _num('stCsNu', 3500), Mu_kNm: _num('stCsMu', 420), Vu_kN: _num('stCsVu', 260),
        chk_fl_t_mm: _num('chkCsFlT', 25), chk_fl_aw_mm: _num('chkCsFlAw', 10), chk_web_t_mm: _num('chkCsWebT', 15), chk_bolt_name: _val('chkCsBolt', ''),
      };
    }
    if (_mod === 'PANEL_ZONE') {
      return {
        ...base, Pu_col_kN: _num('stPuCol', 2800), col_height_m: _num('stHcol', 3.6), two_sided: _chk('stTwoSided', true),
        direct_Mf_kNm: _num('stPzMf', 260),
        chk_t_continuity_mm: _num('chkPzCp', 15), chk_t_doubler_mm: _num('chkPzDp', 10),
      };
    }
    if (_mod === 'SCWB') {
      return {
        ...base, col_bot_section: base.col_section, col_top_section: base.col_section,
        Pu_bot_kN: _num('stPuBot', 2800), Pu_top_kN: _num('stPuTop', 2400), col_height_m: _num('stHcol', 3.6),
        span_m: _num('stSpan', 6.0), qu_kN_m: _num('stQu', 30), sh_mm: _num('stSh', 300), two_sided: _chk('stTwoSided', true),
      };
    }
    if (_mod === 'GUSSET_PLATE') {
      return {
        ...base, brace_section: base.col_section, brace_family: base.col_family,
        brace_d_mm: base.col_d_mm, brace_bf_mm: base.col_bf_mm, brace_tf_mm: base.col_tf_mm, brace_tw_mm: base.col_tw_mm,
        seismic_system: _val('stBrSys', 'SCBF'), conn_method: _val('stBrConnM', 'WELDED'),
        topology_kind: _val('stBrTopo', 'CORNER'), detail_style: _val('stBrStyle', 'AUTO'),
        bolt_grade: _val('stBrBoltG', '10.9'), theta_deg: _num('stBrTheta', 45),
        brace_len_m: _num('stBrLen', 4.5), unbraced_avg_mm: _num('stBrLavg', 250),
        direct_Tu_kN: _num('stGusTu', 850), direct_Cu_kN: _num('stGusCu', 650),
        chk_t_gusset_mm: _num('chkGusT', 20), chk_l_weld_mm: _num('chkGusLw', 380), chk_aw_mm: _num('chkGusAw', 8),
        chk_l_beam_mm: _num('chkGusLb', 620), chk_l_col_mm: _num('chkGusLc', 480),
        chk_aw_beam_mm: _num('chkGusAwB', 10), chk_aw_col_mm: _num('chkGusAwC', 8),
      };
    }
    if (_mod === 'COMPOSITE_CFT') {
      return {
        ...base, sub_kind: _val('stCompSub', 'COMPOSITE_BEAM'), fc_mpa: _num('stFc', 25),
        span_m: _num('stSpan', 6.0), trib_width_m: _num('stTrib', 2.5), slab_system: _val('stSlabSys', 'COMPOSITE_DECK'),
        slab_top_mm: _num('stTopMm', 60), sdl_kn_m2: _num('stSdl', 2.0), live_kn_m2: _num('stLive', 2.5),
        pour_height_m: _num('stPourH', 4.0), col_height_m: _num('stPourH', 4.0),
      };
    }
    return base;
  }

  function _renderViewer(r) {
    const hostId = 'st3dHost';
    const v = r.viewer;
    const vd = r.viewer_data;
    const TV = _getTV();
    if (!vd) return;
    try {
      if (v === 'RIGID' && TV) {
        TV.showConnection(hostId, vd);
      } else if (v === 'SIMPLE_WELDED' && window.Simple3D) {
        Simple3D.show(hostId, vd);
      } else if (v === 'SIMPLE_BOLTED' && window.SimpleBolted3D) {
        SimpleBolted3D.show(hostId, vd);
      } else if (v === 'CONTINUOUS' && window.Continuous3D) {
        Continuous3D.show(hostId, vd);
      } else if (v === 'BASE_PLATE' && window.BasePlate3D) {
        const svg = `<svg viewBox="0 0 400 260" width="100%" height="100%" style="background:#0b1120;"><text x="200" y="130" fill="#7dd3fc" font-size="14" text-anchor="middle">Base Plate ${Math.round(vd.B_mm)}×${Math.round(vd.D_mm)}×${Math.round(vd.tp_mm)}</text></svg>`;
        BasePlate3D.show(hostId, svg, vd);
      } else if (v === 'COLUMN_SPLICE' && window.ColumnSplice3D) {
        const svg = `<svg viewBox="0 0 400 260" width="100%" height="100%" style="background:#0b1120;"><text x="200" y="130" fill="#7dd3fc" font-size="14" text-anchor="middle">Column Splice (${vd.splice_method})</text></svg>`;
        ColumnSplice3D.show(hostId, svg, vd);
      } else if (v === 'PANEL_ZONE' && TV) {
        TV.showPanelZone(hostId, vd);
      } else if (v === 'SCWB' && TV) {
        TV.showSCWB(hostId, vd);
      } else if (v === 'GUSSET') {
        if (window.Bracing3D) Bracing3D.showGusset(hostId, vd);
        else if (TV) TV.showGusset(hostId, vd);
      } else if (v === 'COMP_BEAM' && window.Composite3D) {
        Composite3D.showBeam(hostId, '<svg viewBox="0 0 400 260" width="100%" height="100%"></svg>', vd.beam, vd.params);
      } else if (v === 'CFT_COL' && window.Composite3D) {
        Composite3D.showCft(hostId, '<svg viewBox="0 0 400 260" width="100%" height="100%"></svg>', vd);
      }
    } catch (e) {
      console.warn('Standalone 3D render error:', e);
    }
  }

  function _syncCheckFieldsFromDesign(d) {
    if (!d || d.mode !== 'DESIGN') return;
    const set = (id, v) => {
      const el = $(id);
      if (el && document.activeElement !== el && v !== undefined && v !== null && v !== '') {
        el.value = v;
      }
    };
    const vd = d.viewer_data || {};
    if (d.module === 'RIGID_MOMENT' && vd.design) {
      const fl = vd.design.flange_connection || {};
      const g = vd.design.geometry || {};
      const ct = vd.conn_type;
      if (ct === 'WFP' && fl.plate_top && fl.plate_bottom) {
        set('chkWfpTtop', fl.plate_top.t_mm); set('chkWfpB1', fl.plate_top.b1_mm); set('chkWfpB2', fl.plate_top.b2_mm);
        set('chkWfpL', fl.plate_top.L_final_mm); set('chkWfpAwT', fl.plate_top.weld_aw_mm);
        set('chkWfpTbot', fl.plate_bottom.t_mm); set('chkWfpB3', fl.plate_bottom.b3_mm); set('chkWfpAwB', fl.plate_bottom.weld_aw_mm);
      } else if (ct === 'BFP') {
        set('chkBfpT', fl.plate_thickness_mm); set('chkBfpB', fl.top_plate_width_beam_mm || fl.plate_width_mm);
        set('chkBfpL', fl.plate_length_mm); set('chkBfpBolt', fl.bolt_type); set('chkBfpN', fl.total_bolt_count);
      } else if (ct === 'RBS') {
        set('chkRbsA', g.a_mm); set('chkRbsB', g.b_mm); set('chkRbsC', g.c_mm);
      } else if (ct === 'TREE_SPLICE') {
        set('chkTrStub', fl.stub_length_mm); set('chkTrTfl', fl.tp_top_mm); set('chkTrTbot', fl.tp_bottom_mm);
        set('chkTrBolt', fl.bolt_type || 'M24'); set('chkTrNside', fl.n_bolts_per_side || 6);
      }
    } else if (d.module === 'SIMPLE_WELDED' && vd.design_result && vd.design_result.geometry) {
      const g = vd.design_result.geometry;
      set('chkSwL', g.L_mm || g.hs_mm || g.L_seat_mm); set('chkSwT', g.t_mm || g.ts_mm || g.tp_mm);
      set('chkSwAwA', g.awA_mm || g.aw_a_mm || 5); set('chkSwAwB', g.awB_mm || g.aw_b_mm || g.aw_col_mm || 6);
    } else if (d.module === 'SIMPLE_BOLTED' && vd.design_result && vd.design_result.geometry) {
      const g = vd.design_result.geometry;
      set('chkSbBolt', g.bolt_name); set('chkSbRows', g.n_rows || g.n_rows_v || g.n_bolts_per_col || 3); set('chkSbCols', g.n_cols || g.n_cols_a || 1);
      set('chkSbT', g.t_mm || g.tp_mm || g.t_a_mm || g.ts_mm || 10); set('chkSbL', g.L_mm || g.h_mm || g.L_seat_mm || g.hs_mm || 190);
      set('chkSbAw', g.aw_sup_mm || g.awB_mm || g.awA_mm || g.aw_col_mm || g.aw_stiff_mm || 6);
    } else if (d.module === 'CONTINUOUS_BEAM' && vd.design_result && vd.design_result.geometry) {
      const g = vd.design_result.geometry;
      set('chkCbT', g.top_plate_thk_mm || g.top_plate_t_mm); set('chkCbB', g.top_plate_width_mm || g.top_plate_b_mm);
      set('chkCbL', g.top_plate_ext_mm); set('chkCbAw', g.aw_top_mm || g.top_weld_aw_mm);
    } else if (d.module === 'BASE_PLATE') {
      set('chkBpB', vd.B_mm); set('chkBpD', vd.D_mm); set('chkBpTp', vd.tp_mm);
      set('chkBpN', vd.n_anchors_total); set('chkBpDb', vd.anchor_diam_draw_mm);
      set('chkBpTs', vd.stiffener_thk_mm || 0); set('chkBpHs', vd.stiffener_height_mm || 0);
    } else if (d.module === 'COLUMN_SPLICE') {
      set('chkCsFlT', vd.flange_plate_t_mm || 0); set('chkCsFlAw', vd.flange_weld_aw_mm || 0);
      set('chkCsWebT', vd.web_plate_t_mm || 0); set('chkCsBolt', vd.bolt_name || '');
    } else if (d.module === 'PANEL_ZONE') {
      set('chkPzCp', vd.t_continuity_max_mm || 0); set('chkPzDp', vd.t_doubler_each_X_mm || 0);
    } else if (d.module === 'GUSSET_PLATE') {
      set('chkGusT', vd.gusset_thickness_mm); set('chkGusLw', vd.weld_length_mm); set('chkGusAw', vd.weld_aw_mm || 8);
      set('chkGusLb', vd.L_beam_mm || 600); set('chkGusLc', vd.L_col_mm || 480);
      set('chkGusAwB', vd.aw_beam_mm || 10); set('chkGusAwC', vd.aw_col_mm || 8);
    }
  }

  async function runCalc(silent = false) {
    const seq = ++_reqSeq;
    const payload = _collectPayload();
    const d = await _call('run_standalone_studio', [_mod, payload], `در حال ${_mode === 'CHECK' ? 'کنترل ناظر' : 'طراحی خودکار'} (${_mod})...`, silent);
    if (!d || seq !== _reqSeq) return;
    _lastResult = d;

    const ban = $('stVerdictBanner');
    if (ban) {
      const ok = Boolean(d.is_ok);
      ban.style.borderColor = ok ? 'rgba(34,197,94,0.65)' : 'rgba(239,68,68,0.65)';
      ban.style.background = ok ? 'rgba(34,197,94,0.12)' : 'rgba(239,68,68,0.12)';
      ban.innerHTML = `<div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;">
        <div>
          <strong style="font-size:13px;color:${ok ? '#4ade80' : '#f87171'};">${ok ? '✔ قبول آیین‌نامه‌ای (OK)' : '✖ رد / نیازمند اصلاح (NG)'}</strong>
          <span style="margin-right:10px;font-weight:700;">${d.title || ''}</span>
        </div>
        <div class="ltr" style="font-size:12px;color:#e2e8f0;">${d.summary_line || ''}</div>
      </div>`;
    }

    const tbody = $('stChecksBody');
    if (tbody) {
      tbody.innerHTML = (d.checks || []).map((c) => `<tr>
        <td>${c.name}</td>
        <td class="ltr">${c.clause || c.code_ref || '-'}</td>
        <td class="ltr">${Number(c.demand || 0).toFixed(2)}</td>
        <td class="ltr">${Number(c.capacity || 0).toFixed(2)} ${c.unit || ''}</td>
        <td class="ltr"><strong>${Number(c.dcr || 0).toFixed(3)}</strong></td>
        <td><span class="pill ${c.is_ok ? 'ok' : 'err'}">${c.is_ok ? 'OK' : 'NG'}</span></td>
        <td style="font-size:11px;color:var(--muted);">${c.formula || c.formula_note || ''}</td>
      </tr>`).join('') || '<tr><td colspan="7" style="text-align:center;">-</td></tr>';
    }

    const wb = $('stWarningsBox');
    if (wb) {
      const ws = d.warnings || [];
      wb.style.display = ws.length ? 'block' : 'none';
      wb.innerHTML = ws.map((w) => `<div>⚠ ${w}</div>`).join('');
    }

    _syncCheckFieldsFromDesign(d);
    _renderViewer(d);
    if (!silent) {
      _toast(`${d.is_ok ? '✔' : '⚠'} ${d.title} | Max D/C = ${d.max_dcr}`, d.is_ok ? 'ok' : 'warn');
    }
  }

  async function exportWord() {
    if (!_lastResult) { _toast('ابتدا محاسبه را اجرا کنید.', 'warn'); return; }
    const d = await _call('export_standalone_word_dialog', [], 'در حال تولید گزارش Word تکی...', false);
    if (d && !d.cancelled && d.path) _toast('✔ گزارش Word تکی ذخیره شد: ' + d.path, 'ok');
  }

  return {
    onPageOpen, selectModule, setMode, applyCatalogPick,
    onBrSysChange, onRigidTypeChange, onCompSubChange, runCalc, exportWord,
  };
})();
