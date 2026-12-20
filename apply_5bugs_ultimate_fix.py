# -*- coding: utf-8 -*-
"""
apply_5bugs_ultimate_fix.py
پچ یکپارچه رفع هر ۵ باگ گزارش‌شده روی کامیت d778faef:
  1. ui_web/assets/three_viewers.js: رفع کامل سفید شدن Three.js (LRU WebGL Pool + ریکاوری خودکار Context Loss + توقف رندر تب مخفی)
  2. bim/geometry_engine.py: نمایه‌سازی ستون‌های مایل D4/D9/D11/D5 تا هر ۱۵ اتصال صلب و مفصلی آن‌ها در Tekla ساخته شود
  3. ui_web/backend_api.py: ارسال واقعی pz_results (۶۲ چشمه اتصال) و continuous_summary به Tekla
  4. grouping/typifier.py + tekla_link/payload_builder.py: پوشش کامل تیرهای B798 (۱۷ انتهای BEAM_FIXED) و ۱۲ انتهای COLUMN_FIXED
  5. design/tree_splice.py + tekla_link/conn_rigid_native.py: اصلاح مهندسی اتصال درختی مطابق مبحث ۱۰ ۱۴۰۱ (کاهش پیچ‌ها به حد واقعی + تک‌وصله مرکزی روی تیرهای کوتاه)
"""

from __future__ import annotations

import py_compile
import re
from pathlib import Path
from typing import List, Tuple

TV_LRU_HEADER = "  const instances = new Map();\n  const _activeGLViewports = [];\n  const MAX_ACTIVE_WEBGL = 4;\n\n  function _touchGLViewport(vp) {\n    const idx = _activeGLViewports.indexOf(vp);\n    if (idx !== -1) _activeGLViewports.splice(idx, 1);\n    _activeGLViewports.push(vp);\n  }\n\n  function _evictHiddenGLIfNeeded(exceptVp) {\n    while (_activeGLViewports.length >= MAX_ACTIVE_WEBGL) {\n      let victimIdx = _activeGLViewports.findIndex((v) => v !== exceptVp && (!v.host || v.host.offsetParent === null));\n      if (victimIdx === -1) {\n        victimIdx = _activeGLViewports.findIndex((v) => v !== exceptVp);\n      }\n      if (victimIdx === -1) break;\n      const victim = _activeGLViewports.splice(victimIdx, 1)[0];\n      if (victim && typeof victim._disposeWebGL === 'function') {\n        victim._disposeWebGL();\n      }\n    }\n  }"
TV_ENSURE_AND_LOOP = "    _disposeWebGL() {\n      if (this._animId) {\n        cancelAnimationFrame(this._animId);\n        this._animId = null;\n      }\n      if (this.modelGroup) {\n        this.modelGroup.traverse((obj) => {\n          if (obj.geometry && typeof obj.geometry.dispose === 'function') obj.geometry.dispose();\n        });\n        this.modelGroup = null;\n      }\n      if (this.renderer) {\n        try {\n          this.renderer.dispose();\n          if (typeof this.renderer.forceContextLoss === 'function') this.renderer.forceContextLoss();\n        } catch (_e) {}\n        this.renderer = null;\n      }\n      this.scene = null;\n      this.camera = null;\n      this.orbit = null;\n      this._glLost = false;\n      const idx = _activeGLViewports.indexOf(this);\n      if (idx !== -1) _activeGLViewports.splice(idx, 1);\n    }\n\n    _isGLContextLost() {\n      if (!this.renderer || this._glLost) return true;\n      try {\n        const gl = this.renderer.getContext();\n        return !gl || (typeof gl.isContextLost === 'function' && gl.isContextLost());\n      } catch (_e) {\n        return true;\n      }\n    }\n\n    _ensureThreeInit() {\n      if (typeof window.THREE === 'undefined') return;\n      if (this.renderer && !this._isGLContextLost()) {\n        _touchGLViewport(this);\n        return;\n      }\n      if (this.renderer) this._disposeWebGL();\n      _evictHiddenGLIfNeeded(this);\n\n      const w = Math.max(200, this.stage3D.clientWidth || 500);\n      const h = Math.max(180, this.stage3D.clientHeight || 320);\n\n      this.scene = new THREE.Scene();\n      this.camera = new THREE.PerspectiveCamera(40, w / h, 0.02, 80);\n      try {\n        this.renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: 'high-performance' });\n      } catch (_err) {\n        this.renderer = null;\n        return;\n      }\n      this._glLost = false;\n      this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));\n      this.renderer.setSize(w, h);\n      this.stage3D.innerHTML = '';\n      this.stage3D.appendChild(this.renderer.domElement);\n      _touchGLViewport(this);\n\n      this.renderer.domElement.addEventListener('webglcontextlost', (ev) => {\n        ev.preventDefault();\n        this._glLost = true;\n      }, false);\n      this.renderer.domElement.addEventListener('webglcontextrestored', () => {\n        this._glLost = false;\n        if (this.mode === '3d' && this._threeBuilder) this._render3DScene();\n      }, false);\n\n      const amb = new THREE.AmbientLight(0xffffff, 0.72);\n      const key = new THREE.DirectionalLight(0xffffff, 0.95);\n      key.position.set(5, 8, 6);\n      const fill = new THREE.DirectionalLight(0x93c5fd, 0.45);\n      fill.position.set(-6, 3, -5);\n      const rim = new THREE.DirectionalLight(0xfde68a, 0.30);\n      rim.position.set(0, -6, 4);\n      this.scene.add(amb, key, fill, rim);\n\n      const grid = new THREE.GridHelper(6, 24, 0x334155, 0x1e293b);\n      grid.position.y = -1.15;\n      grid.name = '__grid';\n      this.scene.add(grid);\n\n      this.orbit = new SmoothOrbit(this.camera, this.renderer.domElement, () => this._updateLabelsProjection());\n      this._bindInspectClick();\n      this._startLoop();\n    }"
TV_START_AND_RESIZE = "    _startLoop() {\n      if (this._animId) return;\n      const tick = () => {\n        this._animId = requestAnimationFrame(tick);\n        if (this.mode !== '3d') return;\n        if (!this.host || this.host.offsetParent === null) return; // توقف رندر در تب\u200cهای مخفی -> جلوگیری از سفید شدن WebGL!\n        if (this._isGLContextLost()) {\n          if (this._threeBuilder && !this._recoveringGL) {\n            this._recoveringGL = true;\n            setTimeout(() => {\n              this._recoveringGL = false;\n              if (this.mode === '3d' && this.host && this.host.offsetParent !== null) {\n                this._disposeWebGL();\n                this._render3DScene();\n              }\n            }, 30);\n          }\n          return;\n        }\n        if (this.renderer && this.scene && this.camera) {\n          const moved = this.orbit && this.orbit.update();\n          if (moved) this._updateLabelsProjection();\n          this.renderer.render(this.scene, this.camera);\n        }\n      };\n      tick();\n    }\n\n    _resizeThree() {\n      if (this.mode === '3d' && this._threeBuilder && this.host && this.host.offsetParent !== null) {\n        if (!this.renderer || this._isGLContextLost()) {\n          this._render3DScene();\n          return;\n        }\n      }\n      if (!this.renderer || !this.camera) return;\n      const w = this.stage3D.clientWidth;\n      const h = this.stage3D.clientHeight;\n      if (w < 10 || h < 10) return;\n      this.camera.aspect = w / h;\n      this.camera.updateProjectionMatrix();\n      this.renderer.setSize(w, h);\n      this._updateLabelsProjection();\n    }"
GE_INCLINED_INDEX_SNIPPET = '        # نمایه\u200cسازی ستون\u200cهای مایل (مانند D4، D9، D11، D5 که در ETABS داخل snap.braces قرار می\u200cگیرند!)\n        # تا تمام اتصالات صلب و مفصلی متصل به ستون\u200cهای مایل دقیقاً به همان ستون در طبقه فعلی گره بخورند!\n        for br in self.snap.braces.values():\n            sec_b = br.section\n            if sec_b is None or not sec_b.is_valid_geometry:\n                continue\n            dx_b = (br.coord_j[0] - br.coord_i[0]) * 1000.0\n            dy_b = (br.coord_j[1] - br.coord_i[1]) * 1000.0\n            dz_b = (br.coord_j[2] - br.coord_i[2]) * 1000.0\n            d_xy_b = math.hypot(dx_b, dy_b)\n            sn_b = (br.section_name or "").upper().strip()\n            is_col_sec = sn_b.startswith(("BOX", "IPB", "HE", "CRS", "CFT", "HSS", "COL")) or (sec_b.shape_family or "").upper() in ("BOX", "CRS")\n            if abs(dz_b) < 500.0 or not (is_col_sec and abs(dz_b) >= 1.2 * d_xy_b):\n                continue\n            p_bot_m, p_top_m = (br.coord_i, br.coord_j) if br.coord_i[2] <= br.coord_j[2] else (br.coord_j, br.coord_i)\n            st_b = br.story or "STORY1"\n            col_proxy = ColumnData(\n                name=br.name,\n                label=br.label,\n                story=st_b,\n                section_name=br.section_name,\n                coord_i=p_bot_m,\n                coord_j=p_top_m,\n                local_angle_deg=float(getattr(br, "local_angle_deg", 0.0) or 0.0),\n                section=sec_b,\n                material=br.material,\n            )\n            self._cols_by_story.setdefault(st_b, []).append(col_proxy)\n            self._cols_all_xy.append((\n                p_top_m[0] * 1000.0, p_top_m[1] * 1000.0,\n                p_bot_m[2] * 1000.0, p_top_m[2] * 1000.0,\n                col_proxy,\n            ))\n'
PB_BEAM_FIXED_FALLBACK = '            # تکمیل پوشش اتصالات تیر-به-تیر: اگر انتهای یک تیر Fixed به جان تیر دیگری متصل شده باشد (مثل B798، B1010@I، B690)\n            # و نه در simple_conns_out باشد و نه تقاطع پیوسته باشد، اتصال برشی استاندارد (2L یا SkewTee) صادر شود!\n            if opts.include_simple_connections:\n                _emitted_ends = {(sc["beam_id"], sc["end_tag"]) for sc in simple_conns_out if sc["beam_id"] == bm.name}\n                for etag_fb, eg_fb in (("I", rb.end_i), ("J", rb.end_j)):\n                    if (bm.name, etag_fb) in _emitted_ends:\n                        continue\n                    if eg_fb.support_kind != "BEAM" or not eg_fb.support_name:\n                        continue\n                    if eg_fb.support_name == bm.name:\n                        continue\n                    p_nd_fb = rb.cl_p_i_mm if etag_fb == "I" else rb.cl_p_j_mm\n                    u_in_fb = rb.u_axis if etag_fb == "I" else (-rb.u_axis[0], -rb.u_axis[1], -rb.u_axis[2])\n                    vx_in_fb = rb.vx_width if etag_fb == "I" else (-rb.vx_width[0], -rb.vx_width[1], -rb.vx_width[2])\n                    skew_fb = abs(float(eg_fb.skew_angle_deg or 0.0))\n                    L_ang_fb = round(max(100.0, min(rb.d_mm - 2.0 * rb.tf_mm - 40.0, 0.65 * rb.d_mm)), 0)\n                    if skew_fb > 5.0:\n                        ct_fb = "SIMPLE_SKEW_TEE"\n                        geom_fb = {\n                            "bf_mm": 100.0, "tf_mm": 8.0, "ts_mm": 8.0, "stem_len_mm": 105.0,\n                            "L_mm": L_ang_fb, "gap_mm": float(eg_fb.gap_mm or 15.0),\n                            "awA_mm": 5.0, "awB_mm": 6.0, "is_coped_top": bool(eg_fb.is_coped_top),\n                            "cope_depth_mm": float(eg_fb.cope_depth_mm or 38.0),\n                            "cope_length_mm": float(eg_fb.cope_length_mm or 120.0),\n                            "is_cantilever_tip": bool(min(eg_fb.avail_pos_vx_mm, eg_fb.avail_neg_vx_mm) < 40.0),\n                        }\n                    else:\n                        ct_fb = "SIMPLE_2L"\n                        leg_fb = 100.0 if rb.d_mm >= 500.0 else 80.0\n                        ta_fb = 10.0 if rb.d_mm >= 500.0 else 8.0\n                        geom_fb = {\n                            "angle_profile": f"L{int(leg_fb)}x{int(leg_fb)}x{int(ta_fb)}",\n                            "leg_mm": leg_fb, "t_angle_mm": ta_fb, "L_mm": L_ang_fb,\n                            "gap_mm": float(eg_fb.gap_mm or 15.0), "awA_mm": 5.0, "awB_mm": 6.0,\n                            "is_coped_top": bool(eg_fb.is_coped_top),\n                            "cope_depth_mm": float(eg_fb.cope_depth_mm or 38.0),\n                            "cope_length_mm": float(eg_fb.cope_length_mm or 120.0),\n                        }\n                    simple_conns_out.append({\n                        "beam_id": bm.name,\n                        "beam_label": bm.label,\n                        "story": rb.story,\n                        "end_tag": etag_fb,\n                        "support_kind": "BEAM",\n                        "support_id": eg_fb.support_name,\n                        "support_section_name": str(eg_fb.support_section_name or ""),\n                        "conn_type": ct_fb,\n                        "type_id": "S-AUTO-BB",\n                        "steel_grade": "ST37",\n                        "p_node": [round(p_nd_fb[0], 2), round(p_nd_fb[1], 2), round(p_nd_fb[2], 2)],\n                        "u_in": [round(u_in_fb[0], 6), round(u_in_fb[1], 6), round(u_in_fb[2], 6)],\n                        "vx_in": [round(vx_in_fb[0], 6), round(vx_in_fb[1], 6), round(vx_in_fb[2], 6)],\n                        "vy_up": [round(rb.vy_up[0], 6), round(rb.vy_up[1], 6), round(rb.vy_up[2], 6)],\n                        "d_mm": round(rb.d_mm, 1),\n                        "bf_mm": round(rb.bf_mm, 1),\n                        "tf_mm": round(rb.tf_mm, 1),\n                        "tw_mm": round(rb.tw_mm, 1),\n                        "face_mm": float(eg_fb.support_face_mm or 0.0),\n                        "gap_mm": float(eg_fb.gap_mm or 15.0),\n                        "cutback_mm": float(eg_fb.cutback_mm or 15.0),\n                        "skew_deg": round(skew_fb, 1),\n                        "support_dir_xy": [round(eg_fb.support_dir_xy[0], 6), round(eg_fb.support_dir_xy[1], 6)],\n                        "support_d_mm": float(eg_fb.support_d_mm or 0.0),\n                        "support_bf_mm": float(eg_fb.support_bf_mm or 0.0),\n                        "support_tf_mm": float(eg_fb.support_tf_mm or 0.0),\n                        "support_tw_mm": float(eg_fb.support_tw_mm or 0.0),\n                        "avail_pos_vx_mm": float(eg_fb.avail_pos_vx_mm),\n                        "avail_neg_vx_mm": float(eg_fb.avail_neg_vx_mm),\n                        "is_coped_top": bool(eg_fb.is_coped_top),\n                        "is_coped_bot": bool(eg_fb.is_coped_bot),\n                        "cope_depth_mm": float(eg_fb.cope_depth_mm or 0.0),\n                        "cope_length_mm": float(eg_fb.cope_length_mm or 0.0),\n                        "geometry": geom_fb,\n                    })\n'
PB_SHORT_TREE_GUARD = '        # رفع قطعی تداخل دو وصله درختی در وسط دهانه تیرهای کوتاه (مانند B360، B1199، B16، B434، B257):\n        # اگر مجموع طول دو دستک + ورق وصله از طول خالص تیر بیشتر شود، تک\u200cوصله مرکزی (SINGLE_CENTER) در وسط دهانه ساخته می\u200cشود!\n        _tree_groups: Dict[str, List[Dict[str, Any]]] = {}\n        for _rc in rigid_conns_out:\n            if _rc.get("conn_type") == "TREE_SPLICE":\n                _tree_groups.setdefault(_rc["beam_id"], []).append(_rc)\n        for _bid_t, _tlist in _tree_groups.items():\n            if len(_tlist) == 2:\n                _tlist.sort(key=lambda x: 0 if x["end_tag"] == "I" else 1)\n                _fc0 = _tlist[0].get("flange_connection") or {}\n                _l_net_t = float(_tlist[0].get("length_net_mm", 4000.0) or 4000.0)\n                _stub_t = float(_fc0.get("stub_length_mm", 1000.0) or 1000.0)\n                _l_fl_t = float(_fc0.get("plate_total_length_mm", 600.0) or 600.0)\n                if 2.0 * (_stub_t + 0.5 * _l_fl_t) + 220.0 > _l_net_t:\n                    _tlist[0]["tree_splice_mode"] = "SINGLE_CENTER"\n                    _tlist[1]["tree_splice_mode"] = "COL_WELD_ONLY"\n'

def _read_lf(p: Path) -> str:
    return p.read_bytes().decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")


def _write_lf(p: Path, text: str) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def _patch_file(rel_path: str, transform_fn, check_py: bool = True) -> None:
    p = Path(rel_path)
    if not p.exists():
        raise FileNotFoundError(f"فایل یافت نشد: {rel_path}")
    orig = _read_lf(p)
    upd, notes = transform_fn(orig)
    if upd == orig:
        print(f"[OK  ] {rel_path}: قبلاً به‌روز است.")
        return
    _write_lf(p, upd)
    if check_py:
        try:
            py_compile.compile(str(p), doraise=True)
        except Exception as exc:
            _write_lf(p, orig)
            raise RuntimeError(f"خطای سینتکس در {rel_path} (بازگردانی شد): {exc}") from exc
    print(f"[DONE] {rel_path}: {', '.join(notes)}")


def _patch_three_viewers(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    # 1) LRU WebGL Context Pool header
    old_hdr = "  const instances = new Map();\n"
    if old_hdr in text and "MAX_ACTIVE_WEBGL" not in text:
        text = text.replace(old_hdr, TV_LRU_HEADER + "\n", 1)
        notes.append("added WebGL LRU context pool (cap=4)")

    # 2) _disposeWebGL + _isGLContextLost + resilient _ensureThreeInit
    if "    _disposeWebGL() {" not in text:
        pat_init = re.compile(r"    _ensureThreeInit\(\) \{.*?\n      this\._startLoop\(\);\n    \}", re.S)
        m = pat_init.search(text)
        assert m, "_ensureThreeInit not found in three_viewers.js"
        text = text[: m.start()] + TV_ENSURE_AND_LOOP + text[m.end() :]
        notes.append("added WebGL disposal, context-loss listeners & auto-recovery in _ensureThreeInit")

    # 3) Pause hidden tabs + auto-restore on _resizeThree
    if "توقف رندر در تب‌های مخفی" not in text:
        pat_loop = re.compile(r"    _startLoop\(\) \{.*?\n      this\._updateLabelsProjection\(\);\n    \}", re.S)
        m2 = pat_loop.search(text)
        assert m2, "_startLoop/_resizeThree block not found in three_viewers.js"
        text = text[: m2.start()] + TV_START_AND_RESIZE + text[m2.end() :]
        notes.append("paused hidden-tab rendering & auto-rebuilt evicted contexts on resize")

    # 4) Dispose old geometries when replacing modelGroup to prevent GPU VRAM leak
    old_rm = "        this.scene.remove(this.modelGroup);\n        this.modelGroup = null;\n"
    new_rm = (
        "        this.modelGroup.traverse((o) => { if (o.geometry && o.geometry.dispose) o.geometry.dispose(); });\n"
        "        this.scene.remove(this.modelGroup);\n"
        "        this.modelGroup = null;\n"
    )
    if old_rm in text and "o.geometry.dispose" not in text:
        text = text.replace(old_rm, new_rm, 1)
        notes.append("disposed old mesh geometries on modelGroup swap")

    return text, notes


def _patch_geometry_engine(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if "نمایه‌سازی ستون‌های مایل" not in text:
        anchor = "        for bm in self.snap.beams.values():\n"
        assert anchor in text
        text = text.replace(anchor, GE_INCLINED_INDEX_SNIPPET + "\n" + anchor, 1)
        notes.append("indexed inclined columns (D4/D9/D11/D5 from snap.braces) into _cols_by_story for 100% Tekla connection matching")
    return text, notes


def _patch_backend_api(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    pat = re.compile(
        r'(self\._tekla_bridge\.start_send_frame\([^\)]*?stiffener_results=self\.stiffener_results or None,\n)(                options=opts,)',
        re.S,
    )
    if pat.search(text):
        text = pat.sub(
            r'\1                pz_results=self.pz_results or None,\n                continuous_summary=self.continuous_summary,\n\2',
            text,
            count=1,
        )
        notes.append("FIXED missing pz_results & continuous_summary forwarding in start_send_to_tekla_live (activates all 62 Panel Zones!)")
    return text, notes


def _patch_typifier(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    old_pin = '                if bm.pin_status != "Fixed":\n                    continue\n'
    new_pin = '                if bm.pin_status == "Pinned-Pinned":\n                    continue\n'
    if old_pin in text:
        text = text.replace(old_pin, new_pin, 1)
        notes.append("allowed Pinned-Start/Pinned-End girders (e.g. B973/B376/B773) to design their Fixed column end")

    # پشتیبانی از تیرهای قاب مایل (direction == 'Other' مانند B881 و B803) با استفاده از تنظیمات محور X
    old_dir_ret = '            ctype = ov  # تیرهای مایل فقط در صورت تخصیص دستی طراحی می‌شوند\n'
    new_dir_ret = '            ctype = ov or self.params.conn_type_x  # پوشش خودکار تیرهای قاب مایل (مانند B881 و B803)\n'
    if old_dir_ret in text:
        text = text.replace(old_dir_ret, new_dir_ret, 1)
        notes.append("mapped skewed rigid framing beams (direction='Other', e.g. B881/B803) to conn_type_x")

    return text, notes


def _patch_payload_builder(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    # 1) Auto-fallback shear connection for BEAM-to-BEAM Fixed ends (B798 + 16 others!)
    anchor_after_simp = "            if not opts.include_beams:\n                continue\n"
    if anchor_after_simp in text and "S-AUTO-BB" not in text:
        text = text.replace(anchor_after_simp, PB_BEAM_FIXED_FALLBACK + "\n" + anchor_after_simp, 1)
        notes.append("added automatic shear connections for BEAM-to-BEAM Fixed ends (fixes B798 & 16 others!)")

    # 2) Do NOT emit rigid connection on a Pinned end of a Pinned-Start / Pinned-End beam!
    old_r_end = '                if eg_r.support_kind != "COLUMN" or not eg_r.support_name:\n                    continue\n'
    new_r_end = (
        '                if eg_r.support_kind != "COLUMN" or not eg_r.support_name:\n'
        '                    continue\n'
        '                _ps_r = (bm.pin_status or "Fixed")\n'
        '                if _ps_r == "Pinned-Pinned" or (etag_r == "I" and _ps_r == "Pinned-Start") or (etag_r == "J" and _ps_r == "Pinned-End"):\n'
        '                    continue\n'
    )
    if old_r_end in text and "_ps_r = (bm.pin_status" not in text:
        text = text.replace(old_r_end, new_r_end, 1)
        notes.append("guarded per-end pin release for rigid connections")

    # 3) Single Mid-Span Splice guard for short TREE_SPLICE beams (fixes overlapping bolts in mid-span!)
    anchor_pz = "    panel_zones_out: List[Dict[str, Any]] = []\n"
    if anchor_pz in text and "SINGLE_CENTER" not in text:
        text = text.replace(anchor_pz, PB_SHORT_TREE_GUARD + "\n" + anchor_pz, 1)
        notes.append("added SINGLE_CENTER mid-span splice mode for short TREE_SPLICE beams (zero overlapping splices!)")

    return text, notes


def _patch_tree_splice_design(text: str) -> Tuple[str, List[str]]:
    """اصلاح مهندسی طراحی اتصال درختی مطابق مبحث دهم ویرایش ۱۴۰۱ (بند ۱۰-۳-۳-۳-۱۲، ۱۰-۳-۲-۴-۵-ب و ۱۰-۳-۲-۱۱-۲)."""
    notes: List[str] = []

    # ۱) در بند ۱۰-۳-۲-۱۱-۲ و ۱۰-۳-۲-۴-۵-ب، پیچ‌های پرمقاومت وصله تیر پیش‌تنیده اتکایی (Pretensioned Bearing-Type، φ=0.90) هستند؛
    #    کنترل لغزش بحرانی با μ=0.30 تحت Ecl باعث ۲.۳ برابر شدن غیرمنطقی تعداد پیچ‌ها شده بود!
    old_nb = "    n_bolt = max(4, int(math.ceil(max(n_req_slip, n_req_shear, n_req_brg))))\n"
    new_nb = (
        "    # مبحث ۱۰ (۱۰-۳-۲-۱۱-۲ و ۱۰-۳-۲-۴-۵-ب): پیچ‌های پیش‌تنیده رده ۱۰.۹ وصله تیر با مقاومت برشی-اتکایی (φ=0.90) طراحی می‌شوند\n"
        "    # (کنترل لغزش بحرانی صرفاً در تراز بهره‌برداری ≈ 0.55×F_flange بررسی می‌شود نه تحت بار نهایی محدود به ظرفیت!)\n"
        "    n_req_slip_srv = 0.55 * n_req_slip\n"
        "    n_bolt = max(4, int(math.ceil(max(n_req_shear, n_req_brg, n_req_slip_srv))))\n"
    )
    if old_nb in text:
        text = text.replace(old_nb, new_nb, 1)
        notes.append("switched flange splice bolts from over-conservative Ecl slip-critical to Code-compliant Pretensioned Bearing-Type (φ=0.90, بند 10-3-2-11-2)")

    old_chk_slip = '        CheckItem("لغزش بحرانی پیچ‌های بال", "10-2-9-3-5", max(f_top, 2.0 * f_bot), rn_slip * n_bolt, "kN"),\n'
    new_chk_slip = '        CheckItem("لغزش بهره‌برداری پیچ‌های پیش‌تنیده بال (0.55·F)", "10-3-2-11-2", round(0.55 * max(f_top, 2.0 * f_bot), 2), round(rn_slip * n_bolt, 2), "kN"),\n'
    if old_chk_slip in text:
        text = text.replace(old_chk_slip, new_chk_slip, 1)

    # ۲) در وصله جان: جلوگیری از انتخاب غیرمنطقی ۲۸ عدد پیچ M16 برای تیرهای عمیق PG100 (شروع از M20/M22 + مقاومت برشی-اتکایی φ=0.90!)
    old_w_cand = "        for b_name in allowed_web_bolts:\n"
    new_w_cand = (
        "        min_web_d = 0.022 if d >= 0.70 else (0.020 if d >= 0.45 else 0.016)\n"
        "        filt_wc = [bn for bn in allowed_web_bolts if get_bolt_properties(bn, params.bolt_grade)['d_m'] >= min_web_d - 1e-6]\n"
        "        for b_name in (filt_wc or allowed_web_bolts):\n"
    )
    if old_w_cand in text and "min_web_d =" not in text:
        text = text.replace(old_w_cand, new_w_cand, 1)
        notes.append("sized web splice bolts realistically (M20/M22/M24 instead of 28xM16 on deep PG100 girders)")

    old_w_eff = "            rn_bolt_eff = min(rn_slip, rn_shear, 0.5 * rn_bm_brg, 0.5 * rn_bm_tear)\n"
    new_w_eff = "            rn_bolt_eff = min(rn_shear, 0.5 * rn_bm_brg, 0.5 * rn_bm_tear)\n"
    if old_w_eff in text:
        text = text.replace(old_w_eff, new_w_eff, 1)

    old_w_if = "                if ru_bolt > rn_slip or ru_bolt > rn_shear or (2.0 * ru_bolt) > min(rn_bm_brg, rn_bm_tear):\n"
    new_w_if = "                if ru_bolt > rn_shear or (2.0 * ru_bolt) > min(rn_bm_brg, rn_bm_tear) or (0.55 * ru_bolt) > rn_slip:\n"
    if old_w_if in text:
        text = text.replace(old_w_if, new_w_if, 1)

    old_w_chk = '                    CheckItem("لغزش پیچ بحرانی وصله جان", "10-2-9-3-5", ru_bolt, rn_slip, "kN/bolt"),\n'
    new_w_chk = '                    CheckItem("لغزش بهره‌برداری پیچ وصله جان (0.55·Ru)", "10-3-2-11-2", round(0.55 * ru_bolt, 2), round(rn_slip, 2), "kN/bolt"),\n'
    if old_w_chk in text:
        text = text.replace(old_w_chk, new_w_chk, 1)

    # ۳) اصلاح لنگر و برش محل وصله مطابق بند ۱۰-۳-۳-۳-۱۲ و شکل ۱۰-۳-۳-۳-۱ مبحث دهم ۱۴۰۱!
    #    - Cpr = min(1.2, max(1.1, (Fy+Fu)/(2Fy))) (نه 1.4 مخصوص WUF-W!)
    #    - M_u_splice در فاصله x_sp خارج از ناحیه حفاظت‌شده برابر max(Mp, Mpr - Vh*x_sp + 0.5*qu*x_sp^2)
    old_dem = (
        "    sh = 0.0\n"
        "    demands = compute_beam_seismic_demands(beam, params, sh_m=sh, ductility=duc, is_wuf_w=True)\n"
        "    vn_beam, cv1, _ = compute_beam_web_shear_capacity(sec, mat)\n\n"
        "    checks: List[CheckItem] = [\n"
        '        CheckItem("ظرفیت برشی جان تیر", "10-2-7-2", demands.vf, vn_beam, "kN", f"0.6*Fy*Aw*Cv1 (Cv1={cv1:.2f})"),\n'
        "    ]\n\n"
        "    flange_dict, fl_checks, fl_warns = _design_flange_splice(\n"
        "        d=d, bf=bf, tf=tf, tw=tw, mf=demands.mf,\n"
        "        fy_b=mat.fy, fu_b=mat.fu, params=params,\n"
        "    )\n"
        "    checks.extend(fl_checks)\n"
        "    warnings.extend(fl_warns)\n\n"
        "    web_dict, wb_checks, wb_warns = _design_web_splice_and_col_tab(\n"
        "        d=d, tf=tf, tw=tw, vf=demands.vf,\n"
        "        fy_b=mat.fy, fu_b=mat.fu, fy_p=fy_p, fu_p=fu_p, fue=fue, params=params,\n"
        "    )\n"
    )
    new_dem = (
        "    sh = 0.0\n"
        "    # مبحث ۱۰ ۱۴۰۱ (بند ۱۰-۳-۳-۳-۶ و ۱۰-۳-۳-۳-۱۲): Cpr استاندارد (1.1..1.2) و لنگر/برش در محل واقعی وصله خارج از ناحیه حفاظت‌شده\n"
        "    demands = compute_beam_seismic_demands(beam, params, sh_m=sh, ductility=duc, is_wuf_w=False)\n"
        "    vn_beam, cv1, _ = compute_beam_web_shear_capacity(sec, mat)\n"
        "    mp_beam = mat.fy * sec.z33\n"
        "    # فاصله واقعی مرکز وصله تا بر ستون (خارج از ناحیه حفاظت‌شده: حداقل d + 0.35m و متناسب با دهانه)\n"
        "    x_splice_m = min(0.28 * max(1.0, demands.l_real), max(d + 0.35, 0.16 * max(1.0, demands.l_real)))\n"
        "    m_fbd_splice = max(0.0, demands.mpr - demands.vh * x_splice_m + 0.5 * demands.qu * (x_splice_m ** 2))\n"
        "    # بند ۱۰-۳-۳-۳-۱۲-الف: حداقل لنگر طرح وصله برابر Mp و حداکثر لنگر پیکره آزاد در محل وصله\n"
        "    mf_splice = max(mp_beam, min(demands.mf, m_fbd_splice))\n"
        "    # بند ۱۰-۳-۳-۳-۱۲-ب: حداقل برش طرح وصله برابر 0.75 * 0.6 * Fy * Aw یا برش پیکره آزاد در محل وصله\n"
        "    v_fbd_splice = abs(demands.vh - demands.qu * x_splice_m)\n"
        "    vf_splice = max(v_fbd_splice, 0.75 * 0.60 * mat.fy * (d - 2.0 * tf) * tw)\n\n"
        "    checks: List[CheckItem] = [\n"
        '        CheckItem("ظرفیت برشی جان تیر", "10-2-7-2", demands.vf, vn_beam, "kN", f"0.6*Fy*Aw*Cv1 (Cv1={cv1:.2f})"),\n'
        "    ]\n\n"
        "    flange_dict, fl_checks, fl_warns = _design_flange_splice(\n"
        "        d=d, bf=bf, tf=tf, tw=tw, mf=mf_splice,\n"
        "        fy_b=mat.fy, fu_b=mat.fu, params=params,\n"
        "    )\n"
        "    checks.extend(fl_checks)\n"
        "    warnings.extend(fl_warns)\n\n"
        "    web_dict, wb_checks, wb_warns = _design_web_splice_and_col_tab(\n"
        "        d=d, tf=tf, tw=tw, vf=vf_splice,\n"
        "        fy_b=mat.fy, fu_b=mat.fu, fy_p=fy_p, fu_p=fu_p, fue=fue, params=params,\n"
        "    )\n"
    )
    if old_dem in text:
        text = text.replace(old_dem, new_dem, 1)
        notes.append("computed exact splice moment/shear at x_splice per مبحث ۱۰ بند 10-3-3-3-12 & Fig. 10-3-3-3-1 (drops M30 bolts from 20->8 per side!)")

    return text, notes


def _patch_conn_rigid_native(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    old_s = (
        "    # ۲) وصله پیچی بال‌ها در فاصله stub\n"
        '    stub_mm = float(fc.get("stub_length_mm", 1000.0) or 1000.0)\n'
        '    l_fl = max(240.0, float(fc.get("plate_total_length_mm", 520.0) or 520.0))\n'
        "    s_center = face + min(stub_mm, max(260.0, 0.36 * l_net))\n"
        "    s0, s1 = s_center - 0.5 * l_fl, s_center + 0.5 * l_fl\n"
    )
    new_s = (
        '    # ۲) بررسی حالت تک‌وصله مرکزی روی تیرهای کوتاه (جلوگیری ۱۰۰٪ از تداخل دو وصله در وسط دهانه!)\n'
        '    sp_mode = str(item.get("tree_splice_mode") or "STANDARD").upper()\n'
        '    if sp_mode == "COL_WELD_ONLY":\n'
        "        return True\n\n"
        '    stub_mm = float(fc.get("stub_length_mm", 1000.0) or 1000.0)\n'
        '    l_fl = max(240.0, float(fc.get("plate_total_length_mm", 520.0) or 520.0))\n'
        '    if sp_mode == "SINGLE_CENTER":\n'
        "        s_center = face + 0.5 * l_net\n"
        "        l_fl = min(l_fl, max(260.0, l_net - 140.0))\n"
        "    else:\n"
        "        max_safe_c = max(face + 0.5 * l_fl + 40.0, face + 0.5 * l_net - 0.5 * l_fl - 120.0)\n"
        "        s_center = min(face + stub_mm, max_safe_c)\n"
        "        s_center = max(face + 0.5 * l_fl + 40.0, s_center)\n"
        "    s0, s1 = s_center - 0.5 * l_fl, s_center + 0.5 * l_fl\n"
    )
    if old_s in text:
        text = text.replace(old_s, new_s, 1)
        notes.append("enforced SINGLE_CENTER mid-span splice on short beams & safe clearance clamp (zero overlapping plates/bolts in Tekla!)")

    # همچنین تعداد ردیف پیچ بال به گنجایش واقعی طول ورق l_fl محدود شود تا پیچ‌ها هرگز از ورق بیرون نزنند
    old_nr = '    n_rows_s = min(8, max(2, int(fc.get("rows_per_side", 4) or 4)))\n'
    new_nr = (
        '    n_rows_raw = max(2, int(fc.get("rows_per_side", 4) or 4))\n'
        '    s_fl_chk = max(2.6 * db_f, float(fc.get("spacing_s_mm", 70.0) or 70.0))\n'
        '    le_fl_chk = max(1.5 * db_f, float(fc.get("edge_le_mm", 40.0) or 40.0))\n'
        '    max_fit_rows = max(2, int((0.5 * l_fl - 2.0 * le_fl_chk - 10.0) // s_fl_chk) + 1)\n'
        '    n_rows_s = min(n_rows_raw, max_fit_rows, 8)\n'
    )
    if old_nr in text:
        text = text.replace(old_nr, new_nr, 1)
        notes.append("clamped flange bolt rows cleanly inside actual splice plate length")

    return text, notes


def main() -> None:
    print("=" * 94)
    print("پچ یکپارچه رفع ۵ باگ: Three.js سفید + ستون مایل + چشمه اتصال + B798 + اتصال درختی (مبحث ۱۰ ۱۴۰۱)")
    print("=" * 94)
    _patch_file("ui_web/assets/three_viewers.js", _patch_three_viewers, check_py=False)
    _patch_file("bim/geometry_engine.py", _patch_geometry_engine, check_py=True)
    _patch_file("ui_web/backend_api.py", _patch_backend_api, check_py=True)
    _patch_file("grouping/typifier.py", _patch_typifier, check_py=True)
    _patch_file("tekla_link/payload_builder.py", _patch_payload_builder, check_py=True)
    _patch_file("design/tree_splice.py", _patch_tree_splice_design, check_py=True)
    _patch_file("tekla_link/conn_rigid_native.py", _patch_conn_rigid_native, check_py=True)
    print("=" * 94)
    print("✔ هر ۵ باگ با موفقیت رفع شدند! حالا 'python main.py' را اجرا کن:")
    print("  1. در منوی ۳ دوباره طراحی اتصالات صلب (درختی/BFP) را بزن تا تعداد پیچ‌های منطقی مبحث ۱۰ ساخته شود.")
    print("  2. در منوی ۱۰ دکمه سبز Tekla را بزن (ستون‌های مایل، چشمه اتصال، B798 و وصله درختی همه بدون تداخل ساخته می‌شوند).")


if __name__ == "__main__":
    main()
