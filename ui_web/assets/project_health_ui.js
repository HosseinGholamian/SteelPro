/* ui_web/assets/project_health_ui.js — فاز ۹-۴:
 *  نوار و داشبورد سلامت کل پروژه (Project Health Bar & Executive Readiness Hub):
 *   • بج زنده در نوار بالای Workbench (تعداد ماژول‌های اجراشده، اقلام NG و تناژ فولاد اتصالات)
 *   • پنجره اجرایی (Ctrl+H یا کلیک روی بج) شامل ۱۲ کارت وضعیت ماژول‌ها با میکروبار D/C و وزن
 *   • فهرست نقاط بحرانی (NG Hotspots) با پرش مستقیم به صفحه، تب و تیپ دقیق
 */
window.ProjectHealthUI = (() => {
  const $ = (id) => document.getElementById(id);
  let _lastData = null;
  let _modalOpen = false;
  let _refreshTimer = null;

  function _fmtWeight(kg) {
    const v = Number(kg || 0);
    if (v >= 1000) return `${(v / 1000).toFixed(2)} تن`;
    if (v > 0) return `${v.toFixed(0)} kg`;
    return '-';
  }

  function _ensureTopPill() {
    let pill = $('cadHealthPill');
    if (pill) return pill;
    const anchor = $('modelBadge');
    if (!anchor || !anchor.parentElement) return null;
    pill = document.createElement('button');
    pill.id = 'cadHealthPill';
    pill.type = 'button';
    pill.className = 'ph-top-pill ph-idle';
    pill.title = 'بازکردن داشبورد سلامت و آمادگی کل پروژه (Ctrl+H)';
    pill.innerHTML = '<span class="ph-dot"></span><span id="phTopTxt">🩺 سلامت پروژه: آماده</span>';
    pill.onclick = () => open();
    anchor.parentElement.insertBefore(pill, anchor.nextSibling);
    return pill;
  }

  function _updateTopPill(d) {
    const pill = _ensureTopPill();
    if (!pill || !d) return;
    const txt = $('phTopTxt');
    const act = Number(d.modules_active || 0);
    const tot = Number(d.modules_total || 12);
    const ng = Number(d.total_ng_items || 0);
    const wt = Number(d.estimated_weight_kg || 0);

    pill.classList.remove('ph-idle', 'ph-ok', 'ph-ng');
    if (act === 0) {
      pill.classList.add('ph-idle');
      if (txt) txt.textContent = d.has_model ? `🩺 سلامت: 0/${tot} ماژول` : '🩺 سلامت پروژه';
    } else if (ng > 0) {
      pill.classList.add('ph-ng');
      if (txt) txt.textContent = `🩺 ${act}/${tot} ماژول · ✖ ${ng} NG${wt > 0 ? ` · ⚖️ ${_fmtWeight(wt)}` : ''}`;
    } else {
      pill.classList.add('ph-ok');
      if (txt) txt.textContent = `🩺 ${act}/${tot} قبول ✔${wt > 0 ? ` · ⚖️ ${_fmtWeight(wt)}` : ''}`;
    }
  }

  function _ensureModal() {
    let m = $('phModal');
    if (m) return m;
    m = document.createElement('div');
    m.id = 'phModal';
    m.className = 'ph-backdrop';
    m.style.display = 'none';
    m.innerHTML = `
      <div class="ph-dialog" role="dialog" aria-label="Project Health Dashboard">
        <div class="ph-head">
          <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;">
            <strong style="font-size:14px;">🩺 داشبورد سلامت و آمادگی کل پروژه (Project Health Hub)</strong>
            <span id="phModelMeta" class="pill info ltr" style="font-size:10.5px;">-</span>
          </div>
          <div style="display:flex;align-items:center;gap:6px;">
            <button class="btn btn-sm btn-outline" onclick="ProjectHealthUI.refresh(true)">🔄 بروزرسانی</button>
            <button class="btn btn-sm btn-outline" onclick="ProjectHealthUI.close()">✕ بستن (ESC)</button>
          </div>
        </div>
        <div id="phBody" class="ph-body"></div>
      </div>
    `;
    m.addEventListener('mousedown', (e) => {
      if (e.target === m) close();
    });
    document.body.appendChild(m);
    return m;
  }

  function _jumpToModule(page, subTab) {
    close();
    if (window.CadWorkbench && typeof CadWorkbench.openPage === 'function') {
      CadWorkbench.openPage(page);
      if (subTab && page === 'design' && typeof CadWorkbench.openDesignTab === 'function') {
        setTimeout(() => CadWorkbench.openDesignTab(subTab), 30);
      }
    } else {
      const btn = document.querySelector(`[data-page="${page}"]`);
      if (btn) btn.click();
    }
  }

  function jumpToHotspot(moduleId, itemId, page, subTab, category) {
    _jumpToModule(page, subTab);
    setTimeout(() => {
      try {
        if (moduleId === 'rigid' && window.App && App.selectType) {
          App.selectType(itemId);
        } else if (moduleId === 'custom_types' && window.CustomTypesUI && CustomTypesUI.jumpToType) {
          CustomTypesUI.jumpToType(category, itemId);
        } else if (moduleId === 'bracing' && window.BracingUI && BracingUI.selectType) {
          BracingUI.selectType(itemId);
        } else if (moduleId === 'base_plate' && window.BasePlateUI && BasePlateUI.selectType) {
          BasePlateUI.selectType(itemId);
        } else if (moduleId === 'col_splice' && window.ColumnSpliceUI && ColumnSpliceUI.selectType) {
          ColumnSpliceUI.selectType(itemId);
        }
      } catch (_e) {}
    }, 110);
  }

  function _renderModal(d) {
    const body = $('phBody');
    if (!body || !d) return;
    if ($('phModelMeta')) {
      $('phModelMeta').textContent = d.has_model
        ? `${d.model_name} | B:${d.beams_total} C:${d.columns_total} Br:${d.braces_total} St:${d.stories_count}`
        : 'مدلی بارگذاری نشده';
    }

    const ngCls = d.total_ng_items > 0 ? 'bad' : (d.modules_active > 0 ? 'ok' : 'info');
    const dcrCls = d.overall_max_dcr > 1.001 ? 'bad' : (d.overall_max_dcr >= 0.85 ? 'warn' : 'ok');

    const kpisHtml = `
      <div class="ph-kpis">
        <div class="ph-kpi">
          <div class="ph-kpi-lbl">آمادگی ماژول‌ها</div>
          <div class="ph-kpi-val ltr">${d.modules_active} / ${d.modules_total} <small>(${d.readiness_pct}%)</small></div>
        </div>
        <div class="ph-kpi">
          <div class="ph-kpi-lbl">ماژول‌های قبول / NG</div>
          <div class="ph-kpi-val"><span style="color:#22c55e;">${d.modules_ok} ✔</span> / <span style="color:${d.modules_ng > 0 ? '#ef4444' : 'var(--muted)'};">${d.modules_ng} ✖</span></div>
        </div>
        <div class="ph-kpi">
          <div class="ph-kpi-lbl">مجموع اقلام NG کل</div>
          <div class="ph-kpi-val"><span class="pill ${ngCls}" style="font-size:13px;padding:2px 10px;">${d.total_ng_items}</span></div>
        </div>
        <div class="ph-kpi">
          <div class="ph-kpi-lbl">حداکثر D/C پروژه</div>
          <div class="ph-kpi-val"><span class="pill ${dcrCls} ltr" style="font-size:13px;padding:2px 10px;">${Number(d.overall_max_dcr || 0).toFixed(3)}</span></div>
        </div>
        <div class="ph-kpi">
          <div class="ph-kpi-lbl">برآورد فولاد اتصالات</div>
          <div class="ph-kpi-val ltr" style="color:#38bdf8;">⚖️ ${_fmtWeight(d.estimated_weight_kg)}</div>
        </div>
      </div>
    `;

    const cardsHtml = (d.modules || []).map((m) => {
      const stCls = m.status === 'OK' ? 'ph-card-ok' : (m.status === 'NG' ? 'ph-card-ng' : 'ph-card-idle');
      const pill = m.status === 'OK'
        ? '<span class="pill ok">✔ OK</span>'
        : (m.status === 'NG' ? `<span class="pill bad">✖ ${m.ng_count} NG</span>` : '<span class="pill info">⏳ آماده</span>');
      const pct = m.ran ? Math.min(100, Math.max(4, Math.round(Number(m.max_dcr || 0) * 100))) : 0;
      const barCls = m.max_dcr > 1.001 ? 'ux-dcr-bad' : (m.max_dcr >= 0.85 ? 'ux-dcr-warn' : 'ux-dcr-ok');
      const safePage = String(m.page || '').replace(/'/g, '');
      const safeSub = String(m.sub_tab || '').replace(/'/g, '');
      return `
        <button type="button" class="ph-card ${stCls}" onclick="ProjectHealthUI.jumpToModule('${safePage}','${safeSub}')">
          <div class="ph-card-top">
            <strong class="ph-card-title">${m.title_fa}</strong>
            ${pill}
          </div>
          <div class="ph-card-sub">${m.subtitle || '-'}</div>
          <div class="ph-card-foot">
            <span class="ltr">${m.ran ? `OK: ${m.ok_count}/${m.total}` : 'کلیک برای اجرا ←'}</span>
            ${m.weight_kg > 0 ? `<span class="ltr" style="color:#38bdf8;">⚖️ ${_fmtWeight(m.weight_kg)}</span>` : ''}
            ${m.ran ? `<span class="ltr" style="font-weight:700;">D/C=${Number(m.max_dcr).toFixed(2)}</span>` : ''}
          </div>
          ${m.ran ? `<div class="ph-card-bar"><div class="${barCls}" style="width:${pct}%;height:100%;"></div></div>` : ''}
        </button>
      `;
    }).join('');

    const hs = d.ng_hotspots || [];
    const hotspotsHtml = hs.length ? `
      <div class="ph-hot-wrap">
        <div class="ph-hot-title">🔥 نقاط بحرانی NG برای اصلاح فوری (کلیک = پرش مستقیم به تیپ):</div>
        <div class="ph-hot-list">
          ${hs.map((h) => {
            const args = [h.module_id, h.item_id, h.page, h.sub_tab || '', h.category || '']
              .map((s) => `'${String(s || '').replace(/'/g, '')}'`).join(',');
            return `<button type="button" class="ph-hot-chip" onclick="ProjectHealthUI.jumpToHotspot(${args})">
              <span class="ph-hot-mod">${h.module_fa}</span>
              <strong class="ltr">${h.label}</strong>
              <span class="pill bad ltr" style="font-size:10px;">D/C=${h.dcr}</span>
            </button>`;
          }).join('')}
        </div>
      </div>
    ` : (d.modules_active > 0
      ? '<div class="ph-all-ok">✔ در تمام ماژول‌های اجراشده هیچ مورد NG بحرانی ثبت نشده است.</div>'
      : '<div class="ph-all-idle">روی هر کارت کلیک کنید تا ماژول مربوطه باز شود و پس از طراحی، وضعیت آن خودکار اینجا به‌روز می‌شود.</div>');

    body.innerHTML = `${kpisHtml}<div class="ph-grid">${cardsHtml}</div>${hotspotsHtml}`;
  }

  async function refresh(silentToast = false) {
    if (!window.pywebview || !window.pywebview.api || !window.pywebview.api.get_project_health_summary) {
      return null;
    }
    try {
      const resp = await window.pywebview.api.get_project_health_summary();
      if (resp && resp.ok && resp.data) {
        _lastData = resp.data;
        _updateTopPill(_lastData);
        if (_modalOpen) _renderModal(_lastData);
        if (silentToast && window.App && App.toast) {
          App.toast(`سلامت پروژه بروزرسانی شد (${_lastData.modules_active}/${_lastData.modules_total} ماژول فعال)`, 'info');
        }
        return _lastData;
      }
    } catch (_e) {}
    return null;
  }

  function scheduleRefresh(delayMs = 350) {
    clearTimeout(_refreshTimer);
    _refreshTimer = setTimeout(() => { refresh(false); }, delayMs);
  }

  async function open() {
    const m = _ensureModal();
    _modalOpen = true;
    m.style.display = 'flex';
    const d = await refresh(false);
    if (d) _renderModal(d);
    else if (_lastData) _renderModal(_lastData);
  }

  function close() {
    const m = $('phModal');
    if (m) m.style.display = 'none';
    _modalOpen = false;
  }

  function init() {
    _ensureTopPill();
    window.addEventListener('keydown', (e) => {
      if (e.ctrlKey && !e.altKey && (e.key === 'h' || e.key === 'H')) {
        e.preventDefault();
        if (_modalOpen) close();
        else open();
      } else if (e.key === 'Escape' && _modalOpen) {
        close();
      }
    });
    window.addEventListener('pywebviewready', () => scheduleRefresh(600));
    // هر بار کاربر روی دکمه‌های عملیات یا تب‌ها کلیک کند پس از اجرای API بج بالا را سبک رفرش کن
    document.addEventListener('click', (e) => {
      if (e.target && e.target.closest('button.btn-primary, button.btn-success, button.btn-warn')) {
        scheduleRefresh(1200);
      }
    }, true);
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }

  return {
    open,
    close,
    refresh,
    scheduleRefresh,
    jumpToModule: _jumpToModule,
    jumpToHotspot,
  };
})();
