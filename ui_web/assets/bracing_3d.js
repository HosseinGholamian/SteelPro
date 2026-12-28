/* ui_web/assets/bracing_3d.js
 * فاز ۸-۲: موتور نمایش سه‌بعدی تعاملی (Three.js) و نمای ۲بعدی مهندسی (SVG) برای تمام اتصالات مهاربندها
 * پوشش کامل دیتیل‌های اصغری (شکل‌های ۱۵-۱۰۸ تا ۱۵-۱۱۷ و ۱۶-۵۵ تا ۱۶-۵۸ + مثال ۱۶-۲۶) و مبحث دهم (۱۴۰۱):
 *   • گوشه جوشی (شکل ۱۵-۱۰۸ الف / ۱۵-۱۰۹ الف) + خط آزاد خمش 2t + ویتمور 30° + نقطه کار W.P.
 *   • گوشه پیچی مقطع I/H (شکل ۱۶-۵۵ و مثال ۱۶-۲۶: 4L بال + 2PL جان + پرکننده + 2L/T-Plate به ستون)
 *   • گوشه پیچی 2UNP/2L/BOX (شکل ۱۶-۵۶) و اتصال فلنجی/ورق انتهایی پیچی (شکل ۱۶-۵۷)
 *   • پای ستون و کف‌ستون (شکل ۱۵-۱۰۸ ب و ۱۵-۱۰۹ ب با سخت‌کننده لبه اختیاری)
 *   • اتصال به جان ستون (شکل ۱۵-۱۱۳ الف و ب با سخت‌کننده عرضی داخل ستون) و فقط ستون (شکل ۱۵-۱۱۲)
 *   • گاست شورون ۷ و ۸ وسط تیر (شکل ۱۵-۱۱۵ + سخت‌کننده اتکایی جان تیر)
 *   • وصله وسط مهاربند ضربدری X (شکل ۱۵-۱۱۰ کششی و ۱۵-۱۱۱ کششی-فشاری با ورق‌های پوششی)
 *   • تیر پیوند واگرا EBF (مقطع I و باکس ساخته‌شده با سخت‌کننده‌های انتهایی/میانی و مهار جانبی)
 */

window.Bracing3D = (() => {
  let _mats = null;
  const _opts = { show2t: true, showWhitmore: true, showWP: true };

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
      reinfTeal:   new THREE.MeshStandardMaterial({ color: 0x14b8a6, metalness: 0.50, roughness: 0.36 }),
      stiffCyan:   new THREE.MeshStandardMaterial({ color: 0x06b6d4, metalness: 0.52, roughness: 0.35 }),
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

  function _polyPlate(parent, pts2d, tM, mat, zCenter = 0, tagTitle = '', tagDesc = '', tagColor = '#f59e0b') {
    if (!pts2d || pts2d.length < 3) return null;
    const sh = new THREE.Shape();
    sh.moveTo(pts2d[0][0], pts2d[0][1]);
    for (let i = 1; i < pts2d.length; i++) sh.lineTo(pts2d[i][0], pts2d[i][1]);
    sh.closePath();
    const geo = new THREE.ExtrudeGeometry(sh, { depth: Math.max(0.004, tM), bevelEnabled: false });
    geo.translate(0, 0, zCenter - tM * 0.5);
    const mesh = new THREE.Mesh(geo, mat);
    mesh.add(new THREE.LineSegments(
      new THREE.EdgesGeometry(geo, 16),
      new THREE.LineBasicMaterial({ color: 0x0f172a, transparent: true, opacity: 0.50 })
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
    const r = Math.max(0.0045, Math.min(0.013, (awMm || 8) / 1000 * 0.78));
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
    const rS = dM * 0.50, rH = dM * 0.86, hH = dM * 0.62, rW = dM * 1.05, hW = 0.003;
    const grip = Math.max(0.022, gripM || 0.040);
    const shank = new THREE.Mesh(new THREE.CylinderGeometry(rS, rS, grip + hH * 2.1, 8), M.boltGold);
    g.add(shank);
    const head = new THREE.Mesh(new THREE.CylinderGeometry(rH, rH, hH, 6), M.boltGold);
    head.position.y = grip / 2 + hW + hH / 2;
    g.add(head);
    const nut = new THREE.Mesh(new THREE.CylinderGeometry(rH, rH, hH * 1.1, 6), M.boltGold);
    nut.position.y = -(grip / 2 + hW + hH * 0.55);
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

  function _buildBraceSegment(parent, len, secName, mat, isBox, isDouble, dBr, bfBr, tfBr, twBr, tgM) {
    const g = new THREE.Group();
    if (isBox) {
      // باکس توخالی (دو دیواره + دو بال) با شکاف میانی برای عبور گاست
      const hw = Math.max(0.02, dBr - 2 * tfBr);
      _box(g, len, tfBr, bfBr, mat, [len / 2, dBr / 2 - tfBr / 2, 0]);
      _box(g, len, tfBr, bfBr, mat, [len / 2, -dBr / 2 + tfBr / 2, 0]);
      _box(g, len, hw, twBr, mat, [len / 2, 0, bfBr / 2 - twBr / 2]);
      _box(g, len, hw, twBr, mat, [len / 2, 0, -bfBr / 2 + twBr / 2]);
    } else if (isDouble) {
      // دو ناودانی یا نبشی پشت‌به‌پشت در دو طرف ورق گاست (شکل ۱۵-۱۰۸ و ۱۶-۵۶)
      const gap = Math.max(0.012, tgM + 0.002);
      const legZ = Math.max(0.045, bfBr * 0.42);
      for (const sgn of [-1, 1]) {
        const zWeb = sgn * (gap / 2 + twBr / 2);
        _box(g, len, dBr, twBr, mat, [len / 2, 0, zWeb]);
        _box(g, len, tfBr, legZ, mat, [len / 2, dBr / 2 - tfBr / 2, sgn * (gap / 2 + legZ / 2)]);
        _box(g, len, tfBr, legZ, mat, [len / 2, -dBr / 2 + tfBr / 2, sgn * (gap / 2 + legZ / 2)]);
      }
    } else {
      // مقطع I / H (شکل ۱۶-۵۵ و مثال ۱۶-۲۶)
      const hw = Math.max(0.02, dBr - 2 * tfBr);
      _box(g, len, tfBr, bfBr, mat, [len / 2, dBr / 2 - tfBr / 2, 0]);
      _box(g, len, tfBr, bfBr, mat, [len / 2, -dBr / 2 + tfBr / 2, 0]);
      _box(g, len, hw, twBr, mat, [len / 2, 0, 0]);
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
      if (n0 >= 10 && n0 <= 85) dMm = n0 * 10;       // Box20X1 -> 200mm
      else if (n0 >= 80 && n0 <= 900) dMm = n0;      // IPB300 / 2UNP180 -> 300 / 180mm
      bfMm = isBox ? dMm : (nm.includes('IPB') || nm.includes('HEB') ? dMm : Math.max(90, dMm * 0.55));
      if (nums.length >= 2) {
        const last = parseFloat(nums[nums.length - 1]);
        if (last >= 0.6 && last <= 4.0) { tfMm = last * 10; twMm = last * 10; }
        else if (last >= 5 && last <= 50) { tfMm = last; twMm = Math.max(6, last * 0.7); }
      }
    }
    return {
      isBox, isDouble,
      d: Math.max(0.10, Math.min(0.45, dMm / 1000)),
      bf: Math.max(0.08, Math.min(0.40, bfMm / 1000)),
      tf: Math.max(0.008, Math.min(0.032, tfMm / 1000)),
      tw: Math.max(0.006, Math.min(0.025, twMm / 1000)),
    };
  }

  // ==========================================================================
  // ۱. سازنده ۳بعدی ورق گاست (گوشه، شورون، پای ستون، جان ستون، فقط ستون، فلنجی ۱۶-۵۷)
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

    const tg = Math.max(0.010, (g.gusset_thickness_mm || 20) / 1000);
    const Lb = Math.max(0.32, (g.L_beam_mm || 620) / 1000);
    const Lc = isChevron ? 0 : Math.max(0.30, (g.L_col_mm || 480) / 1000);
    const Lconn = Math.max(0.20, (g.weld_length_mm || 380) / 1000);
    const cl2t = Math.max(0.020, (g.hinge_clearance_2t_mm || (2 * tg * 1000)) / 1000);
    const thDeg = Math.max(18, Math.min(72, Number(g.theta_from_vert_deg || 45)));
    const thRad = thDeg * Math.PI / 180;
    const bg = _guessBraceGeom(g);

    const dc = Math.max(0.28, ((ufm.ec_mm || 180) * 2) / 1000);
    const db = Math.max(0.28, ((ufm.eb_mm || 200) * 2) / 1000);
    const bfc = Math.max(0.26, dc * 0.85), tfc = 0.022, twc = 0.014;
    const bfb = Math.max(0.18, db * 0.55), tfb = 0.018, twb = 0.012;
    const awB = g.aw_beam_mm || 10, awC = g.aw_col_mm || 10, awBr = g.weld_aw_mm || 8;
    const dBolt = g.bolt_d_mm || 22;

    // ── حالت ویژه الف: گاست شورون ۷/۸ (دو مهاربند متقارن روی تیر — شکل ۱۵-۱۱۵) ──
    if (isChevron) {
      const beamL = Math.max(Lb + 1.4, 2.6);
      _buildISection(root, beamL, db, bfb, tfb, twb, M.beamSteel, 'x', [0, db / 2, 0],
        `تیر شورون`, `d=${Math.round(db * 1000)}mm | Hub=${ufm.Hub_kN || 0}kN, Vub=${ufm.Vub_kN || 0}kN`, '#38bdf8');
      // سخت‌کننده اتکایی تمام‌عمق داخل جان تیر (بالای گاست)
      for (const sx of [-Lb * 0.35, 0, Lb * 0.35]) {
        for (const sz of [-1, 1]) {
          _box(root, 0.014, db - 2 * tfb, (bfb - twb) * 0.46, M.stiffCyan,
            [sx, db / 2, sz * (twb / 2 + (bfb - twb) * 0.23)]);
        }
      }
      const hG = Math.max(0.38, Lconn * Math.cos(thRad) + cl2t + 0.14);
      const topHalf = Lb * 0.5;
      const botHalf = Math.max(0.18, topHalf - hG * 0.42);
      _polyPlate(root, [[-topHalf, 0], [topHalf, 0], [botHalf, -hG], [-botHalf, -hG]], tg, M.gussetAmber, 0,
        `ورق گاست شورون PL${g.gusset_thickness_mm}mm (${g.plate_steel || 'ST37'})`,
        `L_beam=${Math.round(Lb * 1000)}mm | t=${g.gusset_thickness_mm}mm | جوش aw=${awB}mm`, '#f59e0b');
      // جوش گاست به بال تحتانی تیر
      for (const sz of [-1, 1]) {
        _weldBead(root, [-topHalf, -0.003, sz * (tg / 2 + 0.004)], [topHalf, -0.003, sz * (tg / 2 + 0.004)], awB, M.weldRed,
          `جوش گاست به تیر`, `2×L=${Math.round(Lb * 1000)}mm, aw=${awB}mm (${g.electrode_grade || 'E70'})`);
      }
      // دو مهاربند متقارن (چپ: کششی، راست: فشاری پس از کمانش)
      for (const sgn of [-1, 1]) {
        const grpB = new THREE.Group();
        const dirX = sgn * Math.sin(thRad), dirY = -Math.cos(thRad);
        const startD = Math.max(0.14, hG * 0.25) + cl2t;
        const brLen = Lconn + 0.72;
        const matBr = sgn < 0 ? M.braceSteel : M.braceComp;
        _buildBraceSegment(grpB, brLen, g.brace_section, matBr, bg.isBox, bg.isDouble, bg.d, bg.bf, bg.tf, bg.tw, tg);
        _tag(grpB, `مهاربند ${sgn < 0 ? 'کششی (T)' : 'فشاری (0.3C)'} — ${g.brace_section}`,
          `${sgn < 0 ? 'T=' + g.t_demand_kN : 'C=' + g.c_demand_kN} kN | θ=${thDeg}°`, sgn < 0 ? '#38bdf8' : '#818cf8');
        if (!isBolted) {
          for (const sy of [-bg.d * 0.46, bg.d * 0.46]) {
            for (const sz of [-1, 1]) {
              _weldBead(grpB, [0.01, sy, sz * (tg / 2 + 0.004)], [Lconn, sy, sz * (tg / 2 + 0.004)], awBr, M.weldRed);
            }
          }
        } else {
          const nR = Math.max(3, g.flange_bolt_rows || 4);
          const pitch = Lconn / Math.max(1, nR - 1);
          for (let r = 0; r < nR; r++) {
            for (const sy of [-bg.d * 0.34, bg.d * 0.34]) {
              _bolt(grpB, [0.04 + r * pitch, sy, 0], 'z', dBolt, tg + bg.tw * 2 + 0.016, M);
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
        { pos: [0, db + 0.08, 0], text: `گاست شورون (${g.seismic_system || 'SCBF'}) | PL${g.gusset_thickness_mm}mm × L=${Math.round(Lb * 1000)}mm`, color: '#f59e0b' },
        { pos: [-topHalf * 0.7, -hG - 0.14, 0], text: `T = ${g.t_demand_kN} kN`, color: '#38bdf8' },
        { pos: [topHalf * 0.7, -hG - 0.14, 0], text: `C = ${g.c_demand_kN} kN (خط 2t=${Math.round(cl2t * 1000)}mm)`, color: '#22c55e' }
      );
      return _finalize(root, labels, 1.42);
    }

    // ── حالت ب: گوشه تیر-ستون، پای ستون (۱۵-۱۰۹ب)، جان ستون (۱۵-۱۱۳) و فقط ستون (۱۵-۱۱۲) ──
    const colH = Math.max(Lc + db + 1.0, 2.2);
    const beamL = Math.max(Lb + 0.95, 1.65);
    const xColFace = dc / 2;
    const yBeamBot = isBase109b ? 0.0 : -db / 2;

    // ستون (در حالت ۱۵-۱۱۳ عمود بر بال، جان ستون رو به گاست است)
    if (isColWeb113) {
      const gCol = new THREE.Group();
      _box(gCol, dc, colH, tfc, M.colSteel, [0, 0, bfc / 2 - tfc / 2]);
      _box(gCol, dc, colH, tfc, M.colSteel, [0, 0, -bfc / 2 + tfc / 2]);
      _box(gCol, twc, colH, bfc - 2 * tfc, M.colSteel, [0, 0, 0]);
      // سخت‌کننده‌های عرضی داخل جان و بال ستون (شکل ۱۵-۱۱۳)
      for (const ySt of [db / 2, -db / 2, -db / 2 - Lc]) {
        _box(gCol, dc - 0.01, 0.016, bfc - 2 * tfc, M.stiffCyan, [0, ySt, 0]);
      }
      _tag(gCol, 'ستون (اتصال به جان — شکل ۱۵-۱۱۳)', 'دارای سخت‌کننده‌های عرضی متصل به جان و بال ستون', '#94a3b8');
      root.add(gCol);
    } else {
      _buildISection(root, colH, dc, bfc, tfc, twc, M.colSteel, 'y', [0, isBase109b ? colH * 0.5 : -Lc * 0.22, 0],
        'ستون قاب مهاربندی', `d=${Math.round(dc * 1000)}mm | Huc=${ufm.Huc_kN || 0}, Vuc=${ufm.Vuc_kN || 0} kN`, '#94a3b8');
      // ورق‌های پیوستگی چشمه اتصال ستون (شکل ۱۶-۵۶ و ۱۶-۵۷)
      if (!isBase109b && !isColOnly112) {
        for (const yCp of [db / 2 - tfb / 2, -db / 2 + tfb / 2]) {
          for (const sz of [-1, 1]) {
            _box(root, dc - 2 * tfc, 0.015, (bfc - twc) * 0.46, M.stiffCyan, [0, yCp, sz * (twc / 2 + (bfc - twc) * 0.23)]);
          }
        }
      }
    }

    // تیر یا ورق کف‌ستون
    if (isBase109b) {
      // ورق کف‌ستون + فونداسیون بتنی (شکل ۱۵-۱۰۸ ب و ۱۵-۱۰۹ ب)
      const bpW = dc + Lb * 1.25;
      _box(root, bpW, 0.038, bfc + 0.24, M.baseSteel, [Lb * 0.45, -0.019, 0]);
      _box(root, bpW + 0.35, 0.26, bfc + 0.55, M.concrete, [Lb * 0.45, -0.168, 0], 0.15);
      for (const sx of [-dc * 0.45, dc * 0.45, xColFace + Lb * 0.85]) {
        for (const sz of [-(bfc * 0.45 + 0.06), bfc * 0.45 + 0.06]) {
          _bolt(root, [sx, 0.02, sz], 'y', 24, 0.06, M, 'میل‌مهار کف‌ستون');
        }
      }
    } else if (!isColOnly112) {
      _buildISection(root, beamL, db, bfb, tfb, twb, M.beamSteel, 'x', [xColFace + 0.015 + beamL / 2, 0, 0],
        'تیر قاب مهاربندی', `d=${Math.round(db * 1000)}mm | Hub=${ufm.Hub_kN || 0}, Vub=${ufm.Vub_kN || 0} kN`, '#38bdf8');
      // اتصال مفصلی تیر به ستون (نبشی دوبل 2L — شکل ۱۶-۵۵ و مثال ۱۶-۲۶)
      const hClip = Math.max(0.18, db * 0.72);
      for (const sz of [-1, 1]) {
        _box(root, 0.12, hClip, 0.014, M.angleOrange, [xColFace + 0.06, 0, sz * (twb / 2 + 0.008)]);
        _box(root, 0.014, hClip, 0.095, M.angleOrange, [xColFace + 0.008, 0, sz * (twb / 2 + 0.052)]);
      }
      for (let r = 0; r < 5; r++) {
        const yB = (r - 2) * (hClip / 5.2);
        for (const sz of [-1, 1]) {
          _bolt(root, [xColFace, yB, sz * (twb / 2 + 0.062)], 'x', dBolt, tfc + 0.018, M, 'پیچ اتصال تیر به ستون', `R'u=${ufm.R_beam_col_kN || 0} kN, N'u=${ufm.N_beam_col_kN || 0} kN`);
        }
      }
    }

    // محور و جهت مهاربند (به سمت پایین-راست در گوشه بالا، یا بالا-راست در پای ستون / فقط ستون)
    const dirYSign = (isBase109b || isColOnly112) ? 1 : -1;
    const ux = Math.sin(thRad), uy = dirYSign * Math.cos(thRad);
    const wp = [0, isBase109b ? 0 : 0];
    const xG0 = isColWeb113 ? twc / 2 : xColFace;
    const yG0 = isBase109b ? 0.0 : (isColOnly112 ? 0.0 : yBeamBot);

    // ساخت چندضلعی دقیق ورق گاست (پخ‌خورده مطابق شکل ۱۵-۱۰۹، ۱۶-۵۸ و مثال ۱۶-۲۶)
    let gusPts;
    if (isColOnly112) {
      // شکل ۱۵-۱۱۲: جوش متقارن a+a روی ستون
      const aH = Math.max(0.24, Lc * 0.5);
      const tipX = xG0 + (Lconn + 0.16) * ux;
      const tipY = yG0 + (Lconn + 0.16) * uy;
      const nx = -uy, ny = ux, hw = bg.d * 0.62 + 0.05;
      gusPts = [
        [xG0, yG0 + aH],
        [tipX + nx * hw, tipY + ny * hw],
        [tipX - nx * hw, tipY - ny * hw],
        [xG0, yG0 - aH],
      ];
    } else {
      const yEndCol = yG0 + dirYSign * Lc;
      const xEndBm = xG0 + Lb;
      // فاصله آزاد خط 2t از نزدیک‌ترین گوشه جوش (xEndBm, yG0) و (xG0, yEndCol)
      const tP1 = (xEndBm - wp[0]) * ux + (yG0 - wp[1]) * uy;
      const tP2 = (xG0 - wp[0]) * ux + (yEndCol - wp[1]) * uy;
      const tBend = Math.max(tP1, tP2);
      const tStartBr = tBend + cl2t;
      const tTip = tStartBr + Lconn + 0.06;
      const nx = -uy, ny = ux;
      const halfW = Math.max(bg.d * 0.62 + 0.05, (isBolted ? 0.24 : 0.16));
      const p4 = [wp[0] + ux * tTip + nx * halfW, wp[1] + uy * tTip + ny * halfW];
      const p5 = [wp[0] + ux * tTip - nx * halfW, wp[1] + uy * tTip - ny * halfW];
      // مرتب‌سازی پادساعتگرد برای ExtrudeGeometry
      gusPts = dirYSign < 0
        ? [[xG0, yG0], [xEndBm, yG0], p5, p4, [xG0, yEndCol]]
        : [[xG0, yG0], [xEndBm, yG0], p4, p5, [xG0, yEndCol]];
      // ذخیره پارامترهای هندسی برای خط 2t و ویتمور
      root.userData._tBend = tBend;
      root.userData._tStartBr = tStartBr;
      root.userData._tTip = tTip;
    }

    _polyPlate(root, gusPts, tg, M.gussetAmber, 0,
      `ورق گاست PL${g.gusset_thickness_mm}mm (${g.plate_steel || 'ST37'})`,
      `L_beam=${Math.round(Lb * 1000)}mm × L_col=${Math.round(Lc * 1000)}mm | Whitmore=${Math.round(g.whitmore_width_mm || 0)}mm`, '#f59e0b');

    // سخت‌کننده اختیاری لبه گاست در پای ستون تا نزدیکی خط 2t (شکل ۱۵-۱۰۹ ب)
    if (isBase109b && _opts.show2t) {
      _box(root, Lb * 0.45, 0.012, 0.09, M.stiffCyan, [xG0 + Lb * 0.72, 0.09, 0]);
    }

    // جوش یا پیچ وجه تیر و وجه ستون
    if (!isColOnly112) {
      for (const sz of [-1, 1]) {
        _weldBead(root, [xG0 + 0.015, yG0 + dirYSign * 0.004, sz * (tg / 2 + 0.004)],
          [xG0 + Lb, yG0 + dirYSign * 0.004, sz * (tg / 2 + 0.004)], awB, M.weldRed,
          `جوش گاست به تیر (×1.4 ریچارد)`, `2×L=${Math.round(Lb * 1000)}mm, aw=${awB}mm (${g.electrode_grade || 'E70'})`);
      }
    }

    const gColMethod = String(g.gusset_to_col_method || 'WELDED').toUpperCase();
    if (gColMethod === 'WELDED' || isBase109b || isColOnly112) {
      const y1c = isColOnly112 ? (yG0 - Lc * 0.5) : (yG0 + dirYSign * 0.015);
      const y2c = isColOnly112 ? (yG0 + Lc * 0.5) : (yG0 + dirYSign * Lc);
      for (const sz of [-1, 1]) {
        _weldBead(root, [xG0 + 0.004, y1c, sz * (tg / 2 + 0.004)], [xG0 + 0.004, y2c, sz * (tg / 2 + 0.004)], awC, M.weldRed,
          `جوش گاست به ستون (UFM)`, `2×L=${Math.round(Lc * 1000)}mm, aw=${awC}mm`);
      }
    } else {
      // اتصال پیچی گاست به ستون: ورق سپری T-Plate (شکل ص۱۸۹ و مثال ۱۶-۲۶) یا نبشی دوبل 2L (شکل ۱۶-۵۵)
      const tColPl = Math.max(0.012, (g.col_t_plate_mm || 20) / 1000);
      const yMidC = yG0 + dirYSign * (Lc * 0.5 + 0.01);
      const nRowC = Math.max(3, Math.min(12, g.col_bolt_rows || 8));
      if (gColMethod === 'BOLTED_T_PLATE') {
        _box(root, tColPl, Lc, 0.26, M.tPlateSlate, [xG0 + tColPl / 2, yMidC, 0]);
        for (const sz of [-1, 1]) {
          _weldBead(root, [xG0 + tColPl + 0.003, yG0 + dirYSign * 0.02, sz * (tg / 2 + 0.004)],
            [xG0 + tColPl + 0.003, yG0 + dirYSign * Lc, sz * (tg / 2 + 0.004)], awC || 10, M.weldRed, 'جوش گاست به ورق سپری');
        }
      } else {
        for (const sz of [-1, 1]) {
          _box(root, 0.11, Lc, tColPl, M.angleOrange, [xG0 + 0.055, yMidC, sz * (tg / 2 + tColPl / 2)]);
          _box(root, tColPl, Lc, 0.11, M.angleOrange, [xG0 + tColPl / 2, yMidC, sz * (tg / 2 + 0.055)]);
        }
      }
      const pC = (Lc - 0.08) / Math.max(1, nRowC - 1);
      for (let r = 0; r < nRowC; r++) {
        const yB = yG0 + dirYSign * (0.04 + r * pC);
        for (const sz of [-1, 1]) {
          _bolt(root, [xG0, yB, sz * 0.075], 'x', dBolt, tfc + tColPl + 0.012, M,
            `پیچ گاست به ستون (${g.col_conn_spec || ''})`, `Huc=${ufm.Huc_kN || 0}kN, Vuc=${ufm.Vuc_kN || 0}kN`);
        }
      }
    }

    // ── عضو مهاربند + جزئیات اتصال به ورق گاست ──
    const tStartBr = isColOnly112 ? (dc * 0.45 + 0.12) : (root.userData._tStartBr || 0.42);
    const tBend = isColOnly112 ? (tStartBr - cl2t) : (root.userData._tBend || (tStartBr - cl2t));
    const grpBrace = new THREE.Group();
    const brLen = Lconn + 0.78;
    _buildBraceSegment(grpBrace, brLen, g.brace_section, M.braceSteel, bg.isBox, bg.isDouble, bg.d, bg.bf, bg.tf, bg.tw, tg);
    _tag(grpBrace, `عضو مهاربند ${g.brace_section} (${g.seismic_system || 'SCBF'})`,
      `T=${g.t_demand_kN} kN | C=${g.c_demand_kN} kN | Ry=${g.ry_brace || 1.15} | U=${g.shear_lag_U || 1}`, '#38bdf8');

    if (isEndPlate57) {
      // دیتیل شکل ۱۶-۵۷: ورق انتهایی عمود بر محور مهاربند + لچکی‌ها + پیچ‌های کششی-فشاری
      const epH = bg.d + 0.14, epW = bg.bf + 0.10, tEp = Math.max(0.018, tg);
      _box(grpBrace, tEp, epH, epW, M.tPlateSlate, [-tEp / 2, 0, 0]);
      _box(grpBrace, tEp, epH, epW, M.tPlateSlate, [tEp / 2, 0, 0]);
      // لچکی‌های تثبیت روی ورق گاست
      for (const sy of [-bg.d * 0.55, bg.d * 0.55]) {
        _box(grpBrace, 0.16, 0.012, epW * 0.75, M.stiffCyan, [-tEp - 0.08, sy, 0]);
      }
      for (const sy of [-epH * 0.36, 0, epH * 0.36]) {
        for (const sz of [-epW * 0.34, epW * 0.34]) {
          _bolt(grpBrace, [0, sy, sz], 'x', dBolt, 2 * tEp + 0.01, M, 'پیچ اتصال فلنجی (شکل ۱۶-۵۷)');
        }
      }
    } else if (!isBolted) {
      // ۴ خط جوش طولی مهاربند به گاست (شکل ۱۵-۱۰۸ و ۱۵-۱۰۹)
      for (const sy of [-bg.d * 0.45, bg.d * 0.45]) {
        for (const sz of [-1, 1]) {
          _weldBead(grpBrace, [0.01, sy, sz * (tg / 2 + 0.004)], [Lconn, sy, sz * (tg / 2 + 0.004)], awBr, M.weldRed,
            `جوش مهاربند به گاست`, `4×L=${Math.round(Lconn * 1000)}mm, aw=${awBr}mm`);
        }
      }
      // ورق تقویتی انتهای مهاربند در SCBF (بند ۱۰-۳-۴-۲-۵-۲-پ — شرط Ae >= Ag)
      if (g.needs_net_section_reinf) {
        for (const sz of [-1, 1]) {
          _box(grpBrace, Lconn + 0.10, bg.d * 0.68, 0.010, M.reinfTeal,
            [Lconn * 0.5 + 0.02, 0, sz * (bg.bf * 0.5 + 0.006)]);
        }
      }
    } else {
      // اتصال پیچی: شکل ۱۶-۵۵ / مثال ۱۶-۲۶ (4L بال + 2PL جان) یا شکل ۱۶-۵۶ (2UNP/2L مستقیم)
      const nR = Math.max(3, Math.min(10, g.flange_bolt_rows || 5));
      const pitch = Lconn / Math.max(1, nR - 1);
      if (!bg.isBox && !bg.isDouble) {
        // 4L نبشی دوبل بال (شکل ۱۶-۵۵ و مثال ۱۶-۲۶)
        const angL = Lconn + 0.28, leg = 0.11, tA = 0.012;
        for (const sy of [-1, 1]) {
          for (const sz of [-1, 1]) {
            _box(grpBrace, angL, tA, leg, M.angleOrange, [Lconn * 0.45, sy * (bg.d / 2 + tA / 2), sz * (tg / 2 + leg / 2)]);
            _box(grpBrace, angL, leg, tA, M.angleOrange, [Lconn * 0.45, sy * (bg.d / 2 + leg / 2), sz * (tg / 2 + tA / 2)]);
          }
          for (let r = 0; r < nR; r++) {
            const xb = 0.04 + r * pitch;
            _bolt(grpBrace, [xb, sy * (bg.d / 2 + 0.065), 0], 'z', dBolt, tg + 2 * tA + 0.008, M, `پیچ نبشی بال به گاست (${g.bolt_name || 'M22'})`);
            for (const sz of [-1, 1]) {
              _bolt(grpBrace, [xb, sy * (bg.d / 2), sz * (tg / 2 + 0.062)], 'y', dBolt, bg.tf + tA + 0.008, M, `پیچ نبشی به بال مهاربند`);
            }
          }
        }
        // 2PL ورق دوبل جان (مثال ۱۶-۲۶)
        const hWpl = Math.max(0.14, bg.d * 0.62), lWpl = Math.min(Lconn, 0.32);
        for (const sz of [-1, 1]) {
          _box(grpBrace, lWpl, hWpl, 0.010, M.reinfTeal, [lWpl * 0.45, 0, sz * (tg / 2 + 0.006)]);
        }
        for (let r = 0; r < 2; r++) {
          for (const sy of [-hWpl * 0.25, hWpl * 0.25]) {
            _bolt(grpBrace, [0.05 + r * 0.08, sy, 0], 'z', dBolt, tg + 0.024, M, `پیچ ورق دوبل جان (${g.web_plate_spec || '2PL'})`);
          }
        }
      } else {
        // اتصال پیچی مستقیم دوبرشه (شکل ۱۶-۵۶)
        for (let r = 0; r < nR; r++) {
          for (const sy of [-bg.d * 0.30, bg.d * 0.30]) {
            _bolt(grpBrace, [0.04 + r * pitch, sy, 0], 'z', dBolt, tg + bg.tw * 2 + 0.014, M, `پیچ مهاربند به گاست (${g.bolt_name || 'M22'})`);
          }
        }
      }
    }

    grpBrace.position.set(wp[0] + ux * tStartBr, wp[1] + uy * tStartBr, 0);
    grpBrace.rotation.z = Math.atan2(uy, ux);
    root.add(grpBrace);

    // ── لایه‌های مهندسی: خط آزاد خمش 2t + عرض مؤثر ویتمور 30° + نقطه کار W.P. ──
    const nx = -uy, ny = ux;
    const zOv = tg / 2 + 0.010;
    if (_opts.show2t && !isColOnly112) {
      const pB1 = [wp[0] + ux * tBend - nx * 0.36, wp[1] + uy * tBend - ny * 0.36, zOv];
      const pB2 = [wp[0] + ux * tBend + nx * 0.36, wp[1] + uy * tBend + ny * 0.36, zOv];
      _dashedLine(root, pB1, pB2, M.bendLine);
    }
    if (_opts.showWhitmore) {
      const wmHalf = Math.min(0.65, ((g.whitmore_width_mm || 500) / 1000) * 0.5);
      const tWmEnd = tStartBr + Lconn;
      const pW0L = [wp[0] + ux * tStartBr + nx * (bg.d * 0.5), wp[1] + uy * tStartBr + ny * (bg.d * 0.5), zOv];
      const pW0R = [wp[0] + ux * tStartBr - nx * (bg.d * 0.5), wp[1] + uy * tStartBr - ny * (bg.d * 0.5), zOv];
      const pW1L = [wp[0] + ux * tWmEnd + nx * wmHalf, wp[1] + uy * tWmEnd + ny * wmHalf, zOv];
      const pW1R = [wp[0] + ux * tWmEnd - nx * wmHalf, wp[1] + uy * tWmEnd - ny * wmHalf, zOv];
      _dashedLine(root, pW0L, pW1L, M.whitLine);
      _dashedLine(root, pW0R, pW1R, M.whitLine);
      _dashedLine(root, pW1L, pW1R, M.whitLine);
    }
    if (_opts.showWP) {
      _dashedLine(root, [wp[0], wp[1], zOv], [wp[0] + ux * (tStartBr + Lconn + 0.55), wp[1] + uy * (tStartBr + Lconn + 0.55), zOv], M.wpLine);
      const wpSphere = new THREE.Mesh(new THREE.SphereGeometry(0.022, 12, 12), M.wpDot);
      wpSphere.position.set(wp[0], wp[1], zOv);
      _tag(wpSphere, 'نقطه کار (W.P. — نقطه O شکل ۱۵-۱۰۸)', `تلاقی محورهای ستون، تیر و مهاربند | α=${ufm.alpha_mm || 0}, β=${ufm.beta_mm || 0}mm`, '#f43f5e');
      root.add(wpSphere);
    }

    labels.push(
      { pos: [xG0 + Lb * 0.55, yG0 + dirYSign * (Lc * 0.35), zOv + 0.05], text: `PL${g.gusset_thickness_mm}mm (${g.plate_steel || 'ST37'}) | aw_b=${awB}`, color: '#f59e0b' },
      { pos: [wp[0] + ux * (tStartBr + Lconn + 0.35), wp[1] + uy * (tStartBr + Lconn + 0.35), 0.12], text: `${g.brace_section} (T=${g.t_demand_kN}kN)`, color: '#38bdf8' }
    );
    if (_opts.show2t && !isColOnly112) {
      labels.push({ pos: [wp[0] + ux * tBend - nx * 0.25, wp[1] + uy * tBend - ny * 0.25, zOv + 0.04], text: `خط مفصل 2t=${Math.round(cl2t * 1000)}mm`, color: '#22c55e' });
    }
    return _finalize(root, labels, 1.45);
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

    // مهاربند پیوسته (زاویه +45°)
    const gCont = new THREE.Group();
    _buildBraceSegment(gCont, Larm * 2, xs.brace_section, M.braceSteel, bg.isBox, true, bg.d, bg.bf, bg.tf, bg.tw, tMid);
    gCont.position.set(-Larm * 0.707, -Larm * 0.707, 0);
    gCont.rotation.z = Math.PI / 4;
    _tag(gCont, `مهاربند پیوسته (${xs.brace_section})`, `T=${xs.t_demand_kN}kN`, '#38bdf8');
    root.add(gCont);

    // مهاربند قطع‌شده در دو طرف تقاطع (زاویه -45°)
    const gapHalf = bg.d * 0.72;
    for (const sgn of [-1, 1]) {
      const gCut = new THREE.Group();
      _buildBraceSegment(gCut, Larm - gapHalf, xs.brace_section, M.braceComp, bg.isBox, true, bg.d, bg.bf, bg.tf, bg.tw, tMid);
      const ang = sgn > 0 ? -Math.PI / 4 : (3 * Math.PI / 4);
      gCut.position.set(Math.cos(ang) * gapHalf, Math.sin(ang) * gapHalf, 0);
      gCut.rotation.z = ang;
      root.add(gCut);
    }

    // ورق وصله میانی (عبور از بین مقاطع)
    const gMid = new THREE.Group();
    _box(gMid, lCov * 0.92, bMid, tMid, M.gussetAmber, [0, 0, 0]);
    gMid.rotation.z = -Math.PI / 4;
    _tag(gMid, `ورق وصله میانی (${xs.mid_plate_spec || ''})`, 'شکل ۱۵-۱۱۰ / ۱۵-۱۱۱ اصغری', '#f59e0b');
    root.add(gMid);

    // دو ورق وصله پوششی برای تأمین ممان اینرسی (شکل ۱۵-۱۱۱ اصغری)
    if (!xs.is_tension_only && xs.cover_plate_t_mm > 0) {
      const gCov = new THREE.Group();
      for (const sz of [-1, 1]) {
        _box(gCov, lCov, bCov, tCov, M.reinfTeal, [0, 0, sz * (bg.bf * 0.5 + tCov * 0.5 + 0.004)]);
      }
      gCov.rotation.z = -Math.PI / 4;
      _tag(gCov, `ورق‌های پوششی (${xs.cover_plate_spec})`, `I_splice=${xs.i_splice_cm4} ≥ I_brace=${xs.i_brace_cm4} cm⁴`, '#14b8a6');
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

    // تیر پیوند + بخش خارج از پیوند
    if (isBox) {
      _box(root, totL, tf, bf, M.beamSteel, [0, db / 2 - tf / 2, 0]);
      _box(root, totL, tf, bf, M.beamSteel, [0, -db / 2 + tf / 2, 0]);
      _box(root, totL, hw, tw, M.beamSteel, [0, 0, bf / 2 - tw / 2]);
      _box(root, totL, hw, tw, M.beamSteel, [0, 0, -bf / 2 + tw / 2]);
    } else {
      _buildISection(root, totL, db, bf, tf, tw, M.beamSteel, 'x', [0, 0, 0],
        `تیر پیوند EBF (${d.section_name || ''})`, `e=${eLen}m | ${d.link_class} | φVn=${d.phi_vn_design_kN} kN`, '#38bdf8');
    }

    // سخت‌کننده‌های انتهایی (دو سر تیر پیوند — تمام‌عمق)
    const bEnd = Math.max(0.05, (d.end_stiffener_width_mm || 95) / 1000);
    const tEnd = Math.max(0.010, (d.end_stiffener_thickness_mm || 12) / 1000);
    for (const sx of [-eLen / 2, eLen / 2]) {
      for (const sz of [-1, 1]) {
        const zP = isBox ? (sz * (bf / 2 + bEnd / 2)) : (sz * (tw / 2 + bEnd / 2));
        _box(root, tEnd, hw, bEnd, M.angleOrange, [sx, 0, zP]);
      }
      // مهار جانبی دو سر پیوند (بند ۱۰-۳-۴-۳-۴-۲)
      _box(root, 0.06, 0.06, 0.34, M.reinfTeal, [sx, db / 2 + 0.03, -bf / 2 - 0.17]);
    }

    // سخت‌کننده‌های میانی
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

    // دو مهاربند واگرا متصل به زیر دو سر تیر پیوند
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
  // ۴. رسم ۲بعدی مهندسی SVG (برای سوییچ 2D/3D و فالبک آفلاین)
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
      <polygon points="148,117 390,117 390,152 295,265 148,265" fill="#f59e0b" fill-opacity="0.42" stroke="#fbbf24" stroke-width="2"/>
      <line x1="148" y1="117" x2="390" y2="117" stroke="#ef4444" stroke-width="4"/>
      <line x1="148" y1="117" x2="148" y2="265" stroke="${g.gusset_to_col_method === 'WELDED' ? '#ef4444' : '#facc15'}" stroke-width="4"/>
      <line x1="275" y1="192" x2="455" y2="312" stroke="#38bdf8" stroke-width="32" stroke-opacity="0.55"/>
      <line x1="100" y1="81" x2="465" y2="318" stroke="#f43f5e" stroke-width="1.3" stroke-dasharray="6,4"/>
      <circle cx="100" cy="81" r="5" fill="#f43f5e"/>
      <line x1="195" y1="245" x2="345" y2="130" stroke="#22c55e" stroke-width="2" stroke-dasharray="6,4"/>
      ${isBolted ? [0, 1, 2, 3].map((k) => `<circle cx="${295 + k * 24}" cy="${190 + k * 16}" r="4.5" fill="#facc15" stroke="#0f172a"/>`).join('') : ''}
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
      <rect x="245" y="105" width="110" height="90" fill="#14b8a6" fill-opacity="0.65" stroke="#2dd4bf" stroke-width="2"/>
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
