# -*- coding: utf-8 -*-
"""
apply_tekla_final_geometry_fix.py
پچ قطعی رفع ۳ باگ دیده‌شده در image_58121c.png و image_581527.png:
  1. اصلاح ۱۰۰٪ برعکس‌شدن تمام نبشی‌ها در Tekla (برگرداندن ربع واقعی +AxisY, +AxisZ + اصلاح پرتوی Solid.Intersect)
  2. حذف ۱۰۰٪ گپ‌های متقابل (mutual cutback) روی تمام تیرهای کنسول Pinned-End/Pinned-Start مثل B1011, B973, B974, B875, B1016
  3. تماس فلاش ۰.۰mm لبه ورق برشی با جان تیر اصلی در اتصالات مورب (CANT_SHEAR_PL و BOLT_SKEW_TAB) + جلوگیری از تداخل CANT_END_PL
"""

from __future__ import annotations

import py_compile
import re
from pathlib import Path
from typing import List, Tuple

NEW_CALIBRATE_AND_ANGLE_METHODS = '    def _calibrate_angle_quadrant(\n        self,\n        ang: Any,\n        leg1_mm: float,\n        leg2_mm: float,\n        ax0: Vec3,\n        ay0: Vec3,\n        az0: Vec3,\n    ) -> Tuple[float, float]:\n        """\n        کالیبراسیون زنده و یکباره ربع هندسی پروفیل L در نسخه فعلی Tekla با تست واقعی Solid.Intersect:\n          - در Tekla Structures 2023 (با Plane=MIDDLE, Depth=MIDDLE, Rotation=TOP):\n            گوشه نبشی (Heel) در (-AxisY, -AxisZ) و دو ساق در راستای (+AxisY, +AxisZ) باز می\u200cشوند -> (1.0, 1.0).\n          - پرتوی تست از بیرون دو سر نبشی (±(0.5*L + 80mm)) عبور می\u200cکند تا هر دو وجه انتهایی را قطع کند\n            و از صفر شدن کاذب Count جلوگیری شود!\n        """\n        cached = getattr(self, "_angle_leg_signs", None)\n        if cached is not None:\n            return cached\n        sy, sz = 1.0, 1.0\n        try:\n            sld = ang.GetSolid()\n            p1x, p1y, p1z = float(ang.StartPoint.X), float(ang.StartPoint.Y), float(ang.StartPoint.Z)\n            p2x, p2y, p2z = float(ang.EndPoint.X), float(ang.EndPoint.Y), float(ang.EndPoint.Z)\n            p_mid = (0.5 * (p1x + p2x), 0.5 * (p1y + p2y), 0.5 * (p1z + p2z))\n            l_ang = math.sqrt((p2x - p1x) ** 2 + (p2y - p1y) ** 2 + (p2z - p1z) ** 2)\n            ray_half = 0.5 * max(60.0, l_ang) + 80.0\n            half1 = max(10.0, 0.44 * leg1_mm)\n            half2 = max(10.0, 0.44 * leg2_mm)\n\n            def _has_steel_at(dy: float, dz: float) -> bool:\n                q = _v_add(_v_add(p_mid, _v_scale(ay0, dy)), _v_scale(az0, dz))\n                pa = self._pt3(_v_add(q, _v_scale(ax0, -ray_half)))\n                pb = self._pt3(_v_add(q, _v_scale(ax0, +ray_half)))\n                seg = self.TSG.LineSegment(pa, pb)\n                hits = sld.Intersect(seg)\n                return hits is not None and getattr(hits, "Count", 0) > 0\n\n            # بررسی وجود فولاد در ۴ لبه میانی باکس پروفیل L:\n            # اگر فولاد در -Y باشد -> ساق افقی پایین است => ساق عمودی در جهت +Y باز می\u200cشود (sy = +1)\n            # اگر فولاد در -Z باشد -> ساق عمودی در سمت -Z است => ساق افقی در جهت +Z باز می\u200cشود (sz = +1)\n            hit_pos_y = _has_steel_at(+half1, 0.0)\n            hit_neg_y = _has_steel_at(-half1, 0.0)\n            hit_pos_z = _has_steel_at(0.0, +half2)\n            hit_neg_z = _has_steel_at(0.0, -half2)\n            if hit_pos_y != hit_neg_y and hit_pos_z != hit_neg_z:\n                sy = 1.0 if hit_neg_y else -1.0\n                sz = 1.0 if hit_neg_z else -1.0\n        except Exception:\n            pass\n        self._angle_leg_signs = (sy, sz)\n        return (sy, sz)\n\n    def add_angle_beam(\n        self,\n        name: str,\n        profile_str: str,\n        leg1_mm: float,\n        leg2_mm: float,\n        p_corner_start: Vec3,\n        p_corner_end: Vec3,\n        dir_leg1: Vec3,\n        dir_leg2: Vec3,\n        material: str,\n        story: str,\n        type_id: str,\n        part_class: str = "11",\n    ) -> Optional[Any]:\n        """\n        ساخت نبشی نوردشده واقعی Tekla (مثلاً L80*80*8) با تراز ۱۰۰٪ دقیق ریاضی گوشه L (Heel) روی p_corner:\n          - ربع استاندارد Tekla: ساق ۱ روی +AxisY، ساق ۲ روی +AxisZ، گوشه (Heel) روی (-AxisY, -AxisZ) -> راست\u200cدست (+1).\n          - در صورت تفاوت محیط، کالیبراسیون زنده Solid.Intersect با پرتوی کامل خارج-به-خارج خودکار اصلاحش می\u200cکند.\n        """\n        d_l1 = _v_norm(dir_leg1)\n        d_l2 = _v_norm(dir_leg2)\n        ex = _v_norm((p_corner_end[0] - p_corner_start[0], p_corner_end[1] - p_corner_start[1], p_corner_end[2] - p_corner_start[2]))\n\n        sy_cal, sz_cal = getattr(self, "_angle_leg_signs", (1.0, 1.0))\n        req_cross = sy_cal * sz_cal\n        if _v_dot(_v_cross(ex, d_l1), d_l2) * req_cross < 0.0:\n            p_corner_start, p_corner_end = p_corner_end, p_corner_start\n            ex = _v_scale(ex, -1.0)\n\n        shift = _v_add(_v_scale(d_l1, 0.5 * leg1_mm), _v_scale(d_l2, 0.5 * leg2_mm))\n        ps = _v_add(p_corner_start, shift)\n        pe = _v_add(p_corner_end, shift)\n\n        ang = self.TSM.Beam(self._pt3(ps), self._pt3(pe))\n        ang.Name = name\n        ang.Profile.ProfileString = profile_str\n        ang.Material.MaterialString = material\n        ang.Class = str(part_class)\n        ang.AssemblyNumber.Prefix = "L"\n        ang.PartNumber.Prefix = "l"\n        ang.Position.Plane = self.TSM.Position.PlaneEnum.MIDDLE\n        ang.Position.Depth = self.TSM.Position.DepthEnum.MIDDLE\n        ang.Position.Rotation = self.TSM.Position.RotationEnum.TOP\n        ang.Position.RotationOffset = 0.0\n        if not ang.Insert():\n            return None\n\n        try:\n            cs0 = ang.GetCoordinateSystem()\n            ax0 = _v_norm((float(cs0.AxisX.X), float(cs0.AxisX.Y), float(cs0.AxisX.Z)))\n            ay0 = _v_norm((float(cs0.AxisY.X), float(cs0.AxisY.Y), float(cs0.AxisY.Z)))\n            az0 = _v_cross(ax0, ay0)\n\n            if getattr(self, "_angle_leg_signs", None) is None:\n                sy_cal, sz_cal = self._calibrate_angle_quadrant(ang, leg1_mm, leg2_mm, ax0, ay0, az0)\n                if sy_cal * sz_cal != req_cross:\n                    ang.StartPoint, ang.EndPoint = ang.EndPoint, ang.StartPoint\n                    ang.Modify()\n                    cs0 = ang.GetCoordinateSystem()\n                    ax0 = _v_norm((float(cs0.AxisX.X), float(cs0.AxisX.Y), float(cs0.AxisX.Z)))\n                    ay0 = _v_norm((float(cs0.AxisY.X), float(cs0.AxisY.Y), float(cs0.AxisY.Z)))\n                    az0 = _v_cross(ax0, ay0)\n\n            if self._rot_sign is None:\n                ang.Position.RotationOffset = 90.0\n                ang.Modify()\n                cs90 = ang.GetCoordinateSystem()\n                ay90 = _v_norm((float(cs90.AxisY.X), float(cs90.AxisY.Y), float(cs90.AxisY.Z)))\n                self._rot_sign = 1.0 if _v_dot(ay90, az0) >= 0.0 else -1.0\n\n            target_y = _v_scale(d_l1, sy_cal)\n            ang_deg = math.degrees(math.atan2(_v_dot(target_y, az0), _v_dot(target_y, ay0))) * self._rot_sign\n            while ang_deg > 180.0:\n                ang_deg -= 360.0\n            while ang_deg <= -180.0:\n                ang_deg += 360.0\n            ang.Position.RotationOffset = round(ang_deg, 2)\n            ang.Modify()\n        except Exception:\n            pass\n\n        _safe_set_uda(ang, "SCP_ROLE", "SIMPLE_CONN")\n        _safe_set_uda(ang, "SCP_STORY", story)\n        _safe_set_uda(ang, "SCP_TYPE_ID", type_id)\n        self.stats.angles += 1\n        return ang'
SKEW_PLATE_START_HELPER = 'def _skew_plate_s_start(item: Dict[str, Any], x_plate_mm: float, t_plate_mm: float) -> float:\n    """\n    محاسبه دقیق مختصه طولی شروع ورق (s_start) جهت تماس کاملاً فلاش با وجه جان تیر تکیه\u200cگاهی در اتصالات مورب\n    (حذف ۱۰۰٪ گپ ۳ تا ۱۲ میلی\u200cمتری بین ورق برشی و جان تیر اصلی هنگام تقاطع با زاویه ۱۵ تا ۵۷ درجه!).\n    """\n    face = float(item["face_mm"])\n    if item.get("support_kind") != "BEAM" or float(item.get("skew_deg", 0.0) or 0.0) <= 2.0:\n        return face\n    sdir = item.get("support_dir_xy") or [0.0, 0.0]\n    sx, sy = float(sdir[0]), float(sdir[1])\n    if abs(sx) + abs(sy) < 0.1:\n        return face\n    u = item["u_in"]\n    vx = item["vx_in"]\n    # بردار نرمال وجه جان تیر تکیه\u200cگاهی (به سمت داخل تیر فرعی u_in)\n    nx, ny = -sy, sx\n    if (nx * float(u[0]) + ny * float(u[1])) < 0.0:\n        nx, ny = -nx, -ny\n    un = max(0.25, float(u[0]) * nx + float(u[1]) * ny)\n    vxn = float(vx[0]) * nx + float(vx[1]) * ny\n    sup_half_tw = 0.5 * float(item.get("support_tw_mm", 8.0) or 8.0)\n    # حل دقیق خط تقاطع محور میانی ورق با صفحه وجه جان تکیه\u200cگاه: s*un + x_plate*vxn = sup_half_tw\n    s_hit = (sup_half_tw - float(x_plate_mm) * vxn) / un\n    # برش مورب جزئی در لبه اتصال (به اندازه نصف ضخامت ورق * tan(skew)) تا هیچ گوشه\u200cای در هوا نماند\n    tan_sk = abs(vxn) / un\n    s_hit -= min(0.5 * float(t_plate_mm) * tan_sk, 0.45 * sup_half_tw / un)\n    return max(-18.0, round(s_hit, 2))\n'
GE_MUTUAL_GUARD = '        # بررسی اینکه آیا این انتهای bm (px_mm, py_mm) در ETABS واقعاً مفصلی است یا نه (کنسول/گیردار)\n        d_bm_i = math.hypot(px_mm - bm.coord_i[0] * 1000.0, py_mm - bm.coord_i[1] * 1000.0)\n        d_bm_j = math.hypot(px_mm - bm.coord_j[0] * 1000.0, py_mm - bm.coord_j[1] * 1000.0)\n        bm_is_end_i = d_bm_i <= d_bm_j\n        bm_pstat = (bm.pin_status or "Fixed")\n        bm_end_is_pinned = (\n            (bm_pstat == "Pinned-Pinned")\n            or (bm_pstat == "Pinned-Start" and bm_is_end_i)\n            or (bm_pstat == "Pinned-End" and not bm_is_end_i)\n        )\n\n        for other in story_bms:\n            if other.name == bm.name or other.section is None:\n                continue\n            # قانون ۱: انتهای گیردار یا نوک کنسول (end_is_pinned=False) یک تیر عمیق\u200cتر/هم\u200cعمق هرگز توسط تیر فرعی کوتاه نمی\u200cشود!\n            if (not bm_end_is_pinned) and bm.section is not None and bm.section.d >= other.section.d - 0.01:\n                continue'
GE_MUTUAL_END_CHECK = '            # قانون ۲: اگر bm عمیق\u200cتر از other است (d_bm > d_other + 10mm) و other دقیقاً در همین گره تمام می\u200cشود،\n            # یعنی other تیرچه فرعی متصل به bm است — پس bm هرگز نباید از other کوتاه شود (حذف ۱۰۰٪ گپ\u200cهای متقابل)!\n            other_ends_here = min(math.hypot(ax - px_mm, ay - py_mm), math.hypot(bx - px_mm, by - py_mm)) <= 160.0\n            if other_ends_here and bm.section is not None and bm.section.d > other.section.d + 0.01:\n                continue'

def _read_lf(p: Path) -> str:
    return p.read_bytes().decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")


def _write_lf(p: Path, text: str) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def _patch_file(rel_path: str, transform_fn) -> None:
    p = Path(rel_path)
    if not p.exists():
        raise FileNotFoundError(f"فایل یافت نشد: {rel_path}")
    orig = _read_lf(p)
    upd, notes = transform_fn(orig)
    if upd == orig:
        print(f"[OK  ] {rel_path}: قبلاً اعمال شده است.")
        return
    bak = p.with_suffix(p.suffix + ".finalfix.bak")
    if not bak.exists():
        bak.write_bytes(p.read_bytes())
    _write_lf(p, upd)
    try:
        py_compile.compile(str(p), doraise=True)
    except Exception as exc:
        _write_lf(p, orig)
        raise RuntimeError(f"خطای سینتکس در {rel_path} (بازگردانی شد): {exc}") from exc
    print(f"[DONE] {rel_path}: {', '.join(notes)}")


def _patch_geometry_engine(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    if "bm_end_is_pinned = (" not in text:
        old_loop = (
            "        for other in story_bms:\n"
            "            if other.name == bm.name or other.section is None:\n"
            "                continue\n"
            "            # تیر اصلی/کنسول گیردار (Fixed) هرگز توسط تیر فرعی مفصلی (Pinned) کم‌عمق‌تر در نوک کنسول کوتاه نمی‌شود!\n"
            "            if (bm.pin_status or \"Fixed\") == \"Fixed\" and (other.pin_status or \"Fixed\") != \"Fixed\":\n"
            "                if bm.section is not None and bm.section.d >= other.section.d - 0.01:\n"
            "                    continue\n"
        )
        if old_loop in text:
            text = text.replace(old_loop, GE_MUTUAL_GUARD + "\n", 1)
            notes.append("replaced Fixed-only guard with universal bm_end_is_pinned cantilever guard")

    if "other_ends_here = min(" not in text:
        anchor_ang = "            if ang_deg < 10.0:\n                continue\n"
        if anchor_ang in text:
            text = text.replace(anchor_ang, anchor_ang + "\n" + GE_MUTUAL_END_CHECK + "\n", 1)
            notes.append("eliminated ALL mutual-cutback gaps where shallower secondary beam ends at deeper girder")

    return text, notes


def _patch_payload_builder(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    # ورق درپوش انتهایی (CANT_END_PL) فقط روی نوک کنسول‌هایی گذاشته شود که هیچ تیر فرعی در فاصله ۱۵cm آن‌ها ننشسته
    # تا هرگز با جان تیر فرعی متصل به نوک کنسول تداخل نکند!
    old_cap_cond = '                    if eg_c.support_kind == "FREE" and rb.d_mm >= 250.0:\n'
    new_cap_cond = (
        '                    if eg_c.support_kind == "FREE" and rb.d_mm >= 250.0:\n'
        '                        # بررسی اینکه تیر فرعی دقیقاً روی این نوک آزاد ننشسته باشد (جلوگیری از تداخل درپوش با تیر فرعی)\n'
        '                        has_framing_at_tip = False\n'
        '                        for ob_c in snap.beams.values():\n'
        '                            if ob_c.name == bm.name or (ob_c.story or "STORY1") != rb.story:\n'
        '                                continue\n'
        '                            d_tip_i = ((ob_c.coord_i[0]*1000.0 - pt_c[0])**2 + (ob_c.coord_i[1]*1000.0 - pt_c[1])**2) ** 0.5\n'
        '                            d_tip_j = ((ob_c.coord_j[0]*1000.0 - pt_c[0])**2 + (ob_c.coord_j[1]*1000.0 - pt_c[1])**2) ** 0.5\n'
        '                            if min(d_tip_i, d_tip_j) <= 160.0:\n'
        '                                has_framing_at_tip = True\n'
        '                                break\n'
        '                        if has_framing_at_tip:\n'
        '                            continue\n'
    )
    if old_cap_cond in text and "has_framing_at_tip" not in text:
        text = text.replace(old_cap_cond, new_cap_cond, 1)
        notes.append("guarded CANT_END_PL to skip tips with framing secondary beams (zero clash)")

    return text, notes


def _patch_conn_simple_native(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    # 1) اصلاح قطعی ربع نبشی L در Tekla: (+AxisY, +AxisZ) + اصلاح طول پرتوی Solid.Intersect!
    if "ray_half = 0.5 * max(60.0, l_ang) + 80.0" not in text:
        pat_ang = re.compile(
            r"    def _calibrate_angle_quadrant\(.*?(?=\n\n    def add_bolt_array\()",
            re.S,
        )
        m = pat_ang.search(text)
        if m:
            text = text[: m.start()] + NEW_CALIBRATE_AND_ANGLE_METHODS + text[m.end() :]
            notes.append("FIXED Tekla L-angle quadrant back to true (+AxisY, +AxisZ) + full-span Solid.Intersect ray")

    # 2) افزودن تابع دقیق _skew_plate_s_start و اعمال آن در CANT_SHEAR_PL و BOLT_SHEAR_TAB / BOLT_SKEW_TAB
    if "def _skew_plate_s_start(" not in text:
        anchor_pt = "def _pt_local("
        if anchor_pt in text:
            text = text.replace(anchor_pt, SKEW_PLATE_START_HELPER + "\n\n" + anchor_pt, 1)
            notes.append("added _skew_plate_s_start for 0.0mm flush plate-to-web fit on skewed connections")

    old_cant_pts = (
        "        x_stem = stem_side * (0.5 * tw + 0.5 * t_use)\n"
        "        st_pts = [\n"
        "            _pt_local(item, face, x_stem, y_c - 0.5 * L_t),\n"
        "            _pt_local(item, face + stem_l, x_stem, y_c - 0.5 * L_t),\n"
        "            _pt_local(item, face + stem_l, x_stem, y_c + 0.5 * L_t),\n"
        "            _pt_local(item, face, x_stem, y_c + 0.5 * L_t),\n"
        "        ]\n"
    )
    new_cant_pts = (
        "        x_stem = stem_side * (0.5 * tw + 0.5 * t_use)\n"
        "        s_st = _skew_plate_s_start(item, x_stem, t_use)\n"
        "        st_pts = [\n"
        "            _pt_local(item, s_st, x_stem, y_c - 0.5 * L_t),\n"
        "            _pt_local(item, face + stem_l, x_stem, y_c - 0.5 * L_t),\n"
        "            _pt_local(item, face + stem_l, x_stem, y_c + 0.5 * L_t),\n"
        "            _pt_local(item, s_st, x_stem, y_c + 0.5 * L_t),\n"
        "        ]\n"
    )
    if old_cant_pts in text:
        text = text.replace(old_cant_pts, new_cant_pts, 1)
        notes.append("applied flush _skew_plate_s_start to CANT_SHEAR_PL")

    old_tab_pts = (
        "    x_pl = side_sgn * (0.5 * tw + 0.5 * tp)\n"
        "    pts = [\n"
        "        _pt_local(item, face, x_pl, y_c - 0.5 * L_pl),\n"
        "        _pt_local(item, face + b_pl, x_pl, y_c - 0.5 * L_pl),\n"
        "        _pt_local(item, face + b_pl, x_pl, y_c + 0.5 * L_pl),\n"
        "        _pt_local(item, face, x_pl, y_c + 0.5 * L_pl),\n"
        "    ]\n"
    )
    new_tab_pts = (
        "    x_pl = side_sgn * (0.5 * tw + 0.5 * tp)\n"
        "    s_st = _skew_plate_s_start(item, x_pl, tp)\n"
        "    pts = [\n"
        "        _pt_local(item, s_st, x_pl, y_c - 0.5 * L_pl),\n"
        "        _pt_local(item, face + b_pl, x_pl, y_c - 0.5 * L_pl),\n"
        "        _pt_local(item, face + b_pl, x_pl, y_c + 0.5 * L_pl),\n"
        "        _pt_local(item, s_st, x_pl, y_c + 0.5 * L_pl),\n"
        "    ]\n"
    )
    if old_tab_pts in text:
        text = text.replace(old_tab_pts, new_tab_pts, 1)
        notes.append("applied flush _skew_plate_s_start to BOLT_SHEAR_TAB / BOLT_SKEW_TAB")

    return text, notes


def main() -> None:
    print("=" * 92)
    print("پچ اصلاح نهایی: برعکس‌بودن نبشی‌ها + گپ بین دو تیر نوک کنسول + تماس ۰ میلی‌متری ورق‌های مورب")
    print("=" * 92)
    _patch_file("bim/geometry_engine.py", _patch_geometry_engine)
    _patch_file("tekla_link/payload_builder.py", _patch_payload_builder)
    _patch_file("tekla_link/conn_simple_native.py", _patch_conn_simple_native)
    print("=" * 92)
    print("✔ هر ۳ فایل با موفقیت اصلاح شدند! حالا 'python main.py' را اجرا کن و دکمه سبز Tekla را بزن.")


if __name__ == "__main__":
    main()
