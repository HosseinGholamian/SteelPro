# -*- coding: utf-8 -*-
"""
fix_bim_ifc4_async.py
رفع کامل مشکل کلیک نشدن دکمه خروجی BIM (IFC4) + اجرای غیرمسدودکننده (Background Thread) با درصد پیشرفت زنده:
  ۱. رفع باگ جا افتادن exportIFC4 در خروجی window.App فایل app.js (علت باز نشدن پنجره Save)
  ۲. اجرای تولید فایل IFC4 در نخ پس‌زمینه (threading.Thread) با رهاسازی دوره‌ای GIL و نوشتن استریمی روی دیسک (بدون هنگ)
  ۳. نمایش درصد پیشرفت لحظه‌ای (0% تا 100%) هم در پنجره Log و هم روی نوار پیشرفت زنده داخل منوی ۱۰
  ۴. محافظ هوشمند مدل‌های عظیم (بیش از ۳۰۰۰ تیر در حالت کل ساختمان) جهت جلوگیری از کندی Revit/Tekla
"""

from __future__ import annotations

import py_compile
from pathlib import Path
from typing import List, Tuple

OLD_WF = '    def write_file(self, out_path: Path) -> None:\n        self.finalize_relations()\n        ts = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")\n        hdr = [\n            "ISO-10303-21;",\n            "HEADER;",\n            "FILE_DESCRIPTION((\'ViewDefinition [DesignTransferView_V1.0]\'),\'2;1\');",\n            f"FILE_NAME({_esc(out_path.name)},{_esc(ts)},({_esc(self.author)}),({_esc(self.organization)}),\'SteelConnPro BIM IFC4 Engine v2.0\',\'SteelConnPro v2.0\',\'\');",\n            "FILE_SCHEMA((\'IFC4\'));",\n            "ENDSEC;",\n            "DATA;",\n        ]\n        ftr = ["ENDSEC;", "END-ISO-10303-21;"]\n        out_path.parent.mkdir(parents=True, exist_ok=True)\n        with open(out_path, "w", encoding="utf-8", newline="\\n") as f:\n            f.write("\\n".join(hdr))\n            f.write("\\n")\n            f.write("\\n".join(self._lines))\n            f.write("\\n")\n            f.write("\\n".join(ftr))\n            f.write("\\n")'
NEW_WF = '    def write_file(self, out_path: Path, progress_cb: Optional[Callable[[int, str], None]] = None) -> None:\n        if progress_cb:\n            progress_cb(86, "ثبت روابط متریال و PropertySetهای BIM...")\n        self.finalize_relations()\n        ts = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")\n        hdr = [\n            "ISO-10303-21;",\n            "HEADER;",\n            "FILE_DESCRIPTION((\'ViewDefinition [DesignTransferView_V1.0]\'),\'2;1\');",\n            f"FILE_NAME({_esc(out_path.name)},{_esc(ts)},({_esc(self.author)}),({_esc(self.organization)}),\'SteelConnPro BIM IFC4 Engine v2.0\',\'SteelConnPro v2.0\',\'\');",\n            "FILE_SCHEMA((\'IFC4\'));",\n            "ENDSEC;",\n            "DATA;",\n        ]\n        ftr = ["ENDSEC;", "END-ISO-10303-21;"]\n        out_path.parent.mkdir(parents=True, exist_ok=True)\n        total_lines = max(1, len(self._lines))\n        chunk_sz = 20000\n        with open(out_path, "w", encoding="utf-8", newline="\\n", buffering=1024 * 1024) as f:\n            f.write("\\n".join(hdr))\n            f.write("\\n")\n            for idx in range(0, len(self._lines), chunk_sz):\n                f.write("\\n".join(self._lines[idx : idx + chunk_sz]))\n                f.write("\\n")\n                if progress_cb:\n                    frac = min(1.0, (idx + chunk_sz) / total_lines)\n                    progress_cb(88 + int(frac * 11), f"نوشتن فایل IFC4 روی دیسک ({min(total_lines, idx + chunk_sz):,}/{total_lines:,} موجودیت)...")\n                time.sleep(0.001)\n            f.write("\\n".join(ftr))\n            f.write("\\n")'
BACKEND_ASYNC_METHODS = '    def start_ifc4_export_dialog(self, opts_dict: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:\n        """شروع غیرمسدودکننده (پس\u200cزمینه) خروجی BIM استاندارد IFC4 بدون هنگ کردن رابط کاربری + درصد پیشرفت زنده."""\n        try:\n            if self.snapshot is None:\n                return _err("ابتدا در منوی ۱ مدل را استخراج یا Snapshot آفلاین بارگذاری کنید.")\n            cur_job = getattr(self, "_ifc4_job", None)\n            if cur_job and cur_job.get("running"):\n                return _err("یک عملیات خروجی BIM (IFC4) هم\u200cاکنون در حال اجرا است. لطفاً تا پایان صبر کنید.")\n\n            od = opts_dict or {}\n            st_filt = str(od.get("story_filter", "ALL") or "ALL").strip()\n            suf = "" if st_filt.upper() == "ALL" else f"_{st_filt}"\n            fpath = self._save_file_dialog(\n                f"{self.config.project_name}{suf}_BIM_IFC4.ifc",\n                ("IFC4 BIM Model (*.ifc)",),\n            )\n            if not fpath:\n                return _ok({"cancelled": True})\n            if not str(fpath).lower().endswith(".ifc"):\n                fpath = str(fpath) + ".ifc"\n\n            opts = IFC4ExportOptions(\n                include_frame=bool(od.get("include_frame", True)),\n                include_grid=bool(od.get("include_grid", True)),\n                include_rigid_connections=bool(od.get("include_rigid_connections", True)),\n                include_simple_connections=bool(od.get("include_simple_connections", True)),\n                include_panel_zone=bool(od.get("include_panel_zone", True)),\n                include_bolts=bool(od.get("include_bolts", True)),\n                include_staircase=bool(od.get("include_staircase", True)),\n                story_filter=st_filt,\n            )\n\n            import threading\n            job_state: Dict[str, Any] = {\n                "running": True,\n                "done": False,\n                "pct": 1,\n                "msg": "شروع تولید فایل سه\u200cبعدی IFC4...",\n                "path": str(fpath),\n                "error": None,\n                "stats": None,\n            }\n            self._ifc4_job = job_state\n\n            def _on_prog(pct: int, msg: str) -> None:\n                job_state["pct"] = int(pct)\n                job_state["msg"] = str(msg)\n\n            def _worker() -> None:\n                try:\n                    st = export_model_to_ifc4(\n                        output_path=fpath,\n                        project_name=self.config.project_name,\n                        snap=self.snapshot,\n                        typ_summary=self.typ_summary,\n                        simple_summary=self.simple_summary,\n                        simple_bolted_summary=self.simple_bolted_summary,\n                        pz_results=self.pz_results or None,\n                        stair_package=self.stair_package,\n                        options=opts,\n                        progress_cb=_on_prog,\n                    )\n                    job_state["stats"] = st.to_dict()\n                    job_state["pct"] = 100\n                    job_state["msg"] = f"مدل IFC4 آماده شد ({st.file_size_kb:.1f} KB)"\n                except Exception as exc:\n                    self.log.error(f"خطا در تولید مدل IFC4: {exc}")\n                    self.log.debug(traceback.format_exc())\n                    job_state["error"] = str(exc)\n                finally:\n                    job_state["running"] = False\n                    job_state["done"] = True\n\n            th = threading.Thread(target=_worker, name="IFC4ExporterWorker", daemon=True)\n            th.start()\n            return _ok({"started": True, "path": str(fpath)})\n        except Exception as exc:\n            self.log.error(f"خطا در شروع خروجی IFC4: {exc}")\n            self.log.debug(traceback.format_exc())\n            return _err(exc)\n\n    def poll_ifc4_export(self) -> Dict[str, Any]:\n        """گزارش درصد پیشرفت لحظه\u200cای خروجی BIM (IFC4) در حال اجرا."""\n        j = getattr(self, "_ifc4_job", None)\n        if not j:\n            return _ok({"running": False, "done": False, "pct": 0, "msg": "", "error": None, "stats": None})\n        return _ok({\n            "running": bool(j.get("running", False)),\n            "done": bool(j.get("done", False)),\n            "pct": int(j.get("pct", 0)),\n            "msg": str(j.get("msg", "")),\n            "error": j.get("error"),\n            "stats": j.get("stats"),\n        })\n\n'
OLD_JS_EXPORT_IFC4 = "  async function exportIFC4() {\n    const opts = {\n      story_filter: $('ifcStoryFilter') ? $('ifcStoryFilter').value : 'ALL',\n      include_frame: true,\n      include_grid: $('ifcGrid') ? $('ifcGrid').checked : true,\n      include_rigid_connections: $('ifcRigid') ? $('ifcRigid').checked : true,\n      include_simple_connections: $('ifcSimple') ? $('ifcSimple').checked : true,\n      include_panel_zone: $('ifcPz') ? $('ifcPz').checked : true,\n      include_bolts: $('ifcBolts') ? $('ifcBolts').checked : true,\n      include_staircase: $('ifcStair') ? $('ifcStair').checked : true,\n    };\n    const d = await callApi('export_ifc4_dialog', [opts], 'در حال ساخت مدل سه\u200cبعدی BIM استاندارد IFC4 با متریال و اتصالات (Tekla / Revit)...');\n    if (d && !d.cancelled && d.path) {\n      toast(`مدل سه\u200cبعدی IFC4 ذخیره شد (${d.file_size_kb} KB | ستون:${d.columns}، تیر:${d.beams}، ورق:${d.plates}، پیچ:${d.bolts}): ${d.path}`);\n    }\n  }"
NEW_JS_EXPORT_IFC4 = "  let _ifc4PollTimer = null;\n\n  async function exportIFC4() {\n    if (!window.pywebview || !window.pywebview.api) {\n      toast('ارتباط با هسته پایتون برقرار نیست.', 'err');\n      return;\n    }\n    if (_ifc4PollTimer) {\n      toast('خروجی BIM (IFC4) هم\u200cاکنون در حال اجرا است...', 'warn');\n      return;\n    }\n    const opts = {\n      story_filter: $('ifcStoryFilter') ? $('ifcStoryFilter').value : 'ALL',\n      include_frame: true,\n      include_grid: $('ifcGrid') ? $('ifcGrid').checked : true,\n      include_rigid_connections: $('ifcRigid') ? $('ifcRigid').checked : true,\n      include_simple_connections: $('ifcSimple') ? $('ifcSimple').checked : true,\n      include_panel_zone: $('ifcPz') ? $('ifcPz').checked : true,\n      include_bolts: $('ifcBolts') ? $('ifcBolts').checked : true,\n      include_staircase: $('ifcStair') ? $('ifcStair').checked : true,\n    };\n\n    const startRes = await callApi('start_ifc4_export_dialog', [opts], 'انتخاب مسیر ذخیره فایل BIM (IFC4)...');\n    if (!startRes || startRes.cancelled || !startRes.started) return;\n\n    // باز کردن خودکار پنل لاگ پایین صفحه برای مشاهده لحظه\u200cای درصدها\n    const dock = $('logDock');\n    if (dock && dock.classList.contains('collapsed')) dock.classList.remove('collapsed');\n\n    const wrap = $('ifcProgressWrap');\n    const bar = $('ifcProgressBar');\n    const txt = $('ifcProgressText');\n    const pctEl = $('ifcProgressPct');\n    if (wrap) wrap.style.display = 'block';\n    if (bar) bar.style.width = '2%';\n    if (pctEl) pctEl.textContent = '2%';\n    if (txt) txt.textContent = 'شروع تولید مدل سه\u200cبعدی IFC4...';\n    setBusy(true, 'خروجی BIM (IFC4): 2% — در حال ساخت مدل...');\n\n    _ifc4PollTimer = setInterval(async () => {\n      try {\n        await pollLogs();\n        const r = await window.pywebview.api.poll_ifc4_export();\n        if (!r || !r.ok || !r.data) return;\n        const j = r.data;\n        const p = Math.max(0, Math.min(100, Number(j.pct || 0)));\n        if (bar) bar.style.width = p + '%';\n        if (pctEl) pctEl.textContent = p + '%';\n        if (txt && j.msg) txt.textContent = j.msg;\n        setBusy(true, `خروجی BIM (IFC4): ${p}% — ${j.msg || 'در حال پردازش...'}`);\n\n        if (j.done || !j.running) {\n          clearInterval(_ifc4PollTimer);\n          _ifc4PollTimer = null;\n          setBusy(false, 'آماده به کار');\n          await pollLogs();\n          if (j.error) {\n            toast('خطا در تولید مدل IFC4: ' + j.error, 'err');\n            if (txt) txt.textContent = 'خطا: ' + j.error;\n          } else if (j.stats) {\n            const d = j.stats;\n            if (bar) bar.style.width = '100%';\n            if (pctEl) pctEl.textContent = '100%';\n            if (txt) txt.textContent = `✔ تکمیل شد (${d.file_size_kb} KB در ${d.elapsed_sec}s) — ستون:${d.columns}، تیر:${d.beams}، ورق:${d.plates}، پیچ:${d.bolts}`;\n            toast(`مدل سه\u200cبعدی IFC4 ذخیره شد (${d.file_size_kb} KB در ${d.elapsed_sec}s): ${d.path}`);\n          }\n        }\n      } catch (e) {\n        clearInterval(_ifc4PollTimer);\n        _ifc4PollTimer = null;\n        setBusy(false, 'آماده به کار');\n        toast('خطای ارتباطی حین خروجی IFC4: ' + e, 'err');\n      }\n    }, 320);\n  }"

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
    bak = p.with_suffix(p.suffix + ".asyncfix.bak")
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


def _patch_ifc4_exporter(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    if "Callable," not in text:
        text = text.replace(
            "from typing import Any, Dict, List, Optional, Sequence, Tuple",
            "from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple",
            1,
        )
        notes.append("imported Callable")

    if "buffering=1024 * 1024" not in text and OLD_WF in text:
        text = text.replace(OLD_WF, NEW_WF, 1)
        notes.append("upgraded write_file to chunked streaming with progress_cb")

    old_sig = (
        "    stair_package: Optional[Any] = None,\n"
        "    options: Optional[IFC4ExportOptions] = None,\n"
        ") -> IFC4ExportStats:"
    )
    new_sig = (
        "    stair_package: Optional[Any] = None,\n"
        "    options: Optional[IFC4ExportOptions] = None,\n"
        "    progress_cb: Optional[Callable[[int, str], None]] = None,\n"
        ") -> IFC4ExportStats:"
    )
    if new_sig not in text and old_sig in text:
        text = text.replace(old_sig, new_sig, 1)
        notes.append("added progress_cb parameter")

    old_start = (
        '    with debug_step(f"تولید مدل سه‌بعدی BIM استاندارد IFC4: {out_p.name}", "IFC4Exporter"):\n'
        '        b = _IFC4StepBuilder(project_name, opts.author, opts.organization)'
    )
    new_start = (
        "    _last_logged_pct = [-10]\n\n"
        "    def _report(pct: int, msg: str, force_log: bool = False) -> None:\n"
        "        pct_c = max(0, min(100, int(pct)))\n"
        "        if progress_cb is not None:\n"
        "            try:\n"
        "                progress_cb(pct_c, msg)\n"
        "            except Exception:\n"
        "                pass\n"
        "        if force_log or pct_c >= _last_logged_pct[0] + 10 or pct_c in (0, 100):\n"
        "            _last_logged_pct[0] = pct_c\n"
        '            log.info(f"[IFC4 {pct_c:3d}%] {msg}")\n\n'
        '    with debug_step(f"تولید مدل سه‌بعدی BIM استاندارد IFC4: {out_p.name}", "IFC4Exporter"):\n'
        '        _report(2, f"آماده‌سازی ساختار BIM و پالت متریال‌ها ({out_p.name})...", force_log=True)\n'
        '        b = _IFC4StepBuilder(project_name, opts.author, opts.organization)'
    )
    if "def _report(pct: int" not in text and old_start in text:
        text = text.replace(old_start, new_start, 1)
        notes.append("added _report() percentage logger")

    old_col_loop = (
        "        # ۴) صدور کل ستون‌ها (IfcColumn)\n"
        "        if opts.include_frame:\n"
        "            for col in snap.columns.values():"
    )
    new_col_loop = (
        "        # محافظ هوشمند مدل‌های عظیم: جلوگیری از تولید بیش از ۱۵۰ هزار پیچ تکراری در حالت کل ساختمان\n"
        "        eff_bolts_rigid = bool(opts.include_bolts)\n"
        "        eff_bolts_simple = bool(opts.include_bolts)\n"
        '        if opts.include_bolts and sel_story.upper() == "ALL" and len(snap.beams) > 3000:\n'
        "            eff_bolts_simple = False\n"
        "            log.warning(\n"
        '                f"مدل بسیار بزرگ ({len(snap.beams):,} تیر در حالت کل ساختمان): برای جلوگیری از هنگ در Revit/Tekla، "\n'
        '                f"پیچ‌های تکراری تیرهای فرعی در حالت کل ساختمان حذف شدند (در حالت تک‌طبقه ۱۰۰٪ پیچ‌ها صادر می‌شوند)."\n'
        "            )\n\n"
        '        _report(12, f"صدور {len(snap.columns):,} ستون، {len(snap.beams):,} تیر و {len(snap.braces):,} مهاربند...", force_log=True)\n\n'
        "        # ۴) صدور کل ستون‌ها (IfcColumn)\n"
        "        if opts.include_frame:\n"
        "            col_list = list(snap.columns.values())\n"
        "            n_cols_tot = max(1, len(col_list))\n"
        "            for idx_c, col in enumerate(col_list):\n"
        "                if idx_c % 250 == 0:\n"
        '                    _report(12 + int(16 * idx_c / n_cols_tot), f"در حال صدور ستون‌ها ({idx_c:,}/{n_cols_tot:,})...")\n'
        "                    time.sleep(0.001)"
    )
    if "eff_bolts_simple = False" not in text and old_col_loop in text:
        text = text.replace(old_col_loop, new_col_loop, 1)
        notes.append("added mega-model bolt guard + column progress & GIL yield")

    old_bm_loop = (
        "            # ۵) صدور کل تیرها (IfcBeam) + اتصالات صلب و مفصلی\n"
        "            for bm in snap.beams.values():"
    )
    new_bm_loop = (
        '            _report(28, f"ستون‌ها کامل شد ({stats.columns:,}). شروع صدور تیرها و اتصالات...", force_log=True)\n'
        "            # ۵) صدور کل تیرها (IfcBeam) + اتصالات صلب و مفصلی\n"
        "            bm_list = list(snap.beams.values())\n"
        "            n_bms_tot = max(1, len(bm_list))\n"
        "            for idx_b, bm in enumerate(bm_list):\n"
        "                if idx_b % 350 == 0:\n"
        '                    _report(28 + int(46 * idx_b / n_bms_tot), f"صدور تیرها و اتصالات ({idx_b:,}/{n_bms_tot:,} | ورق={stats.plates:,})...")\n'
        "                    time.sleep(0.001)"
    )
    if "n_bms_tot = max(1, len(bm_list))" not in text and old_bm_loop in text:
        text = text.replace(old_bm_loop, new_bm_loop, 1)
        notes.append("added beams progress & GIL yield")

    text = text.replace(
        "_add_rigid_conn_3d(b, bm, rigid_res, e_idx, storey_pls[st], z_st, opts.include_bolts, stats)",
        "_add_rigid_conn_3d(b, bm, rigid_res, e_idx, storey_pls[st], z_st, eff_bolts_rigid, stats)",
    )
    text = text.replace(
        "_add_simple_conn_3d(b, bm, sgrp, etag, storey_pls[st], z_st, opts.include_bolts, stats)",
        "_add_simple_conn_3d(b, bm, sgrp, etag, storey_pls[st], z_st, eff_bolts_simple, stats)",
    )

    old_br = (
        "            # ۶) صدور کل مهاربندها (IfcMember — BRACE)\n"
        "            for br in snap.braces.values():"
    )
    new_br = (
        '            _report(75, f"تیرها و اتصالات کامل شد ({stats.beams:,} تیر، {stats.plates:,} ورق). صدور مهاربندها...", force_log=True)\n'
        "            # ۶) صدور کل مهاربندها (IfcMember — BRACE)\n"
        "            for br in snap.braces.values():"
    )
    if "صدور مهاربندها..." not in text and old_br in text:
        text = text.replace(old_br, new_br, 1)

    old_pz = "        # ۷) ورق‌های پیوستگی / دیافراگم چشمه اتصال (Panel Zone)"
    new_pz = (
        '        _report(80, "صدور ورق‌های چشمه اتصال (Panel Zone) و راهپله...", force_log=True)\n'
        "        # ۷) ورق‌های پیوستگی / دیافراگم چشمه اتصال (Panel Zone)"
    )
    if "صدور ورق‌های چشمه اتصال (Panel Zone) و راهپله" not in text and old_pz in text:
        text = text.replace(old_pz, new_pz, 1)

    old_write = "        b.write_file(out_p)"
    new_write = (
        "        b.write_file(out_p, progress_cb=_report)\n"
        '        _report(100, f"تکمیل شد! {out_p.name} ({out_p.stat().st_size/1024.0:.1f} KB)", force_log=True)'
    )
    if "b.write_file(out_p, progress_cb=_report)" not in text and old_write in text:
        text = text.replace(old_write, new_write, 1)
        notes.append("wired streaming write progress & 100% log")

    return text, notes


def _patch_backend_api(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if "def start_ifc4_export_dialog(" not in text:
        anchor = "    def export_ifc4_dialog("
        if anchor in text:
            text = text.replace(anchor, BACKEND_ASYNC_METHODS + anchor, 1)
            notes.append("added non-blocking start_ifc4_export_dialog() & poll_ifc4_export()")
    return text, notes


def _patch_html(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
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
            notes.append("added live percentage progress bar inside BIM IFC4 card")
    return text, notes


def _patch_app_js(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    if "exportDXFPackage, exportIFC4," not in text:
        old_ret = "exportExcel, exportWord, exportDXFPackage,"
        new_ret = "exportExcel, exportWord, exportDXFPackage, exportIFC4,"
        if old_ret in text:
            text = text.replace(old_ret, new_ret, 1)
            notes.append("FIXED window.App export: added exportIFC4 (root cause of button doing nothing!)")

    if "start_ifc4_export_dialog" not in text and OLD_JS_EXPORT_IFC4 in text:
        text = text.replace(OLD_JS_EXPORT_IFC4, NEW_JS_EXPORT_IFC4, 1)
        notes.append("upgraded exportIFC4() to non-blocking background worker + live % progress bar & log")

    return text, notes


def main() -> None:
    print("=" * 88)
    print("رفع باگ دکمه خروجی BIM (IFC4) + اجرای پس‌زمینه ضد-هنگ + درصد پیشرفت زنده در لاگ و UI")
    print("=" * 88)
    _patch("bim/ifc4_exporter.py", _patch_ifc4_exporter, check_python=True)
    _patch("ui_web/backend_api.py", _patch_backend_api, check_python=True)
    _patch("ui_web/assets/index.html", _patch_html, check_python=False)
    _patch("ui_web/assets/app.js", _patch_app_js, check_python=False)
    print("=" * 88)
    print("✔ اصلاحات کامل شد! 'python main.py' را اجرا کنید و در منوی ۱۰ روی خروجی BIM کلیک کنید.")


if __name__ == "__main__":
    main()
