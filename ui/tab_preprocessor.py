# -*- coding: utf-8 -*-
"""
ui/tab_preprocessor.py
تب ۲: Pre-Processor جامع ETABS با پیش‌نمایش زنده ۲بعدی:
  - زیرتب ۱: کتابخانه مقاطع (IPE/IPB/BOX/PG/CRS/2UNP) + پیش‌نمایش ۲بعدی Matplotlib + تزریق به ETABS
  - زیرتب ۲: تولید و پیش‌نمایش ترکیب‌بارهای مبحث ۶ (شامل تشدید Ω0) + تزریق به ETABS
  - زیرتب ۳: کلونر خودکار زیرمدل‌های ۲۸۰۰ (drift / tashdid / ro) با Dry-Run
"""

from __future__ import annotations

from tkinter import messagebox
from typing import Dict, List, Optional, Tuple

import customtkinter as ctk
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg

from core.etabs_client import EtabsClient
from core.injector import EtabsInjector, SectionSpec
from core.model_cloner import SeismicLoadInfo, SeismicModelCloner, SubModelConfig
from ui.preview_canvas import draw_section_preview


FONT_FAMILY = "Tahoma"


class TabPreProcessor(ctk.CTkFrame):
    """تب پیش‌پردازش: ساخت مقاطع، ترکیب‌بارها و زیرمدل‌های ۲۸۰۰."""

    def __init__(self, master, app) -> None:
        super().__init__(master, fg_color="transparent")
        self.app = app

        self._section_queue: List[SectionSpec] = []
        self._preview_combos: Dict[str, List[Tuple[str, float]]] = {}
        self._seismic_loads: List[SeismicLoadInfo] = []
        self._mpl_canvas: Optional[FigureCanvasTkAgg] = None

        self._build_ui()
        # نمایش یک پیش‌نمایش اولیه زیبا به محض باز شدن تب
        self._render_section_figure(SectionSpec("PG400x200x15x10", "I", "ST37", 400, 200, 15, 10))

    def _build_ui(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)

        self.tabs = ctk.CTkTabview(self)
        self.tabs.grid(row=0, column=0, sticky="nsew", padx=8, pady=8)

        self.t_sec = self.tabs.add("۱. مقاطع و پیش‌نمایش ۲بعدی")
        self.t_cmb = self.tabs.add("۲. ترکیب‌بارهای مبحث ۶")
        self.t_cln = self.tabs.add("۳. کلونر ۲۸۰۰ (drift / tashdid / ro)")

        self._build_sections_subtab()
        self._build_combos_subtab()
        self._build_cloner_subtab()

    # ==========================================================================
    # زیرتب ۱: مقاطع و پیش‌نمایش زنده ۲بعدی
    # ==========================================================================
    def _build_sections_subtab(self) -> None:
        self.t_sec.grid_columnconfigure(0, weight=3)
        self.t_sec.grid_columnconfigure(1, weight=2)
        self.t_sec.grid_rowconfigure(0, weight=1)

        # ستون چپ: کنترل‌های ساخت مقطع + صف تزریق
        left = ctk.CTkFrame(self.t_sec, corner_radius=8)
        left.grid(row=0, column=0, sticky="nsew", padx=(4, 6), pady=4)
        left.grid_columnconfigure(0, weight=1)
        left.grid_rowconfigure(2, weight=1)

        # کارت الف: پکیج‌های آماده
        preset_fr = ctk.CTkFrame(left, fg_color=("gray88", "gray20"), corner_radius=6)
        preset_fr.grid(row=0, column=0, sticky="ew", padx=8, pady=(8, 6))

        ctk.CTkLabel(preset_fr, text="پکیج‌های آماده مقاطع و مصالح:", font=(FONT_FAMILY, 11, "bold")).pack(anchor="e", padx=8, pady=(6, 2))
        p_row = ctk.CTkFrame(preset_fr, fg_color="transparent")
        p_row.pack(fill="x", padx=8, pady=(0, 8))

        self.var_ipe = ctk.BooleanVar(value=True)
        self.var_ipb = ctk.BooleanVar(value=True)
        self.var_box = ctk.BooleanVar(value=True)
        self.var_pg = ctk.BooleanVar(value=True)
        ctk.CTkCheckBox(p_row, text="IPE (140..600)", variable=self.var_ipe, font=(FONT_FAMILY, 10)).pack(side="right", padx=6)
        ctk.CTkCheckBox(p_row, text="IPB (160..500)", variable=self.var_ipb, font=(FONT_FAMILY, 10)).pack(side="right", padx=6)
        ctk.CTkCheckBox(p_row, text="BOX متداول", variable=self.var_box, font=(FONT_FAMILY, 10)).pack(side="right", padx=6)
        ctk.CTkCheckBox(p_row, text="PG تیرورق", variable=self.var_pg, font=(FONT_FAMILY, 10)).pack(side="right", padx=6)
        ctk.CTkButton(
            p_row, text="+ افزودن پکیج به صف", width=130, height=28, font=(FONT_FAMILY, 10, "bold"),
            command=self._add_presets_to_queue
        ).pack(side="left", padx=4)

        # کارت ب: تعریف مقطع سفارشی با پیش‌نمایش زنده
        custom_fr = ctk.CTkFrame(left, fg_color=("gray88", "gray20"), corner_radius=6)
        custom_fr.grid(row=1, column=0, sticky="ew", padx=8, pady=(0, 6))

        ctk.CTkLabel(custom_fr, text="افزودن مقطع سفارشی (میلی‌متر):", font=(FONT_FAMILY, 11, "bold")).pack(anchor="e", padx=8, pady=(6, 4))
        r1 = ctk.CTkFrame(custom_fr, fg_color="transparent")
        r1.pack(fill="x", padx=8, pady=2)

        self.ent_sec_name = ctk.CTkEntry(r1, placeholder_text="نام مقطع (مثلاً PG500x200)", width=155, font=("Consolas", 11))
        self.ent_sec_name.insert(0, "CRS_400x200x15x10")
        self.ent_sec_name.pack(side="left", padx=4)

        self.opt_sec_shape = ctk.CTkOptionMenu(
            r1, values=["I", "BOX", "CRS_GENERAL", "DOUBLE_CHANNEL", "CHANNEL", "PIPE"], width=140, font=("Consolas", 10),
            command=lambda _v: self._preview_custom_section()
        )
        self.opt_sec_shape.set("CRS_GENERAL")
        self.opt_sec_shape.pack(side="left", padx=4)

        self.opt_sec_mat = ctk.CTkOptionMenu(r1, values=["ST37", "ST52", "A36", "A992"], width=85, font=("Consolas", 10))
        self.opt_sec_mat.set("ST37")
        self.opt_sec_mat.pack(side="left", padx=4)

        r2 = ctk.CTkFrame(custom_fr, fg_color="transparent")
        r2.pack(fill="x", padx=8, pady=(4, 8))

        self.ent_d = self._dim_box(r2, "d:", "400")
        self.ent_bf = self._dim_box(r2, "bf:", "200")
        self.ent_tf = self._dim_box(r2, "tf:", "15")
        self.ent_tw = self._dim_box(r2, "tw:", "10")

        ctk.CTkButton(
            r2, text="پیش‌نمایش", width=85, height=28, font=(FONT_FAMILY, 10),
            fg_color="gray40", hover_color="gray30", command=self._preview_custom_section
        ).pack(side="right", padx=3)
        ctk.CTkButton(
            r2, text="+ افزودن به صف", width=105, height=28, font=(FONT_FAMILY, 10, "bold"),
            command=self._add_custom_to_queue
        ).pack(side="right", padx=3)

        # کارت ج: لیست صف مقاطع آماده تزریق + دکمه تزریق به ETABS
        q_fr = ctk.CTkFrame(left, fg_color="transparent")
        q_fr.grid(row=2, column=0, sticky="nsew", padx=8, pady=(0, 8))
        q_fr.grid_columnconfigure(0, weight=1)
        q_fr.grid_rowconfigure(1, weight=1)

        q_hdr = ctk.CTkFrame(q_fr, fg_color="transparent")
        q_hdr.grid(row=0, column=0, sticky="ew", pady=(0, 4))
        self.lbl_queue_cnt = ctk.CTkLabel(q_hdr, text="صف تزریق مقاطع (0 مقطع):", font=(FONT_FAMILY, 11, "bold"))
        self.lbl_queue_cnt.pack(side="right")
        ctk.CTkButton(
            q_hdr, text="پاک کردن صف", width=90, height=26, font=(FONT_FAMILY, 10),
            fg_color="#9B2226", hover_color="#6E1418", command=self._clear_section_queue
        ).pack(side="left", padx=4)

        self.sec_queue_scroll = ctk.CTkScrollableFrame(q_fr)
        self.sec_queue_scroll.grid(row=1, column=0, sticky="nsew")

        bot_act = ctk.CTkFrame(left, fg_color="transparent")
        bot_act.grid(row=3, column=0, sticky="ew", padx=8, pady=(0, 8))
        ctk.CTkButton(
            bot_act, text="تزریق مصالح استاندارد (ST37/ST52) + صف مقاطع به ETABS",
            font=(FONT_FAMILY, 12, "bold"), height=38, fg_color="#2D6A4F", hover_color="#1B4332",
            command=self._inject_sections_to_etabs
        ).pack(fill="x")

        # ستون راست: بوم پیش‌نمایش زنده ۲بعدی Matplotlib
        right = ctk.CTkFrame(self.t_sec, corner_radius=8)
        right.grid(row=0, column=1, sticky="nsew", padx=(0, 4), pady=4)
        right.grid_columnconfigure(0, weight=1)
        right.grid_rowconfigure(1, weight=1)

        ctk.CTkLabel(right, text="پیش‌نمایش ۲بعدی برش عرضی مقطع", font=(FONT_FAMILY, 12, "bold")).grid(row=0, column=0, pady=(8, 4))
        self.canvas_host = ctk.CTkFrame(right, fg_color="white", corner_radius=6)
        self.canvas_host.grid(row=1, column=0, sticky="nsew", padx=8, pady=(0, 8))

    def _dim_box(self, parent, lbl: str, val: str) -> ctk.CTkEntry:
        ctk.CTkLabel(parent, text=lbl, font=("Consolas", 11)).pack(side="left", padx=(4, 2))
        e = ctk.CTkEntry(parent, width=54, height=26, font=("Consolas", 11))
        e.insert(0, val)
        e.pack(side="left", padx=(0, 4))
        return e

    def _read_custom_spec(self) -> Optional[SectionSpec]:
        try:
            return SectionSpec(
                name=self.ent_sec_name.get().strip() or "SEC_CUSTOM",
                shape=self.opt_sec_shape.get(),
                material=self.opt_sec_mat.get(),
                d_mm=float(self.ent_d.get()),
                bf_mm=float(self.ent_bf.get()),
                tf_mm=float(self.ent_tf.get()),
                tw_mm=float(self.ent_tw.get()),
            )
        except ValueError:
            messagebox.showerror("ورودی نامعتبر", "ابعاد مقطع باید عدد معتبر (میلی‌متر) باشند.")
            return None

    def _render_section_figure(self, spec: SectionSpec) -> None:
        if self._mpl_canvas is not None:
            self._mpl_canvas.get_tk_widget().destroy()
        fig = draw_section_preview(spec, figsize=(4.2, 4.2))
        self._mpl_canvas = FigureCanvasTkAgg(fig, master=self.canvas_host)
        self._mpl_canvas.draw()
        self._mpl_canvas.get_tk_widget().pack(fill="both", expand=True)

    def _preview_custom_section(self) -> None:
        sp = self._read_custom_spec()
        if sp:
            self._render_section_figure(sp)

    def _add_custom_to_queue(self) -> None:
        sp = self._read_custom_spec()
        if not sp:
            return
        self._section_queue.append(sp)
        self._render_section_figure(sp)
        self._refresh_queue_ui()

    def _add_presets_to_queue(self) -> None:
        box_list = [(250, 12), (300, 15), (350, 15), (350, 20), (400, 20)] if self.var_box.get() else None
        pg_list = [(400, 180, 15, 10), (450, 200, 15, 10), (500, 200, 20, 10), (600, 250, 20, 12)] if self.var_pg.get() else None
        specs = EtabsInjector.generate_preset_sections(
            material=self.opt_sec_mat.get(),
            include_ipe=bool(self.var_ipe.get()),
            include_ipb=bool(self.var_ipb.get()),
            box_sizes_mm=box_list,
            pg_specs_mm=pg_list,
        )
        existing_names = {s.name for s in self._section_queue}
        for s in specs:
            if s.name not in existing_names:
                self._section_queue.append(s)
                existing_names.add(s.name)
        self._refresh_queue_ui()

    def _clear_section_queue(self) -> None:
        self._section_queue.clear()
        self._refresh_queue_ui()

    def _refresh_queue_ui(self) -> None:
        for w in self.sec_queue_scroll.winfo_children():
            w.destroy()
        self.lbl_queue_cnt.configure(text=f"صف تزریق مقاطع ({len(self._section_queue)} مقطع):")
        for sp in self._section_queue:
            row = ctk.CTkFrame(self.sec_queue_scroll, height=30, corner_radius=5)
            row.pack(fill="x", pady=1, padx=2)
            txt = f"{sp.name:18s} | {sp.shape:10s} | {sp.d_mm:.0f}x{sp.bf_mm:.0f}x{sp.tf_mm:.1f}x{sp.tw_mm:.1f} | {sp.calc_weight_kg_m():.1f} kg/m"
            ctk.CTkLabel(row, text=txt, font=("Consolas", 10), anchor="w").pack(side="left", padx=6)
            ctk.CTkButton(
                row, text="نمایش", width=55, height=22, font=(FONT_FAMILY, 9),
                command=lambda s=sp: self._render_section_figure(s)
            ).pack(side="right", padx=4, pady=3)

    def _inject_sections_to_etabs(self) -> None:
        if not self._section_queue:
            messagebox.showwarning("صف خالی", "ابتدا حداقل یک مقطع یا پکیج آماده به صف اضافه کنید.")
            return
        specs_copy = list(self._section_queue)

        def _task():
            cl = EtabsClient()
            cl.connect_active(enforce_kn_m=True)
            inj = EtabsInjector(cl)
            mats = sorted(set(s.material for s in specs_copy))
            rep_m = inj.inject_standard_materials(mats)
            rep_s = inj.inject_sections(specs_copy)
            return rep_m, rep_s

        def _done(res):
            rep_m, rep_s = res
            messagebox.showinfo("تزریق انجام شد", f"مصالح: {rep_m.summary()}\nمقاطع: {rep_s.summary()}")

        self.app.run_async(_task, on_success=_done, status_text="در حال تزریق مصالح و مقاطع به ETABS...", use_com=True)

    # ==========================================================================
    # زیرتب ۲: تولید و تزریق ترکیب‌بارهای مبحث ۶ (شامل تشدید Ω0)
    # ==========================================================================
    def _build_combos_subtab(self) -> None:
        self.t_cmb.grid_columnconfigure(0, weight=1)
        self.t_cmb.grid_rowconfigure(2, weight=1)

        cfg_card = ctk.CTkFrame(self.t_cmb, corner_radius=8)
        cfg_card.grid(row=0, column=0, sticky="ew", padx=6, pady=6)

        r1 = ctk.CTkFrame(cfg_card, fg_color="transparent")
        r1.pack(fill="x", padx=10, pady=(8, 4))
        self.ent_ex_list = self._labeled_entry(r1, "کیس‌های زلزله X (با کاما):", "EX", 150)
        self.ent_ey_list = self._labeled_entry(r1, "کیس‌های زلزله Y (با کاما):", "EY", 150)
        self.ent_ev_fac = self._labeled_entry(r1, "Ev (0.2*SDS):", "0.20", 65)

        r2 = ctk.CTkFrame(cfg_card, fg_color="transparent")
        r2.pack(fill="x", padx=10, pady=(4, 8))
        self.ent_om_x = self._labeled_entry(r2, "Ω0x:", "3.0", 55)
        self.ent_om_y = self._labeled_entry(r2, "Ω0y:", "3.0", 55)
        self.ent_rh_x = self._labeled_entry(r2, "ρx:", "1.0", 55)
        self.ent_rh_y = self._labeled_entry(r2, "ρy:", "1.0", 55)
        self.var_overwrite_cb = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(r2, text="بازنویسی ترکیب‌های همنام", variable=self.var_overwrite_cb, font=(FONT_FAMILY, 10)).pack(side="right", padx=10)

        act_bar = ctk.CTkFrame(self.t_cmb, fg_color="transparent")
        act_bar.grid(row=1, column=0, sticky="ew", padx=6, pady=2)
        ctk.CTkButton(
            act_bar, text="تولید پیش‌نمایش ترکیب‌بارهای مبحث ۶", font=(FONT_FAMILY, 11, "bold"),
            height=34, command=self._preview_inbc6_combos
        ).pack(side="right", padx=4)
        ctk.CTkButton(
            act_bar, text="تزریق مستقیم ترکیب‌بارها به ETABS", font=(FONT_FAMILY, 11, "bold"),
            height=34, fg_color="#2D6A4F", hover_color="#1B4332", command=self._inject_combos_to_etabs
        ).pack(side="left", padx=4)

        self.txt_combo_preview = ctk.CTkTextbox(self.t_cmb, font=("Consolas", 11))
        self.txt_combo_preview.grid(row=2, column=0, sticky="nsew", padx=6, pady=(4, 6))

    def _labeled_entry(self, parent, lbl: str, default: str, width: int) -> ctk.CTkEntry:
        ctk.CTkLabel(parent, text=lbl, font=(FONT_FAMILY, 10)).pack(side="right", padx=(10, 3))
        e = ctk.CTkEntry(parent, width=width, height=28, font=("Consolas", 11))
        e.insert(0, default)
        e.pack(side="right", padx=(0, 4))
        return e

    def _preview_inbc6_combos(self) -> None:
        lm = self.app.app_state.config.load_mapping
        dead = lm.dead_cases or ["DL", "SDL"]
        lfull = lm.live_full_cases or ["LL1.0"]
        lred = lm.live_reduced_cases or ["LL0.5"]
        snow = lm.snow_cases
        ex_cases = [x.strip() for x in self.ent_ex_list.get().split(",") if x.strip()]
        ey_cases = [x.strip() for x in self.ent_ey_list.get().split(",") if x.strip()]

        try:
            combos = EtabsInjector.preview_inbc6_combos(
                dead=dead, live_full=lfull, live_red=lred, snow=snow,
                ex_cases=ex_cases, ey_cases=ey_cases,
                omega_x=float(self.ent_om_x.get()), omega_y=float(self.ent_om_y.get()),
                rho_x=float(self.ent_rh_x.get()), rho_y=float(self.ent_rh_y.get()),
                sds_ev_factor=float(self.ent_ev_fac.get()),
            )
        except ValueError:
            messagebox.showerror("خطا", "ضرایب Ω0، ρ و Ev باید عدد معتبر باشند.")
            return

        self._preview_combos = combos
        lines = [f"تعداد کل ترکیب‌بارهای تولیدشده: {len(combos)} (شامل ترکیب‌های تشدید Ω0)", "=" * 78]
        for k, items in combos.items():
            expr = " + ".join(f"{sf:+.2f}*{n}" for n, sf in items)
            lines.append(f"{k:20s} = {expr}")
        self.txt_combo_preview.delete("1.0", "end")
        self.txt_combo_preview.insert("1.0", "\n".join(lines))

    def _inject_combos_to_etabs(self) -> None:
        if not self._preview_combos:
            self._preview_inbc6_combos()
        if not self._preview_combos:
            return
        combos_copy = dict(self._preview_combos)
        overwrite = bool(self.var_overwrite_cb.get())

        def _task():
            cl = EtabsClient()
            cl.connect_active(enforce_kn_m=True)
            return EtabsInjector(cl).inject_load_combos(combos_copy, overwrite=overwrite)

        def _done(rep):
            messagebox.showinfo("تزریق ترکیب‌بارها", rep.summary())

        self.app.run_async(_task, on_success=_done, status_text="در حال تزریق ترکیب‌بارهای مبحث ۶ به ETABS...", use_com=True)

    # ==========================================================================
    # زیرتب ۳: کلونر خودکار زیرمدل‌های ۲۸۰۰ (drift / tashdid / ro)
    # ==========================================================================
    def _build_cloner_subtab(self) -> None:
        self.t_cln.grid_columnconfigure(0, weight=1)
        self.t_cln.grid_rowconfigure(2, weight=1)

        top = ctk.CTkFrame(self.t_cln, corner_radius=8)
        top.grid(row=0, column=0, sticky="ew", padx=6, pady=6)

        r1 = ctk.CTkFrame(top, fg_color="transparent")
        r1.pack(fill="x", padx=10, pady=(8, 4))
        self.var_mk_drift = ctk.BooleanVar(value=True)
        self.var_mk_tash = ctk.BooleanVar(value=True)
        self.var_mk_ro = ctk.BooleanVar(value=True)
        self.var_run_ana = ctk.BooleanVar(value=False)

        ctk.CTkCheckBox(r1, text="پوشه drift", variable=self.var_mk_drift, font=(FONT_FAMILY, 11)).pack(side="right", padx=8)
        ctk.CTkCheckBox(r1, text="پوشه tashdid", variable=self.var_mk_tash, font=(FONT_FAMILY, 11)).pack(side="right", padx=8)
        ctk.CTkCheckBox(r1, text="پوشه ro", variable=self.var_mk_ro, font=(FONT_FAMILY, 11)).pack(side="right", padx=8)
        ctk.CTkCheckBox(r1, text="اجرای تحلیل خودکار پس از کپی", variable=self.var_run_ana, font=(FONT_FAMILY, 11)).pack(side="left", padx=8)

        r2 = ctk.CTkFrame(top, fg_color="transparent")
        r2.pack(fill="x", padx=10, pady=(4, 8))
        self.ent_cln_dx = self._labeled_entry(r2, "ضریب Drift X:", "0.75", 60)
        self.ent_cln_dy = self._labeled_entry(r2, "ضریب Drift Y:", "0.75", 60)
        self.ent_cln_ox = self._labeled_entry(r2, "Ω0x:", "3.0", 55)
        self.ent_cln_oy = self._labeled_entry(r2, "Ω0y:", "3.0", 55)
        self.ent_cln_rx = self._labeled_entry(r2, "ρx:", "1.2", 55)
        self.ent_cln_ry = self._labeled_entry(r2, "ρy:", "1.2", 55)

        act = ctk.CTkFrame(self.t_cln, fg_color="transparent")
        act.grid(row=1, column=0, sticky="ew", padx=6, pady=2)
        ctk.CTkButton(
            act, text="۱. خواندن بارهای زلزله و پیش‌نمایش (Dry-Run)", font=(FONT_FAMILY, 11, "bold"),
            height=34, command=self._on_cloner_preview
        ).pack(side="right", padx=4)
        ctk.CTkButton(
            act, text="۲. ساخت واقعی پوشه‌ها و فایل‌های زیرمدل در دیسک", font=(FONT_FAMILY, 11, "bold"),
            height=34, fg_color="#2D6A4F", hover_color="#1B4332", command=self._on_cloner_execute
        ).pack(side="left", padx=4)

        self.txt_cloner_preview = ctk.CTkTextbox(self.t_cln, font=("Consolas", 11))
        self.txt_cloner_preview.grid(row=2, column=0, sticky="nsew", padx=6, pady=(4, 6))

    def _collect_cloner_configs(self) -> Optional[List[SubModelConfig]]:
        try:
            all_cfgs = SeismicModelCloner.build_standard_2800_configs(
                omega_x=float(self.ent_cln_ox.get()),
                omega_y=float(self.ent_cln_oy.get()),
                rho_x=float(self.ent_cln_rx.get()),
                rho_y=float(self.ent_cln_ry.get()),
                drift_scale_x=float(self.ent_cln_dx.get()),
                drift_scale_y=float(self.ent_cln_dy.get()),
                run_analysis=bool(self.var_run_ana.get()),
            )
        except ValueError:
            messagebox.showerror("خطا", "ضرایب زیرمدل‌ها باید عدد معتبر باشند.")
            return None

        enabled = {
            "drift": bool(self.var_mk_drift.get()),
            "tashdid": bool(self.var_mk_tash.get()),
            "ro": bool(self.var_mk_ro.get()),
        }
        return [c for c in all_cfgs if enabled.get(c.folder_name, False)]

    def _on_cloner_preview(self) -> None:
        cfgs = self._collect_cloner_configs()
        if not cfgs:
            return

        def _task():
            cl = EtabsClient()
            cl.connect_active(enforce_kn_m=True)
            cloner = SeismicModelCloner(cl)
            loads = cloner.inspect_seismic_loads()
            plan = cloner.preview_clone_plan(cfgs)
            return loads, plan

        def _done(res):
            loads, plan = res
            self._seismic_loads = loads
            # پر کردن خودکار نام کیس‌های زلزله در زیرتب ترکیب‌بارها
            exs = [ld.name for ld in loads if ld.direction == "X"]
            eys = [ld.name for ld in loads if ld.direction == "Y"]
            if exs:
                self.ent_ex_list.delete(0, "end")
                self.ent_ex_list.insert(0, ", ".join(exs[:2]))
            if eys:
                self.ent_ey_list.delete(0, "end")
                self.ent_ey_list.insert(0, ", ".join(eys[:2]))

            lines = ["--- بارهای زلزله شناسایی‌شده در مدل باز ---"]
            for ld in loads:
                lines.append(f"  {ld.name:14s} | {ld.kind:18s} | dir={ld.direction} | val={ld.current_value:.5f} | k={ld.k_exponent:.3f}")
            lines.append("\n--- پیش‌نمایش تغییرات (Dry-Run؛ بدون تغییر در دیسک) ---")
            for sub_name, pl_lines in plan.items():
                lines.append(f"\n[{sub_name}/] ({len(pl_lines)} بار):")
                for ln in pl_lines:
                    lines.append(f"  • {ln}")

            self.txt_cloner_preview.delete("1.0", "end")
            self.txt_cloner_preview.insert("1.0", "\n".join(lines))

        self.app.run_async(_task, on_success=_done, status_text="در حال خواندن ضرایب زلزله از ETABS...", use_com=True)

    def _on_cloner_execute(self) -> None:
        cfgs = self._collect_cloner_configs()
        if not cfgs:
            return
        if not messagebox.askyesno("تأیید ساخت زیرمدل‌ها", f"تعداد {len(cfgs)} زیرمدل کنار فایل اصلی ETABS کپی و تنظیم شوند؟"):
            return

        def _task():
            cl = EtabsClient()
            cl.connect_active(enforce_kn_m=True)
            return SeismicModelCloner(cl).create_submodels(cfgs)

        def _done(results):
            msg = "\n".join(f"✔ {r.submodel_type}: {r.output_edb_path}" for r in results)
            messagebox.showinfo("زیرمدل‌ها ساخته شدند", msg)

        self.app.run_async(_task, on_success=_done, status_text="در حال ساخت زیرمدل‌های ۲۸۰۰ در پس‌زمینه...", use_com=True)
