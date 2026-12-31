/* ui_web/assets/base_plate_ui.js — کنترلر حرفه‌ای منوی ۱۱: کف‌ستون دوطرفه + ویرایش تکی + پلان تعاملی */
window.BasePlateUI = (() => {
  const $ = (id) => document.getElementById(id);
  const st = {
    summary: null,
    selectedTypeId: null,
    focusedColName: '',
    manualResult: null,
    bottomTab: 'types', // 'types' | 'members'
  };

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
    box._tm = setTimeout(() => { box.style.display = 'none'; }, 4800);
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
      fixity_mode: $('bpFixity') ? $('bpFixity').value : 'BIAXIAL_FIXED',
      bearing_method: $('bpMethod') ? $('bpMethod').value : 'UNIFORM',
      anchor_layout_pattern: $('bpAncPattern') ? $('bpAncPattern').value : 'AUTO',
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
    const sc = 175 / Math.max(B, D);
    const bw = B * sc, bh = D * sc;
    const cx1 = 160, cy1 = 142;
    const dw = (r.col_d_mm || 300) * sc, bf = (r.col_bf_mm || 300) * sc;
    const isBox = String(r.shape_family || '').toUpperCase() === 'BOX' || r.is_cft;
    const isPerimStiff = r.has_stiffeners && (String(r.stiffener_layout || '').includes('PERIMETER') || r.is_biaxial);

    const coords = (Array.isArray(r.anchor_coords_mm) && r.anchor_coords_mm.length)
      ? r.anchor_coords_mm
      : [[-B / 2 + 60, -D / 2 + 60], [B / 2 - 60, -D / 2 + 60], [B / 2 - 60, D / 2 - 60], [-B / 2 + 60, D / 2 - 60]];
    let bolts = '';
    for (const [xm, ym] of coords) {
      bolts += `<circle cx="${(cx1 + xm * sc).toFixed(1)}" cy="${(cy1 + ym * sc).toFixed(1)}" r="4.2" fill="#ef4444" stroke="#fff" stroke-width="1"/>`;
    }

    const yW = Math.min(bw, (r.Y_mm || 0) * sc);
    const bearRect = yW > 2 ? `<rect x="${(cx1 + bw / 2 - yW).toFixed(1)}" y="${(cy1 - bh / 2).toFixed(1)}" width="${yW.toFixed(1)}" height="${bh.toFixed(1)}" fill="#22c55e" fill-opacity="0.22"/>` : '';
    const colSvg = isBox
      ? `<rect x="${(cx1 - dw / 2).toFixed(1)}" y="${(cy1 - bf / 2).toFixed(1)}" width="${dw.toFixed(1)}" height="${bf.toFixed(1)}" fill="${r.is_cft ? '#64748b' : '#0284c7'}" fill-opacity="0.65" stroke="#38bdf8" stroke-width="2.2"/>`
      : `<rect x="${(cx1 - dw / 2).toFixed(1)}" y="${(cy1 - bf / 2).toFixed(1)}" width="8" height="${bf.toFixed(1)}" fill="#38bdf8"/><rect x="${(cx1 + dw / 2 - 8).toFixed(1)}" y="${(cy1 - bf / 2).toFixed(1)}" width="8" height="${bf.toFixed(1)}" fill="#38bdf8"/><rect x="${(cx1 - dw / 2 + 8).toFixed(1)}" y="${(cy1 - 4).toFixed(1)}" width="${Math.max(4, dw - 16).toFixed(1)}" height="8" fill="#38bdf8"/>`;
    const ventSvg = (r.air_vent_hole_mm || 0) >= 40 ? `<circle cx="${cx1}" cy="${cy1}" r="7" fill="none" stroke="#38bdf8" stroke-width="1.3" stroke-dasharray="3,2"/>` : '';

    let stiffSvg = '';
    if (r.has_stiffeners) {
      stiffSvg += `<line x1="${(cx1 - bw / 2).toFixed(1)}" y1="${(cy1 - bf / 2).toFixed(1)}" x2="${(cx1 + bw / 2).toFixed(1)}" y2="${(cy1 - bf / 2).toFixed(1)}" stroke="#f97316" stroke-width="2.8"/>`;
      stiffSvg += `<line x1="${(cx1 - bw / 2).toFixed(1)}" y1="${(cy1 + bf / 2).toFixed(1)}" x2="${(cx1 + bw / 2).toFixed(1)}" y2="${(cy1 + bf / 2).toFixed(1)}" stroke="#f97316" stroke-width="2.8"/>`;
      if (isPerimStiff) {
        stiffSvg += `<line x1="${(cx1 - dw / 2).toFixed(1)}" y1="${(cy1 - bh / 2).toFixed(1)}" x2="${(cx1 - dw / 2).toFixed(1)}" y2="${(cy1 + bh / 2).toFixed(1)}" stroke="#f97316" stroke-width="2.8"/>`;
        stiffSvg += `<line x1="${(cx1 + dw / 2).toFixed(1)}" y1="${(cy1 - bh / 2).toFixed(1)}" x2="${(cx1 + dw / 2).toFixed(1)}" y2="${(cy1 + bh / 2).toFixed(1)}" stroke="#f97316" stroke-width="2.8"/>`;
        stiffSvg += `<rect x="${(cx1 - bw / 2 + 2).toFixed(1)}" y="${(cy1 - bh / 2 + 2).toFixed(1)}" width="${(bw - 4).toFixed(1)}" height="${(bh - 4).toFixed(1)}" fill="none" stroke="#fb923c" stroke-width="2.2"/>`;
      }
    }

    return `<svg viewBox="0 0 640 285" style="width:100%;height:100%;background:var(--canvas-bg);">
      <text x="160" y="20" text-anchor="middle" fill="var(--text)" font-size="11.5" font-weight="800" font-family="Consolas">Plan — ${titleTag} (PL ${Math.round(B)}×${Math.round(D)}×${Math.round(r.tp_mm)})</text>
      <rect x="${(cx1 - bw / 2).toFixed(1)}" y="${(cy1 - bh / 2).toFixed(1)}" width="${bw.toFixed(1)}" height="${bh.toFixed(1)}" fill="#334155" stroke="#94a3b8" stroke-width="2"/>
      ${bearRect}${stiffSvg}${colSvg}${ventSvg}${bolts}
      <text x="160" y="264" text-anchor="middle" fill="#94a3b8" font-size="10.2" font-family="Consolas">${coords.length}Ø${Math.round(r.anchor_diam_draw_mm)} (${r.anchor_grade} | ${r.anchor_layout_pattern}) | Y=${Math.round(r.Y_mm || 0)}mm</text>
      <text x="470" y="20" text-anchor="middle" fill="var(--text)" font-size="11.5" font-weight="800" font-family="Consolas">Elevation — ${r.fixity_mode} / ${r.bearing_method}</text>
      <rect x="350" y="166" width="240" height="84" fill="#475569" fill-opacity="0.35" stroke="#64748b" stroke-width="1.5"/>
      <rect x="380" y="150" width="180" height="16" fill="#eab308" fill-opacity="0.45" stroke="#ca8a04"/>
      <rect x="385" y="136" width="170" height="14" fill="#64748b" stroke="#cbd5e1" stroke-width="1.6"/>
      <rect x="435" y="42" width="70" height="94" fill="#0284c7" fill-opacity="0.65" stroke="#38bdf8" stroke-width="1.8"/>
      ${r.has_stiffeners ? '<polygon points="388,136 435,136 435,76 420,76 388,116" fill="#f97316" fill-opacity="0.82"/><polygon points="505,136 552,136 552,116 520,76 505,76" fill="#f97316" fill-opacity="0.82"/>' : ''}
      ${r.has_shear_key ? `<rect x="456" y="150" width="28" height="58" fill="#0ea5e9" stroke="#e0f2fe" stroke-width="1.4"/><text x="470" y="224" text-anchor="middle" fill="#38bdf8" font-size="9.5" font-family="Consolas">SK: ${r.shear_key_profile}</text>` : ''}
      <line x1="402" y1="115" x2="402" y2="232" stroke="#ef4444" stroke-width="3"/><line x1="538" y1="115" x2="538" y2="232" stroke="#ef4444" stroke-width="3"/>
      <text x="470" y="266" text-anchor="middle" fill="#fbbf24" font-size="10" font-family="Consolas">Grout ${r.grout_mm}mm | Embed ${r.anchor_embed_mm}mm | Tu=${Number(r.Tu_kN || 0).toFixed(0)}kN</text>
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
      const biTxt = r.is_biaxial ? ` | دوطرفه: My=${r.muy_design_kNm}kNm (Y_y=${r.axis_y_Y_mm}mm, Tu_y=${r.axis_y_Tu_kN}kN)` : '';
      const info = `<div style="color:var(--accent);font-size:11.5px;margin-top:4px;">ℹ رژیم: <b>${r.regime}</b> | e=${r.e_mm} / e_crit=${r.e_crit_mm} / Y=${r.Y_mm} mm | Tu=${r.Tu_kN} kN${biTxt} | خاموت: ${r.confinement_ties_spec}</div>`;
      const warns = (r.warnings || []).map((w) => `<div style="color:#fbbf24;font-size:11.5px;margin-top:3px;">⚠ ${w}</div>`).join('');
      $(warnId).innerHTML = info + warns;
    }
  }

  function _applySummary(d) {
    st.summary = d;
    if ($('kpiBpCols')) $('kpiBpCols').textContent = String(d.total_base_columns || 0);
    if ($('kpiBpTypes')) $('kpiBpTypes').textContent = String(d.total_types || 0);
    if ($('kpiBpOk')) $('kpiBpOk').textContent = `${d.total_ok} / ${d.total_base_columns}`;
    if ($('kpiBpAnchors')) $('kpiBpAnchors').textContent = Number(d.total_anchors || 0).toLocaleString('en-US');
    if ($('kpiBpWeight')) $('kpiBpWeight').textContent = `${Math.round(d.total_steel_weight_kg || 0).toLocaleString('en-US')} kg`;

    // پر کردن فیلتر طبقه در پلان کف‌ستون‌ها
    const selPlSt = $('bpPlanStoryFilter');
    if (selPlSt) {
      const cur = selPlSt.value || 'ALL';
      const stSet = new Set();
      (d.plan_columns || []).forEach((c) => { if (c.story) stSet.add(c.story); });
      const opts = ['<option value="ALL">همه طبقات پایه</option>'].concat(
        Array.from(stSet).sort().map((s) => `<option value="${s}">${s}</option>`)
      );
      selPlSt.innerHTML = opts.join('');
      if (Array.from(stSet).includes(cur)) selPlSt.value = cur;
    }

    renderTable();
    renderPlanSVG();
  }

  async function runDesign() {
    const p = _readProjectParams();
    _appendLog(`▶ شروع تحلیل و تیپ‌بندی کف‌ستون‌ها (${p.fixity_mode} / ${p.bearing_method} | طبقه: ${p.story_filter})...`, 'INFO');
    const d = await _call('run_base_plate_design', [p], 'در حال تحلیل دوطرفه، کنترل بند ۱۰-۳-۲-۱۴ و تیپ‌بندی کف‌ستون‌ها...');
    if (!d) return;
    st.selectedTypeId = null;
    st.focusedColName = '';
    _applySummary(d);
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
      tbody.innerHTML = '<tr><td colspan="9" style="text-align:center;color:var(--muted)">تیپی یافت نشد.</td></tr>';
      return;
    }
    tbody.innerHTML = list.map((t) => {
      const r = t.design_result;
      const sel = st.selectedTypeId === t.type_id ? ' class="selected"' : '';
      const stTxt = r.has_stiffeners ? `${r.stiffener_count_total}×PL${Math.round(r.stiffener_thk_mm)}` : '-';
      const skTxt = r.has_shear_key ? `${r.shear_key_profile}` : '-';
      const custBadge = t.is_custom_override ? ' <span class="pill warn" style="font-size:9.5px;">دستی</span>' : '';
      return `<tr${sel} onclick="BasePlateUI.selectType('${t.type_id}')" style="cursor:pointer;">
        <td class="ltr"><strong>${t.type_id}</strong>${custBadge}</td>
        <td class="ltr">${t.section_name}</td>
        <td class="num">${t.member_count}</td>
        <td class="ltr">PL ${Math.round(r.B_mm)}×${Math.round(r.D_mm)}×${Math.round(r.tp_mm)}</td>
        <td class="ltr">${r.n_anchors_total}Ø${Math.round(r.anchor_diam_draw_mm)} (${r.anchor_grade})</td>
        <td class="ltr">${stTxt} / ${skTxt}</td>
        <td class="num" style="font-weight:700;color:${r.is_ok ? '#22c55e' : '#ef4444'}">${Number(r.max_dcr).toFixed(2)}</td>
        <td>${r.is_ok ? '<span class="pill ok">قبول</span>' : '<span class="pill err">رد</span>'}</td>
        <td><button class="btn btn-outline" style="padding:2px 7px;font-size:10.5px;" onclick="event.stopPropagation();BasePlateUI.locateOnPlan('${t.type_id}','')">📍 پلان</button></td>
      </tr>`;
    }).join('');
  }

  function _populateOverrideForm(grp) {
    if (!grp || !grp.design_result) return;
    const r = grp.design_result;
    const set = (id, v) => { if ($(id)) $(id).value = String(v); };
    if ($('bpOvTitle')) {
      $('bpOvTitle').textContent = `🔧 ویرایش و بازکنترل تکی تیپ ${grp.type_id} (${grp.section_name} — ${grp.member_count} ستون)${grp.is_custom_override ? ' [ویرایش‌شده]' : ''}`;
    }
    set('bpOvB', Math.round(r.B_mm));
    set('bpOvD', Math.round(r.D_mm));
    set('bpOvTp', Math.round(r.tp_mm));
    set('bpOvEdge', Math.round(r.edge_dist_mm));
    set('bpOvPattern', r.anchor_layout_pattern || 'PERIMETER_4');
    set('bpOvNAnc', r.n_anchors_total || 4);
    set('bpOvDb', Math.round(r.anchor_diam_calc_mm || r.anchor_diam_draw_mm || 20));
    set('bpOvGrade', r.anchor_grade || 'CK45');
    set('bpOvPlateFy', (st.summary && st.summary.params && st.summary.params.plate_fy_mpa >= 340) ? '355' : '240');
    set('bpOvGrout', Math.round(r.grout_mm || 50));
    set('bpOvFixity', r.fixity_mode || 'BIAXIAL_FIXED');
    set('bpOvMethod', r.bearing_method || 'UNIFORM');
    set('bpOvIsCft', r.is_cft ? 'YES' : 'NO');
    set('bpOvStiffMode', r.has_stiffeners ? 'ALWAYS' : 'NEVER');
    set('bpOvStiffTs', Math.round(r.stiffener_thk_mm || 20));
    set('bpOvStiffHs', Math.round(r.stiffener_height_mm || 300));
    set('bpOvSkMode', r.has_shear_key ? 'ALWAYS' : 'NEVER');
    set('bpOvSkProf', r.shear_key_profile || '');
    set('bpOvSkLen', Math.round(r.shear_key_length_mm || 240));
  }

  function renderMemberAudit(grp) {
    const tbody = $('tblBpMembersBody');
    const hdr = $('bpMembersHeader');
    if (!tbody || !grp) return;
    const recs = grp.member_records || [];
    if (hdr) {
      hdr.textContent = `ستون‌های مشمول تیپ ${grp.type_id} — ${grp.section_name} (${recs.length} ستون در طبقات: ${(grp.stories || []).join('، ')})`;
    }
    if (!recs.length) {
      tbody.innerHTML = '<tr><td colspan="10" style="text-align:center;color:var(--muted)">عضوی یافت نشد.</td></tr>';
      return;
    }
    tbody.innerHTML = recs.map((m) => `<tr>
      <td class="ltr"><strong>${m.label}</strong> <span style="color:var(--muted);font-size:10px;">(#${m.name})</span></td>
      <td class="ltr">${m.story}</td>
      <td class="ltr">(${m.x_m}, ${m.y_m})</td>
      <td class="num">${m.pu_comp_kN}</td>
      <td class="num">${m.mux_kNm}</td>
      <td class="num">${m.muy_kNm}</td>
      <td class="num">${m.veq_kN}</td>
      <td class="num" style="font-weight:700;color:${m.is_ok ? '#22c55e' : '#ef4444'}">${Number(m.dcr).toFixed(2)}</td>
      <td>${m.is_ok ? '<span class="pill ok">قبول</span>' : '<span class="pill err">رد</span>'}</td>
      <td><button class="btn btn-outline" style="padding:2px 6px;font-size:10px;" onclick="BasePlateUI.locateOnPlan('${grp.type_id}','${m.name}')">📍 مکان</button></td>
    </tr>`).join('');
  }

  function selectType(tid) {
    if (!st.summary) return;
    const grp = (st.summary.types || []).find((t) => t.type_id === tid);
    if (!grp) return;
    st.selectedTypeId = tid;
    renderTable();
    _populateOverrideForm(grp);
    renderMemberAudit(grp);
    const r = grp.design_result;
    if ($('bpDetailTitle')) {
      $('bpDetailTitle').textContent = `${grp.type_id} — ${grp.section_name} (${grp.member_count} ستون | ${r.fixity_mode} | عامل حاکم: ${r.governing_check})`;
    }
    const svg = _drawSvg2D(r, grp.type_id);
    if (window.BasePlate3D) BasePlate3D.show('bp3dBox', svg, r);
    _renderChecks('tblBpChecks', 'bpDetailWarns', r);
    renderPlanSVG();
  }

  function switchBottomTab(mode) {
    st.bottomTab = mode;
    const b1 = $('bpBottomTypesWrap'), b2 = $('bpBottomMembersWrap');
    if (b1) b1.style.display = mode === 'types' ? 'block' : 'none';
    if (b2) b2.style.display = mode === 'members' ? 'block' : 'none';
    if ($('btnBpTabTypes')) $('btnBpTabTypes').classList.toggle('btn-primary', mode === 'types');
    if ($('btnBpTabMembers')) $('btnBpTabMembers').classList.toggle('btn-primary', mode === 'members');
  }

  async function applySingleOverride() {
    if (!st.selectedTypeId) {
      _toast('ابتدا یک تیپ را از جدول انتخاب کنید.', 'err');
      return;
    }
    const tid = st.selectedTypeId;
    const ov = {
      override_B_mm: Number($('bpOvB').value) || 0,
      override_D_mm: Number($('bpOvD').value) || 0,
      override_tp_mm: Number($('bpOvTp').value) || 0,
      override_edge_dist_mm: Number($('bpOvEdge').value) || 0,
      anchor_layout_pattern: $('bpOvPattern').value || 'PERIMETER_4',
      override_n_anchors: Number($('bpOvNAnc').value) || 0,
      override_anchor_diam_mm: Number($('bpOvDb').value) || 0,
      anchor_grade: $('bpOvGrade').value || 'CK45',
      plate_fy_mpa: Number($('bpOvPlateFy').value) || 240,
      grout_thickness_mm: Number($('bpOvGrout').value) || 50,
      fixity_mode: $('bpOvFixity').value || 'BIAXIAL_FIXED',
      bearing_method: $('bpOvMethod').value || 'UNIFORM',
      override_is_cft: $('bpOvIsCft') ? $('bpOvIsCft').value : 'AUTO',
      stiffener_mode: $('bpOvStiffMode').value || 'AUTO',
      override_stiffener_thk_mm: $('bpOvStiffMode').value === 'ALWAYS' ? (Number($('bpOvStiffTs').value) || 0) : 0,
      override_stiffener_height_mm: $('bpOvStiffMode').value === 'ALWAYS' ? (Number($('bpOvStiffHs').value) || 0) : 0,
      shear_key_mode: $('bpOvSkMode').value || 'AUTO',
      override_shear_key_profile: $('bpOvSkMode').value === 'ALWAYS' ? ($('bpOvSkProf').value || '').trim() : '',
      override_shear_key_length_mm: $('bpOvSkMode').value === 'ALWAYS' ? (Number($('bpOvSkLen').value) || 0) : 0,
    };
    const d = await _call('override_base_plate_type', [tid, ov, false], `در حال بازکنترل تکی تیپ ${tid} با مقادیر جدید...`);
    if (!d || !d.summary) return;
    _applySummary(d.summary);
    selectType(tid);
    const r = d.updated_type && d.updated_type.design_result;
    if (r && r.is_ok) {
      _toast(`✔ عالی! تیپ ${tid} با مقادیر دستی قبول شد (Max D/C = ${r.max_dcr}) و در Word/Excel/DXF/Tekla به‌روز گردید.`);
    } else if (r) {
      _toast(`⚠ تیپ ${tid} با مقادیر دستی رد شد (Max D/C = ${r.max_dcr} — ${r.governing_check}). کنترل‌ها را بررسی کنید.`, 'err');
    }
  }

  async function resetSingleOverride() {
    if (!st.selectedTypeId) return;
    const tid = st.selectedTypeId;
    const d = await _call('override_base_plate_type', [tid, {}, true], `در حال بازگردانی تیپ ${tid} به طراحی خودکار...`);
    if (!d || !d.summary) return;
    _applySummary(d.summary);
    selectType(tid);
    _toast(`↺ تیپ ${tid} به طراحی خودکار بهینه بازگردانده شد.`);
  }

  function locateOnPlan(tid, focusColName = '') {
    if (!st.summary) return;
    st.selectedTypeId = tid || st.selectedTypeId;
    st.focusedColName = focusColName || '';
    const tabBtn = $('btnBpSubtabPlan');
    if (tabBtn && window.App && typeof App.switchSubtab === 'function') {
      App.switchSubtab(tabBtn, 'bp-tab-plan');
    }
    renderPlanSVG();
    const grp = (st.summary.types || []).find((t) => t.type_id === st.selectedTypeId);
    if (grp) {
      _toast(`📍 تیپ ${grp.type_id} (${grp.member_count} ستون ${grp.section_name}) روی پلان کف‌ستون‌ها هایلایت شد.`);
    }
  }

  function clickPlanColumn(tid, colName) {
    st.focusedColName = colName;
    selectType(tid);
    const info = $('bpPlanSelectionInfo');
    if (info && st.summary) {
      const pc = (st.summary.plan_columns || []).find((c) => c.col_name === colName);
      if (pc) {
        info.innerHTML = `📍 ستون انتخاب‌شده: <b class="ltr">${pc.col_label} (#${pc.col_name})</b> | طبقه: <b class="ltr">${pc.story}</b> | مختصات: <span class="ltr">(${pc.x_m}m, ${pc.y_m}m)</span> | تیپ: <b class="ltr" style="color:#fbbf24;">${pc.type_id}</b> (${pc.section_name}) | <span class="ltr">${pc.plate_spec} | ${pc.anchor_spec}</span> | <button class="btn btn-primary" style="padding:2px 8px;font-size:11px;margin-right:8px;" onclick="BasePlateUI.openSelectedInEditor()">🔧 مشاهده ۳بعدی و ویرایش تکی</button>`;
      }
    }
  }

  function openSelectedInEditor() {
    const tabBtn = $('btnBpSubtabProject');
    if (tabBtn && window.App && typeof App.switchSubtab === 'function') {
      App.switchSubtab(tabBtn, 'bp-tab-project');
    }
    if (st.selectedTypeId) selectType(st.selectedTypeId);
  }

  function renderPlanSVG() {
    const host = $('bpPlanSvgHost');
    if (!host || !st.summary) return;
    const allCols = st.summary.plan_columns || [];
    if (!allCols.length) {
      host.innerHTML = '<div style="padding:30px;text-align:center;color:var(--muted)">ابتدا در تب ۱ طراحی کف‌ستون‌ها را اجرا کنید.</div>';
      return;
    }
    const stFlt = $('bpPlanStoryFilter') ? $('bpPlanStoryFilter').value : 'ALL';
    const cols = stFlt === 'ALL' ? allCols : allCols.filter((c) => c.story === stFlt);
    const b = st.summary.plan_bounds || { x_min: 0, x_max: 20, y_min: 0, y_max: 20 };
    const spanX = Math.max(4, b.x_max - b.x_min);
    const spanY = Math.max(4, b.y_max - b.y_min);
    const W = 1000, H = 560, pad = 55;
    const sc = Math.min((W - 2 * pad) / spanX, (H - 2 * pad) / spanY);
    const ox = (W - spanX * sc) / 2, oy = (H - spanY * sc) / 2;
    const sx = (x) => ox + (x - b.x_min) * sc;
    const sy = (y) => H - (oy + (y - b.y_min) * sc);

    // خطوط شبکه پلان از مختصات منحصر‌به‌فرد ستون‌ها
    const uniqX = Array.from(new Set(cols.map((c) => Math.round(c.x_m * 10) / 10))).sort((a, b2) => a - b2);
    const uniqY = Array.from(new Set(cols.map((c) => Math.round(c.y_m * 10) / 10))).sort((a, b2) => a - b2);
    let gridLines = '';
    for (const gx of uniqX) {
      const px = sx(gx).toFixed(1);
      gridLines += `<line x1="${px}" y1="${pad - 18}" x2="${px}" y2="${H - pad + 18}" stroke="#334155" stroke-width="0.7" stroke-dasharray="4,4"/>`;
    }
    for (const gy of uniqY) {
      const py = sy(gy).toFixed(1);
      gridLines += `<line x1="${pad - 18}" y1="${py}" x2="${W - pad + 18}" y2="${py}" stroke="#334155" stroke-width="0.7" stroke-dasharray="4,4"/>`;
    }

    let nodes = '';
    let hlCount = 0;
    for (const c of cols) {
      const px = sx(c.x_m), py = sy(c.y_m);
      const isSelType = (st.selectedTypeId && c.type_id === st.selectedTypeId);
      const isFocus = (st.focusedColName && c.col_name === st.focusedColName);
      if (isSelType) hlCount++;
      const fill = isFocus ? '#facc15' : (isSelType ? '#38bdf8' : (c.is_ok ? '#16a34a' : '#dc2626'));
      const rDot = isFocus ? 11 : (isSelType ? 9.5 : 6.5);
      const ring = (isSelType || isFocus)
        ? `<circle cx="${px.toFixed(1)}" cy="${py.toFixed(1)}" r="${(rDot + 6).toFixed(1)}" fill="none" stroke="${isFocus ? '#facc15' : '#38bdf8'}" stroke-width="2.2" stroke-dasharray="4,2"/>`
        : '';
      const lbl = (isSelType || isFocus || cols.length <= 40)
        ? `<text x="${px.toFixed(1)}" y="${(py - rDot - 4).toFixed(1)}" text-anchor="middle" fill="${isFocus ? '#fde047' : (isSelType ? '#7dd3fc' : '#cbd5e1')}" font-size="${isSelType ? '10.5' : '8.5'}" font-weight="700" font-family="Consolas">${c.type_id}:${c.col_label}</text>`
        : '';
      nodes += `<g style="cursor:pointer;" onclick="BasePlateUI.clickPlanColumn('${c.type_id}','${c.col_name}')">
        <title>${c.type_id} | ${c.col_label} (${c.story}) | ${c.section_name} | ${c.plate_spec} | ${c.anchor_spec} | D/C=${c.dcr}</title>
        ${ring}
        <rect x="${(px - rDot).toFixed(1)}" y="${(py - rDot).toFixed(1)}" width="${(2 * rDot).toFixed(1)}" height="${(2 * rDot).toFixed(1)}" rx="2.5" fill="${fill}" stroke="#0f172a" stroke-width="1.4"/>
        ${lbl}
      </g>`;
    }

    const svg = `<svg viewBox="0 0 ${W} ${H}" style="width:100%;height:100%;background:var(--canvas-bg);">
      ${gridLines}${nodes}
      <text x="16" y="22" fill="#94a3b8" font-size="11.5" font-weight="700" font-family="Consolas">BASE PLATES PLAN (${cols.length} cols shown | Highlighted ${st.selectedTypeId || 'ALL'}: ${hlCount} cols) — Click any column to inspect</text>
    </svg>`;

    if (typeof ThreeViewers !== 'undefined' && typeof ThreeViewers.show2DZoomable === 'function') {
      ThreeViewers.show2DZoomable('bpPlanSvgHost', svg);
    } else {
      host.innerHTML = svg;
    }
    if ($('bpPlanSelectionInfo') && !st.focusedColName && st.selectedTypeId) {
      $('bpPlanSelectionInfo').innerHTML = `📍 تیپ فعال روی پلان: <b class="ltr" style="color:#38bdf8;">${st.selectedTypeId}</b> (${hlCount} ستون با کادر آبی هایلایت شده‌اند — روی هر ستون کلیک کنید تا مشخصاتش نمایش داده شود).`;
    }
  }

  function loadAsghariPreset(code) {
    const map = {
      'fixed-ipb':    { sec: 'IPB360',       fam: 'I',   d: 360, bf: 300, tf: 22.5, tw: 12.5, pu: 2200, mx: 480, my: 140, vx: 220, vy: 80,  fc: 25, loc: 'CENTER', c: 1500, grade: 'CK45', meth: 'UNIFORM', B: 0, D: 0, edge: 0, st: 'AUTO',   sk: 'AUTO',   pat: 'AUTO',        fix: 'BIAXIAL_FIXED' },
      'cft-biaxial':  { sec: 'CFT-60x60x2.5',fam: 'BOX', d: 600, bf: 600, tf: 25,   tw: 25,   pu: 6500, mx: 1450,my: 950, vx: 420, vy: 280, fc: 30, loc: 'CENTER', c: 2000, grade: 'CK45', meth: 'UNIFORM', B: 0, D: 0, edge: 0, st: 'ALWAYS', sk: 'AUTO',   pat: 'PERIMETER_4', fix: 'BIAXIAL_FIXED' },
      'pinned-light': { sec: 'IPB260',       fam: 'I',   d: 260, bf: 260, tf: 17.5, tw: 10,   pu: 1200, mx: 0,   my: 0,   vx: 65,  vy: 30,  fc: 25, loc: 'CENTER', c: 1200, grade: 'S240', meth: 'UNIFORM', B: 0, D: 0, edge: 0, st: 'NEVER',  sk: 'NEVER',  pat: 'TWO_SIDED',   fix: 'PINNED' },
      'shear-key':    { sec: 'BOX450x450x25',fam: 'BOX', d: 450, bf: 450, tf: 25,   tw: 25,   pu: 2800, mx: 620, my: 220, vx: 580, vy: 180, fc: 25, loc: 'CENTER', c: 1500, grade: 'CK45', meth: 'UNIFORM', B: 0, D: 0, edge: 0, st: 'AUTO',   sk: 'ALWAYS', pat: 'PERIMETER_4', fix: 'BIAXIAL_FIXED' },
      'uplift':       { sec: 'IPB300',       fam: 'I',   d: 300, bf: 300, tf: 19,   tw: 11,   pu: -550, mx: 160, my: 0,   vx: 95,  vy: 0,   fc: 25, loc: 'EDGE',   c: 400,  grade: 'CK45', meth: 'UNIFORM', B: 0, D: 0, edge: 0, st: 'AUTO',   sk: 'AUTO',   pat: 'TWO_SIDED',   fix: 'FIXED' },
      'custom':       { sec: 'BOX400x400x20',fam: 'BOX', d: 400, bf: 400, tf: 20,   tw: 20,   pu: 1500, mx: 250, my: 100, vx: 120, vy: 50,  fc: 25, loc: 'CENTER', c: 1500, grade: 'CK45', meth: 'UNIFORM', B: 0, D: 0, edge: 0, st: 'AUTO',   sk: 'AUTO',   pat: 'AUTO',        fix: 'BIAXIAL_FIXED' },
    };
    const p = map[code];
    if (!p) return;
    const set = (id, v) => { if ($(id)) $(id).value = String(v); };
    set('bpManSec', p.sec); set('bpManFam', p.fam);
    set('bpManD', p.d); set('bpManBf', p.bf); set('bpManTf', p.tf); set('bpManTw', p.tw);
    set('bpManPu', p.pu); set('bpManMx', p.mx); set('bpManMy', p.my); set('bpManVx', p.vx); set('bpManVy', p.vy);
    set('bpManFc', p.fc); set('bpManLoc', p.loc); set('bpManC', p.c); set('bpManGrade', p.grade);
    set('bpManMeth', p.meth); set('bpManB', p.B); set('bpManDpl', p.D); set('bpManEdge', p.edge);
    set('bpManStiff', p.st); set('bpManSk', p.sk); set('bpManPattern', p.pat || 'AUTO');
    if ($('bpManFixity') && p.fix) $('bpManFixity').value = p.fix;
    if (code !== 'custom') runManualCalc();
  }

  async function runManualCalc() {
    const myVal = Number($('bpManMy').value) || 0;
    const payload = {
      section_name: $('bpManSec').value || 'IPB300',
      shape_family: $('bpManFam').value || 'I',
      col_d_mm: Number($('bpManD').value) || 300,
      col_bf_mm: Number($('bpManBf').value) || 300,
      col_tf_mm: Number($('bpManTf').value) || 19,
      col_tw_mm: Number($('bpManTw').value) || 11,
      Pu_kN: Number($('bpManPu').value) || 0,
      Mux_kNm: Number($('bpManMx').value) || 0,
      Muy_kNm: myVal,
      Vx_kN: Number($('bpManVx').value) || 0,
      Vy_kN: Number($('bpManVy').value) || 0,
      fc_mpa: Number($('bpManFc').value) || 25,
      pedestal_location: $('bpManLoc').value || 'CENTER',
      edge_clearance_c_mm: Number($('bpManC').value) || 500,
      anchor_grade: $('bpManGrade').value || 'CK45',
      bearing_method: $('bpManMeth').value || 'UNIFORM',
      fixity_mode: $('bpManFixity') ? $('bpManFixity').value : (myVal > 0.1 ? 'BIAXIAL_FIXED' : 'FIXED'),
      anchor_layout_pattern: $('bpManPattern') ? $('bpManPattern').value : 'AUTO',
      override_B_mm: Number($('bpManB').value) || 0,
      override_D_mm: Number($('bpManDpl').value) || 0,
      override_edge_dist_mm: Number($('bpManEdge').value) || 0,
      stiffener_mode: $('bpManStiff').value || 'AUTO',
      shear_key_mode: $('bpManSk').value || 'AUTO',
      override_is_cft: $('bpManIsCft') ? $('bpManIsCft').value : 'AUTO',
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
    switchBottomTab, applySingleOverride, resetSingleOverride,
    locateOnPlan, clickPlanColumn, openSelectedInEditor, renderPlanSVG,
    loadAsghariPreset, runManualCalc,
    exportWord, exportExcel, exportDXF,
  };
})();
