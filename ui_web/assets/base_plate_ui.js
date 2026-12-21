/* ui_web/assets/base_plate_ui.js — کنترلر کامل منوی ۱۱: طراحی کف‌ستون */
window.BasePlateUI = (() => {
  const $ = (id) => document.getElementById(id);
  const st = { summary: null, selectedTypeId: null, manualResult: null };

  function _setBusy(busy, msg = 'آماده به کار') {
    const ind = $('busyIndicator');
    if (ind) ind.classList.toggle('busy', Boolean(busy));
    const txt = $('busyText');
    if (txt) txt.textContent = msg;
    const btn = $('btnRunBpDesign');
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
    const box = $('toastBox');
    if (!box) return;
    box.textContent = msg;
    box.className = 'toast ' + kind;
    box.style.display = 'block';
    clearTimeout(box._tm);
    box._tm = setTimeout(() => { box.style.display = 'none'; }, 4500);
  }

  async function _call(fn, args, msg) {
    if (!window.pywebview || !window.pywebview.api) {
      _toast('ارتباط با هسته پایتون برقرار نیست.', 'err');
      return null;
    }
    _setBusy(true, msg || 'در حال پردازش...');
    await new Promise((r) => requestAnimationFrame(() => setTimeout(r, 16)));
    try {
      const res = await window.pywebview.api[fn](...(args || []));
      if (!res || !res.ok) {
        const em = (res && res.error) || 'خطا در اجرا';
        _toast(em, 'err');
        _appendLog('✖ ' + em, 'ERROR');
        return null;
      }
      return res.data;
    } catch (e) {
      _toast(String(e), 'err');
      _appendLog('✖ ' + String(e), 'ERROR');
      return null;
    } finally {
      _setBusy(false, 'آماده به کار');
    }
  }

  function onPageOpen() {}

  function _readProjectParams() {
    const fy = Number($('bpPlateFy') ? $('bpPlateFy').value : 240) || 240;
    return {
      story_filter: $('bpStory') ? $('bpStory').value : 'ALL',
      fixity_mode: $('bpFixity') ? $('bpFixity').value : 'FIXED',
      bearing_method: $('bpMethod') ? $('bpMethod').value : 'UNIFORM',
      apply_seismic_10_3_2_14: $('bpSeismic') ? $('bpSeismic').checked : true,
      fc_mpa: Number($('bpFc') ? $('bpFc').value : 25) || 25,
      pedestal_height_mm: Number($('bpPedH') ? $('bpPedH').value : 1000) || 1000,
      pedestal_location: $('bpLoc') ? $('bpLoc').value : 'CENTER',
      edge_clearance_c_mm: Number($('bpClearC') ? $('bpClearC').value : 500) || 500,
      plate_fy_mpa: fy,
      plate_fu_mpa: fy >= 340 ? 510 : 370,
      anchor_grade: $('bpAnchorGrade') ? $('bpAnchorGrade').value : 'CK45',
      grout_thickness_mm: Number($('bpGrout') ? $('bpGrout').value : 50) || 50,
      max_unstiffened_tp_mm: Number($('bpMaxTp') ? $('bpMaxTp').value : 40) || 40,
      stiffener_mode: $('bpStiffMode') ? $('bpStiffMode').value : 'AUTO',
      shear_key_mode: $('bpSkMode') ? $('bpSkMode').value : 'AUTO',
    };
  }

  function _drawSvg2D(r, titleTag) {
    const B = Math.max(300, r.B_mm || 500), D = Math.max(300, r.D_mm || 500);
    const sc = 170 / Math.max(B, D);
    const bw = B * sc, bh = D * sc;
    const cx1 = 160, cy1 = 140;
    const dw = (r.col_d_mm || 300) * sc, bf = (r.col_bf_mm || 300) * sc;
    const isBox = String(r.shape_family || '').toUpperCase() === 'BOX' || r.is_cft;
    const nr = Math.max(2, r.n_rows_along_B || 2), nc = Math.max(2, r.n_cols_along_D || 2);
    const ed = Math.max(10, (r.edge_dist_mm || 60) * sc);
    let bolts = '';
    for (let i = 0; i < nr; i++) {
      const bx = (cx1 - bw / 2 + ed) + i * (bw - 2 * ed) / Math.max(1, nr - 1);
      for (let j = 0; j < nc; j++) {
        if (nr === 3 && i === 1 && j > 0 && j < nc - 1) continue;
        const by = (cy1 - bh / 2 + ed) + j * (bh - 2 * ed) / Math.max(1, nc - 1);
        bolts += `<circle cx="${bx.toFixed(1)}" cy="${by.toFixed(1)}" r="4.5" fill="#ef4444" stroke="#fff" stroke-width="1"/>`;
      }
    }
    const yW = Math.min(bw, (r.Y_mm || 0) * sc);
    const bearRect = yW > 2 ? `<rect x="${(cx1 + bw / 2 - yW).toFixed(1)}" y="${(cy1 - bh / 2).toFixed(1)}" width="${yW.toFixed(1)}" height="${bh.toFixed(1)}" fill="#22c55e" fill-opacity="0.22"/>` : '';
    const colSvg = isBox
      ? `<rect x="${(cx1 - dw / 2).toFixed(1)}" y="${(cy1 - bf / 2).toFixed(1)}" width="${dw.toFixed(1)}" height="${bf.toFixed(1)}" fill="${r.is_cft ? '#64748b' : '#0284c7'}" fill-opacity="0.65" stroke="#38bdf8" stroke-width="2.2"/>`
      : `<rect x="${(cx1 - dw / 2).toFixed(1)}" y="${(cy1 - bf / 2).toFixed(1)}" width="8" height="${bf.toFixed(1)}" fill="#38bdf8"/><rect x="${(cx1 + dw / 2 - 8).toFixed(1)}" y="${(cy1 - bf / 2).toFixed(1)}" width="8" height="${bf.toFixed(1)}" fill="#38bdf8"/><rect x="${(cx1 - dw / 2 + 8).toFixed(1)}" y="${(cy1 - 4).toFixed(1)}" width="${Math.max(4, dw - 16).toFixed(1)}" height="8" fill="#38bdf8"/>`;
    const ventSvg = (r.air_vent_hole_mm || 0) >= 40 ? `<circle cx="${cx1}" cy="${cy1}" r="7" fill="none" stroke="#38bdf8" stroke-width="1.3" stroke-dasharray="3,2"/>` : '';
    const stiffSvg = r.has_stiffeners
      ? `<line x1="${(cx1 - bw / 2).toFixed(1)}" y1="${(cy1 - bf / 2).toFixed(1)}" x2="${(cx1 + bw / 2).toFixed(1)}" y2="${(cy1 - bf / 2).toFixed(1)}" stroke="#f97316" stroke-width="3"/><line x1="${(cx1 - bw / 2).toFixed(1)}" y1="${(cy1 + bf / 2).toFixed(1)}" x2="${(cx1 + bw / 2).toFixed(1)}" y2="${(cy1 + bf / 2).toFixed(1)}" stroke="#f97316" stroke-width="3"/>`
      : '';

    return `<svg viewBox="0 0 640 280" style="width:100%;height:100%;background:var(--canvas-bg);">
      <text x="160" y="20" text-anchor="middle" fill="var(--text)" font-size="11.5" font-weight="800" font-family="Consolas">Plan — ${titleTag} (PL ${Math.round(B)}×${Math.round(D)}×${Math.round(r.tp_mm)})</text>
      <rect x="${(cx1 - bw / 2).toFixed(1)}" y="${(cy1 - bh / 2).toFixed(1)}" width="${bw.toFixed(1)}" height="${bh.toFixed(1)}" fill="#334155" stroke="#94a3b8" stroke-width="2"/>
      ${bearRect}${stiffSvg}${colSvg}${ventSvg}${bolts}
      <text x="160" y="260" text-anchor="middle" fill="#94a3b8" font-size="10.5" font-family="Consolas">${r.n_anchors_total}Ø${Math.round(r.anchor_diam_draw_mm)} (${r.anchor_grade}) | Y=${Math.round(r.Y_mm || 0)}mm | fup=${Number(r.fup_mpa || 0).toFixed(1)} MPa</text>
      <text x="470" y="20" text-anchor="middle" fill="var(--text)" font-size="11.5" font-weight="800" font-family="Consolas">Elevation — ${r.fixity_mode} / ${r.bearing_method}</text>
      <rect x="350" y="166" width="240" height="84" fill="#475569" fill-opacity="0.35" stroke="#64748b" stroke-width="1.5"/>
      <rect x="380" y="150" width="180" height="16" fill="#eab308" fill-opacity="0.45" stroke="#ca8a04"/>
      <rect x="385" y="136" width="170" height="14" fill="#64748b" stroke="#cbd5e1" stroke-width="1.6"/>
      <rect x="435" y="42" width="70" height="94" fill="#0284c7" fill-opacity="0.65" stroke="#38bdf8" stroke-width="1.8"/>
      ${r.has_stiffeners ? '<polygon points="388,136 435,136 435,76 420,76 388,120" fill="#f97316" fill-opacity="0.8"/><polygon points="505,136 552,136 552,120 520,76 505,76" fill="#f97316" fill-opacity="0.8"/>' : ''}
      ${r.has_shear_key ? `<rect x="456" y="150" width="28" height="58" fill="#0ea5e9" stroke="#e0f2fe" stroke-width="1.4"/><text x="470" y="224" text-anchor="middle" fill="#38bdf8" font-size="9.5" font-family="Consolas">SK: ${r.shear_key_profile}</text>` : ''}
      <line x1="402" y1="115" x2="402" y2="232" stroke="#ef4444" stroke-width="3"/><line x1="538" y1="115" x2="538" y2="232" stroke="#ef4444" stroke-width="3"/>
      <text x="470" y="264" text-anchor="middle" fill="#fbbf24" font-size="10" font-family="Consolas">Grout ${r.grout_mm}mm | Embed ${r.anchor_embed_mm}mm | Tu=${Number(r.Tu_kN || 0).toFixed(0)}kN</text>
    </svg>`;
  }

  function _renderChecks(tbodyId, warnId, r) {
    const body = $(tbodyId);
    if (body) {
      body.innerHTML = (r.checks || []).map((c) => `<tr>
        <td>${c.name}<div style="font-size:10.5px;color:var(--muted)" class="ltr">${c.note || ''}</div></td>
        <td class="ltr">${c.clause}</td>
        <td class="ltr">${Number(c.demand).toFixed(2)} / ${Number(c.capacity).toFixed(2)} ${c.unit}</td>
        <td>${c.is_ok ? '<span class="pill ok">قبول</span>' : '<span class="pill err">رد</span>'}</td>
      </tr>`).join('');
    }
    if ($(warnId)) {
      const info = `<div style="color:#7dd3fc;font-size:11.5px;margin-top:4px;">ℹ رژیم: <b>${r.regime}</b> | e=${r.e_mm} / e_crit=${r.e_crit_mm} / Y=${r.Y_mm} mm | Tu=${r.Tu_kN} kN | خاموت: ${r.confinement_ties_spec} | جوش ستون: ${r.weld_col_to_plate_spec}</div>`;
      const warns = (r.warnings || []).map((w) => `<div style="color:#fbbf24;font-size:11.5px;margin-top:3px;">⚠ ${w}</div>`).join('');
      $(warnId).innerHTML = info + warns;
    }
  }

  async function runDesign() {
    const p = _readProjectParams();
    _appendLog(`▶ شروع تحلیل و تیپ‌بندی کف‌ستون‌ها (${p.fixity_mode} / ${p.bearing_method} | طبقه: ${p.story_filter})...`, 'INFO');
    const d = await _call('run_base_plate_design', [p], 'در حال تحلیل، کنترل بند ۱۰-۳-۲-۱۴ و تیپ‌بندی کف‌ستون‌ها...');
    if (!d) return;
    st.summary = d;
    st.selectedTypeId = null;
    if ($('kpiBpCols')) $('kpiBpCols').textContent = String(d.total_base_columns || 0);
    if ($('kpiBpTypes')) $('kpiBpTypes').textContent = String(d.total_types || 0);
    if ($('kpiBpOk')) $('kpiBpOk').textContent = `${d.total_ok} / ${d.total_base_columns}`;
    if ($('kpiBpAnchors')) $('kpiBpAnchors').textContent = Number(d.total_anchors || 0).toLocaleString('en-US');
    if ($('kpiBpWeight')) $('kpiBpWeight').textContent = `${Math.round(d.total_steel_weight_kg || 0).toLocaleString('en-US')} kg`;
    renderTable();
    if (d.types && d.types.length) selectType(d.types[0].type_id);
    _toast(`✔ طراحی کف‌ستون تکمیل شد: ${d.total_base_columns} ستون در ${d.total_types} تیپ (${d.total_ok} قبول | ${d.total_ng} رد)`);
  }

  function renderTable() {
    const tbody = $('tblBpTypesBody');
    if (!tbody || !st.summary) return;
    const q = ($('bpSearch') ? $('bpSearch').value : '').trim().toLowerCase();
    const list = (st.summary.types || []).filter((t) =>
      !q || t.type_id.toLowerCase().includes(q) || t.section_name.toLowerCase().includes(q)
    );
    if (!list.length) {
      tbody.innerHTML = '<tr><td colspan="8" style="text-align:center;color:var(--muted)">تیپی یافت نشد.</td></tr>';
      return;
    }
    tbody.innerHTML = list.map((t) => {
      const r = t.design_result;
      const sel = st.selectedTypeId === t.type_id ? ' class="selected"' : '';
      const stTxt = r.has_stiffeners ? `${r.stiffener_count_total}×PL${r.stiffener_thk_mm}` : '-';
      const skTxt = r.has_shear_key ? `${r.shear_key_profile}` : '-';
      return `<tr${sel} onclick="BasePlateUI.selectType('${t.type_id}')" style="cursor:pointer;">
        <td class="ltr"><strong>${t.type_id}</strong></td>
        <td class="ltr">${t.section_name}</td>
        <td class="num">${t.member_count}</td>
        <td class="ltr">PL ${Math.round(r.B_mm)}×${Math.round(r.D_mm)}×${Math.round(r.tp_mm)}</td>
        <td class="ltr">${r.n_anchors_total}Ø${Math.round(r.anchor_diam_draw_mm)} (${r.anchor_grade})</td>
        <td class="ltr">${stTxt} / ${skTxt}</td>
        <td class="num" style="font-weight:700;color:${r.is_ok ? '#22c55e' : '#ef4444'}">${Number(r.max_dcr).toFixed(2)}</td>
        <td>${r.is_ok ? '<span class="pill ok">قبول</span>' : '<span class="pill err">رد</span>'}</td>
      </tr>`;
    }).join('');
  }

  function selectType(tid) {
    if (!st.summary) return;
    const grp = (st.summary.types || []).find((t) => t.type_id === tid);
    if (!grp) return;
    st.selectedTypeId = tid;
    renderTable();
    const r = grp.design_result;
    if ($('bpDetailTitle')) {
      $('bpDetailTitle').textContent = `${grp.type_id} — ${grp.section_name} (${grp.member_count} ستون | عامل حاکم: ${r.governing_check})`;
    }
    const svg = _drawSvg2D(r, grp.type_id);
    if (window.BasePlate3D) BasePlate3D.show('bp3dBox', svg, r);
    _renderChecks('tblBpChecks', 'bpDetailWarns', r);
  }

  function loadAsghariPreset(code) {
    const map = {
      '17-7':  { sec: 'IPB300', fam: 'I', d: 300, bf: 300, tf: 19, tw: 11, pu: 2400, mx: 96,  my: 0, vx: 45,  vy: 0, fc: 20, h: 700,  loc: 'EDGE',   c: 100,  grade: 'S240', meth: 'UNIFORM',    B: 500, D: 500, edge: 50, st: 'NEVER', sk: 'NEVER' },
      '17-9':  { sec: 'H360x350', fam: 'I', d: 360, bf: 350, tf: 30, tw: 30, pu: 2100, mx: 672, my: 0, vx: 345, vy: 0, fc: 25, h: 1500, loc: 'CENTER', c: 3000, grade: 'CK45', meth: 'UNIFORM',    B: 650, D: 650, edge: 65, st: 'AUTO',  sk: 'NEVER' },
      '17-10': { sec: 'H230x200', fam: 'I', d: 230, bf: 200, tf: 15, tw: 15, pu: -420, mx: 88.2,my: 0, vx: 45,  vy: 0, fc: 25, h: 800,  loc: 'CORNER', c: 0,    grade: 'CK45', meth: 'UNIFORM',    B: 450, D: 450, edge: 55, st: 'NEVER', sk: 'NEVER' },
      '17-11': { sec: 'H290x250', fam: 'I', d: 290, bf: 250, tf: 20, tw: 20, pu: 0,    mx: 360, my: 0, vx: 112.5,vy: 0,fc: 25, h: 1200, loc: 'CENTER', c: 2000, grade: 'CK45', meth: 'UNIFORM',    B: 600, D: 600, edge: 60, st: 'NEVER', sk: 'ALWAYS' },
      '17-15': { sec: 'H360x350', fam: 'I', d: 360, bf: 350, tf: 30, tw: 30, pu: 2100, mx: 672, my: 0, vx: 345, vy: 0, fc: 25, h: 1500, loc: 'CENTER', c: 3000, grade: 'CK45', meth: 'TRIANGULAR', B: 650, D: 650, edge: 65, st: 'NEVER', sk: 'NEVER' },
    };
    const p = map[code];
    if (!p) return;
    const set = (id, v) => { if ($(id)) $(id).value = String(v); };
    set('bpManSec', p.sec); set('bpManFam', p.fam);
    set('bpManD', p.d); set('bpManBf', p.bf); set('bpManTf', p.tf); set('bpManTw', p.tw);
    set('bpManPu', p.pu); set('bpManMx', p.mx); set('bpManMy', p.my); set('bpManVx', p.vx); set('bpManVy', p.vy);
    set('bpManFc', p.fc); set('bpManLoc', p.loc); set('bpManC', p.c); set('bpManGrade', p.grade);
    set('bpManMeth', p.meth); set('bpManB', p.B); set('bpManDpl', p.D); set('bpManEdge', p.edge);
    set('bpManStiff', p.st); set('bpManSk', p.sk);
    runManualCalc();
  }

  async function runManualCalc() {
    const payload = {
      section_name: $('bpManSec').value || 'IPB300',
      shape_family: $('bpManFam').value || 'I',
      col_d_mm: Number($('bpManD').value) || 300,
      col_bf_mm: Number($('bpManBf').value) || 300,
      col_tf_mm: Number($('bpManTf').value) || 19,
      col_tw_mm: Number($('bpManTw').value) || 11,
      Pu_kN: Number($('bpManPu').value) || 0,
      Mux_kNm: Number($('bpManMx').value) || 0,
      Muy_kNm: Number($('bpManMy').value) || 0,
      Vx_kN: Number($('bpManVx').value) || 0,
      Vy_kN: Number($('bpManVy').value) || 0,
      fc_mpa: Number($('bpManFc').value) || 25,
      pedestal_location: $('bpManLoc').value || 'CENTER',
      edge_clearance_c_mm: Number($('bpManC').value) || 500,
      anchor_grade: $('bpManGrade').value || 'CK45',
      bearing_method: $('bpManMeth').value || 'UNIFORM',
      override_B_mm: Number($('bpManB').value) || 0,
      override_D_mm: Number($('bpManDpl').value) || 0,
      override_edge_dist_mm: Number($('bpManEdge').value) || 0,
      stiffener_mode: $('bpManStiff').value || 'AUTO',
      shear_key_mode: $('bpManSk').value || 'AUTO',
      grout_thickness_mm: 50,
    };
    const r = await _call('run_manual_base_plate_calc', [payload], 'در حال حل دستی کف‌ستون (LRFD)...');
    if (!r) return;
    st.manualResult = r;
    if ($('bpManTitle')) {
      $('bpManTitle').textContent = `نتیجه دستی: PL ${Math.round(r.B_mm)}×${Math.round(r.D_mm)}×${Math.round(r.tp_mm)} | ${r.n_anchors_total}Ø${Math.round(r.anchor_diam_draw_mm)} (${r.anchor_grade}) | Y=${r.Y_mm}mm | Tu=${r.Tu_kN}kN | ${r.is_ok ? 'قبول (OK)' : 'رد (NG)'}`;
    }
    const svg = _drawSvg2D(r, 'MANUAL');
    if (window.BasePlate3D) BasePlate3D.show('bpMan3dBox', svg, r);
    _renderChecks('tblBpManChecks', 'bpManWarns', r);
    _toast(`✔ محاسبه دستی انجام شد: PL ${Math.round(r.B_mm)}×${Math.round(r.D_mm)}×${Math.round(r.tp_mm)} | Max D/C = ${r.max_dcr}`);
  }

  async function exportWord() {
    const d = await _call('export_base_plate_word_dialog', [true], 'در حال تولید دفترچه محاسبات Word کف‌ستون (MathCAD OMML)...');
    if (d && d.path) _toast(`✔ دفترچه Word کف‌ستون ذخیره شد: ${d.path}`);
  }
  async function exportExcel() {
    const d = await _call('export_base_plate_excel_dialog', [], 'در حال تولید فایل Excel کف‌ستون...');
    if (d && d.path) _toast(`✔ فایل Excel کف‌ستون ذخیره شد: ${d.path}`);
  }
  async function exportDXF() {
    const d = await _call('export_base_plate_dxf_dialog', [], 'در حال تولید نقشه اجرایی اتوکد کف‌ستون (S-10)...');
    if (d && d.path) _toast(`✔ نقشه اتوکد کف‌ستون (S-10) ذخیره شد: ${d.path}`);
  }

  return {
    onPageOpen, runDesign, renderTable, selectType,
    loadAsghariPreset, runManualCalc,
    exportWord, exportExcel, exportDXF,
  };
})();
