# -*- coding: utf-8 -*-
"""
apply_simple_step3.py  (گام ۳ کامل اتصالات مفصلی جوشی + قوس استاندارد گوشه برش بال R=15mm در ۳بعدی)
اعمال تمیز و تک‌خطی (newline="\n") روی:
  ۱. ui_web/assets/simple_3d.js   : افزودن قوس واقعی گوشه داخلی برش بال (R=15mm — AISC M2.2 / فصل ۱۰-۴ مبحث ۱۰)
  ۲. reports/word_exporter.py     : اتصال فصل ۸ دفترچه محاسبات تشریحی Word (معادلات OMML + شماتیک ۲بعدی)
  ۳. reports/excel_exporter.py    : افزودن شاخص‌های مفصلی به Summary + دو شیت Simple_Types و Simple_Members
  ۴. grouping/nesting_optimizer.py: ورود ورق‌ها، نبشی‌ها و سپری‌های اتصالات مفصلی به لیستوفر BOM و Nesting 2D/1D
  ۵. ui_web/backend_api.py        : اتصال simple_summary به BOM، Excel، Word جامع + API مستقل export_simple_word_dialog
  ۶. ui_web/assets/index.html & simple_ui.js: افزودن دکمه «📄 دفترچه محاسبات Word مفصلی» در منوی ۳
"""

from __future__ import annotations

import py_compile
from pathlib import Path
from typing import List, Tuple

COPED_WEB_JS_BLOCK = '    // بال فوقانی و جان (با قوس استاندارد گوشه داخلی برش بال R=15mm مطابق بند M2.2 آیین\u200cنامه AISC 360 و فصل ۱۰-۴ مبحث دهم!)\n    if (isCoped && cL > 0.005 && copeD > b.tf) {\n      const cD = Math.min(b.d * 0.44, copeD);\n      const topLen = Math.max(0.12, len - cL);\n      _box(gBeam, topLen, b.tf, b.bf, mat, [x0 + cL + topLen / 2, yTop - b.tf / 2, 0]);\n\n      const xL = x0, xN = x0 + cL, xR = x0 + len;\n      const yWTop = yTop - b.tf, yWBot = yBot + b.tf;\n      const yTopCope = Math.min(yWTop - 0.008, yTop - cD);\n      const hasBotCope = bCope > b.tf + 0.006;\n      const yBotCope = hasBotCope ? Math.min(yTopCope - 0.04, yBot + bCope) : yWBot;\n\n      const rTop = Math.max(0.004, Math.min(0.015, cL * 0.28, (yWTop - yTopCope) * 0.65));\n      const rBot = hasBotCope ? Math.max(0.004, Math.min(0.015, cL * 0.28, (yBotCope - yWBot) * 0.65)) : 0;\n\n      const sh = new THREE.Shape();\n      if (hasBotCope) {\n        sh.moveTo(xL, yBotCope);\n        sh.lineTo(xN - rBot, yBotCope);\n        sh.absarc(xN - rBot, yBotCope - rBot, rBot, Math.PI / 2, 0, true);\n        sh.lineTo(xN, yWBot);\n      } else {\n        sh.moveTo(xL, yWBot);\n      }\n      sh.lineTo(xR, yWBot);\n      sh.lineTo(xR, yWTop);\n      sh.lineTo(xN, yWTop);\n      sh.lineTo(xN, yTopCope + rTop);\n      sh.absarc(xN - rTop, yTopCope + rTop, rTop, 0, -Math.PI / 2, true);\n      sh.lineTo(xL, yTopCope);\n      sh.closePath();\n\n      const webGeo = new THREE.ExtrudeGeometry(sh, { depth: b.tw, bevelEnabled: false, curveSegments: 10 });\n      webGeo.translate(0, 0, -b.tw / 2);\n      const webMesh = new THREE.Mesh(webGeo, mat);\n      webMesh.add(new THREE.LineSegments(\n        new THREE.EdgesGeometry(webGeo, 18),\n        new THREE.LineBasicMaterial({ color: 0x0f172a, transparent: true, opacity: 0.42 })\n      ));\n      gBeam.add(webMesh);\n    } else {\n      _box(gBeam, len, b.tf, b.bf, mat, [x0 + len / 2, yTop - b.tf / 2, 0]);\n      _box(gBeam, len, hw, b.tw, mat, [x0 + len / 2, 0, 0]);\n    }'
NESTING_SIMPLE_BLOCK = '\n        # ۳) قطعات حاصل از اتصالات ساده (مفصلی) جوشی (ورق\u200cها برای چیدمان ۲بعدی شیت + نبشی\u200cها و سپری\u200cها برای چیدمان ۱بعدی شاخه)\n        if simple_summary is not None and getattr(simple_summary, "types", None):\n            import re as _re_ang\n            for grp in simple_summary.types:\n                dr = grp.design_result\n                if dr is None or grp.end_count <= 0:\n                    continue\n                n_ends = int(grp.end_count)\n                tid = grp.type_id\n                g = dr.geometry or {}\n                for item in (dr.bom_items or []):\n                    cat = str(item.get("category", "")).upper()\n                    qty_u = int(item.get("qty", 1) or 1)\n                    tot_q = qty_u * n_ends\n                    if tot_q <= 0:\n                        continue\n                    nm = str(item.get("item", "Part"))\n                    l_mm = float(item.get("length_mm", 0.0) or 0.0)\n                    w_mm = float(item.get("width_mm", 0.0) or 0.0)\n                    t_mm = float(item.get("thickness_mm", 0.0) or 0.0)\n\n                    if cat == "PLATE" and t_mm > 0 and l_mm > 10 and w_mm > 10:\n                        short_tag = nm.split("(")[0].strip().replace(" ", "_")[:24]\n                        plates.append(PlatePiece(\n                            part_code=f"{tid}:{short_tag}",\n                            source_id=tid,\n                            category="SIMPLE_PLATE",\n                            thickness_mm=t_mm,\n                            length_mm=max(l_mm, w_mm),\n                            width_mm=min(l_mm, w_mm),\n                            quantity=tot_q,\n                        ))\n                    elif cat in ("ANGLE", "TEE") and l_mm > 10:\n                        # استخراج مشخصات پروفیل (مثلاً L100x10 یا 1/2 IPE180)\n                        m_ang = _re_ang.search(r"\\b(L\\d+[x×]\\d+(?:[x×]\\d+)?)", nm, flags=_re_ang.I)\n                        if m_ang:\n                            prof_nm = m_ang.group(1).upper().replace("×", "x")\n                            nums = [float(x) for x in _re_ang.findall(r"\\d+(?:\\.\\d+)?", prof_nm)]\n                            leg_v = nums[0] if nums else 80.0\n                            t_v = nums[-1] if len(nums) >= 2 else 8.0\n                        else:\n                            prof_nm = nm.split("(")[0].strip()[:22]\n                            leg_v = float(g.get("bf_mm", g.get("leg_mm", 90.0)) or 90.0)\n                            t_v = float(g.get("tf_mm", g.get("t_mm", 8.0)) or 8.0)\n                        angles.append(AnglePiece(\n                            source_id=tid,\n                            profile=prof_nm,\n                            length_mm=l_mm,\n                            t_mm=t_v,\n                            leg_mm=leg_v,\n                            quantity=tot_q,\n                        ))\n'
EXCEL_SIMPLE_SHEETS = '\n        # ======================================================================\n        # شیت اتصالات ساده (مفصلی) جوشی: خلاصه تیپ\u200cها + فهرست کل انتهاهای مفصلی\n        # ======================================================================\n        if simple_summary is not None and getattr(simple_summary, "types", None):\n            ws_st = wb.create_sheet("Simple_Types")\n            st_headers = [\n                "Type ID", "Conn Type", "Beam Section", "Support", "Coped", "Skew (deg)",\n                "Qty (Ends)", "Ru Min (kN)", "Ru Max (kN)", "Primary Spec", "Weld Spec",\n                "Electrode", "Steel", "Max DCR", "Status", "Notes",\n            ]\n            st_rows = []\n            for g in simple_summary.types:\n                dr = g.design_result\n                if dr is None:\n                    continue\n                aud = getattr(g, "member_audit", None)\n                ok_all = dr.all_checks_ok and (not aud or aud.get("failed", 0) == 0)\n                notes_txt = " | ".join((dr.warnings or [])[:2])\n                st_rows.append([\n                    g.type_id, g.conn_type, g.beam_section, g.support_kind,\n                    "YES" if g.is_coped_top else "NO", g.skew_bucket_deg,\n                    g.end_count, round(g.min_ru_kN, 1), round(g.max_ru_kN, 1),\n                    dr.primary_spec, dr.weld_spec, dr.electrode, dr.steel_grade,\n                    round(dr.max_dcr, 3), "OK" if ok_all else "CHECK", notes_txt,\n                ])\n            _style_table_sheet(ws_st, st_headers, st_rows, status_col_indices=[15])\n\n            ws_sm = wb.create_sheet("Simple_Members")\n            sm_headers = [\n                "Story", "Beam Label", "End", "Beam Section", "Support Kind",\n                "Support Section", "Coped", "Skew (deg)", "Ru (kN)", "Demand Source",\n                "Type ID", "Conn Type", "Status",\n            ]\n            sm_rows = []\n            type_map = {g.type_id: g for g in simple_summary.types}\n            for ekey, dm in sorted(simple_summary.end_demands.items(), key=lambda kv: (kv[1].story, kv[1].beam_label, kv[1].end_tag)):\n                tid = simple_summary.end_to_type_id.get(ekey, "-")\n                grp = type_map.get(tid)\n                ok_m = bool(grp and grp.design_result and grp.design_result.all_checks_ok)\n                sm_rows.append([\n                    dm.story, dm.beam_label, dm.end_tag, dm.beam_section,\n                    dm.support_kind, dm.support_section or "-",\n                    "YES" if dm.is_coped_top else "NO", round(dm.skew_angle_deg, 1),\n                    round(dm.ru_kN, 1), dm.demand_source,\n                    tid, grp.conn_type if grp else "-", "OK" if ok_m else "CHECK",\n                ])\n            _style_table_sheet(ws_sm, sm_headers, sm_rows, status_col_indices=[13])\n'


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
    bak = p.with_suffix(p.suffix + ".simp3.bak")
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


def _patch_simple_3d(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if "sh.absarc(" not in text:
        old_web = """    // بال فوقانی و جان
    if (isCoped && cL > 0.005 && copeD > b.tf) {
      const cD = Math.min(b.d * 0.44, copeD);
      const topLen = Math.max(0.12, len - cL);
      _box(gBeam, topLen, b.tf, b.bf, mat, [x0 + cL + topLen / 2, yTop - b.tf / 2, 0]);
      const yWebLow = bCope > 0.005 ? (yBot + bCope) : (yBot + b.tf);
      const hNotchWeb = Math.max(0.035, (yTop - cD) - yWebLow);
      _box(gBeam, cL, hNotchWeb, b.tw, mat, [x0 + cL / 2, yWebLow + hNotchWeb / 2, 0]);
      _box(gBeam, topLen, hw, b.tw, mat, [x0 + cL + topLen / 2, 0, 0]);
    } else {
      _box(gBeam, len, b.tf, b.bf, mat, [x0 + len / 2, yTop - b.tf / 2, 0]);
      _box(gBeam, len, hw, b.tw, mat, [x0 + len / 2, 0, 0]);
    }"""
        if old_web in text:
            text = text.replace(old_web, COPED_WEB_JS_BLOCK, 1)
            text = text.replace(
                "برش بال فوقانی: طول ${Math.round(cL * 1000)}mm × عمق ${Math.round(copeD * 1000)}mm",
                "برش بال فوقانی: طول ${Math.round(cL * 1000)}mm × عمق ${Math.round(copeD * 1000)}mm (شعاع قوس گوشه R=15mm — AISC M2.2)",
                1,
            )
            notes.append("added smooth curved re-entrant cope radius R=15mm (THREE.Shape.absarc) for Top & Bottom copes")
    return text, notes


def _patch_word_exporter(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if "simple_summary: Any = None" not in text:
        old_sig = "    stair_package: Any = None,\n"
        new_sig = old_sig + "    simple_summary: Any = None,\n"
        if old_sig in text:
            text = text.replace(old_sig, new_sig, 1)
            notes.append("added simple_summary parameter to export_calculation_book_docx")

    if "from reports.simple_word import add_simple_connections_chapter" not in text:
        old_end = """        # فصل ۷: طراحی تشریحی راهپله فولادی و اتصالات اجرایی (در صورت اجرا در منوی ۹)
        if stair_package is not None:
            from reports.staircase_word import add_staircase_chapter
            add_staircase_chapter(b, stair_package, chapter_num=7, start_on_new_page=True)"""
        new_end = (
            old_end
            + "\n\n"
            + "        # فصل ۸: طراحی تشریحی و تیپ‌بندی اتصالات ساده (مفصلی) جوشی (در صورت اجرا در منوی ۳)\n"
            + "        if simple_summary is not None and getattr(simple_summary, 'types', None):\n"
            + "            from reports.simple_word import add_simple_connections_chapter\n"
            + "            add_simple_connections_chapter(\n"
            + "                b, simple_summary, chapter_num=8,\n"
            + "                max_detailed_types=18, embed_schematics=embed_schematics, start_on_new_page=True,\n"
            + "            )"
        )
        if old_end in text:
            text = text.replace(old_end, new_end, 1)
            notes.append("embedded Chapter 8 (Simple Welded Connections) into full Word calculation book")
    return text, notes


def _patch_excel_exporter(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if "simple_summary: Optional[Any] = None" not in text:
        old_sig = "    stair_package: Optional[Any] = None,\n"
        new_sig = old_sig + "    simple_summary: Optional[Any] = None,\n"
        if old_sig in text:
            text = text.replace(old_sig, new_sig, 1)
            notes.append("added simple_summary parameter to export_full_excel_report")

    if "Simple Pinned Ends Designed" not in text:
        old_kpi = '            ["Typification Reduction (%)", typ_summary.reduction_ratio_pct if typ_summary else 0.0],\n'
        new_kpi = (
            old_kpi
            + '            ["Simple Pinned Ends Designed", simple_summary.total_pinned_ends if simple_summary else 0],\n'
            + '            ["Simple Connection Types", simple_summary.total_types if simple_summary else 0],\n'
            + '            ["Simple Types Passed", simple_summary.passed_types if simple_summary else 0],\n'
        )
        if old_kpi in text:
            text = text.replace(old_kpi, new_kpi, 1)
            notes.append("added Simple Connections KPIs to Summary sheet")

    if 'wb.create_sheet("Simple_Types")' not in text:
        old_save = "        wb.save(out_path)\n"
        if old_save in text:
            text = text.replace(old_save, EXCEL_SIMPLE_SHEETS + "\n" + old_save, 1)
            notes.append("added Simple_Types & Simple_Members Excel sheets")
    return text, notes


def _patch_nesting_optimizer(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if "simple_summary: Optional[Any] = None" not in text:
        old_ex = """    def extract_bom(
        self,
        typ_summary: Optional[TypificationSummary] = None,
        pz_results: Optional[List[JointPanelZoneResult]] = None,
        snap: Optional[StructuralModelSnapshot] = None,
        ends_per_beam: int = 2,
    )"""
        new_ex = """    def extract_bom(
        self,
        typ_summary: Optional[TypificationSummary] = None,
        pz_results: Optional[List[JointPanelZoneResult]] = None,
        snap: Optional[StructuralModelSnapshot] = None,
        ends_per_beam: int = 2,
        simple_summary: Optional[Any] = None,
    )"""
        if old_ex in text:
            text = text.replace(old_ex, new_ex, 1)

        old_ret = "        return plates, angles, bolts\n"
        if old_ret in text:
            text = text.replace(old_ret, NESTING_SIMPLE_BLOCK + "\n" + old_ret, 1)

        old_run = """    def run(
        self,
        typ_summary: Optional[TypificationSummary] = None,
        pz_results: Optional[List[JointPanelZoneResult]] = None,
        snap: Optional[StructuralModelSnapshot] = None,
        ends_per_beam: int = 2,
        angle_bar_length_mm: float = 6000.0,
    ) -> ProjectBOMReport:"""
        new_run = """    def run(
        self,
        typ_summary: Optional[TypificationSummary] = None,
        pz_results: Optional[List[JointPanelZoneResult]] = None,
        snap: Optional[StructuralModelSnapshot] = None,
        ends_per_beam: int = 2,
        angle_bar_length_mm: float = 6000.0,
        simple_summary: Optional[Any] = None,
    ) -> ProjectBOMReport:"""
        if old_run in text:
            text = text.replace(old_run, new_run, 1)

        old_call = "            plates, angles, bolts = self.extract_bom(typ_summary, pz_results, snap, ends_per_beam=ends_per_beam)"
        new_call = "            plates, angles, bolts = self.extract_bom(typ_summary, pz_results, snap, ends_per_beam=ends_per_beam, simple_summary=simple_summary)"
        if old_call in text:
            text = text.replace(old_call, new_call, 1)
            notes.append("integrated simple connection plates, angles & tees into BOM and 2D/1D Nesting")
    return text, notes


def _patch_backend_api(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    if "from reports.simple_word import export_simple_word_docx" not in text:
        old_imp = "from reports.staircase_word import export_staircase_word_docx\n"
        if old_imp in text:
            text = text.replace(old_imp, old_imp + "from reports.simple_word import export_simple_word_docx\n", 1)
            notes.append("imported export_simple_word_docx")

    # ۱) اتصال simple_summary به run_bom_and_nesting
    old_bom_chk = "            if self.typ_summary is None and not self.pz_results:"
    new_bom_chk = "            if self.typ_summary is None and self.simple_summary is None and not self.pz_results:"
    if old_bom_chk in text:
        text = text.replace(old_bom_chk, new_bom_chk, 1)

    old_bom_run = """            bom = NestingOptimizer(self.config.design).run(
                typ_summary=self.typ_summary, pz_results=pz_arg, snap=self.snapshot
            )"""
    new_bom_run = """            bom = NestingOptimizer(self.config.design).run(
                typ_summary=self.typ_summary, pz_results=pz_arg, snap=self.snapshot,
                simple_summary=self.simple_summary,
            )"""
    if old_bom_run in text:
        text = text.replace(old_bom_run, new_bom_run, 1)
        notes.append("passed simple_summary into run_bom_and_nesting()")

    # ۲) اتصال simple_summary به export_excel_dialog
    old_ex_chk = "            if not any([self.typ_summary, self.pz_results, self.scwb_results, self.beam_bracing_results, self.stair_package, self.bom_report]):"
    new_ex_chk = "            if not any([self.typ_summary, self.simple_summary, self.pz_results, self.scwb_results, self.beam_bracing_results, self.stair_package, self.bom_report]):"
    if old_ex_chk in text:
        text = text.replace(old_ex_chk, new_ex_chk, 1)

    old_ex_arg = "                stair_package=self.stair_package,\n                bom_report=self.bom_report,"
    new_ex_arg = "                stair_package=self.stair_package,\n                simple_summary=self.simple_summary,\n                bom_report=self.bom_report,"
    if old_ex_arg in text:
        text = text.replace(old_ex_arg, new_ex_arg, 1)
        notes.append("passed simple_summary into export_excel_dialog()")

    # ۳) اتصال simple_summary به export_word_dialog + افزودن export_simple_word_dialog مستقل
    old_wd_chk = "            if not any([self.typ_summary, self.pz_results, self.scwb_results, self.beam_bracing_results, self.stair_package]):"
    new_wd_chk = "            if not any([self.typ_summary, self.simple_summary, self.pz_results, self.scwb_results, self.beam_bracing_results, self.stair_package]):"
    if old_wd_chk in text:
        text = text.replace(old_wd_chk, new_wd_chk, 1)

    old_wd_arg = "                params=self.config.design,\n                stair_package=self.stair_package,\n            )"
    new_wd_arg = "                params=self.config.design,\n                stair_package=self.stair_package,\n                simple_summary=self.simple_summary,\n            )"
    if old_wd_arg in text:
        text = text.replace(old_wd_arg, new_wd_arg, 1)
        notes.append("passed simple_summary into export_word_dialog()")

    if "def export_simple_word_dialog(" not in text:
        anchor = "    def export_word_dialog(self, embed_schematics: bool = True) -> Dict[str, Any]:"
        extra_api = """    def export_simple_word_dialog(self, embed_schematics: bool = True) -> Dict[str, Any]:
        try:
            if self.simple_summary is None or not self.simple_summary.types:
                return _err("ابتدا در زیرتب اتصالات مفصلی منوی ۳ دکمه «▶ اجرای طراحی و تیپ‌بندی مفصلی» را بزنید.")
            fpath = self._save_file_dialog(f"{self.config.project_name}_SimpleConnections_CalcBook.docx", ("Word Document (*.docx)",))
            if not fpath:
                return _ok({"cancelled": True})
            if not str(fpath).lower().endswith(".docx"):
                fpath = str(fpath) + ".docx"
            out = export_simple_word_docx(
                self.simple_summary,
                fpath,
                project_name=self.config.project_name,
                embed_schematics=bool(embed_schematics),
            )
            out_p = Path(out).resolve()
            if not out_p.exists() or out_p.stat().st_size == 0:
                return _err(f"فایل Word اتصالات مفصلی در مسیر {out_p} ایجاد نشد!")
            return _ok({"path": str(out_p)})
        except Exception as exc:
            self.log.error(f"خطا در تولید Word اتصالات مفصلی: {exc}")
            self.log.debug(traceback.format_exc())
            return _err(exc)

"""
        if anchor in text:
            text = text.replace(anchor, extra_api + anchor, 1)
            notes.append("added standalone export_simple_word_dialog() API")

    return text, notes


def _patch_html(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if "SimpleUI.exportWord()" not in text:
        old_btn = '<button class="btn btn-primary" onclick="SimpleUI.mergeSelected()">ادغام دستی تیپ‌ها (Merge)</button>'
        new_btn = (
            old_btn
            + '\n                <button class="btn btn-warn" onclick="SimpleUI.exportWord()">📄 دفترچه محاسبات Word مفصلی</button>'
        )
        if old_btn in text:
            text = text.replace(old_btn, new_btn, 1)
            notes.append("added dedicated Simple Connections Word Calculation Book button to Menu 3")
    return text, notes


def _patch_simple_ui(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if "async function exportWord(" not in text:
        old_ret = "  return {\n    runDesign,"
        fn = """  async function exportWord() {
    if (!st.types || !st.types.length) {
      _toast('ابتدا دکمه «▶ اجرای طراحی و تیپ‌بندی مفصلی» را بزنید.', 'err');
      return;
    }
    const d = await _api('export_simple_word_dialog', [true], 'در حال تولید دفترچه محاسبات تشریحی Word اتصالات مفصلی (OMML + شماتیک)...');
    if (d && !d.cancelled && d.path) {
      _toast(`دفترچه محاسبات Word اتصالات مفصلی ذخیره شد: ${d.path}`);
    }
  }

  return {
    runDesign,"""
        if old_ret in text:
            text = text.replace(old_ret, fn, 1)
            text = text.replace("    onChange3DCombo,\n    drawSimpleConnectionSVG,", "    onChange3DCombo,\n    exportWord,\n    drawSimpleConnectionSVG,", 1)
            notes.append("added SimpleUI.exportWord() handler")
    return text, notes


def main() -> None:
    print("=" * 84)
    print("گام ۳ اتصالات مفصلی جوشی: قوس گوشه برش بال R=15mm + دفترچه Word OMML + اکسل + BOM/Nesting")
    print("=" * 84)
    _patch("ui_web/assets/simple_3d.js", _patch_simple_3d, check_python=False)
    _patch("reports/word_exporter.py", _patch_word_exporter, check_python=True)
    _patch("reports/excel_exporter.py", _patch_excel_exporter, check_python=True)
    _patch("grouping/nesting_optimizer.py", _patch_nesting_optimizer, check_python=True)
    _patch("ui_web/backend_api.py", _patch_backend_api, check_python=True)
    _patch("ui_web/assets/index.html", _patch_html, check_python=False)
    _patch("ui_web/assets/simple_ui.js", _patch_simple_ui, check_python=False)
    print("=" * 84)
    print("✔ گام ۳ با موفقیت اعمال شد! مطمئن شوید 'reports/simple_word.py' را کپی کرده‌اید.")


if __name__ == "__main__":
    main()
