# -*- coding: utf-8 -*-
"""
tekla_link/conn_rigid_native.py
فاز ۳ — ساخت کاملاً بومی اتصالات صلب لرزه‌ای (WFP / BFP / RBS / TREE_SPLICE) و چشمه اتصال ستون‌ها (Panel Zone)
در Tekla Structures Open API (صفر مخروط قرمز، ۱۰۰٪ قابل ویرایش و آماده شاپ‌دراوینگ/CNC):

  ۱. WFP (Welded Flange Plate):
     - ورق بال فوقانی ذوزنقه‌ای واقعی (عرض b2 در بر ستون تا b1 در انتها) + جوش شیاری/گوشه
     - ورق بال تحتانی عریض (عرض b3 > bf جهت جوش تخت کارگاهی)
     - دو نبشی L-شکل جان (۲ ورق دقیق ContourPlate در دو سمت جان تیر)
  ۲. BFP (Bolted Flange Plate):
     - ورق بال بالا (ذوزنقه‌ای/مستطیلی) و پایین + TSM.BoltArray واقعی شش‌گوش روی هر دو بال
     - ورق تکی برشی جان + BoltArray جان
  ۳. RBS (Reduced Beam Section — Dogbone):
     - برش‌های کمانی سه‌بعدی واقعی BooleanPart (BOOLEAN_CUT با کمان ۱۱ نقطه‌ای نرم) روی هر ۴ لبه بال بالا و پایین تیر
     - تسمه‌های پشت‌بند جوش CJP زیر بال بالا و پایین در بر ستون
     - ورق تکی برشی جان (یک‌ستونه یا دوستونه) + BoltArray واقعی
  ۴. TREE_SPLICE (اتصال درختی با وصله پیچی در فاصله stub):
     - ورق برشی جان در بر ستون + جوش CJP بال‌ها
     - در محل وصله (فاصله stub): ورق بیرونی بال + ۲ ورق داخلی بال (بالا و پایین) + ۲ ورق وصله جان + BoltArray دوطرفه
  ۵. Panel Zone (چشمه اتصال ستون):
     - ستون‌های BOX / CFT: دیافراگم‌های افقی داخلی با پخ گوشه ۴۵ درجه (15mm) در تراز دقیق بال بالا و پایین تیر
     - ستون‌های H / IPB / HEB: جفت ورق‌های پیوستگی پخ‌دار + ورق‌های مضاعف جان (با گسترش 150mm بالا و پایین)
     - ستون‌های صلیبی CRS: ۴ ورق پیوستگی ربع‌صفحه‌ای در هر تراز (مجموعاً ۸ ورق در گره)
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from tekla_link.runtime_loader import TeklaRuntimeHandle
from tekla_link.conn_simple_native import (
    _TeklaBoltCatalogResolver,
    _safe_get_uda_str,
    _safe_set_uda,
    _v_add,
    _v_cross,
    _v_dot,
    _v_norm,
    _v_scale,
    Vec3,
)


@dataclass
class TeklaRigidAndPZStats:
    rigid_requested: int = 0
    rigid_built: int = 0
    rbs_cuts: int = 0
    weld_access_cuts: int = 0
    rigid_plates: int = 0
    rigid_bolts: int = 0
    rigid_welds: int = 0
    pz_joints_built: int = 0
    pz_plates: int = 0
    pz_welds: int = 0
    replaced_old: int = 0
    by_type: Dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "rigid_requested": self.rigid_requested,
            "rigid_built": self.rigid_built,
            "rbs_cuts": self.rbs_cuts,
            "weld_access_cuts": self.weld_access_cuts,
            "rigid_plates": self.rigid_plates,
            "rigid_bolts": self.rigid_bolts,
            "rigid_welds": self.rigid_welds,
            "pz_joints_built": self.pz_joints_built,
            "pz_plates": self.pz_plates,
            "pz_welds": self.pz_welds,
            "replaced_old": self.replaced_old,
            "by_type": dict(self.by_type),
        }


def _tekla_mat(grade: str) -> str:
    return "S355JR" if "52" in str(grade or "").upper() else "S235JR"


def _pt_local(item: Dict[str, Any], s_mm: float, x_w_mm: float, y_up_mm: float) -> Vec3:
    p0 = item["p_node"]
    u = item["u_in"]
    vx = item["vx_in"]
    vy = item["vy_up"]
    return (
        p0[0] + u[0] * s_mm + vx[0] * x_w_mm + vy[0] * y_up_mm,
        p0[1] + u[1] * s_mm + vx[1] * x_w_mm + vy[1] * y_up_mm,
        p0[2] + u[2] * s_mm + vx[2] * x_w_mm + vy[2] * y_up_mm,
    )


def cleanup_previous_rigid_and_pz_objects(rt: TeklaRuntimeHandle, story_filter: str = "ALL") -> int:
    """پاکسازی قطعات صلب، برش‌های RBS و ورق‌های چشمه اتصال قبلی SteelConnPro پیش از بازسازی بدون تکرار."""
    TSM = rt.TSM
    sf = (story_filter or "ALL").strip().upper()
    removed = 0
    sel = rt.model.GetModelObjectSelector()

    enum_types = []
    for attr in ("CONTOURPLATE", "BEAM", "BOLT_ARRAY"):
        val = getattr(TSM.ModelObject.ModelObjectEnum, attr, None)
        if val is not None:
            enum_types.append(val)

    to_delete: List[Any] = []
    host_beams: List[Any] = []
    for et in enum_types:
        try:
            en = sel.GetAllObjectsWithType(et)
            while en.MoveNext():
                obj = en.Current
                if obj is None:
                    continue
                if et == getattr(TSM.ModelObject.ModelObjectEnum, "BEAM", None) and _safe_get_uda_str(obj, "SCP_ID"):
                    st_u = _safe_get_uda_str(obj, "SCP_STORY").upper()
                    if sf == "ALL" or not st_u or st_u == sf:
                        host_beams.append(obj)
                    continue
                role = _safe_get_uda_str(obj, "SCP_ROLE")
                if role not in ("RIGID_CONN", "PANEL_ZONE"):
                    continue
                if sf != "ALL":
                    st_u = _safe_get_uda_str(obj, "SCP_STORY").upper()
                    if st_u and st_u != sf:
                        continue
                to_delete.append(obj)
        except Exception:
            pass

    # حذف برش‌های RBS قبلی (بدون دست زدن به برش‌های Cope اتصالات مفصلی!)
    for bm in host_beams:
        try:
            b_en = bm.GetBooleans()
            while b_en.MoveNext():
                bo = b_en.Current
                if bo is not None and _safe_get_uda_str(bo, "SCP_ROLE") == "RIGID_CONN":
                    to_delete.append(bo)
        except Exception:
            pass
        for k in ("SCP_RBS_I", "SCP_RBS_J", "SCP_WAH_I", "SCP_WAH_J"):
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


class _RigidNativeBuilder:
    def __init__(self, rt: TeklaRuntimeHandle, bolt_resolver: _TeklaBoltCatalogResolver, stats: TeklaRigidAndPZStats) -> None:
        self.rt = rt
        self.TSM = rt.TSM
        self.TSG = rt.TSG
        self.bolt_resolver = bolt_resolver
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
        role: str = "RIGID_CONN",
        part_class: str = "5",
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
        _safe_set_uda(pl, "SCP_ROLE", role)
        _safe_set_uda(pl, "SCP_STORY", story)
        _safe_set_uda(pl, "SCP_TYPE_ID", type_id)
        if role == "PANEL_ZONE":
            self.stats.pz_plates += 1
        else:
            self.stats.rigid_plates += 1
        return pl

    def add_weld(
        self,
        main_obj: Any,
        sec_obj: Any,
        aw_mm: float,
        shop_weld: bool = True,
        both_sides: bool = False,
        is_cjp: bool = False,
        is_pz: bool = False,
    ) -> bool:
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
            w.AroundWeld = not is_cjp
            try:
                wt = (
                    self.TSM.BaseWeld.WeldTypeEnum.WELD_TYPE_BEVEL_GROOVE_SINGLE_BEVEL_BUTT
                    if is_cjp else
                    self.TSM.BaseWeld.WeldTypeEnum.WELD_TYPE_FILLET
                )
                w.TypeAbove = wt
                if both_sides:
                    w.TypeBelow = wt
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
                if is_pz:
                    self.stats.pz_welds += 1
                else:
                    self.stats.rigid_welds += 1
                return True
        except Exception:
            pass
        return False

    def add_bolt_array(
        self,
        part_main: Any,
        part_sec: Any,
        other_parts: Sequence[Any],
        origin_world: Vec3,
        dir_x_rows: Vec3,
        dir_y_cols: Vec3,
        bolt_diam_mm: float,
        bolt_grade: str,
        n_rows: int,
        s_row_mm: float,
        n_cols: int,
        s_col_mm: float,
        story: str,
        type_id: str,
    ) -> bool:
        if part_main is None or part_sec is None:
            return False
        nr = max(1, min(12, int(n_rows)))
        nc = max(1, min(4, int(n_cols)))
        ux = _v_norm(dir_x_rows)
        uy = _v_norm(dir_y_cols)
        dot_xy = _v_dot(ux, uy)
        uy = _v_norm((uy[0] - dot_xy * ux[0], uy[1] - dot_xy * ux[1], uy[2] - dot_xy * ux[2]))

        wph = self.rt.model.GetWorkPlaneHandler()
        saved_plane = wph.GetCurrentTransformationPlane()
        try:
            cs = self.TSG.CoordinateSystem(self._pt3(origin_world), self._vec3(ux), self._vec3(uy))
            wph.SetCurrentTransformationPlane(self.TSM.TransformationPlane(cs))

            span_x = (nr - 1) * float(s_row_mm) if nr > 1 else 60.0
            ba = self.TSM.BoltArray()
            ba.PartToBoltTo = part_main
            ba.PartToBeBolted = part_sec
            for op in other_parts:
                if op is not None:
                    try:
                        ba.AddOtherPartToBolt(op)
                    except Exception:
                        pass

            ba.FirstPosition = self.TSG.Point(-0.5 * span_x, 0.0, 0.0)
            ba.SecondPosition = self.TSG.Point(0.5 * span_x, 0.0, 0.0)
            ba.BoltSize = float(bolt_diam_mm or 24.0)
            ba.Tolerance = 2.0
            ba.BoltStandard = self.bolt_resolver.resolve(bolt_grade, bolt_diam_mm)
            ba.BoltType = self.TSM.BoltGroup.BoltTypeEnum.BOLT_TYPE_SITE
            ba.CutLength = 150.0
            ba.Length = 0.0
            ba.ExtraLength = 5.0
            ba.ThreadInMaterial = self.TSM.BoltGroup.BoltThreadInMaterialEnum.THREAD_IN_MATERIAL_YES
            ba.Bolt = True
            ba.Washer1 = True
            ba.Washer2 = True
            ba.Nut1 = True
            ba.Position.Rotation = self.TSM.Position.RotationEnum.FRONT
            ba.Position.Plane = self.TSM.Position.PlaneEnum.MIDDLE
            ba.Position.Depth = self.TSM.Position.DepthEnum.MIDDLE

            if nr == 1:
                ba.AddBoltDistX(0.0)
            else:
                for _ in range(nr - 1):
                    ba.AddBoltDistX(float(s_row_mm))
            if nc == 1:
                ba.AddBoltDistY(0.0)
            else:
                for _ in range(nc - 1):
                    ba.AddBoltDistY(float(s_col_mm))

            ok = bool(ba.Insert())
            if ok:
                _safe_set_uda(ba, "SCP_ROLE", "RIGID_CONN")
                _safe_set_uda(ba, "SCP_STORY", story)
                _safe_set_uda(ba, "SCP_TYPE_ID", type_id)
                self.stats.rigid_bolts += 1
            return ok
        except Exception:
            return False
        finally:
            try:
                wph.SetCurrentTransformationPlane(saved_plane)
            except Exception:
                pass

    def add_two_plate_angle(
        self,
        name: str,
        leg_mm: float,
        t_mm: float,
        p_c_bot: Vec3,
        p_c_top: Vec3,
        d1: Vec3,
        d2: Vec3,
        mat: str,
        story: str,
        tid: str,
        part_class: str = "5",
    ) -> Tuple[Optional[Any], Optional[Any]]:
        """ساخت نبشی L دقیق ۲ورقی (ساق ۱ روی جان تیر فرعی، ساق ۲ روی وجه ستون) بدون هیچ خطای چرخش."""
        d1n, d2n = _v_norm(d1), _v_norm(d2)
        ta = max(6.0, float(t_mm))
        lg = max(ta + 25.0, float(leg_mm))

        o1 = _v_scale(d2n, 0.5 * ta)
        p1_b = _v_add(p_c_bot, o1)
        p1_t = _v_add(p_c_top, o1)
        pl1 = self.add_plate(
            f"{name}_L1", ta,
            [p1_b, _v_add(p1_b, _v_scale(d1n, lg)), _v_add(p1_t, _v_scale(d1n, lg)), p1_t],
            mat, story, tid, role="RIGID_CONN", part_class=part_class,
        )

        o2 = _v_scale(d1n, 0.5 * ta)
        p2_b0 = _v_add(_v_add(p_c_bot, o2), _v_scale(d2n, ta))
        p2_t0 = _v_add(_v_add(p_c_top, o2), _v_scale(d2n, ta))
        pl2 = self.add_plate(
            f"{name}_L2", ta,
            [p2_b0, _v_add(p2_b0, _v_scale(d2n, lg - ta)), _v_add(p2_t0, _v_scale(d2n, lg - ta)), p2_t0],
            mat, story, tid, role="RIGID_CONN", part_class=part_class,
        )
        if pl1 is not None and pl2 is not None:
            self.add_weld(pl1, pl2, max(5.0, ta), shop_weld=True)
        return pl1, pl2

    def cut_circular_hole_in_plate(
        self,
        plate_obj: Any,
        cx_mm: float,
        cy_mm: float,
        z_mm: float,
        diam_mm: float,
        t_plate_mm: float,
        story: str,
        name: str = "CFT_HOLE",
    ) -> bool:
        """برش دایره‌ای واقعی BooleanPart داخل دیافراگم افقی CFT (سوراخ بتن‌ریزی / هواگیری — بند ۱۰-۳-۵-۷-۴)."""
        if plate_obj is None or diam_mm < 14.0:
            return False
        half_h = max(30.0, t_plate_mm + 25.0)
        op = self.TSM.Beam(self._pt3((cx_mm, cy_mm, z_mm - half_h)), self._pt3((cx_mm, cy_mm, z_mm + half_h)))
        op.Name = name
        op.Profile.ProfileString = f"D{int(round(diam_mm))}"
        op.Material.MaterialString = "ANTIMATERIAL"
        op.Class = getattr(self.TSM.BooleanPart, "BooleanOperativeClassName", "0")
        op.Position.Plane = self.TSM.Position.PlaneEnum.MIDDLE
        op.Position.Depth = self.TSM.Position.DepthEnum.MIDDLE
        if not op.Insert():
            return False
        ok = False
        try:
            bp = self.TSM.BooleanPart()
            bp.Father = plate_obj
            bp.SetOperativePart(op)
            bp.Type = self.TSM.BooleanPart.BooleanTypeEnum.BOOLEAN_CUT
            if bp.Insert():
                _safe_set_uda(bp, "SCP_ROLE", "PANEL_ZONE")
                _safe_set_uda(bp, "SCP_STORY", story)
                ok = True
        finally:
            try:
                op.Delete()
            except Exception:
                pass
        return ok

    def apply_rbs_dogbone_cuts(
        self,
        beam_obj: Any,
        item: Dict[str, Any],
        a_mm: float,
        b_mm: float,
        c_mm: float,
        r_mm: float,
    ) -> int:
        """
        برش‌های کمانی سه‌بعدی واقعی RBS (Dogbone) روی هر ۴ لبه بال بالا و پایین تیر با BooleanPart (BOOLEAN_CUT):
          - قوس دایره‌ای دقیق با ۱۱ نقطه نمونه (R = (4c^2 + b^2) / (8c)) برای شاپ‌دراوینگ CNC تمیز.
        """
        if beam_obj is None or b_mm < 40.0 or c_mm < 5.0:
            return 0
        et = item["end_tag"]
        uda_k = f"SCP_RBS_{et}"
        if _safe_get_uda_str(beam_obj, uda_k) == "YES":
            return 0

        face = float(item["face_mm"])
        d_bm = float(item["d_mm"])
        bf_bm = float(item["bf_mm"])
        tf_bm = float(item["tf_mm"])

        r_calc = (4.0 * c_mm * c_mm + b_mm * b_mm) / max(1.0, 8.0 * c_mm)
        R = max(r_calc, float(r_mm or r_calc))
        s_mid = face + a_mm + 0.5 * b_mm
        cut_thick = max(24.0, round(tf_bm + 22.0, 0))
        x_out = 0.5 * bf_bm + 25.0
        n_seg = 10

        cuts_done = 0
        for fl_lbl, y_fl in (("T", 0.5 * d_bm - 0.5 * tf_bm), ("B", -0.5 * d_bm + 0.5 * tf_bm)):
            for side_lbl, sgn_x in (("L", 1.0), ("R", -1.0)):
                poly_pts: List[Vec3] = [
                    _pt_local(item, s_mid - 0.5 * b_mm, sgn_x * x_out, y_fl),
                    _pt_local(item, s_mid + 0.5 * b_mm, sgn_x * x_out, y_fl),
                ]
                # قوس کمانی از s_mid + b/2 تا s_mid - b/2
                for k in range(n_seg + 1):
                    ds = 0.5 * b_mm - (b_mm * k / n_seg)
                    sag = max(0.0, math.sqrt(max(0.0, R * R - ds * ds)) - (R - c_mm))
                    x_arc = 0.5 * bf_bm - sag
                    poly_pts.append(_pt_local(item, s_mid + ds, sgn_x * x_arc, y_fl))

                op = self.TSM.ContourPlate()
                op.Name = f"RBS_CUT_{et}_{fl_lbl}{side_lbl}"
                op.Profile.ProfileString = f"PL{int(round(cut_thick))}"
                op.Material.MaterialString = "ANTIMATERIAL"
                op.Class = getattr(self.TSM.BooleanPart, "BooleanOperativeClassName", "0")
                op.Position.Depth = self.TSM.Position.DepthEnum.MIDDLE
                for pv in poly_pts:
                    op.AddContourPoint(self.TSM.ContourPoint(self._pt3(pv), None))

                if op.Insert():
                    try:
                        bp = self.TSM.BooleanPart()
                        bp.Father = beam_obj
                        bp.SetOperativePart(op)
                        bp.Type = self.TSM.BooleanPart.BooleanTypeEnum.BOOLEAN_CUT
                        if bp.Insert():
                            _safe_set_uda(bp, "SCP_ROLE", "RIGID_CONN")
                            _safe_set_uda(bp, "SCP_STORY", item["story"])
                            cuts_done += 1
                            self.stats.rbs_cuts += 1
                    finally:
                        try:
                            op.Delete()
                        except Exception:
                            pass

        if cuts_done > 0:
            _safe_set_uda(beam_obj, uda_k, "YES")
        return cuts_done

    def apply_weld_access_hole_cuts(
        self,
        beam_obj: Any,
        item: Dict[str, Any],
    ) -> int:
        """
        برش سه‌بعدی واقعی سوراخ دسترسی جوشکاری (Weld Access Hole — بند ۱۰-۲-۹-۱-۴ و ۱۰-۳-۲-۱۱-۵)
        در بالا و پایین جان انتهای تیر (RBS و TREE_SPLICE) با TSM.BooleanPart(BOOLEAN_CUT):
          - کاملاً منطبق با دیواره مایل یا قائم ستون (_face_s) و دارای قوس نرم ۵نقطه‌ای R >= 10mm!
        """
        if beam_obj is None:
            return 0
        ct = str(item.get("conn_type", "")).upper()
        if ct not in ("RBS", "TREE_SPLICE", "WUF-W", "WUF_W"):
            return 0
        et = item["end_tag"]
        uda_k = f"SCP_WAH_{et}"
        if _safe_get_uda_str(beam_obj, uda_k) == "YES":
            return 0

        d_bm = float(item["d_mm"])
        tf_bm = float(item["tf_mm"])
        tw_bm = float(item["tw_mm"])
        h_clear = max(60.0, d_bm - 2.0 * tf_bm)

        gr = item.get("geometry") or {}
        wah = gr.get("weld_access_hole") or {}
        if wah and wah.get("required"):
            l_mm = max(35.0, float(wah.get("l_mm", 45.0) or 45.0))
            l2_mm = max(8.0, min(l_mm - 15.0, float(wah.get("l2_mm", 14.0) or 14.0)))
            h_mm = max(18.0, min(0.32 * h_clear, float(wah.get("h_mm", 25.0) or 25.0)))
            r_mm = max(8.0, min(0.6 * h_mm, float(wah.get("R_mm", 10.0) or 10.0)))
        else:
            # فال‌بک ایمن برای Snapshot طراحی‌شده پیش از زیرگام ۱-۲
            if ct == "TREE_SPLICE":
                l_mm = max(45.0, round(3.0 * tf_bm / 5.0) * 5.0)
                l2_mm = max(12.0, min(l_mm - 18.0, tf_bm))
                h_mm = min(0.32 * h_clear, min(tf_bm + 6.0, max(20.0, 0.85 * tf_bm)))
            else:
                l_mm = max(40.0, math.ceil(1.5 * tw_bm / 5.0) * 5.0)
                l2_mm = max(10.0, 0.30 * l_mm)
                h_mm = min(50.0, min(0.28 * h_clear, max(20.0, tw_bm + 5.0)))
            r_mm = 10.0

        cut_thick = max(24.0, round(tw_bm + 24.0, 0))
        cuts_done = 0

        for lbl, sgn_y in (("T", 1.0), ("B", -1.0)):
            y_in = sgn_y * (0.5 * d_bm - tf_bm)
            y_deep = y_in - sgn_y * h_mm
            s_face = _face_s(item, y_in)
            s_back = s_face - 14.0
            s_arc_c = s_face + l_mm - r_mm
            y_arc_c = y_deep + sgn_y * r_mm

            # پروفیل ساده و نرم سوراخ دسترسی: خط افقی روی ریشه بال (l2) -> شیب ملایم -> قوس ۵ نقطه‌ای R -> بازگشت افقی
            poly_pts: List[Vec3] = [
                _pt_local(item, s_back, 0.0, y_in),
                _pt_local(item, s_face + l2_mm, 0.0, y_in),
            ]
            # قوس نرم از زاویه 0° (لبه جلویی سوراخ) تا 90° (کف سوراخ)
            for k in range(5):
                ang = (0.5 * math.pi) * (k / 4.0)
                s_p = s_arc_c + r_mm * math.cos(ang)
                y_p = y_arc_c - sgn_y * r_mm * math.sin(ang)
                poly_pts.append(_pt_local(item, s_p, 0.0, y_p))
            poly_pts.append(_pt_local(item, s_back, 0.0, y_deep))

            op = self.TSM.ContourPlate()
            op.Name = f"WAH_CUT_{et}_{lbl}"
            op.Profile.ProfileString = f"PL{int(round(cut_thick))}"
            op.Material.MaterialString = "ANTIMATERIAL"
            op.Class = getattr(self.TSM.BooleanPart, "BooleanOperativeClassName", "0")
            op.Position.Depth = self.TSM.Position.DepthEnum.MIDDLE
            for pv in poly_pts:
                op.AddContourPoint(self.TSM.ContourPoint(self._pt3(pv), None))

            if op.Insert():
                try:
                    bp = self.TSM.BooleanPart()
                    bp.Father = beam_obj
                    bp.SetOperativePart(op)
                    bp.Type = self.TSM.BooleanPart.BooleanTypeEnum.BOOLEAN_CUT
                    if bp.Insert():
                        _safe_set_uda(bp, "SCP_ROLE", "RIGID_CONN")
                        _safe_set_uda(bp, "SCP_SUBROLE", "WELD_ACCESS_HOLE")
                        _safe_set_uda(bp, "SCP_STORY", item["story"])
                        cuts_done += 1
                        self.stats.weld_access_cuts += 1
                finally:
                    try:
                        op.Delete()
                    except Exception:
                        pass

        if cuts_done > 0:
            _safe_set_uda(beam_obj, uda_k, "YES")
        return cuts_done


# ==============================================================================
# سازنده‌های بومی هر ۴ خانواده اتصال صلب (WFP / BFP / RBS / TREE_SPLICE)
# ==============================================================================
def _face_s(item: Dict[str, Any], y_loc: float) -> float:
    """فاصله دقیق s تا دیواره واقعی ستون در تراز عمودی محلی y_loc (حتی برای ستون‌های مایل ۲۳.۸°!)."""
    m_par = float(item.get("col_incl_slope_par", 0.0) or 0.0)
    if abs(m_par) < 0.015:
        return float(item["face_mm"])
    h_h = float(item.get("col_incl_h_horiz_mm", item["face_mm"]) or item["face_mm"])
    z_top = float(item.get("col_incl_z_top_mm", float(item["p_node"][2]) + 0.5 * float(item["d_mm"])))
    dz = (float(item["p_node"][2]) + float(y_loc)) - z_top
    return h_h + m_par * dz


def _apply_inclined_col_end_fitting(b: _RigidNativeBuilder, bm_obj: Any, item: Dict[str, Any], gap_mm: float = 15.0) -> bool:
    """
    برش مایل قطعی (TSM.CutPlane) انتهای تیر موازی با دیواره ستون مایل برای جلوگیری ۱۰۰٪ از نفوذ تیر داخل حفره ستون باکس!
      - نرمال صفحه برش = AxisX × AxisY = t_wall × vx_in که دقیقاً عمود بر دیواره مایل و به سمت داخل ستون (-u_in) اشاره می‌کند،
        بنابراین کل بخش اضافی تیر داخل حفره ستون باکس را بدون خطا و با گپ یکنواخت ۱۵mm حذف می‌کند!
    """
    m_par = float(item.get("col_incl_slope_par", 0.0) or 0.0)
    if bm_obj is None or m_par >= -0.015:
        return False
    try:
        u_in = tuple(item["u_in"])
        vx_in = tuple(item["vx_in"])
        vy_up = tuple(item["vy_up"])
        # بردار مماس بر دیواره ستون مایل در صفحه تیر (رو به بالا): t_wall = normalize(m_par * u_in + vy_up)
        twx = m_par * u_in[0] + vy_up[0]
        twy = m_par * u_in[1] + vy_up[1]
        twz = m_par * u_in[2] + vy_up[2]
        twl = math.sqrt(twx * twx + twy * twy + twz * twz) or 1.0
        t_wall = (twx / twl, twy / twl, twz / twl)

        # اطمینان از جهت درست نرمال (AxisX × AxisY باید هم‌جهت -u_in یعنی به سمت داخل ستون باشد تا قسمت داخل ستون حذف شود!)
        nx = t_wall[1] * vx_in[2] - t_wall[2] * vx_in[1]
        ny = t_wall[2] * vx_in[0] - t_wall[0] * vx_in[2]
        nz = t_wall[0] * vx_in[1] - t_wall[1] * vx_in[0]
        dot_in = nx * u_in[0] + ny * u_in[1] + nz * u_in[2]
        if dot_in > 0.0:
            ax_v, ay_v = vx_in, t_wall
        else:
            ax_v, ay_v = t_wall, vx_in

        s_cl = _face_s(item, 0.0) + gap_mm * math.sqrt(1.0 + m_par * m_par)
        p_fit = _pt_local(item, s_cl, 0.0, 0.0)

        # پاکسازی برش قبلی روی این تیر (ضد تکرار)
        try:
            en = bm_obj.GetBooleans()
            olds = []
            while en.MoveNext():
                bo = en.Current
                if bo is not None and _safe_get_uda_str(bo, "SCP_ROLE") == "RIGID_CONN":
                    olds.append(bo)
            for bo in olds:
                try:
                    bo.Delete()
                except Exception:
                    pass
        except Exception:
            pass

        cut_cls = getattr(b.TSM, "CutPlane", None) or getattr(b.TSM, "Fitting", None)
        if cut_cls is None:
            return False

        cp = cut_cls()
        cp.Father = bm_obj
        cp.Plane = b.TSM.Plane()
        cp.Plane.Origin = b._pt3(p_fit)
        cp.Plane.AxisX = b.TSG.Vector(float(ax_v[0]), float(ax_v[1]), float(ax_v[2]))
        cp.Plane.AxisY = b.TSG.Vector(float(ay_v[0]), float(ay_v[1]), float(ay_v[2]))
        if cp.Insert():
            _safe_set_uda(cp, "SCP_ROLE", "RIGID_CONN")
            _safe_set_uda(cp, "SCP_TYPE", str(item.get("type_id", "")))
            _safe_set_uda(cp, "SCP_STORY", str(item.get("story", "")))
            return True
    except Exception:
        pass
    return False

def _build_wfp_native(b: _RigidNativeBuilder, item: Dict[str, Any], col_obj: Any, bm_obj: Any) -> bool:
    """WFP: ورق بال فوقانی ذوزنقه‌ای + ورق بال تحتانی عریض + دو نبشی جان."""
    fc = item.get("flange_connection") or {}
    wc = item.get("web_connection") or {}
    ptop = fc.get("plate_top") or {}
    pbot = fc.get("plate_bottom") or {}
    story, tid = item["story"], item["type_id"]
    mat = _tekla_mat(fc.get("plate_steel", ptop.get("plate_steel", "ST37")))
    face, d_bm, bf_bm, tf_bm, tw_bm = float(item["face_mm"]), float(item["d_mm"]), float(item["bf_mm"]), float(item["tf_mm"]), float(item["tw_mm"])
    u_in, vx_in = tuple(item["u_in"]), tuple(item["vx_in"])

    # ۱) ورق بال فوقانی ذوزنقه‌ای (b2 در بر ستون تا b1 در انتها)
    lt = max(120.0, float(ptop.get("L_final_mm", 320.0) or 320.0))
    tt = max(8.0, float(ptop.get("t_mm", 15.0) or 15.0))
    b1 = max(60.0, float(ptop.get("b1_mm", max(80.0, bf_bm - 30.0)) or max(80.0, bf_bm - 30.0)))
    b2 = max(b1, float(ptop.get("b2_mm", min(bf_bm, b1 + 30.0)) or b1))
    lp = max(25.0, min(0.45 * lt, float(ptop.get("lp_mm", 80.0) or 80.0)))
    y_tp = 0.5 * d_bm + 0.5 * tt

    if b2 > b1 + 2.0:
        pts_t = [
            _pt_local(item, face, -0.5 * b2, y_tp),
            _pt_local(item, face + lp, -0.5 * b1, y_tp),
            _pt_local(item, face + lt, -0.5 * b1, y_tp),
            _pt_local(item, face + lt, +0.5 * b1, y_tp),
            _pt_local(item, face + lp, +0.5 * b1, y_tp),
            _pt_local(item, face, +0.5 * b2, y_tp),
        ]
    else:
        pts_t = [
            _pt_local(item, face, -0.5 * b1, y_tp),
            _pt_local(item, face + lt, -0.5 * b1, y_tp),
            _pt_local(item, face + lt, +0.5 * b1, y_tp),
            _pt_local(item, face, +0.5 * b1, y_tp),
        ]
    tp_pl = b.add_plate(f"WFP_TOP_{tid}", tt, pts_t, mat, story, tid, part_class="5")
    aw_t = float(ptop.get("weld_aw_mm", 8.0) or 8.0)
    if tp_pl is not None:
        b.add_weld(col_obj, tp_pl, tt, shop_weld=True, is_cjp=True)
        b.add_weld(bm_obj, tp_pl, aw_t, shop_weld=False, both_sides=True)

    # ۲) ورق بال تحتانی عریض (عرض b3)
    lb = max(120.0, float(pbot.get("L_final_mm", lt) or lt))
    tb = max(8.0, float(pbot.get("t_mm", tt) or tt))
    b3 = max(bf_bm + 20.0, float(pbot.get("b3_mm", bf_bm + 40.0) or (bf_bm + 40.0)))
    y_bp = -0.5 * d_bm - 0.5 * tb
    bp_pl = b.add_plate(
        f"WFP_BOT_{tid}", tb,
        [_pt_local(item, face, -0.5 * b3, y_bp),
         _pt_local(item, face + lb, -0.5 * b3, y_bp),
         _pt_local(item, face + lb, +0.5 * b3, y_bp),
         _pt_local(item, face, +0.5 * b3, y_bp)],
        mat, story, tid, part_class="5",
    )
    aw_b = float(pbot.get("weld_aw_mm", aw_t) or aw_t)
    if bp_pl is not None:
        b.add_weld(col_obj, bp_pl, tb, shop_weld=True, is_cjp=True)
        b.add_weld(bm_obj, bp_pl, aw_b, shop_weld=False, both_sides=True)

    # ۳) دو نبشی جان (2L) چسبیده به بر ستون و دو سمت جان تیر
    leg_a = max(50.0, float(wc.get("leg_mm", 80.0) or 80.0))
    t_a = max(6.0, float(wc.get("t_mm", 8.0) or 8.0))
    len_a = max(80.0, min(d_bm - 2.0 * tf_bm - 20.0, float(wc.get("length_mm", 0.65 * d_bm) or (0.65 * d_bm))))
    aw_w = float(wc.get("weld_aw_mm", 6.0) or 6.0)
    for lbl_s, sgn in (("L", 1.0), ("R", -1.0)):
        pl1, pl2 = b.add_two_plate_angle(
            f"WFP_2L_{lbl_s}_{tid}", leg_a, t_a,
            _pt_local(item, face, sgn * 0.5 * tw_bm, -0.5 * len_a),
            _pt_local(item, face, sgn * 0.5 * tw_bm, +0.5 * len_a),
            u_in, _v_scale(vx_in, sgn), mat, story, tid, part_class="10",
        )
        if pl2 is not None:
            b.add_weld(col_obj, pl2, aw_w, shop_weld=True)
        if pl1 is not None:
            b.add_weld(bm_obj, pl1, aw_w, shop_weld=False)

    return (tp_pl is not None) or (bp_pl is not None)


def _build_bfp_native(b: _RigidNativeBuilder, item: Dict[str, Any], col_obj: Any, bm_obj: Any) -> bool:
    """BFP: ورق‌های بال بالا و پایین پیچی + BoltArray دو بال + ورق برشی پیچی جان (با پشتیبانی کامل ستون‌های مایل!)."""
    fc = item.get("flange_connection") or {}
    wc = item.get("web_connection") or {}
    story, tid = item["story"], item["type_id"]
    mat = _tekla_mat(fc.get("plate_steel", "ST37"))
    bgrade_f = str(fc.get("bolt_grade", "10.9") or "10.9")
    face, d_bm, bf_bm, tf_bm, tw_bm = float(item["face_mm"]), float(item["d_mm"]), float(item["bf_mm"]), float(item["tf_mm"]), float(item["tw_mm"])
    u_in, vx_in, vy_up = tuple(item["u_in"]), tuple(item["vx_in"]), tuple(item["vy_up"])
    m_par = float(item.get("col_incl_slope_par", 0.0) or 0.0)
    is_incl_col = abs(m_par) >= 0.015

    # برش مایل انتهای تیر موازی با دیواره ستون مایل (حذف ۱۰۰٪ نفوذ تیر و پیچ‌ها به داخل حفره ستون!)
    if m_par < -0.015:
        _apply_inclined_col_end_fitting(b, bm_obj, item, gap_mm=15.0)

    lp = max(160.0, float(fc.get("plate_length_mm", 360.0) or 360.0))
    tp = max(10.0, float(fc.get("plate_thickness_mm", 20.0) or 20.0))
    bfa = max(80.0, float(fc.get("top_plate_width_beam_mm", bf_bm) or bf_bm))
    bfa2 = max(bfa, float(fc.get("top_plate_width_col_mm", bfa) or bfa))
    bfb = max(80.0, float(fc.get("bottom_plate_width_mm", bf_bm) or bf_bm))

    # ۱) ورق بال بالا و پایین — روی ستون مایل هر ورق دقیقاً از دیواره واقعی همان تراز شروع می‌شود!
    y_tp = 0.5 * d_bm + 0.5 * tp
    y_bp = -0.5 * d_bm - 0.5 * tp
    s_face_top = _face_s(item, 0.5 * d_bm)
    s_face_bot = _face_s(item, -0.5 * d_bm)
    # در تراز بال بالا روی ستون مایل که افقی در Z_top بریده شده، ورق بالا 55mm روی جداره ۷۰ میلی‌متری بالای باکس همپوشانی و جوش می‌شود
    s_tp_start = (s_face_top - 55.0) if is_incl_col else s_face_top
    s_tp_end = s_face_top + lp
    s_bp_start = s_face_bot
    s_bp_end = s_face_bot + lp

    tp_pl = b.add_plate(
        f"BFP_TOP_{tid}", tp,
        [_pt_local(item, s_tp_start, -0.5 * bfa2, y_tp),
         _pt_local(item, s_tp_end, -0.5 * bfa, y_tp),
         _pt_local(item, s_tp_end, +0.5 * bfa, y_tp),
         _pt_local(item, s_tp_start, +0.5 * bfa2, y_tp)],
        mat, story, tid, part_class="5",
    )
    bp_pl = b.add_plate(
        f"BFP_BOT_{tid}", tp,
        [_pt_local(item, s_bp_start, -0.5 * bfb, y_bp),
         _pt_local(item, s_bp_end, -0.5 * bfb, y_bp),
         _pt_local(item, s_bp_end, +0.5 * bfb, y_bp),
         _pt_local(item, s_bp_start, +0.5 * bfb, y_bp)],
        mat, story, tid, part_class="5",
    )
    if tp_pl is not None:
        b.add_weld(col_obj, tp_pl, tp, shop_weld=True, is_cjp=True)
    if bp_pl is not None:
        b.add_weld(col_obj, bp_pl, tp, shop_weld=True, is_cjp=True)

    # ۲) پیچ‌های شش‌گوش روی هر دو بال (هر بال با s_mid_b مستقل خودش — ۱۰۰٪ بیرون از ستون!)
    db = max(16.0, float(fc.get("bolt_diameter_mm", 24.0) or 24.0))
    n_rows = int(fc.get("bolt_rows", 0) or 0)
    if n_rows <= 0:
        n_rows = max(2, int(fc.get("total_bolt_count", fc.get("bolt_count", 8)) or 8) // 2)
    s_r = max(2.6 * db, float(fc.get("spacing_rows_mm", 3.0 * db) or (3.0 * db)))
    le_l = max(1.5 * db, float(fc.get("edge_long_mm", 45.0) or 45.0))
    g_c = min(bf_bm - 50.0, max(65.0, float(fc.get("gage_cols_mm", max(70.0, bf_bm * 0.54)) or (bf_bm * 0.54))))

    s_first_t = max(s_face_top + 40.0, s_tp_end - le_l - (n_rows - 1) * s_r)
    s_mid_t = s_first_t + 0.5 * (n_rows - 1) * s_r
    s_first_b = max(s_face_bot + 40.0, s_bp_end - le_l - (n_rows - 1) * s_r)
    s_mid_b = s_first_b + 0.5 * (n_rows - 1) * s_r

    if tp_pl is not None:
        b.add_bolt_array(bm_obj, tp_pl, [], _pt_local(item, s_mid_t, 0.0, 0.5 * d_bm), u_in, vx_in, db, bgrade_f, n_rows, s_r, 2, g_c, story, tid)
    if bp_pl is not None:
        b.add_bolt_array(bm_obj, bp_pl, [], _pt_local(item, s_mid_b, 0.0, -0.5 * d_bm), u_in, vx_in, db, bgrade_f, n_rows, s_r, 2, g_c, story, tid)

    # ۳) ورق تکی برشی جان (ذوزنقه‌ای منطبق بر دیواره مایل ستون!) + توزیع یکنواخت پیچ‌ها در کل ارتفاع ورق (۱ یا ۲ ستونه)
    db_w = max(16.0, float(wc.get("bolt_diameter_mm", 22.0 if d_bm >= 650.0 else 20.0) or 20.0))
    le_w = max(28.0, float(wc.get("bolt_edge_mm", max(35.0, 1.8 * db_w)) or 35.0))
    hw_p = min(d_bm - 2.0 * tf_bm - 24.0, max(120.0, float(wc.get("plate_height_mm", d_bm - 2.0 * tf_bm - 40.0) or 240.0)))
    n_cols_w = max(1, min(2, int(wc.get("bolt_cols", 1) or 1)))
    nb_raw = int(wc.get("bolt_count", 0) or 0)
    n_rows_w = int(wc.get("bolt_rows", 0) or 0)
    if n_rows_w <= 0:
        if nb_raw > 0:
            n_rows_w = max(2, int(math.ceil(nb_raw / float(n_cols_w))))
        else:
            # فال‌بک مهندسی در صورت طراحی‌نشدن مجدد: توزیع متناسب با عمق تیر (گام ~85mm در کل ورق!)
            n_rows_w = max(3, min(11, int((hw_p - 2.0 * le_w) // 85.0) + 1))
    n_rows_w = max(2, min(14, n_rows_w))

    # توزیع یکنواخت گام پیچ‌ها در کل ارتفاع ورق جان (حداکثر گام 135mm — هیچ فضای خالی غیرعادی بالا و پایین باقی نمی‌ماند!)
    s_min_w = max(2.6 * db_w, 50.0)
    s_max_w = 135.0
    if n_rows_w > 1:
        sw_even = (hw_p - 2.0 * le_w) / float(n_rows_w - 1)
        if sw_even > s_max_w:
            # افزایش تعداد ردیف برای پوشش تمیز کل ارتفاع ورق یا کوچک کردن ورق اگر بیش از حد بلند بود
            n_rows_w = min(14, max(n_rows_w, int(math.ceil((hw_p - 2.0 * le_w) / s_max_w)) + 1))
            sw = max(s_min_w, (hw_p - 2.0 * le_w) / float(n_rows_w - 1))
        elif sw_even < s_min_w:
            n_rows_w = max(2, int((hw_p - 2.0 * le_w) // s_min_w) + 1)
            sw = max(2.2 * db_w, (hw_p - 2.0 * le_w) / float(max(1, n_rows_w - 1)))
        else:
            sw = sw_even
    else:
        sw = 70.0

    sh_w = max(3.0 * db_w, float(wc.get("bolt_gage_mm", 3.0 * db_w) or (3.0 * db_w))) if n_cols_w > 1 else 0.0
    bw_p = max(2.0 * le_w + (n_cols_w - 1) * sh_w + 25.0, float(wc.get("plate_width_mm", 110.0) or 110.0))
    tw_p = max(10.0, float(wc.get("plate_thickness_mm", max(10.0, tw_bm)) or 12.0))
    x_wp = 0.5 * tw_bm + 0.5 * tw_p
    s_wb_bot = _face_s(item, -0.5 * hw_p)
    s_wb_top = _face_s(item, +0.5 * hw_p)
    s_wb_front = max(s_wb_bot, s_wb_top) + bw_p

    wp_pl = b.add_plate(
        f"BFP_WEB_{tid}", tw_p,
        [_pt_local(item, s_wb_bot, x_wp, -0.5 * hw_p),
         _pt_local(item, s_wb_front, x_wp, -0.5 * hw_p),
         _pt_local(item, s_wb_front, x_wp, +0.5 * hw_p),
         _pt_local(item, s_wb_top, x_wp, +0.5 * hw_p)],
        mat, story, tid, part_class="11",
    )
    if wp_pl is not None:
        b.add_weld(col_obj, wp_pl, max(6.0, 0.8 * tw_p), shop_weld=True, both_sides=True)
        s_wb_bolt = s_wb_front - le_w - 0.5 * (n_cols_w - 1) * sh_w
        b.add_bolt_array(bm_obj, wp_pl, [], _pt_local(item, s_wb_bolt, 0.5 * tw_bm, 0.0), vy_up, u_in, db_w, str(wc.get("bolt_grade", "10.9") or "10.9"), n_rows_w, sw, n_cols_w, sh_w, story, tid)

    return (tp_pl is not None) or (bp_pl is not None)


def _build_rbs_native(b: _RigidNativeBuilder, item: Dict[str, Any], col_obj: Any, bm_obj: Any) -> bool:
    """RBS: برش کمانی Dogbone روی ۴ لبه بال + جوش CJP بال‌ها + تسمه‌های پشت‌بند + ورق برشی پیچی جان."""
    fc = item.get("flange_connection") or {}
    wc = item.get("web_connection") or {}
    gr = item.get("geometry") or {}
    story, tid = item["story"], item["type_id"]
    mat = _tekla_mat(wc.get("plate_steel", "ST37"))
    face, d_bm, bf_bm, tf_bm, tw_bm = float(item["face_mm"]), float(item["d_mm"]), float(item["bf_mm"]), float(item["tf_mm"]), float(item["tw_mm"])
    u_in, vy_up = tuple(item["u_in"]), tuple(item["vy_up"])

    # ۱) برش‌های کمانی BooleanPart روی بال بالا و پایین تیر
    a_mm = float(gr.get("a_mm", fc.get("cut_a_mm", 0.55 * bf_bm)) or (0.55 * bf_bm))
    b_mm = float(gr.get("b_mm", fc.get("cut_b_mm", 0.72 * d_bm)) or (0.72 * d_bm))
    c_mm = float(gr.get("c_mm", fc.get("cut_c_mm", 0.22 * bf_bm)) or (0.22 * bf_bm))
    r_mm = float(gr.get("R_mm", fc.get("cut_R_mm", 0.0)) or 0.0)
    b.apply_rbs_dogbone_cuts(bm_obj, item, a_mm, b_mm, c_mm, r_mm)
    b.apply_weld_access_hole_cuts(bm_obj, item)

    # ۲) جوش شیاری نفوذ کامل CJP تیر به ستون + تسمه‌های پشت‌بند (Backing Bars) زیر بال بالا و پایین
    b.add_weld(col_obj, bm_obj, max(8.0, tf_bm), shop_weld=False, is_cjp=True)
    for lbl_bb, y_bb in (("TOP", 0.5 * d_bm - tf_bm - 4.0), ("BOT", -0.5 * d_bm - 4.0)):
        bb_pl = b.add_plate(
            f"RBS_BACK_{lbl_bb}_{tid}", 8.0,
            [_pt_local(item, face, -0.5 * bf_bm, y_bb),
             _pt_local(item, face + 22.0, -0.5 * bf_bm, y_bb),
             _pt_local(item, face + 22.0, +0.5 * bf_bm, y_bb),
             _pt_local(item, face, +0.5 * bf_bm, y_bb)],
            mat, story, tid, part_class="9",
        )
        if bb_pl is not None:
            b.add_weld(col_obj, bb_pl, 5.0, shop_weld=True)

    # ۳) ورق تکی برشی جان + پیچ‌های جان (۱ یا ۲ ستونه)
    _wah_h_rbs = float((gr.get("weld_access_hole") or {}).get("h_mm", 25.0) or 25.0)
    hw_p = min(d_bm - 2.0 * tf_bm - 2.0 * _wah_h_rbs - 12.0, max(100.0, float(wc.get("plate_height_mm", d_bm - 2.0 * tf_bm - 40.0) or 200.0)))
    bw_p = max(75.0, float(wc.get("plate_width_mm", 110.0) or 110.0))
    tw_p = max(8.0, float(wc.get("plate_thickness_mm", 10.0) or 10.0))
    x_wp = 0.5 * tw_bm + 0.5 * tw_p
    wp_pl = b.add_plate(
        f"RBS_WEB_{tid}", tw_p,
        [_pt_local(item, face, x_wp, -0.5 * hw_p),
         _pt_local(item, face + bw_p, x_wp, -0.5 * hw_p),
         _pt_local(item, face + bw_p, x_wp, +0.5 * hw_p),
         _pt_local(item, face, x_wp, +0.5 * hw_p)],
        mat, story, tid, part_class="11",
    )
    if wp_pl is not None:
        b.add_weld(col_obj, wp_pl, max(6.0, 0.8 * tw_p), shop_weld=True, both_sides=True)
        web_mode = str(wc.get("web_mode", "BOLTED_1COL")).upper()
        db_w = max(16.0, float(wc.get("bolt_diameter_mm", 20.0) or 20.0))
        n_cols = 2 if ("2COL" in web_mode or int(wc.get("bolt_cols", 1) or 1) >= 2) else 1
        n_rows = int(wc.get("bolt_rows", 0) or 0)
        if n_rows <= 0:
            n_rows = max(2, int(wc.get("bolt_count", 4) or 4) // n_cols)
        sw = max(2.6 * db_w, float(wc.get("bolt_spacing_mm", 65.0) or 65.0))
        le_w = max(28.0, float(wc.get("bolt_edge_mm", 35.0) or 35.0))
        if (n_rows - 1) * sw > hw_p - 2.0 * le_w and n_rows > 1:
            sw = max(2.2 * db_w, (hw_p - 2.0 * le_w) / (n_rows - 1))
        s_col = max(2.6 * db_w, min(bw_p - 2.0 * le_w, 65.0)) if n_cols == 2 else 0.0
        s_mid = face + 0.5 * bw_p + 6.0 if n_cols == 2 else face + max(le_w, bw_p - le_w)
        b.add_bolt_array(bm_obj, wp_pl, [], _pt_local(item, s_mid, 0.5 * tw_bm, 0.0), vy_up, u_in, db_w, str(wc.get("bolt_grade", "10.9") or "10.9"), n_rows, sw, n_cols, s_col, story, tid)
    return True


def _build_tree_splice_native(b: _RigidNativeBuilder, item: Dict[str, Any], col_obj: Any, bm_obj: Any) -> bool:
    """TREE_SPLICE: ورق برشی بر ستون + وصله پیچی دوبرشه بال و جان در فاصله stub."""
    fc = item.get("flange_connection") or {}
    wc = item.get("web_connection") or {}
    story, tid = item["story"], item["type_id"]
    mat_fl = _tekla_mat(fc.get("plate_steel", "ST37"))
    mat_wb = _tekla_mat(wc.get("plate_steel", "ST37"))
    face, d_bm, bf_bm, tf_bm, tw_bm = float(item["face_mm"]), float(item["d_mm"]), float(item["bf_mm"]), float(item["tf_mm"]), float(item["tw_mm"])
    l_net = float(item.get("length_net_mm", 4000.0) or 4000.0)
    u_in, vx_in, vy_up = tuple(item["u_in"]), tuple(item["vx_in"]), tuple(item["vy_up"])

    # ۱) جوش CJP دستک به ستون + ورق برشی جان بر ستون
    b.apply_weld_access_hole_cuts(bm_obj, item)
    b.add_weld(col_obj, bm_obj, max(8.0, tf_bm), shop_weld=True, is_cjp=True)
    _wah_h_tr = float(((item.get("geometry") or {}).get("weld_access_hole") or {}).get("h_mm", 25.0) or 25.0)
    h_ctab = min(d_bm - 2.0 * tf_bm - 2.0 * _wah_h_tr - 12.0, max(100.0, float(wc.get("col_shear_tab_height_mm", d_bm - 2.0 * tf_bm - 40.0) or 200.0)))
    t_ctab = max(8.0, float(wc.get("col_shear_tab_thickness_mm", 10.0) or 10.0))
    x_ct = 0.5 * tw_bm + 0.5 * t_ctab
    _apply_inclined_col_end_fitting(b, bm_obj, item, gap_mm=0.0)
    _s_ct_b = _face_s(item, -0.5 * h_ctab)
    _s_ct_t = _face_s(item, +0.5 * h_ctab)
    _s_ct_f = max(_s_ct_b, _s_ct_t) + 90.0
    ctab_pl = b.add_plate(
        f"TREE_COLTAB_{tid}", t_ctab,
        [_pt_local(item, _s_ct_b, x_ct, -0.5 * h_ctab),
         _pt_local(item, _s_ct_f, x_ct, -0.5 * h_ctab),
         _pt_local(item, _s_ct_f, x_ct, +0.5 * h_ctab),
         _pt_local(item, _s_ct_t, x_ct, +0.5 * h_ctab)],
        mat_wb, story, tid, part_class="5",
    )
    if ctab_pl is not None:
        b.add_weld(col_obj, ctab_pl, max(6.0, 0.8 * t_ctab), shop_weld=True, both_sides=True)
        b.add_weld(bm_obj, ctab_pl, max(6.0, 0.7 * t_ctab), shop_weld=True)

    # ۲) بررسی حالت تک‌وصله مرکزی روی تیرهای کوتاه (جلوگیری ۱۰۰٪ از تداخل دو وصله در وسط دهانه!)
    sp_mode = str(item.get("tree_splice_mode") or "STANDARD").upper()
    if sp_mode == "COL_WELD_ONLY":
        return True

    stub_mm = float(fc.get("stub_length_mm", 1000.0) or 1000.0)
    l_fl = max(240.0, float(fc.get("plate_total_length_mm", 520.0) or 520.0))
    if sp_mode == "SINGLE_CENTER":
        s_center = face + 0.5 * l_net
        l_fl = min(l_fl, max(260.0, l_net - 140.0))
    else:
        max_safe_c = max(face + 0.5 * l_fl + 40.0, face + 0.5 * l_net - 0.5 * l_fl - 120.0)
        s_center = min(face + stub_mm, max_safe_c)
        s_center = max(face + 0.5 * l_fl + 40.0, s_center)
    s0, s1 = s_center - 0.5 * l_fl, s_center + 0.5 * l_fl

    tp_out = max(8.0, float(fc.get("tp_top_mm", 20.0) or 20.0))
    w_out = max(80.0, float(fc.get("width_top_mm", bf_bm) or bf_bm))
    tp_in = max(6.0, float(fc.get("tp_bottom_mm", 12.0) or 12.0))
    w_in = max(30.0, float(fc.get("width_bottom_each_mm", max(35.0, 0.5 * (bf_bm - tw_bm) - 16.0)) or 45.0))
    x_in_0 = 0.5 * tw_bm + 14.0

    db_f = max(16.0, float(fc.get("bolt_diameter_mm", 22.0) or 22.0))
    n_rows_raw = max(2, int(fc.get("rows_per_side", 4) or 4))
    s_fl_chk = max(2.6 * db_f, float(fc.get("spacing_s_mm", 70.0) or 70.0))
    le_fl_chk = max(1.5 * db_f, float(fc.get("edge_le_mm", 40.0) or 40.0))
    max_fit_rows = max(2, int((0.5 * l_fl - 2.0 * le_fl_chk - 10.0) // s_fl_chk) + 1)
    n_rows_s = min(n_rows_raw, max_fit_rows, 8)
    s_fl = max(2.6 * db_f, float(fc.get("spacing_s_mm", 70.0) or 70.0))
    le_fl = max(1.5 * db_f, float(fc.get("edge_le_mm", 40.0) or 40.0))
    g_fl = min(w_out - 50.0, max(65.0, 0.55 * w_out))
    bgrade_f = str(fc.get("bolt_grade", "10.9") or "10.9")

    for fl_lbl, sgn_y in (("TOP", 1.0), ("BOT", -1.0)):
        y_out = sgn_y * (0.5 * d_bm + 0.5 * tp_out)
        y_in = sgn_y * (0.5 * d_bm - tf_bm - 0.5 * tp_in)
        p_out = b.add_plate(
            f"TREE_FLOUT_{fl_lbl}_{tid}", tp_out,
            [_pt_local(item, s0, -0.5 * w_out, y_out),
             _pt_local(item, s1, -0.5 * w_out, y_out),
             _pt_local(item, s1, +0.5 * w_out, y_out),
             _pt_local(item, s0, +0.5 * w_out, y_out)],
            mat_fl, story, tid, part_class="5",
        )
        p_in_l = b.add_plate(
            f"TREE_FLIN_{fl_lbl}L_{tid}", tp_in,
            [_pt_local(item, s0, x_in_0, y_in),
             _pt_local(item, s1, x_in_0, y_in),
             _pt_local(item, s1, x_in_0 + w_in, y_in),
             _pt_local(item, s0, x_in_0 + w_in, y_in)],
            mat_fl, story, tid, part_class="5",
        )
        p_in_r = b.add_plate(
            f"TREE_FLIN_{fl_lbl}R_{tid}", tp_in,
            [_pt_local(item, s0, -x_in_0 - w_in, y_in),
             _pt_local(item, s1, -x_in_0 - w_in, y_in),
             _pt_local(item, s1, -x_in_0, y_in),
             _pt_local(item, s0, -x_in_0, y_in)],
            mat_fl, story, tid, part_class="5",
        )
        if p_out is not None:
            others = [p for p in (p_in_l, p_in_r) if p is not None]
            for side_sgn in (-1.0, 1.0):
                s_mid_side = s_center + side_sgn * (le_fl + 8.0 + 0.5 * (n_rows_s - 1) * s_fl)
                b.add_bolt_array(bm_obj, p_out, others, _pt_local(item, s_mid_side, 0.0, sgn_y * 0.5 * d_bm), u_in, vx_in, db_f, bgrade_f, n_rows_s, s_fl, 2, g_fl, story, tid)

    # ۳) دو ورق وصله جان + پیچ‌های دوطرفه
    tp_w = max(8.0, float(wc.get("splice_plate_thickness_mm", 10.0) or 10.0))
    hw_s = min(d_bm - 2.0 * tf_bm - 2.0 * tp_in - 24.0, max(100.0, float(wc.get("splice_plate_height_mm", d_bm - 2.0 * tf_bm - 60.0) or 200.0)))
    bw_tot = max(160.0, float(wc.get("splice_plate_total_width_mm", 220.0) or 220.0))
    sw0, sw1 = s_center - 0.5 * bw_tot, s_center + 0.5 * bw_tot
    x_ws = 0.5 * tw_bm + 0.5 * tp_w
    ws_l = b.add_plate(
        f"TREE_WSP_L_{tid}", tp_w,
        [_pt_local(item, sw0, +x_ws, -0.5 * hw_s), _pt_local(item, sw1, +x_ws, -0.5 * hw_s),
         _pt_local(item, sw1, +x_ws, +0.5 * hw_s), _pt_local(item, sw0, +x_ws, +0.5 * hw_s)],
        mat_wb, story, tid, part_class="11",
    )
    ws_r = b.add_plate(
        f"TREE_WSP_R_{tid}", tp_w,
        [_pt_local(item, sw0, -x_ws, -0.5 * hw_s), _pt_local(item, sw1, -x_ws, -0.5 * hw_s),
         _pt_local(item, sw1, -x_ws, +0.5 * hw_s), _pt_local(item, sw0, -x_ws, +0.5 * hw_s)],
        mat_wb, story, tid, part_class="11",
    )
    if ws_l is not None:
        db_w = max(16.0, float(wc.get("bolt_diameter_mm", 20.0) or 20.0))
        cols_s = min(3, max(1, int(wc.get("bolt_cols_per_side", 1) or 1)))
        rows_s = min(10, max(2, int(wc.get("bolt_rows_per_side", 4) or 4)))
        sw_p = max(2.6 * db_w, float(wc.get("bolt_spacing_mm", 65.0) or 65.0))
        le_w = max(28.0, float(wc.get("bolt_edge_mm", 35.0) or 35.0))
        if (rows_s - 1) * sw_p > hw_s - 2.0 * le_w and rows_s > 1:
            sw_p = max(2.2 * db_w, (hw_s - 2.0 * le_w) / (rows_s - 1))
        bgrade_w = str(wc.get("bolt_grade", "10.9") or "10.9")
        for side_sgn in (-1.0, 1.0):
            s_mid_w = s_center + side_sgn * (le_w + 8.0 + 0.5 * (cols_s - 1) * sw_p)
            b.add_bolt_array(bm_obj, ws_l, [ws_r] if ws_r else [], _pt_local(item, s_mid_w, 0.0, 0.0), vy_up, u_in, db_w, bgrade_w, rows_s, sw_p, cols_s, sw_p if cols_s > 1 else 0.0, story, tid)

    return True


# ==============================================================================
# سازنده بومی چشمه اتصال ستون‌ها (BOX Diaphragm / H Continuity & Doubler / CRS 4-Quad)
# ==============================================================================
def _chamfered_rect_2d(w_mm: float, h_mm: float, clip_mm: float = 15.0) -> List[Tuple[float, float]]:
    hw, hh = 0.5 * w_mm, 0.5 * h_mm
    c = max(0.0, min(clip_mm, 0.25 * min(w_mm, h_mm)))
    if c < 2.0:
        return [(-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh)]
    return [
        (-hw + c, -hh), (hw - c, -hh),
        (hw, -hh + c), (hw, hh - c),
        (hw - c, hh), (-hw + c, hh),
        (-hw, hh - c), (-hw, -hh + c),
    ]


def _build_panel_zone_native(b: _RigidNativeBuilder, pz: Dict[str, Any], col_obj: Any) -> bool:
    """ساخت بومی دیافراگم‌های داخلی BOX (حتی ستون‌های مایل ۲۳.۸°!)، ورق‌های پیوستگی H/CRS و ورق‌های مضاعف جان در Tekla."""
    t_cp = float(pz.get("t_cp_mm", 0.0) or 0.0)
    t_db = float(pz.get("t_db_mm", 0.0) or 0.0)
    if t_cp < 6.0 and t_db < 4.0:
        return False

    cx, cy = float(pz["cx_mm"]), float(pz["cy_mm"])
    z_top, z_bot = float(pz["z_top_mm"]), float(pz["z_bot_mm"])
    d_c, bf_c, tw_c, tf_c = float(pz["d_c_mm"]), float(pz["bf_c_mm"]), float(pz["tw_c_mm"]), float(pz["tf_c_mm"])
    rx = tuple(pz["rx"])
    ly = tuple(pz["ly"])
    col_fam = str(pz.get("col_family", "BOX")).upper()
    mat = _tekla_mat(pz.get("material", "ST37"))
    story, jname = str(pz["story"]), str(pz["joint_name"])

    # پشتیبانی کامل از ستون مایل: انتقال دقیق مرکز (cx_z, cy_z) و ابعاد مقطع افقی در هر تراز Z!
    sx_incl = float(pz.get("col_incl_slope_x", 0.0) or 0.0)
    sy_incl = float(pz.get("col_incl_slope_y", 0.0) or 0.0)
    z_col_top = float(pz.get("col_incl_z_top_mm", z_top) or z_top)
    is_incl = math.hypot(sx_incl, sy_incl) >= 0.015

    def _pt_col(x_bf: float, y_dc: float, z_g: float) -> Vec3:
        cx_z = cx + sx_incl * (z_g - z_col_top) if is_incl else cx
        cy_z = cy + sy_incl * (z_g - z_col_top) if is_incl else cy
        return (cx_z + rx[0] * x_bf + ly[0] * y_dc, cy_z + rx[1] * x_bf + ly[1] * y_dc, z_g)

    built_any = False

    # ۱) ورق‌های پیوستگی / دیافراگم داخلی در تراز بال بالا و پایین تیر
    if t_cp >= 6.0:
        if col_fam == "BOX":
            m_rx = sx_incl * rx[0] + sy_incl * rx[1]
            m_ly = sx_incl * ly[0] + sy_incl * ly[1]
            scale_x = math.sqrt(1.0 + m_rx * m_rx) if is_incl else 1.0
            scale_y = math.sqrt(1.0 + m_ly * m_ly) if is_incl else 1.0
            clr_wall = 6.0 if is_incl else 2.0
            w_in = max(50.0, (bf_c - 2.0 * tw_c) * scale_x - clr_wall)
            h_in = max(50.0, (d_c - 2.0 * tf_c) * scale_y - clr_wall)
            pts_2d = _chamfered_rect_2d(w_in, h_in, clip_mm=15.0)
            for lbl, z_fl in (("TOP", z_top), ("BOT", z_bot)):
                pl = b.add_plate(
                    f"PZ_DIAPH_{jname}_{lbl}", t_cp,
                    [_pt_col(px, py, z_fl) for px, py in pts_2d],
                    mat, story, jname, role="PANEL_ZONE", part_class="12",
                )
                if pl is not None:
                    b.add_weld(col_obj, pl, max(6.0, 0.7 * t_cp), shop_weld=True, is_pz=True)
                    if bool(pz.get("is_cft", False)):
                        d_pour = float(pz.get("cft_pour_hole_diam_mm", 0.0) or 0.0)
                        if d_pour < 80.0:
                            d_pour = round(min(240.0, max(120.0, 0.36 * min(w_in, h_in))) / 10.0) * 10.0
                        d_vent = float(pz.get("cft_vent_hole_diam_mm", 25.0) or 25.0)
                        p_ctr = _pt_col(0.0, 0.0, z_fl)
                        b.cut_circular_hole_in_plate(pl, p_ctr[0], p_ctr[1], z_fl, d_pour, t_cp, story, f"CFT_POUR_{jname}_{lbl}")
                        vx_off = max(25.0, 0.5 * w_in - max(45.0, 1.8 * d_vent))
                        vy_off = max(25.0, 0.5 * h_in - max(45.0, 1.8 * d_vent))
                        for vi, (svx, svy) in enumerate(((1, 1), (1, -1), (-1, 1), (-1, -1)), 1):
                            pv = _pt_col(svx * vx_off, svy * vy_off, z_fl)
                            b.cut_circular_hole_in_plate(pl, pv[0], pv[1], z_fl, d_vent, t_cp, story, f"CFT_VENT_{jname}_{lbl}_{vi}")
                    built_any = True

        elif col_fam == "CRS":
            q_w = max(40.0, 0.5 * (bf_c - tw_c) - 3.0)
            q_h = max(40.0, 0.5 * (d_c - tw_c) - 3.0)
            for lbl, z_fl in (("TOP", z_top), ("BOT", z_bot)):
                for s_lbl, sx, sy in (("PP", 1, 1), ("PN", 1, -1), ("NP", -1, 1), ("NN", -1, -1)):
                    x0 = sx * (0.5 * tw_c + 1.0)
                    x1 = sx * (0.5 * tw_c + 1.0 + q_w)
                    y0 = sy * (0.5 * tw_c + 1.0)
                    y1 = sy * (0.5 * tw_c + 1.0 + q_h)
                    pl = b.add_plate(
                        f"PZ_CRS_{jname}_{lbl}_{s_lbl}", t_cp,
                        [_pt_col(x0, y0, z_fl), _pt_col(x1, y0, z_fl), _pt_col(x1, y1, z_fl), _pt_col(x0, y1, z_fl)],
                        mat, story, jname, role="PANEL_ZONE", part_class="12",
                    )
                    if pl is not None:
                        b.add_weld(col_obj, pl, max(6.0, 0.7 * t_cp), shop_weld=True, is_pz=True)
                        built_any = True

        else:
            # ستون H / IPB / HEB: ۲ جفت ورق پیوستگی پخ‌دار چپ و راست جان ستون
            w_side = max(40.0, 0.5 * (bf_c - tw_c) - 2.0)
            h_clr = max(50.0, d_c - 2.0 * tf_c - 2.0)
            pts_2d = _chamfered_rect_2d(w_side, h_clr, clip_mm=15.0)
            for lbl, z_fl in (("TOP", z_top), ("BOT", z_bot)):
                for s_lbl, sgn in (("L", 1.0), ("R", -1.0)):
                    x_ctr = sgn * (0.5 * tw_c + 0.5 * w_side + 1.0)
                    pl = b.add_plate(
                        f"PZ_CP_{jname}_{lbl}_{s_lbl}", t_cp,
                        [_pt_col(x_ctr + px, py, z_fl) for px, py in pts_2d],
                        mat, story, jname, role="PANEL_ZONE", part_class="12",
                    )
                    if pl is not None:
                        b.add_weld(col_obj, pl, max(6.0, 0.7 * t_cp), shop_weld=True, is_pz=True)
                        built_any = True

    # ۲) ورق‌های مضاعف جان چشمه اتصال (Web Doubler Plates — فقط برای ستون H)
    if t_db >= 4.0 and col_fam not in ("BOX", "CRS"):
        ext_mm = 150.0
        h_db_in = max(60.0, d_c - 2.0 * tf_c - 6.0)
        z_lo, z_hi = z_bot - ext_mm, z_top + ext_mm
        n_sides = 2 if int(pz.get("n_doublers", 2) or 2) >= 2 else 1
        sides = (("L", 1.0), ("R", -1.0)) if n_sides == 2 else (("L", 1.0),)
        for s_lbl, sgn in sides:
            x_pl = sgn * (0.5 * tw_c + 0.5 * t_db + 0.5)
            pl = b.add_plate(
                f"PZ_DB_{jname}_{s_lbl}", t_db,
                [_pt_col(x_pl, -0.5 * h_db_in, z_lo),
                 _pt_col(x_pl, +0.5 * h_db_in, z_lo),
                 _pt_col(x_pl, +0.5 * h_db_in, z_hi),
                 _pt_col(x_pl, -0.5 * h_db_in, z_hi)],
                mat, story, jname, role="PANEL_ZONE", part_class="12",
            )
            if pl is not None:
                b.add_weld(col_obj, pl, max(6.0, 0.7 * t_db), shop_weld=True, is_pz=True)
                built_any = True

    return built_any


def apply_all_rigid_and_panel_zones_native(
    rt: TeklaRuntimeHandle,
    rigid_items: List[Dict[str, Any]],
    pz_items: List[Dict[str, Any]],
    part_by_scp_id: Dict[str, Any],
    replace_existing: bool = True,
    story_filter: str = "ALL",
    progress_cb: Optional[Callable[[int, str], None]] = None,
    pct_start: int = 75,
    pct_end: int = 95,
) -> TeklaRigidAndPZStats:
    """اعمال بومی تمام اتصالات صلب (WFP/BFP/RBS/TREE_SPLICE) و چشمه‌های اتصال ستون‌ها (Panel Zone) در Tekla."""
    stats = TeklaRigidAndPZStats(rigid_requested=len(rigid_items))
    if not rigid_items and not pz_items:
        return stats

    if replace_existing:
        if progress_cb:
            progress_cb(pct_start, "پاکسازی اتصالات صلب و چشمه اتصال قبلی در Tekla...")
        stats.replaced_old = cleanup_previous_rigid_and_pz_objects(rt, story_filter=story_filter)

    bolt_resolver = _TeklaBoltCatalogResolver(rt)
    builder = _RigidNativeBuilder(rt, bolt_resolver, stats)

    tot_work = max(1, len(rigid_items) + len(pz_items))
    done = 0

    for idx, item in enumerate(rigid_items):
        if progress_cb and idx % 15 == 0:
            pct = pct_start + int((pct_end - pct_start) * done / tot_work)
            progress_cb(pct, f"ساخت بومی اتصالات صلب ({idx+1}/{len(rigid_items)} | ورق:{stats.rigid_plates}، پیچ:{stats.rigid_bolts}، برش RBS:{stats.rbs_cuts})...")
        bm_obj = part_by_scp_id.get(item.get("beam_id", ""))
        col_obj = part_by_scp_id.get(item.get("support_id", ""))
        if bm_obj is None or col_obj is None:
            done += 1
            continue

        ct = (item.get("conn_type") or "WFP").upper()
        ok = False
        if ct == "BFP":
            ok = _build_bfp_native(builder, item, col_obj, bm_obj)
        elif ct == "RBS":
            ok = _build_rbs_native(builder, item, col_obj, bm_obj)
        elif ct == "TREE_SPLICE":
            ok = _build_tree_splice_native(builder, item, col_obj, bm_obj)
        else:
            ok = _build_wfp_native(builder, item, col_obj, bm_obj)

        if ok:
            stats.rigid_built += 1
            stats.by_type[ct] = stats.by_type.get(ct, 0) + 1
        done += 1

    for idx, pz in enumerate(pz_items):
        if progress_cb and idx % 15 == 0:
            pct = pct_start + int((pct_end - pct_start) * done / tot_work)
            progress_cb(pct, f"ساخت بومی چشمه اتصال ستون‌ها ({idx+1}/{len(pz_items)} | دیافراگم/ورق:{stats.pz_plates})...")
        col_obj = part_by_scp_id.get(pz.get("col_id", ""))
        if col_obj is not None and _build_panel_zone_native(builder, pz, col_obj):
            stats.pz_joints_built += 1
        done += 1

    return stats
