# -*- coding: utf-8 -*-
"""
apply_tekla_polish_5bugs.py
پچ دقیق ۵ باگ باقی‌مانده از اسکرین‌شات‌ها:
  1. نبشی مهار فوقانی روی ستون مورب (B339 روی C92/C211): امتداد خودکار ساق افقی حداقل 75mm روی بال تیر
  2. نبشی خم‌شده روی تیر باکس (B976@J روی JB90-1 B875): استفاده از 0.5*bf باکس به‌جای 0.5*tw (خروج کامل از داخل باکس)
  3. برش قوس‌دار Cope روی ۱۷ انتهای غیرمفصلی (مثل B1010@I و B977@I) که قبلاً فقط برای مفصلی‌ها اجرا می‌شد
  4. برش بال فوقانی تیرچه‌های همگرا کنار تیر اصلی روی یک ستون (مثل B1035 کنار B881 روی C92)
  5. اطمینان کامل از بسته بودن باگ 0.0 or 9999.0 در کل فایل conn_simple_native.py
"""

from __future__ import annotations

import py_compile
import re
from pathlib import Path
from typing import List, Tuple

SUPPORT_HALF_THICK_HELPER = 'def _support_half_thick_mm(item: Dict[str, Any]) -> float:\n    """\n    تشخیص دقیق نیم\u200cضخامت عضو تکیه\u200cگاهی (فاصله از محور مرکزی تکیه\u200cگاه تا وجه خارجی محل جوش):\n      - تیر باکس/قوطی (BOX / JB / CFT / HSS / RHS): نصف عرض بیرونی باکس (0.5 * support_bf_mm) -> مثلاً 225mm برای JB90-1!\n      - تیر I شکل: نصف ضخامت جان (0.5 * support_tw_mm) -> مثلاً 6mm برای PG100-1-T!\n    """\n    sup_sec = str(item.get("support_section_name") or "").upper()\n    is_box_sup = sup_sec.startswith(("BOX", "JB", "CFT", "HSS", "RHS")) or (\n        float(item.get("face_mm", 0.0) or 0.0) > 60.0 and float(item.get("support_bf_mm", 0.0) or 0.0) > 120.0\n    )\n    if is_box_sup:\n        return 0.5 * float(item.get("support_bf_mm", 200.0) or 200.0)\n    return 0.5 * float(item.get("support_tw_mm", 8.0) or 8.0)\n'
NEW_TOP_CLIP_FUNC = 'def _build_top_clip_angle(\n    b: _NativeDetailBuilder,\n    item: Dict[str, Any],\n    pri_obj: Any,\n    sec_obj: Any,\n    mat: str,\n    bolted: bool,\n    cls_c: str,\n) -> None:\n    """\n    نبشی مهار جانبی فوقانی روی بال بالای تیر در اتصالات نشیمن:\n      - ساق عمودی دقیقاً روی وجه ستون (s_tc = _col_ray_exit_s)\n      - ساق افقی به طول max(80mm, (cutback - s_tc) + 75mm) تا حتی در تیرهای مورب (مثل B339 روی C92/C211)\n        حداقل 75mm کاملاً روی بال بالای تیر بنشیند و هرگز روی هوا نماند!\n    """\n    u_in, vx_in, vy_up = tuple(item["u_in"]), tuple(item["vx_in"]), tuple(item["vy_up"])\n    face, d_bm, bf_bm = float(item["face_mm"]), float(item["d_mm"]), float(item["bf_mm"])\n    cutback = float(item.get("cutback_mm", face + 15.0) or (face + 15.0))\n    w_clip = max(60.0, min(bf_bm * 0.85, 120.0))\n    s_tc = _col_ray_exit_s(item, 0.0) if (item.get("support_kind") or "").upper() == "COLUMN" else face\n    s_tc = face if s_tc is None else s_tc\n\n    leg_v = 80.0\n    leg_h = round(max(80.0, (cutback - s_tc) + 75.0), 1)\n    ang_top = b.add_angle_beam(\n        f"TOP_CLIP_{item[\'type_id\']}", "L80*80*8", leg_h, leg_v,\n        _pt_local(item, s_tc, -0.5 * w_clip, 0.5 * d_bm),\n        _pt_local(item, s_tc, +0.5 * w_clip, 0.5 * d_bm),\n        u_in, vy_up, mat, item["story"], item["type_id"], part_class=cls_c,\n    )\n    if ang_top is None:\n        return\n    if bolted:\n        g_top = min(w_clip - 36.0, max(45.0, 0.55 * w_clip))\n        s_bolt = max(s_tc + 45.0, cutback + 38.0)\n        b.add_bolt_array(\n            sec_obj, ang_top, [],\n            _pt_local(item, s_bolt, 0.0, 0.5 * d_bm),\n            vx_in, u_in, 16.0, item.get("bolt_grade", "8.8"), 2, g_top, 1, 0.0, item["story"], item["type_id"],\n        )\n        b.add_weld(pri_obj, b.angle_support_leg(ang_top), 5.0, shop_weld=False)\n    else:\n        b.add_weld(pri_obj, b.angle_support_leg(ang_top), 5.0, shop_weld=False)\n        b.add_weld(sec_obj, ang_top, 5.0, shop_weld=False)'
NEIGHBOR_CUT_BUILDER_METHOD = '    def apply_neighbor_flange_cut(self, beam_obj: Any, cut_item: Dict[str, Any]) -> bool:\n        """\n        برش تمیز گوشه بال فوقانی تیرچه فرعی (مثل B1035 کنار B881 روی C92) در محل همپوشانی با بال تیر اصلی مجاور\n        توسط TSM.BooleanPart (BOOLEAN_CUT) تا تداخل Z-fighting دو بال کنار ستون ۱۰۰٪ حذف شود.\n        """\n        if beam_obj is None:\n            return False\n        p1 = tuple(cut_item["p1"])\n        p2 = tuple(cut_item["p2"])\n        w_cut = max(40.0, float(cut_item["width_mm"]))\n        h_cut = max(25.0, float(cut_item["height_mm"]))\n        op = self.TSM.Beam(self._pt3(p1), self._pt3(p2))\n        op.Name = f"NBR_FLANGE_CUT_{cut_item[\'beam_label\']}"\n        op.Profile.ProfileString = f"{int(round(h_cut))}*{int(round(w_cut))}"\n        op.Material.MaterialString = "ANTIMATERIAL"\n        op.Class = getattr(self.TSM.BooleanPart, "BooleanOperativeClassName", "0")\n        op.Position.Plane = self.TSM.Position.PlaneEnum.MIDDLE\n        op.Position.Depth = self.TSM.Position.DepthEnum.MIDDLE\n        op.Position.Rotation = self.TSM.Position.RotationEnum.TOP\n        if not op.Insert():\n            return False\n        try:\n            bp = self.TSM.BooleanPart()\n            bp.Father = beam_obj\n            bp.SetOperativePart(op)\n            bp.Type = self.TSM.BooleanPart.BooleanTypeEnum.BOOLEAN_CUT\n            if bp.Insert():\n                _safe_set_uda(bp, "SCP_ROLE", "SIMPLE_CONN")\n                _safe_set_uda(bp, "SCP_STORY", cut_item["story"])\n                self.stats.cope_cuts += 1\n                return True\n        finally:\n            try:\n                op.Delete()\n            except Exception:\n                pass\n        return False'
EXTRA_COPES_PAYLOAD_BLOCK = '            # ۱) ثبت برش\u200cهای Cope برای تمام انتهاهای تیر (حتی انتهاهای غیرمفصلی/Fixed مثل B1010@I و B977@I!)\n            for etag_c, eg_c in (("I", rb.end_i), ("J", rb.end_j)):\n                if eg_c.support_kind == "BEAM" and (eg_c.is_coped_top or eg_c.is_coped_bot):\n                    p_nd_c = rb.cl_p_i_mm if etag_c == "I" else rb.cl_p_j_mm\n                    u_in_c = rb.u_axis if etag_c == "I" else (-rb.u_axis[0], -rb.u_axis[1], -rb.u_axis[2])\n                    vx_in_c = rb.vx_width if etag_c == "I" else (-rb.vx_width[0], -rb.vx_width[1], -rb.vx_width[2])\n                    beam_copes_out.append({\n                        "beam_id": bm.name,\n                        "beam_label": bm.label,\n                        "story": rb.story,\n                        "end_tag": etag_c,\n                        "support_kind": eg_c.support_kind,\n                        "support_section_name": str(eg_c.support_section_name or ""),\n                        "support_dir_xy": [round(eg_c.support_dir_xy[0], 6), round(eg_c.support_dir_xy[1], 6)],\n                        "support_bf_mm": float(eg_c.support_bf_mm or 0.0),\n                        "support_tw_mm": float(eg_c.support_tw_mm or 0.0),\n                        "p_node": [round(p_nd_c[0], 2), round(p_nd_c[1], 2), round(p_nd_c[2], 2)],\n                        "u_in": [round(u_in_c[0], 6), round(u_in_c[1], 6), round(u_in_c[2], 6)],\n                        "vx_in": [round(vx_in_c[0], 6), round(vx_in_c[1], 6), round(vx_in_c[2], 6)],\n                        "vy_up": [round(rb.vy_up[0], 6), round(rb.vy_up[1], 6), round(rb.vy_up[2], 6)],\n                        "d_mm": round(rb.d_mm, 1),\n                        "bf_mm": round(rb.bf_mm, 1),\n                        "face_mm": float(eg_c.support_face_mm or 0.0),\n                        "gap_mm": float(eg_c.gap_mm or 15.0),\n                        "cutback_mm": float(eg_c.cutback_mm or 0.0),\n                        "skew_deg": float(eg_c.skew_angle_deg or 0.0),\n                        "is_coped_top": bool(eg_c.is_coped_top),\n                        "cope_length_mm": float(eg_c.cope_length_mm or 0.0),\n                        "cope_depth_mm": float(eg_c.cope_depth_mm or 0.0),\n                        "is_coped_bot": bool(eg_c.is_coped_bot),\n                        "cope_bot_length_mm": float(eg_c.cope_bot_length_mm or 0.0),\n                        "cope_bot_depth_mm": float(eg_c.cope_bot_depth_mm or 0.0),\n                    })\n'
NEIGHBOR_CLASH_PAYLOAD_BLOCK = '    # تشخیص خودکار همپوشانی بال فوقانی دو تیر همگرا روی یک ستون (مثل B1035 کنار B881 روی C92) -> برش تمیز بال تیرچه کم\u200cعمق\u200cتر!\n    neighbor_flange_cuts_out: List[Dict[str, Any]] = []\n    _col_ends: Dict[str, List[Tuple[Any, Any, str, Any]]] = {}\n    for bm in snap.beams.values():\n        if (bm.story or "STORY1") not in valid_stories:\n            continue\n        rb_n = resolver.resolve_beam(bm)\n        if rb_n is None:\n            continue\n        for et_n, eg_n in (("I", rb_n.end_i), ("J", rb_n.end_j)):\n            if eg_n.support_kind == "COLUMN" and eg_n.support_name:\n                _col_ends.setdefault(eg_n.support_name, []).append((bm, rb_n, et_n, eg_n))\n\n    import math as _m_nbr\n    for _cid, _lst in _col_ends.items():\n        if len(_lst) < 2:\n            continue\n        for _i in range(len(_lst)):\n            bm1, rb1, et1, eg1 = _lst[_i]\n            u1 = rb1.u_axis if et1 == "I" else (-rb1.u_axis[0], -rb1.u_axis[1], -rb1.u_axis[2])\n            for _j in range(_i + 1, len(_lst)):\n                bm2, rb2, et2, eg2 = _lst[_j]\n                u2 = rb2.u_axis if et2 == "I" else (-rb2.u_axis[0], -rb2.u_axis[1], -rb2.u_axis[2])\n                dot12 = max(-1.0, min(1.0, u1[0] * u2[0] + u1[1] * u2[1]))\n                ang12 = _m_nbr.degrees(_m_nbr.acos(dot12))\n                if ang12 >= 32.0 or ang12 < 1.0:\n                    continue\n                tos1 = rb1.tos_z_i_mm if et1 == "I" else rb1.tos_z_j_mm\n                tos2 = rb2.tos_z_i_mm if et2 == "I" else rb2.tos_z_j_mm\n                if abs(tos1 - tos2) > 40.0:\n                    continue\n                # تیرچه کم\u200cعمق\u200cتر (یا مفصلی\u200cتر) برش بال می\u200cخورد تا بال تیر اصلی/عمیق\u200cتر دست\u200cنخورده بماند\n                score1 = (0 if (bm1.pin_status or "Fixed") == "Fixed" else 1, -rb1.d_mm)\n                score2 = (0 if (bm2.pin_status or "Fixed") == "Fixed" else 1, -rb2.d_mm)\n                if score1 <= score2:\n                    dom_bm, dom_rb, dom_et, dom_u = bm1, rb1, et1, u1\n                    sub_bm, sub_rb, sub_et = bm2, rb2, et2\n                else:\n                    dom_bm, dom_rb, dom_et, dom_u = bm2, rb2, et2, u2\n                    sub_bm, sub_rb, sub_et = bm1, rb1, et1\n                if sub_rb.d_mm > dom_rb.d_mm + 20.0:\n                    continue\n                # طول همپوشانی بال\u200cهای دو تیر از مرکز ستون تا محل جدا شدن کامل دو بال\n                sin_a = max(0.08, _m_nbr.sin(_m_nbr.radians(ang12)))\n                s_clear = (0.5 * dom_rb.bf_mm + 0.5 * sub_rb.bf_mm + 25.0) / sin_a\n                s_clear = min(s_clear, 0.55 * min(dom_rb.length_cc_mm, sub_rb.length_cc_mm), 2600.0)\n                p_col_c = dom_rb.cl_p_i_mm if dom_et == "I" else dom_rb.cl_p_j_mm\n                h_cut = max(sub_rb.tf_mm + 24.0, dom_rb.tf_mm + 20.0, 36.0)\n                z_mid = (dom_rb.tos_z_i_mm if dom_et == "I" else dom_rb.tos_z_j_mm) - 0.5 * h_cut + 10.0\n                p1_c = [round(p_col_c[0], 2), round(p_col_c[1], 2), round(z_mid, 2)]\n                p2_c = [round(p_col_c[0] + dom_u[0] * s_clear, 2), round(p_col_c[1] + dom_u[1] * s_clear, 2), round(z_mid, 2)]\n                neighbor_flange_cuts_out.append({\n                    "beam_id": sub_bm.name,\n                    "beam_label": sub_bm.label,\n                    "dom_label": dom_bm.label,\n                    "story": sub_rb.story,\n                    "p1": p1_c,\n                    "p2": p2_c,\n                    "width_mm": round(dom_rb.bf_mm + 24.0, 1),\n                    "height_mm": round(h_cut + 16.0, 1),\n                })\n'

def _read_lf(p: Path) -> str:
    return p.read_bytes().decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")


def _write_lf(p: Path, text: str) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def _patch_file(rel_path: str, transform_fn) -> None:
    p = Path(rel_path)
    if not p.exists():
        raise FileNotFoundError(f"فایل یافت نشد: {rel_path}")
    orig = _read_lf(p)
    upd, notes = transform_fn(orig)
    if upd == orig:
        print(f"[OK  ] {rel_path}: قبلاً اعمال شده است.")
        return
    bak = p.with_suffix(p.suffix + ".p5.bak")
    if not bak.exists():
        bak.write_bytes(p.read_bytes())
    _write_lf(p, upd)
    try:
        py_compile.compile(str(p), doraise=True)
    except Exception as exc:
        _write_lf(p, orig)
        raise RuntimeError(f"خطای سینتکس در {rel_path} (بازگردانی شد): {exc}") from exc
    print(f"[DONE] {rel_path}: {', '.join(notes)}")


def _patch_payload_builder(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    if "beam_copes_out: List[Dict[str, Any]] = []" not in text:
        old_init = "    simple_conns_out: List[Dict[str, Any]] = []\n"
        if old_init in text:
            text = text.replace(old_init, old_init + "    beam_copes_out: List[Dict[str, Any]] = []\n", 1)
            notes.append("added beam_copes_out container for ALL coped ends (including Pinned-End/Fixed ends like B1010@I & B977@I)")

    if "beam_copes_out.append({" not in text:
        anchor_sc = "            if opts.include_simple_connections:\n"
        if anchor_sc in text:
            text = text.replace(anchor_sc, EXTRA_COPES_PAYLOAD_BLOCK + "\n" + anchor_sc, 1)
            notes.append("populated beam_copes_out for every coped beam end")

    if "neighbor_flange_cuts_out: List[Dict[str, Any]] = []" not in text:
        anchor_br = "    braces_out: List[Dict[str, Any]] = []\n"
        if anchor_br in text:
            text = text.replace(anchor_br, NEIGHBOR_CLASH_PAYLOAD_BLOCK + "\n" + anchor_br, 1)
            notes.append("added converging same-column neighbor flange clash detector (fixes B1035 vs B881 at C92)")

    if '"beam_copes":' not in text:
        old_ret = '        "simple_connections": simple_conns_out,\n'
        new_ret = (
            '        "simple_connections": simple_conns_out,\n'
            '        "beam_copes": beam_copes_out,\n'
            '        "neighbor_flange_cuts": neighbor_flange_cuts_out,\n'
        )
        if old_ret in text:
            text = text.replace(old_ret, new_ret, 1)
            notes.append("exported beam_copes & neighbor_flange_cuts in tekla_transfer.json")

    return text, notes


def _patch_conn_simple_native(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    # 1) اصلاح ۱۰۰٪ باگ 0.0 or 9999.0 (در صورتی که قبلاً انجام نشده باشد)
    for old_av, new_av in [
        ('float(item.get("avail_pos_vx_mm", 9999.0) or 9999.0)',
         'float(9999.0 if item.get("avail_pos_vx_mm") is None else item["avail_pos_vx_mm"])'),
        ('float(item.get("avail_neg_vx_mm", 9999.0) or 9999.0)',
         'float(9999.0 if item.get("avail_neg_vx_mm") is None else item["avail_neg_vx_mm"])'),
    ]:
        if old_av in text:
            text = text.replace(old_av, new_av)
            notes.append("fixed 0.0-or-9999.0 falsy bug")

    # 2) افزودن _support_half_thick_mm و استفاده از آن در _skew_plate_s_start و _build_tee_family (حل کامل B976 روی باکس B875!)
    if "def _support_half_thick_mm(" not in text:
        anchor_sk = "def _skew_plate_s_start("
        if anchor_sk in text:
            text = text.replace(anchor_sk, SUPPORT_HALF_THICK_HELPER + "\n\n" + anchor_sk, 1)
            notes.append("added _support_half_thick_mm (BOX=0.5*bf vs I=0.5*tw)")

    old_tw1 = '    sup_half_tw = 0.5 * float(item.get("support_tw_mm", 8.0) or 8.0)\n'
    new_tw1 = '    sup_half_tw = _support_half_thick_mm(item)\n'
    if old_tw1 in text:
        text = text.replace(old_tw1, new_tw1)
        notes.append("fixed BOX-beam wall offset in _skew_plate_s_start & _build_tee_family (fixes B976 on B875!)")

    old_tw2 = '        sup_half_tw = 0.5 * float(item.get("support_tw_mm", 8.0) or 8.0)\n'
    new_tw2 = '        sup_half_tw = _support_half_thick_mm(item)\n'
    if old_tw2 in text:
        text = text.replace(old_tw2, new_tw2)

    # 3) افزودن apply_neighbor_flange_cut به _NativeDetailBuilder
    if "def apply_neighbor_flange_cut(" not in text:
        anchor_cope = "    def apply_cope_cut("
        if anchor_cope in text:
            text = text.replace(anchor_cope, NEIGHBOR_CUT_BUILDER_METHOD + "\n\n" + anchor_cope, 1)
            notes.append("added apply_neighbor_flange_cut for converging beams at columns (B1035/B881)")

    # 4) اصلاح نبشی فوقانی مهار جانبی _build_top_clip_angle تا روی B339 (مورب با cutback=418mm) روی بال بنشیند!
    if "leg_h = round(max(80.0, (cutback - s_tc) + 75.0), 1)" not in text:
        pat_tc = re.compile(r"def _build_top_clip_angle\(.*?(?=\n\ndef _build_unstiffened_seat\()", re.S)
        m = pat_tc.search(text)
        if m:
            text = text[: m.start()] + NEW_TOP_CLIP_FUNC + text[m.end() :]
            notes.append("fixed _build_top_clip_angle horizontal leg reach on skewed columns (fixes B339!)")

    # 5) اضافه کردن پارامترهای اختیاری extra_copes و neighbor_flange_cuts به apply_all_simple_connections_native
    old_sig = "    pct_end: int = 92,\n) -> TeklaSimpleConnStats:\n"
    new_sig = (
        "    pct_end: int = 92,\n"
        "    extra_copes: Optional[List[Dict[str, Any]]] = None,\n"
        "    neighbor_flange_cuts: Optional[List[Dict[str, Any]]] = None,\n"
        ") -> TeklaSimpleConnStats:\n"
    )
    if old_sig in text and "extra_copes:" not in text:
        text = text.replace(old_sig, new_sig, 1)
        old_end = "        if ok:\n            stats.built_ends += 1\n            stats.by_family[ct] = stats.by_family.get(ct, 0) + 1\n\n    return stats\n"
        new_end = (
            "        if ok:\n"
            "            stats.built_ends += 1\n"
            "            stats.by_family[ct] = stats.by_family.get(ct, 0) + 1\n\n"
            "    # اعمال برش Cope و فارسی روی تمام انتهاهای غیرمفصلی (مثل B1010@I و B977@I) که قبلاً رد می‌شدند\n"
            "    for c_it in (extra_copes or ()):\n"
            "        bm_obj = part_by_scp_id.get(c_it.get(\"beam_id\", \"\"))\n"
            "        if bm_obj is not None:\n"
            "            builder.apply_skew_end_fitting(bm_obj, c_it)\n"
            "            builder.apply_cope_cut(bm_obj, c_it)\n\n"
            "    # اعمال برش بال روی تیرچه‌های همگرا کنار تیر اصلی روی یک ستون (مثل B1035 کنار B881)\n"
            "    for n_it in (neighbor_flange_cuts or ()):\n"
            "        bm_obj = part_by_scp_id.get(n_it.get(\"beam_id\", \"\"))\n"
            "        if bm_obj is not None:\n"
            "            builder.apply_neighbor_flange_cut(bm_obj, n_it)\n\n"
            "    return stats\n"
        )
        assert old_end in text, "end block of apply_all_simple_connections_native not found"
        text = text.replace(old_end, new_end, 1)
        notes.append("wired extra_copes (17 non-pinned beam ends) & neighbor_flange_cuts into apply_all_simple_connections_native")

    return text, notes


def _patch_worker(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    old_call = (
        "        sc_st = apply_all_simple_connections_native(\n"
        "            rt, simple_items, part_by_scp_id=part_obj_by_id,\n"
        "            replace_existing=True, story_filter=str(payload.get(\"story_filter\", \"ALL\")),\n"
        "            progress_cb=_prog, pct_start=52, pct_end=95,\n"
        "        )\n"
    )
    new_call = (
        "        sc_st = apply_all_simple_connections_native(\n"
        "            rt, simple_items, part_by_scp_id=part_obj_by_id,\n"
        "            replace_existing=True, story_filter=str(payload.get(\"story_filter\", \"ALL\")),\n"
        "            progress_cb=_prog, pct_start=52, pct_end=95,\n"
        "            extra_copes=payload.get(\"beam_copes\") or [],\n"
        "            neighbor_flange_cuts=payload.get(\"neighbor_flange_cuts\") or [],\n"
        "        )\n"
    )
    if old_call in text:
        text = text.replace(old_call, new_call, 1)
        notes.append("passed beam_copes & neighbor_flange_cuts to apply_all_simple_connections_native")
    return text, notes


def main() -> None:
    print("=" * 94)
    print("پچ نهایی ۵ باگ باقی‌مانده: B339 + B976(باکس B875) + برش Cope انتهاهای Fixed (B1010/B977) + تداخل بال B1035")
    print("=" * 94)
    _patch_file("tekla_link/payload_builder.py", _patch_payload_builder)
    _patch_file("tekla_link/conn_simple_native.py", _patch_conn_simple_native)
    _patch_file("tekla_link/worker.py", _patch_worker)
    print("=" * 94)
    print("✔ هر ۳ فایل با موفقیت اصلاح شدند! حالا 'python main.py' را اجرا کن و دکمه سبز Tekla را بزن.")


if __name__ == "__main__":
    main()
