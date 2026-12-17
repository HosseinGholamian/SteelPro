# -*- coding: utf-8 -*-
"""
test_phase1c.py
تست امن فاز ۱C: پیش‌نمایش Pre-Processor (مقاطع + ترکیب‌بارها) و پیش‌نمایش زیرمدل‌های drift/tashdid/ro
"""

from core.etabs_client import EtabsClient
from core.extractors import auto_map_loads
from core.injector import EtabsInjector
from core.logger import get_diagnostics, setup_logging
from core.model_cloner import SeismicModelCloner


APPLY_TO_ETABS = False      # اگر True کنی، مصالح/مقاطع/ترکیب‌بارهای نمونه را وارد ETABS می‌کند
CREATE_SUBMODELS = False    # اگر True کنی، پوشه‌های drift/tashdid/ro را کنار فایل اصلی می‌سازد


def main() -> None:
    setup_logging()
    client = EtabsClient()
    client.connect_active(enforce_kn_m=True)

    # ۱) پیش‌نمایش بارهای زلزله فعلی و پلن زیرمدل‌های drift / tashdid / ro
    cloner = SeismicModelCloner(client)
    seismic_loads = cloner.inspect_seismic_loads()
    print("\n--- بارهای زلزله شناسایی‌شده در مدل باز ---")
    for ld in seismic_loads:
        print(f"  {ld.name:12s} | {ld.kind:18s} | dir={ld.direction} | val={ld.current_value:.5f} | k={ld.k_exponent:.3f}")

    configs = cloner.build_standard_2800_configs(
        omega_x=3.0, omega_y=3.0,
        rho_x=1.2, rho_y=1.2,
        drift_scale_x=0.75, drift_scale_y=0.75,  # نمونه برای پیش‌نمایش
        run_analysis=False,
    )
    plan = cloner.preview_clone_plan(configs)
    print("\n--- پیش‌نمایش تغییرات زیرمدل‌های ۲۸۰۰ (Dry-Run) ---")
    for sub_name, lines in plan.items():
        print(f"  [{sub_name}] ({len(lines)} بار قابل تغییر):")
        for ln in lines[:4]:
            print(f"    - {ln}")

    # ۲) پیش‌نمایش Pre-Processor (مقاطع + ترکیب‌بارهای مبحث ۶)
    injector = EtabsInjector(client)
    sample_secs = injector.generate_preset_sections(
        material="ST37",
        include_ipe=True,
        include_ipb=False,
        box_sizes_mm=[(250, 12), (300, 15), (350, 20)],
        pg_specs_mm=[(400, 150, 15, 10), (500, 200, 15, 10)],
    )
    print(f"\n--- پیش‌نمایش مقاطع Pre-Processor ({len(sample_secs)} مقطع) ---")
    for sp in sample_secs[-5:]:
        print(f"  {sp.name:20s} | {sp.shape:4s} | A={sp.calc_area_cm2():.1f} cm² | w={sp.calc_weight_kg_m():.1f} kg/m")

    lm = auto_map_loads(client)
    ex_names = [ld.name for ld in seismic_loads if ld.direction == "X"][:1]
    ey_names = [ld.name for ld in seismic_loads if ld.direction == "Y"][:1]
    combos = injector.preview_inbc6_combos(
        dead=lm.dead_cases, live_full=lm.live_full_cases,
        live_red=lm.live_reduced_cases, snow=lm.snow_cases,
        ex_cases=ex_names, ey_cases=ey_names,
        omega_x=3.0, omega_y=3.0, rho_x=1.0, rho_y=1.0,
    )
    print(f"\n--- پیش‌نمایش ترکیب‌بارهای مبحث ۶ ({len(combos)} ترکیب شامل تشدید Ω0) ---")
    for cname in list(combos.keys())[:6]:
        print(f"  {cname}: {combos[cname]}")

    if APPLY_TO_ETABS:
        injector.inject_standard_materials(["ST37"])
        injector.inject_sections(sample_secs)
        injector.inject_load_combos(combos, overwrite=False)

    if CREATE_SUBMODELS:
        res_list = cloner.create_submodels(configs)
        for r in res_list:
            print(f"✔ ساخته شد: {r.output_edb_path} ({len(r.updated_loads)} بار)")

    print("\n" + get_diagnostics().summary_text())


if __name__ == "__main__":
    main()