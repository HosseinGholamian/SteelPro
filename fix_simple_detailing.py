# -*- coding: utf-8 -*-
"""
fix_simple_detailing.py
رفع باگ برش تخمینی ظرفیت تیر (unpack اشتباه compute_beam_web_shear_capacity که Ru را به 25kN محدود می‌کرد)
+ اعمال ضوابط اجرایی تناسب نبشی با ارتفاع تیر (AISC Part 10 و عرف کارگاهی ایران)
+ اولویت‌دهی صحیح تیر اصلی عمیق‌تر به‌عنوان تکیه‌گاه در تشخیص توپولوژی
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


def _patch(rel_path: str, transform_fn) -> None:
    p = Path(rel_path)
    if not p.exists():
        print(f"[SKIP] فایل یافت نشد: {rel_path}")
        return
    orig = _read_lf(p)
    upd, notes = transform_fn(orig)
    if upd == orig:
        print(f"[OK  ] {rel_path}: قبلاً اعمال شده است.")
        return
    bak = p.with_suffix(p.suffix + ".detfix.bak")
    if not bak.exists():
        bak.write_bytes(p.read_bytes())
    _write_lf(p, upd)
    try:
        py_compile.compile(str(p), doraise=True)
    except Exception as exc:
        _write_lf(p, orig)
        raise RuntimeError(f"خطای سینتکس در {rel_path} (بازگردانی شد): {exc}") from exc
    print(f"[DONE] {rel_path}: {', '.join(notes)}")


def _patch_typifier(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    # ۱) اصلاح قطعی unpack تابع compute_beam_web_shear_capacity که (Vn_kN, Cv1, Aw_m2) برمی‌گرداند!
    old_cap = "    _, _, phi_vn = compute_beam_web_shear_capacity(sec, mat) if (mat and sec.d > 0) else (1.0, 0.0, 0.9 * 0.6 * fy_kpa * sec.d * sec.tw)\n"
    new_cap = (
        "    if mat and sec.d > 0:\n"
        "        vn_kn, _, _ = compute_beam_web_shear_capacity(sec, mat)\n"
        "        phi_vn = 0.9 * vn_kn\n"
        "    else:\n"
        "        phi_vn = 0.9 * 0.6 * fy_kpa * sec.d * sec.tw\n"
    )
    if old_cap in text:
        text = text.replace(old_cap, new_cap, 1)
        notes.append("fixed compute_beam_web_shear_capacity tuple unpack (real shear capacity instead of 25kN clamp!)")

    # ۲) اولویت‌دهی قوی‌تر به تیر اصلی عمیق‌تر در تشخیص تکیه‌گاه تیر-به-تیر
    old_rank = "                        rank = dist - 0.05 * d_sb - (0.04 if sb.pin_status == \"Fixed\" else 0.0)\n"
    new_rank = (
        "                        smaller_pen = 0.50 if d_sb < (sec.d - 0.03) else 0.0\n"
        "                        rank = dist + smaller_pen - 0.25 * d_sb - (0.06 if sb.pin_status == \"Fixed\" else 0.0)\n"
    )
    if old_rank in text:
        text = text.replace(old_rank, new_rank, 1)
        notes.append("prioritized deeper primary girder as BEAM_WEB support")

    return text, notes


def _patch_simple_welded(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    # ۳) افزودن تابع تناسب حداقل نبشی با ارتفاع و ضخامت جان تیر (AISC Part 10 / عرف کارگاهی)
    if "def _min_angle_for_beam(" not in text:
        anchor = "def _get_allowed_angles(cfg: SimpleWeldedConfig, min_leg_mm: float = 50.0) -> List[Dict[str, Any]]:"
        helper = (
            "def _min_angle_for_beam(dem: SimpleConnectionDemand) -> Tuple[float, float]:\n"
            '    """حداقل ساق و ضخامت اجرایی نبشی جان متناسب با عمق تیر و ضخامت جان (ضابطه کارگاهی و AISC Part 10)."""\n'
            "    d = dem.d_mm\n"
            "    tw = dem.tw_mm\n"
            "    if d >= 550.0:\n"
            "        return 100.0, max(10.0, min(12.0, tw))\n"
            "    if d >= 380.0:\n"
            "        return 90.0, max(8.0, min(10.0, tw))\n"
            "    if d >= 260.0:\n"
            "        return 80.0, max(8.0, min(10.0, tw))\n"
            "    return 60.0, 6.0\n\n\n"
            + anchor
        )
        if anchor in text:
            text = text.replace(anchor, helper, 1)
            notes.append("added _min_angle_for_beam() detailing rule")

    # ۴) اعمال حداقل ساق/ضخامت نبشی و حداقل طول 0.55*l_max برای تیرهای عمیق در design_double_angle_web
    old_2l_cands = (
        "    cands = _get_allowed_angles(cfg, min_leg_mm=60.0)\n"
        "    if angle_override:\n"
        '        ov = angle_override.upper().replace(" ", "")\n'
        '        cands = [p for p in SIMPLE_ANGLE_CATALOG if p["name"].upper().replace(" ", "") == ov] or cands\n'
    )
    new_2l_cands = (
        "    min_leg_b, min_t_b = _min_angle_for_beam(dem)\n"
        "    cands_all = _get_allowed_angles(cfg, min_leg_mm=min_leg_b)\n"
        '    cands = [p for p in cands_all if p["t_mm"] >= min_t_b - 1e-6] or cands_all\n'
        "    if angle_override:\n"
        '        ov = angle_override.upper().replace(" ", "")\n'
        '        cands = [p for p in SIMPLE_ANGLE_CATALOG if p["name"].upper().replace(" ", "") == ov] or cands\n'
    )
    if old_2l_cands in text:
        text = text.replace(old_2l_cands, new_2l_cands, 1)
        notes.append("enforced proportional angle leg & thickness in design_double_angle_web")

    old_lstart = "            l_start = max(100.0, math.ceil((0.50 * l_max) / 10.0) * 10.0)\n"
    new_lstart = (
        "            min_ratio = 0.60 if dem.d_mm >= 450.0 else 0.55\n"
        "            l_start = max(100.0, math.ceil((min_ratio * l_max) / 10.0) * 10.0)\n"
    )
    if old_lstart in text:
        text = text.replace(old_lstart, new_lstart, 1)
        notes.append("enforced AISC Part 10 minimum framing length (>= 0.55–0.60 * clear web)")

    # ۵) در سپری مورب هم برای تیرهای عمیق (d >= 500mm) حداقل ورق 8–10mm انتخاب شود
    old_sk = "        for ts in [t for t in (cfg.available_plates_mm or STANDARD_PLATES_MM) if 6.0 <= t <= 20.0]:\n"
    new_sk = (
        "        min_ts_sk = 10.0 if dem.d_mm >= 550.0 else (8.0 if dem.d_mm >= 360.0 else 6.0)\n"
        "        for ts in [t for t in (cfg.available_plates_mm or STANDARD_PLATES_MM) if min_ts_sk <= t <= 25.0]:\n"
    )
    if old_sk in text:
        text = text.replace(old_sk, new_sk, 1)
        notes.append("enforced proportional plate thickness for deep skewed tees")

    return text, notes


def main() -> None:
    print("=" * 78)
    print("اصلاح محاسبه ظرفیت برشی واقعی تیر + ضوابط اجرایی تناسب نبشی و طول اتصال")
    print("=" * 78)
    _patch("grouping/simple_typifier.py", _patch_typifier)
    _patch("design/simple_welded.py", _patch_simple_welded)
    print("=" * 78)
    print("✔ اصلاحات اعمال شد! مجدد 'python main.py' را اجرا و در منوی ۳ طراحی مفصلی را بزنید.")


if __name__ == "__main__":
    main()
