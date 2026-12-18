# -*- coding: utf-8 -*-
"""
apply_sd_reviewer.py
افزودن پنجره تعاملی «بررسی و تأیید مقاطع Section Designer و سفارشی» بلافاصله پس از استخراج از ETABS یا بارگذاری Snapshot:
  ۱. ui_web/backend_api.py   : شناسایی خودکار مقاطع SD/General/ناقص + API ذخیره تغییرات و تأیید مقاطع
  ۲. ui_web/assets/index.html: دکمه بررسی مقاطع در منوی ۱ + پنجره مودال دو‌ستونه (لیست مقاطع + نمای زنده ۳بعدی/۲بعدی + ویرایش نوع و ابعاد)
  ۳. ui_web/assets/app.js    : باز شدن خودکار مودال هنگام وجود مقطع SD تأییدنشده + پیش‌نمایش آنی + تأیید تک‌به‌تک و دسته‌جمعی
"""

from __future__ import annotations

import py_compile
from pathlib import Path


def patch_file(rel_path: str, transform_fn, check_python: bool = False) -> None:
    p = Path(rel_path)
    if not p.exists():
        print(f"[SKIP] فایل یافت نشد: {rel_path}")
        return
    orig = p.read_text(encoding="utf-8")
    upd, notes = transform_fn(orig)
    if upd == orig:
        print(f"[OK  ] {rel_path}: قبلاً اعمال شده است.")
        return

    bak = p.with_suffix(p.suffix + ".sdrev.bak")
    if not bak.exists():
        bak.write_text(orig, encoding="utf-8")
    p.write_text(upd, encoding="utf-8")

    if check_python:
        try:
            py_compile.compile(str(p), doraise=True)
        except Exception as exc:
            p.write_text(orig, encoding="utf-8")
            raise RuntimeError(f"خطای سینتکس در {rel_path} (بازگردانی شد): {exc}") from exc
    print(f"[DONE] {rel_path}: {', '.join(notes)}")


BACKEND_METHODS = '''
    def _build_sections_review_payload(self) -> Dict[str, Any]:
        """تولید لیست ساختاریافته مقاطع مدل همراه با تشخیص خودکار مقاطع Section Designer / نیازمند بررسی."""
        if self.snapshot is None:
            return {"sections": [], "sd_count": 0, "unverified_sd_count": 0}

        usage: Dict[str, List[int]] = {}
        for bm in self.snapshot.beams.values():
            usage.setdefault(bm.section_name, [0, 0, 0])[0] += 1
        for col in self.snapshot.columns.values():
            usage.setdefault(col.section_name, [0, 0, 0])[1] += 1
        for br in self.snapshot.braces.values():
            usage.setdefault(br.section_name, [0, 0, 0])[2] += 1

        rows: List[Dict[str, Any]] = []
        sd_cnt = 0
        unverified_sd_cnt = 0

        for sname, sec in sorted(self.snapshot.sections.items(), key=lambda kv: kv[0]):
            u = usage.get(sname, [0, 0, 0])
            total_used = u[0] + u[1] + u[2]
            pt = int(getattr(sec, "prop_type_code", 0) or 0)
            fam = str(sec.shape_family or "UNKNOWN")
            src = str(sec.source or "OAPI")
            verified = (src == "MANUAL_VERIFIED")
            up = sname.upper().strip()

            is_sd = (
                pt in (12, 13)
                or src in ("SD_SHAPE_API", "NAME_PARSER")
                or fam in ("CRS", "DOUBLE_I", "SD_OTHER", "SECTION_DESIGNER", "GENERAL", "UNKNOWN")
                or up.startswith(("CRS", "2IPE", "2IPB", "2UNP"))
            )
            is_incomplete = (
                (not sec.is_valid_geometry)
                or (fam != "RECT" and (sec.tf <= 1e-4 or sec.tw <= 1e-4))
                or (fam == "CRS" and sec.d > 0 and sec.bf >= sec.d * 0.92)
            )
            needs_review = (is_sd or is_incomplete) and (total_used > 0 or pt in (12, 13))
            if needs_review:
                sd_cnt += 1
                if not verified:
                    unverified_sd_cnt += 1

            rows.append({
                "name": sname,
                "prop_type_code": pt,
                "shape_family": fam,
                "source": src,
                "d_mm": round(sec.d * 1000.0, 1),
                "bf_mm": round(sec.bf * 1000.0, 1),
                "tf_mm": round(sec.tf * 1000.0, 1),
                "tw_mm": round(sec.tw * 1000.0, 1),
                "beams_cnt": u[0],
                "cols_cnt": u[1],
                "braces_cnt": u[2],
                "total_used": total_used,
                "is_sd": is_sd,
                "is_incomplete": is_incomplete,
                "needs_review": needs_review,
                "verified": verified,
            })

        rows.sort(key=lambda r: (not (r["needs_review"] and not r["verified"]), not r["needs_review"], -r["total_used"], r["name"]))
        return {
            "sections": rows,
            "sd_count": sd_cnt,
            "unverified_sd_count": unverified_sd_cnt,
        }

    def get_sections_for_review(self) -> Dict[str, Any]:
        if self.snapshot is None:
            return _err("ابتدا مدل را از ETABS استخراج یا یک Snapshot بارگذاری کنید.")
        return _ok(self._build_sections_review_payload())

    def update_sections_geometry(self, updates: List[Dict[str, Any]]) -> Dict[str, Any]:
        """اعمال نوع و ابعاد تأییدشده توسط کاربر روی مقاطع مدل (Snapshot) و بازلینک کردن اعضا."""
        try:
            if self.snapshot is None:
                return _err("هیچ مدلی بارگذاری نشده است.")
            if not isinstance(updates, list):
                return _err("ساختار داده مقاطع نامعتبر است.")

            changed_count = 0
            verified_count = 0

            for item in updates:
                sname = str(item.get("name", ""))
                sec = self.snapshot.sections.get(sname)
                if sec is None:
                    continue

                new_fam = str(item.get("shape_family", sec.shape_family)).upper().strip()
                new_d = max(0.0, float(item.get("d_mm", sec.d * 1000.0))) / 1000.0
                new_bf = max(0.0, float(item.get("bf_mm", sec.bf * 1000.0))) / 1000.0
                new_tf = max(0.0, float(item.get("tf_mm", sec.tf * 1000.0))) / 1000.0
                new_tw = max(0.0, float(item.get("tw_mm", sec.tw * 1000.0))) / 1000.0
                is_ver = bool(item.get("verified", True))

                geom_changed = (
                    new_fam != sec.shape_family
                    or abs(new_d - sec.d) > 1e-5
                    or abs(new_bf - sec.bf) > 1e-5
                    or abs(new_tf - sec.tf) > 1e-5
                    or abs(new_tw - sec.tw) > 1e-5
                )

                sec.shape_family = new_fam
                sec.d = new_d
                sec.bf = new_bf
                sec.tf = new_tf
                sec.tw = new_tw
                sec.bf_bot = new_bf
                sec.tf_bot = new_tf

                # اگر مساحت یا اساس مقطع پلاستیک در Snapshot صفر بوده، از ابعاد تأییدشده برآورد ایمن بزن
                if sec.d > 0 and sec.bf > 0 and (sec.area <= 1e-9 or sec.z33 <= 1e-9):
                    hw = max(0.0, sec.d - 2.0 * sec.tf)
                    if new_fam == "BOX":
                        sec.area = max(sec.area, 2.0 * sec.bf * sec.tf + 2.0 * hw * sec.tw)
                        z_est = sec.bf * sec.tf * (sec.d - sec.tf) + 0.5 * sec.tw * (hw ** 2)
                        sec.z33 = max(sec.z33, z_est)
                        sec.z22 = max(sec.z22, z_est)
                    elif new_fam == "CRS":
                        a_i = 2.0 * sec.bf * sec.tf + hw * sec.tw
                        sec.area = max(sec.area, 2.0 * a_i - sec.tw * sec.tw)
                        z_i = sec.bf * sec.tf * (sec.d - sec.tf) + 0.25 * sec.tw * (hw ** 2)
                        z_y = 0.5 * sec.tf * (sec.bf ** 2) + 0.25 * hw * (sec.tw ** 2)
                        sec.z33 = max(sec.z33, z_i + z_y)
                        sec.z22 = max(sec.z22, z_i + z_y)
                    elif new_fam == "DOUBLE_I":
                        sec.area = max(sec.area, 2.0 * (2.0 * sec.bf * sec.tf + hw * sec.tw))
                        sec.z33 = max(sec.z33, 2.0 * (sec.bf * sec.tf * (sec.d - sec.tf) + 0.25 * sec.tw * (hw ** 2)))
                    elif new_fam == "PIPE":
                        r_o = sec.d / 2.0
                        r_i = max(0.0, r_o - sec.tw)
                        sec.area = max(sec.area, 3.14159265 * (r_o ** 2 - r_i ** 2))
                        z_p = (4.0 / 3.0) * (r_o ** 3 - r_i ** 3)
                        sec.z33 = max(sec.z33, z_p)
                        sec.z22 = max(sec.z22, z_p)
                    else:
                        sec.area = max(sec.area, 2.0 * sec.bf * sec.tf + hw * sec.tw)
                        sec.z33 = max(sec.z33, sec.bf * sec.tf * (sec.d - sec.tf) + 0.25 * sec.tw * (hw ** 2))

                if is_ver:
                    sec.source = "MANUAL_VERIFIED"
                    verified_count += 1
                if geom_changed:
                    changed_count += 1

            self.snapshot.link_references()
            if changed_count > 0:
                self.typ_summary = None
                self.pz_results = []
                self.scwb_results = []
                self.stiffener_results = []
                self.bom_report = None

            self.log.info(f"تأیید مقاطع ثبت شد -> تأییدشده: {verified_count} مقطع | ویرایش هندسی: {changed_count} مقطع")
            return _ok({
                "changed_count": changed_count,
                "verified_count": verified_count,
                "snapshot_summary": self._get_snapshot_summary(),
                "sections_review": self._build_sections_review_payload(),
            })
        except Exception as exc:
            self.log.error(f"خطا در ثبت تغییرات مقاطع: {exc}")
            return _err(exc)
'''


def _patch_backend(text: str):
    notes = []
    if "def _build_sections_review_payload(" not in text:
        anchor = "    def _set_loaded_snapshot(self, snap: StructuralModelSnapshot) -> None:"
        if anchor in text:
            text = text.replace(anchor, BACKEND_METHODS + "\n" + anchor, 1)
            notes.append("Added section review API methods")

    old_ex = (
        '            return _ok({\n'
        '                "snapshot_summary": self._get_snapshot_summary(),\n'
        '                "loads_payload": self._build_loads_payload(),\n'
        '            })'
    )
    new_ex = (
        '            return _ok({\n'
        '                "snapshot_summary": self._get_snapshot_summary(),\n'
        '                "loads_payload": self._build_loads_payload(),\n'
        '                "sections_review": self._build_sections_review_payload(),\n'
        '            })'
    )
    if old_ex in text:
        text = text.replace(old_ex, new_ex, 1)
        notes.append("Attached sections_review to extract_full_from_etabs")

    old_ld = (
        '            return _ok({\n'
        '                "snapshot_summary": self._get_snapshot_summary(),\n'
        '                "loads_payload": self._build_loads_payload(),\n'
        '                "path": fpath,\n'
        '            })'
    )
    new_ld = (
        '            return _ok({\n'
        '                "snapshot_summary": self._get_snapshot_summary(),\n'
        '                "loads_payload": self._build_loads_payload(),\n'
        '                "sections_review": self._build_sections_review_payload(),\n'
        '                "path": fpath,\n'
        '            })'
    )
    if old_ld in text:
        text = text.replace(old_ld, new_ld, 1)
        notes.append("Attached sections_review to load_snapshot_dialog")

    return text, notes


SD_MODAL_HTML = '''
<!-- پنجره مودال بررسی و تأیید مقاطع Section Designer و سفارشی -->
<div id="sdReviewModal" class="modal-bg" onclick="if(event.target===this)App.closeSectionReview()">
  <div class="modal-box" style="width:1060px;max-width:95vw;max-height:90vh;gap:10px;">
    <div class="card-title" style="margin-bottom:0;border-bottom:1px solid var(--border);padding-bottom:8px;">
      <div>
        <span style="font-size:15px;color:var(--accent);">🔍 بررسی و تأیید مقاطع Section Designer و سفارشی مدل</span>
        <div style="font-size:11px;color:var(--muted);font-weight:400;margin-top:2px;">
          برای جلوگیری از خطای تشخیص شکل/ابعاد در طراحی اتصالات، SCWB و چشمه اتصال، نوع و ابعاد مقاطع غیر استاندارد را کنترل و تأیید کنید.
        </div>
      </div>
      <div class="toolbar">
        <span id="sdModalBadge" class="pill warn">-</span>
        <button class="btn btn-sm" onclick="App.closeSectionReview()">بستن</button>
      </div>
    </div>

    <div class="grid-5-7" style="flex:1;min-height:0;overflow:hidden;">
      <div style="display:flex;flex-direction:column;gap:8px;min-height:0;">
        <div class="toolbar">
          <input type="text" id="sdSearch" placeholder="جستجوی نام مقطع..." oninput="App.renderSdReviewTable()" style="flex:1;min-width:130px;" />
          <label class="chk"><input type="checkbox" id="sdOnlyNeeds" checked onchange="App.renderSdReviewTable()" /> فقط SD / نیازمند بررسی</label>
        </div>
        <div class="table-wrap" style="flex:1;max-height:430px;">
          <table>
            <thead><tr><th>نام مقطع</th><th>نوع</th><th>ابعاد (mm)</th><th>اعضا</th><th>وضعیت</th></tr></thead>
            <tbody id="tblSdReviewBody"></tbody>
          </table>
        </div>
      </div>

      <div style="display:flex;flex-direction:column;gap:8px;min-height:0;">
        <div class="toolbar" style="justify-content:space-between;">
          <strong id="sdSelTitle" class="ltr" style="color:var(--accent);font-size:13px;">یک مقطع را از جدول انتخاب کنید</strong>
          <span id="sdSelUsage" style="font-size:11px;color:var(--muted);"></span>
        </div>

        <div id="sdPreviewBox" class="svg-box" style="height:265px;min-height:265px;">
          <span style="color:var(--muted)">پیش‌نمایش زنده مقطع</span>
        </div>

        <div class="card" style="background:var(--bg-elev);padding:10px;display:flex;flex-direction:column;gap:8px;">
          <div class="toolbar">
            <div class="field" style="flex:1;"><label>نوع مقطع (Shape):</label>
              <select id="sdEditFam" onchange="App.onSdFieldEdit()" style="flex:1;">
                <option value="BOX">BOX (ستون/تیر قوطی باکس)</option>
                <option value="CRS">CRS (ستون صلیبی)</option>
                <option value="I">I (تیرورق PG / IPE / IPB)</option>
                <option value="DOUBLE_I">DOUBLE_I (دوبل IPE / 2IPB)</option>
                <option value="DOUBLE_CHANNEL">DOUBLE_CHANNEL (دوبل ناودانی 2UNP)</option>
                <option value="PIPE">PIPE (لوله / پروفیل دایره‌ای)</option>
                <option value="RECT">RECT (مستطیلی / بتنی — غیرفولادی)</option>
              </select>
            </div>
          </div>
          <div class="toolbar">
            <div class="field"><label>d (mm):</label><input type="number" step="1" id="sdEditD" class="ltr" style="width:76px;" oninput="App.onSdFieldEdit()" /></div>
            <div class="field"><label>bf (mm):</label><input type="number" step="1" id="sdEditBf" class="ltr" style="width:76px;" oninput="App.onSdFieldEdit()" /></div>
            <div class="field"><label>tf (mm):</label><input type="number" step="0.5" id="sdEditTf" class="ltr" style="width:68px;" oninput="App.onSdFieldEdit()" /></div>
            <div class="field"><label>tw (mm):</label><input type="number" step="0.5" id="sdEditTw" class="ltr" style="width:68px;" oninput="App.onSdFieldEdit()" /></div>
          </div>
          <div class="toolbar" style="justify-content:space-between;padding-top:4px;border-top:1px solid var(--border);">
            <button class="btn btn-primary btn-sm" onclick="App.confirmCurrentSdSection()">✔ تأیید این مقطع و رفتن به بعدی</button>
            <button class="btn btn-success btn-sm" onclick="App.saveAllSdSections()">✔ تأیید و ثبت همه در مدل</button>
          </div>
        </div>
      </div>
    </div>
  </div>
</div>
'''


def _patch_html(text: str):
    notes = []
    if "openSectionReview" not in text:
        old_btn = '<button class="btn" onclick="App.saveSnapshot()">ذخیره Snapshot</button>'
        new_btn = (
            '<button class="btn" onclick="App.saveSnapshot()">ذخیره Snapshot</button>\n'
            '            <button class="btn btn-warn" id="btnOpenSdReview" onclick="App.openSectionReview()">🔍 بررسی مقاطع (SD) <span id="sdBtnCount" class="pill info" style="margin-right:4px;">0</span></button>'
        )
        if old_btn in text:
            text = text.replace(old_btn, new_btn, 1)
            notes.append("Added Section Review button to Page 1")

    if 'id="sdReviewModal"' not in text:
        anchor = "<!-- پنجره مودال دیباگ -->"
        if anchor in text:
            text = text.replace(anchor, SD_MODAL_HTML + "\n" + anchor, 1)
            notes.append("Added Section Designer Review Modal")
    return text, notes


SD_JS_FUNCTIONS = '''
  // ==================== پنجره بررسی و تأیید مقاطع Section Designer ====================
  function applySectionsReviewPayload(sr, autoOpen = false) {
    if (!sr) return;
    state.sdSections = (sr.sections || []).map((s) => ({ ...s }));
    const unv = Number(sr.unverified_sd_count || 0);
    const totSd = Number(sr.sd_count || 0);
    const cntEl = $('sdBtnCount');
    if (cntEl) {
      cntEl.textContent = unv > 0 ? `${unv} نیازمند تأیید` : `${totSd} SD`;
      cntEl.className = unv > 0 ? 'pill bad' : 'pill ok';
    }
    if (autoOpen && unv > 0) {
      openSectionReview(true);
      toast(`${unv} مقطع Section Designer / نیازمند بررسی شناسایی شد — لطفاً نوع و ابعاد را تأیید کنید.`, 'ok');
    }
  }

  async function openSectionReview(onlyNeedsDefault = true) {
    if (!state.sdSections || !state.sdSections.length) {
      const d = await callApi('get_sections_for_review', [], 'بارگذاری لیست مقاطع مدل...');
      if (!d) return;
      applySectionsReviewPayload(d, false);
    }
    if ($('sdOnlyNeeds')) $('sdOnlyNeeds').checked = Boolean(onlyNeedsDefault && state.sdSections.some((s) => s.needs_review));
    $('sdReviewModal').classList.add('open');
    renderSdReviewTable();
    const first = _getFilteredSdSections()[0] || state.sdSections[0];
    if (first) requestAnimationFrame(() => selectSdSection(first.name));
  }

  function closeSectionReview() {
    $('sdReviewModal').classList.remove('open');
  }

  function _getFilteredSdSections() {
    const q = ($('sdSearch') ? $('sdSearch').value : '').toLowerCase();
    const onlyNeeds = $('sdOnlyNeeds') ? $('sdOnlyNeeds').checked : false;
    return (state.sdSections || []).filter((s) =>
      (!onlyNeeds || s.needs_review || (!s.verified && s.is_sd)) &&
      (!q || s.name.toLowerCase().includes(q) || s.shape_family.toLowerCase().includes(q))
    );
  }

  function renderSdReviewTable() {
    const list = _getFilteredSdSections();
    const unv = (state.sdSections || []).filter((s) => s.needs_review && !s.verified).length;
    if ($('sdModalBadge')) {
      $('sdModalBadge').textContent = unv > 0 ? `${unv} مقطع در انتظار تأیید` : 'همه مقاطع SD تأیید شدند';
      $('sdModalBadge').className = unv > 0 ? 'pill warn' : 'pill ok';
    }
    const body = $('tblSdReviewBody');
    if (!body) return;
    if (!list.length) {
      body.innerHTML = '<tr><td colspan="5" style="text-align:center;color:var(--muted)">مقطع نیازمند بررسی یافت نشد (تیک فیلتر را بردارید تا همه مقاطع را ببینید).</td></tr>';
      return;
    }
    body.innerHTML = list.map((s) => {
      const st = s.verified
        ? '<span class="pill ok">تأییدشده</span>'
        : (s.is_incomplete ? '<span class="pill bad">ناقص</span>' : (s.needs_review ? '<span class="pill warn">بررسی SD</span>' : '<span class="pill info">عادی</span>'));
      const selCls = (state.sdActiveName === s.name) ? 'selected' : '';
      return `<tr class="${selCls}" onclick="App.selectSdSection('${s.name.replace(/'/g, "\\'")}')">
        <td class="ltr" style="font-weight:700;">${s.name}</td>
        <td class="ltr">${s.shape_family}</td>
        <td class="num">${s.d_mm}×${s.bf_mm} (${s.tf_mm}/${s.tw_mm})</td>
        <td class="num">${s.total_used}</td>
        <td>${st}</td>
      </tr>`;
    }).join('');
  }

  function _renderSdPreview(sec) {
    const spec = {
      name: sec.name,
      shape: sec.shape_family === 'CRS' ? 'CRS_GENERAL' : sec.shape_family,
      d_mm: sec.d_mm, bf_mm: sec.bf_mm, tf_mm: sec.tf_mm, tw_mm: sec.tw_mm,
      back_to_back_mm: 20, weight_kg_m: '-',
    };
    if (typeof ThreeViewers !== 'undefined') {
      ThreeViewers.showSection('sdPreviewBox', spec);
    } else if ($('sdPreviewBox')) {
      $('sdPreviewBox').innerHTML = SVGDrawers.drawSection(spec);
    }
  }

  function selectSdSection(name) {
    const sec = (state.sdSections || []).find((s) => s.name === name);
    if (!sec) return;
    state.sdActiveName = name;
    $('sdSelTitle').textContent = `${sec.name}  (ETABS Type=${sec.prop_type_code} | ${sec.source})`;
    $('sdSelUsage').textContent = `تیر: ${sec.beams_cnt} | ستون: ${sec.cols_cnt} | مهاربند: ${sec.braces_cnt}`;

    const famSel = $('sdEditFam');
    const validOpts = Array.from(famSel.options).map((o) => o.value);
    famSel.value = validOpts.includes(sec.shape_family) ? sec.shape_family : 'I';
    $('sdEditD').value = sec.d_mm;
    $('sdEditBf').value = sec.bf_mm;
    $('sdEditTf').value = sec.tf_mm;
    $('sdEditTw').value = sec.tw_mm;

    _renderSdPreview(sec);
    renderSdReviewTable();
  }

  function onSdFieldEdit() {
    const sec = (state.sdSections || []).find((s) => s.name === state.sdActiveName);
    if (!sec) return;
    sec.shape_family = $('sdEditFam').value;
    sec.d_mm = Number($('sdEditD').value) || 0;
    sec.bf_mm = Number($('sdEditBf').value) || 0;
    sec.tf_mm = Number($('sdEditTf').value) || 0;
    sec.tw_mm = Number($('sdEditTw').value) || 0;
    sec.is_incomplete = !(sec.d_mm > 0 && sec.bf_mm > 0 && (sec.shape_family === 'RECT' || (sec.tf_mm > 0 && sec.tw_mm > 0)));
    sec._dirty = true;
    _renderSdPreview(sec);
    renderSdReviewTable();
  }

  function confirmCurrentSdSection() {
    const sec = (state.sdSections || []).find((s) => s.name === state.sdActiveName);
    if (!sec) return;
    sec.verified = true;
    sec._dirty = true;
    renderSdReviewTable();
    const nextUnv = _getFilteredSdSections().find((s) => !s.verified);
    if (nextUnv) {
      selectSdSection(nextUnv.name);
    } else {
      toast('همه مقاطع این لیست تأیید شدند؛ برای اعمال نهایی «تأیید و ثبت همه در مدل» را بزنید.');
    }
  }

  async function saveAllSdSections() {
    const toSend = (state.sdSections || [])
      .filter((s) => s._dirty || s.needs_review || s.verified)
      .map((s) => ({
        name: s.name, shape_family: s.shape_family,
        d_mm: s.d_mm, bf_mm: s.bf_mm, tf_mm: s.tf_mm, tw_mm: s.tw_mm,
        verified: true,
      }));
    const d = await callApi('update_sections_geometry', [toSend], 'در حال ثبت نوع و ابعاد تأییدشده مقاطع در مدل...');
    if (!d) return;
    updateSnapshotUI(d.snapshot_summary);
    applySectionsReviewPayload(d.sections_review, false);
    closeSectionReview();
    toast(`تأیید شد: ${d.verified_count} مقطع ثبت و ${d.changed_count} مقطع ویرایش شدند. (برای ذخیره دائمی «ذخیره Snapshot» را بزنید)`);
  }
'''


def _patch_app_js(text: str):
    notes = []
    if "sdSections:" not in text:
        text = text.replace("    planCurVB: null,", "    planCurVB: null,\n    sdSections: [],\n    sdActiveName: null,", 1)
        notes.append("Added sdSections state")

    old_ex = "    updateSnapshotUI(d.snapshot_summary);\n    applyLoadsPayload(d.loads_payload);\n    toast('مدل با موفقیت از ETABS استخراج شد.');"
    new_ex = "    updateSnapshotUI(d.snapshot_summary);\n    applyLoadsPayload(d.loads_payload);\n    applySectionsReviewPayload(d.sections_review, true);\n    toast('مدل با موفقیت از ETABS استخراج شد.');"
    if old_ex in text:
        text = text.replace(old_ex, new_ex, 1)
        notes.append("Hooked auto-review to extractEtabs")

    old_ld = "    updateSnapshotUI(d.snapshot_summary);\n    applyLoadsPayload(d.loads_payload);\n    toast('Snapshot آفلاین بارگذاری شد.');"
    new_ld = "    updateSnapshotUI(d.snapshot_summary);\n    applyLoadsPayload(d.loads_payload);\n    applySectionsReviewPayload(d.sections_review, true);\n    toast('Snapshot آفلاین بارگذاری شد.');"
    if old_ld in text:
        text = text.replace(old_ld, new_ld, 1)
        notes.append("Hooked auto-review to loadSnapshot")

    if "function openSectionReview(" not in text:
        anchor = "  async function saveSnapshot() {"
        if anchor in text:
            text = text.replace(anchor, SD_JS_FUNCTIONS + "\n" + anchor, 1)
            notes.append("Added Section Review UI functions")

    if "openSectionReview," not in text:
        text = text.replace(
            "connectEtabs, saveLoadMapping, browseTashdid, extractEtabs, loadSnapshot, saveSnapshot,",
            "connectEtabs, saveLoadMapping, browseTashdid, extractEtabs, loadSnapshot, saveSnapshot,\n    openSectionReview, closeSectionReview, renderSdReviewTable, selectSdSection, onSdFieldEdit, confirmCurrentSdSection, saveAllSdSections,",
            1,
        )
        notes.append("Exported Section Review functions")

    return text, notes


def main() -> None:
    print("=" * 74)
    print("افزودن پنجره تعاملی بررسی و تأیید مقاطع Section Designer")
    print("=" * 74)
    patch_file("ui_web/backend_api.py", _patch_backend, check_python=True)
    patch_file("ui_web/assets/index.html", _patch_html, check_python=False)
    patch_file("ui_web/assets/app.js", _patch_app_js, check_python=False)
    print("=" * 74)
    print("تمام! حالا 'python main.py' را اجرا کنید.")


if __name__ == "__main__":
    main()