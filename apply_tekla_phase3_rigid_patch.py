# -*- coding: utf-8 -*-
"""
apply_tekla_phase3_rigid_patch.py
پچ یک‌مرحله‌ای فعال‌سازی فاز ۳ بومی Tekla Structures:
  - اتصالات صلب لرزه‌ای بومی (WFP ذوزنقه‌ای، BFP پیچی، RBS با برش کمانی Boolean، TREE_SPLICE با وصله دوبرشه)
  - چشمه اتصال بومی ستون‌ها (دیافراگم داخلی BOX با پخ ۴۵ درجه، ورق پیوستگی و مضاعف جان H، ربع‌صفحه‌های CRS)
"""

from __future__ import annotations

import py_compile
from pathlib import Path
from typing import List, Tuple

PB_RIGID_AND_PZ_BLOCK = '    rigid_conns_out: List[Dict[str, Any]] = []\n    if opts.include_rigid_connections and typ_summary and getattr(typ_summary, "types", None):\n        tmap_r = {g.type_id: g for g in typ_summary.types}\n        bm_to_tid = getattr(typ_summary, "beam_to_type_id", None) or {}\n        for bm in snap.beams.values():\n            if (bm.story or "STORY1") not in valid_stories:\n                continue\n            tid_r = bm_to_tid.get(bm.name)\n            if not tid_r or tid_r not in tmap_r:\n                continue\n            grp_r = tmap_r[tid_r]\n            dr_r = getattr(grp_r, "design_result", None)\n            if dr_r is None:\n                continue\n            rb_r = resolver.resolve_beam(bm)\n            if rb_r is None:\n                continue\n            ct_r = (getattr(dr_r, "conn_type", "") or "WFP").upper()\n            for etag_r, eg_r in (("I", rb_r.end_i), ("J", rb_r.end_j)):\n                if eg_r.support_kind != "COLUMN" or not eg_r.support_name:\n                    continue\n                p_nd_r = rb_r.cl_p_i_mm if etag_r == "I" else rb_r.cl_p_j_mm\n                u_in_r = rb_r.u_axis if etag_r == "I" else (-rb_r.u_axis[0], -rb_r.u_axis[1], -rb_r.u_axis[2])\n                vx_in_r = rb_r.vx_width if etag_r == "I" else (-rb_r.vx_width[0], -rb_r.vx_width[1], -rb_r.vx_width[2])\n                rigid_conns_out.append({\n                    "beam_id": bm.name,\n                    "beam_label": bm.label,\n                    "story": rb_r.story,\n                    "end_tag": etag_r,\n                    "support_id": eg_r.support_name,\n                    "conn_type": ct_r,\n                    "type_id": tid_r,\n                    "p_node": [round(p_nd_r[0], 2), round(p_nd_r[1], 2), round(p_nd_r[2], 2)],\n                    "u_in": [round(u_in_r[0], 6), round(u_in_r[1], 6), round(u_in_r[2], 6)],\n                    "vx_in": [round(vx_in_r[0], 6), round(vx_in_r[1], 6), round(vx_in_r[2], 6)],\n                    "vy_up": [round(rb_r.vy_up[0], 6), round(rb_r.vy_up[1], 6), round(rb_r.vy_up[2], 6)],\n                    "d_mm": round(rb_r.d_mm, 1),\n                    "bf_mm": round(rb_r.bf_mm, 1),\n                    "tf_mm": round(rb_r.tf_mm, 1),\n                    "tw_mm": round(rb_r.tw_mm, 1),\n                    "face_mm": float(eg_r.support_face_mm or 0.0),\n                    "length_net_mm": round(rb_r.length_net_mm, 1),\n                    "flange_connection": dict(getattr(dr_r, "flange_connection", None) or {}),\n                    "web_connection": dict(getattr(dr_r, "web_connection", None) or {}),\n                    "geometry": dict(getattr(dr_r, "geometry", None) or {}),\n                })\n\n    panel_zones_out: List[Dict[str, Any]] = []\n    if opts.include_panel_zones and pz_results:\n        from bim.geometry_engine import column_ref_x\n        resolved_bms_map = {}\n        for bm_p in snap.beams.values():\n            if (bm_p.story or "STORY1") in valid_stories:\n                rbp = resolver.resolve_beam(bm_p)\n                if rbp is not None:\n                    resolved_bms_map[bm_p.name] = rbp\n        for pzr in pz_results:\n            jnt = snap.joints.get(getattr(pzr, "joint_name", ""))\n            if jnt is None:\n                continue\n            col_id = getattr(pzr, "bottom_col_name", "") or jnt.column_below or jnt.column_above\n            col = snap.columns.get(col_id) if col_id else None\n            if col is None or col.section is None or not col.section.is_valid_geometry:\n                continue\n            if (col.story or "STORY1") not in valid_stories:\n                continue\n            dx_r = getattr(pzr, "dir_x", None)\n            dy_r = getattr(pzr, "dir_y", None)\n            t_cp = max(\n                float(getattr(dx_r, "t_continuity_selected_mm", 0.0) or 0.0) if dx_r else 0.0,\n                float(getattr(dy_r, "t_continuity_selected_mm", 0.0) or 0.0) if dy_r else 0.0,\n            )\n            dm_x = (getattr(dx_r, "doubler_mode", "NONE") or "NONE") if dx_r else "NONE"\n            dm_y = (getattr(dy_r, "doubler_mode", "NONE") or "NONE") if dy_r else "NONE"\n            t_db = max(\n                float(getattr(dx_r, "t_doubler_each_mm", 0.0) or 0.0) if (dx_r and dm_x == "WEB_DOUBLER_PLATE") else 0.0,\n                float(getattr(dy_r, "t_doubler_each_mm", 0.0) or 0.0) if (dy_r and dm_y == "WEB_DOUBLER_PLATE") else 0.0,\n            )\n            if t_cp < 6.0 and t_db < 4.0:\n                continue\n            sec_c = col.section\n            fam_c = (sec_c.shape_family or "I").upper()\n            nu_c = (sec_c.name or "").upper()\n            if fam_c == "BOX" or nu_c.startswith(("BOX", "CFT", "HSS")):\n                cfam = "BOX"\n            elif fam_c in ("CRS", "CRS_ASYM") or nu_c.startswith("CRS"):\n                cfam = "CRS"\n            else:\n                cfam = "H"\n            # تراز دقیق بال بالا و پایین تیر حاکم در گره\n            j_z = jnt.coord[2] * 1000.0\n            max_d_b, best_tf_b, best_tos_b = 0.0, 14.0, j_z\n            for bnm_j in list(jnt.x_beams) + list(jnt.y_beams):\n                rb_j = resolved_bms_map.get(bnm_j)\n                if rb_j is not None and rb_j.d_mm > max_d_b:\n                    max_d_b, best_tf_b = rb_j.d_mm, rb_j.tf_mm\n                    best_tos_b = 0.5 * (rb_j.tos_z_i_mm + rb_j.tos_z_j_mm)\n            if max_d_b < 100.0:\n                max_d_b = 400.0\n            z_top_c = best_tos_b - 0.5 * best_tf_b\n            z_bot_c = best_tos_b - max_d_b + 0.5 * best_tf_b\n            rx_c = column_ref_x(col.local_angle_deg)\n            ly_c = (-rx_c[1], rx_c[0], 0.0)\n            mat_c = col.material.name if col.material else (sec_c.material_name or "ST37")\n            panel_zones_out.append({\n                "joint_name": jnt.name,\n                "col_id": col.name,\n                "story": col.story or "STORY1",\n                "col_family": cfam,\n                "material": mat_c,\n                "cx_mm": round(jnt.coord[0] * 1000.0, 2),\n                "cy_mm": round(jnt.coord[1] * 1000.0, 2),\n                "z_top_mm": round(z_top_c, 2),\n                "z_bot_mm": round(z_bot_c, 2),\n                "d_c_mm": round(max(120.0, sec_c.d * 1000.0), 1),\n                "bf_c_mm": round(max(120.0, (sec_c.bf if sec_c.bf > 0 else sec_c.d) * 1000.0), 1),\n                "tw_c_mm": round(max(8.0, sec_c.tw * 1000.0), 1),\n                "tf_c_mm": round(max(10.0, sec_c.tf * 1000.0), 1),\n                "rx": [round(rx_c[0], 6), round(rx_c[1], 6), 0.0],\n                "ly": [round(ly_c[0], 6), round(ly_c[1], 6), 0.0],\n                "t_cp_mm": round(t_cp, 1),\n                "t_db_mm": round(t_db, 1),\n                "n_doublers": 2,\n            })\n'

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
        print(f"[OK  ] {rel_path}: قبلاً اعمال شده است.")
        return
    bak = p.with_suffix(p.suffix + ".p3rigid.bak")
    if not bak.exists():
        bak.write_bytes(p.read_bytes())
    _write_lf(p, upd)
    if check_py:
        try:
            py_compile.compile(str(p), doraise=True)
        except Exception as exc:
            _write_lf(p, orig)
            raise RuntimeError(f"خطای سینتکس در {rel_path} (بازگردانی شد): {exc}") from exc
    print(f"[DONE] {rel_path}: {', '.join(notes)}")


def _patch_payload_builder(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    if "include_rigid_connections: bool = True" not in text:
        old_o = "    include_simple_connections: bool = True\n"
        new_o = (
            old_o
            + "    include_rigid_connections: bool = True\n"
            + "    include_panel_zones: bool = True\n"
        )
        if old_o in text:
            text = text.replace(old_o, new_o, 1)
            notes.append("added include_rigid_connections & include_panel_zones to TeklaTransferOptions")

    if "pz_results: Optional[Sequence[Any]] = None" not in text:
        old_sig = "    stiffener_results: Optional[Sequence[Any]] = None,\n"
        if old_sig in text:
            text = text.replace(old_sig, old_sig + "    pz_results: Optional[Sequence[Any]] = None,\n", 1)
            notes.append("added pz_results argument to build_tekla_frame_payload")

    if "rigid_conns_out: List[Dict[str, Any]] = []" not in text:
        anchor_ret = '    return {\n        "schema_version": "1.0",\n'
        if anchor_ret in text:
            text = text.replace(anchor_ret, PB_RIGID_AND_PZ_BLOCK + "\n" + anchor_ret, 1)
            notes.append("built rigid_connections (WFP/BFP/RBS/TREE_SPLICE) & panel_zones (BOX/H/CRS) payloads")

    if '"rigid_connections":' not in text:
        old_r = '        "simple_connections": simple_conns_out,\n'
        new_r = (
            old_r
            + '        "rigid_connections": rigid_conns_out,\n'
            + '        "panel_zones": panel_zones_out,\n'
        )
        if old_r in text:
            text = text.replace(old_r, new_r, 1)
            notes.append("exported rigid_connections & panel_zones in payload dict")

    return text, notes


def _patch_init(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    if "pz_results: Optional[Sequence[Any]] = None" not in text:
        old_s = "        stiffener_results: Optional[Sequence[Any]] = None,\n"
        if old_s in text:
            text = text.replace(old_s, old_s + "        pz_results: Optional[Sequence[Any]] = None,\n", 1)
            notes.append("added pz_results parameter to TeklaLiveBridgeController.start_send_frame")

    if "pz_results=pz_results," not in text:
        old_c = "            stiffener_results=stiffener_results,\n"
        if old_c in text:
            text = text.replace(old_c, old_c + "            pz_results=pz_results,\n", 1)
            notes.append("forwarded pz_results into build_tekla_frame_payload")

    if '"rigid_connections": len(payload.get("rigid_connections") or [])' not in text:
        old_cnt = '                "simple_connections": len(payload.get("simple_connections") or []),\n'
        new_cnt = (
            old_cnt
            + '                "rigid_connections": len(payload.get("rigid_connections") or []),\n'
            + '                "panel_zones": len(payload.get("panel_zones") or []),\n'
        )
        if old_cnt in text:
            text = text.replace(old_cnt, new_cnt, 1)
            notes.append("reported rigid_connections & panel_zones counts")

    if 'rc = st.get("rigid_and_pz")' not in text:
        old_m = '                        re_txt = f" | بازاستفاده اسکلت:{st.get(\'reused_members\',0)}" if st.get("reused_members", 0) > 0 else ""\n'
        new_m = (
            old_m
            + '                        rc = st.get("rigid_and_pz") or {}\n'
            + '                        rc_txt = f" | صلب:{rc.get(\'rigid_built\',0)}، چشمه:{rc.get(\'pz_joints_built\',0)} (ورق:{rc.get(\'rigid_plates\',0)+rc.get(\'pz_plates\',0)}، RBS:{rc.get(\'rbs_cuts\',0)})" if rc else ""\n'
        )
        if old_m in text:
            text = text.replace(old_m, new_m, 1)
            text = text.replace("{re_txt}{sc_txt})", "{re_txt}{sc_txt}{rc_txt})", 1)
            notes.append("included rigid & panel-zone counts in Tekla live status message")

    return text, notes


def _patch_worker(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    if "from tekla_link.conn_rigid_native import apply_all_rigid_and_panel_zones_native" not in text:
        old_imp = "from tekla_link.conn_simple_native import apply_all_simple_connections_native, index_existing_tekla_parts\n"
        if old_imp in text:
            text = text.replace(
                old_imp,
                old_imp + "from tekla_link.conn_rigid_native import apply_all_rigid_and_panel_zones_native\n",
                1,
            )
            notes.append("imported apply_all_rigid_and_panel_zones_native")

    if "apply_all_rigid_and_panel_zones_native(" not in text:
        anchor_post = '    _prog(96, "ثبت نهایی تغییرات در پنجره Tekla (CommitChanges)...")\n'
        if anchor_post in text:
            inject_p3 = (
                '    rigid_items = payload.get("rigid_connections") or []\n'
                '    pz_items = payload.get("panel_zones") or []\n'
                '    rc_stats_dict: Dict[str, Any] = {}\n'
                '    if rigid_items or pz_items:\n'
                '        _prog(78, f"ساخت بومی {len(rigid_items)} اتصال صلب (WFP/BFP/RBS/Tree) و {len(pz_items)} چشمه اتصال ستون...")\n'
                '        rt.model.CommitChanges()\n'
                '        rc_st = apply_all_rigid_and_panel_zones_native(\n'
                '            rt, rigid_items, pz_items, part_by_scp_id=part_obj_by_id,\n'
                '            replace_existing=True, story_filter=str(payload.get("story_filter", "ALL")),\n'
                '            progress_cb=_prog, pct_start=78, pct_end=95,\n'
                '        )\n'
                '        rc_stats_dict = rc_st.to_dict()\n\n'
            )
            text = text.replace(anchor_post, inject_p3 + anchor_post, 1)
            text = text.replace(
                '        "simple_connections": sc_stats_dict,\n',
                '        "simple_connections": sc_stats_dict,\n        "rigid_and_pz": rc_stats_dict,\n',
                1,
            )
            notes.append("executed Phase 3 native rigid connections & panel zones in worker.py")

    return text, notes


def _patch_backend_api(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    old_o = (
        '                include_simple_connections=bool(od.get("include_simple_connections", True)),\n'
        '                align_tos=True,\n'
    )
    new_o = (
        '                include_simple_connections=bool(od.get("include_simple_connections", True)),\n'
        '                include_rigid_connections=bool(od.get("include_rigid_connections", True)),\n'
        '                include_panel_zones=bool(od.get("include_panel_zones", True)),\n'
        '                align_tos=True,\n'
    )
    if old_o in text:
        text = text.replace(old_o, new_o, 1)
        notes.append("passed include_rigid_connections & include_panel_zones in start_send_to_tekla_live")

    old_s = (
        "                stiffener_results=self.stiffener_results or None,\n"
        "                options=opts,\n"
    )
    new_s = (
        "                stiffener_results=self.stiffener_results or None,\n"
        "                pz_results=self.pz_results or None,\n"
        "                options=opts,\n"
    )
    if old_s in text and "pz_results=self.pz_results or None," not in text:
        text = text.replace(old_s, new_s, 1)
        notes.append("passed self.pz_results into start_send_frame")

    return text, notes


def _patch_app_js(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    old_o = (
        "      include_simple_connections: $('ifcSimple') ? $('ifcSimple').checked : true,\n"
        "    };\n"
    )
    new_o = (
        "      include_simple_connections: $('ifcSimple') ? $('ifcSimple').checked : true,\n"
        "      include_rigid_connections: $('ifcRigid') ? $('ifcRigid').checked : true,\n"
        "      include_panel_zones: $('ifcPanelZone') ? $('ifcPanelZone').checked : true,\n"
        "    };\n"
    )
    if old_o in text:
        text = text.replace(old_o, new_o, 1)
        notes.append("wired ifcRigid & ifcPanelZone checkboxes to sendToTeklaLive")

    if "const rc = s.rigid_and_pz || {};" not in text:
        old_t = "            const sc = s.simple_connections || {};\n"
        new_t = (
            old_t
            + "            const rc = s.rigid_and_pz || {};\n"
        )
        if old_t in text:
            text = text.replace(old_t, new_t, 1)
            text = text.replace(
                "اتصالات مفصلی:${sc.built_ends || 0}",
                "مفصلی:${sc.built_ends || 0}، صلب:${rc.rigid_built || 0}، چشمه:${rc.pz_joints_built || 0}",
                1,
            )
            notes.append("displayed rigid & panel-zone counts in completion toast")

    return text, notes


def main() -> None:
    print("=" * 94)
    print("فاز ۳ Tekla Open API: نصب بومی اتصالات صلب (WFP / BFP / RBS / TREE_SPLICE) + چشمه اتصال ستون‌ها")
    print("=" * 94)
    if not Path("tekla_link/conn_rigid_native.py").exists():
        raise FileNotFoundError(
            "فایل tekla_link/conn_rigid_native.py پیدا نشد! ابتدا آن را داخل پوشه tekla_link/ کپی کنید."
        )
    _patch_file("tekla_link/payload_builder.py", _patch_payload_builder, check_py=True)
    _patch_file("tekla_link/__init__.py", _patch_init, check_py=True)
    _patch_file("tekla_link/worker.py", _patch_worker, check_py=True)
    _patch_file("ui_web/backend_api.py", _patch_backend_api, check_py=True)
    _patch_file("ui_web/assets/app.js", _patch_app_js, check_py=False)
    print("=" * 94)
    print("✔ فاز ۳ با موفقیت نصب شد! حالا 'python main.py' را اجرا کن، در منوی ۳ و ۴ طراحی صلب و چشمه اتصال را بزن")
    print("  و در منوی ۱۰ دکمه سبز '⚡ ارسال بومی به Tekla Structures' را کلیک کن!")


if __name__ == "__main__":
    main()
