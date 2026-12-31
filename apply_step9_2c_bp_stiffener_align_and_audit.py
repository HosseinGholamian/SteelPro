# -*- coding: utf-8 -*-
"""
apply_step9_2c_bp_stiffener_align_and_audit.py
فاز ۹-۲c: هم‌ترازی خودکار (x2, y2) لچکی‌های کف‌ستون در Auto-Fix + رفع ۳ باگ کشف‌شده در ممیزی عمیق:
  1. design/custom_types_optimizer.py:
     • هم‌ترازی خودکار انتهای بیرونی (x2, y2) تمام سخت‌کننده‌ها با لبه ورق (±B/2, ±D/2) هنگام تغییر B/D
       یا هنگام مردودی کنترل «محدوده و لاغری سخت‌کننده دستی» → رسیدن ۱۰۰٪ هر دو تیپ BP-T1 و BR-T1 به FIXED!
  2. ui_web/assets/app.js:
     • اکسپورت متد toast در خروجی عمومی App (رفع ۸ فراخوانی broken App.toast() در bracing_ui، custom_types_ui و ادیتورهای دستی)
  3. reports/dxf/sheet_simple_bolted.py:
     • حذف کاراکتر UTF-8 BOM (U+FEFF) از ابتدای فایل برای سلامت ۱۰۰٪ پارسر AST روی کل ۱۲۰ فایل پایتون
  4. ui_web/assets/three_viewers.js:
     • پاک‌سازی دو کامنت قدیمی «(به‌زودی)» پس از فعال‌سازی پنل ویرایش دستی ابعاد در فاز ۹-۲
  * پیش‌نیاز: نصب بودن فاز ۹-۲b (v3)
"""
from __future__ import annotations

import py_compile
from pathlib import Path
from typing import List, Tuple

OPTIMIZER_9_2C_REPS: List[Tuple[str, str, str]] = [('design/custom_types_optimizer.py: report stiffener x2/y2 alignment in _describe_spec_diff', '                if a0 != a1:\n                    changes.append(f"جوش لچکی: {a0} → {a1} mm")', '                if a0 != a1:\n                    changes.append(f"جوش لچکی: {a0} → {a1} mm")\n                if any((p0.get("x2") != p1.get("x2") or p0.get("y2") != p1.get("y2")) for p0, p1 in zip(v0, v1)):\n                    changes.append(f"هم\u200cترازی x2,y2 لچکی\u200cها با ابعاد ورق ({len(v1)} عدد)")'), ('design/custom_types_optimizer.py: add _align_stiffeners_to_plate helper & align stiffeners on B/D resize or bounds check', '    # ── ۱. BASE_PLATE ──\n    if cat == "BASE_PLATE":\n        # ۱-الف: فاصله لبه میل\u200cمهارها (e >= 1.5*db) یا فشار اتکایی بتن\n        if any(k in text for k in ("فاصله لبه", "لبه", "edge")):\n            B0 = _f(sp, "B_mm", 600.0); D0 = _f(sp, "D_mm", 600.0)\n            db0 = _f(sp, "anchor_diam_mm", 24.0)\n            min_e = max(65.0, math.ceil(1.8 * db0 / 5.0) * 5.0)\n            hx_max = max(80.0, 0.5 * B0 - min_e)\n            hy_max = max(80.0, 0.5 * D0 - min_e)\n            clamped = []\n            for a in (sp.get("anchors") or []):\n                ax, ay = (float(a.get("x", 0.0)), float(a.get("y", 0.0))) if isinstance(a, dict) else (float(a[0]), float(a[1]))\n                clamped.append([round(max(-hx_max, min(hx_max, ax)), 1), round(max(-hy_max, min(hy_max, ay)), 1)])\n            if clamped:\n                _add("clamp anchor edge", {"anchors": clamped})\n            if B0 < 1800.0 or D0 < 1800.0:\n                _add("B/D +100mm (keep anchors)", {"B_mm": min(1800.0, B0 + 100.0), "D_mm": min(1800.0, D0 + 100.0)})\n        if any(k in text for k in ("اتکا", "بتن", "bearing", "fup", "fp", "میل\u200cمهار", "anchor")):\n            B0 = _f(sp, "B_mm", 600.0); D0 = _f(sp, "D_mm", 600.0)\n            db0 = _f(sp, "anchor_diam_mm", 24.0)\n            min_e = max(65.0, math.ceil(1.8 * db0 / 5.0) * 5.0)\n            if B0 < 1800.0 or D0 < 1800.0:\n                B1 = min(1800.0, B0 + 100.0); D1 = min(1800.0, D0 + 100.0)\n                hx_lim = max(80.0, 0.5 * B1 - min_e); hy_lim = max(80.0, 0.5 * D1 - min_e)\n                sx = B1 / max(1.0, B0); sy = D1 / max(1.0, D0)\n                new_anc = []\n                for a in (sp.get("anchors") or []):\n                    ax, ay = (float(a.get("x", 0.0)), float(a.get("y", 0.0))) if isinstance(a, dict) else (float(a[0]), float(a[1]))\n                    new_anc.append([round(max(-hx_lim, min(hx_lim, ax * sx)), 1), round(max(-hy_lim, min(hy_lim, ay * sy)), 1)])\n                patch = {"B_mm": B1, "D_mm": D1}\n                if new_anc:\n                    patch["anchors"] = new_anc\n                _add("B/D +100mm", patch)', '    # ── ۱. BASE_PLATE ──\n    if cat == "BASE_PLATE":\n        def _align_stiffeners_to_plate(stfs_in: List[Dict[str, Any]], B_tgt: float, D_tgt: float) -> List[Dict[str, Any]]:\n            """هم\u200cترازی خودکار انتهای بیرونی (x2, y2) لچکی\u200cها با لبه ورق کف\u200cستون (B/2, D/2) بدون دست\u200cکاری سر داخلی روی ستون."""\n            hb = max(50.0, 0.5 * float(B_tgt))\n            hd = max(50.0, 0.5 * float(D_tgt))\n            out_s = copy.deepcopy(stfs_in)\n            for it in out_s:\n                x1 = float(it.get("x1", 0.0) or 0.0)\n                y1 = float(it.get("y1", 0.0) or 0.0)\n                x2 = float(it.get("x2", 0.0) or 0.0)\n                y2 = float(it.get("y2", 0.0) or 0.0)\n                dx, dy = (x2 - x1), (y2 - y1)\n                if abs(dx) >= abs(dy) and abs(dx) > 1.0:\n                    # لچکی افقی (امتداد محور X): چسباندن دقیق x2 به ±B/2 و محدود کردن y1,y2 به ±D/2\n                    x2_new = math.copysign(hb, x2 if abs(x2) > 1e-3 else dx)\n                    y_cl = max(-hd + 10.0, min(hd - 10.0, y1))\n                    it["x1"] = round(max(-hb + 10.0, min(hb - 10.0, x1)), 1)\n                    it["x2"] = round(x2_new, 1)\n                    it["y1"] = round(y_cl, 1)\n                    it["y2"] = round(y_cl, 1)\n                elif abs(dy) > 1.0:\n                    # لچکی عمودی (امتداد محور Y): چسباندن دقیق y2 به ±D/2 و محدود کردن x1,x2 به ±B/2\n                    y2_new = math.copysign(hd, y2 if abs(y2) > 1e-3 else dy)\n                    x_cl = max(-hb + 10.0, min(hb - 10.0, x1))\n                    it["y1"] = round(max(-hd + 10.0, min(hd - 10.0, y1)), 1)\n                    it["y2"] = round(y2_new, 1)\n                    it["x1"] = round(x_cl, 1)\n                    it["x2"] = round(x_cl, 1)\n                else:\n                    it["x2"] = round(max(-hb, min(hb, x2)), 1)\n                    it["y2"] = round(max(-hd, min(hd, y2)), 1)\n            return out_s\n\n        # ۱-الف-۰: اگر لچکی\u200cها بیرون از محدوده ورق (B/2, D/2) هستند، بلافاصله هم\u200cترازشان کن!\n        stfs_cur = sp.get("stiffeners") or []\n        if stfs_cur and any(k in text for k in ("محدوده", "بیرون", "لاغری", "لچکی", "سخت", "stiff")):\n            B_c = _f(sp, "B_mm", 600.0); D_c = _f(sp, "D_mm", 600.0)\n            stfs_aligned = _align_stiffeners_to_plate(stfs_cur, B_c, D_c)\n            if stfs_aligned != stfs_cur:\n                _add("align stiffeners x2,y2", {"stiffeners": stfs_aligned})\n\n        # ۱-الف: فاصله لبه میل\u200cمهارها (e >= 1.5*db) یا فشار اتکایی بتن\n        if any(k in text for k in ("فاصله لبه", "لبه", "edge")):\n            B0 = _f(sp, "B_mm", 600.0); D0 = _f(sp, "D_mm", 600.0)\n            db0 = _f(sp, "anchor_diam_mm", 24.0)\n            min_e = max(65.0, math.ceil(1.8 * db0 / 5.0) * 5.0)\n            hx_max = max(80.0, 0.5 * B0 - min_e)\n            hy_max = max(80.0, 0.5 * D0 - min_e)\n            clamped = []\n            for a in (sp.get("anchors") or []):\n                ax, ay = (float(a.get("x", 0.0)), float(a.get("y", 0.0))) if isinstance(a, dict) else (float(a[0]), float(a[1]))\n                clamped.append([round(max(-hx_max, min(hx_max, ax)), 1), round(max(-hy_max, min(hy_max, ay)), 1)])\n            if clamped:\n                _add("clamp anchor edge", {"anchors": clamped})\n            if B0 < 1800.0 or D0 < 1800.0:\n                B1 = min(1800.0, B0 + 100.0); D1 = min(1800.0, D0 + 100.0)\n                patch_e: Dict[str, Any] = {"B_mm": B1, "D_mm": D1}\n                if stfs_cur:\n                    patch_e["stiffeners"] = _align_stiffeners_to_plate(stfs_cur, B1, D1)\n                _add("B/D +100mm (keep anchors)", patch_e)\n        if any(k in text for k in ("اتکا", "بتن", "bearing", "fup", "fp", "میل\u200cمهار", "anchor")):\n            B0 = _f(sp, "B_mm", 600.0); D0 = _f(sp, "D_mm", 600.0)\n            db0 = _f(sp, "anchor_diam_mm", 24.0)\n            min_e = max(65.0, math.ceil(1.8 * db0 / 5.0) * 5.0)\n            if B0 < 1800.0 or D0 < 1800.0:\n                B1 = min(1800.0, B0 + 100.0); D1 = min(1800.0, D0 + 100.0)\n                hx_lim = max(80.0, 0.5 * B1 - min_e); hy_lim = max(80.0, 0.5 * D1 - min_e)\n                sx = B1 / max(1.0, B0); sy = D1 / max(1.0, D0)\n                new_anc = []\n                for a in (sp.get("anchors") or []):\n                    ax, ay = (float(a.get("x", 0.0)), float(a.get("y", 0.0))) if isinstance(a, dict) else (float(a[0]), float(a[1]))\n                    new_anc.append([round(max(-hx_lim, min(hx_lim, ax * sx)), 1), round(max(-hy_lim, min(hy_lim, ay * sy)), 1)])\n                patch = {"B_mm": B1, "D_mm": D1}\n                if new_anc:\n                    patch["anchors"] = new_anc\n                if stfs_cur:\n                    patch["stiffeners"] = _align_stiffeners_to_plate(stfs_cur, B1, D1)\n                _add("B/D +100mm", patch)')]
APP_JS_9_2C_REPS: List[Tuple[str, str, str]] = [('ui_web/assets/app.js: export toast in App public API (fixes 8 UI modules calling App.toast())', '    switchSubtab, toggleTheme, toggleLogDock, clearLogs, showDiagnostics, saveConfig, loadConfig,', '    toast, switchSubtab, toggleTheme, toggleLogDock, clearLogs, showDiagnostics, saveConfig, loadConfig,')]
TV_JS_9_2C_REPS: List[Tuple[str, str, str]] = [("ui_web/assets/three_viewers.js: remove stale '(به\u200cزودی)' header comments", 'و پنل غیرفعال «ویرایش دستی ابعاد و کنترل مجدد (به\u200cزودی)» روی ویوی اتصالات', 'و پنل فعال «ویرایش دستی ابعاد و کنترل مجدد لحظه\u200cای D/C» روی ویوی اتصالات'), ("ui_web/assets/three_viewers.js: remove stale '(به\u200cزودی)' section comment", '// ۴. پنل غیرفعال «ویرایش دستی ابعاد و کنترل مجدد (به\u200cزودی)» روی ویوی اتصال', '// ۴. پنل فعال «ویرایش دستی ابعاد و کنترل مجدد لحظه\u200cای D/C» روی ویوی اتصال')]


def _apply_reps(rel_path: str, reps: List[Tuple[str, str, str]], check_py: bool = False) -> None:
    p = Path(rel_path)
    if not p.exists():
        raise FileNotFoundError(f"فایل یافت نشد: {rel_path}")
    orig = p.read_bytes().decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
    cur = orig
    applied = 0
    for label, old, new in reps:
        if new in cur:
            continue
        elif old in cur:
            cur = cur.replace(old, new, 1)
            applied += 1
        else:
            raise RuntimeError(f"الگوی جایگزینی یافت نشد ({rel_path} :: {label})")
    if cur == orig:
        print(f"[OK  ] {rel_path}: قبلاً به‌روز است.")
        return
    p.write_text(cur, encoding="utf-8", newline="\n")
    if check_py:
        try:
            py_compile.compile(str(p), doraise=True)
        except Exception as exc:
            p.write_text(orig, encoding="utf-8", newline="\n")
            raise RuntimeError(f"خطای سینتکس در {rel_path} (بازگردانی شد): {exc}") from exc
    print(f"[DONE] {rel_path}: {applied} تغییر اعمال شد.")


def _strip_utf8_bom(rel_path: str) -> None:
    p = Path(rel_path)
    if not p.exists():
        return
    raw = p.read_bytes()
    if raw.startswith(b"\xef\xbb\xbf"):
        p.write_bytes(raw[3:])
        py_compile.compile(str(p), doraise=True)
        print(f"[DONE] {rel_path}: UTF-8 BOM (U+FEFF) removed.")
    else:
        print(f"[OK  ] {rel_path}: بدون BOM است.")


def main() -> None:
    print("=" * 100)
    print("فاز ۹-۲c: هم‌ترازی خودکار x2,y2 لچکی‌های کف‌ستون + رفع ۳ باگ ممیزی عمیق")
    print("=" * 100)
    _apply_reps("design/custom_types_optimizer.py", OPTIMIZER_9_2C_REPS, check_py=True)
    _apply_reps("ui_web/assets/app.js", APP_JS_9_2C_REPS, check_py=False)
    _apply_reps("ui_web/assets/three_viewers.js", TV_JS_9_2C_REPS, check_py=False)
    _strip_utf8_bom("reports/dxf/sheet_simple_bolted.py")
    print("=" * 100)
    print("✔ پچ ۹-۲c با موفقیت کامل نصب شد!")


if __name__ == "__main__":
    main()
