/* ui_web/assets/svg_drawers.js — نسخه ۲ (ایستگاه ۱)
   موتور رسم برداری SVG با خطوط اندازه‌گذاری واقعی، لیدر، اصلاح BOX PanelZone،
   رفع مشکل نمایش Cut-Map و افزودن شماتیک ورق گاست و تیر پیوند EBF
*/

const SVGDrawers = (() => {
  const PALETTE = ['#38bdf8', '#f97316', '#10b981', '#a78bfa', '#eab308', '#ec4899', '#14b8a6', '#f43f5e'];

  function _gridPattern(id, step = 40) {
    return `<defs>
      <pattern id="${id}" width="${step}" height="${step}" patternUnits="userSpaceOnUse">
        <path d="M ${step} 0 L 0 0 0 ${step}" fill="none" stroke="var(--canvas-grid)" stroke-width="0.8"/>
      </pattern>
    </defs>`;
  }

  // خط اندازه افقی مهندسی (با خط رابط و برچسب خوانا)
  function _dimH(x1, x2, y, label, fs, color = '#ef4444') {
    const tk = fs * 0.45, sw = Math.max(1.2, fs * 0.09);
    const xm = (x1 + x2) / 2;
    return `<g stroke="${color}" stroke-width="${sw.toFixed(1)}">
      <line x1="${x1}" y1="${y}" x2="${x2}" y2="${y}"/>
      <line x1="${x1}" y1="${y - tk}" x2="${x1}" y2="${y + tk}"/>
      <line x1="${x2}" y1="${y - tk}" x2="${x2}" y2="${y + tk}"/>
    </g>
    <text x="${xm}" y="${y - fs * 0.35}" text-anchor="middle" fill="${color}" font-size="${fs.toFixed(1)}" font-weight="700" font-family="Consolas">${label}</text>`;
  }

  // خط اندازه عمودی مهندسی
  function _dimV(x, y1, y2, label, fs, color = '#ef4444') {
    const tk = fs * 0.45, sw = Math.max(1.2, fs * 0.09);
    const ym = (y1 + y2) / 2;
    return `<g stroke="${color}" stroke-width="${sw.toFixed(1)}">
      <line x1="${x}" y1="${y1}" x2="${x}" y2="${y2}"/>
      <line x1="${x - tk}" y1="${y1}" x2="${x + tk}" y2="${y1}"/>
      <line x1="${x - tk}" y1="${y2}" x2="${x + tk}" y2="${y2}"/>
    </g>
    <text x="${x - fs * 0.45}" y="${ym}" text-anchor="middle" fill="${color}" font-size="${fs.toFixed(1)}" font-weight="700" font-family="Consolas" transform="rotate(-90 ${x - fs * 0.45} ${ym})">${label}</text>`;
  }

  // لیدر راهنما با نقطه اتصال و متن کنار خط افقی
  function _leader(x0, y0, x1, y1, x2, label, fs, color = '#f59e0b') {
    const sw = Math.max(1.2, fs * 0.08);
    const anchor = x2 >= x1 ? 'start' : 'end';
    const tx = x2 >= x1 ? x2 + fs * 0.25 : x2 - fs * 0.25;
    return `<circle cx="${x0}" cy="${y0}" r="${(fs * 0.16).toFixed(1)}" fill="${color}"/>
      <polyline points="${x0},${y0} ${x1},${y1} ${x2},${y1}" fill="none" stroke="${color}" stroke-width="${sw.toFixed(1)}"/>
      <text x="${tx}" y="${y1 + fs * 0.32}" text-anchor="${anchor}" fill="${color}" font-size="${fs.toFixed(1)}" font-weight="700" font-family="Consolas">${label}</text>`;
  }

  // 1. برش عرضی مقطع (Pre-Processor)
  function drawSection(spec) {
    const d = Math.max(20, Number(spec.d_mm) || 300);
    const bf = Math.max(20, Number(spec.bf_mm) || 150);
    const tf = Math.max(3, Number(spec.tf_mm) || 12);
    const tw = Math.max(3, Number(spec.tw_mm) || 8);
    const gap = Math.max(0, Number(spec.back_to_back_mm) || 0);
    const shape = spec.shape || 'I';

    const maxDim = Math.max(d, shape === 'DOUBLE_I' || shape === 'DOUBLE_CHANNEL' ? 2 * bf + gap : bf);
    const pad = maxDim * 0.38;
    const vw = maxDim + 2 * pad, vh = maxDim + 2 * pad;
    const cx = vw / 2, cy = vh / 2;
    const fs = Math.max(10, maxDim * 0.048);

    const r = (x, y, w, h) =>
      `<rect x="${(cx + x).toFixed(1)}" y="${(cy + y).toFixed(1)}" width="${w.toFixed(1)}" height="${h.toFixed(1)}" fill="#38bdf8" fill-opacity="0.85" stroke="#0284c7" stroke-width="${(maxDim * 0.008).toFixed(1)}"/>`;

    let shapes = '';
    const hw = Math.max(4, d - 2 * tf);
    if (shape === 'I') {
      shapes += r(-bf / 2, -d / 2, bf, tf) + r(-bf / 2, d / 2 - tf, bf, tf) + r(-tw / 2, -d / 2 + tf, tw, hw);
    } else if (shape === 'BOX') {
      shapes += r(-bf / 2, -d / 2, bf, d);
      if (bf > 2 * tw && d > 2 * tf) {
        shapes += `<rect x="${(cx - bf / 2 + tw).toFixed(1)}" y="${(cy - d / 2 + tf).toFixed(1)}" width="${(bf - 2 * tw).toFixed(1)}" height="${(d - 2 * tf).toFixed(1)}" fill="var(--canvas-bg)" stroke="#0284c7" stroke-width="${(maxDim * 0.006).toFixed(1)}"/>`;
      }
    } else if (shape === 'PIPE') {
      const ro = d / 2, ri = Math.max(0, ro - tw);
      shapes += `<circle cx="${cx}" cy="${cy}" r="${ro}" fill="#38bdf8" fill-opacity="0.85" stroke="#0284c7" stroke-width="${(maxDim * 0.008).toFixed(1)}"/>`;
      if (ri > 0) shapes += `<circle cx="${cx}" cy="${cy}" r="${ri}" fill="var(--canvas-bg)" stroke="#0284c7" stroke-width="${(maxDim * 0.006).toFixed(1)}"/>`;
    } else if (shape === 'CRS_GENERAL' || shape === 'CRS' || shape === 'CRS_ASYM') {
      const d2 = (shape === 'CRS_ASYM' && Number(spec.d2_mm) > 0) ? Number(spec.d2_mm) : d;
      const bf2 = (shape === 'CRS_ASYM' && Number(spec.bf2_mm) > 0) ? Number(spec.bf2_mm) : bf;
      const tf2 = (shape === 'CRS_ASYM' && Number(spec.tf2_mm) > 0) ? Number(spec.tf2_mm) : tf;
      const tw2 = (shape === 'CRS_ASYM' && Number(spec.tw2_mm) > 0) ? Number(spec.tw2_mm) : tw;
      const hw2 = Math.max(4, d2 - 2 * tf2);
      shapes += r(-bf / 2, -d / 2, bf, tf) + r(-bf / 2, d / 2 - tf, bf, tf) + r(-tw / 2, -d / 2 + tf, tw, hw);
      shapes += r(-d2 / 2, -bf2 / 2, tf2, bf2) + r(d2 / 2 - tf2, -bf2 / 2, tf2, bf2) + r(-d2 / 2 + tf2, -tw2 / 2, hw2, tw2);
    } else if (shape === 'DOUBLE_I') {
      for (const ox of [-(gap / 2 + bf), gap / 2]) {
        shapes += r(ox, -d / 2, bf, tf) + r(ox, d / 2 - tf, bf, tf) + r(ox + bf / 2 - tw / 2, -d / 2 + tf, tw, hw);
      }
    } else if (shape === 'DOUBLE_CHANNEL') {
      shapes += r(gap / 2, -d / 2, tw, d) + r(gap / 2, -d / 2, bf, tf) + r(gap / 2, d / 2 - tf, bf, tf);
      shapes += r(-gap / 2 - tw, -d / 2, tw, d) + r(-(gap / 2 + bf), -d / 2, bf, tf) + r(-(gap / 2 + bf), d / 2 - tf, bf, tf);
    } else {
      shapes += r(-bf / 2, -d / 2, tw, d) + r(-bf / 2, -d / 2, bf, tf) + r(-bf / 2, d / 2 - tf, bf, tf);
    }

    const totW = (shape === 'DOUBLE_I' || shape === 'DOUBLE_CHANNEL') ? (2 * bf + gap) : bf;
    return `<svg viewBox="0 0 ${vw.toFixed(0)} ${vh.toFixed(0)}">
      ${_gridPattern('gSec', Math.max(20, maxDim / 10))}
      <rect width="100%" height="100%" fill="url(#gSec)"/>
      ${shapes}
      ${_dimH(cx - totW / 2, cx + totW / 2, cy - d / 2 - fs * 1.1, `${totW} mm`, fs * 0.9)}
      ${_dimV(cx - totW / 2 - fs * 1.2, cy - d / 2, cy + d / 2, `d=${d}`, fs * 0.9)}
      <text x="${cx}" y="${fs * 1.3}" text-anchor="middle" fill="var(--text)" font-size="${fs}" font-weight="800" font-family="Consolas">${spec.name} (${shape})</text>
      <text x="${cx}" y="${vh - fs * 0.5}" text-anchor="middle" fill="var(--muted)" font-size="${fs * 0.85}" font-family="Consolas">tf=${tf}mm | tw=${tw}mm | w=${spec.weight_kg_m || '-'} kg/m</text>
    </svg>`;
  }

  // 2. شماتیک مهندسی اتصال تیر-ستون با اندازه‌گذاری و لیدر کامل
  function drawConnection(grp) {
    const r = grp.design;
    const dims = grp.beam_dims || { d_mm: 400, bf_mm: 200, tf_mm: 15, tw_mm: 10 };
    const d = Math.max(220, dims.d_mm);
    const tf = Math.max(10, dims.tf_mm);
    const fl = r.flange_connection || {};
    const wb = r.web_connection || {};

    const colW = Math.max(250, d * 0.50);
    const colH = d * 2.05;
    let beamLen = Math.max(d * 2.35, (r.sh_m || 0) * 1000 + d * 1.05);
    if (r.conn_type === 'TREE_SPLICE') {
      beamLen = Math.max(beamLen, (fl.stub_length_mm || d * 1.4) + (fl.plate_total_length_mm || 500) * 0.85);
    }

    const padL = colW * 0.45, padR = d * 0.85, padY = d * 0.65;
    const minX = -colW - padL, minY = -colH / 2 - padY;
    const vw = colW + beamLen + padL + padR, vh = colH + padY * 2;
    const fs = Math.max(26, d * 0.068);
    const gapStart = (r.conn_type === 'WFP' || r.conn_type === 'BFP') ? 15 : 0;

    let parts = '';
    // ستون + ورق پیوستگی
    parts += `<rect x="${-colW}" y="${-colH / 2}" width="${colW}" height="${colH}" fill="#475569" fill-opacity="0.55" stroke="#64748b" stroke-width="${(d * 0.008).toFixed(1)}"/>`;
    parts += `<rect x="${-colW + 14}" y="${-d / 2}" width="${colW - 28}" height="${tf}" fill="#f97316" fill-opacity="0.75"/>`;
    parts += `<rect x="${-colW + 14}" y="${d / 2 - tf}" width="${colW - 28}" height="${tf}" fill="#f97316" fill-opacity="0.75"/>`;
    parts += `<line x1="0" y1="${-colH / 2}" x2="0" y2="${colH / 2}" stroke="var(--text)" stroke-width="${(d * 0.012).toFixed(1)}"/>`;

    // بدنه و بال‌های تیر
    parts += `<rect x="${gapStart}" y="${-d / 2}" width="${beamLen - gapStart}" height="${d}" fill="#1e3a5f" fill-opacity="0.48" stroke="#0284c7" stroke-width="${(d * 0.006).toFixed(1)}"/>`;
    parts += `<rect x="${gapStart}" y="${-d / 2}" width="${beamLen - gapStart}" height="${tf}" fill="#38bdf8"/>`;
    parts += `<rect x="${gapStart}" y="${d / 2 - tf}" width="${beamLen - gapStart}" height="${tf}" fill="#38bdf8"/>`;

    // اندازه ارتفاع کل تیر سمت راست
    parts += _dimV(beamLen + fs * 1.4, -d / 2, d / 2, `d=${dims.d_mm} (tf=${dims.tf_mm})`, fs * 0.88, '#38bdf8');

    const drawBolts = (xs, ys, rad) => {
      let s = '';
      for (const x of xs) for (const y of ys) s += `<circle cx="${x}" cy="${y}" r="${rad}" fill="#0f172a" stroke="#f8fafc" stroke-width="${(rad * 0.3).toFixed(1)}"/>`;
      return s;
    };
    const lin = (a, b, n) => n <= 1 ? [(a + b) / 2] : Array.from({ length: n }, (_, i) => a + (b - a) * i / (n - 1));

    if (r.conn_type === 'RBS') {
      const a = r.geometry.a_mm || 120, b = r.geometry.b_mm || 280, c = r.geometry.c_mm || 40, R = r.geometry.R_mm || 0;
      const sh = a + b / 2;
      parts += `<path d="M ${a} ${-d / 2} Q ${sh} ${-d / 2 + tf * 1.6} ${a + b} ${-d / 2} Z" fill="var(--canvas-bg)" stroke="#ef4444" stroke-width="${(d * 0.008).toFixed(1)}"/>`;
      parts += `<path d="M ${a} ${d / 2} Q ${sh} ${d / 2 - tf * 1.6} ${a + b} ${d / 2} Z" fill="var(--canvas-bg)" stroke="#ef4444" stroke-width="${(d * 0.008).toFixed(1)}"/>`;
      parts += `<line x1="${sh}" y1="${-d * 0.65}" x2="${sh}" y2="${d * 0.65}" stroke="#ef4444" stroke-dasharray="14,9" stroke-width="${(d * 0.006).toFixed(1)}"/>`;

      parts += _dimH(0, a, -d / 2 - fs * 1.2, `a=${a}`, fs * 0.85);
      parts += _dimH(a, a + b, -d / 2 - fs * 1.2, `b=${b}`, fs * 0.85);
      parts += _dimH(0, sh, -d / 2 - fs * 2.6, `sh=${sh.toFixed(0)} mm`, fs * 0.9, '#f97316');
      parts += _leader(sh, -d / 2 + tf * 0.7, sh + d * 0.25, -d / 2 - fs * 3.8, sh + d * 0.45, `RBS Cut: c=${c}mm, R=${R}mm (CJP Flange)`, fs * 0.85, '#ef4444');
      const wahR = (r.geometry && r.geometry.weld_access_hole) || null;
      if (wahR && wahR.required) {
        const wl = wahR.l_mm || 45, wh = wahR.h_mm || 25, wl2 = wahR.l2_mm || 14;
        parts += `<path d="M 0 ${-d / 2 + tf} L ${wl2} ${-d / 2 + tf} Q ${wl} ${-d / 2 + tf + wh * 0.4} ${wl - 8} ${-d / 2 + tf + wh} L 0 ${-d / 2 + tf + wh} Z" fill="var(--canvas-bg)" stroke="#facc15" stroke-width="2"/>`;
        parts += `<path d="M 0 ${d / 2 - tf} L ${wl2} ${d / 2 - tf} Q ${wl} ${d / 2 - tf - wh * 0.4} ${wl - 8} ${d / 2 - tf - wh} L 0 ${d / 2 - tf - wh} Z" fill="var(--canvas-bg)" stroke="#facc15" stroke-width="2"/>`;
      }

      const hwp = wb.plate_height_mm || d * 0.72, wwp = wb.plate_width_mm || 120;
      parts += `<rect x="0" y="${-hwp / 2}" width="${wwp}" height="${hwp}" fill="#10b981" fill-opacity="0.82" stroke="#ecfdf5" stroke-width="2"/>`;
      const nr = wb.bolt_rows || wb.bolt_count || 4, nc = wb.bolt_cols || 1;
      parts += drawBolts(lin(wwp * 0.32, wwp * 0.74, nc), lin(-hwp * 0.38, hwp * 0.38, nr), Math.max(7, d * 0.017));
      parts += _leader(wwp * 0.6, hwp * 0.32, wwp + d * 0.25, d / 2 + fs * 1.8, wwp + d * 0.48, `Web ${wb.web_mode || ''}: PL ${hwp}x${wwp}x${wb.plate_thickness_mm} | ${wb.bolt_count}x${wb.bolt_type}`, fs * 0.85, '#10b981');

    } else if (r.conn_type === 'BFP') {
      const tp = fl.plate_thickness_mm || 20, lp = fl.plate_length_mm || d * 0.85, nr = fl.bolt_rows || 4, sh = fl.sh_mm || lp - 50;
      parts += `<rect x="0" y="${-d / 2 - tp}" width="${lp}" height="${tp}" fill="#f97316" stroke="#fff" stroke-width="2"/>`;
      parts += `<rect x="0" y="${d / 2}" width="${lp}" height="${tp}" fill="#f97316" stroke="#fff" stroke-width="2"/>`;
      for (const bx of lin(Math.min(lp * 0.18, 70), lp - Math.min(lp * 0.12, 50), nr)) {
        parts += `<line x1="${bx}" y1="${-d / 2 - tp - 14}" x2="${bx}" y2="${-d / 2 + tf + 14}" stroke="#f8fafc" stroke-width="${Math.max(4, d * 0.012)}"/>`;
        parts += `<line x1="${bx}" y1="${d / 2 - tf - 14}" x2="${bx}" y2="${d / 2 + tp + 14}" stroke="#f8fafc" stroke-width="${Math.max(4, d * 0.012)}"/>`;
      }
      parts += _dimH(0, lp, -d / 2 - tp - fs * 1.3, `L_plate=${lp} mm (sh=${sh}mm)`, fs * 0.88);
      parts += _leader(lp * 0.65, -d / 2 - tp, lp * 0.85, -d / 2 - tp - fs * 2.8, lp + d * 0.2, `Flange PL t=${tp}mm | ${fl.total_bolt_count}x${fl.bolt_type} (${fl.bolt_grade})`, fs * 0.85, '#f97316');

      const hwp = wb.plate_height_mm || d * 0.72, wwp = wb.plate_width_mm || 120;
      parts += `<rect x="0" y="${-hwp / 2}" width="${wwp}" height="${hwp}" fill="#10b981" fill-opacity="0.82" stroke="#ecfdf5" stroke-width="2"/>`;
      const wCols2d = Math.max(1, wb.bolt_cols || 1);
      const wRows2d = wb.bolt_rows || Math.max(2, Math.ceil((wb.bolt_count || 4) / wCols2d));
      const wXs2d = wCols2d === 1 ? [wwp * 0.58] : lin(wwp * 0.36, wwp * 0.78, wCols2d);
      parts += drawBolts(wXs2d, lin(-hwp * 0.40, hwp * 0.40, wRows2d), Math.max(7, d * 0.016));
      parts += _leader(wwp * 0.6, hwp * 0.3, wwp + d * 0.25, d / 2 + tp + fs * 1.8, wwp + d * 0.5, `Web Tab: PL ${hwp}x${wwp}x${wb.plate_thickness_mm} | ${wRows2d}x${wCols2d} ${wb.bolt_type} | aw=${wb.weld_aw_mm}mm`, fs * 0.85, '#10b981');

    } else if (r.conn_type === 'WFP') {
      const pt = fl.plate_top || {}, pb = fl.plate_bottom || {};
      const ta = pt.t_mm || 15, tb = pb.t_mm || 15, lf = pt.L_final_mm || d * 0.8;
      parts += `<rect x="0" y="${-d / 2 - ta}" width="${lf}" height="${ta}" fill="#f97316" stroke="#fff" stroke-width="2"/>`;
      parts += `<rect x="0" y="${d / 2}" width="${lf}" height="${tb}" fill="#f97316" stroke="#fff" stroke-width="2"/>`;
      parts += `<line x1="25" y1="${-d / 2}" x2="${lf}" y2="${-d / 2}" stroke="#ef4444" stroke-width="${Math.max(5, d * 0.014)}"/>`;
      parts += `<line x1="20" y1="${d / 2}" x2="${lf}" y2="${d / 2}" stroke="#ef4444" stroke-width="${Math.max(5, d * 0.014)}"/>`;
      parts += _dimH(0, lf, -d / 2 - ta - fs * 1.3, `L=sh=${lf} mm`, fs * 0.88);
      parts += _leader(lf * 0.6, -d / 2 - ta, lf * 0.8, -d / 2 - ta - fs * 2.8, lf + d * 0.2, `Top PL: t=${ta}mm, b=${pt.b1_mm}/${pt.b2_mm}, aw=${pt.weld_aw_mm}mm`, fs * 0.85, '#f97316');
      parts += _leader(lf * 0.6, d / 2 + tb, lf * 0.8, d / 2 + tb + fs * 2.8, lf + d * 0.2, `Bot PL: t=${tb}mm, b=${pb.b3_mm}, aw=${pb.weld_aw_mm}mm`, fs * 0.85, '#f97316');

      const hang = wb.length_mm || d * 0.65, leg = wb.leg_mm || 80;
      parts += `<rect x="0" y="${-hang / 2}" width="${leg}" height="${hang}" fill="#10b981" fill-opacity="0.85" stroke="#fff" stroke-width="2"/>`;
      parts += _leader(leg * 0.7, 0, leg + d * 0.22, d / 2 + tb + fs * 1.4, leg + d * 0.42, `Web: 2${wb.selected_profile || ''} L=${hang}mm`, fs * 0.85, '#10b981');

    } else {
      // TREE_SPLICE
      const stub = fl.stub_length_mm || d * 1.4, lsp = fl.plate_total_length_mm || 520;
      const tpt = fl.tp_top_mm || 20, tpb = fl.tp_bottom_mm || 20;
      const wahT = (r.geometry && r.geometry.weld_access_hole) || null;
      if (wahT && wahT.required) {
        const wl = wahT.l_mm || 60, wh = wahT.h_mm || 25, wl2 = wahT.l2_mm || 20;
        parts += `<path d="M 0 ${-d / 2 + tf} L ${wl2} ${-d / 2 + tf} Q ${wl} ${-d / 2 + tf + wh * 0.4} ${wl - 8} ${-d / 2 + tf + wh} L 0 ${-d / 2 + tf + wh} Z" fill="var(--canvas-bg)" stroke="#facc15" stroke-width="2"/>`;
        parts += `<path d="M 0 ${d / 2 - tf} L ${wl2} ${d / 2 - tf} Q ${wl} ${d / 2 - tf - wh * 0.4} ${wl - 8} ${d / 2 - tf - wh} L 0 ${d / 2 - tf - wh} Z" fill="var(--canvas-bg)" stroke="#facc15" stroke-width="2"/>`;
      }
      parts += `<line x1="${stub}" y1="${-d / 2}" x2="${stub}" y2="${d / 2}" stroke="var(--canvas-bg)" stroke-width="${Math.max(8, d * 0.015)}"/>`;
      parts += `<line x1="${stub}" y1="${-d / 2}" x2="${stub}" y2="${d / 2}" stroke="#94a3b8" stroke-dasharray="10,7" stroke-width="2"/>`;
      const xsp = stub - lsp / 2;
      parts += `<rect x="${xsp}" y="${-d / 2 - tpt}" width="${lsp}" height="${tpt}" fill="#f97316" stroke="#fff" stroke-width="2"/>`;
      parts += `<rect x="${xsp}" y="${-d / 2 + tf}" width="${lsp}" height="${tpb}" fill="#fb923c" fill-opacity="0.88" stroke="#fff" stroke-width="1.5"/>`;
      parts += `<rect x="${xsp}" y="${d / 2}" width="${lsp}" height="${tpt}" fill="#f97316" stroke="#fff" stroke-width="2"/>`;
      parts += `<rect x="${xsp}" y="${d / 2 - tf - tpb}" width="${lsp}" height="${tpb}" fill="#fb923c" fill-opacity="0.88" stroke="#fff" stroke-width="1.5"/>`;

      const hws = wb.splice_plate_height_mm || d * 0.68, wws = wb.splice_plate_total_width_mm || 300;
      parts += `<rect x="${stub - wws / 2}" y="${-hws / 2}" width="${wws}" height="${hws}" fill="#10b981" fill-opacity="0.85" stroke="#ecfdf5" stroke-width="2"/>`;
      const nr = wb.bolt_rows_per_side || 4, nc = wb.bolt_cols_per_side || 2;
      const ys = lin(-hws * 0.37, hws * 0.37, nr);
      const rad = Math.max(6, d * 0.014);
      parts += drawBolts(lin(stub - wws * 0.42, stub - Math.max(30, wws * 0.14), nc), ys, rad);
      parts += drawBolts(lin(stub + Math.max(30, wws * 0.14), stub + wws * 0.42, nc), ys, rad);

      // خطوط اندازه واقعی و لیدرها
      parts += _dimH(0, stub, -d / 2 - tpt - fs * 2.5, `L_stub = ${(stub / 10).toFixed(0)} cm`, fs * 0.88, '#38bdf8');
      parts += _dimH(xsp, xsp + lsp, -d / 2 - tpt - fs * 1.1, `L_splice = ${lsp} mm`, fs * 0.85, '#ef4444');
      parts += _leader(stub + lsp * 0.25, -d / 2 - tpt, stub + lsp * 0.38, -d / 2 - tpt - fs * 3.8, stub + lsp * 0.52, `Flange PL: Outer t=${tpt} / Inner 2x t=${tpb}mm (${fl.plate_steel || 'ST37'}) | ${fl.n_bolts_per_side}x${fl.bolt_type}/side`, fs * 0.82, '#f97316');
      parts += _leader(stub + wws * 0.3, hws * 0.32, stub + wws * 0.55, d / 2 + tpt + fs * 2.1, stub + wws * 0.78, `Web Splice: 2x PL ${hws}x${wws}x${wb.splice_plate_thickness_mm}mm | ${nr}r×${nc}c ${wb.bolt_type}/side`, fs * 0.82, '#10b981');
    }

    return `<svg viewBox="${minX.toFixed(0)} ${minY.toFixed(0)} ${vw.toFixed(0)} ${vh.toFixed(0)}">
      ${_gridPattern('gConn', Math.max(50, Math.round(d / 4)))}
      <rect x="${minX}" y="${minY}" width="${vw}" height="${vh}" fill="url(#gConn)"/>
      ${parts}
    </svg>`;
  }

  // 3. شماتیک گره SCWB
  function drawSCWB(row) {
    const dx = row.dir_x || {}, dy = row.dir_y || {};
    const okX = dx.is_ok !== false, okY = dy.is_ok !== false;
    const colX = !dx.has_beams ? '#64748b' : (okX ? '#10b981' : '#ef4444');
    const colY = !dy.has_beams ? '#64748b' : (okY ? '#10b981' : '#ef4444');
    return `<svg viewBox="0 0 620 270">
      ${_gridPattern('gScwb', 30)}
      <rect width="620" height="270" fill="url(#gScwb)"/>
      <rect x="275" y="25" width="70" height="220" rx="4" fill="#475569" fill-opacity="0.7" stroke="#94a3b8" stroke-width="2"/>
      <rect x="90" y="112" width="185" height="46" fill="#1e3a5f" fill-opacity="0.75" stroke="#38bdf8" stroke-width="2"/>
      <rect x="345" y="112" width="185" height="46" fill="#1e3a5f" fill-opacity="0.75" stroke="#38bdf8" stroke-width="2"/>
      <rect x="275" y="112" width="70" height="46" fill="${row.overall_ok ? '#10b981' : '#ef4444'}" fill-opacity="0.35" stroke="${row.overall_ok ? '#10b981' : '#ef4444'}" stroke-width="2.5"/>
      <text x="310" y="140" text-anchor="middle" fill="var(--text)" font-size="13" font-weight="800" font-family="Consolas">J${row.joint_name}</text>
      <text x="310" y="18" text-anchor="middle" fill="var(--muted)" font-size="11" font-family="Consolas">Above: ${row.above_col_section}</text>
      <text x="310" y="262" text-anchor="middle" fill="var(--muted)" font-size="11" font-family="Consolas">Below: ${row.bottom_col_section}</text>
      <rect x="18" y="20" width="215" height="74" rx="8" fill="var(--card)" stroke="${colX}" stroke-width="2"/>
      <text x="125" y="42" text-anchor="middle" fill="${colX}" font-size="13" font-weight="800" font-family="Consolas">Dir X: Ratio = ${dx.ratio ?? '-'}</text>
      <text x="125" y="62" text-anchor="middle" fill="var(--text)" font-size="11" font-family="Consolas">ΣM*pc = ${dx.sum_mpc_star_kNm || 0} kN·m</text>
      <text x="125" y="80" text-anchor="middle" fill="var(--muted)" font-size="11" font-family="Consolas">ΣM*pb = ${dx.sum_mpb_star_kNm || 0} kN·m</text>
      <rect x="387" y="20" width="215" height="74" rx="8" fill="var(--card)" stroke="${colY}" stroke-width="2"/>
      <text x="494" y="42" text-anchor="middle" fill="${colY}" font-size="13" font-weight="800" font-family="Consolas">Dir Y: Ratio = ${dy.ratio ?? '-'}</text>
      <text x="494" y="62" text-anchor="middle" fill="var(--text)" font-size="11" font-family="Consolas">ΣM*pc = ${dy.sum_mpc_star_kNm || 0} kN·m</text>
      <text x="494" y="80" text-anchor="middle" fill="var(--muted)" font-size="11" font-family="Consolas">ΣM*pb = ${dy.sum_mpb_star_kNm || 0} kN·m</text>
    </svg>`;
  }

  // 4. نقشه اجرایی چشمه اتصال (اصلاح‌شده برای ستون BOX بدون ورق بیرونی!)
  function drawPanelZone(row) {
    const cd = row.col_dims || { family: 'BOX', d_mm: 350, bf_mm: 350, tf_mm: 15, tw_mm: 12, beam_d_mm: 400 };
    const isCft = Boolean(row.is_cft || String(row.bottom_col_section || '').toUpperCase().includes('CFT'));
    const isBox = (cd.family === 'BOX') || isCft;
    const dPour = isCft ? Math.round(row.cft_pour_hole_diam_mm || 200) : 40;
    const tCp = row.t_continuity_max_mm || 0;
    const tDpX = row.t_doubler_each_X_mm || 0, tDpY = row.t_doubler_each_Y_mm || 0;
    const wallX = row.box_pz_wall_X_mm || 0, wallY = row.box_pz_wall_Y_mm || 0;
    const hasWallUp = isBox && (wallX > 0 || wallY > 0);
    const hasWebDp = !isBox && (tDpX > 0 || tDpY > 0);

    const elevLabel = hasWallUp
      ? `BOX Wall -> ${Math.max(wallX, wallY)}mm`
      : (hasWebDp ? `Web DP: ${tDpX}/${tDpY}mm` : (isCft && row.v_conc_pz_max_kN ? `CFT OK (+Vnc ${Math.round(row.v_conc_pz_max_kN)}kN)` : 'Web OK'));
    const cpLabel = tCp > 0
      ? (isCft ? `CFT Perf. Diaphragm: 2x PL${tCp}mm (Ø${dPour} + 4×Ø25 — 10-3-5-7-4)` : (isBox ? `Internal Diaphragm: 2x PL t=${tCp}mm (3×CJP + 1×ESW)` : `Continuity PL: 2x PL t=${tCp}mm`))
      : 'No Continuity Plate';

    return `<svg viewBox="0 0 660 280">
      ${_gridPattern('gPz', 30)}
      <rect width="660" height="280" fill="url(#gPz)"/>
      <!-- نمای جانبی چشمه اتصال -->
      <text x="175" y="20" text-anchor="middle" fill="var(--text)" font-size="12" font-weight="800" font-family="Consolas">Elevation — Panel Zone (J${row.joint_name})</text>
      <rect x="125" y="34" width="100" height="205" fill="#475569" fill-opacity="0.65" stroke="#94a3b8" stroke-width="2"/>
      ${hasWallUp ? `<rect x="125" y="72" width="100" height="128" fill="#eab308" fill-opacity="0.22" stroke="#eab308" stroke-width="3" stroke-dasharray="7,4"/>` : ''}
      ${hasWebDp ? `<rect x="135" y="76" width="80" height="120" fill="#eab308" fill-opacity="0.35" stroke="#eab308" stroke-width="2.5" stroke-dasharray="6,4"/>` : ''}
      <rect x="225" y="88" width="115" height="96" fill="#1e3a5f" fill-opacity="0.6" stroke="#38bdf8" stroke-width="2"/>
      <rect x="225" y="88" width="115" height="10" fill="#38bdf8"/>
      <rect x="225" y="174" width="115" height="10" fill="#38bdf8"/>
      ${tCp > 0 ? `<rect x="128" y="88" width="94" height="10" fill="#f97316" stroke="#fff" stroke-width="1.2"/><rect x="128" y="174" width="94" height="10" fill="#f97316" stroke="#fff" stroke-width="1.2"/>` : ''}
      <text x="175" y="140" text-anchor="middle" fill="${(hasWallUp || hasWebDp) ? '#f59e0b' : 'var(--muted)'}" font-size="11" font-weight="800" font-family="Consolas">${elevLabel}</text>
      <text x="185" y="264" text-anchor="middle" fill="#f97316" font-size="10.5" font-weight="700" font-family="Consolas">${cpLabel}</text>

      <!-- برش افقی ستون -->
      <text x="500" y="20" text-anchor="middle" fill="var(--text)" font-size="12" font-weight="800" font-family="Consolas">Section — ${row.bottom_col_section} (${cd.family})</text>
      ${isBox
        ? `<rect x="430" y="64" width="140" height="140" fill="${hasWallUp ? '#eab308' : '#38bdf8'}" fill-opacity="0.72" stroke="${hasWallUp ? '#ca8a04' : '#0284c7'}" stroke-width="2.5"/>
           <rect x="448" y="82" width="104" height="104" fill="var(--canvas-bg)" stroke="#0284c7" stroke-width="1.5"/>
           ${tCp > 0 ? `<rect x="450" y="84" width="100" height="100" fill="${isCft ? '#64748b' : '#f97316'}" fill-opacity="0.30" stroke="#f97316" stroke-width="2"/><circle cx="500" cy="134" r="${isCft ? 24 : 14}" fill="var(--canvas-bg)" stroke="#f97316" stroke-width="2" stroke-dasharray="4,2"/>${isCft ? '<circle cx="464" cy="98" r="4.5" fill="var(--canvas-bg)" stroke="#facc15" stroke-width="1.4"/><circle cx="536" cy="98" r="4.5" fill="var(--canvas-bg)" stroke="#facc15" stroke-width="1.4"/><circle cx="464" cy="170" r="4.5" fill="var(--canvas-bg)" stroke="#facc15" stroke-width="1.4"/><circle cx="536" cy="170" r="4.5" fill="var(--canvas-bg)" stroke="#facc15" stroke-width="1.4"/>' : ''}<text x="500" y="138" text-anchor="middle" fill="#f97316" font-size="9" font-weight="700" font-family="Consolas">Ø${dPour}</text>` : ''}
           ${hasWallUp ? `<text x="500" y="54" text-anchor="middle" fill="#eab308" font-size="10.5" font-weight="800" font-family="Consolas">افزایش ضخامت جداره باکس (بدون ورق بیرونی)</text>` : ''}`
        : `<rect x="430" y="64" width="140" height="16" fill="#38bdf8"/><rect x="430" y="188" width="140" height="16" fill="#38bdf8"/>
           <rect x="493" y="80" width="14" height="108" fill="#38bdf8"/>
           ${tCp > 0 ? `<rect x="434" y="80" width="58" height="108" fill="#f97316" fill-opacity="0.32" stroke="#f97316" stroke-width="1.5"/><rect x="508" y="80" width="58" height="108" fill="#f97316" fill-opacity="0.32" stroke="#f97316" stroke-width="1.5"/>` : ''}
           ${hasWebDp ? `<rect x="483" y="82" width="9" height="104" fill="#eab308"/><rect x="508" y="82" width="9" height="104" fill="#eab308"/>` : ''}`
      }
      <text x="500" y="232" text-anchor="middle" fill="var(--muted)" font-size="11" font-family="Consolas">Col: ${cd.d_mm}×${cd.bf_mm} (tw=${cd.tw_mm}mm) | Beam d=${cd.beam_d_mm}mm</text>
    </svg>`;
  }

  // 5. نقشه برش ۲بعدی شیت کارگاهی (اصلاح کامل مقیاس و کنتراست در هر دو تم)
  function drawCutMap(cm) {
    const L = Math.max(1000, cm.sheet_length_mm || 6000);
    const W = Math.max(500, cm.sheet_width_mm || 1500);
    const padX = L * 0.06, padTop = W * 0.20, padBot = W * 0.16;
    const vw = L + padX * 2, vh = W + padTop + padBot;
    const titleFs = Math.max(70, Math.min(130, L * 0.018));
    const dimFs = Math.max(56, Math.min(100, L * 0.014));
    const colorMap = {};
    let ci = 0;

    let rects = '';
    for (const p of (cm.placements || [])) {
      if (!colorMap[p.part_code]) colorMap[p.part_code] = PALETTE[(ci++) % PALETTE.length];
      const fill = colorMap[p.part_code];
      const ySvg = W - p.y_mm - p.h_mm;
      const tip = `<strong>${p.part_code}</strong><br>ابعاد: ${p.w_mm} × ${p.h_mm} mm${p.rotated ? ' (چرخیده ۹۰°)' : ''}<br>موقعیت: X=${p.x_mm}, Y=${p.y_mm} mm`;
      rects += `<g class="cut-piece" data-tip="${tip.replace(/"/g, '&quot;')}">
        <rect x="${p.x_mm}" y="${ySvg}" width="${p.w_mm}" height="${p.h_mm}" fill="${fill}" fill-opacity="0.88" stroke="#0f172a" stroke-width="${Math.max(4, L * 0.001)}"/>`;
      const minSide = Math.min(p.w_mm, p.h_mm);
      if (p.w_mm >= L * 0.045 && p.h_mm >= W * 0.085) {
        const pFs = Math.max(34, Math.min(62, minSide * 0.24, p.w_mm * 0.11));
        const lbl = p.part_code.split(':').slice(-1)[0].slice(0, 11);
        rects += `<text x="${p.x_mm + p.w_mm / 2}" y="${ySvg + p.h_mm / 2 - pFs * 0.2}" text-anchor="middle" fill="#0b1120" font-size="${pFs.toFixed(0)}" font-weight="800" font-family="Consolas">${lbl}</text>
                  <text x="${p.x_mm + p.w_mm / 2}" y="${ySvg + p.h_mm / 2 + pFs * 0.95}" text-anchor="middle" fill="#0b1120" font-size="${(pFs * 0.85).toFixed(0)}" font-weight="700" font-family="Consolas">${p.w_mm}×${p.h_mm}</text>`;
      }
      rects += `</g>`;
    }

    return `<svg viewBox="${(-padX).toFixed(0)} ${(-padTop).toFixed(0)} ${vw.toFixed(0)} ${vh.toFixed(0)}" preserveAspectRatio="xMidYMid meet">
      <defs>
        <pattern id="wasteHatch" width="80" height="80" patternTransform="rotate(45)" patternUnits="userSpaceOnUse">
          <line x1="0" y1="0" x2="0" y2="80" stroke="var(--border)" stroke-width="14"/>
        </pattern>
      </defs>
      <rect x="0" y="0" width="${L}" height="${W}" fill="url(#wasteHatch)" stroke="var(--text)" stroke-width="${Math.max(10, L * 0.002)}"/>
      ${rects}
      ${_dimH(0, L, W + padBot * 0.65, `Sheet Length = ${L} mm`, dimFs, '#38bdf8')}
      ${_dimV(-padX * 0.45, 0, W, `W = ${W}`, dimFs, '#38bdf8')}
      <text x="${L / 2}" y="${(-padTop * 0.35).toFixed(0)}" text-anchor="middle" fill="var(--text)" font-size="${titleFs.toFixed(0)}" font-weight="800" font-family="Consolas">Sheet #${cm.sheet_index} — PL ${cm.thickness_mm}mm (${L}×${W}mm) | Used ${cm.utilization_pct}% | Waste ${cm.waste_pct}%</text>
    </svg>`;
  }

  // 6. نقشه پلان تعاملی طبقات از ETABS
  function drawFloorPlan(plan, colorMode = 'type', beamFilter = 'ALL', highlightTypeId = '', focusBeamName = '') {
    const b = plan.bounds;
    const dx = Math.max(2, b.max_x - b.min_x), dy = Math.max(2, b.max_y - b.min_y);
    const pad = Math.max(dx, dy) * 0.08;
    const minX = b.min_x - pad, maxY = b.max_y + pad;
    const vw = dx + 2 * pad, vh = dy + 2 * pad;
    const sw = Math.max(dx, dy) * 0.0055, fs = Math.max(dx, dy) * 0.015, jr = Math.max(dx, dy) * 0.011;
    const ty = (y) => (b.max_y + b.min_y) - y;

    const SIMPLE_PALETTE = ['#22d3ee', '#a78bfa', '#f472b6', '#34d399', '#fbbf24', '#fb923c', '#60a5fa', '#c084fc'];
    const typeColors = {};
    const simpColors = {};
    let tIdx = 0, sIdx = 0, beamsSvg = '';

    for (const bm of plan.beams) {
      const isPurePinned = bm.pin_status === 'Pinned-Pinned';
      const isSemiPinned = bm.pin_status === 'Pinned-Start' || bm.pin_status === 'Pinned-End';
      const isFixed = bm.pin_status === 'Fixed';
      const hasSimple = !!bm.simple_type_label;

      if (beamFilter === 'RIGID' && isPurePinned) continue;
      if (beamFilter === 'SIMPLE' && isFixed) continue;

      let col = '#64748b', dash = '';
      if (isPurePinned) {
        if (hasSimple) {
          if (colorMode === 'status') {
            col = bm.simple_ok === true ? '#10b981' : (bm.simple_ok === false ? '#ef4444' : '#22d3ee');
          } else {
            if (!simpColors[bm.simple_type_label]) simpColors[bm.simple_type_label] = SIMPLE_PALETTE[(sIdx++) % SIMPLE_PALETTE.length];
            col = simpColors[bm.simple_type_label];
          }
        } else {
          col = '#64748b';
          dash = `stroke-dasharray="${(sw * 2.5).toFixed(3)},${(sw * 2).toFixed(3)}"`;
        }
      } else {
        if (colorMode === 'status') {
          col = (bm.ok === false || bm.simple_ok === false) ? '#ef4444' : (bm.ok === true || bm.simple_ok === true ? '#10b981' : '#38bdf8');
        } else if (bm.type_id) {
          if (!typeColors[bm.type_id]) typeColors[bm.type_id] = PALETTE[(tIdx++) % PALETTE.length];
          col = typeColors[bm.type_id];
        } else if (hasSimple) {
          if (!simpColors[bm.simple_type_label]) simpColors[bm.simple_type_label] = SIMPLE_PALETTE[(sIdx++) % SIMPLE_PALETTE.length];
          col = simpColors[bm.simple_type_label];
        } else {
          col = '#38bdf8';
        }
      }

      const x1 = bm.x1, y1 = ty(bm.y1), x2 = bm.x2, y2 = ty(bm.y2);
      const blen = Math.max(1e-4, Math.hypot(x2 - x1, y2 - y1));
      const ux = (x2 - x1) / blen, uy = (y2 - y1) / blen;
      const pinOff = Math.min(blen * 0.16, jr * 2.1);
      const pinR = jr * 0.48;

      let tagText = '';
      if (bm.type_id && hasSimple) tagText = `${bm.type_id} | ${bm.simple_type_label}`;
      else if (bm.type_id) tagText = bm.type_id;
      else if (hasSimple) tagText = bm.simple_type_label;

      let tip = `<strong>تیر ${bm.label}</strong> (${bm.section})<br>وضعیت: ${bm.pin_status} | طول: ${bm.length_m}m`;
      if (bm.type_id) {
        tip += `<br>اتصال صلب: <strong>${bm.type_id}</strong> (${bm.conn_type} | DCR=${bm.max_dcr})`;
      }
      if (hasSimple) {
        const flags = [bm.simple_coped ? 'Coped' : '', bm.simple_skew_deg > 0 ? `مورب ${bm.simple_skew_deg}°` : ''].filter(Boolean).join('، ');
        tip += `<br>اتصال مفصلی: <strong>${bm.simple_type_label}</strong> (${bm.simple_primary_spec || bm.simple_conn_type})<br>Ru=${bm.simple_ru_max} kN | DCR=${bm.simple_dcr}${flags ? ` | ${flags}` : ''}`;
      } else if (!bm.type_id) {
        tip += `<br>تیپ اتصال: <strong>طراحی‌نشده</strong>`;
      }

      // حالت هایلایت هوشمند یک تیپ مشخص (صلب یا مفصلی) روی پلان
      const hl = (highlightTypeId || '').trim();
      const matchRigid = hl && bm.type_id === hl;
      const matchI = hl && (bm.simple_type_i === hl || bm.bolted_type_i === hl);
      const matchJ = hl && (bm.simple_type_j === hl || bm.bolted_type_j === hl);
      const isMatch = Boolean(matchRigid || matchI || matchJ);
      const isFocused = Boolean(focusBeamName && bm.name === focusBeamName);
      const grpOpacity = hl ? (isMatch ? '1' : '0.14') : '1';
      const drawCol = isFocused ? '#22d3ee' : (isMatch ? '#facc15' : col);
      const strokeW = isMatch
        ? sw * 2.15
        : (isFixed ? sw * 1.35 : (isSemiPinned ? sw * 1.15 : (hasSimple ? sw * 0.95 : sw * 0.72)));

      beamsSvg += `<g class="plan-el" opacity="${grpOpacity}" data-tip="${tip.replace(/"/g, '&quot;')}">
        ${isFocused ? `<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="#ffffff" stroke-opacity="0.55" stroke-width="${(sw * 6.5).toFixed(4)}" stroke-linecap="round"/>` : (isMatch ? `<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="#facc15" stroke-opacity="0.32" stroke-width="${(sw * 4.4).toFixed(4)}" stroke-linecap="round"/>` : '')}
        <line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="${drawCol}" stroke-width="${strokeW.toFixed(4)}" stroke-linecap="round" ${isMatch ? '' : dash}/>`;

      const pinI = isPurePinned || bm.pin_status === 'Pinned-Start';
      const pinJ = isPurePinned || bm.pin_status === 'Pinned-End';
      if (pinI && blen > pinOff * 2.2) {
        const cxI = (x1 + ux * pinOff).toFixed(3), cyI = (y1 + uy * pinOff).toFixed(3);
        if (matchI) beamsSvg += `<circle cx="${cxI}" cy="${cyI}" r="${(pinR * 2.3).toFixed(3)}" fill="rgba(250,204,21,0.28)" stroke="#facc15" stroke-width="${(sw * 0.45).toFixed(4)}"/>`;
        beamsSvg += `<circle cx="${cxI}" cy="${cyI}" r="${(matchI ? pinR * 1.25 : pinR).toFixed(3)}" fill="${matchI ? '#facc15' : '#0b1120'}" stroke="${drawCol}" stroke-width="${(sw * 0.35).toFixed(4)}"/>`;
      }
      if (pinJ && blen > pinOff * 2.2) {
        const cxJ = (x2 - ux * pinOff).toFixed(3), cyJ = (y2 - uy * pinOff).toFixed(3);
        if (matchJ) beamsSvg += `<circle cx="${cxJ}" cy="${cyJ}" r="${(pinR * 2.3).toFixed(3)}" fill="rgba(250,204,21,0.28)" stroke="#facc15" stroke-width="${(sw * 0.45).toFixed(4)}"/>`;
        beamsSvg += `<circle cx="${cxJ}" cy="${cyJ}" r="${(matchJ ? pinR * 1.25 : pinR).toFixed(3)}" fill="${matchJ ? '#facc15' : '#0b1120'}" stroke="${drawCol}" stroke-width="${(sw * 0.35).toFixed(4)}"/>`;
      }

      if (tagText && (!hl || isMatch)) {
        const fsz = isMatch ? fs * 0.96 : (hasSimple && !bm.type_id ? fs * 0.68 : fs * 0.80);
        beamsSvg += `<text x="${(x1 + x2) / 2}" y="${(y1 + y2) / 2 - sw * 1.5}" text-anchor="middle" fill="${drawCol}" font-size="${fsz.toFixed(4)}" font-weight="800" font-family="Consolas">${isMatch ? hl : tagText}</text>`;
      }
      beamsSvg += `</g>`;
    }

    let jointsSvg = '';
    for (const j of plan.joints) {
      let jcol = '#94a3b8';
      if (j.scwb_ok === false) jcol = '#ef4444';
      else if (j.doubler_max > 0 || j.cont_max > 0) jcol = '#f59e0b';
      else if (j.scwb_ok === true) jcol = '#10b981';
      const jx = j.x, jy = ty(j.y);
      const tip = `<strong>گره ${j.name}</strong> | ستون: ${j.col_label} (${j.col_section})<br>SCWB X/Y: ${j.scwb_x ?? '-'} / ${j.scwb_y ?? '-'}<br>مضاعف/جداره: ${j.doubler_max}mm | پیوستگی: ${j.cont_max}mm`;
      jointsSvg += `<rect class="plan-el" data-tip="${tip.replace(/"/g, '&quot;')}" x="${(jx - jr).toFixed(4)}" y="${(jy - jr).toFixed(4)}" width="${(jr * 2).toFixed(4)}" height="${(jr * 2).toFixed(4)}" rx="${(jr * 0.25).toFixed(4)}" fill="${jcol}" stroke="#0b1120" stroke-width="${(sw * 0.45).toFixed(4)}"/>`;
    }

    const vbMinY = ty(maxY);
    return {
      viewBox: { x: minX, y: vbMinY, w: vw, h: vh },
      html: `<svg id="floorSvgEl" viewBox="${minX.toFixed(3)} ${vbMinY.toFixed(3)} ${vw.toFixed(3)} ${vh.toFixed(3)}">
        ${_gridPattern('gPlan', Math.max(1, Math.round(Math.max(dx, dy) / 14)))}
        <rect x="${minX - vw}" y="${vbMinY - vh}" width="${vw * 3}" height="${vh * 3}" fill="url(#gPlan)"/>
        ${beamsSvg}${jointsSvg}
      </svg>`,
    };
  }

  // 7. نقشه ۲بعدی ورق گاست مهاربند (مقطع وایتمور ۳۰ درجه + خط مفصل ۲t + جوش)
  function drawGussetPlate(g) {
    return `<svg viewBox="0 0 620 290">
      ${_gridPattern('gGus', 28)}
      <rect width="620" height="290" fill="url(#gGus)"/>
      <!-- ستون عمودی و تیر افقی گوشه قاب -->
      <rect x="40" y="20" width="75" height="250" fill="#475569" fill-opacity="0.7" stroke="#94a3b8" stroke-width="2"/>
      <rect x="115" y="210" width="465" height="58" fill="#1e3a5f" fill-opacity="0.65" stroke="#38bdf8" stroke-width="2"/>
      <text x="77" y="145" text-anchor="middle" fill="var(--text)" font-size="12" font-weight="700" font-family="Consolas" transform="rotate(-90 77 145)">COLUMN</text>
      <text x="480" y="244" text-anchor="middle" fill="#38bdf8" font-size="12" font-weight="700" font-family="Consolas">BEAM</text>

      <!-- ورق گاست (پلی‌گون گوشه) -->
      <polygon points="115,210 345,210 345,148 228,58 115,58" fill="#f97316" fill-opacity="0.34" stroke="#f97316" stroke-width="2.5"/>
      <!-- خط مفصل خمشی آزاد 2t -->
      <line x1="158" y1="196" x2="255" y2="99" stroke="#eab308" stroke-width="2.5" stroke-dasharray="7,5"/>
      <line x1="184" y1="205" x2="279" y2="110" stroke="#eab308" stroke-width="1.5" stroke-dasharray="4,4"/>

      <!-- مهاربند قطری + ۴ خط جوش قرمز -->
      <polygon points="212,174 445,22 496,62 263,214" fill="#38bdf8" fill-opacity="0.75" stroke="#0284c7" stroke-width="2"/>
      <line x1="212" y1="174" x2="328" y2="98" stroke="#ef4444" stroke-width="5"/>
      <line x1="263" y1="214" x2="379" y2="138" stroke="#ef4444" stroke-width="5"/>

      <!-- خطوط پخش ۳۰ درجه وایتمور -->
      <line x1="328" y1="98" x2="180" y2="122" stroke="#10b981" stroke-width="1.5" stroke-dasharray="5,4"/>
      <line x1="379" y1="138" x2="245" y2="210" stroke="#10b981" stroke-width="1.5" stroke-dasharray="5,4"/>

      <!-- لیدرها و اندازه‌گذاری -->
      ${_leader(295, 118, 355, 45, 420, `Weld: ${g.weld_lines}x L=${g.weld_length_mm}mm (aw=${g.weld_aw_mm}mm)`, 11, '#ef4444')}
      ${_leader(165, 115, 225, 25, 295, `Gusset PL t=${g.gusset_thickness_mm}mm (${g.gusset_length_approx_mm}×${g.gusset_width_approx_mm})`, 11, '#f97316')}
      ${_leader(200, 155, 430, 155, 460, `2t Hinge Clearance = ${g.hinge_clearance_2t_mm} mm`, 11, '#eab308')}
      ${_leader(235, 185, 430, 185, 460, `Whitmore bw = ${g.whitmore_width_mm} mm | Tu=${g.t_demand_kN} kN`, 11, '#10b981')}
    </svg>`;
  }

  // 8. نقشه ۲بعدی تیر پیوند مهاربند واگرا (EBF Link) و سخت‌کننده‌ها
  function drawEBFLink(d, req) {
    const eMm = Math.round((d.link_length_e_m || 1.1) * 1000);
    const sMm = d.inter_stiffener_spacing_mm || 250;
    const x0 = 100, x1 = 520, yTop = 65, yBot = 150, wLink = x1 - x0;
    let stiffs = '';
    // سخت‌کننده‌های انتهایی دوطرفه
    stiffs += `<rect x="${x0}" y="${yTop + 8}" width="10" height="${yBot - yTop - 16}" fill="#f97316" stroke="#fff" stroke-width="1.2"/>`;
    stiffs += `<rect x="${x1 - 10}" y="${yTop + 8}" width="10" height="${yBot - yTop - 16}" fill="#f97316" stroke="#fff" stroke-width="1.2"/>`;
    // سخت‌کننده‌های میانی
    if (d.inter_stiffener_needed && sMm > 0 && eMm > sMm) {
      const nSp = Math.max(2, Math.min(10, Math.ceil(eMm / sMm)));
      for (let i = 1; i < nSp; i++) {
        const sx = x0 + (wLink * i) / nSp;
        stiffs += `<rect x="${(sx - 4).toFixed(1)}" y="${yTop + 8}" width="8" height="${yBot - yTop - 16}" fill="#eab308" stroke="#0f172a" stroke-width="1"/>`;
      }
    }
    return `<svg viewBox="0 0 620 205">
      ${_gridPattern('gEbf', 25)}
      <rect width="620" height="205" fill="url(#gEbf)"/>
      <!-- تیر پیوند + مهاربندهای دو طرف -->
      <line x1="25" y1="195" x2="${x0 + 5}" y2="${yBot}" stroke="#64748b" stroke-width="10"/>
      <line x1="595" y1="195" x2="${x1 - 5}" y2="${yBot}" stroke="#64748b" stroke-width="10"/>
      <rect x="45" y="${yTop}" width="530" height="${yBot - yTop}" fill="#1e3a5f" fill-opacity="0.55" stroke="#38bdf8" stroke-width="2"/>
      <rect x="45" y="${yTop}" width="530" height="9" fill="#38bdf8"/>
      <rect x="45" y="${yBot - 9}" width="530" height="9" fill="#38bdf8"/>
      ${stiffs}
      ${_dimH(x0, x1, yTop - 22, `Link Length e = ${eMm} mm (${d.link_class}, ρ=${d.rho_e})`, 11.5, '#ef4444')}
      <text x="310" y="182" text-anchor="middle" fill="#eab308" font-size="11" font-weight="700" font-family="Consolas">End Stiff: 2×(${d.end_stiffener_width_mm}×${d.end_stiffener_thickness_mm}) | Inter Stiff: ${d.inter_stiffener_needed ? `${d.inter_stiffener_sides}×(${d.inter_stiffener_width_mm}×${d.inter_stiffener_thickness_mm}) @ s≤${sMm}mm` : 'None'} | aw=${d.stiffener_weld_mm}mm</text>
      <text x="310" y="198" text-anchor="middle" fill="#10b981" font-size="10.5" font-weight="700" font-family="Consolas">Capacity Forces -> Vu_out = ${d.vu_outside_brace_beam_kN} kN | Mu_end = ${d.mu_outside_end_kNm} kN·m</text>
    </svg>`;
  }


  function drawBeamBracing(it) {
    const okCol = it.is_ok ? '#10b981' : '#ef4444';
    const positions = it.brace_positions_m || [];
    const L = Math.max(1, it.span_L_m || 6);
    const xL = 365, xR = 655, wSpan = xR - xL;
    let ptsSvg = '';
    for (const sm of (it.secondary_brace_positions_m || [])) {
      const sx = xL + (sm / L) * wSpan;
      ptsSvg += `<line x1="${sx.toFixed(1)}" y1="104" x2="${sx.toFixed(1)}" y2="172" stroke="#10b981" stroke-width="2" stroke-dasharray="3,2"/>
        <rect x="${(sx - 4).toFixed(1)}" y="110" width="8" height="8" fill="#10b981"/><text x="${sx.toFixed(1)}" y="190" text-anchor="middle" fill="#10b981" font-size="8.5" font-family="Consolas">${sm}m</text>`;
    }
    for (const pm of positions) {
      const px = xL + (pm / L) * wSpan;
      ptsSvg += `<line x1="${px.toFixed(1)}" y1="100" x2="${px.toFixed(1)}" y2="178" stroke="#f97316" stroke-width="2.5" stroke-dasharray="5,3"/>
        <circle cx="${px.toFixed(1)}" cy="166" r="5" fill="#f97316" stroke="#fff" stroke-width="1.2"/><text x="${px.toFixed(1)}" y="188" text-anchor="middle" fill="#f97316" font-size="9" font-weight="800" font-family="Consolas">${pm}m</text>`;
    }
    return `<svg viewBox="0 0 690 285">
      ${_gridPattern('gFb', 26)}
      <rect width="690" height="285" fill="url(#gFb)"/>
      <text x="165" y="20" text-anchor="middle" fill="var(--text)" font-size="11.5" font-weight="800" font-family="Consolas">Cross-Section Detail (${it.beam_section})</text>
      <rect x="28" y="42" width="285" height="36" fill="#64748b" fill-opacity="0.32" stroke="#94a3b8" stroke-width="1.6"/>
      <text x="170" y="63" text-anchor="middle" fill="var(--muted)" font-size="10" font-family="Consolas">Concrete Slab / Composite Deck (Top Braced)</text>
      <rect x="65" y="78" width="84" height="11" fill="#38bdf8" stroke="#0284c7"/>
      <rect x="65" y="205" width="84" height="11" fill="#38bdf8" stroke="#0284c7"/>
      <rect x="102" y="89" width="10" height="116" fill="#38bdf8" stroke="#0284c7"/>
      ${it.stiffener_needed ? `<rect x="70" y="90" width="32" height="114" fill="#f97316" fill-opacity="0.45" stroke="#f97316" stroke-width="1.4"/><rect x="112" y="90" width="32" height="114" fill="#f97316" fill-opacity="0.45" stroke="#f97316" stroke-width="1.4"/>` : ''}
      ${it.bracing_type === 'NODAL_TORSIONAL' && it.n_braces > 0 ? `
        <rect x="218" y="78" width="56" height="8" fill="#eab308" stroke="#fff" stroke-width="1"/>
        <line x1="232" y1="78" x2="232" y2="54" stroke="#f8fafc" stroke-width="2.5"/><circle cx="232" cy="54" r="3" fill="#f8fafc"/>
        <line x1="260" y1="78" x2="260" y2="54" stroke="#f8fafc" stroke-width="2.5"/><circle cx="260" cy="54" r="3" fill="#f8fafc"/>
        <line x1="138" y1="205" x2="246" y2="86" stroke="#38bdf8" stroke-width="8" stroke-linecap="round"/>
        <line x1="138" y1="205" x2="160" y2="181" stroke="#ef4444" stroke-width="4"/>
        <line x1="224" y1="110" x2="246" y2="86" stroke="#ef4444" stroke-width="4"/>
        <text x="212" y="168" fill="#38bdf8" font-size="10.5" font-weight="800" font-family="Consolas">${it.selected_profile}</text>
        <text x="212" y="183" fill="#f59e0b" font-size="9.5" font-weight="700" font-family="Consolas">Pu=${it.pu_axial_kN} kN (θ=${it.brace_angle_deg}°)</text>
        <text x="212" y="197" fill="#ef4444" font-size="9.2" font-family="Consolas">Weld: aw=${it.weld_aw_mm}, L=${it.weld_length_sel_mm}mm</text>
        <text x="165" y="246" text-anchor="middle" fill="#eab308" font-size="10" font-weight="700" font-family="Consolas">Embed: PL${it.embed_plate_l_mm}×${it.embed_plate_w_mm}×${it.embed_plate_t_mm} | ${it.stud_count}×Ø${it.stud_diam_mm} (Vu=${it.stud_vu_kN}, Tu=${it.stud_tu_kN}kN)</text>
      ` : `<text x="170" y="248" text-anchor="middle" fill="${okCol}" font-size="10.5" font-weight="700" font-family="Consolas">${it.n_braces > 0 ? `${it.bracing_type}: ${it.selected_profile} | Pbr=${it.pbr_horiz_kN} kN` : 'تیر بدون نیاز به مهار میانی (L ≤ Lb,max)'}</text>`}
      ${it.stiffener_needed ? `<text x="165" y="264" text-anchor="middle" fill="#fb923c" font-size="10" font-weight="700" font-family="Consolas">Web Stiffener: 2×(${it.stiffener_width_each_mm}×${it.stiffener_thickness_mm}mm) | bs=${it.stiffener_bs_total_mm}mm</text>` : ''}
      <line x1="335" y1="16" x2="335" y2="270" stroke="var(--border)" stroke-dasharray="4,4"/>
      <text x="510" y="20" text-anchor="middle" fill="var(--text)" font-size="11.5" font-weight="800" font-family="Consolas">Beam Elevation & Brace Spacing (${it.ductility})</text>
      <rect x="${xL - 16}" y="82" width="16" height="118" fill="#475569" stroke="#94a3b8"/>
      <rect x="${xR}" y="82" width="16" height="118" fill="#475569" stroke="#94a3b8"/>
      <rect x="${xL}" y="114" width="${wSpan}" height="52" fill="#1e3a5f" fill-opacity="0.6" stroke="#38bdf8" stroke-width="1.8"/>
      <rect x="${xL}" y="114" width="${wSpan}" height="7" fill="#38bdf8"/>
      <rect x="${xL}" y="159" width="${wSpan}" height="7" fill="#38bdf8"/>
      ${ptsSvg}
      ${_dimH(xL, xR, 92, `Span L = ${it.span_L_m} m`, 10.5, '#38bdf8')}
      <text x="510" y="210" text-anchor="middle" fill="${okCol}" font-size="11" font-weight="800" font-family="Consolas">Lb,actual = ${it.actual_lb_m} m  ${it.actual_lb_m <= it.lb_max_m + 1e-3 ? '≤' : '>'}  Lb,max = ${it.lb_max_m} m  (n = ${it.n_braces})</text>
      <text x="510" y="232" text-anchor="middle" fill="var(--muted)" font-size="10" font-family="Consolas">Mr = ${it.mr_kNm} kN·m | Mbr = ${it.mbr_kNm} kN·m | βbr = ${it.beta_br_req_kNm_rad} / ${it.beta_br_prov_kNm_rad}</text>
      <text x="510" y="252" text-anchor="middle" fill="var(--text)" font-size="10" font-family="Consolas">Max DCR = ${it.max_dcr}  |  Status: ${it.is_ok ? 'PASS (OK)' : 'CHECK (NG)'}</text>
    </svg>`;
  }

  return { drawSection, drawConnection, drawSCWB, drawPanelZone, drawCutMap, drawFloorPlan, drawGussetPlate, drawEBFLink, drawBeamBracing };
})();