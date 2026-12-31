# -*- coding: utf-8 -*-
"""
tests/audit_suite.py — اسکریپت جامع تست رگرسیون، ممیزی کد و سلامت UI/UX پروژه SteelConnPro
اجرا:
  python tests/audit_suite.py --fast    (تست‌های ایستای کل کدبیس در <1 ثانیه: AST، JS، CSS، DOM، Bridge API)
  python tests/audit_suite.py           (تست‌های ایستا + تست زنده روی Snapshot برج ۳۵طبقه زاگرس)
"""
from __future__ import annotations

import ast
import py_compile
import re
import sys
import time
from collections import Counter
from pathlib import Path
from typing import List, Tuple

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "ui_web" / "assets"


def _check_js_balance(path: Path) -> Tuple[bool, str]:
    s = path.read_text(encoding="utf-8")
    i, n = 0, len(s)
    stack = []
    pairs = {"}": "{", "]": "[", ")": "("}
    line = 1
    while i < n:
        ch = s[i]
        if stack and stack[-1][0] == "`":
            if ch == "\\":
                i += 2
                continue
            if ch == "`":
                stack.pop()
                i += 1
                continue
            if ch == "$" and i + 1 < n and s[i + 1] == "{":
                stack.append(("${", line))
                i += 2
                continue
            if ch == "\n":
                line += 1
            i += 1
            continue
        if ch == "\n":
            line += 1
            i += 1
            continue
        if ch == "/" and i + 1 < n and s[i + 1] == "/":
            while i < n and s[i] != "\n":
                i += 1
            continue
        if ch == "/" and i + 1 < n and s[i + 1] == "*":
            i += 2
            while i + 1 < n and not (s[i] == "*" and s[i + 1] == "/"):
                if s[i] == "\n":
                    line += 1
                i += 1
            i += 2
            continue
        if ch == "/" and i + 1 < n and s[i + 1] not in ("/", "*"):
            prev = s[:i].rstrip()
            if prev and prev[-1] in "(=:[,!?&|":
                i += 1
                in_cls = False
                while i < n:
                    if s[i] == "\\":
                        i += 2
                        continue
                    if s[i] == "[":
                        in_cls = True
                    elif s[i] == "]":
                        in_cls = False
                    elif s[i] == "/" and not in_cls:
                        i += 1
                        break
                    i += 1
                continue
        if ch in ("'", '"'):
            q = ch
            i += 1
            while i < n:
                if s[i] == "\\":
                    i += 2
                    continue
                if s[i] == q:
                    i += 1
                    break
                if s[i] == "\n":
                    line += 1
                i += 1
            continue
        if ch == "`":
            stack.append(("`", line))
            i += 1
            continue
        if ch in "{[(":
            stack.append((ch, line))
        elif ch in "}])":
            if not stack:
                return False, f"L{line} unmatched '{ch}'"
            top, tline = stack[-1]
            if ch == "}" and top == "${":
                stack.pop()
            elif top == pairs[ch]:
                stack.pop()
            else:
                return False, f"L{line} mismatched '{ch}' vs '{top}' at L{tline}"
        i += 1
    if stack:
        return False, f"unclosed {stack[:3]}"
    return True, f"{len(s.splitlines())} lines"


def run_static_checks() -> List[str]:
    failures: List[str] = []

    # 1. Python AST + BOM + py_compile
    py_cnt = 0
    for p in sorted(ROOT.rglob("*.py")):
        if any(x in p.parts for x in ("__pycache__", "_archive_patches", "venv", ".venv")) or p.name.startswith("apply_"):
            continue
        py_cnt += 1
        raw = p.read_bytes()
        if raw.startswith(b"\xef\xbb\xbf"):
            failures.append(f"UTF-8 BOM in {p.relative_to(ROOT)}")
        try:
            ast.parse(raw.decode("utf-8"))
            py_compile.compile(str(p), doraise=True)
        except Exception as exc:
            failures.append(f"Python syntax error in {p.relative_to(ROOT)}: {exc}")
    print(f"[1/6] Python AST & Compile: {py_cnt} files checked")

    # 2. JS Syntax Balance + Cross-module export match
    js_files = sorted(ASSETS.glob("*.js"))
    mod_exports = {}
    for jf in js_files:
        ok, info = _check_js_balance(jf)
        if not ok:
            failures.append(f"JS syntax error in {jf.name}: {info}")
        txt = jf.read_text(encoding="utf-8")
        for m in re.finditer(r"window\.([A-Za-z0-9_]+)\s*=", txt):
            mname = m.group(1)
            idx_ret = txt.rfind("return {")
            keys = set()
            if idx_ret >= 0:
                for tok in re.findall(r"\b([A-Za-z_][A-Za-z0-9_]*)\s*(?=[,:\(}])", txt[idx_ret:]):
                    if tok not in ("return", "const", "let", "var", "if", "else", "true", "false", "null", "new", "function"):
                        keys.add(tok)
            mod_exports[mname] = (jf.name, keys)

    html = (ASSETS / "index.html").read_text(encoding="utf-8")
    for f in js_files + [ASSETS / "index.html"]:
        txt = f.read_text(encoding="utf-8")
        for mname, (src_fn, keys) in mod_exports.items():
            if mname == "THREE":
                continue
            for m in re.finditer(rf"\b{mname}\.([A-Za-z_][A-Za-z0-9_]*)\s*\(", txt):
                fn = m.group(1)
                if fn not in keys:
                    src_txt = (ASSETS / src_fn).read_text(encoding="utf-8")
                    if f"{mname}.{fn} =" not in src_txt:
                        failures.append(f"Broken JS call in {f.name}: {mname}.{fn}() (not exported in {src_fn})")
    print(f"[2/6] JS Balance & Exports: {len(js_files)} files, {len(mod_exports)} modules checked")

    # 3. CSS Brace Balance
    for cf in sorted(ASSETS.glob("*.css")):
        txt = cf.read_text(encoding="utf-8")
        if txt.count("{") != txt.count("}"):
            failures.append(f"Unbalanced CSS braces in {cf.name}")
    print("[3/6] CSS Brace Balance   : checked")

    # 4. Bridge API Coverage (JS/HTML -> SteelConnBridgeAPI)
    bapi_tree = ast.parse((ROOT / "ui_web" / "backend_api.py").read_text(encoding="utf-8"))
    api_methods = {
        item.name
        for node in bapi_tree.body if isinstance(node, ast.ClassDef) and node.name == "SteelConnBridgeAPI"
        for item in node.body if isinstance(item, ast.FunctionDef)
    }
    called = set()
    for f in js_files + [ASSETS / "index.html"]:
        for m in re.finditer(r"(?:pywebview\.api\.|_call\s*\(\s*['\"])([A-Za-z0-9_]+)", f.read_text(encoding="utf-8")):
            called.add(m.group(1))
    missing_api = sorted(called - api_methods)
    for fn in missing_api:
        failures.append(f"Missing Bridge API method in backend_api.py: {fn}")
    print(f"[4/6] Bridge API Coverage : {len(called)} calls matched against {len(api_methods)} backend methods")

    # 5. HTML Duplicate IDs + Navigation Integrity + Loaded Scripts
    ids = re.findall(r'\bid=["\']([^"\']+)["\']', html)
    for k, v in Counter(ids).items():
        if v > 1:
            failures.append(f"Duplicate DOM id in index.html: #{k} ({v} times)")
    loaded_js = set(re.findall(r'<script[^>]+src=["\']([^"\']+)["\']', html))
    for jf in js_files:
        if jf.name not in loaded_js:
            failures.append(f"Unloaded JS file in index.html: {jf.name}")
    data_pages = set(re.findall(r'data-page=["\']([^"\']+)["\']', html))
    dom_pages = set(re.findall(r'id=["\']page-([^"\']+)["\']', html))
    for mp in sorted(data_pages - dom_pages):
        failures.append(f"data-page='{mp}' has no matching #page-{mp} section")
    print(f"[5/6] HTML DOM Integrity  : {len(dom_pages)} pages, {len(ids)} unique IDs, {len(loaded_js)} scripts")

    # 6. Light Mode & UXPro Integrity
    if "rgba(15,23,42," in html:
        failures.append("Hardcoded dark rgba(15,23,42,...) still present in index.html")
    ux_txt = (ASSETS / "ux_workbench_pro.js").read_text(encoding="utf-8")
    for tid in re.findall(r"\{\s*id:\s*'([^']+)'", ux_txt):
        if f'id="{tid}"' not in html:
            failures.append(f"UXPro TABLE_TARGETS id not found in index.html: {tid}")
    for nid in re.findall(r"nativeSearch:\s*'([^']+)'", ux_txt):
        if f'id="{nid}"' not in html:
            failures.append(f"UXPro nativeSearch id not found in index.html: {nid}")
    print("[6/6] UI/UX & Light Mode  : checked")
    return failures


def run_live_zagros_smoke() -> List[str]:
    failures: List[str] = []
    snap_path = ROOT / "Report" / "snapshot_phase1_test.json"
    if not snap_path.exists():
        print("[SKIP] Report/snapshot_phase1_test.json not found — skipping live ZAGROS smoke test.")
        return failures
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from core.models import StructuralModelSnapshot
    from ui_web.backend_api import SteelConnBridgeAPI

    t0 = time.perf_counter()
    api = SteelConnBridgeAPI()
    api.snapshot = StructuralModelSnapshot.load_json(snap_path)

    for sid in ("rigid", "base_plate", "bracing", "scwb", "panel_zone"):
        r = api.run_pipeline_step(sid)
        if not r.get("ok") or not r["data"].get("step_ok") or r["data"].get("payload") is None:
            failures.append(f"Pipeline step '{sid}' failed or returned empty payload: {r.get('error')}")
    h = api.get_project_health_summary()
    if not h.get("ok"):
        failures.append(f"get_project_health_summary failed: {h.get('error')}")
    else:
        mods = {m["id"]: m for m in h["data"]["modules"]}
        if mods["panel_zone"]["max_dcr"] <= 0.0:
            failures.append("Panel Zone max_dcr is 0.000 (pz_dcr regression!)")
        if mods["simple_bolted"]["sub_tab"] != "des-bolted":
            failures.append("simple_bolted sub_tab regression!")
        if mods["continuous"]["sub_tab"] != "des-continuous":
            failures.append("continuous sub_tab regression!")
    if api.typ_summary and api.typ_summary.types:
        tid0 = api.typ_summary.types[0].type_id
        rc = api.recheck_rigid_connection_manual(tid0, {})
        if not rc.get("ok"):
            failures.append(f"recheck_rigid_connection_manual({tid0}) failed: {rc.get('error')}")
    t_s = time.perf_counter()
    sr_t = api.search_project_entities("BFP", 10)
    sr_m = api.search_project_entities("C49", 10)
    dt_s_ms = (time.perf_counter() - t_s) * 1000.0
    if not sr_t.get("ok") or not sr_t["data"]["items"]:
        failures.append(f"search_project_entities('BFP') returned no hits: {sr_t}")
    if not sr_m.get("ok") or not sr_m["data"]["items"]:
        failures.append(f"search_project_entities('C49') returned no hits: {sr_m}")
    dlv_r = api.get_deliverable_readiness()
    if not dlv_r.get("ok") or int(dlv_r["data"].get("ready_count", 0)) < 5:
        failures.append(f"get_deliverable_readiness unexpected: {dlv_r}")
    pb = api.pin_project_baseline("AuditBase")
    if not pb.get("ok"):
        failures.append(f"pin_project_baseline failed: {pb}")
    if api.typ_summary and api.typ_summary.types:
        tid_w = api.typ_summary.types[0].type_id
        rc_w = api.recheck_rigid_connection_manual(tid_w, {"tp_mm": 35})
        if not rc_w.get("ok") or "weight" not in rc_w["data"] or rc_w["data"]["weight"]["total_weight_kg"] <= 0:
            failures.append(f"recheck weight missing/zero on {tid_w}: {rc_w}")
    bd = api.get_project_baseline_diff()
    if not bd.get("ok") or not bd["data"].get("has_baseline"):
        failures.append(f"get_project_baseline_diff failed: {bd}")
    api.clear_project_baseline()
    print(f"[LIVE] ZAGROS 5-module Pipeline + Health + Recheck/Weight + Ctrl+K ({dt_s_ms:.1f}ms) + Deliverables ({dlv_r['data']['ready_count']}/9) + BaselineCompare completed in {time.perf_counter() - t0:.2f}s")
    return failures


def main() -> None:
    fast_only = "--fast" in sys.argv
    print("=" * 90)
    print(f"SteelConnPro Audit & Regression Suite ({'FAST STATIC' if fast_only else 'FULL STATIC + ZAGROS LIVE'})")
    print("=" * 90)
    errs = run_static_checks()
    if not fast_only:
        errs.extend(run_live_zagros_smoke())
    print("=" * 90)
    if errs:
        print(f"FAILED — {len(errs)} issue(s) found:")
        for e in errs:
            print("  ✖", e)
        sys.exit(1)
    print("✔ ALL AUDIT & REGRESSION CHECKS PASSED 100%!")


if __name__ == "__main__":
    main()
