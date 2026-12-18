# -*- coding: utf-8 -*-
"""
apply_flybrace_3d_full.py
ارتقای نمای سه‌بعدی مهار جانبی تیرها در ui_web/assets/three_viewers.js:
  ۱. اصلاح ۱۰۰٪ طول جوش گوشه و ابعاد ورق‌های گاست بالا/پایین (جوش هیچ‌وقت از ورق بیرون نمی‌زند)
  ۲. افزودن «نمای کامل دهانه و قاب ۳بعدی»: دو ستون انتهایی + کل تیر اصلی + تمام تیرهای فرعی/تیرچه‌های متصل
     + تمام مهاربندهای Fly-Brace (یک‌طرفه یا دوطرفه) در مختصات واقعی + دال بتنی نیمه‌شفاف و برشگیرها
  ۳. افزودن دکمه سوئیچ لحظه‌ای روی نوار بالای ویو: «نمای کامل قاب» ⇄ «دیتیل نزدیک»
"""

from __future__ import annotations

import re
from pathlib import Path


NEW_FLYBRACE_BLOCK = """  // سازنده یک گره کامل Fly-Brace در موقعیت طولی xPos روی تیر (با گاست خودتنظیم و جوش ۱۰۰٪ داخل ورق)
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
    const mAng = String(item.selected_profile || 'L50x5').match(/L(\\d+(?:\\.\\d+)?)\\s*[x×]\\s*(\\d+(?:\\.\\d+)?)/i);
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
  }"""


def main() -> None:
    p = Path("ui_web/assets/three_viewers.js")
    if not p.exists():
        print("فایل ui_web/assets/three_viewers.js یافت نشد.")
        return

    orig = p.read_text(encoding="utf-8")
    text = orig
    notes = []

    if "this.maxRadius = 18.0;" in text:
        text = text.replace("this.maxRadius = 18.0;", "this.maxRadius = 32.0;", 1)
        notes.append("increased maxRadius to 32.0m")

    pat_fb = re.compile(
        r"(?:  // سازنده یک گره کامل Fly-Brace[\s\S]*?)?  function _buildFlyBrace3D\([\s\S]*?(?=\n  // =========================================================================\n  // ۴\. پنل غیرفعال)",
        re.MULTILINE,
    )
    if pat_fb.search(text):
        text = pat_fb.sub(lambda _: NEW_FLYBRACE_BLOCK + "\n", text, count=1)
        notes.append("replaced _buildFlyBrace3D with zero-protrusion welds + full frame 3D bay")
    else:
        anchor = "  // =========================================================================\n  // ۴. پنل غیرفعال"
        if anchor in text and "function _addFlyBraceNode3D(" not in text:
            text = text.replace(anchor, NEW_FLYBRACE_BLOCK + "\n\n" + anchor, 1)
            notes.append("inserted _addFlyBraceNode3D & _buildFlyBrace3D")

    if "enableFrameToggle" not in text:
        text = text.replace(
            "      this.enableEditDrawer = Boolean(options.enableEditDrawer);",
            "      this.enableEditDrawer = Boolean(options.enableEditDrawer);\n"
            "      this.enableFrameToggle = Boolean(options.enableFrameToggle);\n"
            "      this.fullFrameMode = true;",
            1,
        )
        text = text.replace(
            "            ${this.enableEditDrawer ? `",
            "            ${this.enableFrameToggle ? `\n"
            '              <span class="vp-sep"></span>\n'
            '              <button class="vp-btn vp-frame-toggle active" title="جابجایی بین نمای کامل دهانه/تیرچه‌ها و دیتیل نزدیک اتصال">🏗 نمای کامل قاب</button>\n'
            "            ` : ''}\n"
            "            ${this.enableEditDrawer ? `",
            1,
        )
        text = text.replace(
            "      if (this.enableEditDrawer && q('.vp-edit-toggle')) {",
            "      if (this.enableFrameToggle && q('.vp-frame-toggle')) {\n"
            "        q('.vp-frame-toggle').onclick = (e) => {\n"
            "          this.fullFrameMode = !this.fullFrameMode;\n"
            "          e.currentTarget.classList.toggle('active', this.fullFrameMode);\n"
            "          e.currentTarget.textContent = this.fullFrameMode ? '🏗 نمای کامل قاب' : '🔎 دیتیل نزدیک';\n"
            "          if (this.mode !== '3d') this.setMode('3d');\n"
            "          else this._render3DScene();\n"
            "        };\n"
            "      }\n"
            "      if (this.enableEditDrawer && q('.vp-edit-toggle')) {",
            1,
        )
        text = text.replace(
            "      const built = this._threeBuilder(this._currentData);",
            "      const built = this._threeBuilder(this._currentData, this.fullFrameMode);",
            1,
        )
        text = text.replace(
            "      if (grid) {\n        const box = new THREE.Box3().setFromObject(this.modelGroup);\n        grid.position.y = box.min.y - 0.12;\n      }",
            "      if (grid) {\n        const box = new THREE.Box3().setFromObject(this.modelGroup);\n        grid.position.y = box.min.y - 0.12;\n        const gScale = Math.max(1, (built.radius || 2.5) / 2.6);\n        grid.scale.set(gScale, 1, gScale);\n      }",
            1,
        )
        notes.append("added Full-Frame / Detail-Zoom HUD toggle & auto-scaling grid")

    old_show = (
        "    showBeamBracing(hostId, item) {\n"
        "      const vp = _getOrCreate(hostId, { supports3D: true });\n"
        "      vp.render({ svgHtml: SVGDrawers.drawBeamBracing(item), threeBuilder: _buildFlyBrace3D, data: item });\n"
        "    },"
    )
    new_show = (
        "    showBeamBracing(hostId, item) {\n"
        "      const vp = _getOrCreate(hostId, { supports3D: true, enableFrameToggle: true });\n"
        "      vp.render({ svgHtml: SVGDrawers.drawBeamBracing(item), threeBuilder: (d, full) => _buildFlyBrace3D(d, full), data: item });\n"
        "    },"
    )
    if old_show in text:
        text = text.replace(old_show, new_show, 1)
        notes.append("enabled Full-Frame toggle in showBeamBracing")

    if text == orig:
        print("[OK  ] ui_web/assets/three_viewers.js قبلاً به‌روزرسانی شده است.")
        return

    bak = p.with_suffix(p.suffix + ".fb3d.bak")
    if not bak.exists():
        bak.write_text(orig, encoding="utf-8")
    p.write_text(text, encoding="utf-8")
    print(f"[DONE] ui_web/assets/three_viewers.js: {', '.join(notes)}")


if __name__ == "__main__":
    main()