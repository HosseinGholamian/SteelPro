/* ui_web/assets/simple_ui.js
 * کنترلر کامل زیرتب «اتصالات مفصلی جوشی» در منوی ۳ (SteelConnPro v2.0)
 * شامل:
 *   - طراحی و تیپ‌بندی خودکار کل انتهاهای مفصلی مدل ETABS (تیر-ستون، تیر-تیر بریده‌شده و مورب)
 *   - ادغام دستی (Merge) تیپ‌ها و جدول فیلتردار
 *   - رسم ۲بعدی مهندسی تمام ۶ تیپ اتصال مفصلی (مطابق مبحث دهم مقررات ملی ساختمان و AISC 360) با اتصال مستقیم به Simple3D در گام ۲-ب
 */

window.SimpleUI = (() => {
  const $ = (id) => document.getElementById(id);

  const st = {
    summary: null,
    types: [],
    selectedTypeId: null,
    mergeIds: new Set(),
  };

  function _setBusy(busy, msg) {
    const ind = $('busyIndicator');
    const txt = $('busyText');
    if (ind) ind.classList.toggle('busy', !!busy);
    if (txt && msg) txt.textContent = msg;
  }

  function _toast(msg, kind = 'ok') {
    const box = $('toastBox');
    if (!box) return;
    box.textContent = msg;
    box.className = 'toast show ' + (kind === 'err' ? 'err' : 'ok');
    clearTimeout(box._t);
    box._t = setTimeout(() => box.classList.remove('show'), 4200);
  }

  async function _api(method, args = [], busyMsg = 'در حال پردازش اتصالات مفصلی...') {
    if (!window.pywebview || !window.pywebview.api) {
      _toast('ارتباط با هسته پایتون برقرار نیست.', 'err');
      return null;
    }
    _setBusy(true, busyMsg);
    try {
      const res = await window.pywebview.api[method](...args);
      if (!res || !res.ok) {
        _toast((res && res.error) ? res.error : 'خطا در اجرای طراحی اتصالات مفصلی', 'err');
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

  function _collectConfig() {
    const grade = $('simpSteel') ? $('simpSteel').value : 'ST37';
    const isSt52 = grade === 'ST52';
    const platesRaw = ($('desPlates') ? $('desPlates').value : '6,8,10,12,15,20,25,30,35,40')
      .split(',')
      .map((x) => parseFloat(x.trim()))
      .filter((x) => Number.isFinite(x) && x > 0);
    return {
      strategy_beam_to_col: $('simpStratCol') ? $('simpStratCol').value : 'AUTO',
      strategy_beam_to_beam: $('simpStratBeam') ? $('simpStratBeam').value : 'AUTO',
      strategy_skewed: $('simpStratSkew') ? $('simpStratSkew').value : 'SIMPLE_SKEW_TEE',
      electrode: $('simpElectrode') ? $('simpElectrode').value : 'E70',
      steel_grade: grade,
      fy_conn_mpa: isSt52 ? 360.0 : 240.0,
      fu_conn_mpa: isSt52 ? 520.0 : 370.0,
      gap_mm: Number($('simpGap') ? $('simpGap').value : 15) || 15,
      weld_b_method: $('simpWeldBMethod') ? $('simpWeldBMethod').value : 'BLODGETT',
      min_shear_mode: $('simpShearMode') ? $('simpShearMode').value : 'MAX_WITH_CAPACITY_PCT',
      min_shear_capacity_pct: (Number($('simpCapPct') ? $('simpCapPct').value : 45) || 45) / 100.0,
      available_plates_mm: platesRaw.length ? platesRaw : [6, 8, 10, 12, 15, 20, 25, 30, 35, 40],
      max_plate_thickness_mm: Number($('desMaxPlate') ? $('desMaxPlate').value : 40) || 40,
      force_ratio_merge_tol: (Number($('simpTolPct') ? $('simpTolPct').value : 20) || 20) / 100.0,
      max_types_per_group: Number($('simpMaxTypes') ? $('simpMaxTypes').value : 3) || 3,
      seismic_project: $('simpSeismic') ? $('simpSeismic').checked : true,
      beam_limit: Number($('desLimit') ? $('desLimit').value : 0) || 0,
    };
  }

  async function runDesign() {
    const cfg = _collectConfig();
    const d = await _api('run_simple_connection_design', [cfg], 'در حال تشخیص توپولوژی و طراحی اتصالات مفصلی جوشی...');
    if (!d) return;
    _applySummary(d);
    _toast(`اتصالات مفصلی طراحی شد: ${d.total_pinned_ends.toLocaleString('fa-IR')} انتهای مفصلی در ${d.total_types} تیپ (${d.reduction_pct}% کاهش تنوع).`);
    // اگر پلان طبقات قبلاً بارگذاری شده، بی‌صدا آن را با کد تیپ‌های مفصلی جدید همگام کن
    const _aRef = window.App || (typeof App !== 'undefined' ? App : null);
    if (_aRef && typeof _aRef.refreshFloorPlanIfLoaded === 'function') _aRef.refreshFloorPlanIfLoaded();
  }

  function _applySummary(d) {
    st.summary = d;
    st.types = d.types || [];
    st.mergeIds.clear();

    if ($('kpiSimpEnds')) $('kpiSimpEnds').textContent = (d.total_pinned_ends || 0).toLocaleString('fa-IR');
    if ($('kpiSimpTopo')) $('kpiSimpTopo').textContent = `${d.total_beam_to_col_ends || 0} / ${d.total_beam_to_beam_ends || 0} / ${d.total_skewed_ends || 0}`;
    if ($('kpiSimpTypes')) $('kpiSimpTypes').textContent = `${d.total_types || 0} (${d.reduction_pct || 0}%)`;
    if ($('kpiSimpPass')) $('kpiSimpPass').textContent = d.passed_types || 0;
    if ($('kpiSimpFail')) $('kpiSimpFail').textContent = d.failed_types || 0;

    renderTypesTable();
    if (st.types.length) {
      selectType(st.types[0].type_id);
    } else {
      if ($('simpleConnViewBox')) $('simpleConnViewBox').innerHTML = '<span style="color:var(--muted)">هیچ انتهای مفصلی (Pinned) در مدل یافت نشد.</span>';
      if ($('tblSimpleChecks')) $('tblSimpleChecks').innerHTML = '';
      if ($('simpleWarnsList')) $('simpleWarnsList').innerHTML = '';
    }
  }

  function _supLabelFa(k) {
    const map = {
      COL_FLANGE: 'بال ستون',
      COL_WEB: 'جان ستون',
      COL_BOX: 'ستون باکس',
      BEAM_WEB: 'جان تیر اصلی',
    };
    return map[k] || k || '-';
  }

  function _ctypeBadge(ct) {
    const map = {
      SIMPLE_2L: '2L جان',
      SIMPLE_1L: '1L جان',
      SIMPLE_TEE: 'سپری ½IPE',
      SIMPLE_SKEW_TEE: 'سپری مورب',
      SIMPLE_SEAT: 'نبشی نشیمن',
      SIMPLE_STIFF_SEAT: 'نشیمن سخت‌شده',
    };
    return map[ct] || ct;
  }

  function renderTypesTable() {
    const body = $('tblSimpleTypesBody');
    if (!body) return;
    const q = ($('searchSimpleTypes') ? $('searchSimpleTypes').value : '').trim().toLowerCase();
    const fKind = $('filterSimpleType') ? $('filterSimpleType').value : 'ALL';

    const list = st.types.filter((t) => {
      if (fKind !== 'ALL' && t.conn_type !== fKind) return false;
      if (!q) return true;
      return (
        (t.type_id || '').toLowerCase().includes(q) ||
        (t.beam_section || '').toLowerCase().includes(q) ||
        (t.primary_spec || '').toLowerCase().includes(q) ||
        (t.support_kind || '').toLowerCase().includes(q)
      );
    });

    if (!list.length) {
      body.innerHTML = '<tr><td colspan="8" style="text-align:center;color:var(--muted)">تیپی مطابق فیلتر یافت نشد.</td></tr>';
      return;
    }

    body.innerHTML = list.map((t) => {
      const sel = t.type_id === st.selectedTypeId ? 'selected' : '';
      const chk = st.mergeIds.has(t.type_id) ? 'checked' : '';
      const flags = [
        t.is_coped_top ? 'Coped' : '',
        t.skew_bucket_deg > 0 ? `${t.skew_bucket_deg}°` : '',
      ].filter(Boolean).join(' ');
      const aud = t.member_audit;
      const isOkAll = t.all_checks_ok && (!aud || aud.failed === 0);
      const audBadge = aud ? ` <span style="font-size:10px;color:${aud.failed ? 'var(--danger)' : 'var(--success)'};">(${aud.passed}/${aud.total})</span>` : '';
      return `<tr class="${sel}" id="tr-simp-${t.type_id}" onclick="SimpleUI.selectType('${t.type_id}')">
        <td onclick="event.stopPropagation()"><input type="checkbox" ${chk} onchange="SimpleUI.toggleMerge('${t.type_id}', this.checked)"/></td>
        <td class="ltr" style="font-weight:800;color:var(--accent);">${t.type_id}</td>
        <td>${_ctypeBadge(t.conn_type)}${flags ? ` <span class="pill info" style="font-size:10px;padding:1px 4px;">${flags}</span>` : ''}</td>
        <td class="ltr" style="font-size:11.5px;">${t.beam_section}</td>
        <td style="font-size:11px;">${_supLabelFa(t.support_kind)}</td>
        <td class="num">${t.end_count}</td>
        <td class="num">${t.max_ru_kN}</td>
        <td class="num">${t.max_dcr}</td>
        <td>${isOkAll ? '<span class="pill ok">PASS</span>' : '<span class="pill bad">CHECK</span>'}${audBadge}</td>
        <td onclick="event.stopPropagation()" style="text-align:center;"><button class="btn btn-sm" style="padding:2px 6px;font-size:11px;" title="نمایش موقعیت‌های ${t.type_id} روی پلان طبقات" onclick="SimpleUI.locateTypeOnPlan('${t.type_id}')">📍</button></td>
      </tr>`;
    }).join('');
  }

  function toggleMerge(tid, checked) {
    if (checked) st.mergeIds.add(tid);
    else st.mergeIds.delete(tid);
  }

  async function mergeSelected() {
    const ids = Array.from(st.mergeIds);
    if (ids.length < 2) {
      _toast('برای ادغام دستی حداقل ۲ تیپ هم‌مقطع را تیک بزنید.', 'err');
      return;
    }
    const d = await _api('merge_simple_types', [ids], 'در حال ادغام تیپ‌های مفصلی...');
    if (!d) return;
    _applySummary(d);
    _toast(`ادغام انجام شد! تعداد تیپ‌های مفصلی: ${d.total_types}`);
    const _aRef = window.App || (typeof App !== 'undefined' ? App : null);
    if (_aRef && typeof _aRef.refreshFloorPlanIfLoaded === 'function') _aRef.refreshFloorPlanIfLoaded();
  }

  function selectType(tid) {
    const grp = st.types.find((t) => t.type_id === tid);
    if (!grp) return;
    st.selectedTypeId = tid;
    document.querySelectorAll('#tblSimpleTypesBody tr').forEach((tr) => tr.classList.remove('selected'));
    const rowEl = $('tr-simp-' + tid);
    if (rowEl) rowEl.classList.add('selected');

    const dr = grp.design_result || {};
    if ($('selSimpleTitle')) {
      $('selSimpleTitle').textContent = `${grp.type_id} — ${grp.conn_title_fa} | مقطع ${grp.beam_section}`;
    }
    if ($('overrideConnType')) $('overrideConnType').value = grp.conn_type;
    if ($('overrideSteelGrade')) $('overrideSteelGrade').value = 'AUTO';
    renderMemberAudit(grp);
    if ($('selSimpleMeta')) {
      $('selSimpleMeta').textContent =
        `${grp.end_count} انتها | تکیه‌گاه: ${_supLabelFa(grp.support_kind)} | Ru=${grp.max_ru_kN} kN | ${grp.primary_spec} | ${grp.weld_spec}`;
    }

    // پر کردن کشویی ترکیب‌های واقعی (تیر متصل‌شونده ← تکیه‌گاه) موجود در این تیپ
    const cSel = $('selSimple3DCombo');
    const combos = grp.member_combos || [];
    if (cSel) {
      if (combos.length) {
        cSel.style.display = '';
        let defIdx = combos.findIndex((c) => c.support_kind !== 'BEAM_WEB' || ((c.support_dims && c.support_dims.d_mm) || 0) >= ((c.beam_dims && c.beam_dims.d_mm) || 0));
        if (defIdx < 0) defIdx = 0;
        cSel.innerHTML = combos.map((c, idx) => {
          const role = c.support_kind === 'BEAM_WEB' ? 'تیر اصلی' : (c.support_section === 'WALL_EMBED' ? 'دیوار برشی' : 'ستون');
          const tag = idx === defIdx ? ' ★' : '';
          return `<option value="${idx}" ${idx === defIdx ? 'selected' : ''}>${c.beam_section} ← ${role} ${c.support_section} (${c.count} عدد)${tag}</option>`;
        }).join('');
      } else {
        cSel.innerHTML = `<option value="-1">عضو حاکم تیپ (${grp.beam_section})</option>`;
      }
    }
    _render3DForSelectedCombo(grp);

    // جدول کنترل‌های آیین‌نامه‌ای
    const ckBody = $('tblSimpleChecks');
    if (ckBody) {
      ckBody.innerHTML = (dr.checks || []).map((c) => `<tr>
        <td>${c.name}</td>
        <td class="ltr">${c.clause}</td>
        <td class="num">${c.demand}</td>
        <td class="num">${c.capacity} ${c.unit || ''}</td>
        <td class="num">${c.dcr}</td>
        <td>${c.is_ok ? '<span class="pill ok">OK</span>' : '<span class="pill bad">NG</span>'}</td>
      </tr>`).join('');
    }

    // هشدارها و الزامات لرزه‌ای مبحث ۱۰
    const wList = $('simpleWarnsList');
    if (wList) {
      const items = [];
      (dr.warnings || []).forEach((w) => items.push(`<li style="color:var(--danger);">⚠ ${w}</li>`));
      (dr.seismic_notes || []).forEach((n) => items.push(`<li style="color:var(--accent);">ℹ ${n}</li>`));
      if (dr.demand_source === 'CAPACITY_PCT') {
        items.push(`<li style="color:var(--warn);">ℹ نیروی برش این تیپ (${grp.max_ru_kN} kN) بر اساس حداقل درصد ظرفیت برشی/خمشی تیر لحاظ شده است (در مدل تحلیل‌شده ETABS برش ثقلی واقعی اعمال می‌شود).</li>`);
      }
      wList.innerHTML = items.join('');
    }
  }

  // ============================================================================
  // موتور رسم ۲بعدی مهندسی (SVG) برای هر ۶ تیپ اتصال مفصلی جوشی (مبحث ۱۰ / AISC 360)
  // ============================================================================
  function _grid(id, step = 28) {
    return `<defs><pattern id="${id}" width="${step}" height="${step}" patternUnits="userSpaceOnUse">
      <path d="M ${step} 0 L 0 0 0 ${step}" fill="none" stroke="rgba(148,163,184,0.10)" stroke-width="1"/>
    </pattern></defs>`;
  }

  function _dimH(x1, x2, y, label, col = '#fbbf24') {
    const mx = (x1 + x2) / 2;
    return `<g stroke="${col}" stroke-width="1.2">
      <line x1="${x1}" y1="${y}" x2="${x2}" y2="${y}"/>
      <line x1="${x1}" y1="${y - 5}" x2="${x1}" y2="${y + 5}"/>
      <line x1="${x2}" y1="${y - 5}" x2="${x2}" y2="${y + 5}"/>
    </g><text x="${mx}" y="${y - 5}" text-anchor="middle" fill="${col}" font-size="10.5" font-weight="700" font-family="Consolas">${label}</text>`;
  }

  function _dimV(x, y1, y2, label, col = '#fbbf24') {
    const my = (y1 + y2) / 2;
    return `<g stroke="${col}" stroke-width="1.2">
      <line x1="${x}" y1="${y1}" x2="${x}" y2="${y2}"/>
      <line x1="${x - 5}" y1="${y1}" x2="${x + 5}" y2="${y1}"/>
      <line x1="${x - 5}" y1="${y2}" x2="${x + 5}" y2="${y2}"/>
    </g><text x="${x - 7}" y="${my + 3}" text-anchor="end" fill="${col}" font-size="10.5" font-weight="700" font-family="Consolas">${label}</text>`;
  }

  function drawSimpleConnectionSVG(grp) {
    const dr = grp.design_result || {};
    const g = dr.geometry || {};
    const ct = grp.conn_type;
    const isCoped = !!grp.is_coped_top;
    const supLbl = grp.support_kind === 'BEAM_WEB' ? 'PRIMARY BEAM' : (grp.support_kind === 'COL_BOX' ? 'BOX COL' : 'COLUMN');

    // بوم استاندارد ۶۸۰×۳۴۰ با نمای جانبی (چپ) + مقطع 1-1 یا پلان مورب (راست)
    let body = '';

    if (ct === 'SIMPLE_2L' || ct === 'SIMPLE_1L' || ct === 'SIMPLE_TEE' || ct === 'SIMPLE_SKEW_TEE') {
      const isDouble = ct === 'SIMPLE_2L';
      const isSingle = ct === 'SIMPLE_1L';
      const isSkew = ct === 'SIMPLE_SKEW_TEE';
      const awA = g.awA_mm || 5;
      const awB = g.awB_mm || 6;
      const retC = g.return_c_mm || g.return_b_mm || (2 * awB);
      const Lmm = g.L_mm || 160;
      const gap = g.gap_mm || 15;

      // --- نمای جانبی (سمت چپ x = 40..330) ---
      // تکیه‌گاه (ستون یا مقطع تیر اصلی)
      if (grp.support_kind === 'BEAM_WEB') {
        body += `<rect x="55" y="55" width="76" height="16" fill="#475569" stroke="#94a3b8" stroke-width="1.8"/>
          <rect x="55" y="255" width="76" height="16" fill="#475569" stroke="#94a3b8" stroke-width="1.8"/>
          <rect x="86" y="71" width="14" height="184" fill="#64748b" stroke="#94a3b8" stroke-width="1.8"/>`;
      } else {
        body += `<rect x="55" y="38" width="46" height="260" fill="#475569" fill-opacity="0.7" stroke="#94a3b8" stroke-width="2"/>`;
      }
      const xFace = 101;
      const xGap = xFace + 16;
      const yTop = 64, yBot = 248, dVis = yBot - yTop;
      const copeD = isCoped ? 34 : 0;
      const copeL = isCoped ? 44 : 0;

      // تیر افقی (با یا بدون برش بال فوقانی Coped!)
      if (isCoped) {
        const pts = `${xGap},${yTop + copeD} ${xGap + copeL},${yTop + copeD} ${xGap + copeL},${yTop} 325,${yTop} 325,${yBot} ${xGap},${yBot}`;
        body += `<polygon points="${pts}" fill="#1e3a5f" fill-opacity="0.65" stroke="#38bdf8" stroke-width="2"/>
          <rect x="${xGap + copeL}" y="${yTop}" width="${325 - xGap - copeL}" height="12" fill="#38bdf8" fill-opacity="0.5"/>
          <rect x="${xGap}" y="${yBot - 12}" width="${325 - xGap}" height="12" fill="#38bdf8" fill-opacity="0.5"/>
          <text x="${xGap + 8}" y="${yTop + 14}" fill="#f59e0b" font-size="9.5" font-weight="700" font-family="Consolas">Cope ${g.cope_depth_mm || 30}×${g.cope_length_mm || 75}</text>`;
      } else {
        body += `<rect x="${xGap}" y="${yTop}" width="${325 - xGap}" height="${dVis}" fill="#1e3a5f" fill-opacity="0.65" stroke="#38bdf8" stroke-width="2"/>
          <rect x="${xGap}" y="${yTop}" width="${325 - xGap}" height="12" fill="#38bdf8" fill-opacity="0.5"/>
          <rect x="${xGap}" y="${yBot - 12}" width="${325 - xGap}" height="12" fill="#38bdf8" fill-opacity="0.5"/>`;
      }

      // نبشی / سپری روی جان تیر + جوش Cشکل قرمز A
      const yAng0 = yTop + copeD + 16;
      const hAng = yBot - 24 - yAng0;
      const wAng = 68;
      body += `<rect x="${xFace}" y="${yAng0}" width="${wAng}" height="${hAng}" fill="#f97316" fill-opacity="0.45" stroke="#fb923c" stroke-width="2"/>
        <polyline points="${xGap},${yAng0} ${xFace + wAng},${yAng0} ${xFace + wAng},${yAng0 + hAng} ${xGap},${yAng0 + hAng}" fill="none" stroke="#ef4444" stroke-width="4"/>
        <line x1="${xFace + 2}" y1="${yAng0}" x2="${xFace + 2}" y2="${yAng0 + hAng}" stroke="#ef4444" stroke-width="3.5" stroke-dasharray="5,3"/>`;

      body += _dimH(xFace, xGap, yTop - 16, `x=${gap}`, '#fbbf24');
      body += _dimV(xFace + wAng + 44, yAng0, yAng0 + hAng, `L=${Lmm}`, '#38bdf8');
      body += `<text x="190" y="294" text-anchor="middle" fill="#ef4444" font-size="11" font-weight="700" font-family="Consolas">Weld A: aw=${awA}mm | ${grp.primary_spec}</text>`;
      body += `<text x="78" y="314" text-anchor="middle" fill="#94a3b8" font-size="10" font-family="Consolas">${supLbl}</text>`;

      // --- سمت راست (x = 375..655): برای مورب پلان زاویه θ + مقطع 1-1، برای عمود مقطع 1-1 کامل ---
      body += `<line x1="352" y1="20" x2="352" y2="320" stroke="#334155" stroke-dasharray="5,5"/>`;
      if (isSkew) {
        const ang = g.skew_angle_deg || 30;
        const rad = (ang * Math.PI) / 180;
        const cx = 460, cy = 170;
        // تیر اصلی عمودی در پلان
        body += `<rect x="${cx - 48}" y="58" width="22" height="224" fill="#475569" stroke="#94a3b8" stroke-width="1.8"/>`;
        // بال سپری جوش‌شده به جان تیر اصلی + تیغه مایل با زاویه θ
        body += `<rect x="${cx - 26}" y="${cy - 44}" width="10" height="88" fill="#f97316" stroke="#fb923c" stroke-width="1.8"/>`;
        const lx = Math.cos(rad) * 145, ly = Math.sin(rad) * 145;
        const nx = -Math.sin(rad) * 18, ny = Math.cos(rad) * 18;
        // تیر فرعی مایل
        body += `<polygon points="${cx - 6 + nx},${cy + ny} ${cx - 6 + lx + nx},${cy - ly + ny} ${cx - 6 + lx - nx},${cy - ly - ny} ${cx - 6 - nx},${cy - ny}" fill="#1e3a5f" fill-opacity="0.65" stroke="#38bdf8" stroke-width="2"/>`;
        // تیغه مایل سپری + خط جوش دوطرفه جان به بال + جوش A
        const sx = Math.cos(rad) * 86, sy = Math.sin(rad) * 86;
        body += `<line x1="${cx - 16}" y1="${cy}" x2="${cx - 16 + sx}" y2="${cy - sy}" stroke="#fb923c" stroke-width="7"/>`;
        body += `<line x1="${cx - 16}" y1="${cy}" x2="${cx - 16 + sx}" y2="${cy - sy}" stroke="#ef4444" stroke-width="2.5" stroke-dasharray="6,3"/>`;
        body += `<text x="515" y="42" text-anchor="middle" fill="#38bdf8" font-size="11.5" font-weight="800" font-family="Consolas">PLAN VIEW — SKEW θ = ${ang}°</text>`;
        body += `<text x="515" y="294" text-anchor="middle" fill="#fbbf24" font-size="10.5" font-weight="700" font-family="Consolas">Stem-Flange: 2×aw=${g.aw_stem_flange_mm || 6}mm | B: aw=${awB}mm (+${retC})</text>`;
      } else {
        // مقطع 1-1 روبرو
        const xc = 515;
        body += `<rect x="${xc - 95}" y="42" width="190" height="230" fill="#334155" fill-opacity="0.35" stroke="#64748b" stroke-dasharray="5,4"/>`;
        // مقطع I تیر
        body += `<rect x="${xc - 46}" y="${yTop}" width="92" height="12" fill="#38bdf8" stroke="#bae6fd" stroke-width="1.3"/>
          <rect x="${xc - 46}" y="${yBot - 12}" width="92" height="12" fill="#38bdf8" stroke="#bae6fd" stroke-width="1.3"/>
          <rect x="${xc - 5}" y="${yTop + 12}" width="10" height="${dVis - 24}" fill="#38bdf8" stroke="#bae6fd" stroke-width="1.3"/>`;

        if (isDouble) {
          // دو نبشی چپ و راست + جوش B + برگشت بالا 2awB
          body += `<rect x="${xc - 52}" y="${yAng0}" width="46" height="${hAng}" fill="#f97316" fill-opacity="0.48" stroke="#fb923c" stroke-width="2"/>
            <rect x="${xc + 6}" y="${yAng0}" width="46" height="${hAng}" fill="#f97316" fill-opacity="0.48" stroke="#fb923c" stroke-width="2"/>
            <polyline points="${xc - 52},${yAng0 + hAng} ${xc - 52},${yAng0} ${xc - 30},${yAng0}" fill="none" stroke="#ef4444" stroke-width="4"/>
            <polyline points="${xc + 52},${yAng0 + hAng} ${xc + 52},${yAng0} ${xc + 30},${yAng0}" fill="none" stroke="#ef4444" stroke-width="4"/>`;
        } else if (isSingle) {
          // نبشی تک سمت چپ + جوش B سه ضلعی (قائم + برگشت بالا + ساق پایین کامل!)
          body += `<rect x="${xc - 58}" y="${yAng0}" width="52" height="${hAng}" fill="#f97316" fill-opacity="0.48" stroke="#fb923c" stroke-width="2"/>
            <polyline points="${xc - 34},${yAng0} ${xc - 58},${yAng0} ${xc - 58},${yAng0 + hAng} ${xc - 6},${yAng0 + hAng}" fill="none" stroke="#ef4444" stroke-width="4.2"/>`;
        } else {
          // سپری ½IPE: بال کامل روی تکیه‌گاه + تیغه چسبیده به جان + دو خط جوش قائم B با برگشت بالا (بدون جوش پایین)
          body += `<rect x="${xc - 50}" y="${yAng0}" width="100" height="${hAng}" fill="#f97316" fill-opacity="0.38" stroke="#fb923c" stroke-width="2"/>
            <rect x="${xc - 11}" y="${yAng0}" width="6" height="${hAng}" fill="#fb923c"/>
            <polyline points="${xc - 50},${yAng0 + hAng} ${xc - 50},${yAng0} ${xc - 28},${yAng0}" fill="none" stroke="#ef4444" stroke-width="4"/>
            <polyline points="${xc + 50},${yAng0 + hAng} ${xc + 50},${yAng0} ${xc + 28},${yAng0}" fill="none" stroke="#ef4444" stroke-width="4"/>`;
        }
        body += `<text x="${xc}" y="30" text-anchor="middle" fill="#38bdf8" font-size="11.5" font-weight="800" font-family="Consolas">SECTION 1-1 (SUPPORT FACE)</text>`;
        body += `<text x="${xc}" y="294" text-anchor="middle" fill="#ef4444" font-size="11" font-weight="700" font-family="Consolas">Weld B: aw=${awB}mm | Top Return=${retC}mm</text>`;
      }
    } else {
      // --- SIMPLE_SEAT & SIMPLE_STIFF_SEAT ---
      const isStiff = ct === 'SIMPLE_STIFF_SEAT';
      const nStiff = g.n_stiffeners || 1;
      const bsObj = g.beam_bearing_stiffeners;
      const awCol = g.aw_col_mm || 8;
      const gap = g.gap_mm || 15;

      // ستون سمت چپ
      body += `<rect x="52" y="28" width="48" height="278" fill="#475569" fill-opacity="0.7" stroke="#94a3b8" stroke-width="2"/>`;
      const xFace = 100, xGap = 114, yTop = 62, yBot = 178;
      // تیر افقی
      body += `<rect x="${xGap}" y="${yTop}" width="215" height="${yBot - yTop}" fill="#1e3a5f" fill-opacity="0.65" stroke="#38bdf8" stroke-width="2"/>
        <rect x="${xGap}" y="${yTop}" width="215" height="12" fill="#38bdf8" fill-opacity="0.5"/>
        <rect x="${xGap}" y="${yBot - 12}" width="215" height="12" fill="#38bdf8" fill-opacity="0.5"/>`;

      // نبشی نگه‌دارنده فوقانی (weld toe only)
      body += `<polyline points="${xFace},${yTop - 32} ${xFace},${yTop} ${xFace + 38},${yTop}" fill="none" stroke="#10b981" stroke-width="6"/>
        <circle cx="${xFace + 3}" cy="${yTop - 32}" r="4" fill="#ef4444"/>
        <circle cx="${xFace + 38}" cy="${yTop - 2}" r="4" fill="#ef4444"/>
        <text x="${xFace + 46}" y="${yTop - 22}" fill="#10b981" font-size="10" font-weight="700" font-family="Consolas">Top ${g.top_angle || 'L60x6'} (weld toe only)</text>`;

      if (isStiff) {
        // سخت‌کننده اتکایی داخل جان تیر (در صورت نیاز به سخت‌کننده اتکایی جان)
        if (bsObj && bsObj.needed) {
          const xs1 = xGap + 24, xs2 = xGap + 68;
          body += `<rect x="${xs1}" y="${yTop + 12}" width="8" height="${yBot - yTop - 24}" fill="#eab308" stroke="#fef08a" stroke-width="1"/>`;
          if (bsObj.n_pairs >= 2) {
            body += `<rect x="${xs2}" y="${yTop + 12}" width="8" height="${yBot - yTop - 24}" fill="#eab308" stroke="#fef08a" stroke-width="1"/>`;
          }
          body += `<text x="${xGap + 95}" y="${(yTop + yBot) / 2}" fill="#eab308" font-size="9.5" font-weight="700" font-family="Consolas">${bsObj.n_pairs}×2 Web Stiff</text>`;
        }
        // ورق نشیمن افقی + سخت‌کننده ذوزنقه‌ای
        body += `<rect x="${xFace}" y="${yBot}" width="112" height="13" fill="#f97316" stroke="#fed7aa" stroke-width="1.5"/>
          <polygon points="${xFace},${yBot + 13} ${xFace + 106},${yBot + 13} ${xFace + 106},${yBot + 52} ${xFace + 44},${yBot + 105} ${xFace},${yBot + 105}" fill="#ea580c" fill-opacity="0.58" stroke="#fb923c" stroke-width="2"/>
          <line x1="${xFace + 2}" y1="${yBot + 13}" x2="${xFace + 2}" y2="${yBot + 105}" stroke="#ef4444" stroke-width="4.5"/>
          <line x1="${xFace}" y1="${yBot + 13}" x2="${xFace + 106}" y2="${yBot + 13}" stroke="#ef4444" stroke-width="3.2"/>`;
        body += _dimH(xFace, xFace + 112, yBot + 122, `bs=${g.bs_mm}mm`, '#fbbf24');
        body += _dimV(xFace + 168, yBot + 13, yBot + 105, `hs=${g.hs_mm}`, '#38bdf8');
      } else {
        // نبشی نشیمن تقویت‌نشده
        body += `<polygon points="${xFace},${yBot} ${xFace + 88},${yBot} ${xFace + 88},${yBot + 12} ${xFace + 12},${yBot + 12} ${xFace + 12},${yBot + 82} ${xFace},${yBot + 82}" fill="#f97316" stroke="#fed7aa" stroke-width="1.8"/>
          <line x1="${xFace + 2}" y1="${yBot}" x2="${xFace + 2}" y2="${yBot + 82}" stroke="#ef4444" stroke-width="4.5"/>`;
        body += _dimH(xGap, xGap + 42, yBot - 22, `N=${g.N_mm}`, '#fbbf24');
        body += _dimV(xFace + 132, yBot, yBot + 82, `h=${g.leg_mm}`, '#38bdf8');
      }
      body += `<text x="190" y="325" text-anchor="middle" fill="#ef4444" font-size="10.5" font-weight="700" font-family="Consolas">x=${gap}mm | Col Weld aw=${awCol}mm</text>`;

      // --- مقطع 1-1 سمت راست ---
      const xc = 515;
      body += `<line x1="352" y1="20" x2="352" y2="320" stroke="#334155" stroke-dasharray="5,5"/>
        <rect x="${xc - 95}" y="38" width="190" height="252" fill="#334155" fill-opacity="0.35" stroke="#64748b" stroke-dasharray="5,4"/>
        <rect x="${xc - 46}" y="${yTop}" width="92" height="12" fill="#38bdf8" stroke="#bae6fd" stroke-width="1.3"/>
        <rect x="${xc - 46}" y="${yBot - 12}" width="92" height="12" fill="#38bdf8" stroke="#bae6fd" stroke-width="1.3"/>
        <rect x="${xc - 5}" y="${yTop + 12}" width="10" height="${yBot - yTop - 24}" fill="#38bdf8" stroke="#bae6fd" stroke-width="1.3"/>
        <rect x="${xc - 24}" y="${yTop - 22}" width="48" height="22" fill="#10b981" fill-opacity="0.45" stroke="#10b981" stroke-width="1.8"/>`;

      if (isStiff) {
        body += `<rect x="${xc - 72}" y="${yBot}" width="144" height="13" fill="#f97316" stroke="#fed7aa" stroke-width="1.6"/>`;
        if (nStiff === 2) {
          body += `<rect x="${xc - 40}" y="${yBot + 13}" width="12" height="92" fill="#ea580c" stroke="#fed7aa" stroke-width="1.5"/>
            <rect x="${xc + 28}" y="${yBot + 13}" width="12" height="92" fill="#ea580c" stroke="#fed7aa" stroke-width="1.5"/>
            <line x1="${xc - 64}" y1="${yBot + 14}" x2="${xc + 64}" y2="${yBot + 14}" stroke="#ef4444" stroke-width="3.5"/>
            <line x1="${xc - 41}" y1="${yBot + 14}" x2="${xc - 41}" y2="${yBot + 105}" stroke="#ef4444" stroke-width="3"/>
            <line x1="${xc - 27}" y1="${yBot + 14}" x2="${xc - 27}" y2="${yBot + 105}" stroke="#ef4444" stroke-width="3"/>
            <line x1="${xc + 27}" y1="${yBot + 14}" x2="${xc + 27}" y2="${yBot + 105}" stroke="#ef4444" stroke-width="3"/>
            <line x1="${xc + 41}" y1="${yBot + 14}" x2="${xc + 41}" y2="${yBot + 105}" stroke="#ef4444" stroke-width="3"/>`;
        } else {
          body += `<rect x="${xc - 7}" y="${yBot + 13}" width="14" height="92" fill="#ea580c" stroke="#fed7aa" stroke-width="1.5"/>
            <line x1="${xc - 48}" y1="${yBot + 14}" x2="${xc + 48}" y2="${yBot + 14}" stroke="#ef4444" stroke-width="3.5"/>
            <line x1="${xc - 8}" y1="${yBot + 14}" x2="${xc - 8}" y2="${yBot + 105}" stroke="#ef4444" stroke-width="3.5"/>
            <line x1="${xc + 8}" y1="${yBot + 14}" x2="${xc + 8}" y2="${yBot + 105}" stroke="#ef4444" stroke-width="3.5"/>`;
        }
        body += `<text x="${xc}" y="316" text-anchor="middle" fill="#fbbf24" font-size="10.5" font-weight="700" font-family="Consolas">w=${g.w_seat_mm}mm | ${nStiff}×Stiff t=${g.ts_mm}mm</text>`;
      } else {
        body += `<rect x="${xc - 66}" y="${yBot}" width="132" height="78" fill="#f97316" fill-opacity="0.45" stroke="#fb923c" stroke-width="2"/>
          <polyline points="${xc - 66},${yBot + 78} ${xc - 66},${yBot} ${xc - 40},${yBot}" fill="none" stroke="#ef4444" stroke-width="4"/>
          <polyline points="${xc + 66},${yBot + 78} ${xc + 66},${yBot} ${xc + 40},${yBot}" fill="none" stroke="#ef4444" stroke-width="4"/>
          <text x="${xc}" y="316" text-anchor="middle" fill="#fbbf24" font-size="10.5" font-weight="700" font-family="Consolas">L_seat=${g.L_seat_mm}mm | Ret=${g.return_c_mm || 2 * awCol}mm</text>`;
      }
      body += `<text x="${xc}" y="28" text-anchor="middle" fill="#38bdf8" font-size="11.5" font-weight="800" font-family="Consolas">SECTION 1-1 (FRONT VIEW)</text>`;
    }

    return `<svg dir="ltr" viewBox="0 0 680 340">
      ${_grid('gSimp2D', 26)}
      <rect width="680" height="340" fill="url(#gSimp2D)"/>
      <text x="190" y="24" text-anchor="middle" fill="#e2e8f0" font-size="11.5" font-weight="800" font-family="Consolas">${grp.type_id} — ${grp.beam_section} (Ru=${grp.max_ru_kN} kN)</text>
      ${body}
    </svg>`;
  }

  let _tableCollapsed = false;
  function toggleTypesDrawer() {
    _tableCollapsed = !_tableCollapsed;
    const card = $('simpleTypesCard');
    const grid = $('simpleBottomGrid');
    const btn = $('btnToggleSimpleTable');
    if (card) card.style.display = _tableCollapsed ? 'none' : '';
    if (grid) grid.style.gridTemplateColumns = '1fr';
    if (btn) btn.textContent = _tableCollapsed ? '☰ باز کردن جدول تیپ‌ها' : '☰ بستن جدول تیپ‌ها';
  }

  function locateTypeOnPlan(tid, singleStory = null, focusBeamName = '') {
    const grp = st.types.find((t) => t.type_id === tid);
    if (!grp) return;
    const appObj = window.App || (typeof App !== 'undefined' ? App : null);
    if (appObj && typeof appObj.locateTypeOnPlan === 'function') {
      const sts = singleStory ? [singleStory] : (grp.stories || []);
      appObj.locateTypeOnPlan(grp.type_id, sts, 'simple', `${grp.primary_spec} | ${grp.end_count} انتها`, grp.story_counts || {}, focusBeamName);
    } else {
      _toast('دسترسی به پلان برقرار نشد.', 'err');
    }
  }

  function renderMemberAudit(grp) {
    const box = $('memberAuditBox');
    const body = $('tblMemberAuditBody');
    const title = $('memberAuditTitle');
    const btnSplit = $('btnSplitFailed');
    if (!box || !body) return;
    const aud = grp && grp.member_audit;
    if (!aud || !aud.rows || !aud.rows.length) {
      box.style.display = 'none';
      return;
    }
    box.style.display = 'block';
    box.style.borderColor = aud.failed > 0 ? 'var(--danger)' : 'var(--success)';
    if (title) {
      title.innerHTML = `نتیجه کنترل طراحی <b>${grp.type_id} (${_ctypeBadge(grp.conn_type)})</b> روی کل اعضای متصل: <span class="pill ok">${aud.passed} قبول</span> ${aud.failed > 0 ? `<span class="pill bad">${aud.failed} ردشده</span>` : '<span class="pill ok">۱۰۰٪ قبول</span>'}`;
    }
    if (btnSplit) btnSplit.style.display = (aud.failed > 0 && aud.passed > 0) ? 'inline-flex' : 'none';
    body.innerHTML = aud.rows.map((r) => `<tr>
      <td class="ltr">${r.story}</td>
      <td class="ltr">${r.beam_label}</td>
      <td class="ltr">${r.end_tag}</td>
      <td class="ltr">${r.support_section || _supLabelFa(r.support_kind)}</td>
      <td class="num">${r.ru_kN}</td>
      <td class="num" style="color:${r.is_ok ? 'var(--success)' : 'var(--danger)'};font-weight:700;">${r.dcr}</td>
      <td>${r.is_ok ? '<span class="pill ok">OK</span>' : '<span class="pill bad">NG</span>'}</td>
      <td style="color:${r.is_ok ? 'var(--muted)' : 'var(--danger)'};">${r.fail_reason || 'پاسخگو'}</td>
      <td><button class="btn btn-sm" style="padding:1px 5px;font-size:10px;" onclick="SimpleUI.locateTypeOnPlan('${grp.type_id}','${r.story.replace(/'/g, "\\'")}','${r.beam_name}')">📍</button></td>
    </tr>`).join('');
  }

  async function overrideSelectedType() {
    if (!st.selectedTypeId) { _toast('ابتدا یکی از تیپ‌ها را انتخاب کنید.', 'err'); return; }
    const ct = $('overrideConnType') ? $('overrideConnType').value : 'AUTO';
    const sg = $('overrideSteelGrade') ? $('overrideSteelGrade').value : 'AUTO';
    const tid = st.selectedTypeId;
    const d = await _api('override_simple_type_connection', [tid, ct, sg], `در حال بازطراحی تیپ ${tid} و کنترل کل اعضای متصل...`);
    if (!d || !d.summary) return;
    _applySummary(d.summary);
    selectType(tid);
    const aud = (d.updated_type && d.updated_type.member_audit) || {};
    if (aud.failed > 0) {
      _toast(`هشدار: ${aud.failed} از ${aud.total} عضو در نوع ${ct} رد شدند! جزئیات را در جدول پایین ببینید.`, 'err');
    } else {
      _toast(`عالی! طراحی ${ct} برای همه ${aud.total || ''} عضو متصل به ${tid} قبول شد.`);
    }
    const appObj = window.App || (typeof App !== 'undefined' ? App : null);
    if (appObj && typeof appObj.refreshFloorPlanIfLoaded === 'function') appObj.refreshFloorPlanIfLoaded();
  }

  async function splitFailedMembers() {
    if (!st.selectedTypeId) return;
    const d = await _api('split_failed_from_simple_type', [st.selectedTypeId], 'در حال جداسازی اعضای ردشده...');
    if (!d || !d.summary) return;
    _applySummary(d.summary);
    selectType(d.updated_type_id);
    _toast(`جداسازی انجام شد! اعضای ردشده به تیپ ${d.new_type_id || 'AUTO'} منتقل شدند.`);
    const appObj = window.App || (typeof App !== 'undefined' ? App : null);
    if (appObj && typeof appObj.refreshFloorPlanIfLoaded === 'function') appObj.refreshFloorPlanIfLoaded();
  }

  function setBottomViewMode(mode) {
    const cChecks = $('simpleChecksCard');
    const cTypes = $('simpleTypesCard');
    if (cChecks) cChecks.style.display = (mode === 'types') ? 'none' : 'flex';
    if (cTypes) cTypes.style.display = (mode === 'checks') ? 'none' : 'block';
    ['btnViewBoth', 'btnViewChecks', 'btnViewTypes'].forEach((id) => { if ($(id)) $(id).classList.remove('btn-primary'); });
    const act = mode === 'checks' ? 'btnViewChecks' : (mode === 'types' ? 'btnViewTypes' : 'btnViewBoth');
    if ($(act)) $(act).classList.add('btn-primary');
  }

  function locateSelectedOnPlan() {
    if (!st.selectedTypeId) {
      _toast('ابتدا یکی از تیپ‌ها را از جدول انتخاب کنید.', 'err');
      return;
    }
    locateTypeOnPlan(st.selectedTypeId);
  }

  function _render3DForSelectedCombo(grp) {
    const combos = grp.member_combos || [];
    const cSel = $('selSimple3DCombo');
    const idx = cSel ? parseInt(cSel.value, 10) : -1;
    let viewGrp = grp;
    if (idx >= 0 && idx < combos.length) {
      const c = combos[idx];
      const baseDr = grp.design_result || {};
      const baseGeom = { ...(baseDr.geometry || {}) };
      if (c.skew_angle_deg && c.skew_angle_deg > 3) {
        baseGeom.skew_angle_deg = c.skew_angle_deg;
      }
      const dr = {
        ...baseDr,
        beam_section: c.beam_section,
        support_kind: c.support_kind,
        support_section: c.support_section,
        beam_dims: c.beam_dims,
        support_dims: c.support_dims,
        geometry: baseGeom,
      };
      viewGrp = {
        ...grp,
        beam_section: c.beam_section,
        support_kind: c.support_kind,
        is_coped_top: c.is_coped_top,
        design_result: dr,
        _previewCombo: c,
      };
      if ($('selSimpleMeta')) {
        const sd = c.support_dims || {};
        const dimStr = sd.d_mm > 50 ? ` (${Math.round(sd.d_mm)}×${Math.round(sd.bf_mm || sd.d_mm)}×${Math.round(sd.support_t_mm || sd.tf_mm || 0)}mm)` : '';
        $('selSimpleMeta').textContent =
          `نمایش ۳بعدی: ${c.beam_section} ← ${c.support_section}${dimStr} (${c.count} عدد، Ru=${c.max_ru_kN} kN) | کل تیپ: ${grp.end_count} انتها | ${grp.primary_spec} | ${grp.weld_spec}`;
      }
    }
    const svgHtml = drawSimpleConnectionSVG(viewGrp);
    if (window.Simple3D && typeof window.Simple3D.show === 'function') {
      window.Simple3D.show('simpleConnViewBox', viewGrp, svgHtml);
    } else if (typeof ThreeViewers !== 'undefined' && typeof ThreeViewers.show2DZoomable === 'function') {
      ThreeViewers.show2DZoomable('simpleConnViewBox', svgHtml);
    } else if ($('simpleConnViewBox')) {
      $('simpleConnViewBox').innerHTML = svgHtml;
    }
  }

  function onChange3DCombo() {
    const grp = st.types.find((t) => t.type_id === st.selectedTypeId);
    if (grp) _render3DForSelectedCombo(grp);
  }

  async function exportWord() {
    if (!st.types || !st.types.length) {
      _toast('ابتدا دکمه «▶ اجرای طراحی و تیپ‌بندی مفصلی» را بزنید.', 'err');
      return;
    }
    const d = await _api('export_simple_word_dialog', [true], 'در حال تولید دفترچه محاسبات تشریحی Word اتصالات مفصلی (OMML + شماتیک)...');
    if (d && !d.cancelled && d.path) {
      _toast(`دفترچه محاسبات Word اتصالات مفصلی ذخیره شد: ${d.path}`);
    }
  }

  async function exportDXF() {
    if (!st.types || !st.types.length) {
      _toast('ابتدا دکمه «▶ اجرای طراحی و تیپ‌بندی مفصلی» را بزنید.', 'err');
      return;
    }
    const d = await _api('export_simple_dxf_dialog', [], 'در حال تولید نقشه‌های اجرایی AutoCAD DXF اتصالات مفصلی (S-05S)...');
    if (d && !d.cancelled && d.path) {
      _toast(`نقشه اتوکد اتصالات مفصلی ذخیره شد (${d.sheets} شیت S-05S): ${d.path}`);
    }
  }

  return {
    runDesign,
    applyData: _applySummary,
    renderTypesTable,
    selectType,
    toggleMerge,
    mergeSelected,
    toggleTypesDrawer,
    locateTypeOnPlan,
    locateSelectedOnPlan,
    overrideSelectedType,
    splitFailedMembers,
    setBottomViewMode,
    onChange3DCombo,
    exportWord,
    exportDXF,
    drawSimpleConnectionSVG,
  };
})();
