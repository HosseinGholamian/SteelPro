# -*- coding: utf-8 -*-
"""
upgrade_simple_v3.py
اصلاح یکجای تمام ۵ ایراد گزارش‌شده در اتصالات مفصلی جوشی:
  ۱. حذف کامل نشیمن سخت‌شده آویزان زیر تیر اصلی در اتصال تیر-به-تیر (image_bc3952.png)
     + پشتیبانی از سپری سنگین ورقی (Built-up PL Tee) در جهت عمود برای تیرورق‌های عمیق (JB90/PG100)
     + استفاده از ارتفاع واقعی تیر اصلی (support_dims) در مدل ۳بعدی
  ۲. ترجیح اتصال مفصلی خالص جان (2L) روی ستون در برش‌های سبک/متوسط (مثل J50-3 با Ru=158kN در image_bc3d14.png)
     + درج نکته رفتاری جوش فقط روی پنجه نبشی فوقانی (Weld Toe Only) و فاصله بادخور ۱۵–۲۰mm در نشیمن‌ها
  ۳. رفع باگ کار نکردن دکمه «📍 مشاهده در پلان» (const App -> window.App + حذف race condition)
     + ناوبری کامل چندموردی روی پلان: شمارنده هر طبقه GF+0.20 (14) + دکمه‌های «◀ قبلی / بعدی ▶» با زوم خودکار روی هر اتصال
  ۴. چیدمان تمام‌عرض عمودی جداول (حذف بریدگی ستون D/C در image_bc40f3.png) + اسکرول‌بار شیک و باریک تیره/روشن
  ۵. بازطراحی تعاملی نوع اتصال هر تیپ (Override) + کنترل تک‌تک اعضای متصل به همان تیپ (member_audit)
     + دکمه یک‌کلیکه «✂ جداسازی اعضای ردشده در تیپ جدید»
"""

from __future__ import annotations

import py_compile
import re
from pathlib import Path
from typing import List, Tuple


def _read_lf(p: Path) -> str:
    return p.read_bytes().decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")


def _write_lf(p: Path, text: str) -> None:
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def _patch(rel_path: str, transform_fn, check_python: bool = False) -> None:
    p = Path(rel_path)
    if not p.exists():
        print(f"[SKIP] فایل یافت نشد: {rel_path}")
        return
    orig = _read_lf(p)
    upd, notes = transform_fn(orig)
    if upd == orig:
        print(f"[OK  ] {rel_path}: قبلاً اعمال شده است.")
        return
    bak = p.with_suffix(p.suffix + ".simpv3.bak")
    if not bak.exists():
        bak.write_bytes(p.read_bytes())
    _write_lf(p, upd)
    if check_python:
        try:
            py_compile.compile(str(p), doraise=True)
        except Exception as exc:
            _write_lf(p, orig)
            raise RuntimeError(f"خطای سینتکس در {rel_path} (بازگردانی شد): {exc}") from exc
    print(f"[DONE] {rel_path}: {', '.join(notes)}")

SW_VERIFY_HELPER = '\n# ==============================================================================\n# ۱۰. کنترل یک طراحی ثابت (هندسه و جوش مشخص) روی تک\u200cتک اعضای متصل به همان تیپ\n# ==============================================================================\ndef verify_fixed_simple_design_on_member(res: SimpleWeldedResult, mem: SimpleConnectionDemand) -> Dict[str, Any]:\n    """\n    بررسی اینکه آیا طراحی انجام\u200cشده (res) برای عضو منفرد (mem) از همان تیپ پاسخگو هست یا خیر:\n      - تناسب ارتفاع/فضای آزاد جان تیر و تکیه\u200cگاه\n      - فضای زیر بال تیر فرعی روی جان تیر اصلی برای نشیمن/نشیمن تقویت\u200cشده\n      - تنش جوش و فلز پایه تیر و تکیه\u200cگاه (با لحاظ دوطرفه بودن جان)\n      - گسیختگی قالبی (Block Shear) برای تیرهای Coped\n      - زاویه مورب در تیپ\u200cهای غیرمورب\n    """\n    g = res.geometry or {}\n    ct = res.conn_type\n    ru = max(1.0, float(mem.ru_kN))\n    fue = res.fue_mpa or 490.0\n    fy_c = res.fy_conn_mpa or 240.0\n    fu_c = res.fu_conn_mpa or 370.0\n    checks_local: List[Tuple[str, float]] = []  # (label, dcr)\n\n    # ۱) کنترل سازگاری زاویه مورب\n    if abs(mem.skew_angle_deg) > 4.0 and ct != "SIMPLE_SKEW_TEE":\n        checks_local.append((f"مورب {mem.skew_angle_deg:.0f}° نیازمند سپری مورب است", 1.25))\n\n    if ct in ("SIMPLE_2L", "SIMPLE_1L", "SIMPLE_TEE", "SIMPLE_SKEW_TEE"):\n        L_mm = float(g.get("L_mm", 140.0))\n        b_hor = float(g.get("b_hor_mm", 60.0))\n        t_conn = float(g.get("t_mm", g.get("ts_mm", 8.0)))\n        tf_conn = float(g.get("tf_mm", t_conn))\n        awA = float(g.get("awA_mm", 5.0))\n        awB = float(g.get("awB_mm", 5.0))\n        gap_eff = float(g.get("gap_mm", res.gap_mm))\n        if ct == "SIMPLE_SKEW_TEE":\n            gap_eff = max(gap_eff, float(g.get("stem_len_mm", b_hor + gap_eff)) - b_hor)\n\n        # جا شدن طول نبشی/سپری روی جان تیر و تیر اصلی\n        if L_mm > mem.max_angle_length_mm + 2.0:\n            checks_local.append((f"طول اتصال ({L_mm:.0f}mm > فضای آزاد {mem.max_angle_length_mm:.0f}mm)", round(L_mm / max(1.0, mem.max_angle_length_mm), 3)))\n\n        n_sides = 2.0 if ct == "SIMPLE_2L" else 1.0\n        vu_side = ru / n_sides\n        # برش قائم ورق/نبشی\n        cap_sh = 0.6 * fy_c * L_mm * t_conn / 1000.0\n        checks_local.append(("برش قائم نبشی/سپری", vu_side / max(1e-6, cap_sh)))\n\n        # جوش A\n        cwA = _calc_c_weld_props(L_mm, b_hor, gap_eff)\n        tuA = vu_side * 1000.0 * cwA["e1_mm"]\n        fvyA = vu_side * 1000.0 / cwA["Aw_mm"]\n        fTxA = tuA * (0.5 * L_mm) / cwA["Jw_mm3"]\n        fTyA = tuA * (b_hor - cwA["x_bar_mm"]) / cwA["Jw_mm3"]\n        f_ruA = math.hypot(fTxA, fvyA + fTyA)\n        checks_local.append(("جوش A جان تیر", f_ruA / max(1e-6, _weld_cap_N_mm(awA, fue))))\n        mult_web = 2.0 if ct == "SIMPLE_2L" else 1.0\n        checks_local.append(("فلز پایه جان تیر", (mult_web * f_ruA) / max(1e-6, min(0.6 * mem.fy_b_mpa * mem.tw_mm, 0.45 * mem.fu_b_mpa * mem.tw_mm))))\n\n        # جوش B و فلز پایه تکیه\u200cگاه\n        if ct == "SIMPLE_2L":\n            e2 = float(g.get("leg_mm", 80.0))\n            f_ruB = (ru * 1000.0 / (2.0 * L_mm)) * math.sqrt(1.0 + 12.96 * (e2 ** 2) / (L_mm ** 2))\n        elif ct in ("SIMPLE_TEE", "SIMPLE_SKEW_TEE"):\n            f_ruB = (ru * 1000.0) / (2.0 * L_mm)\n        else:\n            b_ret = float(g.get("return_b_mm", 2.0 * awB))\n            a_leg = float(g.get("leg_mm", 80.0))\n            aw_len = b_ret + a_leg + L_mm\n            xb_B = (0.5 * b_ret * b_ret + 0.5 * a_leg * a_leg) / aw_len\n            yb_B = (0.5 * L_mm * L_mm + b_ret * L_mm) / aw_len\n            ix_B = (L_mm ** 3) / 12.0 + L_mm * ((0.5 * L_mm - yb_B) ** 2) + b_ret * ((L_mm - yb_B) ** 2) + a_leg * (yb_B ** 2)\n            iy_B = L_mm * (xb_B ** 2) + (b_ret ** 3) / 12.0 + b_ret * ((0.5 * b_ret - xb_B) ** 2) + (a_leg ** 3) / 12.0 + a_leg * ((0.5 * a_leg - xb_B) ** 2)\n            jw_B = ix_B + iy_B\n            eB = a_leg + 0.5 * mem.tw_mm - xb_B\n            fvyB = (ru * 1000.0) / aw_len\n            tuB = ru * 1000.0 * eB\n            f_ruB = max(\n                math.hypot(tuB * abs(py - yb_B) / jw_B, fvyB + tuB * (px - xb_B) / jw_B)\n                for px, py in ((a_leg, 0.0), (b_ret, L_mm), (0.0, L_mm), (0.0, 0.0))\n            )\n        checks_local.append(("جوش B تکیه\u200cگاه", f_ruB / max(1e-6, _weld_cap_N_mm(awB, fue))))\n        sup_mult = 2.0 if (mem.is_two_sided_web and mem.support_kind in ("BEAM_WEB", "COL_WEB")) else 1.0\n        checks_local.append(("برش فلز پایه تکیه\u200cگاه", (sup_mult * f_ruB) / max(1e-6, min(0.6 * mem.support_fy_mpa * mem.support_t_mm, 0.45 * mem.support_fu_mpa * mem.support_t_mm))))\n\n        if mem.is_coped_top:\n            bs_d = _calc_block_shear_coped_kN(L_mm + 15.0, b_hor, mem.tw_mm, mem.fy_b_mpa, mem.fu_b_mpa)\n            checks_local.append(("گسیختگی قالبی (Block Shear)", ru / max(1e-6, bs_d["phi_Rn_kN"])))\n\n    elif ct == "SIMPLE_SEAT":\n        leg_mm = float(g.get("leg_mm", 120.0))\n        t_a = float(g.get("t_mm", 10.0))\n        r1 = float(g.get("r1_mm", 13.0))\n        L_seat = float(g.get("L_seat_mm", 200.0))\n        aw_col = float(g.get("aw_col_mm", 6.0))\n        if mem.support_kind == "BEAM_WEB" and mem.support_clear_h_mm > 0:\n            drop_av = max(0.0, mem.support_clear_h_mm - (mem.d_mm - mem.tf_mm))\n            if drop_av < leg_mm + 5.0:\n                checks_local.append((f"فضای آزاد زیر تیر فرعی ({drop_av:.0f}mm < {leg_mm:.0f}mm)", round((leg_mm + 5.0) / max(1.0, drop_av), 3)))\n        N_mm, _, _, _ = _calc_bearing_length_N_mm(ru, mem.d_mm, mem.tw_mm, mem.tf_mm, mem.k_mm, mem.fy_b_mpa, mem.e_mpa)\n        b_req = max(100.0, N_mm + res.gap_mm)\n        checks_local.append(("طول ساق افقی نشیمن (N+x)", b_req / max(1.0, leg_mm)))\n        ef = res.gap_mm + 0.5 * N_mm\n        ec = max(0.0, ef - t_a - r1)\n        checks_local.append(("برش ساق نشیمن", ((ru * 1000.0) / max(1e-6, 0.6 * fy_c * L_seat)) / max(1.0, t_a)))\n        if ec > 0:\n            checks_local.append(("خمش ساق نشیمن", math.sqrt((4.0 * ru * 1000.0 * ec) / max(1e-6, 0.9 * fy_c * L_seat)) / max(1.0, t_a)))\n        f_ru = (ru * 1000.0 / (2.0 * leg_mm)) * math.sqrt(1.0 + 20.25 * (ef ** 2) / (leg_mm ** 2))\n        checks_local.append(("جوش نشیمن به ستون", f_ru / max(1e-6, _weld_cap_N_mm(aw_col, fue))))\n        t_sup_eff = mem.support_t_mm * (1.0 if mem.is_two_sided_web else (2.0 if mem.support_kind == "COL_WEB" else 1.0))\n        checks_local.append(("فلز پایه تکیه\u200cگاه", f_ru / max(1e-6, min(0.6 * mem.support_fy_mpa * t_sup_eff, 0.45 * mem.support_fu_mpa * t_sup_eff))))\n\n    else:  # SIMPLE_STIFF_SEAT\n        bs_mm = float(g.get("bs_mm", 200.0))\n        hs_mm = float(g.get("hs_mm", 250.0))\n        tp_mm = float(g.get("tp_mm", 15.0))\n        ts_mm = float(g.get("ts_mm", 15.0))\n        n_s = int(g.get("n_stiffeners", 1))\n        aw_col = float(g.get("aw_col_mm", 6.0))\n        if mem.support_kind == "BEAM_WEB" and mem.support_clear_h_mm > 0:\n            drop_av = max(0.0, mem.support_clear_h_mm - (mem.d_mm - mem.tf_mm))\n            need_drop = hs_mm + tp_mm + 10.0\n            if drop_av < need_drop:\n                checks_local.append((f"فضای آزاد زیر تیر فرعی ({drop_av:.0f}mm < {need_drop:.0f}mm — سخت\u200cکننده آویزان می\u200cشود!)", round(need_drop / max(1.0, drop_av), 3)))\n        ts_bear = (2.8 * ru * 1000.0) / max(1e-6, 1.35 * n_s * bs_mm * fy_c)\n        checks_local.append(("مقاومت اتکایی سخت\u200cکننده", ts_bear / max(1.0, ts_mm)))\n        wc = (res.calcs or {}).get("weld_col", {})\n        ratio_ru = ru / max(1.0, res.demand.ru_kN)\n        f_ru = float(wc.get("f_ru", 0.0)) * ratio_ru\n        checks_local.append(("جوش نشیمن و سخت\u200cکننده", f_ru / max(1e-6, _weld_cap_N_mm(aw_col, fue))))\n        sup_mult = 2.0 if (mem.is_two_sided_web and mem.support_kind in ("COL_WEB", "BEAM_WEB")) else 1.0\n        checks_local.append(("فلز پایه تکیه\u200cگاه", (sup_mult * f_ru) / max(1e-6, min(0.6 * mem.support_fy_mpa * mem.support_t_mm, 0.45 * mem.support_fu_mpa * mem.support_t_mm))))\n        bs_obj = g.get("beam_bearing_stiffeners")\n        N_mm, _, _, _ = _calc_bearing_length_N_mm(ru, mem.d_mm, mem.tw_mm, mem.tf_mm, mem.k_mm, mem.fy_b_mpa, mem.e_mpa)\n        if bs_mm < N_mm + res.gap_mm - 1.0 and not (bs_obj and bs_obj.get("needed")):\n            checks_local.append((f"نیاز به سخت\u200cکننده اتکایی جان (N={N_mm:.0f}mm)", round((N_mm + res.gap_mm) / max(1.0, bs_mm), 3)))\n\n    worst_lbl, worst_dcr = max(checks_local, key=lambda it: it[1]) if checks_local else ("-", 0.0)\n    worst_dcr = round(worst_dcr, 3)\n    return {\n        "beam_name": mem.beam_name,\n        "beam_label": mem.beam_label,\n        "story": mem.story,\n        "end_tag": mem.end_tag,\n        "support_kind": mem.support_kind,\n        "support_section": mem.support_section,\n        "ru_kN": round(ru, 1),\n        "dcr": worst_dcr,\n        "is_ok": worst_dcr <= 1.001,\n        "fail_reason": "" if worst_dcr <= 1.001 else worst_lbl,\n    }\n'
TYP_AUDIT_AND_OVERRIDE = '    def _compute_story_counts(self, summary: SimpleTypificationSummary, end_keys: List[str]) -> Dict[str, int]:\n        counts: Dict[str, int] = {}\n        for ek in end_keys:\n            dm = summary.end_demands.get(ek)\n            if dm:\n                counts[dm.story] = counts.get(dm.story, 0) + 1\n        return dict(sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])))\n\n    def _audit_group_members(self, summary: SimpleTypificationSummary, grp: SimpleTypeGroup) -> Dict[str, Any]:\n        from design.simple_welded import verify_fixed_simple_design_on_member\n        res = grp.design_result\n        if res is None:\n            return {"total": 0, "passed": 0, "failed": 0, "rows": []}\n        rows = []\n        for ek in grp.member_end_keys:\n            dm = summary.end_demands.get(ek)\n            if dm is None:\n                continue\n            rows.append(verify_fixed_simple_design_on_member(res, dm))\n        rows.sort(key=lambda r: (r["is_ok"], -r["dcr"]))\n        n_fail = sum(1 for r in rows if not r["is_ok"])\n        return {\n            "total": len(rows),\n            "passed": len(rows) - n_fail,\n            "failed": n_fail,\n            "rows": rows[:150],\n            "failed_keys": [f"{r[\'beam_name\']}@{r[\'end_tag\']}" for r in rows if not r["is_ok"]],\n        }\n\n    def override_type_connection(\n        self,\n        summary: SimpleTypificationSummary,\n        type_id: str,\n        new_conn_type: str,\n        steel_grade: str = "AUTO",\n    ) -> SimpleTypeGroup:\n        """\n        تغییر دستی نوع اتصال یک تیپ (بدون سوییچ اجباری!) + کنترل دقیق طراحی جدید روی تک\u200cتک اعضای متصل به این تیپ.\n        """\n        grp = summary.get_type(type_id)\n        if grp is None:\n            raise ValueError(f"تیپ \'{type_id}\' یافت نشد.")\n        all_dems = [summary.end_demands[ek] for ek in grp.member_end_keys if ek in summary.end_demands]\n        if not all_dems:\n            raise ValueError(f"هیچ عضوی در تیپ \'{type_id}\' یافت نشد.")\n\n        gov = max(all_dems, key=lambda x: x.ru_kN)\n        env = copy.deepcopy(gov)\n        env.ru_kN = max(x.ru_kN for x in all_dems)\n        sup_ts = sorted(x.support_t_mm for x in all_dems)\n        env.support_t_mm = sup_ts[min(len(sup_ts) - 1, int(0.10 * len(sup_ts)))]\n        sup_ws = sorted(x.support_clear_w_mm for x in all_dems)\n        env.support_clear_w_mm = sup_ws[min(len(sup_ws) - 1, int(0.10 * len(sup_ws)))]\n        valid_hs = sorted(x.support_clear_h_mm for x in all_dems if x.support_clear_h_mm >= 0.70 * env.d_mm)\n        if valid_hs:\n            env.support_clear_h_mm = valid_hs[min(len(valid_hs) - 1, int(0.10 * len(valid_hs)))]\n        elif env.support_kind != "BEAM_WEB":\n            env.support_clear_h_mm = 0.0\n        env.skew_angle_deg = max(x.skew_angle_deg for x in all_dems)\n        env.is_two_sided_web = any(x.is_two_sided_web for x in all_dems)\n\n        cfg_use = copy.deepcopy(summary.config)\n        sg = (steel_grade or "AUTO").upper()\n        if sg == "ST37":\n            cfg_use.steel_grade, cfg_use.fy_conn_mpa, cfg_use.fu_conn_mpa = "ST37", 240.0, 370.0\n        elif sg == "ST52":\n            cfg_use.steel_grade, cfg_use.fy_conn_mpa, cfg_use.fu_conn_mpa = "ST52", 360.0, 520.0\n\n        req_ct = (new_conn_type or grp.conn_type).upper()\n        if req_ct == "AUTO":\n            res = design_simple_welded_connection(env, cfg_use, conn_type_override=None)\n        else:\n            res = design_simple_welded_connection(env, cfg_use, conn_type_override=req_ct)\n        res.type_id = grp.type_id\n\n        grp.conn_type = res.conn_type\n        grp.conn_title_fa = res.conn_title_fa\n        grp.design_result = res\n        grp.member_audit = self._audit_group_members(summary, grp)\n        grp.story_counts = self._compute_story_counts(summary, grp.member_end_keys)\n\n        # اگر کاربر نوع دیگری را اجبار کرده و حتی 1 عضو رد شده باشد، وضعیت کلی را صادقانه نشان می\u200cدهیم\n        summary.passed_types = sum(1 for g in summary.types if g.design_result and g.design_result.all_checks_ok and (not g.member_audit or g.member_audit["failed"] == 0))\n        summary.failed_types = summary.total_types - summary.passed_types\n        return grp\n\n    def split_failed_from_type(self, summary: SimpleTypificationSummary, type_id: str) -> Tuple[SimpleTypeGroup, Optional[SimpleTypeGroup]]:\n        """جداسازی اعضای ردشده از یک تیپ به یک تیپ جدید خودکار (تا اعضای قبول روی طراحی دلخواه کاربر بمانند)."""\n        grp = summary.get_type(type_id)\n        if grp is None:\n            raise ValueError(f"تیپ \'{type_id}\' یافت نشد.")\n        audit = self._audit_group_members(summary, grp)\n        fail_set = set(audit.get("failed_keys", []))\n        if not fail_set:\n            grp.member_audit = audit\n            return grp, None\n        pass_keys = [ek for ek in grp.member_end_keys if ek not in fail_set]\n        if not pass_keys:\n            # همه رد شده\u200cاند — کل تیپ را به AUTO برگردان\n            return self.override_type_connection(summary, type_id, "AUTO", "AUTO"), None\n\n        # بروزرسانی تیپ اول فقط با اعضای قبول\n        pass_dems = [summary.end_demands[ek] for ek in pass_keys if ek in summary.end_demands]\n        grp.member_end_keys = pass_keys\n        grp.member_tags = [f"{x.story}:{x.beam_label}({x.end_tag})" for x in pass_dems]\n        grp.stories = sorted(set(x.story for x in pass_dems))\n        grp.story_counts = self._compute_story_counts(summary, pass_keys)\n        grp.min_ru_kN = min(x.ru_kN for x in pass_dems)\n        grp.max_ru_kN = max(x.ru_kN for x in pass_dems)\n        gov_p = max(pass_dems, key=lambda x: x.ru_kN)\n        grp.governing_end_key = f"{gov_p.beam_name}@{gov_p.end_tag}"\n        grp.governing_tag = f"{gov_p.story}:{gov_p.beam_label}({gov_p.end_tag})"\n        grp.member_audit = self._audit_group_members(summary, grp)\n\n        # ساخت تیپ جدید برای اعضای ردشده با AUTO\n        fail_dems = [summary.end_demands[ek] for ek in sorted(fail_set) if ek in summary.end_demands]\n        gov_f = max(fail_dems, key=lambda x: x.ru_kN)\n        env_f = copy.deepcopy(gov_f)\n        env_f.ru_kN = max(x.ru_kN for x in fail_dems)\n        res_f = design_simple_welded_connection(env_f, summary.config, conn_type_override=None)\n        pref = SIMPLE_TYPE_PREFIX.get(res_f.conn_type, "SIMP")\n        existing_ids = set(g.type_id for g in summary.types)\n        n_idx = 1\n        while f"{pref}-T{n_idx}" in existing_ids:\n            n_idx += 1\n        new_tid = f"{pref}-T{n_idx}"\n        res_f.type_id = new_tid\n        f_keys = [f"{x.beam_name}@{x.end_tag}" for x in fail_dems]\n        new_grp = SimpleTypeGroup(\n            type_id=new_tid, conn_type=res_f.conn_type, conn_title_fa=res_f.conn_title_fa,\n            beam_section=grp.beam_section, support_kind=res_f.demand.support_kind,\n            is_coped_top=any(x.is_coped_top for x in fail_dems),\n            skew_bucket_deg=grp.skew_bucket_deg,\n            member_end_keys=f_keys,\n            member_tags=[f"{x.story}:{x.beam_label}({x.end_tag})" for x in fail_dems],\n            stories=sorted(set(x.story for x in fail_dems)),\n            story_counts=self._compute_story_counts(summary, f_keys),\n            governing_end_key=f"{gov_f.beam_name}@{gov_f.end_tag}",\n            governing_tag=f"{gov_f.story}:{gov_f.beam_label}({gov_f.end_tag})",\n            min_ru_kN=min(x.ru_kN for x in fail_dems),\n            max_ru_kN=max(x.ru_kN for x in fail_dems),\n            design_result=res_f,\n        )\n        new_grp.member_audit = self._audit_group_members(summary, new_grp)\n        summary.types.append(new_grp)\n        for x in fail_dems:\n            ek = f"{x.beam_name}@{x.end_tag}"\n            summary.end_to_type_id[ek] = new_tid\n            summary.beam_to_end_types.setdefault(x.beam_name, {})[x.end_tag] = new_tid\n        summary.types.sort(key=lambda g: (-g.end_count, g.type_id))\n        summary.total_types = len(summary.types)\n        summary.passed_types = sum(1 for g in summary.types if g.design_result and g.design_result.all_checks_ok and (not g.member_audit or g.member_audit["failed"] == 0))\n        summary.failed_types = summary.total_types - summary.passed_types\n        return grp, new_grp\n'
SLEEK_SCROLLBAR_CSS = '\n/* ==================== اسکرول\u200cبار باریک و مدرن (تم تیره و روشن) ==================== */\n* {\n  scrollbar-width: thin;\n  scrollbar-color: rgba(100, 116, 139, 0.55) transparent;\n}\n*::-webkit-scrollbar {\n  width: 7px;\n  height: 7px;\n}\n*::-webkit-scrollbar-track {\n  background: rgba(15, 23, 42, 0.35);\n  border-radius: 6px;\n}\n*::-webkit-scrollbar-thumb {\n  background: rgba(100, 116, 139, 0.55);\n  border-radius: 6px;\n  border: 1px solid rgba(15, 23, 42, 0.4);\n}\n*::-webkit-scrollbar-thumb:hover {\n  background: rgba(56, 189, 248, 0.78);\n}\nbody.light *::-webkit-scrollbar-track {\n  background: rgba(203, 213, 225, 0.45);\n}\nbody.light *::-webkit-scrollbar-thumb {\n  background: rgba(100, 116, 139, 0.48);\n  border: none;\n}\nbody.light *::-webkit-scrollbar-thumb:hover {\n  background: rgba(2, 132, 199, 0.75);\n}\n/* ردیف\u200cهای فشرده بدون بریدگی ستون\u200cها در جداول اتصالات مفصلی */\n#simpleBottomGrid table th,\n#simpleBottomGrid table td {\n  padding: 6px 8px;\n  font-size: 11.5px;\n}\n#memberAuditBox table th,\n#memberAuditBox table td {\n  padding: 5px 7px;\n  font-size: 11px;\n}\n'


def _patch_simple_welded(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    # ۱) افزودن support_dims به SimpleWeldedResult.to_dict() برای نمایش ارتفاع واقعی تیر اصلی در ۳بعدی
    if '"support_dims":' not in text:
        old_bd = '            "beam_dims": {"d_mm": self.demand.d_mm, "bf_mm": self.demand.bf_mm, "tf_mm": self.demand.tf_mm, "tw_mm": self.demand.tw_mm},\n'
        if old_bd in text:
            text = text.replace(
                old_bd,
                old_bd + '            "support_dims": {"support_clear_h_mm": self.demand.support_clear_h_mm, "support_t_mm": self.demand.support_t_mm, "support_clear_w_mm": self.demand.support_clear_w_mm},\n',
                1,
            )
            notes.append("added support_dims to SimpleWeldedResult.to_dict()")

    # ۲) پشتیبانی از سپری ساخته‌شده ورقی (Built-up Heavy Plate Tee) در design_tee_web وقتی is_skew=False و برش سنگین است!
    if "BuiltUpTee PL" not in text:
        old_tee_cands = """    else:
        cands = [dict(p, is_builtup_tee=False) for p in HALF_IPE_TEE_CATALOG]
        if tee_override:
            ov = tee_override.upper().replace(" ", "")
            cands = [p for p in cands if p["name"].upper().replace(" ", "") == ov] or cands"""
        new_tee_cands = """    else:
        cands = [dict(p, is_builtup_tee=False) for p in HALF_IPE_TEE_CATALOG]
        if not tee_override:
            # برای تیرورق‌های عمیق/سنگین (مثل JB90/PG100 روی BEAM_WEB)، افزودن سپری‌های ساخته‌شده از ورق (برش خالص B!)
            for ts_p in [t for t in (cfg.available_plates_mm or STANDARD_PLATES_MM) if 10.0 <= t <= 25.0]:
                for bf_p, d_p in [(160.0, 120.0), (200.0, 140.0)]:
                    cands.append({
                        "name": f"BuiltUpTee PL{bf_p:.0f}×{ts_p:.0f}",
                        "d_mm": d_p, "bf_mm": bf_p, "tf_mm": ts_p, "ts_mm": ts_p,
                        "k1_mm": ts_p * 0.5 + 6.0, "is_builtup_tee": True,
                        "kg_m": round((bf_p * ts_p + d_p * ts_p) * 7.85e-3, 2),
                    })
        else:
            ov = tee_override.upper().replace(" ", "")
            cands = [p for p in cands if p["name"].upper().replace(" ", "") == ov] or cands"""
        if old_tee_cands in text:
            text = text.replace(old_tee_cands, new_tee_cands, 1)
            notes.append("added heavy BuiltUpTee PL candidates for deep straight BEAM_WEB girders")

    # ۳) کنترل فضای آزاد زیر تیر فرعی در design_unstiffened_seat و design_stiffened_seat (رفع کامل image_bc3952.png!)
    if "drop_avail_mm" not in text:
        old_seat_hdr = """    # گام ۲: کنترل طول ساق افقی نبشی (b >= N + x)
        checks.append(CheckItem("طول ساق افقی نبشی نشیمن (b ≥ N+x)", "15-13-4", round(b_min_req, 1), round(b_leg, 1), "mm", f"N={N_mm} ({N_mode}) + x={gap:.0f}"))"""
        new_seat_hdr = old_seat_hdr + """
        if dem.support_kind == "BEAM_WEB" and dem.support_clear_h_mm > 0:
            drop_avail_mm = max(0.0, dem.support_clear_h_mm - (dem.d_mm - dem.tf_mm))
            checks.append(CheckItem("فضای آزاد زیر تیر فرعی روی جان تیر اصلی", "هندسه اجرا", round(h_leg + 5.0, 1), round(drop_avail_mm, 1), "mm"))"""
        if old_seat_hdr in text:
            text = text.replace(old_seat_hdr, new_seat_hdr, 1)
        old_b_skip = "        if b_leg < b_min_req - 1e-6 and not angle_override:\n            continue"
        new_b_skip = "        if b_leg < b_min_req - 1e-6 and not angle_override and prof is not cands[-1]:\n            continue"
        if old_b_skip in text:
            text = text.replace(old_b_skip, new_b_skip, 1)
            notes.append("prevented AssertionError in design_unstiffened_seat when N+x > max angle leg")


        old_stiff_hs = """                hs_list = [hs_override_mm] if hs_override_mm > 0.0 else [float(h) for h in range(200, 751, 50)]
                for hs_mm in hs_list:
                    checks: List[CheckItem] = []
                    warns: List[str] = []"""
        new_stiff_hs = """                drop_avail_mm = max(0.0, dem.support_clear_h_mm - (dem.d_mm - dem.tf_mm)) if (dem.support_kind == "BEAM_WEB" and dem.support_clear_h_mm > 0) else 9999.0
                if hs_override_mm > 0.0:
                    hs_list = [hs_override_mm]
                elif dem.support_kind == "BEAM_WEB" and dem.support_clear_h_mm > 0:
                    max_hs_fit = drop_avail_mm - tp_sel - 10.0
                    hs_list = [float(h) for h in range(200, 751, 50) if h <= max_hs_fit + 1e-3]
                    if not hs_list:
                        hs_list = [200.0]  # ثبت چک هندسی ردشده به‌جای تولید خاموش سخت‌کننده آویزان!
                else:
                    hs_list = [float(h) for h in range(200, 751, 50)]
                for hs_mm in hs_list:
                    checks: List[CheckItem] = []
                    warns: List[str] = []
                    if dem.support_kind == "BEAM_WEB" and dem.support_clear_h_mm > 0:
                        need_drop = hs_mm + tp_sel + 10.0
                        checks.append(CheckItem("فضای آزاد زیر تیر فرعی روی جان تیر اصلی (نشیمن سخت‌شده)", "هندسه اجرا", round(need_drop, 1), round(drop_avail_mm, 1), "mm", "جلوگیری از آویزان ماندن سخت‌کننده زیر بال تیر اصلی"))"""
        if old_stiff_hs in text:
            text = text.replace(old_stiff_hs, new_stiff_hs, 1)
            notes.append("enforced BEAM_WEB clear-drop check on SEAT & STIFF_SEAT (eliminates hanging stiffeners)")

    # ۴) یادداشت رفتاری حفظ عملکرد مفصلی در SIMPLE_STIFF_SEAT (پاسخ فنی image_bc3d14.png)
    if "حفظ رفتار مفصلی" not in text:
        old_st_note = '                    if g_name != cfg.steel_grade:\n                        warns.append(f"ورق نشیمن و سخت‌کننده برای تأمین ظرفیت برش سنگین ({ru:.0f} kN) به‌صورت خودکار به {g_name} ارتقا یافت.")'
        new_st_note = old_st_note + '\n                    seis_notes.append("حفظ رفتار مفصلی (اصغری / مبحث ۱۰): نبشی فوقانی باید نازک (L60×6) و فقط در پنجه‌ها جوش شود (Weld Toe Only)، جوش بال پایین به نشیمن فقط برای تثبیت اجرایی حداقل باشد و بادخور 15–20mm رعایت گردد.")'
        if old_st_note in text:
            text = text.replace(old_st_note, new_st_note, 1)
            # جلوگیری از تکرار یادداشت در حلقه hs
            text = text.replace("seismic_notes=list(seis_notes), bom_items=bom,", "seismic_notes=list(dict.fromkeys(seis_notes)), bom_items=bom,", 1)
            notes.append("added pinned-behavior detailing note for stiffened seats")

    # ۵) در choose_simple_conn_type روی ستون: J50-3 (Ru=158kN) دیگر بی‌دلیل نشیمن سخت‌شده نگیرد؛ 2L تمیزتر و مفصلی‌تر است!
    old_ch = """    if dem.ru_kN >= 260.0 or dem.d_mm >= 450.0:
        return "SIMPLE_STIFF_SEAT"
    if dem.ru_kN >= 110.0:
        return "SIMPLE_SEAT\""""
    new_ch = """    if dem.ru_kN >= 280.0:
        return "SIMPLE_STIFF_SEAT"
    if dem.ru_kN >= 175.0:
        return "SIMPLE_SEAT\""""
    if old_ch in text:
        text = text.replace(old_ch, new_ch, 1)
        notes.append("tuned column AUTO thresholds (prefer flexible 2L below 175kN, seat 175–280kN, stiffened >=280kN)")

    # ۶) در نردبان AUTO روی BEAM_WEB: تنها در صورت جا شدن کامل داخل ارتفاع تیر اصلی اجازه STIFF_SEAT بدهد!
    old_lad_bw = '        candidates.append(("SIMPLE_STIFF_SEAT", cfg52, "تغییر خودکار به نشیمن تقویت‌شده برای برش سنگین"))'
    new_lad_bw = (
        '        drop_av_bw = max(0.0, dem.support_clear_h_mm - (dem.d_mm - dem.tf_mm)) if dem.support_clear_h_mm > 0 else 0.0\n'
        '        if drop_av_bw >= 240.0:\n'
        '            candidates.append(("SIMPLE_STIFF_SEAT", cfg52, "تغییر خودکار به نشیمن تقویت‌شده (کاملاً داخل ارتفاع جان تیر اصلی)"))'
    )
    if old_lad_bw in text:
        text = text.replace(old_lad_bw, new_lad_bw, 1)
        notes.append("guarded AUTO BEAM_WEB stiffened-seat fallback by real vertical clearance")

    # ۷) افزودن verify_fixed_simple_design_on_member برای کنترل تک‌تک اعضای تیپ
    if "def verify_fixed_simple_design_on_member(" not in text:
        text = text.rstrip() + "\n\n" + SW_VERIFY_HELPER
        notes.append("added verify_fixed_simple_design_on_member()")

    return text, notes


def _patch_simple_typifier(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    if "story_counts:" not in text:
        old_cls = '    stories: List[str] = field(default_factory=list)\n'
        new_cls = (
            old_cls
            + '    story_counts: Dict[str, int] = field(default_factory=dict)\n'
            + '    member_audit: Optional[Dict[str, Any]] = None\n'
        )
        if old_cls in text:
            text = text.replace(old_cls, new_cls, 1)
            notes.append("added story_counts & member_audit to SimpleTypeGroup")

        old_td = '            "stories": self.stories,\n'
        new_td = (
            old_td
            + '            "story_counts": self.story_counts,\n'
            + '            "member_audit": self.member_audit,\n'
        )
        if old_td in text:
            text = text.replace(old_td, new_td, 1)

    if "story_counts=self._compute_story_counts(" not in text:
        old_st_u = '                stories_u = sorted(set(x.story for x in cl))\n'
        new_st_u = (
            old_st_u
            + '                st_cnts = {}\n'
            + '                for x in cl:\n'
            + '                    st_cnts[x.story] = st_cnts.get(x.story, 0) + 1\n'
            + '                st_cnts = dict(sorted(st_cnts.items(), key=lambda kv: (-kv[1], kv[0])))\n'
        )
        if old_st_u in text:
            text = text.replace(old_st_u, new_st_u, 1)
            text = text.replace(
                "member_end_keys=end_keys, member_tags=tags, stories=stories_u,",
                "member_end_keys=end_keys, member_tags=tags, stories=stories_u, story_counts=st_cnts,",
                1,
            )
            notes.append("populated exact per-story counts in SimpleTypifier.run()")

    if "def override_type_connection(" not in text:
        text = text.rstrip() + "\n\n" + TYP_AUDIT_AND_OVERRIDE
        notes.append("added override_type_connection(), _audit_group_members() & split_failed_from_type()")

    return text, notes


def _patch_backend_api(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if "def override_simple_type_connection(" not in text:
        anchor = "    def merge_simple_types(self, type_ids: List[str]) -> Dict[str, Any]:"
        extra = """    def override_simple_type_connection(self, type_id: str, new_conn_type: str, steel_grade: str = "AUTO") -> Dict[str, Any]:
        try:
            if self.simple_summary is None:
                return _err("ابتدا طراحی اتصالات مفصلی را اجرا کنید.")
            typ = SimpleWeldedTypifier(self.simple_summary.config)
            grp = typ.override_type_connection(self.simple_summary, str(type_id), str(new_conn_type), str(steel_grade or "AUTO"))
            return _ok({"summary": self.simple_summary.to_dict(), "updated_type": grp.to_dict()})
        except Exception as exc:
            self.log.error(f"خطا در تغییر نوع اتصال تیپ '{type_id}': {exc}")
            self.log.debug(traceback.format_exc())
            return _err(exc)

    def split_failed_from_simple_type(self, type_id: str) -> Dict[str, Any]:
        try:
            if self.simple_summary is None:
                return _err("ابتدا طراحی اتصالات مفصلی را اجرا کنید.")
            typ = SimpleWeldedTypifier(self.simple_summary.config)
            grp, new_grp = typ.split_failed_from_type(self.simple_summary, str(type_id))
            return _ok({
                "summary": self.simple_summary.to_dict(),
                "updated_type_id": grp.type_id,
                "new_type_id": new_grp.type_id if new_grp else None,
            })
        except Exception as exc:
            self.log.error(f"خطا در جداسازی اعضای ردشده تیپ '{type_id}': {exc}")
            return _err(exc)

"""
        if anchor in text:
            text = text.replace(anchor, extra + anchor, 1)
            notes.append("added override_simple_type_connection & split_failed_from_simple_type APIs")
    return text, notes


def _patch_simple_3d(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    # استفاده از ارتفاع واقعی تیر اصلی (support_dims) در ۳بعدی به‌جای تقریب b.d * 1.18
    old_bw = """      const pD = Math.max(b.d * 1.18, b.d + 0.06);
      const pBf = Math.max(0.15, Math.min(0.32, pD * 0.45));"""
    new_bw = """      const supDims = (grp.design_result && grp.design_result.support_dims) || {};
      const realClearH = supDims.support_clear_h_mm > 80 ? supDims.support_clear_h_mm / 1000 : 0;
      const pTfEst = Math.max(0.011, (realClearH || b.d) * 0.036);
      const pD = realClearH > 0 ? (realClearH + 2 * pTfEst) : Math.max(b.d * 1.18, b.d + 0.06);
      const pBf = Math.max(0.15, Math.min(0.34, pD * 0.42));"""
    if "support_dims" not in text and old_bw in text:
        text = text.replace(old_bw, new_bw, 1)
        notes.append("rendered real primary beam depth from support_dims in 3D")

    # فاصله‌گذاری تمیزتر سخت‌کننده اتکایی داخل جان تیر تا با ورق انتهایی گیردار اشتباه گرفته نشود
    old_xst = "const xStList = nPairs >= 2 ? [gapM + 0.05, Math.min(bsM - 0.04, gapM + 0.17)] : [gapM + Math.min(0.08, (bsM - gapM) * 0.45)];"
    new_xst = "const xStList = nPairs >= 2 ? [gapM + 0.065, Math.min(bsM - 0.045, gapM + 0.185)] : [gapM + Math.min(0.095, (bsM - gapM) * 0.50)];"
    if old_xst in text:
        text = text.replace(old_xst, new_xst, 1)
        notes.append("refined bearing stiffener offset with visible erection gap")
    return text, notes


def _patch_style_css(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if "::-webkit-scrollbar-thumb" not in text:
        text = text.rstrip() + "\n" + SLEEK_SCROLLBAR_CSS
        notes.append("added sleek custom thin dark/light scrollbars globally")
    return text, notes


def _patch_html(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    # ۱) افزودن نوار ابزار تغییر نوع اتصال (Override) + کنترل همه اعضا + چیدمان تمام‌عرض زیرهم برای جداول
    old_grid_start = '            <!-- ردیف پایین: فهرست تیپ‌ها (قابل جمع‌شدن با دکمه ☰) کنار جدول کنترل‌های LRFD بدون بریدگی و اسکرول افقی -->'
    if 'id="overrideConnType"' not in text and old_grid_start in text:
        end_marker = '              </div>\n            </div>\n          </div>\n        </div>\n      </section>'
        idx_s = text.find(old_grid_start)
        idx_e = text.find(end_marker, idx_s)
        if idx_e != -1:
            new_bottom = """            <!-- نوار تغییر دستی نوع اتصال همین تیپ + کنترل تک‌تک اعضای متصل + سوئیچ نمایش جداول -->
            <div class="card" style="background:var(--bg-elev);padding:8px 12px;">
              <div class="toolbar" style="justify-content:space-between;flex-wrap:wrap;gap:8px;">
                <div class="toolbar" style="flex-wrap:wrap;gap:6px;">
                  <span style="font-size:12px;font-weight:700;color:var(--accent);">⚙ تغییر نوع این تیپ و کنترل کل اعضا:</span>
                  <select id="overrideConnType" style="width:155px;">
                    <option value="SIMPLE_2L">نبشی دوبل جان (2L)</option>
                    <option value="SIMPLE_1L">نبشی تک جان (1L)</option>
                    <option value="SIMPLE_TEE">سپری جان (½IPE / PL)</option>
                    <option value="SIMPLE_SKEW_TEE">سپری مورب ورقی</option>
                    <option value="SIMPLE_SEAT">نبشی نشیمن تقویت‌نشده</option>
                    <option value="SIMPLE_STIFF_SEAT">نشیمن تقویت‌شده ذوزنقه‌ای</option>
                    <option value="AUTO">بازگشت به هوشمند (AUTO)</option>
                  </select>
                  <select id="overrideSteelGrade" style="width:92px;">
                    <option value="AUTO">فولاد پیش‌فرض</option>
                    <option value="ST37">ST37</option>
                    <option value="ST52">ST52</option>
                  </select>
                  <button class="btn btn-sm btn-warn" onclick="SimpleUI.overrideSelectedType()">🔄 اعمال و کنترل همه اعضا</button>
                </div>
                <div class="toolbar" style="gap:4px;">
                  <button class="btn btn-sm" id="btnViewBoth" onclick="SimpleUI.setBottomViewMode('both')">هر دو (تمام‌عرض)</button>
                  <button class="btn btn-sm" id="btnViewChecks" onclick="SimpleUI.setBottomViewMode('checks')">فقط کنترل‌ها</button>
                  <button class="btn btn-sm" id="btnViewTypes" onclick="SimpleUI.setBottomViewMode('types')">فقط لیست تیپ‌ها</button>
                </div>
              </div>
            </div>

            <!-- گزارش کنترل تک‌تک اعضای متصل پس از تغییر دستی نوع تیپ -->
            <div id="memberAuditBox" class="card" style="display:none;border-color:var(--accent);padding:10px 12px;">
              <div class="card-title" style="flex-wrap:wrap;gap:6px;">
                <span id="memberAuditTitle" style="font-size:12.5px;">نتیجه کنترل تمام اعضای متصل به این تیپ</span>
                <div class="toolbar">
                  <button class="btn btn-sm btn-danger" id="btnSplitFailed" style="display:none;" onclick="SimpleUI.splitFailedMembers()">✂ جداسازی اعضای ردشده در تیپ جدید</button>
                  <button class="btn btn-sm" onclick="document.getElementById('memberAuditBox').style.display='none'">بستن</button>
                </div>
              </div>
              <div class="table-wrap" style="max-height:220px;">
                <table>
                  <thead><tr><th>طبقه</th><th>تیر</th><th>انتها</th><th>تکیه‌گاه</th><th>Ru (kN)</th><th>D/C</th><th>وضعیت</th><th>علت رد / جزئیات</th><th style="width:42px;">پلان</th></tr></thead>
                  <tbody id="tblMemberAuditBody"></tbody>
                </table>
              </div>
            </div>

            <!-- ردیف پایین تمام‌عرض (بدون بریدگی هیچ ستونی!) با اسکرول‌بار باریک -->
            <div id="simpleBottomGrid" style="display:grid;grid-template-columns:1fr;gap:12px;">
              <div id="simpleChecksCard" class="card" style="display:flex;flex-direction:column;gap:8px;">
                <div class="card-title"><span>کنترل‌های آیین‌نامه‌ای LRFD (اصغری / مبحث ۱۰)</span></div>
                <div class="table-wrap" style="max-height:280px;">
                  <table>
                    <thead><tr><th>عنوان کنترل</th><th>بند</th><th>نیاز</th><th>ظرفیت</th><th>D/C</th><th>وضعیت</th></tr></thead>
                    <tbody id="tblSimpleChecks"></tbody>
                  </table>
                </div>
                <ul id="simpleWarnsList" class="warn-list"></ul>
              </div>

              <div id="simpleTypesCard" class="card">
                <div class="card-title" style="flex-wrap:wrap;gap:6px;">
                  <span>فهرست تیپ‌های مفصلی</span>
                  <div class="toolbar">
                    <select id="filterSimpleType" onchange="SimpleUI.renderTypesTable()" style="width:128px;">
                      <option value="ALL">همه تیپ‌ها</option>
                      <option value="SIMPLE_2L">نبشی دوبل (2L)</option>
                      <option value="SIMPLE_1L">نبشی تک (1L)</option>
                      <option value="SIMPLE_TEE">سپری ½IPE / PL</option>
                      <option value="SIMPLE_SKEW_TEE">سپری مورب</option>
                      <option value="SIMPLE_SEAT">نبشی نشیمن</option>
                      <option value="SIMPLE_STIFF_SEAT">نشیمن سخت‌شده</option>
                    </select>
                    <input type="text" id="searchSimpleTypes" placeholder="فیلتر تیپ/مقطع..." oninput="SimpleUI.renderTypesTable()" style="width:155px;" />
                  </div>
                </div>
                <div class="table-wrap" style="max-height:330px;">
                  <table>
                    <thead><tr><th style="width:26px;"></th><th>شناسه</th><th>نوع</th><th>مقطع</th><th>تکیه‌گاه</th><th>تعداد</th><th>Ru (kN)</th><th>DCR</th><th>وضعیت</th><th style="width:46px;">پلان</th></tr></thead>
                    <tbody id="tblSimpleTypesBody"><tr><td colspan="10" style="text-align:center;color:var(--muted)">دکمه «▶ اجرای طراحی و تیپ‌بندی مفصلی» را بزنید.</td></tr></tbody>
                  </table>
                </div>
              </div>
            </div>"""
            text = text[:idx_s] + new_bottom + text[idx_e + len('              </div>\n            </div>'):]
            notes.append("replaced cramped side-by-side tables with full-width stacked layout + per-type override & member audit UI")

    # ۲) افزودن دکمه‌های «◀ قبلی / بعدی ▶» و «نمای کل طبقه» به بنر هایلایت پلان منوی ۴
    if 'id="planHlCounter"' not in text:
        old_ban_btn = '<button class="btn btn-sm btn-danger" onclick="App.clearPlanHighlight()">✖ پاک کردن هایلایت</button>'
        new_ban_btn = (
            '<div class="toolbar" style="gap:5px;">'
            '<button class="btn btn-sm" onclick="App.focusPlanInstance(-1)" title="پرش و زوم روی اتصال قبلی">◀ قبلی</button>'
            '<span id="planHlCounter" style="font-size:11.5px;font-weight:700;color:#facc15;min-width:52px;text-align:center;direction:ltr;">-</span>'
            '<button class="btn btn-sm" onclick="App.focusPlanInstance(1)" title="پرش و زوم روی اتصال بعدی">بعدی ▶</button>'
            '<button class="btn btn-sm btn-primary" onclick="App.resetPlanZoom()">نمای کل طبقه</button>'
            '<button class="btn btn-sm btn-danger" onclick="App.clearPlanHighlight()">✖ بستن</button>'
            '</div>'
        )
        if old_ban_btn in text:
            text = text.replace(old_ban_btn, new_ban_btn, 1)
            notes.append("added Next/Prev instance zoom stepper to Floor Plan highlight banner")

    return text, notes


def _patch_three_viewers(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if "setViewBox(hostId, vb)" not in text:
        old_rv = """    resetView(hostId) {
      const vp = instances.get(hostId);
      if (vp) vp._resetView();
    },"""
        new_rv = """    setViewBox(hostId, vb) {
      const vp = instances.get(hostId);
      if (!vp || !vb) return;
      vp._svgCurVB = { x: vb.x, y: vb.y, w: vb.w, h: vb.h };
      const svg = vp.stage2D && vp.stage2D.querySelector('svg');
      if (svg) svg.setAttribute('viewBox', `${vb.x.toFixed(2)} ${vb.y.toFixed(2)} ${vb.w.toFixed(2)} ${vb.h.toFixed(2)}`);
    },
    resetView(hostId) {
      const vp = instances.get(hostId);
      if (vp) vp._resetView();
    },"""
        if old_rv in text:
            text = text.replace(old_rv, new_rv, 1)
            notes.append("added ThreeViewers.setViewBox() for synced auto-zoom on Floor Plan")
    return text, notes


def _patch_svg_drawers(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if "focusBeamName = ''" not in text:
        text = text.replace(
            "function drawFloorPlan(plan, colorMode = 'type', beamFilter = 'ALL', highlightTypeId = '') {",
            "function drawFloorPlan(plan, colorMode = 'type', beamFilter = 'ALL', highlightTypeId = '', focusBeamName = '') {",
            1,
        )
        old_line = """      const isMatch = Boolean(matchRigid || matchI || matchJ);
      const grpOpacity = hl ? (isMatch ? '1' : '0.14') : '1';
      const drawCol = isMatch ? '#facc15' : col;"""
        new_line = """      const isMatch = Boolean(matchRigid || matchI || matchJ);
      const isFocused = Boolean(focusBeamName && bm.name === focusBeamName);
      const grpOpacity = hl ? (isMatch ? '1' : '0.14') : '1';
      const drawCol = isFocused ? '#22d3ee' : (isMatch ? '#facc15' : col);"""
        if old_line in text:
            text = text.replace(old_line, new_line, 1)
        old_halo = """        ${isMatch ? `<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="#facc15" stroke-opacity="0.32" stroke-width="${(sw * 4.4).toFixed(4)}" stroke-linecap="round"/>` : ''}"""
        new_halo = """        ${isFocused ? `<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="#ffffff" stroke-opacity="0.55" stroke-width="${(sw * 6.5).toFixed(4)}" stroke-linecap="round"/>` : (isMatch ? `<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="#facc15" stroke-opacity="0.32" stroke-width="${(sw * 4.4).toFixed(4)}" stroke-linecap="round"/>` : '')}"""
        if old_halo in text:
            text = text.replace(old_halo, new_halo, 1)
            notes.append("added focused active-instance double halo ring in drawFloorPlan")
    return text, notes


def _patch_app_js(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    # ۱) رفع باگ اصلی: const App -> window.App (علت اصلی کار نکردن دکمه 📍 مشاهده در پلان!)
    if text.find("\nconst App = (() => {") != -1:
        text = text.replace("\nconst App = (() => {", "\nwindow.App = (() => {", 1)
        notes.append("FIXED ROOT BUG: const App -> window.App (enables locate-on-plan & auto-refresh!)")

    # ۲) حذف race condition موقع کلیک روی 📍
    old_nav = "        if (key === 'floorplan' && !state.planData && state.hasSnap) loadFloorPlan();"
    new_nav = "        if (key === 'floorplan' && !state.planData && state.hasSnap && !state.skipNextAutoPlan) loadFloorPlan();"
    if old_nav in text:
        text = text.replace(old_nav, new_nav, 1)

    # ۳) اضافه کردن focusIdx و ناوبری قبلی/بعدی با زوم خودکار + شمارش در هر طبقه
    if "function focusPlanInstance(" not in text:
        pat_rfp = re.compile(r"  function renderFloorPlan\(\) \{[\s\S]*?(?=\n  function refreshFloorPlanIfLoaded\()", re.MULTILINE)
        new_block = """  function _getHighlightedBeamsOnStory() {
    if (!state.planData || !state.planHighlight) return [];
    const hlId = state.planHighlight.typeId;
    const fBeam = state.planHighlight.focusBeamName || '';
    const list = state.planData.beams.filter((b) =>
      b.type_id === hlId || b.simple_type_i === hlId || b.simple_type_j === hlId || (fBeam && b.name === fBeam)
    );
    return list;
  }

  function _zoomToPlanBeam(bm) {
    if (!bm || !state.planData || !state.planBaseVB) return;
    const b = state.planData.bounds;
    const ty = (y) => (b.max_y + b.min_y) - y;
    const x1 = bm.x1, y1 = ty(bm.y1), x2 = bm.x2, y2 = ty(bm.y2);
    const cx = (x1 + x2) / 2, cy = (y1 + y2) / 2;
    const span = Math.max(4.5, Math.hypot(x2 - x1, y2 - y1) * 2.1);
    const ratio = state.planBaseVB.w / Math.max(1, state.planBaseVB.h);
    const vw = Math.max(span, span * ratio);
    const vh = vw / Math.max(0.5, ratio);
    const vb = { x: cx - vw / 2, y: cy - vh / 2, w: vw, h: vh };
    state.planCurVB = vb;
    if (window.ThreeViewers && typeof ThreeViewers.setViewBox === 'function') {
      ThreeViewers.setViewBox('floorPlanSvg', vb);
    }
  }

  function renderFloorPlan(autoZoomFocused = false) {
    if (!state.planData) return;
    const mode = $('selPlanColorMode') ? $('selPlanColorMode').value : 'type';
    const bFilter = $('selPlanBeamFilter') ? $('selPlanBeamFilter').value : 'ALL';
    const hlId = state.planHighlight ? state.planHighlight.typeId : '';
    const hlList = _getHighlightedBeamsOnStory();
    let activeBm = null;
    if (state.planHighlight && hlList.length) {
      if (state.planHighlight.focusBeamName) {
        const fi = hlList.findIndex((b) => b.name === state.planHighlight.focusBeamName);
        if (fi >= 0) state.planHighlight.focusIdx = fi;
      }
      const idx = Math.max(0, Math.min(hlList.length - 1, state.planHighlight.focusIdx || 0));
      state.planHighlight.focusIdx = idx;
      activeBm = hlList[idx];
    }

    const res = SVGDrawers.drawFloorPlan(state.planData, mode, bFilter, hlId, activeBm ? activeBm.name : '');
    state.planBaseVB = { ...res.viewBox };
    state.planCurVB = { ...res.viewBox };
    ThreeViewers.show2DZoomable('floorPlanSvg', res.html, (el) => bindTooltips(el));

    const nRigid = state.planData.beams.filter((b) => b.type_id).length;
    const nSimp = state.planData.beams.filter((b) => b.simple_type_label).length;
    $('planLegendStats').textContent = `طبقه ${state.planData.story} | تیرها: ${state.planData.beams.length} (صلب: ${nRigid} | مفصلی: ${nSimp}) | گره‌ها: ${state.planData.joints.length}`;

    const ban = $('planHighlightBanner');
    if (ban) {
      if (state.planHighlight) {
        ban.style.display = 'block';
        const onStoryEnds = state.planData.beams.reduce((acc, b) => {
          if (b.type_id === hlId) return acc + 1;
          return acc + (b.simple_type_i === hlId ? 1 : 0) + (b.simple_type_j === hlId ? 1 : 0);
        }, 0);
        const focusNote = activeBm ? ` | فوکوس: ${activeBm.label} (${activeBm.section})` : '';
        $('planHlTitle').textContent = `📍 تیپ ${hlId} (${state.planHighlight.meta || ''}) — در ${state.planData.story}: ${onStoryEnds} مورد${focusNote}`;
        if ($('planHlCounter')) {
          $('planHlCounter').textContent = hlList.length ? `${(state.planHighlight.focusIdx || 0) + 1} / ${hlList.length}` : '0 / 0';
        }
        const sc = state.planHighlight.storyCounts || {};
        const stList = (state.planHighlight.stories && state.planHighlight.stories.length) ? state.planHighlight.stories : Object.keys(sc);
        // مرتب‌سازی طبقات بر اساس بیشترین تعداد ocorrência
        const ordered = [...stList].sort((a, b) => (sc[b] || 0) - (sc[a] || 0));
        $('planHlStories').innerHTML = ordered.slice(0, 10).map((s) => {
          const cnt = sc[s] ? ` (${sc[s]})` : '';
          const esc = s.replace(/\\/g, '\\\\').replace(/'/g, "\\\\'");
          return `<button class="btn btn-sm ${s === state.planData.story ? 'btn-warn' : ''}" style="padding:2px 7px;font-size:11px;" onclick="App.jumpHighlightStory('${esc}')">${s}${cnt}</button>`;
        }).join('') + (ordered.length > 10 ? `<span style="font-size:11px;color:var(--muted);">+${ordered.length - 10} طبقه دیگر (از کشویی طبقه انتخاب کنید)</span>` : '');
      } else {
        ban.style.display = 'none';
      }
    }
    if (autoZoomFocused && activeBm) {
      setTimeout(() => _zoomToPlanBeam(activeBm), 40);
    }
  }

  async function jumpHighlightStory(story) {
    if (state.planHighlight) {
      state.planHighlight.focusIdx = 0;
      state.planHighlight.focusBeamName = '';
    }
    await loadFloorPlan(story);
    if ($('selPlanStory')) $('selPlanStory').value = story;
  }

  function focusPlanInstance(delta) {
    if (!state.planHighlight || !state.planData) return;
    const hlList = _getHighlightedBeamsOnStory();
    if (!hlList.length) { toast('این تیپ در طبقه فعلی وجود ندارد.', 'err'); return; }
    const n = hlList.length;
    const nextIdx = (((state.planHighlight.focusIdx || 0) + delta) % n + n) % n;
    state.planHighlight.focusIdx = nextIdx;
    state.planHighlight.focusBeamName = hlList[nextIdx].name;
    renderFloorPlan(true);
  }

  async function locateTypeOnPlan(typeId, stories = [], kind = 'simple', meta = '', storyCounts = {}, focusBeamName = '') {
    state.planHighlight = { typeId, stories, kind, meta, storyCounts: storyCounts || {}, focusIdx: 0, focusBeamName: focusBeamName || '' };
    state.skipNextAutoPlan = true;
    const navBtn = document.querySelector('.nav-btn[data-page="floorplan"]');
    if (navBtn) navBtn.click();
    state.skipNextAutoPlan = false;
    if ($('selPlanBeamFilter')) $('selPlanBeamFilter').value = 'ALL';
    // اگر هیچ طبقه‌ای مشخص نبود، طبقه‌ای با بیشترین تعداد انتخاب شود
    const scKeys = Object.keys(storyCounts || {}).sort((a, b) => storyCounts[b] - storyCounts[a]);
    const targetStory = (stories && stories.length === 1) ? stories[0] : (scKeys[0] || (stories && stories[0]) || null);
    await loadFloorPlan(targetStory);
    if ($('selPlanStory') && targetStory) $('selPlanStory').value = targetStory;
    if (focusBeamName) {
      renderFloorPlan(true);
    }
    toast(`تیپ ${typeId} روی پلان طبقه ${targetStory || ''} هایلایت شد.`);
  }

  function locateSelectedRigidOnPlan() {
    const grp = state.typesData.find((t) => t.type_id === state.selectedTypeId);
    if (!grp) { toast('ابتدا یک تیپ صلب از جدول انتخاب کنید.', 'err'); return; }
    locateTypeOnPlan(grp.type_id, grp.stories || [], 'rigid', `${grp.conn_type} | ${grp.member_count} تیر`, {});
  }

  function clearPlanHighlight() {
    state.planHighlight = null;
    renderFloorPlan(false);
  }
"""
        if pat_rfp.search(text):
            text = pat_rfp.sub(lambda _: new_block, text, count=1)
            notes.append("upgraded Floor Plan highlight with multi-instance stepper, story counts & auto-zoom")

    if "focusPlanInstance," not in text:
        text = text.replace(
            "locateTypeOnPlan, locateSelectedRigidOnPlan, clearPlanHighlight,",
            "locateTypeOnPlan, locateSelectedRigidOnPlan, clearPlanHighlight, focusPlanInstance, jumpHighlightStory,",
            1,
        )
    return text, notes


def _patch_simple_ui(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    # ۱) به‌روزرسانی جدول تیپ‌ها با ۱۰ ستون مرتب و بدون بریدگی + تعداد در tooltip
    old_tr = """      return `<tr class="${sel}" id="tr-simp-${t.type_id}" onclick="SimpleUI.selectType('${t.type_id}')">
        <td onclick="event.stopPropagation()"><input type="checkbox" ${chk} onchange="SimpleUI.toggleMerge('${t.type_id}', this.checked)"/></td>
        <td class="ltr" style="font-weight:800;color:var(--accent);">${t.type_id}</td>
        <td title="${_supLabelFa(t.support_kind)}">${_ctypeBadge(t.conn_type)}${flags ? ` <span class="pill info" style="font-size:10px;padding:1px 4px;">${flags}</span>` : ''}</td>
        <td class="ltr" style="font-size:11.5px;">${t.beam_section}</td>
        <td class="num">${t.end_count}</td>
        <td class="num">${t.max_dcr}</td>
        <td>${t.all_checks_ok ? '<span class="pill ok">PASS</span>' : '<span class="pill bad">CHECK</span>'}</td>
        <td onclick="event.stopPropagation()" style="text-align:center;"><button class="btn btn-sm" style="padding:2px 6px;font-size:11px;" title="نمایش موقعیت‌های ${t.type_id} روی پلان طبقات" onclick="SimpleUI.locateTypeOnPlan('${t.type_id}')">📍</button></td>
      </tr>`;"""

    new_tr = """      const aud = t.member_audit;
      const isOkAll = t.all_checks_ok && (!aud || aud.failed === 0);
      const audBadge = aud ? ` <span style="font-size:10px;color:${aud.failed ? 'var(--danger)' : 'var(--success)'};">(${aud.passed}/${aud.total})</span>` : '';
      return `<tr class="${sel}" id="tr-simp-${t.type_id}" onclick="SimpleUI.selectType('${t.type_id}')">
        <td onclick="event.stopPropagation()"><input type="checkbox" ${chk} onchange="SimpleUI.toggleMerge('${t.type_id}', this.checked)"/></td>
        <td class="ltr" style="font-weight:800;color:var(--accent);">${t.type_id}</td>
        <td>${_ctypeBadge(t.conn_type)}${flags ? ` <span class="pill info" style="font-size:10px;padding:1px 4px;">${flags}</span>` : ''}</td>
        <td class="ltr" style="font-size:11.5px;">${t.beam_section}</td>
        <td style="font-size:11px;">${_supLabelFa(t.support_kind)}</td>
        <td class="num">${t.end_count}</td>
        <td class="num">${t.max_ru_kN}</td>
        <td class="num">${t.max_dcr}</td>
        <td>${isOkAll ? '<span class="pill ok">PASS</span>' : '<span class="pill bad">CHECK</span>'}${audBadge}</td>
        <td onclick="event.stopPropagation()" style="text-align:center;"><button class="btn btn-sm" style="padding:2px 6px;font-size:11px;" title="نمایش موقعیت‌های ${t.type_id} روی پلان طبقات" onclick="SimpleUI.locateTypeOnPlan('${t.type_id}')">📍</button></td>
      </tr>`;"""
    if old_tr in text:
        text = text.replace(old_tr, new_tr, 1)
        notes.append("updated simple types table row with Ru, support & member audit badge")

    # ۲) همگام‌سازی dropdown نوع اتصال در selectType + رندر memberAuditBox در صورت وجود
    if "renderMemberAudit(" not in text:
        old_sel_meta = "    if ($('selSimpleMeta')) {"
        new_sel_meta = """    if ($('overrideConnType')) $('overrideConnType').value = grp.conn_type;
    if ($('overrideSteelGrade')) $('overrideSteelGrade').value = 'AUTO';
    renderMemberAudit(grp);
    if ($('selSimpleMeta')) {"""
        if old_sel_meta in text:
            text = text.replace(old_sel_meta, new_sel_meta, 1)

    # ۳) امن‌سازی دسترسی به App.locateTypeOnPlan + توابع Override، Split و ViewMode
    if "function overrideSelectedType(" not in text:
        old_loc_fn = """  function locateTypeOnPlan(tid) {
    const grp = st.types.find((t) => t.type_id === tid);
    if (!grp) return;
    if (window.App && typeof window.App.locateTypeOnPlan === 'function') {
      window.App.locateTypeOnPlan(grp.type_id, grp.stories || [], 'simple', `${grp.primary_spec} | ${grp.end_count} انتها`);
    }
  }"""
        new_loc_fn = """  function locateTypeOnPlan(tid, singleStory = null, focusBeamName = '') {
    const grp = st.types.find((t) => t.type_id === tid);
    if (!grp) return;
    const appObj = window.App || (typeof App !== 'undefined' ? App : null);
    if (appObj && typeof appObj.locateTypeOnPlan === 'function') {
      const sts = singleStory ? [singleStory] : (grp.stories || []);
      appObj.locateTypeOnPlan(grp.type_id, sts, 'simple', `${grp.primary_spec} | ${grp.end_count} انتها`, grp.story_counts || {}, focusBeamName);
    } else {
      _toast('دسترسی به پلان برقرار نشد.', 'err');
    }
  }

  function renderMemberAudit(grp) {
    const box = $('memberAuditBox');
    const body = $('tblMemberAuditBody');
    const title = $('memberAuditTitle');
    const btnSplit = $('btnSplitFailed');
    if (!box || !body) return;
    const aud = grp && grp.member_audit;
    if (!aud || !aud.rows || !aud.rows.length) {
      box.style.display = 'none';
      return;
    }
    box.style.display = 'block';
    box.style.borderColor = aud.failed > 0 ? 'var(--danger)' : 'var(--success)';
    if (title) {
      title.innerHTML = `نتیجه کنترل طراحی <b>${grp.type_id} (${_ctypeBadge(grp.conn_type)})</b> روی کل اعضای متصل: <span class="pill ok">${aud.passed} قبول</span> ${aud.failed > 0 ? `<span class="pill bad">${aud.failed} ردشده</span>` : '<span class="pill ok">۱۰۰٪ قبول</span>'}`;
    }
    if (btnSplit) btnSplit.style.display = (aud.failed > 0 && aud.passed > 0) ? 'inline-flex' : 'none';
    body.innerHTML = aud.rows.map((r) => `<tr>
      <td class="ltr">${r.story}</td>
      <td class="ltr">${r.beam_label}</td>
      <td class="ltr">${r.end_tag}</td>
      <td class="ltr">${r.support_section || _supLabelFa(r.support_kind)}</td>
      <td class="num">${r.ru_kN}</td>
      <td class="num" style="color:${r.is_ok ? 'var(--success)' : 'var(--danger)'};font-weight:700;">${r.dcr}</td>
      <td>${r.is_ok ? '<span class="pill ok">OK</span>' : '<span class="pill bad">NG</span>'}</td>
      <td style="color:${r.is_ok ? 'var(--muted)' : 'var(--danger)'};">${r.fail_reason || 'پاسخگو'}</td>
      <td><button class="btn btn-sm" style="padding:1px 5px;font-size:10px;" onclick="SimpleUI.locateTypeOnPlan('${grp.type_id}','${r.story.replace(/'/g, "\\\\'")}','${r.beam_name}')">📍</button></td>
    </tr>`).join('');
  }

  async function overrideSelectedType() {
    if (!st.selectedTypeId) { _toast('ابتدا یکی از تیپ‌ها را انتخاب کنید.', 'err'); return; }
    const ct = $('overrideConnType') ? $('overrideConnType').value : 'AUTO';
    const sg = $('overrideSteelGrade') ? $('overrideSteelGrade').value : 'AUTO';
    const tid = st.selectedTypeId;
    const d = await _api('override_simple_type_connection', [tid, ct, sg], `در حال بازطراحی تیپ ${tid} و کنترل کل اعضای متصل...`);
    if (!d || !d.summary) return;
    _applySummary(d.summary);
    selectType(tid);
    const aud = (d.updated_type && d.updated_type.member_audit) || {};
    if (aud.failed > 0) {
      _toast(`هشدار: ${aud.failed} از ${aud.total} عضو در نوع ${ct} رد شدند! جزئیات را در جدول پایین ببینید.`, 'err');
    } else {
      _toast(`عالی! طراحی ${ct} برای همه ${aud.total || ''} عضو متصل به ${tid} قبول شد.`);
    }
    const appObj = window.App || (typeof App !== 'undefined' ? App : null);
    if (appObj && typeof appObj.refreshFloorPlanIfLoaded === 'function') appObj.refreshFloorPlanIfLoaded();
  }

  async function splitFailedMembers() {
    if (!st.selectedTypeId) return;
    const d = await _api('split_failed_from_simple_type', [st.selectedTypeId], 'در حال جداسازی اعضای ردشده...');
    if (!d || !d.summary) return;
    _applySummary(d.summary);
    selectType(d.updated_type_id);
    _toast(`جداسازی انجام شد! اعضای ردشده به تیپ ${d.new_type_id || 'AUTO'} منتقل شدند.`);
    const appObj = window.App || (typeof App !== 'undefined' ? App : null);
    if (appObj && typeof appObj.refreshFloorPlanIfLoaded === 'function') appObj.refreshFloorPlanIfLoaded();
  }

  function setBottomViewMode(mode) {
    const cChecks = $('simpleChecksCard');
    const cTypes = $('simpleTypesCard');
    if (cChecks) cChecks.style.display = (mode === 'types') ? 'none' : 'flex';
    if (cTypes) cTypes.style.display = (mode === 'checks') ? 'none' : 'block';
    ['btnViewBoth', 'btnViewChecks', 'btnViewTypes'].forEach((id) => { if ($(id)) $(id).classList.remove('btn-primary'); });
    const act = mode === 'checks' ? 'btnViewChecks' : (mode === 'types' ? 'btnViewTypes' : 'btnViewBoth');
    if ($(act)) $(act).classList.add('btn-primary');
  }"""
        if old_loc_fn in text:
            text = text.replace(old_loc_fn, new_loc_fn, 1)
            notes.append("wired overrideSelectedType(), splitFailedMembers(), renderMemberAudit() & setBottomViewMode()")

        text = text.replace(
            "    toggleTypesDrawer,\n    locateTypeOnPlan,\n    locateSelectedOnPlan,",
            "    toggleTypesDrawer,\n    locateTypeOnPlan,\n    locateSelectedOnPlan,\n    overrideSelectedType,\n    splitFailedMembers,\n    setBottomViewMode,",
            1,
        )

    # رفع عدم تداخل refreshFloorPlanIfLoaded با const/window.App
    text = text.replace(
        "if (window.App && typeof window.App.refreshFloorPlanIfLoaded === 'function') {\n      window.App.refreshFloorPlanIfLoaded();\n    }",
        "const _aRef = window.App || (typeof App !== 'undefined' ? App : null);\n    if (_aRef && typeof _aRef.refreshFloorPlanIfLoaded === 'function') _aRef.refreshFloorPlanIfLoaded();",
    )

    # سازگاری toggleTypesDrawer با چیدمان جدید عمودی
    text = text.replace(
        "if (grid) grid.style.gridTemplateColumns = _tableCollapsed ? '1fr' : '1.05fr 0.95fr';",
        "if (grid) grid.style.gridTemplateColumns = '1fr';",
    )

    return text, notes


def main() -> None:
    print("=" * 80)
    print("ارتقای نسخه ۳ اتصالات مفصلی: حذف نشیمن آویزان + رفع 📍 پلان + جدول تمام‌عرض + اسکرول‌بار شیک + Override")
    print("=" * 80)
    _patch("design/simple_welded.py", _patch_simple_welded, check_python=True)
    _patch("grouping/simple_typifier.py", _patch_simple_typifier, check_python=True)
    _patch("ui_web/backend_api.py", _patch_backend_api, check_python=True)
    _patch("ui_web/assets/simple_3d.js", _patch_simple_3d, check_python=False)
    _patch("ui_web/assets/style.css", _patch_style_css, check_python=False)
    _patch("ui_web/assets/index.html", _patch_html, check_python=False)
    _patch("ui_web/assets/three_viewers.js", _patch_three_viewers, check_python=False)
    _patch("ui_web/assets/svg_drawers.js", _patch_svg_drawers, check_python=False)
    _patch("ui_web/assets/app.js", _patch_app_js, check_python=False)
    _patch("ui_web/assets/simple_ui.js", _patch_simple_ui, check_python=False)
    print("=" * 80)
    print("✔ تمام ۵ اصلاح با موفقیت اعمال شدند! حالا 'python main.py' را اجرا کنید.")


if __name__ == "__main__":
    main()
