/* ui_web/assets/custom_rigid_editor.js — فاز ۷-۳: ادیتور دقیق اتصالات صلب (WFP / BFP / RBS / TREE_SPLICE) */
window.CustomRigidEditor = (() => {
  const $ = (id) => document.getElementById(id);

  let _type = null;
  let _planData = null;
  let _spec = null;
  let _beamInfo = { d_mm: 360, bf_mm: 170, tf_mm: 12.7, tw_mm: 8.0, section: '' };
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
        _toast('✖ ' + ((res && res.error) || 'خطا در عملیات اتصال صلب دستی'), 'err');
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
    const sec = (b && b.section) ? String(b.section) : 'IPE360';
    if (b && Number(b.d_mm) > 50 && Number(b.tf_mm) > 1 && Number(b.tw_mm) > 1) {
      return {
        d_mm: Number(b.d_mm),
        bf_mm: Number(b.bf_mm) || Math.round(Number(b.d_mm) * 0.47),
        tf_mm: Number(b.tf_mm),
        tw_mm: Number(b.tw_mm),
        section: sec,
      };
    }
    return { d_mm: 360, bf_mm: 170, tf_mm: 12.7, tw_mm: 8.0, section: sec };
  }

  function _r5(v, lo = 0) { return Math.max(lo, Math.round(v / 5) * 5); }

  function _defaultSpec(subType, bm) {
    const st = String(subType || 'WFP').toUpperCase();
    const d = bm.d_mm, bf = bm.bf_mm, tf = bm.tf_mm, tw = bm.tw_mm;
    const hw = Math.max(100, _r5(d - 2 * tf - 50, 100));
    const base = {
      sub_type: st, ductility: st === 'WFP' ? 'IMF' : 'SMF',
      plate_steel: 'ST37', electrode: 'E70', bolt_grade: '10.9',
      capacity_design: true, direct_Mu_kNm: 220, direct_Vu_kN: 140,
    };
    if (st === 'WFP') {
      const b1 = Math.max(60, _r5(bf - 30, 60)), b2 = _r5(1.33 * bf, b1 + 20), b3 = _r5(bf + 40, bf + 20);
      const lp = _r5(((b2 - b1) * 0.5) / Math.tan(Math.PI / 6) + 25, 45);
      const L = Math.max(240, _r5(Math.max(lp + 200, 0.9 * d), 240));
      const aw = Math.max(6, Math.min(14, Math.floor(tf - 1)));
      return {
        ...base, t_top_mm: _r5(tf + 4, 12), b1_mm: b1, b2_mm: b2, L_top_mm: L, lp_mm: lp, aw_top_mm: aw, lw_top_mm: L - lp, weld_top_to_col: 'CJP',
        t_bot_mm: _r5(tf + 4, 12), b3_mm: b3, L_bot_mm: L, x_gap_bot_mm: 20, aw_bot_mm: aw, lw_bot_mm: L - 20, weld_bot_to_col: 'CJP',
        web_leg_mm: 80, web_t_mm: 8, web_L_mm: _r5(0.65 * d, 120), web_awa_mm: 6, web_awb_mm: 6,
      };
    }
    if (st === 'BFP') {
      return {
        ...base, t_plate_mm: _r5(tf + 6, 15), b_top_beam_mm: bf, b_top_col_mm: bf, b_bot_mm: bf,
        L_plate_mm: 360, bolt_type: 'M24', bolt_rows: 4, s_rows_mm: 75, gage_cols_mm: _r5(Math.max(tw + 70, 0.55 * bf), 75), le_long_mm: 45,
        plate_weld_to_col: 'CJP',
        web_h_mm: hw, web_b_mm: 120, web_t_mm: 10, web_bolt_type: 'M20', web_bolt_rows: 3, web_bolt_cols: 1, web_s_mm: 65, web_le_mm: 35, web_aw_mm: 8,
      };
    }
    if (st === 'RBS') {
      return {
        ...base, a_mm: _r5(0.60 * bf, 50), b_mm: _r5(0.75 * d, 120), c_mm: _r5(0.20 * bf, 15),
        flange_weld_to_col: 'CJP', wah_h_mm: 25, wah_l_mm: 50,
        web_mode: 'BOLTED_1COL', web_h_mm: hw, web_b_mm: 115, web_t_mm: 10, web_bolt_type: 'M20', web_bolt_rows: 3, web_bolt_cols: 1, web_s_mm: 65, web_le_mm: 35, web_aw_mm: 8,
      };
    }
    return {
      ...base, stub_length_mm: Math.max(600, _r5(d + 400, 600)),
      tp_top_mm: _r5(tf + 2, 12), width_top_mm: bf, tp_bottom_mm: _r5(tf, 10), width_bottom_each_mm: _r5(0.5 * (bf - tw - 24), 35),
      bolt_type: 'M22', rows_per_side: 4, s_bolt_mm: 70, le_bolt_mm: 40,
      web_splice_t_mm: 10, web_splice_h_mm: hw, web_bolt_type: 'M20', web_bolt_rows: 3, web_bolt_cols: 2, web_s_mm: 65, web_le_mm: 35,
      col_tab_t_mm: 10, col_tab_aw_mm: 8,
    };
  }

  function _fld(k, lbl, val, w = 58, step = 'any') {
    return `<div class="field"><label>${lbl}:</label><input type="number" data-rkey="${k}" value="${val}" step="${step}" class="ltr" style="width:${w}px;" oninput="CustomRigidEditor.onFieldEdit()"/></div>`;
  }
  function _sel(k, lbl, opts, cur, w = 86) {
    return `<div class="field"><label>${lbl}:</label><select data-rkey="${k}" style="width:${w}px;" onchange="CustomRigidEditor.onFieldEdit()">${opts.map(([v, t]) => `<option value="${v}" ${String(v) === String(cur) ? 'selected' : ''}>${t}</option>`).join('')}</select></div>`;
  }

  function render(slot, t, planData) {
    _type = t;
    _planData = planData;
    _beamInfo = _inferBeam(t, planData);
    const st = String(t.sub_type || 'WFP').toUpperCase();
    const def = _defaultSpec(st, _beamInfo);
    const sp = (t.spec && t.spec.sub_type === st) ? { ...def, ...t.spec } : def;
    sp.sub_type = st;
    _spec = sp;

    const aud = t.audit_summary || {};
    const audBadge = aud.checked_count
      ? `<span class="pill ${aud.is_ok ? 'ok' : 'bad'}">${aud.is_ok ? '✔ OK' : '✖ NG'} | Max D/C=${aud.max_dcr} (${aud.ok_count}/${aud.checked_count})</span>`
      : '<span class="pill info">هنوز کنترل نشده</span>';

    const bolts = [['M16', 'M16'], ['M20', 'M20'], ['M22', 'M22'], ['M24', 'M24'], ['M27', 'M27'], ['M30', 'M30']];
    let bodyHtml = '';

    if (st === 'WFP') {
      bodyHtml = `
        <div class="ctrg-sec">ورق بال بالا (Plate A — ذوزنقه پخ ۳۰° در بر ستون):</div>
        <div class="ctrg-grid">
          ${_fld('t_top_mm', 't بالا', sp.t_top_mm, 54, 2)}
          ${_fld('b1_mm', 'b1 تیر', sp.b1_mm, 54, 5)}
          ${_fld('b2_mm', 'b2 ستون', sp.b2_mm, 54, 5)}
          ${_fld('L_top_mm', 'L کل', sp.L_top_mm, 58, 10)}
          ${_fld('lp_mm', 'lp پخ', sp.lp_mm, 54, 5)}
          ${_fld('aw_top_mm', 'aw جوش', sp.aw_top_mm, 50, 1)}
          ${_fld('lw_top_mm', 'Lw هر خط', sp.lw_top_mm, 58, 5)}
        </div>
        <div class="ctrg-sec">ورق بال پایین (Plate B):</div>
        <div class="ctrg-grid">
          ${_fld('t_bot_mm', 't پایین', sp.t_bot_mm, 54, 2)}
          ${_fld('b3_mm', 'b3 عرض', sp.b3_mm, 54, 5)}
          ${_fld('L_bot_mm', 'L کل', sp.L_bot_mm, 58, 10)}
          ${_fld('x_gap_bot_mm', 'گپ ستون', sp.x_gap_bot_mm, 50, 5)}
          ${_fld('aw_bot_mm', 'aw جوش', sp.aw_bot_mm, 50, 1)}
          ${_fld('lw_bot_mm', 'Lw هر خط', sp.lw_bot_mm, 58, 5)}
        </div>
        <div class="ctrg-sec">نبشی دوبل جان (2L) + جوش هر راستا:</div>
        <div class="ctrg-grid">
          ${_fld('web_leg_mm', 'ساق L', sp.web_leg_mm, 54, 10)}
          ${_fld('web_t_mm', 't نبشی', sp.web_t_mm, 50, 1)}
          ${_fld('web_L_mm', 'طول L', sp.web_L_mm, 56, 10)}
          ${_fld('web_awa_mm', 'awA تیر', sp.web_awa_mm, 50, 1)}
          ${_fld('web_awb_mm', 'awB ستون', sp.web_awb_mm, 50, 1)}
        </div>`;
    } else if (st === 'BFP') {
      bodyHtml = `
        <div class="ctrg-sec">ورق و پیچ‌های بال (BFP):</div>
        <div class="ctrg-grid">
          ${_fld('t_plate_mm', 't ورق', sp.t_plate_mm, 54, 2)}
          ${_fld('b_top_beam_mm', 'عرض b', sp.b_top_beam_mm, 56, 5)}
          ${_fld('L_plate_mm', 'طول L', sp.L_plate_mm, 58, 10)}
          ${_sel('bolt_type', 'پیچ بال', bolts, sp.bolt_type, 68)}
          ${_fld('bolt_rows', 'ردیف(×2)', sp.bolt_rows, 48, 1)}
          ${_fld('s_rows_mm', 'گام s', sp.s_rows_mm, 52, 5)}
          ${_fld('gage_cols_mm', 'گیج g', sp.gage_cols_mm, 52, 5)}
          ${_fld('le_long_mm', 'لبه le', sp.le_long_mm, 50, 5)}
        </div>
        <div class="ctrg-sec">ورق تکی جان + جوش به ستون:</div>
        <div class="ctrg-grid">
          ${_fld('web_h_mm', 'ارتفاع h', sp.web_h_mm, 56, 10)}
          ${_fld('web_b_mm', 'عرض b', sp.web_b_mm, 54, 5)}
          ${_fld('web_t_mm', 't ورق', sp.web_t_mm, 50, 2)}
          ${_sel('web_bolt_type', 'پیچ جان', bolts, sp.web_bolt_type, 68)}
          ${_fld('web_bolt_rows', 'ردیف', sp.web_bolt_rows, 46, 1)}
          ${_fld('web_bolt_cols', 'ستون', sp.web_bolt_cols, 46, 1)}
          ${_fld('web_aw_mm', 'aw ستون', sp.web_aw_mm, 50, 1)}
        </div>`;
    } else if (st === 'RBS') {
      bodyHtml = `
        <div class="ctrg-sec">ابعاد برش کاهشی بال (RBS) و سوراخ دسترسی:</div>
        <div class="ctrg-grid">
          ${_fld('a_mm', 'فاصله a', sp.a_mm, 56, 5)}
          ${_fld('b_mm', 'طول b', sp.b_mm, 56, 5)}
          ${_fld('c_mm', 'عمق c', sp.c_mm, 54, 2)}
          ${_fld('wah_h_mm', 'h سوراخ', sp.wah_h_mm, 52, 5)}
          ${_fld('wah_l_mm', 'L سوراخ', sp.wah_l_mm, 52, 5)}
        </div>
        <div class="ctrg-sec">اتصال جان به ستون:</div>
        <div class="ctrg-grid">
          ${_sel('web_mode', 'نوع جان', [['BOLTED_1COL', 'پیچی ۱ستون'], ['BOLTED_2COL', 'پیچی ۲ستون'], ['CJP_WELDED_WEB', 'جوشی CJP']], sp.web_mode, 92)}
          ${_fld('web_h_mm', 'h ورق', sp.web_h_mm, 54, 10)}
          ${_fld('web_t_mm', 't ورق', sp.web_t_mm, 50, 2)}
          ${_sel('web_bolt_type', 'پیچ جان', bolts, sp.web_bolt_type, 68)}
          ${_fld('web_bolt_rows', 'ردیف', sp.web_bolt_rows, 46, 1)}
          ${_fld('web_aw_mm', 'aw ستون', sp.web_aw_mm, 50, 1)}
        </div>`;
    } else {
      bodyHtml = `
        <div class="ctrg-sec">دستک و ورق‌های وصله بال (درختی):</div>
        <div class="ctrg-grid">
          ${_fld('stub_length_mm', 'طول دستک', sp.stub_length_mm, 62, 50)}
          ${_fld('tp_top_mm', 't بیرونی', sp.tp_top_mm, 52, 2)}
          ${_fld('width_top_mm', 'w بیرونی', sp.width_top_mm, 56, 5)}
          ${_fld('tp_bottom_mm', 't داخلی', sp.tp_bottom_mm, 52, 2)}
          ${_fld('width_bottom_each_mm', 'w داخلی', sp.width_bottom_each_mm, 54, 5)}
          ${_sel('bolt_type', 'پیچ بال', bolts, sp.bolt_type, 68)}
          ${_fld('rows_per_side', 'ردیف/سمت', sp.rows_per_side, 48, 1)}
          ${_fld('s_bolt_mm', 'گام s', sp.s_bolt_mm, 52, 5)}
          ${_fld('le_bolt_mm', 'لبه le', sp.le_bolt_mm, 50, 5)}
        </div>
        <div class="ctrg-sec">وصله جان (دوطرفه) و ورق دستک به ستون:</div>
        <div class="ctrg-grid">
          ${_fld('web_splice_h_mm', 'h وصله', sp.web_splice_h_mm, 56, 10)}
          ${_fld('web_splice_t_mm', 't وصله', sp.web_splice_t_mm, 50, 2)}
          ${_sel('web_bolt_type', 'پیچ جان', bolts, sp.web_bolt_type, 68)}
          ${_fld('web_bolt_rows', 'ردیف', sp.web_bolt_rows, 46, 1)}
          ${_fld('web_bolt_cols', 'ستون/سمت', sp.web_bolt_cols, 46, 1)}
          ${_fld('col_tab_t_mm', 't ورق ستون', sp.col_tab_t_mm, 50, 2)}
          ${_fld('col_tab_aw_mm', 'aw ستون', sp.col_tab_aw_mm, 50, 1)}
        </div>`;
    }

    slot.innerHTML = `
      <div class="ctrg-root">
        <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:6px;margin-bottom:7px;">
          <div>
            <strong style="font-size:12.5px;color:var(--accent);">🔩 ادیتور اتصال صلب (${st}) — <span class="ltr">${t.type_id}</span></strong>
            <span style="font-size:11px;color:var(--muted);margin-right:6px;">(${_beamInfo.section})</span>
          </div>
          ${audBadge}
        </div>

        <div class="ctrg-grid" style="margin-bottom:6px;">
          ${_sel('ductility', 'قاب', [['SMF', 'SMF'], ['IMF', 'IMF'], ['OMF', 'OMF']], sp.ductility, 66)}
          ${_sel('plate_steel', 'ورق', [['ST37', 'ST37'], ['ST52', 'ST52']], sp.plate_steel, 68)}
          ${_sel('electrode', 'جوش', [['E70', 'E70'], ['E60', 'E60'], ['E80', 'E80']], sp.electrode, 64)}
          ${_sel('bolt_grade', 'پیچ', [['10.9', '10.9'], ['8.8', '8.8'], ['A490', 'A490'], ['A325', 'A325']], sp.bolt_grade, 68)}
          <label class="chk" style="grid-column:span 2;font-size:11px;font-weight:700;color:var(--accent);">
            <input type="checkbox" id="ctrgCapDesign" ${sp.capacity_design ? 'checked' : ''} onchange="CustomRigidEditor.onFieldEdit()"/> طراحی ظرفیتی لرزه‌ای (Mpr تیر)
          </label>
          <div id="ctrgDirectRow" style="grid-column:span 3;display:${sp.capacity_design ? 'none' : 'flex'};gap:8px;flex-wrap:wrap;">
            ${_fld('direct_Mu_kNm', 'Mu دستی(kN·m)', sp.direct_Mu_kNm, 64, 10)}
            ${_fld('direct_Vu_kN', 'Vu دستی(kN)', sp.direct_Vu_kN, 60, 10)}
          </div>
        </div>

        <!-- پیش‌نمایش زنده 2D + سوییچ 3D تعاملی اتصال صلب (فاز ۹-۲) -->
        <div class="ctbp-preview-wrap" style="margin-bottom:8px;">
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:5px;">
            <div style="display:flex;gap:4px;">
              <button class="btn btn-sm ${_previewMode === '2d' ? 'btn-primary' : 'btn-outline'}" id="ctrgBtn2D" onclick="CustomRigidEditor.setPreviewMode('2d')">📐 2D شماتیک</button>
              <button class="btn btn-sm ${_previewMode === '3d' ? 'btn-primary' : 'btn-outline'}" id="ctrgBtn3D" onclick="CustomRigidEditor.setPreviewMode('3d')">🧊 3D تعاملی</button>
            </div>
            <span style="font-size:10.5px;color:var(--muted);" class="ltr">${st} · ${_beamInfo.section || 'IPE360'}</span>
          </div>
          <canvas id="ctrgCanvas" width="380" height="175" style="width:100%;height:170px;display:${_previewMode === '2d' ? 'block' : 'none'};border-radius:6px;border:1px solid var(--border);"></canvas>
          <div id="ctrg3DHost" class="svg-box" style="display:${_previewMode === '3d' ? 'block' : 'none'};height:230px;min-height:215px;"></div>
        </div>

        ${bodyHtml}

        <div style="display:grid;grid-template-columns:1fr 1fr;gap:6px;margin-top:10px;">
          <button class="btn btn-sm btn-outline" style="grid-column:span 2;" onclick="CustomRigidEditor.seedFromAutoDesign()">📥 بارگذاری ابعاد از طراح اصلی (design/wfp|bfp|rbs|tree_splice.py)</button>
          <button class="btn btn-sm btn-primary" onclick="CustomRigidEditor.saveSpec()">💾 ذخیره جزئیات تیپ</button>
          <button class="btn btn-sm btn-warn" onclick="CustomRigidEditor.runBatchCheck()">🔍 کنترل کل تیرهای تیپ با ETABS</button>
          <button class="btn btn-sm btn-success" style="grid-column:span 2;" onclick="CustomRigidEditor.applyAllToProject()">🚀 اعمال کل تیپ‌های دستی صلب روی پروژه (DXF و Tekla)</button>
        </div>

        <div id="ctrgCheckResultBox" style="display:none;margin-top:8px;"></div>
      </div>`;

    drawPreview();
  }

  function onFieldEdit() {
    if (!_spec) return;
    const capEl = $('ctrgCapDesign');
    if (capEl) {
      _spec.capacity_design = Boolean(capEl.checked);
      if ($('ctrgDirectRow')) $('ctrgDirectRow').style.display = _spec.capacity_design ? 'none' : 'flex';
    }
    document.querySelectorAll('.ctrg-root [data-rkey]').forEach((el) => {
      const k = el.getAttribute('data-rkey');
      if (!k) return;
      if (el.tagName === 'SELECT') {
        _spec[k] = el.value;
      } else {
        const v = parseFloat(el.value);
        if (Number.isFinite(v)) _spec[k] = v;
      }
    });
    drawPreview();
  }

  function _render3D() {
    if (!window.ThreeViewers || !$('ctrg3DHost') || !_spec || !_type) return;
    const sp = _spec;
    const ct = String(_type.sub_type || sp.sub_type || 'WFP').toUpperCase();
    const fl = {};
    const wb = {};
    const gm = {};
    if (ct === 'RBS') {
      gm.a_mm = Number(sp.a_mm || 100); gm.b_mm = Number(sp.b_mm || 260); gm.c_mm = Number(sp.c_mm || 35);
      wb.plate_height_mm = Number(sp.web_h_mm || 240); wb.plate_width_mm = Number(sp.web_b_mm || 115);
      wb.plate_thickness_mm = Number(sp.web_t_mm || 10); wb.bolt_type = sp.web_bolt_type || 'M20';
      wb.bolt_rows = Number(sp.web_bolt_rows || 3); wb.bolt_cols = Number(sp.web_bolt_cols || 1);
      wb.bolt_count = wb.bolt_rows * wb.bolt_cols;
    } else if (ct === 'BFP') {
      fl.plate_thickness_mm = Number(sp.t_plate_mm || 20); fl.plate_length_mm = Number(sp.L_plate_mm || 360);
      fl.b_top_beam_mm = Number(sp.b_top_beam_mm || _beamInfo.bf_mm); fl.bolt_type = sp.bolt_type || 'M24';
      fl.bolt_rows = Number(sp.bolt_rows || 4); fl.total_bolt_count = fl.bolt_rows * 2;
      fl.s_rows_mm = Number(sp.s_rows_mm || 75); fl.gage_cols_mm = Number(sp.gage_cols_mm || 95);
      wb.plate_height_mm = Number(sp.web_h_mm || 240); wb.plate_width_mm = Number(sp.web_b_mm || 120);
      wb.plate_thickness_mm = Number(sp.web_t_mm || 10); wb.bolt_type = sp.web_bolt_type || 'M20';
      wb.bolt_rows = Number(sp.web_bolt_rows || 3); wb.bolt_cols = Number(sp.web_bolt_cols || 1);
      wb.bolt_count = wb.bolt_rows * wb.bolt_cols;
    } else if (ct === 'TREE_SPLICE') {
      fl.stub_length_mm = Number(sp.stub_length_mm || 800); fl.stub_length_cm = fl.stub_length_mm / 10;
      fl.tp_top_mm = Number(sp.tp_top_mm || 16); fl.tp_bottom_mm = Number(sp.tp_bottom_mm || 12);
      fl.width_top_mm = Number(sp.width_top_mm || _beamInfo.bf_mm);
      fl.width_bottom_each_mm = Number(sp.width_bottom_each_mm || 60);
      const nr = Number(sp.rows_per_side || 4);
      fl.n_bolts_per_side = nr * 2; fl.bolt_type = sp.bolt_type || 'M22';
      fl.plate_total_length_mm = 2 * (2 * Number(sp.le_bolt_mm || 35) + Math.max(1, nr - 1) * Number(sp.s_bolt_mm || 65)) + 20;
      wb.splice_plate_thickness_mm = Number(sp.web_splice_t_mm || 10);
      wb.splice_plate_height_mm = Number(sp.web_splice_h_mm || 240);
      wb.bolt_rows = Number(sp.web_bolt_rows || 3); wb.bolt_cols = Number(sp.web_bolt_cols || 2);
    } else {
      fl.plate_top = { t_mm: Number(sp.t_top_mm || 16), b1_mm: Number(sp.b1_mm || 130), b2_mm: Number(sp.b2_mm || 210), L_final_mm: Number(sp.L_top_mm || 320), weld_aw_mm: Number(sp.aw_top_mm || 10) };
      fl.plate_bottom = { t_mm: Number(sp.t_bot_mm || 16), b3_mm: Number(sp.b3_mm || 210), L_final_mm: Number(sp.L_bot_mm || 320), weld_aw_mm: Number(sp.aw_bot_mm || 10) };
      wb.selected_profile = `2L${Number(sp.web_leg_mm || 80)}x${Number(sp.web_t_mm || 8)}`;
      wb.length_mm = Number(sp.web_L_mm || 220);
    }
    const grp = {
      type_id: _type.type_id,
      conn_type: ct,
      beam_section: _beamInfo.section || 'IPE360',
      beam_dims: { d_mm: _beamInfo.d_mm, bf_mm: _beamInfo.bf_mm, tf_mm: _beamInfo.tf_mm, tw_mm: _beamInfo.tw_mm },
      col_dims: { family: 'BOX', d_mm: Math.max(360, _beamInfo.bf_mm * 1.6), bf_mm: Math.max(360, _beamInfo.bf_mm * 1.6), tf_mm: 20, tw_mm: 20 },
      design: { conn_type: ct, ductility: sp.ductility || 'SMF', flange_connection: fl, web_connection: wb, geometry: gm },
    };
    ThreeViewers.showConnection('ctrg3DHost', grp);
  }

  function setPreviewMode(m) {
    _previewMode = (m === '3d') ? '3d' : '2d';
    if ($('ctrgCanvas')) $('ctrgCanvas').style.display = _previewMode === '2d' ? 'block' : 'none';
    if ($('ctrg3DHost')) $('ctrg3DHost').style.display = _previewMode === '3d' ? 'block' : 'none';
    if ($('ctrgBtn2D')) $('ctrgBtn2D').className = 'btn btn-sm ' + (_previewMode === '2d' ? 'btn-primary' : 'btn-outline');
    if ($('ctrgBtn3D')) $('ctrgBtn3D').className = 'btn btn-sm ' + (_previewMode === '3d' ? 'btn-primary' : 'btn-outline');
    if (_previewMode === '3d') setTimeout(_render3D, 15);
    else drawPreview();
  }

  function drawPreview() {
    if (_previewMode === '3d') { _render3D(); return; }
    const cv = $('ctrgCanvas');
    if (!cv || !_spec) return;
    const dpr = window.devicePixelRatio || 1;
    const r = cv.getBoundingClientRect();
    const w = Math.max(280, Math.round(r.width || 380));
    const h = Math.max(150, Math.round(r.height || 170));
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
    const colX = 52;
    const cy = h * 0.52;
    const bmH = 66;

    // ستون سمت چپ
    ctx.fillStyle = isLight ? '#cbd5e1' : '#334155';
    ctx.strokeStyle = isLight ? '#334155' : '#94a3b8';
    ctx.lineWidth = 1.6;
    ctx.fillRect(14, 12, colX - 14, h - 24);
    ctx.strokeRect(14, 12, colX - 14, h - 24);

    // تیر افقی
    const bmL = w - colX - 24;
    ctx.fillStyle = isLight ? 'rgba(2,132,199,0.10)' : 'rgba(56,189,248,0.12)';
    ctx.strokeStyle = isLight ? '#0284c7' : '#38bdf8';
    ctx.lineWidth = 1.5;
    ctx.fillRect(colX + 4, cy - bmH * 0.5, bmL, bmH);
    ctx.strokeRect(colX + 4, cy - bmH * 0.5, bmL, bmH);
    // خطوط بال بالا و پایین
    ctx.fillStyle = isLight ? '#0284c7' : '#38bdf8';
    ctx.fillRect(colX + 4, cy - bmH * 0.5, bmL, 5);
    ctx.fillRect(colX + 4, cy + bmH * 0.5 - 5, bmL, 5);

    ctx.font = 'bold 10.5px monospace';
    if (st === 'WFP') {
      const pL = Math.max(70, Math.min(bmL * 0.62, (_spec.L_top_mm || 300) * 0.36));
      const pLb = Math.max(70, Math.min(bmL * 0.62, (_spec.L_bot_mm || 300) * 0.36));
      // ورق بالا و پایین (زرد/نارنجی)
      ctx.fillStyle = isLight ? '#d97706' : '#fbbf24';
      ctx.fillRect(colX, cy - bmH * 0.5 - 8, pL, 8);
      ctx.fillRect(colX, cy + bmH * 0.5, pLb, 8);
      // جوش طولی قرمز روی طول Lw
      const lwPx = Math.min(pL - 12, Math.max(25, (_spec.lw_top_mm || 200) * 0.36));
      ctx.strokeStyle = '#ef4444';
      ctx.lineWidth = 2.6;
      ctx.beginPath();
      ctx.moveTo(colX + pL - lwPx, cy - bmH * 0.5 - 1); ctx.lineTo(colX + pL, cy - bmH * 0.5 - 1);
      ctx.moveTo(colX + 10, cy + bmH * 0.5 + 1); ctx.lineTo(colX + pLb, cy + bmH * 0.5 + 1);
      ctx.stroke();
      // نبشی جان
      ctx.fillStyle = isLight ? '#059669' : '#34d399';
      ctx.fillRect(colX, cy - 20, 26, 40);
      ctx.fillStyle = isLight ? '#0f172a' : '#e2e8f0';
      ctx.fillText(`Top: PL${_spec.t_top_mm}×${_spec.L_top_mm} (aw=${_spec.aw_top_mm}, Lw=${_spec.lw_top_mm})`, colX + 8, 22);
      ctx.fillText(`Bot: PL${_spec.t_bot_mm}×${_spec.L_bot_mm} | Web: 2L${_spec.web_leg_mm}×${_spec.web_t_mm} (aw=${_spec.web_awa_mm}/${_spec.web_awb_mm})`, colX + 8, h - 10);
    } else if (st === 'BFP') {
      const pL = Math.max(80, Math.min(bmL * 0.68, (_spec.L_plate_mm || 360) * 0.36));
      ctx.fillStyle = isLight ? '#d97706' : '#fbbf24';
      ctx.fillRect(colX, cy - bmH * 0.5 - 8, pL, 8);
      ctx.fillRect(colX, cy + bmH * 0.5, pL, 8);
      const nr = Math.max(2, Math.min(8, parseInt(_spec.bolt_rows || 4, 10)));
      ctx.fillStyle = '#dc2626';
      for (let i = 0; i < nr; i++) {
        const bx = colX + 18 + i * ((pL - 30) / Math.max(1, nr - 1));
        ctx.fillRect(bx - 2, cy - bmH * 0.5 - 12, 4, 18);
        ctx.fillRect(bx - 2, cy + bmH * 0.5 - 6, 4, 18);
      }
      ctx.fillStyle = isLight ? '#059669' : '#34d399';
      ctx.fillRect(colX, cy - 22, 34, 44);
      ctx.fillStyle = isLight ? '#0f172a' : '#e2e8f0';
      ctx.fillText(`BFP: PL${_spec.t_plate_mm}×${_spec.L_plate_mm} | ${nr * 2}×${_spec.bolt_type} (${_spec.bolt_grade})`, colX + 8, 22);
      ctx.fillText(`Web PL: ${_spec.web_h_mm}×${_spec.web_t_mm} | ${_spec.web_bolt_rows}×${_spec.web_bolt_cols} ${_spec.web_bolt_type}`, colX + 8, h - 10);
    } else if (st === 'RBS') {
      const aPx = Math.max(24, Math.min(75, (_spec.a_mm || 100) * 0.35));
      const bPx = Math.max(55, Math.min(130, (_spec.b_mm || 270) * 0.35));
      ctx.fillStyle = isLight ? '#ffffff' : '#0b1120';
      ctx.strokeStyle = '#ef4444';
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.ellipse(colX + aPx + bPx * 0.5, cy - bmH * 0.5, bPx * 0.5, 9, 0, 0, Math.PI);
      ctx.fill(); ctx.stroke();
      ctx.beginPath();
      ctx.ellipse(colX + aPx + bPx * 0.5, cy + bmH * 0.5, bPx * 0.5, 9, 0, Math.PI, Math.PI * 2);
      ctx.fill(); ctx.stroke();
      ctx.fillStyle = isLight ? '#059669' : '#34d399';
      ctx.fillRect(colX, cy - 20, 28, 40);
      ctx.fillStyle = isLight ? '#0f172a' : '#e2e8f0';
      ctx.fillText(`RBS: a=${_spec.a_mm}, b=${_spec.b_mm}, c=${_spec.c_mm} mm (CJP)`, colX + 8, 22);
      ctx.fillText(`Web: ${_spec.web_mode} | PL${_spec.web_t_mm} (${_spec.web_bolt_rows}×${_spec.web_bolt_type})`, colX + 8, h - 10);
    } else {
      const spX = colX + Math.max(85, Math.min(bmL * 0.52, (_spec.stub_length_mm || 750) * 0.16));
      ctx.strokeStyle = '#ef4444'; ctx.lineWidth = 2; ctx.setLineDash([4, 3]);
      ctx.beginPath(); ctx.moveTo(spX, cy - bmH * 0.68); ctx.lineTo(spX, cy + bmH * 0.68); ctx.stroke();
      ctx.setLineDash([]);
      ctx.fillStyle = isLight ? '#d97706' : '#fbbf24';
      ctx.fillRect(spX - 48, cy - bmH * 0.5 - 7, 96, 7);
      ctx.fillRect(spX - 48, cy + bmH * 0.5, 96, 7);
      ctx.fillStyle = isLight ? '#059669' : '#34d399';
      ctx.fillRect(spX - 28, cy - 20, 56, 40);
      ctx.fillStyle = isLight ? '#0f172a' : '#e2e8f0';
      ctx.fillText(`Tree Stub=${_spec.stub_length_mm}mm | Out PL${_spec.tp_top_mm} + 2×In PL${_spec.tp_bottom_mm}`, colX + 8, 22);
      ctx.fillText(`Bolts/side: ${(_spec.rows_per_side || 4) * 2}×${_spec.bolt_type} | Web PL${_spec.web_splice_t_mm}`, colX + 8, h - 10);
    }

    ctx.restore();
  }

  async function saveSpec() {
    if (!_type || !_spec) return;
    onFieldEdit();
    const payload = {
      category: 'RIGID_MOMENT',
      type_id: _type.type_id,
      old_type_id: _type.type_id,
      sub_type: _spec.sub_type,
      mode: _type.mode,
      color: _type.color,
      notes: _type.notes || '',
      spec: _spec,
    };
    const r = await _call('ct_save_type', [payload], 'در حال ذخیره جزئیات اتصال صلب...');
    if (!r) return;
    _toast(`✔ مشخصات تیپ صلب «${r.type_id}» (${_spec.sub_type}) ذخیره شد.`);
    if (window.CustomTypesUI) await CustomTypesUI.reloadPlan(false);
  }

  async function runBatchCheck() {
    if (!_type || !_spec) return;
    onFieldEdit();
    const r = await _call('ct_check_rigid_type', [_type.type_id, _spec], `در حال کنترل کل تیرهای تیپ ${_type.type_id} تحت ETABS...`);
    if (!r) return;
    const box = $('ctrgCheckResultBox');
    if (box) {
      const a = r.audit || {};
      const ok = Boolean(a.is_ok);
      box.style.display = 'block';
      box.innerHTML = `
        <div style="padding:7px 9px;border-radius:7px;border:1px solid ${ok ? '#16a34a' : '#dc2626'};background:${ok ? 'rgba(22,163,74,0.10)' : 'rgba(220,38,38,0.10)'};margin-bottom:6px;font-size:11.5px;">
          <strong style="color:${ok ? '#16a34a' : '#dc2626'};">${ok ? '✔ همه تیرهای تیپ قبول شدند (OK)' : '✖ نیاز به اصلاح روی برخی تیرها (NG)'}</strong>
          — قبول: <b>${a.ok_count}/${a.checked_count}</b> | Max D/C = <b class="ltr">${a.max_dcr}</b> | بحرانی: <b class="ltr">${a.governing_label}</b>
        </div>
        <div style="max-height:145px;overflow:auto;border:1px solid var(--border);border-radius:6px;margin-bottom:6px;">
          <table style="width:100%;font-size:10.5px;border-collapse:collapse;">
            <thead><tr><th>تیر</th><th>مقطع</th><th>L(m)</th><th>Mf/Vf</th><th>D/C</th><th>وضعیت</th><th>حاکم</th></tr></thead>
            <tbody>
              ${(r.member_results || []).map((m) => `<tr>
                <td class="ltr">${m.beam_label} (${m.story})</td>
                <td class="ltr">${m.section}</td>
                <td class="ltr">${m.L_real_m}</td>
                <td class="ltr">${m.Mf_kNm}/${m.Vf_kN}</td>
                <td class="ltr"><strong>${m.max_dcr}</strong></td>
                <td><span class="pill ${m.is_ok ? 'ok' : 'bad'}">${m.is_ok ? 'OK' : 'NG'}</span></td>
                <td style="font-size:10px;">${m.governing}</td>
              </tr>`).join('')}
            </tbody>
          </table>
        </div>
        <details>
          <summary style="cursor:pointer;font-size:11px;font-weight:700;color:var(--accent);">جزئیات کنترل‌های تیر بحرانی (${(r.governing_checks || []).length} کنترل)</summary>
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
    _toast(`${r.audit.is_ok ? '✔' : '⚠'} کنترل تیپ صلب «${_type.type_id}»: ${r.audit.ok_count}/${r.audit.checked_count} قبول | Max D/C = ${r.audit.max_dcr}`, r.audit.is_ok ? 'ok' : 'warn');
  }

  async function seedFromAutoDesign() {
    if (!_type) return;
    const r = await _call('ct_seed_from_auto_design', [_type.type_id], `در حال اجرای طراح اصلی روی تیر بحرانی ${_type.type_id}...`);
    if (!r) return;
    _toast(`📥 ابعاد تیپ «${_type.type_id}» مستقیماً از طراح اصلی بارگذاری شد؛ اکنون می‌توانید ویرایش یا کنترل کنید.`);
    if (window.CustomTypesUI) await CustomTypesUI.reloadPlan(false);
  }

  async function applyAllToProject() {
    if (_type && _spec) await saveSpec();
    const r = await _call('ct_apply_rigid_to_project', [], 'در حال تزریق تیپ‌های دستی اتصالات صلب به پروژه (DXF و Tekla)...');
    if (!r) return;
    _toast(`🚀 ${r.applied_custom_types.length} تیپ دستی اتصال صلب (${r.custom_beams_count} تیر) روی پروژه اعمال شد! خروجی DXF و Tekla هم‌اکنون با ابعاد شما تولید می‌شوند.`);
  }

  if (window.CustomTypesUI && typeof window.CustomTypesUI.registerSpecRenderer === 'function') {
    window.CustomTypesUI.registerSpecRenderer('RIGID_MOMENT', render);
  }

  return { render, onFieldEdit, drawPreview, setPreviewMode, saveSpec, seedFromAutoDesign, runBatchCheck, applyAllToProject };
})();
