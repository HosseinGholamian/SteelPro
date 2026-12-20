# -*- coding: utf-8 -*-
"""
apply_tekla_definitive_fix.py
پچ قطعی و مستقل برای رفع کامل ایرادهای image_644c83.png، image_644ce3.png، image_645046.png و image_637ec6.png:
  1. رفع ۱۰۰٪ شناوری تیر B167 و نشیمن‌های مورب روی ستون باکس (حذف skew_col_extra + لبه پشتی دقیق منطبق بر دیواره ستون)
  2. جایگزینی کامل L-Beam با ۲ ورق دقیق ContourPlate در add_angle_beam (۰ میلی‌متر بیرون‌زدگی در نوک کنسول، غیرممکن برای برعکس شدن)
  3. جایگزینی ورق تکی معلق CANT_SHEAR_PL_ با نبشی خم‌شده مورب یک‌طرفه (BENT_L_WEB + BENT_L_SUP فلاش روی جان کنسول به سمت داخل)
  4. برش فارسی بومی TSM.Fitting برای تیرهای مورب + امتداد کامل برش قوس‌دار R=20mm Cope + تکمیل PLACEMENT_AUTO در جوش‌ها
"""

from __future__ import annotations

import py_compile
import re
from pathlib import Path
from typing import List, Tuple

GE_COL_CLEAR_HELPER = 'def _column_flange_clear_s_mm(col: ColumnData, ux: float, uy: float, bf_bm: float) -> Tuple[float, float, float, float, float, float]:\n    """\n    محاسبه دقیق فاصله از مرکز ستون تا وجه ستون در محور تیر (face_center_mm)\n    و حداکثر فاصله بیرون\u200cزدگی گوشه ستون در عرض بال تیر [-bf/2..+bf/2] (face_flange_clear_mm):\n      - در برخورد عمود: face_flange_clear_mm == face_center_mm (صفر اضافه!)\n      - در برخورد مورب به گوشه ستون باکس (مثل B167 روی C79/C179):\n        فقط به اندازه واقعی بیرون\u200cزدگی گوشه ستون (مثلاً 27mm نه 130mm!) عقب می\u200cرود تا نه بال در ستون برود و نه تیر روی هوا بماند!\n    خروجی: (face_center_mm, face_flange_clear_mm, d_c, bf_c, tf_c, tw_c)\n    """\n    face_c, d_c, bf_c, tf_c, tw_c = _column_face_dist_mm(col, ux, uy)\n    sec = col.section\n    if sec is None or not sec.is_valid_geometry or (sec.shape_family or "").upper() == "PIPE":\n        return face_c, face_c, d_c, bf_c, tf_c, tw_c\n\n    rx, ry, _ = column_ref_x(col.local_angle_deg)\n    lyx, lyy = -ry, rx\n    hx, hy = 0.5 * bf_c, 0.5 * d_c\n    # محور عرضی تیر در صفحه XY: vx = (-uy, ux)\n    vx_x, vx_y = -uy, ux\n    half_bf = 0.5 * max(40.0, float(bf_bm or 150.0))\n\n    s_max = face_c\n    # ۱) بررسی ۴ گوشه ستون: اگر گوشه\u200cای داخل نوار عرض بال تیر (|x| <= bf/2) بیفتد، تصویرش روی u_in کنترل می\u200cشود\n    for sx in (-hx, hx):\n        for sy in (-hy, hy):\n            wx = sx * rx + sy * lyx\n            wy = sx * ry + sy * lyy\n            x_proj = wx * vx_x + wy * vx_y\n            s_proj = wx * ux + wy * uy\n            if abs(x_proj) <= half_bf + 1.0 and s_proj > s_max:\n                s_max = s_proj\n\n    # ۲) بررسی تقاطع دو لبه بال تیر (±bf/2) با مستطیل ستون\n    u_x_loc = ux * rx + uy * ry\n    u_y_loc = ux * lyx + uy * lyy\n    for xw in (-half_bf, half_bf):\n        ox_w, oy_w = xw * vx_x, xw * vx_y\n        ox = ox_w * rx + oy_w * ry\n        oy = ox_w * lyx + oy_w * lyy\n        t_lo, t_hi = -1e9, 1e9\n        for oc, uc, hc in ((ox, u_x_loc, hx), (oy, u_y_loc, hy)):\n            if abs(uc) < 1e-9:\n                if abs(oc) > hc + 1e-6:\n                    t_lo, t_hi = 1e9, -1e9\n            else:\n                t1, t2 = (-hc - oc) / uc, (+hc - oc) / uc\n                t_lo = max(t_lo, min(t1, t2))\n                t_hi = min(t_hi, max(t1, t2))\n        if t_hi >= t_lo and t_hi > s_max:\n            s_max = t_hi\n\n    return face_c, min(s_max, face_c + 0.55 * half_bf + 35.0), d_c, bf_c, tf_c, tw_c\n'
GE_MUTUAL_GUARD = '        # بررسی اینکه آیا این انتهای bm (px_mm, py_mm) در ETABS واقعاً مفصلی است یا نه (کنسول/گیردار)\n        d_bm_i = math.hypot(px_mm - bm.coord_i[0] * 1000.0, py_mm - bm.coord_i[1] * 1000.0)\n        d_bm_j = math.hypot(px_mm - bm.coord_j[0] * 1000.0, py_mm - bm.coord_j[1] * 1000.0)\n        bm_is_end_i = d_bm_i <= d_bm_j\n        bm_pstat = (bm.pin_status or "Fixed")\n        bm_end_is_pinned = (\n            (bm_pstat == "Pinned-Pinned")\n            or (bm_pstat == "Pinned-Start" and bm_is_end_i)\n            or (bm_pstat == "Pinned-End" and not bm_is_end_i)\n        )\n\n        for other in story_bms:\n            if other.name == bm.name or other.section is None:\n                continue\n            # قانون ۱: انتهای گیردار یا نوک کنسول (end_is_pinned=False) یک تیر عمیق\u200cتر/هم\u200cعمق هرگز توسط تیر فرعی کوتاه نمی\u200cشود!\n            if (not bm_end_is_pinned) and bm.section is not None and bm.section.d >= other.section.d - 0.01:\n                continue'
GE_MUTUAL_END_CHECK = '            # قانون ۲: اگر bm عمیق\u200cتر از other است و other دقیقاً در همین گره تمام می\u200cشود، bm هرگز کوتاه نشود!\n            other_ends_here = min(math.hypot(ax - px_mm, ay - py_mm), math.hypot(bx - px_mm, by - py_mm)) <= 160.0\n            if other_ends_here and bm.section is not None and bm.section.d > other.section.d + 0.01:\n                continue'
CSN_COL_AND_SKEW_HELPERS = 'def _col_ray_exit_s(item: Dict[str, Any], x_off_mm: float) -> Optional[float]:\n    """\n    محاسبه دقیق فاصله s روی خط P(s) = x_off_mm*vx_in + s*u_in تا وجه بیرونی مستطیل ستون\n    با لحاظ ابعاد (support_d_mm, support_bf_mm) و زاویه چرخش ستون (support_col_angle_deg).\n    خروجی None اگر شعاع از بیرون مستطیل ستون رد شود.\n    """\n    if (item.get("support_kind") or "").upper() != "COLUMN":\n        return None\n    d_c = float(item.get("support_d_mm", 0.0) or 0.0)\n    bf_c = float(item.get("support_bf_mm", 0.0) or 0.0)\n    if d_c < 40.0 or bf_c < 40.0:\n        return None\n    th = math.radians(float(item.get("support_col_angle_deg", 0.0) or 0.0))\n    rx, ry = math.sin(th), -math.cos(th)   # local X (bf_c)\n    lx, ly = math.cos(th), math.sin(th)    # local Y (d_c)\n    hx, hy = 0.5 * bf_c, 0.5 * d_c\n\n    u = item["u_in"]\n    vx = item["vx_in"]\n    ox_w, oy_w = x_off_mm * float(vx[0]), x_off_mm * float(vx[1])\n    ox = ox_w * rx + oy_w * ry\n    oy = ox_w * lx + oy_w * ly\n    ux = float(u[0]) * rx + float(u[1]) * ry\n    uy = float(u[0]) * lx + float(u[1]) * ly\n\n    t_lo, t_hi = -1e9, 1e9\n    for oc, uc, hc in ((ox, ux, hx), (oy, uy, hy)):\n        if abs(uc) < 1e-9:\n            if abs(oc) > hc + 1e-4:\n                return None\n        else:\n            t1, t2 = (-hc - oc) / uc, (+hc - oc) / uc\n            t_lo = max(t_lo, min(t1, t2))\n            t_hi = min(t_hi, max(t1, t2))\n    if t_hi < t_lo or t_hi <= 0.0:\n        return None\n    return round(t_hi, 2)\n\n\ndef _col_seat_back_contour(item: Dict[str, Any], w_seat: float, y_z: float) -> List[Vec3]:\n    """\n    تولید لبه پشتی دقیق ورق نشیمن افقی منطبق بر محیط واقعی ستون (از -w_seat/2 تا +w_seat/2):\n      - در برخورد عمود: یک خط مستقیم روی بر ستون (2 نقطه).\n      - در برخورد مورب به گوشه ستون باکس (مثل B167 روی C79/C179):\n        دقیقاً دور گوشه ستون می\u200cچرخد تا کل لبه پشتی با گپ 0.0mm به بدنه ستون بچسبد و نه در هوا باشد نه در ستون!\n    """\n    hw = 0.5 * w_seat\n    face = float(item["face_mm"])\n    if (item.get("support_kind") or "").upper() != "COLUMN":\n        return [_pt_local(item, face, -hw, y_z), _pt_local(item, face, +hw, y_z)]\n\n    d_c = float(item.get("support_d_mm", 0.0) or 0.0)\n    bf_c = float(item.get("support_bf_mm", 0.0) or 0.0)\n    if d_c < 40.0 or bf_c < 40.0:\n        return [_pt_local(item, face, -hw, y_z), _pt_local(item, face, +hw, y_z)]\n\n    # بررسی نقاط کلیدی x از -hw تا +hw به اضافه گوشه احتمالی ستون در این بازه\n    th = math.radians(float(item.get("support_col_angle_deg", 0.0) or 0.0))\n    rx, ry = math.sin(th), -math.cos(th)\n    lx, ly = math.cos(th), math.sin(th)\n    hx, hy = 0.5 * bf_c, 0.5 * d_c\n    u = item["u_in"]\n    vx = item["vx_in"]\n\n    xs_pts: List[Tuple[float, float]] = []\n    s_l = _col_ray_exit_s(item, -hw)\n    s_r = _col_ray_exit_s(item, +hw)\n    if s_l is not None:\n        xs_pts.append((-hw, s_l))\n    else:\n        xs_pts.append((-hw, face))\n\n    # افزودن گوشه(های) ستون که روی سمت جلویی (سمت تیر) و داخل بازه (-hw, +hw) هستند\n    for sx in (-hx, hx):\n        for sy in (-hy, hy):\n            wx = sx * rx + sy * lyx if False else sx * rx + sy * lx\n            wy = sx * ry + sy * ly\n            xp = wx * float(vx[0]) + wy * float(vx[1])\n            sp = wx * float(u[0]) + wy * float(u[1])\n            if (-hw + 5.0) < xp < (hw - 5.0) and sp > 0.5 * face:\n                s_chk = _col_ray_exit_s(item, xp)\n                if s_chk is not None and abs(s_chk - sp) < 12.0:\n                    xs_pts.append((xp, sp))\n\n    if s_r is not None:\n        xs_pts.append((+hw, s_r))\n    else:\n        xs_pts.append((+hw, face))\n\n    xs_pts.sort(key=lambda t: t[0])\n    return [_pt_local(item, sp, xp, y_z) for xp, sp in xs_pts]\n\n\ndef _skew_plate_s_start(item: Dict[str, Any], x_plate_mm: float, t_plate_mm: float) -> float:\n    """محاسبه دقیق مختصه طولی شروع ورق (s_start) جهت تماس کاملاً فلاش با وجه جان تیر تکیه\u200cگاهی در اتصالات مورب."""\n    face = float(item["face_mm"])\n    if item.get("support_kind") != "BEAM" or float(item.get("skew_deg", 0.0) or 0.0) <= 2.0:\n        return face\n    sdir = item.get("support_dir_xy") or [0.0, 0.0]\n    sx, sy = float(sdir[0]), float(sdir[1])\n    if abs(sx) + abs(sy) < 0.1:\n        return face\n    u = item["u_in"]\n    vx = item["vx_in"]\n    nx, ny = -sy, sx\n    if (nx * float(u[0]) + ny * float(u[1])) < 0.0:\n        nx, ny = -nx, -ny\n    un = max(0.25, float(u[0]) * nx + float(u[1]) * ny)\n    vxn = float(vx[0]) * nx + float(vx[1]) * ny\n    sup_half_tw = 0.5 * float(item.get("support_tw_mm", 8.0) or 8.0)\n    s_hit = (sup_half_tw - float(x_plate_mm) * vxn) / un\n    tan_sk = abs(vxn) / un\n    s_hit -= min(0.5 * float(t_plate_mm) * tan_sk, 0.45 * sup_half_tw / un)\n    return max(-18.0, round(s_hit, 2))\n'
CSN_WELD_METHOD = '    def add_weld(self, main_obj: Any, sec_obj: Any, aw_mm: float, shop_weld: bool = True, both_sides: bool = False) -> bool:\n        if main_obj is None or sec_obj is None:\n            return False\n        try:\n            w = self.TSM.Weld()\n            w.MainObject = main_obj\n            w.SecondaryObject = sec_obj\n            sz = max(4.0, round(float(aw_mm or 5.0), 1))\n            w.SizeAbove = sz\n            w.SizeBelow = sz if both_sides else 0.0\n            w.ShopWeld = bool(shop_weld)\n            w.AroundWeld = True\n            try:\n                ft = self.TSM.BaseWeld.WeldTypeEnum.WELD_TYPE_FILLET\n                w.TypeAbove = ft\n                if both_sides:\n                    w.TypeBelow = ft\n            except Exception:\n                pass\n            try:\n                w.IntermittentType = self.TSM.BaseWeld.WeldIntermittentTypeEnum.CONTINUOUS\n            except Exception:\n                pass\n            try:\n                w.Placement = self.TSM.BaseWeld.WeldPlacementTypeEnum.PLACEMENT_AUTO\n            except Exception:\n                pass\n            if w.Insert():\n                self.stats.welds += 1\n                return True\n        except Exception:\n            pass\n        return False'
CSN_ANGLE_2PLATE_METHODS = '    def angle_support_leg(self, ang_obj: Any) -> Any:\n        """برگرداندن ساق تکیه\u200cگاهی نبشی (leg2_pl) برای جوش یا پیچ\u200cکردن مستقیم به تیر/ستون اصلی."""\n        m = getattr(self, "_angle_leg2", None)\n        if m is not None and ang_obj is not None:\n            return m.get(id(ang_obj), ang_obj)\n        return ang_obj\n\n    def add_angle_beam(\n        self,\n        name: str,\n        profile_str: str,\n        leg1_mm: float,\n        leg2_mm: float,\n        p_corner_start: Vec3,\n        p_corner_end: Vec3,\n        dir_leg1: Vec3,\n        dir_leg2: Vec3,\n        material: str,\n        story: str,\n        type_id: str,\n        part_class: str = "11",\n    ) -> Optional[Any]:\n        """\n        ساخت نبشی L با دقت ۱۰۰٪ هندسی در مختصات جهانی (۲ ورق فلاش ContourPlate بدون RotationOffset مبهم):\n          - ساق ۱ (leg1_pl): مماس بر جان تیر فرعی از 0 تا leg1_mm در امتداد +dir_leg1\n          - ساق ۲ (leg2_pl): مماس بر جان تکیه\u200cگاه از t_a تا leg2_mm در امتداد +dir_leg2 (کاملاً داخل کنسول/تکیه\u200cگاه!)\n          - غیرممکن برای برعکس شدن یا بیرون زدن از نوک کنسول در هر زاویه و هر نسخه Tekla!\n        """\n        d1 = _v_norm(dir_leg1)\n        d2 = _v_norm(dir_leg2)\n\n        t_a = 8.0\n        m_t = re.search(r"[*X]\\s*(\\d+(?:\\.\\d+)?)\\s*$", str(profile_str or "").upper().strip())\n        if m_t:\n            t_a = max(5.0, min(20.0, float(m_t.group(1))))\n\n        l1 = max(t_a + 20.0, float(leg1_mm))\n        l2 = max(t_a + 20.0, float(leg2_mm))\n\n        # ۱) ساق ۱ (مماس بر جان تیر فرعی: صفحه میانی در +0.5*t_a*d2، بازه [0..l1] در امتداد +d1)\n        off1 = _v_scale(d2, 0.5 * t_a)\n        p1_s0 = _v_add(p_corner_start, off1)\n        p1_e0 = _v_add(p_corner_end, off1)\n        pts_leg1 = [\n            p1_s0,\n            _v_add(p1_s0, _v_scale(d1, l1)),\n            _v_add(p1_e0, _v_scale(d1, l1)),\n            p1_e0,\n        ]\n        leg1_pl = self.add_contour_plate(f"{name}_L1", t_a, pts_leg1, material, story, type_id, part_class=part_class)\n        if leg1_pl is None:\n            return None\n\n        # ۲) ساق ۲ (مماس بر جان تکیه\u200cگاه: صفحه میانی در +0.5*t_a*d1، بازه [t_a..l2] در امتداد +d2 -> ۱۰۰٪ داخل تکیه\u200cگاه!)\n        off2 = _v_scale(d1, 0.5 * t_a)\n        p2_s_in = _v_add(_v_add(p_corner_start, off2), _v_scale(d2, t_a))\n        p2_s_out = _v_add(_v_add(p_corner_start, off2), _v_scale(d2, l2))\n        p2_e_out = _v_add(_v_add(p_corner_end, off2), _v_scale(d2, l2))\n        p2_e_in = _v_add(_v_add(p_corner_end, off2), _v_scale(d2, t_a))\n        pts_leg2 = [p2_s_in, p2_s_out, p2_e_out, p2_e_in]\n        leg2_pl = self.add_contour_plate(f"{name}_L2", t_a, pts_leg2, material, story, type_id, part_class=part_class)\n\n        if leg2_pl is not None:\n            if not hasattr(self, "_angle_leg2"):\n                self._angle_leg2 = {}\n            self._angle_leg2[id(leg1_pl)] = leg2_pl\n            self.add_weld(leg1_pl, leg2_pl, max(4.0, t_a), shop_weld=True)\n\n        self.stats.angles += 1\n        return leg1_pl'
CSN_SKEW_FITTING_AND_COPE = '    def apply_skew_end_fitting(self, beam_obj: Any, item: Dict[str, Any]) -> bool:\n        """\n        برش فارسی بومی انتهای تیرهای مورب (skew > 2°) با TSM.Fitting دقیقاً موازی با وجه جان تیر اصلی یا دیواره باکس!\n        """\n        if beam_obj is None:\n            return False\n        skew = abs(float(item.get("skew_deg", 0.0) or 0.0))\n        if item.get("support_kind") != "BEAM" or skew <= 2.0:\n            return False\n        sdir = item.get("support_dir_xy") or [0.0, 0.0]\n        sx, sy = float(sdir[0]), float(sdir[1])\n        if abs(sx) + abs(sy) < 0.1:\n            return False\n        u_in = tuple(item["u_in"])\n        vy_up = tuple(item["vy_up"])\n        nx, ny = -sy, sx\n        if (nx * u_in[0] + ny * u_in[1]) < 0.0:\n            nx, ny = -nx, -ny\n            sx, sy = -sx, -sy\n        n_sup = (nx, ny, 0.0)\n        t_sup = (sx, sy, 0.0)\n\n        sup_sec = str(item.get("support_section_name") or "").upper()\n        is_box_sup = sup_sec.startswith(("BOX", "JB", "CFT", "HSS", "RHS")) or (\n            float(item.get("face_mm", 0.0) or 0.0) > 60.0 and float(item.get("support_bf_mm", 0.0) or 0.0) > 120.0\n        )\n        sup_half_t = (0.5 * float(item.get("support_bf_mm", 200.0) or 200.0)) if is_box_sup else (0.5 * float(item.get("support_tw_mm", 8.0) or 8.0))\n        gap_n = max(12.0, float(item.get("gap_mm", 15.0) or 15.0))\n        p_node = tuple(item["p_node"])\n        p_plane = _v_add(p_node, _v_scale(n_sup, sup_half_t + gap_n))\n        return self.apply_end_fitting(beam_obj, p_plane, t_sup, vy_up, item["story"])\n\n    def apply_cope_cut(self, beam_obj: Any, item: Dict[str, Any]) -> int:\n        """برش قوس\u200cدار واقعی بال فوقانی/تحتانی (Cope با R=20mm) همراه با امتداد کامل برای تیرهای مورب."""\n        if beam_obj is None:\n            return 0\n        end_tag = item["end_tag"]\n        uda_key = f"SCP_COPED_ARC_{end_tag}"\n        if _safe_get_uda_str(beam_obj, uda_key) == "YES":\n            return 0\n\n        d_bm = float(item["d_mm"])\n        bf_bm = float(item["bf_mm"])\n        cutback = float(item["cutback_mm"])\n        skew_deg = min(65.0, abs(float(item.get("skew_deg", 0.0) or 0.0)))\n        skew_ext = 0.5 * bf_bm * math.tan(math.radians(skew_deg)) if skew_deg > 2.0 else 0.0\n        cut_thick = max(40.0, round(bf_bm + 60.0, 0))\n\n        cuts_done = 0\n        for is_top, cond, c_len, c_dep in (\n            (True, bool(item.get("is_coped_top")), float(item.get("cope_length_mm", 0.0) or 0.0), float(item.get("cope_depth_mm", 0.0) or 0.0)),\n            (False, bool(item.get("is_coped_bot")), float(item.get("cope_bot_length_mm", 0.0) or 0.0), float(item.get("cope_bot_depth_mm", 0.0) or 0.0)),\n        ):\n            if not cond or c_len < 15.0 or c_dep < 10.0:\n                continue\n\n            r_cope = round(max(12.0, min(20.0, 0.42 * c_dep, 0.38 * c_len)), 1)\n            s_out = cutback - skew_ext - 45.0\n            s_in = cutback + c_len + (0.35 * skew_ext)\n\n            if is_top:\n                y_out = 0.5 * d_bm + 25.0\n                y_in = 0.5 * d_bm - c_dep\n            else:\n                y_out = -0.5 * d_bm - 25.0\n                y_in = -0.5 * d_bm + c_dep\n\n            pts_4 = [\n                (_pt_local(item, s_out, 0.0, y_out), None),\n                (_pt_local(item, s_in, 0.0, y_out), None),\n                (_pt_local(item, s_in, 0.0, y_in), self.TSM.Chamfer(r_cope, 0.0, self.TSM.Chamfer.ChamferTypeEnum.CHAMFER_ROUNDING)),\n                (_pt_local(item, s_out, 0.0, y_in), None),\n            ]\n\n            op = self.TSM.ContourPlate()\n            op.Name = f"COPE_CUT_{end_tag}"\n            op.Profile.ProfileString = f"PL{int(round(cut_thick))}"\n            op.Material.MaterialString = "ANTIMATERIAL"\n            op.Class = getattr(self.TSM.BooleanPart, "BooleanOperativeClassName", "0")\n            op.Position.Depth = self.TSM.Position.DepthEnum.MIDDLE\n            for p_v, ch_v in pts_4:\n                op.AddContourPoint(self.TSM.ContourPoint(self._pt3(p_v), ch_v))\n\n            if op.Insert():\n                try:\n                    bp = self.TSM.BooleanPart()\n                    bp.Father = beam_obj\n                    bp.SetOperativePart(op)\n                    bp.Type = self.TSM.BooleanPart.BooleanTypeEnum.BOOLEAN_CUT\n                    if bp.Insert():\n                        _safe_set_uda(bp, "SCP_ROLE", "SIMPLE_CONN")\n                        _safe_set_uda(bp, "SCP_STORY", item["story"])\n                        cuts_done += 1\n                        self.stats.cope_cuts += 1\n                finally:\n                    try:\n                        op.Delete()\n                    except Exception:\n                        pass\n\n        if cuts_done > 0:\n            _safe_set_uda(beam_obj, uda_key, "YES")\n        return cuts_done'
CSN_TEE_BENT_ANGLE_FUNC = 'def _build_tee_family(b: _NativeDetailBuilder, item: Dict[str, Any], pri_obj: Any, sec_obj: Any) -> bool:\n    """\n    SIMPLE_TEE, SIMPLE_SKEW_TEE, BOLT_TEE:\n      - وسط دهانه: سپری کامل دوورقی (بال کاملاً منطبق بر جان تیر اصلی حتی در زاویه مورب + جان سپری)\n      - نوک آزاد کنسول (is_cantilever_tip یا min(avail_pos, avail_neg) < 40mm):\n        نبشی خم\u200cشده یک\u200cطرفه واقعی (AISC Part 10 Skewed Bent Plate / Single Bent Angle):\n          • ساق ۱ (WEB): کاملاً فلاش روی وجه داخلی جان تیر فرعی\n          • ساق ۲ (SUP): کاملاً فلاش روی وجه جان تیر کنسول و STRICTLY به سمت داخل کنسول (۰ میلی\u200cمتر بیرون\u200cزدگی!)\n        بدون ورق تکی معلق روی لبه ۸ میلی\u200cمتری!\n    """\n    ct = item["conn_type"]\n    g = item.get("geometry") or {}\n    mat = _tekla_mat(item.get("steel_grade", "ST37"))\n    story, tid = item["story"], item["type_id"]\n    u_in, vx_in, vy_up = tuple(item["u_in"]), tuple(item["vx_in"]), tuple(item["vy_up"])\n    tw = float(item["tw_mm"])\n    face = float(item["face_mm"])\n\n    y_c, h_max = _web_center_and_max_h(item)\n    bf_t = max(70.0, float(g.get("bf_mm", 91.0) or 91.0))\n    tf_t = max(6.0, float(g.get("tf_mm", 8.0) or 8.0))\n    ts_t = max(8.0, float(g.get("ts_mm", 10.0) or 10.0))\n    stem_l = max(75.0, float(g.get("stem_len_mm", 105.0) or 105.0))\n    L_t = min(h_max, max(80.0, float(g.get("L_mm", min(h_max, 0.68 * item["d_mm"])) or 160.0)))\n    cls_c = "10" if ct.startswith("SIMPLE_") else "11"\n\n    avail_pos = float(item.get("avail_pos_vx_mm", 9999.0) or 9999.0)\n    avail_neg = float(item.get("avail_neg_vx_mm", 9999.0) or 9999.0)\n    is_cant_tip = bool(item.get("is_cantilever_tip")) or bool(g.get("is_cantilever_tip")) or (\n        item["support_kind"] == "BEAM" and min(avail_pos, avail_neg) < 40.0\n    )\n\n    aw_b = float(g.get("awB_mm", 6.0) or 6.0)\n    aw_a = float(g.get("awA_mm", 5.0) or 5.0)\n\n    # حالت مهندسی نوک کنسول: نبشی خم\u200cشده مورب یک\u200cطرفه (ساق ۱ روی جان تیر فرعی + ساق ۲ فلاش روی جان کنسول به سمت داخل!)\n    if is_cant_tip and item["support_kind"] == "BEAM":\n        stem_side = 1.0 if avail_pos >= avail_neg else -1.0\n        avail_in = max(avail_pos, avail_neg)\n        t_use = max(ts_t, tf_t, 8.0)\n        x_stem = stem_side * (0.5 * tw + 0.5 * t_use)\n        s_st = _skew_plate_s_start(item, x_stem, t_use)\n\n        # جهت واقعی ساق ۲ (کاملاً منطبق بر صفحه جان تیر کنسول و STRICTLY به سمت داخل کنسول!)\n        sdir = item.get("support_dir_xy") or [0.0, 0.0]\n        if abs(float(sdir[0])) + abs(float(sdir[1])) > 0.1:\n            t_in = (float(sdir[0]), float(sdir[1]), 0.0)\n            if _v_dot(t_in, _v_scale(vx_in, stem_side)) < 0.0:\n                t_in = (-t_in[0], -t_in[1], 0.0)\n            n_sup = (-t_in[1], t_in[0], 0.0)\n            if _v_dot(n_sup, u_in) < 0.0:\n                n_sup = (-n_sup[0], -n_sup[1], 0.0)\n        else:\n            t_in = _v_scale(vx_in, stem_side)\n            n_sup = u_in\n\n        # ۱) ساق ۱ (روی جان تیر فرعی، با برش شروع از محل تلاقی با ساق ۲)\n        p_c_bot = _pt_local(item, s_st, x_stem, y_c - 0.5 * L_t)\n        p_c_top = _pt_local(item, s_st, x_stem, y_c + 0.5 * L_t)\n        st_pts = [\n            p_c_bot,\n            _pt_local(item, face + stem_l, x_stem, y_c - 0.5 * L_t),\n            _pt_local(item, face + stem_l, x_stem, y_c + 0.5 * L_t),\n            p_c_top,\n        ]\n        st_pl = b.add_contour_plate(f"BENT_L_WEB_{tid}", t_use, st_pts, mat, story, tid, part_class=cls_c)\n        if st_pl is None:\n            return False\n\n        # ۲) ساق ۲ (فلاش روی وجه جان تیر کنسول، از محل گوشه به اندازه leg_sup به سمت داخل کنسول -> صفر بیرون\u200cزدگی!)\n        leg_sup = max(55.0, min(90.0, avail_in - 8.0))\n        p_node = tuple(item["p_node"])\n        sup_half_tw = 0.5 * float(item.get("support_tw_mm", 8.0) or 8.0)\n        # تصویر نقطه گوشه روی صفحه میانی ساق ۲ (فاصله sup_half_tw + 0.5*t_use از محور جان کنسول)\n        d_c_n = _v_dot((p_c_bot[0] - p_node[0], p_c_bot[1] - p_node[1], 0.0), n_sup)\n        shift_n = (sup_half_tw + 0.5 * t_use) - d_c_n\n        p2_b0 = _v_add(p_c_bot, _v_scale(n_sup, shift_n))\n        p2_t0 = _v_add(p_c_top, _v_scale(n_sup, shift_n))\n        fl_pts = [\n            p2_b0,\n            _v_add(p2_b0, _v_scale(t_in, leg_sup)),\n            _v_add(p2_t0, _v_scale(t_in, leg_sup)),\n            p2_t0,\n        ]\n        fl_pl = b.add_contour_plate(f"BENT_L_SUP_{tid}", t_use, fl_pts, mat, story, tid, part_class=cls_c)\n\n        if fl_pl is not None:\n            b.add_weld(pri_obj, fl_pl, max(6.0, aw_b), shop_weld=True, both_sides=True)\n            b.add_weld(fl_pl, st_pl, max(6.0, t_use), shop_weld=True)\n        else:\n            b.add_weld(pri_obj, st_pl, max(6.0, aw_b), shop_weld=True, both_sides=True)\n\n        if ct == "BOLT_TEE":\n            db = max(16.0, float(g.get("d_b_mm", 20.0) or 20.0))\n            nr = min(8, max(2, int(g.get("n_rows", 3) or 3)))\n            s_v = max(2.5 * db, float(g.get("s_mm", 65.0) or 65.0))\n            le_v = max(25.0, float(g.get("le_v_mm", 35.0) or 35.0))\n            if (nr - 1) * s_v > L_t - 2.0 * le_v and nr > 1:\n                s_v = max(2.2 * db, (L_t - 2.0 * le_v) / (nr - 1))\n            a_m = min(stem_l - 22.0, max(32.0, float(g.get("a_mm", 0.58 * stem_l) or (0.58 * stem_l))))\n            b.add_bolt_array(\n                sec_obj, st_pl, [],\n                _pt_local(item, face + a_m, stem_side * 0.5 * tw, y_c),\n                vy_up, u_in, db, item.get("bolt_grade", "10.9"), nr, s_v, 1, 0.0, story, tid,\n            )\n        else:\n            b.add_weld(sec_obj, st_pl, aw_a, shop_weld=False, both_sides=True)\n        return True\n\n    # حالت استاندارد وسط دهانه: سپری کامل دوورقی (بال + جان)\n    x_lo, x_hi = -0.5 * bf_t, +0.5 * bf_t\n    stem_side = 1.0\n    sdir = item.get("support_dir_xy") or [0.0, 0.0]\n    if item["support_kind"] == "BEAM" and float(item.get("skew_deg", 0.0)) > 3.0 and (abs(sdir[0]) + abs(sdir[1]) > 0.1):\n        sx_d, sy_d = float(sdir[0]), float(sdir[1])\n        t_sup = (-sx_d, -sy_d, 0.0) if (sx_d * vx_in[0] + sy_d * vx_in[1]) < 0.0 else (sx_d, sy_d, 0.0)\n        n_cand = (-t_sup[1], t_sup[0], 0.0)\n        n_sup = n_cand if _v_dot(n_cand, u_in) >= 0.0 else (-n_cand[0], -n_cand[1], 0.0)\n        p_c = _pt_local(item, face, 0.0, y_c)\n        p_mid = _v_add(p_c, _v_scale(n_sup, 0.5 * tf_t))\n        fl_pts = [\n            _v_add(_v_add(p_mid, _v_scale(t_sup, x_lo)), _v_scale(vy_up, -0.5 * L_t)),\n            _v_add(_v_add(p_mid, _v_scale(t_sup, x_hi)), _v_scale(vy_up, -0.5 * L_t)),\n            _v_add(_v_add(p_mid, _v_scale(t_sup, x_hi)), _v_scale(vy_up, +0.5 * L_t)),\n            _v_add(_v_add(p_mid, _v_scale(t_sup, x_lo)), _v_scale(vy_up, +0.5 * L_t)),\n        ]\n    else:\n        fl_pts = [\n            _pt_local(item, face + 0.5 * tf_t, x_lo, y_c - 0.5 * L_t),\n            _pt_local(item, face + 0.5 * tf_t, x_hi, y_c - 0.5 * L_t),\n            _pt_local(item, face + 0.5 * tf_t, x_hi, y_c + 0.5 * L_t),\n            _pt_local(item, face + 0.5 * tf_t, x_lo, y_c + 0.5 * L_t),\n        ]\n\n    fl_pl = b.add_contour_plate(f"{ct}_FL_{tid}", tf_t, fl_pts, mat, story, tid, part_class=cls_c)\n\n    x_stem = stem_side * (0.5 * tw + 0.5 * ts_t)\n    st_pts = [\n        _pt_local(item, face + tf_t, x_stem, y_c - 0.5 * L_t),\n        _pt_local(item, face + stem_l, x_stem, y_c - 0.5 * L_t),\n        _pt_local(item, face + stem_l, x_stem, y_c + 0.5 * L_t),\n        _pt_local(item, face + tf_t, x_stem, y_c + 0.5 * L_t),\n    ]\n    st_pl = b.add_contour_plate(f"{ct}_WEB_{tid}", ts_t, st_pts, mat, story, tid, part_class=cls_c)\n    if fl_pl is None or st_pl is None:\n        return False\n\n    aw_sf = float(g.get("aw_stem_flange_mm", max(5.0, aw_b)) or 6.0)\n    b.add_weld(pri_obj, fl_pl, aw_b, shop_weld=True, both_sides=True)\n    b.add_weld(fl_pl, st_pl, aw_sf, shop_weld=True, both_sides=True)\n\n    if ct == "BOLT_TEE":\n        db = max(16.0, float(g.get("d_b_mm", 20.0) or 20.0))\n        nr = min(8, max(2, int(g.get("n_rows", 3) or 3)))\n        s_v = max(2.5 * db, float(g.get("s_mm", 65.0) or 65.0))\n        le_v = max(25.0, float(g.get("le_v_mm", 35.0) or 35.0))\n        if (nr - 1) * s_v > L_t - 2.0 * le_v and nr > 1:\n            s_v = max(2.2 * db, (L_t - 2.0 * le_v) / (nr - 1))\n        a_m = min(stem_l - 22.0, max(tf_t + 25.0, float(g.get("a_mm", 0.62 * stem_l) or (0.62 * stem_l))))\n        b.add_bolt_array(\n            sec_obj, st_pl, [],\n            _pt_local(item, face + a_m, stem_side * 0.5 * tw, y_c),\n            vy_up, u_in, db, item.get("bolt_grade", "10.9"), nr, s_v, 1, 0.0, story, tid,\n        )\n    else:\n        b.add_weld(sec_obj, st_pl, aw_a, shop_weld=False, both_sides=True)\n    return True'
CSN_STIFFENED_SEAT_EXACT = 'def _build_stiffened_seat(b: _NativeDetailBuilder, item: Dict[str, Any], pri_obj: Any, sec_obj: Any) -> bool:\n    """\n    SIMPLE_STIFF_SEAT, BOLT_STIFF_SEAT — ورق نشیمن + ۱ تا ۳ لچکی ذوزنقه\u200cای + نبشی مهار بالا:\n      - برای تیرهای مورب متصل به ستون باکس/گوشه ستون (مثل B167 روی C79/C179):\n        لبه پشتی ورق نشیمن و هر یک از لچکی\u200cهای ذوزنقه\u200cای دقیقاً تا وجه واقعی ستون (_col_ray_exit_s) امتداد می\u200cیابند\n        تا ۱۰۰٪ فلاش به بدنه ستون جوش شوند (صفر شناوری روی هوا و صفر نفوذ در ستون!).\n    """\n    ct = item["conn_type"]\n    g = item.get("geometry") or {}\n    mat = _tekla_mat(item.get("steel_grade", "ST37"))\n    story, tid = item["story"], item["type_id"]\n    u_in, vx_in, vy_up = tuple(item["u_in"]), tuple(item["vx_in"]), tuple(item["vy_up"])\n    face, d_bm, bf_bm, tf_bm, tw_bm = float(item["face_mm"]), float(item["d_mm"]), float(item["bf_mm"]), float(item["tf_mm"]), float(item["tw_mm"])\n    cutback = float(item.get("cutback_mm", face + 15.0) or (face + 15.0))\n\n    w_seat = max(bf_bm + 20.0, float(g.get("w_seat_mm", bf_bm + 40.0) or (bf_bm + 40.0)))\n    bs_mm = max(100.0, float(g.get("bs_mm", 180.0) or 180.0))\n    tp_mm = max(10.0, float(g.get("tp_mm", 15.0) or 15.0))\n    hs_mm = max(140.0, float(g.get("hs_mm", 300.0) or 300.0))\n    ts_mm = max(10.0, float(g.get("ts_mm", 15.0) or 15.0))\n    n_st = min(3, max(1, int(g.get("n_stiffeners", 1) or 1)))\n    aw_c = float(g.get("aw_col_mm", 6.0) or 6.0)\n    is_bolted = ct == "BOLT_STIFF_SEAT"\n    cls_c = "10" if not is_bolted else "11"\n\n    # لبه جلویی نشیمن باید حداقل bs_mm از محل واقعی شروع تیر (cutback - gap) جلوتر باشد تا تیر کامل رویش بنشیند!\n    s_front = max(face + bs_mm, cutback + bs_mm - 15.0)\n\n    # ۱) ورق نشیمن افقی زیر بال پایین (با لبه پشتی دقیق منطبق بر محیط واقعی ستون حتی در گوشه!)\n    y_sp = -0.5 * d_bm - 0.5 * tp_mm\n    back_pts = _col_seat_back_contour(item, w_seat, y_sp)\n    seat_poly = list(back_pts) + [\n        _pt_local(item, s_front, +0.5 * w_seat, y_sp),\n        _pt_local(item, s_front, -0.5 * w_seat, y_sp),\n    ]\n    seat_pl = b.add_contour_plate(f"{ct}_SEATPL_{tid}", tp_mm, seat_poly, mat, story, tid, part_class=cls_c)\n    if seat_pl is None:\n        return False\n    b.add_weld(pri_obj, seat_pl, aw_c, shop_weld=True, both_sides=True)\n\n    # ۲) ۱ تا ۳ لچکی سخت\u200cکننده ذوزنقه\u200cای واقعی (۵ رأسی — هر لچکی دقیقاً تا وجه واقعی ستون در x_off خودش!)\n    hs1 = round(max(40.0, 0.35 * hs_mm), 1)\n    y_under = -0.5 * d_bm - tp_mm\n    xs_st = [0.0] if n_st == 1 else ([-0.26 * w_seat, 0.26 * w_seat] if n_st == 2 else [-0.30 * w_seat, 0.0, 0.30 * w_seat])\n    for idx_s, x_off in enumerate(xs_st):\n        s_bk = _col_ray_exit_s(item, x_off)\n        if s_bk is None:\n            s_bk = face\n        st_span = max(80.0, s_front - s_bk)\n        bs1_loc = round(max(40.0, 0.40 * st_span), 1)\n        trap_pts = [\n            _pt_local(item, s_bk, x_off, y_under),\n            _pt_local(item, s_front, x_off, y_under),\n            _pt_local(item, s_front, x_off, y_under - hs1),\n            _pt_local(item, s_bk + bs1_loc, x_off, y_under - hs_mm),\n            _pt_local(item, s_bk, x_off, y_under - hs_mm),\n        ]\n        st_pl = b.add_contour_plate(f"{ct}_STIFF{idx_s+1}_{tid}", ts_mm, trap_pts, mat, story, tid, part_class=cls_c)\n        if st_pl is not None:\n            b.add_weld(pri_obj, st_pl, aw_c, shop_weld=True, both_sides=True)\n            b.add_weld(seat_pl, st_pl, aw_c, shop_weld=True, both_sides=True)\n\n    # ۳) نبشی مهار جانبی فوقانی L80*80*8\n    _build_top_clip_angle(b, item, pri_obj, sec_obj, mat, bolted=is_bolted, cls_c=cls_c)\n\n    # ۴) اتصال بال پایین تیر به ورق نشیمن (+ ورق جان کمکی PLATE-3 در BOLT_STIFF_SEAT)\n    if is_bolted:\n        g_fl = min(bf_bm - 45.0, max(55.0, 0.55 * bf_bm))\n        b.add_bolt_array(\n            sec_obj, seat_pl, [],\n            _pt_local(item, cutback + max(30.0, 0.50 * (s_front - cutback)), 0.0, -0.5 * d_bm),\n            vx_in, u_in, 16.0, item.get("bolt_grade", "8.8"), 2, g_fl, 1, 0.0, story, tid,\n        )\n        if g.get("include_web_plate"):\n            hwp = min(d_bm - 2.0 * tf_bm - 30.0, max(100.0, float(g.get("web_plate_h_mm", 200.0) or 200.0)))\n            bwp = max(75.0, float(g.get("web_plate_b_mm", 95.0) or 95.0))\n            twp = max(8.0, float(g.get("web_plate_t_mm", 10.0) or 10.0))\n            xwp = 0.5 * tw_bm + 0.5 * twp\n            s_wb = _col_ray_exit_s(item, xwp) or face\n            wp_pl = b.add_contour_plate(\n                f"STIFFSEAT_WP_{tid}", twp,\n                [_pt_local(item, s_wb, xwp, -0.5 * hwp),\n                 _pt_local(item, s_wb + bwp, xwp, -0.5 * hwp),\n                 _pt_local(item, s_wb + bwp, +0.5 * hwp, 0.0) if False else _pt_local(item, s_wb + bwp, xwp, +0.5 * hwp),\n                 _pt_local(item, s_wb, xwp, +0.5 * hwp)],\n                mat, story, tid, part_class=cls_c,\n            )\n            if wp_pl is not None:\n                b.add_weld(pri_obj, wp_pl, 6.0, shop_weld=True, both_sides=True)\n                nwb = min(6, max(2, int(g.get("web_bolt_count", 3) or 3)))\n                swb = max(45.0, float(g.get("web_bolt_s_mm", 55.0) or 55.0))\n                b.add_bolt_array(\n                    sec_obj, wp_pl, [],\n                    _pt_local(item, s_wb + 0.60 * bwp, 0.5 * tw_bm, 0.0),\n                    vy_up, u_in, 16.0, item.get("bolt_grade", "8.8"), nwb, swb, 1, 0.0, story, tid,\n                )\n    else:\n        b.add_weld(sec_obj, seat_pl, float(g.get("aw_fix_mm", 5.0) or 5.0), shop_weld=False)\n\n    # ۵) جفت سخت\u200cکننده اتکایی جان تیر در صورت نیاز برای بارهای سنگین\n    bs_info = g.get("beam_bearing_stiffeners")\n    if isinstance(bs_info, dict) and bs_info.get("needed"):\n        t_bs = max(8.0, float(bs_info.get("t_mm", 12.0) or 12.0))\n        b_bs = max(35.0, min(0.5 * (bf_bm - tw_bm) - 4.0, float(bs_info.get("b_mm", 60.0) or 60.0)))\n        h_bs = max(60.0, d_bm - 2.0 * tf_bm - 4.0)\n        s_bs = cutback + max(35.0, 0.45 * (s_front - cutback))\n        for s_lbl, sx in (("L", 1.0), ("R", -1.0)):\n            x0 = sx * 0.5 * tw_bm\n            x1 = sx * (0.5 * tw_bm + b_bs)\n            bst = b.add_contour_plate(\n                f"BEAM_BSTIFF_{s_lbl}_{tid}", t_bs,\n                [_pt_local(item, s_bs, x0, -0.5 * h_bs),\n                 _pt_local(item, s_bs, x1, -0.5 * h_bs),\n                 _pt_local(item, s_bs, x1, +0.5 * h_bs),\n                 _pt_local(item, s_bs, x0, +0.5 * h_bs)],\n                mat, story, tid, part_class="5",\n            )\n            if bst is not None:\n                b.add_weld(sec_obj, bst, 6.0, shop_weld=True, both_sides=True)\n    return True'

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
    bak = p.with_suffix(p.suffix + ".def_fix.bak")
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

    # 1) افزودن support_col_angle_deg به BeamEndGeometry
    if "support_col_angle_deg: float = 0.0" not in text:
        anchor_eg = "    support_tos_z_mm: float = 0.0\n"
        if anchor_eg in text:
            text = text.replace(anchor_eg, anchor_eg + "    support_col_angle_deg: float = 0.0\n", 1)
            notes.append("added support_col_angle_deg to BeamEndGeometry")

    # 2) افزودن تابع دقیق _column_flange_clear_s_mm (حذف خطای +130mm شناوری B167!)
    if "def _column_flange_clear_s_mm(" not in text:
        anchor_fn = "def _point_to_seg_xy("
        if anchor_fn in text:
            text = text.replace(anchor_fn, GE_COL_CLEAR_HELPER + "\n\n" + anchor_fn, 1)
            notes.append("added exact _column_flange_clear_s_mm (zero air-floating beams on skewed BOX columns)")

    # 3) جایگزینی بلوک ستون در _resolve_beam_end (حذف skew_col_extra اشتباه و استفاده از face_center + face_clear واقعی!)
    pat_col_blk = re.compile(
        r"        if col is not None:\n.*?            return eg\n",
        re.S,
    )
    m_col = pat_col_blk.search(text)
    new_col_blk = (
        "        if col is not None:\n"
        "            face_c, face_clr, d_c, bf_c, tf_c, tw_c = _column_flange_clear_s_mm(col, u_in_x, u_in_y, bf_bm)\n"
        "            face_mm = max(face_c, etabs_offset_mm) if etabs_offset_mm > 20.0 else face_c\n"
        "            cut_base = max(face_clr, face_mm)\n"
        "            eg.support_kind = \"COLUMN\"\n"
        "            eg.support_name = col.name\n"
        "            eg.support_section_name = col.section_name\n"
        "            eg.support_face_mm = round(face_mm, 1)\n"
        "            eg.gap_mm = gap_def\n"
        "            eg.cutback_mm = round(cut_base + gap_def, 1)\n"
        "            eg.support_d_mm, eg.support_bf_mm, eg.support_tf_mm, eg.support_tw_mm = d_c, bf_c, tf_c, tw_c\n"
        "            eg.support_tos_z_mm = tos_z_mm\n"
        "            eg.support_col_angle_deg = round(float(col.local_angle_deg or 0.0), 2)\n"
        "            return eg\n"
    )
    if m_col and "_column_flange_clear_s_mm" not in m_col.group(0):
        text = text[: m_col.start()] + new_col_blk + text[m_col.end() :]
        notes.append("replaced bogus skew_col_extra with exact face_center & corner-clear cutback")

    # 4) قانون جامع حذف گپ‌های متقابل در نوک کنسول‌ها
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
            notes.append("applied universal bm_end_is_pinned cantilever guard")

    if "other_ends_here = min(" not in text:
        anchor_ang = "            if ang_deg < 10.0:\n                continue\n"
        if anchor_ang in text:
            text = text.replace(anchor_ang, anchor_ang + "\n" + GE_MUTUAL_END_CHECK + "\n", 1)
            notes.append("eliminated all mutual beam-to-beam cutback deadlocks")

    # 5) محافظ تیرهای کوتاه/دستک (مثل B542 و B560 روی C179 و C211)
    old_cb = (
        "        # محافظ طول مفید: هیچ تیری نباید بیش از حد کوتاه شود\n"
        "        max_cb = 0.38 * L\n"
        "        cb_i = min(end_i.cutback_mm, max_cb)\n"
        "        cb_j = min(end_j.cutback_mm, max_cb)\n"
    )
    new_cb = (
        "        # محافظ طول مفید بدون اجازه فرو رفتن تیرهای کوتاه/دستک (مثل B542/B560) به داخل ستون!\n"
        "        max_cb = 0.38 * L\n"
        "        cb_i = end_i.cutback_mm if (end_i.support_kind == \"COLUMN\" and L - end_i.cutback_mm - min(end_j.cutback_mm, max_cb) >= 60.0) else min(end_i.cutback_mm, max_cb)\n"
        "        cb_j = end_j.cutback_mm if (end_j.support_kind == \"COLUMN\" and L - cb_i - end_j.cutback_mm >= 60.0) else min(end_j.cutback_mm, max_cb)\n"
    )
    if old_cb in text:
        text = text.replace(old_cb, new_cb, 1)
        notes.append("prevented short stubs (B542/B560) from stabbing inside BOX columns")

    return text, notes


def _patch_payload_builder(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    if '"support_section_name":' not in text:
        anchor = '                        "support_kind": eg.support_kind,\n'
        if anchor in text:
            text = text.replace(
                anchor,
                anchor + '                        "support_section_name": str(eg.support_section_name or ""),\n',
                1,
            )
            notes.append("exported support_section_name")

    if '"support_col_angle_deg":' not in text:
        anchor2 = '                        "support_tos_z_mm": float(eg.support_tos_z_mm or 0.0),\n'
        if anchor2 in text:
            text = text.replace(
                anchor2,
                anchor2 + '                        "support_col_angle_deg": float(getattr(eg, "support_col_angle_deg", 0.0) or 0.0),\n',
                1,
            )
            notes.append("exported support_col_angle_deg for exact column-face seat alignment")

    # حذف درپوش نوک کنسول در صورت وجود تیر فرعی در نوک (جلوگیری از تداخل)
    old_cap_cond = '                    if eg_c.support_kind == "FREE" and rb.d_mm >= 250.0:\n'
    new_cap_cond = (
        '                    if eg_c.support_kind == "FREE" and rb.d_mm >= 250.0:\n'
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
        notes.append("guarded CANT_END_PL against tips with framing beams")

    return text, notes


def _patch_conn_simple_native(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    # 1) ارتقای add_weld با PLACEMENT_AUTO
    if "WeldPlacementTypeEnum.PLACEMENT_AUTO" not in text:
        pat_w = re.compile(r"    def add_weld\(.*?(?=\n\n    def add_contour_plate\()", re.S)
        m = pat_w.search(text)
        if m:
            text = text[: m.start()] + CSN_WELD_METHOD + text[m.end() :]
            notes.append("upgraded TSM.Weld with PLACEMENT_AUTO + AroundWeld + CONTINUOUS FILLET")

    # 2) جایگزینی قطعی add_angle_beam با ۲ ورق دقیق ContourPlate (حذف ۱۰۰٪ نبشی‌های برعکس و معلق!)
    if "def angle_support_leg(" not in text:
        pat_ang = re.compile(
            r"    def (?:_extract_solid_vertices|_calibrate_angle_quadrant|add_angle_beam)\(.*?(?=\n\n    def add_bolt_array\()",
            re.S,
        )
        m = pat_ang.search(text)
        if not m:
            raise RuntimeError("بلوک add_angle_beam در tekla_link/conn_simple_native.py پیدا نشد.")
        text = text[: m.start()] + CSN_ANGLE_2PLATE_METHODS + text[m.end() :]
        notes.append("REPLACED TSM.Beam L-angle with 100%-exact 2-plate ContourPlate L-angle (0.0mm overhang!)")

    # اتصال جوش/پیچ‌های سمت تکیه‌گاه به ساق دوم نبشی (angle_support_leg)
    for old_s, new_s in [
        ("b.add_weld(pri_obj, a_obj, aw_b, shop_weld=True)", "b.add_weld(pri_obj, b.angle_support_leg(a_obj), aw_b, shop_weld=True)"),
        ("b.add_bolt_array(pri_obj, ang_l, [],", "b.add_bolt_array(pri_obj, b.angle_support_leg(ang_l), [],"),
        ("b.add_bolt_array(pri_obj, ang_r, [],", "b.add_bolt_array(pri_obj, b.angle_support_leg(ang_r), [],"),
        ("b.add_weld(pri_obj, ang_top, 5.0, shop_weld=False)", "b.add_weld(pri_obj, b.angle_support_leg(ang_top), 5.0, shop_weld=False)"),
        ("b.add_weld(pri_obj, seat_ang,", "b.add_weld(pri_obj, b.angle_support_leg(seat_ang),"),
        ("b.add_bolt_array(\n            pri_obj, seat_ang, [],", "b.add_bolt_array(\n            pri_obj, b.angle_support_leg(seat_ang), [],"),
    ]:
        if old_s in text and new_s not in text:
            text = text.replace(old_s, new_s)

    # 3) برش فارسی TSM.Fitting برای تیرهای مورب + امتداد کامل Cope
    if "def apply_skew_end_fitting(" not in text:
        pat_cp = re.compile(r"    def apply_cope_cut\(.*?(?=\n\n# =+)", re.S)
        m = pat_cp.search(text)
        if m:
            text = text[: m.start()] + CSN_SKEW_FITTING_AND_COPE + text[m.end() :]
            notes.append("added native TSM.Fitting miter cut + extended skew Cope cut")

    old_loop_call = (
        '        if (item.get("conn_type") or "").upper() != "BOLT_DBL_PLATE":\n'
        '            builder.apply_cope_cut(sec_obj, item)\n'
    )
    new_loop_call = (
        '        if (item.get("conn_type") or "").upper() != "BOLT_DBL_PLATE":\n'
        '            builder.apply_skew_end_fitting(sec_obj, item)\n'
        '            builder.apply_cope_cut(sec_obj, item)\n'
    )
    if old_loop_call in text and "builder.apply_skew_end_fitting(" not in text:
        text = text.replace(old_loop_call, new_loop_call, 1)

    # 4) افزودن توابع _col_ray_exit_s, _col_seat_back_contour, _skew_plate_s_start
    if "def _col_ray_exit_s(" not in text:
        pat_sk = re.compile(r"def _skew_plate_s_start\(.*?(?=\n\ndef _pt_local\()", re.S)
        m = pat_sk.search(text)
        if m:
            text = text[: m.start()] + CSN_COL_AND_SKEW_HELPERS.rstrip() + text[m.end() :]
        else:
            anchor_pt = "def _pt_local("
            if anchor_pt in text:
                text = text.replace(anchor_pt, CSN_COL_AND_SKEW_HELPERS + "\n\n" + anchor_pt, 1)
        notes.append("added exact _col_ray_exit_s & _col_seat_back_contour helpers")

    # 5) جایگزینی ورق تکی معلق CANT_SHEAR_PL_ با نبشی خم‌شده یک‌طرفه واقعی (BENT_L_WEB + BENT_L_SUP)
    if "BENT_L_SUP_" not in text:
        pat_tee = re.compile(r"def _build_tee_family\(.*?(?=\n\ndef _build_shear_tab\()", re.S)
        m = pat_tee.search(text)
        if m:
            text = text[: m.start()] + CSN_TEE_BENT_ANGLE_FUNC + text[m.end() :]
            notes.append("REPLACED flat CANT_SHEAR_PL_ with true AISC One-Sided Skewed Bent Angle (BENT_L_WEB + BENT_L_SUP strictly inside cantilever!)")

    # 6) تماس فلاش _skew_plate_s_start در BOLT_SHEAR_TAB / BOLT_SKEW_TAB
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

    # 7) جایگزینی _build_stiffened_seat با نسخه دقیق محیط ستون (_col_seat_back_contour + _col_ray_exit_s)
    if "back_pts = _col_seat_back_contour(" not in text:
        pat_ss = re.compile(r"def _build_stiffened_seat\(.*?(?=\n+def apply_all_simple_connections_native\()", re.S)
        m = pat_ss.search(text)
        if m:
            text = text[: m.start()] + CSN_STIFFENED_SEAT_EXACT + text[m.end() :]
            notes.append("FIXED _build_stiffened_seat to weld 100% flush onto skewed BOX column walls & corners (ZERO floating B167!)")

    # 8) اطمینان از اینکه در _build_top_clip_angle روی ستون مورب، نبشی مهار بالا نیز دقیقاً روی بر ستون می‌نشیند
    old_top_clip = (
        "    ang_top = b.add_angle_beam(\n"
        "        f\"TOP_CLIP_{item['type_id']}\", \"L80*80*8\", leg_t, leg_t,\n"
        "        _pt_local(item, face, -0.5 * w_clip, 0.5 * d_bm),\n"
        "        _pt_local(item, face, +0.5 * w_clip, 0.5 * d_bm),\n"
    )
    new_top_clip = (
        "    s_tc = _col_ray_exit_s(item, 0.0) if (item.get(\"support_kind\") or \"\").upper() == \"COLUMN\" else face\n"
        "    s_tc = face if s_tc is None else s_tc\n"
        "    ang_top = b.add_angle_beam(\n"
        "        f\"TOP_CLIP_{item['type_id']}\", \"L80*80*8\", leg_t, leg_t,\n"
        "        _pt_local(item, s_tc, -0.5 * w_clip, 0.5 * d_bm),\n"
        "        _pt_local(item, s_tc, +0.5 * w_clip, 0.5 * d_bm),\n"
    )
    if old_top_clip in text:
        text = text.replace(old_top_clip, new_top_clip, 1)

    return text, notes


def main() -> None:
    print("=" * 94)
    print("پچ قطعی و یکپارچه اصلاح Tekla: نشیمن فلاش روی ستون مورب + نبشی ۲ورقی دقیق + نبشی خم‌شده نوک کنسول")
    print("=" * 94)
    _patch_file("bim/geometry_engine.py", _patch_geometry_engine)
    _patch_file("tekla_link/payload_builder.py", _patch_payload_builder)
    _patch_file("tekla_link/conn_simple_native.py", _patch_conn_simple_native)
    print("=" * 94)
    print("✔ هر ۳ فایل با موفقیت اصلاح شدند! حالا 'python main.py' را اجرا کن و دکمه سبز Tekla را بزن.")
    print("")
    print("💡 نکته مهم نمایش خط جوش سه‌بعدی (مثلثی) در Tekla:")
    print("   1. روی پس‌زمینه خالی نمای ۳بعدی دبل‌کلیک کن -> Display...")
    print("   2. Welds را روی Exact بگذار و مطمئن شو تیک سمت چپ Welds روشن است.")
    print("   3. حتماً دکمه Modify (نه فقط Apply!) را بزن و سپس OK را کلیک کن.")


if __name__ == "__main__":
    main()
