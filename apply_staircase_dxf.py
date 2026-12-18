# -*- coding: utf-8 -*-
"""
apply_staircase_dxf.py  (گام ۴)
اتصال کامل ماژول تولید نقشه‌های اجرایی AutoCAD DXF راهپله (reports/dxf/sheet_staircase.py — شیت‌های S-08A & S-08B):
  ۱. reports/dxf/exporter.py : افزودن گزینه include_staircase و خروجی 05_Staircase_Details_S08.dxf به پکیج جامع DXF
  ۲. ui_web/backend_api.py   : افزودن متد export_staircase_dxf_dialog (منوی ۹) و ارسال stair_package به پکیج جامع DXF
  ۳. ui_web/assets/index.html: افزودن دکمه «📐 خروجی AutoCAD راهپله (DXF)» در منوی ۹ و تیک شیت S-08 در منوی ۱۰
  ۴. ui_web/assets/stair_ui.js: افزودن تمیز متد exportDxf() در انتهای IIFE (با rfind دقیق!)
  ۵. ui_web/assets/app.js    : ارسال گزینه include_staircase در exportDXFPackage()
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

    bak = p.with_suffix(p.suffix + ".st4dxf.bak")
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


def _patch_exporter(text: str):
    notes = []
    if "build_staircase_dxf_sheets" not in text:
        text = text.replace(
            "from reports.dxf.sheet_beam_bracing import build_beam_bracing_detail_sheet",
            "from reports.dxf.sheet_beam_bracing import build_beam_bracing_detail_sheet\n"
            "from reports.dxf.sheet_staircase import build_staircase_dxf_sheets",
            1,
        )
        notes.append("imported build_staircase_dxf_sheets")

    if "include_staircase:" not in text:
        text = text.replace(
            "    include_beam_bracing: bool = True\n",
            "    include_beam_bracing: bool = True\n"
            "    include_staircase: bool = True\n",
            1,
        )
        notes.append("added include_staircase option")

    if "stair_package: Optional[Any] = None," not in text:
        text = text.replace(
            "    beam_bracing_results: Optional[List[Any]] = None,\n",
            "    beam_bracing_results: Optional[List[Any]] = None,\n"
            "    stair_package: Optional[Any] = None,\n",
            1,
        )
        notes.append("added stair_package param to export_dxf_package")

    if "05_Staircase_Details_S08.dxf" not in text:
        old_ret = "    return res"
        stair_block = (
            "        # ۵) شیت‌های اجرایی راهپله فولادی و اتصالات (S-08A & S-08B — واحد mm)\n"
            "        if opts.include_staircase and stair_package is not None:\n"
            "            doc_st = create_standard_dxf_doc(units_mm=True)\n"
            "            mgr_st = A1SheetManager(doc_st, scale=10.0, project_name=project_name, consultant_name=opts.consultant_name)\n"
            '            n_st = build_staircase_dxf_sheets(mgr_st, stair_package, sheet_code_prefix="S-08")\n'
            "            if n_st > 0:\n"
            '                fp = out_path / "05_Staircase_Details_S08.dxf"\n'
            "                doc_st.saveas(fp)\n"
            '                res.files.append({"name": fp.name, "path": str(fp), "sheets": n_st, "desc": "پلان تیرریزی، برش طولی، دیتیل لایه‌ها و ۶ تیپ اتصال راهپله (S-08A/B)"})\n'
            "                res.total_sheets += n_st\n"
            '                log.info(f"✔ {fp.name} ({n_st} شیت)")\n\n'
            "    return res"
        )
        if old_ret in text:
            text = text.replace(old_ret, stair_block, 1)
            notes.append("added 05_Staircase_Details_S08.dxf export block")
    return text, notes


def _patch_backend(text: str):
    notes = []
    if "export_staircase_dxf" not in text:
        text = text.replace(
            "from reports.dxf.exporter import DXFPackageOptions, export_dxf_package",
            "from reports.dxf.exporter import DXFPackageOptions, export_dxf_package\n"
            "from reports.dxf.sheet_staircase import export_staircase_dxf",
            1,
        )
        notes.append("imported export_staircase_dxf")

    if "def export_staircase_dxf_dialog(" not in text:
        anchor = "    def export_staircase_word_dialog(self) -> Dict[str, Any]:"
        new_m = (
            "    def export_staircase_dxf_dialog(self) -> Dict[str, Any]:\n"
            "        try:\n"
            "            if self.stair_package is None:\n"
            '                return _err("ابتدا در منوی ۹ دکمه «✔ تأیید ابعاد و اجرای طراحی کامل» را بزنید.")\n'
            '            fpath = self._save_file_dialog(f"{self.config.project_name}_Staircase_S08.dxf", ("AutoCAD DXF (*.dxf)",))\n'
            "            if not fpath:\n"
            '                return _ok({"cancelled": True})\n'
            "            out = export_staircase_dxf(\n"
            "                self.stair_package,\n"
            "                fpath,\n"
            "                project_name=self.config.project_name,\n"
            "            )\n"
            '            return _ok({"path": str(out), "sheets": 2})\n'
            "        except Exception as exc:\n"
            '            self.log.error(f"خطا در تولید AutoCAD DXF راهپله: {exc}")\n'
            "            return _err(exc)\n\n"
            + anchor
        )
        if anchor in text:
            text = text.replace(anchor, new_m, 1)
            notes.append("added export_staircase_dxf_dialog API method")

    if "include_staircase=" not in text:
        text = text.replace(
            '                include_beam_bracing=bool(od.get("include_beam_bracing", True)),\n',
            '                include_beam_bracing=bool(od.get("include_beam_bracing", True)),\n'
            '                include_staircase=bool(od.get("include_staircase", True)),\n',
            1,
        )
        notes.append("wired include_staircase option")

    if "stair_package=self.stair_package," not in text.split("def export_dxf_package_dialog")[1]:
        old_call = (
            "                bom_report=self.bom_report,\n"
            "                options=opts,"
        )
        new_call = (
            "                bom_report=self.bom_report,\n"
            "                beam_bracing_results=getattr(self, \"beam_bracing_results\", None) or None,\n"
            "                stair_package=self.stair_package,\n"
            "                options=opts,"
        )
        if old_call in text:
            text = text.replace(old_call, new_call, 1)
            notes.append("passed stair_package into export_dxf_package")
    return text, notes


def _patch_html(text: str):
    notes = []
    if "StairUI.exportDxf()" not in text:
        old_btn = '<button class="btn btn-warn" onclick="StairUI.exportWord()">📄 خروجی Word راهپله (MathCAD)</button>'
        new_btn = (
            old_btn + "\n"
            '            <button class="btn btn-primary" onclick="StairUI.exportDxf()">📐 خروجی AutoCAD راهپله (DXF)</button>'
        )
        if old_btn in text:
            text = text.replace(old_btn, new_btn, 1)
            notes.append("added Menu 9 Staircase DXF button")

    if 'id="dxfStair"' not in text:
        old_chk = '<label class="chk"><input type="checkbox" id="dxfFb" checked /> مهار جانبی تیر (Fly-Brace)</label>'
        new_chk = (
            old_chk + "\n"
            '            <label class="chk"><input type="checkbox" id="dxfStair" checked /> دیتیل اجرایی راهپله (S-08A/B)</label>'
        )
        if old_chk in text:
            text = text.replace(old_chk, new_chk, 1)
            notes.append("added Menu 10 Staircase DXF checkbox")
    return text, notes


def _patch_stair_js(text: str):
    notes = []
    if "async function exportDxf()" not in text:
        anchor = "\n  return {"
        idx = text.rfind(anchor)
        if idx != -1:
            fn = (
                "\n  async function exportDxf() {\n"
                "    if (!st.pkg) {\n"
                "      await confirmAndRunFullDesign();\n"
                "      if (!st.pkg) return;\n"
                "    }\n"
                "    const d = await _api('export_staircase_dxf_dialog', [], 'در حال تولید نقشه‌های اجرایی AutoCAD راهپله (شیت‌های S-08A و S-08B)...');\n"
                "    if (d && !d.cancelled) _toast(`نقشه اتوکد راهپله (۲ شیت A1) ذخیره شد: ${d.path}`);\n"
                "  }\n"
            )
            text = text[:idx] + fn + text[idx:]
            tail = text[idx + len(fn):]
            if "exportDxf" not in tail:
                if "exportWord," in tail:
                    tail = tail.replace("exportWord,", "exportWord, exportDxf,", 1)
                else:
                    tail = tail.replace("return {", "return {\n    exportDxf,", 1)
                text = text[:idx + len(fn)] + tail
            notes.append("added & exported StairUI.exportDxf() at exact IIFE end")
    return text, notes


def _patch_app_js(text: str):
    notes = []
    if "include_staircase:" not in text:
        old_o = "      include_beam_bracing: $('dxfFb') ? $('dxfFb').checked : true,\n"
        new_o = (
            old_o
            + "      include_staircase: $('dxfStair') ? $('dxfStair').checked : true,\n"
        )
        if old_o in text:
            text = text.replace(old_o, new_o, 1)
            notes.append("wired include_staircase in app.js")
    return text, notes


def main() -> None:
    print("=" * 78)
    print("گام ۴: فعال‌سازی شیت‌های اجرایی AutoCAD DXF راهپله (S-08A & S-08B)")
    print("=" * 78)
    patch_file("reports/dxf/exporter.py", _patch_exporter, check_python=True)
    patch_file("ui_web/backend_api.py", _patch_backend, check_python=True)
    patch_file("ui_web/assets/index.html", _patch_html, check_python=False)
    patch_file("ui_web/assets/stair_ui.js", _patch_stair_js, check_python=False)
    patch_file("ui_web/assets/app.js", _patch_app_js, check_python=False)
    print("=" * 78)
    print("تمام! حالا 'python main.py' را اجرا کرده و در منوی ۹ دکمه «📐 خروجی AutoCAD راهپله (DXF)» را بزنید.")


if __name__ == "__main__":
    main()
