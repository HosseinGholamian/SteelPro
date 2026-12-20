# -*- coding: utf-8 -*-
"""
apply_word_sync_hotfix.py
پچ کوتاه و ایمن UTF-8 (بدون وابستگی به کپی-پیست فارسی در PowerShell):
  1. reports/continuous_word.py: تبدیل _add_continuous_omml_calcs به b.add_mathcad_block (رفع AttributeError)
  2. design/tree_splice.py: ثبت Mf_splice_kNm، Vf_splice_kN و x_splice_m در demands (Idempotent)
  3. reports/word_exporter.py: همگام‌سازی معادله OMML نیروی بال وصله درختی با M_u,sp در محل واقعی وصله
"""

from __future__ import annotations

import py_compile
import re
from pathlib import Path

NEW_CONT_OMML_FN = 'def _add_continuous_omml_calcs(b: _CalcDocBuilder, grp: Any) -> None:\n    """درج معادلات مهندسی بومی Word (OMML — Cambria Math) در کادر دو\u200cستونه MathCAD."""\n    dr = grp.design_result\n    if dr is None:\n        return\n    g = dr.geometry or {}\n    c = dr.calcs or {}\n    d_eff = float(c.get("d_eff_mm", 500.0) or 500.0)\n    ff = float(c.get("ff_flange_kN", 100.0) or 100.0)\n    mu = float(grp.governing_mu_kNm or 0.0)\n    b_top = float(g.get("top_plate_width_mm", 200.0) or 200.0)\n    t_top = float(g.get("top_plate_thk_mm", 30.0) or 30.0)\n    fy_p = float(dr.fy_plate_mpa or 240.0)\n    phi_pn = 0.90 * fy_p * b_top * t_top / 1000.0\n    aw_t = float(g.get("aw_top_mm", 8.0) or 8.0)\n    lw_t = float(g.get("top_plate_ext_mm", 300.0) or 300.0)\n    fue = float(dr.fue_main_mpa or 480.0)\n    phi_rw = 0.75 * 0.60 * fue * 0.707 * aw_t * (2.0 * lw_t + b_top) / 1000.0\n\n    b.add_step_banner("۱. نیروی کششی/فشاری بال و طراحی ورق پیوستگی بال فوقانی (مبحث ۱۰ — LRFD)", f"Ff = {ff:.1f} kN")\n    b.add_mathcad_block([\n        (\n            "نیروی کششی/فشاری بال تیر عبوری (مبحث ۱۰)",\n            _mv("F", "f") + _mr(" = ") + _mfrac(_mv("M", "u"), _mv("d", "eff"))\n            + _mr(" = ") + _mfrac(_mr(f"{mu:.1f}×1000"), _mr(f"{d_eff:.1f}"))\n            + _mr(f" = {ff:.2f} kN"),\n            f"Ff = {ff:.1f} kN",\n            None,\n        ),\n        (\n            "تسلیم کششی ورق پیوستگی بال فوقانی (AISC J4.1)",\n            _mr("φ") + _mv("P", "n") + _mr(f" = 0.90×{fy_p:.0f}×({b_top:.0f}×{t_top:.0f})×10⁻³ = {phi_pn:.1f} kN"),\n            f"D/C = {ff / max(1e-6, phi_pn):.3f}",\n            phi_pn >= ff,\n        ),\n        (\n            f"مقاومت جوش گوشه ورق بال فوقانی ({dr.electrode_main}, aw={aw_t:.0f}mm)",\n            _mr("φ") + _mv("R", "nw") + _mr(f" = 0.75×0.60×{fue:.0f}×0.707×{aw_t:.0f}×")\n            + _mparen(_mr(f"2×{lw_t:.0f} + {b_top:.0f}")) + _mr(f" = {phi_rw:.1f} kN"),\n            f"D/C = {ff / max(1e-6, phi_rw):.3f}",\n            phi_rw >= ff,\n        ),\n    ])\n'

def _read_lf(p: Path) -> str:
    return p.read_bytes().decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")


def _write_py(p: Path, orig: str, upd: str, label: str) -> None:
    if upd == orig:
        print(f"[OK  ] {p}: قبلاً به‌روز است.")
        return
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write(upd)
    try:
        py_compile.compile(str(p), doraise=True)
    except Exception as exc:
        with open(p, "w", encoding="utf-8", newline="\n") as f:
            f.write(orig)
        raise RuntimeError(f"خطای سینتکس در {p} (بازگردانی شد): {exc}") from exc
    print(f"[DONE] {p}: {label}")


def main() -> None:
    print("=" * 86)
    print("اعمال هات‌فیکس Word (OMML MathCAD اتصال پیوسته + همگام‌سازی M_u,sp وصله درختی)")
    print("=" * 86)

    # ۱) اصلاح reports/continuous_word.py (جایگزینی کل بدنه _add_continuous_omml_calcs با تکیه‌گاه ASCII)
    p_cw = Path("reports/continuous_word.py")
    if p_cw.exists():
        orig = _read_lf(p_cw)
        if "add_omml_equation(" in orig:
            pat = re.compile(r"def _add_continuous_omml_calcs\(.*?(?=\n\ndef add_continuous_beam_chapter\()", re.S)
            m = pat.search(orig)
            assert m, "تابع _add_continuous_omml_calcs در reports/continuous_word.py یافت نشد!"
            upd = orig[: m.start()] + NEW_CONT_OMML_FN.rstrip() + orig[m.end() :]
            _write_py(p_cw, orig, upd, "switched _add_continuous_omml_calcs to b.add_mathcad_block")
        else:
            print(f"[OK  ] {p_cw}: قبلاً به‌روز است.")
    else:
        print(f"[SKIP] {p_cw} وجود ندارد.")

    # ۲) تکمیل demands در design/tree_splice.py (Idempotent)
    p_ts = Path("design/tree_splice.py")
    if p_ts.exists():
        orig = _read_lf(p_ts)
        upd = orig
        if '"Mf_splice_kNm"' not in upd:
            old1 = '            "Vf_kN": round(demands.vf, 2),\n'
            new1 = (
                '            "Vf_kN": round(demands.vf, 2),\n'
                '            "x_splice_m": round(x_splice_m, 3),\n'
                '            "Mf_splice_kNm": round(mf_splice, 2),\n'
                '            "Vf_splice_kN": round(vf_splice, 2),\n'
            )
            assert old1 in upd, "خط Vf_kN در design/tree_splice.py یافت نشد!"
            upd = upd.replace(old1, new1, 1)
        _write_py(p_ts, orig, upd, "saved x_splice_m, Mf_splice_kNm, Vf_splice_kN in demands")

    # ۳) همگام‌سازی معادله OMML وصله درختی در reports/word_exporter.py (با تکیه‌گاه خالص ASCII)
    p_we = Path("reports/word_exporter.py")
    if p_we.exists():
        orig = _read_lf(p_we)
        upd = orig
        if '"Mf_splice_kNm"' not in upd:
            old_tree_hdr = (
                '    elif r.conn_type == "TREE_SPLICE":\n'
                '        f_fl = float(fl.get("F_flange_kN", mf / max(0.05, (d_mm - tf_mm) / 1000.0)))\n'
            )
            new_tree_hdr = (
                '    elif r.conn_type == "TREE_SPLICE":\n'
                '        mf_sp = float(r.demands.get("Mf_splice_kNm", mf))\n'
                '        x_sp = float(r.demands.get("x_splice_m", float(fl.get("stub_length_cm", 120.0)) / 100.0))\n'
                '        f_fl = float(fl.get("F_flange_kN", mf_sp / max(0.05, (d_mm - tf_mm) / 1000.0)))\n'
            )
            assert old_tree_hdr in upd, "بلاک TREE_SPLICE در reports/word_exporter.py یافت نشد!"
            upd = upd.replace(old_tree_hdr, new_tree_hdr, 1)

            pat_eq = re.compile(
                r'                "[^"\n]+",\n'
                r'                _mv\("F", "flange"\) \+ _mr\(" = "\) \+ _mfrac\(_mv\("M", "f"\), _mv\("d"\) \+ _mr\(" - "\) \+ _mv\("t", "f"\)\)\n'
                r'                \+ _mr\(" = "\) \+ _mfrac\(_mr\(f"\{mf:\.2f\}"\), _mr\(f"\{\(d_mm - tf_mm\)/1000:\.3f\}"\)\) \+ _mr\(f" = \{f_fl:\.2f\} kN"\),\n'
            )
            m_eq = pat_eq.search(upd)
            assert m_eq, "معادله F_flange در reports/word_exporter.py یافت نشد!"
            rep_eq = (
                '                f"نیروی کل بال در محل وصله (x={x_sp:.2f}m — بند ۱۰-۳-۳-۳-۱۲)",\n'
                '                _mv("F", "flange") + _mr(" = ") + _mfrac(_mv("M", "u,sp"), _mv("d") + _mr(" - ") + _mv("t", "f"))\n'
                '                + _mr(" = ") + _mfrac(_mr(f"{mf_sp:.2f}"), _mr(f"{(d_mm - tf_mm)/1000:.3f}")) + _mr(f" = {f_fl:.2f} kN"),\n'
            )
            upd = upd[: m_eq.start()] + rep_eq + upd[m_eq.end() :]
        _write_py(p_we, orig, upd, "synced TREE_SPLICE OMML equation with Mf_splice_kNm at x_splice")

    print("=" * 86)
    print("✔ تمام اصلاحات Word و اتصال درختی با موفقیت اعمال و کامپایل شدند! حالا 'python main.py' را اجرا کن.")


if __name__ == "__main__":
    main()
