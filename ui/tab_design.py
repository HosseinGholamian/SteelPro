# -*- coding: utf-8 -*-
"""
ui/tab_design.py
تب ۳: تنظیمات طراحی و محدودیت موجودی بازار (پیچ/ورق) + اجرای تیپ‌بندی خودکار + ادغام دستی تیپ‌ها + شماتیک زنده ۲بعدی
"""

from __future__ import annotations

from tkinter import messagebox
from typing import Dict, List, Optional

import customtkinter as ctk
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg

from config.catalogs import BOLT_ORDER, STANDARD_PLATE_THICKNESS_MM
from grouping.typifier import ConnectionTypeGroup, ConnectionTypifier, TypificationSummary
from ui.preview_canvas import draw_connection_schematic


FONT_FAMILY = "Tahoma"
CONN_OPTIONS = ["RBS", "BFP", "WFP", "TREE_SPLICE"]
DUC_OPTIONS = ["SMF", "IMF"]


class TabDesign(ctk.CTkFrame):
    """تب طراحی و تیپ‌بندی اتصالات تیر به ستون با پیش‌نمایش زنده شماتیک."""

    def __init__(self, master, app) -> None:
        super().__init__(master, fg_color="transparent")
        self.app = app

        self._bolt_vars: Dict[str, ctk.BooleanVar] = {}
        self._merge_vars: Dict[str, ctk.BooleanVar] = {}
        self._selected_type_id: Optional[str] = None
        self._mpl_canvas: Optional[FigureCanvasTkAgg] = None

        self._build_ui()

    def _build_ui(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        # ======================================================================
        # ۱. کارت تنظیمات طراحی، موجودی بازار و دکمه اجرا
        # ======================================================================
        cfg_card = ctk.CTkFrame(self, corner_radius=8)
        cfg_card.grid(row=0, column=0, sticky="ew", padx=8, pady=(8, 6))

        p = self.app.app_state.config.design

        # ردیف اول: نوع اتصال و شکل‌پذیری X و Y + مصالح/جوش/پیچ
        r1 = ctk.CTkFrame(cfg_card, fg_color="transparent")
        r1.pack(fill="x", padx=10, pady=(8, 4))

        self.opt_cx = self._labeled_opt(r1, "اتصال X:", CONN_OPTIONS, p.conn_type_x, 120)
        self.opt_dx = self._labeled_opt(r1, "شکل‌پذیری X:", DUC_OPTIONS, p.ductility_x, 72)
        self.opt_cy = self._labeled_opt(r1, "اتصال Y:", CONN_OPTIONS, p.conn_type_y, 120)
        self.opt_dy = self._labeled_opt(r1, "شکل‌پذیری Y:", DUC_OPTIONS, p.ductility_y, 72)
        self.opt_bgrade = self._labeled_opt(r1, "گرید پیچ:", ["10.9", "8.8", "A490", "A325"], p.bolt_grade, 78)
        self.opt_weld = self._labeled_opt(r1, "الکترود:", ["E70", "E60", "E80"], p.weld_electrode, 72)

        # ردیف دوم: محدودیت پیچ‌های مجاز بازار + ضخامت ورق‌های موجود + تنظیمات تیپ‌بندی
        r2 = ctk.CTkFrame(cfg_card, fg_color="transparent")
        r2.pack(fill="x", padx=10, pady=4)

        ctk.CTkLabel(r2, text="پیچ‌های مجاز بازار:", font=(FONT_FAMILY, 10, "bold")).pack(side="right", padx=(4, 6))
        allowed_set = set(p.allowed_bolts)
        for bname in BOLT_ORDER:
            bv = ctk.BooleanVar(value=(bname in allowed_set))
            self._bolt_vars[bname] = bv
            ctk.CTkCheckBox(r2, text=bname, variable=bv, width=54, font=("Consolas", 10)).pack(side="right", padx=2)

        self.ent_plates = ctk.CTkEntry(r2, width=250, height=26, font=("Consolas", 10))
        self.ent_plates.insert(0, ",".join(str(int(x)) for x in p.available_plate_thicknesses_mm))
        self.ent_plates.pack(side="left", padx=4)
        ctk.CTkLabel(r2, text="ضخامت ورق‌های موجود (mm):", font=(FONT_FAMILY, 10)).pack(side="left", padx=(6, 2))

        # ردیف سوم: کنترل تیپ‌بندی، محدودکننده مدل‌های سنگین و دکمه‌های اجرا
        r3 = ctk.CTkFrame(cfg_card, fg_color="transparent")
        r3.pack(fill="x", padx=10, pady=(4, 8))

        self.var_typify = ctk.BooleanVar(value=p.enable_typification)
        ctk.CTkCheckBox(r3, text="تیپ‌بندی خودکار", variable=self.var_typify, font=(FONT_FAMILY, 11)).pack(side="right", padx=6)

        ctk.CTkLabel(r3, text="حداکثر تیپ/مقطع:", font=(FONT_FAMILY, 10)).pack(side="right", padx=(8, 2))
        self.ent_max_types = ctk.CTkEntry(r3, width=42, height=26, font=("Consolas", 11))
        self.ent_max_types.insert(0, str(p.max_types_per_group))
        self.ent_max_types.pack(side="right", padx=2)

        ctk.CTkLabel(r3, text="تلرانس ادغام (%):", font=(FONT_FAMILY, 10)).pack(side="right", padx=(8, 2))
        self.ent_tol_pct = ctk.CTkEntry(r3, width=46, height=26, font=("Consolas", 11))
        self.ent_tol_pct.insert(0, str(int(p.force_ratio_merge_tol * 100)))
        self.ent_tol_pct.pack(side="right", padx=2)

        ctk.CTkLabel(r3, text="سقف تیر (0=همه):", font=(FONT_FAMILY, 10)).pack(side="right", padx=(10, 2))
        self.ent_beam_limit = ctk.CTkEntry(r3, width=54, height=26, font=("Consolas", 11))
        self.ent_beam_limit.insert(0, "0")
        self.ent_beam_limit.pack(side="right", padx=2)

        ctk.CTkButton(
            r3, text="▶ اجرای طراحی و تیپ‌بندی اتصالات", font=(FONT_FAMILY, 12, "bold"),
            height=34, fg_color="#2D6A4F", hover_color="#1B4332", command=self._on_run_design
        ).pack(side="left", padx=4)

        ctk.CTkButton(
            r3, text="ادغام دستی تیپ‌های تیک‌خورده (Merge)", font=(FONT_FAMILY, 11, "bold"),
            height=34, fg_color="#1D3557", hover_color="#14213D", command=self._on_merge_selected
        ).pack(side="left", padx=4)

        # ======================================================================
        # ۲. بخش اصلی دو ستونه: لیست تیپ‌ها (چپ) + شماتیک ۲بعدی و ریز کنترل‌ها (راست)
        # ======================================================================
        body = ctk.CTkFrame(self, fg_color="transparent")
        body.grid(row=1, column=0, sticky="nsew", padx=8, pady=(0, 8))
        body.grid_columnconfigure(0, weight=5)
        body.grid_columnconfigure(1, weight=5)
        body.grid_rowconfigure(0, weight=1)

        # ستون چپ: لیست تیپ‌ها
        left = ctk.CTkFrame(body, corner_radius=8)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        left.grid_columnconfigure(0, weight=1)
        left.grid_rowconfigure(1, weight=1)

        self.lbl_types_hdr = ctk.CTkLabel(
            left, text="لیست تیپ‌های طراحی‌شده (برای مشاهده شماتیک روی هر تیپ کلیک کنید):",
            font=(FONT_FAMILY, 11, "bold")
        )
        self.lbl_types_hdr.grid(row=0, column=0, sticky="e", padx=10, pady=(8, 4))

        self.types_scroll = ctk.CTkScrollableFrame(left)
        self.types_scroll.grid(row=1, column=0, sticky="nsew", padx=6, pady=(0, 6))

        # ستون راست: شماتیک ۲بعدی + جدول کنترل‌های تیپ انتخابی
        right = ctk.CTkFrame(body, corner_radius=8)
        right.grid(row=0, column=1, sticky="nsew")
        right.grid_columnconfigure(0, weight=1)
        right.grid_rowconfigure(0, weight=3)
        right.grid_rowconfigure(1, weight=2)

        self.schematic_host = ctk.CTkFrame(right, fg_color="white", corner_radius=6)
        self.schematic_host.grid(row=0, column=0, sticky="nsew", padx=8, pady=(8, 4))
        ctk.CTkLabel(
            self.schematic_host, text="پس از اجرای طراحی، شماتیک ۲بعدی تیپ انتخابی اینجا نمایش داده می‌شود.",
            font=(FONT_FAMILY, 11), text_color="gray40"
        ).pack(expand=True)

        self.txt_type_details = ctk.CTkTextbox(right, font=("Consolas", 10), wrap="word")
        self.txt_type_details.grid(row=1, column=0, sticky="nsew", padx=8, pady=(4, 8))

    def _labeled_opt(self, parent, lbl: str, vals: List[str], default: str, width: int) -> ctk.CTkOptionMenu:
        ctk.CTkLabel(parent, text=lbl, font=(FONT_FAMILY, 10)).pack(side="right", padx=(8, 2))
        opt = ctk.CTkOptionMenu(parent, values=vals, width=width, height=26, font=("Consolas", 10))
        opt.set(default if default in vals else vals[0])
        opt.pack(side="right", padx=2)
        return opt

    def _sync_params_from_ui(self) -> bool:
        p = self.app.app_state.config.design
        p.conn_type_x = self.opt_cx.get()
        p.ductility_x = self.opt_dx.get()
        p.conn_type_y = self.opt_cy.get()
        p.ductility_y = self.opt_dy.get()
        p.bolt_grade = self.opt_bgrade.get()
        p.weld_electrode = self.opt_weld.get()
        p.enable_typification = bool(self.var_typify.get())

        sel_bolts = [b for b, v in self._bolt_vars.items() if v.get()]
        if not sel_bolts:
            messagebox.showerror("خطا", "حداقل یک سایز پیچ مجاز را انتخاب کنید.")
            return False
        p.allowed_bolts = sel_bolts

        try:
            plates = [float(x.strip()) for x in self.ent_plates.get().split(",") if x.strip()]
            p.available_plate_thicknesses_mm = sorted(set(plates)) if plates else list(STANDARD_PLATE_THICKNESS_MM)
            p.max_types_per_group = max(1, int(self.ent_max_types.get()))
            p.force_ratio_merge_tol = max(0.0, float(self.ent_tol_pct.get()) / 100.0)
        except ValueError:
            messagebox.showerror("ورودی نامعتبر", "ضخامت ورق‌ها، حداکثر تیپ و تلرانس باید عدد معتبر باشند.")
            return False
        return True

    def _on_run_design(self) -> None:
        snap = self.app.app_state.snapshot
        if snap is None:
            messagebox.showwarning("بدون مدل", "ابتدا در تب ۱ به ETABS متصل شوید یا یک Snapshot آفلاین بارگذاری کنید.")
            return
        if not self._sync_params_from_ui():
            return

        try:
            limit_n = int(self.ent_beam_limit.get().strip() or "0")
        except ValueError:
            limit_n = 0

        beam_filter: Optional[List[str]] = None
        if limit_n > 0:
            beam_filter = [
                b.name for b in snap.beams.values()
                if b.pin_status == "Fixed" and b.direction in ("X", "Y") and b.section and b.section.is_valid_geometry
            ][:limit_n]

        def _task() -> TypificationSummary:
            return ConnectionTypifier(self.app.app_state.config).run(snap, beam_filter=beam_filter)

        def _done(summary: TypificationSummary) -> None:
            self.app.app_state.typ_summary = summary
            self._render_types_list()
            if summary.types:
                self._select_type(summary.types[0])
            self.app.notify_design_updated()

        self.app.run_async(_task, on_success=_done, status_text="در حال طراحی و تیپ‌بندی اتصالات...", use_com=False)

    def _render_types_list(self) -> None:
        for w in self.types_scroll.winfo_children():
            w.destroy()
        self._merge_vars.clear()

        summary: Optional[TypificationSummary] = self.app.app_state.typ_summary
        if summary is None or not summary.types:
            self.lbl_types_hdr.configure(text="لیست تیپ‌های طراحی‌شده: موردی وجود ندارد.")
            return

        self.lbl_types_hdr.configure(
            text=f"تیپ‌های نهایی: {summary.total_types_created} تیپ از {summary.total_beams_designed} تیر (کاهش {summary.reduction_ratio_pct:.1f}%)"
        )

        for grp in summary.types:
            r = grp.design_result
            if r is None:
                continue
            row = ctk.CTkFrame(self.types_scroll, height=36, corner_radius=6)
            row.pack(fill="x", pady=2, padx=2)

            mv = ctk.BooleanVar(value=False)
            self._merge_vars[grp.type_id] = mv
            ctk.CTkCheckBox(row, text="", variable=mv, width=22).pack(side="left", padx=(6, 2))

            status_col = "#2D6A4F" if r.all_checks_ok else "#9B2226"
            status_txt = "PASS" if r.all_checks_ok else "CHECK"
            ctk.CTkLabel(
                row, text=status_txt, width=48, corner_radius=4,
                fg_color=status_col, text_color="white", font=("Consolas", 9, "bold")
            ).pack(side="left", padx=4, pady=5)

            lbl_txt = (
                f"{grp.type_id:8s} | {grp.conn_type:11s} | {grp.beam_section:12s} | "
                f"Qty:{grp.member_count:<3d} | DCR:{r.max_dcr:.2f}"
            )
            ctk.CTkButton(
                row, text=lbl_txt, anchor="w", font=("Consolas", 10),
                fg_color="transparent", text_color=("gray10", "gray90"),
                hover_color=("gray80", "gray28"),
                command=lambda g=grp: self._select_type(g),
            ).pack(side="left", fill="x", expand=True, padx=2)

    def _select_type(self, grp: ConnectionTypeGroup) -> None:
        self._selected_type_id = grp.type_id
        r = grp.design_result
        if r is None:
            return

        # رسم شماتیک ۲بعدی زنده
        for w in self.schematic_host.winfo_children():
            w.destroy()
        snap = self.app.app_state.snapshot
        b_sec = snap.sections.get(grp.beam_section) if snap else None
        fig = draw_connection_schematic(r, beam_sec=b_sec, figsize=(6.2, 3.4))
        self._mpl_canvas = FigureCanvasTkAgg(fig, master=self.schematic_host)
        self._mpl_canvas.draw()
        self._mpl_canvas.get_tk_widget().pack(fill="both", expand=True)

        # چاپ ریز کنترل‌ها و جزئیات در باکس پایین
        lines = [
            f"=== {grp.type_id} | {grp.conn_type} ({grp.ductility}) | {grp.beam_section} | {grp.member_count} عضو ===",
            f"عضو حاکم: {grp.governing_beam_tag} | L_min={grp.min_length_real_m:.2f}m | sh={r.sh_m*1000:.0f}mm",
            f"نیروها: Mf={r.demands.get('Mf_kNm',0):.1f} kN·m | Vf={r.demands.get('Vf_kN',0):.1f} kN | qu={r.demands.get('qu_kN_m',0):.2f} kN/m",
            "-" * 72,
            "کنترل‌های آیین‌نامه‌ای:",
        ]
        for c in r.checks:
            mark = "OK" if c.is_ok else "NG"
            lines.append(f"  [{mark}] {c.name:34s} | {c.demand:8.2f} / {c.capacity:8.2f} {c.unit:7s} | DCR={c.dcr:.3f}")
        if r.warnings:
            lines.append("-" * 72)
            lines.append("هشدارها:")
            for w in r.warnings:
                lines.append(f"  ! {w}")

        self.txt_type_details.delete("1.0", "end")
        self.txt_type_details.insert("1.0", "\n".join(lines))

    def _on_merge_selected(self) -> None:
        summary: Optional[TypificationSummary] = self.app.app_state.typ_summary
        snap = self.app.app_state.snapshot
        if summary is None or snap is None:
            return
        ids = [tid for tid, v in self._merge_vars.items() if v.get()]
        if len(ids) < 2:
            messagebox.showwarning("انتخاب ناکافی", "برای ادغام دستی، تیک حداقل ۲ تیپ هم‌مقطع و هم‌اتصال را بزنید.")
            return
        try:
            merged = ConnectionTypifier(self.app.app_state.config).merge_types(summary, ids, snap)
            self._render_types_list()
            self._select_type(merged)
            self.app.notify_design_updated()
            messagebox.showinfo("ادغام موفق", f"تیپ‌های {ids} با موفقیت در تیپ '{merged.type_id}' ادغام شدند.")
        except Exception as exc:
            messagebox.showerror("خطای ادغام", str(exc))

    def on_config_loaded(self) -> None:
        p = self.app.app_state.config.design
        self.opt_cx.set(p.conn_type_x)
        self.opt_dx.set(p.ductility_x)
        self.opt_cy.set(p.conn_type_y)
        self.opt_dy.set(p.ductility_y)
        self.opt_bgrade.set(p.bolt_grade)
        self.opt_weld.set(p.weld_electrode)