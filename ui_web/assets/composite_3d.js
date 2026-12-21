/* ui_web/assets/composite_3d.js
 * نمایشگر سه‌بعدی تعاملی (Three.js) و نمای ۲بعدی مهندسی (SVG) برای:
 *   ۱) سقف مختلط عرشه فولادی / دال توپر + گل‌میخ یا ناودانی + شبکه میلگرد + ناحیه حفاظت‌شده (سبک دیتیل ۳بعدی زاگرس)
 *   ۲) ستون مختلط پرشده با بتن (CFT) + دیافراگم داخلی سوراخ‌دار (بند ۱۰-۳-۵-۷-۴) + فلش‌های فشار هیدرواستاتیک بتن‌ریزی
 */
window.Composite3D = (() => {
  let _mats = null;
  function _M() {
    if (_mats || typeof window.THREE === 'undefined') return _mats;
    _mats = {
      beamBlue:     new THREE.MeshStandardMaterial({ color: 0x1d4ed8, metalness: 0.58, roughness: 0.34 }),
      beamEdge:     new THREE.MeshStandardMaterial({ color: 0x2563eb, metalness: 0.55, roughness: 0.36 }),
      deckGalv:     new THREE.MeshStandardMaterial({ color: 0xdbeafe, metalness: 0.72, roughness: 0.28, side: THREE.DoubleSide }),
      concSlab:     new THREE.MeshStandardMaterial({ color: 0x64748b, metalness: 0.05, roughness: 0.85, transparent: true, opacity: 0.52 }),
      concSolid:    new THREE.MeshStandardMaterial({ color: 0x94a3b8, metalness: 0.05, roughness: 0.88 }),
      rebarX:       new THREE.MeshStandardMaterial({ color: 0x22c55e, metalness: 0.45, roughness: 0.38 }),
      rebarY:       new THREE.MeshStandardMaterial({ color: 0xfacc15, metalness: 0.45, roughness: 0.38 }),
      studGold:     new THREE.MeshStandardMaterial({ color: 0xf59e0b, metalness: 0.65, roughness: 0.25 }),
      chanOrange:   new THREE.MeshStandardMaterial({ color: 0xea580c, metalness: 0.55, roughness: 0.34 }),
      pzRed:        new THREE.MeshStandardMaterial({ color: 0xef4444, transparent: true, opacity: 0.28, side: THREE.DoubleSide }),
      cftSteel:     new THREE.MeshStandardMaterial({ color: 0x0284c7, metalness: 0.62, roughness: 0.32 }),
      diaphragmPl:  new THREE.MeshStandardMaterial({ color: 0xfacc15, metalness: 0.55, roughness: 0.30 }),
      hydroArrow:   new THREE.MeshStandardMaterial({ color: 0xf97316, emissive: 0x9a3412, emissiveIntensity: 0.45, roughness: 0.35 }),
    };
    return _mats;
  }

  function _tag(obj, title, desc, color = '#38bdf8') {
    if (obj) obj.userData.inspect = { title, desc, color };
    return obj;
  }

  function _box(parent, w, h, d, mat, pos, edgeOp = 0.38) {
    const geo = new THREE.BoxGeometry(Math.max(0.002, w), Math.max(0.002, h), Math.max(0.002, d));
    const mesh = new THREE.Mesh(geo, mat);
    if (pos) mesh.position.set(pos[0], pos[1], pos[2]);
    if (edgeOp > 0) {
      mesh.add(new THREE.LineSegments(
        new THREE.EdgesGeometry(geo),
        new THREE.LineBasicMaterial({ color: 0x0f172a, transparent: true, opacity: edgeOp })
      ));
    }
    parent.add(mesh);
    return mesh;
  }

  function _addIBeamZ(parent, xCenter, yTop, lenZ, d, bf, tf, tw, mat, labelTitle) {
    const g = new THREE.Group();
    const topF = _box(g, bf, tf, lenZ, mat, [xCenter, yTop - tf / 2, 0]);
    const botF = _box(g, bf, tf, lenZ, mat, [xCenter, yTop - d + tf / 2, 0]);
    const web  = _box(g, tw, Math.max(0.01, d - 2 * tf), lenZ, mat, [xCenter, yTop - d / 2, 0]);
    [topF, botF, web].forEach((m) => _tag(m, labelTitle, `d=${Math.round(d*1000)} bf=${Math.round(bf*1000)} tf=${Math.round(tf*1000)} tw=${Math.round(tw*1000)} mm`, '#38bdf8'));
    parent.add(g);
    return g;
  }

  function _buildCompositeBeam3D(payload) {
    const M = _M();
    const root = new THREE.Group();
    const labels = [];
    const b = payload.beam || {};
    const cp = payload.params || {};

    const isDeck = (cp.slab_system || 'COMPOSITE_DECK') === 'COMPOSITE_DECK';
    const d  = Math.max(0.16, Math.min(0.85, (b.d_mm || 300) / 1000));
    const bf = Math.max(0.08, Math.min(0.36, (b.bf_mm || 150) / 1000));
    const tf = Math.max(0.008, Math.min(0.035, (b.tf_mm || 11) / 1000));
    const tw = Math.max(0.006, Math.min(0.022, (b.tw_mm || 7) / 1000));

    const hr    = isDeck ? Math.max(0.04, Math.min(0.075, (cp.deck_hr_mm || 70) / 1000)) : 0.0;
    const tTop  = Math.max(0.055, Math.min(0.22, (cp.slab_top_mm || 60) / 1000));
    const pitch = Math.max(0.20, Math.min(0.38, (cp.deck_pitch_mm || 305) / 1000));
    const lenZ  = 2.65;
    const bayX  = Math.max(1.25, Math.min(2.1, ((b.s_left_m || 1.8) + (b.s_right_m || 1.8)) * 0.45));

    // ۱) دو تیر فولادی موازی (تیر انتخابی + تیر مجاور برای دید Cutaway سبک زاگرس)
    _addIBeamZ(root, -bayX / 2, 0.0, lenZ, d, bf, tf, tw, M.beamBlue, `تیر مختلط ${b.beam_label || ''} (${b.beam_section || ''})`);
    _addIBeamZ(root, +bayX / 2, 0.0, lenZ, d, bf, tf, tw, M.beamEdge, 'تیر مجاور (تکیه‌گاه دوم عرشه)');

    // ۲) ورق عرشه ذوزنقه‌ای واقعی S.A.P.75-305-915 (اکسترود در امتداد X)
    const deckW = bayX + bf * 1.15;
    if (isDeck) {
      const sh = new THREE.Shape();
      const nRibs = Math.max(6, Math.floor(lenZ / pitch));
      const zStart = -0.5 * nRibs * pitch;
      const thkSheet = 0.004;
      const ptsTop = [];
      for (let i = 0; i < nRibs; i++) {
        const z0 = zStart + i * pitch;
        ptsTop.push([z0, 0.002]);
        ptsTop.push([z0 + 0.22 * pitch, 0.002]);
        ptsTop.push([z0 + 0.34 * pitch, hr]);
        ptsTop.push([z0 + 0.48 * pitch, hr]);
        ptsTop.push([z0 + 0.51 * pitch, hr - 0.009]);
        ptsTop.push([z0 + 0.55 * pitch, hr - 0.009]);
        ptsTop.push([z0 + 0.58 * pitch, hr]);
        ptsTop.push([z0 + 0.72 * pitch, hr]);
        ptsTop.push([z0 + 0.84 * pitch, 0.002]);
      }
      ptsTop.push([zStart + nRibs * pitch, 0.002]);
      sh.moveTo(ptsTop[0][0], ptsTop[0][1]);
      for (let i = 1; i < ptsTop.length; i++) sh.lineTo(ptsTop[i][0], ptsTop[i][1]);
      for (let i = ptsTop.length - 1; i >= 0; i--) sh.lineTo(ptsTop[i][0], ptsTop[i][1] + thkSheet);
      sh.closePath();

      const deckGeo = new THREE.ExtrudeGeometry(sh, { depth: deckW, bevelEnabled: false });
      // Rotate so shape X (rib direction) -> Z, shape Y -> Y, extrude Z -> X
      deckGeo.rotateY(-Math.PI / 2);
      deckGeo.translate(deckW / 2, 0, 0);
      const deckMesh = new THREE.Mesh(deckGeo, M.deckGalv);
      deckMesh.add(new THREE.LineSegments(new THREE.EdgesGeometry(deckGeo, 25), new THREE.LineBasicMaterial({ color: 0x334155, transparent: true, opacity: 0.4 })));
      _tag(deckMesh, `عرشه فولادی S.A.P.${Math.round(hr*1000)}-${Math.round(pitch*1000)}`, `hr=${Math.round(hr*1000)}mm ≤ 75mm | Pitch=${Math.round(pitch*1000)}mm`, '#dbeafe');
      root.add(deckMesh);
    }

    // ۳) شبکه میلگرد حرارتی دوطرفه (Ø8@15cm) روی کل دهانه تا در بخش برش‌خورده کاملاً نمایان باشد
    const yMesh = hr + tTop - 0.022;
    const barR = 0.005;
    const meshStep = 0.16;
    for (let z = -lenZ / 2 + 0.12; z <= lenZ / 2 - 0.12; z += meshStep) {
      const geoX = new THREE.CylinderGeometry(barR, barR, deckW - 0.08, 8);
      geoX.rotateZ(Math.PI / 2);
      const mX = new THREE.Mesh(geoX, M.rebarX);
      mX.position.set(0, yMesh, z);
      _tag(mX, 'میلگرد حرارتی عرضی Ø8@15cm', 'پوشش بتن ۲۰ میلی‌متر از روی دال', '#22c55e');
      root.add(mX);
    }
    for (let x = -deckW / 2 + 0.10; x <= deckW / 2 - 0.10; x += meshStep) {
      const geoZ = new THREE.CylinderGeometry(barR, barR, lenZ - 0.10, 8);
      geoZ.rotateX(Math.PI / 2);
      const mZ = new THREE.Mesh(geoZ, M.rebarY);
      mZ.position.set(x, yMesh - barR * 1.8, 0);
      _tag(mZ, 'میلگرد حرارتی طولی Ø8@15cm', 'شبکه یکپارچه فوقانی دال بتنی', '#facc15');
      root.add(mZ);
    }

    // ۴) دال بتنی برش‌خورده (Cutaway در سمت چپ برای نمایش هم‌زمان بتن، میلگرد و گل‌میخ!)
    const cutSlabW = deckW * 0.56;
    const slabBox = _box(root, cutSlabW, tTop, lenZ * 0.96, M.concSlab, [-(deckW - cutSlabW) / 2, hr + tTop / 2, 0], 0.32);
    _tag(slabBox, `دال بتنی (f'c=${cp.fc_mpa || 25} MPa)`, `ضخامت رویه=${Math.round(tTop*1000)}mm | پهنای مؤثر be=${Math.round(b.b_eff_mm||1200)}mm`, '#94a3b8');

    // ۵) برشگیرها (گل‌میخ کلاهک‌دار یا ناودانی UPN واقعی) روی هر دو تیر با گام محاسباتی
    const spVis = Math.max(0.18, Math.min(0.62, (b.spacing_mm || 305) / 1000));
    const isChan = (b.connector_type || 'STUD') === 'CHANNEL';
    const isFixed = (b.pin_status || 'Pinned-Pinned') !== 'Pinned-Pinned';
    const pzVis = isFixed ? 0.38 : 0.10;
    const dStud = Math.max(0.014, (cp.stud_diam_mm || 19) / 1000);
    const hStud = Math.min(hr + tTop - 0.015, Math.max(0.08, (cp.stud_height_mm || 115) / 1000));

    for (const bx of [-bayX / 2, +bayX / 2]) {
      for (let z = -lenZ / 2 + pzVis + 0.08; z <= lenZ / 2 - pzVis - 0.08; z += spVis) {
        if (isChan) {
          const chH = Math.min(hr + tTop - 0.02, 0.10);
          const chL = Math.max(0.06, Math.min(bf * 0.85, (cp.channel_length_mm || 100) / 1000));
          const chM = _box(root, chL, chH, 0.045, M.chanOrange, [bx, chH / 2 + 0.002, z], 0.45);
          _tag(chM, `برشگیر ناودانی ${b.connector_label || 'UNP100'}`, `گام @${b.spacing_mm || 305}mm | Qn=${b.qn_single_kN || 0} kN`, '#fb923c');
        } else {
          const offs = (b.studs_per_rib >= 2) ? [-0.032, 0.032] : [0];
          for (const ox of offs) {
            const shGeo = new THREE.CylinderGeometry(dStud / 2, dStud / 2, hStud - 0.010, 12);
            const hdGeo = new THREE.CylinderGeometry(dStud * 0.83, dStud * 0.83, 0.010, 14);
            const shM = new THREE.Mesh(shGeo, M.studGold);
            shM.position.set(bx + ox, (hStud - 0.010) / 2 + 0.003, z);
            const hdM = new THREE.Mesh(hdGeo, M.studGold);
            hdM.position.set(bx + ox, hStud - 0.002, z);
            _tag(shM, `گل‌میخ ${b.connector_label || 'Ø19×115'}`, `گام @${b.spacing_mm || 305}mm | Qn=${b.qn_single_kN || 0} kN (Rg=${b.rg||1}, Rp=${b.rp||0.6})`, '#facc15');
            _tag(hdM, `کلاهک گل‌میخ Ø${Math.round(dStud*1660)}mm`, `پوشش بتن ≥ 15mm (بند ۱۰-۲-۸-۱۰-۸)`, '#facc15');
            root.add(shM, hdM);
          }
        }
      }
      // نمایش ناحیه حفاظت‌شده در دو انتهای تیر قاب خمشی
      if (isFixed) {
        for (const sz of [-1, 1]) {
          const pzB = _box(root, bf * 1.18, d * 1.08, pzVis, M.pzRed, [bx, -d / 2, sz * (lenZ / 2 - pzVis / 2)], 0.25);
          _tag(pzB, 'ناحیه حفاظت‌شده (Protected Zone)', `طول ${b.protected_zone_end_mm || 500}mm — جوش برشگیر ممنوع (بند ۱۰-۳-۲-۱۷-پ)`, '#ef4444');
        }
      }
    }

    labels.push(
      { pos: [+bayX / 2, hr + tTop + 0.10, 0], text: `${b.connector_label || 'Ø19×115'} @${b.spacing_mm || 305}mm`, color: '#facc15' },
      { pos: [-bayX / 2, -d - 0.09, lenZ * 0.35], text: `${b.beam_label || ''} (${b.beam_section || ''})`, color: '#38bdf8' },
      { pos: [-bayX * 0.15, hr + tTop + 0.08, -lenZ * 0.25], text: `Concrete f'c=${cp.fc_mpa||25}MPa (t=${Math.round(tTop*1000)}mm)`, color: '#cbd5e1' }
    );
    if (isFixed) {
      labels.push({ pos: [-bayX / 2, 0.14, lenZ / 2 - pzVis / 2], text: 'Protected Zone (No Studs)', color: '#f87171' });
    }

    const box = new THREE.Box3().setFromObject(root);
    const center = new THREE.Vector3(), size = new THREE.Vector3();
    box.getCenter(center); box.getSize(size);
    const maxDim = Math.max(size.x, size.y, size.z, 1.4);
    return {
      root, labels,
      cameraPos: [center.x + maxDim * 0.92, center.y + maxDim * 0.62, center.z + maxDim * 0.95],
      target: [center.x, center.y, center.z],
    };
  }

  function _buildCftColumn3D(c) {
    const M = _M();
    const root = new THREE.Group();
    const labels = [];

    const H = Math.max(0.25, Math.min(1.25, (c.h_mm || 600) / 1000));
    const B = Math.max(0.25, Math.min(1.00, (c.b_mm || 500) / 1000));
    const t = Math.max(0.015, Math.min(0.08, (c.t_mm || 30) / 1000));
    const colLen = Math.max(1.5, Math.min(2.6, (c.pour_height_m || 2.2) * 0.65));
    const isCirc = (c.shape_kind === 'CIRCULAR');

    if (isCirc) {
      const rOut = H / 2, rIn = Math.max(0.08, rOut - t);
      const outGeo = new THREE.CylinderGeometry(rOut, rOut, colLen, 28, 1, true, 0, Math.PI * 1.45);
      const outM = new THREE.Mesh(outGeo, M.cftSteel);
      _tag(outM, `جداره فولادی ${c.section_name}`, `D=${c.h_mm}mm t=${c.t_mm}mm (${c.axial_class})`, '#38bdf8');
      const coreM = new THREE.Mesh(new THREE.CylinderGeometry(rIn, rIn, colLen * 0.92, 24), M.concSolid);
      coreM.position.y = -colLen * 0.04;
      _tag(coreM, `هسته بتنی C${c.fc_mpa}`, `φPn=${c.phi_pn_kN} kN`, '#cbd5e1');
      root.add(outM, coreM);
    } else {
      const hc = H - 2 * t, bc = B - 2 * t;
      // ۳ دیواره کامل + ۱ دیواره جلو برش‌خورده (Cutaway) تا هسته بتن و دیافراگم سوراخ‌دار دیده شوند!
      _box(root, B, colLen, t, M.cftSteel, [0, 0, -H / 2 + t / 2]);
      _box(root, t, colLen, H, M.cftSteel, [-B / 2 + t / 2, 0, 0]);
      _box(root, t, colLen, H, M.cftSteel, [+B / 2 - t / 2, 0, 0]);
      _box(root, B, colLen * 0.42, t, M.cftSteel, [0, -colLen * 0.29, +H / 2 - t / 2]);

      const core = _box(root, bc - 0.004, colLen * 0.72, hc - 0.004, M.concSolid, [0, -colLen * 0.14, 0], 0.22);
      _tag(core, `هسته بتنی C${c.fc_mpa} داخل ستون CFT`, `φPn=${c.phi_pn_kN} kN | EIeff=${c.ei_eff_kNm2} kN·m²`, '#cbd5e1');

      // دیافراگم پیوستگی داخلی سوراخ‌دار (بند ۱۰-۳-۵-۷-۴: سوراخ مرکزی بتن‌ریزی + ۴ سوراخ هواگیری)
      const dShape = new THREE.Shape();
      dShape.moveTo(-bc / 2, -hc / 2); dShape.lineTo(bc / 2, -hc / 2);
      dShape.lineTo(bc / 2, hc / 2);   dShape.lineTo(-bc / 2, hc / 2);
      dShape.closePath();
      const holeR = Math.min(bc, hc) * 0.26;
      const holePath = new THREE.Path();
      holePath.absarc(0, 0, holeR, 0, Math.PI * 2, true);
      dShape.holes.push(holePath);
      const ventR = Math.max(0.012, Math.min(bc, hc) * 0.055);
      for (const sx of [-1, 1]) for (const sz of [-1, 1]) {
        const vp = new THREE.Path();
        vp.absarc(sx * (bc / 2 - ventR * 2.1), sz * (hc / 2 - ventR * 2.1), ventR, 0, Math.PI * 2, true);
        dShape.holes.push(vp);
      }
      const dGeo = new THREE.ExtrudeGeometry(dShape, { depth: 0.024, bevelEnabled: false });
      dGeo.rotateX(Math.PI / 2);
      const dMesh = new THREE.Mesh(dGeo, M.diaphragmPl);
      dMesh.position.y = colLen * 0.26;
      dMesh.add(new THREE.LineSegments(new THREE.EdgesGeometry(dGeo), new THREE.LineBasicMaterial({ color: 0x0f172a, opacity: 0.45, transparent: true })));
      _tag(dMesh, 'دیافراگم داخلی سوراخ‌دار (بند ۱۰-۳-۵-۷-۴)', `سوراخ مرکزی بتن‌ریزی Ø${Math.round(holeR*2000)}mm + ۴ سوراخ هواگیری گوشه`, '#facc15');
      root.add(dMesh);
    }

    // فلش‌های فشار هیدرواستاتیک بتن تر به جداره‌ها
    for (const dy of [-colLen * 0.28, -colLen * 0.04, colLen * 0.14]) {
      for (const sx of [-1, 1]) {
        const shaft = _box(root, 0.14, 0.018, 0.018, M.hydroArrow, [sx * (B / 2 + 0.09), dy, 0], 0);
        const cone = new THREE.Mesh(new THREE.ConeGeometry(0.032, 0.075, 10), M.hydroArrow);
        cone.rotation.z = sx > 0 ? -Math.PI / 2 : Math.PI / 2;
        cone.position.set(sx * (B / 2 + 0.18), dy, 0);
        _tag(shaft, 'فشار هیدرواستاتیک بتن‌ریزی (۱۰-۲-۸-۱۰-۱۰)', `σ=${c.sigma_max_mpa}/${c.sigma_allow_mpa} MPa | δ=${c.delta_max_mm}/${c.delta_allow_mm} mm | H_max=${c.max_safe_pour_height_m}m`, '#f97316');
        root.add(cone);
      }
    }

    labels.push(
      { pos: [0, colLen * 0.56, 0], text: `${c.section_name} (C${c.fc_mpa} | ${c.axial_class})`, color: '#7dd3fc' },
      { pos: [B / 2 + 0.22, colLen * 0.15, 0], text: `σ=${c.sigma_max_mpa}/${c.sigma_allow_mpa}MPa | H_max=${c.max_safe_pour_height_m}m`, color: '#fb923c' },
      { pos: [0, colLen * 0.30, H / 2 + 0.08], text: 'Perforated Diaphragm (10-3-5-7-4)', color: '#facc15' }
    );

    const box = new THREE.Box3().setFromObject(root);
    const center = new THREE.Vector3(), size = new THREE.Vector3();
    box.getCenter(center); box.getSize(size);
    const maxDim = Math.max(size.x, size.y, size.z, 1.2);
    return {
      root, labels,
      cameraPos: [center.x + maxDim * 1.05, center.y + maxDim * 0.52, center.z + maxDim * 1.12],
      target: [center.x, center.y, center.z],
    };
  }

  function showBeam(hostId, svgHtml, beamData, paramsData) {
    if (typeof ThreeViewers !== 'undefined' && typeof ThreeViewers.showCustom3D === 'function') {
      ThreeViewers.showCustom3D(hostId, svgHtml, _buildCompositeBeam3D, { beam: beamData, params: paramsData });
    } else {
      const el = document.getElementById(hostId);
      if (el) el.innerHTML = svgHtml;
    }
  }

  function showCft(hostId, svgHtml, cftData) {
    if (typeof ThreeViewers !== 'undefined' && typeof ThreeViewers.showCustom3D === 'function') {
      ThreeViewers.showCustom3D(hostId, svgHtml, _buildCftColumn3D, cftData);
    } else {
      const el = document.getElementById(hostId);
      if (el) el.innerHTML = svgHtml;
    }
  }

  return { showBeam, showCft };
})();
