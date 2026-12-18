# -*- coding: utf-8 -*-
from pathlib import Path
import re

p = Path("ui_web/assets/stair_ui.js")
bak = Path("ui_web/assets/stair_ui.js.st3w.bak")

if bak.exists():
    text = bak.read_text(encoding="utf-8")
    print("[1/2] نسخه سالم از بکاپ بازیابی شد.")
else:
    text = p.read_text(encoding="utf-8")
    text = re.sub(r"\s*async function exportWord\(\)\s*\{[\s\S]*?\n  \}\n+", "\n", text)
    text = text.replace("confirmAndRunFullDesign, exportWord, selectConnView,", "confirmAndRunFullDesign, selectConnView,")
    print("[1/2] تابع جابجا شده پاک‌سازی شد.")

anchor = "\n  return {"
idx = text.rfind(anchor)
if idx == -1:
    raise RuntimeError("بلوک نهایی return { در stair_ui.js پیدا نشد!")

export_fn = (
    "\n  async function exportWord() {\n"
    "    if (!st.pkg) {\n"
    "      await confirmAndRunFullDesign();\n"
    "      if (!st.pkg) return;\n"
    "    }\n"
    "    const d = await _api('export_staircase_word_dialog', [], 'در حال تولید دفترچه محاسبات Word راهپله (OMML + نمودارها)...');\n"
    "    if (d && !d.cancelled) _toast(`دفترچه محاسبات راهپله ذخیره شد: ${d.path}`);\n"
    "  }\n"
)

text = text[:idx] + export_fn + text[idx:]
tail = text[idx + len(export_fn):]
if "exportWord" not in tail:
    if "confirmAndRunFullDesign," in tail:
        tail = tail.replace("confirmAndRunFullDesign,", "confirmAndRunFullDesign, exportWord,", 1)
    else:
        tail = tail.replace("return {", "return {\n    exportWord,", 1)
    text = text[:idx + len(export_fn)] + tail

p.write_text(text, encoding="utf-8")
print("[2/2] تمام — exportWord دقیقاً در انتهای StairUI قرار گرفت.")