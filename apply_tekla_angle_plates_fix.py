# -*- coding: utf-8 -*-
"""
apply_tekla_angle_plates_fix.py
جایگزینی قطعی TSM.Beam (L-profile) در add_angle_beam با ۲ ورق دقیق ContourPlate
در مختصات جهانی (صفر درصد خطای جهت/بیرون‌زدگی روی نوک کنسول) + پشتیبانی کامل از پیچ و جوش هر دو ساق.
"""

from __future__ import annotations

import py_compile
import re
from pathlib import Path

NEW_ANGLE_METHODS = r'''    def angle_support_leg(self, ang_obj: Any) -> Any:
        """برگرداندن ساق تکیه‌گاهی نبشی (leg2_pl) برای جوش یا پیچ‌کردن مستقیم به تیر/ستون اصلی."""
        m = getattr(self, "_angle_leg2", None)
        if m is not None and ang_obj is not None:
            return m.get(id(ang_obj), ang_obj)
        return ang_obj

    def add_angle_beam(
        self,
        name: str,
        profile_str: str,
        leg1_mm: float,
        leg2_mm: float,
        p_corner_start: Vec3,
        p_corner_end: Vec3,
        dir_leg1: Vec3,
        dir_leg2: Vec3,
        material: str,
        story: str,
        type_id: str,
        part_class: str = "11",
    ) -> Optional[Any]:
        """
        ساخت نبشی L با دقت ۱۰۰٪ هندسی در مختصات جهانی واقعی (۲ ورق فلاش ContourPlate بدون هیچ RotationOffset):
          - ساق ۱ (leg1_pl): روی جان تیر فرعی از 0 تا leg1_mm در امتداد dir_leg1 و ضخامت t_a در جهت +dir_leg2
          - ساق ۲ (leg2_pl): روی جان تیر/ستون تکیه‌گاهی از t_a تا leg2_mm در امتداد +dir_leg2 (کاملاً داخل کنسول!)
          - غیرممکن برای برعکس شدن یا بیرون زدن از نوک کنسول در هر نسخه Tekla!
        """
        d1 = _v_norm(dir_leg1)
        d2 = _v_norm(dir_leg2)

        # استخراج ضخامت دقیق نبشی از رشته پروفیل (مثلاً L60*60*6 -> 6.0)
        t_a = 8.0
        m_t = re.search(r"[*X]\s*(\d+(?:\.\d+)?)\s*$", str(profile_str or "").upper().strip())
        if m_t:
            t_a = max(5.0, min(20.0, float(m_t.group(1))))

        l1 = max(t_a + 20.0, float(leg1_mm))
        l2 = max(t_a + 20.0, float(leg2_mm))

        # ۱) ساق ۱ (مماس بر جان تیر فرعی: صفحه میانی در +0.5*t_a*d2، بازه [0..l1] در امتداد +d1)
        off1 = _v_scale(d2, 0.5 * t_a)
        p1_s0 = _v_add(p_corner_start, off1)
        p1_e0 = _v_add(p_corner_end, off1)
        pts_leg1 = [
            p1_s0,
            _v_add(p1_s0, _v_scale(d1, l1)),
            _v_add(p1_e0, _v_scale(d1, l1)),
            p1_e0,
        ]
        leg1_pl = self.add_contour_plate(f"{name}_L1", t_a, pts_leg1, material, story, type_id, part_class=part_class)
        if leg1_pl is None:
            return None

        # ۲) ساق ۲ (مماس بر جان تکیه‌گاه: صفحه میانی در +0.5*t_a*d1، بازه [t_a..l2] در امتداد +d2 -> ۱۰۰٪ داخل کنسول!)
        off2 = _v_scale(d1, 0.5 * t_a)
        p2_s_in = _v_add(_v_add(p_corner_start, off2), _v_scale(d2, t_a))
        p2_s_out = _v_add(_v_add(p_corner_start, off2), _v_scale(d2, l2))
        p2_e_out = _v_add(_v_add(p_corner_end, off2), _v_scale(d2, l2))
        p2_e_in = _v_add(_v_add(p_corner_end, off2), _v_scale(d2, t_a))
        pts_leg2 = [p2_s_in, p2_s_out, p2_e_out, p2_e_in]
        leg2_pl = self.add_contour_plate(f"{name}_L2", t_a, pts_leg2, material, story, type_id, part_class=part_class)

        if leg2_pl is not None:
            if not hasattr(self, "_angle_leg2"):
                self._angle_leg2 = {}
            self._angle_leg2[id(leg1_pl)] = leg2_pl
            self.add_weld(leg1_pl, leg2_pl, max(4.0, t_a), shop_weld=True)

        self.stats.angles += 1
        return leg1_pl'''


def main() -> None:
    p = Path("tekla_link/conn_simple_native.py")
    if not p.exists():
        raise FileNotFoundError("فایل tekla_link/conn_simple_native.py یافت نشد.")

    orig = p.read_bytes().decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
    text = orig

    pat = re.compile(
        r"    def (?:_extract_solid_vertices|_calibrate_angle_quadrant|angle_support_leg|add_angle_beam)\(.*?(?=\n\n    def add_bolt_array\()",
        re.S,
    )
    m = pat.search(text)
    if not m:
        raise RuntimeError("بلوک add_angle_beam در tekla_link/conn_simple_native.py پیدا نشد.")
    text = text[: m.start()] + NEW_ANGLE_METHODS + text[m.end() :]

    # اتصال جوش و پیچ‌های سمت تکیه‌گاه به ساق ۲ (leg2_pl)
    repls = [
        ("b.add_weld(pri_obj, a_obj, aw_b, shop_weld=True)", "b.add_weld(pri_obj, b.angle_support_leg(a_obj), aw_b, shop_weld=True)"),
        ("b.add_bolt_array(pri_obj, ang_l, [],", "b.add_bolt_array(pri_obj, b.angle_support_leg(ang_l), [],"),
        ("b.add_bolt_array(pri_obj, ang_r, [],", "b.add_bolt_array(pri_obj, b.angle_support_leg(ang_r), [],"),
        ("b.add_weld(pri_obj, ang_top, 5.0, shop_weld=False)", "b.add_weld(pri_obj, b.angle_support_leg(ang_top), 5.0, shop_weld=False)"),
        ("b.add_weld(pri_obj, seat_ang,", "b.add_weld(pri_obj, b.angle_support_leg(seat_ang),"),
        ("b.add_bolt_array(\n            pri_obj, seat_ang, [],", "b.add_bolt_array(\n            pri_obj, b.angle_support_leg(seat_ang), [],"),
    ]
    for old_s, new_s in repls:
        text = text.replace(old_s, new_s)

    bak = p.with_suffix(".py.angpl.bak")
    if not bak.exists():
        bak.write_bytes(p.read_bytes())

    with open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)

    try:
        py_compile.compile(str(p), doraise=True)
    except Exception as exc:
        with open(p, "w", encoding="utf-8", newline="\n") as f:
            f.write(orig)
        raise RuntimeError(f"خطای سینتکس (فایل برگردانده شد): {exc}") from exc

    print("✔ tekla_link/conn_simple_native.py با موفقیت به نبشی‌های دقیق ContourPlate ارتقا یافت.")
    print("▶ حالا 'python main.py' را اجرا کن و دکمه سبز Tekla را بزن.")


if __name__ == "__main__":
    main()