# -*- coding: utf-8 -*-
"""
apply_stair_3d_labels_fix.py
۱. ارتقای سیستم برچسب‌های ۳بعدی (three_viewers.js + style.css) به CAD Pin + Leader Line + De-Overlap + Zoom Scale
۲. افزودن محاسبه اتصال مفصلی دو سر تیر نیم‌طبقه به ستون (landing_beam_end_conn) به design/staircase
"""

from __future__ import annotations

import py_compile
import re
from pathlib import Path


def patch_file(rel_path: str, transform_fn, check_python: bool = False) -> None:
    p = Path(rel_path)
    if not p.exists():
        print(f"[SKIP] فایل یافت نشد: {rel_path}")
        return
    orig = p.read_text(encoding="utf-8")
    upd, notes = transform_fn(orig)
    if upd == orig:
        print(f"[OK  ] {rel_path}: قبلاً اعمال شده است.")
        return

    bak = p.with_suffix(p.suffix + ".lblfix.bak")
    if not bak.exists():
        bak.write_text(orig, encoding="utf-8")
    p.write_text(upd, encoding="utf-8")

    if check_python:
        try:
            py_compile.compile(str(p), doraise=True)
        except Exception as exc:
            p.write_text(orig, encoding="utf-8")
            raise RuntimeError(f"خطای سینتکس در {rel_path} (بازگردانی شد): {exc}") from exc
    print(f"[DONE] {rel_path}: {', '.join(notes)}")


NEW_LABEL_METHODS = '''    _buildLabelNodes(labels) {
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

      const camDist = this.orbit ? this.orbit.radius : this.camera.position.length();
      const baseR = (this.orbit && this.orbit.initRadius) ? this.orbit.initRadius : Math.max(1.5, camDist);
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
    }'''


def _patch_three_viewers(text: str):
    notes = []
    pat = re.compile(
        r"    _buildLabelNodes\(labels\) \{[\s\S]*?(?=\n    _render2DSvg\(\))",
        re.MULTILINE,
    )
    if "vp-leader-svg" not in text and pat.search(text):
        text = pat.sub(lambda _: NEW_LABEL_METHODS + "\n", text, count=1)
        notes.append("upgraded 3D labels to CAD Pins + Leader Lines + De-Overlap + Zoom Scaling")
    return text, notes


def _patch_css(text: str):
    notes = []
    if ".vp-leader-svg" not in text:
        old_css = (
            ".vp-3d-label {\n"
            "  position: absolute; transform: translate(-50%, -100%);\n"
            "  background: rgba(15, 23, 42, 0.86); color: #f8fafc; border: 1px solid var(--accent);\n"
            "  border-radius: 6px; padding: 2px 7px; font-family: var(--mono); font-size: 10.5px; font-weight: 700;\n"
            "  white-space: nowrap; box-shadow: 0 3px 10px rgba(0,0,0,0.35); direction: ltr;\n"
            "}"
        )
        new_css = (
            ".vp-leader-svg { position: absolute; inset: 0; pointer-events: none; overflow: visible; }\n"
            ".vp-3d-label {\n"
            "  position: absolute; transform: translate(-50%, -50%); pointer-events: auto; cursor: help;\n"
            "  background: rgba(15, 23, 42, 0.84); color: #f8fafc; border: 1px solid var(--accent);\n"
            "  border-radius: 5px; padding: 1px 6px; font-family: Tahoma, var(--mono); font-size: 9.5px; font-weight: 700;\n"
            "  white-space: nowrap; box-shadow: 0 2px 8px rgba(0,0,0,0.40); direction: rtl; opacity: 0.90;\n"
            "  transition: opacity 0.15s, background 0.15s;\n"
            "}\n"
            ".vp-3d-label:hover { opacity: 1; background: rgba(15, 23, 42, 0.98); z-index: 25; }"
        )
        if old_css in text:
            text = text.replace(old_css, new_css, 1)
            notes.append("styled compact CAD callouts + leader SVG")
        else:
            text += "\n" + new_css + "\n"
            notes.append("appended compact CAD callout CSS")
    return text, notes


def _patch_connections_py(text: str):
    notes = []
    if "landing_beam_end_conn:" not in text:
        text = text.replace(
            "    detail_p6_sliding: SeismicSlidingDetailP6\n",
            "    detail_p6_sliding: SeismicSlidingDetailP6\n"
            "    landing_beam_end_conn: Optional[DoubleAngleWeldDetail] = None\n",
            1,
        )
        text = text.replace(
            '            "detail_p6_sliding": self.detail_p6_sliding.to_dict(),',
            '            "detail_p6_sliding": self.detail_p6_sliding.to_dict(),\n'
            '            "landing_beam_end_conn": self.landing_beam_end_conn.to_dict() if self.landing_beam_end_conn else None,',
            1,
        )
        text = text.replace(
            "def design_all_stair_connections(\n"
            "    cfg: StairConfigInput,\n"
            "    arch: StairArchitectureResult,\n"
            "    stringer: StringerDesignResult,\n"
            ") -> StairConnectionsBundle:",
            "def design_all_stair_connections(\n"
            "    cfg: StairConfigInput,\n"
            "    arch: StairArchitectureResult,\n"
            "    stringer: StringerDesignResult,\n"
            "    landing_beam: Any = None,\n"
            ") -> StairConnectionsBundle:",
            1,
        )
        text = text.replace(
            "    return StairConnectionsBundle(\n"
            "        primary_type=cfg.support_connection_type.upper(),\n"
            "        detail1_double_angle=det1,\n"
            "        detail2_box_skew=det2,\n"
            "        detail4_shear_wall=det4,\n"
            "        detail_footing=det_f,\n"
            "        detail_p6_sliding=det_p6,\n"
            "    )",
            "    lb_conn = None\n"
            "    if landing_beam is not None:\n"
            "        lb_conn = design_double_angle_connection(landing_beam.vu_max_kN, landing_beam.profile_name, cfg)\n"
            '        lb_conn.conn_code = "DETAIL LB-COL"\n'
            '        lb_conn.title_fa = "اتصال مفصلی دو سر تیر نیم‌طبقه (پاگرد میانی) به ستون‌های اصلی"\n'
            "    return StairConnectionsBundle(\n"
            "        primary_type=cfg.support_connection_type.upper(),\n"
            "        detail1_double_angle=det1,\n"
            "        detail2_box_skew=det2,\n"
            "        detail4_shear_wall=det4,\n"
            "        detail_footing=det_f,\n"
            "        detail_p6_sliding=det_p6,\n"
            "        landing_beam_end_conn=lb_conn,\n"
            "    )",
            1,
        )
        notes.append("added landing-beam-to-column hinged connection design")
    return text, notes


def _patch_engine_py(text: str):
    notes = []
    old_c = "    connections = design_all_stair_connections(cfg, arch, stringer)"
    new_c = "    connections = design_all_stair_connections(cfg, arch, stringer, landing_beam=landing_beam)"
    if old_c in text:
        text = text.replace(old_c, new_c, 1)
        notes.append("passed landing_beam to design_all_stair_connections")
    return text, notes


def main() -> None:
    print("=" * 76)
    print("ارتقای لیبل‌های ۳بعدی (Pin + Leader + De-Overlap + Zoom) + محاسبه اتصال تیر پاگرد به ستون")
    print("=" * 76)
    patch_file("ui_web/assets/three_viewers.js", _patch_three_viewers, check_python=False)
    patch_file("ui_web/assets/style.css", _patch_css, check_python=False)
    patch_file("design/staircase/connections.py", _patch_connections_py, check_python=True)
    patch_file("design/staircase/engine.py", _patch_engine_py, check_python=True)
    print("=" * 76)
    print("تمام! حالا 'python main.py' را اجرا کنید.")


if __name__ == "__main__":
    main()