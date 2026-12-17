# -*- coding: utf-8 -*-
"""
core/logger.py
سیستم متمرکز لاگ‌گیری، ردیابی خطاها و گزارش عیب‌یابی (Diagnostics)
"""

from __future__ import annotations

import logging
import os
import traceback
from contextlib import contextmanager
from dataclasses import dataclass, field, asdict
from datetime import datetime
from functools import wraps
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional


class EtabsAPIError(RuntimeError):
    """خطای استاندارد برای فراخوانی‌های ناموفق OAPI در ETABS."""

    def __init__(self, message: str, ret_code: Optional[int] = None, context: str = ""):
        self.ret_code = ret_code
        self.context = context
        full_msg = message
        if context:
            full_msg = f"[{context}] {full_msg}"
        if ret_code is not None:
            full_msg = f"{full_msg} (ETABS ret={ret_code})"
        super().__init__(full_msg)


@dataclass
class DiagnosticIssue:
    """ثبت یک هشدار یا خطای غیرمخرب برای نمایش در جدول دیباگ."""
    level: str            # "WARNING" | "ERROR" | "INFO"
    module: str           # نام بخش (مثلاً "Extractor.Sections")
    target: str           # نام عضو یا مقطع (مثلاً "B12" یا "CRS_400")
    message: str          # توضیح دقیق مشکل
    hint: str = ""        # پیشنهاد رفع خطا برای کاربر
    timestamp: str = field(default_factory=lambda: datetime.now().strftime("%H:%M:%S"))

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class DiagnosticCollector:
    """جمع‌آوری تمام هشدارها و خطاهای یک اجرای کامل بدون متوقف کردن کل پروژه."""

    def __init__(self) -> None:
        self.issues: List[DiagnosticIssue] = []

    def clear(self) -> None:
        self.issues.clear()

    def add(self, level: str, module: str, target: str, message: str, hint: str = "") -> None:
        issue = DiagnosticIssue(
            level=level.upper(),
            module=module,
            target=str(target),
            message=message,
            hint=hint,
        )
        self.issues.append(issue)
        logger = get_logger(module)
        log_line = f"[{target}] {message}" + (f" | راهنما: {hint}" if hint else "")
        if issue.level == "ERROR":
            logger.error(log_line)
        elif issue.level == "WARNING":
            logger.warning(log_line)
        else:
            logger.info(log_line)

    def warn(self, module: str, target: str, message: str, hint: str = "") -> None:
        self.add("WARNING", module, target, message, hint)

    def error(self, module: str, target: str, message: str, hint: str = "") -> None:
        self.add("ERROR", module, target, message, hint)

    @property
    def warning_count(self) -> int:
        return sum(1 for i in self.issues if i.level == "WARNING")

    @property
    def error_count(self) -> int:
        return sum(1 for i in self.issues if i.level == "ERROR")

    def summary_text(self) -> str:
        lines = [
            f"گزارش عیب‌یابی: {self.error_count} خطا | {self.warning_count} هشدار"
        ]
        for idx, iss in enumerate(self.issues, 1):
            tag = "[ERR]" if iss.level == "ERROR" else ("[WARN]" if iss.level == "WARNING" else "[INFO]")
            line = f"  {idx:02d}. {tag} ({iss.module}) [{iss.target}]: {iss.message}"
            if iss.hint:
                line += f"\n      -> راهکار: {iss.hint}"
            lines.append(line)
        return "\n".join(lines)

    def to_list(self) -> List[Dict[str, Any]]:
        return [i.to_dict() for i in self.issues]


class _GuiCallbackHandler(logging.Handler):
    """ارسال زنده لاگ‌ها به پنجره رابط کاربری (در فاز ۴ متصل می‌شود)."""

    def __init__(self) -> None:
        super().__init__()
        self._callbacks: List[Callable[[str, str], None]] = []

    def add_callback(self, cb: Callable[[str, str], None]) -> None:
        if cb not in self._callbacks:
            self._callbacks.append(cb)

    def remove_callback(self, cb: Callable[[str, str], None]) -> None:
        if cb in self._callbacks:
            self._callbacks.remove(cb)

    def emit(self, record: logging.LogRecord) -> None:
        msg = self.format(record)
        for cb in list(self._callbacks):
            try:
                cb(record.levelname, msg)
            except Exception:
                pass


_ROOT_LOGGER_NAME = "SteelConnPro"
_INITIALIZED = False
_LOG_FILE_PATH: Optional[Path] = None
_GUI_HANDLER = _GuiCallbackHandler()
_GLOBAL_DIAGNOSTICS = DiagnosticCollector()


def setup_logging(log_dir: str = "logs", level: int = logging.DEBUG, console_level: int = logging.INFO) -> Path:
    """راه‌اندازی اولیه سیستم لاگ (کنسول + فایل دقیق DEBUG + قلاب GUI)."""
    global _INITIALIZED, _LOG_FILE_PATH

    root_logger = logging.getLogger(_ROOT_LOGGER_NAME)
    root_logger.setLevel(logging.DEBUG)

    if _INITIALIZED and _LOG_FILE_PATH is not None:
        return _LOG_FILE_PATH

    log_folder = Path(os.getcwd()) / log_dir
    log_folder.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    _LOG_FILE_PATH = log_folder / f"steelconn_{ts}.log"

    # پاکسازی هندلرهای قبلی در صورت اجرای مجدد
    root_logger.handlers.clear()

    # ۱. فایل لاگ کامل (شامل سطح DEBUG و شماره خط دقیق)
    file_fmt = logging.Formatter(
        "%(asctime)s | %(levelname)-7s | %(name)s:%(lineno)d | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    fh = logging.FileHandler(_LOG_FILE_PATH, encoding="utf-8")
    fh.setLevel(level)
    fh.setFormatter(file_fmt)
    root_logger.addHandler(fh)

    # ۲. خروجی کنسول تمیز
    console_fmt = logging.Formatter("%(asctime)s | %(levelname)-7s | %(name)s | %(message)s", datefmt="%H:%M:%S")
    ch = logging.StreamHandler()
    ch.setLevel(console_level)
    ch.setFormatter(console_fmt)
    root_logger.addHandler(ch)

    # ۳. هندلر اتصال به GUI
    _GUI_HANDLER.setLevel(logging.INFO)
    _GUI_HANDLER.setFormatter(console_fmt)
    root_logger.addHandler(_GUI_HANDLER)

    root_logger.propagate = False
    _INITIALIZED = True
    root_logger.info(f"سیستم لاگ و دیباگ فعال شد. فایل لاگ: {_LOG_FILE_PATH}")
    return _LOG_FILE_PATH


def get_logger(name: str = "") -> logging.Logger:
    if not _INITIALIZED:
        setup_logging()
    if not name or name == _ROOT_LOGGER_NAME:
        return logging.getLogger(_ROOT_LOGGER_NAME)
    return logging.getLogger(f"{_ROOT_LOGGER_NAME}.{name}")


def get_diagnostics() -> DiagnosticCollector:
    return _GLOBAL_DIAGNOSTICS


def get_log_file_path() -> Optional[Path]:
    return _LOG_FILE_PATH


def register_gui_log_callback(callback: Callable[[str, str], None]) -> None:
    _GUI_HANDLER.add_callback(callback)


def unregister_gui_log_callback(callback: Callable[[str, str], None]) -> None:
    _GUI_HANDLER.remove_callback(callback)


def check_oapi_ret(ret: Any, context: str, raise_on_error: bool = True) -> bool:
    """بررسی کد برگشتی توابع ETABS OAPI (در ETABS مقدار 0 به معنای موفقیت است)."""
    if isinstance(ret, (tuple, list)):
        code = ret[-1]
    else:
        code = ret

    if code == 0:
        return True

    msg = f"عملیات OAPI ناموفق بود (کد خطا: {code})"
    if raise_on_error:
        raise EtabsAPIError(msg, ret_code=code if isinstance(code, int) else None, context=context)
    get_logger("OAPI").warning(f"[{context}] {msg}")
    return False


@contextmanager
def debug_step(step_name: str, module: str = "Core"):
    """کانتکست ردیابی زمان اجرا و ثبت دقیق Traceback در صورت بروز خطا."""
    log = get_logger(module)
    t0 = datetime.now()
    log.info(f"▶ شروع مرحله: {step_name}")
    try:
        yield
        dt = (datetime.now() - t0).total_seconds()
        log.info(f"✔ پایان مرحله '{step_name}' ({dt:.2f}s)")
    except Exception as exc:
        dt = (datetime.now() - t0).total_seconds()
        log.error(f"✖ خطا در مرحله '{step_name}' پس از {dt:.2f}s: {exc}")
        log.debug(traceback.format_exc())
        raise


def safe_call(module: str, target: str, default: Any = None, hint: str = ""):
    """دکوراتور ایمن برای جلوگیری از کرش روی یک عضو خراب و ثبت آن در Diagnostics."""
    def decorator(func: Callable):
        @wraps(func)
        def wrapper(*args, **kwargs):
            try:
                return func(*args, **kwargs)
            except Exception as exc:
                _GLOBAL_DIAGNOSTICS.error(module, target, f"{func.__name__}: {exc}", hint=hint)
                get_logger(module).debug(traceback.format_exc())
                return default
        return wrapper
    return decorator