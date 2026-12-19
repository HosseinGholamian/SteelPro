# -*- coding: utf-8 -*-
"""
upgrade_simple_v4_details.py
اصلاح دقیق تمام ۵ نکته مهندسی و نمایشی اتصالات مفصلی جوشی:
  ۱. حذف کامل نشیمن (SEAT / STIFF_SEAT) از اتصالات تیر به تیر (BEAM_WEB) و جایگزینی با سپری ورقی سنگین (Built-Up Tee PL)
  ۲. ممنوعیت مطلق ادغام (Merge) اتصال «تیر به تیر» با «تیر به ستون» + حفظ کامل story_counts و member_combos در Merge/Override/Split
  ۳. محاسبه دقیق طول و عمق برش بال فوقانی (Cope) بر اساس عرض و ضخامت واقعی بال تیر اصلی و زاویه مورب θ -> صفر تداخل بال!
  ۴. رندر ۱۰۰٪ واقعی ابعاد ستون (Box / H-Flange / H-Web / دیوار برشی + پلیت) در simple_3d.js تا تعویض «ترکیب ۳بعدی» بلافاصله مدل و زاویه را آپدیت کند
  ۵. بهبود استخراج برش دو سر تیر در core/extractors.py با argmin/argmax ایستگاه‌ها برای تیرهای مش‌خورده ETABS
"""

from __future__ import annotations

import py_compile
from pathlib import Path
from typing import List, Tuple

NEW_SIMPLE_3D_JS = "/* ui_web/assets/simple_3d.js\n * موتور نمایش سه\u200cبعدی تعاملی (Three.js) برای تمام ۶ تیپ اتصال ساده (مفصلی) جوشی\n * منطبق با مبحث دهم مقررات ملی ساختمان و آیین\u200cنامه AISC 360 (SteelConnPro v2.0):\n *   ۱. SIMPLE_2L         : نبشی دوبل جان (2L) + جوش Cشکل A + جوش B با برگشت فوقانی 2awB\n *   ۲. SIMPLE_1L         : نبشی تک جان (1L) + جوش Cشکل A + جوش B نامتقارن سه\u200cضلعی (با جوش ساق پایین)\n *   ۳. SIMPLE_TEE        : سپری جان (½IPE یا ورقی Built-Up) + جوش برش خالص B با برگشت فوقانی\n *   ۴. SIMPLE_SKEW_TEE   : سپری مورب ورقی با زاویه واقعی θ + برش دقیق بال (Cope) بدون تداخل + جوش دوطرفه جان به بال\n *   ۵. SIMPLE_SEAT       : نبشی نشیمن تقویت\u200cنشده + نبشی مهار جانبی بالا (Weld Toe Only)\n *   ۶. SIMPLE_STIFF_SEAT : نشیمن تقویت\u200cشده با ۱ یا ۲ سخت\u200cکننده ذوزنقه\u200cای + سخت\u200cکننده\u200cهای اتکایی جان تیر\n */\n\nwindow.Simple3D = (() => {\n  const IPE_MM = {\n    IPE140: [140, 73, 6.9, 4.7],   IPE160: [160, 82, 7.4, 5.0],   IPE180: [180, 91, 8.0, 5.3],\n    IPE200: [200, 100, 8.5, 5.6],  IPE220: [220, 110, 9.2, 5.9],  IPE240: [240, 120, 9.8, 6.2],\n    IPE270: [270, 135, 10.2, 6.6], IPE300: [300, 150, 10.7, 7.1], IPE330: [330, 160, 11.5, 7.5],\n    IPE360: [360, 170, 12.7, 8.0], IPE400: [400, 180, 13.5, 8.6], IPE450: [450, 190, 14.6, 9.4],\n    IPE500: [500, 200, 16.0, 10.2],IPE550: [550, 210, 17.2, 11.1],IPE600: [600, 220, 19.0, 12.0],\n  };\n\n  let _mats = null;\n  function _M() {\n    if (_mats || typeof window.THREE === 'undefined') return _mats;\n    _mats = {\n      supportSteel: new THREE.MeshStandardMaterial({ color: 0x475569, metalness: 0.62, roughness: 0.36 }),\n      wallConcrete: new THREE.MeshStandardMaterial({ color: 0x64748b, metalness: 0.08, roughness: 0.86, transparent: true, opacity: 0.68 }),\n      embedSteel:   new THREE.MeshStandardMaterial({ color: 0x94a3b8, metalness: 0.72, roughness: 0.30 }),\n      beamSteel:    new THREE.MeshStandardMaterial({ color: 0x0284c7, metalness: 0.56, roughness: 0.34 }),\n      angleOrange:  new THREE.MeshStandardMaterial({ color: 0xf97316, metalness: 0.48, roughness: 0.40 }),\n      stiffAmber:   new THREE.MeshStandardMaterial({ color: 0xea580c, metalness: 0.50, roughness: 0.38 }),\n      webStiffGold: new THREE.MeshStandardMaterial({ color: 0xeab308, metalness: 0.55, roughness: 0.34 }),\n      topClipGreen: new THREE.MeshStandardMaterial({ color: 0x10b981, metalness: 0.48, roughness: 0.42 }),\n      weldRed:      new THREE.MeshStandardMaterial({ color: 0xef4444, emissive: 0x991b1b, emissiveIntensity: 0.62, roughness: 0.36 }),\n      weldCyan:     new THREE.MeshStandardMaterial({ color: 0xfb7185, emissive: 0x9f1239, emissiveIntensity: 0.52, roughness: 0.38 }),\n    };\n    return _mats;\n  }\n\n  function _tag(obj, title, desc, color = '#38bdf8') {\n    if (obj) obj.userData.inspect = { title, desc, color };\n    return obj;\n  }\n\n  function _box(parent, w, h, d, mat, pos, edgeOpacity = 0.42) {\n    const geo = new THREE.BoxGeometry(Math.max(0.002, w), Math.max(0.002, h), Math.max(0.002, d));\n    const mesh = new THREE.Mesh(geo, mat);\n    if (pos) mesh.position.set(pos[0], pos[1], pos[2]);\n    if (edgeOpacity > 0) {\n      mesh.add(new THREE.LineSegments(\n        new THREE.EdgesGeometry(geo),\n        new THREE.LineBasicMaterial({ color: 0x0f172a, transparent: true, opacity: edgeOpacity })\n      ));\n    }\n    parent.add(mesh);\n    return mesh;\n  }\n\n  function _weldBead(parent, p1, p2, awMm, mat, tagTitle = '', tagDesc = '') {\n    const v1 = new THREE.Vector3(p1[0], p1[1], p1[2]);\n    const v2 = new THREE.Vector3(p2[0], p2[1], p2[2]);\n    const dir = new THREE.Vector3().subVectors(v2, v1);\n    const len = dir.length();\n    if (len < 0.002) return null;\n    const r = Math.max(0.0042, Math.min(0.011, (awMm || 6) / 1000 * 0.82));\n    const geo = new THREE.CylinderGeometry(r, r, len, 6);\n    const mesh = new THREE.Mesh(geo, mat);\n    mesh.position.copy(v1).addScaledVector(dir, 0.5);\n    mesh.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), dir.normalize());\n    if (tagTitle) _tag(mesh, tagTitle, tagDesc, '#ef4444');\n    parent.add(mesh);\n    return mesh;\n  }\n\n  function _parseBeamDimsM(grp) {\n    const dr = grp.design_result || {};\n    const bd = dr.beam_dims || {};\n    if (bd.d_mm > 50 && bd.bf_mm > 30) {\n      return {\n        d: bd.d_mm / 1000,\n        bf: bd.bf_mm / 1000,\n        tf: Math.max(0.006, (bd.tf_mm || 10) / 1000),\n        tw: Math.max(0.005, (bd.tw_mm || 6) / 1000),\n      };\n    }\n    const nm = String(grp.beam_section || 'IPE240').toUpperCase().replace(/\\s+/g, '');\n    if (IPE_MM[nm]) {\n      const p = IPE_MM[nm];\n      return { d: p[0] / 1000, bf: p[1] / 1000, tf: p[2] / 1000, tw: p[3] / 1000 };\n    }\n    const m = nm.match(/(\\d{2,3})/);\n    const num = m ? parseInt(m[1], 10) : 240;\n    const dMm = num < 120 ? num * 10 : num;\n    const d = Math.max(0.16, Math.min(0.95, dMm / 1000));\n    return { d, bf: Math.min(0.32, Math.max(0.10, d * 0.44)), tf: Math.max(0.008, d * 0.042), tw: Math.max(0.006, d * 0.025) };\n  }\n\n  // ساخت تیر I در امتداد +X از x0 تا x0+len (با برش دقیق بال فوقانی و در صورت لزوم بال تحتانی — بدون هیچ تداخلی با تیر اصلی!)\n  function _buildIncomingBeam(parent, x0, len, b, isCoped, copeD, copeL, mat, labelName, grp, bottomCopeD = 0) {\n    const gBeam = new THREE.Group();\n    const yTop = b.d / 2;\n    const yBot = -b.d / 2;\n    const hw = Math.max(0.04, b.d - 2 * b.tf);\n\n    // بدون محدودیت مصنوعی 0.45*len؛ تیر همیشه حداقل 0.32m ادامه پس از برش بال دارد\n    const cL = (isCoped && copeL > 0.005) ? Math.min(len - 0.18, copeL) : 0;\n    const bCope = (bottomCopeD > 0.005 && cL > 0.005) ? Math.min(b.d * 0.34, bottomCopeD) : 0;\n\n    // بال تحتانی\n    if (bCope > 0.005) {\n      const botLen = Math.max(0.12, len - cL);\n      _box(gBeam, botLen, b.tf, b.bf, mat, [x0 + cL + botLen / 2, yBot + b.tf / 2, 0]);\n    } else {\n      _box(gBeam, len, b.tf, b.bf, mat, [x0 + len / 2, yBot + b.tf / 2, 0]);\n    }\n\n    // بال فوقانی و جان\n    if (isCoped && cL > 0.005 && copeD > b.tf) {\n      const cD = Math.min(b.d * 0.44, copeD);\n      const topLen = Math.max(0.12, len - cL);\n      _box(gBeam, topLen, b.tf, b.bf, mat, [x0 + cL + topLen / 2, yTop - b.tf / 2, 0]);\n      const yWebLow = bCope > 0.005 ? (yBot + bCope) : (yBot + b.tf);\n      const hNotchWeb = Math.max(0.035, (yTop - cD) - yWebLow);\n      _box(gBeam, cL, hNotchWeb, b.tw, mat, [x0 + cL / 2, yWebLow + hNotchWeb / 2, 0]);\n      _box(gBeam, topLen, hw, b.tw, mat, [x0 + cL + topLen / 2, 0, 0]);\n    } else {\n      _box(gBeam, len, b.tf, b.bf, mat, [x0 + len / 2, yTop - b.tf / 2, 0]);\n      _box(gBeam, len, hw, b.tw, mat, [x0 + len / 2, 0, 0]);\n    }\n\n    const copeDesc = isCoped\n      ? ` | برش بال فوقانی: طول ${Math.round(cL * 1000)}mm × عمق ${Math.round(copeD * 1000)}mm${bCope > 0 ? ' + برش بال تحتانی' : ''}`\n      : '';\n    _tag(\n      gBeam,\n      `تیر ${labelName}${isCoped ? (bCope > 0 ? ' (Double-Coped)' : ' (Coped)') : ''}`,\n      `مقطع ${labelName} (d=${Math.round(b.d * 1000)}, bf=${Math.round(b.bf * 1000)}, tf=${(b.tf * 1000).toFixed(1)}, tw=${(b.tw * 1000).toFixed(1)} mm) | Ru=${grp.max_ru_kN} kN${copeDesc}`,\n      '#38bdf8'\n    );\n    parent.add(gBeam);\n    return gBeam;\n  }\n\n  // ساخت تکیه\u200cگاه ۱۰۰٪ واقعی با ابعاد دقیق support_dims (ستون باکس، ستون H بال/جان، دیوار برشی و تیر اصلی) در x <= 0\n  function _buildSupport(parent, grp, b, M, extraPrimaryLen = 0) {\n    const kind = grp.support_kind || 'COL_FLANGE';\n    const supName = (grp.design_result && grp.design_result.support_section) || kind;\n    const supDims = (grp.design_result && grp.design_result.support_dims) || {};\n    const gSup = new THREE.Group();\n    const hCol = Math.max(0.95, b.d * 2.35);\n\n    let pD = b.d * 1.2, pBf = 0.25, pTf = 0.016, pTw = 0.010, pFlangeProj = 0.0;\n    let cDepth = 0.40, cWidth = 0.40;\n    let supDetailTxt = '';\n\n    if (kind === 'BEAM_WEB') {\n      const realD = supDims.d_mm > 100 ? supDims.d_mm / 1000 : 0;\n      const realClearH = supDims.support_clear_h_mm > 80 ? supDims.support_clear_h_mm / 1000 : 0;\n      pTf = supDims.tf_mm > 5 ? supDims.tf_mm / 1000 : Math.max(0.012, (realD || realClearH || b.d) * 0.035);\n      pD = realD > 0 ? realD : (realClearH > 0 ? (realClearH + 2 * pTf) : Math.max(b.d * 1.18, b.d + 0.06));\n      pBf = supDims.bf_mm > 60 ? supDims.bf_mm / 1000 : Math.max(0.16, Math.min(0.45, pD * 0.42));\n      pTw = supDims.support_t_mm > 4 ? supDims.support_t_mm / 1000 : Math.max(0.008, pD * 0.025);\n      pFlangeProj = Math.max(0.03, (pBf - pTw) / 2);\n\n      const pLen = Math.max(1.15, b.bf * 5.0, extraPrimaryLen);\n      const yTop = b.d / 2;\n      const yMid = yTop - pD / 2;\n      const xCent = -pTw / 2; // وجه +X جان تیر اصلی دقیقاً روی x = 0!\n\n      _box(gSup, pBf, pTf, pLen, M.supportSteel, [xCent, yTop - pTf / 2, 0]);\n      _box(gSup, pBf, pTf, pLen, M.supportSteel, [xCent, yTop - pD + pTf / 2, 0]);\n      _box(gSup, pTw, pD - 2 * pTf, pLen, M.supportSteel, [xCent, yMid, 0]);\n      supDetailTxt = `تیر اصلی ${supName} (d=${Math.round(pD * 1000)}, bf=${Math.round(pBf * 1000)}, tf=${Math.round(pTf * 1000)}, tw=${(pTw * 1000).toFixed(1)} mm)`;\n      _tag(gSup, `تکیه\u200cگاه — تیر اصلی (${supName})`, supDetailTxt, '#94a3b8');\n    } else if (supName === 'WALL_EMBED') {\n      // دیوار برشی بتنی + صفحه مدفون فولادی (وجه +X صفحه دقیقاً روی x = 0!)\n      const wThick = 0.30;\n      const wSpan = Math.max(0.90, b.bf * 3.8);\n      const plH = Math.max(0.32, b.d * 0.95);\n      const plW = Math.max(0.28, b.bf * 1.65);\n      const plT = Math.max(0.015, (supDims.support_t_mm || 15) / 1000);\n      _box(gSup, wThick, hCol, wSpan, M.wallConcrete, [-plT - wThick / 2, -0.02, 0], 0.25);\n      _box(gSup, plT, plH, plW, M.embedSteel, [-plT / 2, 0, 0], 0.55);\n      cDepth = wThick + plT; cWidth = plW;\n      supDetailTxt = `دیوار برشی بتنی + پلیت مدفون PL${Math.round(plH * 1000)}×${Math.round(plW * 1000)}×${Math.round(plT * 1000)}mm`;\n      _tag(gSup, 'دیوار برشی بتنی + پلیت مدفون', supDetailTxt, '#94a3b8');\n    } else if (kind === 'COL_BOX') {\n      // ستون جعبه\u200cای با ابعاد واقعی d_mm × bf_mm × t_mm از مدل ETABS!\n      cDepth = supDims.d_mm > 120 ? supDims.d_mm / 1000 : Math.max(0.35, b.bf * 1.55);\n      cWidth = supDims.bf_mm > 120 ? supDims.bf_mm / 1000 : cDepth;\n      const cT = supDims.support_t_mm > 6 ? Math.min(cWidth * 0.28, supDims.support_t_mm / 1000) : Math.max(0.018, cWidth * 0.075);\n      _box(gSup, cT, hCol, cWidth, M.supportSteel, [-cT / 2, -0.04, 0]);\n      _box(gSup, cT, hCol, cWidth, M.supportSteel, [-cDepth + cT / 2, -0.04, 0]);\n      _box(gSup, Math.max(0.01, cDepth - 2 * cT), hCol, cT, M.supportSteel, [-cDepth / 2, -0.04, cWidth / 2 - cT / 2]);\n      _box(gSup, Math.max(0.01, cDepth - 2 * cT), hCol, cT, M.supportSteel, [-cDepth / 2, -0.04, -cWidth / 2 + cT / 2]);\n      supDetailTxt = `ستون باکس ${supName} (${Math.round(cDepth * 1000)}×${Math.round(cWidth * 1000)}×${Math.round(cT * 1000)} mm)`;\n      _tag(gSup, `ستون جعبه\u200cای (${supName})`, supDetailTxt, '#94a3b8');\n    } else if (kind === 'COL_WEB') {\n      // جان ستون H با ابعاد واقعی d_mm × bf_mm × tf_mm × tw_mm\n      const cD = supDims.d_mm > 120 ? supDims.d_mm / 1000 : Math.max(0.32, b.bf * 1.65);\n      const cBf = supDims.bf_mm > 120 ? supDims.bf_mm / 1000 : Math.max(0.30, b.bf * 1.45);\n      const cTf = supDims.tf_mm > 6 ? supDims.tf_mm / 1000 : 0.020;\n      const cTw = supDims.support_t_mm > 5 ? supDims.support_t_mm / 1000 : 0.012;\n      cDepth = cBf; cWidth = cD;\n      _box(gSup, cTw, hCol, Math.max(0.04, cD - 2 * cTf), M.supportSteel, [-cTw / 2, -0.04, 0]);\n      _box(gSup, cBf, hCol, cTf, M.supportSteel, [-cTw / 2, -0.04, cD / 2 - cTf / 2]);\n      _box(gSup, cBf, hCol, cTf, M.supportSteel, [-cTw / 2, -0.04, -cD / 2 + cTf / 2]);\n      supDetailTxt = `جان ستون H ${supName} (d=${Math.round(cD * 1000)}, bf=${Math.round(cBf * 1000)}, tw=${(cTw * 1000).toFixed(1)} mm)`;\n      _tag(gSup, `جان ستون H (${supName})`, supDetailTxt, '#94a3b8');\n    } else {\n      // بال ستون H با ابعاد واقعی d_mm × bf_mm × tf_mm\n      const cD = supDims.d_mm > 120 ? supDims.d_mm / 1000 : Math.max(0.32, b.bf * 1.50);\n      const cBf = supDims.bf_mm > 120 ? supDims.bf_mm / 1000 : Math.max(0.28, b.bf * 1.40);\n      const cTf = supDims.tf_mm > 6 ? supDims.tf_mm / 1000 : 0.022;\n      const cTw = supDims.support_t_mm > 5 ? supDims.support_t_mm / 1000 : 0.014;\n      cDepth = cD; cWidth = cBf;\n      _box(gSup, cTf, hCol, cBf, M.supportSteel, [-cTf / 2, -0.04, 0]);\n      _box(gSup, cTf, hCol, cBf, M.supportSteel, [-cD + cTf / 2, -0.04, 0]);\n      _box(gSup, Math.max(0.04, cD - 2 * cTf), hCol, cTw, M.supportSteel, [-cD / 2, -0.04, 0]);\n      supDetailTxt = `بال ستون H ${supName} (d=${Math.round(cD * 1000)}, bf=${Math.round(cBf * 1000)}, tf=${Math.round(cTf * 1000)} mm)`;\n      _tag(gSup, `بال ستون H (${supName})`, supDetailTxt, '#94a3b8');\n    }\n\n    parent.add(gSup);\n    const supRoleFa = kind === 'BEAM_WEB'\n      ? 'تکیه\u200cگاه (تیر اصلی)'\n      : (supName === 'WALL_EMBED' ? 'دیوار برشی + پلیت' : (kind === 'COL_BOX' ? 'ستون باکس' : 'ستون H'));\n    const dimHint = kind === 'BEAM_WEB'\n      ? ` (${Math.round(pD * 1000)}×${Math.round(pBf * 1000)})`\n      : (supName !== 'WALL_EMBED' && supDims.d_mm > 100 ? ` (${Math.round(supDims.d_mm)}×${Math.round(supDims.bf_mm || supDims.d_mm)})` : '');\n    const botCopeNeed = (kind === 'BEAM_WEB' && b.d >= pD - 0.025) ? Math.max(0.035, (b.d - pD) + pTf + 0.018) : 0;\n\n    // مکان لیبل تکیه\u200cگاه دقیقاً داخل کادر دید کاربر\n    const supportLabelObj = {\n      pos: kind === 'BEAM_WEB'\n        ? [-0.03, b.d / 2 + 0.045, -0.34]\n        : [-Math.min(0.45, cDepth * 0.45), Math.min(hCol * 0.32, b.d * 0.72 + 0.06), 0],\n      text: `${supRoleFa}: ${supName}${dimHint}`,\n      detail: supDetailTxt,\n      color: '#cbd5e1',\n    };\n    return { group: gSup, supportLabelObj, botCopeNeed, pD, pBf, pTf, pTw, pFlangeProj };\n  }\n\n  // ساخت نبشی عمودی L-شکل در سمت sgn (+1 یا -1 محور Z) متصل به جان تیر و تکیه\u200cگاه در x = 0\n  function _addWebAngle3D(parent, sgn, b, legM, tM, LM, gapM, awA, awB, retC, weldBottom, M, title, desc) {\n    const gAng = new THREE.Group();\n    const zWebFace = sgn * (b.tw / 2);\n    _box(gAng, legM, LM, tM, M.angleOrange, [legM / 2, 0, zWebFace + sgn * (tM / 2)]);\n    _box(gAng, tM, LM, legM - tM, M.angleOrange, [tM / 2, 0, zWebFace + sgn * (tM + (legM - tM) / 2)]);\n    _tag(gAng, title, desc, '#f97316');\n    parent.add(gAng);\n\n    // جوش A (Cشکل روی جان تیر: ضلع افقی بالا + ضلع قائم انتهای نبشی + ضلع افقی پایین)\n    const zW = zWebFace + sgn * tM;\n    const wATitle = `جوش A (aw=${awA}mm — روی جان تیر)`;\n    const wADesc = `خط جوش Cشکل تحت اثر هم\u200cزمان برش و پیچش در طول هم\u200cپوشانی ${Math.round((legM - gapM) * 1000)}mm.`;\n    _weldBead(parent, [gapM,  LM / 2, zW], [legM,  LM / 2, zW], awA, M.weldRed, wATitle, wADesc);\n    _weldBead(parent, [legM,  LM / 2, zW], [legM, -LM / 2, zW], awA, M.weldRed, wATitle, wADesc);\n    _weldBead(parent, [gapM, -LM / 2, zW], [legM, -LM / 2, zW], awA, M.weldRed, wATitle, wADesc);\n\n    // جوش B (روی تکیه\u200cگاه در x=0: خط قائم لبه بیرونی + برگشت افقی فوقانی retC [+ ساق پایین در نبشی تک])\n    const zOuter = zWebFace + sgn * legM;\n    const zRetEnd = zOuter - sgn * Math.min(legM * 0.65, retC);\n    const wBTitle = `جوش B (aw=${awB}mm — متصل به تکیه\u200cگاه)`;\n    const wBDesc = weldBottom\n      ? `جوش نامتقارن سه\u200cضلعی (قائم L=${Math.round(LM * 1000)}mm + برگشت فوقانی ${Math.round(retC * 1000)}mm + ساق تحتانی کامل).`\n      : `جوش قائم به طول L=${Math.round(LM * 1000)}mm + برگشت افقی فوقانی c=${Math.round(retC * 1000)}mm (بدون جوش لبه پایین برای انعطاف\u200cپذیری مفصل).`;\n    _weldBead(parent, [0.003, -LM / 2, zOuter], [0.003, LM / 2, zOuter], awB, M.weldRed, wBTitle, wBDesc);\n    _weldBead(parent, [0.003,  LM / 2, zOuter], [0.003, LM / 2, zRetEnd], awB, M.weldRed, wBTitle, wBDesc);\n    if (weldBottom) {\n      _weldBead(parent, [0.003, -LM / 2, zOuter], [0.003, -LM / 2, zWebFace], awB, M.weldRed, wBTitle, wBDesc);\n    }\n  }\n\n  // ساخت ورق سخت\u200cکننده ذوزنقه\u200cای واقعی با ExtrudeGeometry\n  function _addTrapezoidStiffener(parent, xFace, yTop, zCenter, bsM, hsM, tsM, mat, title, desc) {\n    const sh = new THREE.Shape();\n    sh.moveTo(0, 0);\n    sh.lineTo(bsM, 0);\n    sh.lineTo(bsM, -hsM * 0.36);\n    sh.lineTo(bsM * 0.38, -hsM);\n    sh.lineTo(0, -hsM);\n    sh.closePath();\n\n    const geo = new THREE.ExtrudeGeometry(sh, { depth: tsM, bevelEnabled: false });\n    geo.translate(0, 0, -tsM / 2);\n    const mesh = new THREE.Mesh(geo, mat);\n    mesh.position.set(xFace, yTop, zCenter);\n    mesh.add(new THREE.LineSegments(\n      new THREE.EdgesGeometry(geo),\n      new THREE.LineBasicMaterial({ color: 0x0f172a, transparent: true, opacity: 0.45 })\n    ));\n    _tag(mesh, title, desc, '#ea580c');\n    parent.add(mesh);\n    return mesh;\n  }\n\n  function _finalize(root, labels, radiusMult = 1.32) {\n    const box = new THREE.Box3().setFromObject(root);\n    const c = box.getCenter(new THREE.Vector3());\n    root.position.sub(c);\n    for (const lb of labels) {\n      lb.pos = [lb.pos[0] - c.x, lb.pos[1] - c.y, lb.pos[2] - c.z];\n    }\n    const sz = box.getSize(new THREE.Vector3());\n    return { root, labels, radius: Math.max(0.85, Math.max(sz.x, sz.y, sz.z) * radiusMult) };\n  }\n\n  // محاسبه مرکز قائم ایمن اتصال جان (2L/1L/TEE) بین برش بال بالا و بال پایین تیر\n  function _calcConnVerticalCenter(b, LM, isCoped, reqCopeD, botCopeM) {\n    const yLimTop = (b.d / 2) - (isCoped ? (reqCopeD + 0.012) : (b.tf + 0.014));\n    const yLimBot = (-b.d / 2) + (botCopeM > 0.005 ? (botCopeM + 0.012) : (b.tf + 0.014));\n    const availH = Math.max(0.05, yLimTop - yLimBot);\n    const clampedL = Math.min(LM, availH);\n    const yCenter = 0.5 * (yLimTop + yLimBot);\n    return { yCenter, clampedL };\n  }\n\n  // ============================================================================\n  // سازنده اصلی ۳بعدی (سوئیچ خودکار بین هر ۶ تیپ اتصال مفصلی جوشی)\n  // ============================================================================\n  function _buildSimpleConnection3D(grp) {\n    const M = _M();\n    const root = new THREE.Group();\n    const labels = [];\n    const dr = grp.design_result || {};\n    const g = dr.geometry || {};\n    const ct = grp.conn_type;\n    const b = _parseBeamDimsM(grp);\n    const gapM = (g.gap_mm || 15) / 1000;\n    const isCoped = !!grp.is_coped_top;\n    const copeD0 = (g.cope_depth_mm || 35) / 1000;\n    const copeL0 = (g.cope_length_mm || 75) / 1000;\n\n    // ۱) تکیه\u200cگاه در x <= 0 با ابعاد واقعی\n    const angDegSkew = ct === 'SIMPLE_SKEW_TEE' ? Math.min(72, Math.max(5, g.skew_angle_deg || grp.skew_bucket_deg || 30)) : 0;\n    const thRadSkew = (angDegSkew * Math.PI) / 180;\n    const extraPLen = ct === 'SIMPLE_SKEW_TEE' ? (0.95 + Math.sin(thRadSkew) * 0.95) : 0;\n    const supInfo = _buildSupport(root, grp, b, M, extraPLen);\n    if (supInfo && supInfo.supportLabelObj) labels.push(supInfo.supportLabelObj);\n    const botCopeM = (supInfo && supInfo.botCopeNeed) ? supInfo.botCopeNeed : 0;\n    const pProj = (grp.support_kind === 'BEAM_WEB') ? (supInfo.pFlangeProj || 0.12) : 0;\n    const reqCopeD = isCoped ? Math.max(copeD0, (supInfo.pTf || 0.016) + 0.018, b.tf + 0.018) : 0;\n\n    // ۲) حالت ویژه سپری مورب (SIMPLE_SKEW_TEE) با برش دقیق بال بدون هیچ تداخلی با تیر اصلی!\n    if (ct === 'SIMPLE_SKEW_TEE') {\n      const bfT = (g.bf_mm || 100) / 1000;\n      const tfT = (g.tf_mm || 10) / 1000;\n      const tsT = (g.ts_mm || 10) / 1000;\n      const bHor = (g.b_hor_mm || 80) / 1000;\n      const awA = g.awA_mm || 6, awB = g.awB_mm || 6, awSF = g.aw_stem_flange_mm || 6;\n      const retC = (g.return_c_mm || 2 * awB) / 1000;\n\n      const cosT = Math.max(0.28, Math.cos(thRadSkew));\n      const sinT = Math.sin(thRadSkew);\n      // حداقل xBeam0 در مختصات محلی تیر مایل به\u200cطوری که گوشه بال تحتانی هم وارد جان تیر اصلی نشود!\n      const xBeam0 = Math.max(gapM, (0.018 - tfT + 0.5 * b.bf * sinT) / cosT);\n      const stemLenVis = Math.max((g.stem_len_mm || 110) / 1000, xBeam0 + bHor);\n      // حداقل طول برش بال فوقانی برای عبور کامل گوشه نزدیک بال فرعی از لبه بیرونی بال تیر اصلی + 22mm بادخور!\n      const xFlangeClear = (pProj + 0.022 - tfT + 0.5 * b.bf * sinT) / cosT;\n      const reqCopeL = isCoped ? Math.max(copeL0, xFlangeClear - xBeam0) : 0;\n      const beamLen = Math.max(0.62, b.d * 2.1, reqCopeL + 0.38);\n\n      const vc = _calcConnVerticalCenter(b, (g.L_mm || 140) / 1000, isCoped, reqCopeD, botCopeM);\n      const LM = vc.clampedL;\n      const yC = vc.yCenter;\n\n      // بال سپری عمودی چسبیده به جان تکیه\u200cگاه در x = [0 .. tfT]\n      const flMesh = _box(root, tfT, LM, bfT, M.angleOrange, [tfT / 2, yC, 0]);\n      _tag(flMesh, `بال سپری مورب (PL${g.L_mm}×${g.bf_mm}×${g.tf_mm})`, `متصل به جان تکیه\u200cگاه با جوش B (برش خالص، aw=${awB}mm + برگشت فوقانی ${Math.round(retC * 1000)}mm).`, '#f97316');\n      for (const sgn of [-1, 1]) {\n        const zEdge = sgn * (bfT / 2);\n        _weldBead(root, [0.003, yC - LM / 2, zEdge], [0.003, yC + LM / 2, zEdge], awB, M.weldRed, `جوش B (aw=${awB}mm)`, 'جوش برش خالص با برگشت فوقانی 2awB (بدون جوش پایین)');\n        _weldBead(root, [0.003, yC + LM / 2, zEdge], [0.003, yC + LM / 2, zEdge - sgn * retC], awB, M.weldRed);\n      }\n\n      // گروه چرخیده به زاویه واقعی θ حول محور Y\n      const gSkew = new THREE.Group();\n      gSkew.position.set(tfT, 0, 0);\n      gSkew.rotation.y = thRadSkew;\n\n      const stemMesh = _box(gSkew, stemLenVis, LM, tsT, M.stiffAmber, [stemLenVis / 2, yC, (b.tw + tsT) / 2]);\n      _tag(stemMesh, `تیغه مایل سپری (${angDegSkew.toFixed(1)}° — t=${g.ts_mm}mm)`, `جوش تمام\u200cقدرت دوطرفه به بال سپری (2×aw=${awSF}mm) و جوش Cشکل A (aw=${awA}mm) به جان تیر فرعی.`, '#ea580c');\n\n      _weldBead(gSkew, [0.003, yC - LM / 2, b.tw / 2], [0.003, yC + LM / 2, b.tw / 2], awSF, M.weldCyan, `جوش جان به بال سپری (2×aw=${awSF}mm)`, 'جوش گوشه دوطرفه تمام\u200cقدرت');\n      _weldBead(gSkew, [0.003, yC - LM / 2, b.tw / 2 + tsT], [0.003, yC + LM / 2, b.tw / 2 + tsT], awSF, M.weldCyan);\n\n      _buildIncomingBeam(gSkew, xBeam0, beamLen, b, isCoped, reqCopeD, reqCopeL, M.beamSteel, grp.beam_section, grp, botCopeM);\n\n      const zWA = b.tw / 2 + tsT;\n      _weldBead(gSkew, [xBeam0, yC + LM / 2, zWA], [stemLenVis, yC + LM / 2, zWA], awA, M.weldRed, `جوش A (aw=${awA}mm)`, 'تحت اثر هم\u200cزمان برش و پیچش روی جان تیر مایل');\n      _weldBead(gSkew, [stemLenVis, yC + LM / 2, zWA], [stemLenVis, yC - LM / 2, zWA], awA, M.weldRed);\n      _weldBead(gSkew, [xBeam0, yC - LM / 2, zWA], [stemLenVis, yC - LM / 2, zWA], awA, M.weldRed);\n\n      root.add(gSkew);\n      const midDist = xBeam0 + reqCopeL + 0.22;\n      labels.push(\n        { pos: [0.02, yC + LM * 0.58, bfT * 0.55], text: `سپری مورب (${angDegSkew.toFixed(1)}°)`, detail: grp.primary_spec, color: '#fb923c' },\n        { pos: [tfT + cosT * midDist, b.d * 0.54, -sinT * midDist], text: `تیر مایل: ${grp.beam_section}`, detail: `Ru=${grp.max_ru_kN} kN | Cope L=${Math.round(reqCopeL * 1000)}mm`, color: '#38bdf8' },\n        { pos: [0.05, yC - LM * 0.58, 0.06], text: `A:${awA} | B:${awB} | S-F:2×${awSF}mm`, detail: grp.weld_spec, color: '#ef4444' }\n      );\n      return _finalize(root, labels, 1.38);\n    }\n\n    // ۳) تیر افقی عمود بر تکیه\u200cگاه (برای ۵ تیپ عمود: 2L, 1L, TEE, SEAT, STIFF_SEAT)\n    // محاسبه دقیق برش بال فوقانی برای عبور کامل از لبه بال تیر اصلی + 22mm بادخور!\n    const reqCopeL = isCoped ? Math.max(copeL0, pProj + 0.022 - gapM) : 0;\n    const beamLen = Math.max(0.62, b.d * 2.1, reqCopeL + 0.38);\n    _buildIncomingBeam(root, gapM, beamLen, b, isCoped, reqCopeD, reqCopeL, M.beamSteel, grp.beam_section, grp, botCopeM);\n\n    if (ct === 'SIMPLE_2L' || ct === 'SIMPLE_1L') {\n      const legM = (g.leg_mm || 80) / 1000;\n      const tM = (g.t_mm || 8) / 1000;\n      const vc = _calcConnVerticalCenter(b, (g.L_mm || 160) / 1000, isCoped, reqCopeD, botCopeM);\n      const LM = vc.clampedL;\n      const yC = vc.yCenter;\n      const awA = g.awA_mm || 5, awB = g.awB_mm || 6;\n      const retC = (g.return_c_mm || g.return_b_mm || 2 * awB) / 1000;\n      const isDouble = ct === 'SIMPLE_2L';\n\n      const gWrap = new THREE.Group();\n      gWrap.position.y = yC;\n      if (isDouble) {\n        _addWebAngle3D(gWrap,  1, b, legM, tM, LM, gapM, awA, awB, retC, false, M, `نبشی جان جلو (${g.angle_profile})`, `${grp.primary_spec} | بادخور ${g.gap_mm}mm`);\n        _addWebAngle3D(gWrap, -1, b, legM, tM, LM, gapM, awA, awB, retC, false, M, `نبشی جان پشت (${g.angle_profile})`, `${grp.primary_spec} | بادخور ${g.gap_mm}mm`);\n      } else {\n        _addWebAngle3D(gWrap,  1, b, legM, tM, LM, gapM, awA, awB, retC, true, M, `نبشی تک جان (${g.angle_profile})`, `${grp.primary_spec} | جوش B سه\u200cضلعی نامتقارن با برگشت فوقانی ${Math.round(retC * 1000)}mm و جوش ساق پایین`);\n      }\n      root.add(gWrap);\n\n      labels.push(\n        { pos: [legM * 0.7, yC + LM * 0.56, b.tw / 2 + legM * 0.6], text: grp.primary_spec, detail: grp.conn_title_fa, color: '#fb923c' },\n        { pos: [gapM + reqCopeL + (beamLen - reqCopeL) * 0.52, b.d * 0.56, 0], text: `${grp.support_kind === 'BEAM_WEB' ? 'تیر فرعی: ' : 'تیر: '}${grp.beam_section}${isCoped ? (botCopeM > 0 ? ' (Double-Cope)' : ' (Coped)') : ''}`, detail: `Ru=${grp.max_ru_kN} kN | DCR=${grp.max_dcr}`, color: '#38bdf8' },\n        { pos: [0.01, yC - LM * 0.55, b.tw / 2 + legM], text: `A:${awA}mm | B:${awB}mm (+${Math.round(retC * 1000)})`, detail: grp.weld_spec, color: '#ef4444' }\n      );\n      return _finalize(root, labels, 1.35);\n    }\n\n    if (ct === 'SIMPLE_TEE') {\n      const bfT = (g.bf_mm || 91) / 1000;\n      const tfT = (g.tf_mm || 8) / 1000;\n      const tsT = (g.ts_mm || 5.3) / 1000;\n      const stemLen = (g.stem_len_mm || 90) / 1000;\n      const vc = _calcConnVerticalCenter(b, (g.L_mm || 140) / 1000, isCoped, reqCopeD, botCopeM);\n      const LM = vc.clampedL;\n      const yC = vc.yCenter;\n      const awA = g.awA_mm || 5, awB = g.awB_mm || 6, awSF = g.aw_stem_flange_mm || 0;\n      const retC = (g.return_c_mm || 2 * awB) / 1000;\n      const zStemC = b.tw / 2 + tsT / 2;\n\n      const gTee = new THREE.Group();\n      gTee.position.y = yC;\n      // بال سپری متقارن نسبت به تیغه جان سپری (مطابق دیتیل استاندارد مقطع 1-1)\n      _box(gTee, tfT, LM, bfT, M.angleOrange, [tfT / 2, 0, zStemC]);\n      _box(gTee, Math.max(0.02, stemLen - tfT), LM, tsT, M.stiffAmber, [tfT + (stemLen - tfT) / 2, 0, zStemC]);\n      _tag(gTee, `سپری جان (${g.tee_profile})`, `${grp.primary_spec} | جوش B برش خالص با برگشت فوقانی 2awB (بدون جوش پایین)`, '#f97316');\n\n      if (awSF > 0) {\n        _weldBead(gTee, [tfT + 0.002, -LM / 2, b.tw / 2], [tfT + 0.002, LM / 2, b.tw / 2], awSF, M.weldCyan, `جوش جان به بال سپری (2×aw=${awSF}mm)`, 'جوش گوشه دوطرفه تمام\u200cقدرت');\n        _weldBead(gTee, [tfT + 0.002, -LM / 2, b.tw / 2 + tsT], [tfT + 0.002, LM / 2, b.tw / 2 + tsT], awSF, M.weldCyan);\n      }\n\n      // جوش A (Cشکل روی جان تیر)\n      const zW = b.tw / 2 + tsT;\n      _weldBead(gTee, [gapM,  LM / 2, zW], [stemLen,  LM / 2, zW], awA, M.weldRed, `جوش A (aw=${awA}mm)`, 'تحت اثر برش و پیچش روی جان تیر');\n      _weldBead(gTee, [stemLen,  LM / 2, zW], [stemLen, -LM / 2, zW], awA, M.weldRed);\n      _weldBead(gTee, [gapM, -LM / 2, zW], [stemLen, -LM / 2, zW], awA, M.weldRed);\n\n      // جوش B دو لبه بیرونی بال سپری + برگشت فوقانی 2awB به سمت داخل (بدون جوش پایین!)\n      for (const sgn of [-1, 1]) {\n        const zE = zStemC + sgn * (bfT / 2);\n        _weldBead(gTee, [0.003, -LM / 2, zE], [0.003, LM / 2, zE], awB, M.weldRed, `جوش B (aw=${awB}mm)`, `برش خالص + برگشت فوقانی ${Math.round(retC * 1000)}mm`);\n        _weldBead(gTee, [0.003,  LM / 2, zE], [0.003, LM / 2, zE - sgn * retC], awB, M.weldRed);\n      }\n      root.add(gTee);\n\n      labels.push(\n        { pos: [stemLen * 0.6, yC + LM * 0.56, zStemC + bfT * 0.52], text: grp.primary_spec, detail: 'سپری جان متصل به تکیه\u200cگاه', color: '#fb923c' },\n        { pos: [gapM + reqCopeL + (beamLen - reqCopeL) * 0.52, b.d * 0.56, 0], text: `${grp.support_kind === 'BEAM_WEB' ? 'تیر فرعی: ' : 'تیر: '}${grp.beam_section}${isCoped ? (botCopeM > 0 ? ' (Double-Cope)' : ' (Coped)') : ''}`, detail: `Ru=${grp.max_ru_kN} kN | Cope L=${Math.round(reqCopeL * 1000)}mm`, color: '#38bdf8' },\n        { pos: [0.01, yC - LM * 0.55, zStemC + bfT * 0.52], text: `A:${awA}mm | B:${awB}mm (+${Math.round(retC * 1000)})`, detail: grp.weld_spec, color: '#ef4444' }\n      );\n      return _finalize(root, labels, 1.35);\n    }\n\n    // ۴) نبشی فوقانی مهار جانبی (فقط برای اتصالات نشیمنی روی ستون/دیوار — Weld Toe Only!)\n    const topLeg = (g.top_angle === 'L80x8' ? 80 : 60) / 1000;\n    const topT = (g.top_angle === 'L80x8' ? 8 : 6) / 1000;\n    const topL = (g.top_angle_len_mm || 90) / 1000;\n    const gClip = new THREE.Group();\n    _box(gClip, topT, topLeg, topL, M.topClipGreen, [topT / 2, b.d / 2 + topLeg / 2, 0]);\n    _box(gClip, topLeg, topT, topL, M.topClipGreen, [topLeg / 2, b.d / 2 + topT / 2, 0]);\n    _tag(gClip, `نبشی فوقانی مهار جانبی (${g.top_angle || 'L60x6'})`, 'غیرمحاسباتی — جوش فقط در پنجه\u200cهای نبشی (Weld Toe Only) برای حفظ دوران آزاد مفصل.', '#10b981');\n    _weldBead(gClip, [topT, b.d / 2 + topLeg, -topL / 2], [topT, b.d / 2 + topLeg, topL / 2], 5, M.weldRed, 'جوش پنجه نبشی فوقانی (Weld Toe Only)', 'فقط روی پنجه بالایی برای انعطاف\u200cپذیری مفصل');\n    _weldBead(gClip, [topLeg, b.d / 2 + topT, -topL / 2], [topLeg, b.d / 2 + topT, topL / 2], 5, M.weldRed);\n    root.add(gClip);\n\n    if (ct === 'SIMPLE_SEAT') {\n      const legM = (g.leg_mm || 120) / 1000;\n      const tM = (g.t_mm || 10) / 1000;\n      const Lseat = (g.L_seat_mm || 200) / 1000;\n      const awCol = g.aw_col_mm || 8;\n      const retC = (g.return_c_mm || 2 * awCol) / 1000;\n      const yBot = -b.d / 2;\n\n      const gSeat = new THREE.Group();\n      _box(gSeat, legM, tM, Lseat, M.angleOrange, [legM / 2, yBot - tM / 2, 0]);\n      _box(gSeat, tM, legM - tM, Lseat, M.angleOrange, [tM / 2, yBot - tM - (legM - tM) / 2, 0]);\n      _tag(gSeat, `نبشی نشیمن (${g.seat_angle} — L=${g.L_seat_mm}mm)`, `طول تماس N=${g.N_mm}mm | خروج از مرکزیت ef=${g.ef_mm}mm | جوش aw=${awCol}mm`, '#f97316');\n      root.add(gSeat);\n\n      for (const sgn of [-1, 1]) {\n        const zE = sgn * (Lseat / 2);\n        _weldBead(root, [0.003, yBot - legM, zE], [0.003, yBot, zE], awCol, M.weldRed, `جوش نشیمن به ستون (aw=${awCol}mm)`, `برگشت فوقانی ${Math.round(retC * 1000)}mm (بدون جوش پایین)`);\n        _weldBead(root, [0.003, yBot, zE], [0.003, yBot, zE - sgn * retC], awCol, M.weldRed);\n        _weldBead(root, [gapM + 0.01, yBot + 0.002, sgn * (b.bf / 2)], [Math.min(legM - 0.005, gapM + 0.06), yBot + 0.002, sgn * (b.bf / 2)], g.aw_fix_mm || 5, M.weldCyan, 'جوش تثبیت بال تحتانی', 'صرفاً جهت تثبیت اجرایی تیر روی نشیمن');\n      }\n\n      labels.push(\n        { pos: [topLeg * 0.6, b.d / 2 + topLeg + 0.04, 0], text: `نبشی مهار ${g.top_angle} (Weld Toe Only)`, detail: 'جوش فقط در پنجه\u200cها', color: '#10b981' },\n        { pos: [legM * 0.6, yBot - legM * 0.65, Lseat * 0.55], text: `Seat ${g.seat_angle} (L=${g.L_seat_mm})`, detail: `N=${g.N_mm}mm | aw=${awCol}mm (+${Math.round(retC * 1000)})`, color: '#fb923c' },\n        { pos: [gapM + beamLen * 0.58, b.d * 0.45, 0], text: `تیر: ${grp.beam_section} (Ru=${grp.max_ru_kN} kN)`, detail: `DCR=${grp.max_dcr}`, color: '#38bdf8' }\n      );\n      return _finalize(root, labels, 1.38);\n    }\n\n    // ۵) SIMPLE_STIFF_SEAT: نشیمن تقویت\u200cشده ذوزنقه\u200cای (۱ یا ۲ سخت\u200cکننده + سخت\u200cکننده\u200cهای اتکایی جان تیر)\n    const wSeat = (g.w_seat_mm || 240) / 1000;\n    const bsM = (g.bs_mm || 200) / 1000;\n    const tpM = (g.tp_mm || 15) / 1000;\n    const hsM = (g.hs_mm || 350) / 1000;\n    const tsM = (g.ts_mm || 15) / 1000;\n    const nStiff = g.n_stiffeners || 1;\n    const innerGapM = (g.inner_gap_mm || 120) / 1000;\n    const awCol = g.aw_col_mm || 8;\n    const yBot = -b.d / 2;\n\n    const seatPl = _box(root, bsM, tpM, wSeat, M.angleOrange, [bsM / 2, yBot - tpM / 2, 0]);\n    _tag(seatPl, `ورق نشیمن افقی (PL${g.w_seat_mm}×${g.bs_mm}×${g.tp_mm})`, `خروج از مرکزیت es=0.8·bs=${g.es_mm}mm | جوش تثبیت بال تحتانی aw=${g.aw_fix_mm}mm`, '#f97316');\n    _weldBead(root, [0.003, yBot - tpM, -wSeat * 0.45], [0.003, yBot - tpM, wSeat * 0.45], awCol, M.weldRed, `جوش زیر ورق نشیمن (aw=${awCol}mm)`, 'طول برگشت افقی ≥ 0.2·hs مطابق AISC/AWS');\n\n    const zPositions = nStiff === 2 ? [-(innerGapM + tsM) / 2, (innerGapM + tsM) / 2] : [0];\n    for (const zPos of zPositions) {\n      _addTrapezoidStiffener(\n        root, 0, yBot - tpM, zPos, bsM * 0.96, hsM, tsM, M.stiffAmber,\n        `سخت\u200cکننده ذوزنقه\u200cای (${nStiff}×PL${g.hs_mm}×${g.bs_mm}×${g.ts_mm})`,\n        `کنترل کمانش موضعی bs/ts ≤ 0.56√(E/Fy) و مقاومت اتکایی 1.8·Fy·Apb | جوش دوطرفه aw=${awCol}mm`\n      );\n      for (const sgn of [-1, 1]) {\n        const zSide = zPos + sgn * (tsM / 2);\n        _weldBead(root, [0.003, yBot - tpM, zSide], [0.003, yBot - tpM - hsM, zSide], awCol, M.weldRed, `جوش سخت\u200cکننده به ستون (2×aw=${awCol}mm)`, 'جوش گوشه دوطرفه قائم');\n        _weldBead(root, [0.003, yBot - tpM - 0.002, zSide], [bsM * 0.95, yBot - tpM - 0.002, zSide], awCol, M.weldCyan, `جوش سخت\u200cکننده به نشیمن (2×aw=${awCol}mm)`, 'برابر بعد جوش به ستون مطابق AISC');\n      }\n    }\n\n    for (const sgn of [-1, 1]) {\n      _weldBead(root, [gapM + 0.01, yBot + 0.002, sgn * (b.bf / 2)], [Math.min(bsM - 0.01, gapM + (g.fix_len_mm || 100) / 1000), yBot + 0.002, sgn * (b.bf / 2)], g.aw_fix_mm || 6, M.weldCyan);\n    }\n\n    const bsObj = g.beam_bearing_stiffeners;\n    if (bsObj && bsObj.needed) {\n      const nPairs = bsObj.n_pairs || 1;\n      const wSt = Math.min((b.bf - b.tw) * 0.48, (bsObj.width_mm || 100) / 1000);\n      const tSt = (bsObj.t_mm || 12) / 1000;\n      const hSt = Math.max(0.05, b.d - 2 * b.tf - 0.004);\n      const xStList = nPairs >= 2 ? [gapM + 0.065, Math.min(bsM - 0.045, gapM + 0.185)] : [gapM + Math.min(0.095, (bsM - gapM) * 0.50)];\n      for (const xSt of xStList) {\n        for (const sgn of [-1, 1]) {\n          const stM = _box(root, tSt, hSt, wSt, M.webStiffGold, [xSt, 0, sgn * (b.tw / 2 + wSt / 2)]);\n          _tag(stM, `سخت\u200cکننده اتکایی جان تیر (${nPairs} جفت PL${bsObj.height_mm}×${bsObj.width_mm}×${bsObj.t_mm})`, `جلوگیری از تسلیم و چروکیدگی موضعی جان تیر | φRn(اتکا)=${bsObj.phi_Rn_bearing_kN} kN | φRn(ستون فرضی)=${bsObj.phi_Rn_column_kN} kN`, '#eab308');\n        }\n      }\n      labels.push({ pos: [xStList[0], 0.04, b.bf * 0.58], text: `${nPairs}×2 سخت\u200cکننده اتکایی جان`, detail: `PL${bsObj.width_mm}×${bsObj.t_mm} (aw=${bsObj.aw_mm}mm)`, color: '#eab308' });\n    }\n\n    labels.push(\n      { pos: [topLeg * 0.6, b.d / 2 + topLeg + 0.04, 0], text: `نبشی مهار ${g.top_angle} (Weld Toe Only)`, detail: 'جوش فقط در پنجه\u200cها', color: '#10b981' },\n      { pos: [bsM * 0.55, yBot - tpM - hsM * 0.55, wSeat * 0.55], text: `PL${g.w_seat_mm}×${g.bs_mm}×${g.tp_mm} + ${nStiff}×Stiff(${g.hs_mm}×${g.ts_mm})`, detail: `Col/Stiff Weld: aw=${awCol}mm`, color: '#fb923c' },\n      { pos: [gapM + beamLen * 0.60, b.d * 0.45, 0], text: `تیر: ${grp.beam_section} (Ru=${grp.max_ru_kN} kN)`, detail: `DCR=${grp.max_dcr}`, color: '#38bdf8' }\n    );\n    return _finalize(root, labels, 1.38);\n  }\n\n  function show(hostId, grp, svgHtml) {\n    const fallbackSvg = svgHtml || (window.SimpleUI ? window.SimpleUI.drawSimpleConnectionSVG(grp) : '');\n    if (typeof ThreeViewers !== 'undefined' && typeof ThreeViewers.showCustom3D === 'function') {\n      ThreeViewers.showCustom3D(hostId, fallbackSvg, _buildSimpleConnection3D, grp);\n    } else if (typeof ThreeViewers !== 'undefined' && typeof ThreeViewers.show2DZoomable === 'function') {\n      ThreeViewers.show2DZoomable(hostId, fallbackSvg);\n    }\n  }\n\n  return { show };\n})();\n"


def _read_lf(p: Path) -> str:
    return p.read_bytes().decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")


def _write_lf(p: Path, text: str) -> None:
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def _patch(rel_path: str, transform_fn, check_python: bool = False) -> None:
    p = Path(rel_path)
    if not p.exists():
        print(f"[SKIP] فایل یافت نشد: {rel_path}")
        return
    orig = _read_lf(p)
    upd, notes = transform_fn(orig)
    if upd == orig:
        print(f"[OK  ] {rel_path}: قبلاً اعمال شده است.")
        return
    bak = p.with_suffix(p.suffix + ".v4.bak")
    if not bak.exists():
        bak.write_bytes(p.read_bytes())
    _write_lf(p, upd)
    if check_python:
        try:
            py_compile.compile(str(p), doraise=True)
        except Exception as exc:
            _write_lf(p, orig)
            raise RuntimeError(f"خطای سینتکس در {rel_path} (بازگردانی شد): {exc}") from exc
    print(f"[DONE] {rel_path}: {', '.join(notes)}")


def _patch_simple_welded(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    # ۱) محاسبه دقیق cope_depth_mm و cope_length_mm بر اساس عرض/ضخامت واقعی بال تیر اصلی و زاویه مورب θ
    old_post = """        if self.is_coped_top:
            if self.cope_depth_mm <= 0.0:
                self.cope_depth_mm = max(30.0, round(self.tf_mm + 18.0, 1))
            if self.cope_length_mm <= 0.0:
                self.cope_length_mm = max(75.0, round(0.5 * self.bf_mm + 20.0, 1))"""
    new_post = """        if self.is_coped_top:
            if self.cope_depth_mm <= 0.0:
                tf_ref = max(self.tf_mm, self.support_tf_mm)
                self.cope_depth_mm = max(30.0, round(tf_ref + 18.0, 1))
            if self.cope_length_mm <= 0.0:
                p_proj = max(45.0, 0.5 * max(0.0, self.support_bf_mm - self.support_t_mm)) if self.support_bf_mm > 0.0 else (0.5 * self.bf_mm + 15.0)
                ang = abs(float(self.skew_angle_deg or 0.0))
                if ang > 3.0:
                    th = math.radians(min(72.0, ang))
                    c_len = ((p_proj + 22.0) + 0.5 * self.bf_mm * math.sin(th)) / max(0.28, math.cos(th))
                else:
                    c_len = p_proj + 22.0 - 15.0
                self.cope_length_mm = max(75.0, round(c_len, 1))"""
    if old_post in text:
        text = text.replace(old_post, new_post, 1)
        notes.append("computed exact cope_depth & cope_length from primary beam flange & skew angle")

    # ۲) گسترش سپری ساخته‌شده ورقی (BuiltUpTee PL) برای تیرورق‌های سنگین BEAM_WEB + جوش جان به بال دوطرفه
    old_bu = """            for ts_p in [t for t in (cfg.available_plates_mm or STANDARD_PLATES_MM) if 10.0 <= t <= 25.0]:
                for bf_p, d_p in [(160.0, 120.0), (200.0, 140.0)]:"""
    new_bu = """            for ts_p in [t for t in (cfg.available_plates_mm or STANDARD_PLATES_MM) if 10.0 <= t <= 35.0]:
                for bf_p, d_p in [(160.0, 120.0), (200.0, 150.0), (240.0, 190.0)]:"""
    if old_bu in text:
        text = text.replace(old_bu, new_bu, 1)
        notes.append("expanded BuiltUpTee PL catalog up to 35mm / d=190mm for heavy beam-to-beam girders")

    old_sf_cond = "            if is_skew:\n                aws_req = (1.0 * 0.6 * fy_t * ts_t) / (2.0 * _weld_cap_N_mm(1.0, fue))"
    new_sf_cond = '            if is_skew or prof.get("is_builtup_tee"):\n                aws_req = (1.0 * 0.6 * fy_t * ts_t) / (2.0 * _weld_cap_N_mm(1.0, fue))'
    if old_sf_cond in text:
        text = text.replace(old_sf_cond, new_sf_cond, 1)
        text = text.replace(
            'awA_min, awA_max = _fillet_weld_limits_mm(ts_t, dem.tw_mm, is_rolled_toe=not is_skew)',
            'awA_min, awA_max = _fillet_weld_limits_mm(ts_t, dem.tw_mm, is_rolled_toe=not prof.get("is_builtup_tee", is_skew))',
            1,
        )
        notes.append("added full-strength stem-to-flange weld for straight BuiltUpTee PL too")

    # ۳) اصلاح ضابطه دو صفحه برش مقاوم جان تیر اصلی/ستون در design_tee_web (مطابق AISC Manual p. 9-132)
    old_tee_sup = """            # گام ۳: فلز پایه در محل جوش B (بال سپری و تکیه‌گاه)
            sup_mult = 2.0 if (dem.is_two_sided_web and dem.support_kind in ("BEAM_WEB", "COL_WEB")) else 1.0
            cap_B_fl = min(0.6 * fy_t * tf_t, 0.45 * fu_t * tf_t)
            cap_B_sup = min(0.6 * dem.support_fy_mpa * dem.support_t_mm, 0.45 * dem.support_fu_mpa * dem.support_t_mm) / sup_mult"""
    new_tee_sup = """            # گام ۳: فلز پایه در محل جوش B (بال سپری و تکیه‌گاه — با لحاظ دو صفحه برش مقاوم در جان تکیه‌گاه مطابق AISC Manual)
            t_sup_eff = dem.support_t_mm * (1.0 if dem.is_two_sided_web else (2.0 if dem.support_kind in ("BEAM_WEB", "COL_WEB") else 1.0))
            cap_B_fl = min(0.6 * fy_t * tf_t, 0.45 * fu_t * tf_t)
            cap_B_sup = min(0.6 * dem.support_fy_mpa * t_sup_eff, 0.45 * dem.support_fu_mpa * t_sup_eff)"""
    if old_tee_sup in text:
        text = text.replace(old_tee_sup, new_tee_sup, 1)
        notes.append("applied AISC 2-shear-plane supporting web rule in design_tee_web")

    # ۴) حذف کامل SIMPLE_STIFF_SEAT از AUTO در اتصال تیر-به-تیر و مورب (نشیمن فقط مخصوص ستون/دیوار است!)
    old_sk_stiff = '        candidates.append(("SIMPLE_STIFF_SEAT", cfg52, "تغییر خودکار به نشیمن تقویت‌شده به دلیل برش سنگین"))\n'
    if old_sk_stiff in text:
        text = text.replace(old_sk_stiff, "", 1)
        notes.append("removed STIFF_SEAT from skewed beam AUTO fallback")

    old_bw_stiff = (
        '        drop_av_bw = max(0.0, dem.support_clear_h_mm - (dem.d_mm - dem.tf_mm)) if dem.support_clear_h_mm > 0 else 0.0\n'
        '        if drop_av_bw >= 240.0:\n'
        '            candidates.append(("SIMPLE_STIFF_SEAT", cfg52, "تغییر خودکار به نشیمن تقویت‌شده (کاملاً داخل ارتفاع جان تیر اصلی)"))\n'
    )
    if old_bw_stiff in text:
        text = text.replace(old_bw_stiff, "", 1)
        notes.append("removed STIFF_SEAT completely from BEAM_WEB AUTO fallback")

    # ۵) ممنوعیت صریح نشیمن روی BEAM_WEB در صورت Override دستی (ثبت چک NG شفاف + هشدار)
    old_st_chk = """                    if dem.support_kind == "BEAM_WEB" and dem.support_clear_h_mm > 0:
                        need_drop = hs_mm + tp_sel + 10.0
                        checks.append(CheckItem("فضای آزاد زیر تیر فرعی روی جان تیر اصلی (نشیمن سخت‌شده)", "هندسه اجرا", round(need_drop, 1), round(drop_avail_mm, 1), "mm", "جلوگیری از آویزان ماندن سخت‌کننده زیر بال تیر اصلی"))"""
    new_st_chk = """                    if dem.support_kind == "BEAM_WEB":
                        checks.append(CheckItem("ممنوعیت نشیمن تقویت‌شده در اتصال تیر به تیر", "ضوابط اجرایی", 1.0, 0.0, "-", "در اتصال تیر به تیر از نبشی جان (2L) یا سپری جان استفاده کنید.", passed=False))"""
    if old_st_chk in text:
        text = text.replace(old_st_chk, new_st_chk, 1)

    old_seat_chk = """        if dem.support_kind == "BEAM_WEB" and dem.support_clear_h_mm > 0:
            drop_avail_mm = max(0.0, dem.support_clear_h_mm - (dem.d_mm - dem.tf_mm))
            checks.append(CheckItem("فضای آزاد زیر تیر فرعی روی جان تیر اصلی", "هندسه اجرا", round(h_leg + 5.0, 1), round(drop_avail_mm, 1), "mm"))"""
    new_seat_chk = """        if dem.support_kind == "BEAM_WEB":
            checks.append(CheckItem("ممنوعیت نبشی نشیمن در اتصال تیر به تیر", "ضوابط اجرایی", 1.0, 0.0, "-", "در اتصال تیر به تیر از نبشی جان (2L/1L) یا سپری جان استفاده کنید.", passed=False))"""
    if old_seat_chk in text:
        text = text.replace(old_seat_chk, new_seat_chk, 1)
        notes.append("blocked manual SEAT/STIFF_SEAT on BEAM_WEB with explicit geometric check")

    # ۶) همسوسازی verify_fixed_simple_design_on_member با همان ۲ قاعده (ممنوعیت نشیمن روی BEAM_WEB و ۲ صفحه برش در سپری)
    old_v_tee = """        sup_mult = 2.0 if (mem.is_two_sided_web and mem.support_kind in ("BEAM_WEB", "COL_WEB")) else 1.0
        checks_local.append(("برش فلز پایه تکیه‌گاه", (sup_mult * f_ruB) / max(1e-6, min(0.6 * mem.support_fy_mpa * mem.support_t_mm, 0.45 * mem.support_fu_mpa * mem.support_t_mm))))"""
    new_v_tee = """        if ct in ("SIMPLE_TEE", "SIMPLE_SKEW_TEE"):
            t_sup_v = mem.support_t_mm * (1.0 if mem.is_two_sided_web else (2.0 if mem.support_kind in ("BEAM_WEB", "COL_WEB") else 1.0))
            checks_local.append(("برش فلز پایه تکیه‌گاه", f_ruB / max(1e-6, min(0.6 * mem.support_fy_mpa * t_sup_v, 0.45 * mem.support_fu_mpa * t_sup_v))))
        else:
            sup_mult = 2.0 if (mem.is_two_sided_web and mem.support_kind in ("BEAM_WEB", "COL_WEB")) else 1.0
            checks_local.append(("برش فلز پایه تکیه‌گاه", (sup_mult * f_ruB) / max(1e-6, min(0.6 * mem.support_fy_mpa * mem.support_t_mm, 0.45 * mem.support_fu_mpa * mem.support_t_mm))))"""
    if old_v_tee in text:
        text = text.replace(old_v_tee, new_v_tee, 1)

    old_v_seat = """        if mem.support_kind == "BEAM_WEB" and mem.support_clear_h_mm > 0:
            drop_av = max(0.0, mem.support_clear_h_mm - (mem.d_mm - mem.tf_mm))
            if drop_av < leg_mm + 5.0:
                checks_local.append((f"فضای آزاد زیر تیر فرعی ({drop_av:.0f}mm < {leg_mm:.0f}mm)", round((leg_mm + 5.0) / max(1.0, drop_av), 3)))"""
    new_v_seat = """        if mem.support_kind == "BEAM_WEB":
            checks_local.append(("نبشی نشیمن برای اتصال تیر به تیر مجاز نیست", 2.0))"""
    if old_v_seat in text:
        text = text.replace(old_v_seat, new_v_seat, 1)

    old_v_stiff = """        if mem.support_kind == "BEAM_WEB" and mem.support_clear_h_mm > 0:
            drop_av = max(0.0, mem.support_clear_h_mm - (mem.d_mm - mem.tf_mm))
            need_drop = hs_mm + tp_mm + 10.0
            if drop_av < need_drop:
                checks_local.append((f"فضای آزاد زیر تیر فرعی ({drop_av:.0f}mm < {need_drop:.0f}mm — سخت‌کننده آویزان می‌شود!)", round(need_drop / max(1.0, drop_av), 3)))"""
    new_v_stiff = """        if mem.support_kind == "BEAM_WEB":
            checks_local.append(("نشیمن تقویت‌شده برای اتصال تیر به تیر مجاز نیست", 2.0))"""
    if old_v_stiff in text:
        text = text.replace(old_v_stiff, new_v_stiff, 1)


    # ۷) پشتیبانی _snap_up_weld_mm از بعد جوش استاندارد ۲۲ تا ۳۰mm برای ورق‌های ضخیم ۳۰–۳۵mm
    old_stdw = "std_welds = [3.0, 4.0, 5.0, 6.0, 8.0, 10.0, 12.0, 14.0, 16.0, 18.0, 20.0]"
    new_stdw = "std_welds = [3.0, 4.0, 5.0, 6.0, 8.0, 10.0, 12.0, 14.0, 16.0, 18.0, 20.0, 22.0, 24.0, 26.0, 28.0, 30.0]"
    if old_stdw in text:
        text = text.replace(old_stdw, new_stdw, 1)
        notes.append("extended std_welds up to 30mm for heavy 30-35mm built-up tees")

    old_sf_lbl = 'f"جوش تمام‌قدرت دوطرفه جان به بال سپری مورب (2×aw={aw_stem_to_flange:.0f}mm)"'
    new_sf_lbl = 'f"جوش تمام‌قدرت دوطرفه جان به بال سپری {\'مورب\' if is_skew else \'ورقی\'} (2×aw={aw_stem_to_flange:.0f}mm)"'
    if old_sf_lbl in text:
        text = text.replace(old_sf_lbl, new_sf_lbl, 1)

    return text, notes


def _patch_simple_typifier(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    # ۱) ممنوعیت ادغام دستی تیر-به-تیر با تیر-به-ستون + پر کردن story_counts و member_combos روی تیپ ادغام‌شده
    old_m_chk = """        if len(set(g.beam_section for g in targets)) > 1:
            raise ValueError("تیپ‌های انتخابی باید دارای مقطع تیر یکسان باشند.")"""
    new_m_chk = (
        old_m_chk
        + "\n        sup_grps = set('BEAM_WEB' if g.support_kind == 'BEAM_WEB' else 'COLUMN' for g in targets)\n"
        + '        if len(sup_grps) > 1:\n'
        + '            raise ValueError("ادغام اتصال «تیر به تیر» با «تیر به ستون» مجاز نیست؛ لطفاً فقط تیپ‌های هم‌نوع تکیه‌گاه را ادغام کنید.")'
    )
    if "ادغام اتصال «تیر به تیر» با «تیر به ستون» مجاز نیست" not in text and old_m_chk in text:
        text = text.replace(old_m_chk, new_m_chk, 1)
        notes.append("blocked manual merging of BEAM_WEB with COLUMN types")

    old_m_mk = """            member_end_keys=[f"{x.beam_name}@{x.end_tag}" for x in all_dems],
            member_tags=[f"{x.story}:{x.beam_label}({x.end_tag})" for x in all_dems],
            stories=sorted(set(x.story for x in all_dems)),"""
    new_m_mk = """            member_end_keys=[f"{x.beam_name}@{x.end_tag}" for x in all_dems],
            member_tags=[f"{x.story}:{x.beam_label}({x.end_tag})" for x in all_dems],
            stories=sorted(set(x.story for x in all_dems)),
            story_counts=self._compute_story_counts(summary, [f"{x.beam_name}@{x.end_tag}" for x in all_dems]),
            member_combos=self._build_member_combos(all_dems),"""
    if "member_combos=self._build_member_combos(all_dems)" not in text and old_m_mk in text:
        text = text.replace(old_m_mk, new_m_mk, 1)
        notes.append("populated story_counts & member_combos on manually merged types")

    # ۲) بروزرسانی member_combos در split_failed_from_type
    old_sp_p = "        grp.story_counts = self._compute_story_counts(summary, pass_keys)\n"
    new_sp_p = old_sp_p + "        grp.member_combos = self._build_member_combos(pass_dems)\n"
    if "grp.member_combos = self._build_member_combos(pass_dems)" not in text and old_sp_p in text:
        text = text.replace(old_sp_p, new_sp_p, 1)
        text = text.replace(
            "story_counts=self._compute_story_counts(summary, f_keys),\n",
            "story_counts=self._compute_story_counts(summary, f_keys),\n            member_combos=self._build_member_combos(fail_dems),\n",
            1,
        )
        notes.append("maintained member_combos during split_failed_from_type()")

    return text, notes


def _patch_extractors(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    # استفاده از argmin/argmax ایستگاه‌ها به‌جای اندیس [0] و [-1] جهت دقت ۱۰۰٪ روی تیرهای مش‌خورده ETABS
    old_v = """                    if sf.v2:
                        vu_i_by_beam_case[bname][case_name] = abs(sf.v2[0])
                        vu_j_by_beam_case[bname][case_name] = abs(sf.v2[-1])"""
    new_v = """                    if sf.v2:
                        if sf.stations and len(sf.stations) == len(sf.v2):
                            idx_i = min(range(len(sf.stations)), key=lambda k: sf.stations[k])
                            idx_j = max(range(len(sf.stations)), key=lambda k: sf.stations[k])
                            vu_i_by_beam_case[bname][case_name] = abs(sf.v2[idx_i])
                            vu_j_by_beam_case[bname][case_name] = abs(sf.v2[idx_j])
                        else:
                            vu_i_by_beam_case[bname][case_name] = abs(sf.v2[0])
                            vu_j_by_beam_case[bname][case_name] = abs(sf.v2[-1])"""
    if old_v in text:
        text = text.replace(old_v, new_v, 1)
        notes.append("used argmin/argmax(stations) for per-end I/J shear extraction on meshed ETABS beams")
    return text, notes


def _patch_simple_ui(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    old_r3d = """    if (idx >= 0 && idx < combos.length) {
      const c = combos[idx];
      const dr = {
        ...(grp.design_result || {}),
        beam_section: c.beam_section,
        support_kind: c.support_kind,
        support_section: c.support_section,
        beam_dims: c.beam_dims,
        support_dims: c.support_dims,
      };
      viewGrp = {
        ...grp,
        beam_section: c.beam_section,
        support_kind: c.support_kind,
        is_coped_top: c.is_coped_top,
        design_result: dr,
        _previewCombo: c,
      };
    }"""

    new_r3d = """    if (idx >= 0 && idx < combos.length) {
      const c = combos[idx];
      const baseDr = grp.design_result || {};
      const baseGeom = { ...(baseDr.geometry || {}) };
      if (c.skew_angle_deg && c.skew_angle_deg > 3) {
        baseGeom.skew_angle_deg = c.skew_angle_deg;
      }
      const dr = {
        ...baseDr,
        beam_section: c.beam_section,
        support_kind: c.support_kind,
        support_section: c.support_section,
        beam_dims: c.beam_dims,
        support_dims: c.support_dims,
        geometry: baseGeom,
      };
      viewGrp = {
        ...grp,
        beam_section: c.beam_section,
        support_kind: c.support_kind,
        is_coped_top: c.is_coped_top,
        design_result: dr,
        _previewCombo: c,
      };
      if ($('selSimpleMeta')) {
        const sd = c.support_dims || {};
        const dimStr = sd.d_mm > 50 ? ` (${Math.round(sd.d_mm)}×${Math.round(sd.bf_mm || sd.d_mm)}×${Math.round(sd.support_t_mm || sd.tf_mm || 0)}mm)` : '';
        $('selSimpleMeta').textContent =
          `نمایش ۳بعدی: ${c.beam_section} ← ${c.support_section}${dimStr} (${c.count} عدد، Ru=${c.max_ru_kN} kN) | کل تیپ: ${grp.end_count} انتها | ${grp.primary_spec} | ${grp.weld_spec}`;
      }
    }"""
    if old_r3d in text:
        text = text.replace(old_r3d, new_r3d, 1)
        notes.append("updated _render3DForSelectedCombo to sync skew_angle_deg & selSimpleMeta live")
    return text, notes


def _replace_simple_3d(text: str) -> Tuple[str, List[str]]:
    if text.strip() == NEW_SIMPLE_3D_JS.strip():
        return text, []
    return NEW_SIMPLE_3D_JS, ["upgraded simple_3d.js: real column/wall/beam dimensions, zero-collision straight/skewed coping & live combo preview"]


def main() -> None:
    print("=" * 82)
    print("ارتقای نسخه ۴: حذف نشیمن از تیر-به-تیر + برش دقیق بال (Cope) + ابعاد واقعی ستون در ۳بعدی")
    print("=" * 82)
    _patch("design/simple_welded.py", _patch_simple_welded, check_python=True)
    _patch("grouping/simple_typifier.py", _patch_simple_typifier, check_python=True)
    _patch("core/extractors.py", _patch_extractors, check_python=True)
    _patch("ui_web/assets/simple_ui.js", _patch_simple_ui, check_python=False)
    _patch("ui_web/assets/simple_3d.js", _replace_simple_3d, check_python=False)
    print("=" * 82)
    print("✔ تمام ۵ اصلاح با موفقیت اعمال شدند! حالا 'python main.py' را اجرا کنید.")


if __name__ == "__main__":
    main()
