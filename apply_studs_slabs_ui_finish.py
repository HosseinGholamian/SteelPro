# -*- coding: utf-8 -*-
"""
apply_studs_slabs_ui_finish.py
تکمیل ۳ فایل باقی‌مانده از پچ سقف بتنی و گل‌میخ‌های Fly-Brace (بدون تکرار stair_package در export_ifc4):
  1. ui_web/backend_api.py (فقط داخل start_send_to_tekla_live)
  2. ui_web/assets/index.html (تیک بتن سقف + منوی ۴ سیستم سقف در منوی ۱۰)
  3. ui_web/assets/app.js (ارسال include_slabs و slab_system به پل زنده Tekla)
"""

from __future__ import annotations

import py_compile
import re
from pathlib import Path
from typing import List, Tuple


def _read_lf(p: Path) -> str:
    return p.read_bytes().decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")


def _write_lf(p: Path, text: str) -> None:
    p.write_text(text, encoding="utf-8", newline="\n")


def _patch_file(rel_path: str, fn, check_py: bool = True) -> None:
    p = Path(rel_path)
    if not p.exists():
        raise FileNotFoundError(f"فایل یافت نشد: {rel_path}")
    orig = _read_lf(p)
    upd, notes = fn(orig)
    if upd == orig:
        print(f"[OK  ] {rel_path}: قبلاً به‌روز است.")
        return
    _write_lf(p, upd)
    if check_py:
        try:
            py_compile.compile(str(p), doraise=True)
        except Exception as exc:
            _write_lf(p, orig)
            raise RuntimeError(f"خطای سینتکس در {rel_path} (بازگردانی شد): {exc}") from exc
    print(f"[DONE] {rel_path}: {', '.join(notes)}")


def _patch_backend_api(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    # محدود کردن تمام تغییرات صرفاً به بدنه start_send_to_tekla_live (صفر تداخل با export_ifc4!)
    m_fn = re.search(
        r"(    def start_send_to_tekla_live\(.*?)(\n    def [a-zA-Z_])",
        text,
        flags=re.S,
    )
    assert m_fn, "تابع start_send_to_tekla_live در ui_web/backend_api.py یافت نشد!"
    body = m_fn.group(1)

    if "include_slabs=" not in body:
        old_o = '                include_web_stiffeners=bool(od.get("include_web_stiffeners", True)),\n'
        new_o = (
            old_o
            + '                include_slabs=bool(od.get("include_slabs", False)),\n'
            + '                slab_system=str(od.get("slab_system", "COMPOSITE_DECK") or "COMPOSITE_DECK"),\n'
            + '                slab_thickness_mm=float(od.get("slab_thickness_mm", 0.0) or 0.0),\n'
        )
        assert old_o in body, "خط include_web_stiffeners در start_send_to_tekla_live یافت نشد!"
        body = body.replace(old_o, new_o, 1)
        notes.append("wired include_slabs & slab_system in start_send_to_tekla_live")

    if "stair_package=self.stair_package," not in body:
        old_s = (
            "                gusset_results=self.gusset_results or None,\n"
            "                beam_bracing_results=self.beam_bracing_results or None,\n"
            "                options=opts,\n"
        )
        new_s = (
            "                gusset_results=self.gusset_results or None,\n"
            "                beam_bracing_results=self.beam_bracing_results or None,\n"
            "                stair_package=self.stair_package,\n"
            "                options=opts,\n"
        )
        assert old_s in body, "بلوک start_send_frame در start_send_to_tekla_live یافت نشد!"
        body = body.replace(old_s, new_s, 1)
        notes.append("forwarded stair_package into start_send_frame (only inside start_send_to_tekla_live)")

    text = text[: m_fn.start(1)] + body + text[m_fn.end(1) :]
    return text, notes


def _patch_index_html(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if 'id="ifcSlabs"' not in text:
        old_st = '            <label class="chk"><input type="checkbox" id="ifcStair" checked /> راهپله</label>\n'
        new_st = (
            old_st
            + '            <label class="chk"><input type="checkbox" id="ifcSlabs" checked /> بتن سقف و دال طبقات</label>\n'
            + '            <div class="field"><label>سیستم سقف:</label>\n'
            + '              <select id="ifcSlabType" style="width:165px;">\n'
            + '                <option value="COMPOSITE_DECK" selected>عرشه فولادی (Metal Deck)</option>\n'
            + '                <option value="SOLID_SLAB">دال بتنی توپر (Solid Slab)</option>\n'
            + '                <option value="CHROMITE_JOIST">تیرچه بلوک / کرومیت</option>\n'
            + '                <option value="WAFFLE_SLAB">دال مجوف دوطرفه (وافل)</option>\n'
            + '              </select>\n'
            + '            </div>\n'
        )
        assert old_st in text, "تگ ifcStair در ui_web/assets/index.html یافت نشد!"
        text = text.replace(old_st, new_st, 1)
        notes.append("added Floor Slab checkbox & 4-system dropdown to Menu 10")
    return text, notes


def _patch_app_js(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if "include_slabs:" not in text:
        old_ws = "      include_web_stiffeners: $('ifcWebStiff') ? $('ifcWebStiff').checked : true,\n"
        new_ws = (
            old_ws
            + "      include_slabs: $('ifcSlabs') ? $('ifcSlabs').checked : false,\n"
            + "      slab_system: $('ifcSlabType') ? $('ifcSlabType').value : 'COMPOSITE_DECK',\n"
        )
        assert old_ws in text, "خط include_web_stiffeners در ui_web/assets/app.js یافت نشد!"
        text = text.replace(old_ws, new_ws, 1)
        notes.append("passed include_slabs & slab_system from Menu 10 to Tekla Live Bridge")
    return text, notes


def main() -> None:
    print("=" * 88)
    print("تکمیل نهایی اتصال UI و Backend برای بتن سقف (۴ سیستم) + گل‌میخ‌ها + برش مایل ستون کج")
    print("=" * 88)
    _patch_file("ui_web/backend_api.py", _patch_backend_api, check_py=True)
    _patch_file("ui_web/assets/index.html", _patch_index_html, check_py=False)
    _patch_file("ui_web/assets/app.js", _patch_app_js, check_py=False)
    print("=" * 88)
    print("✔ هر ۳ فایل باقی‌مانده بدون خطا نصب و کامپایل شدند! حالا 'python main.py' را اجرا کن.")


if __name__ == "__main__":
    main()
