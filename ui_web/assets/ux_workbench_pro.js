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
          <input id="uxCmdInput" type="text" class="ux-cmd-input" placeholder="جستجوی صفحه، دستور مهندسی یا نام طبقه... (↑↓ انتخاب | Enter اجرا | Esc بستن)" autocomplete="off" />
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

  function _renderCmdResults(q) {
    const list = $('uxCmdList');
    if (!list) return;
    const terms = String(q || '').trim().toLowerCase().split(/\s+/).filter(Boolean);
    const catalog = _buildCommandCatalog();
    _cmdItems = catalog.filter((c) => {
      if (!terms.length) return true;
      const hay = `${c.label} ${c.keys} ${c.group} ${c.tag}`.toLowerCase();
      return terms.every((t) => hay.includes(t));
    }).slice(0, 18);
    _cmdIdx = 0;

    if (!_cmdItems.length) {
      list.innerHTML = '<div class="ux-cmd-empty">دستور یا طبقه‌ای با این عبارت یافت نشد.</div>';
      return;
    }

    let lastGrp = '';
    list.innerHTML = _cmdItems.map((c, idx) => {
      const grpHdr = (c.group !== lastGrp) ? `<div class="ux-cmd-grp">${c.group}</div>` : '';
      lastGrp = c.group;
      return `${grpHdr}<button class="ux-cmd-item${idx === 0 ? ' active' : ''}" data-cidx="${idx}">
        <span class="ux-cmd-lbl">${c.label}</span>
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

  function _applyTableFilter(tbody, state) {
    const rows = Array.from(tbody.rows);
    let visible = 0;
    let ngCount = 0;
    let realRows = 0;
    const q = String(state.query || '').trim().toLowerCase();
    rows.forEach((tr) => {
      if (tr.cells.length === 1 && tr.cells[0].colSpan > 1) return;
      realRows += 1;
      const isNg = _isRowNG(tr);
      if (isNg) ngCount += 1;
      const matchNg = !state.onlyNg || isNg;
      const matchQ = !q || (tr.textContent || '').toLowerCase().includes(q);
      const show = matchNg && matchQ;
      tr.style.display = show ? '' : 'none';
      if (show) visible += 1;
    });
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

  function init() {
    _ensureToastStack();
    _bindGlobalShortcuts();
    enhanceAllTables();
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
  };
})();
