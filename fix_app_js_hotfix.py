# -*- coding: utf-8 -*-
"""
fix_app_js_hotfix.py
رفع فوری خطای سینتکس Regex در ui_web/assets/app.js (خط const esc = s.replace(/\/g, ...))
که باعث لود نشدن فایل app.js و از کار افتادن منوها و دکمه‌ها شده بود.
"""

from __future__ import annotations

from pathlib import Path


def main() -> None:
    p = Path("ui_web/assets/app.js")
    if not p.exists():
        print("[ERROR] فایل ui_web/assets/app.js پیدا نشد! اسکریپت را در ریشه SteelConnPro اجرا کنید.")
        return

    text = p.read_bytes().decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
    bad_line = "const esc = s.replace(/\\/g, '\\\\').replace(/'/g, \"\\\\'\");"
    bad_line_actual = r"const esc = s.replace(/\/g, '\\').replace(/'/g, \"\\'\");"
    safe_line = "const esc = s.split('\\\\').join('\\\\\\\\').split(\"'\").join(\"\\\\'\");"

    changed = False
    for target in (bad_line_actual, bad_line):
        if target in text:
            text = text.replace(target, safe_line)
            changed = True

    if not changed:
        # جستجوی عمومی روی هر شکل خرابِ const esc = s.replace(
        lines = text.splitlines()
        for i, ln in enumerate(lines):
            if "const esc = s.replace(" in ln and "jumpHighlightStory" in (lines[i + 1] if i + 1 < len(lines) else ""):
                indent = ln[: len(ln) - len(ln.lstrip())]
                lines[i] = indent + safe_line
                changed = True
                break
        if changed:
            text = "\n".join(lines) + "\n"

    # اطمینان از اینکه در خط ۵ حتماً window.App تعریف شده باشد
    if "\nconst App = (() => {" in text:
        text = text.replace("\nconst App = (() => {", "\nwindow.App = (() => {", 1)
        changed = True

    if changed:
        with open(p, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        print("[DONE] خطای سینتکس ui_web/assets/app.js برطرف شد! حالا 'python main.py' را اجرا کنید.")
    else:
        print("[OK  ] فایل ui_web/assets/app.js قبلاً سالم است.")


if __name__ == "__main__":
    main()
