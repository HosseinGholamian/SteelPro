/* ui_web/assets/deliverables_ui.js — فاز ۱۰-۴:
 *  مرکز خروجی یکپارچه / بسته تحویل کارفرما (One-Click Deliverable Packager — Ctrl+E):
 *   • چک‌لیست هوشمند کل ۹ مدرک خروجی (Word جامع، Excel + BOM، پکیج DXF، دفترچه‌های تخصصی، ممیزی دستی و IFC4)
 *   • انتخاب پوشه هدف بومی + پیش‌فرض زمان‌بندی‌شده در Report/Deliverables_*
 *   • نوار پیشرفت مرحله‌ای زنده، دکمه توقف، جدول فایل‌های تولیدشده با حجم هر فایل و دکمه باز کردن مستقیم پوشه
 */
window.DeliverablesUI = (() => {
  const $ = (id) => document.getElementById(id);
  let _open = false;
  let _running = false;
  let _cancel = false;
  let _readiness = null;
  let _lastOutputDir = '';

  function _fmtSize(kb) {
    const v = Number(kb || 0);
    if (v >= 1024) return `${(v / 1024).toFixed(2)} MB`;
    return `${v.toFixed(1)} KB`;
  }

  function _ensureModal() {
    let m = $('dlvModal');
    if (m) return m;
    m = document.createElement('div');
    m.id = 'dlvModal';
    m.className = 'ph-backdrop';
    m.style.display = 'none';
    m.innerHTML = `
      <div class="dlv-dialog" role="dialog" aria-label="One-Click Deliverable Packager">
        <div class="ph-head">
          <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;">
            <strong style="font-size:14px;">📦 مرکز خروجی یکپارچه — بسته تحویل کارفرما (Deliverable Packager)</strong>
            <span id="dlvReadyPill" class="pill info" style="font-size:10.5px;">-</span>
          </div>
          <div style="display:flex;align-items:center;gap:6px;">
            <button class="btn btn-sm btn-outline" onclick="DeliverablesUI.refresh()">🔄 بررسی آمادگی</button>
            <button class="btn btn-sm btn-outline" onclick="DeliverablesUI.close()">✕ بستن (ESC)</button>
          </div>
        </div>

        <div class="dlv-body">
          <!-- مسیر پوشه خروجی -->
          <div class="dlv-dir-row">
            <label style="font-size:11.5px;font-weight:700;white-space:nowrap;">📂 پوشه مقصد:</label>
            <input type="text" id="dlvOutDir" class="ltr dlv-dir-inp" placeholder="Report/Deliverables_..." />
            <button type="button" class="btn btn-sm btn-outline" onclick="DeliverablesUI.pickFolder()">انتخاب پوشه...</button>
            <button type="button" id="dlvBtnOpenDir" class="btn btn-sm btn-outline" style="display:none;" onclick="DeliverablesUI.openOutputFolder()">📁 باز کردن پوشه</button>
          </div>

          <!-- گزینه‌ها و انتخاب سریع -->
          <div class="dlv-opts-bar">
            <div style="display:flex;align-items:center;gap:12px;flex-wrap:wrap;">
              <label class="chk"><input type="checkbox" id="dlvOptSch" checked /> درج شماتیک‌های گرافیکی در Word</label>
              <label class="chk"><input type="checkbox" id="dlvOptGrpTyp" checked /> گروه‌بندی طبقات تیپ در DXF</label>
            </div>
            <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
              <button type="button" class="btn btn-sm btn-outline" onclick="DeliverablesUI.applyPreset('ready')">انتخاب همه آماده</button>
              <button type="button" class="btn btn-sm btn-outline" onclick="DeliverablesUI.applyPreset('docs')">فقط Word + Excel</button>
              <button type="button" class="btn btn-sm btn-outline" onclick="DeliverablesUI.applyPreset('none')">هیچ‌کدام</button>
            </div>
          </div>

          <!-- چک‌لیست ۹ مدرک تحویلی -->
          <div id="dlvGrid" class="dlv-grid"></div>

          <!-- نوار پیشرفت زنده -->
          <div id="dlvProgBox" class="ph-pipe-box" style="display:none;border-radius:8px;border:1px solid var(--border);"></div>

          <!-- جدول فایل‌های تولیدشده -->
          <div id="dlvManifestWrap" style="display:none;">
            <div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:6px;">
              <strong style="font-size:12px;color:var(--success);">✔ فهرست فایل‌های تولیدشده در بسته تحویل:</strong>
              <span id="dlvManifestMeta" class="pill ok ltr" style="font-size:10.5px;">-</span>
            </div>
            <div class="table-wrap" style="max-height:190px;">
              <table>
                <thead><tr><th>مسیر فایل در بسته</th><th>فرمت</th><th>حجم</th></tr></thead>
                <tbody id="dlvManifestBody"></tbody>
              </table>
            </div>
          </div>
        </div>

        <div class="dlv-foot">
          <span style="font-size:11px;color:var(--muted);">همه فایل‌ها به‌صورت خودکار در زیرپوشه‌های استاندارد <span class="ltr">01_CalcBooks / 02_Excel_BOM / 03_AutoCAD_DXF</span> دسته‌بندی می‌شوند.</span>
          <div style="display:flex;align-items:center;gap:8px;">
            <button type="button" id="dlvBtnCancel" class="btn btn-sm btn-danger" style="display:none;" onclick="DeliverablesUI.cancel()">توقف</button>
            <button type="button" id="dlvBtnRun" class="btn btn-success" onclick="DeliverablesUI.runPackage()">🚀 تولید یکجای بسته تحویل</button>
          </div>
        </div>
      </div>
    `;
    m.addEventListener('mousedown', (e) => {
      if (e.target === m && !_running) close();
    });
    document.body.appendChild(m);
    return m;
  }

  function _renderItems(d) {
    const grid = $('dlvGrid');
    if (!grid || !d) return;
    if ($('dlvReadyPill')) {
      $('dlvReadyPill').textContent = `${d.ready_count} از ${(d.items || []).length} مدرک آماده`;
      $('dlvReadyPill').className = 'pill ' + (d.ready_count > 0 ? 'ok' : 'warn');
    }
    if ($('dlvOutDir') && !$('dlvOutDir').value.trim()) {
      $('dlvOutDir').value = d.default_output_dir || '';
    }
    grid.innerHTML = (d.items || []).map((it) => {
      const dis = !it.ready ? 'disabled' : '';
      const chk = (it.ready && it.default_checked) ? 'checked' : '';
      const cls = it.ready ? 'dlv-card-ready' : 'dlv-card-na';
      const badge = it.ready
        ? `<span class="pill ok" style="font-size:9.5px;">✔ آماده</span>`
        : `<span class="pill warn" style="font-size:9.5px;">اجرا نشده</span>`;
      return `
        <label class="dlv-card ${cls}">
          <div class="dlv-card-top">
            <div style="display:flex;align-items:center;gap:7px;">
              <input type="checkbox" class="dlv-item-chk" value="${it.id}" data-ready="${it.ready ? '1' : '0'}" ${chk} ${dis} />
              <strong style="font-size:12px;">${it.title_fa}</strong>
            </div>
            <div style="display:flex;align-items:center;gap:4px;">
              <span class="dlv-ext-tag ltr">${it.ext}</span>
              ${badge}
            </div>
          </div>
          <div class="dlv-card-sub">${it.detail_fa}</div>
          <div class="dlv-card-path ltr">${it.folder}/${it.filename}</div>
        </label>
      `;
    }).join('');
  }

  function applyPreset(kind) {
    document.querySelectorAll('.dlv-item-chk').forEach((cb) => {
      const isReady = cb.dataset.ready === '1';
      if (!isReady) { cb.checked = false; return; }
      if (kind === 'none') cb.checked = false;
      else if (kind === 'docs') cb.checked = ['word_full', 'excel_full', 'base_plate_word', 'bracing_word', 'col_splice_word', 'custom_audit_word', 'custom_audit_excel'].includes(cb.value);
      else cb.checked = (cb.value !== 'ifc4_bim');
    });
  }

  async function pickFolder() {
    if (!window.pywebview || !window.pywebview.api || !window.pywebview.api.pick_deliverable_folder) return;
    try {
      const r = await window.pywebview.api.pick_deliverable_folder();
      if (r && r.ok && r.data && !r.data.cancelled && r.data.folder) {
        if ($('dlvOutDir')) $('dlvOutDir').value = r.data.folder;
      }
    } catch (_e) {}
  }

  async function openOutputFolder() {
    const dir = _lastOutputDir || ($('dlvOutDir') ? $('dlvOutDir').value.trim() : '');
    if (!dir || !window.pywebview || !window.pywebview.api || !window.pywebview.api.open_folder_in_explorer) return;
    const r = await window.pywebview.api.open_folder_in_explorer(dir);
    if (r && !r.ok && window.App && App.toast) App.toast(r.error || 'خطا در بازکردن پوشه', 'err');
  }

  function cancel() {
    _cancel = true;
  }

  async function runPackage() {
    if (_running) return;
    if (!window.pywebview || !window.pywebview.api || !window.pywebview.api.export_deliverable_step) {
      if (window.App && App.toast) App.toast('ارتباط با هسته پایتون برقرار نیست.', 'err');
      return;
    }
    const selected = Array.from(document.querySelectorAll('.dlv-item-chk:checked')).map((c) => c.value);
    if (!selected.length) {
      if (window.App && App.toast) App.toast('حداقل یک مدرک آماده را برای خروجی تیک بزنید.', 'warn');
      return;
    }
    const outDir = ($('dlvOutDir') ? $('dlvOutDir').value.trim() : '') || (_readiness && _readiness.default_output_dir) || '';
    const opts = {
      embed_schematics: $('dlvOptSch') ? $('dlvOptSch').checked : true,
      group_typical_stories: $('dlvOptGrpTyp') ? $('dlvOptGrpTyp').checked : true,
    };

    _running = true;
    _cancel = false;
    const btnRun = $('dlvBtnRun');
    const btnCancel = $('dlvBtnCancel');
    const progBox = $('dlvProgBox');
    const manWrap = $('dlvManifestWrap');
    const manBody = $('dlvManifestBody');
    if (btnRun) { btnRun.disabled = true; btnRun.textContent = '⏳ در حال تولید بسته...'; }
    if (btnCancel) btnCancel.style.display = 'inline-flex';
    if (manWrap) manWrap.style.display = 'none';

    const titleMap = {};
    ((_readiness && _readiness.items) || []).forEach((it) => { titleMap[it.id] = it.title_fa; });

    const logs = [];
    const stepResults = [];
    const allFiles = [];
    const t0 = performance.now();

    const drawProg = (idx, curLbl, done = false) => {
      if (!progBox) return;
      progBox.style.display = 'block';
      const pct = Math.round((idx / selected.length) * 100);
      const sec = ((performance.now() - t0) / 1000).toFixed(1);
      progBox.innerHTML = `
        <div class="ph-pipe-top">
          <span>${done ? '✔ تولید بسته تحویل تکمیل شد' : `⏳ مدرک ${Math.min(idx + 1, selected.length)} از ${selected.length}: ${curLbl}`}</span>
          <span class="ltr" style="font-size:11px;color:var(--muted);">${pct}% · ${sec}s</span>
        </div>
        <div class="ph-pipe-track"><div class="ph-pipe-fill" style="width:${pct}%;"></div></div>
        <div class="ph-pipe-logs">${logs.slice(-5).join('')}</div>
      `;
    };

    try {
      let okCnt = 0;
      let resolvedDir = outDir;
      for (let i = 0; i < selected.length; i++) {
        if (_cancel) {
          logs.push('<div style="color:var(--warn);">⚠ تولید بسته توسط کاربر متوقف شد.</div>');
          break;
        }
        const sid = selected[i];
        const lbl = titleMap[sid] || sid;
        drawProg(i, lbl, false);
        const resp = await window.pywebview.api.export_deliverable_step(sid, resolvedDir, opts);
        if (resp && resp.ok && resp.data) {
          const d = resp.data;
          if (d.output_dir) resolvedDir = d.output_dir;
          stepResults.push(d);
          if (d.step_ok) {
            okCnt += 1;
            (d.files || []).forEach((f) => allFiles.push(f));
            logs.push(`<div style="color:var(--success);">✔ ${lbl} (${d.elapsed_s}s) — ${(d.files || []).length} فایل</div>`);
          } else {
            logs.push(`<div style="color:var(--warn);">⚠ ${lbl} (${d.elapsed_s}s) — ${d.message}</div>`);
          }
        } else {
          const errTxt = (resp && resp.error) || 'خطای خروجی';
          stepResults.push({ step_id: sid, step_ok: false, message: errTxt, files: [] });
          logs.push(`<div style="color:var(--danger);">✖ ${lbl} — ${errTxt}</div>`);
        }
      }

      if (resolvedDir && window.pywebview.api.write_deliverable_manifest) {
        const mf = await window.pywebview.api.write_deliverable_manifest(resolvedDir, stepResults);
        if (mf && mf.ok && mf.data) {
          _lastOutputDir = mf.data.output_dir || resolvedDir;
          if ($('dlvOutDir')) $('dlvOutDir').value = _lastOutputDir;
          if ($('dlvBtnOpenDir')) $('dlvBtnOpenDir').style.display = 'inline-flex';
          if ($('dlvManifestMeta')) {
            $('dlvManifestMeta').textContent = `${mf.data.files_count} فایل · ${_fmtSize(mf.data.total_size_kb)}`;
          }
        }
      }

      drawProg(selected.length, '', true);
      if (manWrap && manBody && allFiles.length) {
        manWrap.style.display = 'block';
        manBody.innerHTML = allFiles.map((f) => {
          const ext = String(f.name || '').split('.').pop().toUpperCase();
          return `<tr>
            <td class="ltr" style="font-weight:600;">${f.rel_path || f.name}</td>
            <td><span class="dlv-ext-tag ltr">${ext}</span></td>
            <td class="num ltr">${_fmtSize(f.size_kb)}</td>
          </tr>`;
        }).join('');
      }
      if (window.App && App.toast) {
        App.toast(`📦 بسته تحویل کارفرما با ${allFiles.length} فایل آماده شد (${okCnt}/${selected.length} بخش موفق).`, okCnt === selected.length ? 'ok' : 'warn');
      }
    } catch (err) {
      if (window.App && App.toast) App.toast(String(err), 'err');
    } finally {
      _running = false;
      if (btnRun) { btnRun.disabled = false; btnRun.textContent = '🚀 تولید یکجای بسته تحویل'; }
      if (btnCancel) btnCancel.style.display = 'none';
    }
  }

  async function refresh() {
    if (!window.pywebview || !window.pywebview.api || !window.pywebview.api.get_deliverable_readiness) return null;
    try {
      const r = await window.pywebview.api.get_deliverable_readiness();
      if (r && r.ok && r.data) {
        _readiness = r.data;
        _renderItems(_readiness);
        return _readiness;
      }
    } catch (_e) {}
    return null;
  }

  async function open() {
    const m = _ensureModal();
    _open = true;
    m.style.display = 'flex';
    await refresh();
  }

  function close() {
    if (_running) return;
    const m = $('dlvModal');
    if (m) m.style.display = 'none';
    _open = false;
  }

  function init() {
    window.addEventListener('keydown', (e) => {
      if (e.ctrlKey && !e.altKey && (e.key === 'e' || e.key === 'E')) {
        const tag = (e.target && e.target.tagName || '').toUpperCase();
        if (tag === 'INPUT' || tag === 'TEXTAREA') return;
        e.preventDefault();
        if (_open) close();
        else open();
      } else if (e.key === 'Escape' && _open && !_running) {
        close();
      }
    });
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
    applyPreset,
    pickFolder,
    openOutputFolder,
    runPackage,
    cancel,
  };
})();
