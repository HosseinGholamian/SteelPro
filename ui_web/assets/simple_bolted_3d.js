/* ui_web/assets/simple_bolted_3d.js
 * موتور نمایش سه‌بعدی تعاملی (Three.js) و نمای ۲بعدی مهندسی (SVG) برای تمام ۱۰ خانواده اتصال ساده پیچی
 * منطبق با فصل ۱۶ کتاب اصغری (بخش ۱۶-۱۵-۱ تا ۱۶-۱۵-۸)، AISC 360، مبحث ۱۰ و دیتیل‌های واقعی زاگرس
 */

window.SimpleBolted3D = (() => {
  let _mats = null;
  function _M() {
    if (_mats || typeof window.THREE === 'undefined') return _mats;
    _mats = {
      supportSteel: new THREE.MeshStandardMaterial({ color: 0x475569, metalness: 0.62, roughness: 0.36 }),
      wallConcrete: new THREE.MeshStandardMaterial({ color: 0x64748b, metalness: 0.08, roughness: 0.86, transparent: true, opacity: 0.68 }),
      embedSteel:   new THREE.MeshStandardMaterial({ color: 0x94a3b8, metalness: 0.72, roughness: 0.30 }),
      beamSteel:    new THREE.MeshStandardMaterial({ color: 0x0284c7, metalness: 0.56, roughness: 0.34 }),
      plateOrange:  new THREE.MeshStandardMaterial({ color: 0xf97316, metalness: 0.48, roughness: 0.38 }),
      stiffAmber:   new THREE.MeshStandardMaterial({ color: 0xea580c, metalness: 0.50, roughness: 0.38 }),
      stiffCyan:    new THREE.MeshStandardMaterial({ color: 0x06b6d4, metalness: 0.52, roughness: 0.36 }),
      topClipGreen: new THREE.MeshStandardMaterial({ color: 0x10b981, metalness: 0.48, roughness: 0.42 }),
      boltGold:     new THREE.MeshStandardMaterial({ color: 0xfacc15, metalness: 0.82, roughness: 0.22 }),
      boltSilver:   new THREE.MeshStandardMaterial({ color: 0xe2e8f0, metalness: 0.85, roughness: 0.20 }),
      washerDark:   new THREE.MeshStandardMaterial({ color: 0x1e293b, metalness: 0.75, roughness: 0.30 }),
      slotDark:     new THREE.MeshStandardMaterial({ color: 0x0f172a, metalness: 0.20, roughness: 0.80 }),
      weldRed:      new THREE.MeshStandardMaterial({ color: 0xef4444, emissive: 0x991b1b, emissiveIntensity: 0.60, roughness: 0.36 }),
      weldPink:     new THREE.MeshStandardMaterial({ color: 0xfb7185, emissive: 0x9f1239, emissiveIntensity: 0.50, roughness: 0.38 }),
    };
    return _mats;
  }

  function _tag(obj, title, desc, color = '#38bdf8') {
    if (obj) obj.userData.inspect = { title, desc, color };
    return obj;
  }

  function _box(parent, w, h, d, mat, pos, edgeOpacity = 0.42) {
    const geo = new THREE.BoxGeometry(Math.max(0.002, w), Math.max(0.002, h), Math.max(0.002, d));
    const mesh = new THREE.Mesh(geo, mat);
    if (pos) mesh.position.set(pos[0], pos[1], pos[2]);
    if (edgeOpacity > 0) {
      mesh.add(new THREE.LineSegments(
        new THREE.EdgesGeometry(geo),
        new THREE.LineBasicMaterial({ color: 0x0f172a, transparent: true, opacity: edgeOpacity })
      ));
    }
    parent.add(mesh);
    return mesh;
  }

  function _weldBead(parent, p1, p2, awMm, mat, tagTitle = '', tagDesc = '') {
    const v1 = new THREE.Vector3(p1[0], p1[1], p1[2]);
    const v2 = new THREE.Vector3(p2[0], p2[1], p2[2]);
    const dir = new THREE.Vector3().subVectors(v2, v1);
    const len = dir.length();
    if (len < 0.002) return null;
    const r = Math.max(0.0042, Math.min(0.011, (awMm || 6) / 1000 * 0.80));
    const geo = new THREE.CylinderGeometry(r, r, len, 6);
    const mesh = new THREE.Mesh(geo, mat);
    mesh.position.copy(v1).addScaledVector(dir, 0.5);
    mesh.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), dir.normalize());
    if (tagTitle) _tag(mesh, tagTitle, tagDesc || `بعد جوش گوشه aw=${awMm}mm`, '#ef4444');
    parent.add(mesh);
    return mesh;
  }

  function _addBolt3D(parent, pos, axis, dMm, gripM, matBolt, M, tagTitle = '', tagDesc = '') {
    const gB = new THREE.Group();
    const dM = Math.max(0.012, (dMm || 20) / 1000);
    const rShank = dM * 0.52;
    const rHead = dM * 0.88;
    const hHead = dM * 0.65;
    const rWash = dM * 1.05;
    const hWash = 0.003;
    const grip = Math.max(0.018, gripM || 0.032);
    const shankLen = grip + hHead * 2.2;

    const shank = new THREE.Mesh(new THREE.CylinderGeometry(rShank, rShank, shankLen, 10), matBolt);
    gB.add(shank);
    const head = new THREE.Mesh(new THREE.CylinderGeometry(rHead, rHead, hHead, 6), matBolt);
    head.position.y = grip / 2 + hWash + hHead / 2;
    gB.add(head);
    const nut = new THREE.Mesh(new THREE.CylinderGeometry(rHead, rHead, hHead * 1.15, 6), matBolt);
    nut.position.y = -(grip / 2 + hWash + hHead * 0.57);
    gB.add(nut);
    const w1 = new THREE.Mesh(new THREE.CylinderGeometry(rWash, rWash, hWash, 12), M.washerDark);
    w1.position.y = grip / 2 + hWash / 2;
    gB.add(w1);
    const w2 = new THREE.Mesh(new THREE.CylinderGeometry(rWash, rWash, hWash, 12), M.washerDark);
    w2.position.y = -(grip / 2 + hWash / 2);
    gB.add(w2);

    if (axis === 'z') gB.rotation.x = Math.PI / 2;
    else if (axis === 'x') gB.rotation.z = -Math.PI / 2;
    gB.position.set(pos[0], pos[1], pos[2]);
    if (tagTitle) _tag(gB, tagTitle, tagDesc, '#facc15');
    parent.add(gB);
    return gB;
  }

  function _addTrapezoidStiffener(parent, xFace, yTop, zCenter, bsM, hsM, tsM, mat, title, desc) {
    const sh = new THREE.Shape();
    sh.moveTo(0, 0);
    sh.lineTo(bsM, 0);
    sh.lineTo(bsM, -hsM * 0.38);
    sh.lineTo(bsM * 0.40, -hsM);
    sh.lineTo(0, -hsM);
    sh.closePath();
    const geo = new THREE.ExtrudeGeometry(sh, { depth: tsM, bevelEnabled: false });
    geo.translate(0, 0, -tsM / 2);
    const mesh = new THREE.Mesh(geo, mat);
    mesh.position.set(xFace, yTop, zCenter);
    mesh.add(new THREE.LineSegments(
      new THREE.EdgesGeometry(geo, 15),
      new THREE.LineBasicMaterial({ color: 0x0f172a, transparent: true, opacity: 0.45 })
    ));
    if (title) _tag(mesh, title, desc, '#ea580c');
    parent.add(mesh);
    return mesh;
  }

  function _getBeamDims(grp) {
    const dr = grp.design || grp.design_result || {};
    const bd = dr.beam_dims || grp.beam_dims || {};
    return {
      d:  (bd.d_mm  || 300) / 1000,
      bf: (bd.bf_mm || 150) / 1000,
      tf: (bd.tf_mm || 10.7) / 1000,
      tw: (bd.tw_mm || 7.1) / 1000,
    };
  }

  function _buildBeam(parent, b, x0, len, mat, grp, copeD, copeL, botCopeD = 0) {
    const gBeam = new THREE.Group();
    const yTop = b.d / 2;
    const yBot = -b.d / 2;
    const hw = Math.max(0.02, b.d - 2 * b.tf);
    const isCoped = !!(copeD > 0.005);
    const cL = isCoped ? Math.max(0.06, Math.min(len * 0.45, copeL || 0.12)) : 0;

    if (isCoped) {
      const remTop = Math.max(0.05, len - cL);
      _box(gBeam, remTop, b.tf, b.bf, mat, [x0 + cL + remTop / 2, yTop - b.tf / 2, 0]);
      if (botCopeD > 0.005) {
        _box(gBeam, remTop, b.tf, b.bf, mat, [x0 + cL + remTop / 2, yBot + b.tf / 2, 0]);
      } else {
        _box(gBeam, len, b.tf, b.bf, mat, [x0 + len / 2, yBot + b.tf / 2, 0]);
      }
      const xL = x0, xN = x0 + cL, xR = x0 + len;
      const yWTop = yTop - b.tf, yWBot = yBot + b.tf;
      const yTopC = Math.max(yWBot + 0.04, yTop - copeD);
      const rTop = Math.min(0.015, Math.max(0.005, (yWTop - yTopC) * 0.4));
      const sh = new THREE.Shape();
      sh.moveTo(xL, botCopeD > 0.005 ? Math.min(yTopC - 0.04, yBot + botCopeD) : yWBot);
      if (botCopeD > 0.005) {
        sh.lineTo(xN, Math.min(yTopC - 0.04, yBot + botCopeD));
        sh.lineTo(xN, yWBot);
      }
      sh.lineTo(xR, yWBot);
      sh.lineTo(xR, yWTop);
      sh.lineTo(xN, yWTop);
      sh.lineTo(xN, yTopC + rTop);
      sh.absarc(xN - rTop, yTopC + rTop, rTop, 0, -Math.PI / 2, true);
      sh.lineTo(xL, yTopC);
      sh.closePath();
      const webGeo = new THREE.ExtrudeGeometry(sh, { depth: b.tw, bevelEnabled: false, curveSegments: 8 });
      webGeo.translate(0, 0, -b.tw / 2);
      const wm = new THREE.Mesh(webGeo, mat);
      wm.add(new THREE.LineSegments(new THREE.EdgesGeometry(webGeo, 18), new THREE.LineBasicMaterial({ color: 0x0f172a, transparent: true, opacity: 0.42 })));
      gBeam.add(wm);
    } else {
      _box(gBeam, len, b.tf, b.bf, mat, [x0 + len / 2, yTop - b.tf / 2, 0]);
      _box(gBeam, len, b.tf, b.bf, mat, [x0 + len / 2, yBot + b.tf / 2, 0]);
      _box(gBeam, len, hw, b.tw, mat, [x0 + len / 2, 0, 0]);
    }
    _tag(gBeam, `تیر ${grp.beam_section}`, `d=${Math.round(b.d * 1000)}×bf=${Math.round(b.bf * 1000)}×tf=${(b.tf * 1000).toFixed(1)}×tw=${(b.tw * 1000).toFixed(1)}mm | Ru=${grp.max_ru_kN} kN`, '#38bdf8');
    parent.add(gBeam);
    return gBeam;
  }

  function _buildSupport(parent, grp, b, M) {
    const dr = grp.design || grp.design_result || {};
    const kind = grp.support_kind || dr.support_kind || 'COL_FLANGE';
    const supName = dr.support_section || kind;
    const sd = dr.support_dims || {};
    const gSup = new THREE.Group();
    const hCol = Math.max(0.95, b.d * 2.30);
    let pD = b.d * 1.25, pBf = 0.26, pTf = 0.016, pTw = 0.010, pFlangeProj = 0.0;
    let cDepth = 0.40;

    if (kind === 'BEAM_WEB') {
      pTf = sd.tf_mm > 5 ? sd.tf_mm / 1000 : Math.max(0.012, b.d * 0.035);
      pD = sd.d_mm > 100 ? sd.d_mm / 1000 : Math.max(b.d * 1.20, b.d + 0.08);
      pBf = sd.bf_mm > 60 ? sd.bf_mm / 1000 : Math.max(0.18, pD * 0.40);
      pTw = sd.support_t_mm > 4 ? sd.support_t_mm / 1000 : 0.010;
      pFlangeProj = Math.max(0.04, (pBf - pTw) / 2);
      const pLen = Math.max(1.15, b.bf * 4.8);
      const yTop = b.d / 2;
      _box(gSup, pBf, pTf, pLen, M.supportSteel, [-pTw / 2, yTop - pTf / 2, 0]);
      _box(gSup, pBf, pTf, pLen, M.supportSteel, [-pTw / 2, yTop - pD + pTf / 2, 0]);
      _box(gSup, pTw, pD - 2 * pTf, pLen, M.supportSteel, [-pTw / 2, yTop - pD / 2, 0]);
      _tag(gSup, `تیر اصلی (${supName})`, `d=${Math.round(pD * 1000)}×bf=${Math.round(pBf * 1000)}×tw=${(pTw * 1000).toFixed(1)}mm`, '#94a3b8');
    } else if (kind === 'COL_BOX') {
      cDepth = sd.d_mm > 120 ? sd.d_mm / 1000 : Math.max(0.36, b.bf * 1.6);
      const cW = sd.bf_mm > 120 ? sd.bf_mm / 1000 : cDepth;
      const cT = sd.support_t_mm > 6 ? Math.min(cW * 0.25, sd.support_t_mm / 1000) : 0.020;
      _box(gSup, cT, hCol, cW, M.supportSteel, [-cT / 2, -0.04, 0]);
      _box(gSup, cT, hCol, cW, M.supportSteel, [-cDepth + cT / 2, -0.04, 0]);
      _box(gSup, Math.max(0.01, cDepth - 2 * cT), hCol, cT, M.supportSteel, [-cDepth / 2, -0.04, cW / 2 - cT / 2]);
      _box(gSup, Math.max(0.01, cDepth - 2 * cT), hCol, cT, M.supportSteel, [-cDepth / 2, -0.04, -cW / 2 + cT / 2]);
      _tag(gSup, `ستون جعبه‌ای (${supName})`, `${Math.round(cDepth * 1000)}×${Math.round(cW * 1000)}×${Math.round(cT * 1000)}mm`, '#94a3b8');
    } else if (kind === 'COL_WEB') {
      const cD = sd.d_mm > 120 ? sd.d_mm / 1000 : Math.max(0.34, b.bf * 1.7);
      const cBf = sd.bf_mm > 120 ? sd.bf_mm / 1000 : Math.max(0.30, b.bf * 1.5);
      const cTf = sd.tf_mm > 6 ? sd.tf_mm / 1000 : 0.019;
      const cTw = sd.support_t_mm > 5 ? sd.support_t_mm / 1000 : 0.012;
      cDepth = cBf;
      _box(gSup, cTw, hCol, Math.max(0.04, cD - 2 * cTf), M.supportSteel, [-cTw / 2, -0.04, 0]);
      _box(gSup, cBf, hCol, cTf, M.supportSteel, [-cTw / 2, -0.04, cD / 2 - cTf / 2]);
      _box(gSup, cBf, hCol, cTf, M.supportSteel, [-cTw / 2, -0.04, -cD / 2 + cTf / 2]);
      _tag(gSup, `جان ستون H (${supName})`, `d=${Math.round(cD * 1000)}×bf=${Math.round(cBf * 1000)}×tw=${(cTw * 1000).toFixed(1)}mm`, '#94a3b8');
    } else {
      const cD = sd.d_mm > 120 ? sd.d_mm / 1000 : Math.max(0.34, b.bf * 1.6);
      const cBf = sd.bf_mm > 120 ? sd.bf_mm / 1000 : Math.max(0.30, b.bf * 1.5);
      const cTf = sd.support_t_mm > 6 ? sd.support_t_mm / 1000 : (sd.tf_mm > 6 ? sd.tf_mm / 1000 : 0.020);
      const cTw = Math.max(0.010, cTf * 0.65);
      cDepth = cD;
      _box(gSup, cTf, hCol, cBf, M.supportSteel, [-cTf / 2, -0.04, 0]);
      _box(gSup, cTf, hCol, cBf, M.supportSteel, [-cD + cTf / 2, -0.04, 0]);
      _box(gSup, Math.max(0.02, cD - 2 * cTf), hCol, cTw, M.supportSteel, [-cD / 2, -0.04, 0]);
      _tag(gSup, `بال ستون H (${supName})`, `d=${Math.round(cD * 1000)}×bf=${Math.round(cBf * 1000)}×tf=${(cTf * 1000).toFixed(1)}mm`, '#94a3b8');
    }
    parent.add(gSup);
    const botCopeNeed = (kind === 'BEAM_WEB' && b.d >= pD - 0.025) ? Math.max(0.035, (b.d - pD) + pTf + 0.016) : 0;
    const supportLabel = {
      pos: kind === 'BEAM_WEB' ? [-0.03, b.d / 2 + 0.05, -0.34] : [-Math.min(0.42, cDepth * 0.45), Math.min(hCol * 0.34, b.d * 0.72 + 0.06), 0],
      text: `${kind === 'BEAM_WEB' ? 'تیر اصلی' : 'ستون'}: ${supName}`,
      color: '#cbd5e1',
    };
    return { pD, pBf, pTf, pTw, pFlangeProj, botCopeNeed, supportLabel };
  }

  function _finalize(root, labels, camDistFactor = 1.40) {
    const box = new THREE.Box3().setFromObject(root);
    const center = new THREE.Vector3();
    const size = new THREE.Vector3();
    box.getCenter(center);
    box.getSize(size);
    const maxDim = Math.max(size.x, size.y, size.z, 0.55);
    return {
      root,
      labels,
      cameraPos: [center.x + maxDim * camDistFactor * 0.86, center.y + maxDim * camDistFactor * 0.46, center.z + maxDim * camDistFactor * 0.94],
      target: [center.x + 0.06, center.y, center.z],
    };
  }

  function _buildBoltedConnection3D(grp) {
    const M = _M();
    const root = new THREE.Group();
    const dr = grp.design || grp.design_result || {};
    const g = dr.geometry || {};
    const ct = grp.conn_type || dr.conn_type || 'BOLT_SHEAR_TAB';
    const b = _getBeamDims(grp);
    const bGrade = (dr.bolt_grade || '10.9').toUpperCase();
    const boltMat = (bGrade === '10.9' || bGrade === 'A490') ? M.boltGold : M.boltSilver;
    const labels = [];

    const sup = _buildSupport(root, grp, b, M);
    labels.push(sup.supportLabel);

    const gapM = (g.gap_mm !== undefined ? g.gap_mm : 15) / 1000;
    const beamLen = Math.max(0.70, b.d * 1.9);
    const isCoped = !!grp.is_coped_top && ct !== 'BOLT_DBL_PLATE';
    const copeD = isCoped ? Math.max(0.032, (g.cope_depth_mm || 35) / 1000) : 0;
    const copeL = isCoped ? Math.max(sup.pFlangeProj + 0.03, (g.cope_length_mm || 110) / 1000) : 0;

    if (ct === 'BOLT_DBL_PLATE') {
      const bPl = (g.b_mm || 175) / 1000;
      const hPl = (g.h_mm || 250) / 1000;
      const tPl = (g.t_mm || 10) / 1000;
      const tSt = (g.t_stiff_mm || 10) / 1000;
      const hSt = Math.min(sup.pD - 2 * sup.pTf - 0.004, Math.max(hPl + 0.06, (g.h_stiff_mm || 300) / 1000));
      const F1 = (g.F1_mm || 40) / 1000;
      const F2 = (g.F2_mm || 95) / 1000;
      const F4 = (g.F4_mm || 65) / 1000;
      const nR = g.n_bolts_per_col || 4;
      const dB = g.d_b_mm || 20;

      const xStLen = Math.max(sup.pFlangeProj + 0.02, F1 + F2 * 0.52);
      const yStCent = b.d / 2 - sup.pD / 2;
      const stMesh = _box(root, xStLen, hSt, tSt, M.stiffCyan, [xStLen / 2, yStCent, 0]);
      _tag(stMesh, `سخت‌کننده جان تیر اصلی (PL t=${g.t_stiff_mm}mm)`, `جوش دوطرفه به جان و بال تیر اصلی (aw=${g.aw_stiff_mm}mm)`, '#06b6d4');
      for (const sgn of [-1, 1]) {
        _weldBead(root, [0.003, yStCent - hSt / 2, sgn * tSt / 2], [0.003, yStCent + hSt / 2, sgn * tSt / 2], g.aw_stiff_mm || 6, M.weldRed, `جوش سخت‌کننده (2×aw=${g.aw_stiff_mm}mm)`);
      }

      const xBeam0 = xStLen + gapM;
      _buildBeam(root, b, xBeam0, beamLen, M.beamSteel, grp, 0, 0, 0);

      const xPlMid = xStLen + gapM / 2;
      const tMid = Math.max(b.tw, tSt);
      for (const sgn of [-1, 1]) {
        const pl = _box(root, bPl, hPl, tPl, M.plateOrange, [xPlMid, 0, sgn * (tMid / 2 + tPl / 2)]);
        _tag(pl, `دوورقه اتصال (2×PL ${g.h_mm}×${g.b_mm}×${g.t_mm})`, `F1=${g.F1_mm} | F2=${g.F2_mm} | F3=${g.F3_mm} | F4=${g.F4_mm} mm`, '#f97316');
      }
      const xCols = [xPlMid - F2 / 2, xPlMid + F2 / 2];
      for (const xc of xCols) {
        for (let i = 0; i < nR; i++) {
          const yB = (i - (nR - 1) / 2) * F4;
          _addBolt3D(root, [xc, yB, 0], 'z', dB, tMid + 2 * tPl, boltMat, M, `پیچ دوبرشه ${g.bolt_name} (${bGrade})`, `2×${nR} عدد | گام قائم F4=${g.F4_mm}mm`);
        }
      }
      labels.push(
        { pos: [xPlMid, hPl / 2 + 0.055, tMid / 2 + tPl + 0.04], text: `2×PL ${g.h_mm}×${g.b_mm}×${g.t_mm} | ${dr.bolt_spec}`, color: '#fb923c' },
        { pos: [xStLen * 0.45, -hPl / 2 - 0.04, 0.04], text: `Stiffener t=${g.t_stiff_mm}mm (aw=${g.aw_stiff_mm}mm)`, color: '#22d3ee' },
        { pos: [xBeam0 + beamLen * 0.55, b.d * 0.45, 0], text: `تیر: ${grp.beam_section} (Ru=${grp.max_ru_kN} kN)`, color: '#38bdf8' }
      );
      return _finalize(root, labels, 1.38);
    }

    if (ct === 'BOLT_SHEAR_TAB' || ct === 'BOLT_SKEW_TAB') {
      const angDeg = ct === 'BOLT_SKEW_TAB' ? (g.skew_angle_deg || grp.skew_bucket_deg || 20) : 0;
      const gRot = new THREE.Group();
      gRot.rotation.y = -angDeg * Math.PI / 180;
      root.add(gRot);

      const LM = (g.L_mm || 210) / 1000;
      const bPl = (g.b_pl_mm || 100) / 1000;
      const tpM = (g.tp_mm || 10) / 1000;
      const aM = (g.a_mm || 55) / 1000;
      const sM = (g.s_mm || 65) / 1000;
      const sHM = (g.s_h_mm || 65) / 1000;
      const nR = g.n_rows || 3;
      const nC = g.n_cols || 1;
      const dB = g.d_b_mm || 20;
      const awS = g.aw_sup_mm || 8;
      const xBeam0 = Math.max(gapM, aM - (nC === 2 ? sHM / 2 : 0) - (g.le_h_mm || 40) / 1000);

      _buildBeam(gRot, b, xBeam0, beamLen, M.beamSteel, grp, copeD, copeL, sup.botCopeNeed);
      const pl = _box(gRot, bPl, LM, tpM, M.plateOrange, [bPl / 2, 0, b.tw / 2 + tpM / 2]);
      _tag(pl, `ورق تکی جان (PL ${g.L_mm}×${g.b_pl_mm}×${g.tp_mm})`, `a=${g.a_mm}mm | e=${g.e_mm}mm | ${g.is_conventional ? 'متداول ۱۶-۱۶' : 'گسترش‌یافته'}`, '#f97316');

      for (const sgn of [-1, 1]) {
        _weldBead(gRot, [0.003, -LM / 2, b.tw / 2 + tpM / 2 + sgn * tpM / 2], [0.003, LM / 2, b.tw / 2 + tpM / 2 + sgn * tpM / 2], awS, M.weldRed, `جوش دوطرفه ورق تکی (2×aw=${awS}mm)`);
      }
      for (let c = 0; c < nC; c++) {
        const xc = aM + (nC === 2 ? (c - 0.5) * sHM : 0);
        for (let r = 0; r < nR; r++) {
          const yB = (r - (nR - 1) / 2) * sM;
          _addBolt3D(gRot, [xc, yB, tpM / 2], 'z', dB, b.tw + tpM, boltMat, M, `پیچ ${g.bolt_name} (${bGrade})`, `${nR}×${nC} عدد | e=${g.e_mm}mm`);
        }
      }
      labels.push(
        { pos: [bPl * 0.65, LM / 2 + 0.05, b.tw / 2 + tpM + 0.04], text: `${dr.primary_spec} | ${dr.bolt_spec}`, color: '#fb923c' },
        { pos: [0.03, -LM / 2 - 0.04, b.tw / 2 + 0.03], text: `Sup Weld: 2×aw=${awS}mm`, color: '#f87171' },
        { pos: [xBeam0 + beamLen * 0.55, b.d * 0.45, 0], text: `تیر: ${grp.beam_section} (Ru=${grp.max_ru_kN} kN)`, color: '#38bdf8' }
      );
      return _finalize(root, labels, 1.38);
    }

    if (ct === 'BOLT_2L_ALL' || ct === 'BOLT_2L_WB' || ct === 'BOLT_1L') {
      _buildBeam(root, b, gapM, beamLen, M.beamSteel, grp, copeD, copeL, sup.botCopeNeed);
      const legM = (g.leg_mm || 90) / 1000;
      const tM = (g.t_a_mm || 8) / 1000;
      const LM = (g.L_mm || 200) / 1000;
      const nR = g.n_rows || 3;
      const sM = (g.s_mm || 65) / 1000;
      const leH = (g.le_h_mm || 35) / 1000;
      const dB = g.d_b_mm || 20;
      const variant = g.variant || (ct === 'BOLT_2L_ALL' ? 'ALL_BOLTED' : 'WELD_SUP_BOLT_WEB');
      const sides = ct === 'BOLT_1L' ? [1] : [-1, 1];

      for (const sgn of sides) {
        const zW = sgn * (b.tw / 2);
        const gA = new THREE.Group();
        _box(gA, legM, LM, tM, M.plateOrange, [legM / 2, 0, zW + sgn * (tM / 2)]);
        _box(gA, tM, LM, legM - tM, M.plateOrange, [tM / 2, 0, zW + sgn * (tM + (legM - tM) / 2)]);
        _tag(gA, `${ct === 'BOLT_1L' ? 'نبشی تک' : 'نبشی دوبل'} ${dr.primary_spec}`, `${dr.bolt_spec} | ${dr.weld_spec}`, '#f97316');
        root.add(gA);

        if (variant === 'WELD_SUP_BOLT_WEB') {
          const awB = g.awB_mm || 6;
          const retC = (g.return_c_mm || 14) / 1000;
          const zOut = zW + sgn * legM;
          _weldBead(root, [0.003, -LM / 2, zOut], [0.003, LM / 2, zOut], awB, M.weldRed, `جوش B به تکیه‌گاه (aw=${awB}mm)`);
          _weldBead(root, [0.003, LM / 2, zOut], [0.003, LM / 2, zOut - sgn * Math.min(legM * 0.55, retC)], awB, M.weldRed);
          if (ct === 'BOLT_1L') {
            _weldBead(root, [0.003, -LM / 2, zOut], [0.003, -LM / 2, zW], awB, M.weldRed);
          }
        } else {
          const zBoltB = zW + sgn * (legM - leH * 0.85);
          for (let r = 0; r < nR; r++) {
            const yB = (r - (nR - 1) / 2) * sM;
            _addBolt3D(root, [tM / 2, yB, zBoltB], 'x', dB, tM + 0.014, boltMat, M, `پیچ B (تکیه‌گاه — ${g.bolt_name})`, `${bGrade}`);
          }
        }

        if (variant === 'WELD_WEB_BOLT_SUP') {
          const awA = g.awA_mm || 6;
          const zWW = zW + sgn * tM;
          _weldBead(root, [gapM, LM / 2, zWW], [legM, LM / 2, zWW], awA, M.weldRed, `جوش C-شکل A (aw=${awA}mm)`);
          _weldBead(root, [legM, LM / 2, zWW], [legM, -LM / 2, zWW], awA, M.weldRed);
          _weldBead(root, [gapM, -LM / 2, zWW], [legM, -LM / 2, zWW], awA, M.weldRed);
        }
      }
      if (variant !== 'WELD_WEB_BOLT_SUP') {
        const xBoltA = Math.min(legM - 0.022, (g.a_mm || (gapM * 1000 + leH * 1000)) / 1000);
        const gripA = ct === 'BOLT_1L' ? (b.tw + tM) : (b.tw + 2 * tM);
        const zCentA = ct === 'BOLT_1L' ? (tM / 2) : 0;
        for (let r = 0; r < nR; r++) {
          const yB = (r - (nR - 1) / 2) * sM;
          _addBolt3D(root, [xBoltA, yB, zCentA], 'z', dB, gripA, boltMat, M, `پیچ A (جان تیر — ${g.bolt_name})`, `${ct === 'BOLT_1L' ? 'تک‌برشه' : 'دوبرشه'} | ${bGrade}`);
        }
      }
      labels.push(
        { pos: [legM * 0.85, LM / 2 + 0.055, b.tw / 2 + legM * 0.5], text: `${dr.primary_spec} | ${dr.bolt_spec}`, color: '#fb923c' },
        { pos: [gapM + beamLen * 0.55, b.d * 0.45, 0], text: `تیر: ${grp.beam_section} (Ru=${grp.max_ru_kN} kN)`, color: '#38bdf8' }
      );
      return _finalize(root, labels, 1.38);
    }

    if (ct === 'BOLT_TEE') {
      _buildBeam(root, b, gapM, beamLen, M.beamSteel, grp, copeD, copeL, sup.botCopeNeed);
      const bfT = (g.bf_mm || 91) / 1000;
      const tfT = (g.tf_mm || 8) / 1000;
      const tsT = (g.ts_mm || 5.3) / 1000;
      const stL = (g.stem_len_mm || 90) / 1000;
      const LM = (g.L_mm || 250) / 1000;
      const nR = g.n_rows || 4;
      const sM = (g.s_mm || 65) / 1000;
      const aM = (g.a_mm || 55) / 1000;
      const dB = g.d_b_mm || 16;
      const awB = g.awB_mm || 6;
      const retC = (g.return_c_mm || 12) / 1000;

      const zOff = b.tw / 2 + tsT / 2;
      const gT = new THREE.Group();
      _box(gT, tfT, LM, bfT, M.plateOrange, [tfT / 2, 0, zOff]);
      _box(gT, stL - tfT, LM, tsT, M.plateOrange, [tfT + (stL - tfT) / 2, 0, zOff]);
      _tag(gT, `سپری ${g.tee_name} (L=${g.L_mm}mm)`, `جوش B: 2×aw=${awB}mm (+Ret ${g.return_c_mm}mm) | پیچ A: ${nR}×${g.bolt_name}`, '#f97316');
      root.add(gT);

      for (const sgn of [-1, 1]) {
        const zEdge = zOff + sgn * bfT / 2;
        _weldBead(root, [0.003, -LM / 2, zEdge], [0.003, LM / 2, zEdge], awB, M.weldRed, `جوش بال سپری (2×aw=${awB}mm)`);
        _weldBead(root, [0.003, LM / 2, zEdge], [0.003, LM / 2, zEdge - sgn * retC], awB, M.weldRed);
      }
      for (let r = 0; r < nR; r++) {
        const yB = (r - (nR - 1) / 2) * sM;
        _addBolt3D(root, [Math.min(stL - 0.022, aM), yB, tsT / 2], 'z', dB, b.tw + tsT, boltMat, M, `پیچ جان سپری ${g.bolt_name}`, `a=${g.a_mm}mm | ${bGrade}`);
      }
      labels.push(
        { pos: [stL * 0.7, LM / 2 + 0.055, bfT * 0.6], text: `${dr.primary_spec} | ${dr.bolt_spec}`, color: '#fb923c' },
        { pos: [gapM + beamLen * 0.55, b.d * 0.45, 0], text: `تیر: ${grp.beam_section} (Ru=${grp.max_ru_kN} kN)`, color: '#38bdf8' }
      );
      return _finalize(root, labels, 1.38);
    }

    if (ct === 'BOLT_ENDPLATE') {
      const LM = (g.L_mm || 200) / 1000;
      const bEp = (g.b_ep_mm || 150) / 1000;
      const tpM = (g.tp_mm || 10) / 1000;
      const gM = (g.g_mm || 80) / 1000;
      const nR = g.n_rows || 3;
      const sM = (g.s_mm || 65) / 1000;
      const dB = g.d_b_mm || 16;
      const awW = g.aw_web_mm || 6;

      _buildBeam(root, b, tpM, beamLen, M.beamSteel, grp, copeD, copeL, sup.botCopeNeed);
      const ep = _box(root, tpM, LM, bEp, M.plateOrange, [tpM / 2, 0, 0]);
      _tag(ep, `ورق انتهایی برشی (PL ${g.L_mm}×${g.b_ep_mm}×${g.tp_mm})`, `گام افقی g=${g.g_mm}mm | جوش دوطرفه بدون برگشت aw=${awW}mm`, '#f97316');

      for (const sgn of [-1, 1]) {
        _weldBead(root, [tpM + 0.002, -LM / 2, sgn * b.tw / 2], [tpM + 0.002, LM / 2, sgn * b.tw / 2], awW, M.weldRed, `جوش دوطرفه به جان (2×aw=${awW}mm — بدون برگشت)`);
        for (let r = 0; r < nR; r++) {
          const yB = (r - (nR - 1) / 2) * sM;
          _addBolt3D(root, [tpM / 2, yB, sgn * gM / 2], 'x', dB, tpM + 0.016, boltMat, M, `پیچ ورق انتهایی ${g.bolt_name}`, `2×${nR} عدد | ${bGrade}`);
        }
      }
      labels.push(
        { pos: [tpM + 0.02, LM / 2 + 0.055, bEp * 0.55], text: `${dr.primary_spec} | ${dr.bolt_spec}`, color: '#fb923c' },
        { pos: [tpM + beamLen * 0.55, b.d * 0.45, 0], text: `تیر: ${grp.beam_section} (Ru=${grp.max_ru_kN} kN)`, color: '#38bdf8' }
      );
      return _finalize(root, labels, 1.38);
    }

    _buildBeam(root, b, gapM, beamLen, M.beamSteel, grp, 0, 0, 0);
    const topLeg = 0.080, topT = 0.008, topW = Math.min(b.bf, 0.14);
    const gTop = new THREE.Group();
    _box(gTop, topLeg, topT, topW, M.topClipGreen, [topLeg / 2, b.d / 2 + topT / 2, 0]);
    _box(gTop, topT, topLeg - topT, topW, M.topClipGreen, [topT / 2, b.d / 2 + topT + (topLeg - topT) / 2, 0]);
    _tag(gTop, 'نبشی مهار فوقانی L80×8 (سوراخ لوبیایی قائم)', 'غیرمحاسباتی — مهار جانبی بال فشاری با سوراخ لوبیایی قائم روی ساق عمودی برای چرخش آزاد مفصل', '#10b981');
    root.add(gTop);
    for (const sgn of [-1, 1]) {
      _addBolt3D(root, [gapM + 0.035, b.d / 2, sgn * topW * 0.30], 'y', 16, topT + b.tf, M.boltSilver, M, 'پیچ نصب M16 (بال فوقانی)');
      _box(root, 0.004, 0.028, 0.012, M.slotDark, [topT + 0.001, b.d / 2 + topLeg * 0.55, sgn * topW * 0.30], 0);
      _addBolt3D(root, [topT / 2, b.d / 2 + topLeg * 0.55, sgn * topW * 0.30], 'x', 16, topT + 0.014, M.boltSilver, M, 'پیچ M16 در سوراخ لوبیایی قائم (V-Slot)');
    }

    const yBot = -b.d / 2;
    if (ct === 'BOLT_SEAT') {
      const legM = (g.leg_mm || 120) / 1000;
      const tM = (g.t_a_mm || 10) / 1000;
      const Lseat = (g.L_seat_mm || 160) / 1000;
      const gSeat = new THREE.Group();
      _box(gSeat, legM, tM, Lseat, M.plateOrange, [legM / 2, yBot - tM / 2, 0]);
      _box(gSeat, tM, legM - tM, Lseat, M.plateOrange, [tM / 2, yBot - tM - (legM - tM) / 2, 0]);
      _tag(gSeat, `نبشی نشیمن ${g.seat_angle} (L=${g.L_seat_mm}mm)`, `N=${g.N_mm}mm | ef=${g.ef_mm}mm | ${dr.bolt_spec}`, '#f97316');
      root.add(gSeat);
      for (const sgn of [-1, 1]) {
        _addBolt3D(root, [gapM + Math.min(0.055, (legM - gapM) * 0.55), yBot, sgn * Math.min(b.bf * 0.32, Lseat * 0.32)], 'y', 16, tM + b.tf, M.boltSilver, M, 'پیچ نصب M16 بال تحتانی');
      }
      if (g.variant === 'WELD_SUP_BOLT_BM') {
        const awC = g.aw_col_mm || 8;
        for (const sgn of [-1, 1]) {
          _weldBead(root, [0.003, yBot - legM, sgn * Lseat / 2], [0.003, yBot, sgn * Lseat / 2], awC, M.weldRed, `جوش نشیمن به ستون (2×aw=${awC}mm)`);
        }
      } else {
        const nRv = g.n_rows_v || 2;
        const sV = (g.s_v_mm || 50) / 1000;
        const dB = g.d_b_mm || 16;
        for (let r = 0; r < nRv; r++) {
          const yB = yBot - legM / 2 + ((nRv - 1) / 2 - r) * sV;
          for (const sgn of [-1, 1]) {
            _addBolt3D(root, [tM / 2, yB, sgn * Lseat * 0.28], 'x', dB, tM + 0.016, boltMat, M, `پیچ نشیمن ${g.bolt_name} (${bGrade})`, 'تحت برش و کشش ناشی از خروج از مرکزیت ef');
          }
        }
      }
      labels.push(
        { pos: [topLeg * 0.7, b.d / 2 + topLeg + 0.04, 0], text: 'Top L80×8 (V-Slot)', color: '#10b981' },
        { pos: [legM * 0.6, yBot - legM * 0.65, Lseat * 0.58], text: `${dr.primary_spec} | ${dr.bolt_spec}`, color: '#fb923c' }
      );
      return _finalize(root, labels, 1.38);
    }

    const wSeat = (g.w_seat_mm || 240) / 1000;
    const bsM = (g.bs_mm || 220) / 1000;
    const tpM = (g.tp_mm || 20) / 1000;
    const hsM = (g.hs_mm || 350) / 1000;
    const tsM = (g.ts_mm || 20) / 1000;
    const nSt = g.n_stiffeners || 1;
    const sIn = (g.inner_gap_mm || 100) / 1000;
    const awC = g.aw_col_mm || 10;

    const sp = _box(root, bsM, tpM, wSeat, M.plateOrange, [bsM / 2, yBot - tpM / 2, 0]);
    _tag(sp, `ورق نشیمن افقی (PL ${g.w_seat_mm}×${g.bs_mm}×${g.tp_mm})`, `N=${g.N_mm}mm | 2×M16 پیچ تثبیت بال تحتانی`, '#f97316');
    for (const sgn of [-1, 1]) {
      _addBolt3D(root, [gapM + Math.min(0.09, (bsM - gapM) * 0.55), yBot, sgn * Math.min(b.bf * 0.32, wSeat * 0.34)], 'y', 16, tpM + b.tf, M.boltSilver, M, 'پیچ نصب M16 بال تحتانی به ورق نشیمن');
    }

    const zList = nSt === 1 ? [0] : (nSt === 2 ? [-(sIn + tsM) / 2, (sIn + tsM) / 2] : [-(sIn + tsM), 0, (sIn + tsM)]);
    for (const zp of zList) {
      _addTrapezoidStiffener(root, 0, yBot - tpM, zp, bsM * 0.96, hsM, tsM, M.stiffAmber, `سخت‌کننده ذوزنقه‌ای (${nSt}×PL ${g.hs_mm}×${g.bs_mm}×${g.ts_mm})`, `جوش دوطرفه aw=${awC}mm`);
      for (const sgn of [-1, 1]) {
        _weldBead(root, [0.003, yBot - tpM, zp + sgn * tsM / 2], [0.003, yBot - tpM - hsM, zp + sgn * tsM / 2], awC, M.weldRed);
        _weldBead(root, [0.003, yBot - tpM - 0.002, zp + sgn * tsM / 2], [bsM * 0.94, yBot - tpM - 0.002, zp + sgn * tsM / 2], awC, M.weldPink);
      }
    }

    if (g.include_web_plate) {
      const hWp = (g.web_plate_h_mm || 240) / 1000;
      const bWp = (g.web_plate_b_mm || 95) / 1000;
      const tWp = (g.web_plate_t_mm || 10) / 1000;
      const nWb = g.web_bolt_count || 4;
      const sWb = (g.web_bolt_s_mm || 60) / 1000;
      const wpMesh = _box(root, bWp, hWp, tWp, M.stiffCyan, [bWp / 2, 0, b.tw / 2 + tWp / 2]);
      _tag(wpMesh, `ورق جان پیچی (PLATE-3: PL ${g.web_plate_h_mm}×${g.web_plate_b_mm}×${g.web_plate_t_mm})`, `${nWb}×${g.web_bolt_name} — نگهداری جان تیر و نصب سریع (سبک زاگرس)`, '#06b6d4');
      for (let r = 0; r < nWb; r++) {
        const yB = (r - (nWb - 1) / 2) * sWb;
        _addBolt3D(root, [gapM + (bWp - gapM) * 0.52, yB, tWp / 2], 'z', g.web_bolt_name === 'M20' ? 20 : 16, b.tw + tWp, boltMat, M, `پیچ ورق جان ${g.web_bolt_name}`);
      }
    }

    labels.push(
      { pos: [topLeg * 0.7, b.d / 2 + topLeg + 0.04, 0], text: 'Top L80×8 (V-Slot)', color: '#10b981' },
      { pos: [bsM * 0.55, yBot - tpM - hsM * 0.52, wSeat * 0.58], text: `${dr.primary_spec} | aw=${awC}mm`, color: '#fb923c' },
      { pos: [gapM + beamLen * 0.58, b.d * 0.45, 0], text: `تیر: ${grp.beam_section} (Ru=${grp.max_ru_kN} kN)`, color: '#38bdf8' }
    );
    return _finalize(root, labels, 1.40);
  }

  function drawBoltedSVG(grp) {
    const dr = grp.design || grp.design_result || {};
    const ct = grp.conn_type || dr.conn_type || '';
    return `<svg viewBox="0 0 680 340" style="width:100%;height:100%;background:#0b1120;border-radius:8px;">
      <rect x="40" y="30" width="95" height="280" fill="#334155" stroke="#94a3b8" stroke-width="2"/>
      <rect x="150" y="95" width="460" height="150" fill="#0369a1" fill-opacity="0.35" stroke="#38bdf8" stroke-width="2"/>
      <line x1="150" y1="112" x2="610" y2="112" stroke="#38bdf8" stroke-width="1.5"/>
      <line x1="150" y1="228" x2="610" y2="228" stroke="#38bdf8" stroke-width="1.5"/>
      <rect x="135" y="118" width="90" height="104" fill="#f97316" fill-opacity="0.65" stroke="#fb923c" stroke-width="2"/>
      ${[140, 170, 200].map(cy => `<circle cx="188" cy="${cy}" r="6" fill="#facc15" stroke="#0f172a" stroke-width="1.5"/>`).join('')}
      <text x="340" y="36" fill="#e2e8f0" font-size="14" font-weight="700" text-anchor="middle">${grp.type_id} — ${grp.conn_title_fa || ct}</text>
      <text x="340" y="58" fill="#fb923c" font-size="12" text-anchor="middle">${dr.primary_spec || ''} | ${dr.bolt_spec || ''}</text>
      <text x="340" y="324" fill="#94a3b8" font-size="11" text-anchor="middle">مقطع: ${grp.beam_section} | Ru=${grp.max_ru_kN} kN | Max DCR=${dr.max_dcr || 0} | ${dr.weld_spec || ''}</text>
    </svg>`;
  }

  function show(hostId, grp) {
    const fallbackSvg = drawBoltedSVG(grp);
    if (typeof ThreeViewers !== 'undefined' && typeof ThreeViewers.showCustom3D === 'function') {
      ThreeViewers.showCustom3D(hostId, fallbackSvg, _buildBoltedConnection3D, grp);
    } else if (typeof ThreeViewers !== 'undefined' && typeof ThreeViewers.show2DZoomable === 'function') {
      ThreeViewers.show2DZoomable(hostId, fallbackSvg);
    }
  }

  return { show, drawBoltedSVG };
})();
