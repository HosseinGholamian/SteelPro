# -*- coding: utf-8 -*-
"""
bim/clash_detector.py
پک ۴ — موتور هوشمند تشخیص تداخل‌های سه‌بعدی و ناحیه حفاظت‌شده (BIM Clash & Protected Zone Detector):

  بررسی خودکار ۵ دسته تداخل حیاتی پیش از ساخت کارگاهی و صدور IFC4 (منطبق با بند ۱۰-۳-۲-۱۱ مبحث ۱۰):
    ۱. PROTECTED_ZONE_JOIST (بحرانی): برخورد تیر فرعی (تیرچه) به ورق‌ها/پیچ‌های اتصال صلب
       (TREE_SPLICE / BFP / WFP / RBS) و ورود به ناحیه حفاظت‌شده تیر اصلی
    ۲. STAIR_IN_SPLICE_ZONE (بحرانی): برخورد شمشیری دستگاه راهپله (یک یا چند پله) با ورق/پیچ‌های
       وصله درختی یا اتصال خمشی تیر پیرامونی
    ۳. SHORT_BEAM_SPLICE_OVERLAP (بحرانی): تداخل یا همپوشانی دو سر اتصالات صلب در تیرهای با دهانه کوتاه
    ۴. OPPOSING_JOISTS_WEB (هشدار): تقابل دو تیر فرعی از دو طرف روی یک نقطه از جان تیر اصلی
       (نیازمند پیچ مشترک عبوری یا هم‌راستایی نبشی‌ها در شاپ‌دراوینگ)
    ۵. GUSSET_JOIST_CLASH (هشدار): نزدیکی بیش از حد تیر فرعی به محدوده ورق گاست مهاربند در گره ستون/تیر

  خروجی دوگانه:
    - گزارش ساختاریافته (ClashReport) جهت نمایش در جدول تعاملی منوی ۱۰ و گزارش‌گیری
    - امکان صدور نشانگرهای سه‌بعدی نیمه‌شفاف قرمز/نارنجی (IfcBuildingElementProxy — CLASH_MARKER)
      در فایل IFC4 برای یافتن فوری هر تداخل داخل Tekla Structures و Revit!
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

from bim.geometry_engine import ResolvedBeam3D, ResolvedBrace3D, Vec3
from bim.step_writer import IFC4StepWriter, new_guid, step_esc


@dataclass
class ClashItem:
    clash_id: str
    severity: str                # "CRITICAL" | "WARNING"
    category: str                # PROTECTED_ZONE_JOIST | STAIR_IN_SPLICE_ZONE | SHORT_BEAM_SPLICE_OVERLAP | OPPOSING_JOISTS_WEB | GUSSET_JOIST_CLASH
    category_fa: str
    story: str
    primary_elem: str
    secondary_elem: str
    location_mm: Vec3
    distance_mm: float
    code_ref: str
    description: str
    recommendation: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "clash_id": self.clash_id,
            "severity": self.severity,
            "category": self.category,
            "category_fa": self.category_fa,
            "story": self.story,
            "primary_elem": self.primary_elem,
            "secondary_elem": self.secondary_elem,
            "x_m": round(self.location_mm[0] / 1000.0, 2),
            "y_m": round(self.location_mm[1] / 1000.0, 2),
            "z_m": round(self.location_mm[2] / 1000.0, 2),
            "distance_mm": round(self.distance_mm, 1),
            "code_ref": self.code_ref,
            "description": self.description,
            "recommendation": self.recommendation,
        }


@dataclass
class ClashReport:
    story_filter: str = "ALL"
    total_clashes: int = 0
    critical_count: int = 0
    warning_count: int = 0
    by_category: Dict[str, int] = field(default_factory=dict)
    items: List[ClashItem] = field(default_factory=list)

    def to_dict(self, max_items: int = 300) -> Dict[str, Any]:
        return {
            "story_filter": self.story_filter,
            "total_clashes": self.total_clashes,
            "critical_count": self.critical_count,
            "warning_count": self.warning_count,
            "by_category": dict(self.by_category),
            "truncated": len(self.items) > max_items,
            "items": [it.to_dict() for it in self.items[:max_items]],
        }


def _rigid_protected_intervals_mm(rb: ResolvedBeam3D, rigid_res: Any) -> List[Tuple[str, float, float, str]]:
    """
    محاسبه بازه‌های طولی [s_start, s_end] از گره I روی محور تیر اصلی که تحت اشغال
    ناحیه حفاظت‌شده / ورق‌ها و پیچ‌های اتصال صلب (WFP / BFP / RBS / TREE_SPLICE) هستند.
    خروجی: لیست (end_tag, s0_mm, s1_mm, zone_label)
    """
    zones: List[Tuple[str, float, float, str]] = []
    if rigid_res is None:
        return zones
    ct = (getattr(rigid_res, "conn_type", "") or "").upper()
    fc = getattr(rigid_res, "flange_connection", None) or {}
    g = getattr(rigid_res, "geometry", None) or {}
    L = rb.length_cc_mm

    for end_tag, eg in (("I", rb.end_i), ("J", rb.end_j)):
        if eg.support_kind != "COLUMN":
            continue
        face = eg.support_face_mm
        if ct == "RBS":
            a_m = float(g.get("a_mm", fc.get("cut_a_mm", 150.0)) or 150.0)
            b_m = float(g.get("b_mm", fc.get("cut_b_mm", 350.0)) or 350.0)
            s_lo, s_hi, lbl = face, face + a_m + b_m + 30.0, f"RBS Protected Zone (0..{int(a_m+b_m)}mm)"
        elif ct == "BFP":
            lp = float(fc.get("plate_length_mm", 380.0) or 380.0)
            s_lo, s_hi, lbl = face, face + lp + 40.0, f"BFP Flange Plate ({int(lp)}mm)"
        elif ct == "WFP":
            pt = fc.get("plate_top", {}) or {}
            lp = float(pt.get("L_final_mm", 340.0) or 340.0)
            s_lo, s_hi, lbl = face, face + lp + 40.0, f"WFP Flange Plate ({int(lp)}mm)"
        elif ct == "TREE_SPLICE":
            stub = float(fc.get("stub_length_mm", 1000.0) or 1000.0)
            l_pl = float(fc.get("plate_total_length_mm", 520.0) or 520.0)
            s_c = min(stub, max(260.0, 0.36 * rb.length_net_mm))
            s_lo = face + max(0.0, s_c - 0.5 * l_pl - 45.0)
            s_hi = face + s_c + 0.5 * l_pl + 45.0
            lbl = f"TREE_SPLICE Zone (stub={int(s_c)}mm, Lpl={int(l_pl)}mm)"
        else:
            continue

        if end_tag == "I":
            zones.append(("I", s_lo, s_hi, lbl))
        else:
            zones.append(("J", L - s_hi, L - s_lo, lbl))
    return zones


def _project_pt_on_beam_s_mm(pt_mm: Vec3, rb: ResolvedBeam3D) -> Tuple[float, float]:
    """تصویر افقی یک نقطه روی محور تیر اصلی: (s_from_I_mm, perp_dist_xy_mm)."""
    dx = pt_mm[0] - rb.cl_p_i_mm[0]
    dy = pt_mm[1] - rb.cl_p_i_mm[1]
    ux, uy = rb.u_axis[0], rb.u_axis[1]
    hlen = math.hypot(ux, uy)
    if hlen < 1e-6:
        return 0.0, 1e9
    ux /= hlen
    uy /= hlen
    s = dx * ux + dy * uy
    perp = abs(-uy * dx + ux * dy)
    return s, perp


def detect_bim_clashes(
    resolved_beams: Dict[str, ResolvedBeam3D],
    resolved_braces: Dict[str, ResolvedBrace3D],
    rigid_by_beam: Optional[Dict[str, Any]] = None,
    stair_packages: Optional[Sequence[Any]] = None,
    stair_package: Optional[Any] = None,
    story_filter: str = "ALL",
    valid_stories: Optional[Sequence[str]] = None,
) -> ClashReport:
    """
    اسکن سریع و جامع تداخل‌های سازه‌ای و آیین‌نامه‌ای روی مدل حل‌شده سه‌بعدی.
    """
    rep = ClashReport(story_filter=story_filter or "ALL")
    rigid_map = rigid_by_beam or {}
    allowed_st = set(valid_stories) if valid_stories is not None else None
    seq = [0]

    def _add(
        sev: str, cat: str, cat_fa: str, story: str,
        e1: str, e2: str, loc: Vec3, dist: float,
        code_ref: str, desc: str, rec: str,
    ) -> None:
        seq[0] += 1
        it = ClashItem(
            clash_id=f"CL-{seq[0]:04d}",
            severity=sev, category=cat, category_fa=cat_fa,
            story=story, primary_elem=e1, secondary_elem=e2,
            location_mm=loc, distance_mm=dist,
            code_ref=code_ref, description=desc, recommendation=rec,
        )
        rep.items.append(it)
        rep.total_clashes += 1
        if sev == "CRITICAL":
            rep.critical_count += 1
        else:
            rep.warning_count += 1
        rep.by_category[cat] = rep.by_category.get(cat, 0) + 1

    # پیش‌محاسبه نواحی حفاظت‌شده و اتصالات صلب برای تمام تیرهای گیردار
    pz_zones_by_beam: Dict[str, List[Tuple[str, float, float, str]]] = {}
    for bnm, rb in resolved_beams.items():
        if allowed_st is not None and rb.story not in allowed_st:
            continue
        rres = rigid_map.get(bnm)
        if rres is None:
            continue
        zones = _rigid_protected_intervals_mm(rb, rres)
        if zones:
            pz_zones_by_beam[bnm] = zones

            # بررسی تداخل دو سر اتصال صلب روی تیرهای خیلی کوتاه (چک ۳)
            if len(zones) == 2:
                z_i, z_j = zones[0], zones[1]
                clear_mid = z_j[1] - z_i[2]
                if clear_mid < 180.0:
                    mid_pt = rb.point_from_end("I", 0.5 * rb.length_cc_mm, 0.0, 0.0)
                    _add(
                        "CRITICAL", "SHORT_BEAM_SPLICE_OVERLAP", "همپوشانی اتصالات صلب در دهانه کوتاه",
                        rb.story, f"{rb.beam.label} ({rb.beam.section_name})", getattr(rres, "conn_type", "RIGID"),
                        mid_pt, clear_mid, "مبحث ۱۰ (۱۰-۳-۷)",
                        f"فاصله آزاد بین دو انتهای اتصال صلب ({clear_mid:.0f} mm) کمتر از حد اجرایی 180mm است.",
                        "تغییر تیپ اتصال این تیر کوتاه به RBS یا کاهش طول دستک/ورق بال (یا ادغام دو سر در یک وصله میانی).",
                    )

    # ثبت نقاط اتصال تیرهای فرعی به هر تیر اصلی (برای چک ۱ و چک ۴)
    joist_hits_on_primary: Dict[str, List[Tuple[float, float, str, Vec3, ResolvedBeam3D]]] = {}

    for bnm, rb in resolved_beams.items():
        if allowed_st is not None and rb.story not in allowed_st:
            continue
        for etag, eg in (("I", rb.end_i), ("J", rb.end_j)):
            if eg.support_kind != "BEAM" or not eg.support_name:
                continue
            sup_rb = resolved_beams.get(eg.support_name)
            if sup_rb is None:
                continue
            p_end = rb.cl_p_i_mm if etag == "I" else rb.cl_p_j_mm
            s_on_sup, _ = _project_pt_on_beam_s_mm(p_end, sup_rb)

            # تعیین سمت ورود تیر فرعی (+1 یا -1 نسبت به vx_width تیر اصلی)
            u_in = rb.u_axis if etag == "I" else (-rb.u_axis[0], -rb.u_axis[1], -rb.u_axis[2])
            side_dot = u_in[0] * sup_rb.vx_width[0] + u_in[1] * sup_rb.vx_width[1]
            side_sgn = 1.0 if side_dot >= 0.0 else -1.0
            joist_hits_on_primary.setdefault(sup_rb.beam.name, []).append((s_on_sup, side_sgn, f"{rb.beam.label}@{etag}", p_end, rb))

            # چک ۱: برخورد تیر فرعی با ناحیه حفاظت‌شده / وصله درختی / ورق بال BFP-WFP تیر اصلی
            for z_end, s0, s1, z_lbl in pz_zones_by_beam.get(sup_rb.beam.name, ()):
                if (s0 - 35.0) <= s_on_sup <= (s1 + 35.0):
                    ov = min(s_on_sup - s0, s1 - s_on_sup)
                    _add(
                        "CRITICAL", "PROTECTED_ZONE_JOIST", "برخورد تیر فرعی به ناحیه حفاظت‌شده / وصله صلب",
                        rb.story, f"{sup_rb.beam.label} ({sup_rb.beam.section_name})",
                        f"{rb.beam.label}@{etag} ({rb.beam.section_name})",
                        p_end, max(0.0, ov), "مبحث ۱۰ (بند ۱۰-۳-۲-۱۱)",
                        f"تیر فرعی {rb.beam.label} در فاصله {s_on_sup/1000:.2f}m روی {z_lbl} تیر اصلی {sup_rb.beam.label} فرود آمده است.",
                        "جابه‌جایی محور تیر فرعی به خارج از ناحیه وصله/حفاظت‌شده یا تغییر موقعیت stub اتصال درختی.",
                    )

    # چک ۴: تقابل دو تیر فرعی از دو طرف روی یک نقطه از جان تیر اصلی (Opposing Two-Sided Web Connections)
    for sup_bnm, hits in joist_hits_on_primary.items():
        if len(hits) < 2:
            continue
        sup_rb = resolved_beams.get(sup_bnm)
        if sup_rb is None:
            continue
        hits.sort(key=lambda x: x[0])
        for i in range(len(hits)):
            s1, sg1, lbl1, pt1, _ = hits[i]
            for j in range(i + 1, len(hits)):
                s2, sg2, lbl2, _, _ = hits[j]
                if s2 - s1 > 85.0:
                    break
                if sg1 * sg2 < 0.0:
                    _add(
                        "WARNING", "OPPOSING_JOISTS_WEB", "تقاطع دوجانبه تیرهای فرعی روی یک نقطه جان",
                        sup_rb.story, f"{sup_rb.beam.label} ({sup_rb.beam.section_name})",
                        f"{lbl1} ↔ {lbl2}",
                        pt1, abs(s2 - s1), "AISC Part 10 (Two-Sided)",
                        f"دو تیر فرعی {lbl1} و {lbl2} با اختلاف محور {abs(s2-s1):.0f}mm از دو سمت به جان {sup_rb.beam.label} متصل شده‌اند.",
                        "استفاده از پیچ‌های مشترک عبوری (Shared Through-Bolts) یا جابه‌جایی تراز ردیف پیچ‌ها و کنترل لهیدگی مجموع برش دوطرفه جان.",
                    )

    # چک ۲: برخورد شمشیری‌های دستگاه‌های راهپله با ناحیه وصله/اتصال صلب تیرهای پیرامونی (باگ دقیق عکس تکلا!)
    stair_entries: List[Tuple[str, Any]] = []
    if stair_packages:
        for idx, item in enumerate(stair_packages, 1):
            if isinstance(item, dict) and item.get("package") is not None:
                stair_entries.append((str(item.get("stair_id") or f"STAIR-{idx}"), item["package"]))
    elif stair_package is not None:
        stair_entries.append(("STAIR-1", stair_package))

    for stair_id, pkg in stair_entries:
        ext = getattr(pkg, "extraction", None)
        if ext is None or float(getattr(ext, "x_max_m", 0) or 0) <= float(getattr(ext, "x_min_m", 0) or 0) + 0.5:
            continue
        x0, x1 = float(ext.x_min_m) * 1000.0, float(ext.x_max_m) * 1000.0
        y0, y1 = float(ext.y_min_m) * 1000.0, float(ext.y_max_m) * 1000.0
        # نقاط احتمالی تکیه‌گاه شمشیری‌ها روی ۴ ضلع باکس پله (دو طرف هر ضلع)
        border_pts_xy = [
            (x0, y0 + 0.22 * (y1 - y0)), (x0, y0 + 0.78 * (y1 - y0)),
            (x1, y0 + 0.22 * (y1 - y0)), (x1, y0 + 0.78 * (y1 - y0)),
            (x0 + 0.22 * (x1 - x0), y0), (x0 + 0.78 * (x1 - x0), y0),
            (x0 + 0.22 * (x1 - x0), y1), (x0 + 0.78 * (x1 - x0), y1),
        ]
        reported_stair_beams = set()
        for bnm, zones in pz_zones_by_beam.items():
            rb = resolved_beams.get(bnm)
            if rb is None:
                continue
            for px, py in border_pts_xy:
                s_p, perp = _project_pt_on_beam_s_mm((px, py, rb.cl_p_i_mm[2]), rb)
                if perp > max(320.0, 0.5 * rb.bf_mm + 180.0):
                    continue
                if s_p < -100.0 or s_p > rb.length_cc_mm + 100.0:
                    continue
                for _, s0, s1, z_lbl in zones:
                    if (s0 - 60.0) <= s_p <= (s1 + 60.0):
                        key_dedup = (stair_id, rb.story, rb.beam.name)
                        if key_dedup in reported_stair_beams:
                            continue
                        reported_stair_beams.add(key_dedup)
                        loc_p = rb.point_from_end("I", max(0.0, min(rb.length_cc_mm, s_p)), 0.0, 0.0)
                        _add(
                            "CRITICAL", "STAIR_IN_SPLICE_ZONE", "برخورد شمشیری راهپله به وصله صلب تیر",
                            rb.story, f"{rb.beam.label} ({rb.beam.section_name})", f"{stair_id} (شمشیری راهپله)",
                            loc_p, 0.0, "مبحث ۱۰ (بند ۱۰-۳-۲-۱۱)",
                            f"محل اتصال شمشیری دستگاه {stair_id} با {z_lbl} روی تیر پیرامونی {rb.beam.label} تداخل دارد.",
                            "تغییر جهت/چرخش ۹۰° پله یا افزودن تیرک واسط (Header Beam) خارج از محدوده ورق‌های وصله و پیچ‌ها.",
                        )

    # چک ۵: نزدیکی تیر فرعی به محدوده ورق گاست مهاربند واقعی
    for rbr in resolved_braces.values():
        if rbr.is_inclined_column or rbr.is_dummy_rigid:
            continue
        if allowed_st is not None and rbr.story not in allowed_st:
            continue
        for end_pt in (rbr.cl_p_i_mm, rbr.cl_p_j_mm):
            for bnm, rb in resolved_beams.items():
                if rb.story != rbr.story:
                    continue
                if (rb.beam.pin_status or "Fixed") == "Fixed":
                    continue
                for etag, pt_e in (("I", rb.cl_p_i_mm), ("J", rb.cl_p_j_mm)):
                    d_xy = math.hypot(pt_e[0] - end_pt[0], pt_e[1] - end_pt[1])
                    d_z = abs(pt_e[2] - end_pt[2])
                    if 120.0 < d_xy <= 620.0 and d_z <= max(500.0, rb.d_mm + 200.0):
                        _add(
                            "WARNING", "GUSSET_JOIST_CLASH", "نزدیکی تیر فرعی به ورق گاست مهاربند",
                            rb.story, f"مهاربند {rbr.brace.label} ({rbr.brace.section_name})",
                            f"{rb.beam.label}@{etag} ({rb.beam.section_name})",
                            pt_e, d_xy, "مبحث ۱۰ (۱۰-۳-۱۰)",
                            f"تیر فرعی {rb.beam.label} در فاصله {d_xy:.0f}mm از گره گاست مهاربند {rbr.brace.label} قرار گرفته است.",
                            "بررسی تداخل هندسی بال تیرچه با لبه ورق گاست و در صورت نیاز برش گوشه گاست یا جابه‌جایی تیرچه.",
                        )

    # مرتب‌سازی: ابتدا CRITICAL سپس WARNING
    rep.items.sort(key=lambda x: (0 if x.severity == "CRITICAL" else 1, x.story, x.category, x.primary_elem))
    return rep


def add_clash_markers_to_ifc(
    w: IFC4StepWriter,
    clash_report: ClashReport,
    storey_ids: Dict[str, int],
    storey_pls: Dict[str, int],
    storey_z: Dict[str, float],
    storey_elems: Dict[str, List[int]],
    max_markers: int = 250,
) -> int:
    """
    صدور مکعب‌های نشانگر نیمه‌شفاف قرمز (IfcBuildingElementProxy — CLASH_MARKER) در محل دقیق هر تداخل
    جهت بررسی بصری و زوم فوری داخل Tekla Structures و Autodesk Revit.
    """
    if not clash_report or not clash_report.items:
        return 0
    by_story: Dict[str, List[int]] = {}
    count = 0
    crit_items = [it for it in clash_report.items if it.severity == "CRITICAL"]
    for it in crit_items[:max_markers]:
        if it.story not in storey_ids:
            continue
        sz = 240.0
        z_rel = it.location_mm[2] - storey_z[it.story] - 0.5 * sz
        prof = w.profile_rect(f"CLASH_BOX_{int(sz)}", sz, sz)
        shp = w.make_extruded_shape(prof, sz, w.style_id("CLASH_MARKER"))
        pl = w.local_placement((it.location_mm[0], it.location_mm[1], z_rel), (0.0, 0.0, 1.0), (1.0, 0.0, 0.0), rel_to=storey_pls[it.story])
        eid = w.add(
            f"IFCBUILDINGELEMENTPROXY({step_esc(new_guid())},#{w.owner_hist},"
            f"{step_esc(f'{it.clash_id}_{it.category}')},{step_esc(it.description)},{step_esc(it.severity)},"
            f"#{pl},#{shp},{step_esc(it.clash_id)},.USERDEFINED.)"
        )
        w.bind_material("CLASH_MARKER", eid)
        w.bind_pset(
            "Pset_SteelConnPro_Clash",
            (
                ("ClashID", it.clash_id),
                ("Severity", it.severity),
                ("Category", it.category),
                ("PrimaryElement", it.primary_elem),
                ("SecondaryElement", it.secondary_elem),
                ("CodeRef", it.code_ref),
                ("Recommendation", it.recommendation),
            ),
            eid,
        )
        by_story.setdefault(it.story, []).append(eid)
        count += 1

    for st, ids in by_story.items():
        asm_id = w.create_assembly(
            name=f"ClashMarkers_{st}",
            tag=f"CLASH_{st}",
            storey_pl=storey_pls[st],
            child_ids=ids,
            pset_kv=(("Story", st), ("ClashMarkersCount", len(ids))),
        )
        storey_elems[st].append(asm_id)
    return count
