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
        col2.Position.RotationOffset = float(item.get("local_angle_deg", 0.0) or 0.0) + 90.0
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

    grid_created = False
    if payload.get("grid"):
        _prog(6, "در حال ساخت شبکه آکس‌بندی بومی Tekla (Grid)...")
        grid_created = _create_tekla_grid(rt, payload["grid"])

    cols = payload.get("columns") or []
    caps = payload.get("roof_caps") or []
    beams = payload.get("beams") or []
    braces = payload.get("braces") or []
    total_work = max(1, len(cols) + len(caps) + len(beams) + len(braces))
    done_cnt = 0

    col_obj_by_id: Dict[str, Any] = {}
    n_cols_ok = 0
    n_caps_ok = 0
    n_beams_ok = 0
    n_braces_ok = 0
    n_failed = 0

    for idx, c in enumerate(cols):
        obj = _insert_column(rt, c)
        if obj is not None:
            col_obj_by_id[c["id"]] = obj
            n_cols_ok += 1
        else:
            n_failed += 1
        done_cnt += 1
        if idx % 25 == 0:
            _prog(8 + int(82 * done_cnt / total_work), f"ساخت ستون‌های بومی تکلا ({idx+1}/{len(cols)})...")

    for cp in caps:
        if _insert_roof_cap(rt, cp, col_obj_by_id.get(cp["col_id"])):
            n_caps_ok += 1
        else:
            n_failed += 1
        done_cnt += 1

    for idx, b in enumerate(beams):
        if _insert_beam_or_brace(rt, b, is_brace=False) is not None:
            n_beams_ok += 1
        else:
            n_failed += 1
        done_cnt += 1
        if idx % 35 == 0:
            _prog(8 + int(82 * done_cnt / total_work), f"ساخت تیرهای بومی تکلا ({idx+1}/{len(beams)})...")

    for idx, br in enumerate(braces):
        if _insert_beam_or_brace(rt, br, is_brace=True) is not None:
            n_braces_ok += 1
        else:
            n_failed += 1
        done_cnt += 1
        if idx % 20 == 0:
            _prog(8 + int(82 * done_cnt / total_work), f"ساخت مهاربندهای بومی تکلا ({idx+1}/{len(braces)})...")

    _prog(94, "ثبت نهایی تغییرات در پنجره Tekla (CommitChanges)...")
    rt.model.CommitChanges()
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
        "beams": n_beams_ok,
        "braces": n_braces_ok,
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
