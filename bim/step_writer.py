# -*- coding: utf-8 -*-
"""
bim/step_writer.py
هسته سطح‌پایین تولید فایل استاندارد BIM به فرمت ISO-10303-21 (IFC4 — DesignTransferView_V1.0)
سازگار با Tekla Structures 2023+، Autodesk Revit، Navisworks، BIMvision و BlenderBIM — ۱۰۰٪ خالص پایتون.

قابلیت‌های کلیدی گام ۱:
  - سلسله‌مراتب استاندارد BIM: IfcProject -> IfcSite -> IfcBuilding -> IfcBuildingStorey + IfcGrid
  - پالت متریال‌های واقعی سازه‌ای (Pset_MaterialSteel / Concrete + رندر دوگانه Revit Material و Tekla StyledItem)
  - پروفیل‌های پارامتریک بومی: I، BOX، PIPE، U (UNP)، L (نبشی واقعی)، T (سپری واقعی)، دایره، شش‌ضلعی و چندضلعی دلخواه (CRS / ذوزنقه / گاست)
  - برش‌های Boolean واقعی (IfcOpeningElement + IfcRelVoidsElement) برای برش بال تیر فرعی (Cope) و برش کمانی RBS
  - پیچ‌های سه‌بعدی واقعی چندجزئی (گل شش‌گوش + ساق استوانه‌ای + واشر + مهره شش‌گوش) + گروه‌بندی IfcElementAssembly
  - نوشتن استریمی تکه‌ای با گزارش درصد پیشرفت زنده (ضد-هنگ برای مدل‌های ۳۵طبقه و بزرگ‌تر)
"""

from __future__ import annotations

import math
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from core.models import SectionGeometry


_IFC_B64 = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_$"


def new_guid() -> str:
    """تولید GlobalId استاندارد ۲۲کاراکتری IFC4 (ISO-10303-21 Compressed UUID)."""
    num = uuid.uuid4().int
    chars = []
    for _ in range(22):
        chars.append(_IFC_B64[num & 63])
        num >>= 6
    return "".join(reversed(chars))


def step_esc(text: Any) -> str:
    """کدگذاری استاندارد رشته STEP با پشتیبانی کامل از یونیکد و حروف فارسی."""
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


def step_f(v: float) -> str:
    """فرمت عدد اعشاری معتبر STEP (بدون NaN/Inf و همواره شامل نقطه اعشار)."""
    if not math.isfinite(v):
        v = 0.0
    if abs(v) < 1e-9:
        return "0."
    s = f"{v:.4f}".rstrip("0")
    return s if not s.endswith(".") else s


def _norm3(vx: float, vy: float, vz: float) -> Tuple[float, float, float]:
    n = math.sqrt(vx * vx + vy * vy + vz * vz)
    if n < 1e-12:
        return (0.0, 0.0, 1.0)
    return (vx / n, vy / n, vz / n)


class IFC4StepWriter:
    """موتور نگارش استاندارد ISO-10303-21 (IFC4) با کش هوشمند، برش Boolean و پیچ‌های سه‌بعدی واقعی."""

    def __init__(self, project_name: str, author: str = "SteelConnPro Engineer", organization: str = "SteelConnPro Engineering") -> None:
        self.project_name = project_name or "SteelConnPro_Project"
        self.author = author or "SteelConnPro Engineer"
        self.organization = organization or "SteelConnPro Engineering"
        self._lines: List[str] = []
        self._id = 0

        # کش‌ها برای سرعت بالا و کاهش حجم فایل IFC
        self._pt3_cache: Dict[Tuple[float, float, float], int] = {}
        self._pt2_cache: Dict[Tuple[float, float], int] = {}
        self._dir3_cache: Dict[Tuple[float, float, float], int] = {}
        self._profile_cache: Dict[Tuple[Any, ...], int] = {}
        self._bolt_shape_cache: Dict[Tuple[float, float, str], int] = {}
        self._mat_cache: Dict[str, Dict[str, Any]] = {}
        self._mat_elems: Dict[str, List[int]] = {}
        self._pset_cache: Dict[Tuple[Any, ...], int] = {}
        self._pset_elems: Dict[int, List[int]] = {}

        self._init_base_hierarchy()
        self.init_default_steel_palette()

    @property
    def entity_count(self) -> int:
        return self._id

    @property
    def material_count(self) -> int:
        return len(self._mat_cache)

    def add(self, entity: str) -> int:
        self._id += 1
        self._lines.append(f"#{self._id}={entity};")
        return self._id

    def pt3(self, x: float, y: float, z: float) -> int:
        k = (round(x, 2), round(y, 2), round(z, 2))
        if k not in self._pt3_cache:
            self._pt3_cache[k] = self.add(f"IFCCARTESIANPOINT(({step_f(k[0])},{step_f(k[1])},{step_f(k[2])}))")
        return self._pt3_cache[k]

    def pt2(self, x: float, y: float) -> int:
        k = (round(x, 2), round(y, 2))
        if k not in self._pt2_cache:
            self._pt2_cache[k] = self.add(f"IFCCARTESIANPOINT(({step_f(k[0])},{step_f(k[1])}))")
        return self._pt2_cache[k]

    def dir3(self, x: float, y: float, z: float) -> int:
        ux, uy, uz = _norm3(x, y, z)
        k = (round(ux, 6), round(uy, 6), round(uz, 6))
        if k not in self._dir3_cache:
            self._dir3_cache[k] = self.add(f"IFCDIRECTION(({step_f(k[0])},{step_f(k[1])},{step_f(k[2])}))")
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

    def _init_base_hierarchy(self) -> None:
        now_ts = int(time.time())
        person = self.add(f"IFCPERSON($,{step_esc(self.author)},$,$,$,$,$,$)")
        org = self.add(f"IFCORGANIZATION($,{step_esc(self.organization)},'Structural Steel Engineering',$,$)")
        p_org = self.add(f"IFCPERSONANDORGANIZATION(#{person},#{org},$)")
        app = self.add(f"IFCAPPLICATION(#{org},'2.1','SteelConnPro BIM IFC4 Engine','SteelConnPro')")
        self.owner_hist = self.add(f"IFCOWNERHISTORY(#{p_org},#{app},$,.ADDED.,$,$,$,{now_ts})")

        # واحدهای استاندارد SI (میلی‌متر برای دقت ساخت کارگاهی در Tekla و Revit)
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
            f"IFCPROJECT({step_esc(new_guid())},#{self.owner_hist},{step_esc(self.project_name)},"
            f"'SteelConnPro BIM Structural Steel Model',$,{step_esc(self.project_name)},'Design',(#{self.ctx_3d}),#{units})"
        )
        self.site_pl = self.local_placement((0.0, 0.0, 0.0))
        self.site_id = self.add(
            f"IFCSITE({step_esc(new_guid())},#{self.owner_hist},'Project Site',$,$,#{self.site_pl},$,'Site',.ELEMENT.,$,$,0.,$,$)"
        )
        self.bldg_pl = self.local_placement((0.0, 0.0, 0.0), rel_to=self.site_pl)
        self.bldg_id = self.add(
            f"IFCBUILDING({step_esc(new_guid())},#{self.owner_hist},{step_esc(self.project_name)},"
            f"'Steel Structure',$,#{self.bldg_pl},$,{step_esc(self.project_name)},.ELEMENT.,0.,0.,$)"
        )
        self.add(f"IFCRELAGGREGATES({step_esc(new_guid())},#{self.owner_hist},'ProjectToSite',$,#{self.project_id},(#{self.site_id}))")
        self.add(f"IFCRELAGGREGATES({step_esc(new_guid())},#{self.owner_hist},'SiteToBuilding',$,#{self.site_id},(#{self.bldg_id}))")

    # ------------------------------------------------------------------
    # طبقات و شبکه آکس‌بندی (IfcBuildingStorey & IfcGrid)
    # ------------------------------------------------------------------
    def create_storey(self, name: str, elev_mm: float) -> Tuple[int, int]:
        pl_id = self.local_placement((0.0, 0.0, elev_mm), rel_to=self.bldg_pl)
        sid = self.add(
            f"IFCBUILDINGSTOREY({step_esc(new_guid())},#{self.owner_hist},{step_esc(name)},'Structural Story',$,#{pl_id},$,"
            f"{step_esc(name)},.ELEMENT.,{step_f(elev_mm)})"
        )
        return sid, pl_id

    def link_storeys_to_building(self, storey_ids: Sequence[int]) -> None:
        if not storey_ids:
            return
        csv = ",".join(f"#{s}" for s in storey_ids)
        self.add(f"IFCRELAGGREGATES({step_esc(new_guid())},#{self.owner_hist},'BuildingToStoreys',$,#{self.bldg_id},({csv}))")

    def link_elements_to_storey(self, storey_id: int, storey_name: str, elem_ids: Sequence[int]) -> None:
        if not elem_ids:
            return
        csv = ",".join(f"#{e}" for e in elem_ids)
        self.add(
            f"IFCRELCONTAINEDINSPATIALSTRUCTURE({step_esc(new_guid())},#{self.owner_hist},"
            f"{step_esc('Elems_' + storey_name)},$,({csv}),#{storey_id})"
        )

    def add_grid(self, gx_mm: Sequence[float], gy_mm: Sequence[float], z_elev_mm: float = 0.0) -> int:
        if not gx_mm or not gy_mm:
            return 0
        x_min, x_max = min(gx_mm) - 2500.0, max(gx_mm) + 2500.0
        y_min, y_max = min(gy_mm) - 2500.0, max(gy_mm) + 2500.0
        u_axes, v_axes, g_crvs = [], [], []
        for idx, xv in enumerate(gx_mm):
            tag = chr(65 + idx) if idx < 26 else f"X{idx + 1}"
            p1, p2 = self.pt2(xv, y_min), self.pt2(xv, y_max)
            crv = self.add(f"IFCPOLYLINE((#{p1},#{p2}))")
            u_axes.append(self.add(f"IFCGRIDAXIS({step_esc(tag)},#{crv},.T.)"))
            g_crvs.append(self.add(f"IFCPOLYLINE((#{p1},#{p2}))"))
        for idx, yv in enumerate(gy_mm):
            tag = str(idx + 1)
            p1, p2 = self.pt2(x_min, yv), self.pt2(x_max, yv)
            crv = self.add(f"IFCPOLYLINE((#{p1},#{p2}))")
            v_axes.append(self.add(f"IFCGRIDAXIS({step_esc(tag)},#{crv},.T.)"))
            g_crvs.append(self.add(f"IFCPOLYLINE((#{p1},#{p2}))"))
        g_pl = self.local_placement((0.0, 0.0, float(z_elev_mm)), rel_to=self.bldg_pl)
        g_rep = self.add(
            f"IFCSHAPEREPRESENTATION(#{self.subctx_foot},'FootPrint','GeometricCurveSet',({','.join(f'#{c}' for c in g_crvs)}))"
        )
        g_shp = self.add(f"IFCPRODUCTDEFINITIONSHAPE($,$,(#{g_rep}))")
        grid_id = self.add(
            f"IFCGRID({step_esc(new_guid())},#{self.owner_hist},'Structural Grid',$,$,#{g_pl},#{g_shp},"
            f"({','.join(f'#{a}' for a in u_axes)}),({','.join(f'#{a}' for a in v_axes)}),$,.RECTANGULAR.)"
        )
        self.add(
            f"IFCRELCONTAINEDINSPATIALSTRUCTURE({step_esc(new_guid())},#{self.owner_hist},'GridInBuilding',$,(#{grid_id}),#{self.bldg_id})"
        )
        return len(u_axes) + len(v_axes)

    # ------------------------------------------------------------------
    # پالت متریال‌های واقعی سازه‌ای (Revit + Tekla Dual Styling)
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

        mat_id = self.add(f"IFCMATERIAL({step_esc(name)},{step_esc(description or name)},{step_esc(category)})")

        props: List[int] = [
            self.add(f"IFCPROPERTYSINGLEVALUE('MassDensity',$,IFCMASSDENSITYMEASURE({step_f(density_kg_m3)}),$)"),
            self.add(f"IFCPROPERTYSINGLEVALUE('YoungModulus',$,IFCMODULUSOFELASTICITYMEASURE({step_f(e_mpa)}),$)"),
        ]
        if category.lower() in ("steel", "fastener"):
            props.append(self.add(f"IFCPROPERTYSINGLEVALUE('YieldStress',$,IFCPRESSUREMEASURE({step_f(fy_mpa)}),$)"))
            props.append(self.add(f"IFCPROPERTYSINGLEVALUE('UltimateStress',$,IFCPRESSUREMEASURE({step_f(fu_mpa)}),$)"))
            props.append(self.add("IFCPROPERTYSINGLEVALUE('PoissonRatio',$,IFCPOSITIVERATIOMEASURE(0.3),$)"))
            pset_name = "Pset_MaterialSteel"
        else:
            props.append(self.add(f"IFCPROPERTYSINGLEVALUE('CompressiveStrength',$,IFCPRESSUREMEASURE({step_f(fy_mpa)}),$)"))
            props.append(self.add("IFCPROPERTYSINGLEVALUE('PoissonRatio',$,IFCPOSITIVERATIOMEASURE(0.2),$)"))
            pset_name = "Pset_MaterialConcrete"
        self.add(f"IFCMATERIALPROPERTIES({step_esc(pset_name)},$,({','.join(f'#{x}' for x in props)}),#{mat_id})")

        col_id = self.add(f"IFCCOLOURRGB({step_esc(name)},{step_f(rgb[0])},{step_f(rgb[1])},{step_f(rgb[2])})")
        spec_col = self.add(
            f"IFCCOLOURRGB($,{step_f(min(1.0, rgb[0]*0.55+0.45))},{step_f(min(1.0, rgb[1]*0.55+0.45))},{step_f(min(1.0, rgb[2]*0.55+0.45))})"
        )
        rend_id = self.add(
            f"IFCSURFACESTYLERENDERING(#{col_id},{step_f(transparency)},IFCNORMALISEDRATIOMEASURE(0.88),$,$,$,#{spec_col},"
            f"IFCSPECULARROUGHNESS({step_f(roughness)}),.{reflectance}.)"
        )
        style_id = self.add(f"IFCSURFACESTYLE({step_esc(name)},.BOTH.,(#{rend_id}))")

        si_mat = self.add(f"IFCSTYLEDITEM($,(#{style_id}),$)")
        sr_mat = self.add(f"IFCSTYLEDREPRESENTATION(#{self.ctx_3d},'Style','Material',(#{si_mat}))")
        self.add(f"IFCMATERIALDEFINITIONREPRESENTATION($,$,(#{sr_mat}),#{mat_id})")

        rec = {"mat_id": mat_id, "style_id": style_id, "name": name}
        self._mat_cache[key] = rec
        self._mat_elems[key] = []
        return rec

    def init_default_steel_palette(self) -> None:
        """پالت کامل متریال‌های استاندارد کارگاهی (تفکیک رنگ حرفه‌ای مشابه Tekla Steel Roles)."""
        self.ensure_material("COL_ST52", "Steel - ST52 (Columns)", "Steel", (0.15, 0.31, 0.54), 360.0, 520.0, 200000.0, 7850.0, reflectance="METAL", roughness=0.28, description="Structural Steel ST52 (S355) Columns")
        self.ensure_material("COL_ST37", "Steel - ST37 (Columns)", "Steel", (0.22, 0.43, 0.68), 240.0, 370.0, 200000.0, 7850.0, reflectance="METAL", roughness=0.30, description="Structural Steel ST37 (S235) Columns")
        self.ensure_material("COL_CFT", "Composite - CFT Column", "Steel", (0.14, 0.45, 0.54), 360.0, 520.0, 200000.0, 7850.0, reflectance="METAL", roughness=0.28, description="Concrete-Filled Steel Tube Column")
        self.ensure_material("BM_RIGID_ST37", "Steel - ST37 (Moment Beam)", "Steel", (0.24, 0.55, 0.80), 240.0, 370.0, 200000.0, 7850.0, reflectance="METAL", roughness=0.30, description="Moment Frame Steel Beam ST37")
        self.ensure_material("BM_RIGID_ST52", "Steel - ST52 (Moment Beam)", "Steel", (0.18, 0.47, 0.74), 360.0, 520.0, 200000.0, 7850.0, reflectance="METAL", roughness=0.28, description="Moment Frame Steel Beam ST52")
        self.ensure_material("BM_SIMPLE_ST37", "Steel - ST37 (Secondary Beam)", "Steel", (0.48, 0.66, 0.79), 240.0, 370.0, 200000.0, 7850.0, reflectance="METAL", roughness=0.36, description="Pinned / Gravity Secondary Beam ST37")
        self.ensure_material("BM_SIMPLE_ST52", "Steel - ST52 (Secondary Beam)", "Steel", (0.39, 0.58, 0.73), 360.0, 520.0, 200000.0, 7850.0, reflectance="METAL", roughness=0.34, description="Pinned / Gravity Secondary Beam ST52")
        self.ensure_material("BRACE_ST37", "Steel - ST37 (Seismic Brace)", "Steel", (0.86, 0.44, 0.16), 240.0, 370.0, 200000.0, 7850.0, reflectance="METAL", roughness=0.34, description="Seismic Bracing Member ST37")
        self.ensure_material("BRACE_ST52", "Steel - ST52 (Seismic Brace)", "Steel", (0.78, 0.35, 0.11), 360.0, 520.0, 200000.0, 7850.0, reflectance="METAL", roughness=0.32, description="Seismic Bracing Member ST52")
        self.ensure_material("GUSSET_ST37", "Steel - Brace Gusset Plate (ST37)", "Steel", (0.92, 0.55, 0.18), 240.0, 370.0, 200000.0, 7850.0, reflectance="METAL", roughness=0.26, description="Bracing Gusset Plate ST37")
        self.ensure_material("GUSSET_ST52", "Steel - Brace Gusset Plate (ST52)", "Steel", (0.85, 0.46, 0.12), 360.0, 520.0, 200000.0, 7850.0, reflectance="METAL", roughness=0.26, description="Bracing Gusset Plate ST52")
        self.ensure_material("FLY_BRACE", "Steel - Beam Fly-Brace (ST37)", "Steel", (0.16, 0.72, 0.76), 240.0, 370.0, 200000.0, 7850.0, reflectance="METAL", roughness=0.30, description="Lateral Beam Flange Brace (Fly-Brace)")
        self.ensure_material("CONN_RIGID_ST37", "Steel - Moment Conn Plate (ST37)", "Steel", (0.90, 0.68, 0.14), 240.0, 370.0, 200000.0, 7850.0, reflectance="METAL", roughness=0.24, description="Moment Connection Plate ST37")
        self.ensure_material("CONN_RIGID_ST52", "Steel - Moment Conn Plate (ST52)", "Steel", (0.83, 0.56, 0.09), 360.0, 520.0, 200000.0, 7850.0, reflectance="METAL", roughness=0.24, description="Moment Connection Plate ST52")
        self.ensure_material("CONN_SIMPLE_ST37", "Steel - Shear Conn (ST37)", "Steel", (0.14, 0.68, 0.50), 240.0, 370.0, 200000.0, 7850.0, reflectance="METAL", roughness=0.28, description="Simple Shear Connection Plate/Angle/Tee ST37")
        self.ensure_material("CONN_SIMPLE_ST52", "Steel - Shear Conn (ST52)", "Steel", (0.10, 0.55, 0.42), 360.0, 520.0, 200000.0, 7850.0, reflectance="METAL", roughness=0.28, description="Simple Shear Connection Plate/Angle/Tee ST52")
        self.ensure_material("PZ_STIFF", "Steel - Panel Zone / Continuity Plate", "Steel", (0.84, 0.22, 0.26), 240.0, 370.0, 200000.0, 7850.0, reflectance="METAL", roughness=0.26, description="Column Continuity / Diaphragm / Doubler Plate")
        self.ensure_material("WEB_STIFF", "Steel - Beam Web Stiffener", "Steel", (0.76, 0.30, 0.48), 240.0, 370.0, 200000.0, 7850.0, reflectance="METAL", roughness=0.28, description="Transverse Beam Web Stiffener")
        self.ensure_material("BOLT_109", "Fastener - High-Strength Bolt 10.9", "Fastener", (0.96, 0.85, 0.22), 900.0, 1000.0, 200000.0, 7850.0, reflectance="METAL", roughness=0.18, description="High-Strength Structural Bolt Grade 10.9")
        self.ensure_material("BOLT_88", "Fastener - Structural Bolt 8.8", "Fastener", (0.82, 0.84, 0.88), 640.0, 800.0, 200000.0, 7850.0, reflectance="METAL", roughness=0.22, description="Structural Bolt Grade 8.8")
        self.ensure_material("STAIR_STEEL", "Steel - Staircase Stringer", "Steel", (0.56, 0.40, 0.78), 240.0, 370.0, 200000.0, 7850.0, reflectance="METAL", roughness=0.30, description="Steel Staircase Stringer & Landing Beam")
        self.ensure_material("STAIR_RAIL", "Steel - Stair Handrail", "Steel", (0.88, 0.88, 0.90), 240.0, 370.0, 200000.0, 7850.0, reflectance="METAL", roughness=0.22, description="Staircase Steel Handrail")
        self.ensure_material("CONC_C25", "Concrete - C25", "Concrete", (0.74, 0.75, 0.77), 25.0, 3.0, 25000.0, 2400.0, reflectance="MATT", roughness=0.82, description="Structural Concrete C25")
        self.ensure_material("WELD_BEAD", "Weld - Structural Fillet/CJP (E7018)", "Steel", (0.95, 0.34, 0.08), 490.0, 550.0, 200000.0, 7850.0, reflectance="METAL", roughness=0.22, description="Structural Fillet / CJP Weld Bead")
        self.ensure_material("CLASH_MARKER", "Clash - Protected Zone / Geometry Marker", "Steel", (0.96, 0.12, 0.24), 240.0, 370.0, 200000.0, 7850.0, transparency=0.55, reflectance="MATT", roughness=0.50, description="BIM Clash & Protected Zone Highlight Marker")
        
    def style_id(self, mat_key: str) -> int:
        return self._mat_cache[mat_key]["style_id"]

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
                    val_s = f"IFCREAL({step_f(float(v))})"
                else:
                    val_s = f"IFCLABEL({step_esc(v)})"
                p_ids.append(self.add(f"IFCPROPERTYSINGLEVALUE({step_esc(k)},$,{val_s},$)"))
            pid = self.add(
                f"IFCPROPERTYSET({step_esc(new_guid())},#{self.owner_hist},{step_esc(pset_name)},$,({','.join(f'#{x}' for x in p_ids)}))"
            )
            self._pset_cache[key] = pid
            self._pset_elems[pid] = []
        self._pset_elems[pid].append(elem_id)

    # ------------------------------------------------------------------
    # کتابخانه پروفیل‌های پارامتریک و چندضلعی IFC4
    # ------------------------------------------------------------------
    def profile_rect(self, name: str, x_mm: float, y_mm: float) -> int:
        x_mm = max(2.0, round(x_mm, 2))
        y_mm = max(2.0, round(y_mm, 2))
        k = ("RECT", name, x_mm, y_mm)
        if k not in self._profile_cache:
            self._profile_cache[k] = self.add(f"IFCRECTANGLEPROFILEDEF(.AREA.,{step_esc(name)},$,{step_f(x_mm)},{step_f(y_mm)})")
        return self._profile_cache[k]

    def profile_circle(self, name: str, radius_mm: float) -> int:
        radius_mm = max(2.0, round(radius_mm, 2))
        k = ("CIRC", name, radius_mm)
        if k not in self._profile_cache:
            self._profile_cache[k] = self.add(f"IFCCIRCLEPROFILEDEF(.AREA.,{step_esc(name)},$,{step_f(radius_mm)})")
        return self._profile_cache[k]

    def profile_hexagon(self, name: str, flat_to_flat_mm: float) -> int:
        """پروفیل شش‌ضلعی منتظم برای گل پیچ و مهره واقعی سه‌بعدی."""
        af = max(10.0, round(flat_to_flat_mm, 2))
        k = ("HEX", af)
        if k in self._profile_cache:
            return self._profile_cache[k]
        r_corner = af / math.sqrt(3.0)
        pts = [(r_corner * math.cos(math.radians(60.0 * i)), r_corner * math.sin(math.radians(60.0 * i))) for i in range(6)]
        prof_id = self.profile_polygon(name, pts)
        self._profile_cache[k] = prof_id
        return prof_id

    def profile_polygon(self, name: str, pts_2d: Sequence[Tuple[float, float]]) -> int:
        """پروفیل چندضلعی بسته دلخواه (برای ورق ذوزنقه‌ای، لچکی، گاست، CRS و شش‌ضلعی)."""
        norm_pts = [(round(float(x), 2), round(float(y), 2)) for x, y in pts_2d]
        if len(norm_pts) < 3:
            return self.profile_rect(name, 50.0, 50.0)
        if norm_pts[0] != norm_pts[-1]:
            norm_pts.append(norm_pts[0])
        k = ("POLY", tuple(norm_pts))
        if k not in self._profile_cache:
            p_ids = [self.pt2(px, py) for (px, py) in norm_pts]
            pl = self.add(f"IFCPOLYLINE(({','.join(f'#{i}' for i in p_ids)}))")
            self._profile_cache[k] = self.add(f"IFCARBITRARYCLOSEDPROFILEDEF(.AREA.,{step_esc(name)},#{pl})")
        return self._profile_cache[k]

    def profile_i_shape(self, name: str, bf_mm: float, d_mm: float, tw_mm: float, tf_mm: float, r_mm: float = 0.0) -> int:
        bf_mm = max(30.0, round(bf_mm, 2))
        d_mm = max(50.0, round(d_mm, 2))
        tw_mm = max(3.0, min(bf_mm * 0.45, round(tw_mm, 2)))
        tf_mm = max(4.0, min(d_mm * 0.35, round(tf_mm, 2)))
        r_mm = max(0.0, min(r_mm, (bf_mm - tw_mm) * 0.4, (d_mm - 2 * tf_mm) * 0.4))
        r_s = step_f(r_mm) if r_mm > 0.5 else "$"
        k = ("I", name, bf_mm, d_mm, tw_mm, tf_mm, r_s)
        if k not in self._profile_cache:
            self._profile_cache[k] = self.add(
                f"IFCISHAPEPROFILEDEF(.AREA.,{step_esc(name)},$,{step_f(bf_mm)},{step_f(d_mm)},{step_f(tw_mm)},{step_f(tf_mm)},{r_s},$,$)"
            )
        return self._profile_cache[k]

    def profile_box(self, name: str, bf_mm: float, d_mm: float, tw_mm: float) -> int:
        bf_mm = max(40.0, round(bf_mm, 2))
        d_mm = max(40.0, round(d_mm, 2))
        tw_mm = max(3.0, min(min(bf_mm, d_mm) * 0.42, round(tw_mm, 2)))
        k = ("BOX", name, bf_mm, d_mm, tw_mm)
        if k not in self._profile_cache:
            self._profile_cache[k] = self.add(
                f"IFCRECTANGLEHOLLOWPROFILEDEF(.AREA.,{step_esc(name)},$,{step_f(bf_mm)},{step_f(d_mm)},{step_f(tw_mm)},$,$)"
            )
        return self._profile_cache[k]

    def profile_pipe(self, name: str, d_out_mm: float, tw_mm: float) -> int:
        r_out = max(15.0, round(d_out_mm * 0.5, 2))
        tw_mm = max(2.5, min(r_out * 0.75, round(tw_mm, 2)))
        k = ("PIPE", name, r_out, tw_mm)
        if k not in self._profile_cache:
            self._profile_cache[k] = self.add(
                f"IFCCIRCLEHOLLOWPROFILEDEF(.AREA.,{step_esc(name)},$,{step_f(r_out)},{step_f(tw_mm)})"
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
                f"IFCUSHAPEPROFILEDEF(.AREA.,{step_esc(name)},$,{step_f(d_mm)},{step_f(bf_mm)},{step_f(tw_mm)},{step_f(tf_mm)},$,$,$)"
            )
        return self._profile_cache[k]

    def profile_l_polygon(self, name: str, leg_x_mm: float, leg_y_mm: float, t_mm: float) -> int:
        """
        مقطع L واقعی با گوشه خارجی دقیقاً در (0, 0)، ساق X در [0..leg_x]×[0..t] و ساق Y در [0..t]×[0..leg_y].
        (بسیار دقیق‌تر و بدون ابهام محور در Tekla و Revit نسبت به مرکز هندسی IfcLShapeProfileDef!)
        """
        lx = max(30.0, round(leg_x_mm, 1))
        ly = max(30.0, round(leg_y_mm, 1))
        t = max(4.0, min(min(lx, ly) * 0.45, round(t_mm, 1)))
        pts = [(0.0, 0.0), (lx, 0.0), (lx, t), (t, t), (t, ly), (0.0, ly)]
        return self.profile_polygon(name, pts)

    def profile_t_polygon(self, name: str, flange_w_mm: float, depth_mm: float, web_t_mm: float, flange_t_mm: float) -> int:
        """
        مقطع T واقعی (سپری ½IPE یا ساخته‌شده):
          - بال در x ∈ [-flange_w/2 .. +flange_w/2], y ∈ [0 .. flange_t] (پشت بال دقیقاً در y=0 روی وجه تکیه‌گاه!)
          - جان در x ∈ [-web_t/2 .. +web_t/2], y ∈ [flange_t .. depth]
        """
        fw = max(40.0, round(flange_w_mm, 1))
        dp = max(40.0, round(depth_mm, 1))
        wt = max(4.0, min(fw * 0.45, round(web_t_mm, 1)))
        ft = max(5.0, min(dp * 0.45, round(flange_t_mm, 1)))
        hfw = 0.5 * fw
        hwt = 0.5 * wt
        pts = [(-hfw, 0.0), (hfw, 0.0), (hfw, ft), (hwt, ft), (hwt, dp), (-hwt, dp), (-hwt, ft), (-hfw, ft)]
        return self.profile_polygon(name, pts)

    def profile_cruciform(self, name: str, d_mm: float, bf_mm: float, tw_mm: float, tf_mm: float) -> int:
        d_mm = max(120.0, round(d_mm, 1))
        bf_mm = max(80.0, min(d_mm * 0.85, round(bf_mm, 1)))
        tw_mm = max(6.0, min(bf_mm * 0.3, round(tw_mm, 1)))
        tf_mm = max(8.0, min(d_mm * 0.2, round(tf_mm, 1)))
        hd, hb, htw = 0.5 * d_mm, 0.5 * bf_mm, 0.5 * tw_mm
        pts_2d = [
            (-hb, hd), (-hb, hd - tf_mm), (-htw, hd - tf_mm), (-htw, htw),
            (-hd + tf_mm, htw), (-hd + tf_mm, hb), (-hd, hb), (-hd, -hb),
            (-hd + tf_mm, -hb), (-hd + tf_mm, -htw), (-htw, -htw), (-htw, -hd + tf_mm),
            (-hb, -hd + tf_mm), (-hb, -hd), (hb, -hd), (hb, -hd + tf_mm),
            (htw, -hd + tf_mm), (htw, -htw), (hd - tf_mm, -htw), (hd - tf_mm, -hb),
            (hd, -hb), (hd, hb), (hd - tf_mm, hb), (hd - tf_mm, htw),
            (htw, htw), (htw, hd - tf_mm), (hb, hd - tf_mm), (hb, hd),
        ]
        return self.profile_polygon(name, pts_2d)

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
            return self.profile_l_polygon(nm, bf_mm, d_mm, max(tw_mm, tf_mm))
        if fam == "RECT" or (tf_mm <= 4.1 and tw_mm <= 3.1 and nu.startswith(("C", "B", "CONC"))):
            return self.profile_rect(nm, bf_mm, d_mm)
        return self.profile_i_shape(nm, bf_mm, d_mm, tw_mm, tf_mm, r_mm)

    # ------------------------------------------------------------------
    # هندسه SweptSolid + برش‌های Boolean واقعی (Cope / RBS)
    # ------------------------------------------------------------------
    def make_extruded_shape(self, profile_id: int, depth_mm: float, style_id: int, pos_ax: Optional[int] = None) -> int:
        depth_mm = max(1.0, float(depth_mm))
        ax_id = pos_ax if pos_ax is not None else self.origin_ax
        solid = self.add(f"IFCEXTRUDEDAREASOLID(#{profile_id},#{ax_id},#{self.dir_z},{step_f(depth_mm)})")
        self.add(f"IFCSTYLEDITEM(#{solid},(#{style_id}),$)")
        rep = self.add(f"IFCSHAPEREPRESENTATION(#{self.subctx_body},'Body','SweptSolid',(#{solid}))")
        return self.add(f"IFCPRODUCTDEFINITIONSHAPE($,$,(#{rep}))")

    def add_void_opening(
        self,
        host_elem_id: int,
        host_pl_id: int,
        name: str,
        profile_id: int,
        depth_mm: float,
        local_origin: Tuple[float, float, float],
        local_axis_z: Tuple[float, float, float] = (0.0, 0.0, 1.0),
        local_ref_x: Tuple[float, float, float] = (1.0, 0.0, 0.0),
    ) -> int:
        """ایجاد حفره/برش Boolean استاندارد IFC4 (IfcOpeningElement + IfcRelVoidsElement) روی یک عضو سازه‌ای."""
        solid = self.add(f"IFCEXTRUDEDAREASOLID(#{profile_id},#{self.origin_ax},#{self.dir_z},{step_f(max(1.0, depth_mm))})")
        rep = self.add(f"IFCSHAPEREPRESENTATION(#{self.subctx_body},'Body','SweptSolid',(#{solid}))")
        shp = self.add(f"IFCPRODUCTDEFINITIONSHAPE($,$,(#{rep}))")
        op_pl = self.local_placement(local_origin, local_axis_z, local_ref_x, rel_to=host_pl_id)
        op_id = self.add(
            f"IFCOPENINGELEMENT({step_esc(new_guid())},#{self.owner_hist},{step_esc(name)},$,'Cutout',#{op_pl},#{shp},$,.OPENING.)"
        )
        self.add(f"IFCRELVOIDSELEMENT({step_esc(new_guid())},#{self.owner_hist},{step_esc('Void_' + name)},$,#{host_elem_id},#{op_id})")
        return op_id

    def add_beam_cope_cut(
        self,
        beam_id: int,
        beam_pl_id: int,
        is_start_end: bool,
        beam_len_mm: float,
        d_mm: float,
        bf_mm: float,
        cope_len_mm: float,
        cope_depth_mm: float,
        is_top: bool = True,
    ) -> int:
        """
        برش واقعی بال و جان تیر فرعی (Cope Cutout) در مختصات محلی خود تیر:
          - Z محلی = طول تیر [0 .. beam_len_mm]
          - X محلی = عرض بال [-bf/2 .. +bf/2]
          - Y محلی = ارتفاع تیر [-d/2 .. +d/2] (بالا = +d/2)
        """
        c_l = max(20.0, min(beam_len_mm * 0.35, float(cope_len_mm)))
        c_d = max(12.0, min(d_mm * 0.42, float(cope_depth_mm)))
        cut_w = bf_mm + 40.0
        cut_h = c_d + 16.0
        prof = self.profile_rect(f"COPE_{int(round(cut_w))}x{int(round(cut_h))}", cut_w, cut_h)
        y_center = (0.5 * d_mm - 0.5 * c_d + 8.0) if is_top else (-0.5 * d_mm + 0.5 * c_d - 8.0)
        z_start = -10.0 if is_start_end else (beam_len_mm - c_l)
        tag = f"Cope_{'Top' if is_top else 'Bot'}_{'I' if is_start_end else 'J'}"
        return self.add_void_opening(
            beam_id, beam_pl_id, tag, prof, c_l + 10.0,
            local_origin=(0.0, y_center, z_start),
            local_axis_z=(0.0, 0.0, 1.0),
            local_ref_x=(1.0, 0.0, 0.0),
        )
    def add_member_miter_cut(
        self,
        member_id: int,
        member_pl_id: int,
        is_start_end: bool,
        member_len_mm: float,
        z_kink_mm: float,
        d_mm: float,
        bf_mm: float,
        slope_dz_dy: float,
    ) -> int:
        """
        برش فارسی واقعی (Boolean Miter Cut) در صفحه (Z, Y) محلی عضو (مثلاً شکستگی Z شمشیری راهپله):
          - خط نیم‌ساز: z_bis(y) = z_kink_mm + slope_dz_dy * y
          - اکستروژن حفره در امتداد X محلی از -(bf/2+25) تا +(bf/2+25) تا کل بال و جان بریده شود.
        """
        H = 0.5 * d_mm + 28.0
        z_bot = z_kink_mm + slope_dz_dy * (-H)
        z_top = z_kink_mm + slope_dz_dy * (+H)
        if is_start_end:
            z_far = min(z_bot, z_top) - 60.0
            pts = [(z_far, -H), (z_bot, -H), (z_top, +H), (z_far, +H)]
        else:
            z_far = max(z_bot, z_top, member_len_mm) + 60.0
            pts = [(z_bot, -H), (z_far, -H), (z_far, +H), (z_top, +H)]
        prof = self.profile_polygon(f"MITER_{int(round(d_mm))}_{int(round(abs(slope_dz_dy)*1000))}", pts)
        cut_w = bf_mm + 50.0
        return self.add_void_opening(
            member_id, member_pl_id, f"Miter_{'I' if is_start_end else 'J'}",
            prof, cut_w,
            local_origin=(0.5 * cut_w, 0.0, 0.0),
            local_axis_z=(-1.0, 0.0, 0.0),
            local_ref_x=(0.0, 0.0, 1.0),
        )
        
        
        
    def add_beam_rbs_cuts(
        self,
        beam_id: int,
        beam_pl_id: int,
        is_start_end: bool,
        beam_len_mm: float,
        d_mm: float,
        bf_mm: float,
        a_mm: float,
        b_mm: float,
        c_mm: float,
        r_mm: float,
    ) -> List[int]:
        """
        برش کمانی واقعی RBS (Dogbone) از هر دو سمت بال بالا و پایین تیر در مختصات محلی تیر!
        با اکستروژن پروفیل کمانی ۱۲ضلعی در امتداد Y محلی (عبور کامل از هر دو بال بالا و پایین).
        """
        if c_mm < 5.0 or b_mm < 40.0:
            return []
        z_mid = (a_mm + 0.5 * b_mm) if is_start_end else (beam_len_mm - a_mm - 0.5 * b_mm)
        if z_mid < 20.0 or z_mid > beam_len_mm - 20.0:
            return []
        R = max(r_mm, (b_mm ** 2) / (8.0 * c_mm) + 0.5 * c_mm)
        # در صفحه محلی برش (X_cut = Z_beam, Y_cut = X_beam, اکستروژن along Y_beam از -d/2-20 تا +d/2+20)
        n_seg = 10
        created: List[int] = []
        for side_lbl, sgn in (("L", 1.0), ("R", -1.0)):
            # حاشیه بیرون بال = sgn * (bf/2 + 25), عمق قوس داخل بال = sgn * (bf/2 - c)
            x_out = sgn * (0.5 * bf_mm + 25.0)
            pts: List[Tuple[float, float]] = [(-0.5 * b_mm, x_out)]
            for k in range(n_seg + 1):
                dz = -0.5 * b_mm + (b_mm * k / n_seg)
                rad_term = max(0.0, R * R - dz * dz)
                cut_in = c_mm - (R - math.sqrt(rad_term))
                x_arc = sgn * (0.5 * bf_mm - max(0.0, cut_in))
                pts.append((dz, x_arc))
            pts.append((0.5 * b_mm, x_out))
            prof = self.profile_polygon(f"RBS_ARC_{int(b_mm)}x{int(c_mm)}_{side_lbl}", pts)
            # نگاشت محورها: axis_z_cut = (0, 1, 0) [بالای تیر], ref_x_cut = (0, 0, 1) [طول تیر]
            # => local_Y_cut = axis_z × ref_x = (0,1,0) × (0,0,1) = (1, 0, 0) [عرض بال X_beam!]
            created.append(
                self.add_void_opening(
                    beam_id, beam_pl_id, f"RBS_{'I' if is_start_end else 'J'}_{side_lbl}",
                    prof, d_mm + 40.0,
                    local_origin=(0.0, -0.5 * d_mm - 20.0, z_mid),
                    local_axis_z=(0.0, 1.0, 0.0),
                    local_ref_x=(0.0, 0.0, 1.0),
                )
            )
        return created

    # ------------------------------------------------------------------
    # سازنده‌های سطح بالا: ورق، ورق چندضلعی، نبشی، سپری، پیچ سه‌بعدی واقعی و اسمبلی
    # ------------------------------------------------------------------
    def create_plate_box(
        self,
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
        ifc_class: str = "IFCPLATE",
        predefined_type: str = "SHEET",
    ) -> int:
        prof = self.profile_rect(f"PL{int(round(size_x_mm))}x{int(round(size_y_mm))}", size_x_mm, size_y_mm)
        shape = self.make_extruded_shape(prof, extrude_z_mm, self.style_id(mat_key))
        pl = self.local_placement(origin_mm, axis_z, ref_x, rel_to=rel_placement)
        eid = self.add(
            f"{ifc_class}({step_esc(new_guid())},#{self.owner_hist},{step_esc(name)},$,{step_esc(name)},"
            f"#{pl},#{shape},{step_esc(tag)},.{predefined_type}.)"
        )
        self.bind_material(mat_key, eid)
        if pset_kv:
            self.bind_pset(pset_name, pset_kv, eid)
        return eid

    def create_plate_polygon(
        self,
        name: str,
        tag: str,
        mat_key: str,
        pts_2d: Sequence[Tuple[float, float]],
        thickness_mm: float,
        origin_mm: Tuple[float, float, float],
        axis_z: Tuple[float, float, float],
        ref_x: Tuple[float, float, float],
        pset_kv: Optional[Tuple[Tuple[str, Any], ...]] = None,
        pset_name: str = "Pset_SteelConnPro_Plate",
        rel_placement: Optional[int] = None,
    ) -> int:
        """ساخت ورق چندضلعی دلخواه (ورق ذوزنقه‌ای WFP، لچکی نشیمن سخت‌شده، ورق گاست مهاربند، ورق گوشه Z پله)."""
        prof = self.profile_polygon(name, pts_2d)
        shape = self.make_extruded_shape(prof, thickness_mm, self.style_id(mat_key))
        pl = self.local_placement(origin_mm, axis_z, ref_x, rel_to=rel_placement)
        eid = self.add(
            f"IFCPLATE({step_esc(new_guid())},#{self.owner_hist},{step_esc(name)},$,{step_esc(name)},"
            f"#{pl},#{shape},{step_esc(tag)},.SHEET.)"
        )
        self.bind_material(mat_key, eid)
        if pset_kv:
            self.bind_pset(pset_name, pset_kv, eid)
        return eid

    def create_angle_member(
        self,
        name: str,
        tag: str,
        mat_key: str,
        leg_x_mm: float,
        leg_y_mm: float,
        t_mm: float,
        length_mm: float,
        origin_mm: Tuple[float, float, float],
        axis_z: Tuple[float, float, float],
        ref_x: Tuple[float, float, float],
        pset_kv: Optional[Tuple[Tuple[str, Any], ...]] = None,
        rel_placement: Optional[int] = None,
    ) -> int:
        """ساخت نبشی واقعی L-شکل (گوشه خارجی در مبدأ محلی، اکستروژن در راستای axis_z به طول length_mm)."""
        prof = self.profile_l_polygon(f"L{int(round(leg_x_mm))}x{int(round(leg_y_mm))}x{int(round(t_mm))}", leg_x_mm, leg_y_mm, t_mm)
        shape = self.make_extruded_shape(prof, length_mm, self.style_id(mat_key))
        pl = self.local_placement(origin_mm, axis_z, ref_x, rel_to=rel_placement)
        eid = self.add(
            f"IFCMEMBER({step_esc(new_guid())},#{self.owner_hist},{step_esc(name)},$,{step_esc(name)},"
            f"#{pl},#{shape},{step_esc(tag)},.MEMBER.)"
        )
        self.bind_material(mat_key, eid)
        if pset_kv:
            self.bind_pset("Pset_SteelConnPro_Connection", pset_kv, eid)
        return eid

    def create_tee_member(
        self,
        name: str,
        tag: str,
        mat_key: str,
        flange_w_mm: float,
        depth_mm: float,
        web_t_mm: float,
        flange_t_mm: float,
        length_mm: float,
        origin_mm: Tuple[float, float, float],
        axis_z: Tuple[float, float, float],
        ref_x: Tuple[float, float, float],
        pset_kv: Optional[Tuple[Tuple[str, Any], ...]] = None,
        rel_placement: Optional[int] = None,
    ) -> int:
        """ساخت سپری واقعی T-شکل (پشت بال در y=0، جان در جهت +y، اکستروژن به طول length_mm در جهت axis_z)."""
        prof = self.profile_t_polygon(
            f"T{int(round(depth_mm))}x{int(round(flange_w_mm))}", flange_w_mm, depth_mm, web_t_mm, flange_t_mm
        )
        shape = self.make_extruded_shape(prof, length_mm, self.style_id(mat_key))
        pl = self.local_placement(origin_mm, axis_z, ref_x, rel_to=rel_placement)
        eid = self.add(
            f"IFCMEMBER({step_esc(new_guid())},#{self.owner_hist},{step_esc(name)},$,{step_esc(name)},"
            f"#{pl},#{shape},{step_esc(tag)},.MEMBER.)"
        )
        self.bind_material(mat_key, eid)
        if pset_kv:
            self.bind_pset("Pset_SteelConnPro_Connection", pset_kv, eid)
        return eid

    def _get_realistic_bolt_shape(self, diam_mm: float, grip_mm: float, mat_key: str) -> int:
        """ساخت و کش هندسه چندجزئی پیچ واقعی: گل شش‌گوش + ساق + واشر + مهره شش‌گوش (مرکز طول grip در Z=0)."""
        d = max(10.0, round(diam_mm, 1))
        g = max(8.0, round(grip_mm, 1))
        k = (d, g, mat_key)
        if k in self._bolt_shape_cache:
            return self._bolt_shape_cache[k]

        st_id = self.style_id(mat_key)
        af = round(1.55 * d, 1)      # آچارخور شش‌گوش (مثلاً M20 -> 31mm, M24 -> 37mm)
        h_head = round(0.65 * d, 1)  # ارتفاع گل پیچ
        h_nut = round(0.82 * d, 1)   # ارتفاع مهره
        t_wash = max(3.0, round(0.16 * d, 1))
        r_wash = round(0.95 * d, 1)
        tip_ext = round(0.28 * d, 1)

        p_hex = self.profile_hexagon(f"HEX_M{int(d)}", af)
        p_shk = self.profile_circle(f"SHK_M{int(d)}", 0.5 * d)
        p_wsh = self.profile_circle(f"WSH_M{int(d)}", r_wash)

        hg = 0.5 * g
        solids = [
            # ۱) گل پیچ شش‌گوش در سمت -Z
            self.add(f"IFCEXTRUDEDAREASOLID(#{p_hex},#{self.axis3d((0.0, 0.0, -hg - h_head))},#{self.dir_z},{step_f(h_head)})"),
            # ۲) ساق پیچ عبوری از کل ضخامت + رزوه بیرون‌زده
            self.add(f"IFCEXTRUDEDAREASOLID(#{p_shk},#{self.axis3d((0.0, 0.0, -hg))},#{self.dir_z},{step_f(g + t_wash + h_nut + tip_ext)})"),
            # ۳) واشر زیر مهره
            self.add(f"IFCEXTRUDEDAREASOLID(#{p_wsh},#{self.axis3d((0.0, 0.0, hg))},#{self.dir_z},{step_f(t_wash)})"),
            # ۴) مهره شش‌گوش در سمت +Z
            self.add(f"IFCEXTRUDEDAREASOLID(#{p_hex},#{self.axis3d((0.0, 0.0, hg + t_wash))},#{self.dir_z},{step_f(h_nut)})"),
        ]
        for s_id in solids:
            self.add(f"IFCSTYLEDITEM(#{s_id},(#{st_id}),$)")
        rep = self.add(f"IFCSHAPEREPRESENTATION(#{self.subctx_body},'Body','SweptSolid',({','.join(f'#{s}' for s in solids)}))")
        shp = self.add(f"IFCPRODUCTDEFINITIONSHAPE($,$,(#{rep}))")
        self._bolt_shape_cache[k] = shp
        return shp

    def create_realistic_bolt(
        self,
        name: str,
        tag: str,
        mat_key: str,
        center_mm: Tuple[float, float, float],
        axis_z: Tuple[float, float, float],
        ref_x: Tuple[float, float, float],
        diam_mm: float,
        grip_mm: float,
        rel_placement: Optional[int] = None,
    ) -> int:
        """ایجاد پیچ سه‌بعدی واقعی (گل شش‌گوش + ساق + واشر + مهره) با مرکز دقیق grip در center_mm."""
        shape = self._get_realistic_bolt_shape(diam_mm, grip_mm, mat_key)
        pl = self.local_placement(center_mm, axis_z, ref_x, rel_to=rel_placement)
        tot_len = grip_mm + 1.85 * diam_mm
        eid = self.add(
            f"IFCMECHANICALFASTENER({step_esc(new_guid())},#{self.owner_hist},{step_esc(name)},$,{step_esc(name)},"
            f"#{pl},#{shape},{step_esc(tag)},{step_f(diam_mm)},{step_f(tot_len)},.BOLT.)"
        )
        self.bind_material(mat_key, eid)
        return eid

    def create_fillet_weld_bead(
        self,
        name: str,
        tag: str,
        aw_mm: float,
        length_mm: float,
        origin_mm: Tuple[float, float, float],
        axis_z: Tuple[float, float, float],
        leg1_x: Tuple[float, float, float],
        leg2_y: Optional[Tuple[float, float, float]] = None,
        weld_type: str = "FILLET",
        electrode: str = "E7018",
        rel_placement: Optional[int] = None,
    ) -> int:
        """منشور مثلثی دقیق ۴۵ درجه جوش گوشه (aw×aw) در گوشه آزاد بیرونی بین دو سطح فولادی (صفر Z-Fighting)."""
        aw = max(4.0, round(float(aw_mm), 1))
        L = max(15.0, float(length_mm))
        eps = 0.25
        sgn_y = 1.0
        if leg2_y is not None:
            uz = _norm3(*axis_z)
            ux = _norm3(*leg1_x)
            yn = (uz[1] * ux[2] - uz[2] * ux[1], uz[2] * ux[0] - uz[0] * ux[2], uz[0] * ux[1] - uz[1] * ux[0])
            if (yn[0] * leg2_y[0] + yn[1] * leg2_y[1] + yn[2] * leg2_y[2]) < 0.0:
                sgn_y = -1.0
        pts = [(eps, sgn_y * eps), (aw + eps, sgn_y * eps), (eps, sgn_y * (aw + eps))]
        prof = self.profile_polygon(f"FILLET_W{int(round(aw))}_{1 if sgn_y > 0 else 0}", pts)
        shape = self.make_extruded_shape(prof, L, self.style_id("WELD_BEAD"))
        pl = self.local_placement(origin_mm, axis_z, leg1_x, rel_to=rel_placement)
        eid = self.add(
            f"IFCFASTENER({step_esc(new_guid())},#{self.owner_hist},{step_esc(name)},$,{step_esc(weld_type)},"
            f"#{pl},#{shape},{step_esc(tag)},.WELD.)"
        )
        self.bind_material("WELD_BEAD", eid)
        self.bind_pset("Pset_SteelConnPro_Weld", (("WeldType", weld_type), ("Leg_aw_mm", aw), ("Length_mm", round(L, 1)), ("Electrode", electrode)), eid)
        return eid

    def create_cjp_weld_strip(
        self,
        name: str,
        tag: str,
        thickness_mm: float,
        length_mm: float,
        origin_mm: Tuple[float, float, float],
        axis_z: Tuple[float, float, float],
        ref_x: Tuple[float, float, float],
        electrode: str = "E7018",
        rel_placement: Optional[int] = None,
    ) -> int:
        """مقطع واقعی جوش شیاری تک‌پخ ۴۵ درجه CJP با گرده جوش ۲.۲mm (بدون تداخل سطحی با ورق بال)."""
        t = max(6.0, round(float(thickness_mm), 1))
        L = max(25.0, float(length_mm))
        w_root = 4.0
        w_top = round(min(18.0, w_root + 0.65 * t), 1)
        pts = [
            (0.25, -1.0),
            (w_root, -1.0),
            (w_top, t + 0.3),
            (0.5 * w_top, t + 2.4),
            (0.25, t + 2.0),
        ]
        prof = self.profile_polygon(f"CJP_BEVEL_T{int(round(t))}", pts)
        shape = self.make_extruded_shape(prof, L, self.style_id("WELD_BEAD"))
        pl = self.local_placement(origin_mm, axis_z, ref_x, rel_to=rel_placement)
        eid = self.add(
            f"IFCFASTENER({step_esc(new_guid())},#{self.owner_hist},{step_esc(name)},$,'CJP',"
            f"#{pl},#{shape},{step_esc(tag)},.WELD.)"
        )
        self.bind_material("WELD_BEAD", eid)
        self.bind_pset("Pset_SteelConnPro_Weld", (("WeldType", "CJP"), ("Thickness_mm", t), ("Length_mm", round(L, 1)), ("Electrode", electrode)), eid)
        return eid
    
    
    def create_assembly(
        self,
        name: str,
        tag: str,
        storey_pl: int,
        child_ids: Sequence[int],
        pset_kv: Optional[Tuple[Tuple[str, Any], ...]] = None,
    ) -> int:
        """گروه‌بندی منطقی قطعات یک اتصال (ورق‌ها + نبشی‌ها + پیچ‌ها) در قالب IfcElementAssembly."""
        pl = self.local_placement((0.0, 0.0, 0.0), rel_to=storey_pl)
        aid = self.add(
            f"IFCELEMENTASSEMBLY({step_esc(new_guid())},#{self.owner_hist},{step_esc(name)},$,{step_esc(name)},"
            f"#{pl},$,{step_esc(tag)},.SHOP.,.USERDEFINED.)"
        )
        if child_ids:
            self.add(
                f"IFCRELAGGREGATES({step_esc(new_guid())},#{self.owner_hist},{step_esc('Asm_' + tag)},$,#{aid},"
                f"({','.join(f'#{c}' for c in child_ids)}))"
            )
        asm_kv = (("AssemblyMark", tag),) + tuple(pset_kv) if pset_kv else (("AssemblyMark", tag),)
        self.bind_pset("Pset_SteelConnPro_Assembly", asm_kv, aid)
        return aid

    # ------------------------------------------------------------------
    # ثبت نهایی روابط و نوشتن استریمی تکه‌ای روی دیسک (ضد-هنگ)
    # ------------------------------------------------------------------
    def finalize_relations(self) -> None:
        for mkey, elems in self._mat_elems.items():
            if not elems:
                continue
            mat_id = self._mat_cache[mkey]["mat_id"]
            for i in range(0, len(elems), 500):
                chunk = ",".join(f"#{e}" for e in elems[i : i + 500])
                self.add(
                    f"IFCRELASSOCIATESMATERIAL({step_esc(new_guid())},#{self.owner_hist},"
                    f"{step_esc('MatRel_' + mkey)},$,({chunk}),#{mat_id})"
                )

        for pid, elems in self._pset_elems.items():
            if not elems:
                continue
            for i in range(0, len(elems), 500):
                chunk = ",".join(f"#{e}" for e in elems[i : i + 500])
                self.add(
                    f"IFCRELDEFINESBYPROPERTIES({step_esc(new_guid())},#{self.owner_hist},$,$,({chunk}),#{pid})"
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
            f"FILE_NAME({step_esc(out_path.name)},{step_esc(ts)},({step_esc(self.author)}),({step_esc(self.organization)}),'SteelConnPro BIM IFC4 Engine v2.1','SteelConnPro v2.1','');",
            "FILE_SCHEMA(('IFC4'));",
            "ENDSEC;",
            "DATA;",
        ]
        ftr = ["ENDSEC;", "END-ISO-10303-21;"]
        out_path.parent.mkdir(parents=True, exist_ok=True)
        total_lines = max(1, len(self._lines))
        chunk_sz = 20000
        with open(out_path, "w", encoding="utf-8", newline="\n", buffering=1024 * 1024) as f:
            f.write("\n".join(hdr) + "\n")
            for idx in range(0, len(self._lines), chunk_sz):
                f.write("\n".join(self._lines[idx : idx + chunk_sz]) + "\n")
                if progress_cb:
                    frac = min(1.0, (idx + chunk_sz) / total_lines)
                    progress_cb(
                        88 + int(frac * 11),
                        f"نوشتن فایل IFC4 روی دیسک ({min(total_lines, idx + chunk_sz):,}/{total_lines:,} موجودیت)...",
                    )
                time.sleep(0.001)
            f.write("\n".join(ftr) + "\n")
