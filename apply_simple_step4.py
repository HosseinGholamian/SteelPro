# -*- coding: utf-8 -*-
"""
apply_simple_step4.py  (گام ۴ اتصالات مفصلی جوشی — نقشه‌های اجرایی AutoCAD DXF S-05S و آپدیت پلان‌های تیرریزی S-04)
اعمال تمیز و تک‌خطی (newline="\n") روی:
  ۱. reports/dxf/sheet_framing.py : درج کد تیپ اتصالات مفصلی (دو سر I/J) و دایره مفصل روی پلان‌های تیرریزی S-04
  ۲. reports/dxf/exporter.py      : افزودن شیت‌های S-05S (اتصالات مفصلی جوشی) به پکیج DXF + ارسال simple_summary به S-04
  ۳. ui_web/backend_api.py        : اتصال simple_summary به export_dxf_package_dialog + API مستقل export_simple_dxf_dialog
  ۴. ui_web/assets/index.html     : افزودن دکمه «📐 نقشه اتوکد DXF مفصلی» در منوی ۳ و چک‌باکس S-05S در منوی ۸
  ۵. ui_web/assets/simple_ui.js   : افزودن SimpleUI.exportDXF()
  ۶. ui_web/assets/app.js         : ارسال include_simple_connections در App.exportDXFPackage()
"""

from __future__ import annotations

import py_compile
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
    bak = p.with_suffix(p.suffix + ".simp4.bak")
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


def _patch_sheet_framing(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    if "simple_type_i: str = \"\"" not in text:
        old_sig = """    type_id: str = "",
    col_half_by_xy: Optional[Dict[Tuple[int, int], float]] = None,
) -> None:"""
        new_sig = """    type_id: str = "",
    col_half_by_xy: Optional[Dict[Tuple[int, int], float]] = None,
    simple_type_i: str = "",
    simple_type_j: str = "",
) -> None:"""
        if old_sig in text:
            text = text.replace(old_sig, new_sig, 1)

        # رسم دایره توخالی مفصل برای تیرهای فرعی متصل به تیر اصلی (جایی که ستون و BLK_PIN_CONN نیست)
        old_blk_j = """    if col_half_by_xy and kj in col_half_by_xy:
        blk = "BLK_RIGID_CONN" if is_fixed_j else "BLK_PIN_CONN"
        msp.add_blockref(blk, (sx2, sy2), dxfattribs={"xscale": sym_l, "yscale": sym_w, "rotation": ang_deg + 180.0})"""
        new_blk_j = old_blk_j + """
    pin_r = max(5.5, 0.085 * scale_ratio)
    pin_off = min((L - trim_i - trim_j) * 0.14, max(16.0, 0.24 * scale_ratio))
    if (not is_fixed_i) and (not (col_half_by_xy and ki in col_half_by_xy)) and (L - trim_i - trim_j) > pin_off * 2.5:
        msp.add_circle((sx1 + ux * pin_off, sy1 + uy * pin_off), radius=pin_r, dxfattribs={"layer": "S-WELD-DIM"})
    if (not is_fixed_j) and (not (col_half_by_xy and kj in col_half_by_xy)) and (L - trim_i - trim_j) > pin_off * 2.5:
        msp.add_circle((sx2 - ux * pin_off, sy2 - uy * pin_off), radius=pin_r, dxfattribs={"layer": "S-WELD-DIM"})"""
        if old_blk_j in text:
            text = text.replace(old_blk_j, new_blk_j, 1)

        # درج کد تیپ مفصلی (تک‌تیپ، دو‌سر یا ترکیبی صلب+مفصلی) کنار نام مقطع تیر روی پلان
        old_lbl = '        lbl = f"{bm.section_name} [{type_id}]" if (type_id and is_main) else bm.section_name'
        new_lbl = """        if simple_type_i and simple_type_j and simple_type_i == simple_type_j:
            s_tag = simple_type_i
        elif simple_type_i and simple_type_j:
            s_tag = f"{simple_type_i}/{simple_type_j}"
        else:
            s_tag = simple_type_i or simple_type_j
        if type_id and is_main and s_tag:
            lbl = f"{bm.section_name} [{type_id} | {s_tag}]"
        elif type_id and is_main:
            lbl = f"{bm.section_name} [{type_id}]"
        elif s_tag:
            lbl = f"{bm.section_name} [{s_tag}]"
        else:
            lbl = bm.section_name"""
        if old_lbl in text:
            text = text.replace(old_lbl, new_lbl, 1)
            notes.append("annotated pinned beams with simple Type IDs & hollow pin circles on S-04 plans")

    if "simple_summary: Optional[Any] = None" not in text:
        old_bfp = "    typ_summary: Optional[TypificationSummary] = None,\n"
        new_bfp = old_bfp + "    simple_summary: Optional[Any] = None,\n"
        if old_bfp in text:
            text = text.replace(old_bfp, new_bfp, 1)

        old_map = "    beam_type_map = typ_summary.beam_to_type_id if typ_summary else {}\n"
        new_map = (
            old_map
            + "    simple_end_map = simple_summary.beam_to_end_types if (simple_summary and hasattr(simple_summary, 'beam_to_end_types')) else {}\n"
        )
        if old_map in text:
            text = text.replace(old_map, new_map, 1)

        old_call = "            _draw_double_line_beam_on_plan(msp, bm, off_x, off_y, scale_ratio, type_id=tid, col_half_by_xy=col_half_by_xy)"
        new_call = (
            "            se = simple_end_map.get(bm.name, {})\n"
            "            _draw_double_line_beam_on_plan(\n"
            "                msp, bm, off_x, off_y, scale_ratio, type_id=tid, col_half_by_xy=col_half_by_xy,\n"
            '                simple_type_i=se.get("I", ""), simple_type_j=se.get("J", ""),\n'
            "            )"
        )
        if old_call in text:
            text = text.replace(old_call, new_call, 1)

        old_sub = 'scale_text=f"Sc. 1:{int(scale_ratio)} | Beams: {len(beams_list)} (Fixed: {n_fixed})",'
        new_sub = 'scale_text=f"Sc. 1:{int(scale_ratio)} | Beams: {len(beams_list)} (Fixed: {n_fixed} | Pinned: {len(beams_list) - n_fixed})",'
        if old_sub in text:
            text = text.replace(old_sub, new_sub, 1)
            notes.append("wired simple_summary into build_framing_plan_sheets()")

    return text, notes


def _patch_dxf_exporter(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    if "build_simple_connection_detail_sheets" not in text:
        old_imp = "from reports.dxf.sheet_connections import ("
        new_imp = "from reports.dxf.sheet_simple_connections import build_simple_connection_detail_sheets\n" + old_imp
        if old_imp in text:
            text = text.replace(old_imp, new_imp, 1)

    if "include_simple_connections:" not in text:
        old_opt = "    include_connections: bool = True\n"
        new_opt = old_opt + "    include_simple_connections: bool = True\n"
        if old_opt in text:
            text = text.replace(old_opt, new_opt, 1)

    if "simple_summary: Optional[Any] = None" not in text:
        old_sig = "    typ_summary: Optional[TypificationSummary] = None,\n"
        new_sig = old_sig + "    simple_summary: Optional[Any] = None,\n"
        if old_sig in text:
            text = text.replace(old_sig, new_sig, 1)

        old_fp = "                doc_pl, snap, typ_summary=typ_summary, project_name=project_name, consultant_name=opts.consultant_name,"
        new_fp = "                doc_pl, snap, typ_summary=typ_summary, simple_summary=simple_summary, project_name=project_name, consultant_name=opts.consultant_name,"
        if old_fp in text:
            text = text.replace(old_fp, new_fp, 1)

        old_cn_if = "        if (opts.include_connections and typ_summary and typ_summary.types) or (opts.include_panel_zone and pz_results) or opts.include_beam_bracing:"
        new_cn_if = "        has_simp = bool(opts.include_simple_connections and simple_summary and getattr(simple_summary, 'types', None))\n        if (opts.include_connections and typ_summary and typ_summary.types) or has_simp or (opts.include_panel_zone and pz_results) or opts.include_beam_bracing:"
        if old_cn_if in text:
            text = text.replace(old_cn_if, new_cn_if, 1)

        old_nc = '            n_conn = build_connection_detail_sheets(mgr_cn, typ_summary, snap=snap, sheet_code_prefix="S-05") if (opts.include_connections and typ_summary and typ_summary.types) else 0'
        new_nc = (
            old_nc
            + '\n            n_simp = build_simple_connection_detail_sheets(mgr_cn, simple_summary, sheet_code_prefix="S-05S") if has_simp else 0'
        )
        if old_nc in text:
            text = text.replace(old_nc, new_nc, 1)

        text = text.replace("if (n_conn + n_pz + n_fb) > 0:", "if (n_conn + n_simp + n_pz + n_fb) > 0:", 1)
        text = text.replace('"sheets": n_conn + n_pz + n_fb,', '"sheets": n_conn + n_simp + n_pz + n_fb,', 1)
        text = text.replace("res.total_sheets += (n_conn + n_pz + n_fb)", "res.total_sheets += (n_conn + n_simp + n_pz + n_fb)", 1)
        text = text.replace("({n_conn + n_pz + n_fb} شیت)", "({n_conn + n_simp + n_pz + n_fb} شیت)", 1)
        text = text.replace(
            '"desc": "دیتیل اتصالات + چشمه اتصال + مهار جانبی تیرها Fly-Brace (mm)"',
            '"desc": "دیتیل اتصالات (صلب S-05 + مفصلی S-05S) + چشمه اتصال + مهار جانبی (mm)"',
            1,
        )
        notes.append("integrated S-05S simple connection sheets & S-04 simple plan tags into export_dxf_package()")

    return text, notes


def _patch_backend_api(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    if "export_simple_connections_dxf" not in text:
        old_imp = "from reports.dxf.sheet_staircase import export_staircase_dxf\n"
        if old_imp in text:
            text = text.replace(
                old_imp,
                old_imp + "from reports.dxf.sheet_simple_connections import export_simple_connections_dxf\n",
                1,
            )
            notes.append("imported export_simple_connections_dxf")

    if "include_simple_connections=" not in text:
        old_opt = '                include_connections=bool(od.get("include_connections", True)),\n'
        new_opt = old_opt + '                include_simple_connections=bool(od.get("include_simple_connections", True)),\n'
        if old_opt in text:
            text = text.replace(old_opt, new_opt, 1)

        old_arg = "                snap=self.snapshot,\n                typ_summary=self.typ_summary,\n                pz_results=self.pz_results or None,\n                bom_report=self.bom_report,"
        new_arg = "                snap=self.snapshot,\n                typ_summary=self.typ_summary,\n                simple_summary=self.simple_summary,\n                pz_results=self.pz_results or None,\n                bom_report=self.bom_report,"
        if old_arg in text:
            text = text.replace(old_arg, new_arg, 1)
            notes.append("passed simple_summary & include_simple_connections into export_dxf_package_dialog()")

    if "def export_simple_dxf_dialog(" not in text:
        anchor = "    def export_dxf_package_dialog("
        extra = """    def export_simple_dxf_dialog(self) -> Dict[str, Any]:
        try:
            if self.simple_summary is None or not self.simple_summary.types:
                return _err("ابتدا در زیرتب اتصالات مفصلی منوی ۳ دکمه «▶ اجرای طراحی و تیپ‌بندی مفصلی» را بزنید.")
            fpath = self._save_file_dialog(f"{self.config.project_name}_SimpleConnections_S05S.dxf", ("AutoCAD DXF (*.dxf)",))
            if not fpath:
                return _ok({"cancelled": True})
            if not str(fpath).lower().endswith(".dxf"):
                fpath = str(fpath) + ".dxf"
            out_p, n_sh = export_simple_connections_dxf(
                self.simple_summary,
                fpath,
                project_name=self.config.project_name,
            )
            out_res = Path(out_p).resolve()
            if not out_res.exists() or out_res.stat().st_size == 0:
                return _err(f"فایل DXF اتصالات مفصلی در مسیر {out_res} ایجاد نشد!")
            return _ok({"path": str(out_res), "sheets": n_sh})
        except Exception as exc:
            self.log.error(f"خطا در تولید DXF اتصالات مفصلی: {exc}")
            self.log.debug(traceback.format_exc())
            return _err(exc)

"""
        if anchor in text:
            text = text.replace(anchor, extra + anchor, 1)
            notes.append("added standalone export_simple_dxf_dialog() API")

    return text, notes


def _patch_html(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    if "SimpleUI.exportDXF()" not in text:
        old_btn = '<button class="btn btn-warn" onclick="SimpleUI.exportWord()">📄 دفترچه محاسبات Word مفصلی</button>'
        new_btn = (
            old_btn
            + '\n                <button class="btn btn-danger" onclick="SimpleUI.exportDXF()">📐 نقشه اتوکد DXF مفصلی (S-05S)</button>'
        )
        if old_btn in text:
            text = text.replace(old_btn, new_btn, 1)
            notes.append("added standalone Simple Connections DXF button to Menu 3")

    if 'id="dxfSimple"' not in text:
        old_chk = '<label class="chk"><input type="checkbox" id="dxfConn" checked /> دیتیل ۳بعدی/۲بعدی اتصالات + Schedule</label>'
        new_chk = (
            '<label class="chk"><input type="checkbox" id="dxfConn" checked /> اتصالات صلب (S-05)</label>\n'
            '            <label class="chk"><input type="checkbox" id="dxfSimple" checked /> اتصالات مفصلی جوشی (S-05S)</label>'
        )
        if old_chk in text:
            text = text.replace(old_chk, new_chk, 1)
            notes.append("added S-05S Simple Connections checkbox to Menu 8 DXF export")

    return text, notes


def _patch_simple_ui(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if "async function exportDXF(" not in text:
        old_ret = "  return {\n    runDesign,"
        fn = """  async function exportDXF() {
    if (!st.types || !st.types.length) {
      _toast('ابتدا دکمه «▶ اجرای طراحی و تیپ‌بندی مفصلی» را بزنید.', 'err');
      return;
    }
    const d = await _api('export_simple_dxf_dialog', [], 'در حال تولید نقشه‌های اجرایی AutoCAD DXF اتصالات مفصلی (S-05S)...');
    if (d && !d.cancelled && d.path) {
      _toast(`نقشه اتوکد اتصالات مفصلی ذخیره شد (${d.sheets} شیت S-05S): ${d.path}`);
    }
  }

  return {
    runDesign,"""
        if old_ret in text:
            text = text.replace(old_ret, fn, 1)
            text = text.replace("    exportWord,\n    drawSimpleConnectionSVG,", "    exportWord,\n    exportDXF,\n    drawSimpleConnectionSVG,", 1)
            notes.append("added SimpleUI.exportDXF() handler")
    return text, notes


def _patch_app_js(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if "include_simple_connections:" not in text:
        old_ln = "      include_connections: $('dxfConn') ? $('dxfConn').checked : true,\n"
        new_ln = old_ln + "      include_simple_connections: $('dxfSimple') ? $('dxfSimple').checked : true,\n"
        if old_ln in text:
            text = text.replace(old_ln, new_ln, 1)
            notes.append("wired dxfSimple checkbox into App.exportDXFPackage()")
    return text, notes


def main() -> None:
    print("=" * 84)
    print("گام ۴ اتصالات مفصلی جوشی: نقشه‌های اجرایی AutoCAD DXF (S-05S) + برچسب پلان تیرریزی (S-04)")
    print("=" * 84)
    _patch("reports/dxf/sheet_framing.py", _patch_sheet_framing, check_python=True)
    _patch("reports/dxf/exporter.py", _patch_dxf_exporter, check_python=True)
    _patch("ui_web/backend_api.py", _patch_backend_api, check_python=True)
    _patch("ui_web/assets/index.html", _patch_html, check_python=False)
    _patch("ui_web/assets/simple_ui.js", _patch_simple_ui, check_python=False)
    _patch("ui_web/assets/app.js", _patch_app_js, check_python=False)
    print("=" * 84)
    print("✔ گام ۴ با موفقیت اعمال شد! مطمئن شوید 'reports/dxf/sheet_simple_connections.py' را کپی کرده‌اید.")


if __name__ == "__main__":
    main()
