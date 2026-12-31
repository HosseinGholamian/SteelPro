# -*- coding: utf-8 -*-
"""
tekla_link/bracing_flybrace_native.py
فاز ۴ پل زنده Tekla Structures Open API:
  ۱) ورق‌های گاست مهاربند (Bracing Gusset Plates — گوشه ۵رأسی و شورون دومهاربنده ذوزنقه‌ای با فاصله مفصل 2t و جوش کامل)
  ۲) مهار جانبی بال تیرها (Beam Fly-Braces — سخت‌کننده جان + نبشی مایل بومی L-شکل + گوشواره پایین + صفحه کاشت زیر دال + جوش)
  ۳) سخت‌کننده‌های عرضی جان تیرها (Beam Web Transverse Stiffeners — جفت ورق عمودی تمام‌ارتفاع دوطرف جان + جوش)
  - کاملاً ضد تکرار (Idempotent): برچسب SCP_ROLE='TEKLA_P4_BF' پیش از بازسازی پاکسازی می‌شود.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from tekla_link.runtime_loader import TeklaRuntimeHandle
from tekla_link.conn_simple_native import (
    _safe_get_uda_str,
    _safe_set_uda,
    Vec3,
)


@dataclass
class TeklaPhase4BFStats:
    gussets_requested: int = 0
    gussets_built: int = 0
    gussets_chevron: int = 0
    gussets_corner: int = 0
    flybraces_requested: int = 0
    flybraces_built: int = 0
    flybrace_angles: int = 0
    flybrace_plates: int = 0
    web_stiff_beams: int = 0
    web_stiff_plates: int = 0
    welds: int = 0
    bolts_built: int = 0
    t_plates_built: int = 0
    x_splices_built: int = 0
    chevron_stiff_plates: int = 0
    ebf_stiff_plates: int = 0
    replaced_old: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "gussets_requested": self.gussets_requested,
            "gussets_built": self.gussets_built,
            "gussets_chevron": self.gussets_chevron,
            "gussets_corner": self.gussets_corner,
            "flybraces_requested": self.flybraces_requested,
            "flybraces_built": self.flybraces_built,
            "flybrace_angles": self.flybrace_angles,
            "flybrace_plates": self.flybrace_plates,
            "web_stiff_beams": self.web_stiff_beams,
            "web_stiff_plates": self.web_stiff_plates,
            "welds": self.welds,
            "bolts_built": self.bolts_built,
            "t_plates_built": self.t_plates_built,
            "x_splices_built": self.x_splices_built,
            "chevron_stiff_plates": self.chevron_stiff_plates,
            "ebf_stiff_plates": self.ebf_stiff_plates,
            "replaced_old": self.replaced_old,
        }


def _tekla_mat(grade: str) -> str:
    return "S355JR" if "52" in str(grade or "").upper() else "S235JR"


def _tekla_angle_profile(prof_str: str) -> str:
    """تبدیل ایمن نام نبشی (حتی '2×L70x7 (دوطرفه)' یا 'L80x80x8') به فرمت استاندارد Tekla ('L70*70*7')."""
    s = str(prof_str or "L60x6").upper().replace("×", "X").replace("*", "X").replace(" ", "")
    m_l = re.search(r"L(\d+(?:\.\d+)?)X(\d+(?:\.\d+)?)(?:X(\d+(?:\.\d+)?))?", s)
    if m_l:
        b1 = int(round(float(m_l.group(1))))
        if m_l.group(3):
            b2 = int(round(float(m_l.group(2))))
            t = int(round(float(m_l.group(3))))
        else:
            b2 = b1
            t = int(round(float(m_l.group(2))))
        return f"L{max(40, b1)}*{max(40, b2)}*{max(4, t)}"
    nums = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", s)]
    if len(nums) >= 2:
        b1, t = int(round(nums[-2])), int(round(nums[-1]))
        return f"L{max(40, b1)}*{max(40, b1)}*{max(4, t)}"
    return "L60*60*6"


def cleanup_previous_p4_bf_objects(rt: TeklaRuntimeHandle, story_filter: str = "ALL") -> int:
    """پاکسازی تمام ورق‌های گاست، نبشی‌ها و ورق‌های Fly-Brace و سخت‌کننده‌های جان قبلی (SCP_ROLE='TEKLA_P4_BF')."""
    TSM = rt.TSM
    sf = (story_filter or "ALL").strip().upper()
    removed = 0
    sel = rt.model.GetModelObjectSelector()
    to_delete: List[Any] = []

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
                if _safe_get_uda_str(obj, "SCP_ROLE") != "TEKLA_P4_BF":
                    continue
                if sf != "ALL":
                    st_u = _safe_get_uda_str(obj, "SCP_STORY").upper()
                    if st_u and st_u != sf:
                        continue
                to_delete.append(obj)
        except Exception:
            pass

    for obj in to_delete:
        try:
            if obj.Delete():
                removed += 1
        except Exception:
            pass
    return removed


class _Phase4BFNativeBuilder:
    def __init__(self, rt: TeklaRuntimeHandle, stats: TeklaPhase4BFStats) -> None:
        self.rt = rt
        self.TSM = rt.TSM
        self.TSG = rt.TSG
        self.stats = stats

    def _pt3(self, v: Sequence[float]) -> Any:
        return self.TSG.Point(float(v[0]), float(v[1]), float(v[2]))

    def add_plate(
        self,
        name: str,
        t_mm: float,
        pts_world: Sequence[Sequence[float]],
        material: str,
        story: str,
        sub_role: str,
        part_class: str = "5",
    ) -> Optional[Any]:
        if len(pts_world) < 3:
            return None
        pl = self.TSM.ContourPlate()
        pl.Name = name
        pl.Profile.ProfileString = f"PL{int(round(max(6.0, float(t_mm))))}"
        pl.Material.MaterialString = material
        pl.Class = str(part_class)
        pl.AssemblyNumber.Prefix = "P"
        pl.PartNumber.Prefix = "p"
        pl.Position.Depth = self.TSM.Position.DepthEnum.MIDDLE
        for p in pts_world:
            pl.AddContourPoint(self.TSM.ContourPoint(self._pt3(p), None))
        if not pl.Insert():
            return None
        _safe_set_uda(pl, "SCP_ROLE", "TEKLA_P4_BF")
        _safe_set_uda(pl, "SCP_SUBROLE", sub_role)
        _safe_set_uda(pl, "SCP_STORY", story)
        return pl

    def add_angle_beam(
        self,
        name: str,
        profile_str: str,
        p1: Sequence[float],
        p2: Sequence[float],
        material: str,
        story: str,
        part_class: str = "8",
    ) -> Optional[Any]:
        bm = self.TSM.Beam(self._pt3(p1), self._pt3(p2))
        bm.Name = name
        bm.Profile.ProfileString = _tekla_angle_profile(profile_str)
        bm.Material.MaterialString = material
        bm.Class = str(part_class)
        bm.AssemblyNumber.Prefix = "FB"
        bm.PartNumber.Prefix = "fb"
        bm.Position.Plane = self.TSM.Position.PlaneEnum.MIDDLE
        bm.Position.Depth = self.TSM.Position.DepthEnum.MIDDLE
        bm.Position.Rotation = self.TSM.Position.RotationEnum.TOP
        if not bm.Insert():
            return None
        _safe_set_uda(bm, "SCP_ROLE", "TEKLA_P4_BF")
        _safe_set_uda(bm, "SCP_SUBROLE", "FLY_BRACE")
        _safe_set_uda(bm, "SCP_STORY", story)
        return bm

    def add_weld(self, main_obj: Any, sec_obj: Any, aw_mm: float = 6.0, shop_weld: bool = True, both_sides: bool = True) -> bool:
        if main_obj is None or sec_obj is None:
            return False
        try:
            w = self.TSM.Weld()
            w.MainObject = main_obj
            w.SecondaryObject = sec_obj
            sz = max(4.0, round(float(aw_mm or 6.0), 1))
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


    def add_bolt_array(
        self,
        main_obj: Any,
        sec_obj: Any,
        p1: Sequence[float],
        p2: Sequence[float],
        d_mm: float = 22.0,
        grade: str = "10.9",
        n_rows: int = 4,
        gauge_mm: float = 120.0,
    ) -> bool:
        if main_obj is None or sec_obj is None:
            return False
        try:
            ba = self.TSM.BoltArray()
            ba.PartToBeBolted = sec_obj
            ba.PartToBoltTo = main_obj
            ba.FirstPosition = self._pt3(p1)
            ba.SecondPosition = self._pt3(p2)
            ba.Bolt = True
            ba.BoltSize = max(16.0, float(d_mm or 22.0))
            ba.BoltStandard = "10.9" if "10" in str(grade) else ("A325" if "325" in str(grade).upper() else "8.8")
            ba.Tolerance = 2.0
            ba.ThreadInMaterial = self.TSM.BoltGroup.BoltThreadInMaterialEnum.THREAD_IN_MATERIAL_YES
            dx = float(p2[0]) - float(p1[0])
            dy = float(p2[1]) - float(p1[1])
            dz = float(p2[2]) - float(p1[2])
            dist = max(120.0, (dx * dx + dy * dy + dz * dz) ** 0.5)
            nr = max(2, int(n_rows or 4))
            pitch = max(65.0, (dist - 80.0) / max(1, nr - 1))
            ba.StartPointOffset.Dx = 40.0
            for _ in range(nr - 1):
                ba.AddBoltDistX(pitch)
            ba.AddBoltDistY(max(70.0, float(gauge_mm or 120.0)))
            if ba.Insert():
                self.stats.bolts_built += nr * 2
                return True
        except Exception:
            pass
        return False


def apply_all_bracing_flybrace_stiffeners_native(
    rt: TeklaRuntimeHandle,
    gusset_items: List[Dict[str, Any]],
    flybrace_items: List[Dict[str, Any]],
    web_stiff_items: List[Dict[str, Any]],
    part_by_scp_id: Dict[str, Any],
    replace_existing: bool = True,
    story_filter: str = "ALL",
    progress_cb: Optional[Callable[[int, str], None]] = None,
    pct_start: int = 90,
    pct_end: int = 96,
    x_splice_items: Optional[List[Dict[str, Any]]] = None,
) -> TeklaPhase4BFStats:
    """اعمال بومی ورق‌های گاست مهاربند، مهار جانبی تیرها (Fly-Brace) و سخت‌کننده‌های جان تیر در Tekla."""
    stats = TeklaPhase4BFStats(
        gussets_requested=len(gusset_items),
        flybraces_requested=len(flybrace_items),
    )
    if not gusset_items and not flybrace_items and not web_stiff_items:
        return stats

    if replace_existing:
        if progress_cb:
            progress_cb(pct_start, "پاکسازی ورق‌های گاست، Fly-Brace و سخت‌کننده‌های جان قبلی...")
        stats.replaced_old = cleanup_previous_p4_bf_objects(rt, story_filter=story_filter)

    b = _Phase4BFNativeBuilder(rt, stats)
    total_work = max(1, len(gusset_items) + len(flybrace_items) + len(web_stiff_items))
    done_w = 0

    def _tick(msg: str) -> None:
        nonlocal done_w
        done_w += 1
        if progress_cb and (done_w % 6 == 0 or done_w == total_work):
            pct = pct_start + int((pct_end - pct_start) * done_w / total_work)
            progress_cb(pct, msg)

    # --------------------------------------------------------------------------
    # ۱) ورق‌های گاست مهاربند (Corner 5-Vertex + Chevron Double Gusset)
    # --------------------------------------------------------------------------
    for g in gusset_items:
        story = str(g.get("story", ""))
        kind = str(g.get("kind", "CORNER")).upper()
        pts = g.get("points_world") or []
        t_mm = float(g.get("t_mm", 15.0) or 15.0)
        mat = _tekla_mat(g.get("material", "ST37"))
        aw = float(g.get("aw_mm", max(6.0, 0.5 * t_mm)) or 8.0)

        g_pl = b.add_plate(
            name=str(g.get("name", "BRACE_GUSSET")),
            t_mm=t_mm,
            pts_world=pts,
            material=mat,
            story=story,
            sub_role="GUSSET",
            part_class="5",
        )
        if g_pl is not None:
            stats.gussets_built += 1
            if kind == "CHEVRON":
                stats.gussets_chevron += 1
            else:
                stats.gussets_corner += 1
            if g.get("type_id"):
                _safe_set_uda(g_pl, "SCP_TYPE_ID", str(g["type_id"]))
            if g.get("seismic_system"):
                _safe_set_uda(g_pl, "SCP_SEISMIC_SYS", str(g["seismic_system"]))
            if g.get("conn_method"):
                _safe_set_uda(g_pl, "SCP_CONN_METHOD", str(g["conn_method"]))
            if g.get("hinge_2t_mm"):
                _safe_set_uda(g_pl, "SCP_2T_MM", str(g["hinge_2t_mm"]))

            aw_b = float(g.get("aw_beam_mm", aw) or aw)
            aw_c = float(g.get("aw_col_mm", aw) or aw)
            aw_br = float(g.get("aw_brace_mm", aw) or aw)
            col_m = str(g.get("gusset_to_col_method", "WELDED") or "WELDED").upper()
            conn_m = str(g.get("conn_method", "WELDED") or "WELDED").upper()
            col_obj = part_by_scp_id.get(str(g.get("col_id") or ""))
            bm_obj = part_by_scp_id.get(str(g.get("beam_id") or ""))

            if col_obj is not None:
                if col_m != "WELDED" and g.get("col_face_p1") and g.get("col_face_p2"):
                    # ساخت ورق سپری T-Plate عمود بر گاست + جوش کارخانه‌ای به گاست + گروه پیچ به ستون
                    cp1 = g["col_face_p1"]
                    cp2 = g["col_face_p2"]
                    uh = g.get("u_horiz") or [1.0, 0.0, 0.0]
                    nx_p, ny_p = -float(uh[1]), float(uh[0])
                    hw_tp = 130.0
                    t_tp = max(12.0, float(g.get("col_t_plate_mm", 20.0) or 20.0))
                    tp_pts = [
                        [cp1[0] + nx_p * hw_tp, cp1[1] + ny_p * hw_tp, cp1[2]],
                        [cp1[0] - nx_p * hw_tp, cp1[1] - ny_p * hw_tp, cp1[2]],
                        [cp2[0] - nx_p * hw_tp, cp2[1] - ny_p * hw_tp, cp2[2]],
                        [cp2[0] + nx_p * hw_tp, cp2[1] + ny_p * hw_tp, cp2[2]],
                    ]
                    tp_pl = b.add_plate(
                        name=f"TPL_{g.get('name', 'GUS')}", t_mm=t_tp, pts_world=tp_pts,
                        material=mat, story=story, sub_role="GUSSET_TPLATE", part_class="6",
                    )
                    if tp_pl is not None:
                        stats.t_plates_built += 1
                        b.add_weld(g_pl, tp_pl, aw_c, shop_weld=True, both_sides=True)
                        b.add_bolt_array(
                            col_obj, tp_pl, cp1, cp2,
                            d_mm=float(g.get("bolt_d_mm", 22.0) or 22.0),
                            grade=str(g.get("bolt_grade", "10.9") or "10.9"),
                            n_rows=int(g.get("col_bolt_rows", 6) or 6),
                            gauge_mm=140.0,
                        )
                else:
                    b.add_weld(col_obj, g_pl, aw_c, shop_weld=True, both_sides=True)

            if bm_obj is not None:
                b.add_weld(bm_obj, g_pl, aw_b, shop_weld=True, both_sides=True)
            for bid_br in (g.get("brace_ids") or []):
                br_obj = part_by_scp_id.get(str(bid_br))
                if br_obj is not None:
                    if conn_m != "WELDED" and len(pts) >= 4:
                        b.add_bolt_array(
                            g_pl, br_obj, pts[1], pts[2],
                            d_mm=float(g.get("bolt_d_mm", 22.0) or 22.0),
                            grade=str(g.get("bolt_grade", "10.9") or "10.9"),
                            n_rows=int(g.get("bolt_rows_brace", 4) or 4),
                            gauge_mm=120.0,
                        )
                    else:
                        b.add_weld(g_pl, br_obj, aw_br, shop_weld=False, both_sides=True)
        _tick(f"ساخت بومی ورق‌های گاست مهاربند ({stats.gussets_built}/{len(gusset_items)})...")

    # --------------------------------------------------------------------------
    # ۲) مهار جانبی بال تیرها (Fly-Brace: سخت‌کننده + نبشی مایل L + گوشواره + صفحه کاشت دال)
    # --------------------------------------------------------------------------
    for fb in flybrace_items:
        story = str(fb.get("story", ""))
        bm_lbl = str(fb.get("beam_label", "BM"))
        st_idx = int(fb.get("station_idx", 1) or 1)
        bm_obj = part_by_scp_id.get(str(fb.get("beam_id") or ""))
        mat = _tekla_mat(fb.get("material", "ST37"))
        aw = float(fb.get("aw_mm", 6.0) or 6.0)
        built_any = False

        # الف) جفت سخت‌کننده عرضی جان تیر در ایستگاه Fly-Brace (ذخیره به تفکیک سمت L/R برای جوش دقیق به نبشی)
        ws_by_side: Dict[str, Any] = {}
        for ws in (fb.get("web_stiffeners") or []):
            sd_ws = str(ws.get("side", ""))
            pl_ws = b.add_plate(
                name=f"FB_WS_{bm_lbl}_{st_idx}{sd_ws}",
                t_mm=float(ws.get("t_mm", 10.0) or 10.0),
                pts_world=ws.get("points_world") or [],
                material=mat,
                story=story,
                sub_role="FLY_BRACE_WS",
                part_class="9",
            )
            if pl_ws is not None:
                stats.flybrace_plates += 1
                ws_by_side[sd_ws] = pl_ws
                built_any = True
                if bm_obj is not None:
                    b.add_weld(bm_obj, pl_ws, aw, shop_weld=True, both_sides=True)

        # ب) عضو(های) مایل نبشی + گاست عمودی زیر صفحه کاشت + صفحه کاشت زیر دال (با جوش دقیق روی وجوه فلاش)
        for leg in (fb.get("legs") or []):
            side = str(leg.get("side", "L"))
            ang_obj = b.add_angle_beam(
                name=f"FB_L_{bm_lbl}_{st_idx}{side}",
                profile_str=str(leg.get("profile", "L60x6")),
                p1=leg["p_bot"],
                p2=leg["p_top"],
                material=mat,
                story=story,
                part_class="8",
            )
            if ang_obj is not None:
                stats.flybrace_angles += 1
                built_any = True

            # تکیه‌گاه پایینی نبشی: سخت‌کننده جان FB_WS همان سمت (اگر هست)؛ در غیر این صورت گوشواره FB_TAB (بدون همپوشانی!)
            bot_sup_pl = ws_by_side.get(side)
            tab_pts = leg.get("tab_pts_world") or []
            if bot_sup_pl is None and len(tab_pts) >= 3:
                bot_sup_pl = b.add_plate(
                    name=f"FB_TAB_{bm_lbl}_{st_idx}{side}",
                    t_mm=float(leg.get("tab_t_mm", 10.0) or 10.0),
                    pts_world=tab_pts,
                    material=mat,
                    story=story,
                    sub_role="FLY_BRACE_TAB",
                    part_class="9",
                )
                if bot_sup_pl is not None:
                    stats.flybrace_plates += 1
                    if bm_obj is not None:
                        b.add_weld(bm_obj, bot_sup_pl, aw, shop_weld=True, both_sides=True)

            if ang_obj is not None:
                if bot_sup_pl is not None:
                    b.add_weld(bot_sup_pl, ang_obj, aw, shop_weld=False, both_sides=False)
                elif bm_obj is not None:
                    b.add_weld(bm_obj, ang_obj, aw, shop_weld=False, both_sides=False)

            # صفحه کاشت افقی زیر دال (FB_EMB) + ورق گاست عمودی زیر آن (FB_TOP_GUS)
            emb_pl = b.add_plate(
                name=f"FB_EMB_{bm_lbl}_{st_idx}{side}",
                t_mm=float(leg.get("emb_t_mm", 12.0) or 12.0),
                pts_world=leg.get("emb_pts_world") or [],
                material=mat,
                story=story,
                sub_role="FLY_BRACE_EMB",
                part_class="9",
            )
            if emb_pl is not None:
                stats.flybrace_plates += 1

            # گل‌میخ‌های برش‌گیر کله‌دار (Headed Studs — میلگرد استوانه‌ای + سرکله پهن جوش‌شده روی FB_EMB به سمت داخل بتن دال!)
            for idx_sd, sd in enumerate(leg.get("studs") or [], start=1):
                d_s = int(round(max(12.0, float(sd.get("d_mm", 16.0) or 16.0))))
                d_hd = int(round(max(d_s + 10.0, float(sd.get("head_d_mm", 26.0) or 26.0))))
                shk = b.TSM.Beam(b._pt3(sd["p_base"]), b._pt3(sd["p_shank_top"]))
                shk.Name = f"FB_STUD_{bm_lbl}_{st_idx}{side}_{idx_sd}"
                shk.Profile.ProfileString = f"D{d_s}"
                shk.Material.MaterialString = "S235JR"
                shk.Class = "7"
                shk.AssemblyNumber.Prefix = "ST"
                shk.PartNumber.Prefix = "st"
                shk.Position.Plane = b.TSM.Position.PlaneEnum.MIDDLE
                shk.Position.Depth = b.TSM.Position.DepthEnum.MIDDLE
                if shk.Insert():
                    _safe_set_uda(shk, "SCP_ROLE", "TEKLA_P4_BF")
                    _safe_set_uda(shk, "SCP_SUBROLE", "FLY_BRACE_STUD")
                    _safe_set_uda(shk, "SCP_STORY", story)
                    if emb_pl is not None:
                        b.add_weld(emb_pl, shk, 5.0, shop_weld=True, both_sides=False)
                hd = b.TSM.Beam(b._pt3(sd["p_shank_top"]), b._pt3(sd["p_head_top"]))
                hd.Name = f"FB_STUDHD_{bm_lbl}_{st_idx}{side}_{idx_sd}"
                hd.Profile.ProfileString = f"D{d_hd}"
                hd.Material.MaterialString = "S235JR"
                hd.Class = "7"
                hd.AssemblyNumber.Prefix = "ST"
                hd.PartNumber.Prefix = "st"
                hd.Position.Plane = b.TSM.Position.PlaneEnum.MIDDLE
                hd.Position.Depth = b.TSM.Position.DepthEnum.MIDDLE
                if hd.Insert():
                    _safe_set_uda(hd, "SCP_ROLE", "TEKLA_P4_BF")
                    _safe_set_uda(hd, "SCP_SUBROLE", "FLY_BRACE_STUD")
                    _safe_set_uda(hd, "SCP_STORY", story)
                    if shk is not None:
                        b.add_weld(shk, hd, 4.0, shop_weld=True, both_sides=False)

            top_gus_pl = None
            tg_pts = leg.get("top_gus_pts_world") or []
            if len(tg_pts) >= 3:
                top_gus_pl = b.add_plate(
                    name=f"FB_TOPGUS_{bm_lbl}_{st_idx}{side}",
                    t_mm=float(leg.get("top_gus_t_mm", 10.0) or 10.0),
                    pts_world=tg_pts,
                    material=mat,
                    story=story,
                    sub_role="FLY_BRACE_TOPGUS",
                    part_class="9",
                )
                if top_gus_pl is not None:
                    stats.flybrace_plates += 1
                    if emb_pl is not None:
                        b.add_weld(emb_pl, top_gus_pl, aw, shop_weld=True, both_sides=True)

            if ang_obj is not None:
                if top_gus_pl is not None:
                    b.add_weld(top_gus_pl, ang_obj, aw, shop_weld=False, both_sides=False)
                elif emb_pl is not None:
                    b.add_weld(emb_pl, ang_obj, aw, shop_weld=False, both_sides=False)

        if built_any:
            stats.flybraces_built += 1
        _tick(f"ساخت بومی مهار جانبی تیرها Fly-Brace ({stats.flybraces_built}/{len(flybrace_items)})...")

    # --------------------------------------------------------------------------
    # ۳) سخت‌کننده‌های عرضی جان تیر (منوی ۷ — Beam Web Transverse Stiffeners)
    # --------------------------------------------------------------------------
    beams_stiff_seen = set()
    for ws_item in web_stiff_items:
        story = str(ws_item.get("story", ""))
        bm_id = str(ws_item.get("beam_id") or "")
        bm_lbl = str(ws_item.get("beam_label", "BM"))
        bm_obj = part_by_scp_id.get(bm_id)
        mat = _tekla_mat(ws_item.get("material", "ST37"))
        aw = float(ws_item.get("aw_mm", 6.0) or 6.0)

        ws_role = str(ws_item.get("sub_role", "WEB_STIFFENER") or "WEB_STIFFENER").upper()
        ws_cls = "7" if ws_role == "EBF_STIFFENER" else ("6" if ws_role == "CHEVRON_STIFFENER" else "9")
        ws_pref = "EBF_STF" if ws_role == "EBF_STIFFENER" else ("CHEV_STF" if ws_role == "CHEVRON_STIFFENER" else "WEB_STIFF")
        pl = b.add_plate(
            name=f"{ws_pref}_{bm_lbl}_{ws_item.get('pair_idx',1)}{ws_item.get('side','')}",
            t_mm=float(ws_item.get("t_mm", 10.0) or 10.0),
            pts_world=ws_item.get("points_world") or [],
            material=mat,
            story=story,
            sub_role=ws_role,
            part_class=ws_cls,
        )
        if pl is not None:
            stats.web_stiff_plates += 1
            if ws_role == "CHEVRON_STIFFENER":
                stats.chevron_stiff_plates += 1
            elif ws_role == "EBF_STIFFENER":
                stats.ebf_stiff_plates += 1
            beams_stiff_seen.add(bm_id)
            if bm_obj is not None:
                b.add_weld(bm_obj, pl, aw, shop_weld=True, both_sides=True)
        _tick(f"ساخت بومی سخت‌کننده‌های جان تیر ({stats.web_stiff_plates} ورق)...")

    stats.web_stiff_beams = len(beams_stiff_seen)

    # --------------------------------------------------------------------------
    # ۴) وصله پیوستگی وسط مهاربندهای ضربدری X (فاز ۸-۳ — شکل ۱۵-۱۱۱ اصغری)
    # --------------------------------------------------------------------------
    for xs in (x_splice_items or []):
        st_x = str(xs.get("story", ""))
        ctr = xs.get("center_mm") or [0.0, 0.0, 0.0]
        ux = xs.get("u_axis") or [0.707, 0.0, 0.707]
        np_v = xs.get("n_plane") or [0.0, 1.0, 0.0]
        # بردار عمود بر محور مهاربند درون صفحه قاب: v = n × u
        vx = np_v[1] * ux[2] - np_v[2] * ux[1]
        vy = np_v[2] * ux[0] - np_v[0] * ux[2]
        vz = np_v[0] * ux[1] - np_v[1] * ux[0]
        hl = max(1e-6, 0.5 * float(xs.get("cover_L_mm", 750.0) or 750.0))
        hb = max(40.0, 0.5 * float(xs.get("cover_b_mm", 180.0) or 180.0))
        tc = max(10.0, float(xs.get("cover_t_mm", 15.0) or 15.0))
        mat_x = _tekla_mat(xs.get("material", "ST37"))
        aw_x = float(xs.get("aw_mm", 8.0) or 8.0)
        offsets = [0.0] if xs.get("is_tension_only") else [-90.0, 0.0, 90.0]
        built_xs = False
        for o_idx, off_n in enumerate(offsets):
            c_o = [ctr[0] + np_v[0] * off_n, ctr[1] + np_v[1] * off_n, ctr[2] + np_v[2] * off_n]
            x_pts = [
                [c_o[0] - ux[0] * hl - vx * hb, c_o[1] - ux[1] * hl - vy * hb, c_o[2] - ux[2] * hl - vz * hb],
                [c_o[0] + ux[0] * hl - vx * hb, c_o[1] + ux[1] * hl - vy * hb, c_o[2] + ux[2] * hl - vz * hb],
                [c_o[0] + ux[0] * hl + vx * hb, c_o[1] + ux[1] * hl + vy * hb, c_o[2] + ux[2] * hl + vz * hb],
                [c_o[0] - ux[0] * hl + vx * hb, c_o[1] - ux[1] * hl + vy * hb, c_o[2] - ux[2] * hl + vz * hb],
            ]
            pl_x = b.add_plate(
                name=f"{xs.get('name', 'XSPLICE')}_{'MID' if off_n == 0 else ('COV' + str(o_idx))}",
                t_mm=tc, pts_world=x_pts, material=mat_x, story=st_x, sub_role="X_BRACE_SPLICE", part_class="7",
            )
            if pl_x is not None:
                built_xs = True
                for bid_x in (xs.get("brace_ids") or []):
                    bo_x = part_by_scp_id.get(str(bid_x))
                    if bo_x is not None:
                        b.add_weld(bo_x, pl_x, aw_x, shop_weld=False, both_sides=True)
        if built_xs:
            stats.x_splices_built += 1

    return stats
