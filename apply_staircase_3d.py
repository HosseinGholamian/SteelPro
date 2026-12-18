# -*- coding: utf-8 -*-
"""
apply_staircase_3d.py  (گام ۲-ب)
فعال‌سازی نمایشگر ۳بعدی کامل Three.js برای کل دستگاه راهپله و هر ۵ تیپ اتصال
"""

from __future__ import annotations

from pathlib import Path


def patch_file(rel_path: str, transform_fn) -> None:
    p = Path(rel_path)
    if not p.exists():
        print(f"[SKIP] فایل یافت نشد: {rel_path}")
        return
    orig = p.read_text(encoding="utf-8")
    upd, notes = transform_fn(orig)
    if upd == orig:
        print(f"[OK  ] {rel_path}: قبلاً اعمال شده است.")
        return
    bak = p.with_suffix(p.suffix + ".st3d.bak")
    if not bak.exists():
        bak.write_text(orig, encoding="utf-8")
    p.write_text(upd, encoding="utf-8")
    print(f"[DONE] {rel_path}: {', '.join(notes)}")


def _patch_three_viewers(text: str):
    notes = []
    if "showCustom3D(" not in text:
        old_ret = "    show2DZoomable(hostId, svgHtml, onBind2D = null) {"
        new_ret = (
            "    showCustom3D(hostId, svgHtml, threeBuilder, data) {\n"
            "      const vp = _getOrCreate(hostId, { supports3D: true });\n"
            "      vp.render({ svgHtml, threeBuilder, data });\n"
            "    },\n"
            "    show2DZoomable(hostId, svgHtml, onBind2D = null) {"
        )
        if old_ret in text:
            text = text.replace(old_ret, new_ret, 1)
            notes.append("exposed ThreeViewers.showCustom3D for Stair3D")
    return text, notes


def _patch_html(text: str):
    notes = []
    if 'src="stair_3d.js"' not in text:
        old_s = '<script src="stair_ui.js"></script>'
        new_s = '<script src="stair_3d.js"></script>\n<script src="stair_ui.js"></script>'
        if old_s in text:
            text = text.replace(old_s, new_s, 1)
            notes.append("linked stair_3d.js before stair_ui.js")
    return text, notes


def main() -> None:
    print("=" * 76)
    print("گام ۲-ب: فعال‌سازی نمایشگر ۳بعدی کامل راهپله و ۵ تیپ اتصال (Stair3D)")
    print("=" * 76)
    patch_file("ui_web/assets/three_viewers.js", _patch_three_viewers)
    patch_file("ui_web/assets/index.html", _patch_html)
    print("=" * 76)
    print("تمام! حالا 'python main.py' را اجرا کرده و در تب ۴ منوی ۹ نمای ۳بعدی کل پله و ۵ تیپ اتصال را ببینید.")


if __name__ == "__main__":
    main()