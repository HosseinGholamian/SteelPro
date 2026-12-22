# -*- coding: utf-8 -*-
"""apply_fix_tekla_drive_scan.py — Guard Tekla runtime discovery against WinError 1392 / corrupted USB drives and short-circuit on running Tekla process."""
from __future__ import annotations
import py_compile
from pathlib import Path
from typing import List, Tuple

RL_REPS = [('runtime_loader.py safe _add + lazy running-first discovery + OSError guard on all drives', 'def _candidate_bin_dirs(custom_bin_dir: Optional[str] = None) -> List[Path]:\n    """تولید لیست اولویت\u200cبندی\u200cشده پوشه\u200cهای حاوی DLLهای Tekla Open API."""\n    cands: List[Path] = []\n\n    def _add(p: Path) -> None:\n        if p.exists() and p.is_dir() and p not in cands:\n            cands.append(p)\n\n    # ۱) مسیر دستی یا متغیر محیطی (در صورت تنظیم کاربر)\n    for raw in (custom_bin_dir, os.environ.get("TEKLA_BIN_DIR")):\n        if raw:\n            p = Path(raw)\n            _add(p)\n            _add(p / "Net48Runtime")\n            _add(p / "bin")\n            _add(p / "nt" / "bin")\n\n    # ۲) بالاترین اولویت خودکار: پوشه دقیق TeklaStructures.exe که الان باز است!\n    for exe_p in _find_running_tekla_exe_paths():\n        parent = exe_p.parent\n        _add(parent)\n        _add(parent / "Net48Runtime")\n        _add(parent / "bin")\n        _add(parent.parent / "bin")\n        _add(parent.parent / "bin" / "Net48Runtime")\n\n    # ۳) جستجوی پشتیبان در پوشه\u200cهای استاندارد نصب تکلا روی درایوهای C, D, E\n    if os.name == "nt":\n        for drv in ("C:", "D:", "E:"):\n            base = Path(f"{drv}/Program Files/Tekla Structures")\n            if base.exists():\n                # مرتب\u200cسازی از جدیدترین نسخه به قدیمی\u200cترین\n                for ver_dir in sorted(base.iterdir(), reverse=True):\n                    if not ver_dir.is_dir():\n                        continue\n                    _add(ver_dir / "bin")\n                    _add(ver_dir / "bin" / "Net48Runtime")\n                    _add(ver_dir / "nt" / "bin")\n    return cands\n\n\ndef discover_tekla_bin_dir(custom_bin_dir: Optional[str] = None) -> Optional[Path]:\n    """یافتن پوشه معتبر دارای Tekla.Structures.Model.dll و Tekla.Structures.dll."""\n    for d in _candidate_bin_dirs(custom_bin_dir):\n        if (d / "Tekla.Structures.Model.dll").exists() and (d / "Tekla.Structures.dll").exists():\n            return d\n    return None', 'def _has_tekla_dlls(d: Path) -> bool:\n    try:\n        return (d / "Tekla.Structures.Model.dll").exists() and (d / "Tekla.Structures.dll").exists()\n    except OSError:\n        return False\n\n\ndef _candidate_bin_dirs(custom_bin_dir: Optional[str] = None, scan_drives: bool = True) -> List[Path]:\n    """تولید لیست اولویت\u200cبندی\u200cشده پوشه\u200cهای حاوی DLLهای Tekla Open API (مقاوم در برابر درایو/فلش خراب WinError 1392)."""\n    cands: List[Path] = []\n\n    def _add(p: Path) -> None:\n        try:\n            if p.exists() and p.is_dir() and p not in cands:\n                cands.append(p)\n        except OSError:\n            return\n\n    # ۱) مسیر دستی یا متغیر محیطی (در صورت تنظیم کاربر)\n    for raw in (custom_bin_dir, os.environ.get("TEKLA_BIN_DIR")):\n        if raw:\n            p = Path(raw)\n            _add(p)\n            _add(p / "Net48Runtime")\n            _add(p / "bin")\n            _add(p / "nt" / "bin")\n\n    # ۲) بالاترین اولویت خودکار: پوشه دقیق TeklaStructures.exe که الان باز است!\n    for exe_p in _find_running_tekla_exe_paths():\n        parent = exe_p.parent\n        _add(parent)\n        _add(parent / "Net48Runtime")\n        _add(parent / "bin")\n        _add(parent.parent / "bin")\n        _add(parent.parent / "bin" / "Net48Runtime")\n\n    # اگر از مسیر دستی یا پروسس در حال اجرا پوشه معتبر پیدا شد، اصلاً نیازی به اسکن درایوها نیست!\n    if not scan_drives or any(_has_tekla_dlls(d) for d in cands):\n        return cands\n\n    # ۳) جستجوی پشتیبان در پوشه\u200cهای استاندارد نصب تکلا روی درایوهای C..H (با محافظ OSError برای فلش/درایو خراب)\n    if os.name == "nt":\n        for drv in ("C:", "D:", "E:", "F:", "G:", "H:"):\n            try:\n                base = Path(f"{drv}/Program Files/Tekla Structures")\n                if not base.exists():\n                    continue\n                entries = sorted(base.iterdir(), reverse=True)\n            except OSError:\n                continue\n            for ver_dir in entries:\n                try:\n                    if not ver_dir.is_dir():\n                        continue\n                    _add(ver_dir / "bin")\n                    _add(ver_dir / "bin" / "Net48Runtime")\n                    _add(ver_dir / "nt" / "bin")\n                except OSError:\n                    continue\n    return cands\n\n\ndef discover_tekla_bin_dir(custom_bin_dir: Optional[str] = None) -> Optional[Path]:\n    """یافتن پوشه معتبر دارای Tekla.Structures.Model.dll و Tekla.Structures.dll."""\n    for d in _candidate_bin_dirs(custom_bin_dir, scan_drives=False):\n        if _has_tekla_dlls(d):\n            return d\n    for d in _candidate_bin_dirs(custom_bin_dir, scan_drives=True):\n        if _has_tekla_dlls(d):\n            return d\n    return None')]

def _apply_reps(rel_path: str, reps: List[Tuple[str, str, str]]) -> None:
    p = Path(rel_path)
    if not p.exists():
        raise FileNotFoundError(f"فایل یافت نشد: {rel_path}")
    orig = p.read_bytes().decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
    cur = orig
    applied = 0
    for label, old, new in reps:
        if new in cur:
            continue
        elif old in cur:
            cur = cur.replace(old, new, 1)
            applied += 1
        else:
            raise RuntimeError(f"الگوی جایگزینی یافت نشد ({rel_path} :: {label})")
    if cur == orig:
        print(f"[OK  ] {rel_path}: قبلاً به‌روز است.")
        return
    p.write_text(cur, encoding="utf-8", newline="\n")
    try:
        py_compile.compile(str(p), doraise=True)
    except Exception as exc:
        p.write_text(orig, encoding="utf-8", newline="\n")
        raise RuntimeError(f"خطای سینتکس در {rel_path} (بازگردانی شد): {exc}") from exc
    print(f"[DONE] {rel_path}: {applied} تغییر اعمال و کامپایل شد.")


def main() -> None:
    print("=" * 90)
    print("رفع دائمی خطای WinError 1392 در tekla_link/runtime_loader.py (اسکن امن درایوها + اولویت پروسس باز)")
    print("=" * 90)
    _apply_reps("tekla_link/runtime_loader.py", RL_REPS)
    print("✔ تمام! از این به بعد خرابی یا جدا شدن فلش/درایو دیگر روی اتصال Tekla اثر نمی‌گذارد.")


if __name__ == "__main__":
    main()
