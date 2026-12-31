# -*- coding: utf-8 -*-
"""
bim/ifc4_exporter.py
گام ۷ — هماهنگ‌کننده نهایی و ماژولار موتور BIM استاندارد IFC4 (SteelConnPro v2.1)
سازگار با Tekla Structures 2023+، Autodesk Revit، Navisworks، BIMvision و BlenderBIM — ۱۰۰٪ خالص پایتون.

تجمیع یکپارچه کل ۶ سازنده تخصصی پوشه bim/:
  ۱. bim/step_writer.py             : موتور ISO-10303-21 IFC4، متریال‌های PBR دوگانه، برش Boolean و پیچ‌های شش‌گوش واقعی
  ۲. bim/geometry_engine.py         : موتور ضد-تداخل Zero-Clash، هم‌ترازی T.O.S. و تشخیص خودکار برش Cope
  ۳. bim/frame_builder.py           : ستون‌ها، تیرها (با برش‌های واقعی Cope و RBS)، سخت‌کننده‌های جان تیر و مهاربندها
  ۴. bim/panel_zone_builder.py      : ورق‌های پیوستگی، دیافراگم داخلی BOX و ورق‌های مضاعف چشمه اتصال
  ۵. bim/conn_rigid.py              : اتصالات صلب سه‌بعدی (WFP ذوزنقه‌ای، BFP، RBS و اتصال درختی TREE_SPLICE)
  ۶. bim/conn_simple.py             : تمام ۱۶ خانواده اتصال ساده جوشی (۶ تیپ) و پیچی (۱۰ تیپ)
  ۷. bim/bracing_flybrace_builder.py: ورق‌های گاست چندضلعی (گوشه و شورون) + مهار جانبی بال تیر (Fly-Brace) + گل‌میخ‌ها
  ۸. bim/staircase_builder.py       : دستگاه کامل راهپله فولادی Z-شکل در محل دقیق باکس انتخابی پلان
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from core.logger import debug_step, get_logger
from core.models import StructuralModelSnapshot

from bim.step_writer import IFC4StepWriter
from bim.geometry_engine import StructuralGeometryResolver
from bim.frame_builder import build_frame_elements
from bim.panel_zone_builder import build_all_panel_zones
from bim.conn_rigid import build_all_rigid_connections
from bim.conn_simple import build_all_simple_connections
from bim.bracing_flybrace_builder import build_all_beam_fly_braces, build_all_bracing_gussets
from bim.staircase_builder import build_all_staircases
from bim.weld_builder import build_all_3d_welds
from bim.clash_detector import add_clash_markers_to_ifc, detect_bim_clashes
@dataclass
class IFC4ExportOptions:
    include_frame: bool = True
    include_grid: bool = True
    include_cope_rbs_cuts: bool = True
    include_web_stiffeners: bool = True
    include_rigid_connections: bool = True
    include_simple_connections: bool = True
    include_panel_zone: bool = True
    include_gussets: bool = True
    include_fly_brace: bool = True
    include_bolts: bool = True
    include_welds: bool = True
    include_staircase: bool = True
    include_clash_markers: bool = False
    align_tos: bool = True
    story_filter: str = "ALL"  # "ALL" یا نام یک طبقه خاص (مثلاً "ST1+8.1")
    author: str = "SteelConnPro Engineer"
    organization: str = "SteelConnPro Engineering"


@dataclass
class IFC4ExportStats:
    path: str = ""
    file_size_kb: float = 0.0
    elapsed_sec: float = 0.0
    stories: int = 0
    grid_axes: int = 0
    columns: int = 0
    beams: int = 0
    braces: int = 0
    cope_cuts: int = 0
    rbs_cuts: int = 0
    plates: int = 0
    angles_and_tees: int = 0
    gussets: int = 0
    fly_braces: int = 0
    bolts: int = 0
    welds: int = 0
    weld_length_m: float = 0.0
    weld_weight_kg: float = 0.0
    stair_elements: int = 0
    clashes_critical: int = 0
    clashes_warning: int = 0
    assemblies: int = 0
    materials: int = 0
    total_entities: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "path": self.path,
            "file_size_kb": round(self.file_size_kb, 1),
            "elapsed_sec": round(self.elapsed_sec, 2),
            "stories": self.stories,
            "grid_axes": self.grid_axes,
            "columns": self.columns,
            "beams": self.beams,
            "braces": self.braces,
            "cope_cuts": self.cope_cuts,
            "rbs_cuts": self.rbs_cuts,
            "plates": self.plates,
            "angles_and_tees": self.angles_and_tees,
            "gussets": self.gussets,
            "fly_braces": self.fly_braces,
            "bolts": self.bolts,
            "welds": self.welds,
            "weld_length_m": round(self.weld_length_m, 2),
            "weld_weight_kg": round(self.weld_weight_kg, 2),
            "stair_elements": self.stair_elements,
            "clashes_critical": self.clashes_critical,
            "clashes_warning": self.clashes_warning,
            "assemblies": self.assemblies,
            "materials": self.materials,
            "total_entities": self.total_entities,
        }


def _build_lookup_maps(
    typ_summary: Optional[Any],
    simple_summary: Optional[Any],
    simple_bolted_summary: Optional[Any],
    stiffener_results: Optional[Sequence[Any]],
) -> Tuple[Dict[str, Any], Dict[Tuple[str, str], Any], Dict[Tuple[str, str], Any], Dict[str, Any]]:
    """ساخت جداول دسترسی O(1) برای اتصالات صلب، اتصالات مفصلی (جوشی/پیچی) و تقویت جان تیرها."""
    rigid_by_beam: Dict[str, Any] = {}
    if typ_summary and getattr(typ_summary, "types", None):
        tmap = {g.type_id: g for g in typ_summary.types}
        for bnm, tid in (getattr(typ_summary, "beam_to_type_id", None) or {}).items():
            grp = tmap.get(tid)
            if grp and getattr(grp, "design_result", None) is not None:
                res = grp.design_result
                if not getattr(res, "type_id", ""):
                    try:
                        res.type_id = tid
                    except Exception:
                        pass
                rigid_by_beam[bnm] = res

    simple_by_end: Dict[Tuple[str, str], Any] = {}
    simple_demands_by_end: Dict[Tuple[str, str], Any] = {}

    for summ in (simple_summary, simple_bolted_summary):
        if summ is None or not getattr(summ, "types", None):
            continue
        tmap_s = {g.type_id: g for g in summ.types}
        for ekey, tid in (getattr(summ, "end_to_type_id", None) or {}).items():
            if "@" in ekey and tid in tmap_s:
                bnm, etag = ekey.rsplit("@", 1)
                simple_by_end[(bnm, etag)] = tmap_s[tid]
        for ekey, dem in (getattr(summ, "end_demands", None) or {}).items():
            if "@" in ekey:
                bnm, etag = ekey.rsplit("@", 1)
                simple_demands_by_end[(bnm, etag)] = dem

    stiff_by_beam: Dict[str, Any] = {}
    for sr in stiffener_results or ():
        if getattr(sr, "need_transverse_stiffener", False) or getattr(sr, "need_web_doubler", False):
            stiff_by_beam[getattr(sr, "beam_name", "")] = sr

    return rigid_by_beam, simple_by_end, simple_demands_by_end, stiff_by_beam


def export_model_to_ifc4(
    output_path: str | Path,
    project_name: str,
    snap: StructuralModelSnapshot,
    typ_summary: Optional[Any] = None,
    simple_summary: Optional[Any] = None,
    simple_bolted_summary: Optional[Any] = None,
    pz_results: Optional[Sequence[Any]] = None,
    stiffener_results: Optional[Sequence[Any]] = None,
    gusset_results: Optional[Sequence[Any]] = None,
    bracing_summary: Optional[Any] = None,
    beam_bracing_results: Optional[Sequence[Any]] = None,
    stair_package: Optional[Any] = None,
    stair_packages: Optional[Sequence[Any]] = None,
    options: Optional[IFC4ExportOptions] = None,
    progress_cb: Optional[Callable[[int, str], None]] = None,
) -> IFC4ExportStats:
    """
    تولید کامل مدل سه‌بعدی BIM استاندارد IFC4 (سازگار با Tekla Structures و Autodesk Revit)
    شامل اسکلت بدون تداخل (T.O.S. + برش‌های Boolean Cope/RBS)، تمام اتصالات صلب و مفصلی، چشمه اتصال،
    گاست مهاربند، مهار جانبی تیر (Fly-Brace) و دستگاه کامل راهپله فولادی.
    """
    t0 = time.perf_counter()
    opts = options or IFC4ExportOptions()
    log = get_logger("IFC4Exporter")
    out_p = Path(output_path)
    if out_p.suffix.lower() != ".ifc":
        out_p = out_p.with_suffix(".ifc")
    stats = IFC4ExportStats(path=str(out_p.resolve()))

    _last_logged_pct = [-10]

    def _report(pct: int, msg: str, force_log: bool = False) -> None:
        pct_c = max(0, min(100, int(pct)))
        if progress_cb is not None:
            try:
                progress_cb(pct_c, msg)
            except Exception:
                pass
        if force_log or pct_c >= _last_logged_pct[0] + 10 or pct_c in (0, 100):
            _last_logged_pct[0] = pct_c
            log.info(f"[IFC4 {pct_c:3d}%] {msg}")

    with debug_step(f"تولید مدل سه‌بعدی BIM حرفه‌ای IFC4: {out_p.name}", "IFC4Exporter"):
        _report(2, f"آماده‌سازی ساختار BIM، پالت ۲۳ متریال و نمایه‌های هندسی ({out_p.name})...", force_log=True)
        rigid_by_beam, simple_by_end, simple_demands_by_end, stiff_by_beam = _build_lookup_maps(
            typ_summary, simple_summary, simple_bolted_summary, stiffener_results
        )

        w = IFC4StepWriter(project_name, author=opts.author, organization=opts.organization)
        resolver = StructuralGeometryResolver(
            snap,
            simple_demands_by_end=simple_demands_by_end,
            align_tos=bool(opts.align_tos),
            stiffener_by_beam=stiff_by_beam,
        )

        # ۱) طبقات (IfcBuildingStorey) و آکس‌بندی (IfcGrid)
        sel_story = (opts.story_filter or "ALL").strip()
        all_story_elevs = resolver.get_story_elevations("ALL")
        story_elevs = resolver.get_story_elevations(opts.story_filter)
        storey_ids: Dict[str, int] = {}
        storey_pls: Dict[str, int] = {}
        storey_z: Dict[str, float] = {}
        storey_elems: Dict[str, List[int]] = {}
        for st_nm, z_mm in story_elevs:
            sid, spl = w.create_storey(st_nm, z_mm)
            storey_ids[st_nm] = sid
            storey_pls[st_nm] = spl
            storey_z[st_nm] = z_mm
            storey_elems[st_nm] = []
        w.link_storeys_to_building([storey_ids[s] for s, _ in story_elevs])
        stats.stories = len(story_elevs)

        if opts.include_grid:
            gx, gy = resolver.get_grid_axes_mm()
            z_grid = story_elevs[0][1] if (sel_story.upper() != "ALL" and story_elevs) else (min((min(c.coord_i[2], c.coord_j[2]) * 1000.0 for c in snap.columns.values()), default=0.0))
            stats.grid_axes = w.add_grid(gx, gy, z_elev_mm=z_grid)
        _report(8, f"{stats.stories} طبقه و {stats.grid_axes} محور آکس‌بندی آماده شد.", force_log=True)

        # محافظ هوشمند مدل‌های عظیم برای پیچ‌های تکراری تیرهای فرعی در حالت کل ساختمان
        eff_bolts_rigid = bool(opts.include_bolts)
        eff_bolts_simple = bool(opts.include_bolts)
        if opts.include_bolts and sel_story.upper() == "ALL" and len(snap.beams) > 3000:
            eff_bolts_simple = False
            log.warning(
                f"مدل بسیار بزرگ ({len(snap.beams):,} تیر در حالت کل ساختمان): برای سبک ماندن فایل در Tekla/Revit، "
                f"پیچ‌های تکراری تیرهای فرعی در حالت کل ساختمان حذف شدند (در حالت تک‌طبقه ۱۰۰٪ پیچ‌ها صادر می‌شوند)."
            )

        # ۲) اسکلت تمیز بدون تداخل (ستون‌ها، تیرها با برش‌های Boolean Cope و RBS، سخت‌کننده‌های جان تیر، مهاربندها)
        fb = build_frame_elements(
            w, snap, resolver, storey_ids, storey_pls, storey_z, storey_elems,
            rigid_by_beam=rigid_by_beam,
            simple_by_end=simple_by_end,
            stiffener_by_beam=stiff_by_beam,
            include_cope_cuts=bool(opts.include_cope_rbs_cuts),
            include_rbs_cuts=bool(opts.include_cope_rbs_cuts),
            include_web_stiffeners=bool(opts.include_web_stiffeners),
            progress_cb=_report,
        ) if opts.include_frame else None

        if fb is not None:
            stats.columns = fb.columns_count
            stats.beams = fb.beams_count
            stats.braces = fb.braces_count
            stats.cope_cuts = fb.cope_cuts_count
            stats.rbs_cuts = fb.rbs_cuts_count
            stats.plates += fb.stiffener_plates_count
        resolved_cols = fb.resolved_columns if fb is not None else {}
        resolved_beams = fb.resolved_beams if fb is not None else {}
        resolved_braces = fb.resolved_braces if fb is not None else {}

        # ۳) اتصالات صلب سه‌بعدی (WFP ذوزنقه‌ای، BFP، RBS، TREE_SPLICE)
        if opts.include_rigid_connections and rigid_by_beam and resolved_beams:
            _report(54, "ساخت اتصالات صلب (WFP / BFP / RBS / درختی) با پیچ‌های شش‌گوش...", force_log=True)
            rs = build_all_rigid_connections(
                w, resolved_beams, rigid_by_beam, storey_ids, storey_pls, storey_z, storey_elems,
                include_bolts=eff_bolts_rigid,
            )
            stats.assemblies += rs.assemblies_count
            stats.plates += rs.plates_count
            stats.angles_and_tees += rs.angles_count
            stats.bolts += rs.bolts_count

        # ۴) اتصالات مفصلی جوشی و پیچی (تمام ۱۶ خانواده)
        if opts.include_simple_connections and simple_by_end and resolved_beams:
            _report(64, "ساخت اتصالات مفصلی (نبشی L، سپری T، نشیمن ذوزنقه‌ای، دوورقه و ورق تکی)...", force_log=True)
            ss = build_all_simple_connections(
                w, resolved_beams, simple_by_end, storey_ids, storey_pls, storey_z, storey_elems,
                include_bolts=eff_bolts_simple,
            )
            stats.assemblies += ss.assemblies_count
            stats.plates += ss.plates_count
            stats.angles_and_tees += ss.angles_count + ss.tees_count
            stats.bolts += ss.bolts_count

        # ۵) چشمه اتصال ستون (ورق پیوستگی، دیافراگم داخلی BOX، ورق مضاعف H و ربع‌صفحه CRS)
        if opts.include_panel_zone and pz_results:
            _report(72, "ساخت ورق‌های پیوستگی، دیافراگم داخلی BOX و ورق‌های مضاعف چشمه اتصال...", force_log=True)
            n_pz = build_all_panel_zones(
                w, snap, pz_results, storey_ids, storey_pls, storey_z, storey_elems,
                resolved_cols, resolved_beams,
            )
            stats.plates += n_pz

        # ۶) ورق‌های گاست مهاربندها (گوشه و شورون) و مهار جانبی بال تیر (Fly-Brace)
        if opts.include_gussets and resolved_braces:
            _report(76, "ساخت ورق‌های گاست چندضلعی مهاربندها (گوشه و شورون)...", force_log=True)
            gs = build_all_bracing_gussets(
                w, resolved_braces, resolved_cols, resolved_beams, gusset_results,
                storey_ids, storey_pls, storey_z, storey_elems,
                bracing_summary=bracing_summary,
            )
            stats.gussets = gs.gusset_plates
            stats.plates += gs.gusset_plates
            stats.assemblies += gs.gusset_assemblies

        if opts.include_fly_brace and beam_bracing_results and resolved_beams:
            _report(80, "ساخت مهارهای جانبی بال تیر (Fly-Brace)، صفحات کاشت و گل‌میخ‌ها...", force_log=True)
            fbs = build_all_beam_fly_braces(
                w, resolved_beams, beam_bracing_results, storey_ids, storey_pls, storey_z, storey_elems,
            )
            stats.fly_braces = fbs.flybrace_assemblies
            stats.angles_and_tees += fbs.flybrace_members
            stats.plates += fbs.flybrace_plates
            stats.bolts += fbs.flybrace_studs
            stats.assemblies += fbs.flybrace_assemblies

        # ۷) دستگاه‌های راهپله فولادی کامل (یک یا چند باکس راهپله هم‌زمان) در محل دقیق پلان
        if opts.include_staircase and (stair_packages or stair_package is not None):
            _report(83, "ساخت سه‌بعدی دستگاه(های) راهپله فولادی با برش فارسی Z و پله‌های مثلثی...", force_log=True)
            sts = build_all_staircases(
                w, stair_package, storey_ids, storey_pls, storey_z, storey_elems, all_story_elevs,
                stair_packages=stair_packages,
            )
            stats.stair_elements = sts.total_elements
            stats.assemblies += sts.assemblies_count
            stats.bolts += sts.bolts_count
        # ۷.۵) جوش‌های سه‌بعدی سازه‌ای (Fillet & CJP Welds — IfcFastener.WELD)
        if opts.include_welds and resolved_beams:
            _report(85, "ساخت خطوط سه‌بعدی جوش گوشه و CJP (IfcFastener.WELD)...", force_log=True)
            ws = build_all_3d_welds(
                w, resolved_beams, resolved_braces,
                rigid_by_beam if opts.include_rigid_connections else None,
                simple_by_end if opts.include_simple_connections else None,
                gusset_results if opts.include_gussets else None,
                storey_ids, storey_pls, storey_z, storey_elems,
            )
            stats.welds = ws.total_welds
            stats.weld_length_m = getattr(ws, "total_length_m", 0.0)
            stats.weld_weight_kg = getattr(ws, "total_weight_kg", 0.0)
            stats.assemblies += ws.assemblies
        # ۷.۸) بررسی هوشمند تداخل‌های سازه‌ای و ناحیه حفاظت‌شده (Clash & Protected Zone Detector)
        if resolved_beams:
            clash_rep = detect_bim_clashes(
                resolved_beams, resolved_braces,
                rigid_by_beam=rigid_by_beam,
                stair_packages=stair_packages,
                stair_package=stair_package,
                story_filter=sel_story,
                valid_stories=list(storey_ids.keys()),
            )
            stats.clashes_critical = clash_rep.critical_count
            stats.clashes_warning = clash_rep.warning_count
            if opts.include_clash_markers and clash_rep.items:
                add_clash_markers_to_ifc(w, clash_rep, storey_ids, storey_pls, storey_z, storey_elems)
            if clash_rep.critical_count > 0:
                log.warning(f"هشدار تداخل BIM: {clash_rep.critical_count} تداخل بحرانی (ناحیه حفاظت‌شده/وصله) و {clash_rep.warning_count} هشدار اجرایی شناسایی شد.")
        # ۸) اتصال اعضای هر طبقه به IfcBuildingStorey متناظر و نوشتن استریمی روی دیسک
        for st_nm, _ in story_elevs:
            w.link_elements_to_storey(storey_ids[st_nm], st_nm, storey_elems[st_nm])

        w.write_file(out_p, progress_cb=_report)
        stats.materials = w.material_count
        stats.total_entities = w.entity_count
        stats.file_size_kb = out_p.stat().st_size / 1024.0
        stats.elapsed_sec = time.perf_counter() - t0

        _report(
            100,
            f"تکمیل شد! {out_p.name} ({stats.file_size_kb:.1f} KB در {stats.elapsed_sec:.2f}s) | "
            f"ستون={stats.columns}, تیر={stats.beams}, Cope/RBS={stats.cope_cuts}/{stats.rbs_cuts}, "
            f"ورق={stats.plates}, نبشی/سپری={stats.angles_and_tees}, گاست={stats.gussets}, "
            f"FlyBrace={stats.fly_braces}, پیچ={stats.bolts}, جوش={stats.welds} ({stats.weld_length_m:.1f}m / {stats.weld_weight_kg:.1f}kg), پله={stats.stair_elements}",
            
            force_log=True,
        )
    return stats
