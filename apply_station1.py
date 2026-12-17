# -*- coding: utf-8 -*-
"""
apply_station1.py
پچ یکپارچه ایستگاه ۱ (تثبیت و پاکسازی ۱۰۰٪ هسته و رابط کاربری)
"""

from __future__ import annotations

import py_compile
import re
from pathlib import Path


def patch_file(rel_path: str, transform_fn, check_python: bool = True) -> None:
    p = Path(rel_path)
    if not p.exists():
        print(f"[SKIP] فایل یافت نشد: {rel_path}")
        return
    original = p.read_text(encoding="utf-8")
    updated, notes = transform_fn(original)
    if updated == original:
        print(f"[OK  ] {rel_path}: قبلاً اعمال شده است.")
        return

    bak = p.with_suffix(p.suffix + ".st1.bak")
    if not bak.exists():
        bak.write_text(original, encoding="utf-8")
    p.write_text(updated, encoding="utf-8")

    if check_python:
        try:
            py_compile.compile(str(p), doraise=True)
        except Exception as exc:
            p.write_text(original, encoding="utf-8")
            raise RuntimeError(f"خطای سینتکس در {rel_path} (بازگردانی شد): {exc}") from exc
    print(f"[DONE] {rel_path}: {', '.join(notes)}")


def _patch_etabs_client(text: str):
    notes = []
    old = (
        "    def set_units(self, unit_code: int = UNIT_KN_M_C) -> None:\n"
        "        ret = self.sap_model.SetPresentUnits(int(unit_code))\n"
        "        check_oapi_ret(ret, f\"SetPresentUnits({unit_code})\")"
    )
    new = (
        "    def set_units(self, unit_code: int = UNIT_KN_M_C) -> None:\n"
        "        # جلوگیری از ثبت نقطه Undo اضافی در ETABS وقتی واحد مدل از قبل kN-m است\n"
        "        try:\n"
        "            if int(self.sap_model.GetPresentUnits()) == int(unit_code):\n"
        "                return\n"
        "        except Exception:\n"
        "            pass\n"
        "        ret = self.sap_model.SetPresentUnits(int(unit_code))\n"
        "        check_oapi_ret(ret, f\"SetPresentUnits({unit_code})\")"
    )
    if old in text:
        text = text.replace(old, new, 1)
        notes.append("Skip redundant SetPresentUnits")
    return text, notes


def _patch_extractors(text: str):
    notes = []
    old = (
        "        if extract_forces:\n"
        "            if not self.client.is_model_locked():\n"
        "                self.diag.warn(\n"
        "                    \"Extractor.Forces\", \"AnalysisStatus\",\n"
        "                    \"مدل در ETABS قفل نیست (ممکن است تحلیل نشده باشد). نیروهای داخلی ممکن است خالی باشند.\",\n"
        "                    hint=\"قبل از استخراج نیروها یک‌بار Run Analysis را در ETABS انجام دهید.\",\n"
        "                )\n"
        "            self._extract_beam_gravity_forces(snap)\n"
        "            self._extract_column_forces(snap)"
    )
    new = (
        "        if extract_forces:\n"
        "            if not self.client.is_model_locked():\n"
        "                self.diag.warn(\n"
        "                    \"Extractor.Forces\", \"AnalysisStatus\",\n"
        "                    \"مدل در ETABS قفل نیست (تحلیل نشده)؛ برای جلوگیری از خطای COM/Undo خواندن نیروها رد شد.\",\n"
        "                    hint=\"قبل از استخراج نیروها یک‌بار Run Analysis را در ETABS انجام دهید.\",\n"
        "                )\n"
        "            else:\n"
        "                self._extract_beam_gravity_forces(snap)\n"
        "                self._extract_column_forces(snap)"
    )
    if old in text:
        text = text.replace(old, new, 1)
        notes.append("Skip FrameForce calls on unlocked ETABS model")
    return text, notes


NEW_WEB_LAYOUT_FN = (
    "def _find_best_web_bolt_layout(\n"
    "    hw_avail: float, s_v: float, s_h: float, le_v: float, le_h: float, n_min: int\n"
    ") -> Optional[Dict[str, Any]]:\n"
    "    \"\"\"چیدمان استاندارد اجرایی وصله جان: اولویت با ۲ ستون افقی (سپس ۳ و ۴) و حداکثر ردیف عمودی.\"\"\"\n"
    "    if hw_avail < 2.0 * le_v or s_v <= 1e-6:\n"
    "        return None\n"
    "    max_rows = int(math.floor((hw_avail - 2.0 * le_v) / s_v)) + 1\n"
    "    if max_rows < 2:\n"
    "        return None\n\n"
    "    for cols in (2, 3, 4):\n"
    "        rows_req = max(2, int(math.ceil(max(4, n_min) / float(cols))))\n"
    "        if rows_req <= max_rows:\n"
    "            n_b = rows_req * cols\n"
    "            bw_one = round_up_mm(2.0 * le_h + (cols - 1) * s_h, 5.0)\n"
    "            hw_act = round_up_mm(2.0 * le_v + (rows_req - 1) * s_v, 5.0)\n"
    "            if hw_act <= hw_avail + 1e-4:\n"
    "                return {\n"
    "                    \"n_bolts\": n_b,\n"
    "                    \"cols\": cols,\n"
    "                    \"rows\": rows_req,\n"
    "                    \"Ip_m2\": _calc_polar_moment(rows_req, cols, s_v, s_h),\n"
    "                    \"bw_one_m\": bw_one,\n"
    "                    \"hw_actual_m\": hw_act,\n"
    "                }\n"
    "    return None"
)

NEW_FLANGE_LOOP = (
    "    # انتخاب قطر پیچ متناسب با عرض ورق داخلی (جلوگیری از سوراخ بیش‌ازحد بزرگ در ورق باریک)\n"
    "    w_bot = max(0.030, round_down_mm((bf - tw) / 2.0 - 0.020, 2.0))\n"
    "    w_top = bf\n"
    "    if selected_bolt is not None:\n"
    "        bp_chk = get_bolt_properties(selected_bolt, params.bolt_grade, slip_critical=True)\n"
    "        if w_bot < 2.15 * bp_chk[\"hole_m\"]:\n"
    "            for b_try in reversed(flange_candidates):\n"
    "                bp2 = get_bolt_properties(b_try, params.bolt_grade, slip_critical=True)\n"
    "                if bp2[\"d_m\"] <= d_bolt_max + 1e-6 and w_bot >= 2.15 * bp2[\"hole_m\"]:\n"
    "                    selected_bolt = b_try\n"
    "                    bp = bp2\n"
    "                    d_b = bp[\"d_m\"]\n"
    "                    d_h = bp[\"hole_m\"]\n"
    "                    break\n\n"
    "    f_flange = mf / max(0.05, d - tf)\n"
    "    max_t_m = float(getattr(params, \"max_plate_thickness_mm\", 40.0)) / 1000.0\n\n"
    "    # محاسبه متعادل و مستقیم ضخامت ورق بیرونی و داخلی (همیشه tp_top >= tp_bot، بدون باد کردن ورق داخلی!)\n"
    "    sig_top = min(fy_p, 0.9 * fu_p * max(0.25, (w_top - 2.0 * d_h) / max(1e-4, w_top)))\n"
    "    sig_bot = min(fy_p, 0.9 * fu_p * max(0.25, (w_bot - 1.0 * d_h) / max(1e-4, w_bot)))\n"
    "    sig_allow = max(1.0, min(sig_top, sig_bot))\n"
    "    a_tot_req = f_flange / sig_allow\n\n"
    "    t_eq = a_tot_req / max(1e-6, w_top + 2.0 * w_bot)\n"
    "    if t_eq > min(max_t_m, max(tf, 0.015)):\n"
    "        w_top = round_up_mm(bf + 0.040, 5.0)\n"
    "        sig_top = min(fy_p, 0.9 * fu_p * max(0.25, (w_top - 2.0 * d_h) / max(1e-4, w_top)))\n"
    "        sig_allow = max(1.0, min(sig_top, sig_bot))\n"
    "        a_tot_req = f_flange / sig_allow\n"
    "        t_eq = a_tot_req / max(1e-6, w_top + 2.0 * w_bot)\n\n"
    "    tp_top, _ = select_plate_thickness_capped(t_eq, params, min_t_m=0.008)\n"
    "    a_bot_req = max(0.0, (a_tot_req - tp_top * w_top) / 2.0)\n"
    "    tp_bot, _ = select_plate_thickness_capped(max(0.008, a_bot_req / max(1e-6, w_bot)), params, min_t_m=0.008)\n\n"
    "    if tp_bot > tp_top:\n"
    "        tp_top = tp_bot\n"
    "        a_bot_req2 = max(0.0, (a_tot_req - tp_top * w_top) / 2.0)\n"
    "        tp_bot, _ = select_plate_thickness_capped(max(0.008, a_bot_req2 / max(1e-6, w_bot)), params, min_t_m=0.008)\n\n"
    "    a_top = tp_top * w_top\n"
    "    a_bot = tp_bot * w_bot\n"
    "    denom = max(1e-9, a_top + 2.0 * a_bot)\n"
    "    f_top = (a_top / denom) * f_flange\n"
    "    f_bot = (a_bot / denom) * f_flange\n"
    "    an_top = max(1e-6, (w_top - 2.0 * d_h)) * tp_top\n"
    "    an_bot = max(1e-6, (w_bot - 1.0 * d_h)) * tp_bot\n"
    "    top_ok = (f_top <= fy_p * a_top + 1e-3) and (f_top <= 0.9 * fu_p * an_top + 1e-3)\n"
    "    bot_ok = (f_bot <= fy_p * a_bot + 1e-3) and (f_bot <= 0.9 * fu_p * an_bot + 1e-3)\n"
    "    plates_ok = top_ok and bot_ok\n"
    "    if tp_top > tf * 1.15 + 1e-4:\n"
    "        warnings.append(\n"
    "            f\"ضخامت ورق وصله بال ({tp_top*1000:.0f}mm) از ضخامت بال تیر ({tf*1000:.0f}mm) بیشتر شد؛ ارتقای ورق به ST52 یا تغییر اتصال به RBS بررسی شود.\"\n"
    "        )"
)


def _patch_tree_splice(text: str):
    notes = []
    pat_web = re.compile(r"def _find_best_web_bolt_layout\([\s\S]*?return best", re.MULTILINE)
    if pat_web.search(text):
        text = pat_web.sub(lambda _: NEW_WEB_LAYOUT_FN, text, count=1)
        notes.append("Vertical web bolt layout (2->3->4 cols)")

    pat_fl = re.compile(
        r"    f_flange = mf / max\(0\.05, d - tf\)[\s\S]*?        if not changed:\n            break",
        re.MULTILINE,
    )
    if pat_fl.search(text):
        text = pat_fl.sub(lambda _: NEW_FLANGE_LOOP, text, count=1)
        notes.append("Balanced flange splice plates (tp_top >= tp_bot)")

    old_up = "    if not ok and getattr(params, \"auto_upgrade_plate_to_st52\", True) and fy_p < 350_000.0:"
    new_up = "    need_st52 = (not ok) or (fl.get(\"tp_top_mm\", 0) > tf * 1000.0 * 1.05)\n    if need_st52 and getattr(params, \"auto_upgrade_plate_to_st52\", True) and fy_p < 350_000.0:"
    if old_up in text:
        text = text.replace(old_up, new_up, 1)
        notes.append("Auto ST52 when splice plate > beam flange")
    return text, notes


def _patch_panel_zone(text: str):
    notes = []
    if "doubler_mode:" not in text:
        text = text.replace(
            "    doubler_plate_needed: bool = False\n    t_doubler_each_mm: float = 0.0",
            "    doubler_plate_needed: bool = False\n    t_doubler_each_mm: float = 0.0\n    doubler_mode: str = \"NONE\"           # NONE | WEB_DOUBLER_PLATE | BOX_THICKER_WALL\n    box_pz_wall_thickness_mm: float = 0.0\n    continuity_mode: str = \"NONE\"        # NONE | CONTINUITY_PLATE | INTERNAL_DIAPHRAGM",
            1,
        )
        notes.append("PanelZone BOX fields")

    if 'res.doubler_mode = "BOX_THICKER_WALL"' not in text:
        old_tail = (
            "    res.doubler_plate_needed = doubler_needed\n"
            "    res.t_doubler_each_mm = round(t_doubler_each_m * 1000.0, 1)\n"
            "    res.continuity_plate_needed = cp_needed"
        )
        new_tail = (
            "    is_box_col = (col_bot.section.shape_family == \"BOX\")\n"
            "    res.doubler_plate_needed = doubler_needed\n"
            "    if doubler_needed and is_box_col:\n"
            "        res.doubler_mode = \"BOX_THICKER_WALL\"\n"
            "        tw_box_mm = round(ax[\"tw_col\"] * 1000.0, 1)\n"
            "        req_wall_m = ax[\"tw_col\"] + t_each_req\n"
            "        new_wall_mm = round(snap_plate_thickness_m(req_wall_m, min_t_m=ax[\"tw_col\"], available_mm=params.available_plate_thicknesses_mm) * 1000.0, 1)\n"
            "        res.box_pz_wall_thickness_mm = new_wall_mm\n"
            "        res.t_doubler_each_mm = round(max(0.0, new_wall_mm - tw_box_mm), 1)\n"
            "        res.warnings.append(\n"
            "            f\"در ستون BOX چسباندن ورق مضاعف بیرونی مجاز نیست؛ ضخامت جداره باکس در ناحیه چشمه اتصال از {tw_box_mm:.0f}mm به {new_wall_mm:.0f}mm افزایش یابد.\"\n"
            "        )\n"
            "    elif doubler_needed:\n"
            "        res.doubler_mode = \"WEB_DOUBLER_PLATE\"\n"
            "        res.t_doubler_each_mm = round(t_doubler_each_m * 1000.0, 1)\n"
            "    else:\n"
            "        res.doubler_mode = \"NONE\"\n"
            "        res.t_doubler_each_mm = 0.0\n\n"
            "    res.continuity_plate_needed = cp_needed\n"
            "    res.continuity_mode = (\"INTERNAL_DIAPHRAGM\" if is_box_col else \"CONTINUITY_PLATE\") if cp_needed else \"NONE\""
        )
        if old_tail in text:
            text = text.replace(old_tail, new_tail, 1)
            notes.append("BOX thickened-wall logic & internal diaphragm")

    if "doubler_mode_X" not in text:
        old_dict = (
            "            \"t_doubler_each_X_mm\": self.max_t_doubler_x_mm,\n"
            "            \"t_doubler_each_Y_mm\": self.max_t_doubler_y_mm,"
        )
        new_dict = (
            "            \"t_doubler_each_X_mm\": self.max_t_doubler_x_mm,\n"
            "            \"t_doubler_each_Y_mm\": self.max_t_doubler_y_mm,\n"
            "            \"doubler_mode_X\": self.dir_x.doubler_mode if self.dir_x else \"NONE\",\n"
            "            \"doubler_mode_Y\": self.dir_y.doubler_mode if self.dir_y else \"NONE\",\n"
            "            \"box_pz_wall_X_mm\": self.dir_x.box_pz_wall_thickness_mm if self.dir_x else 0.0,\n"
            "            \"box_pz_wall_Y_mm\": self.dir_y.box_pz_wall_thickness_mm if self.dir_y else 0.0,\n"
            "            \"continuity_mode\": (self.dir_x.continuity_mode if (self.dir_x and self.dir_x.continuity_plate_needed) else (self.dir_y.continuity_mode if (self.dir_y and self.dir_y.continuity_plate_needed) else \"NONE\")),"
        )
        if old_dict in text:
            text = text.replace(old_dict, new_dict, 1)
            notes.append("JointPanelZoneResult.to_dict BOX fields")
    return text, notes


def _patch_nesting(text: str):
    notes = []
    old = '                for dir_lbl, t_dp, dir_obj in (("X", jpz.max_t_doubler_x_mm, jpz.dir_x), ("Y", jpz.max_t_doubler_y_mm, jpz.dir_y)):\n                    if t_dp > 0:'
    new = '                for dir_lbl, t_dp, dir_obj in (("X", jpz.max_t_doubler_x_mm, jpz.dir_x), ("Y", jpz.max_t_doubler_y_mm, jpz.dir_y)):\n                    if t_dp > 0 and getattr(dir_obj, "doubler_mode", "") != "BOX_THICKER_WALL":'
    if old in text:
        text = text.replace(old, new, 1)
        notes.append("Exclude BOX external doubler from plate BOM")
    return text, notes


def _patch_backend_api(text: str):
    notes = []
    if "_GLOBAL_COM_LOCK" not in text:
        old_ctx = (
            "class _ComContext:\n"
            "    \"\"\"مدیریت امن CoInitialize/CoUninitialize در تردهای PyWebView برای ارتباط با ETABS COM.\"\"\"\n\n"
            "    def __enter__(self):\n"
            "        self._init = False\n"
            "        try:\n"
            "            import comtypes\n"
            "            comtypes.CoInitialize()\n"
            "            self._init = True\n"
            "        except Exception:\n"
            "            pass\n"
            "        return self\n\n"
            "    def __exit__(self, exc_type, exc_val, exc_tb):\n"
            "        if self._init:\n"
            "            try:\n"
            "                import comtypes\n"
            "                comtypes.CoUninitialize()\n"
            "            except Exception:\n"
            "                pass"
        )
        new_ctx = (
            "_GLOBAL_COM_LOCK = threading.Lock()\n\n\n"
            "class _ComContext:\n"
            "    \"\"\"مدیریت ایمن و تک‌ترد (Serialized) ارتباط COM با ETABS برای جلوگیری از خطاهای هم‌زمانی و Undo.\"\"\"\n\n"
            "    def __enter__(self):\n"
            "        _GLOBAL_COM_LOCK.acquire()\n"
            "        self._init = False\n"
            "        try:\n"
            "            import comtypes\n"
            "            comtypes.CoInitialize()\n"
            "            self._init = True\n"
            "        except Exception:\n"
            "            pass\n"
            "        return self\n\n"
            "    def __exit__(self, exc_type, exc_val, exc_tb):\n"
            "        try:\n"
            "            if self._init:\n"
            "                try:\n"
            "                    import comtypes\n"
            "                    comtypes.CoUninitialize()\n"
            "                except Exception:\n"
            "                    pass\n"
            "        finally:\n"
            "            _GLOBAL_COM_LOCK.release()"
        )
        if old_ctx in text:
            text = text.replace(old_ctx, new_ctx, 1)
            notes.append("Serialized _GLOBAL_COM_LOCK for ETABS COM safety")
    return text, notes


def _patch_index_html(text: str):
    notes = []
    old_ebf = (
        '            <div id="ebfResultBox" style="background:var(--bg);border:1px solid var(--border);border-radius:8px;padding:10px;font-size:12px;line-height:1.85;min-height:170px;color:var(--muted);">\n'
        '              ابعاد تیر پیوند را وارد کرده و «محاسبه تیر پیوند» را بزنید...\n'
        '            </div>'
    )
    new_ebf = (
        '            <div id="ebfSvgBox" class="svg-box" style="height:215px;min-height:215px;margin-bottom:8px;"><span style="color:var(--muted)">شماتیک تیر پیوند و سخت‌کننده‌ها اینجا نمایش داده می‌شود</span></div>\n'
        '            <div id="ebfResultBox" style="background:var(--bg);border:1px solid var(--border);border-radius:8px;padding:10px;font-size:12px;line-height:1.85;min-height:110px;color:var(--muted);">\n'
        '              ابعاد تیر پیوند را وارد کرده و «محاسبه تیر پیوند» را بزنید...\n'
        '            </div>'
    )
    if "ebfSvgBox" not in text and old_ebf in text:
        text = text.replace(old_ebf, new_ebf, 1)
        notes.append("Added EBF Link 2D SVG viewer")

    old_gus = (
        '        <div class="card">\n'
        '          <div class="card-title"><span>طراحی ورق گاست مهاربندهای مدل (روش وایتمور و تورنتون)</span><span id="braceBadge" class="pill info">-</span></div>\n'
        '          <div class="table-wrap">\n'
        '            <table>\n'
        '              <thead><tr><th>طبقه</th><th>مهاربند</th><th>مقطع</th><th>Tu (kN)</th><th>جوش (۴ خط)</th><th>ضخامت گاست</th><th>فاصله ۲t</th><th>وضعیت</th></tr></thead>\n'
        '              <tbody id="tblGussetBody"><tr><td colspan="8" style="text-align:center;color:var(--muted)">دکمه اسکن را بزنید.</td></tr></tbody>\n'
        '            </table>\n'
        '          </div>\n'
        '        </div>'
    )
    new_gus = (
        '        <div class="grid-5-7">\n'
        '          <div class="card">\n'
        '            <div class="card-title"><span>ورق گاست مهاربندهای مدل (برای مشاهده نقشه کلیک کنید)</span><span id="braceBadge" class="pill info">-</span></div>\n'
        '            <div class="table-wrap">\n'
        '              <table>\n'
        '                <thead><tr><th>طبقه</th><th>مهاربند</th><th>مقطع</th><th>Tu (kN)</th><th>گاست</th><th>وضعیت</th></tr></thead>\n'
        '                <tbody id="tblGussetBody"><tr><td colspan="6" style="text-align:center;color:var(--muted)">دکمه اسکن را بزنید.</td></tr></tbody>\n'
        '              </table>\n'
        '            </div>\n'
        '          </div>\n'
        '          <div class="card">\n'
        '            <div class="card-title"><span id="gussetViewTitle">نقشه اجرایی ورق گاست (مقطع وایتمور و خط مفصل ۲t)</span></div>\n'
        '            <div id="gussetSvgBox" class="svg-box" style="height:310px;"><span style="color:var(--muted)">روی یکی از مهاربندهای جدول کلیک کنید</span></div>\n'
        '          </div>\n'
        '        </div>'
    )
    if "gussetSvgBox" not in text and old_gus in text:
        text = text.replace(old_gus, new_gus, 1)
        notes.append("Added Gusset Plate 2D SVG viewer")

    if 'id="connSvgBox" class="svg-box" style="height:285px;"' in text:
        text = text.replace('id="connSvgBox" class="svg-box" style="height:285px;"', 'id="connSvgBox" class="svg-box" style="height:350px;"', 1)
        notes.append("Enlarged connection SVG box")
    if 'id="cutMapSvg" class="svg-box" style="height:260px;"' in text:
        text = text.replace('id="cutMapSvg" class="svg-box" style="height:260px;"', 'id="cutMapSvg" class="svg-box" style="height:320px;"', 1)
        notes.append("Enlarged Cut-Map SVG box")
    return text, notes


def _patch_app_js(text: str):
    notes = []
    if "gussetsData:" not in text:
        text = text.replace("    pzRows: [],", "    pzRows: [],\n    gussetsData: [],", 1)
        notes.append("Added gussetsData state")

    old_gus_render = (
        "    $('braceBadge').textContent = `مهاربندهای مدل: ${d.braces_total} | گره‌های میانی: ${d.braced_nodes.length}`;\n"
        "    $('tblGussetBody').innerHTML = d.gussets.map((g) => `<tr>\n"
        "      <td class=\"ltr\">${g.story}</td><td class=\"ltr\">${g.brace_label}</td><td class=\"ltr\">${g.brace_section}</td>\n"
        "      <td class=\"num\">${g.t_demand_kN}</td><td class=\"ltr\">L=${g.weld_length_mm} (aw=${g.weld_aw_mm})</td>\n"
        "      <td class=\"num\">${g.gusset_thickness_mm} mm</td><td class=\"num\">${g.hinge_clearance_2t_mm} mm</td>\n"
        "      <td>${g.is_ok ? '<span class=\"pill ok\">OK</span>' : '<span class=\"pill bad\">CHECK</span>'}</td>\n"
        "    </tr>`).join('');"
    )
    new_gus_render = (
        "    state.gussetsData = d.gussets || [];\n"
        "    $('braceBadge').textContent = `مهاربندهای مدل: ${d.braces_total} | گره‌های میانی: ${d.braced_nodes.length}`;\n"
        "    $('tblGussetBody').innerHTML = state.gussetsData.map((g, idx) => `<tr onclick=\"App.selectGusset(${idx})\" id=\"tr-gus-${idx}\">\n"
        "      <td class=\"ltr\">${g.story}</td><td class=\"ltr\">${g.brace_label}</td><td class=\"ltr\">${g.brace_section}</td>\n"
        "      <td class=\"num\">${g.t_demand_kN}</td><td class=\"num\">PL ${g.gusset_thickness_mm}mm</td>\n"
        "      <td>${g.is_ok ? '<span class=\"pill ok\">OK</span>' : '<span class=\"pill bad\">CHECK</span>'}</td>\n"
        "    </tr>`).join('');\n"
        "    if (state.gussetsData.length) selectGusset(0);"
    )
    if old_gus_render in text:
        text = text.replace(old_gus_render, new_gus_render, 1)
        notes.append("Interactive Gusset table click")

    if "function selectGusset(" not in text:
        anchor = "  async function calcEbfQuick() {"
        add_fn = (
            "  function selectGusset(idx) {\n"
            "    const g = state.gussetsData[idx];\n"
            "    if (!g) return;\n"
            "    document.querySelectorAll('#tblGussetBody tr').forEach((tr) => tr.classList.remove('selected'));\n"
            "    const rowEl = $('tr-gus-' + idx); if (rowEl) rowEl.classList.add('selected');\n"
            "    $('gussetViewTitle').textContent = `ورق گاست مهاربند ${g.brace_label} (${g.brace_section}) — طبقه ${g.story}`;\n"
            "    if ($('gussetSvgBox')) $('gussetSvgBox').innerHTML = SVGDrawers.drawGussetPlate(g);\n"
            "  }\n\n"
        )
        if anchor in text:
            text = text.replace(anchor, add_fn + anchor, 1)
            notes.append("Added selectGusset()")

    old_ebf_res = "    $('ebfResultBox').innerHTML = `"
    new_ebf_res = "    if ($('ebfSvgBox')) $('ebfSvgBox').innerHTML = SVGDrawers.drawEBFLink(d, req);\n    $('ebfResultBox').innerHTML = `"
    if "drawEBFLink" not in text and old_ebf_res in text:
        text = text.replace(old_ebf_res, new_ebf_res, 1)
        notes.append("Connected drawEBFLink()")

    old_pz_col = '      <td class="num">${r.t_doubler_each_X_mm}/${r.t_doubler_each_Y_mm} mm</td>'
    new_pz_col = '      <td class="num">${(r.doubler_mode_X === "BOX_THICKER_WALL" || r.doubler_mode_Y === "BOX_THICKER_WALL") ? `<span class="pill warn">Wall:${r.box_pz_wall_X_mm||"-"}/${r.box_pz_wall_Y_mm||"-"}mm</span>` : `${r.t_doubler_each_X_mm}/${r.t_doubler_each_Y_mm} mm`}</td>'
    if "BOX_THICKER_WALL" not in text and old_pz_col in text:
        text = text.replace(old_pz_col, new_pz_col, 1)
        notes.append("PanelZone table BOX wall label")

    if "selectGusset," not in text:
        text = text.replace("runStiffenersBracing, calcEbfQuick,", "runStiffenersBracing, selectGusset, calcEbfQuick,", 1)
        notes.append("Exported selectGusset")
    return text, notes


def main() -> None:
    print("=" * 74)
    print("اجرای پچ یکپارچه ایستگاه ۱ روی SteelConnPro")
    print("=" * 74)
    patch_file("core/etabs_client.py", _patch_etabs_client, check_python=True)
    patch_file("core/extractors.py", _patch_extractors, check_python=True)
    patch_file("design/tree_splice.py", _patch_tree_splice, check_python=True)
    patch_file("design/panel_zone.py", _patch_panel_zone, check_python=True)
    patch_file("grouping/nesting_optimizer.py", _patch_nesting, check_python=True)
    patch_file("ui_web/backend_api.py", _patch_backend_api, check_python=True)
    patch_file("ui_web/assets/index.html", _patch_index_html, check_python=False)
    patch_file("ui_web/assets/app.js", _patch_app_js, check_python=False)
    print("=" * 74)
    print("پچ ایستگاه ۱ کامل شد! فایل ui_web/assets/svg_drawers.js را جایگزین کرده و python main.py را اجرا کنید.")


if __name__ == "__main__":
    main()