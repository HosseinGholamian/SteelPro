# -*- coding: utf-8 -*-
"""
fix_simple_ui_and_clean_refs.py
۱. رفع فوری باگ کار نکردن دکمه «اجرای طراحی و تیپ‌بندی مفصلی» در ui_web/assets/simple_ui.js
   (انتقال _render3DForSelectedCombo و onChange3DCombo از داخل _collectConfig به سطح اصلی ماژول پیش از return نهایی)
۲. پاک‌سازی کامل تمام ارجاعات کتابی («اصغری»، «مثال ۱۵-..»، «بخش ۱۵-۱۳-..») از رابط کاربری، بندهای جدول کنترل‌ها و یادداشت‌های برنامه
   و جایگزینی با مراجع رسمی آیین‌نامه‌ای (مبحث دهم مقررات ملی ساختمان و AISC 360)
"""

from __future__ import annotations

import py_compile
import re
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
    bak = p.with_suffix(p.suffix + ".uifix.bak")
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


HELPER_3D_COMBO_JS = """  function _render3DForSelectedCombo(grp) {
    const combos = grp.member_combos || [];
    const cSel = $('selSimple3DCombo');
    const idx = cSel ? parseInt(cSel.value, 10) : -1;
    let viewGrp = grp;
    if (idx >= 0 && idx < combos.length) {
      const c = combos[idx];
      const dr = {
        ...(grp.design_result || {}),
        beam_section: c.beam_section,
        support_kind: c.support_kind,
        support_section: c.support_section,
        beam_dims: c.beam_dims,
        support_dims: c.support_dims,
      };
      viewGrp = {
        ...grp,
        beam_section: c.beam_section,
        support_kind: c.support_kind,
        is_coped_top: c.is_coped_top,
        design_result: dr,
        _previewCombo: c,
      };
    }
    const svgHtml = drawSimpleConnectionSVG(viewGrp);
    if (window.Simple3D && typeof window.Simple3D.show === 'function') {
      window.Simple3D.show('simpleConnViewBox', viewGrp, svgHtml);
    } else if (typeof ThreeViewers !== 'undefined' && typeof ThreeViewers.show2DZoomable === 'function') {
      ThreeViewers.show2DZoomable('simpleConnViewBox', svgHtml);
    } else if ($('simpleConnViewBox')) {
      $('simpleConnViewBox').innerHTML = svgHtml;
    }
  }

  function onChange3DCombo() {
    const grp = st.types.find((t) => t.type_id === st.selectedTypeId);
    if (grp) _render3DForSelectedCombo(grp);
  }
"""


def _fix_simple_ui(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    # ۱) حذف نسخه اشتباهیِ _render3DForSelectedCombo و onChange3DCombo از داخل _collectConfig()
    pat_wrong = re.compile(
        r"    function _render3DForSelectedCombo\(grp\) \{[\s\S]*?  function onChange3DCombo\(\) \{[\s\S]*?  \}\n\n  return \{",
        re.MULTILINE,
    )
    if pat_wrong.search(text):
        text = pat_wrong.sub("    return {", text, count=1)
        notes.append("removed misplaced _render3DForSelectedCombo & onChange3DCombo from inside _collectConfig()")

    # ۲) قرار دادن تمیز در سطح اصلی ماژول، دقیقاً پیش از return نهایی IIFE (`  return {\n    runDesign,`)
    if "\n  function _render3DForSelectedCombo(grp) {" not in text:
        anchor_final = "\n  return {\n    runDesign,"
        if anchor_final in text:
            text = text.replace(anchor_final, "\n" + HELPER_3D_COMBO_JS + anchor_final, 1)
            notes.append("placed _render3DForSelectedCombo & onChange3DCombo at module top-level before final export")

    # ۳) پاک‌سازی کامنت‌های مرجع کتابی
    replacements = [
        ("مطابق فصل ۱۵-۱۳ اصغری", "مطابق مبحث دهم مقررات ملی ساختمان و AISC 360"),
        ("(فصل ۱۵-۱۳ اصغری)", "(مبحث ۱۰ / AISC 360)"),
        ("در صورت نیاز مثل مثال ۱۵-۲۹", "در صورت نیاز به سخت‌کننده اتکایی جان"),
    ]
    for old, new in replacements:
        if old in text:
            text = text.replace(old, new)
            notes.append("cleaned comments in simple_ui.js")

    return text, list(dict.fromkeys(notes))


def _clean_html(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    reps = [
        ("(فصل ۱۵-۱۳ اصغری و مبحث ۱۰)", "(مبحث دهم مقررات ملی ساختمان و AISC 360)"),
        ("سپری مورب ورقی (مثال ۱۵-۲۶)", "سپری مورب ساخته‌شده از ورق"),
        ("کنترل‌های آیین‌نامه‌ای LRFD (اصغری / مبحث ۱۰)", "کنترل‌های آیین‌نامه‌ای LRFD (مبحث ۱۰ / AISC 360)"),
        ("(اصغری / مبحث ۱۰)", "(مبحث ۱۰ / AISC 360)"),
        ("اصغری", "مبحث ۱۰ / AISC 360"),
    ]
    for old, new in reps:
        if old in text:
            text = text.replace(old, new)
            notes.append("cleaned UI labels in index.html")
    return text, list(dict.fromkeys(notes))


def _clean_simple_welded(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    reps = [
        ("حفظ رفتار مفصلی (اصغری / مبحث ۱۰)", "حفظ رفتار مفصلی (مبحث ۱۰ / AISC 360)"),
        ('"10-2-9-4 / 15-13-1"', '"10-2-9-4 / AISC J4"'),
        ('"10-2-9-2 / 15-13-1"', '"10-2-9-2 / AISC J2"'),
        ('"10-2-9-4 / 15-13-2"', '"10-2-9-4 / AISC J4"'),
        ('"10-2-9-2 / 15-13-2"', '"10-2-9-2 / AISC J2"'),
        ('"10-2-9-4 / 15-13-3"', '"10-2-9-4 / AISC J4"'),
        ('"10-2-9-2 / 15-13-3"', '"10-2-9-2 / AISC J2"'),
        ('"10-2-9-4 / 15-144"', '"10-2-9-4 / AISC J4.3"'),
        ('"10-2-9-2 / 15-145"', '"10-2-9-2 / AISC Part 10"'),
        ('"10-2-9-2 / 15-26"', '"10-2-9-2 / AISC J2"'),
        ('"15-13-4"', '"10-2-9-10 / AISC Part 10"'),
        ('"10-2-9-4 / 15-13-4"', '"10-2-9-4 / AISC Part 10"'),
        ('"10-2-9-2 / 15-162"', '"10-2-9-2 / AISC Part 10"'),
        ('"15-163"', '"جدول 10-2-2-1 / AISC B4.1"'),
        ('"10-2-9-8 / 15-13-5"', '"10-2-9-8 / AISC J7"'),
        ('"10-2-9-2 / 15-173"', '"10-2-9-2 / AISC Part 10"'),
        ('"10-2-9-8 / 15-29"', '"10-2-9-8 / AISC J10.8"'),
        ("فصل ۱۵-۱۳ کتاب مهندس اصغری (AISC 360)", "آیین‌نامه AISC 360 (Part 10)"),
        ("کتاب اصغری", "AISC 360"),
        ("مثال‌های اصغری", "AISC 360"),
        ("بخش ۱۵-۱۳-۱ اصغری", "AISC 360 Part 10"),
        ("بخش ۱۵-۱۳-۲ اصغری", "AISC 360 Part 10"),
        ("بخش ۱۵-۱۳-۳ اصغری", "AISC 360 Part 10"),
        ("بخش ۱۵-۱۳-۴ اصغری", "AISC 360 Part 10"),
        ("بخش ۱۵-۱۳-۵ اصغری", "AISC 360 Part 10"),
        ("بخش‌های ۱۵-۱۳-۴ و ۱۵-۱۳-۵ اصغری", "بند ۱۰-۲-۹-۱۰ مبحث ۱۰ و AISC J10"),
        ("رابطه ۱۵-۱۴۴ اصغری", "بند ۱۰-۲-۹-۴ مبحث ۱۰ / AISC J4.3"),
        ("مثال ۱۵-۲۳ اصغری", "AISC 360"),
        ("مثال ۱۵-۲۵ اصغری", "AISC 360 Part 10"),
        ("مثال ۱۵-۲۹ اصغری", "بند ۱۰-۲-۹-۸ / AISC J10.8"),
        ("مثال ۱۵-۲۶", "اتصال مورب AISC"),
        ("مثال ۱۵-۲۷", "AISC Manual"),
        ("مثال ۱۵-۲۴", "تحلیل تنش رئوس خط جوش"),
        ("مثال ۱۵-۲۵", "کنترل فلز پایه جان سپری"),
        ("مثال ۱۵-۲۹", "کنترل سخت‌کننده اتکایی جان تیر"),
        ("مثال ۱۵-۲۳", "AISC 360"),
        ("اصغری", "AISC 360"),
    ]
    for old, new in reps:
        if old in text:
            text = text.replace(old, new)
            notes.append("replaced textbook refs with official code clauses (Mabhas 10 / AISC 360)")
    return text, list(dict.fromkeys(notes))


def _clean_other(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    reps = [
        ("فصل ۱۵-۱۳ کتاب مهندس اصغری و فصل ۱۰-۳ مبحث دهم", "آیین‌نامه AISC 360 و مبحث دهم مقررات ملی ساختمان"),
        ("(مطابق ایده مثال ۱۵-۲۹ اصغری)", "(بر اساس حداقل ظرفیت برشی و خمشی تیر)"),
        ("(عین مثال ۱۵-۲۹ اصغری!)", "(ظرفیت خمشی تیر دوسر مفصل)"),
        ("(در صورت نیاز مثل مثال ۱۵-۲۹ اصغری!)", "(در صورت نیاز به سخت‌کننده اتکایی جان تیر)"),
        ("اصغری", "AISC 360"),
    ]
    for old, new in reps:
        if old in text:
            text = text.replace(old, new)
            notes.append("cleaned comments")
    return text, list(dict.fromkeys(notes))


def main() -> None:
    print("=" * 80)
    print("رفع باگ دکمه طراحی مفصلی (SimpleUI) + جایگزینی ارجاعات کتابی با بندهای رسمی مبحث ۱۰ و AISC 360")
    print("=" * 80)
    _patch("ui_web/assets/simple_ui.js", _fix_simple_ui, check_python=False)
    _patch("ui_web/assets/index.html", _clean_html, check_python=False)
    _patch("design/simple_welded.py", _clean_simple_welded, check_python=True)
    _patch("grouping/simple_typifier.py", _clean_other, check_python=True)
    _patch("ui_web/assets/simple_3d.js", _clean_other, check_python=False)
    print("=" * 80)
    print("✔ تمام شد! حالا 'python main.py' را اجرا کنید.")


if __name__ == "__main__":
    main()
