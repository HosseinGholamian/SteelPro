# -*- coding: utf-8 -*-
"""
test_phase1.py
تست زنده فاز ۱ روی مدل باز در ETABS 22 + ذخیره و بازخوانی Snapshot آفلاین
"""

from pathlib import Path
from core.etabs_client import EtabsClient
from core.extractors import ModelExtractor
from core.logger import get_diagnostics, get_log_file_path, setup_logging
from core.models import StructuralModelSnapshot


def main() -> None:
    setup_logging()
    client = EtabsClient()

    print("=" * 65)
    print("تست فاز ۱B: اتصال مستقل از نسخه + Auto-Mapper + استخراج کامل")
    print("=" * 65)

    client.connect_active(enforce_kn_m=True)
    extractor = ModelExtractor(client)
    snap = extractor.extract_full_snapshot(auto_map=True, extract_forces=True)

    # ذخیره Snapshot و تست بارگذاری مجدد آفلاین
    out_json = Path("Report") / "snapshot_phase1_test.json"
    snap.save_json(out_json)
    reloaded = StructuralModelSnapshot.load_json(out_json)

    print("\n--- خلاصه مدل استخراج‌شده ---")
    print(f"نسخه ETABS : {reloaded.etabs_version}")
    print(f"فایل مدل   : {reloaded.model_filename}")
    print(f"واحدها     : {reloaded.units}")
    print(f"مصالح      : {list(reloaded.materials.keys())}")
    print(f"مقاطع      : {len(reloaded.sections)} (معتبر: {sum(1 for s in reloaded.sections.values() if s.is_valid_geometry)})")
    print(f"تیرها      : {len(reloaded.beams)} | ستون‌ها: {len(reloaded.columns)} | مهاربندها: {len(reloaded.braces)} | گره‌ها: {len(reloaded.joints)}")

    print("\n--- نگاشت خودکار بارها (Auto-Mapper) ---")
    lm = reloaded.load_mapping
    print(f"Dead       : {lm.dead_cases}")
    print(f"Live 100%  : {lm.live_full_cases}")
    print(f"Live 50%   : {lm.live_reduced_cases}")
    print(f"Snow       : {lm.snow_cases}")
    print(f"Quake X    : {lm.quake_x_combos[:6]} (کل: {len(lm.quake_x_combos)})")
    print(f"Quake Y    : {lm.quake_y_combos[:6]} (کل: {len(lm.quake_y_combos)})")
    print(f"Tashdid X  : {lm.tashdid_x_combos[:6]} (کل: {len(lm.tashdid_x_combos)})")
    print(f"Tashdid Y  : {lm.tashdid_y_combos[:6]} (کل: {len(lm.tashdid_y_combos)})")

    print("\n--- نمونه ۳ تیر اول ---")
    for bm in list(reloaded.beams.values())[:3]:
        sec = bm.section
        dims = f"d={sec.d*1000:.0f}, bf={sec.bf*1000:.0f}, tf={sec.tf*1000:.1f}, tw={sec.tw*1000:.1f} [{sec.source}]" if sec else "N/A"
        print(f"  {bm.story} | {bm.label} ({bm.name}) | {bm.section_name} | dir={bm.direction} | {bm.pin_status} | qu={bm.qu_seismic:.2f} kN/m | {dims}")

    print("\n--- نمونه ۳ ستون اول ---")
    for col in list(reloaded.columns.values())[:3]:
        sec = col.section
        fam = f"{sec.shape_family} [{sec.source}]" if sec else "N/A"
        print(f"  {col.story} | {col.label} ({col.name}) | {col.section_name} ({fam}) | angle={col.local_angle_deg}° | Pu_tash_X(mid)={col.pu_tashdid_x['mid']:.1f} kN")

    print("\n--- گزارش دیباگ ---")
    print(get_diagnostics().summary_text())
    print(f"\nفایل Snapshot ذخیره شد: {out_json.resolve()}")
    print(f"فایل لاگ کامل دیباگ   : {get_log_file_path()}")


if __name__ == "__main__":
    main()