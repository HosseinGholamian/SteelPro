# -*- coding: utf-8 -*-
"""
tekla_link/column_splice_native.py
ساخت کاملاً بومی وصله ستون‌ها (Column Splices) در Tekla Structures Open API:
  • DIRECT_CJP      : ورق پشت‌بند داخلی (Backing Bar) + جوش شیاری CJP + کله‌قندی ۱:۶ (4 ورق شیب‌دار) + درپوش CFT→Box
  • INDIRECT_WELDED : ورق‌های پوششی بال و جان + ورق پرکننده (Filler) + جوش گوشه به ستون بالا و پایین + کله‌قندی ۱:۶
  • INDIRECT_BOLTED : ورق‌های پوششی بال و جان + ورق پرکننده + آرایه پیچ پرمقاومت بومی (TSM.BoltArray) + کله‌قندی ۱:۶
  • پاکسازی خودکار و امن بر اساس UDA (SCP_ROLE = "COLUMN_SPLICE") بدون تکرار در ارسال مجدد.
"""

from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Any, Callable, Dict, List, Optional, Tuple

from tekla_link.runtime_loader import TeklaRuntimeHandle
from tekla_link.conn_simple_native import _safe_get_uda_str, _safe_set_uda


@dataclass
class TeklaColumnSpliceStats:
    requested: int = 0
    built: int = 0
    plates: int = 0
    taper_plates: int = 0
    bolt_groups: int = 0
    welds: int = 0
    replaced_old: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _cleanup_old_column_splices(rt: TeklaRuntimeHandle, story_filter: str = "ALL") -> int:
    sf = str(story_filter or "ALL").strip().upper()
    removed = 0
    try:
        en = rt.model.GetModelObjectSelector().GetAllObjects()
        to_del = []
        while en.MoveNext():
            obj = en.Current
            if obj is None:
                continue
            if _safe_get_uda_str(obj, "SCP_ROLE") == "COLUMN_SPLICE":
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


def apply_all_column_splices_native(
    rt: TeklaRuntimeHandle,
    cs_items: List[Dict[str, Any]],
    part_by_scp_id: Dict[str, Any],
    replace_existing: bool = True,
    story_filter: str = "ALL",
    progress_cb: Optional[Callable[[int, str], None]] = None,
    pct_start: int = 97,
    pct_end: int = 99,
) -> TeklaColumnSpliceStats:
    stats = TeklaColumnSpliceStats(requested=len(cs_items))
    if not cs_items:
        return stats
    if replace_existing:
        stats.replaced_old = _cleanup_old_column_splices(rt, story_filter=story_filter)

    TSM, TSG = rt.TSM, rt.TSG
    _cur_uid = [""]

    def _pt(x: float, y: float, z: float) -> Any:
        return TSG.Point(float(x), float(y), float(z))

    def _add_plate(name: str, thk: float, pts: List[Tuple[float, float, float]], mat: str, story: str, tid: str, pclass: str = "9", is_taper: bool = False) -> Any:
        pl = TSM.ContourPlate()
        pl.Name = name
        pl.Profile.ProfileString = f"PL{int(round(max(6.0, thk)))}"
        pl.Material.MaterialString = mat
        pl.Class = pclass
        pl.AssemblyNumber.Prefix = "CS"
        pl.AssemblyNumber.StartNumber = 1
        pl.PartNumber.Prefix = "sp"
        pl.PartNumber.StartNumber = 1
        pl.Position.Depth = TSM.Position.DepthEnum.MIDDLE
        for px, py, pz in pts:
            pl.AddContourPoint(TSM.ContourPoint(_pt(px, py, pz), None))
        if pl.Insert():
            _safe_set_uda(pl, "SCP_ROLE", "COLUMN_SPLICE")
            _safe_set_uda(pl, "SCP_STORY", story)
            _safe_set_uda(pl, "SCP_TYPE", tid)
            if _cur_uid[0]:
                _safe_set_uda(pl, "SCP_UID", _cur_uid[0])
            if is_taper:
                stats.taper_plates += 1
            else:
                stats.plates += 1
            return pl
        return None

    def _add_weld(main_p: Any, sec_p: Any, sz: float, story: str, is_cjp: bool = False) -> None:
        if main_p is None or sec_p is None:
            return
        try:
            w = TSM.Weld()
            w.MainObject = main_p
            w.SecondaryObject = sec_p
            w.TypeAbove = TSM.Weld.WeldTypeEnum.WELD_TYPE_BEVEL_GROOVE_SINGLE_BEVEL_BUTT if is_cjp else TSM.Weld.WeldTypeEnum.WELD_TYPE_FILLET
            w.SizeAbove = float(max(6.0, sz))
            w.AroundWeld = False
            w.ShopWeld = False
            if w.Insert():
                _safe_set_uda(w, "SCP_ROLE", "COLUMN_SPLICE")
                _safe_set_uda(w, "SCP_STORY", story)
                if _cur_uid[0]:
                    _safe_set_uda(w, "SCP_UID", _cur_uid[0])
                stats.welds += 1
        except Exception:
            pass

    def _add_bolt_array(p1: Any, p2: Any, first_pt: Tuple[float, float, float], second_pt: Tuple[float, float, float],
                        dx_list: List[float], dy_list: List[float], db_mm: float, grade: str, story: str, tid: str) -> None:
        if p1 is None or p2 is None or not dx_list or not dy_list:
            return
        try:
            ba = TSM.BoltArray()
            ba.PartToBeBolted = p1
            ba.PartToBoltTo = p2
            ba.FirstPosition = _pt(*first_pt)
            ba.SecondPosition = _pt(*second_pt)
            ba.BoltSize = float(max(16.0, db_mm))
            ba.BoltStandard = "EN14399-4" if grade in ("10.9", "8.8") else f"ASTM_{grade}"
            ba.Tolerance = 2.0
            ba.Bolt = True
            ba.Washer1 = True
            ba.Nut1 = True
            ba.Position.Rotation = TSM.Position.RotationEnum.FRONT
            ba.StartPointOffset.Dx = 0.0
            for d_x in dx_list:
                ba.AddBoltDistX(float(d_x))
            for d_y in dy_list:
                ba.AddBoltDistY(float(d_y))
            if ba.Insert():
                _safe_set_uda(ba, "SCP_ROLE", "COLUMN_SPLICE")
                _safe_set_uda(ba, "SCP_STORY", story)
                _safe_set_uda(ba, "SCP_TYPE", tid)
                if _cur_uid[0]:
                    _safe_set_uda(ba, "SCP_UID", _cur_uid[0])
                stats.bolt_groups += 1
        except Exception:
            pass

    total = len(cs_items)
    for idx, item in enumerate(cs_items, start=1):
        if progress_cb and (idx == 1 or idx % 15 == 0 or idx == total):
            pct = pct_start + int((pct_end - pct_start) * idx / max(1, total))
            progress_cb(pct, f"ساخت بومی وصله ستون {idx}/{total} ({item.get('type_id','')})...")

        tid = str(item.get("type_id", "CS-1"))
        story = str(item.get("story_top", "STORY"))
        _cur_uid[0] = str(item.get("scp_uid") or f"CS::{item.get('col_bot_id', '')}::{item.get('col_top_id', '')}")
        cx = float(item.get("cx_mm", 0.0))
        cy = float(item.get("cy_mm", 0.0))
        z_sp = float(item.get("z_splice_mm", 0.0))
        rx = item.get("rx", [1.0, 0.0, 0.0])
        ly = item.get("ly", [0.0, 1.0, 0.0])
        mat = str(item.get("material", "S235JR") or "S235JR")
        meth = str(item.get("splice_method", "DIRECT_CJP")).upper()
        is_box = str(item.get("shape_family", "BOX")).upper() == "BOX"

        dbot = float(item.get("d_bot_mm", 500.0))
        bfbot = float(item.get("bf_bot_mm", 500.0))
        dtop = float(item.get("d_top_mm", 500.0))
        bftop = float(item.get("bf_top_mm", 500.0))
        tft = max(8.0, float(item.get("tf_top_mm", 20.0)))
        twt = max(8.0, float(item.get("tw_top_mm", 15.0)))

        col_bot_obj = part_by_scp_id.get(str(item.get("col_bot_id", "")))
        col_top_obj = part_by_scp_id.get(str(item.get("col_top_id", "")))
        host_main = col_bot_obj or col_top_obj

        def _loc(lx: float, ly_v: float, lz: float) -> Tuple[float, float, float]:
            return (
                cx + lx * rx[0] + ly_v * ly[0],
                cy + lx * rx[1] + ly_v * ly[1],
                z_sp + lz,
            )

        # ۱) قطعه کله‌قندی ۱:۶ کارخانه‌ای (در صورت تغییر ابعاد بزرگ)
        has_tap = bool(item.get("has_taper_1_6", False))
        tap_L = max(0.0, float(item.get("taper_length_mm", 0.0) or 0.0))
        if has_tap and tap_L >= 100.0:
            t_tap = max(tft, twt, 15.0)
            if is_box:
                # چهار وجه شیب‌دار از ابعاد پایین (در z=-tap_L) به ابعاد بالا (در z=0)
                faces_4 = [
                    [(-0.5 * dbot, -0.5 * bfbot, -tap_L), (-0.5 * dbot, 0.5 * bfbot, -tap_L), (-0.5 * dtop, 0.5 * bftop, 0.0), (-0.5 * dtop, -0.5 * bftop, 0.0)],
                    [(0.5 * dbot, -0.5 * bfbot, -tap_L), (0.5 * dbot, 0.5 * bfbot, -tap_L), (0.5 * dtop, 0.5 * bftop, 0.0), (0.5 * dtop, -0.5 * bftop, 0.0)],
                    [(-0.5 * dbot, 0.5 * bfbot, -tap_L), (0.5 * dbot, 0.5 * bfbot, -tap_L), (0.5 * dtop, 0.5 * bftop, 0.0), (-0.5 * dtop, 0.5 * bftop, 0.0)],
                    [(-0.5 * dbot, -0.5 * bfbot, -tap_L), (0.5 * dbot, -0.5 * bfbot, -tap_L), (0.5 * dtop, -0.5 * bftop, 0.0), (-0.5 * dtop, -0.5 * bftop, 0.0)],
                ]
                for fi, fpts in enumerate(faces_4):
                    tp_pl = _add_plate(f"CS_TAPER_{tid}_{fi}", t_tap, [_loc(*q) for q in fpts], mat, story, tid, pclass="13", is_taper=True)
                    _add_weld(host_main, tp_pl, 10.0, story, is_cjp=True)
            else:
                for fi, sgn in enumerate((-1.0, 1.0)):
                    fpts = [(sgn * 0.5 * dbot, -0.5 * bfbot, -tap_L), (sgn * 0.5 * dbot, 0.5 * bfbot, -tap_L),
                            (sgn * 0.5 * dtop, 0.5 * bftop, 0.0), (sgn * 0.5 * dtop, -0.5 * bftop, 0.0)]
                    tp_pl = _add_plate(f"CS_TAPER_FL_{tid}_{fi}", t_tap, [_loc(*q) for q in fpts], mat, story, tid, pclass="13", is_taper=True)
                    _add_weld(host_main, tp_pl, 10.0, story, is_cjp=True)

        # ۲) درپوش انتقال CFT → باکس فولادی خالی
        if bool(item.get("is_cft_to_steel", False)):
            z_cap = -tap_L if has_tap else -15.0
            cap_pts = [_loc(-0.5 * dbot + twt, -0.5 * bfbot + tft, z_cap), _loc(0.5 * dbot - twt, -0.5 * bfbot + tft, z_cap),
                       _loc(0.5 * dbot - twt, 0.5 * bfbot - tft, z_cap), _loc(-0.5 * dbot + twt, 0.5 * bfbot - tft, z_cap)]
            cap_pl = _add_plate(f"CS_CFT_CAP_{tid}", 20.0, cap_pts, mat, story, tid, pclass="12")
            _add_weld(col_bot_obj, cap_pl, 10.0, story)

        # ۳) شاخه A: وصله مستقیم CJP (ورق پشت‌بند داخلی + جوش CJP)
        if meth == "DIRECT_CJP":
            t_bk = max(8.0, min(12.0, round(0.4 * tft)))
            if is_box:
                x_in = max(20.0, 0.5 * dtop - tft - 0.5 * t_bk)
                y_in = max(20.0, 0.5 * bftop - twt - 0.5 * t_bk)
                bk_faces = [
                    [(-x_in, -y_in, -25.0), (-x_in, y_in, -25.0), (-x_in, y_in, 25.0), (-x_in, -y_in, 25.0)],
                    [(x_in, -y_in, -25.0), (x_in, y_in, -25.0), (x_in, y_in, 25.0), (x_in, -y_in, 25.0)],
                    [(-x_in, y_in, -25.0), (x_in, y_in, -25.0), (x_in, y_in, 25.0), (-x_in, y_in, 25.0)],
                    [(-x_in, -y_in, -25.0), (x_in, -y_in, -25.0), (x_in, -y_in, 25.0), (-x_in, -y_in, 25.0)],
                ]
                for bi, bpts in enumerate(bk_faces):
                    bp = _add_plate(f"CS_BACKING_{tid}_{bi}", t_bk, [_loc(*q) for q in bpts], mat, story, tid, pclass="11")
                    _add_weld(col_bot_obj, bp, 6.0, story)
            else:
                for bi, sgn in enumerate((-1.0, 1.0)):
                    xf = sgn * max(20.0, 0.5 * dtop - tft - 0.5 * t_bk)
                    bpts = [(xf, -0.45 * bftop, -25.0), (xf, 0.45 * bftop, -25.0), (xf, 0.45 * bftop, 25.0), (xf, -0.45 * bftop, 25.0)]
                    bp = _add_plate(f"CS_BACKING_{tid}_{bi}", t_bk, [_loc(*q) for q in bpts], mat, story, tid, pclass="11")
                    _add_weld(col_bot_obj, bp, 6.0, story)
            _add_weld(col_bot_obj, col_top_obj, tft, story, is_cjp=True)
            stats.built += 1
            continue

        # ۴) شاخه B و C: ورق‌های پوششی بال و جان (+ پرکننده + جوش یا آرایه پیچ بومی)
        bf_pl = max(80.0, float(item.get("flange_plate_b_mm", 250.0)))
        tf_pl = max(8.0, float(item.get("flange_plate_t_mm", 20.0)))
        lf_h = max(120.0, float(item.get("flange_plate_L_half_mm", 300.0)))
        aw_f = max(6.0, float(item.get("flange_weld_aw_mm", 10.0)))
        fil_t = float(item.get("flange_filler_t_mm", 0.0) or 0.0)
        fil_b = float(item.get("flange_filler_b_mm", bf_pl) or bf_pl)
        fil_L = float(item.get("flange_filler_L_mm", lf_h) or lf_h)

        bw_pl = max(80.0, float(item.get("web_plate_b_mm", 200.0)))
        tw_pl = max(8.0, float(item.get("web_plate_t_mm", 12.0)))
        lw_h = max(100.0, float(item.get("web_plate_L_half_mm", 200.0)))
        aw_w = max(6.0, float(item.get("web_weld_aw_mm", 8.0)))

        x_out_face = (0.5 * dtop) if has_tap else (0.5 * max(dbot, dtop))
        for sgn in (-1.0, 1.0):
            # ورق پرکننده (در صورت نیاز)
            if fil_t > 2.0 and not has_tap:
                xf_c = sgn * (0.5 * dtop + 0.5 * fil_t)
                f_pts = [_loc(xf_c, -0.5 * fil_b, 0.0), _loc(xf_c, 0.5 * fil_b, 0.0), _loc(xf_c, 0.5 * fil_b, fil_L), _loc(xf_c, -0.5 * fil_b, fil_L)]
                f_pl = _add_plate(f"CS_FILLER_{tid}", fil_t, f_pts, mat, story, tid, pclass="13")
                if meth == "INDIRECT_WELDED":
                    _add_weld(col_top_obj, f_pl, aw_f, story)

            # ورق پوششی بال
            x_pl = sgn * (x_out_face + 0.5 * tf_pl)
            fl_pts = [_loc(x_pl, -0.5 * bf_pl, -lf_h), _loc(x_pl, 0.5 * bf_pl, -lf_h), _loc(x_pl, 0.5 * bf_pl, lf_h), _loc(x_pl, -0.5 * bf_pl, lf_h)]
            fl_pl = _add_plate(f"CS_FL_PL_{tid}", tf_pl, fl_pts, mat, story, tid, pclass="9")
            if meth == "INDIRECT_WELDED":
                _add_weld(col_bot_obj, fl_pl, aw_f, story)
                _add_weld(col_top_obj, fl_pl, aw_f, story)
            else:
                db = float(item.get("bolt_d_mm", 24.0) or 24.0)
                bg = str(item.get("bolt_grade", "10.9") or "10.9")
                nr_f = max(2, int(item.get("flange_bolt_rows", 3) or 3))
                nc_f = max(2, int(item.get("flange_bolt_cols", 2) or 2))
                pf = float(item.get("flange_bolt_pitch_mm", 75.0) or 75.0)
                ef = float(item.get("flange_bolt_edge_mm", 40.0) or 40.0)
                gf = max(60.0, float(item.get("flange_bolt_gage_mm", 120.0) or 120.0))
                dx_b = [ef] + [pf] * (nr_f - 1)
                dy_b = [gf] * (nc_f - 1)
                _add_bolt_array(fl_pl, col_top_obj or host_main, _loc(x_pl, 0.0, 0.0), _loc(x_pl, 0.0, lf_h), dx_b, dy_b, db, bg, story, tid)
                _add_bolt_array(fl_pl, col_bot_obj or host_main, _loc(x_pl, 0.0, 0.0), _loc(x_pl, 0.0, -lf_h), dx_b, dy_b, db, bg, story, tid)

        # ورق‌های پوششی جان
        y_web_off = (0.5 * bftop + 0.5 * tw_pl) if is_box else (0.5 * twt + 0.5 * tw_pl)
        for sgn in (-1.0, 1.0):
            y_pl = sgn * y_web_off
            w_pts = [_loc(-0.5 * bw_pl, y_pl, -lw_h), _loc(0.5 * bw_pl, y_pl, -lw_h), _loc(0.5 * bw_pl, y_pl, lw_h), _loc(-0.5 * bw_pl, y_pl, lw_h)]
            w_pl = _add_plate(f"CS_WEB_PL_{tid}", tw_pl, w_pts, mat, story, tid, pclass="9")
            if meth == "INDIRECT_WELDED":
                _add_weld(col_bot_obj, w_pl, aw_w, story)
                _add_weld(col_top_obj, w_pl, aw_w, story)
            elif is_box or sgn > 0:
                db = float(item.get("bolt_d_mm", 24.0) or 24.0)
                bg = str(item.get("bolt_grade", "10.9") or "10.9")
                nr_w = max(2, int(item.get("web_bolt_rows", 3) or 3))
                nc_w = max(2, int(item.get("web_bolt_cols", 2) or 2))
                pw = float(item.get("web_bolt_pitch_mm", 75.0) or 75.0)
                ew = float(item.get("web_bolt_edge_mm", 40.0) or 40.0)
                gw = max(60.0, (bw_pl - 2.0 * ew) / max(1, nc_w - 1))
                dx_w = [ew] + [pw] * (nr_w - 1)
                dy_w = [gw] * (nc_w - 1)
                _add_bolt_array(w_pl, col_top_obj or host_main, _loc(0.0, y_pl, 0.0), _loc(0.0, y_pl, lw_h), dx_w, dy_w, db, bg, story, tid)
                _add_bolt_array(w_pl, col_bot_obj or host_main, _loc(0.0, y_pl, 0.0), _loc(0.0, y_pl, -lw_h), dx_w, dy_w, db, bg, story, tid)

        stats.built += 1

    return stats
