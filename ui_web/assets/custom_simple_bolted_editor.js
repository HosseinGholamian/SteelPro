/* ui_web/assets/custom_simple_bolted_editor.js — فاز ۷-۵: ادیتور دقیق اتصالات مفصلی پیچی (کل ۹ زیرتیپ) */
window.CustomSimpleBoltedEditor = (() => {
  const $ = (id) => document.getElementById(id);

  let _type = null;
  let _planData = null;
  let _spec = null;
  let _beamInfo = { d_mm: 240, bf_mm: 120, tf_mm: 9.8, tw_mm: 6.2, section: '' };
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
        _toast('✖ ' + ((res && res.error) || 'خطا در عملیات اتصال مفصلی پیچی'), 'err');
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

  function _inferBeam(t, planData) {
    const bms = (planData && planData.beams) || [];
    const mids = new Set(t.member_ids || []);
    const b = bms.find((x) => mids.has(x.id) && x.is_steel !== false) || bms.find((x) => x.is_steel !== false) || bms[0];
    const sec = (b && b.section) ? String(b.section) : 'IPE240';
    if (b && Number(b.d_mm) > 50 && Number(b.tf_mm) > 1 && Number(b.tw_mm) > 1) {
      return {
        d_mm: Number(b.d_mm),
        bf_mm: Number(b.bf_mm) || Math.round(Number(b.d_mm) * 0.47),
        tf_mm: Number(b.tf_mm),
        tw_mm: Number(b.tw_mm),
        section: sec,
      };
    }
    return { d_mm: 240, bf_mm: 120, tf_mm: 9.8, tw_mm: 6.2, section: sec };
  }

  function _r5(v, lo = 0) { return Math.max(lo, Math.round(v / 5) * 5); }

  function _defaultSpec(subType, bm) {
    const st = String(subType || 'BOLT_SHEAR_TAB').toUpperCase();
    const d = bm.d_mm, bf = bm.bf_mm, tf = bm.tf_mm, tw = bm.tw_mm;
    const hAv = Math.max(120, d - 2 * tf - 35);
    const nr = Math.max(2, Math.min(6, Math.floor((hAv - 70) / 65) + 1));
    const L = _r5(Math.max(130, Math.min(hAv, (nr - 1) * 65 + 70)), 130);
    const base = {
      sub_type: st, steel_grade: 'ST37', bolt_grade: '10.9', bolt_behavior: 'BEARING_PT',
      hole_type: 'STD', slip_mu: 0.30, threads_excluded: false, electrode: 'E70', gap_mm: 15,
      apply_ends: 'PINNED_ONLY', demand_mode: 'ETABS', direct_Vu_kN: 95,
    };
    if (st === 'BOLT_SHEAR_TAB') {
      return { ...base, L_mm: L, b_pl_mm: 100, tp_mm: Math.max(8, Math.ceil(tw / 2) * 2), a_mm: 65, bolt_name: 'M20', n_rows: nr, n_cols: 1, s_mm: 65, s_h_mm: 60, le_v_mm: 35, le_h_mm: 35, aw_sup_mm: 6, skew_angle_deg: 0 };
    }
    if (st === 'BOLT_2L_WB') {
      return { ...base, variant: 'BOLT_WEB_WELD_SUP', leg_mm: 80, t_a_mm: 8, L_mm: L, bolt_name: 'M20', n_rows: nr, s_mm: 65, le_v_mm: 35, le_h_mm: 35, a_mm: 50, awB_mm: 6, awA_mm: 5, b_hor_mm: 65, return_c_mm: 12 };
    }
    if (st === 'BOLT_2L_ALL') {
      return { ...base, leg_mm: 90, t_a_mm: 8, L_mm: L, bolt_name: 'M20', n_rows: nr, n_cols_a: 1, s_mm: 65, le_v_mm: 35, le_h_mm: 35, a_mm: 55 };
    }
    if (st === 'BOLT_1L') {
      return { ...base, variant: 'BOLT_WEB_WELD_SUP', leg_mm: 90, t_a_mm: 10, L_mm: L, bolt_name: 'M20', n_rows: nr, s_mm: 65, le_v_mm: 35, le_h_mm: 35, a_mm: 55, awB_mm: 6, return_c_mm: 16 };
    }
    if (st === 'BOLT_TEE') {
      return { ...base, bf_mm: 110, tf_mm: 10, ts_mm: 10, stem_len_mm: 105, L_mm: L, bolt_name: 'M20', n_rows: nr, s_mm: 65, le_v_mm: 35, le_h_mm: 35, a_mm: 65, awB_mm: 6, return_c_mm: 12 };
    }
    if (st === 'BOLT_ENDPLATE') {
      const bep = _r5(Math.max(140, bf * 0.90), 140);
      return { ...base, L_mm: L, b_ep_mm: bep, tp_mm: 10, g_mm: Math.min(bep - 60, 80), bolt_name: 'M20', n_rows: nr, s_mm: 65, le_v_mm: 35, le_h_mm: 35, aw_web_mm: 6 };
    }
    if (st === 'BOLT_SEAT') {
      return { ...base, variant: 'ALL_BOLTED', leg_mm: 120, t_a_mm: 12, L_seat_mm: _r5(bf + 50, 150), bolt_name: 'M20', n_rows_v: 2, s_v_mm: 65, le_v_mm: 35, aw_col_mm: 6, top_angle: 'L80x8' };
    }
    if (st === 'BOLT_STIFF_SEAT') {
      return { ...base, w_seat_mm: _r5(bf + 60, 180), bs_mm: 180, tp_mm: 15, n_stiffeners: 1, hs_mm: 250, ts_mm: 15, aw_col_mm: 6, top_angle: 'L80x8', include_web_plate: false, web_plate_t_mm: 10, web_bolt_name: 'M20', web_bolt_count: 3 };
    }
    return { ...base, h_mm: L, b_mm: 175, t_mm: 10, t_stiff_mm: Math.max(10, Math.ceil(tw / 2) * 2), F1_mm: 35, F2_mm: 90, F3_mm: 35, F4_mm: 65, bolt_name: 'M20', n_bolts_per_col: nr, aw_stiff_mm: 6 };
  }

  function _fld(k, lbl, val, w = 54, step = 'any') {
    return `<div class="field"><label>${lbl}:</label><input type="number" data-sbkey="${k}" value="${val}" step="${step}" class="ltr" style="width:${w}px;" oninput="CustomSimpleBoltedEditor.onFieldEdit()"/></div>`;
  }
  function _sel(k, lbl, opts, cur, w = 84) {
    return `<div class="field"><label>${lbl}:</label><select data-sbkey="${k}" style="width:${w}px;" onchange="CustomSimpleBoltedEditor.onFieldEdit()">${opts.map(([v, t]) => `<option value="${v}" ${String(v) === String(cur) ? 'selected' : ''}>${t}</option>`).join('')}</select></div>`;
  }

  function render(slot, t, planData) {
    _type = t;
    _planData = planData;
    _beamInfo = _inferBeam(t, planData);
    const st = String(t.sub_type || 'BOLT_SHEAR_TAB').toUpperCase();
    const def = _defaultSpec(st, _beamInfo);
    const sp = (t.spec && t.spec.sub_type === st) ? { ...def, ...t.spec } : def;
    sp.sub_type = st;
    _spec = sp;

    const aud = t.audit_summary || {};
    const audBadge = aud.checked_count
      ? `<span class="pill ${aud.is_ok ? 'ok' : 'bad'}">${aud.is_ok ? '✔ OK' : '✖ NG'} | Max D/C=${aud.max_dcr} (${aud.ok_count}/${aud.checked_count})</span>`
      : '<span class="pill info">هنوز کنترل نشده</span>';

    const bolts = [['M16', 'M16'], ['M20', 'M20'], ['M22', 'M22'], ['M24', 'M24'], ['M27', 'M27']];
    let bodyHtml = '';

    if (st === 'BOLT_SHEAR_TAB') {
      bodyHtml = `
        <div class="ctrg-sec">ابعاد ورق برشی تکی (Shear Tab)، پیچ‌ها و جوش به تکیه‌گاه:</div>
        <div class="ctrg-grid">
          ${_fld('L_mm', 'ارتفاع L', sp.L_mm, 54, 10)}
          ${_fld('b_pl_mm', 'عرض b', sp.b_pl_mm, 52, 5)}
          ${_fld('tp_mm', 'ضخامت tp', sp.tp_mm, 48, 2)}
          ${_fld('a_mm', 'فاصله a', sp.a_mm, 50, 5)}
          ${_sel('bolt_name', 'پیچ', bolts, sp.bolt_name, 66)}
          ${_fld('n_rows', 'ردیف', sp.n_rows, 46, 1)}
          ${_sel('n_cols', 'ستون پیچ', [['1', '۱ ستون'], ['2', '۲ ستون']], sp.n_cols, 72)}
          ${_fld('s_mm', 'گام عمودی', sp.s_mm, 50, 5)}
          ${_fld('s_h_mm', 'گام افقی', sp.s_h_mm, 50, 5)}
          ${_fld('le_v_mm', 'لبه عمودی', sp.le_v_mm, 48, 5)}
          ${_fld('le_h_mm', 'لبه افقی', sp.le_h_mm, 48, 5)}
          ${_fld('aw_sup_mm', 'aw تکیه‌گاه', sp.aw_sup_mm, 48, 1)}
          ${_fld('skew_angle_deg', 'مورب α°', sp.skew_angle_deg, 48, 5)}
        </div>`;
    } else if (st === 'BOLT_2L_WB') {
      bodyHtml = `
        <div class="ctrg-sec">نبشی دوبل جوشی-پیچی (2L):</div>
        <div class="ctrg-grid">
          <div style="grid-column:span 3;">${_sel('variant', 'آرایش', [['BOLT_WEB_WELD_SUP', 'پیچ به جان تیر + جوش به تکیه‌گاه'], ['WELD_WEB_BOLT_SUP', 'جوش C به جان تیر + پیچ به تکیه‌گاه']], sp.variant, 220)}</div>
          ${_fld('leg_mm', 'ساق L', sp.leg_mm, 52, 10)}
          ${_fld('t_a_mm', 'ضخامت t', sp.t_a_mm, 48, 1)}
          ${_fld('L_mm', 'طول L', sp.L_mm, 54, 10)}
          ${_sel('bolt_name', 'پیچ', bolts, sp.bolt_name, 66)}
          ${_fld('n_rows', 'ردیف', sp.n_rows, 46, 1)}
          ${_fld('s_mm', 'گام s', sp.s_mm, 50, 5)}
          ${_fld('a_mm', 'فاصله a', sp.a_mm, 50, 5)}
          ${_fld('awB_mm', 'awB تکیه‌گاه', sp.awB_mm, 48, 1)}
          ${_fld('awA_mm', 'awA تیر', sp.awA_mm, 48, 1)}
          ${_fld('b_hor_mm', 'افقی b', sp.b_hor_mm, 50, 5)}
          ${_fld('return_c_mm', 'برگشت', sp.return_c_mm, 48, 2)}
        </div>`;
    } else if (st === 'BOLT_2L_ALL') {
      bodyHtml = `
        <div class="ctrg-sec">نبشی دوبل تمام‌پیچی (2L All-Bolted):</div>
        <div class="ctrg-grid">
          ${_fld('leg_mm', 'ساق L', sp.leg_mm, 52, 10)}
          ${_fld('t_a_mm', 'ضخامت t', sp.t_a_mm, 48, 1)}
          ${_fld('L_mm', 'طول L', sp.L_mm, 54, 10)}
          ${_sel('bolt_name', 'پیچ', bolts, sp.bolt_name, 66)}
          ${_fld('n_rows', 'ردیف', sp.n_rows, 46, 1)}
          ${_sel('n_cols_a', 'ستون جان', [['1', '۱ ستون'], ['2', '۲ ستون']], sp.n_cols_a, 72)}
          ${_fld('s_mm', 'گام s', sp.s_mm, 50, 5)}
          ${_fld('le_v_mm', 'لبه عمودی', sp.le_v_mm, 48, 5)}
          ${_fld('a_mm', 'فاصله a', sp.a_mm, 50, 5)}
        </div>`;
    } else if (st === 'BOLT_1L') {
      bodyHtml = `
        <div class="ctrg-sec">نبشی تک پیچی (1L):</div>
        <div class="ctrg-grid">
          <div style="grid-column:span 3;">${_sel('variant', 'آرایش', [['BOLT_WEB_WELD_SUP', 'پیچ به جان + جوش ۳وجهی به تکیه‌گاه'], ['ALL_BOLTED', 'تمام‌پیچی (تیر و تکیه‌گاه)']], sp.variant, 220)}</div>
          ${_fld('leg_mm', 'ساق L', sp.leg_mm, 52, 10)}
          ${_fld('t_a_mm', 'ضخامت t', sp.t_a_mm, 48, 1)}
          ${_fld('L_mm', 'طول L', sp.L_mm, 54, 10)}
          ${_sel('bolt_name', 'پیچ', bolts, sp.bolt_name, 66)}
          ${_fld('n_rows', 'ردیف', sp.n_rows, 46, 1)}
          ${_fld('s_mm', 'گام s', sp.s_mm, 50, 5)}
          ${_fld('a_mm', 'فاصله a', sp.a_mm, 50, 5)}
          ${_fld('awB_mm', 'awB تکیه‌گاه', sp.awB_mm, 48, 1)}
          ${_fld('return_c_mm', 'برگشت', sp.return_c_mm, 48, 2)}
        </div>`;
    } else if (st === 'BOLT_TEE') {
      bodyHtml = `
        <div class="ctrg-sec">سپری پیچی در جان تیر (Bolted Tee):</div>
        <div class="ctrg-grid">
          ${_fld('bf_mm', 'عرض بال bf', sp.bf_mm, 52, 5)}
          ${_fld('tf_mm', 'ضخامت tf', sp.tf_mm, 48, 2)}
          ${_fld('ts_mm', 'جان ts', sp.ts_mm, 48, 2)}
          ${_fld('stem_len_mm', 'طول جان', sp.stem_len_mm, 52, 5)}
          ${_fld('L_mm', 'ارتفاع L', sp.L_mm, 54, 10)}
          ${_sel('bolt_name', 'پیچ', bolts, sp.bolt_name, 66)}
          ${_fld('n_rows', 'ردیف', sp.n_rows, 46, 1)}
          ${_fld('s_mm', 'گام s', sp.s_mm, 50, 5)}
          ${_fld('a_mm', 'فاصله a', sp.a_mm, 50, 5)}
          ${_fld('awB_mm', 'awB تکیه‌گاه', sp.awB_mm, 48, 1)}
        </div>`;
    } else if (st === 'BOLT_ENDPLATE') {
      bodyHtml = `
        <div class="ctrg-sec">ورق انتهایی پیچی (End Plate):</div>
        <div class="ctrg-grid">
          ${_fld('L_mm', 'ارتفاع L', sp.L_mm, 54, 10)}
          ${_fld('b_ep_mm', 'عرض b_ep', sp.b_ep_mm, 54, 10)}
          ${_fld('tp_mm', 'ضخامت tp', sp.tp_mm, 48, 2)}
          ${_fld('g_mm', 'گیج g', sp.g_mm, 50, 5)}
          ${_sel('bolt_name', 'پیچ', bolts, sp.bolt_name, 66)}
          ${_fld('n_rows', 'ردیف(×2)', sp.n_rows, 46, 1)}
          ${_fld('s_mm', 'گام s', sp.s_mm, 50, 5)}
          ${_fld('le_v_mm', 'لبه عمودی', sp.le_v_mm, 48, 5)}
          ${_fld('aw_web_mm', 'aw جان تیر', sp.aw_web_mm, 48, 1)}
        </div>`;
    } else if (st === 'BOLT_SEAT') {
      bodyHtml = `
        <div class="ctrg-sec">نشیمن تقویت‌نشده پیچی / جوشی-پیچی:</div>
        <div class="ctrg-grid">
          <div style="grid-column:span 3;">${_sel('variant', 'نوع اتصال به ستون', [['ALL_BOLTED', 'تمام‌پیچی به ستون'], ['WELD_COL_BOLT_BEAM', 'جوشی به ستون + پیچ به بال تیر']], sp.variant, 220)}</div>
          ${_fld('leg_mm', 'ساق نبشی', sp.leg_mm, 54, 10)}
          ${_fld('t_a_mm', 'ضخامت t', sp.t_a_mm, 48, 2)}
          ${_fld('L_seat_mm', 'عرض نشیمن', sp.L_seat_mm, 54, 10)}
          ${_sel('bolt_name', 'پیچ ستون', bolts, sp.bolt_name, 66)}
          ${_fld('n_rows_v', 'ردیف(×2)', sp.n_rows_v, 46, 1)}
          ${_fld('s_v_mm', 'گام عمودی', sp.s_v_mm, 50, 5)}
          ${_fld('aw_col_mm', 'aw ستون', sp.aw_col_mm, 48, 1)}
          ${_sel('top_angle', 'نبشی بالا', [['L60x6', 'L60x6'], ['L70x7', 'L70x7'], ['L80x8', 'L80x8']], sp.top_angle, 72)}
        </div>`;
    } else if (st === 'BOLT_STIFF_SEAT') {
      bodyHtml = `
        <div class="ctrg-sec">نشیمن تقویت‌شده پیچی (Stiffened Seat):</div>
        <div class="ctrg-grid">
          ${_fld('w_seat_mm', 'عرض ورق', sp.w_seat_mm, 54, 10)}
          ${_fld('bs_mm', 'عمق bs', sp.bs_mm, 54, 10)}
          ${_fld('tp_mm', 'ضخامت tp', sp.tp_mm, 48, 2)}
          ${_sel('n_stiffeners', 'تعداد لچکی', [['1', '۱ سخت‌کننده'], ['2', '۲ سخت‌کننده']], sp.n_stiffeners, 84)}
          ${_fld('hs_mm', 'ارتفاع hs', sp.hs_mm, 54, 10)}
          ${_fld('ts_mm', 'ضخامت ts', sp.ts_mm, 48, 2)}
          ${_fld('aw_col_mm', 'aw ستون', sp.aw_col_mm, 48, 1)}
          ${_sel('top_angle', 'نبشی بالا', [['L60x6', 'L60x6'], ['L70x7', 'L70x7'], ['L80x8', 'L80x8']], sp.top_angle, 72)}
          <label class="chk" style="grid-column:span 3;font-size:11px;">
            <input type="checkbox" id="ctsbIncWp" ${sp.include_web_plate ? 'checked' : ''} onchange="CustomSimpleBoltedEditor.onFieldEdit()"/> ورق جان پیچی تکمیلی
          </label>
        </div>`;
    } else {
      bodyHtml = `
        <div class="ctrg-sec">دو ورق پیچی دوبرشه به سخت‌کننده جان تیر اصلی (Double Plate):</div>
        <div class="ctrg-grid">
          ${_fld('h_mm', 'ارتفاع h', sp.h_mm, 54, 10)}
          ${_fld('b_mm', 'عرض b', sp.b_mm, 54, 5)}
          ${_fld('t_mm', 'ضخامت t', sp.t_mm, 48, 2)}
          ${_fld('t_stiff_mm', 't سخت‌کننده', sp.t_stiff_mm, 48, 2)}
          ${_sel('bolt_name', 'پیچ', bolts, sp.bolt_name, 66)}
          ${_fld('n_bolts_per_col', 'ردیف/ستون', sp.n_bolts_per_col, 48, 1)}
          ${_fld('F1_mm', 'لبه F1', sp.F1_mm, 48, 5)}
          ${_fld('F2_mm', 'فاصله F2', sp.F2_mm, 50, 5)}
          ${_fld('F3_mm', 'لبه F3', sp.F3_mm, 48, 5)}
          ${_fld('F4_mm', 'گام F4', sp.F4_mm, 50, 5)}
          ${_fld('aw_stiff_mm', 'aw سخت‌کننده', sp.aw_stiff_mm, 48, 1)}
        </div>`;
    }

    slot.innerHTML = `
      <div class="ctsb-root">
        <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:6px;margin-bottom:7px;">
          <div>
            <strong style="font-size:12.5px;color:var(--accent);">🔩 ادیتور اتصال مفصلی پیچی (${st}) — <span class="ltr">${t.type_id}</span></strong>
            <span style="font-size:11px;color:var(--muted);margin-right:6px;">(${_beamInfo.section})</span>
          </div>
          ${audBadge}
        </div>

        <div class="ctrg-grid" style="margin-bottom:6px;">
          ${_sel('bolt_grade', 'رده پیچ', [['10.9', '10.9'], ['8.8', '8.8'], ['A490', 'A490'], ['A325', 'A325']], sp.bolt_grade, 68)}
          ${_sel('bolt_behavior', 'عملکرد', [['BEARING_PT', 'اتکایی (PT)'], ['SLIP_CRITICAL', 'لغزش بحرانی']], sp.bolt_behavior, 88)}
          ${_sel('steel_grade', 'ورق', [['ST37', 'ST37'], ['ST52', 'ST52']], sp.steel_grade, 66)}
          ${_sel('apply_ends', 'انتهاها', [['PINNED_ONLY', 'فقط مفصلی'], ['BOTH', 'هر دو سر'], ['I', 'فقط I'], ['J', 'فقط J']], sp.apply_ends, 88)}
          ${_sel('demand_mode', 'منبع برش', [['ETABS', 'برش ETABS'], ['DIRECT', 'برش دستی']], sp.demand_mode, 86)}
          <div id="ctsbDirectWrap" style="display:${sp.demand_mode === 'DIRECT' ? 'block' : 'none'};">
            ${_fld('direct_Vu_kN', 'Vu (kN)', sp.direct_Vu_kN, 54, 10)}
          </div>
        </div>

        <div class="ctbp-preview-wrap" style="margin-bottom:8px;">
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:5px;">
            <div style="display:flex;gap:4px;">
              <button class="btn btn-sm ${_previewMode === '2d' ? 'btn-primary' : 'btn-outline'}" id="ctsbBtn2D" onclick="CustomSimpleBoltedEditor.setPreviewMode('2d')">📐 2D شماتیک</button>
              <button class="btn btn-sm ${_previewMode === '3d' ? 'btn-primary' : 'btn-outline'}" id="ctsbBtn3D" onclick="CustomSimpleBoltedEditor.setPreviewMode('3d')">🧊 3D تعاملی</button>
            </div>
            <span style="font-size:10.5px;color:var(--muted);" class="ltr">${st} · ${_beamInfo.section || 'IPE240'}</span>
          </div>
          <canvas id="ctsbCanvas" width="380" height="165" style="width:100%;height:160px;display:${_previewMode === '2d' ? 'block' : 'none'};border-radius:6px;border:1px solid var(--border);"></canvas>
          <div id="ctsb3DHost" class="svg-box" style="display:${_previewMode === '3d' ? 'block' : 'none'};height:230px;min-height:215px;"></div>
        </div>

        ${bodyHtml}

        <div style="display:grid;grid-template-columns:1fr 1fr;gap:6px;margin-top:10px;">
          <button class="btn btn-sm btn-outline" style="grid-column:span 2;" onclick="CustomSimpleBoltedEditor.seedFromAutoDesign()">📥 بارگذاری ابعاد از طراح اصلی (design/simple_bolted.py)</button>
          <button class="btn btn-sm btn-primary" onclick="CustomSimpleBoltedEditor.saveSpec()">💾 ذخیره جزئیات تیپ</button>
          <button class="btn btn-sm btn-warn" onclick="CustomSimpleBoltedEditor.runBatchCheck()">🔍 کنترل کل انتهاهای تیپ با ETABS</button>
          <button class="btn btn-sm btn-success" style="grid-column:span 2;" onclick="CustomSimpleBoltedEditor.applyAllToProject()">🚀 اعمال کل تیپ‌های دستی مفصلی پیچی روی پروژه (DXF و Tekla)</button>
        </div>

        <div id="ctsbCheckResultBox" style="display:none;margin-top:8px;"></div>
      </div>`;

    drawPreview();
  }

  function onFieldEdit() {
    if (!_spec) return;
    const wpEl = $('ctsbIncWp');
    if (wpEl) _spec.include_web_plate = Boolean(wpEl.checked);
    document.querySelectorAll('.ctsb-root [data-sbkey]').forEach((el) => {
      const k = el.getAttribute('data-sbkey');
      if (!k) return;
      if (el.tagName === 'SELECT') {
        _spec[k] = (k === 'n_cols' || k === 'n_cols_a' || k === 'n_stiffeners') ? parseInt(el.value, 10) : el.value;
      } else {
        const v = parseFloat(el.value);
        if (Number.isFinite(v)) _spec[k] = v;
      }
    });
    if ($('ctsbDirectWrap')) {
      $('ctsbDirectWrap').style.display = (_spec.demand_mode === 'DIRECT') ? 'block' : 'none';
    }
    drawPreview();
  }

  function _render3D() {
    if (!window.SimpleBolted3D || !$('ctsb3DHost') || !_spec || !_type) return;
    const sp = _spec;
    const ct = String(_type.sub_type || sp.sub_type || 'BOLT_SHEAR_TAB').toUpperCase();
    const dBolt = parseInt(String(sp.bolt_name || 'M20').replace(/\D/g, ''), 10) || 20;
    const gMap = {
      ...sp,
      d_b_mm: dBolt,
      n_bolts_per_col: Number(sp.n_rows || 3),
      n_bolt_cols: Number(sp.n_cols || 1),
      t_pl_mm: Number(sp.tp_mm || sp.t_mm || 10),
    };
    const grp = {
      type_id: _type.type_id,
      conn_type: ct,
      beam_section: _beamInfo.section || 'IPE240',
      support_kind: ct === 'BOLT_DBL_PLATE' ? 'BEAM_WEB' : 'COL_FLANGE',
      support_section: 'BOX350x15',
      is_coped_top: false,
      beam_dims: { d_mm: _beamInfo.d_mm, bf_mm: _beamInfo.bf_mm, tf_mm: _beamInfo.tf_mm, tw_mm: _beamInfo.tw_mm },
      design: { conn_type: ct, bolt_grade: sp.bolt_grade || '10.9', geometry: gMap },
    };
    SimpleBolted3D.show('ctsb3DHost', grp);
  }

  function setPreviewMode(m) {
    _previewMode = (m === '3d') ? '3d' : '2d';
    if ($('ctsbCanvas')) $('ctsbCanvas').style.display = _previewMode === '2d' ? 'block' : 'none';
    if ($('ctsb3DHost')) $('ctsb3DHost').style.display = _previewMode === '3d' ? 'block' : 'none';
    if ($('ctsbBtn2D')) $('ctsbBtn2D').className = 'btn btn-sm ' + (_previewMode === '2d' ? 'btn-primary' : 'btn-outline');
    if ($('ctsbBtn3D')) $('ctsbBtn3D').className = 'btn btn-sm ' + (_previewMode === '3d' ? 'btn-primary' : 'btn-outline');
    if (_previewMode === '3d') setTimeout(_render3D, 15);
    else drawPreview();
  }

  function drawPreview() {
    if (_previewMode === '3d') { _render3D(); return; }
    const cv = $('ctsbCanvas');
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

    const st = _spec.sub_type;
    const supX = 56;
    const cy = h * 0.50;
    const bmH = 66;
    const gapPx = st === 'BOLT_ENDPLATE' ? 8 : Math.max(6, Math.min(12, (_spec.gap_mm || 15) * 0.5));

    // تکیه‌گاه سمت چپ
    ctx.fillStyle = isLight ? '#cbd5e1' : '#334155';
    ctx.strokeStyle = isLight ? '#334155' : '#94a3b8';
    ctx.lineWidth = 1.6;
    ctx.fillRect(16, 12, supX - 16, h - 24);
    ctx.strokeRect(16, 12, supX - 16, h - 24);

    // تیر افقی
    const bmX = supX + gapPx;
    const bmL = w - bmX - 20;
    ctx.fillStyle = isLight ? 'rgba(2,132,199,0.10)' : 'rgba(56,189,248,0.12)';
    ctx.strokeStyle = isLight ? '#0284c7' : '#38bdf8';
    ctx.lineWidth = 1.5;
    ctx.fillRect(bmX, cy - bmH * 0.5, bmL, bmH);
    ctx.strokeRect(bmX, cy - bmH * 0.5, bmL, bmH);
    ctx.fillStyle = isLight ? '#0284c7' : '#38bdf8';
    ctx.fillRect(bmX, cy - bmH * 0.5, bmL, 5);
    ctx.fillRect(bmX, cy + bmH * 0.5 - 5, bmL, 5);

    const drawBoltDot = (x, y) => {
      ctx.fillStyle = '#dc2626';
      ctx.strokeStyle = '#ffffff';
      ctx.lineWidth = 1.1;
      ctx.beginPath(); ctx.arc(x, y, 3.6, 0, Math.PI * 2); ctx.fill(); ctx.stroke();
    };

    ctx.font = 'bold 10.5px monospace';
    if (st === 'BOLT_SEAT' || st === 'BOLT_STIFF_SEAT') {
      const sW = st === 'BOLT_SEAT' ? 48 : 66;
      const sH = st === 'BOLT_SEAT' ? 38 : 44;
      ctx.fillStyle = isLight ? '#d97706' : '#fbbf24';
      ctx.fillRect(supX, cy + bmH * 0.5, sW, 7);
      if (st === 'BOLT_SEAT') {
        ctx.fillRect(supX, cy + bmH * 0.5, 8, sH);
      } else {
        ctx.beginPath();
        ctx.moveTo(supX, cy + bmH * 0.5 + 7); ctx.lineTo(supX + sW, cy + bmH * 0.5 + 7);
        ctx.lineTo(supX + sW * 0.25, cy + bmH * 0.5 + 7 + sH); ctx.lineTo(supX, cy + bmH * 0.5 + 7 + sH);
        ctx.closePath(); ctx.fill();
      }
      ctx.fillStyle = isLight ? '#059669' : '#34d399';
      ctx.fillRect(supX, cy - bmH * 0.5 - 16, 5, 16);
      ctx.fillRect(supX, cy - bmH * 0.5 - 5, 22, 5);
      drawBoltDot(supX + 26, cy + bmH * 0.5 + 3);
      ctx.fillStyle = isLight ? '#0f172a' : '#e2e8f0';
      ctx.fillText(st === 'BOLT_SEAT' ? `Seat L${_spec.leg_mm}×${_spec.t_a_mm} (${_spec.variant})` : `Stiff Seat PL${_spec.w_seat_mm}×${_spec.bs_mm}×${_spec.tp_mm}`, supX + 8, 20);
      ctx.fillText(`Bolts: ${_spec.bolt_name || _spec.web_bolt_name || 'M20'} (${_spec.bolt_grade}) | Top: ${_spec.top_angle}`, supX + 8, h - 9);
    } else if (st === 'BOLT_ENDPLATE') {
      const pH = Math.max(34, Math.min(bmH - 6, (_spec.L_mm || 180) * 0.25));
      ctx.fillStyle = isLight ? '#d97706' : '#fbbf24';
      ctx.fillRect(supX, cy - pH * 0.5, 8, pH);
      const nr = Math.max(2, Math.min(6, parseInt(_spec.n_rows || 3, 10)));
      for (let i = 0; i < nr; i++) {
        const y = (cy - pH * 0.5 + 8) + i * ((pH - 16) / Math.max(1, nr - 1));
        ctx.fillStyle = '#dc2626';
        ctx.fillRect(supX - 7, y - 2, 18, 4);
      }
      ctx.fillStyle = isLight ? '#0f172a' : '#e2e8f0';
      ctx.fillText(`EndPL ${_spec.L_mm}×${_spec.b_ep_mm}×${_spec.tp_mm} (g=${_spec.g_mm})`, supX + 8, 20);
      ctx.fillText(`${nr * 2}×${_spec.bolt_name} (${_spec.bolt_grade}) | Web Weld: aw=${_spec.aw_web_mm}mm`, supX + 8, h - 9);
    } else if (st === 'BOLT_DBL_PLATE') {
      const pH = Math.max(36, Math.min(bmH - 8, (_spec.h_mm || 180) * 0.25));
      // سخت‌کننده چپ + دو ورق اتصال
      ctx.fillStyle = isLight ? '#059669' : '#34d399';
      ctx.fillRect(supX, cy - bmH * 0.5, 22, bmH);
      ctx.fillStyle = isLight ? '#d97706' : '#fbbf24';
      ctx.fillRect(supX + 6, cy - pH * 0.5, 58, pH);
      const nr = Math.max(2, Math.min(6, parseInt(_spec.n_bolts_per_col || 3, 10)));
      for (let i = 0; i < nr; i++) {
        const y = (cy - pH * 0.5 + 8) + i * ((pH - 16) / Math.max(1, nr - 1));
        drawBoltDot(supX + 16, y);
        drawBoltDot(supX + 52, y);
      }
      ctx.fillStyle = isLight ? '#0f172a' : '#e2e8f0';
      ctx.fillText(`2×PL ${_spec.h_mm}×${_spec.b_mm}×${_spec.t_mm} + Stiff t=${_spec.t_stiff_mm}`, supX + 8, 20);
      ctx.fillText(`Bolts: ${nr * 2}×${_spec.bolt_name} (F2=${_spec.F2_mm}, F4=${_spec.F4_mm})`, supX + 8, h - 9);
    } else {
      const pH = Math.max(34, Math.min(bmH - 8, (_spec.L_mm || 180) * 0.25));
      const pW = Math.max(34, Math.min(62, (_spec.b_pl_mm || _spec.leg_mm || _spec.stem_len_mm || 95) * 0.44));
      ctx.fillStyle = isLight ? '#d97706' : '#fbbf24';
      ctx.fillRect(supX, cy - pH * 0.5, pW, pH);
      const nr = Math.max(2, Math.min(6, parseInt(_spec.n_rows || 3, 10)));
      const nc = Math.max(1, Math.min(2, parseInt(_spec.n_cols || _spec.n_cols_a || 1, 10)));
      for (let i = 0; i < nr; i++) {
        const y = (cy - pH * 0.5 + 8) + i * ((pH - 16) / Math.max(1, nr - 1));
        for (let j = 0; j < nc; j++) {
          const x = supX + pW - 10 - (nc - 1 - j) * 14;
          drawBoltDot(x, y);
        }
      }
      ctx.fillStyle = isLight ? '#0f172a' : '#e2e8f0';
      ctx.fillText(`${st}: L=${_spec.L_mm}mm | ${nr * nc}×${_spec.bolt_name} (${_spec.bolt_grade})`, supX + 8, 20);
      ctx.fillText(`s=${_spec.s_mm}mm | a=${_spec.a_mm}mm | Behavior=${_spec.bolt_behavior}`, supX + 8, h - 9);
    }

    ctx.restore();
  }

  async function seedFromAutoDesign() {
    if (!_type) return;
    const r = await _call('ct_seed_from_auto_design', [_type.type_id], `در حال اجرای طراح اصلی مفصلی پیچی روی ${_type.type_id}...`);
    if (!r) return;
    _toast(`📥 ابعاد و پیچ‌های تیپ «${_type.type_id}» مستقیماً از design/simple_bolted.py بارگذاری شد.`);
    if (window.CustomTypesUI) await CustomTypesUI.reloadPlan(false);
  }

  async function saveSpec() {
    if (!_type || !_spec) return;
    onFieldEdit();
    const payload = {
      category: 'SIMPLE_BOLTED',
      type_id: _type.type_id,
      old_type_id: _type.type_id,
      sub_type: _spec.sub_type,
      mode: _type.mode,
      color: _type.color,
      notes: _type.notes || '',
      spec: _spec,
    };
    const r = await _call('ct_save_type', [payload], 'در حال ذخیره جزئیات اتصال مفصلی پیچی...');
    if (!r) return;
    _toast(`✔ مشخصات تیپ مفصلی پیچی «${r.type_id}» (${_spec.sub_type}) ذخیره شد.`);
    if (window.CustomTypesUI) await CustomTypesUI.reloadPlan(false);
  }

  async function runBatchCheck() {
    if (!_type || !_spec) return;
    onFieldEdit();
    const r = await _call('ct_check_simple_bolted_type', [_type.type_id, _spec], `در حال کنترل انتهاهای تیپ ${_type.type_id} با هسته simple_bolted.py...`);
    if (!r) return;
    const box = $('ctsbCheckResultBox');
    if (box) {
      const a = r.audit || {};
      const ok = Boolean(a.is_ok);
      box.style.display = 'block';
      box.innerHTML = `
        <div style="padding:7px 9px;border-radius:7px;border:1px solid ${ok ? '#16a34a' : '#dc2626'};background:${ok ? 'rgba(22,163,74,0.10)' : 'rgba(220,38,38,0.10)'};margin-bottom:6px;font-size:11.5px;">
          <strong style="color:${ok ? '#16a34a' : '#dc2626'};">${ok ? '✔ همه انتهاهای تیپ قبول شدند (OK)' : '✖ نیاز به اصلاح روی برخی انتهاها (NG)'}</strong>
          — قبول: <b>${a.ok_count}/${a.checked_count}</b> | Max D/C = <b class="ltr">${a.max_dcr}</b> | بحرانی: <b class="ltr">${a.governing_label}</b>
        </div>
        <div style="max-height:145px;overflow:auto;border:1px solid var(--border);border-radius:6px;margin-bottom:6px;">
          <table style="width:100%;font-size:10.5px;border-collapse:collapse;">
            <thead><tr><th>تیر (انتها)</th><th>تکیه‌گاه</th><th>Vu(kN)</th><th>D/C</th><th>وضعیت</th><th>حاکم</th></tr></thead>
            <tbody>
              ${(r.member_results || []).map((m) => `<tr>
                <td class="ltr">${m.beam_label}(${m.end_tag}) <span style="color:var(--muted);">${m.story}</span></td>
                <td class="ltr">${m.support_kind}</td>
                <td class="ltr">${m.ru_kN}</td>
                <td class="ltr"><strong>${m.max_dcr}</strong></td>
                <td><span class="pill ${m.is_ok ? 'ok' : 'bad'}">${m.is_ok ? 'OK' : 'NG'}</span></td>
                <td style="font-size:10px;">${m.governing}</td>
              </tr>`).join('')}
            </tbody>
          </table>
        </div>
        <details>
          <summary style="cursor:pointer;font-size:11px;font-weight:700;color:var(--accent);">جزئیات کنترل‌های انتهای بحرانی (${(r.governing_checks || []).length} کنترل)</summary>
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
    _toast(`${r.audit.is_ok ? '✔' : '⚠'} کنترل تیپ مفصلی پیچی «${_type.type_id}»: ${r.audit.ok_count}/${r.audit.checked_count} قبول | Max D/C = ${r.audit.max_dcr}`, r.audit.is_ok ? 'ok' : 'warn');
  }

  async function applyAllToProject() {
    if (_type && _spec) await saveSpec();
    const r = await _call('ct_apply_simple_bolted_to_project', [], 'در حال تزریق تیپ‌های دستی مفصلی پیچی به پروژه (DXF و Tekla)...');
    if (!r) return;
    _toast(`🚀 ${r.applied_custom_types.length} تیپ دستی مفصلی پیچی (${r.custom_ends_count} انتها) روی پروژه اعمال شد! خروجی DXF و Tekla آماده است.`);
  }

  if (window.CustomTypesUI && typeof window.CustomTypesUI.registerSpecRenderer === 'function') {
    window.CustomTypesUI.registerSpecRenderer('SIMPLE_BOLTED', render);
  }

  return { render, onFieldEdit, drawPreview, setPreviewMode, seedFromAutoDesign, saveSpec, runBatchCheck, applyAllToProject };
})();
