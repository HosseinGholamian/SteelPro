/* ui_web/assets/custom_bp_editor.js — فاز ۷-۲: ادیتور دقیق کف‌ستون با مبدأ مختصات محلی (0,0) برای میل‌مهار و سخت‌کننده */
window.CustomBPEditor = (() => {
  const $ = (id) => document.getElementById(id);

  let _type = null;       // CustomTypeSpec dict
  let _planData = null;   // build_plan_view_data
  let _spec = null;       // normalized spec dict
  let _colDims = { d_mm: 400, bf_mm: 400, family: 'BOX', section: '' };
  let _lastCheck = null;
  let _canvasScale = 0.25;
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
        _toast('✖ ' + ((res && res.error) || 'خطا در عملیات کف‌ستون دستی'), 'err');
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

  function _inferColDims(t, planData) {
    const cols = (planData && planData.columns) || [];
    const mids = new Set(t.member_ids || []);
    const c = cols.find((x) => mids.has(x.id)) || cols[0];
    if (c) {
      return {
        d_mm: Number(c.d_mm) || 400,
        bf_mm: Number(c.bf_mm) || Number(c.d_mm) || 400,
        family: String(c.family || 'BOX').toUpperCase(),
        section: c.section || '',
      };
    }
    return { d_mm: 400, bf_mm: 400, family: 'BOX', section: '' };
  }

  function _defaultSpec(d_mm, bf_mm, subType) {
    const B = Math.ceil((d_mm + 260) / 50) * 50;
    const D = Math.ceil((bf_mm + 260) / 50) * 50;
    const isPin = String(subType || '').toUpperCase() === 'PINNED';
    return {
      B_mm: B, D_mm: D, tp_mm: isPin ? 25 : 35, grout_mm: 50, fc_mpa: 25,
      plate_steel: 'ST37', override_is_cft: 'AUTO', air_vent_hole_mm: Math.max(B, D) >= 550 ? 120 : 0,
      anchor_grade: 'CK45', anchor_diam_mm: isPin ? 24 : 28, anchor_embed_mm: isPin ? 500 : 650,
      anchor_end_type: 'HOOK_90',
      anchors: _genAnchors(B, D, 65, isPin ? 2 : 3, isPin ? 2 : 3, isPin ? 'CORNERS_4' : 'FOUR_SIDED'),
      stiffeners: isPin ? [] : _genStiffeners(B, D, d_mm, bf_mm, 15, 250, 8, 'BOX_8_SIDES'),
      has_shear_key: false, shear_key_profile: 'IPE180', shear_key_length_mm: 250,
      weld_col_to_plate_mm: 10,
    };
  }

  function _genAnchors(B, D, edge, nx, ny, pat) {
    const hx = Math.round((0.5 * B - edge) * 10) / 10;
    const hy = Math.round((0.5 * D - edge) * 10) / 10;
    const pts = [];
    const seen = new Set();
    const add = (x, y) => {
      const rx = Math.abs(x) < 0.1 ? 0 : Math.round(x * 10) / 10;
      const ry = Math.abs(y) < 0.1 ? 0 : Math.round(y * 10) / 10;
      const k = `${rx},${ry}`;
      if (!seen.has(k)) { seen.add(k); pts.push([rx, ry]); }
    };
    if (pat === 'CORNERS_4') {
      [-1, 1].forEach((sx) => [-1, 1].forEach((sy) => add(sx * hx, sy * hy)));
    } else if (pat === 'TWO_SIDED_X') {
      for (let i = 0; i < ny; i++) {
        const yv = ny === 1 ? 0 : (-hy + i * (2 * hy) / (ny - 1));
        add(-hx, yv); add(hx, yv);
      }
    } else if (pat === 'TWO_SIDED_Y') {
      for (let i = 0; i < nx; i++) {
        const xv = nx === 1 ? 0 : (-hx + i * (2 * hx) / (nx - 1));
        add(xv, -hy); add(xv, hy);
      }
    } else {
      for (let i = 0; i < nx; i++) {
        const xv = nx === 1 ? 0 : (-hx + i * (2 * hx) / (nx - 1));
        add(xv, -hy); add(xv, hy);
      }
      for (let j = 0; j < ny; j++) {
        const yv = ny === 1 ? 0 : (-hy + j * (2 * hy) / (ny - 1));
        add(-hx, yv); add(hx, yv);
      }
    }
    pts.sort((a, b) => a[0] - b[0] || a[1] - b[1]);
    return pts;
  }

  function _genStiffeners(B, D, dc, bfc, ts, hs, aw, preset) {
    if (preset === 'NONE') return [];
    const hxi = Math.round(0.5 * dc * 10) / 10, hxo = Math.round(0.5 * B * 10) / 10;
    const hyi = Math.round(0.5 * bfc * 10) / 10, hyo = Math.round(0.5 * D * 10) / 10;
    const yfl = Math.round(Math.max(20, 0.5 * bfc - 0.5 * ts) * 10) / 10;
    const xfl = Math.round(Math.max(20, 0.5 * dc - 0.5 * ts) * 10) / 10;
    const out = [];
    const add = (x1, y1, x2, y2) => {
      if (Math.hypot(x2 - x1, y2 - y1) >= 15) {
        out.push({ x1, y1, x2, y2, t_mm: ts, h_mm: hs, aw_mm: aw });
      }
    };
    if (preset === 'FLANGE_EXT_X') {
      [-yfl, yfl].forEach((y) => { add(-hxi, y, -hxo, y); add(hxi, y, hxo, y); });
    } else if (preset === 'FOUR_SIDES_RADIAL') {
      add(-hxi, 0, -hxo, 0); add(hxi, 0, hxo, 0);
      add(0, -hyi, 0, -hyo); add(0, hyi, 0, hyo);
    } else {
      [-yfl, yfl].forEach((y) => { add(-hxi, y, -hxo, y); add(hxi, y, hxo, y); });
      [-xfl, xfl].forEach((x) => { add(x, -hyi, x, -hyo); add(x, hyi, x, hyo); });
    }
    return out;
  }

  function render(slot, t, planData) {
    _type = t;
    _planData = planData;
    _colDims = _inferColDims(t, planData);
    const def = _defaultSpec(_colDims.d_mm, _colDims.bf_mm, t.sub_type);
    const sp = (t.spec && Object.keys(t.spec).length) ? { ...def, ...t.spec } : def;
    sp.anchors = Array.isArray(sp.anchors) ? sp.anchors.map((p) => [Number(p[0]) || 0, Number(p[1]) || 0]) : def.anchors;
    sp.stiffeners = Array.isArray(sp.stiffeners) ? sp.stiffeners.map((s) => ({
      x1: Number(s.x1) || 0, y1: Number(s.y1) || 0, x2: Number(s.x2) || 0, y2: Number(s.y2) || 0,
      t_mm: Number(s.t_mm) || 15, h_mm: Number(s.h_mm) || 250, aw_mm: Number(s.aw_mm) || 8,
    })) : def.stiffeners;
    _spec = sp;

    const aud = t.audit_summary || {};
    const audBadge = aud.checked_count
      ? `<span class="pill ${aud.is_ok ? 'ok' : 'bad'}">${aud.is_ok ? '✔ OK' : '✖ NG'} | Max D/C=${aud.max_dcr} (${aud.ok_count}/${aud.checked_count})</span>`
      : '<span class="pill info">هنوز کنترل نشده</span>';

    slot.innerHTML = `
      <div class="ctbp-root">
        <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:6px;margin-bottom:8px;">
          <div>
            <strong style="font-size:12.5px;color:var(--accent);">📐 ادیتور مختصات (0,0) کف‌ستون — <span class="ltr">${t.type_id}</span></strong>
            <span style="font-size:11px;color:var(--muted);margin-right:6px;">(${_colDims.section || `${_colDims.d_mm}×${_colDims.bf_mm}`})</span>
          </div>
          ${audBadge}
        </div>

        <!-- ۱. ابعاد ورق، مصالح و کلید برشی -->
        <div class="ctbp-grid4">
          <div class="field"><label>B (mm):</label><input type="number" id="ctbpB" value="${sp.B_mm}" step="10" class="ltr" style="width:66px;" oninput="CustomBPEditor.onMainFieldChange()"/></div>
          <div class="field"><label>D (mm):</label><input type="number" id="ctbpD" value="${sp.D_mm}" step="10" class="ltr" style="width:66px;" oninput="CustomBPEditor.onMainFieldChange()"/></div>
          <div class="field"><label>tp (mm):</label><input type="number" id="ctbpTp" value="${sp.tp_mm}" step="5" class="ltr" style="width:56px;" oninput="CustomBPEditor.onMainFieldChange()"/></div>
          <div class="field"><label>گروت:</label><input type="number" id="ctbpGrout" value="${sp.grout_mm}" step="5" class="ltr" style="width:52px;" oninput="CustomBPEditor.onMainFieldChange()"/></div>
          <div class="field"><label>f'c:</label><input type="number" id="ctbpFc" value="${sp.fc_mpa}" step="5" class="ltr" style="width:52px;" oninput="CustomBPEditor.onMainFieldChange()"/></div>
          <div class="field"><label>ورق:</label>
            <select id="ctbpSteel" style="width:74px;" onchange="CustomBPEditor.onMainFieldChange()">
              <option value="ST37" ${sp.plate_steel === 'ST37' ? 'selected' : ''}>ST37</option>
              <option value="ST52" ${sp.plate_steel === 'ST52' ? 'selected' : ''}>ST52</option>
            </select>
          </div>
          <div class="field"><label>میل‌مهار:</label>
            <select id="ctbpAncGrade" style="width:82px;" onchange="CustomBPEditor.onMainFieldChange()">
              ${['CK45', 'S400', 'S500', 'S340', 'S240', 'F1554-36', 'F1554-55', 'F1554-105'].map((g) => `<option value="${g}" ${sp.anchor_grade === g ? 'selected' : ''}>${g}</option>`).join('')}
            </select>
          </div>
          <div class="field"><label>Ø (mm):</label><input type="number" id="ctbpDb" value="${sp.anchor_diam_mm}" step="2" class="ltr" style="width:54px;" oninput="CustomBPEditor.onMainFieldChange()"/></div>
          <div class="field"><label>مدفون:</label><input type="number" id="ctbpEmb" value="${sp.anchor_embed_mm}" step="50" class="ltr" style="width:60px;" oninput="CustomBPEditor.onMainFieldChange()"/></div>
          <div class="field"><label>انتها:</label>
            <select id="ctbpEndType" style="width:94px;" onchange="CustomBPEditor.onMainFieldChange()">
              <option value="HOOK_90" ${sp.anchor_end_type === 'HOOK_90' ? 'selected' : ''}>قلاب ۹۰°</option>
              <option value="HEADED_PLATE" ${sp.anchor_end_type === 'HEADED_PLATE' ? 'selected' : ''}>ورق سرمهار</option>
              <option value="HEADED_PLATE_STIFFENED" ${sp.anchor_end_type === 'HEADED_PLATE_STIFFENED' ? 'selected' : ''}>سرمهار تقویتی</option>
            </select>
          </div>
          <div class="field"><label>سوراخ هوا:</label><input type="number" id="ctbpVent" value="${sp.air_vent_hole_mm || 0}" step="10" class="ltr" style="width:54px;" oninput="CustomBPEditor.onMainFieldChange()"/></div>
          <div class="field"><label>جوش ستون:</label><input type="number" id="ctbpAwCol" value="${sp.weld_col_to_plate_mm || 10}" step="1" class="ltr" style="width:48px;" oninput="CustomBPEditor.onMainFieldChange()"/></div>
        </div>

        <div class="toolbar" style="flex-wrap:wrap;gap:6px;margin-top:6px;">
          <label class="chk"><input type="checkbox" id="ctbpHasSk" ${sp.has_shear_key ? 'checked' : ''} onchange="CustomBPEditor.onMainFieldChange()"/> کلید برشی (Shear Key)</label>
          <select id="ctbpSkProf" style="width:94px;" onchange="CustomBPEditor.onMainFieldChange()">
            ${['IPE140', 'IPE160', 'IPE180', 'IPE200', 'IPE220', 'IPE240', 'IPB200', 'IPB240', 'CROSS-400x30'].map((p) => `<option value="${p}" ${sp.shear_key_profile === p ? 'selected' : ''}>${p}</option>`).join('')}
          </select>
          <div class="field"><label>طول کلید:</label><input type="number" id="ctbpSkLen" value="${sp.shear_key_length_mm || 250}" step="20" class="ltr" style="width:56px;" oninput="CustomBPEditor.onMainFieldChange()"/></div>
        </div>

        <!-- ۲. پیش‌نمایش زنده 2D مختصات (0,0) + سوییچ 3D تعاملی (فاز ۹-۲) -->
        <div class="ctbp-preview-wrap">
          <div style="display:flex;justify-content:space-between;align-items:center;font-size:11px;margin-bottom:5px;flex-wrap:wrap;gap:4px;">
            <div style="display:flex;gap:4px;">
              <button class="btn btn-sm ${_previewMode === '2d' ? 'btn-primary' : 'btn-outline'}" id="ctbpBtn2D" onclick="CustomBPEditor.setPreviewMode('2d')">📐 2D مختصات (0,0)</button>
              <button class="btn btn-sm ${_previewMode === '3d' ? 'btn-primary' : 'btn-outline'}" id="ctbpBtn3D" onclick="CustomBPEditor.setPreviewMode('3d')">🧊 3D تعاملی</button>
            </div>
            <label class="chk" id="ctbpMirrorWrap" style="font-size:10.5px;display:${_previewMode === '2d' ? 'inline-flex' : 'none'};"><input type="checkbox" id="ctbpClickMirror" checked/> قرینه ۴ربعی (±x, ±y)</label>
          </div>
          <div id="ctbp2DWrap" style="display:${_previewMode === '2d' ? 'block' : 'none'};">
            <canvas id="ctbpCanvas" width="380" height="240" style="width:100%;height:230px;display:block;border-radius:6px;border:1px solid var(--border);cursor:crosshair;"></canvas>
            <div id="ctbpHoverCoord" class="ltr" style="font-size:10.5px;color:var(--muted);text-align:center;margin-top:3px;">کلیک روی تصویر = افزودن میل‌مهار (رُند ۵mm) | (x = 0, y = 0) mm</div>
          </div>
          <div id="ctbp3DHost" class="svg-box" style="display:${_previewMode === '3d' ? 'block' : 'none'};height:245px;min-height:230px;"></div>
        </div>

        <!-- ۳. جدول مختصات (x, y) میل‌مهارها -->
        <details open style="margin-top:8px;">
          <summary style="cursor:pointer;font-size:11.5px;font-weight:700;color:var(--accent);">🔩 مختصات میل‌مهارها نسبت به (0,0) — <span id="ctbpAncCount">${sp.anchors.length}</span> عدد</summary>
          <div class="toolbar" style="flex-wrap:wrap;gap:4px;margin:5px 0;">
            <button class="btn btn-sm btn-outline" onclick="CustomBPEditor.applyAnchorPreset('FOUR_SIDED')">۴طرفه</button>
            <button class="btn btn-sm btn-outline" onclick="CustomBPEditor.applyAnchorPreset('TWO_SIDED_X')">۲طرفه X</button>
            <button class="btn btn-sm btn-outline" onclick="CustomBPEditor.applyAnchorPreset('TWO_SIDED_Y')">۲طرفه Y</button>
            <button class="btn btn-sm btn-outline" onclick="CustomBPEditor.applyAnchorPreset('CORNERS_4')">۴ گوشه</button>
            <button class="btn btn-sm btn-primary" onclick="CustomBPEditor.addAnchorRow()">+ نقطه</button>
            <button class="btn btn-sm btn-outline" onclick="CustomBPEditor.mirrorAnchors4Q()" title="قرینه‌سازی تمام نقاط موجود در هر ۴ ربع">❖ آینه ۴ربعی</button>
            <button class="btn btn-sm btn-outline" onclick="CustomBPEditor.clearAnchors()">پاک</button>
          </div>
          <div style="max-height:145px;overflow:auto;border:1px solid var(--border);border-radius:6px;">
            <table style="width:100%;font-size:11px;border-collapse:collapse;">
              <thead><tr><th>#</th><th>X (mm)</th><th>Y (mm)</th><th>حذف</th></tr></thead>
              <tbody id="ctbpAncBody"></tbody>
            </table>
          </div>
        </details>

        <!-- ۴. جدول مختصات خطوط سخت‌کننده‌ها (لچکی‌ها) -->
        <details open style="margin-top:8px;">
          <summary style="cursor:pointer;font-size:11.5px;font-weight:700;color:var(--accent);">📐 خطوط سخت‌کننده‌ها نسبت به (0,0) — <span id="ctbpStfCount">${sp.stiffeners.length}</span> عدد</summary>
          <div class="toolbar" style="flex-wrap:wrap;gap:4px;margin:5px 0;">
            <button class="btn btn-sm btn-outline" onclick="CustomBPEditor.applyStiffPreset('BOX_8_SIDES')">۸ لچکی باکس</button>
            <button class="btn btn-sm btn-outline" onclick="CustomBPEditor.applyStiffPreset('FLANGE_EXT_X')">امتداد بال X</button>
            <button class="btn btn-sm btn-outline" onclick="CustomBPEditor.applyStiffPreset('FOUR_SIDES_RADIAL')">۴طرفه مرکزی</button>
            <button class="btn btn-sm btn-primary" onclick="CustomBPEditor.addStiffRow()">+ خط سخت‌کننده</button>
            <button class="btn btn-sm btn-outline" onclick="CustomBPEditor.clearStiffeners()">بدون سخت‌کننده</button>
          </div>
          <div style="max-height:145px;overflow:auto;border:1px solid var(--border);border-radius:6px;">
            <table style="width:100%;font-size:10.5px;border-collapse:collapse;">
              <thead><tr><th>x1</th><th>y1</th><th>x2</th><th>y2</th><th>t</th><th>h</th><th>aw</th><th>×</th></tr></thead>
              <tbody id="ctbpStfBody"></tbody>
            </table>
          </div>
        </details>

        <!-- ۵. دکمه‌های ذخیره، کنترل دسته‌ای ETABS و اعمال مستقیم روی پروژه (DXF/Tekla) -->
        <div style="display:grid;grid-template-columns:1fr 1fr;gap:6px;margin-top:10px;">
          <button class="btn btn-sm btn-outline" style="grid-column:span 2;" onclick="CustomBPEditor.seedFromAutoDesign()">📥 بارگذاری ابعاد از طراح اصلی (design/base_plate.py)</button>
          <button class="btn btn-sm btn-primary" onclick="CustomBPEditor.saveSpec()">💾 ذخیره مختصات تیپ</button>
          <button class="btn btn-sm btn-warn" onclick="CustomBPEditor.runBatchCheck()">🔍 کنترل کل ستون‌های تیپ با ETABS</button>
          <button class="btn btn-sm btn-success" style="grid-column:span 2;" onclick="CustomBPEditor.applyAllToProject()">🚀 اعمال کل تیپ‌های دستی کف‌ستون روی پروژه (DXF و Tekla)</button>
        </div>

        <div id="ctbpCheckResultBox" style="display:none;margin-top:8px;"></div>
      </div>`;

    _renderAnchorTable();
    _renderStiffTable();
    _bindPreviewCanvas();
    drawPreview();
  }

  function _renderAnchorTable() {
    const tb = $('ctbpAncBody');
    if (!tb || !_spec) return;
    if ($('ctbpAncCount')) $('ctbpAncCount').textContent = String(_spec.anchors.length);
    tb.innerHTML = _spec.anchors.map((p, i) => `
      <tr>
        <td class="ltr" style="text-align:center;">${i + 1}</td>
        <td><input type="number" class="ltr" value="${p[0]}" step="5" style="width:68px;padding:2px 4px;" onchange="CustomBPEditor.editAnchor(${i}, 0, this.value)"/></td>
        <td><input type="number" class="ltr" value="${p[1]}" step="5" style="width:68px;padding:2px 4px;" onchange="CustomBPEditor.editAnchor(${i}, 1, this.value)"/></td>
        <td style="text-align:center;"><button class="btn btn-sm btn-outline" style="padding:1px 6px;" onclick="CustomBPEditor.removeAnchor(${i})">×</button></td>
      </tr>`).join('') || '<tr><td colspan="4" style="text-align:center;color:var(--muted);">هیچ نقطه‌ای ثبت نشده است</td></tr>';
  }

  function _renderStiffTable() {
    const tb = $('ctbpStfBody');
    if (!tb || !_spec) return;
    if ($('ctbpStfCount')) $('ctbpStfCount').textContent = String(_spec.stiffeners.length);
    tb.innerHTML = _spec.stiffeners.map((s, i) => `
      <tr>
        <td><input type="number" class="ltr" value="${s.x1}" step="5" style="width:46px;padding:1px 2px;" onchange="CustomBPEditor.editStiff(${i},'x1',this.value)"/></td>
        <td><input type="number" class="ltr" value="${s.y1}" step="5" style="width:46px;padding:1px 2px;" onchange="CustomBPEditor.editStiff(${i},'y1',this.value)"/></td>
        <td><input type="number" class="ltr" value="${s.x2}" step="5" style="width:46px;padding:1px 2px;" onchange="CustomBPEditor.editStiff(${i},'x2',this.value)"/></td>
        <td><input type="number" class="ltr" value="${s.y2}" step="5" style="width:46px;padding:1px 2px;" onchange="CustomBPEditor.editStiff(${i},'y2',this.value)"/></td>
        <td><input type="number" class="ltr" value="${s.t_mm}" step="2" style="width:36px;padding:1px 2px;" onchange="CustomBPEditor.editStiff(${i},'t_mm',this.value)"/></td>
        <td><input type="number" class="ltr" value="${s.h_mm}" step="10" style="width:42px;padding:1px 2px;" onchange="CustomBPEditor.editStiff(${i},'h_mm',this.value)"/></td>
        <td><input type="number" class="ltr" value="${s.aw_mm}" step="1" style="width:34px;padding:1px 2px;" onchange="CustomBPEditor.editStiff(${i},'aw_mm',this.value)"/></td>
        <td><button class="btn btn-sm btn-outline" style="padding:1px 5px;" onclick="CustomBPEditor.removeStiff(${i})">×</button></td>
      </tr>`).join('') || '<tr><td colspan="8" style="text-align:center;color:var(--muted);">بدون سخت‌کننده</td></tr>';
  }

  function onMainFieldChange() {
    if (!_spec) return;
    const num = (id, def) => { const v = parseFloat($(id) ? $(id).value : ''); return Number.isFinite(v) ? v : def; };
    _spec.B_mm = Math.max(200, num('ctbpB', _spec.B_mm));
    _spec.D_mm = Math.max(200, num('ctbpD', _spec.D_mm));
    _spec.tp_mm = Math.max(10, num('ctbpTp', _spec.tp_mm));
    _spec.grout_mm = Math.max(20, num('ctbpGrout', _spec.grout_mm));
    _spec.fc_mpa = Math.max(15, num('ctbpFc', _spec.fc_mpa));
    _spec.plate_steel = $('ctbpSteel') ? $('ctbpSteel').value : 'ST37';
    _spec.anchor_grade = $('ctbpAncGrade') ? $('ctbpAncGrade').value : 'CK45';
    _spec.anchor_diam_mm = Math.max(16, num('ctbpDb', _spec.anchor_diam_mm));
    _spec.anchor_embed_mm = Math.max(250, num('ctbpEmb', _spec.anchor_embed_mm));
    _spec.anchor_end_type = $('ctbpEndType') ? $('ctbpEndType').value : 'HOOK_90';
    _spec.air_vent_hole_mm = Math.max(0, num('ctbpVent', 0));
    _spec.weld_col_to_plate_mm = Math.max(5, num('ctbpAwCol', 10));
    _spec.has_shear_key = $('ctbpHasSk') ? Boolean($('ctbpHasSk').checked) : false;
    _spec.shear_key_profile = $('ctbpSkProf') ? $('ctbpSkProf').value : 'IPE180';
    _spec.shear_key_length_mm = Math.max(120, num('ctbpSkLen', 250));
    drawPreview();
  }

  function editAnchor(idx, axis, val) {
    const v = parseFloat(val);
    if (!Number.isFinite(v) || !_spec || !_spec.anchors[idx]) return;
    _spec.anchors[idx][axis] = Math.round(v * 10) / 10;
    drawPreview();
  }
  function removeAnchor(idx) {
    if (!_spec) return;
    _spec.anchors.splice(idx, 1);
    _renderAnchorTable();
    drawPreview();
  }
  function addAnchorRow() {
    if (!_spec) return;
    const x = Math.round((0.5 * _spec.B_mm - 65) / 5) * 5;
    const y = Math.round((0.5 * _spec.D_mm - 65) / 5) * 5;
    _spec.anchors.push([x, y]);
    _renderAnchorTable();
    drawPreview();
  }
  function mirrorAnchors4Q() {
    if (!_spec) return;
    const seen = new Set();
    const out = [];
    const add = (x, y) => {
      const rx = Math.abs(x) < 0.1 ? 0 : Math.round(x * 10) / 10;
      const ry = Math.abs(y) < 0.1 ? 0 : Math.round(y * 10) / 10;
      const k = `${rx},${ry}`;
      if (!seen.has(k)) { seen.add(k); out.push([rx, ry]); }
    };
    _spec.anchors.forEach(([x, y]) => {
      add(x, y); add(-x, y); add(x, -y); add(-x, -y);
    });
    out.sort((a, b) => a[0] - b[0] || a[1] - b[1]);
    _spec.anchors = out;
    _renderAnchorTable();
    drawPreview();
  }
  function clearAnchors() {
    if (!_spec) return;
    _spec.anchors = [];
    _renderAnchorTable();
    drawPreview();
  }
  function applyAnchorPreset(pat) {
    if (!_spec) return;
    onMainFieldChange();
    _spec.anchors = _genAnchors(_spec.B_mm, _spec.D_mm, 65, 3, 3, pat);
    _renderAnchorTable();
    drawPreview();
  }

  function editStiff(idx, key, val) {
    const v = parseFloat(val);
    if (!Number.isFinite(v) || !_spec || !_spec.stiffeners[idx]) return;
    _spec.stiffeners[idx][key] = Math.round(v * 10) / 10;
    drawPreview();
  }
  function removeStiff(idx) {
    if (!_spec) return;
    _spec.stiffeners.splice(idx, 1);
    _renderStiffTable();
    drawPreview();
  }
  function addStiffRow() {
    if (!_spec) return;
    const x1 = Math.round(0.5 * _colDims.d_mm);
    const x2 = Math.round(0.5 * _spec.B_mm);
    _spec.stiffeners.push({ x1, y1: 0, x2, y2: 0, t_mm: 15, h_mm: 250, aw_mm: 8 });
    _renderStiffTable();
    drawPreview();
  }
  function clearStiffeners() {
    if (!_spec) return;
    _spec.stiffeners = [];
    _renderStiffTable();
    drawPreview();
  }
  function applyStiffPreset(preset) {
    if (!_spec) return;
    onMainFieldChange();
    _spec.stiffeners = _genStiffeners(_spec.B_mm, _spec.D_mm, _colDims.d_mm, _colDims.bf_mm, 15, 250, 8, preset);
    _renderStiffTable();
    drawPreview();
  }

  function _bindPreviewCanvas() {
    const cv = $('ctbpCanvas');
    if (!cv || cv.dataset.bound === '1') return;
    cv.dataset.bound = '1';

    const toMm = (ev) => {
      const r = cv.getBoundingClientRect();
      const sx = ev.clientX - r.left;
      const sy = ev.clientY - r.top;
      const x = (sx - r.width * 0.5) / Math.max(1e-6, _canvasScale);
      const y = (r.height * 0.5 - sy) / Math.max(1e-6, _canvasScale);
      return [Math.round(x / 5) * 5, Math.round(y / 5) * 5];
    };

    cv.addEventListener('mousemove', (ev) => {
      if (!_spec) return;
      const [xm, ym] = toMm(ev);
      if ($('ctbpHoverCoord')) $('ctbpHoverCoord').textContent = `(x = ${xm >= 0 ? '+' : ''}${xm}, y = ${ym >= 0 ? '+' : ''}${ym}) mm`;
    });

    cv.addEventListener('click', (ev) => {
      if (!_spec) return;
      const [xm, ym] = toMm(ev);
      if (Math.abs(xm) > 0.5 * _spec.B_mm || Math.abs(ym) > 0.5 * _spec.D_mm) {
        _toast('نقطه کلیک‌شده خارج از محدوده ورق کف‌ستون است.', 'warn');
        return;
      }
      const doMir = $('ctbpClickMirror') ? $('ctbpClickMirror').checked : true;
      const seen = new Set(_spec.anchors.map((p) => `${p[0]},${p[1]}`));
      const add = (x, y) => {
        const k = `${x},${y}`;
        if (!seen.has(k)) { seen.add(k); _spec.anchors.push([x, y]); }
      };
      add(xm, ym);
      if (doMir) { add(-xm, ym); add(xm, -ym); add(-xm, -ym); }
      _spec.anchors.sort((a, b) => a[0] - b[0] || a[1] - b[1]);
      _renderAnchorTable();
      drawPreview();
    });
  }

  function _render3D() {
    if (!window.BasePlate3D || !$('ctbp3DHost') || !_spec) return;
    const sp = _spec;
    const stfs = sp.stiffeners || [];
    const ancs = sp.anchors || [];
    const hs = stfs.length ? Number(stfs[0].h_mm || 250) : 0;
    const ts = stfs.length ? Number(stfs[0].t_mm || 15) : 0;
    const isCft = String(sp.override_is_cft || 'AUTO').toUpperCase() === 'FORCE_CFT'
      || (String(sp.override_is_cft || 'AUTO').toUpperCase() === 'AUTO' && String(_colDims.section || '').toUpperCase().includes('CFT'));
    const rObj = {
      B_mm: Number(sp.B_mm || 700),
      D_mm: Number(sp.D_mm || 700),
      tp_mm: Number(sp.tp_mm || 35),
      grout_mm: Number(sp.grout_mm || 50),
      col_d_mm: Number(_colDims.d_mm || 400),
      col_bf_mm: Number(_colDims.bf_mm || 400),
      col_tf_mm: 20, col_tw_mm: 16,
      shape_family: _colDims.family || 'BOX',
      is_cft: isCft,
      edge_dist_mm: 65,
      has_stiffeners: stfs.length > 0,
      stiffener_height_mm: hs,
      stiffener_thk_mm: ts,
      stiffener_count_total: stfs.length,
      n_anchors_total: ancs.length || 8,
      anchor_coords_mm: ancs,
      anchor_diam_draw_mm: Number(sp.anchor_diam_mm || 28),
      anchor_grade: sp.anchor_grade || 'CK45',
      anchor_end_type: sp.anchor_end_type || 'HOOK_90',
      anchor_embed_mm: Number(sp.anchor_embed_mm || 600),
      has_shear_key: Boolean(sp.has_shear_key),
      shear_key_profile: sp.shear_key_profile || 'IPE200',
      shear_key_length_mm: Number(sp.shear_key_length_mm || 250),
      air_vent_hole_mm: Number(sp.air_vent_hole_mm || 0),
    };
    BasePlate3D.show('ctbp3DHost', '', rObj);
  }

  function setPreviewMode(m) {
    _previewMode = (m === '3d') ? '3d' : '2d';
    if ($('ctbp2DWrap')) $('ctbp2DWrap').style.display = _previewMode === '2d' ? 'block' : 'none';
    if ($('ctbpMirrorWrap')) $('ctbpMirrorWrap').style.display = _previewMode === '2d' ? 'inline-flex' : 'none';
    if ($('ctbp3DHost')) $('ctbp3DHost').style.display = _previewMode === '3d' ? 'block' : 'none';
    if ($('ctbpBtn2D')) $('ctbpBtn2D').className = 'btn btn-sm ' + (_previewMode === '2d' ? 'btn-primary' : 'btn-outline');
    if ($('ctbpBtn3D')) $('ctbpBtn3D').className = 'btn btn-sm ' + (_previewMode === '3d' ? 'btn-primary' : 'btn-outline');
    if (_previewMode === '3d') setTimeout(_render3D, 15);
    else drawPreview();
  }

  function drawPreview() {
    if (_previewMode === '3d') { _render3D(); return; }
    const cv = $('ctbpCanvas');
    if (!cv || !_spec) return;
    const dpr = window.devicePixelRatio || 1;
    const r = cv.getBoundingClientRect();
    const w = Math.max(260, Math.round(r.width || 380));
    const h = Math.max(190, Math.round(r.height || 230));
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

    const B = _spec.B_mm, D = _spec.D_mm;
    const sc = Math.min((w * 0.78) / Math.max(200, B), (h * 0.78) / Math.max(200, D));
    _canvasScale = sc;
    const cx = w * 0.5, cy = h * 0.5;
    const pt = (x, y) => [cx + x * sc, cy - y * sc];

    // ۱. محورهای مختصات (0,0)
    ctx.save();
    ctx.strokeStyle = isLight ? 'rgba(148,163,184,0.65)' : 'rgba(148,163,184,0.30)';
    ctx.setLineDash([4, 4]);
    ctx.beginPath(); ctx.moveTo(8, cy); ctx.lineTo(w - 8, cy); ctx.moveTo(cx, 8); ctx.lineTo(cx, h - 8); ctx.stroke();
    ctx.font = 'bold 10px monospace';
    ctx.fillStyle = isLight ? '#64748b' : '#94a3b8';
    ctx.fillText('+X', w - 22, cy - 4);
    ctx.fillText('+Y', cx + 4, 14);
    ctx.restore();

    // ۲. ورق کف‌ستون B×D
    const [plx, ply] = pt(-0.5 * B, +0.5 * D);
    ctx.fillStyle = isLight ? 'rgba(2,132,199,0.08)' : 'rgba(56,189,248,0.10)';
    ctx.strokeStyle = isLight ? '#0284c7' : '#38bdf8';
    ctx.lineWidth = 2;
    ctx.fillRect(plx, ply, B * sc, D * sc);
    ctx.strokeRect(plx, ply, B * sc, D * sc);

    // ۳. مقطع ستون در مرکز (0,0)
    const dc = _colDims.d_mm, bfc = _colDims.bf_mm;
    const [colx, coly] = pt(-0.5 * dc, +0.5 * bfc);
    ctx.fillStyle = isLight ? 'rgba(15,23,42,0.16)' : 'rgba(226,232,240,0.18)';
    ctx.strokeStyle = isLight ? '#0f172a' : '#e2e8f0';
    ctx.lineWidth = 1.8;
    ctx.fillRect(colx, coly, dc * sc, bfc * sc);
    ctx.strokeRect(colx, coly, dc * sc, bfc * sc);

    // ۴. سوراخ هواگیری مرکزی
    if (_spec.air_vent_hole_mm >= 40) {
      ctx.strokeStyle = '#ef4444';
      ctx.lineWidth = 1.2;
      ctx.beginPath();
      ctx.arc(cx, cy, Math.max(4, 0.5 * _spec.air_vent_hole_mm * sc), 0, Math.PI * 2);
      ctx.stroke();
    }

    // ۵. سخت‌کننده‌ها (خطوط زرد/نارنجی با ضخامت t_mm)
    for (const s of (_spec.stiffeners || [])) {
      const [x1, y1] = pt(s.x1, s.y1);
      const [x2, y2] = pt(s.x2, s.y2);
      ctx.strokeStyle = isLight ? '#d97706' : '#fbbf24';
      ctx.lineWidth = Math.max(2.5, (s.t_mm || 15) * sc);
      ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); ctx.stroke();
    }

    // ۶. میل‌مهارها روی مختصات دقیق (x, y)
    const rb = Math.max(4.0, 0.5 * (_spec.anchor_diam_mm || 24) * sc);
    for (const [ax, ay] of (_spec.anchors || [])) {
      const [bx, by] = pt(ax, ay);
      ctx.fillStyle = '#dc2626';
      ctx.strokeStyle = '#ffffff';
      ctx.lineWidth = 1.2;
      ctx.beginPath(); ctx.arc(bx, by, rb, 0, Math.PI * 2); ctx.fill(); ctx.stroke();
    }

    // ۷. نقطه مبدأ (0,0)
    ctx.fillStyle = '#10b981';
    ctx.beginPath(); ctx.arc(cx, cy, 3, 0, Math.PI * 2); ctx.fill();

    // برچسب ابعاد B و D
    ctx.font = 'bold 10.5px monospace';
    ctx.fillStyle = isLight ? '#0369a1' : '#7dd3fc';
    ctx.textAlign = 'center';
    ctx.fillText(`B = ${B} mm (tp=${_spec.tp_mm})`, cx, ply + D * sc + 14);
    ctx.save();
    ctx.translate(plx - 10, cy);
    ctx.rotate(-Math.PI / 2);
    ctx.fillText(`D = ${D} mm`, 0, 0);
    ctx.restore();

    ctx.restore();
  }

  async function saveSpec() {
    if (!_type || !_spec) return;
    onMainFieldChange();
    const payload = {
      category: 'BASE_PLATE',
      type_id: _type.type_id,
      old_type_id: _type.type_id,
      sub_type: _type.sub_type,
      mode: _type.mode,
      color: _type.color,
      notes: _type.notes || '',
      spec: _spec,
    };
    const r = await _call('ct_save_type', [payload], 'در حال ذخیره مختصات کف‌ستون...');
    if (!r) return;
    _toast(`✔ مشخصات و مختصات (0,0) تیپ «${r.type_id}» ذخیره شد (${_spec.anchors.length} میل‌مهار، ${_spec.stiffeners.length} سخت‌کننده).`);
    if (window.CustomTypesUI) await CustomTypesUI.reloadPlan(false);
  }

  async function runBatchCheck() {
    if (!_type || !_spec) return;
    onMainFieldChange();
    const r = await _call('ct_check_bp_type', [_type.type_id, _spec], `در حال کنترل تمام ستون‌های تیپ ${_type.type_id} تحت نیروهای ETABS...`);
    if (!r) return;
    _lastCheck = r;
    const box = $('ctbpCheckResultBox');
    if (box) {
      const a = r.audit || {};
      const ok = Boolean(a.is_ok);
      box.style.display = 'block';
      box.innerHTML = `
        <div style="padding:7px 9px;border-radius:7px;border:1px solid ${ok ? '#16a34a' : '#dc2626'};background:${ok ? 'rgba(22,163,74,0.10)' : 'rgba(220,38,38,0.10)'};margin-bottom:6px;font-size:11.5px;">
          <strong style="color:${ok ? '#16a34a' : '#dc2626'};">${ok ? '✔ همه ستون‌های تیپ قبول شدند (OK)' : '✖ نیاز به اصلاح روی برخی ستون‌ها (NG)'}</strong>
          — قبول: <b>${a.ok_count}/${a.checked_count}</b> | Max D/C = <b class="ltr">${a.max_dcr}</b> | بحرانی: <b class="ltr">${a.governing_label} (${a.governing_col})</b>
        </div>
        <div style="max-height:150px;overflow:auto;border:1px solid var(--border);border-radius:6px;margin-bottom:6px;">
          <table style="width:100%;font-size:10.5px;border-collapse:collapse;">
            <thead><tr><th>ستون</th><th>مقطع</th><th>Pu(kN)</th><th>Mux/Muy</th><th>D/C</th><th>وضعیت</th><th>حاکم</th></tr></thead>
            <tbody>
              ${(r.member_results || []).map((m) => `<tr>
                <td class="ltr">${m.col_label} (${m.story})</td>
                <td class="ltr">${m.section}</td>
                <td class="ltr">${m.Pu_comp_kN}</td>
                <td class="ltr">${m.Mux_kNm}/${m.Muy_kNm}</td>
                <td class="ltr"><strong>${m.max_dcr}</strong></td>
                <td><span class="pill ${m.is_ok ? 'ok' : 'bad'}">${m.is_ok ? 'OK' : 'NG'}</span></td>
                <td style="font-size:10px;">${m.governing}</td>
              </tr>`).join('')}
            </tbody>
          </table>
        </div>
        <details>
          <summary style="cursor:pointer;font-size:11px;font-weight:700;color:var(--accent);">جزئیات کنترل‌های آیین‌نامه‌ای ستون بحرانی (${(r.governing_checks || []).length} کنترل)</summary>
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

  async function seedFromAutoDesign() {
    if (!_type) return;
    const r = await _call('ct_seed_from_auto_design', [_type.type_id], `در حال اجرای طراح اصلی کف‌ستون روی ستون بحرانی ${_type.type_id}...`);
    if (!r) return;
    _toast(`📥 ابعاد و مختصات (0,0) تیپ «${_type.type_id}» از طراح اصلی بارگذاری شد؛ اکنون می‌توانید ویرایش یا کنترل کنید.`);
    if (window.CustomTypesUI) await CustomTypesUI.reloadPlan(false);
  }

  async function applyAllToProject() {
    if (_type && _spec) {
      await saveSpec();
    }
    const r = await _call('ct_apply_bp_to_project', [], 'در حال تزریق تیپ‌های دستی کف‌ستون به پروژه (DXF و Tekla)...');
    if (!r) return;
    _toast(`🚀 ${r.applied_custom_types.length} تیپ دستی کف‌ستون (${r.custom_columns_count} ستون) روی پروژه اعمال شد! اکنون خروجی DXF و ارسال Tekla دقیقاً با مختصات (0,0) شما تولید می‌شوند.`);
    if (window.BasePlateUI && typeof window.BasePlateUI.onPageOpen === 'function') {
      try { await window.BasePlateUI.onPageOpen(); } catch (e) {}
    }
  }

  // ثبت خودکار ادیتور در اسلات فاز ۷-۱
  if (window.CustomTypesUI && typeof window.CustomTypesUI.registerSpecRenderer === 'function') {
    window.CustomTypesUI.registerSpecRenderer('BASE_PLATE', render);
  }

  return {
    render, onMainFieldChange, drawPreview, setPreviewMode,
    editAnchor, removeAnchor, addAnchorRow, mirrorAnchors4Q, clearAnchors, applyAnchorPreset,
    editStiff, removeStiff, addStiffRow, clearStiffeners, applyStiffPreset,
    saveSpec, seedFromAutoDesign, runBatchCheck, applyAllToProject,
  };
})();
