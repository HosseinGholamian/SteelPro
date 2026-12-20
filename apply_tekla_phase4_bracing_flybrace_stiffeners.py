# -*- coding: utf-8 -*-
"""
apply_tekla_phase4_bracing_flybrace_stiffeners.py
فاز ۴ پل زنده Tekla Structures Open API:
  1. ایجاد tekla_link/bracing_flybrace_native.py (گاست گوشه و شورون + نبشی مایل Fly-Brace و صفحه کاشت + سخت‌کننده جان تیر)
  2. تولید هندسه دقیق ۳بعدی در payload_builder.py با بازنگاشت کامل تیرهای دو‌تکه‌شده (S1/S2)
  3. اتصال کامل به worker.py، tekla_link/__init__.py، backend_api.py و تیک‌های منوی ۱۰ (ifcGusset, ifcFlyBrace, ifcWebStiff) در app.js
"""

from __future__ import annotations

import py_compile
from pathlib import Path
from typing import List, Tuple

BRACING_FLYBRACE_NATIVE_PY = '# -*- coding: utf-8 -*-\n"""\ntekla_link/bracing_flybrace_native.py\nفاز ۴ پل زنده Tekla Structures Open API:\n  ۱) ورق\u200cهای گاست مهاربند (Bracing Gusset Plates — گوشه ۵رأسی و شورون دومهاربنده ذوزنقه\u200cای با فاصله مفصل 2t و جوش کامل)\n  ۲) مهار جانبی بال تیرها (Beam Fly-Braces — سخت\u200cکننده جان + نبشی مایل بومی L-شکل + گوشواره پایین + صفحه کاشت زیر دال + جوش)\n  ۳) سخت\u200cکننده\u200cهای عرضی جان تیرها (Beam Web Transverse Stiffeners — جفت ورق عمودی تمام\u200cارتفاع دوطرف جان + جوش)\n  - کاملاً ضد تکرار (Idempotent): برچسب SCP_ROLE=\'TEKLA_P4_BF\' پیش از بازسازی پاکسازی می\u200cشود.\n"""\n\nfrom __future__ import annotations\n\nimport re\nfrom dataclasses import dataclass\nfrom typing import Any, Callable, Dict, List, Optional, Sequence, Tuple\n\nfrom tekla_link.runtime_loader import TeklaRuntimeHandle\nfrom tekla_link.conn_simple_native import (\n    _safe_get_uda_str,\n    _safe_set_uda,\n    Vec3,\n)\n\n\n@dataclass\nclass TeklaPhase4BFStats:\n    gussets_requested: int = 0\n    gussets_built: int = 0\n    gussets_chevron: int = 0\n    gussets_corner: int = 0\n    flybraces_requested: int = 0\n    flybraces_built: int = 0\n    flybrace_angles: int = 0\n    flybrace_plates: int = 0\n    web_stiff_beams: int = 0\n    web_stiff_plates: int = 0\n    welds: int = 0\n    replaced_old: int = 0\n\n    def to_dict(self) -> Dict[str, Any]:\n        return {\n            "gussets_requested": self.gussets_requested,\n            "gussets_built": self.gussets_built,\n            "gussets_chevron": self.gussets_chevron,\n            "gussets_corner": self.gussets_corner,\n            "flybraces_requested": self.flybraces_requested,\n            "flybraces_built": self.flybraces_built,\n            "flybrace_angles": self.flybrace_angles,\n            "flybrace_plates": self.flybrace_plates,\n            "web_stiff_beams": self.web_stiff_beams,\n            "web_stiff_plates": self.web_stiff_plates,\n            "welds": self.welds,\n            "replaced_old": self.replaced_old,\n        }\n\n\ndef _tekla_mat(grade: str) -> str:\n    return "S355JR" if "52" in str(grade or "").upper() else "S235JR"\n\n\ndef _tekla_angle_profile(prof_str: str) -> str:\n    """تبدیل نام نبشی (مثلاً L60x6 یا L80x80x8) به فرمت استاندارد Tekla (L60*60*6)."""\n    s = str(prof_str or "L60x6").upper().replace("×", "X").replace("*", "X").replace(" ", "")\n    nums = [float(x) for x in re.findall(r"\\d+(?:\\.\\d+)?", s)]\n    if len(nums) >= 3:\n        b1, b2, t = int(round(nums[0])), int(round(nums[1])), int(round(nums[2]))\n    elif len(nums) == 2:\n        b1, b2, t = int(round(nums[0])), int(round(nums[0])), int(round(nums[1]))\n    else:\n        b1, b2, t = 60, 60, 6\n    return f"L{b1}*{b2}*{t}"\n\n\ndef cleanup_previous_p4_bf_objects(rt: TeklaRuntimeHandle, story_filter: str = "ALL") -> int:\n    """پاکسازی تمام ورق\u200cهای گاست، نبشی\u200cها و ورق\u200cهای Fly-Brace و سخت\u200cکننده\u200cهای جان قبلی (SCP_ROLE=\'TEKLA_P4_BF\')."""\n    TSM = rt.TSM\n    sf = (story_filter or "ALL").strip().upper()\n    removed = 0\n    sel = rt.model.GetModelObjectSelector()\n    to_delete: List[Any] = []\n\n    for attr in ("CONTOURPLATE", "BEAM"):\n        et = getattr(TSM.ModelObject.ModelObjectEnum, attr, None)\n        if et is None:\n            continue\n        try:\n            en = sel.GetAllObjectsWithType(et)\n            while en.MoveNext():\n                obj = en.Current\n                if obj is None:\n                    continue\n                if _safe_get_uda_str(obj, "SCP_ROLE") != "TEKLA_P4_BF":\n                    continue\n                if sf != "ALL":\n                    st_u = _safe_get_uda_str(obj, "SCP_STORY").upper()\n                    if st_u and st_u != sf:\n                        continue\n                to_delete.append(obj)\n        except Exception:\n            pass\n\n    for obj in to_delete:\n        try:\n            if obj.Delete():\n                removed += 1\n        except Exception:\n            pass\n    return removed\n\n\nclass _Phase4BFNativeBuilder:\n    def __init__(self, rt: TeklaRuntimeHandle, stats: TeklaPhase4BFStats) -> None:\n        self.rt = rt\n        self.TSM = rt.TSM\n        self.TSG = rt.TSG\n        self.stats = stats\n\n    def _pt3(self, v: Sequence[float]) -> Any:\n        return self.TSG.Point(float(v[0]), float(v[1]), float(v[2]))\n\n    def add_plate(\n        self,\n        name: str,\n        t_mm: float,\n        pts_world: Sequence[Sequence[float]],\n        material: str,\n        story: str,\n        sub_role: str,\n        part_class: str = "5",\n    ) -> Optional[Any]:\n        if len(pts_world) < 3:\n            return None\n        pl = self.TSM.ContourPlate()\n        pl.Name = name\n        pl.Profile.ProfileString = f"PL{int(round(max(6.0, float(t_mm))))}"\n        pl.Material.MaterialString = material\n        pl.Class = str(part_class)\n        pl.AssemblyNumber.Prefix = "P"\n        pl.PartNumber.Prefix = "p"\n        pl.Position.Depth = self.TSM.Position.DepthEnum.MIDDLE\n        for p in pts_world:\n            pl.AddContourPoint(self.TSM.ContourPoint(self._pt3(p), None))\n        if not pl.Insert():\n            return None\n        _safe_set_uda(pl, "SCP_ROLE", "TEKLA_P4_BF")\n        _safe_set_uda(pl, "SCP_SUBROLE", sub_role)\n        _safe_set_uda(pl, "SCP_STORY", story)\n        return pl\n\n    def add_angle_beam(\n        self,\n        name: str,\n        profile_str: str,\n        p1: Sequence[float],\n        p2: Sequence[float],\n        material: str,\n        story: str,\n        part_class: str = "8",\n    ) -> Optional[Any]:\n        bm = self.TSM.Beam(self._pt3(p1), self._pt3(p2))\n        bm.Name = name\n        bm.Profile.ProfileString = _tekla_angle_profile(profile_str)\n        bm.Material.MaterialString = material\n        bm.Class = str(part_class)\n        bm.AssemblyNumber.Prefix = "FB"\n        bm.PartNumber.Prefix = "fb"\n        bm.Position.Plane = self.TSM.Position.PlaneEnum.MIDDLE\n        bm.Position.Depth = self.TSM.Position.DepthEnum.MIDDLE\n        bm.Position.Rotation = self.TSM.Position.RotationEnum.TOP\n        if not bm.Insert():\n            return None\n        _safe_set_uda(bm, "SCP_ROLE", "TEKLA_P4_BF")\n        _safe_set_uda(bm, "SCP_SUBROLE", "FLY_BRACE")\n        _safe_set_uda(bm, "SCP_STORY", story)\n        return bm\n\n    def add_weld(self, main_obj: Any, sec_obj: Any, aw_mm: float = 6.0, shop_weld: bool = True, both_sides: bool = True) -> bool:\n        if main_obj is None or sec_obj is None:\n            return False\n        try:\n            w = self.TSM.Weld()\n            w.MainObject = main_obj\n            w.SecondaryObject = sec_obj\n            sz = max(4.0, round(float(aw_mm or 6.0), 1))\n            w.SizeAbove = sz\n            w.SizeBelow = sz if both_sides else 0.0\n            w.ShopWeld = bool(shop_weld)\n            w.AroundWeld = True\n            try:\n                ft = self.TSM.BaseWeld.WeldTypeEnum.WELD_TYPE_FILLET\n                w.TypeAbove = ft\n                if both_sides:\n                    w.TypeBelow = ft\n            except Exception:\n                pass\n            try:\n                w.IntermittentType = self.TSM.BaseWeld.WeldIntermittentTypeEnum.CONTINUOUS\n            except Exception:\n                pass\n            try:\n                w.Placement = self.TSM.BaseWeld.WeldPlacementTypeEnum.PLACEMENT_AUTO\n            except Exception:\n                pass\n            if w.Insert():\n                self.stats.welds += 1\n                return True\n        except Exception:\n            pass\n        return False\n\n\ndef apply_all_bracing_flybrace_stiffeners_native(\n    rt: TeklaRuntimeHandle,\n    gusset_items: List[Dict[str, Any]],\n    flybrace_items: List[Dict[str, Any]],\n    web_stiff_items: List[Dict[str, Any]],\n    part_by_scp_id: Dict[str, Any],\n    replace_existing: bool = True,\n    story_filter: str = "ALL",\n    progress_cb: Optional[Callable[[int, str], None]] = None,\n    pct_start: int = 90,\n    pct_end: int = 96,\n) -> TeklaPhase4BFStats:\n    """اعمال بومی ورق\u200cهای گاست مهاربند، مهار جانبی تیرها (Fly-Brace) و سخت\u200cکننده\u200cهای جان تیر در Tekla."""\n    stats = TeklaPhase4BFStats(\n        gussets_requested=len(gusset_items),\n        flybraces_requested=len(flybrace_items),\n    )\n    if not gusset_items and not flybrace_items and not web_stiff_items:\n        return stats\n\n    if replace_existing:\n        if progress_cb:\n            progress_cb(pct_start, "پاکسازی ورق\u200cهای گاست، Fly-Brace و سخت\u200cکننده\u200cهای جان قبلی...")\n        stats.replaced_old = cleanup_previous_p4_bf_objects(rt, story_filter=story_filter)\n\n    b = _Phase4BFNativeBuilder(rt, stats)\n    total_work = max(1, len(gusset_items) + len(flybrace_items) + len(web_stiff_items))\n    done_w = 0\n\n    def _tick(msg: str) -> None:\n        nonlocal done_w\n        done_w += 1\n        if progress_cb and (done_w % 6 == 0 or done_w == total_work):\n            pct = pct_start + int((pct_end - pct_start) * done_w / total_work)\n            progress_cb(pct, msg)\n\n    # --------------------------------------------------------------------------\n    # ۱) ورق\u200cهای گاست مهاربند (Corner 5-Vertex + Chevron Double Gusset)\n    # --------------------------------------------------------------------------\n    for g in gusset_items:\n        story = str(g.get("story", ""))\n        kind = str(g.get("kind", "CORNER")).upper()\n        pts = g.get("points_world") or []\n        t_mm = float(g.get("t_mm", 15.0) or 15.0)\n        mat = _tekla_mat(g.get("material", "ST37"))\n        aw = float(g.get("aw_mm", max(6.0, 0.5 * t_mm)) or 8.0)\n\n        g_pl = b.add_plate(\n            name=str(g.get("name", "BRACE_GUSSET")),\n            t_mm=t_mm,\n            pts_world=pts,\n            material=mat,\n            story=story,\n            sub_role="GUSSET",\n            part_class="5",\n        )\n        if g_pl is not None:\n            stats.gussets_built += 1\n            if kind == "CHEVRON":\n                stats.gussets_chevron += 1\n            else:\n                stats.gussets_corner += 1\n            col_obj = part_by_scp_id.get(str(g.get("col_id") or ""))\n            bm_obj = part_by_scp_id.get(str(g.get("beam_id") or ""))\n            if col_obj is not None:\n                b.add_weld(col_obj, g_pl, aw, shop_weld=True, both_sides=True)\n            if bm_obj is not None:\n                b.add_weld(bm_obj, g_pl, aw, shop_weld=True, both_sides=True)\n            for bid_br in (g.get("brace_ids") or []):\n                br_obj = part_by_scp_id.get(str(bid_br))\n                if br_obj is not None:\n                    b.add_weld(g_pl, br_obj, aw, shop_weld=False, both_sides=True)\n        _tick(f"ساخت بومی ورق\u200cهای گاست مهاربند ({stats.gussets_built}/{len(gusset_items)})...")\n\n    # --------------------------------------------------------------------------\n    # ۲) مهار جانبی بال تیرها (Fly-Brace: سخت\u200cکننده + نبشی مایل L + گوشواره + صفحه کاشت دال)\n    # --------------------------------------------------------------------------\n    for fb in flybrace_items:\n        story = str(fb.get("story", ""))\n        bm_lbl = str(fb.get("beam_label", "BM"))\n        st_idx = int(fb.get("station_idx", 1) or 1)\n        bm_obj = part_by_scp_id.get(str(fb.get("beam_id") or ""))\n        mat = _tekla_mat(fb.get("material", "ST37"))\n        aw = float(fb.get("aw_mm", 6.0) or 6.0)\n        built_any = False\n\n        # الف) جفت سخت\u200cکننده عرضی جان تیر در ایستگاه Fly-Brace\n        stiff_objs: List[Any] = []\n        for ws in (fb.get("web_stiffeners") or []):\n            pl_ws = b.add_plate(\n                name=f"FB_WS_{bm_lbl}_{st_idx}{ws.get(\'side\',\'\')}",\n                t_mm=float(ws.get("t_mm", 10.0) or 10.0),\n                pts_world=ws.get("points_world") or [],\n                material=mat,\n                story=story,\n                sub_role="FLY_BRACE_WS",\n                part_class="9",\n            )\n            if pl_ws is not None:\n                stats.flybrace_plates += 1\n                stiff_objs.append(pl_ws)\n                built_any = True\n                if bm_obj is not None:\n                    b.add_weld(bm_obj, pl_ws, aw, shop_weld=True, both_sides=True)\n\n        # ب) عضو(های) مایل نبشی + گوشواره پایین + صفحه کاشت زیر دال\n        for leg in (fb.get("legs") or []):\n            side = str(leg.get("side", "L"))\n            ang_obj = b.add_angle_beam(\n                name=f"FB_L_{bm_lbl}_{st_idx}{side}",\n                profile_str=str(leg.get("profile", "L60x6")),\n                p1=leg["p_bot"],\n                p2=leg["p_top"],\n                material=mat,\n                story=story,\n                part_class="8",\n            )\n            if ang_obj is not None:\n                stats.flybrace_angles += 1\n                built_any = True\n\n            tab_pl = b.add_plate(\n                name=f"FB_TAB_{bm_lbl}_{st_idx}{side}",\n                t_mm=float(leg.get("tab_t_mm", 10.0) or 10.0),\n                pts_world=leg.get("tab_pts_world") or [],\n                material=mat,\n                story=story,\n                sub_role="FLY_BRACE_TAB",\n                part_class="8",\n            )\n            if tab_pl is not None:\n                stats.flybrace_plates += 1\n                if bm_obj is not None:\n                    b.add_weld(bm_obj, tab_pl, aw, shop_weld=True, both_sides=True)\n                if ang_obj is not None:\n                    b.add_weld(tab_pl, ang_obj, aw, shop_weld=False, both_sides=False)\n            elif ang_obj is not None and bm_obj is not None:\n                b.add_weld(bm_obj, ang_obj, aw, shop_weld=False, both_sides=False)\n\n            emb_pl = b.add_plate(\n                name=f"FB_EMB_{bm_lbl}_{st_idx}{side}",\n                t_mm=float(leg.get("emb_t_mm", 10.0) or 10.0),\n                pts_world=leg.get("emb_pts_world") or [],\n                material=mat,\n                story=story,\n                sub_role="FLY_BRACE_EMB",\n                part_class="9",\n            )\n            if emb_pl is not None:\n                stats.flybrace_plates += 1\n                if ang_obj is not None:\n                    b.add_weld(emb_pl, ang_obj, aw, shop_weld=False, both_sides=False)\n\n        if built_any:\n            stats.flybraces_built += 1\n        _tick(f"ساخت بومی مهار جانبی تیرها Fly-Brace ({stats.flybraces_built}/{len(flybrace_items)})...")\n\n    # --------------------------------------------------------------------------\n    # ۳) سخت\u200cکننده\u200cهای عرضی جان تیر (منوی ۷ — Beam Web Transverse Stiffeners)\n    # --------------------------------------------------------------------------\n    beams_stiff_seen = set()\n    for ws_item in web_stiff_items:\n        story = str(ws_item.get("story", ""))\n        bm_id = str(ws_item.get("beam_id") or "")\n        bm_lbl = str(ws_item.get("beam_label", "BM"))\n        bm_obj = part_by_scp_id.get(bm_id)\n        mat = _tekla_mat(ws_item.get("material", "ST37"))\n        aw = float(ws_item.get("aw_mm", 6.0) or 6.0)\n\n        pl = b.add_plate(\n            name=f"WEB_STIFF_{bm_lbl}_{ws_item.get(\'pair_idx\',1)}{ws_item.get(\'side\',\'\')}",\n            t_mm=float(ws_item.get("t_mm", 10.0) or 10.0),\n            pts_world=ws_item.get("points_world") or [],\n            material=mat,\n            story=story,\n            sub_role="WEB_STIFFENER",\n            part_class="9",\n        )\n        if pl is not None:\n            stats.web_stiff_plates += 1\n            beams_stiff_seen.add(bm_id)\n            if bm_obj is not None:\n                b.add_weld(bm_obj, pl, aw, shop_weld=True, both_sides=True)\n        _tick(f"ساخت بومی سخت\u200cکننده\u200cهای جان تیر ({stats.web_stiff_plates} ورق)...")\n\n    stats.web_stiff_beams = len(beams_stiff_seen)\n    return stats\n'
PB_PHASE4_BF_BLOCK = '    # ==========================================================================\n    # فاز ۴ پل زنده Tekla: ورق\u200cهای گاست مهاربند + مهار جانبی تیرها (Fly-Brace) + سخت\u200cکننده\u200cهای جان تیر\n    # ==========================================================================\n    gusset_plates_out: List[Dict[str, Any]] = []\n    fly_braces_out: List[Dict[str, Any]] = []\n    web_stiffeners_out: List[Dict[str, Any]] = []\n\n    if opts.include_gussets or opts.include_fly_braces or opts.include_web_stiffeners:\n        import math as _m_p4\n\n        # الف) نمایه\u200cهای هندسی رزولوشده تیرها، ستون\u200cها و مهاربندهای طبقات فعال\n        _res_cols_p4: Dict[str, Any] = {}\n        for _c4 in snap.columns.values():\n            if (_c4.story or "STORY1") in valid_stories:\n                _rc4 = resolver.resolve_column(_c4)\n                if _rc4 is not None:\n                    _res_cols_p4[_c4.name] = _rc4\n        _res_bms_p4: Dict[str, Any] = {}\n        for _b4 in snap.beams.values():\n            if (_b4.story or "STORY1") in valid_stories:\n                _rb4 = resolver.resolve_beam(_b4)\n                if _rb4 is not None:\n                    _res_bms_p4[_b4.name] = _rb4\n        _res_brs_p4: Dict[str, Any] = {}\n        for _br4 in snap.braces.values():\n            if (_br4.story or "STORY1") in valid_stories:\n                _rbr4 = resolver.resolve_brace(_br4)\n                if _rbr4 is not None and not _rbr4.is_inclined_column and not _rbr4.is_dummy_rigid:\n                    _res_brs_p4[_br4.name] = _rbr4\n\n        def _find_col_at_pt_p4(pt_mm: Sequence[float], u_h_xy: Tuple[float, float], st_nm: str) -> Tuple[bool, float, str]:\n            best_d, best_hw, best_id = 1e9, 0.0, ""\n            for _cid4, _rc4 in _res_cols_p4.items():\n                if _rc4.story != st_nm:\n                    continue\n                for _pc in (_rc4.p_bot_mm, _rc4.p_top_mm):\n                    dd = _m_p4.hypot(pt_mm[0] - _pc[0], pt_mm[1] - _pc[1])\n                    dz = abs(pt_mm[2] - _pc[2])\n                    if dd <= 450.0 and dz <= 500.0 and dd < best_d:\n                        best_d = dd\n                        best_hw = 0.5 * max(_rc4.d_mm, _rc4.bf_mm)\n                        best_id = _cid4\n            return (best_id != ""), best_hw, best_id\n\n        def _find_beam_at_pt_p4(pt_mm: Sequence[float], st_nm: str) -> Tuple[float, str]:\n            best_d, best_depth, best_id = 1e9, 0.0, ""\n            for _bid4, _rb4 in _res_bms_p4.items():\n                if _rb4.story != st_nm:\n                    continue\n                z_b = 0.5 * (_rb4.tos_z_i_mm + _rb4.tos_z_j_mm)\n                if abs(pt_mm[2] - z_b) > 450.0:\n                    continue\n                ax, ay = _rb4.cl_p_i_mm[0], _rb4.cl_p_i_mm[1]\n                bx, by = _rb4.cl_p_j_mm[0], _rb4.cl_p_j_mm[1]\n                vx_b, vy_b = bx - ax, by - ay\n                l2 = vx_b * vx_b + vy_b * vy_b\n                if l2 < 10.0:\n                    continue\n                t_p = max(0.0, min(1.0, ((pt_mm[0] - ax) * vx_b + (pt_mm[1] - ay) * vy_b) / l2))\n                dd = _m_p4.hypot(pt_mm[0] - (ax + t_p * vx_b), pt_mm[1] - (ay + t_p * vy_b))\n                if dd <= 350.0 and dd < best_d:\n                    best_d = dd\n                    best_depth = _rb4.d_mm\n                    best_id = _bid4\n            return best_depth, best_id\n\n        # ── ۱) ورق\u200cهای گاست مهاربند (گوشه ۵رأسی و شورون دومهاربنده) ─────────\n        if opts.include_gussets and _res_brs_p4:\n            _gus_map = {getattr(gr, "brace_name", ""): gr for gr in (gusset_results or ())}\n            _buckets_g: Dict[Tuple[str, int, int, int], List[Tuple[Any, int]]] = {}\n            for _rbr4 in _res_brs_p4.values():\n                for _eidx, _pt in ((0, _rbr4.cl_p_i_mm), (1, _rbr4.cl_p_j_mm)):\n                    _bk = (_rbr4.story, int(round(_pt[0] / 80.0)), int(round(_pt[1] / 80.0)), int(round(_pt[2] / 80.0)))\n                    _buckets_g.setdefault(_bk, []).append((_rbr4, _eidx))\n\n            _handled_g = set()\n\n            # الف-۱) گره\u200cهای شورون دومهاربنده (Chevron Double Gusset)\n            for (_st_g, _, _, _), _items_g in _buckets_g.items():\n                if len(_items_g) != 2:\n                    continue\n                (_r1, _e1), (_r2, _e2) = _items_g[0], _items_g[1]\n                _pnd = _r1.cl_p_i_mm if _e1 == 0 else _r1.cl_p_j_mm\n                _u1 = _r1.u_axis if _e1 == 0 else (-_r1.u_axis[0], -_r1.u_axis[1], -_r1.u_axis[2])\n                _u2 = _r2.u_axis if _e2 == 0 else (-_r2.u_axis[0], -_r2.u_axis[1], -_r2.u_axis[2])\n                if _u1[2] * _u2[2] <= 0.0:\n                    continue\n                _h1 = _m_p4.hypot(_u1[0], _u1[1])\n                _h2 = _m_p4.hypot(_u2[0], _u2[1])\n                if _h1 < 0.08 or _h2 < 0.08:\n                    continue\n                _uh = (_u1[0] / _h1, _u1[1] / _h1, 0.0)\n                _has_c, _, _ = _find_col_at_pt_p4(_pnd, (_uh[0], _uh[1]), _st_g)\n                if _has_c:\n                    continue\n                _sgn_z = 1.0 if (_u1[2] + _u2[2]) >= 0.0 else -1.0\n                _d_bm_g, _bm_id_g = _find_beam_at_pt_p4(_pnd, _st_g)\n                _y0_g = _d_bm_g if (_sgn_z < 0.0 and _d_bm_g > 100.0) else 0.0\n                _g1 = _gus_map.get(_r1.brace.name)\n                _g2 = _gus_map.get(_r2.brace.name)\n                _tg = max(\n                    12.0,\n                    float(getattr(_g1, "gusset_thickness_mm", 0.0) or 0.0),\n                    float(getattr(_g2, "gusset_thickness_mm", 0.0) or 0.0),\n                    round(max(12.0, 0.09 * max(_r1.d_mm, _r2.d_mm)) / 2.0) * 2.0,\n                )\n                _lw = max(\n                    180.0,\n                    float(getattr(_g1, "weld_length_mm", 0.0) or 0.0),\n                    float(getattr(_g2, "weld_length_mm", 0.0) or 0.0),\n                    1.3 * max(_r1.d_mm, _r2.d_mm),\n                )\n                _xs_g, _ys_g = [], []\n                for _rk, _ek, _uk in ((_r1, _e1, _u1), (_r2, _e2, _u2)):\n                    _pbk = _rk.pullback_i_mm if _ek == 0 else _rk.pullback_j_mm\n                    _st_k = min(0.42 * _rk.length_cc_mm, _pbk + min(_lw, 0.35 * _rk.length_net_mm))\n                    _dxk = _uk[0] * _uh[0] + _uk[1] * _uh[1]\n                    _dyk = _uk[2] * _sgn_z\n                    _hwk = 0.5 * _rk.d_mm + 35.0\n                    _txk, _tyk = _st_k * _dxk, _st_k * _dyk\n                    _llk = max(1e-6, _m_p4.hypot(_dxk, _dyk))\n                    _nxk, _nyk = -_dyk / _llk, _dxk / _llk\n                    _xs_g.extend([_txk + _nxk * _hwk, _txk - _nxk * _hwk])\n                    _ys_g.extend([_tyk + _nyk * _hwk, _tyk - _nyk * _hwk])\n                _xmin_g, _xmax_g = min(_xs_g) - 40.0, max(_xs_g) + 40.0\n                _ymax_g = max(_y0_g + 220.0, max(_ys_g) + 25.0)\n                _pts2d_ch = [\n                    (_xmin_g, _y0_g),\n                    (_xmax_g, _y0_g),\n                    (max(_xmin_g + 80.0, _xmax_g - 110.0), _ymax_g),\n                    (min(_xmax_g - 80.0, _xmin_g + 110.0), _ymax_g),\n                ]\n                _pts3d_ch = [\n                    [round(_pnd[0] + _uh[0] * px, 2), round(_pnd[1] + _uh[1] * px, 2), round(_pnd[2] + _sgn_z * py, 2)]\n                    for px, py in _pts2d_ch\n                ]\n                _mat_g = "ST52" if (_r1.brace.material and _r1.brace.material.fy_mpa >= 310.0) else "ST37"\n                gusset_plates_out.append({\n                    "name": f"GUS_CHEV_{_r1.brace.label}_{_r2.brace.label}",\n                    "story": _st_g,\n                    "kind": "CHEVRON",\n                    "t_mm": round(_tg, 1),\n                    "aw_mm": round(max(6.0, min(12.0, 0.55 * _tg)), 1),\n                    "material": _mat_g,\n                    "brace_ids": [_r1.brace.name, _r2.brace.name],\n                    "col_id": "",\n                    "beam_id": _bm_id_g,\n                    "p_ref": [round(_pnd[0], 2), round(_pnd[1], 2), round(_pnd[2], 2)],\n                    "points_world": _pts3d_ch,\n                })\n                _handled_g.add((_r1.brace.name, _e1))\n                _handled_g.add((_r2.brace.name, _e2))\n\n            # الف-۲) گاست\u200cهای گوشه (ستون-تیر) و تک\u200cمهاربند روی تیر\n            for _rbr4 in _res_brs_p4.values():\n                _gres = _gus_map.get(_rbr4.brace.name)\n                for _eidx in (0, 1):\n                    if (_rbr4.brace.name, _eidx) in _handled_g:\n                        continue\n                    _pnd = _rbr4.cl_p_i_mm if _eidx == 0 else _rbr4.cl_p_j_mm\n                    _uin = _rbr4.u_axis if _eidx == 0 else (-_rbr4.u_axis[0], -_rbr4.u_axis[1], -_rbr4.u_axis[2])\n                    _pb_m = _rbr4.pullback_i_mm if _eidx == 0 else _rbr4.pullback_j_mm\n                    _elbl = "I" if _eidx == 0 else "J"\n                    _hlen = _m_p4.hypot(_uin[0], _uin[1])\n                    if _hlen < 0.08 or abs(_uin[2]) < 0.08:\n                        continue\n                    _uh = (_uin[0] / _hlen, _uin[1] / _hlen, 0.0)\n                    _sgn_z = 1.0 if _uin[2] >= 0.0 else -1.0\n                    _has_c, _col_hw, _col_id_g = _find_col_at_pt_p4(_pnd, (_uh[0], _uh[1]), _rbr4.story)\n                    _d_bm_g, _bm_id_g = _find_beam_at_pt_p4(_pnd, _rbr4.story)\n                    _x0_g = _col_hw if _has_c else 0.0\n                    _y0_g = _d_bm_g if (_sgn_z < 0.0 and _d_bm_g > 100.0) else 0.0\n\n                    if _gres is not None:\n                        _tg = max(10.0, float(getattr(_gres, "gusset_thickness_mm", 15.0) or 15.0))\n                        _lw = max(160.0, float(getattr(_gres, "weld_length_mm", 260.0) or 260.0))\n                    else:\n                        _tg = max(12.0, min(30.0, round(max(12.0, 0.08 * _rbr4.d_mm) / 2.0) * 2.0))\n                        _lw = max(180.0, min(420.0, round(1.4 * _rbr4.d_mm / 10.0) * 10.0))\n                    _lw = min(_lw, max(140.0, 0.35 * _rbr4.length_net_mm))\n\n                    _cos_a, _sin_a = _hlen, abs(_uin[2])\n                    _s_tip = min(0.45 * _rbr4.length_cc_mm, _pb_m + _lw)\n                    _tx, _ty = _s_tip * _cos_a, _s_tip * _sin_a\n                    _hw_b = 0.5 * _rbr4.d_mm + 35.0\n                    _p_top = (_tx - _sin_a * _hw_b, _ty + _cos_a * _hw_b)\n                    _p_bot = (_tx + _sin_a * _hw_b, _ty - _cos_a * _hw_b)\n                    _y_col_e = max(_y0_g + 180.0, _p_top[1] + 25.0)\n                    _x_bm_e = max(_x0_g + 180.0, _p_bot[0] + 25.0)\n\n                    if _has_c:\n                        _pts2d_g = [\n                            (_x0_g, _y0_g),\n                            (_x_bm_e, _y0_g),\n                            (max(_x0_g + 60.0, _p_bot[0]), max(_y0_g + 40.0, _p_bot[1])),\n                            (max(_x0_g + 40.0, _p_top[0]), max(_y0_g + 60.0, _p_top[1])),\n                            (_x0_g, _y_col_e),\n                        ]\n                    else:\n                        _x_left = max(-450.0, min(_p_top[0] - 50.0, _x0_g - 120.0))\n                        _pts2d_g = [\n                            (_x_left, _y0_g),\n                            (_x_bm_e, _y0_g),\n                            (_p_bot[0], max(_y0_g + 40.0, _p_bot[1])),\n                            (_p_top[0], max(_y0_g + 60.0, _p_top[1])),\n                        ]\n                    _pts3d_g = [\n                        [round(_pnd[0] + _uh[0] * px, 2), round(_pnd[1] + _uh[1] * px, 2), round(_pnd[2] + _sgn_z * py, 2)]\n                        for px, py in _pts2d_g\n                    ]\n                    _mat_g = "ST52" if (_rbr4.brace.material and _rbr4.brace.material.fy_mpa >= 310.0) else "ST37"\n                    gusset_plates_out.append({\n                        "name": f"GUS_{_rbr4.brace.label}_{_elbl}",\n                        "story": _rbr4.story,\n                        "kind": "CORNER" if _has_c else "MID_BEAM",\n                        "t_mm": round(_tg, 1),\n                        "aw_mm": round(max(6.0, min(12.0, 0.55 * _tg)), 1),\n                        "material": _mat_g,\n                        "brace_ids": [_rbr4.brace.name],\n                        "col_id": _col_id_g,\n                        "beam_id": _bm_id_g,\n                        "p_ref": [round(_pnd[0], 2), round(_pnd[1], 2), round(_pnd[2], 2)],\n                        "points_world": _pts3d_g,\n                    })\n\n        # ── ۲) مهار جانبی بال تیرها (Fly-Brace — منوی ۸) ─────────────────────\n        if opts.include_fly_braces and beam_bracing_results:\n            for _fb in beam_bracing_results:\n                if not getattr(_fb, "bracing_needed", False):\n                    continue\n                _pos_m = getattr(_fb, "brace_positions_m", None) or []\n                if not _pos_m:\n                    continue\n                _bnm_fb = str(getattr(_fb, "beam_name", "") or "")\n                _rb_fb = _res_bms_p4.get(_bnm_fb)\n                if _rb_fb is None:\n                    continue\n\n                _paired = int(getattr(_fb, "paired_sides", 1) or 1)\n                _sides_fb = (("L", 1.0), ("R", -1.0)) if _paired >= 2 else (("L", 1.0),)\n                _dx_fb = max(250.0, float(getattr(_fb, "brace_dx_mm", 0.0) or 0.0))\n                _dy_fb = max(200.0, float(getattr(_fb, "brace_dy_mm", 0.0) or 0.0))\n                if _dx_fb < 260.0 or _dy_fb < 210.0:\n                    _ang_r = _m_p4.radians(max(25.0, min(65.0, float(getattr(_fb, "brace_angle_deg", 45.0) or 45.0))))\n                    _dy_fb = max(220.0, _rb_fb.d_mm - 2.0 * _rb_fb.tf_mm - 20.0)\n                    _dx_fb = _dy_fb / _m_p4.tan(_ang_r)\n\n                _stf_need = bool(getattr(_fb, "stiffener_needed", False))\n                _t_st = max(8.0, float(getattr(_fb, "stiffener_thickness_mm", 10.0) or 10.0))\n                _b_st = max(35.0, min(0.5 * (_rb_fb.bf_mm - _rb_fb.tw_mm) - 4.0, float(getattr(_fb, "stiffener_width_each_mm", 65.0) or 65.0)))\n                _h_st = max(60.0, _rb_fb.d_mm - 2.0 * _rb_fb.tf_mm - 4.0)\n                _emb_l = max(100.0, float(getattr(_fb, "embed_plate_l_mm", 150.0) or 150.0))\n                _emb_w = max(100.0, float(getattr(_fb, "embed_plate_w_mm", 150.0) or 150.0))\n                _emb_t = max(8.0, float(getattr(_fb, "embed_plate_t_mm", 10.0) or 10.0))\n                _prof_fb = str(getattr(_fb, "selected_profile", "L60x6") or "L60x6")\n                _aw_fb = max(5.0, float(getattr(_fb, "weld_aw_mm", 6.0) or 6.0))\n\n                for _idx_st, _s_m in enumerate(_pos_m, start=1):\n                    _s_mm = float(_s_m) * 1000.0\n                    if _s_mm < _rb_fb.end_i.cutback_mm + 80.0 or _s_mm > _rb_fb.length_cc_mm - _rb_fb.end_j.cutback_mm - 80.0:\n                        continue\n\n                    _ws_list = []\n                    if _stf_need:\n                        for _sl, _sx in (("L", 1.0), ("R", -1.0)):\n                            _x_in = _sx * (0.5 * _rb_fb.tw_mm)\n                            _x_out = _sx * (0.5 * _rb_fb.tw_mm + _b_st)\n                            _ws_pts = [\n                                [round(v, 2) for v in _rb_fb.point_from_end("I", _s_mm, _x_in, -0.5 * _h_st)],\n                                [round(v, 2) for v in _rb_fb.point_from_end("I", _s_mm, _x_out, -0.5 * _h_st)],\n                                [round(v, 2) for v in _rb_fb.point_from_end("I", _s_mm, _x_out, +0.5 * _h_st)],\n                                [round(v, 2) for v in _rb_fb.point_from_end("I", _s_mm, _x_in, +0.5 * _h_st)],\n                            ]\n                            _ws_list.append({"side": _sl, "t_mm": round(_t_st, 1), "points_world": _ws_pts})\n\n                    _legs_list = []\n                    for _sl, _sx in _sides_fb:\n                        _x_bot = _sx * (0.5 * _rb_fb.tw_mm + 0.65 * _b_st)\n                        _y_bot = -0.5 * _rb_fb.d_mm + _rb_fb.tf_mm + 25.0\n                        _x_top = _sx * (0.5 * _rb_fb.bf_mm + _dx_fb)\n                        _y_top = 0.5 * _rb_fb.d_mm - 0.5 * _emb_t\n                        _p_bot = [round(v, 2) for v in _rb_fb.point_from_end("I", _s_mm, _x_bot, _y_bot)]\n                        _p_top = [round(v, 2) for v in _rb_fb.point_from_end("I", _s_mm, _x_top, _y_top)]\n\n                        _tx0, _tx1 = _sx * (0.5 * _rb_fb.tw_mm), _sx * (0.5 * _rb_fb.tw_mm + 90.0)\n                        _ty0, _ty1 = -0.5 * _rb_fb.d_mm + _rb_fb.tf_mm, -0.5 * _rb_fb.d_mm + _rb_fb.tf_mm + 90.0\n                        _tab_pts = [\n                            [round(v, 2) for v in _rb_fb.point_from_end("I", _s_mm, _tx0, _ty0)],\n                            [round(v, 2) for v in _rb_fb.point_from_end("I", _s_mm, _tx1, _ty0)],\n                            [round(v, 2) for v in _rb_fb.point_from_end("I", _s_mm, _tx1, _ty1)],\n                            [round(v, 2) for v in _rb_fb.point_from_end("I", _s_mm, _tx0, _ty1)],\n                        ]\n                        _emb_pts = [\n                            [round(v, 2) for v in _rb_fb.point_from_end("I", _s_mm - 0.5 * _emb_l, _x_top - 0.5 * _emb_w, _y_top)],\n                            [round(v, 2) for v in _rb_fb.point_from_end("I", _s_mm + 0.5 * _emb_l, _x_top - 0.5 * _emb_w, _y_top)],\n                            [round(v, 2) for v in _rb_fb.point_from_end("I", _s_mm + 0.5 * _emb_l, _x_top + 0.5 * _emb_w, _y_top)],\n                            [round(v, 2) for v in _rb_fb.point_from_end("I", _s_mm - 0.5 * _emb_l, _x_top + 0.5 * _emb_w, _y_top)],\n                        ]\n                        _legs_list.append({\n                            "side": _sl,\n                            "profile": _prof_fb,\n                            "p_bot": _p_bot,\n                            "p_top": _p_top,\n                            "tab_t_mm": 10.0,\n                            "tab_pts_world": _tab_pts,\n                            "emb_t_mm": round(_emb_t, 1),\n                            "emb_pts_world": _emb_pts,\n                        })\n\n                    _p_st = [round(v, 2) for v in _rb_fb.point_from_end("I", _s_mm, 0.0, 0.0)]\n                    fly_braces_out.append({\n                        "beam_id": _bnm_fb,\n                        "beam_label": _rb_fb.beam.label,\n                        "story": _rb_fb.story,\n                        "station_idx": _idx_st,\n                        "p_ref": _p_st,\n                        "material": "ST37",\n                        "aw_mm": round(_aw_fb, 1),\n                        "web_stiffeners": _ws_list,\n                        "legs": _legs_list,\n                    })\n\n        # ── ۳) سخت\u200cکننده\u200cهای عرضی جان تیر (منوی ۷ — Transverse Web Stiffeners) ──\n        if opts.include_web_stiffeners and stiffener_results:\n            for _sr in stiffener_results:\n                if not getattr(_sr, "need_transverse_stiffener", False):\n                    continue\n                _bnm_ws = str(getattr(_sr, "beam_name", "") or "")\n                _rb_ws = _res_bms_p4.get(_bnm_ws)\n                if _rb_ws is None:\n                    continue\n                _t_w = max(8.0, float(getattr(_sr, "stiffener_thickness_mm", 10.0) or 10.0))\n                _b_w = max(35.0, min(0.5 * (_rb_ws.bf_mm - _rb_ws.tw_mm) - 4.0, float(getattr(_sr, "stiffener_width_mm", 75.0) or 75.0)))\n                _h_w = max(60.0, _rb_ws.d_mm - 2.0 * _rb_ws.tf_mm - 4.0)\n                _n_pairs = max(1, min(14, int(getattr(_sr, "num_stiffener_pairs", 2) or 2)))\n                _s_start = _rb_ws.end_i.cutback_mm + 200.0\n                _s_end = _rb_ws.length_cc_mm - _rb_ws.end_j.cutback_mm - 200.0\n                if _s_end <= _s_start + 100.0:\n                    continue\n                _step = (_s_end - _s_start) / float(_n_pairs + 1)\n                for _pi in range(1, _n_pairs + 1):\n                    _s_pos = _s_start + _pi * _step\n                    _p_ref_w = [round(v, 2) for v in _rb_ws.point_from_end("I", _s_pos, 0.0, 0.0)]\n                    for _sl, _sx in (("L", 1.0), ("R", -1.0)):\n                        _xin = _sx * (0.5 * _rb_ws.tw_mm)\n                        _xout = _sx * (0.5 * _rb_ws.tw_mm + _b_w)\n                        _pts_ws = [\n                            [round(v, 2) for v in _rb_ws.point_from_end("I", _s_pos, _xin, -0.5 * _h_w)],\n                            [round(v, 2) for v in _rb_ws.point_from_end("I", _s_pos, _xout, -0.5 * _h_w)],\n                            [round(v, 2) for v in _rb_ws.point_from_end("I", _s_pos, _xout, +0.5 * _h_w)],\n                            [round(v, 2) for v in _rb_ws.point_from_end("I", _s_pos, _xin, +0.5 * _h_w)],\n                        ]\n                        web_stiffeners_out.append({\n                            "beam_id": _bnm_ws,\n                            "beam_label": _rb_ws.beam.label,\n                            "story": _rb_ws.story,\n                            "pair_idx": _pi,\n                            "side": _sl,\n                            "t_mm": round(_t_w, 1),\n                            "aw_mm": round(max(5.0, 0.6 * _t_w), 1),\n                            "material": "ST37",\n                            "p_ref": _p_ref_w,\n                            "points_world": _pts_ws,\n                        })\n'

def _read_lf(p: Path) -> str:
    return p.read_bytes().decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")


def _write_lf(p: Path, text: str) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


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


def _patch_payload_builder(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    if "include_gussets: bool = True" not in text:
        old_o = "    include_continuous_connections: bool = True\n"
        new_o = (
            old_o
            + "    include_gussets: bool = True\n"
            + "    include_fly_braces: bool = True\n"
            + "    include_web_stiffeners: bool = True\n"
        )
        assert old_o in text
        text = text.replace(old_o, new_o, 1)
        notes.append("added include_gussets, include_fly_braces & include_web_stiffeners to TeklaTransferOptions")

    if "gusset_results: Optional[Sequence[Any]] = None," not in text:
        old_p = "    continuous_summary: Optional[Any] = None,\n"
        new_p = (
            old_p
            + "    gusset_results: Optional[Sequence[Any]] = None,\n"
            + "    beam_bracing_results: Optional[Sequence[Any]] = None,\n"
        )
        assert old_p in text
        text = text.replace(old_p, new_p, 1)
        notes.append("added gusset_results & beam_bracing_results params to build_tekla_frame_payload")

    if "gusset_plates_out: List[Dict[str, Any]] = []" not in text:
        anchor_cc = "    continuous_conns_out: List[Dict[str, Any]] = []\n"
        assert anchor_cc in text
        text = text.replace(anchor_cc, PB_PHASE4_BF_BLOCK + "\n" + anchor_cc, 1)
        notes.append("generated gusset_plates, fly_braces & web_stiffeners payloads")

    # بازنگاشت beam_id در gusset_plates، fly_braces و web_stiffeners برای تیرهای دو‌تکه‌شده (S1/S2)
    if "for _g4_it in gusset_plates_out:" not in text:
        anchor_remap = "            # ۳) ساخت لیست نهایی اتصالات پیوسته"
        remap_p4 = (
            "            for _g4_it in gusset_plates_out:\n"
            '                if _g4_it.get("beam_id") in _split_plan:\n'
            '                    _g4_it["beam_id"] = _resolve_seg_id(_g4_it["beam_id"], pt_xyz=_g4_it.get("p_ref"))\n'
            "            for _fb4_it in fly_braces_out:\n"
            '                if _fb4_it.get("beam_id") in _split_plan:\n'
            '                    _fb4_it["beam_id"] = _resolve_seg_id(_fb4_it["beam_id"], pt_xyz=_fb4_it.get("p_ref"))\n'
            "            for _ws4_it in web_stiffeners_out:\n"
            '                if _ws4_it.get("beam_id") in _split_plan:\n'
            '                    _ws4_it["beam_id"] = _resolve_seg_id(_ws4_it["beam_id"], pt_xyz=_ws4_it.get("p_ref"))\n\n'
        )
        assert anchor_remap in text
        text = text.replace(anchor_remap, remap_p4 + anchor_remap, 1)
        notes.append("remapped split beam IDs across gusset_plates, fly_braces & web_stiffeners")

    if '"gusset_plates": gusset_plates_out,' not in text:
        old_ret = '        "continuous_connections": continuous_conns_out,\n'
        new_ret = (
            old_ret
            + '        "gusset_plates": gusset_plates_out,\n'
            + '        "fly_braces": fly_braces_out,\n'
            + '        "web_stiffeners": web_stiffeners_out,\n'
        )
        assert old_ret in text
        text = text.replace(old_ret, new_ret, 1)
        notes.append("exported gusset_plates, fly_braces & web_stiffeners in Tekla payload")

    return text, notes


def _patch_tekla_init(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    if "gusset_results: Optional[Sequence[Any]] = None," not in text:
        old_s = "        continuous_summary: Optional[Any] = None,\n"
        new_s = (
            old_s
            + "        gusset_results: Optional[Sequence[Any]] = None,\n"
            + "        beam_bracing_results: Optional[Sequence[Any]] = None,\n"
        )
        assert old_s in text
        text = text.replace(old_s, new_s, 1)
        notes.append("added gusset_results & beam_bracing_results to start_send_frame")

    if "gusset_results=gusset_results," not in text:
        old_c = "            continuous_summary=continuous_summary,\n"
        new_c = (
            old_c
            + "            gusset_results=gusset_results,\n"
            + "            beam_bracing_results=beam_bracing_results,\n"
        )
        assert old_c in text
        text = text.replace(old_c, new_c, 1)
        notes.append("forwarded gusset_results & beam_bracing_results into build_tekla_frame_payload")

    if '"gusset_plates": len(payload.get("gusset_plates") or [])' not in text:
        old_cnt = '                "continuous_connections": len(payload.get("continuous_connections") or []),\n'
        new_cnt = (
            old_cnt
            + '                "gusset_plates": len(payload.get("gusset_plates") or []),\n'
            + '                "fly_braces": len(payload.get("fly_braces") or []),\n'
            + '                "web_stiffeners": len(payload.get("web_stiffeners") or []),\n'
        )
        if old_cnt in text:
            text = text.replace(old_cnt, new_cnt, 1)
            notes.append("reported gusset/fly-brace/web-stiffener counts")

    if 'bf = st.get("bracing_and_flybrace")' not in text:
        old_cc = '                        cc_txt = f" | پیوسته:{cc.get(\'built_crossings\',0)} (Alt1:{cc.get(\'alt1_built\',0)}، Alt2:{cc.get(\'alt2_built\',0)})" if cc else ""\n'
        new_cc = (
            old_cc
            + '                        bf = st.get("bracing_and_flybrace") or {}\n'
            + '                        bf_txt = f" | گاست:{bf.get(\'gussets_built\',0)}، Fly-Brace:{bf.get(\'flybraces_built\',0)}، سخت‌کننده:{bf.get(\'web_stiff_plates\',0)}" if bf else ""\n'
        )
        if old_cc in text:
            text = text.replace(old_cc, new_cc, 1)
            text = text.replace("{re_txt}{sc_txt}{rc_txt}{cc_txt})", "{re_txt}{sc_txt}{rc_txt}{cc_txt}{bf_txt})", 1)
            notes.append("displayed gusset/fly-brace/web-stiffener live summary")

    return text, notes


def _patch_worker(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    if "from tekla_link.bracing_flybrace_native import apply_all_bracing_flybrace_stiffeners_native" not in text:
        old_imp = "from tekla_link.conn_continuous_native import apply_all_continuous_connections_native\n"
        assert old_imp in text
        text = text.replace(
            old_imp,
            old_imp + "from tekla_link.bracing_flybrace_native import apply_all_bracing_flybrace_stiffeners_native\n",
            1,
        )
        notes.append("imported apply_all_bracing_flybrace_stiffeners_native")

    if "apply_all_bracing_flybrace_stiffeners_native(" not in text:
        anchor_commit = '    _prog(96, "ثبت نهایی تغییرات در پنجره Tekla (CommitChanges)...")\n'
        assert anchor_commit in text
        inj_bf = (
            '    gus_items = payload.get("gusset_plates") or []\n'
            '    fb_items = payload.get("fly_braces") or []\n'
            '    ws_items = payload.get("web_stiffeners") or []\n'
            '    bf_stats_dict: Dict[str, Any] = {}\n'
            '    if gus_items or fb_items or ws_items:\n'
            '        _prog(91, f"ساخت بومی گاست مهاربند ({len(gus_items)})، Fly-Brace ({len(fb_items)}) و سخت‌کننده جان ({len(ws_items)})...")\n'
            '        rt.model.CommitChanges()\n'
            '        bf_st = apply_all_bracing_flybrace_stiffeners_native(\n'
            '            rt, gus_items, fb_items, ws_items, part_by_scp_id=part_obj_by_id,\n'
            '            replace_existing=True, story_filter=str(payload.get("story_filter", "ALL")),\n'
            '            progress_cb=_prog, pct_start=91, pct_end=96,\n'
            '        )\n'
            '        bf_stats_dict = bf_st.to_dict()\n\n'
        )
        text = text.replace(anchor_commit, inj_bf + anchor_commit, 1)
        text = text.replace(
            '        "continuous_connections": cc_stats_dict,\n',
            '        "continuous_connections": cc_stats_dict,\n        "bracing_and_flybrace": bf_stats_dict,\n',
            1,
        )
        notes.append("executed native Tekla Phase 4 (Gussets + Fly-Braces + Web Stiffeners) in worker.py")

    return text, notes


def _patch_backend_api(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    if "include_gussets=" not in text:
        old_o = '                include_continuous_connections=bool(od.get("include_continuous_connections", True)),\n'
        new_o = (
            old_o
            + '                include_gussets=bool(od.get("include_gussets", True)),\n'
            + '                include_fly_braces=bool(od.get("include_fly_braces", True)),\n'
            + '                include_web_stiffeners=bool(od.get("include_web_stiffeners", True)),\n'
        )
        assert old_o in text
        text = text.replace(old_o, new_o, 1)
        notes.append("wired include_gussets, include_fly_braces & include_web_stiffeners options")

    if "if opts.include_fly_braces and not self.beam_bracing_results:" not in text:
        old_call = "            res = self._tekla_bridge.start_send_frame(\n"
        auto_p4 = (
            "            # محاسبه خودکار مهار جانبی تیرها (منوی ۸) و سخت‌کننده جان (منوی ۷) در صورت خالی بودن پیش از ارسال به Tekla\n"
            "            if opts.include_fly_braces and not self.beam_bracing_results:\n"
            "                try:\n"
            "                    from design.beam_bracing import design_beam_bracing_all\n"
            "                    self.beam_bracing_results = design_beam_bracing_all(self.snapshot, self.config.design)\n"
            "                except Exception as _fb_exc:\n"
            "                    self.log.warning(f'خطا در محاسبه خودکار Fly-Brace: {_fb_exc}')\n"
            "            if opts.include_web_stiffeners and not self.stiffener_results and self.typ_summary:\n"
            "                try:\n"
            "                    from design.beam_stiffeners import analyze_beam_stiffeners_all\n"
            "                    _tm_ws = {g.type_id: g.design_result for g in self.typ_summary.types}\n"
            "                    _cm_ws = {b: _tm_ws[t] for b, t in self.typ_summary.beam_to_type_id.items() if t in _tm_ws}\n"
            "                    self.stiffener_results = analyze_beam_stiffeners_all(self.snapshot, self.config.design, _cm_ws)\n"
            "                except Exception as _ws_exc:\n"
            "                    self.log.warning(f'خطا در محاسبه خودکار سخت‌کننده جان تیر: {_ws_exc}')\n"
        )
        assert old_call in text
        text = text.replace(old_call, auto_p4 + old_call, 1)
        notes.append("auto-computed Fly-Brace & Beam Web Stiffeners prior to Tekla send")

    if "gusset_results=self.gusset_results or None," not in text:
        old_cs = "                continuous_summary=self.continuous_summary,\n"
        new_cs = (
            old_cs
            + "                gusset_results=self.gusset_results or None,\n"
            + "                beam_bracing_results=self.beam_bracing_results or None,\n"
        )
        assert old_cs in text
        text = text.replace(old_cs, new_cs, 1)
        notes.append("passed gusset_results & beam_bracing_results into start_send_frame")

    return text, notes


def _patch_app_js(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    if "include_gussets:" not in text:
        old_pz = "      include_panel_zones: $('ifcPz') ? $('ifcPz').checked : true,\n"
        new_pz = (
            old_pz
            + "      include_gussets: $('ifcGusset') ? $('ifcGusset').checked : true,\n"
            + "      include_fly_braces: $('ifcFlyBrace') ? $('ifcFlyBrace').checked : true,\n"
            + "      include_web_stiffeners: $('ifcWebStiff') ? $('ifcWebStiff').checked : true,\n"
        )
        assert old_pz in text
        text = text.replace(old_pz, new_pz, 1)
        notes.append("wired ifcGusset, ifcFlyBrace & ifcWebStiff checkboxes to Tekla Live Bridge")

    if "const bf = s.bracing_and_flybrace || {};" not in text:
        old_cc = "            const cc = s.continuous_connections || {};\n"
        if old_cc in text:
            text = text.replace(old_cc, old_cc + "            const bf = s.bracing_and_flybrace || {};\n", 1)
            text = text.replace(
                "پیوسته:${cc.built_crossings || 0}",
                "پیوسته:${cc.built_crossings || 0}، گاست:${bf.gussets_built || 0}، FlyBrace:${bf.flybraces_built || 0}",
                1,
            )
            notes.append("displayed gusset & Fly-Brace counts in completion toast")

    return text, notes


def main() -> None:
    print("=" * 94)
    print("فاز ۴ پل زنده Tekla Structures: ورق گاست مهاربند + مهار جانبی تیر (Fly-Brace) + سخت‌کننده جان تیر")
    print("=" * 94)
    _write_new_module("tekla_link/bracing_flybrace_native.py", BRACING_FLYBRACE_NATIVE_PY)
    _patch_file("tekla_link/payload_builder.py", _patch_payload_builder, check_py=True)
    _patch_file("tekla_link/__init__.py", _patch_tekla_init, check_py=True)
    _patch_file("tekla_link/worker.py", _patch_worker, check_py=True)
    _patch_file("ui_web/backend_api.py", _patch_backend_api, check_py=True)
    _patch_file("ui_web/assets/app.js", _patch_app_js, check_py=False)
    print("=" * 94)
    print("✔ فاز ۴ پل زنده Tekla با موفقیت نصب شد! حالا 'python main.py' را اجرا کن:")
    print("  در منوی ۱۰ با تیک‌های «ورق گاست مهاربند»، «مهار جانبی تیر (Fly-Brace)» و «سخت‌کننده جان تیر» دکمه سبز Tekla را بزن!")


if __name__ == "__main__":
    main()
