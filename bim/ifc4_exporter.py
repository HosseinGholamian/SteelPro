# -*- coding: utf-8 -*-
"""
bim/ifc4_exporter.py
موتور تولید مدل سه‌بعدی استاندارد BIM به فرمت ISO-10303-21 (IFC4 — DesignTransferView_V1.0)
سازگار با Tekla Structures، Autodesk Revit، Navisworks، BIMvision و Bonsai/BlenderBIM — بدون نیاز به کتابخانه خارجی.

قابلیت‌ها:
  - ساختار مکانی استاندارد: IfcProject -> IfcSite -> IfcBuilding -> IfcBuildingStorey (مرتب‌شده بر اساس تراز Z)
  - شبکه آکس‌بندی خودکار (IfcGrid) استخراج‌شده از مختصات ستون‌ها برای نمایش بومی در Revit و Tekla
  - پروفیل‌های پارامتریک بومی IFC4 (IfcIShapeProfileDef، IfcRectangleHollowProfileDef، IfcCircleHollowProfileDef،
    IfcUShapeProfileDef، IfcLShapeProfileDef، IfcArbitraryClosedProfileDef برای مقاطع صلیبی CRS و دوبل 2IPE)
  - متریال‌های واقعی و متمایز (IfcMaterial + Pset_MaterialSteel با Fy, Fu, E, ρ + IfcMaterialDefinitionRepresentation +
    IfcSurfaceStyleRendering فلزی/مات روی هم متریال و هم هندسه جهت نمایش بی‌نقص در هر دو محیط Revit و Tekla)
  - هندسه سه‌بعدی کامل: ستون‌ها (با زاویه چرخش محلی دقیق)، تیرهای صلب و مفصلی (با برش تمیز تا بر ستون)،
    مهاربندها، ورق‌ها و نبشی‌های اتصالات صلب (RBS/WFP/BFP/Tree) و مفصلی (جوشی و پیچی)، سخت‌کننده‌ها و دیافراگم‌های
    چشمه اتصال (Panel Zone)، پیچ‌های سه‌بعدی (IfcMechanicalFastener) و دستگاه راهپله فولادی.
"""

from __future__ import annotations

import math
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from core.logger import debug_step, get_logger
from core.models import BeamData, BraceData, ColumnData, SectionGeometry, StructuralModelSnapshot


_IFC_B64 = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_$"


def _new_guid() -> str:
    """تولید GlobalId استاندارد ۲۲کاراکتری IFC (ISO-10303-21 Compressed UUID)."""
    num = uuid.uuid4().int
    chars = []
    for _ in range(22):
        chars.append(_IFC_B64[num & 63])
        num >>= 6
    return "".join(reversed(chars))


def _esc(text: Any) -> str:
    """کدگذاری ایمن رشته برای فایل STEP (پشتیبانی از ASCII و کاراکترهای یونیکد/فارسی با \\X2\\...\\X0\\)."""
    s = str(text if text is not None else "")
    out: List[str] = []
    for ch in s:
        code = ord(ch)
        if ch == "'":
            out.append("''")
        elif ch == "\\":
            out.append("\\\\")
        elif 32 <= code <= 126:
            out.append(ch)
        elif code <= 0xFFFF:
            out.append(f"\\X2\\{code:04X}\\X0\\")
        else:
            out.append("?")
    return "'" + "".join(out) + "'"


def _f(v: float) -> str:
    """فرمت عدد اعشاری تمیز و معتبر STEP (همواره شامل نقطه اعشار، بدون NaN/Inf)."""
    if not math.isfinite(v):
        v = 0.0
    if abs(v) < 1e-9:
        return "0."
    s = f"{v:.4f}".rstrip("0")
    if s.endswith("."):
        return s
    return s


def _norm(vx: float, vy: float, vz: float) -> Tuple[float, float, float]:
    n = math.sqrt(vx * vx + vy * vy + vz * vz)
    if n < 1e-12:
        return (0.0, 0.0, 1.0)
    return (vx / n, vy / n, vz / n)


def _cross(a: Tuple[float, float, float], b: Tuple[float, float, float]) -> Tuple[float, float, float]:
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _dot(a: Tuple[float, float, float], b: Tuple[float, float, float]) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


@dataclass
class IFC4ExportOptions:
    include_frame: bool = True
    include_grid: bool = True
    include_rigid_connections: bool = True
    include_simple_connections: bool = True
    include_panel_zone: bool = True
    include_bolts: bool = True
    include_staircase: bool = True
    story_filter: str = "ALL"  # "ALL" یا نام یک طبقه خاص (مثلاً "STORY1")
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
    plates: int = 0
    bolts: int = 0
    stair_elements: int = 0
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
            "plates": self.plates,
            "bolts": self.bolts,
            "stair_elements": self.stair_elements,
            "materials": self.materials,
            "total_entities": self.total_entities,
        }


# ==============================================================================
# هسته کم‌مصرف و سریع STEP نویس IFC4 (ISO-10303-21)
# ==============================================================================
class _IFC4StepBuilder:
    def __init__(self, project_name: str, author: str, organization: str) -> None:
        self.project_name = project_name or "SteelConnPro_Project"
        self.author = author or "SteelConnPro"
        self.organization = organization or "SteelConnPro Engineering"
        self._lines: List[str] = []
        self._id = 0

        # کش‌ها برای جلوگیری از تکرار هندسه، جهت‌ها، پروفیل‌ها و متریال‌ها
        self._pt3_cache: Dict[Tuple[float, float, float], int] = {}
        self._pt2_cache: Dict[Tuple[float, float], int] = {}
        self._dir3_cache: Dict[Tuple[float, float, float], int] = {}
        self._profile_cache: Dict[Tuple[Any, ...], int] = {}
        self._mat_cache: Dict[str, Dict[str, Any]] = {}
        self._mat_elems: Dict[str, List[int]] = {}
        self._pset_cache: Dict[Tuple[Any, ...], int] = {}
        self._pset_elems: Dict[int, List[int]] = {}

        self._init_header_entities()

    def add(self, entity: str) -> int:
        self._id += 1
        self._lines.append(f"#{self._id}={entity};")
        return self._id

    def pt3(self, x: float, y: float, z: float) -> int:
        k = (round(x, 2), round(y, 2), round(z, 2))
        if k not in self._pt3_cache:
            self._pt3_cache[k] = self.add(f"IFCCARTESIANPOINT(({_f(k[0])},{_f(k[1])},{_f(k[2])}))")
        return self._pt3_cache[k]

    def pt2(self, x: float, y: float) -> int:
        k = (round(x, 2), round(y, 2))
        if k not in self._pt2_cache:
            self._pt2_cache[k] = self.add(f"IFCCARTESIANPOINT(({_f(k[0])},{_f(k[1])}))")
        return self._pt2_cache[k]

    def dir3(self, x: float, y: float, z: float) -> int:
        ux, uy, uz = _norm(x, y, z)
        k = (round(ux, 6), round(uy, 6), round(uz, 6))
        if k not in self._dir3_cache:
            self._dir3_cache[k] = self.add(f"IFCDIRECTION(({_f(k[0])},{_f(k[1])},{_f(k[2])}))")
        return self._dir3_cache[k]

    def axis3d(
        self,
        loc: Tuple[float, float, float],
        axis: Optional[Tuple[float, float, float]] = None,
        ref_dir: Optional[Tuple[float, float, float]] = None,
    ) -> int:
        p = self.pt3(*loc)
        a = f"#{self.dir3(*axis)}" if axis is not None else "$"
        r = f"#{self.dir3(*ref_dir)}" if ref_dir is not None else "$"
        return self.add(f"IFCAXIS2PLACEMENT3D(#{p},{a},{r})")

    def local_placement(
        self,
        loc: Tuple[float, float, float],
        axis: Optional[Tuple[float, float, float]] = None,
        ref_dir: Optional[Tuple[float, float, float]] = None,
        rel_to: Optional[int] = None,
    ) -> int:
        ax = self.axis3d(loc, axis, ref_dir)
        rt = f"#{rel_to}" if rel_to is not None else "$"
        return self.add(f"IFCLOCALPLACEMENT({rt},#{ax})")

    def _init_header_entities(self) -> None:
        now_ts = int(time.time())
        person = self.add(f"IFCPERSON($,{_esc(self.author)},$,$,$,$,$,$)")
        org = self.add(f"IFCORGANIZATION($,{_esc(self.organization)},'Structural Steel Engineering',$,$)")
        p_org = self.add(f"IFCPERSONANDORGANIZATION(#{person},#{org},$)")
        app = self.add(f"IFCAPPLICATION(#{org},'2.0','SteelConnPro BIM IFC4','SteelConnPro')")
        self.owner_hist = self.add(
            f"IFCOWNERHISTORY(#{p_org},#{app},$,.ADDED.,$,$,$,{now_ts})"
        )

        # واحدهای استاندارد SI (میلی‌متر برای دقت اتصالات فولادی در Revit و Tekla)
        u_len = self.add("IFCSIUNIT(*,.LENGTHUNIT.,.MILLI.,.METRE.)")
        u_area = self.add("IFCSIUNIT(*,.AREAUNIT.,$,.SQUARE_METRE.)")
        u_vol = self.add("IFCSIUNIT(*,.VOLUMEUNIT.,$,.CUBIC_METRE.)")
        u_ang = self.add("IFCSIUNIT(*,.PLANEANGLEUNIT.,$,.RADIAN.)")
        u_mass = self.add("IFCSIUNIT(*,.MASSUNIT.,.KILO.,.GRAM.)")
        u_force = self.add("IFCSIUNIT(*,.FORCEUNIT.,.KILO.,.NEWTON.)")
        u_press = self.add("IFCSIUNIT(*,.PRESSUREUNIT.,.MEGA.,.PASCAL.)")
        units = self.add(f"IFCUNITASSIGNMENT((#{u_len},#{u_area},#{u_vol},#{u_ang},#{u_mass},#{u_force},#{u_press}))")

        self.origin_ax = self.axis3d((0.0, 0.0, 0.0), (0.0, 0.0, 1.0), (1.0, 0.0, 0.0))
        self.dir_z = self.dir3(0.0, 0.0, 1.0)
        north_2d = self.add("IFCDIRECTION((0.,1.))")
        self.ctx_3d = self.add(
            f"IFCGEOMETRICREPRESENTATIONCONTEXT($,'Model',3,1.E-05,#{self.origin_ax},#{north_2d})"
        )
        self.subctx_body = self.add(
            f"IFCGEOMETRICREPRESENTATIONSUBCONTEXT('Body','Model',*,*,*,*,#{self.ctx_3d},$,.MODEL_VIEW.,$)"
        )
        self.subctx_axis = self.add(
            f"IFCGEOMETRICREPRESENTATIONSUBCONTEXT('Axis','Model',*,*,*,*,#{self.ctx_3d},$,.GRAPH_VIEW.,$)"
        )
        self.subctx_foot = self.add(
            f"IFCGEOMETRICREPRESENTATIONSUBCONTEXT('FootPrint','Model',*,*,*,*,#{self.ctx_3d},$,.PLAN_VIEW.,$)"
        )

        self.project_id = self.add(
            f"IFCPROJECT({_esc(_new_guid())},#{self.owner_hist},{_esc(self.project_name)},"
            f"'SteelConnPro BIM Structural Steel Model',$,{_esc(self.project_name)},'Design',(#{self.ctx_3d}),#{units})"
        )
        self.site_pl = self.local_placement((0.0, 0.0, 0.0))
        self.site_id = self.add(
            f"IFCSITE({_esc(_new_guid())},#{self.owner_hist},'Project Site',$,$,#{self.site_pl},$,'Site',.ELEMENT.,$,$,0.,$,$)"
        )
        self.bldg_pl = self.local_placement((0.0, 0.0, 0.0), rel_to=self.site_pl)
        self.bldg_id = self.add(
            f"IFCBUILDING({_esc(_new_guid())},#{self.owner_hist},{_esc(self.project_name)},"
            f"'Steel Structure',$,#{self.bldg_pl},$,{_esc(self.project_name)},.ELEMENT.,0.,0.,$)"
        )
        self.add(f"IFCRELAGGREGATES({_esc(_new_guid())},#{self.owner_hist},'ProjectToSite',$,#{self.project_id},(#{self.site_id}))")
        self.add(f"IFCRELAGGREGATES({_esc(_new_guid())},#{self.owner_hist},'SiteToBuilding',$,#{self.site_id},(#{self.bldg_id}))")

    # ------------------------------------------------------------------
    # متریال‌های واقعی + استایل ظاهری دوگانه (سازگار با Revit و Tekla)
    # ------------------------------------------------------------------
    def ensure_material(
        self,
        key: str,
        name: str,
        category: str,
        rgb: Tuple[float, float, float],
        fy_mpa: float = 240.0,
        fu_mpa: float = 370.0,
        e_mpa: float = 200000.0,
        density_kg_m3: float = 7850.0,
        transparency: float = 0.0,
        reflectance: str = "METAL",
        roughness: float = 0.32,
        description: str = "",
    ) -> Dict[str, Any]:
        if key in self._mat_cache:
            return self._mat_cache[key]

        mat_id = self.add(f"IFCMATERIAL({_esc(name)},{_esc(description or name)},{_esc(category)})")

        # خواص مکانیکی استاندارد (Pset_MaterialSteel / Pset_MaterialConcrete)
        props: List[int] = []
        props.append(self.add(f"IFCPROPERTYSINGLEVALUE('MassDensity',$,IFCMASSDENSITYMEASURE({_f(density_kg_m3)}),$)"))
        props.append(self.add(f"IFCPROPERTYSINGLEVALUE('YoungModulus',$,IFCMODULUSOFELASTICITYMEASURE({_f(e_mpa)}),$)"))
        if category.lower() in ("steel", "fastener"):
            props.append(self.add(f"IFCPROPERTYSINGLEVALUE('YieldStress',$,IFCPRESSUREMEASURE({_f(fy_mpa)}),$)"))
            props.append(self.add(f"IFCPROPERTYSINGLEVALUE('UltimateStress',$,IFCPRESSUREMEASURE({_f(fu_mpa)}),$)"))
            props.append(self.add(f"IFCPROPERTYSINGLEVALUE('PoissonRatio',$,IFCPOSITIVERATIOMEASURE(0.3),$)"))
            pset_name = "Pset_MaterialSteel"
        else:
            props.append(self.add(f"IFCPROPERTYSINGLEVALUE('CompressiveStrength',$,IFCPRESSUREMEASURE({_f(fy_mpa)}),$)"))
            props.append(self.add(f"IFCPROPERTYSINGLEVALUE('PoissonRatio',$,IFCPOSITIVERATIOMEASURE(0.2),$)"))
            pset_name = "Pset_MaterialConcrete"
        p_csv = ",".join(f"#{x}" for x in props)
        self.add(f"IFCMATERIALPROPERTIES({_esc(pset_name)},$,({p_csv}),#{mat_id})")

        # استایل سطحی PBR/Shaded برای Revit (از طریق MaterialDefinitionRepresentation) و Tekla (از طریق StyledItem مستقیم)
        col_id = self.add(f"IFCCOLOURRGB({_esc(name)},{_f(rgb[0])},{_f(rgb[1])},{_f(rgb[2])})")
        spec_r = min(1.0, rgb[0] * 0.55 + 0.45)
        spec_g = min(1.0, rgb[1] * 0.55 + 0.45)
        spec_b = min(1.0, rgb[2] * 0.55 + 0.45)
        spec_col = self.add(f"IFCCOLOURRGB($,{_f(spec_r)},{_f(spec_g)},{_f(spec_b)})")
        rend_id = self.add(
            f"IFCSURFACESTYLERENDERING(#{col_id},{_f(transparency)},IFCNORMALISEDRATIOMEASURE(0.88),$,$,$,#{spec_col},"
            f"IFCSPECULARROUGHNESS({_f(roughness)}),.{reflectance}.)"
        )
        style_id = self.add(f"IFCSURFACESTYLE({_esc(name)},.BOTH.,(#{rend_id}))")

        # اتصال استایل به خود IfcMaterial (برای رندر متریال در Revit و BlenderBIM)
        si_mat = self.add(f"IFCSTYLEDITEM($,(#{style_id}),$)")
        sr_mat = self.add(f"IFCSTYLEDREPRESENTATION(#{self.ctx_3d},'Style','Material',(#{si_mat}))")
        self.add(f"IFCMATERIALDEFINITIONREPRESENTATION($,$,(#{sr_mat}),#{mat_id})")

        rec = {"mat_id": mat_id, "style_id": style_id, "name": name}
        self._mat_cache[key] = rec
        self._mat_elems[key] = []
        return rec

    def bind_material(self, mat_key: str, elem_id: int) -> None:
        self._mat_elems.setdefault(mat_key, []).append(elem_id)

    def bind_pset(self, pset_name: str, kv_pairs: Tuple[Tuple[str, Any], ...], elem_id: int) -> None:
        key = (pset_name, kv_pairs)
        pid = self._pset_cache.get(key)
        if pid is None:
            p_ids: List[int] = []
            for k, v in kv_pairs:
                if isinstance(v, bool):
                    val_s = f"IFCBOOLEAN({'.T.' if v else '.F.'})"
                elif isinstance(v, (int, float)):
                    val_s = f"IFCREAL({_f(float(v))})"
                else:
                    val_s = f"IFCLABEL({_esc(v)})"
                p_ids.append(self.add(f"IFCPROPERTYSINGLEVALUE({_esc(k)},$,{val_s},$)"))
            p_csv = ",".join(f"#{x}" for x in p_ids)
            pid = self.add(f"IFCPROPERTYSET({_esc(_new_guid())},#{self.owner_hist},{_esc(pset_name)},$,({p_csv}))")
            self._pset_cache[key] = pid
            self._pset_elems[pid] = []
        self._pset_elems[pid].append(elem_id)

    # ------------------------------------------------------------------
    # پروفیل‌های پارامتریک بومی IFC4 (کش‌شده برای سرعت و حجم کم)
    # ------------------------------------------------------------------
    def profile_rect(self, name: str, x_mm: float, y_mm: float) -> int:
        x_mm = max(2.0, round(x_mm, 2))
        y_mm = max(2.0, round(y_mm, 2))
        k = ("RECT", name, x_mm, y_mm)
        if k not in self._profile_cache:
            self._profile_cache[k] = self.add(f"IFCRECTANGLEPROFILEDEF(.AREA.,{_esc(name)},$,{_f(x_mm)},{_f(y_mm)})")
        return self._profile_cache[k]

    def profile_circle(self, name: str, radius_mm: float) -> int:
        radius_mm = max(2.0, round(radius_mm, 2))
        k = ("CIRC", name, radius_mm)
        if k not in self._profile_cache:
            self._profile_cache[k] = self.add(f"IFCCIRCLEPROFILEDEF(.AREA.,{_esc(name)},$,{_f(radius_mm)})")
        return self._profile_cache[k]

    def profile_i_shape(self, name: str, bf_mm: float, d_mm: float, tw_mm: float, tf_mm: float, r_mm: float = 0.0) -> int:
        bf_mm = max(30.0, round(bf_mm, 2))
        d_mm = max(50.0, round(d_mm, 2))
        tw_mm = max(3.0, min(bf_mm * 0.45, round(tw_mm, 2)))
        tf_mm = max(4.0, min(d_mm * 0.35, round(tf_mm, 2)))
        r_mm = max(0.0, min(r_mm, (bf_mm - tw_mm) * 0.4, (d_mm - 2 * tf_mm) * 0.4))
        r_s = _f(r_mm) if r_mm > 0.5 else "$"
        k = ("I", name, bf_mm, d_mm, tw_mm, tf_mm, r_s)
        if k not in self._profile_cache:
            self._profile_cache[k] = self.add(
                f"IFCISHAPEPROFILEDEF(.AREA.,{_esc(name)},$,{_f(bf_mm)},{_f(d_mm)},{_f(tw_mm)},{_f(tf_mm)},{r_s},$,$)"
            )
        return self._profile_cache[k]

    def profile_box(self, name: str, bf_mm: float, d_mm: float, tw_mm: float) -> int:
        bf_mm = max(40.0, round(bf_mm, 2))
        d_mm = max(40.0, round(d_mm, 2))
        tw_mm = max(3.0, min(min(bf_mm, d_mm) * 0.42, round(tw_mm, 2)))
        k = ("BOX", name, bf_mm, d_mm, tw_mm)
        if k not in self._profile_cache:
            self._profile_cache[k] = self.add(
                f"IFCRECTANGLEHOLLOWPROFILEDEF(.AREA.,{_esc(name)},$,{_f(bf_mm)},{_f(d_mm)},{_f(tw_mm)},$,$)"
            )
        return self._profile_cache[k]

    def profile_pipe(self, name: str, d_out_mm: float, tw_mm: float) -> int:
        r_out = max(15.0, round(d_out_mm * 0.5, 2))
        tw_mm = max(2.5, min(r_out * 0.75, round(tw_mm, 2)))
        k = ("PIPE", name, r_out, tw_mm)
        if k not in self._profile_cache:
            self._profile_cache[k] = self.add(
                f"IFCCIRCLEHOLLOWPROFILEDEF(.AREA.,{_esc(name)},$,{_f(r_out)},{_f(tw_mm)})"
            )
        return self._profile_cache[k]

    def profile_u_shape(self, name: str, d_mm: float, bf_mm: float, tw_mm: float, tf_mm: float) -> int:
        d_mm = max(50.0, round(d_mm, 2))
        bf_mm = max(25.0, round(bf_mm, 2))
        tw_mm = max(3.0, min(bf_mm * 0.45, round(tw_mm, 2)))
        tf_mm = max(4.0, min(d_mm * 0.35, round(tf_mm, 2)))
        k = ("U", name, d_mm, bf_mm, tw_mm, tf_mm)
        if k not in self._profile_cache:
            self._profile_cache[k] = self.add(
                f"IFCUSHAPEPROFILEDEF(.AREA.,{_esc(name)},$,{_f(d_mm)},{_f(bf_mm)},{_f(tw_mm)},{_f(tf_mm)},$,$,$)"
            )
        return self._profile_cache[k]

    def profile_l_shape(self, name: str, leg1_mm: float, leg2_mm: float, t_mm: float) -> int:
        leg1_mm = max(30.0, round(leg1_mm, 2))
        leg2_mm = max(30.0, round(leg2_mm, 2))
        t_mm = max(3.0, min(min(leg1_mm, leg2_mm) * 0.40, round(t_mm, 2)))
        k = ("L", name, leg1_mm, leg2_mm, t_mm)
        if k not in self._profile_cache:
            self._profile_cache[k] = self.add(
                f"IFCLSHAPEPROFILEDEF(.AREA.,{_esc(name)},$,{_f(leg1_mm)},{_f(leg2_mm)},{_f(t_mm)},$,$,$)"
            )
        return self._profile_cache[k]

    def profile_cruciform(self, name: str, d_mm: float, bf_mm: float, tw_mm: float, tf_mm: float) -> int:
        """پروفیل صلیبی دقیق (CRS — دو I متعامد) با چندضلعی بسته ۲۰رأسی."""
        d_mm = max(120.0, round(d_mm, 1))
        bf_mm = max(80.0, min(d_mm * 0.85, round(bf_mm, 1)))
        tw_mm = max(6.0, min(bf_mm * 0.3, round(tw_mm, 1)))
        tf_mm = max(8.0, min(d_mm * 0.2, round(tf_mm, 1)))
        k = ("CRS", name, d_mm, bf_mm, tw_mm, tf_mm)
        if k in self._profile_cache:
            return self._profile_cache[k]
        hd = 0.5 * d_mm
        hb = 0.5 * bf_mm
        htw = 0.5 * tw_mm
        # پیمایش پادساعتگرد مرز خارجی مقطع صلیبی متقارن
        pts_2d = [
            (-hb, hd), (-hb, hd - tf_mm), (-htw, hd - tf_mm), (-htw, htw),
            (-hd + tf_mm, htw), (-hd + tf_mm, hb), (-hd, hb), (-hd, -hb),
            (-hd + tf_mm, -hb), (-hd + tf_mm, -htw), (-htw, -htw), (-htw, -hd + tf_mm),
            (-hb, -hd + tf_mm), (-hb, -hd), (hb, -hd), (hb, -hd + tf_mm),
            (htw, -hd + tf_mm), (htw, -htw), (hd - tf_mm, -htw), (hd - tf_mm, -hb),
            (hd, -hb), (hd, hb), (hd - tf_mm, hb), (hd - tf_mm, htw),
            (htw, htw), (htw, hd - tf_mm), (hb, hd - tf_mm), (hb, hd),
        ]
        pts_2d.append(pts_2d[0])
        p_ids = [self.pt2(px, py) for (px, py) in pts_2d]
        pl = self.add(f"IFCPOLYLINE(({','.join(f'#{i}' for i in p_ids)}))")
        prof_id = self.add(f"IFCARBITRARYCLOSEDPROFILEDEF(.AREA.,{_esc(name)},#{pl})")
        self._profile_cache[k] = prof_id
        return prof_id

    def profile_for_section(self, sec: Optional[SectionGeometry], fallback_name: str = "IPE200") -> int:
        if sec is None or not sec.is_valid_geometry:
            return self.profile_i_shape(fallback_name, 100.0, 200.0, 6.0, 8.5, 12.0)

        nm = sec.name or fallback_name
        nu = nm.upper()
        d_mm = max(40.0, sec.d * 1000.0)
        bf_mm = max(30.0, (sec.bf if sec.bf > 0 else sec.d) * 1000.0)
        tw_mm = max(3.0, (sec.tw if sec.tw > 0 else max(0.006, sec.d * 0.04)) * 1000.0)
        tf_mm = max(4.0, (sec.tf if sec.tf > 0 else tw_mm / 1000.0) * 1000.0)
        r_mm = max(0.0, sec.r_fillet * 1000.0)
        fam = (sec.shape_family or "I").upper()

        if fam == "BOX" or nu.startswith(("BOX", "CFT", "JB", "HSS")):
            return self.profile_box(nm, bf_mm, d_mm, max(tw_mm, tf_mm))
        if fam == "PIPE" or nu.startswith(("PIPE", "TUBE", "CHS")):
            return self.profile_pipe(nm, d_mm, max(tw_mm, tf_mm))
        if fam in ("CRS", "CRS_ASYM") or nu.startswith("CRS"):
            return self.profile_cruciform(nm, d_mm, bf_mm, tw_mm, tf_mm)
        if fam == "CHANNEL" or nu.startswith(("UNP", "UPE")):
            return self.profile_u_shape(nm, d_mm, bf_mm, tw_mm, tf_mm)
        if fam == "ANGLE" or nu.startswith("L"):
            return self.profile_l_shape(nm, d_mm, bf_mm, max(tw_mm, tf_mm))
        if fam == "RECT" or (tf_mm <= 4.1 and tw_mm <= 3.1 and nu.startswith(("C", "B", "CONC"))):
            return self.profile_rect(nm, bf_mm, d_mm)
        # I / PG / IPE / IPB / HEB / DOUBLE_I / BUILTUP
        return self.profile_i_shape(nm, bf_mm, d_mm, tw_mm, tf_mm, r_mm)

    def make_extruded_shape(self, profile_id: int, depth_mm: float, style_id: int, pos_ax: Optional[int] = None) -> int:
        depth_mm = max(1.0, float(depth_mm))
        ax_id = pos_ax if pos_ax is not None else self.origin_ax
        solid = self.add(f"IFCEXTRUDEDAREASOLID(#{profile_id},#{ax_id},#{self.dir_z},{_f(depth_mm)})")
        # الصاق مستقیم رنگ/استایل به هندسه (خوانده‌شده در Tekla، Revit، Navisworks و BIMvision)
        self.add(f"IFCSTYLEDITEM(#{solid},(#{style_id}),$)")
        rep = self.add(f"IFCSHAPEREPRESENTATION(#{self.subctx_body},'Body','SweptSolid',(#{solid}))")
        return self.add(f"IFCPRODUCTDEFINITIONSHAPE($,$,(#{rep}))")

    def make_box_element(
        self,
        ifc_class: str,
        predefined_type: str,
        name: str,
        tag: str,
        mat_key: str,
        origin_mm: Tuple[float, float, float],
        axis_z: Tuple[float, float, float],
        ref_x: Tuple[float, float, float],
        size_x_mm: float,
        size_y_mm: float,
        extrude_z_mm: float,
        pset_kv: Optional[Tuple[Tuple[str, Any], ...]] = None,
        pset_name: str = "Pset_SteelConnPro_Plate",
        rel_placement: Optional[int] = None,
    ) -> int:
        mat = self._mat_cache[mat_key]
        prof = self.profile_rect(f"PL{int(round(size_x_mm))}x{int(round(size_y_mm))}", size_x_mm, size_y_mm)
        shape = self.make_extruded_shape(prof, extrude_z_mm, mat["style_id"])
        pl = self.local_placement(origin_mm, axis_z, ref_x, rel_to=rel_placement)
        eid = self.add(
            f"{ifc_class}({_esc(_new_guid())},#{self.owner_hist},{_esc(name)},$,{_esc(name)},"
            f"#{pl},#{shape},{_esc(tag)},.{predefined_type}.)"
        )
        self.bind_material(mat_key, eid)
        if pset_kv:
            self.bind_pset(pset_name, pset_kv, eid)
        return eid

    def make_bolt_element(
        self,
        name: str,
        tag: str,
        mat_key: str,
        origin_mm: Tuple[float, float, float],
        axis_z: Tuple[float, float, float],
        ref_x: Tuple[float, float, float],
        diam_mm: float,
        length_mm: float,
        rel_placement: Optional[int] = None,
    ) -> int:
        mat = self._mat_cache[mat_key]
        prof = self.profile_circle(f"M{int(round(diam_mm))}", diam_mm * 0.5)
        shape = self.make_extruded_shape(prof, length_mm, mat["style_id"])
        pl = self.local_placement(origin_mm, axis_z, ref_x, rel_to=rel_placement)
        eid = self.add(
            f"IFCMECHANICALFASTENER({_esc(_new_guid())},#{self.owner_hist},{_esc(name)},$,{_esc(name)},"
            f"#{pl},#{shape},{_esc(tag)},{_f(diam_mm)},{_f(length_mm)},.BOLT.)"
        )
        self.bind_material(mat_key, eid)
        return eid

    def finalize_relations(self) -> None:
        """ثبت یکجای روابط متریال و PropertySetها (به‌صورت دسته‌ای برای بهینه‌سازی حجم فایل)."""
        for mkey, elems in self._mat_elems.items():
            if not elems:
                continue
            mat_id = self._mat_cache[mkey]["mat_id"]
            # تقسیم به دسته‌های ۵۰۰تایی برای خوانایی بهتر در Revit
            for i in range(0, len(elems), 500):
                chunk = ",".join(f"#{e}" for e in elems[i : i + 500])
                self.add(
                    f"IFCRELASSOCIATESMATERIAL({_esc(_new_guid())},#{self.owner_hist},"
                    f"{_esc('MatRel_' + mkey)},$,({chunk}),#{mat_id})"
                )

        for pid, elems in self._pset_elems.items():
            if not elems:
                continue
            for i in range(0, len(elems), 500):
                chunk = ",".join(f"#{e}" for e in elems[i : i + 500])
                self.add(
                    f"IFCRELDEFINESBYPROPERTIES({_esc(_new_guid())},#{self.owner_hist},"
                    f"$,$,({chunk}),#{pid})"
                )

    def write_file(self, out_path: Path, progress_cb: Optional[Callable[[int, str], None]] = None) -> None:
        if progress_cb:
            progress_cb(86, "ثبت روابط متریال و PropertySetهای BIM...")
        self.finalize_relations()
        ts = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
        hdr = [
            "ISO-10303-21;",
            "HEADER;",
            "FILE_DESCRIPTION(('ViewDefinition [DesignTransferView_V1.0]'),'2;1');",
            f"FILE_NAME({_esc(out_path.name)},{_esc(ts)},({_esc(self.author)}),({_esc(self.organization)}),'SteelConnPro BIM IFC4 Engine v2.0','SteelConnPro v2.0','');",
            "FILE_SCHEMA(('IFC4'));",
            "ENDSEC;",
            "DATA;",
        ]
        ftr = ["ENDSEC;", "END-ISO-10303-21;"]
        out_path.parent.mkdir(parents=True, exist_ok=True)
        total_lines = max(1, len(self._lines))
        chunk_sz = 20000
        with open(out_path, "w", encoding="utf-8", newline="\n", buffering=1024 * 1024) as f:
            f.write("\n".join(hdr))
            f.write("\n")
            for idx in range(0, len(self._lines), chunk_sz):
                f.write("\n".join(self._lines[idx : idx + chunk_sz]))
                f.write("\n")
                if progress_cb:
                    frac = min(1.0, (idx + chunk_sz) / total_lines)
                    progress_cb(88 + int(frac * 11), f"نوشتن فایل IFC4 روی دیسک ({min(total_lines, idx + chunk_sz):,}/{total_lines:,} موجودیت)...")
                time.sleep(0.001)
            f.write("\n".join(ftr))
            f.write("\n")


# ==============================================================================
# توابع کمکی جهت‌دهی سه‌بعدی، خوشه‌بندی آکس‌ها و تولید اتصالات
# ==============================================================================
def _beam_frame_basis(p1: Tuple[float, float, float], p2: Tuple[float, float, float]) -> Tuple[Tuple[float, float, float], Tuple[float, float, float], Tuple[float, float, float], float]:
    """
    بازگرداندن (u_axis, v_width_x, v_depth_y, length) برای یک عضو خطی از p1 به p2:
      - u_axis (محور Z محلی IFC = امتداد اکستروژن)
      - v_depth_y (محور Y محلی IFC = عمق مقطع I به سمت بالا)
      - v_width_x (محور X محلی IFC = عرض بال، راست‌دست: u × v_x = v_y)
    """
    dx, dy, dz = p2[0] - p1[0], p2[1] - p1[1], p2[2] - p1[2]
    L = math.sqrt(dx * dx + dy * dy + dz * dz)
    if L < 1e-6:
        return (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0), 0.0
    u = (dx / L, dy / L, dz / L)
    if abs(u[2]) < 0.985:
        # تصویر بردار قائم (0,0,1) عمود بر محور تیر
        up_proj = (-u[2] * u[0], -u[2] * u[1], 1.0 - u[2] * u[2])
        vy = _norm(*up_proj)
        vx = _norm(*_cross(vy, u))
    else:
        vx = (0.0, -1.0, 0.0)
        vy = _norm(*_cross(u, vx))
    return u, vx, vy, L


def _cluster_coords_mm(vals_mm: List[float], tol_mm: float = 250.0) -> List[float]:
    if not vals_mm:
        return []
    sv = sorted(vals_mm)
    clusters: List[List[float]] = [[sv[0]]]
    for v in sv[1:]:
        if abs(v - clusters[-1][-1]) <= tol_mm:
            clusters[-1].append(v)
        else:
            clusters.append([v])
    # فقط آکس‌هایی که حداقل ۲ ستون روی آن‌هاست (یا اگر کل مدل کوچک است، همه)
    keep = [sum(c) / len(c) for c in clusters if len(c) >= 2]
    if len(keep) < 2:
        keep = [sum(c) / len(c) for c in clusters]
    return [round(v, 1) for v in keep]


def _pick_steel_mat_key(role: str, sec: Optional[SectionGeometry], mat_name: str, fy_mpa: float) -> str:
    mu = (mat_name or "").upper()
    sn = (sec.name if sec else "").upper()
    if role == "COL":
        if sn.startswith("CFT"):
            return "COL_CFT"
        if "52" in mu or "52" in sn or fy_mpa >= 310.0:
            return "COL_ST52"
        if mu.startswith("C") and fy_mpa < 100.0:
            return "CONC_C25"
        return "COL_ST37"
    if role == "BEAM_RIGID":
        return "BM_RIGID_ST52" if ("52" in mu or "52" in sn or fy_mpa >= 310.0) else "BM_RIGID_ST37"
    if role == "BEAM_SIMPLE":
        return "BM_SIMPLE_ST52" if ("52" in mu or "52" in sn or fy_mpa >= 310.0) else "BM_SIMPLE_ST37"
    if role == "BRACE":
        return "BRACE_ST52" if ("52" in mu or "52" in sn or fy_mpa >= 310.0) else "BRACE_ST37"
    return "BM_RIGID_ST37"


def _add_rigid_conn_3d(
    b: _IFC4StepBuilder,
    bm: BeamData,
    res: Any,
    end_idx: int,
    storey_pl: int,
    storey_z_mm: float,
    include_bolts: bool,
    stats: IFC4ExportStats,
) -> List[int]:
    """تولید ورق‌ها و پیچ‌های سه‌بعدی یک انتهای اتصال صلب (WFP / BFP / TREE_SPLICE / RBS)."""
    created: List[int] = []
    sec = bm.section
    if sec is None or not sec.is_valid_geometry:
        return created

    p_i = (bm.coord_i[0] * 1000.0, bm.coord_i[1] * 1000.0, bm.coord_i[2] * 1000.0 - storey_z_mm)
    p_j = (bm.coord_j[0] * 1000.0, bm.coord_j[1] * 1000.0, bm.coord_j[2] * 1000.0 - storey_z_mm)
    if end_idx == 0:
        p0, p1 = p_i, p_j
        off_mm = max(120.0, bm.offset_i * 1000.0)
    else:
        p0, p1 = p_j, p_i
        off_mm = max(120.0, bm.offset_j * 1000.0)

    u, vx, vy, L = _beam_frame_basis(p0, p1)
    if L < off_mm + 200.0:
        return created

    # نقطه شروع روی بر ستون
    def pt_at(s_along: float, s_x: float, s_y: float) -> Tuple[float, float, float]:
        return (
            p0[0] + u[0] * s_along + vx[0] * s_x + vy[0] * s_y,
            p0[1] + u[1] * s_along + vx[1] * s_x + vy[1] * s_y,
            p0[2] + u[2] * s_along + vx[2] * s_x + vy[2] * s_y,
        )

    d_mm = sec.d * 1000.0
    bf_mm = sec.bf * 1000.0
    tf_mm = sec.tf * 1000.0
    tw_mm = sec.tw * 1000.0
    ct = (getattr(res, "conn_type", "") or "").upper()
    fc = getattr(res, "flange_connection", None) or {}
    wc = getattr(res, "web_connection", None) or {}
    tid = getattr(res, "type_id", "") or ct
    mat_pl = "CONN_RIGID_ST52" if "52" in str(fc.get("plate_steel", "")).upper() else "CONN_RIGID_ST37"

    if ct == "WFP":
        ptop = fc.get("plate_top", {}) or {}
        pbot = fc.get("plate_bottom", {}) or {}
        lt = float(ptop.get("L_final_mm", 320.0) or 320.0)
        tt = float(ptop.get("t_mm", 15.0) or 15.0)
        bt = float(ptop.get("b1_mm", max(80.0, bf_mm - 30.0)) or max(80.0, bf_mm - 30.0))
        lb = float(pbot.get("L_final_mm", lt) or lt)
        tb = float(pbot.get("t_mm", tt) or tt)
        bb = float(pbot.get("b3_mm", bf_mm + 40.0) or (bf_mm + 40.0))

        # ورق بال بالا (روی بال فوقانی) و بال پایین (زیر بال تحتانی)
        created.append(b.make_box_element(
            "IFCPLATE", "SHEET", f"WFP_TopPL_{tid}", f"{bm.label}_{tid}_TP", mat_pl,
            pt_at(off_mm, 0.0, 0.5 * d_mm + 0.5 * tt), u, vx, bt, tt, lt,
            pset_kv=(("ConnType", "WFP"), ("TypeID", tid), ("Part", "TopFlangePlate"), ("Thickness_mm", tt), ("Length_mm", lt)),
            rel_placement=storey_pl,
        ))
        created.append(b.make_box_element(
            "IFCPLATE", "SHEET", f"WFP_BotPL_{tid}", f"{bm.label}_{tid}_BP", mat_pl,
            pt_at(off_mm, 0.0, -0.5 * d_mm - 0.5 * tb), u, vx, bb, tb, lb,
            pset_kv=(("ConnType", "WFP"), ("TypeID", tid), ("Part", "BottomFlangePlate"), ("Thickness_mm", tb), ("Length_mm", lb)),
            rel_placement=storey_pl,
        ))
        stats.plates += 2

    elif ct == "BFP":
        lp = float(fc.get("plate_length_mm", 360.0) or 360.0)
        tp = float(fc.get("plate_thickness_mm", 20.0) or 20.0)
        bt = float(fc.get("top_plate_width_beam_mm", bf_mm) or bf_mm)
        bb = float(fc.get("bottom_plate_width_mm", bf_mm) or bf_mm)
        for part_nm, w_p, sgn in (("TopBFP", bt, 1.0), ("BotBFP", bb, -1.0)):
            created.append(b.make_box_element(
                "IFCPLATE", "SHEET", f"BFP_{part_nm}_{tid}", f"{bm.label}_{tid}_{part_nm}", mat_pl,
                pt_at(off_mm, 0.0, sgn * (0.5 * d_mm + 0.5 * tp)), u, vx, w_p, tp, lp,
                pset_kv=(("ConnType", "BFP"), ("TypeID", tid), ("Part", part_nm), ("Thickness_mm", tp), ("Length_mm", lp)),
                rel_placement=storey_pl,
            ))
            stats.plates += 1
        if include_bolts:
            db = float(fc.get("bolt_diameter_mm", 24.0) or 24.0)
            s_r = float(fc.get("spacing_rows_mm", 75.0) or 75.0)
            g_c = float(fc.get("gage_cols_mm", max(80.0, bf_mm * 0.55)) or max(80.0, bf_mm * 0.55))
            n_tot = int(fc.get("bolt_count", 8) or 8)
            n_rows = max(2, min(8, n_tot // 2))
            le_l = float(fc.get("edge_long_mm", 45.0) or 45.0)
            for sgn_z in (1.0, -1.0):
                for ir in range(n_rows):
                    s_pos = off_mm + lp - le_l - ir * s_r
                    if s_pos < off_mm + 20.0:
                        continue
                    for sgn_x in (-0.5, 0.5):
                        b_len = tp + tf_mm + 24.0
                        b_org = pt_at(s_pos, sgn_x * g_c, sgn_z * (0.5 * d_mm + 0.5 * tp - 0.5 * tf_mm) - 0.5 * b_len)
                        created.append(b.make_bolt_element(
                            f"Bolt_M{int(db)}_{tid}", f"{bm.label}_B{ir}", "BOLT_109",
                            b_org, vy, vx, db, b_len, rel_placement=storey_pl,
                        ))
                        stats.bolts += 1

    elif ct == "TREE_SPLICE":
        stub_mm = float(fc.get("stub_length_mm", 1000.0) or 1000.0)
        l_sp = float(fc.get("plate_total_length_mm", 520.0) or 520.0)
        t_sp = float(fc.get("plate_thickness_mm", 20.0) or 20.0)
        s_start = off_mm + max(200.0, stub_mm - 0.5 * l_sp)
        if s_start + l_sp < L * 0.65:
            for part_nm, sgn in (("TreeSpliceTop", 1.0), ("TreeSpliceBot", -1.0)):
                created.append(b.make_box_element(
                    "IFCPLATE", "SHEET", f"{part_nm}_{tid}", f"{bm.label}_{tid}_{part_nm}", mat_pl,
                    pt_at(s_start, 0.0, sgn * (0.5 * d_mm + 0.5 * t_sp)), u, vx, bf_mm, t_sp, l_sp,
                    pset_kv=(("ConnType", "TREE_SPLICE"), ("TypeID", tid), ("Stub_mm", stub_mm), ("Thickness_mm", t_sp)),
                    rel_placement=storey_pl,
                ))
                stats.plates += 1

    # ورق برشی جان (مشترک برای RBS / WFP / BFP)
    hw_p = float(wc.get("plate_height_mm", max(100.0, d_mm - 2.0 * tf_mm - 40.0)) or max(100.0, d_mm - 2.0 * tf_mm - 40.0))
    bw_p = float(wc.get("plate_width_mm", 110.0) or 110.0)
    tw_p = float(wc.get("plate_thickness_mm", 10.0) or 10.0)
    if tw_p >= 6.0 and bw_p >= 50.0 and ct in ("RBS", "WFP", "BFP"):
        created.append(b.make_box_element(
            "IFCPLATE", "SHEET", f"{ct}_WebTab_{tid}", f"{bm.label}_{tid}_WT", mat_pl,
            pt_at(off_mm, 0.5 * tw_mm + 0.5 * tw_p, 0.0), u, vx, tw_p, hw_p, bw_p,
            pset_kv=(("ConnType", ct), ("TypeID", tid), ("Part", "WebShearPlate"), ("Thickness_mm", tw_p)),
            rel_placement=storey_pl,
        ))
        stats.plates += 1
    return created


def _add_simple_conn_3d(
    b: _IFC4StepBuilder,
    bm: BeamData,
    grp: Any,
    end_tag: str,
    storey_pl: int,
    storey_z_mm: float,
    include_bolts: bool,
    stats: IFC4ExportStats,
) -> List[int]:
    """تولید ورق‌ها، نبشی‌ها و پیچ‌های سه‌بعدی یک انتهای اتصال مفصلی (جوشی یا پیچی)."""
    created: List[int] = []
    sec = bm.section
    dr = getattr(grp, "design_result", None)
    if sec is None or not sec.is_valid_geometry or dr is None:
        return created

    p_i = (bm.coord_i[0] * 1000.0, bm.coord_i[1] * 1000.0, bm.coord_i[2] * 1000.0 - storey_z_mm)
    p_j = (bm.coord_j[0] * 1000.0, bm.coord_j[1] * 1000.0, bm.coord_j[2] * 1000.0 - storey_z_mm)
    if end_tag == "I":
        p0, p1 = p_i, p_j
        off_mm = max(25.0, bm.offset_i * 1000.0)
    else:
        p0, p1 = p_j, p_i
        off_mm = max(25.0, bm.offset_j * 1000.0)

    u, vx, vy, L = _beam_frame_basis(p0, p1)
    if L < off_mm + 120.0:
        return created

    def pt_at(s_along: float, s_x: float, s_y: float) -> Tuple[float, float, float]:
        return (
            p0[0] + u[0] * s_along + vx[0] * s_x + vy[0] * s_y,
            p0[1] + u[1] * s_along + vx[1] * s_x + vy[1] * s_y,
            p0[2] + u[2] * s_along + vx[2] * s_x + vy[2] * s_y,
        )

    d_mm = sec.d * 1000.0
    bf_mm = sec.bf * 1000.0
    tw_mm = sec.tw * 1000.0
    g = dr.geometry or {}
    ct = grp.conn_type
    tid = grp.type_id
    mat_s = "CONN_SIMPLE_ST52" if "52" in str(dr.steel_grade).upper() else "CONN_SIMPLE_ST37"

    if ct in ("SIMPLE_SEAT", "SIMPLE_STIFF_SEAT", "BOLT_SEAT", "BOLT_STIFF_SEAT"):
        w_s = float(g.get("w_seat_mm", g.get("L_seat_mm", max(140.0, bf_mm + 40.0))) or max(140.0, bf_mm + 40.0))
        bs = float(g.get("bs_mm", g.get("leg_mm", 140.0)) or 140.0)
        tp = float(g.get("tp_mm", g.get("t_a_mm", 14.0)) or 14.0)
        created.append(b.make_box_element(
            "IFCPLATE", "SHEET", f"{ct}_Seat_{tid}", f"{bm.label}_{tid}_SEAT", mat_s,
            pt_at(off_mm, 0.0, -0.5 * d_mm - 0.5 * tp), u, vx, w_s, tp, bs,
            pset_kv=(("ConnType", ct), ("TypeID", tid), ("Spec", dr.primary_spec)),
            rel_placement=storey_pl,
        ))
        stats.plates += 1
        if "STIFF" in ct:
            hs = float(g.get("hs_mm", 280.0) or 280.0)
            ts = float(g.get("ts_mm", 15.0) or 15.0)
            ns = int(g.get("n_stiffeners", 1) or 1)
            xs = [0.0] if ns == 1 else ([-w_s * 0.25, w_s * 0.25] if ns == 2 else [-w_s * 0.30, 0.0, w_s * 0.30])
            for idx_s, xoff in enumerate(xs):
                created.append(b.make_box_element(
                    "IFCPLATE", "SHEET", f"{ct}_Stiff_{tid}", f"{bm.label}_{tid}_ST{idx_s}", mat_s,
                    pt_at(off_mm, xoff, -0.5 * d_mm - tp - 0.5 * hs), u, vx, ts, hs, bs * 0.85,
                    rel_placement=storey_pl,
                ))
                stats.plates += 1
    elif ct == "BOLT_ENDPLATE":
        L_ep = float(g.get("L_mm", min(d_mm * 0.72, 220.0)) or 200.0)
        b_ep = float(g.get("b_ep_mm", max(130.0, bf_mm * 0.85)) or 150.0)
        tp = float(g.get("tp_mm", 10.0) or 10.0)
        created.append(b.make_box_element(
            "IFCPLATE", "SHEET", f"EndPlate_{tid}", f"{bm.label}_{tid}_EP", mat_s,
            pt_at(off_mm, 0.0, 0.0), u, vx, b_ep, L_ep, tp,
            pset_kv=(("ConnType", ct), ("TypeID", tid), ("Spec", dr.primary_spec)),
            rel_placement=storey_pl,
        ))
        stats.plates += 1
    else:
        # ورق تکی / دوورقه / نبشی دوبل / نبشی تک / سپری
        L_pl = float(g.get("L_mm", g.get("h_mm", min(d_mm * 0.70, 220.0))) or 180.0)
        b_pl = float(g.get("b_pl_mm", g.get("b_mm", g.get("leg_mm", 95.0))) or 95.0)
        t_pl = float(g.get("tp_mm", g.get("t_mm", g.get("t_a_mm", g.get("ts_mm", 10.0)))) or 10.0)
        sides = [-1.0, 1.0] if ct in ("SIMPLE_2L", "BOLT_2L_ALL", "BOLT_2L_WB", "BOLT_DBL_PLATE") else [1.0]
        for sgn in sides:
            created.append(b.make_box_element(
                "IFCPLATE", "SHEET", f"{ct}_PL_{tid}", f"{bm.label}_{tid}_PL", mat_s,
                pt_at(off_mm, sgn * (0.5 * tw_mm + 0.5 * t_pl), 0.0), u, vx, t_pl, L_pl, b_pl,
                pset_kv=(("ConnType", ct), ("TypeID", tid), ("Spec", dr.primary_spec)),
                rel_placement=storey_pl,
            ))
            stats.plates += 1

        # پیچ‌های سه‌بعدی برای اتصالات پیچی
        if include_bolts and ct.startswith("BOLT_"):
            db = float(g.get("d_b_mm", 20.0) or 20.0)
            nr = min(8, max(2, int(g.get("n_rows", g.get("n_bolts_per_col", 3)) or 3)))
            s_v = float(g.get("s_mm", g.get("F4_mm", 65.0)) or 65.0)
            a_m = float(g.get("a_mm", b_pl * 0.55) or b_pl * 0.55)
            b_len = tw_mm + len(sides) * t_pl + 22.0
            for ir in range(nr):
                y_b = (ir - 0.5 * (nr - 1)) * min(s_v, (L_pl - 40.0) / max(1, nr - 1))
                b_org = pt_at(off_mm + min(b_pl - 20.0, a_m), -0.5 * b_len, y_b)
                created.append(b.make_bolt_element(
                    f"Bolt_M{int(db)}_{tid}", f"{bm.label}_{tid}_B{ir}", "BOLT_109",
                    b_org, vx, vy, db, b_len, rel_placement=storey_pl,
                ))
                stats.bolts += 1
    return created


def _add_panel_zone_3d(
    b: _IFC4StepBuilder,
    snap: StructuralModelSnapshot,
    pz_res: Any,
    storey_pl: int,
    storey_z_mm: float,
    stats: IFC4ExportStats,
) -> List[int]:
    """تولید ورق‌های پیوستگی / دیافراگم داخلی و ورق مضاعف چشمه اتصال در گره ستون."""
    created: List[int] = []
    jnt = snap.joints.get(pz_res.joint_name)
    if jnt is None:
        return created
    col_name = jnt.column_below or jnt.column_above
    col = snap.columns.get(col_name) if col_name else None
    if col is None or col.section is None or not col.section.is_valid_geometry:
        return created

    t_cp = max(
        getattr(pz_res.dir_x, "t_continuity_selected_mm", 0.0) if pz_res.dir_x else 0.0,
        getattr(pz_res.dir_y, "t_continuity_selected_mm", 0.0) if pz_res.dir_y else 0.0,
    )
    if t_cp < 6.0:
        return created

    # ارتفاع تیر مرجع گره برای محل دو ورق پیوستگی بالا و پایین
    b_depths = []
    for bnm in list(jnt.x_beams) + list(jnt.y_beams):
        bm = snap.beams.get(bnm)
        if bm and bm.section and bm.section.d > 0:
            b_depths.append(bm.section.d * 1000.0)
    d_bm = max(b_depths) if b_depths else 400.0

    cx, cy, cz = jnt.coord[0] * 1000.0, jnt.coord[1] * 1000.0, jnt.coord[2] * 1000.0 - storey_z_mm
    d_c = col.section.d * 1000.0
    bf_c = col.section.bf * 1000.0
    tw_c = max(10.0, col.section.tw * 1000.0)
    tf_c = max(12.0, col.section.tf * 1000.0)
    ang = math.radians(col.local_angle_deg)
    ref_x = (math.sin(ang), -math.cos(ang), 0.0)

    px = max(60.0, bf_c - 2.0 * tw_c)
    py = max(60.0, d_c - 2.0 * tf_c)
    for tag_s, z_off in (("Top", -0.5 * t_cp), ("Bot", -d_bm + 0.5 * t_cp)):
        created.append(b.make_box_element(
            "IFCPLATE", "SHEET", f"PZ_ContPL_{jnt.name}_{tag_s}", f"PZ_{jnt.name}_{tag_s}", "PZ_STIFF",
            (cx, cy, cz + z_off - 0.5 * t_cp), (0.0, 0.0, 1.0), ref_x, px, py, t_cp,
            pset_kv=(("Joint", jnt.name), ("Part", f"ContinuityPlate_{tag_s}"), ("Thickness_mm", t_cp)),
            rel_placement=storey_pl,
        ))
        stats.plates += 1
    return created


# ==============================================================================
# تابع اصلی خروجی IFC4
# ==============================================================================
def export_model_to_ifc4(
    output_path: str | Path,
    project_name: str,
    snap: StructuralModelSnapshot,
    typ_summary: Optional[Any] = None,
    simple_summary: Optional[Any] = None,
    simple_bolted_summary: Optional[Any] = None,
    pz_results: Optional[List[Any]] = None,
    stair_package: Optional[Any] = None,
    options: Optional[IFC4ExportOptions] = None,
    progress_cb: Optional[Callable[[int, str], None]] = None,
) -> IFC4ExportStats:
    """تولید کامل فایل استاندارد IFC4 (مناسب برای Tekla Structures و Autodesk Revit) همراه با متریال و رنگ‌بندی واقعی."""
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

    with debug_step(f"تولید مدل سه‌بعدی BIM استاندارد IFC4: {out_p.name}", "IFC4Exporter"):
        _report(2, f"آماده‌سازی ساختار BIM و پالت متریال‌ها ({out_p.name})...", force_log=True)
        b = _IFC4StepBuilder(project_name, opts.author, opts.organization)

        # ۱) تعریف پالت متریال‌های واقعی سازه‌ای با خواص مکانیکی و رندرینگ فلزی/مات
        b.ensure_material("COL_ST52", "Steel - ST52 (Columns)", "Steel", (0.17, 0.33, 0.55), 360.0, 520.0, 200000.0, 7850.0, reflectance="METAL", roughness=0.30, description="Structural Steel ST52 (S355) Columns")
        b.ensure_material("COL_ST37", "Steel - ST37 (Columns)", "Steel", (0.24, 0.44, 0.68), 240.0, 370.0, 200000.0, 7850.0, reflectance="METAL", roughness=0.32, description="Structural Steel ST37 (S235) Columns")
        b.ensure_material("COL_CFT", "Composite - CFT Column", "Steel", (0.15, 0.46, 0.54), 360.0, 520.0, 200000.0, 7850.0, reflectance="METAL", roughness=0.30, description="Concrete-Filled Steel Tube Column")
        b.ensure_material("BM_RIGID_ST37", "Steel - ST37 (Moment Beam)", "Steel", (0.26, 0.56, 0.80), 240.0, 370.0, 200000.0, 7850.0, reflectance="METAL", roughness=0.32, description="Moment Frame Steel Beam ST37")
        b.ensure_material("BM_RIGID_ST52", "Steel - ST52 (Moment Beam)", "Steel", (0.20, 0.48, 0.74), 360.0, 520.0, 200000.0, 7850.0, reflectance="METAL", roughness=0.30, description="Moment Frame Steel Beam ST52")
        b.ensure_material("BM_SIMPLE_ST37", "Steel - ST37 (Secondary Beam)", "Steel", (0.48, 0.65, 0.78), 240.0, 370.0, 200000.0, 7850.0, reflectance="METAL", roughness=0.36, description="Pinned / Gravity Secondary Steel Beam")
        b.ensure_material("BM_SIMPLE_ST52", "Steel - ST52 (Secondary Beam)", "Steel", (0.40, 0.58, 0.73), 360.0, 520.0, 200000.0, 7850.0, reflectance="METAL", roughness=0.34, description="Pinned / Gravity Secondary Steel Beam ST52")
        b.ensure_material("BRACE_ST37", "Steel - ST37 (Brace)", "Steel", (0.86, 0.44, 0.16), 240.0, 370.0, 200000.0, 7850.0, reflectance="METAL", roughness=0.35, description="Seismic Bracing Member ST37")
        b.ensure_material("BRACE_ST52", "Steel - ST52 (Brace)", "Steel", (0.78, 0.36, 0.12), 360.0, 520.0, 200000.0, 7850.0, reflectance="METAL", roughness=0.33, description="Seismic Bracing Member ST52")
        b.ensure_material("CONN_RIGID_ST37", "Steel - Moment Conn Plate (ST37)", "Steel", (0.88, 0.66, 0.15), 240.0, 370.0, 200000.0, 7850.0, reflectance="METAL", roughness=0.25, description="Moment Connection Plate ST37")
        b.ensure_material("CONN_RIGID_ST52", "Steel - Moment Conn Plate (ST52)", "Steel", (0.82, 0.56, 0.10), 360.0, 520.0, 200000.0, 7850.0, reflectance="METAL", roughness=0.25, description="Moment Connection Plate ST52")
        b.ensure_material("CONN_SIMPLE_ST37", "Steel - Shear Conn (ST37)", "Steel", (0.16, 0.68, 0.52), 240.0, 370.0, 200000.0, 7850.0, reflectance="METAL", roughness=0.28, description="Simple Shear Connection Plate/Angle ST37")
        b.ensure_material("CONN_SIMPLE_ST52", "Steel - Shear Conn (ST52)", "Steel", (0.12, 0.56, 0.44), 360.0, 520.0, 200000.0, 7850.0, reflectance="METAL", roughness=0.28, description="Simple Shear Connection Plate/Angle ST52")
        b.ensure_material("PZ_STIFF", "Steel - Panel Zone Stiffener", "Steel", (0.82, 0.24, 0.28), 240.0, 370.0, 200000.0, 7850.0, reflectance="METAL", roughness=0.28, description="Column Continuity / Diaphragm / Doubler Plate")
        b.ensure_material("BOLT_109", "Fastener - High-Strength Bolt 10.9", "Fastener", (0.95, 0.84, 0.22), 900.0, 1000.0, 200000.0, 7850.0, reflectance="METAL", roughness=0.20, description="High-Strength Structural Bolt Grade 10.9")
        b.ensure_material("STAIR_STEEL", "Steel - Staircase Stringer", "Steel", (0.58, 0.42, 0.78), 240.0, 370.0, 200000.0, 7850.0, reflectance="METAL", roughness=0.30, description="Steel Staircase Stringer & Landing Beam")
        b.ensure_material("CONC_C25", "Concrete - C25", "Concrete", (0.74, 0.75, 0.77), 25.0, 3.0, 25000.0, 2400.0, reflectance="MATT", roughness=0.82, description="Structural Concrete C25")

        # ۲) تشخیص و مرتب‌سازی طبقات (IfcBuildingStorey) بر اساس تراز واقعی Z
        story_z_map: Dict[str, List[float]] = {}
        for bm in snap.beams.values():
            st = bm.story or "STORY1"
            story_z_map.setdefault(st, []).append(0.5 * (bm.coord_i[2] + bm.coord_j[2]) * 1000.0)
        for col in snap.columns.values():
            st = col.story or "STORY1"
            story_z_map.setdefault(st, []).append(max(col.coord_i[2], col.coord_j[2]) * 1000.0)
        if not story_z_map:
            story_z_map["STORY1"] = [0.0]

        story_elevs = sorted(
            [(st, round(sum(zs) / len(zs), 1)) for st, zs in story_z_map.items()],
            key=lambda kv: kv[1],
        )
        sel_story = (opts.story_filter or "ALL").strip()
        if sel_story and sel_story.upper() != "ALL":
            story_elevs = [x for x in story_elevs if x[0] == sel_story] or story_elevs[:1]

        storey_ids: Dict[str, int] = {}
        storey_pls: Dict[str, int] = {}
        storey_z: Dict[str, float] = {}
        storey_elems: Dict[str, List[int]] = {}
        for st_name, z_mm in story_elevs:
            pl_id = b.local_placement((0.0, 0.0, z_mm), rel_to=b.bldg_pl)
            sid = b.add(
                f"IFCBUILDINGSTOREY({_esc(_new_guid())},#{b.owner_hist},{_esc(st_name)},'Structural Story',$,#{pl_id},$,"
                f"{_esc(st_name)},.ELEMENT.,{_f(z_mm)})"
            )
            storey_ids[st_name] = sid
            storey_pls[st_name] = pl_id
            storey_z[st_name] = z_mm
            storey_elems[st_name] = []
        b.add(
            f"IFCRELAGGREGATES({_esc(_new_guid())},#{b.owner_hist},'BuildingToStoreys',$,#{b.bldg_id},"
            f"({','.join(f'#{storey_ids[s]}' for s, _ in story_elevs)}))"
        )
        stats.stories = len(story_elevs)

        # ۳) تولید شبکه آکس‌بندی (IfcGrid) از مختصات ستون‌ها
        if opts.include_grid and snap.columns:
            xs_mm = [c.coord_i[0] * 1000.0 for c in snap.columns.values()]
            ys_mm = [c.coord_i[1] * 1000.0 for c in snap.columns.values()]
            gx = _cluster_coords_mm(xs_mm, tol_mm=300.0)
            gy = _cluster_coords_mm(ys_mm, tol_mm=300.0)
            if gx and gy:
                x_min, x_max = min(gx) - 2500.0, max(gx) + 2500.0
                y_min, y_max = min(gy) - 2500.0, max(gy) + 2500.0
                u_axes, v_axes = [], []
                for idx, xv in enumerate(gx):
                    tag = chr(65 + idx) if idx < 26 else f"X{idx + 1}"
                    p1, p2 = b.pt2(xv, y_min), b.pt2(xv, y_max)
                    crv = b.add(f"IFCPOLYLINE((#{p1},#{p2}))")
                    u_axes.append(b.add(f"IFCGRIDAXIS({_esc(tag)},#{crv},.T.)"))
                for idx, yv in enumerate(gy):
                    tag = str(idx + 1)
                    p1, p2 = b.pt2(x_min, yv), b.pt2(x_max, yv)
                    crv = b.add(f"IFCPOLYLINE((#{p1},#{p2}))")
                    v_axes.append(b.add(f"IFCGRIDAXIS({_esc(tag)},#{crv},.T.)"))
                g_pl = b.local_placement((0.0, 0.0, 0.0), rel_to=b.bldg_pl)
                # نمایش خطوط آکس در FootPrint
                g_crvs = [b.add(f"IFCPOLYLINE((#{b.pt2(xv, y_min)},#{b.pt2(xv, y_max)}))") for xv in gx] + [
                    b.add(f"IFCPOLYLINE((#{b.pt2(x_min, yv)},#{b.pt2(x_max, yv)}))") for yv in gy
                ]
                g_rep = b.add(f"IFCSHAPEREPRESENTATION(#{b.subctx_foot},'FootPrint','GeometricCurveSet',({','.join(f'#{c}' for c in g_crvs)}))")
                g_shp = b.add(f"IFCPRODUCTDEFINITIONSHAPE($,$,(#{g_rep}))")
                grid_id = b.add(
                    f"IFCGRID({_esc(_new_guid())},#{b.owner_hist},'Structural Grid',$,$,#{g_pl},#{g_shp},"
                    f"({','.join(f'#{a}' for a in u_axes)}),({','.join(f'#{a}' for a in v_axes)}),$,.RECTANGULAR.)"
                )
                b.add(f"IFCRELCONTAINEDINSPATIALSTRUCTURE({_esc(_new_guid())},#{b.owner_hist},'GridInBuilding',$,(#{grid_id}),#{b.bldg_id})")
                stats.grid_axes = len(u_axes) + len(v_axes)

        # نگاشت اتصالات طراحی‌شده برای دسترسی O(1)
        rigid_by_beam: Dict[str, Any] = {}
        if typ_summary and getattr(typ_summary, "types", None):
            tmap = {g.type_id: g for g in typ_summary.types}
            for bnm, tid in (getattr(typ_summary, "beam_to_type_id", None) or {}).items():
                grp = tmap.get(tid)
                if grp and grp.design_result:
                    rigid_by_beam[bnm] = grp.design_result

        simple_by_end: Dict[Tuple[str, str], Any] = {}
        if simple_bolted_summary and getattr(simple_bolted_summary, "types", None):
            tmap_b = {g.type_id: g for g in simple_bolted_summary.types}
            for ekey, tid in (getattr(simple_bolted_summary, "end_to_type_id", None) or {}).items():
                if "@" in ekey and tid in tmap_b:
                    bnm, etag = ekey.rsplit("@", 1)
                    simple_by_end[(bnm, etag)] = tmap_b[tid]
        elif simple_summary and getattr(simple_summary, "types", None):
            tmap_w = {g.type_id: g for g in simple_summary.types}
            for ekey, tid in (getattr(simple_summary, "end_to_type_id", None) or {}).items():
                if "@" in ekey and tid in tmap_w:
                    bnm, etag = ekey.rsplit("@", 1)
                    simple_by_end[(bnm, etag)] = tmap_w[tid]

        # محافظ هوشمند مدل‌های عظیم: جلوگیری از تولید بیش از ۱۵۰ هزار پیچ تکراری در حالت کل ساختمان
        eff_bolts_rigid = bool(opts.include_bolts)
        eff_bolts_simple = bool(opts.include_bolts)
        if opts.include_bolts and sel_story.upper() == "ALL" and len(snap.beams) > 3000:
            eff_bolts_simple = False
            log.warning(
                f"مدل بسیار بزرگ ({len(snap.beams):,} تیر در حالت کل ساختمان): برای جلوگیری از هنگ در Revit/Tekla، "
                f"پیچ‌های تکراری تیرهای فرعی در حالت کل ساختمان حذف شدند (در حالت تک‌طبقه ۱۰۰٪ پیچ‌ها صادر می‌شوند)."
            )

        _report(12, f"صدور {len(snap.columns):,} ستون، {len(snap.beams):,} تیر و {len(snap.braces):,} مهاربند...", force_log=True)

        # ۴) صدور کل ستون‌ها (IfcColumn)
        if opts.include_frame:
            col_list = list(snap.columns.values())
            n_cols_tot = max(1, len(col_list))
            for idx_c, col in enumerate(col_list):
                if idx_c % 250 == 0:
                    _report(12 + int(16 * idx_c / n_cols_tot), f"در حال صدور ستون‌ها ({idx_c:,}/{n_cols_tot:,})...")
                    time.sleep(0.001)
                st = col.story or story_elevs[0][0]
                if st not in storey_ids:
                    continue
                z_st = storey_z[st]
                p1 = (col.coord_i[0] * 1000.0, col.coord_i[1] * 1000.0, col.coord_i[2] * 1000.0)
                p2 = (col.coord_j[0] * 1000.0, col.coord_j[1] * 1000.0, col.coord_j[2] * 1000.0)
                if p2[2] < p1[2]:
                    p1, p2 = p2, p1
                u, vx_def, _, L = _beam_frame_basis(p1, p2)
                if L < 50.0:
                    continue

                # زاویه چرخش محلی ستون دقیقاً منطبق با ETABS و panel_zone.py
                if abs(u[2]) > 0.985:
                    th = math.radians(col.local_angle_deg)
                    ref_x = (math.sin(th), -math.cos(th), 0.0)
                else:
                    ref_x = vx_def

                fy_mpa = (col.material.fy_mpa if col.material else 240.0)
                mat_nm = (col.material.name if col.material else (col.section.material_name if col.section else "ST37"))
                mkey = _pick_steel_mat_key("COL", col.section, mat_nm, fy_mpa)
                prof_id = b.profile_for_section(col.section, col.section_name or "BOX300x15")
                shape = b.make_extruded_shape(prof_id, L, b._mat_cache[mkey]["style_id"])
                pl = b.local_placement((p1[0], p1[1], p1[2] - z_st), u, ref_x, rel_to=storey_pls[st])
                cid = b.add(
                    f"IFCCOLUMN({_esc(_new_guid())},#{b.owner_hist},{_esc(f'{col.label} ({col.section_name})')},"
                    f"{_esc(col.section_name)},{_esc(col.section_name)},#{pl},#{shape},{_esc(col.name)},.COLUMN.)"
                )
                b.bind_material(mkey, cid)
                b.bind_pset(
                    "Pset_SteelConnPro_Column",
                    (("Section", col.section_name), ("Material", mat_nm), ("Story", st), ("LocalAngle_deg", round(col.local_angle_deg, 1))),
                    cid,
                )
                storey_elems[st].append(cid)
                stats.columns += 1

            _report(28, f"ستون‌ها کامل شد ({stats.columns:,}). شروع صدور تیرها و اتصالات...", force_log=True)
            # ۵) صدور کل تیرها (IfcBeam) + اتصالات صلب و مفصلی
            bm_list = list(snap.beams.values())
            n_bms_tot = max(1, len(bm_list))
            for idx_b, bm in enumerate(bm_list):
                if idx_b % 350 == 0:
                    _report(28 + int(46 * idx_b / n_bms_tot), f"صدور تیرها و اتصالات ({idx_b:,}/{n_bms_tot:,} | ورق={stats.plates:,})...")
                    time.sleep(0.001)
                st = bm.story or story_elevs[0][0]
                if st not in storey_ids:
                    continue
                if bm.section is None or not bm.section.is_valid_geometry:
                    continue
                z_st = storey_z[st]
                p1 = (bm.coord_i[0] * 1000.0, bm.coord_i[1] * 1000.0, bm.coord_i[2] * 1000.0)
                p2 = (bm.coord_j[0] * 1000.0, bm.coord_j[1] * 1000.0, bm.coord_j[2] * 1000.0)
                u, vx, _, L = _beam_frame_basis(p1, p2)
                if L < 100.0:
                    continue

                # کوتاه‌کردن دو سر تیر به اندازه نصف عرض ستون / بادخور برای عدم تداخل در Tekla و Revit
                off_i = min(L * 0.25, max(0.0, bm.offset_i * 1000.0))
                off_j = min(L * 0.25, max(0.0, bm.offset_j * 1000.0))
                L_net = max(50.0, L - off_i - off_j)
                p_start = (
                    p1[0] + u[0] * off_i,
                    p1[1] + u[1] * off_i,
                    p1[2] + u[2] * off_i - z_st,
                )

                is_pinned = (bm.pin_status or "Fixed") != "Fixed"
                role = "BEAM_SIMPLE" if is_pinned else "BEAM_RIGID"
                predef = "JOIST" if is_pinned else "BEAM"
                fy_mpa = (bm.material.fy_mpa if bm.material else 240.0)
                mat_nm = (bm.material.name if bm.material else (bm.section.material_name if bm.section else "ST37"))
                mkey = _pick_steel_mat_key(role, bm.section, mat_nm, fy_mpa)
                prof_id = b.profile_for_section(bm.section, bm.section_name or "IPE240")
                shape = b.make_extruded_shape(prof_id, L_net, b._mat_cache[mkey]["style_id"])
                pl = b.local_placement(p_start, u, vx, rel_to=storey_pls[st])
                bid = b.add(
                    f"IFCBEAM({_esc(_new_guid())},#{b.owner_hist},{_esc(f'{bm.label} ({bm.section_name})')},"
                    f"{_esc(bm.pin_status)},{_esc(bm.section_name)},#{pl},#{shape},{_esc(bm.name)},.{predef}.)"
                )
                b.bind_material(mkey, bid)
                rigid_res = rigid_by_beam.get(bm.name)
                conn_tag = getattr(rigid_res, "type_id", "") if rigid_res else (
                    getattr(simple_by_end.get((bm.name, "I")), "type_id", "") or "PINNED" if is_pinned else "FIXED"
                )
                b.bind_pset(
                    "Pset_SteelConnPro_Beam",
                    (("Section", bm.section_name), ("Material", mat_nm), ("Story", st), ("PinStatus", bm.pin_status), ("ConnTypeID", conn_tag)),
                    bid,
                )
                storey_elems[st].append(bid)
                stats.beams += 1

                # اتصالات صلب دو سر تیر
                if opts.include_rigid_connections and rigid_res is not None:
                    for e_idx in (0, 1):
                        storey_elems[st].extend(
                            _add_rigid_conn_3d(b, bm, rigid_res, e_idx, storey_pls[st], z_st, eff_bolts_rigid, stats)
                        )
                # اتصالات مفصلی دو سر تیر
                if opts.include_simple_connections:
                    for etag in ("I", "J"):
                        sgrp = simple_by_end.get((bm.name, etag))
                        if sgrp is not None:
                            storey_elems[st].extend(
                                _add_simple_conn_3d(b, bm, sgrp, etag, storey_pls[st], z_st, eff_bolts_simple, stats)
                            )

            _report(75, f"تیرها و اتصالات کامل شد ({stats.beams:,} تیر، {stats.plates:,} ورق). صدور مهاربندها...", force_log=True)
            # ۶) صدور کل مهاربندها (IfcMember — BRACE)
            for br in snap.braces.values():
                st = br.story or story_elevs[0][0]
                if st not in storey_ids:
                    continue
                z_st = storey_z[st]
                p1 = (br.coord_i[0] * 1000.0, br.coord_i[1] * 1000.0, br.coord_i[2] * 1000.0)
                p2 = (br.coord_j[0] * 1000.0, br.coord_j[1] * 1000.0, br.coord_j[2] * 1000.0)
                u, vx, _, L = _beam_frame_basis(p1, p2)
                if L < 100.0:
                    continue
                fy_mpa = (br.material.fy_mpa if br.material else 240.0)
                mat_nm = (br.material.name if br.material else (br.section.material_name if br.section else "ST37"))
                mkey = _pick_steel_mat_key("BRACE", br.section, mat_nm, fy_mpa)
                prof_id = b.profile_for_section(br.section, br.section_name or "BOX160x10")
                shape = b.make_extruded_shape(prof_id, L, b._mat_cache[mkey]["style_id"])
                pl = b.local_placement((p1[0], p1[1], p1[2] - z_st), u, vx, rel_to=storey_pls[st])
                mid = b.add(
                    f"IFCMEMBER({_esc(_new_guid())},#{b.owner_hist},{_esc(f'{br.label} ({br.section_name})')},"
                    f"'Seismic Brace',{_esc(br.section_name)},#{pl},#{shape},{_esc(br.name)},.BRACE.)"
                )
                b.bind_material(mkey, mid)
                b.bind_pset("Pset_SteelConnPro_Brace", (("Section", br.section_name), ("Material", mat_nm), ("Story", st)), mid)
                storey_elems[st].append(mid)
                stats.braces += 1

        _report(80, "صدور ورق‌های چشمه اتصال (Panel Zone) و راهپله...", force_log=True)
        # ۷) ورق‌های پیوستگی / دیافراگم چشمه اتصال (Panel Zone)
        if opts.include_panel_zone and pz_results:
            for pzr in pz_results:
                st = getattr(pzr, "story", "") or story_elevs[0][0]
                if st not in storey_ids:
                    continue
                storey_elems[st].extend(_add_panel_zone_3d(b, snap, pzr, storey_pls[st], storey_z[st], stats))

        # ۸) راهپله فولادی (در صورت طراحی در منوی ۹ و وجود مختصات باکس)
        if opts.include_staircase and stair_package is not None:
            ext = getattr(stair_package, "extraction", None)
            arch = getattr(stair_package, "architecture", None)
            str_res = getattr(stair_package, "stringer", None)
            if ext and arch and str_res and getattr(ext, "box_length_c2c_m", 0) > 1.0:
                bx0 = float(getattr(ext, "origin_x_m", 0.0) or 0.0) * 1000.0
                by0 = float(getattr(ext, "origin_y_m", 0.0) or 0.0) * 1000.0
                bl_mm = float(arch.box_length_clear_m) * 1000.0
                bw_mm = float(arch.box_width_clear_m) * 1000.0
                l1_mm = float(arch.landing_floor_len_m) * 1000.0
                l2_mm = float(arch.ramp_horiz_len_m) * 1000.0
                w_fl_mm = float(arch.flight_width_m) * 1000.0
                from design.staircase.models import STAIR_PROFILE_CATALOG
                sp = STAIR_PROFILE_CATALOG.get(str_res.profile_name, STAIR_PROFILE_CATALOG["IPE180"])
                st_prof = b.profile_i_shape(str_res.profile_name, sp["bf_mm"], sp["d_mm"], sp["tw_mm"], sp["tf_mm"], sp["r1_mm"])
                mat_st = b._mat_cache["STAIR_STEEL"]
                for st_name, z_mm in story_elevs:
                    h_mm = float(arch.story_height_m) * 1000.0
                    # دو شمشیری رمپ رفت + دو شمشیری رمپ برگشت + دال پاگرد میانی
                    for y_off, z0_f, z1_f in (
                        (120.0, 0.0, 0.5 * h_mm),
                        (w_fl_mm - 120.0, 0.0, 0.5 * h_mm),
                        (bw_mm - w_fl_mm + 120.0, 0.5 * h_mm, h_mm),
                        (bw_mm - 120.0, 0.5 * h_mm, h_mm),
                    ):
                        p_a = (bx0 + l1_mm, by0 + y_off, z0_f)
                        p_b = (bx0 + l1_mm + l2_mm, by0 + y_off, z1_f)
                        if z1_f > 0.6 * h_mm:
                            p_a, p_b = (bx0 + l1_mm + l2_mm, by0 + y_off, z0_f), (bx0 + l1_mm, by0 + y_off, z1_f)
                        u_s, vx_s, _, Ls = _beam_frame_basis(p_a, p_b)
                        if Ls > 200.0:
                            shp_s = b.make_extruded_shape(st_prof, Ls, mat_st["style_id"])
                            pl_s = b.local_placement(p_a, u_s, vx_s, rel_to=storey_pls[st_name])
                            sm_id = b.add(
                                f"IFCMEMBER({_esc(_new_guid())},#{b.owner_hist},{_esc(f'StairStringer_{st_name}')},"
                                f"{_esc(str_res.profile_name)},{_esc(str_res.profile_name)},#{pl_s},#{shp_s},'STAIR',.STRINGER.)"
                            )
                            b.bind_material("STAIR_STEEL", sm_id)
                            storey_elems[st_name].append(sm_id)
                            stats.stair_elements += 1
                    # دال پاگرد میانی بتنی
                    l_mid = max(900.0, float(arch.landing_mid_len_m) * 1000.0)
                    sl_id = b.make_box_element(
                        "IFCSLAB", "LANDING", f"StairMidLanding_{st_name}", f"ST_LAND_{st_name}", "CONC_C25",
                        (bx0 + bl_mm - 0.5 * l_mid, by0 + 0.5 * bw_mm, 0.5 * h_mm - 120.0),
                        (0.0, 0.0, 1.0), (1.0, 0.0, 0.0), l_mid, bw_mm, 120.0,
                        rel_placement=storey_pls[st_name],
                    )
                    storey_elems[st_name].append(sl_id)
                    stats.stair_elements += 1

        # ۹) اتصال اعضای هر طبقه به IfcBuildingStorey متناظر
        for st_name, _ in story_elevs:
            elems = storey_elems[st_name]
            if not elems:
                continue
            b.add(
                f"IFCRELCONTAINEDINSPATIALSTRUCTURE({_esc(_new_guid())},#{b.owner_hist},"
                f"{_esc('Elems_' + st_name)},$,({','.join(f'#{e}' for e in elems)}),#{storey_ids[st_name]})"
            )

        b.write_file(out_p, progress_cb=_report)
        _report(100, f"تکمیل شد! {out_p.name} ({out_p.stat().st_size/1024.0:.1f} KB)", force_log=True)
        stats.materials = len(b._mat_cache)
        stats.total_entities = b._id
        stats.file_size_kb = out_p.stat().st_size / 1024.0
        stats.elapsed_sec = time.perf_counter() - t0
        log.info(
            f"✔ مدل BIM استاندارد IFC4 ذخیره شد: {out_p.name} ({stats.file_size_kb:.1f} KB در {stats.elapsed_sec:.2f}s) | "
            f"ستون={stats.columns}, تیر={stats.beams}, مهاربند={stats.braces}, ورق={stats.plates}, پیچ={stats.bolts}"
        )
    return stats
