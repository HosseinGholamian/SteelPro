# -*- coding: utf-8 -*-
"""
apply_beam_bracing.py
اتصال یکپارچه ماژول کامل «مهار جانبی و پیچشی تیرها (Beam Bracing / Fly-Brace)» به SteelConnPro v2.0:
  - منوی مستقل ۸ (مهار جانبی تیرها / Fly-Brace) با اسکن کل مدل و ماشین‌حساب سریع تک‌تیر
  - نمای ۳بعدی تعاملی Three.js (دال بتنی + تیر + سخت‌کننده + نبشی مایل + صفحه مدفون + گل‌میخ + جوش)
  - نقشه ۲بعدی SVG (برش عرضی + نمای طولی دهانه با نقاط مهار)
  - فصل ۶ دفترچه محاسبات Word با معادلات بومی OMML به سبک MathCAD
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

    bak = p.with_suffix(p.suffix + ".fb.bak")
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


BACKEND_FB_METHODS = '''
    # ==========================================================================
    # ۷-ب. منوی ۸: مهار جانبی و پیچشی تیرها (Beam Bracing / Fly-Brace — AISC App.6)
    # ==========================================================================
    def run_beam_bracing_scan(self, req: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        try:
            if self.snapshot is None:
                return _err("ابتدا مدل را استخراج یا Snapshot بارگذاری کنید.")
            od = req or {}
            btype = str(od.get("bracing_type", "NODAL_TORSIONAL"))
            angle = float(od.get("brace_angle_deg", 45.0))
            at_hinge = bool(od.get("at_plastic_hinge", False))
            fc_mpa = float(od.get("fc_slab_mpa", 25.0))
            fixed_only = bool(od.get("fixed_only", True))

            self.beam_bracing_results = design_beam_bracing_all(
                self.snapshot,
                self.config.design,
                bracing_type=btype,
                brace_angle_deg=angle,
                at_plastic_hinge=at_hinge,
                fc_slab_mpa=fc_mpa,
                fixed_only=fixed_only,
            )
            need_list = [r for r in self.beam_bracing_results if r.bracing_needed]
            tot_braces = sum(r.n_braces for r in need_list)
            ok_cnt = sum(1 for r in self.beam_bracing_results if r.is_ok)

            return _ok({
                "total": len(self.beam_bracing_results),
                "need_count": len(need_list),
                "total_braces_qty": tot_braces,
                "passed": ok_cnt,
                "failed": len(self.beam_bracing_results) - ok_cnt,
                "rows": [r.to_dict() for r in self.beam_bracing_results[:300]],
            })
        except Exception as exc:
            self.log.error(f"خطا در اسکن مهار جانبی تیرها: {exc}")
            return _err(exc)

    def calc_beam_bracing_quick(self, req: Dict[str, Any]) -> Dict[str, Any]:
        try:
            d = float(req.get("d_mm", 400.0)) / 1000.0
            bf = float(req.get("bf_mm", 180.0)) / 1000.0
            tf = float(req.get("tf_mm", 13.5)) / 1000.0
            tw = float(req.get("tw_mm", 8.6)) / 1000.0
            L_m = float(req.get("span_L_m", 7.5))
            fy_mpa = float(req.get("fy_mpa", 240.0))
            duc = str(req.get("ductility", "IMF")).upper()
            btype = str(req.get("bracing_type", "NODAL_TORSIONAL")).upper()
            n_ov = int(req.get("n_braces", 0) or 0)
            angle = float(req.get("brace_angle_deg", 45.0))
            cb = float(req.get("cb", 1.0))
            at_hinge = bool(req.get("at_plastic_hinge", False))
            fc_mpa = float(req.get("fc_slab_mpa", 25.0))

            hw = max(0.02, d - 2.0 * tf)
            area = 2.0 * bf * tf + hw * tw
            i22 = 2.0 * tf * (bf ** 3) / 12.0 + hw * (tw ** 3) / 12.0
            r22 = (i22 / area) ** 0.5 if area > 0 else 0.03
            z33 = bf * tf * (d - tf) + 0.25 * tw * (hw ** 2)

            sec = SectionGeometry(
                name=str(req.get("name", f"B{int(d*1000)}x{int(bf*1000)}")),
                shape_family="I", d=d, bf=bf, tf=tf, tw=tw,
                area=area, i22=i22, r22=r22, z33=z33,
            )
            fu_mpa = 370.0 if fy_mpa <= 260.0 else 520.0
            mat = MaterialProps(name="Steel", fy=fy_mpa * 1000.0, fu=fu_mpa * 1000.0, efy=fy_mpa * 1150.0, e=200_000_000.0)
            res = design_beam_bracing_single(
                beam_name="QUICK", beam_label="QUICK", story="Custom",
                sec=sec, mat=mat, span_L_m=L_m, params=self.config.design,
                ductility=duc, bracing_type=btype, n_braces_override=n_ov,
                brace_angle_deg=angle, cb=cb, at_plastic_hinge=at_hinge, fc_slab_mpa=fc_mpa,
            )
            return _ok(res.to_dict())
        except Exception as exc:
            return _err(exc)
'''


def _patch_backend(text: str):
    notes = []
    if "from design.beam_bracing import" not in text:
        text = text.replace(
            "from design.beam_stiffeners import BeamWebReinforcementResult, analyze_beam_stiffeners_all",
            "from design.beam_stiffeners import BeamWebReinforcementResult, analyze_beam_stiffeners_all\n"
            "from design.beam_bracing import BeamBracingResult, design_beam_bracing_all, design_beam_bracing_single",
            1,
        )
        notes.append("imported design.beam_bracing")

    if "self.beam_bracing_results" not in text:
        text = text.replace(
            "        self.gusset_results: List[GussetPlateDesignResult] = []",
            "        self.gusset_results: List[GussetPlateDesignResult] = []\n"
            "        self.beam_bracing_results: List[BeamBracingResult] = []",
            1,
        )
        text = text.replace(
            "        self.gusset_results = []",
            "        self.gusset_results = []\n        self.beam_bracing_results = []",
            1,
        )
        notes.append("initialized self.beam_bracing_results")

    if "def run_beam_bracing_scan(" not in text:
        anchor = "    # ==========================================================================\n    # ۸. منوی ۸: لیستوفر شفاف (BOM)"
        if anchor in text:
            text = text.replace(anchor, BACKEND_FB_METHODS + "\n" + anchor, 1)
            notes.append("added run_beam_bracing_scan & calc_beam_bracing_quick")

    old_w = "            if not any([self.typ_summary, self.pz_results, self.scwb_results]):"
    new_w = "            if not any([self.typ_summary, self.pz_results, self.scwb_results, self.beam_bracing_results]):"
    if old_w in text:
        text = text.replace(old_w, new_w, 1)
    old_wc = "                bom_report=self.bom_report,\n                embed_schematics=bool(embed_schematics),"
    new_wc = (
        "                bom_report=self.bom_report,\n"
        "                beam_bracing_results=self.beam_bracing_results or None,\n"
        "                embed_schematics=bool(embed_schematics),"
    )
    if "beam_bracing_results=" not in text and old_wc in text:
        text = text.replace(old_wc, new_wc, 1)
        notes.append("passed beam_bracing_results to Word exporter")

    return text, notes


FLYBRACE_PAGE_HTML = '''
      <!-- ==================== صفحه ۸: مهار جانبی و پیچشی تیرها (Fly-Brace) ==================== -->
      <section id="page-beambracing" class="page">
        <div class="page-header">
          <div>
            <div class="page-title">طراحی مهار جانبی و پیچشی تیرهای فولادی (Beam Bracing / Fly-Brace)</div>
            <div class="page-sub">کنترل Lb لرزه‌ای (بندهای ۱۰-۳-۲-۸-۱ و ۲ مبحث ۱۰) + سختی اعوجاجی جان و سخت‌کننده + نبشی مایل + جوش + صفحه مدفون و گل‌میخ (AISC 360 App.6 & ACI 318)</div>
          </div>
          <div class="toolbar">
            <select id="fbType">
              <option value="NODAL_TORSIONAL">مهار پیچشی نقطه‌ای (Fly-Brace به دال + سخت‌کننده)</option>
              <option value="POINT_LATERAL">مهار جانبی نقطه‌ای (Point Lateral Brace)</option>
              <option value="PANEL_LATERAL">مهار جانبی پانلی / نسبی (Panel Brace)</option>
            </select>
            <div class="field"><label>زاویه (°):</label><input type="number" id="fbAngle" value="45" min="25" max="65" class="ltr" style="width:52px;" /></div>
            <div class="field"><label>f'c دال:</label><input type="number" id="fbFc" value="25" class="ltr" style="width:52px;" /></div>
            <label class="chk"><input type="checkbox" id="fbHinge" /> محل مفصل پلاستیک (0.06Mr)</label>
            <button class="btn btn-success" onclick="App.runBeamBracingScan()">▶ اسکن و طراحی کل تیرهای مدل</button>
          </div>
        </div>

        <div class="kpi-row">
          <div class="kpi"><div class="k-lbl">کل تیرهای بررسی‌شده</div><div class="k-val" id="kpiFbTot">-</div></div>
          <div class="kpi warn"><div class="k-lbl">تیرهای نیازمند مهار (L > Lb)</div><div class="k-val" id="kpiFbNeed">-</div></div>
          <div class="kpi info"><div class="k-lbl">تعداد کل نقاط مهار (Fly-Brace)</div><div class="k-val" id="kpiFbQty">-</div></div>
          <div class="kpi ok"><div class="k-lbl">تیرهای قبول (OK)</div><div class="k-val" id="kpiFbOk">-</div></div>
          <div class="kpi bad"><div class="k-lbl">نیازمند بازنگری (NG)</div><div class="k-val" id="kpiFbNg">-</div></div>
        </div>

        <div class="card">
          <div class="card-title">
            <span>ماشین‌حساب سریع طراحی مهار جانبی تک‌تیر (تست آزاد هر مقطع — پیش‌فرض: IPE400 دهانه 7.5m)</span>
            <button class="btn btn-primary btn-sm" onclick="App.calcBeamBracingQuick()">▶ محاسبه و نمایش ۳بعدی تک‌تیر</button>
          </div>
          <div class="toolbar">
            <div class="field"><label>d(mm):</label><input type="number" id="fbQD" value="400" class="ltr" style="width:62px;" /></div>
            <div class="field"><label>bf:</label><input type="number" id="fbQBf" value="180" class="ltr" style="width:58px;" /></div>
            <div class="field"><label>tf:</label><input type="number" step="0.5" id="fbQTf" value="13.5" class="ltr" style="width:56px;" /></div>
            <div class="field"><label>tw:</label><input type="number" step="0.2" id="fbQTw" value="8.6" class="ltr" style="width:54px;" /></div>
            <div class="field"><label>دهانه L(m):</label><input type="number" step="0.1" id="fbQL" value="7.5" class="ltr" style="width:58px;" /></div>
            <div class="field"><label>Fy:</label><input type="number" id="fbQFy" value="240" class="ltr" style="width:56px;" /></div>
            <div class="field"><label>شکل‌پذیری:</label>
              <select id="fbQDuc"><option value="IMF">IMF (متوسط)</option><option value="SMF">SMF (ویژه)</option></select>
            </div>
            <div class="field"><label>تعداد مهار n (0=خودکار):</label><input type="number" id="fbQN" value="2" min="0" max="10" class="ltr" style="width:52px;" /></div>
          </div>
        </div>

        <div class="grid-5-7">
          <div class="card">
            <div class="card-title">
              <span>جدول مهار جانبی تیرهای مدل</span>
              <div class="toolbar">
                <input type="text" id="searchFb" placeholder="جستجو..." oninput="App.renderBeamBracingTable()" style="width:120px;" />
                <label class="chk"><input type="checkbox" id="chkFbOnlyNeed" checked onchange="App.renderBeamBracingTable()" /> فقط نیازمند مهار</label>
              </div>
            </div>
            <div class="table-wrap" style="max-height:480px;">
              <table>
                <thead><tr><th>طبقه</th><th>تیر</th><th>مقطع</th><th>L / Lb,max</th><th>n</th><th>نبشی</th><th>سخت‌کننده</th><th>وضعیت</th></tr></thead>
                <tbody id="tblFbBody"><tr><td colspan="8" style="text-align:center;color:var(--muted)">دکمه «اسکن کل تیرهای مدل» یا «محاسبه تک‌تیر» را بزنید.</td></tr></tbody>
              </table>
            </div>
          </div>

          <div class="card" style="display:flex;flex-direction:column;gap:10px;">
            <div class="card-title">
              <span id="fbDetailTitle">نمای ۳بعدی / ۲بعدی مهار جانبی (Fly-Brace) و جزئیات صفحه مدفون</span>
              <span id="fbDetailMeta" style="font-size:11px;color:var(--muted);"></span>
            </div>
            <div id="fbViewBox" class="svg-box" style="height:335px;"><span style="color:var(--muted)">روی یکی از تیرهای جدول کلیک کنید یا محاسبه تک‌تیر را بزنید</span></div>
            <div id="fbSummaryStrip" style="background:var(--bg);border:1px solid var(--border);border-radius:8px;padding:8px 10px;font-size:11.5px;line-height:1.75;color:var(--text);"></div>
            <div class="table-wrap" style="max-height:200px;">
              <table>
                <thead><tr><th>عنوان کنترل آیین‌نامه‌ای</th><th>بند</th><th>نیاز</th><th>ظرفیت</th><th>D/C</th><th>وضعیت</th></tr></thead>
                <tbody id="tblFbChecksBody"></tbody>
              </table>
            </div>
          </div>
        </div>
      </section>
'''


def _patch_html(text: str):
    notes = []
    if 'data-page="beambracing"' not in text:
        old_nav = (
            '      <button class="nav-btn" data-page="bracing"><span class="nav-num">۷</span>مهاربندها و سخت‌کننده تیر</button>\n'
            '      <button class="nav-btn" data-page="bom"><span class="nav-num">۸</span>لیستوفر (BOM)، شیت و گزارش</button>'
        )
        new_nav = (
            '      <button class="nav-btn" data-page="bracing"><span class="nav-num">۷</span>مهاربندها و سخت‌کننده تیر</button>\n'
            '      <button class="nav-btn" data-page="beambracing"><span class="nav-num">۸</span>مهار جانبی تیرها (Fly-Brace)</button>\n'
            '      <button class="nav-btn" data-page="bom"><span class="nav-num">۹</span>لیستوفر (BOM)، شیت و گزارش</button>'
        )
        if old_nav in text:
            text = text.replace(old_nav, new_nav, 1)
            notes.append("added Menu 8 (Beam Lateral Bracing) to sidebar")

    if 'id="page-beambracing"' not in text:
        anchor = "      <!-- ==================== صفحه ۸: لیستوفر (BOM)، شیت و گزارش‌ها ==================== -->"
        if anchor in text:
            text = text.replace(anchor, FLYBRACE_PAGE_HTML + "\n" + anchor, 1)
            notes.append("added page-beambracing section")
    return text, notes


THREE_FLYBRACE_FN = '''
  function _buildFlyBrace3D(item) {
    const M = _getMaterials();
    const root = new THREE.Group();
    const labels = [];
    const S = 0.001;

    const d = Math.max(0.22, (item.d_mm || 400) * S);
    const bf = Math.max(0.12, (item.bf_mm || 180) * S);
    const tf = Math.max(0.010, (item.tf_mm || 13.5) * S);
    const tw = Math.max(0.007, (item.tw_mm || 8.6) * S);
    const hw = Math.max(0.05, d - 2 * tf);
    const segLen = Math.max(1.3, d * 3.0);

    _buildISection(root, segLen, d, bf, tf, tw, M.beamSteel, -segLen / 2, M.edgeCol);

    const slabMat = new THREE.MeshStandardMaterial({ color: 0x94a3b8, roughness: 0.85, metalness: 0.05, transparent: true, opacity: 0.34, side: THREE.DoubleSide });
    const slabH = 0.13;
    const dxB = Math.max(0.25, (item.brace_dx_mm || item.d_mm || 400) * S);
    const slabW = Math.max(bf * 2.5, dxB * 2.5 + 0.4);
    _addBox(root, segLen, slabH, slabW, slabMat, [0, d / 2 + slabH / 2, dxB * 0.32], M.edgeCol);
    for (const bx of _lin(-segLen * 0.42, segLen * 0.42, 6)) {
      _addBolt(root, bx, d / 2 + 0.045, 0, 0.010, 0.09, 'y', M.boltMat);
    }

    if (item.stiffener_needed && item.stiffener_width_each_mm > 0) {
      const tst = Math.max(0.008, (item.stiffener_thickness_mm || 10) * S);
      const wst = Math.min((bf - tw) / 2 - 0.004, (item.stiffener_width_each_mm || 75) * S);
      _addBox(root, tst, hw, wst, M.plateOrange, [0, 0, tw / 2 + wst / 2], M.edgeCol);
      _addBox(root, tst, hw, wst, M.plateOrange, [0, 0, -(tw / 2 + wst / 2)], M.edgeCol);
      labels.push({ pos: [0, 0, -(bf / 2 + 0.10)], text: `Stiff: 2×${item.stiffener_width_each_mm}×${item.stiffener_thickness_mm}mm`, color: '#fb923c' });
    }

    if (item.bracing_type === 'NODAL_TORSIONAL' && item.n_braces > 0) {
      const epL = Math.max(0.14, (item.embed_plate_l_mm || 150) * S);
      const epW = Math.max(0.14, (item.embed_plate_w_mm || 150) * S);
      const epT = Math.max(0.010, (item.embed_plate_t_mm || 10) * S);
      const zEmb = dxB + bf * 0.25;
      _addBox(root, epL, epT, epW, M.plateAmber, [0, d / 2 - epT / 2, zEmb], M.edgeCol);

      const nSt = Math.max(2, item.stud_count || 4);
      const stH = Math.max(0.08, (item.stud_hef_mm || 100) * S);
      const stR = Math.max(0.008, ((item.stud_diam_mm || 16) * S) / 2);
      const xOffs = nSt >= 6 ? [-epL * 0.32, 0, epL * 0.32] : [-epL * 0.28, epL * 0.28];
      for (const sx of xOffs) {
        for (const sz of [-epW * 0.28, epW * 0.28]) {
          _addBolt(root, sx, d / 2 + stH / 2, zEmb + sz, stR, stH, 'y', M.boltMat);
          _addBolt(root, sx, d / 2 + stH, zEmb + sz, stR * 1.65, 0.012, 'y', M.boltMat);
        }
      }

      const pStart = new THREE.Vector3(0, -d / 2 + tf, bf * 0.28);
      const pEnd = new THREE.Vector3(0, d / 2 - epT, zEmb);
      const dir = new THREE.Vector3().subVectors(pEnd, pStart);
      const bLen = dir.length();
      const leg = Math.max(0.04, Math.min(0.12, (parseFloat((item.selected_profile || 'L50').replace(/[^0-9.]/g, '')) || 50) * S));
      const tAng = Math.max(0.006, leg * 0.12);

      const braceGrp = new THREE.Group();
      _addBox(braceGrp, tAng, bLen, leg, M.braceMat, [0, 0, 0], M.edgeCol);
      _addBox(braceGrp, leg, bLen, tAng, M.braceMat, [leg / 2 - tAng / 2, 0, -leg / 2 + tAng / 2], M.edgeCol);
      _addBox(braceGrp, 0.016, Math.min(bLen * 0.22, (item.weld_length_sel_mm || 50) * S), 0.016, M.weldRed, [0, bLen * 0.42, leg * 0.42], null);
      _addBox(braceGrp, 0.016, Math.min(bLen * 0.22, (item.weld_length_sel_mm || 50) * S), 0.016, M.weldRed, [0, -bLen * 0.42, leg * 0.42], null);

      const mid = new THREE.Vector3().addVectors(pStart, pEnd).multiplyScalar(0.5);
      braceGrp.position.copy(mid);
      braceGrp.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), dir.clone().normalize());
      root.add(braceGrp);

      labels.push(
        { pos: [0, mid.y, mid.z + 0.08], text: `Fly-Brace ${item.selected_profile} (L=${item.brace_length_mm}mm, Pu=${item.pu_axial_kN}kN)`, color: '#38bdf8' },
        { pos: [0, d / 2 + slabH + 0.06, zEmb], text: `Embed PL ${item.embed_plate_l_mm}×${item.embed_plate_w_mm}×${item.embed_plate_t_mm} | ${nSt}×Ø${item.stud_diam_mm}`, color: '#fbbf24' },
        { pos: [-segLen * 0.36, -d / 2 - 0.08, 0], text: `Span L=${item.span_L_m}m | n=${item.n_braces} (Lb=${item.actual_lb_m}m ≤ ${item.lb_max_m}m)`, color: '#34d399' }
      );
    } else if (item.n_braces > 0) {
      const hLen = 0.65;
      _addBox(root, 0.06, 0.06, hLen, M.braceMat, [0, -d / 2 + tf, bf / 2 + hLen / 2], M.edgeCol);
      labels.push(
        { pos: [0, -d / 2 - 0.05, bf / 2 + hLen * 0.6], text: `${item.bracing_type}: ${item.selected_profile} (Pbr=${item.pbr_horiz_kN}kN)`, color: '#38bdf8' }
      );
    } else {
      labels.push({ pos: [0, d / 2 + slabH + 0.08, 0], text: `No Bracing Needed (L=${item.span_L_m}m ≤ Lb,max=${item.lb_max_m}m)`, color: '#34d399' });
    }

    const box = new THREE.Box3().setFromObject(root);
    const c = box.getCenter(new THREE.Vector3());
    root.position.sub(c);
    for (const lb of labels) lb.pos = [lb.pos[0] - c.x, lb.pos[1] - c.y, lb.pos[2] - c.z];
    const sz = box.getSize(new THREE.Vector3());
    return { root, labels, radius: Math.max(sz.x, sz.y, sz.z) * 1.48 };
  }
'''


def _patch_three_viewers(text: str):
    notes = []
    if "function _buildFlyBrace3D(" not in text:
        anchor = "  // =========================================================================\n  // ۴. پنل غیرفعال"
        if anchor in text:
            text = text.replace(anchor, THREE_FLYBRACE_FN + "\n" + anchor, 1)
            notes.append("added _buildFlyBrace3D")
    if "showBeamBracing(" not in text:
        old_ret = "    showEBFLink(hostId, d, req) {\n      const vp = _getOrCreate(hostId, { supports3D: true });\n      vp.render({ svgHtml: SVGDrawers.drawEBFLink(d, req), threeBuilder: (x) => _buildEBFLink3D(x.d, x.req), data: { d, req } });\n    },"
        new_ret = old_ret + "\n    showBeamBracing(hostId, item) {\n      const vp = _getOrCreate(hostId, { supports3D: true });\n      vp.render({ svgHtml: SVGDrawers.drawBeamBracing(item), threeBuilder: _buildFlyBrace3D, data: item });\n    },"
        if old_ret in text:
            text = text.replace(old_ret, new_ret, 1)
            notes.append("exported showBeamBracing")
    return text, notes


SVG_FLYBRACE_FN = '''
  function drawBeamBracing(it) {
    const okCol = it.is_ok ? '#10b981' : '#ef4444';
    const positions = it.brace_positions_m || [];
    const L = Math.max(1, it.span_L_m || 6);
    const xL = 365, xR = 655, wSpan = xR - xL;
    let ptsSvg = '';
    for (const pm of positions) {
      const px = xL + (pm / L) * wSpan;
      ptsSvg += `<line x1="${px.toFixed(1)}" y1="100" x2="${px.toFixed(1)}" y2="178" stroke="#f97316" stroke-width="2.5" stroke-dasharray="5,3"/>
        <circle cx="${px.toFixed(1)}" cy="166" r="5" fill="#f97316" stroke="#fff" stroke-width="1.2"/>`;
    }
    return `<svg viewBox="0 0 690 285">
      ${_gridPattern('gFb', 26)}
      <rect width="690" height="285" fill="url(#gFb)"/>
      <text x="165" y="20" text-anchor="middle" fill="var(--text)" font-size="11.5" font-weight="800" font-family="Consolas">Cross-Section Detail (${it.beam_section})</text>
      <rect x="28" y="42" width="285" height="36" fill="#64748b" fill-opacity="0.32" stroke="#94a3b8" stroke-width="1.6"/>
      <text x="170" y="63" text-anchor="middle" fill="var(--muted)" font-size="10" font-family="Consolas">Concrete Slab / Composite Deck (Top Braced)</text>
      <rect x="65" y="78" width="84" height="11" fill="#38bdf8" stroke="#0284c7"/>
      <rect x="65" y="205" width="84" height="11" fill="#38bdf8" stroke="#0284c7"/>
      <rect x="102" y="89" width="10" height="116" fill="#38bdf8" stroke="#0284c7"/>
      ${it.stiffener_needed ? `<rect x="70" y="90" width="32" height="114" fill="#f97316" fill-opacity="0.45" stroke="#f97316" stroke-width="1.4"/><rect x="112" y="90" width="32" height="114" fill="#f97316" fill-opacity="0.45" stroke="#f97316" stroke-width="1.4"/>` : ''}
      ${it.bracing_type === 'NODAL_TORSIONAL' && it.n_braces > 0 ? `
        <rect x="218" y="78" width="56" height="8" fill="#eab308" stroke="#fff" stroke-width="1"/>
        <line x1="232" y1="78" x2="232" y2="54" stroke="#f8fafc" stroke-width="2.5"/><circle cx="232" cy="54" r="3" fill="#f8fafc"/>
        <line x1="260" y1="78" x2="260" y2="54" stroke="#f8fafc" stroke-width="2.5"/><circle cx="260" cy="54" r="3" fill="#f8fafc"/>
        <line x1="138" y1="205" x2="246" y2="86" stroke="#38bdf8" stroke-width="8" stroke-linecap="round"/>
        <line x1="138" y1="205" x2="160" y2="181" stroke="#ef4444" stroke-width="4"/>
        <line x1="224" y1="110" x2="246" y2="86" stroke="#ef4444" stroke-width="4"/>
        <text x="212" y="168" fill="#38bdf8" font-size="10.5" font-weight="800" font-family="Consolas">${it.selected_profile}</text>
        <text x="212" y="183" fill="#f59e0b" font-size="9.5" font-weight="700" font-family="Consolas">Pu=${it.pu_axial_kN} kN (θ=${it.brace_angle_deg}°)</text>
        <text x="212" y="197" fill="#ef4444" font-size="9.2" font-family="Consolas">Weld: aw=${it.weld_aw_mm}, L=${it.weld_length_sel_mm}mm</text>
        <text x="165" y="246" text-anchor="middle" fill="#eab308" font-size="10" font-weight="700" font-family="Consolas">Embed: PL${it.embed_plate_l_mm}×${it.embed_plate_w_mm}×${it.embed_plate_t_mm} | ${it.stud_count}×Ø${it.stud_diam_mm} (Vu=${it.stud_vu_kN}, Tu=${it.stud_tu_kN}kN)</text>
      ` : `<text x="170" y="248" text-anchor="middle" fill="${okCol}" font-size="10.5" font-weight="700" font-family="Consolas">${it.n_braces > 0 ? `${it.bracing_type}: ${it.selected_profile} | Pbr=${it.pbr_horiz_kN} kN` : 'تیر بدون نیاز به مهار میانی (L ≤ Lb,max)'}</text>`}
      ${it.stiffener_needed ? `<text x="165" y="264" text-anchor="middle" fill="#fb923c" font-size="10" font-weight="700" font-family="Consolas">Web Stiffener: 2×(${it.stiffener_width_each_mm}×${it.stiffener_thickness_mm}mm) | bs=${it.stiffener_bs_total_mm}mm</text>` : ''}
      <line x1="335" y1="16" x2="335" y2="270" stroke="var(--border)" stroke-dasharray="4,4"/>
      <text x="510" y="20" text-anchor="middle" fill="var(--text)" font-size="11.5" font-weight="800" font-family="Consolas">Beam Elevation & Brace Spacing (${it.ductility})</text>
      <rect x="${xL - 16}" y="82" width="16" height="118" fill="#475569" stroke="#94a3b8"/>
      <rect x="${xR}" y="82" width="16" height="118" fill="#475569" stroke="#94a3b8"/>
      <rect x="${xL}" y="114" width="${wSpan}" height="52" fill="#1e3a5f" fill-opacity="0.6" stroke="#38bdf8" stroke-width="1.8"/>
      <rect x="${xL}" y="114" width="${wSpan}" height="7" fill="#38bdf8"/>
      <rect x="${xL}" y="159" width="${wSpan}" height="7" fill="#38bdf8"/>
      ${ptsSvg}
      ${_dimH(xL, xR, 92, `Span L = ${it.span_L_m} m`, 10.5, '#38bdf8')}
      <text x="510" y="210" text-anchor="middle" fill="${okCol}" font-size="11" font-weight="800" font-family="Consolas">Lb,actual = ${it.actual_lb_m} m  ${it.actual_lb_m <= it.lb_max_m + 1e-3 ? '≤' : '>'}  Lb,max = ${it.lb_max_m} m  (n = ${it.n_braces})</text>
      <text x="510" y="232" text-anchor="middle" fill="var(--muted)" font-size="10" font-family="Consolas">Mr = ${it.mr_kNm} kN·m | Mbr = ${it.mbr_kNm} kN·m | βbr = ${it.beta_br_req_kNm_rad} / ${it.beta_br_prov_kNm_rad}</text>
      <text x="510" y="252" text-anchor="middle" fill="var(--text)" font-size="10" font-family="Consolas">Max DCR = ${it.max_dcr}  |  Status: ${it.is_ok ? 'PASS (OK)' : 'CHECK (NG)'}</text>
    </svg>`;
  }
'''


def _patch_svg_drawers(text: str):
    notes = []
    if "function drawBeamBracing(" not in text:
        old_ret = "  return { drawSection, drawConnection, drawSCWB, drawPanelZone, drawCutMap, drawFloorPlan, drawGussetPlate, drawEBFLink };"
        new_ret = SVG_FLYBRACE_FN + "\n  return { drawSection, drawConnection, drawSCWB, drawPanelZone, drawCutMap, drawFloorPlan, drawGussetPlate, drawEBFLink, drawBeamBracing };"
        if old_ret in text:
            text = text.replace(old_ret, new_ret, 1)
            notes.append("added & exported drawBeamBracing")
    return text, notes


APP_FLYBRACE_JS = '''
  // ==================== منوی ۸: مهار جانبی و پیچشی تیرها (Fly-Brace) ====================
  async function runBeamBracingScan() {
    const req = {
      bracing_type: $('fbType').value,
      brace_angle_deg: Number($('fbAngle').value) || 45,
      fc_slab_mpa: Number($('fbFc').value) || 25,
      at_plastic_hinge: $('fbHinge').checked,
      fixed_only: true,
    };
    const d = await callApi('run_beam_bracing_scan', [req], 'در حال اسکن و طراحی مهار جانبی کل تیرهای مدل...');
    if (!d) return;
    state.fbRows = d.rows || [];
    $('kpiFbTot').textContent = d.total;
    $('kpiFbNeed').textContent = d.need_count;
    $('kpiFbQty').textContent = d.total_braces_qty;
    $('kpiFbOk').textContent = d.passed;
    $('kpiFbNg').textContent = d.failed;
    renderBeamBracingTable();
    if (state.fbRows.length) selectBeamBracingRow(0);
    toast(`کنترل مهار جانبی ${d.total} تیر کامل شد (${d.need_count} تیر نیازمند ${d.total_braces_qty} نقطه مهار).`);
  }

  async function calcBeamBracingQuick() {
    const req = {
      d_mm: Number($('fbQD').value) || 400,
      bf_mm: Number($('fbQBf').value) || 180,
      tf_mm: Number($('fbQTf').value) || 13.5,
      tw_mm: Number($('fbQTw').value) || 8.6,
      span_L_m: Number($('fbQL').value) || 7.5,
      fy_mpa: Number($('fbQFy').value) || 240,
      ductility: $('fbQDuc').value,
      n_braces: Number($('fbQN').value) || 0,
      bracing_type: $('fbType').value,
      brace_angle_deg: Number($('fbAngle').value) || 45,
      fc_slab_mpa: Number($('fbFc').value) || 25,
      at_plastic_hinge: $('fbHinge').checked,
    };
    const item = await callApi('calc_beam_bracing_quick', [req], 'در حال طراحی مهار جانبی تک‌تیر...');
    if (!item) return;
    renderBeamBracingDetail(item);
    toast(`طراحی تک‌تیر انجام شد: ${item.selected_profile} | n=${item.n_braces} | Max DCR=${item.max_dcr}`);
  }

  function renderBeamBracingTable() {
    const q = ($('searchFb') ? $('searchFb').value : '').toLowerCase();
    const onlyNeed = $('chkFbOnlyNeed') ? $('chkFbOnlyNeed').checked : false;
    const list = (state.fbRows || []).map((r, i) => ({ r, i })).filter(({ r }) =>
      (!onlyNeed || r.bracing_needed) &&
      (!q || r.beam_label.toLowerCase().includes(q) || r.beam_section.toLowerCase().includes(q) || r.story.toLowerCase().includes(q))
    );
    const body = $('tblFbBody');
    if (!body) return;
    if (!list.length) {
      body.innerHTML = '<tr><td colspan="8" style="text-align:center;color:var(--muted)">موردی برای نمایش وجود ندارد.</td></tr>';
      return;
    }
    body.innerHTML = list.slice(0, 250).map(({ r, i }) => `<tr onclick="App.selectBeamBracingRow(${i})" id="tr-fb-${i}">
      <td class="ltr">${r.story}</td>
      <td class="ltr" style="font-weight:700;">${r.beam_label}</td>
      <td class="ltr">${r.beam_section}</td>
      <td class="num">${r.span_L_m} / ${r.lb_max_m}m</td>
      <td class="num">${r.n_braces}</td>
      <td class="ltr">${r.selected_profile}</td>
      <td class="ltr">${r.stiffener_needed ? `2×${r.stiffener_width_each_mm}×${r.stiffener_thickness_mm}` : '-'}</td>
      <td>${!r.bracing_needed ? '<span class="pill info">بی‌نیاز</span>' : (r.is_ok ? '<span class="pill ok">OK</span>' : '<span class="pill bad">NG</span>')}</td>
    </tr>`).join('');
  }

  function selectBeamBracingRow(idx) {
    const item = (state.fbRows || [])[idx];
    if (!item) return;
    document.querySelectorAll('#tblFbBody tr').forEach((tr) => tr.classList.remove('selected'));
    const el = $('tr-fb-' + idx);
    if (el) el.classList.add('selected');
    renderBeamBracingDetail(item);
  }

  function renderBeamBracingDetail(it) {
    $('fbDetailTitle').textContent = `مهار جانبی تیر ${it.beam_label} (${it.beam_section} — ${it.ductility}) | ${it.story}`;
    $('fbDetailMeta').textContent = `L=${it.span_L_m}m | Lb,max=${it.lb_max_m}m | n=${it.n_braces} | Max DCR=${it.max_dcr}`;
    if (typeof ThreeViewers !== 'undefined') ThreeViewers.showBeamBracing('fbViewBox', it);
    else if ($('fbViewBox')) $('fbViewBox').innerHTML = SVGDrawers.drawBeamBracing(it);

    $('fbSummaryStrip').innerHTML =
      `<div><b>نیاز مهاربندی:</b> Mr = <span class="ltr">${it.mr_kNm} kN·m</span> | Mbr = <span class="ltr">${it.mbr_kNm} kN·m</span> | نیروی افقی Fh = <b>${it.pbr_horiz_kN} kN</b> | نیروی محوری عضو مایل Pu = <b>${it.pu_axial_kN} kN</b></div>` +
      `<div><b>سختی و سخت‌کننده:</b> βT = <span class="ltr">${it.beta_t_kNm_rad}</span> | βsec = <span class="ltr">${it.beta_sec_unstiff_kNm_rad} → ${it.beta_sec_final_kNm_rad}</span> | βbr = <b>${it.beta_br_req_kNm_rad}</b> (تأمین‌شده: <b>${it.beta_br_prov_kNm_rad}</b>) | سخت‌کننده: <b>${it.stiffener_needed ? `2×(${it.stiffener_width_each_mm}×${it.stiffener_thickness_mm}mm)` : 'نیاز ندارد'}</b></div>` +
      `<div><b>عضو و صفحه مدفون:</b> نبشی <b>${it.selected_profile}</b> (L=${it.brace_length_mm}mm، جوش aw=${it.weld_aw_mm}/L=${it.weld_length_sel_mm}mm) | صفحه مدفون <b>PL${it.embed_plate_l_mm}×${it.embed_plate_w_mm}×${it.embed_plate_t_mm}</b> با <b>${it.stud_count}×Ø${it.stud_diam_mm}</b> (Vu=${it.stud_vu_kN}, Tu=${it.stud_tu_kN} kN)</div>`;

    $('tblFbChecksBody').innerHTML = (it.checks || []).map((c) => `<tr>
      <td>${c.name}</td><td class="ltr">${c.clause}</td>
      <td class="num">${c.demand}</td><td class="num">${c.capacity} ${c.unit}</td>
      <td class="num">${c.dcr}</td>
      <td>${c.is_ok ? '<span class="pill ok">OK</span>' : '<span class="pill bad">NG</span>'}</td>
    </tr>`).join('');
  }
'''


def _patch_app_js(text: str):
    notes = []
    if "fbRows:" not in text:
        text = text.replace("    gussetsData: [],", "    gussetsData: [],\n    fbRows: [],", 1)
        notes.append("added fbRows state")
    if "async function runBeamBracingScan(" not in text:
        anchor = "  // ==================== منوی ۸: BOM، نقشه برش و گزارش‌ها ===================="
        if anchor in text:
            text = text.replace(anchor, APP_FLYBRACE_JS + "\n" + anchor, 1)
            notes.append("added beam bracing UI handlers")
    if "runBeamBracingScan," not in text:
        text = text.replace(
            "runStiffenersBracing, selectGusset, calcEbfQuick,",
            "runStiffenersBracing, selectGusset, calcEbfQuick,\n    runBeamBracingScan, calcBeamBracingQuick, renderBeamBracingTable, selectBeamBracingRow,",
            1,
        )
        notes.append("exported beam bracing handlers")
    return text, notes


WORD_CH6_FN = '''
def _add_beam_bracing_chapter(
    b: _CalcDocBuilder,
    bracing_results: List[Any],
    max_detailed: int = 5,
) -> None:
    need_list = [r for r in bracing_results if getattr(r, "bracing_needed", False)]
    b.doc.add_page_break()
    b.add_h("۶. طراحی مهار جانبی و پیچشی تیرهای فولادی (Beam Bracing / Fly-Brace)", level=1, size=14.5)
    b.add_p(
        f"مطابق بندهای ۱۰-۳-۲-۸-۱ (IMF) و ۱۰-۳-۲-۸-۲ (SMF) مبحث دهم و پیوست ۶ آیین‌نامه AISC 360، "
        f"تعداد {len(bracing_results)} تیر قاب خمشی کنترل شد که از این میان {len(need_list)} تیر دارای دهانه بیشتر از "
        f"حداکثر فاصله مجاز (Lb,max) بوده و در مجموع نیازمند {sum(r.n_braces for r in need_list)} نقطه مهار جانبی/پیچشی هستند.",
        bold=True,
    )

    b.add_step_banner("روابط مبنای آیین‌نامه‌ای مهار پیچشی نقطه‌ای (Fly-Brace به دال بتنی)", "مبحث ۱۰ / AISC 360 App.6")
    b.add_mathcad_block([
        (
            "حداکثر فاصله مجاز مهار جانبی لرزه‌ای (Lb,max)",
            _mv("L", "b,max") + _mr(" = ") + _mv("k", "b") + _mv("r", "y") + _mfrac(_mv("E"), _mv("R", "y") + _mv("F", "y"))
            + _mr("    (IMF: k_b = 0.17  |  SMF: k_b = 0.086)"),
            "بند ۱۰-۳-۲-۸", None,
        ),
        (
            "لنگر مهاربندی و سختی ایده‌آل سیستم (βT)",
            _mv("M", "br") + _mr(" = 0.02") + _mv("M", "r") + _mr("   |   ")
            + _mv("β", "T") + _mr(" = ") + _mfrac(_mr("1"), _mr("φ")) + _mfrac(_mr("2.4") + _mv("L") + _mv("M", "r", "2"), _mv("n") + _mv("E") + _mv("I", "y,eff") + _mv("C", "b", "2")),
            "φ = 0.75", None,
        ),
        (
            "سختی اعوجاجی جان با سخت‌کننده و سختی مورد نیاز مهاربند",
            _mv("β", "sec") + _mr(" = ") + _mfrac(_mr("3.3") + _mv("E"), _mv("h", "0"))
            + _mparen(_mfrac(_mr("1.5") + _mv("h", "0") + _mv("t", "w", "3"), _mr("12")) + _mr(" + ") + _mfrac(_mv("t", "st") + _mv("b", "s", "3"), _mr("12")))
            + _mr("   ⇒   ") + _mv("β", "br") + _mr(" = ") + _mfrac(_mv("β", "T"), _mr("1 - ") + _mfrac(_mv("β", "T"), _mv("β", "sec"))),
            "AISC 360 App.6", None,
        ),
        (
            "نیروی محوری عضو مایل (Fly-Brace) و سختی تأمین‌شده",
            _mv("P", "u") + _mr(" = ") + _mfrac(_mv("M", "br"), _mv("h", "0") + _mr("·cosθ")) + _mr("   |   ")
            + _mv("β", "br,prov") + _mr(" = ") + _mfrac(_mv("E") + _mv("A", "g") + _mv("h", "0", "2") + _mr("cos²θ"), _mv("L", "brace")),
            "کنترل مقاومت + سختی", None,
        ),
    ])

    if not need_list:
        b.add_p("تمامی تیرهای مدل دارای طول آزاد کمتر از حد مجاز Lb,max هستند و نیازی به مهار میانی ندارند.", bold=True)
        return

    b.add_h("۶-۱. جدول خلاصه طراحی مهار جانبی تیرهای نیازمند مهار", level=2, size=12)
    rows = [
        [
            r.story, r.beam_label, r.beam_section, f"{r.span_L_m:.2f} / {r.lb_max_m:.2f}",
            str(r.n_braces), r.selected_profile,
            f"2×{r.stiffener_width_each_mm:.0f}×{r.stiffener_thickness_mm:.0f}" if r.stiffener_needed else "-",
            f"PL{r.embed_plate_l_mm:.0f}×{r.embed_plate_t_mm:.0f} ({r.stud_count}×Ø{r.stud_diam_mm:.0f})",
            "قبول (OK)" if r.is_ok else "رد (NG)",
        ]
        for r in need_list[:35]
    ]
    b.make_table(
        ["طبقه", "تیر", "مقطع", "L / Lb,max (m)", "n", "نبشی مایل", "سخت‌کننده جان", "صفحه مدفون / گل‌میخ", "وضعیت"],
        rows, status_col=8,
    )

    detailed = []
    seen = set()
    for r in need_list:
        sig = (r.beam_section, r.ductility, r.n_braces, r.selected_profile)
        if sig not in seen:
            seen.add(sig)
            detailed.append(r)
        if len(detailed) >= max_detailed:
            break

    b.add_h(f"۶-۲. حل تشریحی گام‌به‌گام برای {len(detailed)} تیپ شاخص مهار جانبی تیر", level=2, size=12)
    for r in detailed:
        b.add_step_banner(
            f"تیر {r.beam_label} ({r.beam_section} — {r.ductility}) | طبقه {r.story} | L = {r.span_L_m} m",
            f"نبشی {r.selected_profile} | n={r.n_braces} | Max D/C = {r.max_dcr:.3f}",
        )
        steps = [
            (
                "کنترل طول مهارنشده و تعیین تعداد مهار (n)",
                _mv("L", "b,max") + _mr(f" = {r.lb_max_m:.2f} m < L = {r.span_L_m:.2f} m  ⇒  n = {r.n_braces}  ⇒  ")
                + _mv("L", "b,act") + _mr(f" = {r.actual_lb_m:.2f} m ≤ {r.lb_max_m:.2f} m"),
                "بند ۱۰-۳-۲-۸", r.actual_lb_m <= r.lb_max_m + 1e-3,
            ),
            (
                "لنگر و نیروی مهاربندی بال فشاری",
                _mv("M", "r") + _mr(f" = {r.mr_kNm:.1f} kN·m  ⇒  ") + _mv("M", "br") + _mr(f" = {r.mbr_kNm:.2f} kN·m  ⇒  ")
                + _mv("P", "u") + _mr(" = ") + _mfrac(_mr(f"{r.mbr_kNm:.2f}"), _mr(f"{r.h0_mm/1000:.3f}×cos{r.brace_angle_deg:.0f}°"))
                + _mr(f" = {r.pu_axial_kN:.2f} kN"),
                f"Fh = {r.pbr_horiz_kN:.2f} kN", None,
            ),
            (
                "سختی سیستم (βT)، جان با سخت‌کننده (βsec) و سختی مهاربند (βbr)",
                _mv("β", "T") + _mr(f" = {r.beta_t_kNm_rad:.1f} ,  ") + _mv("β", "sec")
                + _mr(f" = {r.beta_sec_unstiff_kNm_rad:.1f} → {r.beta_sec_final_kNm_rad:.1f}  ⇒  ")
                + _mv("β", "br,req") + _mr(f" = {r.beta_br_req_kNm_rad:.1f} ≤ {r.beta_br_prov_kNm_rad:.1f} kN·m/rad"),
                f"سخت‌کننده: 2×{r.stiffener_width_each_mm:.0f}×{r.stiffener_thickness_mm:.0f}" if r.stiffener_needed else "بدون سخت‌کننده",
                r.beta_br_prov_kNm_rad >= r.beta_br_req_kNm_rad,
            ),
            (
                "کنترل عضو مهاربند، جوش و گل‌میخ‌های صفحه مدفون",
                _mr(f"{r.selected_profile} (L={r.brace_length_mm:.0f}mm, KL/r={r.slenderness_klr:.1f}, φPc={r.phi_pn_comp_kN:.1f}kN)  |  "
                    f"Weld aw={r.weld_aw_mm:.0f}/L={r.weld_length_sel_mm:.0f}mm  |  {r.stud_count}×Ø{r.stud_diam_mm:.0f} (Inter={r.stud_interaction_dcr:.3f})"),
                "قبول (OK)" if r.is_ok else "رد (NG)", r.is_ok,
            ),
        ]
        b.add_mathcad_block(steps)
'''


def _patch_word(text: str):
    notes = []
    if "def _add_beam_bracing_chapter(" not in text:
        anchor = "def export_calculation_book_docx("
        if anchor in text:
            text = text.replace(anchor, WORD_CH6_FN + "\n\n" + anchor, 1)
            notes.append("added _add_beam_bracing_chapter")

    if "beam_bracing_results:" not in text:
        text = text.replace(
            "    bom_report: Optional[ProjectBOMReport] = None,\n    embed_schematics: bool = True,",
            "    bom_report: Optional[ProjectBOMReport] = None,\n    beam_bracing_results: Optional[List[Any]] = None,\n    embed_schematics: bool = True,",
            1,
        )
        old_save = "        doc.save(out_path)"
        new_save = "        if beam_bracing_results:\n            _add_beam_bracing_chapter(b, beam_bracing_results)\n\n        doc.save(out_path)"
        if old_save in text:
            text = text.replace(old_save, new_save, 1)
            notes.append("hooked Chapter 6 into export_calculation_book_docx")

    if "Any" not in text.split("from typing import ")[1].splitlines()[0]:
        text = text.replace("from typing import List, Optional, Tuple", "from typing import Any, List, Optional, Tuple", 1)
    return text, notes


def _patch_dxf_exporter(text: str):
    notes = []
    if "build_beam_bracing_detail_sheet" not in text:
        text = text.replace(
            "from reports.dxf.sheet_connections import (",
            "from reports.dxf.sheet_beam_bracing import build_beam_bracing_detail_sheet\nfrom reports.dxf.sheet_connections import (",
            1,
        )
        text = text.replace(
            "    include_panel_zone: bool = True",
            "    include_panel_zone: bool = True\n    include_beam_bracing: bool = True",
            1,
        )
        text = text.replace(
            "    pz_results: Optional[List[JointPanelZoneResult]] = None,",
            "    pz_results: Optional[List[JointPanelZoneResult]] = None,\n    beam_bracing_results: Optional[List[Any]] = None,",
            1,
        )
        old_cn = (
            "        if (opts.include_connections and typ_summary and typ_summary.types) or (opts.include_panel_zone and pz_results):\n"
            "            doc_cn = create_standard_dxf_doc(units_mm=True)\n"
            "            mgr_cn = A1SheetManager(doc_cn, scale=10.0, project_name=project_name, consultant_name=opts.consultant_name)\n"
            '            n_conn = build_connection_detail_sheets(mgr_cn, typ_summary, snap=snap, sheet_code_prefix="S-05") if (opts.include_connections and typ_summary and typ_summary.types) else 0\n'
            '            n_pz = build_panel_zone_detail_sheet(mgr_cn, pz_results, sheet_code="S-06") if (opts.include_panel_zone and pz_results) else 0\n'
            "            if (n_conn + n_pz) > 0:\n"
            '                fp = out_path / "03_Connections_And_PanelZone.dxf"\n'
            "                doc_cn.saveas(fp)\n"
            '                res.files.append({"name": fp.name, "path": str(fp), "sheets": n_conn + n_pz, "desc": "دیتیل ۳بعدی/۲بعدی اتصالات + جدول Schedule + چشمه اتصال (mm)"})\n'
            "                res.total_sheets += (n_conn + n_pz)\n"
            '                log.info(f"✔ {fp.name} ({n_conn + n_pz} شیت)")'
        )
        new_cn = (
            "        if (opts.include_connections and typ_summary and typ_summary.types) or (opts.include_panel_zone and pz_results) or opts.include_beam_bracing:\n"
            "            doc_cn = create_standard_dxf_doc(units_mm=True)\n"
            "            mgr_cn = A1SheetManager(doc_cn, scale=10.0, project_name=project_name, consultant_name=opts.consultant_name)\n"
            '            n_conn = build_connection_detail_sheets(mgr_cn, typ_summary, snap=snap, sheet_code_prefix="S-05") if (opts.include_connections and typ_summary and typ_summary.types) else 0\n'
            '            n_pz = build_panel_zone_detail_sheet(mgr_cn, pz_results, sheet_code="S-06") if (opts.include_panel_zone and pz_results) else 0\n'
            '            n_fb = build_beam_bracing_detail_sheet(mgr_cn, snap, bracing_results=beam_bracing_results, sheet_code="S-07") if opts.include_beam_bracing else 0\n'
            "            if (n_conn + n_pz + n_fb) > 0:\n"
            '                fp = out_path / "03_Connections_And_PanelZone.dxf"\n'
            "                doc_cn.saveas(fp)\n"
            '                res.files.append({"name": fp.name, "path": str(fp), "sheets": n_conn + n_pz + n_fb, "desc": "دیتیل اتصالات + چشمه اتصال + مهار جانبی تیرها Fly-Brace (mm)"})\n'
            "                res.total_sheets += (n_conn + n_pz + n_fb)\n"
            '                log.info(f"✔ {fp.name} ({n_conn + n_pz + n_fb} شیت)")'
        )
        if old_cn in text:
            text = text.replace(old_cn, new_cn, 1)
            notes.append("added S-07 Beam Lateral Bracing sheet to DXF exporter")
    return text, notes


def _patch_dxf_ui_hooks() -> None:
    def _b(t: str):
        n = []
        if "include_beam_bracing=" not in t:
            t = t.replace(
                '                include_panel_zone=bool(od.get("include_panel_zone", True)),',
                '                include_panel_zone=bool(od.get("include_panel_zone", True)),\n                include_beam_bracing=bool(od.get("include_beam_bracing", True)),',
                1,
            )
            t = t.replace(
                "                pz_results=self.pz_results or None,",
                "                pz_results=self.pz_results or None,\n                beam_bracing_results=self.beam_bracing_results or None,",
                1,
            )
            n.append("passed beam_bracing_results to DXF exporter")
        return t, n

    def _h(t: str):
        n = []
        if 'id="dxfFb"' not in t:
            t = t.replace(
                '<label class="chk"><input type="checkbox" id="dxfPz" checked /> چشمه اتصال</label>',
                '<label class="chk"><input type="checkbox" id="dxfPz" checked /> چشمه اتصال</label>\n            <label class="chk"><input type="checkbox" id="dxfFb" checked /> مهار جانبی تیر (Fly-Brace)</label>',
                1,
            )
            n.append("added dxfFb checkbox in BOM/DXF bar")
        return t, n

    def _j(t: str):
        n = []
        if "include_beam_bracing:" not in t:
            t = t.replace(
                "      include_panel_zone: $('dxfPz') ? $('dxfPz').checked : true,",
                "      include_panel_zone: $('dxfPz') ? $('dxfPz').checked : true,\n      include_beam_bracing: $('dxfFb') ? $('dxfFb').checked : true,",
                1,
            )
            n.append("wired dxfFb option to exportDXFPackage")
        return t, n

    patch_file("ui_web/backend_api.py", _b, check_python=True)
    patch_file("ui_web/assets/index.html", _h, check_python=False)
    patch_file("ui_web/assets/app.js", _j, check_python=False)


def main() -> None:
    print("=" * 76)
    print("اتصال یکپارچه ماژول مهار جانبی تیرها (UI + 3D + Word + AutoCAD DXF)")
    print("=" * 76)
    patch_file("ui_web/backend_api.py", _patch_backend, check_python=True)
    patch_file("ui_web/assets/index.html", _patch_html, check_python=False)
    patch_file("ui_web/assets/three_viewers.js", _patch_three_viewers, check_python=False)
    patch_file("ui_web/assets/svg_drawers.js", _patch_svg_drawers, check_python=False)
    patch_file("ui_web/assets/app.js", _patch_app_js, check_python=False)
    patch_file("reports/word_exporter.py", _patch_word, check_python=True)
    patch_file("reports/dxf/exporter.py", _patch_dxf_exporter, check_python=True)
    _patch_dxf_ui_hooks()
    print("=" * 76)
    print("تمام! حالا 'python main.py' را اجرا کنید.")


if __name__ == "__main__":
    main()