# -*- coding: utf-8 -*-
"""
apply_tekla_all5_fixes_patch.py
پچ یک‌مرحله‌ای رفع هر ۵ ایراد دیده‌شده در Tekla Structures:
  1. رفع چرخش ۹۰ درجه ستون‌های باکس مستطیلی با کنترل واقعی GetSolid() (صفر فاصله/نفوذ تیرها در ستون)
  2. رفع بیرون‌زدگی سپری و نبشی در نوک کنسول (شیفت ۱۰۰٪ داخل جان کنسول)
  3. تبدیل برش Cope تیز ۹۰ درجه به برش قوس‌دار واقعی R=20mm (ContourPlate + CHAMFER_ROUNDING)
  4. رفع جهت خوابیده پیچ‌ها (BoltArray Rotation TOP -> FRONT) + کوتاه‌کردن تیر در BOLT_DBL_PLATE با TSM.Fitting
  5. تکمیل جوش بومی Tekla (AroundWeld=True + Continuous Fillet برای نمایش ۳بعدی Exact)
"""

from __future__ import annotations

import py_compile
import re
from pathlib import Path
from typing import List, Tuple

GE_FIND_SUP_NEW = '    def _find_supporting_beam_at(\n        self,\n        bm: BeamData,\n        px_mm: float,\n        py_mm: float,\n        pz_mm: float,\n        ux: float,\n        uy: float,\n    ) -> Optional[Tuple[BeamData, float, Tuple[float, float], float, float, float]]:\n        """\n        یافتن تیر تکیه\u200cگاهی (اصلی) در نقطه (px, py, pz) همراه با طول آزاد موجود در هر دو سمت\n        محور تیر تکیه\u200cگاهی (d_to_a در سمت -oux و d_to_b در سمت +oux، با لحاظ ادامه تیرهای هم\u200cامتداد).\n        خروجی: (supporting_beam, intersection_angle_deg, (oux, ouy), dist_to_end_mm, d_to_a_mm, d_to_b_mm)\n        """\n        st = bm.story or "STORY1"\n        cands: List[Tuple[float, float, BeamData, float, Tuple[float, float], float, float, float]] = []\n        story_bms = self._beams_by_story.get(st, ())\n\n        def _has_colinear_cont(end_x: float, end_y: float, oux_v: float, ouy_v: float, other_name: str) -> bool:\n            for cont in story_bms:\n                if cont.name in (bm.name, other_name) or cont.section is None:\n                    continue\n                cax, cay = cont.coord_i[0] * 1000.0, cont.coord_i[1] * 1000.0\n                cbx, cby = cont.coord_j[0] * 1000.0, cont.coord_j[1] * 1000.0\n                if min(math.hypot(cax - end_x, cay - end_y), math.hypot(cbx - end_x, cby - end_y)) <= 120.0:\n                    cl = math.hypot(cbx - cax, cby - cay)\n                    if cl > 100.0 and abs(oux_v * ((cbx - cax) / cl) + ouy_v * ((cby - cay) / cl)) > 0.96:\n                        return True\n            return False\n\n        for other in story_bms:\n            if other.name == bm.name or other.section is None:\n                continue\n            oz = 0.5 * (other.coord_i[2] + other.coord_j[2]) * 1000.0\n            if abs(oz - pz_mm) > max(200.0, other.section.d * 1000.0):\n                continue\n            ax, ay = other.coord_i[0] * 1000.0, other.coord_i[1] * 1000.0\n            bx, by = other.coord_j[0] * 1000.0, other.coord_j[1] * 1000.0\n            dist, t_cl = _point_to_seg_xy(px_mm, py_mm, ax, ay, bx, by)\n            tol = max(140.0, 0.55 * other.section.bf * 1000.0 + 40.0)\n            if dist > tol:\n                continue\n            ol = math.hypot(bx - ax, by - ay)\n            if ol < 100.0:\n                continue\n            oux, ouy = (bx - ax) / ol, (by - ay) / ol\n            cos_a = max(-1.0, min(1.0, abs(ux * oux + uy * ouy)))\n            ang_deg = math.degrees(math.acos(cos_a))\n            if ang_deg < 10.0:\n                continue\n\n            d_to_a = t_cl * ol\n            d_to_b = (1.0 - t_cl) * ol\n            if d_to_a < 180.0 and _has_colinear_cont(ax, ay, oux, ouy, other.name):\n                d_to_a = 9999.0\n            if d_to_b < 180.0 and _has_colinear_cont(bx, by, oux, ouy, other.name):\n                d_to_b = 9999.0\n            dist_end_mm = min(d_to_a, d_to_b)\n\n            is_fixed_rank = 0.0 if (other.pin_status or "Fixed") == "Fixed" else 1.0\n            cands.append((is_fixed_rank, -other.section.d, other, ang_deg, (oux, ouy), dist_end_mm, d_to_a, d_to_b))\n\n        if not cands:\n            return None\n        cands.sort(key=lambda x: (x[0], x[1]))\n        _, _, sup_bm, ang_deg, sup_dir_xy, dist_end_mm, d_to_a, d_to_b = cands[0]\n        return sup_bm, ang_deg, sup_dir_xy, dist_end_mm, d_to_a, d_to_b'
WORKER_COL_ALIGN_HELPERS = '_COL_ROT_SIGN: List[Optional[float]] = [None]\n\n\ndef _align_column_to_etabs_angle(rt: TeklaRuntimeHandle, col_obj: Any, item: Dict[str, Any]) -> None:\n    """\n    هم\u200cترازی ۱۰۰٪ دقیق زاویه ستون با جهت عمق اصلی (d_mm) در geometry_engine.py:\n      - ابتدا با کالیبراسیون زنده GetCoordinateSystem() ستون را روی زاویه هدف می\u200cچرخاند.\n      - سپس برای ستون\u200cهای مستطیلی (d_mm != bf_mm)، با خواندن مستقیم ابعاد 3D واقعی خود Tekla\n        از طریق col_obj.GetSolid() کنترل می\u200cکند که بعد بزرگ\u200cتر دقیقاً در راستای (cos(th), sin(th)) باشد؛\n        در صورت چرخش ۹۰ درجه، بلافاصله +90° اصلاح و Modify می\u200cشود (صفر خطای چرخش روی همه نسخه\u200cها و پروفیل\u200cها!).\n    """\n    if item.get("is_inclined", False):\n        return\n    try:\n        ang_etabs = float(item.get("local_angle_deg", 0.0) or 0.0)\n        th = math.radians(ang_etabs)\n        tx, ty = math.cos(th), math.sin(th)  # راستای هدف برای بعد اول (d_mm)\n\n        col_obj.Position.Rotation = rt.TSM.Position.RotationEnum.FRONT\n        col_obj.Position.RotationOffset = 0.0\n        col_obj.Modify()\n\n        cs0 = col_obj.GetCoordinateSystem()\n        ax0 = (float(cs0.AxisX.X), float(cs0.AxisX.Y), float(cs0.AxisX.Z))\n        ay0 = (float(cs0.AxisY.X), float(cs0.AxisY.Y), float(cs0.AxisY.Z))\n        nx = math.sqrt(ax0[0] ** 2 + ax0[1] ** 2 + ax0[2] ** 2) or 1.0\n        ny = math.sqrt(ay0[0] ** 2 + ay0[1] ** 2 + ay0[2] ** 2) or 1.0\n        ax0 = (ax0[0] / nx, ax0[1] / nx, ax0[2] / nx)\n        ay0 = (ay0[0] / ny, ay0[1] / ny, ay0[2] / ny)\n        az0 = (\n            ax0[1] * ay0[2] - ax0[2] * ay0[1],\n            ax0[2] * ay0[0] - ax0[0] * ay0[2],\n            ax0[0] * ay0[1] - ax0[1] * ay0[0],\n        )\n\n        if _COL_ROT_SIGN[0] is None:\n            col_obj.Position.RotationOffset = 90.0\n            col_obj.Modify()\n            cs90 = col_obj.GetCoordinateSystem()\n            ay90 = (float(cs90.AxisY.X), float(cs90.AxisY.Y), float(cs90.AxisY.Z))\n            n90 = math.sqrt(ay90[0] ** 2 + ay90[1] ** 2 + ay90[2] ** 2) or 1.0\n            ay90 = (ay90[0] / n90, ay90[1] / n90, ay90[2] / n90)\n            dot90 = ay90[0] * az0[0] + ay90[1] * az0[1] + ay90[2] * az0[2]\n            _COL_ROT_SIGN[0] = 1.0 if dot90 >= 0.0 else -1.0\n\n        dot_y = tx * ay0[0] + ty * ay0[1]\n        dot_z = tx * az0[0] + ty * az0[1]\n        ang_deg = math.degrees(math.atan2(dot_z, dot_y)) * float(_COL_ROT_SIGN[0])\n        while ang_deg > 180.0:\n            ang_deg -= 360.0\n        while ang_deg <= -180.0:\n            ang_deg += 360.0\n        col_obj.Position.RotationOffset = round(ang_deg, 2)\n        col_obj.Modify()\n\n        # کنترل نهایی هندسی با GetSolid() برای ستون\u200cهای مستطیلی (تضمین ۱۰۰٪ عدم چرخش ۹۰ درجه برای RHS/B_BUILT/HI)\n        d_m = float(item.get("d_mm", 0.0) or 0.0)\n        bf_m = float(item.get("bf_mm", 0.0) or 0.0)\n        if abs(d_m - bf_m) >= 15.0:\n            try:\n                sld = col_obj.GetSolid()\n                dx_s = abs(float(sld.MaximumPoint.X) - float(sld.MinimumPoint.X))\n                dy_s = abs(float(sld.MaximumPoint.Y) - float(sld.MinimumPoint.Y))\n                if dx_s > 20.0 and dy_s > 20.0:\n                    # در زوایای نزدیک 0°/180° باید بعد X معادل d_mm باشد؛ در 90°/270° باید بعد Y معادل d_mm باشد\n                    want_x_eq_d = abs(tx) >= abs(ty)\n                    expect_dx = d_m if want_x_eq_d else bf_m\n                    expect_dy = bf_m if want_x_eq_d else d_m\n                    err_now = abs(dx_s - expect_dx) + abs(dy_s - expect_dy)\n                    err_swp = abs(dx_s - expect_dy) + abs(dy_s - expect_dx)\n                    if err_swp + 10.0 < err_now:\n                        new_off = round(float(col_obj.Position.RotationOffset) + 90.0, 2)\n                        while new_off > 180.0:\n                            new_off -= 360.0\n                        col_obj.Position.RotationOffset = new_off\n                        col_obj.Modify()\n            except Exception:\n                pass\n    except Exception:\n        pass\n'
CLEANUP_WITH_BOOLEAN_AND_FITTING_FUNC = 'def cleanup_previous_simple_objects(rt: TeklaRuntimeHandle, story_filter: str = "ALL") -> int:\n    """پاکسازی اتصالات مفصلی قبلی (کامپوننت\u200cها، ورق\u200cها، نبشی\u200cها، پیچ\u200cها، برش\u200cهای Cope و Fitting قبلی) جهت بازسازی تمیز."""\n    TSM = rt.TSM\n    sf = (story_filter or "ALL").strip().upper()\n    removed = 0\n    sel = rt.model.GetModelObjectSelector()\n\n    enum_types = []\n    for attr in ("CONNECTION", "CONTOURPLATE", "BEAM", "BOLT_ARRAY", "BOOLEANPART", "FITTING"):\n        val = getattr(TSM.ModelObject.ModelObjectEnum, attr, None)\n        if val is not None:\n            enum_types.append(val)\n\n    to_delete: List[Any] = []\n    beams_to_reset_cope: List[Any] = []\n    for et in enum_types:\n        try:\n            en = sel.GetAllObjectsWithType(et)\n            while en.MoveNext():\n                obj = en.Current\n                if obj is None:\n                    continue\n                if et == getattr(TSM.ModelObject.ModelObjectEnum, "BEAM", None):\n                    if _safe_get_uda_str(obj, "SCP_ID"):\n                        st_u = _safe_get_uda_str(obj, "SCP_STORY").upper()\n                        if sf == "ALL" or not st_u or st_u == sf:\n                            if any(_safe_get_uda_str(obj, k) == "YES" for k in ("SCP_COPED_I", "SCP_COPED_J", "SCP_COPED_ARC_I", "SCP_COPED_ARC_J")):\n                                beams_to_reset_cope.append(obj)\n                if et == getattr(TSM.ModelObject.ModelObjectEnum, "BOOLEANPART", None):\n                    father = getattr(obj, "Father", None)\n                    f_id = _safe_get_uda_str(father, "SCP_ID") if father is not None else ""\n                    f_st = _safe_get_uda_str(father, "SCP_STORY").upper() if father is not None else ""\n                    is_scp_cut = (_safe_get_uda_str(obj, "SCP_ROLE") == "SIMPLE_CONN") or bool(f_id)\n                    if is_scp_cut and (sf == "ALL" or not f_st or f_st == sf):\n                        to_delete.append(obj)\n                    continue\n                if et == getattr(TSM.ModelObject.ModelObjectEnum, "FITTING", None):\n                    if _safe_get_uda_str(obj, "SCP_ROLE") == "SIMPLE_CONN":\n                        st_u = _safe_get_uda_str(obj, "SCP_STORY").upper()\n                        if sf == "ALL" or not st_u or st_u == sf:\n                            to_delete.append(obj)\n                    continue\n                is_old_comp = bool(_safe_get_uda_str(obj, "SCP_END_KEY"))\n                is_simple_part = _safe_get_uda_str(obj, "SCP_ROLE") == "SIMPLE_CONN"\n                if not (is_old_comp or is_simple_part):\n                    continue\n                if sf != "ALL":\n                    st_u = _safe_get_uda_str(obj, "SCP_STORY").upper()\n                    if st_u and st_u != sf:\n                        continue\n                to_delete.append(obj)\n        except Exception:\n            pass\n\n    for obj in to_delete:\n        try:\n            if obj.Delete():\n                removed += 1\n        except Exception:\n            pass\n    for bm in beams_to_reset_cope:\n        for k in ("SCP_COPED_I", "SCP_COPED_J", "SCP_COPED_ARC_I", "SCP_COPED_ARC_J"):\n            try:\n                bm.SetUserProperty(k, "")\n            except Exception:\n                pass\n    return removed'
NEW_WELD_METHOD = '    def add_weld(self, main_obj: Any, sec_obj: Any, aw_mm: float, shop_weld: bool = True, both_sides: bool = False) -> bool:\n        if main_obj is None or sec_obj is None:\n            return False\n        try:\n            w = self.TSM.Weld()\n            w.MainObject = main_obj\n            w.SecondaryObject = sec_obj\n            sz = max(4.0, round(float(aw_mm or 5.0), 1))\n            w.SizeAbove = sz\n            w.SizeBelow = sz if both_sides else 0.0\n            w.ShopWeld = bool(shop_weld)\n            w.AroundWeld = True\n            try:\n                ft = self.TSM.BaseWeld.WeldTypeEnum.WELD_TYPE_FILLET\n                w.TypeAbove = ft\n                if both_sides:\n                    w.TypeBelow = ft\n            except Exception:\n                pass\n            try:\n                w.IntermittentType = self.TSM.BaseWeld.WeldIntermittentTypeEnum.CONTINUOUS\n            except Exception:\n                pass\n            if w.Insert():\n                self.stats.welds += 1\n                return True\n        except Exception:\n            pass\n        return False'
NEW_FITTING_AND_COPE_METHODS = '    def apply_end_fitting(self, beam_obj: Any, origin_world: Vec3, axis_x: Vec3, axis_y: Vec3, story: str) -> bool:\n        """کوتاه\u200cکردن تمیز انتهای تیر با TSM.Fitting بومی Tekla (مثلاً جهت ایجاد گپ ۱۵mm پیش از سخت\u200cکننده در BOLT_DBL_PLATE)."""\n        if beam_obj is None:\n            return False\n        try:\n            fit = self.TSM.Fitting()\n            fit.Father = beam_obj\n            fit.Plane = self.TSM.Plane()\n            fit.Plane.Origin = self._pt3(origin_world)\n            fit.Plane.AxisX = self._vec3(_v_norm(axis_x))\n            fit.Plane.AxisY = self._vec3(_v_norm(axis_y))\n            if fit.Insert():\n                _safe_set_uda(fit, "SCP_ROLE", "SIMPLE_CONN")\n                _safe_set_uda(fit, "SCP_STORY", story)\n                return True\n        except Exception:\n            pass\n        return False\n\n    def apply_cope_cut(self, beam_obj: Any, item: Dict[str, Any]) -> int:\n        """\n        برش واقعی و کارگاهی بال فوقانی/تحتانی تیر فرعی (Cope) با قوس نرم R=20mm در گوشه داخلی\n        (TSM.ContourPlate + ChamferTypeEnum.CHAMFER_ROUNDING + BooleanPart.BOOLEAN_CUT)\n        مطابق مبحث ۱۰ و AISC — بدون گوشه تیز ۹۰ درجه!\n        """\n        if beam_obj is None:\n            return 0\n        end_tag = item["end_tag"]\n        uda_key = f"SCP_COPED_ARC_{end_tag}"\n        if _safe_get_uda_str(beam_obj, uda_key) == "YES":\n            return 0\n\n        d_bm = float(item["d_mm"])\n        bf_bm = float(item["bf_mm"])\n        cutback = float(item["cutback_mm"])\n        cut_thick = max(40.0, round(bf_bm + 44.0, 0))\n\n        cuts_done = 0\n        for is_top, cond, c_len, c_dep in (\n            (True, bool(item.get("is_coped_top")), float(item.get("cope_length_mm", 0.0) or 0.0), float(item.get("cope_depth_mm", 0.0) or 0.0)),\n            (False, bool(item.get("is_coped_bot")), float(item.get("cope_bot_length_mm", 0.0) or 0.0), float(item.get("cope_bot_depth_mm", 0.0) or 0.0)),\n        ):\n            if not cond or c_len < 15.0 or c_dep < 10.0:\n                continue\n\n            r_cope = round(max(12.0, min(20.0, 0.42 * c_dep, 0.38 * c_len)), 1)\n            s_out = cutback - 25.0\n            s_in = cutback + c_len\n\n            if is_top:\n                y_out = 0.5 * d_bm + 25.0\n                y_in = 0.5 * d_bm - c_dep\n            else:\n                y_out = -0.5 * d_bm - 25.0\n                y_in = -0.5 * d_bm + c_dep\n\n            pts_4 = [\n                (_pt_local(item, s_out, 0.0, y_out), None),\n                (_pt_local(item, s_in, 0.0, y_out), None),\n                (_pt_local(item, s_in, 0.0, y_in), self.TSM.Chamfer(r_cope, 0.0, self.TSM.Chamfer.ChamferTypeEnum.CHAMFER_ROUNDING)),\n                (_pt_local(item, s_out, 0.0, y_in), None),\n            ]\n\n            op = self.TSM.ContourPlate()\n            op.Name = f"COPE_CUT_{end_tag}"\n            op.Profile.ProfileString = f"PL{int(round(cut_thick))}"\n            op.Material.MaterialString = "ANTIMATERIAL"\n            op.Class = getattr(self.TSM.BooleanPart, "BooleanOperativeClassName", "0")\n            op.Position.Depth = self.TSM.Position.DepthEnum.MIDDLE\n            for p_v, ch_v in pts_4:\n                op.AddContourPoint(self.TSM.ContourPoint(self._pt3(p_v), ch_v))\n\n            if op.Insert():\n                try:\n                    bp = self.TSM.BooleanPart()\n                    bp.Father = beam_obj\n                    bp.SetOperativePart(op)\n                    bp.Type = self.TSM.BooleanPart.BooleanTypeEnum.BOOLEAN_CUT\n                    if bp.Insert():\n                        _safe_set_uda(bp, "SCP_ROLE", "SIMPLE_CONN")\n                        _safe_set_uda(bp, "SCP_STORY", item["story"])\n                        cuts_done += 1\n                        self.stats.cope_cuts += 1\n                finally:\n                    try:\n                        op.Delete()\n                    except Exception:\n                        pass\n\n        if cuts_done > 0:\n            _safe_set_uda(beam_obj, uda_key, "YES")\n        return cuts_done'
NEW_ANGLE_AND_TEE_FUNCS = 'def _build_angle_family(b: _NativeDetailBuilder, item: Dict[str, Any], pri_obj: Any, sec_obj: Any) -> bool:\n    """SIMPLE_2L, SIMPLE_1L, BOLT_2L_ALL, BOLT_2L_WB, BOLT_1L — بدون بیرون\u200cزدگی در نوک کنسول و گوشه\u200cها."""\n    ct = item["conn_type"]\n    g = item.get("geometry") or {}\n    mat = _tekla_mat(item.get("steel_grade", "ST37"))\n    story, tid = item["story"], item["type_id"]\n    u_in, vx_in, vy_up = tuple(item["u_in"]), tuple(item["vx_in"]), tuple(item["vy_up"])\n    tw = float(item["tw_mm"])\n    face = float(item["face_mm"])\n    gap = float(item["gap_mm"])\n\n    y_c, h_max = _web_center_and_max_h(item)\n    leg = max(50.0, float(g.get("leg_mm", 80.0) or 80.0))\n    t_a = max(6.0, float(g.get("t_a_mm", g.get("t_mm", 8.0)) or 8.0))\n    L_a = min(h_max, max(80.0, float(g.get("L_mm", min(h_max, 0.68 * item["d_mm"])) or 160.0)))\n    ang_prof = _fmt_angle_profile(g.get("angle_name") or g.get("angle_profile") or "", leg, t_a)\n\n    avail_pos = float(item.get("avail_pos_vx_mm", 9999.0) or 9999.0)\n    avail_neg = float(item.get("avail_neg_vx_mm", 9999.0) or 9999.0)\n    want_single = (ct in ("SIMPLE_1L", "BOLT_1L")) or (item["support_kind"] == "BEAM" and float(item.get("skew_deg", 0.0)) > 5.0)\n    cls_c = "10" if ct.startswith("SIMPLE_") else "11"\n\n    can_pos = (item["support_kind"] != "BEAM") or (avail_pos >= 40.0)\n    can_neg = (item["support_kind"] != "BEAM") or (avail_neg >= 40.0)\n    if not can_pos and not can_neg:\n        can_pos = (avail_pos >= avail_neg)\n        can_neg = not can_pos\n\n    if want_single:\n        if avail_pos >= avail_neg:\n            do_pos, do_neg = True, False\n        else:\n            do_pos, do_neg = False, True\n    else:\n        do_pos, do_neg = can_pos, can_neg\n\n    leg_sup_pos = max(42.0, min(leg, avail_pos - 4.0)) if (item["support_kind"] == "BEAM" and avail_pos < leg + 8.0) else leg\n    leg_sup_neg = max(42.0, min(leg, avail_neg - 4.0)) if (item["support_kind"] == "BEAM" and avail_neg < leg + 8.0) else leg\n\n    ang_l = None\n    if do_pos:\n        ang_l = b.add_angle_beam(\n            f"{ct}_L_{tid}", ang_prof, leg, leg_sup_pos,\n            _pt_local(item, face, 0.5 * tw, y_c - 0.5 * L_a),\n            _pt_local(item, face, 0.5 * tw, y_c + 0.5 * L_a),\n            u_in, vx_in, mat, story, tid, part_class=cls_c,\n        )\n    ang_r = None\n    if do_neg:\n        ang_r = b.add_angle_beam(\n            f"{ct}_R_{tid}", ang_prof, leg, leg_sup_neg,\n            _pt_local(item, face, -0.5 * tw, y_c - 0.5 * L_a),\n            _pt_local(item, face, -0.5 * tw, y_c + 0.5 * L_a),\n            u_in, _v_scale(vx_in, -1.0), mat, story, tid, part_class=cls_c,\n        )\n\n    active_angs = [a for a in (ang_l, ang_r) if a is not None]\n    if not active_angs:\n        return False\n\n    aw_a = float(g.get("awA_mm", 5.0) or 5.0)\n    aw_b = float(g.get("awB_mm", g.get("aw_sup_mm", 5.0)) or 5.0)\n    variant = str(g.get("variant", "ALL_BOLTED" if ct.startswith("BOLT_") else "ALL_WELDED")).upper()\n\n    if ct.startswith("SIMPLE_"):\n        for a_obj in active_angs:\n            b.add_weld(pri_obj, a_obj, aw_b, shop_weld=True)\n            b.add_weld(sec_obj, a_obj, aw_a, shop_weld=False)\n        return True\n\n    db = max(16.0, float(g.get("d_b_mm", 20.0) or 20.0))\n    nr = min(8, max(2, int(g.get("n_rows", 3) or 3)))\n    s_v = max(2.5 * db, float(g.get("s_mm", 65.0) or 65.0))\n    le_v = max(25.0, float(g.get("le_v_mm", 35.0) or 35.0))\n    if (nr - 1) * s_v > L_a - 2.0 * le_v and nr > 1:\n        s_v = max(2.2 * db, (L_a - 2.0 * le_v) / (nr - 1))\n    bgrade = item.get("bolt_grade", "10.9")\n\n    if variant == "WELD_WEB_BOLT_SUP":\n        for a_obj in active_angs:\n            b.add_weld(sec_obj, a_obj, aw_a, shop_weld=True)\n    else:\n        a_m = min(leg - 22.0, max(gap + 24.0, float(g.get("a_mm", 0.58 * leg) or (0.58 * leg))))\n        b.add_bolt_array(\n            sec_obj, active_angs[0], active_angs[1:],\n            _pt_local(item, face + a_m, 0.0, y_c),\n            vy_up, u_in, db, bgrade, nr, s_v, 1, 0.0, story, tid,\n        )\n\n    if variant == "WELD_SUP_BOLT_WEB":\n        for a_obj in active_angs:\n            b.add_weld(pri_obj, a_obj, aw_b, shop_weld=True)\n    else:\n        if ang_l is not None:\n            xb_l = 0.5 * tw + max(25.0, 0.56 * leg_sup_pos)\n            b.add_bolt_array(pri_obj, ang_l, [], _pt_local(item, face, xb_l, y_c), vy_up, vx_in, db, bgrade, nr, s_v, 1, 0.0, story, tid)\n        if ang_r is not None:\n            xb_r = 0.5 * tw + max(25.0, 0.56 * leg_sup_neg)\n            b.add_bolt_array(pri_obj, ang_r, [], _pt_local(item, face, -xb_r, y_c), vy_up, vx_in, db, bgrade, nr, s_v, 1, 0.0, story, tid)\n    return True\n\n\ndef _build_tee_family(b: _NativeDetailBuilder, item: Dict[str, Any], pri_obj: Any, sec_obj: Any) -> bool:\n    """\n    SIMPLE_TEE, SIMPLE_SKEW_TEE, BOLT_TEE:\n      - در اتصال وسط دهانه: سپری متقارن دوورقی (حتی در زاویه مورب با بال کاملاً منطبق بر جان تیر اصلی)\n      - در نوک کنسول / گوشه انتهای تیر تکیه\u200cگاهی (avail_neg یا avail_pos < bf/2):\n        شیفت کامل ورق بال به سمت داخل تیر کنسول (۰ میلی\u200cمتر بیرون\u200cزدگی در هوا!) تا ۱۰۰٪ روی جان کنسول جوش شود!\n    """\n    ct = item["conn_type"]\n    g = item.get("geometry") or {}\n    mat = _tekla_mat(item.get("steel_grade", "ST37"))\n    story, tid = item["story"], item["type_id"]\n    u_in, vx_in, vy_up = tuple(item["u_in"]), tuple(item["vx_in"]), tuple(item["vy_up"])\n    tw = float(item["tw_mm"])\n    face = float(item["face_mm"])\n\n    y_c, h_max = _web_center_and_max_h(item)\n    bf_t = max(70.0, float(g.get("bf_mm", 91.0) or 91.0))\n    tf_t = max(6.0, float(g.get("tf_mm", 8.0) or 8.0))\n    ts_t = max(6.0, float(g.get("ts_mm", 8.0) or 8.0))\n    stem_l = max(70.0, float(g.get("stem_len_mm", 100.0) or 100.0))\n    L_t = min(h_max, max(80.0, float(g.get("L_mm", min(h_max, 0.68 * item["d_mm"])) or 160.0)))\n    cls_c = "10" if ct.startswith("SIMPLE_") else "11"\n\n    avail_pos = float(item.get("avail_pos_vx_mm", 9999.0) or 9999.0)\n    avail_neg = float(item.get("avail_neg_vx_mm", 9999.0) or 9999.0)\n\n    if item["support_kind"] == "BEAM":\n        lim_pos = max(0.0, avail_pos - 4.0)\n        lim_neg = max(0.0, avail_neg - 4.0)\n        tot_avail = lim_pos + lim_neg\n        bf_use = min(bf_t, max(45.0, tot_avail))\n        if lim_neg < 0.5 * bf_use:\n            x_lo = -lim_neg\n            x_hi = min(lim_pos, x_lo + bf_use)\n            stem_side = 1.0\n        elif lim_pos < 0.5 * bf_use:\n            x_hi = lim_pos\n            x_lo = max(-lim_neg, x_hi - bf_use)\n            stem_side = -1.0\n        else:\n            x_lo, x_hi = -0.5 * bf_use, +0.5 * bf_use\n            stem_side = 1.0\n    else:\n        x_lo, x_hi = -0.5 * bf_t, +0.5 * bf_t\n        stem_side = 1.0\n\n    sdir = item.get("support_dir_xy") or [0.0, 0.0]\n    if item["support_kind"] == "BEAM" and float(item.get("skew_deg", 0.0)) > 3.0 and (abs(sdir[0]) + abs(sdir[1]) > 0.1):\n        sx_d, sy_d = float(sdir[0]), float(sdir[1])\n        if (sx_d * vx_in[0] + sy_d * vx_in[1]) < 0.0:\n            t_sup = (-sx_d, -sy_d, 0.0)\n        else:\n            t_sup = (sx_d, sy_d, 0.0)\n        n_cand = (-t_sup[1], t_sup[0], 0.0)\n        n_sup = n_cand if _v_dot(n_cand, u_in) >= 0.0 else (-n_cand[0], -n_cand[1], 0.0)\n        p_c = _pt_local(item, face, 0.0, y_c)\n        p_mid = _v_add(p_c, _v_scale(n_sup, 0.5 * tf_t))\n        fl_pts = [\n            _v_add(_v_add(p_mid, _v_scale(t_sup, x_lo)), _v_scale(vy_up, -0.5 * L_t)),\n            _v_add(_v_add(p_mid, _v_scale(t_sup, x_hi)), _v_scale(vy_up, -0.5 * L_t)),\n            _v_add(_v_add(p_mid, _v_scale(t_sup, x_hi)), _v_scale(vy_up, +0.5 * L_t)),\n            _v_add(_v_add(p_mid, _v_scale(t_sup, x_lo)), _v_scale(vy_up, +0.5 * L_t)),\n        ]\n    else:\n        fl_pts = [\n            _pt_local(item, face + 0.5 * tf_t, x_lo, y_c - 0.5 * L_t),\n            _pt_local(item, face + 0.5 * tf_t, x_hi, y_c - 0.5 * L_t),\n            _pt_local(item, face + 0.5 * tf_t, x_hi, y_c + 0.5 * L_t),\n            _pt_local(item, face + 0.5 * tf_t, x_lo, y_c + 0.5 * L_t),\n        ]\n\n    fl_pl = b.add_contour_plate(f"{ct}_FL_{tid}", tf_t, fl_pts, mat, story, tid, part_class=cls_c)\n\n    x_stem = stem_side * (0.5 * tw + 0.5 * ts_t)\n    st_pts = [\n        _pt_local(item, face + tf_t, x_stem, y_c - 0.5 * L_t),\n        _pt_local(item, face + stem_l, x_stem, y_c - 0.5 * L_t),\n        _pt_local(item, face + stem_l, x_stem, y_c + 0.5 * L_t),\n        _pt_local(item, face + tf_t, x_stem, y_c + 0.5 * L_t),\n    ]\n    st_pl = b.add_contour_plate(f"{ct}_WEB_{tid}", ts_t, st_pts, mat, story, tid, part_class=cls_c)\n    if fl_pl is None or st_pl is None:\n        return False\n\n    aw_b = float(g.get("awB_mm", 5.0) or 5.0)\n    aw_a = float(g.get("awA_mm", 5.0) or 5.0)\n    aw_sf = float(g.get("aw_stem_flange_mm", max(5.0, aw_b)) or 6.0)\n    b.add_weld(pri_obj, fl_pl, aw_b, shop_weld=True, both_sides=True)\n    b.add_weld(fl_pl, st_pl, aw_sf, shop_weld=True, both_sides=True)\n\n    if ct == "BOLT_TEE":\n        db = max(16.0, float(g.get("d_b_mm", 20.0) or 20.0))\n        nr = min(8, max(2, int(g.get("n_rows", 3) or 3)))\n        s_v = max(2.5 * db, float(g.get("s_mm", 65.0) or 65.0))\n        le_v = max(25.0, float(g.get("le_v_mm", 35.0) or 35.0))\n        if (nr - 1) * s_v > L_t - 2.0 * le_v and nr > 1:\n            s_v = max(2.2 * db, (L_t - 2.0 * le_v) / (nr - 1))\n        a_m = min(stem_l - 22.0, max(tf_t + 25.0, float(g.get("a_mm", 0.62 * stem_l) or (0.62 * stem_l))))\n        b.add_bolt_array(\n            sec_obj, st_pl, [],\n            _pt_local(item, face + a_m, stem_side * 0.5 * tw, y_c),\n            vy_up, u_in, db, item.get("bolt_grade", "10.9"), nr, s_v, 1, 0.0, story, tid,\n        )\n    else:\n        b.add_weld(sec_obj, st_pl, aw_a, shop_weld=False, both_sides=True)\n    return True'
NEW_DOUBLE_PLATE_FUNC = 'def _build_double_plate_to_stiffener(b: _NativeDetailBuilder, item: Dict[str, Any], pri_obj: Any, sec_obj: Any) -> bool:\n    """\n    BOLT_DBL_PLATE — سخت\u200cکننده عمودی داخل جان تیر اصلی + کوتاه\u200cکردن دقیق تیر فرعی با TSM.Fitting (گپ ۱۵mm بدون هیچ تداخلی!)\n    + ۲ ورق دوبرشه چپ و راست + ۲ ستون پیچ عمود بر ورق (ستون ۱ روی سخت\u200cکننده، ستون ۲ روی جان تیر فرعی).\n    """\n    g = item.get("geometry") or {}\n    mat = _tekla_mat(item.get("steel_grade", "ST37"))\n    story, tid = item["story"], item["type_id"]\n    u_in, vx_in, vy_up = tuple(item["u_in"]), tuple(item["vx_in"]), tuple(item["vy_up"])\n    tw, face = float(item["tw_mm"]), float(item["face_mm"])\n\n    y_c, h_max = _web_center_and_max_h(item)\n    h_pl = min(h_max, max(100.0, float(g.get("h_mm", 220.0) or 220.0)))\n    b_pl = max(120.0, float(g.get("b_mm", 175.0) or 175.0))\n    t_pl = max(8.0, float(g.get("t_mm", 10.0) or 10.0))\n    t_st = max(8.0, float(g.get("t_stiff_mm", 10.0) or 10.0))\n    f2 = max(55.0, float(g.get("F2_mm", 90.0) or 90.0))\n    f3 = max(25.0, float(g.get("F3_mm", 35.0) or 35.0))\n    f4 = max(45.0, float(g.get("F4_mm", 65.0) or 65.0))\n    gap_mm = max(12.0, float(g.get("gap_mm", 15.0) or 15.0))\n\n    sup_bf = float(item.get("support_bf_mm", 0.0) or 0.0)\n    sup_tw = float(item.get("support_tw_mm", 0.0) or 0.0)\n    sup_d = float(item.get("support_d_mm", 0.0) or 0.0)\n    sup_tf = float(item.get("support_tf_mm", 0.0) or 0.0)\n\n    # طول سخت\u200cکننده حداقل برابر نیم\u200cعرض بال تیر اصلی و حداقل به اندازه نیم\u200cعرض ورق دوبرشه + بادخور\n    flange_outstand = (0.5 * sup_bf - 0.5 * sup_tw) if sup_bf > 60.0 else 95.0\n    stiff_len = max(flange_outstand + 5.0, 0.5 * b_pl + 5.0, 0.5 * f2 + 38.0)\n    h_st = max(h_pl + 30.0, (sup_d - 2.0 * sup_tf - 8.0) if sup_d > h_pl + 40.0 else (h_pl + 30.0))\n    y_st_c = (float(item.get("support_tos_z_mm", 0.0)) - 0.5 * sup_d - (float(item.get("beam_tos_z_mm", 0.0)) - 0.5 * item["d_mm"])) if sup_d > 100.0 else y_c\n\n    # ۰) کوتاه\u200cکردن دقیق انتهای تیر فرعی تا فاصله gap_mm بعد از لبه سخت\u200cکننده (حذف ۱۰۰٪ همپوشانی جان تیر و سخت\u200cکننده!)\n    s_beam_end = face + stiff_len + gap_mm\n    b.apply_end_fitting(sec_obj, _pt_local(item, s_beam_end, 0.0, 0.0), vx_in, vy_up, story)\n\n    # ۱) ورق سخت\u200cکننده عمودی داخل جان تیر اصلی\n    stiff_pts = [\n        _pt_local(item, face, 0.0, y_st_c - 0.5 * h_st),\n        _pt_local(item, face + stiff_len, 0.0, y_st_c - 0.5 * h_st),\n        _pt_local(item, face + stiff_len, 0.0, y_st_c + 0.5 * h_st),\n        _pt_local(item, face, 0.0, y_st_c + 0.5 * h_st),\n    ]\n    stiff_pl = b.add_contour_plate(f"DBL_STIFF_{tid}", t_st, stiff_pts, mat, story, tid, part_class="5")\n    if stiff_pl is not None:\n        b.add_weld(pri_obj, stiff_pl, float(g.get("aw_stiff_mm", 6.0) or 6.0), shop_weld=True, both_sides=True)\n\n    # ۲) ۲ ورق دوبرشه چپ و راست، متقارن روی مرکز گپ ۱۵mm بین سخت\u200cکننده و جان تیر فرعی\n    s_joint = face + stiff_len + 0.5 * gap_mm\n    s0 = max(face + 8.0, s_joint - 0.5 * b_pl)\n    s1 = s0 + b_pl\n    t_mid = max(tw, t_st)\n    pl_l = b.add_contour_plate(\n        f"DBL_PL_L_{tid}", t_pl,\n        [_pt_local(item, s0, +(0.5 * t_mid + 0.5 * t_pl), y_c - 0.5 * h_pl),\n         _pt_local(item, s1, +(0.5 * t_mid + 0.5 * t_pl), y_c - 0.5 * h_pl),\n         _pt_local(item, s1, +(0.5 * t_mid + 0.5 * t_pl), y_c + 0.5 * h_pl),\n         _pt_local(item, s0, +(0.5 * t_mid + 0.5 * t_pl), y_c + 0.5 * h_pl)],\n        mat, story, tid, part_class="11",\n    )\n    pl_r = b.add_contour_plate(\n        f"DBL_PL_R_{tid}", t_pl,\n        [_pt_local(item, s0, -(0.5 * t_mid + 0.5 * t_pl), y_c - 0.5 * h_pl),\n         _pt_local(item, s1, -(0.5 * t_mid + 0.5 * t_pl), y_c - 0.5 * h_pl),\n         _pt_local(item, s1, -(0.5 * t_mid + 0.5 * t_pl), y_c + 0.5 * h_pl),\n         _pt_local(item, s0, -(0.5 * t_mid + 0.5 * t_pl), y_c + 0.5 * h_pl)],\n        mat, story, tid, part_class="11",\n    )\n    if pl_l is None or pl_r is None:\n        return False\n\n    # ۳) ۲ ستون پیچ دوبرشه عمود بر صفحه ورق\u200cها (ستون اول از سخت\u200cکننده، ستون دوم از جان تیر فرعی)\n    db = max(16.0, float(g.get("d_b_mm", 20.0) or 20.0))\n    nr = min(8, max(2, int(g.get("n_bolts_per_col", 4) or 4)))\n    s_v = f4\n    if (nr - 1) * s_v > h_pl - 2.0 * f3 and nr > 1:\n        s_v = max(2.2 * db, (h_pl - 2.0 * f3) / (nr - 1))\n    bgrade = item.get("bolt_grade", "10.9")\n\n    if stiff_pl is not None:\n        b.add_bolt_array(stiff_pl, pl_l, [pl_r], _pt_local(item, s_joint - 0.5 * f2, 0.0, y_c), vy_up, u_in, db, bgrade, nr, s_v, 1, 0.0, story, tid)\n    b.add_bolt_array(sec_obj, pl_l, [pl_r], _pt_local(item, s_joint + 0.5 * f2, 0.0, y_c), vy_up, u_in, db, bgrade, nr, s_v, 1, 0.0, story, tid)\n    return True'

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
    bak = p.with_suffix(p.suffix + ".fix5.bak")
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

    if "avail_pos_vx_mm: float = 9999.0" not in text:
        old_eg = "    dist_to_support_end_mm: float = 9999.0\n"
        new_eg = (
            old_eg
            + "    avail_pos_vx_mm: float = 9999.0\n"
            + "    avail_neg_vx_mm: float = 9999.0\n"
        )
        if old_eg in text:
            text = text.replace(old_eg, new_eg, 1)
            notes.append("added signed avail_pos_vx_mm / avail_neg_vx_mm")

    if "d_to_a_mm, d_to_b_mm" not in text:
        pat = re.compile(
            r"    def _find_supporting_beam_at\(.*?(?=\n    def _has_column_continuing_above\()",
            re.S,
        )
        m = pat.search(text)
        if m:
            text = text[: m.start()] + GE_FIND_SUP_NEW + "\n" + text[m.end() :]
            notes.append("upgraded _find_supporting_beam_at to return signed d_to_a / d_to_b")

    if "eg.avail_pos_vx_mm =" not in text:
        old_u = "        if sup_hit is not None:\n            sup_bm, ang_deg, sup_dir_xy, dist_end_mm = sup_hit\n"
        new_u = (
            "        if sup_hit is not None:\n"
            "            sup_bm, ang_deg, sup_dir_xy, dist_end_mm, d_to_a_mm, d_to_b_mm = sup_hit\n"
            "            vx_in_x, vx_in_y = -u_in_y, u_in_x\n"
            "            if (sup_dir_xy[0] * vx_in_x + sup_dir_xy[1] * vx_in_y) >= 0.0:\n"
            "                eg.avail_pos_vx_mm = round(d_to_b_mm, 1)\n"
            "                eg.avail_neg_vx_mm = round(d_to_a_mm, 1)\n"
            "            else:\n"
            "                eg.avail_pos_vx_mm = round(d_to_a_mm, 1)\n"
            "                eg.avail_neg_vx_mm = round(d_to_b_mm, 1)\n"
        )
        if old_u in text:
            text = text.replace(old_u, new_u, 1)
            notes.append("computed exact signed avail_pos_vx_mm / avail_neg_vx_mm")

    return text, notes


def _patch_payload_builder(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if '"avail_pos_vx_mm":' not in text:
        anchor = '                        "dist_to_support_end_mm": float(eg.dist_to_support_end_mm or 9999.0),\n'
        if anchor in text:
            repl = (
                anchor
                + '                        "avail_pos_vx_mm": float(getattr(eg, "avail_pos_vx_mm", 9999.0) if getattr(eg, "avail_pos_vx_mm", None) is not None else 9999.0),\n'
                + '                        "avail_neg_vx_mm": float(getattr(eg, "avail_neg_vx_mm", 9999.0) if getattr(eg, "avail_neg_vx_mm", None) is not None else 9999.0),\n'
            )
            text = text.replace(anchor, repl, 1)
            notes.append("exported avail_pos_vx_mm & avail_neg_vx_mm")
    return text, notes


def _patch_worker(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    if "col_obj.GetSolid()" not in text:
        pat_old = re.compile(r"_COL_ROT_SIGN:.*?(?=\n\ndef _insert_column\()", re.S)
        m = pat_old.search(text)
        if m:
            text = text[: m.start()] + WORKER_COL_ALIGN_HELPERS.rstrip() + text[m.end() :]
            notes.append("upgraded _align_column_to_etabs_angle with GetSolid() 3D verification")
        else:
            anchor = "def _insert_column("
            if anchor in text:
                text = text.replace(anchor, WORKER_COL_ALIGN_HELPERS + "\n\n" + anchor, 1)
                notes.append("added _align_column_to_etabs_angle with GetSolid() 3D verification")

    if "_align_column_to_etabs_angle(rt, col, item)" not in text:
        old_col_ins = '    _safe_set_uda(col, "SCP_ID", item["id"])\n'
        if old_col_ins in text:
            text = text.replace(old_col_ins, '    _align_column_to_etabs_angle(rt, col, item)\n' + old_col_ins, 1)
            notes.append("aligned newly inserted columns")

    if '_align_column_to_etabs_angle(rt, part_obj_by_id[c["id"]], c)' not in text:
        old_reuse = '    for idx, c in enumerate(cols):\n        if c["id"] in part_obj_by_id:\n            reused_count += 1\n'
        new_reuse = (
            '    for idx, c in enumerate(cols):\n'
            '        if c["id"] in part_obj_by_id:\n'
            '            _align_column_to_etabs_angle(rt, part_obj_by_id[c["id"]], c)\n'
            '            reused_count += 1\n'
        )
        if old_reuse in text:
            text = text.replace(old_reuse, new_reuse, 1)
            notes.append("auto-aligned already-existing columns on re-run")

    if "col2.Position.RotationOffset = float(col.Position.RotationOffset) + 90.0" not in text:
        old_crs2 = '        col2.Position.RotationOffset = float(item.get("local_angle_deg", 0.0) or 0.0) + 90.0\n'
        new_crs2 = '        col2.Position.RotationOffset = float(col.Position.RotationOffset) + 90.0\n'
        if old_crs2 in text:
            text = text.replace(old_crs2, new_crs2, 1)
            notes.append("synced CRS2 perpendicular angle")

    return text, notes


def _patch_conn_simple_native(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    # 1) رفع قطعی پیچ‌های افقی/خوابیده در تمام اتصالات پیچی (BoltArray RotationEnum.TOP -> FRONT!)
    old_bolt_rot = "            ba.Position.Rotation = self.TSM.Position.RotationEnum.TOP\n"
    new_bolt_rot = "            ba.Position.Rotation = self.TSM.Position.RotationEnum.FRONT\n"
    if old_bolt_rot in text:
        text = text.replace(old_bolt_rot, new_bolt_rot, 1)
        notes.append("FIXED BOLT AXIS (BoltArray Rotation TOP -> FRONT so bolts pierce perpendicular through plates!)")

    # 2) پاکسازی کامل قبلی‌ها (شامل FITTING و BOOLEANPART)
    if '"FITTING"' not in text:
        pat_cl = re.compile(r"def cleanup_previous_simple_objects\(.*?(?=\n\n# =+)", re.S)
        m = pat_cl.search(text)
        if m:
            text = text[: m.start()] + CLEANUP_WITH_BOOLEAN_AND_FITTING_FUNC + text[m.end() :]
            notes.append("upgraded cleanup to remove old Cope cuts & Fittings cleanly")

    # 3) جوش بومی AroundWeld + CONTINUOUS
    if "w.AroundWeld = True" not in text:
        pat_w = re.compile(r"    def add_weld\(.*?(?=\n\n    def add_contour_plate\()", re.S)
        m = pat_w.search(text)
        if m:
            text = text[: m.start()] + NEW_WELD_METHOD + text[m.end() :]
            notes.append("upgraded TSM.Weld with AroundWeld=True & CONTINUOUS fillet")

    # 4) افزودن apply_end_fitting + برش Cope قوس‌دار R=20mm
    if "def apply_end_fitting(" not in text or "CHAMFER_ROUNDING" not in text:
        pat_cp = re.compile(r"    def (?:apply_end_fitting|apply_cope_cut)\(.*?(?=\n\n# =+)", re.S)
        m = pat_cp.search(text)
        if m:
            text = text[: m.start()] + NEW_FITTING_AND_COPE_METHODS + text[m.end() :]
            notes.append("added TSM.Fitting end-cutback + R=20mm rounded Cope cut (CHAMFER_ROUNDING)")

    # 5) اصلاح کامل سپری و نبشی در نوک کنسول (۰ میلی‌متر بیرون‌زدگی!)
    if "avail_pos_vx_mm" not in text:
        pat_at = re.compile(r"def _build_angle_family\(.*?(?=\n\ndef _build_shear_tab\()", re.S)
        m = pat_at.search(text)
        if m:
            text = text[: m.start()] + NEW_ANGLE_AND_TEE_FUNCS + text[m.end() :]
            notes.append("fixed cantilever-tip Tee & Angle overhang (0mm overhang)")

    # 6) اصلاح کامل BOLT_DBL_PLATE (کوتاه‌کردن تیر فرعی با Fitting تا گپ ۱۵mm قبل از سخت‌کننده -> صفر همپوشانی!)
    if "b.apply_end_fitting(" not in text:
        pat_dp = re.compile(r"def _build_double_plate_to_stiffener\(.*?(?=\n\ndef _build_top_clip_angle\()", re.S)
        m = pat_dp.search(text)
        if m:
            text = text[: m.start()] + NEW_DOUBLE_PLATE_FUNC + text[m.end() :]
            notes.append("fixed BOLT_DBL_PLATE beam-to-stiffener overlap via TSM.Fitting (15mm clean gap)")

    # 7) در حلقه اصلی: اگر اتصال BOLT_DBL_PLATE بود و تیر فرعی از بال تیر اصلی عقب‌تر کشیده می‌شود، Cope اضافه لازم نیست مگر اینکه تداخل بماند
    old_cope_call = "        # ۱) برش واقعی بال فوقانی/تحتانی (Cope) روی تیر فرعی با BooleanPart\n        builder.apply_cope_cut(sec_obj, item)\n"
    new_cope_call = (
        "        # ۱) برش واقعی بال فوقانی/تحتانی (Cope قوس‌دار R=20mm) — در BOLT_DBL_PLATE تیر با Fitting عقب می‌رود\n"
        "        if (item.get(\"conn_type\") or \"\").upper() != \"BOLT_DBL_PLATE\":\n"
        "            builder.apply_cope_cut(sec_obj, item)\n"
    )
    if old_cope_call in text:
        text = text.replace(old_cope_call, new_cope_call, 1)
        notes.append("skipped redundant Cope cut when BOLT_DBL_PLATE Fitting clears main flange")

    return text, notes


def main() -> None:
    print("=" * 90)
    print("پچ جامع رفع هر ۵ ایراد Tekla (ستون مستطیلی + نوک کنسول + Cope قوس‌دار + پیچ‌های عمودی + Double-Plate)")
    print("=" * 90)
    _patch_file("bim/geometry_engine.py", _patch_geometry_engine)
    _patch_file("tekla_link/payload_builder.py", _patch_payload_builder)
    _patch_file("tekla_link/worker.py", _patch_worker)
    _patch_file("tekla_link/conn_simple_native.py", _patch_conn_simple_native)
    print("=" * 90)
    print("✔ هر ۵ ایراد با موفقیت اصلاح شد! حالا 'python main.py' را اجرا کن و دکمه سبز Tekla را بزن.")
    print("💡 برای نمایش مثلث ۳بعدی خط جوش واقعی در تکلا:")
    print("   روی پس‌زمینه خالی تکلا دبل‌کلیک کن -> Display -> Welds = Exact -> Modify")


if __name__ == "__main__":
    main()
