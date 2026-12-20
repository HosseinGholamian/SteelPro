# -*- coding: utf-8 -*-
"""
main.py
نقطه ورود اصلی نرم‌افزار دسکتاپ SteelConnPro v2.0 (PyWebView)
"""

import sys


def main() -> None:
    if len(sys.argv) > 1 and sys.argv[1] == "--tekla-worker":
        from tekla_link.worker import main as _tekla_worker_main
        raise SystemExit(_tekla_worker_main([sys.argv[0]] + sys.argv[2:]))
    debug_flag = "--debug" in sys.argv
    from ui_web.window import run_desktop_app
    run_desktop_app(debug=debug_flag)


if __name__ == "__main__":
    main()