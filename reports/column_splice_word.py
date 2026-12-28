# -*- coding: utf-8 -*-
"""
reports/column_splice_word.py
دفترچه محاسبات تشریحی فارسی (به سبک MathCAD با معادلات بومی OMML و شماتیک ۱۸۰ DPI)
برای طراحی وصله ستون‌های فولادی و مختلط (Column Splices — LRFD)
مطابق مبحث دهم (۱۴۰۱ — بندهای ۱۰-۲-۹-۵، ۱۰-۲-۹-۶، ۱۰-۳-۲-۱۲، ۱۰-۳-۳-۳-۱۱، ۱۰-۳-۵-۷-۸)
و بخش ۱۵-۱۶ کتاب اصول و مبانی طراحی سازه‌های فولادی دکتر اصغری.
"""

from __future__ import annotations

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


def _draw_column_splice_png(r: Any, type_id: str, out_png: Path) -> Optional[Path]:
    """ترسیم شماتیک ۲بعدی ۱۸۰ DPI از نمای قائم و مقطع عرضی وصله ستون (CJP / پوششی جوشی / پوششی پیچی + کله‌قندی ۱:۶)."""
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from matplotlib.patches import Circle, Polygon, Rectangle
    except Exception:
        return None

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(9.4, 4.3), dpi=180)
    dbot = max(180.0, float(r.d_bot_mm))
    bfbot = max(160.0, float(r.bf_bot_mm))
    dtop = max(150.0, float(r.d_top_mm))
    bftop = max(140.0, float(r.bf_top_mm))
    tfb = max(10.0, float(r.tf_bot_mm))
    tft = max(10.0, float(r.tf_top_mm))
    twt = max(8.0, float(r.tw_top_mm))
    meth = str(r.splice_method or "DIRECT_CJP").upper()
    is_box = str(r.shape_family or "I").upper() == "BOX"
    has_tap = bool(r.has_taper_1_6)
    tap_L = float(r.taper_length_mm or 0.0) if has_tap else 0.0

    # ── چپ: نمای قائم (Front Elevation) ──
    h_bot = 620.0
    h_top = 680.0
    y_joint = 0.0

    # ستون تحتانی (تا زیر کله‌قندی یا تا درز وصله)
    y_bot_top = -tap_L if has_tap else y_joint
    ax1.add_patch(Rectangle((-dbot / 2, -h_bot - tap_L), dbot, h_bot, fc="#60a5fa" if not r.is_cft else "#93c5fd", ec="#1e3a8a", lw=1.5))
    if not is_box:
        ax1.add_patch(Rectangle((-dbot / 2 + tfb, -h_bot - tap_L), max(20.0, dbot - 2 * tfb), h_bot, fc="#dbeafe", ec="#1e3a8a", lw=0.8))

    # قطعه کله‌قندی ۱:۶ کارخانه‌ای (در صورت تغییر بُعد بزرگ)
    if has_tap and tap_L > 10.0:
        poly_tap = [(-dbot / 2, -tap_L), (dbot / 2, -tap_L), (dtop / 2, y_joint), (-dtop / 2, y_joint)]
        ax1.add_patch(Polygon(poly_tap, fc="#fde68a", ec="#b45309", lw=1.6, hatch="//", alpha=0.85))
        ax1.text(0.0, -0.5 * tap_L, f"1:6 Taper\nL={tap_L:.0f}mm", ha="center", va="center", fontsize=7.5, fontweight="bold", color="#92400e")

    # ستون فوقانی
    ax1.add_patch(Rectangle((-dtop / 2, y_joint), dtop, h_top, fc="#38bdf8", ec="#0c4a6e", lw=1.5))
    if not is_box:
        ax1.add_patch(Rectangle((-dtop / 2 + tft, y_joint), max(20.0, dtop - 2 * tft), h_top, fc="#e0f2fe", ec="#0c4a6e", lw=0.8))

    # خط درز وصله
    ax1.plot([-max(dbot, dtop) * 0.68, max(dbot, dtop) * 0.68], [y_joint, y_joint], ls="--", color="#dc2626", lw=1.1)

    if meth == "DIRECT_CJP":
        # ورق پشت‌بند داخلی و جوش شیاری ۴۵ درجه
        ax1.add_patch(Rectangle((-dtop / 2 + tft, y_joint - 30.0), max(20.0, dtop - 2 * tft), 60.0, fc="#cbd5e1", ec="#334155", lw=1.0, ls=":"))
        ax1.add_patch(Polygon([(-dtop / 2, y_joint), (-dtop / 2 + tft, y_joint), (-dtop / 2, y_joint + tft)], fc="#ef4444", ec="#7f1d1d", lw=0.8))
        ax1.add_patch(Polygon([(dtop / 2, y_joint), (dtop / 2 - tft, y_joint), (dtop / 2, y_joint + tft)], fc="#ef4444", ec="#7f1d1d", lw=0.8))
        ax1.text(dtop * 0.56, y_joint + 35, f"CJP 45° ({r.flange_weld_electrode}18)\n{'Seismic DC' if r.is_demand_critical_weld else 'Standard'}", fontsize=7.2, color="#b91c1c", fontweight="bold")
        if r.is_cft_to_steel:
            ax1.add_patch(Rectangle((-dbot / 2, -tap_L - 25.0), dbot, 25.0, fc="#f97316", ec="#7c2d12", lw=1.2))
            ax1.text(0, -tap_L - 65.0, "CFT->Steel Cap Diaphragm", ha="center", fontsize=7, color="#9a3412", fontweight="bold")
    else:
        # ورق‌های پوششی بال + پرکننده + ورق جان
        Lf_h = max(140.0, float(r.flange_plate_L_half_mm or 250.0))
        tf_pl = max(14.0, float(r.flange_plate_t_mm or 25.0))
        fil_t = float(r.flange_filler_t_mm or 0.0)
        fil_L = float(r.flange_filler_L_mm or Lf_h)
        Lw_h = max(120.0, float(r.web_plate_L_half_mm or 200.0))
        bw_pl = min(dtop - 2 * tft - 16.0, max(80.0, float(r.web_plate_b_mm or 180.0)))

        x_ref = (dtop / 2.0) if has_tap else (max(dbot, dtop) / 2.0)
        if fil_t > 2.0 and not has_tap:
            ax1.add_patch(Rectangle((dtop / 2.0, y_joint), fil_t, fil_L, fc="#fcd34d", ec="#92400e", lw=1.0))
            ax1.add_patch(Rectangle((-dtop / 2.0 - fil_t, y_joint), fil_t, fil_L, fc="#fcd34d", ec="#92400e", lw=1.0))

        # ورق‌های پوششی بال (چپ و راست)
        ax1.add_patch(Rectangle((x_ref, y_joint - Lf_h), tf_pl, 2.0 * Lf_h, fc="#fb923c", ec="#7c2d12", lw=1.3))
        ax1.add_patch(Rectangle((-x_ref - tf_pl, y_joint - Lf_h), tf_pl, 2.0 * Lf_h, fc="#fb923c", ec="#7c2d12", lw=1.3))

        # ورق پوششی جان (در مرکز)
        ax1.add_patch(Rectangle((-bw_pl / 2.0, y_joint - Lw_h), bw_pl, 2.0 * Lw_h, fc="#fdba74", ec="#9a3412", lw=1.2, alpha=0.88))

        if meth == "INDIRECT_BOLTED":
            nr_w = max(2, int(r.web_bolt_rows or 3))
            nc_w = max(2, int(r.web_bolt_cols or 2))
            pw = float(r.web_bolt_pitch_mm or 75.0)
            ew = float(r.web_bolt_edge_mm or 40.0)
            gw = (bw_pl - 2.0 * ew) / max(1, nc_w - 1) if nc_w > 1 else 0.0
            for sgn in (-1.0, 1.0):
                for ir in range(nr_w):
                    yy = sgn * (ew + ir * pw)
                    if abs(yy) < Lw_h - 10.0:
                        for ic in range(nc_w):
                            xx = (-0.5 * (nc_w - 1) * gw + ic * gw) if nc_w > 1 else 0.0
                            ax1.add_patch(Circle((xx, yy), max(7.0, 0.45 * float(r.bolt_d_mm or 22.0)), fc="#dc2626", ec="#7f1d1d", lw=0.8))
            ax1.text(0, y_joint - Lw_h - 55, f"Bolts: {r.total_bolts_per_splice}x{r.bolt_name}-{r.bolt_grade}", ha="center", fontsize=7.5, color="#b91c1c", fontweight="bold")
        else:
            ax1.text(0, y_joint - Lw_h - 55, f"Web: {r.web_plate_spec} (aw={r.web_weld_aw_mm:.0f} {r.web_weld_electrode})", ha="center", fontsize=7.2, color="#9a3412", fontweight="bold")

    ax1.set_xlim(-max(dbot, dtop) * 0.88, max(dbot, dtop) * 0.95)
    ax1.set_ylim(-h_bot - tap_L - 80, h_top + 60)
    ax1.set_aspect("equal")
    ax1.set_title(f"{type_id} Elevation — {meth}", fontsize=8.5, fontweight="bold")
    ax1.set_xlabel(f"Bot: {r.bot_section} -> Top: {r.top_section}", fontsize=7.8)
    ax1.grid(True, ls=":", alpha=0.35)

    # ── راست: مقطع عرضی در تراز درز وصله (Cross-Section) ──
    if is_box:
        ax2.add_patch(Rectangle((-dbot / 2, -bfbot / 2), dbot, bfbot, fc="none", ec="#94a3b8", lw=1.1, ls="--"))
        ax2.add_patch(Rectangle((-dtop / 2, -bftop / 2), dtop, bftop, fc="#38bdf8", ec="#0c4a6e", lw=1.5))
        ax2.add_patch(Rectangle((-dtop / 2 + twt, -bftop / 2 + tft), max(20, dtop - 2 * twt), max(20, bftop - 2 * tft),
                                fc="#cbd5e1" if r.is_cft else "#ffffff", ec="#0c4a6e", lw=1.0))
    else:
        ax2.add_patch(Rectangle((-dtop / 2, -bftop / 2), tft, bftop, fc="#38bdf8", ec="#0c4a6e", lw=1.3))
        ax2.add_patch(Rectangle((dtop / 2 - tft, -bftop / 2), tft, bftop, fc="#38bdf8", ec="#0c4a6e", lw=1.3))
        ax2.add_patch(Rectangle((-dtop / 2 + tft, -twt / 2), max(10, dtop - 2 * tft), twt, fc="#38bdf8", ec="#0c4a6e", lw=1.2))

    if meth != "DIRECT_CJP":
        bf_pl = min(bftop, max(80.0, float(r.flange_plate_b_mm or bftop * 0.8)))
        tf_pl = max(14.0, float(r.flange_plate_t_mm or 25.0))
        bw_pl = min(dtop - 2 * tft - 10, max(70.0, float(r.web_plate_b_mm or 180.0)))
        tw_pl = max(10.0, float(r.web_plate_t_mm or 12.0))
        ax2.add_patch(Rectangle((dtop / 2.0, -bf_pl / 2.0), tf_pl, bf_pl, fc="#fb923c", ec="#7c2d12", lw=1.2))
        ax2.add_patch(Rectangle((-dtop / 2.0 - tf_pl, -bf_pl / 2.0), tf_pl, bf_pl, fc="#fb923c", ec="#7c2d12", lw=1.2))
        if is_box:
            ax2.add_patch(Rectangle((-bw_pl / 2.0, bftop / 2.0), bw_pl, tw_pl, fc="#fdba74", ec="#9a3412", lw=1.1))
            ax2.add_patch(Rectangle((-bw_pl / 2.0, -bftop / 2.0 - tw_pl), bw_pl, tw_pl, fc="#fdba74", ec="#9a3412", lw=1.1))
        else:
            ax2.add_patch(Rectangle((-bw_pl / 2.0, twt / 2.0), bw_pl, tw_pl, fc="#fdba74", ec="#9a3412", lw=1.1))
            ax2.add_patch(Rectangle((-bw_pl / 2.0, -twt / 2.0 - tw_pl), bw_pl, tw_pl, fc="#fdba74", ec="#9a3412", lw=1.1))

    pad2 = 0.30 * max(dbot, bfbot, dtop, bftop)
    ax2.set_xlim(-max(dbot, dtop) / 2 - pad2, max(dbot, dtop) / 2 + pad2)
    ax2.set_ylim(-max(bfbot, bftop) / 2 - pad2, max(bfbot, bftop) / 2 + pad2)
    ax2.set_aspect("equal")
    ax2.set_title(f"Section — Elev={r.splice_elev_above_floor_mm:.0f}mm | D/C={r.max_dcr:.2f}", fontsize=8.5, fontweight="bold")
    ax2.grid(True, ls=":", alpha=0.35)

    plt.tight_layout()
    fig.savefig(str(out_png), dpi=180)
    plt.close(fig)
    return out_png


def add_column_splice_chapter(
    b: _CalcDocBuilder,
    cs_summary: Any,
    chapter_num: int = 13,
    embed_schematics: bool = True,
    start_on_new_page: bool = True,
) -> None:
    """افزودن فصل کامل «تحلیل و طراحی وصله ستون‌ها (Column Splices — LRFD)» به دفترچه محاسبات Word."""
    if cs_summary is None or not getattr(cs_summary, "types", None):
        return
    if start_on_new_page:
        b.doc.add_page_break()

    p = cs_summary.params
    b.add_h(f"فصل {chapter_num}: تحلیل و طراحی وصله ستون‌های فولادی و مختلط (Column Splices — LRFD)", level=1, size=14.5)
    b.add_p(
        f"در این فصل طراحی و تیپ‌بندی کارگاهی کل {cs_summary.total_splices} موقعیت وصله ستون "
        f"(در {len(cs_summary.types)} تیپ اجرایی) مطابق مبحث دهم مقررات ملی ساختمان "
        f"(ویرایش ۱۴۰۱ — بندهای ۱۰-۲-۹-۵، ۱۰-۲-۹-۶، ۱۰-۳-۲-۱۲، ۱۰-۳-۳-۳-۱۱ و ۱۰-۳-۵-۷-۸) و فصل ۱۵ کتاب دکتر اصغری ارائه شده است.",
        size=10.0,
    )

    b.make_table(
        ["پارامتر مبنای طرح وصله ستون", "مقدار"],
        [
            ["سیستم باربر لرزه‌ای مبنا", f"{p.seismic_system} | روش اجرایی: {p.splice_method} | مبنا: {p.design_basis}"],
            ["تعداد کل وصله‌ها / تیپ‌ها", f"{cs_summary.total_splices} موقعیت ({cs_summary.total_section_changes} تغییر مقطع + {cs_summary.total_periodic_12m} شاخه ۱۲m) در {len(cs_summary.types)} تیپ"],
            ["تعداد کله‌قندی ۱:۶ / انتقال CFT→Box", f"{cs_summary.total_taper_1_6} کله‌قندی ۱:۶ | {getattr(cs_summary, 'total_cft_to_steel', 0)} انتقال CFT به باکس خالی"],
            ["مصالح ورق / الکترود / پیچ", f"Fy={p.plate_fy_mpa:.0f} MPa | الکترود {p.electrode_grade} | پیچ {p.bolt_grade} ({p.bolt_connection_mode})"],
            ["وضعیت کلی و وزن فولاد وصله‌ها", f"{cs_summary.total_ok}/{cs_summary.total_splices} قبول | کل پیچ‌ها: {cs_summary.total_bolts} | وزن کل: {cs_summary.total_steel_weight_kg:,.1f} kg"],
        ],
    )

    # روابط مرجع MathCAD به صورت OMML
    b.add_h(f"{chapter_num}-۱. روابط مبنای مبحث دهم (۱۴۰۱) و کتاب اصغری (فصل ۱۵)", level=2, size=12.0)
    b.add_mathcad_block([
        (
            "حداقل لنگر و برش لرزه‌ای وصله ستون",
            _mv("M", "u,req") + _mr(" ≥ ") + _mv("R", "y") + _mv("M", "p,min") + _mr("   ,   ")
            + _mv("V", "u,req") + _mr(" ≥ ") + _mfrac(_mr("∑") + _mv("R", "y") + _mv("M", "p"), _mv("H", "c")),
            "بند ۱۰-۳-۳-۳-۱۱ / ۱۰-۳-۵-۷-۸", None,
        ),
        (
            "نیروی بال و برآیند تنش گروه جوش/پیچ خارج از مرکز",
            _mv("P", "uf") + _mr(" = ") + _mv("N", "uf") + _mr(" + ") + _mfrac(_mv("M", "uf"), _mv("d", "c"))
            + _mr("   ,   ") + _mv("f", "ru") + _mr(" = ")
            + _msqrt(_mparen(_mv("f", "vx") + _mr(" + ") + _mv("f", "Tx")) + _mr("² + ") + _mparen(_mv("f", "vy") + _mr(" + ") + _mv("f", "Ty")) + _mr("²")),
            "روابط ۱۵-۲۳۸ تا ۱۵-۲۴۵", None,
        ),
        (
            "ضریب کاهش ورق پرکننده و طول پخ کله‌قندی ۱:۶",
            _mv("R", "filler") + _mr(" = 1 − 0.0154") + _mparen(_mv("t", "filler") + _mr(" − 6")) + _mr(" ≥ 0.85   ,   ")
            + _mv("L", "taper") + _mr(" ≥ 6·Δ"),
            "بند ۱۰-۲-۹-۵-ت و شکل ۱۰-۲-۹-۲۰", None,
        ),
    ])

    # جدول جامع تیپ‌ها
    b.add_h(f"{chapter_num}-۲. جدول جامع تیپ‌بندی وصله ستون‌ها ({len(cs_summary.types)} تیپ)", level=2, size=12.0)
    hdr = ["تیپ", "تعداد", "مقطع پایین → بالا", "روش اجرا", "تبدیل مقطع / کله‌قندی", "ورق بال / CJP", "ورق جان / پیچ", "تراز درز (mm)", "D/C", "وضعیت"]
    rows: List[List[str]] = []
    for g in cs_summary.types:
        r = g.design_result
        if r is None:
            continue
        tr_lbl = f"کله‌قندی 1:6 (L={r.taper_length_mm:.0f})" if r.has_taper_1_6 else (r.flange_filler_spec if r.flange_filler_t_mm > 0 else "هم‌سایز")
        web_lbl = f"{r.total_bolts_per_splice}×{r.bolt_name}-{r.bolt_grade}" if r.splice_method == "INDIRECT_BOLTED" else r.web_plate_spec
        rows.append([
            str(g.type_id), str(g.member_count), f"{g.bot_section} → {g.top_section}",
            str(r.splice_method), str(tr_lbl), str(r.flange_plate_spec), str(web_lbl),
            f"{r.splice_elev_above_floor_mm:.0f}", f"{r.max_dcr:.3f}", "OK" if r.is_ok else "NG",
        ])
    b.make_table(hdr, rows, status_col=9)

    # تشریح محاسبات هر تیپ (تا ۱۲ تیپ بحرانی/پرتعداد)
    b.add_h(f"{chapter_num}-۳. تشریح گام‌به‌گام محاسبات و کنترل‌های آیین‌نامه‌ای تیپ‌ها", level=2, size=12.0)
    with tempfile.TemporaryDirectory() as td:
        for idx, g in enumerate(cs_summary.types[:12], start=1):
            r = g.design_result
            if r is None:
                continue
            b.add_step_banner(
                f"تیپ {g.type_id}: {g.bot_section} → {g.top_section} ({g.member_count} موقعیت)",
                f"{r.splice_method} | {r.seismic_system}",
            )
            b.make_table(
                ["مشخصه طراحی وصله", "مقدار"],
                [
                    ["ابعاد ستون پایین / بالا (mm)", f"{r.d_bot_mm:.0f}×{r.bf_bot_mm:.0f} (tf={r.tf_bot_mm:.1f}) → {r.d_top_mm:.0f}×{r.bf_top_mm:.0f} (tf={r.tf_top_mm:.1f})"],
                    ["نیروهای طراحی LRFD", f"Nu={r.Nu_design_kN:.1f} kN | Mu={r.Mu_design_kNm:.1f} kN·m | Vu={r.Vu_design_kN:.1f} kN | Mp,min={r.Mp_min_kNm:.1f} kN·m"],
                    ["تنش کمانش و سهم اجزا", f"Fcr={r.Fcr_col_mpa:.1f} MPa | Puf={r.Puf_kN:.1f} kN | Nuw={r.Nuw_kN:.1f} kN | Vuw={r.Vuw_kN:.1f} kN | Muw={r.Muw_kNm:.1f} kN·m"],
                    ["جزئیات اجرایی وصله", f"بال: {r.flange_plate_spec} | جان: {r.web_plate_spec} | پرکننده: {r.flange_filler_spec or 'ندارد'} | وزن: {r.weight_steel_kg:.1f} kg"],
                ],
            )

            if embed_schematics:
                png_p = _draw_column_splice_png(r, g.type_id, Path(td) / f"cs_{idx}.png")
                if png_p and png_p.exists():
                    p_img = b.doc.add_paragraph()
                    p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
                    p_img.add_run().add_picture(str(png_p), width=Inches(6.2))

            chk_rows = [[c.name, str(getattr(c, "clause", getattr(c, "code_ref", "-"))), f"{c.demand:.2f}", f"{c.capacity:.2f}", str(c.unit), f"{c.dcr:.3f}", "OK" if c.is_ok else "NG"] for c in r.checks]
            b.make_table(["کنترل آیین‌نامه‌ای", "مرجع", "نیاز", "ظرفیت", "واحد", "D/C", "وضعیت"], chk_rows, status_col=6)
            if r.warnings:
                b.add_p("تذکرات اجرایی: " + " | ".join(r.warnings), size=9.5)


def export_column_splice_word_docx(
    cs_summary: Any,
    filepath: str | Path,
    project_name: str = "SteelPro",
    embed_schematics: bool = True,
) -> Path:
    """تولید دفترچه محاسبات Word مستقل وصله ستون‌ها (.docx)."""
    log = get_logger("ColumnSpliceWord")
    out_p = Path(filepath)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    with debug_step(f"تولید دفترچه Word وصله ستون‌ها: {out_p.name}", "ColumnSpliceWord"):
        doc = Document()
        b = _CalcDocBuilder(doc)
        b.add_h(f"دفترچه محاسبات طراحی و کنترل وصله ستون‌ها — پروژه {project_name}", level=1, size=16.0)
        b.add_p(f"تاریخ تولید: {datetime.now().strftime('%Y-%m-%d %H:%M')} | مبنا: مبحث دهم (۱۴۰۱ — LRFD) و فصل ۱۵ کتاب دکتر اصغری", size=10.0)
        add_column_splice_chapter(b, cs_summary, chapter_num=1, embed_schematics=embed_schematics, start_on_new_page=False)
        doc.save(out_p)
        log.info(f"✔ دفترچه محاسبات وصله ستون ذخیره شد: {out_p}")
    return out_p
