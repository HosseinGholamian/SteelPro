/* ui_web/assets/three_viewers.js
   موتور نمایشگر تعاملی ۳بعدی Three.js + مدیریت یکپارچه ۳بعدی/۲بعدی، زوم/پَن، تمام‌صفحه (Fullscreen)
   و پنل فعال «ویرایش دستی ابعاد و کنترل مجدد لحظه‌ای D/C» روی ویوی اتصالات
*/

const ThreeViewers = (() => {
  const instances = new Map();
  const _activeGLViewports = [];
  const MAX_ACTIVE_WEBGL = 4;

  function _touchGLViewport(vp) {
    const idx = _activeGLViewports.indexOf(vp);
    if (idx !== -1) _activeGLViewports.splice(idx, 1);
    _activeGLViewports.push(vp);
  }

  function _evictHiddenGLIfNeeded(exceptVp) {
    while (_activeGLViewports.length >= MAX_ACTIVE_WEBGL) {
      let victimIdx = _activeGLViewports.findIndex((v) => v !== exceptVp && (!v.host || (v.host.offsetWidth <= 0 && v.host.offsetHeight <= 0)));
      if (victimIdx === -1) {
        victimIdx = _activeGLViewports.findIndex((v) => v !== exceptVp);
      }
      if (victimIdx === -1) break;
      const victim = _activeGLViewports.splice(victimIdx, 1)[0];
      if (victim && typeof victim._disposeWebGL === 'function') {
        victim._disposeWebGL();
      }
    }
  }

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
      this.maxRadius = 32.0;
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

  function _buildDiaphragmWithHole(iw, id, t, holeR, mat, yPos, edgeCol, ventR = 0) {
    const sh = new THREE.Shape();
    sh.moveTo(-iw / 2, -id / 2); sh.lineTo(iw / 2, -id / 2);
    sh.lineTo(iw / 2, id / 2); sh.lineTo(-iw / 2, id / 2);
    sh.closePath();
    if (holeR > 0 && holeR < Math.min(iw, id) * 0.44) {
      const h = new THREE.Path();
      h.absarc(0, 0, holeR, 0, Math.PI * 2, true);
      sh.holes.push(h);
    }
    if (ventR > 0 && ventR * 3.5 < Math.min(iw, id)) {
      const vx = Math.max(holeR + ventR * 1.4, iw / 2 - ventR * 2.2);
      const vz = Math.max(holeR + ventR * 1.4, id / 2 - ventR * 2.2);
      for (const sx of [-1, 1]) for (const sz of [-1, 1]) {
        const vh = new THREE.Path();
        vh.absarc(sx * vx, sz * vz, ventR, 0, Math.PI * 2, true);
        sh.holes.push(vh);
      }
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
      const wCols = Math.max(1, wb.bolt_cols || 1);
      const wRows = wb.bolt_rows || Math.max(2, Math.ceil((wb.bolt_count || 4) / wCols));
      const wXs = wCols === 1 ? [wwp * 0.58] : _lin(wwp * 0.36, wwp * 0.78, wCols);
      for (const bxw of wXs) {
        for (const by of _lin(-hwp * 0.40, hwp * 0.40, wRows)) {
          _addBolt(root, bxw, by, tw / 2 + twp / 2, 0.013, tw + twp + 0.032, 'z', M.boltMat);
        }
      }
      labels.push(
        { pos: [lp * 0.55, d / 2 + tp + 0.09, 0], text: `BFP: PL ${fl.plate_length_mm}×${fl.plate_thickness_mm}mm | ${fl.total_bolt_count}×${fl.bolt_type}`, color: '#fb923c' },
        { pos: [wwp * 0.7, 0, bf * 0.6], text: `Web: ${wRows}×${wCols} ${wb.bolt_type || '-'} PL${wb.plate_height_mm || 0}×${wb.plate_width_mm || 0}×${wb.plate_thickness_mm || 0}`, color: '#34d399' }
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
    const isCft = Boolean(row.is_cft || String(row.bottom_col_section || '').toUpperCase().includes('CFT'));
    const fam = isCft ? 'BOX' : String(cd.family || 'BOX').toUpperCase();
    const isBox = fam === 'BOX';
    const dc = Math.max(0.25, cd.d_mm * S);
    const bfc = Math.max(0.25, cd.bf_mm * S);
    const tfc = Math.max(0.015, cd.tf_mm * S);
    const twc = Math.max(0.012, cd.tw_mm * S);
    const db = Math.max(0.25, cd.beam_d_mm * S);
    const colH = Math.max(1.2, db * 2.4);

    const tCp = (row.t_continuity_max_mm || 0) * S;
    const tDp = Math.max(row.t_doubler_each_X_mm || 0, row.t_doubler_each_Y_mm || 0) * S;
    const wallUp = isBox && ((row.box_pz_wall_X_mm || 0) > 0 || (row.box_pz_wall_Y_mm || 0) > 0);

    if (fam === 'BOX') {
      root.add(_buildHollowBoxMesh(dc, colH, bfc, twc, tfc, M.colGlass, M.edgeCol));
      if (isCft) {
        const concMat = new THREE.MeshStandardMaterial({ color: 0x94a3b8, roughness: 0.9, transparent: true, opacity: 0.24 });
        _addBox(root, Math.max(0.06, dc - 2 * twc - 0.008), colH * 0.92, Math.max(0.06, bfc - 2 * tfc - 0.008), concMat, [0, 0, 0], null);
        if ((row.v_conc_pz_max_kN || 0) > 0) {
          labels.push({ pos: [0, -db * 0.85, bfc * 0.56], text: `CFT Concrete Core Shear Vnc=${Math.round(row.v_conc_pz_max_kN)} kN (10-2-8-10-4-P)`, color: '#7dd3fc' });
        }
      }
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
        const dPourMm = isCft ? (row.cft_pour_hole_diam_mm || 200) : 40;
        const holeR = isCft ? Math.min(Math.min(iw, id) * 0.36, (dPourMm * 0.5) * S) : (Math.min(iw, id) * 0.14);
        const ventR = isCft ? Math.max(0.012, Math.min(iw, id) * 0.045) : 0;
        root.add(_buildDiaphragmWithHole(iw, id, tCp, holeR, M.plateOrange, db / 2, M.edgeCol, ventR));
        root.add(_buildDiaphragmWithHole(iw, id, tCp, holeR, M.plateOrange, -db / 2, M.edgeCol, ventR));
        labels.push({ pos: [0, db / 2 + 0.09, 0], text: isCft ? `CFT Perf. Diaphragm 2×PL${row.t_continuity_max_mm}mm (Pour Ø${Math.round(dPourMm)} + 4×Ø25)` : `Internal Diaphragm 2×PL${row.t_continuity_max_mm}mm (Ø40 Hole)`, color: '#fb923c' });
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

function _buildFlyBrace3D(item) {
    const M = _getMaterials();
    const root = new THREE.Group();
    const labels = [];
    const S = 0.001;

    const d = Math.max(0.22, (item.d_mm || 400) * S);
    const bf = Math.max(0.12, (item.bf_mm || 180) * S);
    const tf = Math.max(0.010, (item.tf_mm || 13.5) * S);
    const tw = Math.max(0.007, (item.tw_mm || 8.6) * S);
    const hw = Math.max(0.05, d - 2 * tf);
    const segLen = Math.max(1.3, d * 3.0);

    // ۱) قطعه تیر فولادی مقطع I
    _buildISection(root, segLen, d, bf, tf, tw, M.beamSteel, -segLen / 2, M.edgeCol);

    // ۲) دال بتنی نیمه‌شفاف + گل‌میخ‌های برشگیر روی بال بالا
    const slabMat = new THREE.MeshStandardMaterial({ color: 0x94a3b8, roughness: 0.85, metalness: 0.05, transparent: true, opacity: 0.32, side: THREE.DoubleSide });
    const slabH = 0.13;
    const dxB = Math.max(0.25, (item.brace_dx_mm || item.d_mm || 400) * S);
    const slabW = Math.max(bf * 2.5, dxB * 2.4 + 0.42);
    const isPaired = (item.paired_sides === 2);
    const slabW2 = isPaired ? Math.max(slabW, (bf / 2 + dxB + 0.24) * 2) : slabW;
    _addBox(root, segLen, slabH, slabW2, slabMat, [0, d / 2 + slabH / 2, isPaired ? 0 : dxB * 0.34], M.edgeCol);
    for (const bx of _lin(-segLen * 0.42, segLen * 0.42, 6)) {
      _addBolt(root, bx, d / 2 + 0.045, 0, 0.010, 0.09, 'y', M.boltMat);
    }

    // ۳) سخت‌کننده جان تمام‌ارتفاع دوطرفه در محل مهار پیچشی
    const tst = Math.max(0.008, (item.stiffener_thickness_mm || 10) * S);
    if (item.stiffener_needed && item.stiffener_width_each_mm > 0) {
      const wst = Math.min((bf - tw) / 2 - 0.003, (item.stiffener_width_each_mm || 50) * S);
      _addBox(root, tst, hw, wst, M.plateOrange, [0, 0, tw / 2 + wst / 2], M.edgeCol);
      _addBox(root, tst, hw, wst, M.plateOrange, [0, 0, -(tw / 2 + wst / 2)], M.edgeCol);
      labels.push({ pos: [0, 0, -(bf / 2 + 0.10)], text: `Stiff: 2×${item.stiffener_width_each_mm}×${item.stiffener_thickness_mm}mm`, color: '#fb923c' });
    }

    if (item.bracing_type === 'NODAL_TORSIONAL' && item.n_braces > 0) {
      // خواندن دقیق ساق و ضخامت نبشی (مثلاً L40x4 -> leg=40mm, tAng=4mm)
      const mAng = String(item.selected_profile || 'L50x5').match(/L(\d+(?:\.\d+)?)\s*[x×]\s*(\d+(?:\.\d+)?)/i);
      const leg = Math.max(0.030, Math.min(0.180, (mAng ? Number(mAng[1]) : 50) * S));
      const tAng = Math.max(0.004, Math.min(0.020, (mAng ? Number(mAng[2]) : 5) * S));

      // ۴) صفحه مدفون در زیر دال بتنی + گل‌میخ‌های کله‌دار به سمت بالا (داخل دال)
      const epL = Math.max(0.14, (item.embed_plate_l_mm || 190) * S);
      const epW = Math.max(0.14, (item.embed_plate_w_mm || 190) * S);
      const epT = Math.max(0.010, (item.embed_plate_t_mm || 10) * S);
      const yBotTop = -d / 2 + tf;
      const yEpBot = d / 2 - epT;
      const zEmb = bf / 2 + dxB;

      _addBox(root, epL, epT, epW, M.plateAmber, [0, d / 2 - epT / 2, zEmb], M.edgeCol);

      const nSt = Math.max(2, item.stud_count || 4);
      const stH = Math.max(0.08, (item.stud_hef_mm || 100) * S);
      const stR = Math.max(0.007, ((item.stud_diam_mm || 16) * S) / 2);
      const xOffs = nSt >= 6 ? [-epL * 0.32, 0, epL * 0.32] : [-epL * 0.28, epL * 0.28];
      for (const sx of xOffs) {
        for (const sz of [-epW * 0.28, epW * 0.28]) {
          _addBolt(root, sx, d / 2 + stH / 2, zEmb + sz, stR, stH, 'y', M.boltMat);
          _addBolt(root, sx, d / 2 + stH, zEmb + sz, stR * 1.6, 0.011, 'y', M.boltMat);
        }
      }

      // ۵) دو ورق گاست (صفحه Y-Z در x=0) متصل به بال پایین/جان و زیر صفحه مدفون (بدون تداخل هندسی)
      const tGus = Math.max(tst, 0.010);
      const gbZ0 = tw / 2;
      const gbZ1 = bf / 2 + Math.max(0.045, leg * 1.15);
      const gbH = Math.min(hw * 0.44, Math.max(0.090, leg * 2.2));
      _addBox(root, tGus, gbH, gbZ1 - gbZ0, M.plateOrange, [0, yBotTop + gbH / 2, (gbZ0 + gbZ1) / 2], M.edgeCol);

      const gtW = Math.min(epW * 0.84, Math.max(0.11, leg * 2.4));
      const gtH = Math.min(hw * 0.42, Math.max(0.085, leg * 2.1));
      _addBox(root, tGus, gtH, gtW, M.plateOrange, [0, yEpBot - gtH / 2, zEmb], M.edgeCol);

      // ۶) نبشی مایل کاملاً مماس بر وجه +X ورق‌های گاست (بدون کوچک‌ترین نفوذ به بال یا صفحه مدفون)
      const xFace = tGus / 2;
      const pStart = new THREE.Vector3(xFace, yBotTop + gbH * 0.46, gbZ1 - Math.max(0.030, leg * 0.72));
      const pEnd = new THREE.Vector3(xFace, yEpBot - gtH * 0.46, zEmb);
      const dy = pEnd.y - pStart.y;
      const dz = pEnd.z - pStart.z;
      const bLen = Math.hypot(dy, dz);
      const mid = new THREE.Vector3().addVectors(pStart, pEnd).multiplyScalar(0.5);

      const braceGrp = new THREE.Group();
      braceGrp.position.copy(mid);
      braceGrp.rotation.x = Math.atan2(dz, dy); // چرخش دقیق حول محور X در صفحه Y-Z

      // ساق مماس بر گاست (در x از 0 تا tAng) + ساق بیرون‌زده (در x از tAng تا leg)
      _addBox(braceGrp, tAng, bLen, leg, M.braceMat, [tAng / 2, 0, 0], M.edgeCol);
      _addBox(braceGrp, leg - tAng, bLen, tAng, M.braceMat, [tAng + (leg - tAng) / 2, 0, -leg / 2 + tAng / 2], M.edgeCol);

      // ۷) چهار خط جوش گوشه قرمز دقیقاً در لبه تماس نبشی با گاست بالا و پایین
      const wLen = Math.min(bLen * 0.25, Math.max(0.042, (item.weld_length_sel_mm || 50) * S));
      const wSz = Math.max(0.005, (item.weld_aw_mm || 4) * S * 1.35);
      for (const endSign of [-1, 1]) {
        const wy = endSign * (bLen / 2 - wLen / 2);
        _addBox(braceGrp, wSz, wLen, wSz, M.weldRed, [wSz * 0.42, wy, leg / 2 + wSz * 0.35], null);
        _addBox(braceGrp, wSz, wLen, wSz, M.weldRed, [wSz * 0.42, wy, -(leg / 2 + wSz * 0.35)], null);
      }
      root.add(braceGrp);
      if (item.paired_sides === 2) {
        _addBox(root, epL, epT, epW, M.plateAmber, [0, d / 2 - epT / 2, -zEmb], M.edgeCol);
        for (const sx of xOffs) for (const sz of [-epW * 0.28, epW * 0.28]) {
          _addBolt(root, sx, d / 2 + stH / 2, -zEmb + sz, stR, stH, 'y', M.boltMat);
          _addBolt(root, sx, d / 2 + stH, -zEmb + sz, stR * 1.6, 0.011, 'y', M.boltMat);
        }
        _addBox(root, tGus, gbH, gbZ1 - gbZ0, M.plateOrange, [0, yBotTop + gbH / 2, -(gbZ0 + gbZ1) / 2], M.edgeCol);
        _addBox(root, tGus, gtH, gtW, M.plateOrange, [0, yEpBot - gtH / 2, -zEmb], M.edgeCol);
        const mir = braceGrp.clone();
        mir.position.z = -mid.z;
        mir.rotation.x = -Math.atan2(dz, dy);
        root.add(mir);
      }

      labels.push(
        { pos: [leg + 0.04, mid.y, mid.z], text: `Fly-Brace ${item.selected_profile} (L=${item.brace_length_mm}mm, Pu=${item.pu_axial_kN}kN)`, color: '#38bdf8' },
        { pos: [0, d / 2 + slabH + 0.06, zEmb], text: `Embed PL ${item.embed_plate_l_mm}×${item.embed_plate_w_mm}×${item.embed_plate_t_mm} | ${nSt}×Ø${item.stud_diam_mm}`, color: '#fbbf24' },
        { pos: [-segLen * 0.36, -d / 2 - 0.08, 0], text: `Span L=${item.span_L_m}m | n=${item.n_braces} (Lb=${item.actual_lb_m}m ≤ ${item.lb_max_m}m)`, color: '#34d399' }
      );
    } else if (item.n_braces > 0) {
      const hLen = 0.65;
      _addBox(root, 0.05, 0.05, hLen, M.braceMat, [0, -d / 2 + tf + 0.025, bf / 2 + hLen / 2], M.edgeCol);
      labels.push({ pos: [0, -d / 2 - 0.05, bf / 2 + hLen * 0.6], text: `${item.bracing_type}: ${item.selected_profile} (Pbr=${item.pbr_horiz_kN}kN)`, color: '#38bdf8' });
    } else {
      labels.push({ pos: [0, d / 2 + slabH + 0.08, 0], text: `No Bracing Needed (L=${item.span_L_m}m ≤ Lb,max=${item.lb_max_m}m)`, color: '#34d399' });
    }

    const box = new THREE.Box3().setFromObject(root);
    const c = box.getCenter(new THREE.Vector3());
    root.position.sub(c);
    for (const lb of labels) lb.pos = [lb.pos[0] - c.x, lb.pos[1] - c.y, lb.pos[2] - c.z];
    const sz = box.getSize(new THREE.Vector3());
    return { root, labels, radius: Math.max(sz.x, sz.y, sz.z) * 1.48 };
  }

  // سازنده یک گره کامل Fly-Brace در موقعیت طولی xPos روی تیر (با گاست خودتنظیم و جوش ۱۰۰٪ داخل ورق)
  function _addFlyBraceNode3D(root, item, xPos, M, labels, addLabels) {
    const S = 0.001;
    const d = Math.max(0.22, (item.d_mm || 400) * S);
    const bf = Math.max(0.12, (item.bf_mm || 180) * S);
    const tf = Math.max(0.010, (item.tf_mm || 13.5) * S);
    const tw = Math.max(0.007, (item.tw_mm || 8.6) * S);
    const hw = Math.max(0.05, d - 2 * tf);

    // سخت‌کننده جان تمام‌ارتفاع دوطرفه در محل مهار
    const tst = Math.max(0.008, (item.stiffener_thickness_mm || 10) * S);
    if (item.stiffener_needed && item.stiffener_width_each_mm > 0) {
      const wst = Math.min((bf - tw) / 2 - 0.003, (item.stiffener_width_each_mm || 50) * S);
      _addBox(root, tst, hw, wst, M.plateOrange, [xPos, 0, tw / 2 + wst / 2], M.edgeCol);
      _addBox(root, tst, hw, wst, M.plateOrange, [xPos, 0, -(tw / 2 + wst / 2)], M.edgeCol);
      if (addLabels) {
        labels.push({ pos: [xPos, 0, -(bf / 2 + 0.11)], text: `Stiff: 2×${item.stiffener_width_each_mm}×${item.stiffener_thickness_mm}mm`, color: '#fb923c' });
      }
    }

    if (item.bracing_type !== 'NODAL_TORSIONAL') {
      const hLen = 0.65;
      _addBox(root, 0.05, 0.05, hLen, M.braceMat, [xPos, -d / 2 + tf + 0.025, bf / 2 + hLen / 2], M.edgeCol);
      if (addLabels) {
        labels.push({ pos: [xPos, -d / 2 - 0.05, bf / 2 + hLen * 0.6], text: `${item.bracing_type}: ${item.selected_profile} (Pbr=${item.pbr_horiz_kN}kN)`, color: '#38bdf8' });
      }
      return;
    }

    // خواندن دقیق ساق و ضخامت نبشی (مثلاً 2×L70x7 یا L40x4)
    const mAng = String(item.selected_profile || 'L50x5').match(/L(\d+(?:\.\d+)?)\s*[x×]\s*(\d+(?:\.\d+)?)/i);
    const leg = Math.max(0.030, Math.min(0.180, (mAng ? Number(mAng[1]) : 50) * S));
    const tAng = Math.max(0.004, Math.min(0.020, (mAng ? Number(mAng[2]) : 5) * S));

    // طول جوش مورد نیاز در هر لبه طولی نبشی (کل طول جوش بین دو لبه ساق تقسیم می‌شود)
    const wEachRaw = Math.max(0.040, ((item.weld_length_sel_mm || 50) * 0.5) * S);
    const rad = Math.max(25, Math.min(65, Number(item.brace_angle_deg) || 45)) * Math.PI / 180;
    const cA = Math.cos(rad), sA = Math.sin(rad);

    const epL = Math.max(0.15, (item.embed_plate_l_mm || 190) * S);
    const epW = Math.max(0.15, (item.embed_plate_w_mm || 190) * S);
    const epT = Math.max(0.010, (item.embed_plate_t_mm || 10) * S);
    const yBotTop = -d / 2 + tf;
    const yEpBot = d / 2 - epT;
    const dxB = Math.max(0.22, (yEpBot - yBotTop) / Math.tan(rad));
    const zEmb = bf / 2 + dxB;

    // ابعاد خودتنظیم ورق‌های گاست تا کل طول جوش با حاشیه ایمن داخل ورق بنشیند
    const tGus = Math.max(tst, 0.010);
    const maxGusH = hw * 0.44;
    const gbH = Math.min(maxGusH, Math.max(0.090, wEachRaw * sA + leg * cA + 0.018));
    const gbZ0 = tw / 2;
    const gbZ1 = Math.max(bf / 2 + 0.045, gbZ0 + wEachRaw * cA + leg * sA + 0.024);

    const gtH = Math.min(maxGusH, Math.max(0.085, wEachRaw * sA + leg * cA + 0.018));
    const gtW = Math.max(0.11, Math.min(epW * 0.96, Math.max(epW * 0.84, wEachRaw * cA + leg * sA + 0.022)));

    // نقاط دقیق دو سر نبشی (کاملاً درون کادر گاست‌های بالا و پایین)
    const pStartY = yBotTop + leg * 0.5 * cA + 0.010;
    const pStartZ = Math.max(
      gbZ0 + leg * 0.5 * sA + 0.010,
      Math.min(gbZ1 - leg * 0.5 * sA - 0.010, gbZ1 - (wEachRaw * cA + leg * 0.5 * sA + 0.010))
    );
    const pEndY = yEpBot - leg * 0.5 * cA - 0.010;
    const pEndZ = zEmb + gtW * 0.5 - leg * 0.5 * sA - 0.012;

    const dy = pEndY - pStartY;
    const dz = pEndZ - pStartZ;
    const bLen = Math.max(0.10, Math.hypot(dy, dz));
    const uy = dy / bLen, uz = dz / bLen;
    const ny = -uz, nz = uy;

    // محاسبه ریاضی دقیق بیشینه طول جوشی که در هر دو لبه نبشی ۱۰۰٪ داخل مستطیل گاست می‌ماند
    const fitWeldLen = (p0y, p0z, dirY, dirZ, yMin, yMax, zMin, zMax) => {
      let sMax = bLen * 0.42;
      for (const sd of [-1, 1]) {
        const cy = p0y + sd * (leg * 0.5) * ny;
        const cz = p0z + sd * (leg * 0.5) * nz;
        if (dirY > 1e-6) sMax = Math.min(sMax, (yMax - cy) / dirY);
        else if (dirY < -1e-6) sMax = Math.min(sMax, (yMin - cy) / dirY);
        if (dirZ > 1e-6) sMax = Math.min(sMax, (zMax - cz) / dirZ);
        else if (dirZ < -1e-6) sMax = Math.min(sMax, (zMin - cz) / dirZ);
      }
      return Math.max(0.020, Math.min(wEachRaw, sMax - 0.004));
    };

    const wLenBot = fitWeldLen(pStartY, pStartZ, uy, uz, yBotTop, yBotTop + gbH, gbZ0, gbZ1);
    const wLenTop = fitWeldLen(pEndY, pEndZ, -uy, -uz, yEpBot - gtH, yEpBot, zEmb - gtW / 2, zEmb + gtW / 2);

    const nSt = Math.max(2, item.stud_count || 4);
    const stH = Math.max(0.08, (item.stud_hef_mm || 100) * S);
    const stR = Math.max(0.007, ((item.stud_diam_mm || 16) * S) / 2);
    const xOffs = nSt >= 6 ? [-epL * 0.32, 0, epL * 0.32] : [-epL * 0.28, epL * 0.28];
    const wSz = Math.max(0.0045, (item.weld_aw_mm || 4) * S * 1.25);
    const sidesList = (item.paired_sides === 2) ? [1, -1] : [1];

    for (const sgn of sidesList) {
      // صفحه مدفون + گل‌میخ‌های کله‌دار به داخل دال
      _addBox(root, epL, epT, epW, M.plateAmber, [xPos, d / 2 - epT / 2, sgn * zEmb], M.edgeCol);
      for (const sx of xOffs) {
        for (const sz of [-epW * 0.28, epW * 0.28]) {
          _addBolt(root, xPos + sx, d / 2 + stH / 2, sgn * zEmb + sz, stR, stH, 'y', M.boltMat);
          _addBolt(root, xPos + sx, d / 2 + stH, sgn * zEmb + sz, stR * 1.6, 0.011, 'y', M.boltMat);
        }
      }

      // ورق گاست پایین و بالا (دقیقاً به اندازه پوشش کامل جوش)
      _addBox(root, tGus, gbH, gbZ1 - gbZ0, M.plateOrange, [xPos, yBotTop + gbH / 2, sgn * (gbZ0 + gbZ1) / 2], M.edgeCol);
      _addBox(root, tGus, gtH, gtW, M.plateOrange, [xPos, yEpBot - gtH / 2, sgn * zEmb], M.edgeCol);

      // نبشی مایل مماس بر وجه +X گاست‌ها
      const midY = (pStartY + pEndY) / 2;
      const midZ = sgn * (pStartZ + pEndZ) / 2;
      const braceGrp = new THREE.Group();
      braceGrp.position.set(xPos + tGus / 2, midY, midZ);
      braceGrp.rotation.x = sgn * Math.atan2(dz, dy);

      _addBox(braceGrp, tAng, bLen, leg, M.braceMat, [tAng / 2, 0, 0], M.edgeCol);
      _addBox(braceGrp, leg - tAng, bLen, tAng, M.braceMat, [tAng + (leg - tAng) / 2, 0, sgn * (-leg / 2 + tAng / 2)], M.edgeCol);

      // خطوط جوش گوشه قرمز — ۱۰۰٪ محدود به داخل گاست پایین (wLenBot) و گاست بالا (wLenTop)
      const wyBot = -bLen / 2 + wLenBot / 2;
      const wyTop =  bLen / 2 - wLenTop / 2;
      for (const zEdge of [leg / 2 + wSz * 0.35, -(leg / 2 + wSz * 0.35)]) {
        _addBox(braceGrp, wSz, wLenBot, wSz, M.weldRed, [wSz * 0.42, wyBot, zEdge], null);
        _addBox(braceGrp, wSz, wLenTop, wSz, M.weldRed, [wSz * 0.42, wyTop, zEdge], null);
      }
      root.add(braceGrp);
    }

    if (addLabels) {
      const midY = (pStartY + pEndY) / 2;
      const midZ = (pStartZ + pEndZ) / 2;
      labels.push(
        { pos: [xPos + leg + 0.05, midY, midZ], text: `Fly-Brace ${item.selected_profile} (Pu=${item.pu_axial_kN}kN, w=${Math.round(wLenTop * 1000)}mm/side)`, color: '#38bdf8' },
        { pos: [xPos, d / 2 + 0.19, zEmb], text: `Embed PL ${item.embed_plate_l_mm}×${item.embed_plate_w_mm}×${item.embed_plate_t_mm} | ${nSt}×Ø${item.stud_diam_mm}`, color: '#fbbf24' }
      );
    }
  }

  function _buildFlyBrace3D(item, fullFrameMode = true) {
    const M = _getMaterials();
    const root = new THREE.Group();
    const labels = [];
    const S = 0.001;

    const d = Math.max(0.22, (item.d_mm || 400) * S);
    const bf = Math.max(0.12, (item.bf_mm || 180) * S);
    const tf = Math.max(0.010, (item.tf_mm || 13.5) * S);
    const tw = Math.max(0.007, (item.tw_mm || 8.6) * S);
    const spanL = Math.max(1.8, Number(item.span_L_m) || 6.0);
    const isPaired = (item.paired_sides === 2);
    const dxB = Math.max(0.25, (item.brace_dx_mm || item.d_mm || 400) * S);

    const slabMat = new THREE.MeshStandardMaterial({
      color: 0x94a3b8, roughness: 0.85, metalness: 0.05,
      transparent: true, opacity: fullFrameMode ? 0.22 : 0.32, side: THREE.DoubleSide,
    });
    const slabH = 0.13;

    if (!fullFrameMode) {
      // حالت دیتیل نزدیک روی یک گره مهاربندی
      const segLen = Math.max(1.25, d * 2.8);
      _buildISection(root, segLen, d, bf, tf, tw, M.beamSteel, -segLen / 2, M.edgeCol);

      const slabW = isPaired ? Math.max(bf * 2.6, (bf / 2 + dxB + 0.24) * 2) : Math.max(bf * 2.5, dxB * 2.3 + 0.42);
      _addBox(root, segLen, slabH, slabW, slabMat, [0, d / 2 + slabH / 2, isPaired ? 0 : dxB * 0.34], M.edgeCol);
      for (const bx of _lin(-segLen * 0.42, segLen * 0.42, 6)) {
        _addBolt(root, bx, d / 2 + 0.045, 0, 0.010, 0.09, 'y', M.boltMat);
      }

      if (item.n_braces > 0) {
        _addFlyBraceNode3D(root, item, 0, M, labels, true);
      } else {
        labels.push({ pos: [0, d / 2 + slabH + 0.08, 0], text: `No Bracing Needed (L=${item.span_L_m}m ≤ Lb,max=${item.lb_max_m}m)`, color: '#34d399' });
      }
    } else {
      // حالت نمای کامل دهانه و قاب: دو ستون انتهایی + کل تیر اصلی + تمام تیرهای فرعی + تمام Fly-Braceها + دال
      const colW = Math.max(0.34, bf * 1.4, d * 0.52);
      const colH = Math.max(2.1, d * 3.1);
      const colT = Math.max(0.018, tf * 1.1);

      for (const sgn of [-1, 1]) {
        const cx = sgn * (spanL / 2 + colW / 2);
        const colM = _buildVerticalColumnMesh('BOX', colW, colW, colT, colT, colH, M.colSteel, M.edgeCol);
        colM.position.set(cx, 0, 0);
        root.add(colM);
      }

      _buildISection(root, spanL, d, bf, tf, tw, M.beamSteel, -spanL / 2, M.edgeCol);

      const secBeamHalfSpan = Math.max(1.35, bf / 2 + dxB + 0.75);
      const slabW = secBeamHalfSpan * 2.0;
      _addBox(root, spanL + colW * 1.6, slabH, slabW, slabMat, [0, d / 2 + slabH / 2, 0], M.edgeCol);
      const nShearStuds = Math.max(8, Math.min(28, Math.round(spanL * 2.5)));
      for (const bx of _lin(-spanL * 0.47, spanL * 0.47, nShearStuds)) {
        _addBolt(root, bx, d / 2 + 0.045, 0, 0.009, 0.09, 'y', M.boltMat);
      }

      // رسم تمام تیرهای فرعی / تیرچه‌های متصل به تیر اصلی
      const secHits = item.secondary_brace_positions_m || [];
      const sbD = Math.max(0.18, Math.min(d * 0.62, 0.30));
      const sbBf = Math.max(0.10, Math.min(bf * 0.65, 0.15));
      const sbTf = 0.011, sbTw = 0.007;
      const sbY = d / 2 - sbD / 2 - 0.005;
      const secBeamMat = new THREE.MeshStandardMaterial({ color: 0x059669, metalness: 0.5, roughness: 0.42 });

      for (const sm of secHits) {
        const sx = -spanL / 2 + sm;
        for (const zDir of [-1, 1]) {
          const gSec = new THREE.Group();
          _buildISection(gSec, secBeamHalfSpan - tw / 2, sbD, sbBf, sbTf, sbTw, secBeamMat, tw / 2, M.edgeCol);
          _addBox(gSec, 0.09, sbD * 0.72, 0.010, M.plateGreen, [tw / 2 + 0.045, 0, sbTw / 2 + 0.005], M.edgeCol);
          gSec.rotation.y = (zDir > 0) ? -Math.PI / 2 : Math.PI / 2;
          gSec.position.set(sx, sbY, 0);
          root.add(gSec);
        }
        labels.push({ pos: [sx, d / 2 + slabH + 0.08, -secBeamHalfSpan * 0.55], text: `Sec. Beam @ ${sm}m`, color: '#10b981' });
      }

      // رسم تمام مهاربندهای Fly-Brace طراحی‌شده در موقعیت‌های واقعی brace_positions_m
      const bPos = item.brace_positions_m || [];
      bPos.forEach((pm, idx) => {
        const bx = -spanL / 2 + pm;
        _addFlyBraceNode3D(root, item, bx, M, labels, idx === 0);
        labels.push({ pos: [bx, -d / 2 - 0.14, 0], text: `Fly-Brace #${idx + 1} @ ${pm}m`, color: '#fb923c' });
      });

      labels.push({
        pos: [0, d / 2 + slabH + 0.24, 0],
        text: `${item.beam_label} (${item.beam_section}) | L=${item.span_L_m}m | Fly-Braces: ${bPos.length} | Sec. Beams: ${secHits.length}`,
        color: '#38bdf8',
      });
    }

    const box = new THREE.Box3().setFromObject(root);
    const c = box.getCenter(new THREE.Vector3());
    root.position.sub(c);
    for (const lb of labels) lb.pos = [lb.pos[0] - c.x, lb.pos[1] - c.y, lb.pos[2] - c.z];
    const sz = box.getSize(new THREE.Vector3());
    return { root, labels, radius: Math.max(sz.x, sz.y, sz.z) * (fullFrameMode ? 1.18 : 1.48) };
  }

  // =========================================================================
  // ۴. پنل فعال «ویرایش دستی ابعاد و کنترل مجدد لحظه‌ای D/C» روی ویوی اتصال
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
        <input type="text" class="ltr vp-ed-inp" data-param="${key}" value="${val ?? ''}" />
      </div>
    `).join('');

    return `
      <div class="edit-drawer-head">
        <span>✏️ ویرایش دستی ابعاد اتصال</span>
        <div style="display:flex;align-items:center;gap:4px;">
          <button type="button" class="btn btn-sm btn-outline vp-ed-pin" style="padding:1px 6px;font-size:10px;" title="پین کردن وضعیت فعلی به‌عنوان مبنای مقایسه D/C و وزن">📌</button>
          <span class="pill ok vp-ed-status" style="font-size:10px;">فعال</span>
        </div>
      </div>
      <div class="edit-drawer-note" style="color:var(--text);background:rgba(14,165,233,0.10);border-color:rgba(14,165,233,0.35);">
        تغییر هر عدد بلافاصله روی مدل ۳بعدی اعمال می‌شود؛ برای کنترل آیین‌نامه‌ای روی «کنترل مجدد» بزنید.
      </div>
      <div class="edit-drawer-fields">${rowsHtml}</div>
      <div class="vp-ed-result" style="font-size:10.5px;line-height:1.55;display:none;padding:6px 8px;border-radius:6px;border:1px solid var(--border);background:var(--card-2);color:var(--text);"></div>
      <div class="edit-drawer-actions" style="display:flex;gap:5px;margin-top:4px;flex-wrap:wrap;">
        <button class="btn btn-success btn-sm vp-ed-check" style="flex:1;justify-content:center;">▶ کنترل مجدد</button>
        <button class="btn btn-primary btn-sm vp-ed-save" style="flex:1;justify-content:center;" title="ذخیره ابعاد دستی روی تیپ اتصال و به‌روزرسانی جدول و گزارش‌ها">💾 ذخیره روی تیپ</button>
        <button class="btn btn-sm btn-outline vp-ed-reset" title="بازگشت به ابعاد اولیه تیپ">↺</button>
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
      this.enableFrameToggle = Boolean(options.enableFrameToggle);
      this.fullFrameMode = true;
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
        <div class="vp-inspect-card" style="display:none;position:absolute;left:10px;bottom:10px;z-index:18;max-width:340px;background:rgba(15,23,42,0.94);border:1px solid var(--accent);border-radius:9px;padding:9px 12px;box-shadow:0 8px 24px rgba(0,0,0,0.45);direction:rtl;"></div>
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
            ${this.enableFrameToggle ? `
              <span class="vp-sep"></span>
              <button class="vp-btn vp-frame-toggle active" title="جابجایی بین نمای کامل دهانه/تیرچه‌ها و دیتیل نزدیک اتصال">🏗 نمای کامل قاب</button>
            ` : ''}
            ${this.enableEditDrawer ? `
              <span class="vp-sep"></span>
              <button class="vp-btn vp-edit-toggle" title="بازکردن پنل ویرایش دستی ابعاد اتصال و کنترل مجدد لحظه‌ای D/C">✏️ ویرایش ابعاد</button>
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
      this.inspectCard = this.host.querySelector('.vp-inspect-card');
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
      if (this.enableFrameToggle && q('.vp-frame-toggle')) {
        q('.vp-frame-toggle').onclick = (e) => {
          this.fullFrameMode = !this.fullFrameMode;
          e.currentTarget.classList.toggle('active', this.fullFrameMode);
          e.currentTarget.textContent = this.fullFrameMode ? '🏗 نمای کامل قاب' : '🔎 دیتیل نزدیک';
          if (this.mode !== '3d') this.setMode('3d');
          else this._render3DScene();
        };
      }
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

    _disposeWebGL() {
      if (this._animId) {
        cancelAnimationFrame(this._animId);
        this._animId = null;
      }
      if (this.modelGroup) {
        this.modelGroup.traverse((obj) => {
          if (obj.geometry && typeof obj.geometry.dispose === 'function') obj.geometry.dispose();
        });
        this.modelGroup = null;
      }
      if (this.renderer) {
        try {
          this.renderer.dispose();
          if (typeof this.renderer.forceContextLoss === 'function') this.renderer.forceContextLoss();
        } catch (_e) {}
        this.renderer = null;
      }
      this.scene = null;
      this.camera = null;
      this.orbit = null;
      this._glLost = false;
      const idx = _activeGLViewports.indexOf(this);
      if (idx !== -1) _activeGLViewports.splice(idx, 1);
    }

    _isGLContextLost() {
      if (!this.renderer || this._glLost) return true;
      try {
        const gl = this.renderer.getContext();
        return !gl || (typeof gl.isContextLost === 'function' && gl.isContextLost());
      } catch (_e) {
        return true;
      }
    }

    _ensureThreeInit() {
      if (typeof window.THREE === 'undefined') return;
      if (this.renderer && !this._isGLContextLost()) {
        _touchGLViewport(this);
        return;
      }
      if (this.renderer) this._disposeWebGL();
      _evictHiddenGLIfNeeded(this);

      const w = Math.max(200, this.stage3D.clientWidth || 500);
      const h = Math.max(180, this.stage3D.clientHeight || 320);

      this.scene = new THREE.Scene();
      this.camera = new THREE.PerspectiveCamera(40, w / h, 0.02, 80);
      try {
        this.renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: 'high-performance' });
      } catch (_err) {
        this.renderer = null;
        return;
      }
      this._glLost = false;
      this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
      this.renderer.setSize(w, h);
      this.stage3D.innerHTML = '';
      this.stage3D.appendChild(this.renderer.domElement);
      _touchGLViewport(this);

      this.renderer.domElement.addEventListener('webglcontextlost', (ev) => {
        ev.preventDefault();
        this._glLost = true;
      }, false);
      this.renderer.domElement.addEventListener('webglcontextrestored', () => {
        this._glLost = false;
        if (this.mode === '3d' && this._threeBuilder) this._render3DScene();
      }, false);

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
      this._bindInspectClick();
      this._startLoop();
    }

    _bindInspectClick() {
      const dom = this.renderer.domElement;
      const ray = new THREE.Raycaster();
      const ptr = new THREE.Vector2();
      let downPt = null, prevMesh = null, prevEmissive = null;

      const clearHi = () => {
        if (prevMesh && prevMesh.material && prevMesh.material.emissive && prevEmissive !== null) {
          prevMesh.material.emissive.setHex(prevEmissive);
        }
        prevMesh = null; prevEmissive = null;
      };

      dom.addEventListener('pointerdown', (ev) => {
        if (ev.button === 0) downPt = { x: ev.clientX, y: ev.clientY };
      });

      dom.addEventListener('pointerup', (ev) => {
        if (ev.button !== 0 || !downPt || !this.modelGroup || this.mode !== '3d') return;
        const moved = Math.hypot(ev.clientX - downPt.x, ev.clientY - downPt.y);
        downPt = null;
        if (moved > 5) return;

        const rect = dom.getBoundingClientRect();
        ptr.x = ((ev.clientX - rect.left) / rect.width) * 2 - 1;
        ptr.y = -((ev.clientY - rect.top) / rect.height) * 2 + 1;
        ray.setFromCamera(ptr, this.camera);
        const hits = ray.intersectObjects(this.modelGroup.children, true).filter((h) => h.object.isMesh);

        clearHi();
        const card = this.inspectCard;
        if (!card) return;
        for (const hit of hits) {
          let obj = hit.object, info = null;
          while (obj && obj !== this.modelGroup) {
            if (obj.userData && obj.userData.inspect) { info = obj.userData.inspect; break; }
            obj = obj.parent;
          }
          if (info) {
            if (hit.object.material && hit.object.material.emissive) {
              prevMesh = hit.object;
              prevEmissive = hit.object.material.emissive.getHex();
              hit.object.material = hit.object.material.clone();
              hit.object.material.emissive.setHex(0x1d4ed8);
            }
            card.innerHTML = `<div style="display:flex;justify-content:space-between;align-items:center;gap:10px;margin-bottom:4px;">
              <strong style="color:${info.color || '#38bdf8'};font-size:12px;">${info.title}</strong>
              <button onclick="this.closest('.vp-inspect-card').style.display='none'" style="background:none;border:none;color:#94a3b8;cursor:pointer;font-size:13px;">✕</button>
            </div><div style="font-size:11px;line-height:1.65;color:#e2e8f0;">${info.desc}</div>`;
            card.style.display = 'block';
            return;
          }
        }
        card.style.display = 'none';
      });
    }

    _isHostVisible() {
      // نکته مهم DOM: برای position:fixed (حالت تمام‌صفحه) مقدار offsetParent برابر null است!
      return !!(this.host && (this.host.offsetWidth > 0 || this.host.offsetHeight > 0));
    }

    _startLoop() {
      if (this._animId) return;
      const tick = () => {
        this._animId = requestAnimationFrame(tick);
        if (this.mode !== '3d') return;
        if (!this._isHostVisible()) return;
        if (this._isGLContextLost()) {
          if (this._threeBuilder && !this._recoveringGL) {
            this._recoveringGL = true;
            setTimeout(() => {
              this._recoveringGL = false;
              if (this.mode === '3d' && this._isHostVisible()) {
                this._disposeWebGL();
                this._render3DScene();
              }
            }, 30);
          }
          return;
        }
        if (this.renderer && this.scene && this.camera) {
          const moved = this.orbit && this.orbit.update();
          if (moved) this._updateLabelsProjection();
          this.renderer.render(this.scene, this.camera);
        }
      };
      tick();
    }

    _resizeThree() {
      if (this.mode === '3d' && this._threeBuilder && this._isHostVisible()) {
        if (!this.renderer || this._isGLContextLost()) {
          this._render3DScene();
          return;
        }
      }
      if (!this.renderer || !this.camera) return;
      const w = this.stage3D.clientWidth || this.host.clientWidth;
      const h = this.stage3D.clientHeight || this.host.clientHeight;
      if (w < 10 || h < 10) return;
      this.camera.aspect = w / h;
      this.camera.updateProjectionMatrix();
      this.renderer.setSize(w, h);
      if (this.scene) this.renderer.render(this.scene, this.camera);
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
        this._origDrawerData = JSON.parse(JSON.stringify(data));
        this.editDrawer.innerHTML = _buildEditDrawerHTML(data);
        this._bindEditDrawerEvents();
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
        if (this.inspectCard) this.inspectCard.style.display = 'none';
        this.modelGroup.traverse((o) => { if (o.geometry && o.geometry.dispose) o.geometry.dispose(); });
        this.scene.remove(this.modelGroup);
        this.modelGroup = null;
      }
      const built = this._threeBuilder(this._currentData, this.fullFrameMode);
      this.modelGroup = built.root;
      this.scene.add(this.modelGroup);
      this._applyWireframe();

      const grid = this.scene.getObjectByName('__grid');
      if (grid) {
        const box = new THREE.Box3().setFromObject(this.modelGroup);
        grid.position.y = box.min.y - 0.12;
        const gScale = Math.max(1, (built.radius || 2.5) / 2.6);
        grid.scale.set(gScale, 1, gScale);
      }

      const _sameLive = (this.hostId === 'st3dHost' && this._lastLiveBuilder === this._threeBuilder && this._hasRenderedOnce);
      this._lastLiveBuilder = this._threeBuilder;
      this._hasRenderedOnce = true;
      if (!_sameLive) {
        this.orbit.setDefaults(built.radius || 2.5, Math.PI / 3.0, Math.PI / 4.2, new THREE.Vector3(0, 0, 0));
      }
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
      const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
      svg.setAttribute('class', 'vp-leader-svg');
      this.labelsLayer.appendChild(svg);
      this._leaderSvg = svg;

      this._labels3D = labels.map((lb) => {
        const col = lb.color || '#38bdf8';
        const line = document.createElementNS('http://www.w3.org/2000/svg', 'line');
        line.setAttribute('stroke', col);
        line.setAttribute('stroke-width', '1.15');
        line.setAttribute('stroke-dasharray', '3,2');
        line.setAttribute('opacity', '0.78');
        svg.appendChild(line);

        const dot = document.createElementNS('http://www.w3.org/2000/svg', 'circle');
        dot.setAttribute('r', '3.3');
        dot.setAttribute('fill', col);
        dot.setAttribute('stroke', '#0f172a');
        dot.setAttribute('stroke-width', '1.1');
        svg.appendChild(dot);

        const el = document.createElement('div');
        el.className = 'vp-3d-label';
        el.textContent = lb.text;
        if (lb.detail) el.title = lb.detail;
        el.style.borderColor = col;
        el.style.color = '#f8fafc';
        this.labelsLayer.appendChild(el);
        return { vec: new THREE.Vector3(lb.pos[0], lb.pos[1], lb.pos[2]), el, line, dot };
      });
    }

    _updateLabelsProjection() {
      if (!this.camera || !this._labels3D.length || this.mode !== '3d') return;
      const w = this.stage3D.clientWidth;
      const h = this.stage3D.clientHeight;
      if (w < 10 || h < 10) return;
      if (this._leaderSvg) {
        this._leaderSvg.setAttribute('width', String(w));
        this._leaderSvg.setAttribute('height', String(h));
      }

      const camDist = (this.orbit && this.orbit.spherical) ? this.orbit.spherical.radius : this.camera.position.length();
      const baseR = (this.orbit && this.orbit.defaultSpherical) ? this.orbit.defaultSpherical.radius : Math.max(1.5, camDist);
      const distScale = Math.max(0.72, Math.min(1.06, Math.pow(baseR / Math.max(0.25, camDist), 0.35)));

      const visible = [];
      for (const item of this._labels3D) {
        const p = item.vec.clone().project(this.camera);
        if (p.z > 1 || p.z < -1) {
          item.el.style.display = 'none';
          item.line.style.display = 'none';
          item.dot.style.display = 'none';
        } else {
          const ax = (p.x * 0.5 + 0.5) * w;
          const ay = (-p.y * 0.5 + 0.5) * h;
          const side = ax >= w * 0.5 ? 1 : -1;
          const offX = side * Math.min(68, Math.max(26, w * 0.065));
          const offY = (ay < h * 0.35 ? -20 : (ay > h * 0.65 ? 20 : -16));
          const lx = Math.max(66, Math.min(w - 66, ax + offX));
          const ly = Math.max(54, Math.min(h - 18, ay + offY));
          visible.push({ item, ax, ay, lx, ly, side });
        }
      }

      for (const sgn of [-1, 1]) {
        const grp = visible.filter((v) => v.side === sgn).sort((a, b) => a.ly - b.ly);
        const minGap = 21 * distScale;
        for (let i = 1; i < grp.length; i++) {
          if (grp[i].ly - grp[i - 1].ly < minGap) grp[i].ly = Math.min(h - 16, grp[i - 1].ly + minGap);
        }
        for (let i = grp.length - 2; i >= 0; i--) {
          if (grp[i + 1].ly - grp[i].ly < minGap) grp[i].ly = Math.max(52, grp[i + 1].ly - minGap);
        }
      }

      for (const v of visible) {
        const { item, ax, ay, lx, ly } = v;
        item.el.style.display = 'block';
        item.el.style.left = lx.toFixed(1) + 'px';
        item.el.style.top = ly.toFixed(1) + 'px';
        item.el.style.transform = `translate(-50%, -50%) scale(${distScale.toFixed(3)})`;
        item.dot.style.display = 'block';
        item.dot.setAttribute('cx', ax.toFixed(1));
        item.dot.setAttribute('cy', ay.toFixed(1));
        item.line.style.display = 'block';
        item.line.setAttribute('x1', ax.toFixed(1));
        item.line.setAttribute('y1', ay.toFixed(1));
        item.line.setAttribute('x2', lx.toFixed(1));
        item.line.setAttribute('y2', ly.toFixed(1));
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

    _applyDrawerOverridesToData(ov) {
      if (!this._origDrawerData) return null;
      const clone = JSON.parse(JSON.stringify(this._origDrawerData));
      const r = clone.design || (clone.design = {});
      const fl = r.flange_connection || (r.flange_connection = {});
      const wb = r.web_connection || (r.web_connection = {});
      const gm = r.geometry || (r.geometry = {});
      const ct = String(r.conn_type || 'WFP').toUpperCase();
      const nf = (k, def) => { const v = parseFloat(ov[k]); return Number.isFinite(v) ? v : def; };
      if (ct === 'RBS') {
        gm.a_mm = nf('a_mm', gm.a_mm);
        gm.b_mm = nf('b_mm', gm.b_mm);
        gm.c_mm = nf('c_mm', gm.c_mm);
        wb.plate_thickness_mm = nf('web_t_mm', wb.plate_thickness_mm);
        if (ov.web_bolt) wb.bolt_type = String(ov.web_bolt).trim();
        wb.bolt_count = Math.max(2, Math.round(nf('web_n', wb.bolt_count || 4)));
        wb.bolt_rows = wb.bolt_count;
      } else if (ct === 'TREE_SPLICE') {
        fl.stub_length_cm = nf('stub_cm', fl.stub_length_cm);
        fl.stub_length_mm = fl.stub_length_cm * 10;
        fl.tp_top_mm = nf('tp_top_mm', fl.tp_top_mm);
        fl.tp_bottom_mm = nf('tp_bot_mm', fl.tp_bottom_mm);
        fl.plate_total_length_mm = nf('l_splice_mm', fl.plate_total_length_mm);
        if (ov.fl_bolt) fl.bolt_type = String(ov.fl_bolt).trim();
        fl.n_bolts_per_side = Math.max(4, Math.round(nf('fl_n', fl.n_bolts_per_side || 8)));
        wb.splice_plate_thickness_mm = nf('web_t_mm', wb.splice_plate_thickness_mm);
      } else if (ct === 'BFP') {
        fl.plate_thickness_mm = nf('tp_mm', fl.plate_thickness_mm);
        fl.plate_length_mm = nf('lp_mm', fl.plate_length_mm);
        if (ov.fl_bolt) fl.bolt_type = String(ov.fl_bolt).trim();
        fl.total_bolt_count = Math.max(4, Math.round(nf('fl_n', fl.total_bolt_count || 8)));
        wb.plate_thickness_mm = nf('web_t_mm', wb.plate_thickness_mm);
      } else {
        const pt = fl.plate_top || (fl.plate_top = {});
        const pb = fl.plate_bottom || (fl.plate_bottom = {});
        pt.t_mm = nf('ta_mm', pt.t_mm);
        pb.t_mm = nf('tb_mm', pb.t_mm);
        const lf = nf('l_final_mm', pt.L_final_mm);
        pt.L_final_mm = lf; pb.L_final_mm = lf;
        pt.weld_aw_mm = nf('aw_top_mm', pt.weld_aw_mm);
        pb.weld_aw_mm = nf('aw_bot_mm', pb.weld_aw_mm);
        if (ov.web_ang) wb.selected_profile = String(ov.web_ang).trim();
      }
      return clone;
    }

    _bindEditDrawerEvents() {
      if (!this.editDrawer) return;
      const readOv = () => {
        const ov = {};
        this.editDrawer.querySelectorAll('.vp-ed-inp').forEach((inp) => {
          ov[inp.dataset.param] = inp.value;
        });
        return ov;
      };
      const applyLive3D = () => {
        const updated = this._applyDrawerOverridesToData(readOv());
        if (!updated) return;
        this._currentData = updated;
        if (this.mode === '3d') this._render3DScene();
        else {
          this._svgHtml = SVGDrawers.drawConnection(updated);
          this._render2DSvg();
        }
      };
      const btnChk = this.editDrawer.querySelector('.vp-ed-check');
      const btnSave = this.editDrawer.querySelector('.vp-ed-save');
      const btnRst = this.editDrawer.querySelector('.vp-ed-reset');
      const btnPin = this.editDrawer.querySelector('.vp-ed-pin');
      const resBox = this.editDrawer.querySelector('.vp-ed-result');
      const stPill = this.editDrawer.querySelector('.vp-ed-status');
      let refDcr = Number(this._origDrawerData && this._origDrawerData.design && this._origDrawerData.design.max_dcr || 0);
      let refTotalWt = null;
      let lastCheckData = null;
      if (btnPin) {
        btnPin.onclick = () => {
          if (lastCheckData) {
            refDcr = Number(lastCheckData.max_dcr || refDcr);
            if (lastCheckData.weight && Number(lastCheckData.weight.total_weight_kg) > 0) {
              refTotalWt = Number(lastCheckData.weight.total_weight_kg);
            }
            btnPin.classList.add('ux-btn-dirty');
            if (window.App && App.toast) App.toast(`📌 مبنای مقایسه کشوی ۳بعدی ثبت شد (D/C=${refDcr.toFixed(3)})`, 'info');
          } else {
            if (window.App && App.toast) App.toast('ابتدا یک بار «کنترل مجدد» را بزنید تا مبنا پین شود.', 'warn');
          }
        };
      }
      const setDrawerDirty = (dirty) => {
        if (btnSave) {
          btnSave.classList.toggle('ux-btn-dirty', dirty);
          if (!btnSave.disabled) btnSave.textContent = dirty ? '● ذخیره روی تیپ' : '💾 ذخیره روی تیپ';
        }
        if (window.UXPro && typeof UXPro.setDirty === 'function') UXPro.setDirty(dirty, 'کشوی ۳بعدی اتصال');
      };
      this.editDrawer.querySelectorAll('.vp-ed-inp').forEach((inp) => {
        inp.addEventListener('input', () => setDrawerDirty(true));
        inp.addEventListener('change', () => { setDrawerDirty(true); applyLive3D(); });
      });

      if (btnChk) {
        btnChk.onclick = async () => {
          const ov = readOv();
          applyLive3D();
          const tid = this._origDrawerData && this._origDrawerData.type_id;
          if (!tid || !window.pywebview || !window.pywebview.api || !window.pywebview.api.recheck_rigid_connection_manual) {
            if (resBox) { resBox.style.display = 'block'; resBox.textContent = 'نمای ۳بعدی با ابعاد جدید به‌روزرسانی شد.'; }
            return;
          }
          btnChk.disabled = true;
          btnChk.textContent = '⏳ در حال کنترل...';
          try {
            const resp = await window.pywebview.api.recheck_rigid_connection_manual(tid, ov);
            if (!resp || !resp.ok) {
              if (resBox) { resBox.style.display = 'block'; resBox.innerHTML = `<span style="color:#f87171;">✖ ${(resp && resp.error) || 'خطا در کنترل مجدد'}</span>`; }
            } else {
              const d = resp.data;
              lastCheckData = d;
              const deltaTxt = refDcr > 0
                ? `<span class="ltr" style="color:${d.max_dcr <= refDcr ? 'var(--success,#22c55e)' : 'var(--warn,#f59e0b)'};">(${refDcr.toFixed(3)} → ${Number(d.max_dcr).toFixed(3)})</span>`
                : '';
              let wtHtml = '';
              if (d.weight && Number(d.weight.total_weight_kg) > 0) {
                const wAfter = Number(d.weight.total_weight_kg);
                const wRef = (refTotalWt !== null) ? refTotalWt : Number(d.weight.before_total_kg || wAfter);
                const dW = Math.round((wAfter - wRef) * 10) / 10;
                const dPct = wRef > 0 ? Math.round((dW / wRef) * 1000) / 10 : 0;
                const wCol = dW < -0.5 ? 'var(--success,#22c55e)' : (dW > 0.5 ? 'var(--warn,#f59e0b)' : 'var(--muted)');
                const sgn = dW > 0 ? '+' : '';
                const mCnt = Number(d.member_count || 0);
                wtHtml = `<br/><span style="color:var(--muted);">⚖️ وزن تیپ${mCnt ? ` (${mCnt} تیر)` : ''}: <b class="ltr">${wAfter.toLocaleString()} kg</b> <span class="ltr" style="color:${wCol};font-weight:700;">(${sgn}${dW} kg / ${sgn}${dPct}%)</span></span>`;
              }
              if (stPill) {
                stPill.className = 'pill ' + (d.is_ok ? 'ok' : 'bad') + ' vp-ed-status';
                stPill.textContent = `${d.is_ok ? '✔ OK' : '✖ NG'} | D/C=${d.max_dcr}`;
              }
              if (resBox) {
                resBox.style.display = 'block';
                resBox.innerHTML = `<strong style="color:${d.is_ok ? 'var(--success,#22c55e)' : 'var(--danger,#ef4444)'};">${d.is_ok ? '✔ قبول' : '✖ نیازمند اصلاح'} — D/C = ${d.max_dcr}</strong> ${deltaTxt}${wtHtml}<br/><span style="color:var(--muted);">حاکم: ${d.governing_check || '-'}</span>`;
              }
              const tbl = document.getElementById('tblChecksBody');
              if (tbl && Array.isArray(d.checks)) {
                tbl.innerHTML = d.checks.map((c) => `<tr>
                  <td>${c.name}</td><td class="ltr">${c.clause}</td>
                  <td class="num">${c.demand}</td><td class="num">${c.capacity} ${c.unit}</td>
                  <td class="num">${c.dcr}</td>
                  <td>${c.is_ok ? '<span class="pill ok">OK</span>' : '<span class="pill bad">NG</span>'}</td>
                </tr>`).join('');
              }
            }
          } catch (err) {
            if (resBox) { resBox.style.display = 'block'; resBox.innerHTML = `<span style="color:#f87171;">✖ ${err}</span>`; }
          } finally {
            btnChk.disabled = false;
            btnChk.textContent = '▶ کنترل مجدد';
          }
        };
      }
      if (btnSave) {
        btnSave.onclick = async () => {
          const ov = readOv();
          const tid = this._origDrawerData && this._origDrawerData.type_id;
          if (!tid || !window.pywebview || !window.pywebview.api || !window.pywebview.api.save_rigid_connection_manual) {
            if (window.App && App.toast) App.toast('امکان ذخیره بدون اتصال به هسته پایتون نیست.', 'warn');
            return;
          }
          btnSave.disabled = true;
          btnSave.textContent = '⏳ ذخیره...';
          try {
            const resp = await window.pywebview.api.save_rigid_connection_manual(tid, ov);
            if (!resp || !resp.ok) {
              const errMsg = (resp && resp.error) || 'خطا در ذخیره ابعاد دستی';
              if (resBox) { resBox.style.display = 'block'; resBox.innerHTML = `<span style="color:#f87171;">✖ ${errMsg}</span>`; }
              if (window.App && App.toast) App.toast(errMsg, 'err');
            } else {
              const d = resp.data;
              setDrawerDirty(false);
              if (window.App && App.toast) {
                App.toast(`💾 ابعاد دستی تیپ ${tid} ذخیره شد (D/C: ${d.before_dcr} → ${d.after_dcr})`, d.is_ok ? 'ok' : 'warn');
              }
              if (d.typification && window.App && typeof App.updateDesignResults === 'function') {
                App.updateDesignResults(d.typification, tid);
              }
            }
          } catch (err) {
            if (window.App && App.toast) App.toast(String(err), 'err');
          } finally {
            btnSave.disabled = false;
            btnSave.textContent = '💾 ذخیره روی تیپ';
          }
        };
      }
      if (btnRst) {
        btnRst.onclick = () => {
          setDrawerDirty(false);
          if (!this._origDrawerData) return;
          this._currentData = JSON.parse(JSON.stringify(this._origDrawerData));
          this.editDrawer.innerHTML = _buildEditDrawerHTML(this._currentData);
          this._bindEditDrawerEvents();
          if (this.mode === '3d') this._render3DScene();
          else {
            this._svgHtml = SVGDrawers.drawConnection(this._currentData);
            this._render2DSvg();
          }
        };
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
      const doSync = () => { this._resizeThree(); this._updateLabelsProjection(); };
      requestAnimationFrame(doSync);
      setTimeout(doSync, 45);
      setTimeout(doSync, 160);
    }
  }

  function _getOrCreate(hostId, opts) {
    const curEl = document.getElementById(hostId);
    const prev = instances.get(hostId);
    if (prev && curEl && prev.host !== curEl) {
      try {
        if (prev.rafId) cancelAnimationFrame(prev.rafId);
        if (prev.resizeObs) prev.resizeObs.disconnect();
        if (prev.renderer) prev.renderer.dispose();
      } catch (_e) {}
      instances.delete(hostId);
    }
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
      const vp = _getOrCreate(hostId, { supports3D: true, enableEditDrawer: hostId !== 'st3dHost' && !String(hostId || '').startsWith('ct') });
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
    showBeamBracing(hostId, item) {
      const vp = _getOrCreate(hostId, { supports3D: true, enableFrameToggle: true });
      vp.render({ svgHtml: SVGDrawers.drawBeamBracing(item), threeBuilder: (d, full) => _buildFlyBrace3D(d, full), data: item });
    },
    showCustom3D(hostId, svgHtml, threeBuilder, data) {
      const vp = _getOrCreate(hostId, { supports3D: true });
      vp.render({ svgHtml, threeBuilder, data });
    },
    show2DZoomable(hostId, svgHtml, onBind2D = null) {
      const vp = _getOrCreate(hostId, { supports3D: false });
      vp.render({ svgHtml, threeBuilder: null, data: null, onBind2D });
    },
    setViewBox(hostId, vb) {
      const vp = instances.get(hostId);
      if (!vp || !vb) return;
      vp._svgCurVB = { x: vb.x, y: vb.y, w: vb.w, h: vb.h };
      const svg = vp.stage2D && vp.stage2D.querySelector('svg');
      if (svg) svg.setAttribute('viewBox', `${vb.x.toFixed(2)} ${vb.y.toFixed(2)} ${vb.w.toFixed(2)} ${vb.h.toFixed(2)}`);
    },
    resetView(hostId) {
      const vp = instances.get(hostId);
      if (vp) vp._resetView();
    },
  };
})();
window.ThreeViewers = ThreeViewers;