# -*- coding: utf-8 -*-
"""
tekla_link/slab_deck_native.py (نسخه حرفه‌ای ۴ — تیرچه خرپایی سه‌بعدی مثلثی + برش عرشه دور ورق‌های BFP/درختی + پارامتریک کامل!)
مدل‌سازی سه‌بعدی بومی ۵ سیستم سقف رایج ایران در Tekla Structures Open API:
  1. COMPOSITE_DECK  — عرشه فولادی واقعی S.A.P. 75-305-915 (پارامتریک):
       • ورق گالوانیزه ذوزنقه‌ای واقعی با TSM.PolyBeam (گام 305mm، ارتفاع 70mm، دره 120mm، تاج 120mm)
       • برش و عقب‌نشینی خودکار ورق عرشه دور تمام ورق‌های بال بالایی اتصالات گیردار (BFP / WFP / TREE_SPLICE) با کلیرانس 25mm -> صفر تداخل با ورق و پیچ بال!
       • نشیمن تمیز 50mm روی لبه بال تیرهای عادی (صفر تداخل ورق‌های دو چشمه مجاور)
       • دال بتنی رویه پارامتریک (پیش‌فرض 60mm) بالای تاج + گل‌میخ‌های برش‌گیر پارامتریک (قطر/فاصله/طول، خارج از ناحیه حفاظت‌شده و دور از ورق‌های BFP/درختی)
  2. CONCRETE_JOIST  — تیرچه بلوک بتنی پاشنه‌دار واقعی نشریه ۵۴۳ (پارامتریک — خرپای سه‌بعدی A-Frame!):
       • پاشنه بتنی افقی واقعی 50×120 (کالیبره‌شده با GetSolid -> هرگز ایستاده نمی‌افتد!)
       • ۲ میلگرد طولی کششی پایین درون پاشنه بتنی (با بیرون‌زدگی مهاری +60mm در دو انتها)
       • ۱ میلگرد طولی بالایی در رأس خرپا
       • ۲ میلگرد زیگزاگ مورب سه‌بعدی چپ و راست (پایین 72mm از هم دور داخل پاشنه، بالا روی میلگرد بالایی به هم می‌رسند!)
       • بلوک‌های سفالی نارنجی (بریده‌شده تمیز حول کلاف میانی) + بتن پوششی بالا
  3. CHROMITE_JOIST  — تیرچه کرومیت فولادی + یونولیت (پارامتریک — کالیبراسیون خوابیده واقعی تسمه پایین و بال بالا!):
       • تسمه زیرین PL8×120 خوابیده افقی واقعی + بال بالا PL8×40 خوابیده افقی واقعی (تضمین ۱۰۰٪ روی GetSolid!)
       • میلگرد زیگزاگ پیوسته D10 کاملاً محصور بین دو تسمه (صفر بیرون‌زدگی از زیر یا انتها!)
       • یونولیت سفید بین تیرچه‌ها (بریده‌شده حول کلاف میانی) + بتن پوششی بالا
  4. WAFFLE_SLAB     — دال مجوف دوطرفه وافل (پارامتریک — گام قالب، عرض/ارتفاع عصب، ضخامت رویه، صفر تداخل اعصاب!)
  5. SOLID_SLAB      — دال بتنی توپر یکپارچه (ضخامت پارامتریک) با حذف بازشوها و چاه‌پله‌ها
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from tekla_link.runtime_loader import TeklaRuntimeHandle
from tekla_link.conn_simple_native import _safe_get_uda_str, _safe_set_uda


VALID_SLAB_SYSTEMS = ("COMPOSITE_DECK", "CHROMITE_JOIST", "CONCRETE_JOIST", "WAFFLE_SLAB", "SOLID_SLAB")


@dataclass
class TeklaSlabStats:
    slab_system: str = "COMPOSITE_DECK"
    source: str = "AUTO_BAY"
    concrete_material_used: str = "C25/30"
    bays_requested: int = 0
    concrete_plates: int = 0
    deck_sheets: int = 0
    deck_notched_for_rigid: int = 0
    joists_or_ribs: int = 0
    blocks_or_studs: int = 0
    replaced_old: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "slab_system": self.slab_system,
            "source": self.source,
            "concrete_material_used": self.concrete_material_used,
            "bays_requested": self.bays_requested,
            "concrete_plates": self.concrete_plates,
            "deck_sheets": self.deck_sheets,
            "deck_notched_for_rigid": self.deck_notched_for_rigid,
            "joists_or_ribs": self.joists_or_ribs,
            "blocks_or_studs": self.blocks_or_studs,
            "replaced_old": self.replaced_old,
        }


# ==============================================================================
# ۱) استخراج چشمه کف + نواحی ممنوعه ورق بال اتصالات گیردار (BFP / WFP / TREE_SPLICE)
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


def _clean_poly_xy(poly: Sequence[Tuple[float, float]], min_edge_mm: float = 15.0) -> List[Tuple[float, float]]:
    out: List[Tuple[float, float]] = []
    for x, y in poly:
        fx, fy = round(float(x), 1), round(float(y), 1)
        if not out or math.hypot(fx - out[-1][0], fy - out[-1][1]) >= min_edge_mm:
            out.append((fx, fy))
    if len(out) >= 2 and math.hypot(out[0][0] - out[-1][0], out[0][1] - out[-1][1]) < min_edge_mm:
        out.pop()
    return out


def _inset_polygon_xy(poly: Sequence[Tuple[float, float]], inset_mm: float) -> List[Tuple[float, float]]:
    if inset_mm <= 0.5 or len(poly) < 3:
        return _clean_poly_xy(poly)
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
    return _clean_poly_xy(out)


def _extract_rigid_top_plate_boxes_by_story(
    rigid_connections: Optional[Sequence[Dict[str, Any]]] = None,
    snap: Any = None,
    typ_summary: Any = None,
    valid_stories: Optional[Sequence[str]] = None,
) -> Dict[str, List[List[float]]]:
    """
    استخراج مستطیل دقیق پلان (x0, y0, x1, y1 به mm) تمام ورق‌های بال بالایی اتصالات صلب
    (BFP / WFP / TREE_SPLICE) با +25mm کلیرانس اجرایی تا ورق عرشه فولادی و گل‌میخ‌ها
    هرگز با ورق بال و پیچ‌های اتصال گیردار تداخل نکنند!
    """
    out: Dict[str, List[List[float]]] = {}
    clr_mm = 25.0

    def _add_oriented_box(story: str, p0: Tuple[float, float], ux: float, uy: float, s_a: float, s_b: float, half_w: float) -> None:
        nx, ny = -uy, ux
        hw = half_w + clr_mm
        sa = max(0.0, s_a - clr_mm)
        sb = s_b + clr_mm
        corners = [
            (p0[0] + ux * sa + nx * hw, p0[1] + uy * sa + ny * hw),
            (p0[0] + ux * sa - nx * hw, p0[1] + uy * sa - ny * hw),
            (p0[0] + ux * sb + nx * hw, p0[1] + uy * sb + ny * hw),
            (p0[0] + ux * sb - nx * hw, p0[1] + uy * sb - ny * hw),
        ]
        xs = [c[0] for c in corners]
        ys = [c[1] for c in corners]
        out.setdefault(story, []).append([round(min(xs), 1), round(min(ys), 1), round(max(xs), 1), round(max(ys), 1)])

    # مسیر ۱: از لیست آماده rigid_connections در payload_builder
    if rigid_connections:
        for rc in rigid_connections:
            ct = str(rc.get("conn_type", "")).upper()
            if ct not in ("BFP", "WFP", "TREE_SPLICE"):
                continue
            st = str(rc.get("story", "STORY1"))
            p_nd = rc.get("p_node") or [0.0, 0.0, 0.0]
            u_in = rc.get("u_in") or [1.0, 0.0, 0.0]
            uh = math.hypot(float(u_in[0]), float(u_in[1]))
            if uh < 1e-6:
                continue
            ux, uy = float(u_in[0]) / uh, float(u_in[1]) / uh
            face = float(rc.get("face_mm", 0.0) or 0.0)
            bf = float(rc.get("bf_mm", 250.0) or 250.0)
            fl = rc.get("flange_connection") or {}

            if ct == "BFP":
                lp = float(fl.get("plate_length_mm", 650.0) or 650.0)
                w_pl = max(bf, float(fl.get("top_plate_width_col_mm", bf) or bf), float(fl.get("plate_width_mm", bf) or bf))
                _add_oriented_box(st, (float(p_nd[0]), float(p_nd[1])), ux, uy, face, face + lp, 0.5 * w_pl)
            elif ct == "WFP":
                pt = fl.get("plate_top") or {}
                lp = float(pt.get("L_final_mm", 600.0) or 600.0)
                w_pl = max(bf, float(pt.get("b2_mm", bf) or bf))
                _add_oriented_box(st, (float(p_nd[0]), float(p_nd[1])), ux, uy, face, face + lp, 0.5 * w_pl)
            elif ct == "TREE_SPLICE":
                stub = float(fl.get("stub_length_mm", 0.0) or (float(fl.get("stub_length_cm", 110.0) or 110.0) * 10.0))
                lsp = float(fl.get("plate_total_length_mm", 650.0) or 650.0)
                w_pl = max(bf, float(fl.get("width_top_mm", bf) or bf))
                # روی دستک تا انتهای ورق وصله بالایی
                s_c = face + stub
                _add_oriented_box(st, (float(p_nd[0]), float(p_nd[1])), ux, uy, max(face, s_c - 0.5 * lsp), s_c + 0.5 * lsp, 0.5 * w_pl)
        return out

    # مسیر ۲ (حالت سریع slabs_only که rigid_connections ساخته نشده): استخراج مستقیم از snap + typ_summary!
    if snap is not None and typ_summary is not None:
        valid_set = set(valid_stories or ())
        tmap = {g.type_id: g.design_result for g in (getattr(typ_summary, "types", None) or ())}
        b2t = getattr(typ_summary, "beam_to_type_id", None) or {}
        for bnm, tid in b2t.items():
            dr = tmap.get(tid)
            bm = snap.beams.get(bnm)
            if dr is None or bm is None or bm.section is None:
                continue
            st = bm.story or "STORY1"
            if valid_set and st not in valid_set:
                continue
            ct = str(getattr(dr, "conn_type", "")).upper()
            if ct not in ("BFP", "WFP", "TREE_SPLICE"):
                continue
            p1 = (bm.coord_i[0] * 1000.0, bm.coord_i[1] * 1000.0)
            p2 = (bm.coord_j[0] * 1000.0, bm.coord_j[1] * 1000.0)
            L = math.hypot(p2[0] - p1[0], p2[1] - p1[1])
            if L < 500.0:
                continue
            ux, uy = (p2[0] - p1[0]) / L, (p2[1] - p1[1]) / L
            bf = bm.section.bf * 1000.0
            fl = getattr(dr, "flange_connection", None) or {}
            face_est = 250.0
            for p_end, dir_s in ((p1, 1.0), (p2, -1.0)):
                if ct == "BFP":
                    lp = float(fl.get("plate_length_mm", 650.0) or 650.0)
                    w_pl = max(bf, float(fl.get("top_plate_width_col_mm", bf) or bf))
                    _add_oriented_box(st, p_end, ux * dir_s, uy * dir_s, face_est, face_est + lp, 0.5 * w_pl)
                elif ct == "WFP":
                    pt = fl.get("plate_top") or {}
                    lp = float(pt.get("L_final_mm", 600.0) or 600.0)
                    w_pl = max(bf, float(pt.get("b2_mm", bf) or bf))
                    _add_oriented_box(st, p_end, ux * dir_s, uy * dir_s, face_est, face_est + lp, 0.5 * w_pl)
                elif ct == "TREE_SPLICE":
                    stub = float(fl.get("stub_length_mm", 0.0) or (float(fl.get("stub_length_cm", 110.0) or 110.0) * 10.0))
                    lsp = float(fl.get("plate_total_length_mm", 650.0) or 650.0)
                    w_pl = max(bf, float(fl.get("width_top_mm", bf) or bf))
                    s_c = face_est + stub
                    _add_oriented_box(st, p_end, ux * dir_s, uy * dir_s, max(face_est, s_c - 0.5 * lsp), s_c + 0.5 * lsp, 0.5 * w_pl)
    return out


def _detect_story_bays_from_beams(
    story_beams: Sequence[Any],
    opening_boxes_xy_mm: Optional[Sequence[Tuple[float, float, float, float]]] = None,
    max_bay_area_m2: float = 75.0,
) -> List[Dict[str, Any]]:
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

        cx = sum(p[0] for p in poly) / len(poly)
        cy = sum(p[1] for p in poly) / len(poly)
        if any(ox0 <= cx <= ox1 and oy0 <= cy <= oy1 for ox0, oy0, ox1, oy1 in (opening_boxes_xy_mm or ())):
            continue

        clean_p = _inset_polygon_xy(poly, 25.0)
        if len(clean_p) >= 3:
            bays.append({
                "z_tos_mm": round(z_med, 1),
                "area_m2": round(area_m2, 2),
                "points_xy": clean_p,
            })

    return bays


def _build_deck_shear_studs_for_story(
    story_beams: Sequence[Any],
    rigid_top_boxes: Sequence[Sequence[float]] = (),
    user_spacing_mm: float = 0.0,
    max_total_studs: int = 2200,
    beam_connector_layouts: Optional[Dict[str, Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """محاسبه مختصات گل‌میخ‌های برش‌گیر روی بال تیرها (با فاصله پارامتریک و حذف کامل از روی ورق‌های BFP/WFP/TREE و ناحیه حفاظت‌شده)."""
    valid_bms = []
    tot_eff_m = 0.0
    for bm in story_beams:
        if bm.section is None or not bm.section.is_valid_geometry:
            continue
        sn = (bm.section_name or "").upper().strip()
        if sn in ("B0", "NONE", "NULL", "DUMMY", "WALL") or sn.startswith("D800"):
            continue
        p1 = (bm.coord_i[0] * 1000.0, bm.coord_i[1] * 1000.0, bm.coord_i[2] * 1000.0)
        p2 = (bm.coord_j[0] * 1000.0, bm.coord_j[1] * 1000.0, bm.coord_j[2] * 1000.0)
        L = math.hypot(p2[0] - p1[0], p2[1] - p1[1])
        is_fixed = (bm.pin_status or "Fixed") != "Pinned-Pinned"
        clr = max(350.0, (bm.section.d * 1000.0) if is_fixed else 350.0)
        if L <= 2.0 * clr + 300.0:
            continue
        valid_bms.append((bm.name, p1, p2, L, clr))
        tot_eff_m += (L - 2.0 * clr) / 1000.0

    if not valid_bms:
        return []
    if user_spacing_mm >= 120.0:
        step_mm = float(user_spacing_mm)
    else:
        step_mm = 305.0 if (tot_eff_m / 0.305) <= max_total_studs else (610.0 if (tot_eff_m / 0.610) <= max_total_studs else round(1000.0 * tot_eff_m / max_total_studs, 0))
        step_mm = max(305.0, min(1220.0, step_mm))

    layouts = beam_connector_layouts or {}
    studs_out: List[Dict[str, Any]] = []
    for bname, p1, p2, L, clr_def in valid_bms:
        lay = layouts.get(bname) or {}
        clr = max(clr_def, float(lay.get("protected_zone_end_mm", 0.0) or 0.0))
        b_step = float(lay.get("spacing_mm", 0.0) or 0.0)
        if b_step < 100.0:
            b_step = step_mm
        ctype = str(lay.get("connector_type", "STUD") or "STUD").upper()
        ux, uy = (p2[0] - p1[0]) / L, (p2[1] - p1[1]) / L
        nx, ny = -uy, ux
        z_t = 0.5 * (p1[2] + p2[2])
        n_row = max(1, min(2, int(lay.get("studs_per_rib", 1) or 1))) if ctype == "STUD" else 1
        s = clr + 150.0
        while s <= L - clr - 150.0 and len(studs_out) < max_total_studs:
            px0, py0 = p1[0] + ux * s, p1[1] + uy * s
            if not any(bx[0] <= px0 <= bx[2] and bx[1] <= py0 <= bx[3] for bx in rigid_top_boxes):
                if ctype == "CHANNEL":
                    studs_out.append({
                        "kind": "CHANNEL",
                        "x": round(px0, 1), "y": round(py0, 1), "z": round(z_t, 1),
                        "nx": round(nx, 4), "ny": round(ny, 4),
                        "prof": str(lay.get("channel_tekla_profile", "UPN100") or "UPN100"),
                        "len_mm": float(lay.get("channel_length_mm", 100.0) or 100.0),
                        "h_mm": float(lay.get("channel_h_mm", 100.0) or 100.0),
                    })
                else:
                    offs = (0.0,) if n_row == 1 else (-38.0, 38.0)
                    for lat in offs:
                        if len(studs_out) >= max_total_studs:
                            break
                        studs_out.append({
                            "kind": "STUD",
                            "x": round(px0 + nx * lat, 1), "y": round(py0 + ny * lat, 1), "z": round(z_t, 1),
                            "d_mm": float(lay.get("stud_diam_mm", 0.0) or 0.0),
                            "h_mm": float(lay.get("stud_height_mm", 0.0) or 0.0),
                        })
            s += b_step
    return studs_out


def build_floor_slabs_payload(
    snap: Any,
    valid_stories: Sequence[str],
    slab_system: str = "COMPOSITE_DECK",
    slab_thickness_mm: float = 0.0,
    stair_package: Optional[Any] = None,
    stair_packages: Optional[Sequence[Any]] = None,
    rigid_connections: Optional[Sequence[Dict[str, Any]]] = None,
    typ_summary: Any = None,
    slab_params: Optional[Dict[str, Any]] = None,
    beam_connector_layouts: Optional[Dict[str, Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    sys_key = str(slab_system or "COMPOSITE_DECK").upper().strip()
    if sys_key not in VALID_SLAB_SYSTEMS:
        sys_key = "COMPOSITE_DECK"
    sp = dict(slab_params or {})

    opening_boxes: List[Tuple[float, float, float, float]] = []
    if stair_package is not None or stair_packages:
        try:
            from tekla_link.staircase_native import extract_stairwell_opening_boxes_mm
            opening_boxes.extend(extract_stairwell_opening_boxes_mm(stair_package=stair_package, stair_packages=stair_packages))
        except Exception:
            pass

    rigid_boxes_by_st = _extract_rigid_top_plate_boxes_by_story(
        rigid_connections=rigid_connections, snap=snap, typ_summary=typ_summary, valid_stories=valid_stories,
    )

    slabs_out: List[Dict[str, Any]] = []
    etabs_slabs = getattr(snap, "slabs", None) or {}
    valid_set = set(valid_stories)

    beams_by_st: Dict[str, List[Any]] = {}
    for bm in snap.beams.values():
        st = bm.story or "STORY1"
        if st in valid_set:
            beams_by_st.setdefault(st, []).append(bm)

    for st in valid_stories:
        st_rboxes = rigid_boxes_by_st.get(st, [])
        st_studs = (
            _build_deck_shear_studs_for_story(
                beams_by_st.get(st, ()),
                rigid_top_boxes=st_rboxes,
                user_spacing_mm=float(sp.get("stud_spacing_mm", 0.0) or 0.0),
                beam_connector_layouts=beam_connector_layouts,
            )
            if (sys_key == "COMPOSITE_DECK" or (sys_key == "SOLID_SLAB" and beam_connector_layouts)) else []
        )
        added_from_etabs = 0
        st_etabs = [sl for sl in etabs_slabs.values() if (sl.story or "STORY1") == st]
        if st_etabs:
            st_openings = [
                _clean_poly_xy([(p[0] * 1000.0, p[1] * 1000.0) for p in sl.points_xy_m])
                for sl in st_etabs if getattr(sl, "is_opening", False) and len(sl.points_xy_m) >= 3
            ]
            for sl in st_etabs:
                if getattr(sl, "is_opening", False) or len(sl.points_xy_m) < 3:
                    continue
                poly_mm = _clean_poly_xy([(p[0] * 1000.0, p[1] * 1000.0) for p in sl.points_xy_m])
                if len(poly_mm) < 3:
                    continue
                cx = sum(p[0] for p in poly_mm) / len(poly_mm)
                cy = sum(p[1] for p in poly_mm) / len(poly_mm)
                if any(len(op) >= 3 and _point_in_poly_xy(cx, cy, op) for op in st_openings):
                    continue
                if any(ox0 <= cx <= ox1 and oy0 <= cy <= oy1 for ox0, oy0, ox1, oy1 in opening_boxes):
                    continue
                t_mm = float(slab_thickness_mm or sp.get("topping_mm", 0.0) or getattr(sl, "thickness_mm", 0.0) or 0.0)
                slabs_out.append({
                    "id": f"SLAB_{st}_{sl.name}",
                    "story": st,
                    "slab_system": sys_key,
                    "source": "ETABS_AREA",
                    "z_tos_mm": round(float(sl.z_m) * 1000.0, 1),
                    "thickness_mm": round(t_mm, 1),
                    "points_xy": poly_mm,
                    "slab_params": sp,
                    "rigid_top_boxes": st_rboxes if added_from_etabs == 0 else [],
                    "deck_studs": st_studs if added_from_etabs == 0 else [],
                })
                added_from_etabs += 1

        if added_from_etabs == 0:
            bays = _detect_story_bays_from_beams(beams_by_st.get(st, ()), opening_boxes_xy_mm=opening_boxes)
            for idx_b, bay in enumerate(bays, start=1):
                slabs_out.append({
                    "id": f"SLAB_{st}_B{idx_b}",
                    "story": st,
                    "slab_system": sys_key,
                    "source": "AUTO_BAY",
                    "z_tos_mm": bay["z_tos_mm"],
                    "thickness_mm": round(float(slab_thickness_mm or sp.get("topping_mm", 0.0) or 0.0), 1),
                    "points_xy": bay["points_xy"],
                    "slab_params": sp,
                    "rigid_top_boxes": st_rboxes if idx_b == 1 else [],
                    "deck_studs": st_studs if idx_b == 1 else [],
                })

    return slabs_out


# ==============================================================================
# ۲) پاکسازی + کاوشگرهای زنده Tekla (مصالح بتن + خوابیدگی افقی تسمه/پاشنه + جهت PolyBeam عرشه)
# ==============================================================================
def cleanup_previous_slab_objects(rt: TeklaRuntimeHandle, story_filter: str = "ALL") -> int:
    TSM = rt.TSM
    sf = (story_filter or "ALL").strip().upper()
    removed = 0
    sel = rt.model.GetModelObjectSelector()
    to_delete: List[Any] = []

    for attr in ("CONTOURPLATE", "BEAM", "POLYBEAM"):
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


def _probe_tekla_concrete_spec(rt: TeklaRuntimeHandle) -> Tuple[str, str]:
    TSM, TSG = rt.TSM, rt.TSG
    mat_cands = ("C25/30", "C30/37", "C20/25", "C30", "C25", "3000", "Concrete_Undefined", "CONCRETE", "S235JR")
    for pfx in ("", "PL"):
        for mat in mat_cands:
            try:
                pl = TSM.ContourPlate()
                pl.Name = "_SCP_SLAB_PROBE"
                pl.Profile.ProfileString = f"{pfx}120"
                pl.Material.MaterialString = mat
                pl.Class = "1"
                if mat != "S235JR":
                    try:
                        pl.CastUnitType = TSM.Part.CastUnitTypeEnum.CAST_IN_PLACE
                    except Exception:
                        pass
                for px, py in ((0.0, 0.0), (500.0, 0.0), (500.0, 500.0), (0.0, 500.0)):
                    pl.AddContourPoint(TSM.ContourPoint(TSG.Point(px, py, 0.0), None))
                if pl.Insert():
                    try:
                        pl.Delete()
                    except Exception:
                        pass
                    return pfx, mat
            except Exception:
                continue
    return "PL", "S235JR"


def _probe_flat_strip_orientation(rt: TeklaRuntimeHandle, conc_mat: str) -> Tuple[str, str]:
    """
    کاوشگر زنده روی GetSolid() برای تضمین ۱۰۰٪ خوابیده افقی بودن تسمه کرومیت (PL8*120) و پاشنه بتنی (50*120):
      - در Tekla برخی پروفیل‌های PL{t}*{w} در حالت TOP به‌صورت عمودی (ایستاده) قرار می‌گیرند (مثل باگ تسمه صورتی!).
      - این کاوشگر دقیقاً می‌سنجد کدام RotationEnum ('FRONT' یا 'TOP') باعث می‌شود بعد بزرگ (120mm) در محور افقی Y
        و بعد کوچک (8mm یا 50mm) در محور قائم Z بیفتد!
      - خروجی: (steel_flat_rot_name, conc_flat_rot_name)
    """
    TSM, TSG = rt.TSM, rt.TSG

    def _probe_one(prof_str: str, mat_str: str, max_z_mm: float, min_y_mm: float, default_rot: str) -> str:
        for rnm in ("FRONT", "TOP"):
            try:
                bm = TSM.Beam(TSG.Point(0.0, 0.0, 0.0), TSG.Point(1000.0, 0.0, 0.0))
                bm.Name = "_SCP_FLAT_PROBE"
                bm.Profile.ProfileString = prof_str
                bm.Material.MaterialString = mat_str
                bm.Class = "2"
                bm.Position.Plane = TSM.Position.PlaneEnum.MIDDLE
                bm.Position.Depth = TSM.Position.DepthEnum.MIDDLE
                bm.Position.Rotation = getattr(TSM.Position.RotationEnum, rnm)
                if not bm.Insert():
                    continue
                ok_flat = False
                try:
                    sol = bm.GetSolid()
                    if sol is not None and sol.MaximumPoint is not None and sol.MinimumPoint is not None:
                        dy = abs(float(sol.MaximumPoint.Y) - float(sol.MinimumPoint.Y))
                        dz = abs(float(sol.MaximumPoint.Z) - float(sol.MinimumPoint.Z))
                        if dy >= min_y_mm and dz <= max_z_mm:
                            ok_flat = True
                except Exception:
                    if rnm == default_rot:
                        ok_flat = True
                try:
                    bm.Delete()
                except Exception:
                    pass
                if ok_flat:
                    return rnm
            except Exception:
                continue
        return default_rot

    steel_rot = _probe_one("PL8*120", "S235JR", max_z_mm=30.0, min_y_mm=90.0, default_rot="FRONT")
    conc_rot = _probe_one("50*120", conc_mat, max_z_mm=70.0, min_y_mm=95.0, default_rot="TOP")
    return steel_rot, conc_rot


def _probe_polybeam_deck_orientation(rt: TeklaRuntimeHandle) -> Tuple[bool, str, bool]:
    TSM, TSG = rt.TSM, rt.TSG
    if not hasattr(TSM, "PolyBeam"):
        return False, "TOP", False

    wave_pts = [(0.0, 0.0, 1.0), (0.0, 120.0, 1.0), (0.0, 152.5, 71.0), (0.0, 272.5, 71.0), (0.0, 305.0, 1.0)]
    for width_first in (False, True):
        prof = "PL1000*2" if width_first else "PL2*1000"
        for rot_nm in ("TOP", "FRONT"):
            try:
                pb = TSM.PolyBeam()
                pb.Name = "_SCP_DECK_PROBE"
                pb.Profile.ProfileString = prof
                pb.Material.MaterialString = "S235JR"
                pb.Class = "7"
                pb.Position.Plane = TSM.Position.PlaneEnum.MIDDLE
                pb.Position.Depth = TSM.Position.DepthEnum.MIDDLE
                pb.Position.Rotation = getattr(TSM.Position.RotationEnum, rot_nm)
                for px, py, pz in wave_pts:
                    pb.AddContourPoint(TSM.ContourPoint(TSG.Point(px, py, pz), None))
                if not pb.Insert():
                    continue
                ok_orient = False
                try:
                    sol = pb.GetSolid()
                    if sol is not None and sol.MaximumPoint is not None and sol.MinimumPoint is not None:
                        dx = abs(float(sol.MaximumPoint.X) - float(sol.MinimumPoint.X))
                        dz = abs(float(sol.MaximumPoint.Z) - float(sol.MinimumPoint.Z))
                        if dx >= 750.0 and dz <= 140.0:
                            ok_orient = True
                except Exception:
                    if not width_first and rot_nm == "TOP":
                        ok_orient = True
                try:
                    pb.Delete()
                except Exception:
                    pass
                if ok_orient:
                    return True, rot_nm, width_first
            except Exception:
                continue
    return True, "TOP", False


def _clip_line_in_poly_x(poly: Sequence[Tuple[float, float]], x_val: float) -> List[Tuple[float, float]]:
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


def _split_interval_around_gap(a: float, b: float, gap_center: Optional[float], gap_half: float) -> List[Tuple[float, float]]:
    if gap_center is None or b <= a + 80.0:
        return [(a, b)] if b > a + 80.0 else []
    g0, g1 = gap_center - gap_half, gap_center + gap_half
    out: List[Tuple[float, float]] = []
    if g0 - a > 120.0:
        out.append((a, min(b, g0)))
    if b - g1 > 120.0:
        out.append((max(a, g1), b))
    return out


def _subtract_boxes_from_span(
    va: float,
    vb: float,
    u0: float,
    u1: float,
    span_along_x: bool,
    boxes: Sequence[Sequence[float]],
) -> Tuple[List[Tuple[float, float]], bool]:
    """
    حذف دقیق نواحی ورق بال اتصالات گیردار (BFP / WFP / TREE_SPLICE) از طول [va, vb] یک ورق عرشه فولادی!
    خروجی: (لیست بازه‌های آزاد بدون تداخل، آیا برشی انجام شد؟)
    """
    intervals = [(va, vb)]
    was_trimmed = False
    for bx in boxes:
        bx0, by0, bx1, by1 = float(bx[0]), float(bx[1]), float(bx[2]), float(bx[3])
        bu0, bu1 = (by0, by1) if span_along_x else (bx0, bx1)
        bv0, bv1 = (bx0, bx1) if span_along_x else (by0, by1)
        if bu1 <= u0 + 5.0 or bu0 >= u1 - 5.0:
            continue
        next_iv: List[Tuple[float, float]] = []
        for s0, s1 in intervals:
            if bv1 <= s0 + 5.0 or bv0 >= s1 - 5.0:
                next_iv.append((s0, s1))
            else:
                was_trimmed = True
                if bv0 - s0 > 180.0:
                    next_iv.append((s0, bv0))
                if s1 - bv1 > 180.0:
                    next_iv.append((bv1, s1))
        intervals = next_iv
        if not intervals:
            break
    return intervals, was_trimmed


# ==============================================================================
# ۳) سازنده اصلی ۵ سیستم سقف حرفه‌ای + پارامتریک کامل در Tekla Structures
# ==============================================================================
def apply_all_floor_slabs_native(
    rt: TeklaRuntimeHandle,
    slab_items: List[Dict[str, Any]],
    replace_existing: bool = True,
    story_filter: str = "ALL",
    progress_cb: Optional[Callable[[int, str], None]] = None,
    pct_start: int = 94,
    pct_end: int = 98,
) -> TeklaSlabStats:
    sys_name = str((slab_items[0].get("slab_system") if slab_items else "") or "COMPOSITE_DECK").upper()
    src_name = str((slab_items[0].get("source") if slab_items else "") or "AUTO_BAY")
    stats = TeklaSlabStats(slab_system=sys_name, source=src_name, bays_requested=len(slab_items))

    if replace_existing:
        stats.replaced_old = cleanup_previous_slab_objects(rt, story_filter=story_filter)
    if not slab_items:
        return stats

    TSM, TSG = rt.TSM, rt.TSG
    conc_pfx, conc_mat = _probe_tekla_concrete_spec(rt)
    stats.concrete_material_used = conc_mat
    steel_flat_rot, conc_flat_rot = _probe_flat_strip_orientation(rt, conc_mat) if sys_name in ("CHROMITE_JOIST", "CONCRETE_JOIST") else ("FRONT", "TOP")
    use_pb_deck, deck_rot_nm, deck_w_first = _probe_polybeam_deck_orientation(rt) if sys_name == "COMPOSITE_DECK" else (False, "TOP", False)

    # جمع‌آوری کل جعبه‌های ورق بال اتصالات گیردار هر طبقه برای برش تمیز عرشه
    rboxes_by_st: Dict[str, List[List[float]]] = {}
    for sl_r in slab_items:
        rbs = sl_r.get("rigid_top_boxes") or []
        if rbs:
            rboxes_by_st.setdefault(str(sl_r.get("story", "")), []).extend(rbs)

    total = max(1, len(slab_items))

    def _add_plate(name: str, t_mm: float, pts_xy: Sequence[Sequence[float]], z_mid: float, is_conc: bool, story: str, pclass: str, sub: str) -> bool:
        if len(pts_xy) < 3:
            return False
        t_int = int(round(max(2.0, t_mm)))
        mat_use = conc_mat if is_conc else "S235JR"
        prof_try = [f"{conc_pfx}{t_int}", f"PL{t_int}"] if is_conc else [f"PL{t_int}"]
        for prf in prof_try:
            try:
                pl = TSM.ContourPlate()
                pl.Name = name
                pl.Profile.ProfileString = prf
                pl.Material.MaterialString = mat_use
                pl.Class = str(pclass)
                pl.AssemblyNumber.Prefix = "SL" if is_conc else "DK"
                pl.PartNumber.Prefix = "sl" if is_conc else "dk"
                pl.Position.Depth = TSM.Position.DepthEnum.MIDDLE
                if is_conc and mat_use != "S235JR":
                    try:
                        pl.CastUnitType = TSM.Part.CastUnitTypeEnum.CAST_IN_PLACE
                    except Exception:
                        pass
                for pt in pts_xy:
                    pl.AddContourPoint(TSM.ContourPoint(TSG.Point(float(pt[0]), float(pt[1]), float(z_mid)), None))
                if pl.Insert():
                    _safe_set_uda(pl, "SCP_ROLE", "TEKLA_P4_SLAB")
                    _safe_set_uda(pl, "SCP_SUBROLE", sub)
                    _safe_set_uda(pl, "SCP_STORY", story)
                    return True
            except Exception:
                continue
        return False

    def _add_beam(
        name: str,
        profs: Sequence[str],
        p1: Tuple[float, float, float],
        p2: Tuple[float, float, float],
        is_conc: bool,
        story: str,
        pclass: str,
        sub: str,
        rot_nm: str = "TOP",
    ) -> bool:
        if math.sqrt((p2[0] - p1[0]) ** 2 + (p2[1] - p1[1]) ** 2 + (p2[2] - p1[2]) ** 2) < 5.0:
            return False
        mat_use = conc_mat if is_conc else "S235JR"
        rot_val = getattr(TSM.Position.RotationEnum, rot_nm, TSM.Position.RotationEnum.TOP)
        for prf in profs:
            try:
                bm = TSM.Beam(TSG.Point(p1[0], p1[1], p1[2]), TSG.Point(p2[0], p2[1], p2[2]))
                bm.Name = name
                bm.Profile.ProfileString = prf
                bm.Material.MaterialString = mat_use
                bm.Class = str(pclass)
                bm.AssemblyNumber.Prefix = "JB"
                bm.PartNumber.Prefix = "jb"
                bm.Position.Plane = TSM.Position.PlaneEnum.MIDDLE
                bm.Position.Depth = TSM.Position.DepthEnum.MIDDLE
                bm.Position.Rotation = rot_val
                if is_conc and mat_use != "S235JR":
                    try:
                        bm.CastUnitType = TSM.Part.CastUnitTypeEnum.CAST_IN_PLACE
                    except Exception:
                        pass
                if bm.Insert():
                    _safe_set_uda(bm, "SCP_ROLE", "TEKLA_P4_SLAB")
                    _safe_set_uda(bm, "SCP_SUBROLE", sub)
                    _safe_set_uda(bm, "SCP_STORY", story)
                    return True
            except Exception:
                continue
        return False

    def _add_polybeam(name: str, prof: str, pts_xyz: Sequence[Tuple[float, float, float]], rot_nm: str, story: str, pclass: str, sub: str, bend_r: float = 0.0) -> bool:
        if len(pts_xyz) < 2 or not hasattr(TSM, "PolyBeam"):
            return False
        try:
            pb = TSM.PolyBeam()
            pb.Name = name
            pb.Profile.ProfileString = prof
            pb.Material.MaterialString = "S235JR"
            pb.Class = str(pclass)
            pb.AssemblyNumber.Prefix = "DK"
            pb.PartNumber.Prefix = "dk"
            pb.Position.Plane = TSM.Position.PlaneEnum.MIDDLE
            pb.Position.Depth = TSM.Position.DepthEnum.MIDDLE
            pb.Position.Rotation = getattr(TSM.Position.RotationEnum, rot_nm, TSM.Position.RotationEnum.TOP)
            ch_rnd = None
            if bend_r > 0.5:
                try:
                    ch_rnd = TSM.Chamfer(float(bend_r), 0.0, TSM.Chamfer.ChamferTypeEnum.CHAMFER_ROUNDING)
                except Exception:
                    ch_rnd = None
            n_p = len(pts_xyz)
            for k_p, (px, py, pz) in enumerate(pts_xyz):
                ch = ch_rnd if (ch_rnd is not None and 0 < k_p < n_p - 1) else None
                pb.AddContourPoint(TSM.ContourPoint(TSG.Point(float(px), float(py), float(pz)), ch))
            if pb.Insert():
                _safe_set_uda(pb, "SCP_ROLE", "TEKLA_P4_SLAB")
                _safe_set_uda(pb, "SCP_SUBROLE", sub)
                _safe_set_uda(pb, "SCP_STORY", story)
                return True
        except Exception:
            pass
        return False

    def _add_truss_joist(
        name_pfx: str,
        p1_xy: Tuple[float, float],
        p2_xy: Tuple[float, float],
        z_tos: float,
        story: str,
        is_concrete_heel: bool,
        h_joist: float,
        d_top_bar: int,
        d_bot_bar: int,
        d_zz_bar: int,
    ) -> bool:
        """
        ساخت تیرچه خرپایی واقعی و دقیق:
          ۱) تیرچه بتنی پاشنه‌دار (نشریه ۵۴۳ — خرپای مثلثی سه‌بعدی A-Frame!):
             • پاشنه بتنی افقی 50×120 (خوابیده واقعی!)
             • ۲ میلگرد طولی کششی پایین داخل پاشنه در عرض ±36mm با بیرون‌زدگی مهاری +55mm در دو انتها
             • ۱ میلگرد طولی بالایی در رأس خرپا (offset = 0)
             • ۲ میلگرد زیگزاگ مورب سه‌بعدی چپ (-36 -> -7) و راست (+36 -> +7): پایین از هم دور، بالا به هم می‌رسند!
          ۲) تیرچه کرومیت فولادی:
             • تسمه زیرین PL8×120 خوابیده افقی واقعی (rot=steel_flat_rot)
             • بال بالایی PL8×40 خوابیده افقی واقعی (rot=steel_flat_rot)
             • میلگرد زیگزاگ پیوسته D10 کاملاً محصور بین دو تسمه (شروع/پایان 35mm داخل دو انتها، صفر بیرون‌زدگی!)
        """
        dx, dy = p2_xy[0] - p1_xy[0], p2_xy[1] - p1_xy[1]
        L = math.hypot(dx, dy)
        if L < 260.0:
            return False
        ux, uy = dx / L, dy / L
        nx, ny = -uy, ux  # بردار عرضی عمود بر محور تیرچه

        if is_concrete_heel:
            # پاشنه بتنی افقی 50mm ارتفاع × 120mm عرض (z_tos .. z_tos + 50)
            ok1 = _add_beam(
                f"{name_pfx}_HEEL", ("50*120", "PL50*120"),
                (p1_xy[0], p1_xy[1], z_tos + 25.0), (p2_xy[0], p2_xy[1], z_tos + 25.0),
                True, story, "1", "JOIST_HEEL", rot_nm=conc_flat_rot,
            )
            # ۲ میلگرد کششی پایین داخل پاشنه بتنی در عرض ±36mm (با +55mm ریشه مهاری در دو سر!)
            p1_ext = (p1_xy[0] - ux * 55.0, p1_xy[1] - uy * 55.0)
            p2_ext = (p2_xy[0] + ux * 55.0, p2_xy[1] + uy * 55.0)
            for s_lbl, lat in (("BL", -36.0), ("BR", +36.0)):
                _add_beam(
                    f"{name_pfx}_{s_lbl}", (f"D{d_bot_bar}", f"PL{d_bot_bar}*{d_bot_bar}"),
                    (p1_ext[0] + nx * lat, p1_ext[1] + ny * lat, z_tos + 22.0),
                    (p2_ext[0] + nx * lat, p2_ext[1] + ny * lat, z_tos + 22.0),
                    False, story, "2", "JOIST_BOT_BAR",
                )
            # میلگرد طولی بالایی در رأس مثلث (offset = 0)
            z_top_bar = z_tos + h_joist - 14.0
            _add_beam(
                f"{name_pfx}_TOP", (f"D{d_top_bar}", f"PL{d_top_bar}*{d_top_bar}"),
                (p1_xy[0], p1_xy[1], z_top_bar), (p2_xy[0], p2_xy[1], z_top_bar),
                False, story, "2", "JOIST_TOP_BAR",
            )
            # ۲ میلگرد زیگزاگ مورب سه‌بعدی چپ و راست (پایین ±36mm داخل پاشنه، بالا ±7mm چسبیده به میلگرد بالایی!)
            z_lo, z_hi = z_tos + 24.0, z_top_bar - 2.0
            n_half = max(4, min(46, int(round((L - 60.0) / 150.0))))
            if n_half % 2 != 0:
                n_half += 1
            for s_lbl, sgn in (("ZZL", -1.0), ("ZZR", +1.0)):
                zz_pts: List[Tuple[float, float, float]] = []
                for k_z in range(n_half + 1):
                    s_z = 30.0 + ((L - 60.0) * k_z) / float(n_half)
                    is_bot = (k_z % 2 == 0)
                    lat = sgn * (36.0 if is_bot else 7.0)
                    zz_pts.append((p1_xy[0] + ux * s_z + nx * lat, p1_xy[1] + uy * s_z + ny * lat, z_lo if is_bot else z_hi))
                _add_polybeam(f"{name_pfx}_{s_lbl}", f"D{d_zz_bar}", zz_pts, "TOP", story, "2", "JOIST_ZIGZAG", bend_r=5.0)
            return ok1
        else:
            # تیرچه کرومیت فولادی: تسمه زیرین PL8×120 خوابیده افقی + بال بالا PL8×40 خوابیده افقی + زیگزاگ D10 محصور
            ok1 = _add_beam(
                f"{name_pfx}_BOT", ("PL8*120",),
                (p1_xy[0], p1_xy[1], z_tos + 4.0), (p2_xy[0], p2_xy[1], z_tos + 4.0),
                False, story, "2", "CHROMITE_BOT", rot_nm=steel_flat_rot,
            )
            _add_beam(
                f"{name_pfx}_TOP", ("PL8*40",),
                (p1_xy[0], p1_xy[1], z_tos + h_joist - 4.0), (p2_xy[0], p2_xy[1], z_tos + h_joist - 4.0),
                False, story, "2", "CHROMITE_TOP", rot_nm=steel_flat_rot,
            )
            z_lo, z_hi = z_tos + 11.0, z_tos + h_joist - 11.0
            n_half = max(4, min(48, int(round((L - 70.0) / 140.0))))
            if n_half % 2 != 0:
                n_half += 1
            zz_pts = []
            for k_z in range(n_half + 1):
                s_z = 35.0 + ((L - 70.0) * k_z) / float(n_half)
                zz_pts.append((p1_xy[0] + ux * s_z, p1_xy[1] + uy * s_z, z_lo if (k_z % 2 == 0) else z_hi))
            _add_polybeam(f"{name_pfx}_ZZ", f"D{d_zz_bar}", zz_pts, "TOP", story, "3", "JOIST_ZIGZAG", bend_r=5.0)
            return ok1

    def _add_sap75_corrugated_deck_bay(
        idx: int,
        pts_xy: Sequence[Tuple[float, float]],
        z_tos: float,
        story: str,
        span_along_x: bool,
        rigid_boxes: Sequence[Sequence[float]],
    ) -> Tuple[int, int]:
        """ساخت ورق عرشه ذوزنقه‌ای S.A.P. 75-305-915 با برش خودکار دور ورق‌های BFP / WFP / TREE_SPLICE!"""
        xs = [p[0] for p in pts_xy]
        ys = [p[1] for p in pts_xy]
        xmin, xmax = min(xs), max(xs)
        ymin, ymax = min(ys), max(ys)
        pitch = 305.0
        w_val = 120.0
        w_slp = 32.5
        w_top = 120.0
        z_lo = z_tos + 1.5
        z_hi = z_tos + 71.5

        built = 0
        notched = 0
        u_min, u_max = (ymin, ymax) if span_along_x else (xmin, xmax)
        tot_u = u_max - u_min
        if tot_u < 220.0:
            return 0, 0

        # فیلتر کردن جعبه‌های ورق بال صلب که واقعاً به این چشمه نزدیک‌اند (برای سرعت بالا)
        bay_rboxes = [
            bx for bx in rigid_boxes
            if not (bx[2] < xmin - 10.0 or bx[0] > xmax + 10.0 or bx[3] < ymin - 10.0 or bx[1] > ymax + 10.0)
        ]

        area_bb = max(1.0, (xmax - xmin) * (ymax - ymin))
        area_p = abs(0.5 * sum(pts_xy[i][0] * pts_xy[(i + 1) % len(pts_xy)][1] - pts_xy[(i + 1) % len(pts_xy)][0] * pts_xy[i][1] for i in range(len(pts_xy))))
        is_rect_bay = (len(pts_xy) == 4 and (area_p / area_bb) >= 0.95)
        # اگر در لبه‌های چشمه ورق BFP/درختی وجود دارد، از ورق‌های 3 موجی (915mm استاندارد کارخانه) استفاده می‌کنیم
        # تا فقط همان ورق مجاور ورق اتصال عقب بنشیند و بقیه چشمه تماماً روی بال تیر بنشیند!
        waves_per_pb = 3 if (bay_rboxes or not is_rect_bay) else 14

        n_waves_tot = max(1, int(tot_u // pitch))
        w_idx = 0
        sh_no = 0
        while w_idx < n_waves_tot:
            w_end = min(n_waves_tot, w_idx + waves_per_pb)
            u0 = u_min + w_idx * pitch
            u1 = u_min + w_end * pitch
            u_mid = 0.5 * (u0 + u1)

            segs = _clip_line_in_poly_y(pts_xy, u_mid) if span_along_x else _clip_line_in_poly_x(pts_xy, u_mid)
            if not segs:
                w_idx = w_end
                continue

            for va_raw, vb_raw in segs:
                # حذف دقیق ناحیه ورق بال اتصالات BFP / WFP / TREE_SPLICE از این ورق عرشه!
                if bay_rboxes:
                    clean_spans, was_cut = _subtract_boxes_from_span(va_raw, vb_raw, u0, u1, span_along_x, bay_rboxes)
                    if was_cut:
                        notched += 1
                else:
                    clean_spans = [(va_raw, vb_raw)]

                for va, vb in clean_spans:
                    span_w = int(round(vb - va))
                    if span_w < 180:
                        continue
                    v_mid = 0.5 * (va + vb)
                    prof_dk = f"PL{span_w}*2" if deck_w_first else f"PL2*{span_w}"

                    pb_pts: List[Tuple[float, float, float]] = []
                    for wk in range(w_idx, w_end):
                        uw = u_min + wk * pitch
                        seq_u = [
                            (uw, z_lo),
                            (uw + w_val, z_lo),
                            (uw + w_val + w_slp, z_hi),
                            (uw + w_val + w_slp + w_top, z_hi),
                        ]
                        if wk == w_end - 1:
                            seq_u.append((uw + pitch, z_lo))
                        for u_pt, z_pt in seq_u:
                            if span_along_x:
                                pb_pts.append((v_mid, u_pt, z_pt))
                            else:
                                pb_pts.append((u_pt, v_mid, z_pt))

                    sh_no += 1
                    if use_pb_deck and _add_polybeam(f"SAP75_DECK_{idx}_{sh_no}", prof_dk, pb_pts, deck_rot_nm, story, "7", "SAP75_SHEET", bend_r=4.0):
                        built += 1
            w_idx = w_end

        return built, notched

    # ==========================================================================
    # حلقه ساخت ۵ سیستم سقف پارامتریک روی تمام چشمه‌های طبقه
    # ==========================================================================
    for idx, sl in enumerate(slab_items, start=1):
        st = str(sl.get("story", ""))
        sys_k = str(sl.get("slab_system", "COMPOSITE_DECK")).upper()
        sp = sl.get("slab_params") or {}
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
        span_along_x = (span_x <= span_y)

        if sys_k == "COMPOSITE_DECK":
            n_sh, n_nt = _add_sap75_corrugated_deck_bay(idx, pts_xy, z_tos, st, span_along_x, rboxes_by_st.get(st, ()))
            stats.deck_sheets += n_sh
            stats.deck_notched_for_rigid += n_nt
            t_top_dk = float(sp.get("topping_mm", 0.0) or 0.0)
            if t_top_dk < 45.0:
                t_top_dk = max(60.0, (t_usr - 70.0) if t_usr >= 120.0 else 60.0)
            if _add_plate(f"DECK_CONC_{idx}", t_top_dk, pts_xy, z_tos + 71.5 + 0.5 * t_top_dk, True, st, "1", "CONC_SLAB"):
                stats.concrete_plates += 1
            d_stud_def = int(round(max(13.0, min(25.0, float(sp.get("stud_diam_mm", 19.0) or 19.0)))))
            h_stud_def = max(80.0, min(160.0, float(sp.get("stud_len_mm", 105.0) or 105.0)))
            for idx_sd, s_item in enumerate(sl.get("deck_studs") or [], start=1):
                if isinstance(s_item, dict):
                    sx, sy, sz = float(s_item["x"]), float(s_item["y"]), float(s_item["z"])
                    if str(s_item.get("kind", "STUD")).upper() == "CHANNEL":
                        la = max(40.0, float(s_item.get("len_mm", 100.0) or 100.0))
                        hc = max(60.0, float(s_item.get("h_mm", 100.0) or 100.0))
                        nx_c, ny_c = float(s_item.get("nx", 0.0)), float(s_item.get("ny", 1.0))
                        prf_c = str(s_item.get("prof", "UPN100") or "UPN100")
                        p1_c = (sx - 0.5 * la * nx_c, sy - 0.5 * la * ny_c, sz + 0.5 * hc)
                        p2_c = (sx + 0.5 * la * nx_c, sy + 0.5 * la * ny_c, sz + 0.5 * hc)
                        if _add_beam(f"DECK_CHAN_{st}_{idx_sd}", (prf_c, "UPN100"), p1_c, p2_c, False, st, "4", "DECK_CHANNEL"):
                            stats.blocks_or_studs += 1
                        continue
                    ds = int(round(max(13.0, min(25.0, float(s_item.get("d_mm") or d_stud_def)))))
                    hs = max(75.0, min(160.0, float(s_item.get("h_mm") or h_stud_def)))
                else:
                    sx, sy, sz = float(s_item[0]), float(s_item[1]), float(s_item[2])
                    ds, hs = d_stud_def, h_stud_def
                dh = int(round(ds * 1.65))
                if _add_beam(f"DECK_STUD_{st}_{idx_sd}", (f"D{ds}",), (sx, sy, sz + 2.0), (sx, sy, sz + hs - 10.0), False, st, "4", "DECK_STUD"):
                    _add_beam(f"DECK_STUDHD_{st}_{idx_sd}", (f"D{dh}",), (sx, sy, sz + hs - 10.0), (sx, sy, sz + hs), False, st, "4", "DECK_STUD")
                    stats.blocks_or_studs += 1

        elif sys_k in ("CHROMITE_JOIST", "CONCRETE_JOIST"):
            is_conc_j = (sys_k == "CONCRETE_JOIST")
            pitch_j = float(sp.get("joist_pitch_mm", 0.0) or (500.0 if is_conc_j else 700.0))
            pitch_j = max(400.0, min(900.0, pitch_j))
            h_sys = float(sp.get("joist_height_mm", 0.0) or (200.0 if is_conc_j else 180.0))
            h_sys = max(140.0, min(350.0, h_sys))
            t_top_j = float(sp.get("topping_mm", 0.0) or (t_usr if t_usr >= 50.0 else (50.0 if is_conc_j else 60.0)))
            t_top_j = max(45.0, min(120.0, t_top_j))
            d_top_bar = int(round(max(8.0, min(20.0, float(sp.get("joist_top_bar_mm", 12.0) or 12.0)))))
            d_bot_bar = int(round(max(10.0, min(22.0, float(sp.get("joist_bot_bar_mm", 12.0) or 12.0)))))
            d_zz_bar = int(round(max(6.0, min(14.0, float(sp.get("joist_zz_bar_mm", 8.0 if is_conc_j else 10.0) or (8.0 if is_conc_j else 10.0))))))

            blk_w = max(250.0, pitch_j - 124.0)         # دقیقاً بین دو پاشنه/تسمه 120mm با 2mm کلیرانس از هر سمت!
            blk_h = max(120.0, h_sys - (26.0 if is_conc_j else 10.0))
            z_blk_mid = z_tos + (25.0 + 0.5 * blk_h if is_conc_j else 9.0 + 0.5 * blk_h)
            blk_cls = "13" if is_conc_j else "14"
            short_span = min(span_x, span_y)
            need_bridging = (short_span > 4000.0)
            brdg_half = 60.0

            u_min, u_max = (ymin, ymax) if span_along_x else (xmin, xmax)
            v_mid_brdg = (0.5 * (xmin + xmax) if span_along_x else 0.5 * (ymin + ymax)) if need_bridging else None

            joist_coords: List[float] = []
            u_c = u_min + 0.5 * pitch_j
            while u_c < u_max - 140.0 and len(joist_coords) < 26:
                joist_coords.append(u_c)
                u_c += pitch_j

            for j_i, u_j in enumerate(joist_coords, start=1):
                segs_j = _clip_line_in_poly_y(pts_xy, u_j) if span_along_x else _clip_line_in_poly_x(pts_xy, u_j)
                for va, vb in segs_j:
                    p1_j = (va + 25.0, u_j) if span_along_x else (u_j, va + 25.0)
                    p2_j = (vb - 25.0, u_j) if span_along_x else (u_j, vb - 25.0)
                    if _add_truss_joist(
                        f"{sys_k[:4]}_J_{idx}_{j_i}", p1_j, p2_j, z_tos, st,
                        is_concrete_heel=is_conc_j, h_joist=h_sys,
                        d_top_bar=d_top_bar, d_bot_bar=d_bot_bar, d_zz_bar=d_zz_bar,
                    ):
                        stats.joists_or_ribs += 1

            for j_i in range(len(joist_coords) - 1):
                u_blk = 0.5 * (joist_coords[j_i] + joist_coords[j_i + 1])
                segs_b = _clip_line_in_poly_y(pts_xy, u_blk) if span_along_x else _clip_line_in_poly_x(pts_xy, u_blk)
                for va, vb in segs_b:
                    for ba, bb in _split_interval_around_gap(va + 40.0, vb - 40.0, v_mid_brdg, brdg_half + 2.0):
                        p1_b = (ba, u_blk, z_blk_mid) if span_along_x else (u_blk, ba, z_blk_mid)
                        p2_b = (bb, u_blk, z_blk_mid) if span_along_x else (u_blk, bb, z_blk_mid)
                        if _add_beam(f"BLK_{idx}_{j_i+1}", (f"{int(blk_h)}*{int(blk_w)}", f"PL{int(blk_h)}*{int(blk_w)}"), p1_b, p2_b, True, st, blk_cls, "FILLER_BLOCK", rot_nm=conc_flat_rot):
                            stats.blocks_or_studs += 1

                if need_bridging and v_mid_brdg is not None:
                    u_b0 = joist_coords[j_i] + 62.0
                    u_b1 = joist_coords[j_i + 1] - 62.0
                    if u_b1 > u_b0 + 80.0:
                        p1_r = (v_mid_brdg, u_b0, z_tos + 0.5 * h_sys) if span_along_x else (u_b0, v_mid_brdg, z_tos + 0.5 * h_sys)
                        p2_r = (v_mid_brdg, u_b1, z_tos + 0.5 * h_sys) if span_along_x else (u_b1, v_mid_brdg, z_tos + 0.5 * h_sys)
                        if _add_beam(f"BRDG_{idx}_{j_i+1}", (f"{int(h_sys)}*120", f"PL{int(h_sys)}*120"), p1_r, p2_r, True, st, "1", "BRIDGING_RIB", rot_nm=conc_flat_rot):
                            stats.joists_or_ribs += 1

            if _add_plate(f"JOIST_TOP_{idx}", t_top_j, pts_xy, z_tos + h_sys + 0.5 * t_top_j, True, st, "1", "CONC_SLAB"):
                stats.concrete_plates += 1

        elif sys_k == "WAFFLE_SLAB":
            h_rib = max(160.0, min(400.0, float(sp.get("waffle_rib_h_mm", 220.0) or 220.0)))
            w_rib = max(100.0, min(220.0, float(sp.get("waffle_rib_w_mm", 150.0) or 150.0)))
            step_w = max(550.0, min(1100.0, float(sp.get("waffle_pitch_mm", 800.0) or 800.0)))
            t_top_w = max(60.0, min(140.0, float(sp.get("topping_mm", 0.0) or (t_usr if t_usr >= 60.0 else 70.0))))
            z_r_mid = z_tos + 0.5 * h_rib
            band_w = 240.0

            for k_e in range(len(pts_xy)):
                p_a = pts_xy[k_e]
                p_b = pts_xy[(k_e + 1) % len(pts_xy)]
                le = math.hypot(p_b[0] - p_a[0], p_b[1] - p_a[1])
                if le > band_w + 160.0:
                    ux_e, uy_e = (p_b[0] - p_a[0]) / le, (p_b[1] - p_a[1]) / le
                    pa_s = (p_a[0] + ux_e * 120.0, p_a[1] + uy_e * 120.0, z_r_mid)
                    pb_s = (p_b[0] - ux_e * 120.0, p_b[1] - uy_e * 120.0, z_r_mid)
                    if _add_beam(f"WAFFLE_BAND_{idx}_{k_e+1}", (f"{int(h_rib)}*{int(band_w)}", f"PL{int(h_rib)}*{int(band_w)}"), pa_s, pb_s, True, st, "1", "WAFFLE_BAND"):
                        stats.blocks_or_studs += 1

            ys_rx: List[float] = []
            y_c = ymin + band_w + 0.5 * step_w
            while y_c < ymax - band_w - 150.0 and len(ys_rx) < 12:
                ys_rx.append(y_c)
                for xa, xb in _clip_line_in_poly_y(pts_xy, y_c):
                    if xb - xa > 2.0 * band_w + 120.0:
                        if _add_beam(f"WAFFLE_RX_{idx}_{len(ys_rx)}", (f"{int(h_rib)}*{int(w_rib)}", f"PL{int(h_rib)}*{int(w_rib)}"), (xa + band_w, y_c, z_r_mid), (xb - band_w, y_c, z_r_mid), True, st, "1", "WAFFLE_RIB"):
                            stats.joists_or_ribs += 1
                y_c += step_w

            x_c = xmin + band_w + 0.5 * step_w
            nx = 0
            while x_c < xmax - band_w - 150.0 and nx < 12:
                nx += 1
                for ya, yb in _clip_line_in_poly_x(pts_xy, x_c):
                    ya0, yb0 = ya + band_w, yb - band_w
                    if yb0 <= ya0 + 120.0:
                        continue
                    cuts_y = [ya0] + [y_r for y_r in ys_rx if ya0 + 90.0 < y_r < yb0 - 90.0] + [yb0]
                    for k_s in range(len(cuts_y) - 1):
                        s0 = cuts_y[k_s] + (0.5 * w_rib + 2.0 if k_s > 0 else 2.0)
                        s1 = cuts_y[k_s + 1] - (0.5 * w_rib + 2.0 if k_s + 1 < len(cuts_y) - 1 else 2.0)
                        if s1 - s0 > 120.0:
                            if _add_beam(f"WAFFLE_RY_{idx}_{nx}_{k_s+1}", (f"{int(h_rib)}*{int(w_rib)}", f"PL{int(h_rib)}*{int(w_rib)}"), (x_c, s0, z_r_mid), (x_c, s1, z_r_mid), True, st, "1", "WAFFLE_RIB"):
                                stats.joists_or_ribs += 1
                x_c += step_w

            if _add_plate(f"WAFFLE_TOP_{idx}", t_top_w, pts_xy, z_tos + h_rib + 0.5 * t_top_w, True, st, "1", "CONC_SLAB"):
                stats.concrete_plates += 1

        elif sys_k == "SOLID_SLAB":
            t_conc = max(100.0, min(350.0, float(sp.get("topping_mm", 0.0) or (t_usr if t_usr >= 100.0 else 150.0))))
            if _add_plate(f"SOLID_SLAB_{idx}", t_conc, pts_xy, z_tos + 0.5 * t_conc, True, st, "1", "CONC_SLAB"):
                stats.concrete_plates += 1
            for idx_sd, s_item in enumerate(sl.get("deck_studs") or [], start=1):
                if not isinstance(s_item, dict):
                    continue
                sx, sy, sz = float(s_item["x"]), float(s_item["y"]), float(s_item["z"])
                if str(s_item.get("kind", "STUD")).upper() == "CHANNEL":
                    la = max(40.0, float(s_item.get("len_mm", 100.0) or 100.0))
                    hc = max(60.0, float(s_item.get("h_mm", 100.0) or 100.0))
                    nx_c, ny_c = float(s_item.get("nx", 0.0)), float(s_item.get("ny", 1.0))
                    prf_c = str(s_item.get("prof", "UPN100") or "UPN100")
                    if _add_beam(f"SLAB_CHAN_{st}_{idx_sd}", (prf_c, "UPN100"), (sx - 0.5 * la * nx_c, sy - 0.5 * la * ny_c, sz + 0.5 * hc), (sx + 0.5 * la * nx_c, sy + 0.5 * la * ny_c, sz + 0.5 * hc), False, st, "4", "DECK_CHANNEL"):
                        stats.blocks_or_studs += 1
                else:
                    ds = int(round(max(13.0, min(25.0, float(s_item.get("d_mm") or 19.0)))))
                    hs = max(75.0, min(160.0, float(s_item.get("h_mm") or 105.0)))
                    dh = int(round(ds * 1.65))
                    if _add_beam(f"SLAB_STUD_{st}_{idx_sd}", (f"D{ds}",), (sx, sy, sz + 2.0), (sx, sy, sz + hs - 10.0), False, st, "4", "DECK_STUD"):
                        _add_beam(f"SLAB_STUDHD_{st}_{idx_sd}", (f"D{dh}",), (sx, sy, sz + hs - 10.0), (sx, sy, sz + hs), False, st, "4", "DECK_STUD")
                        stats.blocks_or_studs += 1

        if progress_cb and (idx % 20 == 0 or idx == total):
            pct = pct_start + int((pct_end - pct_start) * idx / total)
            progress_cb(pct, f"ساخت بومی سقف پارامتریک ({sys_k}: {idx}/{total} چشمه — مصالح {conc_mat})...")

    return stats
