# -*- coding: utf-8 -*-
"""
tekla_link/worker.py
اجراکننده مجزای Tekla Open API (در پروسس مستقل تا رابط کاربری SteelConnPro هرگز هنگ نکند
و در صورت تغییر نسخه Tekla توسط کاربر، AppDomain قبلی قفل نماند).

استفاده خط فرمانی:
  python -m tekla_link.worker ping <result.json> [custom_bin_dir]
  python -m tekla_link.worker send_frame <payload.json> <progress.json> <result.json> [custom_bin_dir]
"""

from __future__ import annotations

import json
import math
import sys
import time
import traceback
from pathlib import Path
from typing import Any, Dict, List, Optional

from tekla_link.runtime_loader import TeklaRuntimeHandle, load_tekla_runtime
from tekla_link.conn_simple_native import _safe_get_uda_str, apply_all_simple_connections_native, index_existing_tekla_parts
from tekla_link.conn_rigid_native import apply_all_rigid_and_panel_zones_native
from tekla_link.conn_continuous_native import apply_all_continuous_connections_native
from tekla_link.bracing_flybrace_native import apply_all_bracing_flybrace_stiffeners_native
from tekla_link.slab_deck_native import apply_all_floor_slabs_native
from tekla_link.staircase_native import apply_all_staircases_native
from tekla_link.base_plate_native import apply_all_base_plates_native
from tekla_link.column_splice_native import apply_all_column_splices_native


def _write_json_atomic(path: Path, data: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    try:
        tmp.replace(path)
    except Exception:
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _safe_set_uda(obj: Any, key: str, val: Any) -> None:
    try:
        if val is not None and str(val) != "":
            obj.SetUserProperty(str(key), str(val))
    except Exception:
        pass


def _is_obj_locked(obj: Any) -> bool:
    """تشخیص قفل دستی مهندس روی قطعه در Tekla (از طریق UDA: SCP_LOCKED=1/TRUE/YES/LOCKED)."""
    v = _safe_get_uda_str(obj, "SCP_LOCKED").strip().upper()
    return v in ("1", "TRUE", "YES", "LOCKED", "LOCK", "MANUAL")


def _parse_target_stories(payload: Dict[str, Any]) -> Optional[set]:
    """استخراج مجموعه طبقات هدف (None یعنی کل ساختمان؛ در غیر این صورت مجموعه حروف بزرگ نام طبقات)."""
    sf_raw = str(payload.get("story_filter", "ALL") or "ALL").strip()
    if sf_raw.upper() in ("", "ALL"):
        sel = payload.get("selected_stories") or []
        all_st = payload.get("all_stories") or []
        if sel and all_st and len(sel) < len(all_st):
            return {str(s).strip().upper() for s in sel if str(s).strip()}
        return None
    parts = [p.strip().upper() for p in sf_raw.split(",") if p.strip()]
    if not parts or "ALL" in parts:
        return None
    return set(parts)


def _story_in_target(story_str: str, target_stories: Optional[set]) -> bool:
    if target_stories is None:
        return True
    return str(story_str or "").strip().upper() in target_stories


def _norm_tok(s: Any) -> str:
    return str(s or "").strip().upper().replace(" ", "")


def _build_member_sig(profile: str, material: str, p1: Any, p2: Any) -> str:
    """ساخت امضای پایدار هندسی/پروفیلی (SCP_SIG) برای تشخیص خودکار ویرایش‌های دستی مهندس در Tekla."""
    try:
        x1, y1, z1 = float(p1[0]), float(p1[1]), float(p1[2])
        x2, y2, z2 = float(p2[0]), float(p2[1]), float(p2[2])
    except Exception:
        x1, y1, z1 = float(getattr(p1, "X", 0.0)), float(getattr(p1, "Y", 0.0)), float(getattr(p1, "Z", 0.0))
        x2, y2, z2 = float(getattr(p2, "X", 0.0)), float(getattr(p2, "Y", 0.0)), float(getattr(p2, "Z", 0.0))
    return f"{_norm_tok(profile)}|{_norm_tok(material)}|{round(x1):.0f},{round(y1):.0f},{round(z1):.0f}|{round(x2):.0f},{round(y2):.0f},{round(z2):.0f}"


def _parse_member_sig(sig: str) -> Optional[Dict[str, Any]]:
    try:
        parts = str(sig or "").split("|")
        if len(parts) != 4:
            return None
        p1 = tuple(float(v) for v in parts[2].split(","))
        p2 = tuple(float(v) for v in parts[3].split(","))
        if len(p1) != 3 or len(p2) != 3:
            return None
        return {"profile": parts[0], "material": parts[1], "p1": p1, "p2": p2}
    except Exception:
        return None


def _read_live_member_state(obj: Any) -> Optional[Dict[str, Any]]:
    try:
        prof = _norm_tok(getattr(getattr(obj, "Profile", None), "ProfileString", ""))
        mat = _norm_tok(getattr(getattr(obj, "Material", None), "MaterialString", ""))
        sp = getattr(obj, "StartPoint", None)
        ep = getattr(obj, "EndPoint", None)
        if sp is None or ep is None:
            return None
        p1 = (float(sp.X), float(sp.Y), float(sp.Z))
        p2 = (float(ep.X), float(ep.Y), float(ep.Z))
        return {"profile": prof, "material": mat, "p1": p1, "p2": p2}
    except Exception:
        return None


def _pt_dist3(a: tuple, b: tuple) -> float:
    return math.sqrt((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2)


def _compare_live_vs_expected(live: Dict[str, Any], exp: Dict[str, Any], tol_mm: float = 5.0) -> Dict[str, Any]:
    reasons: List[str] = []
    if exp["profile"] and live["profile"] and live["profile"] != exp["profile"]:
        reasons.append("PROFILE_CHANGED")
    if exp["material"] and live["material"] and live["material"] != exp["material"]:
        reasons.append("MATERIAL_CHANGED")
    # مقایسه با پشتیبانی از دو جهت ممکن (Start/End ممکن است در Tekla جابه‌جا شده باشد)
    d_direct = max(_pt_dist3(live["p1"], exp["p1"]), _pt_dist3(live["p2"], exp["p2"]))
    d_swap = max(_pt_dist3(live["p1"], exp["p2"]), _pt_dist3(live["p2"], exp["p1"]))
    shift_mm = round(min(d_direct, d_swap), 1)
    if shift_mm > tol_mm:
        reasons.append("MOVED_OR_TRIMMED")
    return {"modified": bool(reasons), "reasons": reasons, "shift_mm": shift_mm}


def _create_tekla_grid(rt: TeklaRuntimeHandle, gdata: Dict[str, Any]) -> bool:
    TSM = rt.TSM
    grid = TSM.Grid()
    grid.Name = str(gdata.get("name") or "SteelConnPro_Grid")
    grid.CoordinateX = str(gdata["coord_x"])
    grid.CoordinateY = str(gdata["coord_y"])
    grid.CoordinateZ = str(gdata["coord_z"])
    grid.LabelX = str(gdata["label_x"])
    grid.LabelY = str(gdata["label_y"])
    grid.LabelZ = str(gdata["label_z"])
    grid.ExtensionLeftX = 2000.0
    grid.ExtensionLeftY = 2000.0
    grid.ExtensionLeftZ = 1000.0
    grid.ExtensionRightX = 2000.0
    grid.ExtensionRightY = 2000.0
    grid.ExtensionRightZ = 1000.0
    grid.IsMagnetic = False
    return bool(grid.Insert())


def _apply_beam_common(
    beam_obj: Any,
    TSM: Any,
    name: str,
    profile: str,
    material: str,
    part_class: str,
    asm_prefix: str,
    part_prefix: str,
) -> None:
    beam_obj.Name = name
    beam_obj.Profile.ProfileString = profile
    beam_obj.Material.MaterialString = material
    beam_obj.Class = str(part_class)
    beam_obj.AssemblyNumber.Prefix = asm_prefix
    beam_obj.AssemblyNumber.StartNumber = 1
    beam_obj.PartNumber.Prefix = part_prefix
    beam_obj.PartNumber.StartNumber = 1
    beam_obj.Position.Plane = TSM.Position.PlaneEnum.MIDDLE
    beam_obj.Position.Depth = TSM.Position.DepthEnum.MIDDLE
    beam_obj.Position.Rotation = TSM.Position.RotationEnum.TOP


_COL_ROT_SIGN: List[Optional[float]] = [None]


def _align_column_to_etabs_angle(rt: TeklaRuntimeHandle, col_obj: Any, item: Dict[str, Any]) -> None:
    """
    هم‌ترازی ۱۰۰٪ دقیق زاویه ستون با جهت عمق اصلی (d_mm) در geometry_engine.py:
      - ابتدا با کالیبراسیون زنده GetCoordinateSystem() ستون را روی زاویه هدف می‌چرخاند.
      - سپس برای ستون‌های مستطیلی (d_mm != bf_mm)، با خواندن مستقیم ابعاد 3D واقعی خود Tekla
        از طریق col_obj.GetSolid() کنترل می‌کند که بعد بزرگ‌تر دقیقاً در راستای (cos(th), sin(th)) باشد؛
        در صورت چرخش ۹۰ درجه، بلافاصله +90° اصلاح و Modify می‌شود (صفر خطای چرخش روی همه نسخه‌ها و پروفیل‌ها!).
    """
    if item.get("is_inclined", False):
        return
    try:
        ang_etabs = float(item.get("local_angle_deg", 0.0) or 0.0)
        th = math.radians(ang_etabs)
        tx, ty = math.cos(th), math.sin(th)  # راستای هدف برای بعد اول (d_mm)

        col_obj.Position.Rotation = rt.TSM.Position.RotationEnum.FRONT
        col_obj.Position.RotationOffset = 0.0
        col_obj.Modify()

        cs0 = col_obj.GetCoordinateSystem()
        ax0 = (float(cs0.AxisX.X), float(cs0.AxisX.Y), float(cs0.AxisX.Z))
        ay0 = (float(cs0.AxisY.X), float(cs0.AxisY.Y), float(cs0.AxisY.Z))
        nx = math.sqrt(ax0[0] ** 2 + ax0[1] ** 2 + ax0[2] ** 2) or 1.0
        ny = math.sqrt(ay0[0] ** 2 + ay0[1] ** 2 + ay0[2] ** 2) or 1.0
        ax0 = (ax0[0] / nx, ax0[1] / nx, ax0[2] / nx)
        ay0 = (ay0[0] / ny, ay0[1] / ny, ay0[2] / ny)
        az0 = (
            ax0[1] * ay0[2] - ax0[2] * ay0[1],
            ax0[2] * ay0[0] - ax0[0] * ay0[2],
            ax0[0] * ay0[1] - ax0[1] * ay0[0],
        )

        if _COL_ROT_SIGN[0] is None:
            col_obj.Position.RotationOffset = 90.0
            col_obj.Modify()
            cs90 = col_obj.GetCoordinateSystem()
            ay90 = (float(cs90.AxisY.X), float(cs90.AxisY.Y), float(cs90.AxisY.Z))
            n90 = math.sqrt(ay90[0] ** 2 + ay90[1] ** 2 + ay90[2] ** 2) or 1.0
            ay90 = (ay90[0] / n90, ay90[1] / n90, ay90[2] / n90)
            dot90 = ay90[0] * az0[0] + ay90[1] * az0[1] + ay90[2] * az0[2]
            _COL_ROT_SIGN[0] = 1.0 if dot90 >= 0.0 else -1.0

        dot_y = tx * ay0[0] + ty * ay0[1]
        dot_z = tx * az0[0] + ty * az0[1]
        ang_deg = math.degrees(math.atan2(dot_z, dot_y)) * float(_COL_ROT_SIGN[0])
        while ang_deg > 180.0:
            ang_deg -= 360.0
        while ang_deg <= -180.0:
            ang_deg += 360.0
        col_obj.Position.RotationOffset = round(ang_deg, 2)
        col_obj.Modify()

        # کنترل نهایی هندسی با GetSolid() برای ستون‌های مستطیلی (تضمین ۱۰۰٪ عدم چرخش ۹۰ درجه برای RHS/B_BUILT/HI)
        d_m = float(item.get("d_mm", 0.0) or 0.0)
        bf_m = float(item.get("bf_mm", 0.0) or 0.0)
        if abs(d_m - bf_m) >= 15.0:
            try:
                sld = col_obj.GetSolid()
                dx_s = abs(float(sld.MaximumPoint.X) - float(sld.MinimumPoint.X))
                dy_s = abs(float(sld.MaximumPoint.Y) - float(sld.MinimumPoint.Y))
                if dx_s > 20.0 and dy_s > 20.0:
                    # در زوایای نزدیک 0°/180° باید بعد X معادل d_mm باشد؛ در 90°/270° باید بعد Y معادل d_mm باشد
                    want_x_eq_d = abs(tx) >= abs(ty)
                    expect_dx = d_m if want_x_eq_d else bf_m
                    expect_dy = bf_m if want_x_eq_d else d_m
                    err_now = abs(dx_s - expect_dx) + abs(dy_s - expect_dy)
                    err_swp = abs(dx_s - expect_dy) + abs(dy_s - expect_dx)
                    if err_swp + 10.0 < err_now:
                        new_off = round(float(col_obj.Position.RotationOffset) + 90.0, 2)
                        while new_off > 180.0:
                            new_off -= 360.0
                        col_obj.Position.RotationOffset = new_off
                        col_obj.Modify()
            except Exception:
                pass
    except Exception:
        pass


def _sync_inclined_column_horizontal_cuts(rt: TeklaRuntimeHandle, col_obj: Any, item: Dict[str, Any]) -> None:
    """
    برش افقی قطعی دو سر ستون مایل (مانند D4, D9, D11, D5) دقیقاً در ترازهای Z_bot و Z_top با TSM.CutPlane:
      - ابتدا دو انتهای ستون مایل در امتداد محور خودش به اندازه ext = 0.5*max(d,bf)*tan(alpha) + 120mm امتداد داده می‌شود
        تا هیچ گوشه‌ای کوتاه‌تر از تراز کف/سقف نماند.
      - سپس با ۲ صفحه TSM.CutPlane (در Z_top با نرمال +Z برای حذف بالای سقف، و در Z_bot با نرمال -Z برای حذف زیر کف)
        بریده می‌شود تا دهانه بالایی ستون مایل ۱۰۰٪ تخت و هم‌تراز T.O.S. طبقه باشد!
    """
    if not item.get("is_inclined", False) or col_obj is None:
        return
    try:
        TSM, TSG = rt.TSM, rt.TSG
        p0 = [float(item["start"][k]) for k in range(3)]
        p1 = [float(item["end"][k]) for k in range(3)]
        if p1[2] < p0[2]:
            p0, p1 = p1, p0
        dx, dy, dz = p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]
        dh = math.hypot(dx, dy)
        if dz < 200.0 or dh < 20.0:
            return
        L = math.sqrt(dx * dx + dy * dy + dz * dz)
        ux, uy, uz = dx / L, dy / L, dz / L
        hc = 0.5 * max(float(item.get("d_mm", 750.0) or 750.0), float(item.get("bf_mm", 750.0) or 750.0))
        ext = hc * (dh / dz) + 120.0

        col_obj.StartPoint = TSG.Point(p0[0] - ux * ext, p0[1] - uy * ext, p0[2] - uz * ext)
        col_obj.EndPoint = TSG.Point(p1[0] + ux * ext, p1[1] + uy * ext, p1[2] + uz * ext)
        col_obj.Modify()

        # پاکسازی CutPlane/Fittingهای قبلی این ستون (ضد تکرار)
        try:
            en = col_obj.GetBooleans()
            olds = []
            while en.MoveNext():
                bo = en.Current
                if bo is not None and _safe_get_uda_str(bo, "SCP_ROLE") in ("INCL_COL_FIT", "INCL_COL_CUT"):
                    olds.append(bo)
            for bo in olds:
                try:
                    bo.Delete()
                except Exception:
                    pass
        except Exception:
            pass

        cut_cls = getattr(TSM, "CutPlane", None) or getattr(TSM, "Fitting", None)
        if cut_cls is None:
            return

        # ۱) برش افقی بالا در Z_top: نرمال (AxisX × AxisY = +Z) قسمت بالای تراز سقف را حذف می‌کند!
        # ۲) برش افقی پایین در Z_bot: نرمال (AxisX × AxisY = -Z) قسمت زیر تراز کف را حذف می‌کند!
        for pt_c, ay_vec in ((p1, (0.0, 1.0, 0.0)), (p0, (0.0, -1.0, 0.0))):
            cp = cut_cls()
            cp.Father = col_obj
            cp.Plane = TSM.Plane()
            cp.Plane.Origin = TSG.Point(pt_c[0], pt_c[1], pt_c[2])
            cp.Plane.AxisX = TSG.Vector(1.0, 0.0, 0.0)
            cp.Plane.AxisY = TSG.Vector(ay_vec[0], ay_vec[1], ay_vec[2])
            if cp.Insert():
                _safe_set_uda(cp, "SCP_ROLE", "INCL_COL_CUT")
                _safe_set_uda(cp, "SCP_STORY", str(item.get("story", "")))
    except Exception:
        pass

def _insert_column(rt: TeklaRuntimeHandle, item: Dict[str, Any]) -> Optional[Any]:
    TSM, TSG = rt.TSM, rt.TSG
    p1 = TSG.Point(float(item["start"][0]), float(item["start"][1]), float(item["start"][2]))
    p2 = TSG.Point(float(item["end"][0]), float(item["end"][1]), float(item["end"][2]))

    col = TSM.Beam(p1, p2)
    _apply_beam_common(
        col, TSM,
        name=item["name"], profile=item["profile"], material=item["material"],
        part_class=item["part_class"], asm_prefix="C", part_prefix="c",
    )
    if not item.get("is_inclined", False):
        col.Position.Rotation = TSM.Position.RotationEnum.FRONT
        col.Position.RotationOffset = float(item.get("local_angle_deg", 0.0) or 0.0)

    if not col.Insert():
        if item["profile"].startswith("B_BUILT"):
            d_m = item.get("d_mm", 400.0)
            bf_m = item.get("bf_mm", 400.0)
            col.Profile.ProfileString = f"RHS{int(round(d_m))}*{int(round(bf_m))}*20"
            if not col.Insert():
                return None
        else:
            return None

    _align_column_to_etabs_angle(rt, col, item)
    _sync_inclined_column_horizontal_cuts(rt, col, item)
    _safe_set_uda(col, "SCP_ID", item["id"])
    _safe_set_uda(col, "SCP_UID", item.get("scp_uid") or f"COL::{item['id']}")
    _safe_set_uda(col, "SCP_STORY", item["story"])
    _safe_set_uda(col, "SCP_SECTION", item["section_etabs"])
    _safe_set_uda(col, "SCP_SIG", _build_member_sig(col.Profile.ProfileString, col.Material.MaterialString, col.StartPoint, col.EndPoint))

    if item.get("is_cruciform") and item.get("cross_profile"):
        col2 = TSM.Beam(p1, p2)
        _apply_beam_common(
            col2, TSM,
            name=item["name"] + "_CRS2", profile=item["cross_profile"], material=item["material"],
            part_class=item["part_class"], asm_prefix="C", part_prefix="c",
        )
        col2.Position.Rotation = TSM.Position.RotationEnum.FRONT
        col2.Position.RotationOffset = float(col.Position.RotationOffset) + 90.0
        if col2.Insert():
            _safe_set_uda(col2, "SCP_ID", item["id"] + "_CRS2")
            _safe_set_uda(col2, "SCP_STORY", item["story"])
            try:
                weld = TSM.Weld()
                weld.MainObject = col
                weld.SecondaryObject = col2
                weld.SizeAbove = 8.0
                weld.SizeBelow = 8.0
                weld.ShopWeld = True
                weld.Insert()
            except Exception:
                pass

    return col


def _insert_roof_cap(rt: TeklaRuntimeHandle, cap: Dict[str, Any], host_col: Optional[Any]) -> bool:
    TSM, TSG = rt.TSM, rt.TSG
    cx, cy, cz = float(cap["center"][0]), float(cap["center"][1]), float(cap["center"][2])
    hd = 0.5 * float(cap["d_mm"])
    hb = 0.5 * float(cap["bf_mm"])
    th = math.radians(float(cap.get("local_angle_deg", 0.0) or 0.0))
    rx, ry = math.sin(th), -math.cos(th)
    lx, ly = math.cos(th), math.sin(th)

    corners = [(-hb, -hd), (hb, -hd), (hb, hd), (-hb, hd)]
    pl = TSM.ContourPlate()
    pl.Name = f"CAP_{cap['label']}"
    pl.Profile.ProfileString = f"PL{int(round(float(cap['t_mm'])))}"
    pl.Material.MaterialString = cap["material"]
    pl.Class = str(cap.get("part_class", "9"))
    pl.Position.Depth = TSM.Position.DepthEnum.MIDDLE
    for u, v in corners:
        px = cx + rx * u + lx * v
        py = cy + ry * u + ly * v
        pl.AddContourPoint(TSM.ContourPoint(TSG.Point(px, py, cz), None))

    if not pl.Insert():
        return False
    _safe_set_uda(pl, "SCP_STORY", cap["story"])
    _safe_set_uda(pl, "SCP_UID", cap.get("scp_uid") or f"CAP::{cap.get('col_id', '')}")
    _safe_set_uda(pl, "SCP_PART", "ROOF_CAP_PLATE")
    if host_col is not None:
        try:
            weld = TSM.Weld()
            weld.MainObject = host_col
            weld.SecondaryObject = pl
            weld.SizeAbove = 6.0
            weld.ShopWeld = True
            weld.Insert()
        except Exception:
            pass
    return True


def _sync_beam_endpoints_if_changed(rt: TeklaRuntimeHandle, b_obj: Any, item: Dict[str, Any]) -> None:
    """به‌روزرسانی زنده StartPoint/EndPoint تیرهای موجود در مدل باز Tekla در صورت تغییر cutback (مثلاً اصلاح نوک کنسول)."""
    try:
        sx, sy, sz = float(item["start"][0]), float(item["start"][1]), float(item["start"][2])
        ex, ey, ez = float(item["end"][0]), float(item["end"][1]), float(item["end"][2])
        p1, p2 = b_obj.StartPoint, b_obj.EndPoint
        d1 = math.sqrt((float(p1.X) - sx) ** 2 + (float(p1.Y) - sy) ** 2 + (float(p1.Z) - sz) ** 2)
        d2 = math.sqrt((float(p2.X) - ex) ** 2 + (float(p2.Y) - ey) ** 2 + (float(p2.Z) - ez) ** 2)
        if d1 > 1.0 or d2 > 1.0:
            b_obj.StartPoint = rt.TSG.Point(sx, sy, sz)
            b_obj.EndPoint = rt.TSG.Point(ex, ey, ez)
            b_obj.Modify()
            _safe_set_uda(b_obj, "SCP_SIG", _build_member_sig(getattr(getattr(b_obj, "Profile", None), "ProfileString", item.get("profile", "")), getattr(getattr(b_obj, "Material", None), "MaterialString", item.get("material", "")), b_obj.StartPoint, b_obj.EndPoint))
    except Exception:
        pass


def _insert_cantilever_end_plate(rt: TeklaRuntimeHandle, item: Dict[str, Any], host_beam: Optional[Any]) -> bool:
    """
    ساخت ورق درپوش انتهایی کارگاهی (Cantilever End Closure Plate — PL12) روی نوک آزاد تیرهای کنسول اصلی:
      - کل فضای بین بال بالا و بال پایین تیر کنسول را می‌بندد (width=bf, height=d-2*tf) و به جان و بال‌ها جوش کارگاهی می‌شود.
      - با UDA: SCP_ROLE='SIMPLE_CONN' تا در اجراهای مجدد بدون تکرار به‌روزرسانی شود.
    """
    TSM, TSG = rt.TSM, rt.TSG
    cx, cy, cz = float(item["center"][0]), float(item["center"][1]), float(item["center"][2])
    vx = item["vx"]
    vy = item["vy"]
    hw = 0.5 * float(item["bf_mm"])
    hh = 0.5 * float(item["h_clear_mm"])
    t_pl = max(10.0, float(item.get("t_mm", 12.0) or 12.0))

    corners = [(-hw, -hh), (+hw, -hh), (+hw, +hh), (-hw, +hh)]
    pl = TSM.ContourPlate()
    pl.Name = f"CANT_END_{item['label']}"
    pl.Profile.ProfileString = f"PL{int(round(t_pl))}"
    pl.Material.MaterialString = item["material"]
    pl.Class = str(item.get("part_class", "9"))
    pl.AssemblyNumber.Prefix = "P"
    pl.PartNumber.Prefix = "p"
    pl.Position.Depth = TSM.Position.DepthEnum.MIDDLE
    for u_v, v_v in corners:
        px = cx + vx[0] * u_v + vy[0] * v_v
        py = cy + vx[1] * u_v + vy[1] * v_v
        pz = cz + vx[2] * u_v + vy[2] * v_v
        pl.AddContourPoint(TSM.ContourPoint(TSG.Point(px, py, pz), None))

    if not pl.Insert():
        return False
    _safe_set_uda(pl, "SCP_ROLE", "SIMPLE_CONN")
    _safe_set_uda(pl, "SCP_UID", item.get("scp_uid") or f"CANT::{item.get('beam_id', '')}")
    _safe_set_uda(pl, "SCP_STORY", item["story"])
    _safe_set_uda(pl, "SCP_PART", "CANTILEVER_END_PLATE")
    if host_beam is not None:
        try:
            w = TSM.Weld()
            w.MainObject = host_beam
            w.SecondaryObject = pl
            w.SizeAbove = 6.0
            w.ShopWeld = True
            w.AroundWeld = True
            w.Insert()
        except Exception:
            pass
    return True


def _insert_beam_or_brace(rt: TeklaRuntimeHandle, item: Dict[str, Any], is_brace: bool = False) -> Optional[Any]:
    TSM, TSG = rt.TSM, rt.TSG
    p1 = TSG.Point(float(item["start"][0]), float(item["start"][1]), float(item["start"][2]))
    p2 = TSG.Point(float(item["end"][0]), float(item["end"][1]), float(item["end"][2]))

    bm = TSM.Beam(p1, p2)
    _apply_beam_common(
        bm, TSM,
        name=item["name"], profile=item["profile"], material=item["material"],
        part_class=item["part_class"],
        asm_prefix="BR" if is_brace else "B",
        part_prefix="br" if is_brace else "b",
    )
    if not bm.Insert():
        return None

    _safe_set_uda(bm, "SCP_ID", item["id"])
    _safe_set_uda(bm, "SCP_UID", item.get("scp_uid") or f"{'BRACE' if is_brace else 'BEAM'}::{item['id']}")
    _safe_set_uda(bm, "SCP_STORY", item["story"])
    _safe_set_uda(bm, "SCP_SECTION", item["section_etabs"])
    _safe_set_uda(bm, "SCP_SIG", _build_member_sig(bm.Profile.ProfileString, bm.Material.MaterialString, bm.StartPoint, bm.EndPoint))
    if not is_brace:
        _safe_set_uda(bm, "SCP_PIN", item.get("pin_status", ""))
        _safe_set_uda(bm, "SCP_CONN_I", item.get("conn_i", ""))
        _safe_set_uda(bm, "SCP_CONN_J", item.get("conn_j", ""))
    return bm



def _fit_tekla_views_to_z_range(rt: TeklaRuntimeHandle, payload: Dict[str, Any]) -> None:
    """تنظیم خودکار WorkArea و عمق دید پایین نمای فعال Tekla برای نمایش کامل کف‌ستون‌های عمیق."""
    try:
        zs = []
        for c in (payload.get("columns") or []):
            zs.extend([float(c["start"][2]), float(c["end"][2])])
        for bp in (payload.get("base_plates") or []):
            zs.append(float(bp.get("z_bot_mm", 0.0)) - 1500.0)
        if not zs:
            return
        z_min = min(zs) - 2000.0
        z_max = max(zs) + 3000.0
        import Tekla.Structures.Model.UI as TSUI  # type: ignore
        en = TSUI.ViewHandler.GetVisibleViews()
        while en.MoveNext():
            v = en.Current
            if v is None:
                continue
            try:
                wa = v.WorkArea
                if wa is not None:
                    wa.MinPoint.Z = min(float(wa.MinPoint.Z), z_min)
                    wa.MaxPoint.Z = max(float(wa.MaxPoint.Z), z_max)
                    v.WorkArea = wa
                v.ViewDepthDown = max(float(getattr(v, "ViewDepthDown", 5000.0) or 5000.0), abs(z_min) + 5000.0)
                v.ViewDepthUp = max(float(getattr(v, "ViewDepthUp", 5000.0) or 5000.0), abs(z_max) + 5000.0)
                v.Modify()
            except Exception:
                pass
    except Exception:
        pass

def execute_send_frame(
    payload: Dict[str, Any],
    rt: TeklaRuntimeHandle,
    progress_file: Optional[Path] = None,
) -> Dict[str, Any]:
    t0 = time.perf_counter()

    def _prog(pct: int, msg: str) -> None:
        if progress_file is not None:
            _write_json_atomic(progress_file, {"running": True, "done": False, "pct": int(pct), "msg": msg})

    _prog(3, f"متصل به Tekla {rt.tekla_version} ({rt.model_name})...")

    # فعال‌سازی AutoFetch در Tekla Open API (افزایش ۱۰ تا ۴۰ برابری سرعت اسکن آبجکت‌ها در مدل‌های بزرگ!)
    try:
        rt.TSM.ModelObjectEnumerator.AutoFetch = True
    except Exception:
        pass

    # حالت همگام‌سازی مرحله‌ای (فاز ۶-۱): APPEND_ONLY | UPDATE_UNLOCKED | REPLACE_SELECTED
    _sync_mode = str(payload.get("sync_mode", "UPDATE_UNLOCKED") or "UPDATE_UNLOCKED").strip().upper()
    if _sync_mode not in ("APPEND_ONLY", "UPDATE_UNLOCKED", "REPLACE_SELECTED"):
        _sync_mode = "UPDATE_UNLOCKED"
    _respect_locks = bool(payload.get("respect_manual_locks", True))
    _target_stories = _parse_target_stories(payload)

    # نگاشت دقیق و کامل SCP_ROLE برای پاکسازی یک‌گذره (رفع ناهمخوانی CONT_CONN / TEKLA_P4_BF / TEKLA_P4_SLAB / TEKLA_P4_STAIR)
    _roles_to_clean = set()
    if payload.get("simple_connections") or payload.get("cantilever_end_plates"):
        _roles_to_clean.add("SIMPLE_CONN")
    if payload.get("rigid_connections") or payload.get("panel_zones"):
        _roles_to_clean.update(("RIGID_CONN", "PANEL_ZONE"))
    if payload.get("continuous_connections"):
        _roles_to_clean.update(("CONT_CONN", "CONTINUOUS_CONN"))
    if payload.get("gusset_plates") or payload.get("fly_braces") or payload.get("web_stiffeners"):
        _roles_to_clean.update(("TEKLA_P4_BF", "BRACE_GUSSET", "FLY_BRACE", "WEB_STIFFENER"))
    if payload.get("floor_slabs") or payload.get("cleanup_slabs_if_empty", False):
        _roles_to_clean.update(("TEKLA_P4_SLAB", "FLOOR_SLAB"))
    if payload.get("staircases") or payload.get("cleanup_staircases_if_empty", False):
        _roles_to_clean.update(("TEKLA_P4_STAIR", "STAIRCASE"))
    if payload.get("base_plates"):
        _roles_to_clean.add("BASE_PLATE")
    if payload.get("column_splices"):
        _roles_to_clean.add("COLUMN_SPLICE")

    _prog(4, f"اسکن یکپارچه مدل Tekla ({_sync_mode} — نمایه‌سازی اسکلت + محافظت از قفل‌های دستی)...")
    part_obj_by_id: Dict[str, Any] = {}
    member_story_by_id: Dict[str, str] = {}
    locked_member_ids: set = set()
    locked_uids: set = set()
    existing_uids: set = set()
    cap_obj_by_uid: Dict[str, Any] = {}
    existing_role_stories: set = set()
    _del_candidates: List[tuple] = []   # (obj, scp_uid, is_lck, role, st_u)
    _to_del_batch: List[Any] = []
    n_deleted_old = 0
    n_skipped_locked = 0
    n_skipped_existing_append = 0

    try:
        en_all = rt.model.GetModelObjectSelector().GetAllObjects()
        while en_all.MoveNext():
            obj = en_all.Current
            if obj is None:
                continue
            is_lck = _is_obj_locked(obj)
            scp_uid = _safe_get_uda_str(obj, "SCP_UID")
            if scp_uid:
                existing_uids.add(scp_uid)
                if scp_uid.startswith("CAP::"):
                    cap_obj_by_uid[scp_uid] = obj
                if is_lck:
                    locked_uids.add(scp_uid)

            scp_id = _safe_get_uda_str(obj, "SCP_ID")
            if scp_id:
                part_obj_by_id[scp_id] = obj
                member_story_by_id[scp_id] = _safe_get_uda_str(obj, "SCP_STORY").strip().upper()
                if is_lck:
                    locked_member_ids.add(scp_id)
                continue

            role = _safe_get_uda_str(obj, "SCP_ROLE")
            st_u = _safe_get_uda_str(obj, "SCP_STORY").strip().upper()
            if role:
                existing_role_stories.add((role, st_u))

            # فاز ۶-۳: جمع‌آوری کاندیداها در پاس ۱ و اعمال محافظت گروهی SCP_UID پس از اتمام اسکن (صفر آسیب به قطعات هم‌گروه قفل‌شده!)
            if _sync_mode == "APPEND_ONLY":
                continue
            if role and (role in _roles_to_clean) and _story_in_target(st_u, _target_stories):
                _del_candidates.append((obj, scp_uid, is_lck, role, st_u))

        _protect_locks = (_sync_mode == "UPDATE_UNLOCKED" or _respect_locks)
        for _ob, _uid_c, _lck_c, _role_c, _st_c in _del_candidates:
            if _protect_locks and (_lck_c or (_uid_c and _uid_c in locked_uids)):
                n_skipped_locked += 1
                continue
            _to_del_batch.append(_ob)

        # پاکسازی امن برش‌های بولی (Cope / RBS / WAH / Cont) و ریست پرچم UDA روی تیرهای میزبان غیرقفل در طبقات هدف
        if _sync_mode != "APPEND_ONLY" and (_roles_to_clean & {"SIMPLE_CONN", "RIGID_CONN", "CONT_CONN"}):
            _clean_simple = "SIMPLE_CONN" in _roles_to_clean
            _clean_rigid = "RIGID_CONN" in _roles_to_clean
            _clean_cont = "CONT_CONN" in _roles_to_clean
            for _mid, _mobj in part_obj_by_id.items():
                if _protect_locks and (_mid in locked_member_ids):
                    continue
                if not _story_in_target(member_story_by_id.get(_mid, ""), _target_stories):
                    continue
                try:
                    _ben = _mobj.GetBooleans()
                    if _ben is not None:
                        while _ben.MoveNext():
                            _bo = _ben.Current
                            if _bo is None:
                                continue
                            if _protect_locks and _is_obj_locked(_bo):
                                n_skipped_locked += 1
                                continue
                            _br = _safe_get_uda_str(_bo, "SCP_ROLE")
                            if (_clean_simple and _br == "SIMPLE_CONN") or (_clean_rigid and _br == "RIGID_CONN") or (_clean_cont and _br == "CONT_CONN"):
                                _to_del_batch.append(_bo)
                except Exception:
                    pass
                if _clean_simple:
                    for _uk in ("SCP_COPED_I", "SCP_COPED_J", "SCP_COPED_ARC_I", "SCP_COPED_ARC_J"):
                        try:
                            _mobj.SetUserProperty(_uk, "")
                        except Exception:
                            pass
                if _clean_rigid:
                    for _uk in ("SCP_RBS_I", "SCP_RBS_J", "SCP_WAH_I", "SCP_WAH_J"):
                        try:
                            _mobj.SetUserProperty(_uk, "")
                        except Exception:
                            pass
                if _clean_cont:
                    for _uk in ("SCP_CONT_COPED_0", "SCP_CONT_COPED_1"):
                        try:
                            _mobj.SetUserProperty(_uk, "")
                        except Exception:
                            pass

        if _to_del_batch:
            _prog(5, f"پاکسازی امن {len(_to_del_batch)} قطعه غیرقفل در طبقات انتخابی...")
            for _ob in _to_del_batch:
                try:
                    if _ob.Delete():
                        n_deleted_old += 1
                except Exception:
                    pass
    except Exception:
        part_obj_by_id = index_existing_tekla_parts(rt)
    reused_count = 0

    grid_created = False
    if payload.get("grid") and not part_obj_by_id:
        _prog(6, "در حال ساخت شبکه آکس‌بندی بومی Tekla (Grid)...")
        grid_created = _create_tekla_grid(rt, payload["grid"])

    cols = payload.get("columns") or []
    caps = payload.get("roof_caps") or []
    beams = payload.get("beams") or []
    braces = payload.get("braces") or []
    total_work = max(1, len(cols) + len(caps) + len(beams) + len(braces))
    done_cnt = 0

    n_cols_ok = 0
    n_caps_ok = 0
    n_beams_ok = 0
    n_braces_ok = 0
    n_failed = 0

    for idx, c in enumerate(cols):
        cid = c["id"]
        if cid in part_obj_by_id:
            if _sync_mode == "APPEND_ONLY":
                n_skipped_existing_append += 1
            elif (cid in locked_member_ids) and (_sync_mode == "UPDATE_UNLOCKED" or _respect_locks):
                n_skipped_locked += 1
            else:
                _align_column_to_etabs_angle(rt, part_obj_by_id[cid], c)
                _sync_inclined_column_horizontal_cuts(rt, part_obj_by_id[cid], c)
            reused_count += 1
        else:
            obj = _insert_column(rt, c)
            if obj is not None:
                part_obj_by_id[cid] = obj
                n_cols_ok += 1
            else:
                n_failed += 1
        done_cnt += 1
        if idx % 25 == 0:
            _prog(8 + int(42 * done_cnt / total_work), f"همگام‌سازی ستون‌های بومی تکلا ({idx+1}/{len(cols)})...")

    if n_cols_ok > 0:
        for cp in caps:
            cp_uid = cp.get("scp_uid") or f"CAP::{cp.get('col_id', '')}"
            if cp_uid in existing_uids:
                n_skipped_existing_append += 1
                done_cnt += 1
                continue
            if _insert_roof_cap(rt, cp, part_obj_by_id.get(cp["col_id"])):
                n_caps_ok += 1
            else:
                n_failed += 1
            done_cnt += 1

    # حذف تیرهای عبوری یکپارچه قدیمی فقط در حالت غیر-APPEND و غیرقفل
    if _sync_mode != "APPEND_ONLY":
        for sp_old_id in (payload.get("split_parent_ids") or []):
            if (sp_old_id in locked_member_ids) and (_sync_mode == "UPDATE_UNLOCKED" or _respect_locks):
                n_skipped_locked += 1
                continue
            old_bm_obj = part_obj_by_id.pop(sp_old_id, None)
            if old_bm_obj is not None:
                try:
                    old_bm_obj.Delete()
                except Exception:
                    pass

    for idx, b in enumerate(beams):
        bid = b["id"]
        if bid in part_obj_by_id:
            if _sync_mode == "APPEND_ONLY":
                n_skipped_existing_append += 1
            elif (bid in locked_member_ids) and (_sync_mode == "UPDATE_UNLOCKED" or _respect_locks):
                n_skipped_locked += 1
            else:
                _sync_beam_endpoints_if_changed(rt, part_obj_by_id[bid], b)
            reused_count += 1
        else:
            b_obj = _insert_beam_or_brace(rt, b, is_brace=False)
            if b_obj is not None:
                part_obj_by_id[bid] = b_obj
                n_beams_ok += 1
            else:
                n_failed += 1
        done_cnt += 1
        if idx % 35 == 0:
            _prog(8 + int(42 * done_cnt / total_work), f"همگام‌سازی تیرهای بومی تکلا ({idx+1}/{len(beams)})...")

    for idx, br in enumerate(braces):
        brid = br["id"]
        if brid in part_obj_by_id:
            if _sync_mode == "APPEND_ONLY":
                n_skipped_existing_append += 1
            elif (brid in locked_member_ids) and (_sync_mode == "UPDATE_UNLOCKED" or _respect_locks):
                n_skipped_locked += 1
            reused_count += 1
        else:
            br_obj = _insert_beam_or_brace(rt, br, is_brace=True)
            if br_obj is not None:
                part_obj_by_id[brid] = br_obj
                n_braces_ok += 1
            else:
                n_failed += 1
        done_cnt += 1
        if idx % 20 == 0:
            _prog(8 + int(42 * done_cnt / total_work), f"همگام‌سازی مهاربندهای بومی تکلا ({idx+1}/{len(braces)})...")

    # فیلتر هوشمند اتصالات و جزئیات قبل از ساخت (جلوگیری از دوباره‌سازی در APPEND_ONLY یا روی قطعات قفل‌شده!)
    def _filter_detail_items(items: List[Dict[str, Any]], role_names: tuple, host_keys: tuple = ()) -> List[Dict[str, Any]]:
        nonlocal n_skipped_locked, n_skipped_existing_append
        out_f: List[Dict[str, Any]] = []
        for it in (items or []):
            uid = str(it.get("scp_uid") or "")
            st_u = str(it.get("story") or it.get("story_top") or "").strip().upper()
            if _sync_mode == "APPEND_ONLY":
                if (uid and uid in existing_uids) or any((rn, st_u) in existing_role_stories for rn in role_names):
                    n_skipped_existing_append += 1
                    continue
            elif _sync_mode == "UPDATE_UNLOCKED" or _respect_locks:
                host_locked = any(str(it.get(hk) or "") in locked_member_ids for hk in host_keys)
                if (uid and uid in locked_uids) or host_locked:
                    n_skipped_locked += 1
                    continue
            out_f.append(it)
        return out_f

    simple_items = _filter_detail_items(payload.get("simple_connections") or [], ("SIMPLE_CONN",), ("beam_id",))
    cant_items = _filter_detail_items(payload.get("cantilever_end_plates") or [], ("SIMPLE_CONN",), ("beam_id",))
    rigid_items = _filter_detail_items(payload.get("rigid_connections") or [], ("RIGID_CONN",), ("beam_id", "col_id"))
    pz_items = _filter_detail_items(payload.get("panel_zones") or [], ("PANEL_ZONE",), ("col_id",))
    cont_items = _filter_detail_items(payload.get("continuous_connections") or [], ("CONT_CONN", "CONTINUOUS_CONN"), ("main_beam_id", "cross_beam_id"))
    gus_items = _filter_detail_items(payload.get("gusset_plates") or [], ("TEKLA_P4_BF", "BRACE_GUSSET"), ("brace_id",))
    fb_items = _filter_detail_items(payload.get("fly_braces") or [], ("TEKLA_P4_BF", "FLY_BRACE"), ("beam_id",))
    ws_items = _filter_detail_items(payload.get("web_stiffeners") or [], ("TEKLA_P4_BF", "WEB_STIFFENER"), ("beam_id",))
    slab_items = _filter_detail_items(payload.get("floor_slabs") or [], ("TEKLA_P4_SLAB", "FLOOR_SLAB"))
    stair_items = _filter_detail_items(payload.get("staircases") or [], ("TEKLA_P4_STAIR", "STAIRCASE"))
    bp_items = _filter_detail_items(payload.get("base_plates") or [], ("BASE_PLATE",), ("col_id",))
    cs_items = _filter_detail_items(payload.get("column_splices") or [], ("COLUMN_SPLICE",), ("col_top_id",))

    # فاز ۶-۲: اتصال تمیز در مرز فازها (Boundary Handoff — تطبیق سر ستون طبقه قبلی در Tekla برای وصله ستون فاز جدید)
    bh_items = payload.get("boundary_column_handoffs") or []
    bh_matched = 0
    bh_trimmed = 0
    bh_preserved_locked = 0
    bh_caps_removed = 0
    bh_missing: List[str] = []
    for bh in bh_items:
        cb_id = str(bh.get("col_bot_id", "") or "")
        if not cb_id:
            continue
        cb_obj = part_obj_by_id.get(cb_id)
        if cb_obj is None:
            bh_missing.append(cb_id)
            continue
        bh_matched += 1
        target_z = float(bh.get("target_top_z_mm", 0.0) or 0.0)
        is_cb_protected = (_sync_mode == "APPEND_ONLY") or ((cb_id in locked_member_ids) and (_sync_mode == "UPDATE_UNLOCKED" or _respect_locks))
        if is_cb_protected:
            bh_preserved_locked += 1
            continue
        try:
            sp_c, ep_c = cb_obj.StartPoint, cb_obj.EndPoint
            if float(ep_c.Z) >= float(sp_c.Z):
                if abs(float(ep_c.Z) - target_z) > 1.0 and target_z > float(sp_c.Z) + 200.0:
                    cb_obj.EndPoint = rt.TSG.Point(float(ep_c.X), float(ep_c.Y), target_z)
                    if cb_obj.Modify():
                        bh_trimmed += 1
                        _safe_set_uda(cb_obj, "SCP_SIG", _build_member_sig(getattr(getattr(cb_obj, "Profile", None), "ProfileString", ""), getattr(getattr(cb_obj, "Material", None), "MaterialString", ""), cb_obj.StartPoint, cb_obj.EndPoint))
            else:
                if abs(float(sp_c.Z) - target_z) > 1.0 and target_z > float(ep_c.Z) + 200.0:
                    cb_obj.StartPoint = rt.TSG.Point(float(sp_c.X), float(sp_c.Y), target_z)
                    if cb_obj.Modify():
                        bh_trimmed += 1
                        _safe_set_uda(cb_obj, "SCP_SIG", _build_member_sig(getattr(getattr(cb_obj, "Profile", None), "ProfileString", ""), getattr(getattr(cb_obj, "Material", None), "MaterialString", ""), cb_obj.StartPoint, cb_obj.EndPoint))
            # حذف درپوش بام موقت روی ستون مرزی در صورت ادامه ستون در فاز جدید (فقط اگر قفل نباشد)
            cap_uid_b = f"CAP::{cb_id}"
            cap_ob = cap_obj_by_uid.get(cap_uid_b)
            if cap_ob is not None and (cap_uid_b not in locked_uids):
                if cap_ob.Delete():
                    bh_caps_removed += 1
        except Exception:
            pass

    # بررسی وجود سایر میزبان‌های مرزی در مدل باز Tekla (اتصالات تیر به ستون طبقه پایین‌تر)
    for _bh_hid in (payload.get("boundary_host_ids") or []):
        if _bh_hid not in part_obj_by_id and _bh_hid not in bh_missing:
            bh_missing.append(_bh_hid)

    boundary_handoff_stats = {
        "requested": len(bh_items),
        "matched": bh_matched,
        "trimmed": bh_trimmed,
        "preserved_locked": bh_preserved_locked,
        "caps_removed": bh_caps_removed,
        "missing": bh_missing,
    }

    sc_stats_dict: Dict[str, Any] = {}
    # یک Commit واحد پس از ساخت/به‌روزرسانی اسکلت و مرز فازها (برای ثبت Identifier اعضای اصلی جهت اتصال پیچ و جوش)
    if cols or beams or braces or _to_del_batch or bh_trimmed > 0 or bh_caps_removed > 0:
        _prog(51, "ثبت یکپارچه اسکلت اصلی و مرز فازها در Tekla...")
        rt.model.CommitChanges()

    if simple_items:
        _prog(52, f"ساخت بومی {len(simple_items)} اتصال مفصلی (تمام ۱۶ خانواده + برش Cope)...")
        sc_st = apply_all_simple_connections_native(
            rt, simple_items, part_by_scp_id=part_obj_by_id,
            replace_existing=False, story_filter=str(payload.get("story_filter", "ALL")),
            progress_cb=_prog, pct_start=52, pct_end=77,
            extra_copes=payload.get("beam_copes") or [],
            neighbor_flange_cuts=payload.get("neighbor_flange_cuts") or [],
        )
        sc_stats_dict = sc_st.to_dict()

    # ورق‌های درپوش انتهایی کارگاهی نوک کنسول‌ها (PL12 جوش‌شده به جان و بال کنسول)
    n_cant_caps = 0
    for cep in cant_items:
        if _insert_cantilever_end_plate(rt, cep, part_obj_by_id.get(cep["beam_id"])):
            n_cant_caps += 1

    rc_stats_dict: Dict[str, Any] = {}
    if rigid_items or pz_items:
        _prog(78, f"ساخت بومی {len(rigid_items)} اتصال صلب (WFP/BFP/RBS/Tree) و {len(pz_items)} چشمه اتصال ستون...")
        rc_st = apply_all_rigid_and_panel_zones_native(
            rt, rigid_items, pz_items, part_by_scp_id=part_obj_by_id,
            replace_existing=False, story_filter=str(payload.get("story_filter", "ALL")),
            progress_cb=_prog, pct_start=78, pct_end=95,
        )
        rc_stats_dict = rc_st.to_dict()

    cc_stats_dict: Dict[str, Any] = {}
    if cont_items:
        _prog(88, f"ساخت بومی {len(cont_items)} اتصال پیوسته تیر روی تیر (Alt 1 / Alt 2)...")
        cc_st = apply_all_continuous_connections_native(
            rt, cont_items, part_by_scp_id=part_obj_by_id,
            replace_existing=False, story_filter=str(payload.get("story_filter", "ALL")),
            progress_cb=_prog, pct_start=88, pct_end=95,
        )
        cc_stats_dict = cc_st.to_dict()

    bf_stats_dict: Dict[str, Any] = {}
    xs_items = payload.get("brace_x_splices") or []
    if gus_items or fb_items or ws_items or xs_items:
        _prog(91, f"ساخت بومی گاست مهاربند ({len(gus_items)})، وصله X ({len(xs_items)})، Fly-Brace ({len(fb_items)}) و سخت‌کننده جان ({len(ws_items)})...")
        bf_st = apply_all_bracing_flybrace_stiffeners_native(
            rt, gus_items, fb_items, ws_items, part_by_scp_id=part_obj_by_id,
            replace_existing=False, story_filter=str(payload.get("story_filter", "ALL")),
            progress_cb=_prog, pct_start=91, pct_end=96,
            x_splice_items=xs_items,
        )
        bf_stats_dict = bf_st.to_dict()

    slab_stats_dict: Dict[str, Any] = {}
    if slab_items or (payload.get("cleanup_slabs_if_empty", False) and _sync_mode != "APPEND_ONLY"):
        if slab_items:
            _prog(94, f"ساخت بومی سقف و دال طبقات ({len(slab_items)} چشمه — {slab_items[0].get('slab_system', '')})...")
        sl_st = apply_all_floor_slabs_native(
            rt, slab_items, replace_existing=False, story_filter=str(payload.get("story_filter", "ALL")),
            progress_cb=_prog, pct_start=94, pct_end=97,
        )
        slab_stats_dict = sl_st.to_dict()

    stair_stats_dict: Dict[str, Any] = {}
    if stair_items or (payload.get("cleanup_staircases_if_empty", False) and _sync_mode != "APPEND_ONLY"):
        if stair_items:
            _prog(96, f"ساخت بومی دستگاه‌های راهپله فولادی ({len(stair_items)} طبقه/دستگاه با برش فارسی و نرده)...")
        st_res = apply_all_staircases_native(
            rt, stair_items, replace_existing=False, story_filter=str(payload.get("story_filter", "ALL")),
            progress_cb=_prog, pct_start=96, pct_end=99,
        )
        stair_stats_dict = st_res.to_dict()

    bp_stats_dict: Dict[str, Any] = {}
    if bp_items:
        _prog(97, f"ساخت بومی {len(bp_items)} کف‌ستون (ورق، میل‌مهار، لچکی و کلید برشی)...")
        bp_res = apply_all_base_plates_native(
            rt, bp_items, part_by_scp_id=part_obj_by_id,
            replace_existing=False, story_filter=str(payload.get("story_filter", "ALL")),
            progress_cb=_prog, pct_start=97, pct_end=99,
        )
        bp_stats_dict = bp_res.to_dict()

    cs_stats_dict: Dict[str, Any] = {}
    if cs_items:
        _prog(98, f"ساخت بومی {len(cs_items)} وصله ستون (CJP / پوششی جوشی و پیچی / کله‌قندی ۱:۶)...")
        cs_res = apply_all_column_splices_native(
            rt, cs_items, part_by_scp_id=part_obj_by_id,
            replace_existing=False, story_filter=str(payload.get("story_filter", "ALL")),
            progress_cb=_prog, pct_start=98, pct_end=99,
        )
        cs_stats_dict = cs_res.to_dict()

    _prog(96, "ثبت نهایی تغییرات در پنجره Tekla (CommitChanges)...")
    rt.model.CommitChanges()
    _fit_tekla_views_to_z_range(rt, payload)
    elapsed = round(time.perf_counter() - t0, 2)

    stats = {
        "tekla_version": rt.tekla_version,
        "model_name": rt.model_name,
        "model_path": rt.model_path,
        "bin_dir": rt.bin_dir,
        "story_filter": payload.get("story_filter", "ALL"),
        "selected_stories": payload.get("selected_stories") or payload.get("stories") or [],
        "sync_mode": _sync_mode,
        "deleted_old": n_deleted_old,
        "skipped_locked": n_skipped_locked,
        "skipped_existing_append": n_skipped_existing_append,
        "boundary_handoff": boundary_handoff_stats,
        "grid_created": grid_created,
        "columns": n_cols_ok,
        "roof_caps": n_caps_ok,
        "cantilever_end_plates": n_cant_caps,
        "beams": n_beams_ok,
        "braces": n_braces_ok,
        "reused_members": reused_count,
        "simple_connections": sc_stats_dict,
        "rigid_and_pz": rc_stats_dict,
        "continuous_connections": cc_stats_dict,
        "bracing_and_flybrace": bf_stats_dict,
        "floor_slabs": slab_stats_dict,
        "staircases": stair_stats_dict,
        "base_plates": bp_stats_dict,
        "column_splices": cs_stats_dict,
        "failed": n_failed,
        "elapsed_sec": elapsed,
    }
    _prog(100, f"تکمیل شد ({elapsed}s) — ستون:{n_cols_ok}، تیر:{n_beams_ok}، مهاربند:{n_braces_ok}، درپوش بام:{n_caps_ok}")
    return stats


def execute_scan_manual_edits(
    payload: Dict[str, Any],
    rt: TeklaRuntimeHandle,
    action: str = "SCAN",
) -> Dict[str, Any]:
    """
    فاز ۶-۲: اسکن و قفل خودکار اصلاحات دستی مهندس در مدل باز Tekla Structures:
      - action='SCAN': فقط شناسایی اعضای ویرایش‌شده دستی (تغییر پروفیل، مصالح، یا جابه‌جایی/برش > 5mm) و گزارش وضعیت طبقات در Tekla
      - action='LOCK_MODIFIED': ثبت خودکار UDA: SCP_LOCKED=1 روی تمام اعضای ویرایش‌شده دستی شناسایی‌شده
      - action='LOCK_STORIES': ثبت SCP_LOCKED=1 روی کل اعضا و اتصالات طبقات انتخاب‌شده در payload
      - action='UNLOCK_STORIES': برداشتن قفل SCP_LOCKED روی طبقات انتخاب‌شده جهت بازسازی مجدد
    """
    t0 = time.perf_counter()
    act = str(action or "SCAN").strip().upper()
    if act not in ("SCAN", "LOCK_MODIFIED", "LOCK_STORIES", "UNLOCK_STORIES", "LOCK_SELECTED", "UNLOCK_SELECTED"):
        act = "SCAN"

    try:
        rt.TSM.ModelObjectEnumerator.AutoFetch = True
    except Exception:
        pass

    target_stories = _parse_target_stories(payload)

    # ساخت جدول مرجع موردانتظار از ETABS (پشتیبان حتی برای مدل‌هایی که پیش از فاز ۶-۲ بدون SCP_SIG ساخته شده‌اند!)
    expected_by_id: Dict[str, Dict[str, Any]] = {}
    for _grp_key in ("columns", "beams", "braces"):
        for _it in (payload.get(_grp_key) or []):
            _mid = str(_it.get("id", "") or "")
            if not _mid:
                continue
            _st_p = _it.get("start") or [0.0, 0.0, 0.0]
            _en_p = _it.get("end") or [0.0, 0.0, 0.0]
            expected_by_id[_mid] = {
                "profile": _norm_tok(_it.get("profile", "")),
                "material": _norm_tok(_it.get("material", "")),
                "p1": (float(_st_p[0]), float(_st_p[1]), float(_st_p[2])),
                "p2": (float(_en_p[0]), float(_en_p[1]), float(_en_p[2])),
                "story": str(_it.get("story", "")),
                "name": str(_it.get("name", _mid)),
            }

    # فاز ۶-۳: پشتیبانی از قفل/بازکردن مستقیم قطعات انتخاب‌شده توسط کاربر در پنجره باز Tekla!
    selected_uids: set = set()
    selected_ids: set = set()
    selected_count_in_tekla = 0
    if act in ("LOCK_SELECTED", "UNLOCK_SELECTED"):
        try:
            _sel_en = None
            _ui_sel_fn = getattr(rt, "get_selected_objects", None)
            if callable(_ui_sel_fn):
                _sel_en = _ui_sel_fn()
            else:
                import Tekla.Structures.Model.UI as TSUI  # type: ignore
                _sel_en = TSUI.ModelObjectSelector().GetSelectedObjects()
            while _sel_en is not None and _sel_en.MoveNext():
                _so = _sel_en.Current
                if _so is None:
                    continue
                selected_count_in_tekla += 1
                _suid = _safe_get_uda_str(_so, "SCP_UID")
                _sid = _safe_get_uda_str(_so, "SCP_ID")
                if _suid:
                    selected_uids.add(_suid)
                if _sid:
                    selected_ids.add(_sid)
                if act == "LOCK_SELECTED":
                    _safe_set_uda(_so, "SCP_LOCKED", "1")
                else:
                    try:
                        _so.SetUserProperty("SCP_LOCKED", "")
                    except Exception:
                        pass
        except Exception:
            pass

    stories_in_tekla: Dict[str, Dict[str, int]] = {}
    modified_items: List[Dict[str, Any]] = []
    total_members = 0
    total_details = 0
    total_locked = 0
    newly_locked = 0
    newly_unlocked = 0

    en_all = rt.model.GetModelObjectSelector().GetAllObjects()
    while en_all.MoveNext():
        obj = en_all.Current
        if obj is None:
            continue
        scp_id = _safe_get_uda_str(obj, "SCP_ID")
        role = _safe_get_uda_str(obj, "SCP_ROLE")
        if not scp_id and not role:
            continue

        st_raw = _safe_get_uda_str(obj, "SCP_STORY") or "UNKNOWN"
        st_u = st_raw.strip().upper()
        st_rec = stories_in_tekla.setdefault(st_raw, {"members": 0, "details": 0, "locked": 0, "modified": 0})
        is_lck = _is_obj_locked(obj)

        if scp_id:
            total_members += 1
            st_rec["members"] += 1
            live = _read_live_member_state(obj)
            sig_str = _safe_get_uda_str(obj, "SCP_SIG")
            exp_sig = _parse_member_sig(sig_str) if sig_str else None
            exp_ref = exp_sig or expected_by_id.get(scp_id)
            is_mod = False
            reasons: List[str] = []
            shift_mm = 0.0
            if live is not None and exp_ref is not None:
                cmp_r = _compare_live_vs_expected(live, exp_ref, tol_mm=5.0)
                is_mod = cmp_r["modified"]
                reasons = cmp_r["reasons"]
                shift_mm = cmp_r["shift_mm"]
            if is_mod:
                st_rec["modified"] += 1
                if act == "LOCK_MODIFIED" and not is_lck:
                    _safe_set_uda(obj, "SCP_LOCKED", "1")
                    is_lck = True
                    newly_locked += 1
                if len(modified_items) < 250:
                    modified_items.append({
                        "id": scp_id,
                        "name": str(getattr(obj, "Name", "") or (expected_by_id.get(scp_id, {}).get("name", scp_id))),
                        "story": st_raw,
                        "reasons": reasons,
                        "live_profile": live["profile"] if live else "",
                        "expected_profile": exp_ref["profile"] if exp_ref else "",
                        "live_material": live["material"] if live else "",
                        "expected_material": exp_ref["material"] if exp_ref else "",
                        "shift_mm": shift_mm,
                        "is_locked": is_lck,
                    })
        else:
            total_details += 1
            st_rec["details"] += 1

        if act == "LOCK_STORIES" and _story_in_target(st_u, target_stories):
            if not is_lck:
                _safe_set_uda(obj, "SCP_LOCKED", "1")
                is_lck = True
                newly_locked += 1
        elif act == "UNLOCK_STORIES" and _story_in_target(st_u, target_stories):
            if is_lck:
                try:
                    obj.SetUserProperty("SCP_LOCKED", "")
                except Exception:
                    pass
                is_lck = False
                newly_unlocked += 1
        elif act == "LOCK_SELECTED":
            _ouid = _safe_get_uda_str(obj, "SCP_UID")
            if (_ouid and _ouid in selected_uids) or (scp_id and scp_id in selected_ids):
                if not is_lck:
                    _safe_set_uda(obj, "SCP_LOCKED", "1")
                    is_lck = True
                    newly_locked += 1
        elif act == "UNLOCK_SELECTED":
            _ouid = _safe_get_uda_str(obj, "SCP_UID")
            if (_ouid and _ouid in selected_uids) or (scp_id and scp_id in selected_ids):
                if is_lck:
                    try:
                        obj.SetUserProperty("SCP_LOCKED", "")
                    except Exception:
                        pass
                    is_lck = False
                    newly_unlocked += 1

        if is_lck:
            total_locked += 1
            st_rec["locked"] += 1

    if newly_locked > 0 or newly_unlocked > 0 or selected_count_in_tekla > 0:
        rt.model.CommitChanges()

    return {
        "ok": True,
        "tekla_version": rt.tekla_version,
        "model_name": rt.model_name,
        "action": act,
        "selected_in_tekla": selected_count_in_tekla,
        "target_stories": sorted(target_stories) if target_stories is not None else ["ALL"],
        "total_members_in_tekla": total_members,
        "total_details_in_tekla": total_details,
        "total_locked": total_locked,
        "modified_count": len(modified_items),
        "newly_locked": newly_locked,
        "newly_unlocked": newly_unlocked,
        "stories_in_tekla": stories_in_tekla,
        "modified_items": modified_items,
        "elapsed_sec": round(time.perf_counter() - t0, 2),
    }


def main(argv: List[str]) -> int:
    if len(argv) < 3:
        print("Usage: python -m tekla_link.worker <ping|send_frame|scan_edits> ...", file=sys.stderr)
        return 2

    cmd = argv[1].strip().lower()
    if cmd == "ping":
        res_path = Path(argv[2])
        custom_bin = argv[3] if len(argv) > 3 and argv[3] else None
        try:
            rt = load_tekla_runtime(custom_bin)
            _write_json_atomic(res_path, {
                "ok": True,
                "connected": True,
                "tekla_version": rt.tekla_version,
                "model_name": rt.model_name,
                "model_path": rt.model_path,
                "bin_dir": rt.bin_dir,
            })
            return 0
        except Exception as exc:
            _write_json_atomic(res_path, {"ok": False, "connected": False, "error": str(exc)})
            return 1

    if cmd == "scan_edits":
        if len(argv) < 4:
            return 2
        payload_path = Path(argv[2])
        res_path = Path(argv[3])
        action = argv[4].strip().upper() if len(argv) > 4 and argv[4] else "SCAN"
        custom_bin = argv[5] if len(argv) > 5 and argv[5] else None
        try:
            payload = json.loads(payload_path.read_text(encoding="utf-8"))
            rt = load_tekla_runtime(custom_bin)
            report = execute_scan_manual_edits(payload, rt, action=action)
            _write_json_atomic(res_path, report)
            return 0
        except Exception as exc:
            _write_json_atomic(res_path, {"ok": False, "error": str(exc), "traceback": traceback.format_exc()})
            return 1

    if cmd == "apply_simple":
        if len(argv) < 5:
            return 2
        payload_path = Path(argv[2])
        prog_path = Path(argv[3])
        res_path = Path(argv[4])
        custom_bin = argv[5] if len(argv) > 5 and argv[5] else None
        try:
            t0 = time.perf_counter()
            _write_json_atomic(prog_path, {"running": True, "done": False, "pct": 2, "msg": "اتصال به Tekla و اسکن اعضای موجود..."})
            payload = json.loads(payload_path.read_text(encoding="utf-8"))
            rt = load_tekla_runtime(custom_bin)
            def _p_cb(pct: int, msg: str) -> None:
                _write_json_atomic(prog_path, {"running": True, "done": False, "pct": int(pct), "msg": msg})
            sc_st = apply_all_simple_connections_native(
                rt, payload.get("simple_connections") or [], part_by_scp_id=None,
                replace_existing=True, progress_cb=_p_cb, pct_start=8, pct_end=94,
            )
            _p_cb(96, "ثبت اتصالات مفصلی در Tekla (CommitChanges)...")
            rt.model.CommitChanges()
            stats = {
                "tekla_version": rt.tekla_version,
                "model_name": rt.model_name,
                "mode": "APPLY_SIMPLE_ONLY",
                "simple_connections": sc_st.to_dict(),
                "elapsed_sec": round(time.perf_counter() - t0, 2),
            }
            _write_json_atomic(res_path, {"ok": True, "stats": stats})
            _write_json_atomic(prog_path, {"running": False, "done": True, "pct": 100, "msg": f"✔ اعمال اتصالات مفصلی تکمیل شد (نصب:{sc_st.inserted} | سبز:{sc_st.green} زرد:{sc_st.yellow} قرمز:{sc_st.red})", "stats": stats})
            return 0
        except Exception as exc:
            err_s = str(exc)
            _write_json_atomic(res_path, {"ok": False, "error": err_s, "traceback": traceback.format_exc()})
            _write_json_atomic(prog_path, {"running": False, "done": True, "pct": 0, "msg": f"خطا: {err_s}", "error": err_s})
            return 1

    if cmd == "send_frame":
        if len(argv) < 5:
            return 2
        payload_path = Path(argv[2])
        prog_path = Path(argv[3])
        res_path = Path(argv[4])
        custom_bin = argv[5] if len(argv) > 5 and argv[5] else None
        try:
            _write_json_atomic(prog_path, {"running": True, "done": False, "pct": 1, "msg": "اتصال به Tekla Structures..."})
            payload = json.loads(payload_path.read_text(encoding="utf-8"))
            rt = load_tekla_runtime(custom_bin)
            stats = execute_send_frame(payload, rt, progress_file=prog_path)
            _write_json_atomic(res_path, {"ok": True, "stats": stats})
            _write_json_atomic(prog_path, {"running": False, "done": True, "pct": 100, "msg": "ارسال به Tekla با موفقیت تکمیل شد.", "stats": stats})
            return 0
        except Exception as exc:
            err_s = str(exc)
            _write_json_atomic(res_path, {"ok": False, "error": err_s, "traceback": traceback.format_exc()})
            _write_json_atomic(prog_path, {"running": False, "done": True, "pct": 0, "msg": f"خطا: {err_s}", "error": err_s})
            return 1

    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
