# -*- coding: utf-8 -*-
"""
test_phase3c.py
تست آفلاین فاز ۳C:
  - تشخیص خودکار سخت‌کننده عرضی و ورق مضاعف تیرها
  - تشخیص توپولوژی مهاربندهای Snapshot + طراحی ورق گاست مهاربند
  - تست طراحی تیر پیوند EBF + پیش‌نمایش زیرمدل نصف‌دهانه EBF + کنترل شورون CBF
"""

from pathlib import Path

from config.project_config import DesignParameters, ProjectConfig
from core.logger import setup_logging
from core.models import MaterialProps, SectionGeometry, StructuralModelSnapshot
from design.beam_stiffeners import analyze_beam_stiffeners_all
from design.bracing import (
    EBFSubModelBuilder,
    EBFSubModelSpec,
    design_cbf_chevron_beam,
    design_ebf_link,
    design_gusset_plate,
    detect_braced_bays,
)
from grouping.typifier import ConnectionTypifier


def main() -> None:
    setup_logging()
    snap = StructuralModelSnapshot.load_json(Path("Report") / "snapshot_phase1_test.json")

    params = DesignParameters(
        conn_type_x="RBS",
        ductility_x="SMF",
        conn_type_y="TREE_SPLICE",
        ductility_y="IMF",
        allowed_bolts=["M20", "M22", "M24", "M27", "M30"],
        available_plate_thicknesses_mm=[8, 10, 12, 15, 20, 25, 30, 35, 40, 45, 50],
    )
    cfg = ProjectConfig(project_name="Phase3C_Test", design=params)

    # ۱. اسکن نیاز به سخت‌کننده عرضی و ورق مضاعف برای ۲۰۰ تیر نمونه
    sample_beams = [
        b.name for b in snap.beams.values()
        if b.pin_status == "Fixed" and b.direction in ("X", "Y") and b.section and b.section.is_valid_geometry
    ][:200]
    typ_summary = ConnectionTypifier(cfg).run(snap, beam_filter=sample_beams)
    stiff_res = analyze_beam_stiffeners_all(snap, params, typ_summary.beam_results, beam_filter=sample_beams)

    n_none = sum(1 for r in stiff_res if r.recommendation == "NONE")
    n_trans = sum(1 for r in stiff_res if r.recommendation == "TRANSVERSE_STIFFENER")
    n_doub = sum(1 for r in stiff_res if r.recommendation == "WEB_DOUBLER")

    print("=" * 90)
    print(f"۱. اسکن تقویت جان تیرها ({len(stiff_res)} تیر): بدون نیاز={n_none} | سخت‌کننده عرضی={n_trans} | ورق مضاعف={n_doub}")
    for r in [x for x in stiff_res if x.recommendation != "NONE"][:6]:
        if r.need_transverse_stiffener:
            det = f"سخت‌کننده {r.stiffener_width_mm:.0f}x{r.stiffener_thickness_mm:.0f}mm @ a={r.stiffener_spacing_mm:.0f}mm"
        else:
            det = f"ورق مضاعف {r.doubler_sides}x PL{r.doubler_thickness_each_mm:.0f}mm"
        print(f"   {r.story:10s} | {r.beam_label:6s} | {r.beam_section:12s} | h/tw={r.h_over_tw:5.1f} | Vu={r.vu_demand_kN:6.0f} kN -> {det}")

    # ۲. تشخیص توپولوژی مهاربندها و طراحی ورق گاست روی مهاربندهای واقعی Snapshot
    braced_nodes = detect_braced_bays(snap)
    print("\n" + "=" * 90)
    print(f"۲. مهاربندهای مدل: {len(snap.braces)} مهاربند | گره‌های میانی مهاربند-تیر شناسایی‌شده: {len(braced_nodes)}")
    for bn in braced_nodes[:5]:
        print(f"   {bn.story:10s} | {bn.beam_label:6s} ({bn.beam_section}) | نوع={bn.pattern_type} | مهاربندها={bn.brace_names}")

    valid_braces = [br for br in snap.braces.values() if br.section and br.section.area > 0][:5]
    print("\n--- طراحی نمونه ورق گاست روی مهاربندهای واقعی مدل ---")
    for br in valid_braces:
        gp = design_gusset_plate(br, params)
        print(
            f"   {gp.story:10s} | {gp.brace_label:6s} | {gp.brace_section:16s} | "
            f"Tu={gp.t_demand_kN:6.0f} kN | جوش {gp.weld_lines}x L={gp.weld_length_mm:.0f}mm (aw={gp.weld_aw_mm:.0f}) | "
            f"گاست t={gp.gusset_thickness_mm:.0f}mm (2t={gp.hinge_clearance_2t_mm:.0f}mm) | OK={gp.is_ok}"
        )

    # ۳. تست طراحی تیر پیوند EBF (نمونه PLG500 مشابه مدل EBF) + پیش‌نمایش زیرمدل نصف‌دهانه
    print("\n" + "=" * 90)
    print("۳. تست طراحی تیر پیوند مهاربند واگرا (EBF Link — نمونه PLG500، طول پیوند e=1.10m)")
    plg500 = SectionGeometry(
        name="PLG500", shape_family="I", d=0.50, bf=0.22, tf=0.020, tw=0.012,
        area=2 * 0.22 * 0.02 + 0.46 * 0.012,
        z33=0.22 * 0.02 * (0.50 - 0.02) + 0.25 * 0.012 * (0.46 ** 2),
    )
    st37 = MaterialProps(name="ST37", fy=240_000.0, fu=370_000.0, efy=276_000.0, efu=425_500.0)
    ebf_res = design_ebf_link("Link_PLG500", plg500, st37, link_length_e_m=1.10, params=params, vu_analysis_kN=520.0)
    print(
        f"   کلاس پیوند: {ebf_res.link_class} (ρ={ebf_res.rho_e}) | Vn={ebf_res.vn_link_kN:.0f} kN | "
        f"نیروی زیرمدل نصف‌دهانه: Vu_out={ebf_res.vu_outside_brace_beam_kN:.0f} kN, Mu_end={ebf_res.mu_outside_end_kNm:.0f} kN·m"
    )
    print(
        f"   سخت‌کننده انتهایی: {ebf_res.end_stiffener_sides}x {ebf_res.end_stiffener_width_mm:.0f}x{ebf_res.end_stiffener_thickness_mm:.0f}mm | "
        f"سخت‌کننده میانی: {ebf_res.inter_stiffener_sides}x {ebf_res.inter_stiffener_width_mm:.0f}x{ebf_res.inter_stiffener_thickness_mm:.0f}mm @ {ebf_res.inter_stiffener_spacing_mm:.0f}mm"
    )
    for note in ebf_res.notes:
        print(f"   ↳ {note}")

    # پیش‌نمایش Dry-Run سازنده زیرمدل نصف‌دهانه EBF
    sub_spec = EBFSubModelSpec(
        submodel_name="EBF_HalfBay_AxisA",
        keep_frame_names=["C1", "C2", "B_out_1", "B_out_2", "D1", "D2"],
        pinned_support_points=["P_Base", "P_St1", "P_St2"],
        link_tip_loads=[("P_LinkTip_St1", ebf_res.vu_outside_brace_beam_kN, 0.0, ebf_res.mu_outside_end_kNm)],
    )
    print("\n" + EBFSubModelBuilder.preview_plan(sub_spec))

    # ۴. تست نمونه کنترل شورون CBF روی اولین گره شورون یافت‌شده (اگر وجود داشت)
    chev_nodes = [n for n in braced_nodes if n.pattern_type == "CBF_CHEVRON"]
    if chev_nodes:
        cn = chev_nodes[0]
        bm_c = snap.beams[cn.beam_name]
        br_c = snap.braces[cn.brace_names[0]]
        if bm_c.section and bm_c.section.is_valid_geometry and br_c.section and br_c.section.area > 0:
            cv = design_cbf_chevron_beam(bm_c, br_c, params)
            print("\n" + "=" * 90)
            print(
                f"۴. کنترل شورون CBF واقعی ({cv.beam_section} + {cv.brace_section}): "
                f"P_unb={cv.p_unbalanced_vertical_kN:.0f} kN | H1-1 DCR={cv.interaction_dcr:.2f} | OK={cv.is_ok} | "
                f"سخت‌کننده اتکایی={cv.bearing_stiffener.stiffener_needed if cv.bearing_stiffener else False}"
            )


if __name__ == "__main__":
    main()