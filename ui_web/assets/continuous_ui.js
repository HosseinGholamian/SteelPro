/* ui_web/assets/continuous_ui.js
 * کنترلر کامل زیرتب «۴. اتصال پیوسته تیر روی تیر (Alt 1 / Alt 2)» در منوی ۳ — SteelConnPro
 */

window.ContinuousUI = (() => {
  const $ = (id) => document.getElementById(id);

  const st = {
    summary: null,
    types: [],
    selectedTypeId: null,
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

  async function _api(method, args = [], busyMsg = 'در حال طراحی اتصالات پیوسته تیر...') {
    if (!window.pywebview || !window.pywebview.api) {
      _toast('ارتباط با هسته پایتون برقرار نیست.', 'err');
      return null;
    }
    _setBusy(true, busyMsg);
    try {
      const res = await window.pywebview.api[method](...args);
      if (!res || !res.ok) {
        _toast((res && res.error) ? res.error : 'خطا در اجرای عملیات اتصال پیوسته', 'err');
        return null;
      }
      return res.data;
    } catch (e) {
      _toast('خطای ارتباطی: ' + e, 'err');
      return null;
    } finally {
      _setBusy(false, 'آماده به کار');
    }
  }

  function _readConfig() {
    const steel = $('contSteel') ? $('contSteel').value : 'ST37';
    return {
      steel_grade: steel,
      fy_plate_mpa: steel === 'ST52' ? 360.0 : 240.0,
      fu_plate_mpa: steel === 'ST52' ? 520.0 : 370.0,
      electrode_main: $('contElectrode') ? $('contElectrode').value : 'E70',
      fue_main_mpa: ($('contElectrode') && $('contElectrode').value === 'E60') ? 415.0 : 480.0,
      alt2_depth_tol_mm: Number($('contAlt2Tol') ? $('contAlt2Tol').value : 35) || 35,
      prefer_zagros_30mm_top: $('contZagros30') ? $('contZagros30').checked : true,
      moment_capacity_pct: (Number($('contMomPct') ? $('contMomPct').value : 50) || 50) / 100.0,
      shear_capacity_pct: (Number($('contShrPct') ? $('contShrPct').value : 45) || 45) / 100.0,
    };
  }

  async function runDesign() {
    const data = await _api('run_continuous_beam_design', [_readConfig()], 'تشخیص تقاطع‌های میانی و طراحی LRFD اتصالات پیوسته تیر (Alt 1 & Alt 2)...');
    if (!data) return;
    st.summary = data;
    st.types = data.types || [];
    _renderKPIs();
    renderTypesTable();
    if (st.types.length > 0) {
      selectType(st.types[0].type_id);
      _toast(`✔ ${data.total_crossings} تقاطع پیوسته (Alt1:${data.total_alt1} | Alt2:${data.total_alt2}) در ${data.total_types} تیپ طراحی شد (قبول: ${data.ok_types})`);
    } else {
      _toast('تقاطع میانی تیر-از-تیر فولادی در مدل فعلی یافت نشد.', 'err');
    }
  }

  function _renderKPIs() {
    const s = st.summary || {};
    if ($('kpiContTotal')) $('kpiContTotal').textContent = s.total_crossings ?? '-';
    if ($('kpiContAlt1'))  $('kpiContAlt1').textContent  = s.total_alt1 ?? '-';
    if ($('kpiContAlt2'))  $('kpiContAlt2').textContent  = s.total_alt2 ?? '-';
    if ($('kpiContTypes')) $('kpiContTypes').textContent = s.total_types ?? '-';
    if ($('kpiContOkNg'))  $('kpiContOkNg').textContent  = `${s.ok_types ?? 0} / ${s.ng_types ?? 0}`;
  }

  function renderTypesTable() {
    const tb = $('tblContTypesBody');
    if (!tb) return;
    const altFlt = $('fltContAlt') ? $('fltContAlt').value : 'ALL';
    const q = ($('searchContTypes') ? $('searchContTypes').value : '').trim().toUpperCase();

    const filtered = st.types.filter((g) => {
      if (altFlt !== 'ALL' && g.alt_mode !== altFlt) return false;
      if (q && !(g.type_id + ' ' + g.main_section + ' ' + g.cross_section).toUpperCase().includes(q)) return false;
      return true;
    });

    if (!filtered.length) {
      tb.innerHTML = '<tr><td colspan="9" style="text-align:center;color:var(--muted)">موردی یافت نشد.</td></tr>';
      return;
    }

    tb.innerHTML = filtered.map((g) => {
      const dr = g.design_result || {};
      const ok = !!dr.all_checks_ok;
      const selCls = (g.type_id === st.selectedTypeId) ? 'background:rgba(56,189,248,0.16);' : '';
      const altBadge = g.alt_mode === 'ALT2'
        ? '<span class="pill info">Alt 2 (هم‌عمق)</span>'
        : '<span class="pill warn">Alt 1 (عمق متفاوت)</span>';
      const stBadge = ok
        ? '<span class="pill ok">قبول</span>'
        : '<span class="pill bad">بررسی</span>';
      return `<tr style="cursor:pointer;${selCls}" onclick="ContinuousUI.selectType('${g.type_id}')">
        <td><strong class="ltr">${g.type_id}</strong>${g.is_custom_edited ? ' <span class="pill info">دستی</span>' : ''}</td>
        <td>${altBadge}</td>
        <td class="ltr">${g.main_section}</td>
        <td class="ltr">${g.cross_section}</td>
        <td>${g.count}</td>
        <td class="ltr">${g.governing_mu_kNm}</td>
        <td class="ltr">${g.governing_vu_kN}</td>
        <td class="ltr"><strong>${dr.max_dcr ?? '-'}</strong></td>
        <td>${stBadge}</td>
      </tr>`;
    }).join('');
  }

  function selectType(typeId) {
    const grp = st.types.find((x) => x.type_id === typeId);
    if (!grp) return;
    st.selectedTypeId = typeId;
    renderTypesTable();

    const dr = grp.design_result || {};
    const g = dr.geometry || {};
    const c = dr.calcs || {};

    if ($('selContTitle')) {
      $('selContTitle').textContent = `${grp.type_id} — ${grp.main_section} × ${grp.cross_section} (${grp.alt_mode === 'ALT2' ? 'هم‌عمق Alt 2' : 'عمق متفاوت Alt 1'})`;
    }
    if ($('selContSpec')) {
      $('selContSpec').textContent = `${dr.primary_spec || ''}  |  ${dr.weld_spec || ''}  |  وزن کل: ${c.total_weight_kg || 0} kg`;
    }

    // پر کردن ورودی‌های ویرایش دستی
    if ($('edContTopT'))   $('edContTopT').value   = g.top_plate_thk_mm || 30;
    if ($('edContTopExt')) $('edContTopExt').value = g.top_plate_ext_mm || 300;
    if ($('edContAwTop'))  $('edContAwTop').value  = g.aw_top_mm || 8;
    if ($('edContAngle'))  $('edContAngle').value  = g.angle_name || 'L120x120x12';
    if ($('edContBotT'))   $('edContBotT').value   = (grp.alt_mode === 'ALT1') ? (g.seat_thk_mm || 10) : (g.bot_plate_thk_mm || 20);

    // جدول کنترل‌های LRFD
    const chkBody = $('contChecksBody');
    if (chkBody) {
      chkBody.innerHTML = (dr.checks || []).map((ch) => `<tr>
        <td>${ch.name}</td>
        <td class="ltr" style="font-size:11px;color:var(--muted);">${ch.clause || ''}</td>
        <td class="ltr">${ch.demand} / ${ch.capacity} ${ch.unit || ''}</td>
        <td class="ltr"><strong>${ch.dcr}</strong></td>
        <td>${ch.is_ok ? '<span class="pill ok">OK</span>' : '<span class="pill bad">NG</span>'}</td>
      </tr>`).join('');
    }

    // هشدارها و لیست اعضای این تیپ
    const wList = $('contWarnsList');
    if (wList) {
      const items = [];
      (dr.warnings || []).forEach((w) => items.push(`<li style="color:#fbbf24;">⚠ ${w}</li>`));
      const tagsPreview = (grp.member_tags || []).slice(0, 12).join(' ، ');
      const extraCnt = Math.max(0, (grp.member_tags || []).length - 12);
      items.push(`<li style="color:#94a3b8;">📍 تقاطع‌های مشمول (${grp.count} عدد): <span class="ltr">${tagsPreview}${extraCnt ? ` (+${extraCnt} مورد دیگر)` : ''}</span></li>`);
      wList.innerHTML = items.join('');
    }

    // نمایش ۳بعدی تعاملی
    if (typeof Continuous3D !== 'undefined') {
      Continuous3D.show('cont3dBox', grp);
    }
  }

  async function applyCustomEdit() {
    if (!st.selectedTypeId) {
      _toast('ابتدا یک تیپ را از جدول انتخاب کنید.', 'err');
      return;
    }
    const grp = st.types.find((x) => x.type_id === st.selectedTypeId);
    if (!grp) return;
    const ov = {
      top_plate_thk_mm: Number($('edContTopT').value) || 30,
      top_plate_ext_mm: Number($('edContTopExt').value) || 300,
      aw_top_mm: Number($('edContAwTop').value) || 8,
      angle_name: $('edContAngle').value || 'L120x120x12',
    };
    const botVal = Number($('edContBotT').value) || 10;
    if (grp.alt_mode === 'ALT1') {
      ov.seat_thk_mm = botVal;
    } else {
      ov.bot_plate_thk_mm = botVal;
    }
    const data = await _api('update_continuous_type_custom', [st.selectedTypeId, ov], 'بازطراحی دستی تیپ اتصال پیوسته...');
    if (!data) return;
    st.summary = data;
    st.types = data.types || [];
    _renderKPIs();
    selectType(st.selectedTypeId);
    _toast(`✔ تیپ ${st.selectedTypeId} با پارامترهای دستی بازطراحی و به‌روزرسانی شد.`);
  }

  async function exportWord() {
    const d = await _api('export_continuous_word_dialog', [true], 'در حال تولید دفترچه محاسبات Word (OMML + شماتیک)...');
    if (d && !d.cancelled && d.path) _toast('✔ دفترچه Word ذخیره شد: ' + d.path);
  }

  async function exportExcel() {
    const d = await _api('export_continuous_excel_dialog', [], 'در حال تولید گزارش Excel و لیستوفر BOM...');
    if (d && !d.cancelled && d.path) _toast('✔ فایل Excel ذخیره شد: ' + d.path);
  }

  async function exportDXF() {
    const d = await _api('export_continuous_dxf_dialog', [], 'در حال ترسیم شیت‌های AutoCAD DXF (S-05C)...');
    if (d && !d.cancelled && d.path) _toast(`✔ فایل DXF ذخیره شد (${d.sheets || 1} شیت): ` + d.path);
  }

  function applyData(data) {
    if (!data) return;
    st.summary = data;
    st.types = data.types || [];
    _renderKPIs();
    renderTypesTable();
    if (st.types.length > 0) selectType(st.types[0].type_id);
  }

  return { runDesign, applyData, renderTypesTable, selectType, applyCustomEdit, exportWord, exportExcel, exportDXF };
})();
