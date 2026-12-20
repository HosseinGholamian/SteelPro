# -*- coding: utf-8 -*-
"""
apply_tekla_phase2_ui_patch.py
پچ خودکار و ایمن برای اعمال کامل تغییرات UI و Backend فاز ۲ بومی Tekla Structures:
  1. ui_web/backend_api.py (ثبت حالت فعال جوشی/پیچی + ارسال preferred_simple_mode)
  2. ui_web/assets/index.html (تجمیع دکمه‌های Tekla در فقط ۱ دکمه تمیز)
  3. ui_web/assets/app.js (نسخه تک‌دکمه sendToTeklaLive با آمار دقیق Cope/نبشی/ورق/پیچ/جوش)
"""

from __future__ import annotations

import py_compile
import re
from pathlib import Path
from typing import List, Tuple

NEW_START_METHOD = '    def start_send_to_tekla_live(self, opts_dict: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:\n        """ارسال بومی و غیرمسدودکننده اسکلت و اتصالات مفصلی مستقیم به پنجره باز Tekla Structures."""\n        try:\n            if self.snapshot is None:\n                return _err("ابتدا در منوی ۱ مدل را استخراج یا Snapshot آفلاین بارگذاری کنید.")\n            from tekla_link import TeklaTransferOptions\n            od = opts_dict or {}\n            opts = TeklaTransferOptions(\n                story_filter=str(od.get("story_filter", "ALL") or "ALL").strip(),\n                include_grid=bool(od.get("include_grid", True)),\n                include_columns=True,\n                include_beams=True,\n                include_braces=True,\n                include_roof_caps=True,\n                include_simple_connections=bool(od.get("include_simple_connections", True)),\n                align_tos=True,\n            )\n            res = self._tekla_bridge.start_send_frame(\n                snap=self.snapshot,\n                project_name=self.config.project_name,\n                typ_summary=self.typ_summary,\n                simple_summary=self.simple_summary,\n                simple_bolted_summary=self.simple_bolted_summary,\n                stiffener_results=self.stiffener_results or None,\n                options=opts,\n                preferred_simple_mode=getattr(self, "_active_simple_mode", "AUTO"),\n            )\n            return _ok(res) if res.get("ok") else _err(res.get("error") or "خطا در شروع ارسال به Tekla")\n        except Exception as exc:\n            return _err(exc)\n\n'
CLEAN_SEND_TO_TEKLA_JS = "  let _teklaPollTimer = null;\n  async function sendToTeklaLive() {\n    if (!window.pywebview || !window.pywebview.api) return;\n    if (_teklaPollTimer) { toast('ارسال به Tekla هم\u200cاکنون در حال اجرا است...', 'warn'); return; }\n    const opts = {\n      story_filter: $('ifcStoryFilter') ? $('ifcStoryFilter').value : 'ALL',\n      include_grid: $('ifcGrid') ? $('ifcGrid').checked : true,\n      include_simple_connections: $('ifcSimple') ? $('ifcSimple').checked : true,\n    };\n    const startRes = await callApi('start_send_to_tekla_live', [opts], 'آماده\u200cسازی اسکلت و اتصالات بومی جهت ارسال به Tekla...');\n    if (!startRes || !startRes.started) return;\n\n    const wrap = $('ifcProgressWrap'), bar = $('ifcProgressBar'), txt = $('ifcProgressText'), pctEl = $('ifcProgressPct');\n    if (wrap) wrap.style.display = 'block';\n    if (bar) bar.style.width = '3%';\n    if (pctEl) pctEl.textContent = '3%';\n    if (txt) {\n      const cnts = startRes.counts || {};\n      txt.textContent = `شروع ارسال به Tekla (ستون:${cnts.columns || 0}، تیر:${cnts.beams || 0}، اتصال مفصلی:${cnts.simple_connections || 0})...`;\n    }\n    setBusy(true, 'در حال ارسال بومی به Tekla Structures...');\n\n    _teklaPollTimer = setInterval(async () => {\n      try {\n        await pollLogs();\n        const r = await window.pywebview.api.poll_tekla_live_job();\n        if (!r || !r.ok || !r.data) return;\n        const j = r.data;\n        const p = Math.max(0, Math.min(100, Number(j.pct || 0)));\n        if (bar) bar.style.width = p + '%';\n        if (pctEl) pctEl.textContent = p + '%';\n        if (txt && j.msg) txt.textContent = j.msg;\n        setBusy(true, `Tekla Open API: ${p}% — ${j.msg || ''}`);\n        if (j.done || !j.running) {\n          clearInterval(_teklaPollTimer); _teklaPollTimer = null;\n          setBusy(false, 'آماده به کار'); await pollLogs();\n          if (j.error) { toast('خطای Tekla: ' + j.error, 'err'); }\n          else if (j.stats) {\n            const s = j.stats;\n            const sc = s.simple_connections || {};\n            if (bar) bar.style.width = '100%'; if (pctEl) pctEl.textContent = '100%';\n            toast(`✔ مدل بومی در Tekla ${s.tekla_version} به\u200cروز شد (${s.elapsed_sec}s | اتصالات مفصلی:${sc.built_ends || 0}، Cope:${sc.cope_cuts || 0}، نبشی:${sc.angles || 0}، ورق:${sc.plates || 0}، پیچ:${sc.bolt_groups || 0}، جوش:${sc.welds || 0})`);\n          }\n        }\n      } catch (e) {\n        clearInterval(_teklaPollTimer); _teklaPollTimer = null; setBusy(false, 'آماده به کار');\n        toast('خطای ارتباطی Tekla: ' + e, 'err');\n      }\n    }, 320);\n  }"
SINGLE_TEKLA_BTN_LINE = '            <button class="btn btn-success" onclick="App.sendToTeklaLive()">⚡ ارسال بومی به Tekla Structures</button>'

def _read_lf(p: Path) -> str:
    return p.read_bytes().decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")


def _write_lf(p: Path, text: str) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def _patch_file(rel_path: str, transform_fn, check_python: bool = False) -> None:
    p = Path(rel_path)
    if not p.exists():
        raise FileNotFoundError(f"فایل یافت نشد: {rel_path}")
    orig = _read_lf(p)
    upd, notes = transform_fn(orig)
    if upd == orig:
        print(f"[OK  ] {rel_path}: همه تغییرات قبلاً اعمال شده است.")
        return
    bak = p.with_suffix(p.suffix + ".tekla_p2.bak")
    if not bak.exists():
        bak.write_bytes(p.read_bytes())
    _write_lf(p, upd)
    if check_python:
        try:
            py_compile.compile(str(p), doraise=True)
        except Exception as exc:
            _write_lf(p, orig)
            raise RuntimeError(f"خطای سینتکس در {rel_path} (فایل به حالت قبل برگردانده شد): {exc}") from exc
    print(f"[DONE] {rel_path}: {', '.join(notes)}")


def _patch_backend_api(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    # 1) مقداردهی self._active_simple_mode و self._tekla_bridge در __init__
    if 'self._active_simple_mode: str = "AUTO"' not in text:
        anchor_init = '\n        self.active_stair_id: str = "STAIR-1"\n'
        if anchor_init in text:
            inject = (
                anchor_init
                + '        self._active_simple_mode: str = "AUTO"\n'
                + '        from tekla_link import TeklaLiveBridgeController\n'
                + '        self._tekla_bridge = TeklaLiveBridgeController()\n'
            )
            text = text.replace(anchor_init, inject, 1)
            notes.append("initialized _active_simple_mode & _tekla_bridge in __init__")

    # ریست self._active_simple_mode در _set_loaded_snapshot (با قید دقیق شروع خط با ۸ فاصله)
    if '\n        self._active_simple_mode = "AUTO"\n' not in text:
        anchor_reset = '\n        self.simple_bolted_summary = None\n'
        if anchor_reset in text:
            text = text.replace(anchor_reset, anchor_reset + '        self._active_simple_mode = "AUTO"\n', 1)
            notes.append("reset _active_simple_mode on snapshot load")

    # 2) ثبت حالت فعال پس از طراحی مفصلی جوشی
    if 'self._active_simple_mode = "WELDED"' not in text:
        old_w = "\n            self.simple_summary = summary\n"
        if old_w in text:
            text = text.replace(old_w, old_w + '            self._active_simple_mode = "WELDED"\n', 1)
            notes.append("set _active_simple_mode='WELDED'")

    # ثبت حالت فعال پس از طراحی مفصلی پیچی
    if 'self._active_simple_mode = "BOLTED"' not in text:
        old_b = "\n            self.simple_bolted_summary = summary\n"
        if old_b in text:
            text = text.replace(old_b, old_b + '            self._active_simple_mode = "BOLTED"\n', 1)
            notes.append("set _active_simple_mode='BOLTED'")

    # 3) به‌روزرسانی start_send_to_tekla_live (پاس دادن include_simple_connections و preferred_simple_mode)
    pat_start = re.compile(
        r"    def start_send_to_tekla_live\(self.*?(?=    def (?:start_apply_tekla_simple_only|poll_tekla_live_job)\()",
        re.S,
    )
    m = pat_start.search(text)
    if m and 'preferred_simple_mode=getattr(self, "_active_simple_mode", "AUTO")' not in m.group(0):
        text = text[: m.start()] + NEW_START_METHOD + text[m.end() :]
        notes.append("updated start_send_to_tekla_live with include_simple_connections & preferred_simple_mode")

    return text, notes


def _patch_html(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    lines = text.splitlines()
    cleaned_lines: List[str] = []
    removed_cnt = 0
    for ln in lines:
        if ("App.sendToTeklaLive" in ln or "App.pingTeklaLive" in ln) and "<button" in ln:
            removed_cnt += 1
            continue
        cleaned_lines.append(ln)

    out_lines: List[str] = []
    inserted = False
    for ln in cleaned_lines:
        out_lines.append(ln)
        if not inserted and "App.runBimClashCheck()" in ln:
            out_lines.append(SINGLE_TEKLA_BTN_LINE)
            inserted = True

    if not inserted:
        raise RuntimeError("دکمه App.runBimClashCheck() در ui_web/assets/index.html پیدا نشد.")

    new_text = "\n".join(out_lines) + ("\n" if text.endswith("\n") else "")
    if new_text != text:
        notes.append(f"consolidated Tekla buttons ({removed_cnt} old -> 1 clean button)")
    return new_text, notes


def _patch_app_js(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    pat_fn = re.compile(
        r"  let _teklaPollTimer = null;\n  async function sendToTeklaLive\([^\)]*\) \{.*?\n  \}(?=\n\n  function _populateIfcStories)",
        re.S,
    )
    m = pat_fn.search(text)
    if m:
        if m.group(0) != CLEAN_SEND_TO_TEKLA_JS:
            text = text[: m.start()] + CLEAN_SEND_TO_TEKLA_JS + text[m.end() :]
            notes.append("updated sendToTeklaLive to clean 1-button native stats version")
    else:
        anchor = "  function _populateIfcStories(stories) {"
        if anchor in text and "async function sendToTeklaLive(" not in text:
            text = text.replace(anchor, CLEAN_SEND_TO_TEKLA_JS + "\n\n" + anchor, 1)
            notes.append("inserted sendToTeklaLive")
        else:
            raise RuntimeError("الگوی تابع sendToTeklaLive در ui_web/assets/app.js یافت نشد.")

    if "sendToTeklaLive" not in "\n".join(text.splitlines()[-5:]):
        old_ret = "exportIFC4,runBimClashCheck"
        if old_ret in text:
            text = text.replace(old_ret, "exportIFC4, runBimClashCheck, pingTeklaLive, sendToTeklaLive", 1)
            notes.append("exported sendToTeklaLive on window.App")

    return text, notes


def main() -> None:
    print("=" * 84)
    print("اعمال پچ UI و Backend فاز ۲ بومی Tekla Structures (تک‌دکمه + جوشی/پیچی دقیق)")
    print("=" * 84)

    req_tekla = [
        "tekla_link/__init__.py",
        "tekla_link/runtime_loader.py",
        "tekla_link/profile_mapper.py",
        "tekla_link/payload_builder.py",
        "tekla_link/worker.py",
        "tekla_link/conn_simple_native.py",
    ]
    missing = [f for f in req_tekla if not Path(f).exists()]
    if missing:
        print("⚠ هشدار: این فایل‌ها هنوز داخل پوشه tekla_link/ نیستند (حتماً کپی‌شان کن):")
        for f in missing:
            print(f"   - {f}")

    _patch_file("ui_web/backend_api.py", _patch_backend_api, check_python=True)
    _patch_file("ui_web/assets/index.html", _patch_html, check_python=False)
    _patch_file("ui_web/assets/app.js", _patch_app_js, check_python=False)
    print("=" * 84)
    print("✔ تمام تغییرات با موفقیت اعمال شد! حالا 'python main.py' را اجرا کنید.")


if __name__ == "__main__":
    main()
