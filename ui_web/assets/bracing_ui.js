/* ui_web/assets/bracing_ui.js
 * فاز ۸-۲: کنترلر کامل منوی ۷ (طراحی و تیپ‌بندی لرزه‌ای مهاربندها — OCBF / SCBF / EBF — جوشی و پیچی)
 */
window.BracingUI = (() => {
  const $ = (id) => document.getElementById(id);

  let _summary = null;
  let _selTid = '';
  let _detailStyle = 'AUTO';

  function _toast(msg, kind = 'ok') {
    if (window.App && typeof window.App.toast === 'function') {
      window.App.toast(msg, kind);
      return;
    }
    const box = $('toastBox');
    if (!box) return;
    box.textContent = msg;
    box.className = 'toast show ' + (kind === 'err' ? 'err' : 'ok');
    clearTimeout(box._t);
    box._t = setTimeout(() => box.classList.remove('show'), 4200);
  }

  async function _call(fn, args = [], busyMsg = '') {
    if (!window.pywebview || !window.pywebview.api || !window.pywebview.api[fn]) {
      _toast('ارتباط با هسته پایتون برقرار نیست.', 'err');
      return null;
    }
    const ind = $('busyIndicator'), txt = $('busyText');
    if (busyMsg && ind) ind.classList.add('busy');
    if (busyMsg && txt) txt.textContent = busyMsg;
    try {
      const r = await window.pywebview.api[fn](...args);
      if (!r || !r.ok) {
        _toast('✖ ' + ((r && r.error) || 'خطا در اجرای عملیات مهاربند'), 'err');
        return null;
      }
      return r.data;
    } catch (e) {
      _toast('✖ خطا: ' + e, 'err');
      return null;
    } finally {
      if (busyMsg && ind) ind.classList.remove('busy');
      if (busyMsg && txt) txt.textContent = 'آماده به کار';
    }
  }

  function _readConfig() {
    const g = (id, def) => ($(id) ? $(id).value : def);
    const chk = (id, def) => ($(id) ? !!$(id).checked : def);
    return {
      seismic_system: g('brSys', 'SCBF'),
      conn_method: g('brConnMethod', 'WELDED'),
      gusset_to_col_method: g('brColMethod', 'WELDED'),
      bolt_grade: g('brBoltGrade', '10.9'),
      bolt_name: g('brBoltName', 'AUTO'),
      bolt_mode: g('brBoltMode', 'BEARING_N'),
      plate_steel: g('brPlateSteel', 'ST37'),
      electrode_grade: g('brElec', 'E70'),
      omega_0: parseFloat(g('brOmega0', '2.0')) || 2.0,
      enforce_2t_clearance: chk('brEnforce2t', true),
      apply_richard_1_4: chk('brRichard14', true),
      auto_upgrade_st52: chk('brAutoSt52', true),
      is_multi_tiered: chk('brMultiTier', false),
    };
  }

  function onConfigChange() {
    const cm = $('brConnMethod') ? $('brConnMethod').value : 'WELDED';
    const isB = cm !== 'WELDED';
    if ($('brBoltWrap')) $('brBoltWrap').style.display = isB ? 'flex' : 'none';
    if (isB && $('brColMethod') && $('brColMethod').value === 'WELDED') {
      $('brColMethod').value = 'BOLTED_2L';
    } else if (!isB && $('brColMethod') && $('brColMethod').value !== 'WELDED') {
      $('brColMethod').value = 'WELDED';
    }
  }

  async function runDesignAll() {
    const cfg = _readConfig();
    const st = $('brStoryFilter') ? $('brStoryFilter').value : 'ALL';
    const d = await _call(
      'run_bracing_design_and_typify',
      [cfg, st],
      `در حال طراحی و تیپ‌بندی لرزه‌ای مهاربندها (${cfg.seismic_system}/${cfg.conn_method})...`
    );
    if (!d) return;
    _summary = d;
    _renderAll();
    _toast(`✔ طراحی لرزه‌ای مهاربندها تکمیل شد: ${d.total_braces} مهاربند در ${d.total_types} تیپ (${d.total_ok}/${d.total_connections} قبول).`);
  }

  async function runStiffenersScan() {
    if (window.App && typeof window.App.runStiffenersBracing === 'function') {
      await window.App.runStiffenersBracing();
    }
  }

  function _renderAll() {
    if (!_summary) return;
    const d = _summary;
    const set = (id, v) => { if ($(id)) $(id).textContent = v; };
    set('kpiBrTotal', d.total_braces ?? 0);
    set('kpiBrTypes', d.total_types ?? 0);
    set('kpiBrOkNg', `${d.total_ok ?? 0} / ${d.total_ng ?? 0}`);
    set('kpiBrTopo', `${d.total_chevron_beams ?? 0} / ${d.total_x_intersections ?? 0} / ${d.total_ebf_links ?? 0}`);
    set('kpiBrBolts', (d.total_bolts || 0).toLocaleString());
    set('kpiBrWeight', `${Math.round(d.total_steel_weight_kg || 0).toLocaleString()} kg`);
    set('braceBadge', `تیپ‌ها: ${d.total_types} | کل اتصالات: ${d.total_connections}`);

    // ۱) جدول تیپ‌های گاست BR-1..BR-N
    const types = d.types || [];
    const tb = $('tblBrTypesBody');
    if (tb) {
      tb.innerHTML = types.length ? types.map((t) => {
        const r = t.design_result || {};
        const topoFa = { CORNER: 'گوشه', CHEVRON: 'شورون ۷/۸', COL_ONLY: 'فقط ستون', BEAM_ONLY: 'روی تیر' }[t.topology_kind] || t.topology_kind;
        const okPill = r.is_ok
          ? `<span class="pill ok">OK (${r.max_dcr})</span>`
          : `<span class="pill bad">NG (${r.max_dcr})</span>`;
        const detTxt = r.conn_method === 'WELDED'
          ? `aw=${r.weld_aw_mm}×${r.weld_length_mm}`
          : `${r.bolt_name || 'M22'} (${r.total_bolts_per_conn || 0} پیچ)`;
        return `<tr id="tr-brt-${t.type_id}" class="${t.type_id === _selTid ? 'selected' : ''}" onclick="BracingUI.selectType('${t.type_id}')">
          <td class="ltr"><b>${t.type_id}</b>${t.is_custom_override ? ' <span title="ویرایش دستی">✏️</span>' : ''}</td>
          <td>${topoFa}</td>
          <td class="ltr">${t.brace_section}</td>
          <td class="num">${t.member_count}</td>
          <td class="num">${r.t_demand_kN || 0}</td>
          <td class="ltr">PL${r.gusset_thickness_mm || 0} (${r.plate_steel || 'ST37'})</td>
          <td class="ltr" style="font-size:11px;">${detTxt}</td>
          <td>${okPill}</td>
        </tr>`;
      }).join('') : '<tr><td colspan="8" style="text-align:center;color:var(--muted)">مهاربندی در این فیلتر یافت نشد.</td></tr>';
    }

    if (types.length) {
      const keep = types.find((x) => x.type_id === _selTid);
      selectType(keep ? keep.type_id : types[0].type_id);
    }

    // ۲) جدول تیرهای شورون ۷ و ۸
    const chTb = $('tblBrChevronBody');
    const chList = d.chevron_beams || [];
    if (chTb) {
      chTb.innerHTML = chList.length ? chList.map((c, idx) => `
        <tr onclick="BracingUI.previewChevron(${idx})">
          <td class="ltr">${c.story || '-'}</td>
          <td class="ltr">${c.beam_label || c.beam_name}</td>
          <td class="ltr">${c.beam_section}</td>
          <td class="ltr">${c.brace_section}</td>
          <td class="num">${c.p_unbalanced_vertical_kN}</td>
          <td class="num">${c.p_beam_axial_kN}</td>
          <td class="num">${c.mu_midspan_kNm}</td>
          <td class="num"><b>${c.interaction_dcr}</b></td>
          <td>${c.is_ok ? '<span class="pill ok">OK</span>' : '<span class="pill bad">NG</span>'}</td>
        </tr>`).join('')
        : '<tr><td colspan="9" style="text-align:center;color:var(--muted)">تیر شورون ۷/۸ در مدل شناسایی نشد.</td></tr>';
    }

    // ۳) جدول وصله وسط ضربدری X
    const xTb = $('tblBrXSpliceBody');
    const xList = d.x_splices || [];
    if (xTb) {
      xTb.innerHTML = xList.length ? xList.map((x, idx) => `
        <tr onclick="BracingUI.previewXSplice(${idx})">
          <td class="ltr">${x.story}</td>
          <td class="ltr">${(x.brace_labels || []).join(' × ')}</td>
          <td class="ltr">${x.brace_section}</td>
          <td class="ltr">${x.mid_plate_spec}</td>
          <td class="ltr">${x.cover_plate_spec}</td>
          <td class="num">${x.i_splice_cm4} / ${x.i_brace_cm4}</td>
          <td class="num">${x.weight_steel_kg}</td>
          <td>${x.is_ok ? '<span class="pill ok">OK</span>' : '<span class="pill bad">NG</span>'}</td>
        </tr>`).join('')
        : '<tr><td colspan="8" style="text-align:center;color:var(--muted)">تقاطع ضربدری X در این مدل شناسایی نشد (یا مهاربندها شورون/قطری هستند).</td></tr>';
    }

    // ۴) جدول تیر پیوندهای EBF شناسایی‌شده در مدل
    const ebfTb = $('tblBrEbfAutoBody');
    const ebfList = d.ebf_links || [];
    if (ebfTb) {
      ebfTb.innerHTML = ebfList.length ? ebfList.map((e, idx) => `
        <tr onclick="BracingUI.previewAutoEbf(${idx})">
          <td class="ltr">${e.link_name}</td>
          <td class="ltr">${e.section_name}</td>
          <td class="num">${e.link_length_e_m}</td>
          <td><span class="pill info">${e.link_class}</span></td>
          <td class="num">${e.phi_vn_design_kN}</td>
          <td class="num">${e.vu_outside_brace_beam_kN}</td>
          <td class="ltr">${e.inter_stiffener_needed ? `${e.inter_stiffener_sides}×@${e.inter_stiffener_spacing_mm}` : '-'}</td>
          <td>${e.is_ok ? '<span class="pill ok">OK</span>' : '<span class="pill bad">NG</span>'}</td>
        </tr>`).join('')
        : '<tr><td colspan="8" style="text-align:center;color:var(--muted)">تیر پیوند EBF در مدل شناسایی نشد (از ماشین‌حساب سمت چپ استفاده کنید).</td></tr>';
    }

    // ۵) جدول ممیزی لرزه‌ای اعضا + تعادل ۳۰-۷۰٪ محورها
    const audTb = $('tblBrMemberAuditBody');
    const audList = d.member_audits || [];
    if (audTb) {
      audTb.innerHTML = audList.length ? audList.slice(0, 150).map((m) => `
        <tr>
          <td class="ltr">${m.story}</td>
          <td class="ltr">${m.brace_label}</td>
          <td class="ltr">${m.section_name}</td>
          <td class="num">${m.ry}</td>
          <td class="num">${m.kl_over_r}</td>
          <td>${m.charpy_required ? '<span class="pill warn">شارپی 27J</span>' : 'عادی'}</td>
          <td style="font-size:11px;">${m.stitch_note || '-'}</td>
          <td>${m.is_ok ? '<span class="pill ok">OK</span>' : `<span class="pill bad" title="${(m.failed_checks || []).join(' | ')}">NG</span>`}</td>
        </tr>`).join('')
        : '<tr><td colspan="8" style="text-align:center;color:var(--muted)">داده‌ای برای نمایش وجود ندارد.</td></tr>';
    }

    const balTb = $('tblBrAxisBalanceBody');
    const balList = d.axis_balance || [];
    if (balTb) {
      balTb.innerHTML = balList.length ? balList.map((b) => `
        <tr>
          <td class="ltr">${b.story}</td>
          <td class="ltr"><b>${b.axis}</b></td>
          <td class="num">${b.brace_count}</td>
          <td class="num">${b.tension_pct_pos_dir}% / ${b.tension_pct_neg_dir}%</td>
          <td>${b.is_ok ? '<span class="pill ok">متعادل (۳۰–۷۰٪)</span>' : '<span class="pill bad">نامتعادل</span>'}</td>
        </tr>`).join('')
        : '<tr><td colspan="5" style="text-align:center;color:var(--muted)">محور مهاربندی یافت نشد.</td></tr>';
    }
  }

  function selectType(tid) {
    if (!_summary) return;
    const grp = (_summary.types || []).find((x) => x.type_id === tid);
    if (!grp || !grp.design_result) return;
    _selTid = tid;
    document.querySelectorAll('#tblBrTypesBody tr').forEach((tr) => tr.classList.remove('selected'));
    const row = $('tr-brt-' + tid);
    if (row) row.classList.add('selected');

    const r = grp.design_result;
    const u = r.ufm || {};
    if ($('brViewTitle')) {
      $('brViewTitle').textContent = `${grp.type_id} — ${grp.brace_section} (${r.seismic_system}/${r.conn_method}) — ${grp.member_count} اتصال`;
    }

    // نمایش ۳بعدی و ۲بعدی در Bracing3D
    if (window.Bracing3D) {
      Bracing3D.showGusset('brViewerHost', { ...grp, detail_style: _detailStyle });
    }

    // نوار نیروهای UFM و اطلاعات کلیدی
    const ufmBox = $('brUfmStrip');
    if (ufmBox) {
      ufmBox.innerHTML = `
        <span class="pill info">T=${r.t_demand_kN} / C=${r.c_demand_kN} kN</span>
        <span class="pill info">Hub=${u.Hub_kN ?? 0} | Vub=${u.Vub_kN ?? 0} kN | Mub=${u.Mub_kNm ?? 0} kN·m</span>
        <span class="pill info">Huc=${u.Huc_kN ?? 0} | Vuc=${u.Vuc_kN ?? 0} kN</span>
        <span class="pill ${r.needs_net_section_reinf ? 'warn' : 'ok'}">${r.needs_net_section_reinf ? 'ورق تقویتی: ' + r.reinf_plate_spec : 'مقطع خالص: OK (U=' + r.shear_lag_U + ')'}</span>
        <span class="pill info">وزن هر اتصال: ${r.weight_steel_kg} kg</span>`;
    }

    // پر کردن فرم بازنویسی دستی تک‌تیپ
    const sv = (id, v) => { if ($(id)) $(id).value = v; };
    sv('brOvTg', r.gusset_thickness_mm);
    sv('brOvLb', r.L_beam_mm);
    sv('brOvLc', r.L_col_mm);
    sv('brOvAwBr', r.weld_aw_mm || 8);
    sv('brOvLBr', r.weld_length_mm || 350);
    sv('brOvAwB', r.aw_beam_mm || 10);
    sv('brOvAwC', r.aw_col_mm || 8);
    sv('brOvColRows', r.col_bolt_rows || 0);

    // جدول کنترل‌های آیین‌نامه‌ای
    const ckTb = $('tblBrChecksBody');
    if (ckTb) {
      ckTb.innerHTML = (r.checks || []).map((c) => `
        <tr>
          <td>${c.name}</td>
          <td class="ltr" style="font-size:11px;">${c.clause || '-'}</td>
          <td class="num">${c.demand}</td>
          <td class="num">${c.capacity}</td>
          <td class="num"><b>${c.dcr}</b></td>
          <td>${c.is_ok ? '<span class="pill ok">OK</span>' : '<span class="pill bad">NG</span>'}</td>
        </tr>`).join('');
    }

    const notesBox = $('brNotesBox');
    if (notesBox) {
      notesBox.innerHTML = (r.notes || []).map((n) => `<div>• ${n}</div>`).join('');
    }
  }

  function setDetailStyle(st) {
    _detailStyle = st || 'AUTO';
    document.querySelectorAll('.br-style-chip').forEach((b) => {
      b.classList.toggle('btn-primary', b.dataset.style === _detailStyle);
      b.classList.toggle('btn-outline', b.dataset.style !== _detailStyle);
    });
    if (_selTid) selectType(_selTid);
  }

  function toggleOverlay(key, checked) {
    if (!window.Bracing3D) return;
    Bracing3D.setOverlays({ [key]: !!checked });
    if (_selTid) selectType(_selTid);
  }

  async function applyTypeOverride() {
    if (!_selTid || !_summary) {
      _toast('ابتدا یک تیپ مهاربند را انتخاب کنید.', 'warn');
      return;
    }
    const nv = (id) => parseFloat($(id) ? $(id).value : '0') || 0;
    const ov = {
      override_t_gusset_mm: nv('brOvTg'),
      override_L_beam_mm: nv('brOvLb'),
      override_L_col_mm: nv('brOvLc'),
      override_weld_brace_aw_mm: nv('brOvAwBr'),
      override_weld_brace_L_mm: nv('brOvLBr'),
      override_weld_beam_aw_mm: nv('brOvAwB'),
      override_weld_col_aw_mm: nv('brOvAwC'),
      override_col_bolt_rows: Math.round(nv('brOvColRows')),
    };
    const d = await _call('override_bracing_type_api', [_selTid, ov], `در حال بازمحاسبه تیپ ${_selTid}...`);
    if (!d) return;
    _summary = d.summary;
    _renderAll();
    selectType(_selTid);
    _toast(`✔ تغییرات دستی روی تیپ «${_selTid}» اعمال و کنترل شد.`);
  }

  async function resetTypeOverride() {
    if (!_selTid || !_summary) return;
    const ov = {
      override_t_gusset_mm: 0, override_L_beam_mm: 0, override_L_col_mm: 0,
      override_weld_brace_aw_mm: 0, override_weld_brace_L_mm: 0,
      override_weld_beam_aw_mm: 0, override_weld_col_aw_mm: 0, override_col_bolt_rows: 0,
    };
    const d = await _call('override_bracing_type_api', [_selTid, ov], `بازگردانی تیپ ${_selTid} به حالت خودکار...`);
    if (!d) return;
    _summary = d.summary;
    _renderAll();
    selectType(_selTid);
    _toast(`↺ تیپ «${_selTid}» به ابعاد خودکار بازگردانده شد.`);
  }

  function previewChevron(idx) {
    if (!_summary || !_summary.chevron_beams || !_summary.chevron_beams[idx]) return;
    const c = _summary.chevron_beams[idx];
    if (window.Bracing3D) {
      Bracing3D.showGusset('brChevron3dHost', {
        topology_kind: 'CHEVRON',
        brace_section: c.brace_section,
        seismic_system: c.seismic_system || 'SCBF',
        t_demand_kN: c.t_brace_expected_kN,
        c_demand_kN: c.c_brace_buckling_kN,
        gusset_thickness_mm: 20, L_beam_mm: 1100, aw_beam_mm: 10, hinge_clearance_2t_mm: 40,
        theta_from_vert_deg: Math.max(20, 90 - (c.brace_angle_horiz_deg || 45)),
        ufm: { Hub_kN: Math.round(c.p_beam_axial_kN * 2), Vub_kN: c.p_unbalanced_vertical_kN },
      });
    }
  }

  function previewXSplice(idx) {
    if (!_summary || !_summary.x_splices || !_summary.x_splices[idx]) return;
    if (window.Bracing3D) Bracing3D.showXSplice('brXSplice3dHost', _summary.x_splices[idx]);
  }

  function previewAutoEbf(idx) {
    if (!_summary || !_summary.ebf_links || !_summary.ebf_links[idx]) return;
    const e = _summary.ebf_links[idx];
    if (window.Bracing3D) Bracing3D.showEBF('ebfSvgBox', e, { e_m: e.link_length_e_m, shape_family: e.is_box_link ? 'BOX' : 'I' });
    _renderEbfResultBox(e);
  }

  async function calcEbfQuick() {
    const req = {
      shape_family: $('ebfShape') ? $('ebfShape').value : 'I',
      d_mm: $('ebfD') ? $('ebfD').value : 500,
      bf_mm: $('ebfBf') ? $('ebfBf').value : 220,
      tf_mm: $('ebfTf') ? $('ebfTf').value : 20,
      tw_mm: $('ebfTw') ? $('ebfTw').value : 12,
      e_m: $('ebfE') ? $('ebfE').value : 1.10,
      vu_kN: $('ebfVu') ? $('ebfVu').value : 520,
      pu_kN: $('ebfPu') ? $('ebfPu').value : 0,
      delta_p_mm: $('ebfDeltaP') ? $('ebfDeltaP').value : 20,
      bay_L_m: $('ebfBayL') ? $('ebfBayL').value : 6.0,
      story_h_m: $('ebfStoryH') ? $('ebfStoryH').value : 3.5,
      ebf_layout: $('ebfLayout') ? $('ebfLayout').value : 'CENTER',
      fy_mpa: $('ebfFy') ? $('ebfFy').value : 240,
    };
    const d = await _call('calc_ebf_link_quick', [req], 'در حال محاسبه تیر پیوند EBF (مبحث ۱۰ ۱۴۰۱)...');
    if (!d) return;
    if (window.Bracing3D) Bracing3D.showEBF('ebfSvgBox', d, req);
    _renderEbfResultBox(d);
  }

  function _renderEbfResultBox(d) {
    const box = $('ebfResultBox');
    if (!box) return;
    const stPill = d.is_ok ? '<span class="pill ok">قبول (OK)</span>' : '<span class="pill bad">نیازمند اصلاح (NG)</span>';
    const chkHtml = (d.checks || []).map((c) =>
      `<div style="font-size:11px;">${c.is_ok ? '✔' : '✖'} ${c.name}: <b>${c.demand}</b> / ${c.capacity} ${c.unit || ''} (D/C=${c.dcr})</div>`
    ).join('');
    box.innerHTML = `
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:4px;">
        <span><b>کلاس:</b> <span class="pill info">${d.link_class}</span> (ρ=${d.rho_e} | γp=${d.gamma_p_demand_rad || 0} / ${d.gamma_p_limit_rad} rad)</span>
        ${stPill}
      </div>
      <div><b>ظرفیت طراحی:</b> φVn = <b>${d.phi_vn_design_kN} kN</b> (Vp=${d.vp_kN}, Mp=${d.mp_kNm} kN·m | Ry=${d.ry_link || 1.2})</div>
      <div><b>نیروی ظرفیتی اعضای بیرون پیوند (${d.is_box_link ? '1.4' : '1.25'}·Ry·Vn):</b> Vu = <b style="color:var(--warn)">${d.vu_outside_brace_beam_kN} kN</b> | Mu = <b>${d.mu_outside_end_kNm} kN·m</b></div>
      <div><b>سخت‌کننده انتهایی / میانی:</b> ${d.end_stiffener_sides}×(${d.end_stiffener_width_mm}×${d.end_stiffener_thickness_mm}) | میانی: ${d.inter_stiffener_needed ? `${d.inter_stiffener_sides} طرفه @ <b>${d.inter_stiffener_spacing_mm} mm</b>` : 'بی‌نیاز'} | مهار جانبی: <b>${d.lateral_bracing_force_kN || 0} kN</b></div>
      <div style="margin-top:6px;border-top:1px solid var(--border);padding-top:5px;">${chkHtml}</div>`;
  }

  async function exportWord() {
    const d = await _call('export_bracing_word_dialog', [true], 'در حال تولید دفترچه محاسبات Word (OMML + ۱۸۰ DPI) مهاربندها...');
    if (d && !d.cancelled) _toast('✔ دفترچه Word مهاربندها ذخیره شد: ' + d.path);
  }

  async function exportExcel() {
    const d = await _call('export_bracing_excel_dialog', [], 'در حال تولید فایل Excel (۵ شیت + BOM) مهاربندها...');
    if (d && !d.cancelled) _toast('✔ فایل Excel مهاربندها ذخیره شد: ' + d.path);
  }

  async function exportDXF() {
    const d = await _call('export_bracing_dxf_dialog', [], 'در حال تولید نقشه AutoCAD DXF مهاربندها (شیت‌های S-12)...');
    if (d && !d.cancelled) _toast(`✔ نقشه DXF مهاربندها ذخیره شد (${d.sheets} شیت): ${d.path}`);
  }

  function applyData(d) {
    if (!d) return;
    _summary = d;
    _renderAll();
  }

  return {
    onConfigChange, runDesignAll, applyData, runStiffenersScan,
    selectType, setDetailStyle, toggleOverlay,
    applyTypeOverride, resetTypeOverride,
    previewChevron, previewXSplice, previewAutoEbf, calcEbfQuick,
    exportWord, exportExcel, exportDXF,
  };
})();
