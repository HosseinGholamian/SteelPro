/* ui_web/assets/continuous_3d.js
 * نمایشگر سه‌بعدی تعاملی (Three.js) و نمای ۲بعدی مهندسی (SVG) برای اتصال پیوسته تیر روی تیر
 * (Continuous Beam-Over-Beam — دیتیل استاندارد Alt 1 و Alt 2 برج زاگرس / مبحث ۱۰ ویرایش ۱۴۰۱)
 */

window.Continuous3D = (() => {
  let _mats = null;
  function _M() {
    if (_mats || typeof window.THREE === 'undefined') return _mats;
    _mats = {
      mainBeam:    new THREE.MeshStandardMaterial({ color: 0x334155, metalness: 0.62, roughness: 0.35 }),
      crossBeam:   new THREE.MeshStandardMaterial({ color: 0x0284c7, metalness: 0.56, roughness: 0.34 }),
      topPlate:    new THREE.MeshStandardMaterial({ color: 0xfacc15, metalness: 0.50, roughness: 0.34 }),
      botPlate:    new THREE.MeshStandardMaterial({ color: 0xf97316, metalness: 0.50, roughness: 0.36 }),
      angleGreen:  new THREE.MeshStandardMaterial({ color: 0x10b981, metalness: 0.48, roughness: 0.38 }),
      stiffAmber:  new THREE.MeshStandardMaterial({ color: 0xea580c, metalness: 0.52, roughness: 0.36 }),
      fillerCyan:  new THREE.MeshStandardMaterial({ color: 0x06b6d4, metalness: 0.55, roughness: 0.32 }),
      weldRed:     new THREE.MeshStandardMaterial({ color: 0xef4444, emissive: 0x991b1b, emissiveIntensity: 0.65, roughness: 0.35 }),
    };
    return _mats;
  }

  function _tag(obj, title, desc, color = '#38bdf8') {
    if (obj) obj.userData.inspect = { title, desc, color };
    return obj;
  }

  function _box(parent, w, h, d, mat, pos, edgeOp = 0.42) {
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

  function _trapPlateXY(parent, pts2d, tZ, mat, zCenter, edgeOp = 0.45) {
    const sh = new THREE.Shape();
    sh.moveTo(pts2d[0][0], pts2d[0][1]);
    for (let i = 1; i < pts2d.length; i++) sh.lineTo(pts2d[i][0], pts2d[i][1]);
    sh.closePath();
    const geo = new THREE.ExtrudeGeometry(sh, { depth: Math.max(0.003, tZ), bevelEnabled: false });
    geo.translate(0, 0, zCenter - tZ / 2);
    const mesh = new THREE.Mesh(geo, mat);
    if (edgeOp > 0) {
      mesh.add(new THREE.LineSegments(
        new THREE.EdgesGeometry(geo),
        new THREE.LineBasicMaterial({ color: 0x0f172a, transparent: true, opacity: edgeOp })
      ));
    }
    parent.add(mesh);
    return mesh;
  }

  function _addIBeamAlongZ(parent, L, d, bf, tf, tw, mat, yTop, tagTitle, tagDesc) {
    // تیر اصلی یکسره در راستای محور Z (تراز بالای بال = yTop)
    const g = new THREE.Group();
    const yMid = yTop - d / 2;
    const hw = Math.max(0.02, d - 2 * tf);
    _tag(_box(g, bf, tf, L, mat, [0, yTop - tf / 2, 0]), tagTitle, tagDesc, '#94a3b8');
    _tag(_box(g, bf, tf, L, mat, [0, yTop - d + tf / 2, 0]), tagTitle, tagDesc, '#94a3b8');
    _tag(_box(g, tw, hw, L, mat, [0, yMid, 0]), tagTitle, tagDesc, '#94a3b8');
    parent.add(g);
    return g;
  }

  function _addSplitCrossBeam(parent, sideSgn, xStart, segLen, d, bf, tf, tw, copeLen, copeDep, isAlt2, mat, yTop, tagTitle, tagDesc) {
    // یک سمت از تیر عبوری (در راستای +X یا -X) با برش واقعی Cope بالا (و پایین در Alt2)
    const g = new THREE.Group();
    const s = sideSgn;
    const xEnd = xStart + s * segLen;
    const cLen = Math.min(segLen * 0.45, Math.max(0.04, copeLen));
    const xFlStart = xStart + s * cLen;
    const flLen = Math.max(0.05, segLen - cLen);

    // بال فوقانی (پس از برش Cope)
    _tag(_box(g, flLen, tf, bf, mat, [xFlStart + s * flLen / 2, yTop - tf / 2, 0]), tagTitle, tagDesc, '#38bdf8');
    // بال تحتانی (در Alt2 هم Cope می‌خورد تا به بال پایین تیر اصلی نخورد)
    const botFlLen = isAlt2 ? flLen : segLen;
    const botX0 = isAlt2 ? xFlStart : xStart;
    _tag(_box(g, botFlLen, tf, bf, mat, [botX0 + s * botFlLen / 2, yTop - d + tf / 2, 0]), tagTitle, tagDesc, '#38bdf8');

    // جان تیر (دو تکه: ناحیه Cope با ارتفاع کاهش‌یافته + ناحیه کامل)
    const hWebFull = Math.max(0.03, d - 2 * tf);
    const yWebFull = yTop - d / 2;
    _tag(_box(g, flLen, hWebFull, tw, mat, [xFlStart + s * flLen / 2, yWebFull, 0]), tagTitle, tagDesc, '#38bdf8');

    const yCopeTop = yTop - copeDep;
    const yCopeBot = isAlt2 ? (yTop - d + copeDep) : (yTop - d + tf);
    const hWebCope = Math.max(0.03, yCopeTop - yCopeBot);
    _tag(_box(g, cLen, hWebCope, tw, mat, [xStart + s * cLen / 2, (yCopeTop + yCopeBot) / 2, 0]), tagTitle, tagDesc, '#38bdf8');

    parent.add(g);
    return g;
  }

  function _buildContinuous3D(grp) {
    const M = _M();
    const root = new THREE.Group();
    const dr = grp.design_result || grp.design || {};
    const g = dr.geometry || {};
    const alt = (g.alt_mode || grp.alt_mode || 'ALT1').toUpperCase();
    const labels = [];

    // ابعاد به متر
    const dM   = (g.main_d_mm || 1000) / 1000;
    const bfM  = (g.a_prime_mm || 350) / 1000;
    const tfM  = 0.022;
    const twM  = 0.014;

    const dC   = (g.cross_d_mm || 630) / 1000;
    const bfC  = (g.b_prime_mm || 250) / 1000;
    const tfC  = 0.016;
    const twC  = 0.010;
    const gap  = (g.gap_mm || 15) / 1000;

    const yTop = dM / 2; // تراز T.O.S. مشترک
    const mainLen = Math.max(1.5, bfC * 3.8, dM * 1.4);
    const crossSegLen = Math.max(0.85, ((g.top_plate_ext_mm || 300) + 320) / 1000);

    // ۱) تیر اصلی یکسره (در راستای Z)
    _addIBeamAlongZ(
      root, mainLen, dM, bfM, tfM, twM, M.mainBeam, yTop,
      `تیر اصلی یکسره: ${grp.main_section}`,
      `عمق ${g.main_d_mm || 1000}mm — عرض مؤثر A'=${g.a_prime_mm || 350}mm (بدون برش)`
    );

    // ۲) دو سمت تیر عبوری (در راستای +X و -X) با برش Cope
    const xStart = twM / 2 + gap;
    const copeLen = Math.max(0.05, (bfM / 2 - xStart) + 0.025);
    const copeDep = (g.cope_depth_mm || 40) / 1000;
    for (const sgn of [-1, 1]) {
      _addSplitCrossBeam(
        root, sgn, sgn * xStart, crossSegLen, dC, bfC, tfC, twC,
        copeLen, copeDep, alt === 'ALT2', M.crossBeam, yTop,
        `تیر عبوری پیوسته: ${grp.cross_section}`,
        `برش‌خورده در دو سمت جان تیر اصلی (گپ ${g.gap_mm || 15}mm + Cope)`
      );
    }

    // ۳) ورق پیوستگی بال فوقانی: PL (A' + 2*Lw) × (B' - 20) × t_top
    const lTop = (g.top_plate_length_mm || (bfM * 1000 + 600)) / 1000;
    const wTop = (g.top_plate_width_mm || (bfC * 1000 - 20)) / 1000;
    const tTop = (g.top_plate_thk_mm || 30) / 1000;
    const topPl = _box(root, lTop, tTop, wTop, M.topPlate, [0, yTop + tTop / 2, 0]);
    _tag(
      topPl,
      `ورق پیوستگی بال فوقانی — PL ${Math.round(lTop * 1000)}×${Math.round(wTop * 1000)}×${Math.round(tTop * 1000)}`,
      `جوش ${dr.electrode_main || 'E70'} با بُعد aw=${g.aw_top_mm || 8}mm (امتداد ${g.top_plate_ext_mm || 300}mm در هر سمت)`,
      '#facc15'
    );
    // خط جوش‌های قرمز ورق بال فوقانی
    const lwM = (g.top_plate_ext_mm || 300) / 1000;
    const wSz = Math.max(0.008, (g.aw_top_mm || 8) / 1000);
    for (const sx of [-1, 1]) {
      const wxMid = sx * (bfM / 2 + lwM / 2);
      for (const sz of [-1, 1]) {
        _box(root, lwM, wSz, wSz, M.weldRed, [wxMid, yTop + wSz * 0.4, sz * (wTop / 2 + wSz * 0.35)], 0);
      }
      _box(root, wSz, wSz, wTop, M.weldRed, [sx * (lTop / 2 + wSz * 0.3), yTop + wSz * 0.4, 0], 0);
    }

    // ۴) دو جفت نبشی جان Lx (۴ نبشی در دو سمت جان تیر اصلی و دو سمت جان تیر عبوری)
    const legA = (g.leg_mm || 100) / 1000;
    const tA   = (g.t_angle_mm || 10) / 1000;
    const lenA = (g.angle_length_mm || (dC * 1000 - 160)) / 1000;
    const yAngMid = yTop - dC / 2;
    for (const sx of [-1, 1]) {
      for (const sz of [-1, 1]) {
        // ساق روی جان تیر عبوری
        const a1 = _box(
          root, legA, lenA, tA, M.angleGreen,
          [sx * (twM / 2 + legA / 2), yAngMid, sz * (twC / 2 + tA / 2)]
        );
        // ساق روی جان تیر اصلی
        const a2 = _box(
          root, tA, lenA, legA - tA, M.angleGreen,
          [sx * (twM / 2 + tA / 2), yAngMid, sz * (twC / 2 + tA + (legA - tA) / 2)]
        );
        const aTitle = `نبشی جان ${g.angle_name || 'L120x120x12'} (L=${Math.round(lenA * 1000)}mm)`;
        const aDesc  = `جوش ${dr.electrode_main || 'E70'} — aw_web=${g.aw_angle_mm || 8}mm / aw_main=${g.aw_angle_sup_mm || 10}mm`;
        _tag(a1, aTitle, aDesc, '#10b981');
        _tag(a2, aTitle, aDesc, '#10b981');
      }
    }

    // ۵) مسیر انتقال فشار بال تحتانی: Alt 1 یا Alt 2
    if (alt === 'ALT1') {
      const sLen = (g.seat_length_mm || 300) / 1000;
      const sW   = (g.seat_width_mm || 200) / 1000;
      const tSt  = (g.seat_thk_mm || 10) / 1000;
      const hStf = Math.max(0.08, (g.stiff_height_mm || (dM - dC - tSt - tfM) * 1000) / 1000);
      const tStf = (g.stiff_thk_mm || 10) / 1000;
      const bBotStf = Math.max(0.06, (g.stiff_bot_width_mm || (bfM - twM) * 500) / 1000);
      const ySeat = yTop - dC - tSt / 2;
      const yStfTop = yTop - dC - tSt;
      const yStfBot = yTop - dM + tfM;

      for (const sx of [-1, 1]) {
        const sp = _box(root, sLen, tSt, sW, M.botPlate, [sx * (twM / 2 + sLen / 2), ySeat, 0]);
        _tag(
          sp,
          `ورق نشیمن تحتانی — PL ${Math.round(sLen * 1000)}×${Math.round(sW * 1000)}×${Math.round(tSt * 1000)}`,
          `انتقال فشار بال پایین تیر عبوری به جان تیر اصلی (Alt 1)`,
          '#f97316'
        );
        // سخت‌کننده عمودی ذوزنقه‌ای تا بال پایین تیر اصلی
        const x0 = sx * (twM / 2);
        const xTopOut = sx * (twM / 2 + sLen);
        const xBotOut = sx * (twM / 2 + Math.min(bBotStf, bfM / 2 - twM / 2));
        const trapPts = [
          [x0, yStfTop],
          [xTopOut, yStfTop],
          [xBotOut, yStfBot],
          [x0, yStfBot],
        ];
        const stfMesh = _trapPlateXY(root, trapPts, tStf, M.stiffAmber, 0);
        _tag(
          stfMesh,
          `سخت‌کننده عمودی ذوزنقه‌ای — Thk=${Math.round(tStf * 1000)}mm (h=${Math.round(hStf * 1000)}mm)`,
          `انتقال مستقیم فشار به بال تحتانی و جان تیر اصلی (aw=${g.aw_stiff_mm || 8}mm)`,
          '#ea580c'
        );
      }

      labels.push(
        { pos: [0, yTop + tTop + 0.08, 0], text: `Top PL ${Math.round(lTop * 1000)}×${Math.round(wTop * 1000)}×${Math.round(tTop * 1000)}`, color: '#facc15' },
        { pos: [twM / 2 + sLen * 0.65, (yStfTop + yStfBot) / 2, sW * 0.62], text: `Alt 1: PL${Math.round(sLen * 1000)}×${Math.round(sW * 1000)}×${Math.round(tSt * 1000)} + Stiff ${Math.round(tStf * 1000)}mm`, color: '#fb923c' },
        { pos: [-(twM / 2 + legA * 0.8), yAngMid, twC / 2 + legA], text: `4× ${g.angle_name || 'L120x120x12'} (L=${Math.round(lenA * 1000)})`, color: '#10b981' }
      );
    } else {
      // Alt 2: ورق پیوستگی بال تحتانی + Filler PL احتمالی
      const lBot = (g.bot_plate_length_mm || lTop * 1000) / 1000;
      const wBot = (g.bot_plate_width_mm || wTop * 1000) / 1000;
      const tBot = (g.bot_plate_thk_mm || 20) / 1000;
      const filT = (g.filler_thk_mm || 0) / 1000;
      const yBotPl = yTop - dM - tBot / 2;

      const botPl = _box(root, lBot, tBot, wBot, M.botPlate, [0, yBotPl, 0]);
      _tag(
        botPl,
        `ورق پیوستگی بال تحتانی (Alt 2) — PL ${Math.round(lBot * 1000)}×${Math.round(wBot * 1000)}×${Math.round(tBot * 1000)}`,
        `جوش ${dr.electrode_main || 'E70'} با بُعد aw=${g.aw_bot_mm || 8}mm`,
        '#f97316'
      );
      if (filT >= 0.002) {
        const lwB = (g.bot_plate_ext_mm || 300) / 1000;
        for (const sx of [-1, 1]) {
          const fp = _box(root, lwB, filT, wBot, M.fillerCyan, [sx * (bfM / 2 + lwB / 2), yTop - dM + filT / 2, 0]);
          _tag(fp, `ورق پرکننده (Filler PL ${Math.round(filT * 1000)}mm)`, 'جبران اختلاف عمق جزئی در Alt 2', '#06b6d4');
        }
      }
      labels.push(
        { pos: [0, yTop + tTop + 0.08, 0], text: `Top PL ${Math.round(lTop * 1000)}×${Math.round(wTop * 1000)}×${Math.round(tTop * 1000)}`, color: '#facc15' },
        { pos: [0, yBotPl - tBot - 0.07, 0], text: `Alt 2 Bot PL ${Math.round(lBot * 1000)}×${Math.round(wBot * 1000)}×${Math.round(tBot * 1000)}`, color: '#fb923c' },
        { pos: [-(twM / 2 + legA * 0.8), yAngMid, twC / 2 + legA], text: `4× ${g.angle_name || 'L150x150x15'} (L=${Math.round(lenA * 1000)})`, color: '#10b981' }
      );
    }

    const box = new THREE.Box3().setFromObject(root);
    const center = new THREE.Vector3();
    const size = new THREE.Vector3();
    box.getCenter(center);
    box.getSize(size);
    const maxDim = Math.max(size.x, size.y, size.z, 0.8);
    return {
      root,
      labels,
      cameraPos: [center.x + maxDim * 1.05, center.y + maxDim * 0.58, center.z + maxDim * 1.10],
      target: [center.x, center.y, center.z],
    };
  }

  function drawSVG(grp) {
    const dr = grp.design_result || {};
    const g = dr.geometry || {};
    const alt = (g.alt_mode || grp.alt_mode || 'ALT1').toUpperCase();
    const botSvg = alt === 'ALT1'
      ? `<rect x="200" y="212" width="128" height="10" fill="#f97316" stroke="#fed7aa" stroke-width="1.2"/>
         <rect x="352" y="212" width="128" height="10" fill="#f97316" stroke="#fed7aa" stroke-width="1.2"/>
         <polygon points="328,222 215,222 296,296 328,296" fill="#ea580c" fill-opacity="0.78" stroke="#fdba74" stroke-width="1.5"/>
         <polygon points="352,222 465,222 384,296 352,296" fill="#ea580c" fill-opacity="0.78" stroke="#fdba74" stroke-width="1.5"/>
         <text x="340" y="318" fill="#fb923c" font-size="11.5" text-anchor="middle">Alt 1: Bot PL ${Math.round(g.seat_length_mm||300)}×${Math.round(g.seat_width_mm||200)}×${Math.round(g.seat_thk_mm||10)} + Stiffener Thk=${Math.round(g.stiff_thk_mm||10)}mm</text>`
      : `<rect x="170" y="286" width="340" height="14" fill="#f97316" stroke="#fed7aa" stroke-width="1.5"/>
         <text x="340" y="318" fill="#fb923c" font-size="11.5" text-anchor="middle">Alt 2: Bot PL ${Math.round(g.bot_plate_length_mm||900)}×${Math.round(g.bot_plate_width_mm||230)}×${Math.round(g.bot_plate_thk_mm||20)}</text>`;

    return `<svg viewBox="0 0 680 340" style="width:100%;height:100%;background:#0b1120;border-radius:8px;">
      <!-- تیر اصلی (برش عرضی در وسط) -->
      <rect x="295" y="76" width="90" height="14" fill="#475569" stroke="#cbd5e1" stroke-width="1.5"/>
      <rect x="333" y="90" width="14" height="196" fill="#475569" stroke="#cbd5e1" stroke-width="1.5"/>
      <rect x="295" y="286" width="90" height="14" fill="#475569" stroke="#cbd5e1" stroke-width="1.5"/>
      <!-- دو سمت تیر عبوری -->
      <rect x="40" y="76" width="248" height="${alt==='ALT1'?136:210}" fill="#0284c7" fill-opacity="0.32" stroke="#38bdf8" stroke-width="1.8"/>
      <rect x="392" y="76" width="248" height="${alt==='ALT1'?136:210}" fill="#0284c7" fill-opacity="0.32" stroke="#38bdf8" stroke-width="1.8"/>
      <!-- ورق پیوستگی بال فوقانی -->
      <rect x="170" y="58" width="340" height="16" fill="#facc15" stroke="#fef08a" stroke-width="1.5"/>
      <!-- نبشی‌های جان Lx -->
      <rect x="296" y="104" width="36" height="${alt==='ALT1'?94:162}" fill="#10b981" fill-opacity="0.72" stroke="#6ee7b7" stroke-width="1.4"/>
      <rect x="348" y="104" width="36" height="${alt==='ALT1'?94:162}" fill="#10b981" fill-opacity="0.72" stroke="#6ee7b7" stroke-width="1.4"/>
      ${botSvg}
      <text x="340" y="26" fill="#f8fafc" font-size="13.5" font-weight="700" text-anchor="middle">${grp.type_id} — ${grp.main_section} × ${grp.cross_section} (${alt})</text>
      <text x="340" y="46" fill="#facc15" font-size="11.5" text-anchor="middle">Top PL ${Math.round(g.top_plate_length_mm||900)}×${Math.round(g.top_plate_width_mm||230)}×${Math.round(g.top_plate_thk_mm||30)} | 4×${g.angle_name||'L120x120x12'} (L=${Math.round(g.angle_length_mm||400)}mm)</text>
    </svg>`;
  }

  function show(hostId, grp) {
    const svg = drawSVG(grp);
    if (typeof ThreeViewers !== 'undefined' && typeof ThreeViewers.showCustom3D === 'function') {
      ThreeViewers.showCustom3D(hostId, svg, _buildContinuous3D, grp);
    } else if (typeof ThreeViewers !== 'undefined' && typeof ThreeViewers.show2DZoomable === 'function') {
      ThreeViewers.show2DZoomable(hostId, svg);
    }
  }

  return { show, drawSVG };
})();
