# -*- coding: utf-8 -*-
"""
apply_step2c_ui.py
اتصال یکپارچه خروجی پکیج AutoCAD DXF به پنجره دسکتاپ PyWebView (منوی ۸: BOM و گزارش‌ها)
"""

from __future__ import annotations

import py_compile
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

    bak = p.with_suffix(p.suffix + ".st2c.bak")
    if not bak.exists():
        bak.write_text(original, encoding="utf-8")
    p.write_text(updated, encoding="utf-8")

    if check_python:
        try:
            py_compile.compile(str(p), doraise=True)
        except Exception as exc:
            p.write_text(original, encoding="utf-8")
            raise RuntimeError(f"خطای سینتکس در {rel_path}: {exc}") from exc
    print(f"[DONE] {rel_path}: {', '.join(notes)}")


def _patch_backend(text: str):
    notes = []
    if "from reports.dxf.exporter import" not in text:
        text = text.replace(
            "from reports.word_exporter import export_calculation_book_docx",
            "from reports.word_exporter import export_calculation_book_docx\nfrom reports.dxf.exporter import DXFPackageOptions, export_dxf_package",
            1,
        )
        notes.append("import export_dxf_package")

    if "def _folder_dialog(" not in text:
        anchor = "    def _serialize_config(self) -> Dict[str, Any]:"
        folder_fn = (
            "    def _folder_dialog(self) -> Optional[str]:\n"
            "        if self._window is None:\n"
            "            return None\n"
            "        import webview\n"
            "        res = self._window.create_file_dialog(webview.FOLDER_DIALOG)\n"
            "        if isinstance(res, (list, tuple)):\n"
            "            return str(res[0]) if res else None\n"
            "        return str(res) if res else None\n\n"
        )
        if anchor in text:
            text = text.replace(anchor, folder_fn + anchor, 1)
            notes.append("added _folder_dialog")

    if "def export_dxf_package_dialog(" not in text:
        dxf_method = (
            "\n    def export_dxf_package_dialog(self, opts_dict: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:\n"
            "        try:\n"
            "            if self.snapshot is None:\n"
            "                return _err(\"ابتدا در منوی ۱ مدل را استخراج یا Snapshot بارگذاری کنید.\")\n"
            "            folder = self._folder_dialog()\n"
            "            if not folder:\n"
            "                return _ok({\"cancelled\": True})\n"
            "            od = opts_dict or {}\n"
            "            opts = DXFPackageOptions(\n"
            "                include_sections=bool(od.get(\"include_sections\", True)),\n"
            "                include_plans=bool(od.get(\"include_plans\", True)),\n"
            "                include_connections=bool(od.get(\"include_connections\", True)),\n"
            "                include_panel_zone=bool(od.get(\"include_panel_zone\", True)),\n"
            "                include_cnc=bool(od.get(\"include_cnc\", True)),\n"
            "                group_typical_stories=bool(od.get(\"group_typical_stories\", True)),\n"
            "                max_framing_sheets=int(od.get(\"max_framing_sheets\", 0) or 0),\n"
            "            )\n"
            "            res = export_dxf_package(\n"
            "                output_dir=folder,\n"
            "                project_name=self.config.project_name,\n"
            "                snap=self.snapshot,\n"
            "                typ_summary=self.typ_summary,\n"
            "                pz_results=self.pz_results or None,\n"
            "                bom_report=self.bom_report,\n"
            "                options=opts,\n"
            "            )\n"
            "            return _ok(res.to_dict())\n"
            "        except Exception as exc:\n"
            "            self.log.error(f\"خطا در تولید پکیج DXF: {exc}\")\n"
            "            self.log.debug(traceback.format_exc())\n"
            "            return _err(exc)\n"
        )
        text = text.rstrip() + "\n" + dxf_method
        notes.append("added export_dxf_package_dialog")
    return text, notes


def _patch_html(text: str):
    notes = []
    if "exportDXFPackage" not in text:
        old_btn = '            <button class="btn btn-warn" onclick="App.exportWord()">دفترچه Word</button>'
        new_btn = (
            '            <button class="btn btn-warn" onclick="App.exportWord()">دفترچه Word</button>\n'
            '            <button class="btn btn-danger" onclick="App.exportDXFPackage()">خروجی پکیج اتوکد (DXF)</button>'
        )
        if old_btn in text:
            text = text.replace(old_btn, new_btn, 1)
            notes.append("added DXF button in header")

        anchor_kpi = '        <div class="kpi-row">\n          <div class="kpi info"><div class="k-lbl">کل شیت‌های مصرفی</div>'
        dxf_bar = (
            '        <div class="card toolbar" style="justify-content:space-between;">\n'
            '          <div class="toolbar">\n'
            '            <strong style="font-size:12px;color:var(--accent);">شیت‌های خروجی اتوکد (DXF):</strong>\n'
            '            <label class="chk"><input type="checkbox" id="dxfSec" checked /> مقاطع تیر و ستون + وصله</label>\n'
            '            <label class="chk"><input type="checkbox" id="dxfPlans" checked /> پلان ستون‌گذاری و تیرریزی (همه طبقات)</label>\n'
            '            <label class="chk"><input type="checkbox" id="dxfConn" checked /> دیتیل ۳بعدی/۲بعدی اتصالات + Schedule</label>\n'
            '            <label class="chk"><input type="checkbox" id="dxfPz" checked /> چشمه اتصال</label>\n'
            '            <label class="chk"><input type="checkbox" id="dxfCnc" checked /> نقشه برش CNC (1:1)</label>\n'
            '          </div>\n'
            '          <div class="field"><label>ادغام طبقات تیپ:</label><input type="checkbox" id="dxfGrpTyp" checked /></div>\n'
            '        </div>\n\n'
        )
        if anchor_kpi in text:
            text = text.replace(anchor_kpi, dxf_bar + anchor_kpi, 1)
            notes.append("added DXF sheet selection bar")
    return text, notes


def _patch_app_js(text: str):
    notes = []
    if "async function exportDXFPackage" not in text:
        anchor = "  window.addEventListener('pywebviewready', boot);"
        fn_js = (
            "  async function exportDXFPackage() {\n"
            "    const opts = {\n"
            "      include_sections: $('dxfSec') ? $('dxfSec').checked : true,\n"
            "      include_plans: $('dxfPlans') ? $('dxfPlans').checked : true,\n"
            "      include_connections: $('dxfConn') ? $('dxfConn').checked : true,\n"
            "      include_panel_zone: $('dxfPz') ? $('dxfPz').checked : true,\n"
            "      include_cnc: $('dxfCnc') ? $('dxfCnc').checked : true,\n"
            "      group_typical_stories: $('dxfGrpTyp') ? $('dxfGrpTyp').checked : true,\n"
            "      max_framing_sheets: 0,\n"
            "    };\n"
            "    const d = await callApi('export_dxf_package_dialog', [opts], 'در حال تولید پکیج کامل نقشه‌های اتوکد (DXF)...');\n"
            "    if (d && !d.cancelled) {\n"
            "      const names = (d.files || []).map((f) => `${f.name} (${f.sheets} شیت)`).join(' | ');\n"
            "      toast(`پکیج اتوکد ساخته شد (${d.total_sheets} شیت): ${names}`);\n"
            "    }\n"
            "  }\n\n"
        )
        if anchor in text:
            text = text.replace(anchor, fn_js + anchor, 1)
            notes.append("added exportDXFPackage()")

    if "exportDXFPackage," not in text:
        text = text.replace("exportExcel, exportWord,", "exportExcel, exportWord, exportDXFPackage,", 1)
        notes.append("exported exportDXFPackage")
    return text, notes


def main() -> None:
    print("=" * 72)
    print("اتصال پکیج خروجی AutoCAD DXF به رابط کاربری PyWebView")
    print("=" * 72)
    patch_file("ui_web/backend_api.py", _patch_backend, check_python=True)
    patch_file("ui_web/assets/index.html", _patch_html, check_python=False)
    patch_file("ui_web/assets/app.js", _patch_app_js, check_python=False)
    print("=" * 72)
    print("تمام! حالا 'python main.py' را اجرا کنید و از منوی ۸ دکمه «خروجی پکیج اتوکد (DXF)» را بزنید.")


if __name__ == "__main__":
    main()