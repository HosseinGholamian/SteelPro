/* ui_web/assets/stair_3d.js  (نسخه ۳ — شمشیری Z پیوسته فارسی‌بُر، اتصالات دقیق در مدل کل، انطباق ۵ دیتیل با سیستم سقف، و نقشه‌های ۲بعدی مهندسی)
   موتور کامل نمایش ۳بعدی Three.js و ۲بعدی اتوکدی راهپله فولادی (SteelConnPro v2.0)
*/

window.Stair3D = (() => {
  const PROF_MM = {
    IPE120: [120, 64, 6.3, 4.4], IPE140: [140, 73, 6.9, 4.7], IPE160: [160, 82, 7.4, 5.0],
    IPE180: [180, 91, 8.0, 5.3], IPE200: [200, 100, 8.5, 5.6], IPE220: [220, 110, 9.2, 5.9],
    IPE240: [240, 120, 9.8, 6.2], IPE270: [270, 135, 10.2, 6.6], IPE300: [300, 150, 10.7, 7.1],
    UNP160: [160, 65, 10.5, 7.5], UNP180: [180, 70, 11.0, 8.0], UNP200: [200, 75, 11.5, 8.5],
    UNP220: [220, 80, 12.5, 9.0], UNP240: [240, 85, 13.0, 9.5], UNP260: [260, 90, 14.0, 10.0],
  };

  let _showFinish = true;
  let _lastCall = null;

  function _profDimsM(name) {
    const p = PROF_MM[String(name || 'IPE180').toUpperCase()] || [180, 91, 8.0, 5.3];
    return { d: p[0] / 1000, bf: p[1] / 1000, tf: p[2] / 1000, tw: p[3] / 1000, isU: String(name || '').startsWith('UNP') };
  }

  let _mats = null;
  function _M() {
    if (_mats || typeof window.THREE === 'undefined') return _mats;
    _mats = {
      colSteel:    new THREE.MeshStandardMaterial({ color: 0x334155, metalness: 0.62, roughness: 0.36 }),
      beamSteel:   new THREE.MeshStandardMaterial({ color: 0x1e40af, metalness: 0.58, roughness: 0.38 }),
      strSteel:    new THREE.MeshStandardMaterial({ color: 0x0284c7, metalness: 0.56, roughness: 0.35 }),
      tieSteel:    new THREE.MeshStandardMaterial({ color: 0x06b6d4, metalness: 0.58, roughness: 0.35 }),
      plateAmber:  new THREE.MeshStandardMaterial({ color: 0xd97706, metalness: 0.52, roughness: 0.40 }),
      plateOrange: new THREE.MeshStandardMaterial({ color: 0xea580c, metalness: 0.48, roughness: 0.42 }),
      plateGreen:  new THREE.MeshStandardMaterial({ color: 0x059669, metalness: 0.45, roughness: 0.44 }),
      weldRed:     new THREE.MeshStandardMaterial({ color: 0xef4444, emissive: 0x991b1b, emissiveIntensity: 0.55, roughness: 0.40 }),
      boltMat:     new THREE.MeshStandardMaterial({ color: 0xe2e8f0, metalness: 0.85, roughness: 0.22 }),
      rebarMat:    new THREE.MeshStandardMaterial({ color: 0x94a3b8, metalness: 0.80, roughness: 0.28 }),
      deckGalv:    new THREE.MeshStandardMaterial({ color: 0xb91c1c, metalness: 0.55, roughness: 0.40 }),
      brickMat:    new THREE.MeshStandardMaterial({ color: 0xb45309, metalness: 0.05, roughness: 0.86 }),
      mortarMat:   new THREE.MeshStandardMaterial({ color: 0xd6d3d1, metalness: 0.04, roughness: 0.90 }),
      treadStone:  new THREE.MeshStandardMaterial({ color: 0xe2c799, metalness: 0.08, roughness: 0.64 }),
      riserStone:  new THREE.MeshStandardMaterial({ color: 0xc9a875, metalness: 0.08, roughness: 0.72 }),
      skirtingMat: new THREE.MeshStandardMaterial({ color: 0x92400e, metalness: 0.10, roughness: 0.68 }),
      stepConc:    new THREE.MeshStandardMaterial({ color: 0x94a3b8, metalness: 0.06, roughness: 0.82 }),
      slabTrans:   new THREE.MeshStandardMaterial({ color: 0x94a3b8, roughness: 0.84, metalness: 0.05, transparent: true, opacity: 0.30, side: THREE.DoubleSide }),
      finishTrans: new THREE.MeshStandardMaterial({ color: 0xe2c799, roughness: 0.70, metalness: 0.05, transparent: true, opacity: 0.55, side: THREE.DoubleSide }),
      wallTrans:   new THREE.MeshStandardMaterial({ color: 0x64748b, roughness: 0.88, metalness: 0.05, transparent: true, opacity: 0.28, side: THREE.DoubleSide }),
      foamGap:     new THREE.MeshStandardMaterial({ color: 0x10b981, emissive: 0x065f46, emissiveIntensity: 0.40, roughness: 0.90, transparent: true, opacity: 0.85 }),
      ceilMat:     new THREE.MeshStandardMaterial({ color: 0xa855f7, roughness: 0.90, metalness: 0.05, transparent: true, opacity: 0.20, side: THREE.DoubleSide }),
      railMat:     new THREE.MeshStandardMaterial({ color: 0xdbeafe, metalness: 0.82, roughness: 0.22 }),
      railPost:    new THREE.MeshStandardMaterial({ color: 0x64748b, metalness: 0.75, roughness: 0.30 }),
    };
    return _mats;
  }

  function _tag(obj, title, desc, color = '#38bdf8') {
    if (obj) obj.userData.inspect = { title, desc, color };
    return obj;
  }

  function _box(parent, w, h, d, mat, pos, addEdge = true) {
    const geo = new THREE.BoxGeometry(Math.max(0.002, w), Math.max(0.002, h), Math.max(0.002, d));
    const mesh = new THREE.Mesh(geo, mat);
    if (pos) mesh.position.set(pos[0], pos[1], pos[2]);
    if (addEdge) {
      mesh.add(new THREE.LineSegments(new THREE.EdgesGeometry(geo), new THREE.LineBasicMaterial({ color: 0x0f172a, transparent: true, opacity: 0.42 })));
    }
    parent.add(mesh);
    return mesh;
  }

  function _cyl(parent, r, len, mat, pos, axis = 'y') {
    const geo = new THREE.CylinderGeometry(r, r, Math.max(0.004, len), 14);
    const mesh = new THREE.Mesh(geo, mat);
    if (axis === 'x') mesh.rotation.z = Math.PI / 2;
    else if (axis === 'z') mesh.rotation.x = Math.PI / 2;
    if (pos) mesh.position.set(pos[0], pos[1], pos[2]);
    parent.add(mesh);
    return mesh;
  }

  function _extrudePolyZ(parent, ptsXY, depth, zCenter, mat, addEdge = true) {
    const sh = new THREE.Shape();
    sh.moveTo(ptsXY[0][0], ptsXY[0][1]);
    for (let i = 1; i < ptsXY.length; i++) sh.lineTo(ptsXY[i][0], ptsXY[i][1]);
    sh.closePath();
    const geo = new THREE.ExtrudeGeometry(sh, { depth: Math.max(0.002, depth), bevelEnabled: false });
    const mesh = new THREE.Mesh(geo, mat);
    mesh.position.set(0, 0, zCenter - depth / 2);
    if (addEdge) {
      mesh.add(new THREE.LineSegments(new THREE.EdgesGeometry(geo), new THREE.LineBasicMaterial({ color: 0x0f172a, transparent: true, opacity: 0.38 })));
    }
    parent.add(mesh);
    return mesh;
  }

  function _iBeamX(parent, len, pr, mat, xStart = 0, yMid = 0, zMid = 0) {
    const g = new THREE.Group();
    const hw = Math.max(0.02, pr.d - 2 * pr.tf);
    _box(g, len, pr.tf, pr.bf, mat, [xStart + len / 2, yMid + pr.d / 2 - pr.tf / 2, zMid]);
    _box(g, len, pr.tf, pr.bf, mat, [xStart + len / 2, yMid - pr.d / 2 + pr.tf / 2, zMid]);
    const zWeb = pr.isU ? (zMid - pr.bf / 2 + pr.tw / 2) : zMid;
    _box(g, len, hw, pr.tw, mat, [xStart + len / 2, yMid, zWeb]);
    parent.add(g);
    return g;
  }

  // اتصال مفصلی دو نبشی جان (DETAIL 1) واقعی با جوش A (C-شکل) و جوش B (قائم + برگشتی)
  function _addDoubleAngleJoint3D(parent, xSupportFace, yMid, zCenter, prStr, d1, dirX, M) {
    const gap = (d1.gap_mm || 12) / 1000;
    const leg = (d1.angle_leg_mm || 60) / 1000;
    const tA  = (d1.angle_thick_mm || 6) / 1000;
    const La  = Math.min(prStr.d - 2 * prStr.tf - 0.012, (d1.angle_length_mm || 130) / 1000);
    const awA = Math.max(0.005, (d1.aw_a_sel_mm || 5) / 1000 * 1.25);
    const awB = Math.max(0.005, (d1.aw_b_sel_mm || 5) / 1000 * 1.25);
    const lh  = Math.max(0.018, leg - gap);
    const retL = Math.max(0.012, (d1.return_weld_mm || 10) / 1000);

    for (const sgn of [1, -1]) {
      const g = new THREE.Group();
      _box(g, leg, La, tA, M.plateOrange, [dirX * (leg / 2), 0, sgn * (tA / 2)]);
      _box(g, tA, La, leg - tA, M.plateOrange, [dirX * (tA / 2), 0, sgn * (tA + (leg - tA) / 2)]);
      g.position.set(xSupportFace, yMid, zCenter + sgn * (prStr.tw / 2));
      _tag(g, `اتصال مفصلی دو نبشی جان (2×${d1.angle_profile})`, `طول نبشی L=${d1.angle_length_mm}mm | بادخور ${d1.gap_mm}mm | جوش A=${d1.aw_a_sel_mm}mm (برش+پیچش) | جوش B=${d1.aw_b_sel_mm}mm (برش+خمش) | ظرفیت برشی φRn=${d1.phi_rn_angle_shear_kN} kN.`, '#fb923c');
      parent.add(g);

      const zWa = zCenter + sgn * (prStr.tw / 2 + tA + awA * 0.35);
      _box(parent, lh, awA, awA, M.weldRed, [xSupportFace + dirX * (gap + lh / 2), yMid + La / 2 + awA * 0.35, zWa], false);
      _box(parent, lh, awA, awA, M.weldRed, [xSupportFace + dirX * (gap + lh / 2), yMid - La / 2 - awA * 0.35, zWa], false);
      _box(parent, awA, La, awA, M.weldRed, [xSupportFace + dirX * (leg + awA * 0.35), yMid, zWa], false);

      const zWb = zCenter + sgn * (prStr.tw / 2 + leg + awB * 0.35);
      _box(parent, awB, La, awB, M.weldRed, [xSupportFace + dirX * (awB * 0.45), yMid, zWb], false);
      _box(parent, awB, awB, retL, M.weldRed, [xSupportFace + dirX * (awB * 0.45), yMid + La / 2 + awB * 0.35, zCenter + sgn * (prStr.tw / 2 + leg - retL / 2)], false);
    }
  }

  // سازنده ریاضی دقیق شمشیری Z پیوسته فارسی‌بُر (ضخامت مقطع ثابت = d، ورق تقویتی کاملاً محصور بین دو بال + جوش CJP)
  function _buildContinuousZStringer(parent, opts) {
    const { xLowEnd, xLowKink, xUpKink, xUpEnd, yLowTop, yUpTop, dxDir, prStr, kinkPl, M } = opts;
    const d = prStr.d, tf = prStr.tf, tw = prStr.tw, bf = prStr.bf;
    const th = Math.atan2(yUpTop - yLowTop, Math.abs(xUpKink - xLowKink));
    const tHalf = Math.tan(0.5 * th);

    const T0 = [xLowEnd,  yLowTop], T1 = [xLowKink, yLowTop], T2 = [xUpKink, yUpTop], T3 = [xUpEnd, yUpTop];
    const T0i = [xLowEnd,  yLowTop - tf];
    const T1i = [xLowKink + dxDir * tf * tHalf, yLowTop - tf];
    const T2i = [xUpKink  + dxDir * tf * tHalf, yUpTop - tf];
    const T3i = [xUpEnd,   yUpTop - tf];

    const B0i = [xLowEnd,  yLowTop - d + tf];
    const B1i = [xLowKink + dxDir * (d - tf) * tHalf, yLowTop - d + tf];
    const B2i = [xUpKink  + dxDir * (d - tf) * tHalf, yUpTop - d + tf];
    const B3i = [xUpEnd,   yUpTop - d + tf];

    const B0 = [xLowEnd,  yLowTop - d];
    const B1 = [xLowKink + dxDir * d * tHalf, yLowTop - d];
    const B2 = [xUpKink  + dxDir * d * tHalf, yUpTop - d];
    const B3 = [xUpEnd,   yUpTop - d];

    const g = new THREE.Group();
    const zWeb = prStr.isU ? (-bf / 2 + tw / 2) : 0;

    _extrudePolyZ(g, [T0i, T1i, T2i, T3i, B3i, B2i, B1i, B0i], tw, zWeb, M.strSteel, true);
    _extrudePolyZ(g, [T0, T1, T2, T3, T3i, T2i, T1i, T0i], bf, 0, M.strSteel, true);
    _extrudePolyZ(g, [B0i, B1i, B2i, B3i, B3, B2, B1, B0], bf, 0, M.strSteel, true);

    const kpT = Math.max(0.008, (kinkPl.plate_thickness_mm || 8) / 1000);
    const arm = Math.min(0.14, d * 0.72);
    const c = Math.cos(th), s = Math.sin(th);

    const addKinkDoubler = (Ti, Bi, isLower) => {
      const pH_T = isLower ? [Ti[0] - dxDir * arm, Ti[1]] : [Ti[0] + dxDir * arm, Ti[1]];
      const pH_B = isLower ? [Bi[0] - dxDir * arm, Bi[1]] : [Bi[0] + dxDir * arm, Bi[1]];
      const pS_T = isLower ? [Ti[0] + dxDir * arm * c, Ti[1] + arm * s] : [Ti[0] - dxDir * arm * c, Ti[1] - arm * s];
      const pS_B = isLower ? [Bi[0] + dxDir * arm * c, Bi[1] + arm * s] : [Bi[0] - dxDir * arm * c, Bi[1] - arm * s];
      const poly = isLower ? [pH_T, Ti, pS_T, pS_B, Bi, pH_B] : [pS_T, Ti, pH_T, pH_B, Bi, pS_B];
      for (const sgn of [1, -1]) {
        if (prStr.isU && sgn < 0) continue;
        _extrudePolyZ(g, poly, kpT, zWeb + sgn * (tw / 2 + kpT / 2), M.plateOrange, true);
      }
      const wLen = Math.hypot(Bi[0] - Ti[0], Bi[1] - Ti[1]);
      const wAng = Math.atan2(Bi[1] - Ti[1], Bi[0] - Ti[0]);
      const wg = new THREE.Group();
      _box(wg, wLen, 0.005, tw + kpT * 2 + 0.004, M.weldRed, [0, 0, 0], false);
      wg.position.set(0.5 * (Ti[0] + Bi[0]), 0.5 * (Ti[1] + Bi[1]), 0);
      wg.rotation.z = wAng;
      g.add(wg);
    };

    if (Math.abs(xLowKink - xLowEnd) > 0.12) addKinkDoubler(T1i, B1i, true);
    if (Math.abs(xUpEnd - xUpKink) > 0.12)   addKinkDoubler(T2i, B2i, false);

    for (let k = 1; k < 6; k++) {
      const f = k / 6;
      _cyl(g, 0.008, 0.06, M.boltMat, [T1[0] + (T2[0] - T1[0]) * f, T1[1] + (T2[1] - T1[1]) * f + 0.03, 0], 'y');
    }

    parent.add(g);
    return { g, T1, B1, T2, B2, yLowMid: yLowTop - d / 2, yUpMid: yUpTop - d / 2 };
  }

  // سازنده دال/عرشه/طاق‌ضربی نیم‌برش (Cutaway) در ویوی دیتیل‌ها (منطبق با سیستم سقف انتخابی)
  function _addDetailDeck3D(parent, x0, xLen, yTopSteel, zLen, deckSys, showFinish, M, cutawayFront = true) {
    const sys = (deckSys || 'METAL_DECK').toUpperCase();
    const zMin = -zLen * 0.50;
    const zMax = cutawayFront ? -0.02 : zLen * 0.50;
    const zD = Math.max(0.18, zMax - zMin);
    const zC = 0.5 * (zMin + zMax);
    const xC = x0 + xLen * 0.5;

    if (sys === 'LIGHT_STEEL') {
      _box(parent, xLen, 0.010, zD, M.colSteel, [xC, yTopSteel + 0.005, zC]);
      return yTopSteel + 0.010;
    }

    if (sys === 'METAL_DECK') {
      const ribH = 0.055, concT = 0.085;
      const nRibs = Math.max(4, Math.round(xLen / 0.18));
      const p = xLen / nRibs;
      for (let i = 0; i < nRibs; i++) {
        _box(parent, p * 0.46, ribH, zD, M.deckGalv, [x0 + (i + 0.5) * p, yTopSteel + ribH * 0.5, zC], false);
      }
      _box(parent, xLen, 0.006, zD, M.deckGalv, [xC, yTopSteel + 0.003, zC], false);
      _box(parent, xLen, concT, zD, M.slabTrans, [xC, yTopSteel + ribH + concT * 0.5, zC]);
      for (let i = 0; i < 3; i++) {
        _cyl(parent, 0.009, ribH + 0.05, M.boltMat, [x0 + xLen * (0.2 + i * 0.3), yTopSteel + (ribH + 0.05) * 0.5, 0], 'y');
      }
      if (showFinish) _box(parent, xLen, 0.040, zD, M.finishTrans, [xC, yTopSteel + ribH + concT + 0.020, zC]);
      return yTopSteel + ribH + concT + (showFinish ? 0.040 : 0);
    }

    if (sys === 'JACK_ARCH') {
      const archH = 0.11, mortT = 0.035;
      _box(parent, xLen, archH, zD, M.brickMat, [xC, yTopSteel + archH * 0.5, zC]);
      const nB = Math.max(4, Math.round(xLen / 0.16));
      for (let i = 1; i < nB; i++) {
        _box(parent, 0.012, archH * 0.96, zD + 0.004, M.mortarMat, [x0 + (i / nB) * xLen, yTopSteel + archH * 0.5, zC], false);
      }
      _box(parent, xLen, mortT, zD, M.slabTrans, [xC, yTopSteel + archH + mortT * 0.5, zC]);
      if (showFinish) _box(parent, xLen, 0.035, zD, M.finishTrans, [xC, yTopSteel + archH + mortT + 0.018, zC]);
      return yTopSteel + archH + mortT + (showFinish ? 0.035 : 0);
    }

    const slabH = 0.105;
    _box(parent, xLen, slabH, zD, M.slabTrans, [xC, yTopSteel + slabH * 0.5, zC]);
    for (let i = 0; i < 4; i++) {
      _cyl(parent, 0.006, zD * 0.92, M.rebarMat, [x0 + xLen * (0.14 + i * 0.24), yTopSteel + slabH * 0.55, zC], 'z');
    }
    for (let i = 0; i < 3; i++) {
      _box(parent, 0.05, 0.05, 0.06, M.plateAmber, [x0 + xLen * (0.20 + i * 0.30), yTopSteel + 0.025, 0]);
    }
    if (showFinish) _box(parent, xLen, 0.045, zD, M.finishTrans, [xC, yTopSteel + slabH + 0.022, zC]);
    return yTopSteel + slabH + (showFinish ? 0.045 : 0);
  }

  function _addFullFlightWithZStringers(parent, opts) {
    const {
      xLowSupport, xLowKink, xUpKink, xUpSupport, yLowLevel, dxDir, nRisers, bM, hM,
      zCenter, widthM, prStr, deckSys, showFinish, hasCeil, hasKinkBracing,
      d1, kinkPl, M, railSideSign = -1,
    } = opts;

    const nTreads = Math.max(1, nRisers - 1);
    const runM = nTreads * bM;
    const valleyRise = nTreads * hM;
    const yUpLevel = yLowLevel + nRisers * hM;
    const xRampStart = xLowKink;
    const xRampEnd = xRampStart + dxDir * runM;

    const hypStep = Math.hypot(bM, hM);
    const c = bM / hypStep, s = hM / hypStep;
    const th = Math.atan2(hM, bM);
    const rotZ = dxDir * th;
    const nx = dxDir * s, ny = -c;
    const tHalf = Math.tan(0.5 * th);
    const slLen = Math.hypot(runM, valleyRise);

    const isLight = (deckSys === 'LIGHT_STEEL');
    const isDeck  = (deckSys === 'METAL_DECK');
    const isJack  = (deckSys === 'JACK_ARCH');
    const slabT   = isLight ? 0.015 : (isJack ? 0.12 : 0.10);
    const deckT   = isDeck ? 0.045 : 0.0;
    const landT   = slabT + deckT;

    const midX = 0.5 * (xRampStart + xRampEnd);
    const midY = 0.5 * (yLowLevel + yLowLevel + valleyRise);

    const slabGrp = new THREE.Group();
    const slabMat = isLight ? M.colSteel : (isJack ? M.brickMat : M.stepConc);
    _box(slabGrp, slLen, slabT, widthM, slabMat, [0, 0, 0], true);
    if (isJack) {
      const nB = Math.max(8, Math.round(slLen / 0.24));
      for (let i = 1; i < nB; i++) _box(slabGrp, 0.016, slabT * 0.94, widthM * 1.004, M.mortarMat, [-slLen / 2 + (i / nB) * slLen, 0, 0], false);
    }
    slabGrp.position.set(midX + nx * (0.5 * slabT), midY + ny * (0.5 * slabT), zCenter);
    slabGrp.rotation.z = rotZ;
    parent.add(slabGrp);

    if (isDeck) {
      const deckGrp = new THREE.Group();
      const nRibs = Math.max(8, Math.round(slLen / 0.22));
      const pitch = slLen / nRibs;
      for (let i = 0; i < nRibs; i++) {
        _box(deckGrp, pitch * 0.46, deckT, widthM * 0.99, M.deckGalv, [-slLen / 2 + (i + 0.5) * pitch, 0, 0], false);
      }
      _box(deckGrp, slLen, 0.008, widthM * 0.99, M.deckGalv, [0, deckT * 0.45, 0], false);
      deckGrp.position.set(midX + nx * (slabT + 0.5 * deckT), midY + ny * (slabT + 0.5 * deckT), zCenter);
      deckGrp.rotation.z = rotZ;
      parent.add(deckGrp);
    }

    const yLowStrTop = yLowLevel - landT;
    const yUpStrTop  = yUpLevel - landT;
    const xT1 = xRampStart + dxDir * (landT * tHalf);
    const xT2 = xRampEnd + dxDir * (bM + landT * tHalf);
    const gapEnd = (d1.gap_mm || 12) / 1000;
    const xEndLow = xLowSupport + dxDir * gapEnd;
    const xEndUp  = xUpSupport  - dxDir * gapEnd;

    const xK1 = dxDir > 0 ? Math.max(xEndLow + 0.02, xT1) : Math.min(xEndLow - 0.02, xT1);
    const xK2 = dxDir > 0 ? Math.min(xEndUp - 0.02, xT2)  : Math.max(xEndUp + 0.02, xT2);

    const edgeInset = Math.max(prStr.bf * 0.72, (opts.outerGapClear || 0) + prStr.bf * 0.75);
    const zStrOffs = [-(widthM * 0.5 - (railSideSign < 0 ? prStr.bf * 0.72 : edgeInset)), +(widthM * 0.5 - (railSideSign > 0 ? prStr.bf * 0.72 : edgeInset))];
    let zInfo = null;
    for (const dz of zStrOffs) {
      const zS = zCenter + dz;
      const gZ = new THREE.Group();
      zInfo = _buildContinuousZStringer(gZ, {
        xLowEnd: xEndLow, xLowKink: xK1, xUpKink: xK2, xUpEnd: xEndUp,
        yLowTop: yLowStrTop, yUpTop: yUpStrTop, dxDir, prStr, kinkPl, M,
      });
      gZ.position.z = zS;
      _tag(gZ, `تیر شمشیری Z-شکل پیوسته (h=${Math.round(prStr.d * 1000)}mm)`, 'شمشیری یکپارچه فارسی‌بُر با ورق تقویتی دوطرفه گوشه شکستگی و جوش نفوذی کامل (CJP) روی خط فارسی‌بُر.', '#38bdf8');
      parent.add(gZ);

      if (opts.lowEndSlidingP6) {
        const yBotStr = yLowStrTop - prStr.d;
        const padT = 0.012, seatT = 0.016, seatL = 0.16, ribH = 0.082;
        const bxOff = Math.max(0.020, prStr.bf * 0.28);
        const gLowP6 = new THREE.Group();
        // ۱) ورق پشتی عمودی + جوش قرمز به جان تیر تراز طبقه + ورق افقی نشیمن + لچکی مثلثی زیرین
        _box(gLowP6, 0.012, ribH + seatT + 0.03, prStr.bf + 0.09, M.plateOrange, [xLowSupport + dxDir * 0.006, yBotStr - padT - seatT - ribH * 0.42, zS]);
        _box(gLowP6, 0.007, ribH + seatT + 0.03, prStr.bf + 0.10, M.weldRed,     [xLowSupport + dxDir * 0.003, yBotStr - padT - seatT - ribH * 0.42, zS], false);
        _box(gLowP6, seatL, seatT, prStr.bf + 0.09, M.plateOrange, [xLowSupport + dxDir * (seatL / 2), yBotStr - padT - seatT / 2, zS]);
        const gRibL = new THREE.Group();
        _extrudePolyZ(gRibL, [[0, 0], [0, -ribH], [dxDir * (seatL - 0.02), 0]], 0.012, zS, M.plateOrange, true);
        gRibL.position.set(xLowSupport + dxDir * 0.012, yBotStr - padT - seatT, 0);
        gLowP6.add(gRibL);
        // ۲) یک بالشتک لغزشی نئوپرن/PTFE واحد (12mm) بین دستک و بال پایین شمشیری
        _box(gLowP6, 0.11, padT, prStr.bf + 0.03, M.colSteel, [xLowSupport + dxDir * 0.09, yBotStr - padT / 2, zS]);
        // ۳) ۲ عدد پیچ راهنما (چپ و راست جان شمشیری) داخل سوراخ لوبیایی با واشر و مهره روی بال
        for (const sz of [-bxOff, bxOff]) {
          _box(gLowP6, 0.075, 0.003, 0.016, M.weldRed,    [xLowSupport + dxDir * 0.09, yBotStr + prStr.tf + 0.0015, zS + sz], false);
          _box(gLowP6, 0.028, 0.005, 0.028, M.plateAmber, [xLowSupport + dxDir * 0.09, yBotStr + prStr.tf + 0.005,  zS + sz]);
          _cyl(gLowP6, 0.007, seatT + padT + prStr.tf + 0.024, M.boltMat, [xLowSupport + dxDir * 0.09, yBotStr - padT * 0.5, zS + sz], 'y');
          _cyl(gLowP6, 0.012, 0.010, M.boltMat, [xLowSupport + dxDir * 0.09, yBotStr + prStr.tf + 0.012, zS + sz], 'y');
        }
        _tag(gLowP6, 'نشیمن لغزشی پای رمپ رفت روی تیر طبقه (شکل پ۶-۴۰)', 'دستک نشیمن با ورق پشتی و لچکی مثلثی جوش‌شده به جان تیر طبقه + یک بالشتک لغزشی نئوپرن/PTFE (12mm) + ۲ پیچ راهنما (چپ و راست جان) درون سوراخ لوبیایی.', '#10b981');
        parent.add(gLowP6);
      } else {
        _addDoubleAngleJoint3D(parent, xLowSupport, yLowStrTop - prStr.d / 2, zS, prStr, d1, dxDir, M);
      }
      _addDoubleAngleJoint3D(parent, xUpSupport,  yUpStrTop - prStr.d / 2,  zS, prStr, d1, -dxDir, M);
    }

    if (zInfo && hasKinkBracing) {
      const prTie = _profDimsM('IPE120');
      const kpT_tie = Math.max(0.008, (kinkPl.plate_thickness_mm || 8) / 1000);
      const zTieMid = zCenter + 0.5 * (zStrOffs[0] + zStrOffs[1]);
      const tieSpan = Math.max(0.2, Math.abs(zStrOffs[1] - zStrOffs[0]) - prStr.tw - 2 * kpT_tie - 0.012);
      for (const [kT, kB] of [[zInfo.T1, zInfo.B1], [zInfo.T2, zInfo.B2]]) {
        const mx = 0.5 * (kT[0] + kB[0]), my = 0.5 * (kT[1] + kB[1]);
        const gTie = new THREE.Group();
        _iBeamX(gTie, tieSpan, prTie, M.tieSteel, -tieSpan / 2, 0, 0);
        for (const sgn of [-1, 1]) {
          _box(gTie, 0.008, prTie.d * 0.85, prTie.bf * 0.85, M.weldRed, [sgn * (tieSpan / 2 - 0.002), 0, 0], false);
        }
        gTie.rotation.y = Math.PI / 2;
        gTie.position.set(mx, my, zTieMid);
        _tag(gTie, 'تیرک عرضی مهار جانبی (IPE120)', 'مهار جانبی دو سر رمپ جهت کاهش طول مهارنشده (Lb) و جلوگیری از کمانش جانبی-پیچشی (LTB) مطابق پیوست ۶ مبحث ۱۰.', '#22d3ee');
        parent.add(gTie);
      }
    }

    const tTread = 0.030, tRiser = 0.016, nosing = 0.028;
    const zOuter = zCenter - railSideSign * (widthM * 0.5 - 0.012);
    for (let i = 0; i < nTreads; i++) {
      const xi = xRampStart + dxDir * (i * bM);
      const yi = yLowLevel + i * hM;
      if (!isLight) {
        _extrudePolyZ(parent, [[xi, yi], [xi, yi + hM], [xi + dxDir * bM, yi + hM]], widthM * 0.992, zCenter, showFinish ? M.brickMat : M.stepConc, true);
      } else {
        _box(parent, bM, 0.010, widthM, M.colSteel, [xi + dxDir * bM * 0.5, yi + hM - 0.005, zCenter]);
        _box(parent, 0.010, hM, widthM, M.colSteel, [xi, yi + hM * 0.5, zCenter]);
      }
      if (showFinish && !isLight) {
        _box(parent, tRiser, hM, widthM, M.riserStone, [xi - dxDir * (tRiser * 0.5), yi + hM * 0.5, zCenter]);
        const sLen = bM + tRiser + nosing;
        const sCX = xi + dxDir * (bM * 0.5 - (tRiser + nosing) * 0.5);
        _box(parent, sLen, tTread, widthM + 0.012, M.treadStone, [sCX, yi + hM + tTread * 0.5, zCenter]);
        _box(parent, bM, 0.09, 0.016, M.skirtingMat, [xi + dxDir * bM * 0.5, yi + hM + tTread + 0.045, zOuter], false);
      }
    }
    if (showFinish && !isLight) {
      _box(parent, tRiser, hM, widthM, M.riserStone, [xRampEnd - dxDir * (tRiser * 0.5), yLowLevel + valleyRise + hM * 0.5, zCenter]);
    }

    if (showFinish && hasCeil) {
      const ceilGrp = new THREE.Group();
      const cOff = landT + prStr.d + 0.03;
      _box(ceilGrp, slLen, 0.018, widthM, M.ceilMat, [0, 0, 0], false);
      ceilGrp.position.set(midX + nx * cOff, midY + ny * cOff, zCenter);
      ceilGrp.rotation.z = rotZ;
      parent.add(ceilGrp);
    }

    if (showFinish) {
      const zRail = zCenter + railSideSign * (widthM * 0.5 - 0.045);
      const railH = 0.95;
      const nPosts = Math.max(3, Math.min(7, Math.ceil(nTreads / 2) + 1));
      for (let i = 0; i < nPosts; i++) {
        const t = i / (nPosts - 1);
        const px = xRampStart + (xRampEnd - xRampStart) * t;
        const pyBase = yLowLevel + valleyRise * t + hM * 0.55;
        _box(parent, 0.070, 0.010, 0.070, M.colSteel, [px, pyBase, zRail], false);
        _cyl(parent, 0.016, railH, M.railPost, [px, pyBase + railH * 0.5, zRail], 'y');
      }
      for (const rb of [{ h: 1.0, r: 0.022, m: M.railMat }, { h: 0.66, r: 0.009, m: M.railPost }, { h: 0.34, r: 0.009, m: M.railPost }]) {
        const rGrp = new THREE.Group();
        _cyl(rGrp, rb.r, slLen + 0.10, rb.m, [0, 0, 0], 'x');
        rGrp.position.set(midX, midY + hM * 0.55 + railH * rb.h, zRail);
        rGrp.rotation.z = rotZ;
        parent.add(rGrp);
      }
    }

    return { yLowStrTop, yUpStrTop, landT };
  }

  function _finalize(root, labels, radiusMult = 1.20) {
    const box = new THREE.Box3().setFromObject(root);
    const c = box.getCenter(new THREE.Vector3());
    root.position.sub(c);
    for (const lb of labels) lb.pos = [lb.pos[0] - c.x, lb.pos[1] - c.y, lb.pos[2] - c.z];
    const sz = box.getSize(new THREE.Vector3());
    return { root, labels, radius: Math.max(sz.x, sz.y, sz.z) * radiusMult };
  }

  // =========================================================================
  // ۱. نمای ۳بعدی کل دستگاه پله
  // =========================================================================
  function _buildFullStair3D(pkg) {
    const M = _M();
    const root = new THREE.Group();
    const labels = [];
    const a = pkg.architecture, s = pkg.stringer, lb = pkg.landing_beam;
    const d1 = pkg.connections.detail1_double_angle;
    const prStr = _profDimsM(s.profile_name);
    const prLand = _profDimsM(lb.profile_name);
    const deckSys = (pkg.config.deck_system || 'METAL_DECK').toUpperCase();
    const hasCeil = (pkg.loading.layers_used || []).some((ly) => ly.enabled && ly.kind === 'FLAT_AREA' && ly.area_load_kg_m2 >= 20);
    const hasKinkBracing = Boolean(pkg.config.lateral_bracing_at_kinks || s.lateral_bracing_recommended);

    const L = Math.max(2.2, a.used_length_m || a.box_length_clear_m);
    const W = Math.max(1.1, a.used_width_m || a.box_width_clear_m);
    const H = Math.max(2.4, a.story_height_m);
    const fw = a.flight_width_m;
    const lf = a.landing_floor_len_m;
    const hM = a.riser_h_cm / 100;
    const bM = a.tread_b_cm / 100;
    const gapM = pkg.config.seismic_isolation_p6 ? Math.max(0.032, a.seismic_gap_p6_mm / 1000) : 0;

    const isLight = (deckSys === 'LIGHT_STEEL');
    const isDeck  = (deckSys === 'METAL_DECK');
    const isJack  = (deckSys === 'JACK_ARCH');
    const landSlabT = isLight ? 0.015 : (isJack ? 0.12 : 0.10);
    const landDeckT = isDeck ? 0.045 : 0.0;
    const landT = landSlabT + landDeckT;

    const nf1 = a.n_risers_f1 || a.n_risers_per_flight;
    const nf2 = a.n_risers_f2 || a.n_risers_per_flight;
    const nf3 = a.n_risers_f3 || 0;
    const hMid1 = nf1 * hM;
    const hMid2 = (a.n_flights === 3) ? (nf1 + nf2) * hM : hMid1;

    const colW = 0.34, colH = H + 1.25;
    for (const cx of [-colW / 2, L + colW / 2]) {
      for (const cz of [-colW / 2, W + colW / 2]) {
        const gCol = new THREE.Group();
        _box(gCol, colW, colH, colW, M.colSteel, [cx, H / 2, cz]);
        _box(gCol, colW + 0.14, 0.022, colW + 0.14, M.plateAmber, [cx, -0.62, cz]);
        _tag(gCol, 'ستون اصلی باکس پیرامونی راهپله', 'ستون باکس باربر پیرامونی چاه پله همراه با صفحه ستون (Base Plate) در پای ستون.', '#94a3b8');
        root.add(gCol);
      }
    }

    const prFloor = { d: Math.max(prLand.d, prStr.d + 0.11), bf: Math.max(prLand.bf, 0.13), tf: Math.max(prLand.tf, 0.010), tw: Math.max(prLand.tw, 0.007), isU: false };
    const xFloorBeamCenter = -prFloor.bf / 2;
    const xFloorFace = xFloorBeamCenter + prFloor.tw / 2;
    const lbC = pkg.connections.landing_beam_end_conn || d1;
    for (const yLvl of [0, H]) {
      const yBmMid = yLvl - landT - prFloor.d / 2;
      const gB = new THREE.Group();
      _iBeamX(gB, W, prFloor, M.beamSteel, 0, yBmMid, 0);
      gB.rotation.y = -Math.PI / 2;
      gB.position.set(xFloorBeamCenter, 0, 0);
      _tag(gB, `تیر اصلی تراز طبقه (d=${Math.round(prFloor.d * 1000)}mm)`, `تیر باربر سقف در تراز +${yLvl.toFixed(2)}m؛ پای رمپ رفت روی دستک نشیمن لغزشی جوش‌شده به جان این تیر می‌نشیند و انتهای رمپ برگشت با دو نبشی جان (DETAIL 1) متصل است.`, '#60a5fa');
      root.add(gB);
      for (const zColSide of [0, W]) {
        const sgn = zColSide === 0 ? 1 : -1;
        const gFEnd = new THREE.Group();
        _addDoubleAngleJoint3D(gFEnd, 0, yBmMid, 0, prFloor, lbC, sgn, M);
        gFEnd.rotation.y = -Math.PI / 2;
        gFEnd.position.set(xFloorBeamCenter, 0, zColSide);
        root.add(gFEnd);
      }
    }

    const xMidBeamCenter = L + prLand.bf / 2;
    const xMidFace = xMidBeamCenter - prLand.tw / 2;
    if (a.n_flights >= 2) {
      const yMidBmMid = hMid1 - landT - prLand.d / 2;
      const gMB = new THREE.Group();
      _iBeamX(gMB, W - 2 * gapM, prLand, M.plateAmber, gapM, yMidBmMid, 0);
      gMB.rotation.y = -Math.PI / 2;
      gMB.position.set(xMidBeamCenter, 0, 0);
      root.add(gMB);

      _tag(gMB, `تیر نیم‌طبقه (${lb.profile_name})`, `تکیه‌گاه میانی شمشیری‌ها (دهانه ${lb.span_m}m | Mu=${lb.mu_max_kNm} kN·m | Vu=${lb.vu_max_kN} kN).`, '#fbbf24');
      if (gapM > 0) {
        const p6 = pkg.connections.detail_p6_sliding;
        const bxOff = Math.max(0.022, prLand.bf * 0.28);
        const slotL = Math.min(0.11, (p6.slot_length_mm || 90) / 1000);
        const padT = 0.014;
        for (const zColSide of [0, W]) {
          const sgn = zColSide === 0 ? 1 : -1;
          const gCorb = new THREE.Group();
          const yBotFlgBot = yMidBmMid - prLand.d / 2;
          const ySeatTop = yBotFlgBot - padT;
          const zPad = zColSide + sgn * (gapM + 0.065);
          // ۱) دستک نشیمن + لچکی مثلثی 180×14mm + خطوط جوش قرمز به ستون
          _box(gCorb, prLand.bf + 0.11, 0.018, 0.20, M.plateOrange, [xMidBeamCenter, ySeatTop - 0.009, zColSide + sgn * 0.10]);
          _box(gCorb, prLand.bf + 0.11, 0.009, 0.009, M.weldRed,    [xMidBeamCenter, ySeatTop + 0.002, zColSide + sgn * 0.004], false);
          const gRib = new THREE.Group();
          _extrudePolyZ(gRib, [[0, 0], [0, -0.18], [0.18, 0]], 0.014, 0, M.plateOrange, true);
          gRib.rotation.y = sgn > 0 ? -Math.PI / 2 : Math.PI / 2;
          gRib.position.set(xMidBeamCenter, ySeatTop - 0.018, zColSide);
          gCorb.add(gRib);
          _box(gCorb, 0.022, 0.18, 0.008, M.weldRed, [xMidBeamCenter, ySeatTop - 0.108, zColSide + sgn * 0.004], false);
          // ۲) یک بالشتک لغزشی نئوپرن مسلح / تفلون PTFE واحد (14mm) — بدون جوش به تیر!
          _box(gCorb, prLand.bf + 0.03, padT, 0.12, M.colSteel, [xMidBeamCenter, ySeatTop + padT / 2, zPad]);
          // ۳) ۲ عدد پیچ راهنما (چپ و راست جان تیر: 2×M16) درون سوراخ لوبیایی روی بال پایین
          for (const ox of [-bxOff, bxOff]) {
            const bx = xMidBeamCenter + ox;
            _box(gCorb, 0.018, 0.003, slotL, M.weldRed,    [bx, yBotFlgBot + prLand.tf + 0.0015, zPad], false);
            _box(gCorb, 0.030, 0.005, 0.030, M.plateAmber, [bx, yBotFlgBot + prLand.tf + 0.005,  zPad]);
            _cyl(gCorb, 0.008, 0.018 + padT + prLand.tf + 0.024, M.boltMat, [bx, ySeatTop + padT * 0.5, zPad], 'y');
            _cyl(gCorb, 0.013, 0.011, M.boltMat, [bx, yBotFlgBot + prLand.tf + 0.013, zPad], 'y');
            _cyl(gCorb, 0.013, 0.010, M.boltMat, [bx, ySeatTop - 0.023, zPad], 'y');
          }
          _tag(gCorb, 'نشیمن لغزشی پیوست ۶ (دستک T-شکل + بالشتک نئوپرن/PTFE + 2×M16)', `۱) دستک با لچکی مثلثی 180×14mm جوش‌شده به ستون (aw=6mm) | ۲) یک بالشتک لغزشی نئوپرن/PTFE (14mm) بدون جوش | ۳) ۲ پیچ راهنما (چپ و راست جان) درون سوراخ لوبیایی L=${p6.slot_length_mm}mm با واشر و مهره قفلی.`, '#fbbf24');
          root.add(gCorb);
        }
      } else {
        const lbC = pkg.connections.landing_beam_end_conn || d1;
        for (const zColSide of [0, W]) {
          const sgn = zColSide === 0 ? 1 : -1;
          const gEnd = new THREE.Group();
          _addDoubleAngleJoint3D(gEnd, 0, yMidBmMid, 0, prLand, lbC, sgn, M);
          gEnd.rotation.y = -Math.PI / 2;
          gEnd.position.set(xMidBeamCenter, 0, zColSide);
          _tag(gEnd, `اتصال مفصلی تیر نیم‌طبقه به ستون (2×${lbC.angle_profile})`, `اتصال برشی دو نبشی جان (در حالت غیرجداشده) تحت برش Vu=${lb.vu_max_kN} kN. در این حالت اثر پله باید در ETABS مدل شود.`, '#f87171');
          root.add(gEnd);
        }
      }
    }

    if (lf > 0.1) {
      for (const yLvl of [0, H]) {
        _box(root, lf, landT, W, M.slabTrans, [lf / 2, yLvl - landT / 2, W / 2]);
        if (_showFinish && !isLight) _box(root, lf, 0.030, W, M.treadStone, [lf / 2, yLvl + 0.015, W / 2]);
      }
    }

    const zF1 = (a.n_flights === 1) ? W / 2 : (W - fw / 2);
    const xEndF1 = (a.n_flights === 1) ? (L - 0.06) : xMidFace;
    _addFullFlightWithZStringers(root, {
      xLowSupport: xFloorFace, xLowKink: lf, xUpKink: lf + a.ramp_horiz_len_m, xUpSupport: xEndF1,
      yLowLevel: 0, dxDir: 1, nRisers: nf1, bM, hM, zCenter: zF1, widthM: fw,
      prStr, deckSys, showFinish: _showFinish, hasCeil, hasKinkBracing,
      d1, kinkPl: s.kink_plate, M, railSideSign: -1, outerGapClear: gapM + 0.07, lowEndSlidingP6: (gapM > 0),
    });

    if (a.n_flights >= 2) {
      const xMidStart = lf + a.ramp_horiz_len_m;
      const midLenAct = Math.max(0.55, L - xMidStart);

      if (a.n_flights === 2) {
        _box(root, midLenAct - gapM, landT, W - 2 * gapM, isLight ? M.colSteel : M.stepConc, [xMidStart + (midLenAct - gapM) / 2, hMid1 - landT / 2, W / 2]);
        if (_showFinish && !isLight) {
          _box(root, midLenAct - gapM, 0.030, W - 2 * gapM, M.treadStone, [xMidStart + (midLenAct - gapM) / 2, hMid1 + 0.015, W / 2]);
          _box(root, 0.018, 0.10, W - 2 * gapM, M.skirtingMat, [L - gapM - 0.01, hMid1 + 0.08, W / 2], false);
          const eyeW = Math.max(0.08, W - 2 * fw);
          _cyl(root, 0.022, eyeW + 0.10, M.railMat, [xMidStart + 0.03, hMid1 + 0.95, W / 2], 'z');
          _cyl(root, 0.009, eyeW + 0.10, M.railPost, [xMidStart + 0.03, hMid1 + 0.62, W / 2], 'z');
        }
        if (gapM > 0) {
          const gFoam = new THREE.Group();
          _box(gFoam, gapM, landT + 0.05, W, M.foamGap, [L - gapM / 2, hMid1 - landT / 2 + 0.01, W / 2], false);
          _box(gFoam, midLenAct, landT + 0.05, gapM, M.foamGap, [xMidStart + midLenAct / 2, hMid1 - landT / 2 + 0.01, gapM / 2], false);
          _box(gFoam, midLenAct, landT + 0.05, gapM, M.foamGap, [xMidStart + midLenAct / 2, hMid1 - landT / 2 + 0.01, W - gapM / 2], false);
          _tag(gFoam, `درز جداسازی پیوست ۶ (${a.seismic_gap_p6_mm}mm)`, 'فضای حرکتی لرزه‌ای پرشده با پشم سنگ ضد رطوبت یا یونولیت (بدون سختی جانبی) جهت جلوگیری از ضربه و ستون کوتاه مطابق بند پ۶-۱-۴-۷ استاندارد ۲۸۰۰.', '#10b981');
          root.add(gFoam);
        }

        _addFullFlightWithZStringers(root, {
          xLowSupport: xMidFace, xLowKink: xMidStart, xUpKink: lf, xUpSupport: xFloorFace,
          yLowLevel: hMid1, dxDir: -1, nRisers: nf2, bM, hM, zCenter: fw / 2, widthM: fw,
          prStr, deckSys, showFinish: _showFinish, hasCeil, hasKinkBracing,
          d1, kinkPl: s.kink_plate, M, railSideSign: +1, outerGapClear: gapM + 0.07,
        });
      } else {
        _box(root, midLenAct - gapM, landT, fw, M.stepConc, [xMidStart + midLenAct / 2, hMid1 - landT / 2, W - fw / 2]);
        _box(root, midLenAct - gapM, landT, fw, M.stepConc, [xMidStart + midLenAct / 2, hMid2 - landT / 2, fw / 2]);
        if (_showFinish && !isLight) {
          _box(root, midLenAct - gapM, 0.030, fw, M.treadStone, [xMidStart + midLenAct / 2, hMid1 + 0.015, W - fw / 2]);
          _box(root, midLenAct - gapM, 0.030, fw, M.treadStone, [xMidStart + midLenAct / 2, hMid2 + 0.015, fw / 2]);
        }
        const gMidFl = new THREE.Group();
        _addFullFlightWithZStringers(gMidFl, {
          xLowSupport: 0, xLowKink: 0.04, xUpKink: Math.max(0.3, W - 2 * fw), xUpSupport: Math.max(0.35, W - 2 * fw + 0.04),
          yLowLevel: 0, dxDir: 1, nRisers: nf2, bM, hM, zCenter: 0, widthM: midLenAct - gapM,
          prStr, deckSys, showFinish: _showFinish, hasCeil, hasKinkBracing,
          d1, kinkPl: s.kink_plate, M, railSideSign: -1,
        });
        gMidFl.rotation.y = Math.PI / 2;
        gMidFl.position.set(xMidStart + (midLenAct - gapM) / 2, hMid1, W - fw);
        root.add(gMidFl);

        _addFullFlightWithZStringers(root, {
          xLowSupport: xMidFace, xLowKink: xMidStart, xUpKink: lf, xUpSupport: xFloorFace,
          yLowLevel: hMid2, dxDir: -1, nRisers: nf3, bM, hM, zCenter: fw / 2, widthM: fw,
          prStr, deckSys, showFinish: _showFinish, hasCeil, hasKinkBracing,
          d1, kinkPl: s.kink_plate, M, railSideSign: +1,
        });
      }

      labels.push(
        { pos: [xMidBeamCenter, hMid1 - landT - prLand.d / 2, W * 0.15], text: `تیر پاگرد ${lb.profile_name}`, detail: `تیر نیم‌طبقه ${lb.profile_name} | Mu=${lb.mu_max_kNm} kN·m | اتصال مفصلی + بالشتک لغزشی`, color: '#fbbf24' },
        { pos: [L - gapM / 2, hMid1 + 0.06, W * 0.50], text: `درز پیوست ۶ (${a.seismic_gap_p6_mm}mm)`, detail: `تراز پاگرد میانی +${hMid1.toFixed(2)}m | درز جداسازی پشم‌سنگ ضد رطوبت ${a.seismic_gap_p6_mm}mm`, color: '#10b981' },
        { pos: [xMidFace, hMid1 - landT - prStr.d / 2, zF1 + fw * 0.35], text: `DETAIL 1: 2×${d1.angle_profile}`, detail: `اتصال مفصلی دو نبشی جان 2×${d1.angle_profile} L=${d1.angle_length_mm}mm | جوش A=${d1.aw_a_sel_mm}mm , B=${d1.aw_b_sel_mm}mm`, color: '#f87171' }
      );
    }

    labels.push(
      { pos: [lf + a.ramp_horiz_len_m * 0.50, hMid1 * 0.45 - landT - prStr.d * 0.5, zF1 + fw * 0.45], text: `شمشیری 2×${s.profile_name}`, detail: `شمشیری Z-شکل پیوسته ${s.profile_name} (θ=${a.slope_angle_deg}°) | سیستم سقف: ${deckSys}`, color: '#38bdf8' },
      { pos: [lf, -landT - prStr.d * 0.5, zF1 + fw * 0.45], text: `گوشه Z (PL${s.kink_plate.plate_thickness_mm})`, detail: `ورق تقویتی دوطرفه گوشه شکستگی 2×PL(${s.kink_plate.plate_thickness_mm}mm) + جوش CJP بال`, color: '#fb923c' },
      { pos: [xFloorFace, H - landT - prStr.d / 2, fw * 0.5], text: `اتصال طبقه بالا (+${H.toFixed(2)}m)`, detail: `اتصال دو نبشی جان 2×${d1.angle_profile} به تیر تراز طبقه بالا | سرگیری=${a.headroom_clear_cm}cm`, color: '#e2e8f0' }
    );

    return _finalize(root, labels, 1.15);
  }

  // =========================================================================
  // ۲ تا ۶: دیتیل‌های ۵گانه اتصالات (با نیم‌برش سقف منطبق با deck_system!)
  // =========================================================================
  function _buildDetail1_3D(pkg) {
    const M = _M();
    const root = new THREE.Group();
    const labels = [];
    const d1 = pkg.connections.detail1_double_angle;
    const prStr = _profDimsM(pkg.stringer.profile_name);
    const prSup = _profDimsM(pkg.landing_beam.profile_name);
    const deckSys = (pkg.config.deck_system || 'METAL_DECK').toUpperCase();
    const supD = Math.max(prSup.d, prStr.d + 0.08);
    const prMain = { d: supD, bf: Math.max(prSup.bf, 0.14), tf: Math.max(prSup.tf, 0.011), tw: Math.max(prSup.tw, 0.008), isU: false };

    const gap = (d1.gap_mm || 12) / 1000;
    const gSup = new THREE.Group();
    _iBeamX(gSup, 0.92, prMain, M.beamSteel, -0.46, 0, 0);
    gSup.rotation.y = Math.PI / 2;
    _tag(gSup, `تیر تکیه‌گاهی (${pkg.landing_beam.profile_name})`, `تیر اصلی طبقه یا تیر نیم‌طبقه با اتصال مفصلی دو نبشی جان (DETAIL 1) | سقف: ${deckSys}.`, '#93c5fd');
    root.add(gSup);

    const yStrMid = prMain.d / 2 - prStr.d / 2 - 0.004;
    const xStrStart = prMain.tw / 2 + gap;
    _iBeamX(root, 0.65, prStr, M.strSteel, xStrStart, yStrMid, 0);
    const yDeckTop = _addDetailDeck3D(root, -0.18, 0.84, prMain.d / 2, 0.90, deckSys, _showFinish, M, true);

    const xSupFace = prMain.tw / 2;
    _addDoubleAngleJoint3D(root, xSupFace, yStrMid, 0, prStr, d1, 1, M);

    const leg = (d1.angle_leg_mm || 60) / 1000;
    labels.push(
      { pos: [0, prMain.d / 2 + 0.02, -0.34], text: `تیر تکیه‌گاهی ${pkg.landing_beam.profile_name}`, detail: `تیر اصلی / پاگرد ${pkg.landing_beam.profile_name} | سقف: ${deckSys}`, color: '#93c5fd' },
      { pos: [0.48, yStrMid, 0.06], text: `شمشیری ${pkg.stringer.profile_name}`, detail: `شمشیری ${pkg.stringer.profile_name} | بادخور=${d1.gap_mm}mm | Ru=${d1.ru_kN} kN`, color: '#38bdf8' },
      { pos: [xSupFace + leg * 0.6, yStrMid - 0.05, 0.06], text: `2×${d1.angle_profile} (L=${d1.angle_length_mm})`, detail: `دو نبشی جان 2×${d1.angle_profile} طول ${d1.angle_length_mm}mm | φRn=${d1.phi_rn_angle_shear_kN} kN`, color: '#fb923c' },
      { pos: [xSupFace + leg, yStrMid + 0.04, 0.05], text: `جوش A=${d1.aw_a_sel_mm} / B=${d1.aw_b_sel_mm}mm`, detail: `جوش A (برش+پیچش): aw=${d1.aw_a_sel_mm}mm | جوش B (برش+خمش): aw=${d1.aw_b_sel_mm}mm + برگشتی ${d1.return_weld_mm}mm`, color: '#f87171' },
      { pos: [0.22, yDeckTop, -0.25], text: `سقف: ${deckSys}`, detail: `نیم‌برش سقف (${deckSys}) جهت مشاهده کامل اتصال نبشی جان و جوش‌ها`, color: '#fde68a' }
    );
    return _finalize(root, labels, 1.48);
  }

  function _buildDetail2_3D(pkg) {
    const M = _M();
    const root = new THREE.Group();
    const labels = [];
    const d2 = pkg.connections.detail2_box_skew;
    const d1 = pkg.connections.detail1_double_angle;
    const prStr = _profDimsM(pkg.stringer.profile_name);
    const deckSys = (pkg.config.deck_system || 'METAL_DECK').toUpperCase();
    const th = (d2.slope_angle_deg || 32) * Math.PI / 180;

    const bW = 0.36, bH = 0.46, bT = 0.020, bLen = 0.84;
    _box(root, bW, bT, bLen, M.colSteel, [0, bH / 2 - bT / 2, 0]);
    _box(root, bW, bT, bLen, M.colSteel, [0, -bH / 2 + bT / 2, 0]);
    _box(root, bT, bH - 2 * bT, bLen, M.colSteel, [bW / 2 - bT / 2, 0, 0]);
    _box(root, bT, bH - 2 * bT, bLen, M.colSteel, [-bW / 2 + bT / 2, 0, 0]);
    _addDetailDeck3D(root, -bW / 2 - 0.16, bW + 0.18, bH / 2, bLen, deckSys, _showFinish, M, true);

    const xFace = bW / 2;
    const gap = (d2.gap_mm || 10) / 1000;
    const gInc = new THREE.Group();
    _iBeamX(gInc, 0.72, prStr, M.strSteel, 0, 0, 0);
    gInc.position.set(xFace + gap + (prStr.d / 2) * Math.sin(th), 0.03, 0);
    gInc.rotation.z = -th;
    _tag(gInc, `شمشیری مایل (${pkg.stringer.profile_name} — ${d2.slope_angle_deg}°)`, `برش Vu=${d2.vu_kN} kN و مؤلفه محوری مایل Nu=${d2.nu_axial_kN} kN متصل به تیر باکس با دو نبشی ${d2.angle_profile} (L=${d2.angle_length_skew_mm}mm).`, '#38bdf8');
    root.add(gInc);

    const d2Fake = { ...d1, angle_length_mm: d2.angle_length_skew_mm, aw_a_sel_mm: d2.weld_aw_mm, aw_b_sel_mm: d2.weld_aw_mm, gap_mm: d2.gap_mm };
    _addDoubleAngleJoint3D(root, xFace, 0.01, 0, prStr, d2Fake, 1, M);

    labels.push(
      { pos: [0, bH / 2 + 0.06, -0.25], text: `تیر باکس + ${deckSys}`, detail: `تیر باکس کوپلینگ + دال ${deckSys}`, color: '#cbd5e1' },
      { pos: [xFace + 0.42, -0.20, 0.04], text: `شمشیری مایل ${pkg.stringer.profile_name} (${d2.slope_angle_deg}°)`, detail: `Vu=${d2.vu_kN} kN | Nu=${d2.nu_axial_kN} kN`, color: '#38bdf8' },
      { pos: [xFace + 0.06, 0.08, 0.09], text: `2×${d2.angle_profile} (L=${d2.angle_length_skew_mm})`, detail: `جوش اتصال مایل aw=${d2.weld_aw_mm}mm`, color: '#fbbf24' }
    );
    return _finalize(root, labels, 1.45);
  }

  function _buildDetail4_3D(pkg) {
    const M = _M();
    const root = new THREE.Group();
    const labels = [];
    const d4 = pkg.connections.detail4_shear_wall;
    const d1 = pkg.connections.detail1_double_angle;
    const prStr = _profDimsM(pkg.stringer.profile_name);
    const deckSys = (pkg.config.deck_system || 'METAL_DECK').toUpperCase();

    const plH = (d4.plate_h_mm || 420) / 1000;
    const plW = (d4.plate_w_mm || 280) / 1000;
    const plT = (d4.plate_t_mm || 15) / 1000;
    const hef = (d4.anchor_hef_mm || 200) / 1000;
    const ancR = ((d4.anchor_diam_mm || 20) / 1000) * 0.5;
    const nRows = Math.max(2, Math.round((d4.anchor_count || 6) / 2));

    const wallT = 0.34;
    _box(root, wallT, 0.90, 0.84, M.wallTrans, [-wallT / 2, 0.04, 0]);
    _tag(_box(root, plT, plH, plW, M.plateGreen, [plT / 2, 0, 0]), `صفحه مدفون دیوار برشی (PL ${d4.plate_h_mm}×${d4.plate_w_mm}×${d4.plate_t_mm})`, `مهار شده با ${d4.anchor_count}×M${d4.anchor_diam_mm} (طول کاشت ≥ ${d4.anchor_hef_mm}mm) | اندرکنش ACI 318 = ${d4.interaction_dcr} ≤ 1.0.`, '#34d399');

    for (let i = 0; i < nRows; i++) {
      const yr = -plH * 0.38 + (i / (nRows - 1)) * (plH * 0.76);
      for (const zs of [-plW * 0.34, plW * 0.34]) {
        _cyl(root, ancR, hef + plT + 0.03, M.boltMat, [-hef / 2 + plT / 2, yr, zs], 'x');
        _cyl(root, ancR * 1.75, 0.018, M.boltMat, [plT + 0.01, yr, zs], 'x');
      }
    }

    _iBeamX(root, 0.65, prStr, M.strSteel, plT + 0.010, 0, 0);
    const d4Web = { ...d1, angle_leg_mm: 80, angle_thick_mm: 8, angle_length_mm: d4.web_angle_len_mm, aw_a_sel_mm: d4.weld_aw_mm, aw_b_sel_mm: d4.weld_aw_mm, gap_mm: 10 };
    _addDoubleAngleJoint3D(root, plT, 0, 0, prStr, d4Web, 1, M);

    const wLeg = 0.08, wT = 0.008, sLen = (d4.seat_angle_len_mm || 150) / 1000;
    const yBot = -prStr.d / 2;
    _box(root, wLeg, wT, sLen, M.plateAmber, [plT + wLeg / 2, yBot - wT / 2, 0]);
    _box(root, wT, wLeg, sLen, M.plateAmber, [plT + wT / 2, yBot - wLeg / 2, 0]);
    _box(root, 0.007, 0.007, sLen, M.weldRed, [plT + 0.004, yBot - wLeg - 0.003, 0], false);

    _addDetailDeck3D(root, plT + 0.01, 0.64, prStr.d / 2, 0.78, deckSys, _showFinish, M, true);

    labels.push(
      { pos: [-wallT * 0.5, 0.38, 0], text: `دیوار برشی (${d4.anchor_count}×M${d4.anchor_diam_mm})`, detail: `کاشت ${d4.anchor_count}×M${d4.anchor_diam_mm} طول ${d4.anchor_hef_mm}mm | اندرکنش=${d4.interaction_dcr}`, color: '#cbd5e1' },
      { pos: [plT, plH / 2, plW / 2], text: `PL ${d4.plate_h_mm}×${d4.plate_w_mm}×${d4.plate_t_mm}`, detail: `صفحه مدفون فولادی`, color: '#34d399' },
      { pos: [plT + wLeg, yBot - 0.04, 0.06], text: `جان ${d4.web_angles} + نشیمن ${d4.seat_angle}`, detail: `جوش aw=${d4.weld_aw_mm}mm`, color: '#fb923c' },
      { pos: [0.35, prStr.d / 2 + 0.08, -0.22], text: `سقف: ${deckSys}`, detail: `برشگیرها و دال سقف ${deckSys}`, color: '#fbbf24' }
    );
    return _finalize(root, labels, 1.42);
  }

  function _buildFooting3D(pkg) {
    const M = _M();
    const root = new THREE.Group();
    const labels = [];
    const df = pkg.connections.detail_footing;
    const prStr = _profDimsM(pkg.stringer.profile_name);
    const th = (pkg.architecture.slope_angle_deg || 32) * Math.PI / 180;

    const plL = (df.plate_l_mm || 300) / 1000;
    const plB = (df.plate_b_mm || 220) / 1000;
    const plT = (df.plate_t_mm || 15) / 1000;
    const hef = (df.anchor_hef_mm || 250) / 1000;
    const bR = ((df.anchor_diam_mm || 16) / 1000) * 0.5;

    _box(root, 0.85, 0.38, 0.65, M.wallTrans, [0, -0.19, 0]);
    _tag(_box(root, plL, plT, plB, M.plateAmber, [0, plT / 2, 0]), `صفحه ستون پای رمپ (PL ${df.plate_l_mm}×${df.plate_b_mm}×${df.plate_t_mm})`, `متصل به فونداسیون با ${df.anchor_count}×M${df.anchor_diam_mm} قلاب‌دار (L=${df.anchor_hef_mm}mm) | فشار اتکایی fp=${df.bearing_stress_mpa} ≤ ${df.bearing_capacity_mpa} MPa.`, '#fbbf24');
    for (const sx of [-plL * 0.36, plL * 0.36]) {
      for (const sz of [-plB * 0.34, plB * 0.34]) {
        _cyl(root, bR, hef + plT + 0.03, M.boltMat, [sx, -hef / 2 + plT / 2, sz], 'y');
        _cyl(root, bR * 1.8, 0.016, M.boltMat, [sx, plT + 0.008, sz], 'y');
        _cyl(root, bR, 0.06, M.boltMat, [sx + 0.025, -hef, sz], 'x');
      }
    }
    const gStr = new THREE.Group();
    _iBeamX(gStr, 0.72, prStr, M.strSteel, 0, prStr.d / 2, 0);
    gStr.position.set(-0.08, plT, 0);
    gStr.rotation.z = th;
    root.add(gStr);
    _box(root, prStr.d / Math.cos(th) * 0.75, 0.010, prStr.bf + 0.02, M.weldRed, [0.02, plT + 0.005, 0], false);

    labels.push(
      { pos: [0.24, 0.32, 0], text: `شمشیری ${pkg.stringer.profile_name} (${pkg.architecture.slope_angle_deg}°)`, detail: `Vu=${df.vu_vert_kN} kN | Hu=${df.hu_horiz_kN} kN`, color: '#38bdf8' },
      { pos: [plL * 0.45, plT, plB * 0.45], text: `PL ${df.plate_l_mm}×${df.plate_b_mm}×${df.plate_t_mm}`, detail: `صفحه ستون + جوش aw=${df.weld_aw_mm}mm | fp=${df.bearing_stress_mpa} MPa`, color: '#fbbf24' },
      { pos: [-plL * 0.36, -0.15, plB * 0.34], text: `${df.anchor_count}×M${df.anchor_diam_mm} (L=${df.anchor_hef_mm})`, detail: `انکربولت‌های قلاب‌دار فونداسیون`, color: '#e2e8f0' }
    );
    return _finalize(root, labels, 1.45);
  }

  function _buildDetailP6_3D(pkg) {
    const M = _M();
    const root = new THREE.Group();
    const labels = [];
    const p6 = pkg.connections.detail_p6_sliding;
    const prStr = _profDimsM(pkg.stringer.profile_name);
    const deckSys = (pkg.config.deck_system || 'METAL_DECK').toUpperCase();

    const gap = Math.max(0.030, (p6.seismic_gap_mm || 32) / 1000);
    const seatLen = (p6.seat_bearing_len_mm || 150) / 1000;
    const slotLen = (p6.slot_length_mm || 90) / 1000;
    const padT = (p6.pad_thickness_mm || 12) / 1000;
    const bR = ((p6.bolt_diam_mm || 16) / 1000) * 0.5;

    _box(root, 0.36, 0.90, 0.40, M.colSteel, [-0.18, 0.05, 0]);
    const ySeatTop = -prStr.d / 2 - padT * 2;
    _box(root, seatLen + 0.04, 0.022, prStr.bf + 0.14, M.plateOrange, [(seatLen + 0.04) / 2, ySeatTop - 0.011, 0]);
    _box(root, seatLen * 0.85, 0.14, 0.014, M.plateOrange, [seatLen * 0.425, ySeatTop - 0.09, 0]);
    _box(root, seatLen * 0.78, padT, prStr.bf + 0.06, M.plateAmber, [gap + seatLen * 0.38, ySeatTop + padT * 0.5, 0]);
    _box(root, seatLen * 0.78, padT, prStr.bf + 0.06, M.boltMat, [gap + seatLen * 0.38, ySeatTop + padT * 1.55, 0]);
    _tag(_box(root, gap, prStr.d + 0.16, prStr.bf + 0.16, M.foamGap, [gap / 2, 0.06, 0], false), `درز جداسازی پیوست ۶ (${p6.seismic_gap_mm}mm)`, `پرشده با پشم‌سنگ ضد رطوبت یا یونولیت | بالشتک لغزشی بدون جوش | سوراخ لوبیایی L=${p6.slot_length_mm}mm | نشیمن ایمن ${p6.seat_bearing_len_mm}mm.`, '#10b981');

    _iBeamX(root, 0.62, prStr, M.strSteel, gap, 0, 0);
    _addDetailDeck3D(root, gap, 0.60, prStr.d / 2, 0.58, deckSys, _showFinish, M, true);

    for (const zs of [-prStr.bf * 0.32, prStr.bf * 0.32]) {
      _box(root, slotLen, 0.005, bR * 2.2, M.weldRed, [gap + seatLen * 0.42, -prStr.d / 2 + prStr.tf + 0.003, zs], false);
      _cyl(root, bR, 0.085, M.boltMat, [gap + seatLen * 0.42, ySeatTop + 0.01, zs], 'y');
      _cyl(root, bR * 1.8, 0.015, M.boltMat, [gap + seatLen * 0.42, -prStr.d / 2 + prStr.tf + 0.015, zs], 'y');
    }

    labels.push(
      { pos: [gap / 2, prStr.d / 2 + 0.14, 0.06], text: `درز پیوست ۶ = ${p6.seismic_gap_mm}mm`, detail: `پشم‌سنگ ضد رطوبت / پلی‌استایرن`, color: '#10b981' },
      { pos: [gap + seatLen * 0.42, ySeatTop - 0.08, 0.08], text: `بالشتک لغزشی (${p6.seat_bearing_len_mm}mm)`, detail: `مطلقاً به یکدیگر جوش نشوند!`, color: '#fbbf24' },
      { pos: [gap + seatLen * 0.42, -prStr.d / 2 + 0.02, 0.07], text: `سوراخ لوبیایی L=${p6.slot_length_mm}mm`, detail: `پیچ راهنما Ø${p6.bolt_diam_mm}mm`, color: '#f87171' }
    );
    return _finalize(root, labels, 1.44);
  }

  // =========================================================================
  // نقشه‌های مهندسی ۲بعدی کامل اتوکدی برای هر ۶ نما (با حاشیه امن بالا برای HUD!)
  // =========================================================================
  function _svgDeckLayer(x, yTopBeam, w, deckSys, hDeck = 28, hFin = 16) {
    const sys = (deckSys || 'METAL_DECK').toUpperCase();
    let out = '';
    if (sys === 'LIGHT_STEEL') {
      out += `<rect x="${x}" y="${yTopBeam - 6}" width="${w}" height="6" fill="#64748b" stroke="#cbd5e1" stroke-width="1.2"/>`;
      return { svg: out, yTOS: yTopBeam - 6, yAFL: yTopBeam - 6, lbl: 'ورق آجدار فولادی (t=6mm)' };
    }
    if (sys === 'METAL_DECK') {
      out += `<rect x="${x}" y="${yTopBeam - hDeck}" width="${w}" height="${hDeck}" fill="rgba(56,189,248,0.20)" stroke="#38bdf8" stroke-width="1.3"/>`;
      let path = `M ${x} ${yTopBeam}`;
      const n = Math.max(4, Math.round(w / 28)), st = w / n;
      for (let i = 0; i < n; i++) {
        path += ` L ${(x + i * st + st * 0.25).toFixed(1)} ${yTopBeam - 11} L ${(x + i * st + st * 0.75).toFixed(1)} ${yTopBeam - 11} L ${(x + (i + 1) * st).toFixed(1)} ${yTopBeam}`;
      }
      out += `<path d="${path}" fill="none" stroke="#ef4444" stroke-width="1.8"/>`;
      out += `<rect x="${x}" y="${yTopBeam - hDeck - hFin}" width="${w}" height="${hFin}" fill="rgba(226,199,153,0.28)" stroke="#eab308" stroke-width="1"/>`;
      return { svg: out, yTOS: yTopBeam - hDeck, yAFL: yTopBeam - hDeck - hFin, lbl: 'دال عرشه فولادی (135mm)' };
    }
    if (sys === 'JACK_ARCH') {
      out += `<rect x="${x}" y="${yTopBeam - hDeck}" width="${w}" height="${hDeck}" fill="rgba(194,65,12,0.34)" stroke="#f97316" stroke-width="1.4"/>`;
      for (let bx = x + 18; bx < x + w - 8; bx += 18) out += `<line x1="${bx}" y1="${yTopBeam - hDeck}" x2="${bx}" y2="${yTopBeam}" stroke="#fed7aa" stroke-width="1" opacity="0.7"/>`;
      out += `<rect x="${x}" y="${yTopBeam - hDeck - hFin}" width="${w}" height="${hFin}" fill="rgba(226,199,153,0.28)" stroke="#eab308" stroke-width="1"/>`;
      return { svg: out, yTOS: yTopBeam - hDeck, yAFL: yTopBeam - hDeck - hFin, lbl: 'طاق ضربی + ملات رگلاژ' };
    }
    out += `<rect x="${x}" y="${yTopBeam - hDeck}" width="${w}" height="${hDeck}" fill="rgba(56,189,248,0.22)" stroke="#38bdf8" stroke-width="1.3"/>`;
    out += `<line x1="${x + 6}" y1="${yTopBeam - hDeck * 0.5}" x2="${x + w - 6}" y2="${yTopBeam - hDeck * 0.5}" stroke="#e2e8f0" stroke-width="1.3" stroke-dasharray="5,3"/>`;
    for (let sx = x + 28; sx < x + w - 16; sx += 52) out += `<rect x="${sx}" y="${yTopBeam - 14}" width="12" height="14" fill="none" stroke="#fde047" stroke-width="1.6"/>`;
    out += `<rect x="${x}" y="${yTopBeam - hDeck - hFin}" width="${w}" height="${hFin}" fill="rgba(226,199,153,0.28)" stroke="#eab308" stroke-width="1"/>`;
    return { svg: out, yTOS: yTopBeam - hDeck, yAFL: yTopBeam - hDeck - hFin, lbl: 'دال بتنی کامپوزیت + برشگیر UNP50' };
  }

  function _svgLevelTag(x, y, code) {
    return `<line x1="${x - 36}" y1="${y}" x2="${x + 12}" y2="${y}" stroke="#eab308" stroke-width="1" stroke-dasharray="6,2"/>
      <polygon points="${x - 8},${y} ${x - 13},${y - 8} ${x - 3},${y - 8}" fill="none" stroke="#eab308" stroke-width="1.1"/>
      <text x="${x - 36}" y="${y - 3}" fill="#eab308" font-size="8.5" font-weight="700" font-family="Consolas">${code}</text>`;
  }

  function _build2DSvg(pkg, viewKey) {
    const a = pkg.architecture, s = pkg.stringer, lb = pkg.landing_beam, c = pkg.connections;
    const deckSys = (pkg.config.deck_system || 'METAL_DECK').toUpperCase();
    const head = (t) => `<rect width="740" height="350" fill="var(--canvas-bg)"/><text x="370" y="60" text-anchor="middle" fill="#38bdf8" font-size="12.5" font-weight="800" font-family="Consolas">${t}</text>`;

    if (viewKey === 'FULL') {
      const L = Math.max(2, a.used_length_m || a.box_length_clear_m), W = Math.max(1.2, a.used_width_m || a.box_width_clear_m);
      const sc = Math.min(260 / L, 165 / W);
      const px0 = 56, py0 = 102, pw = L * sc, ph = W * sc;
      const xLf = px0 + a.landing_floor_len_m * sc, wRm = a.ramp_horiz_len_m * sc;
      const fwPx = Math.min(ph * 0.47, a.flight_width_m * sc), eyePx = Math.max(4, ph - 2 * fwPx);
      let plan = `<rect x="${px0}" y="${py0}" width="${pw.toFixed(1)}" height="${ph.toFixed(1)}" fill="rgba(30,58,95,0.28)" stroke="#94a3b8" stroke-width="1.8"/>`;
      for (const cx of [px0 - 7, px0 + pw - 5]) for (const cy of [py0 - 7, py0 + ph - 5]) plan += `<rect x="${cx.toFixed(1)}" y="${cy.toFixed(1)}" width="12" height="12" fill="#f59e0b" stroke="#0f172a"/>`;
      for (const sy of [py0 + 6, py0 + fwPx - 6, py0 + fwPx + eyePx + 6, py0 + ph - 6]) {
        plan += `<line x1="${px0}" y1="${sy.toFixed(1)}" x2="${(px0 + pw).toFixed(1)}" y2="${sy.toFixed(1)}" stroke="#10b981" stroke-width="2.2"/>`;
      }
      const nt = Math.max(1, a.n_treads_per_flight);
      for (let i = 0; i <= nt; i++) {
        const sx = xLf + (i / nt) * wRm;
        plan += `<line x1="${sx.toFixed(1)}" y1="${py0}" x2="${sx.toFixed(1)}" y2="${(py0 + fwPx).toFixed(1)}" stroke="#fb923c" stroke-width="1" stroke-dasharray="3,2"/>`;
        plan += `<line x1="${sx.toFixed(1)}" y1="${(py0 + fwPx + eyePx).toFixed(1)}" x2="${sx.toFixed(1)}" y2="${(py0 + ph).toFixed(1)}" stroke="#38bdf8" stroke-width="1.2"/>`;
      }
      const ex0 = 408, eyB = 278, eH = 160, eW = 285;
      const eLf = (a.landing_floor_len_m / L) * eW, eRm = (a.ramp_horiz_len_m / L) * eW;
      const eyM = eyB - eH * 0.5, eyT = eyB - eH;
      const elev = `
        <path d="M ${ex0} ${eyB} L ${(ex0 + eLf).toFixed(1)} ${eyB} L ${(ex0 + eLf + eRm).toFixed(1)} ${eyM.toFixed(1)} L ${(ex0 + eW).toFixed(1)} ${eyM.toFixed(1)}" fill="none" stroke="#38bdf8" stroke-width="5" stroke-linejoin="round"/>
        <path d="M ${(ex0 + eW).toFixed(1)} ${eyM.toFixed(1)} L ${(ex0 + eLf + eRm).toFixed(1)} ${eyM.toFixed(1)} L ${(ex0 + eLf).toFixed(1)} ${eyT.toFixed(1)} L ${ex0} ${eyT.toFixed(1)}" fill="none" stroke="#fb923c" stroke-width="4" stroke-dasharray="6,3" stroke-linejoin="round"/>
        <rect x="${ex0 - 8}" y="${eyB}" width="12" height="18" fill="#1e40af" stroke="#93c5fd"/><rect x="${ex0 - 8}" y="${eyT}" width="12" height="18" fill="#1e40af" stroke="#93c5fd"/>
        <rect x="${ex0 + eW - 4}" y="${eyM}" width="12" height="18" fill="#d97706" stroke="#fde68a"/>
        ${_svgLevelTag(ex0 - 8, eyB, '+0.00')} ${_svgLevelTag(ex0 + eW + 34, eyM, '+' + (a.story_height_m / 2).toFixed(2))} ${_svgLevelTag(ex0 - 8, eyT, '+' + a.story_height_m.toFixed(2))}
        <circle cx="${ex0 + eW}" cy="${eyM + 8}" r="11" fill="none" stroke="#ef4444" stroke-width="1.4" stroke-dasharray="3,2"/><text x="${ex0 + eW - 22}" y="${eyM + 32}" fill="#ef4444" font-size="8.5" font-family="Consolas">D1 / P6</text>
      `;
      return `<svg dir="ltr" viewBox="0 0 740 350">${head(`FRAMING PLAN & LONGITUDINAL SECTION — ${s.profile_name} | ${deckSys}`)}
        <text x="${(px0 + pw / 2).toFixed(1)}" y="88" text-anchor="middle" fill="#cbd5e1" font-size="10.5" font-weight="700" font-family="Consolas">FRAMING PLAN (${L.toFixed(2)}×${W.toFixed(2)}m)</text>
        ${plan}
        <text x="${(px0 + pw / 2).toFixed(1)}" y="${(py0 + ph + 26).toFixed(1)}" text-anchor="middle" fill="#10b981" font-size="9.5" font-family="Consolas">4×${s.profile_name} | Landing: ${lb.profile_name} | Gap P6=${a.seismic_gap_p6_mm}mm</text>
        <line x1="358" y1="78" x2="358" y2="328" stroke="var(--border)" stroke-dasharray="4,4"/>
        <text x="550" y="88" text-anchor="middle" fill="#cbd5e1" font-size="10.5" font-weight="700" font-family="Consolas">SECTION A-A (H=${a.story_height_m}m | θ=${a.slope_angle_deg}°)</text>
        ${elev}
        <text x="550" y="328" text-anchor="middle" fill="#eab308" font-size="9.5" font-family="Consolas">${a.n_risers_total} Risers (${a.riser_h_cm}×${a.tread_b_cm}cm) | Kink PL 2×${s.kink_plate.plate_thickness_mm}mm</text>
      </svg>`;
    }

    if (viewKey === 'D1') {
      const d1 = c.detail1_double_angle;
      const dk1 = _svgDeckLayer(86, 152, 238, deckSys);
      const dk2 = _svgDeckLayer(442, 152, 224, deckSys);
      return `<svg dir="ltr" viewBox="0 0 740 350">${head(`DETAIL 1 & SECTION 1 — 2×${d1.angle_profile} (L=${d1.angle_length_mm}mm) | ${deckSys}`)}
        <text x="195" y="84" text-anchor="middle" fill="#10b981" font-size="10.5" font-weight="800" font-family="Consolas">DETAIL 1 (SC 1:10)</text>
        ${dk1.svg}
        ${_svgLevelTag(78, dk1.yAFL, 'A.F.L.')}${_svgLevelTag(78, dk1.yTOS, 'T.O.S.')}${_svgLevelTag(78, 152, 'T.O.B.')}
        <rect x="86" y="152" width="66" height="10" fill="#1e40af" stroke="#60a5fa"/><rect x="86" y="266" width="66" height="10" fill="#1e40af" stroke="#60a5fa"/><rect x="114" y="162" width="10" height="104" fill="#1e40af" stroke="#60a5fa"/>
        <rect x="136" y="156" width="188" height="8" fill="#0284c7" stroke="#38bdf8"/><rect x="136" y="246" width="188" height="8" fill="#0284c7" stroke="#38bdf8"/><rect x="136" y="164" width="188" height="82" fill="rgba(2,132,199,0.28)" stroke="#38bdf8"/>
        <rect x="124" y="170" width="44" height="70" fill="rgba(234,88,12,0.72)" stroke="#fb923c" stroke-width="1.6"/>
        <line x1="124" y1="170" x2="124" y2="240" stroke="#ef4444" stroke-width="3.5"/><line x1="168" y1="170" x2="168" y2="240" stroke="#ef4444" stroke-width="3"/>
        <text x="200" y="298" text-anchor="middle" fill="#fb923c" font-size="9.5" font-family="Consolas">Gap=${d1.gap_mm}mm | 2×${d1.angle_profile} L=${d1.angle_length_mm}mm | Weld A=${d1.aw_a_sel_mm}, B=${d1.aw_b_sel_mm}mm</text>
        <line x1="378" y1="78" x2="378" y2="328" stroke="var(--border)" stroke-dasharray="4,4"/>
        <text x="554" y="84" text-anchor="middle" fill="#10b981" font-size="10.5" font-weight="800" font-family="Consolas">SECTION 1 (SC 1:10)</text>
        ${dk2.svg}
        <rect x="442" y="152" width="224" height="124" fill="rgba(30,64,175,0.20)" stroke="#60a5fa" stroke-width="1.5"/>
        <rect x="524" y="158" width="60" height="8" fill="#38bdf8"/><rect x="524" y="244" width="60" height="8" fill="#38bdf8"/><rect x="550" y="166" width="8" height="78" fill="#38bdf8"/>
        <rect x="514" y="172" width="34" height="66" fill="rgba(234,88,12,0.72)" stroke="#fb923c" stroke-width="1.5"/>
        <rect x="560" y="172" width="34" height="66" fill="rgba(234,88,12,0.72)" stroke="#fb923c" stroke-width="1.5"/>
        <text x="554" y="298" text-anchor="middle" fill="#38bdf8" font-size="9.5" font-family="Consolas">Stringer ${s.profile_name} -> Support ${lb.profile_name} | Ru=${d1.ru_kN} kN</text>
        <text x="370" y="332" text-anchor="middle" fill="#eab308" font-size="9.5" font-family="Consolas">${dk1.lbl}</text>
      </svg>`;
    }

    if (viewKey === 'D4') {
      const d4 = c.detail4_shear_wall;
      const dk = _svgDeckLayer(158, 154, 188, deckSys);
      return `<svg dir="ltr" viewBox="0 0 740 350">${head(`DETAIL 4 & DETAIL 7 (SHEAR WALL EMBED PLATE) — ${deckSys}`)}
        <text x="200" y="84" text-anchor="middle" fill="#10b981" font-size="10.5" font-weight="800" font-family="Consolas">DETAIL 4 — SHEAR WALL (SC 1:10)</text>
        ${dk.svg}
        <rect x="74" y="96" width="76" height="200" fill="rgba(100,116,139,0.38)" stroke="#94a3b8" stroke-width="1.8"/>
        <rect x="150" y="128" width="8" height="148" fill="#059669" stroke="#34d399"/>
        <line x1="88" y1="145" x2="162" y2="145" stroke="#e2e8f0" stroke-width="3"/><line x1="88" y1="202" x2="162" y2="202" stroke="#e2e8f0" stroke-width="3"/><line x1="88" y1="258" x2="162" y2="258" stroke="#e2e8f0" stroke-width="3"/>
        <rect x="164" y="154" width="182" height="8" fill="#38bdf8"/><rect x="164" y="238" width="182" height="8" fill="#38bdf8"/><rect x="164" y="162" width="182" height="76" fill="rgba(2,132,199,0.28)" stroke="#38bdf8"/>
        <rect x="158" y="168" width="44" height="64" fill="rgba(234,88,12,0.72)" stroke="#fb923c" stroke-width="1.5"/>
        <path d="M 158 246 L 204 246 L 204 252 L 164 252 L 164 282 L 158 282 Z" fill="#d97706" stroke="#fde68a"/>
        <text x="206" y="318" text-anchor="middle" fill="#fb923c" font-size="9.5" font-family="Consolas">Web ${d4.web_angles} + Seat ${d4.seat_angle} | aw=${d4.weld_aw_mm}mm</text>
        <line x1="392" y1="78" x2="392" y2="332" stroke="var(--border)" stroke-dasharray="4,4"/>
        <text x="562" y="84" text-anchor="middle" fill="#10b981" font-size="10.5" font-weight="800" font-family="Consolas">DETAIL 7 — EMBED PLATE (SC 1:10)</text>
        <rect x="498" y="106" width="128" height="176" fill="rgba(5,150,105,0.20)" stroke="#34d399" stroke-width="2"/>
        ${[126, 194, 262].map((yy) => `<circle cx="518" cy="${yy}" r="6" fill="#eab308" stroke="#fff"/><circle cx="606" cy="${yy}" r="6" fill="#eab308" stroke="#fff"/>`).join('')}
        <rect x="536" y="148" width="52" height="7" fill="#38bdf8"/><rect x="536" y="226" width="52" height="7" fill="#38bdf8"/><rect x="558" y="155" width="8" height="71" fill="#38bdf8"/>
        <rect x="530" y="160" width="26" height="60" fill="rgba(234,88,12,0.75)" stroke="#fb923c"/><rect x="568" y="160" width="26" height="60" fill="rgba(234,88,12,0.75)" stroke="#fb923c"/>
        <rect x="538" y="233" width="48" height="24" fill="rgba(217,119,6,0.72)" stroke="#fde68a"/>
        <text x="562" y="302" text-anchor="middle" fill="#34d399" font-size="9.5" font-family="Consolas">PL ${d4.plate_h_mm}×${d4.plate_w_mm}×${d4.plate_t_mm}mm | ${d4.anchor_count}×M${d4.anchor_diam_mm} (hef≥${d4.anchor_hef_mm}mm)</text>
        <text x="562" y="320" text-anchor="middle" fill="#cbd5e1" font-size="9" font-family="Consolas">ACI 318 Interaction = ${d4.interaction_dcr} ≤ 1.0</text>
      </svg>`;
    }

    if (viewKey === 'D2') {
      const d2 = c.detail2_box_skew;
      const dk = _svgDeckLayer(120, 140, 215, deckSys);
      return `<svg dir="ltr" viewBox="0 0 740 350">${head(`DETAIL 2 — INCLINED STRINGER TO BOX BEAM (θ=${d2.slope_angle_deg}°) | ${deckSys}`)}
        ${dk.svg}
        <rect x="195" y="140" width="135" height="145" fill="rgba(51,65,85,0.55)" stroke="#94a3b8" stroke-width="2.2"/>
        <rect x="205" y="150" width="115" height="125" fill="var(--canvas-bg)" stroke="#64748b" stroke-width="1.2"/>
        <g transform="translate(338,185) rotate(${d2.slope_angle_deg})">
          <rect x="0" y="-36" width="240" height="72" fill="rgba(2,132,199,0.30)" stroke="#38bdf8" stroke-width="1.8"/>
          <rect x="0" y="-36" width="240" height="8" fill="#38bdf8"/><rect x="0" y="28" width="240" height="8" fill="#38bdf8"/>
        </g>
        <rect x="330" y="152" width="42" height="78" fill="rgba(217,119,6,0.78)" stroke="#fbbf24" stroke-width="1.6"/>
        <line x1="330" y1="152" x2="330" y2="230" stroke="#ef4444" stroke-width="3.5"/>
        <text x="262" y="218" text-anchor="middle" fill="#cbd5e1" font-size="10" font-weight="700" font-family="Consolas">Coupling Box</text>
        <text x="370" y="322" text-anchor="middle" fill="#fbbf24" font-size="10" font-family="Consolas">2×${d2.angle_profile} (L_skew=${d2.angle_length_skew_mm}mm) | aw=${d2.weld_aw_mm}mm | Vu=${d2.vu_kN} kN , Nu=${d2.nu_axial_kN} kN</text>
      </svg>`;
    }

    if (viewKey === 'FOOT') {
      const df = c.detail_footing;
      return `<svg dir="ltr" viewBox="0 0 740 350">${head(`DETAIL FOOTING — BASE PLATE & ANCHOR BOLTS (PL ${df.plate_l_mm}×${df.plate_b_mm}×${df.plate_t_mm})`)}
        <rect x="130" y="232" width="480" height="88" fill="rgba(100,116,139,0.34)" stroke="#94a3b8" stroke-width="2"/>
        <rect x="240" y="220" width="260" height="12" fill="#d97706" stroke="#fde68a" stroke-width="1.6"/>
        <line x1="272" y1="214" x2="272" y2="294" stroke="#e2e8f0" stroke-width="4"/><line x1="272" y1="294" x2="290" y2="294" stroke="#e2e8f0" stroke-width="4"/>
        <line x1="468" y1="214" x2="468" y2="294" stroke="#e2e8f0" stroke-width="4"/><line x1="468" y1="294" x2="450" y2="294" stroke="#e2e8f0" stroke-width="4"/>
        <g transform="translate(320,220) rotate(${-a.slope_angle_deg})">
          <rect x="0" y="-70" width="230" height="70" fill="rgba(2,132,199,0.34)" stroke="#38bdf8" stroke-width="1.8"/>
          <rect x="0" y="-70" width="230" height="8" fill="#38bdf8"/><rect x="0" y="-8" width="230" height="8" fill="#38bdf8"/>
        </g>
        <line x1="316" y1="220" x2="442" y2="220" stroke="#ef4444" stroke-width="4"/>
        <text x="370" y="338" text-anchor="middle" fill="#38bdf8" font-size="10" font-family="Consolas">Base PL ${df.plate_l_mm}×${df.plate_b_mm}×${df.plate_t_mm}mm | ${df.anchor_count}×M${df.anchor_diam_mm} (hef=${df.anchor_hef_mm}mm) | fp=${df.bearing_stress_mpa}/${df.bearing_capacity_mpa} MPa</text>
      </svg>`;
    }

    const p6 = c.detail_p6_sliding;
    const dk = _svgDeckLayer(268, 152, 320, deckSys);
    return `<svg dir="ltr" viewBox="0 0 740 350">${head(`DETAIL P6-2800 — SEISMIC SLIDING ISOLATION SEAT | ${deckSys}`)}
      ${dk.svg}
      <rect x="130" y="88" width="110" height="218" fill="rgba(51,65,85,0.58)" stroke="#94a3b8" stroke-width="2"/>
      <polygon points="240,248 395,248 395,260 240,295" fill="rgba(234,88,12,0.72)" stroke="#fb923c" stroke-width="1.6"/>
      <rect x="275" y="238" width="95" height="10" fill="#d97706" stroke="#fde68a"/><rect x="275" y="228" width="95" height="9" fill="#e2e8f0" stroke="#94a3b8"/>
      <rect x="240" y="106" width="28" height="132" fill="rgba(16,185,129,0.48)" stroke="#10b981" stroke-width="1.6" stroke-dasharray="4,2"/>
      <rect x="268" y="152" width="320" height="8" fill="#38bdf8"/><rect x="268" y="220" width="320" height="8" fill="#38bdf8"/><rect x="268" y="160" width="320" height="60" fill="rgba(2,132,199,0.28)" stroke="#38bdf8"/>
      <line x1="322" y1="212" x2="322" y2="265" stroke="#ef4444" stroke-width="4"/>
      <text x="185" y="200" text-anchor="middle" fill="#e2e8f0" font-size="10.5" font-weight="700" font-family="Consolas">COLUMN</text>
      <text x="370" y="328" text-anchor="middle" fill="#10b981" font-size="10" font-family="Consolas">Gap=${p6.seismic_gap_mm}mm (Rockwool/EPS) | Seat=${p6.seat_bearing_len_mm}mm | Slotted Hole L=${p6.slot_length_mm}mm (DO NOT WELD PADS!)</text>
    </svg>`;
  }

  function setShowFinish(flag) {
    _showFinish = Boolean(flag);
    if (_lastCall) show(_lastCall.hostId, _lastCall.pkg, _lastCall.viewKey);
  }

  function show(hostId, pkg, viewKey = 'FULL') {
    _lastCall = { hostId, pkg, viewKey };
    const builders = {
      FULL: _buildFullStair3D,
      D1:   _buildDetail1_3D,
      D2:   _buildDetail2_3D,
      D4:   _buildDetail4_3D,
      FOOT: _buildFooting3D,
      P6:   _buildDetailP6_3D,
    };
    const fn = builders[viewKey] || _buildFullStair3D;
    const svgHtml = _build2DSvg(pkg, viewKey);
    if (typeof ThreeViewers !== 'undefined' && typeof ThreeViewers.showCustom3D === 'function') {
      ThreeViewers.showCustom3D(hostId, svgHtml, fn, pkg);
    } else if (typeof ThreeViewers !== 'undefined') {
      ThreeViewers.show2DZoomable(hostId, svgHtml);
    }
  }

  return { show, setShowFinish };
})();