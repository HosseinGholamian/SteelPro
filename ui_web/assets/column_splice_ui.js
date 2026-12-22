/* ui_web/assets/column_splice_ui.js — کنترلر کامل صفحه وصله ستون‌ها با لاگ کنسول پایین، نوار Toast، نمای ۲بعدی SVG + ۳بعدی تعاملی */
window.ColumnSpliceUI = (() => {
  let _summary = null;
  let _selectedTypeId = null;
  let _bottomTab = 'types';
  let _manualRes = null;

  const $ = id => document.getElementById(id);

  function _setBusy(busy, msg = 'آماده به کار') {
    const ind = $('busyIndicator');
    if (ind) ind.classList.toggle('busy', Boolean(busy));
    const txt = $('busyText');
    if (txt) txt.textContent = msg;
    const btn = $('btnRunCsDesign');
    if (btn) btn.disabled = Boolean(busy);
  }

  function _appendLog(text, level = 'INFO') {
    const body = $('logBody');
    if (!body) return;
    const div = document.createElement('div');
    div.className = 'log-line ' + level;
    div.textContent = text;
    body.appendChild(div);
    body.scrollTop = body.scrollHeight;
  }

  function _toast(msg, kind = 'ok') {
    const k = (kind === 'error' || kind === 'err') ? 'err' : (kind === 'warn' ? 'warn' : 'ok');
    _appendLog(msg, k === 'err' ? 'ERROR' : (k === 'warn' ? 'WARNING' : 'INFO'));
    const box = $('toastBox');
    if (!box) return;
    box.textContent = msg;
    box.className = 'toast ' + k;
    box.style.display = 'block';
    clearTimeout(box._tm);
    box._tm = setTimeout(() => { box.style.display = 'none'; }, 4800);
  }

  async function _call(fn, args, msg) {
    if (!window.pywebview || !window.pywebview.api || !window.pywebview.api[fn]) {
      _toast('ارتباط با هسته پایتون برقرار نیست.', 'err');
      return null;
    }
    _setBusy(true, msg || 'در حال پردازش...');
    await new Promise(r => requestAnimationFrame(() => setTimeout(r, 16)));
    try {
      const res = await window.pywebview.api[fn](...(args || []));
      if (!res || !res.ok) {
        const em = (res && res.error) || 'خطا در اجرای عملیات وصله ستون';
        _toast('✖ ' + em, 'err');
        return null;
      }
      return res.data;
    } catch (e) {
      _toast('✖ خطا: ' + e, 'err');
      return null;
    } finally {
      _setBusy(false, 'آماده به کار');
    }
  }

  function _num(id, defVal) {
    const el = $(id);
    if (!el) return defVal;
    const v = parseFloat(el.value);
    return Number.isFinite(v) ? v : defVal;
  }
  function _val(id, defVal) { const el = $(id); return el ? el.value : defVal; }
  function _chk(id, defVal) { const el = $(id); return el ? !!el.checked : !!defVal; }

  function _methodBadge(m) {
    if (m === 'DIRECT_CJP') return '<span class="pill info">CJP مستقیم</span>';
    if (m === 'INDIRECT_BOLTED') return '<span class="pill warn">پوششی پیچی</span>';
    return '<span class="pill ok">پوششی جوشی</span>';
  }

  function _drawSvg2D(r, tag) {
    const db = Math.max(180, Number(r.d_bot_mm || 500));
    const dt = Math.max(150, Number(r.d_top_mm || 450));
    const bft = Math.max(140, Number(r.bf_top_mm || 450));
    const tfb = Math.max(10, Number(r.tf_bot_mm || 25));
    const tft = Math.max(10, Number(r.tf_top_mm || 20));
    const twt = Math.max(8, Number(r.tw_top_mm || 15));
    const meth = String(r.splice_method || 'DIRECT_CJP').toUpperCase();
    const isBox = String(r.shape_family || 'BOX').toUpperCase() === 'BOX';
    const hasTap = !!r.has_taper_1_6 && Number(r.taper_length_mm || 0) > 40;
    const tapL = hasTap ? Number(r.taper_length_mm || 300) : 0;

    const sc = Math.min(0.24, 155 / Math.max(db, dt, bft));
    const dbs = db * sc, dts = dt * sc, bfts = bft * sc;
    const tfbs = Math.max(5, tfb * sc), tfts = Math.max(5, tft * sc), twts = Math.max(4, twt * sc);
    const taps = hasTap ? Math.min(82, Math.max(36, tapL * sc)) : 0;
    const cx1 = 195, cyJ = 175, hSeg = 98;
    const cx2 = 475, cy2 = 185;

    let g = '';
    // خط آکس
    g += `<line x1="${cx1}" y1="${cyJ - hSeg - 20}" x2="${cx1}" y2="${cyJ + taps + hSeg + 25}" stroke="#475569" stroke-dasharray="6,3" stroke-width="1"/>`;
    // ستون پایین
    g += `<rect x="${cx1 - dbs/2}" y="${cyJ + taps}" width="${dbs}" height="${hSeg}" fill="#1e3a8a" fill-opacity="0.35" stroke="#60a5fa" stroke-width="1.6"/>`;
    g += `<rect x="${cx1 - dbs/2}" y="${cyJ + taps}" width="${tfbs}" height="${hSeg}" fill="#3b82f6" fill-opacity="0.55" stroke="#93c5fd" stroke-width="0.9"/>`;
    g += `<rect x="${cx1 + dbs/2 - tfbs}" y="${cyJ + taps}" width="${tfbs}" height="${hSeg}" fill="#3b82f6" fill-opacity="0.55" stroke="#93c5fd" stroke-width="0.9"/>`;
    // کله‌قندی ۱:۶
    if (hasTap) {
      g += `<polygon points="${cx1 - dts/2},${cyJ} ${cx1 + dts/2},${cyJ} ${cx1 + dbs/2},${cyJ + taps} ${cx1 - dbs/2},${cyJ + taps}" fill="#f59e0b" fill-opacity="0.32" stroke="#fbbf24" stroke-width="1.6"/>`;
      g += `<text x="${cx1}" y="${cyJ + taps/2 + 4}" fill="#fde68a" font-size="10.5" font-weight="700" text-anchor="middle">1:6 Taper L=${Math.round(tapL)}mm</text>`;
    }
    // ستون بالا
    g += `<rect x="${cx1 - dts/2}" y="${cyJ - hSeg}" width="${dts}" height="${hSeg}" fill="#0369a1" fill-opacity="0.35" stroke="#38bdf8" stroke-width="1.6"/>`;
    g += `<rect x="${cx1 - dts/2}" y="${cyJ - hSeg}" width="${tfts}" height="${hSeg}" fill="#0ea5e9" fill-opacity="0.60" stroke="#7dd3fc" stroke-width="0.9"/>`;
    g += `<rect x="${cx1 + dts/2 - tfts}" y="${cyJ - hSeg}" width="${tfts}" height="${hSeg}" fill="#0ea5e9" fill-opacity="0.60" stroke="#7dd3fc" stroke-width="0.9"/>`;
    // خط درز
    g += `<line x1="${cx1 - Math.max(dbs,dts)*0.72}" y1="${cyJ}" x2="${cx1 + Math.max(dbs,dts)*0.72}" y2="${cyJ}" stroke="#ef4444" stroke-dasharray="5,3" stroke-width="1.3"/>`;

    if (meth === 'DIRECT_CJP') {
      g += `<rect x="${cx1 - dts/2 + tfts}" y="${cyJ - 10}" width="${Math.max(10, dts - 2*tfts)}" height="20" fill="#64748b" fill-opacity="0.55" stroke="#cbd5e1" stroke-dasharray="3,2"/>`;
      g += `<polygon points="${cx1 - dts/2},${cyJ} ${cx1 - dts/2 + tfts},${cyJ} ${cx1 - dts/2},${cyJ - tfts}" fill="#ef4444"/>`;
      g += `<polygon points="${cx1 + dts/2},${cyJ} ${cx1 + dts/2 - tfts},${cyJ} ${cx1 + dts/2},${cyJ - tfts}" fill="#ef4444"/>`;
      g += `<text x="${cx1 + dts/2 + 12}" y="${cyJ - 6}" fill="#f87171" font-size="10.5" font-weight="700">CJP 45° (${r.flange_weld_electrode}18)</text>`;
    } else {
      const lfH = Math.min(hSeg * 0.85, Math.max(28, Number(r.flange_plate_L_half_mm || 250) * sc));
      const tfP = Math.max(7, Number(r.flange_plate_t_mm || 25) * sc);
      const xRef = hasTap ? dts/2 : Math.max(dbs, dts)/2;
      g += `<rect x="${cx1 + xRef}" y="${cyJ - lfH}" width="${tfP}" height="${2*lfH}" fill="#f97316" fill-opacity="0.75" stroke="#fed7aa" stroke-width="1.2"/>`;
      g += `<rect x="${cx1 - xRef - tfP}" y="${cyJ - lfH}" width="${tfP}" height="${2*lfH}" fill="#f97316" fill-opacity="0.75" stroke="#fed7aa" stroke-width="1.2"/>`;
      const bwP = Math.min(dts - 2*tfts - 6, Math.max(26, Number(r.web_plate_b_mm || 180) * sc));
      const lwH = Math.min(hSeg * 0.78, Math.max(24, Number(r.web_plate_L_half_mm || 200) * sc));
      g += `<rect x="${cx1 - bwP/2}" y="${cyJ - lwH}" width="${bwP}" height="${2*lwH}" fill="#fb923c" fill-opacity="0.45" stroke="#fdba74" stroke-width="1.1"/>`;
      if (meth === 'INDIRECT_BOLTED') {
        const nr = Math.min(5, Math.max(2, Number(r.web_bolt_rows || 3)));
        for (const s of [-1, 1]) {
          for (let ir = 0; ir < nr; ir++) {
            const yy = cyJ + s * (10 + ir * ((lwH - 14) / Math.max(1, nr - 1)));
            g += `<circle cx="${cx1 - bwP*0.26}" cy="${yy}" r="3.2" fill="#ef4444" stroke="#fecaca" stroke-width="0.7"/>`;
            g += `<circle cx="${cx1 + bwP*0.26}" cy="${yy}" r="3.2" fill="#ef4444" stroke="#fecaca" stroke-width="0.7"/>`;
          }
        }
      }
    }

    // مقطع عرضی سمت راست
    if (isBox) {
      g += `<rect x="${cx2 - dts/2}" y="${cy2 - bfts/2}" width="${dts}" height="${bfts}" fill="#0ea5e9" fill-opacity="0.30" stroke="#38bdf8" stroke-width="1.8"/>`;
      g += `<rect x="${cx2 - dts/2 + twts}" y="${cy2 - bfts/2 + tfts}" width="${Math.max(10, dts - 2*twts)}" height="${Math.max(10, bfts - 2*tfts)}" fill="${r.is_cft ? '#475569' : '#0b1120'}" stroke="#38bdf8" stroke-width="1.2"/>`;
    } else {
      g += `<rect x="${cx2 - dts/2}" y="${cy2 - bfts/2}" width="${tfts}" height="${bfts}" fill="#38bdf8"/>`;
      g += `<rect x="${cx2 + dts/2 - tfts}" y="${cy2 - bfts/2}" width="${tfts}" height="${bfts}" fill="#38bdf8"/>`;
      g += `<rect x="${cx2 - dts/2 + tfts}" y="${cy2 - twts/2}" width="${Math.max(8, dts - 2*tfts)}" height="${twts}" fill="#38bdf8"/>`;
    }
    g += `<text x="${cx1}" y="22" fill="#e2e8f0" font-size="12" font-weight="700" text-anchor="middle">${tag} — نمای قائم (${meth})</text>`;
    g += `<text x="${cx1}" y="${cyJ + taps + hSeg + 22}" fill="#94a3b8" font-size="10.5" text-anchor="middle">Bot ${Math.round(db)} → Top ${Math.round(dt)} mm | Elev=${Math.round(r.splice_elev_above_floor_mm || 1250)}mm</text>`;
    g += `<text x="${cx2}" y="22" fill="#e2e8f0" font-size="12" font-weight="700" text-anchor="middle">مقطع عرضی B-B (${Math.round(dt)}×${Math.round(bft)})</text>`;
    g += `<text x="${cx2}" y="${cy2 + bfts/2 + 24}" fill="${r.is_ok ? '#4ade80' : '#f87171'}" font-size="11" font-weight="700" text-anchor="middle">D/C = ${Number(r.max_dcr || 0).toFixed(3)} (${r.is_ok ? 'OK' : 'NG'})</text>`;

    return `<svg viewBox="0 0 640 355" width="100%" height="100%" style="background:#0b1120;">${g}</svg>`;
  }

  async function onPageOpen() {
    await refreshStories();
    if (_summary && _summary.types && _summary.types.length) renderAll();
  }

  async function refreshStories() {
    const sel = $('csStoryFilter');
    if (!sel || !window.pywebview || !window.pywebview.api || !window.pywebview.api.get_column_splice_stories) return;
    try {
      const r = await window.pywebview.api.get_column_splice_stories();
      if (r && r.ok && Array.isArray(r.data)) {
        const prev = sel.value || 'ALL';
        sel.innerHTML = '<option value="ALL">همه طبقات</option>' + r.data.map(s => `<option value="${s}">${s}</option>`).join('');
        sel.value = r.data.includes(prev) ? prev : 'ALL';
      }
    } catch (_) {}
  }

  function collectParams() {
    const fy = _num('csPlateSteel', 240);
    return {
      splice_method: _val('csMethod', 'AUTO'),
      seismic_system: _val('csSeismicSys', 'SMF'),
      design_basis: _val('csDesignBasis', 'EXACT'),
      splice_location: _val('csLocation', 'FIELD'),
      taper_threshold_mm: _num('csTaperThresh', 25),
      plate_fy_mpa: fy,
      plate_fu_mpa: fy >= 340 ? 510 : 370,
      electrode_grade: _val('csElectrode', 'E70'),
      bolt_grade: _val('csBoltGrade', '10.9'),
      bolt_connection_mode: _val('csBoltMode', 'SLIP_CRITICAL'),
      include_periodic_12m: _chk('csInclude12m', false),
      allow_direct_bearing: _chk('csAllowBearing', false),
      story_filter: _val('csStoryFilter', 'ALL'),
    };
  }

  async function runDesign() {
    const data = await _call('run_column_splice_design', [collectParams()], 'در حال اسکن شاخه‌های ستون و طراحی وصله‌ها...');
    if (!data) return;
    _summary = data;
    _selectedTypeId = (_summary.types && _summary.types.length) ? _summary.types[0].type_id : null;
    renderAll();
    _toast(`✔ طراحی وصله ستون تکمیل شد: ${_summary.total_splices} موقعیت در ${_summary.total_types} تیپ (${_summary.total_ok} قبول)`, 'ok');
  }

  function renderAll() {
    if (!_summary) return;
    $('csKpiTotal').textContent = _summary.total_splices;
    $('csKpiTypes').textContent = _summary.total_types;
    $('csKpiTaper').textContent = _summary.total_taper_1_6;
    $('csKpiCft').textContent = _summary.total_cft_to_steel || 0;
    $('csKpiOk').textContent = `${_summary.total_ok} / ${_summary.total_ng}`;
    $('csKpiWeight').textContent = `${Math.round(_summary.total_steel_weight_kg || 0).toLocaleString()} kg`;
    renderTable();
    const grp = (_summary.types || []).find(g => g.type_id === _selectedTypeId) || (_summary.types || [])[0];
    if (grp) selectType(grp.type_id);
  }

  function switchBottomTab(tab) {
    _bottomTab = tab;
    $('btnCsTabTypes').className = 'btn ' + (tab === 'types' ? 'btn-primary' : 'btn-outline');
    $('btnCsTabMembers').className = 'btn ' + (tab === 'members' ? 'btn-primary' : 'btn-outline');
    renderTable();
  }

  function renderTable() {
    const thead = $('csTableHead'), tbody = $('csTableBody');
    if (!thead || !tbody || !_summary) return;
    const q = String(_val('csSearch', '')).trim().toLowerCase();

    if (_bottomTab === 'types') {
      thead.innerHTML = '<tr><th>تیپ</th><th>تعداد</th><th>ستون پایین → بالا</th><th>روش اجرا</th><th>سیستم</th><th>تبدیل مقطع / کله‌قندی</th><th>بال / CJP</th><th>جان / پیچ</th><th>تراز (mm)</th><th>وزن (kg)</th><th>D/C</th><th>وضعیت</th></tr>';
      const rows = (_summary.types || []).filter(g => !q || g.type_id.toLowerCase().includes(q) || g.bot_section.toLowerCase().includes(q) || g.top_section.toLowerCase().includes(q));
      tbody.innerHTML = rows.map(g => {
        const r = g.design_result || {};
        const selCls = g.type_id === _selectedTypeId ? 'style="background:rgba(56,189,248,0.16);cursor:pointer;"' : 'style="cursor:pointer;"';
        const trTxt = r.has_taper_1_6 ? `کله‌قندی ۱:۶ (L=${Math.round(r.taper_length_mm)})` : (r.flange_filler_t_mm > 0 ? r.flange_filler_spec : 'هم‌سایز');
        const webTxt = r.splice_method === 'INDIRECT_BOLTED' ? `${r.total_bolts_per_splice}×${r.bolt_name}-${r.bolt_grade}` : (r.web_plate_spec || '-');
        const ovTag = g.is_custom_override ? ' <span class="pill warn" style="font-size:10px;">دستی</span>' : '';
        const rotTag = g.is_rotated_90 ? ' <span class="pill info" style="font-size:10px;">90°</span>' : '';
        const gravTag = g.is_gravity_only ? ' <span class="pill" style="font-size:10px;">ثقلی</span>' : '';
        return `<tr ${selCls} onclick="ColumnSpliceUI.selectType('${g.type_id}')">
          <td class="ltr"><strong>${g.type_id}</strong>${ovTag}${rotTag}${gravTag}</td>
          <td>${g.member_count}</td>
          <td class="ltr">${g.bot_section} → ${g.top_section}</td>
          <td>${_methodBadge(r.splice_method)}</td>
          <td class="ltr">${r.seismic_system || '-'}</td>
          <td>${trTxt}</td>
          <td class="ltr">${r.flange_plate_spec || '-'}</td>
          <td class="ltr">${webTxt}</td>
          <td class="ltr">${Math.round(r.splice_elev_above_floor_mm || 0)}</td>
          <td class="ltr">${Number(r.weight_steel_kg || 0).toFixed(1)}</td>
          <td class="ltr"><strong>${Number(r.max_dcr || 0).toFixed(3)}</strong></td>
          <td><span class="pill ${r.is_ok ? 'ok' : 'err'}">${r.is_ok ? 'OK' : 'NG'}</span></td>
        </tr>`;
      }).join('') || '<tr><td colspan="12" style="text-align:center;color:var(--muted);">موردی یافت نشد.</td></tr>';
    } else {
      thead.innerHTML = '<tr><th>تیپ</th><th>برچسب ستون</th><th>طبقه پایین → بالا</th><th>مختصات (X, Y)</th><th>تراز کف / درز (m)</th><th>Nu (kN)</th><th>Mu (kN·m)</th><th>Vu (kN)</th><th>D/C</th><th>وضعیت</th></tr>';
      const recs = [];
      for (const g of (_summary.types || [])) {
        for (const m of (g.member_records || [])) {
          if (!q || g.type_id.toLowerCase().includes(q) || String(m.label || '').toLowerCase().includes(q) || String(m.story_top || '').toLowerCase().includes(q)) {
            recs.push({ tid: g.type_id, ...m });
          }
        }
      }
      tbody.innerHTML = recs.slice(0, 400).map(m => `<tr style="cursor:pointer;" onclick="ColumnSpliceUI.selectType('${m.tid}')">
        <td class="ltr"><strong>${m.tid}</strong></td>
        <td class="ltr">${m.label}</td>
        <td class="ltr">${m.story_bot} → ${m.story_top}</td>
        <td class="ltr">(${m.x_m}, ${m.y_m})</td>
        <td class="ltr">${m.z_floor_m} → <strong>${m.z_splice_m}</strong></td>
        <td class="ltr">${m.Nu_kN}</td><td class="ltr">${m.Mu_kNm}</td><td class="ltr">${m.Vu_kN}</td>
        <td class="ltr">${Number(m.dcr || 0).toFixed(3)}</td>
        <td><span class="pill ${m.is_ok ? 'ok' : 'err'}">${m.is_ok ? 'OK' : 'NG'}</span></td>
      </tr>`).join('') || '<tr><td colspan="10" style="text-align:center;color:var(--muted);">موردی یافت نشد.</td></tr>';
    }
  }

  function selectType(typeId) {
    if (!_summary) return;
    const grp = (_summary.types || []).find(g => g.type_id === typeId);
    if (!grp || !grp.design_result) return;
    _selectedTypeId = typeId;
    const r = grp.design_result;

    $('csSelTitle').textContent = `${grp.type_id} — ${grp.bot_section} → ${grp.top_section} (${grp.member_count} موقعیت)`;
    $('csSelSubtitle').textContent = `روش: ${r.splice_method} | سیستم: ${r.seismic_system} | Fcr=${r.Fcr_col_mpa} MPa | Puf=${r.Puf_kN} kN | تراز درز=${Math.round(r.splice_elev_above_floor_mm)}mm`;

    $('csOvMethod').value = r.splice_method || 'DIRECT_CJP';
    $('csOvLoc').value = r.splice_location || 'FIELD';
    $('csOvElec').value = r.flange_weld_electrode || 'E70';
    $('csOvBoltGrade').value = r.bolt_grade || '10.9';
    $('csOvFlT').value = r.flange_plate_t_mm ? Math.round(r.flange_plate_t_mm) : '';
    $('csOvFlAw').value = r.flange_weld_aw_mm ? Math.round(r.flange_weld_aw_mm) : '';
    $('csOvWebT').value = r.web_plate_t_mm ? Math.round(r.web_plate_t_mm) : '';
    $('csOvBoltName').value = r.bolt_name || '';

    _renderChecks($('csChecksBody'), $('csWarningsBox'), r);
    const svg = _drawSvg2D(r, grp.type_id);
    if (window.ColumnSplice3D && ColumnSplice3D.show) ColumnSplice3D.show('cs3dHost', svg, r);
    renderTable();
  }

  function _renderChecks(tbody, warnBox, r) {
    if (tbody) {
      tbody.innerHTML = (r.checks || []).map(c => `<tr>
        <td>${c.name}</td>
        <td class="ltr">${c.code_ref || '-'}</td>
        <td class="ltr">${Number(c.demand || 0).toFixed(2)}</td>
        <td class="ltr">${Number(c.capacity || 0).toFixed(2)} ${c.unit || ''}</td>
        <td class="ltr"><strong>${Number(c.dcr || 0).toFixed(3)}</strong></td>
        <td><span class="pill ${c.is_ok ? 'ok' : 'err'}">${c.is_ok ? 'OK' : 'NG'}</span></td>
        <td style="font-size:11px;color:var(--muted);">${c.formula_note || ''}</td>
      </tr>`).join('');
    }
    if (warnBox) {
      const ws = r.warnings || [];
      warnBox.style.display = ws.length ? 'block' : 'none';
      warnBox.innerHTML = ws.map(w => `<div>⚠ ${w}</div>`).join('');
    }
  }

  async function applySingleOverride() {
    if (!_selectedTypeId) return;
    const ov = {
      splice_method: _val('csOvMethod', 'DIRECT_CJP'),
      splice_location: _val('csOvLoc', 'FIELD'),
      electrode_grade: _val('csOvElec', 'E70'),
      bolt_grade: _val('csOvBoltGrade', '10.9'),
      override_flange_t_mm: _num('csOvFlT', 0),
      override_flange_aw_mm: _num('csOvFlAw', 0),
      override_web_t_mm: _num('csOvWebT', 0),
      override_bolt_name: _val('csOvBoltName', ''),
    };
    const data = await _call('override_column_splice_type', [_selectedTypeId, ov, false], `در حال بازکنترل دستی ${_selectedTypeId}...`);
    if (!data) return;
    _summary = data;
    renderAll();
    selectType(_selectedTypeId);
    _toast(`✔ تیپ ${_selectedTypeId} با مشخصات دستی بازکنترل شد.`, 'ok');
  }

  async function resetSingleOverride() {
    if (!_selectedTypeId) return;
    const data = await _call('override_column_splice_type', [_selectedTypeId, {}, true], `در حال بازنشانی ${_selectedTypeId}...`);
    if (!data) return;
    _summary = data;
    renderAll();
    selectType(_selectedTypeId);
    _toast(`↺ تیپ ${_selectedTypeId} به طراحی خودکار بازگشت.`, 'ok');
  }

  function loadAsghariPreset(key) {
    const set = (id, v) => { const el = $(id); if (el) el.value = v; };
    if (key === '15-40') {
      set('csmShape', 'I'); set('csmMethod', 'INDIRECT_WELDED'); set('csmSys', 'NON_SEISMIC'); set('csmBasis', 'EXACT');
      set('csmDBot', 340); set('csmBfBot', 300); set('csmTfBot', 21.5); set('csmTwBot', 12);
      set('csmDTop', 300); set('csmBfTop', 300); set('csmTfTop', 19); set('csmTwTop', 11);
      set('csmNu', 1500); set('csmMu', 180); set('csmVu', 240); set('csmH', 4.0); set('csmFyCol', 240); set('csmElec', 'E60');
    } else if (key === '15-41') {
      set('csmShape', 'BOX'); set('csmMethod', 'INDIRECT_WELDED'); set('csmSys', 'NON_SEISMIC'); set('csmBasis', 'EXACT');
      set('csmDBot', 500); set('csmBfBot', 500); set('csmTfBot', 40); set('csmTwBot', 40);
      set('csmDTop', 500); set('csmBfTop', 500); set('csmTfTop', 30); set('csmTwTop', 30);
      set('csmNu', 6000); set('csmMu', 1200); set('csmVu', 600); set('csmH', 4.0); set('csmFyCol', 240); set('csmElec', 'E60');
    } else if (key === '15-42') {
      set('csmShape', 'I'); set('csmMethod', 'INDIRECT_WELDED'); set('csmSys', 'NON_SEISMIC'); set('csmBasis', 'APPROX_CAPACITY');
      set('csmDBot', 360); set('csmBfBot', 300); set('csmTfBot', 30); set('csmTwBot', 20);
      set('csmDTop', 350); set('csmBfTop', 300); set('csmTfTop', 25); set('csmTwTop', 20);
      set('csmNu', 0); set('csmMu', 0); set('csmVu', 0); set('csmH', 4.0); set('csmFyCol', 240); set('csmElec', 'E60');
    } else if (key === 'bolted-imf') {
      set('csmShape', 'I'); set('csmMethod', 'INDIRECT_BOLTED'); set('csmSys', 'IMF'); set('csmBasis', 'EXACT');
      set('csmDBot', 340); set('csmBfBot', 300); set('csmTfBot', 21.5); set('csmTwBot', 12);
      set('csmDTop', 300); set('csmBfTop', 300); set('csmTfTop', 19); set('csmTwTop', 11);
      set('csmNu', 1500); set('csmMu', 180); set('csmVu', 240); set('csmH', 4.0); set('csmFyCol', 240); set('csmElec', 'E70');
    } else if (key === 'cjp-taper') {
      set('csmShape', 'BOX'); set('csmMethod', 'DIRECT_CJP'); set('csmSys', 'C_SMF'); set('csmBasis', 'EXACT');
      set('csmDBot', 1250); set('csmBfBot', 500); set('csmTfBot', 50); set('csmTwBot', 50);
      set('csmDTop', 1000); set('csmBfTop', 500); set('csmTfTop', 50); set('csmTwTop', 50);
      set('csmNu', 12000); set('csmMu', 3500); set('csmVu', 900); set('csmH', 4.0); set('csmFyCol', 340); set('csmElec', 'E70');
    }
    runManualCalc();
  }

  async function runManualCalc() {
    const payload = {
      shape_family: _val('csmShape', 'I'),
      splice_method: _val('csmMethod', 'INDIRECT_WELDED'),
      seismic_system: _val('csmSys', 'NON_SEISMIC'),
      design_basis: _val('csmBasis', 'EXACT'),
      d_bot_mm: _num('csmDBot', 340), bf_bot_mm: _num('csmBfBot', 300), tf_bot_mm: _num('csmTfBot', 21.5), tw_bot_mm: _num('csmTwBot', 12),
      d_top_mm: _num('csmDTop', 300), bf_top_mm: _num('csmBfTop', 300), tf_top_mm: _num('csmTfTop', 19), tw_top_mm: _num('csmTwTop', 11),
      Nu_kN: _num('csmNu', 1500), Mu_kNm: _num('csmMu', 180), Vu_kN: _num('csmVu', 240),
      col_height_m: _num('csmH', 4.0), fy_col_mpa: _num('csmFyCol', 240),
      electrode_grade: _val('csmElec', 'E70'), bolt_grade: _val('csmBoltGrade', '10.9'),
      bolt_connection_mode: _val('csmBoltMode', 'SLIP_CRITICAL'),
    };
    const d = await _call('run_column_splice_manual', [payload], 'در حال حل دستی وصله ستون...');
    if (!d) return;
    _manualRes = d;
    $('csmSummaryBanner').innerHTML =
      `<strong>نتیجه:</strong> ${_methodBadge(d.splice_method)} | ` +
      `بال: <span class="ltr">${d.flange_plate_spec}</span> | جان: <span class="ltr">${d.web_plate_spec}</span> | ` +
      `پرکننده: <span class="ltr">${d.flange_filler_spec || 'ندارد'}</span> | ` +
      `${d.has_taper_1_6 ? `کله‌قندی ۱:۶ (L=${Math.round(d.taper_length_mm)}mm) | ` : ''}` +
      `Fcr=${d.Fcr_col_mpa} MPa | Puf=${d.Puf_kN} kN | D/C=<strong>${Number(d.max_dcr || 0).toFixed(3)}</strong> ` +
      `<span class="pill ${d.is_ok ? 'ok' : 'err'}">${d.is_ok ? 'OK' : 'NG'}</span>`;
    _renderChecks($('csmChecksBody'), $('csmWarningsBox'), d);
    const svg = _drawSvg2D(d, 'MANUAL');
    if (window.ColumnSplice3D && ColumnSplice3D.show) ColumnSplice3D.show('csm3dHost', svg, d);
    _toast(`✔ طراحی دستی وصله ستون انجام شد (D/C = ${Number(d.max_dcr || 0).toFixed(3)})`, 'ok');
  }

  async function exportWord() {
    const d = await _call('export_column_splice_word_dialog', [true], 'در حال تولید دفترچه Word وصله ستون...');
    if (d && !d.cancelled && d.path) _toast('✔ دفترچه Word وصله ستون ذخیره شد: ' + d.path, 'ok');
  }
  async function exportExcel() {
    const d = await _call('export_column_splice_excel_dialog', [], 'در حال تولید فایل Excel وصله ستون...');
    if (d && !d.cancelled && d.path) _toast('✔ فایل Excel وصله ستون ذخیره شد: ' + d.path, 'ok');
  }
  async function exportDXF() {
    const d = await _call('export_column_splice_dxf_dialog', [], 'در حال تولید شیت‌های اتوکد DXF وصله ستون (S-11)...');
    if (d && !d.cancelled && d.path) _toast(`✔ فایل DXF وصله ستون ذخیره شد (${d.sheets} شیت A1): ${d.path}`, 'ok');
  }

  return {
    onPageOpen, refreshStories, runDesign, selectType, switchBottomTab, renderTable,
    applySingleOverride, resetSingleOverride, loadAsghariPreset, runManualCalc,
    exportWord, exportExcel, exportDXF,
  };
})();
