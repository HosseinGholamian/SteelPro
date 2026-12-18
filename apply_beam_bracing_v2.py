# -*- coding: utf-8 -*-
"""
apply_beam_bracing_v2.py
ارتقای نسخه ۲ ماژول مهار جانبی تیرها (تیرهای فرعی + دوطرفه ۳بعدی + محل نصب + Word)
"""

from __future__ import annotations

import py_compile
from pathlib import Path


def patch_file(rel_path: str, transform_fn, check_python: bool = False) -> None:
    p = Path(rel_path)
    if not p.exists():
        print(f"[SKIP] فایل یافت نشد: {rel_path}")
        return
    orig = p.read_text(encoding="utf-8")
    upd, notes = transform_fn(orig)
    if upd == orig:
        print(f"[OK  ] {rel_path}: قبلاً اعمال شده است.")
        return

    bak = p.with_suffix(p.suffix + ".fb2.bak")
    if not bak.exists():
        bak.write_text(orig, encoding="utf-8")
    p.write_text(upd, encoding="utf-8")

    if check_python:
        try:
            py_compile.compile(str(p), doraise=True)
        except Exception as exc:
            p.write_text(orig, encoding="utf-8")
            raise RuntimeError(f"خطای سینتکس در {rel_path} (بازگردانی شد): {exc}") from exc
    print(f"[DONE] {rel_path}: {', '.join(notes)}")


def _patch_backend(text: str):
    notes = []
    if "consider_secondary_beams=" not in text:
        old_s = (
            '            fixed_only = bool(od.get("fixed_only", True))\n\n'
            '            self.beam_bracing_results = design_beam_bracing_all(\n'
            '                self.snapshot,\n'
            '                self.config.design,\n'
            '                bracing_type=btype,\n'
            '                brace_angle_deg=angle,\n'
            '                at_plastic_hinge=at_hinge,\n'
            '                fc_slab_mpa=fc_mpa,\n'
            '                fixed_only=fixed_only,\n'
            '            )'
        )
        new_s = (
            '            fixed_only = bool(od.get("fixed_only", True))\n'
            '            consider_sec = bool(od.get("consider_secondary_beams", True))\n\n'
            '            self.beam_bracing_results = design_beam_bracing_all(\n'
            '                self.snapshot,\n'
            '                self.config.design,\n'
            '                bracing_type=btype,\n'
            '                brace_angle_deg=angle,\n'
            '                at_plastic_hinge=at_hinge,\n'
            '                fc_slab_mpa=fc_mpa,\n'
            '                fixed_only=fixed_only,\n'
            '                consider_secondary_beams=consider_sec,\n'
            '            )'
        )
        if old_s in text:
            text = text.replace(old_s, new_s, 1)
            notes.append("wired consider_secondary_beams in run_beam_bracing_scan")
    return text, notes


def _patch_html(text: str):
    notes = []
    if 'id="fbUseSec"' not in text:
        old_c = '<label class="chk"><input type="checkbox" id="fbHinge" /> محل مفصل پلاستیک (0.06Mr)</label>'
        new_c = (
            '<label class="chk"><input type="checkbox" id="fbUseSec" checked /> لحاظ تیرهای فرعی به عنوان مهار</label>\n'
            '            <label class="chk"><input type="checkbox" id="fbHinge" /> محل مفصل پلاستیک (0.06Mr)</label>'
        )
        if old_c in text:
            text = text.replace(old_c, new_c, 1)
            notes.append("added fbUseSec checkbox")
    return text, notes


def _patch_app_js(text: str):
    notes = []
    if "consider_secondary_beams:" not in text:
        old_r = "      at_plastic_hinge: $('fbHinge').checked,\n      fixed_only: true,"
        new_r = (
            "      at_plastic_hinge: $('fbHinge').checked,\n"
            "      consider_secondary_beams: $('fbUseSec') ? $('fbUseSec').checked : true,\n"
            "      fixed_only: true,"
        )
        if old_r in text:
            text = text.replace(old_r, new_r, 1)
            notes.append("sent consider_secondary_beams in runBeamBracingScan")

    if "brace_positions_m" not in text:
        old_sum = (
            "      `<div><b>عضو و صفحه مدفون:</b> نبشی <b>${it.selected_profile}</b> (L=${it.brace_length_mm}mm، جوش aw=${it.weld_aw_mm}/L=${it.weld_length_sel_mm}mm) | صفحه مدفون <b>PL${it.embed_plate_l_mm}×${it.embed_plate_w_mm}×${it.embed_plate_t_mm}</b> با <b>${it.stud_count}×Ø${it.stud_diam_mm}</b> (Vu=${it.stud_vu_kN}, Tu=${it.stud_tu_kN} kN)</div>`;"
        )
        new_sum = (
            "      `<div><b>عضو و صفحه مدفون:</b> نبشی <b>${it.selected_profile}</b> (L=${it.brace_length_mm}mm، جوش aw=${it.weld_aw_mm}/L=${it.weld_length_sel_mm}mm) | صفحه مدفون <b>PL${it.embed_plate_l_mm}×${it.embed_plate_w_mm}×${it.embed_plate_t_mm}</b> با <b>${it.stud_count}×Ø${it.stud_diam_mm}</b> (Vu=${it.stud_vu_kN}, Tu=${it.stud_tu_kN} kN)</div>` +\n"
            "      `<div><b>محل نصب روی دهانه (از بر ستون ابتدا):</b> <span class=\"ltr\" style=\"color:var(--accent);font-weight:700;\">${(it.brace_positions_m && it.brace_positions_m.length) ? it.brace_positions_m.map((p) => p + 'm').join(' , ') : 'نیاز به نصب ندارد'}</span>` +\n"
            "      `${(it.secondary_brace_positions_m && it.secondary_brace_positions_m.length) ? ` | <span style=\"color:var(--ok)\">مهار طبیعی توسط تیرهای فرعی در: <span class=\"ltr\">${it.secondary_brace_positions_m.map((p) => p + 'm').join(', ')}</span></span>` : ''}</div>`;"
        )
        if old_sum in text:
            text = text.replace(old_sum, new_sum, 1)
            notes.append("displayed brace_positions_m & secondary beams in summary strip")
    return text, notes


def _patch_svg_drawers(text: str):
    notes = []
    if "secondary_brace_positions_m" not in text:
        old_pts = (
            "    for (const pm of positions) {\n"
            "      const px = xL + (pm / L) * wSpan;\n"
            "      ptsSvg += `<line x1=\"${px.toFixed(1)}\" y1=\"100\" x2=\"${px.toFixed(1)}\" y2=\"178\" stroke=\"#f97316\" stroke-width=\"2.5\" stroke-dasharray=\"5,3\"/>\n"
            "        <circle cx=\"${px.toFixed(1)}\" cy=\"166\" r=\"5\" fill=\"#f97316\" stroke=\"#fff\" stroke-width=\"1.2\"/>`;\n"
            "    }"
        )
        new_pts = (
            "    for (const sm of (it.secondary_brace_positions_m || [])) {\n"
            "      const sx = xL + (sm / L) * wSpan;\n"
            "      ptsSvg += `<line x1=\"${sx.toFixed(1)}\" y1=\"104\" x2=\"${sx.toFixed(1)}\" y2=\"172\" stroke=\"#10b981\" stroke-width=\"2\" stroke-dasharray=\"3,2\"/>\n"
            "        <rect x=\"${(sx - 4).toFixed(1)}\" y=\"110\" width=\"8\" height=\"8\" fill=\"#10b981\"/><text x=\"${sx.toFixed(1)}\" y=\"190\" text-anchor=\"middle\" fill=\"#10b981\" font-size=\"8.5\" font-family=\"Consolas\">${sm}m</text>`;\n"
            "    }\n"
            "    for (const pm of positions) {\n"
            "      const px = xL + (pm / L) * wSpan;\n"
            "      ptsSvg += `<line x1=\"${px.toFixed(1)}\" y1=\"100\" x2=\"${px.toFixed(1)}\" y2=\"178\" stroke=\"#f97316\" stroke-width=\"2.5\" stroke-dasharray=\"5,3\"/>\n"
            "        <circle cx=\"${px.toFixed(1)}\" cy=\"166\" r=\"5\" fill=\"#f97316\" stroke=\"#fff\" stroke-width=\"1.2\"/><text x=\"${px.toFixed(1)}\" y=\"188\" text-anchor=\"middle\" fill=\"#f97316\" font-size=\"9\" font-weight=\"800\" font-family=\"Consolas\">${pm}m</text>`;\n"
            "    }"
        )
        if old_pts in text:
            text = text.replace(old_pts, new_pts, 1)
            notes.append("rendered exact meter positions + green secondary beam markers in 2D SVG")
    return text, notes


def _patch_three_viewers(text: str):
    notes = []
    if "paired_sides === 2" not in text:
        old_slab = "_addBox(root, segLen, slabH, slabW, slabMat, [0, d / 2 + slabH / 2, dxB * 0.34], M.edgeCol);"
        new_slab = (
            "const isPaired = (item.paired_sides === 2);\n"
            "    const slabW2 = isPaired ? Math.max(slabW, (bf / 2 + dxB + 0.24) * 2) : slabW;\n"
            "    _addBox(root, segLen, slabH, slabW2, slabMat, [0, d / 2 + slabH / 2, isPaired ? 0 : dxB * 0.34], M.edgeCol);"
        )
        if old_slab in text:
            text = text.replace(old_slab, new_slab, 1)

        old_end = "      root.add(braceGrp);"
        new_end = (
            "      root.add(braceGrp);\n"
            "      if (item.paired_sides === 2) {\n"
            "        _addBox(root, epL, epT, epW, M.plateAmber, [0, d / 2 - epT / 2, -zEmb], M.edgeCol);\n"
            "        for (const sx of xOffs) for (const sz of [-epW * 0.28, epW * 0.28]) {\n"
            "          _addBolt(root, sx, d / 2 + stH / 2, -zEmb + sz, stR, stH, 'y', M.boltMat);\n"
            "          _addBolt(root, sx, d / 2 + stH, -zEmb + sz, stR * 1.6, 0.011, 'y', M.boltMat);\n"
            "        }\n"
            "        _addBox(root, tGus, gbH, gbZ1 - gbZ0, M.plateOrange, [0, yBotTop + gbH / 2, -(gbZ0 + gbZ1) / 2], M.edgeCol);\n"
            "        _addBox(root, tGus, gtH, gtW, M.plateOrange, [0, yEpBot - gtH / 2, -zEmb], M.edgeCol);\n"
            "        const mir = braceGrp.clone();\n"
            "        mir.position.z = -mid.z;\n"
            "        mir.rotation.x = -Math.atan2(dz, dy);\n"
            "        root.add(mir);\n"
            "      }"
        )
        if old_end in text:
            text = text.replace(old_end, new_end, 1)
            notes.append("added symmetric 2-sided paired Fly-Brace 3D rendering")
    return text, notes


def _patch_word(text: str):
    notes = []
    if "IMF: k_b = 0.17" in text:
        text = text.replace("IMF: k_b = 0.17  |  SMF: k_b = 0.086", "IMF: k_b = 0.19  |  SMF: k_b = 0.095")
        notes.append("updated Word Lb_max coefficients to Mabhas 10-1401 (0.19 / 0.095)")

    old_hdr = '        ["طبقه", "تیر", "مقطع", "L / Lb,max (m)", "n", "نبشی مایل", "سخت‌کننده جان", "صفحه مدفون / گل‌میخ", "وضعیت"],'
    new_hdr = '        ["طبقه", "تیر", "مقطع", "L / Lb,max (m)", "n (محل نصب m)", "نبشی مایل", "سخت‌کننده جان", "صفحه مدفون / گل‌میخ", "وضعیت"],'
    if old_hdr in text:
        text = text.replace(
            '            str(r.n_braces), r.selected_profile,',
            "            f\"{r.n_braces} ({', '.join(str(p) for p in r.brace_positions_m[:3])})\", r.selected_profile,",
            1,
        )
        text = text.replace(old_hdr, new_hdr, 1)
        notes.append("added exact brace positions (m) to Word Chapter 6 table")
    return text, notes


def main() -> None:
    print("=" * 76)
    print("ارتقای نسخه ۲ ماژول مهار جانبی تیرها (تیرهای فرعی + دوطرفه + محل نصب + Word)")
    print("=" * 76)
    patch_file("ui_web/backend_api.py", _patch_backend, check_python=True)
    patch_file("ui_web/assets/index.html", _patch_html, check_python=False)
    patch_file("ui_web/assets/app.js", _patch_app_js, check_python=False)
    patch_file("ui_web/assets/svg_drawers.js", _patch_svg_drawers, check_python=False)
    patch_file("ui_web/assets/three_viewers.js", _patch_three_viewers, check_python=False)
    patch_file("reports/word_exporter.py", _patch_word, check_python=True)
    print("=" * 76)
    print("تمام! حالا 'python main.py' را اجرا کنید.")


if __name__ == "__main__":
    main()