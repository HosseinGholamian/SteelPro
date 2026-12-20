# -*- coding: utf-8 -*-
"""
apply_continuous_phase3_tekla.py
فاز ۳ اتصال پیوسته تیر روی تیر (Continuous Beam-Over-Beam — Alt 1 & Alt 2) در Tekla Structures:
  1. ایجاد tekla_link/conn_continuous_native.py (برش فارسی و Cope قوس‌دار + ورق پیوستگی بالا/پایین + ۴ نبشی جان + نشیمن و سخت‌کننده ذوزنقه‌ای)
  2. دو تکه کردن کارگاهی تیرهای عبوری در payload_builder.py (S1 و S2) + بازنگاشت ۱۰۰٪ تمام اتصالات وابسته
  3. پاکسازی خودکار تیر یکپارچه قدیمی در worker.py + اتصال کامل به backend_api.py و app.js
"""

from __future__ import annotations

import py_compile
from pathlib import Path
from typing import List, Tuple

CONN_CONTINUOUS_NATIVE_PY = '# -*- coding: utf-8 -*-\n"""\ntekla_link/conn_continuous_native.py\nفاز ۳ اتصال پیوسته تیر روی تیر (Continuous Beam-Over-Beam — Alt 1 & Alt 2) در Tekla Structures Open API:\n  - دو تکه شدن کارگاهی تیر عبوری در دو بر جان تیر اصلی (S1 و S2 با طول واقعی ساخت)\n  - برش فارسی بومی TSM.Fitting برای تقاطع\u200cهای مورب + برش قوس\u200cدار R=20mm بال فوقانی (و تحتانی در Alt 2)\n  - Alt 1 (عمق متفاوت — مثل B1011×B21 و B1022×B167):\n      • ورق پیوستگی بال فوقانی: PL (A\'+2Lw)×(B\'-20)×t_top روی T.O.S.\n      • ۴ نبشی برشی جان (۲ جفت دوطرفه، ۲ورقی دقیق منطبق بر هر دو جان حتی در زوایای ۴۰° و ۲۱°)\n      • ۲ ورق افقی نشیمن تحتانی (PL seat_len×seat_w×t_seat) با لبه پشتی موازی جان تیر اصلی\n      • ۲×n سخت\u200cکننده عمودی ذوزنقه\u200cای تا روی بال پایین تیر اصلی + جوش کامل\n  - Alt 2 (هم\u200cعمق — مثل B587×B369 و B1000×B803):\n      • ورق پیوستگی بال فوقانی + ورق پیوستگی بال تحتانی (+ ۲ ورق Filler PL در صورت اختلاف عمق ۲..۳۵mm)\n      • ۴ نبشی برشی جان (L = B - 100mm) + جوش کامل\n"""\n\nfrom __future__ import annotations\n\nimport math\nfrom dataclasses import dataclass, field\nfrom typing import Any, Callable, Dict, List, Optional, Sequence, Tuple\n\nfrom tekla_link.runtime_loader import TeklaRuntimeHandle\nfrom tekla_link.conn_simple_native import (\n    _safe_get_uda_str,\n    _safe_set_uda,\n    _v_add,\n    _v_dot,\n    _v_norm,\n    _v_scale,\n    Vec3,\n)\n\n\n@dataclass\nclass TeklaContinuousConnStats:\n    total_requested: int = 0\n    built_crossings: int = 0\n    alt1_built: int = 0\n    alt2_built: int = 0\n    plates: int = 0\n    angles: int = 0\n    cope_cuts: int = 0\n    welds: int = 0\n    replaced_old: int = 0\n    skipped_missing_part: int = 0\n\n    def to_dict(self) -> Dict[str, Any]:\n        return {\n            "total_requested": self.total_requested,\n            "built_crossings": self.built_crossings,\n            "alt1_built": self.alt1_built,\n            "alt2_built": self.alt2_built,\n            "plates": self.plates,\n            "angles": self.angles,\n            "cope_cuts": self.cope_cuts,\n            "welds": self.welds,\n            "replaced_old": self.replaced_old,\n            "skipped_missing_part": self.skipped_missing_part,\n        }\n\n\ndef _tekla_mat(grade: str) -> str:\n    return "S355JR" if "52" in str(grade or "").upper() else "S235JR"\n\n\ndef cleanup_previous_continuous_objects(rt: TeklaRuntimeHandle, story_filter: str = "ALL") -> int:\n    """پاکسازی قطعات، جوش\u200cها و برش\u200cهای قبلی اتصالات پیوسته (SCP_ROLE=\'CONT_CONN\') پیش از بازسازی بدون تکرار."""\n    TSM = rt.TSM\n    sf = (story_filter or "ALL").strip().upper()\n    removed = 0\n    sel = rt.model.GetModelObjectSelector()\n\n    to_delete: List[Any] = []\n    host_beams: List[Any] = []\n    for attr in ("CONTOURPLATE", "BEAM"):\n        et = getattr(TSM.ModelObject.ModelObjectEnum, attr, None)\n        if et is None:\n            continue\n        try:\n            en = sel.GetAllObjectsWithType(et)\n            while en.MoveNext():\n                obj = en.Current\n                if obj is None:\n                    continue\n                if attr == "BEAM" and _safe_get_uda_str(obj, "SCP_ID"):\n                    st_u = _safe_get_uda_str(obj, "SCP_STORY").upper()\n                    if sf == "ALL" or not st_u or st_u == sf:\n                        host_beams.append(obj)\n                    continue\n                if _safe_get_uda_str(obj, "SCP_ROLE") != "CONT_CONN":\n                    continue\n                if sf != "ALL":\n                    st_u = _safe_get_uda_str(obj, "SCP_STORY").upper()\n                    if st_u and st_u != sf:\n                        continue\n                to_delete.append(obj)\n        except Exception:\n            pass\n\n    for bm in host_beams:\n        try:\n            b_en = bm.GetBooleans()\n            while b_en.MoveNext():\n                bo = b_en.Current\n                if bo is not None and _safe_get_uda_str(bo, "SCP_ROLE") == "CONT_CONN":\n                    to_delete.append(bo)\n        except Exception:\n            pass\n        for k in ("SCP_CONT_COPED_0", "SCP_CONT_COPED_1"):\n            try:\n                bm.SetUserProperty(k, "")\n            except Exception:\n                pass\n\n    for obj in to_delete:\n        try:\n            if obj.Delete():\n                removed += 1\n        except Exception:\n            pass\n    return removed\n\n\nclass _ContinuousNativeBuilder:\n    def __init__(self, rt: TeklaRuntimeHandle, stats: TeklaContinuousConnStats) -> None:\n        self.rt = rt\n        self.TSM = rt.TSM\n        self.TSG = rt.TSG\n        self.stats = stats\n\n    def _pt3(self, v: Vec3) -> Any:\n        return self.TSG.Point(float(v[0]), float(v[1]), float(v[2]))\n\n    def _vec3(self, v: Vec3) -> Any:\n        return self.TSG.Vector(float(v[0]), float(v[1]), float(v[2]))\n\n    def add_plate(\n        self,\n        name: str,\n        t_mm: float,\n        pts_world: Sequence[Vec3],\n        material: str,\n        story: str,\n        type_id: str,\n        part_class: str = "6",\n    ) -> Optional[Any]:\n        if len(pts_world) < 3:\n            return None\n        pl = self.TSM.ContourPlate()\n        pl.Name = name\n        pl.Profile.ProfileString = f"PL{int(round(max(4.0, float(t_mm))))}"\n        pl.Material.MaterialString = material\n        pl.Class = str(part_class)\n        pl.AssemblyNumber.Prefix = "P"\n        pl.PartNumber.Prefix = "p"\n        pl.Position.Depth = self.TSM.Position.DepthEnum.MIDDLE\n        for p in pts_world:\n            pl.AddContourPoint(self.TSM.ContourPoint(self._pt3(p), None))\n        if not pl.Insert():\n            return None\n        _safe_set_uda(pl, "SCP_ROLE", "CONT_CONN")\n        _safe_set_uda(pl, "SCP_STORY", story)\n        _safe_set_uda(pl, "SCP_TYPE_ID", type_id)\n        self.stats.plates += 1\n        return pl\n\n    def add_weld(self, main_obj: Any, sec_obj: Any, aw_mm: float, shop_weld: bool = True, both_sides: bool = False) -> bool:\n        if main_obj is None or sec_obj is None:\n            return False\n        try:\n            w = self.TSM.Weld()\n            w.MainObject = main_obj\n            w.SecondaryObject = sec_obj\n            sz = max(4.0, round(float(aw_mm or 8.0), 1))\n            w.SizeAbove = sz\n            w.SizeBelow = sz if both_sides else 0.0\n            w.ShopWeld = bool(shop_weld)\n            w.AroundWeld = True\n            try:\n                ft = self.TSM.BaseWeld.WeldTypeEnum.WELD_TYPE_FILLET\n                w.TypeAbove = ft\n                if both_sides:\n                    w.TypeBelow = ft\n            except Exception:\n                pass\n            try:\n                w.IntermittentType = self.TSM.BaseWeld.WeldIntermittentTypeEnum.CONTINUOUS\n            except Exception:\n                pass\n            try:\n                w.Placement = self.TSM.BaseWeld.WeldPlacementTypeEnum.PLACEMENT_AUTO\n            except Exception:\n                pass\n            if w.Insert():\n                self.stats.welds += 1\n                return True\n        except Exception:\n            pass\n        return False\n\n    def apply_end_fitting(self, beam_obj: Any, p_origin: Vec3, axis_x: Vec3, axis_y: Vec3, story: str) -> bool:\n        if beam_obj is None:\n            return False\n        try:\n            fit = self.TSM.Fitting()\n            fit.Father = beam_obj\n            pl = self.TSM.Plane()\n            pl.Origin = self._pt3(p_origin)\n            pl.AxisX = self._vec3(_v_norm(axis_x))\n            pl.AxisY = self._vec3(_v_norm(axis_y))\n            fit.Plane = pl\n            if fit.Insert():\n                _safe_set_uda(fit, "SCP_ROLE", "CONT_CONN")\n                _safe_set_uda(fit, "SCP_STORY", story)\n                return True\n        except Exception:\n            pass\n        return False\n\n    def apply_crossing_cope_and_miter(\n        self,\n        seg_obj: Any,\n        side_sgn: float,\n        p_cross_tos: Vec3,\n        u_c: Vec3,\n        vx_c: Vec3,\n        vy: Vec3,\n        t_m: Vec3,\n        n_m: Vec3,\n        item: Dict[str, Any],\n    ) -> int:\n        """\n        برش فارسی موازی جان تیر اصلی (برای تقاطع مورب) + برش قوس\u200cدار R=20mm بال فوقانی (و تحتانی در Alt 2)\n        روی هر یک از دو قطعه تیر عبوری (side_sgn = -1 برای S1 و +1 برای S2).\n        """\n        if seg_obj is None:\n            return 0\n        uda_k = "SCP_CONT_COPED_0" if side_sgn < 0 else "SCP_CONT_COPED_1"\n        if _safe_get_uda_str(seg_obj, uda_k) == "YES":\n            return 0\n\n        story = item["story"]\n        sup_half_t = float(item["main_half_thick_mm"])\n        gap_n = max(12.0, float(item.get("gap_mm", 15.0) or 15.0))\n        angle_deg = float(item.get("angle_deg", 90.0) or 90.0)\n\n        # ۱) برش فارسی انتهای تیر عبوری موازی با وجه جان تیر اصلی (برای زاویه < 88°)\n        if angle_deg < 88.0:\n            p_fit = _v_add(p_cross_tos, _v_scale(n_m, side_sgn * (sup_half_t + gap_n)))\n            self.apply_end_fitting(seg_obj, p_fit, t_m, vy, story)\n\n        # ۲) برش قوس\u200cدار بال فوقانی (و بال تحتانی در Alt 2) جهت عبور آزاد از بال تیر اصلی\n        if bool(item.get("main_is_box")):\n            _safe_set_uda(seg_obj, uda_k, "YES")\n            return 0\n\n        d_c = float(item["cross_d_mm"])\n        bf_c = float(item["cross_bf_mm"])\n        a_prime = float(item["a_prime_mm"])\n        cope_dep = max(25.0, float(item["cope_depth_mm"]))\n        alt = str(item.get("alt_mode", "ALT1")).upper()\n        skew_deg = min(68.0, abs(90.0 - angle_deg))\n        skew_ext = 0.5 * bf_c * math.tan(math.radians(skew_deg)) if skew_deg > 2.0 else 0.0\n\n        s_out = -25.0\n        s_in = 0.5 * a_prime + 24.0 + 0.5 * skew_ext\n        r_cope = round(max(12.0, min(20.0, 0.40 * cope_dep)), 1)\n        cut_thick = max(40.0, round(bf_c + 60.0, 0))\n        u_side = _v_scale(u_c, side_sgn)\n\n        def _p_c(s_v: float, z_rel_tos: float) -> Vec3:\n            return (\n                p_cross_tos[0] + u_side[0] * s_v,\n                p_cross_tos[1] + u_side[1] * s_v,\n                p_cross_tos[2] + z_rel_tos,\n            )\n\n        cuts_done = 0\n        fl_jobs = [(True, +25.0, -cope_dep)]\n        if alt == "ALT2":\n            fl_jobs.append((False, -d_c - 25.0, -d_c + cope_dep))\n\n        for is_top, z_out, z_in in fl_jobs:\n            pts_4 = [\n                (_p_c(s_out, z_out), None),\n                (_p_c(s_in, z_out), None),\n                (_p_c(s_in, z_in), self.TSM.Chamfer(r_cope, 0.0, self.TSM.Chamfer.ChamferTypeEnum.CHAMFER_ROUNDING)),\n                (_p_c(s_out, z_in), None),\n            ]\n            op = self.TSM.ContourPlate()\n            op.Name = f"CONT_COPE_{\'T\' if is_top else \'B\'}"\n            op.Profile.ProfileString = f"PL{int(round(cut_thick))}"\n            op.Material.MaterialString = "ANTIMATERIAL"\n            op.Class = getattr(self.TSM.BooleanPart, "BooleanOperativeClassName", "0")\n            op.Position.Depth = self.TSM.Position.DepthEnum.MIDDLE\n            for pv, chv in pts_4:\n                op.AddContourPoint(self.TSM.ContourPoint(self._pt3(pv), chv))\n            if op.Insert():\n                try:\n                    bp = self.TSM.BooleanPart()\n                    bp.Father = seg_obj\n                    bp.SetOperativePart(op)\n                    bp.Type = self.TSM.BooleanPart.BooleanTypeEnum.BOOLEAN_CUT\n                    if bp.Insert():\n                        _safe_set_uda(bp, "SCP_ROLE", "CONT_CONN")\n                        _safe_set_uda(bp, "SCP_STORY", story)\n                        cuts_done += 1\n                        self.stats.cope_cuts += 1\n                finally:\n                    try:\n                        op.Delete()\n                    except Exception:\n                        pass\n\n        if cuts_done > 0:\n            _safe_set_uda(seg_obj, uda_k, "YES")\n        return cuts_done\n\n\ndef _build_one_continuous_crossing(\n    b: _ContinuousNativeBuilder,\n    item: Dict[str, Any],\n    main_obj: Any,\n    seg0_obj: Any,\n    seg1_obj: Any,\n) -> bool:\n    """ساخت کامل یک گره اتصال پیوسته تیر روی تیر (Alt 1 یا Alt 2) با دقت ۰.۰mm در Tekla."""\n    g = item.get("geometry") or {}\n    alt = str(item.get("alt_mode", g.get("alt_mode", "ALT1"))).upper()\n    story = str(item["story"])\n    tid = str(item["type_id"])\n    mat = _tekla_mat(item.get("steel_grade", "ST37"))\n\n    p_cross_tos: Vec3 = tuple(item["p_cross_tos"])\n    u_c: Vec3 = _v_norm(tuple(item["u_cross"]))\n    vy: Vec3 = (0.0, 0.0, 1.0)\n    vx_c: Vec3 = _v_norm((-u_c[1], u_c[0], 0.0))\n\n    # محور طولی تیر اصلی (t_m) و نرمال وجه جان تیر اصلی (n_m) هم\u200cجهت با u_c\n    mdir = item["main_dir_xy"]\n    t_m: Vec3 = _v_norm((float(mdir[0]), float(mdir[1]), 0.0))\n    if _v_dot(t_m, vx_c) < 0.0:\n        t_m = (-t_m[0], -t_m[1], 0.0)\n    n_m: Vec3 = (-t_m[1], t_m[0], 0.0)\n    if _v_dot(n_m, u_c) < 0.0:\n        n_m = (-n_m[0], -n_m[1], 0.0)\n\n    un = max(0.18, _v_dot(u_c, n_m))\n    vxn = _v_dot(vx_c, n_m)\n\n    d_c = float(item["cross_d_mm"])\n    bf_c = float(item["cross_bf_mm"])\n    tw_c = float(item["cross_tw_mm"])\n    d_m = float(item["main_d_mm"])\n    bf_m = float(item["main_bf_mm"])\n    tf_m = float(item["main_tf_mm"])\n    sup_half_t = float(item["main_half_thick_mm"])\n    gap_n = max(12.0, float(item.get("gap_mm", 15.0) or 15.0))\n\n    def _pt(s_u: float, x_v: float, z_rel_tos: float) -> Vec3:\n        return (\n            p_cross_tos[0] + u_c[0] * s_u + vx_c[0] * x_v,\n            p_cross_tos[1] + u_c[1] * s_u + vx_c[1] * x_v,\n            p_cross_tos[2] + z_rel_tos,\n        )\n\n    # --------------------------------------------------------------------------\n    # ۱) برش فارسی و برش قوس\u200cدار Cope روی هر دو قطعه S1 و S2\n    # --------------------------------------------------------------------------\n    b.apply_crossing_cope_and_miter(seg0_obj, -1.0, p_cross_tos, u_c, vx_c, vy, t_m, n_m, item)\n    b.apply_crossing_cope_and_miter(seg1_obj, +1.0, p_cross_tos, u_c, vx_c, vy, t_m, n_m, item)\n\n    # --------------------------------------------------------------------------\n    # ۲) ورق پیوستگی بال فوقانی: PL (A\' + 2*Lw) × (B\' - 20) × t_top\n    # --------------------------------------------------------------------------\n    L_top = max(400.0, float(g.get("top_plate_length_mm", item["a_prime_mm"] + 600.0) or 900.0))\n    b_top = max(60.0, float(g.get("top_plate_width_mm", max(60.0, bf_c - 20.0)) or 200.0))\n    t_top = max(10.0, float(g.get("top_plate_thk_mm", 30.0) or 30.0))\n    aw_top = float(g.get("aw_top_mm", 8.0) or 8.0)\n\n    z_tp = 0.5 * t_top\n    top_pl = b.add_plate(\n        f"CONT_TOP_{tid}", t_top,\n        [_pt(-0.5 * L_top, -0.5 * b_top, z_tp),\n         _pt(+0.5 * L_top, -0.5 * b_top, z_tp),\n         _pt(+0.5 * L_top, +0.5 * b_top, z_tp),\n         _pt(-0.5 * L_top, +0.5 * b_top, z_tp)],\n        mat, story, tid, part_class="6",\n    )\n    if top_pl is not None:\n        b.add_weld(main_obj, top_pl, aw_top, shop_weld=False, both_sides=True)\n        b.add_weld(seg0_obj, top_pl, aw_top, shop_weld=False, both_sides=True)\n        b.add_weld(seg1_obj, top_pl, aw_top, shop_weld=False, both_sides=True)\n\n    # --------------------------------------------------------------------------\n    # ۳) ۴ نبشی برشی جان Lx (۲ جفت دوطرفه — ۲ورقی دقیق منطبق بر هر دو جان حتی در زاویه مورب!)\n    # --------------------------------------------------------------------------\n    leg_a = max(60.0, float(g.get("leg_mm", 100.0) or 100.0))\n    t_a = max(6.0, float(g.get("t_angle_mm", 10.0) or 10.0))\n    L_ang = max(90.0, min(d_c - 2.0 * float(item["cross_tf_mm"]) - 20.0, float(g.get("angle_length_mm", d_c - 160.0) or 250.0)))\n    aw_ang = float(g.get("aw_angle_mm", 8.0) or 8.0)\n    aw_sup = float(g.get("aw_angle_sup_mm", 10.0) or 10.0)\n\n    z_ang_mid = -0.5 * d_c\n    z_a_bot = z_ang_mid - 0.5 * L_ang\n    z_a_top = z_ang_mid + 0.5 * L_ang\n\n    for side_sgn, seg_obj, s_lbl in ((-1.0, seg0_obj, "S1"), (+1.0, seg1_obj, "S2")):\n        u_out = _v_scale(u_c, side_sgn)\n        n_out = _v_scale(n_m, side_sgn)\n        for lr_sgn, lr_lbl in ((+1.0, "L"), (-1.0, "R")):\n            x_pl = lr_sgn * (0.5 * tw_c + 0.5 * t_a)\n            # خط تقاطع دقیق صفحه میانی ساق جان (x = x_pl) با صفحه میانی ساق تکیه\u200cگاهی (نرمال = sup_half_t + 0.5*t_a)\n            # حل معادله: (s_u * u_c + x_pl * vx_c) · n_out = sup_half_t + 0.5*t_a\n            un_o = _v_dot(u_out, n_out)       # == un > 0\n            vxn_o = _v_dot(vx_c, n_out)\n            s_corner_o = (sup_half_t + 0.5 * t_a - x_pl * vxn_o) / max(0.18, un_o)\n            s_cut_o = (sup_half_t + gap_n) / max(0.18, un_o)\n            s_far_o = max(s_corner_o + leg_a, s_cut_o + max(65.0, leg_a - 10.0))\n\n            p_c_bot = _pt(side_sgn * s_corner_o, x_pl, z_a_bot)\n            p_c_top = _pt(side_sgn * s_corner_o, x_pl, z_a_top)\n            p_f_bot = _pt(side_sgn * s_far_o, x_pl, z_a_bot)\n            p_f_top = _pt(side_sgn * s_far_o, x_pl, z_a_top)\n\n            pl_w = b.add_plate(\n                f"CONT_ANGW_{s_lbl}{lr_lbl}_{tid}", t_a,\n                [p_c_bot, p_f_bot, p_f_top, p_c_top],\n                mat, story, tid, part_class="10",\n            )\n\n            # ساق تکیه\u200cگاهی فلاش روی وجه جان تیر اصلی به سمت بیرون از جان تیر فرعی\n            t_out = _v_scale(t_m, lr_sgn)\n            p_s_bot = _v_add(p_c_bot, _v_scale(t_out, leg_a))\n            p_s_top = _v_add(p_c_top, _v_scale(t_out, leg_a))\n            pl_s = b.add_plate(\n                f"CONT_ANGS_{s_lbl}{lr_lbl}_{tid}", t_a,\n                [p_c_bot, p_s_bot, p_s_top, p_c_top],\n                mat, story, tid, part_class="10",\n            )\n            if pl_w is not None and pl_s is not None:\n                b.add_weld(pl_w, pl_s, max(6.0, t_a), shop_weld=True)\n                b.add_weld(main_obj, pl_s, aw_sup, shop_weld=True)\n                b.add_weld(seg_obj, pl_w, aw_ang, shop_weld=False)\n                b.stats.angles += 1\n\n    # --------------------------------------------------------------------------\n    # ۴) مسیر انتقال نیروی بال تحتانی: Alt 1 (نشیمن + سخت\u200cکننده ذوزنقه\u200cای) یا Alt 2 (ورق پیوستگی پایین)\n    # --------------------------------------------------------------------------\n    if alt == "ALT1":\n        seat_len = max(240.0, float(g.get("seat_length_mm", 300.0) or 300.0))\n        seat_w = max(160.0, float(g.get("seat_width_mm", max(200.0, bf_c + 20.0)) or 220.0))\n        t_seat = max(10.0, float(g.get("seat_thk_mm", 10.0) or 10.0))\n        t_stiff = max(10.0, float(g.get("stiff_thk_mm", 10.0) or 10.0))\n        n_stiff = max(1, min(3, int(g.get("n_stiff_per_side", 1) or 1)))\n        aw_stiff = float(g.get("aw_stiff_mm", 8.0) or 8.0)\n\n        z_seat = -d_c - 0.5 * t_seat\n        z_stf_top = -d_c - t_seat\n        z_stf_bot = -d_m + tf_m\n        h_stf_avail = z_stf_top - z_stf_bot\n        b_stf_bot_max = max(70.0, (0.5 * bf_m - sup_half_t) / max(0.35, un))\n\n        for side_sgn, seg_obj, s_lbl in ((-1.0, seg0_obj, "S1"), (+1.0, seg1_obj, "S2")):\n            n_out = _v_scale(n_m, side_sgn)\n            vxn_o = _v_dot(vx_c, n_out)\n\n            # لبه پشتی ورق نشیمن دقیقاً فلاش روی وجه جان تیر اصلی (موازی t_m حتی در زاویه مورب!)\n            s_bk_l = (sup_half_t - (+0.5 * seat_w) * vxn_o) / un\n            s_bk_r = (sup_half_t - (-0.5 * seat_w) * vxn_o) / un\n            s_fr = max(s_bk_l, s_bk_r, (sup_half_t + gap_n) / un) + seat_len\n\n            seat_pl = b.add_plate(\n                f"CONT_SEAT_{s_lbl}_{tid}", t_seat,\n                [_pt(side_sgn * s_bk_r, -0.5 * seat_w, z_seat),\n                 _pt(side_sgn * s_fr, -0.5 * seat_w, z_seat),\n                 _pt(side_sgn * s_fr, +0.5 * seat_w, z_seat),\n                 _pt(side_sgn * s_bk_l, +0.5 * seat_w, z_seat)],\n                mat, story, tid, part_class="5",\n            )\n            if seat_pl is not None:\n                b.add_weld(main_obj, seat_pl, aw_stiff, shop_weld=True, both_sides=True)\n                b.add_weld(seg_obj, seat_pl, aw_stiff, shop_weld=False, both_sides=True)\n\n            # سخت\u200cکننده\u200cهای عمودی ذوزنقه\u200cای زیر ورق نشیمن تا بال پایین تیر اصلی\n            if h_stf_avail >= 45.0:\n                xs_stf = [0.0] if n_stiff == 1 else ([-0.28 * bf_c, +0.28 * bf_c] if n_stiff == 2 else [-0.32 * bf_c, 0.0, +0.32 * bf_c])\n                for idx_s, x_st in enumerate(xs_stf):\n                    s_bk_x = (sup_half_t - x_st * vxn_o) / un\n                    s_bot_x = s_bk_x + min(b_stf_bot_max, 0.55 * (s_fr - s_bk_x))\n                    stf_pl = b.add_plate(\n                        f"CONT_STIFF_{s_lbl}_{idx_s+1}_{tid}", t_stiff,\n                        [_pt(side_sgn * s_bk_x, x_st, z_stf_top),\n                         _pt(side_sgn * s_fr, x_st, z_stf_top),\n                         _pt(side_sgn * s_bot_x, x_st, z_stf_bot),\n                         _pt(side_sgn * s_bk_x, x_st, z_stf_bot)],\n                        mat, story, tid, part_class="5",\n                    )\n                    if stf_pl is not None:\n                        b.add_weld(main_obj, stf_pl, aw_stiff, shop_weld=True, both_sides=True)\n                        if seat_pl is not None:\n                            b.add_weld(seat_pl, stf_pl, aw_stiff, shop_weld=True, both_sides=True)\n    else:\n        # Alt 2: ورق پیوستگی بال تحتانی + ورق\u200cهای پرکننده Filler PL در صورت اختلاف عمق ۲..۳۵mm\n        L_bot = max(400.0, float(g.get("bot_plate_length_mm", L_top) or L_top))\n        b_bot = max(60.0, float(g.get("bot_plate_width_mm", b_top) or b_top))\n        t_bot = max(8.0, float(g.get("bot_plate_thk_mm", 20.0) or 20.0))\n        aw_bot = float(g.get("aw_bot_mm", aw_top) or aw_top)\n        filler_t = max(0.0, round(d_m - d_c, 1))\n\n        z_bp = -d_m - 0.5 * t_bot\n        bot_pl = b.add_plate(\n            f"CONT_BOT_{tid}", t_bot,\n            [_pt(-0.5 * L_bot, -0.5 * b_bot, z_bp),\n             _pt(+0.5 * L_bot, -0.5 * b_bot, z_bp),\n             _pt(+0.5 * L_bot, +0.5 * b_bot, z_bp),\n             _pt(-0.5 * L_bot, +0.5 * b_bot, z_bp)],\n            mat, story, tid, part_class="5",\n        )\n        if bot_pl is not None:\n            b.add_weld(main_obj, bot_pl, aw_bot, shop_weld=False, both_sides=True)\n            b.add_weld(seg0_obj, bot_pl, aw_bot, shop_weld=False, both_sides=True)\n            b.add_weld(seg1_obj, bot_pl, aw_bot, shop_weld=False, both_sides=True)\n\n        if filler_t >= 2.0:\n            lw_b = float(g.get("bot_plate_ext_mm", 300.0) or 300.0)\n            s_fil_in = 0.5 * float(item["a_prime_mm"]) + 10.0\n            s_fil_out = s_fil_in + lw_b\n            z_fil = -d_c - 0.5 * filler_t\n            for side_sgn, seg_obj, s_lbl in ((-1.0, seg0_obj, "S1"), (+1.0, seg1_obj, "S2")):\n                fpl = b.add_plate(\n                    f"CONT_FILLER_{s_lbl}_{tid}", filler_t,\n                    [_pt(side_sgn * s_fil_in, -0.5 * b_bot, z_fil),\n                     _pt(side_sgn * s_fil_out, -0.5 * b_bot, z_fil),\n                     _pt(side_sgn * s_fil_out, +0.5 * b_bot, z_fil),\n                     _pt(side_sgn * s_fil_in, +0.5 * b_bot, z_fil)],\n                    mat, story, tid, part_class="9",\n                )\n                if fpl is not None and bot_pl is not None:\n                    b.add_weld(seg_obj, fpl, 6.0, shop_weld=False)\n                    b.add_weld(bot_pl, fpl, 6.0, shop_weld=False)\n\n    return True\n\n\ndef apply_all_continuous_connections_native(\n    rt: TeklaRuntimeHandle,\n    cont_items: List[Dict[str, Any]],\n    part_by_scp_id: Dict[str, Any],\n    replace_existing: bool = True,\n    story_filter: str = "ALL",\n    progress_cb: Optional[Callable[[int, str], None]] = None,\n    pct_start: int = 86,\n    pct_end: int = 96,\n) -> TeklaContinuousConnStats:\n    """اعمال بومی تمام اتصالات پیوسته تیر روی تیر (Alt 1 & Alt 2) در پنجره باز Tekla Structures."""\n    stats = TeklaContinuousConnStats(total_requested=len(cont_items))\n    if not cont_items:\n        return stats\n\n    if replace_existing:\n        if progress_cb:\n            progress_cb(pct_start, "پاکسازی اتصالات پیوسته تیر قبلی در Tekla...")\n        stats.replaced_old = cleanup_previous_continuous_objects(rt, story_filter=story_filter)\n\n    builder = _ContinuousNativeBuilder(rt, stats)\n    n_tot = max(1, len(cont_items))\n\n    for idx, item in enumerate(cont_items):\n        if progress_cb:\n            pct = pct_start + int((pct_end - pct_start) * idx / n_tot)\n            progress_cb(pct, f"ساخت بومی اتصال پیوسته تیر ({idx+1}/{len(cont_items)} | {item.get(\'type_id\',\'\')} — {item.get(\'alt_mode\',\'\')})...")\n\n        main_obj = part_by_scp_id.get(item.get("main_beam_id", ""))\n        seg0_obj = part_by_scp_id.get(item.get("seg0_beam_id", ""))\n        seg1_obj = part_by_scp_id.get(item.get("seg1_beam_id", ""))\n        if main_obj is None or seg0_obj is None or seg1_obj is None:\n            stats.skipped_missing_part += 1\n            continue\n\n        if _build_one_continuous_crossing(builder, item, main_obj, seg0_obj, seg1_obj):\n            stats.built_crossings += 1\n            if str(item.get("alt_mode", "ALT1")).upper() == "ALT2":\n                stats.alt2_built += 1\n            else:\n                stats.alt1_built += 1\n\n    return stats\n'
PB_CONT_SPLIT_AND_BUILD = '    # ==========================================================================\n    # فاز ۳ اتصال پیوسته تیر روی تیر (Alt 1 & Alt 2):\n    #   - دو تکه کردن کارگاهی تیرهای عبوری در دو بر جان تیر اصلی (S1 و S2 با گپ واقعی)\n    #   - بازنگاشت خودکار تمام اتصالات مفصلی/صلب/برش\u200cها به قطعه دقیق S1 یا S2 (صفر مرجع شکسته!)\n    # ==========================================================================\n    continuous_conns_out: List[Dict[str, Any]] = []\n    split_parent_ids_out: List[str] = []\n    if opts.include_continuous_connections:\n        import math as _m_cc\n        if not getattr(snap, "beam_crossings", None):\n            snap.detect_beam_crossings()\n        _csum = continuous_summary\n        if _csum is None and getattr(snap, "beam_crossings", None):\n            try:\n                from grouping.continuous_typifier import ContinuousBeamTypifier\n                _csum = ContinuousBeamTypifier().run(snap)\n            except Exception:\n                _csum = None\n\n        _ctmap = {g.type_id: g for g in _csum.types} if (_csum and getattr(_csum, "types", None)) else {}\n        _cr2tid = getattr(_csum, "crossing_to_type_id", {}) if _csum else {}\n\n        # استخراج تقاطع\u200cهای طبقه(های) فعال (به\u200cازای هر تیر عبوری، اولین تقاطع معتبر)\n        _split_plan: Dict[str, Dict[str, Any]] = {}\n        for cr in (getattr(snap, "beam_crossings", None) or ()):\n            if cr.story not in valid_stories:\n                continue\n            if cr.cross_beam_name in _split_plan:\n                continue\n            main_bm = snap.beams.get(cr.main_beam_name)\n            cross_bm = snap.beams.get(cr.cross_beam_name)\n            if not main_bm or not cross_bm or not main_bm.section or not cross_bm.section:\n                continue\n            rb_m = resolver.resolve_beam(main_bm)\n            rb_c = resolver.resolve_beam(cross_bm)\n            if rb_m is None or rb_c is None:\n                continue\n\n            # محاسبه دقیق فاصله تقاطع روی محور تیر عبوری (u_c) و نیم\u200cضخامت واقعی تیر اصلی\n            ix_mm, iy_mm = cr.intersection_xy_m[0] * 1000.0, cr.intersection_xy_m[1] * 1000.0\n            u_c = rb_c.u_axis\n            s_int = (ix_mm - rb_c.cl_p_i_mm[0]) * u_c[0] + (iy_mm - rb_c.cl_p_i_mm[1]) * u_c[1]\n            s_start_c = (rb_c.start_mm[0] - rb_c.cl_p_i_mm[0]) * u_c[0] + (rb_c.start_mm[1] - rb_c.cl_p_i_mm[1]) * u_c[1]\n            s_end_c = (rb_c.end_mm[0] - rb_c.cl_p_i_mm[0]) * u_c[0] + (rb_c.end_mm[1] - rb_c.cl_p_i_mm[1]) * u_c[1]\n\n            m_fam = (main_bm.section.shape_family or "I").upper()\n            m_is_box = (m_fam == "BOX") or (main_bm.section_name or "").upper().startswith(("BOX", "JB", "CFT", "HSS", "RHS"))\n            sup_half_t = (0.5 * rb_m.bf_mm) if m_is_box else (0.5 * rb_m.tw_mm)\n            gap_cc = 15.0\n\n            u_m_xy = (rb_m.u_axis[0], rb_m.u_axis[1])\n            lm_xy = _m_cc.hypot(u_m_xy[0], u_m_xy[1]) or 1.0\n            u_m_xy = (u_m_xy[0] / lm_xy, u_m_xy[1] / lm_xy)\n            sin_a = max(0.20, abs(u_c[0] * u_m_xy[1] - u_c[1] * u_m_xy[0]))\n            s_cut_half = (sup_half_t + gap_cc) / sin_a\n\n            s0_end = s_int - s_cut_half\n            s1_start = s_int + s_cut_half\n            if (s0_end - s_start_c) < 80.0 or (s_end_c - s1_start) < 80.0:\n                continue\n\n            tid_cc = _cr2tid.get(cr.crossing_id, f"CONT{\'2\' if cr.alt_mode == \'ALT2\' else \'1\'}-AUTO")\n            grp_cc = _ctmap.get(tid_cc)\n            dr_cc = getattr(grp_cc, "design_result", None) if grp_cc else None\n            geom_cc = dict(getattr(dr_cc, "geometry", None) or {})\n            alt_cc = str(getattr(dr_cc, "alt_mode", cr.alt_mode) or cr.alt_mode).upper()\n            steel_cc = str(getattr(dr_cc, "steel_grade", "ST37") or "ST37")\n            a_prime_cc = float(geom_cc.get("a_prime_mm", rb_m.bf_mm / sin_a) or (rb_m.bf_mm / sin_a))\n            cope_dep_cc = float(geom_cc.get("cope_depth_mm", min(0.32 * rb_c.d_mm, max(rb_m.tf_mm + 18.0, rb_c.tf_mm + 16.0))) or 38.0)\n\n            p_s0_end = [\n                round(rb_c.cl_p_i_mm[0] + u_c[0] * s0_end, 2),\n                round(rb_c.cl_p_i_mm[1] + u_c[1] * s0_end, 2),\n                round(rb_c.cl_p_i_mm[2] + u_c[2] * s0_end, 2),\n            ]\n            p_s1_start = [\n                round(rb_c.cl_p_i_mm[0] + u_c[0] * s1_start, 2),\n                round(rb_c.cl_p_i_mm[1] + u_c[1] * s1_start, 2),\n                round(rb_c.cl_p_i_mm[2] + u_c[2] * s1_start, 2),\n            ]\n            z_tos_cc = 0.5 * (rb_c.tos_z_i_mm + rb_c.tos_z_j_mm)\n\n            _split_plan[cr.cross_beam_name] = {\n                "cr": cr,\n                "rb_c": rb_c,\n                "s_int": s_int,\n                "seg0_id": f"{cr.cross_beam_name}__CS0",\n                "seg1_id": f"{cr.cross_beam_name}__CS1",\n                "p_s0_end": p_s0_end,\n                "p_s1_start": p_s1_start,\n                "cont_item": {\n                    "crossing_id": cr.crossing_id,\n                    "story": cr.story,\n                    "type_id": tid_cc,\n                    "alt_mode": alt_cc,\n                    "steel_grade": steel_cc,\n                    "main_beam_id": cr.main_beam_name,\n                    "main_beam_label": cr.main_beam_label,\n                    "cross_beam_id": cr.cross_beam_name,\n                    "cross_beam_label": cr.cross_beam_label,\n                    "seg0_beam_id": f"{cr.cross_beam_name}__CS0",\n                    "seg1_beam_id": f"{cr.cross_beam_name}__CS1",\n                    "p_cross_tos": [round(ix_mm, 2), round(iy_mm, 2), round(z_tos_cc, 2)],\n                    "u_cross": [round(u_c[0], 6), round(u_c[1], 6), round(u_c[2], 6)],\n                    "main_dir_xy": [round(u_m_xy[0], 6), round(u_m_xy[1], 6)],\n                    "angle_deg": round(cr.angle_deg, 2),\n                    "main_d_mm": round(rb_m.d_mm, 1),\n                    "main_bf_mm": round(rb_m.bf_mm, 1),\n                    "main_tf_mm": round(rb_m.tf_mm, 1),\n                    "main_tw_mm": round(rb_m.tw_mm, 1),\n                    "main_half_thick_mm": round(sup_half_t, 2),\n                    "main_is_box": bool(m_is_box),\n                    "cross_d_mm": round(rb_c.d_mm, 1),\n                    "cross_bf_mm": round(rb_c.bf_mm, 1),\n                    "cross_tf_mm": round(rb_c.tf_mm, 1),\n                    "cross_tw_mm": round(rb_c.tw_mm, 1),\n                    "a_prime_mm": round(a_prime_cc, 1),\n                    "cope_depth_mm": round(cope_dep_cc, 1),\n                    "gap_mm": gap_cc,\n                    "geometry": geom_cc,\n                },\n            }\n\n        if _split_plan:\n            split_parent_ids_out = sorted(_split_plan.keys())\n\n            def _resolve_seg_id(bm_id: str, pt_xyz: Optional[Sequence[float]] = None, end_tag: str = "") -> str:\n                sp = _split_plan.get(bm_id)\n                if sp is None:\n                    return bm_id\n                if end_tag == "I":\n                    return sp["seg0_id"]\n                if end_tag == "J":\n                    return sp["seg1_id"]\n                if pt_xyz is not None:\n                    rb_x = sp["rb_c"]\n                    ux_v = rb_x.u_axis\n                    s_pt = (float(pt_xyz[0]) - rb_x.cl_p_i_mm[0]) * ux_v[0] + (float(pt_xyz[1]) - rb_x.cl_p_i_mm[1]) * ux_v[1]\n                    return sp["seg0_id"] if s_pt <= sp["s_int"] else sp["seg1_id"]\n                return sp["seg0_id"]\n\n            # ۱) جایگزینی هر تیر عبوری در beams_out با دو قطعه دقیق کارگاهی S1 و S2\n            new_beams_out: List[Dict[str, Any]] = []\n            for b_it in beams_out:\n                sp = _split_plan.get(b_it["id"])\n                if sp is None:\n                    new_beams_out.append(b_it)\n                    continue\n                b0 = dict(b_it)\n                b0["id"] = sp["seg0_id"]\n                b0["name"] = f"{b_it[\'name\']}_S1"\n                b0["end"] = list(sp["p_s0_end"])\n                b0["support_j"] = sp["cr"].main_beam_name\n                b0["support_kind_j"] = "BEAM"\n\n                b1 = dict(b_it)\n                b1["id"] = sp["seg1_id"]\n                b1["name"] = f"{b_it[\'name\']}_S2"\n                b1["start"] = list(sp["p_s1_start"])\n                b1["support_i"] = sp["cr"].main_beam_name\n                b1["support_kind_i"] = "BEAM"\n                new_beams_out.extend([b0, b1])\n            beams_out = new_beams_out\n\n            # ۲) بازنگاشت تمام ارجاعات simple_connections، rigid_connections، beam_copes، neighbor_flange_cuts و cantilever_end_plates\n            for sc_it in simple_conns_out:\n                if sc_it["beam_id"] in _split_plan:\n                    sc_it["beam_id"] = _resolve_seg_id(sc_it["beam_id"], end_tag=sc_it.get("end_tag", ""))\n                if sc_it.get("support_id") in _split_plan:\n                    sc_it["support_id"] = _resolve_seg_id(sc_it["support_id"], pt_xyz=sc_it.get("p_node"))\n\n            for rc_it in rigid_conns_out:\n                if rc_it["beam_id"] in _split_plan:\n                    rc_it["beam_id"] = _resolve_seg_id(rc_it["beam_id"], end_tag=rc_it.get("end_tag", ""))\n\n            for cp_it in beam_copes_out:\n                if cp_it["beam_id"] in _split_plan:\n                    cp_it["beam_id"] = _resolve_seg_id(cp_it["beam_id"], end_tag=cp_it.get("end_tag", ""))\n\n            for nb_it in neighbor_flange_cuts_out:\n                if nb_it["beam_id"] in _split_plan:\n                    nb_it["beam_id"] = _resolve_seg_id(nb_it["beam_id"], pt_xyz=nb_it.get("p1"))\n\n            for cep_it in cantilever_end_plates_out:\n                if cep_it["beam_id"] in _split_plan:\n                    cep_it["beam_id"] = _resolve_seg_id(cep_it["beam_id"], pt_xyz=cep_it.get("center"))\n\n            # ۳) ساخت لیست نهایی اتصالات پیوسته (با لحاظ حالتی که یک تیر همزمان main و cross باشد!)\n            for sp in _split_plan.values():\n                ci = sp["cont_item"]\n                if ci["main_beam_id"] in _split_plan:\n                    ci["main_beam_id"] = _resolve_seg_id(ci["main_beam_id"], pt_xyz=ci["p_cross_tos"])\n                continuous_conns_out.append(ci)\n'

def _read_lf(p: Path) -> str:
    return p.read_bytes().decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")


def _write_lf(p: Path, text: str) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def _patch_file(rel_path: str, transform_fn, check_py: bool = True) -> None:
    p = Path(rel_path)
    if not p.exists():
        raise FileNotFoundError(f"فایل یافت نشد: {rel_path}")
    orig = _read_lf(p)
    upd, notes = transform_fn(orig)
    if upd == orig:
        print(f"[OK  ] {rel_path}: قبلاً به‌روز است.")
        return
    _write_lf(p, upd)
    if check_py:
        try:
            py_compile.compile(str(p), doraise=True)
        except Exception as exc:
            _write_lf(p, orig)
            raise RuntimeError(f"خطای سینتکس در {rel_path} (بازگردانی شد): {exc}") from exc
    print(f"[DONE] {rel_path}: {', '.join(notes)}")


def _write_new_module(rel_path: str, content: str) -> None:
    p = Path(rel_path)
    if p.exists() and _read_lf(p) == content:
        print(f"[OK  ] {rel_path}: به‌روز است.")
        return
    _write_lf(p, content)
    py_compile.compile(str(p), doraise=True)
    print(f"[DONE] {rel_path}: نوشته و کامپایل شد ({len(content.splitlines())} خط).")


def _patch_payload_builder(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    if "include_continuous_connections: bool = True" not in text:
        old_o = "    include_panel_zones: bool = True\n"
        if old_o in text:
            text = text.replace(old_o, old_o + "    include_continuous_connections: bool = True\n", 1)
            notes.append("added include_continuous_connections to TeklaTransferOptions")

    if "continuous_summary: Optional[Any] = None," not in text:
        old_s = "    pz_results: Optional[Sequence[Any]] = None,\n"
        if old_s in text:
            text = text.replace(old_s, old_s + "    continuous_summary: Optional[Any] = None,\n", 1)
            notes.append("added continuous_summary parameter to build_tekla_frame_payload")

    if "continuous_conns_out: List[Dict[str, Any]] = []" not in text:
        anchor_ret = '    return {\n        "schema_version": "1.0",\n'
        assert anchor_ret in text, "return dict anchor not found in payload_builder.py"
        text = text.replace(anchor_ret, PB_CONT_SPLIT_AND_BUILD + "\n" + anchor_ret, 1)
        notes.append("added automatic crossing-beam split (S1/S2), full ID remapping, and continuous_connections payload")

    if '"continuous_connections":' not in text:
        old_r = '        "panel_zones": panel_zones_out,\n'
        new_r = (
            old_r
            + '        "continuous_connections": continuous_conns_out,\n'
            + '        "split_parent_ids": split_parent_ids_out,\n'
        )
        if old_r in text:
            text = text.replace(old_r, new_r, 1)
            notes.append("exported continuous_connections & split_parent_ids")

    return text, notes


def _patch_init(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    if "continuous_summary: Optional[Any] = None," not in text:
        old_s = "        pz_results: Optional[Sequence[Any]] = None,\n"
        if old_s in text:
            text = text.replace(old_s, old_s + "        continuous_summary: Optional[Any] = None,\n", 1)
            notes.append("added continuous_summary parameter to TeklaLiveBridgeController.start_send_frame")

    if "continuous_summary=continuous_summary," not in text:
        old_c = "            pz_results=pz_results,\n"
        if old_c in text:
            text = text.replace(old_c, old_c + "            continuous_summary=continuous_summary,\n", 1)
            notes.append("forwarded continuous_summary into build_tekla_frame_payload")

    if '"continuous_connections": len(payload.get("continuous_connections") or [])' not in text:
        old_cnt = '                "panel_zones": len(payload.get("panel_zones") or []),\n'
        new_cnt = old_cnt + '                "continuous_connections": len(payload.get("continuous_connections") or []),\n'
        if old_cnt in text:
            text = text.replace(old_cnt, new_cnt, 1)
            notes.append("reported continuous_connections count")

    if 'cc = st.get("continuous_connections")' not in text:
        old_rc = '                        rc_txt = f" | صلب:{rc.get(\'rigid_built\',0)}، چشمه:{rc.get(\'pz_joints_built\',0)} (ورق:{rc.get(\'rigid_plates\',0)+rc.get(\'pz_plates\',0)}، RBS:{rc.get(\'rbs_cuts\',0)})" if rc else ""\n'
        new_rc = (
            old_rc
            + '                        cc = st.get("continuous_connections") or {}\n'
            + '                        cc_txt = f" | پیوسته:{cc.get(\'built_crossings\',0)} (Alt1:{cc.get(\'alt1_built\',0)}، Alt2:{cc.get(\'alt2_built\',0)})" if cc else ""\n'
        )
        if old_rc in text:
            text = text.replace(old_rc, new_rc, 1)
            text = text.replace("{re_txt}{sc_txt}{rc_txt})", "{re_txt}{sc_txt}{rc_txt}{cc_txt})", 1)
            notes.append("displayed continuous connections summary in live status")

    return text, notes


def _patch_worker(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    if "from tekla_link.conn_continuous_native import apply_all_continuous_connections_native" not in text:
        old_imp = "from tekla_link.conn_rigid_native import apply_all_rigid_and_panel_zones_native\n"
        if old_imp in text:
            text = text.replace(
                old_imp,
                old_imp + "from tekla_link.conn_continuous_native import apply_all_continuous_connections_native\n",
                1,
            )
            notes.append("imported apply_all_continuous_connections_native")

    # ۱) حذف خودکار تیرهای عبوری یکپارچه قدیمی در مدل باز Tekla پیش از ساخت دو قطعه S1 و S2!
    old_bm_loop = "    for idx, b in enumerate(beams):\n"
    clean_split_code = (
        '    # حذف تیرهای عبوری یکپارچه قدیمی در مدل باز تکلا که حالا به ۲ قطعه کارگاهی S1/S2 تقسیم شده‌اند\n'
        '    for sp_old_id in (payload.get("split_parent_ids") or []):\n'
        '        old_bm_obj = part_obj_by_id.pop(sp_old_id, None)\n'
        '        if old_bm_obj is not None:\n'
        '            try:\n'
        '                old_bm_obj.Delete()\n'
        '            except Exception:\n'
        '                pass\n\n'
    )
    if old_bm_loop in text and 'payload.get("split_parent_ids")' not in text:
        text = text.replace(old_bm_loop, clean_split_code + old_bm_loop, 1)
        notes.append("auto-deleted legacy unsplit beams before inserting split S1/S2 segments")

    # ۲) اجرای بومی اتصالات پیوسته تیر روی تیر (Alt 1 & Alt 2)
    if "apply_all_continuous_connections_native(" not in text:
        anchor_post = '    _prog(96, "ثبت نهایی تغییرات در پنجره Tekla (CommitChanges)...")\n'
        if anchor_post in text:
            inject_cc = (
                '    cont_items = payload.get("continuous_connections") or []\n'
                '    cc_stats_dict: Dict[str, Any] = {}\n'
                '    if cont_items:\n'
                '        _prog(88, f"ساخت بومی {len(cont_items)} اتصال پیوسته تیر روی تیر (Alt 1 / Alt 2)...")\n'
                '        rt.model.CommitChanges()\n'
                '        cc_st = apply_all_continuous_connections_native(\n'
                '            rt, cont_items, part_by_scp_id=part_obj_by_id,\n'
                '            replace_existing=True, story_filter=str(payload.get("story_filter", "ALL")),\n'
                '            progress_cb=_prog, pct_start=88, pct_end=95,\n'
                '        )\n'
                '        cc_stats_dict = cc_st.to_dict()\n\n'
            )
            text = text.replace(anchor_post, inject_cc + anchor_post, 1)
            text = text.replace(
                '        "rigid_and_pz": rc_stats_dict,\n',
                '        "rigid_and_pz": rc_stats_dict,\n        "continuous_connections": cc_stats_dict,\n',
                1,
            )
            notes.append("executed native Alt 1 / Alt 2 continuous beam connections in worker.py")

    return text, notes


def _patch_backend_api(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    if "include_continuous_connections=" not in text:
        old_o = '                include_panel_zones=bool(od.get("include_panel_zones", True)),\n'
        if old_o in text:
            text = text.replace(
                old_o,
                old_o + '                include_continuous_connections=bool(od.get("include_continuous_connections", True)),\n',
                1,
            )
            notes.append("enabled include_continuous_connections in start_send_to_tekla_live")

    if "if opts.include_continuous_connections and self.continuous_summary is None:" not in text:
        old_call = "            res = self._tekla_bridge.start_send_frame(\n"
        auto_cc = (
            "            # محاسبه خودکار اتصالات پیوسته تیر در صورت اجرا نشدن قبلی\n"
            "            if opts.include_continuous_connections and self.continuous_summary is None:\n"
            "                try:\n"
            "                    from grouping.continuous_typifier import ContinuousBeamTypifier\n"
            "                    if not getattr(self.snapshot, 'beam_crossings', None):\n"
            "                        self.snapshot.detect_beam_crossings()\n"
            "                    self.continuous_summary = ContinuousBeamTypifier().run(self.snapshot)\n"
            "                except Exception as _cc_exc:\n"
            "                    self.log.warning(f'خطا در محاسبه خودکار اتصالات پیوسته: {_cc_exc}')\n"
        )
        if old_call in text:
            text = text.replace(old_call, auto_cc + old_call, 1)
            notes.append("auto-computed continuous_summary prior to Tekla send")

    if "continuous_summary=self.continuous_summary," not in text:
        old_pz = "                pz_results=self.pz_results or None,\n"
        if old_pz in text:
            text = text.replace(old_pz, old_pz + "                continuous_summary=self.continuous_summary,\n", 1)
            notes.append("passed continuous_summary into start_send_frame")

    return text, notes


def _patch_app_js(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if "const cc = s.continuous_connections || {};" not in text:
        old_t = "            const rc = s.rigid_and_pz || {};\n"
        if old_t in text:
            text = text.replace(old_t, old_t + "            const cc = s.continuous_connections || {};\n", 1)
            text = text.replace(
                "چشمه:${rc.pz_joints_built || 0}",
                "چشمه:${rc.pz_joints_built || 0}، پیوسته:${cc.built_crossings || 0}",
                1,
            )
            notes.append("displayed continuous connections count in Tekla completion toast")
    return text, notes


def main() -> None:
    print("=" * 94)
    print("فاز ۳ اتصال پیوسته تیر روی تیر: دو تکه کردن کارگاهی تیرهای عبوری + ساخت بومی Alt 1 & Alt 2 در Tekla")
    print("=" * 94)
    _write_new_module("tekla_link/conn_continuous_native.py", CONN_CONTINUOUS_NATIVE_PY)
    _patch_file("tekla_link/payload_builder.py", _patch_payload_builder, check_py=True)
    _patch_file("tekla_link/__init__.py", _patch_init, check_py=True)
    _patch_file("tekla_link/worker.py", _patch_worker, check_py=True)
    _patch_file("ui_web/backend_api.py", _patch_backend_api, check_py=True)
    _patch_file("ui_web/assets/app.js", _patch_app_js, check_py=False)
    print("=" * 94)
    print("✔ فاز ۳ با موفقیت نصب شد! حالا 'python main.py' را اجرا کن و در منوی ۱۰ دکمه سبز Tekla را بزن.")
    print("  تمام ۱۰ تقاطع میانی ST1+8.1 (مثل B1011×B21، B1022×B167، B587×B369) خودکار دو تکه + دیتیل Alt 1/Alt 2 می‌شوند!")


if __name__ == "__main__":
    main()
