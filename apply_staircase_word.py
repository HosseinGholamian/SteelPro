# -*- coding: utf-8 -*-
"""
apply_staircase_word.py  (گام ۳)
اتصال کامل ماژول دفترچه محاسبات تشریحی راهپله (reports/staircase_word.py) به SteelConnPro v2.0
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

    bak = p.with_suffix(p.suffix + ".st3w.bak")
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


def _patch_word_exporter(text: str):
    notes = []
    if "stair_package:" not in text:
        old_sig = "    params: Optional[DesignParameters] = None,"
        new_sig = (
            "    params: Optional[DesignParameters] = None,\n"
            "    stair_package: Any = None,"
        )
        if old_sig in text:
            text = text.replace(old_sig, new_sig, 1)
            notes.append("added stair_package parameter")

        if "from typing import " in text and "Any" not in text.split("from typing import ")[1].split("\n")[0]:
            text = text.replace("from typing import ", "from typing import Any, ", 1)

        old_save = "        doc.save(out_path)"
        new_save = (
            "        # فصل ۷: طراحی تشریحی راهپله فولادی و اتصالات اجرایی (در صورت اجرا در منوی ۹)\n"
            "        if stair_package is not None:\n"
            "            from reports.staircase_word import add_staircase_chapter\n"
            "            add_staircase_chapter(b, stair_package, chapter_num=7, start_on_new_page=True)\n\n"
            "        doc.save(out_path)"
        )
        if old_save in text:
            text = text.replace(old_save, new_save, 1)
            notes.append("hooked Chapter 7 (Staircase) into master CalcBook")
    return text, notes


def _patch_backend(text: str):
    notes = []
    if "export_staircase_word_docx" not in text:
        text = text.replace(
            "from reports.word_exporter import export_calculation_book_docx",
            "from reports.word_exporter import export_calculation_book_docx\n"
            "from reports.staircase_word import export_staircase_word_docx",
            1,
        )
        notes.append("imported export_staircase_word_docx")

    if "stair_package=self.stair_package," not in text:
        old_call = "                params=self.config.design,"
        new_call = (
            "                params=self.config.design,\n"
            "                stair_package=self.stair_package,"
        )
        if old_call in text:
            text = text.replace(old_call, new_call, 1)
            notes.append("passed stair_package into master export_word_dialog")

    if "def export_staircase_word_dialog(" not in text:
        old_d = "    def export_word_dialog(self, embed_schematics: bool = True) -> Dict[str, Any]:"
        new_m = (
            "    def export_staircase_word_dialog(self) -> Dict[str, Any]:\n"
            "        try:\n"
            "            if self.stair_package is None:\n"
            '                return _err("ابتدا در منوی ۹ دکمه «✔ تأیید ابعاد و اجرای طراحی کامل» را بزنید.")\n'
            '            fpath = self._save_file_dialog(f"{self.config.project_name}_Staircase_CalcBook.docx", ("Word Document (*.docx)",))\n'
            "            if not fpath:\n"
            '                return _ok({"cancelled": True})\n'
            "            out = export_staircase_word_docx(\n"
            "                self.stair_package,\n"
            "                fpath,\n"
            "                project_name=self.config.project_name,\n"
            "            )\n"
            '            return _ok({"path": str(out)})\n'
            "        except Exception as exc:\n"
            '            self.log.error(f"خطا در تولید Word راهپله: {exc}")\n'
            "            return _err(exc)\n\n"
            + old_d
        )
        if old_d in text:
            text = text.replace(old_d, new_m, 1)
            notes.append("added export_staircase_word_dialog API method")

    old_chk = "if not any([self.typ_summary, self.pz_results, self.scwb_results]):"
    new_chk = "if not any([self.typ_summary, self.pz_results, self.scwb_results, self.stair_package]):"
    if old_chk in text:
        text = text.replace(old_chk, new_chk, 1)
    return text, notes


def _patch_html(text: str):
    notes = []
    if "StairUI.exportWord()" not in text:
        old_btn = '<button class="btn btn-success" onclick="StairUI.confirmAndRunFullDesign()">✔ تأیید ابعاد و اجرای طراحی کامل</button>'
        new_btn = (
            old_btn + "\n"
            '            <button class="btn btn-warn" onclick="StairUI.exportWord()">📄 خروجی Word راهپله (MathCAD)</button>'
        )
        if old_btn in text:
            text = text.replace(old_btn, new_btn, 1)
            notes.append("added dedicated Staircase Word export button in Menu 9")
    return text, notes


def _patch_stair_js(text: str):
    notes = []
    if "async function exportWord()" not in text:
        old_ret = "  return {"
        new_fn = (
            "  async function exportWord() {\n"
            "    if (!st.pkg) {\n"
            "      await confirmAndRunFullDesign();\n"
            "      if (!st.pkg) return;\n"
            "    }\n"
            "    const d = await _api('export_staircase_word_dialog', [], 'در حال تولید دفترچه محاسبات Word راهپله (OMML + نمودارها)...');\n"
            "    if (d && !d.cancelled) _toast(`دفترچه محاسبات راهپله ذخیره شد: ${d.path}`);\n"
            "  }\n\n"
            + old_ret
        )
        if old_ret in text:
            text = text.replace(old_ret, new_fn, 1)
            text = text.replace(
                "confirmAndRunFullDesign, selectConnView,",
                "confirmAndRunFullDesign, exportWord, selectConnView,",
                1,
            )
            notes.append("added & exported StairUI.exportWord()")
    return text, notes


def main() -> None:
    print("=" * 76)
    print("گام ۳: اتصال دفترچه محاسبات تشریحی Word راهپله (OMML + نمودارهای Matplotlib)")
    print("=" * 76)
    patch_file("reports/word_exporter.py", _patch_word_exporter, check_python=True)
    patch_file("ui_web/backend_api.py", _patch_backend, check_python=True)
    patch_file("ui_web/assets/index.html", _patch_html, check_python=False)
    patch_file("ui_web/assets/stair_ui.js", _patch_stair_js, check_python=False)
    print("=" * 76)
    print("تمام! حالا 'python main.py' را اجرا کرده و در منوی ۹ دکمه «📄 خروجی Word راهپله (MathCAD)» را بزنید.")


if __name__ == "__main__":
    main()