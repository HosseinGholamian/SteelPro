# -*- coding: utf-8 -*-
"""
apply_threejs_ui.py
ارتقای خودکار و ایمن رابط کاربری دسکتاپ SteelConnPro به نمایشگر ۳بعدی Three.js:
  ۱. دانلود نسخه آفلاین three.min.js در ui_web/assets/vendor/three.min.js
  ۲. افزودن اسکریپت Three.js و three_viewers.js به ui_web/assets/index.html
  ۳. افزودن استایل‌های HUD، تمام‌صفحه (Fullscreen) و پنل کشویی غیرفعال ویرایش ابعاد به ui_web/assets/style.css
  ۴. اتصال تمام ویوها در ui_web/assets/app.js به موتور ThreeViewers
"""

from __future__ import annotations

import urllib.request
from pathlib import Path


THREE_CDN_URLS = [
    "https://cdn.jsdelivr.net/npm/three@0.134.0/build/three.min.js",
    "https://unpkg.com/three@0.134.0/build/three.min.js",
]

EXTRA_CSS_BLOCK = '''
/* ==================== Three.js 3D Viewport, HUD, Fullscreen & Edit Drawer ==================== */
.vp-host { position: relative; overflow: hidden; user-select: none; }
.vp-stage-3d { width: 100%; height: 100%; cursor: grab; display: none; }
.vp-stage-3d:active { cursor: grabbing; }
.vp-stage-3d canvas { display: block; width: 100% !important; height: 100% !important; }
.vp-stage-2d { width: 100%; height: 100%; display: flex; align-items: center; justify-content: center; cursor: grab; }
.vp-stage-2d:active { cursor: grabbing; }
.vp-stage-2d svg { width: 100%; height: 100%; display: block; }

.vp-labels-layer { position: absolute; inset: 0; pointer-events: none; overflow: hidden; z-index: 4; }
.vp-3d-label {
  position: absolute; transform: translate(-50%, -100%);
  background: rgba(15, 23, 42, 0.86); color: #f8fafc; border: 1px solid var(--accent);
  border-radius: 6px; padding: 2px 7px; font-family: var(--mono); font-size: 10.5px; font-weight: 700;
  white-space: nowrap; box-shadow: 0 3px 10px rgba(0,0,0,0.35); direction: ltr;
}

.vp-hud {
  position: absolute; top: 8px; left: 8px; right: 8px; z-index: 12;
  display: flex; justify-content: flex-end; pointer-events: none;
}
.vp-hud-group {
  pointer-events: auto; display: inline-flex; flex-wrap: wrap; align-items: center; gap: 4px;
  background: rgba(15, 23, 42, 0.78); backdrop-filter: blur(8px);
  border: 1px solid rgba(148, 163, 184, 0.28); border-radius: 9px; padding: 4px 6px;
}
body.light .vp-hud-group { background: rgba(255, 255, 255, 0.88); border-color: rgba(100, 116, 139, 0.35); }
.vp-btn {
  border: 1px solid transparent; background: transparent; color: var(--text);
  font-family: var(--font); font-size: 11px; font-weight: 700; padding: 3px 7px;
  border-radius: 6px; cursor: pointer; transition: 0.15s;
}
.vp-btn:hover { background: rgba(56, 189, 248, 0.18); color: var(--accent); }
.vp-btn.active { background: var(--accent); color: #0b1120; }
.vp-sep { width: 1px; height: 15px; background: var(--border); margin: 0 2px; }

.vp-host.is-fullscreen {
  position: fixed !important; inset: 14px !important; width: auto !important; height: auto !important;
  min-height: 0 !important; z-index: 940 !important; border: 2px solid var(--accent);
  box-shadow: 0 24px 80px rgba(0, 0, 0, 0.75); border-radius: 14px;
}
body.has-fs-viewer::before {
  content: ''; position: fixed; inset: 0; background: rgba(2, 6, 23, 0.78); backdrop-filter: blur(4px); z-index: 930;
}

.vp-edit-drawer {
  position: absolute; top: 48px; right: 10px; bottom: 10px; width: 255px; z-index: 15;
  background: rgba(15, 23, 42, 0.92); backdrop-filter: blur(10px);
  border: 1px solid var(--border); border-radius: 10px; padding: 10px;
  display: none; flex-direction: column; gap: 8px; overflow-y: auto;
  box-shadow: 0 12px 32px rgba(0, 0, 0, 0.45);
}
body.light .vp-edit-drawer { background: rgba(255, 255, 255, 0.95); }
.vp-edit-drawer.open { display: flex; }
.edit-drawer-head { display: flex; align-items: center; justify-content: space-between; font-size: 12px; font-weight: 800; color: var(--accent); border-bottom: 1px solid var(--border); padding-bottom: 6px; }
.edit-drawer-note { font-size: 10.5px; line-height: 1.55; color: var(--warn); background: var(--warn-bg); border: 1px solid rgba(245, 158, 11, 0.35); border-radius: 7px; padding: 6px 8px; }
.edit-drawer-fields { display: flex; flex-direction: column; gap: 6px; flex: 1; }
.edit-row { display: flex; align-items: center; justify-content: space-between; gap: 6px; font-size: 11px; color: var(--muted); }
.edit-row input { width: 82px; padding: 4px 6px; font-size: 11.5px; opacity: 0.72; cursor: not-allowed; }
.edit-drawer-actions { display: flex; gap: 6px; padding-top: 6px; border-top: 1px solid var(--border); }
'''


def download_three_offline() -> None:
    vendor = Path("ui_web/assets/vendor")
    vendor.mkdir(parents=True, exist_ok=True)
    target = vendor / "three.min.js"
    if target.exists() and target.stat().st_size > 200_000:
        print(f"[OK  ] فایل آفلاین Three.js موجود است: {target}")
        return
    for url in THREE_CDN_URLS:
        try:
            print(f"[INFO] در حال دانلود نسخه آفلاین Three.js از {url} ...")
            req = urllib.request.Request(url, headers={"User-Agent": "SteelConnPro/2.0"})
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = resp.read()
            if len(data) > 200_000:
                target.write_bytes(data)
                print(f"[DONE] نسخه آفلاین Three.js ذخیره شد ({len(data):,} بایت): {target}")
                return
        except Exception as exc:
            print(f"[WARN] دانلود از {url} ناموفق: {exc}")
    print("[WARN] دانلود آفلاین انجام نشد؛ از لینک CDN داخل index.html استفاده خواهد شد.")


def patch_file(rel_path: str, transform_fn) -> None:
    p = Path(rel_path)
    if not p.exists():
        print(f"[SKIP] فایل یافت نشد: {rel_path}")
        return
    orig = p.read_text(encoding="utf-8")
    upd, notes = transform_fn(orig)
    if upd == orig:
        print(f"[OK  ] {rel_path}: قبلاً اعمال شده است.")
        return
    bak = p.with_suffix(p.suffix + ".3d.bak")
    if not bak.exists():
        bak.write_text(orig, encoding="utf-8")
    p.write_text(upd, encoding="utf-8")
    print(f"[DONE] {rel_path}: {', '.join(notes)}")


def _patch_html(text: str):
    notes = []
    if "three_viewers.js" not in text:
        old_scripts = '<script src="svg_drawers.js"></script>\n<script src="app.js"></script>'
        new_scripts = (
            '<script src="vendor/three.min.js" onerror="var s=document.createElement(\'script\');s.src=\'https://cdn.jsdelivr.net/npm/three@0.134.0/build/three.min.js\';document.head.appendChild(s);"></script>\n'
            '<script src="svg_drawers.js"></script>\n'
            '<script src="three_viewers.js"></script>\n'
            '<script src="app.js"></script>'
        )
        if old_scripts in text:
            text = text.replace(old_scripts, new_scripts, 1)
            notes.append("Added Three.js (offline+CDN fallback) & three_viewers.js")
    if "پیش‌نمایش ۲بعدی برش عرضی مقطع" in text:
        text = text.replace("پیش‌نمایش ۲بعدی برش عرضی مقطع", "پیش‌نمایش ۳بعدی / ۲بعدی مقطع")
        notes.append("Updated section preview title")
    if "شماتیک ۲بعدی و جزئیات کنترل‌های تیپ" in text:
        text = text.replace("شماتیک ۲بعدی و جزئیات کنترل‌های تیپ", "نمای ۳بعدی / ۲بعدی و جزئیات کنترل‌های تیپ")
        notes.append("Updated connection viewer title")
    return text, notes


def _patch_css(text: str):
    notes = []
    if ".vp-host.is-fullscreen" not in text:
        text = text.rstrip() + "\n" + EXTRA_CSS_BLOCK
        notes.append("Added 3D HUD, Fullscreen & Edit Drawer CSS")
    return text, notes


def _patch_app_js(text: str):
    notes = []
    replacements = [
        (
            "$('secPreviewSvg').innerHTML = SVGDrawers.drawSection(it);",
            "ThreeViewers.showSection('secPreviewSvg', it);",
            "secPreview 3D (catalog)",
        ),
        (
            "function previewCustomSection() { $('secPreviewSvg').innerHTML = SVGDrawers.drawSection(readCustomSpec()); }",
            "function previewCustomSection() { ThreeViewers.showSection('secPreviewSvg', readCustomSpec()); }",
            "secPreview 3D (custom)",
        ),
        (
            "$('connSvgBox').innerHTML = SVGDrawers.drawConnection(grp);",
            "ThreeViewers.showConnection('connSvgBox', grp);",
            "connViewer 3D + Edit Drawer",
        ),
        (
            "$('scwbSvgBox').innerHTML = SVGDrawers.drawSCWB(row);",
            "ThreeViewers.showSCWB('scwbSvgBox', row);",
            "scwbViewer 3D",
        ),
        (
            "$('pzSvgBox').innerHTML = SVGDrawers.drawPanelZone(row);",
            "ThreeViewers.showPanelZone('pzSvgBox', row);",
            "panelZoneViewer 3D",
        ),
        (
            "if ($('gussetSvgBox')) $('gussetSvgBox').innerHTML = SVGDrawers.drawGussetPlate(g);",
            "if ($('gussetSvgBox')) ThreeViewers.showGusset('gussetSvgBox', g);",
            "gussetViewer 3D",
        ),
        (
            "if ($('ebfSvgBox')) $('ebfSvgBox').innerHTML = SVGDrawers.drawEBFLink(d, req);",
            "if ($('ebfSvgBox')) ThreeViewers.showEBFLink('ebfSvgBox', d, req);",
            "ebfLinkViewer 3D",
        ),
        (
            "    const host = $('cutMapSvg');\n    host.innerHTML = SVGDrawers.drawCutMap(d);\n    bindTooltips(host);",
            "    ThreeViewers.show2DZoomable('cutMapSvg', SVGDrawers.drawCutMap(d), (el) => bindTooltips(el));",
            "cutMap Zoom/Pan + Fullscreen",
        ),
        (
            "    const host = $('floorPlanSvg');\n    host.innerHTML = res.html;\n    bindTooltips(host);\n    attachPlanPanZoom(host);",
            "    ThreeViewers.show2DZoomable('floorPlanSvg', res.html, (el) => bindTooltips(el));",
            "floorPlan Fullscreen + unified Zoom/Pan",
        ),
        (
            "  function resetPlanZoom() {\n    if (!state.planBaseVB) return;\n    state.planCurVB = { ...state.planBaseVB };\n    applyPlanVB();\n  }",
            "  function resetPlanZoom() {\n    ThreeViewers.resetView('floorPlanSvg');\n  }",
            "resetPlanZoom hook",
        ),
    ]
    for old_s, new_s, lbl in replacements:
        if old_s in text:
            text = text.replace(old_s, new_s, 1)
            notes.append(lbl)
    return text, notes


def main() -> None:
    print("=" * 74)
    print("ارتقای نمایشگرهای SteelConnPro به Three.js 3D + تمام‌صفحه + زوم")
    print("=" * 74)
    download_three_offline()
    patch_file("ui_web/assets/index.html", _patch_html)
    patch_file("ui_web/assets/style.css", _patch_css)
    patch_file("ui_web/assets/app.js", _patch_app_js)
    print("=" * 74)
    print("تمام! حالا 'python main.py' را اجرا کنید.")


if __name__ == "__main__":
    main()