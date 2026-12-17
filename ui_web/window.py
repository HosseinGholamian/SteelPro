# -*- coding: utf-8 -*-
"""
ui_web/window.py
راه‌انداز پنجره دسکتاپ بومی ویندوز با PyWebView (بدون مرورگر، ۱۰۰٪ آفلاین و راست‌چین)
"""

from __future__ import annotations

from pathlib import Path

import webview

from ui_web.backend_api import SteelConnBridgeAPI


def run_desktop_app(debug: bool = False) -> None:
    """اجرای رابط کاربری دسکتاپ SteelConnPro v2."""
    assets_dir = Path(__file__).resolve().parent / "assets"
    index_html = assets_dir / "index.html"
    if not index_html.exists():
        raise FileNotFoundError(f"فایل رابط کاربری یافت نشد: {index_html}")

    api = SteelConnBridgeAPI()
    window = webview.create_window(
        title="SteelConnPro v2.0 — طراحی، تیپ‌بندی و بهینه‌سازی اتصالات فولادی (مبحث ۱۰)",
        url=index_html.as_uri(),
        js_api=api,
        width=1440,
        height=900,
        min_size=(1120, 700),
        background_color="#0b1120",
        text_select=True,
    )
    api.attach_window(window)

    # در ویندوز ۱۱/۱۰ از موتور داخلی WebView2 (Edge Chromium) استفاده می‌شود
    webview.start(debug=debug, gui="edgechromium")


if __name__ == "__main__":
    run_desktop_app(debug=False)