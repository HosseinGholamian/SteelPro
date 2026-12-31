/* ui_web/assets/bracing_3d.js
 * فاز ۸-۲c (اصلاح‌شده و ممیزی‌شده هندسی): موتور نمایش ۳بعدی تعاملی (Three.js) و ۲بعدی (SVG) اتصالات مهاربندها
 * اصلاحات دقیق هندسی:
 *   1. رفع پیچش/تقاطع چندضلعی ورق گاست (ترتیب رئوس محدب پادساعتگرد مطابق شکل‌های ۱۵-۱۰۹، ۱۵-۱۲۰ و ۱۶-۵۸)
 *   2. رفع ورق تقویتی معلق روی مقطع I/H (نصب مماس روی بال‌های بالا/پایین در I/H و مماس با جوش روی وجوه جانبی BOX)
 *   3. هندسه دقیق اتصال پیچی شکل ۱۶-۵۵ / مثال ۱۶-۲۶ (مقطع مهاربند با درز ۳۵mm پس از لبه گاست، 4L و 2PL پل‌زده روی درز،
 *      تمامی پیچ‌ها ۱۰۰٪ داخل گاست و بال مهاربند + ورق سپری T-Plate تراز در وجه ستون)
 *   4. هندسه دقیق اتصال فلنجی شکل ۱۶-۵۷ (ختم دقیق گاست در پشت ورق انتهایی اول بدون عبور از فلنج + لچکی‌های متعامد بدون برخورد با پیچ)
 *   5. ارتفاع صحیح ستون در اتصال به جان (شکل ۱۵-۱۱۳) تا سخت‌کننده‌های عرضی کاملاً داخل ستون قرار گیرند
 *   6. جهت صحیح مخروط پخش ۳۰° ویتمور (رو به داخل ورق گاست) + خاموش بودن پیش‌فرض خطوط راهنما برای نمای تمیز 3D
 */

window.Bracing3D = (() => {
  let _mats = null;
  // پیش‌فرض تمیز (بدون خطوط خط‌چین مزاحم؛ با تیک بالای نمایشگر هر زمان قابل نمایش است)
  const _opts = { show2t: false, showWhitmore: false, showWP: false };

  function setOverlays(o) {
    if (!o) return;
    if (typeof o.show2t === 'boolean') _opts.show2t = o.show2t;
    if (typeof o.showWhitmore === 'boolean') _opts.showWhitmore = o.showWhitmore;
    if (typeof o.showWP === 'boolean') _opts.showWP = o.showWP;
  }
  function getOverlays() { return { ..._opts }; }

  function _M() {
    if (_mats || typeof window.THREE === 'undefined') return _mats;
    _mats = {
      colSteel:    new THREE.MeshStandardMaterial({ color: 0x475569, metalness: 0.62, roughness: 0.36 }),
      beamSteel:   new THREE.MeshStandardMaterial({ color: 0x0284c7, metalness: 0.56, roughness: 0.34 }),
      braceSteel:  new THREE.MeshStandardMaterial({ color: 0x0ea5e9, metalness: 0.54, roughness: 0.34 }),
      braceComp:   new THREE.MeshStandardMaterial({ color: 0x6366f1, metalness: 0.52, roughness: 0.36 }),
      gussetAmber: new THREE.MeshStandardMaterial({ color: 0xf59e0b, metalness: 0.48, roughness: 0.38 }),
      angleOrange: new THREE.MeshStandardMaterial({ color: 0xea580c, metalness: 0.50, roughness: 0.38 }),
      tPlateSlate: new THREE.MeshStandardMaterial({ color: 0xd97706, metalness: 0.52, roughness: 0.36 }),
      reinfSteel:  new THREE.MeshStandardMaterial({ color: 0x0d9488, metalness: 0.55, roughness: 0.35 }),
      stiffCyan:   new THREE.MeshStandardMaterial({ color: 0x0891b2, metalness: 0.54, roughness: 0.36 }),
      baseSteel:   new THREE.MeshStandardMaterial({ color: 0x64748b, metalness: 0.60, roughness: 0.40 }),
      concrete:    new THREE.MeshStandardMaterial({ color: 0x94a3b8, metalness: 0.08, roughness: 0.88, transparent: true, opacity: 0.55 }),
      boltGold:    new THREE.MeshStandardMaterial({ color: 0xfacc15, metalness: 0.84, roughness: 0.22 }),
      washerDark:  new THREE.MeshStandardMaterial({ color: 0x1e293b, metalness: 0.72, roughness: 0.30 }),
      weldRed:     new THREE.MeshStandardMaterial({ color: 0xef4444, emissive: 0x991b1b, emissiveIntensity: 0.62, roughness: 0.34 }),
      bendLine:    new THREE.LineDashedMaterial({ color: 0x22c55e, dashSize: 0.035, gapSize: 0.022 }),
      whitLine:    new THREE.LineDashedMaterial({ color: 0x38bdf8, dashSize: 0.030, gapSize: 0.020 }),
      wpLine:      new THREE.LineDashedMaterial({ color: 0xf43f5e, dashSize: 0.040, gapSize: 0.025 }),
      wpDot:       new THREE.MeshBasicMaterial({ color: 0xf43f5e }),
    };
    return _mats;
  }

  function _tag(obj, title, desc, color = '#38bdf8') {
    if (obj) obj.userData.inspect = { title, desc, color };
    return obj;
  }

  function _box(parent, w, h, d, mat, pos, edgeOpacity = 0.40) {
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

  function _convexHull2D(pts) {
    const uniq = [];
    for (const p of pts) {
      if (!uniq.some((q) => Math.hypot(q[0] - p[0], q[1] - p[1]) < 1e-4)) uniq.push([p[0], p[1]]);
    }
    if (uniq.length <= 2) return uniq;
    uniq.sort((a, b) => (a[0] !== b[0] ? a[0] - b[0] : a[1] - b[1]));
    const cross = (o, a, b) => (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]);
    const lo = [], hi = [];
    for (const p of uniq) {
      while (lo.length >= 2 && cross(lo[lo.length - 2], lo[lo.length - 1], p) <= 1e-7) lo.pop();
      lo.push(p);
    }
    for (let i = uniq.length - 1; i >= 0; i--) {
      const p = uniq[i];
      while (hi.length >= 2 && cross(hi[hi.length - 2], hi[hi.length - 1], p) <= 1e-7) hi.pop();
      hi.push(p);
    }
    lo.pop(); hi.pop();
    return lo.concat(hi);
  }

  function _polyPlate(parent, pts2d, tM, mat, zCenter = 0, tagTitle = '', tagDesc = '', tagColor = '#f59e0b') {
    if (!pts2d || pts2d.length < 3) return null;
    // اطمینان از جهت پادساعتگرد (CCW) برای نرمال‌های صحیح ExtrudeGeometry
    let area2 = 0;
    for (let i = 0; i < pts2d.length; i++) {
      const a = pts2d[i], b = pts2d[(i + 1) % pts2d.length];
      area2 += a[0] * b[1] - b[0] * a[1];
    }
    const ordered = area2 >= 0 ? pts2d : [...pts2d].reverse();
    const sh = new THREE.Shape();
    sh.moveTo(ordered[0][0], ordered[0][1]);
    for (let i = 1; i < ordered.length; i++) sh.lineTo(ordered[i][0], ordered[i][1]);
    sh.closePath();
    const geo = new THREE.ExtrudeGeometry(sh, { depth: Math.max(0.004, tM), bevelEnabled: false });
    geo.translate(0, 0, zCenter - tM * 0.5);
    const mesh = new THREE.Mesh(geo, mat);
    mesh.add(new THREE.LineSegments(
      new THREE.EdgesGeometry(geo, 16),
      new THREE.LineBasicMaterial({ color: 0x0f172a, transparent: true, opacity: 0.48 })
    ));
    if (tagTitle) _tag(mesh, tagTitle, tagDesc, tagColor);
    parent.add(mesh);
    return mesh;
  }

  function _weldBead(parent, p1, p2, awMm, mat, tagTitle = '', tagDesc = '') {
    const v1 = new THREE.Vector3(p1[0], p1[1], p1[2]);
    const v2 = new THREE.Vector3(p2[0], p2[1], p2[2]);
    const dir = new THREE.Vector3().subVectors(v2, v1);
    const len = dir.length();
    if (len < 0.004) return null;
    const r = Math.max(0.0042, Math.min(0.012, (awMm || 8) / 1000 * 0.72));
    const mesh = new THREE.Mesh(new THREE.CylinderGeometry(r, r, len, 6), mat);
    mesh.position.copy(v1).addScaledVector(dir, 0.5);
    mesh.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), dir.normalize());
    if (tagTitle) _tag(mesh, tagTitle, tagDesc || `جوش گوشه aw=${awMm}mm`, '#ef4444');
    parent.add(mesh);
    return mesh;
  }

  function _dashedLine(parent, p1, p2, mat) {
    const geo = new THREE.BufferGeometry().setFromPoints([
      new THREE.Vector3(p1[0], p1[1], p1[2]),
      new THREE.Vector3(p2[0], p2[1], p2[2]),
    ]);
    const ln = new THREE.Line(geo, mat);
    ln.computeLineDistances();
    parent.add(ln);
    return ln;
  }

  function _bolt(parent, pos, axis, dMm, gripM, M, tagTitle = '', tagDesc = '') {
    const g = new THREE.Group();
    const dM = Math.max(0.014, (dMm || 22) / 1000);
    const rS = dM * 0.48, rH = dM * 0.84, hH = dM * 0.58, rW = dM * 1.02, hW = 0.003;
    const grip = Math.max(0.020, gripM || 0.036);
    g.add(new THREE.Mesh(new THREE.CylinderGeometry(rS, rS, grip + hH * 1.9, 8), M.boltGold));
    const head = new THREE.Mesh(new THREE.CylinderGeometry(rH, rH, hH, 6), M.boltGold);
    head.position.y = grip / 2 + hW + hH / 2;
    g.add(head);
    const nut = new THREE.Mesh(new THREE.CylinderGeometry(rH, rH, hH * 1.08, 6), M.boltGold);
    nut.position.y = -(grip / 2 + hW + hH * 0.54);
    g.add(nut);
    const w1 = new THREE.Mesh(new THREE.CylinderGeometry(rW, rW, hW, 10), M.washerDark);
    w1.position.y = grip / 2 + hW / 2;
    g.add(w1);
    const w2 = new THREE.Mesh(new THREE.CylinderGeometry(rW, rW, hW, 10), M.washerDark);
    w2.position.y = -(grip / 2 + hW / 2);
    g.add(w2);
    if (axis === 'z') g.rotation.x = Math.PI / 2;
    else if (axis === 'x') g.rotation.z = -Math.PI / 2;
    g.position.set(pos[0], pos[1], pos[2]);
    if (tagTitle) _tag(g, tagTitle, tagDesc, '#facc15');
    parent.add(g);
    return g;
  }

  function _buildISection(parent, len, d, bf, tf, tw, mat, axis = 'y', pos = [0, 0, 0], tagT = '', tagD = '', tagC = '#64748b') {
    const g = new THREE.Group();
    const hw = Math.max(0.02, d - 2 * tf);
    if (axis === 'y') {
      _box(g, tf, len, bf, mat, [-d / 2 + tf / 2, 0, 0]);
      _box(g, tf, len, bf, mat, [d / 2 - tf / 2, 0, 0]);
      _box(g, hw, len, tw, mat, [0, 0, 0]);
    } else if (axis === 'x') {
      _box(g, len, tf, bf, mat, [0, d / 2 - tf / 2, 0]);
      _box(g, len, tf, bf, mat, [0, -d / 2 + tf / 2, 0]);
      _box(g, len, hw, tw, mat, [0, 0, 0]);
    } else {
      _box(g, bf, tf, len, mat, [0, d / 2 - tf / 2, 0]);
      _box(g, bf, tf, len, mat, [0, -d / 2 + tf / 2, 0]);
      _box(g, tw, hw, len, mat, [0, 0, 0]);
    }
    g.position.set(pos[0], pos[1], pos[2]);
    if (tagT) _tag(g, tagT, tagD, tagC);
    parent.add(g);
    return g;
  }

  function _buildBraceSegment(parent, xStart, len, mat, isBox, isDouble, dBr, bfBr, tfBr, twBr, tgM, slotLen = 0) {
    const g = new THREE.Group();
    const xc = xStart + len / 2;
    const sl = Math.max(0, Math.min(len - 0.05, slotLen || 0));
    const slotHalf = Math.max(0.008, tgM * 0.5 + 0.002);

    if (isBox) {
      const hw = Math.max(0.02, dBr - 2 * tfBr);
      // دیواره‌های جانبی کامل
      _box(g, len, hw, twBr, mat, [xc, 0, bfBr / 2 - twBr / 2]);
      _box(g, len, hw, twBr, mat, [xc, 0, -bfBr / 2 + twBr / 2]);
      if (sl > 0.04) {
        // شکاف واقعی روی وجه بالا و پایین باکس در ناحیه همپوشانی [xStart, xStart+sl] برای عبور تمیز ورق گاست (شکل ۱۵-۲۱ مقطع A-A)
        const stripW = Math.max(0.012, (bfBr - 2 * slotHalf) * 0.5);
        const zStrip = slotHalf + stripW * 0.5;
        for (const sy of [-1, 1]) {
          const yf = sy * (dBr / 2 - tfBr / 2);
          _box(g, sl, tfBr, stripW, mat, [xStart + sl * 0.5, yf, zStrip]);
          _box(g, sl, tfBr, stripW, mat, [xStart + sl * 0.5, yf, -zStrip]);
          // ادامه وجه سالم باکس پس از شکاف
          const remL = Math.max(0.05, len - sl);
          _box(g, remL, tfBr, bfBr, mat, [xStart + sl + remL * 0.5, yf, 0]);
        }
      } else {
        _box(g, len, tfBr, bfBr, mat, [xc, dBr / 2 - tfBr / 2, 0]);
        _box(g, len, tfBr, bfBr, mat, [xc, -dBr / 2 + tfBr / 2, 0]);
      }
    } else if (isDouble) {
      // دو ناودانی 2UNP پشت‌به‌پشت دوطرف ورق گاست (شکل ۱۵-۱۰۸ و ۱۵-۲۲)
      const gap = Math.max(0.012, tgM + 0.002);
      const legZ = Math.max(0.052, bfBr * 0.42);
      for (const sgn of [-1, 1]) {
        const zWeb = sgn * (gap / 2 + twBr / 2);
        _box(g, len, dBr, twBr, mat, [xc, 0, zWeb]);
        _box(g, len, tfBr, legZ, mat, [xc, dBr / 2 - tfBr / 2, sgn * (gap / 2 + legZ / 2)]);
        _box(g, len, tfBr, legZ, mat, [xc, -dBr / 2 + tfBr / 2, sgn * (gap / 2 + legZ / 2)]);
      }
    } else {
      const hw = Math.max(0.02, dBr - 2 * tfBr);
      if (sl > 0.04) {
        // مقطع I/H جوشی واقعی: بال‌ها در ناحیه [xStart, xStart+sl] شکاف خورده‌اند و جان از xStart+sl+0.02 شروع می‌شود (صفر تداخل با گاست!)
        const stripW = Math.max(0.016, (bfBr - 2 * slotHalf) * 0.5);
        const zStrip = slotHalf + stripW * 0.5;
        const remL = Math.max(0.05, len - sl);
        for (const sy of [-1, 1]) {
          const yf = sy * (dBr / 2 - tfBr / 2);
          _box(g, sl, tfBr, stripW, mat, [xStart + sl * 0.5, yf, zStrip]);
          _box(g, sl, tfBr, stripW, mat, [xStart + sl * 0.5, yf, -zStrip]);
          _box(g, remL, tfBr, bfBr, mat, [xStart + sl + remL * 0.5, yf, 0]);
        }
        const webCut = sl + 0.020;
        const webRem = Math.max(0.05, len - webCut);
        _box(g, webRem, hw, twBr, mat, [xStart + webCut + webRem * 0.5, 0, 0]);
      } else {
        _box(g, len, tfBr, bfBr, mat, [xc, dBr / 2 - tfBr / 2, 0]);
        _box(g, len, tfBr, bfBr, mat, [xc, -dBr / 2 + tfBr / 2, 0]);
        _box(g, len, hw, twBr, mat, [xc, 0, 0]);
      }
    }
    parent.add(g);
    return g;
  }

  function _finalize(root, labels, mult = 1.48) {
    const box = new THREE.Box3().setFromObject(root);
    const center = box.getCenter(new THREE.Vector3());
    const size = box.getSize(new THREE.Vector3());
    root.position.sub(center);
    for (const lb of labels) {
      lb.pos = [lb.pos[0] - center.x, lb.pos[1] - center.y, lb.pos[2] - center.z];
    }
    return { root, labels, radius: Math.max(0.85, Math.max(size.x, size.y, size.z) * mult) };
  }

  function _guessBraceGeom(g) {
    const nm = String(g.brace_section || 'BOX200x10').toUpperCase();
    const isBox = /BOX|HSS|PIPE|CFT|TUBE/.test(nm);
    const isDouble = /^2(UNP|UPN|L|C|IPE)/.test(nm);
    let dMm = 200, bfMm = 200, tfMm = 12, twMm = 10;
    const nums = nm.match(/\d+(\.\d+)?/g);
    if (nums && nums.length) {
      let n0 = parseFloat(nums[0]);
      if (isDouble && nums.length > 1 && n0 === 2) n0 = parseFloat(nums[1]);
      if (n0 >= 10 && n0 <= 85) dMm = n0 * 10;
      else if (n0 >= 80 && n0 <= 900) dMm = n0;
      bfMm = isBox ? dMm : (nm.includes('IPB') || nm.includes('HEB') ? dMm : Math.max(100, dMm * 0.60));
      if (nums.length >= 2) {
        const last = parseFloat(nums[nums.length - 1]);
        if (last >= 0.6 && last <= 4.0) { tfMm = last * 10; twMm = last * 10; }
        else if (last >= 5 && last <= 50) { tfMm = last; twMm = Math.max(6, last * 0.7); }
      }
    }
    return {
      isBox, isDouble,
      d: Math.max(0.12, Math.min(0.45, dMm / 1000)),
      bf: Math.max(0.10, Math.min(0.40, bfMm / 1000)),
      tf: Math.max(0.008, Math.min(0.030, tfMm / 1000)),
      tw: Math.max(0.006, Math.min(0.024, twMm / 1000)),
    };
  }

  // ==========================================================================
  // ۱. سازنده ۳بعدی ورق گاست (گوشه جوشی/پیچی، شورون، پای ستون، جان ستون، فقط ستون، فلنجی ۱۶-۵۷)
  // ==========================================================================
  function _buildGusset3D(data) {
    const M = _M();
    const root = new THREE.Group();
    const labels = [];
    const g = data.design_result || data;
    const ufm = g.ufm || {};
    const topo = String(g.topology_kind || 'CORNER').toUpperCase();
    const style = String(g.detail_style || data.detail_style || 'AUTO').toUpperCase();
    const isBolted = String(g.conn_method || 'WELDED').toUpperCase() !== 'WELDED';
    const isEndPlate57 = (style === 'END_PLATE_16_57');
    const isBase109b = (style === 'BASE_PLATE_15_109B');
    const isColWeb113 = (style === 'COL_WEB_15_113');
    const isColOnly112 = (topo === 'COL_ONLY' || style === 'COL_ONLY_15_112');
    const isChevron = (topo === 'CHEVRON' || style === 'CHEVRON');
    const isForce2Unp = (style === 'DOUBLE_2UNP');

    const tg = Math.max(0.010, (g.gusset_thickness_mm || 20) / 1000);
    const Lb = Math.max(0.34, (g.L_beam_mm || 620) / 1000);
    const Lc = isChevron ? 0 : Math.max(0.32, (g.L_col_mm || 480) / 1000);
    const Lconn = Math.max(0.22, Math.min(0.85, (g.weld_length_mm || 380) / 1000));
    const cl2t = Math.max(0.020, (g.hinge_clearance_2t_mm || (2 * tg * 1000)) / 1000);
    const thDeg = Math.max(22, Math.min(68, Number(g.theta_from_vert_deg || 45)));
    const thRad = thDeg * Math.PI / 180;
    const bg = _guessBraceGeom(g);
    if (isForce2Unp) { bg.isBox = false; bg.isDouble = true; }

    const dc = Math.max(0.30, Math.min(0.75, ((ufm.ec_mm || 180) * 2) / 1000));
    const db = Math.max(0.28, Math.min(0.70, ((ufm.eb_mm || 200) * 2) / 1000));
    const bfc = Math.max(0.28, dc * 0.85), tfc = 0.022, twc = 0.014;
    const bfb = Math.max(0.18, db * 0.55), tfb = 0.018, twb = 0.012;
    const awB = g.aw_beam_mm || 10, awC = g.aw_col_mm || 10, awBr = g.weld_aw_mm || 8;
    const dBolt = g.bolt_d_mm || 22;

    // ── حالت الف: گاست شورون ۷/۸ (شکل ۱۵-۱۱۵) ──
    if (isChevron) {
      const beamL = Math.max(Lb + 1.4, 2.6);
      _buildISection(root, beamL, db, bfb, tfb, twb, M.beamSteel, 'x', [0, db / 2, 0],
        'تیر شورون', `d=${Math.round(db * 1000)}mm | Hub=${ufm.Hub_kN || 0}kN, Vub=${ufm.Vub_kN || 0}kN`, '#38bdf8');
      for (const sx of [-Lb * 0.35, 0, Lb * 0.35]) {
        for (const sz of [-1, 1]) {
          _box(root, 0.014, db - 2 * tfb, (bfb - twb) * 0.45, M.stiffCyan,
            [sx, db / 2, sz * (twb / 2 + (bfb - twb) * 0.225)]);
        }
      }
      const hG = Math.max(0.42, Lconn * Math.cos(thRad) + cl2t + 0.16);
      const topHalf = Lb * 0.5;
      const botHalf = Math.max(0.22, topHalf - hG * 0.35);
      _polyPlate(root, [[-topHalf, 0], [topHalf, 0], [botHalf, -hG], [-botHalf, -hG]], tg, M.gussetAmber, 0,
        `ورق گاست شورون PL${g.gusset_thickness_mm}mm (${g.plate_steel || 'ST37'})`,
        `L_beam=${Math.round(Lb * 1000)}mm | t=${g.gusset_thickness_mm}mm | جوش aw=${awB}mm`, '#f59e0b');
      for (const sz of [-1, 1]) {
        _weldBead(root, [-topHalf, -0.003, sz * (tg / 2 + 0.004)], [topHalf, -0.003, sz * (tg / 2 + 0.004)], awB, M.weldRed,
          'جوش گاست به تیر', `2×L=${Math.round(Lb * 1000)}mm, aw=${awB}mm`);
      }
      for (const sgn of [-1, 1]) {
        const grpB = new THREE.Group();
        const dirX = sgn * Math.sin(thRad), dirY = -Math.cos(thRad);
        const startD = Math.max(0.14, hG * 0.25) + cl2t;
        const brLen = Lconn + 0.72;
        const matBr = sgn < 0 ? M.braceSteel : M.braceComp;
        _buildBraceSegment(grpB, 0, brLen, matBr, bg.isBox, bg.isDouble, bg.d, bg.bf, bg.tf, bg.tw, tg);
        _tag(grpB, `مهاربند ${sgn < 0 ? 'کششی (T)' : 'فشاری (0.3C)'} — ${g.brace_section}`,
          `${sgn < 0 ? 'T=' + g.t_demand_kN : 'C=' + g.c_demand_kN} kN | θ=${thDeg}°`, sgn < 0 ? '#38bdf8' : '#818cf8');
        if (!isBolted) {
          for (const sy of [-bg.d * 0.45, bg.d * 0.45]) {
            for (const sz of [-1, 1]) {
              _weldBead(grpB, [0.01, sy, sz * (tg / 2 + 0.004)], [Lconn, sy, sz * (tg / 2 + 0.004)], awBr, M.weldRed);
            }
          }
        } else {
          const nR = Math.max(3, Math.min(6, g.flange_bolt_rows || 4));
          const pitch = (Lconn - 0.08) / Math.max(1, nR - 1);
          for (let r = 0; r < nR; r++) {
            for (const sy of [-bg.d * 0.28, bg.d * 0.28]) {
              _bolt(grpB, [0.04 + r * pitch, sy, 0], 'z', dBolt, tg + bg.tw * 2 + 0.014, M);
            }
          }
        }
        grpB.position.set(dirX * startD, dirY * startD, 0);
        grpB.rotation.z = Math.atan2(dirY, dirX);
        root.add(grpB);
      }
      if (_opts.showWP) {
        const dot = new THREE.Mesh(new THREE.SphereGeometry(0.022, 12, 12), M.wpDot);
        dot.position.set(0, 0, tg / 2 + 0.01);
        root.add(dot);
      }
      if (_opts.show2t) {
        _dashedLine(root, [-botHalf * 1.05, -hG * 0.35, tg / 2 + 0.008], [botHalf * 1.05, -hG * 0.35, tg / 2 + 0.008], M.bendLine);
      }
      labels.push(
        { pos: [0, db + 0.14, 0], text: `گاست شورون | PL${g.gusset_thickness_mm}mm × L=${Math.round(Lb * 1000)}mm`, color: '#f59e0b' },
        { pos: [-topHalf * 0.72, -hG - 0.20, 0], text: `T = ${g.t_demand_kN} kN`, color: '#38bdf8' },
        { pos: [topHalf * 0.72, -hG - 0.20, 0], text: `C = ${g.c_demand_kN} kN`, color: '#818cf8' }
      );
      return _finalize(root, labels, 1.42);
    }

    // ── حالت ب: گوشه، پای ستون (۱۵-۱۰۹ب)، جان ستون (۱۵-۱۱۳) و فقط ستون (۱۵-۱۱۲) ──
    const dirYSign = (isBase109b || isColOnly112) ? 1 : -1;
    const xColFace = dc / 2;
    const yBeamBot = isBase109b ? 0.0 : -db / 2;

    // ارتفاع دقیق ستون به گونه ای که همیشه حداقل 550mm بالاتر و پایین تر از گاست و سخت کننده ها امتداد یابد!
    let yColTop, yColBot;
    if (isBase109b) {
      yColBot = 0.0;
      yColTop = Math.max(Lc + 0.95, 1.9);
    } else if (isColOnly112) {
      yColTop = Lc * 0.5 + 0.75;
      yColBot = -(Lc * 0.5 + 0.75);
    } else {
      yColTop = db / 2 + 0.65;
      yColBot = -(db / 2 + Lc + 0.55);
    }
    const colH = yColTop - yColBot;
    const yColMid = 0.5 * (yColTop + yColBot);
    const beamL = Math.max(Lb + 0.95, 1.65);

    if (isColWeb113) {
      const gCol = new THREE.Group();
      _box(gCol, dc, colH, tfc, M.colSteel, [0, yColMid, bfc / 2 - tfc / 2]);
      _box(gCol, dc, colH, tfc, M.colSteel, [0, yColMid, -bfc / 2 + tfc / 2]);
      _box(gCol, twc, colH, bfc - 2 * tfc, M.colSteel, [0, yColMid, 0]);
      // ۳ سخت‌کننده عرضی دوقسمتی دوطرف جان ستون (تراز بالای تیر، تراز بالای گاست و کاملاً زیر لبه پایینی گاست — بدون هیچ برخوردی با ورق گاست!)
      const stW = Math.max(0.05, (dc - twc) * 0.5 - 0.008);
      const stD = Math.max(0.06, bfc - 2 * tfc - 0.004);
      const tSt = 0.014;
      const yStLevels = [db / 2 - tSt * 0.5, -db / 2 + tSt * 0.5, -db / 2 - Lc - tSt * 0.5 - 0.002];
      for (const ySt of yStLevels) {
        for (const sx of [-1, 1]) {
          const stM = _box(gCol, stW, tSt, stD, M.stiffCyan, [sx * (twc * 0.5 + stW * 0.5), ySt, 0]);
          _tag(stM, 'سخت‌کننده عرضی داخل جان ستون (شکل ۱۵-۱۱۳)', 'متصل به جان و هر دو بال ستون بدون تداخل با ورق گاست', '#0891b2');
        }
      }
      _tag(gCol, 'ستون (اتصال به جان — شکل ۱۵-۱۱۳)', 'دارای سخت‌کننده‌های عرضی متصل به جان و بال ستون', '#94a3b8');
      root.add(gCol);
    } else {
      _buildISection(root, colH, dc, bfc, tfc, twc, M.colSteel, 'y', [0, yColMid, 0],
        'ستون قاب مهاربندی', `d=${Math.round(dc * 1000)}mm | Huc=${ufm.Huc_kN || 0}, Vuc=${ufm.Vuc_kN || 0} kN`, '#94a3b8');
      if (!isBase109b && !isColOnly112) {
        for (const yCp of [db / 2 - tfb / 2, -db / 2 + tfb / 2]) {
          for (const sz of [-1, 1]) {
            _box(root, dc - 2 * tfc, 0.015, (bfc - twc) * 0.46, M.stiffCyan, [0, yCp, sz * (twc / 2 + (bfc - twc) * 0.23)]);
          }
        }
      }
    }

    // تیر یا ورق کف ستون
    if (isBase109b) {
      const bpW = dc + Lb * 1.25;
      _box(root, bpW, 0.036, bfc + 0.24, M.baseSteel, [Lb * 0.45, -0.018, 0]);
      _box(root, bpW + 0.35, 0.24, bfc + 0.50, M.concrete, [Lb * 0.45, -0.156, 0], 0.15);
      for (const sx of [-dc * 0.42, dc * 0.42, xColFace + Lb * 0.82]) {
        for (const sz of [-(bfc * 0.44 + 0.05), bfc * 0.44 + 0.05]) {
          _bolt(root, [sx, 0.02, sz], 'y', 24, 0.055, M, 'میل‌مهار کف‌ستون');
        }
      }
    } else if (!isColOnly112) {
      const xBmFace = isColWeb113 ? (twc * 0.5) : xColFace;
      const tSupp = isColWeb113 ? twc : tfc;
      _buildISection(root, beamL, db, bfb, tfb, twb, M.beamSteel, 'x', [xBmFace + 0.015 + beamL / 2, 0, 0],
        'تیر قاب مهاربندی', `d=${Math.round(db * 1000)}mm | Hub=${ufm.Hub_kN || 0}, Vub=${ufm.Vub_kN || 0} kN`, '#38bdf8');
      const hClip = Math.max(0.18, db * 0.72);
      for (const sz of [-1, 1]) {
        _box(root, 0.12, hClip, 0.014, M.angleOrange, [xBmFace + 0.06, 0, sz * (twb / 2 + 0.008)]);
        _box(root, 0.014, hClip, 0.092, M.angleOrange, [xBmFace + 0.008, 0, sz * (twb / 2 + 0.050)]);
      }
      for (let r = 0; r < 5; r++) {
        const yB = (r - 2) * (hClip / 5.2);
        for (const sz of [-1, 1]) {
          _bolt(root, [xBmFace - (tSupp - 0.014) * 0.5, yB, sz * (twb / 2 + 0.060)], 'x', dBolt, tSupp + 0.016, M,
            'پیچ اتصال تیر به ستون', `R'u=${ufm.R_beam_col_kN || 0} kN, N'u=${ufm.N_beam_col_kN || 0} kN`);
        }
      }
    }

    // بررسی نوع اتصال وجه ستون برای تعیین محل دقیق شروع لبه چپ گاست (xG0)
    const gColMethod = String(g.gusset_to_col_method || 'WELDED').toUpperCase();
    const isColTPlate = (!isBase109b && !isColOnly112 && !isColWeb113 && gColMethod === 'BOLTED_T_PLATE');
    const tColPl = Math.max(0.014, Math.min(0.035, (g.col_t_plate_mm || 20) / 1000));
    const xColSurface = isColWeb113 ? (twc / 2) : xColFace;
    const xG0 = isColTPlate ? (xColSurface + tColPl) : xColSurface;
    const yG0 = isBase109b ? 0.0 : (isColOnly112 ? 0.0 : yBeamBot);

    // بردار واحد محور مهاربند و بردار عمود بر آن
    const ux = Math.sin(thRad), uy = dirYSign * Math.cos(thRad);
    // برای dirYSign < 0: nx = +cos(th) > 0, ny = +sin(th) > 0 (سمت بال تیر!)
    // برای dirYSign > 0: nx = -cos(th) < 0, ny = +sin(th) > 0 (سمت ستون!)
    const nx = -uy, ny = ux;
    const wp = [0, 0];

    // تعیین پارامترهای هندسی مهاربند و گاست به تفکیک نوع اتصال (جوشی / پیچی I-H / پیچی Box / فلنجی 16-57)
    const isBoltedIH = isBolted && !isEndPlate57 && !bg.isBox && !bg.isDouble;
    const angLeg = 0.11, angT = 0.012;
    const L_gus_embed = isEndPlate57 ? 0.0 : Lconn;
    const halfWGus = isEndPlate57
      ? (bg.d * 0.5 + 0.05)
      : (isBoltedIH ? (bg.d * 0.5 + angLeg + 0.025) : (bg.d * 0.5 + 0.055));

    // محاسبه دقیق خط آزاد خمش 2t + پوشش محدب کامل (Convex Hull) برای تضمین ۱۰۰٪ قرارگیری تمام پیچ‌ها داخل گاست بدون نفوذ به ستون/تیر
    let gusPts, tBend, tStartBr, tTip;
    const tClrCol = (xG0 + 0.018 + Math.abs(nx) * halfWGus - wp[0]) / Math.max(0.12, ux);
    if (isColOnly112) {
      const aH = Math.max(0.24, Lc * 0.5);
      tBend = (xG0 - wp[0]) * ux + 0.08;
      tStartBr = Math.max(tBend + cl2t, tClrCol);
      tTip = isEndPlate57 ? tStartBr : (tStartBr + L_gus_embed + 0.05);
      const rawPts = [
        [xG0, yG0 + aH], [xG0, yG0 - aH],
        [wp[0] + ux * tStartBr + nx * halfWGus, wp[1] + uy * tStartBr + ny * halfWGus],
        [wp[0] + ux * tStartBr - nx * halfWGus, wp[1] + uy * tStartBr - ny * halfWGus],
      ];
      if (!isEndPlate57) {
        rawPts.push(
          [wp[0] + ux * tTip + nx * halfWGus, wp[1] + uy * tTip + ny * halfWGus],
          [wp[0] + ux * tTip - nx * halfWGus, wp[1] + uy * tTip - ny * halfWGus]
        );
      }
      gusPts = _convexHull2D(rawPts);
    } else {
      const xEndBm = xG0 + Lb;
      const yEndCol = yG0 + dirYSign * Lc;
      const tP1 = (xEndBm - wp[0]) * ux + (yG0 - wp[1]) * uy;
      const tP2 = (xG0 - wp[0]) * ux + (yEndCol - wp[1]) * uy;
      tBend = Math.max(tP1, tP2);
      const tClrBm = (dirYSign < 0)
        ? ((wp[1] - (yG0 - 0.018) + Math.abs(ny) * halfWGus) / Math.max(0.12, Math.abs(uy)))
        : (((yG0 + 0.018) - wp[1] + Math.abs(ny) * halfWGus) / Math.max(0.12, Math.abs(uy)));
      tStartBr = Math.max(tBend + cl2t, tClrCol, tClrBm);
      tTip = isEndPlate57 ? tStartBr : (tStartBr + L_gus_embed + 0.05);
      const rawPts = [
        [xG0, yG0], [xEndBm, yG0], [xG0, yEndCol],
        [wp[0] + ux * tStartBr + nx * halfWGus, wp[1] + uy * tStartBr + ny * halfWGus],
        [wp[0] + ux * tStartBr - nx * halfWGus, wp[1] + uy * tStartBr - ny * halfWGus],
      ];
      if (!isEndPlate57) {
        rawPts.push(
          [wp[0] + ux * tTip + nx * halfWGus, wp[1] + uy * tTip + ny * halfWGus],
          [wp[0] + ux * tTip - nx * halfWGus, wp[1] + uy * tTip - ny * halfWGus]
        );
      }
      gusPts = _convexHull2D(rawPts);
    }

    _polyPlate(root, gusPts, tg, M.gussetAmber, 0,
      `ورق گاست PL${g.gusset_thickness_mm}mm (${g.plate_steel || 'ST37'})`,
      `L_beam=${Math.round(Lb * 1000)}mm × L_col=${Math.round(Lc * 1000)}mm | Whitmore=${Math.round(g.whitmore_width_mm || 0)}mm | 2t=${Math.round(cl2t * 1000)}mm`, '#f59e0b');

    if (isBase109b) {
      // سخت‌کننده اختیاری لبه گاست پای ستون تا نزدیکی خط 2t (شکل ۱۵-۱۰۹ ب)
      _box(root, Lb * 0.42, 0.012, 0.09, M.stiffCyan, [xG0 + Lb * 0.72, 0.08, 0]);
    }

    // جوش وجه تیر (در صورت وجود تیر)
    if (!isColOnly112) {
      for (const sz of [-1, 1]) {
        _weldBead(root, [xG0 + 0.015, yG0 + dirYSign * 0.004, sz * (tg / 2 + 0.004)],
          [xG0 + Lb, yG0 + dirYSign * 0.004, sz * (tg / 2 + 0.004)], awB, M.weldRed,
          'جوش گاست به تیر', `2×L=${Math.round(Lb * 1000)}mm, aw=${awB}mm (${g.electrode_grade || 'E70'})`);
      }
    }

    // اتصال وجه ستون (جوشی / ورق سپری T-Plate / نبشی دوبل 2L)
    if (gColMethod === 'WELDED' || isBase109b || isColOnly112 || isColWeb113) {
      const y1c = isColOnly112 ? (yG0 - Lc * 0.5) : (yG0 + dirYSign * 0.015);
      const y2c = isColOnly112 ? (yG0 + Lc * 0.5) : (yG0 + dirYSign * Lc);
      for (const sz of [-1, 1]) {
        _weldBead(root, [xG0 + 0.004, y1c, sz * (tg / 2 + 0.004)], [xG0 + 0.004, y2c, sz * (tg / 2 + 0.004)], awC, M.weldRed,
          'جوش گاست به ستون (UFM)', `2×L=${Math.round(Lc * 1000)}mm, aw=${awC}mm`);
      }
    } else {
      const yMidC = yG0 + dirYSign * (Lc * 0.5);
      const nRowC = Math.max(3, Math.min(10, g.col_bolt_rows || 7));
      const wTp = Math.min(0.24, Math.max(0.18, bfc - 0.025));
      if (isColTPlate) {
        const tp = _box(root, tColPl, Lc, wTp, M.tPlateSlate, [xColSurface + tColPl / 2, yMidC, 0]);
        _tag(tp, `ورق سپری ستون T-PL${Math.round(tColPl * 1000)}`, `L=${Math.round(Lc * 1000)}mm × B=${Math.round(wTp * 1000)}mm | ${g.col_conn_spec || ''}`, '#d97706');
        for (const sz of [-1, 1]) {
          _weldBead(root, [xG0 + 0.004, yG0 + dirYSign * 0.015, sz * (tg / 2 + 0.004)],
            [xG0 + 0.004, yG0 + dirYSign * (Lc - 0.015), sz * (tg / 2 + 0.004)], awC || 10, M.weldRed, 'جوش گاست به ورق سپری');
        }
      } else {
        const legC = Math.min(0.10, (wTp - tg) * 0.48);
        for (const sz of [-1, 1]) {
          _box(root, legC, Lc, tColPl, M.angleOrange, [xColSurface + legC / 2, yMidC, sz * (tg / 2 + tColPl / 2)]);
          _box(root, tColPl, Lc, legC, M.angleOrange, [xColSurface + tColPl / 2, yMidC, sz * (tg / 2 + legC / 2)]);
        }
      }
      const pC = (Lc - 0.09) / Math.max(1, nRowC - 1);
      const zBoltC = Math.min(wTp * 0.34, tg / 2 + 0.062);
      const xBoltC = xColSurface + (tColPl - tfc) * 0.5;
      for (let r = 0; r < nRowC; r++) {
        const yB = yG0 + dirYSign * (0.045 + r * pC);
        for (const sz of [-1, 1]) {
          _bolt(root, [xBoltC, yB, sz * zBoltC], 'x', dBolt, tfc + tColPl + 0.006, M,
            `پیچ گاست به ستون (${g.col_conn_spec || ''})`, `Huc=${ufm.Huc_kN || 0}kN, Vuc=${ufm.Vuc_kN || 0}kN`);
        }
      }
    }

    // ── عضو مهاربند و جزئیات اتصال آن به ورق گاست (در دستگاه محلی grpBrace: x=0 در tStartBr) ──
    const grpBrace = new THREE.Group();
    const brExtra = 0.72;

    if (isEndPlate57) {
      // دیتیل دقیق شکل ۱۶-۵۷: گاست در x=0 ختم می‌شود -> ورق انتهایی ۱ در [0, tEp] -> ورق انتهایی ۲ در [tEp, 2tEp] -> مهاربند از 2tEp
      const tEp = Math.max(0.018, Math.min(0.030, tg));
      const epH = bg.d + 0.16;
      const epW = bg.bf + 0.14;
      const ep1 = _box(grpBrace, tEp, epH, epW, M.tPlateSlate, [tEp * 0.5, 0, 0]);
      const ep2 = _box(grpBrace, tEp, epH, epW, M.tPlateSlate, [tEp * 1.5, 0, 0]);
      _tag(ep1, 'ورق انتهایی سمت گاست (شکل ۱۶-۵۷)', `PL${Math.round(tEp * 1000)}×${Math.round(epH * 1000)}×${Math.round(epW * 1000)}mm`, '#d97706');
      _tag(ep2, 'ورق انتهایی سمت مهاربند (شکل ۱۶-۵۷)', `اتصال فلنجی پیچی — ${g.brace_section}`, '#d97706');
      // دو لچکی متعامد روی ورق گاست در محور میانی (y=0، بدون هیچ برخوردی با پیچ‌های بیرونی!)
      const ribL = 0.15, ribZ = Math.max(0.045, epW * 0.44 - tg * 0.5);
      for (const sz of [-1, 1]) {
        const rib = _box(grpBrace, ribL, 0.012, ribZ, M.stiffCyan, [-ribL * 0.5, 0, sz * (tg * 0.5 + ribZ * 0.5)]);
        _tag(rib, 'لچکی تقویتی ورق انتهایی (شکل ۱۶-۵۷)', 'جوش به ورق گاست و پشت ورق انتهایی', '#0891b2');
      }
      // جوش اتصال گاست به ورق انتهایی ۱
      for (const sz of [-1, 1]) {
        _weldBead(grpBrace, [-0.004, -bg.d * 0.48, sz * (tg / 2 + 0.004)], [-0.004, bg.d * 0.48, sz * (tg / 2 + 0.004)], awBr, M.weldRed);
      }
      // عضو مهاربند از پشت ورق انتهایی ۲ شروع می‌شود
      _buildBraceSegment(grpBrace, tEp * 2.0, Lconn + brExtra, M.braceSteel, bg.isBox, bg.isDouble, bg.d, bg.bf, bg.tf, bg.tw, tg);
      // ۶ پیچ کششی-فشاری کاملاً در خارج از مقطع مهاربند و خارج از لچکی میانی
      const yBoltE = bg.d * 0.5 + 0.045;
      const zBoltE = epW * 0.34;
      for (const sy of [-yBoltE, yBoltE]) {
        for (const sz of [-zBoltE, 0, zBoltE]) {
          _bolt(grpBrace, [tEp, sy, sz], 'x', dBolt, 2 * tEp + 0.006, M, 'پیچ اتصال فلنجی (شکل ۱۶-۵۷)', `${g.bolt_name || 'M22'}-${g.bolt_grade || '10.9'}`);
        }
      }
    } else if (!isBolted) {
      // اتصال جوشی واقعی و شفاف (صفر تداخل!):
      //   • باکس (BOX): شکاف واقعی در وجوه بالا و پایین به طول Lconn + ۴ خط جوش بیرونی روی لبه‌های شکاف (شکل ۱۵-۲۱ مقطع A-A)
      //   • دوبل ناودانی (2UNP): دو ناودانی پشت‌به‌پشت دوطرف گاست + ۴ خط جوش طولی روی بال‌ها (شکل ۱۵-۱۰۸ / ۱۵-۲۲)
      //   • مقطع I / H: بال‌های بالا و پایین شکاف‌خورده روی گاست + ۴ خط جوش روی شکاف بال‌ها + قطع جان و ۲ ورق وصله جان (2×PL) با جوش کامل!
      const useSlot = (bg.isBox || !bg.isDouble) ? Lconn : 0;
      _buildBraceSegment(grpBrace, 0, Lconn + brExtra, M.braceSteel, bg.isBox, bg.isDouble, bg.d, bg.bf, bg.tf, bg.tw, tg, useSlot);

      // ۴ خط جوش طولی کاملاً نمایان روی سطح بیرونی محل تلاقی مهاربند و ورق گاست
      const yWeld = bg.isDouble ? (bg.d * 0.5 - 0.004) : (bg.d * 0.5 + 0.003);
      for (const sy of [-yWeld, yWeld]) {
        for (const sz of [-1, 1]) {
          _weldBead(grpBrace, [0.008, sy, sz * (tg * 0.5 + 0.005)], [Lconn, sy, sz * (tg * 0.5 + 0.005)], awBr, M.weldRed,
            'جوش طولی مهاربند به گاست', `4×L=${Math.round(Lconn * 1000)}mm, aw=${awBr}mm (${g.electrode_grade || 'E70'})`);
        }
      }

      if (!bg.isBox && !bg.isDouble) {
        // مقطع I/H جوشی: ۲ ورق وصله جان (2×PL) پل‌زده از گاست به جان مقطع I/H در انتهای شکاف + جوش پیرامونی قرمز
        const hWsp = Math.max(0.10, bg.d - 2 * bg.tf - 0.025);
        const tWsp = 0.010;
        const lWsp = Math.min(0.32, Lconn * 0.72);
        const xWspMid = Lconn + 0.010;
        for (const sz of [-1, 1]) {
          const zW = sz * (tg * 0.5 + tWsp * 0.5);
          const plW = _box(grpBrace, lWsp, hWsp, tWsp, M.angleOrange, [xWspMid, 0, zW]);
          _tag(plW, 'ورق وصله جوشی جان مهاربند I/H (2×PL)', `انتقال مستقیم تنش جان به ورق گاست (L=${Math.round(lWsp * 1000)}mm)`, '#ea580c');
          for (const sy of [-hWsp * 0.5, hWsp * 0.5]) {
            _weldBead(grpBrace, [xWspMid - lWsp * 0.48, sy, zW + sz * tWsp * 0.5], [xWspMid + lWsp * 0.48, sy, zW + sz * tWsp * 0.5], 6, M.weldRed);
          }
          _weldBead(grpBrace, [xWspMid + lWsp * 0.5, -hWsp * 0.48, zW], [xWspMid + lWsp * 0.5, hWsp * 0.48, zW], 6, M.weldRed);
        }
      }

      // ورق تقویتی مقطع خالص SCBF (بند ۱۰-۳-۴-۲-۵-۲-پ) — فقط روی وجوه سالم و کاملاً مماس
      if (g.needs_net_section_reinf && bg.isBox) {
        const tRf = 0.008;
        const lRf = Lconn + 0.06;
        const hRf = bg.d * 0.54;
        for (const sz of [-1, 1]) {
          const plRf = _box(grpBrace, lRf, hRf, tRf, M.reinfSteel, [lRf * 0.5, 0, sz * (bg.bf * 0.5 + tRf * 0.5)]);
          _tag(plRf, 'ورق تقویتی مقطع خالص SCBF (شرط Ae ≥ Ag)', `${g.reinf_plate_spec || '2×PL'} — جبران کاهش سطح شکاف انتهای باکس (بند ۱۰-۳-۴-۲-۵-۲-پ)`, '#0d9488');
          for (const sy of [-hRf * 0.5, hRf * 0.5]) {
            _weldBead(grpBrace, [0.008, sy, sz * (bg.bf * 0.5 + tRf * 0.5)], [lRf - 0.008, sy, sz * (bg.bf * 0.5 + tRf * 0.5)], 5, M.weldRed);
          }
        }
      }
    } else if (isBoltedIH) {
      // دیتیل دقیق شکل ۱۶-۵۵ و نقشه مثال ۱۶-۲۶ اصغری:
      // گاست از x=0 تا x=Lconn+0.05 | درز مونتاژ 35mm | مهاربند I/H از x=Lconn+0.085 به بیرون!
      const xGusEnd = Lconn + 0.05;
      const xBrStart = xGusEnd + 0.035;
      const nR = Math.max(3, Math.min(7, g.flange_bolt_rows || 5));
      const pitch = (Lconn - 0.06) / Math.max(1, nR - 1);
      const xFirstG = 0.045;
      const xFirstB = xBrStart + 0.045;
      const angStart = 0.010;
      const angEnd = xFirstB + (nR - 1) * pitch + 0.045;
      const angL = angEnd - angStart;
      const angMid = 0.5 * (angStart + angEnd);

      // عضو مهاربند از xBrStart به بیرون (بدون تداخل با گاست!)
      _buildBraceSegment(grpBrace, xBrStart, (angEnd - xBrStart) + brExtra, M.braceSteel, false, false, bg.d, bg.bf, bg.tf, bg.tw, tg);

      // 4L نبشی دوبل بال (پل‌زده روی درز بین گاست و بال‌های مهاربند)
      for (const sy of [-1, 1]) {
        for (const sz of [-1, 1]) {
          // ساق قائم نبشی مماس روی دو طرف ورق گاست (z = ±(tg/2 + angT/2))
          const aV = _box(grpBrace, angL, angLeg, angT, M.angleOrange,
            [angMid, sy * (bg.d * 0.5 + angLeg * 0.5), sz * (tg * 0.5 + angT * 0.5)]);
          // ساق افقی نبشی مماس روی بال مهاربند (y = ±(d/2 + angT/2))
          const aH = _box(grpBrace, angL, angT, angLeg, M.angleOrange,
            [angMid, sy * (bg.d * 0.5 + angT * 0.5), sz * (tg * 0.5 + angLeg * 0.5)]);
          _tag(aV, `نبشی دوبل بال (${g.flange_angle_spec || '4L'})`, 'شکل ۱۶-۵۵ / مثال ۱۶-۲۶ اصغری', '#ea580c');
          _tag(aH, `نبشی دوبل بال (${g.flange_angle_spec || '4L'})`, 'اتصال بال مهاربند به ورق گاست', '#ea580c');
        }
        // پیچ‌های سمت گاست (محور Z — ۱۰۰٪ داخل گاست و ساق قائم 4L!)
        for (let r = 0; r < nR; r++) {
          const xbG = xFirstG + r * pitch;
          _bolt(grpBrace, [xbG, sy * (bg.d * 0.5 + angLeg * 0.56), 0], 'z', dBolt, tg + 2 * angT + 0.006, M,
            `پیچ نبشی به گاست (${g.bolt_name || 'M22'})`, 'دوبرشه روی ورق گاست');
        }
        // پیچ‌های سمت بال مهاربند (محور Y — ۱۰۰٪ داخل بال مهاربند و ساق افقی 4L!)
        for (let r = 0; r < nR; r++) {
          const xbB = xFirstB + r * pitch;
          for (const sz of [-1, 1]) {
            _bolt(grpBrace, [xbB, sy * (bg.d * 0.5 + (angT - bg.tf) * 0.5), sz * (tg * 0.5 + angLeg * 0.58)], 'y', dBolt, bg.tf + angT + 0.006, M,
              `پیچ نبشی به بال مهاربند (${g.bolt_name || 'M22'})`, 'مثال ۱۶-۲۶ گام ۲');
          }
        }
      }

      // 2PL ورق دوبل جان (پل‌زده دقیقاً روی درز بین گاست و جان مهاربند!)
      const hWpl = Math.max(0.12, bg.d - 2 * bg.tf - 0.03);
      const lWplHalf = Math.min(0.16, Lconn * 0.45);
      const wplStart = xGusEnd - lWplHalf;
      const wplEnd = xBrStart + lWplHalf;
      const wplLen = wplEnd - wplStart;
      const wplMid = 0.5 * (wplStart + wplEnd);
      for (const sz of [-1, 1]) {
        const wpPl = _box(grpBrace, wplLen, hWpl, 0.010, M.reinfSteel, [wplMid, 0, sz * (tg * 0.5 + 0.005)]);
        _tag(wpPl, `ورق دوبل جان (${g.web_plate_spec || '2PL'})`, 'انتقال نیروی جان مهاربند (مثال ۱۶-۲۶ گام ۳)', '#0d9488');
      }
      // ۲×۲ پیچ روی گاست + ۲×۲ پیچ روی جان مهاربند
      const xWCols = [xGusEnd - lWplHalf * 0.72, xGusEnd - lWplHalf * 0.28, xBrStart + lWplHalf * 0.28, xBrStart + lWplHalf * 0.72];
      for (const xw of xWCols) {
        for (const sy of [-hWpl * 0.26, hWpl * 0.26]) {
          _bolt(grpBrace, [xw, sy, 0], 'z', dBolt, tg + 0.024, M, `پیچ ورق دوبل جان (${g.web_plate_spec || '2PL'})`);
        }
      }
    } else {
      // اتصال پیچی مستقیم دوبرشه (2UNP / 2L / BOX — شکل ۱۶-۵۶): همه پیچ‌ها ۱۰۰٪ داخل گاست
      _buildBraceSegment(grpBrace, 0, Lconn + brExtra, M.braceSteel, bg.isBox, bg.isDouble, bg.d, bg.bf, bg.tf, bg.tw, tg);
      const nR = Math.max(3, Math.min(8, g.flange_bolt_rows || 5));
      const pitch = (Lconn - 0.08) / Math.max(1, nR - 1);
      for (let r = 0; r < nR; r++) {
        for (const sy of [-bg.d * 0.28, bg.d * 0.28]) {
          _bolt(grpBrace, [0.045 + r * pitch, sy, 0], 'z', dBolt, tg + bg.tw * 2 + 0.014, M,
            `پیچ مهاربند به گاست (${g.bolt_name || 'M22'})`, 'شکل ۱۶-۵۶ اصغری (دوبرشه)');
        }
      }
    }

    _tag(grpBrace, `عضو مهاربند ${g.brace_section} (${g.seismic_system || 'SCBF'})`,
      `T=${g.t_demand_kN} kN | C=${g.c_demand_kN} kN | Ry=${g.ry_brace || 1.15}`, '#38bdf8');
    grpBrace.position.set(wp[0] + ux * tStartBr, wp[1] + uy * tStartBr, 0);
    grpBrace.rotation.z = Math.atan2(uy, ux);
    root.add(grpBrace);

    // ── لایه‌های مهندسی اختیاری (خاموش در حالت پیش‌فرض؛ دقیق و صحیح هنگام روشن شدن) ──
    const zOv = tg / 2 + 0.012;
    if (_opts.show2t && !isColOnly112) {
      const pB1 = [wp[0] + ux * tBend - nx * (halfWGus * 1.15), wp[1] + uy * tBend - ny * (halfWGus * 1.15), zOv];
      const pB2 = [wp[0] + ux * tBend + nx * (halfWGus * 1.15), wp[1] + uy * tBend + ny * (halfWGus * 1.15), zOv];
      _dashedLine(root, pB1, pB2, M.bendLine);
    }
    if (_opts.showWhitmore && !isEndPlate57) {
      // جهت صحیح ویتمور (شکل ۱۵-۱۱۶ و ۱۵-۱۱۷ اصغری): از انتهای بیرونی جوش/پیچ با زاویه ۳۰° به سمت داخل گاست (tStartBr)!
      const tOuter = tStartBr + Lconn;
      const tInner = tStartBr;
      const bConnHalf = bg.d * 0.5;
      const wmHalf = Math.min(halfWGus * 1.25, bConnHalf + Lconn * Math.tan(Math.PI / 6));
      const pOutL = [wp[0] + ux * tOuter + nx * bConnHalf, wp[1] + uy * tOuter + ny * bConnHalf, zOv];
      const pOutR = [wp[0] + ux * tOuter - nx * bConnHalf, wp[1] + uy * tOuter - ny * bConnHalf, zOv];
      const pInL  = [wp[0] + ux * tInner + nx * wmHalf,    wp[1] + uy * tInner + ny * wmHalf,    zOv];
      const pInR  = [wp[0] + ux * tInner - nx * wmHalf,    wp[1] + uy * tInner - ny * wmHalf,    zOv];
      _dashedLine(root, pOutL, pInL, M.whitLine);
      _dashedLine(root, pOutR, pInR, M.whitLine);
      _dashedLine(root, pInL, pInR, M.whitLine);
    }
    if (_opts.showWP) {
      _dashedLine(root, [wp[0], wp[1], zOv], [wp[0] + ux * (tStartBr + Lconn + 0.45), wp[1] + uy * (tStartBr + Lconn + 0.45), zOv], M.wpLine);
      const wpSphere = new THREE.Mesh(new THREE.SphereGeometry(0.020, 12, 12), M.wpDot);
      wpSphere.position.set(wp[0], wp[1], zOv);
      _tag(wpSphere, 'نقطه کار (W.P.)', `تلاقی محورهای ستون، تیر و مهاربند | α=${ufm.alpha_mm || 0}, β=${ufm.beta_mm || 0}mm`, '#f43f5e');
      root.add(wpSphere);
    }

    // برچسب‌های تمیز و غیرمتداخل (قابل خاموش/روشن شدن با دکمه «ابعاد» در HUD)
    const tLabelBr = tTip + brExtra * 0.55;
    labels.push(
      { pos: [xG0 + Lb * 0.45, yG0 + dirYSign * (Lc * 0.32), zOv + 0.04], text: `گاست PL${g.gusset_thickness_mm}mm (${g.plate_steel || 'ST37'})`, color: '#f59e0b' },
      { pos: [wp[0] + ux * tLabelBr, wp[1] + uy * tLabelBr, 0.14], text: `${g.brace_section} (T=${g.t_demand_kN}kN)`, color: '#38bdf8' }
    );
    if (_opts.show2t && !isColOnly112) {
      labels.push({ pos: [wp[0] + ux * tBend - nx * (halfWGus * 0.9), wp[1] + uy * tBend - ny * (halfWGus * 0.9), zOv + 0.04], text: `خط مفصل 2t=${Math.round(cl2t * 1000)}mm`, color: '#22c55e' });
    }
    return _finalize(root, labels, 1.46);
  }

  // ==========================================================================
  // ۲. سازنده ۳بعدی وصله تقاطع وسط ضربدری X (شکل ۱۵-۱۱۰ و ۱۵-۱۱۱ اصغری)
  // ==========================================================================
  function _buildXSplice3D(xs) {
    const M = _M();
    const root = new THREE.Group();
    const labels = [];
    const bg = _guessBraceGeom(xs);
    const bMid = Math.max(0.22, bg.d * 1.25);
    const tMid = 0.014;
    const tCov = Math.max(0.010, (xs.cover_plate_t_mm || 15) / 1000);
    const bCov = Math.max(0.10, (xs.cover_plate_b_mm || 180) / 1000);
    const lCov = Math.max(0.55, Math.min(1.6, (xs.cover_plate_L_mm || 850) / 1000));
    const Larm = Math.max(1.1, lCov * 0.85);

    const gCont = new THREE.Group();
    _buildBraceSegment(gCont, 0, Larm * 2, M.braceSteel, bg.isBox, true, bg.d, bg.bf, bg.tf, bg.tw, tMid);
    gCont.position.set(-Larm * 0.707, -Larm * 0.707, 0);
    gCont.rotation.z = Math.PI / 4;
    _tag(gCont, `مهاربند پیوسته (${xs.brace_section})`, `T=${xs.t_demand_kN}kN`, '#38bdf8');
    root.add(gCont);

    const gapHalf = bg.d * 0.72;
    for (const sgn of [-1, 1]) {
      const gCut = new THREE.Group();
      _buildBraceSegment(gCut, 0, Larm - gapHalf, M.braceComp, bg.isBox, true, bg.d, bg.bf, bg.tf, bg.tw, tMid);
      const ang = sgn > 0 ? -Math.PI / 4 : (3 * Math.PI / 4);
      gCut.position.set(Math.cos(ang) * gapHalf, Math.sin(ang) * gapHalf, 0);
      gCut.rotation.z = ang;
      root.add(gCut);
    }

    const gMid = new THREE.Group();
    _box(gMid, lCov * 0.92, bMid, tMid, M.gussetAmber, [0, 0, 0]);
    gMid.rotation.z = -Math.PI / 4;
    _tag(gMid, `ورق وصله میانی (${xs.mid_plate_spec || ''})`, 'شکل ۱۵-۱۱۰ / ۱۵-۱۱۱ اصغری', '#f59e0b');
    root.add(gMid);

    if (!xs.is_tension_only && xs.cover_plate_t_mm > 0) {
      const gCov = new THREE.Group();
      for (const sz of [-1, 1]) {
        _box(gCov, lCov, bCov, tCov, M.reinfSteel, [0, 0, sz * (bg.bf * 0.5 + tCov * 0.5 + 0.004)]);
      }
      gCov.rotation.z = -Math.PI / 4;
      _tag(gCov, `ورق‌های پوششی (${xs.cover_plate_spec})`, `I_splice=${xs.i_splice_cm4} ≥ I_brace=${xs.i_brace_cm4} cm⁴`, '#0d9488');
      root.add(gCov);
    }

    labels.push(
      { pos: [0, bMid * 0.9, 0.14], text: `وصله وسط X (${xs.cover_plate_spec || xs.mid_plate_spec})`, color: '#14b8a6' },
      { pos: [0, -bMid * 0.9, 0.14], text: `I_sp=${xs.i_splice_cm4} ≥ I_br=${xs.i_brace_cm4} cm⁴`, color: '#f59e0b' }
    );
    return _finalize(root, labels, 1.45);
  }

  // ==========================================================================
  // ۳. سازنده ۳بعدی تیر پیوند واگرا EBF (مقطع I و باکس — بند ۱۰-۳-۴-۳ مبحث ۱۰)
  // ==========================================================================
  function _buildEBF3D(payload) {
    const M = _M();
    const root = new THREE.Group();
    const labels = [];
    const d = payload.d || payload;
    const req = payload.req || {};
    const eLen = Math.max(0.35, Number(d.link_length_e_m || req.e_m || 1.1));
    const db = Math.max(0.20, Number(req.d_mm || 450) / 1000);
    const bf = Math.max(0.14, Number(req.bf_mm || 220) / 1000);
    const tf = Math.max(0.010, Number(req.tf_mm || 18) / 1000);
    const tw = Math.max(0.008, Number(req.tw_mm || 12) / 1000);
    const isBox = !!d.is_box_link || String(req.shape_family || '').toUpperCase() === 'BOX';
    const totL = eLen + 1.1;
    const hw = Math.max(0.04, db - 2 * tf);

    if (isBox) {
      _box(root, totL, tf, bf, M.beamSteel, [0, db / 2 - tf / 2, 0]);
      _box(root, totL, tf, bf, M.beamSteel, [0, -db / 2 + tf / 2, 0]);
      _box(root, totL, hw, tw, M.beamSteel, [0, 0, bf / 2 - tw / 2]);
      _box(root, totL, hw, tw, M.beamSteel, [0, 0, -bf / 2 + tw / 2]);
    } else {
      _buildISection(root, totL, db, bf, tf, tw, M.beamSteel, 'x', [0, 0, 0],
        `تیر پیوند EBF (${d.section_name || ''})`, `e=${eLen}m | ${d.link_class} | φVn=${d.phi_vn_design_kN} kN`, '#38bdf8');
    }

    const bEnd = Math.max(0.05, (d.end_stiffener_width_mm || 95) / 1000);
    const tEnd = Math.max(0.010, (d.end_stiffener_thickness_mm || 12) / 1000);
    for (const sx of [-eLen / 2, eLen / 2]) {
      for (const sz of [-1, 1]) {
        const zP = isBox ? (sz * (bf / 2 + bEnd / 2)) : (sz * (tw / 2 + bEnd / 2));
        _box(root, tEnd, hw, bEnd, M.angleOrange, [sx, 0, zP]);
      }
      _box(root, 0.06, 0.06, 0.34, M.reinfSteel, [sx, db / 2 + 0.03, -bf / 2 - 0.17]);
    }

    if (d.inter_stiffener_needed && d.inter_stiffener_spacing_mm > 40) {
      const sp = d.inter_stiffener_spacing_mm / 1000;
      const bInt = Math.max(0.05, (d.inter_stiffener_width_mm || 90) / 1000);
      const tInt = Math.max(0.010, (d.inter_stiffener_thickness_mm || 12) / 1000);
      const sides = (d.inter_stiffener_sides || 1) >= 2 ? [-1, 1] : [1];
      const nInt = Math.max(1, Math.floor(eLen / sp) - 1);
      const step = eLen / (nInt + 1);
      for (let i = 1; i <= nInt; i++) {
        const xi = -eLen / 2 + i * step;
        for (const sz of sides) {
          const zP = isBox ? (sz * (bf / 2 + bInt / 2)) : (sz * (tw / 2 + bInt / 2));
          _box(root, tInt, hw, bInt, M.stiffCyan, [xi, 0, zP]);
        }
      }
    }

    for (const sgn of [-1, 1]) {
      const gB = new THREE.Group();
      _box(gB, 0.85, 0.18, 0.16, M.braceSteel, [0.425, 0, 0]);
      gB.position.set(sgn * (eLen / 2 + 0.05), -db / 2 - 0.04, 0);
      gB.rotation.z = sgn > 0 ? -0.95 : -(Math.PI - 0.95);
      root.add(gB);
    }

    labels.push(
      { pos: [0, db * 0.65 + 0.08, 0], text: `تیر پیوند ${isBox ? 'باکس' : 'I'} e=${eLen}m (${d.link_class}) | φVn=${d.phi_vn_design_kN} kN`, color: '#38bdf8' },
      { pos: [eLen / 2, -db * 0.72, 0.16], text: `سخت‌کننده میانی @ ${d.inter_stiffener_needed ? Math.round(d.inter_stiffener_spacing_mm) + 'mm' : 'ندارد'} (${d.inter_stiffener_sides} طرفه)`, color: '#22d3ee' }
    );
    return _finalize(root, labels, 1.40);
  }

  // ==========================================================================
  // ۴. رسم ۲بعدی مهندسی SVG
  // ==========================================================================
  function draw2DSVG(data) {
    const g = data.design_result || data;
    const ufm = g.ufm || {};
    const topo = String(g.topology_kind || 'CORNER').toUpperCase();
    const isBolted = String(g.conn_method || 'WELDED').toUpperCase() !== 'WELDED';
    if (topo === 'CHEVRON') {
      return `<svg viewBox="0 0 660 320" style="width:100%;height:100%;background:#0b1120;border-radius:8px;">
        <rect x="40" y="34" width="580" height="58" fill="#0369a1" fill-opacity="0.35" stroke="#38bdf8" stroke-width="2"/>
        <polygon points="170,92 490,92 435,205 225,205" fill="#f59e0b" fill-opacity="0.45" stroke="#fbbf24" stroke-width="2"/>
        <line x1="170" y1="92" x2="490" y2="92" stroke="#ef4444" stroke-width="4"/>
        <line x1="255" y1="165" x2="115" y2="285" stroke="#38bdf8" stroke-width="26" stroke-opacity="0.55"/>
        <line x1="405" y1="165" x2="545" y2="285" stroke="#818cf8" stroke-width="26" stroke-opacity="0.55"/>
        <line x1="210" y1="148" x2="450" y2="148" stroke="#22c55e" stroke-width="2" stroke-dasharray="6,4"/>
        <circle cx="330" cy="92" r="5" fill="#f43f5e"/>
        <text x="330" y="24" fill="#e2e8f0" font-size="13" font-weight="700" text-anchor="middle">گاست شورون (${g.seismic_system || 'SCBF'}) — ${g.brace_section} | PL${g.gusset_thickness_mm}mm (${g.plate_steel || 'ST37'})</text>
        <text x="330" y="308" fill="#94a3b8" font-size="11" text-anchor="middle">L_beam=${g.L_beam_mm}mm | aw=${g.aw_beam_mm}mm | Hub=${ufm.Hub_kN || 0}kN | Vub=${ufm.Vub_kN || 0}kN | 2t=${g.hinge_clearance_2t_mm}mm</text>
      </svg>`;
    }
    return `<svg viewBox="0 0 660 340" style="width:100%;height:100%;background:#0b1120;border-radius:8px;">
      <rect x="55" y="25" width="90" height="290" fill="#334155" stroke="#94a3b8" stroke-width="2"/>
      <rect x="148" y="45" width="440" height="72" fill="#0369a1" fill-opacity="0.35" stroke="#38bdf8" stroke-width="2"/>
      <polygon points="148,117 390,117 440,210 345,285 148,265" fill="#f59e0b" fill-opacity="0.42" stroke="#fbbf24" stroke-width="2"/>
      <line x1="148" y1="117" x2="390" y2="117" stroke="#ef4444" stroke-width="4"/>
      <line x1="148" y1="117" x2="148" y2="265" stroke="${g.gusset_to_col_method === 'WELDED' ? '#ef4444' : '#facc15'}" stroke-width="4"/>
      <line x1="295" y1="192" x2="485" y2="312" stroke="#38bdf8" stroke-width="32" stroke-opacity="0.55"/>
      <line x1="100" y1="81" x2="485" y2="318" stroke="#f43f5e" stroke-width="1.3" stroke-dasharray="6,4"/>
      <circle cx="100" cy="81" r="5" fill="#f43f5e"/>
      <line x1="215" y1="255" x2="365" y2="140" stroke="#22c55e" stroke-width="2" stroke-dasharray="6,4"/>
      ${isBolted ? [0, 1, 2, 3].map((k) => `<circle cx="${305 + k * 24}" cy="${198 + k * 15}" r="4.5" fill="#facc15" stroke="#0f172a"/>`).join('') : ''}
      <text x="330" y="24" fill="#e2e8f0" font-size="13" font-weight="700" text-anchor="middle">${g.brace_section} (${g.seismic_system || 'SCBF'} / ${g.conn_method || 'WELDED'}) — PL${g.gusset_thickness_mm}mm (${g.plate_steel || 'ST37'})</text>
      <text x="100" y="72" fill="#f43f5e" font-size="10" text-anchor="middle">W.P.</text>
      <text x="330" y="332" fill="#94a3b8" font-size="11" text-anchor="middle">L_b=${g.L_beam_mm} | L_c=${g.L_col_mm} | aw_b=${g.aw_beam_mm} | aw_c=${g.aw_col_mm} | 2t=${g.hinge_clearance_2t_mm}mm | Max D/C=${g.max_dcr || 0}</text>
    </svg>`;
  }

  function showGusset(hostId, item) {
    const svg = draw2DSVG(item);
    if (typeof ThreeViewers !== 'undefined' && typeof ThreeViewers.showCustom3D === 'function') {
      ThreeViewers.showCustom3D(hostId, svg, _buildGusset3D, item);
    } else if (typeof ThreeViewers !== 'undefined' && typeof ThreeViewers.show2DZoomable === 'function') {
      ThreeViewers.show2DZoomable(hostId, svg);
    }
  }

  function showXSplice(hostId, xs) {
    const svg = `<svg viewBox="0 0 600 300" style="width:100%;height:100%;background:#0b1120;border-radius:8px;">
      <line x1="120" y1="260" x2="480" y2="40" stroke="#38bdf8" stroke-width="26" stroke-opacity="0.55"/>
      <line x1="120" y1="40" x2="480" y2="260" stroke="#818cf8" stroke-width="26" stroke-opacity="0.55"/>
      <rect x="245" y="105" width="110" height="90" fill="#0d9488" fill-opacity="0.65" stroke="#2dd4bf" stroke-width="2"/>
      <text x="300" y="26" fill="#e2e8f0" font-size="13" font-weight="700" text-anchor="middle">وصله وسط ضربدری X — ${xs.brace_section} (${xs.cover_plate_spec || xs.mid_plate_spec})</text>
      <text x="300" y="288" fill="#94a3b8" font-size="11" text-anchor="middle">I_splice=${xs.i_splice_cm4} ≥ I_brace=${xs.i_brace_cm4} cm⁴ | aw=${xs.weld_aw_mm}mm</text>
    </svg>`;
    if (typeof ThreeViewers !== 'undefined' && typeof ThreeViewers.showCustom3D === 'function') {
      ThreeViewers.showCustom3D(hostId, svg, _buildXSplice3D, xs);
    }
  }

  function showEBF(hostId, d, req) {
    const svg = (typeof SVGDrawers !== 'undefined' && SVGDrawers.drawEBFLink)
      ? SVGDrawers.drawEBFLink(d, req || {})
      : `<svg viewBox="0 0 600 240" style="width:100%;height:100%;background:#0b1120;"></svg>`;
    if (typeof ThreeViewers !== 'undefined' && typeof ThreeViewers.showCustom3D === 'function') {
      ThreeViewers.showCustom3D(hostId, svg, _buildEBF3D, { d, req: req || {} });
    }
  }

  return { showGusset, showXSplice, showEBF, draw2DSVG, setOverlays, getOverlays };
})();
