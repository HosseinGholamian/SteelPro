# -*- coding: utf-8 -*-
"""
apply_simple_step2b.py  (گام ۲-ب اتصالات مفصلی جوشی — اتصال نمایشگر ۳بعدی Three.js برای هر ۶ تیپ)
اعمال تمیز و تک‌خطی (newline='\n') روی:
  ۱. design/simple_welded.py  : افزودن ابعاد دقیق مقطع تیر (beam_dims) به خروجی JSON جهت مقیاس ۱۰۰٪ واقعی ۳بعدی
  ۲. ui_web/assets/index.html : بارگذاری اسکریپت simple_3d.js پیش از simple_ui.js
"""

from __future__ import annotations

import py_compile
from pathlib import Path
from typing import List, Tuple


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
    bak = p.with_suffix(p.suffix + ".simp2b.bak")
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


def _patch_simple_welded(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if '"beam_dims":' not in text:
        old_ln = '            "beam_section": self.demand.beam_section,\n'
        new_ln = (
            old_ln
            + '            "beam_dims": {"d_mm": self.demand.d_mm, "bf_mm": self.demand.bf_mm, "tf_mm": self.demand.tf_mm, "tw_mm": self.demand.tw_mm},\n'
        )
        if old_ln in text:
            text = text.replace(old_ln, new_ln, 1)
            notes.append("exposed real beam_dims in SimpleWeldedResult.to_dict()")
    return text, notes


def _patch_html(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if 'src="simple_3d.js"' not in text:
        if '<script src="simple_ui.js"></script>' in text:
            text = text.replace(
                '<script src="simple_ui.js"></script>',
                '<script src="simple_3d.js"></script>\n<script src="simple_ui.js"></script>',
                1,
            )
            notes.append("included simple_3d.js before simple_ui.js")
        elif '<script src="stair_ui.js"></script>' in text:
            text = text.replace(
                '<script src="stair_ui.js"></script>',
                '<script src="stair_ui.js"></script>\n<script src="simple_3d.js"></script>\n<script src="simple_ui.js"></script>',
                1,
            )
            notes.append("included simple_3d.js & simple_ui.js")
    return text, notes


def main() -> None:
    print("=" * 78)
    print("گام ۲-ب اتصالات مفصلی جوشی: فعال‌سازی نمایشگر ۳بعدی تعاملی (Three.js)")
    print("=" * 78)
    _patch("design/simple_welded.py", _patch_simple_welded, check_python=True)
    _patch("ui_web/assets/index.html", _patch_html, check_python=False)
    print("=" * 78)
    print("✔ گام ۲-ب با موفقیت اعمال شد! مطمئن شوید 'ui_web/assets/simple_3d.js' را کپی کرده‌اید.")


if __name__ == "__main__":
    main()
