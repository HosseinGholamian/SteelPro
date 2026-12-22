# -*- coding: utf-8 -*-
"""
tekla_link/runtime_loader.py
بارگذار پویا و مستقل از نسخه برای Tekla Structures Open API (سازگار با Tekla 2019 تا 2026+):
  - هیچ DLLای از تکلا داخل SteelConnPro کپی یا قفل نمی‌شود!
  - هنگام اجرا، مسیر دقیق پروسس در حال اجرای TeklaStructures.exe را از ویندوز می‌خواند
    (چه در درایو C باشد چه D/E و با هر نسخه و Service Pack).
  - تمام ساختارهای پوشه‌ای نسخه‌های مختلف تکلا را خودکار چک می‌کند:
      • bin/ (تکلا ۲۰۲۱ تا ۲۰۲۵)
      • bin/Net48Runtime/ (تکلا ۲۰۲۶ به بعد)
      • nt\bin/ (نسخه‌های قدیمی‌تر)
  - قبل از import clr صریحاً pythonnet.load("netfx") را صدا می‌زند تا روی سیستم‌های دارای
    .NET 8 و Python 3.13 هم کانال Remoting تکلا (مبتنی بر .NET Framework 4.8) بدون خطا وصل شود.
"""

from __future__ import annotations

import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional


REQUIRED_DLLS = (
    "Tekla.Structures.dll",
    "Tekla.Structures.Model.dll",
)
OPTIONAL_DLLS = (
    "Trimble.Remoting.dll",
    "Tekla.Structures.Datatype.dll",
    "Tekla.Structures.Catalogs.dll",
    "Tekla.Structures.Plugins.dll",
)


@dataclass
class TeklaRuntimeHandle:
    bin_dir: str
    tekla_version: str
    model_name: str
    model_path: str
    TSM: Any            # Tekla.Structures.Model namespace
    TSG: Any            # Tekla.Structures.Geometry3d namespace
    TSC: Any            # Tekla.Structures.Catalogs namespace (or None)
    TS_ROOT: Any        # Tekla.Structures namespace
    model: Any          # Live TSM.Model() instance


def _find_running_tekla_exe_paths() -> List[Path]:
    """یافتن مسیر دقیق فایل TeklaStructures.exe در حال اجرا روی ویندوز بدون نیاز به کتابخانه خارجی."""
    if os.name != "nt":
        return []
    found: List[Path] = []
    # روش ۱: PowerShell Get-Process (سریع، استاندارد در ویندوز ۱۰/۱۱)
    try:
        cmd = [
            "powershell", "-NoProfile", "-NonInteractive", "-Command",
            "Get-Process -Name TeklaStructures -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Path",
        ]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=5, creationflags=0x08000000)
        if r.returncode == 0:
            for ln in r.stdout.splitlines():
                p = Path(ln.strip())
                if p.exists() and p not in found:
                    found.append(p)
    except Exception:
        pass

    # روش ۲: پشتیبان WMIC (در صورت محدودیت PowerShell)
    if not found:
        try:
            r = subprocess.run(
                ["wmic", "process", "where", "name='TeklaStructures.exe'", "get", "ExecutablePath"],
                capture_output=True, text=True, timeout=5, creationflags=0x08000000,
            )
            if r.returncode == 0:
                for ln in r.stdout.splitlines():
                    s = ln.strip()
                    if s and s.lower().endswith(".exe"):
                        p = Path(s)
                        if p.exists() and p not in found:
                            found.append(p)
        except Exception:
            pass
    return found


def _has_tekla_dlls(d: Path) -> bool:
    try:
        return (d / "Tekla.Structures.Model.dll").exists() and (d / "Tekla.Structures.dll").exists()
    except OSError:
        return False


def _candidate_bin_dirs(custom_bin_dir: Optional[str] = None, scan_drives: bool = True) -> List[Path]:
    """تولید لیست اولویت‌بندی‌شده پوشه‌های حاوی DLLهای Tekla Open API (مقاوم در برابر درایو/فلش خراب WinError 1392)."""
    cands: List[Path] = []

    def _add(p: Path) -> None:
        try:
            if p.exists() and p.is_dir() and p not in cands:
                cands.append(p)
        except OSError:
            return

    # ۱) مسیر دستی یا متغیر محیطی (در صورت تنظیم کاربر)
    for raw in (custom_bin_dir, os.environ.get("TEKLA_BIN_DIR")):
        if raw:
            p = Path(raw)
            _add(p)
            _add(p / "Net48Runtime")
            _add(p / "bin")
            _add(p / "nt" / "bin")

    # ۲) بالاترین اولویت خودکار: پوشه دقیق TeklaStructures.exe که الان باز است!
    for exe_p in _find_running_tekla_exe_paths():
        parent = exe_p.parent
        _add(parent)
        _add(parent / "Net48Runtime")
        _add(parent / "bin")
        _add(parent.parent / "bin")
        _add(parent.parent / "bin" / "Net48Runtime")

    # اگر از مسیر دستی یا پروسس در حال اجرا پوشه معتبر پیدا شد، اصلاً نیازی به اسکن درایوها نیست!
    if not scan_drives or any(_has_tekla_dlls(d) for d in cands):
        return cands

    # ۳) جستجوی پشتیبان در پوشه‌های استاندارد نصب تکلا روی درایوهای C..H (با محافظ OSError برای فلش/درایو خراب)
    if os.name == "nt":
        for drv in ("C:", "D:", "E:", "F:", "G:", "H:"):
            try:
                base = Path(f"{drv}/Program Files/Tekla Structures")
                if not base.exists():
                    continue
                entries = sorted(base.iterdir(), reverse=True)
            except OSError:
                continue
            for ver_dir in entries:
                try:
                    if not ver_dir.is_dir():
                        continue
                    _add(ver_dir / "bin")
                    _add(ver_dir / "bin" / "Net48Runtime")
                    _add(ver_dir / "nt" / "bin")
                except OSError:
                    continue
    return cands


def discover_tekla_bin_dir(custom_bin_dir: Optional[str] = None) -> Optional[Path]:
    """یافتن پوشه معتبر دارای Tekla.Structures.Model.dll و Tekla.Structures.dll."""
    for d in _candidate_bin_dirs(custom_bin_dir, scan_drives=False):
        if _has_tekla_dlls(d):
            return d
    for d in _candidate_bin_dirs(custom_bin_dir, scan_drives=True):
        if _has_tekla_dlls(d):
            return d
    return None


def _extract_version_label(bin_dir: Path, ts_root_mod: Any = None) -> str:
    """استخراج نسخه تکلا از مسیر نصب یا از متادیتای TeklaStructuresInfo."""
    if ts_root_mod is not None:
        try:
            info_cls = getattr(ts_root_mod, "TeklaStructuresInfo", None)
            if info_cls is not None:
                v = info_cls.GetCurrentProgramVersion()
                if v:
                    return str(v)
        except Exception:
            pass
    for part in bin_dir.parts:
        if any(part.startswith(yr) for yr in ("2019", "2020", "2021", "2022", "2023", "2024", "2025", "2026", "2027")):
            return part
    return "Unknown"


def load_tekla_runtime(custom_bin_dir: Optional[str] = None) -> TeklaRuntimeHandle:
    """
    بارگذاری پویای Tekla Open API روی .NET Framework (netfx) و اتصال زنده به مدل باز Tekla Structures.
    در صورت عدم نصب pythonnet یا باز نبودن Tekla، خطای فارسی شفاف و راهنما برمی‌گرداند.
    """
    # ۱) یافتن پوشه DLLهای نسخه در حال اجرای Tekla
    bin_dir = discover_tekla_bin_dir(custom_bin_dir)
    if bin_dir is None:
        raise RuntimeError(
            "مسیر نصب Tekla Structures یافت نشد. لطفاً مطمئن شوید Tekla Structures باز است "
            "یا مسیر پوشه bin آن را در متغیر محیطی TEKLA_BIN_DIR تنظیم کنید."
        )

    # ۲) بارگذاری pythonnet با موتور netfx (.NET Framework 4.8 — الزامی برای Remoting تکلا!)
    try:
        import pythonnet
        try:
            pythonnet.load("netfx")
        except Exception:
            # اگر قبلاً لود شده باشد یا روی netfx باشد، ادامه می‌دهیم
            pass
        import clr
    except ImportError as exc:
        raise RuntimeError(
            "کتابخانه 'pythonnet' روی پایتون نصب نیست. در ترمینال اجرا کنید:\n"
            "pip install pythonnet"
        ) from exc

    # ۳) افزودن پوشه bin تکلا به sys.path و بارگذاری DLLهای دقیق همین نسخه
    bin_str = str(bin_dir.resolve())
    if bin_str not in sys.path:
        sys.path.insert(0, bin_str)

    # در برخی نسخه‌ها پوشه والد bin نیز DLLهای کمکی دارد
    parent_bin = str(bin_dir.parent.resolve())
    if parent_bin not in sys.path:
        sys.path.append(parent_bin)

    for dll_name in REQUIRED_DLLS:
        dll_p = bin_dir / dll_name
        if not dll_p.exists():
            raise RuntimeError(f"فایل ضروری Tekla Open API در مسیر {bin_str} یافت نشد: {dll_name}")
        clr.AddReference(str(dll_p))

    for dll_name in OPTIONAL_DLLS:
        dll_p = bin_dir / dll_name
        if dll_p.exists():
            try:
                clr.AddReference(str(dll_p))
            except Exception:
                pass

    import Tekla.Structures as TS_ROOT
    import Tekla.Structures.Geometry3d as TSG
    import Tekla.Structures.Model as TSM
    try:
        import Tekla.Structures.Catalogs as TSC
    except Exception:
        TSC = None

    # ۴) اتصال زنده به پنجره باز Tekla Structures
    model = TSM.Model()
    if not model.GetConnectionStatus():
        raise RuntimeError(
            f"DLLهای Tekla از مسیر ({bin_str}) بارگذاری شدند، اما اتصال به پنجره Tekla برقرار نشد.\n"
            "مطمئن شوید یک مدل داخل Tekla Structures باز است (نه صرفاً صفحه Start) و سطح دسترسی (Admin/User) "
            "پایتون و Tekla یکسان است."
        )

    info = model.GetInfo()
    m_name = str(getattr(info, "ModelName", "") or "UnnamedModel")
    m_path = str(getattr(info, "ModelPath", "") or "")
    ver = _extract_version_label(bin_dir, TS_ROOT)

    return TeklaRuntimeHandle(
        bin_dir=bin_str,
        tekla_version=ver,
        model_name=m_name,
        model_path=m_path,
        TSM=TSM,
        TSG=TSG,
        TSC=TSC,
        TS_ROOT=TS_ROOT,
        model=model,
    )
