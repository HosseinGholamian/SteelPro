# -*- coding: utf-8 -*-
"""
test_step2a_api.py
راستی‌آزمایی آفلاین کل ۱۰ اندپوینت ui_web/backend_api.py روی Snapshot زاگرس
"""

import json
from ui_web.backend_api import SteelConnBridgeAPI


def main() -> None:
    api = SteelConnBridgeAPI()

    r_snap = api.load_snapshot_dialog("Report/snapshot_phase1_test.json")
    assert r_snap["ok"], r_snap

    r_cat = api.get_preprocessor_catalog("ST37")
    assert r_cat["ok"] and len(r_cat["data"]["catalog"]) == 7

    r_des = api.run_connection_design({
        "conn_type_x": "RBS", "ductility_x": "SMF",
        "conn_type_y": "TREE_SPLICE", "ductility_y": "IMF",
        "beam_limit": 150, "max_plate_thickness_mm": 40,
    })
    assert r_des["ok"], r_des

    r_sc = api.run_scwb_check(1.0)
    assert r_sc["ok"], r_sc

    r_pz = api.run_panel_zone_check(False)
    assert r_pz["ok"], r_pz

    r_plan = api.get_floor_plan()
    assert r_plan["ok"], r_plan

    r_st = api.run_stiffeners_and_bracing()
    assert r_st["ok"], r_st

    r_bom = api.run_bom_and_nesting("6000x1500", False)
    assert r_bom["ok"], r_bom
    t0 = r_bom["data"]["thickness_rows"][0]["thickness_mm"]
    r_cm = api.get_sheet_cutmap(t0, 1)
    assert r_cm["ok"], r_cm

    r_ebf = api.calc_ebf_link_quick({"d_mm": 500, "bf_mm": 220, "tf_mm": 20, "tw_mm": 12, "e_m": 1.1, "vu_kN": 520})
    assert r_ebf["ok"], r_ebf

    # تأیید تبدیل‌پذیری ۱۰۰٪ به JSON
    for obj in (r_snap, r_cat, r_des, r_sc, r_pz, r_plan, r_st, r_bom, r_cm, r_ebf):
        json.dumps(obj, ensure_ascii=False)

    print("=" * 75)
    print("تست کامل گام ۲A با موفقیت انجام شد:")
    print(f"  Snapshot : {r_snap['data']['snapshot_summary']['beams_fixed']} تیر گیردار در {len(r_snap['data']['snapshot_summary']['stories'])} طبقه")
    print(f"  Design   : {r_des['data']['total_beams_designed']} تیر -> {r_des['data']['total_types_created']} تیپ")
    print(f"  SCWB     : {r_sc['data']['passed']} قبول از {r_sc['data']['total']} گره")
    print(f"  PanelZone: {r_pz['data']['total']} گره | ورق مضاعف: {r_pz['data']['need_doubler']} | پیوستگی: {r_pz['data']['need_continuity']}")
    print(f"  FloorPlan: طبقه {r_plan['data']['story']} ({len(r_plan['data']['beams'])} تیر، {len(r_plan['data']['joints'])} گره)")
    print(f"  Bracing  : {len(r_st['data']['gussets'])} ورق گاست | EBF Vn={r_ebf['data']['vn_link_kN']} kN")
    print(f"  BOM/Cut  : {r_bom['data']['summary']['total_sheets']} شیت | {len(r_cm['data']['placements'])} قطعه روی شیت ۱")
    print("=" * 75)


if __name__ == "__main__":
    main()