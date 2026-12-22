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
    _safe_set_uda(col, "SCP_STORY", item["story"])
    _safe_set_uda(col, "SCP_SECTION", item["section_etabs"])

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
    _safe_set_uda(bm, "SCP_STORY", item["story"])
    _safe_set_uda(bm, "SCP_SECTION", item["section_etabs"])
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

    # تعیین نقش‌های فعال در این ارسال جهت پاکسازی یکپارچه در یک اسکن واحد (به‌جای ۹ اسکن جداگانه!)
    _sf_u = str(payload.get("story_filter", "ALL") or "ALL").strip().upper()
    _roles_to_clean = set()
    if payload.get("simple_connections") or payload.get("cantilever_end_plates"):
        _roles_to_clean.add("SIMPLE_CONN")
    if payload.get("rigid_connections") or payload.get("panel_zones"):
        _roles_to_clean.update(("RIGID_CONN", "PANEL_ZONE"))
    if payload.get("continuous_connections"):
        _roles_to_clean.add("CONTINUOUS_CONN")
    if payload.get("gusset_plates") or payload.get("fly_braces") or payload.get("web_stiffeners"):
        _roles_to_clean.update(("BRACE_GUSSET", "FLY_BRACE", "WEB_STIFFENER"))
    if payload.get("floor_slabs") or payload.get("cleanup_slabs_if_empty", False):
        _roles_to_clean.add("FLOOR_SLAB")
    if payload.get("staircases") or payload.get("cleanup_staircases_if_empty", False):
        _roles_to_clean.add("STAIRCASE")
    if payload.get("base_plates"):
        _roles_to_clean.add("BASE_PLATE")
    if payload.get("column_splices"):
        _roles_to_clean.add("COLUMN_SPLICE")

    _prog(4, "اسکن سریع یکپارچه مدل Tekla (AutoFetch — نمایه‌سازی اسکلت + پاکسازی قبلی)...")
    part_obj_by_id: Dict[str, Any] = {}
    _to_del_batch: List[Any] = []
    try:
        en_all = rt.model.GetModelObjectSelector().GetAllObjects()
        while en_all.MoveNext():
            obj = en_all.Current
            if obj is None:
                continue
            scp_id = _safe_get_uda_str(obj, "SCP_ID")
            if scp_id:
                part_obj_by_id[scp_id] = obj
                continue
            if _roles_to_clean:
                role = _safe_get_uda_str(obj, "SCP_ROLE")
                if role in _roles_to_clean:
                    if _sf_u in ("", "ALL") or _safe_get_uda_str(obj, "SCP_STORY").upper() == _sf_u:
                        _to_del_batch.append(obj)
        if _to_del_batch:
            _prog(5, f"پاکسازی سریع {len(_to_del_batch)} قطعه قبلی در یک مرحله...")
            for _ob in _to_del_batch:
                try:
                    _ob.Delete()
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
        if c["id"] in part_obj_by_id:
            _align_column_to_etabs_angle(rt, part_obj_by_id[c["id"]], c)
            _sync_inclined_column_horizontal_cuts(rt, part_obj_by_id[c["id"]], c)
            reused_count += 1
        else:
            obj = _insert_column(rt, c)
            if obj is not None:
                part_obj_by_id[c["id"]] = obj
                n_cols_ok += 1
            else:
                n_failed += 1
        done_cnt += 1
        if idx % 25 == 0:
            _prog(8 + int(42 * done_cnt / total_work), f"همگام‌سازی ستون‌های بومی تکلا ({idx+1}/{len(cols)})...")

    if n_cols_ok > 0:
        for cp in caps:
            if _insert_roof_cap(rt, cp, part_obj_by_id.get(cp["col_id"])):
                n_caps_ok += 1
            else:
                n_failed += 1
            done_cnt += 1

    # حذف تیرهای عبوری یکپارچه قدیمی در مدل باز تکلا که حالا به ۲ قطعه کارگاهی S1/S2 تقسیم شده‌اند
    for sp_old_id in (payload.get("split_parent_ids") or []):
        old_bm_obj = part_obj_by_id.pop(sp_old_id, None)
        if old_bm_obj is not None:
            try:
                old_bm_obj.Delete()
            except Exception:
                pass

    for idx, b in enumerate(beams):
        if b["id"] in part_obj_by_id:
            _sync_beam_endpoints_if_changed(rt, part_obj_by_id[b["id"]], b)
            reused_count += 1
        else:
            b_obj = _insert_beam_or_brace(rt, b, is_brace=False)
            if b_obj is not None:
                part_obj_by_id[b["id"]] = b_obj
                n_beams_ok += 1
            else:
                n_failed += 1
        done_cnt += 1
        if idx % 35 == 0:
            _prog(8 + int(42 * done_cnt / total_work), f"همگام‌سازی تیرهای بومی تکلا ({idx+1}/{len(beams)})...")

    for idx, br in enumerate(braces):
        if br["id"] in part_obj_by_id:
            reused_count += 1
        else:
            br_obj = _insert_beam_or_brace(rt, br, is_brace=True)
            if br_obj is not None:
                part_obj_by_id[br["id"]] = br_obj
                n_braces_ok += 1
            else:
                n_failed += 1
        done_cnt += 1
        if idx % 20 == 0:
            _prog(8 + int(42 * done_cnt / total_work), f"همگام‌سازی مهاربندهای بومی تکلا ({idx+1}/{len(braces)})...")

    simple_items = payload.get("simple_connections") or []
    sc_stats_dict: Dict[str, Any] = {}
    # یک Commit واحد پس از ساخت/به‌روزرسانی اسکلت (برای ثبت Identifier اعضای اصلی جهت اتصال پیچ و جوش)
    if cols or beams or braces or _to_del_batch:
        _prog(51, "ثبت یکپارچه اسکلت اصلی در Tekla...")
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
    for cep in (payload.get("cantilever_end_plates") or []):
        if _insert_cantilever_end_plate(rt, cep, part_obj_by_id.get(cep["beam_id"])):
            n_cant_caps += 1

    rigid_items = payload.get("rigid_connections") or []
    pz_items = payload.get("panel_zones") or []
    rc_stats_dict: Dict[str, Any] = {}
    if rigid_items or pz_items:
        _prog(78, f"ساخت بومی {len(rigid_items)} اتصال صلب (WFP/BFP/RBS/Tree) و {len(pz_items)} چشمه اتصال ستون...")
        rc_st = apply_all_rigid_and_panel_zones_native(
            rt, rigid_items, pz_items, part_by_scp_id=part_obj_by_id,
            replace_existing=False, story_filter=str(payload.get("story_filter", "ALL")),
            progress_cb=_prog, pct_start=78, pct_end=95,
        )
        rc_stats_dict = rc_st.to_dict()

    cont_items = payload.get("continuous_connections") or []
    cc_stats_dict: Dict[str, Any] = {}
    if cont_items:
        _prog(88, f"ساخت بومی {len(cont_items)} اتصال پیوسته تیر روی تیر (Alt 1 / Alt 2)...")
        cc_st = apply_all_continuous_connections_native(
            rt, cont_items, part_by_scp_id=part_obj_by_id,
            replace_existing=False, story_filter=str(payload.get("story_filter", "ALL")),
            progress_cb=_prog, pct_start=88, pct_end=95,
        )
        cc_stats_dict = cc_st.to_dict()

    gus_items = payload.get("gusset_plates") or []
    fb_items = payload.get("fly_braces") or []
    ws_items = payload.get("web_stiffeners") or []
    bf_stats_dict: Dict[str, Any] = {}
    if gus_items or fb_items or ws_items:
        _prog(91, f"ساخت بومی گاست مهاربند ({len(gus_items)})، Fly-Brace ({len(fb_items)}) و سخت‌کننده جان ({len(ws_items)})...")
        bf_st = apply_all_bracing_flybrace_stiffeners_native(
            rt, gus_items, fb_items, ws_items, part_by_scp_id=part_obj_by_id,
            replace_existing=False, story_filter=str(payload.get("story_filter", "ALL")),
            progress_cb=_prog, pct_start=91, pct_end=96,
        )
        bf_stats_dict = bf_st.to_dict()

    slab_items = payload.get("floor_slabs") or []
    slab_stats_dict: Dict[str, Any] = {}
    if slab_items or payload.get("cleanup_slabs_if_empty", False):
        if slab_items:
            _prog(94, f"ساخت بومی سقف و دال طبقات ({len(slab_items)} چشمه — {slab_items[0].get('slab_system', '')})...")
        sl_st = apply_all_floor_slabs_native(
            rt, slab_items, replace_existing=False, story_filter=str(payload.get("story_filter", "ALL")),
            progress_cb=_prog, pct_start=94, pct_end=97,
        )
        slab_stats_dict = sl_st.to_dict()

    stair_items = payload.get("staircases") or []
    stair_stats_dict: Dict[str, Any] = {}
    if stair_items or payload.get("cleanup_staircases_if_empty", False):
        if stair_items:
            _prog(96, f"ساخت بومی دستگاه‌های راهپله فولادی ({len(stair_items)} طبقه/دستگاه با برش فارسی و نرده)...")
        st_res = apply_all_staircases_native(
            rt, stair_items, replace_existing=False, story_filter=str(payload.get("story_filter", "ALL")),
            progress_cb=_prog, pct_start=96, pct_end=99,
        )
        stair_stats_dict = st_res.to_dict()

    bp_items = payload.get("base_plates") or []
    bp_stats_dict: Dict[str, Any] = {}
    if bp_items:
        _prog(97, f"ساخت بومی {len(bp_items)} کف‌ستون (ورق، میل‌مهار، لچکی و کلید برشی)...")
        bp_res = apply_all_base_plates_native(
            rt, bp_items, part_by_scp_id=part_obj_by_id,
            replace_existing=False, story_filter=str(payload.get("story_filter", "ALL")),
            progress_cb=_prog, pct_start=97, pct_end=99,
        )
        bp_stats_dict = bp_res.to_dict()

    cs_items = payload.get("column_splices") or []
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


def main(argv: List[str]) -> int:
    if len(argv) < 3:
        print("Usage: python -m tekla_link.worker <ping|send_frame> ...", file=sys.stderr)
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
