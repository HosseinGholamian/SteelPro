# -*- coding: utf-8 -*-
"""
apply_simple_step1.py  (گام ۱ اتصالات مفصلی جوشی — زیرساخت داده، استخراج LRFD و کاتالوگ)
اعمال تمیز و تک‌خطی (newline='\n') روی:
  ۱. core/models.py     : افزودن compute_gravity_lrfd() به LoadMapping و فیلدهای vu_lrfd_i / vu_lrfd_j به BeamData
  ۲. core/extractors.py : استخراج دقیق برش دو انتهای I و J تیرها در کیس‌های ثقلی و محاسبه ترکیب ثقلی LRFD (1.4D و 1.2D+1.6L+0.5S)
  ۳. config/catalogs.py : افزودن نبشی‌های پرکاربرد بازار ایران (L120x10 و L150x12) به ANGLE_PROFILES
"""

from __future__ import annotations

import py_compile
from pathlib import Path
from typing import List, Tuple


def _read_lf(p: Path) -> str:
    return p.read_bytes().decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")


def _write_lf(p: Path, text: str) -> None:
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def _patch(rel_path: str, transform_fn, check_python: bool = True) -> None:
    p = Path(rel_path)
    if not p.exists():
        print(f"[SKIP] فایل یافت نشد: {rel_path}")
        return
    orig = _read_lf(p)
    upd, notes = transform_fn(orig)
    if upd == orig:
        print(f"[OK  ] {rel_path}: قبلاً اعمال شده است.")
        return
    bak = p.with_suffix(p.suffix + ".simp1.bak")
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


def _patch_models(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if "vu_lrfd_i:" not in text:
        old_b = "    vu_max_gravity: float = 0.0         # برش بیشینه ثقلی جهت کنترل‌های تکمیلی\n"
        new_b = (
            old_b
            + "    vu_lrfd_i: float = 0.0              # برش ثقلی LRFD انتهای I (max(1.4D, 1.2D+1.6L+0.5S)) بر حسب kN\n"
            + "    vu_lrfd_j: float = 0.0              # برش ثقلی LRFD انتهای J (max(1.4D, 1.2D+1.6L+0.5S)) بر حسب kN\n"
        )
        if old_b in text:
            text = text.replace(old_b, new_b, 1)
            notes.append("added vu_lrfd_i & vu_lrfd_j to BeamData")

    if "def compute_gravity_lrfd(" not in text:
        anchor = "        return total\n\n\n@dataclass\nclass StructuralModelSnapshot:"
        method = (
            "        return total\n\n"
            "    def compute_gravity_lrfd(self, values_by_case: Dict[str, float]) -> float:\n"
            '        """ترکیب ثقلی کامل LRFD مبحث ۶ برای طراحی اتصالات ساده: max(1.4D, 1.2D + 1.6L + 0.5S)."""\n'
            "        d_sum = sum(abs(values_by_case.get(c, 0.0)) for c in self.dead_cases)\n"
            "        l_sum = sum(abs(values_by_case.get(c, 0.0)) for c in (self.live_full_cases + self.live_reduced_cases))\n"
            "        s_sum = sum(abs(values_by_case.get(c, 0.0)) for c in self.snow_cases)\n"
            "        c1 = 1.4 * d_sum\n"
            "        c2 = 1.2 * d_sum + 1.6 * l_sum + 0.5 * s_sum\n"
            "        c3 = 1.2 * d_sum + 1.0 * l_sum + 1.6 * s_sum\n"
            "        return max(c1, c2, c3)\n\n\n"
            "@dataclass\nclass StructuralModelSnapshot:"
        )
        if anchor in text:
            text = text.replace(anchor, method, 1)
            notes.append("added LoadMapping.compute_gravity_lrfd()")
    return text, notes


def _patch_extractors(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if "vu_i_by_beam_case" not in text:
        old_blk = (
            "            vu_by_beam_case: Dict[str, Dict[str, float]] = {b: {} for b in snap.beams}\n"
            "            for case_name in grav_cases:\n"
            "                if not self.client.select_output_case_or_combo(case_name, is_combo=False):\n"
            '                    self.diag.warn("Extractor.Beams", case_name, f"کیس بار \'{case_name}\' در نتایج ETABS یافت نشد.")\n'
            "                    continue\n"
            "                for bname, bm in snap.beams.items():\n"
            "                    sf = self.client.get_frame_forces(bname, case_name, is_combo=False)\n"
            "                    if sf is None:\n"
            "                        continue\n"
            "                    q_eq, vu_c = self.compute_equivalent_q_from_forces(sf, bm.length_real, sh=0.0)\n"
            "                    bm.gravity_q_by_case[case_name] = q_eq\n"
            "                    vu_by_beam_case[bname][case_name] = vu_c\n\n"
            "            for bname, bm in snap.beams.items():\n"
            "                bm.qu_seismic = round(snap.load_mapping.compute_seismic_gravity(bm.gravity_q_by_case), 4)\n"
            "                bm.vu_max_gravity = round(snap.load_mapping.compute_seismic_gravity(vu_by_beam_case[bname]), 4)"
        )
        new_blk = (
            "            vu_by_beam_case: Dict[str, Dict[str, float]] = {b: {} for b in snap.beams}\n"
            "            vu_i_by_beam_case: Dict[str, Dict[str, float]] = {b: {} for b in snap.beams}\n"
            "            vu_j_by_beam_case: Dict[str, Dict[str, float]] = {b: {} for b in snap.beams}\n"
            "            for case_name in grav_cases:\n"
            "                if not self.client.select_output_case_or_combo(case_name, is_combo=False):\n"
            '                    self.diag.warn("Extractor.Beams", case_name, f"کیس بار \'{case_name}\' در نتایج ETABS یافت نشد.")\n'
            "                    continue\n"
            "                for bname, bm in snap.beams.items():\n"
            "                    sf = self.client.get_frame_forces(bname, case_name, is_combo=False)\n"
            "                    if sf is None:\n"
            "                        continue\n"
            "                    q_eq, vu_c = self.compute_equivalent_q_from_forces(sf, bm.length_real, sh=0.0)\n"
            "                    bm.gravity_q_by_case[case_name] = q_eq\n"
            "                    vu_by_beam_case[bname][case_name] = vu_c\n"
            "                    if sf.v2:\n"
            "                        vu_i_by_beam_case[bname][case_name] = abs(sf.v2[0])\n"
            "                        vu_j_by_beam_case[bname][case_name] = abs(sf.v2[-1])\n\n"
            "            for bname, bm in snap.beams.items():\n"
            "                bm.qu_seismic = round(snap.load_mapping.compute_seismic_gravity(bm.gravity_q_by_case), 4)\n"
            "                bm.vu_max_gravity = round(snap.load_mapping.compute_seismic_gravity(vu_by_beam_case[bname]), 4)\n"
            "                bm.vu_lrfd_i = round(snap.load_mapping.compute_gravity_lrfd(vu_i_by_beam_case[bname]), 2)\n"
            "                bm.vu_lrfd_j = round(snap.load_mapping.compute_gravity_lrfd(vu_j_by_beam_case[bname]), 2)"
        )
        if old_blk in text:
            text = text.replace(old_blk, new_blk, 1)
            notes.append("extracted per-end LRFD gravity shears vu_lrfd_i & vu_lrfd_j")
    return text, notes


def _patch_catalogs(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if '"L120x10"' not in text:
        old_l = '    {"name": "L120x12", "leg_mm": 120, "t_mm": 12, "r1_mm": 13.0},\n'
        new_l = (
            '    {"name": "L120x10", "leg_mm": 120, "t_mm": 10, "r1_mm": 13.0},\n'
            + old_l
            + '    {"name": "L150x12", "leg_mm": 150, "t_mm": 12, "r1_mm": 16.0},\n'
        )
        if old_l in text:
            text = text.replace(old_l, new_l, 1)
            notes.append("added L120x10 & L150x12 to ANGLE_PROFILES")
    return text, notes


def main() -> None:
    print("=" * 78)
    print("گام ۱ اتصالات مفصلی جوشی: بروزرسانی زیرساخت داده، استخراج LRFD و کاتالوگ")
    print("=" * 78)
    _patch("core/models.py", _patch_models, check_python=True)
    _patch("core/extractors.py", _patch_extractors, check_python=True)
    _patch("config/catalogs.py", _patch_catalogs, check_python=True)
    print("=" * 78)
    print("✔ گام ۱ آماده است! مطمئن شوید فایل‌های زیر را کپی کرده‌اید:")
    print("  1) design/simple_welded.py")
    print("  2) grouping/simple_typifier.py")


if __name__ == "__main__":
    main()
