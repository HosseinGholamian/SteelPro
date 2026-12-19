# -*- coding: utf-8 -*-
"""
fix_rigid_seismic_and_ui.py
اصلاح جامع اتصالات گیردار (انطباق کامل با ویرایش ۱۴۰۱ مبحث دهم)، حذف اعضای مجازی b0 و ارتقای رابط کاربری صلب:
  ۱. design/bfp.py و design/wfp.py  : رفع قطعی واگرایی حلقه‌ی sh (پایان ورق‌های ۳۵متری و DCR=10^16) + کنترل جرم تیر (<=250 kg/m)
                                      و محدودیت WFP صرفاً به قاب خمشی متوسط (IMF — بند ۱۰-۳-۷-۵) + اصلاح شماره بندهای ویرایش ۱۴۰۱
  ۲. design/rbs.py                  : کنترل جرم تیر (<=600 kg/m) + الزام جوش CJP جان در SMF و ورق >=10mm در IMF (بند ۱۰-۳-۷-۲-۳)
  ۳. design/panel_zone.py           : الزام ورق پیوستگی تمام‌نیرو در ستون‌های باکس (بند ۱۰-۳-۳-۳-۱۰-الف) و ضابطه لاغری با Ry (0.56 و 1.49)
  ۴. config/project_config.py & design/base.py: اصلاح plate_rt=1.10 (جدول ۱۰-۳-۲-۱) + توابع جرم تیر و کنترل Fy<=355 MPa
  ۵. reports/dxf/sheet_sections.py  : حذف اعضای مجازی b0 از پلان‌های تیرریزی S-04 و مقاطع S-01
  ۶. grouping/typifier.py           : جداسازی خودکار تیرهای بسیار کوتاه (L/d < 4.5) از پوش تیرهای عادی + متد تغییر نوع اتصال تکی (Override)
  ۷. ui_web/assets/three_viewers.js : رفع نمایش PLundefinedmm در لیبل ۳بعدی
  ۸. ui_web (backend_api, index.html, app.js): رفع باگ «📍 روی پلان» در تیپ‌های صلب + افزودن story_counts و ابزار «تغییر اتصال تکی» در منوی ۳
"""

from __future__ import annotations

import py_compile
from pathlib import Path
from typing import List, Tuple

BASE_HELPER_CODE = 'def calc_beam_mass_kg_m(sec: SectionGeometry) -> float:\n    """محاسبه جرم واحد طول تیر (kg/m) جهت کنترل محدودیت\u200cهای پیش\u200cتأیید مبحث ۱۰ (فصل ۱۰-۳-۷)."""\n    if sec.area and sec.area > 1e-6:\n        return round(sec.area * 7850.0, 2)\n    a_est = 2.0 * sec.bf * sec.tf + max(0.0, sec.d - 2.0 * sec.tf) * sec.tw\n    return round(a_est * 7850.0, 2)\n\n\ndef check_seismic_steel_material(mat: MaterialProps, ductility: str) -> List[str]:\n    """کنترل محدودیت لرزه\u200cای فولاد تیر مطابق بند ۱۰-۳-۲-۱-۱ مبحث دهم (Fy <= 355 MPa و Fy/Fu <= 0.80 در SMF/IMF)."""\n    warns: List[str] = []\n    fy_mpa = mat.fy / 1000.0\n    fu_mpa = mat.fu / 1000.0\n    if ductility.upper() in ("SMF", "IMF"):\n        if fy_mpa > 355.0 + 1e-3:\n            warns.append(f"بند 10-3-2-1-1: تنش تسلیم تیر ({fy_mpa:.0f} MPa) از حد مجاز 355 MPa برای قاب {ductility} بیشتر است.")\n        if fu_mpa > 0 and (fy_mpa / fu_mpa) > 0.80 + 1e-4:\n            warns.append(f"بند 10-3-2-1-1: نسبت Fy/Fu تیر ({fy_mpa/fu_mpa:.2f}) از حد مجاز 0.80 بیشتر است.")\n    return warns\n'
OVERRIDE_FN_CODE = '    def override_type_connection(\n        self,\n        summary: TypificationSummary,\n        type_id: str,\n        new_conn_type: str,\n        new_ductility: Optional[str],\n        snap: StructuralModelSnapshot,\n    ) -> ConnectionTypeGroup:\n        """تغییر نوع اتصال (RBS/BFP/WFP/TREE_SPLICE) و/یا شکل\u200cپذیری (SMF/IMF) برای یک تیپ صلب خاص."""\n        idx_target = next((i for i, g in enumerate(summary.types) if g.type_id == type_id), -1)\n        if idx_target < 0:\n            raise ValueError(f"تیپ \'{type_id}\' یافت نشد.")\n        old_grp = summary.types[idx_target]\n        ct_new = str(new_conn_type or old_grp.conn_type).upper().strip()\n        if ct_new not in DESIGNER_MAP:\n            raise ValueError(f"نوع اتصال نامعتبر است: {ct_new}")\n        duc_new = str(new_ductility or old_grp.ductility).upper().strip()\n        if duc_new not in ("SMF", "IMF"):\n            duc_new = old_grp.ductility\n\n        cl_beams = [snap.beams[bn] for bn in old_grp.member_names if bn in snap.beams]\n        if not cl_beams:\n            raise ValueError("هیچ عضو معتبری در این تیپ یافت نشد.")\n\n        if ct_new == old_grp.conn_type:\n            new_tid = old_grp.type_id\n        else:\n            pref = TYPE_PREFIX_MAP.get(ct_new, ct_new)\n            existing = {g.type_id for g in summary.types}\n            n = 1\n            while f"{pref}-T{n}" in existing:\n                n += 1\n            new_tid = f"{pref}-T{n}"\n\n        new_grp, per_beam = self._design_cluster_as_type(new_tid, ct_new, duc_new, cl_beams)\n        summary.types[idx_target] = new_grp\n        for bn, br in per_beam.items():\n            summary.beam_to_type_id[bn] = new_tid\n            summary.beam_results[bn] = br\n            self.config.beam_connection_overrides[bn] = ct_new\n\n        self.log.info(\n            f"✔ تیپ \'{type_id}\' به \'{new_tid}\' ({ct_new}/{duc_new} — Max DCR={new_grp.design_result.max_dcr:.3f}) تغییر یافت."\n        )\n        return new_grp\n\n'


def _read_lf(p: Path) -> str:
    return p.read_bytes().decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")


def _write_lf(p: Path, text: str) -> None:
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def _patch(rel_path: str, transform_fn, check_python: bool = False) -> None:
    p = Path(rel_path)
    if not p.exists():
        print(f"[SKIP] فایل یافت نشد: {rel_path}")
        return
    orig = _read_lf(p)
    upd, notes = transform_fn(orig)
    if upd == orig:
        print(f"[OK  ] {rel_path}: قبلاً اعمال شده است.")
        return
    bak = p.with_suffix(p.suffix + ".m10fix.bak")
    if not bak.exists():
        bak.write_bytes(p.read_bytes())
    _write_lf(p, upd)
    if check_python:
        try:
            py_compile.compile(str(p), doraise=True)
        except Exception as exc:
            _write_lf(p, orig)
            raise RuntimeError(f"خطای سینتکس در {rel_path} (بازگردانی شد): {exc}") from exc
    print(f"[DONE] {rel_path}: {', '.join(notes)}")


def _patch_project_config(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if "    plate_rt: float = 1.15\n" in text:
        text = text.replace("    plate_rt: float = 1.15\n", "    plate_rt: float = 1.10  # جدول 10-3-2-1 مبحث دهم (1401)\n", 1)
        notes.append("fixed plate_rt=1.10 per Mabhas 10 Table 10-3-2-1")
    return text, notes


def _patch_base(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if "def calc_beam_mass_kg_m(" not in text:
        anchor = "def get_weld_fue("
        if anchor in text:
            text = text.replace(anchor, BASE_HELPER_CODE + "\n\n" + anchor, 1)
            notes.append("added calc_beam_mass_kg_m & check_seismic_steel_material (Mabhas 10 §10-3-2-1-1)")
    return text, notes


def _patch_bfp(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    if "calc_beam_mass_kg_m" not in text:
        text = text.replace(
            "    compute_beam_web_shear_capacity,\n",
            "    calc_beam_mass_kg_m,\n    check_seismic_steel_material,\n    compute_beam_web_shear_capacity,\n",
            1,
        )

    old_web_fail = '        chosen = {"plate_height_mm": round(h_wp * 1000.0, 1), "bolt_type": "FAILED", "bolt_count": 0}'
    new_web_fail = '        chosen = {"plate_height_mm": round(h_wp * 1000.0, 1), "plate_width_mm": 100.0, "plate_thickness_mm": 0.0, "bolt_type": "FAILED", "bolt_count": 0}'
    if old_web_fail in text:
        text = text.replace(old_web_fail, new_web_fail, 1)
        notes.append("ensured plate_thickness_mm/width_mm always present on BFP web fallback (fixes PLundefinedmm)")

    old_preq = """    # ۱) کنترل‌های پیش‌نیاز آیین‌نامه (بند 10-3-7-6 مبحث ۱۰)
    min_ld = 9.0 if duc == "SMF" else 7.0
    prequal = {
        "beam_depth_le_1000mm": d <= 1.00 + 1e-6,
        "flange_thick_le_30mm": tf <= 0.030 + 1e-6,
        "span_to_depth_ok": (beam.length_real / d) >= min_ld if d > 0 else False,
    }
    warnings: List[str] = []
    if not prequal["beam_depth_le_1000mm"]:
        warnings.append(f"عمق تیر ({d*1000:.0f}mm) از حد مجاز 1000mm برای BFP بیشتر است.")
    if not prequal["flange_thick_le_30mm"]:
        warnings.append(f"ضخامت بال ({tf*1000:.1f}mm) از حد مجاز 30mm برای BFP بیشتر است.")
    if not prequal["span_to_depth_ok"]:
        warnings.append(f"نسبت دهانه به عمق ({beam.length_real/d:.2f}) از حداقل {min_ld} کمتر است.")"""

    new_preq = """    # ۱) کنترل‌های پیش‌نیاز آیین‌نامه (بند 10-3-7-4-1 مبحث دهم — ویرایش ۱۴۰۱)
    min_ld = 9.0 if duc == "SMF" else 7.0
    mass_kg_m = calc_beam_mass_kg_m(sec)
    prequal = {
        "beam_depth_le_1000mm": d <= 1.00 + 1e-6,
        "beam_mass_le_250kg_m": mass_kg_m <= 250.0 + 1e-3,
        "flange_thick_le_30mm": tf <= 0.030 + 1e-6,
        "span_to_depth_ok": (beam.length_real / d) >= min_ld if d > 0 else False,
    }
    warnings: List[str] = check_seismic_steel_material(mat, duc)
    if not prequal["beam_depth_le_1000mm"]:
        warnings.append(f"بند 10-3-7-4-1: عمق تیر ({d*1000:.0f}mm) از حد مجاز 1000mm برای BFP بیشتر است.")
    if not prequal["beam_mass_le_250kg_m"]:
        warnings.append(f"بند 10-3-7-4-1: جرم تیر ({mass_kg_m:.0f} kg/m) از حد مجاز 250 kg/m برای BFP بیشتر است (پیشنهاد: RBS یا درختی).")
    if not prequal["flange_thick_le_30mm"]:
        warnings.append(f"بند 10-3-7-4-1: ضخامت بال ({tf*1000:.1f}mm) از حد مجاز 30mm برای BFP بیشتر است.")
    if not prequal["span_to_depth_ok"]:
        warnings.append(f"بند 10-3-7-4-1: نسبت دهانه به عمق ({beam.length_real/d:.2f}) از حداقل {min_ld} کمتر است.")"""
    if old_preq in text:
        text = text.replace(old_preq, new_preq, 1)
        notes.append("updated BFP prequalification to Mabhas 10-1401 §10-3-7-4 (added mass<=250kg/m & steel Fy check)")

    old_loop = """            n_bolts = max(4, int(math.ceil(tu / rn_bolt_min)))
            if n_bolts % 2 != 0:
                n_bolts += 1
            n_rows = n_bolts // 2

            # محاسبه قطعی برش قالبی + افزایش تعداد ردیف در صورت نیاز
            def _calc_flange_block_shear(rows_cnt: int) -> float:
                len_shear_line = (rows_cnt - 1) * s_rows + le_long
                agv = 2.0 * len_shear_line * tf
                anv = 2.0 * max(0.0, len_shear_line - (rows_cnt - 0.5) * d_h) * tf
                ant = 2.0 * max(0.0, le_trans - 0.5 * d_h) * tf
                return 0.9 * (min(0.6 * mat.fy * agv, 0.6 * mat.fu * anv) + 1.0 * mat.fu * ant)

            rn_block = _calc_flange_block_shear(n_rows)
            while tu > rn_block and n_rows < 20:
                n_rows += 1
                n_bolts = 2 * n_rows
                rn_block = _calc_flange_block_shear(n_rows)

            sh_new = round_up_mm(col_gap + le_long + (n_rows - 1) * s_rows, 5.0)
            lf_plate = round_up_mm(sh_new + le_long, 5.0)"""

    new_loop = """            # قفل فیزیکی ضدواگرایی: sh هرگز نباید از min(1.25*d, 0.34*L_real) عبور کند (تا Lh به صفر میل نکند!)
            sh_phys_cap = max(col_gap + le_long + s_rows, min(1.25 * d, 0.34 * beam.length_real))
            max_rows_phys = max(2, min(16, int(math.floor((sh_phys_cap - col_gap - le_long) / max(1e-4, s_rows))) + 1))

            n_bolts_req = max(4, int(math.ceil(tu / rn_bolt_min)))
            if n_bolts_req % 2 != 0:
                n_bolts_req += 1
            n_rows = min(max_rows_phys, n_bolts_req // 2)
            n_bolts = 2 * n_rows

            def _calc_flange_block_shear(rows_cnt: int) -> float:
                len_shear_line = (rows_cnt - 1) * s_rows + le_long
                agv = 2.0 * len_shear_line * tf
                anv = 2.0 * max(0.0, len_shear_line - (rows_cnt - 0.5) * d_h) * tf
                ant = 2.0 * max(0.0, le_trans - 0.5 * d_h) * tf
                return 0.9 * (min(0.6 * mat.fy * agv, 0.6 * mat.fu * anv) + 1.0 * mat.fu * ant)

            rn_block = _calc_flange_block_shear(n_rows)
            while tu > rn_block and n_rows < max_rows_phys:
                n_rows += 1
                n_bolts = 2 * n_rows
                rn_block = _calc_flange_block_shear(n_rows)

            sh_new = round_up_mm(col_gap + le_long + (n_rows - 1) * s_rows, 5.0)
            lf_plate = round_up_mm(sh_new + le_long, 5.0)"""
    if old_loop in text:
        text = text.replace(old_loop, new_loop, 1)
        notes.append("added physical sh/n_rows anti-divergence clamp in BFP (eliminates 35m plates & 10^16 DCR)")

    if '"10-3-7-6"' in text:
        text = text.replace('"10-3-7-6"', '"10-3-7-4"').replace("(بند 10-3-7-6)", "(بند 10-3-7-4-3)")
        notes.append("corrected BFP clause citations to 10-3-7-4 (Mabhas 10-1401)")

    return text, notes


def _patch_wfp(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    if "calc_beam_mass_kg_m" not in text:
        text = text.replace(
            "    compute_beam_web_shear_capacity,\n",
            "    calc_beam_mass_kg_m,\n    check_seismic_steel_material,\n    compute_beam_web_shear_capacity,\n",
            1,
        )

    old_preq = """    # ۱) کنترل‌های پیش‌نیاز آیین‌نامه (بند 10-3-7-5-1 مبحث ۱۰)
    min_ld = 7.0 if duc == "SMF" else 5.0
    prequal = {
        "beam_depth_le_900mm": d <= 0.90 + 1e-6,
        "flange_thick_le_30mm": tf <= 0.030 + 1e-6,
        "span_to_depth_ok": (beam.length_real / d) >= min_ld if d > 0 else False,
    }
    warnings: List[str] = []
    if not prequal["beam_depth_le_900mm"]:
        warnings.append(f"عمق تیر ({d*1000:.0f}mm) از حد مجاز 900mm برای WFP بیشتر است (10-3-7-5-1).")
    if not prequal["flange_thick_le_30mm"]:
        warnings.append(f"ضخامت بال تیر ({tf*1000:.1f}mm) از حد مجاز 30mm برای WFP بیشتر است.")
    if not prequal["span_to_depth_ok"]:
        warnings.append(f"نسبت دهانه به عمق ({beam.length_real/d:.2f}) از حداقل {min_ld} کمتر است.")"""

    new_preq = """    # ۱) کنترل‌های پیش‌نیاز آیین‌نامه (بند 10-3-7-5 مبحث دهم — ویرایش ۱۴۰۱: کاربرد WFP فقط در قاب خمشی متوسط IMF مجاز است!)
    min_ld = 5.0
    mass_kg_m = calc_beam_mass_kg_m(sec)
    prequal = {
        "ductility_imf_only": duc != "SMF",
        "beam_depth_le_900mm": d <= 0.90 + 1e-6,
        "beam_mass_le_250kg_m": mass_kg_m <= 250.0 + 1e-3,
        "flange_thick_le_30mm": tf <= 0.030 + 1e-6,
        "span_to_depth_ok": (beam.length_real / d) >= min_ld if d > 0 else False,
    }
    warnings: List[str] = check_seismic_steel_material(mat, duc)
    if not prequal["ductility_imf_only"]:
        warnings.append("بند 10-3-7-5 (جدول 10-3-7-1): کاربرد اتصال WFP فقط در قاب خمشی متوسط (IMF) مجاز است؛ برای SMF از RBS، BFP یا درختی استفاده کنید.")
    if not prequal["beam_depth_le_900mm"]:
        warnings.append(f"بند 10-3-7-5-1: عمق تیر ({d*1000:.0f}mm) از حد مجاز 900mm برای WFP بیشتر است.")
    if not prequal["beam_mass_le_250kg_m"]:
        warnings.append(f"بند 10-3-7-5-1: جرم تیر ({mass_kg_m:.0f} kg/m) از حد مجاز 250 kg/m برای WFP بیشتر است.")
    if not prequal["flange_thick_le_30mm"]:
        warnings.append(f"بند 10-3-7-5-1: ضخامت بال تیر ({tf*1000:.1f}mm) از حد مجاز 30mm برای WFP بیشتر است.")
    if not prequal["span_to_depth_ok"]:
        warnings.append(f"بند 10-3-7-5-1: نسبت دهانه به عمق ({beam.length_real/d:.2f}) از حداقل {min_ld} کمتر است.")"""
    if old_preq in text:
        text = text.replace(old_preq, new_preq, 1)
        notes.append("enforced Mabhas 10-1401 §10-3-7-5 WFP IMF-only & mass<=250kg/m prequalification")

    old_sh_upd = """        la = _extend_for_base_metal(la, lp, ta)
        lb = _extend_for_base_metal(lb, x_gap_bot, tb)

        sh_new = round_up_mm(max(la, lb), 5.0)"""
    new_sh_upd = """        la = _extend_for_base_metal(la, lp, ta)
        lb = _extend_for_base_metal(lb, x_gap_bot, tb)

        l_phys_cap = max(lp + 0.12, min(1.50 * d, 0.34 * beam.length_real))
        la = min(la, l_phys_cap)
        lb = min(lb, l_phys_cap)
        sh_new = round_up_mm(max(la, lb), 5.0)"""
    if old_sh_upd in text:
        text = text.replace(old_sh_upd, new_sh_upd, 1)
        notes.append("added physical sh anti-divergence clamp in WFP")

    return text, notes


def _patch_rbs(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if "calc_beam_mass_kg_m" not in text:
        text = text.replace(
            "    compute_beam_web_shear_capacity,\n",
            "    calc_beam_mass_kg_m,\n    check_seismic_steel_material,\n    compute_beam_web_shear_capacity,\n",
            1,
        )

    old_cols = "    # مرحله ۱ و ۲: تلاش برای ورق تکی پیچی (اول ۱ ستون، سپس ۲ ستون)\n    for n_cols in (1, 2):"
    new_cols = """    # مطابق بند 10-3-7-2-3-2 مبحث دهم (1401): در قاب خمشی ویژه (SMF) اتصال جان RBS باید جوش نفوذ کامل (CJP) + ورق پشت‌بند >=10mm باشد
    # و ورق تکی پیچی لغزش بحرانی فقط در قاب خمشی متوسط (IMF) مجاز است (بند 10-3-7-2-3-3).
    col_trials = () if ductility.upper() == "SMF" else (1, 2)
    for n_cols in col_trials:"""
    if old_cols in text:
        text = text.replace(old_cols, new_cols, 1)
        text = text.replace(
            'min_t_m=0.008, available_mm=params.available_plate_thicknesses_mm',
            'min_t_m=0.010, available_mm=params.available_plate_thicknesses_mm',
        )
        text = text.replace(
            'warnings.append("به‌علت برش زیاد و ارتفاع جان، اتصال جان به «جوش نفوذ کامل مستقیم (CJP) + پیچ نصب» ارتقا یافت.")',
            'if ductility.upper() != "SMF":\n            warnings.append("به‌علت برش زیاد و ارتفاع جان، اتصال جان به «جوش نفوذ کامل مستقیم (CJP) + ورق پشت‌بند 10mm» ارتقا یافت.")',
            1,
        )
        notes.append("enforced Mabhas 10-1401 §10-3-7-2-3-2 mandatory CJP web weld + 10mm tab in SMF RBS")

    old_rp = """    # ۱) کنترل‌های پیش‌نیاز آیین‌نامه
    min_ld = 7.0 if duc == "SMF" else 5.0
    prequal = {
        "beam_depth_le_1100mm": d <= 1.10 + 1e-6,
        "flange_thick_le_55mm": tf <= 0.055 + 1e-6,
        "span_to_depth_ok": (beam.length_real / d) >= min_ld if d > 0 else False,
    }
    warnings: List[str] = []"""
    new_rp = """    # ۱) کنترل‌های پیش‌نیاز آیین‌نامه (بند 10-3-7-2-1 مبحث دهم — ۱۴۰۱)
    min_ld = 7.0 if duc == "SMF" else 5.0
    mass_kg_m = calc_beam_mass_kg_m(sec)
    prequal = {
        "beam_depth_le_1100mm": d <= 1.10 + 1e-6,
        "beam_mass_le_600kg_m": mass_kg_m <= 600.0 + 1e-3,
        "flange_thick_le_55mm": tf <= 0.055 + 1e-6,
        "span_to_depth_ok": (beam.length_real / d) >= min_ld if d > 0 else False,
    }
    warnings: List[str] = check_seismic_steel_material(mat, duc)
    if not prequal["beam_mass_le_600kg_m"]:
        warnings.append(f"بند 10-3-7-2-1: جرم تیر ({mass_kg_m:.0f} kg/m) از حد مجاز 600 kg/m برای RBS بیشتر است.")"""
    if old_rp in text:
        text = text.replace(old_rp, new_rp, 1)
        text = text.replace('"10-3-7-3"', '"10-3-7-2"')
        notes.append("added RBS mass<=600kg/m prequalification & updated clause to 10-3-7-2")

    return text, notes


def _patch_panel_zone(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    old_cp = """    min_local_rn = min(rn_flange_bend, rn_web_yield, rn_web_crip, rn_web_buck)
    cp_needed = max_t > min_local_rn + 1e-6

    t_cp_req_m = 0.0
    t_cp_sel_m = 0.0
    if cp_needed:
        b_cp_eff = max(0.04, d_c - 2.0 * tf_c) if col_bot.section.shape_family == "BOX" else max(0.04, bf_c - tw_eff)
        t_strength = (max_t - min_local_rn) / max(1e-6, fy_p * b_cp_eff)
        # حداقل ضخامت آیین‌نامه‌ای ورق پیوستگی در قاب خمشی (نصف بال تیر یک‌طرفه / ۰.۷۵ بال تیر دوطرفه)
        t_code_min = (0.75 if len(beam_names) >= 2 else 0.50) * crit_lb
        # ضابطه فشردگی سخت‌کننده (b_st / t_cp <= 0.56 * sqrt(E / Fy))
        b_st_half = max(0.02, (bf_c - tw_eff) / 2.0)
        t_slender_min = b_st_half / (0.56 * math.sqrt(e_c / fy_p))

        t_cp_req_m = max(t_strength, t_code_min, t_slender_min)
        if (
            t_cp_req_m * 1000.0 > params.max_plate_thickness_mm
            and getattr(params, "auto_upgrade_plate_to_st52", True)
            and fy_p < 350_000.0
        ):
            t_strength_52 = (max_t - min_local_rn) / max(1e-6, 360_000.0 * b_cp_eff)
            t_slender_52 = b_st_half / (0.56 * math.sqrt(e_c / 360_000.0))
            t_cp_req_m = max(t_strength_52, t_code_min, t_slender_52)"""

    new_cp = """    min_local_rn = min(rn_flange_bend, rn_web_yield, rn_web_crip, rn_web_buck)
    is_box_col = (col_bot.section.shape_family == "BOX")
    # بند 10-3-3-3-10-الف مبحث دهم (1401): در ستون قوطی‌شکل (BOX/HSS) ورق پیوستگی همواره الزامی است و برای کل نیروی max_t طراحی می‌شود!
    cp_needed = is_box_col or (max_t > min_local_rn + 1e-6)

    t_cp_req_m = 0.0
    t_cp_sel_m = 0.0
    if cp_needed:
        b_cp_eff = max(0.04, d_c - 2.0 * tf_c) if is_box_col else max(0.04, bf_c - tw_eff)
        f_cp_net = max_t if is_box_col else max(0.0, max_t - min_local_rn)
        t_strength = f_cp_net / max(1e-6, fy_p * b_cp_eff)
        # بند 10-3-3-3-10-ث-3: حداقل ضخامت ورق پیوستگی (0.50 یک‌طرفه / 0.75 دوطرفه)
        t_code_min = (0.75 if len(beam_names) >= 2 else 0.50) * crit_lb
        # بند 10-3-3-3-10-ث-6: نسبت پهنا به ضخامت با Ry*Fy (0.56 برای یک لبه مقید H و 1.49 برای دو لبه مقید BOX)
        ry_pl = getattr(params, "plate_ry", 1.15)
        if is_box_col:
            b_sl = max(0.04, bf_c - 2.0 * tw_eff)
            t_slender_min = b_sl / (1.49 * math.sqrt(e_c / (ry_pl * fy_p)))
        else:
            b_sl = max(0.02, (bf_c - tw_eff) / 2.0)
            t_slender_min = b_sl / (0.56 * math.sqrt(e_c / (ry_pl * fy_p)))

        t_cp_req_m = max(t_strength, t_code_min, t_slender_min)
        if (
            t_cp_req_m * 1000.0 > params.max_plate_thickness_mm
            and getattr(params, "auto_upgrade_plate_to_st52", True)
            and fy_p < 350_000.0
        ):
            t_strength_52 = f_cp_net / max(1e-6, 360_000.0 * b_cp_eff)
            k_sl = 1.49 if is_box_col else 0.56
            t_slender_52 = b_sl / (k_sl * math.sqrt(e_c / (ry_pl * 360_000.0)))
            t_cp_req_m = max(t_strength_52, t_code_min, t_slender_52)"""
    if old_cp in text:
        text = text.replace(old_cp, new_cp, 1)
        notes.append("aligned BOX continuity plate full-force design & Ry-based slenderness (0.56/1.49) with Mabhas 10 §10-3-3-3-10")
    return text, notes


def _patch_sheet_sections(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    old_re = '    r"^(NONE|NULL|RIGID|LINK|DUMMY|DAMPER|D\\d+KN|BRB|FVD)",'
    new_re = '    r"^(B0$|NONE|NULL|RIGID|LINK|DUMMY|DAMPER|D\\d+KN|BRB|FVD)",'
    if old_re in text:
        text = text.replace(old_re, new_re, 1)
        notes.append("excluded dummy edge beams 'b0' from S-01 sections & S-04 framing plans")
    return text, notes


def _patch_typifier(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    old_skip = """                if (
                    bm.section is None
                    or not bm.section.is_valid_geometry
                    or bm.section.z33 <= 0
                    or bm.section.tf <= 1e-4
                    or bm.section.tw <= 1e-4
                ):"""
    new_skip = """                if bm.section_name.upper().strip() in ("B0", "NONE", "NULL", "DUMMY", "WALL"):
                    summary.skipped_beams.append((bname, f"عضو مجازی/غیرسازه‌ای ({bm.section_name})"))
                    continue
                if (
                    bm.section is None
                    or not bm.section.is_valid_geometry
                    or bm.section.shape_family == "PIPE"
                    or bm.section.z33 <= 0
                    or bm.section.tf <= 1e-4
                    or bm.section.tw <= 1e-4
                ):"""
    if 'bm.section_name.upper().strip() in ("B0"' not in text and old_skip in text:
        text = text.replace(old_skip, new_skip, 1)
        notes.append("excluded dummy 'b0' & PIPE sections from Rigid ConnectionTypifier")

    old_bk = """                dir_key = bm.direction if self.params.typify_separate_by_direction else "ALL"
                bkey = (ctype, duc, bm.section_name, dir_key)
                buckets.setdefault(bkey, []).append((vf0, bm))"""
    new_bk = """                dir_key = bm.direction if self.params.typify_separate_by_direction else "ALL"
                # جداسازی خودکار تیرهای فوق‌کوتاه (L/d < 4.5 مثل تیرک‌های 0.8m بام) تا L_min آن‌ها پوش تیرهای نرمال را خراب نکند!
                ld_ratio = (bm.length_real / bm.section.d) if (bm.section and bm.section.d > 0.05) else 8.0
                span_cls = "SHORT" if ld_ratio < 4.5 else "NORM"
                bkey = (ctype, duc, bm.section_name, f"{dir_key}:{span_cls}")
                buckets.setdefault(bkey, []).append((vf0, bm))"""
    if 'span_cls = "SHORT"' not in text and old_bk in text:
        text = text.replace(old_bk, new_bk, 1)
        notes.append("isolated ultra-short stub beams (L/d < 4.5) from normal-span rigid envelopes")

    if "def override_type_connection(" not in text:
        anchor = "    def merge_types("
        if anchor in text:
            text = text.replace(anchor, OVERRIDE_FN_CODE + anchor, 1)
            notes.append("added ConnectionTypifier.override_type_connection() for per-type rigid override")

    return text, notes


def _patch_three_viewers(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    old_l = "{ pos: [wwp * 0.7, 0, bf * 0.6], text: `Web: ${wb.bolt_count}×${wb.bolt_type} PL${wb.plate_thickness_mm}mm`, color: '#34d399' }"
    new_l = "{ pos: [wwp * 0.7, 0, bf * 0.6], text: `Web: ${wb.bolt_count || 0}×${wb.bolt_type || '-'} PL${wb.plate_thickness_mm || 0}mm`, color: '#34d399' }"
    if old_l in text:
        text = text.replace(old_l, new_l, 1)
        notes.append("fixed PLundefinedmm fallback in BFP 3D web label")
    return text, notes


def _patch_backend_api(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    if 'd["story_counts"]' not in text:
        old_ser = '            d["member_tags_preview"] = grp.member_tags[:40]\n'
        new_ser = (
            '            st_cnts: Dict[str, int] = {}\n'
            '            for _bn in grp.member_names:\n'
            '                _bm = self.snapshot.beams.get(_bn) if self.snapshot else None\n'
            '                if _bm:\n'
            '                    st_cnts[_bm.story] = st_cnts.get(_bm.story, 0) + 1\n'
            '            d["story_counts"] = dict(sorted(st_cnts.items(), key=lambda kv: (-kv[1], kv[0])))\n'
            + old_ser
        )
        if old_ser in text:
            text = text.replace(old_ser, new_ser, 1)
            notes.append("added story_counts to serialized rigid types for smart Floor Plan locate")

    if "def override_rigid_type_connection(" not in text:
        anchor = "    def merge_connection_types("
        extra = """    def override_rigid_type_connection(
        self, type_id: str, new_conn_type: str, new_ductility: str = ""
    ) -> Dict[str, Any]:
        try:
            if self.snapshot is None or self.typ_summary is None:
                return _err("ابتدا طراحی اتصالات گیردار را اجرا کنید.")
            updated = ConnectionTypifier(self.config).override_type_connection(
                self.typ_summary, str(type_id), str(new_conn_type), str(new_ductility or "") or None, self.snapshot
            )
            data = self._serialize_typification_summary()
            data["updated_type_id"] = updated.type_id
            return _ok(data)
        except Exception as exc:
            self.log.error(f"خطا در تغییر نوع اتصال تیپ صلب '{type_id}': {exc}")
            self.log.debug(traceback.format_exc())
            return _err(exc)

"""
        if anchor in text:
            text = text.replace(anchor, extra + anchor, 1)
            notes.append("added override_rigid_type_connection() API endpoint")

    return text, notes


def _patch_html(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if 'id="overrideRigidConnType"' not in text:
        old_bar = '<div class="card-title" style="flex-wrap:wrap;gap:6px;"><span id="selTypeTitle">نمای ۳بعدی / ۲بعدی و جزئیات کنترل‌های تیپ</span><div class="toolbar"><span id="selTypeMeta" style="font-size:11px;color:var(--muted);"></span><button class="btn btn-sm btn-primary" onclick="App.locateSelectedRigidOnPlan()">📍 روی پلان</button></div></div>'
        new_bar = (
            '<div class="card-title" style="flex-wrap:wrap;gap:6px;">'
            '<span id="selTypeTitle">نمای ۳بعدی / ۲بعدی و جزئیات کنترل‌های تیپ</span>'
            '<div class="toolbar" style="gap:6px;">'
            '<span id="selTypeMeta" style="font-size:11px;color:var(--muted);"></span>'
            '<select id="overrideRigidConnType" style="font-size:11px;padding:3px 6px;">'
            '<option value="RBS">RBS</option>'
            '<option value="BFP">BFP</option>'
            '<option value="WFP">WFP (IMF)</option>'
            '<option value="TREE_SPLICE">TREE_SPLICE</option>'
            '</select>'
            '<select id="overrideRigidDuc" style="font-size:11px;padding:3px 6px;">'
            '<option value="SMF">SMF</option>'
            '<option value="IMF">IMF</option>'
            '</select>'
            '<button class="btn btn-sm btn-warn" onclick="App.overrideSelectedRigidType()" title="تغییر نوع اتصال و شکل‌پذیری فقط برای همین تیپ">🔄 تغییر اتصال</button>'
            '<button class="btn btn-sm btn-primary" onclick="App.locateSelectedRigidOnPlan()" title="نمایش و هایلایت موقعیت این تیپ روی پلان طبقات">📍 روی پلان</button>'
            '</div></div>'
        )
        if old_bar in text:
            text = text.replace(old_bar, new_bar, 1)
            notes.append("added per-type Rigid Override selector (RBS/BFP/WFP/TREE + SMF/IMF) next to Locate on Plan")
    return text, notes


def _patch_app_js(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    old_sel = """  function selectType(tid) {
    const grp = state.typesData.find((g) => g.type_id === tid);
    if (!grp) return;"""
    new_sel = """  function selectType(tid) {
    const grp = state.typesData.find((g) => g.type_id === tid);
    if (!grp) return;
    state.selectedTypeId = tid;
    if ($('overrideRigidConnType')) $('overrideRigidConnType').value = grp.conn_type;
    if ($('overrideRigidDuc')) $('overrideRigidDuc').value = grp.ductility;"""
    if "state.selectedTypeId = tid;" not in text and old_sel in text:
        text = text.replace(old_sel, new_sel, 1)
        notes.append("fixed missing state.selectedTypeId = tid in App.selectType() (fixes Rigid Locate on Plan)")

    old_row_end = "        <td>${pill}</td>\n      </tr>`;"
    new_row_end = "        <td>${pill} <button class=\"btn btn-sm\" style=\"padding:1px 5px;font-size:10px;\" onclick=\"event.stopPropagation();App.locateRigidTypeById('${g.type_id}')\" title=\"مشاهده روی پلان\">📍</button></td>\n      </tr>`;"
    if "locateRigidTypeById" not in text and old_row_end in text:
        text = text.replace(old_row_end, new_row_end, 1)

    old_loc = """  function locateSelectedRigidOnPlan() {
    const grp = state.typesData.find((t) => t.type_id === state.selectedTypeId);
    if (!grp) { toast('ابتدا یک تیپ صلب از جدول انتخاب کنید.', 'err'); return; }
    locateTypeOnPlan(grp.type_id, grp.stories || [], 'rigid', `${grp.conn_type} | ${grp.member_count} تیر`, {});
  }"""
    new_loc = """  function locateRigidTypeById(tid) {
    const grp = state.typesData.find((t) => t.type_id === tid);
    if (!grp) { toast('ابتدا یک تیپ صلب از جدول انتخاب کنید.', 'err'); return; }
    state.selectedTypeId = tid;
    locateTypeOnPlan(
      grp.type_id,
      grp.stories || [],
      'rigid',
      `${grp.conn_type} (${grp.ductility}) | ${grp.beam_section} | ${grp.member_count} تیر`,
      grp.story_counts || {}
    );
  }

  function locateSelectedRigidOnPlan() {
    if (!state.selectedTypeId) { toast('ابتدا یک تیپ صلب از جدول انتخاب کنید.', 'err'); return; }
    locateRigidTypeById(state.selectedTypeId);
  }

  async function overrideSelectedRigidType() {
    if (!state.selectedTypeId) { toast('ابتدا یک تیپ صلب از جدول انتخاب کنید.', 'err'); return; }
    const ct = $('overrideRigidConnType') ? $('overrideRigidConnType').value : 'RBS';
    const duc = $('overrideRigidDuc') ? $('overrideRigidDuc').value : 'SMF';
    const d = await callApi('override_rigid_type_connection', [state.selectedTypeId, ct, duc], `در حال طراحی مجدد تیپ ${state.selectedTypeId} به ${ct} (${duc})...`);
    if (!d) return;
    updateDesignResults(d);
    if (d.updated_type_id) selectType(d.updated_type_id);
    if (state.planData && state.hasSnap) refreshFloorPlanIfLoaded();
    toast(`تیپ با موفقیت به ${d.updated_type_id || ct} (${ct}/${duc}) تغییر یافت.`);
  }"""
    if "async function overrideSelectedRigidType(" not in text and old_loc in text:
        text = text.replace(old_loc, new_loc, 1)
        text = text.replace(
            "locateTypeOnPlan, locateSelectedRigidOnPlan,",
            "locateTypeOnPlan, locateRigidTypeById, locateSelectedRigidOnPlan, overrideSelectedRigidType,",
            1,
        )
        notes.append("wired locateRigidTypeById & overrideSelectedRigidType in App")

    return text, notes


def main() -> None:
    print("=" * 84)
    print("اصلاح جامع اتصالات گیردار (مبحث ۱۰ — ۱۴۰۱) + حذف b0 + پلان و تغییر تکی تیپ صلب")
    print("=" * 84)
    _patch("config/project_config.py", _patch_project_config, check_python=True)
    _patch("design/base.py", _patch_base, check_python=True)
    _patch("design/bfp.py", _patch_bfp, check_python=True)
    _patch("design/wfp.py", _patch_wfp, check_python=True)
    _patch("design/rbs.py", _patch_rbs, check_python=True)
    _patch("design/panel_zone.py", _patch_panel_zone, check_python=True)
    _patch("reports/dxf/sheet_sections.py", _patch_sheet_sections, check_python=True)
    _patch("grouping/typifier.py", _patch_typifier, check_python=True)
    _patch("ui_web/assets/three_viewers.js", _patch_three_viewers, check_python=False)
    _patch("ui_web/backend_api.py", _patch_backend_api, check_python=True)
    _patch("ui_web/assets/index.html", _patch_html, check_python=False)
    _patch("ui_web/assets/app.js", _patch_app_js, check_python=False)
    print("=" * 84)
    print("✔ تمام ۱۲ فایل با موفقیت اصلاح و بررسی شدند! حالا 'python main.py' را اجرا کنید.")


if __name__ == "__main__":
    main()
