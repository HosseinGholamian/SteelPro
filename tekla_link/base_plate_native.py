# -*- coding: utf-8 -*-
"""
tekla_link/base_plate_native.py
ساخت کاملاً بومی کف‌ستون‌ها (Base Plates) در Tekla Structures Open API (صفر مخروط قرمز، آماده شاپ‌دراوینگ/CNC).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, asdict
from typing import Any, Callable, Dict, List, Optional, Tuple

from tekla_link.runtime_loader import TeklaRuntimeHandle
from tekla_link.conn_simple_native import _safe_get_uda_str, _safe_set_uda


@dataclass
class TeklaBasePlateStats:
    requested: int = 0
    built: int = 0
    plates: int = 0
    anchors: int = 0
    stiffeners: int = 0
    shear_keys: int = 0
    welds: int = 0
    replaced_old: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _cleanup_old_base_plates(rt: TeklaRuntimeHandle, story_filter: str = "ALL") -> int:
    sf = str(story_filter or "ALL").strip().upper()
    removed = 0
    try:
        en = rt.model.GetModelObjectSelector().GetAllObjects()
        to_del = []
        while en.MoveNext():
            obj = en.Current
            if obj is None:
                continue
            if _safe_get_uda_str(obj, "SCP_ROLE") == "BASE_PLATE":
                if sf in ("", "ALL") or _safe_get_uda_str(obj, "SCP_STORY").upper() == sf:
                    to_del.append(obj)
        for obj in to_del:
            try:
                if obj.Delete():
                    removed += 1
            except Exception:
                pass
    except Exception:
        pass
    return removed


def apply_all_base_plates_native(
    rt: TeklaRuntimeHandle,
    bp_items: List[Dict[str, Any]],
    part_by_scp_id: Dict[str, Any],
    replace_existing: bool = True,
    story_filter: str = "ALL",
    progress_cb: Optional[Callable[[int, str], None]] = None,
    pct_start: int = 94,
    pct_end: int = 98,
) -> TeklaBasePlateStats:
    stats = TeklaBasePlateStats(requested=len(bp_items))
    if not bp_items:
        return stats
    if replace_existing:
        stats.replaced_old = _cleanup_old_base_plates(rt, story_filter=story_filter)

    TSM, TSG = rt.TSM, rt.TSG
    _cur_uid = [""]

    def _pt(x: float, y: float, z: float) -> Any:
        return TSG.Point(float(x), float(y), float(z))

    def _add_plate(name: str, thk: float, pts: List[Tuple[float, float, float]], mat: str, story: str, tid: str, pclass: str = "3") -> Any:
        pl = TSM.ContourPlate()
        pl.Name = name
        pl.Profile.ProfileString = f"PL{int(round(max(6.0, thk)))}"
        pl.Material.MaterialString = mat
        pl.Class = pclass
        pl.AssemblyNumber.Prefix = "BP"
        pl.AssemblyNumber.StartNumber = 1
        pl.PartNumber.Prefix = "p"
        pl.PartNumber.StartNumber = 1
        pl.Position.Depth = TSM.Position.DepthEnum.MIDDLE
        for px, py, pz in pts:
            pl.AddContourPoint(TSM.ContourPoint(_pt(px, py, pz), None))
        if pl.Insert():
            _safe_set_uda(pl, "SCP_ROLE", "BASE_PLATE")
            _safe_set_uda(pl, "SCP_STORY", story)
            _safe_set_uda(pl, "SCP_TYPE", tid)
            if _cur_uid[0]:
                _safe_set_uda(pl, "SCP_UID", _cur_uid[0])
            stats.plates += 1
            return pl
        return None

    def _add_weld(main_p: Any, sec_p: Any, sz: float, story: str) -> None:
        if main_p is None or sec_p is None:
            return
        try:
            w = TSM.Weld()
            w.MainObject = main_p
            w.SecondaryObject = sec_p
            w.TypeAbove = TSM.Weld.WeldTypeEnum.WELD_TYPE_FILLET
            w.SizeAbove = max(6.0, float(sz))
            w.ShopWeld = True
            if w.Insert():
                _safe_set_uda(w, "SCP_ROLE", "BASE_PLATE")
                _safe_set_uda(w, "SCP_STORY", story)
                if _cur_uid[0]:
                    _safe_set_uda(w, "SCP_UID", _cur_uid[0])
                stats.welds += 1
        except Exception:
            pass

    tot = max(1, len(bp_items))
    for idx, item in enumerate(bp_items):
        if progress_cb and idx % 5 == 0:
            pct = pct_start + int((pct_end - pct_start) * idx / tot)
            progress_cb(pct, f"ساخت بومی کف‌ستون‌ها ({idx+1}/{len(bp_items)} | ورق:{stats.plates}، میل‌مهار:{stats.anchors})...")

        _cur_uid[0] = str(item.get("scp_uid") or f"BP::{item.get('col_id', '')}")
        cx, cy, z0 = float(item["cx_mm"]), float(item["cy_mm"]), float(item["z_bot_mm"])
        rx = tuple(item.get("rx", (1.0, 0.0, 0.0)))
        ly = tuple(item.get("ly", (0.0, 1.0, 0.0)))
        B, D, tp = float(item["B_mm"]), float(item["D_mm"]), float(item["tp_mm"])
        dc, bfc = float(item["col_d_mm"]), float(item["col_bf_mm"])
        story = str(item.get("story", "BASE"))
        tid = str(item.get("type_id", "BP-1"))
        mat = str(item.get("material", "S235JR"))
        col_obj = part_by_scp_id.get(item.get("col_id", ""))

        def _loc(x_b: float, y_d: float, z_rel: float) -> Tuple[float, float, float]:
            return (cx + rx[0] * x_b + ly[0] * y_d, cy + rx[1] * x_b + ly[1] * y_d, z0 + z_rel)

        z_pl_mid = -0.5 * tp
        bp_pl = _add_plate(
            f"BASE_PLATE_{tid}", tp,
            [_loc(-B / 2, -D / 2, z_pl_mid), _loc(B / 2, -D / 2, z_pl_mid), _loc(B / 2, D / 2, z_pl_mid), _loc(-B / 2, D / 2, z_pl_mid)],
            mat, story, tid, pclass="3",
        )
        if bp_pl is None:
            continue
        _add_weld(col_obj, bp_pl, max(10.0, 0.5 * tp), story)

        if float(item.get("air_vent_hole_mm", 0.0) or 0.0) >= 40.0:
            try:
                op = TSM.Beam(_pt(cx, cy, z0 - tp - 30), _pt(cx, cy, z0 + 30))
                op.Name = "BP_AIR_VENT"
                op.Profile.ProfileString = f"D{int(round(float(item['air_vent_hole_mm'])))}"
                op.Material.MaterialString = "ANTIMATERIAL"
                op.Class = getattr(TSM.BooleanPart, "BooleanOperativeClassName", "0")
                op.Position.Plane = TSM.Position.PlaneEnum.MIDDLE
                op.Position.Depth = TSM.Position.DepthEnum.MIDDLE
                if op.Insert():
                    try:
                        bp_cut = TSM.BooleanPart()
                        bp_cut.Father = bp_pl
                        bp_cut.SetOperativePart(op)
                        bp_cut.Type = TSM.BooleanPart.BooleanTypeEnum.BOOLEAN_CUT
                        if bp_cut.Insert():
                            _safe_set_uda(bp_cut, "SCP_ROLE", "BASE_PLATE")
                            _safe_set_uda(bp_cut, "SCP_STORY", story)
                            if _cur_uid[0]:
                                _safe_set_uda(bp_cut, "SCP_UID", _cur_uid[0])
                    finally:
                        op.Delete()
            except Exception:
                pass

        nr = max(2, int(item.get("n_rows_along_B", 2) or 2))
        nc = max(2, int(item.get("n_cols_along_D", 2) or 2))
        edge = max(45.0, float(item.get("edge_dist_mm", 60.0) or 60.0))
        db = max(20.0, float(item.get("anchor_diam_mm", 20.0) or 20.0))
        emb = max(400.0, float(item.get("anchor_embed_mm", 600.0) or 600.0))
        grout = max(40.0, float(item.get("grout_mm", 50.0) or 50.0))
        end_type = str(item.get("anchor_end_type", "HOOK_90"))

        _anc_pts = list(item.get("anchor_coords_mm") or [])
        if not _anc_pts:
            xs = [(-B / 2 + edge) + i * (B - 2 * edge) / max(1, nr - 1) for i in range(nr)]
            ys = [(-D / 2 + edge) + j * (D - 2 * edge) / max(1, nc - 1) for j in range(nc)]
            _anc_pts = [[ax, ay] for i, ax in enumerate(xs) for j, ay in enumerate(ys) if not (nr == 3 and i == 1 and 0 < j < nc - 1)]
        for _ap in _anc_pts:
            ax, ay = float(_ap[0]), float(_ap[1])
            if True:
                p_bot = _loc(ax, ay, -tp - grout - emb)
                p_top = _loc(ax, ay, 140.0)
                rod = TSM.Beam(_pt(*p_bot), _pt(*p_top))
                rod.Name = f"ANCHOR_ROD_{tid}"
                rod.Profile.ProfileString = f"D{int(round(db))}"
                rod.Material.MaterialString = "S355JR"
                rod.Class = "6"
                rod.Position.Plane = TSM.Position.PlaneEnum.MIDDLE
                rod.Position.Depth = TSM.Position.DepthEnum.MIDDLE
                if rod.Insert():
                    _safe_set_uda(rod, "SCP_ROLE", "BASE_PLATE")
                    _safe_set_uda(rod, "SCP_STORY", story)
                    _safe_set_uda(rod, "SCP_TYPE", tid)
                    if _cur_uid[0]:
                        _safe_set_uda(rod, "SCP_UID", _cur_uid[0])
                    stats.anchors += 1
                    if end_type.startswith("HEADED"):
                        ep_w = max(110.0, db * 4.5)
                        ep_z = -tp - grout - emb - 10.0
                        ep = _add_plate(
                            f"ANCHOR_HEAD_{tid}", 20.0,
                            [_loc(ax - ep_w / 2, ay - ep_w / 2, ep_z), _loc(ax + ep_w / 2, ay - ep_w / 2, ep_z),
                             _loc(ax + ep_w / 2, ay + ep_w / 2, ep_z), _loc(ax - ep_w / 2, ay + ep_w / 2, ep_z)],
                            mat, story, tid, pclass="6",
                        )
                        _add_weld(rod, ep, 8.0, story)

        _custom_segs = list(item.get("custom_stiffener_segments_mm") or [])
        if _custom_segs:
            for si, seg in enumerate(_custom_segs):
                sx1, sy1 = float(seg.get("x1", 0.0)), float(seg.get("y1", 0.0))
                sx2, sy2 = float(seg.get("x2", 0.0)), float(seg.get("y2", 0.0))
                if math.hypot(sx2 - sx1, sy2 - sy1) < 15.0:
                    continue
                # نقطه نزدیک‌تر به مرکز ستون (0,0) = نقطه داخلی (ارتفاع کامل hs) و نقطه دورتر = لبه بیرونی (ذوزنقه 0.25*hs)
                if (sx1 * sx1 + sy1 * sy1) > (sx2 * sx2 + sy2 * sy2):
                    sx1, sy1, sx2, sy2 = sx2, sy2, sx1, sy1
                ts_s = max(8.0, float(seg.get("t_mm", item.get("stiffener_thk_mm", 15.0)) or 15.0))
                hs_s = max(80.0, float(seg.get("h_mm", item.get("stiffener_height_mm", 250.0)) or 250.0))
                aw_s = max(5.0, float(seg.get("aw_mm", item.get("weld_stiff_to_col_mm", 8.0)) or 8.0))
                sx_top = sx1 + 0.35 * (sx2 - sx1)
                sy_top = sy1 + 0.35 * (sy2 - sy1)
                pts_sc = [
                    _loc(sx1, sy1, 0.0), _loc(sx2, sy2, 0.0),
                    _loc(sx2, sy2, 0.25 * hs_s), _loc(sx_top, sy_top, hs_s),
                    _loc(sx1, sy1, hs_s),
                ]
                st_pc = _add_plate(f"BP_STIFF_C_{tid}_{si}", ts_s, pts_sc, mat, story, tid, pclass="12")
                if st_pc is not None:
                    stats.stiffeners += 1
                    _add_weld(col_obj, st_pc, aw_s, story)
                    _add_weld(bp_pl, st_pc, aw_s, story)
        elif bool(item.get("has_stiffeners", False)):
            hs = max(150.0, float(item.get("stiffener_height_mm", 250.0) or 250.0))
            ts = max(10.0, float(item.get("stiffener_thk_mm", 15.0) or 15.0))
            awc = max(6.0, float(item.get("weld_stiff_to_col_mm", 8.0) or 8.0))
            b1 = max(25.0, 0.5 * (B - dc))
            d1 = max(25.0, 0.5 * (D - bfc))
            top_wx = min(50.0, 0.35 * b1)
            top_wy = min(50.0, 0.35 * d1)
            ns_c = int(item.get("stiffener_count_critical", 2) or 2)
            y_pos = [float(v) for v in (item.get("stiffener_y_positions_mm") or [])]
            if not y_pos:
                hy = max(20.0, 0.5 * bfc - 0.5 * ts)
                if ns_c >= 4:
                    y_pos = [-hy, -hy / 3.0, hy / 3.0, hy]
                elif ns_c == 3:
                    y_pos = [-hy, 0.0, hy]
                else:
                    y_pos = [-hy, hy]
            for si, ys_loc in enumerate(y_pos):
                for sgn in (-1.0, 1.0):
                    x_in = sgn * (0.5 * dc)
                    x_out = sgn * (0.5 * B)
                    x_top = sgn * (0.5 * dc + top_wx)
                    pts_st = [
                        _loc(x_in, ys_loc, 0.0), _loc(x_out, ys_loc, 0.0),
                        _loc(x_out, ys_loc, 0.25 * hs), _loc(x_top, ys_loc, hs),
                        _loc(x_in, ys_loc, hs),
                    ]
                    st_pl = _add_plate(f"BP_STIFF_X_{tid}_{si}", ts, pts_st, mat, story, tid, pclass="12")
                    if st_pl is not None:
                        stats.stiffeners += 1
                        _add_weld(col_obj, st_pl, awc, story)
                        _add_weld(bp_pl, st_pl, awc, story)

            x_pos = [float(v) for v in (item.get("stiffener_x_positions_mm") or [])]
            if x_pos and d1 >= 45.0:
                for si, xs_loc in enumerate(x_pos):
                    for sgn in (-1.0, 1.0):
                        y_in = sgn * (0.5 * bfc)
                        y_out = sgn * (0.5 * D)
                        y_top = sgn * (0.5 * bfc + top_wy)
                        pts_sy = [
                            _loc(xs_loc, y_in, 0.0), _loc(xs_loc, y_out, 0.0),
                            _loc(xs_loc, y_out, 0.25 * hs), _loc(xs_loc, y_top, hs),
                            _loc(xs_loc, y_in, hs),
                        ]
                        st_py = _add_plate(f"BP_STIFF_Y_{tid}_{si}", ts, pts_sy, mat, story, tid, pclass="12")
                        if st_py is not None:
                            stats.stiffeners += 1
                            _add_weld(col_obj, st_py, awc, story)
                            _add_weld(bp_pl, st_py, awc, story)

        if bool(item.get("has_shear_key", False)):
            sk_prof = str(item.get("shear_key_profile", "IPE160") or "IPE160")
            sk_l = max(180.0, float(item.get("shear_key_length_mm", 220.0) or 220.0))
            if sk_prof.upper().startswith(("IPE", "IPB", "HE")):
                sk = TSM.Beam(_pt(*_loc(0.0, 0.0, -tp)), _pt(*_loc(0.0, 0.0, -tp - sk_l)))
                sk.Name = f"SHEAR_KEY_{tid}"
                sk.Profile.ProfileString = sk_prof.replace("IPB", "HEB")
                sk.Material.MaterialString = mat
                sk.Class = "11"
                sk.Position.Plane = TSM.Position.PlaneEnum.MIDDLE
                sk.Position.Depth = TSM.Position.DepthEnum.MIDDLE
                if sk.Insert():
                    _safe_set_uda(sk, "SCP_ROLE", "BASE_PLATE")
                    _safe_set_uda(sk, "SCP_STORY", story)
                    _safe_set_uda(sk, "SCP_TYPE", tid)
                    if _cur_uid[0]:
                        _safe_set_uda(sk, "SCP_UID", _cur_uid[0])
                    stats.shear_keys += 1
                    _add_weld(bp_pl, sk, 10.0, story)
            else:
                w_cr = min(dc * 0.65, 400.0)
                t_cr = 30.0
                for ang_i in (0, 1):
                    pts_c = (
                        [_loc(-w_cr / 2, 0.0, -tp), _loc(w_cr / 2, 0.0, -tp), _loc(w_cr / 2, 0.0, -tp - sk_l), _loc(-w_cr / 2, 0.0, -tp - sk_l)]
                        if ang_i == 0
                        else [_loc(0.0, -w_cr / 2, -tp), _loc(0.0, w_cr / 2, -tp), _loc(0.0, w_cr / 2, -tp - sk_l), _loc(0.0, -w_cr / 2, -tp - sk_l)]
                    )
                    sk_pl = _add_plate(f"SHEAR_KEY_CROSS_{tid}_{ang_i}", t_cr, pts_c, mat, story, tid, pclass="11")
                    if sk_pl is not None:
                        _add_weld(bp_pl, sk_pl, 12.0, story)
                stats.shear_keys += 1

        stats.built += 1

    return stats
