# -*- coding: utf-8 -*-
"""
tekla_link/slab_deck_native.py
مدل‌سازی سه‌بعدی بومی دال و سقف طبقات در Tekla Structures Open API (۴ سیستم رایج اجرایی ایران):
  1. COMPOSITE_DECK  — عرشه فولادی (ورق گالوانیزه ذوزنقه‌ای + دال بتنی C25/30 روی T.O.S.)
  2. SOLID_SLAB      — دال بتنی توپر (C25/30 ضخامت ۱۵۰ میلی‌متر روی T.O.S.)
  3. CHROMITE_JOIST  — تیرچه بلوک / کرومیت (تیرچه‌های فولادی موازی دهانه کوتاه + بتن پوششی ۶۰ میلی‌متر)
  4. WAFFLE_SLAB     — دال مجوف دوطرفه وافل (اعصاب متعامد بتنی دوطرفه + دال رویه ۷۰ میلی‌متر)

ویژگی‌ها:
  - در صورت وجود دال‌های استخراج‌شده از ETABS (snap.slabs)، دقیقاً از همان پالیگون‌ها با حذف بازشوها استفاده می‌شود.
  - در Snapshotهای بدون AreaObj، با الگوریتم Planar Half-Edge Face Decomposition تمام چشمه‌های بسته کف
    را از شبکه تیرهای همان طبقه استخراج کرده و بازشوهای بزرگ و باکس راهپله (منوی ۹) را خودکار خالی می‌گذارد!
  - کاملاً ضد تکرار (Idempotent): برچسب SCP_ROLE='TEKLA_P4_SLAB' هنگام تعویض سیستم سقف یا ارسال مجدد پاکسازی می‌شود.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from tekla_link.runtime_loader import TeklaRuntimeHandle
from tekla_link.conn_simple_native import _safe_get_uda_str, _safe_set_uda


@dataclass
class TeklaSlabStats:
    slab_system: str = "COMPOSITE_DECK"
    bays_requested: int = 0
    concrete_plates: int = 0
    deck_sheets: int = 0
    joists_or_ribs: int = 0
    replaced_old: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "slab_system": self.slab_system,
            "bays_requested": self.bays_requested,
            "concrete_plates": self.concrete_plates,
            "deck_sheets": self.deck_sheets,
            "joists_or_ribs": self.joists_or_ribs,
            "replaced_old": self.replaced_old,
        }


# ==============================================================================
# ۱) استخراج خودکار چشمه‌های بسته کف از شبکه تیرها (یا از snap.slabs در ETABS)
# ==============================================================================
def _point_in_poly_xy(px: float, py: float, poly: Sequence[Tuple[float, float]]) -> bool:
    inside = False
    n = len(poly)
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if ((yi > py) != (yj > py)) and (px < (xj - xi) * (py - yi) / ((yj - yi) or 1e-12) + xi):
            inside = not inside
        j = i
    return inside


def _inset_polygon_xy(poly: Sequence[Tuple[float, float]], inset_mm: float) -> List[Tuple[float, float]]:
    """عقب‌نشینی تمیز پالیگون به سمت مرکز هندسی برای جلوگیری از همپوشانی لبه‌ها با ستون‌ها."""
    if inset_mm <= 0.5 or len(poly) < 3:
        return [(round(p[0], 1), round(p[1], 1)) for p in poly]
    cx = sum(p[0] for p in poly) / len(poly)
    cy = sum(p[1] for p in poly) / len(poly)
    out = []
    for px, py in poly:
        dx, dy = px - cx, py - cy
        d = math.hypot(dx, dy)
        if d > inset_mm * 2.2:
            sc = (d - inset_mm) / d
            out.append((round(cx + dx * sc, 1), round(cy + dy * sc, 1)))
        else:
            out.append((round(px, 1), round(py, 1)))
    return out


def _detect_story_bays_from_beams(
    story_beams: Sequence[Any],
    opening_boxes_xy_mm: Optional[Sequence[Tuple[float, float, float, float]]] = None,
    max_bay_area_m2: float = 75.0,
) -> List[Dict[str, Any]]:
    """استخراج تمام چشمه‌های بسته کف یک طبقه از روی شبکه تیرهای سازه‌ای با Planar Half-Edge Decomposition."""
    raw_segs: List[Tuple[float, float, float, float, float]] = []
    for bm in story_beams:
        if bm.section is None or not bm.section.is_valid_geometry:
            continue
        sn = (bm.section_name or "").upper().strip()
        if sn in ("B0", "NONE", "NULL", "DUMMY", "WALL") or sn.startswith("D800"):
            continue
        x1, y1, z1 = bm.coord_i[0] * 1000.0, bm.coord_i[1] * 1000.0, bm.coord_i[2] * 1000.0
        x2, y2, z2 = bm.coord_j[0] * 1000.0, bm.coord_j[1] * 1000.0, bm.coord_j[2] * 1000.0
        if math.hypot(x2 - x1, y2 - y1) < 200.0:
            continue
        raw_segs.append((x1, y1, x2, y2, 0.5 * (z1 + z2)))

    if len(raw_segs) < 3:
        return []

    z_med = sorted(s[4] for s in raw_segs)[len(raw_segs) // 2]

    # ۱) شکستن قطعات در تقاطع‌ها و T-junctionها
    n = len(raw_segs)
    splits: List[List[float]] = [[0.0, 1.0] for _ in range(n)]
    tol = 90.0
    for i in range(n):
        x1, y1, x2, y2, _ = raw_segs[i]
        dx1, dy1 = x2 - x1, y2 - y1
        if dx1 * dx1 + dy1 * dy1 < 400.0:
            continue
        for j in range(i + 1, n):
            x3, y3, x4, y4, _ = raw_segs[j]
            if max(x1, x2) + tol < min(x3, x4) or max(x3, x4) + tol < min(x1, x2):
                continue
            if max(y1, y2) + tol < min(y3, y4) or max(y3, y4) + tol < min(y1, y2):
                continue
            dx2, dy2 = x4 - x3, y4 - y3
            den = dx1 * dy2 - dy1 * dx2
            if abs(den) > 1e-3:
                t = ((x3 - x1) * dy2 - (y3 - y1) * dx2) / den
                u = ((x3 - x1) * dy1 - (y3 - y1) * dx1) / den
                if -0.025 <= t <= 1.025 and -0.025 <= u <= 1.025:
                    if 0.012 < t < 0.988:
                        splits[i].append(t)
                    if 0.012 < u < 0.988:
                        splits[j].append(u)

    pts: List[Tuple[float, float]] = []

    def _get_vid(x: float, y: float, snap_tol: float = 120.0) -> int:
        for idx, (px, py) in enumerate(pts):
            if abs(x - px) <= snap_tol and abs(y - py) <= snap_tol and math.hypot(x - px, y - py) <= snap_tol:
                return idx
        pts.append((x, y))
        return len(pts) - 1

    edges = set()
    for i, (x1, y1, x2, y2, _) in enumerate(raw_segs):
        ts = sorted(splits[i])
        clean_ts: List[float] = []
        for t in ts:
            if not clean_ts or t - clean_ts[-1] > 0.015:
                clean_ts.append(t)
        for ta, tb in zip(clean_ts, clean_ts[1:]):
            xa, ya = x1 + ta * (x2 - x1), y1 + ta * (y2 - y1)
            xb, yb = x1 + tb * (x2 - x1), y1 + tb * (y2 - y1)
            if math.hypot(xb - xa, yb - ya) > 160.0:
                u = _get_vid(xa, ya)
                v = _get_vid(xb, yb)
                if u != v:
                    edges.add((min(u, v), max(u, v)))

    # ۲) پیمایش وجوه داخلی (Half-Edge CCW)
    adj: Dict[int, List[Tuple[float, int]]] = {i: [] for i in range(len(pts))}
    for u, v in edges:
        adj[u].append((math.atan2(pts[v][1] - pts[u][1], pts[v][0] - pts[u][0]), v))
        adj[v].append((math.atan2(pts[u][1] - pts[v][1], pts[u][0] - pts[v][0]), u))
    for u in adj:
        adj[u].sort()

    next_he: Dict[Tuple[int, int], Tuple[int, int]] = {}
    for u, nbrs in adj.items():
        k = len(nbrs)
        for idx, (_, v) in enumerate(nbrs):
            next_he[(v, u)] = (u, nbrs[(idx - 1) % k][1])

    visited = set()
    bays: List[Dict[str, Any]] = []
    for he in list(next_he.keys()):
        if he in visited:
            continue
        cyc: List[int] = []
        cur = he
        ok = True
        while cur not in visited:
            visited.add(cur)
            cyc.append(cur[0])
            cur = next_he.get(cur)
            if cur is None or len(cyc) > 48:
                ok = False
                break
        if not ok or cur != he or len(cyc) < 3:
            continue
        poly = [pts[i] for i in cyc]
        area2 = sum(
            poly[i][0] * poly[(i + 1) % len(poly)][1] - poly[(i + 1) % len(poly)][0] * poly[i][1]
            for i in range(len(poly))
        )
        area_m2 = 0.5 * area2 / 1e6
        if area_m2 < 0.45 or area_m2 > max_bay_area_m2:
            continue

        # حذف چشمه‌های واقع داخل باکس راهپله (منوی ۹) یا بازشوهای تعریف‌شده
        cx = sum(p[0] for p in poly) / len(poly)
        cy = sum(p[1] for p in poly) / len(poly)
        in_opening = False
        for ox0, oy0, ox1, oy1 in (opening_boxes_xy_mm or ()):
            if ox0 <= cx <= ox1 and oy0 <= cy <= oy1:
                in_opening = True
                break
        if in_opening:
            continue

        bays.append({
            "z_tos_mm": round(z_med, 1),
            "area_m2": round(area_m2, 2),
            "points_xy": _inset_polygon_xy(poly, 25.0),
        })

    return bays


def build_floor_slabs_payload(
    snap: Any,
    valid_stories: Sequence[str],
    slab_system: str = "COMPOSITE_DECK",
    slab_thickness_mm: float = 0.0,
    stair_package: Optional[Any] = None,
) -> List[Dict[str, Any]]:
    """ساخت لیست دال‌های طبقات انتخاب‌شده (از snap.slabs در صورت وجود، وگرنه خودکار از شبکه تیرها)."""
    sys_key = str(slab_system or "COMPOSITE_DECK").upper().strip()
    if sys_key not in ("COMPOSITE_DECK", "SOLID_SLAB", "CHROMITE_JOIST", "WAFFLE_SLAB"):
        sys_key = "COMPOSITE_DECK"

    # استخراج باکس راهپله (در صورت طراحی در منوی ۹) جهت خالی گذاشتن خودکار چاه پله
    opening_boxes: List[Tuple[float, float, float, float]] = []
    if stair_package is not None:
        try:
            bx = getattr(stair_package, "well_bbox_mm", None)
            if bx and len(bx) == 4:
                opening_boxes.append((float(bx[0]), float(bx[1]), float(bx[2]), float(bx[3])))
        except Exception:
            pass

    slabs_out: List[Dict[str, Any]] = []
    etabs_slabs = getattr(snap, "slabs", None) or {}
    valid_set = set(valid_stories)

    # گروهبندی تیرها به تفکیک طبقه
    beams_by_st: Dict[str, List[Any]] = {}
    for bm in snap.beams.values():
        st = bm.story or "STORY1"
        if st in valid_set:
            beams_by_st.setdefault(st, []).append(bm)

    for st in valid_stories:
        # ۱) اولویت با دال‌های واقعی استخراج‌شده از ETABS (AreaObj)
        st_etabs = [sl for sl in etabs_slabs.values() if (sl.story or "STORY1") == st]
        if st_etabs:
            st_openings = [
                [(p[0] * 1000.0, p[1] * 1000.0) for p in sl.points_xy_m]
                for sl in st_etabs if getattr(sl, "is_opening", False) and len(sl.points_xy_m) >= 3
            ]
            for sl in st_etabs:
                if getattr(sl, "is_opening", False) or len(sl.points_xy_m) < 3:
                    continue
                poly_mm = [(round(p[0] * 1000.0, 1), round(p[1] * 1000.0, 1)) for p in sl.points_xy_m]
                cx = sum(p[0] for p in poly_mm) / len(poly_mm)
                cy = sum(p[1] for p in poly_mm) / len(poly_mm)
                if any(_point_in_poly_xy(cx, cy, op) for op in st_openings):
                    continue
                t_mm = float(slab_thickness_mm or getattr(sl, "thickness_mm", 0.0) or 0.0)
                slabs_out.append({
                    "id": f"SLAB_{st}_{sl.name}",
                    "story": st,
                    "slab_system": sys_key,
                    "source": "ETABS_AREA",
                    "z_tos_mm": round(float(sl.z_m) * 1000.0, 1),
                    "thickness_mm": round(t_mm, 1),
                    "points_xy": poly_mm,
                })
            continue

        # ۲) تشخیص هوشمند خودکار چشمه‌های کف از شبکه تیرهای طبقه
        bays = _detect_story_bays_from_beams(beams_by_st.get(st, ()), opening_boxes_xy_mm=opening_boxes)
        for idx_b, bay in enumerate(bays, start=1):
            slabs_out.append({
                "id": f"SLAB_{st}_B{idx_b}",
                "story": st,
                "slab_system": sys_key,
                "source": "AUTO_BAY",
                "z_tos_mm": bay["z_tos_mm"],
                "thickness_mm": round(float(slab_thickness_mm or 0.0), 1),
                "points_xy": bay["points_xy"],
            })

    return slabs_out


# ==============================================================================
# ۲) پاکسازی و ساخت بومی ۴ سیستم سقف در Tekla Structures Open API
# ==============================================================================
def cleanup_previous_slab_objects(rt: TeklaRuntimeHandle, story_filter: str = "ALL") -> int:
    """پاکسازی تمام دال‌ها، ورق‌های عرشه، تیرچه‌های کرومیت و اعصاب وافل قبلی (SCP_ROLE='TEKLA_P4_SLAB')."""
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
                if _safe_get_uda_str(obj, "SCP_ROLE") != "TEKLA_P4_SLAB":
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


def _clip_line_in_poly_x(poly: Sequence[Tuple[float, float]], x_val: float) -> List[Tuple[float, float]]:
    """یافتن بازه‌های [y_min, y_max] داخل پالیگون روی خط عمودی X = x_val."""
    ys: List[float] = []
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        if (x1 <= x_val < x2) or (x2 <= x_val < x1):
            t = (x_val - x1) / ((x2 - x1) or 1e-12)
            ys.append(y1 + t * (y2 - y1))
    ys.sort()
    return [(ys[k], ys[k + 1]) for k in range(0, len(ys) - 1, 2) if ys[k + 1] - ys[k] > 220.0]


def _clip_line_in_poly_y(poly: Sequence[Tuple[float, float]], y_val: float) -> List[Tuple[float, float]]:
    """یافتن بازه‌های [x_min, x_max] داخل پالیگون روی خط افقی Y = y_val."""
    xs: List[float] = []
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        if (y1 <= y_val < y2) or (y2 <= y_val < y1):
            t = (y_val - y1) / ((y2 - y1) or 1e-12)
            xs.append(x1 + t * (x2 - x1))
    xs.sort()
    return [(xs[k], xs[k + 1]) for k in range(0, len(xs) - 1, 2) if xs[k + 1] - xs[k] > 220.0]


def apply_all_floor_slabs_native(
    rt: TeklaRuntimeHandle,
    slab_items: List[Dict[str, Any]],
    replace_existing: bool = True,
    story_filter: str = "ALL",
    progress_cb: Optional[Callable[[int, str], None]] = None,
    pct_start: int = 94,
    pct_end: int = 98,
) -> TeklaSlabStats:
    """ساخت بومی دال بتنی، ورق عرشه فولادی، تیرچه کرومیت یا اعصاب وافل در پنجره باز Tekla."""
    sys_name = str((slab_items[0].get("slab_system") if slab_items else "") or "COMPOSITE_DECK").upper()
    stats = TeklaSlabStats(slab_system=sys_name, bays_requested=len(slab_items))

    if replace_existing:
        stats.replaced_old = cleanup_previous_slab_objects(rt, story_filter=story_filter)
    if not slab_items:
        return stats

    TSM, TSG = rt.TSM, rt.TSG
    total = max(1, len(slab_items))

    def _add_slab_plate(name: str, t_mm: float, pts_xy: Sequence[Sequence[float]], z_mid: float, mat: str, story: str, pclass: str, sub: str) -> bool:
        if len(pts_xy) < 3:
            return False
        pl = TSM.ContourPlate()
        pl.Name = name
        pl.Profile.ProfileString = f"PL{int(round(max(2.0, t_mm)))}"
        pl.Material.MaterialString = mat
        pl.Class = str(pclass)
        pl.AssemblyNumber.Prefix = "SL"
        pl.PartNumber.Prefix = "sl"
        pl.Position.Depth = TSM.Position.DepthEnum.MIDDLE
        for pt in pts_xy:
            pl.AddContourPoint(TSM.ContourPoint(TSG.Point(float(pt[0]), float(pt[1]), float(z_mid)), None))
        if not pl.Insert():
            return False
        _safe_set_uda(pl, "SCP_ROLE", "TEKLA_P4_SLAB")
        _safe_set_uda(pl, "SCP_SUBROLE", sub)
        _safe_set_uda(pl, "SCP_STORY", story)
        return True

    def _add_rib_beam(name: str, prof: str, p1: Tuple[float, float, float], p2: Tuple[float, float, float], mat: str, story: str, pclass: str, sub: str) -> bool:
        bm = TSM.Beam(TSG.Point(p1[0], p1[1], p1[2]), TSG.Point(p2[0], p2[1], p2[2]))
        bm.Name = name
        bm.Profile.ProfileString = prof
        bm.Material.MaterialString = mat
        bm.Class = str(pclass)
        bm.AssemblyNumber.Prefix = "JB"
        bm.PartNumber.Prefix = "jb"
        bm.Position.Plane = TSM.Position.PlaneEnum.MIDDLE
        bm.Position.Depth = TSM.Position.DepthEnum.MIDDLE
        bm.Position.Rotation = TSM.Position.RotationEnum.TOP
        if not bm.Insert():
            return False
        _safe_set_uda(bm, "SCP_ROLE", "TEKLA_P4_SLAB")
        _safe_set_uda(bm, "SCP_SUBROLE", sub)
        _safe_set_uda(bm, "SCP_STORY", story)
        return True

    for idx, sl in enumerate(slab_items, start=1):
        st = str(sl.get("story", ""))
        sys_k = str(sl.get("slab_system", "COMPOSITE_DECK")).upper()
        pts_xy = [(float(p[0]), float(p[1])) for p in (sl.get("points_xy") or [])]
        if len(pts_xy) < 3:
            continue
        z_tos = float(sl.get("z_tos_mm", 0.0))
        t_usr = float(sl.get("thickness_mm", 0.0) or 0.0)
        xs = [p[0] for p in pts_xy]
        ys = [p[1] for p in pts_xy]
        xmin, xmax = min(xs), max(xs)
        ymin, ymax = min(ys), max(ys)
        span_x, span_y = xmax - xmin, ymax - ymin

        if sys_k == "COMPOSITE_DECK":
            # ۱) ورق عرشه فولادی گالوانیزه پایین (PL2 در تراز Z_tos + 1mm) + دال بتنی مرکب C25/30 (ضخامت ۱۲۰mm)
            t_conc = t_usr if t_usr >= 80.0 else 120.0
            if _add_slab_plate(f"DECK_SHEET_{idx}", 2.0, pts_xy, z_tos + 1.0, "S235JR", st, "3", "DECK_SHEET"):
                stats.deck_sheets += 1
            if _add_slab_plate(f"DECK_CONC_{idx}", t_conc, pts_xy, z_tos + 2.0 + 0.5 * t_conc, "C25/30", st, "1", "CONC_SLAB"):
                stats.concrete_plates += 1

        elif sys_k == "SOLID_SLAB":
            # ۲) دال بتنی توپر یکپارچه C25/30 (ضخامت پیش‌فرض ۱۵۰mm)
            t_conc = t_usr if t_usr >= 80.0 else 150.0
            if _add_slab_plate(f"SOLID_SLAB_{idx}", t_conc, pts_xy, z_tos + 0.5 * t_conc, "C25/30", st, "1", "CONC_SLAB"):
                stats.concrete_plates += 1

        elif sys_k == "CHROMITE_JOIST":
            # ۳) تیرچه بلوک / کرومیت: تیرچه‌های فولادی موازی دهانه کوتاه (گام ۷۰۰mm، ارتفاع ۱۸۰mm) + دال پوششی بتنی ۶۰mm
            h_joist = 180.0
            t_top = t_usr if t_usr >= 50.0 else 60.0
            z_j_mid = z_tos + 0.5 * h_joist
            step = 700.0
            if span_x <= span_y:
                # دهانه کوتاه در راستای X -> تیرچه‌ها موازی X (در طول Y تکرار می‌شوند)
                y_cur = ymin + 0.5 * step
                n_j = 0
                while y_cur < ymax - 180.0 and n_j < 14:
                    for xa, xb in _clip_line_in_poly_y(pts_xy, y_cur):
                        if _add_rib_beam(f"CHROMITE_J_{idx}_{n_j+1}", "HI180-5-8*100", (xa + 40.0, y_cur, z_j_mid), (xb - 40.0, y_cur, z_j_mid), "S235JR", st, "2", "CHROMITE_JOIST"):
                            stats.joists_or_ribs += 1
                    y_cur += step
                    n_j += 1
            else:
                x_cur = xmin + 0.5 * step
                n_j = 0
                while x_cur < xmax - 180.0 and n_j < 14:
                    for ya, yb in _clip_line_in_poly_x(pts_xy, x_cur):
                        if _add_rib_beam(f"CHROMITE_J_{idx}_{n_j+1}", "HI180-5-8*100", (x_cur, ya + 40.0, z_j_mid), (x_cur, yb - 40.0, z_j_mid), "S235JR", st, "2", "CHROMITE_JOIST"):
                            stats.joists_or_ribs += 1
                    x_cur += step
                    n_j += 1
            if _add_slab_plate(f"CHROMITE_TOP_{idx}", t_top, pts_xy, z_tos + h_joist + 0.5 * t_top, "C25/30", st, "1", "CONC_SLAB"):
                stats.concrete_plates += 1

        elif sys_k == "WAFFLE_SLAB":
            # ۴) دال مجوف دوطرفه وافل: اعصاب متعامد بتنی (150x220، گام ۸۰۰mm در X و Y) + دال رویه ۷۰mm
            h_rib = 220.0
            t_top = t_usr if t_usr >= 60.0 else 70.0
            z_r_mid = z_tos + 0.5 * h_rib
            step = 800.0
            y_cur = ymin + 0.5 * step
            ny = 0
            while y_cur < ymax - 200.0 and ny < 10:
                for xa, xb in _clip_line_in_poly_y(pts_xy, y_cur):
                    if _add_rib_beam(f"WAFFLE_RX_{idx}_{ny+1}", "220*150", (xa + 40.0, y_cur, z_r_mid), (xb - 40.0, y_cur, z_r_mid), "C25/30", st, "1", "WAFFLE_RIB"):
                        stats.joists_or_ribs += 1
                y_cur += step
                ny += 1
            x_cur = xmin + 0.5 * step
            nx = 0
            while x_cur < xmax - 200.0 and nx < 10:
                for ya, yb in _clip_line_in_poly_x(pts_xy, x_cur):
                    if _add_rib_beam(f"WAFFLE_RY_{idx}_{nx+1}", "220*150", (x_cur, ya + 40.0, z_r_mid), (x_cur, yb - 40.0, z_r_mid), "C25/30", st, "1", "WAFFLE_RIB"):
                        stats.joists_or_ribs += 1
                x_cur += step
                nx += 1
            if _add_slab_plate(f"WAFFLE_TOP_{idx}", t_top, pts_xy, z_tos + h_rib + 0.5 * t_top, "C25/30", st, "1", "CONC_SLAB"):
                stats.concrete_plates += 1

        if progress_cb and (idx % 25 == 0 or idx == total):
            pct = pct_start + int((pct_end - pct_start) * idx / total)
            progress_cb(pct, f"ساخت بومی سقف ({sys_k}: {idx}/{total} چشمه)...")

    return stats
