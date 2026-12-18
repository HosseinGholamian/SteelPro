# -*- coding: utf-8 -*-
"""
ui/app.py
پنجره اصلی نرم‌افزار SteelConnPro با CustomTkinter:
  - مدیریت وضعیت مشترک برنامه (AppState)
  - ناوبری جانبی ۴تبه + ذخیره/بارگذاری Session
  - اجرای پس‌زمینه امن (Thread-Safe و COM-Safe) با نوار پیشرفت
  - کنسول زنده لاگ و دیباگ متصل به core/logger.py
"""

from __future__ import annotations

import threading
import traceback
from dataclasses import dataclass
from pathlib import Path
from tkinter import filedialog, messagebox
from typing import Any, Callable, Dict, List, Optional

import customtkinter as ctk

from config.project_config import ProjectConfig
from core.logger import (
    get_diagnostics,
    get_logger,
    register_gui_log_callback,
    setup_logging,
    unregister_gui_log_callback,
)
from core.models import StructuralModelSnapshot


FONT_FAMILY = "Tahoma"


@dataclass
class AppState:
    """وضعیت مشترک بین تمام تب‌های رابط کاربری (کاملاً جدا از ویجت‌ها)."""
    config: ProjectConfig
    snapshot: Optional[StructuralModelSnapshot] = None
    typ_summary: Any = None
    pz_results: Optional[List[Any]] = None
    scwb_results: Optional[List[Any]] = None
    stiffener_results: Optional[List[Any]] = None
    bom_report: Any = None
    etabs_version: str = ""
    etabs_file: str = ""


class SteelConnProApp(ctk.CTk):
    """پنجره اصلی نرم‌افزار طراحی، تیپ‌بندی و بهینه‌سازی اتصالات فولادی."""

    def __init__(self) -> None:
        super().__init__()
        setup_logging()
        self.log = get_logger("GUI")

        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")

        self.title("SteelConnPro v1.0 — طراحی، تیپ‌بندی و بهینه‌سازی اتصالات فولادی (مبحث ۱۰)")
        self.geometry("1380x860")
        self.minsize(1120, 700)

        self.app_state = AppState(config=ProjectConfig())
        self._busy = False
        self._tabs: Dict[str, ctk.CTkFrame] = {}
        self._nav_buttons: Dict[str, ctk.CTkButton] = {}
        self._active_tab_key: str = ""

        self._build_layout()
        register_gui_log_callback(self._on_log_message_threadsafe)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        self.select_tab("connect")
        self.log.info("رابط کاربری SteelConnPro آماده به کار است.")

    # ==========================================================================
    # ساخت ساختار اصلی پنجره (نوار جانبی + محتوا + کنسول دیباگ)
    # ==========================================================================
    def _build_layout(self) -> None:
        self.grid_columnconfigure(0, weight=0)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=0)

        # ۱. نوار ناوبری سمت چپ
        self.sidebar = ctk.CTkFrame(self, width=230, corner_radius=0)
        self.sidebar.grid(row=0, column=0, rowspan=2, sticky="nsew")
        self.sidebar.grid_propagate(False)

        ctk.CTkLabel(
            self.sidebar, text="SteelConnPro", font=(FONT_FAMILY, 20, "bold")
        ).pack(pady=(18, 2), padx=14)
        ctk.CTkLabel(
            self.sidebar,
            text="طراحی و تیپ‌بندی اتصالات فولادی",
            font=(FONT_FAMILY, 11),
            text_color=("gray35", "gray70"),
        ).pack(pady=(0, 14), padx=10)

        # وضعیت مدل فعلی
        self.status_badge = ctk.CTkLabel(
            self.sidebar,
            text="● بدون مدل بارگذاری‌شده",
            font=(FONT_FAMILY, 11, "bold"),
            fg_color=("gray85", "gray22"),
            corner_radius=8,
            height=34,
            wraplength=200,
        )
        self.status_badge.pack(fill="x", padx=12, pady=(0, 14))

        # دکمه‌های ناوبری ۴ تب
        nav_items = [
            ("connect",      "۱. اتصال و نگاشت بارها"),
            ("preprocessor", "۲. Pre-Processor و کلونر"),
            ("design",       "۳. طراحی و تیپ‌بندی"),
            ("checks_bom",   "۴. کنترل ستون، BOM و گزارش"),
        ]
        for key, label in nav_items:
            btn = ctk.CTkButton(
                self.sidebar,
                text=label,
                font=(FONT_FAMILY, 12, "bold"),
                height=40,
                anchor="e",
                fg_color="transparent",
                text_color=("gray15", "gray90"),
                hover_color=("gray80", "gray28"),
                command=lambda k=key: self.select_tab(k),
            )
            btn.pack(fill="x", padx=10, pady=4)
            self._nav_buttons[key] = btn

        # جداکننده و ابزارهای Session در پایین سایدبار
        spacer = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        spacer.pack(fill="both", expand=True)

        ctk.CTkButton(
            self.sidebar, text="ذخیره تنظیمات پروژه (.json)", font=(FONT_FAMILY, 11),
            height=32, command=self.save_session_dialog
        ).pack(fill="x", padx=12, pady=3)
        ctk.CTkButton(
            self.sidebar, text="بارگذاری تنظیمات (.json)", font=(FONT_FAMILY, 11),
            height=32, fg_color="gray40", hover_color="gray30", command=self.load_session_dialog
        ).pack(fill="x", padx=12, pady=3)

        self.theme_switch = ctk.CTkSwitch(
            self.sidebar, text="تم روشن / تیره", font=(FONT_FAMILY, 11),
            command=self._toggle_theme
        )
        self.theme_switch.select()
        self.theme_switch.pack(pady=(12, 16), padx=14)

        # ۲. کانتینر تب‌های اصلی
        self.content_area = ctk.CTkFrame(self, corner_radius=8)
        self.content_area.grid(row=0, column=1, sticky="nsew", padx=10, pady=(10, 6))
        self.content_area.grid_rowconfigure(0, weight=1)
        self.content_area.grid_columnconfigure(0, weight=1)

        # ۳. نوار پیشرفت + کنسول زنده دیباگ در پایین پنجره
        self.log_panel = ctk.CTkFrame(self, height=165, corner_radius=8)
        self.log_panel.grid(row=1, column=1, sticky="ew", padx=10, pady=(0, 10))
        self.log_panel.grid_propagate(False)
        self.log_panel.grid_columnconfigure(0, weight=1)
        self.log_panel.grid_rowconfigure(1, weight=1)

        log_hdr = ctk.CTkFrame(self.log_panel, fg_color="transparent", height=28)
        log_hdr.grid(row=0, column=0, sticky="ew", padx=8, pady=(4, 2))
        log_hdr.grid_columnconfigure(1, weight=1)

        self.busy_label = ctk.CTkLabel(
            log_hdr, text="آماده", font=(FONT_FAMILY, 11, "bold"), text_color=("#1B4332", "#74C69D")
        )
        self.busy_label.grid(row=0, column=0, sticky="w", padx=(2, 10))

        self.progress_bar = ctk.CTkProgressBar(log_hdr, mode="indeterminate", height=8)
        self.progress_bar.grid(row=0, column=1, sticky="ew", padx=8)
        self.progress_bar.set(0)

        ctk.CTkButton(
            log_hdr, text="گزارش دیباگ", width=92, height=24, font=(FONT_FAMILY, 10),
            fg_color="#B5651D", hover_color="#8C4B12", command=self.show_diagnostics_popup
        ).grid(row=0, column=2, padx=4)
        ctk.CTkButton(
            log_hdr, text="پاک کردن لاگ", width=88, height=24, font=(FONT_FAMILY, 10),
            fg_color="gray40", hover_color="gray30", command=self._clear_log_box
        ).grid(row=0, column=3, padx=2)

        self.log_textbox = ctk.CTkTextbox(
            self.log_panel, font=("Consolas", 10), wrap="word", state="disabled"
        )
        self.log_textbox.grid(row=1, column=0, sticky="nsew", padx=8, pady=(0, 6))

        # بارگذاری تب‌ها (تب ۳ و ۴ در فاز ۴C جایگزین Placeholder می‌شوند)
        self._init_tabs()

    def _init_tabs(self) -> None:
        from ui.tab_connect import TabConnect
        from ui.tab_preprocessor import TabPreProcessor

        self._tabs["connect"] = TabConnect(self.content_area, app=self)
        self._tabs["preprocessor"] = TabPreProcessor(self.content_area, app=self)

        # بارگذاری هوشمند تب‌های فاز ۴C در صورت وجود
        try:
            from ui.tab_design import TabDesign
            self._tabs["design"] = TabDesign(self.content_area, app=self)
        except ImportError:
            self._tabs["design"] = self._make_placeholder("تب ۳: طراحی و تیپ‌بندی اتصالات (در فاز ۴C اضافه می‌شود)")

        try:
            from ui.tab_checks_bom import TabChecksBOM
            self._tabs["checks_bom"] = TabChecksBOM(self.content_area, app=self)
        except ImportError:
            self._tabs["checks_bom"] = self._make_placeholder("تب ۴: کنترل ستون، چشمه اتصال، BOM و گزارش‌ها (در فاز ۴C اضافه می‌شود)")

        for frame in self._tabs.values():
            frame.grid(row=0, column=0, sticky="nsew")
            frame.grid_remove()

    def _make_placeholder(self, text: str) -> ctk.CTkFrame:
        fr = ctk.CTkFrame(self.content_area, fg_color="transparent")
        ctk.CTkLabel(fr, text=text, font=(FONT_FAMILY, 15, "bold"), text_color="gray60").pack(expand=True)
        return fr

    # ==========================================================================
    # ناوبری، تم و همگام‌سازی وضعیت بین تب‌ها
    # ==========================================================================
    def select_tab(self, key: str) -> None:
        if key not in self._tabs:
            return
        if self._active_tab_key and self._active_tab_key in self._tabs:
            self._tabs[self._active_tab_key].grid_remove()
        self._tabs[key].grid()
        self._active_tab_key = key

        for k, btn in self._nav_buttons.items():
            if k == key:
                btn.configure(fg_color=("#1F6AA5", "#1F538D"), text_color="white")
            else:
                btn.configure(fg_color="transparent", text_color=("gray15", "gray90"))

    def notify_snapshot_updated(self) -> None:
        """به‌روزرسانی وضعیت سایدبار و اطلاع به تمام تب‌ها پس از استخراج یا بارگذاری Snapshot."""
        snap = self.app_state.snapshot
        if snap is not None:
            fname = Path(snap.model_filename).name if snap.model_filename else "Snapshot"
            self.status_badge.configure(
                text=f"● مدل آماده: {fname}\nتیر: {len(snap.beams)} | ستون: {len(snap.columns)}",
                fg_color=("#D8F3DC", "#1B4332"),
                text_color=("#1B4332", "#D8F3DC"),
            )
        for tab in self._tabs.values():
            if hasattr(tab, "on_snapshot_updated"):
                try:
                    tab.on_snapshot_updated()
                except Exception as exc:
                    self.log.error(f"خطا در به‌روزرسانی تب: {exc}")

    def notify_design_updated(self) -> None:
        """اطلاع به تب‌های گزارش‌گیری و BOM پس از تکمیل طراحی/تیپ‌بندی."""
        for tab in self._tabs.values():
            if hasattr(tab, "on_design_updated"):
                try:
                    tab.on_design_updated()
                except Exception as exc:
                    self.log.error(f"خطا در به‌روزرسانی نتایج طراحی: {exc}")

    # ==========================================================================
    # اجرای امن و غیرمسدودکننده (Thread-Safe + COM-Safe)
    # ==========================================================================
    def run_async(
        self,
        task_fn: Callable[[], Any],
        on_success: Optional[Callable[[Any], None]] = None,
        on_error: Optional[Callable[[Exception], None]] = None,
        status_text: str = "در حال پردازش...",
        use_com: bool = False,
    ) -> bool:
        if self._busy:
            messagebox.showwarning("در حال اجرا", "یک عملیات دیگر در حال انجام است؛ لطفاً تا پایان آن صبر کنید.")
            return False

        self._set_busy(True, status_text)

        def _worker() -> None:
            com_init = False
            try:
                if use_com:
                    try:
                        import comtypes
                        comtypes.CoInitialize()
                        com_init = True
                    except Exception:
                        pass
                result = task_fn()
                self.after(0, lambda: self._finish_async(True, result, on_success, on_error))
            except Exception as exc:
                self.log.error(f"خطا در عملیات '{status_text}': {exc}")
                self.log.debug(traceback.format_exc())
                err = exc
                self.after(0, lambda: self._finish_async(False, err, on_success, on_error))
            finally:
                if com_init:
                    try:
                        import comtypes
                        comtypes.CoUninitialize()
                    except Exception:
                        pass

        threading.Thread(target=_worker, daemon=True).start()
        return True

    def _finish_async(
        self,
        ok: bool,
        payload: Any,
        on_success: Optional[Callable[[Any], None]],
        on_error: Optional[Callable[[Exception], None]],
    ) -> None:
        self._set_busy(False, "آماده")
        if ok:
            if on_success:
                try:
                    on_success(payload)
                except Exception as exc:
                    self.log.error(f"خطا در پردازش خروجی: {exc}")
                    messagebox.showerror("خطا", str(exc))
        else:
            if on_error:
                on_error(payload)
            else:
                messagebox.showerror("خطای اجرا", str(payload))

    def _set_busy(self, busy: bool, text: str) -> None:
        self._busy = busy
        self.busy_label.configure(
            text=text,
            text_color=("#B5651D", "#F4A261") if busy else ("#1B4332", "#74C69D"),
        )
        if busy:
            self.progress_bar.start()
        else:
            self.progress_bar.stop()
            self.progress_bar.set(0)

    # ==========================================================================
    # ذخیره / بارگذاری Session و مدیریت لاگ زنده
    # ==========================================================================
    def save_session_dialog(self) -> None:
        fpath = filedialog.asksaveasfilename(
            title="ذخیره تنظیمات پروژه",
            defaultextension=".json",
            filetypes=[("JSON Files", "*.json")],
            initialfile=f"{self.app_state.config.project_name}_config.json",
        )
        if not fpath:
            return
        self.app_state.config.save(fpath)
        self.log.info(f"تنظیمات پروژه ذخیره شد: {fpath}")

    def load_session_dialog(self) -> None:
        fpath = filedialog.askopenfilename(
            title="بارگذاری تنظیمات پروژه",
            filetypes=[("JSON Files", "*.json")],
        )
        if not fpath:
            return
        try:
            self.app_state.config = ProjectConfig.load(fpath)
            self.log.info(f"تنظیمات پروژه بارگذاری شد: {fpath}")
            for tab in self._tabs.values():
                if hasattr(tab, "on_config_loaded"):
                    tab.on_config_loaded()
        except Exception as exc:
            messagebox.showerror("خطای بارگذاری تنظیمات", str(exc))

    def _toggle_theme(self) -> None:
        mode = "dark" if self.theme_switch.get() == 1 else "light"
        ctk.set_appearance_mode(mode)

    def _on_log_message_threadsafe(self, level: str, msg: str) -> None:
        try:
            self.after(0, lambda: self._append_log_line(msg))
        except Exception:
            pass

    def _append_log_line(self, msg: str) -> None:
        self.log_textbox.configure(state="normal")
        self.log_textbox.insert("end", msg + "\n")
        self.log_textbox.see("end")
        self.log_textbox.configure(state="disabled")

    def _clear_log_box(self) -> None:
        self.log_textbox.configure(state="normal")
        self.log_textbox.delete("1.0", "end")
        self.log_textbox.configure(state="disabled")

    def show_diagnostics_popup(self) -> None:
        win = ctk.CTkToplevel(self)
        win.title("گزارش کامل عیب‌یابی (Diagnostics)")
        win.geometry("760x480")
        win.grab_set()
        txt = ctk.CTkTextbox(win, font=("Consolas", 11), wrap="word")
        txt.pack(fill="both", expand=True, padx=12, pady=12)
        txt.insert("1.0", get_diagnostics().summary_text())
        txt.configure(state="disabled")

    def _on_close(self) -> None:
        unregister_gui_log_callback(self._on_log_message_threadsafe)
        self.destroy()


def run_app() -> None:
    app = SteelConnProApp()
    app.mainloop()


if __name__ == "__main__":
    run_app()
