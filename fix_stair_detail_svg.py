# -*- coding: utf-8 -*-
"""
fix_stair_detail_svg.py
اصلاح کامل هندسه بردار عمود، اتصال گوشه Z-شکل، Auto-Fit و مشکل RTL متن‌ها در ui_web/assets/stair_ui.js
"""

from __future__ import annotations

import re
from pathlib import Path


NEW_DETAIL_SVG_FN = r'''  // رسم مهندسی و تراز نیمرخ لایه‌های پله (بردار عمود دقیق + Auto-Fit + شماره‌گذاری دایره‌ای مطابق جدول)
  function _drawDetailSectionSvg(arch, ld) {
    const idxMap = new Map();
    st.layers.forEach((l, i) => idxMap.set(l.id, i + 1));
    const active = st.layers.filter((l) => l.enabled);
    const has = (k) => active.find((l) => l.kind === k);
    const lTread = has('TREAD_STONE');
    const lRiser = has('RISER_STONE');
    const lInfill = has('STEP_INFILL');
    const lSlab = active.find((l) => l.kind === 'SLOPED_LAYER');
    const lRib = has('DECK_RIB');
    const lCeil = active.find((l) => l.kind === 'FLAT_AREA' && l.area_load_kg_m2 >= 20);
    const isLight = (ld.deck_system === 'LIGHT_STEEL');
    const isJack = (ld.deck_system === 'JACK_ARCH');

    const W_VB = 480, H_VB = 265;
    const deg = Math.max(24, Math.min(42, Number(arch.slope_angle_deg) || 33));
    const th = deg * Math.PI / 180;
    const c = Math.cos(th), s = Math.sin(th);

    // بردار یکه رمپ (پایین-چپ به بالا-راست) و بردار عمود دقیق ۹۰ درجه به سمت زیر دال (Y در SVG رو به پایین است)
    const ux = c, uy = -s;
    const nx = s, ny = c;

    const stepW = 60;
    const stepH = stepW * Math.tan(th);
    const slabT = isLight ? 7 : Math.max(13, Math.min(26, (lSlab ? lSlab.thickness_cm : 10) * 1.85));
    const ribT = lRib ? Math.max(8, Math.min(14, lRib.thickness_cm * 1.25)) : 0;
    const strH = 26;
    const flgT = 4.2;
    const ceilOff = lCeil ? 9 : 0;
    const totPerp = slabT + ribT + strH + ceilOff;

    const pBot = [-16 * ux, -16 * uy];
    const pTop = [3 * stepW, -3 * stepH];
    const pLand = [pTop[0] + 64, pTop[1]];
    const off = (pt, d) => [pt[0] + nx * d, pt[1] + ny * d];

    // محاسبه Bounding Box واقعی کل المان‌ها برای وسط‌چینی ۱۰۰٪ داخل کادر بدون بیرون‌زدگی
    const allPts = [pBot, pTop, pLand, off(pBot, totPerp), off(pTop, totPerp), [pLand[0], pLand[1] + totPerp / c]];
    for (let i = 0; i < 3; i++) {
      const sx = i * stepW, sy = -i * stepH;
      allPts.push([sx - 12, sy - stepH - 12], [sx + stepW, sy - stepH - 12], [sx, sy]);
    }
    const minX = Math.min(...allPts.map((p) => p[0]));
    const maxX = Math.max(...allPts.map((p) => p[0]));
    const minY = Math.min(...allPts.map((p) => p[1]));
    const maxY = Math.max(...allPts.map((p) => p[1]));

    const availW = W_VB - 110;
    const availH = H_VB - 64;
    const sc = Math.min(1.05, availW / Math.max(1, maxX - minX), availH / Math.max(1, maxY - minY));
    const tx = W_VB * 0.49 - 0.5 * (minX + maxX) * sc;
    const ty = 22 + availH * 0.50 - 0.5 * (minY + maxY) * sc;
    const P = (pt) => [pt[0] * sc + tx, pt[1] * sc + ty];
    const fmt = (arr) => arr.map((q) => `${q[0].toFixed(1)},${q[1].toFixed(1)}`).join(' ');

    let body = '';

    // ۱) دال بتن / طاق ضربی (در امتداد رمپ + پاگرد افقی بالا با اتصال گوشه تراز)
    const dVert = slabT / c;
    const pCornerBot = [pTop[0] + slabT * Math.tan(th / 2), pTop[1] + dVert];
    const slabPoly = [P(pBot), P(pTop), P(pLand), P([pLand[0], pLand[1] + dVert]), P(pCornerBot), P(off(pBot, slabT))];
    const slabFill = isLight ? 'rgba(148,163,184,0.45)' : (isJack ? 'rgba(217,119,6,0.36)' : 'rgba(56,189,248,0.26)');
    const slabStroke = isLight ? '#cbd5e1' : (isJack ? '#f59e0b' : '#38bdf8');
    body += `<polygon points="${fmt(slabPoly)}" fill="${slabFill}" stroke="${slabStroke}" stroke-width="1.8" stroke-linejoin="round"/>`;

    // ۲) ورق گالوانیزه موج‌دار عرشه فولادی (کاملاً موازی و چسبیده به زیر دال بتن)
    if (lRib) {
      const nW = 8;
      let dPath = '';
      for (let i = 0; i < nW; i++) {
        const lerpR = (t, dp) => P([pBot[0] + (pTop[0] - pBot[0]) * t + nx * dp, pBot[1] + (pTop[1] - pBot[1]) * t + ny * dp]);
        const q0 = lerpR(i / nW, slabT);
        const q1 = lerpR((i + 0.30) / nW, slabT + ribT);
        const q2 = lerpR((i + 0.70) / nW, slabT + ribT);
        const q3 = lerpR((i + 1.0) / nW, slabT);
        dPath += (i === 0 ? `M ${q0[0].toFixed(1)} ${q0[1].toFixed(1)}` : '') + ` L ${q1[0].toFixed(1)} ${q1[1].toFixed(1)} L ${q2[0].toFixed(1)} ${q2[1].toFixed(1)} L ${q3[0].toFixed(1)} ${q3[1].toFixed(1)}`;
      }
      body += `<path d="${dPath}" fill="rgba(14,165,233,0.18)" stroke="#ef4444" stroke-width="2" stroke-linejoin="round"/>`;
    }

    // ۳) پروفیل فولادی شمشیری IPE (جان + بال بالا و پایین با گوشه شکستگی Z)
    const dStr0 = slabT + ribT;
    const dStr1 = dStr0 + strH;
    const stTopL = off(pBot, dStr0), stBotL = off(pBot, dStr1), stBotR = off(pTop, dStr1);
    const landStrTopY = pTop[1] + dStr0 / c;
    const landStrBotY = pTop[1] + dStr1 / c;
    const kinkTop = [pTop[0] + dStr0 * Math.tan(th / 2), landStrTopY];
    const kinkBot = [pTop[0] + dStr1 * Math.tan(th / 2), landStrBotY];

    const webPoly = [P(stTopL), P(kinkTop), P([pLand[0], landStrTopY]), P([pLand[0], landStrBotY]), P(kinkBot), P(stBotL)];
    body += `<polygon points="${fmt(webPoly)}" fill="rgba(30,58,138,0.52)" stroke="#60a5fa" stroke-width="1.6" stroke-linejoin="round"/>`;
    body += `<polygon points="${fmt([P(stTopL), P(kinkTop), P(off(kinkTop, flgT)), P(off(stTopL, flgT))])}" fill="#3b82f6" opacity="0.88"/>`;
    body += `<polygon points="${fmt([P(off(stBotL, -flgT)), P(off(kinkBot, -flgT)), P(kinkBot), P(stBotL)])}" fill="#3b82f6" opacity="0.88"/>`;

    const mStr = P([0.5 * (stTopL[0] + stBotR[0]), 0.5 * (stTopL[1] + stBotR[1])]);
    body += `<text x="${mStr[0].toFixed(1)}" y="${(mStr[1] + 3).toFixed(1)}" text-anchor="middle" fill="#f8fafc" font-size="9.5" font-weight="800" font-family="Consolas" transform="rotate(${(-deg).toFixed(1)} ${mStr[0].toFixed(1)} ${mStr[1].toFixed(1)})">${ld.stringer_profile_assumed}</text>`;

    // ۴) سقف کاذب زیر شمشیری
    if (lCeil) {
      const cA = P(off(pBot, dStr1 + 7)), cB = P(off(kinkBot, 7)), cC = P([pLand[0], landStrBotY + 7]);
      body += `<polyline points="${fmt([cA, cB, cC])}" fill="none" stroke="#a855f7" stroke-width="2.6" stroke-dasharray="6,3"/>`;
    }

    // ۵) مثلث‌های پرکننده پله + سنگ پیشانی + سنگ کف + سنگ پاگرد
    const tSt = lTread ? Math.max(4.5, Math.min(9.5, lTread.thickness_cm * 2.1)) : 0;
    const tRs = lRiser ? Math.max(3.2, Math.min(6.5, lRiser.thickness_cm * 2.1)) : 0;
    for (let i = 0; i < 3; i++) {
      const sx = i * stepW, sy = -i * stepH;
      if (lInfill) {
        body += `<polygon points="${fmt([P([sx, sy]), P([sx, sy - stepH]), P([sx + stepW, sy - stepH])])}" fill="rgba(251,146,60,0.34)" stroke="#fb923c" stroke-width="1.2"/>`;
      }
      if (lRiser) {
        body += `<polygon points="${fmt([P([sx - tRs, sy - stepH]), P([sx, sy - stepH]), P([sx, sy]), P([sx - tRs, sy])])}" fill="#f59e0b" stroke="#78350f" stroke-width="0.8"/>`;
      }
      if (lTread) {
        const nos = 5.5;
        body += `<polygon points="${fmt([P([sx - tRs - nos, sy - stepH - tSt]), P([sx + stepW, sy - stepH - tSt]), P([sx + stepW, sy - stepH]), P([sx - tRs - nos, sy - stepH])])}" fill="#eab308" stroke="#713f12" stroke-width="0.9"/>`;
      }
    }
    if (lTread) {
      body += `<polygon points="${fmt([P([pTop[0], pTop[1] - tSt]), P([pLand[0], pLand[1] - tSt]), P(pLand), P(pTop)])}" fill="#eab308" stroke="#713f12" stroke-width="0.9"/>`;
    }

    // ۶) شماره‌های دایره‌ای مهندسی با خط راهنما (منطبق با ستون # جدول لایه‌ها)
    const addCallout = (num, targetPt, badgePt, col) => {
      if (!num) return '';
      const tp = P(targetPt), bp = P(badgePt);
      return `<line x1="${tp[0].toFixed(1)}" y1="${tp[1].toFixed(1)}" x2="${bp[0].toFixed(1)}" y2="${bp[1].toFixed(1)}" stroke="${col}" stroke-width="1.2" stroke-dasharray="3,2"/>
              <circle cx="${tp[0].toFixed(1)}" cy="${tp[1].toFixed(1)}" r="2.6" fill="${col}"/>
              <circle cx="${bp[0].toFixed(1)}" cy="${bp[1].toFixed(1)}" r="8.5" fill="#0f172a" stroke="${col}" stroke-width="1.7"/>
              <text x="${bp[0].toFixed(1)}" y="${(bp[1] + 3.2).toFixed(1)}" text-anchor="middle" fill="${col}" font-size="9.5" font-weight="800" font-family="Consolas">${num}</text>`;
    };

    if (lTread)  body += addCallout(idxMap.get(lTread.id),  [stepW * 1.4, -2 * stepH - tSt * 0.5], [stepW * 0.7, -2.9 * stepH - 12], '#eab308');
    if (lRiser)  body += addCallout(idxMap.get(lRiser.id),  [stepW - tRs * 0.5, -1.5 * stepH],     [stepW * 0.15, -2.0 * stepH - 16], '#f59e0b');
    if (lInfill) body += addCallout(idxMap.get(lInfill.id), [stepW * 0.35, -0.65 * stepH],         [-28, -1.05 * stepH], '#fb923c');
    if (lSlab)   body += addCallout(idxMap.get(lSlab.id),   [pLand[0] - 22, pLand[1] + dVert * 0.5], [pLand[0] + 24, pLand[1] + dVert * 0.5 - 6], '#38bdf8');
    if (lRib)    body += addCallout(idxMap.get(lRib.id),    off([2.2 * stepW, -2.2 * stepH], slabT + ribT * 0.6), off([2.4 * stepW, -2.4 * stepH], dStr1 + 26), '#ef4444');
    if (lCeil)   body += addCallout(idxMap.get(lCeil.id),   off([1.2 * stepW, -1.2 * stepH], dStr1 + 7), off([1.3 * stepW, -1.3 * stepH], dStr1 + 32), '#a855f7');

    // ۷) نوار مشخصات وسط‌چین پایین با dir="ltr" قطعی
    return `<svg dir="ltr" viewBox="0 0 ${W_VB} ${H_VB}" style="width:100%;height:100%;">
      <rect width="${W_VB}" height="${H_VB}" fill="var(--canvas-bg)"/>
      ${body}
      <rect x="14" y="${H_VB - 24}" width="${W_VB - 28}" height="20" rx="5" fill="rgba(15,23,42,0.72)" stroke="var(--border)" stroke-width="1"/>
      <text x="${W_VB / 2}" y="${H_VB - 11}" text-anchor="middle" fill="#10b981" font-size="10.2" font-weight="800" font-family="Consolas">θ = ${deg.toFixed(1)}°  |  1/cosθ = ${arch.inv_cos_theta}  |  h×b = ${arch.riser_h_cm}×${arch.tread_b_cm} cm  |  D_ramp = ${ld.ramp_dead_total_kg_m2} kg/m²</text>
    </svg>`;
  }'''


def main() -> None:
    p = Path("ui_web/assets/stair_ui.js")
    if not p.exists():
        print("فایل ui_web/assets/stair_ui.js یافت نشد.")
        return

    orig = p.read_text(encoding="utf-8")
    text = orig

    # ۱) جایگزینی تابع _drawDetailSectionSvg با نسخه مهندسی جدید
    pat = re.compile(
        r"(?:  // رسم [^\n]*\n)?  function _drawDetailSectionSvg\([\s\S]*?(?=\n  function _drawEtabsTributarySvg\()",
        re.MULTILINE,
    )
    if pat.search(text):
        text = pat.sub(lambda _: NEW_DETAIL_SVG_FN + "\n", text, count=1)

    # ۲) افزودن dir="ltr" به تمام تگ‌های <svg viewBox= در فایل تا تداخل RTL با text-anchor کامل حذف شود
    text = text.replace("<svg viewBox=", '<svg dir="ltr" viewBox=')

    if text == orig:
        print("[OK  ] قبلاً اصلاح شده است.")
        return

    bak = p.with_suffix(".js.svgfix.bak")
    if not bak.exists():
        bak.write_text(orig, encoding="utf-8")
    p.write_text(text, encoding="utf-8")
    print("[DONE] ui_web/assets/stair_ui.js با موفقیت اصلاح شد (بردار عمود دقیق + گوشه Z + Auto-Fit + dir=ltr).")


if __name__ == "__main__":
    main()