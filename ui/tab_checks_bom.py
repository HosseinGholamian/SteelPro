# -*- coding: utf-8 -*-
"""
ui/tab_checks_bom.py
تب ۴:
  - اجرای یکباره کنترل‌های چشمه اتصال (Panel Zone)، ستون قوی (SCWB)، سخت‌کننده جان تیر و مهاربند (EBF/CBF)
  - تولید لیستوفر (BOM) و بهینه‌سازی چیدمان شیت (2D Nesting) با نمایشگر تعاملی نقشه برش ۲بعدی
  - خروجی یک‌کلیکه Excel جامع (۷شیتی) و دفترچه محاسبات Word (با شماتیک‌های ۲بعدی)
"""

from __future__ import annotations

from pathlib import Path
from tkinter import filedialog, messagebox
from typing import List, Optional

import customtkinter as ctk
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg

from design.beam_stiffeners import analyze_beam_stiffeners_all
from design.bracing import design_gusset_plate, detect_braced_bays
from design.panel_zone import design_panel_zone_all_joints
from design.scwb import check_scwb_all_joints
from grouping.nesting_optimizer import NestingOptimizer, ProjectBOMReport, SheetLayout
from reports.excel_exporter import export_full_excel_report
from reports.word_exporter import export_calculation_book_docx
from ui.preview_canvas import draw_sheet_nesting_layout


FONT_FAMILY = "Tahoma"


class TabChecksBOM(ctk.CTkFrame):
    """تب کنترل‌های ستون/سخت‌کننده/مهاربند، نقشه برش ۲بعدی BOM و خروجی گزارش‌ها."""

    def __init__(self, master, app) -> None:
        super().__init__(master, fg_color="transparent")
        self.app = app
        self._mpl_canvas: Optional[FigureCanvasTkAgg] = None
        self._current_sheets: List[SheetLayout] = []

        self._build_ui()

    def _build_ui(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        # ======================================================================
        # ۱. نوار ابزار بالایی: اجرای کنترل‌ها + تنظیم شیت + خروجی Excel و Word
        # ======================================================================
        top = ctk.CTkFrame(self, corner_radius=8)
        top.grid(row=0, column=0, sticky="ew", padx=8, pady=(8, 6))

        r1 = ctk.CTkFrame(top, fg_color="transparent")
        r1.pack(fill="x", padx=10, pady=(8, 4))

        ctk.CTkButton(
            r1, text="▶ اجرای کنترل چشمه اتصال، SCWB، سخت‌کننده و مهاربند",
            font=(FONT_FAMILY, 11, "bold"), height=34, command=self._on_run_checks
        ).pack(side="right", padx=4)

        ctk.CTkButton(
            r1, text="▶ تولید BOM و چیدمان ۲بعدی شیت (Nesting)",
            font=(FONT_FAMILY, 11, "bold"), height=34, fg_color="#1D3557", hover_color="#14213D",
            command=self._on_run_bom
        ).pack(side="right", padx=4)

        ctk.CTkButton(
            r1, text="خروجی Excel جامع (.xlsx)", font=(FONT_FAMILY, 11, "bold"),
            height=34, fg_color="#2D6A4F", hover_color="#1B4332", command=self._on_export_excel
        ).pack(side="left", padx=4)

        ctk.CTkButton(
            r1, text="دفترچه محاسبات Word (.docx)", font=(FONT_FAMILY, 11, "bold"),
            height=34, fg_color="#7F4F24", hover_color="#582F0E", command=self._on_export_word
        ).pack(side="left", padx=4)

        r2 = ctk.CTkFrame(top, fg_color="transparent")
        r2.pack(fill="x", padx=10, pady=(2, 8))

        p = self.app.app_state.config.design
        self.opt_sheet_size = ctk.CTkOptionMenu(
            r2, values=["6000x1500", "6000x2000", "12000x2000"], width=120, height=26, font=("Consolas", 10)
        )
        self.opt_sheet_size.set(f"{int(p.sheet_length_mm)}x{int(p.sheet_width_mm)}")
        self.opt_sheet_size.pack(side="right", padx=4)
        ctk.CTkLabel(r2, text="ابعاد شیت ورق کارگاه (mm):", font=(FONT_FAMILY, 10)).pack(side="right", padx=(8, 2))

        self.var_pz_modeled = ctk.BooleanVar(value=p.panel_zone_modeled)
        ctk.CTkCheckBox(
            r2, text="چشمه اتصال در مدل لحاظ شده (Panel Zone Modeled)",
            variable=self.var_pz_modeled, font=(FONT_FAMILY, 10)
        ).pack(side="right", padx=12)

        self.var_word_imgs = ctk.BooleanVar(value=True)
        ctk.CTkCheckBox(
            r2, text="درج شماتیک‌های ۲بعدی در فایل Word",
            variable=self.var_word_imgs, font=(FONT_FAMILY, 10)
        ).pack(side="left", padx=8)

        # ======================================================================
        # ۲. زیرتب‌های نتایج و نمایشگر نقشه برش ۲بعدی
        # ======================================================================
        self.res_tabs = ctk.CTkTabview(self)
        self.res_tabs.grid(row=1, column=0, sticky="nsew", padx=8, pady=(0, 8))

        self.t_pz = self.res_tabs.add("چشمه اتصال و SCWB")
        self.t_stiff = self.res_tabs.add("سخت‌کننده تیر و مهاربند")
        self.t_bom = self.res_tabs.add("لیستوفر (BOM) و نقشه برش ۲بعدی شیت")

        # زیرتب ۱: چشمه اتصال و SCWB
        self.txt_pz_scwb = ctk.CTkTextbox(self.t_pz, font=("Consolas", 10), wrap="none")
        self.txt_pz_scwb.pack(fill="both", expand=True, padx=6, pady=6)

        # زیرتب ۲: سخت‌کننده تیر و مهاربند
        self.txt_stiff_brace = ctk.CTkTextbox(self.t_stiff, font=("Consolas", 10), wrap="none")
        self.txt_stiff_brace.pack(fill="both", expand=True, padx=6, pady=6)

        # زیرتب ۳: BOM + نمایشگر تعاملی نقشه برش ۲بعدی شیت
        self.t_bom.grid_columnconfigure(0, weight=1)
        self.t_bom.grid_rowconfigure(1, weight=3)
        self.t_bom.grid_rowconfigure(2, weight=2)

        sel_bar = ctk.CTkFrame(self.t_bom, fg_color="transparent")
        sel_bar.grid(row=0, column=0, sticky="ew", padx=6, pady=(4, 2))

        ctk.CTkLabel(sel_bar, text="انتخاب ضخامت ورق:", font=(FONT_FAMILY, 10, "bold")).pack(side="right", padx=4)
        self.opt_bom_thick = ctk.CTkOptionMenu(
            sel_bar, values=["-"], width=110, height=26, font=("Consolas", 10),
            command=self._on_thickness_selected
        )
        self.opt_bom_thick.pack(side="right", padx=4)

        ctk.CTkLabel(sel_bar, text="شماره شیت:", font=(FONT_FAMILY, 10, "bold")).pack(side="right", padx=(10, 4))
        self.opt_bom_sheet = ctk.CTkOptionMenu(
            sel_bar, values=["-"], width=110, height=26, font=("Consolas", 10),
            command=self._on_sheet_selected
        )
        self.opt_bom_sheet.pack(side="right", padx=4)

        self.lbl_bom_summary = ctk.CTkLabel(sel_bar, text="", font=(FONT_FAMILY, 11, "bold"), text_color=("#1B4332", "#74C69D"))
        self.lbl_bom_summary.pack(side="left", padx=8)

        self.cutmap_host = ctk.CTkFrame(self.t_bom, fg_color="white", corner_radius=6)
        self.cutmap_host.grid(row=1, column=0, sticky="nsew", padx=6, pady=4)
        ctk.CTkLabel(
            self.cutmap_host, text="پس از اجرای BOM، نقشه برش ۲بعدی هر شیت اینجا نمایش داده می‌شود.",
            font=(FONT_FAMILY, 11), text_color="gray40"
        ).pack(expand=True)

        self.txt_bom_report = ctk.CTkTextbox(self.t_bom, font=("Consolas", 10), wrap="word")
        self.txt_bom_report.grid(row=2, column=0, sticky="nsew", padx=6, pady=(2, 6))

    # ==========================================================================
    # اجرای کنترل‌ها (Panel Zone + SCWB + Beam Stiffeners + Bracing)
    # ==========================================================================
    def _on_run_checks(self) -> None:
        snap = self.app.app_state.snapshot
        if snap is None:
            messagebox.showwarning("بدون مدل", "ابتدا در تب ۱ مدل را استخراج یا بارگذاری کنید.")
            return

        params = self.app.app_state.config.design
        params.panel_zone_modeled = bool(self.var_pz_modeled.get())
        typ_sum = self.app.app_state.typ_summary
        conn_map = typ_sum.beam_results if typ_sum else None

        def _task():
            pz = design_panel_zone_all_joints(snap, params, conn_map)
            scwb = check_scwb_all_joints(snap, params, conn_map)
            b_filter = list(conn_map.keys()) if conn_map else None
            stiff = analyze_beam_stiffeners_all(snap, params, conn_map, beam_filter=b_filter)
            braced_nodes = detect_braced_bays(snap)
            gussets = []
            for br in list(snap.braces.values())[:25]:
                if br.section and br.section.area > 0:
                    try:
                        gussets.append(design_gusset_plate(br, params))
                    except Exception:
                        pass
            return pz, scwb, stiff, braced_nodes, gussets

        def _done(res):
            pz, scwb, stiff, braced_nodes, gussets = res
            self.app.app_state.pz_results = pz
            self.app.app_state.scwb_results = scwb
            self.app.app_state.stiffener_results = stiff

            # نمایش خلاصه چشمه اتصال و SCWB
            n_dp = sum(1 for j in pz if j.max_t_doubler_x_mm > 0 or j.max_t_doubler_y_mm > 0)
            n_cp = sum(1 for j in pz if j.max_t_continuity_mm > 0)
            n_sc_ok = sum(1 for s in scwb if s.overall_ok)

            lines = [
                f"=== چشمه اتصال ({len(pz)} گره): نیاز به ورق مضاعف={n_dp} | نیاز به ورق پیوستگی={n_cp} ===",
                f"=== ستون قوی SCWB ({len(scwb)} گره): قبول={n_sc_ok} | ردشده={len(scwb) - n_sc_ok} ===",
                "=" * 92,
                f"{'Joint':7s} | {'Story':11s} | {'Bottom Col':16s} | {'DP X/Y(mm)':10s} | {'CP(mm)':6s} | {'SCWB X':7s} | {'SCWB Y':7s} | {'Status'}",
                "-" * 92,
            ]
            sc_by_j = {s.joint_name: s for s in scwb}
            for j in pz[:250]:
                s = sc_by_j.get(j.joint_name)
                rx = f"{s.dir_x.ratio:.2f}" if (s and s.dir_x and s.dir_x.ratio is not None) else "-"
                ry = f"{s.dir_y.ratio:.2f}" if (s and s.dir_y and s.dir_y.ratio is not None) else "-"
                ok_s = ("OK" if s.overall_ok else "NG") if s else "-"
                lines.append(
                    f"{j.joint_name:7s} | {j.story:11s} | {j.bottom_col_section:16s} | "
                    f"{j.max_t_doubler_x_mm:4.0f}/{j.max_t_doubler_y_mm:<5.0f} | {j.max_t_continuity_mm:6.0f} | "
                    f"{rx:7s} | {ry:7s} | {ok_s}"
                )
            self.txt_pz_scwb.delete("1.0", "end")
            self.txt_pz_scwb.insert("1.0", "\n".join(lines))

            # نمایش خلاصه سخت‌کننده‌های تیر و مهاربندها
            st_need = [r for r in stiff if r.recommendation != "NONE"]
            slines = [
                f"=== اسکن تقویت جان تیرها ({len(stiff)} تیر): نیازمند سخت‌کننده یا ورق مضاعف = {len(st_need)} ===",
            ]
            for r in st_need[:80]:
                slines.append(
                    f"  {r.story:10s} | {r.beam_label:6s} ({r.beam_section}) | {r.recommendation} | "
                    f"stiff={r.stiffener_width_mm:.0f}x{r.stiffener_thickness_mm:.0f}@{r.stiffener_spacing_mm:.0f} | "
                    f"doubler={r.doubler_sides}x{r.doubler_thickness_each_mm:.0f}mm"
                )
            slines.append("\n" + "=" * 92)
            slines.append(f"=== مهاربندها ({len(snap.braces)} مهاربند) | گره‌های میانی مهاربند-تیر (EBF/Chevron): {len(braced_nodes)} ===")
            for bn in braced_nodes[:40]:
                slines.append(f"  {bn.story:10s} | {bn.beam_label:6s} ({bn.beam_section}) | {bn.pattern_type} | braces={bn.brace_names}")
            if gussets:
                slines.append("\n--- نمونه طراحی ورق گاست مهاربندها ---")
                for g in gussets[:25]:
                    slines.append(
                        f"  {g.story:10s} | {g.brace_label:6s} ({g.brace_section:14s}) | Tu={g.t_demand_kN:6.0f} kN | "
                        f"Weld {g.weld_lines}x L={g.weld_length_mm:.0f} (aw={g.weld_aw_mm:.0f}) | "
                        f"Gusset t={g.gusset_thickness_mm:.0f}mm (2t={g.hinge_clearance_2t_mm:.0f}) | OK={g.is_ok}"
                    )
            self.txt_stiff_brace.delete("1.0", "end")
            self.txt_stiff_brace.insert("1.0", "\n".join(slines))

        self.app.run_async(_task, on_success=_done, status_text="در حال اجرای کنترل‌های چشمه اتصال، SCWB، سخت‌کننده و مهاربند...", use_com=False)

    # ==========================================================================
    # اجرای BOM و چیدمان ۲بعدی شیت (2D Nesting)
    # ==========================================================================
    def _on_run_bom(self) -> None:
        typ_sum = self.app.app_state.typ_summary
        pz_res = self.app.app_state.pz_results
        snap = self.app.app_state.snapshot
        if typ_sum is None and not pz_res:
            messagebox.showwarning("بدون داده طراحی", "ابتدا در تب ۳ طراحی/تیپ‌بندی یا در همین تب کنترل چشمه اتصال را اجرا کنید.")
            return

        sh_l, sh_w = [float(x) for x in self.opt_sheet_size.get().split("x")]
        params = self.app.app_state.config.design
        params.sheet_length_mm = sh_l
        params.sheet_width_mm = sh_w

        def _task() -> ProjectBOMReport:
            return NestingOptimizer(params).run(typ_summary=typ_sum, pz_results=pz_res, snap=snap)

        def _done(bom: ProjectBOMReport) -> None:
            self.app.app_state.bom_report = bom
            self.lbl_bom_summary.configure(
                text=f"کل شیت: {bom.total_sheets} | خالص: {bom.total_net_plate_kg:,.0f} kg | خرید: {bom.total_gross_plate_kg:,.0f} kg | پرت کل: {bom.overall_waste_pct:.1f}%"
            )

            thick_labels = [f"{n.thickness_mm:.0f} mm" for n in bom.nesting_by_thickness if n.sheets]
            if thick_labels:
                self.opt_bom_thick.configure(values=thick_labels)
                self.opt_bom_thick.set(thick_labels[0])
                self._on_thickness_selected(thick_labels[0])

            lines = [
                f"{'ضخامت':8s} | {'قطعات':6s} | {'شیت':4s} | {'خالص(kg)':10s} | {'خرید(kg)':10s} | {'پرت%':6s} | {'پیشنهاد شیت'}",
                "-" * 92,
            ]
            for n in bom.nesting_by_thickness:
                lines.append(
                    f"{n.thickness_mm:5.0f} mm | {n.total_pieces:6d} | {n.sheets_required:4d} | "
                    f"{n.net_weight_kg:10,.1f} | {n.gross_weight_kg:10,.1f} | {n.waste_pct:5.1f}% | {n.best_alt_sheet_note}"
                )
            lines.append("\n--- پیچ‌ها ---")
            for bk, bq in bom.bolts_summary.items():
                lines.append(f"  {bk:20s}: {bq:,d} عدد")
            if bom.consolidation_suggestions:
                lines.append("\n--- پیشنهادهای هوشمند تجمیع ضخامت برای کاهش پرت ---")
                for s in bom.consolidation_suggestions:
                    lines.append(f"  * {s.note}")

            self.txt_bom_report.delete("1.0", "end")
            self.txt_bom_report.insert("1.0", "\n".join(lines))
            self.res_tabs.set("لیستوفر (BOM) و نقشه برش ۲بعدی شیت")

        self.app.run_async(_task, on_success=_done, status_text="در حال تولید لیستوفر و چیدمان ۲بعدی شیت‌ها...", use_com=False)

    def _on_thickness_selected(self, label: str) -> None:
        bom: Optional[ProjectBOMReport] = self.app.app_state.bom_report
        if bom is None or label == "-":
            return
        t_val = float(label.replace("mm", "").strip())
        match = next((n for n in bom.nesting_by_thickness if abs(n.thickness_mm - t_val) < 0.1), None)
        if not match or not match.sheets:
            return
        self._current_sheets = match.sheets
        sh_labels = [f"Sheet #{s.sheet_index}" for s in match.sheets]
        self.opt_bom_sheet.configure(values=sh_labels)
        self.opt_bom_sheet.set(sh_labels[0])
        self._render_sheet(match.sheets[0])

    def _on_sheet_selected(self, label: str) -> None:
        if not self._current_sheets or "#" not in label:
            return
        idx = int(label.split("#")[-1]) - 1
        if 0 <= idx < len(self._current_sheets):
            self._render_sheet(self._current_sheets[idx])

    def _render_sheet(self, sheet: SheetLayout) -> None:
        for w in self.cutmap_host.winfo_children():
            w.destroy()
        fig = draw_sheet_nesting_layout(sheet, figsize=(7.6, 2.7))
        self._mpl_canvas = FigureCanvasTkAgg(fig, master=self.cutmap_host)
        self._mpl_canvas.draw()
        self._mpl_canvas.get_tk_widget().pack(fill="both", expand=True)

    # ==========================================================================
    # خروجی یک‌کلیکه Excel جامع و دفترچه محاسبات Word
    # ==========================================================================
    def _on_export_excel(self) -> None:
        st = self.app.app_state
        if not any([st.typ_summary, st.pz_results, st.scwb_results, st.bom_report]):
            messagebox.showwarning("بدون خروجی", "ابتدا طراحی یا کنترل‌ها را اجرا کنید.")
            return
        fpath = filedialog.asksaveasfilename(
            title="ذخیره گزارش اکسل جامع",
            defaultextension=".xlsx",
            filetypes=[("Excel Workbook", "*.xlsx")],
            initialfile=f"{st.config.project_name}_FullReport.xlsx",
        )
        if not fpath:
            return

        def _task():
            return export_full_excel_report(
                fpath,
                project_name=st.config.project_name,
                typ_summary=st.typ_summary,
                pz_results=st.pz_results,
                scwb_results=st.scwb_results,
                stiffener_results=st.stiffener_results,
                bom_report=st.bom_report,
            )

        self.app.run_async(
            _task,
            on_success=lambda p: messagebox.showinfo("خروجی اکسل", f"فایل اکسل جامع ذخیره شد:\n{p}"),
            status_text="در حال تولید فایل Excel جامع...",
            use_com=False,
        )

    def _on_export_word(self) -> None:
        st = self.app.app_state
        if st.typ_summary is None:
            messagebox.showwarning("بدون تیپ", "ابتدا در تب ۳ طراحی و تیپ‌بندی اتصالات را اجرا کنید.")
            return
        fpath = filedialog.asksaveasfilename(
            title="ذخیره دفترچه محاسبات Word",
            defaultextension=".docx",
            filetypes=[("Word Document", "*.docx")],
            initialfile=f"{st.config.project_name}_CalcBook.docx",
        )
        if not fpath:
            return
        embed = bool(self.var_word_imgs.get())

        def _task():
            return export_calculation_book_docx(
                fpath,
                project_name=st.config.project_name,
                typ_summary=st.typ_summary,
                snap=st.snapshot,
                pz_results=st.pz_results,
                scwb_results=st.scwb_results,
                bom_report=st.bom_report,
                embed_schematics=embed,
            )

        self.app.run_async(
            _task,
            on_success=lambda p: messagebox.showinfo("دفترچه محاسبات", f"دفترچه محاسبات Word ذخیره شد:\n{p}"),
            status_text="در حال تولید دفترچه محاسبات Word (به همراه شماتیک‌های ۲بعدی)...",
            use_com=False,
        )