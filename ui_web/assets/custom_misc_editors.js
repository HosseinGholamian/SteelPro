/* ui_web/assets/custom_misc_editors.js — فاز ۷-۶: ادیتورهای دقیق وصله ستون، چشمه اتصال و پیوسته تیر روی تیر */
window.CustomMiscEditors = (() => {
  const $ = (id) => document.getElementById(id);

  let _cat = '';
  let _type = null;
  let _spec = null;
  let _refInfo = { d_mm: 400, bf_mm: 400, tf_mm: 20, tw_mm: 15, family: 'BOX', section: '' };
  let _previewMode = '2d';

  function _toast(msg, kind = 'ok') {
    if (window.App && typeof window.App.toast === 'function') {
      window.App.toast(msg, kind);
      return;
    }
    const box = $('toastBox');
    if (!box) return;
    box.textContent = msg;
    box.className = 'toast ' + kind;
    box.style.display = 'block';
    clearTimeout(box._tm);
    box._tm = setTimeout(() => { box.style.display = 'none'; }, 4000);
  }

  async function _call(fn, args = [], busyMsg = '') {
    if (!window.pywebview || !window.pywebview.api || !window.pywebview.api[fn]) {
      _toast('ارتباط با هسته پایتون برقرار نیست.', 'err');
      return null;
    }
    const bEl = $('busyIndicator'), bTxt = $('busyText');
    if (busyMsg && bEl) bEl.classList.add('busy');
    if (busyMsg && bTxt) bTxt.textContent = busyMsg;
    try {
      const res = await window.pywebview.api[fn](...args);
      if (!res || !res.ok) {
        _toast('✖ ' + ((res && res.error) || 'خطا در عملیات تیپ‌بندی'), 'err');
        return null;
      }
      return res.data;
    } catch (e) {
      _toast('✖ خطا: ' + e, 'err');
      return null;
    } finally {
      if (busyMsg && bEl) bEl.classList.remove('busy');
      if (busyMsg && bTxt) bTxt.textContent = 'آماده به کار';
    }
  }

  function _fld(k, lbl, val, w = 54, step = 'any') {
    return `<div class="field"><label>${lbl}:</label><input type="number" data-mkey="${k}" value="${val}" step="${step}" class="ltr" style="width:${w}px;" oninput="CustomMiscEditors.onFieldEdit()"/></div>`;
  }
  function _sel(k, lbl, opts, cur, w = 88) {
    return `<div class="field"><label>${lbl}:</label><select data-mkey="${k}" style="width:${w}px;" onchange="CustomMiscEditors.onFieldEdit()">${opts.map(([v, t]) => `<option value="${v}" ${String(v) === String(cur) ? 'selected' : ''}>${t}</option>`).join('')}</select></div>`;
  }
  function _r5(v, lo = 0) { return Math.max(lo, Math.round(v / 5) * 5); }

  function _inferRef(cat, t, planData) {
    const mids = new Set(t.member_ids || []);
    if (cat === 'CONTINUOUS_BEAM') {
      const bms = (planData && planData.beams) || [];
      const b = bms.find((x) => mids.has(x.id) && x.is_steel !== false) || bms.find((x) => x.is_steel !== false) || bms[0];
      if (b && Number(b.d_mm) > 50) {
        return { d_mm: Number(b.d_mm), bf_mm: Number(b.bf_mm) || 170, tf_mm: Number(b.tf_mm) || 12, tw_mm: Number(b.tw_mm) || 8, family: b.family || 'I', section: b.section || '' };
      }
      return { d_mm: 360, bf_mm: 170, tf_mm: 12.7, tw_mm: 8.0, family: 'I', section: 'IPE360' };
    }
    const cols = (planData && planData.columns) || [];
    const c = cols.find((x) => mids.has(x.id)) || cols[0];
    if (c) {
      return { d_mm: Number(c.d_mm) || 400, bf_mm: Number(c.bf_mm) || 400, tf_mm: 20, tw_mm: 20, family: String(c.family || 'BOX').toUpperCase(), section: c.section || '' };
    }
    return { d_mm: 400, bf_mm: 400, tf_mm: 20, tw_mm: 20, family: 'BOX', section: 'BOX400' };
  }

  function _defaultSpec(cat, subType, ref) {
    const st = String(subType || '').toUpperCase();
    if (cat === 'COLUMN_SPLICE') {
      return {
        sub_type: st || 'INDIRECT_WELDED', seismic_system: 'SMF', design_basis: 'EXACT', splice_location: 'FIELD',
        allow_direct_bearing: false, plate_steel: 'ST37', electrode_grade: 'E70', bolt_grade: '10.9', bolt_connection_mode: 'SLIP_CRITICAL',
        flange_b_mm: _r5(Math.max(120, ref.bf_mm - 40), 100), flange_t_mm: 20, flange_L_half_mm: _r5(Math.max(250, 0.85 * ref.bf_mm), 250), flange_aw_mm: 10,
        web_b_mm: _r5(Math.max(120, ref.d_mm - 100), 100), web_t_mm: 15, web_L_half_mm: _r5(Math.max(220, 0.70 * ref.d_mm), 220), web_aw_mm: 8,
        bolt_name: 'M24', flange_bolt_rows: 4, flange_bolt_cols: 2, web_bolt_rows: 3, web_bolt_cols: 2,
        demand_mode: 'ETABS', direct_Nu_kN: 1200, direct_Mu_kNm: 250, direct_Vu_kN: 160,
      };
    }
    if (cat === 'PANEL_ZONE') {
      const isD = (st === 'INTERNAL_DIAPHRAGM' || ref.family === 'BOX');
      return {
        sub_type: isD ? 'INTERNAL_DIAPHRAGM' : 'CONTINUITY_DOUBLER', plate_steel: 'ST37',
        doubler_mode: isD ? 'BOX_THICKER_WALL' : 'WEB_DOUBLER_PLATE',
        t_doubler_x_mm: 0, t_doubler_y_mm: 0,
        continuity_mode: isD ? 'INTERNAL_DIAPHRAGM' : 'CONTINUITY_PLATE',
        t_continuity_mm: 20, is_cft: false, cft_pour_hole_diam_mm: isD ? 180 : 0, cft_vent_hole_diam_mm: isD ? 25 : 0,
      };
    }
    const alt = (st === 'ALT2') ? 'ALT2' : 'ALT1';
    const bTop = _r5(Math.max(70, ref.bf_mm - 20), 70);
    return {
      sub_type: alt, steel_grade: 'ST37', electrode_main: 'E70', gap_mm: 15,
      top_plate_width_mm: bTop, top_plate_thk_mm: 25, top_plate_ext_mm: 300, aw_top_mm: 8,
      angle_name: ref.d_mm >= 300 ? 'L100x10' : 'L80x8', angle_length_mm: _r5(Math.max(120, ref.d_mm - 90), 120), aw_angle_mm: 8, aw_angle_sup_mm: 10,
      seat_length_mm: 320, seat_width_mm: _r5(Math.max(180, ref.bf_mm + 20), 180), seat_thk_mm: 15, stiff_thk_mm: 15, aw_stiff_mm: 8,
      bot_plate_width_mm: bTop, bot_plate_thk_mm: 20, bot_plate_ext_mm: 300, aw_bot_mm: 8,
      demand_mode: 'ETABS', direct_Mu_kNm: 180, direct_Vu_kN: 120,
    };
  }

  function renderCategory(cat, slot, t, planData) {
    _cat = cat;
    _type = t;
    _refInfo = _inferRef(cat, t, planData);
    const st = String(t.sub_type || '').toUpperCase();
    const def = _defaultSpec(cat, st, _refInfo);
    const sp = (t.spec && Object.keys(t.spec).length && (!t.spec.sub_type || t.spec.sub_type === def.sub_type)) ? { ...def, ...t.spec } : def;
    sp.sub_type = def.sub_type;
    _spec = sp;

    const aud = t.audit_summary || {};
    const audBadge = aud.checked_count
      ? `<span class="pill ${aud.is_ok ? 'ok' : 'bad'}">${aud.is_ok ? '✔ OK' : '✖ NG'} | Max D/C=${aud.max_dcr} (${aud.ok_count}/${aud.checked_count})</span>`
      : '<span class="pill info">هنوز کنترل نشده</span>';

    let title = '', engineName = '', bodyHtml = '';
    const bolts = [['M20', 'M20'], ['M22', 'M22'], ['M24', 'M24'], ['M27', 'M27'], ['M30', 'M30']];

    if (cat === 'COLUMN_SPLICE') {
      title = `🏗️ ادیتور وصله ستون (${sp.sub_type}) — <span class="ltr">${t.type_id}</span>`;
      engineName = 'design/column_splice.py';
      const isB = sp.sub_type === 'INDIRECT_BOLTED';
      const isW = sp.sub_type === 'INDIRECT_WELDED';
      bodyHtml = `
        <div class="ctrg-grid" style="margin-bottom:6px;">
          ${_sel('seismic_system', 'سیستم', [['SMF', 'SMF'], ['IMF', 'IMF'], ['SCBF', 'SCBF'], ['C_SMF', 'C-SMF'], ['NON_SEISMIC', 'عادی']], sp.seismic_system, 74)}
          ${_sel('plate_steel', 'فولاد ورق', [['ST37', 'ST37'], ['ST52', 'ST52']], sp.plate_steel, 68)}
          ${_sel('electrode_grade', 'الکترود', [['E70', 'E70'], ['E80', 'E80'], ['E60', 'E60']], sp.electrode_grade, 64)}
          ${_sel('splice_location', 'محل وصله', [['FIELD', 'کارگاهی'], ['SHOP', 'کارخانه‌ای']], sp.splice_location, 82)}
          ${_sel('demand_mode', 'منبع نیرو', [['ETABS', 'نیروی ETABS'], ['DIRECT', 'نیروی دستی']], sp.demand_mode, 86)}
          <label class="chk" style="font-size:11px;"><input type="checkbox" id="ctmBear" ${sp.allow_direct_bearing ? 'checked' : ''} onchange="CustomMiscEditors.onFieldEdit()"/> اتکای مستقیم ۵۰٪</label>
          <div id="ctmDirectWrap" style="grid-column:span 3;display:${sp.demand_mode === 'DIRECT' ? 'flex' : 'none'};gap:6px;flex-wrap:wrap;">
            ${_fld('direct_Nu_kN', 'Nu(kN)', sp.direct_Nu_kN, 58, 50)}
            ${_fld('direct_Mu_kNm', 'Mu(kN·m)', sp.direct_Mu_kNm, 58, 20)}
            ${_fld('direct_Vu_kN', 'Vu(kN)', sp.direct_Vu_kN, 54, 20)}
          </div>
        </div>
        ${(isW || isB) ? `
          <div class="ctrg-sec">ورق‌های وصله بال و جان (${isW ? 'جوشی' : 'پیچی'}):</div>
          <div class="ctrg-grid">
            ${_fld('flange_b_mm', 'عرض بال b', sp.flange_b_mm, 54, 10)}
            ${_fld('flange_t_mm', 'ضخامت بال t', sp.flange_t_mm, 50, 2)}
            ${_fld('flange_L_half_mm', 'نصف‌طول L/2', sp.flange_L_half_mm, 54, 10)}
            ${isW ? _fld('flange_aw_mm', 'جوش بال aw', sp.flange_aw_mm, 48, 1) : _sel('bolt_name', 'پیچ', bolts, sp.bolt_name, 66)}
            ${_fld('web_b_mm', 'عرض جان b', sp.web_b_mm, 54, 10)}
            ${_fld('web_t_mm', 'ضخامت جان t', sp.web_t_mm, 50, 2)}
            ${_fld('web_L_half_mm', 'نصف‌طول جان', sp.web_L_half_mm, 54, 10)}
            ${isW ? _fld('web_aw_mm', 'جوش جان aw', sp.web_aw_mm, 48, 1) : _sel('bolt_grade', 'رده پیچ', [['10.9', '10.9'], ['8.8', '8.8'], ['A490', 'A490']], sp.bolt_grade, 68)}
            ${isB ? _fld('flange_bolt_rows', 'ردیف بال', sp.flange_bolt_rows, 46, 1) : ''}
            ${isB ? _fld('flange_bolt_cols', 'ستون بال', sp.flange_bolt_cols, 46, 1) : ''}
            ${isB ? _fld('web_bolt_rows', 'ردیف جان', sp.web_bolt_rows, 46, 1) : ''}
            ${isB ? _fld('web_bolt_cols', 'ستون جان', sp.web_bolt_cols, 46, 1) : ''}
          </div>` : `<div style="font-size:11px;color:var(--muted);padding:4px 0;">جوش شیاری با نفوذ کامل مستقیم (CJP + Backing Bar + NDT UT/RT 100%)</div>`}`;
    } else if (cat === 'PANEL_ZONE') {
      title = `🛡️ ادیتور چشمه اتصال (${sp.sub_type}) — <span class="ltr">${t.type_id}</span>`;
      engineName = 'design/panel_zone.py';
      bodyHtml = `
        <div class="ctrg-sec">ورق مضاعف چشمه اتصال و ورق پیوستگی / دیافراگم داخلی:</div>
        <div class="ctrg-grid">
          ${_sel('plate_steel', 'فولاد', [['ST37', 'ST37'], ['ST52', 'ST52']], sp.plate_steel, 68)}
          ${_sel('doubler_mode', 'نوع مضاعف', [['WEB_DOUBLER_PLATE', 'ورق مضاعف'], ['BOX_THICKER_WALL', 'تشدید دیواره باکس'], ['NONE', 'ندارد']], sp.doubler_mode, 102)}
          ${_sel('continuity_mode', 'نوع پیوستگی', [['CONTINUITY_PLATE', 'ورق پیوستگی'], ['INTERNAL_DIAPHRAGM', 'دیافراگم داخلی'], ['NONE', 'ندارد']], sp.continuity_mode, 102)}
          ${_fld('t_doubler_x_mm', 't مضاعف X', sp.t_doubler_x_mm, 52, 2)}
          ${_fld('t_doubler_y_mm', 't مضاعف Y', sp.t_doubler_y_mm, 52, 2)}
          ${_fld('t_continuity_mm', 't پیوستگی', sp.t_continuity_mm, 52, 2)}
          <label class="chk" style="grid-column:span 3;font-size:11px;"><input type="checkbox" id="ctmCft" ${sp.is_cft ? 'checked' : ''} onchange="CustomMiscEditors.onFieldEdit()"/> ستون باکس پرشده با بتن (CFT — سوراخ بتن‌ریزی و هواگیری روی دیافراگم)</label>
          ${_fld('cft_pour_hole_diam_mm', 'سوراخ بتن', sp.cft_pour_hole_diam_mm, 54, 10)}
          ${_fld('cft_vent_hole_diam_mm', 'هواگیری', sp.cft_vent_hole_diam_mm, 50, 5)}
        </div>`;
    } else {
      title = `🌉 ادیتور اتصال پیوسته تیر روی تیر (${sp.sub_type}) — <span class="ltr">${t.type_id}</span>`;
      engineName = 'design/continuous_beam.py';
      const isA1 = sp.sub_type === 'ALT1';
      bodyHtml = `
        <div class="ctrg-grid" style="margin-bottom:6px;">
          ${_sel('steel_grade', 'فولاد', [['ST37', 'ST37'], ['ST52', 'ST52']], sp.steel_grade, 68)}
          ${_sel('electrode_main', 'الکترود', [['E70', 'E70'], ['E60', 'E60'], ['E80', 'E80']], sp.electrode_main, 64)}
          ${_fld('gap_mm', 'گپ (mm)', sp.gap_mm, 48, 1)}
          ${_sel('demand_mode', 'منبع نیرو', [['ETABS', 'تخمین/ETABS'], ['DIRECT', 'نیروی دستی']], sp.demand_mode, 88)}
          <div id="ctmDirectWrap" style="grid-column:span 2;display:${sp.demand_mode === 'DIRECT' ? 'flex' : 'none'};gap:6px;">
            ${_fld('direct_Mu_kNm', 'Mu', sp.direct_Mu_kNm, 54, 10)}
            ${_fld('direct_Vu_kN', 'Vu', sp.direct_Vu_kN, 52, 10)}
          </div>
        </div>
        <div class="ctrg-sec">ورق پیوستگی بال فوقانی و نبشی‌های برشی جان:</div>
        <div class="ctrg-grid">
          ${_fld('top_plate_width_mm', 'عرض بالا', sp.top_plate_width_mm, 52, 5)}
          ${_fld('top_plate_thk_mm', 'ضخامت بالا', sp.top_plate_thk_mm, 50, 2)}
          ${_fld('top_plate_ext_mm', 'امتداد Lw', sp.top_plate_ext_mm, 54, 10)}
          ${_fld('aw_top_mm', 'aw بالا', sp.aw_top_mm, 48, 1)}
          ${_sel('angle_name', 'نبشی جان', [['L70x7', 'L70x7'], ['L80x8', 'L80x8'], ['L90x9', 'L90x9'], ['L100x10', 'L100x10'], ['L120x12', 'L120x12']], sp.angle_name, 76)}
          ${_fld('angle_length_mm', 'طول نبشی', sp.angle_length_mm, 54, 10)}
          ${_fld('aw_angle_mm', 'aw تیر', sp.aw_angle_mm, 48, 1)}
          ${_fld('aw_angle_sup_mm', 'aw اصلی', sp.aw_angle_sup_mm, 48, 1)}
        </div>
        ${isA1 ? `
          <div class="ctrg-sec">Alt 1 — ورق نشیمن و سخت‌کننده ذوزنقه‌ای تحتانی:</div>
          <div class="ctrg-grid">
            ${_fld('seat_length_mm', 'طول نشیمن', sp.seat_length_mm, 54, 10)}
            ${_fld('seat_width_mm', 'عرض نشیمن', sp.seat_width_mm, 54, 10)}
            ${_fld('seat_thk_mm', 't نشیمن', sp.seat_thk_mm, 48, 2)}
            ${_fld('stiff_thk_mm', 't لچکی', sp.stiff_thk_mm, 48, 2)}
            ${_fld('aw_stiff_mm', 'aw لچکی', sp.aw_stiff_mm, 48, 1)}
          </div>` : `
          <div class="ctrg-sec">Alt 2 — ورق پیوستگی بال تحتانی (تیرهای هم‌ارتفاع):</div>
          <div class="ctrg-grid">
            ${_fld('bot_plate_width_mm', 'عرض پایین', sp.bot_plate_width_mm, 54, 5)}
            ${_fld('bot_plate_thk_mm', 'ضخامت پایین', sp.bot_plate_thk_mm, 50, 2)}
            ${_fld('bot_plate_ext_mm', 'امتداد Lw', sp.bot_plate_ext_mm, 54, 10)}
            ${_fld('aw_bot_mm', 'aw پایین', sp.aw_bot_mm, 48, 1)}
          </div>`}`;
    }

    slot.innerHTML = `
      <div class="ctmisc-root">
        <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:6px;margin-bottom:7px;">
          <div>
            <strong style="font-size:12.5px;color:var(--accent);">${title}</strong>
            <span style="font-size:11px;color:var(--muted);margin-right:6px;">(${_refInfo.section})</span>
          </div>
          ${audBadge}
        </div>

        <div class="ctbp-preview-wrap" style="margin-bottom:8px;">
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:5px;">
            <div style="display:flex;gap:4px;">
              <button class="btn btn-sm ${_previewMode === '2d' ? 'btn-primary' : 'btn-outline'}" id="ctmiscBtn2D" onclick="CustomMiscEditors.setPreviewMode('2d')">📐 2D شماتیک</button>
              <button class="btn btn-sm ${_previewMode === '3d' ? 'btn-primary' : 'btn-outline'}" id="ctmiscBtn3D" onclick="CustomMiscEditors.setPreviewMode('3d')">🧊 3D تعاملی</button>
            </div>
            <span style="font-size:10.5px;color:var(--muted);" class="ltr">${_cat} · ${_refInfo.section || ''}</span>
          </div>
          <canvas id="ctmiscCanvas" width="380" height="165" style="width:100%;height:160px;display:${_previewMode === '2d' ? 'block' : 'none'};border-radius:6px;border:1px solid var(--border);"></canvas>
          <div id="ctmisc3DHost" class="svg-box" style="display:${_previewMode === '3d' ? 'block' : 'none'};height:230px;min-height:215px;"></div>
        </div>

        ${bodyHtml}

        <div style="display:grid;grid-template-columns:1fr 1fr;gap:6px;margin-top:10px;">
          <button class="btn btn-sm btn-outline" style="grid-column:span 2;" onclick="CustomMiscEditors.seedFromAutoDesign()">📥 بارگذاری ابعاد از طراح اصلی (${engineName})</button>
          <button class="btn btn-sm btn-primary" onclick="CustomMiscEditors.saveSpec()">💾 ذخیره جزئیات تیپ</button>
          <button class="btn btn-sm btn-warn" onclick="CustomMiscEditors.runBatchCheck()">🔍 کنترل کل اعضای تیپ با ETABS</button>
          <button class="btn btn-sm btn-success" style="grid-column:span 2;" onclick="CustomMiscEditors.applyAllToProject()">🚀 اعمال کل تیپ‌های دستی این خانواده روی پروژه (DXF و Tekla)</button>
        </div>

        <div id="ctmiscCheckResultBox" style="display:none;margin-top:8px;"></div>
      </div>`;

    drawPreview();
  }

  function onFieldEdit() {
    if (!_spec) return;
    if ($('ctmBear')) _spec.allow_direct_bearing = Boolean($('ctmBear').checked);
    if ($('ctmCft')) _spec.is_cft = Boolean($('ctmCft').checked);
    document.querySelectorAll('.ctmisc-root [data-mkey]').forEach((el) => {
      const k = el.getAttribute('data-mkey');
      if (!k) return;
      if (el.tagName === 'SELECT') {
        _spec[k] = el.value;
      } else {
        const v = parseFloat(el.value);
        if (Number.isFinite(v)) _spec[k] = v;
      }
    });
    if ($('ctmDirectWrap')) {
      $('ctmDirectWrap').style.display = (_spec.demand_mode === 'DIRECT') ? 'flex' : 'none';
    }
    drawPreview();
  }

  function _render3D() {
    if (!$('ctmisc3DHost') || !_spec || !_type) return;
    const sp = _spec;
    if (_cat === 'COLUMN_SPLICE' && window.ColumnSplice3D) {
      const rObj = {
        shape_family: _refInfo.family || 'BOX',
        splice_method: String(_type.sub_type || sp.sub_type || 'INDIRECT_WELDED').toUpperCase(),
        bot_section: _refInfo.section || 'BOX400x20',
        top_section: _refInfo.section || 'BOX400x20',
        d_bot_mm: _refInfo.d_mm, bf_bot_mm: _refInfo.bf_mm, tf_bot_mm: _refInfo.tf_mm, tw_bot_mm: _refInfo.tw_mm,
        d_top_mm: _refInfo.d_mm, bf_top_mm: _refInfo.bf_mm, tf_top_mm: _refInfo.tf_mm, tw_top_mm: _refInfo.tw_mm,
        flange_plate_b_mm: Number(sp.flange_b_mm || 300), flange_plate_t_mm: Number(sp.flange_t_mm || 18),
        flange_plate_L_half_mm: Number(sp.flange_L_half_mm || 320), flange_weld_aw_mm: Number(sp.flange_aw_mm || 10),
        web_plate_b_mm: Number(sp.web_b_mm || 260), web_plate_t_mm: Number(sp.web_t_mm || 12),
        web_plate_L_half_mm: Number(sp.web_L_half_mm || 260), web_weld_aw_mm: Number(sp.web_aw_mm || 8),
        bolt_name: sp.bolt_name || 'M24', flange_bolt_rows: Number(sp.flange_bolt_rows || 4),
        flange_bolt_cols: Number(sp.flange_bolt_cols || 2), web_bolt_rows: Number(sp.web_bolt_rows || 3),
        is_demand_critical_weld: String(sp.seismic_system || 'SMF').toUpperCase() === 'SMF',
        splice_elev_above_floor_mm: 1250,
      };
      ColumnSplice3D.show('ctmisc3DHost', '', rObj);
    } else if (_cat === 'PANEL_ZONE' && window.ThreeViewers) {
      const tdx = Number(sp.t_doubler_x_mm || 0), tdy = Number(sp.t_doubler_y_mm || 0);
      const row = {
        bottom_col_section: _refInfo.section || 'BOX400x20',
        is_cft: Boolean(sp.is_cft) || String(_refInfo.section || '').toUpperCase().includes('CFT'),
        col_dims: { family: _refInfo.family || 'BOX', d_mm: _refInfo.d_mm, bf_mm: _refInfo.bf_mm, tf_mm: _refInfo.tf_mm, tw_mm: _refInfo.tw_mm, beam_d_mm: 450 },
        t_continuity_max_mm: Number(sp.t_continuity_mm || 20),
        t_doubler_each_X_mm: tdx, t_doubler_each_Y_mm: tdy,
        box_pz_wall_X_mm: sp.doubler_mode === 'BOX_THICKER_WALL' && tdx > 0 ? (_refInfo.tw_mm + tdx) : 0,
        box_pz_wall_Y_mm: sp.doubler_mode === 'BOX_THICKER_WALL' && tdy > 0 ? (_refInfo.tf_mm + tdy) : 0,
        cft_pour_hole_diam_mm: Number(sp.cft_pour_hole_diam_mm || 180),
      };
      ThreeViewers.showPanelZone('ctmisc3DHost', row);
    } else if (_cat === 'CONTINUOUS_BEAM' && window.Continuous3D) {
      const alt = String(_type.sub_type || sp.sub_type || 'ALT1').toUpperCase();
      const grp = {
        type_id: _type.type_id,
        alt_mode: alt,
        main_section: alt === 'ALT1' ? 'PG600x250' : (_refInfo.section || 'IPE360'),
        cross_section: _refInfo.section || 'IPE360',
        design_result: {
          geometry: {
            ...sp,
            alt_mode: alt,
            main_d_mm: alt === 'ALT1' ? Math.max(_refInfo.d_mm + 200, 550) : _refInfo.d_mm,
            a_prime_mm: Math.max(_refInfo.bf_mm + 80, 260),
            cross_d_mm: _refInfo.d_mm,
            b_prime_mm: _refInfo.bf_mm,
          },
        },
      };
      Continuous3D.show('ctmisc3DHost', grp);
    }
  }

  function setPreviewMode(m) {
    _previewMode = (m === '3d') ? '3d' : '2d';
    if ($('ctmiscCanvas')) $('ctmiscCanvas').style.display = _previewMode === '2d' ? 'block' : 'none';
    if ($('ctmisc3DHost')) $('ctmisc3DHost').style.display = _previewMode === '3d' ? 'block' : 'none';
    if ($('ctmiscBtn2D')) $('ctmiscBtn2D').className = 'btn btn-sm ' + (_previewMode === '2d' ? 'btn-primary' : 'btn-outline');
    if ($('ctmiscBtn3D')) $('ctmiscBtn3D').className = 'btn btn-sm ' + (_previewMode === '3d' ? 'btn-primary' : 'btn-outline');
    if (_previewMode === '3d') setTimeout(_render3D, 15);
    else drawPreview();
  }

  function drawPreview() {
    if (_previewMode === '3d') { _render3D(); return; }
    const cv = $('ctmiscCanvas');
    if (!cv || !_spec) return;
    const dpr = window.devicePixelRatio || 1;
    const r = cv.getBoundingClientRect();
    const w = Math.max(280, Math.round(r.width || 380));
    const h = Math.max(145, Math.round(r.height || 160));
    if (cv.width !== Math.round(w * dpr) || cv.height !== Math.round(h * dpr)) {
      cv.width = Math.round(w * dpr);
      cv.height = Math.round(h * dpr);
    }
    const ctx = cv.getContext('2d');
    ctx.save();
    ctx.scale(dpr, dpr);

    const isLight = document.body.classList.contains('light');
    ctx.fillStyle = isLight ? '#ffffff' : '#0b1120';
    ctx.fillRect(0, 0, w, h);

    ctx.font = 'bold 10.5px monospace';
    if (_cat === 'COLUMN_SPLICE') {
      const cx = w * 0.5, cy = h * 0.52;
      // ستون پایینی و بالایی
      ctx.fillStyle = isLight ? '#cbd5e1' : '#334155';
      ctx.strokeStyle = isLight ? '#334155' : '#94a3b8';
      ctx.lineWidth = 1.6;
      ctx.fillRect(cx - 34, cy, 68, h - cy - 12); ctx.strokeRect(cx - 34, cy, 68, h - cy - 12);
      ctx.fillRect(cx - 28, 16, 56, cy - 16); ctx.strokeRect(cx - 28, 16, 56, cy - 16);
      // خط درز وصله
      ctx.strokeStyle = '#ef4444'; ctx.setLineDash([4, 3]);
      ctx.beginPath(); ctx.moveTo(cx - 52, cy); ctx.lineTo(cx + 52, cy); ctx.stroke(); ctx.setLineDash([]);
      if (_spec.sub_type !== 'DIRECT_CJP') {
        ctx.fillStyle = isLight ? '#d97706' : '#fbbf24';
        ctx.fillRect(cx - 42, cy - 38, 8, 76);
        ctx.fillRect(cx + 34, cy - 38, 8, 76);
        ctx.fillStyle = isLight ? '#059669' : '#34d399';
        ctx.fillRect(cx - 18, cy - 30, 36, 60);
      }
      ctx.fillStyle = isLight ? '#0f172a' : '#e2e8f0';
      ctx.fillText(`Splice: ${_spec.sub_type} (${_spec.seismic_system})`, 10, 18);
      ctx.fillText(_spec.sub_type === 'DIRECT_CJP' ? 'Full Penetration CJP Butt Weld' : `Flange PL${_spec.flange_t_mm}×${_spec.flange_b_mm} (L/2=${_spec.flange_L_half_mm}) | Web PL${_spec.web_t_mm}`, 10, h - 8);
    } else if (_cat === 'PANEL_ZONE') {
      const cx = w * 0.5, cy = h * 0.50;
      ctx.fillStyle = isLight ? '#cbd5e1' : '#334155';
      ctx.strokeStyle = isLight ? '#334155' : '#94a3b8';
      ctx.fillRect(cx - 30, 12, 60, h - 24); ctx.strokeRect(cx - 30, 12, 60, h - 24);
      // دو تیر چپ و راست
      ctx.fillStyle = isLight ? 'rgba(2,132,199,0.12)' : 'rgba(56,189,248,0.14)';
      ctx.strokeStyle = isLight ? '#0284c7' : '#38bdf8';
      ctx.fillRect(20, cy - 28, cx - 50, 56); ctx.strokeRect(20, cy - 28, cx - 50, 56);
      ctx.fillRect(cx + 30, cy - 28, w - cx - 50, 56); ctx.strokeRect(cx + 30, cy - 28, w - cx - 50, 56);
      // ورق مضاعف (هاشور نارنجی)
      if ((_spec.t_doubler_x_mm || 0) > 0 || (_spec.t_doubler_y_mm || 0) > 0) {
        ctx.fillStyle = 'rgba(245,158,11,0.38)';
        ctx.fillRect(cx - 24, cy - 36, 48, 72);
      }
      // ورق پیوستگی / دیافراگم
      if ((_spec.t_continuity_mm || 0) > 0) {
        ctx.fillStyle = '#dc2626';
        ctx.fillRect(cx - 28, cy - 28, 56, 5);
        ctx.fillRect(cx - 28, cy + 23, 56, 5);
      }
      ctx.fillStyle = isLight ? '#0f172a' : '#e2e8f0';
      ctx.fillText(`PZ: Doubler X/Y = ${_spec.t_doubler_x_mm}/${_spec.t_doubler_y_mm} mm`, 10, 18);
      ctx.fillText(`Continuity/Diaph: t=${_spec.t_continuity_mm}mm ${_spec.is_cft ? `(CFT Hole Ø${_spec.cft_pour_hole_diam_mm})` : ''}`, 10, h - 8);
    } else {
      const cx = w * 0.5, cy = h * 0.48;
      // تیر اصلی در وسط (مقطع I)
      ctx.fillStyle = isLight ? '#cbd5e1' : '#334155';
      ctx.strokeStyle = isLight ? '#334155' : '#94a3b8';
      ctx.fillRect(cx - 22, cy - 36, 44, 6);
      ctx.fillRect(cx - 22, cy + 38, 44, 6);
      ctx.fillRect(cx - 4, cy - 30, 8, 68);
      // تیر عبوری چپ و راست
      const bH = _spec.sub_type === 'ALT2' ? 74 : 52;
      ctx.fillStyle = isLight ? 'rgba(2,132,199,0.12)' : 'rgba(56,189,248,0.14)';
      ctx.strokeStyle = isLight ? '#0284c7' : '#38bdf8';
      ctx.fillRect(18, cy - 34, cx - 26, bH); ctx.strokeRect(18, cy - 34, cx - 26, bH);
      ctx.fillRect(cx + 8, cy - 34, w - cx - 26, bH); ctx.strokeRect(cx + 8, cy - 34, w - cx - 26, bH);
      // ورق پیوستگی بالا
      ctx.fillStyle = isLight ? '#d97706' : '#fbbf24';
      ctx.fillRect(cx - 88, cy - 42, 176, 7);
      if (_spec.sub_type === 'ALT2') {
        ctx.fillRect(cx - 88, cy + 44, 176, 7);
      } else {
        ctx.fillStyle = isLight ? '#059669' : '#34d399';
        ctx.fillRect(cx - 42, cy - 34 + bH, 84, 6);
        ctx.fillRect(cx - 26, cy - 28 + bH, 16, 18);
        ctx.fillRect(cx + 10, cy - 28 + bH, 16, 18);
      }
      ctx.fillStyle = isLight ? '#0f172a' : '#e2e8f0';
      ctx.fillText(`Continuous ${_spec.sub_type}: Top PL${_spec.top_plate_thk_mm}×${_spec.top_plate_width_mm} (ext=${_spec.top_plate_ext_mm})`, 10, 16);
      ctx.fillText(_spec.sub_type === 'ALT1' ? `Web: 4×${_spec.angle_name} | Seat t=${_spec.seat_thk_mm}, Stiff t=${_spec.stiff_thk_mm}` : `Web: 4×${_spec.angle_name} | Bot PL${_spec.bot_plate_thk_mm}×${_spec.bot_plate_width_mm}`, 10, h - 7);
    }

    ctx.restore();
  }

  async function seedFromAutoDesign() {
    if (!_type) return;
    const r = await _call('ct_seed_from_auto_design', [_type.type_id], `در حال بارگذاری ابعاد از طراح اصلی برای ${_type.type_id}...`);
    if (!r) return;
    _toast(`📥 ابعاد تیپ «${_type.type_id}» مستقیماً از طراح اصلی بارگذاری شد.`);
    if (window.CustomTypesUI) await CustomTypesUI.reloadPlan(false);
  }

  async function saveSpec() {
    if (!_type || !_spec) return;
    onFieldEdit();
    const payload = {
      category: _cat,
      type_id: _type.type_id,
      old_type_id: _type.type_id,
      sub_type: _spec.sub_type,
      mode: _type.mode,
      color: _type.color,
      notes: _type.notes || '',
      spec: _spec,
    };
    const r = await _call('ct_save_type', [payload], 'در حال ذخیره جزئیات تیپ...');
    if (!r) return;
    _toast(`✔ مشخصات تیپ «${r.type_id}» ذخیره شد.`);
    if (window.CustomTypesUI) await CustomTypesUI.reloadPlan(false);
  }

  async function runBatchCheck() {
    if (!_type || !_spec) return;
    onFieldEdit();
    const fnMap = {
      COLUMN_SPLICE: 'ct_check_col_splice_type',
      PANEL_ZONE: 'ct_check_pz_type',
      CONTINUOUS_BEAM: 'ct_check_continuous_type',
    };
    const r = await _call(fnMap[_cat], [_type.type_id, _spec], `در حال کنترل اعضای تیپ ${_type.type_id} با ETABS...`);
    if (!r) return;
    const box = $('ctmiscCheckResultBox');
    if (box) {
      const a = r.audit || {};
      const ok = Boolean(a.is_ok);
      box.style.display = 'block';
      const rowsHtml = (r.member_results || []).map((m) => {
        const c1 = m.col_label ? `${m.col_label} (${m.story_pair || m.story || ''})` : `${m.pair || m.crossing_id} (${m.story || ''})`;
        const c2 = m.sections || (m.req_db_xy ? `db:${m.req_db_xy} / cp:${m.req_cp}` : `M=${m.mu_kNm}/V=${m.vu_kN}`);
        return `<tr>
          <td class="ltr">${c1}</td>
          <td class="ltr">${c2}</td>
          <td class="ltr"><strong>${m.max_dcr}</strong></td>
          <td><span class="pill ${m.is_ok ? 'ok' : 'bad'}">${m.is_ok ? 'OK' : 'NG'}</span></td>
          <td style="font-size:10px;">${m.governing}</td>
        </tr>`;
      }).join('');
      box.innerHTML = `
        <div style="padding:7px 9px;border-radius:7px;border:1px solid ${ok ? '#16a34a' : '#dc2626'};background:${ok ? 'rgba(22,163,74,0.10)' : 'rgba(220,38,38,0.10)'};margin-bottom:6px;font-size:11.5px;">
          <strong style="color:${ok ? '#16a34a' : '#dc2626'};">${ok ? '✔ همه اعضای تیپ قبول شدند (OK)' : '✖ نیاز به اصلاح روی برخی اعضا (NG)'}</strong>
          — قبول: <b>${a.ok_count}/${a.checked_count}</b> | Max D/C = <b class="ltr">${a.max_dcr}</b> | بحرانی: <b class="ltr">${a.governing_label}</b>
        </div>
        <div style="max-height:145px;overflow:auto;border:1px solid var(--border);border-radius:6px;margin-bottom:6px;">
          <table style="width:100%;font-size:10.5px;border-collapse:collapse;">
            <thead><tr><th>عضو / گره</th><th>مقطع / تقاضا</th><th>D/C</th><th>وضعیت</th><th>حاکم</th></tr></thead>
            <tbody>${rowsHtml}</tbody>
          </table>
        </div>
        <details>
          <summary style="cursor:pointer;font-size:11px;font-weight:700;color:var(--accent);">جزئیات کنترل‌های عضو بحرانی (${(r.governing_checks || []).length} کنترل)</summary>
          <div style="max-height:160px;overflow:auto;margin-top:4px;border:1px solid var(--border);border-radius:6px;">
            <table style="width:100%;font-size:10.5px;border-collapse:collapse;">
              <thead><tr><th>کنترل</th><th>تقاضا</th><th>ظرفیت</th><th>D/C</th><th>نتیجه</th></tr></thead>
              <tbody>
                ${(r.governing_checks || []).map((c) => `<tr>
                  <td>${c.name}</td>
                  <td class="ltr">${Number(c.demand || 0).toFixed(1)}</td>
                  <td class="ltr">${Number(c.capacity || 0).toFixed(1)} ${c.unit || ''}</td>
                  <td class="ltr"><strong>${Number(c.dcr || 0).toFixed(3)}</strong></td>
                  <td><span class="pill ${c.is_ok ? 'ok' : 'bad'}">${c.is_ok ? 'OK' : 'NG'}</span></td>
                </tr>`).join('')}
              </tbody>
            </table>
          </div>
        </details>`;
    }
    if (window.CustomTypesUI && typeof CustomTypesUI.syncAuditStatus === 'function') CustomTypesUI.syncAuditStatus(_type.type_id, r.audit);
    _toast(`${r.audit.is_ok ? '✔' : '⚠'} کنترل تیپ «${_type.type_id}»: ${r.audit.ok_count}/${r.audit.checked_count} قبول | Max D/C = ${r.audit.max_dcr}`, r.audit.is_ok ? 'ok' : 'warn');
  }

  async function applyAllToProject() {
    if (_type && _spec) await saveSpec();
    const fnMap = {
      COLUMN_SPLICE: 'ct_apply_col_splice_to_project',
      PANEL_ZONE: 'ct_apply_pz_to_project',
      CONTINUOUS_BEAM: 'ct_apply_continuous_to_project',
    };
    const r = await _call(fnMap[_cat], [], 'در حال تزریق تیپ‌های دستی روی پروژه (DXF و Tekla)...');
    if (!r) return;
    _toast(`🚀 ${r.applied_custom_types.length} تیپ دستی روی پروژه اعمال شد! خروجی DXF و Tekla آماده است.`);
  }

  if (window.CustomTypesUI && typeof window.CustomTypesUI.registerSpecRenderer === 'function') {
    window.CustomTypesUI.registerSpecRenderer('COLUMN_SPLICE', (slot, t, d) => renderCategory('COLUMN_SPLICE', slot, t, d));
    window.CustomTypesUI.registerSpecRenderer('PANEL_ZONE', (slot, t, d) => renderCategory('PANEL_ZONE', slot, t, d));
    window.CustomTypesUI.registerSpecRenderer('CONTINUOUS_BEAM', (slot, t, d) => renderCategory('CONTINUOUS_BEAM', slot, t, d));
  }

  return { onFieldEdit, drawPreview, setPreviewMode, seedFromAutoDesign, saveSpec, runBatchCheck, applyAllToProject };
})();
