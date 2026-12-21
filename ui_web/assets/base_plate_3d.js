/* ui_web/assets/base_plate_3d.js — نمایشگر ۳بعدی تعاملی کف‌ستون (Three.js — هماهنگ با جزئیات کتاب دکتر اصغری) */
window.BasePlate3D = (() => {
  function _tag(obj, title, desc, color = '#38bdf8') {
    if (!obj) return obj;
    obj.userData = obj.userData || {};
    obj.userData.inspect = { title, desc, color };
    return obj;
  }

  function _addMesh(root, geom, mat, pos, edgeColor = 0x0f172a, inspect = null) {
    const m = new THREE.Mesh(geom, mat);
    if (pos) m.position.set(pos[0], pos[1], pos[2]);
    if (edgeColor !== null) {
      m.add(new THREE.LineSegments(
        new THREE.EdgesGeometry(geom, 24),
        new THREE.LineBasicMaterial({ color: edgeColor, transparent: true, opacity: 0.35 })
      ));
    }
    if (inspect) _tag(m, inspect.title, inspect.desc, inspect.color);
    root.add(m);
    return m;
  }

  function _getAnchorCoords(r) {
    if (Array.isArray(r.anchor_coords_mm) && r.anchor_coords_mm.length >= 4) {
      return r.anchor_coords_mm;
    }
    const B = r.B_mm || 500, D = r.D_mm || 500, ed = r.edge_dist_mm || 60;
    const nr = Math.max(2, r.n_rows_along_B || 2), nc = Math.max(2, r.n_cols_along_D || 2);
    const pts = [];
    for (let i = 0; i < nr; i++) {
      const x = (-B / 2 + ed) + i * (B - 2 * ed) / Math.max(1, nr - 1);
      for (let j = 0; j < nc; j++) {
        if (nr >= 3 && i > 0 && i < nr - 1 && j > 0 && j < nc - 1) continue;
        const y = (-D / 2 + ed) + j * (D - 2 * ed) / Math.max(1, nc - 1);
        pts.push([x, y]);
      }
    }
    return pts;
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
    const emb = Math.min(0.82, Math.max(0.34, ((r.anchor_embed_mm || 550) * S) * 0.72));
    const colH = Math.max(0.55, hs + 0.35);

    const mConc = new THREE.MeshStandardMaterial({ color: 0x94a3b8, roughness: 0.9, transparent: true, opacity: 0.22 });
    const mGrout = new THREE.MeshStandardMaterial({ color: 0xfde047, roughness: 0.8, transparent: true, opacity: 0.62 });
    const mPlate = new THREE.MeshStandardMaterial({ color: 0x64748b, metalness: 0.55, roughness: 0.38 });
    const mCol = new THREE.MeshStandardMaterial({ color: 0x38bdf8, metalness: 0.45, roughness: 0.35 });
    const mCore = new THREE.MeshStandardMaterial({ color: 0xcbd5e1, roughness: 0.9, transparent: true, opacity: 0.55 });
    const mStiff = new THREE.MeshStandardMaterial({ color: 0xf97316, metalness: 0.42, roughness: 0.42 });
    const mRim = new THREE.MeshStandardMaterial({ color: 0xfb923c, metalness: 0.42, roughness: 0.45 });
    const mRod = new THREE.MeshStandardMaterial({ color: 0xef4444, metalness: 0.65, roughness: 0.28 });
    const mTie = new THREE.MeshStandardMaterial({ color: 0x22c55e, metalness: 0.4, roughness: 0.5 });
    const mKey = new THREE.MeshStandardMaterial({ color: 0x0284c7, metalness: 0.55, roughness: 0.32 });
    const mBear = new THREE.MeshStandardMaterial({ color: 0x22c55e, transparent: true, opacity: 0.42 });

    // ۱) پی بتنی شفاف + ملات گروت ذوزنقه‌ای
    const pedH = emb + 0.16;
    _addMesh(
      root, new THREE.BoxGeometry(B * 1.44, pedH, D * 1.44), mConc, [0, -gr - pedH / 2, 0], 0x475569,
      { title: 'شالوده بتنی (Foundation)', desc: `φc·Fp = ${Number(r.phi_Fp_mpa || 0).toFixed(2)} MPa | fup = ${Number(r.fup_mpa || 0).toFixed(2)} MPa<br>طول اتکا محور X: Y = ${Math.round(r.Y_mm || 0)} mm${r.is_biaxial ? `<br>طول اتکا محور Y: Y_y = ${Math.round(r.axis_y_Y_mm || 0)} mm` : ''}`, color: '#94a3b8' }
    );
    _addMesh(
      root, new THREE.BoxGeometry(B + 0.04, gr, D + 0.04), mGrout, [0, -gr / 2, 0], 0xb45309,
      { title: 'ملات گروت بدون انقباض (Grout)', desc: `ضخامت: ${Math.round(r.grout_mm || 50)} mm (مجاز ۴۰–۸۰ mm)<br>حداقل مقاومت فشاری: f'cg ≥ ${Math.round(r.grout_fc_min_mpa || 50)} MPa`, color: '#fde047' }
    );

    // ۲) ورق کف‌ستون + سوراخ هواگیری Ø50mm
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
    _addMesh(
      root, plGeom, mPlate, [0, 0, 0], 0x0f172a,
      { title: `ورق کف‌ستون PL ${Math.round(r.B_mm)}×${Math.round(r.D_mm)}×${Math.round(r.tp_mm)}`, desc: `تکیه‌گاه: ${r.fixity_mode} | روش: ${r.bearing_method}<br>هواگیری: ${(r.air_vent_hole_mm || 0) >= 40 ? 'Ø50mm مرکزی' : 'ندارد'} | سوراخ: Ø${Math.round(r.hole_diam_mm || 26)}mm`, color: '#cbd5e1' }
    );
    labels.push({ pos: [0, tp + 0.02, D * 0.54], text: `PL ${Math.round(r.B_mm)}×${Math.round(r.D_mm)}×${Math.round(r.tp_mm)}mm`, color: '#e2e8f0' });

    // ۳) ستون فولادی یا CFT
    const fam = String(r.shape_family || 'I').toUpperCase();
    const colInfo = { title: `ستون ${r.section_name || ''}`, desc: `نوع: ${r.is_cft ? 'CFT پرشده با بتن' : fam}<br>جوش پای ستون: ${r.weld_col_to_plate_spec || 'CJP'}`, color: '#38bdf8' };
    if (fam === 'BOX' || fam === 'CFT' || fam === 'HSS' || r.is_cft) {
      _addMesh(root, new THREE.BoxGeometry(dc, colH, tfc), mCol, [0, tp + colH / 2, bfc / 2 - tfc / 2], 0x0f172a, colInfo);
      _addMesh(root, new THREE.BoxGeometry(dc, colH, tfc), mCol, [0, tp + colH / 2, -bfc / 2 + tfc / 2], 0x0f172a, colInfo);
      _addMesh(root, new THREE.BoxGeometry(twc, colH, Math.max(0.02, bfc - 2 * tfc)), mCol, [dc / 2 - twc / 2, tp + colH / 2, 0], 0x0f172a, colInfo);
      _addMesh(root, new THREE.BoxGeometry(twc, colH, Math.max(0.02, bfc - 2 * tfc)), mCol, [-dc / 2 + twc / 2, tp + colH / 2, 0], 0x0f172a, colInfo);
      if (r.is_cft) {
        _addMesh(root, new THREE.BoxGeometry(Math.max(0.04, dc - 2 * twc - 0.006), colH * 0.96, Math.max(0.04, bfc - 2 * tfc - 0.006)), mCore, [0, tp + colH * 0.48, 0], null, colInfo);
      }
    } else {
      _addMesh(root, new THREE.BoxGeometry(tfc, colH, bfc), mCol, [dc / 2 - tfc / 2, tp + colH / 2, 0], 0x0f172a, colInfo);
      _addMesh(root, new THREE.BoxGeometry(tfc, colH, bfc), mCol, [-dc / 2 + tfc / 2, tp + colH / 2, 0], 0x0f172a, colInfo);
      _addMesh(root, new THREE.BoxGeometry(Math.max(0.02, dc - 2 * tfc), colH, twc), mCol, [0, tp + colH / 2, 0], 0x0f172a, colInfo);
    }

    // ۴) سخت‌کننده‌ها (لچکی‌ها) — ۲طرفه یا ۴طرفه + سخت‌کننده پیرامونی مطابق مثال ۱۷-۱۲ (شکل اصغری)
    if (r.has_stiffeners && hs > 0.05) {
      const b1 = Math.max(0.03, 0.5 * (B - dc));
      const d1 = Math.max(0.03, 0.5 * (D - bfc));
      const isPerim = String(r.stiffener_layout || '').includes('PERIMETER') || r.is_biaxial;
      const stInfo = {
        title: `سخت‌کننده‌ها (${r.stiffener_count_total}×PL${Math.round(r.stiffener_thk_mm)})`,
        desc: `چیدمان: ${isPerim ? '۴طرفه + قاب پیرامونی (مثال ۱۷-۱۲)' : 'در امتداد بال‌ها و جان'}<br>ارتفاع hs = ${Math.round(r.stiffener_height_mm)} mm | ضخامت ts = ${Math.round(r.stiffener_thk_mm)} mm<br>جوش به ستون awc = ${Math.round(r.weld_stiff_to_col_mm || 8)} mm | به ورق awp = ${Math.round(r.weld_stiff_to_plate_mm || 8)} mm`,
        color: '#fb923c'
      };

      // لچکی‌های امتداد X (سمت چپ و راست ستون)
      const topWx = Math.min(0.06, 0.35 * b1);
      const stShX = new THREE.Shape();
      stShX.moveTo(0, 0); stShX.lineTo(b1, 0);
      stShX.lineTo(b1, isPerim ? 0.50 * hs : 0.25 * hs); stShX.lineTo(topWx, hs);
      stShX.lineTo(0, hs); stShX.closePath();
      const stGX = new THREE.ExtrudeGeometry(stShX, { depth: ts, bevelEnabled: false });
      stGX.translate(0, 0, -ts / 2);

      const nsC = Math.max(2, r.stiffener_count_critical || 2);
      for (let k = 0; k < nsC; k++) {
        const zp = -(bfc / 2 - ts / 2) + k * (bfc - ts) / Math.max(1, nsC - 1);
        _addMesh(root, stGX, mStiff, [dc / 2, tp, zp], 0x7c2d12, stInfo);
        const stMir = new THREE.Mesh(stGX, mStiff);
        stMir.scale.x = -1;
        stMir.position.set(-dc / 2, tp, zp);
        _tag(stMir, stInfo.title, stInfo.desc, stInfo.color);
        root.add(stMir);
      }

      // لچکی‌های امتداد Y (جلو و عقب ستون) + قاب پیرامونی کوتاه (دقیقاً مطابق شکل مثال ۱۷-۱۲ اصغری!)
      if (isPerim && d1 > 0.04) {
        const topWz = Math.min(0.06, 0.35 * d1);
        const stShZ = new THREE.Shape();
        stShZ.moveTo(0, 0); stShZ.lineTo(d1, 0);
        stShZ.lineTo(d1, 0.50 * hs); stShZ.lineTo(topWz, hs);
        stShZ.lineTo(0, hs); stShZ.closePath();
        const stGZ = new THREE.ExtrudeGeometry(stShZ, { depth: ts, bevelEnabled: false });
        stGZ.translate(0, 0, -ts / 2);
        stGZ.rotateY(-Math.PI / 2);

        const nsY = Math.max(2, Math.min(3, nsC));
        for (let k = 0; k < nsY; k++) {
          const xp = -(dc / 2 - ts / 2) + k * (dc - ts) / Math.max(1, nsY - 1);
          _addMesh(root, stGZ, mStiff, [xp, tp, bfc / 2], 0x7c2d12, stInfo);
          const stMirZ = new THREE.Mesh(stGZ, mStiff);
          stMirZ.scale.z = -1;
          stMirZ.position.set(xp, tp, -bfc / 2);
          _tag(stMirZ, stInfo.title, stInfo.desc, stInfo.color);
          root.add(stMirZ);
        }

        const rimH = Math.min(0.18, hs * 0.50);
        const rimT = Math.max(0.010, ts * 0.65);
        _addMesh(root, new THREE.BoxGeometry(B, rimH, rimT), mRim, [0, tp + rimH / 2, D / 2 - rimT / 2], 0x7c2d12, stInfo);
        _addMesh(root, new THREE.BoxGeometry(B, rimH, rimT), mRim, [0, tp + rimH / 2, -D / 2 + rimT / 2], 0x7c2d12, stInfo);
        _addMesh(root, new THREE.BoxGeometry(rimT, rimH, D - 2 * rimT), mRim, [B / 2 - rimT / 2, tp + rimH / 2, 0], 0x7c2d12, stInfo);
        _addMesh(root, new THREE.BoxGeometry(rimT, rimH, D - 2 * rimT), mRim, [-B / 2 + rimT / 2, tp + rimH / 2, 0], 0x7c2d12, stInfo);
      }
      labels.push({ pos: [B * 0.44, tp + hs * 0.68, bfc * 0.52], text: `${r.stiffener_count_total}×PL${Math.round(r.stiffener_thk_mm)} (hs=${Math.round(r.stiffener_height_mm)})`, color: '#fb923c' });
    }

    // ۵) میل‌مهارها با مختصات دقیق (۲طرفه یا ۴طرفه پیرامونی مثل شکل‌های اصغری) + مهره تنظیم زیر ورق + قلاب/ورق انتهایی + خاموت دورپیچ مبحث ۹
    const coords = _getAnchorCoords(r);
    const db = Math.max(0.018, (r.anchor_diam_draw_mm || 20) * S);
    const rodH = emb + gr + tp + 0.12;
    const rodG = new THREE.CylinderGeometry(db / 2, db / 2, rodH, 12);
    const nutG = new THREE.CylinderGeometry(db * 0.95, db * 0.95, db * 0.8, 6);
    const isHeaded = String(r.anchor_end_type || '').startsWith('HEADED');
    const headG = isHeaded ? new THREE.BoxGeometry(db * 3.8, 0.022, db * 3.8) : null;
    const ancInfo = {
      title: `میل‌مهارها (${coords.length}Ø${Math.round(r.anchor_diam_draw_mm)} — ${r.anchor_grade})`,
      desc: `الگو: ${r.anchor_layout_pattern === 'PERIMETER_4' ? '۴طرفه پیرامونی (دوطرفه گیردار)' : '۲طرفه'}<br>کشش کل Tu = ${Number(r.Tu_kN || 0).toFixed(1)} kN | دفن: ${Math.round(r.anchor_embed_mm || 500)} mm<br>انتها: ${r.anchor_end_plate_mm || ''}<br>D/C کشش = ${Number(r.anchor_dcr_t || 0).toFixed(2)} | D/C برش = ${Number(r.anchor_dcr_v || 0).toFixed(2)}`,
      color: '#f87171'
    };

    for (const [xm, ym] of coords) {
      const rx = xm * S, rz = ym * S;
      _addMesh(root, rodG, mRod, [rx, -gr - emb + rodH / 2, rz], null, ancInfo);
      _addMesh(root, nutG, mRod, [rx, tp + db * 0.45, rz], 0x7f1d1d, ancInfo);       // مهره بالایی
      _addMesh(root, nutG, mRod, [rx, -db * 0.45, rz], 0x7f1d1d, ancInfo);            // مهره تنظیم زیر ورق کف‌ستون
      if (isHeaded && headG) {
        _addMesh(root, headG, mRod, [rx, -gr - emb + 0.03, rz], 0x7f1d1d, ancInfo);   // ورق انتهایی PL (شکل اصغری)
        _addMesh(root, nutG, mRod, [rx, -gr - emb + 0.005, rz], 0x7f1d1d, ancInfo);   // مهره زیر ورق انتهایی
      } else {
        // قلاب ۱۸۰ درجه U-Hook (مطابق شکل‌های اصغری)
        const hk = new THREE.CylinderGeometry(db / 2, db / 2, 0.11, 10);
        hk.rotateZ(Math.PI / 2);
        const sgnX = rx >= 0 ? -1 : 1;
        _addMesh(root, hk, mRod, [rx + sgnX * 0.05, -gr - emb, rz], null, ancInfo);
        const up = new THREE.CylinderGeometry(db / 2, db / 2, 0.12, 10);
        _addMesh(root, up, mRod, [rx + sgnX * 0.10, -gr - emb + 0.06, rz], null, ancInfo);
      }
    }

    const tieW = B - 2 * edge + 0.07, tieD = D - 2 * edge + 0.07;
    const tieInfo = { title: 'خاموت دورپیچ مهاربندی (مبحث ۹)', desc: r.confinement_ties_spec || '3Ø12@100mm (L≥300mm)', color: '#22c55e' };
    for (let k = 0; k < 3; k++) {
      const yT = -gr - 0.07 - k * 0.095;
      _addMesh(root, new THREE.BoxGeometry(tieW, 0.011, 0.011), mTie, [0, yT, tieD / 2], null, tieInfo);
      _addMesh(root, new THREE.BoxGeometry(tieW, 0.011, 0.011), mTie, [0, yT, -tieD / 2], null, tieInfo);
      _addMesh(root, new THREE.BoxGeometry(0.011, 0.011, tieD), mTie, [tieW / 2, yT, 0], null, tieInfo);
      _addMesh(root, new THREE.BoxGeometry(0.011, 0.011, tieD), mTie, [-tieW / 2, yT, 0], null, tieInfo);
    }
    labels.push({ pos: [-B * 0.50, tp + 0.14, D * 0.44], text: `${coords.length}Ø${Math.round(r.anchor_diam_draw_mm)} (${r.anchor_grade})`, color: '#f87171' });

    // ۶) کلید برشی زیر ورق کف‌ستون
    if (r.has_shear_key) {
      const skL = Math.min(emb * 0.94, Math.max(0.20, (r.shear_key_length_mm || 220) * S));
      const skW = Math.min(dc * 0.72, 0.42);
      const skInfo = {
        title: `کلید برشی (${r.shear_key_profile})`,
        desc: `طول: L = ${Math.round(r.shear_key_length_mm || 220)} mm (درگیر در بتن: ${Math.round((r.shear_key_length_mm || 220) - (r.grout_mm || 50))} mm)<br>D/C اتکا = ${Number(r.shear_key_dcr_bearing || 0).toFixed(2)} | برش = ${Number(r.shear_key_dcr_shear || 0).toFixed(2)} | خمش = ${Number(r.shear_key_dcr_flexure || 0).toFixed(2)}`,
        color: '#38bdf8'
      };
      _addMesh(root, new THREE.BoxGeometry(skW, skL, 0.026), mKey, [0, -skL / 2, 0], 0x0f172a, skInfo);
      _addMesh(root, new THREE.BoxGeometry(0.026, skL, skW), mKey, [0, -skL / 2, 0], 0x0f172a, skInfo);
      labels.push({ pos: [0, -skL * 0.85, skW * 0.55], text: `Shear Key: ${r.shear_key_profile} (L=${Math.round(r.shear_key_length_mm)})`, color: '#38bdf8' });
    }

    // ۷) بلوک تنش اتکایی بتن (Y)
    const Ym = Math.min(B, (r.Y_mm || 0) * S);
    if (Ym > 0.02 && (r.fup_mpa || 0) > 0.1) {
      _addMesh(root, new THREE.BoxGeometry(Ym, 0.018, D * 0.98), mBear, [B / 2 - Ym / 2, -gr - 0.012, 0], null);
    }

    const box = new THREE.Box3().setFromObject(root);
    const center = new THREE.Vector3(), size = new THREE.Vector3();
    box.getCenter(center); box.getSize(size);
    root.position.sub(center);
    for (const lb of labels) {
      lb.pos = [lb.pos[0] - center.x, lb.pos[1] - center.y, lb.pos[2] - center.z];
    }
    const maxDim = Math.max(size.x, size.y, size.z, 1.0);
    return { root, labels, radius: maxDim * 1.55 };
  }

  function show(hostId, svgHtml, resObj) {
    if (typeof ThreeViewers !== 'undefined' && typeof ThreeViewers.showCustom3D === 'function') {
      ThreeViewers.showCustom3D(hostId, svgHtml, (d) => _buildBasePlateScene(d), resObj);
    } else {
      const el = document.getElementById(hostId);
      if (el) el.innerHTML = svgHtml;
    }
  }

  return { show };
})();
