# -*- coding: utf-8 -*-
"""
upgrade_simple_3d_clarity.py
رفع کامل ابهام نمایش ۳بعدی تیپ‌های چندعضوی (image_bcb5a8.png):
  ۱. ذخیره ابعاد دقیق تکیه‌گاه (support_d_mm, support_bf_mm, support_tf_mm) و فهرست ترکیب‌های واقعی
     (تیر متصل‌شونده ← تکیه‌گاه) در هر تیپ (member_combos)
  ۲. افزودن برچسب ۳بعدی واضح روی هر دو عضو: «تکیه‌گاه (تیر اصلی / ستون)» + «تیر فرعی (متصل‌شونده)»
  ۳. افزودن کشویی تعاملی «ترکیب ۳بعدی» بالای بوم تا کاربر بتواند تک‌تک ترکیب‌های (تیر ← ستون/تیر اصلی)
     داخل یک تیپ را با ابعاد ۱۰۰٪ واقعی ببیند
  ۴. برش واقعی بال تحتانی (Bottom Cope) در ۳بعدی وقتی تیر فرعی هم‌ارتفاع یا عمیق‌تر از تیر اصلی باشد
"""

from __future__ import annotations

import py_compile
from pathlib import Path
from typing import List, Tuple

HELPER_COMBOS = '    def _build_member_combos(self, cl: List[SimpleConnectionDemand]) -> List[Dict[str, Any]]:\n        """خلاصه تمام ترکیب\u200cهای واقعی (تیر متصل\u200cشونده ← تکیه\u200cگاه) موجود در این تیپ برای انتخاب تعاملی در ۳بعدی."""\n        by_pair: Dict[Tuple[str, str, str], List[SimpleConnectionDemand]] = {}\n        for x in cl:\n            pk = (x.beam_section, x.support_kind, x.support_section or x.support_kind)\n            by_pair.setdefault(pk, []).append(x)\n        combos: List[Dict[str, Any]] = []\n        for (bsec, skind, ssec), items in sorted(by_pair.items(), key=lambda kv: (-len(kv[1]), -max(i.ru_kN for i in kv[1]))):\n            rep = max(items, key=lambda i: i.ru_kN)\n            combos.append({\n                "beam_section": bsec,\n                "support_kind": skind,\n                "support_section": ssec,\n                "count": len(items),\n                "max_ru_kN": round(rep.ru_kN, 1),\n                "sample_tag": f"{rep.story}:{rep.beam_label}({rep.end_tag})",\n                "is_coped_top": rep.is_coped_top,\n                "skew_angle_deg": rep.skew_angle_deg,\n                "beam_dims": {"d_mm": rep.d_mm, "bf_mm": rep.bf_mm, "tf_mm": rep.tf_mm, "tw_mm": rep.tw_mm},\n                "support_dims": {\n                    "d_mm": rep.support_d_mm, "bf_mm": rep.support_bf_mm, "tf_mm": rep.support_tf_mm,\n                    "support_clear_h_mm": rep.support_clear_h_mm, "support_t_mm": rep.support_t_mm, "support_clear_w_mm": rep.support_clear_w_mm,\n                },\n            })\n        return combos[:25]\n\n'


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
    bak = p.with_suffix(p.suffix + ".3dclr.bak")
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
    if "support_d_mm:" not in text:
        old_s = "    support_clear_w_mm: float = 260.0         # عرض قابل‌دسترس روی بال/جان ستون\n"
        new_s = (
            old_s
            + "    support_d_mm: float = 0.0                 # عمق کل تکیه‌گاه (تیر اصلی یا ستون) برای نمایش دقیق ۳بعدی\n"
            + "    support_bf_mm: float = 0.0                # عرض بال تکیه‌گاه (mm)\n"
            + "    support_tf_mm: float = 0.0                # ضخامت بال تکیه‌گاه (mm)\n"
        )
        if old_s in text:
            text = text.replace(old_s, new_s, 1)
            notes.append("added support_d_mm/bf_mm/tf_mm to SimpleConnectionDemand")

    old_sd = '            "support_dims": {"support_clear_h_mm": self.demand.support_clear_h_mm, "support_t_mm": self.demand.support_t_mm, "support_clear_w_mm": self.demand.support_clear_w_mm},\n'
    new_sd = '            "support_dims": {"d_mm": self.demand.support_d_mm, "bf_mm": self.demand.support_bf_mm, "tf_mm": self.demand.support_tf_mm, "support_clear_h_mm": self.demand.support_clear_h_mm, "support_t_mm": self.demand.support_t_mm, "support_clear_w_mm": self.demand.support_clear_w_mm},\n'
    if old_sd in text:
        text = text.replace(old_sd, new_sd, 1)
        notes.append("included exact support d/bf/tf in SimpleWeldedResult.to_dict()")
    return text, notes


def _patch_simple_typifier(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    if "member_combos:" not in text:
        old_f = "    member_audit: Optional[Dict[str, Any]] = None\n"
        new_f = old_f + "    member_combos: List[Dict[str, Any]] = field(default_factory=list)\n"
        if old_f in text:
            text = text.replace(old_f, new_f, 1)
        old_td = '            "member_audit": self.member_audit,\n'
        new_td = old_td + '            "member_combos": self.member_combos,\n'
        if old_td in text:
            text = text.replace(old_td, new_td, 1)
            notes.append("added member_combos to SimpleTypeGroup")

    if "sup_d_mm = 0.0" not in text:
        old_init = "            sup_clear_w = 260.0\n"
        new_init = old_init + "            sup_d_mm = 0.0\n            sup_bf_mm = 0.0\n            sup_tf_mm = 0.0\n"
        if old_init in text:
            text = text.replace(old_init, new_init, 1)

        old_col = "                sup_sec_name = col_hit.section_name\n"
        new_col = (
            old_col
            + "                sup_d_mm = round(csec.d * 1000.0, 1) if (csec and csec.d > 0) else 350.0\n"
            + "                sup_bf_mm = round(csec.bf * 1000.0, 1) if (csec and csec.bf > 0) else 350.0\n"
            + "                sup_tf_mm = round(csec.tf * 1000.0, 1) if (csec and csec.tf > 0) else 20.0\n"
        )
        if old_col in text:
            text = text.replace(old_col, new_col, 1)

        old_bm = "                    sup_sec_name = sb.section_name\n"
        new_bm = (
            old_bm
            + "                    sup_d_mm = round(ssec.d * 1000.0, 1) if (ssec and ssec.d > 0) else 0.0\n"
            + "                    sup_bf_mm = round(ssec.bf * 1000.0, 1) if (ssec and ssec.bf > 0) else 0.0\n"
            + "                    sup_tf_mm = round(ssec.tf * 1000.0, 1) if (ssec and ssec.tf > 0) else 0.0\n"
        )
        if old_bm in text:
            text = text.replace(old_bm, new_bm, 1)

        old_app = "                support_clear_h_mm=round(sup_clear_h, 1), support_clear_w_mm=round(sup_clear_w, 1),\n"
        new_app = old_app + "                support_d_mm=sup_d_mm, support_bf_mm=sup_bf_mm, support_tf_mm=sup_tf_mm,\n"
        if old_app in text:
            text = text.replace(old_app, new_app, 1)
            notes.append("captured exact support d/bf/tf from ETABS sections")

    if "def _build_member_combos(" not in text:
        anchor = "    def _compute_story_counts("
        if anchor in text:
            text = text.replace(anchor, HELPER_COMBOS + anchor, 1)

        old_grp_mk = "                    member_end_keys=end_keys, member_tags=tags, stories=stories_u, story_counts=st_cnts,\n"
        new_grp_mk = old_grp_mk + "                    member_combos=self._build_member_combos(cl),\n"
        if old_grp_mk in text:
            text = text.replace(old_grp_mk, new_grp_mk, 1)
            notes.append("populated member_combos in SimpleTypifier.run()")

    return text, notes


def _patch_html(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if 'id="selSimple3DCombo"' not in text:
        old_tb = '<button class="btn btn-sm btn-primary" onclick="SimpleUI.locateSelectedOnPlan()"'
        new_tb = (
            '<div class="field" style="gap:4px;"><label style="font-size:11px;">ترکیب ۳بعدی:</label>'
            '<select id="selSimple3DCombo" onchange="SimpleUI.onChange3DCombo()" style="max-width:265px;font-size:11px;"></select></div>\n                  '
            + old_tb
        )
        if old_tb in text:
            text = text.replace(old_tb, new_tb, 1)
            notes.append("added 3D combination selector dropdown above 3D viewport")
    return text, notes


def _patch_simple_ui(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if "function onChange3DCombo(" not in text:
        old_sel_end = """    // رندر نمای ۲بعدی (و در صورت بارگذاری Simple3D در گام ۲-ب، نمای ۳بعدی تعاملی + سوئیچ ۲بعدی/۳بعدی!)
    const svgHtml = drawSimpleConnectionSVG(grp);
    if (window.Simple3D && typeof window.Simple3D.show === 'function') {
      window.Simple3D.show('simpleConnViewBox', grp, svgHtml);
    } else if (typeof ThreeViewers !== 'undefined' && typeof ThreeViewers.show2DZoomable === 'function') {
      ThreeViewers.show2DZoomable('simpleConnViewBox', svgHtml);
    } else if ($('simpleConnViewBox')) {
      $('simpleConnViewBox').innerHTML = svgHtml;
    }"""

        new_sel_end = """    // پر کردن کشویی ترکیب‌های واقعی (تیر متصل‌شونده ← تکیه‌گاه) موجود در این تیپ
    const cSel = $('selSimple3DCombo');
    const combos = grp.member_combos || [];
    if (cSel) {
      if (combos.length) {
        cSel.style.display = '';
        let defIdx = combos.findIndex((c) => c.support_kind !== 'BEAM_WEB' || ((c.support_dims && c.support_dims.d_mm) || 0) >= ((c.beam_dims && c.beam_dims.d_mm) || 0));
        if (defIdx < 0) defIdx = 0;
        cSel.innerHTML = combos.map((c, idx) => {
          const role = c.support_kind === 'BEAM_WEB' ? 'تیر اصلی' : (c.support_section === 'WALL_EMBED' ? 'دیوار برشی' : 'ستون');
          const tag = idx === defIdx ? ' ★' : '';
          return `<option value="${idx}" ${idx === defIdx ? 'selected' : ''}>${c.beam_section} ← ${role} ${c.support_section} (${c.count} عدد)${tag}</option>`;
        }).join('');
      } else {
        cSel.innerHTML = `<option value="-1">عضو حاکم تیپ (${grp.beam_section})</option>`;
      }
    }
    _render3DForSelectedCombo(grp);"""

        if old_sel_end in text:
            text = text.replace(old_sel_end, new_sel_end, 1)

        old_ret = "    setBottomViewMode,\n    drawSimpleConnectionSVG,"
        new_ret = "    setBottomViewMode,\n    onChange3DCombo,\n    drawSimpleConnectionSVG,"
        helper_fn = """  function _render3DForSelectedCombo(grp) {
    const combos = grp.member_combos || [];
    const cSel = $('selSimple3DCombo');
    const idx = cSel ? parseInt(cSel.value, 10) : -1;
    let viewGrp = grp;
    if (idx >= 0 && idx < combos.length) {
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
    }
    const svgHtml = drawSimpleConnectionSVG(viewGrp);
    if (window.Simple3D && typeof window.Simple3D.show === 'function') {
      window.Simple3D.show('simpleConnViewBox', viewGrp, svgHtml);
    } else if (typeof ThreeViewers !== 'undefined' && typeof ThreeViewers.show2DZoomable === 'function') {
      ThreeViewers.show2DZoomable('simpleConnViewBox', svgHtml);
    } else if ($('simpleConnViewBox')) {
      $('simpleConnViewBox').innerHTML = svgHtml;
    }
  }

  function onChange3DCombo() {
    const grp = st.types.find((t) => t.type_id === st.selectedTypeId);
    if (grp) _render3DForSelectedCombo(grp);
  }

  return {"""
        if "  return {" in text and old_ret in text:
            text = text.replace("  return {", helper_fn, 1)
            text = text.replace(old_ret, new_ret, 1)
            notes.append("wired interactive 3D combo preview switcher in SimpleUI")
    return text, notes


def _patch_simple_3d(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    if "bottomCopeD" not in text:
        old_beam_sig = "  function _buildIncomingBeam(parent, x0, len, b, isCoped, copeD, copeL, mat, labelName, grp) {"
        new_beam_sig = "  function _buildIncomingBeam(parent, x0, len, b, isCoped, copeD, copeL, mat, labelName, grp, bottomCopeD = 0) {"
        if old_beam_sig in text:
            text = text.replace(old_beam_sig, new_beam_sig, 1)

        old_bot_fl = "    // بال تحتانی کامل\n    _box(gBeam, len, b.tf, b.bf, mat, [x0 + len / 2, yBot + b.tf / 2, 0]);"
        new_bot_fl = """    // بال تحتانی (در صورت هم‌ارتفاع یا کوتاه‌تر بودن تیر اصلی، برش بال تحتانی Bottom Cope اعمال می‌شود!)
    const cL = (isCoped && copeL > 0.01) ? Math.min(len * 0.45, copeL) : 0;
    const bCope = (bottomCopeD > 0.005 && cL > 0.01) ? Math.min(b.d * 0.32, bottomCopeD) : 0;
    if (bCope > 0.005) {
      const botLen = Math.max(0.05, len - cL);
      _box(gBeam, botLen, b.tf, b.bf, mat, [x0 + cL + botLen / 2, yBot + b.tf / 2, 0]);
    } else {
      _box(gBeam, len, b.tf, b.bf, mat, [x0 + len / 2, yBot + b.tf / 2, 0]);
    }"""
        if old_bot_fl in text:
            text = text.replace(old_bot_fl, new_bot_fl, 1)

        old_notch = """    if (isCoped && copeL > 0.01 && copeD > b.tf) {
      const cL = Math.min(len * 0.45, copeL);
      const cD = Math.min(b.d * 0.35, copeD);
      // بال فوقانی از x0 + cL تا انتهای تیر (بخش اول بریده شده!)
      const topLen = Math.max(0.05, len - cL);
      _box(gBeam, topLen, b.tf, b.bf, mat, [x0 + cL + topLen / 2, yTop - b.tf / 2, 0]);
      // جان در ناحیه بریده‌شده (ارتفاع کوتاه‌تر)
      const hNotchWeb = Math.max(0.04, (yTop - cD) - (yBot + b.tf));
      _box(gBeam, cL, hNotchWeb, b.tw, mat, [x0 + cL / 2, yBot + b.tf + hNotchWeb / 2, 0]);"""
        new_notch = """    if (isCoped && cL > 0.01 && copeD > b.tf) {
      const cD = Math.min(b.d * 0.35, copeD);
      const topLen = Math.max(0.05, len - cL);
      _box(gBeam, topLen, b.tf, b.bf, mat, [x0 + cL + topLen / 2, yTop - b.tf / 2, 0]);
      const yWebLow = bCope > 0.005 ? (yBot + bCope) : (yBot + b.tf);
      const hNotchWeb = Math.max(0.04, (yTop - cD) - yWebLow);
      _box(gBeam, cL, hNotchWeb, b.tw, mat, [x0 + cL / 2, yWebLow + hNotchWeb / 2, 0]);"""
        if old_notch in text:
            text = text.replace(old_notch, new_notch, 1)
            notes.append("added real Bottom Cope in 3D when secondary beam >= primary beam depth")

    if "supportLabelObj" not in text:
        old_sup_bw = """      const supDims = (grp.design_result && grp.design_result.support_dims) || {};
      const realClearH = supDims.support_clear_h_mm > 80 ? supDims.support_clear_h_mm / 1000 : 0;
      const pTfEst = Math.max(0.011, (realClearH || b.d) * 0.036);
      const pD = realClearH > 0 ? (realClearH + 2 * pTfEst) : Math.max(b.d * 1.18, b.d + 0.06);
      const pBf = Math.max(0.15, Math.min(0.34, pD * 0.42));
      const pTf = Math.max(0.011, pD * 0.042);
      const pTw = Math.max(0.008, pD * 0.025);
      const pLen = Math.max(0.90, b.bf * 4.5);"""

        new_sup_bw = """      const supDims = (grp.design_result && grp.design_result.support_dims) || {};
      const realD = supDims.d_mm > 100 ? supDims.d_mm / 1000 : 0;
      const realClearH = supDims.support_clear_h_mm > 80 ? supDims.support_clear_h_mm / 1000 : 0;
      const pTf = supDims.tf_mm > 5 ? supDims.tf_mm / 1000 : Math.max(0.012, (realD || realClearH || b.d) * 0.035);
      const pD = realD > 0 ? realD : (realClearH > 0 ? (realClearH + 2 * pTf) : Math.max(b.d * 1.18, b.d + 0.06));
      const pBf = supDims.bf_mm > 60 ? supDims.bf_mm / 1000 : Math.max(0.16, Math.min(0.42, pD * 0.42));
      const pTw = supDims.support_t_mm > 4 ? supDims.support_t_mm / 1000 : Math.max(0.008, pD * 0.025);
      const pLen = Math.max(1.05, b.bf * 4.8);"""
        if old_sup_bw in text:
            text = text.replace(old_sup_bw, new_sup_bw, 1)

        old_sup_ret = "    parent.add(gSup);\n    return gSup;\n  }"
        new_sup_ret = """    parent.add(gSup);
    const supRoleFa = kind === 'BEAM_WEB' ? 'تکیه‌گاه (تیر اصلی)' : (supName === 'WALL_EMBED' ? 'تکیه‌گاه (دیوار برشی / پلیت)' : (kind === 'COL_BOX' ? 'تکیه‌گاه (ستون باکس)' : 'تکیه‌گاه (ستون H)'));
    const supDims2 = (grp.design_result && grp.design_result.support_dims) || {};
    const pDReal = supDims2.d_mm > 100 ? supDims2.d_mm / 1000 : (supDims2.support_clear_h_mm > 80 ? supDims2.support_clear_h_mm / 1000 + 0.03 : b.d * 1.15);
    const botCopeNeed = (kind === 'BEAM_WEB' && b.d >= pDReal - 0.025) ? Math.max(0.035, (b.d - pDReal) + 0.045) : 0;
    const supportLabelObj = {
      pos: [kind === 'BEAM_WEB' ? -0.02 : -0.14, kind === 'BEAM_WEB' ? (b.d / 2 + 0.05) : (hCol * 0.44), kind === 'BEAM_WEB' ? -0.36 : 0],
      text: `${supRoleFa}: ${supName}`,
      detail: kind === 'BEAM_WEB' ? `عمق تیر اصلی ≈ ${Math.round(pDReal * 1000)}mm | ضخامت جان ${supDims2.support_t_mm || '-'}mm` : `تکیه‌گاه سازه‌ای (${supName})`,
      color: '#cbd5e1',
    };
    return { group: gSup, supportLabelObj, botCopeNeed };
  }"""
        if old_sup_ret in text:
            text = text.replace(old_sup_ret, new_sup_ret, 1)

        old_call_sup = "    // ۱) تکیه‌گاه در x <= 0\n    _buildSupport(root, grp, b, M);"
        new_call_sup = "    // ۱) تکیه‌گاه در x <= 0 همراه با برچسب واضح «تکیه‌گاه (تیر اصلی / ستون)»\n    const supInfo = _buildSupport(root, grp, b, M);\n    if (supInfo && supInfo.supportLabelObj) labels.push(supInfo.supportLabelObj);\n    const botCopeM = (supInfo && supInfo.botCopeNeed) ? supInfo.botCopeNeed : 0;"
        if old_call_sup in text:
            text = text.replace(old_call_sup, new_call_sup, 1)

        text = text.replace(
            "_buildIncomingBeam(gSkew, xBeam0, beamLen, b, isCoped, copeD, copeL, M.beamSteel, grp.beam_section, grp);",
            "_buildIncomingBeam(gSkew, xBeam0, beamLen, b, isCoped, copeD, copeL, M.beamSteel, grp.beam_section, grp, botCopeM);",
        )
        text = text.replace(
            "_buildIncomingBeam(root, gapM, beamLen, b, isCoped, copeD, copeL, M.beamSteel, grp.beam_section, grp);",
            "_buildIncomingBeam(root, gapM, beamLen, b, isCoped, copeD, copeL, M.beamSteel, grp.beam_section, grp, botCopeM);",
        )

        text = text.replace(
            "text: `${grp.beam_section}${isCoped ? ' (Coped)' : ''}`",
            "text: `${grp.support_kind === 'BEAM_WEB' ? 'تیر فرعی: ' : 'تیر: '}${grp.beam_section}${isCoped ? (botCopeM > 0 ? ' (Double-Cope)' : ' (Coped)') : ''}`",
        )
        notes.append("added explicit Primary/Column vs Secondary beam labels + exact support geometry in 3D")

    return text, notes


def main() -> None:
    print("=" * 80)
    print("شفاف‌سازی کامل نمایش ۳بعدی تیپ‌های چندعضوی + انتخابگر ترکیب (تیر ← تکیه‌گاه)")
    print("=" * 80)
    _patch("design/simple_welded.py", _patch_simple_welded, check_python=True)
    _patch("grouping/simple_typifier.py", _patch_simple_typifier, check_python=True)
    _patch("ui_web/assets/index.html", _patch_html, check_python=False)
    _patch("ui_web/assets/simple_ui.js", _patch_simple_ui, check_python=False)
    _patch("ui_web/assets/simple_3d.js", _patch_simple_3d, check_python=False)
    print("=" * 80)
    print("✔ تمام شد! حالا 'python main.py' را اجرا کنید.")


if __name__ == "__main__":
    main()
