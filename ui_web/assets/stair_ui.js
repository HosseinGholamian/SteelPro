/* ui_web/assets/stair_ui.js  (نسخه ۲ — خلوت، پلان تمام‌صفحه با زوم/پَن/اسنپ، چرخش/آینه و سه‌رمپه واقعی)
   کنترلر کامل منوی ۹: طراحی جامع راهپله فولادی (SteelConnPro v2.0)
*/

const StairUI = (() => {
  const $ = (id) => document.getElementById(id);

  const st = {
    planData: null,
    planBox: null,
    extraction: null,
    layers: [],
    archPreview: null,
    loadPreview: null,
    pkg: null,
    activeViewKey: 'FULL',
    confirmed: false,
    rotationDeg: 0,
    flipDirection: false,
    vb: null,
    baseVb: null,
    pickTool: 'BOX',
    activeStairId: 'STAIR-1',
    staircases: [],
  };

  function _toast(msg, type = 'ok') {
    const box = $('toastBox');
    if (!box) return;
    box.textContent = msg;
    box.className = 'toast ' + type;
    box.style.display = 'block';
    setTimeout(() => { box.style.display = 'none'; }, 4000);
  }

  function _setBusy(busy, text = 'آماده به کار') {
    const el = $('busyIndicator');
    if (el) el.classList.toggle('busy', busy);
    if ($('busyText')) $('busyText').textContent = text;
  }

  async function _api(method, args = [], busyMsg = 'در حال پردازش راهپله...') {
    if (!window.pywebview || !window.pywebview.api) {
      _toast('ارتباط با هسته پایتون برقرار نیست.', 'err');
      return null;
    }
    _setBusy(true, busyMsg);
    try {
      const res = await window.pywebview.api[method](...args);
      if (!res || !res.ok) {
        _toast((res && res.error) ? res.error : 'خطا در اجرای محاسبات راهپله', 'err');
        return null;
      }
      return res.data;
    } catch (e) {
      _toast(String(e), 'err');
      return null;
    } finally {
      _setBusy(false, 'آماده به کار');
    }
  }

  function _num(id, defVal = 0) {
    const el = $(id);
    if (!el) return defVal;
    const v = parseFloat(el.value);
    return Number.isFinite(v) ? v : defVal;
  }

  function _syncFieldsFromArch(a) {
    if (!a) return;
    const setIf = (id, val) => { const el = $(id); if (el && document.activeElement !== el) el.value = val; };
    setIf('stEdFlightW', a.flight_width_m);
    setIf('stEdRampL', a.ramp_horiz_len_m);
    setIf('stEdLandF', a.landing_floor_len_m);
    setIf('stEdLandM', a.landing_mid_len_m);
    setIf('stEdNRisers', a.n_risers_total);
    setIf('stEdTreadB', a.tread_b_cm);
  }

  let _lastEditedField = null;
  function _collectConfig() {
    const autoLand = $('stAutoBalance') ? $('stAutoBalance').checked : true;
    return {
      stair_layout: $('stLayout').value,
      fit_mode: $('stFitMode') ? $('stFitMode').value : 'OPTIMAL',
      deck_system: $('stDeckSys').value,
      occupancy: $('stOccupancy').value,
      box_length_clear_m: _num('stBoxL', 4.80),
      box_width_clear_m: _num('stBoxW', 2.50),
      story_height_m: _num('stStoryH', 3.20),
      top_beam_depth_m: _num('stTopBmD', 0.40),
      finish_thick_m: _num('stFinishT', 0.10),

      flight_width_override_m: (_lastEditedField === 'flightW' || (_num('stEdFlightW', 0) > 0 && _lastEditedField !== 'reset')) ? _num('stEdFlightW', 0) : 0,
      ramp_horiz_override_m: (_lastEditedField === 'rampL') ? _num('stEdRampL', 0) : 0,
      landing_floor_len_override_m: (!autoLand || _lastEditedField === 'landF') ? _num('stEdLandF', 0) : 0,
      landing_mid_len_override_m: (!autoLand || _lastEditedField === 'landM') ? _num('stEdLandM', 0) : 0,
      eye_gap_override_m: 0,
      n_risers_override: (_lastEditedField === 'nRisers') ? Math.round(_num('stEdNRisers', 0)) : 0,
      riser_h_override_cm: 0,
      tread_b_override_cm: (_lastEditedField === 'treadB') ? _num('stEdTreadB', 0) : 0,

      rotation_deg: st.rotationDeg,
      flip_direction: st.flipDirection,

      live_load_kN_m2: _num('stLiveLoad', 5.0),
      floor_landing_built_with_slab: $('stLandWithSlab').checked,
      include_eye_in_load: $('stIncludeEye').checked,
      use_ramp_load_for_landing: $('stSameLoad').checked,
      custom_layers: st.layers,
      stringers_per_flight: Math.max(2, Math.round(_num('stStrCount', 2))),
      stringer_profile_override: $('stStrProf').value,
      landing_beam_profile_override: $('stLandProf').value,
      steel_grade: $('stSteel').value,
      weld_electrode: $('stWeld').value,
      weld_inspection: $('stWeldInsp').value,
      support_connection_type: $('stConnType').value,
      fc_concrete_mpa: _num('stFc', 25.0),
      stair_seismic_mode: $('stSeismicMode') ? $('stSeismicMode').value : 'ALL_PINNED',
      seismic_isolation_p6: ($('stSeismicMode') ? $('stSeismicMode').value === 'SLIDING_P6' : false),
      conn_shear_mode: $('stShearMode') ? $('stShearMode').value : 'ANALYSIS_ONLY',
      conn_shear_capacity_pct: (Number($('stShearPct') ? $('stShearPct').value : 45) || 45) / 100.0,
      lateral_bracing_at_kinks: $('stKinkBrace').checked,
      wall_dead_on_landing_beam_kN_m: _num('stWallOnLand', 4.5),
      confirmed_by_user: st.confirmed,
    };
  }

  function _populateStairStoryRangeDropdowns() {
    const stories = (st.planData && st.planData.stories) ? st.planData.stories : [];
    for (const id of ['stStoryStart', 'stStoryEnd']) {
      const sel = $(id);
      if (!sel) continue;
      const cur = sel.value || 'ALL';
      sel.innerHTML = '<option value="ALL">همه طبقات</option>';
      stories.forEach((s) => {
        const o = document.createElement('option');
        o.value = s; o.textContent = s; sel.appendChild(o);
      });
      sel.value = stories.includes(cur) ? cur : 'ALL';
    }
  }

  function _renderStaircaseBar(d) {
    if (!d) return;
    st.activeStairId = d.active_stair_id || 'STAIR-1';
    st.staircases = d.staircases || [];
    const sel = $('stActiveSelect');
    if (sel) {
      sel.innerHTML = '';
      const list = st.staircases.length ? st.staircases : [{ stair_id: 'STAIR-1', title: 'راهپله اصلی ۱', box_clear: '-', stringer: '-' }];
      list.forEach((x) => {
        const o = document.createElement('option');
        o.value = x.stair_id;
        o.textContent = `${x.stair_id} (${x.box_clear} | ${x.stringer})`;
        sel.appendChild(o);
      });
      sel.value = st.activeStairId;
    }
    const bdg = $('stMultiCountBadge');
    if (bdg) bdg.textContent = `${Math.max(1, st.staircases.length)} دستگاه پله`;
    const act = d.active_entry;
    if (act) {
      if ($('stStoryStart')) $('stStoryStart').value = act.story_start || 'ALL';
      if ($('stStoryEnd')) $('stStoryEnd').value = act.story_end || 'ALL';
      if (act.extraction) {
        st.extraction = act.extraction;
        st.planBox = {
          x0: act.extraction.x_min_m, x1: act.extraction.x_max_m,
          y0: act.extraction.y_min_m, y1: act.extraction.y_max_m,
        };
        if ($('stBoxL')) $('stBoxL').value = act.extraction.box_length_clear_m;
        if ($('stBoxW')) $('stBoxW').value = act.extraction.box_width_clear_m;
        if ($('stExtractInfo')) $('stExtractInfo').innerHTML = `✔ ${st.activeStairId} (${act.extraction.story_ref}): خالص <b>${act.extraction.box_length_clear_m} × ${act.extraction.box_width_clear_m} m</b>`;
      } else {
        st.extraction = null;
        st.planBox = null;
        if ($('stExtractInfo')) $('stExtractInfo').innerHTML = `برای <b>${st.activeStairId}</b> هنوز باکسی انتخاب نشده؛ روی دکمه انتخاب پلان کلیک کنید.`;
      }
      if (act.package) {
        st.pkg = act.package; st.archPreview = act.package.architecture; st.loadPreview = act.package.loading;
        renderArchitecturePreview(); renderLoadingResults(act.package.loading); renderStructuralTab(act.package); renderConnectionsTab(act.package);
      }
    }
  }

  async function refreshStaircasesList() {
    const d = await _api('list_staircases', [], 'بارگذاری لیست دستگاه‌های پله...');
    if (d) _renderStaircaseBar(d);
  }

  async function selectStaircase(sid) {
    const d = await _api('select_or_create_staircase', [sid, false, ''], 'تغییر دستگاه پله فعال...');
    if (d) { _renderStaircaseBar(d); await previewArchitecture(false); }
  }

  async function addNewStaircase() {
    const d = await _api('select_or_create_staircase', ['', true, ''], 'افزودن دستگاه راهپله جدید...');
    if (d) { _renderStaircaseBar(d); _toast(`دستگاه راهپله جدید (${d.active_stair_id}) اضافه شد؛ حالا باکسش را روی پلان انتخاب کنید.`); }
  }

  async function deleteActiveStaircase() {
    if (st.staircases.length <= 1) { _toast('حداقل یک دستگاه راهپله باید باقی بماند.', 'warn'); return; }
    const d = await _api('delete_staircase', [st.activeStairId], 'حذف دستگاه راهپله...');
    if (d) { _renderStaircaseBar(d); _toast('دستگاه راهپله انتخابی حذف شد.'); }
  }

  async function saveStairMeta() {
    const ss = $('stStoryStart') ? $('stStoryStart').value : 'ALL';
    const se = $('stStoryEnd') ? $('stStoryEnd').value : 'ALL';
    const d = await _api('update_staircase_meta', [st.activeStairId, '', ss, se], 'ذخیره محدوده طبقات راهپله...');
    if (d) _renderStaircaseBar(d);
  }

  async function onPageOpen() {
    if (!st.layers.length) await loadDefaultLayers(false);
    if (!st.planData) await loadPlan(true);
    _populateStairStoryRangeDropdowns();
    await refreshStaircasesList();
    if (!st.archPreview) {
      _lastEditedField = 'reset';
      await previewArchitecture(false);
    }
  }

  async function loadDefaultLayers(recalc = true) {
    const sys = $('stDeckSys') ? $('stDeckSys').value : 'METAL_DECK';
    const d = await _api('get_stair_default_layers', [sys], 'بارگذاری لایه‌های دیتیل...');
    if (!d) return;
    st.layers = (d.layers || []).map((x) => ({ ...x }));
    renderLayersTable();
    if (recalc) await previewArchitecture(false);
  }

  // =========================================================================
  // پنجره تمام‌صفحه انتخاب باکس پله روی پلان ETABS (زوم، پَن و اسنپ مغناطیسی)
  // =========================================================================
  async function openPlanModal() {
    $('stPlanModal').classList.add('open');
    await refreshStaircasesList();
    await loadPlan(false);
  }

  function closePlanModal() {
    $('stPlanModal').classList.remove('open');
  }

  function setPickTool(tool) {
    st.pickTool = tool;
    if ($('btnStToolBox')) $('btnStToolBox').classList.toggle('btn-primary', tool === 'BOX');
    if ($('btnStToolPan')) $('btnStToolPan').classList.toggle('btn-primary', tool === 'PAN');
    const svg = $('stModalPlanSvg');
    if (svg) svg.style.cursor = (tool === 'PAN') ? 'grab' : 'crosshair';
  }

  function zoomPlanModal(factor) {
    if (!st.vb) return;
    const v = st.vb;
    const nw = v.w * factor, nh = v.h * factor;
    v.x += (v.w - nw) / 2;
    v.y += (v.h - nh) / 2;
    v.w = nw; v.h = nh;
    _applyPlanVB();
  }

  function resetPlanModal() {
    if (!st.baseVb) return;
    st.vb = { ...st.baseVb };
    _applyPlanVB();
  }

  function _applyPlanVB() {
    const svg = $('stModalPlanSvg');
    if (svg && st.vb) {
      svg.setAttribute('viewBox', `${st.vb.x.toFixed(3)} ${st.vb.y.toFixed(3)} ${st.vb.w.toFixed(3)} ${st.vb.h.toFixed(3)}`);
    }
  }

  async function loadPlan(silent = false) {
    const story = $('stPlanStory') ? $('stPlanStory').value : null;
    const d = await _api('get_stair_plan_data', [story || null], 'بارگذاری پلان طبقه...');
    if (!d) return;
    st.planData = d;
    st.vb = null;
    if (d.stories && d.stories.length && $('stPlanStory')) {
      const cur = $('stPlanStory').value;
      $('stPlanStory').innerHTML = d.stories.map((s) => `<option value="${s}" ${s === d.story ? 'selected' : ''}>${s}</option>`).join('');
      if (cur && d.stories.includes(cur)) $('stPlanStory').value = cur;
    }
    renderModalPlan();
    if (!silent && !d.has_snapshot) {
      _toast('مدل ETABS بارگذاری نشده است؛ از منوی ۱ مدل را باز کنید یا ابعاد را مستقیم وارد نمایید.', 'warn');
    }
  }

  function renderModalPlan() {
    const host = $('stModalPlanHost');
    if (!host) return;
    const pd = st.planData;
    if (!pd || !pd.has_snapshot || !pd.beams.length) {
      host.innerHTML = `<div style="padding:40px;text-align:center;color:var(--muted);font-size:13px;">مدل ETABS بارگذاری نشده است.</div>`;
      return;
    }

    const pad = 2.0;
    const minX = pd.bounds.min_x - pad, maxX = pd.bounds.max_x + pad;
    const minY = pd.bounds.min_y - pad, maxY = pd.bounds.max_y + pad;
    const W = Math.max(5, maxX - minX), H = Math.max(5, maxY - minY);
    const sx = (x) => (x - minX);
    const sy = (y) => (maxY - y);

    st.baseVb = { x: 0, y: 0, w: W, h: H };
    if (!st.vb) st.vb = { ...st.baseVb };

    const snapPts = [];
    const seen = new Set();
    const pushSnap = (x, y, kind) => {
      const key = `${Math.round(x * 10)}_${Math.round(y * 10)}`;
      if (seen.has(key)) return;
      seen.add(key);
      snapPts.push({ x, y, kind });
    };
    for (const c of pd.columns) pushSnap(c.x, c.y, 'COL');
    for (const b of pd.beams) {
      pushSnap(b.x1, b.y1, 'NODE');
      pushSnap(b.x2, b.y2, 'NODE');
    }

    let beamsSvg = '';
    for (const b of pd.beams) {
      const col = b.pin_status === 'Fixed' ? '#38bdf8' : '#475569';
      const sw = b.pin_status === 'Fixed' ? Math.max(0.06, W * 0.0028) : Math.max(0.03, W * 0.0014);
      const dash = b.pin_status === 'Fixed' ? '' : 'stroke-dasharray="0.22,0.16"';
      beamsSvg += `<line x1="${sx(b.x1).toFixed(3)}" y1="${sy(b.y1).toFixed(3)}" x2="${sx(b.x2).toFixed(3)}" y2="${sy(b.y2).toFixed(3)}" stroke="${col}" stroke-width="${sw.toFixed(3)}" ${dash} opacity="0.9"/>`;
    }

    const cr = Math.max(0.11, W * 0.0055);
    let colsSvg = '';
    for (const c of pd.columns) {
      colsSvg += `<rect x="${(sx(c.x) - cr).toFixed(3)}" y="${(sy(c.y) - cr).toFixed(3)}" width="${(cr * 2).toFixed(3)}" height="${(cr * 2).toFixed(3)}" fill="#f59e0b" stroke="#0f172a" stroke-width="${(cr * 0.2).toFixed(3)}"/>`;
    }

    // رسم تمام باکس‌های راهپله تعریف‌شده روی پلان (سایر پله‌ها بنفش خط‌چین + پله فعال سبز)
    let selSvg = '';
    const lblFs = Math.max(0.42, W * 0.016);
    const drawStairBoxSvg = (bx, label, isAct) => {
      const bx0 = sx(Math.min(bx.x0, bx.x1));
      const bx1 = sx(Math.max(bx.x0, bx.x1));
      const by0 = sy(Math.max(bx.y0, bx.y1));
      const by1 = sy(Math.min(bx.y0, bx.y1));
      const bw = Math.max(0.1, bx1 - bx0), bh = Math.max(0.1, by1 - by0);
      const fillC = isAct ? 'rgba(16,185,129,0.28)' : 'rgba(168,85,247,0.22)';
      const strkC = isAct ? '#10b981' : '#c084fc';
      const dashA = isAct ? '' : 'stroke-dasharray="0.28,0.14"';
      const txtC  = isAct ? '#34d399' : '#e9d5ff';
      return `<g style="pointer-events:none;">`
        + `<rect x="${bx0.toFixed(3)}" y="${by0.toFixed(3)}" width="${bw.toFixed(3)}" height="${bh.toFixed(3)}" fill="${fillC}" stroke="${strkC}" stroke-width="${Math.max(0.07, W * 0.003).toFixed(3)}" ${dashA}/>`
        + `<text x="${(bx0 + bw / 2).toFixed(3)}" y="${(by0 + bh / 2).toFixed(3)}" text-anchor="middle" dominant-baseline="central" fill="${txtC}" font-size="${lblFs.toFixed(3)}" font-weight="700" stroke="#0f172a" stroke-width="${(lblFs * 0.14).toFixed(3)}" paint-order="stroke">${label}</text>`
        + `</g>`;
    };
    for (const item of (st.staircases || [])) {
      if (!item || !item.box) continue;
      if (item.stair_id === st.activeStairId) continue;
      selSvg += drawStairBoxSvg(item.box, item.stair_id, false);
    }
    if (st.planBox) {
      selSvg += drawStairBoxSvg(st.planBox, `${st.activeStairId || 'STAIR-1'} ✓`, true);
    }

    host.innerHTML = `<svg id="stModalPlanSvg" viewBox="${st.vb.x.toFixed(3)} ${st.vb.y.toFixed(3)} ${st.vb.w.toFixed(3)} ${st.vb.h.toFixed(3)}" style="width:100%;height:100%;cursor:${st.pickTool === 'PAN' ? 'grab' : 'crosshair'};user-select:none;">
      <rect x="-200" y="-200" width="1000" height="1000" fill="var(--canvas-bg)"/>
      ${beamsSvg}${colsSvg}${selSvg}
      <rect id="stDragRect" x="0" y="0" width="0" height="0" fill="rgba(56,189,248,0.25)" stroke="#38bdf8" stroke-width="${Math.max(0.06, W * 0.0028).toFixed(3)}" stroke-dasharray="0.25,0.12" style="display:none;"/>
      <g id="stSnapMarker" style="display:none;pointer-events:none;">
        <circle cx="0" cy="0" r="${(cr * 2.1).toFixed(3)}" fill="rgba(16,185,129,0.25)" stroke="#10b981" stroke-width="${(cr * 0.45).toFixed(3)}"/>
        <circle cx="0" cy="0" r="${(cr * 0.55).toFixed(3)}" fill="#10b981"/>
      </g>
    </svg>`;

    const svg = $('stModalPlanSvg');
    const dragRect = $('stDragRect');
    const snapMarker = $('stSnapMarker');
    const liveStatus = $('stModalLiveCoords');
    let mode = null, startPt = null, startScreen = null, startVB = null;

    const toLocal = (ev) => {
      const pt = svg.createSVGPoint();
      pt.x = ev.clientX; pt.y = ev.clientY;
      const loc = pt.matrixTransform(svg.getScreenCTM().inverse());
      return { lx: loc.x, ly: loc.y, mx: minX + loc.x, my: maxY - loc.y };
    };

    const findSnap = (mx, my) => {
      const snapRad = Math.max(0.25, Math.min(1.4, st.vb.w * 0.025));
      let best = null, dMin = snapRad;
      for (const p of snapPts) {
        const d = Math.hypot(p.x - mx, p.y - my);
        if (d < dMin) { dMin = d; best = p; }
      }
      return best;
    };

    svg.addEventListener('contextmenu', (e) => e.preventDefault());

    svg.addEventListener('wheel', (ev) => {
      ev.preventDefault();
      if (!st.vb) return;
      const loc = toLocal(ev);
      const sc = ev.deltaY > 0 ? 1.18 : 0.85;
      const nw = Math.max(2.5, Math.min(st.baseVb.w * 1.5, st.vb.w * sc));
      const nh = nw * (st.baseVb.h / st.baseVb.w);
      const fx = (loc.lx - st.vb.x) / st.vb.w;
      const fy = (loc.ly - st.vb.y) / st.vb.h;
      st.vb.x = loc.lx - fx * nw;
      st.vb.y = loc.ly - fy * nh;
      st.vb.w = nw;
      st.vb.h = nh;
      _applyPlanVB();
    }, { passive: false });

    svg.addEventListener('mousedown', (ev) => {
      if (ev.button === 2 || ev.button === 1 || ev.shiftKey || st.pickTool === 'PAN') {
        mode = 'PAN';
        startScreen = { x: ev.clientX, y: ev.clientY };
        startVB = { ...st.vb };
        svg.style.cursor = 'grabbing';
        return;
      }
      if (ev.button === 0) {
        mode = 'BOX';
        const p = toLocal(ev);
        const sn = findSnap(p.mx, p.my);
        const ux = sn ? sn.x : p.mx, uy = sn ? sn.y : p.my;
        startPt = { mx: ux, my: uy, lx: sx(ux), ly: sy(uy) };
        dragRect.style.display = 'block';
        dragRect.setAttribute('x', startPt.lx);
        dragRect.setAttribute('y', startPt.ly);
        dragRect.setAttribute('width', '0');
        dragRect.setAttribute('height', '0');
      }
    });

    svg.addEventListener('mousemove', (ev) => {
      if (mode === 'PAN' && startScreen && startVB) {
        const rect = svg.getBoundingClientRect();
        const dx = (ev.clientX - startScreen.x) * (startVB.w / Math.max(1, rect.width));
        const dy = (ev.clientY - startScreen.y) * (startVB.h / Math.max(1, rect.height));
        st.vb.x = startVB.x - dx;
        st.vb.y = startVB.y - dy;
        _applyPlanVB();
        return;
      }
      const p = toLocal(ev);
      const sn = findSnap(p.mx, p.my);
      const ux = sn ? sn.x : p.mx, uy = sn ? sn.y : p.my;

      if (sn) {
        snapMarker.style.display = 'block';
        const rDyn = Math.max(0.10, st.vb.w * 0.008);
        snapMarker.setAttribute('transform', `translate(${sx(sn.x).toFixed(3)},${sy(sn.y).toFixed(3)})`);
        snapMarker.children[0].setAttribute('r', (rDyn * 2.0).toFixed(3));
        snapMarker.children[1].setAttribute('r', (rDyn * 0.6).toFixed(3));
      } else {
        snapMarker.style.display = 'none';
      }

      if (mode === 'BOX' && startPt) {
        const lx2 = sx(ux), ly2 = sy(uy);
        dragRect.setAttribute('x', Math.min(startPt.lx, lx2).toFixed(3));
        dragRect.setAttribute('y', Math.min(startPt.ly, ly2).toFixed(3));
        dragRect.setAttribute('width', Math.abs(lx2 - startPt.lx).toFixed(3));
        dragRect.setAttribute('height', Math.abs(ly2 - startPt.ly).toFixed(3));
        const dxM = Math.abs(ux - startPt.mx), dyM = Math.abs(uy - startPt.my);
        if (liveStatus) liveStatus.textContent = `ابعاد کادر در حال انتخاب: ${dxM.toFixed(2)}m × ${dyM.toFixed(2)}m ${sn ? '🧲 اسنپ قفل شد' : ''}`;
      } else if (liveStatus) {
        liveStatus.textContent = `X=${ux.toFixed(2)}m , Y=${uy.toFixed(2)}m ${sn ? `🧲 اسنپ به ${sn.kind === 'COL' ? 'ستون' : 'گره تیر'}` : '(اسکرول=زوم | راست‌کلیک=پَن | درگ چپ=انتخاب باکس)'}`;
      }
    });

    svg.addEventListener('mouseup', async (ev) => {
      if (mode === 'PAN') {
        mode = null;
        svg.style.cursor = st.pickTool === 'PAN' ? 'grab' : 'crosshair';
        return;
      }
      if (mode === 'BOX' && startPt) {
        mode = null;
        dragRect.style.display = 'none';
        const p = toLocal(ev);
        const sn = findSnap(p.mx, p.my);
        const ux = sn ? sn.x : p.mx, uy = sn ? sn.y : p.my;
        if (Math.abs(ux - startPt.mx) < 0.8 || Math.abs(uy - startPt.my) < 0.8) return;
        st.planBox = { x0: startPt.mx, x1: ux, y0: startPt.my, y1: uy };
        renderModalPlan();
        await extractSelectedBox();
      }
    });
  }

  async function extractSelectedBox() {
    if (!st.planBox) return;
    const req = {
      x_min_m: st.planBox.x0, x_max_m: st.planBox.x1,
      y_min_m: st.planBox.y0, y_max_m: st.planBox.y1,
      story_ref: $('stPlanStory') ? $('stPlanStory').value : null,
      ramp_along_axis: 'AUTO',
      stair_id: st.activeStairId || 'STAIR-1'
    };
    const d = await _api('extract_stair_box', [req], 'استخراج ابعاد خالص باکس راهپله...');
    if (!d) return;
    st.extraction = d.extraction;
    st.confirmed = false;
    _lastEditedField = 'reset';

    $('stBoxL').value = d.extraction.box_length_clear_m;
    $('stBoxW').value = d.extraction.box_width_clear_m;
    $('stTopBmD').value = d.extraction.perimeter_beam_depth_m;
    if (d.extraction.stories && d.extraction.stories.length) {
      const ref = d.extraction.stories.find((s) => s.story_name === d.extraction.story_ref) || d.extraction.stories[0];
      $('stStoryH').value = ref.height_m;
    }

    $('stExtractInfo').innerHTML = `✔ باکس <b>${d.extraction.story_ref}</b>: خالص <b>${d.extraction.box_length_clear_m} × ${d.extraction.box_width_clear_m} m</b> (${d.extraction.stories.length} طبقه)`;
    closePlanModal();
    await refreshStaircasesList();
    await previewArchitecture(false);
    _toast(`باکس راهپله (${d.extraction.box_length_clear_m}×${d.extraction.box_width_clear_m}m) انتخاب و اعمال شد.`);
  }

  // =========================================================================
  // چرخش، معکوس کردن جهت، ویرایش خودتنظیم ابعاد و رسم ۲بعدی ۱/۲/۳ رمپه
  // =========================================================================
  function rotateStair() {
    st.rotationDeg = (st.rotationDeg + 90) % 360;
    const lbl = $('stOrientBadge');
    if (lbl) lbl.textContent = `زاویه: ${st.rotationDeg}° | ${st.flipDirection ? 'جهت معکوس' : 'جهت استاندارد'}`;
    if (st.archPreview) renderArchitecturePreview();
  }

  function flipStair() {
    st.flipDirection = !st.flipDirection;
    const lbl = $('stOrientBadge');
    if (lbl) lbl.textContent = `زاویه: ${st.rotationDeg}° | ${st.flipDirection ? 'جهت معکوس' : 'جهت استاندارد'}`;
    if (st.archPreview) renderArchitecturePreview();
  }

  function onParamChanged(fieldTag) {
    _lastEditedField = fieldTag;
    previewArchitecture(false);
  }

  function resetAutoDims() {
    _lastEditedField = 'reset';
    if ($('stAutoBalance')) $('stAutoBalance').checked = true;
    previewArchitecture(true);
  }

  async function previewArchitecture(showToast = false) {
    const cfg = _collectConfig();
    const d = await _api('preview_stair_architecture', [cfg], 'محاسبه و کنترل معماری...');
    if (!d) return;
    st.archPreview = d.architecture;
    st.loadPreview = d.loading;
    _syncFieldsFromArch(d.architecture);
    if (d.loading && d.loading.layers_used && !st.layers.length) {
      st.layers = d.loading.layers_used.map((x) => ({ ...x }));
      renderLayersTable();
    }
    renderArchitecturePreview();
    renderLoadingResults(d.loading);
    if (showToast) _toast('ابعاد معماری و پاگردها به‌صورت خودکار بالانس شدند.');
  }

  function renderArchitecturePreview() {
    const a = st.archPreview;
    if (!a) return;
    $('stArchBadge').textContent = a.all_checks_ok ? 'ضوابط مبحث ۴ قبول (OK)' : 'نیازمند اصلاح ابعاد (CHECK)';
    $('stArchBadge').className = 'pill ' + (a.all_checks_ok ? 'ok' : 'warn');

    const flTxt = a.n_flights === 3
      ? `سه‌رمپه U-شکل (${a.n_risers_f1}+${a.n_risers_f2}+${a.n_risers_f3} پله)`
      : (a.n_flights === 2 ? `دورمپه (${a.n_risers_f1}+${a.n_risers_f2} پله)` : `یک‌رمپه (${a.n_risers_total} پله)`);

    $('stArchSummary').innerHTML =
      `<div><b>${flTxt}</b> | <b>h = ${a.riser_h_cm} cm</b> ، <b>b = ${a.tread_b_cm} cm</b> | <b>2h+b = ${a.blondel_2h_plus_b_cm} cm</b> | شیب <b>${a.slope_angle_deg}°</b> | سرگیری <b>${a.headroom_clear_cm} cm</b> | درز پیوست ۶: <b>${a.seismic_gap_p6_mm} mm</b></div>` +
      ((a.warnings && a.warnings.length) ? `<div style="color:var(--warn);margin-top:3px;">⚠ ${a.warnings.join(' | ')}</div>` : '');

    $('tblStArchChecks').innerHTML = (a.checks || []).map((c) => `<tr>
      <td>${c.name}</td><td class="ltr">${c.clause}</td>
      <td class="ltr">${c.formula || `${c.demand} / ${c.capacity} ${c.unit}`}</td>
      <td>${c.is_ok ? '<span class="pill ok">OK</span>' : '<span class="pill bad">NG</span>'}</td>
    </tr>`).join('');

    if ($('stArchPreviewSvg')) $('stArchPreviewSvg').innerHTML = _drawArchPlanElevSvg(a);
  }

  function _drawArchPlanElevSvg(a) {
    const boxL = Math.max(1.8, a.box_length_clear_m), boxW = Math.max(1.0, a.box_width_clear_m);
    const L = Math.max(1.8, a.used_length_m || boxL), W = Math.max(1.0, a.used_width_m || boxW);
    const hasFreeSpace = (boxL - L > 0.25 || boxW - W > 0.25);
    const isVert = (st.rotationDeg === 90 || st.rotationDeg === 270);
    const drawL = hasFreeSpace ? boxL : L, drawW = hasFreeSpace ? boxW : W;
    const sc = Math.min(220 / (isVert ? drawW : drawL), 165 / (isVert ? drawL : drawW));
    const bpw = drawL * sc, bph = drawW * sc;
    const pw = L * sc, ph = W * sc;
    const cxP = 155, cyP = 128;

    const xLf = a.landing_floor_len_m * sc;
    const wRm = a.ramp_horiz_len_m * sc;
    const xRmEnd = xLf + wRm;
    const fwPx = Math.min(ph * 0.48, a.flight_width_m * sc);
    const eyePx = Math.max(0, ph - 2 * fwPx);

    let g = hasFreeSpace
      ? `<rect x="0" y="0" width="${bpw.toFixed(1)}" height="${bph.toFixed(1)}" fill="rgba(148,163,184,0.08)" stroke="#64748b" stroke-width="1.4" stroke-dasharray="5,3"/><text x="${(bpw - 6).toFixed(1)}" y="${(bph - 6).toFixed(1)}" text-anchor="end" fill="#64748b" font-size="8.5" font-family="Consolas">Free Slab (${boxL.toFixed(1)}×${boxW.toFixed(1)}m)</text><rect x="0" y="0" width="${pw.toFixed(1)}" height="${ph.toFixed(1)}" fill="rgba(30,58,95,0.52)" stroke="#38bdf8" stroke-width="2"/>`
      : `<rect x="0" y="0" width="${pw.toFixed(1)}" height="${ph.toFixed(1)}" fill="rgba(30,58,95,0.42)" stroke="#94a3b8" stroke-width="2"/>`;

    if (a.n_flights === 1) {
      const nt = Math.max(1, a.n_treads_per_flight);
      for (let i = 0; i <= nt; i++) {
        const sx = xLf + (i / nt) * wRm;
        g += `<line x1="${sx.toFixed(1)}" y1="0" x2="${sx.toFixed(1)}" y2="${ph.toFixed(1)}" stroke="#38bdf8" stroke-width="1.2"/>`;
      }
      g += `<line x1="12" y1="${(ph / 2).toFixed(1)}" x2="${(pw - 14).toFixed(1)}" y2="${(ph / 2).toFixed(1)}" stroke="#10b981" stroke-width="2"/>
            <circle cx="12" cy="${(ph / 2).toFixed(1)}" r="4" fill="#10b981"/>
            <polygon points="${(pw - 10).toFixed(1)},${(ph / 2).toFixed(1)} ${(pw - 20).toFixed(1)},${(ph / 2 - 5).toFixed(1)} ${(pw - 20).toFixed(1)},${(ph / 2 + 5).toFixed(1)}" fill="#10b981"/>`;
    } else if (a.n_flights === 2) {
      g += `<rect x="${xLf.toFixed(1)}" y="${fwPx.toFixed(1)}" width="${wRm.toFixed(1)}" height="${Math.max(4, eyePx).toFixed(1)}" fill="var(--canvas-bg)" stroke="#f59e0b" stroke-width="1.3" stroke-dasharray="4,2"/>`;
      const nt1 = Math.max(1, (a.n_risers_f1 || a.n_risers_per_flight) - 1);
      const nt2 = Math.max(1, (a.n_risers_f2 || a.n_risers_per_flight) - 1);
      for (let i = 0; i <= nt1; i++) {
        const sx = xLf + (i / nt1) * wRm;
        g += `<line x1="${sx.toFixed(1)}" y1="${(fwPx + eyePx).toFixed(1)}" x2="${sx.toFixed(1)}" y2="${ph.toFixed(1)}" stroke="#38bdf8" stroke-width="1.2"/>`;
      }
      for (let i = 0; i <= nt2; i++) {
        const sx = xLf + (i / nt2) * wRm;
        g += `<line x1="${sx.toFixed(1)}" y1="0" x2="${sx.toFixed(1)}" y2="${fwPx.toFixed(1)}" stroke="#fb923c" stroke-width="1.2"/>`;
      }
      const y1 = fwPx + eyePx + fwPx * 0.5, y2 = fwPx * 0.5, xm = xRmEnd + (pw - xRmEnd) * 0.5;
      g += `<polyline points="${(xLf * 0.5).toFixed(1)},${y1.toFixed(1)} ${xm.toFixed(1)},${y1.toFixed(1)} ${xm.toFixed(1)},${y2.toFixed(1)} ${(xLf * 0.5).toFixed(1)},${y2.toFixed(1)}" fill="none" stroke="#10b981" stroke-width="2.2"/>
            <circle cx="${(xLf * 0.5).toFixed(1)}" cy="${y1.toFixed(1)}" r="4.2" fill="#10b981"/>
            <polygon points="${(xLf * 0.5 - 3).toFixed(1)},${y2.toFixed(1)} ${(xLf * 0.5 + 8).toFixed(1)},${(y2 - 5).toFixed(1)} ${(xLf * 0.5 + 8).toFixed(1)},${(y2 + 5).toFixed(1)}" fill="#10b981"/>`;
    } else {
      const lmPx = Math.max(fwPx * 0.85, a.landing_mid_len_m * sc);
      const xMidStart = Math.max(xLf + 12, pw - lmPx);
      const wArm = Math.max(10, xMidStart - xLf);
      g += `<rect x="${xLf.toFixed(1)}" y="${fwPx.toFixed(1)}" width="${wArm.toFixed(1)}" height="${Math.max(8, eyePx).toFixed(1)}" fill="var(--canvas-bg)" stroke="#f59e0b" stroke-width="1.3" stroke-dasharray="4,2"/>`;

      const nt1 = Math.max(1, (a.n_risers_f1 || 6) - 1);
      const nt2 = Math.max(1, (a.n_risers_f2 || 6) - 1);
      const nt3 = Math.max(1, (a.n_risers_f3 || 6) - 1);
      for (let i = 0; i <= nt1; i++) {
        const sx = xLf + (i / nt1) * wArm;
        g += `<line x1="${sx.toFixed(1)}" y1="${(fwPx + eyePx).toFixed(1)}" x2="${sx.toFixed(1)}" y2="${ph.toFixed(1)}" stroke="#38bdf8" stroke-width="1.2"/>`;
      }
      for (let i = 0; i <= nt2; i++) {
        const sy = fwPx + (i / nt2) * eyePx;
        g += `<line x1="${xMidStart.toFixed(1)}" y1="${sy.toFixed(1)}" x2="${pw.toFixed(1)}" y2="${sy.toFixed(1)}" stroke="#a855f7" stroke-width="1.4"/>`;
      }
      for (let i = 0; i <= nt3; i++) {
        const sx = xLf + (i / nt3) * wArm;
        g += `<line x1="${sx.toFixed(1)}" y1="0" x2="${sx.toFixed(1)}" y2="${fwPx.toFixed(1)}" stroke="#fb923c" stroke-width="1.2"/>`;
      }
      const y1 = fwPx + eyePx + fwPx * 0.5, y2 = fwPx * 0.5, xm = xMidStart + (pw - xMidStart) * 0.5;
      g += `<polyline points="${(xLf * 0.5).toFixed(1)},${y1.toFixed(1)} ${xm.toFixed(1)},${y1.toFixed(1)} ${xm.toFixed(1)},${y2.toFixed(1)} ${(xLf * 0.5).toFixed(1)},${y2.toFixed(1)}" fill="none" stroke="#10b981" stroke-width="2.2"/>
            <circle cx="${(xLf * 0.5).toFixed(1)}" cy="${y1.toFixed(1)}" r="4.2" fill="#10b981"/>
            <polygon points="${(xLf * 0.5 - 3).toFixed(1)},${y2.toFixed(1)} ${(xLf * 0.5 + 8).toFixed(1)},${(y2 - 5).toFixed(1)} ${(xLf * 0.5 + 8).toFixed(1)},${(y2 + 5).toFixed(1)}" fill="#10b981"/>`;
    }

    const scaleY = st.flipDirection ? -1 : 1;
    const xf = `translate(${cxP},${cyP}) rotate(${st.rotationDeg}) scale(1,${scaleY}) translate(${(-bpw / 2).toFixed(1)},${(-bph / 2).toFixed(1)})`;

    const ex0 = 338, eyBot = 200, eH = 148, eW = 242;
    const eLf = (a.landing_floor_len_m / L) * eW;
    const eRm = (a.ramp_horiz_len_m / L) * eW;
    const nf1 = a.n_risers_f1 || a.n_risers_per_flight;
    const h1Frac = nf1 / Math.max(1, a.n_risers_total);
    const eyMid1 = eyBot - eH * h1Frac;
    const eyMid2 = a.n_flights === 3 ? (eyBot - eH * ((nf1 + (a.n_risers_f2 || 0)) / Math.max(1, a.n_risers_total))) : eyMid1;
    const eyTop = eyBot - eH;

    let saw1 = `M ${ex0} ${eyBot} L ${(ex0 + eLf).toFixed(1)} ${eyBot}`;
    for (let i = 0; i < nf1; i++) {
      const yStep = eyBot - ((i + 1) / nf1) * (eyBot - eyMid1);
      const xStep = ex0 + eLf + (i / Math.max(1, nf1 - 1)) * eRm;
      const xNext = ex0 + eLf + (Math.min(nf1 - 1, i + 1) / Math.max(1, nf1 - 1)) * eRm;
      saw1 += ` L ${xStep.toFixed(1)} ${yStep.toFixed(1)} L ${xNext.toFixed(1)} ${yStep.toFixed(1)}`;
    }
    saw1 += ` L ${(ex0 + eW).toFixed(1)} ${eyMid1.toFixed(1)}`;

    let secExtra = '';
    if (a.n_flights === 3) {
      secExtra += `<line x1="${(ex0 + eW).toFixed(1)}" y1="${eyMid1.toFixed(1)}" x2="${(ex0 + eW).toFixed(1)}" y2="${eyMid2.toFixed(1)}" stroke="#a855f7" stroke-width="4"/>`;
    }
    if (a.n_flights >= 2) {
      secExtra += `<path d="M ${(ex0 + eW).toFixed(1)} ${eyMid2.toFixed(1)} L ${(ex0 + eLf + eRm).toFixed(1)} ${eyMid2.toFixed(1)} L ${(ex0 + eLf).toFixed(1)} ${eyTop.toFixed(1)} L ${ex0} ${eyTop.toFixed(1)}" fill="none" stroke="#fb923c" stroke-width="3" stroke-dasharray="5,3"/>`;
    }

    return `<svg dir="ltr" viewBox="0 0 605 245">
      <rect width="605" height="245" fill="var(--canvas-bg)"/>
      <text x="${cxP}" y="18" text-anchor="middle" fill="var(--text)" font-size="11" font-weight="800" font-family="Consolas">STAIR ${L.toFixed(2)}×${W.toFixed(2)}m${hasFreeSpace ? ` in ${boxL.toFixed(1)}×${boxW.toFixed(1)}m` : ''} | Rot=${st.rotationDeg}° ${st.flipDirection ? '⇄' : ''}</text>
      <g transform="${xf}">${g}</g>
      <text x="${cxP}" y="236" text-anchor="middle" fill="#38bdf8" font-size="9.5" font-family="Consolas">L_floor=${a.landing_floor_len_m} | Ramp=${a.ramp_horiz_len_m} | L_mid=${a.landing_mid_len_m}m | W_fl=${a.flight_width_m}m</text>
      <line x1="312" y1="14" x2="312" y2="232" stroke="var(--border)" stroke-dasharray="4,4"/>
      <text x="458" y="18" text-anchor="middle" fill="var(--text)" font-size="11" font-weight="800" font-family="Consolas">SECTION (H=${a.story_height_m}m | θ=${a.slope_angle_deg}°)</text>
      <path d="${saw1}" fill="none" stroke="#38bdf8" stroke-width="2.5"/>
      <line x1="${(ex0 + eLf).toFixed(1)}" y1="${(eyBot + 7).toFixed(1)}" x2="${(ex0 + eLf + eRm).toFixed(1)}" y2="${(eyMid1 + 7).toFixed(1)}" stroke="#38bdf8" stroke-width="3"/>
      ${secExtra}
      <text x="458" y="236" text-anchor="middle" fill="#10b981" font-size="9.5" font-family="Consolas">${a.n_risers_total} Risers | h=${a.riser_h_cm}cm, b=${a.tread_b_cm}cm | 2h+b=${a.blondel_2h_plus_b_cm}cm</text>
    </svg>`;
  }

  // =========================================================================
  // ویرایشگر یکپارچه لایه‌های بار مرده + شماتیک زنده نیمرخ دیتیل + سطوح بارگیر ETABS
  // =========================================================================
  function syncFloorLandingFlag(val) {
    if ($('stFloorOutside1')) $('stFloorOutside1').checked = !!val;
    if ($('stLandWithSlab')) $('stLandWithSlab').checked = !!val;
    _lastEditedField = 'reset';
    previewArchitecture(false);
  }

  const _KIND_FA = {
    TREAD_STONE:  { lbl: 'سنگ کف',     col: '#eab308' },
    RISER_STONE:  { lbl: 'سنگ پیشانی', col: '#f59e0b' },
    STEP_INFILL:  { lbl: 'پرکننده پله', col: '#fb923c' },
    SLOPED_LAYER: { lbl: 'دال / لایه', col: '#38bdf8' },
    DECK_RIB:     { lbl: 'چاله عرشه',  col: '#0ea5e9' },
    FLAT_AREA:    { lbl: 'سطحی مستقیم', col: '#a855f7' },
    LANDING_ONLY: { lbl: 'فقط پاگرد',  col: '#10b981' },
  };

  function renderLayersTable() {
    const body = $('tblStLayersBody');
    if (!body) return;
    const mapLoad = new Map();
    if (st.loadPreview && st.loadPreview.ramp_breakdown) {
      for (const r of st.loadPreview.ramp_breakdown) mapLoad.set(r.layer_id, r);
    }

    body.innerHTML = st.layers.map((ly, idx) => {
      const kInfo = _KIND_FA[ly.kind] || { lbl: ly.kind, col: '#94a3b8' };
      const bd = mapLoad.get(ly.id);
      const isFlat = (ly.kind === 'FLAT_AREA');
      const isInfill = (ly.kind === 'STEP_INFILL');
      const thickInput = isFlat || isInfill
        ? `<span style="color:var(--muted);font-size:10.5px;">${isInfill ? 'h/2 خودکار' : 'سطحی'}</span>`
        : `<input type="number" step="0.5" value="${ly.thickness_cm}" class="ltr" style="width:56px;" onchange="StairUI.editLayer(${idx}, 'thickness_cm', Number(this.value))" />`;
      const valInput = isFlat
        ? `<input type="number" step="5" value="${ly.area_load_kg_m2}" class="ltr" style="width:62px;" title="بار سطحی (kg/m²)" onchange="StairUI.editLayer(${idx}, 'area_load_kg_m2', Number(this.value))" />`
        : `<input type="number" step="50" value="${ly.density_kg_m3}" class="ltr" style="width:62px;" title="وزن مخصوص (kg/m³)" onchange="StairUI.editLayer(${idx}, 'density_kg_m3', Number(this.value))" />`;

      return `<tr style="${ly.enabled ? '' : 'opacity:0.45;'}">
        <td class="num" style="font-weight:800;color:${kInfo.col};">${idx + 1}</td>
        <td><input type="checkbox" ${ly.enabled ? 'checked' : ''} onchange="StairUI.editLayer(${idx}, 'enabled', this.checked)" /></td>
        <td><input type="text" value="${ly.name_fa}" style="width:100%;min-width:130px;font-size:11px;" onchange="StairUI.editLayer(${idx}, 'name_fa', this.value)" /></td>
        <td><span class="pill" style="background:${kInfo.col}22;color:${kInfo.col};border:1px solid ${kInfo.col}55;font-size:10px;">${kInfo.lbl}</span></td>
        <td>${thickInput}</td>
        <td>${valInput}</td>
        <td class="ltr" style="font-size:10.5px;color:var(--muted);">${bd ? bd.correction_factor : '-'}</td>
        <td class="num" style="font-weight:800;color:var(--text);">${ly.enabled && bd ? bd.load_kg_m2 : '0'}</td>
        <td><button class="btn btn-sm btn-danger" style="padding:2px 6px;" onclick="StairUI.removeLayer(${idx})" title="حذف لایه">✕</button></td>
      </tr>`;
    }).join('');
  }

  function editLayer(idx, key, val) { if (st.layers[idx]) { st.layers[idx][key] = val; previewArchitecture(false); } }
  function addCustomLayer() {
    st.layers.push({ id: 'custom_' + Date.now(), name_fa: 'لایه اندود / کفسازی اضافی', kind: 'SLOPED_LAYER', thickness_cm: 2.0, density_kg_m3: 2000, area_load_kg_m2: 0, nosing_cm: 0, apply_on_ramp: true, apply_on_landing: true, enabled: true });
    renderLayersTable(); previewArchitecture(false);
  }
  function removeLayer(idx) { st.layers.splice(idx, 1); renderLayersTable(); previewArchitecture(false); }

  function renderLoadingResults(ld) {
    if (!ld) return;
    $('kpiStRampD').textContent = `${ld.ramp_dead_total_kg_m2} kg/m²`;
    $('kpiStLandD').textContent = `${ld.landing_dead_total_kg_m2} kg/m²`;
    $('kpiStLive').textContent = `${ld.live_load_kN_m2} kN/m²`;
    $('kpiStQuStr').textContent = `${ld.q_u_ramp_per_stringer_kN_m} kN/m`;

    const deckNames = { METAL_DECK: 'عرشه فولادی', COMPOSITE: 'کامپوزیت بتنی', JACK_ARCH: 'طاق ضربی', LIGHT_STEEL: 'فلزی سبک' };
    if ($('stDetailDeckBadge')) $('stDetailDeckBadge').textContent = `${deckNames[ld.deck_system] || ld.deck_system} | شمشیری ${ld.stringer_profile_assumed}`;
    if ($('stDeadTotalMini')) $('stDeadTotalMini').textContent = `جمع کل رمپ: ${ld.ramp_dead_total_kg_m2} kg/m² (${ld.ramp_dead_total_kN_m2} kN/m²)`;
    if ($('stSteelWeightNote')) {
      $('stSteelWeightNote').innerHTML = `+ وزن معادل پروفیل‌های شمشیری (<b>${ld.stringer_profile_assumed}</b> + ۱۲٪ متعلقات اتصال): <b class="ltr" style="color:var(--accent);">${ld.ramp_steel_kg_m2} kg/m²</b> در رمپ و <b class="ltr">${ld.landing_steel_kg_m2} kg/m²</b> در پاگرد به جمع فوق اضافه شده است.`;
    }

    renderLayersTable();

    const bar = $('stLoadStackedBar'), leg = $('stLoadLegend');
    if (bar && leg && ld.ramp_breakdown) {
      const palette = ['#eab308', '#f59e0b', '#fb923c', '#38bdf8', '#0ea5e9', '#a855f7', '#ec4899', '#10b981'];
      const tot = Math.max(1, ld.ramp_dead_total_kg_m2);
      bar.innerHTML = ld.ramp_breakdown.map((r, i) => {
        const pct = Math.max(2, (r.load_kg_m2 / tot) * 100);
        const col = palette[i % palette.length];
        return `<div style="width:${pct.toFixed(1)}%;background:${col};height:100%;" title="${r.name_fa}: ${r.load_kg_m2} kg/m² (${pct.toFixed(0)}%)"></div>`;
      }).join('');
      leg.innerHTML = ld.ramp_breakdown.map((r, i) => {
        const pct = Math.round((r.load_kg_m2 / tot) * 100);
        const col = palette[i % palette.length];
        return `<span style="display:inline-flex;align-items:center;gap:4px;"><span style="width:8px;height:8px;border-radius:2px;background:${col};display:inline-block;"></span>${r.name_fa.split('(')[0].trim()} (${pct}%)</span>`;
      }).join('');
    }

    if ($('stDetailSectionSvg') && st.archPreview) {
      $('stDetailSectionSvg').innerHTML = _drawDetailSectionSvg(st.archPreview, ld);
    }
    if ($('stEtabsTribSvg') && st.archPreview) {
      $('stEtabsTribSvg').innerHTML = _drawEtabsTributarySvg(st.archPreview, ld);
    }

    $('tblStSupportsEtabs').innerHTML = (ld.supports || []).map((s) => `<tr>
      <td class="ltr" style="font-weight:700;">${s.support_id}</td><td>${s.title_fa}</td>
      <td class="num">${s.tributary_area_m2} m²</td>
      <td class="num">${s.dead_point_kN} / ${s.live_point_kN}</td>
      <td class="num" style="color:var(--accent);font-weight:700;">${s.dead_line_kN_m} / ${s.live_line_kN_m}</td>
      <td style="font-size:10.5px;color:var(--muted);">${s.etabs_note}</td>
    </tr>`).join('');
  }

  // رسم مهندسی و تراز نیمرخ لایه‌های پله (بردار عمود دقیق + Auto-Fit + شماره‌گذاری دایره‌ای مطابق جدول)
  function _drawDetailSectionSvg(arch, ld) {
    const idxMap = new Map();
    st.layers.forEach((l, i) => idxMap.set(l.id, i + 1));
    const active = st.layers.filter((l) => l.enabled);
    const has = (k) => active.find((l) => l.kind === k);
    const lTread = has('TREAD_STONE');
    const lRiser = has('RISER_STONE');
    const lInfill = has('STEP_INFILL');
    const slopedLayers = active.filter((l) => l.kind === 'SLOPED_LAYER');
    const lSlab = slopedLayers.reduce((a, b) => (!a || b.thickness_cm > a.thickness_cm ? b : a), null);
    const totalSlopedCm = slopedLayers.reduce((acc, l) => acc + (Number(l.thickness_cm) || 0), 0);
    const isLight = (ld.deck_system === 'LIGHT_STEEL');
    const isJack = (ld.deck_system === 'JACK_ARCH');
    const isComp = (ld.deck_system === 'COMPOSITE');
    const isDeck = (ld.deck_system === 'METAL_DECK');
    const lRib = isDeck ? has('DECK_RIB') : null;
    const lCeil = active.find((l) => l.kind === 'FLAT_AREA' && l.area_load_kg_m2 >= 20);

    const W_VB = 480, H_VB = 265;
    const deg = Math.max(24, Math.min(42, Number(arch.slope_angle_deg) || 33));
    const th = deg * Math.PI / 180;
    const c = Math.cos(th), s = Math.sin(th);

    // بردار یکه رمپ (پایین-چپ به بالا-راست) و بردار عمود دقیق ۹۰ درجه به سمت زیر دال (Y در SVG رو به پایین است)
    const ux = c, uy = -s;
    const nx = s, ny = c;

    const stepW = 60;
    const stepH = stepW * Math.tan(th);
    const slabT = isLight ? 7 : Math.max(14, Math.min(30, (totalSlopedCm || (lSlab ? lSlab.thickness_cm : 10)) * 1.75));
    const ribT = lRib ? Math.max(8, Math.min(14, lRib.thickness_cm * 1.25)) : 0;
    const strH = 26;
    const flgT = 4.2;
    const ceilOff = lCeil ? 9 : 0;
    const totPerp = slabT + ribT + strH + ceilOff;

    const pBot = [-16 * ux, -16 * uy];
    const pTop = [3 * stepW, -3 * stepH];
    const pLand = [pTop[0] + 64, pTop[1]];
    const off = (pt, d) => [pt[0] + nx * d, pt[1] + ny * d];

    // محاسبه Bounding Box واقعی کل المان‌ها برای وسط‌چینی ۱۰۰٪ داخل کادر بدون بیرون‌زدگی
    const allPts = [pBot, pTop, pLand, off(pBot, totPerp), off(pTop, totPerp), [pLand[0], pLand[1] + totPerp / c]];
    for (let i = 0; i < 3; i++) {
      const sx = i * stepW, sy = -i * stepH;
      allPts.push([sx - 12, sy - stepH - 12], [sx + stepW, sy - stepH - 12], [sx, sy]);
    }
    const minX = Math.min(...allPts.map((p) => p[0]));
    const maxX = Math.max(...allPts.map((p) => p[0]));
    const minY = Math.min(...allPts.map((p) => p[1]));
    const maxY = Math.max(...allPts.map((p) => p[1]));

    const availW = W_VB - 110;
    const availH = H_VB - 64;
    const sc = Math.min(1.05, availW / Math.max(1, maxX - minX), availH / Math.max(1, maxY - minY));
    const tx = W_VB * 0.49 - 0.5 * (minX + maxX) * sc;
    const ty = 22 + availH * 0.50 - 0.5 * (minY + maxY) * sc;
    const P = (pt) => [pt[0] * sc + tx, pt[1] * sc + ty];
    const fmt = (arr) => arr.map((q) => `${q[0].toFixed(1)},${q[1].toFixed(1)}`).join(' ');

    let body = '';
// ۱) دال بتن / طاق ضربی / ورق آجدار
    const dVert = slabT / c;
    const pCornerBot = [pTop[0] + slabT * Math.tan(th / 2), pTop[1] + dVert];
    const slabPoly = [P(pBot), P(pTop), P(pLand), P([pLand[0], pLand[1] + dVert]), P(pCornerBot), P(off(pBot, slabT))];
    const slabFill = isLight ? 'rgba(148,163,184,0.45)' : (isJack ? 'rgba(194,65,12,0.38)' : 'rgba(56,189,248,0.26)');
    const slabStroke = isLight ? '#cbd5e1' : (isJack ? '#f97316' : '#38bdf8');
    body += `<polygon points="${fmt(slabPoly)}" fill="${slabFill}" stroke="${slabStroke}" stroke-width="1.8" stroke-linejoin="round"/>`;

    // ۲) جزئیات اختصاصی هر سیستم سقف پله
    if (lRib) {
      const nW = 8;
      let dPath = '';
      for (let i = 0; i < nW; i++) {
        const lerpR = (t, dp) => P([pBot[0] + (pTop[0] - pBot[0]) * t + nx * dp, pBot[1] + (pTop[1] - pBot[1]) * t + ny * dp]);
        const q0 = lerpR(i / nW, slabT);
        const q1 = lerpR((i + 0.30) / nW, slabT + ribT);
        const q2 = lerpR((i + 0.70) / nW, slabT + ribT);
        const q3 = lerpR((i + 1.0) / nW, slabT);
        dPath += (i === 0 ? `M ${q0[0].toFixed(1)} ${q0[1].toFixed(1)}` : '') + ` L ${q1[0].toFixed(1)} ${q1[1].toFixed(1)} L ${q2[0].toFixed(1)} ${q2[1].toFixed(1)} L ${q3[0].toFixed(1)} ${q3[1].toFixed(1)}`;
      }
      body += `<path d="${dPath}" fill="rgba(14,165,233,0.18)" stroke="#ef4444" stroke-width="2" stroke-linejoin="round"/>`;
    } else if (isComp) {
      const m1 = P(off(pBot, slabT * 0.55)), m2 = P(off(pTop, slabT * 0.55));
      body += `<line x1="${m1[0].toFixed(1)}" y1="${m1[1].toFixed(1)}" x2="${m2[0].toFixed(1)}" y2="${m2[1].toFixed(1)}" stroke="#e2e8f0" stroke-width="1.4" stroke-dasharray="5,3"/>`;
      for (let i = 0; i < 6; i++) {
        const t = (i + 0.5) / 6;
        const bPt = P([pBot[0] + (pTop[0] - pBot[0]) * t + nx * slabT, pBot[1] + (pTop[1] - pBot[1]) * t + ny * slabT]);
        const tPt = P([pBot[0] + (pTop[0] - pBot[0]) * t + nx * (slabT * 0.35), pBot[1] + (pTop[1] - pBot[1]) * t + ny * (slabT * 0.35)]);
        body += `<line x1="${bPt[0].toFixed(1)}" y1="${bPt[1].toFixed(1)}" x2="${tPt[0].toFixed(1)}" y2="${tPt[1].toFixed(1)}" stroke="#fde047" stroke-width="2.2"/><circle cx="${tPt[0].toFixed(1)}" cy="${tPt[1].toFixed(1)}" r="2" fill="#fde047"/>`;
      }
    } else if (isJack) {
      for (let i = 1; i < 10; i++) {
        const t = i / 10;
        const j1 = P([pBot[0] + (pTop[0] - pBot[0]) * t + nx * 2, pBot[1] + (pTop[1] - pBot[1]) * t + ny * 2]);
        const j2 = P([pBot[0] + (pTop[0] - pBot[0]) * t + nx * (slabT - 4), pBot[1] + (pTop[1] - pBot[1]) * t + ny * (slabT - 4)]);
        body += `<line x1="${j1[0].toFixed(1)}" y1="${j1[1].toFixed(1)}" x2="${j2[0].toFixed(1)}" y2="${j2[1].toFixed(1)}" stroke="#fed7aa" stroke-width="1.2" opacity="0.8"/>`;
      }
      const g1 = P(off(pBot, slabT - 2)), g2 = P(off(pTop, slabT - 2));
      body += `<line x1="${g1[0].toFixed(1)}" y1="${g1[1].toFixed(1)}" x2="${g2[0].toFixed(1)}" y2="${g2[1].toFixed(1)}" stroke="#f8fafc" stroke-width="3.2"/>`;
    }

    // ۳) پروفیل فولادی شمشیری IPE (جان + بال بالا و پایین با گوشه شکستگی Z)
    const dStr0 = slabT + ribT;
    const dStr1 = dStr0 + strH;
    const stTopL = off(pBot, dStr0), stBotL = off(pBot, dStr1), stBotR = off(pTop, dStr1);
    const landStrTopY = pTop[1] + dStr0 / c;
    const landStrBotY = pTop[1] + dStr1 / c;
    const kinkTop = [pTop[0] + dStr0 * Math.tan(th / 2), landStrTopY];
    const kinkBot = [pTop[0] + dStr1 * Math.tan(th / 2), landStrBotY];

    const webPoly = [P(stTopL), P(kinkTop), P([pLand[0], landStrTopY]), P([pLand[0], landStrBotY]), P(kinkBot), P(stBotL)];
    body += `<polygon points="${fmt(webPoly)}" fill="rgba(30,58,138,0.52)" stroke="#60a5fa" stroke-width="1.6" stroke-linejoin="round"/>`;
    body += `<polygon points="${fmt([P(stTopL), P(kinkTop), P(off(kinkTop, flgT)), P(off(stTopL, flgT))])}" fill="#3b82f6" opacity="0.88"/>`;
    body += `<polygon points="${fmt([P(off(stBotL, -flgT)), P(off(kinkBot, -flgT)), P(kinkBot), P(stBotL)])}" fill="#3b82f6" opacity="0.88"/>`;

    const mStr = P([0.5 * (stTopL[0] + stBotR[0]), 0.5 * (stTopL[1] + stBotR[1])]);
    body += `<text x="${mStr[0].toFixed(1)}" y="${(mStr[1] + 3).toFixed(1)}" text-anchor="middle" fill="#f8fafc" font-size="9.5" font-weight="800" font-family="Consolas" transform="rotate(${(-deg).toFixed(1)} ${mStr[0].toFixed(1)} ${mStr[1].toFixed(1)})">${ld.stringer_profile_assumed}</text>`;

    // ۴) سقف کاذب زیر شمشیری
    if (lCeil) {
      const cA = P(off(pBot, dStr1 + 7)), cB = P(off(kinkBot, 7)), cC = P([pLand[0], landStrBotY + 7]);
      body += `<polyline points="${fmt([cA, cB, cC])}" fill="none" stroke="#a855f7" stroke-width="2.6" stroke-dasharray="6,3"/>`;
    }

    // ۵) مثلث‌های پرکننده پله + سنگ پیشانی + سنگ کف + سنگ پاگرد
    const tSt = lTread ? Math.max(4.5, Math.min(9.5, lTread.thickness_cm * 2.1)) : 0;
    const tRs = lRiser ? Math.max(3.2, Math.min(6.5, lRiser.thickness_cm * 2.1)) : 0;
    for (let i = 0; i < 3; i++) {
      const sx = i * stepW, sy = -i * stepH;
      if (lInfill) {
        body += `<polygon points="${fmt([P([sx, sy]), P([sx, sy - stepH]), P([sx + stepW, sy - stepH])])}" fill="rgba(251,146,60,0.34)" stroke="#fb923c" stroke-width="1.2"/>`;
      }
      if (lRiser) {
        body += `<polygon points="${fmt([P([sx - tRs, sy - stepH]), P([sx, sy - stepH]), P([sx, sy]), P([sx - tRs, sy])])}" fill="#f59e0b" stroke="#78350f" stroke-width="0.8"/>`;
      }
      if (lTread) {
        const nos = 5.5;
        body += `<polygon points="${fmt([P([sx - tRs - nos, sy - stepH - tSt]), P([sx + stepW, sy - stepH - tSt]), P([sx + stepW, sy - stepH]), P([sx - tRs - nos, sy - stepH])])}" fill="#eab308" stroke="#713f12" stroke-width="0.9"/>`;
      }
    }
    if (lTread) {
      body += `<polygon points="${fmt([P([pTop[0], pTop[1] - tSt]), P([pLand[0], pLand[1] - tSt]), P(pLand), P(pTop)])}" fill="#eab308" stroke="#713f12" stroke-width="0.9"/>`;
    }

    // ۶) شماره‌های دایره‌ای مهندسی با خط راهنما (منطبق با ستون # جدول لایه‌ها)
    const addCallout = (num, targetPt, badgePt, col) => {
      if (!num) return '';
      const tp = P(targetPt), bp = P(badgePt);
      return `<line x1="${tp[0].toFixed(1)}" y1="${tp[1].toFixed(1)}" x2="${bp[0].toFixed(1)}" y2="${bp[1].toFixed(1)}" stroke="${col}" stroke-width="1.2" stroke-dasharray="3,2"/>
              <circle cx="${tp[0].toFixed(1)}" cy="${tp[1].toFixed(1)}" r="2.6" fill="${col}"/>
              <circle cx="${bp[0].toFixed(1)}" cy="${bp[1].toFixed(1)}" r="8.5" fill="#0f172a" stroke="${col}" stroke-width="1.7"/>
              <text x="${bp[0].toFixed(1)}" y="${(bp[1] + 3.2).toFixed(1)}" text-anchor="middle" fill="${col}" font-size="9.5" font-weight="800" font-family="Consolas">${num}</text>`;
    };

    if (lTread)  body += addCallout(idxMap.get(lTread.id),  [stepW * 1.4, -2 * stepH - tSt * 0.5], [stepW * 0.7, -2.9 * stepH - 12], '#eab308');
    if (lRiser)  body += addCallout(idxMap.get(lRiser.id),  [stepW - tRs * 0.5, -1.5 * stepH],     [stepW * 0.15, -2.0 * stepH - 16], '#f59e0b');
    if (lInfill) body += addCallout(idxMap.get(lInfill.id), [stepW * 0.35, -0.65 * stepH],         [-28, -1.05 * stepH], '#fb923c');
    if (lSlab)   body += addCallout(idxMap.get(lSlab.id),   [pLand[0] - 22, pLand[1] + dVert * 0.5], [pLand[0] + 24, pLand[1] + dVert * 0.5 - 6], '#38bdf8');
    if (lRib)    body += addCallout(idxMap.get(lRib.id),    off([2.2 * stepW, -2.2 * stepH], slabT + ribT * 0.6), off([2.4 * stepW, -2.4 * stepH], dStr1 + 26), '#ef4444');
    if (lCeil)   body += addCallout(idxMap.get(lCeil.id),   off([1.2 * stepW, -1.2 * stepH], dStr1 + 7), off([1.3 * stepW, -1.3 * stepH], dStr1 + 32), '#a855f7');

    // ۷) نوار مشخصات وسط‌چین پایین با dir="ltr" قطعی
    return `<svg dir="ltr" viewBox="0 0 ${W_VB} ${H_VB}" style="width:100%;height:100%;">
      <rect width="${W_VB}" height="${H_VB}" fill="var(--canvas-bg)"/>
      ${body}
      <rect x="14" y="${H_VB - 24}" width="${W_VB - 28}" height="20" rx="5" fill="rgba(15,23,42,0.72)" stroke="var(--border)" stroke-width="1"/>
      <text x="${W_VB / 2}" y="${H_VB - 11}" text-anchor="middle" fill="#10b981" font-size="10.2" font-weight="800" font-family="Consolas">θ = ${deg.toFixed(1)}°  |  1/cosθ = ${arch.inv_cos_theta}  |  h×b = ${arch.riser_h_cm}×${arch.tread_b_cm} cm  |  D_ramp = ${ld.ramp_dead_total_kg_m2} kg/m²</text>
    </svg>`;
  }

  function _drawEtabsTributarySvg(arch, ld) {
    const s1 = ld.supports[0], s2 = ld.supports[1];
    return `<svg dir="ltr" viewBox="0 0 360 142">
      <rect width="360" height="142" fill="var(--canvas-bg)"/>
      <rect x="44" y="26" width="132" height="86" fill="rgba(56,189,248,0.22)" stroke="#38bdf8" stroke-width="1.8"/>
      <rect x="176" y="26" width="140" height="86" fill="rgba(249,115,22,0.22)" stroke="#f97316" stroke-width="1.8"/>
      <line x1="44" y1="22" x2="44" y2="116" stroke="#38bdf8" stroke-width="5"/>
      <line x1="316" y1="22" x2="316" y2="116" stroke="#f97316" stroke-width="5"/>
      <line x1="176" y1="22" x2="176" y2="116" stroke="#94a3b8" stroke-dasharray="4,3"/>
      <text x="110" y="64" text-anchor="middle" fill="#38bdf8" font-size="10.5" font-weight="800" font-family="Consolas">SUP-FLOOR</text>
      <text x="110" y="81" text-anchor="middle" fill="var(--text)" font-size="9.5" font-family="Consolas">${s1 ? `D=${s1.dead_line_kN_m} | L=${s1.live_line_kN_m} kN/m` : '-'}</text>
      <text x="246" y="64" text-anchor="middle" fill="#fb923c" font-size="10.5" font-weight="800" font-family="Consolas">SUP-MID</text>
      <text x="246" y="81" text-anchor="middle" fill="var(--text)" font-size="9.5" font-family="Consolas">${s2 ? `D=${s2.dead_line_kN_m} | L=${s2.live_line_kN_m} kN/m` : '-'}</text>
      <text x="180" y="133" text-anchor="middle" fill="var(--muted)" font-size="9.5" font-family="Consolas">Tributary Areas on W=${arch.used_width_m || arch.box_width_clear_m}m (ETABS)</text>
    </svg>`;
  }


  async function confirmAndRunFullDesign() {
    st.confirmed = true;
    const cfg = _collectConfig();
    cfg.stair_id = st.activeStairId || 'STAIR-1';
    cfg.story_start = $('stStoryStart') ? $('stStoryStart').value : 'ALL';
    cfg.story_end = $('stStoryEnd') ? $('stStoryEnd').value : 'ALL';
    const pkg = await _api('run_staircase_design', [cfg], 'در حال اجرای طراحی کامل راهپله...');
    if (!pkg) return;
    st.pkg = pkg;
    st.archPreview = pkg.architecture;
    st.loadPreview = pkg.loading;
    _syncFieldsFromArch(pkg.architecture);
    renderArchitecturePreview();
    renderLoadingResults(pkg.loading);
    renderStructuralTab(pkg);
    renderConnectionsTab(pkg);

    const badge = $('stOverallBadge');
    if (badge) {
      badge.textContent = pkg.all_checks_ok ? `✔ طراحی کامل شد (${pkg.stringer.profile_name}) — OK` : `⚠ نیازمند بازنگری (${pkg.stringer.profile_name})`;
      badge.className = 'pill ' + (pkg.all_checks_ok ? 'ok' : 'warn');
    }
    await refreshStaircasesList();
    _toast(`طراحی راهپله کامل شد! شمشیری: ${pkg.stringer.profile_name} | تیر پاگرد: ${pkg.landing_beam.profile_name}`);
  }

  function renderStructuralTab(pkg) {
    const s = pkg.stringer, lb = pkg.landing_beam;
    $('kpiStProf').textContent = s.profile_name;
    $('kpiStMu').textContent = `${s.mu_max_kNm} kN·m`;
    $('kpiStVu').textContent = `${s.vu_max_kN} kN`;
    $('kpiStLandProf').textContent = lb.profile_name;
    $('kpiStMaxDcr').textContent = s.max_dcr;

    $('stLtbCompareBox').innerHTML = `
      <div><b>حالت ۱ — مهارنشده (Lb = ${s.ltb_unbraced.lb_cm} cm):</b> Lp=${s.ltb_unbraced.lp_cm}cm | Lr=${s.ltb_unbraced.lr_cm}cm | Cb=${s.ltb_unbraced.cb} | φMn = <b>${s.ltb_unbraced.phi_mn_kNm} kN·m</b> (D/C = ${s.ltb_unbraced.dcr}) ${s.ltb_unbraced.is_ok ? '<span class="pill ok">OK</span>' : '<span class="pill bad">NG</span>'}</div>
      <div><b>حالت ۲ — مهارشده در دو سر رمپ (Lb = ${s.ltb_kink_braced.lb_cm} cm):</b> φMn = <b>${s.ltb_kink_braced.phi_mn_kNm} kN·m</b> (D/C = ${s.ltb_kink_braced.dcr}) ${s.ltb_kink_braced.is_ok ? '<span class="pill ok">OK</span>' : '<span class="pill bad">NG</span>'}</div>
      <div><b>ورق تقویتی گوشه شکستگی Z:</b> ${s.kink_plate.plate_needed ? `دوطرفه 2×PL(${s.kink_plate.plate_height_mm}×${s.kink_plate.plate_length_mm}×${s.kink_plate.plate_thickness_mm}mm) با جوش aw=${s.kink_plate.weld_aw_mm}mm | F_kick = ${s.kink_plate.f_kick_kN} kN` : 'نیاز ندارد'}</div>
      <div><b>تیر نیم‌طبقه (پاگرد میانی):</b> مقطع <b>${lb.profile_name}</b> (دهانه ${lb.span_m}m) | Mu=${lb.mu_max_kNm} ≤ φMn=${lb.phi_mn_kNm} kN·m | Vu=${lb.vu_max_kN} kN | ΔL=${lb.delta_live_mm}/${lb.delta_live_limit_mm}mm</div>
      ${(s.warnings && s.warnings.length) ? `<div style="color:var(--warn);margin-top:4px;">⚠ ${s.warnings.join(' | ')}</div>` : ''}
    `;

    $('tblStStructChecks').innerHTML = [...(s.checks || []), ...(lb.checks || [])].map((c) => `<tr>
      <td>${c.name}</td><td class="ltr">${c.clause}</td>
      <td class="num">${c.demand}</td><td class="num">${c.capacity} ${c.unit}</td>
      <td class="num">${c.dcr}</td>
      <td>${c.is_ok ? '<span class="pill ok">OK</span>' : '<span class="pill bad">NG</span>'}</td>
    </tr>`).join('');

    if ($('stDiagramsSvg')) $('stDiagramsSvg').innerHTML = _drawBeamDiagramsSvg(s);
    const tw = $('stStoryTypesWrap'), tb = $('tblStStoryTypes'), sT = pkg.story_types || [];
    if (tw && tb) {
      tw.style.display = sT.length ? 'block' : 'none';
      const layFa = { ONE_FLIGHT: 'یک‌رمپه', TWO_FLIGHT: 'دورمپه', THREE_FLIGHT: 'سه‌رمپه' };
      tb.innerHTML = sT.map((t) => `<tr><td class="ltr" style="font-weight:800;color:var(--accent);">${t.type_id}</td><td class="ltr">${(t.stories||['-'])[0]}..${(t.stories||['-']).slice(-1)[0]} (${t.story_count})</td><td class="num">${t.height_min_m.toFixed(2)}-${t.height_max_m.toFixed(2)}</td><td>${layFa[t.stair_layout]||t.stair_layout}</td><td class="num">${t.n_risers_total} (${t.riser_h_cm}×${t.tread_b_cm})</td><td class="ltr"><b>${t.stringer_profile}</b></td><td class="ltr">${t.landing_beam_profile}</td><td class="num">${t.max_dcr}</td><td>${t.is_ok?'<span class="pill ok">OK</span>':'<span class="pill warn">CHECK</span>'}</td></tr>`).join('');
    }
  }

  function _drawBeamDiagramsSvg(s) {
    const xs = s.diagram_x_m || [], vs = s.diagram_v_kN || [], ms = s.diagram_m_kNm || [];
    if (xs.length < 3) return '';
    const L = Math.max(0.5, s.total_span_L_m);
    const maxV = Math.max(1, ...vs.map((v) => Math.abs(v)));
    const maxM = Math.max(1, ...ms.map((m) => Math.abs(m)));
    const mkPoly = (vals, x0, yMid, w, hHalf, maxVal, closeY) =>
      `${x0},${closeY} ` + xs.map((x, i) => `${(x0 + (x / L) * w).toFixed(1)},${(yMid - (vals[i] / maxVal) * hHalf).toFixed(1)}`).join(' ') + ` ${(x0 + w).toFixed(1)},${closeY}`;

    return `<svg dir="ltr" viewBox="0 0 640 215">
      <rect width="640" height="215" fill="var(--canvas-bg)"/>
      <text x="160" y="18" text-anchor="middle" fill="#38bdf8" font-size="11" font-weight="800" font-family="Consolas">Shear Diagram V(x) — Vu,max = ${s.vu_max_kN} kN</text>
      <line x1="25" y1="112" x2="295" y2="112" stroke="#64748b" stroke-width="1.2"/>
      <polygon points="${mkPoly(vs, 25, 112, 270, 68, maxV, 112)}" fill="rgba(56,189,248,0.28)" stroke="#38bdf8" stroke-width="2"/>
      <text x="28" y="38" fill="#38bdf8" font-size="9.5" font-family="Consolas">+${s.r_left_u_kN} kN</text>
      <text x="292" y="196" text-anchor="end" fill="#38bdf8" font-size="9.5" font-family="Consolas">-${s.r_right_u_kN} kN</text>
      <line x1="320" y1="12" x2="320" y2="205" stroke="var(--border)" stroke-dasharray="4,4"/>
      <text x="480" y="18" text-anchor="middle" fill="#f97316" font-size="11" font-weight="800" font-family="Consolas">Moment Diagram M(x) — Mu,max = ${s.mu_max_kNm} kN·m</text>
      <line x1="345" y1="45" x2="615" y2="45" stroke="#64748b" stroke-width="1.2"/>
      <polygon points="${mkPoly(ms.map((m) => -m), 345, 45, 270, 128, maxM, 45)}" fill="rgba(249,115,22,0.26)" stroke="#f97316" stroke-width="2.2"/>
      <text x="480" y="194" text-anchor="middle" fill="#f97316" font-size="9.8" font-weight="700" font-family="Consolas">M_max = ${s.mu_max_kNm} kN·m @ x=${s.x_mmax_m}m | ΔL = ${s.delta_live_mm}mm</text>
    </svg>`;
  }

  function selectConnView(viewKey, btnEl = null) {
    st.activeViewKey = viewKey;
    if (btnEl) {
      btnEl.parentElement.querySelectorAll('.btn').forEach((b) => b.classList.remove('btn-primary'));
      btnEl.classList.add('btn-primary');
    }
    if (st.pkg) renderConnectionsTab(st.pkg);
  }

  function renderConnectionsTab(pkg) {
    const c = pkg.connections, k = st.activeViewKey;
    let detailObj = c.detail1_double_angle, descHtml = '';
    if (k === 'FULL') {
      descHtml = `<div><b>نمای کل دستگاه پله (${pkg.architecture.stair_layout}):</b> ${pkg.architecture.n_risers_total} پله | شمشیری <b>${pkg.stringer.profile_name}</b> | تیر پاگرد <b>${pkg.landing_beam.profile_name}</b> | سیستم اتصال: <b>${pkg.config.seismic_isolation_p6 ? ('جداسازی لغزشی لوبیایی پیوست ۶ (' + pkg.architecture.seismic_gap_p6_mm + 'mm)') : 'همه اتصالات مفصلی متعارف (فولادی)'}</b> | Ru طرح اتصال: <b>${c.ru_stringer_design_kN || pkg.stringer.vu_max_kN} kN</b></div>`;
    } else if (k === 'D1') {
      const d = c.detail1_double_angle; detailObj = d;
      descHtml = `<div><b>${d.conn_code}:</b> دو نبشی <b>2×${d.angle_profile} (L=${d.angle_length_mm}mm)</b> | جوش A (برش+پیچش): fur=${d.fur_a_N_mm} N/mm ⇒ <b>aw=${d.aw_a_sel_mm}mm</b> | جوش B (برش+خمش): qur=${d.qur_b_N_mm} N/mm ⇒ <b>aw=${d.aw_b_sel_mm}mm</b></div>`;
    } else if (k === 'D2') {
      const d = c.detail2_box_skew; detailObj = d;
      descHtml = `<div><b>${d.conn_code}:</b> زاویه <b>${d.slope_angle_deg}°</b> | Vu=${d.vu_kN}, Nu=${d.nu_axial_kN} kN | نبشی <b>2×${d.angle_profile} (L_skew=${d.angle_length_skew_mm}mm)</b> با جوش <b>aw=${d.weld_aw_mm}mm</b></div>`;
    } else if (k === 'D4') {
      const d = c.detail4_shear_wall; detailObj = d;
      descHtml = `<div><b>${d.conn_code}:</b> صفحه <b>PL ${d.plate_h_mm}×${d.plate_w_mm}×${d.plate_t_mm}mm</b> | ${d.anchor_type_note} | جان <b>${d.web_angles}</b> + نشیمن <b>${d.seat_angle}</b></div>`;
    } else if (k === 'FOOT') {
      const d = c.detail_footing; detailObj = d;
      descHtml = `<div><b>${d.conn_code}:</b> صفحه ستون <b>PL ${d.plate_l_mm}×${d.plate_b_mm}×${d.plate_t_mm}mm</b> | ${d.anchor_count}×M${d.anchor_diam_mm} | fp=${d.bearing_stress_mpa}/${d.bearing_capacity_mpa} MPa</div>`;
    } else if (k === 'P6') {
      const d = c.detail_p6_sliding; detailObj = d;
      descHtml = d.is_active ? `<div><b>${d.conn_code}:</b> درز جداسازی <b>${d.seismic_gap_mm}mm</b> | سوراخ لوبیایی <b>L=${d.slot_length_mm}mm</b> | نشیمن ایمن <b>${d.seat_bearing_len_mm}mm</b></div>` : `<div><b>${d.conn_code}:</b> <span style="color:#4ade80;">${d.title_fa}</span> — ${d.pad_material_note}</div>`;
    }

    $('stConnSummaryBox').innerHTML = descHtml;
    $('tblStConnChecks').innerHTML = (detailObj.checks || []).map((ck) => `<tr>
      <td>${ck.name}</td><td class="ltr">${ck.clause}</td>
      <td class="num">${ck.demand}</td><td class="num">${ck.capacity} ${ck.unit}</td>
      <td class="num">${ck.dcr}</td>
      <td>${ck.is_ok ? '<span class="pill ok">OK</span>' : '<span class="pill bad">NG</span>'}</td>
    </tr>`).join('');

    if (window.Stair3D && typeof window.Stair3D.show === 'function') {
      window.Stair3D.show('stairViewBox', pkg, k);
    } else if (typeof ThreeViewers !== 'undefined') {
      ThreeViewers.show2DZoomable('stairViewBox', _drawArchPlanElevSvg(pkg.architecture));
    }
  }

  async function exportWord() {
    if (!st.pkg) {
      await confirmAndRunFullDesign();
      if (!st.pkg) return;
    }
    const d = await _api('export_staircase_word_dialog', [], 'در حال تولید دفترچه محاسبات Word راهپله (OMML + نمودارها)...');
    if (d && !d.cancelled) _toast(`دفترچه محاسبات راهپله ذخیره شد: ${d.path}`);
  }

  async function exportDxf() {
    if (!st.pkg) {
      await confirmAndRunFullDesign();
      if (!st.pkg) return;
    }
    const d = await _api('export_staircase_dxf_dialog', [], 'در حال تولید نقشه‌های اجرایی AutoCAD راهپله (شیت‌های S-08A و S-08B)...');
    if (d && !d.cancelled) _toast(`نقشه اتوکد راهپله (${d.sheets || 3} شیت A1) ذخیره شد: ${d.path}`);
  }

  return {
    onPageOpen, openPlanModal, closePlanModal, setPickTool, zoomPlanModal, resetPlanModal,
    loadPlan, loadDefaultLayers, extractSelectedBox, rotateStair, flipStair,
    onParamChanged, resetAutoDims, previewArchitecture, editLayer, addCustomLayer, removeLayer,
    syncFloorLandingFlag, confirmAndRunFullDesign, exportWord, exportDxf, selectConnView,
    selectStaircase, addNewStaircase, deleteActiveStaircase, saveStairMeta, refreshStaircasesList,
  };
})();