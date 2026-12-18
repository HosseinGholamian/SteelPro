/* ui_web/assets/three_viewers.js
   موتور نمایشگر تعاملی ۳بعدی Three.js + مدیریت یکپارچه ۳بعدی/۲بعدی، زوم/پَن، تمام‌صفحه (Fullscreen)
   و پنل غیرفعال «ویرایش دستی ابعاد و کنترل مجدد (به‌زودی)» روی ویوی اتصالات
*/

const ThreeViewers = (() => {
  const instances = new Map();

  // =========================================================================
  // ۱. کنترلر روان Orbit + Pan + Zoom (بدون وابستگی به OrbitControls خارجی)
  // =========================================================================
  class SmoothOrbit {
    constructor(camera, domEl, onChange) {
      this.camera = camera;
      this.domEl = domEl;
      this.onChange = onChange;

      this.target = new THREE.Vector3(0, 0, 0);
      this.spherical = new THREE.Spherical(2.8, Math.PI / 3.1, Math.PI / 4.2);
      this.desiredSpherical = this.spherical.clone();
      this.desiredTarget = this.target.clone();
      this.defaultSpherical = this.spherical.clone();
      this.defaultTarget = this.target.clone();

      this.minRadius = 0.35;
      this.maxRadius = 18.0;
      this._mode = null;
      this._sx = 0;
      this._sy = 0;

      this._bind();
      this.applyImmediate();
    }

    setDefaults(radius, phi, theta, targetVec) {
      this.defaultSpherical.set(radius, phi, theta);
      this.defaultTarget.copy(targetVec || new THREE.Vector3(0, 0, 0));
      this.reset(true);
    }

    setPreset(name) {
      const r = this.desiredSpherical.radius;
      if (name === 'iso') {
        this.desiredSpherical.set(this.defaultSpherical.radius, Math.PI / 3.0, Math.PI / 4.2);
        this.desiredTarget.copy(this.defaultTarget);
      } else if (name === 'front') {
        this.desiredSpherical.set(r, Math.PI / 2.0, 0.001);
      } else if (name === 'side') {
        this.desiredSpherical.set(r, Math.PI / 2.0, Math.PI / 2.0);
      } else if (name === 'top') {
        this.desiredSpherical.set(r, 0.06, 0.001);
      }
    }

    zoomBy(factor) {
      this.desiredSpherical.radius = Math.max(
        this.minRadius,
        Math.min(this.maxRadius, this.desiredSpherical.radius * factor)
      );
    }

    reset(immediate = false) {
      this.desiredSpherical.copy(this.defaultSpherical);
      this.desiredTarget.copy(this.defaultTarget);
      if (immediate) this.applyImmediate();
    }

    applyImmediate() {
      this.spherical.copy(this.desiredSpherical);
      this.target.copy(this.desiredTarget);
      this._syncCamera();
    }

    update() {
      const damp = 0.16;
      const dR = this.desiredSpherical.radius - this.spherical.radius;
      const dP = this.desiredSpherical.phi - this.spherical.phi;
      const dT = this.desiredSpherical.theta - this.spherical.theta;
      const dTarget = this.desiredTarget.distanceTo(this.target);

      if (Math.abs(dR) + Math.abs(dP) + Math.abs(dT) + dTarget < 1e-4) return false;
      this.spherical.radius += dR * damp;
      this.spherical.phi += dP * damp;
      this.spherical.theta += dT * damp;
      this.target.lerp(this.desiredTarget, damp);
      this._syncCamera();
      return true;
    }

    _syncCamera() {
      const offset = new THREE.Vector3().setFromSpherical(this.spherical);
      this.camera.position.copy(this.target).add(offset);
      this.camera.lookAt(this.target);
      this.camera.updateMatrix();
      if (this.onChange) this.onChange();
    }

    _bind() {
      this.domEl.addEventListener('contextmenu', (e) => e.preventDefault());
      this.domEl.addEventListener('mousedown', (e) => {
        if (e.button === 2 || e.shiftKey || e.button === 1) this._mode = 'pan';
        else if (e.button === 0) this._mode = 'orbit';
        this._sx = e.clientX;
        this._sy = e.clientY;
      });
      window.addEventListener('mouseup', () => { this._mode = null; });
      window.addEventListener('mousemove', (e) => {
        if (!this._mode) return;
        const dx = e.clientX - this._sx;
        const dy = e.clientY - this._sy;
        this._sx = e.clientX;
        this._sy = e.clientY;

        if (this._mode === 'orbit') {
          this.desiredSpherical.theta -= dx * 0.008;
          this.desiredSpherical.phi = Math.max(0.05, Math.min(Math.PI - 0.05, this.desiredSpherical.phi - dy * 0.008));
        } else if (this._mode === 'pan') {
          const panScale = this.desiredSpherical.radius * 0.0018;
          const right = new THREE.Vector3();
          const up = new THREE.Vector3();
          this.camera.updateMatrix();
          this.camera.matrix.extractBasis(right, up, new THREE.Vector3());
          this.desiredTarget.addScaledVector(right, -dx * panScale);
          this.desiredTarget.addScaledVector(up, dy * panScale);
        }
      });
      this.domEl.addEventListener('wheel', (e) => {
        e.preventDefault();
        this.zoomBy(e.deltaY > 0 ? 1.12 : 0.89);
      }, { passive: false });
      this.domEl.addEventListener('dblclick', () => this.reset(false));
    }
  }

  // =========================================================================
  // ۲. ابزارهای ساخت هندسه و متریال فولادی PBR در Three.js
  // =========================================================================
  function _getMaterials() {
    const isLight = document.body.classList.contains('light');
    return {
      colSteel: new THREE.MeshStandardMaterial({ color: 0x475569, metalness: 0.62, roughness: 0.36 }),
      colGlass: new THREE.MeshStandardMaterial({ color: 0x38bdf8, metalness: 0.35, roughness: 0.25, transparent: true, opacity: 0.32, side: THREE.DoubleSide }),
      beamSteel: new THREE.MeshStandardMaterial({ color: 0x2563eb, metalness: 0.55, roughness: 0.38 }),
      plateOrange: new THREE.MeshStandardMaterial({ color: 0xf97316, metalness: 0.45, roughness: 0.35 }),
      plateAmber: new THREE.MeshStandardMaterial({ color: 0xf59e0b, metalness: 0.45, roughness: 0.38 }),
      plateGreen: new THREE.MeshStandardMaterial({ color: 0x10b981, metalness: 0.45, roughness: 0.38 }),
      weldRed: new THREE.MeshStandardMaterial({ color: 0xef4444, metalness: 0.3, roughness: 0.45, emissive: 0x7f1d1d, emissiveIntensity: 0.35 }),
      boltMat: new THREE.MeshStandardMaterial({ color: 0xe2e8f0, metalness: 0.85, roughness: 0.22 }),
      braceMat: new THREE.MeshStandardMaterial({ color: 0x0ea5e9, metalness: 0.58, roughness: 0.34 }),
      okGlow: new THREE.MeshStandardMaterial({ color: 0x10b981, transparent: true, opacity: 0.42, emissive: 0x059669, emissiveIntensity: 0.35 }),
      ngGlow: new THREE.MeshStandardMaterial({ color: 0xef4444, transparent: true, opacity: 0.48, emissive: 0xb91c1c, emissiveIntensity: 0.4 }),
      edgeCol: isLight ? 0x0f172a : 0x94a3b8,
    };
  }

  function _addMesh(group, geom, mat, pos = [0, 0, 0], rot = [0, 0, 0], edgeColor = null) {
    const m = new THREE.Mesh(geom, mat);
    m.position.set(pos[0], pos[1], pos[2]);
    m.rotation.set(rot[0], rot[1], rot[2]);
    group.add(m);
    if (edgeColor !== null) {
      const edges = new THREE.LineSegments(
        new THREE.EdgesGeometry(geom, 22),
        new THREE.LineBasicMaterial({ color: edgeColor, transparent: true, opacity: 0.38 })
      );
      m.add(edges);
    }
    return m;
  }

  function _addBox(group, w, h, d, mat, pos, edgeColor = 0x0f172a) {
    return _addMesh(group, new THREE.BoxGeometry(w, h, d), mat, pos, [0, 0, 0], edgeColor);
  }

  function _addBolt(group, x, y, z, r, len, axis, mat) {
    const geom = new THREE.CylinderGeometry(r, r, len, 6);
    const rot = axis === 'x' ? [0, 0, Math.PI / 2] : (axis === 'z' ? [Math.PI / 2, 0, 0] : [0, 0, 0]);
    return _addMesh(group, geom, mat, [x, y, z], rot, null);
  }

  function _lin(a, b, n) {
    if (n <= 1) return [(a + b) / 2];
    return Array.from({ length: n }, (_, i) => a + (b - a) * (i / (n - 1)));
  }

  function _buildISection(group, length, d, bf, tf, tw, mat, startX, edgeCol) {
    const hw = Math.max(0.02, d - 2 * tf);
    const cx = startX + length / 2;
    _addBox(group, length, tf, bf, mat, [cx, d / 2 - tf / 2, 0], edgeCol);
    _addBox(group, length, tf, bf, mat, [cx, -d / 2 + tf / 2, 0], edgeCol);
    _addBox(group, length, hw, tw, mat, [cx, 0, 0], edgeCol);
  }

  function _buildRBSFlangeMesh(length, bf, tf, a, b, c, mat, yPos, edgeCol) {
    const sh = new THREE.Shape();
    const hb = bf / 2;
    sh.moveTo(0, -hb);
    sh.lineTo(a, -hb);
    sh.quadraticCurveTo(a + b / 2, -hb + c * 1.85, a + b, -hb);
    sh.lineTo(length, -hb);
    sh.lineTo(length, hb);
    sh.lineTo(a + b, hb);
    sh.quadraticCurveTo(a + b / 2, hb - c * 1.85, a, hb);
    sh.lineTo(0, hb);
    sh.closePath();

    const geom = new THREE.ExtrudeGeometry(sh, { depth: tf, bevelEnabled: false, curveSegments: 20 });
    geom.rotateX(Math.PI / 2);
    const m = new THREE.Mesh(geom, mat);
    m.position.set(0, yPos + tf / 2, 0);
    m.add(new THREE.LineSegments(
      new THREE.EdgesGeometry(geom, 22),
      new THREE.LineBasicMaterial({ color: edgeCol, transparent: true, opacity: 0.35 })
    ));
    return m;
  }

  function _buildHollowBoxMesh(w, h, d, tw, tf, mat, edgeCol) {
    const sh = new THREE.Shape();
    sh.moveTo(-w / 2, -d / 2); sh.lineTo(w / 2, -d / 2);
    sh.lineTo(w / 2, d / 2); sh.lineTo(-w / 2, d / 2);
    sh.closePath();
    if (w > 2 * tw && d > 2 * tf) {
      const hole = new THREE.Path();
      hole.moveTo(-w / 2 + tw, -d / 2 + tf); hole.lineTo(w / 2 - tw, -d / 2 + tf);
      hole.lineTo(w / 2 - tw, d / 2 - tf); hole.lineTo(-w / 2 + tw, d / 2 - tf);
      hole.closePath();
      sh.holes.push(hole);
    }
    const geom = new THREE.ExtrudeGeometry(sh, { depth: h, bevelEnabled: false });
    geom.rotateX(-Math.PI / 2);
    geom.translate(0, -h / 2, 0);
    const m = new THREE.Mesh(geom, mat);
    m.add(new THREE.LineSegments(
      new THREE.EdgesGeometry(geom, 20),
      new THREE.LineBasicMaterial({ color: edgeCol, transparent: true, opacity: 0.45 })
    ));
    return m;
  }

  function _buildDiaphragmWithHole(iw, id, t, holeR, mat, yPos, edgeCol) {
    const sh = new THREE.Shape();
    sh.moveTo(-iw / 2, -id / 2); sh.lineTo(iw / 2, -id / 2);
    sh.lineTo(iw / 2, id / 2); sh.lineTo(-iw / 2, id / 2);
    sh.closePath();
    if (holeR > 0 && holeR < Math.min(iw, id) * 0.4) {
      const h = new THREE.Path();
      h.absarc(0, 0, holeR, 0, Math.PI * 2, true);
      sh.holes.push(h);
    }
    const geom = new THREE.ExtrudeGeometry(sh, { depth: t, bevelEnabled: false, curveSegments: 24 });
    geom.rotateX(-Math.PI / 2);
    geom.translate(0, yPos - t / 2, 0);
    const m = new THREE.Mesh(geom, mat);
    m.add(new THREE.LineSegments(
      new THREE.EdgesGeometry(geom, 22),
      new THREE.LineBasicMaterial({ color: edgeCol, transparent: true, opacity: 0.45 })
    ));
    return m;
  }


  // ساخت دقیق ستون عمودی در امتداد محور Y برای همه خانواده‌ها (BOX / I-H / CRS / DOUBLE_I / PIPE)
  function _buildVerticalColumnMesh(family, d, bf, tf, tw, h, mat, edgeCol, gap = 0.02, sec2 = null) {
    const g = new THREE.Group();
    const fam = String(family || 'BOX').toUpperCase();

    const addVerticalI = (di, bfi, tfi, twi, rotY = 0, offZ = 0) => {
      const ig = new THREE.Group();
      const hwi = Math.max(0.02, di - 2 * tfi);
      _addBox(ig, tfi, h, bfi, mat, [-di / 2 + tfi / 2, 0, 0], edgeCol);
      _addBox(ig, tfi, h, bfi, mat, [di / 2 - tfi / 2, 0, 0], edgeCol);
      _addBox(ig, hwi, h, twi, mat, [0, 0, 0], edgeCol);
      ig.rotation.y = rotY;
      ig.position.z = offZ;
      g.add(ig);
    };

    if (fam === 'BOX') {
      g.add(_buildHollowBoxMesh(d, h, bf, tw, tf, mat, edgeCol));
    } else if (fam === 'CRS' || fam === 'CRS_ASYM' || fam === 'CRS_GENERAL') {
      const d2 = (sec2 && sec2.d > 0) ? sec2.d : d;
      const bf2 = (sec2 && sec2.bf > 0) ? sec2.bf : bf;
      const tf2 = (sec2 && sec2.tf > 0) ? sec2.tf : tf;
      const tw2 = (sec2 && sec2.tw > 0) ? sec2.tw : tw;
      addVerticalI(d, bf, tf, tw, 0, 0);
      addVerticalI(d2, bf2, tf2, tw2, Math.PI / 2, 0);
    } else if (fam === 'DOUBLE_I') {
      const zOff = bf / 2 + gap / 2;
      addVerticalI(d, bf, tf, tw, 0, -zOff);
      addVerticalI(d, bf, tf, tw, 0, zOff);
    } else if (fam === 'PIPE') {
      const sh = new THREE.Shape();
      sh.absarc(0, 0, d / 2, 0, Math.PI * 2, false);
      if (d / 2 > tw) {
        const hole = new THREE.Path();
        hole.absarc(0, 0, d / 2 - tw, 0, Math.PI * 2, true);
        sh.holes.push(hole);
      }
      const geom = new THREE.ExtrudeGeometry(sh, { depth: h, bevelEnabled: false, curveSegments: 32 });
      geom.rotateX(-Math.PI / 2);
      geom.translate(0, -h / 2, 0);
      _addMesh(g, geom, mat, [0, 0, 0], [0, 0, 0], edgeCol);
    } else {
      addVerticalI(d, bf, tf, tw, 0, 0);
    }
    return g;
  }

  // =========================================================================
  // ۳. سازنده‌های ۳بعدی اختصاصی برای ۶ نمایشگر سازه‌ای
  // =========================================================================
  function _buildConnection3D(grp) {
    const M = _getMaterials();
    const root = new THREE.Group();
    const labels = [];
    const r = grp.design || {};
    const dims = grp.beam_dims || { d_mm: 450, bf_mm: 200, tf_mm: 15, tw_mm: 10 };
    const fl = r.flange_connection || {};
    const wb = r.web_connection || {};

    const S = 0.001;
    const d = Math.max(0.22, dims.d_mm * S);
    const bf = Math.max(0.12, dims.bf_mm * S);
    const tf = Math.max(0.01, dims.tf_mm * S);
    const tw = Math.max(0.008, dims.tw_mm * S);

    const cd = grp.col_dims || { family: 'BOX', d_mm: Math.max(320, dims.bf_mm * 1.45), bf_mm: Math.max(320, dims.bf_mm * 1.45), tf_mm: 20, tw_mm: 20 };
    const colFam = String(cd.family || 'BOX').toUpperCase();
    const colD = Math.max(0.28, (cd.d_mm || 400) * S);
    const colBf = Math.max(0.24, (cd.bf_mm || 350) * S);
    const colTf = Math.max(0.014, (cd.tf_mm || 20) * S);
    const colTw = Math.max(0.012, (cd.tw_mm || 16) * S);
    const colH = Math.max(1.25, d * 2.45);

    const colSec2 = (colFam === 'CRS_ASYM') ? { d: Math.max(0.18, (cd.d2_mm || cd.d_mm || 400) * S), bf: Math.max(0.14, (cd.bf2_mm || cd.bf_mm || 250) * S), tf: Math.max(0.01, (cd.tf2_mm || cd.tf_mm || 16) * S), tw: Math.max(0.008, (cd.tw2_mm || cd.tw_mm || 12) * S) } : null;
    const colMesh = _buildVerticalColumnMesh(colFam, colD, colBf, colTf, colTw, colH, M.colSteel, M.edgeCol, 0.02, colSec2);
    colMesh.position.set(-colD / 2, 0, 0);
    root.add(colMesh);

    const cpT = Math.max(0.014, tf * 0.9);
    if (colFam === 'BOX') {
      const cpTop = _buildDiaphragmWithHole(Math.max(0.06, colD - 2 * colTw), Math.max(0.06, colBf - 2 * colTf), cpT, 0.025, M.plateOrange, d / 2 - tf / 2, M.edgeCol);
      cpTop.position.x = -colD / 2;
      const cpBot = _buildDiaphragmWithHole(Math.max(0.06, colD - 2 * colTw), Math.max(0.06, colBf - 2 * colTf), cpT, 0.025, M.plateOrange, -d / 2 + tf / 2, M.edgeCol);
      cpBot.position.x = -colD / 2;
      root.add(cpTop, cpBot);
    } else if (colFam === 'I' || colFam === 'H') {
      const wcp = Math.max(0.04, (colBf - colTw) / 2 - 0.008);
      for (const sy of [-1, 1]) for (const sz of [-1, 1]) {
        _addBox(root, Math.max(0.05, colD - 2 * colTf), cpT, wcp, M.plateOrange, [-colD / 2, sy * (d / 2 - tf / 2), sz * (colTw / 2 + wcp / 2 + 0.003)], M.edgeCol);
      }
    }

    let beamLen = Math.max(d * 2.4, (r.sh_m || 0) + d * 1.15, 1.1);
    if (r.conn_type === 'TREE_SPLICE') {
      beamLen = Math.max(beamLen, ((fl.stub_length_mm || 900) + (fl.plate_total_length_mm || 500) * 0.7 + 250) * S);
    }
    const gap = (r.conn_type === 'WFP' || r.conn_type === 'BFP') ? 0.015 : 0.0;

    if (r.conn_type === 'RBS') {
      const a = (r.geometry.a_mm || 120) * S;
      const b = (r.geometry.b_mm || 280) * S;
      const c = Math.min(bf * 0.35, (r.geometry.c_mm || 40) * S);
      _addBox(root, beamLen, Math.max(0.04, d - 2 * tf), tw, M.beamSteel, [beamLen / 2, 0, 0], M.edgeCol);
      root.add(_buildRBSFlangeMesh(beamLen, bf, tf, a, b, c, M.beamSteel, d / 2 - tf / 2, M.edgeCol));
      root.add(_buildRBSFlangeMesh(beamLen, bf, tf, a, b, c, M.beamSteel, -d / 2 + tf / 2, M.edgeCol));
      _addBox(root, 0.016, tf * 1.18, bf * 1.02, M.weldRed, [0.008, d / 2 - tf / 2, 0], null);
      _addBox(root, 0.016, tf * 1.18, bf * 1.02, M.weldRed, [0.008, -d / 2 + tf / 2, 0], null);

      const hwp = Math.min(d - 2 * tf - 0.02, (wb.plate_height_mm || dims.d_mm * 0.72) * S);
      const wwp = (wb.plate_width_mm || 120) * S;
      const twp = Math.max(0.01, (wb.plate_thickness_mm || 12) * S);
      _addBox(root, wwp, hwp, twp, M.plateGreen, [wwp / 2, 0, tw / 2 + twp / 2], M.edgeCol);
      const nr = wb.bolt_rows || wb.bolt_count || 4, nc = wb.bolt_cols || 1;
      for (const bx of _lin(wwp * 0.35, wwp * 0.78, nc)) {
        for (const by of _lin(-hwp * 0.38, hwp * 0.38, nr)) {
          _addBolt(root, bx, by, tw / 2 + twp / 2, 0.014, tw + twp + 0.035, 'z', M.boltMat);
        }
      }
      labels.push(
        { pos: [a + b / 2, d / 2 + 0.08, 0], text: `RBS Cut: a=${r.geometry.a_mm} b=${r.geometry.b_mm} c=${r.geometry.c_mm}mm`, color: '#f87171' },
        { pos: [wwp * 0.6, 0, bf * 0.6], text: `Web: ${wb.bolt_count || 0}×${wb.bolt_type || ''} PL${wb.plate_thickness_mm || 0}mm`, color: '#34d399' },
        { pos: [beamLen * 0.82, d / 2 + 0.04, 0], text: `${grp.beam_section} (d=${dims.d_mm})`, color: '#38bdf8' }
      );

    } else if (r.conn_type === 'TREE_SPLICE') {
      const stub = (fl.stub_length_mm || 900) * S;
      const lsp = (fl.plate_total_length_mm || 520) * S;
      const tpt = Math.max(0.01, (fl.tp_top_mm || 20) * S);
      const tpb = Math.max(0.008, (fl.tp_bottom_mm || 15) * S);
      const wtop = (fl.width_top_mm || dims.bf_mm) * S;
      const wbot = Math.max(0.03, (fl.width_bottom_each_mm || (dims.bf_mm - dims.tw_mm) / 2 - 20) * S);

      _buildISection(root, Math.max(0.1, stub - 0.008), d, bf, tf, tw, M.beamSteel, 0, M.edgeCol);
      _buildISection(root, Math.max(0.25, beamLen - stub - 0.008), d, bf, tf, tw, M.beamSteel, stub + 0.008, M.edgeCol);
      _addBox(root, 0.016, tf * 1.18, bf * 1.02, M.weldRed, [0.008, d / 2 - tf / 2, 0], null);
      _addBox(root, 0.016, tf * 1.18, bf * 1.02, M.weldRed, [0.008, -d / 2 + tf / 2, 0], null);

      _addBox(root, lsp, tpt, wtop, M.plateOrange, [stub, d / 2 + tpt / 2, 0], M.edgeCol);
      _addBox(root, lsp, tpt, wtop, M.plateOrange, [stub, -d / 2 - tpt / 2, 0], M.edgeCol);
      for (const sz of [-1, 1]) {
        const zIn = sz * (tw / 2 + 0.012 + wbot / 2);
        _addBox(root, lsp, tpb, wbot, M.plateAmber, [stub, d / 2 - tf - tpb / 2, zIn], M.edgeCol);
        _addBox(root, lsp, tpb, wbot, M.plateAmber, [stub, -d / 2 + tf + tpb / 2, zIn], M.edgeCol);
      }

      const nSide = Math.max(2, Math.min(12, Math.round((fl.n_bolts_per_side || 6) / 2)));
      const bRad = Math.max(0.01, ((fl.bolt_diameter_mm || 24) * S) * 0.65);
      const bXs = [..._lin(stub - lsp * 0.44, stub - 0.045, nSide), ..._lin(stub + 0.045, stub + lsp * 0.44, nSide)];
      for (const bx of bXs) {
        for (const sz of [-1, 1]) {
          const bz = sz * Math.max(tw / 2 + 0.025, bf * 0.30);
          _addBolt(root, bx, d / 2 + (tpt - tpb - tf) / 2, bz, bRad, tpt + tf + tpb + 0.032, 'y', M.boltMat);
          _addBolt(root, bx, -d / 2 - (tpt - tpb - tf) / 2, bz, bRad, tpt + tf + tpb + 0.032, 'y', M.boltMat);
        }
      }

      const hws = Math.min(d - 2 * tf - 2 * tpb - 0.02, (wb.splice_plate_height_mm || dims.d_mm * 0.62) * S);
      const wws = (wb.splice_plate_total_width_mm || 300) * S;
      const tws = Math.max(0.008, (wb.splice_plate_thickness_mm || 10) * S);
      _addBox(root, wws, hws, tws, M.plateGreen, [stub, 0, tw / 2 + tws / 2], M.edgeCol);
      _addBox(root, wws, hws, tws, M.plateGreen, [stub, 0, -tw / 2 - tws / 2], M.edgeCol);

      const nr = Math.min(8, wb.bolt_rows_per_side || 4);
      const nc = Math.min(4, wb.bolt_cols_per_side || 2);
      const wXs = [..._lin(stub - wws * 0.40, stub - 0.04, nc), ..._lin(stub + 0.04, stub + wws * 0.40, nc)];
      for (const bx of wXs) {
        for (const by of _lin(-hws * 0.37, hws * 0.37, nr)) {
          _addBolt(root, bx, by, 0, 0.012, tw + 2 * tws + 0.032, 'z', M.boltMat);
        }
      }

      labels.push(
        { pos: [stub, d / 2 + tpt + 0.09, 0], text: `Flange PL t=${fl.tp_top_mm}/${fl.tp_bottom_mm}mm | ${fl.n_bolts_per_side}×${fl.bolt_type}/side`, color: '#fb923c' },
        { pos: [stub / 2, -d / 2 - 0.10, 0], text: `L_stub = ${fl.stub_length_cm || 0} cm`, color: '#38bdf8' },
        { pos: [stub, 0, bf * 0.65], text: `Web: 2×PL${wb.splice_plate_thickness_mm || 0} (${nr}×${nc} ${wb.bolt_type || ''})`, color: '#34d399' }
      );

    } else if (r.conn_type === 'BFP') {
      _buildISection(root, beamLen - gap, d, bf, tf, tw, M.beamSteel, gap, M.edgeCol);
      const lp = (fl.plate_length_mm || dims.d_mm * 0.85) * S;
      const tp = Math.max(0.012, (fl.plate_thickness_mm || 20) * S);
      const bfa = (fl.plate_width_mm || dims.bf_mm) * S;
      _addBox(root, lp, tp, bfa, M.plateOrange, [lp / 2, d / 2 + tp / 2, 0], M.edgeCol);
      _addBox(root, lp, tp, bfa, M.plateOrange, [lp / 2, -d / 2 - tp / 2, 0], M.edgeCol);
      _addBox(root, 0.016, tp * 1.15, bfa, M.weldRed, [0.008, d / 2 + tp / 2, 0], null);
      _addBox(root, 0.016, tp * 1.15, bfa, M.weldRed, [0.008, -d / 2 - tp / 2, 0], null);

      const nr = Math.min(8, fl.bolt_rows || 4);
      for (const bx of _lin(0.06, lp - 0.045, nr)) {
        for (const sz of [-1, 1]) {
          _addBolt(root, bx, d / 2 + (tp - tf) / 2, sz * bf * 0.30, 0.015, tp + tf + 0.032, 'y', M.boltMat);
          _addBolt(root, bx, -d / 2 - (tp - tf) / 2, sz * bf * 0.30, 0.015, tp + tf + 0.032, 'y', M.boltMat);
        }
      }
      const hwp = Math.min(d - 2 * tf - 0.02, (wb.plate_height_mm || dims.d_mm * 0.72) * S);
      const wwp = (wb.plate_width_mm || 120) * S;
      const twp = Math.max(0.01, (wb.plate_thickness_mm || 12) * S);
      _addBox(root, wwp, hwp, twp, M.plateGreen, [wwp / 2, 0, tw / 2 + twp / 2], M.edgeCol);
      for (const by of _lin(-hwp * 0.36, hwp * 0.36, wb.bolt_count || 4)) {
        _addBolt(root, wwp * 0.6, by, tw / 2 + twp / 2, 0.013, tw + twp + 0.032, 'z', M.boltMat);
      }
      labels.push(
        { pos: [lp * 0.55, d / 2 + tp + 0.09, 0], text: `BFP: PL ${fl.plate_length_mm}×${fl.plate_thickness_mm}mm | ${fl.total_bolt_count}×${fl.bolt_type}`, color: '#fb923c' },
        { pos: [wwp * 0.7, 0, bf * 0.6], text: `Web: ${wb.bolt_count}×${wb.bolt_type} PL${wb.plate_thickness_mm}mm`, color: '#34d399' }
      );

    } else {
      // WFP
      _buildISection(root, beamLen - gap, d, bf, tf, tw, M.beamSteel, gap, M.edgeCol);
      const pt = fl.plate_top || {}, pb = fl.plate_bottom || {};
      const lf = (pt.L_final_mm || dims.d_mm * 0.85) * S;
      const ta = Math.max(0.01, (pt.t_mm || 16) * S);
      const tb = Math.max(0.01, (pb.t_mm || 16) * S);
      const b1 = (pt.b1_mm || dims.bf_mm * 0.72) * S;
      const b2 = (pt.b2_mm || dims.bf_mm * 0.95) * S;
      const b3 = (pb.b3_mm || dims.bf_mm + 40) * S;

      const lp = Math.min(lf * 0.35, (pt.lp_mm || 120) * S);
      const shTop = new THREE.Shape();
      shTop.moveTo(0, -b2 / 2); shTop.lineTo(lp, -b1 / 2); shTop.lineTo(lf, -b1 / 2);
      shTop.lineTo(lf, b1 / 2); shTop.lineTo(lp, b1 / 2); shTop.lineTo(0, b2 / 2);
      shTop.closePath();
      const gTop = new THREE.ExtrudeGeometry(shTop, { depth: ta, bevelEnabled: false });
      gTop.rotateX(Math.PI / 2);
      const mTop = new THREE.Mesh(gTop, M.plateOrange);
      mTop.position.set(0, d / 2 + ta, 0);
      mTop.add(new THREE.LineSegments(new THREE.EdgesGeometry(gTop, 22), new THREE.LineBasicMaterial({ color: M.edgeCol, transparent: true, opacity: 0.4 })));
      root.add(mTop);

      _addBox(root, lf, tb, b3, M.plateOrange, [lf / 2, -d / 2 - tb / 2, 0], M.edgeCol);
      for (const sz of [-1, 1]) {
        _addBox(root, Math.max(0.05, lf - lp), 0.014, 0.014, M.weldRed, [lp + (lf - lp) / 2, d / 2 + 0.007, sz * (b1 / 2 + 0.005)], null);
        _addBox(root, Math.max(0.05, lf - 0.02), 0.014, 0.014, M.weldRed, [0.02 + (lf - 0.02) / 2, -d / 2 - 0.007, sz * (bf / 2 + 0.006)], null);
      }
      const hang = Math.min(d - 2 * tf - 0.02, (wb.length_mm || dims.d_mm * 0.65) * S);
      const leg = (wb.leg_mm || 80) * S;
      for (const sz of [-1, 1]) {
        _addBox(root, leg, hang, 0.012, M.plateGreen, [leg / 2, 0, sz * (tw / 2 + 0.006)], M.edgeCol);
        _addBox(root, 0.012, hang, leg, M.plateGreen, [0.006, 0, sz * (tw / 2 + leg / 2)], M.edgeCol);
      }
      labels.push(
        { pos: [lf * 0.55, d / 2 + ta + 0.09, 0], text: `Top PL: L=${pt.L_final_mm} t=${pt.t_mm}mm (aw=${pt.weld_aw_mm})`, color: '#fb923c' },
        { pos: [lf * 0.55, -d / 2 - tb - 0.09, 0], text: `Bot PL: t=${pb.t_mm} b=${pb.b3_mm}mm (aw=${pb.weld_aw_mm})`, color: '#fb923c' },
        { pos: [leg, 0, bf * 0.65], text: `Web: 2${wb.selected_profile || ''} L=${wb.length_mm}mm`, color: '#34d399' }
      );
    }

    const box = new THREE.Box3().setFromObject(root);
    const center = box.getCenter(new THREE.Vector3());
    root.position.sub(center);
    for (const lb of labels) {
      lb.pos = [lb.pos[0] - center.x, lb.pos[1] - center.y, lb.pos[2] - center.z];
    }
    const size = box.getSize(new THREE.Vector3());
    return { root, labels, radius: Math.max(size.x, size.y, size.z) * 1.48 };
  }

  function _buildPanelZone3D(row) {
    const M = _getMaterials();
    const root = new THREE.Group();
    const labels = [];
    const cd = row.col_dims || { family: 'BOX', d_mm: 400, bf_mm: 400, tf_mm: 20, tw_mm: 20, beam_d_mm: 450 };
    const S = 0.001;
    const isBox = cd.family === 'BOX';
    const dc = Math.max(0.25, cd.d_mm * S);
    const bfc = Math.max(0.25, cd.bf_mm * S);
    const tfc = Math.max(0.015, cd.tf_mm * S);
    const twc = Math.max(0.012, cd.tw_mm * S);
    const db = Math.max(0.25, cd.beam_d_mm * S);
    const colH = Math.max(1.2, db * 2.4);

    const tCp = (row.t_continuity_max_mm || 0) * S;
    const tDp = Math.max(row.t_doubler_each_X_mm || 0, row.t_doubler_each_Y_mm || 0) * S;
    const wallUp = isBox && ((row.box_pz_wall_X_mm || 0) > 0 || (row.box_pz_wall_Y_mm || 0) > 0);

    const fam = String(cd.family || 'BOX').toUpperCase();
    if (fam === 'BOX') {
      root.add(_buildHollowBoxMesh(dc, colH, bfc, twc, tfc, M.colGlass, M.edgeCol));
      if (wallUp) {
        const wMat = M.plateAmber.clone();
        wMat.transparent = true;
        wMat.opacity = 0.45;
        root.add(_buildHollowBoxMesh(dc + 0.008, db + 0.16, bfc + 0.008, twc * 1.25, tfc * 1.25, wMat, M.edgeCol));
        labels.push({ pos: [-dc * 0.65, 0, bfc * 0.6], text: `BOX Wall -> ${Math.max(row.box_pz_wall_X_mm || 0, row.box_pz_wall_Y_mm || 0)}mm (No Ext. DP)`, color: '#fbbf24' });
      }
      if (tCp > 0) {
        const iw = Math.max(0.08, dc - 2 * twc);
        const id = Math.max(0.08, bfc - 2 * tfc);
        root.add(_buildDiaphragmWithHole(iw, id, tCp, Math.min(iw, id) * 0.16, M.plateOrange, db / 2, M.edgeCol));
        root.add(_buildDiaphragmWithHole(iw, id, tCp, Math.min(iw, id) * 0.16, M.plateOrange, -db / 2, M.edgeCol));
        labels.push({ pos: [0, db / 2 + 0.09, 0], text: `Internal Diaphragm 2×PL${row.t_continuity_max_mm}mm (Ø40 Hole)`, color: '#fb923c' });
      }
    } else if (fam === 'CRS' || fam === 'CRS_ASYM' || fam === 'CRS_GENERAL') {
      const pzSec2 = (fam === 'CRS_ASYM') ? { d: Math.max(0.18, (cd.d2_mm || cd.d_mm || 400) * S), bf: Math.max(0.14, (cd.bf2_mm || cd.bf_mm || 250) * S), tf: Math.max(0.01, (cd.tf2_mm || cd.tf_mm || 16) * S), tw: Math.max(0.008, (cd.tw2_mm || cd.tw_mm || 12) * S) } : null;
      root.add(_buildVerticalColumnMesh(fam, dc, bfc, tfc, twc, colH, M.colSteel, M.edgeCol, 0.02, pzSec2));
      if (tDp > 0) {
        const dpH = db + 0.18;
        const arm = Math.max(0.04, (dc - bfc) / 2 - tfc);
        for (const sx of [-1, 1]) for (const sz of [-1, 1]) {
          _addBox(root, arm, dpH, tDp, M.plateAmber, [sx * (bfc / 2 + arm / 2), 0, sz * (twc / 2 + tDp / 2 + 0.002)], M.edgeCol);
        }
        labels.push({ pos: [0, 0, dc * 0.58], text: `CRS Web Doubler: PL ${row.t_doubler_each_X_mm}/${row.t_doubler_each_Y_mm}mm`, color: '#fbbf24' });
      }
      if (tCp > 0) {
        const qW = Math.max(0.04, (bfc - twc) / 2 - 0.008);
        for (const sy of [-1, 1]) for (const sx of [-1, 1]) for (const sz of [-1, 1]) {
          _addBox(root, qW, tCp, qW, M.plateOrange, [sx * (twc / 2 + qW / 2 + 0.004), sy * (db / 2 - 0.01), sz * (twc / 2 + qW / 2 + 0.004)], M.edgeCol);
        }
        labels.push({ pos: [0, db / 2 + 0.09, 0], text: `CRS Continuity PL: 4×PL${row.t_continuity_max_mm}mm`, color: '#fb923c' });
      }
    } else {
      root.add(_buildVerticalColumnMesh(fam, dc, bfc, tfc, twc, colH, M.colSteel, M.edgeCol));
      if (tDp > 0) {
        const dpH = db + 0.18;
        _addBox(root, Math.max(0.04, dc - 2 * tfc - 0.01), dpH, tDp, M.plateAmber, [0, 0, twc / 2 + tDp / 2 + 0.002], M.edgeCol);
        _addBox(root, Math.max(0.04, dc - 2 * tfc - 0.01), dpH, tDp, M.plateAmber, [0, 0, -twc / 2 - tDp / 2 - 0.002], M.edgeCol);
        labels.push({ pos: [0, 0, bfc * 0.58], text: `Web Doubler: PL ${row.t_doubler_each_X_mm}/${row.t_doubler_each_Y_mm}mm`, color: '#fbbf24' });
      }
      if (tCp > 0) {
        for (const sy of [-1, 1]) for (const sz of [-1, 1]) {
          const wcp = Math.max(0.04, (bfc - twc) / 2 - 0.01);
          _addBox(root, Math.max(0.04, dc - 2 * tfc), tCp, wcp, M.plateOrange, [0, sy * (db / 2 - 0.01), sz * (twc / 2 + wcp / 2 + 0.004)], M.edgeCol);
        }
        labels.push({ pos: [0, db / 2 + 0.09, 0], text: `Continuity PL: 2×PL${row.t_continuity_max_mm}mm`, color: '#fb923c' });
      }
    }

    _buildISection(root, Math.max(0.45, db * 1.15), db, Math.min(bfc * 0.72, db * 0.45), 0.018, 0.012, M.beamSteel, dc / 2, M.edgeCol);
    const box = new THREE.Box3().setFromObject(root);
    const c = box.getCenter(new THREE.Vector3());
    root.position.sub(c);
    for (const lb of labels) lb.pos = [lb.pos[0] - c.x, lb.pos[1] - c.y, lb.pos[2] - c.z];
    const sz = box.getSize(new THREE.Vector3());
    return { root, labels, radius: Math.max(sz.x, sz.y, sz.z) * 1.45 };
  }

  function _buildSCWB3D(row) {
    const M = _getMaterials();
    const root = new THREE.Group();
    const labels = [];
    const dx = row.dir_x || {}, dy = row.dir_y || {};
    const S = 0.001;
    const cb = row.col_dims || { family: 'BOX', d_mm: 400, bf_mm: 400, tf_mm: 20, tw_mm: 20 };
    const ct = row.above_col_dims || cb;

    const dB = Math.max(0.24, (cb.d_mm || 400) * S), bfB = Math.max(0.22, (cb.bf_mm || 400) * S);
    const tfB = Math.max(0.014, (cb.tf_mm || 20) * S), twB = Math.max(0.012, (cb.tw_mm || 16) * S);
    const dT = Math.max(0.22, (ct.d_mm || 380) * S), bfT = Math.max(0.20, (ct.bf_mm || 380) * S);
    const tfT = Math.max(0.014, (ct.tf_mm || 20) * S), twT = Math.max(0.012, (ct.tw_mm || 16) * S);
    const bD = Math.max(0.36, dB * 0.95), bW = Math.max(0.18, bfB * 0.48);

    // ستون پایین و بالا با مقطع واقعی توخالی/بال‌پهن/صلیبی (بدون مکعب توپر!)
    const mkS2 = (c) => (String(c.family || '').toUpperCase() === 'CRS_ASYM') ? { d: Math.max(0.18, (c.d2_mm || c.d_mm || 400) * S), bf: Math.max(0.14, (c.bf2_mm || c.bf_mm || 250) * S), tf: Math.max(0.01, (c.tf2_mm || c.tf_mm || 16) * S), tw: Math.max(0.008, (c.tw2_mm || c.tw_mm || 12) * S) } : null;
    const s2B = mkS2(cb), s2T = mkS2(ct);
    const colBot = _buildVerticalColumnMesh(cb.family, dB, bfB, tfB, twB, 0.90, M.colSteel, M.edgeCol, 0.02, s2B);
    colBot.position.y = -0.45 - bD / 2;
    root.add(colBot);

    if (!row.is_roof) {
      const colTop = _buildVerticalColumnMesh(ct.family, dT, bfT, tfT, twT, 0.90, M.colSteel, M.edgeCol, 0.02, s2T);
      colTop.position.y = 0.45 + bD / 2;
      root.add(colTop);
    }

    const coreMat = row.overall_ok ? M.okGlow : M.ngGlow;
    root.add(_buildVerticalColumnMesh(cb.family, dB * 1.02, bfB * 1.02, tfB, twB, bD * 1.04, coreMat, M.edgeCol, 0.02, s2B));

    if (dx.has_beams) {
      _buildISection(root, 0.80, bD, bW, 0.018, 0.012, M.beamSteel, dB / 2, M.edgeCol);
      _buildISection(root, 0.80, bD, bW, 0.018, 0.012, M.beamSteel, -dB / 2 - 0.80, M.edgeCol);
      labels.push({ pos: [dB / 2 + 0.45, bD / 2 + 0.14, 0], text: `X: Ratio=${dx.ratio ?? '-'} (${dx.sum_mpc_star_kNm}/${dx.sum_mpb_star_kNm})`, color: dx.is_ok === false ? '#f87171' : '#34d399' });
    }
    if (dy.has_beams) {
      const gY = new THREE.Group();
      _buildISection(gY, 0.80, bD, bW, 0.018, 0.012, M.braceMat, bfB / 2, M.edgeCol);
      _buildISection(gY, 0.80, bD, bW, 0.018, 0.012, M.braceMat, -bfB / 2 - 0.80, M.edgeCol);
      gY.rotation.y = Math.PI / 2;
      root.add(gY);
      labels.push({ pos: [0, bD / 2 + 0.14, bfB / 2 + 0.45], text: `Y: Ratio=${dy.ratio ?? '-'} (${dy.sum_mpc_star_kNm}/${dy.sum_mpb_star_kNm})`, color: dy.is_ok === false ? '#f87171' : '#34d399' });
    }
    labels.push({ pos: [0, -0.95 - bD / 2, 0], text: `Below: ${row.bottom_col_section} (${cb.family})`, color: '#cbd5e1' });
    if (!row.is_roof) labels.push({ pos: [0, 0.95 + bD / 2, 0], text: `Above: ${row.above_col_section} (${ct.family})`, color: '#cbd5e1' });
    return { root, labels, radius: Math.max(2.5, (dB + 1.6) * 1.25) };
  }

  function _buildSection3D(spec) {
    const M = _getMaterials();
    const root = new THREE.Group();
    const S = 0.001;
    const d = Math.max(0.08, (Number(spec.d_mm) || 300) * S);
    const bf = Math.max(0.06, (Number(spec.bf_mm) || 150) * S);
    const tf = Math.max(0.006, (Number(spec.tf_mm) || 12) * S);
    const tw = Math.max(0.006, (Number(spec.tw_mm) || 8) * S);
    const gap = Math.max(0, (Number(spec.back_to_back_mm) || 0) * S);
    const L = Math.max(d, bf) * 2.1;
    const shape = spec.shape || 'I';

    if (shape === 'BOX') {
      const m = _buildHollowBoxMesh(bf, L, d, tw, tf, M.beamSteel, M.edgeCol);
      m.rotation.x = Math.PI / 2;
      root.add(m);
    } else if (shape === 'PIPE') {
      const sh = new THREE.Shape();
      sh.absarc(0, 0, d / 2, 0, Math.PI * 2, false);
      if (d / 2 > tw) {
        const h = new THREE.Path();
        h.absarc(0, 0, d / 2 - tw, 0, Math.PI * 2, true);
        sh.holes.push(h);
      }
      const g = new THREE.ExtrudeGeometry(sh, { depth: L, bevelEnabled: false, curveSegments: 32 });
      g.translate(0, 0, -L / 2);
      _addMesh(root, g, M.beamSteel, [0, 0, 0], [0, 0, 0], M.edgeCol);
    } else if (shape === 'CRS_GENERAL' || shape === 'CRS' || shape === 'CRS_ASYM') {
      const s2 = (shape === 'CRS_ASYM') ? {
        d: Math.max(0.08, (Number(spec.d2_mm) || Number(spec.d_mm) || 300) * S),
        bf: Math.max(0.06, (Number(spec.bf2_mm) || Number(spec.bf_mm) || 150) * S),
        tf: Math.max(0.006, (Number(spec.tf2_mm) || Number(spec.tf_mm) || 12) * S),
        tw: Math.max(0.006, (Number(spec.tw2_mm) || Number(spec.tw_mm) || 8) * S),
      } : null;
      const col = _buildVerticalColumnMesh(shape, d, bf, tf, tw, L, M.beamSteel, M.edgeCol, 0.02, s2);
      root.add(col);
    } else if (shape === 'DOUBLE_I') {
      for (const ox of [-(gap / 2 + bf / 2), gap / 2 + bf / 2]) {
        const g1 = new THREE.Group();
        _buildISection(g1, L, d, bf, tf, tw, M.beamSteel, -L / 2, M.edgeCol);
        g1.rotation.y = Math.PI / 2;
        g1.position.x = ox;
        root.add(g1);
      }
    } else if (shape === 'DOUBLE_CHANNEL') {
      for (const sx of [-1, 1]) {
        const ox = sx * (gap / 2 + tw / 2);
        _addBox(root, tw, d, L, M.beamSteel, [ox, 0, 0], M.edgeCol);
        _addBox(root, bf, tf, L, M.beamSteel, [sx * (gap / 2 + bf / 2), d / 2 - tf / 2, 0], M.edgeCol);
        _addBox(root, bf, tf, L, M.beamSteel, [sx * (gap / 2 + bf / 2), -d / 2 + tf / 2, 0], M.edgeCol);
      }
    } else {
      const g1 = new THREE.Group();
      _buildISection(g1, L, d, bf, tf, tw, M.beamSteel, -L / 2, M.edgeCol);
      g1.rotation.y = Math.PI / 2;
      root.add(g1);
    }

    const box = new THREE.Box3().setFromObject(root);
    const sz = box.getSize(new THREE.Vector3());
    const labels = [{ pos: [0, sz.y / 2 + 0.08, 0], text: `${spec.name} | d=${spec.d_mm} bf=${spec.bf_mm} tf=${spec.tf_mm} tw=${spec.tw_mm}mm`, color: '#38bdf8' }];
    return { root, labels, radius: Math.max(sz.x, sz.y, sz.z) * 1.55 };
  }

  function _buildGusset3D(g) {
    const M = _getMaterials();
    const root = new THREE.Group();
    const tg = Math.max(0.012, (g.gusset_thickness_mm || 16) * 0.001);
    const gc = _buildVerticalColumnMesh('BOX', 0.34, 0.34, 0.02, 0.02, 1.45, M.colSteel, M.edgeCol); gc.position.set(-0.17, 0.35, 0); root.add(gc);
    _buildISection(root, 1.45, 0.36, 0.20, 0.016, 0.012, M.beamSteel, 0, M.edgeCol);

    const sh = new THREE.Shape();
    sh.moveTo(0, 0.18); sh.lineTo(0.82, 0.18); sh.lineTo(0.82, 0.42);
    sh.lineTo(0.38, 0.88); sh.lineTo(0, 0.88); sh.closePath();
    const gGus = new THREE.ExtrudeGeometry(sh, { depth: tg, bevelEnabled: false });
    gGus.translate(0, 0, -tg / 2);
    _addMesh(root, gGus, M.plateOrange, [0, 0, 0], [0, 0, 0], M.edgeCol);

    const braceG = new THREE.Group();
    _addBox(braceG, 1.15, 0.18, 0.12, M.braceMat, [0.58, 0, 0], M.edgeCol);
    _addBox(braceG, 0.45, 0.018, 0.018, M.weldRed, [0.22, 0.095, 0.065], null);
    _addBox(braceG, 0.45, 0.018, 0.018, M.weldRed, [0.22, -0.095, 0.065], null);
    _addBox(braceG, 0.04, 0.38, tg + 0.008, M.plateAmber, [-0.04, 0, 0], null);
    braceG.position.set(0.32, 0.42, 0);
    braceG.rotation.z = Math.PI / 4.1;
    root.add(braceG);

    const box = new THREE.Box3().setFromObject(root);
    const c = box.getCenter(new THREE.Vector3());
    root.position.sub(c);
    const labels = [
      { pos: [0.35 - c.x, 0.65 - c.y, 0.1], text: `Gusset PL t=${g.gusset_thickness_mm}mm | 2t=${g.hinge_clearance_2t_mm}mm`, color: '#fb923c' },
      { pos: [0.85 - c.x, 0.95 - c.y, 0.1], text: `Weld: ${g.weld_lines}×L=${g.weld_length_mm} (aw=${g.weld_aw_mm})`, color: '#f87171' },
    ];
    return { root, labels, radius: 2.35 };
  }

  function _buildEBFLink3D(d, req) {
    const M = _getMaterials();
    const root = new THREE.Group();
    const S = 0.001;
    const bd = Math.max(0.25, (Number(req.d_mm) || 500) * S);
    const bbf = Math.max(0.14, (Number(req.bf_mm) || 220) * S);
    const btf = Math.max(0.012, (Number(req.tf_mm) || 20) * S);
    const btw = Math.max(0.008, (Number(req.tw_mm) || 12) * S);
    const eLen = Math.max(0.6, Math.min(2.2, Number(d.link_length_e_m) || 1.1));
    const totL = eLen + 0.7;

    _buildISection(root, totL, bd, bbf, btf, btw, M.beamSteel, -totL / 2, M.edgeCol);

    const hw = Math.max(0.08, bd - 2 * btf);
    const wSt = (bbf - btw) / 2 - 0.006;
    const tEnd = Math.max(0.012, (d.end_stiffener_thickness_mm || 12) * S);
    for (const sx of [-eLen / 2, eLen / 2]) {
      for (const sz of [-1, 1]) {
        _addBox(root, tEnd, hw, wSt, M.plateOrange, [sx, 0, sz * (btw / 2 + wSt / 2)], M.edgeCol);
      }
    }
    const sMm = d.inter_stiffener_spacing_mm || 250;
    if (d.inter_stiffener_needed && sMm > 0) {
      const nSp = Math.max(2, Math.min(10, Math.ceil((eLen * 1000) / sMm)));
      const tInt = Math.max(0.01, (d.inter_stiffener_thickness_mm || 10) * S);
      for (let i = 1; i < nSp; i++) {
        const sx = -eLen / 2 + (eLen * i) / nSp;
        for (const sz of (d.inter_stiffener_sides === 2 ? [-1, 1] : [1])) {
          _addBox(root, tInt, hw, wSt, M.plateAmber, [sx, 0, sz * (btw / 2 + wSt / 2)], M.edgeCol);
        }
      }
    }
    for (const sx of [-1, 1]) {
      const br = _addBox(root, 0.95, 0.16, 0.14, M.colSteel, [sx * (eLen / 2 + 0.34), -bd / 2 - 0.34, 0], M.edgeCol);
      br.rotation.z = sx * (Math.PI / 4);
    }

    const labels = [
      { pos: [0, bd / 2 + 0.12, 0], text: `EBF Link e=${(eLen * 1000).toFixed(0)}mm (${d.link_class}) | s≤${sMm}mm`, color: '#fbbf24' },
    ];
    return { root, labels, radius: Math.max(totL, 1.5) * 1.25 };
  }

  // =========================================================================
  // ۴. پنل غیرفعال «ویرایش دستی ابعاد و کنترل مجدد (به‌زودی)» روی ویوی اتصال
  // =========================================================================
  function _buildEditDrawerHTML(grp) {
    const r = (grp && grp.design) || {};
    const fl = r.flange_connection || {};
    const wb = r.web_connection || {};
    const gm = r.geometry || {};
    const ctype = r.conn_type || 'CONN';

    let fields = [];
    if (ctype === 'RBS') {
      fields = [
        ['فاصله a (mm)', 'a_mm', gm.a_mm],
        ['طول برش b (mm)', 'b_mm', gm.b_mm],
        ['عمق برش c (mm)', 'c_mm', gm.c_mm],
        ['ضخامت ورق جان (mm)', 'web_t_mm', wb.plate_thickness_mm],
        ['سایز پیچ جان', 'web_bolt', wb.bolt_type],
        ['تعداد پیچ جان', 'web_n', wb.bolt_count],
      ];
    } else if (ctype === 'TREE_SPLICE') {
      fields = [
        ['طول دستک Stub (cm)', 'stub_cm', fl.stub_length_cm],
        ['ضخامت ورق بیرونی بال (mm)', 'tp_top_mm', fl.tp_top_mm],
        ['ضخامت ورق داخلی بال (mm)', 'tp_bot_mm', fl.tp_bottom_mm],
        ['طول ورق وصله (mm)', 'l_splice_mm', fl.plate_total_length_mm],
        ['سایز پیچ بال', 'fl_bolt', fl.bolt_type],
        ['تعداد پیچ بال/سمت', 'fl_n', fl.n_bolts_per_side],
        ['ضخامت ورق وصله جان (mm)', 'web_t_mm', wb.splice_plate_thickness_mm],
      ];
    } else if (ctype === 'BFP') {
      fields = [
        ['ضخامت ورق بال (mm)', 'tp_mm', fl.plate_thickness_mm],
        ['طول ورق بال (mm)', 'lp_mm', fl.plate_length_mm],
        ['سایز پیچ بال', 'fl_bolt', fl.bolt_type],
        ['تعداد کل پیچ بال', 'fl_n', fl.total_bolt_count],
        ['ضخامت ورق جان (mm)', 'web_t_mm', wb.plate_thickness_mm],
      ];
    } else {
      const pt = fl.plate_top || {}, pb = fl.plate_bottom || {};
      fields = [
        ['ضخامت ورق بالا tA (mm)', 'ta_mm', pt.t_mm],
        ['ضخامت ورق پایین tB (mm)', 'tb_mm', pb.t_mm],
        ['طول ورق L (mm)', 'l_final_mm', pt.L_final_mm],
        ['بعد جوش بالا aw (mm)', 'aw_top_mm', pt.weld_aw_mm],
        ['بعد جوش پایین aw (mm)', 'aw_bot_mm', pb.weld_aw_mm],
        ['نبشی جان', 'web_ang', wb.selected_profile],
      ];
    }

    const rowsHtml = fields.map(([lbl, key, val]) => `
      <div class="edit-row">
        <label>${lbl}</label>
        <input type="text" class="ltr" data-param="${key}" value="${val ?? '-'}" disabled title="در فاز بعدی (حالت کنترلر/ویرایش دستی) فعال می‌شود" />
      </div>
    `).join('');

    return `
      <div class="edit-drawer-head">
        <span>🔒 ویرایش دستی ابعاد اتصال</span>
        <span class="pill warn" style="font-size:10px;">به‌زودی</span>
      </div>
      <div class="edit-drawer-note">
        در فاز بعدی می‌توانید ابعاد ورق، پیچ و جوش را مستقیم روی این نما تغییر دهید و با دکمه «کنترل مجدد» نسبت تنش (D/C) را لحظه‌ای بررسی کنید.
      </div>
      <div class="edit-drawer-fields">${rowsHtml}</div>
      <div class="edit-drawer-actions">
        <button class="btn btn-success btn-sm" disabled title="به‌زودی فعال می‌شود" style="flex:1;justify-content:center;">▶ کنترل مجدد (Check)</button>
        <button class="btn btn-sm" disabled title="به‌زودی فعال می‌شود">↺ بازگشت</button>
      </div>
    `;
  }

  // =========================================================================
  // ۵. کلاس مدیریت یکپارچه هر Viewport (3D Three.js + 2D SVG + Fullscreen)
  // =========================================================================
  class UnifiedViewport {
    constructor(hostId, options = {}) {
      this.hostId = hostId;
      this.host = document.getElementById(hostId);
      this.supports3D = Boolean(options.supports3D);
      this.enableEditDrawer = Boolean(options.enableEditDrawer);
      this.mode = (this.supports3D && typeof window.THREE !== 'undefined') ? '3d' : '2d';
      this.wireframe = false;
      this.showLabels = true;
      this.isFullscreen = false;
      this.editDrawerOpen = false;

      this._svgHtml = '';
      this._threeBuilder = null;
      this._currentData = null;
      this._labels3D = [];

      this.scene = null;
      this.camera = null;
      this.renderer = null;
      this.orbit = null;
      this.modelGroup = null;
      this._animId = null;

      this._svgBaseVB = null;
      this._svgCurVB = null;

      this._initDOM();
    }

    _initDOM() {
      if (!this.host) return;
      this.host.classList.add('vp-host');
      this.host.innerHTML = `
        <div class="vp-stage-3d"></div>
        <div class="vp-labels-layer"></div>
        <div class="vp-stage-2d"></div>
        <div class="vp-hud">
          <div class="vp-hud-group">
            ${this.supports3D ? `
              <button class="vp-btn vp-mode-3d active" title="نمای ۳بعدی تعاملی Three.js">3D</button>
              <button class="vp-btn vp-mode-2d" title="نمای ۲بعدی مهندسی">2D</button>
              <span class="vp-sep"></span>
              <button class="vp-btn vp-cam" data-cam="iso" title="نمای ایزومتریک">ایزو</button>
              <button class="vp-btn vp-cam" data-cam="front" title="نمای روبرو">روبرو</button>
              <button class="vp-btn vp-cam" data-cam="top" title="نمای بالا">بالا</button>
              <button class="vp-btn vp-cam" data-cam="side" title="نمای جانبی">جانبی</button>
              <button class="vp-btn vp-wire" title="حالت توری (Wireframe)">توری</button>
              <button class="vp-btn vp-lbls active" title="نمایش/مخفی کردن برچسب ابعاد">ابعاد</button>
              <span class="vp-sep"></span>
            ` : ''}
            <button class="vp-btn vp-zin" title="بزرگ‌نمایی (+)">+</button>
            <button class="vp-btn vp-zout" title="کوچک‌نمایی (-)">−</button>
            <button class="vp-btn vp-reset" title="بازنشانی نما">⟲</button>
            ${this.enableEditDrawer ? `
              <span class="vp-sep"></span>
              <button class="vp-btn vp-edit-toggle" title="ویرایش ابعاد اتصال و کنترل دستی (در فاز بعدی فعال می‌شود)">🔒 ویرایش ابعاد (به‌زودی)</button>
            ` : ''}
            <span class="vp-sep"></span>
            <button class="vp-btn vp-fs" title="حالت تمام‌صفحه (Fullscreen / ESC)">⛶ تمام‌صفحه</button>
          </div>
        </div>
        ${this.enableEditDrawer ? `<aside class="vp-edit-drawer"></aside>` : ''}
      `;

      this.stage3D = this.host.querySelector('.vp-stage-3d');
      this.labelsLayer = this.host.querySelector('.vp-labels-layer');
      this.stage2D = this.host.querySelector('.vp-stage-2d');
      this.editDrawer = this.host.querySelector('.vp-edit-drawer');

      const q = (sel) => this.host.querySelector(sel);
      if (this.supports3D) {
        q('.vp-mode-3d').onclick = () => this.setMode('3d');
        q('.vp-mode-2d').onclick = () => this.setMode('2d');
        this.host.querySelectorAll('.vp-cam').forEach((b) => {
          b.onclick = () => {
            if (this.mode !== '3d') this.setMode('3d');
            if (this.orbit) this.orbit.setPreset(b.dataset.cam);
          };
        });
        q('.vp-wire').onclick = (e) => {
          this.wireframe = !this.wireframe;
          e.currentTarget.classList.toggle('active', this.wireframe);
          this._applyWireframe();
        };
        q('.vp-lbls').onclick = (e) => {
          this.showLabels = !this.showLabels;
          e.currentTarget.classList.toggle('active', this.showLabels);
          this.labelsLayer.style.display = (this.showLabels && this.mode === '3d') ? 'block' : 'none';
        };
      }
      q('.vp-zin').onclick = () => this._zoom(0.82);
      q('.vp-zout').onclick = () => this._zoom(1.22);
      q('.vp-reset').onclick = () => this._resetView();
      q('.vp-fs').onclick = () => this.toggleFullscreen();
      if (this.enableEditDrawer && q('.vp-edit-toggle')) {
        q('.vp-edit-toggle').onclick = (e) => {
          this.editDrawerOpen = !this.editDrawerOpen;
          e.currentTarget.classList.toggle('active', this.editDrawerOpen);
          this.editDrawer.classList.toggle('open', this.editDrawerOpen);
        };
      }

      this._ro = new ResizeObserver(() => this._resizeThree());
      this._ro.observe(this.host);
    }

    _ensureThreeInit() {
      if (this.renderer || typeof window.THREE === 'undefined') return;
      const w = Math.max(200, this.stage3D.clientWidth || 500);
      const h = Math.max(180, this.stage3D.clientHeight || 320);

      this.scene = new THREE.Scene();
      this.camera = new THREE.PerspectiveCamera(40, w / h, 0.02, 80);
      this.renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
      this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
      this.renderer.setSize(w, h);
      this.stage3D.innerHTML = '';
      this.stage3D.appendChild(this.renderer.domElement);

      const amb = new THREE.AmbientLight(0xffffff, 0.72);
      const key = new THREE.DirectionalLight(0xffffff, 0.95);
      key.position.set(5, 8, 6);
      const fill = new THREE.DirectionalLight(0x93c5fd, 0.45);
      fill.position.set(-6, 3, -5);
      const rim = new THREE.DirectionalLight(0xfde68a, 0.30);
      rim.position.set(0, -6, 4);
      this.scene.add(amb, key, fill, rim);

      const grid = new THREE.GridHelper(6, 24, 0x334155, 0x1e293b);
      grid.position.y = -1.15;
      grid.name = '__grid';
      this.scene.add(grid);

      this.orbit = new SmoothOrbit(this.camera, this.renderer.domElement, () => this._updateLabelsProjection());
      this._startLoop();
    }

    _startLoop() {
      if (this._animId) return;
      const tick = () => {
        this._animId = requestAnimationFrame(tick);
        if (this.mode === '3d' && this.renderer && this.scene && this.camera) {
          const moved = this.orbit && this.orbit.update();
          if (moved) this._updateLabelsProjection();
          this.renderer.render(this.scene, this.camera);
        }
      };
      tick();
    }

    _resizeThree() {
      if (!this.renderer || !this.camera) return;
      const w = this.stage3D.clientWidth;
      const h = this.stage3D.clientHeight;
      if (w < 10 || h < 10) return;
      this.camera.aspect = w / h;
      this.camera.updateProjectionMatrix();
      this.renderer.setSize(w, h);
      this._updateLabelsProjection();
    }

    setMode(m) {
      if (m === '3d' && (!this.supports3D || typeof window.THREE === 'undefined')) m = '2d';
      this.mode = m;
      const b3 = this.host.querySelector('.vp-mode-3d');
      const b2 = this.host.querySelector('.vp-mode-2d');
      if (b3) b3.classList.toggle('active', m === '3d');
      if (b2) b2.classList.toggle('active', m === '2d');

      this.stage3D.style.display = m === '3d' ? 'block' : 'none';
      this.labelsLayer.style.display = (m === '3d' && this.showLabels) ? 'block' : 'none';
      this.stage2D.style.display = m === '2d' ? 'flex' : 'none';

      if (m === '3d') {
        this._render3DScene();
        this._resizeThree();
      } else {
        this._render2DSvg();
      }
    }

    render({ svgHtml, threeBuilder, data, onBind2D }) {
      this._svgHtml = svgHtml || '';
      this._threeBuilder = threeBuilder || null;
      this._currentData = data || null;
      this._onBind2D = onBind2D || null;

      if (this.enableEditDrawer && this.editDrawer && data) {
        this.editDrawer.innerHTML = _buildEditDrawerHTML(data);
      }

      if (this.supports3D && this.mode === '3d' && this._threeBuilder && typeof window.THREE !== 'undefined') {
        this.stage3D.style.display = 'block';
        this.labelsLayer.style.display = this.showLabels ? 'block' : 'none';
        this.stage2D.style.display = 'none';
        this._render3DScene();
      } else {
        this.stage3D.style.display = 'none';
        this.labelsLayer.style.display = 'none';
        this.stage2D.style.display = 'flex';
        this._render2DSvg();
      }
    }

    _render3DScene() {
      if (!this._threeBuilder || typeof window.THREE === 'undefined') return;
      this._ensureThreeInit();
      if (this.modelGroup) {
        this.scene.remove(this.modelGroup);
        this.modelGroup = null;
      }
      const built = this._threeBuilder(this._currentData);
      this.modelGroup = built.root;
      this.scene.add(this.modelGroup);
      this._applyWireframe();

      const grid = this.scene.getObjectByName('__grid');
      if (grid) {
        const box = new THREE.Box3().setFromObject(this.modelGroup);
        grid.position.y = box.min.y - 0.12;
      }

      this.orbit.setDefaults(built.radius || 2.5, Math.PI / 3.0, Math.PI / 4.2, new THREE.Vector3(0, 0, 0));
      this._buildLabelNodes(built.labels || []);
      this._resizeThree();
      this._updateLabelsProjection();
    }

    _applyWireframe() {
      if (!this.modelGroup) return;
      this.modelGroup.traverse((obj) => {
        if (obj.isMesh && obj.material && 'wireframe' in obj.material) {
          obj.material.wireframe = this.wireframe;
        }
      });
    }

    _buildLabelNodes(labels) {
      this.labelsLayer.innerHTML = '';
      this._labels3D = labels.map((lb) => {
        const el = document.createElement('div');
        el.className = 'vp-3d-label';
        el.textContent = lb.text;
        if (lb.color) el.style.borderColor = lb.color;
        this.labelsLayer.appendChild(el);
        return { vec: new THREE.Vector3(lb.pos[0], lb.pos[1], lb.pos[2]), el };
      });
    }

    _updateLabelsProjection() {
      if (!this.camera || !this._labels3D.length || this.mode !== '3d') return;
      const w = this.stage3D.clientWidth;
      const h = this.stage3D.clientHeight;
      if (w < 10 || h < 10) return;
      for (const item of this._labels3D) {
        const p = item.vec.clone().project(this.camera);
        if (p.z > 1) {
          item.el.style.display = 'none';
        } else {
          item.el.style.display = 'block';
          item.el.style.left = ((p.x * 0.5 + 0.5) * w).toFixed(1) + 'px';
          item.el.style.top = ((-p.y * 0.5 + 0.5) * h).toFixed(1) + 'px';
        }
      }
    }

    _render2DSvg() {
      this.stage2D.innerHTML = this._svgHtml || '<span style="color:var(--muted)">داده‌ای برای نمایش وجود ندارد.</span>';
      const svg = this.stage2D.querySelector('svg');
      if (svg) {
        const vbAttr = (svg.getAttribute('viewBox') || '').trim().split(/\s+/).map(Number);
        if (vbAttr.length === 4 && vbAttr.every((n) => !Number.isNaN(n))) {
          this._svgBaseVB = { x: vbAttr[0], y: vbAttr[1], w: vbAttr[2], h: vbAttr[3] };
          this._svgCurVB = { ...this._svgBaseVB };
          this._bind2DPanZoom(svg);
        }
      }
      if (this._onBind2D) this._onBind2D(this.stage2D);
    }

    _bind2DPanZoom(svg) {
      let dragging = false, sx = 0, sy = 0, startVB = null;
      const applyVB = () => {
        const v = this._svgCurVB;
        if (v) svg.setAttribute('viewBox', `${v.x.toFixed(2)} ${v.y.toFixed(2)} ${v.w.toFixed(2)} ${v.h.toFixed(2)}`);
      };
      this.stage2D.onwheel = (ev) => {
        ev.preventDefault();
        if (!this._svgCurVB) return;
        const sc = ev.deltaY > 0 ? 1.15 : 0.87;
        const v = this._svgCurVB;
        const nw = v.w * sc, nh = v.h * sc;
        v.x += (v.w - nw) / 2; v.y += (v.h - nh) / 2; v.w = nw; v.h = nh;
        applyVB();
      };
      this.stage2D.onmousedown = (ev) => {
        if (ev.button !== 0) return;
        dragging = true; sx = ev.clientX; sy = ev.clientY;
        startVB = this._svgCurVB ? { ...this._svgCurVB } : null;
      };
      window.addEventListener('mouseup', () => { dragging = false; });
      this.stage2D.onmousemove = (ev) => {
        if (!dragging || !startVB) return;
        const rect = this.stage2D.getBoundingClientRect();
        const dx = (ev.clientX - sx) * (startVB.w / Math.max(1, rect.width));
        const dy = (ev.clientY - sy) * (startVB.h / Math.max(1, rect.height));
        this._svgCurVB.x = startVB.x - dx;
        this._svgCurVB.y = startVB.y - dy;
        applyVB();
      };
    }

    _zoom(factor) {
      if (this.mode === '3d' && this.orbit) {
        this.orbit.zoomBy(factor);
      } else if (this._svgCurVB) {
        const v = this._svgCurVB;
        const nw = v.w * factor, nh = v.h * factor;
        v.x += (v.w - nw) / 2; v.y += (v.h - nh) / 2; v.w = nw; v.h = nh;
        const svg = this.stage2D.querySelector('svg');
        if (svg) svg.setAttribute('viewBox', `${v.x.toFixed(2)} ${v.y.toFixed(2)} ${v.w.toFixed(2)} ${v.h.toFixed(2)}`);
      }
    }

    _resetView() {
      if (this.mode === '3d' && this.orbit) {
        this.orbit.reset(false);
      } else if (this._svgBaseVB) {
        this._svgCurVB = { ...this._svgBaseVB };
        const svg = this.stage2D.querySelector('svg');
        if (svg) svg.setAttribute('viewBox', `${this._svgCurVB.x.toFixed(2)} ${this._svgCurVB.y.toFixed(2)} ${this._svgCurVB.w.toFixed(2)} ${this._svgCurVB.h.toFixed(2)}`);
      }
    }

    toggleFullscreen(forceState = null) {
      const next = forceState === null ? !this.isFullscreen : Boolean(forceState);
      this.isFullscreen = next;
      this.host.classList.toggle('is-fullscreen', next);
      document.body.classList.toggle('has-fs-viewer', next);
      const btn = this.host.querySelector('.vp-fs');
      if (btn) btn.textContent = next ? '✕ خروج (ESC)' : '⛶ تمام‌صفحه';
      setTimeout(() => { this._resizeThree(); this._updateLabelsProjection(); }, 40);
    }
  }

  function _getOrCreate(hostId, opts) {
    if (!instances.has(hostId)) instances.set(hostId, new UnifiedViewport(hostId, opts));
    return instances.get(hostId);
  }

  window.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
      for (const vp of instances.values()) {
        if (vp.isFullscreen) vp.toggleFullscreen(false);
      }
    }
  });

  return {
    showConnection(hostId, grp) {
      const vp = _getOrCreate(hostId, { supports3D: true, enableEditDrawer: true });
      vp.render({ svgHtml: SVGDrawers.drawConnection(grp), threeBuilder: _buildConnection3D, data: grp });
    },
    showPanelZone(hostId, row) {
      const vp = _getOrCreate(hostId, { supports3D: true });
      vp.render({ svgHtml: SVGDrawers.drawPanelZone(row), threeBuilder: _buildPanelZone3D, data: row });
    },
    showSCWB(hostId, row) {
      const vp = _getOrCreate(hostId, { supports3D: true });
      vp.render({ svgHtml: SVGDrawers.drawSCWB(row), threeBuilder: _buildSCWB3D, data: row });
    },
    showSection(hostId, spec) {
      const vp = _getOrCreate(hostId, { supports3D: true });
      vp.render({ svgHtml: SVGDrawers.drawSection(spec), threeBuilder: _buildSection3D, data: spec });
    },
    showGusset(hostId, g) {
      const vp = _getOrCreate(hostId, { supports3D: true });
      vp.render({ svgHtml: SVGDrawers.drawGussetPlate(g), threeBuilder: _buildGusset3D, data: g });
    },
    showEBFLink(hostId, d, req) {
      const vp = _getOrCreate(hostId, { supports3D: true });
      vp.render({ svgHtml: SVGDrawers.drawEBFLink(d, req), threeBuilder: (x) => _buildEBFLink3D(x.d, x.req), data: { d, req } });
    },
    show2DZoomable(hostId, svgHtml, onBind2D = null) {
      const vp = _getOrCreate(hostId, { supports3D: false });
      vp.render({ svgHtml, threeBuilder: null, data: null, onBind2D });
    },
    resetView(hostId) {
      const vp = instances.get(hostId);
      if (vp) vp._resetView();
    },
  };
})();