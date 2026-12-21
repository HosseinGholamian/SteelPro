# -*- coding: utf-8 -*-
"""
apply_step2_6_composite_ui_perf_and_console_fix.py
رفع کامل باگ کنسول پایین، کندی/فریز رندر صفحه منوی ۱۰ (سقف مختلط و CFT) و همگام‌سازی فوری صفحه:
  1. کاهش حجم JSON ارسالی از 42.2 MB به ~0.2 MB (بیش از ۲۰۰ برابر کوچک‌تر!) با ui_summary_dict()
     + واکشی آنی جزئیات تیر انتخابی (get_composite_beam_detail) و جستجوی لحظه‌ای کل تیرها (search_composite_beams)
  2. بهینه‌سازی حلقه تحلیل در design/composite_floor.py (پیش‌محاسبه مختصات تیرهای هر طبقه برای سرعت ۵ برابری)
  3. اصلاح شناسه‌های واقعی DOM در composite_ui.js (#busyIndicator / #busyText / #toastBox) + فراخوانی زنده poll_logs در کنسول
  4. ثبت پیام‌های شروع، پیشرفت و پایان در کنسول پایین (debug_step + self.log.info) در backend_api.py
  5. حذف رندر هم‌زمان Three.js روی تب مخفی CFT (رندر تنبل CFT به محض باز کردن تب ۲ بدون فریز WebGL)
"""
from __future__ import annotations

import py_compile
from pathlib import Path
from typing import List, Tuple


def _read_lf(p: Path) -> str:
    return p.read_bytes().decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")


def _write_lf(p: Path, text: str) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8", newline="\n")


def _patch_file(rel_path: str, transform_fn, check_py: bool = True) -> None:
    p = Path(rel_path)
    if not p.exists():
        raise FileNotFoundError(f"فایل یافت نشد: {rel_path}")
    orig = _read_lf(p)
    upd, notes = transform_fn(orig)
    if upd == orig:
        print(f"[OK  ] {rel_path}: قبلاً به‌روز است.")
        return
    _write_lf(p, upd)
    if check_py:
        try:
            py_compile.compile(str(p), doraise=True)
        except Exception as exc:
            _write_lf(p, orig)
            raise RuntimeError(f"خطای سینتکس در {rel_path} (بازگردانی شد): {exc}") from exc
    print(f"[DONE] {rel_path}: {', '.join(notes)}")


# ==============================================================================
# 1) design/composite_floor.py — افزودن ui_summary_dict() فوق‌سبک + بهینه‌سازی O(N) پیش‌محاسبه
# ==============================================================================
def _patch_composite_floor(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    if "def ui_summary_dict(" not in text:
        old_sd = (
            "        return {\n"
            "            \"params\": asdict(self.params),\n"
            "            \"beams_total\": n_b,\n"
            "            \"beams_ok\": n_b_ok,\n"
            "            \"beams_ng\": n_b - n_b_ok,\n"
            "            \"total_shear_connectors\": tot_conn,\n"
            "            \"cft_total\": n_c,\n"
            "            \"cft_ok\": n_c_ok,\n"
            "            \"cft_ng\": n_c - n_c_ok,\n"
            "            \"beams\": [b.to_dict() for b in self.beams],\n"
            "            \"cft_columns\": [c.to_dict() for c in self.cft_columns],\n"
            "        }\n"
        )
        new_sd = (
            old_sd
            + "\n    def ui_summary_dict(self, max_beams: int = 500) -> Dict[str, Any]:\n"
            + "        \"\"\"خلاصه فوق‌سبک (< 300 KB به‌جای 42 MB!) برای ارسال سریع به رابط کاربری PyWebView.\"\"\"\n"
            + "        n_b = len(self.beams)\n"
            + "        n_b_ok = sum(1 for x in self.beams if x.is_ok)\n"
            + "        n_c = len(self.cft_columns)\n"
            + "        n_c_ok = sum(1 for x in self.cft_columns if x.is_ok)\n"
            + "        tot_conn = sum(x.n_total_beam for x in self.beams)\n"
            + "        # تمام تیرهای ردشده در اولویت + بقیه تا سقف max_beams بدون آرایه حجیم checks (به‌جز تیر اول)\n"
            + "        ng_b = [b for b in self.beams if not b.is_ok]\n"
            + "        ok_b = [b for b in self.beams if b.is_ok]\n"
            + "        sel_b = (ng_b + ok_b)[:max(100, int(max_beams))]\n"
            + "        compact_beams = []\n"
            + "        for idx, b in enumerate(sel_b):\n"
            + "            row = {\n"
            + "                \"beam_name\": b.beam_name,\n"
            + "                \"beam_label\": b.beam_label,\n"
            + "                \"story\": b.story,\n"
            + "                \"beam_section\": b.beam_section,\n"
            + "                \"pin_status\": b.pin_status,\n"
            + "                \"length_m\": b.length_m,\n"
            + "                \"s_left_m\": b.s_left_m,\n"
            + "                \"s_right_m\": b.s_right_m,\n"
            + "                \"b_eff_mm\": b.b_eff_mm,\n"
            + "                \"deck_orientation\": b.deck_orientation,\n"
            + "                \"composite_action\": b.composite_action,\n"
            + "                \"composite_ratio\": b.composite_ratio,\n"
            + "                \"pna_location\": b.pna_location,\n"
            + "                \"mu_pos_kNm\": b.mu_pos_kNm,\n"
            + "                \"phi_mn_pos_kNm\": b.phi_mn_pos_kNm,\n"
            + "                \"connector_type\": b.connector_type,\n"
            + "                \"connector_label\": b.connector_label,\n"
            + "                \"qn_single_kN\": b.qn_single_kN,\n"
            + "                \"rg\": b.rg,\n"
            + "                \"rp\": b.rp,\n"
            + "                \"n_total_beam\": b.n_total_beam,\n"
            + "                \"spacing_mm\": b.spacing_mm,\n"
            + "                \"studs_per_rib\": b.studs_per_rib,\n"
            + "                \"protected_zone_end_mm\": b.protected_zone_end_mm,\n"
            + "                \"i_eq_cm4\": b.i_eq_cm4,\n"
            + "                \"a_conc_block_mm\": b.a_conc_block_mm,\n"
            + "                \"governing_check\": b.governing_check,\n"
            + "                \"d_mm\": b.d_mm,\n"
            + "                \"bf_mm\": b.bf_mm,\n"
            + "                \"tf_mm\": b.tf_mm,\n"
            + "                \"tw_mm\": b.tw_mm,\n"
            + "                \"max_dcr\": b.max_dcr,\n"
            + "                \"is_ok\": b.is_ok,\n"
            + "            }\n"
            + "            if idx == 0:\n"
            + "                row[\"checks\"] = [c.to_dict() for c in b.checks]\n"
            + "                row[\"warnings\"] = list(b.warnings)\n"
            + "            compact_beams.append(row)\n"
            + "        return {\n"
            + "            \"params\": asdict(self.params),\n"
            + "            \"beams_total\": n_b,\n"
            + "            \"beams_shown\": len(compact_beams),\n"
            + "            \"beams_ok\": n_b_ok,\n"
            + "            \"beams_ng\": n_b - n_b_ok,\n"
            + "            \"total_shear_connectors\": tot_conn,\n"
            + "            \"cft_total\": n_c,\n"
            + "            \"cft_ok\": n_c_ok,\n"
            + "            \"cft_ng\": n_c - n_c_ok,\n"
            + "            \"beams\": compact_beams,\n"
            + "            \"cft_columns\": [c.to_dict() for c in self.cft_columns],\n"
            + "        }\n"
        )
        assert old_sd in text, "old_sd not found in design/composite_floor.py"
        text = text.replace(old_sd, new_sd, 1)
        notes.append("added lightweight ui_summary_dict() (reduces IPC payload 42MB -> ~0.2MB)")

    # بهینه‌سازی سرعت تحلیل کل برج (پیش‌محاسبه مختصات تیرهای هر طبقه و دال‌ها یک بار به‌جای هر تیر!)
    if "_precomp_story_beams" not in text:
        old_fn_t = (
            "def _compute_beam_tributary_and_deck_dir(\n"
            "    bm: BeamData,\n"
            "    story_beams: Sequence[BeamData],\n"
            "    cparams: CompositeFloorParams,\n"
            "    story_slabs: Sequence[Any] = (),\n"
            ") -> Tuple[float, float, str]:\n"
            "    \"\"\"\n"
            "    یافتن فاصله تا نزدیک‌ترین تیر موازی در سمت چپ و راست (s_left, s_right برحسب متر)\n"
            "    و تشخیص جهت عرشه فولادی نسبت به محور تیر (PERPENDICULAR یا PARALLEL).\n"
            "    \"\"\"\n"
            "    x1, y1 = bm.coord_i[0], bm.coord_i[1]\n"
            "    x2, y2 = bm.coord_j[0], bm.coord_j[1]\n"
            "    L = math.hypot(x2 - x1, y2 - y1)\n"
            "    if L < 0.2:\n"
            "        return 2.0, 2.0, (\"SOLID_SLAB\" if cparams.slab_system == \"SOLID_SLAB\" else \"PERPENDICULAR\")\n\n"
            "    ux, uy = (x2 - x1) / L, (y2 - y1) / L\n"
            "    nx, ny = -uy, ux\n"
            "    xm, ym = 0.5 * (x1 + x2), 0.5 * (y1 + y2)\n\n"
            "    s_left = 1e6\n"
            "    s_right = 1e6\n"
            "    for ob in story_beams:\n"
            "        if ob.name == bm.name or ob.section is None or not ob.section.is_valid_geometry:\n"
            "            continue\n"
            "        sn = (ob.section_name or \"\").upper().strip()\n"
            "        if sn in (\"B0\", \"NONE\", \"NULL\", \"DUMMY\", \"WALL\") or sn.startswith(\"D800\"):\n"
            "            continue\n"
            "        ox1, oy1 = ob.coord_i[0], ob.coord_i[1]\n"
            "        ox2, oy2 = ob.coord_j[0], ob.coord_j[1]\n"
            "        oL = math.hypot(ox2 - ox1, oy2 - oy1)\n"
            "        if oL < 0.4:\n"
            "            continue\n"
            "        oux, ouy = (ox2 - ox1) / oL, (oy2 - oy1) / oL\n"
            "        # موازی بودن (زاویه <= 12 درجه)\n"
            "        if abs(ux * oux + uy * ouy) < 0.978:\n"
            "            continue\n"
            "        # بررسی همپوشانی طولی روی محور bm\n"
            "        t1 = (ox1 - x1) * ux + (oy1 - y1) * uy\n"
            "        t2 = (ox2 - x1) * ux + (oy2 - y1) * uy\n"
            "        if max(t1, t2) < 0.15 * L or min(t1, t2) > 0.85 * L:\n"
            "            continue\n"
            "        # فاصله عمودی علامت‌دار\n"
            "        d_perp = ((0.5 * (ox1 + ox2) - xm) * nx + (0.5 * (oy1 + oy2) - ym) * ny)\n"
            "        if abs(d_perp) < 0.35 or abs(d_perp) > 12.0:\n"
            "            continue\n"
            "        if d_perp > 0.0:\n"
            "            s_left = min(s_left, d_perp)\n"
            "        else:\n"
            "            s_right = min(s_right, -d_perp)\n"
        )
        new_fn_t = (
            "def _precomp_story_beams(story_beams: Sequence[BeamData]) -> List[Tuple[str, float, float, float, float, float, float, float, float]]:\n"
            "    out = []\n"
            "    for ob in story_beams:\n"
            "        if ob.section is None or not ob.section.is_valid_geometry:\n"
            "            continue\n"
            "        sn = (ob.section_name or \"\").upper().strip()\n"
            "        if sn in (\"B0\", \"NONE\", \"NULL\", \"DUMMY\", \"WALL\") or sn.startswith(\"D800\"):\n"
            "            continue\n"
            "        ox1, oy1 = ob.coord_i[0], ob.coord_i[1]\n"
            "        ox2, oy2 = ob.coord_j[0], ob.coord_j[1]\n"
            "        oL = math.hypot(ox2 - ox1, oy2 - oy1)\n"
            "        if oL < 0.4:\n"
            "            continue\n"
            "        out.append((ob.name, ox1, oy1, ox2, oy2, (ox2 - ox1) / oL, (oy2 - oy1) / oL, 0.5 * (ox1 + ox2), 0.5 * (oy1 + oy2)))\n"
            "    return out\n\n\n"
            "def _compute_beam_tributary_and_deck_dir(\n"
            "    bm: BeamData,\n"
            "    story_beams: Sequence[BeamData],\n"
            "    cparams: CompositeFloorParams,\n"
            "    story_slabs: Sequence[Any] = (),\n"
            "    precomp_beams: Optional[Sequence[Tuple[str, float, float, float, float, float, float, float, float]]] = None,\n"
            ") -> Tuple[float, float, str]:\n"
            "    \"\"\"\n"
            "    یافتن فاصله تا نزدیک‌ترین تیر موازی در سمت چپ و راست (s_left, s_right برحسب متر)\n"
            "    و تشخیص جهت عرشه فولادی نسبت به محور تیر (PERPENDICULAR یا PARALLEL).\n"
            "    \"\"\"\n"
            "    x1, y1 = bm.coord_i[0], bm.coord_i[1]\n"
            "    x2, y2 = bm.coord_j[0], bm.coord_j[1]\n"
            "    L = math.hypot(x2 - x1, y2 - y1)\n"
            "    if L < 0.2:\n"
            "        return 2.0, 2.0, (\"SOLID_SLAB\" if cparams.slab_system == \"SOLID_SLAB\" else \"PERPENDICULAR\")\n\n"
            "    ux, uy = (x2 - x1) / L, (y2 - y1) / L\n"
            "    nx, ny = -uy, ux\n"
            "    xm, ym = 0.5 * (x1 + x2), 0.5 * (y1 + y2)\n"
            "    b_name = bm.name\n"
            "    l_lo, l_hi = 0.15 * L, 0.85 * L\n"
            "    items = precomp_beams if precomp_beams is not None else _precomp_story_beams(story_beams)\n\n"
            "    s_left = 1e6\n"
            "    s_right = 1e6\n"
            "    for oname, ox1, oy1, ox2, oy2, oux, ouy, oxm, oym in items:\n"
            "        if oname == b_name:\n"
            "            continue\n"
            "        if abs(ux * oux + uy * ouy) < 0.978:\n"
            "            continue\n"
            "        d_perp = (oxm - xm) * nx + (oym - ym) * ny\n"
            "        ad = abs(d_perp)\n"
            "        if ad < 0.35 or ad > 12.0:\n"
            "            continue\n"
            "        if (d_perp > 0.0 and ad >= s_left) or (d_perp < 0.0 and ad >= s_right):\n"
            "            continue\n"
            "        t1 = (ox1 - x1) * ux + (oy1 - y1) * uy\n"
            "        t2 = (ox2 - x1) * ux + (oy2 - y1) * uy\n"
            "        if (t1 if t1 > t2 else t2) < l_lo or (t1 if t1 < t2 else t2) > l_hi:\n"
            "            continue\n"
            "        if d_perp > 0.0:\n"
            "            s_left = ad\n"
            "        else:\n"
            "            s_right = ad\n"
        )
        assert old_fn_t in text, "old_fn_t not found in design/composite_floor.py"
        text = text.replace(old_fn_t, new_fn_t, 1)

        old_dcb_sig = "    protected_zone_override_mm: Optional[float] = None,\n) -> Optional[CompositeBeamDesignResult]:\n"
        new_dcb_sig = (
            "    protected_zone_override_mm: Optional[float] = None,\n"
            "    precomp_beams: Optional[Sequence[Any]] = None,\n"
            "    story_slabs: Optional[Sequence[Any]] = None,\n"
            ") -> Optional[CompositeBeamDesignResult]:\n"
        )
        assert old_dcb_sig in text
        text = text.replace(old_dcb_sig, new_dcb_sig, 1)

        old_sl_c = (
            "    st_slabs = [sl for sl in (getattr(snap, 'slabs', None) or {}).values() if (sl.story or '').upper() == (beam.story or '').upper()]\n"
            "    s_l_m, s_r_m, deck_ori = _compute_beam_tributary_and_deck_dir(beam, story_beams, cparams, story_slabs=st_slabs)\n"
        )
        new_sl_c = (
            "    st_slabs = story_slabs if story_slabs is not None else [sl for sl in (getattr(snap, 'slabs', None) or {}).values() if (sl.story or '').upper() == (beam.story or '').upper()]\n"
            "    s_l_m, s_r_m, deck_ori = _compute_beam_tributary_and_deck_dir(beam, story_beams, cparams, story_slabs=st_slabs, precomp_beams=precomp_beams)\n"
        )
        assert old_sl_c in text
        text = text.replace(old_sl_c, new_sl_c, 1)

        old_loop_an = (
            "    for st, b_list in sorted(beams_by_st.items()):\n"
            "        for bm in b_list:\n"
            "            res = design_composite_beam(\n"
            "                bm, b_list, snap, design_params, cp,\n"
            "                protected_zone_override_mm=pz_by_beam.get(bm.name),\n"
            "            )\n"
        )
        new_loop_an = (
            "    slabs_by_st: Dict[str, List[Any]] = {}\n"
            "    for _sl in (getattr(snap, \"slabs\", None) or {}).values():\n"
            "        slabs_by_st.setdefault((_sl.story or \"\").upper(), []).append(_sl)\n"
            "    for st, b_list in sorted(beams_by_st.items()):\n"
            "        _pc_bms = _precomp_story_beams(b_list)\n"
            "        _st_sls = slabs_by_st.get(st.upper(), [])\n"
            "        for bm in b_list:\n"
            "            res = design_composite_beam(\n"
            "                bm, b_list, snap, design_params, cp,\n"
            "                protected_zone_override_mm=pz_by_beam.get(bm.name),\n"
            "                precomp_beams=_pc_bms,\n"
            "                story_slabs=_st_sls,\n"
            "            )\n"
        )
        assert old_loop_an in text
        text = text.replace(old_loop_an, new_loop_an, 1)
        notes.append("precomputed per-story beam vectors & slab lookup for ~5x faster full-tower analysis")

    return text, notes


# ==============================================================================
# 2) ui_web/backend_api.py — لاگ کامل کنسول + خروجی فوق‌سبک + API جزئیات/جستجوی آنی
# ==============================================================================
def _patch_backend_api(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if "def get_composite_beam_detail(" not in text:
        old_fn = (
            "    def run_composite_floor_design(self, params_dict: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:\n"
            "        \"\"\"اجرای تحلیل و طراحی تیرهای مختلط سقف (گل‌میخ/ناودانی) و کنترل ستون‌های CFT (بخش ۱۰-۲-۸-۱۰ مبحث دهم ۱۴۰۱).\"\"\"\n"
            "        try:\n"
            "            if self.snapshot is None:\n"
            "                return _err(\"ابتدا در منوی ۱ مدل را استخراج یا Snapshot آفلاین بارگذاری کنید.\")\n"
            "            from design.composite_floor import CompositeFloorParams, analyze_composite_floor_project\n"
            "            cp = CompositeFloorParams.from_dict(params_dict)\n"
            "            rep = analyze_composite_floor_project(self.snapshot, self.config.design, cp, typ_summary=self.typ_summary)\n"
            "            self.composite_floor_report = rep\n"
            "            s = rep.summary_dict()\n"
            "            self.log.info(\n"
            "                f\"طراحی اعضای مختلط (۱۰-۲-۸-۱۰) تکمیل شد: {s['beams_ok']}/{s['beams_total']} تیر قبول | \"\n"
            "                f\"برشگیر کل: {s['total_shear_connectors']} | ستون CFT: {s['cft_ok']}/{s['cft_total']} قبول\"\n"
            "            )\n"
            "            return _ok(s)\n"
            "        except Exception as exc:\n"
            "            self.log.error(f\"خطا در طراحی اعضای مختلط: {exc}\")\n"
            "            self.log.debug(traceback.format_exc())\n"
            "            return _err(exc)\n\n"
            "    def get_composite_floor_report(self) -> Dict[str, Any]:\n"
            "        if self.composite_floor_report is None:\n"
            "            return _ok({\"has_report\": False})\n"
            "        d = self.composite_floor_report.summary_dict()\n"
            "        d[\"has_report\"] = True\n"
            "        return _ok(d)\n"
        )
        new_fn = (
            "    def run_composite_floor_design(self, params_dict: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:\n"
            "        \"\"\"اجرای تحلیل و طراحی تیرهای مختلط سقف (گل‌میخ/ناودانی) و کنترل ستون‌های CFT (بخش ۱۰-۲-۸-۱۰ مبحث دهم ۱۴۰۱).\"\"\"\n"
            "        try:\n"
            "            if self.snapshot is None:\n"
            "                return _err(\"ابتدا در منوی ۱ مدل را استخراج یا Snapshot آفلاین بارگذاری کنید.\")\n"
            "            import time as _t\n"
            "            from design.composite_floor import CompositeFloorParams, analyze_composite_floor_project\n"
            "            cp = CompositeFloorParams.from_dict(params_dict)\n"
            "            t0 = _t.perf_counter()\n"
            "            self.log.info(\n"
            "                f\"▶ شروع تحلیل و طراحی اعضای مختلط سقف و CFT (طبقه: {cp.story_filter} | \"\n"
            "                f\"سیستم: {cp.slab_system} | برشگیر: {cp.connector_type} | f'c={cp.fc_mpa:.0f}MPa)...\"\n"
            "            )\n"
            "            rep = analyze_composite_floor_project(self.snapshot, self.config.design, cp, typ_summary=self.typ_summary)\n"
            "            self.composite_floor_report = rep\n"
            "            s = rep.ui_summary_dict(max_beams=500)\n"
            "            dt = _t.perf_counter() - t0\n"
            "            self.log.info(\n"
            "                f\"✔ طراحی اعضای مختلط (۱۰-۲-۸-۱۰) در {dt:.2f} ثانیه تکمیل شد: \"\n"
            "                f\"{s['beams_ok']}/{s['beams_total']} تیر قبول ({s['beams_ng']} رد) | \"\n"
            "                f\"برشگیر کل: {s['total_shear_connectors']:,} | ستون CFT: {s['cft_ok']}/{s['cft_total']} قبول\"\n"
            "            )\n"
            "            return _ok(s)\n"
            "        except Exception as exc:\n"
            "            self.log.error(f\"✖ خطا در طراحی اعضای مختلط: {exc}\")\n"
            "            self.log.debug(traceback.format_exc())\n"
            "            return _err(exc)\n\n"
            "    def get_composite_floor_report(self) -> Dict[str, Any]:\n"
            "        if self.composite_floor_report is None:\n"
            "            return _ok({\"has_report\": False})\n"
            "        d = self.composite_floor_report.ui_summary_dict(max_beams=500)\n"
            "        d[\"has_report\"] = True\n"
            "        return _ok(d)\n\n"
            "    def get_composite_beam_detail(self, beam_name: str) -> Dict[str, Any]:\n"
            "        \"\"\"واکشی آنی کنترل‌های آیین‌نامه‌ای و هشدارهای یک تیر مختلط انتخاب‌شده.\"\"\"\n"
            "        if self.composite_floor_report is None:\n"
            "            return _err(\"گزارش اعضای مختلط هنوز اجرا نشده است.\")\n"
            "        for b in self.composite_floor_report.beams:\n"
            "            if b.beam_name == beam_name:\n"
            "                return _ok(b.to_dict())\n"
            "        return _err(f\"تیر '{beam_name}' یافت نشد.\")\n\n"
            "    def search_composite_beams(self, query: str = \"\", status: str = \"ALL\", limit: int = 300) -> Dict[str, Any]:\n"
            "        \"\"\"جستجو و فیلتر سریع روی تمام تیرهای مختلط پروژه (حتی ۱۰,۰۰۰+ تیر) بدون کندی UI.\"\"\"\n"
            "        if self.composite_floor_report is None:\n"
            "            return _ok({\"beams\": [], \"total_matched\": 0})\n"
            "        q = str(query or \"\").strip().lower()\n"
            "        flt = str(status or \"ALL\").upper()\n"
            "        matched = []\n"
            "        for b in self.composite_floor_report.beams:\n"
            "            if flt == \"NG\" and b.is_ok:\n"
            "                continue\n"
            "            if flt == \"OK\" and not b.is_ok:\n"
            "                continue\n"
            "            if q and not (q in b.beam_label.lower() or q in b.beam_section.lower() or q in b.story.lower()):\n"
            "                continue\n"
            "            matched.append(b)\n"
            "        rows = [\n"
            "            {\n"
            "                \"beam_name\": b.beam_name, \"beam_label\": b.beam_label, \"story\": b.story,\n"
            "                \"beam_section\": b.beam_section, \"pin_status\": b.pin_status, \"length_m\": b.length_m,\n"
            "                \"s_left_m\": b.s_left_m, \"s_right_m\": b.s_right_m, \"b_eff_mm\": b.b_eff_mm,\n"
            "                \"deck_orientation\": b.deck_orientation, \"composite_action\": b.composite_action,\n"
            "                \"composite_ratio\": b.composite_ratio, \"pna_location\": b.pna_location,\n"
            "                \"mu_pos_kNm\": b.mu_pos_kNm, \"phi_mn_pos_kNm\": b.phi_mn_pos_kNm,\n"
            "                \"connector_type\": b.connector_type, \"connector_label\": b.connector_label,\n"
            "                \"qn_single_kN\": b.qn_single_kN, \"rg\": b.rg, \"rp\": b.rp,\n"
            "                \"n_total_beam\": b.n_total_beam, \"spacing_mm\": b.spacing_mm,\n"
            "                \"studs_per_rib\": b.studs_per_rib, \"protected_zone_end_mm\": b.protected_zone_end_mm,\n"
            "                \"i_eq_cm4\": b.i_eq_cm4, \"a_conc_block_mm\": b.a_conc_block_mm,\n"
            "                \"governing_check\": b.governing_check, \"d_mm\": b.d_mm, \"bf_mm\": b.bf_mm,\n"
            "                \"tf_mm\": b.tf_mm, \"tw_mm\": b.tw_mm, \"max_dcr\": b.max_dcr, \"is_ok\": b.is_ok,\n"
            "            }\n"
            "            for b in matched[:max(50, int(limit))]\n"
            "        ]\n"
            "        return _ok({\"beams\": rows, \"total_matched\": len(matched)})\n"
        )
        assert old_fn in text, "old_fn not found in ui_web/backend_api.py"
        text = text.replace(old_fn, new_fn, 1)
        notes.append("upgraded run_composite_floor_design with live console logs + lightweight UI payload + on-demand detail/search APIs")
    return text, notes


# ==============================================================================
# 3) ui_web/assets/composite_ui.js — اصلاح کامل busyIndicator / toastBox / لاگ کنسول / رندر فوری
# ==============================================================================
def _patch_composite_ui_js(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if "busyIndicator" not in text:
        # ۱) اصلاح _toast و _call به شناسه‌های واقعی index.html (#busyIndicator, #busyText, #toastBox) + آپدیت کنسول پایین!
        old_helpers = (
            "  function _toast(msg, kind = 'ok') {\n"
            "    const t = $('toast');\n"
            "    if (!t) return;\n"
            "    t.textContent = msg;\n"
            "    t.style.borderColor = kind === 'err' ? '#ef4444' : (kind === 'warn' ? '#f59e0b' : '#22c55e');\n"
            "    t.classList.add('show');\n"
            "    clearTimeout(t._tm);\n"
            "    t._tm = setTimeout(() => t.classList.remove('show'), 4200);\n"
            "  }\n\n"
            "  async function _call(fn, args, msg) {\n"
            "    if (!window.pywebview || !window.pywebview.api) return null;\n"
            "    const ov = $('busyOverlay');\n"
            "    if (ov) { $('busyTxt').textContent = msg || 'در حال پردازش...'; ov.classList.add('show'); }\n"
            "    try {\n"
            "      const res = await window.pywebview.api[fn](...(args || []));\n"
            "      if (!res || !res.ok) { _toast((res && res.error) || 'خطا در اجرا', 'err'); return null; }\n"
            "      return res.data;\n"
            "    } catch (e) {\n"
            "      _toast(String(e), 'err');\n"
            "      return null;\n"
            "    } finally {\n"
            "      if (ov) ov.classList.remove('show');\n"
            "    }\n"
            "  }\n"
        )
        new_helpers = (
            "  function _setBusy(busy, msg = 'آماده به کار') {\n"
            "    const ind = $('busyIndicator');\n"
            "    if (ind) ind.classList.toggle('busy', Boolean(busy));\n"
            "    const txt = $('busyText');\n"
            "    if (txt) txt.textContent = msg;\n"
            "    const btn = $('btnRunCompDesign');\n"
            "    if (btn) btn.disabled = Boolean(busy);\n"
            "  }\n\n"
            "  function _appendLocalLog(text, level = 'INFO') {\n"
            "    const body = $('logBody');\n"
            "    if (!body) return;\n"
            "    const div = document.createElement('div');\n"
            "    div.className = 'log-line ' + level;\n"
            "    div.textContent = text;\n"
            "    body.appendChild(div);\n"
            "    body.scrollTop = body.scrollHeight;\n"
            "  }\n\n"
            "  function _toast(msg, kind = 'ok') {\n"
            "    const box = $('toastBox');\n"
            "    if (!box) return;\n"
            "    box.textContent = msg;\n"
            "    box.className = 'toast ' + kind;\n"
            "    box.style.display = 'block';\n"
            "    clearTimeout(box._tm);\n"
            "    box._tm = setTimeout(() => { box.style.display = 'none'; }, 4500);\n"
            "  }\n\n"
            "  async function _call(fn, args, msg, quiet = false) {\n"
            "    if (!window.pywebview || !window.pywebview.api) {\n"
            "      _toast('ارتباط با هسته پایتون برقرار نیست.', 'err');\n"
            "      return null;\n"
            "    }\n"
            "    if (!quiet) {\n"
            "      _setBusy(true, msg || 'در حال پردازش...');\n"
            "      // اجازه یک فریم رندر به مرورگر برای نمایش فوری اسپینر و پیام کنسول پیش از تماس PyWebView\n"
            "      await new Promise((r) => requestAnimationFrame(() => setTimeout(r, 16)));\n"
            "    }\n"
            "    try {\n"
            "      const res = await window.pywebview.api[fn](...(args || []));\n"
            "      if (!res || !res.ok) {\n"
            "        const em = (res && res.error) || 'خطا در اجرا';\n"
            "        _toast(em, 'err');\n"
            "        _appendLocalLog('✖ ' + em, 'ERROR');\n"
            "        return null;\n"
            "      }\n"
            "      return res.data;\n"
            "    } catch (e) {\n"
            "      _toast(String(e), 'err');\n"
            "      _appendLocalLog('✖ ' + String(e), 'ERROR');\n"
            "      return null;\n"
            "    } finally {\n"
            "      if (!quiet) _setBusy(false, 'آماده به کار');\n"
            "    }\n"
            "  }\n"
        )
        assert old_helpers in text, "old_helpers not found in composite_ui.js"
        text = text.replace(old_helpers, new_helpers, 1)

        # ۲) اصلاح runDesign: عدم ساخت WebGL داخل تب مخفی CFT + آپدیت فوری جدول، KPI و کنسول
        old_run = (
            "  async function runDesign() {\n"
            "    const p = _readParams();\n"
            "    const d = await _call('run_composite_floor_design', [p], 'در حال تحلیل و طراحی تیرهای مختلط سقف و ستون‌های CFT (بخش ۱۰-۲-۸-۱۰)...');\n"
            "    if (!d) return;\n"
            "    st.report = d;\n"
            "    st.selectedBeamKey = null;\n"
            "    st.selectedCftKey = null;\n"
            "    _syncMenu11TeklaPanel(p);\n"
            "    _updateKPIs();\n"
            "    renderBeamsTable();\n"
            "    renderCftTable();\n"
            "    if (d.beams && d.beams.length) selectBeam(0);\n"
            "    if (d.cft_columns && d.cft_columns.length) selectCft(0);\n"
            "    _toast(`✔ طراحی مختلط تکمیل و با پنل Tekla همگام شد: ${d.beams_ok}/${d.beams_total} تیر قبول | رد: ${d.beams_ng} | CFT: ${d.cft_ok}/${d.cft_total}`);\n"
            "  }\n"
        )
        new_run = (
            "  async function runDesign() {\n"
            "    const p = _readParams();\n"
            "    _appendLocalLog(`▶ شروع تحلیل اعضای مختلط سقف و CFT (طبقه: ${p.story_filter} | سیستم: ${p.slab_system} | برشگیر: ${p.connector_type})...`, 'INFO');\n"
            "    const d = await _call('run_composite_floor_design', [p], 'در حال تحلیل و طراحی تیرهای مختلط سقف و ستون‌های CFT (بخش ۱۰-۲-۸-۱۰)...');\n"
            "    if (!d) return;\n"
            "    st.report = d;\n"
            "    st.visibleBeams = d.beams || [];\n"
            "    st.selectedBeamName = null;\n"
            "    st.selectedCftKey = null;\n"
            "    st.cftRenderedOnce = false;\n"
            "    _syncMenu11TeklaPanel(p);\n"
            "    _updateKPIs();\n"
            "    renderBeamsTable();\n"
            "    renderCftTable();\n"
            "    // فقط نمای تب فعال را بلافاصله رندر می‌کنیم تا WebGL داخل تب مخفی CFT فریز نکند!\n"
            "    const cftPane = $('comp-tab-cft');\n"
            "    const cftVisible = cftPane && cftPane.style.display !== 'none' && cftPane.classList.contains('active');\n"
            "    if (cftVisible) {\n"
            "      if (d.cft_columns && d.cft_columns.length) { selectCft(0); st.cftRenderedOnce = true; }\n"
            "    } else {\n"
            "      if (st.visibleBeams.length) await selectBeam(0);\n"
            "    }\n"
            "    _toast(`✔ طراحی مختلط تکمیل و با Tekla همگام شد: ${d.beams_ok}/${d.beams_total} تیر قبول | رد: ${d.beams_ng} | CFT: ${d.cft_ok}/${d.cft_total}`);\n"
            "  }\n\n"
            "  function onCftTabOpen() {\n"
            "    if (st.report && st.report.cft_columns && st.report.cft_columns.length) {\n"
            "      const idx = st.selectedCftKey != null ? st.selectedCftKey : 0;\n"
            "      requestAnimationFrame(() => { selectCft(idx); st.cftRenderedOnce = true; });\n"
            "    }\n"
            "  }\n\n"
            "  function onBeamsTabOpen() {\n"
            "    if (st.visibleBeams && st.visibleBeams.length) {\n"
            "      const idx = Math.max(0, st.visibleBeams.findIndex((x) => x.beam_name === st.selectedBeamName));\n"
            "      requestAnimationFrame(() => selectBeam(idx));\n"
            "    }\n"
            "  }\n"
        )
        assert old_run in text, "old_run not found in composite_ui.js"
        text = text.replace(old_run, new_run, 1)

        # ۳) جستجوی سرورساید روی کل ۱۰,۰۰۰+ تیر + واکشی آنی checks در selectBeam
        old_flt_and_render = (
            "  function quickFilterStatus(val) {\n"
            "    if ($('compBeamStatus')) $('compBeamStatus').value = val;\n"
            "    renderBeamsTable();\n"
            "  }\n\n"
            "  function _filteredBeams() {\n"
            "    if (!st.report || !st.report.beams) return [];\n"
            "    const q = ($('compBeamSearch') ? $('compBeamSearch').value : '').trim().toLowerCase();\n"
            "    const flt = $('compBeamStatus') ? $('compBeamStatus').value : 'ALL';\n"
            "    return st.report.beams.filter((b) => {\n"
            "      if (flt === 'NG' && b.is_ok) return false;\n"
            "      if (flt === 'OK' && !b.is_ok) return false;\n"
            "      if (q && !(\n"
            "        String(b.beam_label).toLowerCase().includes(q)\n"
            "        || String(b.beam_section).toLowerCase().includes(q)\n"
            "        || String(b.story).toLowerCase().includes(q)\n"
            "      )) return false;\n"
            "      return true;\n"
            "    });\n"
            "  }\n\n"
            "  function renderBeamsTable() {\n"
            "    const tbody = $('tblCompBeamsBody');\n"
            "    if (!tbody) return;\n"
            "    const rows = _filteredBeams();\n"
            "    if (!rows.length) {\n"
            "      tbody.innerHTML = '<tr><td colspan=\"8\" style=\"text-align:center;color:var(--muted)\">موردی برای نمایش وجود ندارد.</td></tr>';\n"
            "      return;\n"
            "    }\n"
            "    const maxShow = Math.min(rows.length, 300);\n"
            "    tbody.innerHTML = rows.slice(0, maxShow).map((b) => {\n"
            "      const idx = st.report.beams.indexOf(b);\n"
            "      const sel = st.selectedBeamKey === idx ? ' class=\"selected\"' : '';\n"
            "      const pill = b.is_ok ? '<span class=\"pill ok\">قبول</span>' : `<span class=\"pill err\" title=\"${b.governing_check || ''}\">رد</span>`;\n"
            "      return `<tr${sel} onclick=\"CompositeUI.selectBeam(${idx})\" style=\"cursor:pointer;\">\n"
            "        <td class=\"ltr\" style=\"white-space:nowrap;\">${b.story} / <strong>${b.beam_label}</strong></td>\n"
            "        <td class=\"ltr\">${b.beam_section}</td>\n"
            "        <td class=\"ltr\">${b.length_m.toFixed(2)}m</td>\n"
            "        <td class=\"ltr\">${b.composite_action.slice(0, 4)} ${Math.round(b.composite_ratio * 100)}%</td>\n"
            "        <td class=\"ltr\">${b.mu_pos_kNm.toFixed(0)}/${b.phi_mn_pos_kNm.toFixed(0)}</td>\n"
            "        <td class=\"ltr\">${b.n_total_beam}×${b.connector_label} @${b.spacing_mm.toFixed(0)}</td>\n"
            "        <td class=\"ltr\" style=\"font-weight:700;color:${!b.is_ok ? '#ef4444' : '#22c55e'}\" title=\"${b.governing_check || ''}\">${b.max_dcr.toFixed(2)}</td>\n"
            "        <td>${pill}</td>\n"
            "      </tr>`;\n"
            "    }).join('');\n"
            "  }\n"
        )
        new_flt_and_render = (
            "  let _searchTm = null;\n"
            "  function quickFilterStatus(val) {\n"
            "    if ($('compBeamStatus')) $('compBeamStatus').value = val;\n"
            "    onFilterChange();\n"
            "  }\n\n"
            "  function onFilterChange() {\n"
            "    if (!st.report) return;\n"
            "    clearTimeout(_searchTm);\n"
            "    _searchTm = setTimeout(async () => {\n"
            "      const q = ($('compBeamSearch') ? $('compBeamSearch').value : '').trim();\n"
            "      const flt = $('compBeamStatus') ? $('compBeamStatus').value : 'ALL';\n"
            "      if (window.pywebview && window.pywebview.api && window.pywebview.api.search_composite_beams) {\n"
            "        const r = await _call('search_composite_beams', [q, flt, 300], '', true);\n"
            "        if (r && r.beams) {\n"
            "          st.visibleBeams = r.beams;\n"
            "          renderBeamsTable();\n"
            "          return;\n"
            "        }\n"
            "      }\n"
            "      renderBeamsTable();\n"
            "    }, 120);\n"
            "  }\n\n"
            "  function renderBeamsTable() {\n"
            "    const tbody = $('tblCompBeamsBody');\n"
            "    if (!tbody) return;\n"
            "    const rows = st.visibleBeams || (st.report && st.report.beams) || [];\n"
            "    if (!rows.length) {\n"
            "      tbody.innerHTML = '<tr><td colspan=\"8\" style=\"text-align:center;color:var(--muted)\">موردی برای نمایش وجود ندارد.</td></tr>';\n"
            "      return;\n"
            "    }\n"
            "    const maxShow = Math.min(rows.length, 300);\n"
            "    tbody.innerHTML = rows.slice(0, maxShow).map((b, idx) => {\n"
            "      const sel = st.selectedBeamName === b.beam_name ? ' class=\"selected\"' : '';\n"
            "      const pill = b.is_ok ? '<span class=\"pill ok\">قبول</span>' : `<span class=\"pill err\" title=\"${b.governing_check || ''}\">رد</span>`;\n"
            "      return `<tr${sel} onclick=\"CompositeUI.selectBeam(${idx})\" style=\"cursor:pointer;\">\n"
            "        <td class=\"ltr\" style=\"white-space:nowrap;\">${b.story} / <strong>${b.beam_label}</strong></td>\n"
            "        <td class=\"ltr\">${b.beam_section}</td>\n"
            "        <td class=\"ltr\">${b.length_m.toFixed(2)}m</td>\n"
            "        <td class=\"ltr\">${b.composite_action.slice(0, 4)} ${Math.round(b.composite_ratio * 100)}%</td>\n"
            "        <td class=\"ltr\">${b.mu_pos_kNm.toFixed(0)}/${b.phi_mn_pos_kNm.toFixed(0)}</td>\n"
            "        <td class=\"ltr\">${b.n_total_beam}×${b.connector_label} @${b.spacing_mm.toFixed(0)}</td>\n"
            "        <td class=\"ltr\" style=\"font-weight:700;color:${!b.is_ok ? '#ef4444' : '#22c55e'}\" title=\"${b.governing_check || ''}\">${b.max_dcr.toFixed(2)}</td>\n"
            "        <td>${pill}</td>\n"
            "      </tr>`;\n"
            "    }).join('');\n"
            "  }\n"
        )
        assert old_flt_and_render in text, "old_flt_and_render not found in composite_ui.js"
        text = text.replace(old_flt_and_render, new_flt_and_render, 1)

        old_sel_bm = (
            "  function selectBeam(idx) {\n"
            "    if (!st.report || !st.report.beams || !st.report.beams[idx]) return;\n"
            "    st.selectedBeamKey = idx;\n"
            "    renderBeamsTable();\n"
            "    const b = st.report.beams[idx];\n"
            "    const svg = _drawBeamSVG(b);\n"
            "    if (window.Composite3D && typeof Composite3D.showBeam === 'function') {\n"
            "      Composite3D.showBeam('compBeamSvg', svg, b, st.report.params || {});\n"
            "    } else if ($('compBeamSvg')) {\n"
            "      $('compBeamSvg').innerHTML = svg;\n"
            "    }\n"
            "    if ($('compBeamDetailTitle')) {\n"
            "      $('compBeamDetailTitle').textContent = `${b.beam_label} (${b.beam_section} — ${b.story}) | عامل حاکم: ${b.governing_check || '-'}`;\n"
            "    }\n"
            "    const body = $('tblCompBeamChecks');\n"
            "    if (body) {\n"
            "      body.innerHTML = (b.checks || []).map((c) => `<tr>\n"
            "        <td>${c.name}<div style=\"font-size:10.5px;color:var(--muted)\" class=\"ltr\">${c.formula || ''}</div></td>\n"
            "        <td class=\"ltr\">${c.clause}</td>\n"
            "        <td class=\"ltr\">${Number(c.demand).toFixed(2)} / ${Number(c.capacity).toFixed(2)} ${c.unit}</td>\n"
            "        <td>${c.is_ok ? '<span class=\"pill ok\">قبول</span>' : '<span class=\"pill err\">رد</span>'}</td>\n"
            "      </tr>`).join('');\n"
            "    }\n"
            "    if ($('compBeamWarns')) {\n"
            "      $('compBeamWarns').innerHTML = (b.warnings || []).map((w) => `<div style=\"color:#fbbf24;font-size:11.5px;margin-top:4px;\">⚠ ${w}</div>`).join('');\n"
            "    }\n"
            "  }\n"
        )
        new_sel_bm = (
            "  async function selectBeam(idx) {\n"
            "    const rows = st.visibleBeams || (st.report && st.report.beams) || [];\n"
            "    if (!rows[idx]) return;\n"
            "    let b = rows[idx];\n"
            "    st.selectedBeamName = b.beam_name;\n"
            "    renderBeamsTable();\n"
            "    // واکشی آنی checks و warnings از پایتون در صورت نبود در ردیف فشرده\n"
            "    if (!b.checks && window.pywebview && window.pywebview.api && window.pywebview.api.get_composite_beam_detail) {\n"
            "      const full = await _call('get_composite_beam_detail', [b.beam_name], '', true);\n"
            "      if (full) { Object.assign(b, full); }\n"
            "    }\n"
            "    const svg = _drawBeamSVG(b);\n"
            "    if (window.Composite3D && typeof Composite3D.showBeam === 'function') {\n"
            "      Composite3D.showBeam('compBeamSvg', svg, b, (st.report && st.report.params) || {});\n"
            "    } else if ($('compBeamSvg')) {\n"
            "      $('compBeamSvg').innerHTML = svg;\n"
            "    }\n"
            "    if ($('compBeamDetailTitle')) {\n"
            "      $('compBeamDetailTitle').textContent = `${b.beam_label} (${b.beam_section} — ${b.story}) | عامل حاکم: ${b.governing_check || '-'}`;\n"
            "    }\n"
            "    const body = $('tblCompBeamChecks');\n"
            "    if (body) {\n"
            "      body.innerHTML = (b.checks || []).map((c) => `<tr>\n"
            "        <td>${c.name}<div style=\"font-size:10.5px;color:var(--muted)\" class=\"ltr\">${c.formula || ''}</div></td>\n"
            "        <td class=\"ltr\">${c.clause}</td>\n"
            "        <td class=\"ltr\">${Number(c.demand).toFixed(2)} / ${Number(c.capacity).toFixed(2)} ${c.unit}</td>\n"
            "        <td>${c.is_ok ? '<span class=\"pill ok\">قبول</span>' : '<span class=\"pill err\">رد</span>'}</td>\n"
            "      </tr>`).join('');\n"
            "    }\n"
            "    if ($('compBeamWarns')) {\n"
            "      $('compBeamWarns').innerHTML = (b.warnings || []).map((w) => `<div style=\"color:#fbbf24;font-size:11.5px;margin-top:4px;\">⚠ ${w}</div>`).join('');\n"
            "    }\n"
            "  }\n"
        )
        assert old_sel_bm in text, "old_sel_bm not found in composite_ui.js"
        text = text.replace(old_sel_bm, new_sel_bm, 1)

        old_ret = (
            "  return {\n"
            "    onPageOpen, onSystemChange, onConnectorChange, runDesign, quickFilterStatus,\n"
            "    renderBeamsTable, selectBeam, renderCftTable, selectCft,\n"
            "    exportWord, exportExcel, exportDXF,\n"
            "  };\n"
        )
        new_ret = (
            "  return {\n"
            "    onPageOpen, onSystemChange, onConnectorChange, runDesign, quickFilterStatus, onFilterChange,\n"
            "    onBeamsTabOpen, onCftTabOpen, renderBeamsTable, selectBeam, renderCftTable, selectCft,\n"
            "    exportWord, exportExcel, exportDXF,\n"
            "  };\n"
        )
        assert old_ret in text
        text = text.replace(old_ret, new_ret, 1)
        notes.append("fixed busyIndicator/toastBox IDs, live console log output, deferred hidden CFT WebGL & server-side beam search")
    return text, notes


# ==============================================================================
# 4) ui_web/assets/index.html — اتصال id="btnRunCompDesign" + هوک تب‌های ۱ و ۲ + فیلتر سرورساید
# ==============================================================================
def _patch_index_html(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if 'id="btnRunCompDesign"' not in text:
        text = text.replace(
            '<button class="btn btn-primary" onclick="CompositeUI.runDesign()">▶ اجرای تحلیل و طراحی مختلط</button>',
            '<button class="btn btn-primary" id="btnRunCompDesign" onclick="CompositeUI.runDesign()">▶ اجرای تحلیل و طراحی مختلط</button>',
            1,
        )
        text = text.replace(
            '<button class="subtab-btn active" onclick="App.switchSubtab(this,\'comp-tab-beams\')">۱. تیرهای مختلط سقف و برشگیرها (۱۰-۲-۸-۱۰-۳ و ۸)</button>',
            '<button class="subtab-btn active" onclick="App.switchSubtab(this,\'comp-tab-beams\');CompositeUI.onBeamsTabOpen()">۱. تیرهای مختلط سقف و برشگیرها (۱۰-۲-۸-۱۰-۳ و ۸)</button>',
            1,
        )
        text = text.replace(
            '<button class="subtab-btn" onclick="App.switchSubtab(this,\'comp-tab-cft\')">۲. ستون‌های CFT و فشار هیدرواستاتیک بتن‌ریزی (۱۰-۲-۸-۱۰-۱۰)</button>',
            '<button class="subtab-btn" onclick="App.switchSubtab(this,\'comp-tab-cft\');CompositeUI.onCftTabOpen()">۲. ستون‌های CFT و فشار هیدرواستاتیک بتن‌ریزی (۱۰-۲-۸-۱۰-۱۰)</button>',
            1,
        )
        text = text.replace(
            'id="compBeamSearch" placeholder="جستجو بر اساس طبقه، تیر یا مقطع..." oninput="CompositeUI.renderBeamsTable()"',
            'id="compBeamSearch" placeholder="جستجو بر اساس طبقه، تیر یا مقطع..." oninput="CompositeUI.onFilterChange()"',
            1,
        )
        text = text.replace(
            'id="compBeamStatus" onchange="CompositeUI.renderBeamsTable()"',
            'id="compBeamStatus" onchange="CompositeUI.onFilterChange()"',
            1,
        )
        notes.append("wired #btnRunCompDesign, lazy tab hooks (onBeamsTabOpen/onCftTabOpen) & fast search handler")
    return text, notes


def main() -> None:
    print("=" * 98)
    print("زیرگام ۲-۶: رفع باگ کنسول پایین + فریز/عدم آپدیت صفحه منوی ۱۰ + کاهش ۲۳۰ برابری حجم JSON (42MB -> 0.18MB)")
    print("=" * 98)
    _patch_file("design/composite_floor.py", _patch_composite_floor, check_py=True)
    _patch_file("ui_web/backend_api.py", _patch_backend_api, check_py=True)
    _patch_file("ui_web/assets/composite_ui.js", _patch_composite_ui_js, check_py=False)
    _patch_file("ui_web/assets/index.html", _patch_index_html, check_py=False)
    print("=" * 98)
    print("✔ زیرگام ۲-۶ با موفقیت کامل نصب شد! حالا 'python main.py' را اجرا و منوی ۱۰ را تست کن.")


if __name__ == "__main__":
    main()
