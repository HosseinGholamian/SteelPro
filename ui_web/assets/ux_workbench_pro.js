/* ui_web/assets/ux_workbench_pro.js — فاز ۹-۳:
 *  ۱) پشته اعلانات پیشرفته (Multi-Toast Stack) با نوار تایمر و دکمه بستن
 *  ۲) پالت فرمان سریع (Command Palette: Ctrl+K) با ناوبری کامل کیبورد + میانبر تغییر طبقه (Alt+Up / Alt+Down)
 *  ۳) ارتقای سراسری جداول مهندسی: مرتب‌سازی ستونی، فیلتر زنده «فقط NGها» و میکروبار رنگی D/C
 */
window.UXPro = (() => {
  const $ = (id) => document.getElementById(id);

  // =========================================================================
  // ۱. پشته Toast چندتایی (Multi-Toast Stack)
  // =========================================================================
  function _ensureToastStack() {
    let st = $('uxToastStack');
    if (!st) {
      st = document.createElement('div');
      st.id = 'uxToastStack';
      st.className = 'ux-toast-stack';
      document.body.appendChild(st);
    }
    return st;
  }

  function showToast(msg, type = 'ok', durationMs = 4400) {
    if (!msg) return;
    const stack = _ensureToastStack();
    const t = String(type || 'ok').toLowerCase();
    const norm = (t === 'err' || t === 'error' || t === 'bad') ? 'err'
      : (t === 'warn' || t === 'warning') ? 'warn'
      : (t === 'info') ? 'info' : 'ok';
    const icon = norm === 'err' ? '✖' : (norm === 'warn' ? '⚠' : (norm === 'info' ? 'ℹ' : '✔'));

    while (stack.children.length >= 5) {
      stack.firstElementChild.remove();
    }

    const item = document.createElement('div');
    item.className = `ux-toast ux-toast-${norm}`;
    item.innerHTML = `
      <span class="ux-toast-ico">${icon}</span>
      <span class="ux-toast-msg"></span>
      <button class="ux-toast-close" title="بستن">×</button>
      <div class="ux-toast-bar"></div>
    `;
    item.querySelector('.ux-toast-msg').textContent = String(msg);

    let timer = null;
    const bar = item.querySelector('.ux-toast-bar');
    const close = () => {
      clearTimeout(timer);
      item.classList.add('ux-toast-out');
      setTimeout(() => { if (item.parentNode) item.remove(); }, 220);
    };
    const startTimer = (ms) => {
      if (bar) {
        bar.style.transition = 'none';
        bar.style.width = '100%';
        requestAnimationFrame(() => {
          bar.style.transition = `width ${ms}ms linear`;
          bar.style.width = '0%';
        });
      }
      clearTimeout(timer);
      timer = setTimeout(close, ms);
    };

    item.querySelector('.ux-toast-close').onclick = close;
    item.addEventListener('mouseenter', () => {
      clearTimeout(timer);
      if (bar) { bar.style.transition = 'none'; }
    });
    item.addEventListener('mouseleave', () => startTimer(2200));

    stack.appendChild(item);
    requestAnimationFrame(() => {
      item.classList.add('ux-toast-in');
      startTimer(durationMs);
    });
  }

  // =========================================================================
  // ۲. پالت فرمان سریع (Ctrl+K) + میانبر تغییر طبقه (Alt+ArrowUp / Alt+ArrowDown)
  // =========================================================================
  let _cmdOpen = false;
  let _cmdIdx = 0;
  let _cmdItems = [];

  function _openPageSafe(pg) {
    if (window.CadWorkbench && typeof window.CadWorkbench.openPage === 'function') {
      window.CadWorkbench.openPage(pg);
    } else {
      const btn = document.querySelector(`[data-page="${pg}"]`);
      if (btn) btn.click();
    }
  }

  function _buildCommandCatalog() {
    const base = [
      { group: 'صفحات', label: '۰۱. اتصال ETABS و نگاشت بارها', keys: 'connect etabs snapshot bar', tag: 'Page', run: () => _openPageSafe('connect') },
      { group: 'صفحات', label: '۰۲. پیش‌پردازش، مقاطع و کلونر ۲۸۰۰', keys: 'preprocessor cloner 2800 section', tag: 'Page', run: () => _openPageSafe('preprocessor') },
      { group: 'صفحات', label: 'نمای 3D و پلان 2D کل سازه', keys: 'floorplan 3d 2d plan view', tag: '3D', run: () => _openPageSafe('floorplan') },
      { group: 'صفحات', label: '۰۳. اتصالات قاب صلب و مفصلی (WFP/BFP/RBS/Simple)', keys: 'design rigid simple wfp bfp rbs tree', tag: 'Design', run: () => _openPageSafe('design') },
      { group: 'صفحات', label: '۰۵. کنترل ستون قوی تیر ضعیف (SCWB)', keys: 'scwb column beam', tag: 'Check', run: () => _openPageSafe('scwb') },
      { group: 'صفحات', label: '۰۶. چشمه اتصال و ورق پیوستگی (Panel Zone)', keys: 'panelzone doubler continuity', tag: 'Check', run: () => _openPageSafe('panelzone') },
      { group: 'صفحات', label: '۰۷. مهاربندهای لرزه‌ای و ورق گاست (SCBF/OCBF/EBF)', keys: 'bracing gusset scbf ocbf ebf', tag: 'Bracing', run: () => _openPageSafe('bracing') },
      { group: 'صفحات', label: '۰۸. مهار جانبی تیرها (Fly-Brace)', keys: 'beambracing fly brace lateral', tag: 'Check', run: () => _openPageSafe('beambracing') },
      { group: 'صفحات', label: '۰۹. طراحی راه‌پله فولادی', keys: 'staircase stair', tag: 'Design', run: () => _openPageSafe('staircase') },
      { group: 'صفحات', label: '۱۰. سقف مختلط و ستون CFT', keys: 'composite cft slab stud', tag: 'Design', run: () => _openPageSafe('composite') },
      { group: 'صفحات', label: '۱۱. طراحی کف‌ستون (Base Plate)', keys: 'baseplate anchor stiffener', tag: 'Design', run: () => _openPageSafe('baseplate') },
      { group: 'صفحات', label: '۱۲. وصله ستون‌ها (Column Splice)', keys: 'colsplice splice cjp', tag: 'Design', run: () => _openPageSafe('colsplice') },
      { group: 'صفحات', label: 'استودیوی تکی و کنترل ناظر (Standalone 10 Modules)', keys: 'standalone studio single free', tag: 'Studio', run: () => _openPageSafe('standalone') },
      { group: 'صفحات', label: 'تیپ‌بندی دستی روی پلان (کل ۸ خانواده + Auto-Fix)', keys: 'custom types plan typifier autofix', tag: 'Plan', run: () => _openPageSafe('custom-types') },
      { group: 'صفحات', label: '۱۳. لیستوفر BOM، شیت برش CNC، DXF و Word', keys: 'bom nesting cnc dxf word excel', tag: 'Report', run: () => _openPageSafe('bom') },
      { group: 'صفحات', label: 'لینک بومی Tekla Structures و IFC4', keys: 'tekla bim ifc clash', tag: 'BIM', run: () => _openPageSafe('tekla') },

      { group: 'عملیات سریع', label: '📌 ثبت مبنای مقایسه کل پروژه (Pin Baseline — D/C و وزن)', keys: 'pin baseline snapshot compare diff weight before after', tag: 'Pin', run: () => { if (window.ProjectHealthUI) { ProjectHealthUI.pinBaseline(); ProjectHealthUI.open(); } } },
      { group: 'عملیات سریع', label: '📦 مرکز خروجی یکپارچه — بسته تحویل کارفرما (Ctrl+E)', keys: 'deliverable packager export all word excel dxf ifc zip client', tag: 'Ctrl+E', run: () => { if (window.DeliverablesUI) DeliverablesUI.open(); } },
      { group: 'عملیات سریع', label: '🚀 اجرای یک‌کلیکه کل طراحی‌های پروژه (Run All Pipeline)', keys: 'run all pipeline enterprise batch design everything', tag: 'Run All', run: () => { if (window.ProjectHealthUI) ProjectHealthUI.openAndRunAll(); } },
      { group: 'عملیات سریع', label: '🩺 باز کردن داشبورد سلامت و آمادگی کل پروژه (Ctrl+H)', keys: 'health dashboard summary ng tonnage readiness', tag: 'Ctrl+H', run: () => { if (window.ProjectHealthUI) ProjectHealthUI.open(); } },
      { group: 'عملیات سریع', label: '▶ اجرای طراحی و تیپ‌بندی خودکار اتصالات صلب', keys: 'run design rigid typify', tag: 'Action', run: () => { _openPageSafe('design'); if (window.App && App.runDesign) App.runDesign(); } },
      { group: 'عملیات سریع', label: '⚡ Auto-Fix یکجای تمام تیپ‌های دستی NG (کل ۸ خانواده)', keys: 'autofix ng optimize weight custom', tag: 'Auto-Fix', run: () => { _openPageSafe('custom-types'); if (window.CustomTypesUI && CustomTypesUI.autoFixAllNG) CustomTypesUI.autoFixAllNG('ALL'); } },
      { group: 'عملیات سریع', label: '🔍 کنترل یکجای کل تیپ‌های دستی (Batch Audit)', keys: 'check all custom types audit', tag: 'Audit', run: () => { _openPageSafe('custom-types'); if (window.CustomTypesUI && CustomTypesUI.checkAllTypes) CustomTypesUI.checkAllTypes('ALL'); } },
      { group: 'عملیات سریع', label: '📄 تولید گزارش ممیزی Word تیپ‌های دستی', keys: 'export audit word docx report', tag: 'Word', run: () => { if (window.CustomTypesUI && CustomTypesUI.exportAuditWord) CustomTypesUI.exportAuditWord(); } },
      { group: 'عملیات سریع', label: '📊 تولید گزارش ممیزی Excel تیپ‌های دستی', keys: 'export audit excel xlsx report', tag: 'Excel', run: () => { if (window.CustomTypesUI && CustomTypesUI.exportAuditExcel) CustomTypesUI.exportAuditExcel(); } },
      { group: 'عملیات سریع', label: '↺ ریست چیدمان محیط کار و تنظیمات ظاهری (Reset Layout)', keys: 'reset layout workspace localstorage default', tag: 'Reset', run: () => { if (window.CadWorkbench && CadWorkbench.resetLayout) CadWorkbench.resetLayout(); } },
      { group: 'عملیات سریع', label: '🌓 تغییر تم تاریک / روشن (Dark / Light Mode)', keys: 'theme dark light mode color', tag: 'UI', run: () => { if (window.CadWorkbench && CadWorkbench.toggleThemeMode) CadWorkbench.toggleThemeMode(); else if (window.App && App.toggleTheme) App.toggleTheme(); } },
      { group: 'عملیات سریع', label: '🗂️ باز/بستن درخت مدل سمت راست (Ctrl+B)', keys: 'explorer sidebar toggle tree', tag: 'Ctrl+B', run: () => { if (window.CadWorkbench && CadWorkbench.toggleExplorer) CadWorkbench.toggleExplorer(); } },
      { group: 'عملیات سریع', label: '🎯 Fit کردن پلان روی کل صفحه', keys: 'fit zoom reset plan', tag: 'View', run: () => { if (window.CustomTypesUI && $('page-custom-types')?.classList.contains('active')) CustomTypesUI.fitPlan(); else if (window.App && App.resetPlanZoom) App.resetPlanZoom(); } },
    ];

    const stSel = $('selPlanStory') || $('ctStorySelect');
    if (stSel && stSel.options && stSel.options.length > 0) {
      const seen = new Set();
      Array.from(stSel.options).forEach((opt) => {
        const val = opt.value;
        if (!val || seen.has(val)) return;
        seen.add(val);
        base.push({
          group: 'طبقات مدل (Stories)',
          label: `🏢 پرش به طبقه ${opt.textContent || val}`,
          keys: `story floor level tabaghe ${val}`,
          tag: 'Story',
          run: () => {
            if ($('page-custom-types')?.classList.contains('active') && $('ctStorySelect')) {
              $('ctStorySelect').value = val;
              if (window.CustomTypesUI) CustomTypesUI.onStoryChange();
            } else if (window.CadWorkbench && CadWorkbench.selectStory) {
              CadWorkbench.selectStory(val);
            }
            showToast(`طبقه فعال: ${val}`, 'info', 2200);
          },
        });
      });
    }
    return base;
  }

  function _ensureCmdModal() {
    let m = $('uxCmdModal');
    if (m) return m;
    m = document.createElement('div');
    m.id = 'uxCmdModal';
    m.className = 'ux-cmd-backdrop';
    m.style.display = 'none';
    m.innerHTML = `
      <div class="ux-cmd-box" role="dialog" aria-label="Command Palette">
        <div class="ux-cmd-head">
          <span class="ux-cmd-icon">⌘</span>
          <input id="uxCmdInput" type="text" class="ux-cmd-input" placeholder="جستجوی صفحه، دستور، نام طبقه یا شناسه عضو/تیپ (مثلاً BFP-T26، C49، IPE360)..." autocomplete="off" />
          <kbd class="ux-kbd">ESC</kbd>
        </div>
        <div id="uxCmdList" class="ux-cmd-list"></div>
        <div class="ux-cmd-foot">
          <span>میانبرها: <kbd class="ux-kbd">Ctrl+K</kbd> پالت فرمان</span>
          <span><kbd class="ux-kbd">Alt+↑/↓</kbd> تغییر طبقه</span>
          <span><kbd class="ux-kbd">Ctrl+B</kbd> درخت مدل</span>
        </div>
      </div>
    `;
    m.addEventListener('mousedown', (e) => {
      if (e.target === m) closeCommandPalette();
    });
    document.body.appendChild(m);

    const inp = $('uxCmdInput');
    inp.addEventListener('input', () => _renderCmdResults(inp.value));
    inp.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        closeCommandPalette();
      } else if (e.key === 'ArrowDown') {
        e.preventDefault();
        if (_cmdItems.length) {
          _cmdIdx = (_cmdIdx + 1) % _cmdItems.length;
          _highlightCmdRow();
        }
      } else if (e.key === 'ArrowUp') {
        e.preventDefault();
        if (_cmdItems.length) {
          _cmdIdx = (_cmdIdx - 1 + _cmdItems.length) % _cmdItems.length;
          _highlightCmdRow();
        }
      } else if (e.key === 'Enter') {
        e.preventDefault();
        const chosen = _cmdItems[_cmdIdx];
        if (chosen) _execCmd(chosen);
      }
    });
    return m;
  }

  function _execCmd(cmd) {
    closeCommandPalette();
    try { if (cmd && typeof cmd.run === 'function') cmd.run(); } catch (err) { showToast(String(err), 'err'); }
  }

  function _highlightCmdRow() {
    const list = $('uxCmdList');
    if (!list) return;
    const rows = list.querySelectorAll('.ux-cmd-item');
    rows.forEach((el, i) => {
      const act = i === _cmdIdx;
      el.classList.toggle('active', act);
      if (act) el.scrollIntoView({ block: 'nearest' });
    });
  }

  let _liveSearchTimer = null;
  let _liveSearchSeq = 0;

  function _entityToCmd(it) {
    const isType = it.entity_kind === 'TYPE';
    const ico = isType ? '🏷️' : (it.entity_kind === 'COLUMN' ? '🏛️' : (it.entity_kind === 'BRACE' ? '⛨' : '➖'));
    const dcrBadge = (isType && Number(it.dcr || 0) > 0)
      ? `<span class="pill ${it.is_ok ? 'ok' : 'bad'} ltr" style="font-size:9.5px;margin-right:4px;">D/C=${it.dcr}</span>`
      : '';
    return {
      group: isType ? 'تیپ‌های طراحی‌شده (Live)' : 'اعضای مدل سازه (Live)',
      labelHtml: `<span class="ux-cmd-live-main">${ico} <strong class="ltr">${it.label}</strong> ${dcrBadge}<small class="ux-cmd-live-meta">${it.meta || ''}</small></span>`,
      label: `${it.label} ${it.meta || ''}`,
      keys: '',
      tag: it.module_fa || it.entity_kind,
      run: () => {
        if (isType) {
          if (window.ProjectHealthUI && typeof ProjectHealthUI.jumpToHotspot === 'function') {
            ProjectHealthUI.jumpToHotspot(it.module_id, it.id, it.page, it.sub_tab || '', it.category || '');
          } else {
            _openPageSafe(it.page);
          }
          showToast(`پرش به تیپ ${it.label}`, 'info', 2600);
        } else {
          // پرش مستقیم به عضو مدل روی پلان طبقه مربوطه
          if (it.entity_kind === 'BEAM' && window.App && typeof App.locateTypeOnPlan === 'function') {
            const stArr = it.story ? [it.story] : [];
            const stCnt = it.story ? { [it.story]: 1 } : {};
            App.locateTypeOnPlan(it.assigned_type || it.id, stArr, 'rigid', it.meta || '', stCnt, it.focus_beam_name || it.id);
          } else if (it.story && window.CadWorkbench && typeof CadWorkbench.selectStory === 'function') {
            CadWorkbench.selectStory(it.story);
          } else {
            _openPageSafe('floorplan');
          }
          showToast(`${it.label} — ${it.meta || ''}`, 'info', 3800);
        }
      },
    };
  }

  function _paintCmdList() {
    const list = $('uxCmdList');
    if (!list) return;
    if (!_cmdItems.length) {
      list.innerHTML = '<div class="ux-cmd-empty">دستور، تیپ یا عضوی با این عبارت یافت نشد.</div>';
      return;
    }
    let lastGrp = '';
    list.innerHTML = _cmdItems.map((c, idx) => {
      const grpHdr = (c.group !== lastGrp) ? `<div class="ux-cmd-grp">${c.group}</div>` : '';
      lastGrp = c.group;
      const body = c.labelHtml || `<span class="ux-cmd-lbl">${c.label}</span>`;
      return `${grpHdr}<button class="ux-cmd-item${idx === _cmdIdx ? ' active' : ''}" data-cidx="${idx}">
        ${body}
        <span class="ux-cmd-tag">${c.tag}</span>
      </button>`;
    }).join('');

    list.querySelectorAll('.ux-cmd-item').forEach((btn) => {
      btn.addEventListener('mouseenter', () => {
        _cmdIdx = Number(btn.dataset.cidx);
        _highlightCmdRow();
      });
      btn.addEventListener('mousedown', (e) => {
        e.preventDefault();
        const chosen = _cmdItems[Number(btn.dataset.cidx)];
        if (chosen) _execCmd(chosen);
      });
    });
  }

  function _renderCmdResults(q) {
    const raw = String(q || '').trim();
    const terms = raw.toLowerCase().split(/\s+/).filter(Boolean);
    const catalog = _buildCommandCatalog();
    const staticHits = catalog.filter((c) => {
      if (!terms.length) return true;
      const hay = `${c.label} ${c.keys} ${c.group} ${c.tag}`.toLowerCase();
      return terms.every((t) => hay.includes(t));
    }).slice(0, 14);
    _cmdItems = staticHits;
    _cmdIdx = 0;
    _paintCmdList();

    clearTimeout(_liveSearchTimer);
    if (raw.length < 2 || !window.pywebview || !window.pywebview.api || !window.pywebview.api.search_project_entities) {
      return;
    }
    const mySeq = ++_liveSearchSeq;
    _liveSearchTimer = setTimeout(async () => {
      try {
        const resp = await window.pywebview.api.search_project_entities(raw, 10);
        if (mySeq !== _liveSearchSeq || !_cmdOpen) return;
        if (resp && resp.ok && resp.data && Array.isArray(resp.data.items) && resp.data.items.length) {
          const liveCmds = resp.data.items.map(_entityToCmd);
          _cmdItems = [...liveCmds, ...staticHits].slice(0, 22);
          _cmdIdx = 0;
          _paintCmdList();
        }
      } catch (_e) {}
    }, 95);
  }

  function openCommandPalette(initialText = '') {
    const oldDrop = $('cadQuickLaunchDrop');
    if (oldDrop) oldDrop.classList.remove('open');
    const m = _ensureCmdModal();
    _cmdOpen = true;
    m.style.display = 'flex';
    const inp = $('uxCmdInput');
    if (inp) {
      inp.value = initialText || '';
      _renderCmdResults(inp.value);
      setTimeout(() => inp.focus(), 10);
    }
  }

  function closeCommandPalette() {
    const m = $('uxCmdModal');
    if (m) m.style.display = 'none';
    _cmdOpen = false;
  }

  function stepActiveStory(delta) {
    const ctPage = $('page-custom-types');
    const ctSel = $('ctStorySelect');
    if (ctPage && ctPage.classList.contains('active') && ctSel && ctSel.options.length > 1) {
      const next = Math.max(0, Math.min(ctSel.options.length - 1, ctSel.selectedIndex - delta));
      if (next !== ctSel.selectedIndex) {
        ctSel.selectedIndex = next;
        if (window.CustomTypesUI && CustomTypesUI.onStoryChange) CustomTypesUI.onStoryChange();
        showToast(`طبقه پلان تیپ‌بندی: ${ctSel.options[next].textContent}`, 'info', 2000);
      }
      return;
    }
    const sel = $('selPlanStory');
    if (sel && sel.options.length > 1 && window.CadWorkbench && typeof CadWorkbench.stepStory === 'function') {
      const before = sel.selectedIndex;
      CadWorkbench.stepStory(delta);
      if (sel.selectedIndex !== before) {
        showToast(`طبقه فعال: ${sel.value}`, 'info', 2000);
      }
    }
  }

  function _bindGlobalShortcuts() {
    window.addEventListener('keydown', (e) => {
      if (e.ctrlKey && !e.altKey && (e.key === 'k' || e.key === 'K')) {
        e.preventDefault();
        e.stopImmediatePropagation();
        if (_cmdOpen) closeCommandPalette();
        else openCommandPalette('');
        return;
      }
      if (e.altKey && !e.ctrlKey && (e.key === 'ArrowUp' || e.key === 'ArrowDown')) {
        const tag = (e.target && e.target.tagName || '').toUpperCase();
        if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return;
        e.preventDefault();
        stepActiveStory(e.key === 'ArrowUp' ? +1 : -1);
      }
    }, true);

    const ql = $('cadQuickLaunch');
    if (ql) {
      ql.addEventListener('focus', () => {
        ql.blur();
        openCommandPalette(ql.value || '');
      });
    }
  }

  // =========================================================================
  // ۳. ارتقای سراسری جداول مهندسی (مرتب‌سازی ستونی + فیلتر فقط NG + میکروبار D/C)
  // =========================================================================
  const TABLE_TARGETS = [
    { id: 'tblTypesBody', toolbar: true, nativeSearch: 'searchTypes' },
    { id: 'tblChecksBody', toolbar: false },
    { id: 'tblMemberAuditBody', toolbar: true, insideWrap: true },
    { id: 'tblSimpleTypesBody', toolbar: true, nativeSearch: 'searchSimpleTypes' },
    { id: 'tblSimpleChecks', toolbar: false },
    { id: 'tblBoltedTypesBody', toolbar: true, nativeSearch: 'searchBoltedTypes' },
    { id: 'tblBoltedChecks', toolbar: false },
    { id: 'tblContTypesBody', toolbar: true, nativeSearch: 'searchContTypes' },
    { id: 'contChecksBody', toolbar: false },
    { id: 'tblScwbBody', toolbar: true, nativeSearch: 'searchScwb' },
    { id: 'tblPzBody', toolbar: true, nativeSearch: 'searchPz' },
    { id: 'tblPzChecksBody', toolbar: false },
    { id: 'tblBrTypesBody', toolbar: true, insideWrap: true },
    { id: 'tblBrChecksBody', toolbar: false },
    { id: 'tblBrMemberAuditBody', toolbar: true, insideWrap: true },
    { id: 'tblFbBody', toolbar: true, nativeSearch: 'searchFb' },
    { id: 'tblCompBeamsBody', toolbar: true, nativeSearch: 'compBeamSearch' },
    { id: 'tblCompCftBody', toolbar: true, insideWrap: true },
    { id: 'tblBpTypesBody', toolbar: true, nativeSearch: 'bpSearch' },
    { id: 'tblBpChecks', toolbar: false },
    { id: 'csTableBody', toolbar: true, nativeSearch: 'csSearch' },
    { id: 'csChecksBody', toolbar: false },
    { id: 'tblBomPiecesBody', toolbar: true, nativeSearch: 'searchBom' },
    { id: 'bimClashTbody', toolbar: true, insideWrap: true },
    { id: 'tkAuditTbody', toolbar: true, insideWrap: true },
    { id: 'stChecksBody', toolbar: false },
  ];

  function _parseNumCell(txt) {
    const clean = String(txt || '')
      .replace(/[۰-۹]/g, (d) => String('۰۱۲۳۴۵۶۷۸۹'.indexOf(d)))
      .replace(/,/g, '')
      .trim();
    const m = clean.match(/-?\d+(?:\.\d+)?/);
    return m ? parseFloat(m[0]) : NaN;
  }

  function _isRowNG(tr) {
    if (!tr) return false;
    if (tr.querySelector('.pill.bad, .pill.ng, .pill.err')) return true;
    const t = (tr.textContent || '').toUpperCase();
    if (/\bNG\b|\bFAIL\b|\bCHECK\b|\bERROR\b/.test(t)) return true;
    if (tr.textContent.includes('✖') || tr.textContent.includes('مردود') || tr.textContent.includes('تداخل')) return true;
    return false;
  }

  function _findDcrColIndices(table) {
    const idxs = [];
    const ths = table.querySelectorAll('thead th');
    ths.forEach((th, i) => {
      const txt = (th.textContent || '').trim().toLowerCase();
      if (txt.includes('d/c') || txt.includes('dcr') || txt.includes('نسبت تنش') || txt.includes('نسبت بحرانی')) {
        idxs.push(i);
      }
    });
    return idxs;
  }

  function _decorateDcrCells(tbody, dcrCols) {
    if (!dcrCols.length) return;
    Array.from(tbody.rows).forEach((tr) => {
      if (tr.cells.length < 2) return;
      dcrCols.forEach((ci) => {
        const td = tr.cells[ci];
        if (!td || td.dataset.uxDcrDone === '1') return;
        const raw = (td.textContent || '').trim();
        if (!raw || raw === '-' || raw === '—') return;
        const val = _parseNumCell(raw);
        if (!Number.isFinite(val) || val < 0) return;
        const pct = Math.min(100, Math.max(4, Math.round(val * 100)));
        const cls = val > 1.001 ? 'ux-dcr-bad' : (val >= 0.85 ? 'ux-dcr-warn' : 'ux-dcr-ok');
        td.dataset.uxDcrDone = '1';
        td.dataset.uxSortVal = String(val);
        td.innerHTML = `<div class="ux-dcr-cell">
          <span class="ux-dcr-val ltr">${raw}</span>
          <div class="ux-dcr-track"><div class="ux-dcr-fill ${cls}" style="width:${pct}%;"></div></div>
        </div>`;
      });
    });
  }

  const EMPTY_STATE_SPECS = {
    tblTypesBody:       { cols: 7,  ico: '🔩', title: 'هنوز طراحی اتصالات صلب اجرا نشده است', sub: 'اتصالات WFP / BFP / RBS / درختی را یکجا طراحی و تیپ‌بندی کنید.', btn: '▶ اجرای طراحی صلب', fn: () => window.App && App.runDesign && App.runDesign() },
    tblSimpleTypesBody: { cols: 10, ico: '📐', title: 'اتصالات مفصلی جوشی طراحی نشده‌اند', sub: 'تشخیص خودکار انتهاهای مفصلی و طراحی نبشی/سپری/نشیمن جوشی.', btn: '▶ طراحی مفصلی جوشی', fn: () => window.SimpleUI && SimpleUI.runDesign && SimpleUI.runDesign() },
    tblBoltedTypesBody: { cols: 10, ico: '🔧', title: 'اتصالات مفصلی پیچی طراحی نشده‌اند', sub: 'طراحی و تیپ‌بندی ۹ تیپ پیچی (Shear Tab، نبشی دوبل، ورق انتهایی...).', btn: '▶ طراحی مفصلی پیچی', fn: () => window.SimpleBoltedUI && SimpleBoltedUI.runDesign && SimpleBoltedUI.runDesign() },
    tblContTypesBody:   { cols: 9,  ico: '🌉', title: 'تقاطع‌های تیر پیوسته تحلیل نشده‌اند', sub: 'تشخیص تقاطع میانی تیر-از-تیر و طراحی LRFD (Alt 1 / Alt 2).', btn: '▶ طراحی تیر پیوسته', fn: () => window.ContinuousUI && ContinuousUI.runDesign && ContinuousUI.runDesign() },
    tblScwbBody:        { cols: 6,  ico: '🏛️', title: 'کنترل ستون قوی - تیر ضعیف اجرا نشده', sub: 'بررسی نسبت ΣMpc / ΣMpb در تمام گره‌های قاب خمشی (مبحث ۱۰).', btn: '▶ اجرای کنترل SCWB', fn: () => window.App && App.runSCWB && App.runSCWB() },
    tblPzBody:          { cols: 5,  ico: '🧱', title: 'طراحی چشمه اتصال اجرا نشده است', sub: 'محاسبه برش چشمه اتصال، ورق مضاعف (Doubler) و ورق پیوستگی.', btn: '▶ طراحی چشمه اتصال', fn: () => window.App && App.runPanelZone && App.runPanelZone() },
    tblBrTypesBody:     { cols: 8,  ico: '⛨', title: 'اتصالات مهاربندی لرزه‌ای طراحی نشده‌اند', sub: 'طراحی UFM، ورق گاست، وصله X و تیر شورون (SCBF / OCBF / EBF).', btn: '▶ طراحی مهاربندها', fn: () => window.BracingUI && BracingUI.runDesignAll && BracingUI.runDesignAll() },
    tblFbBody:          { cols: 8,  ico: '↔️', title: 'اسکن مهار جانبی تیرها انجام نشده است', sub: 'بررسی طول مهارنشده Lb و طراحی Fly-Brace برای کل تیرهای قاب.', btn: '▶ اسکن مهار جانبی', fn: () => window.App && App.runBeamBracingScan && App.runBeamBracingScan() },
    tblCompBeamsBody:   { cols: 8,  ico: '🏗️', title: 'طراحی سقف مختلط و CFT اجرا نشده است', sub: 'تحلیل تیرهای مختلط عرشه فولادی، گل‌میخ و ستون‌های CFT.', btn: '▶ طراحی سقف مختلط', fn: () => window.CompositeUI && CompositeUI.runDesign && CompositeUI.runDesign() },
    tblBpTypesBody:     { cols: 9,  ico: '⚓', title: 'طراحی کف‌ستون‌ها انجام نشده است', sub: 'طراحی دوطرفه کف‌ستون، میل‌مهار، سخت‌کننده و کلید برشی.', btn: '▶ طراحی کف‌ستون‌ها', fn: () => window.BasePlateUI && BasePlateUI.runDesign && BasePlateUI.runDesign() },
    csTableBody:        { cols: 12, ico: '🔗', title: 'وصله ستون‌ها طراحی نشده‌اند', sub: 'تشخیص تغییر مقطع ستون‌ها و طراحی وصله جوشی/پیچی لرزه‌ای.', btn: '▶ طراحی وصله ستون‌ها', fn: () => window.ColumnSpliceUI && ColumnSpliceUI.runDesign && ColumnSpliceUI.runDesign() },
    tblBomPiecesBody:   { cols: 7,  ico: '📦', title: 'لیستوفر BOM و شیت برش تولید نشده است', sub: 'محاسبه ریزورق‌ها، چیدمان CNC، پرت ورق و تعداد پیچ‌های پروژه.', btn: '▶ تولید BOM و Nesting', fn: () => window.App && App.runBOM && App.runBOM() },
  };

  function _injectActionableEmptyState(tbody) {
    const spec = EMPTY_STATE_SPECS[tbody.id];
    if (!spec) return;
    const rows = Array.from(tbody.rows);
    const hasRealRow = rows.some((tr) => !tr.classList.contains('ux-empty-row') && !(tr.cells.length === 1 && tr.cells[0].colSpan > 1));
    if (hasRealRow) return;
    if (rows.length === 1 && rows[0].classList.contains('ux-empty-row')) return;
    const tr = document.createElement('tr');
    tr.className = 'ux-empty-row';
    const td = document.createElement('td');
    td.colSpan = spec.cols;
    td.innerHTML = `<div class="ux-empty-box">
      <div class="ux-empty-ico">${spec.ico}</div>
      <div class="ux-empty-title">${spec.title}</div>
      <div class="ux-empty-sub">${spec.sub}</div>
      <div class="ux-empty-acts">
        <button type="button" class="btn btn-sm btn-primary ux-empty-cta">${spec.btn}</button>
        <button type="button" class="btn btn-sm btn-outline ux-empty-all">🚀 اجرای یک‌کلیکه کل پروژه</button>
      </div>
    </div>`;
    td.querySelector('.ux-empty-cta').onclick = (e) => {
      e.stopPropagation();
      try { spec.fn(); } catch (err) { showToast(String(err), 'err'); }
    };
    td.querySelector('.ux-empty-all').onclick = (e) => {
      e.stopPropagation();
      if (window.ProjectHealthUI && ProjectHealthUI.openAndRunAll) ProjectHealthUI.openAndRunAll();
    };
    tr.appendChild(td);
    tbody.innerHTML = '';
    tbody.appendChild(tr);
  }

  function _applyTableFilter(tbody, state) {
    const rows = Array.from(tbody.rows);
    let visible = 0;
    let ngCount = 0;
    let realRows = 0;
    const q = String(state.query || '').trim().toLowerCase();
    rows.forEach((tr) => {
      if (tr.classList.contains('ux-empty-row') || (tr.cells.length === 1 && tr.cells[0].colSpan > 1)) return;
      realRows += 1;
      const isNg = _isRowNG(tr);
      if (isNg) ngCount += 1;
      const matchNg = !state.onlyNg || isNg;
      const matchQ = !q || (tr.textContent || '').toLowerCase().includes(q);
      const show = matchNg && matchQ;
      tr.style.display = show ? '' : 'none';
      if (show) visible += 1;
    });
    if (realRows === 0) {
      _injectActionableEmptyState(tbody);
    }
    if (state.ngBadge) {
      state.ngBadge.textContent = String(ngCount);
      state.ngBadge.className = 'ux-ng-cnt ' + (ngCount > 0 ? 'has-ng' : 'no-ng');
    }
    if (state.countEl) {
      state.countEl.textContent = realRows ? `نمایش ${visible} از ${realRows}` : 'خالی';
    }
  }

  function _sortTbody(tbody, colIdx, asc) {
    const rows = Array.from(tbody.rows).filter((tr) => !(tr.cells.length === 1 && tr.cells[0].colSpan > 1));
    if (rows.length < 2) return;
    rows.sort((a, b) => {
      const ca = a.cells[colIdx], cb = b.cells[colIdx];
      const sa = ca ? (ca.dataset.uxSortVal ?? ca.textContent.trim()) : '';
      const sb = cb ? (cb.dataset.uxSortVal ?? cb.textContent.trim()) : '';
      const na = _parseNumCell(sa), nb = _parseNumCell(sb);
      let cmp = 0;
      if (Number.isFinite(na) && Number.isFinite(nb) && sa.length < 24 && sb.length < 24) {
        cmp = na - nb;
      } else {
        cmp = String(sa).localeCompare(String(sb), 'fa');
      }
      return asc ? cmp : -cmp;
    });
    rows.forEach((tr) => tbody.appendChild(tr));
  }

  function _enhanceTable(cfg) {
    const tbodyId = cfg.id;
    const withToolbar = Boolean(cfg.toolbar);
    const nativeSearchId = cfg.nativeSearch || '';
    const insideWrap = Boolean(cfg.insideWrap);
    const tbody = $(tbodyId);
    if (!tbody) return;
    const table = tbody.closest('table');
    if (!table || table.dataset.uxEnhanced === '1') return;
    table.dataset.uxEnhanced = '1';

    const dcrCols = _findDcrColIndices(table);
    const state = { onlyNg: false, query: '', sortCol: -1, sortAsc: false, ngBadge: null, countEl: null };

    const ths = table.querySelectorAll('thead th');
    ths.forEach((th, idx) => {
      const txt = (th.textContent || '').trim();
      if (!txt || th.querySelector('input[type="checkbox"]')) return;
      th.classList.add('ux-sortable');
      th.title = 'کلیک برای مرتب‌سازی صعودی/نزولی';
      th.addEventListener('click', () => {
        if (state.sortCol === idx) state.sortAsc = !state.sortAsc;
        else { state.sortCol = idx; state.sortAsc = !dcrCols.includes(idx); }
        ths.forEach((h) => h.classList.remove('ux-sort-asc', 'ux-sort-desc'));
        th.classList.add(state.sortAsc ? 'ux-sort-asc' : 'ux-sort-desc');
        _sortTbody(tbody, idx, state.sortAsc);
      });
    });

    if (withToolbar) {
      const nativeInp = nativeSearchId ? $(nativeSearchId) : null;
      if (nativeInp && nativeInp.parentElement) {
        // حالت تمیز بدون کادر جست‌وجوی تکراری: تزریق دکمه فشرده «فقط NGها» کنار همان کادر جست‌وجوی بومی
        const grp = document.createElement('span');
        grp.className = 'ux-ng-inline';
        grp.innerHTML = `
          <button type="button" class="ux-ng-btn" title="نمایش صرفاً ردیف‌های NG / نیازمند اصلاح">
            <span>فقط NGها</span>
            <span class="ux-ng-cnt no-ng">0</span>
          </button>
          <span class="ux-tbl-count" style="margin-right:0;"></span>
        `;
        const ngBtn = grp.querySelector('.ux-ng-btn');
        state.ngBadge = grp.querySelector('.ux-ng-cnt');
        state.countEl = grp.querySelector('.ux-tbl-count');
        ngBtn.addEventListener('click', () => {
          state.onlyNg = !state.onlyNg;
          ngBtn.classList.toggle('active', state.onlyNg);
          _applyTableFilter(tbody, state);
        });
        nativeInp.parentElement.insertBefore(grp, nativeInp.nextSibling);
      } else {
        const wrap = table.parentElement;
        if (wrap) {
          const bar = document.createElement('div');
          bar.className = 'ux-tbl-bar' + (insideWrap ? ' ux-tbl-bar-inside' : '');
          bar.innerHTML = `
            <button type="button" class="ux-ng-btn" title="نمایش صرفاً ردیف‌های NG / نیازمند اصلاح">
              <span>فقط NGها</span>
              <span class="ux-ng-cnt no-ng">0</span>
            </button>
            <input type="text" class="ux-tbl-search" placeholder="فیلتر سریع ردیف‌ها..." />
            <span class="ux-tbl-count">خالی</span>
          `;
          const ngBtn = bar.querySelector('.ux-ng-btn');
          state.ngBadge = bar.querySelector('.ux-ng-cnt');
          state.countEl = bar.querySelector('.ux-tbl-count');
          const qInp = bar.querySelector('.ux-tbl-search');

          ngBtn.addEventListener('click', () => {
            state.onlyNg = !state.onlyNg;
            ngBtn.classList.toggle('active', state.onlyNg);
            _applyTableFilter(tbody, state);
          });
          qInp.addEventListener('input', () => {
            state.query = qInp.value;
            _applyTableFilter(tbody, state);
          });
          if (insideWrap) wrap.insertBefore(bar, table);
          else if (wrap.parentElement) wrap.parentElement.insertBefore(bar, wrap);
        }
      }
    }

    let _busyObs = false;
    const refresh = () => {
      if (_busyObs) return;
      _busyObs = true;
      try {
        _decorateDcrCells(tbody, dcrCols);
        _applyTableFilter(tbody, state);
      } finally {
        _busyObs = false;
      }
    };
    const obs = new MutationObserver(refresh);
    obs.observe(tbody, { childList: true });
    refresh();
  }

  function enhanceAllTables() {
    TABLE_TARGETS.forEach((t) => _enhanceTable(t));
  }

  // =========================================================================
  // ۴. نوار مسیر زنده (Context Breadcrumb) + نشانگر تغییرات ذخیره‌نشده (● Unsaved) + ESC سراسری مودال‌ها
  // =========================================================================
  const PAGE_META = {
    connect:        { grp: 'مدل و نمای سازه', title: 'اتصال ETABS و نگاشت بارها' },
    preprocessor:   { grp: 'مدل و نمای سازه', title: 'پیش‌پردازش، مقاطع و کلونر ۲۸۰۰' },
    floorplan:      { grp: 'مدل و نمای سازه', title: 'ویوپورت 3D و پلان 2D کل سازه' },
    design:         { grp: 'اتصالات قاب',     title: 'اتصالات قاب صلب و مفصلی' },
    scwb:           { grp: 'اتصالات قاب',     title: 'کنترل ستون قوی - تیر ضعیف (SCWB)' },
    panelzone:      { grp: 'اتصالات قاب',     title: 'چشمه اتصال و ورق پیوستگی' },
    bracing:        { grp: 'اتصالات قاب',     title: 'مهاربندهای لرزه‌ای و ورق گاست' },
    beambracing:    { grp: 'اتصالات قاب',     title: 'مهار جانبی تیرها (Fly-Brace)' },
    staircase:      { grp: 'اعضای ویژه',      title: 'طراحی راه‌پله فولادی' },
    composite:      { grp: 'اعضای ویژه',      title: 'سقف مختلط و ستون CFT' },
    baseplate:      { grp: 'اعضای ویژه',      title: 'طراحی کف‌ستون (Base Plate)' },
    colsplice:      { grp: 'اعضای ویژه',      title: 'وصله ستون‌ها (Column Splice)' },
    standalone:     { grp: 'مستقل',           title: 'استودیوی تکی و کنترل ناظر' },
    'custom-types': { grp: 'مستقل',           title: 'تیپ‌بندی دستی روی پلان (۸ خانواده)' },
    bom:            { grp: 'خروجی و BIM',     title: 'لیستوفر BOM، شیت برش، DXF و Word' },
    tekla:          { grp: 'خروجی و BIM',     title: 'لینک بومی Tekla Structures و IFC4' },
  };
  let _curPageKey = 'connect';
  let _curSubLabel = '';

  function updateBreadcrumb(pageKey = null, subLabel = null) {
    if (pageKey) {
      _curPageKey = pageKey;
      // خواندن خودکار زیرتب فعال در صفحه جدید (اگر وجود داشته باشد)
      const pgEl = $('page-' + pageKey);
      const actSub = pgEl && pgEl.querySelector('.subtabs > .subtab-btn.active');
      _curSubLabel = actSub ? actSub.textContent.trim() : '';
    }
    if (typeof subLabel === 'string') _curSubLabel = subLabel;
    const trail = $('uxBcTrail');
    if (!trail) return;
    const meta = PAGE_META[_curPageKey] || { grp: 'محیط کار', title: _curPageKey };
    const mdl = ($('badgeTitle') && $('badgeTitle').textContent && $('badgeTitle').textContent !== 'بدون مدل')
      ? $('badgeTitle').textContent
      : 'SteelConnPro';
    const subPart = _curSubLabel ? `<span class="ux-bc-sep">‹</span><span class="ux-bc-sub">${_curSubLabel}</span>` : '';
    trail.innerHTML = `<span class="ux-bc-mdl ltr">${mdl}</span><span class="ux-bc-sep">‹</span><span class="ux-bc-grp">${meta.grp}</span><span class="ux-bc-sep">‹</span><strong>${meta.title}</strong>${subPart}`;
  }

  function setDirty(isDirty, sourceLabel = '') {
    const pill = $('uxBcDirty');
    if (!pill) return;
    if (isDirty) {
      pill.style.display = 'inline-flex';
      pill.textContent = sourceLabel ? `● ذخیره نشده (${sourceLabel})` : '● تغییرات ذخیره‌نشده';
    } else {
      pill.style.display = 'none';
    }
  }

  function _bindCustomEditorDirtyTracker() {
    const slot = $('ctSpecEditorSlot');
    if (!slot || slot.dataset.uxDirtyBound === '1') return;
    slot.dataset.uxDirtyBound = '1';
    const markEditorDirty = (dirty) => {
      setDirty(dirty, 'ادیتور تیپ دستی');
      slot.querySelectorAll('button').forEach((btn) => {
        if ((btn.textContent || '').includes('ذخیره جزئیات تیپ') || (btn.textContent || '').includes('ذخیره تیپ')) {
          btn.classList.toggle('ux-btn-dirty', dirty);
        }
      });
    };
    slot.addEventListener('input', (e) => {
      if (e.target && e.target.matches('input, select, textarea')) markEditorDirty(true);
    });
    slot.addEventListener('change', (e) => {
      if (e.target && e.target.matches('input, select, textarea')) markEditorDirty(true);
    });
    slot.addEventListener('click', (e) => {
      const btn = e.target && e.target.closest('button');
      if (btn && ((btn.textContent || '').includes('ذخیره جزئیات تیپ') || (btn.textContent || '').includes('ذخیره تیپ'))) {
        setTimeout(() => markEditorDirty(false), 180);
      }
    });
    // وقتی تیپ جدید رندر می‌شود (بازنویسی کل slot)، حالت Unsaved پاک شود
    const obs = new MutationObserver(() => setDirty(false));
    obs.observe(slot, { childList: true });
  }

  function _bindGlobalModalEsc() {
    window.addEventListener('keydown', (e) => {
      if (e.key !== 'Escape') return;
      const sd = $('sdReviewModal');
      if (sd && sd.classList.contains('open')) {
        if (window.App && App.closeSectionReview) App.closeSectionReview();
        else sd.classList.remove('open');
        return;
      }
      const st = $('stPlanModal');
      if (st && st.classList.contains('open')) {
        if (window.StairUI && StairUI.closePlanModal) StairUI.closePlanModal();
        else st.classList.remove('open');
        return;
      }
      const dg = $('diagModal');
      if (dg && dg.classList.contains('open')) {
        dg.classList.remove('open');
      }
    });
  }

  // =========================================================================
  // ۵. دستگیره کشیدنی تغییر عرض پنل‌ها (Resizable Split Panes — RTL + localStorage)
  // =========================================================================
  const SPLIT_SPECS = [
    { key: 'rigid',        sel: '#des-rigid > .grid-5-7',       defPct: 42 },
    { key: 'floorplan',    sel: '#etabsSplitHost',              defPct: 46 },
    { key: 'custom_types', sel: '#page-custom-types .ct-workspace', defPct: 60 },
    { key: 'bracing',      sel: '#br-tab-types .br-workspace',  defPct: 48 },
    { key: 'scwb',         sel: '#page-scwb > .grid-5-7',       defPct: 42 },
    { key: 'panelzone',    sel: '#page-panelzone > .grid-5-7',  defPct: 42 },
    { key: 'standalone',   sel: '#page-standalone .card > div[style*="grid-template-columns"]', defPct: 48 },
  ];
  const _splitHosts = [];

  function _applySplitPct(host, pct) {
    const cl = Math.max(24, Math.min(76, Number(pct) || 50));
    host.style.gridTemplateColumns = `${cl.toFixed(1)}% 8px minmax(0, 1fr)`;
  }

  function _notifySplitResize() {
    window.dispatchEvent(new Event('resize'));
    if (window.Building3D && typeof Building3D.resize === 'function') {
      try { Building3D.resize(); } catch (_e) {}
    }
    if (window.CustomTypesUI && $('page-custom-types')?.classList.contains('active') && typeof CustomTypesUI.drawPlan === 'function') {
      try { CustomTypesUI.drawPlan(); } catch (_e) {}
    }
  }

  function _makeResizableSplit(spec) {
    const host = document.querySelector(spec.sel);
    if (!host || host.dataset.uxSplitInit === '1') return;
    const kids = Array.from(host.children).filter((el) => !el.classList.contains('ux-splitter'));
    if (kids.length !== 2) return;
    host.dataset.uxSplitInit = '1';
    host.classList.add('ux-split-grid');
    kids.forEach((k) => { k.style.minWidth = '0'; });

    const handle = document.createElement('div');
    handle.className = 'ux-splitter';
    handle.setAttribute('role', 'separator');
    handle.setAttribute('aria-orientation', 'vertical');
    handle.title = 'کشیدن برای تغییر عرض پنل‌ها | دابل‌کلیک = بازنشانی پیش‌فرض';
    handle.innerHTML = '<span class="ux-splitter-grip"></span>';
    host.insertBefore(handle, kids[1]);

    const lsKey = 'steelconnpro_v2_split_' + spec.key;
    let savedPct = spec.defPct;
    try {
      const raw = window.localStorage && window.localStorage.getItem(lsKey);
      const parsed = parseFloat(raw);
      if (Number.isFinite(parsed) && parsed >= 24 && parsed <= 76) savedPct = parsed;
    } catch (_e) {}
    _applySplitPct(host, savedPct);
    _splitHosts.push({ host, spec, lsKey });

    let dragging = false;
    let rafPending = false;

    const onMove = (ev) => {
      if (!dragging) return;
      const rect = host.getBoundingClientRect();
      if (rect.width < 120) return;
      const isRtl = getComputedStyle(host).direction === 'rtl';
      const rawPx = isRtl ? (rect.right - ev.clientX) : (ev.clientX - rect.left);
      const pct = Math.max(24, Math.min(76, (rawPx / rect.width) * 100));
      _applySplitPct(host, pct);
      try { if (window.localStorage) window.localStorage.setItem(lsKey, pct.toFixed(1)); } catch (_e) {}
      if (!rafPending) {
        rafPending = true;
        requestAnimationFrame(() => {
          rafPending = false;
          _notifySplitResize();
        });
      }
    };

    const onUp = () => {
      if (!dragging) return;
      dragging = false;
      handle.classList.remove('dragging');
      document.body.classList.remove('ux-resizing');
      window.removeEventListener('pointermove', onMove);
      window.removeEventListener('pointerup', onUp);
      _notifySplitResize();
    };

    handle.addEventListener('pointerdown', (ev) => {
      ev.preventDefault();
      dragging = true;
      handle.classList.add('dragging');
      document.body.classList.add('ux-resizing');
      window.addEventListener('pointermove', onMove);
      window.addEventListener('pointerup', onUp);
    });

    handle.addEventListener('dblclick', () => {
      _applySplitPct(host, spec.defPct);
      try { if (window.localStorage) window.localStorage.removeItem(lsKey); } catch (_e) {}
      _notifySplitResize();
      showToast('نسبت عرض پنل‌ها به حالت پیش‌فرض بازگشت.', 'info', 1800);
    });
  }

  function initResizableSplitPanes() {
    SPLIT_SPECS.forEach(_makeResizableSplit);
  }

  function resetSplitPanes() {
    _splitHosts.forEach(({ host, spec, lsKey }) => {
      _applySplitPct(host, spec.defPct);
      try { if (window.localStorage) window.localStorage.removeItem(lsKey); } catch (_e) {}
    });
    _notifySplitResize();
  }

  function init() {
    _ensureToastStack();
    _bindGlobalShortcuts();
    _bindGlobalModalEsc();
    _bindCustomEditorDirtyTracker();
    initResizableSplitPanes();
    enhanceAllTables();
    updateBreadcrumb('connect');
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }

  return {
    showToast,
    openCommandPalette,
    closeCommandPalette,
    stepActiveStory,
    enhanceAllTables,
    updateBreadcrumb,
    setDirty,
    initResizableSplitPanes,
    resetSplitPanes,
  };
})();
