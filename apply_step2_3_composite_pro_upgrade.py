# -*- coding: utf-8 -*-
"""apply_step2_3_composite_pro_upgrade.py — Step 2.3: Three.js 3D Cutaway, Zagros-Grade DXF S-09A/B, Clean Word/UI & Tekla Sync Fix."""
from __future__ import annotations
import py_compile
from pathlib import Path
from typing import List, Tuple

COMPOSITE_3D_JS = "/* ui_web/assets/composite_3d.js\n * نمایشگر سه\u200cبعدی تعاملی (Three.js) و نمای ۲بعدی مهندسی (SVG) برای:\n *   ۱) سقف مختلط عرشه فولادی / دال توپر + گل\u200cمیخ یا ناودانی + شبکه میلگرد + ناحیه حفاظت\u200cشده (سبک دیتیل ۳بعدی زاگرس)\n *   ۲) ستون مختلط پرشده با بتن (CFT) + دیافراگم داخلی سوراخ\u200cدار (بند ۱۰-۳-۵-۷-۴) + فلش\u200cهای فشار هیدرواستاتیک بتن\u200cریزی\n */\nwindow.Composite3D = (() => {\n  let _mats = null;\n  function _M() {\n    if (_mats || typeof window.THREE === 'undefined') return _mats;\n    _mats = {\n      beamBlue:     new THREE.MeshStandardMaterial({ color: 0x1d4ed8, metalness: 0.58, roughness: 0.34 }),\n      beamEdge:     new THREE.MeshStandardMaterial({ color: 0x2563eb, metalness: 0.55, roughness: 0.36 }),\n      deckGalv:     new THREE.MeshStandardMaterial({ color: 0xdbeafe, metalness: 0.72, roughness: 0.28, side: THREE.DoubleSide }),\n      concSlab:     new THREE.MeshStandardMaterial({ color: 0x64748b, metalness: 0.05, roughness: 0.85, transparent: true, opacity: 0.52 }),\n      concSolid:    new THREE.MeshStandardMaterial({ color: 0x94a3b8, metalness: 0.05, roughness: 0.88 }),\n      rebarX:       new THREE.MeshStandardMaterial({ color: 0x22c55e, metalness: 0.45, roughness: 0.38 }),\n      rebarY:       new THREE.MeshStandardMaterial({ color: 0xfacc15, metalness: 0.45, roughness: 0.38 }),\n      studGold:     new THREE.MeshStandardMaterial({ color: 0xf59e0b, metalness: 0.65, roughness: 0.25 }),\n      chanOrange:   new THREE.MeshStandardMaterial({ color: 0xea580c, metalness: 0.55, roughness: 0.34 }),\n      pzRed:        new THREE.MeshStandardMaterial({ color: 0xef4444, transparent: true, opacity: 0.28, side: THREE.DoubleSide }),\n      cftSteel:     new THREE.MeshStandardMaterial({ color: 0x0284c7, metalness: 0.62, roughness: 0.32 }),\n      diaphragmPl:  new THREE.MeshStandardMaterial({ color: 0xfacc15, metalness: 0.55, roughness: 0.30 }),\n      hydroArrow:   new THREE.MeshStandardMaterial({ color: 0xf97316, emissive: 0x9a3412, emissiveIntensity: 0.45, roughness: 0.35 }),\n    };\n    return _mats;\n  }\n\n  function _tag(obj, title, desc, color = '#38bdf8') {\n    if (obj) obj.userData.inspect = { title, desc, color };\n    return obj;\n  }\n\n  function _box(parent, w, h, d, mat, pos, edgeOp = 0.38) {\n    const geo = new THREE.BoxGeometry(Math.max(0.002, w), Math.max(0.002, h), Math.max(0.002, d));\n    const mesh = new THREE.Mesh(geo, mat);\n    if (pos) mesh.position.set(pos[0], pos[1], pos[2]);\n    if (edgeOp > 0) {\n      mesh.add(new THREE.LineSegments(\n        new THREE.EdgesGeometry(geo),\n        new THREE.LineBasicMaterial({ color: 0x0f172a, transparent: true, opacity: edgeOp })\n      ));\n    }\n    parent.add(mesh);\n    return mesh;\n  }\n\n  function _addIBeamZ(parent, xCenter, yTop, lenZ, d, bf, tf, tw, mat, labelTitle) {\n    const g = new THREE.Group();\n    const topF = _box(g, bf, tf, lenZ, mat, [xCenter, yTop - tf / 2, 0]);\n    const botF = _box(g, bf, tf, lenZ, mat, [xCenter, yTop - d + tf / 2, 0]);\n    const web  = _box(g, tw, Math.max(0.01, d - 2 * tf), lenZ, mat, [xCenter, yTop - d / 2, 0]);\n    [topF, botF, web].forEach((m) => _tag(m, labelTitle, `d=${Math.round(d*1000)} bf=${Math.round(bf*1000)} tf=${Math.round(tf*1000)} tw=${Math.round(tw*1000)} mm`, '#38bdf8'));\n    parent.add(g);\n    return g;\n  }\n\n  function _buildCompositeBeam3D(payload) {\n    const M = _M();\n    const root = new THREE.Group();\n    const labels = [];\n    const b = payload.beam || {};\n    const cp = payload.params || {};\n\n    const isDeck = (cp.slab_system || 'COMPOSITE_DECK') === 'COMPOSITE_DECK';\n    const d  = Math.max(0.16, Math.min(0.85, (b.d_mm || 300) / 1000));\n    const bf = Math.max(0.08, Math.min(0.36, (b.bf_mm || 150) / 1000));\n    const tf = Math.max(0.008, Math.min(0.035, (b.tf_mm || 11) / 1000));\n    const tw = Math.max(0.006, Math.min(0.022, (b.tw_mm || 7) / 1000));\n\n    const hr    = isDeck ? Math.max(0.04, Math.min(0.075, (cp.deck_hr_mm || 70) / 1000)) : 0.0;\n    const tTop  = Math.max(0.055, Math.min(0.22, (cp.slab_top_mm || 60) / 1000));\n    const pitch = Math.max(0.20, Math.min(0.38, (cp.deck_pitch_mm || 305) / 1000));\n    const lenZ  = 2.65;\n    const bayX  = Math.max(1.25, Math.min(2.1, ((b.s_left_m || 1.8) + (b.s_right_m || 1.8)) * 0.45));\n\n    // ۱) دو تیر فولادی موازی (تیر انتخابی + تیر مجاور برای دید Cutaway سبک زاگرس)\n    _addIBeamZ(root, -bayX / 2, 0.0, lenZ, d, bf, tf, tw, M.beamBlue, `تیر مختلط ${b.beam_label || ''} (${b.beam_section || ''})`);\n    _addIBeamZ(root, +bayX / 2, 0.0, lenZ, d, bf, tf, tw, M.beamEdge, 'تیر مجاور (تکیه\u200cگاه دوم عرشه)');\n\n    // ۲) ورق عرشه ذوزنقه\u200cای واقعی S.A.P.75-305-915 (اکسترود در امتداد X)\n    const deckW = bayX + bf * 1.15;\n    if (isDeck) {\n      const sh = new THREE.Shape();\n      const nRibs = Math.max(6, Math.floor(lenZ / pitch));\n      const zStart = -0.5 * nRibs * pitch;\n      const thkSheet = 0.004;\n      const ptsTop = [];\n      for (let i = 0; i < nRibs; i++) {\n        const z0 = zStart + i * pitch;\n        ptsTop.push([z0, 0.002]);\n        ptsTop.push([z0 + 0.22 * pitch, 0.002]);\n        ptsTop.push([z0 + 0.34 * pitch, hr]);\n        ptsTop.push([z0 + 0.48 * pitch, hr]);\n        ptsTop.push([z0 + 0.51 * pitch, hr - 0.009]);\n        ptsTop.push([z0 + 0.55 * pitch, hr - 0.009]);\n        ptsTop.push([z0 + 0.58 * pitch, hr]);\n        ptsTop.push([z0 + 0.72 * pitch, hr]);\n        ptsTop.push([z0 + 0.84 * pitch, 0.002]);\n      }\n      ptsTop.push([zStart + nRibs * pitch, 0.002]);\n      sh.moveTo(ptsTop[0][0], ptsTop[0][1]);\n      for (let i = 1; i < ptsTop.length; i++) sh.lineTo(ptsTop[i][0], ptsTop[i][1]);\n      for (let i = ptsTop.length - 1; i >= 0; i--) sh.lineTo(ptsTop[i][0], ptsTop[i][1] + thkSheet);\n      sh.closePath();\n\n      const deckGeo = new THREE.ExtrudeGeometry(sh, { depth: deckW, bevelEnabled: false });\n      // Rotate so shape X (rib direction) -> Z, shape Y -> Y, extrude Z -> X\n      deckGeo.rotateY(-Math.PI / 2);\n      deckGeo.translate(deckW / 2, 0, 0);\n      const deckMesh = new THREE.Mesh(deckGeo, M.deckGalv);\n      deckMesh.add(new THREE.LineSegments(new THREE.EdgesGeometry(deckGeo, 25), new THREE.LineBasicMaterial({ color: 0x334155, transparent: true, opacity: 0.4 })));\n      _tag(deckMesh, `عرشه فولادی S.A.P.${Math.round(hr*1000)}-${Math.round(pitch*1000)}`, `hr=${Math.round(hr*1000)}mm ≤ 75mm | Pitch=${Math.round(pitch*1000)}mm`, '#dbeafe');\n      root.add(deckMesh);\n    }\n\n    // ۳) شبکه میلگرد حرارتی دوطرفه (Ø8@15cm) روی کل دهانه تا در بخش برش\u200cخورده کاملاً نمایان باشد\n    const yMesh = hr + tTop - 0.022;\n    const barR = 0.005;\n    const meshStep = 0.16;\n    for (let z = -lenZ / 2 + 0.12; z <= lenZ / 2 - 0.12; z += meshStep) {\n      const geoX = new THREE.CylinderGeometry(barR, barR, deckW - 0.08, 8);\n      geoX.rotateZ(Math.PI / 2);\n      const mX = new THREE.Mesh(geoX, M.rebarX);\n      mX.position.set(0, yMesh, z);\n      _tag(mX, 'میلگرد حرارتی عرضی Ø8@15cm', 'پوشش بتن ۲۰ میلی\u200cمتر از روی دال', '#22c55e');\n      root.add(mX);\n    }\n    for (let x = -deckW / 2 + 0.10; x <= deckW / 2 - 0.10; x += meshStep) {\n      const geoZ = new THREE.CylinderGeometry(barR, barR, lenZ - 0.10, 8);\n      geoZ.rotateX(Math.PI / 2);\n      const mZ = new THREE.Mesh(geoZ, M.rebarY);\n      mZ.position.set(x, yMesh - barR * 1.8, 0);\n      _tag(mZ, 'میلگرد حرارتی طولی Ø8@15cm', 'شبکه یکپارچه فوقانی دال بتنی', '#facc15');\n      root.add(mZ);\n    }\n\n    // ۴) دال بتنی برش\u200cخورده (Cutaway در سمت چپ برای نمایش هم\u200cزمان بتن، میلگرد و گل\u200cمیخ!)\n    const cutSlabW = deckW * 0.56;\n    const slabBox = _box(root, cutSlabW, tTop, lenZ * 0.96, M.concSlab, [-(deckW - cutSlabW) / 2, hr + tTop / 2, 0], 0.32);\n    _tag(slabBox, `دال بتنی (f'c=${cp.fc_mpa || 25} MPa)`, `ضخامت رویه=${Math.round(tTop*1000)}mm | پهنای مؤثر be=${Math.round(b.b_eff_mm||1200)}mm`, '#94a3b8');\n\n    // ۵) برشگیرها (گل\u200cمیخ کلاهک\u200cدار یا ناودانی UPN واقعی) روی هر دو تیر با گام محاسباتی\n    const spVis = Math.max(0.18, Math.min(0.62, (b.spacing_mm || 305) / 1000));\n    const isChan = (b.connector_type || 'STUD') === 'CHANNEL';\n    const isFixed = (b.pin_status || 'Pinned-Pinned') !== 'Pinned-Pinned';\n    const pzVis = isFixed ? 0.38 : 0.10;\n    const dStud = Math.max(0.014, (cp.stud_diam_mm || 19) / 1000);\n    const hStud = Math.min(hr + tTop - 0.015, Math.max(0.08, (cp.stud_height_mm || 115) / 1000));\n\n    for (const bx of [-bayX / 2, +bayX / 2]) {\n      for (let z = -lenZ / 2 + pzVis + 0.08; z <= lenZ / 2 - pzVis - 0.08; z += spVis) {\n        if (isChan) {\n          const chH = Math.min(hr + tTop - 0.02, 0.10);\n          const chL = Math.max(0.06, Math.min(bf * 0.85, (cp.channel_length_mm || 100) / 1000));\n          const chM = _box(root, chL, chH, 0.045, M.chanOrange, [bx, chH / 2 + 0.002, z], 0.45);\n          _tag(chM, `برشگیر ناودانی ${b.connector_label || 'UNP100'}`, `گام @${b.spacing_mm || 305}mm | Qn=${b.qn_single_kN || 0} kN`, '#fb923c');\n        } else {\n          const offs = (b.studs_per_rib >= 2) ? [-0.032, 0.032] : [0];\n          for (const ox of offs) {\n            const shGeo = new THREE.CylinderGeometry(dStud / 2, dStud / 2, hStud - 0.010, 12);\n            const hdGeo = new THREE.CylinderGeometry(dStud * 0.83, dStud * 0.83, 0.010, 14);\n            const shM = new THREE.Mesh(shGeo, M.studGold);\n            shM.position.set(bx + ox, (hStud - 0.010) / 2 + 0.003, z);\n            const hdM = new THREE.Mesh(hdGeo, M.studGold);\n            hdM.position.set(bx + ox, hStud - 0.002, z);\n            _tag(shM, `گل\u200cمیخ ${b.connector_label || 'Ø19×115'}`, `گام @${b.spacing_mm || 305}mm | Qn=${b.qn_single_kN || 0} kN (Rg=${b.rg||1}, Rp=${b.rp||0.6})`, '#facc15');\n            _tag(hdM, `کلاهک گل\u200cمیخ Ø${Math.round(dStud*1660)}mm`, `پوشش بتن ≥ 15mm (بند ۱۰-۲-۸-۱۰-۸)`, '#facc15');\n            root.add(shM, hdM);\n          }\n        }\n      }\n      // نمایش ناحیه حفاظت\u200cشده در دو انتهای تیر قاب خمشی\n      if (isFixed) {\n        for (const sz of [-1, 1]) {\n          const pzB = _box(root, bf * 1.18, d * 1.08, pzVis, M.pzRed, [bx, -d / 2, sz * (lenZ / 2 - pzVis / 2)], 0.25);\n          _tag(pzB, 'ناحیه حفاظت\u200cشده (Protected Zone)', `طول ${b.protected_zone_end_mm || 500}mm — جوش برشگیر ممنوع (بند ۱۰-۳-۲-۱۷-پ)`, '#ef4444');\n        }\n      }\n    }\n\n    labels.push(\n      { pos: [+bayX / 2, hr + tTop + 0.10, 0], text: `${b.connector_label || 'Ø19×115'} @${b.spacing_mm || 305}mm`, color: '#facc15' },\n      { pos: [-bayX / 2, -d - 0.09, lenZ * 0.35], text: `${b.beam_label || ''} (${b.beam_section || ''})`, color: '#38bdf8' },\n      { pos: [-bayX * 0.15, hr + tTop + 0.08, -lenZ * 0.25], text: `Concrete f'c=${cp.fc_mpa||25}MPa (t=${Math.round(tTop*1000)}mm)`, color: '#cbd5e1' }\n    );\n    if (isFixed) {\n      labels.push({ pos: [-bayX / 2, 0.14, lenZ / 2 - pzVis / 2], text: 'Protected Zone (No Studs)', color: '#f87171' });\n    }\n\n    const box = new THREE.Box3().setFromObject(root);\n    const center = new THREE.Vector3(), size = new THREE.Vector3();\n    box.getCenter(center); box.getSize(size);\n    const maxDim = Math.max(size.x, size.y, size.z, 1.4);\n    return {\n      root, labels,\n      cameraPos: [center.x + maxDim * 0.92, center.y + maxDim * 0.62, center.z + maxDim * 0.95],\n      target: [center.x, center.y, center.z],\n    };\n  }\n\n  function _buildCftColumn3D(c) {\n    const M = _M();\n    const root = new THREE.Group();\n    const labels = [];\n\n    const H = Math.max(0.25, Math.min(1.25, (c.h_mm || 600) / 1000));\n    const B = Math.max(0.25, Math.min(1.00, (c.b_mm || 500) / 1000));\n    const t = Math.max(0.015, Math.min(0.08, (c.t_mm || 30) / 1000));\n    const colLen = Math.max(1.5, Math.min(2.6, (c.pour_height_m || 2.2) * 0.65));\n    const isCirc = (c.shape_kind === 'CIRCULAR');\n\n    if (isCirc) {\n      const rOut = H / 2, rIn = Math.max(0.08, rOut - t);\n      const outGeo = new THREE.CylinderGeometry(rOut, rOut, colLen, 28, 1, true, 0, Math.PI * 1.45);\n      const outM = new THREE.Mesh(outGeo, M.cftSteel);\n      _tag(outM, `جداره فولادی ${c.section_name}`, `D=${c.h_mm}mm t=${c.t_mm}mm (${c.axial_class})`, '#38bdf8');\n      const coreM = new THREE.Mesh(new THREE.CylinderGeometry(rIn, rIn, colLen * 0.92, 24), M.concSolid);\n      coreM.position.y = -colLen * 0.04;\n      _tag(coreM, `هسته بتنی C${c.fc_mpa}`, `φPn=${c.phi_pn_kN} kN`, '#cbd5e1');\n      root.add(outM, coreM);\n    } else {\n      const hc = H - 2 * t, bc = B - 2 * t;\n      // ۳ دیواره کامل + ۱ دیواره جلو برش\u200cخورده (Cutaway) تا هسته بتن و دیافراگم سوراخ\u200cدار دیده شوند!\n      _box(root, B, colLen, t, M.cftSteel, [0, 0, -H / 2 + t / 2]);\n      _box(root, t, colLen, H, M.cftSteel, [-B / 2 + t / 2, 0, 0]);\n      _box(root, t, colLen, H, M.cftSteel, [+B / 2 - t / 2, 0, 0]);\n      _box(root, B, colLen * 0.42, t, M.cftSteel, [0, -colLen * 0.29, +H / 2 - t / 2]);\n\n      const core = _box(root, bc - 0.004, colLen * 0.72, hc - 0.004, M.concSolid, [0, -colLen * 0.14, 0], 0.22);\n      _tag(core, `هسته بتنی C${c.fc_mpa} داخل ستون CFT`, `φPn=${c.phi_pn_kN} kN | EIeff=${c.ei_eff_kNm2} kN·m²`, '#cbd5e1');\n\n      // دیافراگم پیوستگی داخلی سوراخ\u200cدار (بند ۱۰-۳-۵-۷-۴: سوراخ مرکزی بتن\u200cریزی + ۴ سوراخ هواگیری)\n      const dShape = new THREE.Shape();\n      dShape.moveTo(-bc / 2, -hc / 2); dShape.lineTo(bc / 2, -hc / 2);\n      dShape.lineTo(bc / 2, hc / 2);   dShape.lineTo(-bc / 2, hc / 2);\n      dShape.closePath();\n      const holeR = Math.min(bc, hc) * 0.26;\n      const holePath = new THREE.Path();\n      holePath.absarc(0, 0, holeR, 0, Math.PI * 2, true);\n      dShape.holes.push(holePath);\n      const ventR = Math.max(0.012, Math.min(bc, hc) * 0.055);\n      for (const sx of [-1, 1]) for (const sz of [-1, 1]) {\n        const vp = new THREE.Path();\n        vp.absarc(sx * (bc / 2 - ventR * 2.1), sz * (hc / 2 - ventR * 2.1), ventR, 0, Math.PI * 2, true);\n        dShape.holes.push(vp);\n      }\n      const dGeo = new THREE.ExtrudeGeometry(dShape, { depth: 0.024, bevelEnabled: false });\n      dGeo.rotateX(Math.PI / 2);\n      const dMesh = new THREE.Mesh(dGeo, M.diaphragmPl);\n      dMesh.position.y = colLen * 0.26;\n      dMesh.add(new THREE.LineSegments(new THREE.EdgesGeometry(dGeo), new THREE.LineBasicMaterial({ color: 0x0f172a, opacity: 0.45, transparent: true })));\n      _tag(dMesh, 'دیافراگم داخلی سوراخ\u200cدار (بند ۱۰-۳-۵-۷-۴)', `سوراخ مرکزی بتن\u200cریزی Ø${Math.round(holeR*2000)}mm + ۴ سوراخ هواگیری گوشه`, '#facc15');\n      root.add(dMesh);\n    }\n\n    // فلش\u200cهای فشار هیدرواستاتیک بتن تر به جداره\u200cها\n    for (const dy of [-colLen * 0.28, -colLen * 0.04, colLen * 0.14]) {\n      for (const sx of [-1, 1]) {\n        const shaft = _box(root, 0.14, 0.018, 0.018, M.hydroArrow, [sx * (B / 2 + 0.09), dy, 0], 0);\n        const cone = new THREE.Mesh(new THREE.ConeGeometry(0.032, 0.075, 10), M.hydroArrow);\n        cone.rotation.z = sx > 0 ? -Math.PI / 2 : Math.PI / 2;\n        cone.position.set(sx * (B / 2 + 0.18), dy, 0);\n        _tag(shaft, 'فشار هیدرواستاتیک بتن\u200cریزی (۱۰-۲-۸-۱۰-۱۰)', `σ=${c.sigma_max_mpa}/${c.sigma_allow_mpa} MPa | δ=${c.delta_max_mm}/${c.delta_allow_mm} mm | H_max=${c.max_safe_pour_height_m}m`, '#f97316');\n        root.add(cone);\n      }\n    }\n\n    labels.push(\n      { pos: [0, colLen * 0.56, 0], text: `${c.section_name} (C${c.fc_mpa} | ${c.axial_class})`, color: '#7dd3fc' },\n      { pos: [B / 2 + 0.22, colLen * 0.15, 0], text: `σ=${c.sigma_max_mpa}/${c.sigma_allow_mpa}MPa | H_max=${c.max_safe_pour_height_m}m`, color: '#fb923c' },\n      { pos: [0, colLen * 0.30, H / 2 + 0.08], text: 'Perforated Diaphragm (10-3-5-7-4)', color: '#facc15' }\n    );\n\n    const box = new THREE.Box3().setFromObject(root);\n    const center = new THREE.Vector3(), size = new THREE.Vector3();\n    box.getCenter(center); box.getSize(size);\n    const maxDim = Math.max(size.x, size.y, size.z, 1.2);\n    return {\n      root, labels,\n      cameraPos: [center.x + maxDim * 1.05, center.y + maxDim * 0.52, center.z + maxDim * 1.12],\n      target: [center.x, center.y, center.z],\n    };\n  }\n\n  function showBeam(hostId, svgHtml, beamData, paramsData) {\n    if (typeof ThreeViewers !== 'undefined' && typeof ThreeViewers.showCustom3D === 'function') {\n      ThreeViewers.showCustom3D(hostId, svgHtml, _buildCompositeBeam3D, { beam: beamData, params: paramsData });\n    } else {\n      const el = document.getElementById(hostId);\n      if (el) el.innerHTML = svgHtml;\n    }\n  }\n\n  function showCft(hostId, svgHtml, cftData) {\n    if (typeof ThreeViewers !== 'undefined' && typeof ThreeViewers.showCustom3D === 'function') {\n      ThreeViewers.showCustom3D(hostId, svgHtml, _buildCftColumn3D, cftData);\n    } else {\n      const el = document.getElementById(hostId);\n      if (el) el.innerHTML = svgHtml;\n    }\n  }\n\n  return { showBeam, showCft };\n})();\n"
SHEET_COMPOSITE_DXF_V2 = '# -*- coding: utf-8 -*-\n"""\nreports/dxf/sheet_composite_floor.py\nتولید ۲ شیت اجرایی استاندارد A1 اتوکد (مقیاس ۱:۱۰، واحد mm — سبک نقشه\u200cهای اجرایی برج زاگرس، بدون کوچک\u200cترین همپوشانی متن):\n  • شیت S-09A (پروفیل عرشه، تیپ\u200cهای چیدمان برشگیر، دیتیل تیر میانی/کناری و ناحیه حفاظت\u200cشده):\n      ۱) پروفیل دقیق ورق عرشه S.A.P.75-305-915 با شیار سخت\u200cکننده، اندازه\u200cگذاری 120/185/305/915/70 و دایره زوم وصله اورلپ ۵۰mm\n      ۲) تیپ\u200cهای چیدمان برشگیر (TYPE-1, TYPE-2 — خودکار از نتایج پروژه) با شکست تیر، مش Ø8@15cm TOP و اندازه\u200cهای پله\u200cای غیرمتداخل 60/70/130\n      ۳) نحوه استقرار سقف روی تیر میانی در حالت موازی (هم\u200cتراز و با اختلاف ارتفاع)\n      ۴) نحوه استقرار سقف روی تیر کناری در حالت عمود (کنسول Max 30cm، میلگرد تقویتی Ø12@15cm L=1000 و زوم نبشی لبه L130×150)\n      ۵) نمای طولی چیدمان برشگیرها با هاشور ناحیه حفاظت\u200cشده (بند ۱۰-۳-۲-۱۷) و دو تراز اندازه جداگانه (صفر تداخل!) + دایره زوم گل\u200cمیخ Ø19×115\n  • شیت S-09B (ایزومتریک ۳بعدی Cutaway، دیتیل CFT هیدرواستاتیک و جداول Schedule):\n      ۱) ایزومتریک ۳بعدی Cutaway عرشه فولادی + ۲ تیرچه + مش دوطرفه + گل\u200cمیخ/ناودانی (با موتور iso_engine.py)\n      ۲) برش عرضی ستون CFT + دیافراگم داخلی سوراخ\u200cدار (بند ۱۰-۳-۵-۷-۴) + فلش\u200cهای فشار هیدرواستاتیک (۱۰-۲-۸-۱۰-۱۰)\n      ۳) جدول Schedule جامع تیرهای مختلط (به تفکیک مقطع با تعداد قبول/رد و عامل حاکم) + جدول CFT + یادداشت\u200cهای اجرایی\n"""\n\nfrom __future__ import annotations\n\nimport math\nfrom pathlib import Path\nfrom typing import Any, Dict, List, Tuple\n\nfrom core.logger import debug_step, get_logger\nfrom reports.dxf.cad_standards import (\n    A1SheetManager,\n    add_detail_title,\n    add_fillet_weld_symbol,\n    add_leader_callout,\n    add_linear_dim,\n    add_rect_hatch,\n    add_text,\n    create_standard_dxf_doc,\n    draw_cad_table,\n)\nfrom reports.dxf.iso_engine import draw_iso_box, iso_pt\n\n\ndef _rect(space, x: float, y: float, w: float, h: float, layer: str = "S-STEEL-MAIN") -> None:\n    space.add_lwpolyline([(x, y), (x + w, y), (x + w, y + h), (x, y + h)], close=True, dxfattribs={"layer": layer})\n\n\ndef _break_line_v(space, x: float, y0: float, y1: float, layer: str = "S-STEEL-MAIN") -> None:\n    ym = 0.5 * (y0 + y1)\n    pts = [(x, y0), (x, ym - 45.0), (x - 32.0, ym - 15.0), (x + 32.0, ym + 15.0), (x, ym + 45.0), (x, y1)]\n    space.add_lwpolyline(pts, close=False, dxfattribs={"layer": layer})\n\n\ndef _draw_sap75_corrugated_polyline(\n    space,\n    x0: float,\n    y_bot: float,\n    n_ribs: int,\n    pitch: float,\n    hr: float,\n    layer: str = "S-PLATE",\n    with_indent: bool = True,\n) -> float:\n    """ترسیم هندسه دقیق ورق عرشه S.A.P.75-305 با شیار سخت\u200cکننده وسط تاج کنگره."""\n    pts: List[Tuple[float, float]] = [(x0, y_bot)]\n    for i in range(n_ribs):\n        rx = x0 + i * pitch\n        if i == 0:\n            pts.append((rx + 0.16 * pitch, y_bot))\n        else:\n            pts.append((rx + 0.16 * pitch, y_bot))\n        pts.append((rx + 0.28 * pitch, y_bot + hr))\n        if with_indent:\n            pts.append((rx + 0.44 * pitch, y_bot + hr))\n            pts.append((rx + 0.47 * pitch, y_bot + hr - 0.14 * hr))\n            pts.append((rx + 0.53 * pitch, y_bot + hr - 0.14 * hr))\n            pts.append((rx + 0.56 * pitch, y_bot + hr))\n        pts.append((rx + 0.72 * pitch, y_bot + hr))\n        pts.append((rx + 0.84 * pitch, y_bot))\n        pts.append((rx + pitch, y_bot))\n    space.add_lwpolyline(pts, close=False, dxfattribs={"layer": layer})\n    return x0 + n_ribs * pitch\n\n\ndef _draw_sap75_profile_detail(space, x0: float, y0: float, cp: Any) -> None:\n    """دیتیل ۱ (بالا چپ S-09A): پروفیل دقیق ورق عرشه S.A.P.75-305-915 + دایره زوم وصله اورلپ."""\n    hr = max(45.0, float(cp.deck_hr_mm or 70.0))\n    pitch = max(200.0, float(cp.deck_pitch_mm or 305.0))\n    wr = max(50.0, float(cp.deck_wr_mm or 120.0))\n    sc = 2.0\n    p_s = pitch * sc\n    h_s = hr * sc\n\n    x_end = _draw_sap75_corrugated_polyline(space, x0, y0, 3, p_s, h_s, layer="S-PLATE", with_indent=True)\n    # لبه\u200cهای درگیرشونده چپ و راست ورق\n    space.add_lwpolyline([(x0 - 38.0, y0 + 42.0), (x0 - 38.0, y0), (x0, y0)], close=False, dxfattribs={"layer": "S-PLATE"})\n    space.add_lwpolyline([(x_end, y0), (x_end + 38.0, y0), (x_end + 38.0, y0 + 52.0), (x_end + 18.0, y0 + 52.0)], close=False, dxfattribs={"layer": "S-PLATE"})\n\n    # اندازه\u200cهای تمیز بدون هیچ همپوشانی در ترازهای مختلف!\n    add_linear_dim(space, (x0 + 0.28 * p_s, y0 + h_s), (x0 + 0.72 * p_s, y0 + h_s), distance=110.0, angle=0.0, dimstyle="DIM_1_10", override_text=f"{wr:.0f}")\n    add_linear_dim(space, (x0 + p_s + 0.84 * p_s, y0), (x0 + 2 * p_s + 0.16 * p_s, y0), distance=-100.0, angle=0.0, dimstyle="DIM_1_10", override_text=f"{pitch - wr:.0f}")\n    add_linear_dim(space, (x0 + 0.5 * p_s, y0), (x0 + 1.5 * p_s, y0), distance=-220.0, angle=0.0, dimstyle="DIM_1_10", override_text=f"{pitch:.0f}")\n    add_linear_dim(space, (x0, y0), (x_end, y0), distance=-340.0, angle=0.0, dimstyle="DIM_1_10", override_text=f"{3*pitch:.0f}")\n    add_linear_dim(space, (x_end + 45.0, y0), (x_end + 45.0, y0 + h_s), distance=130.0, angle=90.0, dimstyle="DIM_1_10", override_text=f"{hr:.0f}")\n\n    # دایره زوم قفل جانبی ورق\u200cها (Interlock Detail)\n    zx, zy = x_end + 520.0, y0 + 110.0\n    space.add_circle((zx, zy), radius=190.0, dxfattribs={"layer": "S-WELD-DIM"})\n    space.add_line((x_end + 30.0, y0 + 30.0), (zx - 175.0, zy - 75.0), dxfattribs={"layer": "S-WELD-DIM"})\n    space.add_lwpolyline([(zx - 120.0, zy - 40.0), (zx - 18.0, zy - 40.0), (zx - 18.0, zy + 75.0), (zx + 18.0, zy + 75.0), (zx + 18.0, zy - 40.0), (zx + 120.0, zy - 40.0)], close=False, dxfattribs={"layer": "S-PLATE"})\n    add_text(space, "SIDE LAP INTERLOCK (MIN 50mm OVERLAP ON BEAM)", zx, zy - 240.0, 22.0, layer="S-TEXT-NOTE", center=True)\n\n    add_detail_title(\n        space, f"S.A.P.75-{pitch:.0f}-{3*pitch:.0f} STEEL DECK PROFILE (THK >= 0.8mm)",\n        "N.T.S.", 0.5 * (x0 + x_end), y0 - 470.0, 1850.0, title_h=30.0,\n    )\n\n\ndef _draw_stud_arrangement_type(\n    space,\n    x0: float,\n    y_tos: float,\n    type_title: str,\n    sections_label: str,\n    cp: Any,\n    studs_per_rib: int = 1,\n    spacing_mm: float = 305.0,\n) -> None:\n    """دیتیل ۲ (بالا راست S-09A): تیپ چیدمان گل\u200cمیخ سبک زاگرس (TYPE-1 / TYPE-2) با اندازه\u200cهای پله\u200cای غیرمتداخل."""\n    has_deck = (str(cp.slab_system).upper() == "COMPOSITE_DECK")\n    t_top = max(55.0, float(cp.slab_top_mm or 60.0))\n    hr = float(cp.deck_hr_mm or 70.0) if has_deck else 0.0\n    t_tot = t_top + hr\n    pitch = max(200.0, float(cp.deck_pitch_mm or 305.0))\n    sc = 1.65\n    p_s = pitch * sc\n    h_s = hr * sc\n    tt_s = t_top * sc\n    tot_s = t_tot * sc\n    n_ribs = 6\n    span_w = n_ribs * p_s\n    d_beam = 310.0\n\n    # ۱) تیر فولادی با خطوط شکست چپ و راست\n    _rect(space, x0 - 90.0, y_tos - d_beam, span_w + 180.0, d_beam, "S-STEEL-MAIN")\n    space.add_line((x0 - 90.0, y_tos - 22.0), (x0 + span_w + 90.0, y_tos - 22.0), dxfattribs={"layer": "S-STEEL-MAIN"})\n    space.add_line((x0 - 90.0, y_tos - d_beam + 22.0), (x0 + span_w + 90.0, y_tos - d_beam + 22.0), dxfattribs={"layer": "S-STEEL-MAIN"})\n    _break_line_v(space, x0 - 90.0, y_tos - d_beam - 45.0, y_tos + 45.0)\n    _break_line_v(space, x0 + span_w + 90.0, y_tos - d_beam - 45.0, y_tos + 45.0)\n\n    # ۲) ورق عرشه + دال بتنی + مش Ø8@15cm TOP\n    if has_deck:\n        _draw_sap75_corrugated_polyline(space, x0, y_tos, n_ribs, p_s, h_s, layer="S-PLATE", with_indent=True)\n    else:\n        space.add_line((x0, y_tos), (x0 + span_w, y_tos), dxfattribs={"layer": "S-PLATE"})\n    y_top = y_tos + tot_s\n    space.add_line((x0, y_top), (x0 + span_w, y_top), dxfattribs={"layer": "S-STEEL-MAIN"})\n    space.add_line((x0, y_tos), (x0, y_top), dxfattribs={"layer": "S-WELD-DIM"})\n    space.add_line((x0 + span_w, y_tos), (x0 + span_w, y_top), dxfattribs={"layer": "S-WELD-DIM"})\n    add_rect_hatch(space, x0, y_tos + h_s, span_w, tt_s, pattern="AR-CONC", scale=3.2, layer="S-HATCH-CONC", color=8)\n\n    # مش آرماتور حرارتی در پوشش 20mm\n    cov_s = 20.0 * sc\n    y_mesh = y_top - cov_s\n    space.add_line((x0 + 20.0, y_mesh), (x0 + span_w - 20.0, y_mesh), dxfattribs={"layer": "S-BOLT"})\n    mx = x0 + 80.0\n    while mx < x0 + span_w - 40.0:\n        space.add_circle((mx, y_mesh - 9.0), radius=6.0, dxfattribs={"layer": "S-BOLT"})\n        mx += 160.0\n\n    # ۳) ترسیم برشگیرها (گل\u200cمیخ تکی یا جفتی یا ناودانی) داخل شیارهای عرشه\n    is_chan = (str(cp.connector_type).upper() == "CHANNEL")\n    d_st = float(cp.stud_diam_mm or 19.0) * sc\n    h_st = min(tot_s - 15.0 * sc, float(cp.stud_height_mm or 115.0) * sc)\n    for i in range(n_ribs):\n        cx = x0 + i * p_s + 0.08 * p_s\n        if cx < x0 + 35.0:\n            cx = x0 + i * p_s + 0.92 * p_s\n        if is_chan:\n            _rect(space, cx - 22.0, y_tos, 44.0, min(tot_s - 20.0 * sc, 95.0 * sc), "S-BOLT")\n        else:\n            # TYPE-2 شبیه زاگرس: یکی در میان دوتایی و یکی تکی (یا دو عدد در هر کنگره)\n            cnt_here = 2 if (studs_per_rib >= 2 and i % 2 == 0) else 1\n            offs = (-18.0, 18.0) if cnt_here == 2 else (0.0,)\n            for ox in offs:\n                _rect(space, cx + ox - d_st / 2.0, y_tos, d_st, max(32.0, h_st - 10.0 * sc), "S-BOLT")\n                _rect(space, cx + ox - 0.85 * d_st, y_tos + max(32.0, h_st - 10.0 * sc), 1.7 * d_st, 10.0 * sc, "S-BOLT")\n\n    # ۴) برچسب\u200cها و اندازه\u200cگذاری پله\u200cای تمیز سمت راست (صفر همپوشانی!)\n    stud_txt = (f"CHANNEL {cp.channel_profile} @{spacing_mm:.0f}mm" if is_chan\n                else (f"2x STUD D{cp.stud_diam_mm:.0f} @{spacing_mm:.0f}mm" if studs_per_rib >= 2 else f"STUD D{cp.stud_diam_mm:.0f} @{spacing_mm:.0f}mm"))\n    add_leader_callout(space, (x0 + 1.0 * p_s, y_tos + h_st), (x0 + 1.3 * p_s, y_top + 190.0), 540.0, stud_txt, text_h=22.0)\n    add_leader_callout(space, (x0 + 3.6 * p_s, y_mesh), (x0 + 4.1 * p_s, y_top + 190.0), 540.0, "MESH D8@150mm TOP (COV=20mm)", text_h=22.0)\n\n    # تراز اول سمت راست (نزدیک\u200cتر): ضخامت رویه و ارتفاع کنگره جدا از هم؛ تراز دوم (دورتر): ضخامت کل\n    if has_deck:\n        add_linear_dim(space, (x0 + span_w, y_tos + h_s), (x0 + span_w, y_top), distance=130.0, angle=90.0, dimstyle="DIM_1_10", override_text=f"{t_top:.0f}")\n        add_linear_dim(space, (x0 + span_w, y_tos), (x0 + span_w, y_tos + h_s), distance=130.0, angle=90.0, dimstyle="DIM_1_10", override_text=f"{hr:.0f}")\n        add_linear_dim(space, (x0 + span_w, y_tos), (x0 + span_w, y_top), distance=290.0, angle=90.0, dimstyle="DIM_1_10", override_text=f"{t_tot:.0f}")\n    else:\n        add_linear_dim(space, (x0 + span_w, y_tos), (x0 + span_w, y_top), distance=160.0, angle=90.0, dimstyle="DIM_1_10", override_text=f"t={t_tot:.0f}")\n\n    add_detail_title(\n        space, f"{type_title}  ({sections_label})",\n        "N.T.S.", x0 + span_w * 0.5, y_tos - d_beam - 120.0, 1500.0, title_h=30.0,\n    )\n\n\ndef _draw_interior_and_edge_support_details(space, x_left: float, x_right: float, y_tos: float, cp: Any) -> None:\n    """دیتیل ۳ و ۴ (ردیف میانی S-09A): استقرار سقف روی تیر میانی (موازی) و تیر کناری (عمود با کنسول Max 300mm)."""\n    has_deck = (str(cp.slab_system).upper() == "COMPOSITE_DECK")\n    t_top = max(55.0, float(cp.slab_top_mm or 60.0))\n    hr = float(cp.deck_hr_mm or 70.0) if has_deck else 0.0\n    t_tot = t_top + hr\n    sc = 1.60\n    h_s, tt_s, tot_s = hr * sc, t_top * sc, t_tot * sc\n    p_s = 305.0 * sc\n\n    # --- دیتیل ۳: استقرار روی تیر میانی در حالت موازی (سبک image_e294de.png) ---\n    w_mid = 5 * p_s\n    xc_m = x_left + w_mid * 0.5\n    # مقطع تیر اصلی I وسط + دو تیرچه چپ/راست با اختلاف عمق\n    _rect(space, xc_m - 120.0, y_tos - 22.0, 240.0, 22.0, "S-STEEL-COL")\n    _rect(space, xc_m - 14.0, y_tos - 380.0, 28.0, 358.0, "S-STEEL-COL")\n    _rect(space, xc_m - 120.0, y_tos - 402.0, 240.0, 22.0, "S-STEEL-COL")\n    _rect(space, x_left, y_tos - 290.0, w_mid * 0.5 - 120.0, 290.0, "S-STEEL-MAIN")\n    _rect(space, xc_m + 120.0, y_tos - 220.0, w_mid * 0.5 - 120.0, 220.0, "S-STEEL-MAIN")\n    if has_deck:\n        _draw_sap75_corrugated_polyline(space, x_left, y_tos, 5, p_s, h_s, layer="S-PLATE", with_indent=False)\n    y_top = y_tos + tot_s\n    space.add_line((x_left, y_top), (x_left + w_mid, y_top), dxfattribs={"layer": "S-STEEL-MAIN"})\n    add_rect_hatch(space, x_left, y_tos + h_s, w_mid, tt_s, pattern="AR-CONC", scale=3.2, layer="S-HATCH-CONC", color=8)\n    space.add_line((x_left + 15.0, y_top - 32.0), (x_left + w_mid - 15.0, y_top - 32.0), dxfattribs={"layer": "S-BOLT"})\n    # گل\u200cمیخ مرکزی روی تیر میانی + کنگره\u200cهای طرفین\n    for gx in (x_left + 0.5 * p_s, x_left + 1.5 * p_s, xc_m, x_left + 3.5 * p_s, x_left + 4.5 * p_s):\n        _rect(space, gx - 11.0, y_tos, 22.0, tot_s - 28.0, "S-BOLT")\n        _rect(space, gx - 20.0, y_tos + tot_s - 28.0, 40.0, 12.0, "S-BOLT")\n    add_linear_dim(space, (x_left + 3.5 * p_s, y_top), (x_left + 4.5 * p_s, y_top), distance=120.0, angle=0.0, dimstyle="DIM_1_10", override_text="305")\n    add_leader_callout(space, (x_left + 1.2 * p_s, y_top - 32.0), (x_left + 0.8 * p_s, y_top + 170.0), 480.0, "D8@150mm TOP MESH", text_h=22.0)\n    add_detail_title(space, "INTERIOR BEAM SUPPORT (PARALLEL DECK — FLUSH / STEPPED)", "N.T.S.", xc_m, y_tos - 500.0, 1850.0, title_h=28.0)\n\n    # --- دیتیل ۴: استقرار روی تیر کناری در حالت عمود + کنسول Max 300mm + نبشی لبه L130x150 ---\n    w_edge = 1750.0\n    xb1 = x_right + 320.0\n    xb2 = x_right + w_edge - 160.0\n    for bx in (xb1, xb2):\n        _rect(space, bx - 90.0, y_tos - 22.0, 180.0, 22.0, "S-STEEL-COL")\n        _rect(space, bx - 12.0, y_tos - 330.0, 24.0, 308.0, "S-STEEL-COL")\n        _rect(space, bx - 90.0, y_tos - 352.0, 180.0, 22.0, "S-STEEL-COL")\n    _rect(space, x_right, y_tos, w_edge, tot_s, "S-PLATE")\n    add_rect_hatch(space, x_right, y_tos, w_edge, tot_s, pattern="AR-CONC", scale=3.2, layer="S-HATCH-CONC", color=8)\n    # نبشی فلاشینگ لبه در دو طرف + میلگرد تقویتی منفی Ø12@150 L=1000\n    space.add_lwpolyline([(x_right, y_top), (x_right, y_tos), (x_right + 120.0, y_tos)], close=False, dxfattribs={"layer": "S-WELD-DIM"})\n    space.add_line((x_right + 25.0, y_top - 30.0), (x_right + 920.0, y_top - 30.0), dxfattribs={"layer": "S-WELD-DIM"})\n    for bx in (xb1, xb2):\n        _rect(space, bx - 11.0, y_tos, 22.0, tot_s - 28.0, "S-BOLT")\n        _rect(space, bx - 20.0, y_tos + tot_s - 28.0, 40.0, 12.0, "S-BOLT")\n    add_linear_dim(space, (x_right, y_tos), (xb1, y_tos), distance=-140.0, angle=0.0, dimstyle="DIM_1_10", override_text="MAX 300mm")\n    add_leader_callout(space, (x_right + 260.0, y_top - 30.0), (x_right + 140.0, y_top + 170.0), 580.0, "D12@150mm ADD. L=1000mm TOP", text_h=22.0)\n    add_leader_callout(space, (x_right + 950.0, y_top - 30.0), (x_right + 1120.0, y_top + 170.0), 460.0, "D8@150mm TOP MESH", text_h=22.0)\n\n    # دایره زوم نبشی لبه (Pour-Stop Flashing Angle)\n    ex, ey = x_right + w_edge + 360.0, y_tos + 80.0\n    space.add_circle((ex, ey), radius=185.0, dxfattribs={"layer": "S-WELD-DIM"})\n    space.add_line((x_right + w_edge, y_tos + 40.0), (ex - 180.0, ey - 20.0), dxfattribs={"layer": "S-WELD-DIM"})\n    space.add_lwpolyline([(ex - 85.0, ey - 75.0), (ex + 75.0, ey - 75.0), (ex + 75.0, ey + 95.0)], close=False, dxfattribs={"layer": "S-PLATE"})\n    add_text(space, f"POUR-STOP L{t_tot:.0f}x150x2", ex, ey - 235.0, 22.0, layer="S-TEXT-NOTE", center=True)\n    add_detail_title(space, "EDGE / CANTILEVER BEAM SUPPORT (PERPENDICULAR DECK)", "N.T.S.", x_right + w_edge * 0.5, y_tos - 500.0, 1850.0, title_h=28.0)\n\n\ndef _draw_longitudinal_pz_and_stud_zoom(space, x0: float, y_tos: float, cp: Any) -> None:\n    """دیتیل ۵ و ۶ (پایین S-09A): نمای طولی ناحیه حفاظت\u200cشده با ۲ تراز اندازه غیرمتداخل + دایره زوم گل\u200cمیخ."""\n    col_w = 240.0\n    l_span = 2900.0\n    d_b = 340.0\n    tf_b = 22.0\n    pz_len = 520.0\n    slab_h = 190.0\n\n    # ستون\u200cها و تیر و دال\n    _rect(space, x0, y_tos - d_b - 220.0, col_w, d_b + slab_h + 380.0, "S-STEEL-COL")\n    _rect(space, x0 + col_w + l_span, y_tos - d_b - 220.0, col_w, d_b + slab_h + 380.0, "S-STEEL-COL")\n    bx0 = x0 + col_w\n    _rect(space, bx0, y_tos - d_b, l_span, d_b, "S-STEEL-MAIN")\n    space.add_line((bx0, y_tos - tf_b), (bx0 + l_span, y_tos - tf_b), dxfattribs={"layer": "S-STEEL-MAIN"})\n    space.add_line((bx0, y_tos - d_b + tf_b), (bx0 + l_span, y_tos - d_b + tf_b), dxfattribs={"layer": "S-STEEL-MAIN"})\n    _rect(space, bx0, y_tos, l_span, slab_h, "S-PLATE")\n    add_rect_hatch(space, bx0, y_tos + 75.0, l_span, slab_h - 75.0, pattern="AR-CONC", scale=3.5, layer="S-HATCH-CONC", color=8)\n\n    # ناحیه حفاظت\u200cشده دو انتها + درز ۲۵mm جداسازی دال از ستون (بند ۱۰-۳-۷-۱-پ)\n    for x_pz in (bx0, bx0 + l_span - pz_len):\n        add_rect_hatch(space, x_pz, y_tos - d_b, pz_len, d_b, pattern="ANSI31", scale=9.0, layer="S-WELD-DIM", color=1)\n        x_lim = x_pz + (pz_len if x_pz == bx0 else 0.0)\n        space.add_line((x_lim, y_tos - d_b - 55.0), (x_lim, y_tos + slab_h + 210.0), dxfattribs={"layer": "S-CENTER"})\n\n    # برشگیرها فقط در محدوده میانی\n    x_s = bx0 + pz_len + 120.0\n    x_e = bx0 + l_span - pz_len - 120.0\n    n_vis = 8\n    step_v = (x_e - x_s) / max(1, n_vis - 1)\n    for k in range(n_vis):\n        sx = x_s + k * step_v\n        if str(cp.connector_type).upper() == "CHANNEL":\n            _rect(space, sx - 24.0, y_tos, 48.0, 125.0, "S-BOLT")\n        else:\n            _rect(space, sx - 11.0, y_tos, 22.0, 125.0, "S-BOLT")\n            _rect(space, sx - 19.0, y_tos + 125.0, 38.0, 14.0, "S-BOLT")\n\n    # ۲ تراز کاملاً مجزا برای اندازه\u200cها => صفر تداخل!\n    add_linear_dim(space, (bx0, y_tos + slab_h), (bx0 + pz_len, y_tos + slab_h), distance=120.0, angle=0.0, dimstyle="DIM_1_10", override_text="PROTECTED ZONE")\n    add_linear_dim(space, (x_s + 2 * step_v, y_tos + slab_h), (x_s + 3 * step_v, y_tos + slab_h), distance=120.0, angle=0.0, dimstyle="DIM_1_10", override_text="@ s (SCHEDULE)")\n    add_linear_dim(space, (bx0 + l_span - pz_len, y_tos + slab_h), (bx0 + l_span, y_tos + slab_h), distance=120.0, angle=0.0, dimstyle="DIM_1_10", override_text="PROTECTED ZONE")\n    add_leader_callout(\n        space, (bx0 + 0.5 * pz_len, y_tos - 0.35 * d_b), (bx0 + 380.0, y_tos - d_b - 150.0), 1150.0,\n        "NO SHEAR STUDS IN PROTECTED ZONE (10-3-2-17) | 25mm SLAB ISOLATION GAP AT COLUMN (10-3-7-1)", text_h=22.0,\n    )\n    add_detail_title(space, "LONGITUDINAL SHEAR CONNECTOR LAYOUT & PROTECTED ZONE", "N.T.S.", bx0 + l_span * 0.5, y_tos - d_b - 280.0, 2100.0, title_h=30.0)\n\n    # --- دیتیل ۶: دایره زوم گل\u200cمیخ کلاهک\u200cدار (سبک image_e294fd.png) یا ناودانی ---\n    zx = x0 + 2 * col_w + l_span + 1050.0\n    zy = y_tos - 60.0\n    space.add_circle((zx, zy), radius=420.0, dxfattribs={"layer": "S-WELD-DIM"})\n    if str(cp.connector_type).upper() == "CHANNEL":\n        _rect(space, zx - 110.0, zy - 190.0, 220.0, 380.0, "S-BOLT")\n        add_fillet_weld_symbol(space, (zx - 110.0, zy - 190.0), dir_x=-1.0, dir_y=1.0, aw_mm=6.0, scale=1.0)\n        add_text(space, f"{cp.channel_profile} L={cp.channel_length_mm:.0f}mm", zx, zy - 470.0, 26.0, layer="S-TEXT-TITLE", center=True)\n    else:\n        ds = float(cp.stud_diam_mm or 19.0)\n        hs = float(cp.stud_height_mm or 115.0)\n        dh = round(ds * 1.67, 1)\n        th_hd = 9.5\n        sc_z = 4.2\n        _rect(space, zx - 0.5 * ds * sc_z, zy - 0.5 * hs * sc_z, ds * sc_z, (hs - th_hd) * sc_z, "S-BOLT")\n        _rect(space, zx - 0.5 * dh * sc_z, zy + (0.5 * hs - th_hd) * sc_z, dh * sc_z, th_hd * sc_z, "S-BOLT")\n        add_linear_dim(space, (zx - 0.5 * ds * sc_z, zy - 0.5 * hs * sc_z), (zx + 0.5 * ds * sc_z, zy - 0.5 * hs * sc_z), distance=-90.0, angle=0.0, dimstyle="DIM_1_10", override_text=f"D{ds:.0f}mm")\n        add_linear_dim(space, (zx - 0.5 * dh * sc_z, zy + 0.5 * hs * sc_z), (zx + 0.5 * dh * sc_z, zy + 0.5 * hs * sc_z), distance=90.0, angle=0.0, dimstyle="DIM_1_10", override_text=f"{dh:.1f}mm")\n        add_linear_dim(space, (zx - 0.5 * dh * sc_z, zy - 0.5 * hs * sc_z), (zx - 0.5 * dh * sc_z, zy + 0.5 * hs * sc_z), distance=-115.0, angle=90.0, dimstyle="DIM_1_10", override_text=f"{hs:.0f}mm")\n        add_linear_dim(space, (zx + 0.5 * dh * sc_z, zy + (0.5 * hs - th_hd) * sc_z), (zx + 0.5 * dh * sc_z, zy + 0.5 * hs * sc_z), distance=95.0, angle=90.0, dimstyle="DIM_1_10", override_text=f"{th_hd:.1f}")\n        add_text(space, f"HEADED SHEAR STUD DETAIL (Fu={cp.stud_fu_mpa:.0f} MPa)", zx, zy - 470.0, 26.0, layer="S-TEXT-TITLE", center=True)\n\n\ndef _draw_iso_composite_cutaway(space, ox: float, oy: float, cp: Any) -> None:\n    """دیتیل ۱ شیت S-09B: ایزومتریک ۳بعدی Cutaway عرشه فولادی + ۲ تیرچه + مش دوطرفه + گل\u200cمیخ\u200cها (سبک image_e294fd.png)."""\n    has_deck = (str(cp.slab_system).upper() == "COMPOSITE_DECK")\n    t_top = max(55.0, float(cp.slab_top_mm or 60.0))\n    hr = float(cp.deck_hr_mm or 70.0) if has_deck else 0.0\n    pitch = max(200.0, float(cp.deck_pitch_mm or 305.0))\n    bay_x = 1550.0\n    len_y = 2150.0\n    d_b, bf_b, tf_b, tw_b = 340.0, 170.0, 18.0, 12.0\n\n    # ۱) دو تیر فولادی موازی (در امتداد Y ایزومتریک)\n    for bx in (0.0, bay_x):\n        draw_iso_box(space, bx - bf_b / 2, 0.0, -d_b, bf_b, len_y, tf_b, ox, oy, "S-STEEL-MAIN")\n        draw_iso_box(space, bx - tw_b / 2, 0.0, -d_b + tf_b, tw_b, len_y, d_b - 2 * tf_b, ox, oy, "S-STEEL-MAIN")\n        draw_iso_box(space, bx - bf_b / 2, 0.0, -tf_b, bf_b, len_y, tf_b, ox, oy, "S-STEEL-MAIN")\n\n    # ۲) کنگره\u200cهای عرشه فولادی در امتداد X\n    if has_deck:\n        n_r = 6\n        ps = len_y / n_r\n        for k in range(n_r):\n            yk = k * ps\n            # خط کنگره در لبه جلو (x=bay_x+bf/2) و لبه عقب (x=-bf/2)\n            for xx in (-bf_b / 2, bay_x + bf_b / 2):\n                p_list = [\n                    iso_pt(xx, yk, 0.0, ox, oy),\n                    iso_pt(xx, yk + 0.25 * ps, 0.0, ox, oy),\n                    iso_pt(xx, yk + 0.38 * ps, hr, ox, oy),\n                    iso_pt(xx, yk + 0.72 * ps, hr, ox, oy),\n                    iso_pt(xx, yk + 0.85 * ps, 0.0, ox, oy),\n                    iso_pt(xx, yk + ps, 0.0, ox, oy),\n                ]\n                space.add_lwpolyline(p_list, close=False, dxfattribs={"layer": "S-PLATE"})\n            # خطوط یال بالایی کنگره\u200cها بین دو تیر\n            for dy_r in (0.38 * ps, 0.72 * ps):\n                space.add_line(iso_pt(-bf_b / 2, yk + dy_r, hr, ox, oy), iso_pt(bay_x + bf_b / 2, yk + dy_r, hr, ox, oy), dxfattribs={"layer": "S-PLATE"})\n\n    # ۳) دال بتنی برش\u200cخورده (نیمه چپ دال کامل + نیمه راست باز برای دیدن شبکه میلگرد و گل\u200cمیخ\u200cها)\n    z_top = hr + t_top\n    cut_x = bay_x * 0.52\n    draw_iso_box(space, -bf_b / 2, 0.0, hr, cut_x + bf_b / 2, len_y, t_top, ox, oy, "S-HATCH-CONC")\n\n    # ۴) شبکه میلگرد حرارتی Ø8@15cm در بخش برش\u200cخورده سمت راست\n    z_mesh = z_top - 22.0\n    for yy in range(180, int(len_y - 120), 210):\n        space.add_line(iso_pt(cut_x, float(yy), z_mesh, ox, oy), iso_pt(bay_x + bf_b / 2, float(yy), z_mesh, ox, oy), dxfattribs={"layer": "S-BOLT"})\n    for xx in range(int(cut_x + 120), int(bay_x + bf_b / 2 - 60), 190):\n        space.add_line(iso_pt(float(xx), 80.0, z_mesh - 6.0, ox, oy), iso_pt(float(xx), len_y - 80.0, z_mesh - 6.0, ox, oy), dxfattribs={"layer": "S-WELD-DIM"})\n\n    # ۵) گل\u200cمیخ\u200cها روی تیر جلویی (x = bay_x)\n    for k in range(6):\n        ys = (k + 0.12) * (len_y / 6.0)\n        draw_iso_box(space, bay_x - 14.0, ys - 14.0, 0.0, 28.0, 28.0, hr + t_top - 20.0, ox, oy, "S-BOLT")\n\n    # برچسب\u200cهای تمیز ایزومتریک\n    p_stud_lbl = iso_pt(bay_x, len_y * 0.65, hr + t_top - 25.0, ox, oy)\n    add_leader_callout(space, p_stud_lbl, (p_stud_lbl[0] + 240.0, p_stud_lbl[1] + 200.0), 660.0, f"STUD D{cp.stud_diam_mm:.0f}x{cp.stud_height_mm:.0f}mm (SEC 10-2-8-10-8)", text_h=24.0)\n    p_mesh_lbl = iso_pt(bay_x * 0.80, len_y * 0.85, z_mesh, ox, oy)\n    add_leader_callout(space, p_mesh_lbl, (p_mesh_lbl[0] + 180.0, p_mesh_lbl[1] + 280.0), 560.0, "TEMP. MESH D8@150mm BOTH WAYS", text_h=24.0)\n    p_deck_lbl = iso_pt(bay_x + bf_b / 2, len_y * 0.25, hr * 0.5, ox, oy)\n    add_leader_callout(space, p_deck_lbl, (p_deck_lbl[0] + 320.0, p_deck_lbl[1] - 120.0), 560.0, f"S.A.P.75-{pitch:.0f}-{3*pitch:.0f} DECK", text_h=24.0)\n\n    add_detail_title(space, "3D ISOMETRIC CUTAWAY VIEW — COMPOSITE STEEL DECK FLOOR", "N.T.S.", ox + 650.0, oy - 780.0, 2250.0, title_h=32.0)\n\n\ndef _draw_cft_diaphragm_and_hydro_detail(space, xc: float, yc: float, gov_cft: Any) -> None:\n    """دیتیل ۲ شیت S-09B: برش عرضی ستون CFT + دیافراگم داخلی سوراخ\u200cدار (بند ۱۰-۳-۵-۷-۴) + فشار هیدرواستاتیک."""\n    b_vis, h_vis, t_vis = 860.0, 960.0, 68.0\n    _rect(space, xc - b_vis / 2.0, yc - h_vis / 2.0, b_vis, h_vis, "S-STEEL-COL")\n    _rect(space, xc - b_vis / 2.0 + t_vis, yc - h_vis / 2.0 + t_vis, b_vis - 2.0 * t_vis, h_vis - 2.0 * t_vis, "S-STEEL-MAIN")\n    add_rect_hatch(\n        space, xc - b_vis / 2.0 + t_vis, yc - h_vis / 2.0 + t_vis,\n        b_vis - 2.0 * t_vis, h_vis - 2.0 * t_vis, pattern="AR-CONC", scale=4.0, layer="S-HATCH-CONC", color=8,\n    )\n    # سوراخ مرکزی بتن\u200cریزی دیافراگم داخلی (بند ۱۰-۳-۵-۷-۴) + ۴ سوراخ هواگیری گوشه\n    r_pour = 175.0\n    space.add_circle((xc, yc), radius=r_pour, dxfattribs={"layer": "S-BOLT"})\n    for sx in (-1.0, 1.0):\n        for sy in (-1.0, 1.0):\n            space.add_circle((xc + sx * (b_vis / 2.0 - t_vis - 85.0), yc + sy * (h_vis / 2.0 - t_vis - 85.0)), radius=32.0, dxfattribs={"layer": "S-BOLT"})\n\n    # فلش\u200cهای فشار هیدرواستاتیک بتن تر به دیواره\u200cها\n    for dy in (-230.0, 0.0, 230.0):\n        space.add_line((xc - b_vis / 2.0 + t_vis + 140.0, yc + dy), (xc - b_vis / 2.0 + t_vis + 15.0, yc + dy), dxfattribs={"layer": "S-WELD-DIM"})\n        space.add_line((xc + b_vis / 2.0 - t_vis - 140.0, yc + dy), (xc + b_vis / 2.0 - t_vis - 15.0, yc + dy), dxfattribs={"layer": "S-WELD-DIM"})\n\n    sec_txt = gov_cft.section_name if gov_cft is not None else "CFT BOX COLUMN"\n    h_max_txt = f"H_pour,max={gov_cft.max_safe_pour_height_m:.2f}m" if gov_cft is not None else "CHECK 10-2-8-10-10"\n    add_leader_callout(space, (xc + r_pour * 0.7, yc + r_pour * 0.7), (xc + b_vis / 2.0 + 180.0, yc + 340.0), 680.0, "CENTRAL POURING HOLE D200mm (10-3-5-7-4)", text_h=22.0)\n    add_leader_callout(space, (xc + b_vis / 2.0 - t_vis - 85.0, yc - h_vis / 2.0 + t_vis + 85.0), (xc + b_vis / 2.0 + 180.0, yc - 260.0), 680.0, f"4x AIR VENT HOLES D25 | {sec_txt} ({h_max_txt})", text_h=22.0)\n    add_detail_title(space, "CFT INTERNAL PERFORATED DIAPHRAGM & HYDROSTATIC CHECK", "SEC 10-3-5-7-4 / 10-2-8-10-10", xc, yc - h_vis / 2.0 - 210.0, 1450.0, title_h=30.0)\n\n\ndef build_composite_floor_dxf_sheets(\n    mgr: A1SheetManager,\n    report: Any,\n    sheet_code_prefix: str = "S-09",\n) -> int:\n    """ترسیم ۲ شیت کامل اجرایی A1 برای سقف مختلط (S-09A و S-09B) با استاندارد برج زاگرس."""\n    if report is None:\n        return 0\n    cp = report.params\n    beams = list(getattr(report, "beams", None) or [])\n    cfts = list(getattr(report, "cft_columns", None) or [])\n    if not beams and not cfts:\n        return 0\n\n    # ==========================================================================\n    # شیت ۱ (S-09A): پروفیل عرشه، تیپ\u200cهای برشگیر، تیر میانی/کناری و ناحیه حفاظت\u200cشده\n    # ==========================================================================\n    a1 = mgr.add_sheet("COMPOSITE DECK PROFILE, SHEAR STUD TYPES & FRAMING DETAILS", f"{sheet_code_prefix}A", "1:10")\n    msp = mgr.msp\n    x1, x2 = a1["x_min"], a1["x_max"]\n    y1, y2 = a1["y_min"], a1["y_max"]\n\n    # ۱) پروفیل عرشه S.A.P.75 (بالا چپ)\n    _draw_sap75_profile_detail(msp, x1 + 260.0, y2 - 740.0, cp)\n\n    # ۲) دو تیپ چیدمان برشگیر (بالا راست — TYPE-1 و TYPE-2 سبک زاگرس)\n    # استخراج لیست مقاطع برای TYPE-1 (گام استاندارد) و TYPE-2 (سنگین\u200cتر / ۲ گل\u200cمیخ)\n    secs_1, secs_2 = [], []\n    for r in beams:\n        s_nm = str(r.beam_section)\n        if r.studs_per_rib >= 2 or s_nm.upper().startswith(("J50", "J60", "J70", "J80", "PG")):\n            if s_nm not in secs_2:\n                secs_2.append(s_nm)\n        else:\n            if s_nm not in secs_1:\n                secs_1.append(s_nm)\n    lbl1 = ", ".join(secs_1[:5]) if secs_1 else "IPE / J35 / J40 PROFILES"\n    lbl2 = ", ".join(secs_2[:5]) if secs_2 else "J50 / HEAVY GIRDERS"\n    sp_typ = beams[0].spacing_mm if beams else 305.0\n    _draw_stud_arrangement_type(msp, x1 + 3650.0, y2 - 640.0, "TYPE-1", lbl1, cp, studs_per_rib=1, spacing_mm=sp_typ)\n    _draw_stud_arrangement_type(msp, x1 + 3650.0, y2 - 1650.0, "TYPE-2", lbl2, cp, studs_per_rib=2, spacing_mm=sp_typ)\n\n    # ۳) تیر میانی (موازی) و تیر کناری (عمود با کنسول Max 300mm) در ردیف میانی\n    _draw_interior_and_edge_support_details(msp, x1 + 220.0, x1 + 3650.0, y2 - 2850.0, cp)\n\n    # ۴) نمای طولی ناحیه حفاظت\u200cشده + زوم گل\u200cمیخ در ردیف پایین\n    _draw_longitudinal_pz_and_stud_zoom(msp, x1 + 220.0, y1 + 980.0, cp)\n\n    # ==========================================================================\n    # شیت ۲ (S-09B): ایزومتریک ۳بعدی Cutaway، دیتیل CFT هیدرواستاتیک و جداول Schedule\n    # ==========================================================================\n    a2 = mgr.add_sheet("COMPOSITE FLOOR 3D CUTAWAY, CFT HYDROSTATIC DETAIL & SCHEDULES", f"{sheet_code_prefix}B", "1:10")\n    x1, x2 = a2["x_min"], a2["x_max"]\n    y1, y2 = a2["y_min"], a2["y_max"]\n\n    _draw_iso_composite_cutaway(msp, x1 + 1750.0, y2 - 1550.0, cp)\n    _draw_cft_diaphragm_and_hydro_detail(msp, x2 - 1750.0, y2 - 1250.0, cfts[0] if cfts else None)\n\n    # جدول Schedule به تفکیک مقطع (با تعداد کل، قبول/رد، عامل حاکم — شفاف و دقیق!)\n    y_tbl = y2 - 2580.0\n    sec_grp: Dict[str, Dict[str, Any]] = {}\n    for r in beams:\n        g = sec_grp.get(r.beam_section)\n        if g is None:\n            sec_grp[r.beam_section] = {\n                "sec": r.beam_section, "tot": 1, "ok": int(r.is_ok), "ng": int(not r.is_ok),\n                "tot_conn": r.n_total_beam, "rep": r, "max_dcr": r.max_dcr,\n            }\n        else:\n            g["tot"] += 1\n            g["ok"] += int(r.is_ok)\n            g["ng"] += int(not r.is_ok)\n            g["tot_conn"] += r.n_total_beam\n            if r.max_dcr > g["max_dcr"]:\n                g["max_dcr"] = r.max_dcr\n                g["rep"] = r\n\n    b_rows: List[List[Any]] = []\n    for g in sorted(sec_grp.values(), key=lambda x: (-x["tot"], x["sec"]))[:16]:\n        r = g["rep"]\n        b_rows.append([\n            g["sec"], g["tot"], f"{g[\'ok\']}/{g[\'ng\']}",\n            f"{r.b_eff_mm:.0f}", r.connector_label, f"@{r.spacing_mm:.0f}",\n            g["tot_conn"], f"{g[\'max_dcr\']:.2f}", "OK" if g["ng"] == 0 else f"CHK({g[\'ng\']})",\n        ])\n    if b_rows:\n        draw_cad_table(\n            msp, x1 + 80.0, y_tbl,\n            "COMPOSITE FLOOR BEAMS SUMMARY SCHEDULE BY SECTION (MABHAS 10 — SEC 10-2-8-10)",\n            ["SECTION", "QTY", "OK/NG", "be(mm)", "CONNECTOR", "STEP", "TOT PCS", "MAX D/C", "STATUS"],\n            b_rows,\n            [620, 260, 380, 340, 560, 360, 420, 360, 420],\n            row_h=72.0, hdr_h=105.0, title_h=85.0, text_h=23.0,\n        )\n\n    x_rt = x1 + 4020.0\n    if cfts:\n        seen_c: Dict[str, Any] = {}\n        for c in cfts:\n            if c.section_name not in seen_c or max(c.dcr_hydro_stress, c.dcr_hydro_defl) > max(seen_c[c.section_name].dcr_hydro_stress, seen_c[c.section_name].dcr_hydro_defl):\n                seen_c[c.section_name] = c\n        c_rows = []\n        for c in list(seen_c.values())[:14]:\n            c_rows.append([\n                c.section_name[:22], f"C{c.fc_mpa:.0f}", c.axial_class[:7],\n                f"{c.phi_pn_kN:,.0f}", f"{c.sigma_max_mpa:.1f}/{c.sigma_allow_mpa:.0f}",\n                f"{c.delta_max_mm:.2f}/{c.delta_allow_mm:.2f}", f"{c.max_safe_pour_height_m:.1f}m", "OK" if c.is_ok else "NG",\n            ])\n        draw_cad_table(\n            msp, x_rt, y_tbl,\n            "CFT COLUMNS CAPACITY & HYDROSTATIC POURING SCHEDULE (10-2-8-10-10)",\n            ["CFT SECTION", "CONC", "CLASS", "phiPn(kN)", "SIG(MPa)", "DEL(mm)", "H_MAX", "ST"],\n            c_rows,\n            [920, 260, 380, 460, 480, 480, 320, 240],\n            row_h=72.0, hdr_h=105.0, title_h=85.0, text_h=22.0,\n        )\n    else:\n        notes_rows = [\n            ["1", f"SLAB: {cp.slab_system} | CONCRETE f\'c={cp.fc_mpa:.0f}MPa | t_top={cp.slab_top_mm:.0f}mm >= 55mm"],\n            ["2", f"STEEL DECK: hr={cp.deck_hr_mm:.0f}mm <= 75mm | wr={cp.deck_wr_mm:.0f}mm >= 50mm | ANCHORAGE <= 450mm"],\n            ["3", f"CONNECTORS: {cp.connector_type} | COVER >= 15mm (STUD) / 20mm (CHANNEL) | STUD HEIGHT ABOVE DECK >= 40mm"],\n            ["4", "STRICTLY PROHIBITED TO WELD STUDS INSIDE PROTECTED ZONES OF SMF/IMF BEAMS (10-3-2-17)"],\n            ["5", "SEPARATE STRUCTURAL CONCRETE SLAB BY 25mm FLEXIBLE GAP AROUND ALL COLUMNS (10-3-7-1-P)"],\n            ["6", "CFT CONTINUITY DIAPHRAGMS MUST HAVE CENTRAL POURING HOLE & CORNER AIR-VENT HOLES (10-3-5-7-4)"],\n        ]\n        draw_cad_table(\n            msp, x_rt, y_tbl,\n            "GENERAL COMPOSITE FLOOR & CFT EXECUTION NOTES (MABHAS 10 — 1401)",\n            ["NO", "SPECIFICATION & CODE REQUIREMENT"],\n            notes_rows,\n            [200, 3340],\n            row_h=86.0, hdr_h=100.0, title_h=85.0, text_h=22.0,\n        )\n\n    return 2\n\n\ndef export_composite_floor_dxf(\n    report: Any,\n    output_path: str | Path,\n    project_name: str = "SteelConnPro_Project",\n    consultant_name: str = "SteelConnPro Engineering",\n) -> Path:\n    """تولید فایل مستقل AutoCAD DXF (دو شیت S-09A و S-09B) اعضای مختلط سقف و ستون\u200cهای CFT."""\n    log = get_logger("CompositeDXF")\n    out_p = Path(output_path)\n    out_p.parent.mkdir(parents=True, exist_ok=True)\n    with debug_step(f"تولید نقشه\u200cهای اتوکد اعضای مختلط (S-09A/B): {out_p.name}", "CompositeDXF"):\n        doc = create_standard_dxf_doc(units_mm=True)\n        mgr = A1SheetManager(doc, scale=10.0, project_name=project_name, consultant_name=consultant_name)\n        n = build_composite_floor_dxf_sheets(mgr, report, sheet_code_prefix="S-09")\n        if n <= 0:\n            raise ValueError("داده\u200cای برای ترسیم شیت اعضای مختلط موجود نیست.")\n        doc.saveas(out_p)\n        log.info(f"✔ نقشه\u200cهای اتوکد اعضای مختلط ({n} شیت) ذخیره شد: {out_p}")\n    return out_p\n'
COMPOSITE_UI_JS_V2 = '/* ui_web/assets/composite_ui.js — پنل حرفه\u200cای اعضای مختلط سقف و CFT با نمایشگر ۳بعدی Three.js و Sync مستقیم با Tekla */\nwindow.CompositeUI = (() => {\n  const $ = (id) => document.getElementById(id);\n  const st = {\n    report: null,\n    selectedBeamKey: null,\n    selectedCftKey: null,\n  };\n\n  function _toast(msg, kind = \'ok\') {\n    const t = $(\'toast\');\n    if (!t) return;\n    t.textContent = msg;\n    t.style.borderColor = kind === \'err\' ? \'#ef4444\' : (kind === \'warn\' ? \'#f59e0b\' : \'#22c55e\');\n    t.classList.add(\'show\');\n    clearTimeout(t._tm);\n    t._tm = setTimeout(() => t.classList.remove(\'show\'), 4200);\n  }\n\n  async function _call(fn, args, msg) {\n    if (!window.pywebview || !window.pywebview.api) return null;\n    const ov = $(\'busyOverlay\');\n    if (ov) { $(\'busyTxt\').textContent = msg || \'در حال پردازش...\'; ov.classList.add(\'show\'); }\n    try {\n      const res = await window.pywebview.api[fn](...(args || []));\n      if (!res || !res.ok) { _toast((res && res.error) || \'خطا در اجرا\', \'err\'); return null; }\n      return res.data;\n    } catch (e) {\n      _toast(String(e), \'err\');\n      return null;\n    } finally {\n      if (ov) ov.classList.remove(\'show\');\n    }\n  }\n\n  function onPageOpen() {\n    onSystemChange();\n    onConnectorChange();\n  }\n\n  function onSystemChange() {\n    const isDeck = ($(\'compSlabSys\') ? $(\'compSlabSys\').value : \'COMPOSITE_DECK\') === \'COMPOSITE_DECK\';\n    [\'fldCompHr\', \'fldCompWr\', \'fldCompPitch\', \'fldCompOri\'].forEach((id) => {\n      const el = $(id);\n      if (el) el.style.display = isDeck ? \'\' : \'none\';\n    });\n    if ($(\'compSlabTop\')) {\n      const v = Number($(\'compSlabTop\').value || 60);\n      if (!isDeck && v < 80) $(\'compSlabTop\').value = \'150\';\n      if (isDeck && v > 120) $(\'compSlabTop\').value = \'60\';\n    }\n  }\n\n  function onConnectorChange() {\n    const isChan = ($(\'compConnType\') ? $(\'compConnType\').value : \'STUD\') === \'CHANNEL\';\n    [\'fldCompStudD\', \'fldCompStudH\', \'fldCompStudN\'].forEach((id) => {\n      const el = $(id);\n      if (el) el.style.display = isChan ? \'none\' : \'\';\n    });\n    [\'fldCompChanP\', \'fldCompChanL\'].forEach((id) => {\n      const el = $(id);\n      if (el) el.style.display = isChan ? \'\' : \'none\';\n    });\n  }\n\n  function _readParams() {\n    return {\n      story_filter: $(\'compStory\') ? $(\'compStory\').value : \'ALL\',\n      slab_system: $(\'compSlabSys\') ? $(\'compSlabSys\').value : \'COMPOSITE_DECK\',\n      fc_mpa: Number($(\'compFc\') ? $(\'compFc\').value : 25) || 25,\n      slab_top_mm: Number($(\'compSlabTop\') ? $(\'compSlabTop\').value : 60) || 60,\n      deck_hr_mm: Number($(\'compHr\') ? $(\'compHr\').value : 70) || 70,\n      deck_wr_mm: Number($(\'compWr\') ? $(\'compWr\').value : 120) || 120,\n      deck_pitch_mm: Number($(\'compPitch\') ? $(\'compPitch\').value : 305) || 305,\n      deck_orientation: $(\'compOri\') ? $(\'compOri\').value : \'AUTO\',\n      is_shored: !!($(\'compShored\') && $(\'compShored\').checked),\n      connector_type: $(\'compConnType\') ? $(\'compConnType\').value : \'STUD\',\n      stud_diam_mm: Number($(\'compStudD\') ? $(\'compStudD\').value : 19) || 19,\n      stud_height_mm: Number($(\'compStudH\') ? $(\'compStudH\').value : 115) || 115,\n      studs_per_rib: Number($(\'compStudN\') ? $(\'compStudN\').value : 1) || 1,\n      channel_profile: $(\'compChanP\') ? $(\'compChanP\').value : \'UNP100\',\n      channel_length_mm: Number($(\'compChanL\') ? $(\'compChanL\').value : 100) || 100,\n      target_composite_ratio: (Number($(\'compEta\') ? $(\'compEta\').value : 100) || 100) / 100.0,\n      super_dead_kn_m2: Number($(\'compSdl\') ? $(\'compSdl\').value : 2.0) || 2.0,\n      live_kn_m2: Number($(\'compLive\') ? $(\'compLive\').value : 2.5) || 2.5,\n      cft_pour_height_m: Number($(\'compCftPourH\') ? $(\'compCftPourH\').value : 0) || 0,\n    };\n  }\n\n  function _syncMenu11TeklaPanel(p) {\n    // همگام\u200cسازی خودکار پنل سقف Tekla در منوی ۱۱ با محاسبات منوی ۱۰ (حذف کامل تداخل!)\n    if ($(\'ifcSlabType\') && (p.slab_system === \'COMPOSITE_DECK\' || p.slab_system === \'SOLID_SLAB\')) {\n      $(\'ifcSlabType\').value = p.slab_system;\n    }\n    if ($(\'spToppingMm\')) $(\'spToppingMm\').value = String(p.slab_top_mm || 60);\n    if ($(\'spStudDiam\')) $(\'spStudDiam\').value = String(p.stud_diam_mm || 19);\n    if ($(\'spStudLen\')) $(\'spStudLen\').value = String(p.stud_height_mm || 115);\n    if ($(\'spUseCompMenu\')) {\n      $(\'spUseCompMenu\').checked = true;\n      if (window.App && typeof App.onUseCompMenuToggle === \'function\') App.onUseCompMenuToggle();\n    }\n    if (window.App && typeof App.onSlabTypeChange === \'function\') App.onSlabTypeChange();\n  }\n\n  async function runDesign() {\n    const p = _readParams();\n    const d = await _call(\'run_composite_floor_design\', [p], \'در حال تحلیل و طراحی تیرهای مختلط سقف و ستون\u200cهای CFT (بخش ۱۰-۲-۸-۱۰)...\');\n    if (!d) return;\n    st.report = d;\n    st.selectedBeamKey = null;\n    st.selectedCftKey = null;\n    _syncMenu11TeklaPanel(p);\n    _updateKPIs();\n    renderBeamsTable();\n    renderCftTable();\n    if (d.beams && d.beams.length) selectBeam(0);\n    if (d.cft_columns && d.cft_columns.length) selectCft(0);\n    _toast(`✔ طراحی مختلط تکمیل و با پنل Tekla همگام شد: ${d.beams_ok}/${d.beams_total} تیر قبول | رد: ${d.beams_ng} | CFT: ${d.cft_ok}/${d.cft_total}`);\n  }\n\n  function _updateKPIs() {\n    const d = st.report;\n    if (!d) return;\n    if ($(\'kpiCompBeams\')) $(\'kpiCompBeams\').textContent = `${d.beams_ok} / ${d.beams_total}`;\n    if ($(\'kpiCompNG\')) $(\'kpiCompNG\').textContent = String(d.beams_ng);\n    if ($(\'kpiCompConns\')) $(\'kpiCompConns\').textContent = Number(d.total_shear_connectors || 0).toLocaleString(\'en-US\');\n    if ($(\'kpiCompCft\')) $(\'kpiCompCft\').textContent = `${d.cft_ok} / ${d.cft_total}`;\n    const maxDcr = (d.beams && d.beams.length) ? d.beams[0].max_dcr : 0;\n    if ($(\'kpiCompDcr\')) $(\'kpiCompDcr\').textContent = Number(maxDcr || 0).toFixed(2);\n    if ($(\'btnCompFilterNG\')) {\n      $(\'btnCompFilterNG\').textContent = `🔴 فقط نیازمند اصلاح (${d.beams_ng})`;\n      $(\'btnCompFilterNG\').style.display = d.beams_ng > 0 ? \'\' : \'none\';\n    }\n  }\n\n  function quickFilterStatus(val) {\n    if ($(\'compBeamStatus\')) $(\'compBeamStatus\').value = val;\n    renderBeamsTable();\n  }\n\n  function _filteredBeams() {\n    if (!st.report || !st.report.beams) return [];\n    const q = ($(\'compBeamSearch\') ? $(\'compBeamSearch\').value : \'\').trim().toLowerCase();\n    const flt = $(\'compBeamStatus\') ? $(\'compBeamStatus\').value : \'ALL\';\n    return st.report.beams.filter((b) => {\n      if (flt === \'NG\' && b.is_ok) return false;\n      if (flt === \'OK\' && !b.is_ok) return false;\n      if (q && !(\n        String(b.beam_label).toLowerCase().includes(q)\n        || String(b.beam_section).toLowerCase().includes(q)\n        || String(b.story).toLowerCase().includes(q)\n      )) return false;\n      return true;\n    });\n  }\n\n  function renderBeamsTable() {\n    const tbody = $(\'tblCompBeamsBody\');\n    if (!tbody) return;\n    const rows = _filteredBeams();\n    if (!rows.length) {\n      tbody.innerHTML = \'<tr><td colspan="8" style="text-align:center;color:var(--muted)">موردی برای نمایش وجود ندارد.</td></tr>\';\n      return;\n    }\n    const maxShow = Math.min(rows.length, 300);\n    tbody.innerHTML = rows.slice(0, maxShow).map((b) => {\n      const idx = st.report.beams.indexOf(b);\n      const sel = st.selectedBeamKey === idx ? \' class="selected"\' : \'\';\n      const pill = b.is_ok ? \'<span class="pill ok">قبول</span>\' : `<span class="pill err" title="${b.governing_check || \'\'}">رد</span>`;\n      return `<tr${sel} onclick="CompositeUI.selectBeam(${idx})" style="cursor:pointer;">\n        <td class="ltr" style="white-space:nowrap;">${b.story} / <strong>${b.beam_label}</strong></td>\n        <td class="ltr">${b.beam_section}</td>\n        <td class="ltr">${b.length_m.toFixed(2)}m</td>\n        <td class="ltr">${b.composite_action.slice(0, 4)} ${Math.round(b.composite_ratio * 100)}%</td>\n        <td class="ltr">${b.mu_pos_kNm.toFixed(0)}/${b.phi_mn_pos_kNm.toFixed(0)}</td>\n        <td class="ltr">${b.n_total_beam}×${b.connector_label} @${b.spacing_mm.toFixed(0)}</td>\n        <td class="ltr" style="font-weight:700;color:${!b.is_ok ? \'#ef4444\' : \'#22c55e\'}" title="${b.governing_check || \'\'}">${b.max_dcr.toFixed(2)}</td>\n        <td>${pill}</td>\n      </tr>`;\n    }).join(\'\');\n  }\n\n  function _drawBeamSVG(b) {\n    const cp = (st.report && st.report.params) || {};\n    const isDeck = cp.slab_system === \'COMPOSITE_DECK\';\n    const tTop = Number(cp.slab_top_mm || 60);\n    const hr = isDeck ? Number(cp.deck_hr_mm || 70) : 0;\n    const tTot = tTop + hr;\n    const W = 460, H = 260, xc = W / 2, yTos = 122;\n    const sc = 56 / Math.max(80, tTot);\n    const hrS = hr * sc, ttS = tTop * sc;\n    const ySlabTop = yTos - hrS - ttS;\n    const dS = 108, bfS = 68, tfS = 11, twS = 8;\n\n    let g = \'\';\n    g += `<rect x="44" y="${ySlabTop}" width="${W - 88}" height="${ttS}" fill="#475569" fill-opacity="0.55" stroke="#94a3b8" stroke-width="1.5"/>`;\n    if (b.a_conc_block_mm > 1) {\n      const aS = Math.min(ttS, b.a_conc_block_mm * sc);\n      g += `<rect x="44" y="${ySlabTop}" width="${W - 88}" height="${aS}" fill="#f97316" fill-opacity="0.45" stroke="#fb923c" stroke-width="1"/>`;\n      g += `<text x="${W - 40}" y="${ySlabTop + aS / 2 + 4}" fill="#fdba74" font-size="10" text-anchor="start">a=${b.a_conc_block_mm}mm</text>`;\n    }\n    if (isDeck && hrS > 3) {\n      const ribs = 6, pw = (W - 88) / ribs;\n      let dPath = \'\';\n      for (let i = 0; i < ribs; i++) {\n        const x0 = 44 + i * pw;\n        dPath += (i === 0 ? `M ${x0} ${yTos - hrS} ` : `L ${x0} ${yTos - hrS} `);\n        dPath += `L ${x0 + pw * 0.18} ${yTos} L ${x0 + pw * 0.56} ${yTos} L ${x0 + pw * 0.74} ${yTos - hrS} `;\n      }\n      dPath += `L ${W - 44} ${yTos - hrS}`;\n      g += `<path d="${dPath}" fill="none" stroke="#38bdf8" stroke-width="2.2"/>`;\n    } else {\n      g += `<line x1="44" y1="${yTos}" x2="${W - 44}" y2="${yTos}" stroke="#38bdf8" stroke-width="2"/>`;\n    }\n    g += `<rect x="${xc - bfS / 2}" y="${yTos}" width="${bfS}" height="${tfS}" fill="#0284c7" stroke="#e0f2fe" stroke-width="1"/>`;\n    g += `<rect x="${xc - twS / 2}" y="${yTos + tfS}" width="${twS}" height="${dS - 2 * tfS}" fill="#38bdf8" stroke="#e0f2fe" stroke-width="1"/>`;\n    g += `<rect x="${xc - bfS / 2}" y="${yTos + dS - tfS}" width="${bfS}" height="${tfS}" fill="#0284c7" stroke="#e0f2fe" stroke-width="1"/>`;\n    if (b.connector_type === \'CHANNEL\') {\n      const chH = Math.min(hrS + ttS - 8, 42);\n      g += `<rect x="${xc - 14}" y="${yTos - chH}" width="28" height="${chH}" fill="#f59e0b" stroke="#fef3c7" stroke-width="1.3"/>`;\n      g += `<text x="${xc}" y="${yTos - chH / 2 + 3}" fill="#0f172a" font-size="9" font-weight="bold" text-anchor="middle">UPN</text>`;\n    } else {\n      const stH = Math.min(hrS + ttS - 6, Number(cp.stud_height_mm || 115) * sc);\n      const offs = b.studs_per_rib >= 2 ? [-10, 10] : [0];\n      for (const ox of offs) {\n        g += `<rect x="${xc + ox - 3}" y="${yTos - stH + 5}" width="6" height="${Math.max(12, stH - 5)}" fill="#facc15" stroke="#713f12" stroke-width="1"/>`;\n        g += `<rect x="${xc + ox - 6}" y="${yTos - stH}" width="12" height="5" fill="#eab308" stroke="#713f12" stroke-width="1"/>`;\n      }\n    }\n    const yNa = b.pna_location === \'SLAB\' ? (ySlabTop + Math.min(ttS * 0.85, Math.max(8, b.a_conc_block_mm * sc))) : (b.pna_location === \'TOP_FLANGE\' ? yTos + 5 : yTos + 40);\n    g += `<line x1="24" y1="${yNa}" x2="${W - 24}" y2="${yNa}" stroke="#ef4444" stroke-dasharray="6,4" stroke-width="1.5"/>`;\n    g += `<text x="26" y="${yNa - 4}" fill="#fca5a5" font-size="10" font-weight="bold">PNA: ${b.pna_location}</text>`;\n    g += `<text x="${xc}" y="18" fill="#7dd3fc" font-size="11.5" font-weight="bold" text-anchor="middle">be = ${b.b_eff_mm} mm | t_top=${tTop}mm ${isDeck ? `(hr=${hr}mm)` : \'(Solid)\'}</text>`;\n    g += `<text x="${xc}" y="${H - 8}" fill="#e2e8f0" font-size="11" font-weight="bold" text-anchor="middle">${b.beam_label} (${b.beam_section}) | ${b.n_total_beam}× ${b.connector_label} @${b.spacing_mm}mm | Ieq=${b.i_eq_cm4} cm⁴</text>`;\n    return `<svg viewBox="0 0 ${W} ${H}" style="width:100%;height:100%;background:#0b1120;border-radius:8px;">${g}</svg>`;\n  }\n\n  function selectBeam(idx) {\n    if (!st.report || !st.report.beams || !st.report.beams[idx]) return;\n    st.selectedBeamKey = idx;\n    renderBeamsTable();\n    const b = st.report.beams[idx];\n    const svg = _drawBeamSVG(b);\n    if (window.Composite3D && typeof Composite3D.showBeam === \'function\') {\n      Composite3D.showBeam(\'compBeamSvg\', svg, b, st.report.params || {});\n    } else if ($(\'compBeamSvg\')) {\n      $(\'compBeamSvg\').innerHTML = svg;\n    }\n    if ($(\'compBeamDetailTitle\')) {\n      $(\'compBeamDetailTitle\').textContent = `${b.beam_label} (${b.beam_section} — ${b.story}) | عامل حاکم: ${b.governing_check || \'-\'}`;\n    }\n    const body = $(\'tblCompBeamChecks\');\n    if (body) {\n      body.innerHTML = (b.checks || []).map((c) => `<tr>\n        <td>${c.name}<div style="font-size:10.5px;color:var(--muted)" class="ltr">${c.formula || \'\'}</div></td>\n        <td class="ltr">${c.clause}</td>\n        <td class="ltr">${Number(c.demand).toFixed(2)} / ${Number(c.capacity).toFixed(2)} ${c.unit}</td>\n        <td>${c.is_ok ? \'<span class="pill ok">قبول</span>\' : \'<span class="pill err">رد</span>\'}</td>\n      </tr>`).join(\'\');\n    }\n    if ($(\'compBeamWarns\')) {\n      $(\'compBeamWarns\').innerHTML = (b.warnings || []).map((w) => `<div style="color:#fbbf24;font-size:11.5px;margin-top:4px;">⚠ ${w}</div>`).join(\'\');\n    }\n  }\n\n  function renderCftTable() {\n    const tbody = $(\'tblCompCftBody\');\n    if (!tbody) return;\n    const rows = (st.report && st.report.cft_columns) || [];\n    if (!rows.length) {\n      tbody.innerHTML = \'<tr><td colspan="8" style="text-align:center;color:var(--muted)">در مدل یا طبقه انتخابی ستون مختلط CFT یافت نشد.</td></tr>\';\n      return;\n    }\n    tbody.innerHTML = rows.map((c, idx) => {\n      const sel = st.selectedCftKey === idx ? \' class="selected"\' : \'\';\n      const pill = c.is_ok ? \'<span class="pill ok">قبول</span>\' : \'<span class="pill err">رد</span>\';\n      return `<tr${sel} onclick="CompositeUI.selectCft(${idx})" style="cursor:pointer;">\n        <td class="ltr">${c.story}</td>\n        <td class="ltr"><strong>${c.section_name}</strong></td>\n        <td class="ltr">C${c.fc_mpa.toFixed(0)} / ${c.axial_class.slice(0, 4)}</td>\n        <td class="ltr">${c.phi_pn_kN.toFixed(0)}</td>\n        <td class="ltr">${c.sigma_max_mpa.toFixed(1)}/${c.sigma_allow_mpa.toFixed(0)}</td>\n        <td class="ltr">${c.delta_max_mm.toFixed(2)}/${c.delta_allow_mm.toFixed(2)}</td>\n        <td class="ltr" style="font-weight:700;color:#38bdf8">${c.max_safe_pour_height_m.toFixed(1)}m</td>\n        <td>${pill}</td>\n      </tr>`;\n    }).join(\'\');\n  }\n\n  function _drawCftSVG(c) {\n    const W = 400, H = 240, cx = W / 2, cy = 115;\n    const bw = 114, bh = 138, t = 14;\n    let g = \'\';\n    if (c.shape_kind === \'CIRCULAR\') {\n      g += `<circle cx="${cx}" cy="${cy}" r="64" fill="#0284c7" stroke="#e0f2fe" stroke-width="1.5"/>`;\n      g += `<circle cx="${cx}" cy="${cy}" r="51" fill="#64748b" stroke="#cbd5e1" stroke-width="1"/>`;\n    } else {\n      g += `<rect x="${cx - bw / 2}" y="${cy - bh / 2}" width="${bw}" height="${bh}" fill="#0284c7" stroke="#e0f2fe" stroke-width="1.5"/>`;\n      g += `<rect x="${cx - bw / 2 + t}" y="${cy - bh / 2 + t}" width="${bw - 2 * t}" height="${bh - 2 * t}" fill="#64748b" stroke="#cbd5e1" stroke-width="1"/>`;\n      g += `<circle cx="${cx}" cy="${cy}" r="22" fill="none" stroke="#facc15" stroke-width="1.6" stroke-dasharray="4,2"/>`;\n    }\n    [-36, 0, 36].forEach((dy) => {\n      g += `<line x1="${cx - 18}" y1="${cy + dy}" x2="${cx - bw / 2 + t + 3}" y2="${cy + dy}" stroke="#f97316" stroke-width="2"/>`;\n      g += `<line x1="${cx + 18}" y1="${cy + dy}" x2="${cx + bw / 2 - t - 3}" y2="${cy + dy}" stroke="#f97316" stroke-width="2"/>`;\n    });\n    g += `<text x="${cx}" y="18" fill="#7dd3fc" font-size="11.5" font-weight="bold" text-anchor="middle">${c.section_name} (${c.axial_class} | C${c.fc_mpa})</text>`;\n    g += `<text x="${cx}" y="${H - 12}" fill="#fbbf24" font-size="11" font-weight="bold" text-anchor="middle">σ=${c.sigma_max_mpa}/${c.sigma_allow_mpa} MPa | δ=${c.delta_max_mm}/${c.delta_allow_mm} mm | H_max=${c.max_safe_pour_height_m}m</text>`;\n    return `<svg viewBox="0 0 ${W} ${H}" style="width:100%;height:100%;background:#0b1120;border-radius:8px;">${g}</svg>`;\n  }\n\n  function selectCft(idx) {\n    if (!st.report || !st.report.cft_columns || !st.report.cft_columns[idx]) return;\n    st.selectedCftKey = idx;\n    renderCftTable();\n    const c = st.report.cft_columns[idx];\n    const svg = _drawCftSVG(c);\n    if (window.Composite3D && typeof Composite3D.showCft === \'function\') {\n      Composite3D.showCft(\'compCftSvg\', svg, c);\n    } else if ($(\'compCftSvg\')) {\n      $(\'compCftSvg\').innerHTML = svg;\n    }\n    const body = $(\'tblCompCftChecks\');\n    if (body) {\n      body.innerHTML = (c.checks || []).map((ck) => `<tr>\n        <td>${ck.name}<div style="font-size:10.5px;color:var(--muted)" class="ltr">${ck.formula || \'\'}</div></td>\n        <td class="ltr">${ck.clause}</td>\n        <td class="ltr">${Number(ck.demand).toFixed(2)} / ${Number(ck.capacity).toFixed(2)} ${ck.unit}</td>\n        <td>${ck.is_ok ? \'<span class="pill ok">قبول</span>\' : \'<span class="pill err">رد</span>\'}</td>\n      </tr>`).join(\'\');\n    }\n  }\n\n  async function exportWord() {\n    const d = await _call(\'export_composite_word_dialog\', [], \'در حال تولید دفترچه محاسبات Word (OMML MathCAD) اعضای مختلط...\');\n    if (d && !d.cancelled) _toast(\'✔ دفترچه Word اعضای مختلط ذخیره شد: \' + d.path);\n  }\n  async function exportExcel() {\n    const d = await _call(\'export_composite_excel_dialog\', [], \'در حال تولید گزارش Excel اعضای مختلط...\');\n    if (d && !d.cancelled) _toast(\'✔ فایل Excel اعضای مختلط ذخیره شد: \' + d.path);\n  }\n  async function exportDXF() {\n    const d = await _call(\'export_composite_dxf_dialog\', [], \'در حال تولید نقشه\u200cهای AutoCAD DXF (S-09A و S-09B)...\');\n    if (d && !d.cancelled) _toast(\'✔ نقشه\u200cهای AutoCAD DXF (S-09A/B) ذخیره شد: \' + d.path);\n  }\n\n  return {\n    onPageOpen, onSystemChange, onConnectorChange, runDesign, quickFilterStatus,\n    renderBeamsTable, selectBeam, renderCftTable, selectCft,\n    exportWord, exportExcel, exportDXF,\n  };\n})();\n'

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


def _patch_composite_floor_py(text: str) -> Tuple[str, List[str]]:
    """
    1) افزودن فیلدهای governing_check و ابعاد واقعی مقطع (d_mm, bf_mm, tf_mm, tw_mm) به CompositeBeamDesignResult
       برای نمایش دقیق ۳بعدی Three.js و جدول Word شفاف.
    2) چک کردن وجود دال واقعی و بازشوها (snap.slabs) در دو طرف تیر هنگام محاسبه عرض بارگیر!
    """
    notes: List[str] = []
    if "governing_check: str =" not in text:
        old_f = "    max_dcr: float = 0.0\n    is_ok: bool = True\n"
        new_f = (
            "    governing_check: str = \"\"\n"
            "    d_mm: float = 0.0\n"
            "    bf_mm: float = 0.0\n"
            "    tf_mm: float = 0.0\n"
            "    tw_mm: float = 0.0\n"
            + old_f
        )
        assert old_f in text
        text = text.replace(old_f, new_f, 1)

        old_td = '            "max_dcr": self.max_dcr,\n            "is_ok": self.is_ok,\n'
        new_td = (
            '            "governing_check": self.governing_check,\n'
            '            "d_mm": self.d_mm,\n'
            '            "bf_mm": self.bf_mm,\n'
            '            "tf_mm": self.tf_mm,\n'
            '            "tw_mm": self.tw_mm,\n'
            + old_td
        )
        assert old_td in text
        text = text.replace(old_td, new_td, 1)

        # helper point-in-polygon برای بررسی بازشوها و دال‌های واقعی طبقه
        old_trib_sig = (
            "def _compute_beam_tributary_and_deck_dir(\n"
            "    bm: BeamData,\n"
            "    story_beams: Sequence[BeamData],\n"
            "    cparams: CompositeFloorParams,\n"
            ") -> Tuple[float, float, str]:\n"
        )
        new_trib_sig = (
            "def _pt_in_poly_xy(px: float, py: float, poly: Sequence[Tuple[float, float]]) -> bool:\n"
            "    n = len(poly)\n"
            "    if n < 3:\n"
            "        return False\n"
            "    inside = False\n"
            "    j = n - 1\n"
            "    for i in range(n):\n"
            "        xi, yi = poly[i]\n"
            "        xj, yj = poly[j]\n"
            "        if ((yi > py) != (yj > py)) and (px < (xj - xi) * (py - yi) / ((yj - yi) or 1e-12) + xi):\n"
            "            inside = not inside\n"
            "        j = i\n"
            "    return inside\n\n\n"
            "def _compute_beam_tributary_and_deck_dir(\n"
            "    bm: BeamData,\n"
            "    story_beams: Sequence[BeamData],\n"
            "    cparams: CompositeFloorParams,\n"
            "    story_slabs: Sequence[Any] = (),\n"
            ") -> Tuple[float, float, str]:\n"
        )
        assert old_trib_sig in text
        text = text.replace(old_trib_sig, new_trib_sig, 1)

        old_edge = (
            "    # اگر در یک سمت تیری نبود (تیر کناری پلان): لبه آزاد دال 0.25m در نظر گرفته می‌شود\n"
            "    s_l_out = s_left if s_left < 100.0 else 0.50\n"
            "    s_r_out = s_right if s_right < 100.0 else 0.50\n"
            "    if s_left > 100.0 and s_right > 100.0:\n"
            "        s_l_out = s_r_out = min(3.0, 0.4 * L)\n"
        )
        new_edge = (
            "    s_l_out = s_left if s_left < 100.0 else 0.50\n"
            "    s_r_out = s_right if s_right < 100.0 else 0.50\n"
            "    if s_left > 100.0 and s_right > 100.0:\n"
            "        s_l_out = s_r_out = min(2.4, 0.35 * L)\n"
            "    # کنترل وجود دال واقعی و نبود بازشو در دو سمت تیر با کمک snap.slabs (در صورت وجود)\n"
            "    if story_slabs:\n"
            "        solid_polys = [sl.points_xy_m for sl in story_slabs if not getattr(sl, 'is_opening', False) and len(getattr(sl, 'points_xy_m', ())) >= 3]\n"
            "        open_polys  = [sl.points_xy_m for sl in story_slabs if getattr(sl, 'is_opening', False) and len(getattr(sl, 'points_xy_m', ())) >= 3]\n"
            "        if solid_polys:\n"
            "            plx, ply = xm + 0.45 * nx, ym + 0.45 * ny\n"
            "            prx, pry = xm - 0.45 * nx, ym - 0.45 * ny\n"
            "            if (not any(_pt_in_poly_xy(plx, ply, p) for p in solid_polys)) or any(_pt_in_poly_xy(plx, ply, p) for p in open_polys):\n"
            "                s_l_out = 0.25\n"
            "            if (not any(_pt_in_poly_xy(prx, pry, p) for p in solid_polys)) or any(_pt_in_poly_xy(prx, pry, p) for p in open_polys):\n"
            "                s_r_out = 0.25\n"
        )
        assert old_edge in text
        text = text.replace(old_edge, new_edge, 1)

        old_call_t = "    s_l_m, s_r_m, deck_ori = _compute_beam_tributary_and_deck_dir(beam, story_beams, cparams)\n"
        new_call_t = (
            "    st_slabs = [sl for sl in (getattr(snap, 'slabs', None) or {}).values() if (sl.story or '').upper() == (beam.story or '').upper()]\n"
            "    s_l_m, s_r_m, deck_ori = _compute_beam_tributary_and_deck_dir(beam, story_beams, cparams, story_slabs=st_slabs)\n"
        )
        assert old_call_t in text
        text = text.replace(old_call_t, new_call_t, 1)

        old_ret_c = (
            "    max_dcr = max(dcr_const, dcr_flex, dcr_shear, dcr_defl)\n"
            "    is_ok = all(c.is_ok for c in checks) and (max_dcr <= 1.0 + 1e-6)\n"
        )
        new_ret_c = (
            "    dcr_pairs = [\n"
            "        (dcr_const, \"حین اجرا (بتن تر)\"),\n"
            "        (dcr_flex,  \"خمش مختلط+\"),\n"
            "        (dcr_shear, \"برش جان\"),\n"
            "        (dcr_defl,  \"خیز سرویس\"),\n"
            "    ]\n"
            "    max_dcr, gov_chk = max(dcr_pairs, key=lambda x: x[0])\n"
            "    failed_geom = [c.name for c in checks if not c.is_ok]\n"
            "    if failed_geom and max_dcr <= 1.0:\n"
            "        gov_chk = failed_geom[0]\n"
            "    is_ok = all(c.is_ok for c in checks) and (max_dcr <= 1.0 + 1e-6)\n"
        )
        assert old_ret_c in text
        text = text.replace(old_ret_c, new_ret_c, 1)

        old_ctor_end = (
            "        max_dcr=round(max_dcr, 3),\n"
            "        is_ok=is_ok,\n"
            "    )\n"
        )
        new_ctor_end = (
            "        governing_check=gov_chk,\n"
            "        d_mm=round(d_mm, 1),\n"
            "        bf_mm=round(bf_mm, 1),\n"
            "        tf_mm=round(tf_mm, 1),\n"
            "        tw_mm=round(tw_mm, 1),\n"
            "        max_dcr=round(max_dcr, 3),\n"
            "        is_ok=is_ok,\n"
            "    )\n"
        )
        assert old_ctor_end in text
        text = text.replace(old_ctor_end, new_ctor_end, 1)
        notes.append("added slab/opening-aware tributary check, governing_check & real beam geometry fields")
    return text, notes


def _patch_composite_word_py(text: str) -> Tuple[str, List[str]]:
    """
    بازنویسی جدول خلاصه Word به دو جدول شفاف و مهندسی:
      1) خلاصه وضعیت به تفکیک مقطع (تعداد کل، قبول، رد، درصد قبولی، حداکثر D/C، برشگیر تیپ)
      2) جدول اختصاصی تیرهای نیازمند اصلاح با ستون «عامل حاکم» (فقط در صورت وجود تیر ردشده)
    """
    notes: List[str] = []
    if "خلاصه نتایج تیرهای مختلط به تفکیک مقطع" not in text:
        old_blk = (
            '        # انتخاب یک نماینده بحرانی از هر (مقطع، وضعیت مفصل/گیردار) برای خوانایی جدول خلاصه\n'
            '        rep_beams: List[Any] = []\n'
            '        seen_b = set()\n'
            '        for r in beams:\n'
            '            k = (r.beam_section, r.pin_status, r.deck_orientation)\n'
            '            if k not in seen_b:\n'
            '                seen_b.add(k)\n'
            '                rep_beams.append(r)\n\n'
            '        tbl_rows = []\n'
            '        for r in rep_beams[:30]:\n'
            '            tbl_rows.append([\n'
            '                f"{r.story} / {r.beam_label}",\n'
            '                r.beam_section,\n'
            '                f"{r.length_m:.2f}",\n'
            '                f"{r.b_eff_mm:.0f}",\n'
            '                f"{r.composite_action} ({r.composite_ratio*100:.0f}%)",\n'
            '                f"{r.mu_pos_kNm:.1f} / {r.phi_mn_pos_kNm:.1f}",\n'
            '                f"{r.deflection_live_mm:.1f} / {r.deflection_live_lim_mm:.1f}",\n'
            '                f"{r.n_total_beam}×{r.connector_label} @{r.spacing_mm:.0f}",\n'
            '                f"{r.max_dcr:.2f}",\n'
            '                "قبول" if r.is_ok else "رد",\n'
            '            ])\n'
            '        b.make_table(\n'
            '            ["طبقه / تیر", "مقطع", "L (m)", "be (mm)", "عملکرد", "Mu / φMn+ (kN·m)", "ΔL / Lim (mm)", "برشگیرها", "D/C", "وضعیت"],\n'
            '            tbl_rows,\n'
            '            status_col=9,\n'
            '        )\n'
        )
        new_blk = (
            '        # ۱) جدول خلاصه نتایج تیرهای مختلط به تفکیک مقطع (شفاف و واقعی برای کل سازه!)\n'
            '        sec_stats = {}\n'
            '        for r in beams:\n'
            '            g = sec_stats.get(r.beam_section)\n'
            '            if g is None:\n'
            '                sec_stats[r.beam_section] = {"sec": r.beam_section, "tot": 1, "ok": int(r.is_ok), "ng": int(not r.is_ok), "max_dcr": r.max_dcr, "rep": r, "conn": r.n_total_beam}\n'
            '            else:\n'
            '                g["tot"] += 1; g["ok"] += int(r.is_ok); g["ng"] += int(not r.is_ok); g["conn"] += r.n_total_beam\n'
            '                if r.max_dcr > g["max_dcr"]:\n'
            '                    g["max_dcr"] = r.max_dcr; g["rep"] = r\n'
            '        b.add_p("جدول زیر خلاصه نتایج تیرهای مختلط را به تفکیک هر مقطع فولادی (تعداد قبول و رد در کل سازه) نمایش می‌دهد:", size=9.5)\n'
            '        sec_rows = []\n'
            '        for g in sorted(sec_stats.values(), key=lambda x: (-x["tot"], x["sec"]))[:30]:\n'
            '            r = g["rep"]\n'
            '            pct_ok = 100.0 * g["ok"] / max(1, g["tot"])\n'
            '            sec_rows.append([\n'
            '                g["sec"], str(g["tot"]), str(g["ok"]), str(g["ng"]), f"{pct_ok:.1f}%",\n'
            '                f"{r.connector_label} @{r.spacing_mm:.0f}", f"{g[\'conn\']:,}",\n'
            '                f"{g[\'max_dcr\']:.2f}", getattr(r, "governing_check", "") or "-",\n'
            '                "قبول" if g["ng"] == 0 else f"نیاز به بازبینی ({g[\'ng\']})",\n'
            '            ])\n'
            '        b.make_table(\n'
            '            ["مقطع", "تعداد کل", "قبول", "رد", "درصد قبولی", "برشگیر تیپ", "جمع برشگیر", "حداکثر D/C", "عامل حاکم", "وضعیت مقطع"],\n'
            '            sec_rows,\n'
            '            status_col=9,\n'
            '        )\n\n'
            '        # ۲) جدول مجزای تیرهای نیازمند بازبینی (در صورت وجود) با ذکر علت دقیق رد شدن\n'
            '        ng_beams = [r for r in beams if not r.is_ok]\n'
            '        if ng_beams:\n'
            '            b.add_p(f"تیرهای نیازمند اصلاح یا کنترل تکمیلی ({len(ng_beams)} تیر از کل {len(beams)} تیر):", bold=True, size=9.5)\n'
            '            ng_rows = []\n'
            '            for r in ng_beams[:15]:\n'
            '                ng_rows.append([\n'
            '                    f"{r.story} / {r.beam_label}", r.beam_section, f"{r.length_m:.2f}",\n'
            '                    f"{r.dcr_const:.2f}", f"{r.dcr_flexure:.2f}", f"{r.dcr_deflection:.2f}",\n'
            '                    f"{r.max_dcr:.2f}", getattr(r, "governing_check", "") or "-", "رد",\n'
            '                ])\n'
            '            b.make_table(\n'
            '                ["طبقه / تیر", "مقطع", "L (m)", "حین اجرا", "خمش+", "خیز", "D/C کل", "عامل حاکم", "وضعیت"],\n'
            '                ng_rows,\n'
            '                status_col=8,\n'
            '            )\n\n'
            '        # انتخاب نمایندگان شاخص (ترکیب مقاطع قبول پرکاربرد + بحرانی‌ترین‌ها) برای MathCAD\n'
            '        rep_beams: List[Any] = [g["rep"] for g in sorted(sec_stats.values(), key=lambda x: (-x["tot"], x["sec"]))]\n'
        )
        assert old_blk in text, "old_blk not found in reports/composite_word.py"
        text = text.replace(old_blk, new_blk, 1)
        notes.append("replaced misleading all-red table with Per-Section OK/NG Summary + Dedicated NG Audit Table")
    return text, notes


def _patch_backend_api_v2(text: str) -> Tuple[str, List[str]]:
    """
    رفع دو باگ تداخل انکر در backend_api.py + اتصال واقعی use_composite_menu_layouts به ارسال کامل و آپدیت سریع سقف Tekla!
    """
    notes: List[str] = []

    # 1) حذف خط اضافی از NestingOptimizer.run(...)
    bad_bom = (
        "                continuous_summary=self.continuous_summary,\n"
        "                composite_floor_report=self.composite_floor_report,\n"
        "            )\n"
        "            self.bom_report = bom\n"
    )
    fix_bom = (
        "                continuous_summary=self.continuous_summary,\n"
        "            )\n"
        "            self.bom_report = bom\n"
    )
    if bad_bom in text:
        text = text.replace(bad_bom, fix_bom, 1)
        notes.append("fixed NestingOptimizer.run unexpected composite_floor_report kwarg")

    # 2) افزودن composite_floor_report به export_calculation_book_docx (جایی که واقعاً لازم است!)
    old_wd = (
        "                simple_bolted_summary=self.simple_bolted_summary,\n"
        "                continuous_summary=self.continuous_summary,\n"
        "            )\n"
        "            out_p = Path(out).resolve()\n"
    )
    new_wd = (
        "                simple_bolted_summary=self.simple_bolted_summary,\n"
        "                continuous_summary=self.continuous_summary,\n"
        "                composite_floor_report=self.composite_floor_report,\n"
        "            )\n"
        "            out_p = Path(out).resolve()\n"
    )
    if old_wd in text:
        text = text.replace(old_wd, new_wd, 1)
        notes.append("wired composite_floor_report into unified export_calculation_book_docx")

    # 3) حذف خط اضافی از export_model_to_ifc4(...)
    bad_ifc = (
        "                        stair_packages=self._collect_all_ready_staircases(),\n"
        "                composite_beam_layouts=(self.composite_floor_report.beam_connector_layouts if self.composite_floor_report is not None else None),\n"
        "                        options=opts,\n"
    )
    fix_ifc = (
        "                        stair_packages=self._collect_all_ready_staircases(),\n"
        "                        options=opts,\n"
    )
    if bad_ifc in text:
        text = text.replace(bad_ifc, fix_ifc, 1)
        notes.append("fixed export_model_to_ifc4 unexpected composite_beam_layouts kwarg")

    # 4) اتصال قطعی composite_beam_layouts به start_send_to_tekla_live (هم ارسال کامل و هم slabs_only!)
    old_tk = (
        "                stair_packages=self._collect_all_ready_staircases(),\n"
        "                options=opts,\n"
        "                preferred_simple_mode=getattr(self, \"_active_simple_mode\", \"AUTO\"),\n"
    )
    new_tk = (
        "                stair_packages=self._collect_all_ready_staircases(),\n"
        "                composite_beam_layouts=(self.composite_floor_report.beam_connector_layouts if (self.composite_floor_report is not None and bool(od.get(\"use_composite_menu_layouts\", True))) else None),\n"
        "                options=opts,\n"
        "                preferred_simple_mode=getattr(self, \"_active_simple_mode\", \"AUTO\"),\n"
    )
    if old_tk in text:
        text = text.replace(old_tk, new_tk, 1)
        notes.append("wired composite_beam_layouts with use_composite_menu_layouts flag into start_send_to_tekla_live (full & slabs_only)")

    return text, notes


def _patch_index_html_v2(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    # 1) افزودن اسکریپت composite_3d.js قبل از composite_ui.js
    if 'src="composite_3d.js"' not in text:
        text = text.replace(
            '<script src="composite_ui.js"></script>\n',
            '<script src="composite_3d.js"></script>\n<script src="composite_ui.js"></script>\n',
            1,
        )
        notes.append("loaded composite_3d.js Three.js cutaway viewer")

    # 2) اصلاح جدول منوی ۱۰ (۸ ستون جمع‌وجور بدون بریدگی + دکمه فیلتر سریع رد + کادر بزرگ‌تر ۳بعدی)
    if 'id="btnCompFilterNG"' not in text:
        old_tb = (
            '              <select id="compBeamStatus" onchange="CompositeUI.renderBeamsTable()" style="width:150px;">\n'
            '                <option value="ALL">همه تیرها</option>\n'
            '                <option value="NG">فقط نیازمند اصلاح</option>\n'
            '                <option value="OK">فقط قبول</option>\n'
            '              </select>\n'
            '              <span style="font-size:11.5px;color:#38bdf8;">پس از اجرا، چیدمان دقیق برشگیر هر تیر به‌طور خودکار در ارسال سقف به Tekla اعمال می‌شود.</span>\n'
            '            </div>\n'
            '            <div style="display:grid;grid-template-columns:1.55fr 1fr;gap:12px;">\n'
            '              <div class="table-wrap" style="max-height:430px;">\n'
            '                <table>\n'
            '                  <thead><tr><th>طبقه</th><th>تیر</th><th>مقطع</th><th>L (m)</th><th>be</th><th>عملکرد</th><th>Mu/φMn+</th><th>برشگیرها</th><th>D/C</th><th>وضعیت</th></tr></thead>\n'
            '                  <tbody id="tblCompBeamsBody"><tr><td colspan="10" style="text-align:center;color:var(--muted)">دکمه «▶ اجرای تحلیل و طراحی مختلط» را بزنید.</td></tr></tbody>\n'
            '                </table>\n'
            '              </div>\n'
            '              <div style="display:flex;flex-direction:column;gap:8px;">\n'
            '                <div style="font-size:12.5px;font-weight:700;color:#7dd3fc;" id="compBeamDetailTitle">جزئیات تیر انتخابی</div>\n'
            '                <div id="compBeamSvg" class="svg-box" style="min-height:220px;display:flex;align-items:center;justify-content:center;color:var(--muted);">یک ردیف از جدول انتخاب کنید</div>\n'
        )
        new_tb = (
            '              <select id="compBeamStatus" onchange="CompositeUI.renderBeamsTable()" style="width:140px;">\n'
            '                <option value="ALL">همه تیرها</option>\n'
            '                <option value="NG">فقط نیازمند اصلاح</option>\n'
            '                <option value="OK">فقط قبول</option>\n'
            '              </select>\n'
            '              <button class="btn btn-sm" id="btnCompFilterNG" style="display:none;border-color:#ef4444;color:#fca5a5;" onclick="CompositeUI.quickFilterStatus(\'NG\')">🔴 فقط رد</button>\n'
            '              <button class="btn btn-sm" onclick="CompositeUI.quickFilterStatus(\'ALL\')">نمایش همه</button>\n'
            '              <span style="font-size:11.5px;color:#38bdf8;">چیدمان برشگیرها با پنل Tekla همگام می‌شود (۲بعدی / ۳بعدی Three.js).</span>\n'
            '            </div>\n'
            '            <div style="display:grid;grid-template-columns:1.2fr 1.05fr;gap:12px;">\n'
            '              <div class="table-wrap" style="max-height:480px;">\n'
            '                <table>\n'
            '                  <thead><tr><th>طبقه / تیر</th><th>مقطع</th><th>طول</th><th>عملکرد</th><th>Mu/φMn+</th><th>برشگیرها</th><th>D/C</th><th>وضعیت</th></tr></thead>\n'
            '                  <tbody id="tblCompBeamsBody"><tr><td colspan="8" style="text-align:center;color:var(--muted)">دکمه «▶ اجرای تحلیل و طراحی مختلط» را بزنید.</td></tr></tbody>\n'
            '                </table>\n'
            '              </div>\n'
            '              <div style="display:flex;flex-direction:column;gap:8px;">\n'
            '                <div style="font-size:12.5px;font-weight:700;color:#7dd3fc;" id="compBeamDetailTitle">جزئیات تیر انتخابی</div>\n'
            '                <div id="compBeamSvg" class="svg-box" style="height:290px;min-height:290px;">یک ردیف از جدول انتخاب کنید</div>\n'
        )
        assert old_tb in text, "old_tb not found in index.html"
        text = text.replace(old_tb, new_tb, 1)

        old_cft_tb = (
            '            <div style="display:grid;grid-template-columns:1.55fr 1fr;gap:12px;">\n'
            '              <div class="table-wrap" style="max-height:430px;">\n'
            '                <table>\n'
            '                  <thead><tr><th>طبقه</th><th>مقطع CFT</th><th>H×B×t</th><th>بتن</th><th>کلاس</th><th>φPn (kN)</th><th>σ / 0.5Fy</th><th>δ / L/2000</th><th>H_pour,max</th><th>وضعیت</th></tr></thead>\n'
            '                  <tbody id="tblCompCftBody"><tr><td colspan="10" style="text-align:center;color:var(--muted)">دکمه «▶ اجرای تحلیل و طراحی مختلط» را بزنید.</td></tr></tbody>\n'
            '                </table>\n'
            '              </div>\n'
            '              <div style="display:flex;flex-direction:column;gap:8px;">\n'
            '                <div id="compCftSvg" class="svg-box" style="min-height:210px;display:flex;align-items:center;justify-content:center;color:var(--muted);">یک ستون CFT انتخاب کنید</div>\n'
        )
        new_cft_tb = (
            '            <div style="display:grid;grid-template-columns:1.2fr 1.05fr;gap:12px;">\n'
            '              <div class="table-wrap" style="max-height:480px;">\n'
            '                <table>\n'
            '                  <thead><tr><th>طبقه</th><th>مقطع CFT</th><th>بتن/کلاس</th><th>φPn</th><th>σ/0.5Fy</th><th>δ/Lim</th><th>H_max</th><th>وضعیت</th></tr></thead>\n'
            '                  <tbody id="tblCompCftBody"><tr><td colspan="8" style="text-align:center;color:var(--muted)">دکمه «▶ اجرای تحلیل و طراحی مختلط» را بزنید.</td></tr></tbody>\n'
            '                </table>\n'
            '              </div>\n'
            '              <div style="display:flex;flex-direction:column;gap:8px;">\n'
            '                <div id="compCftSvg" class="svg-box" style="height:290px;min-height:290px;">یک ستون CFT انتخاب کنید</div>\n'
        )
        assert old_cft_tb in text
        text = text.replace(old_cft_tb, new_cft_tb, 1)
        notes.append("upgraded Menu 10 tables to compact 8-col layout + quick NG filter + 290px 3D viewer host")

    # 3) اصلاح تداخل پنل Tekla در منوی ۱۱: طول گل‌میخ پیش‌فرض 115mm + چک‌باکس اتصال مستقیم به منوی ۱۰
    if 'id="spUseCompMenu"' not in text:
        text = text.replace(
            'id="spStudLen" value="105"',
            'id="spStudLen" value="115"',
            1,
        )
        old_bar = '<span style="font-size:11.5px;color:#7dd3fc;font-weight:700;">⚙ پارامترهای سقف Tekla:</span>\n'
        new_bar = (
            old_bar
            + '            <label class="chk" style="color:#34d399;font-weight:600;" title="در صورت فعال بودن، گام و نوع برشگیر (گل‌میخ یا ناودانی) دقیقاً از محاسبات منوی ۱۰ خوانده می‌شود"><input type="checkbox" id="spUseCompMenu" checked onchange="App.onUseCompMenuToggle()" /> استفاده از محاسبات منوی ۱۰</label>\n'
        )
        assert old_bar in text
        text = text.replace(old_bar, new_bar, 1)
        notes.append("fixed Menu 11 default stud_len=115mm & added #spUseCompMenu sync checkbox")

    return text, notes


def _patch_app_js_v2(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if "use_composite_menu_layouts:" not in text:
        text = text.replace(
            "stud_len_mm: Number($('spStudLen') ? $('spStudLen').value : 105) || 105,",
            "stud_len_mm: Number($('spStudLen') ? $('spStudLen').value : 115) || 115,",
            1,
        )
        old_opts = "      slab_params: _readSlabParams(),\n      slabs_only: Boolean(slabsOnly),\n"
        new_opts = (
            "      slab_params: _readSlabParams(),\n"
            "      use_composite_menu_layouts: $('spUseCompMenu') ? $('spUseCompMenu').checked : true,\n"
            "      slabs_only: Boolean(slabsOnly),\n"
        )
        assert old_opts in text
        text = text.replace(old_opts, new_opts, 1)

        old_upd = "  async function updateSlabsOnlyTekla() {\n"
        new_fn = (
            "  function onUseCompMenuToggle() {\n"
            "    const useC = $('spUseCompMenu') ? $('spUseCompMenu').checked : false;\n"
            "    ['spStudSpace'].forEach((id) => {\n"
            "      const el = $(id);\n"
            "      if (el) { el.disabled = useC; el.style.opacity = useC ? '0.45' : '1'; }\n"
            "    });\n"
            "  }\n\n"
            + old_upd
        )
        assert old_upd in text
        text = text.replace(old_upd, new_fn, 1)

        # اکسپوز onUseCompMenuToggle روی آبجکت App
        text = text.replace(
            "    updateSlabsOnlyTekla,",
            "    updateSlabsOnlyTekla, onUseCompMenuToggle,",
            1,
        )
        notes.append("wired use_composite_menu_layouts & onUseCompMenuToggle in app.js")
    return text, notes


def main() -> None:
    print("=" * 96)
    print("زیرگام ۲-۳: Three.js Cutaway + نقشه‌های DXF سبک زاگرس (S-09A/B) + جدول شفاف Word/UI + رفع تداخل Tekla")
    print("=" * 96)

    for rel, content, is_py in (
        ("ui_web/assets/composite_3d.js", COMPOSITE_3D_JS, False),
        ("reports/dxf/sheet_composite_floor.py", SHEET_COMPOSITE_DXF_V2, True),
        ("ui_web/assets/composite_ui.js", COMPOSITE_UI_JS_V2, False),
    ):
        p = Path(rel)
        _write_lf(p, content)
        if is_py:
            py_compile.compile(str(p), doraise=True)
        print(f"[DONE] {rel}: written ({len(content.splitlines())} lines)")

    _patch_file("design/composite_floor.py", _patch_composite_floor_py, check_py=True)
    _patch_file("reports/composite_word.py", _patch_composite_word_py, check_py=True)
    _patch_file("ui_web/backend_api.py", _patch_backend_api_v2, check_py=True)
    _patch_file("ui_web/assets/index.html", _patch_index_html_v2, check_py=False)
    _patch_file("ui_web/assets/app.js", _patch_app_js_v2, check_py=False)

    print("=" * 96)
    print("✔ زیرگام ۲-۳ با موفقیت کامل نصب شد! آماده برای اجرا و تست در 'python main.py'.")


if __name__ == "__main__":
    main()
