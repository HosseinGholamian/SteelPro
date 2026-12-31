# -*- coding: utf-8 -*-
"""
reports/bracing_word.py
فاز ۸-۳: دفترچه محاسبات تشریحی فارسی (به سبک MathCAD با معادلات بومی OMML و شماتیک ۱۸۰ DPI)
برای طراحی لرزه‌ای اتصالات مهاربندها (SCBF / OCBF / EBF — جوشی و پیچی):
  • ورق گاست گوشه (UFM + ویتمور ۳۰° + تورنتون + خط آزاد خمش 2t + عمل اهرمی 2L/T-Plate)
  • گاست و تیرهای شورون ۷ و ۸ (بندهای ۱۰-۳-۴-۱-۴-۱ و ۱۰-۳-۴-۲-۴-۲)
  • وصله وسط مهاربندهای ضربدری X (شکل ۱۵-۱۱۰ و ۱۵-۱۱۱ اصغری)
  • تیر پیوند واگرا EBF (بند ۱۰-۳-۴-۳ مبحث ۱۰ ویرایش ۱۴۰۱)
  • کنترل تعادل ۳۰–۷۰٪ محورهای مهاربندی (بند ۱۰-۳-۴-۲-۴-۱)
"""

from __future__ import annotations

import math
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any, List, Optional

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Inches

from core.logger import debug_step, get_logger
from reports.word_exporter import (
    _CalcDocBuilder,
    _mfrac,
    _mparen,
    _mr,
    _msqrt,
    _mv,
)


def _draw_bracing_png(grp: Any, out_png: Path) -> Optional[Path]:
    """ترسیم شماتیک ۲بعدی ۱۸۰ DPI از اتصال مهاربند (گوشه جوشی/پیچی، شورون ۷/۸ یا فقط ستون) + خط 2t و ویتمور."""
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from matplotlib.patches import Circle, Polygon, Rectangle
    except Exception:
        return None

    r = grp.design_result
    if r is None:
        return None
    ufm = r.ufm or {}
    topo = str(r.topology_kind or "CORNER").upper()
    is_bolted = str(r.conn_method or "WELDED").upper() != "WELDED"

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(9.4, 4.1), dpi=180, gridspec_kw={"width_ratios": [1.55, 1.0]})

    tg = float(r.gusset_thickness_mm or 20.0)
    Lb = float(r.L_beam_mm or 600.0)
    Lc = float(r.L_col_mm or 480.0)
    Lconn = float(r.weld_length_mm or 360.0)
    cl2t = float(r.hinge_clearance_2t_mm or (2.0 * tg))
    th_deg = max(18.0, min(72.0, float(r.theta_from_vert_deg or 45.0)))
    th_rad = math.radians(th_deg)
    eb = max(140.0, float(ufm.get("eb_mm", 200.0) or 200.0))
    ec = max(140.0, float(ufm.get("ec_mm", 180.0) or 180.0))

    if topo == "CHEVRON":
        beam_L = max(Lb + 700.0, 1800.0)
        db = 2.0 * eb
        h_g = max(320.0, Lconn * math.cos(th_rad) + cl2t + 120.0)
        ax1.add_patch(Rectangle((-beam_L / 2, 0), beam_L, db, fc="#bae6fd", ec="#0369a1", lw=1.6))
        for sx in (-Lb * 0.35, 0.0, Lb * 0.35):
            ax1.plot([sx, sx], [0, db], color="#0891b2", lw=2.2)
        top_h = Lb * 0.5
        bot_h = max(160.0, top_h - h_g * 0.40)
        poly = Polygon([(-top_h, 0), (top_h, 0), (bot_h, -h_g), (-bot_h, -h_g)], fc="#fde68a", ec="#b45309", lw=1.8)
        ax1.add_patch(poly)
        ax1.plot([-top_h, top_h], [0, 0], color="#dc2626", lw=3.2)
        for sgn, col_b in ((-1, "#0284c7"), (1, "#4f46e5")):
            dx, dy = sgn * math.sin(th_rad), -math.cos(th_rad)
            s0, s1 = h_g * 0.28 + cl2t, h_g * 0.28 + cl2t + Lconn + 340.0
            nx, ny = -dy, dx
            hw = 95.0
            pts_b = [
                (dx * s0 + nx * hw, dy * s0 + ny * hw),
                (dx * s1 + nx * hw, dy * s1 + ny * hw),
                (dx * s1 - nx * hw, dy * s1 - ny * hw),
                (dx * s0 - nx * hw, dy * s0 - ny * hw),
            ]
            ax1.add_patch(Polygon(pts_b, fc=col_b, ec="#0f172a", lw=1.2, alpha=0.62))
        ax1.plot([-bot_h * 1.1, bot_h * 1.1], [-h_g * 0.34, -h_g * 0.34], color="#16a34a", ls="--", lw=1.6)
        ax1.plot([0], [0], "o", color="#e11d48", ms=6)
        ax1.text(0, db * 0.52, f"CHEVRON BEAM  |  Lb={Lb:.0f}mm  |  aw={r.aw_beam_mm:.0f}mm", ha="center", va="center", fontsize=8, fontweight="bold", color="#0c4a6e")
        ax1.text(0, -h_g * 0.24, f"2t = {cl2t:.0f}mm", ha="center", fontsize=7.5, color="#15803d", fontweight="bold")
        ax1.set_xlim(-beam_L * 0.54, beam_L * 0.54)
        ax1.set_ylim(-h_g - 420.0, db + 140.0)
    else:
        dc = 2.0 * ec
        db = 2.0 * eb
        col_h = max(Lc + db + 520.0, 1450.0)
        bm_L = max(Lb + 460.0, 1150.0)
        # ستون
        ax1.add_patch(Rectangle((-dc / 2, -Lc - 260.0), dc, col_h, fc="#cbd5e1", ec="#334155", lw=1.6))
        # تیر (مگر در COL_ONLY)
        if topo != "COL_ONLY" and Lb > 10.0:
            ax1.add_patch(Rectangle((dc / 2 + 12.0, -db / 2), bm_L, db, fc="#bae6fd", ec="#0369a1", lw=1.6))
        # ورق گاست پخ‌خورده
        ux, uy = math.sin(th_rad), -math.cos(th_rad)
        nx, ny = -uy, ux
        x0, y0 = dc / 2, (-db / 2 if topo != "COL_ONLY" else 0.0)
        if topo == "COL_ONLY":
            a_h = max(200.0, 0.5 * Lc)
            t_tip = ec + Lconn + 150.0
            hw_g = 150.0
            pts_g = [(x0, a_h), (t_tip * ux + nx * hw_g, t_tip * uy + ny * hw_g),
                     (t_tip * ux - nx * hw_g, t_tip * uy - ny * hw_g), (x0, -a_h)]
            t_bend = ec + 60.0
            t_br0 = t_bend + cl2t
        else:
            t_p1 = (x0 + Lb) * ux + y0 * uy
            t_p2 = x0 * ux + (y0 - Lc) * uy
            t_bend = max(t_p1, t_p2)
            t_br0 = t_bend + cl2t
            t_tip = t_br0 + Lconn + 50.0
            hw_g = 160.0
            p4 = (t_tip * ux + nx * hw_g, t_tip * uy + ny * hw_g)
            p5 = (t_tip * ux - nx * hw_g, t_tip * uy - ny * hw_g)
            pts_g = [(x0, y0), (x0 + Lb, y0), p5, p4, (x0, y0 - Lc)]
        ax1.add_patch(Polygon(pts_g, fc="#fde68a", ec="#b45309", lw=1.8))
        # جوش یا پیچ وجوه تیر و ستون
        if topo != "COL_ONLY" and Lb > 10.0:
            ax1.plot([x0, x0 + Lb], [y0, y0], color="#dc2626", lw=3.0)
        y_c1 = (Lc * 0.5) if topo == "COL_ONLY" else y0
        y_c2 = (-Lc * 0.5) if topo == "COL_ONLY" else (y0 - Lc)
        col_clr = "#dc2626" if str(r.gusset_to_col_method).upper() == "WELDED" else "#ca8a04"
        ax1.plot([x0, x0], [y_c1, y_c2], color=col_clr, lw=3.2)

        # عضو مهاربند
        s1 = t_br0 + Lconn + 360.0
        hw_b = 105.0
        pts_br = [
            (t_br0 * ux + nx * hw_b, t_br0 * uy + ny * hw_b),
            (s1 * ux + nx * hw_b, s1 * uy + ny * hw_b),
            (s1 * ux - nx * hw_b, s1 * uy - ny * hw_b),
            (t_br0 * ux - nx * hw_b, t_br0 * uy - ny * hw_b),
        ]
        ax1.add_patch(Polygon(pts_br, fc="#0ea5e9", ec="#0f172a", lw=1.4, alpha=0.60))
        if is_bolted:
            nr = max(3, min(8, int(r.flange_bolt_rows or 5)))
            for k in range(nr):
                sb = t_br0 + 40.0 + k * (Lconn / max(1, nr - 1))
                for s_off in (-hw_b * 0.55, hw_b * 0.55):
                    ax1.add_patch(Circle((sb * ux + nx * s_off, sb * uy + ny * s_off), 14.0, fc="#facc15", ec="#0f172a", lw=0.8))
        else:
            for s_off in (-hw_b * 0.92, hw_b * 0.92):
                ax1.plot(
                    [t_br0 * ux + nx * s_off, (t_br0 + Lconn) * ux + nx * s_off],
                    [t_br0 * uy + ny * s_off, (t_br0 + Lconn) * uy + ny * s_off],
                    color="#dc2626", lw=2.4,
                )

        # خط آزاد خمش 2t + ویتمور + W.P.
        ax1.plot(
            [t_bend * ux - nx * 240.0, t_bend * ux + nx * 240.0],
            [t_bend * uy - ny * 240.0, t_bend * uy + ny * 240.0],
            color="#16a34a", ls="--", lw=1.6,
        )
        ax1.plot([0, s1 * ux], [0, s1 * uy], color="#e11d48", ls="-.", lw=1.0)
        ax1.plot([0], [0], "o", color="#e11d48", ms=5.5)
        ax1.text(0, 45.0, "W.P.", fontsize=7.5, color="#e11d48", fontweight="bold", ha="center")
        ax1.text(x0 + max(180.0, Lb * 0.45), y0 - 85.0, f"PL{tg:.0f} ({r.plate_steel})\n2t={cl2t:.0f}mm", fontsize=7.5, color="#92400e", fontweight="bold", ha="center")
        ax1.set_xlim(-dc * 0.85, max(x0 + Lb + 420.0, s1 * ux + 260.0))
        ax1.set_ylim(min(y_c2 - 260.0, s1 * uy - 200.0), db * 0.85 + 220.0)

    ax1.set_aspect("equal", adjustable="box")
    ax1.set_title(f"{grp.type_id} — {grp.brace_section} ({r.seismic_system}/{r.conn_method})", fontsize=9.5, fontweight="bold")
    ax1.axis("off")

    # ── پنل راست: کارت پارامترهای UFM و جزئیات کارگاهی ──
    ax2.axis("off")
    ax2.add_patch(Rectangle((0.02, 0.04), 0.96, 0.92, fc="#f8fafc", ec="#94a3b8", lw=1.2, transform=ax2.transAxes))
    lines = [
        f"Type: {grp.type_id}  (Qty: {grp.member_count})",
        f"System: {r.seismic_system} | Topo: {topo}",
        f"Brace: {grp.brace_section} (Ry={r.ry_brace:.2f})",
        f"T = {r.t_demand_kN:.1f} kN | C = {r.c_demand_kN:.1f} kN",
        f"Gusset: PL{tg:.0f}mm ({r.plate_steel}) | bw={r.whitmore_width_mm:.0f}mm",
        f"Beam Face: L={Lb:.0f}mm, aw={r.aw_beam_mm:.0f}mm",
        f"Col Face:  L={Lc:.0f}mm, {r.gusset_to_col_method}",
        f"UFM Beam: Hub={ufm.get('Hub_kN',0):.0f}, Vub={ufm.get('Vub_kN',0):.0f} kN",
        f"UFM Col:  Huc={ufm.get('Huc_kN',0):.0f}, Vuc={ufm.get('Vuc_kN',0):.0f} kN",
        f"2t Hinge Line: {cl2t:.0f} mm | U = {r.shear_lag_U:.2f}",
        f"Bolts/Conn: {r.total_bolts_per_conn} | Wt: {r.weight_steel_kg:.1f} kg",
        f"Max D/C = {r.max_dcr:.3f}  ({'PASS' if r.is_ok else 'CHECK'})",
    ]
    y_txt = 0.89
    for idx_l, ln in enumerate(lines):
        clr = "#0f172a"
        fw = "bold" if idx_l in (0, 11) else "normal"
        if idx_l == 11:
            clr = "#15803d" if r.is_ok else "#dc2626"
        ax2.text(0.07, y_txt, ln, transform=ax2.transAxes, fontsize=8.0, fontweight=fw, color=clr, family="DejaVu Sans")
        y_txt -= 0.073

    plt.tight_layout()
    fig.savefig(out_png, dpi=180)
    plt.close(fig)
    return out_png


def add_bracing_chapter(
    b: _CalcDocBuilder,
    bracing_summary: Any,
    chapter_num: int = 14,
    embed_schematics: bool = True,
    start_on_new_page: bool = True,
    max_detailed_types: int = 12,
) -> None:
    """افزودن فصل کامل طراحی لرزه‌ای مهاربندها به یک _CalcDocBuilder موجود (یا دفترچه مستقل)."""
    if bracing_summary is None or not getattr(bracing_summary, "types", None):
        return
    if start_on_new_page:
        b.doc.add_page_break()

    cfg = bracing_summary.config
    b.add_h(f"فصل {chapter_num}: تحلیل و طراحی لرزه‌ای اتصالات مهاربندها ({cfg.seismic_system} — {cfg.conn_method})", level=1, size=14.5)
    b.add_p(
        f"در این فصل، طراحی و کنترل کلیه اتصالات مهاربندهای سازه مطابق مبحث دهم مقررات ملی ساختمان "
        f"(ویرایش ۱۴۰۱ — بخش‌های ۱۰-۳-۲ و ۱۰-۳-۴)، ضوابط سیستم {cfg.seismic_system}، روش نیروی یکنواخت (UFM) "
        f"و فصول ۱۵-۱۲ و ۱۶-۱۴ مرجع مهندسی سازه‌های فولادی (دکتر اصغری) ارائه می‌گردد. "
        f"کل مهاربندهای مدل {bracing_summary.total_braces} عضو ({bracing_summary.total_connections} اتصال در {len(bracing_summary.types)} تیپ نهایی BR) "
        f"با وزن کل فولاد اتصالات {bracing_summary.total_steel_weight_kg:,.1f} kg و تعداد کل پیچ {bracing_summary.total_bolts:,} عدد است."
    )

    # ۱) جدول خلاصه تیپ‌بندی BR-1..BR-N
    b.add_h(f"{chapter_num}-۱. جدول خلاصه تیپ‌بندی اجرایی اتصالات مهاربند (BR-1 تا BR-{len(bracing_summary.types)})", level=2, size=12)
    t_rows: List[List[str]] = []
    for grp in bracing_summary.types:
        r = grp.design_result
        if r is None:
            continue
        det_s = (
            f"4×L={r.weld_length_mm:.0f}, aw={r.weld_aw_mm:.0f} ({r.electrode_grade})"
            if r.conn_method == "WELDED"
            else f"{r.flange_angle_spec} | {r.total_bolts_per_conn}×{r.bolt_name}"
        )
        t_rows.append([
            grp.type_id, grp.topology_kind, grp.brace_section, str(grp.member_count),
            f"{r.t_demand_kN:.0f} / {r.c_demand_kN:.0f}",
            f"PL{r.gusset_thickness_mm:.0f} ({r.plate_steel})",
            f"{r.L_beam_mm:.0f}×{r.L_col_mm:.0f}",
            det_s, f"{r.max_dcr:.2f}",
            "قبول (OK)" if r.is_ok else "بازنگری (NG)",
        ])
    b.make_table(
        ["تیپ", "توپولوژی", "مقطع مهاربند", "تعداد", "T / C (kN)", "گاست", "Lb×Lc (mm)", "اتصال مهاربند", "D/C", "وضعیت"],
        t_rows, status_col=9,
    )

    # ۲) محاسبات تشریحی گام‌به‌گام تیپ‌های شاخص (OMML + 180 DPI)
    b.add_h(f"{chapter_num}-۲. محاسبات تشریحی گام‌به‌گام تیپ‌های شاخص مهاربند (LRFD — OMML)", level=2, size=12)
    with tempfile.TemporaryDirectory() as td:
        for grp in bracing_summary.types[:max_detailed_types]:
            r = grp.design_result
            if r is None:
                continue
            u = r.ufm or {}
            b.add_step_banner(
                f"تیپ {grp.type_id} — مهاربند {grp.brace_section} ({grp.member_count} اتصال | توپولوژی: {grp.topology_kind})",
                f"PL{r.gusset_thickness_mm:.0f}mm ({r.plate_steel}) | Lb={r.L_beam_mm:.0f}, Lc={r.L_col_mm:.0f}mm | {'قبول (OK)' if r.is_ok else 'رد (NG)'}",
            )
            if embed_schematics:
                png_p = _draw_bracing_png(grp, Path(td) / f"br_{grp.type_id}.png")
                if png_p and png_p.exists():
                    par = b.doc.add_paragraph()
                    par.alignment = WD_ALIGN_PARAGRAPH.CENTER
                    par.add_run().add_picture(str(png_p), width=Inches(6.3))

            phi_y = 1.00 if r.uses_ecl_phi else 0.90
            phi_r = 0.90 if r.uses_ecl_phi else 0.75
            steps = [
                (
                    f"۱) نیروهای طراحی اتصال ({r.seismic_system} — بند ۱۰-۳-۴ و جدول ۱۰-۳-۲-۱)",
                    _mv("T", "u") + _mr(f" = {r.t_demand_kN:.1f} kN  |  ")
                    + _mv("C", "u") + _mr(f" = {r.c_demand_kN:.1f} kN  |  ")
                    + _mv("R", "y") + _mr(f" = {r.ry_brace:.2f} ,  ")
                    + _mv("φ", "y") + _mr(f" = {phi_y:.2f} ,  ")
                    + _mv("φ", "r") + _mr(f" = {phi_r:.2f}"),
                    r.demand_source, None,
                ),
                (
                    "۲) طراحی ورق گاست (مقطع ویتمور ۳۰°، کمانش تورنتون و خط مفصل آزاد 2t)",
                    _mv("b", "w") + _mr(f" = {r.whitmore_width_mm:.1f} mm  |  ")
                    + _mv("t", "g") + _mr(f" = {r.gusset_thickness_mm:.0f} mm ({r.plate_steel})  |  ")
                    + _mr(f"2t = {r.hinge_clearance_2t_mm:.0f} mm  |  U = {r.shear_lag_U:.2f}"),
                    ("نیازمند ورق تقویتی انتها: " + r.reinf_plate_spec) if r.needs_net_section_reinf else "مقطع خالص Ae کافی است",
                    True,
                ),
                (
                    f"۳) روش نیروی یکنواخت UFM ({u.get('method', 'UFM')} — اصغری ۱۵-۱۲-۲-۲-۳)",
                    _mr("r = ") + _msqrt(_mparen(_mv("e", "c") + _mr("+α")) + _mr("² + ") + _mparen(_mv("e", "b") + _mr("+β")) + _mr("²"))
                    + _mr(f" = {u.get('r_mm', 0):.1f} mm  ⇒  ")
                    + _mv("H", "ub") + _mr(f"={u.get('Hub_kN', 0):.1f}, ")
                    + _mv("V", "ub") + _mr(f"={u.get('Vub_kN', 0):.1f}, ")
                    + _mv("H", "uc") + _mr(f"={u.get('Huc_kN', 0):.1f}, ")
                    + _mv("V", "uc") + _mr(f"={u.get('Vuc_kN', 0):.1f} kN"),
                    f"انتقال به تیر-ستون: R'u={u.get('R_beam_col_kN', 0):.1f}, N'u={u.get('N_beam_col_kN', 0):.1f} kN",
                    None,
                ),
            ]
            # افزودن تمامی کنترل‌های عددی ثبت‌شده در تیپ
            for idx_c, ck in enumerate(r.checks, start=4):
                steps.append((
                    f"{idx_c}) {ck.name} ({ck.clause or 'مبحث ۱۰'})",
                    _mfrac(_mr(f"{ck.demand:.1f}"), _mr(f"{ck.capacity:.1f}"))
                    + _mr(f" = {ck.dcr:.3f} {'≤' if ck.is_ok else '>'} 1.0  ({ck.unit})"),
                    (getattr(ck, "formula", "") or ("قبول (OK)" if ck.is_ok else "نیازمند اصلاح (NG)")),
                    ck.is_ok,
                ))
            b.add_mathcad_block(steps)

    # ۳) تیرهای شورون ۷ و ۸
    chev = list(getattr(bracing_summary, "chevron_beams", None) or [])
    if chev:
        b.add_h(f"{chapter_num}-۳. کنترل تیرهای مهاربند همگرا هفتی و هشتی (شورون — بند ۱۰-۳-۴-۲-۴-۲)", level=2, size=12)
        c_rows = [
            [
                c.story or "-", c.beam_label or c.beam_name, c.beam_section, c.brace_section,
                f"{c.p_unbalanced_vertical_kN:.1f}", f"{c.p_beam_axial_kN:.1f}", f"{c.mu_midspan_kNm:.1f}",
                f"{c.interaction_dcr:.3f}", "قبول (OK)" if c.is_ok else "نیازمند تقویت (NG)",
            ]
            for c in chev[:40]
        ]
        b.make_table(
            ["طبقه", "تیر", "مقطع تیر", "مهاربند", "P_unb (kN)", "P_ax (kN)", "Mu (kN·m)", "H1-1 D/C", "وضعیت"],
            c_rows, status_col=8,
        )

    # ۴) وصله وسط مهاربند ضربدری X
    xs_list = list(getattr(bracing_summary, "x_splices", None) or [])
    if xs_list:
        b.add_h(f"{chapter_num}-۴. طراحی وصله پیوستگی وسط مهاربندهای ضربدری X (شکل ۱۵-۱۱۱ اصغری)", level=2, size=12)
        x_rows = [
            [
                x.story, " × ".join(x.brace_labels or []), x.brace_section,
                x.mid_plate_spec, x.cover_plate_spec,
                f"{x.i_splice_cm4:.1f} / {x.i_brace_cm4:.1f}",
                f"aw={x.weld_aw_mm:.0f}×{x.weld_L_per_side_mm:.0f}",
                "قبول (OK)" if x.is_ok else "رد (NG)",
            ]
            for x in xs_list[:40]
        ]
        b.make_table(
            ["طبقه", "مهاربندها", "مقطع", "ورق میانی", "ورق‌های پوششی", "I_sp / I_br (cm⁴)", "جوش", "وضعیت"],
            x_rows, status_col=7,
        )

    # ۵) تیر پیوندهای واگرا EBF
    ebf_list = list(getattr(bracing_summary, "ebf_links", None) or [])
    if ebf_list:
        b.add_h(f"{chapter_num}-۵. کنترل تیر پیوندهای مهاربند واگرا (EBF — بند ۱۰-۳-۴-۳ مبحث ۱۰)", level=2, size=12)
        e_rows = [
            [
                e.link_name, e.section_name, f"{e.link_length_e_m:.2f}", e.link_class,
                f"{e.phi_vn_design_kN:.1f}", f"{e.vu_outside_brace_beam_kN:.1f}",
                f"{e.inter_stiffener_sides}×@{e.inter_stiffener_spacing_mm:.0f}" if e.inter_stiffener_needed else "ندارد",
                "قبول (OK)" if e.is_ok else "رد (NG)",
            ]
            for e in ebf_list[:30]
        ]
        b.make_table(
            ["تیر پیوند", "مقطع", "e (m)", "کلاس", "φVn (kN)", "Vu_out (kN)", "سخت‌کننده میانی", "وضعیت"],
            e_rows, status_col=7,
        )

    # ۶) تعادل ۳۰–۷۰٪ محورهای مهاربندی
    bal_list = list(getattr(bracing_summary, "axis_balance", None) or [])
    if bal_list:
        b.add_h(f"{chapter_num}-۶. کنترل توزیع ۳۰٪ تا ۷۰٪ نیروی جانبی در کشش (بند ۱۰-۳-۴-۲-۴-۱)", level=2, size=12)
        b_rows = [
            [
                bl["story"], bl["axis"], str(bl["brace_count"]),
                f"{bl['tension_pct_pos_dir']}% / {bl['tension_pct_neg_dir']}%",
                "متعادل (OK)" if bl["is_ok"] else "نامتعادل (NG)",
            ]
            for bl in bal_list[:45]
        ]
        b.make_table(["طبقه", "محور", "تعداد مهاربند", "سهم کشش (+/-)", "وضعیت"], b_rows, status_col=4)


def export_bracing_word_docx(
    bracing_summary: Any,
    filepath: str | Path,
    project_name: str = "SteelPro",
    embed_schematics: bool = True,
) -> Path:
    """تولید دفترچه محاسبات مستقل Word (با معادلات OMML و شماتیک ۱۸۰ DPI) برای مهاربندهای پروژه."""
    log = get_logger("BracingWord")
    out_p = Path(filepath)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    with debug_step(f"تولید دفترچه محاسبات Word مهاربندها: {out_p.name}", "BracingWord"):
        doc = Document()
        b = _CalcDocBuilder(doc)
        cfg = bracing_summary.config
        b.add_h(f"دفترچه محاسبات لرزه‌ای مهاربندها ({cfg.seismic_system}/{cfg.conn_method}) — پروژه {project_name}", level=1, size=15.5)
        b.add_p(
            f"تاریخ تولید: {datetime.now().strftime('%Y-%m-%d %H:%M')}  |  آیین‌نامه: مبحث دهم مقررات ملی ساختمان (ویرایش ۱۴۰۱ — فصل ۱۰-۳-۴) و کتاب دکتر اصغری (فصول ۱۵-۱۲ و ۱۶-۱۴)",
            size=10.0,
        )
        add_bracing_chapter(b, bracing_summary, chapter_num=1, embed_schematics=embed_schematics, start_on_new_page=False)
        doc.save(out_p)
        log.info(f"✔ دفترچه محاسبات مهاربندها ذخیره شد: {out_p}")
    return out_p
