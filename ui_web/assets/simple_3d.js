/* ui_web/assets/simple_3d.js
 * موتور نمایش سه‌بعدی تعاملی (Three.js) برای تمام ۶ تیپ اتصال ساده (مفصلی) جوشی
 * منطبق با مبحث دهم مقررات ملی ساختمان و آیین‌نامه AISC 360 (SteelConnPro v2.0):
 *   ۱. SIMPLE_2L         : نبشی دوبل جان (2L) + جوش Cشکل A + جوش B با برگشت فوقانی 2awB
 *   ۲. SIMPLE_1L         : نبشی تک جان (1L) + جوش Cشکل A + جوش B نامتقارن سه‌ضلعی (با جوش ساق پایین)
 *   ۳. SIMPLE_TEE        : سپری جان (½IPE یا ورقی Built-Up) + جوش برش خالص B با برگشت فوقانی
 *   ۴. SIMPLE_SKEW_TEE   : سپری مورب ورقی با زاویه واقعی θ + برش دقیق بال (Cope) بدون تداخل + جوش دوطرفه جان به بال
 *   ۵. SIMPLE_SEAT       : نبشی نشیمن تقویت‌نشده + نبشی مهار جانبی بالا (Weld Toe Only)
 *   ۶. SIMPLE_STIFF_SEAT : نشیمن تقویت‌شده با ۱ یا ۲ سخت‌کننده ذوزنقه‌ای + سخت‌کننده‌های اتکایی جان تیر
 */

window.Simple3D = (() => {
  const IPE_MM = {
    IPE140: [140, 73, 6.9, 4.7],   IPE160: [160, 82, 7.4, 5.0],   IPE180: [180, 91, 8.0, 5.3],
    IPE200: [200, 100, 8.5, 5.6],  IPE220: [220, 110, 9.2, 5.9],  IPE240: [240, 120, 9.8, 6.2],
    IPE270: [270, 135, 10.2, 6.6], IPE300: [300, 150, 10.7, 7.1], IPE330: [330, 160, 11.5, 7.5],
    IPE360: [360, 170, 12.7, 8.0], IPE400: [400, 180, 13.5, 8.6], IPE450: [450, 190, 14.6, 9.4],
    IPE500: [500, 200, 16.0, 10.2],IPE550: [550, 210, 17.2, 11.1],IPE600: [600, 220, 19.0, 12.0],
  };

  let _mats = null;
  function _M() {
    if (_mats || typeof window.THREE === 'undefined') return _mats;
    _mats = {
      supportSteel: new THREE.MeshStandardMaterial({ color: 0x475569, metalness: 0.62, roughness: 0.36 }),
      wallConcrete: new THREE.MeshStandardMaterial({ color: 0x64748b, metalness: 0.08, roughness: 0.86, transparent: true, opacity: 0.68 }),
      embedSteel:   new THREE.MeshStandardMaterial({ color: 0x94a3b8, metalness: 0.72, roughness: 0.30 }),
      beamSteel:    new THREE.MeshStandardMaterial({ color: 0x0284c7, metalness: 0.56, roughness: 0.34 }),
      angleOrange:  new THREE.MeshStandardMaterial({ color: 0xf97316, metalness: 0.48, roughness: 0.40 }),
      stiffAmber:   new THREE.MeshStandardMaterial({ color: 0xea580c, metalness: 0.50, roughness: 0.38 }),
      webStiffGold: new THREE.MeshStandardMaterial({ color: 0xeab308, metalness: 0.55, roughness: 0.34 }),
      topClipGreen: new THREE.MeshStandardMaterial({ color: 0x10b981, metalness: 0.48, roughness: 0.42 }),
      weldRed:      new THREE.MeshStandardMaterial({ color: 0xef4444, emissive: 0x991b1b, emissiveIntensity: 0.62, roughness: 0.36 }),
      weldCyan:     new THREE.MeshStandardMaterial({ color: 0xfb7185, emissive: 0x9f1239, emissiveIntensity: 0.52, roughness: 0.38 }),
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
    const r = Math.max(0.0042, Math.min(0.011, (awMm || 6) / 1000 * 0.82));
    const geo = new THREE.CylinderGeometry(r, r, len, 6);
    const mesh = new THREE.Mesh(geo, mat);
    mesh.position.copy(v1).addScaledVector(dir, 0.5);
    mesh.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), dir.normalize());
    if (tagTitle) _tag(mesh, tagTitle, tagDesc, '#ef4444');
    parent.add(mesh);
    return mesh;
  }

  function _parseBeamDimsM(grp) {
    const dr = grp.design_result || {};
    const bd = dr.beam_dims || {};
    if (bd.d_mm > 50 && bd.bf_mm > 30) {
      return {
        d: bd.d_mm / 1000,
        bf: bd.bf_mm / 1000,
        tf: Math.max(0.006, (bd.tf_mm || 10) / 1000),
        tw: Math.max(0.005, (bd.tw_mm || 6) / 1000),
      };
    }
    const nm = String(grp.beam_section || 'IPE240').toUpperCase().replace(/\s+/g, '');
    if (IPE_MM[nm]) {
      const p = IPE_MM[nm];
      return { d: p[0] / 1000, bf: p[1] / 1000, tf: p[2] / 1000, tw: p[3] / 1000 };
    }
    const m = nm.match(/(\d{2,3})/);
    const num = m ? parseInt(m[1], 10) : 240;
    const dMm = num < 120 ? num * 10 : num;
    const d = Math.max(0.16, Math.min(0.95, dMm / 1000));
    return { d, bf: Math.min(0.32, Math.max(0.10, d * 0.44)), tf: Math.max(0.008, d * 0.042), tw: Math.max(0.006, d * 0.025) };
  }

  // ساخت تیر I در امتداد +X از x0 تا x0+len (با برش دقیق بال فوقانی و در صورت لزوم بال تحتانی — بدون هیچ تداخلی با تیر اصلی!)
  function _buildIncomingBeam(parent, x0, len, b, isCoped, copeD, copeL, mat, labelName, grp, bottomCopeD = 0) {
    const gBeam = new THREE.Group();
    const yTop = b.d / 2;
    const yBot = -b.d / 2;
    const hw = Math.max(0.04, b.d - 2 * b.tf);

    // بدون محدودیت مصنوعی 0.45*len؛ تیر همیشه حداقل 0.32m ادامه پس از برش بال دارد
    const cL = (isCoped && copeL > 0.005) ? Math.min(len - 0.18, copeL) : 0;
    const bCope = (bottomCopeD > 0.005 && cL > 0.005) ? Math.min(b.d * 0.34, bottomCopeD) : 0;

    // بال تحتانی
    if (bCope > 0.005) {
      const botLen = Math.max(0.12, len - cL);
      _box(gBeam, botLen, b.tf, b.bf, mat, [x0 + cL + botLen / 2, yBot + b.tf / 2, 0]);
    } else {
      _box(gBeam, len, b.tf, b.bf, mat, [x0 + len / 2, yBot + b.tf / 2, 0]);
    }

    // بال فوقانی و جان (با قوس استاندارد گوشه داخلی برش بال R=15mm مطابق بند M2.2 آیین‌نامه AISC 360 و فصل ۱۰-۴ مبحث دهم!)
    if (isCoped && cL > 0.005 && copeD > b.tf) {
      const cD = Math.min(b.d * 0.44, copeD);
      const topLen = Math.max(0.12, len - cL);
      _box(gBeam, topLen, b.tf, b.bf, mat, [x0 + cL + topLen / 2, yTop - b.tf / 2, 0]);

      const xL = x0, xN = x0 + cL, xR = x0 + len;
      const yWTop = yTop - b.tf, yWBot = yBot + b.tf;
      const yTopCope = Math.min(yWTop - 0.008, yTop - cD);
      const hasBotCope = bCope > b.tf + 0.006;
      const yBotCope = hasBotCope ? Math.min(yTopCope - 0.04, yBot + bCope) : yWBot;

      const rTop = Math.max(0.004, Math.min(0.015, cL * 0.28, (yWTop - yTopCope) * 0.65));
      const rBot = hasBotCope ? Math.max(0.004, Math.min(0.015, cL * 0.28, (yBotCope - yWBot) * 0.65)) : 0;

      const sh = new THREE.Shape();
      if (hasBotCope) {
        sh.moveTo(xL, yBotCope);
        sh.lineTo(xN - rBot, yBotCope);
        sh.absarc(xN - rBot, yBotCope - rBot, rBot, Math.PI / 2, 0, true);
        sh.lineTo(xN, yWBot);
      } else {
        sh.moveTo(xL, yWBot);
      }
      sh.lineTo(xR, yWBot);
      sh.lineTo(xR, yWTop);
      sh.lineTo(xN, yWTop);
      sh.lineTo(xN, yTopCope + rTop);
      sh.absarc(xN - rTop, yTopCope + rTop, rTop, 0, -Math.PI / 2, true);
      sh.lineTo(xL, yTopCope);
      sh.closePath();

      const webGeo = new THREE.ExtrudeGeometry(sh, { depth: b.tw, bevelEnabled: false, curveSegments: 10 });
      webGeo.translate(0, 0, -b.tw / 2);
      const webMesh = new THREE.Mesh(webGeo, mat);
      webMesh.add(new THREE.LineSegments(
        new THREE.EdgesGeometry(webGeo, 18),
        new THREE.LineBasicMaterial({ color: 0x0f172a, transparent: true, opacity: 0.42 })
      ));
      gBeam.add(webMesh);
    } else {
      _box(gBeam, len, b.tf, b.bf, mat, [x0 + len / 2, yTop - b.tf / 2, 0]);
      _box(gBeam, len, hw, b.tw, mat, [x0 + len / 2, 0, 0]);
    }

    const copeDesc = isCoped
      ? ` | برش بال فوقانی: طول ${Math.round(cL * 1000)}mm × عمق ${Math.round(copeD * 1000)}mm (شعاع قوس گوشه R=15mm — AISC M2.2)${bCope > 0 ? ' + برش بال تحتانی' : ''}`
      : '';
    _tag(
      gBeam,
      `تیر ${labelName}${isCoped ? (bCope > 0 ? ' (Double-Coped)' : ' (Coped)') : ''}`,
      `مقطع ${labelName} (d=${Math.round(b.d * 1000)}, bf=${Math.round(b.bf * 1000)}, tf=${(b.tf * 1000).toFixed(1)}, tw=${(b.tw * 1000).toFixed(1)} mm) | Ru=${grp.max_ru_kN} kN${copeDesc}`,
      '#38bdf8'
    );
    parent.add(gBeam);
    return gBeam;
  }

  // ساخت تکیه‌گاه ۱۰۰٪ واقعی با ابعاد دقیق support_dims (ستون باکس، ستون H بال/جان، دیوار برشی و تیر اصلی) در x <= 0
  function _buildSupport(parent, grp, b, M, extraPrimaryLen = 0) {
    const kind = grp.support_kind || 'COL_FLANGE';
    const supName = (grp.design_result && grp.design_result.support_section) || kind;
    const supDims = (grp.design_result && grp.design_result.support_dims) || {};
    const gSup = new THREE.Group();
    const hCol = Math.max(0.95, b.d * 2.35);

    let pD = b.d * 1.2, pBf = 0.25, pTf = 0.016, pTw = 0.010, pFlangeProj = 0.0;
    let cDepth = 0.40, cWidth = 0.40;
    let supDetailTxt = '';

    if (kind === 'BEAM_WEB') {
      const realD = supDims.d_mm > 100 ? supDims.d_mm / 1000 : 0;
      const realClearH = supDims.support_clear_h_mm > 80 ? supDims.support_clear_h_mm / 1000 : 0;
      pTf = supDims.tf_mm > 5 ? supDims.tf_mm / 1000 : Math.max(0.012, (realD || realClearH || b.d) * 0.035);
      pD = realD > 0 ? realD : (realClearH > 0 ? (realClearH + 2 * pTf) : Math.max(b.d * 1.18, b.d + 0.06));
      pBf = supDims.bf_mm > 60 ? supDims.bf_mm / 1000 : Math.max(0.16, Math.min(0.45, pD * 0.42));
      pTw = supDims.support_t_mm > 4 ? supDims.support_t_mm / 1000 : Math.max(0.008, pD * 0.025);
      pFlangeProj = Math.max(0.03, (pBf - pTw) / 2);

      const pLen = Math.max(1.15, b.bf * 5.0, extraPrimaryLen);
      const yTop = b.d / 2;
      const yMid = yTop - pD / 2;
      const xCent = -pTw / 2; // وجه +X جان تیر اصلی دقیقاً روی x = 0!

      _box(gSup, pBf, pTf, pLen, M.supportSteel, [xCent, yTop - pTf / 2, 0]);
      _box(gSup, pBf, pTf, pLen, M.supportSteel, [xCent, yTop - pD + pTf / 2, 0]);
      _box(gSup, pTw, pD - 2 * pTf, pLen, M.supportSteel, [xCent, yMid, 0]);
      supDetailTxt = `تیر اصلی ${supName} (d=${Math.round(pD * 1000)}, bf=${Math.round(pBf * 1000)}, tf=${Math.round(pTf * 1000)}, tw=${(pTw * 1000).toFixed(1)} mm)`;
      _tag(gSup, `تکیه‌گاه — تیر اصلی (${supName})`, supDetailTxt, '#94a3b8');
    } else if (supName === 'WALL_EMBED') {
      // دیوار برشی بتنی + صفحه مدفون فولادی (وجه +X صفحه دقیقاً روی x = 0!)
      const wThick = 0.30;
      const wSpan = Math.max(0.90, b.bf * 3.8);
      const plH = Math.max(0.32, b.d * 0.95);
      const plW = Math.max(0.28, b.bf * 1.65);
      const plT = Math.max(0.015, (supDims.support_t_mm || 15) / 1000);
      _box(gSup, wThick, hCol, wSpan, M.wallConcrete, [-plT - wThick / 2, -0.02, 0], 0.25);
      _box(gSup, plT, plH, plW, M.embedSteel, [-plT / 2, 0, 0], 0.55);
      cDepth = wThick + plT; cWidth = plW;
      supDetailTxt = `دیوار برشی بتنی + پلیت مدفون PL${Math.round(plH * 1000)}×${Math.round(plW * 1000)}×${Math.round(plT * 1000)}mm`;
      _tag(gSup, 'دیوار برشی بتنی + پلیت مدفون', supDetailTxt, '#94a3b8');
    } else if (kind === 'COL_BOX') {
      // ستون جعبه‌ای با ابعاد واقعی d_mm × bf_mm × t_mm از مدل ETABS!
      cDepth = supDims.d_mm > 120 ? supDims.d_mm / 1000 : Math.max(0.35, b.bf * 1.55);
      cWidth = supDims.bf_mm > 120 ? supDims.bf_mm / 1000 : cDepth;
      const cT = supDims.support_t_mm > 6 ? Math.min(cWidth * 0.28, supDims.support_t_mm / 1000) : Math.max(0.018, cWidth * 0.075);
      _box(gSup, cT, hCol, cWidth, M.supportSteel, [-cT / 2, -0.04, 0]);
      _box(gSup, cT, hCol, cWidth, M.supportSteel, [-cDepth + cT / 2, -0.04, 0]);
      _box(gSup, Math.max(0.01, cDepth - 2 * cT), hCol, cT, M.supportSteel, [-cDepth / 2, -0.04, cWidth / 2 - cT / 2]);
      _box(gSup, Math.max(0.01, cDepth - 2 * cT), hCol, cT, M.supportSteel, [-cDepth / 2, -0.04, -cWidth / 2 + cT / 2]);
      supDetailTxt = `ستون باکس ${supName} (${Math.round(cDepth * 1000)}×${Math.round(cWidth * 1000)}×${Math.round(cT * 1000)} mm)`;
      _tag(gSup, `ستون جعبه‌ای (${supName})`, supDetailTxt, '#94a3b8');
    } else if (kind === 'COL_WEB') {
      // جان ستون H با ابعاد واقعی d_mm × bf_mm × tf_mm × tw_mm
      const cD = supDims.d_mm > 120 ? supDims.d_mm / 1000 : Math.max(0.32, b.bf * 1.65);
      const cBf = supDims.bf_mm > 120 ? supDims.bf_mm / 1000 : Math.max(0.30, b.bf * 1.45);
      const cTf = supDims.tf_mm > 6 ? supDims.tf_mm / 1000 : 0.020;
      const cTw = supDims.support_t_mm > 5 ? supDims.support_t_mm / 1000 : 0.012;
      cDepth = cBf; cWidth = cD;
      _box(gSup, cTw, hCol, Math.max(0.04, cD - 2 * cTf), M.supportSteel, [-cTw / 2, -0.04, 0]);
      _box(gSup, cBf, hCol, cTf, M.supportSteel, [-cTw / 2, -0.04, cD / 2 - cTf / 2]);
      _box(gSup, cBf, hCol, cTf, M.supportSteel, [-cTw / 2, -0.04, -cD / 2 + cTf / 2]);
      supDetailTxt = `جان ستون H ${supName} (d=${Math.round(cD * 1000)}, bf=${Math.round(cBf * 1000)}, tw=${(cTw * 1000).toFixed(1)} mm)`;
      _tag(gSup, `جان ستون H (${supName})`, supDetailTxt, '#94a3b8');
    } else {
      // بال ستون H با ابعاد واقعی d_mm × bf_mm × tf_mm
      const cD = supDims.d_mm > 120 ? supDims.d_mm / 1000 : Math.max(0.32, b.bf * 1.50);
      const cBf = supDims.bf_mm > 120 ? supDims.bf_mm / 1000 : Math.max(0.28, b.bf * 1.40);
      const cTf = supDims.tf_mm > 6 ? supDims.tf_mm / 1000 : 0.022;
      const cTw = supDims.support_t_mm > 5 ? supDims.support_t_mm / 1000 : 0.014;
      cDepth = cD; cWidth = cBf;
      _box(gSup, cTf, hCol, cBf, M.supportSteel, [-cTf / 2, -0.04, 0]);
      _box(gSup, cTf, hCol, cBf, M.supportSteel, [-cD + cTf / 2, -0.04, 0]);
      _box(gSup, Math.max(0.04, cD - 2 * cTf), hCol, cTw, M.supportSteel, [-cD / 2, -0.04, 0]);
      supDetailTxt = `بال ستون H ${supName} (d=${Math.round(cD * 1000)}, bf=${Math.round(cBf * 1000)}, tf=${Math.round(cTf * 1000)} mm)`;
      _tag(gSup, `بال ستون H (${supName})`, supDetailTxt, '#94a3b8');
    }

    parent.add(gSup);
    const supRoleFa = kind === 'BEAM_WEB'
      ? 'تکیه‌گاه (تیر اصلی)'
      : (supName === 'WALL_EMBED' ? 'دیوار برشی + پلیت' : (kind === 'COL_BOX' ? 'ستون باکس' : 'ستون H'));
    const dimHint = kind === 'BEAM_WEB'
      ? ` (${Math.round(pD * 1000)}×${Math.round(pBf * 1000)})`
      : (supName !== 'WALL_EMBED' && supDims.d_mm > 100 ? ` (${Math.round(supDims.d_mm)}×${Math.round(supDims.bf_mm || supDims.d_mm)})` : '');
    const botCopeNeed = (kind === 'BEAM_WEB' && b.d >= pD - 0.025) ? Math.max(0.035, (b.d - pD) + pTf + 0.018) : 0;

    // مکان لیبل تکیه‌گاه دقیقاً داخل کادر دید کاربر
    const supportLabelObj = {
      pos: kind === 'BEAM_WEB'
        ? [-0.03, b.d / 2 + 0.045, -0.34]
        : [-Math.min(0.45, cDepth * 0.45), Math.min(hCol * 0.32, b.d * 0.72 + 0.06), 0],
      text: `${supRoleFa}: ${supName}${dimHint}`,
      detail: supDetailTxt,
      color: '#cbd5e1',
    };
    return { group: gSup, supportLabelObj, botCopeNeed, pD, pBf, pTf, pTw, pFlangeProj };
  }

  // ساخت نبشی عمودی L-شکل در سمت sgn (+1 یا -1 محور Z) متصل به جان تیر و تکیه‌گاه در x = 0
  function _addWebAngle3D(parent, sgn, b, legM, tM, LM, gapM, awA, awB, retC, weldBottom, M, title, desc) {
    const gAng = new THREE.Group();
    const zWebFace = sgn * (b.tw / 2);
    _box(gAng, legM, LM, tM, M.angleOrange, [legM / 2, 0, zWebFace + sgn * (tM / 2)]);
    _box(gAng, tM, LM, legM - tM, M.angleOrange, [tM / 2, 0, zWebFace + sgn * (tM + (legM - tM) / 2)]);
    _tag(gAng, title, desc, '#f97316');
    parent.add(gAng);

    // جوش A (Cشکل روی جان تیر: ضلع افقی بالا + ضلع قائم انتهای نبشی + ضلع افقی پایین)
    const zW = zWebFace + sgn * tM;
    const wATitle = `جوش A (aw=${awA}mm — روی جان تیر)`;
    const wADesc = `خط جوش Cشکل تحت اثر هم‌زمان برش و پیچش در طول هم‌پوشانی ${Math.round((legM - gapM) * 1000)}mm.`;
    _weldBead(parent, [gapM,  LM / 2, zW], [legM,  LM / 2, zW], awA, M.weldRed, wATitle, wADesc);
    _weldBead(parent, [legM,  LM / 2, zW], [legM, -LM / 2, zW], awA, M.weldRed, wATitle, wADesc);
    _weldBead(parent, [gapM, -LM / 2, zW], [legM, -LM / 2, zW], awA, M.weldRed, wATitle, wADesc);

    // جوش B (روی تکیه‌گاه در x=0: خط قائم لبه بیرونی + برگشت افقی فوقانی retC [+ ساق پایین در نبشی تک])
    const zOuter = zWebFace + sgn * legM;
    const zRetEnd = zOuter - sgn * Math.min(legM * 0.65, retC);
    const wBTitle = `جوش B (aw=${awB}mm — متصل به تکیه‌گاه)`;
    const wBDesc = weldBottom
      ? `جوش نامتقارن سه‌ضلعی (قائم L=${Math.round(LM * 1000)}mm + برگشت فوقانی ${Math.round(retC * 1000)}mm + ساق تحتانی کامل).`
      : `جوش قائم به طول L=${Math.round(LM * 1000)}mm + برگشت افقی فوقانی c=${Math.round(retC * 1000)}mm (بدون جوش لبه پایین برای انعطاف‌پذیری مفصل).`;
    _weldBead(parent, [0.003, -LM / 2, zOuter], [0.003, LM / 2, zOuter], awB, M.weldRed, wBTitle, wBDesc);
    _weldBead(parent, [0.003,  LM / 2, zOuter], [0.003, LM / 2, zRetEnd], awB, M.weldRed, wBTitle, wBDesc);
    if (weldBottom) {
      _weldBead(parent, [0.003, -LM / 2, zOuter], [0.003, -LM / 2, zWebFace], awB, M.weldRed, wBTitle, wBDesc);
    }
  }

  // ساخت ورق سخت‌کننده ذوزنقه‌ای واقعی با ExtrudeGeometry
  function _addTrapezoidStiffener(parent, xFace, yTop, zCenter, bsM, hsM, tsM, mat, title, desc) {
    const sh = new THREE.Shape();
    sh.moveTo(0, 0);
    sh.lineTo(bsM, 0);
    sh.lineTo(bsM, -hsM * 0.40);
    sh.lineTo(bsM * 0.40, -hsM);
    sh.lineTo(0, -hsM);
    sh.closePath();

    const geo = new THREE.ExtrudeGeometry(sh, { depth: tsM, bevelEnabled: false });
    geo.translate(0, 0, -tsM / 2);
    const mesh = new THREE.Mesh(geo, mat);
    mesh.position.set(xFace, yTop, zCenter);
    mesh.add(new THREE.LineSegments(
      new THREE.EdgesGeometry(geo),
      new THREE.LineBasicMaterial({ color: 0x0f172a, transparent: true, opacity: 0.45 })
    ));
    _tag(mesh, title, desc, '#ea580c');
    parent.add(mesh);
    return mesh;
  }

  function _finalize(root, labels, radiusMult = 1.32) {
    const box = new THREE.Box3().setFromObject(root);
    const c = box.getCenter(new THREE.Vector3());
    root.position.sub(c);
    for (const lb of labels) {
      lb.pos = [lb.pos[0] - c.x, lb.pos[1] - c.y, lb.pos[2] - c.z];
    }
    const sz = box.getSize(new THREE.Vector3());
    return { root, labels, radius: Math.max(0.85, Math.max(sz.x, sz.y, sz.z) * radiusMult) };
  }

  // محاسبه مرکز قائم ایمن اتصال جان (2L/1L/TEE) بین برش بال بالا و بال پایین تیر
  function _calcConnVerticalCenter(b, LM, isCoped, reqCopeD, botCopeM) {
    const yLimTop = (b.d / 2) - (isCoped ? (reqCopeD + 0.012) : (b.tf + 0.014));
    const yLimBot = (-b.d / 2) + (botCopeM > 0.005 ? (botCopeM + 0.012) : (b.tf + 0.014));
    const availH = Math.max(0.05, yLimTop - yLimBot);
    const clampedL = Math.min(LM, availH);
    const yCenter = 0.5 * (yLimTop + yLimBot);
    return { yCenter, clampedL };
  }

  // ============================================================================
  // سازنده اصلی ۳بعدی (سوئیچ خودکار بین هر ۶ تیپ اتصال مفصلی جوشی)
  // ============================================================================
  function _buildSimpleConnection3D(grp) {
    const M = _M();
    const root = new THREE.Group();
    const labels = [];
    const dr = grp.design_result || {};
    const g = dr.geometry || {};
    const ct = grp.conn_type;
    const b = _parseBeamDimsM(grp);
    const gapM = (g.gap_mm || 15) / 1000;
    const isCoped = !!grp.is_coped_top;
    const copeD0 = (g.cope_depth_mm || 35) / 1000;
    const copeL0 = (g.cope_length_mm || 75) / 1000;

    // ۱) تکیه‌گاه در x <= 0 با ابعاد واقعی
    const angDegSkew = ct === 'SIMPLE_SKEW_TEE' ? Math.min(72, Math.max(5, g.skew_angle_deg || grp.skew_bucket_deg || 30)) : 0;
    const thRadSkew = (angDegSkew * Math.PI) / 180;
    const extraPLen = ct === 'SIMPLE_SKEW_TEE' ? (0.95 + Math.sin(thRadSkew) * 0.95) : 0;
    const supInfo = _buildSupport(root, grp, b, M, extraPLen);
    if (supInfo && supInfo.supportLabelObj) labels.push(supInfo.supportLabelObj);
    const botCopeM = (supInfo && supInfo.botCopeNeed) ? supInfo.botCopeNeed : 0;
    const pProj = (grp.support_kind === 'BEAM_WEB') ? (supInfo.pFlangeProj || 0.12) : 0;
    const reqCopeD = isCoped ? Math.max(copeD0, (supInfo.pTf || 0.016) + 0.018, b.tf + 0.018) : 0;

    // ۲) حالت ویژه سپری مورب (SIMPLE_SKEW_TEE) با برش دقیق بال بدون هیچ تداخلی با تیر اصلی!
    if (ct === 'SIMPLE_SKEW_TEE') {
      const bfT = (g.bf_mm || 100) / 1000;
      const tfT = (g.tf_mm || 10) / 1000;
      const tsT = (g.ts_mm || 10) / 1000;
      const bHor = (g.b_hor_mm || 80) / 1000;
      const awA = g.awA_mm || 6, awB = g.awB_mm || 6, awSF = g.aw_stem_flange_mm || 6;
      const retC = (g.return_c_mm || 2 * awB) / 1000;

      const cosT = Math.max(0.28, Math.cos(thRadSkew));
      const sinT = Math.sin(thRadSkew);
      // حداقل xBeam0 در مختصات محلی تیر مایل به‌طوری که گوشه بال تحتانی هم وارد جان تیر اصلی نشود!
      const xBeam0 = Math.max(gapM, (0.018 - tfT + 0.5 * b.bf * sinT) / cosT);
      const stemLenVis = Math.max((g.stem_len_mm || 110) / 1000, xBeam0 + bHor);
      // حداقل طول برش بال فوقانی برای عبور کامل گوشه نزدیک بال فرعی از لبه بیرونی بال تیر اصلی + 22mm بادخور!
      const xFlangeClear = (pProj + 0.022 - tfT + 0.5 * b.bf * sinT) / cosT;
      const reqCopeL = isCoped ? Math.max(copeL0, xFlangeClear - xBeam0) : 0;
      const beamLen = Math.max(0.62, b.d * 2.1, reqCopeL + 0.38);

      const vc = _calcConnVerticalCenter(b, (g.L_mm || 140) / 1000, isCoped, reqCopeD, botCopeM);
      const LM = vc.clampedL;
      const yC = vc.yCenter;

      // بال سپری عمودی چسبیده به جان تکیه‌گاه در x = [0 .. tfT]
      const flMesh = _box(root, tfT, LM, bfT, M.angleOrange, [tfT / 2, yC, 0]);
      _tag(flMesh, `بال سپری مورب (PL${g.L_mm}×${g.bf_mm}×${g.tf_mm})`, `متصل به جان تکیه‌گاه با جوش B (برش خالص، aw=${awB}mm + برگشت فوقانی ${Math.round(retC * 1000)}mm).`, '#f97316');
      for (const sgn of [-1, 1]) {
        const zEdge = sgn * (bfT / 2);
        _weldBead(root, [0.003, yC - LM / 2, zEdge], [0.003, yC + LM / 2, zEdge], awB, M.weldRed, `جوش B (aw=${awB}mm)`, 'جوش برش خالص با برگشت فوقانی 2awB (بدون جوش پایین)');
        _weldBead(root, [0.003, yC + LM / 2, zEdge], [0.003, yC + LM / 2, zEdge - sgn * retC], awB, M.weldRed);
      }

      // گروه چرخیده به زاویه واقعی θ حول محور Y
      const gSkew = new THREE.Group();
      gSkew.position.set(tfT, 0, 0);
      gSkew.rotation.y = thRadSkew;

      const stemMesh = _box(gSkew, stemLenVis, LM, tsT, M.stiffAmber, [stemLenVis / 2, yC, (b.tw + tsT) / 2]);
      _tag(stemMesh, `تیغه مایل سپری (${angDegSkew.toFixed(1)}° — t=${g.ts_mm}mm)`, `جوش تمام‌قدرت دوطرفه به بال سپری (2×aw=${awSF}mm) و جوش Cشکل A (aw=${awA}mm) به جان تیر فرعی.`, '#ea580c');

      _weldBead(gSkew, [0.003, yC - LM / 2, b.tw / 2], [0.003, yC + LM / 2, b.tw / 2], awSF, M.weldCyan, `جوش جان به بال سپری (2×aw=${awSF}mm)`, 'جوش گوشه دوطرفه تمام‌قدرت');
      _weldBead(gSkew, [0.003, yC - LM / 2, b.tw / 2 + tsT], [0.003, yC + LM / 2, b.tw / 2 + tsT], awSF, M.weldCyan);

      _buildIncomingBeam(gSkew, xBeam0, beamLen, b, isCoped, reqCopeD, reqCopeL, M.beamSteel, grp.beam_section, grp, botCopeM);

      const zWA = b.tw / 2 + tsT;
      _weldBead(gSkew, [xBeam0, yC + LM / 2, zWA], [stemLenVis, yC + LM / 2, zWA], awA, M.weldRed, `جوش A (aw=${awA}mm)`, 'تحت اثر هم‌زمان برش و پیچش روی جان تیر مایل');
      _weldBead(gSkew, [stemLenVis, yC + LM / 2, zWA], [stemLenVis, yC - LM / 2, zWA], awA, M.weldRed);
      _weldBead(gSkew, [xBeam0, yC - LM / 2, zWA], [stemLenVis, yC - LM / 2, zWA], awA, M.weldRed);

      root.add(gSkew);
      const midDist = xBeam0 + reqCopeL + 0.22;
      labels.push(
        { pos: [0.02, yC + LM * 0.58, bfT * 0.55], text: `سپری مورب (${angDegSkew.toFixed(1)}°)`, detail: grp.primary_spec, color: '#fb923c' },
        { pos: [tfT + cosT * midDist, b.d * 0.54, -sinT * midDist], text: `تیر مایل: ${grp.beam_section}`, detail: `Ru=${grp.max_ru_kN} kN | Cope L=${Math.round(reqCopeL * 1000)}mm`, color: '#38bdf8' },
        { pos: [0.05, yC - LM * 0.58, 0.06], text: `A:${awA} | B:${awB} | S-F:2×${awSF}mm`, detail: grp.weld_spec, color: '#ef4444' }
      );
      return _finalize(root, labels, 1.38);
    }

    // ۳) تیر افقی عمود بر تکیه‌گاه (برای ۵ تیپ عمود: 2L, 1L, TEE, SEAT, STIFF_SEAT)
    // محاسبه دقیق برش بال فوقانی برای عبور کامل از لبه بال تیر اصلی + 22mm بادخور!
    const reqCopeL = isCoped ? Math.max(copeL0, pProj + 0.022 - gapM) : 0;
    const beamLen = Math.max(0.62, b.d * 2.1, reqCopeL + 0.38);
    _buildIncomingBeam(root, gapM, beamLen, b, isCoped, reqCopeD, reqCopeL, M.beamSteel, grp.beam_section, grp, botCopeM);

    if (ct === 'SIMPLE_2L' || ct === 'SIMPLE_1L') {
      const legM = (g.leg_mm || 80) / 1000;
      const tM = (g.t_mm || 8) / 1000;
      const vc = _calcConnVerticalCenter(b, (g.L_mm || 160) / 1000, isCoped, reqCopeD, botCopeM);
      const LM = vc.clampedL;
      const yC = vc.yCenter;
      const awA = g.awA_mm || 5, awB = g.awB_mm || 6;
      const retC = (g.return_c_mm || g.return_b_mm || 2 * awB) / 1000;
      const isDouble = ct === 'SIMPLE_2L';

      const gWrap = new THREE.Group();
      gWrap.position.y = yC;
      if (isDouble) {
        _addWebAngle3D(gWrap,  1, b, legM, tM, LM, gapM, awA, awB, retC, false, M, `نبشی جان جلو (${g.angle_profile})`, `${grp.primary_spec} | بادخور ${g.gap_mm}mm`);
        _addWebAngle3D(gWrap, -1, b, legM, tM, LM, gapM, awA, awB, retC, false, M, `نبشی جان پشت (${g.angle_profile})`, `${grp.primary_spec} | بادخور ${g.gap_mm}mm`);
      } else {
        _addWebAngle3D(gWrap,  1, b, legM, tM, LM, gapM, awA, awB, retC, true, M, `نبشی تک جان (${g.angle_profile})`, `${grp.primary_spec} | جوش B سه‌ضلعی نامتقارن با برگشت فوقانی ${Math.round(retC * 1000)}mm و جوش ساق پایین`);
      }
      root.add(gWrap);

      labels.push(
        { pos: [legM * 0.7, yC + LM * 0.56, b.tw / 2 + legM * 0.6], text: grp.primary_spec, detail: grp.conn_title_fa, color: '#fb923c' },
        { pos: [gapM + reqCopeL + (beamLen - reqCopeL) * 0.52, b.d * 0.56, 0], text: `${grp.support_kind === 'BEAM_WEB' ? 'تیر فرعی: ' : 'تیر: '}${grp.beam_section}${isCoped ? (botCopeM > 0 ? ' (Double-Cope)' : ' (Coped)') : ''}`, detail: `Ru=${grp.max_ru_kN} kN | DCR=${grp.max_dcr}`, color: '#38bdf8' },
        { pos: [0.01, yC - LM * 0.55, b.tw / 2 + legM], text: `A:${awA}mm | B:${awB}mm (+${Math.round(retC * 1000)})`, detail: grp.weld_spec, color: '#ef4444' }
      );
      return _finalize(root, labels, 1.35);
    }

    if (ct === 'SIMPLE_TEE') {
      const bfT = (g.bf_mm || 91) / 1000;
      const tfT = (g.tf_mm || 8) / 1000;
      const tsT = (g.ts_mm || 5.3) / 1000;
      const stemLen = (g.stem_len_mm || 90) / 1000;
      const vc = _calcConnVerticalCenter(b, (g.L_mm || 140) / 1000, isCoped, reqCopeD, botCopeM);
      const LM = vc.clampedL;
      const yC = vc.yCenter;
      const awA = g.awA_mm || 5, awB = g.awB_mm || 6, awSF = g.aw_stem_flange_mm || 0;
      const retC = (g.return_c_mm || 2 * awB) / 1000;
      const zStemC = b.tw / 2 + tsT / 2;

      const gTee = new THREE.Group();
      gTee.position.y = yC;
      // بال سپری متقارن نسبت به تیغه جان سپری (مطابق دیتیل استاندارد مقطع 1-1)
      _box(gTee, tfT, LM, bfT, M.angleOrange, [tfT / 2, 0, zStemC]);
      _box(gTee, Math.max(0.02, stemLen - tfT), LM, tsT, M.stiffAmber, [tfT + (stemLen - tfT) / 2, 0, zStemC]);
      _tag(gTee, `سپری جان (${g.tee_profile})`, `${grp.primary_spec} | جوش B برش خالص با برگشت فوقانی 2awB (بدون جوش پایین)`, '#f97316');

      if (awSF > 0) {
        _weldBead(gTee, [tfT + 0.002, -LM / 2, b.tw / 2], [tfT + 0.002, LM / 2, b.tw / 2], awSF, M.weldCyan, `جوش جان به بال سپری (2×aw=${awSF}mm)`, 'جوش گوشه دوطرفه تمام‌قدرت');
        _weldBead(gTee, [tfT + 0.002, -LM / 2, b.tw / 2 + tsT], [tfT + 0.002, LM / 2, b.tw / 2 + tsT], awSF, M.weldCyan);
      }

      // جوش A (Cشکل روی جان تیر)
      const zW = b.tw / 2 + tsT;
      _weldBead(gTee, [gapM,  LM / 2, zW], [stemLen,  LM / 2, zW], awA, M.weldRed, `جوش A (aw=${awA}mm)`, 'تحت اثر برش و پیچش روی جان تیر');
      _weldBead(gTee, [stemLen,  LM / 2, zW], [stemLen, -LM / 2, zW], awA, M.weldRed);
      _weldBead(gTee, [gapM, -LM / 2, zW], [stemLen, -LM / 2, zW], awA, M.weldRed);

      // جوش B دو لبه بیرونی بال سپری + برگشت فوقانی 2awB به سمت داخل (بدون جوش پایین!)
      for (const sgn of [-1, 1]) {
        const zE = zStemC + sgn * (bfT / 2);
        _weldBead(gTee, [0.003, -LM / 2, zE], [0.003, LM / 2, zE], awB, M.weldRed, `جوش B (aw=${awB}mm)`, `برش خالص + برگشت فوقانی ${Math.round(retC * 1000)}mm`);
        _weldBead(gTee, [0.003,  LM / 2, zE], [0.003, LM / 2, zE - sgn * retC], awB, M.weldRed);
      }
      root.add(gTee);

      labels.push(
        { pos: [stemLen * 0.6, yC + LM * 0.56, zStemC + bfT * 0.52], text: grp.primary_spec, detail: 'سپری جان متصل به تکیه‌گاه', color: '#fb923c' },
        { pos: [gapM + reqCopeL + (beamLen - reqCopeL) * 0.52, b.d * 0.56, 0], text: `${grp.support_kind === 'BEAM_WEB' ? 'تیر فرعی: ' : 'تیر: '}${grp.beam_section}${isCoped ? (botCopeM > 0 ? ' (Double-Cope)' : ' (Coped)') : ''}`, detail: `Ru=${grp.max_ru_kN} kN | Cope L=${Math.round(reqCopeL * 1000)}mm`, color: '#38bdf8' },
        { pos: [0.01, yC - LM * 0.55, zStemC + bfT * 0.52], text: `A:${awA}mm | B:${awB}mm (+${Math.round(retC * 1000)})`, detail: grp.weld_spec, color: '#ef4444' }
      );
      return _finalize(root, labels, 1.35);
    }

    // ۴) نبشی فوقانی مهار جانبی (فقط برای اتصالات نشیمنی روی ستون/دیوار — Weld Toe Only!)
    const topLeg = (g.top_angle === 'L80x8' ? 80 : 60) / 1000;
    const topT = (g.top_angle === 'L80x8' ? 8 : 6) / 1000;
    const topL = (g.top_angle_len_mm || 90) / 1000;
    const gClip = new THREE.Group();
    _box(gClip, topT, topLeg, topL, M.topClipGreen, [topT / 2, b.d / 2 + topLeg / 2, 0]);
    _box(gClip, topLeg, topT, topL, M.topClipGreen, [topLeg / 2, b.d / 2 + topT / 2, 0]);
    _tag(gClip, `نبشی فوقانی مهار جانبی (${g.top_angle || 'L60x6'})`, 'غیرمحاسباتی — جوش فقط در پنجه‌های نبشی (Weld Toe Only) برای حفظ دوران آزاد مفصل.', '#10b981');
    _weldBead(gClip, [topT, b.d / 2 + topLeg, -topL / 2], [topT, b.d / 2 + topLeg, topL / 2], 5, M.weldRed, 'جوش پنجه نبشی فوقانی (Weld Toe Only)', 'فقط روی پنجه بالایی برای انعطاف‌پذیری مفصل');
    _weldBead(gClip, [topLeg, b.d / 2 + topT, -topL / 2], [topLeg, b.d / 2 + topT, topL / 2], 5, M.weldRed);
    root.add(gClip);

    if (ct === 'SIMPLE_SEAT') {
      const legM = (g.leg_mm || 120) / 1000;
      const tM = (g.t_mm || 10) / 1000;
      const Lseat = (g.L_seat_mm || 200) / 1000;
      const awCol = g.aw_col_mm || 8;
      const retC = (g.return_c_mm || 2 * awCol) / 1000;
      const yBot = -b.d / 2;

      const gSeat = new THREE.Group();
      _box(gSeat, legM, tM, Lseat, M.angleOrange, [legM / 2, yBot - tM / 2, 0]);
      _box(gSeat, tM, legM - tM, Lseat, M.angleOrange, [tM / 2, yBot - tM - (legM - tM) / 2, 0]);
      _tag(gSeat, `نبشی نشیمن (${g.seat_angle} — L=${g.L_seat_mm}mm)`, `طول تماس N=${g.N_mm}mm | خروج از مرکزیت ef=${g.ef_mm}mm | جوش aw=${awCol}mm`, '#f97316');
      root.add(gSeat);

      for (const sgn of [-1, 1]) {
        const zE = sgn * (Lseat / 2);
        _weldBead(root, [0.003, yBot - legM, zE], [0.003, yBot, zE], awCol, M.weldRed, `جوش نشیمن به ستون (aw=${awCol}mm)`, `برگشت فوقانی ${Math.round(retC * 1000)}mm (بدون جوش پایین)`);
        _weldBead(root, [0.003, yBot, zE], [0.003, yBot, zE - sgn * retC], awCol, M.weldRed);
        _weldBead(root, [gapM + 0.01, yBot + 0.002, sgn * (b.bf / 2)], [Math.min(legM - 0.005, gapM + 0.06), yBot + 0.002, sgn * (b.bf / 2)], g.aw_fix_mm || 5, M.weldCyan, 'جوش تثبیت بال تحتانی', 'صرفاً جهت تثبیت اجرایی تیر روی نشیمن');
      }

      labels.push(
        { pos: [topLeg * 0.6, b.d / 2 + topLeg + 0.04, 0], text: `نبشی مهار ${g.top_angle} (Weld Toe Only)`, detail: 'جوش فقط در پنجه‌ها', color: '#10b981' },
        { pos: [legM * 0.6, yBot - legM * 0.65, Lseat * 0.55], text: `Seat ${g.seat_angle} (L=${g.L_seat_mm})`, detail: `N=${g.N_mm}mm | aw=${awCol}mm (+${Math.round(retC * 1000)})`, color: '#fb923c' },
        { pos: [gapM + beamLen * 0.58, b.d * 0.45, 0], text: `تیر: ${grp.beam_section} (Ru=${grp.max_ru_kN} kN)`, detail: `DCR=${grp.max_dcr}`, color: '#38bdf8' }
      );
      return _finalize(root, labels, 1.38);
    }

    // ۵) SIMPLE_STIFF_SEAT: نشیمن تقویت‌شده ذوزنقه‌ای (۱ یا ۲ سخت‌کننده + سخت‌کننده‌های اتکایی جان تیر)
    const wSeat = (g.w_seat_mm || 240) / 1000;
    const bsM = (g.bs_mm || 200) / 1000;
    const tpM = (g.tp_mm || 15) / 1000;
    const hsM = (g.hs_mm || 350) / 1000;
    const tsM = (g.ts_mm || 15) / 1000;
    const nStiff = g.n_stiffeners || 1;
    const innerGapM = (g.inner_gap_mm || 120) / 1000;
    const awCol = g.aw_col_mm || 8;
    const yBot = -b.d / 2;

    const seatPl = _box(root, bsM, tpM, wSeat, M.angleOrange, [bsM / 2, yBot - tpM / 2, 0]);
    _tag(seatPl, `ورق نشیمن افقی (PL${g.w_seat_mm}×${g.bs_mm}×${g.tp_mm})`, `خروج از مرکزیت es=0.8·bs=${g.es_mm}mm | جوش تثبیت بال تحتانی aw=${g.aw_fix_mm}mm`, '#f97316');
    _weldBead(root, [0.003, yBot - tpM, -wSeat * 0.45], [0.003, yBot - tpM, wSeat * 0.45], awCol, M.weldRed, `جوش زیر ورق نشیمن (aw=${awCol}mm)`, 'طول برگشت افقی ≥ 0.2·hs مطابق AISC/AWS');

    const zPositions = nStiff === 2 ? [-(innerGapM + tsM) / 2, (innerGapM + tsM) / 2] : [0];
    for (const zPos of zPositions) {
      _addTrapezoidStiffener(
        root, 0, yBot - tpM, zPos, bsM * 0.96, hsM, tsM, M.stiffAmber,
        `سخت‌کننده ذوزنقه‌ای (${nStiff}×PL${g.hs_mm}×${g.bs_mm}×${g.ts_mm})`,
        `کنترل کمانش موضعی bs/ts ≤ 0.56√(E/Fy) و مقاومت اتکایی 1.8·Fy·Apb | جوش دوطرفه aw=${awCol}mm`
      );
      for (const sgn of [-1, 1]) {
        const zSide = zPos + sgn * (tsM / 2);
        _weldBead(root, [0.003, yBot - tpM, zSide], [0.003, yBot - tpM - hsM, zSide], awCol, M.weldRed, `جوش سخت‌کننده به ستون (2×aw=${awCol}mm)`, 'جوش گوشه دوطرفه قائم');
        _weldBead(root, [0.003, yBot - tpM - 0.002, zSide], [bsM * 0.95, yBot - tpM - 0.002, zSide], awCol, M.weldCyan, `جوش سخت‌کننده به نشیمن (2×aw=${awCol}mm)`, 'برابر بعد جوش به ستون مطابق AISC');
      }
    }

    for (const sgn of [-1, 1]) {
      _weldBead(root, [gapM + 0.01, yBot + 0.002, sgn * (b.bf / 2)], [Math.min(bsM - 0.01, gapM + (g.fix_len_mm || 100) / 1000), yBot + 0.002, sgn * (b.bf / 2)], g.aw_fix_mm || 6, M.weldCyan);
    }

    const bsObj = g.beam_bearing_stiffeners;
    if (bsObj && bsObj.needed) {
      const nPairs = bsObj.n_pairs || 1;
      const wSt = Math.min((b.bf - b.tw) * 0.48, (bsObj.width_mm || 100) / 1000);
      const tSt = (bsObj.t_mm || 12) / 1000;
      const hSt = Math.max(0.05, b.d - 2 * b.tf - 0.004);
      const xStList = nPairs >= 2 ? [gapM + 0.065, Math.min(bsM - 0.045, gapM + 0.185)] : [gapM + Math.min(0.095, (bsM - gapM) * 0.50)];
      for (const xSt of xStList) {
        for (const sgn of [-1, 1]) {
          const stM = _box(root, tSt, hSt, wSt, M.webStiffGold, [xSt, 0, sgn * (b.tw / 2 + wSt / 2)]);
          _tag(stM, `سخت‌کننده اتکایی جان تیر (${nPairs} جفت PL${bsObj.height_mm}×${bsObj.width_mm}×${bsObj.t_mm})`, `جلوگیری از تسلیم و چروکیدگی موضعی جان تیر | φRn(اتکا)=${bsObj.phi_Rn_bearing_kN} kN | φRn(ستون فرضی)=${bsObj.phi_Rn_column_kN} kN`, '#eab308');
        }
      }
      labels.push({ pos: [xStList[0], 0.04, b.bf * 0.58], text: `${nPairs}×2 سخت‌کننده اتکایی جان`, detail: `PL${bsObj.width_mm}×${bsObj.t_mm} (aw=${bsObj.aw_mm}mm)`, color: '#eab308' });
    }

    labels.push(
      { pos: [topLeg * 0.6, b.d / 2 + topLeg + 0.04, 0], text: `نبشی مهار ${g.top_angle} (Weld Toe Only)`, detail: 'جوش فقط در پنجه‌ها', color: '#10b981' },
      { pos: [bsM * 0.55, yBot - tpM - hsM * 0.55, wSeat * 0.55], text: `PL${g.w_seat_mm}×${g.bs_mm}×${g.tp_mm} + ${nStiff}×Stiff(${g.hs_mm}×${g.ts_mm})`, detail: `Col/Stiff Weld: aw=${awCol}mm`, color: '#fb923c' },
      { pos: [gapM + beamLen * 0.60, b.d * 0.45, 0], text: `تیر: ${grp.beam_section} (Ru=${grp.max_ru_kN} kN)`, detail: `DCR=${grp.max_dcr}`, color: '#38bdf8' }
    );
    return _finalize(root, labels, 1.38);
  }

  function show(hostId, grp, svgHtml) {
    const fallbackSvg = svgHtml || (window.SimpleUI ? window.SimpleUI.drawSimpleConnectionSVG(grp) : '');
    if (typeof ThreeViewers !== 'undefined' && typeof ThreeViewers.showCustom3D === 'function') {
      ThreeViewers.showCustom3D(hostId, fallbackSvg, _buildSimpleConnection3D, grp);
    } else if (typeof ThreeViewers !== 'undefined' && typeof ThreeViewers.show2DZoomable === 'function') {
      ThreeViewers.show2DZoomable(hostId, fallbackSvg);
    }
  }

  return { show };
})();
