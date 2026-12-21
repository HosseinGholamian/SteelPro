/* ui_web/assets/composite_ui.js — پنل حرفه‌ای اعضای مختلط سقف و CFT با نمایشگر ۳بعدی Three.js و Sync مستقیم با Tekla */
window.CompositeUI = (() => {
  const $ = (id) => document.getElementById(id);
  const st = {
    report: null,
    selectedBeamKey: null,
    selectedCftKey: null,
  };

  function _setBusy(busy, msg = 'آماده به کار') {
    const ind = $('busyIndicator');
    if (ind) ind.classList.toggle('busy', Boolean(busy));
    const txt = $('busyText');
    if (txt) txt.textContent = msg;
    const btn = $('btnRunCompDesign');
    if (btn) btn.disabled = Boolean(busy);
  }

  function _appendLocalLog(text, level = 'INFO') {
    const body = $('logBody');
    if (!body) return;
    const div = document.createElement('div');
    div.className = 'log-line ' + level;
    div.textContent = text;
    body.appendChild(div);
    body.scrollTop = body.scrollHeight;
  }

  function _toast(msg, kind = 'ok') {
    const box = $('toastBox');
    if (!box) return;
    box.textContent = msg;
    box.className = 'toast ' + kind;
    box.style.display = 'block';
    clearTimeout(box._tm);
    box._tm = setTimeout(() => { box.style.display = 'none'; }, 4500);
  }

  async function _call(fn, args, msg, quiet = false) {
    if (!window.pywebview || !window.pywebview.api) {
      _toast('ارتباط با هسته پایتون برقرار نیست.', 'err');
      return null;
    }
    if (!quiet) {
      _setBusy(true, msg || 'در حال پردازش...');
      // اجازه یک فریم رندر به مرورگر برای نمایش فوری اسپینر و پیام کنسول پیش از تماس PyWebView
      await new Promise((r) => requestAnimationFrame(() => setTimeout(r, 16)));
    }
    try {
      const res = await window.pywebview.api[fn](...(args || []));
      if (!res || !res.ok) {
        const em = (res && res.error) || 'خطا در اجرا';
        _toast(em, 'err');
        _appendLocalLog('✖ ' + em, 'ERROR');
        return null;
      }
      return res.data;
    } catch (e) {
      _toast(String(e), 'err');
      _appendLocalLog('✖ ' + String(e), 'ERROR');
      return null;
    } finally {
      if (!quiet) _setBusy(false, 'آماده به کار');
    }
  }

  function onPageOpen() {
    onSystemChange();
    onConnectorChange();
  }

  function onSystemChange() {
    const isDeck = ($('compSlabSys') ? $('compSlabSys').value : 'COMPOSITE_DECK') === 'COMPOSITE_DECK';
    ['fldCompHr', 'fldCompWr', 'fldCompPitch', 'fldCompOri'].forEach((id) => {
      const el = $(id);
      if (el) el.style.display = isDeck ? '' : 'none';
    });
    if ($('compSlabTop')) {
      const v = Number($('compSlabTop').value || 60);
      if (!isDeck && v < 80) $('compSlabTop').value = '150';
      if (isDeck && v > 120) $('compSlabTop').value = '60';
    }
  }

  function onConnectorChange() {
    const isChan = ($('compConnType') ? $('compConnType').value : 'STUD') === 'CHANNEL';
    ['fldCompStudD', 'fldCompStudH', 'fldCompStudN'].forEach((id) => {
      const el = $(id);
      if (el) el.style.display = isChan ? 'none' : '';
    });
    ['fldCompChanP', 'fldCompChanL'].forEach((id) => {
      const el = $(id);
      if (el) el.style.display = isChan ? '' : 'none';
    });
  }

  function _readParams() {
    return {
      story_filter: $('compStory') ? $('compStory').value : 'ALL',
      slab_system: $('compSlabSys') ? $('compSlabSys').value : 'COMPOSITE_DECK',
      fc_mpa: Number($('compFc') ? $('compFc').value : 25) || 25,
      slab_top_mm: Number($('compSlabTop') ? $('compSlabTop').value : 60) || 60,
      deck_hr_mm: Number($('compHr') ? $('compHr').value : 70) || 70,
      deck_wr_mm: Number($('compWr') ? $('compWr').value : 120) || 120,
      deck_pitch_mm: Number($('compPitch') ? $('compPitch').value : 305) || 305,
      deck_orientation: $('compOri') ? $('compOri').value : 'AUTO',
      is_shored: !!($('compShored') && $('compShored').checked),
      connector_type: $('compConnType') ? $('compConnType').value : 'STUD',
      stud_diam_mm: Number($('compStudD') ? $('compStudD').value : 19) || 19,
      stud_height_mm: Number($('compStudH') ? $('compStudH').value : 115) || 115,
      studs_per_rib: Number($('compStudN') ? $('compStudN').value : 1) || 1,
      channel_profile: $('compChanP') ? $('compChanP').value : 'UNP100',
      channel_length_mm: Number($('compChanL') ? $('compChanL').value : 100) || 100,
      target_composite_ratio: (Number($('compEta') ? $('compEta').value : 100) || 100) / 100.0,
      super_dead_kn_m2: Number($('compSdl') ? $('compSdl').value : 2.0) || 2.0,
      live_kn_m2: Number($('compLive') ? $('compLive').value : 2.5) || 2.5,
      cft_pour_height_m: Number($('compCftPourH') ? $('compCftPourH').value : 0) || 0,
    };
  }

  function _syncMenu11TeklaPanel(p) {
    // همگام‌سازی خودکار پنل سقف Tekla در منوی ۱۱ با محاسبات منوی ۱۰ (حذف کامل تداخل!)
    if ($('ifcSlabType') && (p.slab_system === 'COMPOSITE_DECK' || p.slab_system === 'SOLID_SLAB')) {
      $('ifcSlabType').value = p.slab_system;
    }
    if ($('spToppingMm')) $('spToppingMm').value = String(p.slab_top_mm || 60);
    if ($('spStudDiam')) $('spStudDiam').value = String(p.stud_diam_mm || 19);
    if ($('spStudLen')) $('spStudLen').value = String(p.stud_height_mm || 115);
    if ($('spUseCompMenu')) {
      $('spUseCompMenu').checked = true;
      if (window.App && typeof App.onUseCompMenuToggle === 'function') App.onUseCompMenuToggle();
    }
    if (window.App && typeof App.onSlabTypeChange === 'function') App.onSlabTypeChange();
  }

  async function runDesign() {
    const p = _readParams();
    _appendLocalLog(`▶ شروع تحلیل اعضای مختلط سقف و CFT (طبقه: ${p.story_filter} | سیستم: ${p.slab_system} | برشگیر: ${p.connector_type})...`, 'INFO');
    const d = await _call('run_composite_floor_design', [p], 'در حال تحلیل و طراحی تیرهای مختلط سقف و ستون‌های CFT (بخش ۱۰-۲-۸-۱۰)...');
    if (!d) return;
    st.report = d;
    st.visibleBeams = d.beams || [];
    st.selectedBeamName = null;
    st.selectedCftKey = null;
    st.cftRenderedOnce = false;
    _syncMenu11TeklaPanel(p);
    _updateKPIs();
    renderBeamsTable();
    renderCftTable();
    // فقط نمای تب فعال را بلافاصله رندر می‌کنیم تا WebGL داخل تب مخفی CFT فریز نکند!
    const cftPane = $('comp-tab-cft');
    const cftVisible = cftPane && cftPane.style.display !== 'none' && cftPane.classList.contains('active');
    if (cftVisible) {
      if (d.cft_columns && d.cft_columns.length) { selectCft(0); st.cftRenderedOnce = true; }
    } else {
      if (st.visibleBeams.length) await selectBeam(0);
    }
    _toast(`✔ طراحی مختلط تکمیل و با Tekla همگام شد: ${d.beams_ok}/${d.beams_total} تیر قبول | رد: ${d.beams_ng} | CFT: ${d.cft_ok}/${d.cft_total}`);
  }

  function onCftTabOpen() {
    if (st.report && st.report.cft_columns && st.report.cft_columns.length) {
      const idx = st.selectedCftKey != null ? st.selectedCftKey : 0;
      requestAnimationFrame(() => { selectCft(idx); st.cftRenderedOnce = true; });
    }
  }

  function onBeamsTabOpen() {
    if (st.visibleBeams && st.visibleBeams.length) {
      const idx = Math.max(0, st.visibleBeams.findIndex((x) => x.beam_name === st.selectedBeamName));
      requestAnimationFrame(() => selectBeam(idx));
    }
  }

  function _updateKPIs() {
    const d = st.report;
    if (!d) return;
    if ($('kpiCompBeams')) $('kpiCompBeams').textContent = `${d.beams_ok} / ${d.beams_total}`;
    if ($('kpiCompNG')) $('kpiCompNG').textContent = String(d.beams_ng);
    if ($('kpiCompConns')) $('kpiCompConns').textContent = Number(d.total_shear_connectors || 0).toLocaleString('en-US');
    if ($('kpiCompCft')) $('kpiCompCft').textContent = `${d.cft_ok} / ${d.cft_total}`;
    const maxDcr = (d.beams && d.beams.length) ? d.beams[0].max_dcr : 0;
    if ($('kpiCompDcr')) $('kpiCompDcr').textContent = Number(maxDcr || 0).toFixed(2);
    if ($('btnCompFilterNG')) {
      $('btnCompFilterNG').textContent = `🔴 فقط نیازمند اصلاح (${d.beams_ng})`;
      $('btnCompFilterNG').style.display = d.beams_ng > 0 ? '' : 'none';
    }
  }

  let _searchTm = null;
  function quickFilterStatus(val) {
    if ($('compBeamStatus')) $('compBeamStatus').value = val;
    onFilterChange();
  }

  function onFilterChange() {
    if (!st.report) return;
    clearTimeout(_searchTm);
    _searchTm = setTimeout(async () => {
      const q = ($('compBeamSearch') ? $('compBeamSearch').value : '').trim();
      const flt = $('compBeamStatus') ? $('compBeamStatus').value : 'ALL';
      if (window.pywebview && window.pywebview.api && window.pywebview.api.search_composite_beams) {
        const r = await _call('search_composite_beams', [q, flt, 300], '', true);
        if (r && r.beams) {
          st.visibleBeams = r.beams;
          renderBeamsTable();
          return;
        }
      }
      renderBeamsTable();
    }, 120);
  }

  function renderBeamsTable() {
    const tbody = $('tblCompBeamsBody');
    if (!tbody) return;
    const rows = st.visibleBeams || (st.report && st.report.beams) || [];
    if (!rows.length) {
      tbody.innerHTML = '<tr><td colspan="8" style="text-align:center;color:var(--muted)">موردی برای نمایش وجود ندارد.</td></tr>';
      return;
    }
    const maxShow = Math.min(rows.length, 300);
    tbody.innerHTML = rows.slice(0, maxShow).map((b, idx) => {
      const sel = st.selectedBeamName === b.beam_name ? ' class="selected"' : '';
      const pill = b.is_ok ? '<span class="pill ok">قبول</span>' : `<span class="pill err" title="${b.governing_check || ''}">رد</span>`;
      return `<tr${sel} onclick="CompositeUI.selectBeam(${idx})" style="cursor:pointer;">
        <td class="ltr" style="white-space:nowrap;">${b.story} / <strong>${b.beam_label}</strong></td>
        <td class="ltr">${b.beam_section}</td>
        <td class="ltr">${b.length_m.toFixed(2)}m</td>
        <td class="ltr">${b.composite_action.slice(0, 4)} ${Math.round(b.composite_ratio * 100)}%</td>
        <td class="ltr">${b.mu_pos_kNm.toFixed(0)}/${b.phi_mn_pos_kNm.toFixed(0)}</td>
        <td class="ltr">${b.n_total_beam}×${b.connector_label} @${b.spacing_mm.toFixed(0)}</td>
        <td class="ltr" style="font-weight:700;color:${!b.is_ok ? '#ef4444' : '#22c55e'}" title="${b.governing_check || ''}">${b.max_dcr.toFixed(2)}</td>
        <td>${pill}</td>
      </tr>`;
    }).join('');
  }

  function _drawBeamSVG(b) {
    const cp = (st.report && st.report.params) || {};
    const isDeck = cp.slab_system === 'COMPOSITE_DECK';
    const tTop = Number(cp.slab_top_mm || 60);
    const hr = isDeck ? Number(cp.deck_hr_mm || 70) : 0;
    const tTot = tTop + hr;
    const W = 460, H = 260, xc = W / 2, yTos = 122;
    const sc = 56 / Math.max(80, tTot);
    const hrS = hr * sc, ttS = tTop * sc;
    const ySlabTop = yTos - hrS - ttS;
    const dS = 108, bfS = 68, tfS = 11, twS = 8;

    let g = '';
    g += `<rect x="44" y="${ySlabTop}" width="${W - 88}" height="${ttS}" fill="#475569" fill-opacity="0.55" stroke="#94a3b8" stroke-width="1.5"/>`;
    if (b.a_conc_block_mm > 1) {
      const aS = Math.min(ttS, b.a_conc_block_mm * sc);
      g += `<rect x="44" y="${ySlabTop}" width="${W - 88}" height="${aS}" fill="#f97316" fill-opacity="0.45" stroke="#fb923c" stroke-width="1"/>`;
      g += `<text x="${W - 40}" y="${ySlabTop + aS / 2 + 4}" fill="#fdba74" font-size="10" text-anchor="start">a=${b.a_conc_block_mm}mm</text>`;
    }
    if (isDeck && hrS > 3) {
      const ribs = 6, pw = (W - 88) / ribs;
      let dPath = '';
      for (let i = 0; i < ribs; i++) {
        const x0 = 44 + i * pw;
        dPath += (i === 0 ? `M ${x0} ${yTos - hrS} ` : `L ${x0} ${yTos - hrS} `);
        dPath += `L ${x0 + pw * 0.18} ${yTos} L ${x0 + pw * 0.56} ${yTos} L ${x0 + pw * 0.74} ${yTos - hrS} `;
      }
      dPath += `L ${W - 44} ${yTos - hrS}`;
      g += `<path d="${dPath}" fill="none" stroke="#38bdf8" stroke-width="2.2"/>`;
    } else {
      g += `<line x1="44" y1="${yTos}" x2="${W - 44}" y2="${yTos}" stroke="#38bdf8" stroke-width="2"/>`;
    }
    g += `<rect x="${xc - bfS / 2}" y="${yTos}" width="${bfS}" height="${tfS}" fill="#0284c7" stroke="#e0f2fe" stroke-width="1"/>`;
    g += `<rect x="${xc - twS / 2}" y="${yTos + tfS}" width="${twS}" height="${dS - 2 * tfS}" fill="#38bdf8" stroke="#e0f2fe" stroke-width="1"/>`;
    g += `<rect x="${xc - bfS / 2}" y="${yTos + dS - tfS}" width="${bfS}" height="${tfS}" fill="#0284c7" stroke="#e0f2fe" stroke-width="1"/>`;
    if (b.connector_type === 'CHANNEL') {
      const chH = Math.min(hrS + ttS - 8, 42);
      g += `<rect x="${xc - 14}" y="${yTos - chH}" width="28" height="${chH}" fill="#f59e0b" stroke="#fef3c7" stroke-width="1.3"/>`;
      g += `<text x="${xc}" y="${yTos - chH / 2 + 3}" fill="#0f172a" font-size="9" font-weight="bold" text-anchor="middle">UPN</text>`;
    } else {
      const stH = Math.min(hrS + ttS - 6, Number(cp.stud_height_mm || 115) * sc);
      const offs = b.studs_per_rib >= 2 ? [-10, 10] : [0];
      for (const ox of offs) {
        g += `<rect x="${xc + ox - 3}" y="${yTos - stH + 5}" width="6" height="${Math.max(12, stH - 5)}" fill="#facc15" stroke="#713f12" stroke-width="1"/>`;
        g += `<rect x="${xc + ox - 6}" y="${yTos - stH}" width="12" height="5" fill="#eab308" stroke="#713f12" stroke-width="1"/>`;
      }
    }
    const yNa = b.pna_location === 'SLAB' ? (ySlabTop + Math.min(ttS * 0.85, Math.max(8, b.a_conc_block_mm * sc))) : (b.pna_location === 'TOP_FLANGE' ? yTos + 5 : yTos + 40);
    g += `<line x1="24" y1="${yNa}" x2="${W - 24}" y2="${yNa}" stroke="#ef4444" stroke-dasharray="6,4" stroke-width="1.5"/>`;
    g += `<text x="26" y="${yNa - 4}" fill="#fca5a5" font-size="10" font-weight="bold">PNA: ${b.pna_location}</text>`;
    g += `<text x="${xc}" y="18" fill="#7dd3fc" font-size="11.5" font-weight="bold" text-anchor="middle">be = ${b.b_eff_mm} mm | t_top=${tTop}mm ${isDeck ? `(hr=${hr}mm)` : '(Solid)'}</text>`;
    g += `<text x="${xc}" y="${H - 8}" fill="#e2e8f0" font-size="11" font-weight="bold" text-anchor="middle">${b.beam_label} (${b.beam_section}) | ${b.n_total_beam}× ${b.connector_label} @${b.spacing_mm}mm | Ieq=${b.i_eq_cm4} cm⁴</text>`;
    return `<svg viewBox="0 0 ${W} ${H}" style="width:100%;height:100%;background:#0b1120;border-radius:8px;">${g}</svg>`;
  }

  async function selectBeam(idx) {
    const rows = st.visibleBeams || (st.report && st.report.beams) || [];
    if (!rows[idx]) return;
    let b = rows[idx];
    st.selectedBeamName = b.beam_name;
    renderBeamsTable();
    // واکشی آنی checks و warnings از پایتون در صورت نبود در ردیف فشرده
    if (!b.checks && window.pywebview && window.pywebview.api && window.pywebview.api.get_composite_beam_detail) {
      const full = await _call('get_composite_beam_detail', [b.beam_name], '', true);
      if (full) { Object.assign(b, full); }
    }
    const svg = _drawBeamSVG(b);
    if (window.Composite3D && typeof Composite3D.showBeam === 'function') {
      Composite3D.showBeam('compBeamSvg', svg, b, (st.report && st.report.params) || {});
    } else if ($('compBeamSvg')) {
      $('compBeamSvg').innerHTML = svg;
    }
    if ($('compBeamDetailTitle')) {
      $('compBeamDetailTitle').textContent = `${b.beam_label} (${b.beam_section} — ${b.story}) | عامل حاکم: ${b.governing_check || '-'}`;
    }
    const body = $('tblCompBeamChecks');
    if (body) {
      body.innerHTML = (b.checks || []).map((c) => `<tr>
        <td>${c.name}<div style="font-size:10.5px;color:var(--muted)" class="ltr">${c.formula || ''}</div></td>
        <td class="ltr">${c.clause}</td>
        <td class="ltr">${Number(c.demand).toFixed(2)} / ${Number(c.capacity).toFixed(2)} ${c.unit}</td>
        <td>${c.is_ok ? '<span class="pill ok">قبول</span>' : '<span class="pill err">رد</span>'}</td>
      </tr>`).join('');
    }
    if ($('compBeamWarns')) {
      $('compBeamWarns').innerHTML = (b.warnings || []).map((w) => `<div style="color:#fbbf24;font-size:11.5px;margin-top:4px;">⚠ ${w}</div>`).join('');
    }
  }

  function renderCftTable() {
    const tbody = $('tblCompCftBody');
    if (!tbody) return;
    const rows = (st.report && st.report.cft_columns) || [];
    if (!rows.length) {
      tbody.innerHTML = '<tr><td colspan="8" style="text-align:center;color:var(--muted)">در مدل یا طبقه انتخابی ستون مختلط CFT یافت نشد.</td></tr>';
      return;
    }
    tbody.innerHTML = rows.map((c, idx) => {
      const sel = st.selectedCftKey === idx ? ' class="selected"' : '';
      const pill = c.is_ok ? '<span class="pill ok">قبول</span>' : '<span class="pill err">رد</span>';
      return `<tr${sel} onclick="CompositeUI.selectCft(${idx})" style="cursor:pointer;">
        <td class="ltr">${c.story}</td>
        <td class="ltr"><strong>${c.section_name}</strong></td>
        <td class="ltr">C${c.fc_mpa.toFixed(0)} / ${c.axial_class.slice(0, 4)}</td>
        <td class="ltr">${c.phi_pn_kN.toFixed(0)}</td>
        <td class="ltr">${c.sigma_max_mpa.toFixed(1)}/${c.sigma_allow_mpa.toFixed(0)}</td>
        <td class="ltr">${c.delta_max_mm.toFixed(2)}/${c.delta_allow_mm.toFixed(2)}</td>
        <td class="ltr" style="font-weight:700;color:#38bdf8">${c.max_safe_pour_height_m.toFixed(1)}m</td>
        <td>${pill}</td>
      </tr>`;
    }).join('');
  }

  function _drawCftSVG(c) {
    const W = 400, H = 240, cx = W / 2, cy = 115;
    const bw = 114, bh = 138, t = 14;
    let g = '';
    if (c.shape_kind === 'CIRCULAR') {
      g += `<circle cx="${cx}" cy="${cy}" r="64" fill="#0284c7" stroke="#e0f2fe" stroke-width="1.5"/>`;
      g += `<circle cx="${cx}" cy="${cy}" r="51" fill="#64748b" stroke="#cbd5e1" stroke-width="1"/>`;
    } else {
      g += `<rect x="${cx - bw / 2}" y="${cy - bh / 2}" width="${bw}" height="${bh}" fill="#0284c7" stroke="#e0f2fe" stroke-width="1.5"/>`;
      g += `<rect x="${cx - bw / 2 + t}" y="${cy - bh / 2 + t}" width="${bw - 2 * t}" height="${bh - 2 * t}" fill="#64748b" stroke="#cbd5e1" stroke-width="1"/>`;
      g += `<circle cx="${cx}" cy="${cy}" r="22" fill="none" stroke="#facc15" stroke-width="1.6" stroke-dasharray="4,2"/>`;
    }
    [-36, 0, 36].forEach((dy) => {
      g += `<line x1="${cx - 18}" y1="${cy + dy}" x2="${cx - bw / 2 + t + 3}" y2="${cy + dy}" stroke="#f97316" stroke-width="2"/>`;
      g += `<line x1="${cx + 18}" y1="${cy + dy}" x2="${cx + bw / 2 - t - 3}" y2="${cy + dy}" stroke="#f97316" stroke-width="2"/>`;
    });
    g += `<text x="${cx}" y="18" fill="#7dd3fc" font-size="11.5" font-weight="bold" text-anchor="middle">${c.section_name} (${c.axial_class} | C${c.fc_mpa})</text>`;
    g += `<text x="${cx}" y="${H - 12}" fill="#fbbf24" font-size="11" font-weight="bold" text-anchor="middle">σ=${c.sigma_max_mpa}/${c.sigma_allow_mpa} MPa | δ=${c.delta_max_mm}/${c.delta_allow_mm} mm | H_max=${c.max_safe_pour_height_m}m</text>`;
    return `<svg viewBox="0 0 ${W} ${H}" style="width:100%;height:100%;background:#0b1120;border-radius:8px;">${g}</svg>`;
  }

  function selectCft(idx) {
    if (!st.report || !st.report.cft_columns || !st.report.cft_columns[idx]) return;
    st.selectedCftKey = idx;
    renderCftTable();
    const c = st.report.cft_columns[idx];
    const svg = _drawCftSVG(c);
    if (window.Composite3D && typeof Composite3D.showCft === 'function') {
      Composite3D.showCft('compCftSvg', svg, c);
    } else if ($('compCftSvg')) {
      $('compCftSvg').innerHTML = svg;
    }
    const body = $('tblCompCftChecks');
    if (body) {
      body.innerHTML = (c.checks || []).map((ck) => `<tr>
        <td>${ck.name}<div style="font-size:10.5px;color:var(--muted)" class="ltr">${ck.formula || ''}</div></td>
        <td class="ltr">${ck.clause}</td>
        <td class="ltr">${Number(ck.demand).toFixed(2)} / ${Number(ck.capacity).toFixed(2)} ${ck.unit}</td>
        <td>${ck.is_ok ? '<span class="pill ok">قبول</span>' : '<span class="pill err">رد</span>'}</td>
      </tr>`).join('');
    }
  }

  async function exportWord() {
    const d = await _call('export_composite_word_dialog', [], 'در حال تولید دفترچه محاسبات Word (OMML MathCAD) اعضای مختلط...');
    if (d && !d.cancelled) _toast('✔ دفترچه Word اعضای مختلط ذخیره شد: ' + d.path);
  }
  async function exportExcel() {
    const d = await _call('export_composite_excel_dialog', [], 'در حال تولید گزارش Excel اعضای مختلط...');
    if (d && !d.cancelled) _toast('✔ فایل Excel اعضای مختلط ذخیره شد: ' + d.path);
  }
  async function exportDXF() {
    const d = await _call('export_composite_dxf_dialog', [], 'در حال تولید نقشه‌های AutoCAD DXF (S-09A و S-09B)...');
    if (d && !d.cancelled) _toast('✔ نقشه‌های AutoCAD DXF (S-09A/B) ذخیره شد: ' + d.path);
  }

  return {
    onPageOpen, onSystemChange, onConnectorChange, runDesign, quickFilterStatus, onFilterChange,
    onBeamsTabOpen, onCftTabOpen, renderBeamsTable, selectBeam, renderCftTable, selectCft,
    exportWord, exportExcel, exportDXF,
  };
})();
