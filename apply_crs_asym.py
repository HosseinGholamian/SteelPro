# -*- coding: utf-8 -*-
"""
apply_crs_asym.py
افزودن پشتیبانی کامل و یکپارچه از «ستون صلیبی نامتقارن (CRS_ASYM — دو مقطع I متفاوت متعامد)»
در کل چرخه نرم‌افزار (همراه با بکاپ .crs2.bak و کنترل سینتکس پایتون)
"""

from __future__ import annotations

import py_compile
import re
from pathlib import Path


def patch_file(rel_path: str, transform_fn, check_python: bool = False) -> None:
    p = Path(rel_path)
    if not p.exists():
        print(f"[SKIP] فایل یافت نشد: {rel_path}")
        return
    orig = p.read_text(encoding="utf-8")
    upd, notes = transform_fn(orig)
    if upd == orig:
        print(f"[OK  ] {rel_path}: قبلاً اعمال شده است.")
        return

    bak = p.with_suffix(p.suffix + ".crs2.bak")
    if not bak.exists():
        bak.write_text(orig, encoding="utf-8")
    p.write_text(upd, encoding="utf-8")

    if check_python:
        try:
            py_compile.compile(str(p), doraise=True)
        except Exception as exc:
            p.write_text(orig, encoding="utf-8")
            raise RuntimeError(f"خطای سینتکس در {rel_path} (بازگردانی شد): {exc}") from exc
    print(f"[DONE] {rel_path}: {', '.join(notes)}")


# ==============================================================================
# ۱. core/models.py
# ==============================================================================
def _patch_models(text: str):
    notes = []

    if "d2: float = 0.0" not in text:
        old_f = "    r_fillet: float = 0.0            # شعاع ماهیچه (در صورت وجود)"
        new_f = (
            "    r_fillet: float = 0.0            # شعاع ماهیچه (در صورت وجود)\n"
            "    # ابعاد مقطع I دوم در ستون صلیبی نامتقارن (CRS_ASYM) — در صورت صفر بودن برابر مقطع اول فرض می‌شود\n"
            "    d2: float = 0.0\n"
            "    bf2: float = 0.0\n"
            "    tf2: float = 0.0\n"
            "    tw2: float = 0.0"
        )
        if old_f in text:
            text = text.replace(old_f, new_f, 1)
            notes.append("added d2/bf2/tf2/tw2 fields")

    if "def d_sec2(" not in text:
        old_sa = (
            '    def effective_shear_area(self, local_axis: str = "V2") -> float:\n'
            '        """مساحت موثر برشی چشمه اتصال برای هر نوع مقطع (دیگر وابسته به نام BOX/CRS نیست)."""\n'
            '        if self.shape_family == "BOX":\n'
            '            return 2.0 * self.d * self.tw\n'
            '        if self.shape_family == "CRS":\n'
            '            return self.d * self.tw + 2.0 * self.bf * self.tf'
        )
        new_sa = (
            "    @property\n"
            "    def d_sec2(self) -> float:\n"
            "        return self.d2 if self.d2 > 1e-6 else self.d\n\n"
            "    @property\n"
            "    def bf_sec2(self) -> float:\n"
            "        return self.bf2 if self.bf2 > 1e-6 else self.bf\n\n"
            "    @property\n"
            "    def tf_sec2(self) -> float:\n"
            "        return self.tf2 if self.tf2 > 1e-6 else self.tf\n\n"
            "    @property\n"
            "    def tw_sec2(self) -> float:\n"
            "        return self.tw2 if self.tw2 > 1e-6 else self.tw\n\n"
            '    def effective_shear_area(self, local_axis: str = "V2") -> float:\n'
            '        """مساحت موثر برشی چشمه اتصال برای هر نوع مقطع (شامل صلیبی متقارن و نامتقارن)."""\n'
            '        if self.shape_family == "BOX":\n'
            '            return 2.0 * self.d * self.tw\n'
            '        if self.shape_family in ("CRS", "CRS_ASYM"):\n'
            '            if local_axis == "V2":\n'
            '                return self.d * self.tw + 2.0 * self.bf_sec2 * self.tf_sec2\n'
            '            return self.d_sec2 * self.tw_sec2 + 2.0 * self.bf * self.tf'
        )
        if old_sa in text:
            text = text.replace(old_sa, new_sa, 1)
            notes.append("added sec2 properties & directional CRS_ASYM shear area")

    return text, notes


# ==============================================================================
# ۲. core/extractors.py
# ==============================================================================
def _patch_extractors(text: str):
    notes = []
    old_sd = (
        "        # حالت الف: مقطع صلیبی یا دوبل I ساخته‌شده از دو مقطع I\n"
        "        if i_shapes:\n"
        "            s0 = i_shapes[0]\n"
        '            sec.d = _flt(s0, "Height", "t3", "Depth")\n'
        '            sec.bf = _flt(s0, "Width", "t2", "FlangeWidth")\n'
        '            sec.tf = _flt(s0, "FlangeThick", "tf")\n'
        '            sec.tw = _flt(s0, "WebThick", "tw")\n'
        "            sec.bf_bot, sec.tf_bot = sec.bf, sec.tf\n"
        '            angles = [abs(_flt(s, "Rotation", "Angle")) % 180.0 for s in i_shapes]\n'
        "            if len(i_shapes) >= 2 and any(abs(a - 90.0) < 10.0 for a in angles):\n"
        '                sec.shape_family = "CRS"\n'
        "            elif len(i_shapes) >= 2:\n"
        '                sec.shape_family = "DOUBLE_I"\n'
        "            else:\n"
        '                sec.shape_family = "I"'
    )
    new_sd = (
        "        # حالت الف: مقطع صلیبی (متقارن یا نامتقارن) یا دوبل I ساخته‌شده از دو مقطع I\n"
        "        if i_shapes:\n"
        '            angles = [abs(_flt(s, "Rotation", "Angle")) % 180.0 for s in i_shapes]\n'
        "            perp_idx = next((idx for idx, a in enumerate(angles) if abs(a - 90.0) < 10.0), None)\n"
        "            main_idx = next((idx for idx, a in enumerate(angles) if abs(a - 90.0) >= 10.0), 0)\n"
        "            s0 = i_shapes[main_idx]\n"
        '            sec.d = _flt(s0, "Height", "t3", "Depth")\n'
        '            sec.bf = _flt(s0, "Width", "t2", "FlangeWidth")\n'
        '            sec.tf = _flt(s0, "FlangeThick", "tf")\n'
        '            sec.tw = _flt(s0, "WebThick", "tw")\n'
        "            sec.bf_bot, sec.tf_bot = sec.bf, sec.tf\n"
        "            if len(i_shapes) >= 2 and perp_idx is not None and perp_idx != main_idx:\n"
        "                s1 = i_shapes[perp_idx]\n"
        '                d2 = _flt(s1, "Height", "t3", "Depth")\n'
        '                bf2 = _flt(s1, "Width", "t2", "FlangeWidth")\n'
        '                tf2 = _flt(s1, "FlangeThick", "tf")\n'
        '                tw2 = _flt(s1, "WebThick", "tw")\n'
        "                is_asym = (d2 > 0 and bf2 > 0) and (\n"
        "                    abs(d2 - sec.d) > 0.001 or abs(bf2 - sec.bf) > 0.001\n"
        "                    or abs(tf2 - sec.tf) > 0.0005 or abs(tw2 - sec.tw) > 0.0005\n"
        "                )\n"
        "                if is_asym:\n"
        "                    sec.d2, sec.bf2, sec.tf2, sec.tw2 = d2, bf2, tf2, tw2\n"
        '                    sec.shape_family = "CRS_ASYM"\n'
        "                else:\n"
        '                    sec.shape_family = "CRS"\n'
        "            elif len(i_shapes) >= 2:\n"
        '                sec.shape_family = "DOUBLE_I"\n'
        "            else:\n"
        '                sec.shape_family = "I"'
    )
    if old_sd in text:
        text = text.replace(old_sd, new_sd, 1)
        notes.append("auto-detect asymmetric CRS_ASYM from Section Designer i_shapes")
    return text, notes


# ==============================================================================
# ۳. design/panel_zone.py
# ==============================================================================
NEW_AXIS_MAPPING = (
    'def get_column_axis_mapping(col: ColumnData, global_dir: str) -> Dict[str, Any]:\n'
    '    """\n'
    '    نگاشت دقیق جهت سراسری X یا Y به محورهای محلی 2 و 3 ستون با لحاظ زاویه چرخش ستون\n'
    '    و پشتیبانی کامل از ستون صلیبی متقارن (CRS) و نامتقارن (CRS_ASYM).\n'
    '    """\n'
    '    sec = col.section\n'
    '    if sec is None or not sec.is_valid_geometry:\n'
    '        raise ValueError(f"مقطع ستون \'{col.name}\' ({col.section_name}) ابعاد هندسی معتبر ندارد.")\n\n'
    '    ang = abs(col.local_angle_deg) % 180.0\n'
    '    is_rot_90 = 45.0 <= ang <= 135.0\n'
    '    uses_strong_33 = (global_dir == "X" and not is_rot_90) or (global_dir == "Y" and is_rot_90)\n'
    '    is_crs = sec.shape_family in ("CRS", "CRS_ASYM")\n\n'
    '    if uses_strong_33:\n'
    '        d_in_plane = sec.d\n'
    '        b_face = sec.bf\n'
    '        tf_active = sec.tf if sec.tf > 0 else sec.tw\n'
    '        tw_active = sec.tw if sec.tw > 0 else sec.tf\n'
    '        tw_other = sec.tw_sec2 if sec.tw_sec2 > 0 else tw_active\n'
    '        z_in_plane = sec.z33\n'
    '        z_ortho = sec.z22\n'
    '        shear_comp = "V2"\n'
    '        ortho_m_comp = "M2"\n'
    '        local_shear_axis = "V2"\n'
    '    else:\n'
    '        if is_crs:\n'
    '            d_in_plane = sec.d_sec2\n'
    '            b_face = sec.bf_sec2\n'
    '            tf_active = sec.tf_sec2 if sec.tf_sec2 > 0 else sec.tw_sec2\n'
    '            tw_active = sec.tw_sec2 if sec.tw_sec2 > 0 else sec.tf_sec2\n'
    '            tw_other = sec.tw if sec.tw > 0 else tw_active\n'
    '        else:\n'
    '            d_in_plane = sec.bf\n'
    '            b_face = sec.d\n'
    '            tf_active = sec.tf if sec.tf > 0 else sec.tw\n'
    '            tw_active = sec.tw if sec.tw > 0 else sec.tf\n'
    '            tw_other = tw_active\n'
    '        z_in_plane = sec.z22\n'
    '        z_ortho = sec.z33\n'
    '        shear_comp = "V3"\n'
    '        ortho_m_comp = "M3"\n'
    '        local_shear_axis = "V3"\n\n'
    '    if sec.shape_family in ("BOX", "DOUBLE_I"):\n'
    '        tw_eff = 2.0 * tw_active\n'
    '        h_clear = max(0.02, d_in_plane - 2.0 * tf_active)\n'
    '        n_doubler_sides = 2\n'
    '    elif is_crs:\n'
    '        tw_eff = tw_active\n'
    '        h_clear = max(0.02, (d_in_plane - 2.0 * tf_active) / 2.0 - tw_other / 2.0)\n'
    '        n_doubler_sides = 2\n'
    '    else:\n'
    '        tw_eff = tw_active\n'
    '        h_clear = max(0.02, d_in_plane - 2.0 * tf_active)\n'
    '        n_doubler_sides = 2\n\n'
    '    k_val = (tf_active + sec.r_fillet) if sec.r_fillet > 0 else tf_active\n'
    '    return {\n'
    '        "uses_strong_33": uses_strong_33,\n'
    '        "d_in_plane": d_in_plane,\n'
    '        "b_face": b_face,\n'
    '        "tf_col": tf_active,\n'
    '        "tw_col": tw_active,\n'
    '        "tw_eff": max(1e-4, tw_eff),\n'
    '        "k_col": k_val,\n'
    '        "h_clear": h_clear,\n'
    '        "z_in_plane": z_in_plane,\n'
    '        "z_ortho": z_ortho,\n'
    '        "av_pz": sec.effective_shear_area(local_shear_axis),\n'
    '        "shear_comp": shear_comp,\n'
    '        "ortho_m_comp": ortho_m_comp,\n'
    '        "n_doubler_sides": n_doubler_sides,\n'
    '    }'
)


def _patch_panel_zone(text: str):
    notes = []
    pat = re.compile(
        r"def get_column_axis_mapping\(col: ColumnData, global_dir: str\) -> Dict\[str, Any\]:[\s\S]*?        \"n_doubler_sides\": n_doubler_sides,\n    \}",
        re.MULTILINE,
    )
    if 'is_crs = sec.shape_family in ("CRS", "CRS_ASYM")' not in text and pat.search(text):
        text = pat.sub(lambda _: NEW_AXIS_MAPPING, text, count=1)
        notes.append("updated get_column_axis_mapping for CRS & CRS_ASYM")
    return text, notes


# ==============================================================================
# ۴. ui_web/backend_api.py
# ==============================================================================
def _patch_backend(text: str):
    notes = []

    old_s2c = (
        '            "tf_mm": round(c_sec.tf * 1000.0, 1),\n'
        '            "tw_mm": round(c_sec.tw * 1000.0, 1),\n'
        '        }'
    )
    new_s2c = (
        '            "tf_mm": round(c_sec.tf * 1000.0, 1),\n'
        '            "tw_mm": round(c_sec.tw * 1000.0, 1),\n'
        '            "d2_mm": round(c_sec.d_sec2 * 1000.0, 1),\n'
        '            "bf2_mm": round(c_sec.bf_sec2 * 1000.0, 1),\n'
        '            "tf2_mm": round(c_sec.tf_sec2 * 1000.0, 1),\n'
        '            "tw2_mm": round(c_sec.tw_sec2 * 1000.0, 1),\n'
        '        }'
    )
    if '"d2_mm": round(c_sec.d_sec2' not in text and old_s2c in text:
        text = text.replace(old_s2c, new_s2c, 1)
        notes.append("added d2..tw2 to _sec_to_col_dims")

    old_pz_cd = (
        '                    "tw_mm": round(c_sec.tw * 1000.0, 1) if c_sec else 12.0,\n'
        '                    "beam_d_mm": d_bm_mm,'
    )
    new_pz_cd = (
        '                    "tw_mm": round(c_sec.tw * 1000.0, 1) if c_sec else 12.0,\n'
        '                    "d2_mm": round(c_sec.d_sec2 * 1000.0, 1) if c_sec else 350.0,\n'
        '                    "bf2_mm": round(c_sec.bf_sec2 * 1000.0, 1) if c_sec else 350.0,\n'
        '                    "tf2_mm": round(c_sec.tf_sec2 * 1000.0, 1) if c_sec else 15.0,\n'
        '                    "tw2_mm": round(c_sec.tw_sec2 * 1000.0, 1) if c_sec else 12.0,\n'
        '                    "beam_d_mm": d_bm_mm,'
    )
    if '"d2_mm": round(c_sec.d_sec2 * 1000.0, 1) if c_sec' not in text and old_pz_cd in text:
        text = text.replace(old_pz_cd, new_pz_cd, 1)
        notes.append("added d2..tw2 to panel_zone col_dims")

    if '"CRS_ASYM"' not in text:
        text = text.replace(
            'or fam in ("CRS", "DOUBLE_I", "SD_OTHER", "SECTION_DESIGNER", "GENERAL", "UNKNOWN")',
            'or fam in ("CRS", "CRS_ASYM", "DOUBLE_I", "SD_OTHER", "SECTION_DESIGNER", "GENERAL", "UNKNOWN")',
            1,
        )
        old_row_tw = (
            '                "tw_mm": round(sec.tw * 1000.0, 1),\n'
            '                "beams_cnt": u[0],'
        )
        new_row_tw = (
            '                "tw_mm": round(sec.tw * 1000.0, 1),\n'
            '                "d2_mm": round(sec.d_sec2 * 1000.0, 1),\n'
            '                "bf2_mm": round(sec.bf_sec2 * 1000.0, 1),\n'
            '                "tf2_mm": round(sec.tf_sec2 * 1000.0, 1),\n'
            '                "tw2_mm": round(sec.tw_sec2 * 1000.0, 1),\n'
            '                "beams_cnt": u[0],'
        )
        if old_row_tw in text:
            text = text.replace(old_row_tw, new_row_tw, 1)
            notes.append("added d2..tw2 to _build_sections_review_payload")

    old_upd = (
        '                new_tw = max(0.0, float(item.get("tw_mm", sec.tw * 1000.0))) / 1000.0\n'
        '                is_ver = bool(item.get("verified", True))\n\n'
        '                geom_changed = (\n'
        '                    new_fam != sec.shape_family\n'
        '                    or abs(new_d - sec.d) > 1e-5\n'
        '                    or abs(new_bf - sec.bf) > 1e-5\n'
        '                    or abs(new_tf - sec.tf) > 1e-5\n'
        '                    or abs(new_tw - sec.tw) > 1e-5\n'
        '                )\n\n'
        '                sec.shape_family = new_fam\n'
        '                sec.d = new_d\n'
        '                sec.bf = new_bf\n'
        '                sec.tf = new_tf\n'
        '                sec.tw = new_tw\n'
        '                sec.bf_bot = new_bf\n'
        '                sec.tf_bot = new_tf'
    )
    new_upd = (
        '                new_tw = max(0.0, float(item.get("tw_mm", sec.tw * 1000.0))) / 1000.0\n'
        '                if new_fam == "CRS_ASYM":\n'
        '                    new_d2 = max(0.0, float(item.get("d2_mm", sec.d_sec2 * 1000.0))) / 1000.0\n'
        '                    new_bf2 = max(0.0, float(item.get("bf2_mm", sec.bf_sec2 * 1000.0))) / 1000.0\n'
        '                    new_tf2 = max(0.0, float(item.get("tf2_mm", sec.tf_sec2 * 1000.0))) / 1000.0\n'
        '                    new_tw2 = max(0.0, float(item.get("tw2_mm", sec.tw_sec2 * 1000.0))) / 1000.0\n'
        '                else:\n'
        '                    new_d2 = new_bf2 = new_tf2 = new_tw2 = 0.0\n'
        '                is_ver = bool(item.get("verified", True))\n\n'
        '                geom_changed = (\n'
        '                    new_fam != sec.shape_family\n'
        '                    or abs(new_d - sec.d) > 1e-5\n'
        '                    or abs(new_bf - sec.bf) > 1e-5\n'
        '                    or abs(new_tf - sec.tf) > 1e-5\n'
        '                    or abs(new_tw - sec.tw) > 1e-5\n'
        '                    or abs(new_d2 - sec.d2) > 1e-5\n'
        '                    or abs(new_bf2 - sec.bf2) > 1e-5\n'
        '                    or abs(new_tf2 - sec.tf2) > 1e-5\n'
        '                    or abs(new_tw2 - sec.tw2) > 1e-5\n'
        '                )\n\n'
        '                sec.shape_family = new_fam\n'
        '                sec.d = new_d\n'
        '                sec.bf = new_bf\n'
        '                sec.tf = new_tf\n'
        '                sec.tw = new_tw\n'
        '                sec.d2 = new_d2\n'
        '                sec.bf2 = new_bf2\n'
        '                sec.tf2 = new_tf2\n'
        '                sec.tw2 = new_tw2\n'
        '                sec.bf_bot = new_bf\n'
        '                sec.tf_bot = new_tf'
    )
    if old_upd in text:
        text = text.replace(old_upd, new_upd, 1)
        notes.append("saved d2..tw2 in update_sections_geometry")

    old_crs_est = (
        '                    elif new_fam == "CRS":\n'
        '                        a_i = 2.0 * sec.bf * sec.tf + hw * sec.tw\n'
        '                        sec.area = max(sec.area, 2.0 * a_i - sec.tw * sec.tw)\n'
        '                        z_i = sec.bf * sec.tf * (sec.d - sec.tf) + 0.25 * sec.tw * (hw ** 2)\n'
        '                        z_y = 0.5 * sec.tf * (sec.bf ** 2) + 0.25 * hw * (sec.tw ** 2)\n'
        '                        sec.z33 = max(sec.z33, z_i + z_y)\n'
        '                        sec.z22 = max(sec.z22, z_i + z_y)'
    )
    new_crs_est = (
        '                    elif new_fam in ("CRS", "CRS_ASYM"):\n'
        '                        d2_, bf2_, tf2_, tw2_ = sec.d_sec2, sec.bf_sec2, sec.tf_sec2, sec.tw_sec2\n'
        '                        hw2 = max(0.0, d2_ - 2.0 * tf2_)\n'
        '                        a1 = 2.0 * sec.bf * sec.tf + hw * sec.tw\n'
        '                        a2 = 2.0 * bf2_ * tf2_ + hw2 * tw2_\n'
        '                        sec.area = max(sec.area, a1 + a2 - sec.tw * tw2_)\n'
        '                        z33_est = (sec.bf * sec.tf * (sec.d - sec.tf) + 0.25 * sec.tw * (hw ** 2)) + (0.5 * tf2_ * (bf2_ ** 2) + 0.25 * hw2 * (tw2_ ** 2))\n'
        '                        z22_est = (bf2_ * tf2_ * (d2_ - tf2_) + 0.25 * tw2_ * (hw2 ** 2)) + (0.5 * sec.tf * (sec.bf ** 2) + 0.25 * hw * (sec.tw ** 2))\n'
        '                        sec.z33 = max(sec.z33, z33_est)\n'
        '                        sec.z22 = max(sec.z22, z22_est)'
    )
    if old_crs_est in text:
        text = text.replace(old_crs_est, new_crs_est, 1)
        notes.append("exact directional Z33/Z22 estimation for CRS_ASYM")

    return text, notes


# ==============================================================================
# ۵. ui_web/assets/index.html & app.js
# ==============================================================================
def _patch_html(text: str):
    notes = []
    if 'value="CRS_ASYM"' not in text:
        old_opt = '<option value="CRS">CRS (ستون صلیبی)</option>'
        new_opt = (
            '<option value="CRS">CRS (ستون صلیبی متقارن)</option>\n'
            '                <option value="CRS_ASYM">CRS_ASYM (ستون صلیبی نامتقارن — ۲ مقطع I متفاوت)</option>'
        )
        if old_opt in text:
            text = text.replace(old_opt, new_opt, 1)
            notes.append("added CRS_ASYM option in SD modal")

    if 'id="sdEditRow2"' not in text:
        old_r1 = (
            '            <div class="field"><label>tw (mm):</label><input type="number" step="0.5" id="sdEditTw" class="ltr" style="width:68px;" oninput="App.onSdFieldEdit()" /></div>\n'
            '          </div>'
        )
        new_r1 = (
            '            <div class="field"><label>tw (mm):</label><input type="number" step="0.5" id="sdEditTw" class="ltr" style="width:68px;" oninput="App.onSdFieldEdit()" /></div>\n'
            '          </div>\n'
            '          <div class="toolbar" id="sdEditRow2" style="display:none;background:rgba(56,189,248,0.08);border:1px dashed var(--accent);border-radius:7px;padding:6px 8px;">\n'
            '            <span style="font-size:11px;font-weight:700;color:var(--accent);width:100%;">مقطع I دوم (عمود بر مقطع اول — جهت Y):</span>\n'
            '            <div class="field"><label>d2 (mm):</label><input type="number" step="1" id="sdEditD2" class="ltr" style="width:74px;" oninput="App.onSdFieldEdit()" /></div>\n'
            '            <div class="field"><label>bf2 (mm):</label><input type="number" step="1" id="sdEditBf2" class="ltr" style="width:74px;" oninput="App.onSdFieldEdit()" /></div>\n'
            '            <div class="field"><label>tf2 (mm):</label><input type="number" step="0.5" id="sdEditTf2" class="ltr" style="width:66px;" oninput="App.onSdFieldEdit()" /></div>\n'
            '            <div class="field"><label>tw2 (mm):</label><input type="number" step="0.5" id="sdEditTw2" class="ltr" style="width:66px;" oninput="App.onSdFieldEdit()" /></div>\n'
            '          </div>'
        )
        if old_r1 in text:
            text = text.replace(old_r1, new_r1, 1)
            notes.append("added secondary I-section input row (d2..tw2)")
    return text, notes


def _patch_app_js(text: str):
    notes = []

    old_prev = (
        "  function _renderSdPreview(sec) {\n"
        "    const spec = {\n"
        "      name: sec.name,\n"
        "      shape: sec.shape_family === 'CRS' ? 'CRS_GENERAL' : sec.shape_family,\n"
        "      d_mm: sec.d_mm, bf_mm: sec.bf_mm, tf_mm: sec.tf_mm, tw_mm: sec.tw_mm,\n"
        "      back_to_back_mm: 20, weight_kg_m: '-',\n"
        "    };"
    )
    new_prev = (
        "  function _renderSdPreview(sec) {\n"
        "    const isAsym = sec.shape_family === 'CRS_ASYM';\n"
        "    const spec = {\n"
        "      name: sec.name,\n"
        "      shape: sec.shape_family === 'CRS' ? 'CRS_GENERAL' : sec.shape_family,\n"
        "      d_mm: sec.d_mm, bf_mm: sec.bf_mm, tf_mm: sec.tf_mm, tw_mm: sec.tw_mm,\n"
        "      d2_mm: isAsym ? (sec.d2_mm || sec.d_mm) : sec.d_mm,\n"
        "      bf2_mm: isAsym ? (sec.bf2_mm || sec.bf_mm) : sec.bf_mm,\n"
        "      tf2_mm: isAsym ? (sec.tf2_mm || sec.tf_mm) : sec.tf_mm,\n"
        "      tw2_mm: isAsym ? (sec.tw2_mm || sec.tw_mm) : sec.tw_mm,\n"
        "      back_to_back_mm: 20, weight_kg_m: '-',\n"
        "    };"
    )
    if old_prev in text:
        text = text.replace(old_prev, new_prev, 1)
        notes.append("updated _renderSdPreview with d2..tw2")

    old_sel = (
        "    $('sdEditTf').value = sec.tf_mm;\n"
        "    $('sdEditTw').value = sec.tw_mm;\n\n"
        "    _renderSdPreview(sec);"
    )
    new_sel = (
        "    $('sdEditTf').value = sec.tf_mm;\n"
        "    $('sdEditTw').value = sec.tw_mm;\n"
        "    const row2 = $('sdEditRow2');\n"
        "    if (row2) {\n"
        "      const isAsym = famSel.value === 'CRS_ASYM';\n"
        "      row2.style.display = isAsym ? 'flex' : 'none';\n"
        "      $('sdEditD2').value = sec.d2_mm || sec.d_mm;\n"
        "      $('sdEditBf2').value = sec.bf2_mm || sec.bf_mm;\n"
        "      $('sdEditTf2').value = sec.tf2_mm || sec.tf_mm;\n"
        "      $('sdEditTw2').value = sec.tw2_mm || sec.tw_mm;\n"
        "    }\n\n"
        "    _renderSdPreview(sec);"
    )
    if old_sel in text:
        text = text.replace(old_sel, new_sel, 1)
        notes.append("synced sdEditRow2 in selectSdSection")

    old_edit = (
        "    sec.tf_mm = Number($('sdEditTf').value) || 0;\n"
        "    sec.tw_mm = Number($('sdEditTw').value) || 0;\n"
        "    sec.is_incomplete = !(sec.d_mm > 0 && sec.bf_mm > 0 && (sec.shape_family === 'RECT' || (sec.tf_mm > 0 && sec.tw_mm > 0)));"
    )
    new_edit = (
        "    sec.tf_mm = Number($('sdEditTf').value) || 0;\n"
        "    sec.tw_mm = Number($('sdEditTw').value) || 0;\n"
        "    const row2 = $('sdEditRow2');\n"
        "    if (row2) {\n"
        "      const isAsym = sec.shape_family === 'CRS_ASYM';\n"
        "      if (isAsym && row2.style.display === 'none') {\n"
        "        $('sdEditD2').value = sec.d2_mm || sec.d_mm;\n"
        "        $('sdEditBf2').value = sec.bf2_mm || sec.bf_mm;\n"
        "        $('sdEditTf2').value = sec.tf2_mm || sec.tf_mm;\n"
        "        $('sdEditTw2').value = sec.tw2_mm || sec.tw_mm;\n"
        "      }\n"
        "      row2.style.display = isAsym ? 'flex' : 'none';\n"
        "      if (isAsym) {\n"
        "        sec.d2_mm = Number($('sdEditD2').value) || 0;\n"
        "        sec.bf2_mm = Number($('sdEditBf2').value) || 0;\n"
        "        sec.tf2_mm = Number($('sdEditTf2').value) || 0;\n"
        "        sec.tw2_mm = Number($('sdEditTw2').value) || 0;\n"
        "      }\n"
        "    }\n"
        "    sec.is_incomplete = !(sec.d_mm > 0 && sec.bf_mm > 0 && (sec.shape_family === 'RECT' || (sec.tf_mm > 0 && sec.tw_mm > 0)) && (sec.shape_family !== 'CRS_ASYM' || (sec.d2_mm > 0 && sec.bf2_mm > 0 && sec.tf2_mm > 0 && sec.tw2_mm > 0)));"
    )
    if old_edit in text:
        text = text.replace(old_edit, new_edit, 1)
        notes.append("handled CRS_ASYM live edit in onSdFieldEdit")

    old_save = (
        "        name: s.name, shape_family: s.shape_family,\n"
        "        d_mm: s.d_mm, bf_mm: s.bf_mm, tf_mm: s.tf_mm, tw_mm: s.tw_mm,\n"
        "        verified: true,"
    )
    new_save = (
        "        name: s.name, shape_family: s.shape_family,\n"
        "        d_mm: s.d_mm, bf_mm: s.bf_mm, tf_mm: s.tf_mm, tw_mm: s.tw_mm,\n"
        "        d2_mm: s.d2_mm || 0, bf2_mm: s.bf2_mm || 0, tf2_mm: s.tf2_mm || 0, tw2_mm: s.tw2_mm || 0,\n"
        "        verified: true,"
    )
    if old_save in text:
        text = text.replace(old_save, new_save, 1)
        notes.append("sent d2..tw2 in saveAllSdSections")

    return text, notes


# ==============================================================================
# ۶. ui_web/assets/three_viewers.js & svg_drawers.js
# ==============================================================================
def _patch_three_viewers(text: str):
    notes = []

    old_fn = (
        "  function _buildVerticalColumnMesh(family, d, bf, tf, tw, h, mat, edgeCol, gap = 0.02) {\n"
        "    const g = new THREE.Group();\n"
        "    const fam = String(family || 'BOX').toUpperCase();\n"
        "    const hw = Math.max(0.02, d - 2 * tf);\n\n"
        "    const addVerticalI = (rotY = 0, offZ = 0) => {\n"
        "      const ig = new THREE.Group();\n"
        "      _addBox(ig, tf, h, bf, mat, [-d / 2 + tf / 2, 0, 0], edgeCol);\n"
        "      _addBox(ig, tf, h, bf, mat, [d / 2 - tf / 2, 0, 0], edgeCol);\n"
        "      _addBox(ig, hw, h, tw, mat, [0, 0, 0], edgeCol);\n"
        "      ig.rotation.y = rotY;\n"
        "      ig.position.z = offZ;\n"
        "      g.add(ig);\n"
        "    };\n\n"
        "    if (fam === 'BOX') {\n"
        "      g.add(_buildHollowBoxMesh(d, h, bf, tw, tf, mat, edgeCol));\n"
        "    } else if (fam === 'CRS' || fam === 'CRS_GENERAL') {\n"
        "      // دو مقطع I عمودی هم‌محور روی محور Y با چرخش دقیق ۹۰ درجه (بدون قفل اویلر!)\n"
        "      addVerticalI(0, 0);\n"
        "      addVerticalI(Math.PI / 2, 0);"
    )
    new_fn = (
        "  function _buildVerticalColumnMesh(family, d, bf, tf, tw, h, mat, edgeCol, gap = 0.02, sec2 = null) {\n"
        "    const g = new THREE.Group();\n"
        "    const fam = String(family || 'BOX').toUpperCase();\n\n"
        "    const addVerticalI = (di, bfi, tfi, twi, rotY = 0, offZ = 0) => {\n"
        "      const ig = new THREE.Group();\n"
        "      const hwi = Math.max(0.02, di - 2 * tfi);\n"
        "      _addBox(ig, tfi, h, bfi, mat, [-di / 2 + tfi / 2, 0, 0], edgeCol);\n"
        "      _addBox(ig, tfi, h, bfi, mat, [di / 2 - tfi / 2, 0, 0], edgeCol);\n"
        "      _addBox(ig, hwi, h, twi, mat, [0, 0, 0], edgeCol);\n"
        "      ig.rotation.y = rotY;\n"
        "      ig.position.z = offZ;\n"
        "      g.add(ig);\n"
        "    };\n\n"
        "    if (fam === 'BOX') {\n"
        "      g.add(_buildHollowBoxMesh(d, h, bf, tw, tf, mat, edgeCol));\n"
        "    } else if (fam === 'CRS' || fam === 'CRS_ASYM' || fam === 'CRS_GENERAL') {\n"
        "      const d2 = (sec2 && sec2.d > 0) ? sec2.d : d;\n"
        "      const bf2 = (sec2 && sec2.bf > 0) ? sec2.bf : bf;\n"
        "      const tf2 = (sec2 && sec2.tf > 0) ? sec2.tf : tf;\n"
        "      const tw2 = (sec2 && sec2.tw > 0) ? sec2.tw : tw;\n"
        "      addVerticalI(d, bf, tf, tw, 0, 0);\n"
        "      addVerticalI(d2, bf2, tf2, tw2, Math.PI / 2, 0);"
    )
    if old_fn in text:
        text = text.replace(old_fn, new_fn, 1)
        text = text.replace("addVerticalI(0, -zOff);\n      addVerticalI(0, zOff);", "addVerticalI(d, bf, tf, tw, 0, -zOff);\n      addVerticalI(d, bf, tf, tw, 0, zOff);", 1)
        text = text.replace("    } else {\n      addVerticalI(0, 0);", "    } else {\n      addVerticalI(d, bf, tf, tw, 0, 0);", 1)
        notes.append("updated _buildVerticalColumnMesh for CRS_ASYM")

    old_s3d = (
        "    } else if (shape === 'CRS_GENERAL' || shape === 'CRS') {\n"
        "      const col = _buildVerticalColumnMesh('CRS', d, bf, tf, tw, L, M.beamSteel, M.edgeCol);\n"
        "      root.add(col);"
    )
    new_s3d = (
        "    } else if (shape === 'CRS_GENERAL' || shape === 'CRS' || shape === 'CRS_ASYM') {\n"
        "      const s2 = (shape === 'CRS_ASYM') ? {\n"
        "        d: Math.max(0.08, (Number(spec.d2_mm) || Number(spec.d_mm) || 300) * S),\n"
        "        bf: Math.max(0.06, (Number(spec.bf2_mm) || Number(spec.bf_mm) || 150) * S),\n"
        "        tf: Math.max(0.006, (Number(spec.tf2_mm) || Number(spec.tf_mm) || 12) * S),\n"
        "        tw: Math.max(0.006, (Number(spec.tw2_mm) || Number(spec.tw_mm) || 8) * S),\n"
        "      } : null;\n"
        "      const col = _buildVerticalColumnMesh(shape, d, bf, tf, tw, L, M.beamSteel, M.edgeCol, 0.02, s2);\n"
        "      root.add(col);"
    )
    if old_s3d in text:
        text = text.replace(old_s3d, new_s3d, 1)
        notes.append("passed sec2 in _buildSection3D")

    old_c3d = "    const colMesh = _buildVerticalColumnMesh(colFam, colD, colBf, colTf, colTw, colH, M.colSteel, M.edgeCol);"
    new_c3d = (
        "    const colSec2 = (colFam === 'CRS_ASYM') ? { d: Math.max(0.18, (cd.d2_mm || cd.d_mm || 400) * S), bf: Math.max(0.14, (cd.bf2_mm || cd.bf_mm || 250) * S), tf: Math.max(0.01, (cd.tf2_mm || cd.tf_mm || 16) * S), tw: Math.max(0.008, (cd.tw2_mm || cd.tw_mm || 12) * S) } : null;\n"
        "    const colMesh = _buildVerticalColumnMesh(colFam, colD, colBf, colTf, colTw, colH, M.colSteel, M.edgeCol, 0.02, colSec2);"
    )
    if "colSec2" not in text and old_c3d in text:
        text = text.replace(old_c3d, new_c3d, 1)
        notes.append("passed sec2 in _buildConnection3D")

    old_pz3d = (
        "    } else if (fam === 'CRS' || fam === 'CRS_GENERAL') {\n"
        "      root.add(_buildVerticalColumnMesh('CRS', dc, bfc, tfc, twc, colH, M.colSteel, M.edgeCol));"
    )
    new_pz3d = (
        "    } else if (fam === 'CRS' || fam === 'CRS_ASYM' || fam === 'CRS_GENERAL') {\n"
        "      const pzSec2 = (fam === 'CRS_ASYM') ? { d: Math.max(0.18, (cd.d2_mm || cd.d_mm || 400) * S), bf: Math.max(0.14, (cd.bf2_mm || cd.bf_mm || 250) * S), tf: Math.max(0.01, (cd.tf2_mm || cd.tf_mm || 16) * S), tw: Math.max(0.008, (cd.tw2_mm || cd.tw_mm || 12) * S) } : null;\n"
        "      root.add(_buildVerticalColumnMesh(fam, dc, bfc, tfc, twc, colH, M.colSteel, M.edgeCol, 0.02, pzSec2));"
    )
    if old_pz3d in text:
        text = text.replace(old_pz3d, new_pz3d, 1)
        notes.append("passed sec2 in _buildPanelZone3D")

    old_sc3d = (
        "    const colBot = _buildVerticalColumnMesh(cb.family, dB, bfB, tfB, twB, 0.90, M.colSteel, M.edgeCol);\n"
        "    colBot.position.y = -0.45 - bD / 2;\n"
        "    root.add(colBot);\n\n"
        "    if (!row.is_roof) {\n"
        "      const colTop = _buildVerticalColumnMesh(ct.family, dT, bfT, tfT, twT, 0.90, M.colSteel, M.edgeCol);\n"
        "      colTop.position.y = 0.45 + bD / 2;\n"
        "      root.add(colTop);\n"
        "    }\n\n"
        "    // هسته گره با مقطع واقعی ستون و رنگ وضعیت (سبز قبول / قرمز رد)\n"
        "    const coreMat = row.overall_ok ? M.okGlow : M.ngGlow;\n"
        "    root.add(_buildVerticalColumnMesh(cb.family, dB * 1.02, bfB * 1.02, tfB, twB, bD * 1.04, coreMat, M.edgeCol));"
    )
    new_sc3d = (
        "    const mkS2 = (c) => (String(c.family || '').toUpperCase() === 'CRS_ASYM') ? { d: Math.max(0.18, (c.d2_mm || c.d_mm || 400) * S), bf: Math.max(0.14, (c.bf2_mm || c.bf_mm || 250) * S), tf: Math.max(0.01, (c.tf2_mm || c.tf_mm || 16) * S), tw: Math.max(0.008, (c.tw2_mm || c.tw_mm || 12) * S) } : null;\n"
        "    const s2B = mkS2(cb), s2T = mkS2(ct);\n"
        "    const colBot = _buildVerticalColumnMesh(cb.family, dB, bfB, tfB, twB, 0.90, M.colSteel, M.edgeCol, 0.02, s2B);\n"
        "    colBot.position.y = -0.45 - bD / 2;\n"
        "    root.add(colBot);\n\n"
        "    if (!row.is_roof) {\n"
        "      const colTop = _buildVerticalColumnMesh(ct.family, dT, bfT, tfT, twT, 0.90, M.colSteel, M.edgeCol, 0.02, s2T);\n"
        "      colTop.position.y = 0.45 + bD / 2;\n"
        "      root.add(colTop);\n"
        "    }\n\n"
        "    const coreMat = row.overall_ok ? M.okGlow : M.ngGlow;\n"
        "    root.add(_buildVerticalColumnMesh(cb.family, dB * 1.02, bfB * 1.02, tfB, twB, bD * 1.04, coreMat, M.edgeCol, 0.02, s2B));"
    )
    if old_sc3d in text:
        text = text.replace(old_sc3d, new_sc3d, 1)
        notes.append("passed sec2 in _buildSCWB3D")

    return text, notes


def _patch_svg_drawers(text: str):
    notes = []
    old_crs = (
        "    } else if (shape === 'CRS_GENERAL') {\n"
        "      shapes += r(-bf / 2, -d / 2, bf, tf) + r(-bf / 2, d / 2 - tf, bf, tf) + r(-tw / 2, -d / 2 + tf, tw, hw);\n"
        "      shapes += r(-d / 2, -bf / 2, tf, bf) + r(d / 2 - tf, -bf / 2, tf, bf) + r(-d / 2 + tf, -tw / 2, hw, tw);"
    )
    new_crs = (
        "    } else if (shape === 'CRS_GENERAL' || shape === 'CRS' || shape === 'CRS_ASYM') {\n"
        "      const d2 = (shape === 'CRS_ASYM' && Number(spec.d2_mm) > 0) ? Number(spec.d2_mm) : d;\n"
        "      const bf2 = (shape === 'CRS_ASYM' && Number(spec.bf2_mm) > 0) ? Number(spec.bf2_mm) : bf;\n"
        "      const tf2 = (shape === 'CRS_ASYM' && Number(spec.tf2_mm) > 0) ? Number(spec.tf2_mm) : tf;\n"
        "      const tw2 = (shape === 'CRS_ASYM' && Number(spec.tw2_mm) > 0) ? Number(spec.tw2_mm) : tw;\n"
        "      const hw2 = Math.max(4, d2 - 2 * tf2);\n"
        "      shapes += r(-bf / 2, -d / 2, bf, tf) + r(-bf / 2, d / 2 - tf, bf, tf) + r(-tw / 2, -d / 2 + tf, tw, hw);\n"
        "      shapes += r(-d2 / 2, -bf2 / 2, tf2, bf2) + r(d2 / 2 - tf2, -bf2 / 2, tf2, bf2) + r(-d2 / 2 + tf2, -tw2 / 2, hw2, tw2);"
    )
    if old_crs in text:
        text = text.replace(old_crs, new_crs, 1)
        notes.append("added CRS_ASYM 2D SVG rendering")
    return text, notes


# ==============================================================================
# ۷. reports/dxf/sheet_sections.py & sheet_framing.py
# ==============================================================================
def _patch_dxf_sections(text: str):
    notes = []
    old_crs = (
        '    if fam == "CRS":\n'
        '        _draw_rect_poly(space, cx - bf / 2.0, cy + d / 2.0 - tf, bf, tf, layer=layer_steel)\n'
        '        _draw_rect_poly(space, cx - bf / 2.0, cy - d / 2.0, bf, tf, layer=layer_steel)\n'
        '        _draw_rect_poly(space, cx - tw / 2.0, cy - d / 2.0 + tf, tw, hw, layer=layer_steel)\n'
        '        _draw_rect_poly(space, cx - d / 2.0, cy - bf / 2.0, tf, bf, layer=layer_steel)\n'
        '        _draw_rect_poly(space, cx + d / 2.0 - tf, cy - bf / 2.0, tf, bf, layer=layer_steel)\n'
        '        _draw_rect_poly(space, cx - d / 2.0 + tf, cy - tw / 2.0, hw, tw, layer=layer_steel)\n'
        '        add_linear_dim(space, (cx - d / 2.0, cy + d / 2.0), (cx + d / 2.0, cy + d / 2.0), distance=75.0, angle=0.0, dimstyle=dimstyle)\n'
        '        add_linear_dim(space, (cx - d / 2.0, cy - d / 2.0), (cx - d / 2.0, cy + d / 2.0), distance=-95.0, angle=90.0, dimstyle=dimstyle)\n'
        '        add_leader_callout(space, (cx + tw / 2.0, cy + d * 0.25), (cx + d / 2.0 + 50.0, cy + d * 0.25), 230.0, f"WEB: PL{hw:.0f}x{tw:.0f}")\n'
        '        add_leader_callout(space, (cx + bf / 2.0, cy + d / 2.0 - tf / 2.0), (cx + d / 2.0 + 50.0, cy + d / 2.0 - tf / 2.0), 230.0, f"4FL: PL{bf:.0f}x{tf:.0f}")\n'
        '        add_section_circle_title(space, sec.name, steel_grade, "SC. 1:10", cx, cy - d / 2.0 - 170.0, max(540.0, d * 0.9), 42.0)'
    )
    new_crs = (
        '    if fam in ("CRS", "CRS_ASYM"):\n'
        '        d2 = max(60.0, sec.d_sec2 * 1000.0)\n'
        '        bf2 = max(40.0, sec.bf_sec2 * 1000.0)\n'
        '        tf2 = max(4.0, sec.tf_sec2 * 1000.0)\n'
        '        tw2 = max(4.0, sec.tw_sec2 * 1000.0)\n'
        '        hw2 = max(10.0, d2 - 2.0 * tf2)\n'
        '        _draw_rect_poly(space, cx - bf / 2.0, cy + d / 2.0 - tf, bf, tf, layer=layer_steel)\n'
        '        _draw_rect_poly(space, cx - bf / 2.0, cy - d / 2.0, bf, tf, layer=layer_steel)\n'
        '        _draw_rect_poly(space, cx - tw / 2.0, cy - d / 2.0 + tf, tw, hw, layer=layer_steel)\n'
        '        _draw_rect_poly(space, cx - d2 / 2.0, cy - bf2 / 2.0, tf2, bf2, layer=layer_steel)\n'
        '        _draw_rect_poly(space, cx + d2 / 2.0 - tf2, cy - bf2 / 2.0, tf2, bf2, layer=layer_steel)\n'
        '        _draw_rect_poly(space, cx - d2 / 2.0 + tf2, cy - tw2 / 2.0, hw2, tw2, layer=layer_steel)\n'
        '        add_linear_dim(space, (cx - d2 / 2.0, cy + d / 2.0), (cx + d2 / 2.0, cy + d / 2.0), distance=75.0, angle=0.0, dimstyle=dimstyle)\n'
        '        add_linear_dim(space, (cx - d2 / 2.0, cy - d / 2.0), (cx - d2 / 2.0, cy + d / 2.0), distance=-95.0, angle=90.0, dimstyle=dimstyle)\n'
        '        x_r = cx + max(d2, bf) / 2.0 + 50.0\n'
        '        add_leader_callout(space, (cx + bf / 2.0, cy + d / 2.0 - tf / 2.0), (x_r, cy + d / 2.0 - tf / 2.0), 250.0, f"I1: {d:.0f}x{bf:.0f} ({tf:.0f}/{tw:.0f})")\n'
        '        add_leader_callout(space, (cx + d2 / 2.0, cy), (x_r, cy - d * 0.12), 250.0, f"I2: {d2:.0f}x{bf2:.0f} ({tf2:.0f}/{tw2:.0f})")\n'
        '        add_section_circle_title(space, sec.name, steel_grade, "SC. 1:10", cx, cy - d / 2.0 - 170.0, max(540.0, max(d, d2) * 0.9), 42.0)'
    )
    if old_crs in text:
        text = text.replace(old_crs, new_crs, 1)
        notes.append("added CRS_ASYM rendering & labels in DXF sheet_sections")
    return text, notes


def _patch_dxf_framing(text: str):
    notes = []
    old_f = (
        '    if fam == "CRS":\n'
        '        tf_c = max(8.0, bf_cm * 0.35)\n'
        '        for pts in [\n'
        '            [(-bf_cm / 2.0, -d_cm / 2.0), (bf_cm / 2.0, -d_cm / 2.0), (bf_cm / 2.0, d_cm / 2.0), (-bf_cm / 2.0, d_cm / 2.0)],\n'
        '            [(-d_cm / 2.0, -tf_c / 2.0), (d_cm / 2.0, -tf_c / 2.0), (d_cm / 2.0, tf_c / 2.0), (-d_cm / 2.0, tf_c / 2.0)],\n'
        '        ]:'
    )
    new_f = (
        '    if fam in ("CRS", "CRS_ASYM"):\n'
        '        d2_cm = max(emphasize_min_cm, (sec.d_sec2 * 100.0) if sec else d_cm)\n'
        '        bf2_cm = max(8.0, (sec.bf_sec2 * 100.0) if sec else bf_cm * 0.35)\n'
        '        for pts in [\n'
        '            [(-bf_cm / 2.0, -d_cm / 2.0), (bf_cm / 2.0, -d_cm / 2.0), (bf_cm / 2.0, d_cm / 2.0), (-bf_cm / 2.0, d_cm / 2.0)],\n'
        '            [(-d2_cm / 2.0, -bf2_cm / 2.0), (d2_cm / 2.0, -bf2_cm / 2.0), (d2_cm / 2.0, bf2_cm / 2.0), (-d2_cm / 2.0, bf2_cm / 2.0)],\n'
        '        ]:'
    )
    if old_f in text:
        text = text.replace(old_f, new_f, 1)
        notes.append("added CRS_ASYM plan rendering in DXF sheet_framing")
    return text, notes


def main() -> None:
    print("=" * 74)
    print("افزودن پشتیبانی کامل از ستون صلیبی نامتقارن (CRS_ASYM)")
    print("=" * 74)
    patch_file("core/models.py", _patch_models, check_python=True)
    patch_file("core/extractors.py", _patch_extractors, check_python=True)
    patch_file("design/panel_zone.py", _patch_panel_zone, check_python=True)
    patch_file("ui_web/backend_api.py", _patch_backend, check_python=True)
    patch_file("ui_web/assets/index.html", _patch_html, check_python=False)
    patch_file("ui_web/assets/app.js", _patch_app_js, check_python=False)
    patch_file("ui_web/assets/three_viewers.js", _patch_three_viewers, check_python=False)
    patch_file("ui_web/assets/svg_drawers.js", _patch_svg_drawers, check_python=False)
    patch_file("reports/dxf/sheet_sections.py", _patch_dxf_sections, check_python=True)
    patch_file("reports/dxf/sheet_framing.py", _patch_dxf_framing, check_python=True)
    print("=" * 74)
    print("تمام! حالا 'python main.py' را اجرا کرده و در پنجره بررسی مقاطع، CRS_ASYM را تست کنید.")


if __name__ == "__main__":
    main()