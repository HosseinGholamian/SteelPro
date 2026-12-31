/* ui_web/assets/cad_workbench.js — کنترلر ریبون Tekla/Revit + Quick Launch + Side Pane Rail */
window.CadWorkbench = (() => {
  const $ = (id) => document.getElementById(id);

  const PAGE_TO_RTAB = {
    connect: 'rtab-model',
    preprocessor: 'rtab-model',
    floorplan: 'rtab-model',
    design: 'rtab-conn',
    scwb: 'rtab-conn',
    panelzone: 'rtab-conn',
    bracing: 'rtab-special',
    beambracing: 'rtab-special',
    staircase: 'rtab-special',
    composite: 'rtab-special',
    baseplate: 'rtab-special',
    colsplice: 'rtab-special',
    bom: 'rtab-export',
    tekla: 'rtab-export',
    standalone: 'rtab-standalone',
    'custom-types': 'rtab-standalone',
  };

  const QUICK_COMMANDS = [
    { label: 'تیپ‌بندی دستی روی پلان و کنترل نقشه (Plan Typifier — Check / Tekla)', keys: 'custom types plan typifier تیپ بندی پلان نقشه مصوب کنترل', tag: 'PLAN', run: () => openPage('custom-types') },
    { label: 'استودیوی طراحی و کنترل تکی ناظر (بدون ETABS — کل ۱۰ ماژول)', keys: 'standalone manual check ناظر کنترل تکی بدون ایتبس', tag: 'CHECK', run: () => openStandalone('RIGID_MOMENT') },
    { label: 'اتصال به ETABS و نگاشت بارها', keys: 'etabs connect load mapping اتصال بار', tag: 'MODEL', run: () => openPage('connect') },
    { label: 'بارگذاری Snapshot آفلاین (JSON)', keys: 'snapshot json open load باز کردن', tag: 'FILE', run: () => { openPage('connect'); if (window.App) App.loadSnapshot(); } },
    { label: 'Pre-Processor و کلونر استاندارد ۲۸۰۰', keys: 'preprocessor 2800 clone کلونر پیش پردازش', tag: 'MODEL', run: () => openPage('preprocessor') },
    { label: 'ویوپورت دوقسمتی 2D Plan + 3D کل سازه (ETABS)', keys: '3d 2d plan view floorplan پلان سه بعدی', tag: 'VIEW', run: () => openViewportMode('both') },
    { label: 'نمای تمام‌صفحه 3D کل ساختمان', keys: '3d full building model سه بعدی کل سازه', tag: 'VIEW', run: () => openViewportMode('3d') },
    { label: 'اتصالات صلب (RBS / BFP / WFP / درختی)', keys: 'rigid rbs bfp wfp moment صلب گیردار', tag: 'CONN', run: () => openDesignTab('des-rigid') },
    { label: 'اتصالات مفصلی جوشی و پیچی (S2L / SSKW / SEAT)', keys: 'simple bolted welded shear مفصلی جوشی پیچی', tag: 'CONN', run: () => openDesignTab('des-simple') },
    { label: 'ستون قوی – تیر ضعیف (SCWB)', keys: 'scwb column beam ستون قوی تیر ضعیف', tag: 'SEISMIC', run: () => openPage('scwb') },
    { label: 'چشمه اتصال و ورق پیوستگی (Panel Zone)', keys: 'panel zone doubler continuity چشمه اتصال مضاعف', tag: 'SEISMIC', run: () => openPage('panelzone') },
    { label: 'مهاربندها، ورق گاست و تیر پیوند EBF', keys: 'brace bracing gusset ebf cbf مهاربند گاست پیوند', tag: 'SPECIAL', run: () => openPage('bracing') },
    { label: 'مهار جانبی تیرها (Fly-Brace)', keys: 'fly brace lateral مهار جانبی تیر', tag: 'SPECIAL', run: () => openPage('beambracing') },
    { label: 'طراحی راه‌پله فولادی (شمشیری / باکس)', keys: 'stair staircase راه پله راهپله پله', tag: 'SPECIAL', run: () => openPage('staircase') },
    { label: 'اعضای مختلط سقف، عرشه فولادی و ستون CFT', keys: 'composite cft slab deck stud سقف مختلط گل میخ', tag: 'SPECIAL', run: () => openPage('composite') },
    { label: 'طراحی کف‌ستون (Base Plate / میل‌مهار / کلید برشی)', keys: 'base plate anchor shear key بیس پلیت کف ستون میل مهار', tag: 'BASE', run: () => openPage('baseplate') },
    { label: 'طراحی و تیپ‌بندی وصله ستون‌ها (CJP / پوششی / کله‌قندی ۱:۶)', keys: 'column splice cjp taper وصله ستون کله قندی', tag: 'SPLICE', run: () => openPage('colsplice') },
    { label: 'لیستوفر BOM، شیت برش CNC و خروجی‌ها', keys: 'bom nesting cutmap لیستوفر برش', tag: 'EXPORT', run: () => openPage('bom') },
    { label: 'لینک بومی Tekla Structures (ارسال سریع و انتخاب اجزا)', keys: 'tekla bim api تکلا ارسال', tag: 'BIM', run: () => openPage('tekla') },
    { label: 'خروجی نقشه اتوکد DXF / دفترچه Word / Excel', keys: 'dxf autocad word excel اتوکد ورد اکسل', tag: 'EXPORT', run: () => openPage('bom') },
    { label: 'تغییر تم روشن / تیره', keys: 'theme dark light تم روشن تیره', tag: 'UI', run: () => toggleThemeMode() },
  ];

  let storiesCache = [];
  let activeStory = '';
  let activeSideMode = 'explorer';
  const LS_PREFIX = 'steelconnpro_v2_';

  function _lsGet(key, fallback = '') {
    try {
      const v = window.localStorage && window.localStorage.getItem(LS_PREFIX + key);
      return (v === null || v === undefined) ? fallback : v;
    } catch (_e) { return fallback; }
  }

  function _lsSet(key, val) {
    try {
      if (window.localStorage) window.localStorage.setItem(LS_PREFIX + key, String(val));
    } catch (_e) {}
  }

  function _lsClearAll() {
    try {
      if (!window.localStorage) return;
      Object.keys(window.localStorage).forEach((k) => {
        if (k.startsWith(LS_PREFIX)) window.localStorage.removeItem(k);
      });
    } catch (_e) {}
  }

  function switchRibbonTab(rtabId) {
    document.querySelectorAll('.cad-rtab').forEach((b) => {
      b.classList.toggle('active', b.dataset.rtab === rtabId);
    });
    document.querySelectorAll('.cad-rpanel').forEach((p) => {
      p.classList.toggle('active', p.id === rtabId);
    });
    const rib = $('cadRibbon');
    if (rib && rib.classList.contains('ribbon-folded')) {
      rib.classList.remove('ribbon-folded');
      _lsSet('ribbon_folded', '0');
      setTimeout(() => { if (window.Building3D) Building3D.resize(); }, 40);
    }
  }

  function toggleRibbonFold() {
    const rib = $('cadRibbon');
    if (!rib) return;
    const folded = rib.classList.toggle('ribbon-folded');
    _lsSet('ribbon_folded', folded ? '1' : '0');
    setTimeout(() => {
      if (window.Building3D) Building3D.resize();
      window.dispatchEvent(new Event('resize'));
    }, 50);
  }

  function openPage(pageKey) {
    const targetBtn = document.querySelector(`.cad-ribbon .nav-btn[data-page="${pageKey}"]`)
      || document.querySelector(`.nav-btn[data-page="${pageKey}"]`);
    if (targetBtn) targetBtn.click();
  }

  function openViewportMode(mode) {
    openPage('floorplan');
    setTimeout(() => setEtabsSplitMode(mode || 'both'), 35);
  }

  function openDesignTab(paneId) {
    openPage('design');
    setTimeout(() => {
      const btn = document.querySelector(`#page-design .subtab-btn[onclick*="'${paneId}'"]`);
      if (btn) btn.click();
    }, 30);
  }

  function syncNavUI(pageKey) {
    if (pageKey) _lsSet('last_page', pageKey);
    document.querySelectorAll('.nav-btn, .cad-tree-btn').forEach((b) => {
      if (b.dataset.page) b.classList.toggle('active', b.dataset.page === pageKey);
    });
    const rt = PAGE_TO_RTAB[pageKey];
    if (rt) {
      document.querySelectorAll('.cad-rtab').forEach((b) => b.classList.toggle('active', b.dataset.rtab === rt));
      document.querySelectorAll('.cad-rpanel').forEach((p) => p.classList.toggle('active', p.id === rt));
    }
    if (pageKey === 'floorplan' && window.Building3D) {
      setTimeout(() => { Building3D.ensureLoaded(false); Building3D.resize(); }, 45);
    }
  }

  function openSidePane(mode) {
    const exp = $('cadExplorer');
    if (!exp) return;
    const isCollapsed = exp.classList.contains('collapsed');
    if (!isCollapsed && activeSideMode === mode) {
      toggleExplorer();
      return;
    }
    activeSideMode = mode;
    exp.classList.remove('collapsed');
    _lsSet('side_mode', mode);
    _lsSet('explorer_collapsed', '0');
    if ($('railBtnExplorer')) $('railBtnExplorer').classList.toggle('active', mode === 'explorer');
    if ($('railBtnStories')) $('railBtnStories').classList.toggle('active', mode === 'stories');
    if ($('cadPaneExplorer')) $('cadPaneExplorer').style.display = (mode === 'stories') ? 'none' : 'block';
    if ($('cadStoriesSec')) $('cadStoriesSec').open = true;
    if ($('cadExpTitle')) $('cadExpTitle').textContent = (mode === 'stories') ? 'Story Levels — طبقات' : 'Model Explorer';
    setTimeout(() => {
      if (window.Building3D) Building3D.resize();
      window.dispatchEvent(new Event('resize'));
    }, 180);
  }

  function toggleExplorer() {
    const exp = $('cadExplorer');
    if (!exp) return;
    const nowCollapsed = exp.classList.toggle('collapsed');
    _lsSet('explorer_collapsed', nowCollapsed ? '1' : '0');
    if (nowCollapsed) {
      if ($('railBtnExplorer')) $('railBtnExplorer').classList.remove('active');
      if ($('railBtnStories')) $('railBtnStories').classList.remove('active');
    } else {
      if ($('railBtnExplorer')) $('railBtnExplorer').classList.toggle('active', activeSideMode === 'explorer');
      if ($('railBtnStories')) $('railBtnStories').classList.toggle('active', activeSideMode === 'stories');
    }
    setTimeout(() => {
      if (window.Building3D) Building3D.resize();
      window.dispatchEvent(new Event('resize'));
    }, 180);
  }

  function setTheme(mode) {
    const isLight = (mode === 'light');
    _lsSet('theme', isLight ? 'light' : 'dark');
    document.body.classList.toggle('light', isLight);
    if ($('btnThemeLight')) $('btnThemeLight').classList.toggle('active', isLight);
    if ($('btnThemeDark')) $('btnThemeDark').classList.toggle('active', !isLight);
    if (window.Building3D) Building3D.syncTheme();
    if (window.CustomTypesUI && typeof CustomTypesUI.drawPlan === 'function') CustomTypesUI.drawPlan();
    if (window.CustomBPEditor && typeof CustomBPEditor.drawPreview === 'function') CustomBPEditor.drawPreview();
    if (window.CustomRigidEditor && typeof CustomRigidEditor.drawPreview === 'function') CustomRigidEditor.drawPreview();
    if (window.CustomSimpleWeldedEditor && typeof CustomSimpleWeldedEditor.drawPreview === 'function') CustomSimpleWeldedEditor.drawPreview();
    if (window.CustomSimpleBoltedEditor && typeof CustomSimpleBoltedEditor.drawPreview === 'function') CustomSimpleBoltedEditor.drawPreview();
    if (window.CustomMiscEditors && typeof CustomMiscEditors.drawPreview === 'function') CustomMiscEditors.drawPreview();
  }

  function toggleThemeMode() {
    setTheme(document.body.classList.contains('light') ? 'dark' : 'light');
  }

  function toggleFileMenu(ev) {
    if (ev) ev.stopPropagation();
    const m = $('cadFileMenu');
    if (m) m.classList.toggle('open');
  }

  function closeFileMenu() {
    const m = $('cadFileMenu');
    if (m) m.classList.remove('open');
  }

  function filterQuickLaunch(q) {
    const drop = $('cadQuickLaunchDrop');
    if (!drop) return;
    const term = String(q || '').trim().toLowerCase();
    const hits = QUICK_COMMANDS.filter((c) => !term || c.label.toLowerCase().includes(term) || c.keys.toLowerCase().includes(term)).slice(0, 9);
    if (!hits.length) {
      drop.classList.remove('open');
      return;
    }
    drop.innerHTML = hits.map((c, idx) => `<button class="cad-ql-item" data-qidx="${QUICK_COMMANDS.indexOf(c)}">
      <span>${c.label}</span><span class="cad-ql-tag">${c.tag}</span>
    </button>`).join('');
    drop.querySelectorAll('.cad-ql-item').forEach((el) => {
      el.addEventListener('mousedown', (e) => {
        e.preventDefault();
        const cmd = QUICK_COMMANDS[Number(el.dataset.qidx)];
        drop.classList.remove('open');
        if ($('cadQuickLaunch')) $('cadQuickLaunch').value = '';
        if (cmd && cmd.run) cmd.run();
      });
    });
    drop.classList.add('open');
  }

  function setEtabsSplitMode(mode) {
    if (mode) _lsSet('etabs_split_mode', mode);
    const host = $('etabsSplitHost');
    if (!host) return;
    host.classList.remove('mode-2d', 'mode-3d');
    if (mode === '2d') host.classList.add('mode-2d');
    if (mode === '3d') host.classList.add('mode-3d');
    ['btnSplitBoth', 'btnSplit2D', 'btnSplit3D'].forEach((id) => {
      if ($(id)) $(id).classList.remove('active');
    });
    const act = mode === '2d' ? 'btnSplit2D' : (mode === '3d' ? 'btnSplit3D' : 'btnSplitBoth');
    if ($(act)) $(act).classList.add('active');
    setTimeout(() => {
      if (window.Building3D) Building3D.resize();
      if (mode !== '3d' && window.App && typeof App.resetPlanZoom === 'function') {
        try { App.resetPlanZoom(); } catch (_) {}
      }
    }, 45);
  }

  function stepStory(delta) {
    const sel = $('selPlanStory');
    if (!sel || !sel.options.length) return;
    const nextIdx = Math.max(0, Math.min(sel.options.length - 1, sel.selectedIndex - delta));
    if (nextIdx === sel.selectedIndex) return;
    sel.selectedIndex = nextIdx;
    const stName = sel.value;
    if (window.App && typeof App.loadFloorPlan === 'function') App.loadFloorPlan(stName);
  }

  function populateStories(stories, currentStory = '') {
    storiesCache = Array.isArray(stories) ? stories : [];
    const listEl = $('cadStoryTreeList');
    const cntEl = $('cadStoryTreeCount');
    if (cntEl) cntEl.textContent = String(storiesCache.length);
    if (!listEl) return;
    if (!storiesCache.length) {
      listEl.innerHTML = '<div style="font-size:10.5px;color:var(--muted);padding:4px 6px;">مدلی بارگذاری نشده</div>';
      return;
    }
    listEl.innerHTML = storiesCache.map((s) => {
      const name = typeof s === 'string' ? s : s.name;
      const zTxt = (typeof s === 'object' && s.z_m !== undefined) ? `Z=${Number(s.z_m).toFixed(1)}m` : '';
      const act = name === (currentStory || activeStory) ? ' active' : '';
      const safe = String(name).replace(/'/g, "\\'");
      return `<button class="cad-story-item${act}" data-story="${name}" onclick="CadWorkbench.selectStory('${safe}')">
        <span>${name}</span><span style="opacity:0.65;font-size:9.5px;">${zTxt}</span>
      </button>`;
    }).join('');
  }

  function markActiveStory(storyName) {
    activeStory = storyName || '';
    document.querySelectorAll('.cad-story-item').forEach((el) => {
      el.classList.toggle('active', el.dataset.story === activeStory);
    });
    if ($('cadStatusStory')) $('cadStatusStory').textContent = activeStory ? `Story: ${activeStory}` : 'Story: -';
  }

  function selectStory(storyName) {
    activeStory = storyName;
    const floorPage = $('page-floorplan');
    if (!floorPage || !floorPage.classList.contains('active')) {
      openPage('floorplan');
    }
    const sel = $('selPlanStory');
    if (sel) sel.value = storyName;
    if (window.App && typeof App.loadFloorPlan === 'function') {
      App.loadFloorPlan(storyName);
    }
    markActiveStory(storyName);
  }

  function onModelLoaded(summary) {
    if (!summary) return;
    populateStories(summary.stories || [], (summary.stories && summary.stories[0]) || '');
    if ($('cadStatusCounts')) {
      $('cadStatusCounts').textContent = `B:${summary.beams_total || 0} | C:${summary.columns_total || 0} | Br:${summary.braces_total || 0} | St:${(summary.stories || []).length}`;
    }
    if (window.Building3D) Building3D.invalidate();
  }

  function init() {
    const dock = $('logDock');
    if (dock) dock.classList.add('collapsed');

    document.querySelectorAll('.cad-rtab').forEach((btn) => {
      btn.addEventListener('click', () => switchRibbonTab(btn.dataset.rtab));
    });

    document.querySelectorAll('.cad-tree-btn[data-page]').forEach((btn) => {
      btn.addEventListener('click', () => openPage(btn.dataset.page));
    });

    document.addEventListener('click', (e) => {
      if (!e.target.closest('.cad-file-wrap')) closeFileMenu();
      if (!e.target.closest('.cad-qlaunch-wrap')) {
        const d = $('cadQuickLaunchDrop');
        if (d) d.classList.remove('open');
      }
    });

    const ql = $('cadQuickLaunch');
    if (ql) {
      ql.addEventListener('keydown', (e) => {
        if (e.key === 'Escape') {
          const d = $('cadQuickLaunchDrop');
          if (d) d.classList.remove('open');
          ql.blur();
        } else if (e.key === 'Enter') {
          const first = document.querySelector('#cadQuickLaunchDrop .cad-ql-item');
          if (first) first.dispatchEvent(new MouseEvent('mousedown'));
        }
      });
    }

    window.addEventListener('keydown', (e) => {
      if (e.ctrlKey && (e.key === 'b' || e.key === 'B')) {
        e.preventDefault();
        toggleExplorer();
      } else if (e.ctrlKey && (e.key === 'k' || e.key === 'K')) {
        e.preventDefault();
        if (ql) { ql.focus(); filterQuickLaunch(ql.value); }
      }
    });

    // بازیابی خودکار چیدمان و تنظیمات محیط کار کاربر از localStorage (فاز ۹-۵)
    const savedTheme = _lsGet('theme', '');
    if (savedTheme === 'light' || savedTheme === 'dark') {
      setTheme(savedTheme);
    }
    if (_lsGet('ribbon_folded', '0') === '1' && $('cadRibbon')) {
      $('cadRibbon').classList.add('ribbon-folded');
    }
    const savedSide = _lsGet('side_mode', '');
    if (savedSide === 'stories' || savedSide === 'explorer') {
      activeSideMode = savedSide;
    }
    if (_lsGet('explorer_collapsed', '0') === '1' && $('cadExplorer')) {
      $('cadExplorer').classList.add('collapsed');
      if ($('railBtnExplorer')) $('railBtnExplorer').classList.remove('active');
      if ($('railBtnStories')) $('railBtnStories').classList.remove('active');
    }
    const savedSplit = _lsGet('etabs_split_mode', '');
    if (savedSplit === '2d' || savedSplit === '3d' || savedSplit === 'both') {
      setEtabsSplitMode(savedSplit);
    }
    const savedPage = _lsGet('last_page', '');
    if (savedPage && savedPage !== 'connect' && PAGE_TO_RTAB[savedPage]) {
      setTimeout(() => { openPage(savedPage); }, 60);
    }
  }

  function resetLayout() {
    _lsClearAll();
    setTheme('dark');
    if ($('cadRibbon')) $('cadRibbon').classList.remove('ribbon-folded');
    if ($('cadExplorer')) $('cadExplorer').classList.remove('collapsed');
    if ($('railBtnExplorer')) $('railBtnExplorer').classList.add('active');
    if ($('railBtnStories')) $('railBtnStories').classList.remove('active');
    setEtabsSplitMode('both');
    openPage('connect');
    if (window.App && App.toast) App.toast('↺ چیدمان محیط کار و تم به حالت پیش‌فرض بازنشانی شد.', 'info');
  }

  document.addEventListener('DOMContentLoaded', init);

  function openStandalone(modId) {
    openPage('standalone');
    if (window.StandaloneUI) StandaloneUI.onPageOpen(modId);
  }

  return { openStandalone,
    switchRibbonTab, toggleRibbonFold, openPage, openViewportMode, openDesignTab,
    syncNavUI, openSidePane, toggleExplorer, setTheme, toggleThemeMode,
    toggleFileMenu, closeFileMenu, filterQuickLaunch,
    setEtabsSplitMode, stepStory, populateStories, markActiveStory, selectStory, onModelLoaded, resetLayout,
  };
})();
