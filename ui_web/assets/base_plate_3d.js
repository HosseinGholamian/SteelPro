/* ui_web/assets/base_plate_3d.js — نمایشگر ۳بعدی تعاملی کف‌ستون (Three.js) */
window.BasePlate3D = (() => {
  function _addMesh(root, geom, mat, pos, edgeColor = 0x0f172a) {
    const m = new THREE.Mesh(geom, mat);
    if (pos) m.position.set(pos[0], pos[1], pos[2]);
    if (edgeColor !== null) {
      m.add(new THREE.LineSegments(
        new THREE.EdgesGeometry(geom, 24),
        new THREE.LineBasicMaterial({ color: edgeColor, transparent: true, opacity: 0.35 })
      ));
    }
    root.add(m);
    return m;
  }

  function _buildBasePlateScene(r) {
    const root = new THREE.Group();
    const labels = [];
    const S = 0.001;
    const B = Math.max(0.35, (r.B_mm || 500) * S);
    const D = Math.max(0.35, (r.D_mm || 500) * S);
    const tp = Math.max(0.015, (r.tp_mm || 30) * S);
    const gr = Math.max(0.040, (r.grout_mm || 50) * S);
    const dc = Math.max(0.15, (r.col_d_mm || 300) * S);
    const bfc = Math.max(0.15, (r.col_bf_mm || 300) * S);
    const tfc = Math.max(0.012, (r.col_tf_mm || 18) * S);
    const twc = Math.max(0.010, (r.col_tw_mm || 12) * S);
    const edge = Math.max(0.045, (r.edge_dist_mm || 60) * S);
    const hs = r.has_stiffeners ? Math.max(0.15, (r.stiffener_height_mm || 250) * S) : 0;
    const ts = r.has_stiffeners ? Math.max(0.010, (r.stiffener_thk_mm || 15) * S) : 0;
    const emb = Math.min(0.65, Math.max(0.30, ((r.anchor_embed_mm || 550) * S) * 0.72));
    const colH = Math.max(0.55, hs + 0.30);

    const mConc = new THREE.MeshStandardMaterial({ color: 0x94a3b8, roughness: 0.9, transparent: true, opacity: 0.24 });
    const mGrout = new THREE.MeshStandardMaterial({ color: 0xfde047, roughness: 0.8, transparent: true, opacity: 0.55 });
    const mPlate = new THREE.MeshStandardMaterial({ color: 0x475569, metalness: 0.55, roughness: 0.4 });
    const mCol = new THREE.MeshStandardMaterial({ color: 0x38bdf8, metalness: 0.45, roughness: 0.35 });
    const mCore = new THREE.MeshStandardMaterial({ color: 0xcbd5e1, roughness: 0.9, transparent: true, opacity: 0.5 });
    const mStiff = new THREE.MeshStandardMaterial({ color: 0xf97316, metalness: 0.4, roughness: 0.45 });
    const mRod = new THREE.MeshStandardMaterial({ color: 0xef4444, metalness: 0.65, roughness: 0.3 });
    const mTie = new THREE.MeshStandardMaterial({ color: 0x22c55e, metalness: 0.4, roughness: 0.5 });
    const mKey = new THREE.MeshStandardMaterial({ color: 0x0284c7, metalness: 0.5, roughness: 0.35 });
    const mBear = new THREE.MeshStandardMaterial({ color: 0x22c55e, transparent: true, opacity: 0.38 });

    const pedH = emb + 0.14;
    _addMesh(root, new THREE.BoxGeometry(B * 1.48, pedH, D * 1.48), mConc, [0, -gr - pedH / 2, 0], 0x475569);
    _addMesh(root, new THREE.BoxGeometry(B + 0.03, gr, D + 0.03), mGrout, [0, -gr / 2, 0], 0xb45309);
    labels.push({ pos: [B * 0.56, -gr * 0.5, D * 0.52], text: `Grout ${r.grout_mm || 50}mm (C≥${r.grout_fc_min_mpa || 50})`, color: '#fde047' });

    const plShape = new THREE.Shape();
    plShape.moveTo(-B / 2, -D / 2); plShape.lineTo(B / 2, -D / 2);
    plShape.lineTo(B / 2, D / 2); plShape.lineTo(-B / 2, D / 2);
    plShape.closePath();
    if ((r.air_vent_hole_mm || 0) >= 40) {
      const vh = new THREE.Path();
      vh.absarc(0, 0, 0.025, 0, Math.PI * 2, true);
      plShape.holes.push(vh);
    }
    const plGeom = new THREE.ExtrudeGeometry(plShape, { depth: tp, bevelEnabled: false, curveSegments: 20 });
    plGeom.rotateX(-Math.PI / 2);
    _addMesh(root, plGeom, mPlate, [0, 0, 0], 0x0f172a);
    labels.push({ pos: [0, tp + 0.03, D * 0.56], text: `PL ${Math.round(r.B_mm)}×${Math.round(r.D_mm)}×${Math.round(r.tp_mm)}mm`, color: '#e2e8f0' });

    const fam = String(r.shape_family || 'I').toUpperCase();
    if (fam === 'BOX' || r.is_cft) {
      _addMesh(root, new THREE.BoxGeometry(dc, colH, tfc), mCol, [0, tp + colH / 2, bfc / 2 - tfc / 2]);
      _addMesh(root, new THREE.BoxGeometry(dc, colH, tfc), mCol, [0, tp + colH / 2, -bfc / 2 + tfc / 2]);
      _addMesh(root, new THREE.BoxGeometry(twc, colH, Math.max(0.02, bfc - 2 * tfc)), mCol, [dc / 2 - twc / 2, tp + colH / 2, 0]);
      _addMesh(root, new THREE.BoxGeometry(twc, colH, Math.max(0.02, bfc - 2 * tfc)), mCol, [-dc / 2 + twc / 2, tp + colH / 2, 0]);
      if (r.is_cft) {
        _addMesh(root, new THREE.BoxGeometry(Math.max(0.04, dc - 2 * twc - 0.006), colH * 0.96, Math.max(0.04, bfc - 2 * tfc - 0.006)), mCore, [0, tp + colH * 0.48, 0], null);
      }
    } else {
      _addMesh(root, new THREE.BoxGeometry(tfc, colH, bfc), mCol, [dc / 2 - tfc / 2, tp + colH / 2, 0]);
      _addMesh(root, new THREE.BoxGeometry(tfc, colH, bfc), mCol, [-dc / 2 + tfc / 2, tp + colH / 2, 0]);
      _addMesh(root, new THREE.BoxGeometry(Math.max(0.02, dc - 2 * tfc), colH, twc), mCol, [0, tp + colH / 2, 0]);
    }

    if (r.has_stiffeners && hs > 0.05) {
      const b1 = Math.max(0.03, 0.5 * (B - dc));
      const topW = Math.min(0.05, 0.35 * b1);
      const stSh = new THREE.Shape();
      stSh.moveTo(0, 0); stSh.lineTo(b1, 0);
      stSh.lineTo(b1, 0.25 * hs); stSh.lineTo(topW, hs);
      stSh.lineTo(0, hs); stSh.closePath();
      const stG = new THREE.ExtrudeGeometry(stSh, { depth: ts, bevelEnabled: false });
      stG.translate(0, 0, -ts / 2);

      const zList = [-(bfc / 2 - ts / 2), (bfc / 2 - ts / 2)];
      if ((r.stiffener_count_critical || 2) >= 3) zList.push(0);
      for (const zp of zList) {
        _addMesh(root, stG, mStiff, [dc / 2, tp, zp], 0x7c2d12);
        const stMir = new THREE.Mesh(stG, mStiff);
        stMir.scale.x = -1;
        stMir.position.set(-dc / 2, tp, zp);
        root.add(stMir);
      }
      labels.push({ pos: [B * 0.44, tp + hs * 0.72, bfc * 0.55], text: `Stiffeners ${r.stiffener_count_total}×PL${Math.round(r.stiffener_thk_mm)} (hs=${Math.round(r.stiffener_height_mm)}mm)`, color: '#fb923c' });
    }

    const nr = Math.max(2, r.n_rows_along_B || 2);
    const nc = Math.max(2, r.n_cols_along_D || 2);
    const db = Math.max(0.018, (r.anchor_diam_draw_mm || 20) * S);
    const rodH = emb + gr + tp + 0.11;
    const rodG = new THREE.CylinderGeometry(db / 2, db / 2, rodH, 12);
    const nutG = new THREE.CylinderGeometry(db * 0.95, db * 0.95, db * 0.8, 6);
    const isHeaded = String(r.anchor_end_type || '').startsWith('HEADED');
    const headG = isHeaded ? new THREE.BoxGeometry(db * 4.2, 0.018, db * 4.2) : null;

    for (let i = 0; i < nr; i++) {
      const rx = (-B / 2 + edge) + i * (B - 2 * edge) / Math.max(1, nr - 1);
      for (let j = 0; j < nc; j++) {
        if (nr === 3 && i === 1 && j > 0 && j < nc - 1) continue;
        const rz = (-D / 2 + edge) + j * (D - 2 * edge) / Math.max(1, nc - 1);
        _addMesh(root, rodG, mRod, [rx, -gr - emb + rodH / 2, rz], null);
        _addMesh(root, nutG, mRod, [rx, tp + db * 0.45, rz], 0x7f1d1d);
        if (isHeaded && headG) {
          _addMesh(root, headG, mRod, [rx, -gr - emb, rz], 0x7f1d1d);
        } else {
          const hk = new THREE.CylinderGeometry(db / 2, db / 2, 0.12, 10);
          hk.rotateZ(Math.PI / 2);
          _addMesh(root, hk, mRod, [rx - Math.sign(rx || 1) * 0.055, -gr - emb, rz], null);
        }
      }
    }
    const tieW = B - 2 * edge + 0.07, tieD = D - 2 * edge + 0.07;
    for (let k = 0; k < 3; k++) {
      const yT = -gr - 0.07 - k * 0.095;
      _addMesh(root, new THREE.BoxGeometry(tieW, 0.010, 0.010), mTie, [0, yT, tieD / 2], null);
      _addMesh(root, new THREE.BoxGeometry(tieW, 0.010, 0.010), mTie, [0, yT, -tieD / 2], null);
      _addMesh(root, new THREE.BoxGeometry(0.010, 0.010, tieD), mTie, [tieW / 2, yT, 0], null);
      _addMesh(root, new THREE.BoxGeometry(0.010, 0.010, tieD), mTie, [-tieW / 2, yT, 0], null);
    }
    labels.push({ pos: [-B * 0.56, tp + 0.14, D * 0.48], text: `${r.n_anchors_total}Ø${Math.round(r.anchor_diam_draw_mm)} (${r.anchor_grade})`, color: '#f87171' });

    if (r.has_shear_key) {
      const skL = Math.min(emb * 0.92, Math.max(0.18, (r.shear_key_length_mm || 220) * S));
      const skW = Math.min(dc * 0.6, 0.24);
      _addMesh(root, new THREE.BoxGeometry(skW, skL, 0.018), mKey, [0, -skL / 2, 0]);
      _addMesh(root, new THREE.BoxGeometry(0.018, skL, skW), mKey, [0, -skL / 2, 0]);
      labels.push({ pos: [0, -skL - 0.05, 0], text: `Shear Key: ${r.shear_key_profile} (L=${Math.round(r.shear_key_length_mm)}mm)`, color: '#38bdf8' });
    }

    const Ym = Math.min(B, (r.Y_mm || 0) * S);
    if (Ym > 0.02 && (r.fup_mpa || 0) > 0.1) {
      _addMesh(root, new THREE.BoxGeometry(Ym, 0.016, D * 0.98), mBear, [B / 2 - Ym / 2, -gr - 0.012, 0], null);
    }

    return { group: root, labels };
  }

  function show(hostId, svgHtml, resObj) {
    if (window.ThreeViewers && typeof ThreeViewers.showCustom3D === 'function') {
      ThreeViewers.showCustom3D(hostId, svgHtml, (d) => _buildBasePlateScene(d), resObj);
    } else {
      const el = document.getElementById(hostId);
      if (el) el.innerHTML = svgHtml;
    }
  }

  return { show };
})();
