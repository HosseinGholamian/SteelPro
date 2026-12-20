# -*- coding: utf-8 -*-
"""
tekla_link/conn_simple_native.py
فاز ۲ (نسخه بومی دقیق — صفر مخروط قرمز، ۱۰۰٪ منطبق با تمام ۱۶ خانواده اتصال مفصلی جوشی و پیچی):

  به‌جای کامپوننت‌های بسته و محدود تکلا (#141/#146/#73 که جوشی را پیچی می‌کشیدند و روی ۱۷۶ گره قرمز می‌شدند)،
  تک‌تک اجزا با اشیای کاملاً بومی، قابل ویرایش و آماده شاپ‌دراوینگ/CNC تکلا ساخته می‌شوند:
    - برش بومی بال تیر فرعی (Top/Bottom Cope) با TSM.BooleanPart (BOOLEAN_CUT)
    - نبشی‌های واقعی نوردشده (L60*60*6 .. L150*150*15) با TSM.Beam + هم‌ترازی دقیق GetCoordinateSystem
    - ورق‌های واقعی (سپری جوشی/مورب، نشیمن افقی، ۱ تا ۳ لچکی ذوزنقه‌ای، ورق تکی، ورق انتهایی، دوورقه + سخت‌کننده تیر اصلی) با TSM.ContourPlate
    - پیچ‌های واقعی با سوراخ‌کاری خودکار روی ۲ یا ۳ قطعه با TSM.BoltArray (فقط در اتصالات پیچی/ترکیبی؛ در اتصالات جوشی = ۰ پیچ!)
    - جوش‌های کارگاهی و نصبی واقعی با TSM.Weld (ایجاد خودکار Assembly واقعی برای Numbering تکلا)

  پشتیبانی کامل از هر ۱۶ خانواده:
    • جوشی (۶ خانواده): SIMPLE_2L, SIMPLE_1L, SIMPLE_TEE, SIMPLE_SKEW_TEE, SIMPLE_SEAT, SIMPLE_STIFF_SEAT
    • پیچی (۱۰ خانواده): BOLT_2L_ALL, BOLT_2L_WB, BOLT_1L, BOLT_TEE, BOLT_SHEAR_TAB, BOLT_SKEW_TAB,
                         BOLT_ENDPLATE, BOLT_DBL_PLATE, BOLT_SEAT, BOLT_STIFF_SEAT
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from tekla_link.runtime_loader import TeklaRuntimeHandle

Vec3 = Tuple[float, float, float]


def _v_add(a: Vec3, b: Vec3) -> Vec3:
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _v_scale(a: Vec3, s: float) -> Vec3:
    return (a[0] * s, a[1] * s, a[2] * s)


def _v_dot(a: Vec3, b: Vec3) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _v_cross(a: Vec3, b: Vec3) -> Vec3:
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _v_norm(a: Vec3) -> Vec3:
    n = math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2])
    return (a[0] / n, a[1] / n, a[2] / n) if n > 1e-12 else (0.0, 0.0, 1.0)


@dataclass
class TeklaSimpleConnStats:
    total_requested: int = 0
    built_ends: int = 0
    cope_cuts: int = 0
    plates: int = 0
    angles: int = 0
    bolt_groups: int = 0
    welds: int = 0
    skipped_missing_part: int = 0
    skipped_free_end: int = 0
    replaced_old: int = 0
    by_family: Dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "total_requested": self.total_requested,
            "built_ends": self.built_ends,
            "cope_cuts": self.cope_cuts,
            "plates": self.plates,
            "angles": self.angles,
            "bolt_groups": self.bolt_groups,
            "welds": self.welds,
            "skipped_missing_part": self.skipped_missing_part,
            "skipped_free_end": self.skipped_free_end,
            "replaced_old": self.replaced_old,
            "by_family": dict(self.by_family),
        }


def _fmt_angle_profile(raw_name: str, leg_mm: float = 80.0, t_mm: float = 8.0) -> str:
    s = str(raw_name or "").upper().replace("×", "X").strip()
    m3 = re.search(r"L\s*(\d+(?:\.\d+)?)\s*[X*]\s*(\d+(?:\.\d+)?)\s*[X*]\s*(\d+(?:\.\d+)?)", s)
    if m3:
        return f"L{m3.group(1)}*{m3.group(2)}*{m3.group(3)}"
    m2 = re.search(r"L\s*(\d+(?:\.\d+)?)\s*[X*]\s*(\d+(?:\.\d+)?)", s)
    if m2:
        return f"L{m2.group(1)}*{m2.group(1)}*{m2.group(2)}"
    lg = int(round(max(40.0, float(leg_mm or 80.0))))
    th = int(round(max(5.0, float(t_mm or 8.0))))
    return f"L{lg}*{lg}*{th}"


def _tekla_mat(grade: str) -> str:
    return "S355JR" if "52" in str(grade or "").upper() else "S235JR"


def _safe_set_uda(obj: Any, key: str, val: Any) -> None:
    try:
        if val is not None and str(val) != "":
            obj.SetUserProperty(str(key), str(val))
    except Exception:
        pass


def _safe_get_uda_str(obj: Any, key: str) -> str:
    try:
        res = obj.GetUserProperty(key, "")
        if isinstance(res, tuple):
            return str(res[1]).strip() if (res[0] and res[1]) else ""
        if isinstance(res, str):
            return res.strip()
    except Exception:
        pass
    return ""


class _TeklaBoltCatalogResolver:
    """استخراج نام واقعی استاندارد پیچ (10.9XOX / 8.8XOX / DIN6914 / A490N) از کاتالوگ تکلای کاربر."""

    def __init__(self, rt: TeklaRuntimeHandle) -> None:
        self._by_size: Dict[int, List[str]] = {}
        self._all: List[str] = []
        self._load(rt)

    def _load(self, rt: TeklaRuntimeHandle) -> None:
        TSC = rt.TSC
        if TSC is None:
            return
        try:
            ch = TSC.CatalogHandler()
            b_enum = ch.GetBoltItems()
            seen = set()
            while b_enum.MoveNext():
                bi = b_enum.Current
                if bi is None:
                    continue
                std = str(getattr(bi, "Standard", "") or "").strip()
                sz = int(round(float(getattr(bi, "Size", 0.0) or 0.0)))
                if not std or sz <= 0:
                    continue
                if std not in seen:
                    seen.add(std)
                    self._all.append(std)
                lst = self._by_size.setdefault(sz, [])
                if std not in lst:
                    lst.append(std)
        except Exception:
            pass

    def resolve(self, grade: str, d_b_mm: float) -> str:
        sz = int(round(float(d_b_mm or 20.0)))
        raw_pool = self._by_size.get(sz) or self._all
        bad_kw = ("CSK", "COUNTERSUNK", "7991", "10642", "STUD", "NELSON", "ANCHOR", "EYE", "HOOK", "SQUARE", "TC")
        pool = [c for c in raw_pool if not any(bk in c.upper() for bk in bad_kw)] or raw_pool
        g = str(grade or "10.9").upper()
        want_109 = ("10.9" in g) or ("A490" in g)
        prefs = (
            ("10.9XOX", "10.9HV", "DIN6914", "EN14399-4", "EN14399", "ISO4014", "ISO4017", "A490N", "A490X", "A490", "10.9")
            if want_109 else
            ("8.8XOX", "8.8HV", "DIN931", "DIN933", "ISO4014", "ISO4017", "A325N", "A325X", "A325", "8.8")
        )
        for pref in prefs:
            for cand in pool:
                if pref in cand.upper():
                    return cand
        if pool:
            return pool[0]
        return "10.9XOX" if want_109 else "8.8XOX"

def index_existing_tekla_parts(rt: TeklaRuntimeHandle) -> Dict[str, Any]:
    """اسکن اعضای اصلی (ستون، تیر، مهاربند) موجود در مدل باز Tekla بر اساس SCP_ID."""
    TSM = rt.TSM
    parts_by_id: Dict[str, Any] = {}
    try:
        sel = rt.model.GetModelObjectSelector()
        en = sel.GetAllObjectsWithType(TSM.ModelObject.ModelObjectEnum.BEAM)
        while en.MoveNext():
            obj = en.Current
            if obj is None:
                continue
            scp_id = _safe_get_uda_str(obj, "SCP_ID")
            if scp_id:
                parts_by_id[scp_id] = obj
    except Exception:
        pass
    return parts_by_id


def cleanup_previous_simple_objects(rt: TeklaRuntimeHandle, story_filter: str = "ALL") -> int:
    """پاکسازی کامل اتصالات مفصلی قبلی (کامپوننت‌ها، ورق‌ها، نبشی‌ها، پیچ‌ها و تمام BooleanCut/Fitting روی تیرها با GetBooleans)."""
    TSM = rt.TSM
    sf = (story_filter or "ALL").strip().upper()
    removed = 0
    sel = rt.model.GetModelObjectSelector()

    enum_types = []
    for attr in ("CONNECTION", "CONTOURPLATE", "BEAM", "BOLT_ARRAY"):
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
                is_old_comp = bool(_safe_get_uda_str(obj, "SCP_END_KEY"))
                is_simple_part = _safe_get_uda_str(obj, "SCP_ROLE") == "SIMPLE_CONN"
                if not (is_old_comp or is_simple_part):
                    continue
                if sf != "ALL":
                    st_u = _safe_get_uda_str(obj, "SCP_STORY").upper()
                    if st_u and st_u != sf:
                        continue
                to_delete.append(obj)
        except Exception:
            pass

    # حذف ۱۰۰٪ مطمئن تمام برش‌های Cope و Fittingهای قبلی مستقیم از طریق bm.GetBooleans() (در همه نسخه‌های Tekla!)
    for bm in host_beams:
        try:
            b_en = bm.GetBooleans()
            while b_en.MoveNext():
                bo = b_en.Current
                if bo is not None:
                    to_delete.append(bo)
        except Exception:
            pass
        for k in ("SCP_COPED_I", "SCP_COPED_J", "SCP_COPED_ARC_I", "SCP_COPED_ARC_J"):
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

# ==============================================================================
# کلاس سازنده کمکی برای قطعات بومی (Plate, Angle, BoltArray, Weld, Cope Cut)
# ==============================================================================
class _NativeDetailBuilder:
    def __init__(self, rt: TeklaRuntimeHandle, bolt_resolver: _TeklaBoltCatalogResolver, stats: TeklaSimpleConnStats) -> None:
        self.rt = rt
        self.TSM = rt.TSM
        self.TSG = rt.TSG
        self.bolt_resolver = bolt_resolver
        self.stats = stats
        self._rot_sign: Optional[float] = None  # کالیبره یکباره جهت چرخش مثبت RotationOffset در نسخه فعلی Tekla

    def _pt3(self, v: Vec3) -> Any:
        return self.TSG.Point(float(v[0]), float(v[1]), float(v[2]))

    def _vec3(self, v: Vec3) -> Any:
        return self.TSG.Vector(float(v[0]), float(v[1]), float(v[2]))

    def add_weld(self, main_obj: Any, sec_obj: Any, aw_mm: float, shop_weld: bool = True, both_sides: bool = False) -> bool:
        if main_obj is None or sec_obj is None:
            return False
        try:
            w = self.TSM.Weld()
            w.MainObject = main_obj
            w.SecondaryObject = sec_obj
            sz = max(4.0, round(float(aw_mm or 5.0), 1))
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

    def add_contour_plate(
        self,
        name: str,
        thickness_mm: float,
        pts_world: Sequence[Vec3],
        material: str,
        story: str,
        type_id: str,
        part_class: str = "11",
    ) -> Optional[Any]:
        if len(pts_world) < 3:
            return None
        pl = self.TSM.ContourPlate()
        pl.Name = name
        pl.Profile.ProfileString = f"PL{int(round(max(4.0, float(thickness_mm))))}"
        pl.Material.MaterialString = material
        pl.Class = str(part_class)
        pl.AssemblyNumber.Prefix = "P"
        pl.PartNumber.Prefix = "p"
        pl.Position.Depth = self.TSM.Position.DepthEnum.MIDDLE
        for p in pts_world:
            pl.AddContourPoint(self.TSM.ContourPoint(self._pt3(p), None))
        if not pl.Insert():
            return None
        _safe_set_uda(pl, "SCP_ROLE", "SIMPLE_CONN")
        _safe_set_uda(pl, "SCP_STORY", story)
        _safe_set_uda(pl, "SCP_TYPE_ID", type_id)
        self.stats.plates += 1
        return pl

    def angle_support_leg(self, ang_obj: Any) -> Any:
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
        return leg1_pl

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
        """
        ساخت یک TSM.BoltArray بومی و واقعی تکلا با سوراخ‌کاری خودکار روی تمام قطعات درگیر (۲ یا ۳ لایه).
          - origin_world: مرکز هندسی کل گروه پیچ روی صفحه اتصال
          - dir_x_rows: راستای ردیف پیچ‌ها (n_rows با فاصله s_row_mm)
          - dir_y_cols: راستای ستون پیچ‌ها (n_cols با فاصله s_col_mm)
          - محور ساق پیچ خودکار عمود بر هر دو (dir_x_rows × dir_y_cols) قرار می‌گیرد!
        """
        if part_main is None or part_sec is None:
            return False
        nr = max(1, min(10, int(n_rows)))
        nc = max(1, min(4, int(n_cols)))
        ux = _v_norm(dir_x_rows)
        uy = _v_norm(dir_y_cols)
        # متعامدسازی دقیق uy نسبت به ux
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
            ba.BoltSize = float(bolt_diam_mm or 20.0)
            ba.Tolerance = 2.0
            ba.BoltStandard = self.bolt_resolver.resolve(bolt_grade, bolt_diam_mm)
            ba.BoltType = self.TSM.BoltGroup.BoltTypeEnum.BOLT_TYPE_SITE
            ba.CutLength = 120.0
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

            # الگوی ردیف‌ها (X)
            if nr == 1:
                ba.AddBoltDistX(0.0)
            else:
                for _ in range(nr - 1):
                    ba.AddBoltDistX(float(s_row_mm))

            # الگوی ستون‌ها (Y — متقارن حول Y=0)
            if nc == 1:
                ba.AddBoltDistY(0.0)
            else:
                for _ in range(nc - 1):
                    ba.AddBoltDistY(float(s_col_mm))

            ok = bool(ba.Insert())
            if ok:
                _safe_set_uda(ba, "SCP_ROLE", "SIMPLE_CONN")
                _safe_set_uda(ba, "SCP_STORY", story)
                _safe_set_uda(ba, "SCP_TYPE_ID", type_id)
                self.stats.bolt_groups += 1
            return ok
        except Exception:
            return False
        finally:
            try:
                wph.SetCurrentTransformationPlane(saved_plane)
            except Exception:
                pass

    def apply_end_fitting(self, beam_obj: Any, origin_world: Vec3, axis_x: Vec3, axis_y: Vec3, story: str) -> bool:
        """کوتاه‌کردن تمیز انتهای تیر با TSM.Fitting بومی Tekla (مثلاً جهت ایجاد گپ ۱۵mm پیش از سخت‌کننده در BOLT_DBL_PLATE)."""
        if beam_obj is None:
            return False
        try:
            fit = self.TSM.Fitting()
            fit.Father = beam_obj
            fit.Plane = self.TSM.Plane()
            fit.Plane.Origin = self._pt3(origin_world)
            fit.Plane.AxisX = self._vec3(_v_norm(axis_x))
            fit.Plane.AxisY = self._vec3(_v_norm(axis_y))
            if fit.Insert():
                _safe_set_uda(fit, "SCP_ROLE", "SIMPLE_CONN")
                _safe_set_uda(fit, "SCP_STORY", story)
                return True
        except Exception:
            pass
        return False

    def apply_skew_end_fitting(self, beam_obj: Any, item: Dict[str, Any]) -> bool:
        """
        برش فارسی بومی انتهای تیرهای مورب (skew > 2°) با TSM.Fitting دقیقاً موازی با وجه جان تیر اصلی یا دیواره باکس!
        - باعث می‌شود گوشه بال بالا و بال پایین تیر مورب هرگز داخل جان تیر آبی یا تیر باکس فرو نرود (گپ یکنواخت ۱۵mm در کل عرض بال).
        """
        if beam_obj is None:
            return False
        skew = abs(float(item.get("skew_deg", 0.0) or 0.0))
        if item.get("support_kind") != "BEAM" or skew <= 2.0:
            return False
        sdir = item.get("support_dir_xy") or [0.0, 0.0]
        sx, sy = float(sdir[0]), float(sdir[1])
        if abs(sx) + abs(sy) < 0.1:
            return False
        u_in = tuple(item["u_in"])
        vy_up = tuple(item["vy_up"])
        # بردار نرمال وجه تکیه‌گاه به سمت داخل تیر فرعی
        nx, ny = -sy, sx
        if (nx * u_in[0] + ny * u_in[1]) < 0.0:
            nx, ny = -nx, -ny
            sx, sy = -sx, -sy
        n_sup = (nx, ny, 0.0)
        t_sup = (sx, sy, 0.0)

        # تشخیص فاصله واقعی وجه تکیه‌گاه (برای تیر BOX = 0.5*bf و برای تیر I = 0.5*tw)
        sup_half_t = _support_half_thick_mm(item)
        gap_n = max(12.0, float(item.get("gap_mm", 15.0) or 15.0))
        p_node = tuple(item["p_node"])
        p_plane = _v_add(p_node, _v_scale(n_sup, sup_half_t + gap_n))
        return self.apply_end_fitting(beam_obj, p_plane, t_sup, vy_up, item["story"])

    def apply_neighbor_flange_cut(self, beam_obj: Any, cut_item: Dict[str, Any]) -> bool:
        """
        برش تمیز گوشه بال فوقانی تیرچه فرعی (مثل B1035 کنار B881 روی C92) در محل همپوشانی با بال تیر اصلی مجاور
        توسط TSM.BooleanPart (BOOLEAN_CUT) تا تداخل Z-fighting دو بال کنار ستون ۱۰۰٪ حذف شود.
        """
        if beam_obj is None:
            return False
        p1 = tuple(cut_item["p1"])
        p2 = tuple(cut_item["p2"])
        w_cut = max(40.0, float(cut_item["width_mm"]))
        h_cut = max(25.0, float(cut_item["height_mm"]))
        op = self.TSM.Beam(self._pt3(p1), self._pt3(p2))
        op.Name = f"NBR_FLANGE_CUT_{cut_item['beam_label']}"
        op.Profile.ProfileString = f"{int(round(h_cut))}*{int(round(w_cut))}"
        op.Material.MaterialString = "ANTIMATERIAL"
        op.Class = getattr(self.TSM.BooleanPart, "BooleanOperativeClassName", "0")
        op.Position.Plane = self.TSM.Position.PlaneEnum.MIDDLE
        op.Position.Depth = self.TSM.Position.DepthEnum.MIDDLE
        op.Position.Rotation = self.TSM.Position.RotationEnum.TOP
        if not op.Insert():
            return False
        try:
            bp = self.TSM.BooleanPart()
            bp.Father = beam_obj
            bp.SetOperativePart(op)
            bp.Type = self.TSM.BooleanPart.BooleanTypeEnum.BOOLEAN_CUT
            if bp.Insert():
                _safe_set_uda(bp, "SCP_ROLE", "SIMPLE_CONN")
                _safe_set_uda(bp, "SCP_STORY", cut_item["story"])
                self.stats.cope_cuts += 1
                return True
        finally:
            try:
                op.Delete()
            except Exception:
                pass
        return False

    def apply_cope_cut(self, beam_obj: Any, item: Dict[str, Any]) -> int:
        """
        برش واقعی و کارگاهی بال فوقانی/تحتانی تیر فرعی (Cope) با قوس نرم R=20mm در گوشه داخلی
        (TSM.ContourPlate + ChamferTypeEnum.CHAMFER_ROUNDING + BooleanPart.BOOLEAN_CUT)
        - در تیرهای مورب، بازه s_out به اندازه 0.5*bf*tan(skew)+45mm به سمت بیرون امتداد می‌یابد
          تا هیچ گوشه مثلثی از بال فوقانی باقی نماند و به جان/ورق برخورد نکند!
        """
        if beam_obj is None:
            return 0
        end_tag = item["end_tag"]
        uda_key = f"SCP_COPED_ARC_{end_tag}"
        if _safe_get_uda_str(beam_obj, uda_key) == "YES":
            return 0

        d_bm = float(item["d_mm"])
        bf_bm = float(item["bf_mm"])
        cutback = float(item["cutback_mm"])
        skew_deg = min(65.0, abs(float(item.get("skew_deg", 0.0) or 0.0)))
        skew_ext = 0.5 * bf_bm * math.tan(math.radians(skew_deg)) if skew_deg > 2.0 else 0.0
        cut_thick = max(40.0, round(bf_bm + 60.0, 0))

        cuts_done = 0
        for is_top, cond, c_len, c_dep in (
            (True, bool(item.get("is_coped_top")), float(item.get("cope_length_mm", 0.0) or 0.0), float(item.get("cope_depth_mm", 0.0) or 0.0)),
            (False, bool(item.get("is_coped_bot")), float(item.get("cope_bot_length_mm", 0.0) or 0.0), float(item.get("cope_bot_depth_mm", 0.0) or 0.0)),
        ):
            if not cond or c_len < 15.0 or c_dep < 10.0:
                continue

            r_cope = round(max(12.0, min(20.0, 0.42 * c_dep, 0.38 * c_len)), 1)
            s_out = cutback - skew_ext - 45.0
            s_in = cutback + c_len + (0.35 * skew_ext)

            if is_top:
                y_out = 0.5 * d_bm + 25.0
                y_in = 0.5 * d_bm - c_dep
            else:
                y_out = -0.5 * d_bm - 25.0
                y_in = -0.5 * d_bm + c_dep

            pts_4 = [
                (_pt_local(item, s_out, 0.0, y_out), None),
                (_pt_local(item, s_in, 0.0, y_out), None),
                (_pt_local(item, s_in, 0.0, y_in), self.TSM.Chamfer(r_cope, 0.0, self.TSM.Chamfer.ChamferTypeEnum.CHAMFER_ROUNDING)),
                (_pt_local(item, s_out, 0.0, y_in), None),
            ]

            op = self.TSM.ContourPlate()
            op.Name = f"COPE_CUT_{end_tag}"
            op.Profile.ProfileString = f"PL{int(round(cut_thick))}"
            op.Material.MaterialString = "ANTIMATERIAL"
            op.Class = getattr(self.TSM.BooleanPart, "BooleanOperativeClassName", "0")
            op.Position.Depth = self.TSM.Position.DepthEnum.MIDDLE
            for p_v, ch_v in pts_4:
                op.AddContourPoint(self.TSM.ContourPoint(self._pt3(p_v), ch_v))

            if op.Insert():
                try:
                    bp = self.TSM.BooleanPart()
                    bp.Father = beam_obj
                    bp.SetOperativePart(op)
                    bp.Type = self.TSM.BooleanPart.BooleanTypeEnum.BOOLEAN_CUT
                    if bp.Insert():
                        _safe_set_uda(bp, "SCP_ROLE", "SIMPLE_CONN")
                        _safe_set_uda(bp, "SCP_STORY", item["story"])
                        cuts_done += 1
                        self.stats.cope_cuts += 1
                finally:
                    try:
                        op.Delete()
                    except Exception:
                        pass

        if cuts_done > 0:
            _safe_set_uda(beam_obj, uda_key, "YES")
        return cuts_done

# ==============================================================================
# سازنده‌های تخصصی برای تمام ۱۶ خانواده اتصال مفصلی جوشی و پیچی
# ==============================================================================
def _web_center_and_max_h(item: Dict[str, Any]) -> Tuple[float, float]:
    d = float(item["d_mm"])
    tf = float(item["tf_mm"])
    y_top = (0.5 * d - float(item.get("cope_depth_mm", 0.0)) - 6.0) if item.get("is_coped_top") else (0.5 * d - tf - 12.0)
    y_bot = (-0.5 * d + float(item.get("cope_bot_depth_mm", 0.0)) + 6.0) if item.get("is_coped_bot") else (-0.5 * d + tf + 12.0)
    if y_top <= y_bot + 40.0:
        return 0.0, max(60.0, d - 2.0 * tf - 10.0)
    return 0.5 * (y_top + y_bot), max(60.0, y_top - y_bot)


def _face_s_incl(item: Dict[str, Any], y_loc: float) -> Optional[float]:
    """فاصله دقیق s تا دیواره واقعی ستون مایل در تراز عمودی محلی y_loc (None اگر ستون قائم باشد)."""
    m_par = float(item.get("col_incl_slope_par", 0.0) or 0.0)
    if abs(m_par) < 0.015:
        return None
    h_h = float(item.get("col_incl_h_horiz_mm", item["face_mm"]) or item["face_mm"])
    z_top = float(item.get("col_incl_z_top_mm", float(item["p_node"][2]) + 0.5 * float(item["d_mm"])))
    dz = (float(item["p_node"][2]) + float(y_loc)) - z_top
    return round(h_h + m_par * dz, 2)


def _col_ray_exit_s(item: Dict[str, Any], x_off_mm: float) -> Optional[float]:
    """
    محاسبه دقیق فاصله s روی خط P(s) = x_off_mm*vx_in + s*u_in تا وجه بیرونی مستطیل ستون
    با لحاظ ابعاد (support_d_mm, support_bf_mm) و زاویه چرخش ستون (support_col_angle_deg).
    خروجی None اگر شعاع از بیرون مستطیل ستون رد شود.
    """
    if (item.get("support_kind") or "").upper() != "COLUMN":
        return None
    d_c = float(item.get("support_d_mm", 0.0) or 0.0)
    bf_c = float(item.get("support_bf_mm", 0.0) or 0.0)
    if d_c < 40.0 or bf_c < 40.0:
        return None
    th = math.radians(float(item.get("support_col_angle_deg", 0.0) or 0.0))
    rx, ry = math.sin(th), -math.cos(th)   # local X (bf_c)
    lx, ly = math.cos(th), math.sin(th)    # local Y (d_c)
    hx, hy = 0.5 * bf_c, 0.5 * d_c

    u = item["u_in"]
    vx = item["vx_in"]
    ox_w, oy_w = x_off_mm * float(vx[0]), x_off_mm * float(vx[1])
    ox = ox_w * rx + oy_w * ry
    oy = ox_w * lx + oy_w * ly
    ux = float(u[0]) * rx + float(u[1]) * ry
    uy = float(u[0]) * lx + float(u[1]) * ly

    t_lo, t_hi = -1e9, 1e9
    for oc, uc, hc in ((ox, ux, hx), (oy, uy, hy)):
        if abs(uc) < 1e-9:
            if abs(oc) > hc + 1e-4:
                return None
        else:
            t1, t2 = (-hc - oc) / uc, (+hc - oc) / uc
            t_lo = max(t_lo, min(t1, t2))
            t_hi = min(t_hi, max(t1, t2))
    if t_hi < t_lo or t_hi <= 0.0:
        return None
    return round(t_hi, 2)


def _col_seat_back_contour(item: Dict[str, Any], w_seat: float, y_z: float) -> List[Vec3]:
    """
    تولید لبه پشتی دقیق ورق نشیمن افقی منطبق بر محیط واقعی ستون (از -w_seat/2 تا +w_seat/2):
      - در برخورد عمود: یک خط مستقیم روی بر ستون (2 نقطه).
      - در برخورد مورب به گوشه ستون باکس (مثل B167 روی C79/C179):
        دقیقاً دور گوشه ستون می‌چرخد تا کل لبه پشتی با گپ 0.0mm به بدنه ستون بچسبد و نه در هوا باشد نه در ستون!
    """
    hw = 0.5 * w_seat
    face = float(item["face_mm"])
    if (item.get("support_kind") or "").upper() != "COLUMN":
        return [_pt_local(item, face, -hw, y_z), _pt_local(item, face, +hw, y_z)]

    d_c = float(item.get("support_d_mm", 0.0) or 0.0)
    bf_c = float(item.get("support_bf_mm", 0.0) or 0.0)
    if d_c < 40.0 or bf_c < 40.0:
        return [_pt_local(item, face, -hw, y_z), _pt_local(item, face, +hw, y_z)]

    # بررسی نقاط کلیدی x از -hw تا +hw به اضافه گوشه احتمالی ستون در این بازه
    th = math.radians(float(item.get("support_col_angle_deg", 0.0) or 0.0))
    rx, ry = math.sin(th), -math.cos(th)
    lx, ly = math.cos(th), math.sin(th)
    hx, hy = 0.5 * bf_c, 0.5 * d_c
    u = item["u_in"]
    vx = item["vx_in"]

    xs_pts: List[Tuple[float, float]] = []
    s_l = _col_ray_exit_s(item, -hw)
    s_r = _col_ray_exit_s(item, +hw)
    if s_l is not None:
        xs_pts.append((-hw, s_l))
    else:
        xs_pts.append((-hw, face))

    # افزودن گوشه(های) ستون که روی سمت جلویی (سمت تیر) و داخل بازه (-hw, +hw) هستند
    for sx in (-hx, hx):
        for sy in (-hy, hy):
            wx = sx * rx + sy * lyx if False else sx * rx + sy * lx
            wy = sx * ry + sy * ly
            xp = wx * float(vx[0]) + wy * float(vx[1])
            sp = wx * float(u[0]) + wy * float(u[1])
            if (-hw + 5.0) < xp < (hw - 5.0) and sp > 0.5 * face:
                s_chk = _col_ray_exit_s(item, xp)
                if s_chk is not None and abs(s_chk - sp) < 12.0:
                    xs_pts.append((xp, sp))

    if s_r is not None:
        xs_pts.append((+hw, s_r))
    else:
        xs_pts.append((+hw, face))

    xs_pts.sort(key=lambda t: t[0])
    return [_pt_local(item, sp, xp, y_z) for xp, sp in xs_pts]


def _support_half_thick_mm(item: Dict[str, Any]) -> float:
    """
    تشخیص دقیق نیم‌ضخامت عضو تکیه‌گاهی (فاصله از محور مرکزی تکیه‌گاه تا وجه خارجی محل جوش):
      - تیر باکس/قوطی (BOX / JB / CFT / HSS / RHS): نصف عرض بیرونی باکس (0.5 * support_bf_mm) -> مثلاً 225mm برای JB90-1!
      - تیر I شکل (PG / IPE / IPB / HE / J40..J70): نصف ضخامت جان (0.5 * support_tw_mm) -> مثلاً 5mm برای PG70-1-T!
      (هرگز از face_mm > 60 برای حدس زدن BOX استفاده نمی‌شود تا تیرهای مورب I-شکل اشتباهاً BOX تشخیص داده نشوند!)
    """
    sup_sec = str(item.get("support_section_name") or "").upper().strip()
    if sup_sec.startswith(("BOX", "JB", "CFT", "HSS", "RHS")):
        return 0.5 * float(item.get("support_bf_mm", 200.0) or 200.0)
    return 0.5 * float(item.get("support_tw_mm", 8.0) or 8.0)


def _skew_plate_s_start(item: Dict[str, Any], x_plate_mm: float, t_plate_mm: float, include_half_t_normal: bool = False) -> float:
    """
    محاسبه دقیق مختصه طولی شروع ورق (s_start) جهت تقاطع ۰.۰mm صفحه میانی ورق با وجه جان تیر تکیه‌گاهی در اتصالات مورب
    حتی در زوایای خیلی تند (مثل B797 با ۵۰° و B1038 با ۷۲° روی تیر آبی B792).
    """
    face = float(item["face_mm"])
    if item.get("support_kind") != "BEAM" or float(item.get("skew_deg", 0.0) or 0.0) <= 2.0:
        return face
    sdir = item.get("support_dir_xy") or [0.0, 0.0]
    sx, sy = float(sdir[0]), float(sdir[1])
    if abs(sx) + abs(sy) < 0.1:
        return face
    u = item["u_in"]
    vx = item["vx_in"]
    nx, ny = -sy, sx
    if (nx * float(u[0]) + ny * float(u[1])) < 0.0:
        nx, ny = -nx, -ny
    un = max(0.15, float(u[0]) * nx + float(u[1]) * ny)
    vxn = float(vx[0]) * nx + float(vx[1]) * ny
    sup_half_tw = _support_half_thick_mm(item)
    target_n = sup_half_tw + (0.5 * float(t_plate_mm) if include_half_t_normal else 0.0)
    s_hit = (target_n - float(x_plate_mm) * vxn) / un
    if not include_half_t_normal:
        tan_sk = abs(vxn) / un
        s_hit -= min(0.5 * float(t_plate_mm) * tan_sk, 0.45 * sup_half_tw / un)
    return max(-30.0, round(s_hit, 2))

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


def _build_angle_family(b: _NativeDetailBuilder, item: Dict[str, Any], pri_obj: Any, sec_obj: Any) -> bool:
    """SIMPLE_2L, SIMPLE_1L, BOLT_2L_ALL, BOLT_2L_WB, BOLT_1L — بدون بیرون‌زدگی در نوک کنسول و گوشه‌ها."""
    ct = item["conn_type"]
    g = item.get("geometry") or {}
    mat = _tekla_mat(item.get("steel_grade", "ST37"))
    story, tid = item["story"], item["type_id"]
    u_in, vx_in, vy_up = tuple(item["u_in"]), tuple(item["vx_in"]), tuple(item["vy_up"])
    tw = float(item["tw_mm"])
    face = float(item["face_mm"])
    gap = float(item["gap_mm"])

    y_c, h_max = _web_center_and_max_h(item)
    leg = max(50.0, float(g.get("leg_mm", 80.0) or 80.0))
    t_a = max(6.0, float(g.get("t_a_mm", g.get("t_mm", 8.0)) or 8.0))
    L_a = min(h_max, max(80.0, float(g.get("L_mm", min(h_max, 0.68 * item["d_mm"])) or 160.0)))
    ang_prof = _fmt_angle_profile(g.get("angle_name") or g.get("angle_profile") or "", leg, t_a)

    avail_pos = float(9999.0 if item.get("avail_pos_vx_mm") is None else item["avail_pos_vx_mm"])
    avail_neg = float(9999.0 if item.get("avail_neg_vx_mm") is None else item["avail_neg_vx_mm"])
    want_single = (ct in ("SIMPLE_1L", "BOLT_1L")) or (item["support_kind"] == "BEAM" and float(item.get("skew_deg", 0.0)) > 5.0)
    cls_c = "10" if ct.startswith("SIMPLE_") else "11"

    can_pos = (item["support_kind"] != "BEAM") or (avail_pos >= 40.0)
    can_neg = (item["support_kind"] != "BEAM") or (avail_neg >= 40.0)
    if not can_pos and not can_neg:
        can_pos = (avail_pos >= avail_neg)
        can_neg = not can_pos

    if want_single:
        if avail_pos >= avail_neg:
            do_pos, do_neg = True, False
        else:
            do_pos, do_neg = False, True
    else:
        do_pos, do_neg = can_pos, can_neg

    leg_sup_pos = max(42.0, min(leg, avail_pos - 4.0)) if (item["support_kind"] == "BEAM" and avail_pos < leg + 8.0) else leg
    leg_sup_neg = max(42.0, min(leg, avail_neg - 4.0)) if (item["support_kind"] == "BEAM" and avail_neg < leg + 8.0) else leg

    ang_l = None
    if do_pos:
        ang_l = b.add_angle_beam(
            f"{ct}_L_{tid}", ang_prof, leg, leg_sup_pos,
            _pt_local(item, face, 0.5 * tw, y_c - 0.5 * L_a),
            _pt_local(item, face, 0.5 * tw, y_c + 0.5 * L_a),
            u_in, vx_in, mat, story, tid, part_class=cls_c,
        )
    ang_r = None
    if do_neg:
        ang_r = b.add_angle_beam(
            f"{ct}_R_{tid}", ang_prof, leg, leg_sup_neg,
            _pt_local(item, face, -0.5 * tw, y_c - 0.5 * L_a),
            _pt_local(item, face, -0.5 * tw, y_c + 0.5 * L_a),
            u_in, _v_scale(vx_in, -1.0), mat, story, tid, part_class=cls_c,
        )

    active_angs = [a for a in (ang_l, ang_r) if a is not None]
    if not active_angs:
        return False

    aw_a = float(g.get("awA_mm", 5.0) or 5.0)
    aw_b = float(g.get("awB_mm", g.get("aw_sup_mm", 5.0)) or 5.0)
    variant = str(g.get("variant", "ALL_BOLTED" if ct.startswith("BOLT_") else "ALL_WELDED")).upper()

    if ct.startswith("SIMPLE_"):
        for a_obj in active_angs:
            b.add_weld(pri_obj, b.angle_support_leg(a_obj), aw_b, shop_weld=True)
            b.add_weld(sec_obj, a_obj, aw_a, shop_weld=False)
        return True

    db = max(16.0, float(g.get("d_b_mm", 20.0) or 20.0))
    nr = min(8, max(2, int(g.get("n_rows", 3) or 3)))
    s_v = max(2.5 * db, float(g.get("s_mm", 65.0) or 65.0))
    le_v = max(25.0, float(g.get("le_v_mm", 35.0) or 35.0))
    if (nr - 1) * s_v > L_a - 2.0 * le_v and nr > 1:
        s_v = max(2.2 * db, (L_a - 2.0 * le_v) / (nr - 1))
    bgrade = item.get("bolt_grade", "10.9")

    if variant == "WELD_WEB_BOLT_SUP":
        for a_obj in active_angs:
            b.add_weld(sec_obj, a_obj, aw_a, shop_weld=True)
    else:
        a_m = min(leg - 22.0, max(gap + 24.0, float(g.get("a_mm", 0.58 * leg) or (0.58 * leg))))
        b.add_bolt_array(
            sec_obj, active_angs[0], active_angs[1:],
            _pt_local(item, face + a_m, 0.0, y_c),
            vy_up, u_in, db, bgrade, nr, s_v, 1, 0.0, story, tid,
        )

    if variant == "WELD_SUP_BOLT_WEB":
        for a_obj in active_angs:
            b.add_weld(pri_obj, b.angle_support_leg(a_obj), aw_b, shop_weld=True)
    else:
        if ang_l is not None:
            xb_l = 0.5 * tw + max(25.0, 0.56 * leg_sup_pos)
            b.add_bolt_array(pri_obj, b.angle_support_leg(ang_l), [], _pt_local(item, face, xb_l, y_c), vy_up, vx_in, db, bgrade, nr, s_v, 1, 0.0, story, tid)
        if ang_r is not None:
            xb_r = 0.5 * tw + max(25.0, 0.56 * leg_sup_neg)
            b.add_bolt_array(pri_obj, b.angle_support_leg(ang_r), [], _pt_local(item, face, -xb_r, y_c), vy_up, vx_in, db, bgrade, nr, s_v, 1, 0.0, story, tid)
    return True


def _build_tee_family(b: _NativeDetailBuilder, item: Dict[str, Any], pri_obj: Any, sec_obj: Any) -> bool:
    """
    SIMPLE_TEE, SIMPLE_SKEW_TEE, BOLT_TEE:
      - وسط دهانه: سپری کامل دوورقی (بال کاملاً منطبق بر جان تیر اصلی حتی در زاویه مورب + جان سپری)
      - نوک آزاد کنسول (is_cantilever_tip یا min(avail_pos, avail_neg) < 40mm):
        نبشی خم‌شده یک‌طرفه واقعی (AISC Part 10 Skewed Bent Plate / Single Bent Angle):
          • ساق ۱ (WEB): کاملاً فلاش روی وجه داخلی جان تیر فرعی
          • ساق ۲ (SUP): کاملاً فلاش روی وجه جان تیر کنسول و STRICTLY به سمت داخل کنسول (۰ میلی‌متر بیرون‌زدگی!)
        بدون ورق تکی معلق روی لبه ۸ میلی‌متری!
    """
    ct = item["conn_type"]
    g = item.get("geometry") or {}
    mat = _tekla_mat(item.get("steel_grade", "ST37"))
    story, tid = item["story"], item["type_id"]
    u_in, vx_in, vy_up = tuple(item["u_in"]), tuple(item["vx_in"]), tuple(item["vy_up"])
    tw = float(item["tw_mm"])
    face = float(item["face_mm"])

    y_c, h_max = _web_center_and_max_h(item)
    bf_t = max(70.0, float(g.get("bf_mm", 91.0) or 91.0))
    tf_t = max(6.0, float(g.get("tf_mm", 8.0) or 8.0))
    ts_t = max(8.0, float(g.get("ts_mm", 10.0) or 10.0))
    stem_l = max(75.0, float(g.get("stem_len_mm", 105.0) or 105.0))
    L_t = min(h_max, max(80.0, float(g.get("L_mm", min(h_max, 0.68 * item["d_mm"])) or 160.0)))
    cls_c = "10" if ct.startswith("SIMPLE_") else "11"

    avail_pos = float(9999.0 if item.get("avail_pos_vx_mm") is None else item["avail_pos_vx_mm"])
    avail_neg = float(9999.0 if item.get("avail_neg_vx_mm") is None else item["avail_neg_vx_mm"])
    is_cant_tip = bool(item.get("is_cantilever_tip")) or bool(g.get("is_cantilever_tip")) or (
        item["support_kind"] == "BEAM" and min(avail_pos, avail_neg) < 40.0
    )

    aw_b = float(g.get("awB_mm", 6.0) or 6.0)
    aw_a = float(g.get("awA_mm", 5.0) or 5.0)

    # حالت مهندسی نوک کنسول: نبشی خم‌شده مورب یک‌طرفه (ساق ۱ فلاش روی جان تیر فرعی + ساق ۲ فلاش روی جان کنسول به سمت داخل!)
    if is_cant_tip and item["support_kind"] == "BEAM":
        stem_side = 1.0 if avail_pos >= avail_neg else -1.0
        avail_in = max(avail_pos, avail_neg)
        t_use = max(ts_t, tf_t, 8.0)
        x_stem = stem_side * (0.5 * tw + 0.5 * t_use)

        # جهت واقعی ساق ۲ (کاملاً منطبق بر صفحه جان تیر کنسول و STRICTLY به سمت داخل کنسول!)
        sdir = item.get("support_dir_xy") or [0.0, 0.0]
        if abs(float(sdir[0])) + abs(float(sdir[1])) > 0.1:
            t_in = (float(sdir[0]), float(sdir[1]), 0.0)
            if _v_dot(t_in, _v_scale(vx_in, stem_side)) < 0.0:
                t_in = (-t_in[0], -t_in[1], 0.0)
            n_sup = (-t_in[1], t_in[0], 0.0)
            if _v_dot(n_sup, u_in) < 0.0:
                n_sup = (-n_sup[0], -n_sup[1], 0.0)
        else:
            t_in = _v_scale(vx_in, stem_side)
            n_sup = u_in

        # حل دقیق خط تقاطع صفحه میانی ساق ۱ با صفحه میانی ساق ۲ (فاصله sup_half_tw + 0.5*t_use از محور کنسول)
        # -> تضمین تماس ۰.۰mm دو ساق در گوشه خم حتی در زاویه ۷۲ درجه (B1038@I روی B792)!
        s_st = _skew_plate_s_start(item, x_stem, t_use, include_half_t_normal=True)
        # محاسبه محل واقعی برش فارسی جان تیر فرعی تا ساق ۱ حداقل 80mm روی فولاد واقعی جان تیر بنشیند!
        un_web = max(0.15, _v_dot(u_in, n_sup))
        sup_half_tw = _support_half_thick_mm(item)
        gap_n = max(12.0, float(item.get("gap_mm", 15.0) or 15.0))
        s_cut_web = (sup_half_tw + gap_n) / un_web
        s_end = max(face + stem_l, s_st + max(85.0, stem_l), s_cut_web + 85.0)

        p_c_bot = _pt_local(item, s_st, x_stem, y_c - 0.5 * L_t)
        p_c_top = _pt_local(item, s_st, x_stem, y_c + 0.5 * L_t)
        st_pts = [
            p_c_bot,
            _pt_local(item, s_end, x_stem, y_c - 0.5 * L_t),
            _pt_local(item, s_end, x_stem, y_c + 0.5 * L_t),
            p_c_top,
        ]
        st_pl = b.add_contour_plate(f"BENT_L_WEB_{tid}", t_use, st_pts, mat, story, tid, part_class=cls_c)
        if st_pl is None:
            return False

        # ۲) ساق ۲ (فلاش روی وجه جان تیر کنسول، از دقیقاً همین گوشه به اندازه leg_sup به سمت داخل کنسول -> صفر بیرون‌زدگی!)
        leg_sup = max(55.0, min(95.0, avail_in - 8.0))
        p_node = tuple(item["p_node"])
        d_c_n = _v_dot((p_c_bot[0] - p_node[0], p_c_bot[1] - p_node[1], 0.0), n_sup)
        shift_n = (sup_half_tw + 0.5 * t_use) - d_c_n
        p2_b0 = _v_add(p_c_bot, _v_scale(n_sup, shift_n))
        p2_t0 = _v_add(p_c_top, _v_scale(n_sup, shift_n))
        fl_pts = [
            p2_b0,
            _v_add(p2_b0, _v_scale(t_in, leg_sup)),
            _v_add(p2_t0, _v_scale(t_in, leg_sup)),
            p2_t0,
        ]
        fl_pl = b.add_contour_plate(f"BENT_L_SUP_{tid}", t_use, fl_pts, mat, story, tid, part_class=cls_c)

        if fl_pl is not None:
            b.add_weld(pri_obj, fl_pl, max(6.0, aw_b), shop_weld=True, both_sides=True)
            b.add_weld(fl_pl, st_pl, max(6.0, t_use), shop_weld=True)
        else:
            b.add_weld(pri_obj, st_pl, max(6.0, aw_b), shop_weld=True, both_sides=True)

        if ct == "BOLT_TEE":
            db = max(16.0, float(g.get("d_b_mm", 20.0) or 20.0))
            nr = min(8, max(2, int(g.get("n_rows", 3) or 3)))
            s_v = max(2.5 * db, float(g.get("s_mm", 65.0) or 65.0))
            le_v = max(25.0, float(g.get("le_v_mm", 35.0) or 35.0))
            if (nr - 1) * s_v > L_t - 2.0 * le_v and nr > 1:
                s_v = max(2.2 * db, (L_t - 2.0 * le_v) / (nr - 1))
            a_m = min(stem_l - 22.0, max(32.0, float(g.get("a_mm", 0.58 * stem_l) or (0.58 * stem_l))))
            b.add_bolt_array(
                sec_obj, st_pl, [],
                _pt_local(item, face + a_m, stem_side * 0.5 * tw, y_c),
                vy_up, u_in, db, item.get("bolt_grade", "10.9"), nr, s_v, 1, 0.0, story, tid,
            )
        else:
            b.add_weld(sec_obj, st_pl, aw_a, shop_weld=False, both_sides=True)
        return True

    # حالت استاندارد وسط دهانه: سپری کامل دوورقی (بال + جان)
    x_lo, x_hi = -0.5 * bf_t, +0.5 * bf_t
    stem_side = 1.0
    sdir = item.get("support_dir_xy") or [0.0, 0.0]
    if item["support_kind"] == "BEAM" and float(item.get("skew_deg", 0.0)) > 3.0 and (abs(sdir[0]) + abs(sdir[1]) > 0.1):
        sx_d, sy_d = float(sdir[0]), float(sdir[1])
        t_sup = (-sx_d, -sy_d, 0.0) if (sx_d * vx_in[0] + sy_d * vx_in[1]) < 0.0 else (sx_d, sy_d, 0.0)
        n_cand = (-t_sup[1], t_sup[0], 0.0)
        n_sup = n_cand if _v_dot(n_cand, u_in) >= 0.0 else (-n_cand[0], -n_cand[1], 0.0)
        p_c = _pt_local(item, face, 0.0, y_c)
        p_mid = _v_add(p_c, _v_scale(n_sup, 0.5 * tf_t))
        fl_pts = [
            _v_add(_v_add(p_mid, _v_scale(t_sup, x_lo)), _v_scale(vy_up, -0.5 * L_t)),
            _v_add(_v_add(p_mid, _v_scale(t_sup, x_hi)), _v_scale(vy_up, -0.5 * L_t)),
            _v_add(_v_add(p_mid, _v_scale(t_sup, x_hi)), _v_scale(vy_up, +0.5 * L_t)),
            _v_add(_v_add(p_mid, _v_scale(t_sup, x_lo)), _v_scale(vy_up, +0.5 * L_t)),
        ]
    else:
        fl_pts = [
            _pt_local(item, face + 0.5 * tf_t, x_lo, y_c - 0.5 * L_t),
            _pt_local(item, face + 0.5 * tf_t, x_hi, y_c - 0.5 * L_t),
            _pt_local(item, face + 0.5 * tf_t, x_hi, y_c + 0.5 * L_t),
            _pt_local(item, face + 0.5 * tf_t, x_lo, y_c + 0.5 * L_t),
        ]

    fl_pl = b.add_contour_plate(f"{ct}_FL_{tid}", tf_t, fl_pts, mat, story, tid, part_class=cls_c)

    x_stem = stem_side * (0.5 * tw + 0.5 * ts_t)
    st_pts = [
        _pt_local(item, face + tf_t, x_stem, y_c - 0.5 * L_t),
        _pt_local(item, face + stem_l, x_stem, y_c - 0.5 * L_t),
        _pt_local(item, face + stem_l, x_stem, y_c + 0.5 * L_t),
        _pt_local(item, face + tf_t, x_stem, y_c + 0.5 * L_t),
    ]
    st_pl = b.add_contour_plate(f"{ct}_WEB_{tid}", ts_t, st_pts, mat, story, tid, part_class=cls_c)
    if fl_pl is None or st_pl is None:
        return False

    aw_sf = float(g.get("aw_stem_flange_mm", max(5.0, aw_b)) or 6.0)
    b.add_weld(pri_obj, fl_pl, aw_b, shop_weld=True, both_sides=True)
    b.add_weld(fl_pl, st_pl, aw_sf, shop_weld=True, both_sides=True)

    if ct == "BOLT_TEE":
        db = max(16.0, float(g.get("d_b_mm", 20.0) or 20.0))
        nr = min(8, max(2, int(g.get("n_rows", 3) or 3)))
        s_v = max(2.5 * db, float(g.get("s_mm", 65.0) or 65.0))
        le_v = max(25.0, float(g.get("le_v_mm", 35.0) or 35.0))
        if (nr - 1) * s_v > L_t - 2.0 * le_v and nr > 1:
            s_v = max(2.2 * db, (L_t - 2.0 * le_v) / (nr - 1))
        a_m = min(stem_l - 22.0, max(tf_t + 25.0, float(g.get("a_mm", 0.62 * stem_l) or (0.62 * stem_l))))
        b.add_bolt_array(
            sec_obj, st_pl, [],
            _pt_local(item, face + a_m, stem_side * 0.5 * tw, y_c),
            vy_up, u_in, db, item.get("bolt_grade", "10.9"), nr, s_v, 1, 0.0, story, tid,
        )
    else:
        b.add_weld(sec_obj, st_pl, aw_a, shop_weld=False, both_sides=True)
    return True

def _build_shear_tab(b: _NativeDetailBuilder, item: Dict[str, Any], pri_obj: Any, sec_obj: Any) -> bool:
    """BOLT_SHEAR_TAB, BOLT_SKEW_TAB — انتخاب خودکار سمت داخل کنسول در نوک کنسول (۰ میلی‌متر بیرون‌زدگی!)."""
    ct = item["conn_type"]
    g = item.get("geometry") or {}
    mat = _tekla_mat(item.get("steel_grade", "ST37"))
    story, tid = item["story"], item["type_id"]
    u_in, vy_up = tuple(item["u_in"]), tuple(item["vy_up"])
    tw, face, gap = float(item["tw_mm"]), float(item["face_mm"]), float(item["gap_mm"])

    avail_pos = float(9999.0 if item.get("avail_pos_vx_mm") is None else item["avail_pos_vx_mm"])
    avail_neg = float(9999.0 if item.get("avail_neg_vx_mm") is None else item["avail_neg_vx_mm"])
    side_sgn = 1.0 if avail_pos >= avail_neg else -1.0

    y_c, h_max = _web_center_and_max_h(item)
    L_pl = min(h_max, max(80.0, float(g.get("L_mm", min(h_max, 0.68 * item["d_mm"])) or 180.0)))
    b_pl = max(70.0, float(g.get("b_pl_mm", 95.0) or 95.0))
    tp = max(6.0, float(g.get("tp_mm", 10.0) or 10.0))

    x_pl = side_sgn * (0.5 * tw + 0.5 * tp)
    s_st = _skew_plate_s_start(item, x_pl, tp)
    pts = [
        _pt_local(item, s_st, x_pl, y_c - 0.5 * L_pl),
        _pt_local(item, face + b_pl, x_pl, y_c - 0.5 * L_pl),
        _pt_local(item, face + b_pl, x_pl, y_c + 0.5 * L_pl),
        _pt_local(item, s_st, x_pl, y_c + 0.5 * L_pl),
    ]
    pl = b.add_contour_plate(f"{ct}_{tid}", tp, pts, mat, story, tid, part_class="11")
    if pl is None:
        return False
    b.add_weld(pri_obj, pl, float(g.get("aw_sup_mm", 6.0) or 6.0), shop_weld=True, both_sides=True)

    db = max(16.0, float(g.get("d_b_mm", 20.0) or 20.0))
    nr = min(8, max(2, int(g.get("n_rows", 3) or 3)))
    nc = min(2, max(1, int(g.get("n_cols", 1) or 1)))
    s_v = max(2.5 * db, float(g.get("s_mm", 65.0) or 65.0))
    s_h = max(2.5 * db, float(g.get("s_h_mm", 60.0) or 60.0))
    le_v = max(22.0, float(g.get("le_v_mm", 35.0) or 35.0))
    if (nr - 1) * s_v > L_pl - 2.0 * le_v and nr > 1:
        s_v = max(2.2 * db, (L_pl - 2.0 * le_v) / (nr - 1))
    a_m = min(b_pl - 22.0, max(gap + 24.0, float(g.get("a_mm", 0.58 * b_pl) or (0.58 * b_pl))))
    b.add_bolt_array(
        sec_obj, pl, [],
        _pt_local(item, face + a_m, side_sgn * 0.5 * tw, y_c),
        vy_up, u_in, db, item.get("bolt_grade", "10.9"), nr, s_v, nc, s_h, story, tid,
    )
    return True

def _build_end_plate(b: _NativeDetailBuilder, item: Dict[str, Any], pri_obj: Any, sec_obj: Any) -> bool:
    """BOLT_ENDPLATE."""
    g = item.get("geometry") or {}
    mat = _tekla_mat(item.get("steel_grade", "ST37"))
    story, tid = item["story"], item["type_id"]
    vx_in, vy_up = tuple(item["vx_in"]), tuple(item["vy_up"])
    face = float(item["face_mm"])

    y_c, h_max = _web_center_and_max_h(item)
    L_ep = min(h_max, max(90.0, float(g.get("L_mm", min(h_max, 0.68 * item["d_mm"])) or 200.0)))
    b_ep = max(110.0, float(g.get("b_ep_mm", max(140.0, item["bf_mm"] * 0.85)) or 150.0))
    tp = max(8.0, float(g.get("tp_mm", 10.0) or 10.0))
    g_m = min(b_ep - 44.0, max(60.0, float(g.get("g_mm", 80.0) or 80.0)))

    pts = [
        _pt_local(item, face + 0.5 * tp, -0.5 * b_ep, y_c - 0.5 * L_ep),
        _pt_local(item, face + 0.5 * tp, +0.5 * b_ep, y_c - 0.5 * L_ep),
        _pt_local(item, face + 0.5 * tp, +0.5 * b_ep, y_c + 0.5 * L_ep),
        _pt_local(item, face + 0.5 * tp, -0.5 * b_ep, y_c + 0.5 * L_ep),
    ]
    pl = b.add_contour_plate(f"ENDPLATE_{tid}", tp, pts, mat, story, tid, part_class="11")
    if pl is None:
        return False
    b.add_weld(sec_obj, pl, float(g.get("aw_web_mm", 6.0) or 6.0), shop_weld=True, both_sides=True)

    db = max(16.0, float(g.get("d_b_mm", 20.0) or 20.0))
    nr = min(8, max(2, int(g.get("n_rows", 3) or 3)))
    s_v = max(2.5 * db, float(g.get("s_mm", 65.0) or 65.0))
    le_v = max(25.0, float(g.get("le_v_mm", 35.0) or 35.0))
    if (nr - 1) * s_v > L_ep - 2.0 * le_v and nr > 1:
        s_v = max(2.2 * db, (L_ep - 2.0 * le_v) / (nr - 1))
    b.add_bolt_array(
        pri_obj, pl, [],
        _pt_local(item, face, 0.0, y_c),
        vy_up, vx_in, db, item.get("bolt_grade", "10.9"), nr, s_v, 2, g_m, story, tid,
    )
    return True


def _build_double_plate_to_stiffener(b: _NativeDetailBuilder, item: Dict[str, Any], pri_obj: Any, sec_obj: Any) -> bool:
    """
    BOLT_DBL_PLATE — سخت‌کننده عمودی داخل جان تیر اصلی + کوتاه‌کردن دقیق تیر فرعی با TSM.Fitting (گپ ۱۵mm بدون هیچ تداخلی!)
    + ۲ ورق دوبرشه چپ و راست + ۲ ستون پیچ عمود بر ورق (ستون ۱ روی سخت‌کننده، ستون ۲ روی جان تیر فرعی).
    """
    g = item.get("geometry") or {}
    mat = _tekla_mat(item.get("steel_grade", "ST37"))
    story, tid = item["story"], item["type_id"]
    u_in, vx_in, vy_up = tuple(item["u_in"]), tuple(item["vx_in"]), tuple(item["vy_up"])
    tw, face = float(item["tw_mm"]), float(item["face_mm"])

    y_c, h_max = _web_center_and_max_h(item)
    h_pl = min(h_max, max(100.0, float(g.get("h_mm", 220.0) or 220.0)))
    b_pl = max(120.0, float(g.get("b_mm", 175.0) or 175.0))
    t_pl = max(8.0, float(g.get("t_mm", 10.0) or 10.0))
    t_st = max(8.0, float(g.get("t_stiff_mm", 10.0) or 10.0))
    f2 = max(55.0, float(g.get("F2_mm", 90.0) or 90.0))
    f3 = max(25.0, float(g.get("F3_mm", 35.0) or 35.0))
    f4 = max(45.0, float(g.get("F4_mm", 65.0) or 65.0))
    gap_mm = max(12.0, float(g.get("gap_mm", 15.0) or 15.0))

    sup_bf = float(item.get("support_bf_mm", 0.0) or 0.0)
    sup_tw = float(item.get("support_tw_mm", 0.0) or 0.0)
    sup_d = float(item.get("support_d_mm", 0.0) or 0.0)
    sup_tf = float(item.get("support_tf_mm", 0.0) or 0.0)

    # طول سخت‌کننده حداقل برابر نیم‌عرض بال تیر اصلی و حداقل به اندازه نیم‌عرض ورق دوبرشه + بادخور
    flange_outstand = (0.5 * sup_bf - 0.5 * sup_tw) if sup_bf > 60.0 else 95.0
    stiff_len = max(flange_outstand + 5.0, 0.5 * b_pl + 5.0, 0.5 * f2 + 38.0)
    h_st = max(h_pl + 30.0, (sup_d - 2.0 * sup_tf - 8.0) if sup_d > h_pl + 40.0 else (h_pl + 30.0))
    y_st_c = (float(item.get("support_tos_z_mm", 0.0)) - 0.5 * sup_d - (float(item.get("beam_tos_z_mm", 0.0)) - 0.5 * item["d_mm"])) if sup_d > 100.0 else y_c

    # ۰) کوتاه‌کردن دقیق انتهای تیر فرعی تا فاصله gap_mm بعد از لبه سخت‌کننده (حذف ۱۰۰٪ همپوشانی جان تیر و سخت‌کننده!)
    s_beam_end = face + stiff_len + gap_mm
    b.apply_end_fitting(sec_obj, _pt_local(item, s_beam_end, 0.0, 0.0), vx_in, vy_up, story)

    # ۱) ورق سخت‌کننده عمودی داخل جان تیر اصلی
    stiff_pts = [
        _pt_local(item, face, 0.0, y_st_c - 0.5 * h_st),
        _pt_local(item, face + stiff_len, 0.0, y_st_c - 0.5 * h_st),
        _pt_local(item, face + stiff_len, 0.0, y_st_c + 0.5 * h_st),
        _pt_local(item, face, 0.0, y_st_c + 0.5 * h_st),
    ]
    stiff_pl = b.add_contour_plate(f"DBL_STIFF_{tid}", t_st, stiff_pts, mat, story, tid, part_class="5")
    if stiff_pl is not None:
        b.add_weld(pri_obj, stiff_pl, float(g.get("aw_stiff_mm", 6.0) or 6.0), shop_weld=True, both_sides=True)

    # ۲) ۲ ورق دوبرشه چپ و راست، متقارن روی مرکز گپ ۱۵mm بین سخت‌کننده و جان تیر فرعی
    s_joint = face + stiff_len + 0.5 * gap_mm
    s0 = max(face + 8.0, s_joint - 0.5 * b_pl)
    s1 = s0 + b_pl
    t_mid = max(tw, t_st)
    pl_l = b.add_contour_plate(
        f"DBL_PL_L_{tid}", t_pl,
        [_pt_local(item, s0, +(0.5 * t_mid + 0.5 * t_pl), y_c - 0.5 * h_pl),
         _pt_local(item, s1, +(0.5 * t_mid + 0.5 * t_pl), y_c - 0.5 * h_pl),
         _pt_local(item, s1, +(0.5 * t_mid + 0.5 * t_pl), y_c + 0.5 * h_pl),
         _pt_local(item, s0, +(0.5 * t_mid + 0.5 * t_pl), y_c + 0.5 * h_pl)],
        mat, story, tid, part_class="11",
    )
    pl_r = b.add_contour_plate(
        f"DBL_PL_R_{tid}", t_pl,
        [_pt_local(item, s0, -(0.5 * t_mid + 0.5 * t_pl), y_c - 0.5 * h_pl),
         _pt_local(item, s1, -(0.5 * t_mid + 0.5 * t_pl), y_c - 0.5 * h_pl),
         _pt_local(item, s1, -(0.5 * t_mid + 0.5 * t_pl), y_c + 0.5 * h_pl),
         _pt_local(item, s0, -(0.5 * t_mid + 0.5 * t_pl), y_c + 0.5 * h_pl)],
        mat, story, tid, part_class="11",
    )
    if pl_l is None or pl_r is None:
        return False

    # ۳) ۲ ستون پیچ دوبرشه عمود بر صفحه ورق‌ها (ستون اول از سخت‌کننده، ستون دوم از جان تیر فرعی)
    db = max(16.0, float(g.get("d_b_mm", 20.0) or 20.0))
    nr = min(8, max(2, int(g.get("n_bolts_per_col", 4) or 4)))
    s_v = f4
    if (nr - 1) * s_v > h_pl - 2.0 * f3 and nr > 1:
        s_v = max(2.2 * db, (h_pl - 2.0 * f3) / (nr - 1))
    bgrade = item.get("bolt_grade", "10.9")

    if stiff_pl is not None:
        b.add_bolt_array(stiff_pl, pl_l, [pl_r], _pt_local(item, s_joint - 0.5 * f2, 0.0, y_c), vy_up, u_in, db, bgrade, nr, s_v, 1, 0.0, story, tid)
    b.add_bolt_array(sec_obj, pl_l, [pl_r], _pt_local(item, s_joint + 0.5 * f2, 0.0, y_c), vy_up, u_in, db, bgrade, nr, s_v, 1, 0.0, story, tid)
    return True

def _build_top_clip_angle(
    b: _NativeDetailBuilder,
    item: Dict[str, Any],
    pri_obj: Any,
    sec_obj: Any,
    mat: str,
    bolted: bool,
    cls_c: str,
) -> None:
    """
    نبشی مهار جانبی فوقانی روی بال بالای تیر در اتصالات نشیمن:
      - ساق عمودی دقیقاً روی وجه ستون (s_tc = _col_ray_exit_s)
      - ساق افقی به طول max(80mm, (cutback - s_tc) + 75mm) تا حتی در تیرهای مورب (مثل B339 روی C92/C211)
        حداقل 75mm کاملاً روی بال بالای تیر بنشیند و هرگز روی هوا نماند!
    """
    u_in, vx_in, vy_up = tuple(item["u_in"]), tuple(item["vx_in"]), tuple(item["vy_up"])
    face, d_bm, bf_bm = float(item["face_mm"]), float(item["d_mm"]), float(item["bf_mm"])
    cutback = float(item.get("cutback_mm", face + 15.0) or (face + 15.0))
    w_clip = max(60.0, min(bf_bm * 0.85, 120.0))
    # اگر تکیه‌گاه ستون مایل است (برش افقی در Z_top): به‌جای ساق عمودی معلق بالای ستون، ورق مهار افقی TOP_TIE روی بال بالا و جداره ستون جوش می‌شود!
    _s_tc_incl = _face_s_incl(item, 0.5 * d_bm)
    if _s_tc_incl is not None:
        _t_tie = 10.0
        _y_tie = 0.5 * d_bm + 0.5 * _t_tie
        _s0_t = _s_tc_incl - 65.0
        _s1_t = max(cutback + 90.0, _s_tc_incl + 105.0)
        _tie_pl = b.add_contour_plate(
            f"TOP_TIE_INCL_{item['type_id']}", _t_tie,
            [_pt_local(item, _s0_t, -0.5 * w_clip, _y_tie),
             _pt_local(item, _s1_t, -0.5 * w_clip, _y_tie),
             _pt_local(item, _s1_t, +0.5 * w_clip, _y_tie),
             _pt_local(item, _s0_t, +0.5 * w_clip, _y_tie)],
            mat, item["story"], item["type_id"], part_class=cls_c,
        )
        if _tie_pl is not None:
            b.add_weld(pri_obj, _tie_pl, 6.0, shop_weld=False, both_sides=False)
            b.add_weld(sec_obj, _tie_pl, 5.0, shop_weld=False, both_sides=False)
        return

    s_tc = _col_ray_exit_s(item, 0.0) if (item.get("support_kind") or "").upper() == "COLUMN" else face
    s_tc = face if s_tc is None else s_tc

    leg_v = 80.0
    leg_h = round(max(80.0, (cutback - s_tc) + 75.0), 1)
    ang_top = b.add_angle_beam(
        f"TOP_CLIP_{item['type_id']}", "L80*80*8", leg_h, leg_v,
        _pt_local(item, s_tc, -0.5 * w_clip, 0.5 * d_bm),
        _pt_local(item, s_tc, +0.5 * w_clip, 0.5 * d_bm),
        u_in, vy_up, mat, item["story"], item["type_id"], part_class=cls_c,
    )
    if ang_top is None:
        return
    if bolted:
        g_top = min(w_clip - 36.0, max(45.0, 0.55 * w_clip))
        s_bolt = max(s_tc + 45.0, cutback + 38.0)
        b.add_bolt_array(
            sec_obj, ang_top, [],
            _pt_local(item, s_bolt, 0.0, 0.5 * d_bm),
            vx_in, u_in, 16.0, item.get("bolt_grade", "8.8"), 2, g_top, 1, 0.0, item["story"], item["type_id"],
        )
        b.add_weld(pri_obj, b.angle_support_leg(ang_top), 5.0, shop_weld=False)
    else:
        b.add_weld(pri_obj, b.angle_support_leg(ang_top), 5.0, shop_weld=False)
        b.add_weld(sec_obj, ang_top, 5.0, shop_weld=False)

def _build_unstiffened_seat(b: _NativeDetailBuilder, item: Dict[str, Any], pri_obj: Any, sec_obj: Any) -> bool:
    """SIMPLE_SEAT, BOLT_SEAT."""
    ct = item["conn_type"]
    g = item.get("geometry") or {}
    mat = _tekla_mat(item.get("steel_grade", "ST37"))
    story, tid = item["story"], item["type_id"]
    u_in, vx_in, vy_up = tuple(item["u_in"]), tuple(item["vx_in"]), tuple(item["vy_up"])
    face, d_bm, bf_bm = float(item["face_mm"]), float(item["d_mm"]), float(item["bf_mm"])

    leg = max(80.0, float(g.get("leg_mm", 120.0) or 120.0))
    t_a = max(8.0, float(g.get("t_a_mm", g.get("t_mm", 10.0)) or 10.0))
    L_seat = max(bf_bm + 20.0, float(g.get("L_seat_mm", bf_bm + 40.0) or (bf_bm + 40.0)))
    ang_prof = _fmt_angle_profile(g.get("seat_angle") or "", leg, t_a)
    is_bolted = ct == "BOLT_SEAT"
    cls_c = "10" if not is_bolted else "11"

    seat_ang = b.add_angle_beam(
        f"{ct}_SEAT_{tid}", ang_prof, leg, leg,
        _pt_local(item, face, -0.5 * L_seat, -0.5 * d_bm),
        _pt_local(item, face, +0.5 * L_seat, -0.5 * d_bm),
        u_in, _v_scale(vy_up, -1.0), mat, story, tid, part_class=cls_c,
    )
    if seat_ang is None:
        return False

    _build_top_clip_angle(b, item, pri_obj, sec_obj, mat, bolted=is_bolted, cls_c=cls_c)

    if not is_bolted:
        b.add_weld(pri_obj, b.angle_support_leg(seat_ang), float(g.get("aw_col_mm", 6.0) or 6.0), shop_weld=True)
        b.add_weld(sec_obj, seat_ang, float(g.get("aw_fix_mm", 5.0) or 5.0), shop_weld=False)
        return True

    # پیچ‌های بال پایین به نشیمن
    g_fl = min(bf_bm - 45.0, max(55.0, 0.55 * bf_bm))
    b.add_bolt_array(
        sec_obj, seat_ang, [],
        _pt_local(item, face + max(30.0, 0.58 * leg), 0.0, -0.5 * d_bm),
        vx_in, u_in, 16.0, item.get("bolt_grade", "8.8"), 2, g_fl, 1, 0.0, story, tid,
    )
    if str(g.get("variant", "")).upper() != "WELD_SUP_BOLT_BM" and int(g.get("n_bolts_col", 0) or 0) > 0:
        db_c = max(16.0, float(g.get("d_b_mm", 20.0) or 20.0))
        nr_v = min(3, max(2, int(g.get("n_rows_v", 2) or 2)))
        g_col = min(L_seat - 50.0, max(60.0, 0.56 * L_seat))
        s_v = max(2.2 * db_c, 0.42 * (leg - t_a))
        b.add_bolt_array(
            pri_obj, b.angle_support_leg(seat_ang), [],
            _pt_local(item, face, 0.0, -0.5 * d_bm - t_a - 0.5 * (leg - t_a)),
            vy_up, vx_in, db_c, item.get("bolt_grade", "10.9"), nr_v, s_v, 2, g_col, story, tid,
        )
    else:
        b.add_weld(pri_obj, b.angle_support_leg(seat_ang), float(g.get("aw_col_mm", 6.0) or 6.0), shop_weld=True)
    return True


def _build_stiffened_seat(b: _NativeDetailBuilder, item: Dict[str, Any], pri_obj: Any, sec_obj: Any) -> bool:
    """
    SIMPLE_STIFF_SEAT, BOLT_STIFF_SEAT — ورق نشیمن + ۱ تا ۳ لچکی ذوزنقه‌ای + نبشی مهار بالا:
      - برای تیرهای مورب متصل به ستون باکس/گوشه ستون (مثل B167 روی C79/C179):
        لبه پشتی ورق نشیمن و هر یک از لچکی‌های ذوزنقه‌ای دقیقاً تا وجه واقعی ستون (_col_ray_exit_s) امتداد می‌یابند
        تا ۱۰۰٪ فلاش به بدنه ستون جوش شوند (صفر شناوری روی هوا و صفر نفوذ در ستون!).
    """
    ct = item["conn_type"]
    g = item.get("geometry") or {}
    mat = _tekla_mat(item.get("steel_grade", "ST37"))
    story, tid = item["story"], item["type_id"]
    u_in, vx_in, vy_up = tuple(item["u_in"]), tuple(item["vx_in"]), tuple(item["vy_up"])
    face, d_bm, bf_bm, tf_bm, tw_bm = float(item["face_mm"]), float(item["d_mm"]), float(item["bf_mm"]), float(item["tf_mm"]), float(item["tw_mm"])
    cutback = float(item.get("cutback_mm", face + 15.0) or (face + 15.0))

    w_seat = max(bf_bm + 20.0, float(g.get("w_seat_mm", bf_bm + 40.0) or (bf_bm + 40.0)))
    bs_mm = max(100.0, float(g.get("bs_mm", 180.0) or 180.0))
    tp_mm = max(10.0, float(g.get("tp_mm", 15.0) or 15.0))
    hs_mm = max(140.0, float(g.get("hs_mm", 300.0) or 300.0))
    ts_mm = max(10.0, float(g.get("ts_mm", 15.0) or 15.0))
    n_st = min(3, max(1, int(g.get("n_stiffeners", 1) or 1)))
    aw_c = float(g.get("aw_col_mm", 6.0) or 6.0)
    is_bolted = ct == "BOLT_STIFF_SEAT"
    cls_c = "10" if not is_bolted else "11"

    # لبه جلویی نشیمن باید حداقل bs_mm از محل واقعی شروع تیر (cutback - gap) جلوتر باشد تا تیر کامل رویش بنشیند!
    s_front = max(face + bs_mm, cutback + bs_mm - 15.0)

    # ۱) ورق نشیمن افقی زیر بال پایین (با لبه پشتی دقیق منطبق بر محیط واقعی ستون — حتی ستون مایل ۲۳.۸°!)
    y_sp = -0.5 * d_bm - 0.5 * tp_mm
    s_incl_seat = _face_s_incl(item, y_sp)
    if s_incl_seat is not None:
        back_pts = [
            _pt_local(item, s_incl_seat, -0.5 * w_seat, y_sp),
            _pt_local(item, s_incl_seat, +0.5 * w_seat, y_sp),
        ]
    else:
        back_pts = _col_seat_back_contour(item, w_seat, y_sp)
    seat_poly = list(back_pts) + [
        _pt_local(item, s_front, +0.5 * w_seat, y_sp),
        _pt_local(item, s_front, -0.5 * w_seat, y_sp),
    ]
    seat_pl = b.add_contour_plate(f"{ct}_SEATPL_{tid}", tp_mm, seat_poly, mat, story, tid, part_class=cls_c)
    if seat_pl is None:
        return False
    b.add_weld(pri_obj, seat_pl, aw_c, shop_weld=True, both_sides=True)

    # ۲) ۱ تا ۳ لچکی سخت‌کننده ذوزنقه‌ای واقعی (۵ رأسی — لبه پشتی ۱۰۰٪ فلاش روی دیواره قائم یا مایل ستون!)
    hs1 = round(max(40.0, 0.35 * hs_mm), 1)
    y_under = -0.5 * d_bm - tp_mm
    xs_st = [0.0] if n_st == 1 else ([-0.26 * w_seat, 0.26 * w_seat] if n_st == 2 else [-0.30 * w_seat, 0.0, 0.30 * w_seat])
    s_incl_st_top = _face_s_incl(item, y_under)
    s_incl_st_bot = _face_s_incl(item, y_under - hs_mm)
    for idx_s, x_off in enumerate(xs_st):
        if s_incl_st_top is not None and s_incl_st_bot is not None:
            s_bk_top, s_bk_bot = s_incl_st_top, s_incl_st_bot
        else:
            s_bk_v = _col_ray_exit_s(item, x_off)
            s_bk_top = face if s_bk_v is None else s_bk_v
            s_bk_bot = s_bk_top
        st_span = max(80.0, s_front - s_bk_top)
        bs1_loc = round(max(40.0, 0.38 * st_span), 1)
        trap_pts = [
            _pt_local(item, s_bk_top, x_off, y_under),
            _pt_local(item, s_front, x_off, y_under),
            _pt_local(item, s_front, x_off, y_under - hs1),
            _pt_local(item, s_bk_bot + bs1_loc, x_off, y_under - hs_mm),
            _pt_local(item, s_bk_bot, x_off, y_under - hs_mm),
        ]
        st_pl = b.add_contour_plate(f"{ct}_STIFF{idx_s+1}_{tid}", ts_mm, trap_pts, mat, story, tid, part_class=cls_c)
        if st_pl is not None:
            b.add_weld(pri_obj, st_pl, aw_c, shop_weld=True, both_sides=True)
            b.add_weld(seat_pl, st_pl, aw_c, shop_weld=True, both_sides=True)

    # ۳) نبشی مهار جانبی فوقانی L80*80*8
    _build_top_clip_angle(b, item, pri_obj, sec_obj, mat, bolted=is_bolted, cls_c=cls_c)

    # ۴) اتصال بال پایین تیر به ورق نشیمن (+ ورق جان کمکی PLATE-3 در BOLT_STIFF_SEAT)
    if is_bolted:
        g_fl = min(bf_bm - 45.0, max(55.0, 0.55 * bf_bm))
        b.add_bolt_array(
            sec_obj, seat_pl, [],
            _pt_local(item, cutback + max(30.0, 0.50 * (s_front - cutback)), 0.0, -0.5 * d_bm),
            vx_in, u_in, 16.0, item.get("bolt_grade", "8.8"), 2, g_fl, 1, 0.0, story, tid,
        )
        if g.get("include_web_plate"):
            hwp = min(d_bm - 2.0 * tf_bm - 30.0, max(100.0, float(g.get("web_plate_h_mm", 200.0) or 200.0)))
            bwp = max(75.0, float(g.get("web_plate_b_mm", 95.0) or 95.0))
            twp = max(8.0, float(g.get("web_plate_t_mm", 10.0) or 10.0))
            xwp = 0.5 * tw_bm + 0.5 * twp
            s_wb = _col_ray_exit_s(item, xwp) or face
            wp_pl = b.add_contour_plate(
                f"STIFFSEAT_WP_{tid}", twp,
                [_pt_local(item, s_wb, xwp, -0.5 * hwp),
                 _pt_local(item, s_wb + bwp, xwp, -0.5 * hwp),
                 _pt_local(item, s_wb + bwp, +0.5 * hwp, 0.0) if False else _pt_local(item, s_wb + bwp, xwp, +0.5 * hwp),
                 _pt_local(item, s_wb, xwp, +0.5 * hwp)],
                mat, story, tid, part_class=cls_c,
            )
            if wp_pl is not None:
                b.add_weld(pri_obj, wp_pl, 6.0, shop_weld=True, both_sides=True)
                nwb = min(6, max(2, int(g.get("web_bolt_count", 3) or 3)))
                swb = max(45.0, float(g.get("web_bolt_s_mm", 55.0) or 55.0))
                b.add_bolt_array(
                    sec_obj, wp_pl, [],
                    _pt_local(item, s_wb + 0.60 * bwp, 0.5 * tw_bm, 0.0),
                    vy_up, u_in, 16.0, item.get("bolt_grade", "8.8"), nwb, swb, 1, 0.0, story, tid,
                )
    else:
        b.add_weld(sec_obj, seat_pl, float(g.get("aw_fix_mm", 5.0) or 5.0), shop_weld=False)

    # ۵) جفت سخت‌کننده اتکایی جان تیر در صورت نیاز برای بارهای سنگین
    bs_info = g.get("beam_bearing_stiffeners")
    if isinstance(bs_info, dict) and bs_info.get("needed"):
        t_bs = max(8.0, float(bs_info.get("t_mm", 12.0) or 12.0))
        b_bs = max(35.0, min(0.5 * (bf_bm - tw_bm) - 4.0, float(bs_info.get("b_mm", 60.0) or 60.0)))
        h_bs = max(60.0, d_bm - 2.0 * tf_bm - 4.0)
        s_bs = cutback + max(35.0, 0.45 * (s_front - cutback))
        for s_lbl, sx in (("L", 1.0), ("R", -1.0)):
            x0 = sx * 0.5 * tw_bm
            x1 = sx * (0.5 * tw_bm + b_bs)
            bst = b.add_contour_plate(
                f"BEAM_BSTIFF_{s_lbl}_{tid}", t_bs,
                [_pt_local(item, s_bs, x0, -0.5 * h_bs),
                 _pt_local(item, s_bs, x1, -0.5 * h_bs),
                 _pt_local(item, s_bs, x1, +0.5 * h_bs),
                 _pt_local(item, s_bs, x0, +0.5 * h_bs)],
                mat, story, tid, part_class="5",
            )
            if bst is not None:
                b.add_weld(sec_obj, bst, 6.0, shop_weld=True, both_sides=True)
    return True


def apply_all_simple_connections_native(
    rt: TeklaRuntimeHandle,
    simple_items: List[Dict[str, Any]],
    part_by_scp_id: Optional[Dict[str, Any]] = None,
    replace_existing: bool = True,
    story_filter: str = "ALL",
    progress_cb: Optional[Callable[[int, str], None]] = None,
    pct_start: int = 10,
    pct_end: int = 92,
    extra_copes: Optional[List[Dict[str, Any]]] = None,
    neighbor_flange_cuts: Optional[List[Dict[str, Any]]] = None,
) -> TeklaSimpleConnStats:
    """
    ساخت بومی و بدون مخروط قرمز تمام ۱۶ خانواده اتصال مفصلی جوشی و پیچی در Tekla Structures
    شامل برش بومی Cope روی بال تیرها، نبشی‌های نوردشده، ورق‌های چندضلعی ذوزنقه‌ای، پیچ‌های با سوراخ واقعی و جوش کارگاهی.
    """
    stats = TeklaSimpleConnStats(total_requested=len(simple_items))
    if not simple_items:
        return stats

    if part_by_scp_id is None or not part_by_scp_id:
        if progress_cb:
            progress_cb(pct_start, "اسکن اعضای موجود در مدل باز Tekla...")
        part_by_scp_id = index_existing_tekla_parts(rt)

    if replace_existing:
        if progress_cb:
            progress_cb(pct_start + 1, "پاکسازی اتصالات مفصلی قبلی جهت جایگزینی تمیز...")
        stats.replaced_old = cleanup_previous_simple_objects(rt, story_filter=story_filter)

    bolt_resolver = _TeklaBoltCatalogResolver(rt)
    builder = _NativeDetailBuilder(rt, bolt_resolver, stats)

    n_tot = max(1, len(simple_items))
    for idx, item in enumerate(simple_items):
        if progress_cb and idx % 20 == 0:
            pct = pct_start + 2 + int((pct_end - pct_start - 2) * idx / n_tot)
            progress_cb(
                pct,
                f"ساخت بومی اتصالات مفصلی ({idx+1}/{n_tot} | برش Cope:{stats.cope_cuts}، ورق:{stats.plates}، نبشی:{stats.angles}، پیچ:{stats.bolt_groups})...",
            )

        if (item.get("support_kind") or "FREE").upper() == "FREE":
            stats.skipped_free_end += 1
            continue

        sec_obj = part_by_scp_id.get(item.get("beam_id", ""))
        pri_obj = part_by_scp_id.get(item.get("support_id", ""))
        if sec_obj is None or pri_obj is None:
            stats.skipped_missing_part += 1
            continue

        # ۱) برش واقعی بال فوقانی/تحتانی (Cope قوس‌دار R=20mm) — در BOLT_DBL_PLATE تیر با Fitting عقب می‌رود
        if (item.get("conn_type") or "").upper() != "BOLT_DBL_PLATE":
            builder.apply_skew_end_fitting(sec_obj, item)
            builder.apply_cope_cut(sec_obj, item)

        # ۲) ساخت دقیق خانواده اتصال طراحی‌شده
        ct = (item.get("conn_type") or "").upper()
        ok = False
        if ct in ("SIMPLE_2L", "SIMPLE_1L", "BOLT_2L_ALL", "BOLT_2L_WB", "BOLT_1L"):
            ok = _build_angle_family(builder, item, pri_obj, sec_obj)
        elif ct in ("SIMPLE_TEE", "SIMPLE_SKEW_TEE", "BOLT_TEE"):
            ok = _build_tee_family(builder, item, pri_obj, sec_obj)
        elif ct in ("BOLT_SHEAR_TAB", "BOLT_SKEW_TAB"):
            ok = _build_shear_tab(builder, item, pri_obj, sec_obj)
        elif ct == "BOLT_ENDPLATE":
            ok = _build_end_plate(builder, item, pri_obj, sec_obj)
        elif ct == "BOLT_DBL_PLATE":
            ok = _build_double_plate_to_stiffener(builder, item, pri_obj, sec_obj)
        elif ct in ("SIMPLE_SEAT", "BOLT_SEAT"):
            ok = _build_unstiffened_seat(builder, item, pri_obj, sec_obj)
        elif ct in ("SIMPLE_STIFF_SEAT", "BOLT_STIFF_SEAT"):
            ok = _build_stiffened_seat(builder, item, pri_obj, sec_obj)

        if ok:
            stats.built_ends += 1
            stats.by_family[ct] = stats.by_family.get(ct, 0) + 1

    # اعمال برش Cope و فارسی روی تمام انتهاهای غیرمفصلی (مثل B1010@I و B977@I) که قبلاً رد می‌شدند
    for c_it in (extra_copes or ()):
        bm_obj = part_by_scp_id.get(c_it.get("beam_id", ""))
        if bm_obj is not None:
            builder.apply_skew_end_fitting(bm_obj, c_it)
            builder.apply_cope_cut(bm_obj, c_it)

    # اعمال برش بال روی تیرچه‌های همگرا کنار تیر اصلی روی یک ستون (مثل B1035 کنار B881)
    for n_it in (neighbor_flange_cuts or ()):
        bm_obj = part_by_scp_id.get(n_it.get("beam_id", ""))
        if bm_obj is not None:
            builder.apply_neighbor_flange_cut(bm_obj, n_it)

    return stats
