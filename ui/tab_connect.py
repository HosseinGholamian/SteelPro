# -*- coding: utf-8 -*-
"""
ui/tab_connect.py
تب ۱: اتصال به ETABS 22+، بارگذاری/ذخیره Snapshot آفلاین و نگاشت تعاملی بارها (Interactive Load Mapper)
"""

from __future__ import annotations

from pathlib import Path
from tkinter import filedialog, messagebox
from typing import Dict, List, Optional, Tuple

import customtkinter as ctk

from core.etabs_client import EtabsClient
from core.extractors import ModelExtractor, auto_map_loads
from core.models import LoadMapping, StructuralModelSnapshot


FONT_FAMILY = "Tahoma"

GRAV_ROLE_OPTIONS = [
    "نادیده",
    "Dead (1.2)",
    "Live 100% (1.0)",
    "Live 50% (0.5)",
    "Snow (0.2)",
]

COMBO_ROLE_OPTIONS = [
    "نادیده",
    "Quake X",
    "Quake Y",
    "Tashdid X (Ω0)",
    "Tashdid Y (Ω0)",
]


class TabConnect(ctk.CTkFrame):
    """تب اتصال به ETABS، مدیریت Snapshot و نگاشت تعاملی بارها."""

    def __init__(self, master, app) -> None:
        super().__init__(master, fg_color="transparent")
        self.app = app

        # داده‌های بارهای کشف‌شده برای ویرایش تعاملی (حفظ انتخاب‌ها هنگام فیلتر جستجو)
        self._patterns: Dict[str, str] = {}
        self._cases: List[str] = []
        self._combos: List[str] = []
        self._case_roles: Dict[str, str] = {}
        self._combo_roles: Dict[str, str] = {}

        self._build_ui()

    def _build_ui(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        # ۱. نوار ابزار بالایی (اتصال، استخراج و Snapshot آفلاین)
        top_card = ctk.CTkFrame(self, corner_radius=8)
        top_card.grid(row=0, column=0, sticky="ew", padx=8, pady=(8, 6))

        row1 = ctk.CTkFrame(top_card, fg_color="transparent")
        row1.pack(fill="x", padx=10, pady=(10, 6))

        ctk.CTkButton(
            row1, text="۱. اتصال به ETABS و شناسایی بارها", font=(FONT_FAMILY, 12, "bold"),
            height=36, command=self._on_connect_inspect
        ).pack(side="right", padx=4)

        ctk.CTkButton(
            row1, text="۲. استخراج کامل مدل (Snapshot)", font=(FONT_FAMILY, 12, "bold"),
            height=36, fg_color="#2D6A4F", hover_color="#1B4332", command=self._on_extract_full
        ).pack(side="right", padx=4)

        ctk.CTkButton(
            row1, text="بارگذاری Snapshot آفلاین (.json)", font=(FONT_FAMILY, 11),
            height=36, fg_color="gray40", hover_color="gray30", command=self._on_load_snapshot
        ).pack(side="left", padx=4)

        ctk.CTkButton(
            row1, text="ذخیره Snapshot (.json)", font=(FONT_FAMILY, 11),
            height=36, fg_color="gray40", hover_color="gray30", command=self._on_save_snapshot
        ).pack(side="left", padx=4)

        row2 = ctk.CTkFrame(top_card, fg_color="transparent")
        row2.pack(fill="x", padx=10, pady=(0, 8))

        self.var_extract_forces = ctk.BooleanVar(value=True)
        ctk.CTkCheckBox(
            row2, text="استخراج نیروهای داخلی اعضا (اگر مدل در ETABS تحلیل نشده باشد تیک را بردارید)",
            variable=self.var_extract_forces, font=(FONT_FAMILY, 11)
        ).pack(side="right", padx=6)

        self.lbl_conn_info = ctk.CTkLabel(
            row2, text="وضعیت: منتظر اتصال به ETABS یا بارگذاری فایل JSON",
            font=(FONT_FAMILY, 11), text_color=("gray30", "gray75")
        )
        self.lbl_conn_info.pack(side="left", padx=6)

        # ۲. کارت خلاصه آمار مدل استخراج‌شده
        self.stats_frame = ctk.CTkFrame(self, corner_radius=8, height=58)
        self.stats_frame.grid(row=1, column=0, sticky="ew", padx=8, pady=(0, 6))
        self.lbl_stats = ctk.CTkLabel(
            self.stats_frame,
            text="خلاصه مدل: هنوز مدلی استخراج نشده است.",
            font=(FONT_FAMILY, 12, "bold"),
        )
        self.lbl_stats.pack(pady=12, padx=12)

        # ۳. بخش اصلی: نگاشت تعاملی بارها (Interactive Load Auto-Mapper)
        mapper_card = ctk.CTkFrame(self, corner_radius=8)
        mapper_card.grid(row=2, column=0, sticky="nsew", padx=8, pady=(0, 8))
        mapper_card.grid_columnconfigure(0, weight=1)
        mapper_card.grid_rowconfigure(1, weight=1)

        hdr = ctk.CTkFrame(mapper_card, fg_color="transparent")
        hdr.grid(row=0, column=0, sticky="ew", padx=10, pady=(8, 4))

        ctk.CTkLabel(
            hdr, text="نگاشت تعاملی بارها و ترکیب‌بارها (تأیید یا ویرایش حدس خودکار):",
            font=(FONT_FAMILY, 12, "bold")
        ).pack(side="right", padx=4)

        ctk.CTkButton(
            hdr, text="✔ اعمال و تأیید نگاشت فعلی", font=(FONT_FAMILY, 11, "bold"),
            height=30, fg_color="#1D3557", hover_color="#14213D", command=self._apply_mapping_to_config
        ).pack(side="left", padx=4)

        self.mapper_tabs = ctk.CTkTabview(mapper_card)
        self.mapper_tabs.grid(row=1, column=0, sticky="nsew", padx=10, pady=(0, 8))
        self.tab_grav = self.mapper_tabs.add("کیس‌های ثقلی (Dead / Live / Snow)")
        self.tab_comb = self.mapper_tabs.add("ترکیب‌بارهای لرزه‌ای و تشدید (Ω0)")

        self._build_gravity_subtab()
        self._build_combo_subtab()

    def _build_gravity_subtab(self) -> None:
        self.tab_grav.grid_columnconfigure(0, weight=1)
        self.tab_grav.grid_rowconfigure(1, weight=1)

        # نوار ضرایب ثقلی هم‌زمان با زلزله + جستجو
        bar = ctk.CTkFrame(self.tab_grav, fg_color="transparent")
        bar.grid(row=0, column=0, sticky="ew", padx=4, pady=4)

        self.ent_grav_search = ctk.CTkEntry(bar, placeholder_text="جستجوی نام کیس بار...", width=180, font=(FONT_FAMILY, 11))
        self.ent_grav_search.pack(side="right", padx=4)
        self.ent_grav_search.bind("<KeyRelease>", lambda _e: self._render_gravity_rows())

        # ضرایب قابل ویرایش
        lm = self.app.app_state.config.load_mapping
        self.ent_f_dead = self._mini_factor_entry(bar, "ضریب Dead:", str(lm.factor_dead))
        self.ent_f_lfull = self._mini_factor_entry(bar, "Live100:", str(lm.factor_live_full))
        self.ent_f_lred = self._mini_factor_entry(bar, "Live50:", str(lm.factor_live_reduced))
        self.ent_f_snow = self._mini_factor_entry(bar, "Snow:", str(lm.factor_snow))

        self.grav_scroll = ctk.CTkScrollableFrame(self.tab_grav)
        self.grav_scroll.grid(row=1, column=0, sticky="nsew", padx=4, pady=4)

    def _build_combo_subtab(self) -> None:
        self.tab_comb.grid_columnconfigure(0, weight=1)
        self.tab_comb.grid_rowconfigure(2, weight=1)

        # ردیف انتخاب فایل جداگانه تشدید (در صورت استفاده از مدل tashdid.edb)
        tash_bar = ctk.CTkFrame(self.tab_comb, fg_color=("gray88", "gray20"), corner_radius=6)
        tash_bar.grid(row=0, column=0, sticky="ew", padx=4, pady=(4, 6))

        self.var_sep_tash = ctk.BooleanVar(value=(self.app.app_state.config.design.tashdid_source_mode == "SEPARATE_EDB"))
        ctk.CTkCheckBox(
            tash_bar, text="خواندن Pu تشدید از فایل جداگانه (tashdid.edb):",
            variable=self.var_sep_tash, font=(FONT_FAMILY, 11)
        ).pack(side="right", padx=8, pady=6)

        self.ent_tash_path = ctk.CTkEntry(tash_bar, placeholder_text="مسیر فایل tashdid.edb (اختیاری)...", width=360, font=(FONT_FAMILY, 10))
        self.ent_tash_path.pack(side="right", padx=4, pady=6)
        if self.app.app_state.config.design.tashdid_edb_path:
            self.ent_tash_path.insert(0, self.app.app_state.config.design.tashdid_edb_path)

        ctk.CTkButton(
            tash_bar, text="انتخاب فایل...", width=90, height=28, font=(FONT_FAMILY, 10),
            command=self._browse_tashdid_edb
        ).pack(side="right", padx=4, pady=6)

        # ردیف جستجو و فیلتر ترکیب‌بارها
        sbar = ctk.CTkFrame(self.tab_comb, fg_color="transparent")
        sbar.grid(row=1, column=0, sticky="ew", padx=4, pady=2)

        self.ent_comb_search = ctk.CTkEntry(sbar, placeholder_text="جستجوی نام ترکیب‌بار (مثلاً 4-1 یا EX)...", width=260, font=(FONT_FAMILY, 11))
        self.ent_comb_search.pack(side="right", padx=4)
        self.ent_comb_search.bind("<KeyRelease>", lambda _e: self._render_combo_rows())

        self.var_only_assigned_combos = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(
            sbar, text="فقط نمایش ترکیب‌بارهای انتخاب‌شده",
            variable=self.var_only_assigned_combos, font=(FONT_FAMILY, 11),
            command=self._render_combo_rows,
        ).pack(side="right", padx=10)

        self.lbl_combo_count = ctk.CTkLabel(sbar, text="", font=(FONT_FAMILY, 10), text_color="gray65")
        self.lbl_combo_count.pack(side="left", padx=6)

        self.comb_scroll = ctk.CTkScrollableFrame(self.tab_comb)
        self.comb_scroll.grid(row=2, column=0, sticky="nsew", padx=4, pady=4)

    def _mini_factor_entry(self, parent, label: str, default: str) -> ctk.CTkEntry:
        fr = ctk.CTkFrame(parent, fg_color="transparent")
        fr.pack(side="left", padx=5)
        ctk.CTkLabel(fr, text=label, font=(FONT_FAMILY, 10)).pack(side="left", padx=(0, 3))
        ent = ctk.CTkEntry(fr, width=48, height=26, font=(FONT_FAMILY, 10))
        ent.insert(0, default)
        ent.pack(side="left")
        return ent

    def _browse_tashdid_edb(self) -> None:
        fpath = filedialog.askopenfilename(title="انتخاب فایل مدل تشدید ETABS", filetypes=[("ETABS Models", "*.edb;*.EDB")])
        if fpath:
            self.ent_tash_path.delete(0, "end")
            self.ent_tash_path.insert(0, fpath)
            self.var_sep_tash.set(True)

    # ==========================================================================
    # منطق اتصال، استخراج و بارگذاری Snapshot
    # ==========================================================================
    def _on_connect_inspect(self) -> None:
        def _task():
            cl = EtabsClient()
            fname = cl.connect_active(enforce_kn_m=True)
            patterns = cl.get_load_patterns()
            cases = cl.get_load_cases()
            combos = cl.get_load_combos()
            lm = auto_map_loads(cl, existing=LoadMapping())
            locked = cl.is_model_locked()
            return {
                "version": cl.version_str,
                "filename": fname,
                "locked": locked,
                "patterns": patterns,
                "cases": cases,
                "combos": combos,
                "mapping": lm,
            }

        def _done(res: dict) -> None:
            self.app.app_state.etabs_version = res["version"]
            self.app.app_state.etabs_file = res["filename"]
            self._patterns = res["patterns"]
            self._cases = res["cases"]
            self._combos = res["combos"]
            self.app.app_state.config.load_mapping = res["mapping"]
            self._sync_roles_from_mapping(res["mapping"])

            lock_txt = "تحلیل‌شده (قفل)" if res["locked"] else "تحلیل‌نشده (باز)"
            self.var_extract_forces.set(bool(res["locked"]))
            self.lbl_conn_info.configure(
                text=f"متصل به ETABS {res['version']} | {Path(res['filename']).name} | {lock_txt}"
            )
            self._render_gravity_rows()
            self._render_combo_rows()
            messagebox.showinfo(
                "اتصال موفق",
                "بارها و ترکیب‌بارهای مدل خوانده شدند.\n"
                "لطفاً در جدول پایین نگاشت بارها را بررسی/اصلاح کنید و سپس دکمه «۲. استخراج کامل مدل» را بزنید.",
            )

        self.app.run_async(_task, on_success=_done, status_text="در حال اتصال به ETABS و شناسایی بارها...", use_com=True)

    def _on_extract_full(self) -> None:
        self._apply_mapping_to_config(silent=True)
        extract_forces = bool(self.var_extract_forces.get())
        tash_path = self.ent_tash_path.get().strip() if self.var_sep_tash.get() else None

        def _task() -> StructuralModelSnapshot:
            cl = EtabsClient()
            cl.connect_active(enforce_kn_m=True)
            ext = ModelExtractor(cl, config=self.app.app_state.config)
            use_auto = not bool(self._cases)
            return ext.extract_full_snapshot(
                auto_map=use_auto,
                extract_forces=extract_forces,
                tashdid_edb_path=tash_path,
            )

        def _done(snap: StructuralModelSnapshot) -> None:
            self.app.app_state.snapshot = snap
            self._patterns = snap.available_load_patterns
            self._cases = snap.available_load_cases
            self._combos = snap.available_load_combos
            self._sync_roles_from_mapping(snap.load_mapping)
            self._render_gravity_rows()
            self._render_combo_rows()
            self.app.notify_snapshot_updated()
            messagebox.showinfo(
                "استخراج کامل شد",
                f"مدل با موفقیت استخراج شد!\n"
                f"تیرها: {len(snap.beams)} | ستون‌ها: {len(snap.columns)} | مهاربندها: {len(snap.braces)} | گره‌ها: {len(snap.joints)}",
            )

        self.app.run_async(_task, on_success=_done, status_text="در حال استخراج کامل مدل از ETABS...", use_com=True)

    def _on_load_snapshot(self) -> None:
        fpath = filedialog.askopenfilename(
            title="انتخاب فایل Snapshot آفلاین",
            filetypes=[("JSON Snapshot", "*.json")],
            initialdir=str(Path("Report").resolve()) if Path("Report").exists() else ".",
        )
        if not fpath:
            return

        def _task() -> StructuralModelSnapshot:
            return StructuralModelSnapshot.load_json(fpath)

        def _done(snap: StructuralModelSnapshot) -> None:
            self.app.app_state.snapshot = snap
            self.app.app_state.config.load_mapping = snap.load_mapping
            self._patterns = snap.available_load_patterns
            self._cases = snap.available_load_cases
            self._combos = snap.available_load_combos
            self._sync_roles_from_mapping(snap.load_mapping)
            self._render_gravity_rows()
            self._render_combo_rows()
            self.lbl_conn_info.configure(text=f"حالت آفلاین | فایل Snapshot: {Path(fpath).name}")
            self.app.notify_snapshot_updated()

        self.app.run_async(_task, on_success=_done, status_text="در حال بارگذاری Snapshot آفلاین...", use_com=False)

    def _on_save_snapshot(self) -> None:
        if self.app.app_state.snapshot is None:
            messagebox.showwarning("بدون داده", "ابتدا مدل را از ETABS استخراج یا یک Snapshot بارگذاری کنید.")
            return
        self._apply_mapping_to_config(silent=True)
        self.app.app_state.snapshot.load_mapping = self.app.app_state.config.load_mapping
        fpath = filedialog.asksaveasfilename(
            title="ذخیره Snapshot مدل",
            defaultextension=".json",
            filetypes=[("JSON Files", "*.json")],
            initialfile="model_snapshot.json",
        )
        if not fpath:
            return
        self.app.app_state.snapshot.save_json(fpath)
        self.app.log.info(f"Snapshot ذخیره شد: {fpath}")

    # ==========================================================================
    # رندر و همگام‌سازی جدول تعاملی بارها
    # ==========================================================================
    def _sync_roles_from_mapping(self, lm: LoadMapping) -> None:
        self._case_roles = {}
        for c in self._cases:
            if c in lm.dead_cases:
                self._case_roles[c] = "Dead (1.2)"
            elif c in lm.live_full_cases:
                self._case_roles[c] = "Live 100% (1.0)"
            elif c in lm.live_reduced_cases:
                self._case_roles[c] = "Live 50% (0.5)"
            elif c in lm.snow_cases:
                self._case_roles[c] = "Snow (0.2)"
            else:
                self._case_roles[c] = "نادیده"

        self._combo_roles = {}
        for cb in self._combos:
            if cb in lm.tashdid_x_combos:
                self._combo_roles[cb] = "Tashdid X (Ω0)"
            elif cb in lm.tashdid_y_combos:
                self._combo_roles[cb] = "Tashdid Y (Ω0)"
            elif cb in lm.quake_x_combos:
                self._combo_roles[cb] = "Quake X"
            elif cb in lm.quake_y_combos:
                self._combo_roles[cb] = "Quake Y"
            else:
                self._combo_roles[cb] = "نادیده"

    def _render_gravity_rows(self) -> None:
        for w in self.grav_scroll.winfo_children():
            w.destroy()

        q = self.ent_grav_search.get().strip().lower()
        shown = [c for c in self._cases if (not q or q in c.lower())]
        if not shown:
            ctk.CTkLabel(self.grav_scroll, text="کیس باری برای نمایش وجود ندارد.", font=(FONT_FAMILY, 11)).pack(pady=16)
            return

        # نمایش کیس‌های انتخاب‌شده در بالا برای دسترسی سریع‌تر
        shown.sort(key=lambda c: (self._case_roles.get(c, "نادیده") == "نادیده", c))
        for cname in shown[:120]:
            row = ctk.CTkFrame(self.grav_scroll, height=34, corner_radius=6)
            row.pack(fill="x", pady=2, padx=4)

            ptype = self._patterns.get(cname, "Case")
            ctk.CTkLabel(row, text=cname, width=210, anchor="w", font=("Consolas", 11, "bold")).pack(side="left", padx=8)
            ctk.CTkLabel(row, text=f"[{ptype}]", width=110, anchor="w", font=(FONT_FAMILY, 10), text_color="gray60").pack(side="left", padx=4)

            cur_role = self._case_roles.get(cname, "نادیده")
            opt = ctk.CTkOptionMenu(
                row, values=GRAV_ROLE_OPTIONS, width=165, height=26, font=(FONT_FAMILY, 10),
                command=lambda val, name=cname: self._case_roles.__setitem__(name, val),
            )
            opt.set(cur_role)
            opt.pack(side="right", padx=8, pady=4)

    def _render_combo_rows(self) -> None:
        for w in self.comb_scroll.winfo_children():
            w.destroy()

        q = self.ent_comb_search.get().strip().lower()
        only_sel = bool(self.var_only_assigned_combos.get())
        shown = [
            cb for cb in self._combos
            if (not q or q in cb.lower()) and (not only_sel or self._combo_roles.get(cb, "نادیده") != "نادیده")
        ]
        self.lbl_combo_count.configure(text=f"نمایش {min(len(shown), 120)} از {len(shown)} ترکیب‌بار (کل مدل: {len(self._combos)})")

        if not shown:
            ctk.CTkLabel(self.comb_scroll, text="ترکیب‌باری مطابق فیلتر یافت نشد.", font=(FONT_FAMILY, 11)).pack(pady=16)
            return

        shown.sort(key=lambda c: (self._combo_roles.get(c, "نادیده") == "نادیده", c))
        for cb in shown[:120]:
            row = ctk.CTkFrame(self.comb_scroll, height=32, corner_radius=6)
            row.pack(fill="x", pady=2, padx=4)

            ctk.CTkLabel(row, text=cb, width=280, anchor="w", font=("Consolas", 11, "bold")).pack(side="left", padx=8)
            cur_role = self._combo_roles.get(cb, "نادیده")
            opt = ctk.CTkOptionMenu(
                row, values=COMBO_ROLE_OPTIONS, width=170, height=26, font=(FONT_FAMILY, 10),
                command=lambda val, name=cb: self._combo_roles.__setitem__(name, val),
            )
            opt.set(cur_role)
            opt.pack(side="right", padx=8, pady=3)

    def _apply_mapping_to_config(self, silent: bool = False) -> None:
        lm = LoadMapping()
        for cname, role in self._case_roles.items():
            if role == "Dead (1.2)":
                lm.dead_cases.append(cname)
            elif role == "Live 100% (1.0)":
                lm.live_full_cases.append(cname)
            elif role == "Live 50% (0.5)":
                lm.live_reduced_cases.append(cname)
            elif role == "Snow (0.2)":
                lm.snow_cases.append(cname)

        for cb, role in self._combo_roles.items():
            if role == "Quake X":
                lm.quake_x_combos.append(cb)
            elif role == "Quake Y":
                lm.quake_y_combos.append(cb)
            elif role == "Tashdid X (Ω0)":
                lm.tashdid_x_combos.append(cb)
            elif role == "Tashdid Y (Ω0)":
                lm.tashdid_y_combos.append(cb)

        try:
            lm.factor_dead = float(self.ent_f_dead.get())
            lm.factor_live_full = float(self.ent_f_lfull.get())
            lm.factor_live_reduced = float(self.ent_f_lred.get())
            lm.factor_snow = float(self.ent_f_snow.get())
        except ValueError:
            pass

        self.app.app_state.config.load_mapping = lm
        self.app.app_state.config.design.tashdid_source_mode = "SEPARATE_EDB" if self.var_sep_tash.get() else "SAME_MODEL_COMBO"
        self.app.app_state.config.design.tashdid_edb_path = self.ent_tash_path.get().strip()

        if self.app.app_state.snapshot is not None:
            self.app.app_state.snapshot.load_mapping = lm

        self.app.log.info(
            f"نگاشت بارها تأیید شد -> Dead={len(lm.dead_cases)}, Live100={len(lm.live_full_cases)}, "
            f"Live50={len(lm.live_reduced_cases)}, QuakeX={len(lm.quake_x_combos)}, QuakeY={len(lm.quake_y_combos)}, "
            f"Tashdid={len(lm.tashdid_x_combos)}/{len(lm.tashdid_y_combos)}"
        )
        if not silent:
            messagebox.showinfo("ثبت شد", "نگاشت بارها و ضرایب در تنظیمات پروژه ثبت شد.")

    def on_snapshot_updated(self) -> None:
        snap = self.app.app_state.snapshot
        if snap is None:
            return
        n_valid_sec = sum(1 for s in snap.sections.values() if s.is_valid_geometry)
        n_fixed = sum(1 for b in snap.beams.values() if b.pin_status == "Fixed")
        self.lbl_stats.configure(
            text=(
                f"ETABS {snap.etabs_version} | تیرها: {len(snap.beams)} (گیردار: {n_fixed}) | "
                f"ستون‌ها: {len(snap.columns)} | مهاربندها: {len(snap.braces)} | "
                f"گره‌ها: {len(snap.joints)} | مقاطع معتبر: {n_valid_sec}/{len(snap.sections)}"
            )
        )

    def on_config_loaded(self) -> None:
        self._sync_roles_from_mapping(self.app.app_state.config.load_mapping)
        self._render_gravity_rows()
        self._render_combo_rows()
