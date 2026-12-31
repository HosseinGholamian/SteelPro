/* ui_web/assets/project_health_ui.js — فاز ۹-۴ + فاز ۱۰-۱:
 *  نوار و داشبورد سلامت کل پروژه (Project Health Bar & Executive Readiness Hub):
 *   • بج زنده در نوار بالای Workbench + نشانگرهای زنده OK/NG روی تک‌تک آیتم‌های درخت مدل (Model Explorer)
 *   • پنجره اجرایی (Ctrl+H یا کلیک روی بج) شامل ۱۲ کارت وضعیت ماژول‌ها با میکروبار D/C و وزن
 *   • دکمه «▶ اجرای یک‌کلیکه کل طراحی‌ها (Run All Pipeline)» با نوار پیشرفت مرحله‌ای زنده
 *   • فهرست نقاط بحرانی (NG Hotspots) با پرش مستقیم به صفحه، زیرتب و تیپ دقیق (شامل صلب، مفصلی جوشی/پیچی، پیوسته، کف‌ستون، وصله، مهاربند و دستی)
 */
window.ProjectHealthUI = (() => {
  const $ = (id) => document.getElementById(id);
  let _lastData = null;
  let _modalOpen = false;
  let _refreshTimer = null;
  let _pipeRunning = false;
  let _pipeCancel = false;

  const PIPELINE_STEPS = [
    { id: 'rigid',         title: 'اتصالات صلب (WFP / BFP / RBS / درختی)' },
    { id: 'simple_welded', title: 'اتصالات مفصلی جوشی' },
    { id: 'simple_bolted', title: 'اتصالات مفصلی پیچی' },
    { id: 'continuous',    title: 'اتصال پیوسته تیر روی تیر (ALT1/ALT2)' },
    { id: 'base_plate',    title: 'طراحی کف‌ستون‌ها (Base Plate)' },
    { id: 'col_splice',    title: 'وصله ستون‌ها (Column Splice)' },
    { id: 'bracing',       title: 'مهاربندهای لرزه‌ای و ورق گاست' },
    { id: 'scwb',          title: 'کنترل ستون قوی - تیر ضعیف (SCWB)' },
    { id: 'panel_zone',    title: 'چشمه اتصال و ورق پیوستگی (Panel Zone)' },
    { id: 'beam_bracing',  title: 'مهار جانبی تیرها (Fly-Brace)' },
    { id: 'bom',           title: 'لیستوفر BOM و شیت برش CNC' },
  ];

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
    pill.title = 'بازکردن داشبورد سلامت، آمادگی و پایپ‌لاین یک‌کلیکه کل پروژه (Ctrl+H)';
    pill.innerHTML = '<span class="ph-dot"></span><span id="phTopTxt">🩺 سلامت پروژه</span>';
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
      if (txt) txt.textContent = d.has_model ? `🩺 0/${tot} ماژول` : '🩺 سلامت پروژه';
    } else if (ng > 0) {
      pill.classList.add('ph-ng');
      if (txt) txt.textContent = `🩺 ${act}/${tot} · ✖ ${ng} NG${wt > 0 ? ` · ${_fmtWeight(wt)}` : ''}`;
    } else {
      pill.classList.add('ph-ok');
      if (txt) txt.textContent = `🩺 ${act}/${tot} ✔${wt > 0 ? ` · ${_fmtWeight(wt)}` : ''}`;
    }
  }

  function _updateSidebarBadges(d) {
    if (!d || !Array.isArray(d.modules)) return;
    // تجمیع وضعیت ماژول‌ها بر اساس data-page در درخت مدل سمت راست
    const byPage = {};
    d.modules.forEach((m) => {
      const pg = m.page;
      if (!pg) return;
      if (!byPage[pg]) byPage[pg] = { ran: false, ng: 0, ok: 0, total: 0 };
      if (m.ran) {
        byPage[pg].ran = true;
        byPage[pg].ng += Number(m.ng_count || 0);
        byPage[pg].ok += Number(m.ok_count || 0);
        byPage[pg].total += Number(m.total || 0);
      }
    });

    document.querySelectorAll('.cad-tree-btn[data-page]').forEach((btn) => {
      const pg = btn.dataset.page;
      const info = byPage[pg];
      let chip = btn.querySelector('.ph-tree-st');
      if (!info || !info.ran) {
        if (chip) chip.remove();
        return;
      }
      if (!chip) {
        chip = document.createElement('span');
        chip.className = 'ph-tree-st';
        const badge = btn.querySelector('.cad-tree-badge');
        if (badge) btn.insertBefore(chip, badge);
        else btn.appendChild(chip);
      }
      if (info.ng > 0) {
        chip.className = 'ph-tree-st st-ng ltr';
        chip.textContent = `✖${info.ng}`;
        chip.title = `${info.ng} مورد NG از ${info.total}`;
      } else {
        chip.className = 'ph-tree-st st-ok';
        chip.textContent = '✔';
        chip.title = `کل ${info.total} مورد قبول`;
      }
    });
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
          <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
            <button id="phBtnRunAll" class="btn btn-sm btn-success" onclick="ProjectHealthUI.runAllPipeline()" title="اجرای خودکار و پی‌درپی کل ۱۱ ماژول طراحی و کنترل پروژه">🚀 اجرای یک‌کلیکه کل طراحی‌ها</button>
            <button class="btn btn-sm btn-primary" onclick="ProjectHealthUI.close();if(window.DeliverablesUI)DeliverablesUI.open()" title="تولید یکجای کل دفترچه‌ها، اکسل و DXF (Ctrl+E)">📦 بسته تحویل</button>
            <button id="phBtnPin" class="btn btn-sm btn-outline" onclick="ProjectHealthUI.pinBaseline()" title="ثبت وضعیت فعلی به‌عنوان مبنای مقایسه قبل/بعد (Design Snapshot Compare)">📌 پین مبنا</button>
            <button class="btn btn-sm btn-outline" onclick="ProjectHealthUI.refresh(true)">🔄 بروزرسانی</button>
            <button class="btn btn-sm btn-outline" onclick="ProjectHealthUI.close()">✕ بستن (ESC)</button>
          </div>
        </div>
        <div id="phPipeBox" class="ph-pipe-box" style="display:none;"></div>
        <div id="phBody" class="ph-body"></div>
      </div>
    `;
    m.addEventListener('mousedown', (e) => {
      if (e.target === m && !_pipeRunning) close();
    });
    document.body.appendChild(m);
    return m;
  }

  function _jumpToModule(page, subTab) {
    close();
    if (window.CadWorkbench && typeof CadWorkbench.openPage === 'function') {
      CadWorkbench.openPage(page);
      if (subTab && page === 'design' && typeof CadWorkbench.openDesignTab === 'function') {
        setTimeout(() => CadWorkbench.openDesignTab(subTab), 35);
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
        } else if (moduleId === 'simple_welded' && window.SimpleUI && SimpleUI.selectType) {
          SimpleUI.selectType(itemId);
        } else if (moduleId === 'simple_bolted' && window.SimpleBoltedUI && SimpleBoltedUI.selectType) {
          SimpleBoltedUI.selectType(itemId);
        } else if (moduleId === 'continuous' && window.ContinuousUI && ContinuousUI.selectType) {
          ContinuousUI.selectType(itemId);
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
    }, 130);
  }

  function _renderModal(d) {
    const body = $('phBody');
    if (!body || !d) return;
    if ($('phModelMeta')) {
      $('phModelMeta').textContent = d.has_model
        ? `${d.model_name} | B:${d.beams_total} C:${d.columns_total} Br:${d.braces_total} St:${d.stories_count}`
        : 'مدلی بارگذاری نشده';
    }
    const runBtn = $('phBtnRunAll');
    if (runBtn && !_pipeRunning) {
      runBtn.disabled = !d.has_model;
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
          <div class="ph-kpi-val"><span style="color:var(--success,#22c55e);">${d.modules_ok} ✔</span> / <span style="color:${d.modules_ng > 0 ? 'var(--danger,#ef4444)' : 'var(--muted)'};">${d.modules_ng} ✖</span></div>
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
          <div class="ph-kpi-val ltr" style="color:var(--accent,#38bdf8);">⚖️ ${_fmtWeight(d.estimated_weight_kg)}</div>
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
            ${m.weight_kg > 0 ? `<span class="ltr" style="color:var(--accent,#38bdf8);">⚖️ ${_fmtWeight(m.weight_kg)}</span>` : ''}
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
      : '<div class="ph-all-idle">روی «🚀 اجرای یک‌کلیکه کل طراحی‌ها» بزنید یا روی هر کارت کلیک کنید تا وضعیت کل پروژه به‌روز شود.</div>');

    const bdiff = d.baseline_diff;
    let diffHtml = '';
    if ($('phBtnPin')) {
      $('phBtnPin').textContent = (bdiff && bdiff.has_baseline) ? '📌 ثبت مبنای جدید' : '📌 پین مبنا';
    }
    if (bdiff && bdiff.has_baseline) {
      const ngD = Number(bdiff.delta_ng || 0);
      const wtD = Number(bdiff.delta_weight_kg || 0);
      const dcrD = Number(bdiff.delta_max_dcr || 0);
      const fmtSign = (n, suf = '') => `${n > 0 ? '+' : ''}${n}${suf}`;
      const ngCol = ngD < 0 ? 'var(--success,#22c55e)' : (ngD > 0 ? 'var(--danger,#ef4444)' : 'var(--muted)');
      const wtCol = wtD < -0.5 ? 'var(--success,#22c55e)' : (wtD > 0.5 ? 'var(--warn,#f59e0b)' : 'var(--muted)');
      const dcrCol = dcrD < -0.002 ? 'var(--success,#22c55e)' : (dcrD > 0.002 ? 'var(--danger,#ef4444)' : 'var(--muted)');
      const rowsDiff = (bdiff.module_diffs || []).map((md) => {
        const badge = md.status_tag === 'IMPROVED'
          ? '<span class="pill ok" style="font-size:9.5px;">بهبود ✔</span>'
          : (md.status_tag === 'REGRESSED' ? '<span class="pill bad" style="font-size:9.5px;">افت ✖</span>' : '<span class="pill info" style="font-size:9.5px;">تغییر</span>');
        return `<tr>
          <td>${md.title_fa}</td>
          <td class="num ltr">${md.before_ng} → <b>${md.after_ng}</b> (${fmtSign(md.delta_ng)})</td>
          <td class="num ltr">${md.before_dcr.toFixed(3)} → <b>${md.after_dcr.toFixed(3)}</b> (${fmtSign(md.delta_dcr.toFixed(3))})</td>
          <td class="num ltr">${_fmtWeight(md.before_weight_kg)} → <b>${_fmtWeight(md.after_weight_kg)}</b> (${fmtSign(md.delta_weight_kg, ' kg')})</td>
          <td>${badge}</td>
        </tr>`;
      }).join('');

      diffHtml = `
        <div class="ph-diff-box">
          <div class="ph-diff-head">
            <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
              <strong>⚖️ مقایسه با مبنا: ${bdiff.label}</strong>
              <span class="pill info ltr" style="font-size:10px;">ΔNG: <b style="color:${ngCol};">${fmtSign(ngD)}</b></span>
              <span class="pill info ltr" style="font-size:10px;">ΔMax D/C: <b style="color:${dcrCol};">${fmtSign(dcrD.toFixed(3))}</b></span>
              <span class="pill info ltr" style="font-size:10px;">Δوزن کل: <b style="color:${wtCol};">${fmtSign(wtD, ' kg')} (${fmtSign(bdiff.delta_weight_pct, '%')})</b></span>
            </div>
            <button type="button" class="btn btn-sm btn-outline" onclick="ProjectHealthUI.clearBaseline()">✕ حذف مبنا</button>
          </div>
          ${rowsDiff ? `<div class="table-wrap" style="max-height:150px;margin-top:6px;">
            <table>
              <thead><tr><th>ماژول تغییریافته</th><th>اقلام NG</th><th>Max D/C</th><th>وزن فولاد</th><th>نتیجه</th></tr></thead>
              <tbody>${rowsDiff}</tbody>
            </table>
          </div>` : '<div style="font-size:11px;color:var(--muted);margin-top:4px;">هنوز تغییری نسبت به مبنای ثبت‌شده ایجاد نشده است؛ پس از هر ویرایش دستی، Auto-Fix یا تغییر اتصال، تفاوت اینجا ثبت می‌شود.</div>'}
        </div>
      `;
    }

    body.innerHTML = `${kpisHtml}${diffHtml}<div class="ph-grid">${cardsHtml}</div>${hotspotsHtml}`;
  }

  function cancelPipeline() {
    _pipeCancel = true;
  }

  async function runAllPipeline() {
    if (_pipeRunning) return;
    if (!window.pywebview || !window.pywebview.api || !window.pywebview.api.run_pipeline_step) {
      if (window.App && App.toast) App.toast('ارتباط با هسته پایتون برقرار نیست.', 'err');
      return;
    }
    _pipeRunning = true;
    _pipeCancel = false;
    const box = $('phPipeBox');
    const runBtn = $('phBtnRunAll');
    if (runBtn) { runBtn.disabled = true; runBtn.textContent = '⏳ در حال اجرا...'; }
    const logLines = [];
    const tStart = performance.now();

    const drawProgress = (idx, curTitle, finished = false) => {
      if (!box) return;
      box.style.display = 'block';
      const pct = Math.round((idx / PIPELINE_STEPS.length) * 100);
      const sec = ((performance.now() - tStart) / 1000).toFixed(1);
      box.innerHTML = `
        <div class="ph-pipe-top">
          <span>${finished ? '✔ پایپ‌لاین طراحی کل پروژه تکمیل شد' : `⏳ گام ${Math.min(idx + 1, PIPELINE_STEPS.length)} از ${PIPELINE_STEPS.length}: ${curTitle}`}</span>
          <div style="display:flex;align-items:center;gap:8px;">
            <span class="ltr" style="font-size:11px;color:var(--muted);">${pct}% · ${sec}s</span>
            ${finished ? '' : '<button class="btn btn-sm btn-danger" onclick="ProjectHealthUI.cancelPipeline()">توقف</button>'}
          </div>
        </div>
        <div class="ph-pipe-track"><div class="ph-pipe-fill" style="width:${pct}%;"></div></div>
        <div class="ph-pipe-logs">${logLines.slice(-4).join('')}</div>
      `;
    };

    try {
      let okCnt = 0;
      for (let i = 0; i < PIPELINE_STEPS.length; i++) {
        if (_pipeCancel) {
          logLines.push('<div style="color:var(--warn);">⚠ اجرا توسط کاربر متوقف شد.</div>');
          break;
        }
        const st = PIPELINE_STEPS[i];
        drawProgress(i, st.title, false);
        const resp = await window.pywebview.api.run_pipeline_step(st.id);
        if (resp && resp.ok && resp.data) {
          const d = resp.data;
          if (d.step_ok) {
            okCnt += 1;
            logLines.push(`<div style="color:var(--success);">✔ ${st.title} (${d.elapsed_s}s) — ${d.message}</div>`);
            // همگام‌سازی فوری جدول و KPI صفحه مربوطه تا کلیک روی Hotspot یا بازکردن صفحه کاملاً پر باشد!
            try {
              const p = d.payload;
              if (p) {
                if ((st.id === 'rigid' || st.id === 'scwb' || st.id === 'panel_zone' || st.id === 'beam_bracing' || st.id === 'bom') && window.App && App.hydratePipelineData) {
                  App.hydratePipelineData(st.id, p);
                } else if (st.id === 'simple_welded' && window.SimpleUI && SimpleUI.applyData) {
                  SimpleUI.applyData(p);
                } else if (st.id === 'simple_bolted' && window.SimpleBoltedUI && SimpleBoltedUI.applyData) {
                  SimpleBoltedUI.applyData(p);
                } else if (st.id === 'continuous' && window.ContinuousUI && ContinuousUI.applyData) {
                  ContinuousUI.applyData(p);
                } else if (st.id === 'bracing' && window.BracingUI && BracingUI.applyData) {
                  BracingUI.applyData(p);
                } else if (st.id === 'base_plate' && window.BasePlateUI && BasePlateUI.onPageOpen) {
                  BasePlateUI.onPageOpen();
                } else if (st.id === 'col_splice' && window.ColumnSpliceUI && ColumnSpliceUI.onPageOpen) {
                  ColumnSpliceUI.onPageOpen();
                }
              }
            } catch (_he) {}
          } else {
            logLines.push(`<div style="color:var(--warn);">⚠ ${st.title} (${d.elapsed_s}s) — ${d.message}</div>`);
          }
          if (d.health) {
            _lastData = d.health;
            _updateTopPill(_lastData);
            _updateSidebarBadges(_lastData);
            if (_modalOpen) _renderModal(_lastData);
          }
        } else {
          logLines.push(`<div style="color:var(--danger);">✖ ${st.title} — ${(resp && resp.error) || 'خطا'}</div>`);
        }
      }
      drawProgress(PIPELINE_STEPS.length, '', true);
      const totSec = ((performance.now() - tStart) / 1000).toFixed(1);
      if (window.App && App.toast) {
        App.toast(`🚀 پایپ‌لاین کل پروژه تکمیل شد: ${okCnt}/${PIPELINE_STEPS.length} ماژول موفق در ${totSec} ثانیه`, okCnt === PIPELINE_STEPS.length ? 'ok' : 'warn');
      }
    } catch (err) {
      if (window.App && App.toast) App.toast(String(err), 'err');
    } finally {
      _pipeRunning = false;
      if (runBtn) { runBtn.disabled = false; runBtn.textContent = '🚀 اجرای یک‌کلیکه کل طراحی‌ها'; }
    }
  }

  async function pinBaseline(customLabel = '') {
    if (!window.pywebview || !window.pywebview.api || !window.pywebview.api.pin_project_baseline) return null;
    try {
      const r = await window.pywebview.api.pin_project_baseline(customLabel || '');
      if (r && r.ok && r.data) {
        if (r.data.health) {
          _lastData = r.data.health;
          _updateTopPill(_lastData);
          _updateSidebarBadges(_lastData);
          if (_modalOpen) _renderModal(_lastData);
        }
        if (window.App && App.toast) App.toast(`📌 مبنای مقایسه ثبت شد: ${r.data.label}`, 'ok');
        return r.data;
      }
    } catch (e) {
      if (window.App && App.toast) App.toast(String(e), 'err');
    }
    return null;
  }

  async function clearBaseline() {
    if (!window.pywebview || !window.pywebview.api || !window.pywebview.api.clear_project_baseline) return;
    try {
      const r = await window.pywebview.api.clear_project_baseline();
      if (r && r.ok && r.data && r.data.health) {
        _lastData = r.data.health;
        if (_modalOpen) _renderModal(_lastData);
        if (window.App && App.toast) App.toast('مبنای مقایسه حذف شد.', 'info');
      }
    } catch (_e) {}
  }

  async function openAndRunAll() {
    await open();
    runAllPipeline();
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
        _updateSidebarBadges(_lastData);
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
    if (_pipeRunning) return;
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
      } else if (e.key === 'Escape' && _modalOpen && !_pipeRunning) {
        close();
      }
    });
    window.addEventListener('pywebviewready', () => scheduleRefresh(600));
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
    runAllPipeline,
    cancelPipeline,
    openAndRunAll,
    pinBaseline,
    clearBaseline,
  };
})();
