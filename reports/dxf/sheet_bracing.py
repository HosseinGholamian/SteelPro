# -*- coding: utf-8 -*-
"""
reports/dxf/sheet_bracing.py
فاز ۸-۳: تولید شیت‌های اجرایی استاندارد A1 اتوکد برای اتصالات مهاربندهای لرزه‌ای (شیت‌های S-12 — مقیاس ۱:۱۰):
  • ۳ تیپ کامل و متراکم در هر شیت A1 بدون هم‌پوشانی متن:
      - گوشه جوشی/پیچی (ستون + تیر + ورق گاست پخ‌خورده + مهاربند + خط آزاد خمش 2t + ویتمور 30° + W.P. + نماد جوش یا پیچ‌ها)
      - گاست شورون ۷/۸ وسط تیر (تیر + سخت‌کننده‌های اتکایی + گاست ذوزنقه‌ای + دو مهاربند + خط 2t)
      - فقط ستون (شکل ۱۵-۱۱۲ اصغری)
  • شیت‌های جدول جامع تیپ‌ها (S-12-SCH1..) + جدول تیرهای شورون و وصله‌های X + یادداشت‌های لرزه‌ای مبحث ۱۰ (۱۴۰۱)
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any, List, Optional, Tuple

from core.logger import debug_step, get_logger
from reports.dxf.cad_standards import (
    A1SheetManager,
    add_detail_title,
    add_fillet_weld_symbol,
    add_leader_callout,
    add_linear_dim,
    add_rect_hatch,
    add_text,
    create_standard_dxf_doc,
    draw_cad_table,
)


def _poly(msp: Any, pts: List[Tuple[float, float]], layer: str = "S-PLATE", closed: bool = True, color: Optional[int] = None) -> None:
    attr: dict = {"layer": layer}
    if color is not None:
        attr["color"] = int(color)
    msp.add_lwpolyline(pts, close=closed, dxfattribs=attr)


def _rect(msp: Any, x: float, y: float, w: float, h: float, layer: str = "S-STEEL-MAIN") -> None:
    _poly(msp, [(x, y), (x + w, y), (x + w, y + h), (x, y + h)], layer=layer, closed=True)


def _draw_one_bracing_panel(
    msp: Any,
    grp: Any,
    x_min: float,
    x_max: float,
    y_min: float,
    y_max: float,
) -> None:
    """ترسیم یک پنل کامل اتصال مهاربند (مقیاس واقعی mm داخل اسلات A1 با فیت خودکار)."""
    r = grp.design_result
    if r is None:
        return
    u = r.ufm or {}
    topo = str(r.topology_kind or "CORNER").upper()
    is_bolted = str(r.conn_method or "WELDED").upper() != "WELDED"

    cx = 0.5 * (x_min + x_max)
    slot_w = x_max - x_min
    cy = y_min + 0.54 * (y_max - y_min)

    tg = float(r.gusset_thickness_mm or 20.0)
    Lb = float(r.L_beam_mm or 600.0)
    Lc = float(r.L_col_mm or 480.0)
    Lconn = float(r.weld_length_mm or 360.0)
    cl2t = float(r.hinge_clearance_2t_mm or (2.0 * tg))
    th_deg = max(20.0, min(70.0, float(r.theta_from_vert_deg or 45.0)))
    th_rad = math.radians(th_deg)

    # اسکیل نمایشی کنترل‌شده تا هندسه داخل اسلات بنشیند و هرگز به کادر برخورد نکند
    max_span = max(Lb + 450.0, Lc + 450.0, Lconn + 600.0, 1200.0)
    sc = min(1.0, (0.70 * slot_w) / max_span)

    if topo == "CHEVRON":
        bm_w = min(slot_w * 0.82, (Lb + 600.0) * sc)
        db = 360.0 * sc
        hg = max(260.0 * sc, (Lconn * math.cos(th_rad) + cl2t + 120.0) * sc)
        # تیر شورون + سخت‌کننده اتکایی جان
        _rect(msp, cx - bm_w / 2.0, cy, bm_w, db, layer="S-STEEL-MAIN")
        add_rect_hatch(msp, cx - bm_w / 2.0, cy, bm_w, 22.0 * sc, pattern="ANSI31", scale=10.0)
        add_rect_hatch(msp, cx - bm_w / 2.0, cy + db - 22.0 * sc, bm_w, 22.0 * sc, pattern="ANSI31", scale=10.0)
        top_h = 0.5 * Lb * sc
        bot_h = max(120.0 * sc, top_h - hg * 0.38)
        for sx in (-top_h * 0.65, 0.0, top_h * 0.65):
            _rect(msp, cx + sx - 7.0 * sc, cy + 22.0 * sc, 14.0 * sc, db - 44.0 * sc, layer="S-STIFFENER")
        # ورق گاست ذوزنقه‌ای
        _poly(msp, [(cx - top_h, cy), (cx + top_h, cy), (cx + bot_h, cy - hg), (cx - bot_h, cy - hg)], layer="S-PLATE")
        # خط مفصل 2t
        msp.add_line((cx - bot_h * 1.15, cy - hg * 0.36), (cx + bot_h * 1.15, cy - hg * 0.36), dxfattribs={"layer": "S-CENTER", "color": 3})
        # دو مهاربند چپ و راست
        for sgn in (-1.0, 1.0):
            dx, dy = sgn * math.sin(th_rad), -math.cos(th_rad)
            nx, ny = -dy, dx
            s0 = hg * 0.36 + cl2t * sc
            s1 = s0 + (Lconn + 280.0) * sc
            hw = 95.0 * sc
            _poly(msp, [
                (cx + dx * s0 + nx * hw, cy + dy * s0 + ny * hw),
                (cx + dx * s1 + nx * hw, cy + dy * s1 + ny * hw),
                (cx + dx * s1 - nx * hw, cy + dy * s1 - ny * hw),
                (cx + dx * s0 - nx * hw, cy + dy * s0 - ny * hw),
            ], layer="S-STEEL-MAIN")
            if is_bolted:
                nr = max(3, min(7, int(r.flange_bolt_rows or 4)))
                for k in range(nr):
                    sb = s0 + (35.0 + k * (Lconn / max(1, nr - 1))) * sc
                    for soff in (-hw * 0.55, hw * 0.55):
                        msp.add_circle((cx + dx * sb + nx * soff, cy + dy * sb + ny * soff), radius=10.0 * sc, dxfattribs={"layer": "S-BOLT"})
        add_linear_dim(msp, (cx - top_h, cy + db), (cx + top_h, cy + db), distance=110.0, angle=0.0, override_text=f"Lb={Lb:.0f}")
        add_fillet_weld_symbol(msp, (cx + top_h * 0.45, cy), dir_x=1.0, dir_y=-1.0, aw_mm=float(r.aw_beam_mm or 8.0))
        add_leader_callout(msp, (cx, cy - hg * 0.65), (cx + top_h + 120.0, cy - hg * 0.72), 360.0, f"GUSSET PL{tg:.0f} ({r.plate_steel}) | 2t={cl2t:.0f}")
    else:
        dc = 340.0 * sc
        db = 340.0 * sc
        x_col = cx - 0.34 * slot_w
        y_wp = cy + 0.14 * (y_max - y_min)
        col_top = y_wp + 460.0 * sc
        col_bot = y_wp - (Lc + 460.0) * sc
        # ستون + ورق پیوستگی
        _rect(msp, x_col - dc / 2.0, col_bot, dc, col_top - col_bot, layer="S-STEEL-MAIN")
        add_rect_hatch(msp, x_col - dc / 2.0, col_bot, 22.0 * sc, col_top - col_bot, pattern="ANSI31", scale=10.0)
        add_rect_hatch(msp, x_col + dc / 2.0 - 22.0 * sc, col_bot, 22.0 * sc, col_top - col_bot, pattern="ANSI31", scale=10.0)
        x0 = x_col + dc / 2.0
        y0 = y_wp - db / 2.0 if topo != "COL_ONLY" else y_wp

        # تیر قاب (به جز COL_ONLY)
        if topo != "COL_ONLY" and Lb > 10.0:
            bm_len = (Lb + 420.0) * sc
            _rect(msp, x0 + 14.0 * sc, y_wp - db / 2.0, bm_len, db, layer="S-STEEL-MAIN")
            # ورق پیوستگی داخل ستون
            _rect(msp, x_col - dc / 2.0 + 22.0 * sc, y_wp + db / 2.0 - 16.0 * sc, dc - 44.0 * sc, 16.0 * sc, layer="S-STIFFENER")
            _rect(msp, x_col - dc / 2.0 + 22.0 * sc, y_wp - db / 2.0, dc - 44.0 * sc, 16.0 * sc, layer="S-STIFFENER")

        # ورق گاست پخ‌خورده
        ux, uy = math.sin(th_rad), -math.cos(th_rad)
        nx, ny = -uy, ux
        Lb_s, Lc_s = Lb * sc, Lc * sc
        if topo == "COL_ONLY":
            a_h = 0.5 * Lc_s
            t_bend = 0.5 * dc + 70.0 * sc
            t_br0 = t_bend + cl2t * sc
            t_tip = t_br0 + (Lconn + 45.0) * sc
            hw_g = 145.0 * sc
            g_pts = [
                (x0, y0 + a_h),
                (x_col + t_tip * ux + nx * hw_g, y_wp + t_tip * uy + ny * hw_g),
                (x_col + t_tip * ux - nx * hw_g, y_wp + t_tip * uy - ny * hw_g),
                (x0, y0 - a_h),
            ]
        else:
            t_p1 = (x0 + Lb_s - x_col) * ux + (y0 - y_wp) * uy
            t_p2 = (x0 - x_col) * ux + (y0 - Lc_s - y_wp) * uy
            t_bend = max(t_p1, t_p2)
            t_br0 = t_bend + cl2t * sc
            t_tip = t_br0 + (Lconn + 45.0) * sc
            hw_g = 155.0 * sc
            g_pts = [
                (x0, y0),
                (x0 + Lb_s, y0),
                (x_col + t_tip * ux - nx * hw_g, y_wp + t_tip * uy - ny * hw_g),
                (x_col + t_tip * ux + nx * hw_g, y_wp + t_tip * uy + ny * hw_g),
                (x0, y0 - Lc_s),
            ]
        _poly(msp, g_pts, layer="S-PLATE")

        # عضو مهاربند
        s1 = t_br0 + (Lconn + 320.0) * sc
        hw_b = 100.0 * sc
        _poly(msp, [
            (x_col + t_br0 * ux + nx * hw_b, y_wp + t_br0 * uy + ny * hw_b),
            (x_col + s1 * ux + nx * hw_b, y_wp + s1 * uy + ny * hw_b),
            (x_col + s1 * ux - nx * hw_b, y_wp + s1 * uy - ny * hw_b),
            (x_col + t_br0 * ux - nx * hw_b, y_wp + t_br0 * uy - ny * hw_b),
        ], layer="S-STEEL-MAIN")

        # پیچ‌ها یا نماد جوش‌ها
        if is_bolted:
            nr = max(3, min(8, int(r.flange_bolt_rows or 5)))
            for k in range(nr):
                sb = t_br0 + (35.0 + k * (Lconn / max(1, nr - 1))) * sc
                for soff in (-hw_b * 0.55, hw_b * 0.55):
                    msp.add_circle((x_col + sb * ux + nx * soff, y_wp + sb * uy + ny * soff), radius=10.0 * sc, dxfattribs={"layer": "S-BOLT"})
            if str(r.gusset_to_col_method).upper() != "WELDED":
                nc_r = max(3, min(10, int(r.col_bolt_rows or 6)))
                for k in range(nc_r):
                    yb = y0 - (40.0 + k * ((Lc - 80.0) / max(1, nc_r - 1))) * sc
                    msp.add_circle((x0 + 22.0 * sc, yb), radius=9.0 * sc, dxfattribs={"layer": "S-BOLT"})
        else:
            add_fillet_weld_symbol(
                msp, (x_col + (t_br0 + 0.5 * Lconn * sc) * ux + nx * hw_b, y_wp + (t_br0 + 0.5 * Lconn * sc) * uy + ny * hw_b),
                dir_x=1.0, dir_y=1.0, aw_mm=float(r.weld_aw_mm or 8.0),
            )

        if topo != "COL_ONLY" and Lb > 10.0:
            add_fillet_weld_symbol(msp, (x0 + 0.5 * Lb_s, y0), dir_x=1.0, dir_y=-1.0, aw_mm=float(r.aw_beam_mm or 10.0))
            add_linear_dim(msp, (x0, y0), (x0 + Lb_s, y0), distance=-90.0, angle=0.0, override_text=f"Lb={Lb:.0f}")
        if Lc > 10.0:
            y_c_top = (y0 + 0.5 * Lc_s) if topo == "COL_ONLY" else y0
            y_c_bot = (y0 - 0.5 * Lc_s) if topo == "COL_ONLY" else (y0 - Lc_s)
            add_linear_dim(msp, (x0, y_c_bot), (x0, y_c_top), distance=-110.0, angle=90.0, override_text=f"Lc={Lc:.0f}")
            if str(r.gusset_to_col_method).upper() == "WELDED":
                add_fillet_weld_symbol(msp, (x0, 0.5 * (y_c_top + y_c_bot)), dir_x=-1.0, dir_y=-1.0, aw_mm=float(r.aw_col_mm or 8.0))

        # خط آزاد خمش 2t + محور W.P.
        msp.add_line(
            (x_col + t_bend * ux - nx * 210.0 * sc, y_wp + t_bend * uy - ny * 210.0 * sc),
            (x_col + t_bend * ux + nx * 210.0 * sc, y_wp + t_bend * uy + ny * 210.0 * sc),
            dxfattribs={"layer": "S-CENTER", "color": 3},
        )
        msp.add_line((x_col, y_wp), (x_col + s1 * ux, y_wp + s1 * uy), dxfattribs={"layer": "S-CENTER", "color": 1})
        msp.add_circle((x_col, y_wp), radius=14.0 * sc, dxfattribs={"layer": "S-WELD-DIM", "color": 1})
        add_leader_callout(
            msp,
            (x_col + t_bend * ux - nx * 90.0 * sc, y_wp + t_bend * uy - ny * 90.0 * sc),
            (x0 + Lb_s * 0.65, y0 - Lc_s - 90.0),
            340.0,
            f"2t={cl2t:.0f}mm | PL{tg:.0f} ({r.plate_steel})",
        )

    # کادر مشخصات فنی زیر دیتیل
    y_info = y_min + 290.0
    spec_lines = [
        f"BRACE: {grp.brace_section} (QTY={grp.member_count}) | {r.seismic_system} / {r.conn_method}",
        f"DEMANDS: T={r.t_demand_kN:.0f} kN | C={r.c_demand_kN:.0f} kN | Hub={u.get('Hub_kN',0):.0f}, Vub={u.get('Vub_kN',0):.0f}, Huc={u.get('Huc_kN',0):.0f}, Vuc={u.get('Vuc_kN',0):.0f} kN",
        f"GUSSET: PL{tg:.0f}mm ({r.plate_steel}) | Lb={Lb:.0f} x Lc={Lc:.0f} | WHITMORE bw={r.whitmore_width_mm:.0f}mm | 2t={cl2t:.0f}mm",
        f"CONN: {r.flange_angle_spec if is_bolted else f'4xL={Lconn:.0f} aw={r.weld_aw_mm:.0f} ({r.electrode_grade})'} | COL: {r.col_conn_spec} | D/C={r.max_dcr:.2f} {'OK' if r.is_ok else 'NG'}",
    ]
    for i_l, txt in enumerate(spec_lines):
        add_text(msp, txt, x_min + 50.0, y_info - i_l * 44.0, height=22.0, layer="S-TEXT-NOTE")

    add_detail_title(
        msp,
        title=f"BRACING TYPE {grp.type_id} ({topo})",
        scale_text="SCALE 1:10",
        x_center=cx,
        y_line=y_min + 95.0,
        width=min(slot_w * 0.80, 1450.0),
    )


def build_bracing_dxf_sheets(
    mgr: A1SheetManager,
    bracing_summary: Any,
    sheet_code_prefix: str = "S-12",
) -> int:
    """ترسیم کامل شیت‌های اجرایی A1 مهاربندها (S-12-01.. + شیت‌های جدول جامع S-12-SCH1..)."""
    types = list(getattr(bracing_summary, "types", None) or [])
    if not types:
        return 0
    n_sheets = 0
    per_sheet = 3

    for s_idx in range(0, len(types), per_sheet):
        chunk = types[s_idx : s_idx + per_sheet]
        page_no = (s_idx // per_sheet) + 1
        code = f"{sheet_code_prefix}-{page_no:02d}"
        box = mgr.add_sheet(
            sheet_title=f"SEISMIC BRACING GUSSET DETAILS — {chunk[0].type_id} TO {chunk[-1].type_id} ({bracing_summary.config.seismic_system})",
            sheet_code=code,
            scale_label="1:10",
        )
        msp = mgr.msp
        n_sheets += 1
        w_tot = box["x_max"] - box["x_min"]
        slot_w = w_tot / 3.0
        for j, grp in enumerate(chunk):
            sx0 = box["x_min"] + slot_w * j
            _draw_one_bracing_panel(msp, grp, sx0, sx0 + slot_w, box["y_min"], box["y_max"])
            if j > 0:
                msp.add_line((sx0, box["y_min"] + 80.0), (sx0, box["y_max"] - 80.0), dxfattribs={"layer": "S-WELD-DIM"})

    # شیت‌های جدول جامع تیپ‌ها (صفحه‌بندی ۳۰تایی بدون حذف) + یادداشت‌های لرزه‌ای مبحث ۱۰
    rows_per_sch = 30
    for p_i in range(0, len(types), rows_per_sch):
        chunk_t = types[p_i : p_i + rows_per_sch]
        sch_idx = (p_i // rows_per_sch) + 1
        box_s = mgr.add_sheet(
            sheet_title=f"BRACING CONNECTIONS SCHEDULE ({chunk_t[0].type_id}..{chunk_t[-1].type_id}) & SEISMIC NOTES (INBC 10-1401)",
            sheet_code=f"{sheet_code_prefix}-SCH{sch_idx}",
            scale_label="N.T.S",
        )
        n_sheets += 1
        t_rows: List[List[str]] = []
        for g in chunk_t:
            r = g.design_result
            if r is None:
                continue
            conn_s = (
                f"4xL={r.weld_length_mm:.0f} aw={r.weld_aw_mm:.0f}"
                if r.conn_method == "WELDED"
                else f"{r.total_bolts_per_conn}x{r.bolt_name}-{r.bolt_grade}"
            )
            t_rows.append([
                g.type_id, g.topology_kind, g.brace_section, str(g.member_count),
                f"{r.t_demand_kN:.0f}/{r.c_demand_kN:.0f}",
                f"PL{r.gusset_thickness_mm:.0f} ({r.plate_steel})",
                f"{r.L_beam_mm:.0f}x{r.L_col_mm:.0f}",
                conn_s, f"2t={r.hinge_clearance_2t_mm:.0f}",
                f"{r.max_dcr:.2f} {'OK' if r.is_ok else 'NG'}",
            ])
        draw_cad_table(
            mgr.msp, x0=box_s["x_min"] + 120.0, y_top=box_s["y_max"] - 100.0,
            title=f"BRACING SCHEDULE ({bracing_summary.total_braces} BRACES | {bracing_summary.total_connections} CONNS | {len(types)} TYPES | WT={bracing_summary.total_steel_weight_kg:,.0f} KG)",
            headers=["TYPE", "TOPO", "BRACE SECTION", "QTY", "T/C (kN)", "GUSSET", "Lb x Lc (mm)", "BRACE CONN", "2t (mm)", "STATUS"],
            rows=t_rows,
            col_widths=[400, 560, 1180, 320, 740, 800, 780, 960, 480, 580],
            row_h=82.0, hdr_h=102.0, title_h=92.0, text_h=21.0,
        )
        if p_i + rows_per_sch >= len(types):
            ny = box_s["y_min"] + 620.0
            notes = [
                f"GENERAL SEISMIC BRACING NOTES (INBC 10-1401 SEC. 10-3-4 — SYSTEM: {bracing_summary.config.seismic_system}):",
                "1. PROVIDE 2t CLEARANCE BETWEEN BRACE END AND GUSSET FREE BEND LINE FOR OUT-OF-PLANE BUCKLING COMPATIBILITY (FIG. 10-3-4-2-3).",
                "2. PROTECTED ZONES: ENTIRE GUSSET PLATE + BRACE END LENGTH (d) + MIDDLE L/4 OF BRACE — NO FIELD ATTACHMENTS OR TACK WELDS ALLOWED.",
                "3. ALL SEISMIC WELDS SHALL USE E70/E80 ELECTRODES (MIN 27J @ -18C); NEVER COMBINE BOLTS AND WELDS ON THE SAME FAYING INTERFACE.",
                "4. BEAM-TO-COLUMN CONNECTIONS AT GUSSET CORNERS SHALL ACCOMMODATE >= 0.025 RAD ROTATION AND TRANSFER UFM R'u & N'u FORCES.",
                "5. AT CHEVRON INTERSECTIONS, PROVIDE FULL-DEPTH BEARING STIFFENERS AND LATERAL BRACING OF BOTH BEAM FLANGES (SEC. 10-3-4-2-4-2).",
            ]
            for i_n, n_txt in enumerate(notes):
                add_text(mgr.msp, n_txt, box_s["x_min"] + 130.0, ny - i_n * 64.0, height=26.0 if i_n == 0 else 22.0, layer="S-TEXT-NOTE")

    return n_sheets


def export_bracing_dxf(
    bracing_summary: Any,
    filepath: str | Path,
    project_name: str = "SteelPro",
    consultant_name: str = "SteelConnPro Engineering",
) -> Tuple[Path, int]:
    """تولید فایل مستقل AutoCAD DXF شیت‌های S-12 اتصالات مهاربندها."""
    log = get_logger("BracingDXF")
    out_p = Path(filepath)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    with debug_step(f"تولید نقشه DXF اتصالات مهاربندها (S-12): {out_p.name}", "BracingDXF"):
        doc = create_standard_dxf_doc(units_mm=True)
        mgr = A1SheetManager(doc, scale=10.0, project_name=project_name, consultant_name=consultant_name)
        n_sh = build_bracing_dxf_sheets(mgr, bracing_summary, sheet_code_prefix="S-12")
        doc.saveas(out_p)
        log.info(f"✔ فایل DXF مهاربندها ذخیره شد ({n_sh} شیت): {out_p}")
    return out_p, n_sh
