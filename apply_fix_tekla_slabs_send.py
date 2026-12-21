# -*- coding: utf-8 -*-
"""
apply_fix_tekla_slabs_send.py
رفع قطعی علت ارسال نشدن سقف به Tekla Structures:
  - در ui_web/assets/app.js، فیلدهای include_slabs و slab_system به اشتباه فقط به تابع exportIFC4()
    اضافه شده بودند و در تابع sendToTeklaLive() ارسال نمی‌شدند (در نتیجه include_slabs همیشه False بود!).
  - این پچ دقیقاً داخل بدنه sendToTeklaLive() فیلدهای include_slabs و slab_system را اضافه می‌کند
    و تعداد پنل‌های سقف (سقف:XXX) را هم در شروع پیشرفت و هم در پیام پایان نمایش می‌دهد.
"""

from __future__ import annotations

import re
from pathlib import Path


def main() -> None:
    p = Path("ui_web/assets/app.js")
    if not p.exists():
        raise FileNotFoundError(f"فایل یافت نشد: {p}")

    orig = p.read_bytes().decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")

    # یافتن دقیق بدنه تابع sendToTeklaLive()
    m = re.search(r"(async function sendToTeklaLive\(\)\s*\{.*?)(\n\s*async function |\n\s*function |\Z)", orig, flags=re.S)
    assert m, "تابع sendToTeklaLive() در ui_web/assets/app.js یافت نشد!"
    body = m.group(1)
    notes = []

    if "include_slabs:" not in body:
        old_ws = "      include_web_stiffeners: $('ifcWebStiff') ? $('ifcWebStiff').checked : true,\n"
        new_ws = (
            old_ws
            + "      include_slabs: $('ifcSlabs') ? $('ifcSlabs').checked : true,\n"
            + "      slab_system: $('ifcSlabType') ? $('ifcSlabType').value : 'COMPOSITE_DECK',\n"
        )
        assert old_ws in body, "خط include_web_stiffeners در sendToTeklaLive() یافت نشد!"
        body = body.replace(old_ws, new_ws, 1)
        notes.append("added include_slabs & slab_system inside sendToTeklaLive()")

    if "cnts.floor_slabs" not in body:
        old_msg = "اتصال مفصلی:${cnts.simple_connections || 0})...`;"
        new_msg = "اتصال مفصلی:${cnts.simple_connections || 0}، سقف:${cnts.floor_slabs || 0})...`;"
        if old_msg in body:
            body = body.replace(old_msg, new_msg, 1)
            notes.append("displayed floor_slabs count in start progress message")

    if "const sl = s.floor_slabs || {};" not in body:
        old_bf = "            const bf = s.bracing_and_flybrace || {};\n"
        if old_bf in body:
            body = body.replace(old_bf, old_bf + "            const sl = s.floor_slabs || {};\n", 1)
            body = body.replace(
                "FlyBrace:${bf.flybraces_built || 0}",
                "FlyBrace:${bf.flybraces_built || 0}، سقف:${sl.concrete_plates || 0}",
                1,
            )
            notes.append("displayed concrete_plates count in completion toast")

    upd = orig[: m.start(1)] + body + orig[m.end(1) :]
    if upd == orig:
        print("[OK  ] ui_web/assets/app.js: قبلاً به‌روز است.")
        return

    # بررسی سلامت بالانس پرانتز و آکولاد قبل از ذخیره
    for ch_o, ch_c in (("{", "}"), ("(", ")"), ("[", "]")):
        assert (orig.count(ch_o) - orig.count(ch_c)) == (upd.count(ch_o) - upd.count(ch_c)), f"JS balance mismatch {ch_o}{ch_c}"

    p.write_text(upd, encoding="utf-8", newline="\n")
    print(f"[DONE] {p}: {', '.join(notes)}")
    print("✔ باگ ارسال نشدن سقف به Tekla برطرف شد! حالا 'python main.py' را اجرا کن و با انتخاب ۱ طبقه ارسال به Tekla را بزن.")


if __name__ == "__main__":
    main()
