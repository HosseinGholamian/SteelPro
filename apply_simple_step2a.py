# -*- coding: utf-8 -*-
"""
apply_simple_step2a.py  (گام ۲-الف اتصالات مفصلی جوشی — منوی ۳، پلان تعاملی منوی ۴ و Backend API)
"""

from __future__ import annotations

import py_compile
import re
from pathlib import Path
from typing import List, Tuple

SIMPLE_METHODS_PY = '    def _dict_to_simple_cfg(self, d: Dict[str, Any]) -> SimpleWeldedConfig:\n        raw_pl = d.get("available_plates_mm")\n        if isinstance(raw_pl, str):\n            plates = [float(x.strip()) for x in raw_pl.split(",") if x.strip()]\n        elif isinstance(raw_pl, list) and raw_pl:\n            plates = [float(x) for x in raw_pl]\n        else:\n            plates = list(self.config.design.available_plate_thicknesses_mm or [6, 8, 10, 12, 15, 20, 25, 30, 35, 40])\n        grade = str(d.get("steel_grade", "ST37")).upper()\n        fy_def = 360.0 if grade == "ST52" else 240.0\n        fu_def = 520.0 if grade == "ST52" else 370.0\n        return SimpleWeldedConfig(\n            strategy_beam_to_col=str(d.get("strategy_beam_to_col", "AUTO")).upper(),\n            strategy_beam_to_beam=str(d.get("strategy_beam_to_beam", "AUTO")).upper(),\n            strategy_skewed=str(d.get("strategy_skewed", "SIMPLE_SKEW_TEE")).upper(),\n            electrode=str(d.get("electrode", self.config.design.weld_electrode or "E70")).upper(),\n            steel_grade=grade,\n            fy_conn_mpa=float(d.get("fy_conn_mpa", fy_def) or fy_def),\n            fu_conn_mpa=float(d.get("fu_conn_mpa", fu_def) or fu_def),\n            gap_mm=float(d.get("gap_mm", 15.0) or 15.0),\n            weld_b_method=str(d.get("weld_b_method", "BLODGETT")).upper(),\n            min_shear_mode=str(d.get("min_shear_mode", "MAX_WITH_CAPACITY_PCT")).upper(),\n            min_shear_capacity_pct=float(d.get("min_shear_capacity_pct", 0.45) or 0.45),\n            available_plates_mm=plates,\n            max_plate_thickness_mm=float(d.get("max_plate_thickness_mm", self.config.design.max_plate_thickness_mm) or 40.0),\n            force_ratio_merge_tol=float(d.get("force_ratio_merge_tol", 0.20) or 0.20),\n            max_types_per_group=int(d.get("max_types_per_group", 3) or 3),\n            seismic_project=bool(d.get("seismic_project", True)),\n        )\n\n    def run_simple_connection_design(self, p_dict: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:\n        try:\n            if self.snapshot is None:\n                return _err("ابتدا در منوی ۱ مدل ETABS را استخراج یا Snapshot بارگذاری کنید.")\n            req = p_dict or {}\n            cfg = self._dict_to_simple_cfg(req)\n            limit = int(req.get("beam_limit", 0) or 0)\n            typ = SimpleWeldedTypifier(cfg)\n            summary = typ.run(self.snapshot, limit_beams=limit, excluded_beams=self.config.excluded_beams)\n            self.simple_summary = summary\n            return _ok(summary.to_dict())\n        except Exception as exc:\n            self.log.error(f"خطا در طراحی اتصالات مفصلی جوشی: {exc}")\n            self.log.debug(traceback.format_exc())\n            return _err(exc)\n\n    def get_simple_type_detail(self, type_id: str) -> Dict[str, Any]:\n        try:\n            if self.simple_summary is None:\n                return _err("ابتدا طراحی اتصالات مفصلی را اجرا کنید.")\n            grp = self.simple_summary.get_type(str(type_id))\n            if grp is None:\n                return _err(f"تیپ مفصلی \'{type_id}\' یافت نشد.")\n            return _ok(grp.to_dict())\n        except Exception as exc:\n            return _err(exc)\n\n    def merge_simple_types(self, type_ids: List[str]) -> Dict[str, Any]:\n        try:\n            if self.simple_summary is None:\n                return _err("ابتدا طراحی اتصالات مفصلی را اجرا کنید.")\n            typ = SimpleWeldedTypifier(self.simple_summary.config)\n            typ.merge_types(self.simple_summary, list(type_ids or []))\n            return _ok(self.simple_summary.to_dict())\n        except Exception as exc:\n            self.log.error(f"خطا در ادغام تیپ\u200cهای مفصلی: {exc}")\n            return _err(exc)\n\n'
OLD_FP_PY = '            typ_map = self.typ_summary.beam_results if self.typ_summary else {}\n            scwb_map = {s.joint_name: s for s in self.scwb_results}\n            pz_map = {j.joint_name: j for j in self.pz_results}\n\n            beams_out = []\n            xs, ys = [], []\n            for bm in self.snapshot.beams.values():\n                if bm.story != target_story:\n                    continue\n                x1, y1 = bm.coord_i[0], bm.coord_i[1]\n                x2, y2 = bm.coord_j[0], bm.coord_j[1]\n                xs.extend([x1, x2])\n                ys.extend([y1, y2])\n                cr = typ_map.get(bm.name)\n                beams_out.append({\n                    "name": bm.name,\n                    "label": bm.label,\n                    "section": bm.section_name,\n                    "pin_status": bm.pin_status,\n                    "direction": bm.direction,\n                    "x1": round(x1, 3), "y1": round(y1, 3),\n                    "x2": round(x2, 3), "y2": round(y2, 3),\n                    "length_m": round(bm.length_real, 2),\n                    "type_id": cr.type_id if cr else "",\n                    "conn_type": cr.conn_type if cr else "",\n                    "max_dcr": cr.max_dcr if cr else 0.0,\n                    "ok": cr.all_checks_ok if cr else None,\n                })'
NEW_FP_PY = '            typ_map = self.typ_summary.beam_results if self.typ_summary else {}\n            simp_end_map = self.simple_summary.beam_to_end_types if self.simple_summary else {}\n            simp_grp_map = {g.type_id: g for g in self.simple_summary.types} if self.simple_summary else {}\n            scwb_map = {s.joint_name: s for s in self.scwb_results}\n            pz_map = {j.joint_name: j for j in self.pz_results}\n\n            beams_out = []\n            xs, ys = [], []\n            for bm in self.snapshot.beams.values():\n                if bm.story != target_story:\n                    continue\n                x1, y1 = bm.coord_i[0], bm.coord_i[1]\n                x2, y2 = bm.coord_j[0], bm.coord_j[1]\n                xs.extend([x1, x2])\n                ys.extend([y1, y2])\n                cr = typ_map.get(bm.name)\n                se = simp_end_map.get(bm.name, {})\n                sti, stj = se.get("I", ""), se.get("J", "")\n                g_i = simp_grp_map.get(sti) if sti else None\n                g_j = simp_grp_map.get(stj) if stj else None\n                s_grps = [g for g in (g_i, g_j) if g is not None]\n                if sti and stj and sti == stj:\n                    s_lbl = sti\n                elif sti and stj:\n                    s_lbl = f"{sti}/{stj}"\n                else:\n                    s_lbl = sti or stj\n                s_ok = all(g.design_result.all_checks_ok for g in s_grps if g.design_result) if s_grps else None\n                s_dcr = max((g.design_result.max_dcr for g in s_grps if g.design_result), default=0.0)\n                s_gov = max(s_grps, key=lambda g: g.max_ru_kN) if s_grps else None\n                beams_out.append({\n                    "name": bm.name,\n                    "label": bm.label,\n                    "section": bm.section_name,\n                    "pin_status": bm.pin_status,\n                    "direction": bm.direction,\n                    "x1": round(x1, 3), "y1": round(y1, 3),\n                    "x2": round(x2, 3), "y2": round(y2, 3),\n                    "length_m": round(bm.length_real, 2),\n                    "type_id": cr.type_id if cr else "",\n                    "conn_type": cr.conn_type if cr else "",\n                    "max_dcr": cr.max_dcr if cr else 0.0,\n                    "ok": cr.all_checks_ok if cr else None,\n                    "simple_type_i": sti,\n                    "simple_type_j": stj,\n                    "simple_type_label": s_lbl,\n                    "simple_conn_type": s_gov.conn_type if s_gov else "",\n                    "simple_primary_spec": (s_gov.design_result.primary_spec if (s_gov and s_gov.design_result) else ""),\n                    "simple_support_kind": s_gov.support_kind if s_gov else "",\n                    "simple_coped": bool(s_gov.is_coped_top) if s_gov else False,\n                    "simple_skew_deg": s_gov.skew_bucket_deg if s_gov else 0,\n                    "simple_ru_max": round(s_gov.max_ru_kN, 1) if s_gov else 0.0,\n                    "simple_dcr": round(s_dcr, 3),\n                    "simple_ok": s_ok,\n                })'
OLD_HTML_HDR = '      <section id="page-design" class="page">\n        <div class="page-header">\n          <div>\n            <div class="page-title">طراحی و تیپ\u200cبندی اتصالات تیر به ستون</div>\n            <div class="page-sub">اعمال محدودیت\u200cهای واقعی بازار، قید سخت ضخامت ورق، ارتقای خودکار ST52 و بهینه\u200cساز پرت تیپ\u200cها</div>\n          </div>\n          <div class="toolbar">\n            <button class="btn btn-success" onclick="App.runDesign()">▶ اجرای طراحی و تیپ\u200cبندی</button>\n            <button class="btn btn-warn" onclick="App.optimizeWaste()">★ بهینه\u200cسازی پرت تیپ\u200cها</button>\n            <button class="btn btn-primary" onclick="App.mergeSelectedTypes()">ادغام دستی (Merge)</button>\n          </div>\n        </div>'
NEW_HTML_HDR = '      <section id="page-design" class="page">\n        <div class="page-header">\n          <div>\n            <div class="page-title">طراحی و تیپ\u200cبندی اتصالات فولادی (صلب و مفصلی جوشی)</div>\n            <div class="page-sub">اتصالات گیردار لرزه\u200cای (RBS / BFP / WFP / درختی) + اتصالات ساده مفصلی جوشی (فصل ۱۵-۱۳ اصغری و مبحث ۱۰)</div>\n          </div>\n        </div>\n\n        <div class="card" style="padding:10px 12px;">\n          <div class="subtabs" style="margin-bottom:10px;">\n            <button class="subtab-btn active" onclick="App.switchSubtab(this,\'des-rigid\')">۱. اتصالات صلب (گیردار لرزه\u200cای)</button>\n            <button class="subtab-btn" onclick="App.switchSubtab(this,\'des-simple\')">۲. اتصالات مفصلی جوشی (تیر-ستون / تیر فرعی / مورب)</button>\n          </div>\n\n          <div id="des-rigid" class="subtab-pane active" style="display:flex;flex-direction:column;gap:10px;">\n            <div class="toolbar" style="justify-content:flex-end;">\n              <button class="btn btn-success" onclick="App.runDesign()">▶ اجرای طراحی و تیپ\u200cبندی صلب</button>\n              <button class="btn btn-warn" onclick="App.optimizeWaste()">★ بهینه\u200cسازی پرت تیپ\u200cها</button>\n              <button class="btn btn-primary" onclick="App.mergeSelectedTypes()">ادغام دستی (Merge)</button>\n            </div>'
OLD_HTML_END = '            <ul id="typeWarnsList" class="warn-list"></ul>\n          </div>\n        </div>\n      </section>'
NEW_HTML_END = '            <ul id="typeWarnsList" class="warn-list"></ul>\n          </div>\n        </div>\n          </div>\n\n          <div id="des-simple" class="subtab-pane" style="display:none;flex-direction:column;gap:10px;">\n            <div class="toolbar" style="justify-content:space-between;">\n              <span style="font-size:12px;color:var(--accent);font-weight:700;">طراحی LRFD پنج خانواده اصلی اتصال مفصلی جوشی (نبشی دوبل، نبشی تک، سپری ½IPE، سپری مورب، نبشی نشیمن و نشیمن تقویت\u200cشده)</span>\n              <div class="toolbar">\n                <button class="btn btn-success" onclick="SimpleUI.runDesign()">▶ اجرای طراحی و تیپ\u200cبندی مفصلی</button>\n                <button class="btn btn-primary" onclick="SimpleUI.mergeSelected()">ادغام دستی تیپ\u200cها (Merge)</button>\n              </div>\n            </div>\n\n            <div class="card" style="background:var(--bg-elev);display:flex;flex-direction:column;gap:8px;padding:10px;">\n              <div class="toolbar">\n                <div class="field"><label>تیر به ستون:</label>\n                  <select id="simpStratCol">\n                    <option value="AUTO">هوشمند خودکار (2L / نشیمن / سخت\u200cشده)</option>\n                    <option value="SIMPLE_2L">نبشی دوبل جان (2L)</option>\n                    <option value="SIMPLE_SEAT">نبشی نشیمن تقویت\u200cنشده</option>\n                    <option value="SIMPLE_STIFF_SEAT">نشیمن تقویت\u200cشده ذوزنقه\u200cای</option>\n                    <option value="SIMPLE_TEE">سپری جان (½IPE)</option>\n                    <option value="SIMPLE_1L">نبشی تک جان (1L)</option>\n                  </select>\n                </div>\n                <div class="field"><label>تیر فرعی به تیر اصلی:</label>\n                  <select id="simpStratBeam">\n                    <option value="AUTO">هوشمند خودکار (1L سبک / 2L)</option>\n                    <option value="SIMPLE_2L">نبشی دوبل جان (2L)</option>\n                    <option value="SIMPLE_1L">نبشی تک جان (1L)</option>\n                    <option value="SIMPLE_TEE">سپری جان (½IPE)</option>\n                  </select>\n                </div>\n                <div class="field"><label>تیر مورب (&gt;3°):</label>\n                  <select id="simpStratSkew">\n                    <option value="SIMPLE_SKEW_TEE">سپری مورب ورقی (مثال ۱۵-۲۶)</option>\n                    <option value="SIMPLE_2L">نبشی دوبل جان (2L)</option>\n                  </select>\n                </div>\n                <div class="field"><label>الکترود:</label><select id="simpElectrode"><option value="E70">E70 (لرزه\u200cای)</option><option value="E60">E60</option><option value="E80">E80</option></select></div>\n                <div class="field"><label>فولاد اتصال:</label><select id="simpSteel"><option value="ST37">ST37</option><option value="ST52">ST52</option></select></div>\n                <div class="field"><label>بادخور (mm):</label><input type="number" id="simpGap" value="15" min="10" max="25" class="ltr" style="width:52px;" /></div>\n              </div>\n              <div class="toolbar">\n                <div class="field"><label>روش جوش B (2L):</label>\n                  <select id="simpWeldBMethod">\n                    <option value="BLODGETT">بلاجت (روش اصلی AISC)</option>\n                    <option value="SALMON_MOD">سالمون اصلاح\u200cشده</option>\n                  </select>\n                </div>\n                <div class="field"><label>منبع نیروی برش Ru:</label>\n                  <select id="simpShearMode">\n                    <option value="MAX_WITH_CAPACITY_PCT">بیشینه (ETABS , درصد ظرفیت تیر)</option>\n                    <option value="ETABS_ONLY">فقط برش ثقلی LRFD ایتبس</option>\n                    <option value="CAPACITY_PCT_ONLY">درصد ظرفیت برشی/خمشی تیر</option>\n                  </select>\n                </div>\n                <div class="field"><label>حداقل % ظرفیت:</label><input type="number" id="simpCapPct" value="45" min="15" max="100" class="ltr" style="width:54px;" /></div>\n                <div class="field"><label>تلرانس ادغام (%):</label><input type="number" id="simpTolPct" value="20" min="5" max="50" class="ltr" style="width:52px;" /></div>\n                <div class="field"><label>سقف تیپ/گروه:</label><input type="number" id="simpMaxTypes" value="3" min="1" max="8" class="ltr" style="width:46px;" /></div>\n                <label class="chk"><input type="checkbox" id="simpSeismic" checked /> کنترل یادداشت\u200cهای لرزه\u200cای مبحث ۱۰</label>\n              </div>\n            </div>\n\n            <div class="kpi-row">\n              <div class="kpi info"><div class="k-lbl">کل انتهاهای مفصلی</div><div class="k-val" id="kpiSimpEnds">-</div></div>\n              <div class="kpi"><div class="k-lbl">ستون / تیر فرعی / مورب</div><div class="k-val" id="kpiSimpTopo" style="font-size:14px;">-</div></div>\n              <div class="kpi ok"><div class="k-lbl">تیپ نهایی (کاهش تنوع)</div><div class="k-val" id="kpiSimpTypes">-</div></div>\n              <div class="kpi ok"><div class="k-lbl">تیپ\u200cهای قبول (PASS)</div><div class="k-val" id="kpiSimpPass">-</div></div>\n              <div class="kpi bad"><div class="k-lbl">نیازمند بررسی (CHECK)</div><div class="k-val" id="kpiSimpFail">-</div></div>\n            </div>\n\n            <div class="grid-5-7">\n              <div class="card">\n                <div class="card-title">\n                  <span>فهرست تیپ\u200cهای اتصال مفصلی جوشی</span>\n                  <div class="toolbar">\n                    <select id="filterSimpleType" onchange="SimpleUI.renderTypesTable()" style="width:115px;">\n                      <option value="ALL">همه تیپ\u200cها</option>\n                      <option value="SIMPLE_2L">نبشی دوبل (2L)</option>\n                      <option value="SIMPLE_1L">نبشی تک (1L)</option>\n                      <option value="SIMPLE_TEE">سپری ½IPE</option>\n                      <option value="SIMPLE_SKEW_TEE">سپری مورب</option>\n                      <option value="SIMPLE_SEAT">نبشی نشیمن</option>\n                      <option value="SIMPLE_STIFF_SEAT">نشیمن سخت\u200cشده</option>\n                    </select>\n                    <input type="text" id="searchSimpleTypes" placeholder="جستجوی تیپ یا مقطع..." oninput="SimpleUI.renderTypesTable()" style="width:140px;" />\n                  </div>\n                </div>\n                <div class="table-wrap tall">\n                  <table>\n                    <thead><tr><th style="width:26px;"></th><th>شناسه</th><th>نوع</th><th>مقطع</th><th>تکیه\u200cگاه</th><th>تعداد</th><th>DCR</th><th>وضعیت</th></tr></thead>\n                    <tbody id="tblSimpleTypesBody"><tr><td colspan="8" style="text-align:center;color:var(--muted)">دکمه «▶ اجرای طراحی و تیپ\u200cبندی مفصلی» را بزنید.</td></tr></tbody>\n                  </table>\n                </div>\n              </div>\n\n              <div class="card" style="display:flex;flex-direction:column;gap:10px;">\n                <div class="card-title"><span id="selSimpleTitle">نمای ۲بعدی / ۳بعدی و کنترل\u200cهای اتصال مفصلی</span><span id="selSimpleMeta" style="font-size:11px;color:var(--muted);"></span></div>\n                <div id="simpleConnViewBox" class="svg-box" style="height:350px;"><span style="color:var(--muted)">روی یکی از تیپ\u200cهای جدول کلیک کنید</span></div>\n                <div class="table-wrap" style="max-height:210px;">\n                  <table>\n                    <thead><tr><th>عنوان کنترل آیین\u200cنامه\u200cای (LRFD — اصغری / مبحث ۱۰)</th><th>بند</th><th>نیاز</th><th>ظرفیت</th><th>D/C</th><th>وضعیت</th></tr></thead>\n                    <tbody id="tblSimpleChecks"></tbody>\n                  </table>\n                </div>\n                <ul id="simpleWarnsList" class="warn-list"></ul>\n              </div>\n            </div>\n          </div>\n        </div>\n      </section>'
OLD_FP_TB = '            <div class="field"><label>رنگ\u200cبندی:</label>\n              <select id="selPlanColorMode" onchange="App.renderFloorPlan()">\n                <option value="type">بر اساس تیپ اتصال</option>\n                <option value="status">بر اساس قبول / نیاز به بررسی</option>\n              </select>\n            </div>'
NEW_FP_TB = '            <div class="field"><label>رنگ\u200cبندی:</label>\n              <select id="selPlanColorMode" onchange="App.renderFloorPlan()">\n                <option value="type">بر اساس تیپ اتصال</option>\n                <option value="status">بر اساس قبول / نیاز به بررسی</option>\n              </select>\n            </div>\n            <div class="field"><label>نمایش تیرها:</label>\n              <select id="selPlanBeamFilter" onchange="App.renderFloorPlan()">\n                <option value="ALL">همه (صلب + مفصلی)</option>\n                <option value="RIGID">فقط اتصالات صلب (گیردار)</option>\n                <option value="SIMPLE">فقط اتصالات مفصلی</option>\n              </select>\n            </div>'
OLD_SVG_PLAN = '  function drawFloorPlan(plan, colorMode = \'type\') {\n    const b = plan.bounds;\n    const dx = Math.max(2, b.max_x - b.min_x), dy = Math.max(2, b.max_y - b.min_y);\n    const pad = Math.max(dx, dy) * 0.08;\n    const minX = b.min_x - pad, maxY = b.max_y + pad;\n    const vw = dx + 2 * pad, vh = dy + 2 * pad;\n    const sw = Math.max(dx, dy) * 0.0055, fs = Math.max(dx, dy) * 0.015, jr = Math.max(dx, dy) * 0.011;\n    const ty = (y) => (b.max_y + b.min_y) - y;\n\n    const typeColors = {};\n    let tIdx = 0, beamsSvg = \'\';\n    for (const bm of plan.beams) {\n      let col = \'#64748b\', dash = \'\';\n      if (bm.pin_status !== \'Fixed\') {\n        col = \'#64748b\'; dash = `stroke-dasharray="${(sw * 2.5).toFixed(3)},${(sw * 2).toFixed(3)}"`;\n      } else if (colorMode === \'status\') {\n        col = bm.ok === true ? \'#10b981\' : (bm.ok === false ? \'#ef4444\' : \'#38bdf8\');\n      } else if (bm.type_id) {\n        if (!typeColors[bm.type_id]) typeColors[bm.type_id] = PALETTE[(tIdx++) % PALETTE.length];\n        col = typeColors[bm.type_id];\n      } else {\n        col = \'#38bdf8\';\n      }\n\n      const x1 = bm.x1, y1 = ty(bm.y1), x2 = bm.x2, y2 = ty(bm.y2);\n      const tip = `<strong>تیر ${bm.label}</strong> (${bm.section})<br>وضعیت: ${bm.pin_status} | طول: ${bm.length_m}m<br>تیپ اتصال: <strong>${bm.type_id || \'طراحی\u200cنشده\'}</strong>${bm.type_id ? ` (${bm.conn_type} | DCR=${bm.max_dcr})` : \'\'}`;\n      beamsSvg += `<g class="plan-el" data-tip="${tip.replace(/"/g, \'&quot;\')}">\n        <line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="${col}" stroke-width="${(bm.pin_status === \'Fixed\' ? sw * 1.35 : sw * 0.75).toFixed(4)}" stroke-linecap="round" ${dash}/>`;\n      if (bm.type_id) {\n        beamsSvg += `<text x="${(x1 + x2) / 2}" y="${(y1 + y2) / 2 - sw * 1.4}" text-anchor="middle" fill="${col}" font-size="${(fs * 0.82).toFixed(4)}" font-weight="700" font-family="Consolas">${bm.type_id}</text>`;\n      }\n      beamsSvg += `</g>`;\n    }'
NEW_SVG_PLAN = '  function drawFloorPlan(plan, colorMode = \'type\', beamFilter = \'ALL\') {\n    const b = plan.bounds;\n    const dx = Math.max(2, b.max_x - b.min_x), dy = Math.max(2, b.max_y - b.min_y);\n    const pad = Math.max(dx, dy) * 0.08;\n    const minX = b.min_x - pad, maxY = b.max_y + pad;\n    const vw = dx + 2 * pad, vh = dy + 2 * pad;\n    const sw = Math.max(dx, dy) * 0.0055, fs = Math.max(dx, dy) * 0.015, jr = Math.max(dx, dy) * 0.011;\n    const ty = (y) => (b.max_y + b.min_y) - y;\n\n    const SIMPLE_PALETTE = [\'#22d3ee\', \'#a78bfa\', \'#f472b6\', \'#34d399\', \'#fbbf24\', \'#fb923c\', \'#60a5fa\', \'#c084fc\'];\n    const typeColors = {};\n    const simpColors = {};\n    let tIdx = 0, sIdx = 0, beamsSvg = \'\';\n\n    for (const bm of plan.beams) {\n      const isPurePinned = bm.pin_status === \'Pinned-Pinned\';\n      const isSemiPinned = bm.pin_status === \'Pinned-Start\' || bm.pin_status === \'Pinned-End\';\n      const isFixed = bm.pin_status === \'Fixed\';\n      const hasSimple = !!bm.simple_type_label;\n\n      if (beamFilter === \'RIGID\' && isPurePinned) continue;\n      if (beamFilter === \'SIMPLE\' && isFixed) continue;\n\n      let col = \'#64748b\', dash = \'\';\n      if (isPurePinned) {\n        if (hasSimple) {\n          if (colorMode === \'status\') {\n            col = bm.simple_ok === true ? \'#10b981\' : (bm.simple_ok === false ? \'#ef4444\' : \'#22d3ee\');\n          } else {\n            if (!simpColors[bm.simple_type_label]) simpColors[bm.simple_type_label] = SIMPLE_PALETTE[(sIdx++) % SIMPLE_PALETTE.length];\n            col = simpColors[bm.simple_type_label];\n          }\n        } else {\n          col = \'#64748b\';\n          dash = `stroke-dasharray="${(sw * 2.5).toFixed(3)},${(sw * 2).toFixed(3)}"`;\n        }\n      } else {\n        if (colorMode === \'status\') {\n          col = (bm.ok === false || bm.simple_ok === false) ? \'#ef4444\' : (bm.ok === true || bm.simple_ok === true ? \'#10b981\' : \'#38bdf8\');\n        } else if (bm.type_id) {\n          if (!typeColors[bm.type_id]) typeColors[bm.type_id] = PALETTE[(tIdx++) % PALETTE.length];\n          col = typeColors[bm.type_id];\n        } else if (hasSimple) {\n          if (!simpColors[bm.simple_type_label]) simpColors[bm.simple_type_label] = SIMPLE_PALETTE[(sIdx++) % SIMPLE_PALETTE.length];\n          col = simpColors[bm.simple_type_label];\n        } else {\n          col = \'#38bdf8\';\n        }\n      }\n\n      const x1 = bm.x1, y1 = ty(bm.y1), x2 = bm.x2, y2 = ty(bm.y2);\n      const blen = Math.max(1e-4, Math.hypot(x2 - x1, y2 - y1));\n      const ux = (x2 - x1) / blen, uy = (y2 - y1) / blen;\n      const pinOff = Math.min(blen * 0.16, jr * 2.1);\n      const pinR = jr * 0.48;\n\n      let tagText = \'\';\n      if (bm.type_id && hasSimple) tagText = `${bm.type_id} | ${bm.simple_type_label}`;\n      else if (bm.type_id) tagText = bm.type_id;\n      else if (hasSimple) tagText = bm.simple_type_label;\n\n      let tip = `<strong>تیر ${bm.label}</strong> (${bm.section})<br>وضعیت: ${bm.pin_status} | طول: ${bm.length_m}m`;\n      if (bm.type_id) {\n        tip += `<br>اتصال صلب: <strong>${bm.type_id}</strong> (${bm.conn_type} | DCR=${bm.max_dcr})`;\n      }\n      if (hasSimple) {\n        const flags = [bm.simple_coped ? \'Coped\' : \'\', bm.simple_skew_deg > 0 ? `مورب ${bm.simple_skew_deg}°` : \'\'].filter(Boolean).join(\'، \');\n        tip += `<br>اتصال مفصلی: <strong>${bm.simple_type_label}</strong> (${bm.simple_primary_spec || bm.simple_conn_type})<br>Ru=${bm.simple_ru_max} kN | DCR=${bm.simple_dcr}${flags ? ` | ${flags}` : \'\'}`;\n      } else if (!bm.type_id) {\n        tip += `<br>تیپ اتصال: <strong>طراحی\u200cنشده</strong>`;\n      }\n\n      const strokeW = isFixed ? sw * 1.35 : (isSemiPinned ? sw * 1.15 : (hasSimple ? sw * 0.95 : sw * 0.72));\n      beamsSvg += `<g class="plan-el" data-tip="${tip.replace(/"/g, \'&quot;\')}">\n        <line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="${col}" stroke-width="${strokeW.toFixed(4)}" stroke-linecap="round" ${dash}/>`;\n\n      const pinI = isPurePinned || bm.pin_status === \'Pinned-Start\';\n      const pinJ = isPurePinned || bm.pin_status === \'Pinned-End\';\n      if (pinI && blen > pinOff * 2.2) {\n        beamsSvg += `<circle cx="${(x1 + ux * pinOff).toFixed(3)}" cy="${(y1 + uy * pinOff).toFixed(3)}" r="${pinR.toFixed(3)}" fill="#0b1120" stroke="${col}" stroke-width="${(sw * 0.35).toFixed(4)}"/>`;\n      }\n      if (pinJ && blen > pinOff * 2.2) {\n        beamsSvg += `<circle cx="${(x2 - ux * pinOff).toFixed(3)}" cy="${(y2 - uy * pinOff).toFixed(3)}" r="${pinR.toFixed(3)}" fill="#0b1120" stroke="${col}" stroke-width="${(sw * 0.35).toFixed(4)}"/>`;\n      }\n\n      if (tagText) {\n        const fsz = hasSimple && !bm.type_id ? fs * 0.68 : fs * 0.80;\n        beamsSvg += `<text x="${(x1 + x2) / 2}" y="${(y1 + y2) / 2 - sw * 1.3}" text-anchor="middle" fill="${col}" font-size="${fsz.toFixed(4)}" font-weight="700" font-family="Consolas">${tagText}</text>`;\n      }\n      beamsSvg += `</g>`;\n    }'
OLD_APP_RFP = "  function renderFloorPlan() {\n    if (!state.planData) return;\n    const mode = $('selPlanColorMode').value;\n    const res = SVGDrawers.drawFloorPlan(state.planData, mode);\n    state.planBaseVB = { ...res.viewBox };\n    state.planCurVB = { ...res.viewBox };\n    ThreeViewers.show2DZoomable('floorPlanSvg', res.html, (el) => bindTooltips(el));\n\n    const nTyp = state.planData.beams.filter((b) => b.type_id).length;\n    $('planLegendStats').textContent = `طبقه ${state.planData.story} | تیرها: ${state.planData.beams.length} (تیپ\u200cبندی\u200cشده: ${nTyp}) | گره\u200cها: ${state.planData.joints.length}`;\n  }"
NEW_APP_RFP = "  function renderFloorPlan() {\n    if (!state.planData) return;\n    const mode = $('selPlanColorMode') ? $('selPlanColorMode').value : 'type';\n    const bFilter = $('selPlanBeamFilter') ? $('selPlanBeamFilter').value : 'ALL';\n    const res = SVGDrawers.drawFloorPlan(state.planData, mode, bFilter);\n    state.planBaseVB = { ...res.viewBox };\n    state.planCurVB = { ...res.viewBox };\n    ThreeViewers.show2DZoomable('floorPlanSvg', res.html, (el) => bindTooltips(el));\n\n    const nRigid = state.planData.beams.filter((b) => b.type_id).length;\n    const nSimp = state.planData.beams.filter((b) => b.simple_type_label).length;\n    $('planLegendStats').textContent = `طبقه ${state.planData.story} | تیرها: ${state.planData.beams.length} (صلب: ${nRigid} | مفصلی: ${nSimp}) | گره\u200cها: ${state.planData.joints.length}`;\n  }\n\n  function refreshFloorPlanIfLoaded() {\n    if (state.planData && state.hasSnap) {\n      loadFloorPlan(state.planData.story);\n    }\n  }"
OLD_APP_SW = "  function switchSubtab(btn, paneId) {\n    const parent = btn.closest('.card');\n    parent.querySelectorAll('.subtab-btn').forEach((b) => b.classList.remove('active'));\n    parent.querySelectorAll('.subtab-pane').forEach((p) => p.classList.remove('active'));\n    btn.classList.add('active');\n    $(paneId).classList.add('active');\n  }"
NEW_APP_SW = "  function switchSubtab(btn, paneId) {\n    const parent = btn.closest('.card');\n    parent.querySelectorAll(':scope > .subtabs > .subtab-btn').forEach((b) => b.classList.remove('active'));\n    parent.querySelectorAll(':scope > .subtab-pane').forEach((p) => { p.classList.remove('active'); p.style.display = 'none'; });\n    btn.classList.add('active');\n    const target = $(paneId);\n    if (target) {\n      target.classList.add('active');\n      target.style.display = (paneId === 'des-rigid' || paneId === 'des-simple') ? 'flex' : 'block';\n    }\n  }"


def _read_lf(p: Path) -> str:
    return p.read_bytes().decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")


def _write_lf(p: Path, text: str) -> None:
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def _patch(rel_path: str, transform_fn, check_python: bool = False) -> None:
    p = Path(rel_path)
    if not p.exists():
        print(f"[SKIP] فایل یافت نشد: {rel_path}")
        return
    orig = _read_lf(p)
    upd, notes = transform_fn(orig)
    if upd == orig:
        print(f"[OK  ] {rel_path}: قبلاً اعمال شده است.")
        return
    bak = p.with_suffix(p.suffix + ".simp2a.bak")
    if not bak.exists():
        bak.write_bytes(p.read_bytes())
    _write_lf(p, upd)
    if check_python:
        try:
            py_compile.compile(str(p), doraise=True)
        except Exception as exc:
            _write_lf(p, orig)
            raise RuntimeError(f"خطای سینتکس در {rel_path} (بازگردانی شد): {exc}") from exc
    print(f"[DONE] {rel_path}: {', '.join(notes)}")


def _patch_simple_typifier(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if "col_hit.rotation_deg" in text:
        text = text.replace("col_hit.rotation_deg", 'getattr(col_hit, "local_angle_deg", 0.0)')
        notes.append("fixed col_hit.local_angle_deg")
    return text, notes


def _patch_backend_api(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if "SimpleWeldedTypifier" not in text:
        old_imp = "from grouping.typifier import ("
        new_imp = (
            "from design.simple_welded import SimpleWeldedConfig\n"
            "from grouping.simple_typifier import SimpleTypificationSummary, SimpleWeldedTypifier\n"
            + old_imp
        )
        if old_imp in text:
            text = text.replace(old_imp, new_imp, 1)
            notes.append("imported SimpleWeldedTypifier")

    if "self.simple_summary:" not in text:
        text = text.replace(
            "        self.typ_summary: Optional[TypificationSummary] = None\n",
            "        self.typ_summary: Optional[TypificationSummary] = None\n"
            "        self.simple_summary: Optional[SimpleTypificationSummary] = None\n",
            1,
        )
        notes.append("initialized self.simple_summary")

    if "self.simple_summary = None" not in text:
        text = re.sub(
            r"^([ \t]+)(self\.typ_summary = None)$",
            r"\1\2\n\1self.simple_summary = None",
            text,
            flags=re.MULTILINE,
        )
        notes.append("reset self.simple_summary on model reload")

    if "def run_simple_connection_design(" not in text:
        anchor = "    # ==========================================================================\n    # ۵. منوی ۴: نقشه پلان تعاملی طبقات"
        if anchor in text:
            text = text.replace(anchor, SIMPLE_METHODS_PY + anchor, 1)
            notes.append("added run_simple_connection_design, get_simple_type_detail, merge_simple_types")

    if "simple_type_label" not in text and OLD_FP_PY in text:
        text = text.replace(OLD_FP_PY, NEW_FP_PY, 1)
        notes.append("enriched get_floor_plan with per-end simple connection metadata")

    return text, notes


def _patch_html(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if '<span class="nav-num">۳</span>طراحی و تیپ‌بندی اتصالات</button>' in text:
        text = text.replace(
            '<span class="nav-num">۳</span>طراحی و تیپ‌بندی اتصالات</button>',
            '<span class="nav-num">۳</span>اتصالات (صلب و مفصلی)</button>',
            1,
        )
        notes.append("updated Menu 3 nav label")

    if 'id="des-simple"' not in text and OLD_HTML_HDR in text and OLD_HTML_END in text:
        text = text.replace(OLD_HTML_HDR, NEW_HTML_HDR, 1)
        text = text.replace(OLD_HTML_END, NEW_HTML_END, 1)
        notes.append("converted Menu 3 into 2 subtabs (Rigid + Simple Welded)")

    if 'id="selPlanBeamFilter"' not in text and OLD_FP_TB in text:
        text = text.replace(OLD_FP_TB, NEW_FP_TB, 1)
        text = text.replace(
            '<span><span class="pill info">خاکستری خط‌چین</span> تیر مفصلی (Pinned)</span>',
            '<span><span class="pill info">فیروزه‌ای/بنفش (دایره مفصل)</span> تیر مفصلی طراحی‌شده [S2L / SSKW / SEAT]</span>',
            1,
        )
        notes.append("added beam filter & simple legend to Menu 4 Floor Plan")

    if 'src="simple_ui.js"' not in text:
        text = text.replace(
            '<script src="stair_ui.js"></script>',
            '<script src="stair_ui.js"></script>\n<script src="simple_ui.js"></script>',
            1,
        )
        notes.append("included simple_ui.js script tag")

    return text, notes


def _patch_svg_drawers(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if "beamFilter = 'ALL'" not in text and OLD_SVG_PLAN in text:
        text = text.replace(OLD_SVG_PLAN, NEW_SVG_PLAN, 1)
        notes.append("upgraded drawFloorPlan with simple tags, pin circles, beamFilter & rich tooltips")
    return text, notes


def _patch_app_js(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if "refreshFloorPlanIfLoaded" not in text and OLD_APP_RFP in text:
        text = text.replace(OLD_APP_RFP, NEW_APP_RFP, 1)
        notes.append("updated renderFloorPlan() & added refreshFloorPlanIfLoaded()")

    if "refreshFloorPlanIfLoaded," not in text:
        old_ret = "    loadFloorPlan, renderFloorPlan, resetPlanZoom,"
        if old_ret in text:
            text = text.replace(old_ret, "    loadFloorPlan, renderFloorPlan, resetPlanZoom, refreshFloorPlanIfLoaded,", 1)
            notes.append("exported App.refreshFloorPlanIfLoaded")

    if OLD_APP_SW in text:
        text = text.replace(OLD_APP_SW, NEW_APP_SW, 1)
        notes.append("upgraded switchSubtab for nested flex subtab panes")

    return text, notes


def main() -> None:
    print("=" * 78)
    print("گام ۲-الف اتصالات مفصلی جوشی: منوی ۳ (زیرتب مفصلی) + پلان تعاملی منوی ۴ + API")
    print("=" * 78)
    _patch("grouping/simple_typifier.py", _patch_simple_typifier, check_python=True)
    _patch("ui_web/backend_api.py", _patch_backend_api, check_python=True)
    _patch("ui_web/assets/index.html", _patch_html, check_python=False)
    _patch("ui_web/assets/svg_drawers.js", _patch_svg_drawers, check_python=False)
    _patch("ui_web/assets/app.js", _patch_app_js, check_python=False)
    print("=" * 78)
    print("✔ گام ۲-الف با موفقیت اعمال شد! فایل 'ui_web/assets/simple_ui.js' را کپی و 'python main.py' را اجرا کنید.")


if __name__ == "__main__":
    main()
