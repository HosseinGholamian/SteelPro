# -*- coding: utf-8 -*-
"""
apply_studs_slabs_inclined_fix.py
پچ یکپارچه ۳ قابلیت و اصلاح کلیدی Tekla Structures:
  1. رفع قطعی نفوذ تیر صلب BFP در ستون مایل (اصلاح _m_incl + TSM.CutPlane جهتی) + برش افقی سر ستون مایل
  2. ساخت بومی ۴ گل‌میخ برش‌گیر کله‌دار (Headed Studs) روی هر صفحه کاشت Fly-Brace به سمت داخل بتن
  3. استخراج دال از ETABS + تشخیص خودکار چشمه‌های کف + ۴ سیستم سقف در Tekla (عرشه فولادی، دال توپر، کرومیت، وافل)
"""

from __future__ import annotations

import py_compile
import re
from pathlib import Path
from typing import List, Tuple

SLAB_DECK_NATIVE_PY = '# -*- coding: utf-8 -*-\n"""\ntekla_link/slab_deck_native.py\nمدل\u200cسازی سه\u200cبعدی بومی دال و سقف طبقات در Tekla Structures Open API (۴ سیستم رایج اجرایی ایران):\n  1. COMPOSITE_DECK  — عرشه فولادی (ورق گالوانیزه ذوزنقه\u200cای + دال بتنی C25/30 روی T.O.S.)\n  2. SOLID_SLAB      — دال بتنی توپر (C25/30 ضخامت ۱۵۰ میلی\u200cمتر روی T.O.S.)\n  3. CHROMITE_JOIST  — تیرچه بلوک / کرومیت (تیرچه\u200cهای فولادی موازی دهانه کوتاه + بتن پوششی ۶۰ میلی\u200cمتر)\n  4. WAFFLE_SLAB     — دال مجوف دوطرفه وافل (اعصاب متعامد بتنی دوطرفه + دال رویه ۷۰ میلی\u200cمتر)\n\nویژگی\u200cها:\n  - در صورت وجود دال\u200cهای استخراج\u200cشده از ETABS (snap.slabs)، دقیقاً از همان پالیگون\u200cها با حذف بازشوها استفاده می\u200cشود.\n  - در Snapshotهای بدون AreaObj، با الگوریتم Planar Half-Edge Face Decomposition تمام چشمه\u200cهای بسته کف\n    را از شبکه تیرهای همان طبقه استخراج کرده و بازشوهای بزرگ و باکس راهپله (منوی ۹) را خودکار خالی می\u200cگذارد!\n  - کاملاً ضد تکرار (Idempotent): برچسب SCP_ROLE=\'TEKLA_P4_SLAB\' هنگام تعویض سیستم سقف یا ارسال مجدد پاکسازی می\u200cشود.\n"""\n\nfrom __future__ import annotations\n\nimport math\nfrom dataclasses import dataclass\nfrom typing import Any, Callable, Dict, List, Optional, Sequence, Tuple\n\nfrom tekla_link.runtime_loader import TeklaRuntimeHandle\nfrom tekla_link.conn_simple_native import _safe_get_uda_str, _safe_set_uda\n\n\n@dataclass\nclass TeklaSlabStats:\n    slab_system: str = "COMPOSITE_DECK"\n    bays_requested: int = 0\n    concrete_plates: int = 0\n    deck_sheets: int = 0\n    joists_or_ribs: int = 0\n    replaced_old: int = 0\n\n    def to_dict(self) -> Dict[str, Any]:\n        return {\n            "slab_system": self.slab_system,\n            "bays_requested": self.bays_requested,\n            "concrete_plates": self.concrete_plates,\n            "deck_sheets": self.deck_sheets,\n            "joists_or_ribs": self.joists_or_ribs,\n            "replaced_old": self.replaced_old,\n        }\n\n\n# ==============================================================================\n# ۱) استخراج خودکار چشمه\u200cهای بسته کف از شبکه تیرها (یا از snap.slabs در ETABS)\n# ==============================================================================\ndef _point_in_poly_xy(px: float, py: float, poly: Sequence[Tuple[float, float]]) -> bool:\n    inside = False\n    n = len(poly)\n    j = n - 1\n    for i in range(n):\n        xi, yi = poly[i]\n        xj, yj = poly[j]\n        if ((yi > py) != (yj > py)) and (px < (xj - xi) * (py - yi) / ((yj - yi) or 1e-12) + xi):\n            inside = not inside\n        j = i\n    return inside\n\n\ndef _inset_polygon_xy(poly: Sequence[Tuple[float, float]], inset_mm: float) -> List[Tuple[float, float]]:\n    """عقب\u200cنشینی تمیز پالیگون به سمت مرکز هندسی برای جلوگیری از همپوشانی لبه\u200cها با ستون\u200cها."""\n    if inset_mm <= 0.5 or len(poly) < 3:\n        return [(round(p[0], 1), round(p[1], 1)) for p in poly]\n    cx = sum(p[0] for p in poly) / len(poly)\n    cy = sum(p[1] for p in poly) / len(poly)\n    out = []\n    for px, py in poly:\n        dx, dy = px - cx, py - cy\n        d = math.hypot(dx, dy)\n        if d > inset_mm * 2.2:\n            sc = (d - inset_mm) / d\n            out.append((round(cx + dx * sc, 1), round(cy + dy * sc, 1)))\n        else:\n            out.append((round(px, 1), round(py, 1)))\n    return out\n\n\ndef _detect_story_bays_from_beams(\n    story_beams: Sequence[Any],\n    opening_boxes_xy_mm: Optional[Sequence[Tuple[float, float, float, float]]] = None,\n    max_bay_area_m2: float = 75.0,\n) -> List[Dict[str, Any]]:\n    """استخراج تمام چشمه\u200cهای بسته کف یک طبقه از روی شبکه تیرهای سازه\u200cای با Planar Half-Edge Decomposition."""\n    raw_segs: List[Tuple[float, float, float, float, float]] = []\n    for bm in story_beams:\n        if bm.section is None or not bm.section.is_valid_geometry:\n            continue\n        sn = (bm.section_name or "").upper().strip()\n        if sn in ("B0", "NONE", "NULL", "DUMMY", "WALL") or sn.startswith("D800"):\n            continue\n        x1, y1, z1 = bm.coord_i[0] * 1000.0, bm.coord_i[1] * 1000.0, bm.coord_i[2] * 1000.0\n        x2, y2, z2 = bm.coord_j[0] * 1000.0, bm.coord_j[1] * 1000.0, bm.coord_j[2] * 1000.0\n        if math.hypot(x2 - x1, y2 - y1) < 200.0:\n            continue\n        raw_segs.append((x1, y1, x2, y2, 0.5 * (z1 + z2)))\n\n    if len(raw_segs) < 3:\n        return []\n\n    z_med = sorted(s[4] for s in raw_segs)[len(raw_segs) // 2]\n\n    # ۱) شکستن قطعات در تقاطع\u200cها و T-junctionها\n    n = len(raw_segs)\n    splits: List[List[float]] = [[0.0, 1.0] for _ in range(n)]\n    tol = 90.0\n    for i in range(n):\n        x1, y1, x2, y2, _ = raw_segs[i]\n        dx1, dy1 = x2 - x1, y2 - y1\n        if dx1 * dx1 + dy1 * dy1 < 400.0:\n            continue\n        for j in range(i + 1, n):\n            x3, y3, x4, y4, _ = raw_segs[j]\n            if max(x1, x2) + tol < min(x3, x4) or max(x3, x4) + tol < min(x1, x2):\n                continue\n            if max(y1, y2) + tol < min(y3, y4) or max(y3, y4) + tol < min(y1, y2):\n                continue\n            dx2, dy2 = x4 - x3, y4 - y3\n            den = dx1 * dy2 - dy1 * dx2\n            if abs(den) > 1e-3:\n                t = ((x3 - x1) * dy2 - (y3 - y1) * dx2) / den\n                u = ((x3 - x1) * dy1 - (y3 - y1) * dx1) / den\n                if -0.025 <= t <= 1.025 and -0.025 <= u <= 1.025:\n                    if 0.012 < t < 0.988:\n                        splits[i].append(t)\n                    if 0.012 < u < 0.988:\n                        splits[j].append(u)\n\n    pts: List[Tuple[float, float]] = []\n\n    def _get_vid(x: float, y: float, snap_tol: float = 120.0) -> int:\n        for idx, (px, py) in enumerate(pts):\n            if abs(x - px) <= snap_tol and abs(y - py) <= snap_tol and math.hypot(x - px, y - py) <= snap_tol:\n                return idx\n        pts.append((x, y))\n        return len(pts) - 1\n\n    edges = set()\n    for i, (x1, y1, x2, y2, _) in enumerate(raw_segs):\n        ts = sorted(splits[i])\n        clean_ts: List[float] = []\n        for t in ts:\n            if not clean_ts or t - clean_ts[-1] > 0.015:\n                clean_ts.append(t)\n        for ta, tb in zip(clean_ts, clean_ts[1:]):\n            xa, ya = x1 + ta * (x2 - x1), y1 + ta * (y2 - y1)\n            xb, yb = x1 + tb * (x2 - x1), y1 + tb * (y2 - y1)\n            if math.hypot(xb - xa, yb - ya) > 160.0:\n                u = _get_vid(xa, ya)\n                v = _get_vid(xb, yb)\n                if u != v:\n                    edges.add((min(u, v), max(u, v)))\n\n    # ۲) پیمایش وجوه داخلی (Half-Edge CCW)\n    adj: Dict[int, List[Tuple[float, int]]] = {i: [] for i in range(len(pts))}\n    for u, v in edges:\n        adj[u].append((math.atan2(pts[v][1] - pts[u][1], pts[v][0] - pts[u][0]), v))\n        adj[v].append((math.atan2(pts[u][1] - pts[v][1], pts[u][0] - pts[v][0]), u))\n    for u in adj:\n        adj[u].sort()\n\n    next_he: Dict[Tuple[int, int], Tuple[int, int]] = {}\n    for u, nbrs in adj.items():\n        k = len(nbrs)\n        for idx, (_, v) in enumerate(nbrs):\n            next_he[(v, u)] = (u, nbrs[(idx - 1) % k][1])\n\n    visited = set()\n    bays: List[Dict[str, Any]] = []\n    for he in list(next_he.keys()):\n        if he in visited:\n            continue\n        cyc: List[int] = []\n        cur = he\n        ok = True\n        while cur not in visited:\n            visited.add(cur)\n            cyc.append(cur[0])\n            cur = next_he.get(cur)\n            if cur is None or len(cyc) > 48:\n                ok = False\n                break\n        if not ok or cur != he or len(cyc) < 3:\n            continue\n        poly = [pts[i] for i in cyc]\n        area2 = sum(\n            poly[i][0] * poly[(i + 1) % len(poly)][1] - poly[(i + 1) % len(poly)][0] * poly[i][1]\n            for i in range(len(poly))\n        )\n        area_m2 = 0.5 * area2 / 1e6\n        if area_m2 < 0.45 or area_m2 > max_bay_area_m2:\n            continue\n\n        # حذف چشمه\u200cهای واقع داخل باکس راهپله (منوی ۹) یا بازشوهای تعریف\u200cشده\n        cx = sum(p[0] for p in poly) / len(poly)\n        cy = sum(p[1] for p in poly) / len(poly)\n        in_opening = False\n        for ox0, oy0, ox1, oy1 in (opening_boxes_xy_mm or ()):\n            if ox0 <= cx <= ox1 and oy0 <= cy <= oy1:\n                in_opening = True\n                break\n        if in_opening:\n            continue\n\n        bays.append({\n            "z_tos_mm": round(z_med, 1),\n            "area_m2": round(area_m2, 2),\n            "points_xy": _inset_polygon_xy(poly, 25.0),\n        })\n\n    return bays\n\n\ndef build_floor_slabs_payload(\n    snap: Any,\n    valid_stories: Sequence[str],\n    slab_system: str = "COMPOSITE_DECK",\n    slab_thickness_mm: float = 0.0,\n    stair_package: Optional[Any] = None,\n) -> List[Dict[str, Any]]:\n    """ساخت لیست دال\u200cهای طبقات انتخاب\u200cشده (از snap.slabs در صورت وجود، وگرنه خودکار از شبکه تیرها)."""\n    sys_key = str(slab_system or "COMPOSITE_DECK").upper().strip()\n    if sys_key not in ("COMPOSITE_DECK", "SOLID_SLAB", "CHROMITE_JOIST", "WAFFLE_SLAB"):\n        sys_key = "COMPOSITE_DECK"\n\n    # استخراج باکس راهپله (در صورت طراحی در منوی ۹) جهت خالی گذاشتن خودکار چاه پله\n    opening_boxes: List[Tuple[float, float, float, float]] = []\n    if stair_package is not None:\n        try:\n            bx = getattr(stair_package, "well_bbox_mm", None)\n            if bx and len(bx) == 4:\n                opening_boxes.append((float(bx[0]), float(bx[1]), float(bx[2]), float(bx[3])))\n        except Exception:\n            pass\n\n    slabs_out: List[Dict[str, Any]] = []\n    etabs_slabs = getattr(snap, "slabs", None) or {}\n    valid_set = set(valid_stories)\n\n    # گروهبندی تیرها به تفکیک طبقه\n    beams_by_st: Dict[str, List[Any]] = {}\n    for bm in snap.beams.values():\n        st = bm.story or "STORY1"\n        if st in valid_set:\n            beams_by_st.setdefault(st, []).append(bm)\n\n    for st in valid_stories:\n        # ۱) اولویت با دال\u200cهای واقعی استخراج\u200cشده از ETABS (AreaObj)\n        st_etabs = [sl for sl in etabs_slabs.values() if (sl.story or "STORY1") == st]\n        if st_etabs:\n            st_openings = [\n                [(p[0] * 1000.0, p[1] * 1000.0) for p in sl.points_xy_m]\n                for sl in st_etabs if getattr(sl, "is_opening", False) and len(sl.points_xy_m) >= 3\n            ]\n            for sl in st_etabs:\n                if getattr(sl, "is_opening", False) or len(sl.points_xy_m) < 3:\n                    continue\n                poly_mm = [(round(p[0] * 1000.0, 1), round(p[1] * 1000.0, 1)) for p in sl.points_xy_m]\n                cx = sum(p[0] for p in poly_mm) / len(poly_mm)\n                cy = sum(p[1] for p in poly_mm) / len(poly_mm)\n                if any(_point_in_poly_xy(cx, cy, op) for op in st_openings):\n                    continue\n                t_mm = float(slab_thickness_mm or getattr(sl, "thickness_mm", 0.0) or 0.0)\n                slabs_out.append({\n                    "id": f"SLAB_{st}_{sl.name}",\n                    "story": st,\n                    "slab_system": sys_key,\n                    "source": "ETABS_AREA",\n                    "z_tos_mm": round(float(sl.z_m) * 1000.0, 1),\n                    "thickness_mm": round(t_mm, 1),\n                    "points_xy": poly_mm,\n                })\n            continue\n\n        # ۲) تشخیص هوشمند خودکار چشمه\u200cهای کف از شبکه تیرهای طبقه\n        bays = _detect_story_bays_from_beams(beams_by_st.get(st, ()), opening_boxes_xy_mm=opening_boxes)\n        for idx_b, bay in enumerate(bays, start=1):\n            slabs_out.append({\n                "id": f"SLAB_{st}_B{idx_b}",\n                "story": st,\n                "slab_system": sys_key,\n                "source": "AUTO_BAY",\n                "z_tos_mm": bay["z_tos_mm"],\n                "thickness_mm": round(float(slab_thickness_mm or 0.0), 1),\n                "points_xy": bay["points_xy"],\n            })\n\n    return slabs_out\n\n\n# ==============================================================================\n# ۲) پاکسازی و ساخت بومی ۴ سیستم سقف در Tekla Structures Open API\n# ==============================================================================\ndef cleanup_previous_slab_objects(rt: TeklaRuntimeHandle, story_filter: str = "ALL") -> int:\n    """پاکسازی تمام دال\u200cها، ورق\u200cهای عرشه، تیرچه\u200cهای کرومیت و اعصاب وافل قبلی (SCP_ROLE=\'TEKLA_P4_SLAB\')."""\n    TSM = rt.TSM\n    sf = (story_filter or "ALL").strip().upper()\n    removed = 0\n    sel = rt.model.GetModelObjectSelector()\n    to_delete: List[Any] = []\n\n    for attr in ("CONTOURPLATE", "BEAM"):\n        et = getattr(TSM.ModelObject.ModelObjectEnum, attr, None)\n        if et is None:\n            continue\n        try:\n            en = sel.GetAllObjectsWithType(et)\n            while en.MoveNext():\n                obj = en.Current\n                if obj is None:\n                    continue\n                if _safe_get_uda_str(obj, "SCP_ROLE") != "TEKLA_P4_SLAB":\n                    continue\n                if sf != "ALL":\n                    st_u = _safe_get_uda_str(obj, "SCP_STORY").upper()\n                    if st_u and st_u != sf:\n                        continue\n                to_delete.append(obj)\n        except Exception:\n            pass\n\n    for obj in to_delete:\n        try:\n            if obj.Delete():\n                removed += 1\n        except Exception:\n            pass\n    return removed\n\n\ndef _clip_line_in_poly_x(poly: Sequence[Tuple[float, float]], x_val: float) -> List[Tuple[float, float]]:\n    """یافتن بازه\u200cهای [y_min, y_max] داخل پالیگون روی خط عمودی X = x_val."""\n    ys: List[float] = []\n    n = len(poly)\n    for i in range(n):\n        x1, y1 = poly[i]\n        x2, y2 = poly[(i + 1) % n]\n        if (x1 <= x_val < x2) or (x2 <= x_val < x1):\n            t = (x_val - x1) / ((x2 - x1) or 1e-12)\n            ys.append(y1 + t * (y2 - y1))\n    ys.sort()\n    return [(ys[k], ys[k + 1]) for k in range(0, len(ys) - 1, 2) if ys[k + 1] - ys[k] > 220.0]\n\n\ndef _clip_line_in_poly_y(poly: Sequence[Tuple[float, float]], y_val: float) -> List[Tuple[float, float]]:\n    """یافتن بازه\u200cهای [x_min, x_max] داخل پالیگون روی خط افقی Y = y_val."""\n    xs: List[float] = []\n    n = len(poly)\n    for i in range(n):\n        x1, y1 = poly[i]\n        x2, y2 = poly[(i + 1) % n]\n        if (y1 <= y_val < y2) or (y2 <= y_val < y1):\n            t = (y_val - y1) / ((y2 - y1) or 1e-12)\n            xs.append(x1 + t * (x2 - x1))\n    xs.sort()\n    return [(xs[k], xs[k + 1]) for k in range(0, len(xs) - 1, 2) if xs[k + 1] - xs[k] > 220.0]\n\n\ndef apply_all_floor_slabs_native(\n    rt: TeklaRuntimeHandle,\n    slab_items: List[Dict[str, Any]],\n    replace_existing: bool = True,\n    story_filter: str = "ALL",\n    progress_cb: Optional[Callable[[int, str], None]] = None,\n    pct_start: int = 94,\n    pct_end: int = 98,\n) -> TeklaSlabStats:\n    """ساخت بومی دال بتنی، ورق عرشه فولادی، تیرچه کرومیت یا اعصاب وافل در پنجره باز Tekla."""\n    sys_name = str((slab_items[0].get("slab_system") if slab_items else "") or "COMPOSITE_DECK").upper()\n    stats = TeklaSlabStats(slab_system=sys_name, bays_requested=len(slab_items))\n\n    if replace_existing:\n        stats.replaced_old = cleanup_previous_slab_objects(rt, story_filter=story_filter)\n    if not slab_items:\n        return stats\n\n    TSM, TSG = rt.TSM, rt.TSG\n    total = max(1, len(slab_items))\n\n    def _add_slab_plate(name: str, t_mm: float, pts_xy: Sequence[Sequence[float]], z_mid: float, mat: str, story: str, pclass: str, sub: str) -> bool:\n        if len(pts_xy) < 3:\n            return False\n        pl = TSM.ContourPlate()\n        pl.Name = name\n        pl.Profile.ProfileString = f"PL{int(round(max(2.0, t_mm)))}"\n        pl.Material.MaterialString = mat\n        pl.Class = str(pclass)\n        pl.AssemblyNumber.Prefix = "SL"\n        pl.PartNumber.Prefix = "sl"\n        pl.Position.Depth = TSM.Position.DepthEnum.MIDDLE\n        for pt in pts_xy:\n            pl.AddContourPoint(TSM.ContourPoint(TSG.Point(float(pt[0]), float(pt[1]), float(z_mid)), None))\n        if not pl.Insert():\n            return False\n        _safe_set_uda(pl, "SCP_ROLE", "TEKLA_P4_SLAB")\n        _safe_set_uda(pl, "SCP_SUBROLE", sub)\n        _safe_set_uda(pl, "SCP_STORY", story)\n        return True\n\n    def _add_rib_beam(name: str, prof: str, p1: Tuple[float, float, float], p2: Tuple[float, float, float], mat: str, story: str, pclass: str, sub: str) -> bool:\n        bm = TSM.Beam(TSG.Point(p1[0], p1[1], p1[2]), TSG.Point(p2[0], p2[1], p2[2]))\n        bm.Name = name\n        bm.Profile.ProfileString = prof\n        bm.Material.MaterialString = mat\n        bm.Class = str(pclass)\n        bm.AssemblyNumber.Prefix = "JB"\n        bm.PartNumber.Prefix = "jb"\n        bm.Position.Plane = TSM.Position.PlaneEnum.MIDDLE\n        bm.Position.Depth = TSM.Position.DepthEnum.MIDDLE\n        bm.Position.Rotation = TSM.Position.RotationEnum.TOP\n        if not bm.Insert():\n            return False\n        _safe_set_uda(bm, "SCP_ROLE", "TEKLA_P4_SLAB")\n        _safe_set_uda(bm, "SCP_SUBROLE", sub)\n        _safe_set_uda(bm, "SCP_STORY", story)\n        return True\n\n    for idx, sl in enumerate(slab_items, start=1):\n        st = str(sl.get("story", ""))\n        sys_k = str(sl.get("slab_system", "COMPOSITE_DECK")).upper()\n        pts_xy = [(float(p[0]), float(p[1])) for p in (sl.get("points_xy") or [])]\n        if len(pts_xy) < 3:\n            continue\n        z_tos = float(sl.get("z_tos_mm", 0.0))\n        t_usr = float(sl.get("thickness_mm", 0.0) or 0.0)\n        xs = [p[0] for p in pts_xy]\n        ys = [p[1] for p in pts_xy]\n        xmin, xmax = min(xs), max(xs)\n        ymin, ymax = min(ys), max(ys)\n        span_x, span_y = xmax - xmin, ymax - ymin\n\n        if sys_k == "COMPOSITE_DECK":\n            # ۱) ورق عرشه فولادی گالوانیزه پایین (PL2 در تراز Z_tos + 1mm) + دال بتنی مرکب C25/30 (ضخامت ۱۲۰mm)\n            t_conc = t_usr if t_usr >= 80.0 else 120.0\n            if _add_slab_plate(f"DECK_SHEET_{idx}", 2.0, pts_xy, z_tos + 1.0, "S235JR", st, "3", "DECK_SHEET"):\n                stats.deck_sheets += 1\n            if _add_slab_plate(f"DECK_CONC_{idx}", t_conc, pts_xy, z_tos + 2.0 + 0.5 * t_conc, "C25/30", st, "1", "CONC_SLAB"):\n                stats.concrete_plates += 1\n\n        elif sys_k == "SOLID_SLAB":\n            # ۲) دال بتنی توپر یکپارچه C25/30 (ضخامت پیش\u200cفرض ۱۵۰mm)\n            t_conc = t_usr if t_usr >= 80.0 else 150.0\n            if _add_slab_plate(f"SOLID_SLAB_{idx}", t_conc, pts_xy, z_tos + 0.5 * t_conc, "C25/30", st, "1", "CONC_SLAB"):\n                stats.concrete_plates += 1\n\n        elif sys_k == "CHROMITE_JOIST":\n            # ۳) تیرچه بلوک / کرومیت: تیرچه\u200cهای فولادی موازی دهانه کوتاه (گام ۷۰۰mm، ارتفاع ۱۸۰mm) + دال پوششی بتنی ۶۰mm\n            h_joist = 180.0\n            t_top = t_usr if t_usr >= 50.0 else 60.0\n            z_j_mid = z_tos + 0.5 * h_joist\n            step = 700.0\n            if span_x <= span_y:\n                # دهانه کوتاه در راستای X -> تیرچه\u200cها موازی X (در طول Y تکرار می\u200cشوند)\n                y_cur = ymin + 0.5 * step\n                n_j = 0\n                while y_cur < ymax - 180.0 and n_j < 14:\n                    for xa, xb in _clip_line_in_poly_y(pts_xy, y_cur):\n                        if _add_rib_beam(f"CHROMITE_J_{idx}_{n_j+1}", "HI180-5-8*100", (xa + 40.0, y_cur, z_j_mid), (xb - 40.0, y_cur, z_j_mid), "S235JR", st, "2", "CHROMITE_JOIST"):\n                            stats.joists_or_ribs += 1\n                    y_cur += step\n                    n_j += 1\n            else:\n                x_cur = xmin + 0.5 * step\n                n_j = 0\n                while x_cur < xmax - 180.0 and n_j < 14:\n                    for ya, yb in _clip_line_in_poly_x(pts_xy, x_cur):\n                        if _add_rib_beam(f"CHROMITE_J_{idx}_{n_j+1}", "HI180-5-8*100", (x_cur, ya + 40.0, z_j_mid), (x_cur, yb - 40.0, z_j_mid), "S235JR", st, "2", "CHROMITE_JOIST"):\n                            stats.joists_or_ribs += 1\n                    x_cur += step\n                    n_j += 1\n            if _add_slab_plate(f"CHROMITE_TOP_{idx}", t_top, pts_xy, z_tos + h_joist + 0.5 * t_top, "C25/30", st, "1", "CONC_SLAB"):\n                stats.concrete_plates += 1\n\n        elif sys_k == "WAFFLE_SLAB":\n            # ۴) دال مجوف دوطرفه وافل: اعصاب متعامد بتنی (150x220، گام ۸۰۰mm در X و Y) + دال رویه ۷۰mm\n            h_rib = 220.0\n            t_top = t_usr if t_usr >= 60.0 else 70.0\n            z_r_mid = z_tos + 0.5 * h_rib\n            step = 800.0\n            y_cur = ymin + 0.5 * step\n            ny = 0\n            while y_cur < ymax - 200.0 and ny < 10:\n                for xa, xb in _clip_line_in_poly_y(pts_xy, y_cur):\n                    if _add_rib_beam(f"WAFFLE_RX_{idx}_{ny+1}", "220*150", (xa + 40.0, y_cur, z_r_mid), (xb - 40.0, y_cur, z_r_mid), "C25/30", st, "1", "WAFFLE_RIB"):\n                        stats.joists_or_ribs += 1\n                y_cur += step\n                ny += 1\n            x_cur = xmin + 0.5 * step\n            nx = 0\n            while x_cur < xmax - 200.0 and nx < 10:\n                for ya, yb in _clip_line_in_poly_x(pts_xy, x_cur):\n                    if _add_rib_beam(f"WAFFLE_RY_{idx}_{nx+1}", "220*150", (x_cur, ya + 40.0, z_r_mid), (x_cur, yb - 40.0, z_r_mid), "C25/30", st, "1", "WAFFLE_RIB"):\n                        stats.joists_or_ribs += 1\n                x_cur += step\n                nx += 1\n            if _add_slab_plate(f"WAFFLE_TOP_{idx}", t_top, pts_xy, z_tos + h_rib + 0.5 * t_top, "C25/30", st, "1", "CONC_SLAB"):\n                stats.concrete_plates += 1\n\n        if progress_cb and (idx % 25 == 0 or idx == total):\n            pct = pct_start + int((pct_end - pct_start) * idx / total)\n            progress_cb(pct, f"ساخت بومی سقف ({sys_k}: {idx}/{total} چشمه)...")\n\n    return stats\n'
FIXED_WK_INCL_CUT_FN = 'def _sync_inclined_column_horizontal_cuts(rt: TeklaRuntimeHandle, col_obj: Any, item: Dict[str, Any]) -> None:\n    """\n    برش افقی قطعی دو سر ستون مایل (مانند D4, D9, D11, D5) دقیقاً در ترازهای Z_bot و Z_top با TSM.CutPlane:\n      - ابتدا دو انتهای ستون مایل در امتداد محور خودش به اندازه ext = 0.5*max(d,bf)*tan(alpha) + 120mm امتداد داده می\u200cشود\n        تا هیچ گوشه\u200cای کوتاه\u200cتر از تراز کف/سقف نماند.\n      - سپس با ۲ صفحه TSM.CutPlane (در Z_top با نرمال +Z برای حذف بالای سقف، و در Z_bot با نرمال -Z برای حذف زیر کف)\n        بریده می\u200cشود تا دهانه بالایی ستون مایل ۱۰۰٪ تخت و هم\u200cتراز T.O.S. طبقه باشد!\n    """\n    if not item.get("is_inclined", False) or col_obj is None:\n        return\n    try:\n        TSM, TSG = rt.TSM, rt.TSG\n        p0 = [float(item["start"][k]) for k in range(3)]\n        p1 = [float(item["end"][k]) for k in range(3)]\n        if p1[2] < p0[2]:\n            p0, p1 = p1, p0\n        dx, dy, dz = p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]\n        dh = math.hypot(dx, dy)\n        if dz < 200.0 or dh < 20.0:\n            return\n        L = math.sqrt(dx * dx + dy * dy + dz * dz)\n        ux, uy, uz = dx / L, dy / L, dz / L\n        hc = 0.5 * max(float(item.get("d_mm", 750.0) or 750.0), float(item.get("bf_mm", 750.0) or 750.0))\n        ext = hc * (dh / dz) + 120.0\n\n        col_obj.StartPoint = TSG.Point(p0[0] - ux * ext, p0[1] - uy * ext, p0[2] - uz * ext)\n        col_obj.EndPoint = TSG.Point(p1[0] + ux * ext, p1[1] + uy * ext, p1[2] + uz * ext)\n        col_obj.Modify()\n\n        # پاکسازی CutPlane/Fittingهای قبلی این ستون (ضد تکرار)\n        try:\n            en = col_obj.GetBooleans()\n            olds = []\n            while en.MoveNext():\n                bo = en.Current\n                if bo is not None and _safe_get_uda_str(bo, "SCP_ROLE") in ("INCL_COL_FIT", "INCL_COL_CUT"):\n                    olds.append(bo)\n            for bo in olds:\n                try:\n                    bo.Delete()\n                except Exception:\n                    pass\n        except Exception:\n            pass\n\n        cut_cls = getattr(TSM, "CutPlane", None) or getattr(TSM, "Fitting", None)\n        if cut_cls is None:\n            return\n\n        # ۱) برش افقی بالا در Z_top: نرمال (AxisX × AxisY = +Z) قسمت بالای تراز سقف را حذف می\u200cکند!\n        # ۲) برش افقی پایین در Z_bot: نرمال (AxisX × AxisY = -Z) قسمت زیر تراز کف را حذف می\u200cکند!\n        for pt_c, ay_vec in ((p1, (0.0, 1.0, 0.0)), (p0, (0.0, -1.0, 0.0))):\n            cp = cut_cls()\n            cp.Father = col_obj\n            cp.Plane = TSM.Plane()\n            cp.Plane.Origin = TSG.Point(pt_c[0], pt_c[1], pt_c[2])\n            cp.Plane.AxisX = TSG.Vector(1.0, 0.0, 0.0)\n            cp.Plane.AxisY = TSG.Vector(ay_vec[0], ay_vec[1], ay_vec[2])\n            if cp.Insert():\n                _safe_set_uda(cp, "SCP_ROLE", "INCL_COL_CUT")\n                _safe_set_uda(cp, "SCP_STORY", str(item.get("story", "")))\n    except Exception:\n        pass\n'
FIXED_CRN_INCL_CUT_FN = 'def _apply_inclined_col_end_fitting(b: _RigidNativeBuilder, bm_obj: Any, item: Dict[str, Any], gap_mm: float = 15.0) -> bool:\n    """\n    برش مایل قطعی (TSM.CutPlane) انتهای تیر موازی با دیواره ستون مایل برای جلوگیری ۱۰۰٪ از نفوذ تیر داخل حفره ستون باکس!\n      - نرمال صفحه برش = AxisX × AxisY = t_wall × vx_in که دقیقاً عمود بر دیواره مایل و به سمت داخل ستون (-u_in) اشاره می\u200cکند،\n        بنابراین کل بخش اضافی تیر داخل حفره ستون باکس را بدون خطا و با گپ یکنواخت ۱۵mm حذف می\u200cکند!\n    """\n    m_par = float(item.get("col_incl_slope_par", 0.0) or 0.0)\n    if bm_obj is None or m_par >= -0.015:\n        return False\n    try:\n        u_in = tuple(item["u_in"])\n        vx_in = tuple(item["vx_in"])\n        vy_up = tuple(item["vy_up"])\n        # بردار مماس بر دیواره ستون مایل در صفحه تیر (رو به بالا): t_wall = normalize(m_par * u_in + vy_up)\n        twx = m_par * u_in[0] + vy_up[0]\n        twy = m_par * u_in[1] + vy_up[1]\n        twz = m_par * u_in[2] + vy_up[2]\n        twl = math.sqrt(twx * twx + twy * twy + twz * twz) or 1.0\n        t_wall = (twx / twl, twy / twl, twz / twl)\n\n        # اطمینان از جهت درست نرمال (AxisX × AxisY باید هم\u200cجهت -u_in یعنی به سمت داخل ستون باشد تا قسمت داخل ستون حذف شود!)\n        nx = t_wall[1] * vx_in[2] - t_wall[2] * vx_in[1]\n        ny = t_wall[2] * vx_in[0] - t_wall[0] * vx_in[2]\n        nz = t_wall[0] * vx_in[1] - t_wall[1] * vx_in[0]\n        dot_in = nx * u_in[0] + ny * u_in[1] + nz * u_in[2]\n        if dot_in > 0.0:\n            ax_v, ay_v = vx_in, t_wall\n        else:\n            ax_v, ay_v = t_wall, vx_in\n\n        s_cl = _face_s(item, 0.0) + gap_mm * math.sqrt(1.0 + m_par * m_par)\n        p_fit = _pt_local(item, s_cl, 0.0, 0.0)\n\n        # پاکسازی برش قبلی روی این تیر (ضد تکرار)\n        try:\n            en = bm_obj.GetBooleans()\n            olds = []\n            while en.MoveNext():\n                bo = en.Current\n                if bo is not None and _safe_get_uda_str(bo, "SCP_ROLE") == "RIGID_CONN":\n                    olds.append(bo)\n            for bo in olds:\n                try:\n                    bo.Delete()\n                except Exception:\n                    pass\n        except Exception:\n            pass\n\n        cut_cls = getattr(b.TSM, "CutPlane", None) or getattr(b.TSM, "Fitting", None)\n        if cut_cls is None:\n            return False\n\n        cp = cut_cls()\n        cp.Father = bm_obj\n        cp.Plane = b.TSM.Plane()\n        cp.Plane.Origin = b._pt3(p_fit)\n        cp.Plane.AxisX = b.TSG.Vector(float(ax_v[0]), float(ax_v[1]), float(ax_v[2]))\n        cp.Plane.AxisY = b.TSG.Vector(float(ay_v[0]), float(ay_v[1]), float(ay_v[2]))\n        if cp.Insert():\n            _safe_set_uda(cp, "SCP_ROLE", "RIGID_CONN")\n            _safe_set_uda(cp, "SCP_TYPE", str(item.get("type_id", "")))\n            _safe_set_uda(cp, "SCP_STORY", str(item.get("story", "")))\n            return True\n    except Exception:\n        pass\n    return False\n'
PB_FB_STUDS_SNIPPET = '                        # گل\u200cمیخ\u200cهای برش\u200cگیر کله\u200cدار (Headed Studs — ۴ عدد روی وجه بالایی صفحه کاشت FB_EMB به سمت داخل بتن دال!)\n                        _st_n = min(4, max(2, int(getattr(_fb, "stud_count", 4) or 4)))\n                        _st_d = max(12.0, float(getattr(_fb, "stud_diam_mm", 16.0) or 16.0))\n                        _st_h = max(65.0, float(getattr(_fb, "stud_hef_mm", 100.0) or 100.0))\n                        _st_hd = round(max(_st_d + 10.0, 1.65 * _st_d), 0)\n                        _st_hh = 10.0\n                        _y_emb_top = _y_emb_mid + 0.5 * _emb_t\n                        _st_offs = (\n                            [(-0.28 * _emb_l, -0.28 * _emb_w), (0.28 * _emb_l, -0.28 * _emb_w),\n                             (0.28 * _emb_l, 0.28 * _emb_w), (-0.28 * _emb_l, 0.28 * _emb_w)]\n                            if _st_n >= 4 else\n                            [(-0.26 * _emb_l, 0.0), (0.26 * _emb_l, 0.0)]\n                        )\n                        _studs_list = [\n                            {\n                                "p_base": [round(v, 2) for v in _rb_fb.point_from_end("I", _s_mm + ds_l, _x_top_s + dx_w, _y_emb_top)],\n                                "p_shank_top": [round(v, 2) for v in _rb_fb.point_from_end("I", _s_mm + ds_l, _x_top_s + dx_w, _y_emb_top + _st_h - _st_hh)],\n                                "p_head_top": [round(v, 2) for v in _rb_fb.point_from_end("I", _s_mm + ds_l, _x_top_s + dx_w, _y_emb_top + _st_h)],\n                                "d_mm": round(_st_d, 1),\n                                "head_d_mm": round(_st_hd, 1),\n                            }\n                            for ds_l, dx_w in _st_offs\n                        ]\n'
BFN_ADD_STUDS_SNIPPET = '            # گل\u200cمیخ\u200cهای برش\u200cگیر کله\u200cدار (Headed Studs — میلگرد استوانه\u200cای + سرکله پهن جوش\u200cشده روی FB_EMB به سمت داخل بتن دال!)\n            for idx_sd, sd in enumerate(leg.get("studs") or [], start=1):\n                d_s = int(round(max(12.0, float(sd.get("d_mm", 16.0) or 16.0))))\n                d_hd = int(round(max(d_s + 10.0, float(sd.get("head_d_mm", 26.0) or 26.0))))\n                shk = b.TSM.Beam(b._pt3(sd["p_base"]), b._pt3(sd["p_shank_top"]))\n                shk.Name = f"FB_STUD_{bm_lbl}_{st_idx}{side}_{idx_sd}"\n                shk.Profile.ProfileString = f"D{d_s}"\n                shk.Material.MaterialString = "S235JR"\n                shk.Class = "7"\n                shk.AssemblyNumber.Prefix = "ST"\n                shk.PartNumber.Prefix = "st"\n                shk.Position.Plane = b.TSM.Position.PlaneEnum.MIDDLE\n                shk.Position.Depth = b.TSM.Position.DepthEnum.MIDDLE\n                if shk.Insert():\n                    _safe_set_uda(shk, "SCP_ROLE", "TEKLA_P4_BF")\n                    _safe_set_uda(shk, "SCP_SUBROLE", "FLY_BRACE_STUD")\n                    _safe_set_uda(shk, "SCP_STORY", story)\n                    if emb_pl is not None:\n                        b.add_weld(emb_pl, shk, 5.0, shop_weld=True, both_sides=False)\n                hd = b.TSM.Beam(b._pt3(sd["p_shank_top"]), b._pt3(sd["p_head_top"]))\n                hd.Name = f"FB_STUDHD_{bm_lbl}_{st_idx}{side}_{idx_sd}"\n                hd.Profile.ProfileString = f"D{d_hd}"\n                hd.Material.MaterialString = "S235JR"\n                hd.Class = "7"\n                hd.AssemblyNumber.Prefix = "ST"\n                hd.PartNumber.Prefix = "st"\n                hd.Position.Plane = b.TSM.Position.PlaneEnum.MIDDLE\n                hd.Position.Depth = b.TSM.Position.DepthEnum.MIDDLE\n                if hd.Insert():\n                    _safe_set_uda(hd, "SCP_ROLE", "TEKLA_P4_BF")\n                    _safe_set_uda(hd, "SCP_SUBROLE", "FLY_BRACE_STUD")\n                    _safe_set_uda(hd, "SCP_STORY", story)\n                    if shk is not None:\n                        b.add_weld(shk, hd, 4.0, shop_weld=True, both_sides=False)\n'
SLAB_MODEL_SNIPPET = '\n\n@dataclass\nclass SlabData:\n    """هندسه یک پنل دال یا بازشو (AreaObj) استخراج\u200cشده از ETABS."""\n    name: str\n    story: str\n    section_name: str = ""\n    is_opening: bool = False\n    thickness_mm: float = 150.0\n    slab_type: str = "SLAB"\n    z_m: float = 0.0\n    points_xy_m: List[Tuple[float, float]] = field(default_factory=list)\n'
ETABS_SLAB_EXTRACTOR_FN = '\n    def _extract_slabs_and_openings(self, snap: StructuralModelSnapshot) -> None:\n        """استخراج اختیاری و سریع پنل\u200cهای دال کف و بازشوها (AreaObj) از ETABS برای مدل\u200cسازی بومی سقف در Tekla."""\n        try:\n            sm = getattr(self.client, "sap_model", None)\n            if sm is None or not hasattr(sm, "AreaObj"):\n                return\n            ao = sm.AreaObj\n            pa = getattr(sm, "PropArea", None)\n            res = ao.GetNameList()\n            if not res or len(res) < 2 or not res[1]:\n                return\n            names = list(res[1])\n            from core.models import SlabData\n            thick_cache: Dict[str, Tuple[float, str]] = {}\n\n            for nm in names:\n                try:\n                    # بررسی بازشو بودن\n                    is_op = False\n                    try:\n                        ro = ao.GetOpening(nm)\n                        if isinstance(ro, (list, tuple)) and len(ro) >= 1:\n                            is_op = bool(ro[0])\n                    except Exception:\n                        pass\n\n                    rp = ao.GetPoints(nm)\n                    if not rp or len(rp) < 2 or not rp[1]:\n                        continue\n                    pt_names = list(rp[1])\n                    if len(pt_names) < 3:\n                        continue\n                    coords = []\n                    zs = []\n                    for pnm in pt_names:\n                        rc = sm.PointObj.GetCoordCartesian(pnm)\n                        if rc and len(rc) >= 3:\n                            coords.append((float(rc[0]), float(rc[1])))\n                            zs.append(float(rc[2]))\n                    if len(coords) < 3 or not zs:\n                        continue\n                    # فقط المان\u200cهای افقی (سقف/دال — نه دیوارهای قائم!)\n                    if (max(zs) - min(zs)) > 0.25:\n                        continue\n                    z_avg = sum(zs) / len(zs)\n\n                    story_nm = ""\n                    try:\n                        rs = ao.GetLabelFromName(nm)\n                        if rs and len(rs) >= 2:\n                            story_nm = str(rs[1] or "")\n                    except Exception:\n                        pass\n                    if not story_nm:\n                        continue\n\n                    sec_nm = ""\n                    try:\n                        rpr = ao.GetProperty(nm)\n                        if rpr and len(rpr) >= 1:\n                            sec_nm = str(rpr[0] or "")\n                    except Exception:\n                        pass\n\n                    t_mm, stype = 150.0, "SLAB"\n                    if sec_nm and not is_op:\n                        if sec_nm in thick_cache:\n                            t_mm, stype = thick_cache[sec_nm]\n                        elif pa is not None:\n                            try:\n                                rsl = pa.GetSlab(sec_nm)\n                                if rsl and len(rsl) >= 4 and float(rsl[3] or 0) > 0:\n                                    t_mm = float(rsl[3]) * 1000.0\n                                    stype = "SLAB"\n                            except Exception:\n                                try:\n                                    rdk = pa.GetDeck(sec_nm)\n                                    if rdk and len(rdk) >= 4:\n                                        t_mm = max(100.0, float(rdk[3] or 0.12) * 1000.0)\n                                        stype = "DECK"\n                                except Exception:\n                                    pass\n                            thick_cache[sec_nm] = (t_mm, stype)\n\n                    snap.slabs[str(nm)] = SlabData(\n                        name=str(nm),\n                        story=story_nm,\n                        section_name=sec_nm,\n                        is_opening=is_op,\n                        thickness_mm=round(t_mm, 1),\n                        slab_type="OPENING" if is_op else stype,\n                        z_m=round(z_avg, 4),\n                        points_xy_m=coords,\n                    )\n                except Exception:\n                    continue\n            if snap.slabs:\n                self.log.info(f"تعداد پنل\u200cهای دال و بازشوی استخراج\u200cشده از ETABS: {len(snap.slabs)}")\n        except Exception:\n            pass\n'

def _read_lf(p: Path) -> str:
    return p.read_bytes().decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")


def _write_lf(p: Path, text: str) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8", newline="\n")


def _patch_file(rel_path: str, transform_fn, check_py: bool = True) -> None:
    p = Path(rel_path)
    if not p.exists():
        raise FileNotFoundError(f"فایل یافت نشد: {rel_path}")
    orig = _read_lf(p)
    upd, notes = transform_fn(orig)
    if upd == orig:
        print(f"[OK  ] {rel_path}: قبلاً به‌روز است.")
        return
    _write_lf(p, upd)
    if check_py:
        try:
            py_compile.compile(str(p), doraise=True)
        except Exception as exc:
            _write_lf(p, orig)
            raise RuntimeError(f"خطای سینتکس در {rel_path} (بازگردانی شد): {exc}") from exc
    print(f"[DONE] {rel_path}: {', '.join(notes)}")


def _write_new_module(rel_path: str, content: str) -> None:
    p = Path(rel_path)
    if p.exists() and _read_lf(p) == content:
        print(f"[OK  ] {rel_path}: به‌روز است.")
        return
    _write_lf(p, content)
    py_compile.compile(str(p), doraise=True)
    print(f"[DONE] {rel_path}: نوشته و کامپایل شد ({len(content.splitlines())} خط).")


def _patch_worker(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    # ۱) ایمپورت _safe_get_uda_str و apply_all_floor_slabs_native
    old_imp = "from tekla_link.conn_simple_native import apply_all_simple_connections_native, index_existing_tekla_parts\n"
    new_imp = "from tekla_link.conn_simple_native import _safe_get_uda_str, apply_all_simple_connections_native, index_existing_tekla_parts\n"
    if "_safe_get_uda_str" not in text.split("def _write_json_atomic")[0] and old_imp in text:
        text = text.replace(old_imp, new_imp, 1)
        notes.append("imported _safe_get_uda_str")

    if "from tekla_link.slab_deck_native import apply_all_floor_slabs_native" not in text:
        anc_i = "from tekla_link.bracing_flybrace_native import apply_all_bracing_flybrace_stiffeners_native\n"
        assert anc_i in text
        text = text.replace(anc_i, anc_i + "from tekla_link.slab_deck_native import apply_all_floor_slabs_native\n", 1)
        notes.append("imported apply_all_floor_slabs_native")

    # ۲) جایگزینی/نصب _sync_inclined_column_horizontal_cuts با TSM.CutPlane دوطرفه (Z_top +Z و Z_bot -Z)
    if "def _sync_inclined_column_horizontal_cuts(" in text:
        if "INCL_COL_CUT" not in text:
            pat = re.compile(r"def _sync_inclined_column_horizontal_cuts\(.*?(?=\n\ndef _insert_column\()", re.S)
            m = pat.search(text)
            assert m
            text = text[: m.start()] + FIXED_WK_INCL_CUT_FN.rstrip() + text[m.end() :]
            notes.append("upgraded _sync_inclined_column_horizontal_cuts to directional TSM.CutPlane (+Z top / -Z bot)")
    else:
        text = text.replace("def _insert_column(", FIXED_WK_INCL_CUT_FN + "\n\ndef _insert_column(", 1)
        notes.append("added _sync_inclined_column_horizontal_cuts")

    if "_sync_inclined_column_horizontal_cuts(rt, col, item)" not in text:
        text = text.replace(
            "    _align_column_to_etabs_angle(rt, col, item)\n",
            "    _align_column_to_etabs_angle(rt, col, item)\n    _sync_inclined_column_horizontal_cuts(rt, col, item)\n",
            1,
        )
    if '_sync_inclined_column_horizontal_cuts(rt, part_obj_by_id[c["id"]], c)' not in text:
        text = text.replace(
            '            _align_column_to_etabs_angle(rt, part_obj_by_id[c["id"]], c)\n',
            '            _align_column_to_etabs_angle(rt, part_obj_by_id[c["id"]], c)\n            _sync_inclined_column_horizontal_cuts(rt, part_obj_by_id[c["id"]], c)\n',
            1,
        )

    # ۳) اجرای بومی دال‌ها و سقف طبقات در worker.py (حتی اگر تیک خاموش باشد، سقف‌های قدیمی پاکسازی شوند)
    if "apply_all_floor_slabs_native(" not in text:
        anc_c = '    _prog(96, "ثبت نهایی تغییرات در پنجره Tekla (CommitChanges)...")\n'
        assert anc_c in text
        inj_sl = (
            '    slab_items = payload.get("floor_slabs") or []\n'
            '    slab_stats_dict: Dict[str, Any] = {}\n'
            '    if slab_items or payload.get("cleanup_slabs_if_empty", False):\n'
            '        if slab_items:\n'
            '            _prog(94, f"ساخت بومی سقف و دال طبقات ({len(slab_items)} چشمه — {slab_items[0].get(\'slab_system\', \'\')})...")\n'
            '        rt.model.CommitChanges()\n'
            '        sl_st = apply_all_floor_slabs_native(\n'
            '            rt, slab_items, replace_existing=True, story_filter=str(payload.get("story_filter", "ALL")),\n'
            '            progress_cb=_prog, pct_start=94, pct_end=97,\n'
            '        )\n'
            '        slab_stats_dict = sl_st.to_dict()\n\n'
        )
        text = text.replace(anc_c, inj_sl + anc_c, 1)
        text = text.replace(
            '        "bracing_and_flybrace": bf_stats_dict,\n',
            '        "bracing_and_flybrace": bf_stats_dict,\n        "floor_slabs": slab_stats_dict,\n',
            1,
        )
        notes.append("wired native floor slab / deck builder into worker.py")

    return text, notes


def _patch_conn_rigid_native(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    pat = re.compile(r"def _apply_inclined_col_end_fitting\(.*?(?=\n\ndef _build_wfp_native\()", re.S)
    m = pat.search(text)
    if m and ("_m_incl" in m.group(0) or "CutPlane" not in m.group(0)):
        text = text[: m.start()] + FIXED_CRN_INCL_CUT_FN.rstrip() + text[m.end() :]
        notes.append("FIXED _m_incl NameError & upgraded inclined BFP/TREE beam end cut to directional TSM.CutPlane (zero column box penetration!)")
    return text, notes


def _patch_bracing_flybrace_native(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if "FLY_BRACE_STUD" not in text:
        anc = '            if emb_pl is not None:\n                stats.flybrace_plates += 1\n'
        assert anc in text
        text = text.replace(anc, anc + "\n" + BFN_ADD_STUDS_SNIPPET, 1)
        notes.append("added 3D Headed Shear Studs (shank + cap head welded to FB_EMB) on every Fly-Brace")
    return text, notes


def _patch_payload_builder(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    if "include_slabs: bool = False" not in text:
        old_o = "    include_web_stiffeners: bool = True\n"
        new_o = (
            old_o
            + "    include_slabs: bool = False\n"
            + '    slab_system: str = "COMPOSITE_DECK"\n'
            + "    slab_thickness_mm: float = 0.0\n"
        )
        assert old_o in text
        text = text.replace(old_o, new_o, 1)
        notes.append("added include_slabs, slab_system & slab_thickness_mm to TeklaTransferOptions")

    if "stair_package: Optional[Any] = None," not in text:
        old_p = "    beam_bracing_results: Optional[Sequence[Any]] = None,\n"
        new_p = old_p + "    stair_package: Optional[Any] = None,\n"
        assert old_p in text
        text = text.replace(old_p, new_p, 1)
        notes.append("added stair_package param to build_tekla_frame_payload")

    # افزودن گل‌میخ‌های کله‌دار به legs در بخش Fly-Brace
    if '"studs": _studs_list,' not in text:
        anc_leg = '                        _legs_list.append({\n'
        assert anc_leg in text
        text = text.replace(anc_leg, PB_FB_STUDS_SNIPPET + anc_leg, 1)
        text = text.replace(
            '                            "emb_pts_world": _emb_pts,\n',
            '                            "emb_pts_world": _emb_pts,\n                            "studs": _studs_list,\n',
            1,
        )
        notes.append("added 4x 3D Headed Studs geometry to every Fly-Brace FB_EMB payload")

    # تولید payload دال و سقف طبقات (۴ سیستم اجرایی ایران)
    if '"floor_slabs": floor_slabs_out,' not in text:
        anc_ret = '    return {\n        "schema_version": "1.0",\n'
        slab_gen = (
            "    floor_slabs_out: List[Dict[str, Any]] = []\n"
            "    if opts.include_slabs:\n"
            "        from tekla_link.slab_deck_native import build_floor_slabs_payload\n"
            "        floor_slabs_out = build_floor_slabs_payload(\n"
            "            snap, [s for s, _ in story_elevs],\n"
            "            slab_system=opts.slab_system,\n"
            "            slab_thickness_mm=opts.slab_thickness_mm,\n"
            "            stair_package=stair_package,\n"
            "        )\n\n"
        )
        assert anc_ret in text
        text = text.replace(anc_ret, slab_gen + anc_ret, 1)
        text = text.replace(
            '        "web_stiffeners": web_stiffeners_out,\n',
            '        "web_stiffeners": web_stiffeners_out,\n        "floor_slabs": floor_slabs_out,\n        "cleanup_slabs_if_empty": True,\n',
            1,
        )
        notes.append("generated floor_slabs payload (ETABS AreaObj or automatic Planar Bay Decomposition)")

    return text, notes


def _patch_tekla_init(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if "stair_package: Optional[Any] = None," not in text:
        text = text.replace(
            "        beam_bracing_results: Optional[Sequence[Any]] = None,\n",
            "        beam_bracing_results: Optional[Sequence[Any]] = None,\n        stair_package: Optional[Any] = None,\n",
            1,
        )
        text = text.replace(
            "            beam_bracing_results=beam_bracing_results,\n",
            "            beam_bracing_results=beam_bracing_results,\n            stair_package=stair_package,\n",
            1,
        )
        notes.append("forwarded stair_package into build_tekla_frame_payload")
    if '"floor_slabs": len(payload.get("floor_slabs") or [])' not in text:
        text = text.replace(
            '                "web_stiffeners": len(payload.get("web_stiffeners") or []),\n',
            '                "web_stiffeners": len(payload.get("web_stiffeners") or []),\n                "floor_slabs": len(payload.get("floor_slabs") or []),\n',
            1,
        )
    if 'sl = st.get("floor_slabs")' not in text:
        old_bf = '                        bf_txt = f" | گاست:{bf.get(\'gussets_built\',0)}، Fly-Brace:{bf.get(\'flybraces_built\',0)}، سخت‌کننده:{bf.get(\'web_stiff_plates\',0)}" if bf else ""\n'
        if old_bf in text:
            new_bf = (
                old_bf
                + '                        sl = st.get("floor_slabs") or {}\n'
                + '                        sl_txt = f" | سقف({sl.get(\'slab_system\',\'\')}):{sl.get(\'concrete_plates\',0)} پنل" if sl.get("concrete_plates", 0) > 0 else ""\n'
            )
            text = text.replace(old_bf, new_bf, 1)
            text = text.replace("{cc_txt}{bf_txt})", "{cc_txt}{bf_txt}{sl_txt})", 1)
            notes.append("displayed floor slab counts in Tekla live summary")
    return text, notes


def _patch_models(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if "class SlabData:" not in text:
        anc = "\n@dataclass\nclass StructuralModelSnapshot:"
        assert anc in text
        text = text.replace(anc, SLAB_MODEL_SNIPPET + "\n" + anc, 1)
        notes.append("added SlabData dataclass")
    if "slabs: Dict[str, SlabData]" not in text:
        text = text.replace(
            "    beam_crossings: List[BeamCrossingData] = field(default_factory=list)\n",
            "    beam_crossings: List[BeamCrossingData] = field(default_factory=list)\n    slabs: Dict[str, SlabData] = field(default_factory=dict)\n",
            1,
        )
        old_fd = "        snap.link_references()\n"
        new_fd = (
            '        for k, v in data.get("slabs", {}).items():\n'
            '            sv = dict(v)\n'
            '            sv["points_xy_m"] = [tuple(pt) for pt in sv.get("points_xy_m", [])]\n'
            '            snap.slabs[k] = SlabData(**sv)\n'
            "        snap.link_references()\n"
        )
        assert old_fd in text
        text = text.replace(old_fd, new_fd, 1)
        notes.append("added slabs field + backward-compatible JSON serialization in StructuralModelSnapshot")
    return text, notes


def _patch_extractors(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if "def _extract_slabs_and_openings(" not in text:
        old_ret = "        snap.diagnostics = self.diag.to_list()\n        return snap\n"
        new_ret = (
            "        self._extract_slabs_and_openings(snap)\n"
            "        snap.diagnostics = self.diag.to_list()\n"
            "        return snap\n"
        )
        assert old_ret in text
        text = text.replace(old_ret, new_ret, 1)
        text = text.replace(
            "    def _build_joints_topology(",
            ETABS_SLAB_EXTRACTOR_FN.lstrip("\n") + "\n    def _build_joints_topology(",
            1,
        )
        notes.append("added live ETABS AreaObj slab & opening extraction (_extract_slabs_and_openings)")
    return text, notes


def _patch_backend_api(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if "include_slabs=" not in text:
        old_o = '                include_web_stiffeners=bool(od.get("include_web_stiffeners", True)),\n'
        new_o = (
            old_o
            + '                include_slabs=bool(od.get("include_slabs", False)),\n'
            + '                slab_system=str(od.get("slab_system", "COMPOSITE_DECK") or "COMPOSITE_DECK"),\n'
            + '                slab_thickness_mm=float(od.get("slab_thickness_mm", 0.0) or 0.0),\n'
        )
        assert old_o in text
        text = text.replace(old_o, new_o, 1)
        notes.append("wired include_slabs & slab_system options in start_send_to_tekla_live")

    if "stair_package=self.stair_package," not in text.split("def start_send_to_tekla_live")[1][:4500]:
        old_s = (
            "                gusset_results=self.gusset_results or None,\n"
            "                beam_bracing_results=self.beam_bracing_results or None,\n"
        )
        new_s = old_s + "                stair_package=self.stair_package,\n"
        assert old_s in text
        text = text.replace(old_s, new_s, 1)
        notes.append("forwarded stair_package to exclude stairwell opening from floor slabs")
    return text, notes


def _patch_index_html(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if 'id="ifcSlabs"' not in text:
        old_st = '            <label class="chk"><input type="checkbox" id="ifcStair" checked /> راهپله</label>\n'
        new_st = (
            old_st
            + '            <label class="chk"><input type="checkbox" id="ifcSlabs" checked /> بتن سقف و دال طبقات</label>\n'
            + '            <div class="field"><label>سیستم سقف:</label>\n'
            + '              <select id="ifcSlabType" style="width:165px;">\n'
            + '                <option value="COMPOSITE_DECK" selected>عرشه فولادی (Metal Deck)</option>\n'
            + '                <option value="SOLID_SLAB">دال بتنی توپر (Solid Slab)</option>\n'
            + '                <option value="CHROMITE_JOIST">تیرچه بلوک / کرومیت</option>\n'
            + '                <option value="WAFFLE_SLAB">دال مجوف دوطرفه (وافل)</option>\n'
            + '              </select>\n'
            + '            </div>\n'
        )
        assert old_st in text
        text = text.replace(old_st, new_st, 1)
        notes.append("added Floor Slab checkbox & 4-system selector dropdown in Menu 10")
    return text, notes


def _patch_app_js(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if "include_slabs:" not in text:
        old_ws = "      include_web_stiffeners: $('ifcWebStiff') ? $('ifcWebStiff').checked : true,\n"
        new_ws = (
            old_ws
            + "      include_slabs: $('ifcSlabs') ? $('ifcSlabs').checked : false,\n"
            + "      slab_system: $('ifcSlabType') ? $('ifcSlabType').value : 'COMPOSITE_DECK',\n"
        )
        assert old_ws in text
        text = text.replace(old_ws, new_ws, 1)
        notes.append("passed include_slabs & slab_system from Menu 10 to Tekla Live Bridge")
    return text, notes


def main() -> None:
    print("=" * 94)
    print("پچ یکپارچه: اصلاح برش مایل ستون/تیر صلب + گل‌میخ‌های Fly-Brace + ۴ سیستم سقف بتنی در Tekla")
    print("=" * 94)
    _write_new_module("tekla_link/slab_deck_native.py", SLAB_DECK_NATIVE_PY)
    _patch_file("core/models.py", _patch_models, check_py=True)
    _patch_file("core/extractors.py", _patch_extractors, check_py=True)
    _patch_file("tekla_link/worker.py", _patch_worker, check_py=True)
    _patch_file("tekla_link/conn_rigid_native.py", _patch_conn_rigid_native, check_py=True)
    _patch_file("tekla_link/bracing_flybrace_native.py", _patch_bracing_flybrace_native, check_py=True)
    _patch_file("tekla_link/payload_builder.py", _patch_payload_builder, check_py=True)
    _patch_file("tekla_link/__init__.py", _patch_tekla_init, check_py=True)
    _patch_file("ui_web/backend_api.py", _patch_backend_api, check_py=True)
    _patch_file("ui_web/assets/index.html", _patch_index_html, check_py=False)
    _patch_file("ui_web/assets/app.js", _patch_app_js, check_py=False)
    print("=" * 94)
    print("✔ هر ۳ قابلیت با موفقیت نصب شدند! حالا 'python main.py' را اجرا کن:")
    print("  1. در منوی ۱۰ نوع سقف (عرشه فولادی / دال توپر / تیرچه کرومیت / وافل) را انتخاب کن و دکمه سبز Tekla را بزن.")
    print("  2. تیر صلب روی ستون مایل حالا با CutPlane مایل ۱۵mm بیرون دیواره بریده می‌شود و گل‌میخ‌های Fly-Brace داخل بتن می‌روند!")


if __name__ == "__main__":
    main()
