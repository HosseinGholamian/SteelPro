/* ui_web/assets/simple_3d.js
 * موتور نمایش سه‌بعدی تعاملی (Three.js) برای تمام ۶ تیپ اتصال ساده (مفصلی) جوشی
 * منطبق با آیین‌نامه AISC 360 و مبحث دهم مقررات ملی ساختمان (SteelConnPro v2.0):
 *   ۱. SIMPLE_2L         : نبشی دوبل جان (2L) + جوش Cشکل A + جوش B با برگشت فوقانی 2awB
 *   ۲. SIMPLE_1L         : نبشی تک جان (1L) + جوش Cشکل A + جوش B نامتقارن سه‌ضلعی
 *   ۳. SIMPLE_TEE        : سپری جان (½IPE) + جوش برش خالص B با برگشت فوقانی
 *   ۴. SIMPLE_SKEW_TEE   : سپری مورب ساخته‌شده از ورق با زاویه واقعی θ + جوش دوطرفه تمام‌قدرت جان به بال
 *   ۵. SIMPLE_SEAT       : نبشی نشیمن تقویت‌نشده + نبشی مهار جانبی بالا (weld toe only)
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
    const r = Math.max(0.0045, Math.min(0.012, (awMm || 6) / 1000 * 0.85));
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

  // ساخت تیر I در امتداد +X از x0 تا x0+len (با پشتیبانی واقعی از برش بال فوقانی Coped!)
  function _buildIncomingBeam(parent, x0, len, b, isCoped, copeD, copeL, mat, labelName, grp, bottomCopeD = 0) {
    const gBeam = new THREE.Group();
    const yTop = b.d / 2;
    const yBot = -b.d / 2;
    const hw = Math.max(0.04, b.d - 2 * b.tf);

    // بال تحتانی (در صورت هم‌ارتفاع یا کوتاه‌تر بودن تیر اصلی، برش بال تحتانی Bottom Cope اعمال می‌شود!)
    const cL = (isCoped && copeL > 0.01) ? Math.min(len * 0.45, copeL) : 0;
    const bCope = (bottomCopeD > 0.005 && cL > 0.01) ? Math.min(b.d * 0.32, bottomCopeD) : 0;
    if (bCope > 0.005) {
      const botLen = Math.max(0.05, len - cL);
      _box(gBeam, botLen, b.tf, b.bf, mat, [x0 + cL + botLen / 2, yBot + b.tf / 2, 0]);
    } else {
      _box(gBeam, len, b.tf, b.bf, mat, [x0 + len / 2, yBot + b.tf / 2, 0]);
    }

    if (isCoped && cL > 0.01 && copeD > b.tf) {
      const cD = Math.min(b.d * 0.35, copeD);
      const topLen = Math.max(0.05, len - cL);
      _box(gBeam, topLen, b.tf, b.bf, mat, [x0 + cL + topLen / 2, yTop - b.tf / 2, 0]);
      const yWebLow = bCope > 0.005 ? (yBot + bCope) : (yBot + b.tf);
      const hNotchWeb = Math.max(0.04, (yTop - cD) - yWebLow);
      _box(gBeam, cL, hNotchWeb, b.tw, mat, [x0 + cL / 2, yWebLow + hNotchWeb / 2, 0]);
      // جان در ادامه تیر (ارتفاع کامل)
      _box(gBeam, topLen, hw, b.tw, mat, [x0 + cL + topLen / 2, 0, 0]);
    } else {
      // بال فوقانی و جان کامل
      _box(gBeam, len, b.tf, b.bf, mat, [x0 + len / 2, yTop - b.tf / 2, 0]);
      _box(gBeam, len, hw, b.tw, mat, [x0 + len / 2, 0, 0]);
    }

    _tag(
      gBeam,
      `تیر ${labelName}${isCoped ? ' (برش بال فوقانی — Coped)' : ''}`,
      `مقطع ${labelName} (d=${Math.round(b.d * 1000)}, bf=${Math.round(b.bf * 1000)}, tf=${(b.tf * 1000).toFixed(1)}, tw=${(b.tw * 1000).toFixed(1)} mm) | نیروی برشی طرح Ru=${grp.max_ru_kN} kN`,
      '#38bdf8'
    );
    parent.add(gBeam);
    return gBeam;
  }

  // ساخت تکیه‌گاه واقعی بر اساس support_kind به‌طوری که وجه اتصال دقیقاً در x = 0 قرار گیرد!
  function _buildSupport(parent, grp, b, M) {
    const kind = grp.support_kind || 'COL_FLANGE';
    const supName = (grp.design_result && grp.design_result.support_section) || kind;
    const gSup = new THREE.Group();
    const hCol = Math.max(0.95, b.d * 2.45);

    if (kind === 'BEAM_WEB') {
      // تیر اصلی Iشکل عمود بر تیر فرعی (در امتداد محور Z)، هم‌تراز در بال بالا، با وجه جان در x = 0!
      const supDims = (grp.design_result && grp.design_result.support_dims) || {};
      const realD = supDims.d_mm > 100 ? supDims.d_mm / 1000 : 0;
      const realClearH = supDims.support_clear_h_mm > 80 ? supDims.support_clear_h_mm / 1000 : 0;
      const pTf = supDims.tf_mm > 5 ? supDims.tf_mm / 1000 : Math.max(0.012, (realD || realClearH || b.d) * 0.035);
      const pD = realD > 0 ? realD : (realClearH > 0 ? (realClearH + 2 * pTf) : Math.max(b.d * 1.18, b.d + 0.06));
      const pBf = supDims.bf_mm > 60 ? supDims.bf_mm / 1000 : Math.max(0.16, Math.min(0.42, pD * 0.42));
      const pTw = supDims.support_t_mm > 4 ? supDims.support_t_mm / 1000 : Math.max(0.008, pD * 0.025);
      const pLen = Math.max(1.05, b.bf * 4.8);
      const yTop = b.d / 2;
      const yMid = yTop - pD / 2;
      const xCent = -pTw / 2; // وجه +X جان تیر اصلی دقیقاً در x = 0!

      _box(gSup, pBf, pTf, pLen, M.supportSteel, [xCent, yTop - pTf / 2, 0]);
      _box(gSup, pBf, pTf, pLen, M.supportSteel, [xCent, yTop - pD + pTf / 2, 0]);
      _box(gSup, pTw, pD - 2 * pTf, pLen, M.supportSteel, [xCent, yMid, 0]);
      _tag(gSup, `تیر اصلی حامی (${supName})`, 'تیر فرعی با برش بال فوقانی (Coped) به جان این تیر اصلی متصل شده است تا تراز روی بال دو تیر یکسان بماند.', '#94a3b8');
    } else if (kind === 'COL_BOX') {
      // ستون قوطی/جعبه‌ای توخالی (وجه +X ستون دقیقاً در x = 0!)
      const cW = Math.max(0.32, b.bf * 1.55);
      const cT = Math.max(0.016, cW * 0.075);
      _box(gSup, cT, hCol, cW, M.supportSteel, [-cT / 2, -0.04, 0]);
      _box(gSup, cT, hCol, cW, M.supportSteel, [-cW + cT / 2, -0.04, 0]);
      _box(gSup, cW - 2 * cT, hCol, cT, M.supportSteel, [-cW / 2, -0.04, cW / 2 - cT / 2]);
      _box(gSup, cW - 2 * cT, hCol, cT, M.supportSteel, [-cW / 2, -0.04, -cW / 2 + cT / 2]);
      _tag(gSup, `ستون جعبه‌ای (${supName})`, 'اتصال مفصلی جوشی مستقیم به وجه بیرونی ستون قوطی/باکس.', '#94a3b8');
    } else if (kind === 'COL_WEB') {
      // ستون Hشکل چرخیده ۹۰° (اتصال به جان ستون در x = 0، بال‌های ستون در ±Z!)
      const cD = Math.max(0.30, b.bf * 1.65);
      const cBf = Math.max(0.28, b.bf * 1.45);
      const cTf = 0.020, cTw = 0.012;
      _box(gSup, cTw, hCol, cD - 2 * cTf, M.supportSteel, [-cTw / 2, -0.04, 0]);
      _box(gSup, cBf, hCol, cTf, M.supportSteel, [-cTw / 2, -0.04, cD / 2 - cTf / 2]);
      _box(gSup, cBf, hCol, cTf, M.supportSteel, [-cTw / 2, -0.04, -cD / 2 + cTf / 2]);
      _tag(gSup, `جان ستون H (${supName})`, 'اتصال مفصلی به جان ستون (در میان دو بال ستون — کنترل دو صفحه برش مقاوم در جان ستون).', '#94a3b8');
    } else {
      // ستون Hشکل با بال رو به تیر (وجه +X بال ستون دقیقاً در x = 0!)
      const cD = Math.max(0.32, b.bf * 1.50);
      const cBf = Math.max(0.28, b.bf * 1.40);
      const cTf = 0.022, cTw = 0.014;
      _box(gSup, cTf, hCol, cBf, M.supportSteel, [-cTf / 2, -0.04, 0]);
      _box(gSup, cTf, hCol, cBf, M.supportSteel, [-cD + cTf / 2, -0.04, 0]);
      _box(gSup, cD - 2 * cTf, hCol, cTw, M.supportSteel, [-cD / 2, -0.04, 0]);
      _tag(gSup, `بال ستون H (${supName})`, 'اتصال مفصلی جوشی به بال ستون.', '#94a3b8');
    }

    parent.add(gSup);
    const supRoleFa = kind === 'BEAM_WEB' ? 'تکیه‌گاه (تیر اصلی)' : (supName === 'WALL_EMBED' ? 'تکیه‌گاه (دیوار برشی / پلیت)' : (kind === 'COL_BOX' ? 'تکیه‌گاه (ستون باکس)' : 'تکیه‌گاه (ستون H)'));
    const supDims2 = (grp.design_result && grp.design_result.support_dims) || {};
    const pDReal = supDims2.d_mm > 100 ? supDims2.d_mm / 1000 : (supDims2.support_clear_h_mm > 80 ? supDims2.support_clear_h_mm / 1000 + 0.03 : b.d * 1.15);
    const botCopeNeed = (kind === 'BEAM_WEB' && b.d >= pDReal - 0.025) ? Math.max(0.035, (b.d - pDReal) + 0.045) : 0;
    const supportLabelObj = {
      pos: [kind === 'BEAM_WEB' ? -0.02 : -0.14, kind === 'BEAM_WEB' ? (b.d / 2 + 0.05) : (hCol * 0.44), kind === 'BEAM_WEB' ? -0.36 : 0],
      text: `${supRoleFa}: ${supName}`,
      detail: kind === 'BEAM_WEB' ? `عمق تیر اصلی ≈ ${Math.round(pDReal * 1000)}mm | ضخامت جان ${supDims2.support_t_mm || '-'}mm` : `تکیه‌گاه سازه‌ای (${supName})`,
      color: '#cbd5e1',
    };
    return { group: gSup, supportLabelObj, botCopeNeed };
  }

  // ساخت نبشی عمودی L-شکل در سمت sgn (+1 یا -1 محور Z) متصل به جان تیر و تکیه‌گاه در x = 0
  function _addWebAngle3D(parent, sgn, b, legM, tM, LM, gapM, awA, awB, retC, weldBottom, M, title, desc) {
    const gAng = new THREE.Group();
    const zWebFace = sgn * (b.tw / 2);
    // ساق روی جان تیر (در امتداد +X از x=0 تا x=legM)
    _box(gAng, legM, LM, tM, M.angleOrange, [legM / 2, 0, zWebFace + sgn * (tM / 2)]);
    // ساق چسبیده به تکیه‌گاه (در امتداد Z به بیرون، ضخامت tM در x=[0..tM])
    _box(gAng, tM, LM, legM - tM, M.angleOrange, [tM / 2, 0, zWebFace + sgn * (tM + (legM - tM) / 2)]);
    _tag(gAng, title, desc, '#f97316');
    parent.add(gAng);

    // جوش A (Cشکل روی جان تیر: افقی بالا + قائم انتهای نبشی + افقی پایین از x=gapM تا x=legM)
    const zW = zWebFace + sgn * tM;
    const wATitle = `جوش A (aw=${awA}mm — روی جان تیر)`;
    const wADesc = `خط جوش Cشکل تحت اثر هم‌زمان برش و پیچش (خروج از مرکزیت e1) در طول هم‌پوشانی ${Math.round((legM - gapM) * 1000)}mm.`;
    _weldBead(parent, [gapM,  LM / 2, zW], [legM,  LM / 2, zW], awA, M.weldRed, wATitle, wADesc);
    _weldBead(parent, [legM,  LM / 2, zW], [legM, -LM / 2, zW], awA, M.weldRed, wATitle, wADesc);
    _weldBead(parent, [gapM, -LM / 2, zW], [legM, -LM / 2, zW], awA, M.weldRed, wATitle, wADesc);

    // جوش B (روی تکیه‌گاه در x=0: خط قائم لبه بیرونی + برگشت افقی فوقانی retC [+ ساق پایین در نبشی تک!])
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
    sh.lineTo(bsM, -hsM * 0.36);
    sh.lineTo(bsM * 0.38, -hsM);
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
    const beamLen = Math.max(0.58, b.d * 2.1);
    const isCoped = !!grp.is_coped_top;
    const copeD = (g.cope_depth_mm || 35) / 1000;
    const copeL = (g.cope_length_mm || 75) / 1000;

    // ۱) تکیه‌گاه در x <= 0 همراه با برچسب واضح «تکیه‌گاه (تیر اصلی / ستون)»
    const supInfo = _buildSupport(root, grp, b, M);
    if (supInfo && supInfo.supportLabelObj) labels.push(supInfo.supportLabelObj);
    const botCopeM = (supInfo && supInfo.botCopeNeed) ? supInfo.botCopeNeed : 0;

    // ۲) حالت ویژه سپری مورب (SIMPLE_SKEW_TEE) با چرخش واقعی تیر فرعی و تیغه سپری به زاویه θ
    if (ct === 'SIMPLE_SKEW_TEE') {
      const angDeg = g.skew_angle_deg || grp.skew_bucket_deg || 30;
      const thRad = (angDeg * Math.PI) / 180;
      const bfT = (g.bf_mm || 100) / 1000;
      const tfT = (g.tf_mm || 10) / 1000;
      const tsT = (g.ts_mm || 10) / 1000;
      const LM = Math.min(b.d * 0.78, (g.L_mm || 140) / 1000);
      const stemLen = (g.stem_len_mm || 110) / 1000;
      const bHor = (g.b_hor_mm || 80) / 1000;
      const awA = g.awA_mm || 6, awB = g.awB_mm || 6, awSF = g.aw_stem_flange_mm || 6;
      const retC = (g.return_c_mm || 2 * awB) / 1000;

      // بال سپری عمودی چسبیده به جان تکیه‌گاه در x = [0 .. tfT]
      const flMesh = _box(root, tfT, LM, bfT, M.angleOrange, [tfT / 2, -0.01, 0]);
      _tag(flMesh, `بال سپری مورب (PL${g.L_mm}×${g.bf_mm}×${g.tf_mm})`, `متصل به جان تکیه‌گاه با جوش B (برش خالص، aw=${awB}mm + برگشت فوقانی ${Math.round(retC * 1000)}mm).`, '#f97316');
      // جوش B دو طرف بال سپری + برگشت بالا
      for (const sgn of [-1, 1]) {
        const zEdge = sgn * (bfT / 2);
        _weldBead(root, [0.003, -0.01 - LM / 2, zEdge], [0.003, -0.01 + LM / 2, zEdge], awB, M.weldRed, `جوش B (aw=${awB}mm)`, 'جوش برش خالص با شرط انعطاف‌پذیری awB ≥ 5/8·ts');
        _weldBead(root, [0.003, -0.01 + LM / 2, zEdge], [0.003, -0.01 + LM / 2, zEdge - sgn * retC], awB, M.weldRed);
      }

      // گروه چرخیده به زاویه واقعی θ حول محور Y (شامل تیغه مایل سپری + تیر فرعی مایل + جوش A و S-F)
      const gSkew = new THREE.Group();
      gSkew.position.set(tfT, 0, 0);
      gSkew.rotation.y = thRad;

      // تیغه مایل سپری
      const stemMesh = _box(gSkew, stemLen, LM, tsT, M.stiffAmber, [stemLen / 2, -0.01, (b.tw + tsT) / 2]);
      _tag(stemMesh, `تیغه مایل سپری (${angDeg}° — PL${g.L_mm}×${Math.round(stemLen * 1000)}×${g.ts_mm})`, `جوش تمام‌قدرت دوطرفه به بال سپری (2×aw=${awSF}mm) و جوش Cشکل A (aw=${awA}mm) به جان تیر فرعی.`, '#ea580c');

      // جوش دوطرفه جان سپری به بال سپری در x_local ≈ 0
      _weldBead(gSkew, [0.003, -0.01 - LM / 2, b.tw / 2], [0.003, -0.01 + LM / 2, b.tw / 2], awSF, M.weldCyan, `جوش جان به بال سپری (2×aw=${awSF}mm)`, 'جوش گوشه دوطرفه تمام‌قدرت');
      _weldBead(gSkew, [0.003, -0.01 - LM / 2, b.tw / 2 + tsT], [0.003, -0.01 + LM / 2, b.tw / 2 + tsT], awSF, M.weldCyan);

      // تیر فرعی مایل (با برش بال فوقانی در صورت Coped)
      const xBeam0 = Math.max(0.018, stemLen - bHor);
      _buildIncomingBeam(gSkew, xBeam0, beamLen, b, isCoped, copeD, copeL, M.beamSteel, grp.beam_section, grp, botCopeM);

      // جوش Cشکل A روی جان تیر فرعی
      const zWA = b.tw / 2 + tsT;
      _weldBead(gSkew, [xBeam0, -0.01 + LM / 2, zWA], [stemLen, -0.01 + LM / 2, zWA], awA, M.weldRed, `جوش A (aw=${awA}mm)`, 'تحت اثر هم‌زمان برش و پیچش روی جان تیر مایل');
      _weldBead(gSkew, [stemLen, -0.01 + LM / 2, zWA], [stemLen, -0.01 - LM / 2, zWA], awA, M.weldRed);
      _weldBead(gSkew, [xBeam0, -0.01 - LM / 2, zWA], [stemLen, -0.01 - LM / 2, zWA], awA, M.weldRed);

      root.add(gSkew);
      labels.push(
        { pos: [0.01, b.d * 0.55, 0], text: `سپری مورب (${angDeg}°)`, detail: grp.primary_spec, color: '#fb923c' },
        { pos: [Math.cos(thRad) * (beamLen * 0.65), b.d * 0.45, -Math.sin(thRad) * (beamLen * 0.65)], text: `تیر مایل ${grp.beam_section}`, detail: `Ru=${grp.max_ru_kN} kN | ${isCoped ? 'Coped' : 'کامل'}`, color: '#38bdf8' },
        { pos: [0.05, -LM * 0.58, 0.06], text: `A:${awA} | B:${awB} | S-F:2×${awSF}mm`, detail: grp.weld_spec, color: '#ef4444' }
      );
      return _finalize(root, labels, 1.38);
    }

    // ۳) تیر افقی عمود بر تکیه‌گاه (برای ۵ تیپ عمود: 2L, 1L, TEE, SEAT, STIFF_SEAT)
    _buildIncomingBeam(root, gapM, beamLen, b, isCoped, copeD, copeL, M.beamSteel, grp.beam_section, grp, botCopeM);

    if (ct === 'SIMPLE_2L' || ct === 'SIMPLE_1L') {
      const legM = (g.leg_mm || 80) / 1000;
      const tM = (g.t_mm || 8) / 1000;
      const LM = Math.min(b.d * 0.80, (g.L_mm || 160) / 1000);
      const awA = g.awA_mm || 5, awB = g.awB_mm || 6;
      const retC = (g.return_c_mm || g.return_b_mm || 2 * awB) / 1000;
      const isDouble = ct === 'SIMPLE_2L';
      const yShift = isCoped ? -copeD * 0.35 : 0;

      const gWrap = new THREE.Group();
      gWrap.position.y = yShift;
      if (isDouble) {
        _addWebAngle3D(gWrap,  1, b, legM, tM, LM, gapM, awA, awB, retC, false, M, `نبشی جان جلو (${g.angle_profile})`, `${grp.primary_spec} | روش بلاجت | بادخور ${g.gap_mm}mm`);
        _addWebAngle3D(gWrap, -1, b, legM, tM, LM, gapM, awA, awB, retC, false, M, `نبشی جان پشت (${g.angle_profile})`, `${grp.primary_spec} | روش بلاجت | بادخور ${g.gap_mm}mm`);
      } else {
        _addWebAngle3D(gWrap,  1, b, legM, tM, LM, gapM, awA, awB, retC, true, M, `نبشی تک جان (${g.angle_profile})`, `${grp.primary_spec} | جوش B سه‌ضلعی نامتقارن با برگشت بالا ${Math.round(retC * 1000)}mm`);
      }
      root.add(gWrap);

      labels.push(
        { pos: [legM * 0.7, yShift + LM * 0.56, b.tw / 2 + legM * 0.6], text: grp.primary_spec, detail: grp.conn_title_fa, color: '#fb923c' },
        { pos: [gapM + beamLen * 0.58, b.d * 0.56, 0], text: `${grp.support_kind === 'BEAM_WEB' ? 'تیر فرعی: ' : 'تیر: '}${grp.beam_section}${isCoped ? (botCopeM > 0 ? ' (Double-Cope)' : ' (Coped)') : ''}`, detail: `Ru=${grp.max_ru_kN} kN | DCR=${grp.max_dcr}`, color: '#38bdf8' },
        { pos: [0.01, yShift - LM * 0.55, b.tw / 2 + legM], text: `A:${awA}mm | B:${awB}mm (+${Math.round(retC * 1000)})`, detail: grp.weld_spec, color: '#ef4444' }
      );
      return _finalize(root, labels, 1.35);
    }

    if (ct === 'SIMPLE_TEE') {
      const bfT = (g.bf_mm || 91) / 1000;
      const tfT = (g.tf_mm || 8) / 1000;
      const tsT = (g.ts_mm || 5.3) / 1000;
      const stemLen = (g.stem_len_mm || 90) / 1000;
      const LM = Math.min(b.d * 0.80, (g.L_mm || 140) / 1000);
      const awA = g.awA_mm || 5, awB = g.awB_mm || 6;
      const retC = (g.return_c_mm || 2 * awB) / 1000;
      const yShift = isCoped ? -copeD * 0.35 : 0;

      const gTee = new THREE.Group();
      gTee.position.y = yShift;
      // بال سپری چسبیده به تکیه‌گاه در x=[0..tfT]
      _box(gTee, tfT, LM, bfT, M.angleOrange, [tfT / 2, 0, 0]);
      // تیغه جان سپری چسبیده به وجه +Z جان تیر
      _box(gTee, stemLen - tfT, LM, tsT, M.stiffAmber, [tfT + (stemLen - tfT) / 2, 0, b.tw / 2 + tsT / 2]);
      _tag(gTee, `سپری جان (${g.tee_profile})`, `${grp.primary_spec} | جوش B برش خالص با شرط awB ≥ 5/8·ts`, '#f97316');

      // جوش A (Cشکل روی جان تیر)
      const zW = b.tw / 2 + tsT;
      _weldBead(gTee, [gapM,  LM / 2, zW], [stemLen,  LM / 2, zW], awA, M.weldRed, `جوش A (aw=${awA}mm)`, 'تحت اثر برش و پیچش روی جان تیر');
      _weldBead(gTee, [stemLen,  LM / 2, zW], [stemLen, -LM / 2, zW], awA, M.weldRed);
      _weldBead(gTee, [gapM, -LM / 2, zW], [stemLen, -LM / 2, zW], awA, M.weldRed);

      // جوش B دو لبه بال سپری روی تکیه‌گاه + برگشت فوقانی 2awB (بدون جوش پایین!)
      for (const sgn of [-1, 1]) {
        const zE = sgn * (bfT / 2);
        _weldBead(gTee, [0.003, -LM / 2, zE], [0.003, LM / 2, zE], awB, M.weldRed, `جوش B (aw=${awB}mm)`, `برش خالص + برگشت فوقانی ${Math.round(retC * 1000)}mm`);
        _weldBead(gTee, [0.003,  LM / 2, zE], [0.003, LM / 2, zE - sgn * retC], awB, M.weldRed);
      }
      root.add(gTee);

      labels.push(
        { pos: [stemLen * 0.6, yShift + LM * 0.56, bfT * 0.55], text: grp.primary_spec, detail: 'سپری نیم‌تیرآهن ½IPE', color: '#fb923c' },
        { pos: [gapM + beamLen * 0.58, b.d * 0.56, 0], text: `${grp.support_kind === 'BEAM_WEB' ? 'تیر فرعی: ' : 'تیر: '}${grp.beam_section}${isCoped ? (botCopeM > 0 ? ' (Double-Cope)' : ' (Coped)') : ''}`, detail: `Ru=${grp.max_ru_kN} kN`, color: '#38bdf8' },
        { pos: [0.01, yShift - LM * 0.55, bfT * 0.55], text: `A:${awA}mm | B:${awB}mm (+${Math.round(retC * 1000)})`, detail: grp.weld_spec, color: '#ef4444' }
      );
      return _finalize(root, labels, 1.35);
    }

    // ۴) نبشی فوقانی مهار جانبی (مشترک برای SIMPLE_SEAT و SIMPLE_STIFF_SEAT — weld toe only!)
    const topLeg = (g.top_angle === 'L80x8' ? 80 : 60) / 1000;
    const topT = (g.top_angle === 'L80x8' ? 8 : 6) / 1000;
    const topL = (g.top_angle_len_mm || 90) / 1000;
    const gClip = new THREE.Group();
    _box(gClip, topT, topLeg, topL, M.topClipGreen, [topT / 2, b.d / 2 + topLeg / 2, 0]);
    _box(gClip, topLeg, topT, topL, M.topClipGreen, [topLeg / 2, b.d / 2 + topT / 2, 0]);
    _tag(gClip, `نبشی فوقانی مهار جانبی (${g.top_angle || 'L60x6'})`, 'غیرمحاسباتی — جوش فقط در پنجه‌های نبشی (Weld Toe Only) برای حفظ دوران آزاد مفصل!', '#10b981');
    // جوش فقط روی دو پنجه نبشی فوقانی!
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
      _tag(gSeat, `نبشی نشیمن (${g.seat_angle} — L=${g.L_seat_mm}mm)`, `طول تماس N=${g.N_mm}mm | خروج از مرکزیت ef=${g.ef_mm}mm | جوش سالمون aw=${awCol}mm`, '#f97316');
      root.add(gSeat);

      // جوش دو طرف نبشی نشیمن به ستون + برگشت فوقانی 2aw (بدون جوش پایین!)
      for (const sgn of [-1, 1]) {
        const zE = sgn * (Lseat / 2);
        _weldBead(root, [0.003, yBot - legM, zE], [0.003, yBot, zE], awCol, M.weldRed, `جوش نشیمن به ستون (aw=${awCol}mm)`, `روش سالمون + برگشت فوقانی ${Math.round(retC * 1000)}mm`);
        _weldBead(root, [0.003, yBot, zE], [0.003, yBot, zE - sgn * retC], awCol, M.weldRed);
        // جوش تثبیت بال تحتانی تیر روی نشیمن
        _weldBead(root, [gapM + 0.01, yBot + 0.002, sgn * (b.bf / 2)], [Math.min(legM - 0.005, gapM + 0.06), yBot + 0.002, sgn * (b.bf / 2)], g.aw_fix_mm || 5, M.weldCyan, 'جوش تثبیت بال تحتانی', 'صرفاً جهت تثبیت اجرایی تیر روی نشیمن');
      }

      labels.push(
        { pos: [topLeg * 0.6, b.d / 2 + topLeg + 0.04, 0], text: `نبشی مهار ${g.top_angle} (Weld Toe Only)`, detail: 'جوش فقط در پنجه‌ها', color: '#10b981' },
        { pos: [legM * 0.6, yBot - legM * 0.65, Lseat * 0.55], text: `Seat ${g.seat_angle} (L=${g.L_seat_mm})`, detail: `N=${g.N_mm}mm | aw=${awCol}mm (+${Math.round(retC * 1000)})`, color: '#fb923c' },
        { pos: [gapM + beamLen * 0.58, b.d * 0.45, 0], text: `${grp.beam_section} (Ru=${grp.max_ru_kN} kN)`, detail: `DCR=${grp.max_dcr}`, color: '#38bdf8' }
      );
      return _finalize(root, labels, 1.38);
    }

    // ۵) SIMPLE_STIFF_SEAT: نشیمن تقویت‌شده ذوزنقه‌ای (۱ یا ۲ سخت‌کننده + سخت‌کننده‌های اتکایی جان تیر!)
    const wSeat = (g.w_seat_mm || 240) / 1000;
    const bsM = (g.bs_mm || 200) / 1000;
    const tpM = (g.tp_mm || 15) / 1000;
    const hsM = (g.hs_mm || 350) / 1000;
    const tsM = (g.ts_mm || 15) / 1000;
    const nStiff = g.n_stiffeners || 1;
    const innerGapM = (g.inner_gap_mm || 120) / 1000;
    const awCol = g.aw_col_mm || 8;
    const yBot = -b.d / 2;

    // ورق نشیمن افقی
    const seatPl = _box(root, bsM, tpM, wSeat, M.angleOrange, [bsM / 2, yBot - tpM / 2, 0]);
    _tag(seatPl, `ورق نشیمن افقی (PL${g.w_seat_mm}×${g.bs_mm}×${g.tp_mm})`, `خروج از مرکزیت es=0.8·bs=${g.es_mm}mm | جوش تثبیت بال تحتانی aw=${g.aw_fix_mm}mm`, '#f97316');

    // جوش برگشت افقی زیر ورق نشیمن به ستون
    _weldBead(root, [0.003, yBot - tpM, -wSeat * 0.45], [0.003, yBot - tpM, wSeat * 0.45], awCol, M.weldRed, `جوش زیر ورق نشیمن (aw=${awCol}mm)`, 'طول برگشت افقی ≥ 0.2·hs مطابق AWS/AISC');

    // ۱ یا ۲ ورق سخت‌کننده ذوزنقه‌ای + جوش‌های قائم به ستون و افقی به زیر نشیمن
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

    // جوش تثبیت بال تحتانی تیر به ورق نشیمن
    for (const sgn of [-1, 1]) {
      _weldBead(root, [gapM + 0.01, yBot + 0.002, sgn * (b.bf / 2)], [Math.min(bsM - 0.01, gapM + (g.fix_len_mm || 100) / 1000), yBot + 0.002, sgn * (b.bf / 2)], g.aw_fix_mm || 6, M.weldCyan);
    }

    // سخت‌کننده‌های عرضی اتکایی داخل جان تیر (در صورت نیاز به سخت‌کننده اتکایی جان تیر)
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
      { pos: [gapM + beamLen * 0.60, b.d * 0.45, 0], text: `${grp.beam_section} (Ru=${grp.max_ru_kN} kN)`, detail: `DCR=${grp.max_dcr}`, color: '#38bdf8' }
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
