# -*- coding: utf-8 -*-
"""
apply_cantilever_tip_professional_patch.py
پچ جامع مهندسی و کارگاهی برای اتصالات نوک کنسول (هم در موتور محاسبات جوشی/پیچی و هم در Tekla 3D):
  1. تشخیص خودکار توپولوژی نوک آزاد کنسول (is_cantilever_tip) و جداسازی سبد تیپ‌بندی (CANT_TIP)
  2. حذف کامل 2L و TEE متقارن از نوک کنسول در طراحی جوشی -> تک‌نبشی واقعی 1L (با خروج از مرکزیت) یا تک‌ورق برشی مورب
  3. حذف کامل BOLT_DBL_PLATE و 2L از نوک کنسول در طراحی پیچی -> ورق تکی یک‌طرفه (BOLT_SHEAR_TAB / BOLT_SKEW_TAB)
  4. ساخت بومی در Tekla در سمت داخل کنسول (۰ میلی‌متر بیرون‌زدگی) + ورق درپوش کارگاهی PL12 روی نوک باز تیر کنسول
"""

from __future__ import annotations

import py_compile
import re
from pathlib import Path
from typing import List, Tuple

NEW_TEE_CANTILEVER_FUNC = 'def _build_tee_family(b: _NativeDetailBuilder, item: Dict[str, Any], pri_obj: Any, sec_obj: Any) -> bool:\n    """\n    SIMPLE_TEE, SIMPLE_SKEW_TEE, BOLT_TEE:\n      - در اتصال وسط دهانه: سپری دوورقی (با بال کاملاً منطبق بر جان تیر اصلی حتی در زاویه مورب)\n      - در نوک آزاد کنسول (is_cantilever_tip یا min(avail_pos, avail_neg) < 40mm):\n        ساخت تک\u200cورق برشی جوش\u200cشده مستقیم به جان کنسول و جان تیر فرعی (Single Welded Shear Plate — بدون بال بیرون\u200cزده!)\n        در سمت داخل کنسول، ۱۰۰٪ واقعی و قابل جوشکاری کارگاهی با صفر میلی\u200cمتر بیرون\u200cزدگی.\n    """\n    ct = item["conn_type"]\n    g = item.get("geometry") or {}\n    mat = _tekla_mat(item.get("steel_grade", "ST37"))\n    story, tid = item["story"], item["type_id"]\n    u_in, vx_in, vy_up = tuple(item["u_in"]), tuple(item["vx_in"]), tuple(item["vy_up"])\n    tw = float(item["tw_mm"])\n    face = float(item["face_mm"])\n\n    y_c, h_max = _web_center_and_max_h(item)\n    bf_t = max(70.0, float(g.get("bf_mm", 91.0) or 91.0))\n    tf_t = max(6.0, float(g.get("tf_mm", 8.0) or 8.0))\n    ts_t = max(8.0, float(g.get("ts_mm", 10.0) or 10.0))\n    stem_l = max(75.0, float(g.get("stem_len_mm", 105.0) or 105.0))\n    L_t = min(h_max, max(80.0, float(g.get("L_mm", min(h_max, 0.68 * item["d_mm"])) or 160.0)))\n    cls_c = "10" if ct.startswith("SIMPLE_") else "11"\n\n    avail_pos = float(item.get("avail_pos_vx_mm", 9999.0) or 9999.0)\n    avail_neg = float(item.get("avail_neg_vx_mm", 9999.0) or 9999.0)\n    is_cant_tip = bool(item.get("is_cantilever_tip")) or bool(g.get("is_cantilever_tip")) or (\n        item["support_kind"] == "BEAM" and min(avail_pos, avail_neg) < 40.0\n    )\n\n    aw_b = float(g.get("awB_mm", 6.0) or 6.0)\n    aw_a = float(g.get("awA_mm", 5.0) or 5.0)\n\n    # حالت مهندسی نوک کنسول: تک\u200cورق برشی مستقیم (بدون بال سپری بیرون\u200cزده!) در سمت داخل کنسول\n    if is_cant_tip and item["support_kind"] == "BEAM":\n        stem_side = 1.0 if avail_pos >= avail_neg else -1.0\n        t_use = max(ts_t, tf_t, 8.0)\n        x_stem = stem_side * (0.5 * tw + 0.5 * t_use)\n        st_pts = [\n            _pt_local(item, face, x_stem, y_c - 0.5 * L_t),\n            _pt_local(item, face + stem_l, x_stem, y_c - 0.5 * L_t),\n            _pt_local(item, face + stem_l, x_stem, y_c + 0.5 * L_t),\n            _pt_local(item, face, x_stem, y_c + 0.5 * L_t),\n        ]\n        st_pl = b.add_contour_plate(f"CANT_SHEAR_PL_{tid}", t_use, st_pts, mat, story, tid, part_class=cls_c)\n        if st_pl is None:\n            return False\n        b.add_weld(pri_obj, st_pl, max(6.0, aw_b), shop_weld=True, both_sides=True)\n        if ct == "BOLT_TEE":\n            db = max(16.0, float(g.get("d_b_mm", 20.0) or 20.0))\n            nr = min(8, max(2, int(g.get("n_rows", 3) or 3)))\n            s_v = max(2.5 * db, float(g.get("s_mm", 65.0) or 65.0))\n            le_v = max(25.0, float(g.get("le_v_mm", 35.0) or 35.0))\n            if (nr - 1) * s_v > L_t - 2.0 * le_v and nr > 1:\n                s_v = max(2.2 * db, (L_t - 2.0 * le_v) / (nr - 1))\n            a_m = min(stem_l - 22.0, max(32.0, float(g.get("a_mm", 0.58 * stem_l) or (0.58 * stem_l))))\n            b.add_bolt_array(\n                sec_obj, st_pl, [],\n                _pt_local(item, face + a_m, stem_side * 0.5 * tw, y_c),\n                vy_up, u_in, db, item.get("bolt_grade", "10.9"), nr, s_v, 1, 0.0, story, tid,\n            )\n        else:\n            b.add_weld(sec_obj, st_pl, aw_a, shop_weld=False, both_sides=True)\n        return True\n\n    # حالت استاندارد وسط دهانه: سپری کامل دوورقی (بال + جان)\n    x_lo, x_hi = -0.5 * bf_t, +0.5 * bf_t\n    stem_side = 1.0\n    sdir = item.get("support_dir_xy") or [0.0, 0.0]\n    if item["support_kind"] == "BEAM" and float(item.get("skew_deg", 0.0)) > 3.0 and (abs(sdir[0]) + abs(sdir[1]) > 0.1):\n        sx_d, sy_d = float(sdir[0]), float(sdir[1])\n        if (sx_d * vx_in[0] + sy_d * vx_in[1]) < 0.0:\n            t_sup = (-sx_d, -sy_d, 0.0)\n        else:\n            t_sup = (sx_d, sy_d, 0.0)\n        n_cand = (-t_sup[1], t_sup[0], 0.0)\n        n_sup = n_cand if _v_dot(n_cand, u_in) >= 0.0 else (-n_cand[0], -n_cand[1], 0.0)\n        p_c = _pt_local(item, face, 0.0, y_c)\n        p_mid = _v_add(p_c, _v_scale(n_sup, 0.5 * tf_t))\n        fl_pts = [\n            _v_add(_v_add(p_mid, _v_scale(t_sup, x_lo)), _v_scale(vy_up, -0.5 * L_t)),\n            _v_add(_v_add(p_mid, _v_scale(t_sup, x_hi)), _v_scale(vy_up, -0.5 * L_t)),\n            _v_add(_v_add(p_mid, _v_scale(t_sup, x_hi)), _v_scale(vy_up, +0.5 * L_t)),\n            _v_add(_v_add(p_mid, _v_scale(t_sup, x_lo)), _v_scale(vy_up, +0.5 * L_t)),\n        ]\n    else:\n        fl_pts = [\n            _pt_local(item, face + 0.5 * tf_t, x_lo, y_c - 0.5 * L_t),\n            _pt_local(item, face + 0.5 * tf_t, x_hi, y_c - 0.5 * L_t),\n            _pt_local(item, face + 0.5 * tf_t, x_hi, y_c + 0.5 * L_t),\n            _pt_local(item, face + 0.5 * tf_t, x_lo, y_c + 0.5 * L_t),\n        ]\n\n    fl_pl = b.add_contour_plate(f"{ct}_FL_{tid}", tf_t, fl_pts, mat, story, tid, part_class=cls_c)\n\n    x_stem = stem_side * (0.5 * tw + 0.5 * ts_t)\n    st_pts = [\n        _pt_local(item, face + tf_t, x_stem, y_c - 0.5 * L_t),\n        _pt_local(item, face + stem_l, x_stem, y_c - 0.5 * L_t),\n        _pt_local(item, face + stem_l, x_stem, y_c + 0.5 * L_t),\n        _pt_local(item, face + tf_t, x_stem, y_c + 0.5 * L_t),\n    ]\n    st_pl = b.add_contour_plate(f"{ct}_WEB_{tid}", ts_t, st_pts, mat, story, tid, part_class=cls_c)\n    if fl_pl is None or st_pl is None:\n        return False\n\n    aw_sf = float(g.get("aw_stem_flange_mm", max(5.0, aw_b)) or 6.0)\n    b.add_weld(pri_obj, fl_pl, aw_b, shop_weld=True, both_sides=True)\n    b.add_weld(fl_pl, st_pl, aw_sf, shop_weld=True, both_sides=True)\n\n    if ct == "BOLT_TEE":\n        db = max(16.0, float(g.get("d_b_mm", 20.0) or 20.0))\n        nr = min(8, max(2, int(g.get("n_rows", 3) or 3)))\n        s_v = max(2.5 * db, float(g.get("s_mm", 65.0) or 65.0))\n        le_v = max(25.0, float(g.get("le_v_mm", 35.0) or 35.0))\n        if (nr - 1) * s_v > L_t - 2.0 * le_v and nr > 1:\n            s_v = max(2.2 * db, (L_t - 2.0 * le_v) / (nr - 1))\n        a_m = min(stem_l - 22.0, max(tf_t + 25.0, float(g.get("a_mm", 0.62 * stem_l) or (0.62 * stem_l))))\n        b.add_bolt_array(\n            sec_obj, st_pl, [],\n            _pt_local(item, face + a_m, stem_side * 0.5 * tw, y_c),\n            vy_up, u_in, db, item.get("bolt_grade", "10.9"), nr, s_v, 1, 0.0, story, tid,\n        )\n    else:\n        b.add_weld(sec_obj, st_pl, aw_a, shop_weld=False, both_sides=True)\n    return True'
NEW_SHEAR_TAB_FUNC = 'def _build_shear_tab(b: _NativeDetailBuilder, item: Dict[str, Any], pri_obj: Any, sec_obj: Any) -> bool:\n    """BOLT_SHEAR_TAB, BOLT_SKEW_TAB — انتخاب خودکار سمت داخل کنسول در نوک کنسول (۰ میلی\u200cمتر بیرون\u200cزدگی!)."""\n    ct = item["conn_type"]\n    g = item.get("geometry") or {}\n    mat = _tekla_mat(item.get("steel_grade", "ST37"))\n    story, tid = item["story"], item["type_id"]\n    u_in, vy_up = tuple(item["u_in"]), tuple(item["vy_up"])\n    tw, face, gap = float(item["tw_mm"]), float(item["face_mm"]), float(item["gap_mm"])\n\n    avail_pos = float(item.get("avail_pos_vx_mm", 9999.0) or 9999.0)\n    avail_neg = float(item.get("avail_neg_vx_mm", 9999.0) or 9999.0)\n    side_sgn = 1.0 if avail_pos >= avail_neg else -1.0\n\n    y_c, h_max = _web_center_and_max_h(item)\n    L_pl = min(h_max, max(80.0, float(g.get("L_mm", min(h_max, 0.68 * item["d_mm"])) or 180.0)))\n    b_pl = max(70.0, float(g.get("b_pl_mm", 95.0) or 95.0))\n    tp = max(6.0, float(g.get("tp_mm", 10.0) or 10.0))\n\n    x_pl = side_sgn * (0.5 * tw + 0.5 * tp)\n    pts = [\n        _pt_local(item, face, x_pl, y_c - 0.5 * L_pl),\n        _pt_local(item, face + b_pl, x_pl, y_c - 0.5 * L_pl),\n        _pt_local(item, face + b_pl, x_pl, y_c + 0.5 * L_pl),\n        _pt_local(item, face, x_pl, y_c + 0.5 * L_pl),\n    ]\n    pl = b.add_contour_plate(f"{ct}_{tid}", tp, pts, mat, story, tid, part_class="11")\n    if pl is None:\n        return False\n    b.add_weld(pri_obj, pl, float(g.get("aw_sup_mm", 6.0) or 6.0), shop_weld=True, both_sides=True)\n\n    db = max(16.0, float(g.get("d_b_mm", 20.0) or 20.0))\n    nr = min(8, max(2, int(g.get("n_rows", 3) or 3)))\n    nc = min(2, max(1, int(g.get("n_cols", 1) or 1)))\n    s_v = max(2.5 * db, float(g.get("s_mm", 65.0) or 65.0))\n    s_h = max(2.5 * db, float(g.get("s_h_mm", 60.0) or 60.0))\n    le_v = max(22.0, float(g.get("le_v_mm", 35.0) or 35.0))\n    if (nr - 1) * s_v > L_pl - 2.0 * le_v and nr > 1:\n        s_v = max(2.2 * db, (L_pl - 2.0 * le_v) / (nr - 1))\n    a_m = min(b_pl - 22.0, max(gap + 24.0, float(g.get("a_mm", 0.58 * b_pl) or (0.58 * b_pl))))\n    b.add_bolt_array(\n        sec_obj, pl, [],\n        _pt_local(item, face + a_m, side_sgn * 0.5 * tw, y_c),\n        vy_up, u_in, db, item.get("bolt_grade", "10.9"), nr, s_v, nc, s_h, story, tid,\n    )\n    return True'
CANT_END_PLATE_WORKER_HELPER = 'def _insert_cantilever_end_plate(rt: TeklaRuntimeHandle, item: Dict[str, Any], host_beam: Optional[Any]) -> bool:\n    """\n    ساخت ورق درپوش انتهایی کارگاهی (Cantilever End Closure Plate — PL12) روی نوک آزاد تیرهای کنسول اصلی:\n      - کل فضای بین بال بالا و بال پایین تیر کنسول را می\u200cبندد (width=bf, height=d-2*tf) و به جان و بال\u200cها جوش کارگاهی می\u200cشود.\n      - با UDA: SCP_ROLE=\'SIMPLE_CONN\' تا در اجراهای مجدد بدون تکرار به\u200cروزرسانی شود.\n    """\n    TSM, TSG = rt.TSM, rt.TSG\n    cx, cy, cz = float(item["center"][0]), float(item["center"][1]), float(item["center"][2])\n    vx = item["vx"]\n    vy = item["vy"]\n    hw = 0.5 * float(item["bf_mm"])\n    hh = 0.5 * float(item["h_clear_mm"])\n    t_pl = max(10.0, float(item.get("t_mm", 12.0) or 12.0))\n\n    corners = [(-hw, -hh), (+hw, -hh), (+hw, +hh), (-hw, +hh)]\n    pl = TSM.ContourPlate()\n    pl.Name = f"CANT_END_{item[\'label\']}"\n    pl.Profile.ProfileString = f"PL{int(round(t_pl))}"\n    pl.Material.MaterialString = item["material"]\n    pl.Class = str(item.get("part_class", "9"))\n    pl.AssemblyNumber.Prefix = "P"\n    pl.PartNumber.Prefix = "p"\n    pl.Position.Depth = TSM.Position.DepthEnum.MIDDLE\n    for u_v, v_v in corners:\n        px = cx + vx[0] * u_v + vy[0] * v_v\n        py = cy + vx[1] * u_v + vy[1] * v_v\n        pz = cz + vx[2] * u_v + vy[2] * v_v\n        pl.AddContourPoint(TSM.ContourPoint(TSG.Point(px, py, pz), None))\n\n    if not pl.Insert():\n        return False\n    _safe_set_uda(pl, "SCP_ROLE", "SIMPLE_CONN")\n    _safe_set_uda(pl, "SCP_STORY", item["story"])\n    _safe_set_uda(pl, "SCP_PART", "CANTILEVER_END_PLATE")\n    if host_beam is not None:\n        try:\n            w = TSM.Weld()\n            w.MainObject = host_beam\n            w.SecondaryObject = pl\n            w.SizeAbove = 6.0\n            w.ShopWeld = True\n            w.AroundWeld = True\n            w.Insert()\n        except Exception:\n            pass\n    return True\n'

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
    bak = p.with_suffix(p.suffix + ".cant_pro.bak")
    if not bak.exists():
        bak.write_bytes(p.read_bytes())
    _write_lf(p, upd)
    try:
        py_compile.compile(str(p), doraise=True)
    except Exception as exc:
        _write_lf(p, orig)
        raise RuntimeError(f"خطای سینتکس در {rel_path} (بازگردانی شد): {exc}") from exc
    print(f"[DONE] {rel_path}: {', '.join(notes)}")


# ==============================================================================
# 1. design/simple_welded.py
# ==============================================================================
def _patch_simple_welded(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    if "is_cantilever_tip: bool = False" not in text:
        anchor = "    in_braced_bay: bool = False               # گره دارای مهاربند SCBF/EBF (بند ۱۰-۳-۴-۲-۶-۲)\n"
        if anchor in text:
            text = text.replace(
                anchor,
                anchor + "    is_cantilever_tip: bool = False           # انتهای آزاد تیر کنسول (الزام اتصال یک‌طرفه بدون بیرون‌زدگی)\n",
                1,
            )
            notes.append("added is_cantilever_tip field to SimpleConnectionDemand")

    old_choose = 'def choose_simple_conn_type(dem: SimpleConnectionDemand, cfg: SimpleWeldedConfig) -> str:\n    """تعیین تیپ اولیه اتصال مفصلی بر اساس توپولوژی (تیر-ستون / تیر-تیر / مورب) و شدت برش."""\n'
    if old_choose in text and "# قانون مهندسی نوک کنسول" not in text:
        cant_choose = (
            '    # قانون مهندسی نوک کنسول: هرگز دوبل نبشی (2L) یا سپری متقارن (TEE) روی لبه آزاد تجویز نمی‌شود!\n'
            '    if getattr(dem, "is_cantilever_tip", False) and dem.support_kind == "BEAM_WEB":\n'
            '        if abs(dem.skew_angle_deg) > 3.0:\n'
            '            return "SIMPLE_SKEW_TEE"  # در نوک کنسول به تک‌ورق برشی مورب بدون بال روت می‌شود\n'
            '        return "SIMPLE_1L"            # تک‌نبشی واقعی یک‌طرفه فقط در سمت داخل کنسول\n'
        )
        text = text.replace(old_choose, old_choose + cant_choose, 1)
        notes.append("enforced single-sided SIMPLE_1L / single-plate at cantilever tips in choose_simple_conn_type")

    old_auto = '    if is_skew:\n        if cfg52 is not cfg:\n            candidates.append(("SIMPLE_SKEW_TEE", cfg52, "ارتقای خودکار سپری مورب به فولاد ST52"))\n'
    if old_auto in text and "نوک کنسول سنگین" not in text:
        new_auto = (
            '    if getattr(dem, "is_cantilever_tip", False) and dem.support_kind == "BEAM_WEB":\n'
            '        # در نوک آزاد کنسول ارتقا صرفاً در محدوده اتصالات یک‌طرفه مجاز است (هرگز 2L یا سپری متقارن نشود!)\n'
            '        if chosen == "SIMPLE_1L" and cfg52 is not cfg:\n'
            '            candidates.append(("SIMPLE_1L", cfg52, "ارتقای خودکار تک‌نبشی نوک کنسول به فولاد ST52"))\n'
            '        if chosen != "SIMPLE_SKEW_TEE":\n'
            '            candidates.append(("SIMPLE_SKEW_TEE", cfg, "ارتقای خودکار نوک کنسول سنگین به تک‌ورق برشی جوشی"))\n'
            '        if cfg52 is not cfg:\n'
            '            candidates.append(("SIMPLE_SKEW_TEE", cfg52, "ارتقای خودکار تک‌ورق برشی نوک کنسول به فولاد ST52"))\n'
            '    elif is_skew:\n'
            '        if cfg52 is not cfg:\n'
            '            candidates.append(("SIMPLE_SKEW_TEE", cfg52, "ارتقای خودکار سپری مورب به فولاد ST52"))\n'
        )
        text = text.replace(old_auto, new_auto, 1)
        notes.append("restricted cantilever-tip AUTO upgrade ladder strictly to one-sided 1L / single shear plate")

    # برچسب‌گذاری متادیتای نوک کنسول روی geometry خروجی (جهت نمایش یکدست در Tekla / DXF / گزارش)
    old_ret_ok = "    res = _run_one(chosen, cfg)\n    if res.all_checks_ok or not is_auto:\n        return res\n"
    new_ret_ok = (
        "    def _tag_cant(r_obj: SimpleWeldedResult) -> SimpleWeldedResult:\n"
        '        if getattr(dem, "is_cantilever_tip", False) and dem.support_kind == "BEAM_WEB":\n'
        '            r_obj.geometry["is_cantilever_tip"] = True\n'
        '            if r_obj.conn_type == "SIMPLE_SKEW_TEE":\n'
        '                r_obj.geometry["single_plate_mode"] = True\n'
        '                if hasattr(r_obj, "warnings"): r_obj.warnings.append("اتصال نوک کنسول: اجرای تک‌ورق برشی یک‌طرفه در سمت داخل جان کنسول (بدون بال بیرونی).")\n'
        "        return r_obj\n\n"
        "    res = _tag_cant(_run_one(chosen, cfg))\n"
        "    if res.all_checks_ok or not is_auto:\n"
        "        return res\n"
    )
    if old_ret_ok in text and "def _tag_cant(" not in text:
        text = text.replace(old_ret_ok, new_ret_ok, 1)
        text = text.replace("            return cand\n", "            return _tag_cant(cand)\n", 1)
        text = text.replace("    return best_fail\n", "    return _tag_cant(best_fail)\n", 1)
        notes.append("tagged cantilever-tip geometry metadata on welded results")

    return text, notes


# ==============================================================================
# 2. grouping/simple_typifier.py
# ==============================================================================
def _patch_simple_typifier(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    old_skew_init = "            skew_deg = 0.0\n"
    if old_skew_init in text and "            is_cant_tip = False\n" not in text:
        text = text.replace(old_skew_init, old_skew_init + "            is_cant_tip = False\n", 1)

    old_sup_init = "                if best_sup is not None:\n                    support_kind = \"BEAM_WEB\"\n"
    if old_sup_init in text and "d_end_s = min(t_par_s" not in text:
        # ذخیره t_par و sl داخل best_sup
        text = text.replace(
            "                best_sup: Optional[Tuple[float, BeamData, float]] = None\n",
            "                best_sup: Optional[Tuple[float, BeamData, float, float, float]] = None\n",
            1,
        )
        text = text.replace(
            "                        if best_sup is None or rank < best_sup[0]:\n                            best_sup = (rank, sb, sk)\n",
            "                        if best_sup is None or rank < best_sup[0]:\n                            best_sup = (rank, sb, sk, t_par, sl)\n",
            1,
        )
        cant_detect_block = (
            "                if best_sup is not None:\n"
            "                    support_kind = \"BEAM_WEB\"\n"
            "                    is_coped = True\n"
            "                    _, sb, sk, t_par_s, sl_s = best_sup\n"
            "                    # تشخیص دقیق نوک آزاد تیر کنسول (فاصله تا انتهای sb < 18cm و نبود تیر هم‌امتداد)\n"
            "                    d_end_s = min(t_par_s, 1.0 - t_par_s) * sl_s\n"
            "                    if d_end_s < 0.18:\n"
            "                        end_pt = sb.coord_i if t_par_s <= 0.5 else sb.coord_j\n"
            "                        sb_ux = (sb.coord_j[0] - sb.coord_i[0]) / max(1e-6, sl_s)\n"
            "                        sb_uy = (sb.coord_j[1] - sb.coord_i[1]) / max(1e-6, sl_s)\n"
            "                        has_cont = False\n"
            "                        for ob in story_beam_cells.get(bm.story, {}).get(cell_key, ()):\n"
            "                            if ob.name in (bm.name, sb.name) or not ob.section:\n"
            "                                continue\n"
            "                            d_min_e = min(\n"
            "                                math.hypot(ob.coord_i[0] - end_pt[0], ob.coord_i[1] - end_pt[1]),\n"
            "                                math.hypot(ob.coord_j[0] - end_pt[0], ob.coord_j[1] - end_pt[1]),\n"
            "                            )\n"
            "                            if d_min_e <= 0.15:\n"
            "                                ol_c = max(1e-6, math.hypot(ob.coord_j[0] - ob.coord_i[0], ob.coord_j[1] - ob.coord_i[1]))\n"
            "                                if abs(sb_ux * ((ob.coord_j[0] - ob.coord_i[0]) / ol_c) + sb_uy * ((ob.coord_j[1] - ob.coord_i[1]) / ol_c)) > 0.96:\n"
            "                                    has_cont = True\n"
            "                                    break\n"
            "                        if not has_cont:\n"
            "                            is_cant_tip = True\n"
        )
        old_block = (
            "                if best_sup is not None:\n"
            "                    support_kind = \"BEAM_WEB\"\n"
            "                    is_coped = True\n"
            "                    _, sb, sk = best_sup\n"
        )
        if old_block in text:
            text = text.replace(old_block, cant_detect_block, 1)
            notes.append("added exact cantilever-tip topology detector in detect_all_pinned_beam_ends")

    old_dem_arg = "                is_two_sided_web=two_sided, in_braced_bay=in_braced,\n"
    if old_dem_arg in text and "is_cantilever_tip=is_cant_tip" not in text:
        text = text.replace(
            old_dem_arg,
            old_dem_arg + "                is_cantilever_tip=is_cant_tip,\n",
            1,
        )
        notes.append("passed is_cantilever_tip into SimpleConnectionDemand")

    # جداسازی سبد نوک کنسول در SimpleWeldedTypifier.run تا با تیرهای میانی 2L قاطی نشود!
    old_grp = '                sup_grp = "BEAM_WEB" if d.support_kind == "BEAM_WEB" else "COLUMN"\n'
    new_grp = '                sup_grp = ("CANT_TIP" if getattr(d, "is_cantilever_tip", False) else "BEAM_WEB") if d.support_kind == "BEAM_WEB" else "COLUMN"\n'
    if old_grp in text:
        text = text.replace(old_grp, new_grp, 1)
        notes.append("separated CANT_TIP typification bucket in SimpleWeldedTypifier")

    return text, notes


# ==============================================================================
# 3. design/simple_bolted.py & grouping/simple_bolted_typifier.py
# ==============================================================================
def _patch_simple_bolted(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    old_ch = 'def choose_simple_bolted_type(dem: SimpleConnectionDemand, cfg: SimpleBoltedConfig) -> str:\n'
    if old_ch in text and "# قانون مهندسی نوک کنسول" not in text:
        cant_b = (
            '    # قانون مهندسی نوک کنسول: در لبه آزاد کنسول فقط ورق تکی یک‌طرفه (Shear Tab) مجاز است (هرگز دوورقه/دوبل‌نبشی/سپری نشود!)\n'
            '    if getattr(dem, "is_cantilever_tip", False) and dem.support_kind == "BEAM_WEB":\n'
            '        return "BOLT_SKEW_TAB" if abs(float(dem.skew_angle_deg or 0.0)) > 3.0 else "BOLT_SHEAR_TAB"\n'
        )
        text = text.replace(old_ch, old_ch + cant_b, 1)
        notes.append("enforced one-sided BOLT_SHEAR_TAB / BOLT_SKEW_TAB at cantilever tips")

    old_fb = (
        '        if abs(float(dem.skew_angle_deg or 0.0)) > 3.0:\n'
        '            fallbacks = ["BOLT_SKEW_TAB"]\n'
    )
    new_fb = (
        '        if getattr(dem, "is_cantilever_tip", False) and dem.support_kind == "BEAM_WEB":\n'
        '            fallbacks = ["BOLT_SKEW_TAB", "BOLT_STIFF_SEAT"] if abs(float(dem.skew_angle_deg or 0.0)) > 3.0 else ["BOLT_SHEAR_TAB", "BOLT_1L", "BOLT_STIFF_SEAT"]\n'
        '        elif abs(float(dem.skew_angle_deg or 0.0)) > 3.0:\n'
        '            fallbacks = ["BOLT_SKEW_TAB"]\n'
    )
    if old_fb in text and 'fallbacks = ["BOLT_SKEW_TAB"] if abs' not in text:
        text = text.replace(old_fb, new_fb, 1)
        notes.append("restricted bolted cantilever-tip fallbacks strictly to one-sided shear tab / 1L")

    return text, notes


def _patch_simple_bolted_typifier(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    old_bg = '                if d.support_kind == "BEAM_WEB":\n                    sup_grp = "BEAM_WEB"\n'
    new_bg = '                if d.support_kind == "BEAM_WEB":\n                    sup_grp = "CANT_TIP" if getattr(d, "is_cantilever_tip", False) else "BEAM_WEB"\n'
    if old_bg in text:
        text = text.replace(old_bg, new_bg, 1)
        notes.append("separated CANT_TIP typification bucket in SimpleBoltedTypifier")
    return text, notes


# ==============================================================================
# 4. tekla_link/payload_builder.py, worker.py, conn_simple_native.py
# ==============================================================================
def _patch_payload_builder(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    if "cantilever_end_plates_out: List[Dict[str, Any]] = []" not in text:
        old_bm_init = "    beams_out: List[Dict[str, Any]] = []\n    simple_conns_out: List[Dict[str, Any]] = []\n"
        new_bm_init = (
            "    beams_out: List[Dict[str, Any]] = []\n"
            "    simple_conns_out: List[Dict[str, Any]] = []\n"
            "    cantilever_end_plates_out: List[Dict[str, Any]] = []\n"
        )
        if old_bm_init in text:
            text = text.replace(old_bm_init, new_bm_init, 1)
            notes.append("added cantilever_end_plates_out container")

    if '"is_cantilever_tip":' not in text:
        anchor_sc = '                        "avail_neg_vx_mm": float(getattr(eg, "avail_neg_vx_mm", 9999.0) if getattr(eg, "avail_neg_vx_mm", None) is not None else 9999.0),\n'
        if anchor_sc in text:
            text = text.replace(
                anchor_sc,
                anchor_sc + '                        "is_cantilever_tip": bool(eg.support_kind == "BEAM" and min(float(getattr(eg, "avail_pos_vx_mm", 9999.0)), float(getattr(eg, "avail_neg_vx_mm", 9999.0))) < 60.0),\n',
                1,
            )
            notes.append("exported is_cantilever_tip flag in simple_connections payload")

    # افزودن ورق درپوش انتهایی کارگاهی (PL12) روی نوک آزاد تمام تیرهای کنسول اصلی (Fixed با یک سر FREE)
    if "CANTILEVER_END_PLATE" not in text and "cantilever_end_plates_out.append(" not in text:
        anchor_bm_app = '            beams_out.append({\n'
        if anchor_bm_app in text:
            cant_cap_code = (
                '            # ورق درپوش انتهایی کارگاهی (PL12) روی نوک آزاد تیرهای کنسول اصلی (Fixed با یک سر FREE)\n'
                '            if not is_pinned and not pspec.material_string.startswith("C"):\n'
                '                for et_c, eg_c, pt_c, dir_sgn in (("I", rb.end_i, rb.start_mm, 1.0), ("J", rb.end_j, rb.end_mm, -1.0)):\n'
                '                    if eg_c.support_kind == "FREE" and rb.d_mm >= 250.0:\n'
                '                        t_ep = 12.0\n'
                '                        h_clr = max(80.0, rb.d_mm - 2.0 * rb.tf_mm - 2.0)\n'
                '                        c_pos = [\n'
                '                            round(pt_c[0] + dir_sgn * rb.u_axis[0] * (0.5 * t_ep), 2),\n'
                '                            round(pt_c[1] + dir_sgn * rb.u_axis[1] * (0.5 * t_ep), 2),\n'
                '                            round(pt_c[2] + dir_sgn * rb.u_axis[2] * (0.5 * t_ep), 2),\n'
                '                        ]\n'
                '                        cantilever_end_plates_out.append({\n'
                '                            "beam_id": bm.name,\n'
                '                            "label": f"{bm.label}_{et_c}",\n'
                '                            "story": rb.story,\n'
                '                            "center": c_pos,\n'
                '                            "vx": [round(rb.vx_width[0], 6), round(rb.vx_width[1], 6), round(rb.vx_width[2], 6)],\n'
                '                            "vy": [round(rb.vy_up[0], 6), round(rb.vy_up[1], 6), round(rb.vy_up[2], 6)],\n'
                '                            "bf_mm": round(rb.bf_mm, 1),\n'
                '                            "h_clear_mm": round(h_clr, 1),\n'
                '                            "t_mm": t_ep,\n'
                '                            "material": pspec.material_string,\n'
                '                            "part_class": "9",\n'
                '                        })\n\n'
            )
            text = text.replace(anchor_bm_app, cant_cap_code + anchor_bm_app, 1)
            notes.append("generated cantilever_end_plates for free tips of Fixed cantilever girders")

    if '"cantilever_end_plates":' not in text:
        old_ret = '        "simple_connections": simple_conns_out,\n    }'
        new_ret = '        "simple_connections": simple_conns_out,\n        "cantilever_end_plates": cantilever_end_plates_out,\n    }'
        if old_ret in text:
            text = text.replace(old_ret, new_ret, 1)
            notes.append("included cantilever_end_plates in payload dict")

    return text, notes


def _patch_worker(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    if "def _insert_cantilever_end_plate(" not in text:
        anchor = "def _insert_beam_or_brace("
        if anchor in text:
            text = text.replace(anchor, CANT_END_PLATE_WORKER_HELPER + "\n\n" + anchor, 1)
            notes.append("added _insert_cantilever_end_plate to worker.py")

    if 'payload.get("cantilever_end_plates")' not in text:
        anchor_post = '    _prog(96, "ثبت نهایی تغییرات در پنجره Tekla (CommitChanges)...")\n'
        if anchor_post in text:
            inject_cep = (
                '    # ورق‌های درپوش انتهایی کارگاهی نوک کنسول‌ها (PL12 جوش‌شده به جان و بال کنسول)\n'
                '    n_cant_caps = 0\n'
                '    for cep in (payload.get("cantilever_end_plates") or []):\n'
                '        if _insert_cantilever_end_plate(rt, cep, part_obj_by_id.get(cep["beam_id"])):\n'
                '            n_cant_caps += 1\n\n'
            )
            text = text.replace(anchor_post, inject_cep + anchor_post, 1)
            text = text.replace(
                '        "roof_caps": n_caps_ok,\n',
                '        "roof_caps": n_caps_ok,\n        "cantilever_end_plates": n_cant_caps,\n',
                1,
            )
            notes.append("inserted cantilever end closure plates in execute_send_frame")

    return text, notes


def _patch_conn_simple_native(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    if "CANT_SHEAR_PL_" not in text:
        pat_tee = re.compile(r"def _build_tee_family\(.*?(?=\n\ndef _build_shear_tab\()", re.S)
        m = pat_tee.search(text)
        if m:
            text = text[: m.start()] + NEW_TEE_CANTILEVER_FUNC + text[m.end() :]
            notes.append("upgraded _build_tee_family to build true Single Welded Shear Plate at cantilever tips (0mm overhang)")

    if "side_sgn = 1.0 if avail_pos >= avail_neg else -1.0" not in text:
        pat_st = re.compile(r"def _build_shear_tab\(.*?(?=\n\ndef _build_end_plate\()", re.S)
        m = pat_st.search(text)
        if m:
            text = text[: m.start()] + NEW_SHEAR_TAB_FUNC + text[m.end() :]
            notes.append("upgraded _build_shear_tab to auto-place plate on inside of cantilever tip")

    return text, notes


def main() -> None:
    print("=" * 92)
    print("پچ مهندسی کامل اتصالات نوک کنسول (طراحی یک‌طرفه واقعی در مبحث ۱۰ + اجرای کارگاهی Tekla)")
    print("=" * 92)
    _patch_file("design/simple_welded.py", _patch_simple_welded)
    _patch_file("grouping/simple_typifier.py", _patch_simple_typifier)
    _patch_file("design/simple_bolted.py", _patch_simple_bolted)
    _patch_file("grouping/simple_bolted_typifier.py", _patch_simple_bolted_typifier)
    _patch_file("tekla_link/payload_builder.py", _patch_payload_builder)
    _patch_file("tekla_link/worker.py", _patch_worker)
    _patch_file("tekla_link/conn_simple_native.py", _patch_conn_simple_native)
    print("=" * 92)
    print("✔ تمام ۷ فایل با موفقیت اصلاح شدند!")
    print("▶ حالا 'python main.py' را اجرا کن، یک‌بار در منوی ۳ طراحی مفصلی (جوشی یا پیچی) را دوباره بزن،")
    print("  و بعد در منوی ۱۰ دکمه سبز Tekla را کلیک کن تا کل گره‌های نوک کنسول کاملاً اصولی و تمیز ساخته شوند.")


if __name__ == "__main__":
    main()
