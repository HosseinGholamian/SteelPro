# -*- coding: utf-8 -*-
"""
apply_bim_step7_wireup.py
گام ۷ (اتصال نهایی UI و API) برای موتور BIM استاندارد IFC4 v2.1:
  ۱. اتصال کامل نتایج طراحی (اتصالات صلب، مفصلی جوشی/پیچی، چشمه اتصال، سخت‌کننده جان تیر،
     ورق گاست مهاربند، مهار جانبی بال تیر Fly-Brace و دستگاه راهپله) به export_model_to_ifc4
  ۲. ذخیره خودکار جانمایی باکس راهپله روی پلان (Report/stair_layout_<model>.json) و بازیابی خودکار آن
  ۳. افزودن چک‌باکس‌های جدید در منوی ۱۰ (برش‌های Cope/RBS، گاست مهاربند، Fly-Brace، سخت‌کننده جان تیر)
"""

from __future__ import annotations

import py_compile
import re
from pathlib import Path
from typing import List, Tuple

STAIR_SIDECAR_HELPERS = '    def _stair_sidecar_path(self) -> Path:\n        raw_nm = ""\n        if self.snapshot is not None and getattr(self.snapshot, "model_filename", ""):\n            raw_nm = Path(self.snapshot.model_filename).stem\n        if not raw_nm:\n            raw_nm = self.config.project_name or "default_project"\n        safe = "".join(ch if (ch.isalnum() or ch in ("_", "-")) else "_" for ch in raw_nm).strip("_") or "project"\n        return Path("Report") / f"stair_layout_{safe}.json"\n\n    def _try_restore_stair_sidecar(self) -> None:\n        try:\n            from bim.staircase_builder import load_stair_layout_sidecar\n            from design.staircase.models import StairBoxExtraction, StairStoryLevel\n            data = load_stair_layout_sidecar(self._stair_sidecar_path())\n            if not data or not isinstance(data, dict):\n                return\n            ex_d = data.get("extraction")\n            if isinstance(ex_d, dict) and float(ex_d.get("x_max_m", 0) or 0) > float(ex_d.get("x_min_m", 0) or 0) + 0.5:\n                st_list = [\n                    StairStoryLevel(**{k: v for k, v in s.items() if k in StairStoryLevel.__dataclass_fields__})\n                    for s in (ex_d.get("stories") or []) if isinstance(s, dict)\n                ]\n                ex_clean = {k: v for k, v in ex_d.items() if k in StairBoxExtraction.__dataclass_fields__ and k != "stories"}\n                self.stair_extraction = StairBoxExtraction(**ex_clean, stories=st_list)\n                cfg_d = data.get("config") or {}\n                if cfg_d:\n                    cfg = self._dict_to_stair_config(cfg_d)\n                    wall_q = float(cfg_d.get("wall_dead_on_landing_beam_kN_m", 4.5))\n                    self.stair_package = run_full_staircase_design(cfg, extracted_box=self.stair_extraction, wall_dead_on_landing_beam_kN_m=wall_q)\n                    self.log.info(\n                        f"جانمایی و طراحی ذخیره\u200cشده راهپله خودکار بازیابی شد "\n                        f"({self.stair_extraction.box_length_clear_m}×{self.stair_extraction.box_width_clear_m}m -> {self.stair_package.stringer.profile_name})."\n                    )\n        except Exception as exc:\n            self.log.debug(f"عدم بازیابی جانمایی راهپله: {exc}")\n\n'
NEW_IFC4_API_BLOCK = '    def _build_ifc4_options(self, od: Dict[str, Any]) -> IFC4ExportOptions:\n        return IFC4ExportOptions(\n            include_frame=bool(od.get("include_frame", True)),\n            include_grid=bool(od.get("include_grid", True)),\n            include_cope_rbs_cuts=bool(od.get("include_cope_rbs_cuts", True)),\n            include_web_stiffeners=bool(od.get("include_web_stiffeners", True)),\n            include_rigid_connections=bool(od.get("include_rigid_connections", True)),\n            include_simple_connections=bool(od.get("include_simple_connections", True)),\n            include_panel_zone=bool(od.get("include_panel_zone", True)),\n            include_gussets=bool(od.get("include_gussets", True)),\n            include_fly_brace=bool(od.get("include_fly_brace", True)),\n            include_bolts=bool(od.get("include_bolts", True)),\n            include_staircase=bool(od.get("include_staircase", True)),\n            align_tos=True,\n            story_filter=str(od.get("story_filter", "ALL") or "ALL").strip(),\n        )\n\n    def start_ifc4_export_dialog(self, opts_dict: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:\n        """شروع غیرمسدودکننده (پس\u200cزمینه) خروجی BIM حرفه\u200cای IFC4 v2.1 بدون هنگ + درصد پیشرفت زنده."""\n        try:\n            if self.snapshot is None:\n                return _err("ابتدا در منوی ۱ مدل را استخراج یا Snapshot آفلاین بارگذاری کنید.")\n            cur_job = getattr(self, "_ifc4_job", None)\n            if cur_job and cur_job.get("running"):\n                return _err("یک عملیات خروجی BIM (IFC4) هم\u200cاکنون در حال اجرا است. لطفاً تا پایان صبر کنید.")\n\n            od = opts_dict or {}\n            opts = self._build_ifc4_options(od)\n            suf = "" if opts.story_filter.upper() == "ALL" else f"_{opts.story_filter}"\n            fpath = self._save_file_dialog(\n                f"{self.config.project_name}{suf}_BIM_IFC4.ifc",\n                ("IFC4 BIM Model (*.ifc)",),\n            )\n            if not fpath:\n                return _ok({"cancelled": True})\n            if not str(fpath).lower().endswith(".ifc"):\n                fpath = str(fpath) + ".ifc"\n\n            import threading\n            job_state: Dict[str, Any] = {\n                "running": True,\n                "done": False,\n                "pct": 1,\n                "msg": "شروع تولید فایل سه\u200cبعدی IFC4...",\n                "path": str(fpath),\n                "error": None,\n                "stats": None,\n            }\n            self._ifc4_job = job_state\n\n            def _on_prog(pct: int, msg: str) -> None:\n                job_state["pct"] = int(pct)\n                job_state["msg"] = str(msg)\n\n            def _worker() -> None:\n                try:\n                    st = export_model_to_ifc4(\n                        output_path=fpath,\n                        project_name=self.config.project_name,\n                        snap=self.snapshot,\n                        typ_summary=self.typ_summary,\n                        simple_summary=self.simple_summary,\n                        simple_bolted_summary=self.simple_bolted_summary,\n                        pz_results=self.pz_results or None,\n                        stiffener_results=self.stiffener_results or None,\n                        gusset_results=self.gusset_results or None,\n                        beam_bracing_results=self.beam_bracing_results or None,\n                        stair_package=self.stair_package,\n                        options=opts,\n                        progress_cb=_on_prog,\n                    )\n                    job_state["stats"] = st.to_dict()\n                    job_state["pct"] = 100\n                    job_state["msg"] = f"مدل IFC4 آماده شد ({st.file_size_kb:.1f} KB)"\n                except Exception as exc:\n                    self.log.error(f"خطا در تولید مدل IFC4: {exc}")\n                    self.log.debug(traceback.format_exc())\n                    job_state["error"] = str(exc)\n                finally:\n                    job_state["running"] = False\n                    job_state["done"] = True\n\n            th = threading.Thread(target=_worker, name="IFC4ExporterWorker", daemon=True)\n            th.start()\n            return _ok({"started": True, "path": str(fpath)})\n        except Exception as exc:\n            self.log.error(f"خطا در شروع خروجی IFC4: {exc}")\n            self.log.debug(traceback.format_exc())\n            return _err(exc)\n\n    def poll_ifc4_export(self) -> Dict[str, Any]:\n        """گزارش درصد پیشرفت لحظه\u200cای خروجی BIM (IFC4) در حال اجرا."""\n        j = getattr(self, "_ifc4_job", None)\n        if not j:\n            return _ok({"running": False, "done": False, "pct": 0, "msg": "", "error": None, "stats": None})\n        return _ok({\n            "running": bool(j.get("running", False)),\n            "done": bool(j.get("done", False)),\n            "pct": int(j.get("pct", 0)),\n            "msg": str(j.get("msg", "")),\n            "error": j.get("error"),\n            "stats": j.get("stats"),\n        })\n\n    def export_ifc4_dialog(self, opts_dict: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:\n        """خروجی مستقیم همگام BIM استاندارد IFC4 (سازگار با Tekla Structures و Autodesk Revit)."""\n        try:\n            if self.snapshot is None:\n                return _err("ابتدا در منوی ۱ مدل را استخراج یا Snapshot آفلاین بارگذاری کنید.")\n            od = opts_dict or {}\n            opts = self._build_ifc4_options(od)\n            suf = "" if opts.story_filter.upper() == "ALL" else f"_{opts.story_filter}"\n            fpath = self._save_file_dialog(\n                f"{self.config.project_name}{suf}_BIM_IFC4.ifc",\n                ("IFC4 BIM Model (*.ifc)",),\n            )\n            if not fpath:\n                return _ok({"cancelled": True})\n            if not str(fpath).lower().endswith(".ifc"):\n                fpath = str(fpath) + ".ifc"\n            st = export_model_to_ifc4(\n                output_path=fpath,\n                project_name=self.config.project_name,\n                snap=self.snapshot,\n                typ_summary=self.typ_summary,\n                simple_summary=self.simple_summary,\n                simple_bolted_summary=self.simple_bolted_summary,\n                pz_results=self.pz_results or None,\n                stiffener_results=self.stiffener_results or None,\n                gusset_results=self.gusset_results or None,\n                beam_bracing_results=self.beam_bracing_results or None,\n                stair_package=self.stair_package,\n                options=opts,\n            )\n            return _ok(st.to_dict())\n        except Exception as exc:\n            self.log.error(f"خطا در تولید مدل IFC4: {exc}")\n            self.log.debug(traceback.format_exc())\n            return _err(exc)\n\n'
FINAL_JS_EXPORT_IFC4 = "  let _ifc4PollTimer = null;\n\n  async function exportIFC4() {\n    if (!window.pywebview || !window.pywebview.api) {\n      toast('ارتباط با هسته پایتون برقرار نیست.', 'err');\n      return;\n    }\n    if (_ifc4PollTimer) {\n      toast('خروجی BIM (IFC4) هم\u200cاکنون در حال اجرا است...', 'warn');\n      return;\n    }\n    const opts = {\n      story_filter: $('ifcStoryFilter') ? $('ifcStoryFilter').value : 'ALL',\n      include_frame: true,\n      include_grid: $('ifcGrid') ? $('ifcGrid').checked : true,\n      include_cope_rbs_cuts: $('ifcCopeRbs') ? $('ifcCopeRbs').checked : true,\n      include_web_stiffeners: $('ifcWebStiff') ? $('ifcWebStiff').checked : true,\n      include_rigid_connections: $('ifcRigid') ? $('ifcRigid').checked : true,\n      include_simple_connections: $('ifcSimple') ? $('ifcSimple').checked : true,\n      include_panel_zone: $('ifcPz') ? $('ifcPz').checked : true,\n      include_gussets: $('ifcGusset') ? $('ifcGusset').checked : true,\n      include_fly_brace: $('ifcFlyBrace') ? $('ifcFlyBrace').checked : true,\n      include_bolts: $('ifcBolts') ? $('ifcBolts').checked : true,\n      include_staircase: $('ifcStair') ? $('ifcStair').checked : true,\n    };\n\n    const startRes = await callApi('start_ifc4_export_dialog', [opts], 'انتخاب مسیر ذخیره فایل BIM (IFC4)...');\n    if (!startRes || startRes.cancelled || !startRes.started) return;\n\n    const dock = $('logDock');\n    if (dock && dock.classList.contains('collapsed')) dock.classList.remove('collapsed');\n\n    const wrap = $('ifcProgressWrap');\n    const bar = $('ifcProgressBar');\n    const txt = $('ifcProgressText');\n    const pctEl = $('ifcProgressPct');\n    if (wrap) wrap.style.display = 'block';\n    if (bar) bar.style.width = '2%';\n    if (pctEl) pctEl.textContent = '2%';\n    if (txt) txt.textContent = 'شروع تولید مدل سه\u200cبعدی IFC4 حرفه\u200cای...';\n    setBusy(true, 'خروجی BIM (IFC4): 2% — در حال ساخت مدل...');\n\n    _ifc4PollTimer = setInterval(async () => {\n      try {\n        await pollLogs();\n        const r = await window.pywebview.api.poll_ifc4_export();\n        if (!r || !r.ok || !r.data) return;\n        const j = r.data;\n        const p = Math.max(0, Math.min(100, Number(j.pct || 0)));\n        if (bar) bar.style.width = p + '%';\n        if (pctEl) pctEl.textContent = p + '%';\n        if (txt && j.msg) txt.textContent = j.msg;\n        setBusy(true, `خروجی BIM (IFC4): ${p}% — ${j.msg || 'در حال پردازش...'}`);\n\n        if (j.done || !j.running) {\n          clearInterval(_ifc4PollTimer);\n          _ifc4PollTimer = null;\n          setBusy(false, 'آماده به کار');\n          await pollLogs();\n          if (j.error) {\n            toast('خطا در تولید مدل IFC4: ' + j.error, 'err');\n            if (txt) txt.textContent = 'خطا: ' + j.error;\n          } else if (j.stats) {\n            const d = j.stats;\n            if (bar) bar.style.width = '100%';\n            if (pctEl) pctEl.textContent = '100%';\n            const sumTxt = `✔ تکمیل شد (${d.file_size_kb} KB در ${d.elapsed_sec}s) — ستون:${d.columns}، تیر:${d.beams}، Cope/RBS:${d.cope_cuts || 0}/${d.rbs_cuts || 0}، ورق:${d.plates}، گاست:${d.gussets || 0}، FlyBrace:${d.fly_braces || 0}، پیچ:${d.bolts}، پله:${d.stair_elements || 0}`;\n            if (txt) txt.textContent = sumTxt;\n            toast(`مدل سه\u200cبعدی BIM (IFC4) ذخیره شد (${d.file_size_kb} KB): ${d.path}`);\n          }\n        }\n      } catch (e) {\n        clearInterval(_ifc4PollTimer);\n        _ifc4PollTimer = null;\n        setBusy(false, 'آماده به کار');\n        toast('خطای ارتباطی حین خروجی IFC4: ' + e, 'err');\n      }\n    }, 320);\n  }"

def _read_lf(p: Path) -> str:
    return p.read_bytes().decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")


def _write_lf(p: Path, text: str) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def _patch(rel_path: str, transform_fn, check_python: bool = False) -> None:
    p = Path(rel_path)
    if not p.exists():
        raise FileNotFoundError(f"فایل یافت نشد: {rel_path}")
    orig = _read_lf(p)
    upd, notes = transform_fn(orig)
    if upd == orig:
        print(f"[OK  ] {rel_path}: قبلاً اعمال شده است.")
        return
    bak = p.with_suffix(p.suffix + ".bim7.bak")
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


def _patch_backend_api(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    if "def _build_ifc4_options(" not in text:
        pat = re.compile(
            r"    def (?:start_ifc4_export_dialog|export_ifc4_dialog)\(.*?(?=    def export_dxf_package_dialog\()",
            re.S,
        )
        m = pat.search(text)
        if m:
            text = text[: m.start()] + NEW_IFC4_API_BLOCK + text[m.end() :]
            notes.append("upgraded IFC4 endpoints to pass ALL modules (stiffeners, gussets, fly-brace, cope/rbs, stair)")

    if "def _stair_sidecar_path(" not in text:
        anchor = "    def extract_stair_box("
        if anchor in text:
            text = text.replace(anchor, STAIR_SIDECAR_HELPERS + anchor, 1)
            notes.append("added stair layout auto-save/restore helpers")

    if "self._try_restore_stair_sidecar()" not in text:
        old_snap = "        self.stair_extraction = None\n        self.stair_package = None\n"
        new_snap = old_snap + "        self._try_restore_stair_sidecar()\n"
        if old_snap in text:
            text = text.replace(old_snap, new_snap, 1)
            notes.append("auto-restore saved stair layout on snapshot load")

    if "save_stair_layout_sidecar(self._stair_sidecar_path()" not in text:
        old_ex = "            self.stair_extraction = ex\n"
        new_ex = (
            "            self.stair_extraction = ex\n"
            "            try:\n"
            "                from bim.staircase_builder import save_stair_layout_sidecar\n"
            "                save_stair_layout_sidecar(self._stair_sidecar_path(), ex)\n"
            "            except Exception:\n"
            "                pass\n"
        )
        if old_ex in text:
            text = text.replace(old_ex, new_ex, 1)
            notes.append("auto-save stair box sidecar in extract_stair_box")

    if "save_stair_layout_sidecar(self._stair_sidecar_path(), self.stair_extraction" not in text:
        old_run = "            self.stair_package = pkg\n"
        new_run = (
            "            self.stair_package = pkg\n"
            "            if self.stair_extraction is not None:\n"
            "                try:\n"
            "                    from bim.staircase_builder import save_stair_layout_sidecar\n"
            "                    save_stair_layout_sidecar(self._stair_sidecar_path(), self.stair_extraction, req or {})\n"
            "                except Exception:\n"
            "                    pass\n"
        )
        if old_run in text:
            text = text.replace(old_run, new_run, 1)
            notes.append("auto-save stair config+box sidecar in run_staircase_design")

    return text, notes


def _patch_html(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    if 'id="ifcCopeRbs"' not in text:
        anchor = '<label class="chk"><input type="checkbox" id="ifcGrid" checked /> آکس‌بندی (IfcGrid)</label>'
        extra = (
            anchor
            + '\n            <label class="chk"><input type="checkbox" id="ifcCopeRbs" checked /> برش‌های Cope و RBS</label>'
            + '\n            <label class="chk"><input type="checkbox" id="ifcGusset" checked /> ورق گاست مهاربند</label>'
            + '\n            <label class="chk"><input type="checkbox" id="ifcFlyBrace" checked /> مهار جانبی تیر (Fly-Brace)</label>'
            + '\n            <label class="chk"><input type="checkbox" id="ifcWebStiff" checked /> سخت‌کننده جان تیر</label>'
        )
        if anchor in text:
            text = text.replace(anchor, extra, 1)
            notes.append("added Cope/RBS, Gusset, Fly-Brace & Web Stiffener checkboxes to BIM card")

    if 'id="ifcProgressWrap"' not in text:
        anchor = '          <button class="btn btn-info" onclick="App.exportIFC4()">🏗 خروجی BIM سه‌بعدی (IFC4 — Tekla / Revit)</button>\n        </div>'
        repl = (
            '          <button class="btn btn-info" id="btnExportIfc4" onclick="App.exportIFC4()">🏗 خروجی BIM سه‌بعدی (IFC4 — Tekla / Revit)</button>\n'
            '          <div id="ifcProgressWrap" style="display:none;width:100%;margin-top:4px;">\n'
            '            <div style="display:flex;justify-content:space-between;font-size:11.5px;color:#7dd3fc;margin-bottom:4px;">\n'
            '              <span id="ifcProgressText">در حال آماده‌سازی...</span>\n'
            '              <strong id="ifcProgressPct" class="ltr">0%</strong>\n'
            '            </div>\n'
            '            <div style="width:100%;height:7px;background:rgba(15,23,42,0.85);border-radius:6px;overflow:hidden;border:1px solid rgba(56,189,248,0.35);">\n'
            '              <div id="ifcProgressBar" style="width:0%;height:100%;background:linear-gradient(90deg,#0ea5e9,#22c55e);transition:width 0.25s ease;"></div>\n'
            '            </div>\n'
            '          </div>\n'
            '        </div>'
        )
        if anchor in text:
            text = text.replace(anchor, repl, 1)
            notes.append("added live percentage progress bar inside BIM card")

    return text, notes


def _patch_app_js(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    if "exportDXFPackage, exportIFC4," not in text:
        old_ret = "exportExcel, exportWord, exportDXFPackage,"
        new_ret = "exportExcel, exportWord, exportDXFPackage, exportIFC4,"
        if old_ret in text:
            text = text.replace(old_ret, new_ret, 1)
            notes.append("exported exportIFC4 on window.App")

    if "include_cope_rbs_cuts:" not in text:
        pat = re.compile(
            r"(?:  let _ifc4PollTimer = null;\n\n)?  async function exportIFC4\(\) \{.*?\n  \}(?=\n\n  function _populateIfcStories)",
            re.S,
        )
        m = pat.search(text)
        if m:
            text = text[: m.start()] + FINAL_JS_EXPORT_IFC4 + text[m.end() :]
            notes.append("wired Cope/RBS, Gusset, Fly-Brace & Web Stiffener options + detailed BIM summary")

    return text, notes


def main() -> None:
    print("=" * 88)
    print("گام ۷ (اتصال نهایی): هماهنگ‌سازی کامل UI و Backend با موتور ماژولار BIM IFC4 v2.1")
    print("=" * 88)
    req_files = [
        "bim/step_writer.py", "bim/geometry_engine.py", "bim/frame_builder.py",
        "bim/panel_zone_builder.py", "bim/conn_rigid.py", "bim/conn_simple.py",
        "bim/bracing_flybrace_builder.py", "bim/staircase_builder.py", "bim/ifc4_exporter.py",
    ]
    missing = [f for f in req_files if not Path(f).exists()]
    if missing:
        raise FileNotFoundError(f"این فایل‌ها باید داخل پوشه bim/ قرار گرفته باشند: {', '.join(missing)}")

    _patch("ui_web/backend_api.py", _patch_backend_api, check_python=True)
    _patch("ui_web/assets/index.html", _patch_html, check_python=False)
    _patch("ui_web/assets/app.js", _patch_app_js, check_python=False)
    print("=" * 88)
    print("✔ هر ۷ گام ماژول BIM (IFC4 v2.1) با موفقیت کامل شد! 'python main.py' را اجرا کنید.")


if __name__ == "__main__":
    main()
