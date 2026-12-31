/* ui_web/assets/custom_simple_welded_editor.js — فاز ۷-۴: ادیتور دقیق اتصالات مفصلی جوشی (2L / 1L / Tee / Skew Tee / Seat / Stiff Seat) */
window.CustomSimpleWeldedEditor = (() => {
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
        _toast('✖ ' + ((res && res.error) || 'خطا در عملیات اتصال مفصلی جوشی'), 'err');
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
    const st = String(subType || 'SIMPLE_2L').toUpperCase();
    const d = bm.d_mm, bf = bm.bf_mm, tf = bm.tf_mm;
    const L = Math.max(100, Math.min(d - 2 * tf - 35, _r5(0.68 * d, 100)));
    const base = {
      sub_type: st, steel_grade: 'ST37', electrode: 'E70', gap_mm: 12,
      apply_ends: 'PINNED_ONLY', demand_mode: 'ETABS', direct_Vu_kN: 90,
    };
    if (st === 'SIMPLE_2L') {
      const leg = d >= 220 ? 80 : 70;
      return { ...base, leg_mm: leg, t_mm: 8, L_mm: L, b_hor_mm: Math.max(45, leg - 12), awA_mm: 5, awB_mm: 6, return_c_mm: 12 };
    }
    if (st === 'SIMPLE_1L') {
      const leg = d >= 220 ? 80 : 70;
      return { ...base, leg_mm: leg, t_mm: 8, L_mm: L, b_hor_mm: Math.max(45, leg - 12), awA_mm: 5, awB_mm: 6, return_b_mm: 16 };
    }
    if (st === 'SIMPLE_TEE' || st === 'SIMPLE_SKEW_TEE') {
      return {
        ...base, bf_mm: 100, tf_mm: 10, ts_mm: 10, stem_len_mm: st === 'SIMPLE_SKEW_TEE' ? 110 : 90,
        L_mm: L, b_hor_mm: 65, awA_mm: 5, awB_mm: 6, return_c_mm: 12, aw_stem_flange_mm: 6,
        skew_angle_deg: st === 'SIMPLE_SKEW_TEE' ? 20 : 0,
      };
    }
    if (st === 'SIMPLE_SEAT') {
      return {
        ...base, leg_mm: 120, t_mm: 12, r1_mm: 13, L_seat_mm: _r5(bf + 50, 150),
        aw_col_mm: 6, return_c_mm: 12, top_angle: 'L60x6', aw_fix_mm: 5, fix_len_mm: 50,
      };
    }
    return {
      ...base, w_seat_mm: _r5(bf + 60, 180), bs_mm: 180, tp_mm: 15, n_stiffeners: 1,
      hs_mm: 250, ts_mm: 15, aw_col_mm: 6, top_angle: 'L60x6', aw_fix_mm: 6, fix_len_mm: 100,
    };
  }

  function _fld(k, lbl, val, w = 56, step = 'any') {
    return `<div class="field"><label>${lbl}:</label><input type="number" data-swkey="${k}" value="${val}" step="${step}" class="ltr" style="width:${w}px;" oninput="CustomSimpleWeldedEditor.onFieldEdit()"/></div>`;
  }
  function _sel(k, lbl, opts, cur, w = 88) {
    return `<div class="field"><label>${lbl}:</label><select data-swkey="${k}" style="width:${w}px;" onchange="CustomSimpleWeldedEditor.onFieldEdit()">${opts.map(([v, t]) => `<option value="${v}" ${String(v) === String(cur) ? 'selected' : ''}>${t}</option>`).join('')}</select></div>`;
  }

  function render(slot, t, planData) {
    _type = t;
    _planData = planData;
    _beamInfo = _inferBeam(t, planData);
    const st = String(t.sub_type || 'SIMPLE_2L').toUpperCase();
    const def = _defaultSpec(st, _beamInfo);
    const sp = (t.spec && t.spec.sub_type === st) ? { ...def, ...t.spec } : def;
    sp.sub_type = st;
    _spec = sp;

    const aud = t.audit_summary || {};
    const audBadge = aud.checked_count
      ? `<span class="pill ${aud.is_ok ? 'ok' : 'bad'}">${aud.is_ok ? '✔ OK' : '✖ NG'} | Max D/C=${aud.max_dcr} (${aud.ok_count}/${aud.checked_count})</span>`
      : '<span class="pill info">هنوز کنترل نشده</span>';

    let bodyHtml = '';
    if (st === 'SIMPLE_2L' || st === 'SIMPLE_1L') {
      const is2 = (st === 'SIMPLE_2L');
      bodyHtml = `
        <div class="ctrg-sec">ابعاد نبشی (${is2 ? 'دوبل 2L' : 'تک 1L'}) و جوش‌های سمت تیر (A) و تکیه‌گاه (B):</div>
        <div class="ctrg-grid">
          ${_fld('leg_mm', 'ساق L', sp.leg_mm, 54, 10)}
          ${_fld('t_mm', 'ضخامت t', sp.t_mm, 50, 1)}
          ${_fld('L_mm', 'طول L', sp.L_mm, 56, 10)}
          ${_fld('b_hor_mm', 'جوش افقی b', sp.b_hor_mm, 54, 5)}
          ${_fld('awA_mm', 'awA تیر', sp.awA_mm, 50, 1)}
          ${_fld('awB_mm', 'awB تکیه‌گاه', sp.awB_mm, 50, 1)}
          ${_fld(is2 ? 'return_c_mm' : 'return_b_mm', 'برگشت جوش', is2 ? sp.return_c_mm : sp.return_b_mm, 52, 2)}
        </div>`;
    } else if (st === 'SIMPLE_TEE' || st === 'SIMPLE_SKEW_TEE') {
      bodyHtml = `
        <div class="ctrg-sec">ابعاد سپری جان (Tee) و جوش هر راستا:</div>
        <div class="ctrg-grid">
          ${_fld('bf_mm', 'عرض بال bf', sp.bf_mm, 54, 5)}
          ${_fld('tf_mm', 'ضخامت tf', sp.tf_mm, 50, 2)}
          ${_fld('ts_mm', 'جان ts', sp.ts_mm, 50, 2)}
          ${_fld('stem_len_mm', 'طول جان', sp.stem_len_mm, 54, 5)}
          ${_fld('L_mm', 'طول L', sp.L_mm, 56, 10)}
          ${_fld('b_hor_mm', 'جوش افقی b', sp.b_hor_mm, 54, 5)}
          ${_fld('awA_mm', 'awA تیر', sp.awA_mm, 50, 1)}
          ${_fld('awB_mm', 'awB تکیه‌گاه', sp.awB_mm, 50, 1)}
          ${_fld('aw_stem_flange_mm', 'جوش جان-بال', sp.aw_stem_flange_mm, 50, 1)}
          ${st === 'SIMPLE_SKEW_TEE' ? _fld('skew_angle_deg', 'زاویه α°', sp.skew_angle_deg, 50, 5) : ''}
        </div>`;
    } else if (st === 'SIMPLE_SEAT') {
      bodyHtml = `
        <div class="ctrg-sec">نبشی نشیمن تقویت‌نشده + نبشی مهار بالا:</div>
        <div class="ctrg-grid">
          ${_fld('leg_mm', 'ساق نبشی', sp.leg_mm, 56, 10)}
          ${_fld('t_mm', 'ضخامت t', sp.t_mm, 50, 2)}
          ${_fld('L_seat_mm', 'عرض L_seat', sp.L_seat_mm, 56, 10)}
          ${_fld('aw_col_mm', 'aw ستون', sp.aw_col_mm, 50, 1)}
          ${_fld('return_c_mm', 'برگشت جوش', sp.return_c_mm, 50, 2)}
          ${_fld('aw_fix_mm', 'جوش مهار', sp.aw_fix_mm, 50, 1)}
          ${_sel('top_angle', 'نبشی بالا', [['L50x5', 'L50x5'], ['L60x6', 'L60x6'], ['L70x7', 'L70x7'], ['L80x8', 'L80x8']], sp.top_angle, 72)}
        </div>`;
    } else {
      bodyHtml = `
        <div class="ctrg-sec">ورق نشیمن و سخت‌کننده ذوزنقه‌ای (Stiffened Seat):</div>
        <div class="ctrg-grid">
          ${_fld('w_seat_mm', 'عرض w_seat', sp.w_seat_mm, 56, 10)}
          ${_fld('bs_mm', 'عمق bs', sp.bs_mm, 56, 10)}
          ${_fld('tp_mm', 'ضخامت tp', sp.tp_mm, 52, 2)}
          ${_sel('n_stiffeners', 'تعداد لچکی', [['1', '۱ سخت‌کننده'], ['2', '۲ سخت‌کننده']], sp.n_stiffeners, 86)}
          ${_fld('hs_mm', 'ارتفاع hs', sp.hs_mm, 56, 10)}
          ${_fld('ts_mm', 'ضخامت ts', sp.ts_mm, 52, 2)}
          ${_fld('aw_col_mm', 'aw ستون', sp.aw_col_mm, 50, 1)}
          ${_fld('aw_fix_mm', 'جوش مهار', sp.aw_fix_mm, 50, 1)}
          ${_sel('top_angle', 'نبشی بالا', [['L60x6', 'L60x6'], ['L70x7', 'L70x7'], ['L80x8', 'L80x8']], sp.top_angle, 72)}
        </div>`;
    }

    slot.innerHTML = `
      <div class="ctsw-root">
        <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:6px;margin-bottom:7px;">
          <div>
            <strong style="font-size:12.5px;color:var(--accent);">🔥 ادیتور اتصال مفصلی جوشی (${st}) — <span class="ltr">${t.type_id}</span></strong>
            <span style="font-size:11px;color:var(--muted);margin-right:6px;">(${_beamInfo.section})</span>
          </div>
          ${audBadge}
        </div>

        <div class="ctrg-grid" style="margin-bottom:6px;">
          ${_sel('steel_grade', 'فولاد', [['ST37', 'ST37'], ['ST52', 'ST52']], sp.steel_grade, 68)}
          ${_sel('electrode', 'الکترود', [['E70', 'E70'], ['E60', 'E60'], ['E80', 'E80']], sp.electrode, 64)}
          ${_fld('gap_mm', 'گپ (mm)', sp.gap_mm, 50, 1)}
          ${_sel('apply_ends', 'انتهای اعمال', [['PINNED_ONLY', 'انتهاهای مفصلی'], ['BOTH', 'هر دو سر I و J'], ['I', 'فقط سر I'], ['J', 'فقط سر J']], sp.apply_ends, 104)}
          ${_sel('demand_mode', 'منبع برش', [['ETABS', 'برش ETABS'], ['DIRECT', 'برش دستی Vu']], sp.demand_mode, 96)}
          <div id="ctswDirectWrap" style="display:${sp.demand_mode === 'DIRECT' ? 'block' : 'none'};">
            ${_fld('direct_Vu_kN', 'Vu (kN)', sp.direct_Vu_kN, 58, 10)}
          </div>
        </div>

        <div class="ctbp-preview-wrap" style="margin-bottom:8px;">
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:5px;">
            <div style="display:flex;gap:4px;">
              <button class="btn btn-sm ${_previewMode === '2d' ? 'btn-primary' : 'btn-outline'}" id="ctswBtn2D" onclick="CustomSimpleWeldedEditor.setPreviewMode('2d')">📐 2D شماتیک</button>
              <button class="btn btn-sm ${_previewMode === '3d' ? 'btn-primary' : 'btn-outline'}" id="ctswBtn3D" onclick="CustomSimpleWeldedEditor.setPreviewMode('3d')">🧊 3D تعاملی</button>
            </div>
            <span style="font-size:10.5px;color:var(--muted);" class="ltr">${st} · ${_beamInfo.section || 'IPE240'}</span>
          </div>
          <canvas id="ctswCanvas" width="380" height="165" style="width:100%;height:160px;display:${_previewMode === '2d' ? 'block' : 'none'};border-radius:6px;border:1px solid var(--border);"></canvas>
          <div id="ctsw3DHost" class="svg-box" style="display:${_previewMode === '3d' ? 'block' : 'none'};height:230px;min-height:215px;"></div>
        </div>

        ${bodyHtml}

        <div style="display:grid;grid-template-columns:1fr 1fr;gap:6px;margin-top:10px;">
          <button class="btn btn-sm btn-outline" style="grid-column:span 2;" onclick="CustomSimpleWeldedEditor.seedFromAutoDesign()">📥 بارگذاری ابعاد از طراح اصلی (design/simple_welded.py)</button>
          <button class="btn btn-sm btn-primary" onclick="CustomSimpleWeldedEditor.saveSpec()">💾 ذخیره جزئیات تیپ</button>
          <button class="btn btn-sm btn-warn" onclick="CustomSimpleWeldedEditor.runBatchCheck()">🔍 کنترل کل انتهاهای تیپ با ETABS</button>
          <button class="btn btn-sm btn-success" style="grid-column:span 2;" onclick="CustomSimpleWeldedEditor.applyAllToProject()">🚀 اعمال کل تیپ‌های دستی مفصلی جوشی روی پروژه (DXF و Tekla)</button>
        </div>

        <div id="ctswCheckResultBox" style="display:none;margin-top:8px;"></div>
      </div>`;

    drawPreview();
  }

  function onFieldEdit() {
    if (!_spec) return;
    document.querySelectorAll('.ctsw-root [data-swkey]').forEach((el) => {
      const k = el.getAttribute('data-swkey');
      if (!k) return;
      if (el.tagName === 'SELECT') {
        _spec[k] = (k === 'n_stiffeners') ? parseInt(el.value, 10) : el.value;
      } else {
        const v = parseFloat(el.value);
        if (Number.isFinite(v)) _spec[k] = v;
      }
    });
    if ($('ctswDirectWrap')) {
      $('ctswDirectWrap').style.display = (_spec.demand_mode === 'DIRECT') ? 'block' : 'none';
    }
    drawPreview();
  }

  function _render3D() {
    if (!window.Simple3D || !$('ctsw3DHost') || !_spec || !_type) return;
    const sp = _spec;
    const ct = String(_type.sub_type || sp.sub_type || 'SIMPLE_2L').toUpperCase();
    const grp = {
      type_id: _type.type_id,
      conn_type: ct,
      beam_section: _beamInfo.section || 'IPE240',
      support_kind: ct === 'SIMPLE_SKEW_TEE' ? 'BEAM_WEB' : 'COL_FLANGE',
      support_section: 'BOX350x15',
      is_coped_top: false,
      skew_bucket_deg: Number(sp.skew_angle_deg || 30),
      beam_dims: { d_mm: _beamInfo.d_mm, bf_mm: _beamInfo.bf_mm, tf_mm: _beamInfo.tf_mm, tw_mm: _beamInfo.tw_mm },
      design_result: { conn_type: ct, geometry: { ...sp } },
    };
    Simple3D.show('ctsw3DHost', grp, '');
  }

  function setPreviewMode(m) {
    _previewMode = (m === '3d') ? '3d' : '2d';
    if ($('ctswCanvas')) $('ctswCanvas').style.display = _previewMode === '2d' ? 'block' : 'none';
    if ($('ctsw3DHost')) $('ctsw3DHost').style.display = _previewMode === '3d' ? 'block' : 'none';
    if ($('ctswBtn2D')) $('ctswBtn2D').className = 'btn btn-sm ' + (_previewMode === '2d' ? 'btn-primary' : 'btn-outline');
    if ($('ctswBtn3D')) $('ctswBtn3D').className = 'btn btn-sm ' + (_previewMode === '3d' ? 'btn-primary' : 'btn-outline');
    if (_previewMode === '3d') setTimeout(_render3D, 15);
    else drawPreview();
  }

  function drawPreview() {
    if (_previewMode === '3d') { _render3D(); return; }
    const cv = $('ctswCanvas');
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
    const gapPx = Math.max(5, Math.min(12, (_spec.gap_mm || 12) * 0.5));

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

    ctx.font = 'bold 10.5px monospace';
    if (st === 'SIMPLE_2L' || st === 'SIMPLE_1L' || st === 'SIMPLE_TEE' || st === 'SIMPLE_SKEW_TEE') {
      const aH = Math.max(30, Math.min(bmH - 12, (_spec.L_mm || 160) * 0.25));
      const aW = Math.max(24, Math.min(54, ((_spec.leg_mm || _spec.stem_len_mm || 80)) * 0.42));
      ctx.fillStyle = isLight ? '#d97706' : '#fbbf24';
      ctx.fillRect(supX, cy - aH * 0.5, aW, aH);
      ctx.strokeStyle = isLight ? '#92400e' : '#fef3c7';
      ctx.strokeRect(supX, cy - aH * 0.5, aW, aH);
      // خطوط جوش قرمز A و B
      ctx.strokeStyle = '#ef4444';
      ctx.lineWidth = 2.5;
      ctx.beginPath();
      ctx.moveTo(supX + 1, cy - aH * 0.5); ctx.lineTo(supX + 1, cy + aH * 0.5); // Weld B
      ctx.moveTo(bmX + 2, cy - aH * 0.5); ctx.lineTo(supX + aW, cy - aH * 0.5); // Weld A top
      ctx.lineTo(supX + aW, cy + aH * 0.5); ctx.lineTo(bmX + 2, cy + aH * 0.5); // Weld A vert+bot
      ctx.stroke();
      ctx.fillStyle = isLight ? '#0f172a' : '#e2e8f0';
      const lblTop = (st === 'SIMPLE_TEE' || st === 'SIMPLE_SKEW_TEE')
        ? `Tee ${_spec.bf_mm}×${_spec.stem_len_mm} (L=${_spec.L_mm}, ts=${_spec.ts_mm})`
        : `${st === 'SIMPLE_2L' ? '2L' : '1L'}${_spec.leg_mm}×${_spec.t_mm} (L=${_spec.L_mm}, b=${_spec.b_hor_mm})`;
      ctx.fillText(lblTop, supX + 8, 20);
      ctx.fillText(`Weld A: aw=${_spec.awA_mm}mm | Weld B: aw=${_spec.awB_mm}mm | Gap=${_spec.gap_mm}mm`, supX + 8, h - 9);
    } else if (st === 'SIMPLE_SEAT') {
      const sW = Math.max(36, Math.min(64, (_spec.leg_mm || 120) * 0.42));
      const sH = sW * 0.85;
      ctx.fillStyle = isLight ? '#d97706' : '#fbbf24';
      ctx.fillRect(supX, cy + bmH * 0.5, sW, 7);
      ctx.fillRect(supX, cy + bmH * 0.5, 7, sH);
      // نبشی مهار بالا
      ctx.fillStyle = isLight ? '#059669' : '#34d399';
      ctx.fillRect(supX, cy - bmH * 0.5 - 16, 5, 16);
      ctx.fillRect(supX, cy - bmH * 0.5 - 5, 22, 5);
      // جوش ستون
      ctx.strokeStyle = '#ef4444'; ctx.lineWidth = 2.6;
      ctx.beginPath(); ctx.moveTo(supX + 1, cy + bmH * 0.5); ctx.lineTo(supX + 1, cy + bmH * 0.5 + sH); ctx.stroke();
      ctx.fillStyle = isLight ? '#0f172a' : '#e2e8f0';
      ctx.fillText(`Seat L${_spec.leg_mm}×${_spec.t_mm} (L_seat=${_spec.L_seat_mm}mm)`, supX + 8, 20);
      ctx.fillText(`Col Weld: aw=${_spec.aw_col_mm}mm | Top: ${_spec.top_angle}`, supX + 8, h - 9);
    } else {
      const sW = Math.max(46, Math.min(82, (_spec.bs_mm || 180) * 0.36));
      const sH = Math.max(34, Math.min(54, (_spec.hs_mm || 250) * 0.20));
      // ورق نشیمن و سخت‌کننده ذوزنقه‌ای
      ctx.fillStyle = isLight ? '#d97706' : '#fbbf24';
      ctx.fillRect(supX, cy + bmH * 0.5, sW, 7);
      ctx.beginPath();
      ctx.moveTo(supX, cy + bmH * 0.5 + 7);
      ctx.lineTo(supX + sW, cy + bmH * 0.5 + 7);
      ctx.lineTo(supX + sW * 0.25, cy + bmH * 0.5 + 7 + sH);
      ctx.lineTo(supX, cy + bmH * 0.5 + 7 + sH);
      ctx.closePath();
      ctx.fill();
      // نبشی مهار بالا
      ctx.fillStyle = isLight ? '#059669' : '#34d399';
      ctx.fillRect(supX, cy - bmH * 0.5 - 16, 5, 16);
      ctx.fillRect(supX, cy - bmH * 0.5 - 5, 22, 5);
      ctx.strokeStyle = '#ef4444'; ctx.lineWidth = 2.6;
      ctx.beginPath(); ctx.moveTo(supX + 1, cy + bmH * 0.5); ctx.lineTo(supX + 1, cy + bmH * 0.5 + 7 + sH); ctx.stroke();
      ctx.fillStyle = isLight ? '#0f172a' : '#e2e8f0';
      ctx.fillText(`Seat PL${_spec.w_seat_mm}×${_spec.bs_mm}×${_spec.tp_mm} + ${_spec.n_stiffeners}×Stiff(${_spec.hs_mm}×${_spec.ts_mm})`, supX + 8, 20);
      ctx.fillText(`Col/Stiff Weld: aw=${_spec.aw_col_mm}mm | Top: ${_spec.top_angle}`, supX + 8, h - 9);
    }

    ctx.restore();
  }

  async function seedFromAutoDesign() {
    if (!_type) return;
    const r = await _call('ct_seed_from_auto_design', [_type.type_id], `در حال اجرای طراح اصلی مفصلی جوشی روی ${_type.type_id}...`);
    if (!r) return;
    _toast(`📥 ابعاد و جوش‌های تیپ «${_type.type_id}» مستقیماً از design/simple_welded.py بارگذاری شد.`);
    if (window.CustomTypesUI) await CustomTypesUI.reloadPlan(false);
  }

  async function saveSpec() {
    if (!_type || !_spec) return;
    onFieldEdit();
    const payload = {
      category: 'SIMPLE_WELDED',
      type_id: _type.type_id,
      old_type_id: _type.type_id,
      sub_type: _spec.sub_type,
      mode: _type.mode,
      color: _type.color,
      notes: _type.notes || '',
      spec: _spec,
    };
    const r = await _call('ct_save_type', [payload], 'در حال ذخیره جزئیات اتصال مفصلی جوشی...');
    if (!r) return;
    _toast(`✔ مشخصات تیپ مفصلی جوشی «${r.type_id}» (${_spec.sub_type}) ذخیره شد.`);
    if (window.CustomTypesUI) await CustomTypesUI.reloadPlan(false);
  }

  async function runBatchCheck() {
    if (!_type || !_spec) return;
    onFieldEdit();
    const r = await _call('ct_check_simple_welded_type', [_type.type_id, _spec], `در حال کنترل انتهاهای تیپ ${_type.type_id} با هسته simple_welded.py...`);
    if (!r) return;
    const box = $('ctswCheckResultBox');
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
    _toast(`${r.audit.is_ok ? '✔' : '⚠'} کنترل تیپ مفصلی جوشی «${_type.type_id}»: ${r.audit.ok_count}/${r.audit.checked_count} قبول | Max D/C = ${r.audit.max_dcr}`, r.audit.is_ok ? 'ok' : 'warn');
  }

  async function applyAllToProject() {
    if (_type && _spec) await saveSpec();
    const r = await _call('ct_apply_simple_welded_to_project', [], 'در حال تزریق تیپ‌های دستی مفصلی جوشی به پروژه (DXF و Tekla)...');
    if (!r) return;
    _toast(`🚀 ${r.applied_custom_types.length} تیپ دستی مفصلی جوشی (${r.custom_ends_count} انتها) روی پروژه اعمال شد! خروجی DXF و Tekla آماده است.`);
  }

  if (window.CustomTypesUI && typeof window.CustomTypesUI.registerSpecRenderer === 'function') {
    window.CustomTypesUI.registerSpecRenderer('SIMPLE_WELDED', render);
  }

  return { render, onFieldEdit, drawPreview, setPreviewMode, seedFromAutoDesign, saveSpec, runBatchCheck, applyAllToProject };
})();
