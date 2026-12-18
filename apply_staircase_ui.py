# -*- coding: utf-8 -*-
"""
apply_staircase_ui.py  (گام ۲-الف)
اتصال یکپارچه هسته راهپله فولادی (design/staircase) به رابط کاربری دسکتاپ SteelConnPro v2.0:
  ۱. ui_web/backend_api.py   : افزودن ۵ متد API (پلان تعاملی، استخراج باکس، لایه‌های دیتیل، پیش‌نمایش معماری و طراحی کامل)
  ۲. ui_web/assets/index.html: افزودن منوی ۹ «طراحی راهپله فولادی» (۴ زیرتب) + اتصال stair_ui.js
  ۳. ui_web/assets/app.js    : همگام‌سازی خودکار طبقات و فراخوانی StairUI.onPageOpen هنگام باز کردن منوی ۹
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

    bak = p.with_suffix(p.suffix + ".st2a.bak")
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


BACKEND_STAIR_METHODS = '''
    # ==========================================================================
    # ۹. منوی ۹: طراحی جامع راهپله فولادی (انتخاب روی پلان + معماری + بارگذاری + اتصالات)
    # ==========================================================================
    @staticmethod
    def _dict_to_stair_config(req: Dict[str, Any]) -> StairConfigInput:
        raw_layers = req.get("custom_layers")
        layers = [StairMaterialLayer.from_dict(x) for x in raw_layers] if isinstance(raw_layers, list) and raw_layers else None
        return StairConfigInput(
            stair_layout=str(req.get("stair_layout", "TWO_FLIGHT")),
            deck_system=str(req.get("deck_system", "METAL_DECK")),
            occupancy=str(req.get("occupancy", "RESIDENTIAL")),
            box_length_clear_m=float(req.get("box_length_clear_m", 4.80)),
            box_width_clear_m=float(req.get("box_width_clear_m", 2.50)),
            story_height_m=float(req.get("story_height_m", 3.20)),
            top_beam_depth_m=float(req.get("top_beam_depth_m", 0.40)),
            finish_thick_m=float(req.get("finish_thick_m", 0.10)),
            flight_width_override_m=float(req.get("flight_width_override_m", 0.0) or 0.0),
            landing_floor_len_override_m=float(req.get("landing_floor_len_override_m", 0.0) or 0.0),
            landing_mid_len_override_m=float(req.get("landing_mid_len_override_m", 0.0) or 0.0),
            eye_gap_override_m=float(req.get("eye_gap_override_m", 0.0) or 0.0),
            riser_h_override_cm=float(req.get("riser_h_override_cm", 0.0) or 0.0),
            tread_b_override_cm=float(req.get("tread_b_override_cm", 0.0) or 0.0),
            n_risers_override=int(req.get("n_risers_override", 0) or 0),
            live_load_kN_m2=float(req.get("live_load_kN_m2", 5.0)),
            floor_landing_built_with_slab=bool(req.get("floor_landing_built_with_slab", False)),
            include_eye_in_load=bool(req.get("include_eye_in_load", True)),
            use_ramp_load_for_landing=bool(req.get("use_ramp_load_for_landing", False)),
            custom_layers=layers,
            stringers_per_flight=int(req.get("stringers_per_flight", 2) or 2),
            stringer_profile_override=str(req.get("stringer_profile_override", "AUTO")),
            landing_beam_profile_override=str(req.get("landing_beam_profile_override", "AUTO")),
            steel_grade=str(req.get("steel_grade", "ST37")),
            weld_electrode=str(req.get("weld_electrode", "E70")),
            weld_inspection=str(req.get("weld_inspection", "SHOP_VISUAL")),
            support_connection_type=str(req.get("support_connection_type", "STEEL_BEAM_DOUBLE_ANGLE")),
            fc_concrete_mpa=float(req.get("fc_concrete_mpa", 25.0)),
            seismic_isolation_p6=bool(req.get("seismic_isolation_p6", True)),
            lateral_bracing_at_kinks=bool(req.get("lateral_bracing_at_kinks", False)),
            confirmed_by_user=bool(req.get("confirmed_by_user", False)),
        )

    def get_stair_plan_data(self, story: Optional[str] = None) -> Dict[str, Any]:
        try:
            if self.snapshot is None:
                return _ok({"has_snapshot": False, "stories": [], "story": "", "beams": [], "columns": [], "bounds": {}})
            stories = self._get_sorted_stories()
            target = story if (story and story in stories) else (stories[0] if stories else "")
            beams_out, cols_out, xs, ys = [], [], [], []
            for bm in self.snapshot.beams.values():
                if target and bm.story != target:
                    continue
                x1, y1, x2, y2 = bm.coord_i[0], bm.coord_i[1], bm.coord_j[0], bm.coord_j[1]
                xs.extend([x1, x2]); ys.extend([y1, y2])
                beams_out.append({"label": bm.label, "pin_status": bm.pin_status, "x1": round(x1, 3), "y1": round(y1, 3), "x2": round(x2, 3), "y2": round(y2, 3)})
            for col in self.snapshot.columns.values():
                if target and col.story != target:
                    continue
                cx, cy = col.coord_i[0], col.coord_i[1]
                xs.append(cx); ys.append(cy)
                cols_out.append({"label": col.label, "x": round(cx, 3), "y": round(cy, 3)})
            bounds = {"min_x": min(xs) if xs else 0.0, "max_x": max(xs) if xs else 10.0, "min_y": min(ys) if ys else 0.0, "max_y": max(ys) if ys else 10.0}
            return _ok({"has_snapshot": True, "stories": stories, "story": target, "beams": beams_out, "columns": cols_out, "bounds": bounds})
        except Exception as exc:
            return _err(exc)

    def extract_stair_box(self, req: Dict[str, Any]) -> Dict[str, Any]:
        try:
            if self.snapshot is None:
                return _err("ابتدا مدل ETABS یا Snapshot را در منوی ۱ بارگذاری کنید.")
            ex = extract_stair_box_from_plan(
                self.snapshot,
                x_min_m=float(req.get("x_min_m", 0.0)),
                x_max_m=float(req.get("x_max_m", 4.5)),
                y_min_m=float(req.get("y_min_m", 0.0)),
                y_max_m=float(req.get("y_max_m", 2.6)),
                story_ref=req.get("story_ref"),
                ramp_along_axis=str(req.get("ramp_along_axis", "AUTO")),
            )
            self.stair_extraction = ex
            self.log.info(f"باکس راهپله استخراج شد: خالص {ex.box_length_clear_m}×{ex.box_width_clear_m}m ({len(ex.stories)} طبقه)")
            return _ok({"extraction": ex.to_dict()})
        except Exception as exc:
            return _err(exc)

    def get_stair_default_layers(self, deck_system: str = "METAL_DECK") -> Dict[str, Any]:
        try:
            layers = get_default_material_layers(deck_system)
            return _ok({"deck_system": deck_system.upper(), "layers": [ly.to_dict() for ly in layers]})
        except Exception as exc:
            return _err(exc)

    def preview_stair_architecture(self, req: Dict[str, Any]) -> Dict[str, Any]:
        try:
            cfg = self._dict_to_stair_config(req or {})
            stories = self.stair_extraction.stories if self.stair_extraction else None
            arch = compute_stair_architecture(cfg, extracted_stories=stories)
            load = compute_stair_loading(cfg, arch)
            return _ok({"architecture": arch.to_dict(), "loading": load.to_dict()})
        except Exception as exc:
            return _err(exc)

    def run_staircase_design(self, req: Dict[str, Any]) -> Dict[str, Any]:
        try:
            cfg = self._dict_to_stair_config(req or {})
            wall_q = float((req or {}).get("wall_dead_on_landing_beam_kN_m", 4.5))
            pkg = run_full_staircase_design(cfg, extracted_box=self.stair_extraction, wall_dead_on_landing_beam_kN_m=wall_q)
            self.stair_package = pkg
            st_lbl = "OK" if pkg.all_checks_ok else "CHECK"
            self.log.info(
                f"طراحی راهپله کامل شد -> شمشیری: {pkg.stringer.profile_name} (DCR={pkg.stringer.max_dcr}) | "
                f"تیر پاگرد: {pkg.landing_beam.profile_name} | وضعیت کل: {st_lbl}"
            )
            return _ok(pkg.to_dict())
        except Exception as exc:
            self.log.error(f"خطا در طراحی راهپله: {exc}")
            return _err(exc)
'''


def _patch_backend(text: str):
    notes = []
    if "from design.staircase import" not in text:
        text = text.replace(
            "from design.scwb import JointSCWBResult, check_scwb_all_joints",
            "from design.scwb import JointSCWBResult, check_scwb_all_joints\n"
            "from design.staircase import (\n"
            "    StairBoxExtraction, StairConfigInput, StairMaterialLayer, StaircaseDesignPackage,\n"
            "    compute_stair_architecture, compute_stair_loading, extract_stair_box_from_plan,\n"
            "    get_default_material_layers, run_full_staircase_design,\n"
            ")",
            1,
        )
        notes.append("imported design.staircase")

    if "self.stair_package" not in text:
        text = text.replace(
            "\n        self.bom_report: Optional[ProjectBOMReport] = None\n",
            "\n        self.bom_report: Optional[ProjectBOMReport] = None\n"
            "        self.stair_extraction: Optional[StairBoxExtraction] = None\n"
            "        self.stair_package: Optional[StaircaseDesignPackage] = None\n",
            1,
        )
        text = text.replace(
            "\n        self.bom_report = None\n",
            "\n        self.bom_report = None\n"
            "        self.stair_extraction = None\n"
            "        self.stair_package = None\n",
            1,
        )
        notes.append("initialized stair_extraction & stair_package")

    if "def run_staircase_design(" not in text:
        anchor = "    def run_bom_and_nesting("
        if anchor in text:
            text = text.replace(anchor, BACKEND_STAIR_METHODS + "\n" + anchor, 1)
            notes.append("added 5 staircase API methods")
    return text, notes


STAIR_PAGE_HTML = '''
      <!-- ==================== صفحه ۹: طراحی جامع راهپله فولادی ==================== -->
      <section id="page-staircase" class="page">
        <div class="page-header">
          <div>
            <div class="page-title">طراحی جامع راهپله فولادی (انتخاب روی پلان، معماری، بارگذاری لایه‌ای، شمشیری Z و ۵ تیپ اتصال)</div>
            <div class="page-sub">منطبق با مباحث ۳، ۴، ۶ و ۱۰ مقررات ملی ساختمان، پیوست ۶ استاندارد ۲۸۰۰ و ACI 318</div>
          </div>
          <div class="toolbar">
            <span id="stOverallBadge" class="pill info">در انتظار تأیید ابعاد</span>
            <button class="btn btn-primary" onclick="StairUI.previewArchitecture(true)">↻ به‌روزرسانی پیش‌نمایش</button>
            <button class="btn btn-success" onclick="StairUI.confirmAndRunFullDesign()">✔ تأیید ابعاد و اجرای طراحی کامل</button>
          </div>
        </div>

        <div class="card">
          <div class="subtabs">
            <button class="subtab-btn active" onclick="App.switchSubtab(this,'st-plan')">۱. انتخاب باکس روی پلان و تأیید معماری</button>
            <button class="subtab-btn" onclick="App.switchSubtab(this,'st-loads')">۲. ویرایش لایه‌های دیتیل و بارگذاری ETABS</button>
            <button class="subtab-btn" onclick="App.switchSubtab(this,'st-struct')">۳. طراحی شمشیری Z، تیر پاگرد و نمودارها</button>
            <button class="subtab-btn" onclick="App.switchSubtab(this,'st-conns')">۴. نمای ۳بعدی/۲بعدی دستگاه پله و ۵ تیپ اتصال</button>
          </div>

          <div id="st-plan" class="subtab-pane active">
            <div class="grid-5-7">
              <div style="display:flex;flex-direction:column;gap:8px;">
                <div class="toolbar">
                  <div class="field"><label>طبقه پلان:</label><select id="stPlanStory" onchange="StairUI.loadPlan(true)"></select></div>
                  <div class="field"><label>راستای رمپ:</label>
                    <select id="stRampAxis"><option value="AUTO">خودکار (ضلع بلند)</option><option value="X">محور X</option><option value="Y">محور Y</option></select>
                  </div>
                  <button class="btn btn-sm" onclick="StairUI.loadPlan(false)">بروزرسانی پلان</button>
                </div>
                <div style="font-size:11px;color:var(--muted);">روی پلان زیر با درگ ماوس مستطیل باکس پله را بکشید (به ستون‌ها اسنپ می‌شود) تا ابعاد خالص خودکار استخراج شوند:</div>
                <div id="stPlanSvgBox" class="svg-box" style="height:290px;"></div>
                <div id="stExtractInfo" style="font-size:11px;color:var(--accent);line-height:1.7;"></div>
                <div id="stArchPreviewSvg" class="svg-box" style="height:175px;"></div>
              </div>

              <div style="display:flex;flex-direction:column;gap:8px;">
                <div class="toolbar" style="justify-content:space-between;">
                  <strong style="font-size:12.5px;color:var(--accent);">تنظیمات و ویرایش دستی ابعاد باکس و معماری (مرحله تأیید کاربر)</strong>
                  <span id="stArchBadge" class="pill info">-</span>
                </div>
                <div class="toolbar">
                  <div class="field"><label>چیدمان:</label>
                    <select id="stLayout" onchange="StairUI.previewArchitecture(false)">
                      <option value="TWO_FLIGHT">دورمپه (رفت و برگشت)</option>
                      <option value="ONE_FLIGHT">یک‌رمپه مستقیم</option>
                      <option value="THREE_FLIGHT">سه‌رمپه</option>
                    </select>
                  </div>
                  <div class="field"><label>سیستم سقف پله:</label>
                    <select id="stDeckSys" onchange="StairUI.loadDefaultLayers(true)">
                      <option value="METAL_DECK">عرشه فولادی</option>
                      <option value="COMPOSITE">کامپوزیت بتنی</option>
                      <option value="JACK_ARCH">طاق ضربی</option>
                      <option value="LIGHT_STEEL">فلزی سبک / فرار</option>
                    </select>
                  </div>
                  <div class="field"><label>کاربری:</label>
                    <select id="stOccupancy" onchange="StairUI.previewArchitecture(false)">
                      <option value="RESIDENTIAL">مسکونی</option><option value="COMMERCIAL">تجاری/اداری</option>
                      <option value="HOSPITAL">درمانی/بیمارستان</option><option value="EDUCATIONAL">آموزشی</option>
                    </select>
                  </div>
                </div>
                <div class="toolbar">
                  <div class="field"><label>طول خالص L(m):</label><input type="number" step="0.05" id="stBoxL" value="4.80" class="ltr" style="width:68px;" onchange="StairUI.previewArchitecture(false)" /></div>
                  <div class="field"><label>عرض خالص W(m):</label><input type="number" step="0.05" id="stBoxW" value="2.50" class="ltr" style="width:68px;" onchange="StairUI.previewArchitecture(false)" /></div>
                  <div class="field"><label>ارتفاع طبقه H(m):</label><input type="number" step="0.05" id="stStoryH" value="3.20" class="ltr" style="width:68px;" onchange="StairUI.previewArchitecture(false)" /></div>
                  <div class="field"><label>عمق تیر بالا(m):</label><input type="number" step="0.05" id="stTopBmD" value="0.40" class="ltr" style="width:62px;" onchange="StairUI.previewArchitecture(false)" /></div>
                  <div class="field"><label>کفسازی(m):</label><input type="number" step="0.01" id="stFinishT" value="0.10" class="ltr" style="width:58px;" onchange="StairUI.previewArchitecture(false)" /></div>
                </div>
                <div class="toolbar" style="background:var(--bg);border:1px dashed var(--border);border-radius:8px;padding:6px 8px;">
                  <span style="font-size:11px;color:var(--muted);width:100%;">ویرایش اختیاری ابعاد پیشنهادی (عدد 0 = محاسبه خودکار بهینه):</span>
                  <div class="field"><label>عرض رمپ(m):</label><input type="number" step="0.05" id="stOvFlightW" value="0" class="ltr" style="width:58px;" onchange="StairUI.previewArchitecture(false)" /></div>
                  <div class="field"><label>پاگرد طبقه:</label><input type="number" step="0.05" id="stOvLandF" value="0" class="ltr" style="width:58px;" onchange="StairUI.previewArchitecture(false)" /></div>
                  <div class="field"><label>پاگرد میانی:</label><input type="number" step="0.05" id="stOvLandM" value="0" class="ltr" style="width:58px;" onchange="StairUI.previewArchitecture(false)" /></div>
                  <div class="field"><label>چشم پله:</label><input type="number" step="0.05" id="stOvEye" value="0" class="ltr" style="width:54px;" onchange="StairUI.previewArchitecture(false)" /></div>
                  <div class="field"><label>تعداد کل پله:</label><input type="number" step="2" id="stOvNRisers" value="0" class="ltr" style="width:52px;" onchange="StairUI.previewArchitecture(false)" /></div>
                  <div class="field"><label>h(cm):</label><input type="number" step="0.2" id="stOvRiserH" value="0" class="ltr" style="width:54px;" onchange="StairUI.previewArchitecture(false)" /></div>
                  <div class="field"><label>b(cm):</label><input type="number" step="0.5" id="stOvTreadB" value="0" class="ltr" style="width:54px;" onchange="StairUI.previewArchitecture(false)" /></div>
                </div>
                <div id="stArchSummary" style="background:var(--bg);border:1px solid var(--border);border-radius:8px;padding:8px 10px;font-size:11.5px;line-height:1.75;"></div>
                <div class="table-wrap" style="max-height:200px;">
                  <table>
                    <thead><tr><th>کنترل معماری و ایمنی (مباحث ۳ و ۴)</th><th>بند</th><th>مقدار محاسبه‌شده</th><th>وضعیت</th></tr></thead>
                    <tbody id="tblStArchChecks"></tbody>
                  </table>
                </div>
              </div>
            </div>
          </div>

          <div id="st-loads" class="subtab-pane">
            <div class="kpi-row" style="margin-bottom:10px;">
              <div class="kpi info"><div class="k-lbl">بار مرده رمپ (با شمشیری)</div><div class="k-val" id="kpiStRampD">-</div></div>
              <div class="kpi"><div class="k-lbl">بار مرده پاگرد</div><div class="k-val" id="kpiStLandD">-</div></div>
              <div class="kpi warn"><div class="k-lbl">بار زنده مبحث ۶ (قابل کاهش)</div><div class="k-val" id="kpiStLive">-</div></div>
              <div class="kpi ok"><div class="k-lbl">بار ضریب‌دار هر شمشیری (رمپ)</div><div class="k-val" id="kpiStQuStr">-</div></div>
            </div>
            <div class="toolbar" style="margin-bottom:8px;">
              <div class="field"><label>بار زنده (kN/m²):</label><input type="number" step="0.5" id="stLiveLoad" value="5.0" class="ltr" style="width:60px;" onchange="StairUI.previewArchitecture(false)" /></div>
              <label class="chk"><input type="checkbox" id="stLandWithSlab" onchange="StairUI.previewArchitecture(false)" /> پاگرد طبقه همراه سقف اجرا شده</label>
              <label class="chk"><input type="checkbox" id="stIncludeEye" checked onchange="StairUI.previewArchitecture(false)" /> لحاظ چشم پله جهت اطمینان</label>
              <label class="chk"><input type="checkbox" id="stSameLoad" onchange="StairUI.previewArchitecture(false)" /> اعمال بار رمپ برای پاگرد (راهکار ۱)</label>
              <button class="btn btn-sm btn-primary" onclick="StairUI.addCustomLayer()">+ افزودن لایه</button>
              <button class="btn btn-sm" onclick="StairUI.loadDefaultLayers(true)">↺ بازنشانی لایه‌های پیش‌فرض</button>
            </div>
            <div class="grid-2">
              <div>
                <div style="font-weight:700;font-size:12px;margin-bottom:6px;">ویرایشگر لایه‌های دیتیل مصالح (محاسبه لحظه‌ای بار مرده)</div>
                <div class="table-wrap" style="max-height:250px;">
                  <table>
                    <thead><tr><th>فعال</th><th>نام لایه</th><th>نوع</th><th>ضخامت cm</th><th>چگالی</th><th>سطحی kg/m²</th><th>رمپ</th><th>پاگرد</th><th></th></tr></thead>
                    <tbody id="tblStLayersBody"></tbody>
                  </table>
                </div>
              </div>
              <div>
                <div style="font-weight:700;font-size:12px;margin-bottom:6px;">ریز محاسبه بار مرده رمپ شیبدار (با 1/cosθ و وزن شمشیری)</div>
                <div class="table-wrap" style="max-height:250px;">
                  <table>
                    <thead><tr><th>لایه مصالح</th><th>t معادل (m)</th><th>γ</th><th>ضریب اصلاحی</th><th>kg/m²</th><th>kN/m²</th></tr></thead>
                    <tbody id="tblStRampBreakdown"></tbody>
                  </table>
                </div>
              </div>
            </div>
            <div style="font-weight:700;font-size:12px;margin:10px 0 6px;color:var(--accent);">جدول بارهای تکیه‌گاهی آماده ورود مستقیم به ETABS (نقطه‌ای و خطی)</div>
            <div class="table-wrap" style="max-height:170px;">
              <table>
                <thead><tr><th>شناسه</th><th>تکیه‌گاه</th><th>سطح بارگیر</th><th>بار کل نقطه‌ای D/L (kN)</th><th>بار خطی D/L (kN/m)</th><th>راهنمای اعمال در ETABS</th></tr></thead>
                <tbody id="tblStSupportsEtabs"></tbody>
              </table>
            </div>
          </div>

          <div id="st-struct" class="subtab-pane">
            <div class="toolbar" style="margin-bottom:10px;">
              <div class="field"><label>شمشیری/بازو:</label><input type="number" id="stStrCount" value="2" min="2" max="4" class="ltr" style="width:50px;" /></div>
              <div class="field"><label>مقطع شمشیری:</label>
                <select id="stStrProf">
                  <option value="AUTO">انتخاب خودکار بهینه (AUTO)</option>
                  <option value="IPE140">IPE140</option><option value="IPE160">IPE160</option><option value="IPE180">IPE180</option>
                  <option value="IPE200">IPE200</option><option value="IPE220">IPE220</option><option value="IPE240">IPE240</option>
                  <option value="IPE270">IPE270</option><option value="IPE300">IPE300</option>
                  <option value="UNP180">UNP180</option><option value="UNP200">UNP200</option><option value="UNP220">UNP220</option><option value="UNP240">UNP240</option>
                </select>
              </div>
              <div class="field"><label>مقطع تیر پاگرد:</label>
                <select id="stLandProf">
                  <option value="AUTO">خودکار (AUTO)</option>
                  <option value="IPE160">IPE160</option><option value="IPE180">IPE180</option><option value="IPE200">IPE200</option>
                  <option value="IPE220">IPE220</option><option value="IPE240">IPE240</option><option value="IPE270">IPE270</option><option value="IPE300">IPE300</option>
                </select>
              </div>
              <div class="field"><label>فولاد:</label><select id="stSteel"><option value="ST37">ST37</option><option value="ST52">ST52</option></select></div>
              <div class="field"><label>الکترود:</label><select id="stWeld"><option value="E70">E70</option><option value="E60">E60</option></select></div>
              <div class="field"><label>بازرسی جوش:</label><select id="stWeldInsp"><option value="SHOP_VISUAL">چشمی (β=0.75)</option><option value="SHOP_NDT">NDT (β=1.0)</option></select></div>
              <div class="field"><label>بار دیوار پاگرد(kN/m):</label><input type="number" step="0.5" id="stWallOnLand" value="4.5" class="ltr" style="width:56px;" /></div>
              <div class="field"><label>f'c بتن:</label><input type="number" id="stFc" value="25" class="ltr" style="width:52px;" /></div>
              <label class="chk"><input type="checkbox" id="stKinkBrace" /> مهار جانبی دو سر رمپ</label>
              <label class="chk"><input type="checkbox" id="stIsoP6" checked /> جداسازی پیوست ۶</label>
              <select id="stConnType" style="display:none;"><option value="STEEL_BEAM_DOUBLE_ANGLE">D1</option></select>
            </div>
            <div class="kpi-row" style="margin-bottom:10px;">
              <div class="kpi info"><div class="k-lbl">مقطع شمشیری نهایی</div><div class="k-val" id="kpiStProf">-</div></div>
              <div class="kpi"><div class="k-lbl">لنگر حداکثر Mu</div><div class="k-val" id="kpiStMu">-</div></div>
              <div class="kpi"><div class="k-lbl">برش تکیه‌گاه Vu</div><div class="k-val" id="kpiStVu">-</div></div>
              <div class="kpi info"><div class="k-lbl">مقطع تیر نیم‌طبقه</div><div class="k-val" id="kpiStLandProf">-</div></div>
              <div class="kpi ok"><div class="k-lbl">Max DCR شمشیری</div><div class="k-val" id="kpiStMaxDcr">-</div></div>
            </div>
            <div id="stLtbCompareBox" style="background:var(--bg);border:1px solid var(--border);border-radius:8px;padding:9px 11px;font-size:11.8px;line-height:1.8;margin-bottom:10px;">
              ابتدا دکمه «✔ تأیید ابعاد و اجرای طراحی کامل» را بزنید.
            </div>
            <div id="stDiagramsSvg" class="svg-box" style="height:220px;margin-bottom:10px;"></div>
            <div class="table-wrap" style="max-height:220px;">
              <table>
                <thead><tr><th>عنوان کنترل آیین‌نامه‌ای (شمشیری و تیر پاگرد)</th><th>بند</th><th>نیاز</th><th>ظرفیت</th><th>D/C</th><th>وضعیت</th></tr></thead>
                <tbody id="tblStStructChecks"></tbody>
              </table>
            </div>
          </div>

          <div id="st-conns" class="subtab-pane">
            <div class="toolbar" style="margin-bottom:8px;">
              <button class="btn btn-sm btn-primary" onclick="StairUI.selectConnView('FULL', this)">🏗 کل دستگاه پله</button>
              <button class="btn btn-sm" onclick="StairUI.selectConnView('D1', this)">DETAIL 1: دو نبشی جان (تیر)</button>
              <button class="btn btn-sm" onclick="StairUI.selectConnView('D2', this)">DETAIL 2: مایل به تیر باکس</button>
              <button class="btn btn-sm" onclick="StairUI.selectConnView('D4', this)">DETAIL 4/7: دیوار برشی و انکر</button>
              <button class="btn btn-sm" onclick="StairUI.selectConnView('FOOT', this)">پای رمپ روی فونداسیون</button>
              <button class="btn btn-sm" onclick="StairUI.selectConnView('P6', this)">اتصال لغزشی پیوست ۶</button>
            </div>
            <div id="stairViewBox" class="svg-box" style="height:365px;margin-bottom:10px;">
              <span style="color:var(--muted)">ابتدا دکمه «✔ تأیید ابعاد و اجرای طراحی کامل» را بزنید</span>
            </div>
            <div id="stConnSummaryBox" style="background:var(--bg);border:1px solid var(--border);border-radius:8px;padding:9px 11px;font-size:11.8px;line-height:1.8;margin-bottom:8px;"></div>
            <div class="table-wrap" style="max-height:190px;">
              <table>
                <thead><tr><th>کنترل اتصال</th><th>بند</th><th>نیاز</th><th>ظرفیت</th><th>D/C</th><th>وضعیت</th></tr></thead>
                <tbody id="tblStConnChecks"></tbody>
              </table>
            </div>
          </div>
        </div>
      </section>
'''


def _patch_html(text: str):
    notes = []
    if 'data-page="staircase"' not in text:
        for old_bom in [
            '      <button class="nav-btn" data-page="bom"><span class="nav-num">۹</span>لیستوفر (BOM)، شیت و گزارش</button>',
            '      <button class="nav-btn" data-page="bom"><span class="nav-num">۸</span>لیستوفر (BOM)، شیت و گزارش</button>',
        ]:
            if old_bom in text:
                new_nav = (
                    '      <button class="nav-btn" data-page="staircase"><span class="nav-num">۹</span>طراحی راهپله فولادی</button>\n'
                    '      <button class="nav-btn" data-page="bom"><span class="nav-num">۱۰</span>لیستوفر (BOM)، شیت و گزارش</button>'
                )
                text = text.replace(old_bom, new_nav, 1)
                notes.append("added Menu 9 (Staircase) to sidebar")
                break

    if 'id="page-staircase"' not in text:
        anchor = "      <!-- ==================== صفحه ۸: لیستوفر (BOM)، شیت و گزارش‌ها ==================== -->"
        if anchor in text:
            text = text.replace(anchor, STAIR_PAGE_HTML + "\n" + anchor, 1)
            notes.append("added page-staircase section")

    if 'src="stair_ui.js"' not in text:
        old_js = '<script src="app.js"></script>'
        new_js = '<script src="stair_ui.js"></script>\n<script src="app.js"></script>'
        if old_js in text:
            text = text.replace(old_js, new_js, 1)
            notes.append("linked stair_ui.js")
    return text, notes


def _patch_app_js(text: str):
    notes = []
    if "StairUI.onPageOpen()" not in text:
        old_nav = "        if (key === 'floorplan' && !state.planData && state.hasSnap) loadFloorPlan();"
        new_nav = (
            "        if (key === 'floorplan' && !state.planData && state.hasSnap) loadFloorPlan();\n"
            "        if (key === 'staircase' && window.StairUI) StairUI.onPageOpen();"
        )
        if old_nav in text:
            text = text.replace(old_nav, new_nav, 1)
            notes.append("hooked StairUI.onPageOpen() to sidebar nav")

    if "stPlanStory" not in text:
        old_st = "    const sel = $('selPlanStory');\n    sel.innerHTML = summary.stories.map((s) => `<option value=\"${s}\">${s}</option>`).join('');"
        new_st = (
            old_st
            + "\n    if ($('stPlanStory')) $('stPlanStory').innerHTML = summary.stories.map((s) => `<option value=\"${s}\">${s}</option>`).join('');"
        )
        if old_st in text:
            text = text.replace(old_st, new_st, 1)
            notes.append("synced stPlanStory dropdown on snapshot load")
    return text, notes


def main() -> None:
    print("=" * 76)
    print("گام ۲-الف: اتصال ماژول طراحی راهپله فولادی به UI و Backend API")
    print("=" * 76)
    patch_file("ui_web/backend_api.py", _patch_backend, check_python=True)
    patch_file("ui_web/assets/index.html", _patch_html, check_python=False)
    patch_file("ui_web/assets/app.js", _patch_app_js, check_python=False)
    print("=" * 76)
    print("تمام! حالا 'python main.py' را اجرا کرده و وارد منوی ۹ (طراحی راهپله فولادی) شوید.")


if __name__ == "__main__":
    main()