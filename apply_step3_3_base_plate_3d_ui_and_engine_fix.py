# -*- coding: utf-8 -*-
"""apply_step3_3_base_plate_3d_ui_and_engine_fix.py — Fix Base Plate 3D viewer (ThreeViewers), full-width table below viewer, Tekla payload math/column_ref_x, and fake 1.50 D/C."""
from __future__ import annotations
import py_compile
from pathlib import Path
from typing import List, Tuple

NEW_BASE_PLATE_3D_JS = "/* ui_web/assets/base_plate_3d.js — نمایشگر ۳بعدی تعاملی کف\u200cستون (Three.js — هماهنگ با ThreeViewers) */\nwindow.BasePlate3D = (() => {\n  function _tag(obj, title, desc, color = '#38bdf8') {\n    if (!obj) return obj;\n    obj.userData = obj.userData || {};\n    obj.userData.inspect = { title, desc, color };\n    return obj;\n  }\n\n  function _addMesh(root, geom, mat, pos, edgeColor = 0x0f172a, inspect = null) {\n    const m = new THREE.Mesh(geom, mat);\n    if (pos) m.position.set(pos[0], pos[1], pos[2]);\n    if (edgeColor !== null) {\n      m.add(new THREE.LineSegments(\n        new THREE.EdgesGeometry(geom, 24),\n        new THREE.LineBasicMaterial({ color: edgeColor, transparent: true, opacity: 0.35 })\n      ));\n    }\n    if (inspect) _tag(m, inspect.title, inspect.desc, inspect.color);\n    root.add(m);\n    return m;\n  }\n\n  function _buildBasePlateScene(r) {\n    const root = new THREE.Group();\n    const labels = [];\n    const S = 0.001; // mm -> m\n\n    const B = Math.max(0.35, (r.B_mm || 500) * S);\n    const D = Math.max(0.35, (r.D_mm || 500) * S);\n    const tp = Math.max(0.015, (r.tp_mm || 30) * S);\n    const gr = Math.max(0.040, (r.grout_mm || 50) * S);\n    const dc = Math.max(0.15, (r.col_d_mm || 300) * S);\n    const bfc = Math.max(0.15, (r.col_bf_mm || 300) * S);\n    const tfc = Math.max(0.012, (r.col_tf_mm || 18) * S);\n    const twc = Math.max(0.010, (r.col_tw_mm || 12) * S);\n    const edge = Math.max(0.045, (r.edge_dist_mm || 60) * S);\n    const hs = r.has_stiffeners ? Math.max(0.15, (r.stiffener_height_mm || 250) * S) : 0;\n    const ts = r.has_stiffeners ? Math.max(0.010, (r.stiffener_thk_mm || 15) * S) : 0;\n    const emb = Math.min(0.75, Math.max(0.32, ((r.anchor_embed_mm || 550) * S) * 0.72));\n    const colH = Math.max(0.55, hs + 0.35);\n\n    const mConc = new THREE.MeshStandardMaterial({ color: 0x94a3b8, roughness: 0.9, transparent: true, opacity: 0.22 });\n    const mGrout = new THREE.MeshStandardMaterial({ color: 0xfde047, roughness: 0.8, transparent: true, opacity: 0.62 });\n    const mPlate = new THREE.MeshStandardMaterial({ color: 0x64748b, metalness: 0.55, roughness: 0.38 });\n    const mCol = new THREE.MeshStandardMaterial({ color: 0x38bdf8, metalness: 0.45, roughness: 0.35 });\n    const mCore = new THREE.MeshStandardMaterial({ color: 0xcbd5e1, roughness: 0.9, transparent: true, opacity: 0.55 });\n    const mStiff = new THREE.MeshStandardMaterial({ color: 0xf97316, metalness: 0.42, roughness: 0.42 });\n    const mRim = new THREE.MeshStandardMaterial({ color: 0xfb923c, metalness: 0.42, roughness: 0.45 });\n    const mRod = new THREE.MeshStandardMaterial({ color: 0xef4444, metalness: 0.65, roughness: 0.28 });\n    const mTie = new THREE.MeshStandardMaterial({ color: 0x22c55e, metalness: 0.4, roughness: 0.5 });\n    const mKey = new THREE.MeshStandardMaterial({ color: 0x0284c7, metalness: 0.55, roughness: 0.32 });\n    const mBear = new THREE.MeshStandardMaterial({ color: 0x22c55e, transparent: true, opacity: 0.42 });\n\n    // ۱) پی بتنی شفاف + ملات گروت\n    const pedH = emb + 0.16;\n    _addMesh(\n      root, new THREE.BoxGeometry(B * 1.44, pedH, D * 1.44), mConc, [0, -gr - pedH / 2, 0], 0x475569,\n      { title: 'شالوده بتنی (Foundation)', desc: `تنش اتکایی طراحی φc·Fp = ${Number(r.phi_Fp_mpa || 0).toFixed(2)} MPa<br>تنش واقعی fup = ${Number(r.fup_mpa || 0).toFixed(2)} MPa | طول اتکا Y = ${Math.round(r.Y_mm || 0)} mm`, color: '#94a3b8' }\n    );\n    _addMesh(\n      root, new THREE.BoxGeometry(B + 0.03, gr, D + 0.03), mGrout, [0, -gr / 2, 0], 0xb45309,\n      { title: 'ملات گروت بدون انقباض (Grout)', desc: `ضخامت: ${Math.round(r.grout_mm || 50)} mm (مجاز ۴۰ تا ۸۰ mm)<br>حداقل مقاومت فشاری: f'cg ≥ ${Math.round(r.grout_fc_min_mpa || 50)} MPa (۲ برابر بتن پی)`, color: '#fde047' }\n    );\n\n    // ۲) ورق کف\u200cستون با سوراخ هواگیری مرکزی (در صورت B یا D > 500mm)\n    const plShape = new THREE.Shape();\n    plShape.moveTo(-B / 2, -D / 2); plShape.lineTo(B / 2, -D / 2);\n    plShape.lineTo(B / 2, D / 2); plShape.lineTo(-B / 2, D / 2);\n    plShape.closePath();\n    if ((r.air_vent_hole_mm || 0) >= 40) {\n      const vh = new THREE.Path();\n      vh.absarc(0, 0, 0.025, 0, Math.PI * 2, true);\n      plShape.holes.push(vh);\n    }\n    const plGeom = new THREE.ExtrudeGeometry(plShape, { depth: tp, bevelEnabled: false, curveSegments: 20 });\n    plGeom.rotateX(-Math.PI / 2);\n    _addMesh(\n      root, plGeom, mPlate, [0, 0, 0], 0x0f172a,\n      { title: `ورق کف\u200cستون PL ${Math.round(r.B_mm)}×${Math.round(r.D_mm)}×${Math.round(r.tp_mm)}`, desc: `ضخامت بدون لچکی موردنیاز: ${Number(r.tp_unstiffened_req_mm || 0).toFixed(1)} mm<br>سوراخ هواگیری: ${(r.air_vent_hole_mm || 0) >= 40 ? 'Ø50mm مرکزی' : 'نیاز ندارد'}<br>سوراخ میل\u200cمهار: Ø${Math.round(r.hole_diam_mm || 26)}mm`, color: '#cbd5e1' }\n    );\n    labels.push({ pos: [0, tp + 0.02, D * 0.54], text: `PL ${Math.round(r.B_mm)}×${Math.round(r.D_mm)}×${Math.round(r.tp_mm)}mm`, color: '#e2e8f0' });\n\n    // ۳) ستون فولادی یا CFT\n    const fam = String(r.shape_family || 'I').toUpperCase();\n    const colInfo = { title: `ستون ${r.section_name || ''}`, desc: `نوع: ${r.is_cft ? 'مختلط پرشده با بتن (CFT)' : fam}<br>جوش پای ستون: ${r.weld_col_to_plate_spec || 'CJP'}`, color: '#38bdf8' };\n    if (fam === 'BOX' || fam === 'CFT' || fam === 'HSS' || r.is_cft) {\n      _addMesh(root, new THREE.BoxGeometry(dc, colH, tfc), mCol, [0, tp + colH / 2, bfc / 2 - tfc / 2], 0x0f172a, colInfo);\n      _addMesh(root, new THREE.BoxGeometry(dc, colH, tfc), mCol, [0, tp + colH / 2, -bfc / 2 + tfc / 2], 0x0f172a, colInfo);\n      _addMesh(root, new THREE.BoxGeometry(twc, colH, Math.max(0.02, bfc - 2 * tfc)), mCol, [dc / 2 - twc / 2, tp + colH / 2, 0], 0x0f172a, colInfo);\n      _addMesh(root, new THREE.BoxGeometry(twc, colH, Math.max(0.02, bfc - 2 * tfc)), mCol, [-dc / 2 + twc / 2, tp + colH / 2, 0], 0x0f172a, colInfo);\n      if (r.is_cft) {\n        _addMesh(root, new THREE.BoxGeometry(Math.max(0.04, dc - 2 * twc - 0.006), colH * 0.96, Math.max(0.04, bfc - 2 * tfc - 0.006)), mCore, [0, tp + colH * 0.48, 0], null, colInfo);\n      }\n    } else {\n      _addMesh(root, new THREE.BoxGeometry(tfc, colH, bfc), mCol, [dc / 2 - tfc / 2, tp + colH / 2, 0], 0x0f172a, colInfo);\n      _addMesh(root, new THREE.BoxGeometry(tfc, colH, bfc), mCol, [-dc / 2 + tfc / 2, tp + colH / 2, 0], 0x0f172a, colInfo);\n      _addMesh(root, new THREE.BoxGeometry(Math.max(0.02, dc - 2 * tfc), colH, twc), mCol, [0, tp + colH / 2, 0], 0x0f172a, colInfo);\n    }\n\n    // ۴) ورق\u200cهای سخت\u200cکننده (لچکی\u200cها) + سخت\u200cکننده پیرامونی در صورت PERIMETER_BOX\n    if (r.has_stiffeners && hs > 0.05) {\n      const b1 = Math.max(0.03, 0.5 * (B - dc));\n      const topW = Math.min(0.06, 0.35 * b1);\n      const stSh = new THREE.Shape();\n      stSh.moveTo(0, 0); stSh.lineTo(b1, 0);\n      stSh.lineTo(b1, 0.25 * hs); stSh.lineTo(topW, hs);\n      stSh.lineTo(0, hs); stSh.closePath();\n      const stG = new THREE.ExtrudeGeometry(stSh, { depth: ts, bevelEnabled: false });\n      stG.translate(0, 0, -ts / 2);\n\n      const nsC = Math.max(2, r.stiffener_count_critical || 2);\n      const zList = [];\n      for (let k = 0; k < nsC; k++) {\n        zList.push(-(bfc / 2 - ts / 2) + k * (bfc - ts) / Math.max(1, nsC - 1));\n      }\n      const stInfo = {\n        title: `سخت\u200cکننده\u200cها (${r.stiffener_count_total}×PL${Math.round(r.stiffener_thk_mm)})`,\n        desc: `ارتفاع hs = ${Math.round(r.stiffener_height_mm)} mm | ضخامت ts = ${Math.round(r.stiffener_thk_mm)} mm<br>جوش به ستون awc = ${Math.round(r.weld_stiff_to_col_mm || 8)} mm | به کف\u200cستون awp = ${Math.round(r.weld_stiff_to_plate_mm || 8)} mm`,\n        color: '#fb923c'\n      };\n      for (const zp of zList) {\n        _addMesh(root, stG, mStiff, [dc / 2, tp, zp], 0x7c2d12, stInfo);\n        const stMir = new THREE.Mesh(stG, mStiff);\n        stMir.scale.x = -1;\n        stMir.position.set(-dc / 2, tp, zp);\n        _tag(stMir, stInfo.title, stInfo.desc, stInfo.color);\n        root.add(stMir);\n      }\n      if (String(r.stiffener_layout || '').includes('PERIMETER')) {\n        const rimH = Math.min(0.16, hs * 0.48);\n        const rimT = Math.max(0.010, ts * 0.65);\n        _addMesh(root, new THREE.BoxGeometry(B, rimH, rimT), mRim, [0, tp + rimH / 2, D / 2 - rimT / 2], 0x7c2d12, stInfo);\n        _addMesh(root, new THREE.BoxGeometry(B, rimH, rimT), mRim, [0, tp + rimH / 2, -D / 2 + rimT / 2], 0x7c2d12, stInfo);\n        _addMesh(root, new THREE.BoxGeometry(rimT, rimH, D - 2 * rimT), mRim, [B / 2 - rimT / 2, tp + rimH / 2, 0], 0x7c2d12, stInfo);\n        _addMesh(root, new THREE.BoxGeometry(rimT, rimH, D - 2 * rimT), mRim, [-B / 2 + rimT / 2, tp + rimH / 2, 0], 0x7c2d12, stInfo);\n      }\n      labels.push({ pos: [B * 0.44, tp + hs * 0.68, bfc * 0.52], text: `${r.stiffener_count_total}×PL${Math.round(r.stiffener_thk_mm)} (hs=${Math.round(r.stiffener_height_mm)})`, color: '#fb923c' });\n    }\n\n    // ۵) میل\u200cمهارها + مهره + قلاب/ورق انتهایی + خاموت دورپیچ مبحث ۹\n    const nr = Math.max(2, r.n_rows_along_B || 2);\n    const nc = Math.max(2, r.n_cols_along_D || 2);\n    const db = Math.max(0.018, (r.anchor_diam_draw_mm || 20) * S);\n    const rodH = emb + gr + tp + 0.11;\n    const rodG = new THREE.CylinderGeometry(db / 2, db / 2, rodH, 12);\n    const nutG = new THREE.CylinderGeometry(db * 0.95, db * 0.95, db * 0.8, 6);\n    const isHeaded = String(r.anchor_end_type || '').startsWith('HEADED');\n    const headG = isHeaded ? new THREE.BoxGeometry(db * 3.6, 0.018, db * 3.6) : null;\n    const ancInfo = {\n      title: `میل\u200cمهارها (${r.n_anchors_total}Ø${Math.round(r.anchor_diam_draw_mm)} — ${r.anchor_grade})`,\n      desc: `نیروی کششی کل Tu = ${Number(r.Tu_kN || 0).toFixed(1)} kN<br>عمق دفن: ${Math.round(r.anchor_embed_mm || 500)} mm | انتهای مهار: ${r.anchor_end_plate_mm || ''}<br>D/C کشش = ${Number(r.anchor_dcr_t || 0).toFixed(2)} | D/C برش = ${Number(r.anchor_dcr_v || 0).toFixed(2)}`,\n      color: '#f87171'\n    };\n\n    for (let i = 0; i < nr; i++) {\n      const rx = (-B / 2 + edge) + i * (B - 2 * edge) / Math.max(1, nr - 1);\n      for (let j = 0; j < nc; j++) {\n        if (nr === 3 && i === 1 && j > 0 && j < nc - 1) continue;\n        const rz = (-D / 2 + edge) + j * (D - 2 * edge) / Math.max(1, nc - 1);\n        _addMesh(root, rodG, mRod, [rx, -gr - emb + rodH / 2, rz], null, ancInfo);\n        _addMesh(root, nutG, mRod, [rx, tp + db * 0.45, rz], 0x7f1d1d, ancInfo);\n        if (isHeaded && headG) {\n          _addMesh(root, headG, mRod, [rx, -gr - emb, rz], 0x7f1d1d, ancInfo);\n        } else {\n          const hk = new THREE.CylinderGeometry(db / 2, db / 2, 0.12, 10);\n          hk.rotateZ(Math.PI / 2);\n          _addMesh(root, hk, mRod, [rx - Math.sign(rx || 1) * 0.055, -gr - emb, rz], null, ancInfo);\n        }\n      }\n    }\n\n    const tieW = B - 2 * edge + 0.07, tieD = D - 2 * edge + 0.07;\n    const tieInfo = { title: 'خاموت دورپیچ مهاربندی (مبحث ۹)', desc: r.confinement_ties_spec || '3Ø10@100mm (L≥300mm)', color: '#22c55e' };\n    for (let k = 0; k < 3; k++) {\n      const yT = -gr - 0.07 - k * 0.095;\n      _addMesh(root, new THREE.BoxGeometry(tieW, 0.010, 0.010), mTie, [0, yT, tieD / 2], null, tieInfo);\n      _addMesh(root, new THREE.BoxGeometry(tieW, 0.010, 0.010), mTie, [0, yT, -tieD / 2], null, tieInfo);\n      _addMesh(root, new THREE.BoxGeometry(0.010, 0.010, tieD), mTie, [tieW / 2, yT, 0], null, tieInfo);\n      _addMesh(root, new THREE.BoxGeometry(0.010, 0.010, tieD), mTie, [-tieW / 2, yT, 0], null, tieInfo);\n    }\n    labels.push({ pos: [-B * 0.50, tp + 0.14, D * 0.44], text: `${r.n_anchors_total}Ø${Math.round(r.anchor_diam_draw_mm)} (${r.anchor_grade})`, color: '#f87171' });\n\n    // ۶) کلید برشی زیر ورق کف\u200cستون\n    if (r.has_shear_key) {\n      const skL = Math.min(emb * 0.94, Math.max(0.20, (r.shear_key_length_mm || 220) * S));\n      const skW = Math.min(dc * 0.65, 0.32);\n      const skInfo = {\n        title: `کلید برشی (${r.shear_key_profile})`,\n        desc: `طول کلید: L = ${Math.round(r.shear_key_length_mm || 220)} mm (درگیر در بتن: ${Math.round((r.shear_key_length_mm || 220) - (r.grout_mm || 50))} mm)<br>D/C اتکا = ${Number(r.shear_key_dcr_bearing || 0).toFixed(2)} | برش = ${Number(r.shear_key_dcr_shear || 0).toFixed(2)} | خمش = ${Number(r.shear_key_dcr_flexure || 0).toFixed(2)}`,\n        color: '#38bdf8'\n      };\n      _addMesh(root, new THREE.BoxGeometry(skW, skL, 0.022), mKey, [0, -skL / 2, 0], 0x0f172a, skInfo);\n      _addMesh(root, new THREE.BoxGeometry(0.022, skL, skW), mKey, [0, -skL / 2, 0], 0x0f172a, skInfo);\n      labels.push({ pos: [0, -skL * 0.85, skW * 0.55], text: `Shear Key: ${r.shear_key_profile} (L=${Math.round(r.shear_key_length_mm)})`, color: '#38bdf8' });\n    }\n\n    // ۷) بلوک تنش اتکایی بتن (Y)\n    const Ym = Math.min(B, (r.Y_mm || 0) * S);\n    if (Ym > 0.02 && (r.fup_mpa || 0) > 0.1) {\n      _addMesh(root, new THREE.BoxGeometry(Ym, 0.018, D * 0.98), mBear, [B / 2 - Ym / 2, -gr - 0.012, 0], null);\n    }\n\n    // مرکز کردن مدل در مبدأ برای SmoothOrbit\n    const box = new THREE.Box3().setFromObject(root);\n    const center = new THREE.Vector3(), size = new THREE.Vector3();\n    box.getCenter(center); box.getSize(size);\n    root.position.sub(center);\n    for (const lb of labels) {\n      lb.pos = [lb.pos[0] - center.x, lb.pos[1] - center.y, lb.pos[2] - center.z];\n    }\n    const maxDim = Math.max(size.x, size.y, size.z, 1.0);\n    return { root, labels, radius: maxDim * 1.55 };\n  }\n\n  function show(hostId, svgHtml, resObj) {\n    if (typeof ThreeViewers !== 'undefined' && typeof ThreeViewers.showCustom3D === 'function') {\n      ThreeViewers.showCustom3D(hostId, svgHtml, (d) => _buildBasePlateScene(d), resObj);\n    } else {\n      const el = document.getElementById(hostId);\n      if (el) el.innerHTML = svgHtml;\n    }\n  }\n\n  return { show };\n})();\n"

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


def _patch_payload_builder(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if "\nimport math\n" not in text:
        assert "import json\n" in text
        text = text.replace("import json\n", "import json\nimport math\n", 1)
        notes.append("added top-level import math")
    if "_rx = column_ref_x(_col.local_angle_deg)" in text:
        text = text.replace(
            "                _rx = column_ref_x(_col.local_angle_deg)\n",
            "                _ang_bp = math.radians(float(getattr(_col, 'local_angle_deg', 0.0) or 0.0))\n"
            "                _rx = (math.cos(_ang_bp), math.sin(_ang_bp), 0.0)\n",
            1,
        )
        notes.append("replaced UnboundLocal column_ref_x in base_plates payload")
    return text, notes


def _patch_index_html(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    old_tab1_grid = """            <div class="grid-5-7">
              <div style="display:flex;flex-direction:column;gap:8px;">
                <input type="text" id="bpSearch" placeholder="جستجوی تیپ یا مقطع ستون..." oninput="BasePlateUI.renderTable()" />
                <div class="table-wrap tall">
                  <table>
                    <thead><tr><th>تیپ</th><th>مقطع ستون</th><th>تعداد</th><th>ورق کف‌ستون</th><th>میل‌مهارها</th><th>لچکی / کلید</th><th>D/C</th><th>وضعیت</th></tr></thead>
                    <tbody id="tblBpTypesBody"><tr><td colspan="8" style="text-align:center;color:var(--muted)">دکمه «▶ اجرای طراحی و تیپ‌بندی کف‌ستون‌ها» را بزنید.</td></tr></tbody>
                  </table>
                </div>
              </div>
              <div style="display:flex;flex-direction:column;gap:8px;">
                <div id="bpDetailTitle" style="font-weight:700;font-size:12.5px;color:#38bdf8;">یک تیپ کف‌ستون را از جدول انتخاب کنید</div>
                <div id="bp3dBox" class="svg-box" style="height:310px;min-height:310px;">نمای سه‌بعدی و دوبعدی کف‌ستون اینجا نمایش داده می‌شود</div>
                <div class="table-wrap" style="max-height:205px;">
                  <table>
                    <thead><tr><th>کنترل آیین‌نامه‌ای (LRFD)</th><th>بند / مرجع</th><th>تقاضا / ظرفیت</th><th>نتیجه</th></tr></thead>
                    <tbody id="tblBpChecks"></tbody>
                  </table>
                </div>
                <div id="bpDetailWarns"></div>
              </div>
            </div>"""

    new_tab1_grid = """            <!-- ردیف بالا: نمایشگر ۳بعدی/۲بعدی بزرگ + جدول کنترل‌های آیین‌نامه‌ای کنار هم -->
            <div style="display:grid;grid-template-columns:1.35fr 1fr;gap:12px;margin-bottom:12px;align-items:start;">
              <div style="display:flex;flex-direction:column;gap:8px;">
                <div id="bpDetailTitle" style="font-weight:700;font-size:12.5px;color:#38bdf8;">یک تیپ کف‌ستون را از جدول پایین انتخاب کنید</div>
                <div id="bp3dBox" class="svg-box" style="height:400px;min-height:400px;">نمای سه‌بعدی و دوبعدی کف‌ستون اینجا نمایش داده می‌شود</div>
              </div>
              <div style="display:flex;flex-direction:column;gap:8px;">
                <div style="font-weight:700;font-size:12.5px;color:var(--text);">جدول کنترل‌های آیین‌نامه‌ای (LRFD — مبحث ۱۰ و فصل ۱۷ اصغری)</div>
                <div class="table-wrap" style="max-height:320px;">
                  <table>
                    <thead><tr><th>کنترل آیین‌نامه‌ای (LRFD)</th><th>بند / مرجع</th><th>تقاضا / ظرفیت</th><th>نتیجه</th></tr></thead>
                    <tbody id="tblBpChecks"></tbody>
                  </table>
                </div>
                <div id="bpDetailWarns"></div>
              </div>
            </div>

            <!-- ردیف پایین (زیر نما با عرض کامل ۱۰۰٪): جدول جامع تیپ‌بندی کف‌ستون‌ها -->
            <div style="display:flex;flex-direction:column;gap:8px;">
              <div style="display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;">
                <div style="font-weight:700;font-size:12.5px;color:#7dd3fc;">جدول جامع تیپ‌بندی کف‌ستون‌های پروژه (روی هر ردیف کلیک کنید تا نمای ۳بعدی و کنترل‌ها نمایش داده شود)</div>
                <input type="text" id="bpSearch" placeholder="جستجوی تیپ (مثلاً BP-1) یا مقطع ستون..." oninput="BasePlateUI.renderTable()" style="width:280px;" />
              </div>
              <div class="table-wrap" style="max-height:360px;">
                <table>
                  <thead><tr><th>تیپ</th><th>مقطع ستون</th><th>تعداد</th><th>ورق کف‌ستون</th><th>میل‌مهارها</th><th>لچکی / کلید برشی</th><th>Max D/C</th><th>وضعیت</th></tr></thead>
                  <tbody id="tblBpTypesBody"><tr><td colspan="8" style="text-align:center;color:var(--muted)">دکمه «▶ اجرای طراحی و تیپ‌بندی کف‌ستون‌ها» را بزنید.</td></tr></tbody>
                </table>
              </div>
            </div>"""

    if old_tab1_grid in text:
        text = text.replace(old_tab1_grid, new_tab1_grid, 1)
        notes.append("moved Base Plate types table full-width below 3D viewer")

    old_man_box = '<div id="bpMan3dBox" class="svg-box" style="height:340px;min-height:340px;">پیش‌نمایش ۳بعدی ماشین‌حساب دستی</div>'
    new_man_box = '<div id="bpMan3dBox" class="svg-box" style="height:390px;min-height:390px;">پیش‌نمایش ۳بعدی ماشین‌حساب دستی</div>'
    if old_man_box in text:
        text = text.replace(old_man_box, new_man_box, 1)
        notes.append("enlarged manual calculator 3D viewport to 390px")

    return text, notes


def _patch_base_plate_engine(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    # 1) اصلاح باگ fallback کلید برشی (حذف سقف مصنوعی 450mm و استفاده از fy_sk=355 + افزودن کلیدهای سنگین مگا CFT)
    if '"BOX-SK-1000x80-ST52"' not in text:
        old_sk_end = '    ("BOX-SK-800x60-ST52", 800.0, 800.0, 120.0, 60.0, 58_000_000.0),\n)\n'
        new_sk_end = (
            '    ("BOX-SK-800x60-ST52", 800.0, 800.0, 120.0, 60.0, 58_000_000.0),\n'
            '    ("BOX-SK-1000x80-ST52", 1000.0, 900.0, 160.0, 80.0, 115_000_000.0),\n'
            ')\n'
        )
        if old_sk_end in text:
            text = text.replace(old_sk_end, new_sk_end, 1)
            notes.append("added BOX-SK-1000x80-ST52 shear key for mega CFT")

    old_sk_fb = (
        "    # fallback سنگین‌ترین پروفیل\n"
        "    prof_name, d_mm, bf_mm, tw_mm, tf_mm, zx_mm3 = SHEAR_KEY_PROFILES[-1]\n"
        "    l_mm = max(250.0, min(450.0, max_l))\n"
        "    Al = 2.0 * bf_mm * max(20.0, l_mm - G)\n"
        "    return {\n"
        '        "ok": False, "profile": prof_name, "length_mm": l_mm,\n'
        '        "d_mm": d_mm, "bf_mm": bf_mm, "tw_mm": tw_mm, "tf_mm": tf_mm,\n'
        '        "dcr_bearing": Vu / max(1e-3, 0.65 * 1.2 * fc_mpa * Al * 1e-3),\n'
        '        "dcr_shear": Vu / max(1e-3, 0.6 * fy_mpa * d_mm * tw_mm * 1e-3),\n'
        '        "dcr_flexure": (0.5 * Vu * (l_mm + G) * 1e-3) / max(1e-3, 0.90 * zx_mm3 * fy_mpa * 1e-6),\n'
        "    }\n"
    )
    new_sk_fb = (
        "    # fallback سنگین‌ترین پروفیل با طول واقعی max_l و مصالح واقعی کلید برشی\n"
        "    prof_name, d_mm, bf_mm, tw_mm, tf_mm, zx_mm3 = SHEAR_KEY_PROFILES[-1]\n"
        '    fy_sk = 355.0 if ("ST52" in prof_name or "CROSS" in prof_name or "BUILTUP" in prof_name) else fy_mpa\n'
        "    l_mm = max(250.0, float(int(max_l // 20) * 20))\n"
        "    Al = 2.0 * bf_mm * max(20.0, l_mm - G)\n"
        "    return {\n"
        '        "ok": False, "profile": prof_name, "length_mm": l_mm,\n'
        '        "d_mm": d_mm, "bf_mm": bf_mm, "tw_mm": tw_mm, "tf_mm": tf_mm,\n'
        '        "dcr_bearing": Vu / max(1e-3, 0.65 * 1.2 * fc_mpa * Al * 1e-3),\n'
        '        "dcr_shear": Vu / max(1e-3, 0.6 * fy_sk * d_mm * tw_mm * 1e-3),\n'
        '        "dcr_flexure": (0.5 * Vu * (l_mm + G) * 1e-3) / max(1e-3, 0.90 * zx_mm3 * fy_sk * 1e-6),\n'
        "    }\n"
    )
    if old_sk_fb in text:
        text = text.replace(old_sk_fb, new_sk_fb, 1)
        notes.append("fixed shear key fallback length & ST52 yield stress")

    # 2) حذف کامل عدد ساختگی 1.50 در design_stiffened_base_plate + افزودن سخت‌کننده میانی و پیرامونی (مثال ۱۷-۱۲ اصغری)
    if "PERIMETER_RIM_MULTI" not in text:
        old_st_body = (
            '    ns_crit = 2 if is_box else 3  # دو سخت‌کننده در امتداد جداره‌های باکس (مثال ۱۷-۱۲) یا ۳ سخت‌کننده در امتداد ۲ بال + جان (مثال ۱۷-۹)\n'
            '    ns_total = 8 if is_box else 6\n'
        )
        new_st_body = (
            '    # PERIMETER_RIM_MULTI: برای ستون‌های عریض (bf >= 550mm) از ۳ یا ۴ تیغه سخت‌کننده استفاده می‌شود\n'
            '    if is_box:\n'
            '        ns_crit = 4 if col_bf_mm >= 800.0 else (3 if col_bf_mm >= 550.0 else 2)\n'
            '        ns_total = 4 + 2 * ns_crit\n'
            '    else:\n'
            '        ns_crit = 3\n'
            '        ns_total = 6\n'
        )
        assert old_st_body in text, "old_st_body not found"
        text = text.replace(old_st_body, new_st_body, 1)

        old_panel_end = (
            "        # چشمه ۲ (سه لبه مقید — یک لبه آزاد، روابط ۱۷-۴۲ و ۱۷-۴۳)\n"
            "        a2 = max(25.0, (col_bf_mm - ts_mm) / (1.0 if is_box else 2.0))\n"
            "        if a2 <= 2.0 * b_p:\n"
            "            mu2 = ((6.0 * b_p - a2) / (48.0 * (2.0 * b_p + a2))) * (a2 ** 2) * fup * 1e-3\n"
            "        else:\n"
            "            mu2 = ((3.0 * a2 - 2.0 * b_p) / (6.0 * (a2 + 6.0 * b_p))) * (b_p ** 2) * fup * 1e-3\n"
        )
        new_panel_end = (
            "        # چشمه ۲ (سه لبه مقید — با تقسیم عرض بین تیغه‌های سخت‌کننده)\n"
            "        n_bays = max(1, ns_crit - 1)\n"
            "        a2 = max(25.0, (col_bf_mm - (ns_crit - 1) * ts_mm) / float(n_bays))\n"
            "        if is_box:\n"
            "            # باکس با سخت‌کننده پیرامونی (مثال ۱۷-۱۲ صفحه ۵۸۱ — چشمه چهارطرف مقید رابطه ۱۷-۴۷)\n"
            "            a_p1, b_p1 = (a1, b_p) if a1 <= b_p else (b_p, a1)\n"
            "            mu1 = ((3.0 * b_p1 - a_p1) / (24.0 * (b_p1 + a_p1))) * (a_p1 ** 2) * fup * 1e-3\n"
            "            a_p2, b_p2 = (a2, b_p) if a2 <= b_p else (b_p, a2)\n"
            "            mu2 = ((3.0 * b_p2 - a_p2) / (24.0 * (b_p2 + a_p2))) * (a_p2 ** 2) * fup * 1e-3\n"
            "        elif a2 <= 2.0 * b_p:\n"
            "            mu2 = ((6.0 * b_p - a2) / (48.0 * (2.0 * b_p + a2))) * (a2 ** 2) * fup * 1e-3\n"
            "        else:\n"
            "            mu2 = ((3.0 * a2 - 2.0 * b_p) / (6.0 * (a2 + 6.0 * b_p))) * (b_p ** 2) * fup * 1e-3\n"
        )
        assert old_panel_end in text, "old_panel_end not found"
        text = text.replace(old_panel_end, new_panel_end, 1)

        old_skip_pl = (
            "            dcr_pl = mu_max / max(1e-3, 0.90 * mn_pl)\n"
            "            if dcr_pl > 1.0 + 1e-6:\n"
            "                continue\n"
        )
        new_skip_pl = (
            "            dcr_pl = mu_max / max(1e-3, 0.90 * mn_pl)\n"
            "            # هرگز حلقه را پیش از ثبت best_sol رد نکن تا هیچ‌گاه عدد ساختگی 1.50 نمایش داده نشود!\n"
            "            if dcr_pl > 1.0 + 1e-6 and best_sol is not None:\n"
            "                continue\n"
        )
        assert old_skip_pl in text, "old_skip_pl not found"
        text = text.replace(old_skip_pl, new_skip_pl, 1)
        notes.append("removed fake 1.50 stiffener D/C & enabled multi-stiffener + perimeter box panels (Asghari Ex.17-12)")

    # 3) بهبود اندازه‌گذاری خودکار B × D برای جلوگیری از Y > 0.65*B (توصیه بخش ۱۷-۶-۶ کتاب اصغری) و کاهش شدید Tu
    old_bd_loop = (
        "            if eq[\"feasible\"] and (eq[\"fup_mpa\"] <= phi_Fp + 1e-6):\n"
        "                break\n"
    )
    new_bd_loop = (
        "            if eq[\"feasible\"] and (eq[\"fup_mpa\"] <= phi_Fp + 1e-6):\n"
        "                # کنترل بخش ۱۷-۶-۶ اصغری: جلوگیری از Y > 0.65*B در لنگرهای بزرگ (کاهش شدید کشش میل‌مهار Tu)\n"
        "                if (eq[\"regime\"] != \"LARGE_ECC\") or (eq[\"Y_mm\"] <= 0.65 * B_mm) or (B_mm >= col_d_mm + 900.0):\n"
        "                    break\n"
    )
    if old_bd_loop in text and "eq[\"Y_mm\"] <= 0.65 * B_mm" not in text:
        text = text.replace(old_bd_loop, new_bd_loop, 1)
        notes.append("added Asghari Sec.17-6-6 Y<=0.65*B expansion to reduce huge Tu on mega CFT")

    # 4) پیام مهندسی شفاف برای ستون‌های مگا CFT که نیاز به مدفون‌سازی (مکانیزم ۵ شکل ۱۷-۱۱) دارند
    old_warn_fb = '        warns.append("نیروی ETABS در Snapshot موجود نیست؛ بارگذاری از برآورد ظرفیتی بند ۱۰-۳-۲-۱۴ محاسبه شد.")\n'
    new_warn_fb = (
        '        warns.append("نیروی تحلیل ETABS برای ستون‌ها در فایل Snapshot آفلاین ذخیره نشده است؛ بارگذاری از برآورد ظرفیتی بند ۱۰-۳-۲-۱۴ انجام شد (برای بار واقعی به ETABS متصل شوید یا در تب ۲ دستی وارد کنید).")\n'
        '    if (not is_ok) and (v_eq > 4000.0 or Tu_gov > 5000.0):\n'
        '        warns.append("توصیه اجرایی مبحث ۱۰ و شکل ۱۷-۱۱ اصغری (مکانیزم ۵): به‌دلیل برش/کشش فوق‌سنگین پای ستون مگا-CFT، اجرای کف‌ستون مدفون در پی (Embedded Base) به‌جای کف‌ستون سطحی پیشنهاد می‌شود.")\n'
    )
    if old_warn_fb in text and "مکانیزم ۵" not in text:
        text = text.replace(old_warn_fb, new_warn_fb, 1)
        notes.append("added clear ETABS-snapshot notice & embedded column base recommendation for mega-CFT")

    return text, notes


def main() -> None:
    print("=" * 96)
    print("زیرگام ۳-۳: رفع ۳بعدی Three.js کف‌ستون + انتقال جدول به زیر نما + رفع باگ Tekla و 1.50 ساختگی")
    print("=" * 96)

    p3d = Path("ui_web/assets/base_plate_3d.js")
    _write_lf(p3d, NEW_BASE_PLATE_3D_JS)
    print(f"[DONE] ui_web/assets/base_plate_3d.js: rewritten with ThreeViewers root/radius/inspect ({len(NEW_BASE_PLATE_3D_JS.splitlines())} lines)")

    _patch_file("tekla_link/payload_builder.py", _patch_payload_builder, check_py=True)
    _patch_file("ui_web/assets/index.html", _patch_index_html, check_py=False)
    _patch_file("design/base_plate.py", _patch_base_plate_engine, check_py=True)

    print("=" * 96)
    print("✔ زیرگام ۳-۳ با موفقیت کامل نصب شد! حالا 'python main.py' را اجرا و منوی ۱۱ را بررسی کن.")


if __name__ == "__main__":
    main()
