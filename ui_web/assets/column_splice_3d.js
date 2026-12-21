/* ui_web/assets/column_splice_3d.js — نمایشگر ۳بعدی تعاملی وصله ستون‌ها (CJP / پوششی جوشی / پوششی پیچی + کله‌قندی ۱:۶ + CFT) */
window.ColumnSplice3D = (() => {
  function _tag(mesh, title, desc, color) {
    mesh.userData = { pickable: true, title, desc, color };
    return mesh;
  }

  function _addMesh(root, geo, mat, pos, edgeColor, info) {
    const m = new THREE.Mesh(geo, mat);
    m.position.set(pos[0], pos[1], pos[2]);
    if (info) _tag(m, info.title, info.desc, info.color);
    root.add(m);
    if (edgeColor !== null && edgeColor !== undefined) {
      const e = new THREE.LineSegments(
        new THREE.EdgesGeometry(geo),
        new THREE.LineBasicMaterial({ color: edgeColor, transparent: true, opacity: 0.45 })
      );
      m.add(e);
    }
    return m;
  }

  function _addColumnSegment(root, fam, isCft, d, bf, tf, tw, h, yCenter, matSteel, matConc, info) {
    if (fam === 'BOX') {
      _addMesh(root, new THREE.BoxGeometry(d, h, tf), matSteel, [0, yCenter, bf / 2 - tf / 2], 0x0f172a, info);
      _addMesh(root, new THREE.BoxGeometry(d, h, tf), matSteel, [0, yCenter, -bf / 2 + tf / 2], 0x0f172a, info);
      const iw = Math.max(0.02, bf - 2 * tf);
      _addMesh(root, new THREE.BoxGeometry(tw, h, iw), matSteel, [d / 2 - tw / 2, yCenter, 0], 0x0f172a, info);
      _addMesh(root, new THREE.BoxGeometry(tw, h, iw), matSteel, [-d / 2 + tw / 2, yCenter, 0], 0x0f172a, info);
      if (isCft) {
        _addMesh(root, new THREE.BoxGeometry(Math.max(0.03, d - 2 * tw - 0.005), h * 0.99, Math.max(0.03, bf - 2 * tf - 0.005)), matConc, [0, yCenter, 0], null, info);
      }
    } else {
      _addMesh(root, new THREE.BoxGeometry(tf, h, bf), matSteel, [d / 2 - tf / 2, yCenter, 0], 0x0f172a, info);
      _addMesh(root, new THREE.BoxGeometry(tf, h, bf), matSteel, [-d / 2 + tf / 2, yCenter, 0], 0x0f172a, info);
      _addMesh(root, new THREE.BoxGeometry(Math.max(0.02, d - 2 * tf), h, tw), matSteel, [0, yCenter, 0], 0x0f172a, info);
    }
  }

  function _addTaperedBoxFace(root, p0, p1, p2, p3, thk, mat, info) {
    // ایجاد ورق شیب‌دار کله‌قندی بین ۴ نقطه (با ExtrudeGeometry یا ضخامت محلی)
    const v0 = new THREE.Vector3(...p0), v1 = new THREE.Vector3(...p1);
    const v2 = new THREE.Vector3(...p2), v3 = new THREE.Vector3(...p3);
    const mid = new THREE.Vector3().add(v0).add(v1).add(v2).add(v3).multiplyScalar(0.25);
    const u = new THREE.Vector3().subVectors(v1, v0).normalize();
    const wDir = new THREE.Vector3().subVectors(v3, v0);
    const n = new THREE.Vector3().crossVectors(u, wDir).normalize();
    const v = new THREE.Vector3().crossVectors(n, u).normalize();

    const pts2 = [v0, v1, v2, v3].map(p => {
      const d = new THREE.Vector3().subVectors(p, mid);
      return new THREE.Vector2(d.dot(u), d.dot(v));
    });
    const sh = new THREE.Shape(pts2);
    const geo = new THREE.ExtrudeGeometry(sh, { depth: thk, bevelEnabled: false });
    geo.translate(0, 0, -thk / 2);
    const basis = new THREE.Matrix4().makeBasis(u, v, n);
    geo.applyMatrix4(basis);
    const m = new THREE.Mesh(geo, mat);
    m.position.copy(mid);
    if (info) _tag(m, info.title, info.desc, info.color);
    root.add(m);
    const e = new THREE.LineSegments(new THREE.EdgesGeometry(geo), new THREE.LineBasicMaterial({ color: 0x78350f, transparent: true, opacity: 0.55 }));
    m.add(e);
  }

  function render(container, r) {
    if (!container || !window.THREE || !window.ThreeViewers || !r) return;
    const S = 0.001; // mm -> m
    const fam = (r.shape_family || 'BOX').toUpperCase();
    const meth = (r.splice_method || 'DIRECT_CJP').toUpperCase();
    const isCft = !!r.is_cft;
    const isCftBot = String(r.bot_section || '').toUpperCase().includes('CFT');
    const isCftTop = String(r.top_section || '').toUpperCase().includes('CFT');

    const db = Math.max(0.18, (r.d_bot_mm || 500) * S);
    const bfb = Math.max(0.16, (r.bf_bot_mm || 500) * S);
    const tfb = Math.max(0.012, (r.tf_bot_mm || 25) * S);
    const twb = Math.max(0.010, (r.tw_bot_mm || 20) * S);

    const dt = Math.max(0.15, (r.d_top_mm || 450) * S);
    const bft = Math.max(0.14, (r.bf_top_mm || 450) * S);
    const tft = Math.max(0.010, (r.tf_top_mm || 20) * S);
    const twt = Math.max(0.008, (r.tw_top_mm || 15) * S);

    const hasTap = !!r.has_taper_1_6 && (r.taper_length_mm || 0) > 50;
    const tapL = hasTap ? Math.min(1.1, Math.max(0.22, (r.taper_length_mm || 300) * S)) : 0;
    const segH = Math.max(0.75, Math.min(1.25, Math.max(db, dt) * 1.35));

    const root = new THREE.Group();
    const labels = [];

    const mBot = new THREE.MeshStandardMaterial({ color: 0x1d4ed8, metalness: 0.45, roughness: 0.36 });
    const mTop = new THREE.MeshStandardMaterial({ color: 0x0284c7, metalness: 0.48, roughness: 0.34 });
    const mConc = new THREE.MeshStandardMaterial({ color: 0x94a3b8, roughness: 0.88, metalness: 0.05 });
    const mTaper = new THREE.MeshStandardMaterial({ color: 0xf59e0b, metalness: 0.40, roughness: 0.40 });
    const mCover = new THREE.MeshStandardMaterial({ color: 0xf97316, metalness: 0.45, roughness: 0.38 });
    const mFiller = new THREE.MeshStandardMaterial({ color: 0xfacc15, metalness: 0.42, roughness: 0.42 });
    const mWeld = new THREE.MeshStandardMaterial({ color: r.is_demand_critical_weld ? 0xef4444 : 0x22c55e, emissive: r.is_demand_critical_weld ? 0x7f1d1d : 0x14532d, emissiveIntensity: 0.38, roughness: 0.35 });
    const mBack = new THREE.MeshStandardMaterial({ color: 0x64748b, metalness: 0.55, roughness: 0.45 });
    const mBolt = new THREE.MeshStandardMaterial({ color: 0xdc2626, metalness: 0.65, roughness: 0.28 });

    // ۱) ستون تحتانی (زیر درز یا زیر کله‌قندی)
    const botInfo = {
      title: `ستون تحتانی (${r.bot_section})`,
      desc: `ابعاد: ${Math.round(r.d_bot_mm)}×${Math.round(r.bf_bot_mm)} mm | tf=${r.tf_bot_mm}mm, tw=${r.tw_bot_mm}mm<br>طبقه: ${r.story_bot || '-'}`,
      color: '#60a5fa'
    };
    _addColumnSegment(root, fam, isCftBot, db, bfb, tfb, twb, segH, -tapL - segH / 2, mBot, mConc, botInfo);

    // ۲) ستون فوقانی (بالای درز y=0)
    const topInfo = {
      title: `ستون فوقانی (${r.top_section})`,
      desc: `ابعاد: ${Math.round(r.d_top_mm)}×${Math.round(r.bf_top_mm)} mm | tf=${r.tf_top_mm}mm, tw=${r.tw_top_mm}mm<br>تراز درز از روی بال تیر: ${Math.round(r.splice_elev_above_floor_mm || 1250)} mm`,
      color: '#38bdf8'
    };
    _addColumnSegment(root, fam, isCftTop, dt, bft, tft, twt, segH, segH / 2, mTop, mConc, topInfo);

    // ۳) قطعه کله‌قندی ۱:۶ کارخانه‌ای (در صورت تغییر ابعاد بزرگ)
    if (hasTap) {
      const tapInfo = {
        title: `قطعه کله‌قندی کارخانه‌ای ۱:۶ (L=${Math.round(r.taper_length_mm)}mm)`,
        desc: `تبدیل تدریجی مقطع ${r.bot_section} به ${r.top_section} با شیب حداکثر ۱ به ۶ (شکل ۱۰-۲-۹-۲۰ مبحث دهم)`,
        color: '#fbbf24'
      };
      const tTap = Math.max(tft, twt, 0.014);
      if (fam === 'BOX') {
        _addTaperedBoxFace(root, [-db / 2, -tapL, -bfb / 2], [-db / 2, -tapL, bfb / 2], [-dt / 2, 0, bft / 2], [-dt / 2, 0, -bft / 2], tTap, mTaper, tapInfo);
        _addTaperedBoxFace(root, [db / 2, -tapL, bfb / 2], [db / 2, -tapL, -bfb / 2], [dt / 2, 0, -bft / 2], [dt / 2, 0, bft / 2], tTap, mTaper, tapInfo);
        _addTaperedBoxFace(root, [-db / 2, -tapL, bfb / 2], [db / 2, -tapL, bfb / 2], [dt / 2, 0, bft / 2], [-dt / 2, 0, bft / 2], tTap, mTaper, tapInfo);
        _addTaperedBoxFace(root, [db / 2, -tapL, -bfb / 2], [-db / 2, -tapL, -bfb / 2], [-dt / 2, 0, -bft / 2], [dt / 2, 0, -bft / 2], tTap, mTaper, tapInfo);
      } else {
        _addTaperedBoxFace(root, [db / 2, -tapL, bfb / 2], [db / 2, -tapL, -bfb / 2], [dt / 2, 0, -bft / 2], [dt / 2, 0, bft / 2], tTap, mTaper, tapInfo);
        _addTaperedBoxFace(root, [-db / 2, -tapL, -bfb / 2], [-db / 2, -tapL, bfb / 2], [-dt / 2, 0, bft / 2], [-dt / 2, 0, -bft / 2], tTap, mTaper, tapInfo);
        _addMesh(root, new THREE.BoxGeometry(Math.min(db, dt) - 2 * tft, tapL, twt), mTaper, [0, -tapL / 2, 0], 0x78350f, tapInfo);
      }
      labels.push({ pos: [db * 0.65, -tapL * 0.5, 0], text: `1:6 Taper (L=${Math.round(r.taper_length_mm)})`, color: '#fbbf24' });
    }

    // ۴) درپوش انتقال CFT → باکس خالی
    if (r.is_cft_to_steel) {
      const capInfo = { title: 'ورق دیافراگم انتقال CFT به باکس خالی', desc: 'PL 20mm با سوراخ مرکزی بتن‌ریزی و هواگیری (بند ۱۰-۳-۲-۱۵ و ۱۰-۳-۵-۷-۴)', color: '#f97316' };
      _addMesh(root, new THREE.BoxGeometry(db * 0.94, 0.022, bfb * 0.94), mCover, [0, -tapL - 0.015, 0], 0x7c2d12, capInfo);
    }

    // ۵) اجزای اصلی وصله به تفکیک روش
    if (meth === 'DIRECT_CJP') {
      const wInfo = {
        title: `جوش شیاری با نفوذ کامل CJP (${r.flange_weld_electrode}18)`,
        desc: `پخ 45° + ${r.is_demand_critical_weld ? 'جوش بحرانی لرزه‌ای (جدول ۱۰-۳-۲-۳)' : 'جوش لرزه‌ای/متعارف'}<br>${r.ndt_requirement || '۱۰۰٪ UT/RT'}<br>${r.backing_bar_spec || ''}`,
        color: r.is_demand_critical_weld ? '#f87171' : '#4ade80'
      };
      // حلقه جوش CJP در تراز y=0
      if (fam === 'BOX') {
        _addMesh(root, new THREE.BoxGeometry(dt + 0.016, 0.024, bft + 0.016), mWeld, [0, 0, 0], null, wInfo);
        // ورق پشت‌بند داخلی
        _addMesh(root, new THREE.BoxGeometry(Math.max(0.05, dt - 2 * twt - 0.004), 0.055, Math.max(0.05, bft - 2 * tft - 0.004)), mBack, [0, 0, 0], 0x1e293b, {
          title: 'ورق پشت‌بند داخلی (Backing Bar)', desc: r.backing_bar_spec || 'PL 10×50mm دورتادور', color: '#94a3b8'
        });
      } else {
        _addMesh(root, new THREE.BoxGeometry(tft + 0.016, 0.024, bft + 0.014), mWeld, [dt / 2 - tft / 2, 0, 0], null, wInfo);
        _addMesh(root, new THREE.BoxGeometry(tft + 0.016, 0.024, bft + 0.014), mWeld, [-dt / 2 + tft / 2, 0, 0], null, wInfo);
        _addMesh(root, new THREE.BoxGeometry(dt - 2 * tft, 0.020, twt + 0.014), mWeld, [0, 0, 0], null, wInfo);
      }
      labels.push({ pos: [dt * 0.68, 0.05, bft * 0.35], text: `CJP 45° (${r.flange_weld_electrode}18)${r.is_demand_critical_weld ? ' [DC]' : ''}`, color: '#f87171' });
    } else {
      const bfPl = Math.max(0.08, (r.flange_plate_b_mm || 250) * S);
      const tfPl = Math.max(0.012, (r.flange_plate_t_mm || 25) * S);
      const lfH = Math.max(0.14, (r.flange_plate_L_half_mm || 300) * S);
      const filT = (r.flange_filler_t_mm || 0) * S;
      const filB = Math.max(bfPl, (r.flange_filler_b_mm || 0) * S);
      const filL = Math.max(lfH, (r.flange_filler_L_mm || 0) * S);

      const bwPl = Math.max(0.08, (r.web_plate_b_mm || 200) * S);
      const twPl = Math.max(0.010, (r.web_plate_t_mm || 12) * S);
      const lwH = Math.max(0.12, (r.web_plate_L_half_mm || 200) * S);

      const xFace = hasTap ? (dt / 2) : (Math.max(db, dt) / 2);
      const flInfo = {
        title: `ورق‌های پوششی بال (${r.flange_plate_spec})`,
        desc: `Puf = ${Number(r.Puf_kN || 0).toFixed(1)} kN | طول کل=${Math.round(r.flange_plate_L_total_mm || 0)}mm<br>${meth === 'INDIRECT_WELDED' ? `جوش گوشه aw=${r.flange_weld_aw_mm}mm (${r.flange_weld_electrode})` : `پیچ ${r.flange_bolt_rows}×${r.flange_bolt_cols} ${r.bolt_name}-${r.bolt_grade}`}`,
        color: '#fb923c'
      };
      const webInfo = {
        title: `ورق‌های پوششی جان (${r.web_plate_spec})`,
        desc: `Nuw=${Number(r.Nuw_kN || 0).toFixed(1)} kN | Vuw=${Number(r.Vuw_kN || 0).toFixed(1)} kN | Muw=${Number(r.Muw_kNm || 0).toFixed(1)} kN·m<br>${meth === 'INDIRECT_WELDED' ? `جوش جان aw=${r.web_weld_aw_mm}mm (${r.web_weld_electrode})` : `پیچ ${r.web_bolt_rows}×${r.web_bolt_cols} ${r.bolt_name}-${r.bolt_grade}`}`,
        color: '#fdba74'
      };

      for (const sgn of [-1, 1]) {
        if (filT > 0.002 && !hasTap) {
          _addMesh(root, new THREE.BoxGeometry(filT, filL, filB), mFiller, [sgn * (dt / 2 + filT / 2), filL / 2, 0], 0x78350f, {
            title: `ورق پرکننده بال (${r.flange_filler_spec})`, desc: `ضخامت t_filler=${r.flange_filler_t_mm}mm (بند ۱۰-۲-۹-۵)`, color: '#facc15'
          });
        }
        const xp = sgn * (xFace + tfPl / 2);
        _addMesh(root, new THREE.BoxGeometry(tfPl, 2 * lfH, bfPl), mCover, [xp, 0, 0], 0x7c2d12, flInfo);

        if (meth === 'INDIRECT_WELDED') {
          const awF = Math.max(0.010, (r.flange_weld_aw_mm || 10) * S);
          _addMesh(root, new THREE.BoxGeometry(awF, 2 * lfH, awF), mWeld, [sgn * (xFace + awF / 2), 0, bfPl / 2 + awF / 3], null, flInfo);
          _addMesh(root, new THREE.BoxGeometry(awF, 2 * lfH, awF), mWeld, [sgn * (xFace + awF / 2), 0, -bfPl / 2 - awF / 3], null, flInfo);
        } else {
          const bRad = Math.max(0.010, (r.bolt_d_mm || 24) * 0.5 * S);
          const boltG = new THREE.CylinderGeometry(bRad * 1.45, bRad * 1.45, tfPl + 0.036, 6);
          boltG.rotateZ(Math.PI / 2);
          const nr = Math.max(2, r.flange_bolt_rows || 3);
          const nc = Math.max(2, r.flange_bolt_cols || 2);
          const pf = (r.flange_bolt_pitch_mm || 75) * S;
          const ef = (r.flange_bolt_edge_mm || 40) * S;
          const gf = Math.min(bfPl - 2 * ef, (r.flange_bolt_gage_mm || 120) * S);
          for (const ys of [-1, 1]) {
            for (let ir = 0; ir < nr; ir++) {
              const yy = ys * (ef + ir * pf);
              if (Math.abs(yy) > lfH - 0.01) continue;
              for (let ic = 0; ic < nc; ic++) {
                const zz = nc > 1 ? (-0.5 * (nc - 1) * (gf / (nc - 1)) + ic * (gf / (nc - 1))) : 0;
                _addMesh(root, boltG, mBolt, [sgn * (xFace + tfPl * 0.55), yy, zz], 0x450a0a, flInfo);
              }
            }
          }
        }
      }

      // ورق‌های پوششی جان
      const zWebOff = fam === 'BOX' ? (bft / 2 + twPl / 2) : (twt / 2 + twPl / 2);
      for (const sgn of [-1, 1]) {
        _addMesh(root, new THREE.BoxGeometry(bwPl, 2 * lwH, twPl), mCover, [0, 0, sgn * zWebOff], 0x7c2d12, webInfo);
        if (meth === 'INDIRECT_BOLTED') {
          const bRad = Math.max(0.010, (r.bolt_d_mm || 24) * 0.5 * S);
          const boltW = new THREE.CylinderGeometry(bRad * 1.45, bRad * 1.45, twPl + 0.030, 6);
          boltW.rotateX(Math.PI / 2);
          const nr = Math.max(2, r.web_bolt_rows || 3);
          const nc = Math.max(2, r.web_bolt_cols || 2);
          const pw = (r.web_bolt_pitch_mm || 75) * S;
          const ew = (r.web_bolt_edge_mm || 40) * S;
          const gw = Math.max(0.04, (bwPl - 2 * ew) / Math.max(1, nc - 1));
          for (const ys of [-1, 1]) {
            for (let ir = 0; ir < nr; ir++) {
              const yy = ys * (ew + ir * pw);
              if (Math.abs(yy) > lwH - 0.01) continue;
              for (let ic = 0; ic < nc; ic++) {
                const xx = nc > 1 ? (-0.5 * (nc - 1) * gw + ic * gw) : 0;
                _addMesh(root, boltW, mBolt, [xx, yy, sgn * (zWebOff + 0.004)], 0x450a0a, webInfo);
              }
            }
          }
        }
      }
      labels.push({ pos: [xFace + tfPl + 0.14, lfH * 0.65, 0], text: r.flange_plate_spec || '', color: '#fb923c' });
      labels.push({ pos: [0, -lwH * 0.72, zWebOff + 0.12], text: meth === 'INDIRECT_BOLTED' ? `${r.total_bolts_per_splice}×${r.bolt_name}-${r.bolt_grade}` : (r.web_plate_spec || ''), color: '#f87171' });
    }

    window.ThreeViewers.mountCustomScene(container, {
      root,
      labels,
      target: [0, -tapL * 0.25, 0],
      radius: Math.max(1.3, (segH + tapL) * 1.25),
      title: `وصله ستون ${r.bot_section} → ${r.top_section} (${meth})`,
    });
  }

  return { render };
})();
