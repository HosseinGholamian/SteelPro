# -*- coding: utf-8 -*-
"""
main.py
نقطه ورود اصلی نرم‌افزار دسکتاپ SteelConnPro v2.0 (PyWebView)
"""

import sys


def main() -> None:
    debug_flag = "--debug" in sys.argv
    from ui_web.window import run_desktop_app
    run_desktop_app(debug=debug_flag)


if __name__ == "__main__":
    main()