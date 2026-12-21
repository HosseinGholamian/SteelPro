/* ui_web/assets/building_3d.js — موتور ۳بعدی کل اسکلت سازه با InstancedMesh (۶۰ فریم بر ثانیه برای برج‌های ۳۵+ طبقه) */
window.Building3D = (() => {
  const $ = (id) => document.getElementById(id);

  let hostEl = null;
  let canvasWrap = null;
  let scene = null, camera = null, renderer = null, animId = null;
  let resizeObs = null;

  let modelData = null;
  let center = { x: 0, y: 0, z: 0 };
  let radius = 30;

  let meshCols = null, meshBeams = null, meshBraces = null;
  let cutPlaneGroup = null;
  let selectBox = null;

  let activeStoryName = '';
  let activeStoryIdx = -1;
  let isolateStory = false;
  let showCutPlane = true;
  let showBraces = true;
  let renderStyle = 'extruded';
  let colorMode = 'element';
  let highlightTypeId = '';
  let selectedMember = null;

  const orb = {
    theta: Math.PI * 0.24,
    phi: Math.PI * 0.34,
    dist: 65,
    target: null,
    tTheta: Math.PI * 0.24,
    tPhi: Math.PI * 0.34,
    tDist: 65,
    tTarget: null,
    dragging: 0,
    px: 0, py: 0,
    downX: 0, downY: 0,
  };

  const TYPE_PALETTE = [
    0x38bdf8, 0x22c55e, 0xf59e0b, 0xa855f7, 0xec4899,
    0x14b8a6, 0xf97316, 0x6366f1, 0x84cc16, 0x06b6d4,
  ];
  function _hashColor(str) {
    if (!str) return 0x64748b;
    let h = 0;
    for (let i = 0; i < str.length; i++) h = ((h << 5) - h + str.charCodeAt(i)) | 0;
    return TYPE_PALETTE[Math.abs(h) % TYPE_PALETTE.length];
  }

  function _storyColor(idx, total) {
    const t = total > 1 ? (idx / (total - 1)) : 0.5;
    const c = new THREE.Color();
    c.setHSL(0.56 - t * 0.48, 0.78, 0.56);
    return c.getHex();
  }

  function _to3(x, y, z) {
    return new THREE.Vector3(x - center.x, z - center.z, -(y - center.y));
  }

  function _ensureInit() {
    hostEl = $('fullBuilding3dHost');
    if (!hostEl || typeof window.THREE === 'undefined') return false;
    if (renderer) return true;

    canvasWrap = hostEl.querySelector('.b3d-canvas-wrap');
    if (!canvasWrap) {
      canvasWrap = document.createElement('div');
      canvasWrap.className = 'b3d-canvas-wrap';
      canvasWrap.style.cssText = 'width:100%;height:100%;position:relative;cursor:grab;';
      hostEl.appendChild(canvasWrap);
    }

    scene = new THREE.Scene();
    _syncBg();

    const w = Math.max(200, canvasWrap.clientWidth);
    const h = Math.max(200, canvasWrap.clientHeight);
    camera = new THREE.PerspectiveCamera(42, w / h, 0.2, 2000);
    orb.target = new THREE.Vector3(0, 0, 0);
    orb.tTarget = new THREE.Vector3(0, 0, 0);

    renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: 'high-performance' });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.setSize(w, h);
    canvasWrap.innerHTML = '';
    canvasWrap.appendChild(renderer.domElement);

    const amb = new THREE.AmbientLight(0xffffff, 0.68);
    scene.add(amb);
    const dir1 = new THREE.DirectionalLight(0xffffff, 0.72);
    dir1.position.set(80, 140, 90);
    scene.add(dir1);
    const dir2 = new THREE.DirectionalLight(0x93c5fd, 0.35);
    dir2.position.set(-90, 60, -80);
    scene.add(dir2);

    _bindPointer();

    if (typeof ResizeObserver !== 'undefined') {
      resizeObs = new ResizeObserver(() => resize());
      resizeObs.observe(canvasWrap);
    }
    window.addEventListener('resize', resize);

    const tick = () => {
      animId = requestAnimationFrame(tick);
      if (!renderer || !scene || !camera) return;
      if (hostEl.offsetParent === null) return;
      orb.theta += (orb.tTheta - orb.theta) * 0.18;
      orb.phi += (orb.tPhi - orb.phi) * 0.18;
      orb.dist += (orb.tDist - orb.dist) * 0.18;
      orb.target.lerp(orb.tTarget, 0.18);

      const sp = Math.sin(orb.phi), cp = Math.cos(orb.phi);
      camera.position.set(
        orb.target.x + orb.dist * sp * Math.sin(orb.theta),
        orb.target.y + orb.dist * cp,
        orb.target.z + orb.dist * sp * Math.cos(orb.theta)
      );
      camera.lookAt(orb.target);
      renderer.render(scene, camera);
    };
    tick();
    return true;
  }

  function _syncBg() {
    if (!scene) return;
    const isLight = document.body.classList.contains('light');
    scene.background = new THREE.Color(isLight ? 0xf1f5f9 : 0x0c1118);
  }

  function resize() {
    if (!renderer || !camera || !canvasWrap) return;
    const w = canvasWrap.clientWidth;
    const h = canvasWrap.clientHeight;
    if (w < 10 || h < 10) return;
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
    renderer.setSize(w, h);
  }

  function _bindPointer() {
    const dom = renderer.domElement;
    dom.addEventListener('contextmenu', (e) => e.preventDefault());
    dom.addEventListener('pointerdown', (e) => {
      orb.px = e.clientX; orb.py = e.clientY;
      orb.downX = e.clientX; orb.downY = e.clientY;
      orb.dragging = (e.button === 2 || e.button === 1 || e.shiftKey) ? 2 : 1;
      dom.setPointerCapture && dom.setPointerCapture(e.pointerId);
      canvasWrap.style.cursor = 'grabbing';
    });
    dom.addEventListener('pointermove', (e) => {
      if (!orb.dragging) return;
      const dx = e.clientX - orb.px;
      const dy = e.clientY - orb.py;
      orb.px = e.clientX; orb.py = e.clientY;
      if (orb.dragging === 1) {
        orb.tTheta -= dx * 0.0075;
        orb.tPhi = Math.max(0.05, Math.min(Math.PI - 0.05, orb.tPhi - dy * 0.0075));
      } else {
        const panScale = orb.tDist * 0.0014;
        const right = new THREE.Vector3();
        const up = new THREE.Vector3();
        camera.matrix.extractBasis(right, up, new THREE.Vector3());
        orb.tTarget.addScaledVector(right, -dx * panScale);
        orb.tTarget.addScaledVector(up, dy * panScale);
      }
    });
    dom.addEventListener('pointerup', (e) => {
      const moved = Math.hypot(e.clientX - orb.downX, e.clientY - orb.downY);
      const wasLeft = (orb.dragging === 1);
      orb.dragging = 0;
      canvasWrap.style.cursor = 'grab';
      if (wasLeft && moved < 5) _pickAt(e);
    });
    dom.addEventListener('wheel', (e) => {
      e.preventDefault();
      const f = e.deltaY > 0 ? 1.12 : 0.89;
      orb.tDist = Math.max(3.0, Math.min(radius * 12, orb.tDist * f));
    }, { passive: false });
  }

  function _makeMemberMatrix(p1, p2, wX, wZ, hide = false) {
    const m = new THREE.Matrix4();
    if (hide) return m.makeScale(0, 0, 0);
    const dir = new THREE.Vector3().subVectors(p2, p1);
    const len = dir.length();
    if (len < 1e-4) return m.makeScale(0, 0, 0);
    const u = dir.divideScalar(len);
    const ref = Math.abs(u.y) > 0.96 ? new THREE.Vector3(1, 0, 0) : new THREE.Vector3(0, 1, 0);
    const right = new THREE.Vector3().crossVectors(ref, u).normalize();
    const fwd = new THREE.Vector3().crossVectors(u, right).normalize();
    const mid = new THREE.Vector3().addVectors(p1, p2).multiplyScalar(0.5);
    m.makeBasis(
      right.multiplyScalar(wX),
      u.multiplyScalar(len),
      fwd.multiplyScalar(wZ)
    );
    m.setPosition(mid);
    return m;
  }

  function _disposeOld() {
    [meshCols, meshBeams, meshBraces, cutPlaneGroup, selectBox].forEach((obj) => {
      if (!obj) return;
      scene.remove(obj);
      obj.traverse && obj.traverse((ch) => {
        if (ch.geometry) ch.geometry.dispose();
        if (ch.material) {
          if (Array.isArray(ch.material)) ch.material.forEach((mm) => mm.dispose());
          else ch.material.dispose();
        }
      });
    });
    meshCols = meshBeams = meshBraces = cutPlaneGroup = selectBox = null;
  }

  function _buildMeshes() {
    if (!modelData || !scene) return;
    _disposeOld();

    const b = modelData.bounds;
    center = {
      x: 0.5 * (b.min_x + b.max_x),
      y: 0.5 * (b.min_y + b.max_y),
      z: 0.5 * (b.min_z + b.max_z),
    };
    const spanX = Math.max(5, b.max_x - b.min_x);
    const spanY = Math.max(5, b.max_y - b.min_y);
    const spanZ = Math.max(4, b.max_z - b.min_z);
    radius = Math.max(12, Math.hypot(spanX, spanY, spanZ) * 0.62);

    const oldGrid = scene.getObjectByName('__b3d_ground');
    if (oldGrid) scene.remove(oldGrid);
    const gSize = Math.ceil(Math.max(spanX, spanY) * 1.45);
    const gHelper = new THREE.GridHelper(gSize, Math.min(40, Math.max(10, Math.round(gSize / 4))), 0x334155, 0x1e293b);
    gHelper.name = '__b3d_ground';
    gHelper.position.y = (b.min_z - center.z) - 0.05;
    scene.add(gHelper);

    const unitGeo = new THREE.BoxGeometry(1, 1, 1);
    const matStd = new THREE.MeshStandardMaterial({ color: 0xffffff, metalness: 0.35, roughness: 0.52 });

    const cols = modelData.columns || [];
    const beams = modelData.beams || [];
    const braces = modelData.braces || [];

    if (cols.length) {
      meshCols = new THREE.InstancedMesh(unitGeo, matStd.clone(), cols.length);
      meshCols.userData = { kind: 'column' };
      scene.add(meshCols);
    }
    if (beams.length) {
      meshBeams = new THREE.InstancedMesh(unitGeo, matStd.clone(), beams.length);
      meshBeams.userData = { kind: 'beam' };
      scene.add(meshBeams);
    }
    if (braces.length) {
      meshBraces = new THREE.InstancedMesh(unitGeo, matStd.clone(), braces.length);
      meshBraces.userData = { kind: 'brace' };
      scene.add(meshBraces);
    }

    cutPlaneGroup = new THREE.Group();
    const pGeo = new THREE.PlaneGeometry(spanX * 1.12, spanY * 1.12);
    pGeo.rotateX(-Math.PI / 2);
    const pFill = new THREE.Mesh(
      pGeo,
      new THREE.MeshBasicMaterial({ color: 0x38bdf8, transparent: true, opacity: 0.10, side: THREE.DoubleSide, depthWrite: false })
    );
    const pEdge = new THREE.LineSegments(
      new THREE.EdgesGeometry(pGeo),
      new THREE.LineBasicMaterial({ color: 0x38bdf8, transparent: true, opacity: 0.72 })
    );
    cutPlaneGroup.add(pFill, pEdge);
    scene.add(cutPlaneGroup);

    const sGeo = new THREE.BoxGeometry(1, 1, 1);
    selectBox = new THREE.Mesh(
      sGeo,
      new THREE.MeshBasicMaterial({ color: 0xfacc15, transparent: true, opacity: 0.65, depthTest: false })
    );
    selectBox.visible = false;
    selectBox.renderOrder = 99;
    scene.add(selectBox);

    _updateInstances();
    setCameraPreset('ISO', true);

    const badge = $('b3dStatsBadge');
    if (badge) {
      badge.textContent = `3D WebGL | Cols: ${cols.length} | Beams: ${beams.length} | Braces: ${braces.length} | Stories: ${(modelData.stories || []).length}`;
    }
  }

  function _updateInstances() {
    if (!modelData) return;
    const isStick = (renderStyle === 'stick');
    const colObj = new THREE.Color();
    const nStories = Math.max(1, (modelData.stories || []).length);

    if (meshCols) {
      const cols = modelData.columns || [];
      for (let i = 0; i < cols.length; i++) {
        const c = cols[i];
        const hide = isolateStory && activeStoryIdx >= 0 && (c[9] !== activeStoryIdx);
        const w1 = isStick ? 0.14 : Math.max(0.18, c[7]);
        const w2 = isStick ? 0.14 : Math.max(0.18, c[6]);
        meshCols.setMatrixAt(i, _makeMemberMatrix(_to3(c[0], c[1], c[2]), _to3(c[3], c[4], c[5]), w1, w2, hide));

        let hex = c[8] ? 0x38bdf8 : 0x60a5fa;
        if (highlightTypeId && c[13] && c[13] === highlightTypeId) {
          hex = 0xfacc15;
        } else if (colorMode === 'story') {
          hex = _storyColor(Math.max(0, c[9]), nStories);
        } else if (colorMode === 'type') {
          hex = c[13] ? _hashColor(c[13]) : 0x475569;
        } else if (activeStoryIdx >= 0 && c[9] === activeStoryIdx && !isolateStory) {
          hex = 0x7dd3fc;
        }
        colObj.setHex(hex);
        meshCols.setColorAt(i, colObj);
      }
      meshCols.instanceMatrix.needsUpdate = true;
      if (meshCols.instanceColor) meshCols.instanceColor.needsUpdate = true;
    }

    if (meshBeams) {
      const beams = modelData.beams || [];
      for (let i = 0; i < beams.length; i++) {
        const bm = beams[i];
        const hide = isolateStory && activeStoryIdx >= 0 && (bm[9] !== activeStoryIdx);
        const wSide = isStick ? 0.10 : Math.max(0.14, bm[7]);
        const wDepth = isStick ? 0.10 : Math.max(0.18, bm[6]);
        meshBeams.setMatrixAt(i, _makeMemberMatrix(_to3(bm[0], bm[1], bm[2]), _to3(bm[3], bm[4], bm[5]), wSide, wDepth, hide));

        const tid = bm[13] || bm[14] || '';
        const isHl = highlightTypeId && (bm[13] === highlightTypeId || bm[14] === highlightTypeId);
        let hex = bm[8] ? 0x64748b : 0x2563eb;
        if (isHl) {
          hex = 0xfacc15;
        } else if (colorMode === 'type') {
          hex = tid ? _hashColor(tid) : 0x475569;
        } else if (colorMode === 'status') {
          hex = bm[15] === 1 ? 0x22c55e : (bm[15] === -1 ? 0xef4444 : 0x475569);
        } else if (colorMode === 'story') {
          hex = _storyColor(Math.max(0, bm[9]), nStories);
        } else if (activeStoryIdx >= 0 && bm[9] === activeStoryIdx && !isolateStory) {
          hex = bm[8] ? 0x22d3ee : 0xf59e0b;
        }
        colObj.setHex(hex);
        meshBeams.setColorAt(i, colObj);
      }
      meshBeams.instanceMatrix.needsUpdate = true;
      if (meshBeams.instanceColor) meshBeams.instanceColor.needsUpdate = true;
    }

    if (meshBraces) {
      const braces = modelData.braces || [];
      for (let i = 0; i < braces.length; i++) {
        const br = braces[i];
        const hide = (!showBraces) || (isolateStory && activeStoryIdx >= 0 && br[7] !== activeStoryIdx);
        const w = isStick ? 0.12 : Math.max(0.16, br[6]);
        meshBraces.setMatrixAt(i, _makeMemberMatrix(_to3(br[0], br[1], br[2]), _to3(br[3], br[4], br[5]), w, w, hide));
        const hex = (activeStoryIdx >= 0 && br[7] === activeStoryIdx) ? 0xfb923c : 0xea580c;
        colObj.setHex(hex);
        meshBraces.setColorAt(i, colObj);
      }
      meshBraces.instanceMatrix.needsUpdate = true;
      if (meshBraces.instanceColor) meshBraces.instanceColor.needsUpdate = true;
    }

    if (cutPlaneGroup) {
      const stObj = (modelData.stories || [])[activeStoryIdx];
      if (stObj && showCutPlane) {
        cutPlaneGroup.visible = true;
        cutPlaneGroup.position.set(0, stObj.z_m - center.z, 0);
      } else {
        cutPlaneGroup.visible = false;
      }
    }
  }

  function _pickAt(ev) {
    if (!renderer || !camera || !modelData) return;
    const rect = renderer.domElement.getBoundingClientRect();
    const ptr = new THREE.Vector2(
      ((ev.clientX - rect.left) / rect.width) * 2 - 1,
      -((ev.clientY - rect.top) / rect.height) * 2 + 1
    );
    const ray = new THREE.Raycaster();
    ray.setFromCamera(ptr, camera);
    const targets = [meshBeams, meshCols, meshBraces].filter(Boolean);
    const hits = ray.intersectObjects(targets, false);
    if (!hits.length) {
      if (selectBox) selectBox.visible = false;
      selectedMember = null;
      _renderPropsBar(null);
      return;
    }
    const h = hits[0];
    const kind = h.object.userData.kind;
    const idx = h.instanceId;
    if (idx === undefined || idx === null) return;

    const arr = kind === 'column' ? modelData.columns : (kind === 'beam' ? modelData.beams : modelData.braces);
    const rec = arr[idx];
    if (!rec) return;

    selectedMember = { kind, idx, rec };
    if (selectBox) {
      const p1 = _to3(rec[0], rec[1], rec[2]);
      const p2 = _to3(rec[3], rec[4], rec[5]);
      const w = Math.max(0.28, (rec[6] || 0.3) * 1.35);
      const mat = _makeMemberMatrix(p1, p2, w, w, false);
      selectBox.matrixAutoUpdate = false;
      selectBox.matrix.copy(mat);
      selectBox.visible = true;
    }
    _renderPropsBar(selectedMember);

    const stIdx = kind === 'brace' ? rec[7] : rec[9];
    const stObj = (modelData.stories || [])[stIdx];
    if (stObj && stObj.name && stObj.name !== activeStoryName && window.App && typeof App.loadFloorPlan === 'function') {
      App.loadFloorPlan(stObj.name);
    }
  }

  function _renderPropsBar(sel) {
    const bar = $('etabsPropBar');
    if (!bar) return;
    if (!sel) {
      bar.innerHTML = '<span style="color:var(--muted);">💡 روی هر تیر، ستون یا مهاربند در نمای ۳بعدی کلیک کنید تا مشخصات مهندسی و تیپ اتصال آن نمایش داده شود (چپ‌درگ: چرخش | راست‌درگ: جابه‌جایی | اسکرول: زوم).</span>';
      return;
    }
    const r = sel.rec;
    const len = Math.hypot(r[3] - r[0], r[4] - r[1], r[5] - r[2]).toFixed(2);
    if (sel.kind === 'column') {
      const stName = (modelData.stories[r[9]] && modelData.stories[r[9]].name) || '-';
      const bp = r[13] || '';
      bar.innerHTML = `<div class="toolbar" style="gap:6px;">
        <span class="pill info">ستون (Column)</span>
        <span class="etabs-prop-kv">شناسه: <b>${r[11]} (#${r[10]})</b></span>
        <span class="etabs-prop-kv">طبقه: <b>${stName}</b></span>
        <span class="etabs-prop-kv">مقطع: <b>${r[12]}</b></span>
        <span class="etabs-prop-kv">طول: <b>${len} m</b></span>
        <span class="etabs-prop-kv">تراز Z: <b>${r[2]}→${r[5]} m</b></span>
        ${bp ? `<span class="etabs-prop-kv">کف‌ستون: <b style="color:#fbbf24;">${bp}</b></span>` : ''}
      </div>
      <div class="toolbar" style="gap:5px;">
        ${bp ? `<button class="btn btn-sm btn-primary" onclick="Building3D.jumpToModule('baseplate','${bp}')">↗ رفتن به کف‌ستون ${bp}</button>` : ''}
        <button class="btn btn-sm" onclick="Building3D.jumpToModule('scwb','')">SCWB</button>
        <button class="btn btn-sm" onclick="Building3D.jumpToModule('panelzone','')">چشمه اتصال</button>
      </div>`;
    } else if (sel.kind === 'beam') {
      const stName = (modelData.stories[r[9]] && modelData.stories[r[9]].name) || '-';
      const kindFa = r[8] ? 'تیر مفصلی (Pinned)' : 'تیر گیردار (Moment)';
      const rt = r[13] || '', st = r[14] || '';
      const statusHtml = r[15] === 1 ? '<span class="pill ok">قبول</span>' : (r[15] === -1 ? '<span class="pill bad">بررسی/رد</span>' : '');
      bar.innerHTML = `<div class="toolbar" style="gap:6px;">
        <span class="pill ${r[8] ? 'warn' : 'info'}">${kindFa}</span>
        <span class="etabs-prop-kv">شناسه: <b>${r[11]} (#${r[10]})</b></span>
        <span class="etabs-prop-kv">طبقه: <b>${stName}</b></span>
        <span class="etabs-prop-kv">مقطع: <b>${r[12]}</b></span>
        <span class="etabs-prop-kv">دهانه: <b>${len} m</b></span>
        ${rt ? `<span class="etabs-prop-kv">تیپ صلب: <b style="color:#38bdf8;">${rt}</b></span>` : ''}
        ${st ? `<span class="etabs-prop-kv">تیپ مفصلی: <b style="color:#c084fc;">${st}</b></span>` : ''}
        ${statusHtml}
      </div>
      <div class="toolbar" style="gap:5px;">
        <button class="btn btn-sm btn-primary" onclick="Building3D.jumpToModule('design','${rt || st}')">↗ باز کردن در اتصالات</button>
      </div>`;
    } else {
      const stName = (modelData.stories[r[7]] && modelData.stories[r[7]].name) || '-';
      bar.innerHTML = `<div class="toolbar" style="gap:6px;">
        <span class="pill warn">مهاربند (Brace)</span>
        <span class="etabs-prop-kv">شناسه: <b>${r[9]} (#${r[8]})</b></span>
        <span class="etabs-prop-kv">طبقه: <b>${stName}</b></span>
        <span class="etabs-prop-kv">مقطع: <b>${r[10]}</b></span>
        <span class="etabs-prop-kv">طول: <b>${len} m</b></span>
      </div>
      <div class="toolbar" style="gap:5px;">
        <button class="btn btn-sm btn-primary" onclick="Building3D.jumpToModule('bracing','')">↗ رفتن به ماژول مهاربند</button>
      </div>`;
    }
  }

  function jumpToModule(pageKey, typeId) {
    if (window.CadWorkbench) CadWorkbench.openPage(pageKey);
    if (pageKey === 'baseplate' && typeId && window.BasePlateUI) {
      setTimeout(() => BasePlateUI.selectType(typeId), 60);
    }
  }

  function setCameraPreset(mode, instant = false) {
    if (!modelData) return;
    let th = Math.PI * 0.24, ph = Math.PI * 0.34, d = radius * 1.65;
    let ty = 0;
    if (isolateStory && activeStoryIdx >= 0 && modelData.stories[activeStoryIdx]) {
      ty = modelData.stories[activeStoryIdx].z_m - center.z;
      d = radius * 1.15;
    }
    if (mode === 'TOP') { th = 0.001; ph = 0.06; d = radius * 1.55; }
    else if (mode === 'FRONT') { th = 0.0; ph = Math.PI * 0.5; d = radius * 1.65; }
    else if (mode === 'SIDE') { th = Math.PI * 0.5; ph = Math.PI * 0.5; d = radius * 1.65; }
    else if (mode === 'FIT') { th = orb.tTheta; ph = orb.tPhi; }

    orb.tTheta = th; orb.tPhi = ph; orb.tDist = d;
    if (orb.tTarget) orb.tTarget.set(0, ty, 0);
    if (instant) {
      orb.theta = th; orb.phi = ph; orb.dist = d;
      if (orb.target) orb.target.set(0, ty, 0);
    }
  }

  async function ensureLoaded(forceReload = false) {
    if (!_ensureInit()) return;
    if (modelData && !forceReload) {
      _updateInstances();
      resize();
      return;
    }
    if (!window.pywebview || !window.pywebview.api || typeof window.pywebview.api.get_full_3d_model !== 'function') return;
    try {
      const res = await window.pywebview.api.get_full_3d_model();
      if (!res || !res.ok || !res.data) return;
      modelData = res.data;
      if (activeStoryName) {
        activeStoryIdx = (modelData.stories || []).findIndex((s) => s.name === activeStoryName);
      }
      _buildMeshes();
      if (window.CadWorkbench) CadWorkbench.populateStories(modelData.stories || [], activeStoryName);
    } catch (e) {
      console.warn('Building3D load err:', e);
    }
  }

  function syncActiveStory(storyName, planHighlight = null) {
    activeStoryName = storyName || '';
    highlightTypeId = (planHighlight && planHighlight.typeId) ? planHighlight.typeId : '';
    if (modelData && modelData.stories) {
      activeStoryIdx = modelData.stories.findIndex((s) => s.name === activeStoryName);
      _updateInstances();
    } else {
      ensureLoaded(false);
    }
    if ($('etabsPane2DTitle')) $('etabsPane2DTitle').textContent = `PLAN VIEW (2D) — طبقه ${activeStoryName || '-'}`;
    if (window.CadWorkbench) CadWorkbench.markActiveStory(activeStoryName);
  }

  function setRenderStyle(s) { renderStyle = s || 'extruded'; _updateInstances(); }
  function setColorMode(m) { colorMode = m || 'element'; _updateInstances(); }
  function setIsolateStory(v) { isolateStory = Boolean(v); _updateInstances(); if (isolateStory) setCameraPreset('ISO', false); }
  function setShowCutPlane(v) { showCutPlane = Boolean(v); _updateInstances(); }
  function setShowBraces(v) { showBraces = Boolean(v); _updateInstances(); }
  function invalidate() { modelData = null; }
  function syncTheme() { _syncBg(); }

  return {
    ensureLoaded, syncActiveStory, setCameraPreset, resize, invalidate, syncTheme,
    setRenderStyle, setColorMode, setIsolateStory, setShowCutPlane, setShowBraces,
    jumpToModule,
  };
})();
