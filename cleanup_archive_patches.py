# -*- coding: utf-8 -*-
"""
cleanup_archive_patches.py
تمیزکاری خودکار و ایمن پروژه SteelConnPro:
  • انتقال تمام فایل‌های پچ (apply_*.py) در ریشه پروژه به پوشه _archive_patches/patches/
  • انتقال تمام فایل‌های پشتیبان و موقت (*.bak, *.old, *.backup, *.tmp) از کل پروژه به _archive_patches/backups/
    (با حفظ ساختار نسبی پوشه‌ها تا در صورت نیاز به بازگردانی، مسیر اصلی هر فایل مشخص باشد)
  • اطمینان از ثبت بودن _archive_patches/ در .gitignore تا در گیت شلوغی ایجاد نکند
  • اجرای پیش‌نمایش امن قبل از انتقال: python cleanup_archive_patches.py --dry-run
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path
from typing import List, Tuple

ARCHIVE_ROOT = Path("_archive_patches")
SKIP_DIRS = {".git", "__pycache__", "_archive_patches", "venv", ".venv", "node_modules", "dist", "build"}
BAK_SUFFIXES = (".bak", ".old", ".backup", ".tmp")


def _unique_dest(dest: Path) -> Path:
    if not dest.exists():
        return dest
    stem, suf = dest.stem, dest.suffix
    i = 2
    while True:
        cand = dest.with_name(f"{stem}_{i}{suf}")
        if not cand.exists():
            return cand
        i += 1


def collect_targets(repo_root: Path) -> Tuple[List[Path], List[Path]]:
    patches: List[Path] = []
    backups: List[Path] = []

    # ۱) فایل‌های apply_*.py در ریشه پروژه
    for p in sorted(repo_root.iterdir()):
        if p.is_file() and p.name.startswith("apply_") and p.suffix.lower() == ".py":
            patches.append(p)

    # ۲) تمام فایل‌های .bak / .old / .backup / .tmp در کل زیرپوشه‌ها (به جز پوشه‌های سیستمی و آرشیو)
    for p in sorted(repo_root.rglob("*")):
        if not p.is_file():
            continue
        rel_parts = p.relative_to(repo_root).parts
        if any(part in SKIP_DIRS for part in rel_parts):
            continue
        low = p.name.lower()
        if any(low.endswith(ext) for ext in BAK_SUFFIXES) or ".bak." in low or ".bak_" in low:
            if p not in patches:
                backups.append(p)

    return patches, backups


def ensure_gitignore(repo_root: Path, dry_run: bool) -> bool:
    gi = repo_root / ".gitignore"
    line = "_archive_patches/"
    if gi.exists():
        txt = gi.read_text(encoding="utf-8-sig")
        if line in [l.strip() for l in txt.splitlines()]:
            return False
        if not dry_run:
            gi.write_text(txt.rstrip() + "\n" + line + "\n", encoding="utf-8", newline="\n")
        return True
    else:
        if not dry_run:
            gi.write_text(line + "\n", encoding="utf-8", newline="\n")
        return True


def main(argv: List[str]) -> int:
    dry_run = "--dry-run" in argv or "-n" in argv
    repo_root = Path(".").resolve()
    patches, backups = collect_targets(repo_root)

    print("=" * 90)
    print(f"تمیزکاری پروژه SteelConnPro {'(حالت پیش‌نمایش --dry-run)' if dry_run else '(اجرای انتقال به _archive_patches/)'}")
    print("=" * 90)
    print(f"• فایل‌های پچ (apply_*.py) یافت‌شده در ریشه: {len(patches)}")
    print(f"• فایل‌های بکاپ/موقت (*.bak / *.old / *.tmp) یافت‌شده: {len(backups)}")

    total_bytes = sum(p.stat().st_size for p in patches + backups)
    moved_p = 0
    moved_b = 0

    patch_dir = repo_root / ARCHIVE_ROOT / "patches"
    bak_dir = repo_root / ARCHIVE_ROOT / "backups"

    if not dry_run and (patches or backups):
        patch_dir.mkdir(parents=True, exist_ok=True)
        bak_dir.mkdir(parents=True, exist_ok=True)

    for p in patches:
        dst = _unique_dest(patch_dir / p.name)
        if dry_run:
            print(f"  [PATCH] {p.name} -> {dst.relative_to(repo_root)}")
        else:
            shutil.move(str(p), str(dst))
            moved_p += 1

    for b in backups:
        rel = b.relative_to(repo_root)
        dst = _unique_dest(bak_dir / rel)
        if dry_run:
            print(f"  [BAK  ] {rel} -> {dst.relative_to(repo_root)}")
        else:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(b), str(dst))
            moved_b += 1

    gi_added = ensure_gitignore(repo_root, dry_run=dry_run)

    print("-" * 90)
    if dry_run:
        print(f"پیش‌نمایش: {len(patches)} پچ و {len(backups)} فایل بکاپ ({total_bytes / (1024*1024):.2f} MB) آماده انتقال هستند.")
        print("برای انتقال واقعی اجرا کنید: python cleanup_archive_patches.py")
    else:
        print(f"✔ انجام شد: {moved_p} فایل apply_*.py و {moved_b} فایل بکاپ ({total_bytes / (1024*1024):.2f} MB) به _archive_patches/ منتقل شدند.")
        if gi_added:
            print("✔ مسیر _archive_patches/ به .gitignore اضافه شد.")
    print("=" * 90)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
