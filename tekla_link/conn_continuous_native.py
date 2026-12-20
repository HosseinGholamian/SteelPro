# -*- coding: utf-8 -*-
"""
tekla_link/conn_continuous_native.py
فاز ۳ اتصال پیوسته تیر روی تیر (Continuous Beam-Over-Beam — Alt 1 & Alt 2) در Tekla Structures Open API:
  - دو تکه شدن کارگاهی تیر عبوری در دو بر جان تیر اصلی (S1 و S2 با طول واقعی ساخت)
  - برش فارسی بومی TSM.Fitting برای تقاطع‌های مورب + برش قوس‌دار R=20mm بال فوقانی (و تحتانی در Alt 2)
  - Alt 1 (عمق متفاوت — مثل B1011×B21 و B1022×B167):
      • ورق پیوستگی بال فوقانی: PL (A'+2Lw)×(B'-20)×t_top روی T.O.S.
      • ۴ نبشی برشی جان (۲ جفت دوطرفه، ۲ورقی دقیق منطبق بر هر دو جان حتی در زوایای ۴۰° و ۲۱°)
      • ۲ ورق افقی نشیمن تحتانی (PL seat_len×seat_w×t_seat) با لبه پشتی موازی جان تیر اصلی
      • ۲×n سخت‌کننده عمودی ذوزنقه‌ای تا روی بال پایین تیر اصلی + جوش کامل
  - Alt 2 (هم‌عمق — مثل B587×B369 و B1000×B803):
      • ورق پیوستگی بال فوقانی + ورق پیوستگی بال تحتانی (+ ۲ ورق Filler PL در صورت اختلاف عمق ۲..۳۵mm)
      • ۴ نبشی برشی جان (L = B - 100mm) + جوش کامل
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from tekla_link.runtime_loader import TeklaRuntimeHandle
from tekla_link.conn_simple_native import (
    _safe_get_uda_str,
    _safe_set_uda,
    _v_add,
    _v_dot,
    _v_norm,
    _v_scale,
    Vec3,
)


@dataclass
class TeklaContinuousConnStats:
    total_requested: int = 0
    built_crossings: int = 0
    alt1_built: int = 0
    alt2_built: int = 0
    plates: int = 0
    angles: int = 0
    cope_cuts: int = 0
    welds: int = 0
    replaced_old: int = 0
    skipped_missing_part: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "total_requested": self.total_requested,
            "built_crossings": self.built_crossings,
            "alt1_built": self.alt1_built,
            "alt2_built": self.alt2_built,
            "plates": self.plates,
            "angles": self.angles,
            "cope_cuts": self.cope_cuts,
            "welds": self.welds,
            "replaced_old": self.replaced_old,
            "skipped_missing_part": self.skipped_missing_part,
        }


def _tekla_mat(grade: str) -> str:
    return "S355JR" if "52" in str(grade or "").upper() else "S235JR"


def cleanup_previous_continuous_objects(rt: TeklaRuntimeHandle, story_filter: str = "ALL") -> int:
    """پاکسازی قطعات، جوش‌ها و برش‌های قبلی اتصالات پیوسته (SCP_ROLE='CONT_CONN') پیش از بازسازی بدون تکرار."""
    TSM = rt.TSM
    sf = (story_filter or "ALL").strip().upper()
    removed = 0
    sel = rt.model.GetModelObjectSelector()

    to_delete: List[Any] = []
    host_beams: List[Any] = []
    for attr in ("CONTOURPLATE", "BEAM"):
        et = getattr(TSM.ModelObject.ModelObjectEnum, attr, None)
        if et is None:
            continue
        try:
            en = sel.GetAllObjectsWithType(et)
            while en.MoveNext():
                obj = en.Current
                if obj is None:
                    continue
                if attr == "BEAM" and _safe_get_uda_str(obj, "SCP_ID"):
                    st_u = _safe_get_uda_str(obj, "SCP_STORY").upper()
                    if sf == "ALL" or not st_u or st_u == sf:
                        host_beams.append(obj)
                    continue
                if _safe_get_uda_str(obj, "SCP_ROLE") != "CONT_CONN":
                    continue
                if sf != "ALL":
                    st_u = _safe_get_uda_str(obj, "SCP_STORY").upper()
                    if st_u and st_u != sf:
                        continue
                to_delete.append(obj)
        except Exception:
            pass

    for bm in host_beams:
        try:
            b_en = bm.GetBooleans()
            while b_en.MoveNext():
                bo = b_en.Current
                if bo is not None and _safe_get_uda_str(bo, "SCP_ROLE") == "CONT_CONN":
                    to_delete.append(bo)
        except Exception:
            pass
        for k in ("SCP_CONT_COPED_0", "SCP_CONT_COPED_1"):
            try:
                bm.SetUserProperty(k, "")
            except Exception:
                pass

    for obj in to_delete:
        try:
            if obj.Delete():
                removed += 1
        except Exception:
            pass
    return removed


class _ContinuousNativeBuilder:
    def __init__(self, rt: TeklaRuntimeHandle, stats: TeklaContinuousConnStats) -> None:
        self.rt = rt
        self.TSM = rt.TSM
        self.TSG = rt.TSG
        self.stats = stats

    def _pt3(self, v: Vec3) -> Any:
        return self.TSG.Point(float(v[0]), float(v[1]), float(v[2]))

    def _vec3(self, v: Vec3) -> Any:
        return self.TSG.Vector(float(v[0]), float(v[1]), float(v[2]))

    def add_plate(
        self,
        name: str,
        t_mm: float,
        pts_world: Sequence[Vec3],
        material: str,
        story: str,
        type_id: str,
        part_class: str = "6",
    ) -> Optional[Any]:
        if len(pts_world) < 3:
            return None
        pl = self.TSM.ContourPlate()
        pl.Name = name
        pl.Profile.ProfileString = f"PL{int(round(max(4.0, float(t_mm))))}"
        pl.Material.MaterialString = material
        pl.Class = str(part_class)
        pl.AssemblyNumber.Prefix = "P"
        pl.PartNumber.Prefix = "p"
        pl.Position.Depth = self.TSM.Position.DepthEnum.MIDDLE
        for p in pts_world:
            pl.AddContourPoint(self.TSM.ContourPoint(self._pt3(p), None))
        if not pl.Insert():
            return None
        _safe_set_uda(pl, "SCP_ROLE", "CONT_CONN")
        _safe_set_uda(pl, "SCP_STORY", story)
        _safe_set_uda(pl, "SCP_TYPE_ID", type_id)
        self.stats.plates += 1
        return pl

    def add_weld(self, main_obj: Any, sec_obj: Any, aw_mm: float, shop_weld: bool = True, both_sides: bool = False) -> bool:
        if main_obj is None or sec_obj is None:
            return False
        try:
            w = self.TSM.Weld()
            w.MainObject = main_obj
            w.SecondaryObject = sec_obj
            sz = max(4.0, round(float(aw_mm or 8.0), 1))
            w.SizeAbove = sz
            w.SizeBelow = sz if both_sides else 0.0
            w.ShopWeld = bool(shop_weld)
            w.AroundWeld = True
            try:
                ft = self.TSM.BaseWeld.WeldTypeEnum.WELD_TYPE_FILLET
                w.TypeAbove = ft
                if both_sides:
                    w.TypeBelow = ft
            except Exception:
                pass
            try:
                w.IntermittentType = self.TSM.BaseWeld.WeldIntermittentTypeEnum.CONTINUOUS
            except Exception:
                pass
            try:
                w.Placement = self.TSM.BaseWeld.WeldPlacementTypeEnum.PLACEMENT_AUTO
            except Exception:
                pass
            if w.Insert():
                self.stats.welds += 1
                return True
        except Exception:
            pass
        return False

    def apply_end_fitting(self, beam_obj: Any, p_origin: Vec3, axis_x: Vec3, axis_y: Vec3, story: str) -> bool:
        if beam_obj is None:
            return False
        try:
            fit = self.TSM.Fitting()
            fit.Father = beam_obj
            pl = self.TSM.Plane()
            pl.Origin = self._pt3(p_origin)
            pl.AxisX = self._vec3(_v_norm(axis_x))
            pl.AxisY = self._vec3(_v_norm(axis_y))
            fit.Plane = pl
            if fit.Insert():
                _safe_set_uda(fit, "SCP_ROLE", "CONT_CONN")
                _safe_set_uda(fit, "SCP_STORY", story)
                return True
        except Exception:
            pass
        return False

    def apply_crossing_cope_and_miter(
        self,
        seg_obj: Any,
        side_sgn: float,
        p_cross_tos: Vec3,
        u_c: Vec3,
        vx_c: Vec3,
        vy: Vec3,
        t_m: Vec3,
        n_m: Vec3,
        item: Dict[str, Any],
    ) -> int:
        """
        برش فارسی موازی جان تیر اصلی (برای تقاطع مورب) + برش قوس‌دار R=20mm بال فوقانی (و تحتانی در Alt 2)
        روی هر یک از دو قطعه تیر عبوری (side_sgn = -1 برای S1 و +1 برای S2).
        """
        if seg_obj is None:
            return 0
        uda_k = "SCP_CONT_COPED_0" if side_sgn < 0 else "SCP_CONT_COPED_1"
        if _safe_get_uda_str(seg_obj, uda_k) == "YES":
            return 0

        story = item["story"]
        sup_half_t = float(item["main_half_thick_mm"])
        gap_n = max(12.0, float(item.get("gap_mm", 15.0) or 15.0))
        angle_deg = float(item.get("angle_deg", 90.0) or 90.0)

        # ۱) برش فارسی انتهای تیر عبوری موازی با وجه جان تیر اصلی (برای زاویه < 88°)
        if angle_deg < 88.0:
            p_fit = _v_add(p_cross_tos, _v_scale(n_m, side_sgn * (sup_half_t + gap_n)))
            self.apply_end_fitting(seg_obj, p_fit, t_m, vy, story)

        # ۲) برش قوس‌دار بال فوقانی (و بال تحتانی در Alt 2) جهت عبور آزاد از بال تیر اصلی
        if bool(item.get("main_is_box")):
            _safe_set_uda(seg_obj, uda_k, "YES")
            return 0

        d_c = float(item["cross_d_mm"])
        bf_c = float(item["cross_bf_mm"])
        a_prime = float(item["a_prime_mm"])
        cope_dep = max(25.0, float(item["cope_depth_mm"]))
        alt = str(item.get("alt_mode", "ALT1")).upper()
        skew_deg = min(68.0, abs(90.0 - angle_deg))
        skew_ext = 0.5 * bf_c * math.tan(math.radians(skew_deg)) if skew_deg > 2.0 else 0.0

        s_out = -25.0
        s_in = 0.5 * a_prime + 24.0 + 0.5 * skew_ext
        r_cope = round(max(12.0, min(20.0, 0.40 * cope_dep)), 1)
        cut_thick = max(40.0, round(bf_c + 60.0, 0))
        u_side = _v_scale(u_c, side_sgn)

        def _p_c(s_v: float, z_rel_tos: float) -> Vec3:
            return (
                p_cross_tos[0] + u_side[0] * s_v,
                p_cross_tos[1] + u_side[1] * s_v,
                p_cross_tos[2] + z_rel_tos,
            )

        cuts_done = 0
        fl_jobs = [(True, +25.0, -cope_dep)]
        if alt == "ALT2":
            fl_jobs.append((False, -d_c - 25.0, -d_c + cope_dep))

        for is_top, z_out, z_in in fl_jobs:
            pts_4 = [
                (_p_c(s_out, z_out), None),
                (_p_c(s_in, z_out), None),
                (_p_c(s_in, z_in), self.TSM.Chamfer(r_cope, 0.0, self.TSM.Chamfer.ChamferTypeEnum.CHAMFER_ROUNDING)),
                (_p_c(s_out, z_in), None),
            ]
            op = self.TSM.ContourPlate()
            op.Name = f"CONT_COPE_{'T' if is_top else 'B'}"
            op.Profile.ProfileString = f"PL{int(round(cut_thick))}"
            op.Material.MaterialString = "ANTIMATERIAL"
            op.Class = getattr(self.TSM.BooleanPart, "BooleanOperativeClassName", "0")
            op.Position.Depth = self.TSM.Position.DepthEnum.MIDDLE
            for pv, chv in pts_4:
                op.AddContourPoint(self.TSM.ContourPoint(self._pt3(pv), chv))
            if op.Insert():
                try:
                    bp = self.TSM.BooleanPart()
                    bp.Father = seg_obj
                    bp.SetOperativePart(op)
                    bp.Type = self.TSM.BooleanPart.BooleanTypeEnum.BOOLEAN_CUT
                    if bp.Insert():
                        _safe_set_uda(bp, "SCP_ROLE", "CONT_CONN")
                        _safe_set_uda(bp, "SCP_STORY", story)
                        cuts_done += 1
                        self.stats.cope_cuts += 1
                finally:
                    try:
                        op.Delete()
                    except Exception:
                        pass

        if cuts_done > 0:
            _safe_set_uda(seg_obj, uda_k, "YES")
        return cuts_done


def _build_one_continuous_crossing(
    b: _ContinuousNativeBuilder,
    item: Dict[str, Any],
    main_obj: Any,
    seg0_obj: Any,
    seg1_obj: Any,
) -> bool:
    """ساخت کامل یک گره اتصال پیوسته تیر روی تیر (Alt 1 یا Alt 2) با دقت ۰.۰mm در Tekla."""
    g = item.get("geometry") or {}
    alt = str(item.get("alt_mode", g.get("alt_mode", "ALT1"))).upper()
    story = str(item["story"])
    tid = str(item["type_id"])
    mat = _tekla_mat(item.get("steel_grade", "ST37"))

    p_cross_tos: Vec3 = tuple(item["p_cross_tos"])
    u_c: Vec3 = _v_norm(tuple(item["u_cross"]))
    vy: Vec3 = (0.0, 0.0, 1.0)
    vx_c: Vec3 = _v_norm((-u_c[1], u_c[0], 0.0))

    # محور طولی تیر اصلی (t_m) و نرمال وجه جان تیر اصلی (n_m) هم‌جهت با u_c
    mdir = item["main_dir_xy"]
    t_m: Vec3 = _v_norm((float(mdir[0]), float(mdir[1]), 0.0))
    if _v_dot(t_m, vx_c) < 0.0:
        t_m = (-t_m[0], -t_m[1], 0.0)
    n_m: Vec3 = (-t_m[1], t_m[0], 0.0)
    if _v_dot(n_m, u_c) < 0.0:
        n_m = (-n_m[0], -n_m[1], 0.0)

    un = max(0.18, _v_dot(u_c, n_m))
    vxn = _v_dot(vx_c, n_m)

    d_c = float(item["cross_d_mm"])
    bf_c = float(item["cross_bf_mm"])
    tw_c = float(item["cross_tw_mm"])
    d_m = float(item["main_d_mm"])
    bf_m = float(item["main_bf_mm"])
    tf_m = float(item["main_tf_mm"])
    sup_half_t = float(item["main_half_thick_mm"])
    gap_n = max(12.0, float(item.get("gap_mm", 15.0) or 15.0))

    def _pt(s_u: float, x_v: float, z_rel_tos: float) -> Vec3:
        return (
            p_cross_tos[0] + u_c[0] * s_u + vx_c[0] * x_v,
            p_cross_tos[1] + u_c[1] * s_u + vx_c[1] * x_v,
            p_cross_tos[2] + z_rel_tos,
        )

    # --------------------------------------------------------------------------
    # ۱) برش فارسی و برش قوس‌دار Cope روی هر دو قطعه S1 و S2
    # --------------------------------------------------------------------------
    b.apply_crossing_cope_and_miter(seg0_obj, -1.0, p_cross_tos, u_c, vx_c, vy, t_m, n_m, item)
    b.apply_crossing_cope_and_miter(seg1_obj, +1.0, p_cross_tos, u_c, vx_c, vy, t_m, n_m, item)

    # --------------------------------------------------------------------------
    # ۲) ورق پیوستگی بال فوقانی: PL (A' + 2*Lw) × (B' - 20) × t_top
    # --------------------------------------------------------------------------
    L_top = max(400.0, float(g.get("top_plate_length_mm", item["a_prime_mm"] + 600.0) or 900.0))
    b_top = max(60.0, float(g.get("top_plate_width_mm", max(60.0, bf_c - 20.0)) or 200.0))
    t_top = max(10.0, float(g.get("top_plate_thk_mm", 30.0) or 30.0))
    aw_top = float(g.get("aw_top_mm", 8.0) or 8.0)

    z_tp = 0.5 * t_top
    top_pl = b.add_plate(
        f"CONT_TOP_{tid}", t_top,
        [_pt(-0.5 * L_top, -0.5 * b_top, z_tp),
         _pt(+0.5 * L_top, -0.5 * b_top, z_tp),
         _pt(+0.5 * L_top, +0.5 * b_top, z_tp),
         _pt(-0.5 * L_top, +0.5 * b_top, z_tp)],
        mat, story, tid, part_class="6",
    )
    if top_pl is not None:
        b.add_weld(main_obj, top_pl, aw_top, shop_weld=False, both_sides=True)
        b.add_weld(seg0_obj, top_pl, aw_top, shop_weld=False, both_sides=True)
        b.add_weld(seg1_obj, top_pl, aw_top, shop_weld=False, both_sides=True)

    # --------------------------------------------------------------------------
    # ۳) ۴ نبشی برشی جان Lx (۲ جفت دوطرفه — ۲ورقی دقیق منطبق بر هر دو جان حتی در زاویه مورب!)
    # --------------------------------------------------------------------------
    leg_a = max(60.0, float(g.get("leg_mm", 100.0) or 100.0))
    t_a = max(6.0, float(g.get("t_angle_mm", 10.0) or 10.0))
    L_ang = max(90.0, min(d_c - 2.0 * float(item["cross_tf_mm"]) - 20.0, float(g.get("angle_length_mm", d_c - 160.0) or 250.0)))
    aw_ang = float(g.get("aw_angle_mm", 8.0) or 8.0)
    aw_sup = float(g.get("aw_angle_sup_mm", 10.0) or 10.0)

    z_ang_mid = -0.5 * d_c
    z_a_bot = z_ang_mid - 0.5 * L_ang
    z_a_top = z_ang_mid + 0.5 * L_ang

    for side_sgn, seg_obj, s_lbl in ((-1.0, seg0_obj, "S1"), (+1.0, seg1_obj, "S2")):
        u_out = _v_scale(u_c, side_sgn)
        n_out = _v_scale(n_m, side_sgn)
        for lr_sgn, lr_lbl in ((+1.0, "L"), (-1.0, "R")):
            x_pl = lr_sgn * (0.5 * tw_c + 0.5 * t_a)
            # خط تقاطع دقیق صفحه میانی ساق جان (x = x_pl) با صفحه میانی ساق تکیه‌گاهی (نرمال = sup_half_t + 0.5*t_a)
            # حل معادله: (s_u * u_c + x_pl * vx_c) · n_out = sup_half_t + 0.5*t_a
            un_o = _v_dot(u_out, n_out)       # == un > 0
            vxn_o = _v_dot(vx_c, n_out)
            s_corner_o = (sup_half_t + 0.5 * t_a - x_pl * vxn_o) / max(0.18, un_o)
            s_cut_o = (sup_half_t + gap_n) / max(0.18, un_o)
            s_far_o = max(s_corner_o + leg_a, s_cut_o + max(65.0, leg_a - 10.0))

            p_c_bot = _pt(side_sgn * s_corner_o, x_pl, z_a_bot)
            p_c_top = _pt(side_sgn * s_corner_o, x_pl, z_a_top)
            p_f_bot = _pt(side_sgn * s_far_o, x_pl, z_a_bot)
            p_f_top = _pt(side_sgn * s_far_o, x_pl, z_a_top)

            pl_w = b.add_plate(
                f"CONT_ANGW_{s_lbl}{lr_lbl}_{tid}", t_a,
                [p_c_bot, p_f_bot, p_f_top, p_c_top],
                mat, story, tid, part_class="10",
            )

            # ساق تکیه‌گاهی فلاش روی وجه جان تیر اصلی به سمت بیرون از جان تیر فرعی
            t_out = _v_scale(t_m, lr_sgn)
            p_s_bot = _v_add(p_c_bot, _v_scale(t_out, leg_a))
            p_s_top = _v_add(p_c_top, _v_scale(t_out, leg_a))
            pl_s = b.add_plate(
                f"CONT_ANGS_{s_lbl}{lr_lbl}_{tid}", t_a,
                [p_c_bot, p_s_bot, p_s_top, p_c_top],
                mat, story, tid, part_class="10",
            )
            if pl_w is not None and pl_s is not None:
                b.add_weld(pl_w, pl_s, max(6.0, t_a), shop_weld=True)
                b.add_weld(main_obj, pl_s, aw_sup, shop_weld=True)
                b.add_weld(seg_obj, pl_w, aw_ang, shop_weld=False)
                b.stats.angles += 1

    # --------------------------------------------------------------------------
    # ۴) مسیر انتقال نیروی بال تحتانی: Alt 1 (نشیمن + سخت‌کننده ذوزنقه‌ای) یا Alt 2 (ورق پیوستگی پایین)
    # --------------------------------------------------------------------------
    if alt == "ALT1":
        seat_len = max(240.0, float(g.get("seat_length_mm", 300.0) or 300.0))
        seat_w = max(160.0, float(g.get("seat_width_mm", max(200.0, bf_c + 20.0)) or 220.0))
        t_seat = max(10.0, float(g.get("seat_thk_mm", 10.0) or 10.0))
        t_stiff = max(10.0, float(g.get("stiff_thk_mm", 10.0) or 10.0))
        n_stiff = max(1, min(3, int(g.get("n_stiff_per_side", 1) or 1)))
        aw_stiff = float(g.get("aw_stiff_mm", 8.0) or 8.0)

        z_seat = -d_c - 0.5 * t_seat
        z_stf_top = -d_c - t_seat
        z_stf_bot = -d_m + tf_m
        h_stf_avail = z_stf_top - z_stf_bot
        b_stf_bot_max = max(70.0, (0.5 * bf_m - sup_half_t) / max(0.35, un))

        for side_sgn, seg_obj, s_lbl in ((-1.0, seg0_obj, "S1"), (+1.0, seg1_obj, "S2")):
            n_out = _v_scale(n_m, side_sgn)
            vxn_o = _v_dot(vx_c, n_out)

            # لبه پشتی ورق نشیمن دقیقاً فلاش روی وجه جان تیر اصلی (موازی t_m حتی در زاویه مورب!)
            s_bk_l = (sup_half_t - (+0.5 * seat_w) * vxn_o) / un
            s_bk_r = (sup_half_t - (-0.5 * seat_w) * vxn_o) / un
            s_fr = max(s_bk_l, s_bk_r, (sup_half_t + gap_n) / un) + seat_len

            seat_pl = b.add_plate(
                f"CONT_SEAT_{s_lbl}_{tid}", t_seat,
                [_pt(side_sgn * s_bk_r, -0.5 * seat_w, z_seat),
                 _pt(side_sgn * s_fr, -0.5 * seat_w, z_seat),
                 _pt(side_sgn * s_fr, +0.5 * seat_w, z_seat),
                 _pt(side_sgn * s_bk_l, +0.5 * seat_w, z_seat)],
                mat, story, tid, part_class="5",
            )
            if seat_pl is not None:
                b.add_weld(main_obj, seat_pl, aw_stiff, shop_weld=True, both_sides=True)
                b.add_weld(seg_obj, seat_pl, aw_stiff, shop_weld=False, both_sides=True)

            # سخت‌کننده‌های عمودی ذوزنقه‌ای زیر ورق نشیمن تا بال پایین تیر اصلی
            if h_stf_avail >= 45.0:
                xs_stf = [0.0] if n_stiff == 1 else ([-0.28 * bf_c, +0.28 * bf_c] if n_stiff == 2 else [-0.32 * bf_c, 0.0, +0.32 * bf_c])
                for idx_s, x_st in enumerate(xs_stf):
                    s_bk_x = (sup_half_t - x_st * vxn_o) / un
                    s_bot_x = s_bk_x + min(b_stf_bot_max, 0.55 * (s_fr - s_bk_x))
                    stf_pl = b.add_plate(
                        f"CONT_STIFF_{s_lbl}_{idx_s+1}_{tid}", t_stiff,
                        [_pt(side_sgn * s_bk_x, x_st, z_stf_top),
                         _pt(side_sgn * s_fr, x_st, z_stf_top),
                         _pt(side_sgn * s_bot_x, x_st, z_stf_bot),
                         _pt(side_sgn * s_bk_x, x_st, z_stf_bot)],
                        mat, story, tid, part_class="5",
                    )
                    if stf_pl is not None:
                        b.add_weld(main_obj, stf_pl, aw_stiff, shop_weld=True, both_sides=True)
                        if seat_pl is not None:
                            b.add_weld(seat_pl, stf_pl, aw_stiff, shop_weld=True, both_sides=True)
    else:
        # Alt 2: ورق پیوستگی بال تحتانی + ورق‌های پرکننده Filler PL در صورت اختلاف عمق ۲..۳۵mm
        L_bot = max(400.0, float(g.get("bot_plate_length_mm", L_top) or L_top))
        b_bot = max(60.0, float(g.get("bot_plate_width_mm", b_top) or b_top))
        t_bot = max(8.0, float(g.get("bot_plate_thk_mm", 20.0) or 20.0))
        aw_bot = float(g.get("aw_bot_mm", aw_top) or aw_top)
        filler_t = max(0.0, round(d_m - d_c, 1))

        z_bp = -d_m - 0.5 * t_bot
        bot_pl = b.add_plate(
            f"CONT_BOT_{tid}", t_bot,
            [_pt(-0.5 * L_bot, -0.5 * b_bot, z_bp),
             _pt(+0.5 * L_bot, -0.5 * b_bot, z_bp),
             _pt(+0.5 * L_bot, +0.5 * b_bot, z_bp),
             _pt(-0.5 * L_bot, +0.5 * b_bot, z_bp)],
            mat, story, tid, part_class="5",
        )
        if bot_pl is not None:
            b.add_weld(main_obj, bot_pl, aw_bot, shop_weld=False, both_sides=True)
            b.add_weld(seg0_obj, bot_pl, aw_bot, shop_weld=False, both_sides=True)
            b.add_weld(seg1_obj, bot_pl, aw_bot, shop_weld=False, both_sides=True)

        if filler_t >= 2.0:
            lw_b = float(g.get("bot_plate_ext_mm", 300.0) or 300.0)
            s_fil_in = 0.5 * float(item["a_prime_mm"]) + 10.0
            s_fil_out = s_fil_in + lw_b
            z_fil = -d_c - 0.5 * filler_t
            for side_sgn, seg_obj, s_lbl in ((-1.0, seg0_obj, "S1"), (+1.0, seg1_obj, "S2")):
                fpl = b.add_plate(
                    f"CONT_FILLER_{s_lbl}_{tid}", filler_t,
                    [_pt(side_sgn * s_fil_in, -0.5 * b_bot, z_fil),
                     _pt(side_sgn * s_fil_out, -0.5 * b_bot, z_fil),
                     _pt(side_sgn * s_fil_out, +0.5 * b_bot, z_fil),
                     _pt(side_sgn * s_fil_in, +0.5 * b_bot, z_fil)],
                    mat, story, tid, part_class="9",
                )
                if fpl is not None and bot_pl is not None:
                    b.add_weld(seg_obj, fpl, 6.0, shop_weld=False)
                    b.add_weld(bot_pl, fpl, 6.0, shop_weld=False)

    return True


def apply_all_continuous_connections_native(
    rt: TeklaRuntimeHandle,
    cont_items: List[Dict[str, Any]],
    part_by_scp_id: Dict[str, Any],
    replace_existing: bool = True,
    story_filter: str = "ALL",
    progress_cb: Optional[Callable[[int, str], None]] = None,
    pct_start: int = 86,
    pct_end: int = 96,
) -> TeklaContinuousConnStats:
    """اعمال بومی تمام اتصالات پیوسته تیر روی تیر (Alt 1 & Alt 2) در پنجره باز Tekla Structures."""
    stats = TeklaContinuousConnStats(total_requested=len(cont_items))
    if not cont_items:
        return stats

    if replace_existing:
        if progress_cb:
            progress_cb(pct_start, "پاکسازی اتصالات پیوسته تیر قبلی در Tekla...")
        stats.replaced_old = cleanup_previous_continuous_objects(rt, story_filter=story_filter)

    builder = _ContinuousNativeBuilder(rt, stats)
    n_tot = max(1, len(cont_items))

    for idx, item in enumerate(cont_items):
        if progress_cb:
            pct = pct_start + int((pct_end - pct_start) * idx / n_tot)
            progress_cb(pct, f"ساخت بومی اتصال پیوسته تیر ({idx+1}/{len(cont_items)} | {item.get('type_id','')} — {item.get('alt_mode','')})...")

        main_obj = part_by_scp_id.get(item.get("main_beam_id", ""))
        seg0_obj = part_by_scp_id.get(item.get("seg0_beam_id", ""))
        seg1_obj = part_by_scp_id.get(item.get("seg1_beam_id", ""))
        if main_obj is None or seg0_obj is None or seg1_obj is None:
            stats.skipped_missing_part += 1
            continue

        if _build_one_continuous_crossing(builder, item, main_obj, seg0_obj, seg1_obj):
            stats.built_crossings += 1
            if str(item.get("alt_mode", "ALT1")).upper() == "ALT2":
                stats.alt2_built += 1
            else:
                stats.alt1_built += 1

    return stats
