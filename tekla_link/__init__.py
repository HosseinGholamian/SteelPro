# -*- coding: utf-8 -*-
"""
tekla_link/__init__.py
پکیج مستقل اتصال مستقیم به Tekla Structures Open API (کاملاً جدا از پوشه bim/ IFC4).
اجرای هر عملیات در زیرپروسس مجزا برای پایداری روی همه نسخه‌های Tekla (2019 تا 2026+) و جلوگیری از هنگ UI.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from typing import Any, Dict, Optional, Sequence

from core.logger import get_logger
from core.models import StructuralModelSnapshot
from tekla_link.payload_builder import TeklaTransferOptions, build_tekla_frame_payload, save_tekla_payload


def _worker_base_cmd() -> list[str]:
    """ساخت دستور اجرای worker سازگار با هر دو حالت اجرای عادی پایتون و خروجی PyInstaller (.exe)."""
    if getattr(sys, "frozen", False):
        return [sys.executable, "--tekla-worker"]
    return [sys.executable, "-m", "tekla_link.worker"]


def ping_tekla_live(custom_bin_dir: str = "") -> Dict[str, Any]:
    """بررسی سریع وضعیت اتصال زنده به پنجره باز Tekla Structures (در زیرپروسس امن)."""
    tmp_dir = Path(tempfile.gettempdir()) / "steelconnpro_tekla"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    res_p = tmp_dir / f"ping_{os.getpid()}.json"
    if res_p.exists():
        res_p.unlink(missing_ok=True)

    cmd = _worker_base_cmd() + ["ping", str(res_p)]
    if custom_bin_dir:
        cmd.append(custom_bin_dir)

    creationflags = 0x08000000 if os.name == "nt" else 0
    try:
        subprocess.run(cmd, capture_output=True, text=True, timeout=18, creationflags=creationflags)
        if res_p.exists():
            return json.loads(res_p.read_text(encoding="utf-8"))
        return {"ok": False, "connected": False, "error": "پاسخی از زیرپروسس Tekla دریافت نشد."}
    except subprocess.TimeoutExpired:
        return {"ok": False, "connected": False, "error": "زمان انتظار برای اتصال به Tekla به پایان رسید."}
    except Exception as exc:
        return {"ok": False, "connected": False, "error": str(exc)}


def scan_tekla_manual_edits(
    snap: StructuralModelSnapshot,
    project_name: str,
    action: str = "SCAN",
    selected_stories: Optional[Sequence[str]] = None,
    column_splice_summary: Optional[Any] = None,
    custom_bin_dir: str = "",
) -> Dict[str, Any]:
    """اسکن اصلاحات دستی در مدل باز Tekla و قفل/بازکردن قفل قطعات (در زیرپروسس امن)."""
    opts = TeklaTransferOptions(
        story_filter="ALL" if not selected_stories else ",".join(str(s) for s in selected_stories),
        selected_stories=list(selected_stories or []),
        include_grid=False,
        include_columns=True,
        include_beams=True,
        include_braces=True,
        include_roof_caps=False,
        include_simple_connections=False,
        include_rigid_connections=False,
        include_panel_zones=False,
        include_continuous_connections=False,
        include_gussets=False,
        include_fly_braces=False,
        include_web_stiffeners=False,
        include_staircase=False,
        include_base_plates=False,
        include_column_splices=bool(column_splice_summary is not None),
        include_slabs=False,
        align_tos=True,
    )
    # در حالت SCAN یا LOCK_MODIFIED کل طبقات را به عنوان مرجع مقایسه تولید می‌کنیم تا تمام اعضای مدل Tekla بررسی شوند
    act_u = str(action or "SCAN").strip().upper()
    if act_u in ("SCAN", "LOCK_MODIFIED"):
        opts.story_filter = "ALL"
        opts.selected_stories = []

    payload = build_tekla_frame_payload(
        snap=snap,
        project_name=project_name,
        column_splice_summary=column_splice_summary,
        options=opts,
    )
    tmp_dir = Path(tempfile.gettempdir()) / "steelconnpro_tekla"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    pl_p = save_tekla_payload(payload, tmp_dir / f"scan_payload_{os.getpid()}.json")
    res_p = tmp_dir / f"scan_result_{os.getpid()}.json"
    res_p.unlink(missing_ok=True)

    cmd = _worker_base_cmd() + ["scan_edits", str(pl_p), str(res_p), act_u]
    if custom_bin_dir:
        cmd.append(custom_bin_dir)

    creationflags = 0x08000000 if os.name == "nt" else 0
    try:
        subprocess.run(cmd, capture_output=True, text=True, timeout=45, creationflags=creationflags)
        if res_p.exists():
            return json.loads(res_p.read_text(encoding="utf-8"))
        return {"ok": False, "error": "پاسخی از زیرپروسس اسکن Tekla دریافت نشد."}
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "زمان انتظار برای اسکن مدل Tekla به پایان رسید."}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


class TeklaLiveBridgeController:
    """مدیریت ارسال غیرمسدودکننده مدل به Tekla Structures با گزارش درصد پیشرفت زنده."""

    def __init__(self) -> None:
        self.log = get_logger("TeklaLink")
        self._job: Optional[Dict[str, Any]] = None

    def is_running(self) -> bool:
        return bool(self._job and self._job.get("running"))

    def start_send_frame(
        self,
        snap: StructuralModelSnapshot,
        project_name: str,
        typ_summary: Optional[Any] = None,
        simple_summary: Optional[Any] = None,
        simple_bolted_summary: Optional[Any] = None,
        stiffener_results: Optional[Sequence[Any]] = None,
        pz_results: Optional[Sequence[Any]] = None,
        continuous_summary: Optional[Any] = None,
        gusset_results: Optional[Sequence[Any]] = None,
        bracing_summary: Optional[Any] = None,
        beam_bracing_results: Optional[Sequence[Any]] = None,
        stair_package: Optional[Any] = None,
        stair_packages: Optional[Sequence[Any]] = None,
        composite_beam_layouts: Optional[Dict[str, Dict[str, Any]]] = None,
        base_plate_summary: Optional[Any] = None,
        column_splice_summary: Optional[Any] = None,
        options: Optional[TeklaTransferOptions] = None,
        custom_bin_dir: str = "",
        worker_cmd: str = "send_frame",
        preferred_simple_mode: str = "AUTO",
    ) -> Dict[str, Any]:
        if self.is_running():
            return {"ok": False, "error": "عملیات ارسال به Tekla هم‌اکنون در حال اجرا است."}

        opts = options or TeklaTransferOptions()
        payload = build_tekla_frame_payload(
            snap=snap,
            project_name=project_name,
            typ_summary=typ_summary,
            simple_summary=simple_summary,
            simple_bolted_summary=simple_bolted_summary,
            stiffener_results=stiffener_results,
            pz_results=pz_results,
            continuous_summary=continuous_summary,
            gusset_results=gusset_results,
            bracing_summary=bracing_summary,
            beam_bracing_results=beam_bracing_results,
            stair_package=stair_package,
            stair_packages=stair_packages,
            composite_beam_layouts=composite_beam_layouts,
            base_plate_summary=base_plate_summary,
            column_splice_summary=column_splice_summary,
            options=opts,
            preferred_simple_mode=preferred_simple_mode,
        )

        work_dir = Path("Report") / "TeklaLink"
        work_dir.mkdir(parents=True, exist_ok=True)
        payload_p = save_tekla_payload(payload, work_dir / "tekla_transfer.json")
        prog_p = work_dir / "tekla_progress.json"
        res_p = work_dir / "tekla_result.json"
        for f in (prog_p, res_p):
            f.unlink(missing_ok=True)

        job_state: Dict[str, Any] = {
            "running": True,
            "done": False,
            "pct": 1,
            "msg": f"آماده‌سازی ارسال {len(payload['columns'])} ستون، {len(payload['beams'])} تیر و {len(payload['braces'])} مهاربند به Tekla...",
            "prog_path": str(prog_p),
            "res_path": str(res_p),
            "payload_path": str(payload_p),
            "error": None,
            "stats": None,
        }
        self._job = job_state

        def _runner() -> None:
            cmd = _worker_base_cmd() + [worker_cmd, str(payload_p), str(prog_p), str(res_p)]
            if custom_bin_dir:
                cmd.append(custom_bin_dir)
            creationflags = 0x08000000 if os.name == "nt" else 0
            try:
                proc = subprocess.run(cmd, capture_output=True, text=True, creationflags=creationflags)
                if res_p.exists():
                    out = json.loads(res_p.read_text(encoding="utf-8"))
                    if out.get("ok"):
                        job_state["stats"] = out.get("stats")
                        job_state["pct"] = 100
                        st = out.get("stats") or {}
                        sc = st.get("simple_connections") or {}
                        sc_txt = (
                            f" | اتصال مفصلی:{sc.get('built_ends',0)} (Cope:{sc.get('cope_cuts',0)}، "
                            f"نبشی:{sc.get('angles',0)}، ورق:{sc.get('plates',0)}، پیچ:{sc.get('bolt_groups',0)}، جوش:{sc.get('welds',0)})"
                            if sc else ""
                        )
                        re_txt = f" | بازاستفاده اسکلت:{st.get('reused_members',0)}" if st.get("reused_members", 0) > 0 else ""
                        rc = st.get("rigid_and_pz") or {}
                        rc_txt = f" | صلب:{rc.get('rigid_built',0)}، چشمه:{rc.get('pz_joints_built',0)} (ورق:{rc.get('rigid_plates',0)+rc.get('pz_plates',0)}، RBS:{rc.get('rbs_cuts',0)}، سوراخ دسترسی:{rc.get('weld_access_cuts',0)})" if rc else ""
                        cc = st.get("continuous_connections") or {}
                        cc_txt = f" | پیوسته:{cc.get('built_crossings',0)} (Alt1:{cc.get('alt1_built',0)}، Alt2:{cc.get('alt2_built',0)})" if cc else ""
                        bf = st.get("bracing_and_flybrace") or {}
                        bf_txt = f" | گاست:{bf.get('gussets_built',0)}، Fly-Brace:{bf.get('flybraces_built',0)}، سخت‌کننده:{bf.get('web_stiff_plates',0)}" if bf else ""
                        sl = st.get("floor_slabs") or {}
                        sl_txt = f" | سقف({sl.get('slab_system','')}):{sl.get('concrete_plates',0)} پنل" if sl.get("concrete_plates", 0) > 0 else ""
                        str_s = st.get("staircases") or {}
                        str_txt = f" | راهپله:{str_s.get('story_flights_built',0)} طبقه (شمشیری:{str_s.get('stringer_segments',0)}، پله:{str_s.get('slabs_and_steps',0)})" if str_s.get("story_flights_built", 0) > 0 else ""
                        job_state["msg"] = (
                            f"✔ Tekla {st.get('tekla_version','')} تکمیل شد "
                            f"(ستون:{st.get('columns',0)}، تیر:{st.get('beams',0)}، مهاربند:{st.get('braces',0)}{re_txt}{sc_txt}{rc_txt}{cc_txt}{bf_txt}{sl_txt}{str_txt})"
                        )
                        self.log.info(job_state["msg"])
                    else:
                        job_state["error"] = out.get("error") or "خطای نامشخص در اتصال به Tekla"
                        self.log.error(f"خطا در ارسال به Tekla: {job_state['error']}")
                else:
                    job_state["error"] = (proc.stderr or proc.stdout or "پروسس Tekla بدون خروجی متوقف شد.").strip()
                    self.log.error(f"خطا در زیرپروسس Tekla: {job_state['error']}")
            except Exception as exc:
                job_state["error"] = str(exc)
                self.log.error(f"خطا در اجرای زیرپروسس Tekla: {exc}")
            finally:
                job_state["running"] = False
                job_state["done"] = True

        th = threading.Thread(target=_runner, name="TeklaLinkRunner", daemon=True)
        th.start()
        return {
            "ok": True,
            "started": True,
            "payload_path": str(payload_p),
            "counts": {
                "columns": len(payload["columns"]),
                "beams": len(payload["beams"]),
                "braces": len(payload["braces"]),
                "roof_caps": len(payload["roof_caps"]),
                "simple_connections": len(payload.get("simple_connections") or []),
                "rigid_connections": len(payload.get("rigid_connections") or []),
                "panel_zones": len(payload.get("panel_zones") or []),
                "continuous_connections": len(payload.get("continuous_connections") or []),
                "gusset_plates": len(payload.get("gusset_plates") or []),
                "fly_braces": len(payload.get("fly_braces") or []),
                "web_stiffeners": len(payload.get("web_stiffeners") or []),
                "floor_slabs": len(payload.get("floor_slabs") or []),
                "staircases": len(payload.get("staircases") or []),
            },
        }

    def poll(self) -> Dict[str, Any]:
        j = self._job
        if not j:
            return {"running": False, "done": False, "pct": 0, "msg": "", "error": None, "stats": None}
        # خواندن آخرین درصد پیشرفت نوشته‌شده توسط زیرپروسس
        if j.get("running"):
            pp = Path(j["prog_path"])
            if pp.exists():
                try:
                    d = json.loads(pp.read_text(encoding="utf-8"))
                    j["pct"] = int(d.get("pct", j["pct"]))
                    if d.get("msg"):
                        j["msg"] = str(d["msg"])
                except Exception:
                    pass
        return {
            "running": bool(j.get("running", False)),
            "done": bool(j.get("done", False)),
            "pct": int(j.get("pct", 0)),
            "msg": str(j.get("msg", "")),
            "error": j.get("error"),
            "stats": j.get("stats"),
        }


__all__ = [
    "TeklaTransferOptions",
    "TeklaLiveBridgeController",
    "build_tekla_frame_payload",
    "save_tekla_payload",
    "ping_tekla_live",
    "scan_tekla_manual_edits",
]
