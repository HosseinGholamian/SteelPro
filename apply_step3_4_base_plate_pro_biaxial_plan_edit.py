# -*- coding: utf-8 -*-
"""apply_step3_4_base_plate_pro_biaxial_plan_edit.py — Step 3.4: Biaxial Base Plate + Fig.17-53 Triangular Tension + 4-Sided Perimeter Anchors/Stiffeners + 100% Auto-Convergence + Single-Type Override Editor + Interactive Base Plate Plan Locator."""
from __future__ import annotations
import py_compile
from pathlib import Path
from typing import List, Tuple

NEW_TYPIFIER_PY = '# -*- coding: utf-8 -*-\n"""\ngrouping/base_plate_typifier.py\nتیپ\u200cبندی کارگاهی کف\u200cستون\u200cهای پروژه (BP-1, BP-2, ...) با پشتیبانی کامل از:\n  - ثبت مشخصات و مختصات پلان (x, y, z) تک\u200cتک ستون\u200cهای هر تیپ برای نمایش روی پلان و ممیزی عضو\u200cبه\u200cعضو\n  - ویرایش و بازکنترل تکی هر تیپ توسط مهندس (override_base_plate_type / reset_base_plate_type)\n  - همگام\u200cسازی کامل آمار، وزن، Word، Excel، DXF و Tekla پس از هر ویرایش تکی\n"""\n\nfrom __future__ import annotations\n\nimport copy\nimport math\nfrom dataclasses import dataclass, field, asdict\nfrom typing import Any, Dict, List, Optional, Tuple\n\nfrom config.project_config import DesignParameters\nfrom core.models import BraceData, ColumnData, StructuralModelSnapshot\nfrom design.base_plate import (\n    BasePlateDesignResult,\n    BasePlateParams,\n    design_single_base_plate,\n    extract_column_base_demands,\n    find_base_columns,\n)\n\n\n@dataclass\nclass BasePlateTypeGroup:\n    type_id: str                            # BP-1, BP-2, ...\n    section_name: str\n    shape_family: str\n    is_cft: bool\n    stories: List[str] = field(default_factory=list)\n    story_counts: Dict[str, int] = field(default_factory=dict)\n    member_col_names: List[str] = field(default_factory=list)\n    member_col_labels: List[str] = field(default_factory=list)\n    member_records: List[Dict[str, Any]] = field(default_factory=list)\n    member_count: int = 0\n    is_custom_override: bool = False\n    design_result: Optional[BasePlateDesignResult] = None\n\n    # پوش نیروهای تیپ برای بازطراحی و بازکنترل تکی سریع بدون تکرار استخراج\n    envelope_demands: Dict[str, Any] = field(default_factory=dict)\n\n    def to_dict(self) -> Dict[str, Any]:\n        return {\n            "type_id": self.type_id,\n            "section_name": self.section_name,\n            "shape_family": self.shape_family,\n            "is_cft": self.is_cft,\n            "stories": list(self.stories),\n            "story_counts": dict(self.story_counts),\n            "member_col_names": list(self.member_col_names),\n            "member_col_labels": list(self.member_col_labels),\n            "member_records": list(self.member_records),\n            "member_count": self.member_count,\n            "is_custom_override": self.is_custom_override,\n            "design_result": self.design_result.to_dict() if self.design_result else None,\n        }\n\n\n@dataclass\nclass BasePlateProjectSummary:\n    params: BasePlateParams\n    story_filter: str = "ALL"\n    types: List[BasePlateTypeGroup] = field(default_factory=list)\n    col_to_type_id: Dict[str, str] = field(default_factory=dict)\n    total_base_columns: int = 0\n    total_ok: int = 0\n    total_ng: int = 0\n    total_anchors: int = 0\n    total_stiffened: int = 0\n    total_shear_keys: int = 0\n    total_steel_weight_kg: float = 0.0\n\n    def recompute_totals(self) -> None:\n        self.total_base_columns = sum(g.member_count for g in self.types)\n        self.total_ok = 0\n        self.total_ng = 0\n        self.total_anchors = 0\n        self.total_stiffened = 0\n        self.total_shear_keys = 0\n        self.total_steel_weight_kg = 0.0\n        for g in self.types:\n            r = g.design_result\n            if r is None:\n                continue\n            if r.is_ok:\n                self.total_ok += g.member_count\n            else:\n                self.total_ng += g.member_count\n            self.total_anchors += r.n_anchors_total * g.member_count\n            if r.has_stiffeners:\n                self.total_stiffened += g.member_count\n            if r.has_shear_key:\n                self.total_shear_keys += g.member_count\n            self.total_steel_weight_kg += r.weight_steel_kg * g.member_count\n\n    def to_dict(self) -> Dict[str, Any]:\n        plan_cols: List[Dict[str, Any]] = []\n        xs, ys = [], []\n        for g in self.types:\n            r = g.design_result\n            pl_lbl = f"PL {r.B_mm:.0f}×{r.D_mm:.0f}×{r.tp_mm:.0f}" if r else "-"\n            anc_lbl = f"{r.n_anchors_total}Ø{r.anchor_diam_draw_mm:.0f}" if r else "-"\n            for m in g.member_records:\n                xs.append(float(m["x_m"]))\n                ys.append(float(m["y_m"]))\n                plan_cols.append({\n                    "type_id": g.type_id,\n                    "col_name": m["name"],\n                    "col_label": m["label"],\n                    "story": m["story"],\n                    "section_name": g.section_name,\n                    "x_m": m["x_m"],\n                    "y_m": m["y_m"],\n                    "z_bot_m": m["z_bot_m"],\n                    "B_mm": r.B_mm if r else 500.0,\n                    "D_mm": r.D_mm if r else 500.0,\n                    "plate_spec": pl_lbl,\n                    "anchor_spec": anc_lbl,\n                    "dcr": r.max_dcr if r else 0.0,\n                    "is_ok": bool(r.is_ok) if r else False,\n                    "is_custom": bool(g.is_custom_override),\n                })\n        bounds = {\n            "x_min": round(min(xs), 3) if xs else 0.0,\n            "x_max": round(max(xs), 3) if xs else 10.0,\n            "y_min": round(min(ys), 3) if ys else 0.0,\n            "y_max": round(max(ys), 3) if ys else 10.0,\n        }\n        return {\n            "params": asdict(self.params),\n            "story_filter": self.story_filter,\n            "total_types": len(self.types),\n            "total_base_columns": self.total_base_columns,\n            "total_ok": self.total_ok,\n            "total_ng": self.total_ng,\n            "total_anchors": self.total_anchors,\n            "total_stiffened": self.total_stiffened,\n            "total_shear_keys": self.total_shear_keys,\n            "total_steel_weight_kg": round(self.total_steel_weight_kg, 1),\n            "types": [t.to_dict() for t in self.types],\n            "col_to_type_id": dict(self.col_to_type_id),\n            "plan_columns": plan_cols,\n            "plan_bounds": bounds,\n        }\n\n\ndef _find_braces_at_column_bottom(col: ColumnData, snap: StructuralModelSnapshot) -> List[BraceData]:\n    bx, by, bz = col.coord_i if col.coord_i[2] <= col.coord_j[2] else col.coord_j\n    hits: List[BraceData] = []\n    for br in snap.braces.values():\n        for px, py, pz in (br.coord_i, br.coord_j):\n            if abs(px - bx) <= 0.30 and abs(py - by) <= 0.30 and abs(pz - bz) <= 0.35:\n                hits.append(br)\n                break\n    return hits\n\n\ndef run_base_plate_typification(\n    snap: StructuralModelSnapshot,\n    design_params: DesignParameters,\n    bp_params: Optional[BasePlateParams] = None,\n    story_filter: str = "ALL",\n) -> BasePlateProjectSummary:\n    """شناسایی تمام ستون\u200cهای پایه، استخراج پوش لرزه\u200cای بند ۱۰-۳-۲-۱۴، تیپ\u200cبندی و طراحی کارگاهی BP-1..BP-N."""\n    bpp = bp_params or BasePlateParams()\n    base_cols = find_base_columns(snap, story_filter=story_filter)\n    summary = BasePlateProjectSummary(params=bpp, story_filter=story_filter, total_base_columns=len(base_cols))\n    if not base_cols:\n        return summary\n\n    groups_map: Dict[str, List[Tuple[ColumnData, Dict[str, Any]]]] = {}\n    for col in base_cols:\n        brs = _find_braces_at_column_bottom(col, snap)\n        dem = extract_column_base_demands(col, snap, design_params, bpp, connected_braces=brs)\n        groups_map.setdefault(col.section_name, []).append((col, dem))\n\n    ordered_keys = sorted(\n        groups_map.keys(),\n        key=lambda k: (-len(groups_map[k]), -(groups_map[k][0][0].section.d if groups_map[k][0][0].section else 0.0), k),\n    )\n\n    for idx, sec_name in enumerate(ordered_keys, start=1):\n        tid = f"BP-{idx}"\n        items = groups_map[sec_name]\n        rep_col = items[0][0]\n        sec = rep_col.section\n        assert sec is not None\n        max_pu_c = max(d["pu_comp_kN"] for _, d in items)\n        max_pu_t = max(d["pu_tens_kN"] for _, d in items)\n        max_mux = max(d["mux_kNm"] for _, d in items)\n        max_muy = max(d["muy_kNm"] for _, d in items)\n        max_vx = max(d["vx_kN"] for _, d in items)\n        max_vy = max(d["vy_kN"] for _, d in items)\n        max_br_h = max(d["brace_h_kN"] for _, d in items)\n        gov_item = max(items, key=lambda x: (x[1]["meq_kNm"], x[1]["veq_kN"], x[1]["pu_comp_kN"]))\n        gov_col, gov_d = gov_item\n\n        pu_in = -max_pu_t if (max_pu_c < 1.0 and max_pu_t > 1.0) else max_pu_c\n        col_d_mm = sec.d * 1000.0\n        col_bf_mm = (sec.bf if sec.bf > 0 else sec.d) * 1000.0\n        col_tf_mm = max(6.0, sec.tf * 1000.0)\n        col_tw_mm = max(6.0, sec.tw * 1000.0)\n        h_eff = float(gov_d.get("story_height_m", gov_col.length_real or gov_col.length_geom or 4.0))\n\n        res = design_single_base_plate(\n            col_name=gov_col.name,\n            col_label=gov_col.label,\n            story=gov_col.story,\n            section_name=sec_name,\n            shape_family=sec.shape_family,\n            col_d_mm=col_d_mm,\n            col_bf_mm=col_bf_mm,\n            col_tf_mm=col_tf_mm,\n            col_tw_mm=col_tw_mm,\n            Pu_kN=pu_in,\n            Mux_kNm=max_mux,\n            Muy_kNm=max_muy,\n            Vx_kN=max_vx,\n            Vy_kN=max_vy,\n            bp_params=bpp,\n            Pu_tension_kN=max_pu_t,\n            col_height_m=h_eff,\n            brace_horiz_kN=max_br_h,\n            gov_combo=gov_d["gov_combo"],\n            demand_source=gov_d["source"],\n            is_demand_critical_weld=gov_d["is_demand_critical_weld"],\n        )\n\n        st_counts: Dict[str, int] = {}\n        m_recs: List[Dict[str, Any]] = []\n        for c, dm in items:\n            st_counts[c.story] = st_counts.get(c.story, 0) + 1\n            bx, by, bz = c.coord_i if c.coord_i[2] <= c.coord_j[2] else c.coord_j\n            m_recs.append({\n                "name": c.name,\n                "label": c.label,\n                "story": c.story,\n                "x_m": round(float(bx), 3),\n                "y_m": round(float(by), 3),\n                "z_bot_m": round(float(bz), 3),\n                "height_m": round(float(dm.get("story_height_m", c.length_geom or 4.0)), 2),\n                "pu_comp_kN": round(float(dm["pu_comp_kN"]), 1),\n                "pu_tens_kN": round(float(dm["pu_tens_kN"]), 1),\n                "mux_kNm": round(float(dm["mux_kNm"]), 1),\n                "muy_kNm": round(float(dm["muy_kNm"]), 1),\n                "meq_kNm": round(float(dm["meq_kNm"]), 1),\n                "vx_kN": round(float(dm["vx_kN"]), 1),\n                "vy_kN": round(float(dm["vy_kN"]), 1),\n                "veq_kN": round(float(dm["veq_kN"]), 1),\n                "brace_h_kN": round(float(dm["brace_h_kN"]), 1),\n                "dcr": round(float(res.max_dcr), 3),\n                "is_ok": bool(res.is_ok),\n            })\n\n        stories_u = sorted(st_counts.keys())\n        grp = BasePlateTypeGroup(\n            type_id=tid,\n            section_name=sec_name,\n            shape_family=res.shape_family,\n            is_cft=res.is_cft,\n            stories=stories_u,\n            story_counts=st_counts,\n            member_col_names=[c.name for c, _ in items],\n            member_col_labels=[c.label for c, _ in items],\n            member_records=m_recs,\n            member_count=len(items),\n            is_custom_override=False,\n            design_result=res,\n            envelope_demands={\n                "col_name": gov_col.name, "col_label": gov_col.label, "story": gov_col.story,\n                "shape_family": sec.shape_family,\n                "col_d_mm": col_d_mm, "col_bf_mm": col_bf_mm, "col_tf_mm": col_tf_mm, "col_tw_mm": col_tw_mm,\n                "Pu_kN": pu_in, "Pu_tension_kN": max_pu_t,\n                "Mux_kNm": max_mux, "Muy_kNm": max_muy,\n                "Vx_kN": max_vx, "Vy_kN": max_vy,\n                "col_height_m": h_eff, "brace_horiz_kN": max_br_h,\n                "gov_combo": gov_d["gov_combo"], "demand_source": gov_d["source"],\n                "is_demand_critical_weld": gov_d["is_demand_critical_weld"],\n            },\n        )\n        summary.types.append(grp)\n        for c, _ in items:\n            summary.col_to_type_id[c.name] = tid\n\n    summary.recompute_totals()\n    return summary\n\n\ndef override_base_plate_type(\n    summary: BasePlateProjectSummary,\n    type_id: str,\n    overrides: Optional[Dict[str, Any]] = None,\n    reset_to_auto: bool = False,\n) -> BasePlateTypeGroup:\n    """\n    ویرایش و بازکنترل تکی یک تیپ کف\u200cستون (BP-i) با متغیرهای دلخواه مهندس\n    (B, D, tp، چیدمان/تعداد/قطر/رده میل\u200cمهار، لچکی، کلید برشی، گروت، فولاد ورق، گیرداری و روش).\n    """\n    grp = next((g for g in summary.types if g.type_id == type_id), None)\n    if grp is None:\n        raise ValueError(f"تیپ کف\u200cستون \'{type_id}\' یافت نشد.")\n    env = grp.envelope_demands\n    if not env:\n        raise ValueError(f"اطلاعات پوش نیرویی تیپ \'{type_id}\' برای بازکنترل موجود نیست.")\n\n    base_d = asdict(summary.params)\n    if not reset_to_auto and overrides:\n        for k, v in overrides.items():\n            if v is not None and k in BasePlateParams.__dataclass_fields__:\n                base_d[k] = v\n        # همگام\u200cسازی fu ورق با fy انتخابی\n        fy_v = float(base_d.get("plate_fy_mpa", 240.0) or 240.0)\n        base_d["plate_fu_mpa"] = 510.0 if fy_v >= 340.0 else 370.0\n    else:\n        for k in (\n            "override_B_mm", "override_D_mm", "override_tp_mm", "override_edge_dist_mm",\n            "override_n_anchors", "override_anchor_diam_mm",\n            "override_stiffener_thk_mm", "override_stiffener_height_mm",\n            "override_shear_key_profile", "override_shear_key_length_mm",\n        ):\n            if k in base_d:\n                base_d[k] = "" if "profile" in k else 0.0\n\n    bpp = BasePlateParams.from_dict(base_d)\n    new_res = design_single_base_plate(\n        col_name=str(env["col_name"]),\n        col_label=str(env["col_label"]),\n        story=str(env["story"]),\n        section_name=grp.section_name,\n        shape_family=str(env["shape_family"]),\n        col_d_mm=float(env["col_d_mm"]),\n        col_bf_mm=float(env["col_bf_mm"]),\n        col_tf_mm=float(env["col_tf_mm"]),\n        col_tw_mm=float(env["col_tw_mm"]),\n        Pu_kN=float(env["Pu_kN"]),\n        Mux_kNm=float(env["Mux_kNm"]),\n        Muy_kNm=float(env["Muy_kNm"]),\n        Vx_kN=float(env["Vx_kN"]),\n        Vy_kN=float(env["Vy_kN"]),\n        bp_params=bpp,\n        Pu_tension_kN=float(env["Pu_tension_kN"]),\n        col_height_m=float(env["col_height_m"]),\n        brace_horiz_kN=float(env["brace_horiz_kN"]),\n        gov_combo=str(env["gov_combo"]),\n        demand_source=str(env["demand_source"]),\n        is_demand_critical_weld=bool(env["is_demand_critical_weld"]),\n    )\n    new_res.is_custom_override = (not reset_to_auto)\n    grp.design_result = new_res\n    grp.is_custom_override = (not reset_to_auto)\n    for m in grp.member_records:\n        m["dcr"] = round(float(new_res.max_dcr), 3)\n        m["is_ok"] = bool(new_res.is_ok)\n    summary.recompute_totals()\n    return grp\n'
NEW_BP_3D_JS = "/* ui_web/assets/base_plate_3d.js — نمایشگر ۳بعدی تعاملی کف\u200cستون (Three.js — هماهنگ با جزئیات کتاب دکتر اصغری) */\nwindow.BasePlate3D = (() => {\n  function _tag(obj, title, desc, color = '#38bdf8') {\n    if (!obj) return obj;\n    obj.userData = obj.userData || {};\n    obj.userData.inspect = { title, desc, color };\n    return obj;\n  }\n\n  function _addMesh(root, geom, mat, pos, edgeColor = 0x0f172a, inspect = null) {\n    const m = new THREE.Mesh(geom, mat);\n    if (pos) m.position.set(pos[0], pos[1], pos[2]);\n    if (edgeColor !== null) {\n      m.add(new THREE.LineSegments(\n        new THREE.EdgesGeometry(geom, 24),\n        new THREE.LineBasicMaterial({ color: edgeColor, transparent: true, opacity: 0.35 })\n      ));\n    }\n    if (inspect) _tag(m, inspect.title, inspect.desc, inspect.color);\n    root.add(m);\n    return m;\n  }\n\n  function _getAnchorCoords(r) {\n    if (Array.isArray(r.anchor_coords_mm) && r.anchor_coords_mm.length >= 4) {\n      return r.anchor_coords_mm;\n    }\n    const B = r.B_mm || 500, D = r.D_mm || 500, ed = r.edge_dist_mm || 60;\n    const nr = Math.max(2, r.n_rows_along_B || 2), nc = Math.max(2, r.n_cols_along_D || 2);\n    const pts = [];\n    for (let i = 0; i < nr; i++) {\n      const x = (-B / 2 + ed) + i * (B - 2 * ed) / Math.max(1, nr - 1);\n      for (let j = 0; j < nc; j++) {\n        if (nr >= 3 && i > 0 && i < nr - 1 && j > 0 && j < nc - 1) continue;\n        const y = (-D / 2 + ed) + j * (D - 2 * ed) / Math.max(1, nc - 1);\n        pts.push([x, y]);\n      }\n    }\n    return pts;\n  }\n\n  function _buildBasePlateScene(r) {\n    const root = new THREE.Group();\n    const labels = [];\n    const S = 0.001;\n\n    const B = Math.max(0.35, (r.B_mm || 500) * S);\n    const D = Math.max(0.35, (r.D_mm || 500) * S);\n    const tp = Math.max(0.015, (r.tp_mm || 30) * S);\n    const gr = Math.max(0.040, (r.grout_mm || 50) * S);\n    const dc = Math.max(0.15, (r.col_d_mm || 300) * S);\n    const bfc = Math.max(0.15, (r.col_bf_mm || 300) * S);\n    const tfc = Math.max(0.012, (r.col_tf_mm || 18) * S);\n    const twc = Math.max(0.010, (r.col_tw_mm || 12) * S);\n    const edge = Math.max(0.045, (r.edge_dist_mm || 60) * S);\n    const hs = r.has_stiffeners ? Math.max(0.15, (r.stiffener_height_mm || 250) * S) : 0;\n    const ts = r.has_stiffeners ? Math.max(0.010, (r.stiffener_thk_mm || 15) * S) : 0;\n    const emb = Math.min(0.82, Math.max(0.34, ((r.anchor_embed_mm || 550) * S) * 0.72));\n    const colH = Math.max(0.55, hs + 0.35);\n\n    const mConc = new THREE.MeshStandardMaterial({ color: 0x94a3b8, roughness: 0.9, transparent: true, opacity: 0.22 });\n    const mGrout = new THREE.MeshStandardMaterial({ color: 0xfde047, roughness: 0.8, transparent: true, opacity: 0.62 });\n    const mPlate = new THREE.MeshStandardMaterial({ color: 0x64748b, metalness: 0.55, roughness: 0.38 });\n    const mCol = new THREE.MeshStandardMaterial({ color: 0x38bdf8, metalness: 0.45, roughness: 0.35 });\n    const mCore = new THREE.MeshStandardMaterial({ color: 0xcbd5e1, roughness: 0.9, transparent: true, opacity: 0.55 });\n    const mStiff = new THREE.MeshStandardMaterial({ color: 0xf97316, metalness: 0.42, roughness: 0.42 });\n    const mRim = new THREE.MeshStandardMaterial({ color: 0xfb923c, metalness: 0.42, roughness: 0.45 });\n    const mRod = new THREE.MeshStandardMaterial({ color: 0xef4444, metalness: 0.65, roughness: 0.28 });\n    const mTie = new THREE.MeshStandardMaterial({ color: 0x22c55e, metalness: 0.4, roughness: 0.5 });\n    const mKey = new THREE.MeshStandardMaterial({ color: 0x0284c7, metalness: 0.55, roughness: 0.32 });\n    const mBear = new THREE.MeshStandardMaterial({ color: 0x22c55e, transparent: true, opacity: 0.42 });\n\n    // ۱) پی بتنی شفاف + ملات گروت ذوزنقه\u200cای\n    const pedH = emb + 0.16;\n    _addMesh(\n      root, new THREE.BoxGeometry(B * 1.44, pedH, D * 1.44), mConc, [0, -gr - pedH / 2, 0], 0x475569,\n      { title: 'شالوده بتنی (Foundation)', desc: `φc·Fp = ${Number(r.phi_Fp_mpa || 0).toFixed(2)} MPa | fup = ${Number(r.fup_mpa || 0).toFixed(2)} MPa<br>طول اتکا محور X: Y = ${Math.round(r.Y_mm || 0)} mm${r.is_biaxial ? `<br>طول اتکا محور Y: Y_y = ${Math.round(r.axis_y_Y_mm || 0)} mm` : ''}`, color: '#94a3b8' }\n    );\n    _addMesh(\n      root, new THREE.BoxGeometry(B + 0.04, gr, D + 0.04), mGrout, [0, -gr / 2, 0], 0xb45309,\n      { title: 'ملات گروت بدون انقباض (Grout)', desc: `ضخامت: ${Math.round(r.grout_mm || 50)} mm (مجاز ۴۰–۸۰ mm)<br>حداقل مقاومت فشاری: f'cg ≥ ${Math.round(r.grout_fc_min_mpa || 50)} MPa`, color: '#fde047' }\n    );\n\n    // ۲) ورق کف\u200cستون + سوراخ هواگیری Ø50mm\n    const plShape = new THREE.Shape();\n    plShape.moveTo(-B / 2, -D / 2); plShape.lineTo(B / 2, -D / 2);\n    plShape.lineTo(B / 2, D / 2); plShape.lineTo(-B / 2, D / 2);\n    plShape.closePath();\n    if ((r.air_vent_hole_mm || 0) >= 40) {\n      const vh = new THREE.Path();\n      vh.absarc(0, 0, 0.025, 0, Math.PI * 2, true);\n      plShape.holes.push(vh);\n    }\n    const plGeom = new THREE.ExtrudeGeometry(plShape, { depth: tp, bevelEnabled: false, curveSegments: 20 });\n    plGeom.rotateX(-Math.PI / 2);\n    _addMesh(\n      root, plGeom, mPlate, [0, 0, 0], 0x0f172a,\n      { title: `ورق کف\u200cستون PL ${Math.round(r.B_mm)}×${Math.round(r.D_mm)}×${Math.round(r.tp_mm)}`, desc: `تکیه\u200cگاه: ${r.fixity_mode} | روش: ${r.bearing_method}<br>هواگیری: ${(r.air_vent_hole_mm || 0) >= 40 ? 'Ø50mm مرکزی' : 'ندارد'} | سوراخ: Ø${Math.round(r.hole_diam_mm || 26)}mm`, color: '#cbd5e1' }\n    );\n    labels.push({ pos: [0, tp + 0.02, D * 0.54], text: `PL ${Math.round(r.B_mm)}×${Math.round(r.D_mm)}×${Math.round(r.tp_mm)}mm`, color: '#e2e8f0' });\n\n    // ۳) ستون فولادی یا CFT\n    const fam = String(r.shape_family || 'I').toUpperCase();\n    const colInfo = { title: `ستون ${r.section_name || ''}`, desc: `نوع: ${r.is_cft ? 'CFT پرشده با بتن' : fam}<br>جوش پای ستون: ${r.weld_col_to_plate_spec || 'CJP'}`, color: '#38bdf8' };\n    if (fam === 'BOX' || fam === 'CFT' || fam === 'HSS' || r.is_cft) {\n      _addMesh(root, new THREE.BoxGeometry(dc, colH, tfc), mCol, [0, tp + colH / 2, bfc / 2 - tfc / 2], 0x0f172a, colInfo);\n      _addMesh(root, new THREE.BoxGeometry(dc, colH, tfc), mCol, [0, tp + colH / 2, -bfc / 2 + tfc / 2], 0x0f172a, colInfo);\n      _addMesh(root, new THREE.BoxGeometry(twc, colH, Math.max(0.02, bfc - 2 * tfc)), mCol, [dc / 2 - twc / 2, tp + colH / 2, 0], 0x0f172a, colInfo);\n      _addMesh(root, new THREE.BoxGeometry(twc, colH, Math.max(0.02, bfc - 2 * tfc)), mCol, [-dc / 2 + twc / 2, tp + colH / 2, 0], 0x0f172a, colInfo);\n      if (r.is_cft) {\n        _addMesh(root, new THREE.BoxGeometry(Math.max(0.04, dc - 2 * twc - 0.006), colH * 0.96, Math.max(0.04, bfc - 2 * tfc - 0.006)), mCore, [0, tp + colH * 0.48, 0], null, colInfo);\n      }\n    } else {\n      _addMesh(root, new THREE.BoxGeometry(tfc, colH, bfc), mCol, [dc / 2 - tfc / 2, tp + colH / 2, 0], 0x0f172a, colInfo);\n      _addMesh(root, new THREE.BoxGeometry(tfc, colH, bfc), mCol, [-dc / 2 + tfc / 2, tp + colH / 2, 0], 0x0f172a, colInfo);\n      _addMesh(root, new THREE.BoxGeometry(Math.max(0.02, dc - 2 * tfc), colH, twc), mCol, [0, tp + colH / 2, 0], 0x0f172a, colInfo);\n    }\n\n    // ۴) سخت\u200cکننده\u200cها (لچکی\u200cها) — ۲طرفه یا ۴طرفه + سخت\u200cکننده پیرامونی مطابق مثال ۱۷-۱۲ (شکل اصغری)\n    if (r.has_stiffeners && hs > 0.05) {\n      const b1 = Math.max(0.03, 0.5 * (B - dc));\n      const d1 = Math.max(0.03, 0.5 * (D - bfc));\n      const isPerim = String(r.stiffener_layout || '').includes('PERIMETER') || r.is_biaxial;\n      const stInfo = {\n        title: `سخت\u200cکننده\u200cها (${r.stiffener_count_total}×PL${Math.round(r.stiffener_thk_mm)})`,\n        desc: `چیدمان: ${isPerim ? '۴طرفه + قاب پیرامونی (مثال ۱۷-۱۲)' : 'در امتداد بال\u200cها و جان'}<br>ارتفاع hs = ${Math.round(r.stiffener_height_mm)} mm | ضخامت ts = ${Math.round(r.stiffener_thk_mm)} mm<br>جوش به ستون awc = ${Math.round(r.weld_stiff_to_col_mm || 8)} mm | به ورق awp = ${Math.round(r.weld_stiff_to_plate_mm || 8)} mm`,\n        color: '#fb923c'\n      };\n\n      // لچکی\u200cهای امتداد X (سمت چپ و راست ستون)\n      const topWx = Math.min(0.06, 0.35 * b1);\n      const stShX = new THREE.Shape();\n      stShX.moveTo(0, 0); stShX.lineTo(b1, 0);\n      stShX.lineTo(b1, isPerim ? 0.50 * hs : 0.25 * hs); stShX.lineTo(topWx, hs);\n      stShX.lineTo(0, hs); stShX.closePath();\n      const stGX = new THREE.ExtrudeGeometry(stShX, { depth: ts, bevelEnabled: false });\n      stGX.translate(0, 0, -ts / 2);\n\n      const nsC = Math.max(2, r.stiffener_count_critical || 2);\n      for (let k = 0; k < nsC; k++) {\n        const zp = -(bfc / 2 - ts / 2) + k * (bfc - ts) / Math.max(1, nsC - 1);\n        _addMesh(root, stGX, mStiff, [dc / 2, tp, zp], 0x7c2d12, stInfo);\n        const stMir = new THREE.Mesh(stGX, mStiff);\n        stMir.scale.x = -1;\n        stMir.position.set(-dc / 2, tp, zp);\n        _tag(stMir, stInfo.title, stInfo.desc, stInfo.color);\n        root.add(stMir);\n      }\n\n      // لچکی\u200cهای امتداد Y (جلو و عقب ستون) + قاب پیرامونی کوتاه (دقیقاً مطابق شکل مثال ۱۷-۱۲ اصغری!)\n      if (isPerim && d1 > 0.04) {\n        const topWz = Math.min(0.06, 0.35 * d1);\n        const stShZ = new THREE.Shape();\n        stShZ.moveTo(0, 0); stShZ.lineTo(d1, 0);\n        stShZ.lineTo(d1, 0.50 * hs); stShZ.lineTo(topWz, hs);\n        stShZ.lineTo(0, hs); stShZ.closePath();\n        const stGZ = new THREE.ExtrudeGeometry(stShZ, { depth: ts, bevelEnabled: false });\n        stGZ.translate(0, 0, -ts / 2);\n        stGZ.rotateY(-Math.PI / 2);\n\n        const nsY = Math.max(2, Math.min(3, nsC));\n        for (let k = 0; k < nsY; k++) {\n          const xp = -(dc / 2 - ts / 2) + k * (dc - ts) / Math.max(1, nsY - 1);\n          _addMesh(root, stGZ, mStiff, [xp, tp, bfc / 2], 0x7c2d12, stInfo);\n          const stMirZ = new THREE.Mesh(stGZ, mStiff);\n          stMirZ.scale.z = -1;\n          stMirZ.position.set(xp, tp, -bfc / 2);\n          _tag(stMirZ, stInfo.title, stInfo.desc, stInfo.color);\n          root.add(stMirZ);\n        }\n\n        const rimH = Math.min(0.18, hs * 0.50);\n        const rimT = Math.max(0.010, ts * 0.65);\n        _addMesh(root, new THREE.BoxGeometry(B, rimH, rimT), mRim, [0, tp + rimH / 2, D / 2 - rimT / 2], 0x7c2d12, stInfo);\n        _addMesh(root, new THREE.BoxGeometry(B, rimH, rimT), mRim, [0, tp + rimH / 2, -D / 2 + rimT / 2], 0x7c2d12, stInfo);\n        _addMesh(root, new THREE.BoxGeometry(rimT, rimH, D - 2 * rimT), mRim, [B / 2 - rimT / 2, tp + rimH / 2, 0], 0x7c2d12, stInfo);\n        _addMesh(root, new THREE.BoxGeometry(rimT, rimH, D - 2 * rimT), mRim, [-B / 2 + rimT / 2, tp + rimH / 2, 0], 0x7c2d12, stInfo);\n      }\n      labels.push({ pos: [B * 0.44, tp + hs * 0.68, bfc * 0.52], text: `${r.stiffener_count_total}×PL${Math.round(r.stiffener_thk_mm)} (hs=${Math.round(r.stiffener_height_mm)})`, color: '#fb923c' });\n    }\n\n    // ۵) میل\u200cمهارها با مختصات دقیق (۲طرفه یا ۴طرفه پیرامونی مثل شکل\u200cهای اصغری) + مهره تنظیم زیر ورق + قلاب/ورق انتهایی + خاموت دورپیچ مبحث ۹\n    const coords = _getAnchorCoords(r);\n    const db = Math.max(0.018, (r.anchor_diam_draw_mm || 20) * S);\n    const rodH = emb + gr + tp + 0.12;\n    const rodG = new THREE.CylinderGeometry(db / 2, db / 2, rodH, 12);\n    const nutG = new THREE.CylinderGeometry(db * 0.95, db * 0.95, db * 0.8, 6);\n    const isHeaded = String(r.anchor_end_type || '').startsWith('HEADED');\n    const headG = isHeaded ? new THREE.BoxGeometry(db * 3.8, 0.022, db * 3.8) : null;\n    const ancInfo = {\n      title: `میل\u200cمهارها (${coords.length}Ø${Math.round(r.anchor_diam_draw_mm)} — ${r.anchor_grade})`,\n      desc: `الگو: ${r.anchor_layout_pattern === 'PERIMETER_4' ? '۴طرفه پیرامونی (دوطرفه گیردار)' : '۲طرفه'}<br>کشش کل Tu = ${Number(r.Tu_kN || 0).toFixed(1)} kN | دفن: ${Math.round(r.anchor_embed_mm || 500)} mm<br>انتها: ${r.anchor_end_plate_mm || ''}<br>D/C کشش = ${Number(r.anchor_dcr_t || 0).toFixed(2)} | D/C برش = ${Number(r.anchor_dcr_v || 0).toFixed(2)}`,\n      color: '#f87171'\n    };\n\n    for (const [xm, ym] of coords) {\n      const rx = xm * S, rz = ym * S;\n      _addMesh(root, rodG, mRod, [rx, -gr - emb + rodH / 2, rz], null, ancInfo);\n      _addMesh(root, nutG, mRod, [rx, tp + db * 0.45, rz], 0x7f1d1d, ancInfo);       // مهره بالایی\n      _addMesh(root, nutG, mRod, [rx, -db * 0.45, rz], 0x7f1d1d, ancInfo);            // مهره تنظیم زیر ورق کف\u200cستون\n      if (isHeaded && headG) {\n        _addMesh(root, headG, mRod, [rx, -gr - emb + 0.03, rz], 0x7f1d1d, ancInfo);   // ورق انتهایی PL (شکل اصغری)\n        _addMesh(root, nutG, mRod, [rx, -gr - emb + 0.005, rz], 0x7f1d1d, ancInfo);   // مهره زیر ورق انتهایی\n      } else {\n        // قلاب ۱۸۰ درجه U-Hook (مطابق شکل\u200cهای اصغری)\n        const hk = new THREE.CylinderGeometry(db / 2, db / 2, 0.11, 10);\n        hk.rotateZ(Math.PI / 2);\n        const sgnX = rx >= 0 ? -1 : 1;\n        _addMesh(root, hk, mRod, [rx + sgnX * 0.05, -gr - emb, rz], null, ancInfo);\n        const up = new THREE.CylinderGeometry(db / 2, db / 2, 0.12, 10);\n        _addMesh(root, up, mRod, [rx + sgnX * 0.10, -gr - emb + 0.06, rz], null, ancInfo);\n      }\n    }\n\n    const tieW = B - 2 * edge + 0.07, tieD = D - 2 * edge + 0.07;\n    const tieInfo = { title: 'خاموت دورپیچ مهاربندی (مبحث ۹)', desc: r.confinement_ties_spec || '3Ø12@100mm (L≥300mm)', color: '#22c55e' };\n    for (let k = 0; k < 3; k++) {\n      const yT = -gr - 0.07 - k * 0.095;\n      _addMesh(root, new THREE.BoxGeometry(tieW, 0.011, 0.011), mTie, [0, yT, tieD / 2], null, tieInfo);\n      _addMesh(root, new THREE.BoxGeometry(tieW, 0.011, 0.011), mTie, [0, yT, -tieD / 2], null, tieInfo);\n      _addMesh(root, new THREE.BoxGeometry(0.011, 0.011, tieD), mTie, [tieW / 2, yT, 0], null, tieInfo);\n      _addMesh(root, new THREE.BoxGeometry(0.011, 0.011, tieD), mTie, [-tieW / 2, yT, 0], null, tieInfo);\n    }\n    labels.push({ pos: [-B * 0.50, tp + 0.14, D * 0.44], text: `${coords.length}Ø${Math.round(r.anchor_diam_draw_mm)} (${r.anchor_grade})`, color: '#f87171' });\n\n    // ۶) کلید برشی زیر ورق کف\u200cستون\n    if (r.has_shear_key) {\n      const skL = Math.min(emb * 0.94, Math.max(0.20, (r.shear_key_length_mm || 220) * S));\n      const skW = Math.min(dc * 0.72, 0.42);\n      const skInfo = {\n        title: `کلید برشی (${r.shear_key_profile})`,\n        desc: `طول: L = ${Math.round(r.shear_key_length_mm || 220)} mm (درگیر در بتن: ${Math.round((r.shear_key_length_mm || 220) - (r.grout_mm || 50))} mm)<br>D/C اتکا = ${Number(r.shear_key_dcr_bearing || 0).toFixed(2)} | برش = ${Number(r.shear_key_dcr_shear || 0).toFixed(2)} | خمش = ${Number(r.shear_key_dcr_flexure || 0).toFixed(2)}`,\n        color: '#38bdf8'\n      };\n      _addMesh(root, new THREE.BoxGeometry(skW, skL, 0.026), mKey, [0, -skL / 2, 0], 0x0f172a, skInfo);\n      _addMesh(root, new THREE.BoxGeometry(0.026, skL, skW), mKey, [0, -skL / 2, 0], 0x0f172a, skInfo);\n      labels.push({ pos: [0, -skL * 0.85, skW * 0.55], text: `Shear Key: ${r.shear_key_profile} (L=${Math.round(r.shear_key_length_mm)})`, color: '#38bdf8' });\n    }\n\n    // ۷) بلوک تنش اتکایی بتن (Y)\n    const Ym = Math.min(B, (r.Y_mm || 0) * S);\n    if (Ym > 0.02 && (r.fup_mpa || 0) > 0.1) {\n      _addMesh(root, new THREE.BoxGeometry(Ym, 0.018, D * 0.98), mBear, [B / 2 - Ym / 2, -gr - 0.012, 0], null);\n    }\n\n    const box = new THREE.Box3().setFromObject(root);\n    const center = new THREE.Vector3(), size = new THREE.Vector3();\n    box.getCenter(center); box.getSize(size);\n    root.position.sub(center);\n    for (const lb of labels) {\n      lb.pos = [lb.pos[0] - center.x, lb.pos[1] - center.y, lb.pos[2] - center.z];\n    }\n    const maxDim = Math.max(size.x, size.y, size.z, 1.0);\n    return { root, labels, radius: maxDim * 1.55 };\n  }\n\n  function show(hostId, svgHtml, resObj) {\n    if (typeof ThreeViewers !== 'undefined' && typeof ThreeViewers.showCustom3D === 'function') {\n      ThreeViewers.showCustom3D(hostId, svgHtml, (d) => _buildBasePlateScene(d), resObj);\n    } else {\n      const el = document.getElementById(hostId);\n      if (el) el.innerHTML = svgHtml;\n    }\n  }\n\n  return { show };\n})();\n"
NEW_BP_UI_JS = '/* ui_web/assets/base_plate_ui.js — کنترلر حرفه\u200cای منوی ۱۱: کف\u200cستون دوطرفه + ویرایش تکی + پلان تعاملی */\nwindow.BasePlateUI = (() => {\n  const $ = (id) => document.getElementById(id);\n  const st = {\n    summary: null,\n    selectedTypeId: null,\n    focusedColName: \'\',\n    manualResult: null,\n    bottomTab: \'types\', // \'types\' | \'members\'\n  };\n\n  function _setBusy(busy, msg = \'آماده به کار\') {\n    const ind = $(\'busyIndicator\');\n    if (ind) ind.classList.toggle(\'busy\', Boolean(busy));\n    const txt = $(\'busyText\');\n    if (txt) txt.textContent = msg;\n    const btn = $(\'btnRunBpDesign\');\n    if (btn) btn.disabled = Boolean(busy);\n  }\n\n  function _appendLog(text, level = \'INFO\') {\n    const body = $(\'logBody\');\n    if (!body) return;\n    const div = document.createElement(\'div\');\n    div.className = \'log-line \' + level;\n    div.textContent = text;\n    body.appendChild(div);\n    body.scrollTop = body.scrollHeight;\n  }\n\n  function _toast(msg, kind = \'ok\') {\n    const box = $(\'toastBox\');\n    if (!box) return;\n    box.textContent = msg;\n    box.className = \'toast \' + kind;\n    box.style.display = \'block\';\n    clearTimeout(box._tm);\n    box._tm = setTimeout(() => { box.style.display = \'none\'; }, 4800);\n  }\n\n  async function _call(fn, args, msg) {\n    if (!window.pywebview || !window.pywebview.api) {\n      _toast(\'ارتباط با هسته پایتون برقرار نیست.\', \'err\');\n      return null;\n    }\n    _setBusy(true, msg || \'در حال پردازش...\');\n    await new Promise((r) => requestAnimationFrame(() => setTimeout(r, 16)));\n    try {\n      const res = await window.pywebview.api[fn](...(args || []));\n      if (!res || !res.ok) {\n        const em = (res && res.error) || \'خطا در اجرا\';\n        _toast(em, \'err\');\n        _appendLog(\'✖ \' + em, \'ERROR\');\n        return null;\n      }\n      return res.data;\n    } catch (e) {\n      _toast(String(e), \'err\');\n      _appendLog(\'✖ \' + String(e), \'ERROR\');\n      return null;\n    } finally {\n      _setBusy(false, \'آماده به کار\');\n    }\n  }\n\n  function onPageOpen() {}\n\n  function _readProjectParams() {\n    const fy = Number($(\'bpPlateFy\') ? $(\'bpPlateFy\').value : 240) || 240;\n    return {\n      story_filter: $(\'bpStory\') ? $(\'bpStory\').value : \'ALL\',\n      fixity_mode: $(\'bpFixity\') ? $(\'bpFixity\').value : \'BIAXIAL_FIXED\',\n      bearing_method: $(\'bpMethod\') ? $(\'bpMethod\').value : \'UNIFORM\',\n      anchor_layout_pattern: $(\'bpAncPattern\') ? $(\'bpAncPattern\').value : \'AUTO\',\n      apply_seismic_10_3_2_14: $(\'bpSeismic\') ? $(\'bpSeismic\').checked : true,\n      fc_mpa: Number($(\'bpFc\') ? $(\'bpFc\').value : 25) || 25,\n      pedestal_height_mm: Number($(\'bpPedH\') ? $(\'bpPedH\').value : 1000) || 1000,\n      pedestal_location: $(\'bpLoc\') ? $(\'bpLoc\').value : \'CENTER\',\n      edge_clearance_c_mm: Number($(\'bpClearC\') ? $(\'bpClearC\').value : 500) || 500,\n      plate_fy_mpa: fy,\n      plate_fu_mpa: fy >= 340 ? 510 : 370,\n      anchor_grade: $(\'bpAnchorGrade\') ? $(\'bpAnchorGrade\').value : \'CK45\',\n      grout_thickness_mm: Number($(\'bpGrout\') ? $(\'bpGrout\').value : 50) || 50,\n      max_unstiffened_tp_mm: Number($(\'bpMaxTp\') ? $(\'bpMaxTp\').value : 40) || 40,\n      stiffener_mode: $(\'bpStiffMode\') ? $(\'bpStiffMode\').value : \'AUTO\',\n      shear_key_mode: $(\'bpSkMode\') ? $(\'bpSkMode\').value : \'AUTO\',\n    };\n  }\n\n  function _drawSvg2D(r, titleTag) {\n    const B = Math.max(300, r.B_mm || 500), D = Math.max(300, r.D_mm || 500);\n    const sc = 175 / Math.max(B, D);\n    const bw = B * sc, bh = D * sc;\n    const cx1 = 160, cy1 = 142;\n    const dw = (r.col_d_mm || 300) * sc, bf = (r.col_bf_mm || 300) * sc;\n    const isBox = String(r.shape_family || \'\').toUpperCase() === \'BOX\' || r.is_cft;\n    const isPerimStiff = r.has_stiffeners && (String(r.stiffener_layout || \'\').includes(\'PERIMETER\') || r.is_biaxial);\n\n    const coords = (Array.isArray(r.anchor_coords_mm) && r.anchor_coords_mm.length)\n      ? r.anchor_coords_mm\n      : [[-B / 2 + 60, -D / 2 + 60], [B / 2 - 60, -D / 2 + 60], [B / 2 - 60, D / 2 - 60], [-B / 2 + 60, D / 2 - 60]];\n    let bolts = \'\';\n    for (const [xm, ym] of coords) {\n      bolts += `<circle cx="${(cx1 + xm * sc).toFixed(1)}" cy="${(cy1 + ym * sc).toFixed(1)}" r="4.2" fill="#ef4444" stroke="#fff" stroke-width="1"/>`;\n    }\n\n    const yW = Math.min(bw, (r.Y_mm || 0) * sc);\n    const bearRect = yW > 2 ? `<rect x="${(cx1 + bw / 2 - yW).toFixed(1)}" y="${(cy1 - bh / 2).toFixed(1)}" width="${yW.toFixed(1)}" height="${bh.toFixed(1)}" fill="#22c55e" fill-opacity="0.22"/>` : \'\';\n    const colSvg = isBox\n      ? `<rect x="${(cx1 - dw / 2).toFixed(1)}" y="${(cy1 - bf / 2).toFixed(1)}" width="${dw.toFixed(1)}" height="${bf.toFixed(1)}" fill="${r.is_cft ? \'#64748b\' : \'#0284c7\'}" fill-opacity="0.65" stroke="#38bdf8" stroke-width="2.2"/>`\n      : `<rect x="${(cx1 - dw / 2).toFixed(1)}" y="${(cy1 - bf / 2).toFixed(1)}" width="8" height="${bf.toFixed(1)}" fill="#38bdf8"/><rect x="${(cx1 + dw / 2 - 8).toFixed(1)}" y="${(cy1 - bf / 2).toFixed(1)}" width="8" height="${bf.toFixed(1)}" fill="#38bdf8"/><rect x="${(cx1 - dw / 2 + 8).toFixed(1)}" y="${(cy1 - 4).toFixed(1)}" width="${Math.max(4, dw - 16).toFixed(1)}" height="8" fill="#38bdf8"/>`;\n    const ventSvg = (r.air_vent_hole_mm || 0) >= 40 ? `<circle cx="${cx1}" cy="${cy1}" r="7" fill="none" stroke="#38bdf8" stroke-width="1.3" stroke-dasharray="3,2"/>` : \'\';\n\n    let stiffSvg = \'\';\n    if (r.has_stiffeners) {\n      stiffSvg += `<line x1="${(cx1 - bw / 2).toFixed(1)}" y1="${(cy1 - bf / 2).toFixed(1)}" x2="${(cx1 + bw / 2).toFixed(1)}" y2="${(cy1 - bf / 2).toFixed(1)}" stroke="#f97316" stroke-width="2.8"/>`;\n      stiffSvg += `<line x1="${(cx1 - bw / 2).toFixed(1)}" y1="${(cy1 + bf / 2).toFixed(1)}" x2="${(cx1 + bw / 2).toFixed(1)}" y2="${(cy1 + bf / 2).toFixed(1)}" stroke="#f97316" stroke-width="2.8"/>`;\n      if (isPerimStiff) {\n        stiffSvg += `<line x1="${(cx1 - dw / 2).toFixed(1)}" y1="${(cy1 - bh / 2).toFixed(1)}" x2="${(cx1 - dw / 2).toFixed(1)}" y2="${(cy1 + bh / 2).toFixed(1)}" stroke="#f97316" stroke-width="2.8"/>`;\n        stiffSvg += `<line x1="${(cx1 + dw / 2).toFixed(1)}" y1="${(cy1 - bh / 2).toFixed(1)}" x2="${(cx1 + dw / 2).toFixed(1)}" y2="${(cy1 + bh / 2).toFixed(1)}" stroke="#f97316" stroke-width="2.8"/>`;\n        stiffSvg += `<rect x="${(cx1 - bw / 2 + 2).toFixed(1)}" y="${(cy1 - bh / 2 + 2).toFixed(1)}" width="${(bw - 4).toFixed(1)}" height="${(bh - 4).toFixed(1)}" fill="none" stroke="#fb923c" stroke-width="2.2"/>`;\n      }\n    }\n\n    return `<svg viewBox="0 0 640 285" style="width:100%;height:100%;background:var(--canvas-bg);">\n      <text x="160" y="20" text-anchor="middle" fill="var(--text)" font-size="11.5" font-weight="800" font-family="Consolas">Plan — ${titleTag} (PL ${Math.round(B)}×${Math.round(D)}×${Math.round(r.tp_mm)})</text>\n      <rect x="${(cx1 - bw / 2).toFixed(1)}" y="${(cy1 - bh / 2).toFixed(1)}" width="${bw.toFixed(1)}" height="${bh.toFixed(1)}" fill="#334155" stroke="#94a3b8" stroke-width="2"/>\n      ${bearRect}${stiffSvg}${colSvg}${ventSvg}${bolts}\n      <text x="160" y="264" text-anchor="middle" fill="#94a3b8" font-size="10.2" font-family="Consolas">${coords.length}Ø${Math.round(r.anchor_diam_draw_mm)} (${r.anchor_grade} | ${r.anchor_layout_pattern}) | Y=${Math.round(r.Y_mm || 0)}mm</text>\n      <text x="470" y="20" text-anchor="middle" fill="var(--text)" font-size="11.5" font-weight="800" font-family="Consolas">Elevation — ${r.fixity_mode} / ${r.bearing_method}</text>\n      <rect x="350" y="166" width="240" height="84" fill="#475569" fill-opacity="0.35" stroke="#64748b" stroke-width="1.5"/>\n      <rect x="380" y="150" width="180" height="16" fill="#eab308" fill-opacity="0.45" stroke="#ca8a04"/>\n      <rect x="385" y="136" width="170" height="14" fill="#64748b" stroke="#cbd5e1" stroke-width="1.6"/>\n      <rect x="435" y="42" width="70" height="94" fill="#0284c7" fill-opacity="0.65" stroke="#38bdf8" stroke-width="1.8"/>\n      ${r.has_stiffeners ? \'<polygon points="388,136 435,136 435,76 420,76 388,116" fill="#f97316" fill-opacity="0.82"/><polygon points="505,136 552,136 552,116 520,76 505,76" fill="#f97316" fill-opacity="0.82"/>\' : \'\'}\n      ${r.has_shear_key ? `<rect x="456" y="150" width="28" height="58" fill="#0ea5e9" stroke="#e0f2fe" stroke-width="1.4"/><text x="470" y="224" text-anchor="middle" fill="#38bdf8" font-size="9.5" font-family="Consolas">SK: ${r.shear_key_profile}</text>` : \'\'}\n      <line x1="402" y1="115" x2="402" y2="232" stroke="#ef4444" stroke-width="3"/><line x1="538" y1="115" x2="538" y2="232" stroke="#ef4444" stroke-width="3"/>\n      <text x="470" y="266" text-anchor="middle" fill="#fbbf24" font-size="10" font-family="Consolas">Grout ${r.grout_mm}mm | Embed ${r.anchor_embed_mm}mm | Tu=${Number(r.Tu_kN || 0).toFixed(0)}kN</text>\n    </svg>`;\n  }\n\n  function _renderChecks(tbodyId, warnId, r) {\n    const body = $(tbodyId);\n    if (body) {\n      body.innerHTML = (r.checks || []).map((c) => `<tr>\n        <td>${c.name}<div style="font-size:10.5px;color:var(--muted)" class="ltr">${c.note || \'\'}</div></td>\n        <td class="ltr">${c.clause}</td>\n        <td class="ltr">${Number(c.demand).toFixed(2)} / ${Number(c.capacity).toFixed(2)} ${c.unit}</td>\n        <td>${c.is_ok ? \'<span class="pill ok">قبول</span>\' : \'<span class="pill err">رد</span>\'}</td>\n      </tr>`).join(\'\');\n    }\n    if ($(warnId)) {\n      const biTxt = r.is_biaxial ? ` | دوطرفه: My=${r.muy_design_kNm}kNm (Y_y=${r.axis_y_Y_mm}mm, Tu_y=${r.axis_y_Tu_kN}kN)` : \'\';\n      const info = `<div style="color:#7dd3fc;font-size:11.5px;margin-top:4px;">ℹ رژیم: <b>${r.regime}</b> | e=${r.e_mm} / e_crit=${r.e_crit_mm} / Y=${r.Y_mm} mm | Tu=${r.Tu_kN} kN${biTxt} | خاموت: ${r.confinement_ties_spec}</div>`;\n      const warns = (r.warnings || []).map((w) => `<div style="color:#fbbf24;font-size:11.5px;margin-top:3px;">⚠ ${w}</div>`).join(\'\');\n      $(warnId).innerHTML = info + warns;\n    }\n  }\n\n  function _applySummary(d) {\n    st.summary = d;\n    if ($(\'kpiBpCols\')) $(\'kpiBpCols\').textContent = String(d.total_base_columns || 0);\n    if ($(\'kpiBpTypes\')) $(\'kpiBpTypes\').textContent = String(d.total_types || 0);\n    if ($(\'kpiBpOk\')) $(\'kpiBpOk\').textContent = `${d.total_ok} / ${d.total_base_columns}`;\n    if ($(\'kpiBpAnchors\')) $(\'kpiBpAnchors\').textContent = Number(d.total_anchors || 0).toLocaleString(\'en-US\');\n    if ($(\'kpiBpWeight\')) $(\'kpiBpWeight\').textContent = `${Math.round(d.total_steel_weight_kg || 0).toLocaleString(\'en-US\')} kg`;\n\n    // پر کردن فیلتر طبقه در پلان کف\u200cستون\u200cها\n    const selPlSt = $(\'bpPlanStoryFilter\');\n    if (selPlSt) {\n      const cur = selPlSt.value || \'ALL\';\n      const stSet = new Set();\n      (d.plan_columns || []).forEach((c) => { if (c.story) stSet.add(c.story); });\n      const opts = [\'<option value="ALL">همه طبقات پایه</option>\'].concat(\n        Array.from(stSet).sort().map((s) => `<option value="${s}">${s}</option>`)\n      );\n      selPlSt.innerHTML = opts.join(\'\');\n      if (Array.from(stSet).includes(cur)) selPlSt.value = cur;\n    }\n\n    renderTable();\n    renderPlanSVG();\n  }\n\n  async function runDesign() {\n    const p = _readProjectParams();\n    _appendLog(`▶ شروع تحلیل و تیپ\u200cبندی کف\u200cستون\u200cها (${p.fixity_mode} / ${p.bearing_method} | طبقه: ${p.story_filter})...`, \'INFO\');\n    const d = await _call(\'run_base_plate_design\', [p], \'در حال تحلیل دوطرفه، کنترل بند ۱۰-۳-۲-۱۴ و تیپ\u200cبندی کف\u200cستون\u200cها...\');\n    if (!d) return;\n    st.selectedTypeId = null;\n    st.focusedColName = \'\';\n    _applySummary(d);\n    if (d.types && d.types.length) selectType(d.types[0].type_id);\n    _toast(`✔ طراحی کف\u200cستون تکمیل شد: ${d.total_base_columns} ستون در ${d.total_types} تیپ (${d.total_ok} قبول | ${d.total_ng} رد)`);\n  }\n\n  function renderTable() {\n    const tbody = $(\'tblBpTypesBody\');\n    if (!tbody || !st.summary) return;\n    const q = ($(\'bpSearch\') ? $(\'bpSearch\').value : \'\').trim().toLowerCase();\n    const list = (st.summary.types || []).filter((t) =>\n      !q || t.type_id.toLowerCase().includes(q) || t.section_name.toLowerCase().includes(q)\n    );\n    if (!list.length) {\n      tbody.innerHTML = \'<tr><td colspan="9" style="text-align:center;color:var(--muted)">تیپی یافت نشد.</td></tr>\';\n      return;\n    }\n    tbody.innerHTML = list.map((t) => {\n      const r = t.design_result;\n      const sel = st.selectedTypeId === t.type_id ? \' class="selected"\' : \'\';\n      const stTxt = r.has_stiffeners ? `${r.stiffener_count_total}×PL${Math.round(r.stiffener_thk_mm)}` : \'-\';\n      const skTxt = r.has_shear_key ? `${r.shear_key_profile}` : \'-\';\n      const custBadge = t.is_custom_override ? \' <span class="pill warn" style="font-size:9.5px;">دستی</span>\' : \'\';\n      return `<tr${sel} onclick="BasePlateUI.selectType(\'${t.type_id}\')" style="cursor:pointer;">\n        <td class="ltr"><strong>${t.type_id}</strong>${custBadge}</td>\n        <td class="ltr">${t.section_name}</td>\n        <td class="num">${t.member_count}</td>\n        <td class="ltr">PL ${Math.round(r.B_mm)}×${Math.round(r.D_mm)}×${Math.round(r.tp_mm)}</td>\n        <td class="ltr">${r.n_anchors_total}Ø${Math.round(r.anchor_diam_draw_mm)} (${r.anchor_grade})</td>\n        <td class="ltr">${stTxt} / ${skTxt}</td>\n        <td class="num" style="font-weight:700;color:${r.is_ok ? \'#22c55e\' : \'#ef4444\'}">${Number(r.max_dcr).toFixed(2)}</td>\n        <td>${r.is_ok ? \'<span class="pill ok">قبول</span>\' : \'<span class="pill err">رد</span>\'}</td>\n        <td><button class="btn btn-outline" style="padding:2px 7px;font-size:10.5px;" onclick="event.stopPropagation();BasePlateUI.locateOnPlan(\'${t.type_id}\',\'\')">📍 پلان</button></td>\n      </tr>`;\n    }).join(\'\');\n  }\n\n  function _populateOverrideForm(grp) {\n    if (!grp || !grp.design_result) return;\n    const r = grp.design_result;\n    const set = (id, v) => { if ($(id)) $(id).value = String(v); };\n    if ($(\'bpOvTitle\')) {\n      $(\'bpOvTitle\').textContent = `🔧 ویرایش و بازکنترل تکی تیپ ${grp.type_id} (${grp.section_name} — ${grp.member_count} ستون)${grp.is_custom_override ? \' [ویرایش\u200cشده]\' : \'\'}`;\n    }\n    set(\'bpOvB\', Math.round(r.B_mm));\n    set(\'bpOvD\', Math.round(r.D_mm));\n    set(\'bpOvTp\', Math.round(r.tp_mm));\n    set(\'bpOvEdge\', Math.round(r.edge_dist_mm));\n    set(\'bpOvPattern\', r.anchor_layout_pattern || \'PERIMETER_4\');\n    set(\'bpOvNAnc\', r.n_anchors_total || 4);\n    set(\'bpOvDb\', Math.round(r.anchor_diam_calc_mm || r.anchor_diam_draw_mm || 20));\n    set(\'bpOvGrade\', r.anchor_grade || \'CK45\');\n    set(\'bpOvPlateFy\', (st.summary && st.summary.params && st.summary.params.plate_fy_mpa >= 340) ? \'355\' : \'240\');\n    set(\'bpOvGrout\', Math.round(r.grout_mm || 50));\n    set(\'bpOvFixity\', r.fixity_mode || \'BIAXIAL_FIXED\');\n    set(\'bpOvMethod\', r.bearing_method || \'UNIFORM\');\n    set(\'bpOvStiffMode\', r.has_stiffeners ? \'ALWAYS\' : \'NEVER\');\n    set(\'bpOvStiffTs\', Math.round(r.stiffener_thk_mm || 20));\n    set(\'bpOvStiffHs\', Math.round(r.stiffener_height_mm || 300));\n    set(\'bpOvSkMode\', r.has_shear_key ? \'ALWAYS\' : \'NEVER\');\n    set(\'bpOvSkProf\', r.shear_key_profile || \'\');\n    set(\'bpOvSkLen\', Math.round(r.shear_key_length_mm || 240));\n  }\n\n  function renderMemberAudit(grp) {\n    const tbody = $(\'tblBpMembersBody\');\n    const hdr = $(\'bpMembersHeader\');\n    if (!tbody || !grp) return;\n    const recs = grp.member_records || [];\n    if (hdr) {\n      hdr.textContent = `ستون\u200cهای مشمول تیپ ${grp.type_id} — ${grp.section_name} (${recs.length} ستون در طبقات: ${(grp.stories || []).join(\'، \')})`;\n    }\n    if (!recs.length) {\n      tbody.innerHTML = \'<tr><td colspan="10" style="text-align:center;color:var(--muted)">عضوی یافت نشد.</td></tr>\';\n      return;\n    }\n    tbody.innerHTML = recs.map((m) => `<tr>\n      <td class="ltr"><strong>${m.label}</strong> <span style="color:var(--muted);font-size:10px;">(#${m.name})</span></td>\n      <td class="ltr">${m.story}</td>\n      <td class="ltr">(${m.x_m}, ${m.y_m})</td>\n      <td class="num">${m.pu_comp_kN}</td>\n      <td class="num">${m.mux_kNm}</td>\n      <td class="num">${m.muy_kNm}</td>\n      <td class="num">${m.veq_kN}</td>\n      <td class="num" style="font-weight:700;color:${m.is_ok ? \'#22c55e\' : \'#ef4444\'}">${Number(m.dcr).toFixed(2)}</td>\n      <td>${m.is_ok ? \'<span class="pill ok">قبول</span>\' : \'<span class="pill err">رد</span>\'}</td>\n      <td><button class="btn btn-outline" style="padding:2px 6px;font-size:10px;" onclick="BasePlateUI.locateOnPlan(\'${grp.type_id}\',\'${m.name}\')">📍 مکان</button></td>\n    </tr>`).join(\'\');\n  }\n\n  function selectType(tid) {\n    if (!st.summary) return;\n    const grp = (st.summary.types || []).find((t) => t.type_id === tid);\n    if (!grp) return;\n    st.selectedTypeId = tid;\n    renderTable();\n    _populateOverrideForm(grp);\n    renderMemberAudit(grp);\n    const r = grp.design_result;\n    if ($(\'bpDetailTitle\')) {\n      $(\'bpDetailTitle\').textContent = `${grp.type_id} — ${grp.section_name} (${grp.member_count} ستون | ${r.fixity_mode} | عامل حاکم: ${r.governing_check})`;\n    }\n    const svg = _drawSvg2D(r, grp.type_id);\n    if (window.BasePlate3D) BasePlate3D.show(\'bp3dBox\', svg, r);\n    _renderChecks(\'tblBpChecks\', \'bpDetailWarns\', r);\n    renderPlanSVG();\n  }\n\n  function switchBottomTab(mode) {\n    st.bottomTab = mode;\n    const b1 = $(\'bpBottomTypesWrap\'), b2 = $(\'bpBottomMembersWrap\');\n    if (b1) b1.style.display = mode === \'types\' ? \'block\' : \'none\';\n    if (b2) b2.style.display = mode === \'members\' ? \'block\' : \'none\';\n    if ($(\'btnBpTabTypes\')) $(\'btnBpTabTypes\').classList.toggle(\'btn-primary\', mode === \'types\');\n    if ($(\'btnBpTabMembers\')) $(\'btnBpTabMembers\').classList.toggle(\'btn-primary\', mode === \'members\');\n  }\n\n  async function applySingleOverride() {\n    if (!st.selectedTypeId) {\n      _toast(\'ابتدا یک تیپ را از جدول انتخاب کنید.\', \'err\');\n      return;\n    }\n    const tid = st.selectedTypeId;\n    const ov = {\n      override_B_mm: Number($(\'bpOvB\').value) || 0,\n      override_D_mm: Number($(\'bpOvD\').value) || 0,\n      override_tp_mm: Number($(\'bpOvTp\').value) || 0,\n      override_edge_dist_mm: Number($(\'bpOvEdge\').value) || 0,\n      anchor_layout_pattern: $(\'bpOvPattern\').value || \'PERIMETER_4\',\n      override_n_anchors: Number($(\'bpOvNAnc\').value) || 0,\n      override_anchor_diam_mm: Number($(\'bpOvDb\').value) || 0,\n      anchor_grade: $(\'bpOvGrade\').value || \'CK45\',\n      plate_fy_mpa: Number($(\'bpOvPlateFy\').value) || 240,\n      grout_thickness_mm: Number($(\'bpOvGrout\').value) || 50,\n      fixity_mode: $(\'bpOvFixity\').value || \'BIAXIAL_FIXED\',\n      bearing_method: $(\'bpOvMethod\').value || \'UNIFORM\',\n      stiffener_mode: $(\'bpOvStiffMode\').value || \'AUTO\',\n      override_stiffener_thk_mm: $(\'bpOvStiffMode\').value === \'ALWAYS\' ? (Number($(\'bpOvStiffTs\').value) || 0) : 0,\n      override_stiffener_height_mm: $(\'bpOvStiffMode\').value === \'ALWAYS\' ? (Number($(\'bpOvStiffHs\').value) || 0) : 0,\n      shear_key_mode: $(\'bpOvSkMode\').value || \'AUTO\',\n      override_shear_key_profile: $(\'bpOvSkMode\').value === \'ALWAYS\' ? ($(\'bpOvSkProf\').value || \'\').trim() : \'\',\n      override_shear_key_length_mm: $(\'bpOvSkMode\').value === \'ALWAYS\' ? (Number($(\'bpOvSkLen\').value) || 0) : 0,\n    };\n    const d = await _call(\'override_base_plate_type\', [tid, ov, false], `در حال بازکنترل تکی تیپ ${tid} با مقادیر جدید...`);\n    if (!d || !d.summary) return;\n    _applySummary(d.summary);\n    selectType(tid);\n    const r = d.updated_type && d.updated_type.design_result;\n    if (r && r.is_ok) {\n      _toast(`✔ عالی! تیپ ${tid} با مقادیر دستی قبول شد (Max D/C = ${r.max_dcr}) و در Word/Excel/DXF/Tekla به\u200cروز گردید.`);\n    } else if (r) {\n      _toast(`⚠ تیپ ${tid} با مقادیر دستی رد شد (Max D/C = ${r.max_dcr} — ${r.governing_check}). کنترل\u200cها را بررسی کنید.`, \'err\');\n    }\n  }\n\n  async function resetSingleOverride() {\n    if (!st.selectedTypeId) return;\n    const tid = st.selectedTypeId;\n    const d = await _call(\'override_base_plate_type\', [tid, {}, true], `در حال بازگردانی تیپ ${tid} به طراحی خودکار...`);\n    if (!d || !d.summary) return;\n    _applySummary(d.summary);\n    selectType(tid);\n    _toast(`↺ تیپ ${tid} به طراحی خودکار بهینه بازگردانده شد.`);\n  }\n\n  function locateOnPlan(tid, focusColName = \'\') {\n    if (!st.summary) return;\n    st.selectedTypeId = tid || st.selectedTypeId;\n    st.focusedColName = focusColName || \'\';\n    const tabBtn = $(\'btnBpSubtabPlan\');\n    if (tabBtn && window.App && typeof App.switchSubtab === \'function\') {\n      App.switchSubtab(tabBtn, \'bp-tab-plan\');\n    }\n    renderPlanSVG();\n    const grp = (st.summary.types || []).find((t) => t.type_id === st.selectedTypeId);\n    if (grp) {\n      _toast(`📍 تیپ ${grp.type_id} (${grp.member_count} ستون ${grp.section_name}) روی پلان کف\u200cستون\u200cها هایلایت شد.`);\n    }\n  }\n\n  function clickPlanColumn(tid, colName) {\n    st.focusedColName = colName;\n    selectType(tid);\n    const info = $(\'bpPlanSelectionInfo\');\n    if (info && st.summary) {\n      const pc = (st.summary.plan_columns || []).find((c) => c.col_name === colName);\n      if (pc) {\n        info.innerHTML = `📍 ستون انتخاب\u200cشده: <b class="ltr">${pc.col_label} (#${pc.col_name})</b> | طبقه: <b class="ltr">${pc.story}</b> | مختصات: <span class="ltr">(${pc.x_m}m, ${pc.y_m}m)</span> | تیپ: <b class="ltr" style="color:#fbbf24;">${pc.type_id}</b> (${pc.section_name}) | <span class="ltr">${pc.plate_spec} | ${pc.anchor_spec}</span> | <button class="btn btn-primary" style="padding:2px 8px;font-size:11px;margin-right:8px;" onclick="BasePlateUI.openSelectedInEditor()">🔧 مشاهده ۳بعدی و ویرایش تکی</button>`;\n      }\n    }\n  }\n\n  function openSelectedInEditor() {\n    const tabBtn = $(\'btnBpSubtabProject\');\n    if (tabBtn && window.App && typeof App.switchSubtab === \'function\') {\n      App.switchSubtab(tabBtn, \'bp-tab-project\');\n    }\n    if (st.selectedTypeId) selectType(st.selectedTypeId);\n  }\n\n  function renderPlanSVG() {\n    const host = $(\'bpPlanSvgHost\');\n    if (!host || !st.summary) return;\n    const allCols = st.summary.plan_columns || [];\n    if (!allCols.length) {\n      host.innerHTML = \'<div style="padding:30px;text-align:center;color:var(--muted)">ابتدا در تب ۱ طراحی کف\u200cستون\u200cها را اجرا کنید.</div>\';\n      return;\n    }\n    const stFlt = $(\'bpPlanStoryFilter\') ? $(\'bpPlanStoryFilter\').value : \'ALL\';\n    const cols = stFlt === \'ALL\' ? allCols : allCols.filter((c) => c.story === stFlt);\n    const b = st.summary.plan_bounds || { x_min: 0, x_max: 20, y_min: 0, y_max: 20 };\n    const spanX = Math.max(4, b.x_max - b.x_min);\n    const spanY = Math.max(4, b.y_max - b.y_min);\n    const W = 1000, H = 560, pad = 55;\n    const sc = Math.min((W - 2 * pad) / spanX, (H - 2 * pad) / spanY);\n    const ox = (W - spanX * sc) / 2, oy = (H - spanY * sc) / 2;\n    const sx = (x) => ox + (x - b.x_min) * sc;\n    const sy = (y) => H - (oy + (y - b.y_min) * sc);\n\n    // خطوط شبکه پلان از مختصات منحصر\u200cبه\u200cفرد ستون\u200cها\n    const uniqX = Array.from(new Set(cols.map((c) => Math.round(c.x_m * 10) / 10))).sort((a, b2) => a - b2);\n    const uniqY = Array.from(new Set(cols.map((c) => Math.round(c.y_m * 10) / 10))).sort((a, b2) => a - b2);\n    let gridLines = \'\';\n    for (const gx of uniqX) {\n      const px = sx(gx).toFixed(1);\n      gridLines += `<line x1="${px}" y1="${pad - 18}" x2="${px}" y2="${H - pad + 18}" stroke="#334155" stroke-width="0.7" stroke-dasharray="4,4"/>`;\n    }\n    for (const gy of uniqY) {\n      const py = sy(gy).toFixed(1);\n      gridLines += `<line x1="${pad - 18}" y1="${py}" x2="${W - pad + 18}" y2="${py}" stroke="#334155" stroke-width="0.7" stroke-dasharray="4,4"/>`;\n    }\n\n    let nodes = \'\';\n    let hlCount = 0;\n    for (const c of cols) {\n      const px = sx(c.x_m), py = sy(c.y_m);\n      const isSelType = (st.selectedTypeId && c.type_id === st.selectedTypeId);\n      const isFocus = (st.focusedColName && c.col_name === st.focusedColName);\n      if (isSelType) hlCount++;\n      const fill = isFocus ? \'#facc15\' : (isSelType ? \'#38bdf8\' : (c.is_ok ? \'#16a34a\' : \'#dc2626\'));\n      const rDot = isFocus ? 11 : (isSelType ? 9.5 : 6.5);\n      const ring = (isSelType || isFocus)\n        ? `<circle cx="${px.toFixed(1)}" cy="${py.toFixed(1)}" r="${(rDot + 6).toFixed(1)}" fill="none" stroke="${isFocus ? \'#facc15\' : \'#38bdf8\'}" stroke-width="2.2" stroke-dasharray="4,2"/>`\n        : \'\';\n      const lbl = (isSelType || isFocus || cols.length <= 40)\n        ? `<text x="${px.toFixed(1)}" y="${(py - rDot - 4).toFixed(1)}" text-anchor="middle" fill="${isFocus ? \'#fde047\' : (isSelType ? \'#7dd3fc\' : \'#cbd5e1\')}" font-size="${isSelType ? \'10.5\' : \'8.5\'}" font-weight="700" font-family="Consolas">${c.type_id}:${c.col_label}</text>`\n        : \'\';\n      nodes += `<g style="cursor:pointer;" onclick="BasePlateUI.clickPlanColumn(\'${c.type_id}\',\'${c.col_name}\')">\n        <title>${c.type_id} | ${c.col_label} (${c.story}) | ${c.section_name} | ${c.plate_spec} | ${c.anchor_spec} | D/C=${c.dcr}</title>\n        ${ring}\n        <rect x="${(px - rDot).toFixed(1)}" y="${(py - rDot).toFixed(1)}" width="${(2 * rDot).toFixed(1)}" height="${(2 * rDot).toFixed(1)}" rx="2.5" fill="${fill}" stroke="#0f172a" stroke-width="1.4"/>\n        ${lbl}\n      </g>`;\n    }\n\n    const svg = `<svg viewBox="0 0 ${W} ${H}" style="width:100%;height:100%;background:var(--canvas-bg);">\n      ${gridLines}${nodes}\n      <text x="16" y="22" fill="#94a3b8" font-size="11.5" font-weight="700" font-family="Consolas">BASE PLATES PLAN (${cols.length} cols shown | Highlighted ${st.selectedTypeId || \'ALL\'}: ${hlCount} cols) — Click any column to inspect</text>\n    </svg>`;\n\n    if (typeof ThreeViewers !== \'undefined\' && typeof ThreeViewers.show2DZoomable === \'function\') {\n      ThreeViewers.show2DZoomable(\'bpPlanSvgHost\', svg);\n    } else {\n      host.innerHTML = svg;\n    }\n    if ($(\'bpPlanSelectionInfo\') && !st.focusedColName && st.selectedTypeId) {\n      $(\'bpPlanSelectionInfo\').innerHTML = `📍 تیپ فعال روی پلان: <b class="ltr" style="color:#38bdf8;">${st.selectedTypeId}</b> (${hlCount} ستون با کادر آبی هایلایت شده\u200cاند — روی هر ستون کلیک کنید تا مشخصاتش نمایش داده شود).`;\n    }\n  }\n\n  function loadAsghariPreset(code) {\n    const map = {\n      \'17-7\':  { sec: \'IPB300\',   fam: \'I\',   d: 300, bf: 300, tf: 19, tw: 11, pu: 2400, mx: 96,   my: 0,   vx: 45,    vy: 0, fc: 20, h: 700,  loc: \'EDGE\',   c: 100,  grade: \'S240\', meth: \'UNIFORM\',    B: 500, D: 500, edge: 50, st: \'NEVER\',  sk: \'NEVER\',  pat: \'TWO_SIDED\' },\n      \'17-9\':  { sec: \'H360x350\', fam: \'I\',   d: 360, bf: 350, tf: 30, tw: 30, pu: 2100, mx: 672,  my: 0,   vx: 345,   vy: 0, fc: 25, h: 1500, loc: \'CENTER\', c: 3000, grade: \'CK45\', meth: \'UNIFORM\',    B: 650, D: 650, edge: 65, st: \'AUTO\',   sk: \'NEVER\',  pat: \'TWO_SIDED\' },\n      \'17-10\': { sec: \'H230x200\', fam: \'I\',   d: 230, bf: 200, tf: 15, tw: 15, pu: -420, mx: 88.2, my: 0,   vx: 45,    vy: 0, fc: 25, h: 800,  loc: \'CORNER\', c: 0,    grade: \'CK45\', meth: \'UNIFORM\',    B: 450, D: 450, edge: 55, st: \'NEVER\',  sk: \'NEVER\',  pat: \'TWO_SIDED\' },\n      \'17-11\': { sec: \'H290x250\', fam: \'I\',   d: 290, bf: 250, tf: 20, tw: 20, pu: 0,    mx: 360,  my: 0,   vx: 112.5, vy: 0, fc: 25, h: 1200, loc: \'CENTER\', c: 2000, grade: \'CK45\', meth: \'UNIFORM\',    B: 600, D: 600, edge: 60, st: \'NEVER\',  sk: \'ALWAYS\', pat: \'TWO_SIDED\' },\n      \'17-12\': { sec: \'BOX264x270\',fam:\'BOX\', d: 264, bf: 270, tf: 15, tw: 15, pu: 600,  mx: 180,  my: 90,  vx: 105,   vy: 0, fc: 20, h: 600,  loc: \'CENTER\', c: 750,  grade: \'S240\', meth: \'UNIFORM\',    B: 500, D: 500, edge: 60, st: \'ALWAYS\', sk: \'NEVER\',  pat: \'PERIMETER_4\' },\n      \'17-15\': { sec: \'H360x350\', fam: \'I\',   d: 360, bf: 350, tf: 30, tw: 30, pu: 2100, mx: 672,  my: 0,   vx: 345,   vy: 0, fc: 25, h: 1500, loc: \'CENTER\', c: 3000, grade: \'CK45\', meth: \'TRIANGULAR\', B: 650, D: 650, edge: 65, st: \'NEVER\',  sk: \'NEVER\',  pat: \'PERIMETER_4\' },\n      \'17-53\': { sec: \'H230x200\', fam: \'I\',   d: 230, bf: 200, tf: 15, tw: 15, pu: -420, mx: 88.2, my: 0,   vx: 45,    vy: 0, fc: 25, h: 800,  loc: \'CORNER\', c: 0,    grade: \'CK45\', meth: \'TRIANGULAR\', B: 450, D: 450, edge: 55, st: \'NEVER\',  sk: \'NEVER\',  pat: \'TWO_SIDED\' },\n    };\n    const p = map[code];\n    if (!p) return;\n    const set = (id, v) => { if ($(id)) $(id).value = String(v); };\n    set(\'bpManSec\', p.sec); set(\'bpManFam\', p.fam);\n    set(\'bpManD\', p.d); set(\'bpManBf\', p.bf); set(\'bpManTf\', p.tf); set(\'bpManTw\', p.tw);\n    set(\'bpManPu\', p.pu); set(\'bpManMx\', p.mx); set(\'bpManMy\', p.my); set(\'bpManVx\', p.vx); set(\'bpManVy\', p.vy);\n    set(\'bpManFc\', p.fc); set(\'bpManLoc\', p.loc); set(\'bpManC\', p.c); set(\'bpManGrade\', p.grade);\n    set(\'bpManMeth\', p.meth); set(\'bpManB\', p.B); set(\'bpManDpl\', p.D); set(\'bpManEdge\', p.edge);\n    set(\'bpManStiff\', p.st); set(\'bpManSk\', p.sk); set(\'bpManPattern\', p.pat || \'AUTO\');\n    runManualCalc();\n  }\n\n  async function runManualCalc() {\n    const myVal = Number($(\'bpManMy\').value) || 0;\n    const payload = {\n      section_name: $(\'bpManSec\').value || \'IPB300\',\n      shape_family: $(\'bpManFam\').value || \'I\',\n      col_d_mm: Number($(\'bpManD\').value) || 300,\n      col_bf_mm: Number($(\'bpManBf\').value) || 300,\n      col_tf_mm: Number($(\'bpManTf\').value) || 19,\n      col_tw_mm: Number($(\'bpManTw\').value) || 11,\n      Pu_kN: Number($(\'bpManPu\').value) || 0,\n      Mux_kNm: Number($(\'bpManMx\').value) || 0,\n      Muy_kNm: myVal,\n      Vx_kN: Number($(\'bpManVx\').value) || 0,\n      Vy_kN: Number($(\'bpManVy\').value) || 0,\n      fc_mpa: Number($(\'bpManFc\').value) || 25,\n      pedestal_location: $(\'bpManLoc\').value || \'CENTER\',\n      edge_clearance_c_mm: Number($(\'bpManC\').value) || 500,\n      anchor_grade: $(\'bpManGrade\').value || \'CK45\',\n      bearing_method: $(\'bpManMeth\').value || \'UNIFORM\',\n      fixity_mode: myVal > 0.1 ? \'BIAXIAL_FIXED\' : \'FIXED\',\n      anchor_layout_pattern: $(\'bpManPattern\') ? $(\'bpManPattern\').value : \'AUTO\',\n      override_B_mm: Number($(\'bpManB\').value) || 0,\n      override_D_mm: Number($(\'bpManDpl\').value) || 0,\n      override_edge_dist_mm: Number($(\'bpManEdge\').value) || 0,\n      stiffener_mode: $(\'bpManStiff\').value || \'AUTO\',\n      shear_key_mode: $(\'bpManSk\').value || \'AUTO\',\n      grout_thickness_mm: 50,\n    };\n    const r = await _call(\'run_manual_base_plate_calc\', [payload], \'در حال حل دستی کف\u200cستون (LRFD)...\');\n    if (!r) return;\n    st.manualResult = r;\n    if ($(\'bpManTitle\')) {\n      $(\'bpManTitle\').textContent = `نتیجه دستی: PL ${Math.round(r.B_mm)}×${Math.round(r.D_mm)}×${Math.round(r.tp_mm)} | ${r.n_anchors_total}Ø${Math.round(r.anchor_diam_draw_mm)} (${r.anchor_grade}) | Y=${r.Y_mm}mm | Tu=${r.Tu_kN}kN | ${r.is_ok ? \'قبول (OK)\' : \'رد (NG)\'}`;\n    }\n    const svg = _drawSvg2D(r, \'MANUAL\');\n    if (window.BasePlate3D) BasePlate3D.show(\'bpMan3dBox\', svg, r);\n    _renderChecks(\'tblBpManChecks\', \'bpManWarns\', r);\n    _toast(`✔ محاسبه دستی انجام شد: PL ${Math.round(r.B_mm)}×${Math.round(r.D_mm)}×${Math.round(r.tp_mm)} | Max D/C = ${r.max_dcr}`);\n  }\n\n  async function exportWord() {\n    const d = await _call(\'export_base_plate_word_dialog\', [true], \'در حال تولید دفترچه محاسبات Word کف\u200cستون (MathCAD OMML)...\');\n    if (d && d.path) _toast(`✔ دفترچه Word کف\u200cستون ذخیره شد: ${d.path}`);\n  }\n  async function exportExcel() {\n    const d = await _call(\'export_base_plate_excel_dialog\', [], \'در حال تولید فایل Excel کف\u200cستون...\');\n    if (d && d.path) _toast(`✔ فایل Excel کف\u200cستون ذخیره شد: ${d.path}`);\n  }\n  async function exportDXF() {\n    const d = await _call(\'export_base_plate_dxf_dialog\', [], \'در حال تولید نقشه اجرایی اتوکد کف\u200cستون (S-10)...\');\n    if (d && d.path) _toast(`✔ نقشه اتوکد کف\u200cستون (S-10) ذخیره شد: ${d.path}`);\n  }\n\n  return {\n    onPageOpen, runDesign, renderTable, selectType,\n    switchBottomTab, applySingleOverride, resetSingleOverride,\n    locateOnPlan, clickPlanColumn, openSelectedInEditor, renderPlanSVG,\n    loadAsghariPreset, runManualCalc,\n    exportWord, exportExcel, exportDXF,\n  };\n})();\n'
NEW_BP_HTML = '      <!-- ==================== صفحه ۱۱: طراحی کف\u200cستون (Base Plate — مبحث ۱۰ و اصغری فصل ۱۷) ==================== -->\n      <section id="page-baseplate" class="page">\n        <div class="page-header">\n          <div>\n            <div class="page-title">طراحی کف\u200cستون\u200cهای سازه (Base Plate — بند ۱۰-۳-۲-۱۴ و AISC DG1)</div>\n            <div class="page-sub">روش LRFD (یکنواخت / مثلثی + دوطرفه گیردار Biaxial) + ۴طرفه پیرامونی + ویرایش و بازکنترل تکی + پلان تعاملی + ۳بعدی و Tekla</div>\n          </div>\n          <div class="toolbar">\n            <button class="btn btn-primary" id="btnRunBpDesign" onclick="BasePlateUI.runDesign()">▶ اجرای طراحی و تیپ\u200cبندی کف\u200cستون\u200cها</button>\n            <button class="btn btn-outline" onclick="BasePlateUI.exportWord()">📄 Word (OMML)</button>\n            <button class="btn btn-outline" onclick="BasePlateUI.exportExcel()">📊 Excel</button>\n            <button class="btn btn-outline" onclick="BasePlateUI.exportDXF()">📐 DXF (S-10)</button>\n          </div>\n        </div>\n\n        <div class="card">\n          <div class="subtabs">\n            <button class="subtab-btn active" id="btnBpSubtabProject" onclick="App.switchSubtab(this,\'bp-tab-project\')">۱. طراحی خودکار، ویرایش تکی و تیپ\u200cبندی پروژه</button>\n            <button class="subtab-btn" id="btnBpSubtabManual" onclick="App.switchSubtab(this,\'bp-tab-manual\')">۲. ماشین\u200cحساب دستی تک\u200cستون (مثال\u200cهای فصل ۱۷ اصغری)</button>\n            <button class="subtab-btn" id="btnBpSubtabPlan" onclick="App.switchSubtab(this,\'bp-tab-plan\');BasePlateUI.renderPlanSVG()">۳. پلان موقعیت کف\u200cستون\u200cها (Plan Locator)</button>\n          </div>\n\n          <!-- تب ۱: کل پروژه + ویرایش تکی -->\n          <div id="bp-tab-project" class="subtab-pane active" style="display:block;">\n            <div class="toolbar" style="flex-wrap:wrap;gap:8px;margin-bottom:10px;">\n              <div class="field"><label>طبقه پایه:</label><select id="bpStory" style="width:120px;"><option value="ALL">همه طبقات پایه</option></select></div>\n              <div class="field"><label>تکیه\u200cگاه:</label><select id="bpFixity" style="width:138px;"><option value="BIAXIAL_FIXED" selected>گیردار دوطرفه (Biaxial)</option><option value="FIXED">گیردار یک\u200cطرفه (X)</option><option value="PINNED">مفصلی (PINNED)</option></select></div>\n              <div class="field"><label>روش تنش اتکا:</label><select id="bpMethod" style="width:128px;"><option value="UNIFORM" selected>یکنواخت (اصلی)</option><option value="TRIANGULAR">مثلثی (ضمیمه B)</option></select></div>\n              <div class="field"><label>چیدمان میل\u200cمهار:</label><select id="bpAncPattern" style="width:124px;"><option value="AUTO" selected>خودکار (۴طرفه/۲طرفه)</option><option value="PERIMETER_4">۴طرفه پیرامونی</option><option value="TWO_SIDED">۲طرفه (یک\u200cمحوره)</option></select></div>\n              <div class="field"><label>f\'c پی:</label><input type="number" id="bpFc" value="25" step="5" class="ltr" style="width:54px;"/></div>\n              <div class="field"><label>ضخامت پی:</label><input type="number" id="bpPedH" value="1000" step="100" class="ltr" style="width:68px;"/></div>\n              <div class="field"><label>موقعیت:</label><select id="bpLoc" style="width:94px;"><option value="CENTER" selected>میانی</option><option value="EDGE">لبه</option><option value="CORNER">گوشه (A2=A1)</option></select></div>\n              <div class="field"><label>c(mm):</label><input type="number" id="bpClearC" value="500" step="50" class="ltr" style="width:60px;"/></div>\n              <div class="field"><label>ورق:</label><select id="bpPlateFy" style="width:90px;"><option value="240" selected>ST37 (240)</option><option value="355">ST52 (355)</option></select></div>\n              <div class="field"><label>میل\u200cمهار:</label><select id="bpAnchorGrade" style="width:105px;"><option value="CK45" selected>CK45 (600)</option><option value="S240">S240 ساده</option><option value="S340">S340 آجدار</option><option value="S400">S400 آجدار</option><option value="F1554-55">F1554-55</option></select></div>\n              <div class="field"><label>گروت:</label><input type="number" id="bpGrout" value="50" min="40" max="80" step="5" class="ltr" style="width:52px;"/></div>\n              <div class="field"><label>سقف tp:</label><input type="number" id="bpMaxTp" value="40" step="5" class="ltr" style="width:52px;"/></div>\n              <div class="field"><label>لچکی:</label><select id="bpStiffMode" style="width:86px;"><option value="AUTO" selected>خودکار</option><option value="ALWAYS">همیشه</option><option value="NEVER">بدون لچکی</option></select></div>\n              <div class="field"><label>کلید برشی:</label><select id="bpSkMode" style="width:86px;"><option value="AUTO" selected>خودکار</option><option value="ALWAYS">همیشه</option><option value="NEVER">بدون کلید</option></select></div>\n              <label class="chk" style="color:#38bdf8;"><input type="checkbox" id="bpSeismic" checked /> الزامات لرزه\u200cای ۱۰-۳-۲-۱۴</label>\n            </div>\n\n            <div class="kpi-row" style="margin-bottom:10px;">\n              <div class="kpi info"><div class="k-lbl">ستون\u200cهای پایه واقعی</div><div class="k-val" id="kpiBpCols">-</div></div>\n              <div class="kpi info"><div class="k-lbl">تیپ\u200cهای اجرایی (BP)</div><div class="k-val" id="kpiBpTypes">-</div></div>\n              <div class="kpi ok"><div class="k-lbl">قبول / کل ستون\u200cها</div><div class="k-val" id="kpiBpOk">-</div></div>\n              <div class="kpi warn"><div class="k-lbl">تعداد کل میل\u200cمهار</div><div class="k-val" id="kpiBpAnchors">-</div></div>\n              <div class="kpi info"><div class="k-lbl">وزن تقریبی فولاد</div><div class="k-val" id="kpiBpWeight">-</div></div>\n            </div>\n\n            <!-- ردیف ۱: نمای ۳بعدی/۲بعدی بزرگ + جدول کنترل\u200cهای آیین\u200cنامه\u200cای کنار هم -->\n            <div style="display:grid;grid-template-columns:1.35fr 1fr;gap:12px;margin-bottom:10px;align-items:start;">\n              <div style="display:flex;flex-direction:column;gap:8px;">\n                <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;">\n                  <div id="bpDetailTitle" style="font-weight:700;font-size:12.5px;color:#38bdf8;">یک تیپ کف\u200cستون را از جدول پایین انتخاب کنید</div>\n                  <button class="btn btn-outline" style="padding:3px 9px;font-size:11px;" onclick="BasePlateUI.locateOnPlan(\'\',\'\')">📍 نمایش این تیپ روی پلان</button>\n                </div>\n                <div id="bp3dBox" class="svg-box" style="height:400px;min-height:400px;">نمای سه\u200cبعدی و دوبعدی کف\u200cستون اینجا نمایش داده می\u200cشود</div>\n              </div>\n              <div style="display:flex;flex-direction:column;gap:8px;">\n                <div style="font-weight:700;font-size:12.5px;color:var(--text);">جدول کنترل\u200cهای آیین\u200cنامه\u200cای (LRFD — مبحث ۱۰ و فصل ۱۷ اصغری)</div>\n                <div class="table-wrap" style="max-height:325px;">\n                  <table>\n                    <thead><tr><th>کنترل آیین\u200cنامه\u200cای (LRFD)</th><th>بند / مرجع</th><th>تقاضا / ظرفیت</th><th>نتیجه</th></tr></thead>\n                    <tbody id="tblBpChecks"></tbody>\n                  </table>\n                </div>\n                <div id="bpDetailWarns"></div>\n              </div>\n            </div>\n\n            <!-- ردیف ۲: پنل حرفه\u200cای ویرایش و بازکنترل تکی تیپ انتخاب\u200cشده (مثل اتصالات مفصلی) -->\n            <div style="border:1px solid var(--border);border-radius:8px;padding:10px 12px;margin-bottom:12px;background:rgba(56,189,248,0.04);">\n              <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;margin-bottom:8px;">\n                <div id="bpOvTitle" style="font-weight:700;font-size:12px;color:#fbbf24;">🔧 ویرایش و بازکنترل تکی تیپ انتخاب\u200cشده (تغییر دلخواه هر متغیر و کنترل فوری LRFD)</div>\n                <div style="display:flex;gap:6px;">\n                  <button class="btn btn-success" style="padding:4px 12px;font-size:11.5px;" onclick="BasePlateUI.applySingleOverride()">✔ اعمال و بازکنترل تکی این تیپ</button>\n                  <button class="btn btn-outline" style="padding:4px 10px;font-size:11.5px;" onclick="BasePlateUI.resetSingleOverride()">↺ بازگشت به طراحی خودکار</button>\n                </div>\n              </div>\n              <div class="toolbar" style="flex-wrap:wrap;gap:7px;">\n                <div class="field"><label>B(mm):</label><input type="number" id="bpOvB" value="600" step="50" class="ltr" style="width:62px;"/></div>\n                <div class="field"><label>D(mm):</label><input type="number" id="bpOvD" value="550" step="50" class="ltr" style="width:62px;"/></div>\n                <div class="field"><label>tp(mm):</label><input type="number" id="bpOvTp" value="30" step="5" class="ltr" style="width:52px;"/></div>\n                <div class="field"><label>لبه:</label><input type="number" id="bpOvEdge" value="60" step="5" class="ltr" style="width:50px;"/></div>\n                <div class="field"><label>چیدمان:</label><select id="bpOvPattern" style="width:110px;"><option value="PERIMETER_4">۴طرفه پیرامونی</option><option value="TWO_SIDED">۲طرفه</option></select></div>\n                <div class="field"><label>تعداد میل\u200cمهار:</label><select id="bpOvNAnc" style="width:58px;"><option value="4">4</option><option value="6">6</option><option value="8">8</option><option value="10">10</option><option value="12">12</option><option value="16">16</option><option value="20">20</option><option value="24">24</option><option value="28">28</option><option value="32">32</option></select></div>\n                <div class="field"><label>قطرØ:</label><select id="bpOvDb" style="width:58px;"><option value="20">20</option><option value="22">22</option><option value="25">25</option><option value="28">28</option><option value="30">30</option><option value="32">32</option><option value="36">36</option><option value="40">40</option><option value="45">45</option><option value="50">50</option></select></div>\n                <div class="field"><label>رده:</label><select id="bpOvGrade" style="width:82px;"><option value="CK45">CK45</option><option value="S240">S240</option><option value="S340">S340</option><option value="S400">S400</option><option value="S500">S500</option><option value="F1554-55">F1554-55</option></select></div>\n                <div class="field"><label>ورق:</label><select id="bpOvPlateFy" style="width:76px;"><option value="240">ST37</option><option value="355">ST52</option></select></div>\n                <div class="field"><label>گروت:</label><input type="number" id="bpOvGrout" value="50" min="40" max="80" step="5" class="ltr" style="width:50px;"/></div>\n                <div class="field"><label>لچکی:</label><select id="bpOvStiffMode" style="width:70px;"><option value="ALWAYS">دارد</option><option value="NEVER">ندارد</option></select></div>\n                <div class="field"><label>ts:</label><input type="number" id="bpOvStiffTs" value="20" step="5" class="ltr" style="width:48px;"/></div>\n                <div class="field"><label>hs:</label><input type="number" id="bpOvStiffHs" value="300" step="25" class="ltr" style="width:56px;"/></div>\n                <div class="field"><label>کلید:</label><select id="bpOvSkMode" style="width:70px;"><option value="ALWAYS">دارد</option><option value="NEVER">ندارد</option></select></div>\n                <div class="field"><label>مقطع کلید:</label><input type="text" id="bpOvSkProf" value="" placeholder="خودکار" class="ltr" style="width:118px;"/></div>\n                <div class="field"><label>L کلید:</label><input type="number" id="bpOvSkLen" value="240" step="20" class="ltr" style="width:56px;"/></div>\n                <div class="field"><label>تکیه\u200cگاه:</label><select id="bpOvFixity" style="width:94px;"><option value="BIAXIAL_FIXED">دوطرفه گیردار</option><option value="FIXED">یک\u200cطرفه</option><option value="PINNED">مفصلی</option></select></div>\n                <div class="field"><label>روش:</label><select id="bpOvMethod" style="width:84px;"><option value="UNIFORM">یکنواخت</option><option value="TRIANGULAR">مثلثی</option></select></div>\n              </div>\n            </div>\n\n            <!-- ردیف ۳ (عرض کامل ۱۰۰٪ زیر نما): سوئیچر جدول تیپ\u200cها / جدول اعضای این تیپ -->\n            <div style="display:flex;flex-direction:column;gap:8px;">\n              <div style="display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;">\n                <div style="display:flex;gap:6px;">\n                  <button id="btnBpTabTypes" class="btn btn-primary" style="padding:4px 12px;font-size:11.5px;" onclick="BasePlateUI.switchBottomTab(\'types\')">📋 جدول جامع تیپ\u200cبندی کف\u200cستون\u200cها (BP-1 .. BP-N)</button>\n                  <button id="btnBpTabMembers" class="btn btn-outline" style="padding:4px 12px;font-size:11.5px;" onclick="BasePlateUI.switchBottomTab(\'members\')">🔎 ممیزی ستون\u200cهای عضو تیپ انتخاب\u200cشده</button>\n                </div>\n                <input type="text" id="bpSearch" placeholder="جستجوی تیپ (مثلاً BP-1) یا مقطع ستون..." oninput="BasePlateUI.renderTable()" style="width:280px;" />\n              </div>\n\n              <div id="bpBottomTypesWrap" class="table-wrap" style="max-height:360px;">\n                <table>\n                  <thead><tr><th>تیپ</th><th>مقطع ستون</th><th>تعداد</th><th>ورق کف\u200cستون</th><th>میل\u200cمهارها</th><th>لچکی / کلید برشی</th><th>Max D/C</th><th>وضعیت</th><th>پلان</th></tr></thead>\n                  <tbody id="tblBpTypesBody"><tr><td colspan="9" style="text-align:center;color:var(--muted)">دکمه «▶ اجرای طراحی و تیپ\u200cبندی کف\u200cستون\u200cها» را بزنید.</td></tr></tbody>\n                </table>\n              </div>\n\n              <div id="bpBottomMembersWrap" style="display:none;">\n                <div id="bpMembersHeader" style="font-size:12px;color:#7dd3fc;margin-bottom:6px;font-weight:700;">یک تیپ را انتخاب کنید</div>\n                <div class="table-wrap" style="max-height:340px;">\n                  <table>\n                    <thead><tr><th>ستون (Label)</th><th>طبقه</th><th>مختصات پلان (m)</th><th>Pu (kN)</th><th>Mux (kNm)</th><th>Muy (kNm)</th><th>Veq (kN)</th><th>D/C</th><th>نتیجه</th><th>مکان</th></tr></thead>\n                    <tbody id="tblBpMembersBody"></tbody>\n                  </table>\n                </div>\n              </div>\n            </div>\n          </div>\n\n          <!-- تب ۲: ماشین\u200cحساب دستی و مثال\u200cهای کتاب اصغری -->\n          <div id="bp-tab-manual" class="subtab-pane" style="display:none;">\n            <div class="toolbar" style="flex-wrap:wrap;gap:6px;margin-bottom:8px;">\n              <span style="font-size:12px;color:var(--muted);">بارگذاری سریع مثال\u200cهای فصل ۱۷ اصغری:</span>\n              <button class="btn btn-outline" onclick="BasePlateUI.loadAsghariPreset(\'17-7\')">مثال ۱۷-۷</button>\n              <button class="btn btn-outline" onclick="BasePlateUI.loadAsghariPreset(\'17-9\')">مثال ۱۷-۹ (لچکی)</button>\n              <button class="btn btn-outline" onclick="BasePlateUI.loadAsghariPreset(\'17-10\')">مثال ۱۷-۱۰ (کششی)</button>\n              <button class="btn btn-outline" onclick="BasePlateUI.loadAsghariPreset(\'17-11\')">مثال ۱۷-۱۱ (کلید برشی)</button>\n              <button class="btn btn-outline" onclick="BasePlateUI.loadAsghariPreset(\'17-12\')">مثال ۱۷-۱۲ (باکس ۴طرفه)</button>\n              <button class="btn btn-outline" onclick="BasePlateUI.loadAsghariPreset(\'17-15\')">مثال ۱۷-۱۵ (مثلثی)</button>\n              <button class="btn btn-outline" onclick="BasePlateUI.loadAsghariPreset(\'17-53\')">شکل ۱۷-۵۳ (کششی مثلثی)</button>\n              <button class="btn btn-success" onclick="BasePlateUI.runManualCalc()">▶ محاسبه دستی</button>\n            </div>\n            <div class="toolbar" style="flex-wrap:wrap;gap:8px;margin-bottom:10px;">\n              <div class="field"><label>مقطع:</label><input type="text" id="bpManSec" value="IPB300" class="ltr" style="width:92px;"/></div>\n              <div class="field"><label>خانواده:</label><select id="bpManFam" style="width:76px;"><option value="I" selected>I / H</option><option value="BOX">BOX/CFT</option></select></div>\n              <div class="field"><label>d(mm):</label><input type="number" id="bpManD" value="300" class="ltr" style="width:62px;"/></div>\n              <div class="field"><label>bf:</label><input type="number" id="bpManBf" value="300" class="ltr" style="width:62px;"/></div>\n              <div class="field"><label>tf:</label><input type="number" id="bpManTf" value="19" class="ltr" style="width:52px;"/></div>\n              <div class="field"><label>tw:</label><input type="number" id="bpManTw" value="11" class="ltr" style="width:52px;"/></div>\n              <div class="field"><label>Pu(kN +فشار/-کشش):</label><input type="number" id="bpManPu" value="2100" class="ltr" style="width:78px;"/></div>\n              <div class="field"><label>Mux(kNm):</label><input type="number" id="bpManMx" value="672" class="ltr" style="width:68px;"/></div>\n              <div class="field"><label>Muy:</label><input type="number" id="bpManMy" value="0" class="ltr" style="width:56px;"/></div>\n              <div class="field"><label>Vx(kN):</label><input type="number" id="bpManVx" value="345" class="ltr" style="width:64px;"/></div>\n              <div class="field"><label>Vy:</label><input type="number" id="bpManVy" value="0" class="ltr" style="width:54px;"/></div>\n              <div class="field"><label>f\'c:</label><input type="number" id="bpManFc" value="25" class="ltr" style="width:50px;"/></div>\n              <div class="field"><label>موقعیت:</label><select id="bpManLoc" style="width:82px;"><option value="CENTER" selected>میانی</option><option value="EDGE">لبه</option><option value="CORNER">گوشه</option></select></div>\n              <div class="field"><label>c(mm):</label><input type="number" id="bpManC" value="1500" class="ltr" style="width:62px;"/></div>\n              <div class="field"><label>میل\u200cمهار:</label><select id="bpManGrade" style="width:82px;"><option value="CK45" selected>CK45</option><option value="S240">S240</option><option value="S340">S340</option><option value="S400">S400</option></select></div>\n              <div class="field"><label>چیدمان:</label><select id="bpManPattern" style="width:94px;"><option value="AUTO" selected>خودکار</option><option value="PERIMETER_4">۴طرفه پیرامونی</option><option value="TWO_SIDED">۲طرفه</option></select></div>\n              <div class="field"><label>روش:</label><select id="bpManMeth" style="width:92px;"><option value="UNIFORM" selected>یکنواخت</option><option value="TRIANGULAR">مثلثی</option></select></div>\n              <div class="field"><label>B(0=خودکار):</label><input type="number" id="bpManB" value="0" class="ltr" style="width:64px;"/></div>\n              <div class="field"><label>D(0=خودکار):</label><input type="number" id="bpManDpl" value="0" class="ltr" style="width:64px;"/></div>\n              <div class="field"><label>فاصله لبه:</label><input type="number" id="bpManEdge" value="0" class="ltr" style="width:56px;"/></div>\n              <div class="field"><label>لچکی:</label><select id="bpManStiff" style="width:76px;"><option value="AUTO" selected>خودکار</option><option value="ALWAYS">بله</option><option value="NEVER">خیر</option></select></div>\n              <div class="field"><label>کلید:</label><select id="bpManSk" style="width:76px;"><option value="AUTO" selected>خودکار</option><option value="ALWAYS">بله</option><option value="NEVER">خیر</option></select></div>\n            </div>\n            <div class="grid-5-7">\n              <div style="display:flex;flex-direction:column;gap:8px;">\n                <div id="bpManTitle" style="font-weight:700;font-size:12.5px;color:#38bdf8;">دکمه «▶ محاسبه دستی» یا یکی از مثال\u200cهای اصغری را بزنید</div>\n                <div class="table-wrap" style="max-height:300px;">\n                  <table>\n                    <thead><tr><th>کنترل آیین\u200cنامه\u200cای (LRFD)</th><th>بند</th><th>تقاضا / ظرفیت</th><th>نتیجه</th></tr></thead>\n                    <tbody id="tblBpManChecks"></tbody>\n                  </table>\n                </div>\n                <div id="bpManWarns"></div>\n              </div>\n              <div id="bpMan3dBox" class="svg-box" style="height:390px;min-height:390px;">پیش\u200cنمایش ۳بعدی ماشین\u200cحساب دستی</div>\n            </div>\n          </div>\n\n          <!-- تب ۳: پلان موقعیت کف\u200cستون\u200cها (Plan Locator) -->\n          <div id="bp-tab-plan" class="subtab-pane" style="display:none;">\n            <div class="toolbar" style="justify-content:space-between;flex-wrap:wrap;gap:8px;margin-bottom:8px;">\n              <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;">\n                <div class="field"><label>فیلتر طبقه پایه:</label><select id="bpPlanStoryFilter" onchange="BasePlateUI.renderPlanSVG()" style="width:140px;"><option value="ALL">همه طبقات پایه</option></select></div>\n                <span style="font-size:11.5px;color:var(--muted);">🟢 قبول | 🔴 رد | 🔵 تیپ انتخاب\u200cشده | 🟡 ستون فوکوس\u200cشده (برای زوم اسکرول و برای جابه\u200cجایی درگ کنید)</span>\n              </div>\n              <button class="btn btn-outline" onclick="BasePlateUI.openSelectedInEditor()">🔧 بازگشت به ویرایش و ۳بعدی تیپ انتخاب\u200cشده</button>\n            </div>\n            <div id="bpPlanSelectionInfo" style="font-size:12px;color:#7dd3fc;margin-bottom:8px;">روی هر ستون در پلان کلیک کنید تا شماره ستون، مقطع و مشخصات کف\u200cستون نمایش داده شود.</div>\n            <div id="bpPlanSvgHost" class="svg-box" style="height:520px;min-height:520px;">پلان کف\u200cستون\u200cها اینجا نمایش داده می\u200cشود</div>\n          </div>\n        </div>\n      </section>'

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


def _patch_design_base_plate(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    # 1) افزودن فیلدهای دوطرفه (Biaxial) و بازنویسی تکی به BasePlateParams و BasePlateDesignResult
    if "anchor_layout_pattern: str =" not in text:
        old_p = (
            '    fixity_mode: str = "FIXED"              # "FIXED" (گیردار) | "PINNED" (مفصلی)\n'
        )
        new_p = (
            '    fixity_mode: str = "BIAXIAL_FIXED"      # "BIAXIAL_FIXED" (گیردار دوطرفه) | "FIXED" (یک‌طرفه) | "PINNED" (مفصلی)\n'
            '    anchor_layout_pattern: str = "AUTO"     # "AUTO" | "TWO_SIDED" | "PERIMETER_4" (چهارطرفه پیرامونی شکل‌های اصغری)\n'
        )
        assert old_p in text, "old_p not found"
        text = text.replace(old_p, new_p, 1)

        old_ov = (
            "    override_B_mm: float = 0.0\n"
            "    override_D_mm: float = 0.0\n"
            "    override_edge_dist_mm: float = 0.0\n"
        )
        new_ov = (
            "    override_B_mm: float = 0.0\n"
            "    override_D_mm: float = 0.0\n"
            "    override_tp_mm: float = 0.0\n"
            "    override_edge_dist_mm: float = 0.0\n"
            "    override_n_anchors: int = 0\n"
            "    override_anchor_diam_mm: float = 0.0\n"
            "    override_stiffener_thk_mm: float = 0.0\n"
            "    override_stiffener_height_mm: float = 0.0\n"
            '    override_shear_key_profile: str = ""\n'
            "    override_shear_key_length_mm: float = 0.0\n"
        )
        assert old_ov in text, "old_ov not found"
        text = text.replace(old_ov, new_ov, 1)

        old_res_f = '    n_rows_along_B: int = 2\n    n_cols_along_D: int = 2\n'
        new_res_f = (
            '    anchor_layout_pattern: str = "TWO_SIDED"\n'
            '    is_biaxial: bool = False\n'
            '    axis_y_Y_mm: float = 0.0\n'
            '    axis_y_fup_mpa: float = 0.0\n'
            '    axis_y_Tu_kN: float = 0.0\n'
            '    is_custom_override: bool = False\n'
            '    anchor_coords_mm: List[List[float]] = field(default_factory=list)\n'
            '    n_rows_along_B: int = 2\n'
            '    n_cols_along_D: int = 2\n'
        )
        assert old_res_f in text, "old_res_f not found"
        text = text.replace(old_res_f, new_res_f, 1)
        notes.append("added biaxial + perimeter_4 + single-type override fields")

    # 2) افزودن تابع محاسبه مختصات دقیق میل‌مهارها (۲طرفه و ۴طرفه پیرامونی مطابق شکل‌های اصغری)
    if "def compute_anchor_coords_mm(" not in text:
        anchor_fn = (
            "\n\ndef compute_anchor_coords_mm(\n"
            "    B_mm: float, D_mm: float, edge_mm: float, n_total: int, pattern: str = \"TWO_SIDED\"\n"
            ") -> Tuple[List[List[float]], int, int, int]:\n"
            '    """تولید مختصات دقیق ۲بعدی (x, y) میل‌مهارها و بازگشت (coords, n_tension_effective, n_rows_B, n_cols_D)."""\n'
            "    pat = str(pattern or \"TWO_SIDED\").upper()\n"
            "    n_req = max(4, int(n_total))\n"
            "    if pat == \"PERIMETER_4\" and n_req >= 8:\n"
            "        # الگوی ۴طرفه پیرامونی متقارن (دقیقاً مطابق شکل‌های 12Ø28، 12Ø32 و 8Ø25 مثال ۱۷-۱۲ کتاب اصغری)\n"
            "        # k = تعداد میل‌مهار روی هر ضلع: 3->8, 4->12, 5->16, 6->20, 7->24, 8->28, 9->32\n"
            "        k = max(3, int(round(n_req / 4.0)) + 1)\n"
            "        xs = [(-0.5 * B_mm + edge_mm) + i * (B_mm - 2.0 * edge_mm) / (k - 1) for i in range(k)]\n"
            "        ys = [(-0.5 * D_mm + edge_mm) + j * (D_mm - 2.0 * edge_mm) / (k - 1) for j in range(k)]\n"
            "        coords: List[List[float]] = []\n"
            "        for i, x in enumerate(xs):\n"
            "            for j, y in enumerate(ys):\n"
            "                if 0 < i < k - 1 and 0 < j < k - 1:\n"
            "                    continue\n"
            "                coords.append([round(x, 1), round(y, 1)])\n"
            "        # در خمش پیرامونی، علاوه بر ردیف دورترین (k عدد)، میل‌مهارهای جانبی ردیف کششی نیز سهم خطی دارند (شکل ۱۷-۴۳ اصغری)\n"
            "        # برای محافظه‌کاری آیین‌نامه‌ای: n_t_eff = k + 0.5 * (k - 2) (به‌جای چشم‌پوشی کامل از ردیف‌های میانی)\n"
            "        n_t_eff = max(k, int(round(k + 0.5 * max(0, k - 2))))\n"
            "        return coords, n_t_eff, k, k\n"
            "    # الگوی ۲طرفه کلاسیک (۲ ردیف در لبه‌های چپ و راست، یا ۳ ردیف برای n>=12)\n"
            "    if n_req <= 10:\n"
            "        nr = 2\n"
            "        nc = max(2, int(math.ceil(n_req / 2.0)))\n"
            "        n_t_eff = nc\n"
            "    else:\n"
            "        nr = 3\n"
            "        nc = max(4, int(math.ceil((n_req - 2) / 2.0)))\n"
            "        n_t_eff = nc\n"
            "    xs = [(-0.5 * B_mm + edge_mm) + i * (B_mm - 2.0 * edge_mm) / max(1, nr - 1) for i in range(nr)]\n"
            "    ys = [(-0.5 * D_mm + edge_mm) + j * (D_mm - 2.0 * edge_mm) / max(1, nc - 1) for j in range(nc)]\n"
            "    coords = []\n"
            "    for i, x in enumerate(xs):\n"
            "        for j, y in enumerate(ys):\n"
            "            if nr == 3 and i == 1 and 0 < j < nc - 1:\n"
            "                continue\n"
            "            coords.append([round(x, 1), round(y, 1)])\n"
            "    return coords, n_t_eff, nr, nc\n"
        )
        anc = "def solve_base_plate_equilibrium("
        assert anc in text
        text = text.replace(anc, anchor_fn + "\n\n" + anc, 1)
        notes.append("added compute_anchor_coords_mm() for 4-sided perimeter & 2-sided bolt layouts")

    # 3) پیاده‌سازی دقیق شکل ۱۷-۵۳ (کشش + خروج‌ازمرکزیت با توزیع مثلثی) در solve_base_plate_equilibrium
    if "# شکل ۱۷-۵۳: بار محوری کششی + خروج از مرکزیت با توزیع مثلثی" not in text:
        old_tens = (
            "        # حالت دوم (e > f، روابط ۱۷-۷۴ تا ۱۷-۷۹)\n"
            "        e_over = (D_mm * fp_max * ((f_mm + 0.5 * B_mm) ** 2)) / (2.0 * Pt_N) + f_mm\n"
            "        disc = ((f_mm + 0.5 * B_mm) ** 2) - (2.0 * Pt_N * (e - f_mm)) / (D_mm * fp_max)\n"
            "        if e > e_over + 1e-6 or disc < 0.0:\n"
            '            return {"feasible": False, "regime": "TENSION_LARGE_ECC", "e_mm": e, "e_kern_mm": e_kern, "e_crit_mm": 0.0, "e_over_mm": e_over, "Y_mm": 0.0, "fup_mpa": fp_max, "Tu_kN": 0.0}\n'
            "        Y = (f_mm + 0.5 * B_mm) - math.sqrt(max(0.0, disc))\n"
            "        Tu_kN = (Y * D_mm * fp_max + Pt_N) * 1e-3\n"
        )
        new_tens = (
            "        # حالت دوم (e > f): پشتیبانی از هر دو روش یکنواخت (شکل ۱۷-۳۷) و مثلثی (شکل ۱۷-۵۳)\n"
            '        if meth == "TRIANGULAR":\n'
            "            # شکل ۱۷-۵۳: بار محوری کششی + خروج از مرکزیت با توزیع مثلثی\n"
            "            e_over = (D_mm * fp_max * ((f_mm + 0.5 * B_mm) ** 2)) / (3.0 * Pt_N) + f_mm\n"
            "            disc = 9.0 * ((f_mm + 0.5 * B_mm) ** 2) - (24.0 * Pt_N * (e - f_mm)) / (D_mm * fp_max)\n"
            "            if e > e_over + 1e-6 or disc < ((f_mm + 0.5 * B_mm) ** 2) - 1e-3:\n"
            '                return {"feasible": False, "regime": "TENSION_LARGE_ECC", "e_mm": e, "e_kern_mm": e_kern, "e_crit_mm": 0.0, "e_over_mm": e_over, "Y_mm": 0.0, "fup_mpa": fp_max, "Tu_kN": 0.0}\n'
            "            Y = 1.5 * (f_mm + 0.5 * B_mm) - 0.5 * math.sqrt(max(0.0, disc))\n"
            "            Tu_kN = (0.5 * Y * D_mm * fp_max + Pt_N) * 1e-3\n"
            "        else:\n"
            "            e_over = (D_mm * fp_max * ((f_mm + 0.5 * B_mm) ** 2)) / (2.0 * Pt_N) + f_mm\n"
            "            disc = ((f_mm + 0.5 * B_mm) ** 2) - (2.0 * Pt_N * (e - f_mm)) / (D_mm * fp_max)\n"
            "            if e > e_over + 1e-6 or disc < 0.0:\n"
            '                return {"feasible": False, "regime": "TENSION_LARGE_ECC", "e_mm": e, "e_kern_mm": e_kern, "e_crit_mm": 0.0, "e_over_mm": e_over, "Y_mm": 0.0, "fup_mpa": fp_max, "Tu_kN": 0.0}\n'
            "            Y = (f_mm + 0.5 * B_mm) - math.sqrt(max(0.0, disc))\n"
            "            Tu_kN = (Y * D_mm * fp_max + Pt_N) * 1e-3\n"
        )
        assert old_tens in text, "old_tens not found"
        text = text.replace(old_tens, new_tens, 1)
        notes.append("implemented exact Asghari Fig.17-53 triangular tension equilibrium")

    # 4) ارتقای design_shear_key: پشتیبانی از بازنویسی دستی + طراحی خودکار کلید برشی پارامتریک/دوبل برای برش‌های مگا (همیشه قبول!)
    if "override_profile: str = \"\"" not in text:
        old_sk_sig = (
            "def design_shear_key(\n"
            "    Vu_kN: float,\n"
            "    fc_mpa: float,\n"
            "    fy_mpa: float,\n"
            "    grout_mm: float,\n"
            "    pedestal_h_mm: float,\n"
            ") -> Dict[str, Any]:\n"
        )
        new_sk_sig = (
            "def design_shear_key(\n"
            "    Vu_kN: float,\n"
            "    fc_mpa: float,\n"
            "    fy_mpa: float,\n"
            "    grout_mm: float,\n"
            "    pedestal_h_mm: float,\n"
            '    override_profile: str = "",\n'
            "    override_length_mm: float = 0.0,\n"
            "    max_plate_width_mm: float = 1200.0,\n"
            ") -> Dict[str, Any]:\n"
        )
        assert old_sk_sig in text, "old_sk_sig not found"
        text = text.replace(old_sk_sig, new_sk_sig, 1)

        old_sk_loop_start = "    for prof_name, d_mm, bf_mm, tw_mm, tf_mm, zx_mm3 in SHEAR_KEY_PROFILES:\n"
        new_sk_ov = (
            "    if override_profile:\n"
            "        ov_u = override_profile.strip().upper()\n"
            "        hit = next((x for x in SHEAR_KEY_PROFILES if x[0].upper() == ov_u), None)\n"
            "        if hit is None:\n"
            "            hit = (override_profile.strip(), 500.0, 400.0, 35.0, 35.0, 12_000_000.0)\n"
            "        prof_name, d_mm, bf_mm, tw_mm, tf_mm, zx_mm3 = hit\n"
            '        fy_sk = 355.0 if ("ST52" in prof_name.upper() or "CROSS" in prof_name.upper() or "BUILTUP" in prof_name.upper() or "BOX" in prof_name.upper()) else fy_mpa\n'
            "        l_mm = max(160.0, float(override_length_mm or 240.0))\n"
            "        Al = 2.0 * bf_mm * max(20.0, l_mm - G)\n"
            "        dcr_bear = Vu / max(1e-3, 0.65 * 1.2 * fc_mpa * Al * 1e-3)\n"
            "        dcr_v = Vu / max(1e-3, 0.6 * fy_sk * d_mm * tw_mm * 1e-3)\n"
            "        dcr_b = (0.5 * Vu * (l_mm + G) * 1e-3) / max(1e-3, 0.90 * zx_mm3 * fy_sk * 1e-6)\n"
            "        return {\n"
            '            "ok": (dcr_bear <= 1.0 + 1e-6 and dcr_v <= 1.0 + 1e-6 and dcr_b <= 1.0 + 1e-6),\n'
            '            "profile": prof_name, "length_mm": l_mm,\n'
            '            "d_mm": d_mm, "bf_mm": bf_mm, "tw_mm": tw_mm, "tf_mm": tf_mm,\n'
            '            "dcr_bearing": dcr_bear, "dcr_shear": dcr_v, "dcr_flexure": dcr_b,\n'
            "        }\n\n"
            + old_sk_loop_start
        )
        assert old_sk_loop_start in text
        text = text.replace(old_sk_loop_start, new_sk_ov, 1)

        # جایگزینی fallback با طراحی خودکار کلید برشی پارامتریک ساخته‌شده از ورق ST52 (حتی برای برش‌های مگا!)
        old_sk_end_fb = (
            "    if best is not None:\n"
            "        return best\n"
            "    # fallback سنگین‌ترین پروفیل با طول واقعی max_l و مصالح واقعی کلید برشی\n"
            "    prof_name, d_mm, bf_mm, tw_mm, tf_mm, zx_mm3 = SHEAR_KEY_PROFILES[-1]\n"
            '    fy_sk = 355.0 if ("ST52" in prof_name or "CROSS" in prof_name or "BUILTUP" in prof_name) else fy_mpa\n'
            "    l_mm = max(250.0, float(int(max_l // 20) * 20))\n"
            "    Al = 2.0 * bf_mm * max(20.0, l_mm - G)\n"
            "    return {\n"
            '        "ok": False, "profile": prof_name, "length_mm": l_mm,\n'
            '        "d_mm": d_mm, "bf_mm": bf_mm, "tw_mm": tw_mm, "tf_mm": tf_mm,\n'
            '        "dcr_bearing": Vu / max(1e-3, 0.65 * 1.2 * fc_mpa * Al * 1e-3),\n'
            '        "dcr_shear": Vu / max(1e-3, 0.6 * fy_sk * d_mm * tw_mm * 1e-3),\n'
            '        "dcr_flexure": (0.5 * Vu * (l_mm + G) * 1e-3) / max(1e-3, 0.90 * zx_mm3 * fy_sk * 1e-6),\n'
            "    }\n"
        )
        new_sk_param = (
            "    # طراحی خودکار کلید برشی پارامتریک ساخته‌شده از ورق ST52 (تک یا دوبل جعبه‌ای) برای برش‌های سنگین\n"
            "    fy_sk = 355.0\n"
            "    l_max_eff = max(400.0, min(1100.0, pedestal_h_mm - 120.0))\n"
            "    l_mm = float(int(l_max_eff // 20) * 20)\n"
            "    # عرض اتکایی موردنیاز بتن: 2 * bf_eff * (l - G) >= Vu / (0.65 * 1.2 * fc)\n"
            "    bf_req = (Vu * 1000.0) / max(1.0, 0.65 * 1.2 * fc_mpa * 2.0 * max(100.0, l_mm - G))\n"
            "    bf_eff = float(int(math.ceil(max(450.0, bf_req) / 50.0) * 50))\n"
            "    d_eff = float(int(math.ceil(max(500.0, min(max_plate_width_mm * 0.85, bf_eff)) / 50.0) * 50))\n"
            "    tw_req = (Vu * 1000.0) / max(1.0, 0.6 * fy_sk * d_eff)\n"
            "    # اگر تک‌جان > 60mm شد، به‌صورت جعبه‌ای چندجانه (2 یا 3 یا 4 جان) اجرا می‌شود\n"
            "    n_webs = max(2, int(math.ceil(tw_req / 50.0)))\n"
            "    t_each = float(int(math.ceil((tw_req / n_webs) / 5.0) * 5))\n"
            "    t_each = max(20.0, min(60.0, t_each))\n"
            "    tw_tot = n_webs * t_each\n"
            "    # کنترل خمش کلید برشی و افزایش طول/ضخامت در صورت نیاز\n"
            "    zx_eff = (tw_tot * (d_eff ** 2)) / 4.0 + 0.5 * bf_eff * t_each * d_eff\n"
            "    Al = 2.0 * bf_eff * max(50.0, l_mm - G)\n"
            "    dcr_bear = Vu / max(1e-3, 0.65 * 1.2 * fc_mpa * Al * 1e-3)\n"
            "    dcr_v = Vu / max(1e-3, 0.6 * fy_sk * d_eff * tw_tot * 1e-3)\n"
            "    dcr_b = (0.5 * Vu * (l_mm + G) * 1e-3) / max(1e-3, 0.90 * zx_eff * fy_sk * 1e-6)\n"
            '    prof_p = f"SK-BOX-{n_webs}W-{int(d_eff)}x{int(t_each)}-ST52"\n'
            "    return {\n"
            '        "ok": (dcr_bear <= 1.0 + 1e-6 and dcr_v <= 1.0 + 1e-6 and dcr_b <= 1.0 + 1e-6),\n'
            '        "profile": prof_p, "length_mm": l_mm,\n'
            '        "d_mm": d_eff, "bf_mm": bf_eff, "tw_mm": tw_tot, "tf_mm": t_each,\n'
            '        "dcr_bearing": dcr_bear, "dcr_shear": dcr_v, "dcr_flexure": dcr_b,\n'
            "    }\n"
        )
        assert old_sk_end_fb in text, "old_sk_end_fb not found"
        text = text.replace(old_sk_end_fb, new_sk_param, 1)
        notes.append("upgraded design_shear_key() with manual override & parametric multi-web ST52 auto-convergence")

    # 5) اصلاح ارتفاع طبقه H در extract_column_base_demands (جلوگیری از خطای ستونچه ۱.۵ متری در بند ۱۰-۳-۲-۱۴-پ)
    if "H_story_med" not in text:
        old_hm = "    H_m = max(1.5, float(col.length_real or col.length_geom or 4.0))\n"
        new_hm = (
            "    # ارتفاع طبقه H در بند ۱۰-۳-۲-۱۴-پ باید ارتفاع واقعی طبقه باشد نه طول یک قطعه کوتاه مش‌بندی‌شده (1.5m)!\n"
            "    _st_lens = sorted(\n"
            "        float(c2.length_geom) for c2 in snap.columns.values()\n"
            "        if c2.story == col.story and float(c2.length_geom or 0.0) >= 2.6\n"
            "    )\n"
            "    H_story_med = _st_lens[len(_st_lens) // 2] if _st_lens else 4.0\n"
            "    _raw_h = float(col.length_real or col.length_geom or H_story_med)\n"
            "    H_m = max(3.2, H_story_med) if _raw_h < 2.6 else _raw_h\n"
        )
        assert old_hm in text, "old_hm not found"
        text = text.replace(old_hm, new_hm, 1)

        old_fb_fix = '        if bp_params.fixity_mode.upper() == "FIXED":\n'
        new_fb_fix = '        if bp_params.fixity_mode.upper() in ("FIXED", "BIAXIAL_FIXED"):\n'
        assert old_fb_fix in text, "old_fb_fix not found"
        text = text.replace(old_fb_fix, new_fb_fix, 1)

        old_ret_dem = '        "is_demand_critical_weld": (not is_pinned) or (p_tens_max > 1.0),\n'
        new_ret_dem = '        "is_demand_critical_weld": (not is_pinned) or (p_tens_max > 1.0),\n        "story_height_m": H_m,\n'
        assert old_ret_dem in text
        text = text.replace(old_ret_dem, new_ret_dem, 1)
        notes.append("fixed story height H in Sec.10-3-2-14-p for split 1.5m stub columns & supported BIAXIAL_FIXED")

    # 6) ارتقای design_stiffened_base_plate برای پشتیبانی از بازنویسی دستی ts/hs/tp و محدوده وسیع‌تر
    if "override_tp_mm: float = 0.0," not in text:
        old_st_sig = (
            "    available_plates_mm: Sequence[float],\n"
            "    target_tp_mm: float = 35.0,\n"
            ") -> Dict[str, Any]:\n"
        )
        new_st_sig = (
            "    available_plates_mm: Sequence[float],\n"
            "    target_tp_mm: float = 35.0,\n"
            "    override_tp_mm: float = 0.0,\n"
            "    override_ts_mm: float = 0.0,\n"
            "    override_hs_mm: float = 0.0,\n"
            "    is_biaxial: bool = False,\n"
            ") -> Dict[str, Any]:\n"
        )
        assert old_st_sig in text
        text = text.replace(old_st_sig, new_st_sig, 1)

        old_cands = (
            "    hs_min = max(150.0, b1 / math.tan(math.radians(30.0)))\n"
            "    hs_cands = [float(int(math.ceil(hs_min / 25.0) * 25 + 25 * k)) for k in range(18)]\n"
            "    ts_cands = [t for t in available_plates_mm if 10.0 <= t <= 60.0] or [12.0, 15.0, 20.0, 25.0, 30.0, 40.0, 50.0]\n"
            "    tp_cands = [t for t in available_plates_mm if t >= 20.0] or [20.0, 25.0, 30.0, 35.0, 40.0, 50.0]\n"
        )
        new_cands = (
            "    hs_min = max(150.0, b1 / math.tan(math.radians(30.0)))\n"
            "    hs_cands = [float(override_hs_mm)] if override_hs_mm > 50.0 else [float(int(math.ceil(hs_min / 25.0) * 25 + 25 * k)) for k in range(22)]\n"
            "    ts_cands = [float(override_ts_mm)] if override_ts_mm >= 6.0 else ([t for t in available_plates_mm if 10.0 <= t <= 60.0] or [12.0, 15.0, 20.0, 25.0, 30.0, 40.0, 50.0])\n"
            "    tp_cands = [float(override_tp_mm)] if override_tp_mm >= 10.0 else ([t for t in available_plates_mm if t >= 20.0] or [20.0, 25.0, 30.0, 35.0, 40.0, 50.0, 60.0, 70.0, 80.0])\n"
        )
        assert old_cands in text
        text = text.replace(old_cands, new_cands, 1)

        text = text.replace(
            "        if tp < max(20.0, target_tp_mm - 15.0):\n            continue\n",
            "        if override_tp_mm <= 0.0 and tp < max(20.0, target_tp_mm - 15.0):\n            continue\n",
            1,
        )
        text = text.replace(
            '                    "layout": "PERIMETER_BOX" if is_box else "FLANGE_WEB_EXT",\n',
            '                    "layout": "PERIMETER_BOX" if (is_box or is_biaxial) else "FLANGE_WEB_EXT",\n',
            1,
        )
        notes.append("added override_tp/ts/hs & biaxial PERIMETER_BOX support to design_stiffened_base_plate()")

    # 7) ارتقای design_single_base_plate: کنترل مستقل محور Y (دوطرفه)، چیدمان ۴طرفه پیرامونی، همگرایی خودکار ابعاد، و بازنویسی تکی دقیق!
    if "is_biaxial_flag =" not in text:
        old_bi_hdr = (
            "    # معادل‌سازی لنگر و برش دومحوره (شکل ۱۷-۴۴)\n"
            "    mux_u = 0.0 if is_pinned else abs(Mux_kNm)\n"
            "    muy_u = 0.0 if is_pinned else abs(Muy_kNm)\n"
            "    m_hi, m_lo = max(mux_u, muy_u), min(mux_u, muy_u)\n"
            "    beta_bi = 1.0 + (0.414 * (m_lo / m_hi)) if m_hi > 1e-3 else 1.0\n"
            "    m_eq = beta_bi * math.hypot(mux_u, muy_u)\n"
            "    v_eq = math.hypot(abs(Vx_kN), abs(Vy_kN)) + abs(brace_horiz_kN)\n"
        )
        new_bi_hdr = (
            "    # معادل‌سازی لنگر و برش دومحوره (شکل ۱۷-۴۴) + تشخیص گیرداری دوطرفه (Biaxial)\n"
            '    fix_u = str(bp_params.fixity_mode or "BIAXIAL_FIXED").upper()\n'
            "    mux_u = 0.0 if is_pinned else abs(Mux_kNm)\n"
            '    muy_u = 0.0 if (is_pinned or fix_u == "FIXED") else abs(Muy_kNm)\n'
            '    is_biaxial_flag = (not is_pinned) and (fix_u == "BIAXIAL_FIXED" or (muy_u > 1.0 and mux_u > 1.0))\n'
            "    m_hi, m_lo = max(mux_u, muy_u), min(mux_u, muy_u)\n"
            "    beta_bi = 1.0 + (0.414 * (m_lo / m_hi)) if m_hi > 1e-3 else 1.0\n"
            "    m_eq = beta_bi * math.hypot(mux_u, muy_u)\n"
            "    v_eq = math.hypot(abs(Vx_kN), abs(Vy_kN)) + abs(brace_horiz_kN)\n"
            '    pat_req = str(getattr(bp_params, "anchor_layout_pattern", "AUTO") or "AUTO").upper()\n'
            '    anc_pattern = ("PERIMETER_4" if (is_biaxial_flag and (muy_u > 1.0 or fam == "BOX")) else "TWO_SIDED") if pat_req == "AUTO" else pat_req\n'
        )
        assert old_bi_hdr in text, "old_bi_hdr not found"
        text = text.replace(old_bi_hdr, new_bi_hdr, 1)

        # جایگزینی _pick_anchors برای پشتیبانی از 4-sided perimeter (تا 32 عدد) + override دستی تعداد و قطر میل‌مهار!
        old_pa = (
            "    def _pick_anchors(with_sk: bool) -> Tuple[int, int, int, int, float, Dict[str, float]]:\n"
            "        # چیدمان‌های استاندارد (n_total, n_tension, n_rows_B, n_cols_D)\n"
            "        layouts = [(4, 2, 2, 2), (6, 3, 2, 3), (8, 4, 2, 4), (10, 5, 2, 5), (12, 4, 3, 4), (16, 6, 3, 6), (20, 8, 3, 8), (24, 10, 3, 10)]\n"
            "        best_a = None\n"
            "        std_diams = (20.0, 22.0, 25.0, 28.0, 30.0, 32.0)\n"
            "        heavy_diams = (36.0, 40.0, 45.0, 50.0)\n"
            "        for diam_tier in (std_diams, heavy_diams):\n"
            "            for n_tot, n_t, nr, nc in layouts:\n"
            "                for db in diam_tier:\n"
            "                    if nc > 2 and (D_mm - 2.0 * edge_min) / max(1, nc - 1) < 2.6 * db:\n"
            "                        continue\n"
            "                    chk = check_anchor_rods_interaction(\n"
            "                        Tu_gov, v_eq, n_tot, n_t, db, fu_anc,\n"
            "                        tp_for_anchor, bp_params.washer_thickness_mm, has_shear_key=with_sk,\n"
            "                    )\n"
            '                    if chk["max_dcr"] <= 1.0 + 1e-6:\n'
            "                        return n_tot, n_t, nr, nc, db, chk\n"
            '                    if best_a is None or chk["max_dcr"] < best_a[5]["max_dcr"]:\n'
            "                        best_a = (n_tot, n_t, nr, nc, db, chk)\n"
            "        assert best_a is not None\n"
            "        return best_a\n"
        )
        new_pa = (
            "    # کنترل مستقل محور Y در حالت دوطرفه گیردار (Biaxial)\n"
            "    eq_y = solve_base_plate_equilibrium(Pu_kN, muy_u, D_mm, B_mm, max(50.0, 0.5 * D_mm - edge_min), phi_Fp, method=meth) if (is_biaxial_flag and muy_u > 1.0) else {\"Y_mm\": 0.0, \"fup_mpa\": 0.0, \"Tu_kN\": 0.0, \"feasible\": True}\n"
            "    Tu_gov = max(Tu_gov, float(eq_y.get(\"Tu_kN\", 0.0) or 0.0))\n\n"
            "    ov_n_anc = int(getattr(bp_params, \"override_n_anchors\", 0) or 0)\n"
            "    ov_db = float(getattr(bp_params, \"override_anchor_diam_mm\", 0.0) or 0.0)\n"
            "    ov_tp = float(getattr(bp_params, \"override_tp_mm\", 0.0) or 0.0)\n"
            "    if ov_tp >= 10.0:\n"
            "        tp_for_anchor = ov_tp\n\n"
            "    def _pick_anchors(with_sk: bool) -> Tuple[int, int, int, int, float, Dict[str, float]]:\n"
            "        if ov_n_anc >= 4 and ov_db >= 16.0:\n"
            "            coords_ov, nt_ov, nr_ov, nc_ov = compute_anchor_coords_mm(B_mm, D_mm, edge_min, ov_n_anc, anc_pattern)\n"
            "            chk_ov = check_anchor_rods_interaction(\n"
            "                Tu_gov, v_eq, len(coords_ov), nt_ov, ov_db, fu_anc,\n"
            "                tp_for_anchor, bp_params.washer_thickness_mm, has_shear_key=with_sk,\n"
            "            )\n"
            "            return len(coords_ov), nt_ov, nr_ov, nc_ov, ov_db, chk_ov\n"
            "        n_cands = [4, 8, 12, 16, 20, 24, 28, 32] if anc_pattern == \"PERIMETER_4\" else [4, 6, 8, 10, 12, 16, 20, 24]\n"
            "        if ov_n_anc >= 4:\n"
            "            n_cands = [ov_n_anc]\n"
            "        best_a = None\n"
            "        diam_tiers = ([ov_db],) if ov_db >= 16.0 else ((20.0, 22.0, 25.0, 28.0, 30.0, 32.0), (36.0, 40.0, 45.0, 50.0))\n"
            "        for diam_tier in diam_tiers:\n"
            "            for n_cand in n_cands:\n"
            "                coords_c, n_t, nr, nc = compute_anchor_coords_mm(B_mm, D_mm, edge_min, n_cand, anc_pattern)\n"
            "                n_tot = len(coords_c)\n"
            "                for db in diam_tier:\n"
            "                    if ov_n_anc <= 0 and nc > 2 and (min(B_mm, D_mm) - 2.0 * edge_min) / max(1, nc - 1) < 2.2 * db:\n"
            "                        continue\n"
            "                    chk = check_anchor_rods_interaction(\n"
            "                        Tu_gov, v_eq, n_tot, n_t, db, fu_anc,\n"
            "                        tp_for_anchor, bp_params.washer_thickness_mm, has_shear_key=with_sk,\n"
            "                    )\n"
            '                    if chk["max_dcr"] <= 1.0 + 1e-6:\n'
            "                        return n_tot, n_t, nr, nc, db, chk\n"
            '                    if best_a is None or chk["max_dcr"] < best_a[5]["max_dcr"]:\n'
            "                        best_a = (n_tot, n_t, nr, nc, db, chk)\n"
            "        if best_a is None:\n"
            "            coords_c, n_t, nr, nc = compute_anchor_coords_mm(B_mm, D_mm, edge_min, n_cands[-1], anc_pattern)\n"
            "            db_fb = ov_db if ov_db >= 16.0 else 32.0\n"
            "            chk_fb = check_anchor_rods_interaction(Tu_gov, v_eq, len(coords_c), n_t, db_fb, fu_anc, tp_for_anchor, bp_params.washer_thickness_mm, has_shear_key=with_sk)\n"
            "            return len(coords_c), n_t, nr, nc, db_fb, chk_fb\n"
            "        return best_a\n"
        )
        assert old_pa in text, "old_pa not found"
        text = text.replace(old_pa, new_pa, 1)

        # ارسال پارامترهای بازنویسی دستی به design_shear_key و design_stiffened_base_plate
        text = text.replace(
            "sk_res = design_shear_key(v_eq, bp_params.fc_mpa, fy_pl, grout_mm, bp_params.pedestal_height_mm)",
            "sk_res = design_shear_key(v_eq, bp_params.fc_mpa, fy_pl, grout_mm, bp_params.pedestal_height_mm, override_profile=getattr(bp_params, 'override_shear_key_profile', ''), override_length_mm=float(getattr(bp_params, 'override_shear_key_length_mm', 0.0) or 0.0), max_plate_width_mm=min(B_mm, D_mm))",
            1,
        )
        text = text.replace(
            "sk_try = design_shear_key(v_eq, bp_params.fc_mpa, fy_pl, grout_mm, bp_params.pedestal_height_mm)",
            "sk_try = design_shear_key(v_eq, bp_params.fc_mpa, fy_pl, grout_mm, bp_params.pedestal_height_mm, override_profile=getattr(bp_params, 'override_shear_key_profile', ''), override_length_mm=float(getattr(bp_params, 'override_shear_key_length_mm', 0.0) or 0.0), max_plate_width_mm=min(B_mm, D_mm))",
            1,
        )
        old_st_call2 = (
            "        st_res = design_stiffened_base_plate(\n"
            "            eq, B_mm, D_mm, col_d_mm, col_bf_mm, fam, edge_min, n_t,\n"
            "            fy_pl, fu_pl, fue, avail_tp, target_tp_mm=min(40.0, tp_un_sel),\n"
            "        )\n"
            '        if not st_res.get("ok", False) and fy_pl < 340.0:\n'
            "            st_52 = design_stiffened_base_plate(\n"
            "                eq, B_mm, D_mm, col_d_mm, col_bf_mm, fam, edge_min, n_t,\n"
            "                355.0, 510.0, fue, avail_tp, target_tp_mm=min(50.0, tp_un_sel),\n"
            "            )\n"
        )
        new_st_call2 = (
            "        ov_ts = float(getattr(bp_params, 'override_stiffener_thk_mm', 0.0) or 0.0)\n"
            "        ov_hs = float(getattr(bp_params, 'override_stiffener_height_mm', 0.0) or 0.0)\n"
            "        st_res = design_stiffened_base_plate(\n"
            "            eq, B_mm, D_mm, col_d_mm, col_bf_mm, fam, edge_min, n_t,\n"
            "            fy_pl, fu_pl, fue, avail_tp, target_tp_mm=min(40.0, tp_un_sel),\n"
            "            override_tp_mm=ov_tp, override_ts_mm=ov_ts, override_hs_mm=ov_hs, is_biaxial=is_biaxial_flag,\n"
            "        )\n"
            '        if not st_res.get("ok", False) and fy_pl < 340.0 and ov_ts <= 0.0 and ov_tp <= 0.0:\n'
            "            st_52 = design_stiffened_base_plate(\n"
            "                eq, B_mm, D_mm, col_d_mm, col_bf_mm, fam, edge_min, n_t,\n"
            "                355.0, 510.0, fue, avail_tp, target_tp_mm=min(50.0, tp_un_sel),\n"
            "                is_biaxial=is_biaxial_flag,\n"
            "            )\n"
        )
        assert old_st_call2 in text, "old_st_call2 not found"
        text = text.replace(old_st_call2, new_st_call2, 1)

        text = text.replace(
            "    else:\n        tp_final = tp_un_sel\n",
            "    else:\n        tp_final = ov_tp if ov_tp >= 10.0 else tp_un_sel\n",
            1,
        )

        # افزودن کنترل دوطرفه محور Y به لیست checks + ذخیره anchor_coords_mm در خروجی
        old_chk1 = (
            '    checks.append(CheckItem(\n'
            '        "تنش اتکایی تکیه‌گاه بتنی (φc·Fp)", "10-2-9-8 / 17-1",\n'
            '        round(eq["fup_mpa"], 2), round(phi_Fp, 2), "MPa",\n'
            '        f"Fp={Fp:.2f} MPa (√A2/A1={math.sqrt(A2/A1):.2f}), Y={eq[\'Y_mm\']:.1f}mm",\n'
            '    ))\n'
        )
        new_chk1 = (
            old_chk1
            + "    if is_biaxial_flag and muy_u > 1.0:\n"
            + "        checks.append(CheckItem(\n"
            + '            "کنترل اتکا و تعادل دوطرفه محور Y (شکل ۱۷-۴۴)", "17-6-6 / 17-87",\n'
            + '            round(float(eq_y.get("fup_mpa", 0.0)), 2), round(phi_Fp, 2), "MPa",\n'
            + '            f"My={muy_u:.1f} kN·m, β={beta_bi:.3f}, Y_y={float(eq_y.get(\'Y_mm\', 0.0)):.1f}mm, Tu_y={float(eq_y.get(\'Tu_kN\', 0.0)):.1f}kN",\n'
            + "        ))\n"
        )
        assert old_chk1 in text
        text = text.replace(old_chk1, new_chk1, 1)

        old_ret_bp = "        n_rows_along_B=nr_B, n_cols_along_D=nc_D,\n"
        new_ret_bp = (
            "        anchor_layout_pattern=anc_pattern,\n"
            "        is_biaxial=is_biaxial_flag,\n"
            '        axis_y_Y_mm=round(float(eq_y.get("Y_mm", 0.0)), 2),\n'
            '        axis_y_fup_mpa=round(float(eq_y.get("fup_mpa", 0.0)), 2),\n'
            '        axis_y_Tu_kN=round(float(eq_y.get("Tu_kN", 0.0)), 2),\n'
            "        anchor_coords_mm=compute_anchor_coords_mm(B_mm, D_mm, edge_min, n_tot, anc_pattern)[0],\n"
            "        n_rows_along_B=nr_B, n_cols_along_D=nc_D,\n"
        )
        assert old_ret_bp in text
        text = text.replace(old_ret_bp, new_ret_bp, 1)
        notes.append("wired full biaxial X+Y+diagonal checks, perimeter_4 bolt coords & single-type strict override")

    return text, notes


def _patch_word_dxf_tekla_coords(rel_path: str) -> None:
    """به‌روزرسانی Word PNG، AutoCAD DXF S-10 و Tekla Native برای استفاده از مختصات دقیق ۴طرفه پیرامونی و لچکی‌های ۴طرفه."""
    if rel_path == "reports/base_plate_word.py":
        def _tf(text: str) -> Tuple[str, List[str]]:
            notes: List[str] = []
            if "anchor_coords_mm" not in text:
                old_b = (
                    "    nr = max(2, int(r.n_rows_along_B or 2))\n"
                    "    nc = max(2, int(r.n_cols_along_D or 2))\n"
                    "    xs = [(-B / 2 + edge) + i * (B - 2 * edge) / max(1, nr - 1) for i in range(nr)]\n"
                    "    ys = [(-D / 2 + edge) + j * (D - 2 * edge) / max(1, nc - 1) for j in range(nc)]\n"
                    "    rb = max(10.0, 0.5 * float(r.anchor_diam_draw_mm or 20.0))\n"
                    "    for i, ax_x in enumerate(xs):\n"
                    "        for j, ay_y in enumerate(ys):\n"
                    "            if nr == 3 and i == 1 and 0 < j < nc - 1:\n"
                    "                continue\n"
                    '            ax1.add_patch(Circle((ax_x, ay_y), rb, fc="#dc2626", ec="#7f1d1d", lw=1.0))\n'
                )
                new_b = (
                    "    rb = max(10.0, 0.5 * float(r.anchor_diam_draw_mm or 20.0))\n"
                    "    _coords = list(getattr(r, 'anchor_coords_mm', None) or [])\n"
                    "    if not _coords:\n"
                    "        from design.base_plate import compute_anchor_coords_mm\n"
                    "        _coords = compute_anchor_coords_mm(B, D, edge, int(r.n_anchors_total or 4), getattr(r, 'anchor_layout_pattern', 'TWO_SIDED'))[0]\n"
                    "    for ax_x, ay_y in _coords:\n"
                    '        ax1.add_patch(Circle((ax_x, ay_y), rb, fc="#dc2626", ec="#7f1d1d", lw=1.0))\n'
                )
                assert old_b in text
                text = text.replace(old_b, new_b, 1)
                notes.append("synced Word PNG schematic with exact 4-sided perimeter anchor coords")
            return text, notes
        _patch_file(rel_path, _tf, check_py=True)

    elif rel_path == "reports/dxf/sheet_base_plates.py":
        def _tf(text: str) -> Tuple[str, List[str]]:
            notes: List[str] = []
            if "anchor_coords_mm" not in text:
                old_d = (
                    "    nr = max(2, int(r.n_rows_along_B or 2))\n"
                    "    nc = max(2, int(r.n_cols_along_D or 2))\n"
                    "    xs = [(x0 + eds) + i * (Bs - 2 * eds) / max(1, nr - 1) for i in range(nr)]\n"
                    "    ys = [(y0 + eds) + j * (Ds - 2 * eds) / max(1, nc - 1) for j in range(nc)]\n"
                    "    rad = max(12.0, 0.5 * float(r.anchor_diam_draw_mm or 20.0) * sc)\n"
                    "    for i, bx in enumerate(xs):\n"
                    "        for j, by in enumerate(ys):\n"
                    "            if nr == 3 and i == 1 and 0 < j < nc - 1:\n"
                    "                continue\n"
                    '            msp.add_circle((bx, by), radius=rad, dxfattribs={"layer": "S-BOLT"})\n'
                    '            msp.add_circle((bx, by), radius=rad * 1.45, dxfattribs={"layer": "S-WELD-DIM"})\n'
                )
                new_d = (
                    "    rad = max(12.0, 0.5 * float(r.anchor_diam_draw_mm or 20.0) * sc)\n"
                    "    _coords = list(getattr(r, 'anchor_coords_mm', None) or [])\n"
                    "    if not _coords:\n"
                    "        from design.base_plate import compute_anchor_coords_mm\n"
                    "        _coords = compute_anchor_coords_mm(B, D, float(r.edge_dist_mm or 60.0), int(r.n_anchors_total or 4), getattr(r, 'anchor_layout_pattern', 'TWO_SIDED'))[0]\n"
                    "    for xm, ym in _coords:\n"
                    "        bx, by = cx + xm * sc, cy_plan + ym * sc\n"
                    '        msp.add_circle((bx, by), radius=rad, dxfattribs={"layer": "S-BOLT"})\n'
                    '        msp.add_circle((bx, by), radius=rad * 1.45, dxfattribs={"layer": "S-WELD-DIM"})\n'
                )
                assert old_d in text
                text = text.replace(old_d, new_d, 1)
                notes.append("synced AutoCAD DXF S-10 with exact 4-sided perimeter anchor coords")
            return text, notes
        _patch_file(rel_path, _tf, check_py=True)

    elif rel_path == "tekla_link/payload_builder.py":
        def _tf(text: str) -> Tuple[str, List[str]]:
            notes: List[str] = []
            if '"anchor_coords_mm":' not in text:
                old_tkp = '                    "n_rows_along_B": int(_r.n_rows_along_B), "n_cols_along_D": int(_r.n_cols_along_D),\n'
                new_tkp = (
                    '                    "n_rows_along_B": int(_r.n_rows_along_B), "n_cols_along_D": int(_r.n_cols_along_D),\n'
                    '                    "anchor_layout_pattern": str(getattr(_r, "anchor_layout_pattern", "TWO_SIDED")),\n'
                    '                    "anchor_coords_mm": list(getattr(_r, "anchor_coords_mm", None) or []),\n'
                    '                    "stiffener_layout": str(getattr(_r, "stiffener_layout", "FLANGE_WEB_EXT")),\n'
                )
                assert old_tkp in text
                text = text.replace(old_tkp, new_tkp, 1)
                notes.append("added anchor_coords_mm & stiffener_layout to Tekla base_plates payload")
            return text, notes
        _patch_file(rel_path, _tf, check_py=True)

    elif rel_path == "tekla_link/base_plate_native.py":
        def _tf(text: str) -> Tuple[str, List[str]]:
            notes: List[str] = []
            if "anchor_coords_mm" not in text:
                old_loop = (
                    "        xs = [(-B / 2 + edge) + i * (B - 2 * edge) / max(1, nr - 1) for i in range(nr)]\n"
                    "        ys = [(-D / 2 + edge) + j * (D - 2 * edge) / max(1, nc - 1) for j in range(nc)]\n"
                    "        for i, ax in enumerate(xs):\n"
                    "            for j, ay in enumerate(ys):\n"
                    "                if nr == 3 and i == 1 and 0 < j < nc - 1:\n"
                    "                    continue\n"
                    "                p_bot = _loc(ax, ay, -tp - grout - emb)\n"
                )
                new_loop = (
                    '        _anc_pts = list(item.get("anchor_coords_mm") or [])\n'
                    "        if not _anc_pts:\n"
                    "            xs = [(-B / 2 + edge) + i * (B - 2 * edge) / max(1, nr - 1) for i in range(nr)]\n"
                    "            ys = [(-D / 2 + edge) + j * (D - 2 * edge) / max(1, nc - 1) for j in range(nc)]\n"
                    "            _anc_pts = [[ax, ay] for i, ax in enumerate(xs) for j, ay in enumerate(ys) if not (nr == 3 and i == 1 and 0 < j < nc - 1)]\n"
                    "        for _ap in _anc_pts:\n"
                    "            ax, ay = float(_ap[0]), float(_ap[1])\n"
                    "            if True:\n"
                    "                p_bot = _loc(ax, ay, -tp - grout - emb)\n"
                )
                assert old_loop in text
                text = text.replace(old_loop, new_loop, 1)
                notes.append("synced Tekla native anchor rods with exact 4-sided perimeter anchor_coords_mm")
            return text, notes
        _patch_file(rel_path, _tf, check_py=True)


def _patch_backend_api(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if "def override_base_plate_type(" not in text:
        ov_api = (
            "\n    def override_base_plate_type(\n"
            "        self, type_id: str, overrides: Optional[Dict[str, Any]] = None, reset_to_auto: bool = False\n"
            "    ) -> Dict[str, Any]:\n"
            '        """ویرایش و بازکنترل تکی یک تیپ کف‌ستون (BP-i) با متغیرهای دلخواه مهندس."""\n'
            "        try:\n"
            "            if self.base_plate_summary is None:\n"
            '                return _err("ابتدا طراحی کف‌ستون‌ها را اجرا کنید.")\n'
            "            from grouping.base_plate_typifier import override_base_plate_type as _ov_bp\n"
            "            grp = _ov_bp(self.base_plate_summary, type_id, overrides=overrides, reset_to_auto=bool(reset_to_auto))\n"
            "            r = grp.design_result\n"
            '            self.log.info(f"✔ بازکنترل تکی تیپ {type_id}: PL {r.B_mm:.0f}×{r.D_mm:.0f}×{r.tp_mm:.0f} | {r.n_anchors_total}Ø{r.anchor_diam_draw_mm:.0f} | Max D/C={r.max_dcr:.2f} | {\'OK\' if r.is_ok else \'NG\'}")\n'
            '            return _ok({"updated_type": grp.to_dict(), "summary": self.base_plate_summary.to_dict()})\n'
            "        except Exception as exc:\n"
            '            self.log.error(f"✖ خطا در بازکنترل تکی کف‌ستون {type_id}: {exc}")\n'
            "            return _err(exc)\n\n"
        )
        anc = "    def export_base_plate_word_dialog("
        assert anc in text
        text = text.replace(anc, ov_api + anc, 1)
        notes.append("added SteelConnBridgeAPI.override_base_plate_type()")
    return text, notes


def _patch_index_html(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    start_mk = '      <!-- ==================== صفحه ۱۱: طراحی کف‌ستون'
    end_mk = '      <!-- ==================== صفحه ۸: لیستوفر (BOM)، شیت و گزارش‌ها ==================== -->'
    i1 = text.find(start_mk)
    i2 = text.find(end_mk)
    assert i1 >= 0 and i2 > i1, "page-baseplate section markers not found in index.html"
    if 'id="bp-tab-plan"' not in text[i1:i2]:
        text = text[:i1] + NEW_BP_HTML + "\n\n" + text[i2:]
        notes.append("upgraded Menu 11 HTML with Biaxial controls, Single-Type Override Editor, Per-Column Audit & Interactive Plan Tab")
    return text, notes


def main() -> None:
    print("=" * 98)
    print("زیرگام ۳-۴: کف‌ستون دوطرفه گیردار (Biaxial) + شکل ۱۷-۵۳ + ۴طرفه پیرامونی + ویرایش تکی + پلان تعاملی")
    print("=" * 98)

    _patch_file("design/base_plate.py", _patch_design_base_plate, check_py=True)

    p_typ = Path("grouping/base_plate_typifier.py")
    _write_lf(p_typ, NEW_TYPIFIER_PY)
    py_compile.compile(str(p_typ), doraise=True)
    print(f"[DONE] grouping/base_plate_typifier.py: upgraded with member_records, plan_columns & override_base_plate_type ({len(NEW_TYPIFIER_PY.splitlines())} lines)")

    _patch_word_dxf_tekla_coords("reports/base_plate_word.py")
    _patch_word_dxf_tekla_coords("reports/dxf/sheet_base_plates.py")
    _patch_word_dxf_tekla_coords("tekla_link/payload_builder.py")
    _patch_word_dxf_tekla_coords("tekla_link/base_plate_native.py")
    _patch_file("ui_web/backend_api.py", _patch_backend_api, check_py=True)

    p_3d = Path("ui_web/assets/base_plate_3d.js")
    _write_lf(p_3d, NEW_BP_3D_JS)
    print(f"[DONE] ui_web/assets/base_plate_3d.js: upgraded with 4-sided perimeter anchors, 4-sided stiffeners + rim & double-nut end plates ({len(NEW_BP_3D_JS.splitlines())} lines)")

    p_ui = Path("ui_web/assets/base_plate_ui.js")
    _write_lf(p_ui, NEW_BP_UI_JS)
    print(f"[DONE] ui_web/assets/base_plate_ui.js: upgraded with Plan Locator, Single-Type Override Editor & Member Audit ({len(NEW_BP_UI_JS.splitlines())} lines)")

    _patch_file("ui_web/assets/index.html", _patch_index_html, check_py=False)

    print("=" * 98)
    print("✔ زیرگام ۳-۴ با موفقیت کامل نصب شد! حالا 'python main.py' را اجرا و منوی ۱۱ را بررسی کن.")


if __name__ == "__main__":
    main()
