# -*- coding: utf-8 -*-
"""
ui_web/backend_api.py
لایه پل (Bridge) میان هسته پایتون SteelConnPro و پنجره دسکتاپ PyWebView:
  - کاملاً Thread-Safe و COM-Safe برای عملیات ETABS
  - خروجی‌های ساختاریافته JSON برای ۸ منوی مستقل رابط کاربری
  - شامل سرویس نقشه پلان طبقات (Floor Plan)، شماتیک SCWB/PanelZone، بهینه‌ساز پرت و کاتالوگ ۷گروهی Pre-Processor
"""

from __future__ import annotations

import threading
import traceback
from collections import deque
from dataclasses import asdict
from pathlib import Path
from typing import Any, Deque, Dict, List, Optional

from config.catalogs import BOLT_ORDER, STANDARD_PLATE_THICKNESS_MM
from config.project_config import ProjectConfig
from core.etabs_client import EtabsClient
from core.extractors import ModelExtractor, auto_map_loads
from core.injector import EtabsInjector, SectionSpec
from core.logger import (
    get_diagnostics,
    get_logger,
    register_gui_log_callback,
    setup_logging,
)
from core.model_cloner import SeismicModelCloner, SubModelConfig
from core.models import LoadMapping, MaterialProps, SectionGeometry, StructuralModelSnapshot
from design.beam_stiffeners import BeamWebReinforcementResult, analyze_beam_stiffeners_all
from design.beam_bracing import BeamBracingResult, design_beam_bracing_all, design_beam_bracing_single
from design.bracing import (
    DetectedBracedNode,
    GussetPlateDesignResult,
    design_ebf_link,
    design_gusset_plate,
    detect_braced_bays,
)
from design.panel_zone import JointPanelZoneResult, design_panel_zone_all_joints
from design.scwb import JointSCWBResult, check_scwb_all_joints
from design.staircase import (
    StairBoxExtraction, StairConfigInput, StairMaterialLayer, StaircaseDesignPackage,
    compute_stair_architecture, compute_stair_loading, extract_stair_box_from_plan,
    get_default_material_layers, run_full_staircase_design,
)
from grouping.nesting_optimizer import NestingOptimizer, ProjectBOMReport
from design.simple_welded import SimpleWeldedConfig
from grouping.simple_typifier import SimpleTypificationSummary, SimpleWeldedTypifier
from design.simple_bolted import SimpleBoltedConfig
from grouping.simple_bolted_typifier import SimpleBoltedTypificationSummary, SimpleBoltedTypifier
from grouping.typifier import (
    ConnectionTypifier,
    TypificationSummary,
    optimize_typification_for_waste,
)
from reports.excel_exporter import export_full_excel_report, export_simple_bolted_excel
from reports.word_exporter import export_calculation_book_docx
from reports.staircase_word import export_staircase_word_docx
from reports.simple_word import export_simple_word_docx
from reports.simple_bolted_word import export_simple_bolted_word_docx
from reports.dxf.exporter import DXFPackageOptions, export_dxf_package
from bim.ifc4_exporter import IFC4ExportOptions, export_model_to_ifc4
from reports.dxf.sheet_staircase import export_staircase_dxf
from reports.dxf.sheet_simple_connections import export_simple_connections_dxf
from reports.dxf.sheet_simple_bolted import export_simple_bolted_dxf


def _ok(data: Any = None, message: str = "") -> Dict[str, Any]:
    return {"ok": True, "data": data, "message": message}


def _err(exc: Exception | str) -> Dict[str, Any]:
    return {"ok": False, "error": str(exc)}


_GLOBAL_COM_LOCK = threading.Lock()


class _ComContext:
    """مدیریت ایمن و تک‌ترد (Serialized) ارتباط COM با ETABS برای جلوگیری از خطاهای هم‌زمانی و Undo."""

    def __enter__(self):
        _GLOBAL_COM_LOCK.acquire()
        self._init = False
        try:
            import comtypes
            comtypes.CoInitialize()
            self._init = True
        except Exception:
            pass
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        try:
            if self._init:
                try:
                    import comtypes
                    comtypes.CoUninitialize()
                except Exception:
                    pass
        finally:
            _GLOBAL_COM_LOCK.release()


class SteelConnBridgeAPI:
    """کلاس API در دسترس JavaScript داخل پنجره دسکتاپ PyWebView."""

    def __init__(self) -> None:
        setup_logging()
        self.log = get_logger("WebAPI")
        self._window: Any = None
        self._lock = threading.Lock()

        # وضعیت مشترک پروژه
        self.config: ProjectConfig = ProjectConfig()
        self.snapshot: Optional[StructuralModelSnapshot] = None
        self.typ_summary: Optional[TypificationSummary] = None
        self.simple_summary: Optional[SimpleTypificationSummary] = None
        self.simple_bolted_summary: Optional[SimpleBoltedTypificationSummary] = None
        self.continuous_summary: Optional[Any] = None
        self.pz_results: List[JointPanelZoneResult] = []
        self.scwb_results: List[JointSCWBResult] = []
        self.stiffener_results: List[BeamWebReinforcementResult] = []
        self.braced_nodes: List[DetectedBracedNode] = []
        self.gusset_results: List[GussetPlateDesignResult] = []
        self.bracing_summary: Optional[Any] = None
        self.beam_bracing_results: List[BeamBracingResult] = []
        self.composite_floor_report: Optional[Any] = None
        self.base_plate_summary: Optional[Any] = None
        self.column_splice_summary: Optional[Any] = None
        self.bom_report: Optional[ProjectBOMReport] = None
        self.stair_extraction: Optional[StairBoxExtraction] = None
        self.stair_package: Optional[StaircaseDesignPackage] = None
        self.staircases: Dict[str, Dict[str, Any]] = {}
        self.active_stair_id: str = "STAIR-1"
        self._active_simple_mode: str = "AUTO"
        from tekla_link import TeklaLiveBridgeController
        self._tekla_bridge = TeklaLiveBridgeController()

        # داده‌های موقت صفحه اتصال (پیش از استخراج کامل)
        self._etabs_info: Dict[str, Any] = {}
        self._available_patterns: Dict[str, str] = {}
        self._available_cases: List[str] = []
        self._available_combos: List[str] = []

        # بافر لاگ زنده برای نمایش در کنسول پایین پنجره
        self._log_buffer: Deque[Dict[str, Any]] = deque(maxlen=400)
        self._log_seq: int = 0
        register_gui_log_callback(self._capture_log)
        self.log.info("هسته دسکتاپ SteelConnPro v2 آماده به کار است.")

    def attach_window(self, window: Any) -> None:
        self._window = window

    def _capture_log(self, level: str, msg: str) -> None:
        with self._lock:
            self._log_seq += 1
            self._log_buffer.append({"seq": self._log_seq, "level": level, "text": msg})

    # ==========================================================================
    # ۱. وضعیت کلی، لاگ زنده، دیباگ و دیالوگ‌های فایل بومی ویندوز
    # ==========================================================================
    def get_initial_state(self) -> Dict[str, Any]:
        return _ok({
            "config": self._serialize_config(),
            "bolt_order": list(BOLT_ORDER),
            "std_plates": list(STANDARD_PLATE_THICKNESS_MM),
            "has_snapshot": self.snapshot is not None,
            "snapshot_summary": self._get_snapshot_summary(),
            "etabs_info": self._etabs_info,
        })

    def poll_logs(self, after_seq: int = 0) -> Dict[str, Any]:
        with self._lock:
            items = [x for x in self._log_buffer if x["seq"] > int(after_seq)]
            last_seq = self._log_seq
        return _ok({"items": items, "last_seq": last_seq})

    def clear_logs(self) -> Dict[str, Any]:
        with self._lock:
            self._log_buffer.clear()
        return _ok()

    def get_diagnostics_report(self) -> Dict[str, Any]:
        diag = get_diagnostics()
        return _ok({
            "summary_text": diag.summary_text(),
            "items": diag.to_list(),
        })

    def _open_file_dialog(self, title: str, file_types: tuple) -> Optional[str]:
        if self._window is None:
            return None
        import webview
        res = self._window.create_file_dialog(webview.OPEN_DIALOG, allow_multiple=False, file_types=file_types)
        if res and len(res) > 0:
            return str(res[0])
        return None

    def _save_file_dialog(self, default_name: str, file_types: tuple) -> Optional[str]:
        if self._window is None:
            return None
        import webview
        res = self._window.create_file_dialog(webview.SAVE_DIALOG, save_filename=default_name, file_types=file_types)
        if isinstance(res, (list, tuple)):
            return str(res[0]) if res else None
        return str(res) if res else None

    def _folder_dialog(self) -> Optional[str]:
        if self._window is None:
            return None
        import webview
        res = self._window.create_file_dialog(webview.FOLDER_DIALOG)
        if isinstance(res, (list, tuple)):
            return str(res[0]) if res else None
        return str(res) if res else None

    def _serialize_config(self) -> Dict[str, Any]:
        return {
            "project_name": self.config.project_name,
            "design": asdict(self.config.design),
            "load_mapping": asdict(self.config.load_mapping),
        }

    def _get_snapshot_summary(self) -> Optional[Dict[str, Any]]:
        s = self.snapshot
        if s is None:
            return None
        valid_sec = sum(1 for sec in s.sections.values() if sec.is_valid_geometry)
        fixed_b = sum(1 for b in s.beams.values() if b.pin_status == "Fixed")
        stories = self._get_sorted_stories()
        return {
            "filename": Path(s.model_filename).name if s.model_filename else "Snapshot.json",
            "full_path": s.model_filename,
            "etabs_version": s.etabs_version,
            "units": s.units,
            "beams_total": len(s.beams),
            "beams_fixed": fixed_b,
            "columns_total": len(s.columns),
            "braces_total": len(s.braces),
            "joints_total": len(s.joints),
            "sections_total": len(s.sections),
            "sections_valid": valid_sec,
            "stories": stories,
            "base_columns_total": sum(1 for c in s.columns.values() if getattr(c, "is_base_column", False)),
            "tashdid_records_total": sum(len(getattr(c, "tashdid_base_records", []) or []) for c in s.columns.values()),
            "tashdid_source_info": dict(getattr(s, "tashdid_source_info", None) or {}),
        }

    def _get_sorted_stories(self) -> List[str]:
        if self.snapshot is None:
            return []
        z_by_story: Dict[str, List[float]] = {}
        for bm in self.snapshot.beams.values():
            if bm.story:
                z_by_story.setdefault(bm.story, []).append(0.5 * (bm.coord_i[2] + bm.coord_j[2]))
        for j in self.snapshot.joints.values():
            if j.story:
                z_by_story.setdefault(j.story, []).append(j.coord[2])
        return sorted(
            z_by_story.keys(),
            key=lambda st: sum(z_by_story[st]) / max(1, len(z_by_story[st])),
            reverse=True,
        )

    def save_session_config(self) -> Dict[str, Any]:
        try:
            fpath = self._save_file_dialog(f"{self.config.project_name}_config.json", ("JSON Files (*.json)",))
            if not fpath:
                return _ok({"cancelled": True})
            self.config.save(fpath)
            self.log.info(f"تنظیمات پروژه ذخیره شد: {fpath}")
            return _ok({"path": fpath})
        except Exception as exc:
            return _err(exc)

    def load_session_config(self) -> Dict[str, Any]:
        try:
            fpath = self._open_file_dialog("بارگذاری تنظیمات پروژه", ("JSON Files (*.json)",))
            if not fpath:
                return _ok({"cancelled": True})
            self.config = ProjectConfig.load(fpath)
            self.log.info(f"تنظیمات پروژه بارگذاری شد: {fpath}")
            return _ok({"config": self._serialize_config(), "path": fpath})
        except Exception as exc:
            return _err(exc)

    # ==========================================================================
    # ۲. منوی ۱: اتصال به ETABS، Snapshot آفلاین و نگاشت تعاملی بارها
    # ==========================================================================
    def list_open_etabs_instances(self) -> Dict[str, Any]:
        """فهرست زنده تمام پنجره‌های باز ETABS (با PID، نام فایل .edb و وضعیت تحلیل)."""
        try:
            with _ComContext():
                items = EtabsClient.list_open_etabs_instances()
            return _ok({"instances": items})
        except Exception as exc:
            self.log.error(f"خطا در شناسایی پنجره‌های باز ETABS: {exc}")
            return _err(exc)

    def import_tashdid_into_loaded_snapshot(
        self,
        mode: str = "ACTIVE_INSTANCE",
        pid: int = 0,
        edb_path: str = "",
    ) -> Dict[str, Any]:
        """وارد کردن مستقیم نیروهای علامت‌دار تشدید و رکوردهای پای ستون به Snapshot فعلی بدون استخراج مجدد کل مدل."""
        try:
            if self.snapshot is None:
                return _err("ابتدا مدل را استخراج یا یک Snapshot آفلاین بارگذاری کنید.")
            t_mode = str(mode or "ACTIVE_INSTANCE").upper().strip()
            t_pid = int(pid or 0)
            t_path = str(edb_path or "").strip()

            with _ComContext():
                ext = ModelExtractor(EtabsClient(), config=self.config)
                if t_mode == "ACTIVE_INSTANCE":
                    if t_pid <= 0:
                        return _err("لطفاً پنجره دوم باز ETABS (مدل تشدید) را از لیست انتخاب کنید.")
                    info = ext.extract_tashdid_from_active_instance(self.snapshot, t_pid)
                elif t_mode == "SEPARATE_EDB":
                    if not t_path:
                        return _err("لطفاً مسیر فایل .edb مدل تشدید را انتخاب کنید.")
                    info = ext.extract_tashdid_from_separate_edb(self.snapshot, t_path)
                elif t_mode == "SEPARATE_SNAPSHOT":
                    if not t_path:
                        return _err("لطفاً مسیر فایل Snapshot تشدید (.json) را انتخاب کنید.")
                    info = ModelExtractor.merge_tashdid_from_snapshot_json(self.snapshot, t_path)
                elif t_mode == "SAME_MODEL_COMBO":
                    ext._populate_tashdid_envelopes(self.snapshot)
                    info = dict(self.snapshot.tashdid_source_info)
                else:
                    return _err(f"منبع تشدید نامعتبر است: {t_mode}")

            if info.get("ok") is False:
                return _err("مدل تشدید قفل/تحلیل نیست؛ ابتدا Run Analysis را در ETABS تشدید انجام دهید.")
            self.config.design.tashdid_source_mode = t_mode
            self.config.design.tashdid_pid = t_pid
            if t_path:
                self.config.design.tashdid_edb_path = t_path
            return _ok({
                "tashdid_info": info,
                "snapshot_summary": self._get_snapshot_summary(),
                "loads_payload": self._build_loads_payload(),
            })
        except Exception as exc:
            self.log.error(f"خطا در وارد کردن نیروهای تشدید: {exc}")
            self.log.debug(traceback.format_exc())
            return _err(exc)

    def connect_etabs_and_inspect(self, target_pid: Optional[int] = None) -> Dict[str, Any]:
        try:
            with _ComContext():
                open_insts = EtabsClient.list_open_etabs_instances()
                cl = EtabsClient()
                pid_use = int(target_pid or 0)
                fname = cl.connect_active(enforce_kn_m=True, target_pid=pid_use if pid_use > 0 else None)
                patterns = cl.get_load_patterns()
                cases = cl.get_load_cases()
                combos = cl.get_load_combos()
                lm = auto_map_loads(cl, existing=LoadMapping())
                locked = cl.is_model_locked()
                ver = cl.version_str

            self._etabs_info = {
                "connected": True,
                "version": ver,
                "filename": Path(fname).name if fname else "",
                "full_path": fname,
                "locked": locked,
                "pid": int(getattr(cl, "connected_pid", 0) or 0),
            }
            self.config.design.primary_etabs_pid = int(self._etabs_info["pid"])
            self._available_patterns = patterns
            self._available_cases = cases
            self._available_combos = combos
            self.config.load_mapping = lm
            return _ok({
                "etabs_info": self._etabs_info,
                "open_instances": open_insts,
                "loads_payload": self._build_loads_payload(),
            })
        except Exception as exc:
            self.log.error(f"خطای اتصال به ETABS: {exc}")
            return _err(exc)

    def _build_loads_payload(self) -> Dict[str, Any]:
        lm = self.config.load_mapping
        case_rows = []
        for c in self._available_cases:
            if c in lm.dead_cases:
                role = "DEAD"
            elif c in lm.live_full_cases:
                role = "LIVE_FULL"
            elif c in lm.live_reduced_cases:
                role = "LIVE_RED"
            elif c in lm.snow_cases:
                role = "SNOW"
            else:
                role = "IGNORE"
            case_rows.append({"name": c, "ptype": self._available_patterns.get(c, "Case"), "role": role})

        combo_rows = []
        for cb in self._available_combos:
            if cb in lm.tashdid_x_combos:
                role = "TASHDID_X"
            elif cb in lm.tashdid_y_combos:
                role = "TASHDID_Y"
            elif cb in lm.quake_x_combos:
                role = "QUAKE_X"
            elif cb in lm.quake_y_combos:
                role = "QUAKE_Y"
            else:
                role = "IGNORE"
            combo_rows.append({"name": cb, "role": role})

        return {
            "cases": case_rows,
            "combos": combo_rows,
            "factors": {
                "dead": lm.factor_dead,
                "live_full": lm.factor_live_full,
                "live_reduced": lm.factor_live_reduced,
                "snow": lm.factor_snow,
            },
            "tashdid_mode": self.config.design.tashdid_source_mode,
            "tashdid_edb_path": self.config.design.tashdid_edb_path,
            "tashdid_pid": int(getattr(self.config.design, "tashdid_pid", 0) or 0),
            "primary_etabs_pid": int(getattr(self.config.design, "primary_etabs_pid", 0) or 0),
        }

    def browse_tashdid_snapshot(self) -> Dict[str, Any]:
        try:
            fpath = self._open_file_dialog("انتخاب فایل Snapshot تشدید (JSON آفلاین)", ("JSON Snapshot (*.json)",))
            if not fpath:
                return _ok({"cancelled": True})
            self.config.design.tashdid_edb_path = fpath
            self.config.design.tashdid_source_mode = "SEPARATE_SNAPSHOT"
            return _ok({"path": fpath})
        except Exception as exc:
            return _err(exc)

    def browse_tashdid_edb(self) -> Dict[str, Any]:
        try:
            fpath = self._open_file_dialog("انتخاب فایل مدل تشدید ETABS", ("ETABS Models (*.edb;*.EDB)",))
            if not fpath:
                return _ok({"cancelled": True})
            self.config.design.tashdid_edb_path = fpath
            self.config.design.tashdid_source_mode = "SEPARATE_EDB"
            return _ok({"path": fpath})
        except Exception as exc:
            return _err(exc)

    def save_load_mapping(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        try:
            lm = LoadMapping()
            for item in payload.get("cases", []):
                role = item.get("role", "IGNORE")
                name = item.get("name", "")
                if role == "DEAD":
                    lm.dead_cases.append(name)
                elif role == "LIVE_FULL":
                    lm.live_full_cases.append(name)
                elif role == "LIVE_RED":
                    lm.live_reduced_cases.append(name)
                elif role == "SNOW":
                    lm.snow_cases.append(name)

            for item in payload.get("combos", []):
                role = item.get("role", "IGNORE")
                name = item.get("name", "")
                if role == "QUAKE_X":
                    lm.quake_x_combos.append(name)
                elif role == "QUAKE_Y":
                    lm.quake_y_combos.append(name)
                elif role == "TASHDID_X":
                    lm.tashdid_x_combos.append(name)
                elif role == "TASHDID_Y":
                    lm.tashdid_y_combos.append(name)

            facs = payload.get("factors", {})
            lm.factor_dead = float(facs.get("dead", 1.2))
            lm.factor_live_full = float(facs.get("live_full", 1.0))
            lm.factor_live_reduced = float(facs.get("live_reduced", 0.5))
            lm.factor_snow = float(facs.get("snow", 0.2))

            self.config.load_mapping = lm
            self.config.design.tashdid_source_mode = str(payload.get("tashdid_mode", "SAME_MODEL_COMBO"))
            self.config.design.tashdid_edb_path = str(payload.get("tashdid_edb_path", "")).strip()
            self.config.design.tashdid_pid = int(payload.get("tashdid_pid", 0) or 0)
            if payload.get("primary_etabs_pid") is not None:
                self.config.design.primary_etabs_pid = int(payload.get("primary_etabs_pid", 0) or 0)
            if self.snapshot is not None:
                self.snapshot.load_mapping = lm

            self.log.info(
                f"نگاشت بارها ثبت شد -> Dead={len(lm.dead_cases)}, Live100={len(lm.live_full_cases)}, "
                f"Live50={len(lm.live_reduced_cases)}, QuakeX/Y={len(lm.quake_x_combos)}/{len(lm.quake_y_combos)}"
            )
            return _ok({"loads_payload": self._build_loads_payload()})
        except Exception as exc:
            return _err(exc)

    def extract_full_from_etabs(self, extract_forces: bool = True, primary_pid: Optional[int] = None) -> Dict[str, Any]:
        try:
            t_mode = str(self.config.design.tashdid_source_mode or "SAME_MODEL_COMBO").upper()
            t_pid = int(getattr(self.config.design, "tashdid_pid", 0) or 0)
            t_path = self.config.design.tashdid_edb_path if (t_mode == "SEPARATE_EDB" and self.config.design.tashdid_edb_path) else None
            p_pid = int(primary_pid or getattr(self.config.design, "primary_etabs_pid", 0) or self._etabs_info.get("pid", 0) or 0)
            if t_mode == "ACTIVE_INSTANCE" and t_pid > 0 and p_pid > 0 and t_pid == p_pid:
                return _err("پنجره اصلی ETABS و پنجره تشدیدیافته نباید یکی باشند! لطفاً دو پنجره متفاوت انتخاب کنید.")
            with _ComContext():
                cl = EtabsClient()
                cl.connect_active(enforce_kn_m=True, target_pid=p_pid if p_pid > 0 else None)
                ext = ModelExtractor(cl, config=self.config)
                use_auto = not bool(self._available_cases)
                snap = ext.extract_full_snapshot(
                    auto_map=use_auto,
                    extract_forces=bool(extract_forces),
                    tashdid_edb_path=t_path,
                    tashdid_source_mode=t_mode,
                    tashdid_pid=t_pid,
                )

            self._set_loaded_snapshot(snap)
            return _ok({
                "snapshot_summary": self._get_snapshot_summary(),
                "loads_payload": self._build_loads_payload(),
                "sections_review": self._build_sections_review_payload(),
            })
        except Exception as exc:
            self.log.error(f"خطا در استخراج مدل: {exc}")
            self.log.debug(traceback.format_exc())
            return _err(exc)

    def load_snapshot_dialog(self, direct_path: Optional[str] = None) -> Dict[str, Any]:
        try:
            fpath = direct_path or self._open_file_dialog("انتخاب Snapshot آفلاین", ("JSON Snapshot (*.json)",))
            if not fpath:
                return _ok({"cancelled": True})
            snap = StructuralModelSnapshot.load_json(fpath)
            self._set_loaded_snapshot(snap)
            self.log.info(f"Snapshot آفلاین بارگذاری شد: {Path(fpath).name}")
            return _ok({
                "snapshot_summary": self._get_snapshot_summary(),
                "loads_payload": self._build_loads_payload(),
                "sections_review": self._build_sections_review_payload(),
                "path": fpath,
            })
        except Exception as exc:
            self.log.error(f"خطا در بارگذاری Snapshot: {exc}")
            return _err(exc)

    def save_snapshot_dialog(self) -> Dict[str, Any]:
        try:
            if self.snapshot is None:
                return _err("هیچ مدلی برای ذخیره بارگذاری نشده است.")
            fpath = self._save_file_dialog("model_snapshot.json", ("JSON Files (*.json)",))
            if not fpath:
                return _ok({"cancelled": True})
            self.snapshot.load_mapping = self.config.load_mapping
            self.snapshot.save_json(fpath)
            self.log.info(f"Snapshot ذخیره شد: {fpath}")
            return _ok({"path": fpath})
        except Exception as exc:
            return _err(exc)


    def _build_sections_review_payload(self) -> Dict[str, Any]:
        """تولید لیست ساختاریافته مقاطع مدل همراه با تشخیص خودکار مقاطع Section Designer / نیازمند بررسی."""
        if self.snapshot is None:
            return {"sections": [], "sd_count": 0, "unverified_sd_count": 0}

        usage: Dict[str, List[int]] = {}
        for bm in self.snapshot.beams.values():
            usage.setdefault(bm.section_name, [0, 0, 0])[0] += 1
        for col in self.snapshot.columns.values():
            usage.setdefault(col.section_name, [0, 0, 0])[1] += 1
        for br in self.snapshot.braces.values():
            usage.setdefault(br.section_name, [0, 0, 0])[2] += 1

        rows: List[Dict[str, Any]] = []
        sd_cnt = 0
        unverified_sd_cnt = 0

        for sname, sec in sorted(self.snapshot.sections.items(), key=lambda kv: kv[0]):
            u = usage.get(sname, [0, 0, 0])
            total_used = u[0] + u[1] + u[2]
            pt = int(getattr(sec, "prop_type_code", 0) or 0)
            fam = str(sec.shape_family or "UNKNOWN")
            src = str(sec.source or "OAPI")
            verified = (src == "MANUAL_VERIFIED")
            up = sname.upper().strip()

            is_sd = (
                pt in (12, 13)
                or src in ("SD_SHAPE_API", "NAME_PARSER")
                or fam in ("CRS", "CRS_ASYM", "DOUBLE_I", "SD_OTHER", "SECTION_DESIGNER", "GENERAL", "UNKNOWN")
                or up.startswith(("CRS", "2IPE", "2IPB", "2UNP"))
            )
            is_incomplete = (
                (not sec.is_valid_geometry)
                or (fam != "RECT" and (sec.tf <= 1e-4 or sec.tw <= 1e-4))
                or (fam == "CRS" and sec.d > 0 and sec.bf >= sec.d * 0.92)
            )
            needs_review = (is_sd or is_incomplete) and (total_used > 0 or pt in (12, 13))
            if needs_review:
                sd_cnt += 1
                if not verified:
                    unverified_sd_cnt += 1

            rows.append({
                "name": sname,
                "prop_type_code": pt,
                "shape_family": fam,
                "source": src,
                "d_mm": round(sec.d * 1000.0, 1),
                "bf_mm": round(sec.bf * 1000.0, 1),
                "tf_mm": round(sec.tf * 1000.0, 1),
                "tw_mm": round(sec.tw * 1000.0, 1),
                "d2_mm": round(sec.d_sec2 * 1000.0, 1),
                "bf2_mm": round(sec.bf_sec2 * 1000.0, 1),
                "tf2_mm": round(sec.tf_sec2 * 1000.0, 1),
                "tw2_mm": round(sec.tw_sec2 * 1000.0, 1),
                "beams_cnt": u[0],
                "cols_cnt": u[1],
                "braces_cnt": u[2],
                "total_used": total_used,
                "is_sd": is_sd,
                "is_incomplete": is_incomplete,
                "needs_review": needs_review,
                "verified": verified,
            })

        rows.sort(key=lambda r: (not (r["needs_review"] and not r["verified"]), not r["needs_review"], -r["total_used"], r["name"]))
        return {
            "sections": rows,
            "sd_count": sd_cnt,
            "unverified_sd_count": unverified_sd_cnt,
        }

    def get_sections_for_review(self) -> Dict[str, Any]:
        if self.snapshot is None:
            return _err("ابتدا مدل را از ETABS استخراج یا یک Snapshot بارگذاری کنید.")
        return _ok(self._build_sections_review_payload())

    def update_sections_geometry(self, updates: List[Dict[str, Any]]) -> Dict[str, Any]:
        """اعمال نوع و ابعاد تأییدشده توسط کاربر روی مقاطع مدل (Snapshot) و بازلینک کردن اعضا."""
        try:
            if self.snapshot is None:
                return _err("هیچ مدلی بارگذاری نشده است.")
            if not isinstance(updates, list):
                return _err("ساختار داده مقاطع نامعتبر است.")

            changed_count = 0
            verified_count = 0

            for item in updates:
                sname = str(item.get("name", ""))
                sec = self.snapshot.sections.get(sname)
                if sec is None:
                    continue

                new_fam = str(item.get("shape_family", sec.shape_family)).upper().strip()
                new_d = max(0.0, float(item.get("d_mm", sec.d * 1000.0))) / 1000.0
                new_bf = max(0.0, float(item.get("bf_mm", sec.bf * 1000.0))) / 1000.0
                new_tf = max(0.0, float(item.get("tf_mm", sec.tf * 1000.0))) / 1000.0
                new_tw = max(0.0, float(item.get("tw_mm", sec.tw * 1000.0))) / 1000.0
                if new_fam == "CRS_ASYM":
                    new_d2 = max(0.0, float(item.get("d2_mm", sec.d_sec2 * 1000.0))) / 1000.0
                    new_bf2 = max(0.0, float(item.get("bf2_mm", sec.bf_sec2 * 1000.0))) / 1000.0
                    new_tf2 = max(0.0, float(item.get("tf2_mm", sec.tf_sec2 * 1000.0))) / 1000.0
                    new_tw2 = max(0.0, float(item.get("tw2_mm", sec.tw_sec2 * 1000.0))) / 1000.0
                else:
                    new_d2 = new_bf2 = new_tf2 = new_tw2 = 0.0
                is_ver = bool(item.get("verified", True))

                geom_changed = (
                    new_fam != sec.shape_family
                    or abs(new_d - sec.d) > 1e-5
                    or abs(new_bf - sec.bf) > 1e-5
                    or abs(new_tf - sec.tf) > 1e-5
                    or abs(new_tw - sec.tw) > 1e-5
                    or abs(new_d2 - sec.d2) > 1e-5
                    or abs(new_bf2 - sec.bf2) > 1e-5
                    or abs(new_tf2 - sec.tf2) > 1e-5
                    or abs(new_tw2 - sec.tw2) > 1e-5
                )

                sec.shape_family = new_fam
                sec.d = new_d
                sec.bf = new_bf
                sec.tf = new_tf
                sec.tw = new_tw
                sec.d2 = new_d2
                sec.bf2 = new_bf2
                sec.tf2 = new_tf2
                sec.tw2 = new_tw2
                sec.bf_bot = new_bf
                sec.tf_bot = new_tf

                # اگر مساحت یا اساس مقطع پلاستیک در Snapshot صفر بوده، از ابعاد تأییدشده برآورد ایمن بزن
                if sec.d > 0 and sec.bf > 0 and (sec.area <= 1e-9 or sec.z33 <= 1e-9):
                    hw = max(0.0, sec.d - 2.0 * sec.tf)
                    if new_fam == "BOX":
                        sec.area = max(sec.area, 2.0 * sec.bf * sec.tf + 2.0 * hw * sec.tw)
                        z_est = sec.bf * sec.tf * (sec.d - sec.tf) + 0.5 * sec.tw * (hw ** 2)
                        sec.z33 = max(sec.z33, z_est)
                        sec.z22 = max(sec.z22, z_est)
                    elif new_fam in ("CRS", "CRS_ASYM"):
                        d2_, bf2_, tf2_, tw2_ = sec.d_sec2, sec.bf_sec2, sec.tf_sec2, sec.tw_sec2
                        hw2 = max(0.0, d2_ - 2.0 * tf2_)
                        a1 = 2.0 * sec.bf * sec.tf + hw * sec.tw
                        a2 = 2.0 * bf2_ * tf2_ + hw2 * tw2_
                        sec.area = max(sec.area, a1 + a2 - sec.tw * tw2_)
                        z33_est = (sec.bf * sec.tf * (sec.d - sec.tf) + 0.25 * sec.tw * (hw ** 2)) + (0.5 * tf2_ * (bf2_ ** 2) + 0.25 * hw2 * (tw2_ ** 2))
                        z22_est = (bf2_ * tf2_ * (d2_ - tf2_) + 0.25 * tw2_ * (hw2 ** 2)) + (0.5 * sec.tf * (sec.bf ** 2) + 0.25 * hw * (sec.tw ** 2))
                        sec.z33 = max(sec.z33, z33_est)
                        sec.z22 = max(sec.z22, z22_est)
                    elif new_fam == "DOUBLE_I":
                        sec.area = max(sec.area, 2.0 * (2.0 * sec.bf * sec.tf + hw * sec.tw))
                        sec.z33 = max(sec.z33, 2.0 * (sec.bf * sec.tf * (sec.d - sec.tf) + 0.25 * sec.tw * (hw ** 2)))
                    elif new_fam == "PIPE":
                        r_o = sec.d / 2.0
                        r_i = max(0.0, r_o - sec.tw)
                        sec.area = max(sec.area, 3.14159265 * (r_o ** 2 - r_i ** 2))
                        z_p = (4.0 / 3.0) * (r_o ** 3 - r_i ** 3)
                        sec.z33 = max(sec.z33, z_p)
                        sec.z22 = max(sec.z22, z_p)
                    else:
                        sec.area = max(sec.area, 2.0 * sec.bf * sec.tf + hw * sec.tw)
                        sec.z33 = max(sec.z33, sec.bf * sec.tf * (sec.d - sec.tf) + 0.25 * sec.tw * (hw ** 2))

                if is_ver:
                    sec.source = "MANUAL_VERIFIED"
                    verified_count += 1
                if geom_changed:
                    changed_count += 1

            self.snapshot.link_references()
            if changed_count > 0:
                self.typ_summary = None
                self.simple_summary = None
                self.simple_bolted_summary = None
                self.pz_results = []
                self.scwb_results = []
                self.stiffener_results = []
                self.bom_report = None

            self.log.info(f"تأیید مقاطع ثبت شد -> تأییدشده: {verified_count} مقطع | ویرایش هندسی: {changed_count} مقطع")
            return _ok({
                "changed_count": changed_count,
                "verified_count": verified_count,
                "snapshot_summary": self._get_snapshot_summary(),
                "sections_review": self._build_sections_review_payload(),
            })
        except Exception as exc:
            self.log.error(f"خطا در ثبت تغییرات مقاطع: {exc}")
            return _err(exc)

    def _set_loaded_snapshot(self, snap: StructuralModelSnapshot) -> None:
        # ترمیم خودکار مقاطع CRS/SD که قبلاً با Bounding Box (bf==d یا tf=0) ذخیره شده‌اند
        from core.extractors import _parse_section_from_name
        for sname, sec in snap.sections.items():
            if sec.shape_family == "CRS" or sname.upper().startswith("CRS"):
                if sec.tf <= 1e-4 or sec.tw <= 1e-4 or sec.bf >= sec.d * 0.92:
                    _parse_section_from_name(sname, sec)

        self.snapshot = snap
        self.config.load_mapping = snap.load_mapping
        self._available_patterns = snap.available_load_patterns
        self._available_cases = snap.available_load_cases
        self._available_combos = snap.available_load_combos
        self.typ_summary = None
        self.simple_summary = None
        self.simple_bolted_summary = None
        self._active_simple_mode = "AUTO"
        self.pz_results = []
        self.scwb_results = []
        self.stiffener_results = []
        self.braced_nodes = []
        self.gusset_results = []
        self.beam_bracing_results = []
        self.bom_report = None
        self.stair_extraction = None
        self.stair_package = None
        self.staircases = {}
        self.active_stair_id = "STAIR-1"
        from tekla_link import TeklaLiveBridgeController
        self._tekla_bridge = TeklaLiveBridgeController()
        self._try_restore_stair_sidecar()

    # ==========================================================================
    # ۳. منوی ۲: Pre-Processor کاتالوگ کامل ایرانی + ترکیب‌بار + کلونر ۲۸۰۰
    # ==========================================================================
    def get_preprocessor_catalog(self, material: str = "ST37") -> Dict[str, Any]:
        try:
            cat = EtabsInjector.get_full_iranian_section_catalog(material=material)
            out = []
            for grp_name, specs in cat.items():
                out.append({
                    "group": grp_name,
                    "items": [
                        {
                            "name": sp.name,
                            "shape": sp.shape,
                            "material": sp.material,
                            "d_mm": sp.d_mm,
                            "bf_mm": sp.bf_mm,
                            "tf_mm": sp.tf_mm,
                            "tw_mm": sp.tw_mm,
                            "back_to_back_mm": sp.back_to_back_mm,
                            "area_cm2": sp.calc_area_cm2(),
                            "weight_kg_m": sp.calc_weight_kg_m(),
                        }
                        for sp in specs
                    ],
                })
            return _ok({"catalog": out})
        except Exception as exc:
            return _err(exc)

    def inject_selected_sections(self, items: List[Dict[str, Any]]) -> Dict[str, Any]:
        try:
            if not items:
                return _err("حداقل یک مقطع را تیک بزنید.")
            specs = [
                SectionSpec(
                    name=str(it["name"]),
                    shape=str(it["shape"]),
                    material=str(it.get("material", "ST37")),
                    d_mm=float(it["d_mm"]),
                    bf_mm=float(it["bf_mm"]),
                    tf_mm=float(it["tf_mm"]),
                    tw_mm=float(it["tw_mm"]),
                    back_to_back_mm=float(it.get("back_to_back_mm", 0.0)),
                )
                for it in items
            ]
            with _ComContext():
                cl = EtabsClient()
                cl.connect_active(enforce_kn_m=True)
                inj = EtabsInjector(cl)
                mats = sorted(set(s.material for s in specs))
                rep_m = inj.inject_standard_materials(mats)
                rep_s = inj.inject_sections(specs)
            return _ok({"materials_summary": rep_m.summary(), "sections_summary": rep_s.summary()})
        except Exception as exc:
            self.log.error(f"خطای تزریق مقاطع: {exc}")
            return _err(exc)

    def preview_inbc6_combos(self, req: Dict[str, Any]) -> Dict[str, Any]:
        try:
            lm = self.config.load_mapping
            dead = lm.dead_cases or ["DL", "SDL"]
            lfull = lm.live_full_cases or ["LL1.0"]
            lred = lm.live_reduced_cases or ["LL0.5"]
            snow = lm.snow_cases
            ex_cases = [x.strip() for x in str(req.get("ex_cases", "EX")).split(",") if x.strip()]
            ey_cases = [x.strip() for x in str(req.get("ey_cases", "EY")).split(",") if x.strip()]

            combos = EtabsInjector.preview_inbc6_combos(
                dead=dead, live_full=lfull, live_red=lred, snow=snow,
                ex_cases=ex_cases, ey_cases=ey_cases,
                omega_x=float(req.get("omega_x", 3.0)),
                omega_y=float(req.get("omega_y", 3.0)),
                rho_x=float(req.get("rho_x", 1.0)),
                rho_y=float(req.get("rho_y", 1.0)),
                sds_ev_factor=float(req.get("ev_factor", 0.2)),
            )
            rows = [
                {"name": k, "expr": " + ".join(f"{sf:+.2f}×{n}" for n, sf in items)}
                for k, items in combos.items()
            ]
            return _ok({"count": len(rows), "combos": rows})
        except Exception as exc:
            return _err(exc)

    def inject_inbc6_combos(self, req: Dict[str, Any]) -> Dict[str, Any]:
        try:
            lm = self.config.load_mapping
            dead = lm.dead_cases or ["DL", "SDL"]
            lfull = lm.live_full_cases or ["LL1.0"]
            lred = lm.live_reduced_cases or ["LL0.5"]
            snow = lm.snow_cases
            ex_cases = [x.strip() for x in str(req.get("ex_cases", "EX")).split(",") if x.strip()]
            ey_cases = [x.strip() for x in str(req.get("ey_cases", "EY")).split(",") if x.strip()]
            combos = EtabsInjector.preview_inbc6_combos(
                dead=dead, live_full=lfull, live_red=lred, snow=snow,
                ex_cases=ex_cases, ey_cases=ey_cases,
                omega_x=float(req.get("omega_x", 3.0)),
                omega_y=float(req.get("omega_y", 3.0)),
                rho_x=float(req.get("rho_x", 1.0)),
                rho_y=float(req.get("rho_y", 1.0)),
                sds_ev_factor=float(req.get("ev_factor", 0.2)),
            )
            with _ComContext():
                cl = EtabsClient()
                cl.connect_active(enforce_kn_m=True)
                rep = EtabsInjector(cl).inject_load_combos(combos, overwrite=bool(req.get("overwrite", False)))
            return _ok({"summary": rep.summary()})
        except Exception as exc:
            return _err(exc)

    def preview_cloner_2800(self, req: Dict[str, Any]) -> Dict[str, Any]:
        try:
            cfgs = self._build_cloner_configs(req)
            with _ComContext():
                cl = EtabsClient()
                cl.connect_active(enforce_kn_m=True)
                cloner = SeismicModelCloner(cl)
                loads = cloner.inspect_seismic_loads()
                plan = cloner.preview_clone_plan(cfgs)
            return _ok({
                "loads": [
                    {
                        "name": ld.name, "kind": ld.kind, "direction": ld.direction,
                        "value": round(ld.current_value, 5), "k": round(ld.k_exponent, 3),
                    }
                    for ld in loads
                ],
                "plan": plan,
            })
        except Exception as exc:
            return _err(exc)

    def execute_cloner_2800(self, req: Dict[str, Any]) -> Dict[str, Any]:
        try:
            cfgs = self._build_cloner_configs(req)
            with _ComContext():
                cl = EtabsClient()
                cl.connect_active(enforce_kn_m=True)
                results = SeismicModelCloner(cl).create_submodels(cfgs)
            return _ok({
                "created": [
                    {"type": r.submodel_type, "path": r.output_edb_path, "updated": len(r.updated_loads)}
                    for r in results
                ]
            })
        except Exception as exc:
            return _err(exc)

    @staticmethod
    def _build_cloner_configs(req: Dict[str, Any]) -> List[SubModelConfig]:
        all_cfgs = SeismicModelCloner.build_standard_2800_configs(
            omega_x=float(req.get("omega_x", 3.0)),
            omega_y=float(req.get("omega_y", 3.0)),
            rho_x=float(req.get("rho_x", 1.2)),
            rho_y=float(req.get("rho_y", 1.2)),
            drift_scale_x=float(req.get("drift_x", 0.75)),
            drift_scale_y=float(req.get("drift_y", 0.75)),
            run_analysis=bool(req.get("run_analysis", False)),
        )
        enabled = {
            "drift": bool(req.get("mk_drift", True)),
            "tashdid": bool(req.get("mk_tashdid", True)),
            "ro": bool(req.get("mk_ro", True)),
        }
        return [c for c in all_cfgs if enabled.get(c.folder_name, False)]

    # ==========================================================================
    # ۴. منوی ۳: طراحی، تیپ‌بندی، قید سقف ضخامت و دکمه بهینه‌سازی پرت تیپ‌ها
    # ==========================================================================
    def _apply_design_params(self, p_dict: Dict[str, Any]) -> None:
        p = self.config.design
        p.conn_type_x = str(p_dict.get("conn_type_x", p.conn_type_x))
        p.ductility_x = str(p_dict.get("ductility_x", p.ductility_x))
        p.conn_type_y = str(p_dict.get("conn_type_y", p.conn_type_y))
        p.ductility_y = str(p_dict.get("ductility_y", p.ductility_y))
        p.bolt_grade = str(p_dict.get("bolt_grade", p.bolt_grade))
        p.weld_electrode = str(p_dict.get("weld_electrode", p.weld_electrode))
        p.enable_typification = bool(p_dict.get("enable_typification", True))
        p.max_types_per_group = max(1, int(p_dict.get("max_types_per_group", 1)))
        p.force_ratio_merge_tol = max(0.0, float(p_dict.get("force_ratio_merge_tol_pct", 15.0)) / 100.0)
        p.max_plate_thickness_mm = max(10.0, float(p_dict.get("max_plate_thickness_mm", 40.0)))
        p.auto_upgrade_plate_to_st52 = bool(p_dict.get("auto_upgrade_plate_to_st52", True))

        bolts = p_dict.get("allowed_bolts")
        if isinstance(bolts, list) and bolts:
            p.allowed_bolts = [str(b) for b in bolts]

        plates_raw = p_dict.get("available_plate_thicknesses_mm")
        if isinstance(plates_raw, list) and plates_raw:
            p.available_plate_thicknesses_mm = sorted(set(float(x) for x in plates_raw if float(x) > 0))
        elif isinstance(plates_raw, str) and plates_raw.strip():
            vals = [float(x.strip()) for x in plates_raw.split(",") if x.strip()]
            if vals:
                p.available_plate_thicknesses_mm = sorted(set(vals))

    def run_connection_design(self, p_dict: Dict[str, Any]) -> Dict[str, Any]:
        try:
            if self.snapshot is None:
                return _err("ابتدا در منوی ۱ به ETABS متصل شوید یا یک Snapshot آفلاین بارگذاری کنید.")
            self._apply_design_params(p_dict)

            beam_limit = int(p_dict.get("beam_limit", 0) or 0)
            beam_filter = None
            if beam_limit > 0:
                beam_filter = [
                    b.name for b in self.snapshot.beams.values()
                    if b.pin_status == "Fixed" and b.direction in ("X", "Y") and b.section and b.section.is_valid_geometry
                ][:beam_limit]

            summary = ConnectionTypifier(self.config).run(self.snapshot, beam_filter=beam_filter)
            self.typ_summary = summary
            return _ok(self._serialize_typification_summary())
        except Exception as exc:
            self.log.error(f"خطا در طراحی و تیپ‌بندی: {exc}")
            self.log.debug(traceback.format_exc())
            return _err(exc)

    def override_rigid_type_connection(
        self, type_id: str, new_conn_type: str, new_ductility: str = ""
    ) -> Dict[str, Any]:
        try:
            if self.snapshot is None or self.typ_summary is None:
                return _err("ابتدا طراحی اتصالات گیردار را اجرا کنید.")
            updated = ConnectionTypifier(self.config).override_type_connection(
                self.typ_summary, str(type_id), str(new_conn_type), str(new_ductility or "") or None, self.snapshot
            )
            data = self._serialize_typification_summary()
            data["updated_type_id"] = updated.type_id
            return _ok(data)
        except Exception as exc:
            self.log.error(f"خطا در تغییر نوع اتصال تیپ صلب '{type_id}': {exc}")
            self.log.debug(traceback.format_exc())
            return _err(exc)

    def merge_connection_types(self, type_ids: List[str]) -> Dict[str, Any]:
        try:
            if self.snapshot is None or self.typ_summary is None:
                return _err("ابتدا طراحی اتصالات را اجرا کنید.")
            merged = ConnectionTypifier(self.config).merge_types(self.typ_summary, type_ids, self.snapshot)
            data = self._serialize_typification_summary()
            data["merged_type_id"] = merged.type_id
            return _ok(data)
        except Exception as exc:
            return _err(exc)

    def optimize_types_for_waste(self) -> Dict[str, Any]:
        try:
            if self.snapshot is None or self.typ_summary is None:
                return _err("ابتدا طراحی و تیپ‌بندی اتصالات را اجرا کنید.")
            rep = optimize_typification_for_waste(
                self.typ_summary, self.snapshot, self.config,
                pz_results=self.pz_results if self.pz_results else None,
            )
            data = self._serialize_typification_summary()
            data["waste_opt_report"] = {
                "types_before": rep.types_before,
                "types_after": rep.types_after,
                "sheets_before": rep.sheets_before,
                "sheets_after": rep.sheets_after,
                "sheets_saved": rep.sheets_saved,
                "gross_kg_before": rep.gross_kg_before,
                "gross_kg_after": rep.gross_kg_after,
                "gross_kg_saved": rep.gross_kg_saved,
                "waste_pct_before": rep.waste_pct_before,
                "waste_pct_after": rep.waste_pct_after,
                "actions": rep.actions,
            }
            return _ok(data)
        except Exception as exc:
            self.log.error(f"خطا در بهینه‌ساز پرت: {exc}")
            return _err(exc)

    @staticmethod
    def _sec_to_col_dims(c_sec: Optional[SectionGeometry]) -> Dict[str, Any]:
        if c_sec is None or not c_sec.is_valid_geometry:
            return {"family": "BOX", "d_mm": 400.0, "bf_mm": 400.0, "tf_mm": 20.0, "tw_mm": 20.0}
        return {
            "family": c_sec.shape_family or "BOX",
            "d_mm": round(c_sec.d * 1000.0, 1),
            "bf_mm": round(c_sec.bf * 1000.0, 1),
            "tf_mm": round(c_sec.tf * 1000.0, 1),
            "tw_mm": round(c_sec.tw * 1000.0, 1),
            "d2_mm": round(c_sec.d_sec2 * 1000.0, 1),
            "bf2_mm": round(c_sec.bf_sec2 * 1000.0, 1),
            "tf2_mm": round(c_sec.tf_sec2 * 1000.0, 1),
            "tw2_mm": round(c_sec.tw_sec2 * 1000.0, 1),
        }

    def _find_col_dims_for_beam(self, beam_name: str) -> Dict[str, Any]:
        if self.snapshot is None:
            return self._sec_to_col_dims(None)
        for j in self.snapshot.joints.values():
            if beam_name in j.x_beams or beam_name in j.y_beams:
                cb = self.snapshot.columns.get(j.column_below) if j.column_below else None
                if cb and cb.section and cb.section.is_valid_geometry:
                    return self._sec_to_col_dims(cb.section)
        return self._sec_to_col_dims(None)

    def _serialize_typification_summary(self) -> Dict[str, Any]:
        s = self.typ_summary
        if s is None:
            return {"types": [], "total_beams_designed": 0, "total_types_created": 0, "reduction_ratio_pct": 0.0}
        types_out = []
        for grp in s.types:
            r = grp.design_result
            if r is None:
                continue
            b_sec = self.snapshot.sections.get(grp.beam_section) if self.snapshot else None
            sec_dims = {
                "d_mm": round(b_sec.d * 1000.0, 1),
                "bf_mm": round(b_sec.bf * 1000.0, 1),
                "tf_mm": round(b_sec.tf * 1000.0, 1),
                "tw_mm": round(b_sec.tw * 1000.0, 1),
            } if b_sec else {"d_mm": 400.0, "bf_mm": 200.0, "tf_mm": 15.0, "tw_mm": 10.0}

            col_dims = self._find_col_dims_for_beam(grp.governing_beam_name)
            d = grp.to_dict()
            d["beam_dims"] = sec_dims
            d["col_dims"] = col_dims
            st_cnts: Dict[str, int] = {}
            for _bn in grp.member_names:
                _bm = self.snapshot.beams.get(_bn) if self.snapshot else None
                if _bm:
                    st_cnts[_bm.story] = st_cnts.get(_bm.story, 0) + 1
            d["story_counts"] = dict(sorted(st_cnts.items(), key=lambda kv: (-kv[1], kv[0])))
            d["member_tags_preview"] = grp.member_tags[:40]
            del d["member_names"]
            del d["member_tags"]
            types_out.append(d)

        pass_cnt = sum(1 for g in s.types if g.design_result and g.design_result.all_checks_ok)
        return {
            "total_beams_designed": s.total_beams_designed,
            "total_types_created": s.total_types_created,
            "reduction_ratio_pct": s.reduction_ratio_pct,
            "skipped_count": len(s.skipped_beams),
            "types_pass": pass_cnt,
            "types_check": len(s.types) - pass_cnt,
            "types": types_out,
        }

    def _dict_to_simple_cfg(self, d: Dict[str, Any]) -> SimpleWeldedConfig:
        raw_pl = d.get("available_plates_mm")
        if isinstance(raw_pl, str):
            plates = [float(x.strip()) for x in raw_pl.split(",") if x.strip()]
        elif isinstance(raw_pl, list) and raw_pl:
            plates = [float(x) for x in raw_pl]
        else:
            plates = list(self.config.design.available_plate_thicknesses_mm or [6, 8, 10, 12, 15, 20, 25, 30, 35, 40])
        grade = str(d.get("steel_grade", "ST37")).upper()
        fy_def = 360.0 if grade == "ST52" else 240.0
        fu_def = 520.0 if grade == "ST52" else 370.0
        return SimpleWeldedConfig(
            strategy_beam_to_col=str(d.get("strategy_beam_to_col", "AUTO")).upper(),
            strategy_beam_to_beam=str(d.get("strategy_beam_to_beam", "AUTO")).upper(),
            strategy_skewed=str(d.get("strategy_skewed", "SIMPLE_SKEW_TEE")).upper(),
            electrode=str(d.get("electrode", self.config.design.weld_electrode or "E70")).upper(),
            steel_grade=grade,
            fy_conn_mpa=float(d.get("fy_conn_mpa", fy_def) or fy_def),
            fu_conn_mpa=float(d.get("fu_conn_mpa", fu_def) or fu_def),
            gap_mm=float(d.get("gap_mm", 15.0) or 15.0),
            weld_b_method=str(d.get("weld_b_method", "BLODGETT")).upper(),
            min_shear_mode=str(d.get("min_shear_mode", "MAX_WITH_CAPACITY_PCT")).upper(),
            min_shear_capacity_pct=float(d.get("min_shear_capacity_pct", 0.45) or 0.45),
            available_plates_mm=plates,
            max_plate_thickness_mm=float(d.get("max_plate_thickness_mm", self.config.design.max_plate_thickness_mm) or 40.0),
            force_ratio_merge_tol=float(d.get("force_ratio_merge_tol", 0.20) or 0.20),
            max_types_per_group=int(d.get("max_types_per_group", 1) or 1),
            seismic_project=bool(d.get("seismic_project", True)),
        )

    def run_simple_connection_design(self, p_dict: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        try:
            if self.snapshot is None:
                return _err("ابتدا در منوی ۱ مدل ETABS را استخراج یا Snapshot بارگذاری کنید.")
            req = p_dict or {}
            cfg = self._dict_to_simple_cfg(req)
            limit = int(req.get("beam_limit", 0) or 0)
            typ = SimpleWeldedTypifier(cfg)
            summary = typ.run(self.snapshot, limit_beams=limit, excluded_beams=self.config.excluded_beams)
            self.simple_summary = summary
            self._active_simple_mode = "WELDED"
            return _ok(summary.to_dict())
        except Exception as exc:
            self.log.error(f"خطا در طراحی اتصالات مفصلی جوشی: {exc}")
            self.log.debug(traceback.format_exc())
            return _err(exc)

    def get_simple_type_detail(self, type_id: str) -> Dict[str, Any]:
        try:
            if self.simple_summary is None:
                return _err("ابتدا طراحی اتصالات مفصلی را اجرا کنید.")
            grp = self.simple_summary.get_type(str(type_id))
            if grp is None:
                return _err(f"تیپ مفصلی '{type_id}' یافت نشد.")
            return _ok(grp.to_dict())
        except Exception as exc:
            return _err(exc)

    def override_simple_type_connection(self, type_id: str, new_conn_type: str, steel_grade: str = "AUTO") -> Dict[str, Any]:
        try:
            if self.simple_summary is None:
                return _err("ابتدا طراحی اتصالات مفصلی را اجرا کنید.")
            typ = SimpleWeldedTypifier(self.simple_summary.config)
            grp = typ.override_type_connection(self.simple_summary, str(type_id), str(new_conn_type), str(steel_grade or "AUTO"))
            return _ok({"summary": self.simple_summary.to_dict(), "updated_type": grp.to_dict()})
        except Exception as exc:
            self.log.error(f"خطا در تغییر نوع اتصال تیپ '{type_id}': {exc}")
            self.log.debug(traceback.format_exc())
            return _err(exc)

    def split_failed_from_simple_type(self, type_id: str) -> Dict[str, Any]:
        try:
            if self.simple_summary is None:
                return _err("ابتدا طراحی اتصالات مفصلی را اجرا کنید.")
            typ = SimpleWeldedTypifier(self.simple_summary.config)
            grp, new_grp = typ.split_failed_from_type(self.simple_summary, str(type_id))
            return _ok({
                "summary": self.simple_summary.to_dict(),
                "updated_type_id": grp.type_id,
                "new_type_id": new_grp.type_id if new_grp else None,
            })
        except Exception as exc:
            self.log.error(f"خطا در جداسازی اعضای ردشده تیپ '{type_id}': {exc}")
            return _err(exc)

    def merge_simple_types(self, type_ids: List[str]) -> Dict[str, Any]:
        try:
            if self.simple_summary is None:
                return _err("ابتدا طراحی اتصالات مفصلی را اجرا کنید.")
            typ = SimpleWeldedTypifier(self.simple_summary.config)
            typ.merge_types(self.simple_summary, list(type_ids or []))
            return _ok(self.simple_summary.to_dict())
        except Exception as exc:
            self.log.error(f"خطا در ادغام تیپ‌های مفصلی: {exc}")
            return _err(exc)

    # --------------------------------------------------------------------------
    # ۴-ب. موتور کامل اتصالات ساده (مفصلی) پیچی (مبحث ۱۰ / AISC 360)
    # --------------------------------------------------------------------------
    def _dict_to_bolted_cfg(self, d: Dict[str, Any]) -> SimpleBoltedConfig:
        grade = str(d.get("steel_grade", "ST37")).upper()
        fy_def = 360.0 if grade == "ST52" else 240.0
        fu_def = 520.0 if grade == "ST52" else 370.0
        plates = list(self.config.design.available_plate_thicknesses_mm or [6, 8, 10, 12, 15, 20, 25, 30, 35, 40])
        return SimpleBoltedConfig(
            strategy_beam_to_col=str(d.get("strategy_beam_to_col", "AUTO")).upper(),
            strategy_beam_to_beam=str(d.get("strategy_beam_to_beam", "AUTO")).upper(),
            strategy_skewed=str(d.get("strategy_skewed", "BOLT_SKEW_TAB")).upper(),
            bolt_grade=str(d.get("bolt_grade", "10.9")).upper(),
            bolt_behavior=str(d.get("bolt_behavior", "BEARING_PT")).upper(),
            hole_type=str(d.get("hole_type", "STD")).upper(),
            electrode=str(d.get("electrode", "E70")).upper(),
            steel_grade=grade,
            fy_conn_mpa=float(d.get("fy_conn_mpa", fy_def)),
            fu_conn_mpa=float(d.get("fu_conn_mpa", fu_def)),
            gap_mm=float(d.get("gap_mm", 15.0)),
            min_shear_capacity_pct=float(d.get("min_shear_capacity_pct", 0.45)),
            available_plates_mm=[float(x) for x in plates],
            max_plate_thickness_mm=float(d.get("max_plate_thickness_mm", self.config.design.max_plate_thickness_mm or 35.0)),
            max_types_per_group=max(1, min(4, int(d.get("max_types_per_group", 1)))),
            seismic_project=bool(d.get("seismic_project", True)),
        )

    def run_simple_bolted_design(self, cfg_dict: Optional[Dict[str, Any]] = None, limit_beams: int = 0) -> Dict[str, Any]:
        try:
            if self.snapshot is None:
                return _err("ابتدا مدل ETABS را استخراج یا بارگذاری کنید.")
            cfg = self._dict_to_bolted_cfg(cfg_dict or {})
            typ = SimpleBoltedTypifier(cfg)
            summary = typ.run(self.snapshot, limit_beams=int(limit_beams or 0), excluded_beams=self.config.excluded_beams)
            self.simple_bolted_summary = summary
            self._active_simple_mode = "BOLTED"
            return _ok(summary.to_dict())
        except Exception as exc:
            self.log.error(f"خطا در طراحی اتصالات مفصلی پیچی: {exc}")
            self.log.debug(traceback.format_exc())
            return _err(exc)

    def get_simple_bolted_summary(self) -> Dict[str, Any]:
        if self.simple_bolted_summary is None:
            return _ok({"types": [], "total_pinned_ends": 0, "total_types": 0})
        return _ok(self.simple_bolted_summary.to_dict())

    def override_simple_bolted_type(
        self, type_id: str, new_conn_type: str, steel_grade: str = "AUTO", bolt_behavior: str = "AUTO"
    ) -> Dict[str, Any]:
        try:
            if self.simple_bolted_summary is None:
                return _err("ابتدا طراحی اتصالات مفصلی پیچی را اجرا کنید.")
            typ = SimpleBoltedTypifier(self.simple_bolted_summary.config)
            grp = typ.override_type_connection(
                self.simple_bolted_summary, str(type_id), str(new_conn_type),
                str(steel_grade or "AUTO"), str(bolt_behavior or "AUTO"),
            )
            return _ok({"summary": self.simple_bolted_summary.to_dict(), "updated_type": grp.to_dict()})
        except Exception as exc:
            self.log.error(f"خطا در تغییر تکی تیپ پیچی '{type_id}': {exc}")
            return _err(exc)

    def split_failed_simple_bolted_type(self, type_id: str) -> Dict[str, Any]:
        try:
            if self.simple_bolted_summary is None:
                return _err("ابتدا طراحی اتصالات مفصلی پیچی را اجرا کنید.")
            typ = SimpleBoltedTypifier(self.simple_bolted_summary.config)
            grp, new_grp = typ.split_failed_from_type(self.simple_bolted_summary, str(type_id))
            return _ok({
                "summary": self.simple_bolted_summary.to_dict(),
                "updated_type": grp.to_dict(),
                "new_type": new_grp.to_dict() if new_grp else None,
            })
        except Exception as exc:
            self.log.error(f"خطا در تفکیک اعضای ردشده تیپ پیچی '{type_id}': {exc}")
            return _err(exc)

    def merge_simple_bolted_types(self, type_ids: List[str]) -> Dict[str, Any]:
        try:
            if self.simple_bolted_summary is None:
                return _err("ابتدا طراحی اتصالات مفصلی پیچی را اجرا کنید.")
            typ = SimpleBoltedTypifier(self.simple_bolted_summary.config)
            typ.merge_types(self.simple_bolted_summary, list(type_ids or []))
            return _ok(self.simple_bolted_summary.to_dict())
        except Exception as exc:
            self.log.error(f"خطا در ادغام تیپ‌های پیچی: {exc}")
            return _err(exc)

    # ==========================================================================
    # ۵. منوی ۴: نقشه پلان تعاملی طبقات از ETABS (Floor Plan Type Map)
    # ==========================================================================

    def get_full_3d_model(self) -> Dict[str, Any]:
        """استخراج فشرده و سریع هندسه کل اسکلت سازه (تیر، ستون، مهاربند و تیپ‌ها) برای نمایشگر ۳بعدی InstancedMesh."""
        try:
            if self.snapshot is None:
                return _err("ابتدا مدل را استخراج یا بارگذاری کنید.")
            snap = self.snapshot
            z_by_story: Dict[str, List[float]] = {}
            for bm in snap.beams.values():
                if bm.story:
                    z_by_story.setdefault(bm.story, []).append(0.5 * (bm.coord_i[2] + bm.coord_j[2]))
            for col in snap.columns.values():
                if col.story:
                    z_by_story.setdefault(col.story, []).append(max(col.coord_i[2], col.coord_j[2]))
            for j in snap.joints.values():
                if j.story:
                    z_by_story.setdefault(j.story, []).append(j.coord[2])

            stories = sorted(
                [{"name": st, "z_m": round(sum(zs) / max(1, len(zs)), 3)} for st, zs in z_by_story.items()],
                key=lambda x: x["z_m"],
                reverse=True,
            )
            st_idx = {s["name"]: i for i, s in enumerate(stories)}

            typ_map = self.typ_summary.beam_results if self.typ_summary else {}
            simp_end_map = self.simple_summary.beam_to_end_types if self.simple_summary else {}
            simp_grp_map = {g.type_id: g for g in self.simple_summary.types} if self.simple_summary else {}
            bolted_end_map = self.simple_bolted_summary.beam_to_end_types if self.simple_bolted_summary else {}
            bolted_grp_map = {g.type_id: g for g in self.simple_bolted_summary.types} if self.simple_bolted_summary else {}
            bp_map = self.base_plate_summary.col_to_type_id if getattr(self, "base_plate_summary", None) else {}

            xs: List[float] = []
            ys: List[float] = []
            zs: List[float] = []

            cols_out = []
            for c in snap.columns.values():
                x1, y1, z1 = c.coord_i
                x2, y2, z2 = c.coord_j
                xs.extend([x1, x2]); ys.extend([y1, y2]); zs.extend([z1, z2])
                sec = c.section
                d_m = round(float(sec.d if (sec and sec.d > 0) else 0.40), 3)
                bf_m = round(float(sec.bf if (sec and sec.bf > 0) else d_m), 3)
                is_box = 1 if (sec and str(sec.shape_family).upper() in ("BOX", "CFT", "HSS")) else 0
                cols_out.append([
                    round(x1, 3), round(y1, 3), round(z1, 3),
                    round(x2, 3), round(y2, 3), round(z2, 3),
                    d_m, bf_m, is_box, st_idx.get(c.story, -1),
                    c.name, c.label, c.section_name, bp_map.get(c.name, ""),
                ])

            beams_out = []
            for bm in snap.beams.values():
                x1, y1, z1 = bm.coord_i
                x2, y2, z2 = bm.coord_j
                xs.extend([x1, x2]); ys.extend([y1, y2]); zs.extend([z1, z2])
                sec = bm.section
                d_m = round(float(sec.d if (sec and sec.d > 0) else 0.35), 3)
                bf_m = round(float(sec.bf if (sec and sec.bf > 0) else 0.18), 3)
                pin_flag = 1 if str(bm.pin_status or "").upper() == "PINNED" else 0
                cr = typ_map.get(bm.name)
                rt = cr.type_id if cr else ""
                se = simp_end_map.get(bm.name, {})
                be = bolted_end_map.get(bm.name, {})
                st_lbl = se.get("I") or se.get("J") or be.get("I") or be.get("J") or ""
                ok_flag = 0
                if cr is not None:
                    ok_flag = 1 if cr.all_checks_ok else -1
                elif st_lbl:
                    sg = simp_grp_map.get(st_lbl) or bolted_grp_map.get(st_lbl)
                    if sg and sg.design_result:
                        ok_flag = 1 if sg.design_result.all_checks_ok else -1
                beams_out.append([
                    round(x1, 3), round(y1, 3), round(z1, 3),
                    round(x2, 3), round(y2, 3), round(z2, 3),
                    d_m, bf_m, pin_flag, st_idx.get(bm.story, -1),
                    bm.name, bm.label, bm.section_name, rt, st_lbl, ok_flag,
                ])

            braces_out = []
            for br in snap.braces.values():
                x1, y1, z1 = br.coord_i
                x2, y2, z2 = br.coord_j
                xs.extend([x1, x2]); ys.extend([y1, y2]); zs.extend([z1, z2])
                sec = br.section
                d_m = round(float(sec.d if (sec and sec.d > 0) else 0.25), 3)
                braces_out.append([
                    round(x1, 3), round(y1, 3), round(z1, 3),
                    round(x2, 3), round(y2, 3), round(z2, 3),
                    d_m, st_idx.get(br.story, -1), br.name, br.label, br.section_name,
                ])

            if not xs:
                xs, ys, zs = [0.0, 10.0], [0.0, 10.0], [0.0, 4.0]
            return _ok({
                "stories": stories,
                "bounds": {
                    "min_x": round(min(xs), 3), "max_x": round(max(xs), 3),
                    "min_y": round(min(ys), 3), "max_y": round(max(ys), 3),
                    "min_z": round(min(zs), 3), "max_z": round(max(zs), 3),
                },
                "columns": cols_out,
                "beams": beams_out,
                "braces": braces_out,
            })
        except Exception as exc:
            self.log.error(f"✖ خطا در ساخت مدل ۳بعدی کل سازه: {exc}")
            return _err(exc)

    def get_floor_plan(self, story: Optional[str] = None) -> Dict[str, Any]:
        try:
            if self.snapshot is None:
                return _err("ابتدا مدل را استخراج یا بارگذاری کنید.")
            stories = self._get_sorted_stories()
            if not stories:
                return _err("هیچ طبقه‌ای در مدل یافت نشد.")
            target_story = story if (story and story in stories) else stories[0]

            typ_map = self.typ_summary.beam_results if self.typ_summary else {}
            simp_end_map = self.simple_summary.beam_to_end_types if self.simple_summary else {}
            simp_grp_map = {g.type_id: g for g in self.simple_summary.types} if self.simple_summary else {}
            bolted_end_map = self.simple_bolted_summary.beam_to_end_types if self.simple_bolted_summary else {}
            bolted_grp_map = {g.type_id: g for g in self.simple_bolted_summary.types} if self.simple_bolted_summary else {}
            scwb_map = {s.joint_name: s for s in self.scwb_results}
            pz_map = {j.joint_name: j for j in self.pz_results}

            beams_out = []
            xs, ys = [], []
            for bm in self.snapshot.beams.values():
                if bm.story != target_story:
                    continue
                x1, y1 = bm.coord_i[0], bm.coord_i[1]
                x2, y2 = bm.coord_j[0], bm.coord_j[1]
                xs.extend([x1, x2])
                ys.extend([y1, y2])
                cr = typ_map.get(bm.name)
                se = simp_end_map.get(bm.name, {})
                sti, stj = se.get("I", ""), se.get("J", "")
                be = bolted_end_map.get(bm.name, {})
                bti, btj = be.get("I", ""), be.get("J", "")
                if not sti and bti: sti = bti
                if not stj and btj: stj = btj
                g_i = (simp_grp_map.get(sti) or bolted_grp_map.get(sti)) if sti else None
                g_j = (simp_grp_map.get(stj) or bolted_grp_map.get(stj)) if stj else None
                s_grps = [g for g in (g_i, g_j) if g is not None]
                if sti and stj and sti == stj:
                    s_lbl = sti
                elif sti and stj:
                    s_lbl = f"{sti}/{stj}"
                else:
                    s_lbl = sti or stj
                s_ok = all(g.design_result.all_checks_ok for g in s_grps if g.design_result) if s_grps else None
                s_dcr = max((g.design_result.max_dcr for g in s_grps if g.design_result), default=0.0)
                s_gov = max(s_grps, key=lambda g: g.max_ru_kN) if s_grps else None
                beams_out.append({
                    "name": bm.name,
                    "label": bm.label,
                    "section": bm.section_name,
                    "pin_status": bm.pin_status,
                    "direction": bm.direction,
                    "x1": round(x1, 3), "y1": round(y1, 3),
                    "x2": round(x2, 3), "y2": round(y2, 3),
                    "length_m": round(bm.length_real, 2),
                    "type_id": cr.type_id if cr else "",
                    "conn_type": cr.conn_type if cr else "",
                    "max_dcr": cr.max_dcr if cr else 0.0,
                    "ok": cr.all_checks_ok if cr else None,
                    "simple_type_i": sti,
                    "simple_type_j": stj,
                    "bolted_type_i": bti,
                    "bolted_type_j": btj,
                    "simple_type_label": s_lbl,
                    "simple_conn_type": s_gov.conn_type if s_gov else "",
                    "simple_primary_spec": (s_gov.design_result.primary_spec if (s_gov and s_gov.design_result) else ""),
                    "simple_support_kind": s_gov.support_kind if s_gov else "",
                    "simple_coped": bool(s_gov.is_coped_top) if s_gov else False,
                    "simple_skew_deg": s_gov.skew_bucket_deg if s_gov else 0,
                    "simple_ru_max": round(s_gov.max_ru_kN, 1) if s_gov else 0.0,
                    "simple_dcr": round(s_dcr, 3),
                    "simple_ok": s_ok,
                })

            joints_out = []
            for j in self.snapshot.joints.values():
                if j.story != target_story:
                    continue
                x, y = j.coord[0], j.coord[1]
                xs.append(x)
                ys.append(y)
                sc = scwb_map.get(j.name)
                pz = pz_map.get(j.name)
                col_bot = self.snapshot.columns.get(j.column_below) if j.column_below else None
                joints_out.append({
                    "name": j.name,
                    "x": round(x, 3), "y": round(y, 3),
                    "col_label": col_bot.label if col_bot else "",
                    "col_section": col_bot.section_name if col_bot else "",
                    "scwb_ok": sc.overall_ok if sc else None,
                    "scwb_x": sc.dir_x.ratio if (sc and sc.dir_x) else None,
                    "scwb_y": sc.dir_y.ratio if (sc and sc.dir_y) else None,
                    "doubler_max": max(pz.max_t_doubler_x_mm, pz.max_t_doubler_y_mm) if pz else 0.0,
                    "cont_max": pz.max_t_continuity_mm if pz else 0.0,
                })

            if not xs:
                xs, ys = [0.0, 10.0], [0.0, 10.0]

            return _ok({
                "stories": stories,
                "story": target_story,
                "bounds": {
                    "min_x": round(min(xs), 3), "max_x": round(max(xs), 3),
                    "min_y": round(min(ys), 3), "max_y": round(max(ys), 3),
                },
                "beams": beams_out,
                "joints": joints_out,
            })
        except Exception as exc:
            return _err(exc)

    # ==========================================================================
    # ۶. منوی ۵ (ستون قوی SCWB) و منوی ۶ (چشمه اتصال Panel Zone)
    # ==========================================================================
    def run_scwb_check(self, min_ratio: float = 1.0, enable_cft: Optional[bool] = None) -> Dict[str, Any]:
        try:
            if self.snapshot is None:
                return _err("ابتدا مدل را استخراج یا بارگذاری کنید.")
            self.config.design.scwb_min_ratio = float(min_ratio)
            if enable_cft is not None:
                self.config.design.enable_cft_composite_effects = bool(enable_cft)
            conn_map = self.typ_summary.beam_results if self.typ_summary else None
            self.scwb_results = check_scwb_all_joints(self.snapshot, self.config.design, conn_map)

            rows = []
            for s in self.scwb_results:
                cb = self.snapshot.columns.get(s.bottom_col_name)
                ct = self.snapshot.columns.get(s.above_col_name) if s.above_col_name in self.snapshot.columns else None
                rows.append({
                    "joint_name": s.joint_name,
                    "story": s.story,
                    "is_roof": s.is_roof,
                    "bottom_col_label": s.bottom_col_label,
                    "bottom_col_section": s.bottom_col_section,
                    "above_col_section": s.above_col_section,
                    "col_dims": self._sec_to_col_dims(cb.section if cb else None),
                    "above_col_dims": self._sec_to_col_dims(ct.section if ct else None) if ct else None,
                    "overall_ok": s.overall_ok,
                    "dir_x": s.dir_x.to_dict() if s.dir_x else None,
                    "dir_y": s.dir_y.to_dict() if s.dir_y else None,
                })

            n_ok = sum(1 for r in rows if r["overall_ok"])
            return _ok({
                "total": len(rows),
                "passed": n_ok,
                "failed": len(rows) - n_ok,
                "rows": rows,
            })
        except Exception as exc:
            self.log.error(f"خطا در کنترل SCWB: {exc}")
            return _err(exc)

    def run_panel_zone_check(self, panel_zone_modeled: bool = False, enable_cft: Optional[bool] = None) -> Dict[str, Any]:
        try:
            if self.snapshot is None:
                return _err("ابتدا مدل را استخراج یا بارگذاری کنید.")
            self.config.design.panel_zone_modeled = bool(panel_zone_modeled)
            if enable_cft is not None:
                self.config.design.enable_cft_composite_effects = bool(enable_cft)
            conn_map = self.typ_summary.beam_results if self.typ_summary else None
            self.pz_results = design_panel_zone_all_joints(self.snapshot, self.config.design, conn_map)

            rows = []
            for j in self.pz_results:
                col_obj = self.snapshot.columns.get(j.bottom_col_name)
                c_sec = col_obj.section if col_obj else None
                d_bm_mm = 400.0
                for d_obj in (j.dir_x, j.dir_y):
                    if d_obj and d_obj.critical_beam in self.snapshot.beams:
                        bs = self.snapshot.beams[d_obj.critical_beam].section
                        if bs and bs.d > 0:
                            d_bm_mm = max(d_bm_mm, round(bs.d * 1000.0, 1))

                item = j.to_dict()
                item["col_dims"] = {
                    "family": c_sec.shape_family if c_sec else "BOX",
                    "d_mm": round(c_sec.d * 1000.0, 1) if c_sec else 350.0,
                    "bf_mm": round(c_sec.bf * 1000.0, 1) if c_sec else 350.0,
                    "tf_mm": round(c_sec.tf * 1000.0, 1) if c_sec else 15.0,
                    "tw_mm": round(c_sec.tw * 1000.0, 1) if c_sec else 12.0,
                    "d2_mm": round(c_sec.d_sec2 * 1000.0, 1) if c_sec else 350.0,
                    "bf2_mm": round(c_sec.bf_sec2 * 1000.0, 1) if c_sec else 350.0,
                    "tf2_mm": round(c_sec.tf_sec2 * 1000.0, 1) if c_sec else 15.0,
                    "tw2_mm": round(c_sec.tw_sec2 * 1000.0, 1) if c_sec else 12.0,
                    "beam_d_mm": d_bm_mm,
                }
                rows.append(item)

            n_dp = sum(1 for j in self.pz_results if j.max_t_doubler_x_mm > 0 or j.max_t_doubler_y_mm > 0)
            n_cp = sum(1 for j in self.pz_results if j.max_t_continuity_mm > 0)
            return _ok({
                "total": len(rows),
                "need_doubler": n_dp,
                "need_continuity": n_cp,
                "rows": rows,
            })
        except Exception as exc:
            self.log.error(f"خطا در کنترل چشمه اتصال: {exc}")
            return _err(exc)

    # ==========================================================================
    # ۷. منوی ۷: سخت‌کننده‌های جان تیر + مهاربندهای EBF / CBF و ورق گاست
    # ==========================================================================
    def run_stiffeners_and_bracing(self) -> Dict[str, Any]:
        try:
            if self.snapshot is None:
                return _err("ابتدا مدل را استخراج یا بارگذاری کنید.")
            params = self.config.design
            conn_map = self.typ_summary.beam_results if self.typ_summary else None
            b_filter = list(conn_map.keys()) if conn_map else None

            self.stiffener_results = analyze_beam_stiffeners_all(self.snapshot, params, conn_map, beam_filter=b_filter)
            self.braced_nodes = detect_braced_bays(self.snapshot)

            gussets: List[GussetPlateDesignResult] = []
            for br in list(self.snapshot.braces.values())[:60]:
                if br.section and br.section.area > 0:
                    try:
                        gussets.append(design_gusset_plate(br, params))
                    except Exception:
                        pass
            self.gusset_results = gussets

            stiff_need = [r.to_dict() for r in self.stiffener_results if r.recommendation != "NONE"]
            return _ok({
                "stiffeners_total": len(self.stiffener_results),
                "stiffeners_needed_count": len(stiff_need),
                "stiffeners_rows": stiff_need[:150] if stiff_need else [r.to_dict() for r in self.stiffener_results[:80]],
                "braces_total": len(self.snapshot.braces),
                "braced_nodes": [asdict(bn) for bn in self.braced_nodes[:120]],
                "gussets": [g.to_dict() for g in gussets],
            })
        except Exception as exc:
            self.log.error(f"خطا در تحلیل سخت‌کننده و مهاربند: {exc}")
            return _err(exc)

    def calc_ebf_link_quick(self, req: Dict[str, Any]) -> Dict[str, Any]:
        try:
            d = float(req.get("d_mm", 500)) / 1000.0
            bf = float(req.get("bf_mm", 220)) / 1000.0
            tf = float(req.get("tf_mm", 20)) / 1000.0
            tw = float(req.get("tw_mm", 12)) / 1000.0
            e_m = float(req.get("e_m", 1.10))
            vu = float(req.get("vu_kN", 500))
            pu = float(req.get("pu_kN", 0.0) or 0.0)
            fy_mpa = float(req.get("fy_mpa", 240))
            is_box = str(req.get("shape_family", "I")).upper() == "BOX"
            hw = max(0.02, d - 2.0 * tf)
            a_web = (2.0 * hw * tw) if is_box else (hw * tw)
            sec = SectionGeometry(
                name=str(req.get("name", f"{'BOX' if is_box else 'PG'}{int(d*1000)}")),
                shape_family="BOX" if is_box else "I", d=d, bf=bf, tf=tf, tw=tw,
                area=2.0 * bf * tf + a_web,
                z33=bf * tf * (d - tf) + 0.25 * (2.0 * tw if is_box else tw) * (hw ** 2),
            )
            mat = MaterialProps(name="Steel", fy=fy_mpa * 1000.0, fu=370_000.0 if fy_mpa <= 260 else 520_000.0)
            res = design_ebf_link(
                sec.name, sec, mat, link_length_e_m=e_m, params=self.config.design,
                vu_analysis_kN=vu, pu_analysis_kN=pu,
                delta_p_m=float(req.get("delta_p_mm", 0.0) or 0.0) / 1000.0,
                bay_L_m=float(req.get("bay_L_m", 6.0) or 6.0),
                story_h_m=float(req.get("story_h_m", 3.5) or 3.5),
                ebf_layout=str(req.get("ebf_layout", "CENTER")),
            )
            return _ok(res.to_dict())
        except Exception as exc:
            return _err(exc)


    # ==========================================================================
    # ۷-ب. منوی ۸: مهار جانبی و پیچشی تیرها (Beam Bracing / Fly-Brace — AISC App.6)
    # ==========================================================================
    def run_beam_bracing_scan(self, req: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        try:
            if self.snapshot is None:
                return _err("ابتدا مدل را استخراج یا Snapshot بارگذاری کنید.")
            od = req or {}
            btype = str(od.get("bracing_type", "NODAL_TORSIONAL"))
            angle = float(od.get("brace_angle_deg", 45.0))
            at_hinge = bool(od.get("at_plastic_hinge", False))
            fc_mpa = float(od.get("fc_slab_mpa", 25.0))
            fixed_only = bool(od.get("fixed_only", True))
            consider_sec = bool(od.get("consider_secondary_beams", True))

            self.beam_bracing_results = design_beam_bracing_all(
                self.snapshot,
                self.config.design,
                bracing_type=btype,
                brace_angle_deg=angle,
                at_plastic_hinge=at_hinge,
                fc_slab_mpa=fc_mpa,
                fixed_only=fixed_only,
                consider_secondary_beams=consider_sec,
            )
            need_list = [r for r in self.beam_bracing_results if r.bracing_needed]
            tot_braces = sum(r.n_braces for r in need_list)
            ok_cnt = sum(1 for r in self.beam_bracing_results if r.is_ok)

            return _ok({
                "total": len(self.beam_bracing_results),
                "need_count": len(need_list),
                "total_braces_qty": tot_braces,
                "passed": ok_cnt,
                "failed": len(self.beam_bracing_results) - ok_cnt,
                "rows": [r.to_dict() for r in self.beam_bracing_results[:300]],
            })
        except Exception as exc:
            self.log.error(f"خطا در اسکن مهار جانبی تیرها: {exc}")
            return _err(exc)

    def calc_beam_bracing_quick(self, req: Dict[str, Any]) -> Dict[str, Any]:
        try:
            d = float(req.get("d_mm", 400.0)) / 1000.0
            bf = float(req.get("bf_mm", 180.0)) / 1000.0
            tf = float(req.get("tf_mm", 13.5)) / 1000.0
            tw = float(req.get("tw_mm", 8.6)) / 1000.0
            L_m = float(req.get("span_L_m", 7.5))
            fy_mpa = float(req.get("fy_mpa", 240.0))
            duc = str(req.get("ductility", "IMF")).upper()
            btype = str(req.get("bracing_type", "NODAL_TORSIONAL")).upper()
            n_ov = int(req.get("n_braces", 0) or 0)
            angle = float(req.get("brace_angle_deg", 45.0))
            cb = float(req.get("cb", 1.0))
            at_hinge = bool(req.get("at_plastic_hinge", False))
            fc_mpa = float(req.get("fc_slab_mpa", 25.0))

            hw = max(0.02, d - 2.0 * tf)
            area = 2.0 * bf * tf + hw * tw
            i22 = 2.0 * tf * (bf ** 3) / 12.0 + hw * (tw ** 3) / 12.0
            r22 = (i22 / area) ** 0.5 if area > 0 else 0.03
            z33 = bf * tf * (d - tf) + 0.25 * tw * (hw ** 2)

            sec = SectionGeometry(
                name=str(req.get("name", f"B{int(d*1000)}x{int(bf*1000)}")),
                shape_family="I", d=d, bf=bf, tf=tf, tw=tw,
                area=area, i22=i22, r22=r22, z33=z33,
            )
            fu_mpa = 370.0 if fy_mpa <= 260.0 else 520.0
            mat = MaterialProps(name="Steel", fy=fy_mpa * 1000.0, fu=fu_mpa * 1000.0, efy=fy_mpa * 1150.0, e=200_000_000.0)
            res = design_beam_bracing_single(
                beam_name="QUICK", beam_label="QUICK", story="Custom",
                sec=sec, mat=mat, span_L_m=L_m, params=self.config.design,
                ductility=duc, bracing_type=btype, n_braces_override=n_ov,
                brace_angle_deg=angle, cb=cb, at_plastic_hinge=at_hinge, fc_slab_mpa=fc_mpa,
            )
            return _ok(res.to_dict())
        except Exception as exc:
            return _err(exc)

    # ==========================================================================
    # ۸. منوی ۸: لیستوفر شفاف (BOM)، چیدمان ۲بعدی شیت و خروجی Excel / Word
    # ==========================================================================

    # ==========================================================================
    # ۹. منوی ۹: طراحی جامع راهپله فولادی (انتخاب روی پلان + معماری + بارگذاری + اتصالات)
    # ==========================================================================
    @staticmethod
    def _dict_to_stair_config(req: Dict[str, Any]) -> StairConfigInput:
        raw_layers = req.get("custom_layers")
        layers = [StairMaterialLayer.from_dict(x) for x in raw_layers] if isinstance(raw_layers, list) and raw_layers else None
        return StairConfigInput(
            stair_layout=str(req.get("stair_layout", "TWO_FLIGHT")),
            fit_mode=str(req.get("fit_mode", "OPTIMAL")),
            deck_system=str(req.get("deck_system", "METAL_DECK")),
            occupancy=str(req.get("occupancy", "RESIDENTIAL")),
            box_length_clear_m=float(req.get("box_length_clear_m", 4.80)),
            box_width_clear_m=float(req.get("box_width_clear_m", 2.50)),
            story_height_m=float(req.get("story_height_m", 3.20)),
            top_beam_depth_m=float(req.get("top_beam_depth_m", 0.40)),
            finish_thick_m=float(req.get("finish_thick_m", 0.10)),
            flight_width_override_m=float(req.get("flight_width_override_m", 0.0) or 0.0),
            landing_floor_len_override_m=float(req.get("landing_floor_len_override_m", 0.0) or 0.0),
            landing_mid_len_override_m=float(req.get("landing_mid_len_override_m", 0.0) or 0.0),
            eye_gap_override_m=float(req.get("eye_gap_override_m", 0.0) or 0.0),
            riser_h_override_cm=float(req.get("riser_h_override_cm", 0.0) or 0.0),
            tread_b_override_cm=float(req.get("tread_b_override_cm", 0.0) or 0.0),
            n_risers_override=int(req.get("n_risers_override", 0) or 0),
            ramp_horiz_override_m=float(req.get("ramp_horiz_override_m", 0.0) or 0.0),
            rotation_deg=int(req.get("rotation_deg", 0) or 0),
            flip_direction=bool(req.get("flip_direction", False)),
            live_load_kN_m2=float(req.get("live_load_kN_m2", 5.0)),
            floor_landing_built_with_slab=bool(req.get("floor_landing_built_with_slab", False)),
            include_eye_in_load=bool(req.get("include_eye_in_load", True)),
            use_ramp_load_for_landing=bool(req.get("use_ramp_load_for_landing", False)),
            custom_layers=layers,
            stringers_per_flight=int(req.get("stringers_per_flight", 2) or 2),
            stringer_profile_override=str(req.get("stringer_profile_override", "AUTO")),
            landing_beam_profile_override=str(req.get("landing_beam_profile_override", "AUTO")),
            steel_grade=str(req.get("steel_grade", "ST37")),
            weld_electrode=str(req.get("weld_electrode", "E70")),
            weld_inspection=str(req.get("weld_inspection", "MABHAS10_1401")),
            support_connection_type=str(req.get("support_connection_type", "STEEL_BEAM_DOUBLE_ANGLE")),
            fc_concrete_mpa=float(req.get("fc_concrete_mpa", 25.0)),
            stair_seismic_mode=str(req.get("stair_seismic_mode", "SLIDING_P6" if req.get("seismic_isolation_p6", False) else "ALL_PINNED")).upper(),
            seismic_isolation_p6=(str(req.get("stair_seismic_mode", "SLIDING_P6" if req.get("seismic_isolation_p6", False) else "ALL_PINNED")).upper() == "SLIDING_P6"),
            conn_shear_mode=str(req.get("conn_shear_mode", "ANALYSIS_ONLY")).upper(),
            conn_shear_capacity_pct=float(req.get("conn_shear_capacity_pct", 0.45)),
            lateral_bracing_at_kinks=bool(req.get("lateral_bracing_at_kinks", False)),
            confirmed_by_user=bool(req.get("confirmed_by_user", False)),
        )

    def get_stair_plan_data(self, story: Optional[str] = None) -> Dict[str, Any]:
        try:
            if self.snapshot is None:
                return _ok({"has_snapshot": False, "stories": [], "story": "", "beams": [], "columns": [], "bounds": {}})
            stories = self._get_sorted_stories()
            target = story if (story and story in stories) else (stories[0] if stories else "")
            beams_out, cols_out, xs, ys = [], [], [], []
            for bm in self.snapshot.beams.values():
                if target and bm.story != target:
                    continue
                x1, y1, x2, y2 = bm.coord_i[0], bm.coord_i[1], bm.coord_j[0], bm.coord_j[1]
                xs.extend([x1, x2]); ys.extend([y1, y2])
                beams_out.append({"label": bm.label, "pin_status": bm.pin_status, "x1": round(x1, 3), "y1": round(y1, 3), "x2": round(x2, 3), "y2": round(y2, 3)})
            for col in self.snapshot.columns.values():
                if target and col.story != target:
                    continue
                cx, cy = col.coord_i[0], col.coord_i[1]
                xs.append(cx); ys.append(cy)
                cols_out.append({"label": col.label, "x": round(cx, 3), "y": round(cy, 3)})
            bounds = {"min_x": min(xs) if xs else 0.0, "max_x": max(xs) if xs else 10.0, "min_y": min(ys) if ys else 0.0, "max_y": max(ys) if ys else 10.0}
            return _ok({"has_snapshot": True, "stories": stories, "story": target, "beams": beams_out, "columns": cols_out, "bounds": bounds})
        except Exception as exc:
            return _err(exc)

    def _stair_sidecar_path(self) -> Path:
        raw_nm = ""
        if self.snapshot is not None and getattr(self.snapshot, "model_filename", ""):
            raw_nm = Path(self.snapshot.model_filename).stem
        if not raw_nm:
            raw_nm = self.config.project_name or "default_project"
        safe = "".join(ch if (ch.isalnum() or ch in ("_", "-")) else "_" for ch in raw_nm).strip("_") or "project"
        return Path("Report") / f"stair_layout_{safe}.json"

    def _persist_all_staircases_sidecar(self) -> None:
        try:
            from bim.staircase_builder import save_stair_layout_sidecar
            rows = []
            for sid, item in self.staircases.items():
                ex = item.get("extraction")
                rows.append({
                    "stair_id": sid,
                    "title": item.get("title") or sid,
                    "story_start": item.get("story_start") or "ALL",
                    "story_end": item.get("story_end") or "ALL",
                    "extraction": ex.to_dict() if ex is not None else None,
                    "config": item.get("config_dict") or {},
                })
            save_stair_layout_sidecar(self._stair_sidecar_path(), staircases_list=rows, active_stair_id=self.active_stair_id)
        except Exception as exc:
            self.log.debug(f"خطا در ذخیره sidecar راهپله‌ها: {exc}")

    def _sync_active_stair_pointers(self) -> None:
        cur = self.staircases.get(self.active_stair_id)
        if cur:
            self.stair_extraction = cur.get("extraction")
            self.stair_package = cur.get("package")
        else:
            self.stair_extraction = None
            self.stair_package = None
    def _collect_all_ready_staircases(self) -> Optional[List[Dict[str, Any]]]:
        """آماده‌سازی تمام دستگاه‌های پله تعریف‌شده (حتی آنهایی که فقط باکسشان روی پلان انتخاب شده با طراحی خودکار)."""
        tmpl_cfg = next((v.get("config_dict") for v in self.staircases.values() if v.get("config_dict")), None)
        ready = []
        for sid, item in self.staircases.items():
            if item.get("package") is None and item.get("extraction") is not None:
                ex = item["extraction"]
                try:
                    if tmpl_cfg:
                        c_d = dict(tmpl_cfg)
                        c_d["box_length_clear_m"] = ex.box_length_clear_m
                        c_d["box_width_clear_m"] = ex.box_width_clear_m
                        c_d["top_beam_depth_m"] = ex.perimeter_beam_depth_m
                        for k_ov in ("flight_width_override_m", "landing_floor_len_override_m", "landing_mid_len_override_m", "ramp_horiz_override_m"):
                            c_d[k_ov] = 0.0
                        cfg = self._dict_to_stair_config(c_d)
                        wall_q = float(c_d.get("wall_dead_on_landing_beam_kN_m", 4.5))
                    else:
                        cfg = StairConfigInput(
                            box_length_clear_m=ex.box_length_clear_m,
                            box_width_clear_m=ex.box_width_clear_m,
                            top_beam_depth_m=ex.perimeter_beam_depth_m,
                        )
                        wall_q = 4.5
                    item["package"] = run_full_staircase_design(cfg, extracted_box=ex, wall_dead_on_landing_beam_kN_m=wall_q)
                except Exception as exc:
                    self.log.warning(f"طراحی خودکار {sid} ناموفق: {exc}")
            if item.get("package") is not None:
                ready.append(item)
        return ready or None
    def _staircases_summary_list(self) -> List[Dict[str, Any]]:
        out = []
        for sid, item in self.staircases.items():
            ex = item.get("extraction")
            pkg = item.get("package")
            out.append({
                "stair_id": sid,
                "title": item.get("title") or sid,
                "story_start": item.get("story_start") or "ALL",
                "story_end": item.get("story_end") or "ALL",
                "box_clear": f"{ex.box_length_clear_m}×{ex.box_width_clear_m}m" if ex else "-",
                "box": {"x0": ex.x_min_m, "x1": ex.x_max_m, "y0": ex.y_min_m, "y1": ex.y_max_m} if ex else None,
                "stringer": pkg.stringer.profile_name if pkg else "-",
                "designed": pkg is not None,
                "is_active": sid == self.active_stair_id,
            })
        return out

    def _try_restore_stair_sidecar(self) -> None:
        try:
            from bim.staircase_builder import load_stair_layout_sidecar
            from design.staircase.models import StairBoxExtraction, StairStoryLevel
            data = load_stair_layout_sidecar(self._stair_sidecar_path())
            if not data or not isinstance(data, dict):
                return
            for idx, entry in enumerate(data.get("staircases") or [], 1):
                if not isinstance(entry, dict):
                    continue
                sid = str(entry.get("stair_id") or f"STAIR-{idx}")
                ex_obj = None
                ex_d = entry.get("extraction")
                if isinstance(ex_d, dict) and float(ex_d.get("x_max_m", 0) or 0) > float(ex_d.get("x_min_m", 0) or 0) + 0.5:
                    st_list = [
                        StairStoryLevel(**{k: v for k, v in s.items() if k in StairStoryLevel.__dataclass_fields__})
                        for s in (ex_d.get("stories") or []) if isinstance(s, dict)
                    ]
                    ex_clean = {k: v for k, v in ex_d.items() if k in StairBoxExtraction.__dataclass_fields__ and k != "stories"}
                    ex_obj = StairBoxExtraction(**ex_clean, stories=st_list)
                cfg_d = entry.get("config") or {}
                pkg_obj = None
                if ex_obj is not None:
                    if cfg_d:
                        cfg = self._dict_to_stair_config(cfg_d)
                        wall_q = float(cfg_d.get("wall_dead_on_landing_beam_kN_m", 4.5))
                    else:
                        cfg = StairConfigInput(
                            box_length_clear_m=ex_obj.box_length_clear_m,
                            box_width_clear_m=ex_obj.box_width_clear_m,
                            top_beam_depth_m=ex_obj.perimeter_beam_depth_m,
                        )
                        wall_q = 4.5
                    pkg_obj = run_full_staircase_design(cfg, extracted_box=ex_obj, wall_dead_on_landing_beam_kN_m=wall_q)
                if ex_obj is not None or pkg_obj is not None:
                    self.staircases[sid] = {
                        "stair_id": sid,
                        "title": str(entry.get("title") or sid),
                        "story_start": str(entry.get("story_start") or "ALL"),
                        "story_end": str(entry.get("story_end") or "ALL"),
                        "extraction": ex_obj,
                        "config_dict": cfg_d,
                        "package": pkg_obj,
                    }
            if self.staircases:
                act = str(data.get("active_stair_id") or "")
                self.active_stair_id = act if act in self.staircases else next(iter(self.staircases))
                self._sync_active_stair_pointers()
                self.log.info(f"تعداد {len(self.staircases)} دستگاه راهپله ذخیره‌شده خودکار بازیابی شد.")
        except Exception as exc:
            self.log.debug(f"عدم بازیابی جانمایی راهپله: {exc}")

    def list_staircases(self) -> Dict[str, Any]:
        """فهرست تمام دستگاه‌های راهپله تعریف‌شده در پروژه + اطلاعات پله فعال."""
        cur = self.staircases.get(self.active_stair_id) or {}
        ex = cur.get("extraction")
        pkg = cur.get("package")
        return _ok({
            "active_stair_id": self.active_stair_id,
            "staircases": self._staircases_summary_list(),
            "active_entry": {
                "stair_id": self.active_stair_id,
                "title": cur.get("title") or self.active_stair_id,
                "story_start": cur.get("story_start") or "ALL",
                "story_end": cur.get("story_end") or "ALL",
                "extraction": ex.to_dict() if ex is not None else None,
                "config": cur.get("config_dict") or {},
                "package": pkg.to_dict() if pkg is not None else None,
            },
        })

    def select_or_create_staircase(self, stair_id: str = "", create_new: bool = False, title: str = "") -> Dict[str, Any]:
        """انتخاب یک دستگاه پله یا ایجاد دستگاه پله جدید (STAIR-2, STAIR-3, ...)."""
        if create_new or not stair_id:
            n = 1
            while f"STAIR-{n}" in self.staircases:
                n += 1
            sid = f"STAIR-{n}"
            self.staircases[sid] = {
                "stair_id": sid,
                "title": title or f"راهپله {n}",
                "story_start": "ALL",
                "story_end": "ALL",
                "extraction": None,
                "config_dict": {},
                "package": None,
            }
            self.active_stair_id = sid
            self._sync_active_stair_pointers()
            self._persist_all_staircases_sidecar()
            return self.list_staircases()
        if stair_id in self.staircases:
            self.active_stair_id = stair_id
            self._sync_active_stair_pointers()
        return self.list_staircases()

    def delete_staircase(self, stair_id: str) -> Dict[str, Any]:
        """حذف یک دستگاه راهپله از لیست چندپله‌ای پروژه."""
        if stair_id in self.staircases:
            del self.staircases[stair_id]
        self.active_stair_id = next(iter(self.staircases), "STAIR-1")
        self._sync_active_stair_pointers()
        self._persist_all_staircases_sidecar()
        return self.list_staircases()

    def update_staircase_meta(self, stair_id: str, title: str = "", story_start: str = "ALL", story_end: str = "ALL") -> Dict[str, Any]:
        """تنظیم عنوان و محدوده طبقات (از طبقه تا طبقه) برای دستگاه راهپله فعال."""
        sid = stair_id or self.active_stair_id
        entry = self.staircases.setdefault(sid, {"stair_id": sid, "title": sid, "story_start": "ALL", "story_end": "ALL", "extraction": None, "config_dict": {}, "package": None})
        if title:
            entry["title"] = title
        entry["story_start"] = story_start or "ALL"
        entry["story_end"] = story_end or "ALL"
        self._persist_all_staircases_sidecar()
        return self.list_staircases()

    def extract_stair_box(self, req: Dict[str, Any]) -> Dict[str, Any]:
        try:
            if self.snapshot is None:
                return _err("ابتدا مدل ETABS یا Snapshot را در منوی ۱ بارگذاری کنید.")
            ex = extract_stair_box_from_plan(
                self.snapshot,
                x_min_m=float(req.get("x_min_m", 0.0)),
                x_max_m=float(req.get("x_max_m", 4.5)),
                y_min_m=float(req.get("y_min_m", 0.0)),
                y_max_m=float(req.get("y_max_m", 2.6)),
                story_ref=req.get("story_ref"),
                ramp_along_axis=str(req.get("ramp_along_axis", "AUTO")),
            )
            self.stair_extraction = ex
            sid = str(req.get("stair_id") or self.active_stair_id or "STAIR-1")
            self.active_stair_id = sid
            entry = self.staircases.setdefault(sid, {"stair_id": sid, "title": sid, "story_start": "ALL", "story_end": "ALL", "extraction": None, "config_dict": {}, "package": None})
            entry["extraction"] = ex
            self._persist_all_staircases_sidecar()
            self.log.info(f"باکس راهپله استخراج شد: خالص {ex.box_length_clear_m}×{ex.box_width_clear_m}m ({len(ex.stories)} طبقه)")
            return _ok({"extraction": ex.to_dict()})
        except Exception as exc:
            return _err(exc)

    def get_stair_default_layers(self, deck_system: str = "METAL_DECK") -> Dict[str, Any]:
        try:
            layers = get_default_material_layers(deck_system)
            return _ok({"deck_system": deck_system.upper(), "layers": [ly.to_dict() for ly in layers]})
        except Exception as exc:
            return _err(exc)

    def preview_stair_architecture(self, req: Dict[str, Any]) -> Dict[str, Any]:
        try:
            cfg = self._dict_to_stair_config(req or {})
            stories = self.stair_extraction.stories if self.stair_extraction else None
            arch = compute_stair_architecture(cfg, extracted_stories=stories)
            load = compute_stair_loading(cfg, arch)
            return _ok({"architecture": arch.to_dict(), "loading": load.to_dict()})
        except Exception as exc:
            return _err(exc)

    def run_staircase_design(self, req: Dict[str, Any]) -> Dict[str, Any]:
        try:
            cfg = self._dict_to_stair_config(req or {})
            wall_q = float((req or {}).get("wall_dead_on_landing_beam_kN_m", 4.5))
            pkg = run_full_staircase_design(cfg, extracted_box=self.stair_extraction, wall_dead_on_landing_beam_kN_m=wall_q)
            self.stair_package = pkg
            sid = str((req or {}).get("stair_id") or self.active_stair_id or "STAIR-1")
            self.active_stair_id = sid
            entry = self.staircases.setdefault(sid, {"stair_id": sid, "title": sid, "story_start": "ALL", "story_end": "ALL", "extraction": self.stair_extraction, "config_dict": {}, "package": None})
            entry["extraction"] = self.stair_extraction
            entry["config_dict"] = dict(req or {})
            entry["package"] = pkg
            if (req or {}).get("story_start"):
                entry["story_start"] = str(req["story_start"])
            if (req or {}).get("story_end"):
                entry["story_end"] = str(req["story_end"])
            self._persist_all_staircases_sidecar()
            st_lbl = "OK" if pkg.all_checks_ok else "CHECK"
            self.log.info(
                f"طراحی و تیپ‌بندی راهپله برای {len(pkg.architecture.story_levels)} طبقه ({len(pkg.story_types)} تیپ) کامل شد -> "
                f"شمشیری مرجع: {pkg.stringer.profile_name} (DCR={pkg.stringer.max_dcr}) | تیر پاگرد: {pkg.landing_beam.profile_name} | وضعیت: {st_lbl}"
            )
            return _ok(pkg.to_dict())
        except Exception as exc:
            self.log.error(f"خطا در طراحی راهپله: {exc}")
            return _err(exc)

    def run_bom_and_nesting(self, sheet_size: str = "6000x1500", include_pz: bool = True) -> Dict[str, Any]:
        try:
            if not any([
                self.typ_summary, self.simple_summary, self.simple_bolted_summary,
                self.continuous_summary, self.pz_results, self.base_plate_summary,
                self.column_splice_summary, self.gusset_results, self.bracing_summary, self.beam_bracing_results,
            ]):
                return _err("ابتدا حداقل یکی از ماژول‌های طراحی (اتصالات، چشمه اتصال، کف‌ستون یا وصله ستون) را اجرا کنید.")
            sh_l, sh_w = [float(x) for x in sheet_size.lower().split("x")]
            self.config.design.sheet_length_mm = sh_l
            self.config.design.sheet_width_mm = sh_w

            pz_arg = self.pz_results if (include_pz and self.pz_results) else None
            bom = NestingOptimizer(self.config.design).run(
                typ_summary=self.typ_summary, pz_results=pz_arg, snap=self.snapshot,
                simple_summary=self.simple_summary,
                simple_bolted_summary=self.simple_bolted_summary,
                continuous_summary=self.continuous_summary,
                base_plate_summary=self.base_plate_summary,
                column_splice_summary=self.column_splice_summary,
                gusset_results=self.gusset_results or None,
                bracing_summary=self.bracing_summary,
                beam_bracing_results=self.beam_bracing_results or None,
            )
            self.bom_report = bom

            bom_rows = [
                {
                    "part_code": pc.part_code,
                    "category": pc.category,
                    "thickness_mm": pc.thickness_mm,
                    "length_mm": round(pc.length_mm, 1),
                    "width_mm": round(pc.width_mm, 1),
                    "quantity": pc.quantity,
                    "total_weight_kg": round(pc.total_weight_kg, 1),
                }
                for pc in bom.plate_pieces
            ]
            bom_rows.sort(key=lambda x: (x["thickness_mm"], -x["total_weight_kg"]))

            return _ok({
                "sheet_length_mm": bom.sheet_length_mm,
                "sheet_width_mm": bom.sheet_width_mm,
                "summary": {
                    "total_sheets": bom.total_sheets,
                    "total_net_plate_kg": bom.total_net_plate_kg,
                    "total_gross_plate_kg": bom.total_gross_plate_kg,
                    "total_waste_kg": bom.total_waste_kg,
                    "overall_waste_pct": bom.overall_waste_pct,
                    "total_bolts": sum(bom.bolts_summary.values()),
                },
                "thickness_rows": [n.to_dict(include_placements=False) for n in bom.nesting_by_thickness],
                "bolts_summary": bom.bolts_summary,
                "angle_bars_summary": bom.angle_bars_summary,
                "consolidation_suggestions": [s.to_dict() for s in bom.consolidation_suggestions],
                "plate_bom": bom_rows[:350],
            })
        except Exception as exc:
            self.log.error(f"خطا در تولید BOM و Nesting: {exc}")
            return _err(exc)

    def get_sheet_cutmap(self, thickness_mm: float, sheet_index: int = 1) -> Dict[str, Any]:
        """ارسال مختصات دقیق یک شیت خاص برای رسم تعاملی SVG."""
        try:
            if self.bom_report is None:
                return _err("ابتدا BOM را اجرا کنید.")
            t_val = float(thickness_mm)
            match = next(
                (n for n in self.bom_report.nesting_by_thickness if abs(n.thickness_mm - t_val) < 0.2),
                None,
            )
            if match is None or not match.sheets:
                return _err("شیتی برای این ضخامت یافت نشد.")
            idx = max(0, min(len(match.sheets) - 1, int(sheet_index) - 1))
            sh = match.sheets[idx]
            return _ok({
                "thickness_mm": sh.thickness_mm,
                "sheet_index": sh.sheet_index,
                "sheets_count": len(match.sheets),
                "sheet_length_mm": sh.sheet_length_mm,
                "sheet_width_mm": sh.sheet_width_mm,
                "utilization_pct": sh.utilization_pct,
                "waste_pct": sh.waste_pct,
                "placements": [asdict(p) for p in sh.placements],
            })
        except Exception as exc:
            return _err(exc)

    def export_excel_dialog(self) -> Dict[str, Any]:
        try:
            if not any([self.typ_summary, self.simple_summary, self.simple_bolted_summary, self.pz_results, self.scwb_results, self.beam_bracing_results, self.stair_package, self.bom_report, self.composite_floor_report, self.base_plate_summary, self.column_splice_summary]):
                return _err("ابتدا حداقل یک بخش طراحی یا کنترل را اجرا کنید.")
            fpath = self._save_file_dialog(f"{self.config.project_name}_FullReport.xlsx", ("Excel Workbook (*.xlsx)",))
            if not fpath:
                return _ok({"cancelled": True})
            out = export_full_excel_report(
                fpath,
                project_name=self.config.project_name,
                typ_summary=self.typ_summary,
                pz_results=self.pz_results or None,
                continuous_summary=self.continuous_summary,
                beam_bracing_results=self.beam_bracing_results or None,
                scwb_results=self.scwb_results or None,
                stiffener_results=self.stiffener_results or None,
                stair_package=self.stair_package,
                simple_summary=self.simple_summary,
                simple_bolted_summary=self.simple_bolted_summary,
                bom_report=self.bom_report,
                composite_floor_report=self.composite_floor_report,
                base_plate_summary=self.base_plate_summary,
                column_splice_summary=self.column_splice_summary,
                bracing_summary=self.bracing_summary,
            )
            return _ok({"path": str(out)})
        except Exception as exc:
            return _err(exc)

    def export_staircase_dxf_dialog(self) -> Dict[str, Any]:
        try:
            if self.stair_package is None:
                return _err("ابتدا در منوی ۹ دکمه «✔ تأیید ابعاد و اجرای طراحی کامل» را بزنید.")
            fpath = self._save_file_dialog(f"{self.config.project_name}_Staircase_S08.dxf", ("AutoCAD DXF (*.dxf)",))
            if not fpath:
                return _ok({"cancelled": True})
            if not str(fpath).lower().endswith(".dxf"):
                fpath = str(fpath) + ".dxf"
            out = export_staircase_dxf(
                self.stair_package,
                fpath,
                project_name=self.config.project_name,
                snap=self.snapshot,
            )
            out_p = Path(out).resolve()
            if not out_p.exists() or out_p.stat().st_size == 0:
                return _err(f"فایل DXF در مسیر {out_p} ساخته نشد.")
            return _ok({"path": str(out_p), "sheets": getattr(self.stair_package, "_last_dxf_sheets", 3)})
        except Exception as exc:
            self.log.error(f"خطا در تولید AutoCAD DXF راهپله: {exc}")
            return _err(exc)

    def export_staircase_word_dialog(self) -> Dict[str, Any]:
        try:
            if self.stair_package is None:
                return _err("ابتدا در منوی ۹ دکمه «✔ تأیید ابعاد و اجرای طراحی کامل» را بزنید.")
            fpath = self._save_file_dialog(f"{self.config.project_name}_Staircase_CalcBook.docx", ("Word Document (*.docx)",))
            if not fpath:
                return _ok({"cancelled": True})
            if not str(fpath).lower().endswith(".docx"):
                fpath = str(fpath) + ".docx"
            out = export_staircase_word_docx(
                self.stair_package,
                fpath,
                project_name=self.config.project_name,
            )
            out_p = Path(out).resolve()
            if not out_p.exists() or out_p.stat().st_size == 0:
                return _err(f"فایل Word راهپله در مسیر {out_p} ایجاد نشد!")
            return _ok({"path": str(out_p)})
        except Exception as exc:
            self.log.error(f"خطا در تولید Word راهپله: {exc}")
            return _err(exc)

    def export_simple_bolted_word_dialog(self, embed_schematics: bool = True) -> Dict[str, Any]:
        try:
            if self.simple_bolted_summary is None or not self.simple_bolted_summary.types:
                return _err("ابتدا در زیرتب اتصالات مفصلی پیچی دکمه «▶ اجرای طراحی و تیپ‌بندی مفصلی پیچی» را بزنید.")
            fpath = self._save_file_dialog(f"{self.config.project_name}_SimpleBolted_CalcBook.docx", ("Word Document (*.docx)",))
            if not fpath:
                return _ok({"cancelled": True})
            if not str(fpath).lower().endswith(".docx"):
                fpath = str(fpath) + ".docx"
            out = export_simple_bolted_word_docx(
                self.simple_bolted_summary,
                fpath,
                project_name=self.config.project_name,
                embed_schematics=bool(embed_schematics),
            )
            out_p = Path(out).resolve()
            if not out_p.exists() or out_p.stat().st_size == 0:
                return _err(f"فایل Word اتصالات مفصلی پیچی در مسیر {out_p} ایجاد نشد!")
            return _ok({"path": str(out_p)})
        except Exception as exc:
            self.log.error(f"خطا در تولید Word اتصالات مفصلی پیچی: {exc}")
            self.log.debug(traceback.format_exc())
            return _err(exc)

    def export_simple_bolted_excel_dialog(self) -> Dict[str, Any]:
        try:
            if self.simple_bolted_summary is None or not self.simple_bolted_summary.types:
                return _err("ابتدا در زیرتب اتصالات مفصلی پیچی دکمه «▶ اجرای طراحی و تیپ‌بندی مفصلی پیچی» را بزنید.")
            fpath = self._save_file_dialog(f"{self.config.project_name}_SimpleBolted_Report.xlsx", ("Excel Workbook (*.xlsx)",))
            if not fpath:
                return _ok({"cancelled": True})
            if not str(fpath).lower().endswith(".xlsx"):
                fpath = str(fpath) + ".xlsx"
            out = export_simple_bolted_excel(
                self.simple_bolted_summary,
                fpath,
                project_name=self.config.project_name,
            )
            return _ok({"path": str(Path(out).resolve())})
        except Exception as exc:
            self.log.error(f"خطا در تولید Excel اتصالات مفصلی پیچی: {exc}")
            self.log.debug(traceback.format_exc())
            return _err(exc)

    def export_simple_word_dialog(self, embed_schematics: bool = True) -> Dict[str, Any]:
        try:
            if self.simple_summary is None or not self.simple_summary.types:
                return _err("ابتدا در زیرتب اتصالات مفصلی منوی ۳ دکمه «▶ اجرای طراحی و تیپ‌بندی مفصلی» را بزنید.")
            fpath = self._save_file_dialog(f"{self.config.project_name}_SimpleConnections_CalcBook.docx", ("Word Document (*.docx)",))
            if not fpath:
                return _ok({"cancelled": True})
            if not str(fpath).lower().endswith(".docx"):
                fpath = str(fpath) + ".docx"
            out = export_simple_word_docx(
                self.simple_summary,
                fpath,
                project_name=self.config.project_name,
                embed_schematics=bool(embed_schematics),
            )
            out_p = Path(out).resolve()
            if not out_p.exists() or out_p.stat().st_size == 0:
                return _err(f"فایل Word اتصالات مفصلی در مسیر {out_p} ایجاد نشد!")
            return _ok({"path": str(out_p)})
        except Exception as exc:
            self.log.error(f"خطا در تولید Word اتصالات مفصلی: {exc}")
            self.log.debug(traceback.format_exc())
            return _err(exc)

    def export_composite_word_dialog(self, embed_schematics: bool = True) -> Dict[str, Any]:
        try:
            if self.composite_floor_report is None:
                return _err("ابتدا در صفحه اعضای مختلط دکمه «▶ اجرای تحلیل و طراحی مختلط» را بزنید.")
            fpath = self._save_file_dialog(f"{self.config.project_name}_CompositeFloor_CalcBook.docx", ("Word Document (*.docx)",))
            if not fpath:
                return _ok({"cancelled": True})
            if not str(fpath).lower().endswith(".docx"):
                fpath = str(fpath) + ".docx"
            from reports.composite_word import export_composite_floor_word
            out = export_composite_floor_word(
                self.composite_floor_report, fpath,
                project_name=self.config.project_name,
                embed_schematics=bool(embed_schematics),
            )
            return _ok({"path": str(Path(out).resolve())})
        except Exception as exc:
            self.log.error(f"خطا در تولید Word اعضای مختلط: {exc}")
            return _err(exc)

    def export_composite_excel_dialog(self) -> Dict[str, Any]:
        try:
            if self.composite_floor_report is None:
                return _err("ابتدا در صفحه اعضای مختلط دکمه «▶ اجرای تحلیل و طراحی مختلط» را بزنید.")
            fpath = self._save_file_dialog(f"{self.config.project_name}_CompositeFloor.xlsx", ("Excel Workbook (*.xlsx)",))
            if not fpath:
                return _ok({"cancelled": True})
            if not str(fpath).lower().endswith(".xlsx"):
                fpath = str(fpath) + ".xlsx"
            from reports.excel_exporter import export_composite_floor_excel
            out = export_composite_floor_excel(self.composite_floor_report, fpath, project_name=self.config.project_name)
            return _ok({"path": str(Path(out).resolve())})
        except Exception as exc:
            self.log.error(f"خطا در تولید Excel اعضای مختلط: {exc}")
            return _err(exc)

    def export_composite_dxf_dialog(self) -> Dict[str, Any]:
        try:
            if self.composite_floor_report is None:
                return _err("ابتدا در صفحه اعضای مختلط دکمه «▶ اجرای تحلیل و طراحی مختلط» را بزنید.")
            fpath = self._save_file_dialog(f"{self.config.project_name}_CompositeFloor_S09.dxf", ("AutoCAD DXF (*.dxf)",))
            if not fpath:
                return _ok({"cancelled": True})
            if not str(fpath).lower().endswith(".dxf"):
                fpath = str(fpath) + ".dxf"
            from reports.dxf.sheet_composite_floor import export_composite_floor_dxf
            out = export_composite_floor_dxf(self.composite_floor_report, fpath, project_name=self.config.project_name)
            return _ok({"path": str(Path(out).resolve())})
        except Exception as exc:
            self.log.error(f"خطا در تولید DXF اعضای مختلط: {exc}")
            return _err(exc)

    def export_word_dialog(self, embed_schematics: bool = True) -> Dict[str, Any]:
        try:
            if not any([self.typ_summary, self.simple_summary, self.simple_bolted_summary, self.pz_results, self.scwb_results, self.beam_bracing_results, self.stair_package, self.composite_floor_report, self.base_plate_summary]):
                return _err("ابتدا حداقل یکی از بخش‌های اتصالات، SCWB یا چشمه اتصال را اجرا کنید.")
            fpath = self._save_file_dialog(f"{self.config.project_name}_CalcBook.docx", ("Word Document (*.docx)",))
            if not fpath:
                return _ok({"cancelled": True})
            if not str(fpath).lower().endswith(".docx"):
                fpath = str(fpath) + ".docx"
            out = export_calculation_book_docx(
                fpath,
                project_name=self.config.project_name,
                typ_summary=self.typ_summary,
                snap=self.snapshot,
                pz_results=self.pz_results or None,
                scwb_results=self.scwb_results or None,
                bom_report=self.bom_report,
                beam_bracing_results=self.beam_bracing_results or None,
                embed_schematics=bool(embed_schematics),
                params=self.config.design,
                stair_package=self.stair_package,
                simple_summary=self.simple_summary,
                simple_bolted_summary=self.simple_bolted_summary,
                continuous_summary=self.continuous_summary,
                composite_floor_report=self.composite_floor_report,
                base_plate_summary=self.base_plate_summary,
                column_splice_summary=self.column_splice_summary,
                bracing_summary=self.bracing_summary,
            )
            out_p = Path(out).resolve()
            if not out_p.exists() or out_p.stat().st_size == 0:
                return _err(f"فایل Word در مسیر {out_p} ایجاد نشد!")
            return _ok({"path": str(out_p)})
        except Exception as exc:
            self.log.error(f"خطا در تولید Word جامع: {exc}")
            self.log.debug(traceback.format_exc())
            return _err(exc)

    def export_simple_bolted_dxf_dialog(self) -> Dict[str, Any]:
        try:
            if self.simple_bolted_summary is None or not self.simple_bolted_summary.types:
                return _err("ابتدا در زیرتب اتصالات مفصلی پیچی دکمه «▶ اجرای طراحی و تیپ‌بندی مفصلی پیچی» را بزنید.")
            fpath = self._save_file_dialog(f"{self.config.project_name}_SimpleBolted_S05B.dxf", ("AutoCAD DXF (*.dxf)",))
            if not fpath:
                return _ok({"cancelled": True})
            if not str(fpath).lower().endswith(".dxf"):
                fpath = str(fpath) + ".dxf"
            out_p, n_sh = export_simple_bolted_dxf(
                self.simple_bolted_summary,
                fpath,
                project_name=self.config.project_name,
            )
            out_res = Path(out_p).resolve()
            if not out_res.exists() or out_res.stat().st_size == 0:
                return _err(f"فایل DXF اتصالات مفصلی پیچی در مسیر {out_res} ایجاد نشد!")
            return _ok({"path": str(out_res), "sheets": n_sh})
        except Exception as exc:
            self.log.error(f"خطا در تولید DXF اتصالات مفصلی پیچی: {exc}")
            self.log.debug(traceback.format_exc())
            return _err(exc)

    def export_simple_dxf_dialog(self) -> Dict[str, Any]:
        try:
            if self.simple_summary is None or not self.simple_summary.types:
                return _err("ابتدا در زیرتب اتصالات مفصلی منوی ۳ دکمه «▶ اجرای طراحی و تیپ‌بندی مفصلی» را بزنید.")
            fpath = self._save_file_dialog(f"{self.config.project_name}_SimpleConnections_S05S.dxf", ("AutoCAD DXF (*.dxf)",))
            if not fpath:
                return _ok({"cancelled": True})
            if not str(fpath).lower().endswith(".dxf"):
                fpath = str(fpath) + ".dxf"
            out_p, n_sh = export_simple_connections_dxf(
                self.simple_summary,
                fpath,
                project_name=self.config.project_name,
            )
            out_res = Path(out_p).resolve()
            if not out_res.exists() or out_res.stat().st_size == 0:
                return _err(f"فایل DXF اتصالات مفصلی در مسیر {out_res} ایجاد نشد!")
            return _ok({"path": str(out_res), "sheets": n_sh})
        except Exception as exc:
            self.log.error(f"خطا در تولید DXF اتصالات مفصلی: {exc}")
            self.log.debug(traceback.format_exc())
            return _err(exc)

    def _build_ifc4_options(self, od: Dict[str, Any]) -> IFC4ExportOptions:
        return IFC4ExportOptions(
            include_frame=bool(od.get("include_frame", True)),
            include_grid=bool(od.get("include_grid", True)),
            include_cope_rbs_cuts=bool(od.get("include_cope_rbs_cuts", True)),
            include_web_stiffeners=bool(od.get("include_web_stiffeners", True)),
            include_rigid_connections=bool(od.get("include_rigid_connections", True)),
            include_simple_connections=bool(od.get("include_simple_connections", True)),
            include_panel_zone=bool(od.get("include_panel_zone", True)),
            include_gussets=bool(od.get("include_gussets", True)),
            include_fly_brace=bool(od.get("include_fly_brace", True)),
            include_bolts=bool(od.get("include_bolts", True)),
            include_welds=bool(od.get("include_welds", True)),
            include_staircase=bool(od.get("include_staircase", True)),
            include_clash_markers=bool(od.get("include_clash_markers", False)),
            align_tos=True,
            story_filter=str(od.get("story_filter", "ALL") or "ALL").strip(),
        )

    def start_ifc4_export_dialog(self, opts_dict: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """شروع غیرمسدودکننده (پس‌زمینه) خروجی BIM حرفه‌ای IFC4 v2.1 بدون هنگ + درصد پیشرفت زنده."""
        try:
            if self.snapshot is None:
                return _err("ابتدا در منوی ۱ مدل را استخراج یا Snapshot آفلاین بارگذاری کنید.")
            cur_job = getattr(self, "_ifc4_job", None)
            if cur_job and cur_job.get("running"):
                return _err("یک عملیات خروجی BIM (IFC4) هم‌اکنون در حال اجرا است. لطفاً تا پایان صبر کنید.")

            od = opts_dict or {}
            opts = self._build_ifc4_options(od)
            suf = "" if opts.story_filter.upper() == "ALL" else f"_{opts.story_filter}"
            fpath = self._save_file_dialog(
                f"{self.config.project_name}{suf}_BIM_IFC4.ifc",
                ("IFC4 BIM Model (*.ifc)",),
            )
            if not fpath:
                return _ok({"cancelled": True})
            if not str(fpath).lower().endswith(".ifc"):
                fpath = str(fpath) + ".ifc"

            import threading
            job_state: Dict[str, Any] = {
                "running": True,
                "done": False,
                "pct": 1,
                "msg": "شروع تولید فایل سه‌بعدی IFC4...",
                "path": str(fpath),
                "error": None,
                "stats": None,
            }
            self._ifc4_job = job_state

            def _on_prog(pct: int, msg: str) -> None:
                job_state["pct"] = int(pct)
                job_state["msg"] = str(msg)

            def _worker() -> None:
                try:
                    st = export_model_to_ifc4(
                        output_path=fpath,
                        project_name=self.config.project_name,
                        snap=self.snapshot,
                        typ_summary=self.typ_summary,
                        simple_summary=self.simple_summary,
                        simple_bolted_summary=self.simple_bolted_summary,
                        pz_results=self.pz_results or None,
                        stiffener_results=self.stiffener_results or None,
                        gusset_results=self.gusset_results or None,
                        bracing_summary=self.bracing_summary,
                        beam_bracing_results=self.beam_bracing_results or None,
                        stair_package=self.stair_package,
                        stair_packages=self._collect_all_ready_staircases(),
                        options=opts,
                        progress_cb=_on_prog,
                    )
                    job_state["stats"] = st.to_dict()
                    job_state["pct"] = 100
                    job_state["msg"] = f"مدل IFC4 آماده شد ({st.file_size_kb:.1f} KB)"
                except Exception as exc:
                    self.log.error(f"خطا در تولید مدل IFC4: {exc}")
                    self.log.debug(traceback.format_exc())
                    job_state["error"] = str(exc)
                finally:
                    job_state["running"] = False
                    job_state["done"] = True

            th = threading.Thread(target=_worker, name="IFC4ExporterWorker", daemon=True)
            th.start()
            return _ok({"started": True, "path": str(fpath)})
        except Exception as exc:
            self.log.error(f"خطا در شروع خروجی IFC4: {exc}")
            self.log.debug(traceback.format_exc())
            return _err(exc)

    def poll_ifc4_export(self) -> Dict[str, Any]:
        """گزارش درصد پیشرفت لحظه‌ای خروجی BIM (IFC4) در حال اجرا."""
        j = getattr(self, "_ifc4_job", None)
        if not j:
            return _ok({"running": False, "done": False, "pct": 0, "msg": "", "error": None, "stats": None})
        return _ok({
            "running": bool(j.get("running", False)),
            "done": bool(j.get("done", False)),
            "pct": int(j.get("pct", 0)),
            "msg": str(j.get("msg", "")),
            "error": j.get("error"),
            "stats": j.get("stats"),
        })

    def export_ifc4_dialog(self, opts_dict: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """خروجی مستقیم همگام BIM استاندارد IFC4 (سازگار با Tekla Structures و Autodesk Revit)."""
        try:
            if self.snapshot is None:
                return _err("ابتدا در منوی ۱ مدل را استخراج یا Snapshot آفلاین بارگذاری کنید.")
            od = opts_dict or {}
            opts = self._build_ifc4_options(od)
            suf = "" if opts.story_filter.upper() == "ALL" else f"_{opts.story_filter}"
            fpath = self._save_file_dialog(
                f"{self.config.project_name}{suf}_BIM_IFC4.ifc",
                ("IFC4 BIM Model (*.ifc)",),
            )
            if not fpath:
                return _ok({"cancelled": True})
            if not str(fpath).lower().endswith(".ifc"):
                fpath = str(fpath) + ".ifc"
            st = export_model_to_ifc4(
                output_path=fpath,
                project_name=self.config.project_name,
                snap=self.snapshot,
                typ_summary=self.typ_summary,
                simple_summary=self.simple_summary,
                simple_bolted_summary=self.simple_bolted_summary,
                pz_results=self.pz_results or None,
                stiffener_results=self.stiffener_results or None,
                gusset_results=self.gusset_results or None,
                bracing_summary=self.bracing_summary,
                beam_bracing_results=self.beam_bracing_results or None,
                stair_package=self.stair_package,
                stair_packages=self._collect_all_ready_staircases(),
                options=opts,
            )
            return _ok(st.to_dict())
        except Exception as exc:
            self.log.error(f"خطا در تولید مدل IFC4: {exc}")
            self.log.debug(traceback.format_exc())
            return _err(exc)
    
    
    def ping_tekla_live_api(self, custom_bin_dir: str = "") -> Dict[str, Any]:
        """بررسی وضعیت اتصال زنده به پنجره باز Tekla Structures (مستقل از نسخه)."""
        try:
            from tekla_link import ping_tekla_live
            res = ping_tekla_live(custom_bin_dir or "")
            if res.get("ok"):
                self.log.info(f"✔ متصل به Tekla {res.get('tekla_version')} — مدل: {res.get('model_name')}")
                return _ok(res)
            return _err(res.get("error") or "اتصال به Tekla برقرار نشد.")
        except Exception as exc:
            return _err(exc)

    def scan_or_lock_tekla_edits(
        self,
        action: str = "SCAN",
        selected_stories: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """فاز ۶-۲: اسکن اصلاحات دستی مهندس در پنجره باز Tekla و قفل/بازکردن قفل قطعات (SCP_LOCKED=1)."""
        try:
            if self.snapshot is None:
                return _err("ابتدا در منوی ۱ مدل ETABS را استخراج یا Snapshot آفلاین بارگذاری کنید.")
            from tekla_link import scan_tekla_manual_edits
            act_u = str(action or "SCAN").strip().upper()
            res = scan_tekla_manual_edits(
                snap=self.snapshot,
                project_name=self.config.project_name,
                action=act_u,
                selected_stories=list(selected_stories or []),
                column_splice_summary=self.column_splice_summary,
            )
            if not res.get("ok"):
                return _err(res.get("error") or "خطا در اسکن مدل باز Tekla.")
            self.log.info(
                f"✔ ممیزی Tekla ({act_u}) در {res.get('elapsed_sec', 0)}s | "
                f"اعضا:{res.get('total_members_in_tekla', 0)}، جزئیات:{res.get('total_details_in_tekla', 0)}، "
                f"ویرایش دستی:{res.get('modified_count', 0)}، قفل کل:{res.get('total_locked', 0)} "
                f"(+{res.get('newly_locked', 0)} قفل / -{res.get('newly_unlocked', 0)} باز)"
            )
            return _ok(res)
        except Exception as exc:
            return _err(exc)

    def run_composite_floor_design(self, params_dict: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """اجرای تحلیل و طراحی تیرهای مختلط سقف (گل‌میخ/ناودانی) و کنترل ستون‌های CFT (بخش ۱۰-۲-۸-۱۰ مبحث دهم ۱۴۰۱)."""
        try:
            if self.snapshot is None:
                return _err("ابتدا در منوی ۱ مدل را استخراج یا Snapshot آفلاین بارگذاری کنید.")
            import time as _t
            from design.composite_floor import CompositeFloorParams, analyze_composite_floor_project
            cp = CompositeFloorParams.from_dict(params_dict)
            t0 = _t.perf_counter()
            self.log.info(
                f"▶ شروع تحلیل و طراحی اعضای مختلط سقف و CFT (طبقه: {cp.story_filter} | "
                f"سیستم: {cp.slab_system} | برشگیر: {cp.connector_type} | f'c={cp.fc_mpa:.0f}MPa)..."
            )
            rep = analyze_composite_floor_project(self.snapshot, self.config.design, cp, typ_summary=self.typ_summary)
            self.composite_floor_report = rep
            s = rep.ui_summary_dict(max_beams=500)
            dt = _t.perf_counter() - t0
            self.log.info(
                f"✔ طراحی اعضای مختلط (۱۰-۲-۸-۱۰) در {dt:.2f} ثانیه تکمیل شد: "
                f"{s['beams_ok']}/{s['beams_total']} تیر قبول ({s['beams_ng']} رد) | "
                f"برشگیر کل: {s['total_shear_connectors']:,} | ستون CFT: {s['cft_ok']}/{s['cft_total']} قبول"
            )
            return _ok(s)
        except Exception as exc:
            self.log.error(f"✖ خطا در طراحی اعضای مختلط: {exc}")
            self.log.debug(traceback.format_exc())
            return _err(exc)

    def get_composite_floor_report(self) -> Dict[str, Any]:
        if self.composite_floor_report is None:
            return _ok({"has_report": False})
        d = self.composite_floor_report.ui_summary_dict(max_beams=500)
        d["has_report"] = True
        return _ok(d)

    def get_composite_beam_detail(self, beam_name: str) -> Dict[str, Any]:
        """واکشی آنی کنترل‌های آیین‌نامه‌ای و هشدارهای یک تیر مختلط انتخاب‌شده."""
        if self.composite_floor_report is None:
            return _err("گزارش اعضای مختلط هنوز اجرا نشده است.")
        for b in self.composite_floor_report.beams:
            if b.beam_name == beam_name:
                return _ok(b.to_dict())
        return _err(f"تیر '{beam_name}' یافت نشد.")

    def search_composite_beams(self, query: str = "", status: str = "ALL", limit: int = 300) -> Dict[str, Any]:
        """جستجو و فیلتر سریع روی تمام تیرهای مختلط پروژه (حتی ۱۰,۰۰۰+ تیر) بدون کندی UI."""
        if self.composite_floor_report is None:
            return _ok({"beams": [], "total_matched": 0})
        q = str(query or "").strip().lower()
        flt = str(status or "ALL").upper()
        matched = []
        for b in self.composite_floor_report.beams:
            if flt == "NG" and b.is_ok:
                continue
            if flt == "OK" and not b.is_ok:
                continue
            if q and not (q in b.beam_label.lower() or q in b.beam_section.lower() or q in b.story.lower()):
                continue
            matched.append(b)
        rows = [
            {
                "beam_name": b.beam_name, "beam_label": b.beam_label, "story": b.story,
                "beam_section": b.beam_section, "pin_status": b.pin_status, "length_m": b.length_m,
                "s_left_m": b.s_left_m, "s_right_m": b.s_right_m, "b_eff_mm": b.b_eff_mm,
                "deck_orientation": b.deck_orientation, "composite_action": b.composite_action,
                "composite_ratio": b.composite_ratio, "pna_location": b.pna_location,
                "mu_pos_kNm": b.mu_pos_kNm, "phi_mn_pos_kNm": b.phi_mn_pos_kNm,
                "connector_type": b.connector_type, "connector_label": b.connector_label,
                "qn_single_kN": b.qn_single_kN, "rg": b.rg, "rp": b.rp,
                "n_total_beam": b.n_total_beam, "spacing_mm": b.spacing_mm,
                "studs_per_rib": b.studs_per_rib, "protected_zone_end_mm": b.protected_zone_end_mm,
                "i_eq_cm4": b.i_eq_cm4, "a_conc_block_mm": b.a_conc_block_mm,
                "governing_check": b.governing_check, "d_mm": b.d_mm, "bf_mm": b.bf_mm,
                "tf_mm": b.tf_mm, "tw_mm": b.tw_mm, "max_dcr": b.max_dcr, "is_ok": b.is_ok,
            }
            for b in matched[:max(50, int(limit))]
        ]
        return _ok({"beams": rows, "total_matched": len(matched)})


    def run_base_plate_design(self, params_dict: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """تحلیل، کنترل لرزه‌ای بند ۱۰-۳-۲-۱۴ و تیپ‌بندی خودکار کف‌ستون‌های کل پروژه."""
        try:
            if self.snapshot is None:
                return _err("ابتدا در منوی ۱ مدل را استخراج یا Snapshot آفلاین بارگذاری کنید.")
            import time as _t
            from design.base_plate import BasePlateParams
            from grouping.base_plate_typifier import run_base_plate_typification
            pd = dict(params_dict or {})
            st_flt = str(pd.pop("story_filter", "ALL") or "ALL").strip()
            bpp = BasePlateParams.from_dict(pd)
            t0 = _t.perf_counter()
            self.log.info(f"▶ شروع طراحی کف‌ستون‌ها ({bpp.fixity_mode} / {bpp.bearing_method} | طبقه: {st_flt} | f'c={bpp.fc_mpa:.0f}MPa)...")
            summ = run_base_plate_typification(self.snapshot, self.config.design, bpp, story_filter=st_flt)
            self.base_plate_summary = summ
            d = summ.to_dict()
            dt = _t.perf_counter() - t0
            self.log.info(
                f"✔ طراحی کف‌ستون‌ها در {dt:.2f} ثانیه تکمیل شد: {d['total_base_columns']} ستون پایه در {d['total_types']} تیپ "
                f"({d['total_ok']} قبول، {d['total_ng']} رد | کل میل‌مهار: {d['total_anchors']:,} | فولاد: {d['total_steel_weight_kg']:,.0f} kg)"
            )
            return _ok(d)
        except Exception as exc:
            self.log.error(f"✖ خطا در طراحی کف‌ستون‌ها: {exc}")
            self.log.debug(traceback.format_exc())
            return _err(exc)

    def run_manual_base_plate_calc(self, payload: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """ماشین‌حساب دستی تحلیل و طراحی تک‌کف‌ستون (آزمون مثال‌های فصل ۱۷ کتاب دکتر اصغری)."""
        try:
            from design.base_plate import BasePlateParams, design_single_base_plate
            d = dict(payload or {})
            bpp = BasePlateParams.from_dict(d)
            res = design_single_base_plate(
                col_name="MANUAL", col_label="C-MAN", story="BASE",
                section_name=str(d.get("section_name", "IPB300")),
                shape_family=str(d.get("shape_family", "I")),
                col_d_mm=float(d.get("col_d_mm", 300.0)),
                col_bf_mm=float(d.get("col_bf_mm", 300.0)),
                col_tf_mm=float(d.get("col_tf_mm", 19.0)),
                col_tw_mm=float(d.get("col_tw_mm", 11.0)),
                Pu_kN=float(d.get("Pu_kN", 2100.0)),
                Mux_kNm=float(d.get("Mux_kNm", 672.0)),
                Muy_kNm=float(d.get("Muy_kNm", 0.0)),
                Vx_kN=float(d.get("Vx_kN", 345.0)),
                Vy_kN=float(d.get("Vy_kN", 0.0)),
                bp_params=bpp,
                gov_combo="Manual Input", demand_source="Manual Calculator",
            )
            self.log.info(f"✔ محاسبه دستی کف‌ستون {res.section_name}: PL {res.B_mm:.0f}×{res.D_mm:.0f}×{res.tp_mm:.0f} | {res.n_anchors_total}Ø{res.anchor_diam_draw_mm:.0f} | Max D/C={res.max_dcr:.2f}")
            return _ok(res.to_dict())
        except Exception as exc:
            self.log.error(f"✖ خطا در محاسبه دستی کف‌ستون: {exc}")
            return _err(exc)


    def override_base_plate_type(
        self, type_id: str, overrides: Optional[Dict[str, Any]] = None, reset_to_auto: bool = False
    ) -> Dict[str, Any]:
        """ویرایش و بازکنترل تکی یک تیپ کف‌ستون (BP-i) با متغیرهای دلخواه مهندس."""
        try:
            if self.base_plate_summary is None:
                return _err("ابتدا طراحی کف‌ستون‌ها را اجرا کنید.")
            from grouping.base_plate_typifier import override_base_plate_type as _ov_bp
            grp = _ov_bp(self.base_plate_summary, type_id, overrides=overrides, reset_to_auto=bool(reset_to_auto))
            r = grp.design_result
            self.log.info(f"✔ بازکنترل تکی تیپ {type_id}: PL {r.B_mm:.0f}×{r.D_mm:.0f}×{r.tp_mm:.0f} | {r.n_anchors_total}Ø{r.anchor_diam_draw_mm:.0f} | Max D/C={r.max_dcr:.2f} | {'OK' if r.is_ok else 'NG'}")
            return _ok({"updated_type": grp.to_dict(), "summary": self.base_plate_summary.to_dict()})
        except Exception as exc:
            self.log.error(f"✖ خطا در بازکنترل تکی کف‌ستون {type_id}: {exc}")
            return _err(exc)

    def export_base_plate_word_dialog(self, embed_schematics: bool = True) -> Dict[str, Any]:
        try:
            if self.base_plate_summary is None:
                return _err("ابتدا در منوی کف‌ستون دکمه «▶ اجرای طراحی و تیپ‌بندی کف‌ستون‌ها» را بزنید.")
            fpath = self._save_file_dialog(f"{self.config.project_name}_BasePlates_CalcBook.docx", ("Word Document (*.docx)",))
            if not fpath:
                return _ok({"cancelled": True})
            if not str(fpath).lower().endswith(".docx"):
                fpath = str(fpath) + ".docx"
            from reports.base_plate_word import export_base_plate_word_docx
            out = export_base_plate_word_docx(self.base_plate_summary, fpath, project_name=self.config.project_name, embed_schematics=bool(embed_schematics))
            return _ok({"path": str(Path(out).resolve())})
        except Exception as exc:
            return _err(exc)

    def export_base_plate_excel_dialog(self) -> Dict[str, Any]:
        try:
            if self.base_plate_summary is None:
                return _err("ابتدا در منوی کف‌ستون طراحی را اجرا کنید.")
            fpath = self._save_file_dialog(f"{self.config.project_name}_BasePlates.xlsx", ("Excel Workbook (*.xlsx)",))
            if not fpath:
                return _ok({"cancelled": True})
            if not str(fpath).lower().endswith(".xlsx"):
                fpath = str(fpath) + ".xlsx"
            from reports.excel_exporter import export_base_plate_excel
            out = export_base_plate_excel(self.base_plate_summary, fpath, project_name=self.config.project_name)
            return _ok({"path": str(Path(out).resolve())})
        except Exception as exc:
            return _err(exc)

    def export_base_plate_dxf_dialog(self) -> Dict[str, Any]:
        try:
            if self.base_plate_summary is None:
                return _err("ابتدا در منوی کف‌ستون طراحی را اجرا کنید.")
            fpath = self._save_file_dialog(f"{self.config.project_name}_BasePlates_S10.dxf", ("AutoCAD DXF (*.dxf)",))
            if not fpath:
                return _ok({"cancelled": True})
            if not str(fpath).lower().endswith(".dxf"):
                fpath = str(fpath) + ".dxf"
            from reports.dxf.sheet_base_plates import export_base_plates_dxf
            out = export_base_plates_dxf(self.base_plate_summary, fpath, project_name=self.config.project_name, snap=self.snapshot)
            return _ok({"path": str(Path(out).resolve())})
        except Exception as exc:
            return _err(exc)

    def start_send_to_tekla_live(self, opts_dict: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """ارسال بومی و غیرمسدودکننده اسکلت و اتصالات مفصلی مستقیم به پنجره باز Tekla Structures."""
        try:
            if self.snapshot is None:
                return _err("ابتدا در منوی ۱ مدل را استخراج یا Snapshot آفلاین بارگذاری کنید.")
            from tekla_link import TeklaTransferOptions
            od = opts_dict or {}
            slabs_only = bool(od.get("slabs_only", False))
            _sel_stories = [str(s).strip() for s in (od.get("selected_stories") or []) if str(s).strip()]
            _sync_mode = str(od.get("sync_mode", "UPDATE_UNLOCKED") or "UPDATE_UNLOCKED").strip().upper()
            _respect_locks = bool(od.get("respect_manual_locks", True))
            opts = TeklaTransferOptions(
                story_filter=str(od.get("story_filter", "ALL") or "ALL").strip(),
                selected_stories=_sel_stories,
                sync_mode=_sync_mode,
                respect_manual_locks=_respect_locks,
                include_grid=False if slabs_only else bool(od.get("include_grid", True)),
                include_columns=False if slabs_only else bool(od.get("include_columns", True)),
                include_beams=False if slabs_only else bool(od.get("include_beams", True)),
                include_braces=False if slabs_only else bool(od.get("include_braces", True)),
                include_roof_caps=False if slabs_only else bool(od.get("include_columns", True)),
                include_simple_connections=False if slabs_only else bool(od.get("include_simple_connections", True)),
                include_rigid_connections=False if slabs_only else bool(od.get("include_rigid_connections", True)),
                include_panel_zones=False if slabs_only else bool(od.get("include_panel_zones", True)),
                include_continuous_connections=False if slabs_only else bool(od.get("include_continuous_connections", True)),
                include_gussets=False if slabs_only else bool(od.get("include_gussets", True)),
                include_fly_braces=False if slabs_only else bool(od.get("include_fly_braces", True)),
                include_web_stiffeners=False if slabs_only else bool(od.get("include_web_stiffeners", True)),
                include_staircase=False if slabs_only else bool(od.get("include_staircase", True)),
                include_base_plates=False if slabs_only else bool(od.get("include_base_plates", True)),
                include_column_splices=False if slabs_only else bool(od.get("include_column_splices", True)),
                include_slabs=True if slabs_only else bool(od.get("include_slabs", False)),
                slab_system=str(od.get("slab_system", "COMPOSITE_DECK") or "COMPOSITE_DECK"),
                slab_thickness_mm=float(od.get("slab_thickness_mm", 0.0) or 0.0),
                slab_params=dict(od.get("slab_params") or {}),
                align_tos=True,
            )
            # اجرای خودکار چشمه اتصال (منوی ۶) در صورت روشن بودن تیک چشمه اتصال و خالی بودن pz_results
            if opts.include_panel_zones and not self.pz_results:
                try:
                    conn_map_pz = {}
                    if self.typ_summary:
                        tmap_pz = {g.type_id: g.design_result for g in self.typ_summary.types}
                        for bnm_p, tid_p in self.typ_summary.beam_to_type_id.items():
                            if tid_p in tmap_pz:
                                conn_map_pz[bnm_p] = tmap_pz[tid_p]
                    self.pz_results = design_panel_zone_all_joints(self.snapshot, self.config.design, conn_map_pz)
                    self.log.info(f"محاسبه خودکار چشمه اتصال پیش از ارسال به Tekla: {len(self.pz_results)} گره")
                except Exception as _pz_exc:
                    self.log.warning(f"خطا در محاسبه خودکار چشمه اتصال: {_pz_exc}")
            # محاسبه خودکار اتصالات پیوسته تیر در صورت اجرا نشدن قبلی
            if opts.include_continuous_connections and self.continuous_summary is None:
                try:
                    from grouping.continuous_typifier import ContinuousBeamTypifier
                    if not getattr(self.snapshot, 'beam_crossings', None):
                        self.snapshot.detect_beam_crossings()
                    self.continuous_summary = ContinuousBeamTypifier().run(self.snapshot)
                except Exception as _cc_exc:
                    self.log.warning(f'خطا در محاسبه خودکار اتصالات پیوسته: {_cc_exc}')
            # محاسبه خودکار مهار جانبی تیرها (منوی ۸) و سخت‌کننده جان (منوی ۷) در صورت خالی بودن پیش از ارسال به Tekla
            if opts.include_fly_braces and not self.beam_bracing_results:
                try:
                    from design.beam_bracing import design_beam_bracing_all
                    self.beam_bracing_results = design_beam_bracing_all(self.snapshot, self.config.design)
                except Exception as _fb_exc:
                    self.log.warning(f'خطا در محاسبه خودکار Fly-Brace: {_fb_exc}')
            if opts.include_web_stiffeners and not self.stiffener_results and self.typ_summary:
                try:
                    from design.beam_stiffeners import analyze_beam_stiffeners_all
                    _tm_ws = {g.type_id: g.design_result for g in self.typ_summary.types}
                    _cm_ws = {b: _tm_ws[t] for b, t in self.typ_summary.beam_to_type_id.items() if t in _tm_ws}
                    self.stiffener_results = analyze_beam_stiffeners_all(self.snapshot, self.config.design, _cm_ws)
                except Exception as _ws_exc:
                    self.log.warning(f'خطا در محاسبه خودکار سخت‌کننده جان تیر: {_ws_exc}')
            if opts.include_base_plates and self.base_plate_summary is None:
                try:
                    from grouping.base_plate_typifier import run_base_plate_typification
                    self.base_plate_summary = run_base_plate_typification(self.snapshot, self.config.design)
                except Exception as _bp_exc:
                    self.log.warning(f'خطا در محاسبه خودکار کف‌ستون‌ها: {_bp_exc}')
            if opts.include_column_splices and self.column_splice_summary is None:
                try:
                    from grouping.column_splice_typifier import run_column_splice_typification
                    self.column_splice_summary = run_column_splice_typification(self.snapshot, self.config.design)
                except Exception as _cs_exc:
                    self.log.warning(f'خطا در محاسبه خودکار وصله ستون‌ها: {_cs_exc}')
            _st_lbl = (", ".join(_sel_stories) if _sel_stories else opts.story_filter)
            self.log.info(
                f"▶ همگام‌سازی مرحله‌ای Tekla | حالت: {_sync_mode} | محافظت قفل دستی: {'روشن' if _respect_locks else 'خاموش'} | طبقات: {_st_lbl}"
            )
            res = self._tekla_bridge.start_send_frame(
                snap=self.snapshot,
                project_name=self.config.project_name,
                typ_summary=self.typ_summary,
                simple_summary=self.simple_summary,
                simple_bolted_summary=self.simple_bolted_summary,
                stiffener_results=self.stiffener_results or None,
                pz_results=self.pz_results or None,
                continuous_summary=self.continuous_summary,
                gusset_results=self.gusset_results or None,
                beam_bracing_results=self.beam_bracing_results or None,
                stair_package=self.stair_package,
                stair_packages=self._collect_all_ready_staircases(),
                composite_beam_layouts=(self.composite_floor_report.beam_connector_layouts if (self.composite_floor_report is not None and bool(od.get("use_composite_menu_layouts", True))) else None),
                base_plate_summary=self.base_plate_summary,
                column_splice_summary=self.column_splice_summary,
                bracing_summary=self.bracing_summary,
                options=opts,
                preferred_simple_mode=getattr(self, "_active_simple_mode", "AUTO"),
            )
            return _ok(res) if res.get("ok") else _err(res.get("error") or "خطا در شروع ارسال به Tekla")
        except Exception as exc:
            return _err(exc)

    def start_apply_tekla_simple_only(self, opts_dict: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """اعمال مستقیم کامپوننت‌های بومی اتصالات مفصلی (#141/#146/#144/#72) روی اسکلت موجود در پنجره باز Tekla."""
        try:
            if self.snapshot is None:
                return _err("ابتدا در منوی ۱ مدل را استخراج یا Snapshot بارگذاری کنید.")
            if self.simple_summary is None and self.simple_bolted_summary is None:
                return _err("ابتدا در منوی ۳ اتصالات مفصلی (جوشی یا پیچی) را طراحی کنید.")
            from tekla_link import TeklaTransferOptions
            od = opts_dict or {}
            opts = TeklaTransferOptions(
                story_filter=str(od.get("story_filter", "ALL") or "ALL").strip(),
                include_grid=False,
                include_columns=False,
                include_beams=False,
                include_braces=False,
                include_roof_caps=False,
                include_simple_connections=True,
                align_tos=True,
            )
            res = self._tekla_bridge.start_send_frame(
                snap=self.snapshot,
                project_name=self.config.project_name,
                typ_summary=self.typ_summary,
                simple_summary=self.simple_summary,
                simple_bolted_summary=self.simple_bolted_summary,
                stiffener_results=self.stiffener_results or None,
                options=opts,
                worker_cmd="apply_simple",
            )
            return _ok(res) if res.get("ok") else _err(res.get("error") or "خطا در شروع اعمال اتصالات مفصلی")
        except Exception as exc:
            return _err(exc)
    def poll_tekla_live_job(self) -> Dict[str, Any]:
        """گزارش درصد پیشرفت زنده ارسال مدل به Tekla Structures."""
        return _ok(self._tekla_bridge.poll())
    
    
    
    def run_bim_clash_check(self, story_filter: str = "ALL") -> Dict[str, Any]:
        """بررسی سریع و مستقیم تداخل‌های سه‌بعدی و ناحیه حفاظت‌شده (مبحث ۱۰ بند ۱۰-۳-۲-۱۱) پیش از خروجی BIM."""
        try:
            if self.snapshot is None:
                return _err("ابتدا در منوی ۱ مدل را استخراج یا Snapshot بارگذاری کنید.")
            from bim.ifc4_exporter import _build_lookup_maps
            from bim.geometry_engine import StructuralGeometryResolver
            from bim.clash_detector import detect_bim_clashes

            rigid_by_beam, _, simple_demands_by_end, stiff_by_beam = _build_lookup_maps(
                self.typ_summary, self.simple_summary, self.simple_bolted_summary, self.stiffener_results
            )
            resolver = StructuralGeometryResolver(
                self.snapshot, simple_demands_by_end=simple_demands_by_end, align_tos=True, stiffener_by_beam=stiff_by_beam
            )
            st_elevs = resolver.get_story_elevations(story_filter)
            valid_st = {s for s, _ in st_elevs}
            res_beams = {}
            for bnm, bm in self.snapshot.beams.items():
                if (bm.story or "STORY1") in valid_st:
                    rb = resolver.resolve_beam(bm)
                    if rb is not None:
                        res_beams[bnm] = rb
            res_braces = {}
            for dnm, br in self.snapshot.braces.items():
                if (br.story or "STORY1") in valid_st:
                    rbr = resolver.resolve_brace(br)
                    if rbr is not None:
                        res_braces[dnm] = rbr

            rep = detect_bim_clashes(
                res_beams, res_braces,
                rigid_by_beam=rigid_by_beam,
                stair_packages=self._collect_all_ready_staircases(),
                stair_package=self.stair_package,
                story_filter=story_filter,
                valid_stories=list(valid_st),
            )
            self.log.info(
                f"بررسی تداخل‌های BIM ({story_filter}): {rep.total_clashes} مورد "
                f"(بحرانی={rep.critical_count} | هشدار={rep.warning_count})"
            )
            return _ok(rep.to_dict(max_items=300))
        except Exception as exc:
            self.log.error(f"خطا در بررسی تداخل‌های BIM: {exc}")
            return _err(exc)
    def export_dxf_package_dialog(self, opts_dict: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        try:
            if self.snapshot is None:
                return _err("ابتدا در منوی ۱ مدل را استخراج یا Snapshot بارگذاری کنید.")
            folder = self._folder_dialog()
            if not folder:
                return _ok({"cancelled": True})
            od = opts_dict or {}
            opts = DXFPackageOptions(
                include_sections=bool(od.get("include_sections", True)),
                include_plans=bool(od.get("include_plans", True)),
                include_connections=bool(od.get("include_connections", True)),
                include_simple_connections=bool(od.get("include_simple_connections", True)),
                include_simple_bolted=bool(od.get("include_simple_bolted", True)),
                include_panel_zone=bool(od.get("include_panel_zone", True)),
                include_beam_bracing=bool(od.get("include_beam_bracing", True)),
                include_staircase=bool(od.get("include_staircase", True)),
                include_cnc=bool(od.get("include_cnc", True)),
                group_typical_stories=bool(od.get("group_typical_stories", True)),
                max_framing_sheets=int(od.get("max_framing_sheets", 0) or 0),
            )
            res = export_dxf_package(
                output_dir=folder,
                project_name=self.config.project_name,
                snap=self.snapshot,
                typ_summary=self.typ_summary,
                simple_summary=self.simple_summary,
                simple_bolted_summary=self.simple_bolted_summary,
                continuous_summary=self.continuous_summary,
                pz_results=self.pz_results or None,
                bom_report=self.bom_report,
                beam_bracing_results=getattr(self, "beam_bracing_results", None) or None,
                stair_package=self.stair_package,
                composite_floor_report=self.composite_floor_report,
                base_plate_summary=self.base_plate_summary,
                column_splice_summary=self.column_splice_summary,
                bracing_summary=self.bracing_summary,
                options=opts,
            )
            return _ok(res.to_dict())
        except Exception as exc:
            self.log.error(f"خطا در تولید پکیج DXF: {exc}")
            self.log.debug(traceback.format_exc())
            return _err(exc)

    # ==========================================================================
    # اتصالات پیوسته تیر روی تیر (Continuous Beam-Over-Beam — Alt 1 & Alt 2)
    # ==========================================================================
    def run_continuous_beam_design(self, cfg_dict: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """تشخیص خودکار تقاطع‌های میانی تیرهای فولادی و طراحی LRFD اتصالات پیوسته (Alt 1 & Alt 2)."""
        try:
            if self.snapshot is None:
                return _err("ابتدا در منوی ۱ مدل را استخراج یا Snapshot آفلاین بارگذاری کنید.")
            from design.continuous_beam import ContinuousBeamConfig
            from grouping.continuous_typifier import ContinuousBeamTypifier

            cd = cfg_dict or {}
            cfg = ContinuousBeamConfig(
                steel_grade=str(cd.get("steel_grade", "ST37") or "ST37").upper(),
                fy_plate_mpa=float(cd.get("fy_plate_mpa", 240.0) or 240.0),
                fu_plate_mpa=float(cd.get("fu_plate_mpa", 370.0) or 370.0),
                electrode_main=str(cd.get("electrode_main", "E70") or "E70").upper(),
                fue_main_mpa=float(cd.get("fue_main_mpa", 480.0) or 480.0),
                alt2_depth_tol_mm=float(cd.get("alt2_depth_tol_mm", 35.0) or 35.0),
                prefer_zagros_30mm_top=bool(cd.get("prefer_zagros_30mm_top", True)),
                moment_capacity_pct=float(cd.get("moment_capacity_pct", 0.50) or 0.50),
                shear_capacity_pct=float(cd.get("shear_capacity_pct", 0.45) or 0.45),
            )
            # بازاسکن تقاطع‌ها با آستانه Alt 2 کاربر
            self.snapshot.detect_beam_crossings(alt2_depth_tol_mm=cfg.alt2_depth_tol_mm)
            self.continuous_summary = ContinuousBeamTypifier(cfg).run(self.snapshot)
            return _ok(self.continuous_summary.to_dict())
        except Exception as exc:
            self.log.error(f"خطا در طراحی اتصالات پیوسته تیر: {exc}")
            self.log.debug(traceback.format_exc())
            return _err(exc)

    def get_continuous_type_detail(self, type_id: str) -> Dict[str, Any]:
        try:
            if self.continuous_summary is None:
                return _err("ابتدا طراحی اتصالات پیوسته تیر را اجرا کنید.")
            grp = next((g for g in self.continuous_summary.types if g.type_id == type_id), None)
            if grp is None:
                return _err(f"تیپ {type_id} یافت نشد.")
            return _ok(grp.to_dict())
        except Exception as exc:
            return _err(exc)

    def update_continuous_type_custom(self, type_id: str, overrides: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        try:
            if self.continuous_summary is None:
                return _err("ابتدا طراحی اتصالات پیوسته تیر را اجرا کنید.")
            from grouping.continuous_typifier import ContinuousBeamTypifier
            ContinuousBeamTypifier(self.continuous_summary.config).redesign_single_type(
                self.continuous_summary, str(type_id), overrides or {},
            )
            return _ok(self.continuous_summary.to_dict())
        except Exception as exc:
            self.log.error(f"خطا در بازطراحی دستی تیپ پیوسته {type_id}: {exc}")
            return _err(exc)

    def export_continuous_word_dialog(self, embed_schematics: bool = True) -> Dict[str, Any]:
        try:
            if self.continuous_summary is None or not self.continuous_summary.types:
                return _err("ابتدا در زیرتب ۴ منوی ۳ دکمه «▶ تشخیص خودکار و طراحی اتصالات پیوسته» را بزنید.")
            from reports.continuous_word import export_continuous_beam_word_docx
            fpath = self._save_file_dialog(f"{self.config.project_name}_ContinuousBeams_CalcBook.docx", ("Word Document (*.docx)",))
            if not fpath:
                return _ok({"cancelled": True})
            if not str(fpath).lower().endswith(".docx"):
                fpath = str(fpath) + ".docx"
            out = export_continuous_beam_word_docx(
                self.continuous_summary, fpath,
                project_name=self.config.project_name,
                embed_schematics=bool(embed_schematics),
            )
            return _ok({"path": str(Path(out).resolve())})
        except Exception as exc:
            self.log.error(f"خطا در تولید دفترچه Word اتصال پیوسته: {exc}")
            return _err(exc)

    def export_continuous_excel_dialog(self) -> Dict[str, Any]:
        try:
            if self.continuous_summary is None or not self.continuous_summary.types:
                return _err("ابتدا در زیرتب ۴ منوی ۳ دکمه «▶ تشخیص خودکار و طراحی اتصالات پیوسته» را بزنید.")
            from reports.excel_exporter import export_continuous_beam_excel
            fpath = self._save_file_dialog(f"{self.config.project_name}_ContinuousBeams_Report.xlsx", ("Excel Workbook (*.xlsx)",))
            if not fpath:
                return _ok({"cancelled": True})
            if not str(fpath).lower().endswith(".xlsx"):
                fpath = str(fpath) + ".xlsx"
            out = export_continuous_beam_excel(self.continuous_summary, fpath, project_name=self.config.project_name)
            return _ok({"path": str(Path(out).resolve())})
        except Exception as exc:
            self.log.error(f"خطا در تولید Excel اتصال پیوسته: {exc}")
            return _err(exc)

    def export_continuous_dxf_dialog(self) -> Dict[str, Any]:
        try:
            if self.continuous_summary is None or not self.continuous_summary.types:
                return _err("ابتدا در زیرتب ۴ منوی ۳ دکمه «▶ تشخیص خودکار و طراحی اتصالات پیوسته» را بزنید.")
            from reports.dxf.sheet_continuous_beams import export_continuous_beam_dxf
            fpath = self._save_file_dialog(f"{self.config.project_name}_ContinuousBeams_S05C.dxf", ("AutoCAD DXF (*.dxf)",))
            if not fpath:
                return _ok({"cancelled": True})
            if not str(fpath).lower().endswith(".dxf"):
                fpath = str(fpath) + ".dxf"
            out_p, n_sh = export_continuous_beam_dxf(self.continuous_summary, fpath, project_name=self.config.project_name)
            return _ok({"path": str(Path(out_p).resolve()), "sheets": n_sh})
        except Exception as exc:
            self.log.error(f"خطا در تولید DXF اتصال پیوسته: {exc}")
            return _err(exc)
    # ==========================================================================
    # طراحی، تیپ‌بندی و خروجی‌های وصله ستون‌ها (Column Splices — مبحث ۱۰ ۱۴۰۱ و اصغری)
    # ==========================================================================
    def get_column_splice_stories(self) -> Dict[str, Any]:
        try:
            if self.snapshot is None:
                return _ok([])
            sts = sorted({c.story for c in self.snapshot.columns.values() if c.story})
            return _ok(sts)
        except Exception as exc:
            return _err(exc)

    def run_column_splice_design(self, params_dict: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        try:
            if self.snapshot is None:
                return _err("ابتدا در منوی ۱ به ETABS متصل شوید یا Snapshot بارگذاری کنید.")
            from design.column_splice import ColumnSpliceParams
            from grouping.column_splice_typifier import run_column_splice_typification
            pd = params_dict or {}
            sf = str(pd.get("story_filter", "ALL") or "ALL").strip()
            csp = ColumnSpliceParams.from_dict(pd)
            summ = run_column_splice_typification(self.snapshot, self.config.design, csp, story_filter=sf)
            self.column_splice_summary = summ
            self.log.info(
                f"✔ طراحی وصله ستون تکمیل شد: {summ.total_splices} موقعیت در {len(summ.types)} تیپ "
                f"({summ.total_ok} قبول، {summ.total_taper_1_6} کله‌قندی ۱:۶)"
            )
            return _ok(summ.to_dict())
        except Exception as exc:
            self.log.error(f"خطا در طراحی وصله ستون‌ها: {exc}")
            self.log.debug(traceback.format_exc())
            return _err(exc)

    def override_column_splice_type(
        self,
        type_id: str,
        overrides: Optional[Dict[str, Any]] = None,
        reset_to_auto: bool = False,
    ) -> Dict[str, Any]:
        try:
            if self.column_splice_summary is None:
                return _err("ابتدا طراحی وصله ستون‌ها را اجرا کنید.")
            from grouping.column_splice_typifier import override_column_splice_type as _ov_cs
            _ov_cs(self.column_splice_summary, str(type_id), overrides=overrides, reset_to_auto=bool(reset_to_auto))
            return _ok(self.column_splice_summary.to_dict())
        except Exception as exc:
            self.log.error(f"خطا در ویرایش دستی تیپ وصله ستون {type_id}: {exc}")
            return _err(exc)

    def run_column_splice_manual(self, data: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        try:
            from design.column_splice import ColumnSpliceParams, design_single_column_splice
            d = data or {}
            csp = ColumnSpliceParams.from_dict(d)
            res = design_single_column_splice(
                col_bot_name="MANUAL_BOT", col_top_name="MANUAL_TOP", col_label="Manual",
                story_bot="Bot", story_top="Top",
                bot_section=f"{d.get('shape_family','I')}-{int(float(d.get('d_bot_mm',340)))}x{int(float(d.get('bf_bot_mm',300)))}",
                top_section=f"{d.get('shape_family','I')}-{int(float(d.get('d_top_mm',300)))}x{int(float(d.get('bf_top_mm',300)))}",
                shape_family=str(d.get("shape_family", "I")),
                d_bot_mm=float(d.get("d_bot_mm", 340.0)), bf_bot_mm=float(d.get("bf_bot_mm", 300.0)),
                tf_bot_mm=float(d.get("tf_bot_mm", 21.5)), tw_bot_mm=float(d.get("tw_bot_mm", 12.0)),
                d_top_mm=float(d.get("d_top_mm", 300.0)), bf_top_mm=float(d.get("bf_top_mm", 300.0)),
                tf_top_mm=float(d.get("tf_top_mm", 19.0)), tw_top_mm=float(d.get("tw_top_mm", 11.0)),
                Nu_kN=float(d.get("Nu_kN", 1500.0)), Mu_kNm=float(d.get("Mu_kNm", 180.0)), Vu_kN=float(d.get("Vu_kN", 240.0)),
                cs_params=csp,
                col_height_m=float(d.get("col_height_m", 4.0)),
                clear_height_m=max(1.8, float(d.get("col_height_m", 4.0)) - 0.50),
                fy_col_mpa=float(d.get("fy_col_mpa", 240.0)),
                gov_combo="Manual Calc", demand_source="Manual",
            )
            return _ok(res.to_dict())
        except Exception as exc:
            self.log.error(f"خطا در محاسبه دستی وصله ستون: {exc}")
            return _err(exc)

    def export_column_splice_word_dialog(self, embed_schematics: bool = True) -> Dict[str, Any]:
        try:
            if self.column_splice_summary is None or not self.column_splice_summary.types:
                return _err("ابتدا طراحی وصله ستون‌ها را اجرا کنید.")
            from reports.column_splice_word import export_column_splice_word_docx
            fpath = self._save_file_dialog(f"{self.config.project_name}_ColumnSplices_CalcBook.docx", ("Word Document (*.docx)",))
            if not fpath:
                return _ok({"cancelled": True})
            if not str(fpath).lower().endswith(".docx"):
                fpath = str(fpath) + ".docx"
            out = export_column_splice_word_docx(self.column_splice_summary, fpath, project_name=self.config.project_name, embed_schematics=bool(embed_schematics))
            return _ok({"path": str(Path(out).resolve())})
        except Exception as exc:
            return _err(exc)

    def export_column_splice_excel_dialog(self) -> Dict[str, Any]:
        try:
            if self.column_splice_summary is None or not self.column_splice_summary.types:
                return _err("ابتدا طراحی وصله ستون‌ها را اجرا کنید.")
            from reports.excel_exporter import export_column_splice_excel
            fpath = self._save_file_dialog(f"{self.config.project_name}_ColumnSplices_Report.xlsx", ("Excel Workbook (*.xlsx)",))
            if not fpath:
                return _ok({"cancelled": True})
            if not str(fpath).lower().endswith(".xlsx"):
                fpath = str(fpath) + ".xlsx"
            out = export_column_splice_excel(self.column_splice_summary, fpath, project_name=self.config.project_name)
            return _ok({"path": str(Path(out).resolve())})
        except Exception as exc:
            return _err(exc)

    def export_column_splice_dxf_dialog(self) -> Dict[str, Any]:
        try:
            if self.column_splice_summary is None or not self.column_splice_summary.types:
                return _err("ابتدا طراحی وصله ستون‌ها را اجرا کنید.")
            from reports.dxf.sheet_column_splices import export_column_splices_dxf
            fpath = self._save_file_dialog(f"{self.config.project_name}_ColumnSplices_S11.dxf", ("AutoCAD DXF (*.dxf)",))
            if not fpath:
                return _ok({"cancelled": True})
            if not str(fpath).lower().endswith(".dxf"):
                fpath = str(fpath) + ".dxf"
            out_p, n_sh = export_column_splices_dxf(self.column_splice_summary, fpath, project_name=self.config.project_name)
            return _ok({"path": str(Path(out_p).resolve()), "sheets": n_sh})
        except Exception as exc:
            return _err(exc)
    # ==========================================================================
    # فاز ۵-۱: استودیوی مستقل طراحی و کنترل تکی (بدون نیاز به ETABS)
    # ==========================================================================
    def get_standalone_catalog(self) -> Dict[str, Any]:
        try:
            from design.standalone_studio import get_standalone_catalog
            return _ok(get_standalone_catalog())
        except Exception as exc:
            return _err(exc)

    def run_standalone_studio(self, module: str, payload: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        try:
            from design.standalone_studio import run_standalone_calculation
            res = run_standalone_calculation(str(module or "RIGID_MOMENT"), dict(payload or {}))
            self._last_standalone_result = res
            return _ok(res)
        except Exception as exc:
            self.log.error(f"خطا در استودیوی طراحی/کنترل تکی ({module}): {exc}")
            return _err(exc)

    def export_standalone_word_dialog(self) -> Dict[str, Any]:
        try:
            res = getattr(self, "_last_standalone_result", None)
            if not res:
                return _err("ابتدا یک محاسبه در استودیوی تکی اجرا کنید.")
            from design.standalone_studio import export_standalone_word_docx
            mod = str(res.get("module", "Standalone"))
            fpath = self._save_file_dialog(f"{self.config.project_name}_{mod}_CheckReport.docx", ("Word Document (*.docx)",))
            if not fpath:
                return _ok({"cancelled": True})
            if not str(fpath).lower().endswith(".docx"):
                fpath = str(fpath) + ".docx"
            out = export_standalone_word_docx(res, fpath, project_name=self.config.project_name)
            return _ok({"path": str(Path(out).resolve())})
        except Exception as exc:
            return _err(exc)
    # ==========================================================================
    # فاز ۷-۱: هسته تیپ‌بندی دستی روی پلان (Custom Types & Plan Selection)
    # ==========================================================================
    def _get_custom_types_registry(self) -> Any:
        from core.custom_types import CustomTypeRegistry, default_sidecar_path
        cur_key = ""
        if self.snapshot is not None:
            cur_key = f"{getattr(self.snapshot, 'model_filename', '')}|{len(self.snapshot.columns)}|{len(self.snapshot.beams)}"
        reg = getattr(self, "_custom_types_registry", None)
        if reg is not None and getattr(self, "_custom_types_model_key", "") == cur_key:
            return reg
        sp = default_sidecar_path(self.snapshot, self.config.project_name)
        if sp.exists():
            try:
                reg = CustomTypeRegistry.load_json(sp)
            except Exception:
                reg = CustomTypeRegistry(
                    project_name=self.config.project_name,
                    model_filename=str(getattr(self.snapshot, "model_filename", "") or ""),
                )
        else:
            reg = CustomTypeRegistry(
                project_name=self.config.project_name,
                model_filename=str(getattr(self.snapshot, "model_filename", "") or ""),
            )
        self._custom_types_registry = reg
        self._custom_types_model_key = cur_key
        return reg

    def _autosave_custom_types(self) -> None:
        try:
            from core.custom_types import default_sidecar_path
            reg = self._get_custom_types_registry()
            reg.save_json(default_sidecar_path(self.snapshot, self.config.project_name))
        except Exception:
            pass

    def ct_get_plan_data(self, story: str = "", category: str = "BASE_PLATE") -> Dict[str, Any]:
        try:
            if self.snapshot is None:
                return _ok({"has_snapshot": False})
            from core.custom_types import build_plan_view_data
            reg = self._get_custom_types_registry()
            return _ok(build_plan_view_data(self.snapshot, reg, story=story, category=category))
        except Exception as exc:
            return _err(exc)

    def ct_save_type(self, payload: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        try:
            d = dict(payload or {})
            reg = self._get_custom_types_registry()
            spec = reg.create_or_update(
                category=str(d.get("category", "BASE_PLATE")),
                type_id=str(d.get("type_id", "")),
                sub_type=str(d.get("sub_type", "")),
                mode=str(d.get("mode", "CHECK")),
                color=str(d.get("color", "")),
                notes=str(d.get("notes", "")),
                spec=d.get("spec") if "spec" in d else None,
                old_type_id=str(d.get("old_type_id", "")),
            )
            self._autosave_custom_types()
            return _ok(spec.to_dict())
        except Exception as exc:
            return _err(exc)

    def ct_delete_type(self, type_id: str) -> Dict[str, Any]:
        try:
            reg = self._get_custom_types_registry()
            ok = reg.delete_type(type_id)
            self._autosave_custom_types()
            return _ok({"deleted": ok, "type_id": type_id})
        except Exception as exc:
            return _err(exc)

    def ct_set_type_mode(self, type_id: str, mode: str) -> Dict[str, Any]:
        try:
            reg = self._get_custom_types_registry()
            spec = reg.set_mode(type_id, mode)
            self._autosave_custom_types()
            return _ok(spec.to_dict())
        except Exception as exc:
            return _err(exc)

    def ct_assign_members(self, type_id: str, member_ids: List[str], exclusive: bool = True) -> Dict[str, Any]:
        try:
            reg = self._get_custom_types_registry()
            res = reg.assign_members(type_id, member_ids or [], exclusive_in_category=bool(exclusive))
            self._autosave_custom_types()
            return _ok(res)
        except Exception as exc:
            return _err(exc)

    def ct_unassign_members(self, member_ids: List[str], category: str = "", type_id: str = "") -> Dict[str, Any]:
        try:
            reg = self._get_custom_types_registry()
            removed = reg.unassign_members(member_ids or [], category=category or None, type_id=type_id or "")
            self._autosave_custom_types()
            return _ok({"removed": removed})
        except Exception as exc:
            return _err(exc)

    def ct_select_by_filter(self, flt: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        try:
            if self.snapshot is None:
                return _err("ابتدا مدل ETABS یا Snapshot را بارگذاری کنید.")
            from core.custom_types import select_members_by_filter
            d = dict(flt or {})
            reg = self._get_custom_types_registry()
            ids = select_members_by_filter(
                self.snapshot,
                category=str(d.get("category", "BASE_PLATE")),
                story=str(d.get("story", "ALL")),
                section=str(d.get("section", "ALL")),
                pin_status=str(d.get("pin_status", "ALL")),
                direction=str(d.get("direction", "ALL")),
                base_only=bool(d.get("base_only", False)),
                unassigned_only=bool(d.get("unassigned_only", False)),
                registry=reg,
            )
            return _ok({"member_ids": ids, "count": len(ids)})
        except Exception as exc:
            return _err(exc)

    def ct_save_json_dialog(self) -> Dict[str, Any]:
        try:
            reg = self._get_custom_types_registry()
            fpath = self._save_file_dialog(f"{self.config.project_name}_custom_types.json", ("JSON Files (*.json)",))
            if not fpath:
                return _ok({"cancelled": True})
            if not str(fpath).lower().endswith(".json"):
                fpath = str(fpath) + ".json"
            out = reg.save_json(fpath)
            self.log.info(f"✔ فایل تیپ‌بندی دستی ذخیره شد ({len(reg.types)} تیپ): {out}")
            return _ok({"path": str(Path(out).resolve()), "types_count": len(reg.types)})
        except Exception as exc:
            return _err(exc)

    def ct_load_json_dialog(self) -> Dict[str, Any]:
        try:
            from core.custom_types import CustomTypeRegistry
            fpath = self._open_file_dialog("بارگذاری فایل تیپ‌بندی دستی (JSON)", ("JSON Files (*.json)",))
            if not fpath:
                return _ok({"cancelled": True})
            reg = CustomTypeRegistry.load_json(fpath)
            self._custom_types_registry = reg
            self._autosave_custom_types()
            self.log.info(f"✔ فایل تیپ‌بندی دستی بارگذاری شد ({len(reg.types)} تیپ): {fpath}")
            return _ok({"path": str(Path(fpath).resolve()), "types_count": len(reg.types)})
        except Exception as exc:
            return _err(exc)
    # ==========================================================================
    # فاز ۷-۲: کنترل دسته‌ای و تزریق تیپ‌های دستی کف‌ستون با مختصات (0,0) به DXF و Tekla
    # ==========================================================================
    def ct_check_bp_type(self, type_id: str, spec_override: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        try:
            if self.snapshot is None:
                return _err("ابتدا در منوی ۱ مدل ETABS یا Snapshot را بارگذاری کنید.")
            from design.custom_base_plate import evaluate_custom_base_plate_type
            reg = self._get_custom_types_registry()
            tid = str(type_id or "").strip()
            if tid not in reg.types:
                return _err(f"تیپ «{tid}» یافت نشد.")
            ct = reg.types[tid]
            if spec_override is not None:
                ct.spec = dict(spec_override)
            ev = evaluate_custom_base_plate_type(self.snapshot, self.config.design, ct, spec_override=spec_override)
            ct.spec = dict(ev["spec"])
            self._autosave_custom_types()
            out = {
                "type_id": ev["type_id"],
                "mode": ev["mode"],
                "spec": ev["spec"],
                "audit": ev["audit"],
                "member_results": ev["member_results"],
                "governing_checks": ev["governing_checks"],
                "warnings": ev["warnings"],
            }
            self.log.info(
                f"🔍 کنترل تیپ دستی کف‌ستون «{tid}»: {ev['audit']['ok_count']}/{ev['audit']['checked_count']} قبول | "
                f"Max D/C={ev['audit']['max_dcr']} | بحرانی={ev['audit']['governing_label']}"
            )
            return _ok(out)
        except Exception as exc:
            return _err(exc)

    def ct_apply_bp_to_project(self) -> Dict[str, Any]:
        try:
            if self.snapshot is None:
                return _err("ابتدا در منوی ۱ مدل ETABS یا Snapshot را بارگذاری کنید.")
            from design.custom_base_plate import apply_custom_base_plates_to_summary
            reg = self._get_custom_types_registry()
            summary, info = apply_custom_base_plates_to_summary(
                self.snapshot, self.config.design, reg, existing_summary=self.base_plate_summary
            )
            self.base_plate_summary = summary
            self._autosave_custom_types()
            self.log.info(
                f"🚀 {len(info['applied_custom_types'])} تیپ دستی کف‌ستون ({info['custom_columns_count']} ستون) "
                f"روی پروژه اعمال شد — خروجی DXF و Tekla آماده است."
            )
            return _ok(info)
        except Exception as exc:
            return _err(exc)
    # ==========================================================================
    # فاز ۷-۳: کنترل دسته‌ای و تزریق تیپ‌های دستی اتصالات صلب (WFP/BFP/RBS/Tree)
    # ==========================================================================
    def ct_check_rigid_type(self, type_id: str, spec_override: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        try:
            if self.snapshot is None:
                return _err("ابتدا در منوی ۱ مدل ETABS یا Snapshot را بارگذاری کنید.")
            from design.custom_rigid_moment import evaluate_custom_rigid_type
            reg = self._get_custom_types_registry()
            tid = str(type_id or "").strip()
            if tid not in reg.types:
                return _err(f"تیپ «{tid}» یافت نشد.")
            ct = reg.types[tid]
            if spec_override is not None:
                ct.spec = dict(spec_override)
            ev = evaluate_custom_rigid_type(self.snapshot, self.config.design, ct, spec_override=spec_override)
            ct.spec = dict(ev["spec"])
            self._autosave_custom_types()
            out = {
                "type_id": ev["type_id"], "sub_type": ev["sub_type"], "mode": ev["mode"],
                "spec": ev["spec"], "audit": ev["audit"],
                "member_results": ev["member_results"],
                "governing_checks": ev["governing_checks"],
                "warnings": ev["warnings"],
            }
            self.log.info(
                f"🔍 کنترل تیپ دستی صلب «{tid}» ({ev['sub_type']}): {ev['audit']['ok_count']}/{ev['audit']['checked_count']} قبول | "
                f"Max D/C={ev['audit']['max_dcr']} | بحرانی={ev['audit']['governing_label']}"
            )
            return _ok(out)
        except Exception as exc:
            return _err(exc)

    def ct_apply_rigid_to_project(self) -> Dict[str, Any]:
        try:
            if self.snapshot is None:
                return _err("ابتدا در منوی ۱ مدل ETABS یا Snapshot را بارگذاری کنید.")
            from design.custom_rigid_moment import apply_custom_rigid_types_to_summary
            reg = self._get_custom_types_registry()
            summary, info = apply_custom_rigid_types_to_summary(
                self.snapshot, self.config.design, reg, existing_summary=self.typ_summary
            )
            self.typ_summary = summary
            self._autosave_custom_types()
            self.log.info(
                f"🚀 {len(info['applied_custom_types'])} تیپ دستی اتصال صلب ({info['custom_beams_count']} تیر) "
                f"روی پروژه اعمال شد — خروجی DXF و Tekla آماده است."
            )
            return _ok(info)
        except Exception as exc:
            return _err(exc)
    # ==========================================================================
    # فاز ۷-۳ب: بارگذاری خودکار ابعاد از طراح اصلی پروژه (design/*.py) به ادیتور دستی
    # ==========================================================================
    def ct_seed_from_auto_design(self, type_id: str) -> Dict[str, Any]:
        try:
            if self.snapshot is None:
                return _err("ابتدا در منوی ۱ مدل ETABS یا Snapshot را بارگذاری کنید.")
            reg = self._get_custom_types_registry()
            tid = str(type_id or "").strip()
            if tid not in reg.types:
                return _err(f"تیپ «{tid}» یافت نشد.")
            ct = reg.types[tid]
            if ct.category == "BASE_PLATE":
                from design.custom_base_plate import seed_bp_spec_from_auto_designer
                sp = seed_bp_spec_from_auto_designer(self.snapshot, self.config.design, ct)
            elif ct.category == "RIGID_MOMENT":
                from design.custom_rigid_moment import seed_rigid_spec_from_auto_designer
                sp = seed_rigid_spec_from_auto_designer(self.snapshot, self.config.design, ct)
            elif ct.category == "SIMPLE_WELDED":
                from design.custom_simple_welded import seed_simple_welded_spec_from_auto_designer
                sp = seed_simple_welded_spec_from_auto_designer(self.snapshot, self.config.design, ct)
            elif ct.category == "SIMPLE_BOLTED":
                from design.custom_simple_bolted import seed_simple_bolted_spec_from_auto_designer
                sp = seed_simple_bolted_spec_from_auto_designer(self.snapshot, self.config.design, ct)
            elif ct.category == "COLUMN_SPLICE":
                from design.custom_splice_pz_continuous import seed_col_splice_spec_from_auto_designer
                sp = seed_col_splice_spec_from_auto_designer(self.snapshot, self.config.design, ct)
            elif ct.category == "PANEL_ZONE":
                from design.custom_splice_pz_continuous import seed_panel_zone_spec_from_auto_designer
                conn_map = self.typ_summary.beam_results if self.typ_summary else None
                sp = seed_panel_zone_spec_from_auto_designer(self.snapshot, self.config.design, ct, conn_results=conn_map)
            elif ct.category == "CONTINUOUS_BEAM":
                from design.custom_splice_pz_continuous import seed_continuous_spec_from_auto_designer
                sp = seed_continuous_spec_from_auto_designer(self.snapshot, self.config.design, ct)
            elif ct.category == "BRACING_GUSSET":
                from design.custom_bracing import seed_bracing_spec_from_auto_designer
                sp = seed_bracing_spec_from_auto_designer(self.snapshot, self.config.design, ct)
            else:
                return _err(f"بارگذاری خودکار برای خانواده {ct.category} هنوز متصل نشده است.")
            ct.spec = dict(sp)
            self._autosave_custom_types()
            self.log.info(f"📥 ابعاد تیپ «{tid}» مستقیماً از طراح اصلی پروژه بارگذاری شد.")
            return _ok({"type_id": tid, "spec": sp})
        except Exception as exc:
            return _err(exc)
    # ==========================================================================
    # فاز ۷-۴: کنترل دسته‌ای و تزریق تیپ‌های دستی اتصالات مفصلی جوشی (SIMPLE_WELDED)
    # ==========================================================================
    def ct_check_simple_welded_type(self, type_id: str, spec_override: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        try:
            if self.snapshot is None:
                return _err("ابتدا در منوی ۱ مدل ETABS یا Snapshot را بارگذاری کنید.")
            from design.custom_simple_welded import evaluate_custom_simple_welded_type
            reg = self._get_custom_types_registry()
            tid = str(type_id or "").strip()
            if tid not in reg.types:
                return _err(f"تیپ «{tid}» یافت نشد.")
            ct = reg.types[tid]
            if spec_override is not None:
                ct.spec = dict(spec_override)
            ev = evaluate_custom_simple_welded_type(self.snapshot, self.config.design, ct, spec_override=spec_override)
            ct.spec = dict(ev["spec"])
            self._autosave_custom_types()
            out = {
                "type_id": ev["type_id"], "sub_type": ev["sub_type"], "mode": ev["mode"],
                "spec": ev["spec"], "audit": ev["audit"],
                "member_results": ev["member_results"],
                "governing_checks": ev["governing_checks"],
                "warnings": ev["warnings"],
            }
            self.log.info(
                f"🔍 کنترل تیپ دستی مفصلی جوشی «{tid}» ({ev['sub_type']}): {ev['audit']['ok_count']}/{ev['audit']['checked_count']} قبول | "
                f"Max D/C={ev['audit']['max_dcr']} | بحرانی={ev['audit']['governing_label']}"
            )
            return _ok(out)
        except Exception as exc:
            return _err(exc)

    def ct_apply_simple_welded_to_project(self) -> Dict[str, Any]:
        try:
            if self.snapshot is None:
                return _err("ابتدا در منوی ۱ مدل ETABS یا Snapshot را بارگذاری کنید.")
            from design.custom_simple_welded import apply_custom_simple_welded_to_summary
            reg = self._get_custom_types_registry()
            summary, info = apply_custom_simple_welded_to_summary(
                self.snapshot, self.config.design, reg, existing_summary=self.simple_summary
            )
            self.simple_summary = summary
            self._autosave_custom_types()
            self.log.info(
                f"🚀 {len(info['applied_custom_types'])} تیپ دستی مفصلی جوشی ({info['custom_ends_count']} انتها) "
                f"روی پروژه اعمال شد — خروجی DXF و Tekla آماده است."
            )
            return _ok(info)
        except Exception as exc:
            return _err(exc)
    # ==========================================================================
    # فاز ۷-۵: کنترل دسته‌ای و تزریق تیپ‌های دستی اتصالات مفصلی پیچی (SIMPLE_BOLTED)
    # ==========================================================================
    def ct_check_simple_bolted_type(self, type_id: str, spec_override: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        try:
            if self.snapshot is None:
                return _err("ابتدا در منوی ۱ مدل ETABS یا Snapshot را بارگذاری کنید.")
            from design.custom_simple_bolted import evaluate_custom_simple_bolted_type
            reg = self._get_custom_types_registry()
            tid = str(type_id or "").strip()
            if tid not in reg.types:
                return _err(f"تیپ «{tid}» یافت نشد.")
            ct = reg.types[tid]
            if spec_override is not None:
                ct.spec = dict(spec_override)
            ev = evaluate_custom_simple_bolted_type(self.snapshot, self.config.design, ct, spec_override=spec_override)
            ct.spec = dict(ev["spec"])
            self._autosave_custom_types()
            out = {
                "type_id": ev["type_id"], "sub_type": ev["sub_type"], "mode": ev["mode"],
                "spec": ev["spec"], "audit": ev["audit"],
                "member_results": ev["member_results"],
                "governing_checks": ev["governing_checks"],
                "warnings": ev["warnings"],
            }
            self.log.info(
                f"🔍 کنترل تیپ دستی مفصلی پیچی «{tid}» ({ev['sub_type']}): {ev['audit']['ok_count']}/{ev['audit']['checked_count']} قبول | "
                f"Max D/C={ev['audit']['max_dcr']} | بحرانی={ev['audit']['governing_label']}"
            )
            return _ok(out)
        except Exception as exc:
            return _err(exc)

    def ct_apply_simple_bolted_to_project(self) -> Dict[str, Any]:
        try:
            if self.snapshot is None:
                return _err("ابتدا در منوی ۱ مدل ETABS یا Snapshot را بارگذاری کنید.")
            from design.custom_simple_bolted import apply_custom_simple_bolted_to_summary
            reg = self._get_custom_types_registry()
            summary, info = apply_custom_simple_bolted_to_summary(
                self.snapshot, self.config.design, reg, existing_summary=self.simple_bolted_summary
            )
            self.simple_bolted_summary = summary
            self._autosave_custom_types()
            self.log.info(
                f"🚀 {len(info['applied_custom_types'])} تیپ دستی مفصلی پیچی ({info['custom_ends_count']} انتها) "
                f"روی پروژه اعمال شد — خروجی DXF و Tekla آماده است."
            )
            return _ok(info)
        except Exception as exc:
            return _err(exc)
    # ==========================================================================
    # فاز ۷-۶: کنترل دسته‌ای و تزریق تیپ‌های دستی وصله ستون، چشمه اتصال و پیوسته تیر روی تیر
    # ==========================================================================
    def ct_check_col_splice_type(self, type_id: str, spec_override: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        try:
            if self.snapshot is None:
                return _err("ابتدا در منوی ۱ مدل ETABS یا Snapshot را بارگذاری کنید.")
            from design.custom_splice_pz_continuous import evaluate_custom_col_splice_type
            reg = self._get_custom_types_registry()
            tid = str(type_id or "").strip()
            if tid not in reg.types:
                return _err(f"تیپ «{tid}» یافت نشد.")
            ct = reg.types[tid]
            if spec_override is not None:
                ct.spec = dict(spec_override)
            ev = evaluate_custom_col_splice_type(self.snapshot, self.config.design, ct, spec_override=spec_override)
            ct.spec = dict(ev["spec"])
            self._autosave_custom_types()
            return _ok({k: ev[k] for k in ("type_id", "sub_type", "mode", "spec", "audit", "member_results", "governing_checks", "warnings")})
        except Exception as exc:
            return _err(exc)

    def ct_apply_col_splice_to_project(self) -> Dict[str, Any]:
        try:
            if self.snapshot is None:
                return _err("ابتدا در منوی ۱ مدل ETABS یا Snapshot را بارگذاری کنید.")
            from design.custom_splice_pz_continuous import apply_custom_col_splices_to_summary
            reg = self._get_custom_types_registry()
            summary, info = apply_custom_col_splices_to_summary(
                self.snapshot, self.config.design, reg, existing_summary=self.column_splice_summary
            )
            self.column_splice_summary = summary
            self._autosave_custom_types()
            self.log.info(f"🚀 {len(info['applied_custom_types'])} تیپ دستی وصله ستون ({info['custom_splices_count']} وصله) روی پروژه اعمال شد.")
            return _ok(info)
        except Exception as exc:
            return _err(exc)

    def ct_check_pz_type(self, type_id: str, spec_override: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        try:
            if self.snapshot is None:
                return _err("ابتدا در منوی ۱ مدل ETABS یا Snapshot را بارگذاری کنید.")
            from design.custom_splice_pz_continuous import evaluate_custom_panel_zone_type
            reg = self._get_custom_types_registry()
            tid = str(type_id or "").strip()
            if tid not in reg.types:
                return _err(f"تیپ «{tid}» یافت نشد.")
            ct = reg.types[tid]
            if spec_override is not None:
                ct.spec = dict(spec_override)
            conn_map = self.typ_summary.beam_results if self.typ_summary else None
            ev = evaluate_custom_panel_zone_type(self.snapshot, self.config.design, ct, conn_results=conn_map, spec_override=spec_override)
            ct.spec = dict(ev["spec"])
            self._autosave_custom_types()
            return _ok({k: ev[k] for k in ("type_id", "sub_type", "mode", "spec", "audit", "member_results", "governing_checks", "warnings")})
        except Exception as exc:
            return _err(exc)

    def ct_apply_pz_to_project(self) -> Dict[str, Any]:
        try:
            if self.snapshot is None:
                return _err("ابتدا در منوی ۱ مدل ETABS یا Snapshot را بارگذاری کنید.")
            from design.custom_splice_pz_continuous import apply_custom_panel_zones_to_results
            reg = self._get_custom_types_registry()
            conn_map = self.typ_summary.beam_results if self.typ_summary else None
            res_list, info = apply_custom_panel_zones_to_results(
                self.snapshot, self.config.design, reg, existing_results=self.pz_results, conn_results=conn_map
            )
            self.pz_results = res_list
            self._autosave_custom_types()
            self.log.info(f"🚀 {len(info['applied_custom_types'])} تیپ دستی چشمه اتصال ({info['custom_joints_count']} گره) روی پروژه اعمال شد.")
            return _ok(info)
        except Exception as exc:
            return _err(exc)

    def ct_check_continuous_type(self, type_id: str, spec_override: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        try:
            if self.snapshot is None:
                return _err("ابتدا در منوی ۱ مدل ETABS یا Snapshot را بارگذاری کنید.")
            from design.custom_splice_pz_continuous import evaluate_custom_continuous_type
            reg = self._get_custom_types_registry()
            tid = str(type_id or "").strip()
            if tid not in reg.types:
                return _err(f"تیپ «{tid}» یافت نشد.")
            ct = reg.types[tid]
            if spec_override is not None:
                ct.spec = dict(spec_override)
            ev = evaluate_custom_continuous_type(self.snapshot, self.config.design, ct, spec_override=spec_override)
            ct.spec = dict(ev["spec"])
            self._autosave_custom_types()
            return _ok({k: ev[k] for k in ("type_id", "sub_type", "mode", "spec", "audit", "member_results", "governing_checks", "warnings")})
        except Exception as exc:
            return _err(exc)

    def ct_apply_continuous_to_project(self) -> Dict[str, Any]:
        try:
            if self.snapshot is None:
                return _err("ابتدا در منوی ۱ مدل ETABS یا Snapshot را بارگذاری کنید.")
            from design.custom_splice_pz_continuous import apply_custom_continuous_to_summary
            reg = self._get_custom_types_registry()
            summary, info = apply_custom_continuous_to_summary(
                self.snapshot, self.config.design, reg, existing_summary=self.continuous_summary
            )
            self.continuous_summary = summary
            self._autosave_custom_types()
            self.log.info(f"🚀 {len(info['applied_custom_types'])} تیپ دستی اتصال پیوسته ({info['custom_crossings_count']} تقاطع) روی پروژه اعمال شد.")
            return _ok(info)
        except Exception as exc:
            return _err(exc)
    # ==========================================================================
    # فاز ۷-۷: کنترل یکجای کل تیپ‌ها، اعمال یکجای کل ۷ خانواده و گزارش ممیزی Word/Excel
    # ==========================================================================
    def ct_check_all_types(self, category_filter: str = "ALL") -> Dict[str, Any]:
        try:
            if self.snapshot is None:
                return _err("ابتدا در منوی ۱ مدل ETABS یا Snapshot را بارگذاری کنید.")
            from design.custom_types_batch import run_check_all_custom_types
            reg = self._get_custom_types_registry()
            conn_map = self.typ_summary.beam_results if self.typ_summary else None
            res = run_check_all_custom_types(
                self.snapshot, self.config.design, reg,
                category_filter=str(category_filter or "ALL"),
                conn_results=conn_map,
                include_details=False,
            )
            self._autosave_custom_types()
            self.log.info(
                f"🔍 ممیزی یکجای تیپ‌های دستی ({res['category_filter']}): "
                f"{res['ok_types']}/{res['checked_types']} تیپ قبول | NG={res['ng_types']} | "
                f"خطا={res['error_types']} | Max D/C={res['overall_max_dcr']:.3f}"
            )
            return _ok(res)
        except Exception as exc:
            return _err(exc)

    def ct_apply_all_to_project(self) -> Dict[str, Any]:
        try:
            if self.snapshot is None:
                return _err("ابتدا در منوی ۱ مدل ETABS یا Snapshot را بارگذاری کنید.")
            from design.custom_types_batch import run_apply_all_custom_types
            reg = self._get_custom_types_registry()
            existing = {
                "base_plate_summary": self.base_plate_summary,
                "typ_summary": self.typ_summary,
                "simple_summary": self.simple_summary,
                "simple_bolted_summary": self.simple_bolted_summary,
                "column_splice_summary": self.column_splice_summary,
                "pz_results": self.pz_results,
                "continuous_summary": self.continuous_summary,
                "bracing_summary": self.bracing_summary,
            }
            updated, report = run_apply_all_custom_types(
                self.snapshot, self.config.design, reg, existing_summaries=existing
            )
            self.base_plate_summary = updated.get("base_plate_summary")
            self.typ_summary = updated.get("typ_summary")
            self.simple_summary = updated.get("simple_summary")
            self.simple_bolted_summary = updated.get("simple_bolted_summary")
            self.column_splice_summary = updated.get("column_splice_summary")
            self.pz_results = updated.get("pz_results") or []
            self.continuous_summary = updated.get("continuous_summary")
            if updated.get("bracing_summary") is not None:
                self.bracing_summary = updated.get("bracing_summary")
                self.gusset_results = updated.get("gusset_results") or [
                    g.design_result for g in self.bracing_summary.types if g.design_result is not None
                ]
            self._autosave_custom_types()
            self.log.info(
                f"🚀 اعمال یکجای تیپ‌های دستی تکمیل شد: {report['applied_categories']} خانواده | "
                f"{report['applied_types_total']} تیپ ({report['applied_members_total']} عضو/گره) آماده خروجی DXF، Word و Tekla."
            )
            return _ok(report)
        except Exception as exc:
            return _err(exc)

    def ct_export_audit_word_dialog(self) -> Dict[str, Any]:
        try:
            if self.snapshot is None:
                return _err("ابتدا در منوی ۱ مدل ETABS یا Snapshot را بارگذاری کنید.")
            reg = self._get_custom_types_registry()
            if not reg.types:
                return _err("هنوز هیچ تیپ دستی روی پلان تعریف نشده است.")
            fpath = self._save_file_dialog(f"{self.config.project_name}_CustomTypes_Audit.docx", ("Word Document (*.docx)",))
            if not fpath:
                return _ok({"cancelled": True})
            if not str(fpath).lower().endswith(".docx"):
                fpath = str(fpath) + ".docx"
            from reports.custom_types_audit_report import export_custom_types_audit_word
            conn_map = self.typ_summary.beam_results if self.typ_summary else None
            out = export_custom_types_audit_word(
                self.snapshot, self.config.design, reg, fpath,
                project_name=self.config.project_name, conn_results=conn_map,
            )
            self._autosave_custom_types()
            return _ok({"path": str(Path(out).resolve())})
        except Exception as exc:
            return _err(exc)

    def ct_export_audit_excel_dialog(self) -> Dict[str, Any]:
        try:
            if self.snapshot is None:
                return _err("ابتدا در منوی ۱ مدل ETABS یا Snapshot را بارگذاری کنید.")
            reg = self._get_custom_types_registry()
            if not reg.types:
                return _err("هنوز هیچ تیپ دستی روی پلان تعریف نشده است.")
            fpath = self._save_file_dialog(f"{self.config.project_name}_CustomTypes_Audit.xlsx", ("Excel Workbook (*.xlsx)",))
            if not fpath:
                return _ok({"cancelled": True})
            if not str(fpath).lower().endswith(".xlsx"):
                fpath = str(fpath) + ".xlsx"
            from reports.custom_types_audit_report import export_custom_types_audit_excel
            conn_map = self.typ_summary.beam_results if self.typ_summary else None
            out = export_custom_types_audit_excel(
                self.snapshot, self.config.design, reg, fpath,
                project_name=self.config.project_name, conn_results=conn_map,
            )
            self._autosave_custom_types()
            return _ok({"path": str(Path(out).resolve())})
        except Exception as exc:
            return _err(exc)
    # ==========================================================================
    # فاز ۷-۸: ابزارهای سرعتی UX (Duplicate تیپ، کپی طبقه، ایمپورت از طراحی خودکار، Undo)
    # ==========================================================================
    def ct_duplicate_type(self, source_type_id: str, new_type_id: str = "") -> Dict[str, Any]:
        try:
            from design.custom_types_ux import duplicate_custom_type
            reg = self._get_custom_types_registry()
            dup = duplicate_custom_type(reg, str(source_type_id or ""), str(new_type_id or ""))
            self._autosave_custom_types()
            self.log.info(f"📄 کپی تیپ «{source_type_id}» با نام جدید «{dup.type_id}» ساخته شد.")
            return _ok(dup.to_dict())
        except Exception as exc:
            return _err(exc)

    def ct_copy_story_assignments(
        self,
        category: str,
        source_story: str,
        target_stories: List[str],
        overwrite: bool = True,
    ) -> Dict[str, Any]:
        try:
            if self.snapshot is None:
                return _err("ابتدا در منوی ۱ مدل ETABS یا Snapshot را بارگذاری کنید.")
            from design.custom_types_ux import copy_story_assignments
            reg = self._get_custom_types_registry()
            res = copy_story_assignments(
                self.snapshot, reg, str(category or "BASE_PLATE"),
                str(source_story or ""), list(target_stories or []), overwrite=bool(overwrite),
            )
            self._autosave_custom_types()
            self.log.info(
                f"📋 تیپ‌بندی طبقه «{res['source_story']}» به {len(res['target_stories'])} طبقه کپی شد "
                f"({res['total_matched']} عضو تطبیق یافت)."
            )
            return _ok(res)
        except Exception as exc:
            return _err(exc)

    def ct_import_from_auto_design(self, category: str, overwrite_existing: bool = False) -> Dict[str, Any]:
        try:
            if self.snapshot is None:
                return _err("ابتدا در منوی ۱ مدل ETABS یا Snapshot را بارگذاری کنید.")
            from design.custom_types_ux import import_auto_design_to_custom_types
            reg = self._get_custom_types_registry()
            existing = {
                "base_plate_summary": self.base_plate_summary,
                "typ_summary": self.typ_summary,
                "simple_summary": self.simple_summary,
                "simple_bolted_summary": self.simple_bolted_summary,
                "column_splice_summary": self.column_splice_summary,
                "pz_results": self.pz_results,
                "continuous_summary": self.continuous_summary,
                "bracing_summary": self.bracing_summary,
            }
            res = import_auto_design_to_custom_types(
                self.snapshot, self.config.design, reg, str(category or "BASE_PLATE"),
                existing_summaries=existing, overwrite_existing=bool(overwrite_existing),
            )
            self._autosave_custom_types()
            self.log.info(f"📥 {res['imported_count']} تیپ از طراحی خودکار خانواده {res['category']} به پلان دستی وارد شد.")
            return _ok(res)
        except Exception as exc:
            return _err(exc)

    def ct_get_registry_snapshot(self) -> Dict[str, Any]:
        try:
            reg = self._get_custom_types_registry()
            return _ok(reg.to_dict())
        except Exception as exc:
            return _err(exc)

    def ct_restore_registry_snapshot(self, snap_dict: Dict[str, Any]) -> Dict[str, Any]:
        try:
            from core.custom_types import CustomTypeRegistry
            reg = CustomTypeRegistry.from_dict(dict(snap_dict or {}))
            self._custom_types_registry = reg
            self._autosave_custom_types()
            return _ok({"types_count": len(reg.types)})
        except Exception as exc:
            return _err(exc)
    # ==========================================================================
    # فاز ۸-۱: طراحی و تیپ‌بندی کامل لرزه‌ای مهاربندها (OCBF / SCBF / EBF — جوشی و پیچی)
    # ==========================================================================
    def run_bracing_design_and_typify(self, cfg_dict: Optional[Dict[str, Any]] = None, story_filter: str = "ALL") -> Dict[str, Any]:
        try:
            if self.snapshot is None:
                return _err("ابتدا در منوی ۱ مدل ETABS یا Snapshot را بارگذاری کنید.")
            from design.bracing import BracingDesignConfig
            from grouping.bracing_typifier import run_bracing_typification

            cfg = BracingDesignConfig.from_dict(cfg_dict)
            summ = run_bracing_typification(self.snapshot, self.config.design, config=cfg, story_filter=str(story_filter or "ALL"))
            self.bracing_summary = summ
            # همگام‌سازی self.gusset_results برای سازگاری کامل با گزارش‌گیرها و Tekla
            self.gusset_results = [g.design_result for g in summ.types if g.design_result is not None]
            self.log.info(
                f"✔ طراحی و تیپ‌بندی لرزه‌ای مهاربندها ({cfg.seismic_system}/{cfg.conn_method}): "
                f"{summ.total_braces} مهاربند در {len(summ.types)} تیپ | "
                f"قبول: {summ.total_ok}/{summ.total_connections} | X-Splice={summ.total_x_intersections} | "
                f"شورون={summ.total_chevron_beams} | EBF={summ.total_ebf_links} | وزن={summ.total_steel_weight_kg:,.1f} kg"
            )
            return _ok(summ.to_dict())
        except Exception as exc:
            self.log.error(f"خطا در طراحی و تیپ‌بندی مهاربندها: {exc}")
            return _err(exc)

    def override_bracing_type_api(self, type_id: str, overrides: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        try:
            if self.snapshot is None or self.bracing_summary is None:
                return _err("ابتدا طراحی و تیپ‌بندی مهاربندها را اجرا کنید.")
            from grouping.bracing_typifier import override_bracing_type
            grp = override_bracing_type(self.snapshot, self.config.design, self.bracing_summary, str(type_id or ""), dict(overrides or {}))
            self.gusset_results = [g.design_result for g in self.bracing_summary.types if g.design_result is not None]
            return _ok({"type": grp.to_dict(), "summary": self.bracing_summary.to_dict()})
        except Exception as exc:
            return _err(exc)

    def get_bracing_summary(self) -> Dict[str, Any]:
        if self.bracing_summary is None:
            return _ok({"has_summary": False})
        d = self.bracing_summary.to_dict()
        d["has_summary"] = True
        return _ok(d)

    # ==========================================================================
    # فاز ۸-۳: خروجی‌های مستقیم دفترچه Word (OMML)، Excel (BOM) و DXF (S-12) مهاربندها
    # ==========================================================================
    def export_bracing_word_dialog(self, embed_schematics: bool = True) -> Dict[str, Any]:
        try:
            if self.bracing_summary is None or not self.bracing_summary.types:
                return _err("ابتدا طراحی و تیپ‌بندی لرزه‌ای مهاربندها را اجرا کنید.")
            from reports.bracing_word import export_bracing_word_docx
            fpath = self._save_file_dialog(f"{self.config.project_name}_Bracing_CalcBook.docx", ("Word Document (*.docx)",))
            if not fpath:
                return _ok({"cancelled": True})
            if not str(fpath).lower().endswith(".docx"):
                fpath = str(fpath) + ".docx"
            out = export_bracing_word_docx(self.bracing_summary, fpath, project_name=self.config.project_name, embed_schematics=bool(embed_schematics))
            return _ok({"path": str(Path(out).resolve())})
        except Exception as exc:
            return _err(exc)

    def export_bracing_excel_dialog(self) -> Dict[str, Any]:
        try:
            if self.bracing_summary is None or not self.bracing_summary.types:
                return _err("ابتدا طراحی و تیپ‌بندی لرزه‌ای مهاربندها را اجرا کنید.")
            from reports.excel_exporter import export_bracing_excel
            fpath = self._save_file_dialog(f"{self.config.project_name}_Bracing_BOM_Report.xlsx", ("Excel Workbook (*.xlsx)",))
            if not fpath:
                return _ok({"cancelled": True})
            if not str(fpath).lower().endswith(".xlsx"):
                fpath = str(fpath) + ".xlsx"
            out = export_bracing_excel(self.bracing_summary, fpath, project_name=self.config.project_name)
            return _ok({"path": str(Path(out).resolve())})
        except Exception as exc:
            return _err(exc)

    def export_bracing_dxf_dialog(self) -> Dict[str, Any]:
        try:
            if self.bracing_summary is None or not self.bracing_summary.types:
                return _err("ابتدا طراحی و تیپ‌بندی لرزه‌ای مهاربندها را اجرا کنید.")
            from reports.dxf.sheet_bracing import export_bracing_dxf
            fpath = self._save_file_dialog(f"{self.config.project_name}_Bracing_S12.dxf", ("AutoCAD DXF (*.dxf)",))
            if not fpath:
                return _ok({"cancelled": True})
            if not str(fpath).lower().endswith(".dxf"):
                fpath = str(fpath) + ".dxf"
            out_p, n_sh = export_bracing_dxf(self.bracing_summary, fpath, project_name=self.config.project_name)
            return _ok({"path": str(Path(out_p).resolve()), "sheets": n_sh})
        except Exception as exc:
            return _err(exc)

    # ==========================================================================
    # فاز ۸-۵: کنترل/اعمال تیپ دستی مهاربند + تولید مستقیم DXF همین خانواده + سوییچ Fly-Brace/Stiffener
    # ==========================================================================
    def ct_check_bracing_type(self, type_id: str, spec_override: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        try:
            if self.snapshot is None:
                return _err("ابتدا در منوی ۱ مدل ETABS یا Snapshot را بارگذاری کنید.")
            reg = self._get_custom_types_registry()
            tid = str(type_id or "").strip()
            if tid not in reg.types:
                return _err(f"تیپ مهاربند «{tid}» یافت نشد.")
            ct = reg.types[tid]
            from design.custom_bracing import evaluate_custom_bracing_type
            ev = evaluate_custom_bracing_type(self.snapshot, self.config.design, ct, spec_override=spec_override)
            self._autosave_custom_types()
            return _ok(ev)
        except Exception as exc:
            return _err(exc)

    def ct_apply_bracing_to_project(self) -> Dict[str, Any]:
        try:
            if self.snapshot is None:
                return _err("ابتدا در منوی ۱ مدل ETABS یا Snapshot را بارگذاری کنید.")
            reg = self._get_custom_types_registry()
            from design.custom_bracing import apply_custom_bracing_to_summary
            summ, info = apply_custom_bracing_to_summary(
                self.snapshot, self.config.design, reg, existing_summary=self.bracing_summary
            )
            self.bracing_summary = summ
            self.gusset_results = [g.design_result for g in summ.types if g.design_result is not None]
            self._autosave_custom_types()
            self.log.info(
                f"🚀 {len(info['applied_custom_types'])} تیپ دستی مهاربند ({info['custom_braces_count']} عضو) روی پروژه اعمال شد."
            )
            return _ok(info)
        except Exception as exc:
            return _err(exc)

    def ct_set_beam_aux_toggles(
        self,
        type_id: str,
        enable_fly_brace: bool = True,
        enable_web_stiffener: bool = True,
    ) -> Dict[str, Any]:
        """ثبت سوییچ‌های تکمیلی مهار جانبی (Fly-Brace) و سخت‌کننده عرضی جان تیر روی تیپ دستی انتخاب‌شده."""
        try:
            reg = self._get_custom_types_registry()
            tid = str(type_id or "").strip()
            if tid not in reg.types:
                return _err(f"تیپ «{tid}» یافت نشد.")
            ct = reg.types[tid]
            sp = dict(ct.spec or {})
            sp["enable_fly_brace"] = bool(enable_fly_brace)
            sp["enable_web_stiffener"] = bool(enable_web_stiffener)
            ct.spec = sp
            self._autosave_custom_types()
            return _ok({"type_id": tid, "enable_fly_brace": sp["enable_fly_brace"], "enable_web_stiffener": sp["enable_web_stiffener"]})
        except Exception as exc:
            return _err(exc)

    def ct_export_category_dxf_dialog(self, category: str = "BRACING_GUSSET") -> Dict[str, Any]:
        """دکمه مستقیم «تولید DXF همین خانواده» از صفحه تیپ‌بندی تعاملی روی پلان (ابتدا اعمال می‌کند سپس DXF می‌گیرد)."""
        try:
            if self.snapshot is None:
                return _err("ابتدا در منوی ۱ مدل ETABS یا Snapshot را بارگذاری کنید.")
            cat = str(category or "BRACING_GUSSET").strip().upper()
            reg = self._get_custom_types_registry()
            has_ct = any(ct.category == cat and (ct.member_ids or []) for ct in reg.types.values())

            if cat == "BASE_PLATE":
                if has_ct:
                    self.ct_apply_bp_to_project()
                return self.export_base_plate_dxf_dialog()
            if cat == "SIMPLE_WELDED":
                if has_ct:
                    self.ct_apply_simple_welded_to_project()
                return self.export_simple_dxf_dialog()
            if cat == "SIMPLE_BOLTED":
                if has_ct:
                    self.ct_apply_simple_bolted_to_project()
                return self.export_simple_bolted_dxf_dialog()
            if cat == "COLUMN_SPLICE":
                if has_ct:
                    self.ct_apply_col_splice_to_project()
                return self.export_column_splice_dxf_dialog()
            if cat == "CONTINUOUS_BEAM":
                if has_ct:
                    self.ct_apply_continuous_to_project()
                return self.export_continuous_dxf_dialog()
            if cat == "BRACING_GUSSET":
                if has_ct:
                    self.ct_apply_bracing_to_project()
                return self.export_bracing_dxf_dialog()

            # RIGID_MOMENT و PANEL_ZONE -> تولید فایل DXF اختصاصی S-05 یا S-06
            from reports.dxf.cad_standards import A1SheetManager, create_standard_dxf_doc
            from reports.dxf.sheet_connections import build_connection_detail_sheets, build_panel_zone_detail_sheet
            if cat == "RIGID_MOMENT":
                if has_ct:
                    self.ct_apply_rigid_to_project()
                if not self.typ_summary or not getattr(self.typ_summary, "types", None):
                    return _err("هیچ تیپ اتصال صلبی برای تولید DXF آماده نیست.")
                fpath = self._save_file_dialog(f"{self.config.project_name}_RigidConnections_S05.dxf", ("AutoCAD DXF (*.dxf)",))
                if not fpath:
                    return _ok({"cancelled": True})
                if not str(fpath).lower().endswith(".dxf"):
                    fpath = str(fpath) + ".dxf"
                doc = create_standard_dxf_doc(units_mm=True)
                mgr = A1SheetManager(doc, scale=10.0, project_name=self.config.project_name)
                n_sh = build_connection_detail_sheets(mgr, self.typ_summary, snap=self.snapshot, sheet_code_prefix="S-05")
                doc.saveas(fpath)
                return _ok({"path": str(Path(fpath).resolve()), "sheets": n_sh})

            if cat == "PANEL_ZONE":
                if has_ct:
                    self.ct_apply_pz_to_project()
                if not self.pz_results:
                    return _err("هیچ نتیجه چشمه اتصالی برای تولید DXF آماده نیست.")
                fpath = self._save_file_dialog(f"{self.config.project_name}_PanelZone_S06.dxf", ("AutoCAD DXF (*.dxf)",))
                if not fpath:
                    return _ok({"cancelled": True})
                if not str(fpath).lower().endswith(".dxf"):
                    fpath = str(fpath) + ".dxf"
                doc = create_standard_dxf_doc(units_mm=True)
                mgr = A1SheetManager(doc, scale=10.0, project_name=self.config.project_name)
                n_sh = build_panel_zone_detail_sheet(mgr, self.pz_results, sheet_code="S-06")
                doc.saveas(fpath)
                return _ok({"path": str(Path(fpath).resolve()), "sheets": n_sh})

            return _err(f"خانواده «{cat}» پشتیبانی نمی‌شود.")
        except Exception as exc:
            return _err(exc)

    # ==========================================================================
    # فاز ۹-۱: ⚡ Auto-Fix NG (اصلاح حداقلی پارامتر بحرانی) + برآورد وزن اقتصادی
    # ==========================================================================
    def ct_autofix_type(self, type_id: str) -> Dict[str, Any]:
        """اصلاح حداقلی پارامتر بحرانی یک تیپ NG بدون دست‌کاری سایر ابعاد مصوب کاربر + گزارش Δوزن."""
        try:
            if self.snapshot is None:
                return _err("ابتدا در منوی ۱ مدل ETABS یا Snapshot را بارگذاری کنید.")
            reg = self._get_custom_types_registry()
            tid = str(type_id or "").strip()
            if tid not in reg.types:
                return _err(f"تیپ «{tid}» یافت نشد.")
            ct = reg.types[tid]
            from design.custom_types_optimizer import autofix_custom_type_ng
            conn_map = self.typ_summary.beam_results if (self.typ_summary is not None and hasattr(self.typ_summary, "beam_results")) else None
            res = autofix_custom_type_ng(self.snapshot, self.config.design, ct, conn_results=conn_map)
            self._autosave_custom_types()
            self.log.info(f"⚡ Auto-Fix تیپ {tid}: {res.get('message', '')}")
            return _ok(res)
        except Exception as exc:
            return _err(exc)

    def ct_autofix_all_ng(self, category_filter: str = "ALL") -> Dict[str, Any]:
        """اصلاح حداقلی یکجای تمام تیپ‌های NG در خانواده فعال یا کل ۸ خانواده + مقایسه وزن کل."""
        try:
            if self.snapshot is None:
                return _err("ابتدا در منوی ۱ مدل ETABS یا Snapshot را بارگذاری کنید.")
            reg = self._get_custom_types_registry()
            from design.custom_types_optimizer import autofix_all_ng_custom_types
            conn_map = self.typ_summary.beam_results if (self.typ_summary is not None and hasattr(self.typ_summary, "beam_results")) else None
            res = autofix_all_ng_custom_types(
                self.snapshot, self.config.design, reg,
                category_filter=str(category_filter or "ALL"),
                conn_results=conn_map,
            )
            self._autosave_custom_types()
            self.log.info(
                f"⚡ Auto-Fix یکجا تکمیل شد: {res['fixed_count']} قبول | {res['improved_count']} بهبود | "
                f"Δوزن کل: {res['total_weight_delta_kg']:+.1f} kg ({res['total_weight_delta_pct']:+.1f}%)"
            )
            return _ok(res)
        except Exception as exc:
            return _err(exc)

    def ct_estimate_weights(self, category: str = "ALL") -> Dict[str, Any]:
        """برآورد لحظه‌ای وزن واحد و وزن کل تمام تیپ‌های دستی (برای مقایسه اقتصادی)."""
        try:
            reg = self._get_custom_types_registry()
            from design.custom_types_optimizer import estimate_custom_type_weight
            cf = str(category or "ALL").strip().upper()
            rows = []
            tot_kg = 0.0
            for ct in sorted(reg.types.values(), key=lambda x: (x.category, x.type_id)):
                if cf not in ("", "ALL") and ct.category != cf:
                    continue
                w = estimate_custom_type_weight(ct, self.snapshot)
                tot_kg += float(w.get("total_weight_kg", 0.0) or 0.0)
                rows.append({"type_id": ct.type_id, "category": ct.category, "sub_type": ct.sub_type, **w})
            return _ok({"total_weight_kg": round(tot_kg, 1), "rows": rows})
        except Exception as exc:
            return _err(exc)

    # ==========================================================================
    # فاز ۹-۲: کنترل مجدد لحظه‌ای ابعاد دستی از کشوی ویرایشگر ۳بعدی (three_viewers.js)
    # ==========================================================================
    def recheck_rigid_connection_manual(
        self,
        type_id: str,
        overrides: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """کنترل مجدد یک تیپ اتصال صلب (WFP / BFP / RBS / TREE_SPLICE) تحت ابعاد ویرایش‌شده دستی در نمایشگر ۳بعدی."""
        try:
            if self.snapshot is None or self.typ_summary is None:
                return _err("ابتدا طراحی و تیپ‌بندی اتصالات گیردار را اجرا کنید.")
            tid = str(type_id or "").strip()
            grp = next((g for g in (self.typ_summary.types or []) if g.type_id == tid), None)
            if grp is None or grp.design_result is None:
                return _err(f"تیپ اتصال صلب «{tid}» یافت نشد.")
            bm = self.snapshot.beams.get(grp.governing_beam_name)
            if bm is None:
                # fallback to first member
                bm = next((self.snapshot.beams[bn] for bn in (getattr(grp, 'member_names', None) or getattr(grp, 'member_beam_names', None) or []) if bn in self.snapshot.beams), None)
            if bm is None or bm.section is None:
                return _err(f"تیر شاخص تیپ «{tid}» در مدل یافت نشد.")

            from design.custom_rigid_moment import _check_single_rigid_beam, default_rigid_spec, normalize_rigid_spec

            ov = dict(overrides or {})
            r0 = grp.design_result
            ct = str(r0.conn_type or "WFP").upper()
            s = bm.section
            sp = default_rigid_spec(ct, s.d * 1000.0, s.bf * 1000.0, s.tf * 1000.0, s.tw * 1000.0)
            sp["ductility"] = str(r0.ductility or grp.ductility or ("IMF" if ct == "WFP" else "SMF")).upper()
            sp["capacity_design"] = True

            fl = r0.flange_connection or {}
            wb = r0.web_connection or {}
            gm = r0.geometry or {}

            def _num(k: str, fallback: float) -> float:
                v = ov.get(k, None)
                if v is None or str(v).strip() in ("", "-"):
                    return float(fallback)
                try:
                    return float(str(v).strip())
                except Exception:
                    return float(fallback)

            def _str(k: str, fallback: str) -> str:
                v = ov.get(k, None)
                if v is None or str(v).strip() in ("", "-"):
                    return str(fallback)
                return str(v).strip()

            _VALID_BOLTS = {"M16", "M20", "M22", "M24", "M27", "M30", "M36"}

            def _clean_bolt(val: Any, fallback: str = "M20") -> str:
                raw = str(val or "").split("(")[0].strip().upper()
                if raw in _VALID_BOLTS:
                    return raw
                import re as _re_b
                m_b = _re_b.search(r"M(16|20|22|24|27|30|36)", raw)
                if m_b:
                    return f"M{m_b.group(1)}"
                return fallback if fallback in _VALID_BOLTS else "M20"

            sp["bolt_grade"] = str(fl.get("bolt_grade") or getattr(self.config.design, "bolt_grade", "10.9") or "10.9").upper()
            sp["electrode"] = str(getattr(self.config.design, "electrode", "E70") or "E70").upper()
            is_st52 = (
                "52" in str(fl.get("plate_steel", ""))
                or "52" in str(wb.get("plate_steel", ""))
                or any("ST52" in str(w) for w in (r0.warnings or []))
                or float(getattr(self.config.design, "plate_fy_mpa", 240.0) or 240.0) >= 340.0
            )
            sp["plate_steel"] = "ST52" if is_st52 else "ST37"

            if ct == "RBS":
                sp["a_mm"] = _num("a_mm", gm.get("a_mm", sp["a_mm"]))
                sp["b_mm"] = _num("b_mm", gm.get("b_mm", sp["b_mm"]))
                sp["c_mm"] = _num("c_mm", gm.get("c_mm", sp["c_mm"]))
                sp["web_mode"] = str(wb.get("web_mode", sp["web_mode"]))
                sp["web_h_mm"] = float(wb.get("plate_height_mm", sp["web_h_mm"]) or sp["web_h_mm"])
                sp["web_b_mm"] = float(wb.get("plate_width_mm", sp["web_b_mm"]) or sp["web_b_mm"])
                sp["web_t_mm"] = max(6.0, _num("web_t_mm", wb.get("plate_thickness_mm", sp["web_t_mm"]) or sp["web_t_mm"]))
                sp["web_bolt_type"] = _clean_bolt(_str("web_bolt", wb.get("bolt_type", sp["web_bolt_type"])), sp["web_bolt_type"])
                w_cols = max(1, int(wb.get("bolt_cols", sp.get("web_bolt_cols", 1)) or 1))
                sp["web_bolt_cols"] = w_cols
                n_web_tot = max(2, int(round(_num("web_n", wb.get("bolt_count", sp["web_bolt_rows"] * w_cols) or (sp["web_bolt_rows"] * w_cols)))))
                sp["web_bolt_rows"] = max(2, int(round(n_web_tot / float(w_cols))))
                sp["web_s_mm"] = float(wb.get("bolt_spacing_mm", sp["web_s_mm"]) or sp["web_s_mm"])
                sp["web_le_mm"] = float(wb.get("bolt_edge_mm", sp["web_le_mm"]) or sp["web_le_mm"])
                sp["web_aw_mm"] = float(wb.get("weld_aw_mm", sp["web_aw_mm"]) or sp["web_aw_mm"])
            elif ct == "BFP":
                sp["t_plate_mm"] = max(6.0, _num("tp_mm", fl.get("plate_thickness_mm", sp["t_plate_mm"]) or sp["t_plate_mm"]))
                sp["b_top_beam_mm"] = float(fl.get("top_plate_width_beam_mm", sp["b_top_beam_mm"]) or sp["b_top_beam_mm"])
                sp["b_top_col_mm"] = float(fl.get("top_plate_width_col_mm", sp["b_top_col_mm"]) or sp["b_top_col_mm"])
                sp["b_bot_mm"] = float(fl.get("bottom_plate_width_mm", sp["b_bot_mm"]) or sp["b_bot_mm"])
                sp["L_plate_mm"] = max(120.0, _num("lp_mm", fl.get("plate_length_mm", sp["L_plate_mm"]) or sp["L_plate_mm"]))
                sp["bolt_type"] = _clean_bolt(_str("fl_bolt", fl.get("bolt_type", sp["bolt_type"])), sp["bolt_type"])
                n_tot = max(4, int(round(_num("fl_n", fl.get("total_bolt_count", sp["bolt_rows"] * 2) or (sp["bolt_rows"] * 2)))))
                sp["bolt_rows"] = max(2, int(round(n_tot / 2.0)))
                sp["s_rows_mm"] = float(fl.get("spacing_rows_mm", sp["s_rows_mm"]) or sp["s_rows_mm"])
                sp["gage_cols_mm"] = float(fl.get("gage_cols_mm", sp["gage_cols_mm"]) or sp["gage_cols_mm"])
                sp["le_long_mm"] = float(fl.get("edge_long_mm", sp["le_long_mm"]) or sp["le_long_mm"])
                sp["web_h_mm"] = float(wb.get("plate_height_mm", sp["web_h_mm"]) or sp["web_h_mm"])
                sp["web_b_mm"] = float(wb.get("plate_width_mm", sp["web_b_mm"]) or sp["web_b_mm"])
                sp["web_t_mm"] = max(6.0, _num("web_t_mm", wb.get("plate_thickness_mm", sp["web_t_mm"]) or sp["web_t_mm"]))
                sp["web_bolt_type"] = _clean_bolt(wb.get("bolt_type", sp["web_bolt_type"]), sp["web_bolt_type"])
                sp["web_bolt_rows"] = max(2, int(wb.get("bolt_rows", sp["web_bolt_rows"]) or sp["web_bolt_rows"]))
                sp["web_bolt_cols"] = max(1, int(wb.get("bolt_cols", sp["web_bolt_cols"]) or sp["web_bolt_cols"]))
                sp["web_s_mm"] = float(wb.get("bolt_spacing_mm", sp["web_s_mm"]) or sp["web_s_mm"])
                sp["web_le_mm"] = float(wb.get("bolt_edge_mm", sp["web_le_mm"]) or sp["web_le_mm"])
                sp["web_aw_mm"] = float(wb.get("weld_aw_mm", sp["web_aw_mm"]) or sp["web_aw_mm"])
            elif ct == "TREE_SPLICE":
                sp["stub_length_mm"] = _num("stub_cm", fl.get("stub_length_cm", sp["stub_length_mm"] / 10.0) or (sp["stub_length_mm"] / 10.0)) * 10.0
                sp["tp_top_mm"] = max(6.0, _num("tp_top_mm", fl.get("tp_top_mm", sp["tp_top_mm"]) or sp["tp_top_mm"]))
                sp["width_top_mm"] = float(fl.get("width_top_mm", sp["width_top_mm"]) or sp["width_top_mm"])
                sp["tp_bottom_mm"] = max(6.0, _num("tp_bot_mm", fl.get("tp_bottom_mm", sp["tp_bottom_mm"]) or sp["tp_bottom_mm"]))
                sp["width_bottom_each_mm"] = float(fl.get("width_bottom_each_mm", sp["width_bottom_each_mm"]) or sp["width_bottom_each_mm"])
                sp["bolt_type"] = _clean_bolt(_str("fl_bolt", fl.get("bolt_type", sp["bolt_type"])), sp["bolt_type"])
                n_side = max(4, int(round(_num("fl_n", fl.get("n_bolts_per_side", sp["rows_per_side"] * 2) or (sp["rows_per_side"] * 2)))))
                sp["rows_per_side"] = max(2, int(round(n_side / 2.0)))
                sp["s_bolt_mm"] = float(fl.get("spacing_s_mm", sp["s_bolt_mm"]) or sp["s_bolt_mm"])
                sp["le_bolt_mm"] = float(fl.get("edge_le_mm", sp["le_bolt_mm"]) or sp["le_bolt_mm"])
                sp["web_splice_t_mm"] = max(6.0, _num("web_t_mm", wb.get("splice_plate_thickness_mm", sp["web_splice_t_mm"]) or sp["web_splice_t_mm"]))
                sp["web_splice_h_mm"] = float(wb.get("splice_plate_height_mm", sp["web_splice_h_mm"]) or sp["web_splice_h_mm"])
                sp["web_bolt_type"] = _clean_bolt(wb.get("bolt_type", sp["web_bolt_type"]), sp["web_bolt_type"])
                sp["web_bolt_rows"] = max(2, int(wb.get("bolt_rows", sp["web_bolt_rows"]) or sp["web_bolt_rows"]))
                sp["web_bolt_cols"] = max(1, int(wb.get("bolt_cols", sp["web_bolt_cols"]) or sp["web_bolt_cols"]))
            else:  # WFP
                pt = fl.get("plate_top") or {}
                pb = fl.get("plate_bottom") or {}
                sp["t_top_mm"] = max(6.0, _num("ta_mm", pt.get("t_mm", sp["t_top_mm"]) or sp["t_top_mm"]))
                sp["b1_mm"] = float(pt.get("b1_mm", sp["b1_mm"]) or sp["b1_mm"])
                sp["b2_mm"] = float(pt.get("b2_mm", sp["b2_mm"]) or sp["b2_mm"])
                sp["lp_mm"] = float(pt.get("lp_mm", sp["lp_mm"]) or sp["lp_mm"])
                sp["t_bot_mm"] = max(6.0, _num("tb_mm", pb.get("t_mm", sp["t_bot_mm"]) or sp["t_bot_mm"]))
                sp["b3_mm"] = float(pb.get("b3_mm", sp["b3_mm"]) or sp["b3_mm"])
                sp["x_gap_bot_mm"] = float(pb.get("x_gap_mm", sp.get("x_gap_bot_mm", 20.0)) or 20.0)
                l_f = max(120.0, _num("l_final_mm", pt.get("L_final_mm", sp["L_top_mm"]) or sp["L_top_mm"]))
                sp["L_top_mm"] = l_f
                sp["L_bot_mm"] = float(pb.get("L_final_mm", l_f) or l_f) if "l_final_mm" not in ov else l_f
                sp["lw_top_mm"] = max(80.0, sp["L_top_mm"] - float(sp["lp_mm"]))
                sp["lw_bot_mm"] = max(80.0, sp["L_bot_mm"] - float(sp["x_gap_bot_mm"]))
                sp["aw_top_mm"] = max(4.0, _num("aw_top_mm", pt.get("weld_aw_mm", sp["aw_top_mm"]) or sp["aw_top_mm"]))
                sp["aw_bot_mm"] = max(4.0, _num("aw_bot_mm", pb.get("weld_aw_mm", sp["aw_bot_mm"]) or sp["aw_bot_mm"]))
                sp["web_L_mm"] = float(wb.get("length_mm", sp["web_L_mm"]) or sp["web_L_mm"])
                sp["web_awa_mm"] = float(wb.get("awa_mm", sp["web_awa_mm"]) or sp["web_awa_mm"])
                sp["web_awb_mm"] = float(wb.get("awb_mm", sp["web_awb_mm"]) or sp["web_awb_mm"])
                ang_s = _str("web_ang", wb.get("selected_profile", ""))
                import re as _re_ang
                m_a = _re_ang.search(r"L(\d+)[xX×*](\d+)", ang_s)
                if m_a:
                    sp["web_leg_mm"] = float(m_a.group(1))
                    sp["web_t_mm"] = float(m_a.group(2))
                else:
                    sp["web_leg_mm"] = float(wb.get("leg_mm", sp["web_leg_mm"]) or sp["web_leg_mm"])
                    sp["web_t_mm"] = float(wb.get("t_mm", sp["web_t_mm"]) or sp["web_t_mm"])

            sp_norm = normalize_rigid_spec(sp, sub_type=ct, d_mm=s.d * 1000.0, bf_mm=s.bf * 1000.0, tf_mm=s.tf * 1000.0, tw_mm=s.tw * 1000.0)
            res = _check_single_rigid_beam(bm, self.config.design, sp_norm, tid)
            checks_out = [c.to_dict() for c in (res.checks or [])]
            worst = max(res.checks, key=lambda c: (0 if c.is_ok else 100.0) + float(c.dcr)) if res.checks else None
            w_info = self._estimate_rigid_weight_delta(grp, bm, sp_norm, ov)
            return _ok({
                "type_id": tid,
                "conn_type": ct,
                "max_dcr": round(float(res.max_dcr), 3),
                "is_ok": bool(res.all_checks_ok),
                "governing_check": worst.name if worst else "-",
                "checks": checks_out,
                "warnings": list(res.warnings or []),
                "design": res.to_dict(),
                "member_count": int(getattr(grp, "member_count", 0) or len(getattr(grp, "member_names", []) or [])),
                "weight": w_info,
            })
        except Exception as exc:
            return _err(exc)

    def save_rigid_connection_manual(
        self,
        type_id: str,
        overrides: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """ذخیره ابعاد ویرایش‌شده دستی از کشوی ۳بعدی روی تیپ اتصال صلب و انتشار روی کل اعضای تیپ (برای جدول، Word، Excel، DXF و Tekla)."""
        try:
            if self.snapshot is None or self.typ_summary is None:
                return _err("ابتدا طراحی و تیپ‌بندی اتصالات گیردار را اجرا کنید.")
            tid = str(type_id or "").strip()
            grp = next((g for g in (self.typ_summary.types or []) if g.type_id == tid), None)
            if grp is None or grp.design_result is None:
                return _err(f"تیپ اتصال صلب «{tid}» یافت نشد.")
            bm = self.snapshot.beams.get(grp.governing_beam_name)
            if bm is None:
                m_names = getattr(grp, "member_names", None) or []
                bm = next((self.snapshot.beams[bn] for bn in m_names if bn in self.snapshot.beams), None)
            if bm is None or bm.section is None:
                return _err(f"تیر شاخص تیپ «{tid}» در مدل یافت نشد.")

            before_dcr = round(float(grp.design_result.max_dcr), 3)
            rec = self.recheck_rigid_connection_manual(tid, overrides)
            if not rec.get("ok"):
                return rec

            d_rec = rec["data"]
            des_dict = d_rec.get("design") or {}
            r_old = grp.design_result
            r_old.flange_connection = dict(des_dict.get("flange_connection") or r_old.flange_connection)
            r_old.web_connection = dict(des_dict.get("web_connection") or r_old.web_connection)
            r_old.geometry = dict(des_dict.get("geometry") or r_old.geometry)
            from design.base import CheckItem
            new_checks = []
            for ck in (d_rec.get("checks") or []):
                new_checks.append(CheckItem(
                    name=str(ck.get("name", "")),
                    clause=str(ck.get("clause", "")),
                    demand=float(ck.get("demand", 0.0) or 0.0),
                    capacity=float(ck.get("capacity", 0.0) or 0.0),
                    unit=str(ck.get("unit", "")),
                    formula=str(ck.get("formula", "") or ""),
                    passed=(ck.get("passed") if "passed" in ck else bool(ck.get("is_ok", True))),
                ))
            if new_checks:
                r_old.checks = new_checks
            r_old.warnings = list(d_rec.get("warnings") or r_old.warnings)
            if "ویرایش دستی از نمای ۳بعدی (ذخیره‌شده)" not in r_old.warnings:
                r_old.warnings.append("ویرایش دستی از نمای ۳بعدی (ذخیره‌شده)")

            for bn in (getattr(grp, "member_names", None) or []):
                if bn in self.typ_summary.beam_results:
                    self.typ_summary.beam_results[bn] = r_old

            after_dcr = round(float(r_old.max_dcr), 3)
            self.log.info(f"💾 ابعاد دستی تیپ {tid} از کشوی ۳بعدی ذخیره شد (D/C: {before_dcr:.3f} → {after_dcr:.3f})")
            return _ok({
                "type_id": tid,
                "before_dcr": before_dcr,
                "after_dcr": after_dcr,
                "is_ok": bool(r_old.all_checks_ok),
                "governing_check": d_rec.get("governing_check", "-"),
                "checks": d_rec.get("checks", []),
                "typification": self._serialize_typification_summary(),
            })
        except Exception as exc:
            return _err(exc)

    # ==========================================================================
    # فاز ۹-۴: داشبورد و نوار سلامت کل پروژه (Project Health & Readiness Summary)
    # ==========================================================================
    def get_project_health_summary(self) -> Dict[str, Any]:
        """تجمیع لحظه‌ای وضعیت تمام ۱۲ ماژول مهندسی (تعداد OK/NG، Max D/C، تناژ فولاد و نقاط بحرانی NG)."""
        try:
            snap = self.snapshot
            has_model = snap is not None
            model_name = str(getattr(snap, "model_filename", "") or getattr(self.config, "project_name", "") or "بدون مدل")
            if "\\" in model_name:
                model_name = model_name.split("\\")[-1]
            elif "/" in model_name:
                model_name = model_name.split("/")[-1]

            modules: List[Dict[str, Any]] = []
            ng_hotspots: List[Dict[str, Any]] = []

            def _add_mod(
                mid: str, title_fa: str, page: str, sub_tab: str,
                total: int, ok_c: int, ng_c: int, max_dcr: float,
                weight_kg: float = 0.0, subtitle: str = "", ran: bool = False,
            ) -> None:
                status = "IDLE" if not ran else ("OK" if ng_c == 0 else "NG")
                modules.append({
                    "id": mid,
                    "title_fa": title_fa,
                    "page": page,
                    "sub_tab": sub_tab,
                    "ran": ran,
                    "status": status,
                    "total": int(total),
                    "ok_count": int(ok_c),
                    "ng_count": int(ng_c),
                    "max_dcr": round(float(max_dcr or 0.0), 3),
                    "weight_kg": round(float(weight_kg or 0.0), 1),
                    "subtitle": subtitle,
                })

            # ۱. اتصالات صلب (Rigid Moment)
            if self.typ_summary is not None and getattr(self.typ_summary, "types", None) is not None:
                ts = list(self.typ_summary.types or [])
                ok_c = sum(1 for g in ts if g.design_result and g.design_result.all_checks_ok)
                ng_c = len(ts) - ok_c
                md = max((float(g.design_result.max_dcr) for g in ts if g.design_result), default=0.0)
                rigid_wt_kg = self._estimate_typ_summary_weight_kg(ts)
                _add_mod("rigid", "اتصالات صلب (WFP/BFP/RBS)", "design", "des-rigid", len(ts), ok_c, ng_c, md, rigid_wt_kg,
                         f"{getattr(self.typ_summary, 'total_beams_designed', 0)} تیر گیردار", ran=True)
                for g in ts:
                    if g.design_result and not g.design_result.all_checks_ok:
                        ng_hotspots.append({
                            "module_id": "rigid", "module_fa": "اتصال صلب",
                            "item_id": g.type_id, "label": f"{g.type_id} ({g.beam_section})",
                            "dcr": round(float(g.design_result.max_dcr), 3),
                            "page": "design", "sub_tab": "des-rigid", "category": "",
                        })
            else:
                _add_mod("rigid", "اتصالات صلب (WFP/BFP/RBS)", "design", "des-rigid", 0, 0, 0, 0.0, 0.0, "اجرا نشده", ran=False)

            # ۲. اتصالات مفصلی جوشی
            if self.simple_summary is not None and getattr(self.simple_summary, "types", None) is not None:
                ts = list(self.simple_summary.types or [])
                ok_c = int(getattr(self.simple_summary, "passed_types", 0) or 0)
                ng_c = int(getattr(self.simple_summary, "failed_types", max(0, len(ts) - ok_c)) or 0)
                md = max((float(getattr(getattr(g, "design_result", None), "max_dcr", 0.0) or 0.0) for g in ts), default=0.0)
                _add_mod("simple_welded", "اتصالات مفصلی جوشی", "design", "des-simple", len(ts), ok_c, ng_c, md, 0.0,
                         f"{getattr(self.simple_summary, 'total_pinned_ends', 0)} انتهای مفصلی", ran=True)
                for g in ts:
                    dr = getattr(g, "design_result", None)
                    if dr is not None and not getattr(dr, "all_checks_ok", True):
                        ng_hotspots.append({
                            "module_id": "simple_welded", "module_fa": "مفصلی جوشی",
                            "item_id": g.type_id, "label": f"{g.type_id} ({getattr(g, 'beam_section', '')})",
                            "dcr": round(float(getattr(dr, "max_dcr", 0.0) or 0.0), 3),
                            "page": "design", "sub_tab": "des-simple", "category": "",
                        })
            else:
                _add_mod("simple_welded", "اتصالات مفصلی جوشی", "design", "des-simple", 0, 0, 0, 0.0, 0.0, "اجرا نشده", ran=False)

            # ۳. اتصالات مفصلی پیچی
            if self.simple_bolted_summary is not None and getattr(self.simple_bolted_summary, "types", None) is not None:
                ts = list(self.simple_bolted_summary.types or [])
                ok_c = int(getattr(self.simple_bolted_summary, "passed_types", 0) or 0)
                ng_c = int(getattr(self.simple_bolted_summary, "failed_types", max(0, len(ts) - ok_c)) or 0)
                md = max((float(getattr(getattr(g, "design_result", None), "max_dcr", 0.0) or 0.0) for g in ts), default=0.0)
                _add_mod("simple_bolted", "اتصالات مفصلی پیچی", "design", "des-bolted", len(ts), ok_c, ng_c, md, 0.0,
                         f"{getattr(self.simple_bolted_summary, 'total_pinned_ends', 0)} انتهای پیچی", ran=True)
                for g in ts:
                    dr = getattr(g, "design_result", None)
                    if dr is not None and not getattr(dr, "all_checks_ok", True):
                        ng_hotspots.append({
                            "module_id": "simple_bolted", "module_fa": "مفصلی پیچی",
                            "item_id": g.type_id, "label": f"{g.type_id} ({getattr(g, 'beam_section', '')})",
                            "dcr": round(float(getattr(dr, "max_dcr", 0.0) or 0.0), 3),
                            "page": "design", "sub_tab": "des-bolted", "category": "",
                        })
            else:
                _add_mod("simple_bolted", "اتصالات مفصلی پیچی", "design", "des-bolted", 0, 0, 0, 0.0, 0.0, "اجرا نشده", ran=False)

            # ۴. تیر پیوسته روی تیر
            if self.continuous_summary is not None and getattr(self.continuous_summary, "types", None) is not None:
                ts = list(self.continuous_summary.types or [])
                ok_c = int(getattr(self.continuous_summary, "ok_types", 0) or 0)
                ng_c = int(getattr(self.continuous_summary, "ng_types", max(0, len(ts) - ok_c)) or 0)
                md = max((float(getattr(getattr(g, "design_result", None), "max_dcr", 0.0) or 0.0) for g in ts), default=0.0)
                _add_mod("continuous", "تیر پیوسته (ALT1/ALT2)", "design", "des-continuous", len(ts), ok_c, ng_c, md, 0.0,
                         f"{getattr(self.continuous_summary, 'total_crossings', 0)} تقاطع", ran=True)
                for g in ts:
                    dr = getattr(g, "design_result", None)
                    if dr is not None and not getattr(dr, "all_checks_ok", getattr(dr, "is_ok", True)):
                        ng_hotspots.append({
                            "module_id": "continuous", "module_fa": "تیر پیوسته",
                            "item_id": g.type_id, "label": f"{g.type_id} ({getattr(g, 'cross_section', '')})",
                            "dcr": round(float(getattr(dr, "max_dcr", 0.0) or 0.0), 3),
                            "page": "design", "sub_tab": "des-continuous", "category": "",
                        })
            else:
                _add_mod("continuous", "تیر پیوسته (ALT1/ALT2)", "design", "des-continuous", 0, 0, 0, 0.0, 0.0, "اجرا نشده", ran=False)

            # ۵. کف‌ستون (Base Plate)
            if self.base_plate_summary is not None and getattr(self.base_plate_summary, "types", None) is not None:
                ts = list(self.base_plate_summary.types or [])
                ok_c = sum(1 for g in ts if g.design_result and getattr(g.design_result, "all_checks_ok", getattr(g.design_result, "is_ok", True)))
                ng_c = len(ts) - ok_c
                md = max((float(getattr(g.design_result, "max_dcr", 0.0) or 0.0) for g in ts if g.design_result), default=0.0)
                wt = float(getattr(self.base_plate_summary, "total_steel_weight_kg", 0.0) or 0.0)
                _add_mod("base_plate", "کف‌ستون (Base Plate)", "baseplate", "", len(ts), ok_c, ng_c, md, wt,
                         f"{getattr(self.base_plate_summary, 'total_base_columns', 0)} ستون پایه", ran=True)
                for g in ts:
                    dr = g.design_result
                    if dr is not None and not getattr(dr, "all_checks_ok", getattr(dr, "is_ok", True)):
                        ng_hotspots.append({
                            "module_id": "base_plate", "module_fa": "کف‌ستون",
                            "item_id": g.type_id, "label": f"{g.type_id} ({g.section_name})",
                            "dcr": round(float(getattr(dr, "max_dcr", 0.0) or 0.0), 3),
                            "page": "baseplate", "sub_tab": "", "category": "",
                        })
            else:
                _add_mod("base_plate", "کف‌ستون (Base Plate)", "baseplate", "", 0, 0, 0, 0.0, 0.0, "اجرا نشده", ran=False)

            # ۶. وصله ستون‌ها (Column Splice)
            if self.column_splice_summary is not None and getattr(self.column_splice_summary, "types", None) is not None:
                ts = list(self.column_splice_summary.types or [])
                ok_c = sum(1 for g in ts if g.design_result and getattr(g.design_result, "all_checks_ok", getattr(g.design_result, "is_ok", True)))
                ng_c = len(ts) - ok_c
                md = max((float(getattr(g.design_result, "max_dcr", 0.0) or 0.0) for g in ts if g.design_result), default=0.0)
                wt = float(getattr(self.column_splice_summary, "total_steel_weight_kg", 0.0) or 0.0)
                _add_mod("col_splice", "وصله ستون (Column Splice)", "colsplice", "", len(ts), ok_c, ng_c, md, wt,
                         f"{getattr(self.column_splice_summary, 'total_splices', 0)} محل وصله", ran=True)
                for g in ts:
                    dr = g.design_result
                    if dr is not None and not getattr(dr, "all_checks_ok", getattr(dr, "is_ok", True)):
                        ng_hotspots.append({
                            "module_id": "col_splice", "module_fa": "وصله ستون",
                            "item_id": g.type_id, "label": f"{g.type_id} ({g.bot_section}→{g.top_section})",
                            "dcr": round(float(getattr(dr, "max_dcr", 0.0) or 0.0), 3),
                            "page": "colsplice", "sub_tab": "", "category": "",
                        })
            else:
                _add_mod("col_splice", "وصله ستون (Column Splice)", "colsplice", "", 0, 0, 0, 0.0, 0.0, "اجرا نشده", ran=False)

            # ۷. مهاربندها و ورق گاست (Bracing)
            if self.bracing_summary is not None and getattr(self.bracing_summary, "types", None) is not None:
                ts = list(self.bracing_summary.types or [])
                ok_c = sum(1 for g in ts if g.design_result and getattr(g.design_result, "is_ok", True))
                ng_c = len(ts) - ok_c
                md = max((float(getattr(g.design_result, "max_dcr", 0.0) or 0.0) for g in ts if g.design_result), default=0.0)
                wt = float(getattr(self.bracing_summary, "total_steel_weight_kg", 0.0) or 0.0)
                _add_mod("bracing", "مهاربند و گاست (SCBF/OCBF)", "bracing", "", len(ts), ok_c, ng_c, md, wt,
                         f"{getattr(self.bracing_summary, 'total_connections', 0)} اتصال مهاربند", ran=True)
                for g in ts:
                    dr = g.design_result
                    if dr is not None and not getattr(dr, "is_ok", True):
                        ng_hotspots.append({
                            "module_id": "bracing", "module_fa": "مهاربند",
                            "item_id": g.type_id, "label": f"{g.type_id} ({g.brace_section})",
                            "dcr": round(float(getattr(dr, "max_dcr", 0.0) or 0.0), 3),
                            "page": "bracing", "sub_tab": "", "category": "",
                        })
            else:
                _add_mod("bracing", "مهاربند و گاست (SCBF/OCBF)", "bracing", "", 0, 0, 0, 0.0, 0.0, "اجرا نشده", ran=False)

            # ۸. ستون قوی - تیر ضعیف (SCWB)
            if self.scwb_results:
                tot = len(self.scwb_results)
                ok_c = sum(1 for r in self.scwb_results if getattr(r, "overall_ok", True))
                ng_c = tot - ok_c
                # در SCWB نسبت زیر 1.0 بحرانی است؛ معادل D/C = 1 / ratio_min
                worst_dcr = 0.0
                for r in self.scwb_results:
                    for dr in (getattr(r, "dir_x", None), getattr(r, "dir_y", None)):
                        if dr is not None and getattr(dr, "ratio", None) is not None and float(dr.ratio) > 1e-4:
                            worst_dcr = max(worst_dcr, 1.0 / float(dr.ratio))
                _add_mod("scwb", "ستون قوی - تیر ضعیف (SCWB)", "scwb", "", tot, ok_c, ng_c, worst_dcr, 0.0,
                         f"{tot} گره قاب خمشی", ran=True)
            else:
                _add_mod("scwb", "ستون قوی - تیر ضعیف (SCWB)", "scwb", "", 0, 0, 0, 0.0, 0.0, "اجرا نشده", ran=False)

            # ۹. چشمه اتصال (Panel Zone)
            if self.pz_results:
                tot = len(self.pz_results)
                need_dp = sum(1 for r in self.pz_results if (getattr(r, "max_t_doubler_x_mm", 0.0) > 0 or getattr(r, "max_t_doubler_y_mm", 0.0) > 0))
                md = 0.0
                for r in self.pz_results:
                    for dr in (getattr(r, "dir_x", None), getattr(r, "dir_y", None)):
                        if dr is not None:
                            md = max(md, float(getattr(dr, "pz_dcr", getattr(dr, "dcr_after", getattr(dr, "dcr", 0.0))) or 0.0))
                _add_mod("panel_zone", "چشمه اتصال (Panel Zone)", "panelzone", "", tot, tot, 0, md, 0.0,
                         f"{need_dp} گره با ورق مضاعف", ran=True)
            else:
                _add_mod("panel_zone", "چشمه اتصال (Panel Zone)", "panelzone", "", 0, 0, 0, 0.0, 0.0, "اجرا نشده", ran=False)

            # ۱۰. مهار جانبی تیرها (Fly-Brace)
            if self.beam_bracing_results:
                tot = len(self.beam_bracing_results)
                ok_c = sum(1 for r in self.beam_bracing_results if getattr(r, "all_checks_ok", getattr(r, "is_ok", True)))
                ng_c = tot - ok_c
                md = max((float(getattr(r, "max_dcr", 0.0) or 0.0) for r in self.beam_bracing_results), default=0.0)
                _add_mod("beam_bracing", "مهار جانبی (Fly-Brace)", "beambracing", "", tot, ok_c, ng_c, md, 0.0,
                         f"{tot} تیر بررسی‌شده", ran=True)
            else:
                _add_mod("beam_bracing", "مهار جانبی (Fly-Brace)", "beambracing", "", 0, 0, 0, 0.0, 0.0, "اجرا نشده", ran=False)

            # ۱۱. سقف مختلط و ستون CFT
            if self.composite_floor_report is not None:
                sd = self.composite_floor_report.summary_dict()
                tot = int(sd.get("beams_total", 0) or 0) + int(sd.get("cft_total", 0) or 0)
                ok_c = int(sd.get("beams_ok", 0) or 0) + int(sd.get("cft_ok", 0) or 0)
                ng_c = max(0, tot - ok_c)
                md = max(
                    max((float(getattr(b, "max_dcr", getattr(b, "dcr_const", 0.0)) or 0.0) for b in (self.composite_floor_report.beams or [])), default=0.0),
                    max((float(getattr(c, "max_dcr", 0.0) or 0.0) for c in (self.composite_floor_report.cft_columns or [])), default=0.0),
                )
                _add_mod("composite", "سقف مختلط و ستون CFT", "composite", "", tot, ok_c, ng_c, md, 0.0,
                         f"{sd.get('beams_total', 0)} تیر + {sd.get('cft_total', 0)} ستون CFT", ran=True)
            else:
                _add_mod("composite", "سقف مختلط و ستون CFT", "composite", "", 0, 0, 0, 0.0, 0.0, "اجرا نشده", ran=False)

            # ۱۲. تیپ‌بندی دستی روی پلان (کل ۸ خانواده + برآورد وزن اقتصادی)
            reg = self._get_custom_types_registry()
            ct_list = list(reg.types.values()) if reg else []
            ct_weight_kg = 0.0
            if ct_list:
                from design.custom_types_optimizer import estimate_custom_type_weight
                ok_c = 0
                ng_c = 0
                md = 0.0
                for ct in ct_list:
                    w_i = estimate_custom_type_weight(ct, snap)
                    ct_weight_kg += float(w_i.get("total_weight_kg", 0.0) or 0.0)
                    aud = dict(ct.audit_summary or {})
                    if aud.get("checked_count"):
                        d_i = float(aud.get("max_dcr", 0.0) or 0.0)
                        md = max(md, d_i)
                        if aud.get("is_ok"):
                            ok_c += 1
                        else:
                            ng_c += 1
                            ng_hotspots.append({
                                "module_id": "custom_types", "module_fa": f"دستی ({ct.category})",
                                "item_id": ct.type_id, "label": f"{ct.type_id} [{ct.sub_type}]",
                                "dcr": round(d_i, 3),
                                "page": "custom-types", "sub_tab": "", "category": ct.category,
                            })
                    else:
                        ok_c += 1  # تعریف‌شده ولی هنوز کنترل نشده
                _add_mod("custom_types", "تیپ‌بندی دستی پلان (۸ خانواده)", "custom-types", "", len(ct_list), ok_c, ng_c, md, ct_weight_kg,
                         f"{len(ct_list)} تیپ دستی تعریف‌شده", ran=True)
            else:
                _add_mod("custom_types", "تیپ‌بندی دستی پلان (۸ خانواده)", "custom-types", "", 0, 0, 0, 0.0, 0.0, "تیپی تعریف نشده", ran=False)

            # مرتب‌سازی نقاط بحرانی NG بر اساس بیشترین D/C
            ng_hotspots.sort(key=lambda x: -float(x.get("dcr", 0.0) or 0.0))

            ran_mods = [m for m in modules if m["ran"]]
            ok_mods = [m for m in ran_mods if m["status"] == "OK"]
            ng_mods = [m for m in ran_mods if m["status"] == "NG"]
            tot_ng_items = sum(int(m["ng_count"]) for m in ran_mods)
            overall_max_dcr = round(max((float(m["max_dcr"]) for m in ran_mods), default=0.0), 3)

            bom_net_kg = float(getattr(self.bom_report, "total_net_plate_kg", 0.0) or 0.0) if self.bom_report else 0.0
            bom_gross_kg = float(getattr(self.bom_report, "total_gross_plate_kg", 0.0) or 0.0) if self.bom_report else 0.0
            sum_mod_wt = sum(float(m["weight_kg"]) for m in modules)
            est_weight_kg = round(max(bom_net_kg, sum_mod_wt), 1)

            return _ok({
                "has_model": has_model,
                "model_name": model_name,
                "beams_total": len(snap.beams) if snap else 0,
                "columns_total": len(snap.columns) if snap else 0,
                "braces_total": len(snap.braces) if snap else 0,
                "stories_count": len(getattr(snap, "stories", []) or []) if snap else 0,
                "modules_total": len(modules),
                "modules_active": len(ran_mods),
                "modules_ok": len(ok_mods),
                "modules_ng": len(ng_mods),
                "readiness_pct": round((len(ran_mods) / max(1, len(modules))) * 100.0, 0),
                "total_ng_items": int(tot_ng_items),
                "overall_max_dcr": overall_max_dcr,
                "estimated_weight_kg": est_weight_kg,
                "bom_net_kg": round(bom_net_kg, 1),
                "bom_gross_kg": round(bom_gross_kg, 1),
                "modules": modules,
                "ng_hotspots": ng_hotspots[:12],
                "baseline_diff": self._compute_baseline_diff_from_health({
                    "modules_active": len(ran_mods),
                    "modules_ok": len(ok_mods),
                    "modules_ng": len(ng_mods),
                    "total_ng_items": int(tot_ng_items),
                    "overall_max_dcr": overall_max_dcr,
                    "estimated_weight_kg": est_weight_kg,
                    "modules": modules,
                }),
            })
        except Exception as exc:
            return _err(exc)

    # ==========================================================================
    # فاز ۱۰-۱: موتور اجرای یک‌کلیکه کل طراحی‌های پروژه (Run All Enterprise Pipeline)
    # ==========================================================================
    def run_pipeline_step(self, step_id: str) -> Dict[str, Any]:
        """اجرای منفرد یک مرحله از پایپ‌لاین جامع برای نمایش پیشرفت زنده در داشبورد سلامت پروژه."""
        import time as _t_pipe
        t0 = _t_pipe.perf_counter()
        sid = str(step_id or "").strip().lower()
        try:
            if self.snapshot is None:
                return _err("ابتدا مدل ETABS را استخراج یا Snapshot آفلاین بارگذاری کنید.")
            if sid == "rigid":
                r = self.run_connection_design({})
                msg = f"{len(self.typ_summary.types)} تیپ صلب" if (r.get("ok") and self.typ_summary) else r.get("error", "")
            elif sid == "simple_welded":
                r = self.run_simple_connection_design({})
                msg = f"{len(self.simple_summary.types)} تیپ مفصلی جوشی" if (r.get("ok") and self.simple_summary) else r.get("error", "")
            elif sid == "simple_bolted":
                r = self.run_simple_bolted_design({})
                msg = f"{len(self.simple_bolted_summary.types)} تیپ مفصلی پیچی" if (r.get("ok") and self.simple_bolted_summary) else r.get("error", "")
            elif sid == "continuous":
                r = self.run_continuous_beam_design({})
                msg = f"{len(self.continuous_summary.types)} تیپ تیر پیوسته" if (r.get("ok") and self.continuous_summary) else r.get("error", "")
            elif sid == "base_plate":
                r = self.run_base_plate_design({})
                msg = f"{len(self.base_plate_summary.types)} تیپ کف‌ستون" if (r.get("ok") and self.base_plate_summary) else r.get("error", "")
            elif sid == "col_splice":
                r = self.run_column_splice_design({})
                msg = f"{len(self.column_splice_summary.types)} تیپ وصله ستون" if (r.get("ok") and self.column_splice_summary) else r.get("error", "")
            elif sid == "bracing":
                r = self.run_bracing_design_and_typify({}, "ALL")
                msg = f"{len(self.bracing_summary.types)} تیپ مهاربند" if (r.get("ok") and self.bracing_summary) else r.get("error", "")
            elif sid == "scwb":
                r = self.run_scwb_check(1.0)
                msg = f"{len(self.scwb_results)} گره SCWB" if r.get("ok") else r.get("error", "")
            elif sid == "panel_zone":
                r = self.run_panel_zone_check(False)
                msg = f"{len(self.pz_results)} گره چشمه اتصال" if r.get("ok") else r.get("error", "")
            elif sid == "beam_bracing":
                r = self.run_beam_bracing_scan({})
                msg = f"{len(self.beam_bracing_results)} تیر مهار جانبی" if r.get("ok") else r.get("error", "")
            elif sid == "bom":
                r = self.run_bom_and_nesting("6000x1500", True)
                msg = (
                    f"{round(float(self.bom_report.total_net_plate_kg), 1)} kg ورق"
                    if (r.get("ok") and self.bom_report) else r.get("error", "")
                )
            else:
                return _err(f"مرحله ناشناخته در پایپ‌لاین: {sid}")

            elapsed = round(_t_pipe.perf_counter() - t0, 2)
            health = self.get_project_health_summary().get("data")
            return _ok({
                "step_id": sid,
                "step_ok": bool(r.get("ok")),
                "message": str(msg or ""),
                "elapsed_s": elapsed,
                "payload": r.get("data") if r.get("ok") else None,
                "health": health,
            })
        except Exception as exc:
            return _err(exc)

    def run_full_project_pipeline(self, steps: Optional[List[str]] = None) -> Dict[str, Any]:
        """اجرای کامل و یک‌کلیکه پایپ‌لاین طراحی و کنترل کل پروژه (قابل استفاده در GUI و تست خودکار)."""
        import time as _t_pipe
        if self.snapshot is None:
            return _err("ابتدا مدل ETABS را استخراج یا Snapshot آفلاین بارگذاری کنید.")
        default_steps = [
            "rigid", "simple_welded", "simple_bolted", "continuous",
            "base_plate", "col_splice", "bracing", "scwb", "panel_zone", "beam_bracing", "bom",
        ]
        seq = list(steps) if steps else default_steps
        t_all = _t_pipe.perf_counter()
        results: List[Dict[str, Any]] = []
        ok_steps = 0
        for sid in seq:
            rs = self.run_pipeline_step(sid)
            if rs.get("ok") and rs["data"].get("step_ok"):
                ok_steps += 1
                results.append({
                    "step_id": sid, "ok": True,
                    "elapsed_s": rs["data"]["elapsed_s"], "message": rs["data"]["message"],
                })
            else:
                results.append({
                    "step_id": sid, "ok": False,
                    "elapsed_s": rs.get("data", {}).get("elapsed_s", 0.0) if rs.get("ok") else 0.0,
                    "message": rs.get("error") or rs.get("data", {}).get("message", "خطا"),
                })
        total_s = round(_t_pipe.perf_counter() - t_all, 2)
        health = self.get_project_health_summary().get("data")
        self.log.info(f"🚀 پایپ‌لاین یک‌کلیکه کل پروژه تکمیل شد: {ok_steps}/{len(seq)} مرحله موفق در {total_s:.2f}s")
        return _ok({
            "steps_total": len(seq),
            "steps_ok": ok_steps,
            "total_elapsed_s": total_s,
            "steps": results,
            "health": health,
        })

    # ==========================================================================
    # فاز ۱۰-۳: جست‌وجوی مستقیم شناسه تیپ‌ها و اعضای سازه برای پالت Ctrl+K
    # ==========================================================================
    def search_project_entities(self, query: str = "", limit: int = 12) -> Dict[str, Any]:
        """جست‌وجوی سریع (<10ms) بین تمام تیپ‌های طراحی‌شده (صلب/مفصلی/کف‌ستون/وصله/مهاربند/دستی) و اعضای مدل (تیر/ستون/مهاربند)."""
        try:
            q = str(query or "").strip().lower()
            lim = max(1, min(30, int(limit or 12)))
            if len(q) < 1:
                return _ok({"query": q, "items": []})

            scored: List[Tuple[int, Dict[str, Any]]] = []

            def _rank(primary: str, hay: str) -> int:
                p_l = primary.lower()
                if p_l == q:
                    return 0
                if p_l.startswith(q):
                    return 1
                if q in p_l:
                    return 2
                if q in hay.lower():
                    return 3
                return 99

            # ۱) تیپ‌های طراحی‌شده در تمام ماژول‌ها (اولویت بالا)
            def _scan_types(summary_obj: Any, mod_id: str, mod_fa: str, page: str, sub_tab: str, sec_attr: str = "beam_section") -> None:
                if summary_obj is None:
                    return
                for g in (getattr(summary_obj, "types", None) or []):
                    tid = str(getattr(g, "type_id", "") or "")
                    sec = str(getattr(g, sec_attr, getattr(g, "section_name", "")) or "")
                    ct = str(getattr(g, "conn_type", getattr(g, "topology_kind", "")) or "")
                    hay = f"{tid} {sec} {ct} {mod_fa}"
                    rk = _rank(tid, hay)
                    if rk >= 99:
                        continue
                    dr = getattr(g, "design_result", None)
                    dcr = round(float(getattr(dr, "max_dcr", 0.0) or 0.0), 3) if dr else 0.0
                    is_ok = bool(getattr(dr, "all_checks_ok", getattr(dr, "is_ok", True))) if dr else True
                    cnt = int(getattr(g, "member_count", 0) or len(getattr(g, "member_names", []) or []))
                    scored.append((rk, {
                        "entity_kind": "TYPE",
                        "module_id": mod_id,
                        "module_fa": mod_fa,
                        "id": tid,
                        "label": f"{tid} ({sec})" if sec else tid,
                        "meta": f"{mod_fa} · {cnt} عضو" + (f" · {ct}" if ct else ""),
                        "dcr": dcr,
                        "is_ok": is_ok,
                        "page": page,
                        "sub_tab": sub_tab,
                        "category": "",
                        "story": "",
                        "assigned_type": tid,
                        "focus_beam_name": "",
                    }))

            _scan_types(self.typ_summary, "rigid", "اتصال صلب", "design", "des-rigid", "beam_section")
            _scan_types(self.simple_summary, "simple_welded", "مفصلی جوشی", "design", "des-simple", "beam_section")
            _scan_types(self.simple_bolted_summary, "simple_bolted", "مفصلی پیچی", "design", "des-bolted", "beam_section")
            _scan_types(self.continuous_summary, "continuous", "تیر پیوسته", "design", "des-continuous", "cross_section")
            _scan_types(self.base_plate_summary, "base_plate", "کف‌ستون", "baseplate", "", "section_name")
            _scan_types(self.column_splice_summary, "col_splice", "وصله ستون", "colsplice", "", "bot_section")
            _scan_types(self.bracing_summary, "bracing", "مهاربند", "bracing", "", "brace_section")

            # ۲) تیپ‌های دستی روی پلان (فاز ۷ و ۸-۵)
            reg = self._get_custom_types_registry()
            if reg and reg.types:
                for ct in reg.types.values():
                    tid = str(ct.type_id or "")
                    hay = f"{tid} {ct.category} {ct.sub_type}"
                    rk = _rank(tid, hay)
                    if rk >= 99:
                        continue
                    aud = dict(ct.audit_summary or {})
                    dcr = round(float(aud.get("max_dcr", 0.0) or 0.0), 3)
                    is_ok = bool(aud.get("is_ok", True)) if aud.get("checked_count") else True
                    scored.append((rk, {
                        "entity_kind": "TYPE",
                        "module_id": "custom_types",
                        "module_fa": f"دستی ({ct.category})",
                        "id": tid,
                        "label": f"{tid} [{ct.sub_type}]",
                        "meta": f"تیپ دستی {ct.category} · {len(ct.member_ids or [])} عضو",
                        "dcr": dcr,
                        "is_ok": is_ok,
                        "page": "custom-types",
                        "sub_tab": "",
                        "category": ct.category,
                        "story": "",
                        "assigned_type": tid,
                        "focus_beam_name": "",
                    }))

            # ۳) اعضای سازه در مدل (ستون‌ها، تیرها، مهاربندها)
            snap = self.snapshot
            if snap is not None:
                beam_map = getattr(self.typ_summary, "beam_to_type_id", {}) if self.typ_summary else {}
                bp_map = getattr(self.base_plate_summary, "col_to_type_id", {}) if self.base_plate_summary else {}
                br_map = getattr(self.bracing_summary, "brace_to_type_id", {}) if self.bracing_summary else {}

                # جست‌وجوی ستون‌ها
                col_hits = 0
                for cid, col in snap.columns.items():
                    lbl = col.label or cid
                    st_s = col.story or ""
                    sec_s = col.section_name or ""
                    if q not in lbl.lower() and q not in cid.lower() and q not in sec_s.lower() and q not in st_s.lower():
                        continue
                    tag = f"{st_s}:{lbl}"
                    hay = f"{cid} {lbl} {tag} {sec_s} {st_s}"
                    rk = min(_rank(lbl, hay), _rank(cid, hay), _rank(tag, hay))
                    if rk >= 99:
                        continue
                    asgn = str(bp_map.get(cid, "") or "")
                    scored.append((rk + 10, {
                        "entity_kind": "COLUMN",
                        "module_id": "floorplan",
                        "module_fa": "ستون",
                        "id": str(cid),
                        "label": f"{lbl} ({col.story})",
                        "meta": f"ستون {col.section_name} · L={round(float(col.length_real or col.length_geom or 0.0), 2)}m" + (f" · {asgn}" if asgn else ""),
                        "dcr": 0.0,
                        "is_ok": True,
                        "page": "floorplan",
                        "sub_tab": "",
                        "category": "BASE_PLATE",
                        "story": str(col.story or ""),
                        "assigned_type": asgn,
                        "focus_beam_name": "",
                    }))
                    col_hits += 1
                    if col_hits >= 25 and rk >= 2:
                        break

                # جست‌وجوی تیرها
                bm_hits = 0
                for bid, bm in snap.beams.items():
                    lbl = bm.label or bid
                    st_s = bm.story or ""
                    sec_s = bm.section_name or ""
                    if q not in lbl.lower() and q not in bid.lower() and q not in sec_s.lower() and q not in st_s.lower():
                        continue
                    tag = f"{st_s}:{lbl}"
                    hay = f"{bid} {lbl} {tag} {sec_s} {st_s}"
                    rk = min(_rank(lbl, hay), _rank(bid, hay), _rank(tag, hay))
                    if rk >= 99:
                        continue
                    asgn = str(beam_map.get(bid, "") or "")
                    scored.append((rk + 10, {
                        "entity_kind": "BEAM",
                        "module_id": "floorplan",
                        "module_fa": "تیر",
                        "id": str(bid),
                        "label": f"{lbl} ({bm.story})",
                        "meta": f"تیر {bm.section_name} · {bm.pin_status} · L={round(float(bm.length_real or bm.length_geom or 0.0), 2)}m" + (f" · {asgn}" if asgn else ""),
                        "dcr": 0.0,
                        "is_ok": True,
                        "page": "floorplan",
                        "sub_tab": "",
                        "category": "RIGID_MOMENT",
                        "story": str(bm.story or ""),
                        "assigned_type": asgn,
                        "focus_beam_name": str(bid),
                    }))
                    bm_hits += 1
                    if bm_hits >= 25 and rk >= 2:
                        break

                # جست‌وجوی مهاربندها
                br_hits = 0
                for rid, br in snap.braces.items():
                    lbl = br.label or rid
                    st_s = br.story or ""
                    sec_s = br.section_name or ""
                    if q not in lbl.lower() and q not in rid.lower() and q not in sec_s.lower() and q not in st_s.lower():
                        continue
                    tag = f"{st_s}:{lbl}"
                    hay = f"{rid} {lbl} {tag} {sec_s} {st_s}"
                    rk = min(_rank(lbl, hay), _rank(rid, hay), _rank(tag, hay))
                    if rk >= 99:
                        continue
                    asgn = str(br_map.get(rid, "") or "")
                    scored.append((rk + 10, {
                        "entity_kind": "BRACE",
                        "module_id": "floorplan",
                        "module_fa": "مهاربند",
                        "id": str(rid),
                        "label": f"{lbl} ({br.story})",
                        "meta": f"مهاربند {br.section_name} · L={round(float(br.length_geom or 0.0), 2)}m" + (f" · {asgn}" if asgn else ""),
                        "dcr": 0.0,
                        "is_ok": True,
                        "page": "floorplan",
                        "sub_tab": "",
                        "category": "BRACING_GUSSET",
                        "story": str(br.story or ""),
                        "assigned_type": asgn,
                        "focus_beam_name": "",
                    }))
                    br_hits += 1
                    if br_hits >= 20 and rk >= 2:
                        break

            scored.sort(key=lambda x: (x[0], -float(x[1].get("dcr", 0.0) or 0.0), str(x[1].get("label", ""))))
            out_items = [item for _, item in scored[:lim]]
            return _ok({"query": q, "total_matches": len(scored), "items": out_items})
        except Exception as exc:
            return _err(exc)

    # ==========================================================================
    # فاز ۱۰-۴: مرکز خروجی یکپارچه / بسته تحویل کارفرما (One-Click Deliverable Packager)
    # ==========================================================================
    def _default_deliverable_dir(self) -> str:
        import datetime as _dt_dlv
        import re as _re_dlv
        proj = _re_dlv.sub(r"[^\w\-]+", "_", str(self.config.project_name or "SteelConnPro")).strip("_") or "SteelConnPro"
        stamp = _dt_dlv.datetime.now().strftime("%Y%m%d_%H%M")
        return str((Path("Report") / f"Deliverables_{proj}_{stamp}").resolve())

    def pick_deliverable_folder(self) -> Dict[str, Any]:
        """انتخاب پوشه خروجی بسته تحویل با دیالوگ بومی ویندوز."""
        try:
            folder = self._folder_dialog()
            if not folder:
                return _ok({"cancelled": True})
            return _ok({"cancelled": False, "folder": str(Path(folder).resolve())})
        except Exception as exc:
            return _err(exc)

    def open_folder_in_explorer(self, folder_path: str) -> Dict[str, Any]:
        """باز کردن پوشه خروجی بسته تحویل در Windows Explorer / فایل‌منیجر سیستم."""
        try:
            import os as _os_dlv
            import subprocess as _sp_dlv
            p = Path(str(folder_path or "").strip())
            if not p.exists() or not p.is_dir():
                return _err(f"پوشه یافت نشد: {p}")
            if sys.platform.startswith("win"):
                _os_dlv.startfile(str(p))  # type: ignore[attr-defined]
            elif sys.platform == "darwin":
                _sp_dlv.Popen(["open", str(p)])
            else:
                _sp_dlv.Popen(["xdg-open", str(p)])
            return _ok({"opened": str(p)})
        except Exception as exc:
            return _err(exc)

    def get_deliverable_readiness(self) -> Dict[str, Any]:
        """بررسی آمادگی تمام ۹ مدرک خروجی جهت نمایش در پنجره بسته تحویل کارفرما."""
        try:
            has_snap = self.snapshot is not None
            has_any_design = any([
                self.typ_summary, self.simple_summary, self.simple_bolted_summary,
                self.continuous_summary, self.pz_results, self.scwb_results,
                self.beam_bracing_results, self.stair_package, self.bom_report,
                self.composite_floor_report, self.base_plate_summary,
                self.column_splice_summary, self.bracing_summary,
            ])
            has_bp = bool(self.base_plate_summary and getattr(self.base_plate_summary, "types", None))
            has_br = bool(self.bracing_summary and getattr(self.bracing_summary, "types", None))
            has_cs = bool(self.column_splice_summary and getattr(self.column_splice_summary, "types", None))
            reg = self._get_custom_types_registry()
            ct_cnt = len(reg.types) if (reg and reg.types) else 0
            has_ct = bool(has_snap and ct_cnt > 0)

            proj = str(self.config.project_name or "SteelConnPro")
            items = [
                {
                    "id": "word_full",
                    "folder": "01_CalcBooks",
                    "title_fa": "دفترچه محاسبات جامع پروژه (Word)",
                    "ext": "DOCX",
                    "filename": f"{proj}_CalcBook.docx",
                    "ready": bool(has_any_design),
                    "default_checked": bool(has_any_design),
                    "detail_fa": "شامل تمام بخش‌های طراحی‌شده + جداول کنترل مبحث ۱۰ و شماتیک‌ها" if has_any_design else "ابتدا حداقل یک ماژول طراحی را اجرا کنید",
                },
                {
                    "id": "excel_full",
                    "folder": "02_Excel_BOM",
                    "title_fa": "گزارش جامع Excel + لیستوفر BOM و شیت برش",
                    "ext": "XLSX",
                    "filename": f"{proj}_FullReport.xlsx",
                    "ready": bool(has_any_design),
                    "default_checked": bool(has_any_design),
                    "detail_fa": "کل جداول تیپ‌بندی، کنترل‌ها، لیستوفر ورق، پیچ و خلاصه پرت" if has_any_design else "ابتدا حداقل یک ماژول طراحی را اجرا کنید",
                },
                {
                    "id": "dxf_package",
                    "folder": "03_AutoCAD_DXF",
                    "title_fa": "پکیج کامل نقشه‌های اجرایی AutoCAD (DXF)",
                    "ext": "DXF",
                    "filename": "01..08_*.dxf",
                    "ready": bool(has_snap),
                    "default_checked": bool(has_snap),
                    "detail_fa": "پلان‌ها، مقاطع، دیتیل اتصالات صلب/مفصلی/کف‌ستون/مهاربند و CNC" if has_snap else "ابتدا مدل ETABS یا Snapshot را بارگذاری کنید",
                },
                {
                    "id": "base_plate_word",
                    "folder": "01_CalcBooks",
                    "title_fa": "دفترچه تخصصی طراحی کف‌ستون‌ها",
                    "ext": "DOCX",
                    "filename": f"{proj}_BasePlates_CalcBook.docx",
                    "ready": has_bp,
                    "default_checked": has_bp,
                    "detail_fa": f"{len(self.base_plate_summary.types)} تیپ کف‌ستون آماده خروجی" if has_bp else "ماژول کف‌ستون اجرا نشده است",
                },
                {
                    "id": "bracing_word",
                    "folder": "01_CalcBooks",
                    "title_fa": "دفترچه تخصصی مهاربندهای لرزه‌ای و گاست",
                    "ext": "DOCX",
                    "filename": f"{proj}_Bracing_CalcBook.docx",
                    "ready": has_br,
                    "default_checked": has_br,
                    "detail_fa": f"{len(self.bracing_summary.types)} تیپ مهاربند آماده خروجی" if has_br else "ماژول مهاربند اجرا نشده است",
                },
                {
                    "id": "col_splice_word",
                    "folder": "01_CalcBooks",
                    "title_fa": "دفترچه تخصصی وصله ستون‌ها",
                    "ext": "DOCX",
                    "filename": f"{proj}_ColumnSplices_CalcBook.docx",
                    "ready": has_cs,
                    "default_checked": has_cs,
                    "detail_fa": f"{len(self.column_splice_summary.types)} تیپ وصله ستون آماده خروجی" if has_cs else "ماژول وصله ستون اجرا نشده است",
                },
                {
                    "id": "custom_audit_word",
                    "folder": "05_CustomTypes_Audit",
                    "title_fa": "گزارش ممیزی تیپ‌های دستی روی پلان (Word)",
                    "ext": "DOCX",
                    "filename": f"{proj}_CustomTypes_Audit.docx",
                    "ready": has_ct,
                    "default_checked": has_ct,
                    "detail_fa": f"{ct_cnt} تیپ دستی روی پلان آماده ممیزی" if has_ct else "تیپ دستی روی پلان تعریف نشده است",
                },
                {
                    "id": "custom_audit_excel",
                    "folder": "05_CustomTypes_Audit",
                    "title_fa": "اکسل ممیزی و وزن اقتصادی تیپ‌های دستی",
                    "ext": "XLSX",
                    "filename": f"{proj}_CustomTypes_Audit.xlsx",
                    "ready": has_ct,
                    "default_checked": has_ct,
                    "detail_fa": f"{ct_cnt} تیپ دستی با برآورد وزن و D/C" if has_ct else "تیپ دستی روی پلان تعریف نشده است",
                },
                {
                    "id": "ifc4_bim",
                    "folder": "04_BIM_IFC4",
                    "title_fa": "مدل سه‌بعدی BIM استاندارد IFC4 (اختیاری)",
                    "ext": "IFC",
                    "filename": f"{proj}_BIM_IFC4.ifc",
                    "ready": bool(has_snap),
                    "default_checked": False,
                    "detail_fa": "سازگار با Tekla Structures و Revit (زمان‌بر برای برج‌های مرتفع)" if has_snap else "ابتدا مدل را بارگذاری کنید",
                },
            ]
            return _ok({
                "project_name": proj,
                "has_snapshot": has_snap,
                "default_output_dir": self._default_deliverable_dir(),
                "ready_count": sum(1 for x in items if x["ready"]),
                "items": items,
            })
        except Exception as exc:
            return _err(exc)

    def export_deliverable_step(
        self,
        step_id: str,
        output_dir: str,
        opts: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """تولید یک مدرک از بسته تحویل کارفرما در پوشه هدف بدون نیاز به دیالوگ‌های تکراری."""
        import time as _t_dlv
        t0 = _t_dlv.perf_counter()
        sid = str(step_id or "").strip().lower()
        od = dict(opts or {})
        embed_sch = bool(od.get("embed_schematics", True))
        grp_typ = bool(od.get("group_typical_stories", True))
        try:
            root_dir = Path(str(output_dir or "").strip() or self._default_deliverable_dir()).resolve()
            root_dir.mkdir(parents=True, exist_ok=True)
            proj = str(self.config.project_name or "SteelConnPro")
            files_out: List[Dict[str, Any]] = []

            def _rec_file(fp: Path) -> None:
                if fp.exists() and fp.is_file():
                    sz_kb = round(fp.stat().st_size / 1024.0, 1)
                    try:
                        rel = str(fp.resolve().relative_to(root_dir)).replace("\\", "/")
                    except Exception:
                        rel = fp.name
                    files_out.append({"name": fp.name, "rel_path": rel, "size_kb": sz_kb})

            if sid == "word_full":
                sub = root_dir / "01_CalcBooks"
                sub.mkdir(parents=True, exist_ok=True)
                fpath = sub / f"{proj}_CalcBook.docx"
                out = export_calculation_book_docx(
                    str(fpath),
                    project_name=proj,
                    typ_summary=self.typ_summary,
                    snap=self.snapshot,
                    pz_results=self.pz_results or None,
                    scwb_results=self.scwb_results or None,
                    bom_report=self.bom_report,
                    beam_bracing_results=self.beam_bracing_results or None,
                    embed_schematics=embed_sch,
                    params=self.config.design,
                    stair_package=self.stair_package,
                    simple_summary=self.simple_summary,
                    simple_bolted_summary=self.simple_bolted_summary,
                    continuous_summary=self.continuous_summary,
                    composite_floor_report=self.composite_floor_report,
                    base_plate_summary=self.base_plate_summary,
                    column_splice_summary=self.column_splice_summary,
                    bracing_summary=self.bracing_summary,
                )
                _rec_file(Path(out))
                msg = "دفترچه محاسبات جامع Word تولید شد"

            elif sid == "excel_full":
                sub = root_dir / "02_Excel_BOM"
                sub.mkdir(parents=True, exist_ok=True)
                fpath = sub / f"{proj}_FullReport.xlsx"
                out = export_full_excel_report(
                    str(fpath),
                    project_name=proj,
                    typ_summary=self.typ_summary,
                    pz_results=self.pz_results or None,
                    continuous_summary=self.continuous_summary,
                    beam_bracing_results=self.beam_bracing_results or None,
                    scwb_results=self.scwb_results or None,
                    stiffener_results=self.stiffener_results or None,
                    stair_package=self.stair_package,
                    simple_summary=self.simple_summary,
                    simple_bolted_summary=self.simple_bolted_summary,
                    bom_report=self.bom_report,
                    composite_floor_report=self.composite_floor_report,
                    base_plate_summary=self.base_plate_summary,
                    column_splice_summary=self.column_splice_summary,
                    bracing_summary=self.bracing_summary,
                )
                _rec_file(Path(out))
                msg = "گزارش جامع Excel و BOM تولید شد"

            elif sid == "dxf_package":
                if self.snapshot is None:
                    return _err("مدل بارگذاری نشده است.")
                sub = root_dir / "03_AutoCAD_DXF"
                sub.mkdir(parents=True, exist_ok=True)
                dxf_opts = DXFPackageOptions(
                    include_sections=True,
                    include_plans=True,
                    include_connections=True,
                    include_simple_connections=True,
                    include_simple_bolted=True,
                    include_panel_zone=True,
                    include_beam_bracing=True,
                    include_staircase=True,
                    include_cnc=True,
                    group_typical_stories=grp_typ,
                    max_framing_sheets=0,
                )
                res = export_dxf_package(
                    output_dir=str(sub),
                    project_name=proj,
                    snap=self.snapshot,
                    typ_summary=self.typ_summary,
                    simple_summary=self.simple_summary,
                    simple_bolted_summary=self.simple_bolted_summary,
                    continuous_summary=self.continuous_summary,
                    pz_results=self.pz_results or None,
                    bom_report=self.bom_report,
                    beam_bracing_results=getattr(self, "beam_bracing_results", None) or None,
                    stair_package=self.stair_package,
                    composite_floor_report=self.composite_floor_report,
                    base_plate_summary=self.base_plate_summary,
                    column_splice_summary=self.column_splice_summary,
                    bracing_summary=self.bracing_summary,
                    options=dxf_opts,
                )
                for p_dxf in sorted(sub.glob("*.dxf")):
                    _rec_file(p_dxf)
                rd = res.to_dict() if hasattr(res, "to_dict") else {}
                msg = f"پکیج DXF تولید شد ({rd.get('total_sheets', len(files_out))} شیت)"

            elif sid == "base_plate_word":
                if not self.base_plate_summary:
                    return _err("طراحی کف‌ستون اجرا نشده است.")
                sub = root_dir / "01_CalcBooks"
                sub.mkdir(parents=True, exist_ok=True)
                from reports.base_plate_word import export_base_plate_word_docx
                out = export_base_plate_word_docx(
                    self.base_plate_summary, str(sub / f"{proj}_BasePlates_CalcBook.docx"),
                    project_name=proj, embed_schematics=embed_sch,
                )
                _rec_file(Path(out))
                msg = "دفترچه تخصصی کف‌ستون تولید شد"

            elif sid == "bracing_word":
                if not self.bracing_summary or not self.bracing_summary.types:
                    return _err("طراحی مهاربندها اجرا نشده است.")
                sub = root_dir / "01_CalcBooks"
                sub.mkdir(parents=True, exist_ok=True)
                from reports.bracing_word import export_bracing_word_docx
                out = export_bracing_word_docx(
                    self.bracing_summary, str(sub / f"{proj}_Bracing_CalcBook.docx"),
                    project_name=proj, embed_schematics=embed_sch,
                )
                _rec_file(Path(out))
                msg = "دفترچه تخصصی مهاربند تولید شد"

            elif sid == "col_splice_word":
                if not self.column_splice_summary or not self.column_splice_summary.types:
                    return _err("طراحی وصله ستون اجرا نشده است.")
                sub = root_dir / "01_CalcBooks"
                sub.mkdir(parents=True, exist_ok=True)
                from reports.column_splice_word import export_column_splice_word_docx
                out = export_column_splice_word_docx(
                    self.column_splice_summary, str(sub / f"{proj}_ColumnSplices_CalcBook.docx"),
                    project_name=proj, embed_schematics=embed_sch,
                )
                _rec_file(Path(out))
                msg = "دفترچه تخصصی وصله ستون تولید شد"

            elif sid == "custom_audit_word":
                reg = self._get_custom_types_registry()
                if self.snapshot is None or not reg or not reg.types:
                    return _err("تیپ دستی روی پلان تعریف نشده است.")
                sub = root_dir / "05_CustomTypes_Audit"
                sub.mkdir(parents=True, exist_ok=True)
                from reports.custom_types_audit_report import export_custom_types_audit_word
                conn_map = self.typ_summary.beam_results if self.typ_summary else None
                out = export_custom_types_audit_word(
                    self.snapshot, self.config.design, reg, str(sub / f"{proj}_CustomTypes_Audit.docx"),
                    project_name=proj, conn_results=conn_map,
                )
                _rec_file(Path(out))
                msg = "گزارش ممیزی Word تیپ‌های دستی تولید شد"

            elif sid == "custom_audit_excel":
                reg = self._get_custom_types_registry()
                if self.snapshot is None or not reg or not reg.types:
                    return _err("تیپ دستی روی پلان تعریف نشده است.")
                sub = root_dir / "05_CustomTypes_Audit"
                sub.mkdir(parents=True, exist_ok=True)
                from reports.custom_types_audit_report import export_custom_types_audit_excel
                conn_map = self.typ_summary.beam_results if self.typ_summary else None
                out = export_custom_types_audit_excel(
                    self.snapshot, self.config.design, reg, str(sub / f"{proj}_CustomTypes_Audit.xlsx"),
                    project_name=proj, conn_results=conn_map,
                )
                _rec_file(Path(out))
                msg = "اکسل ممیزی تیپ‌های دستی تولید شد"

            elif sid == "ifc4_bim":
                if self.snapshot is None:
                    return _err("مدل بارگذاری نشده است.")
                sub = root_dir / "04_BIM_IFC4"
                sub.mkdir(parents=True, exist_ok=True)
                ifc_opts = self._build_ifc4_options({})
                fpath = sub / f"{proj}_BIM_IFC4.ifc"
                export_model_to_ifc4(
                    output_path=str(fpath),
                    project_name=proj,
                    snap=self.snapshot,
                    typ_summary=self.typ_summary,
                    simple_summary=self.simple_summary,
                    simple_bolted_summary=self.simple_bolted_summary,
                    pz_results=self.pz_results or None,
                    stiffener_results=self.stiffener_results or None,
                    gusset_results=self.gusset_results or None,
                    bracing_summary=self.bracing_summary,
                    beam_bracing_results=self.beam_bracing_results or None,
                    stair_package=self.stair_package,
                    stair_packages=self._collect_all_ready_staircases(),
                    options=ifc_opts,
                )
                _rec_file(fpath)
                msg = "مدل سه‌بعدی IFC4 تولید شد"

            else:
                return _err(f"شناسه خروجی ناشناخته: {sid}")

            elapsed = round(_t_dlv.perf_counter() - t0, 2)
            return _ok({
                "step_id": sid,
                "step_ok": len(files_out) > 0,
                "files": files_out,
                "elapsed_s": elapsed,
                "message": msg,
                "output_dir": str(root_dir),
            })
        except Exception as exc:
            self.log.error(f"خطا در خروجی بسته تحویل ({sid}): {exc}")
            return _err(exc)

    def write_deliverable_manifest(
        self,
        output_dir: str,
        step_results: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        """ثبت شناسنامه JSON و فهرست متنی فارسی مدارک تحویلی در ریشه پوشه بسته تحویل."""
        try:
            import datetime as _dt_dlv
            import json as _json_dlv
            root_dir = Path(str(output_dir or "").strip() or self._default_deliverable_dir()).resolve()
            root_dir.mkdir(parents=True, exist_ok=True)
            steps = list(step_results or [])
            health = self.get_project_health_summary().get("data") or {}
            all_files: List[Dict[str, Any]] = []
            for st in steps:
                for f in (st.get("files") or []):
                    all_files.append(f)
            total_kb = round(sum(float(f.get("size_kb", 0.0) or 0.0) for f in all_files), 1)
            manifest = {
                "generated_at": _dt_dlv.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "project_name": str(self.config.project_name or "SteelConnPro"),
                "output_dir": str(root_dir),
                "files_count": len(all_files),
                "total_size_kb": total_kb,
                "health_summary": {
                    "modules_active": health.get("modules_active", 0),
                    "modules_total": health.get("modules_total", 12),
                    "total_ng_items": health.get("total_ng_items", 0),
                    "overall_max_dcr": health.get("overall_max_dcr", 0.0),
                    "estimated_weight_kg": health.get("estimated_weight_kg", 0.0),
                },
                "steps": steps,
                "files": all_files,
            }
            m_json = root_dir / "00_Deliverable_Manifest.json"
            m_json.write_text(_json_dlv.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

            lines_fa = [
                "=" * 78,
                f"بسته مدارک تحویلی سازه فولادی — {manifest['project_name']}",
                f"تاریخ تولید: {manifest['generated_at']}",
                f"وضعیت آمادگی: {manifest['health_summary']['modules_active']}/{manifest['health_summary']['modules_total']} ماژول | اقلام NG: {manifest['health_summary']['total_ng_items']} | وزن برآوردی: {manifest['health_summary']['estimated_weight_kg']} kg",
                "=" * 78,
                f"فهرست فایل‌های تولیدشده ({len(all_files)} فایل — مجموع {total_kb:.1f} KB):",
            ]
            for idx, f in enumerate(all_files, 1):
                lines_fa.append(f"  {idx:02d}. {f.get('rel_path', f.get('name'))}  ({f.get('size_kb', 0)} KB)")
            lines_fa.append("=" * 78)
            m_txt = root_dir / "00_README_Deliverables.txt"
            m_txt.write_text("\n".join(lines_fa) + "\n", encoding="utf-8")
            self.log.info(f"📦 بسته تحویل کارفرما با {len(all_files)} فایل ({total_kb:.1f} KB) در {root_dir} آماده شد.")
            return _ok({
                "output_dir": str(root_dir),
                "manifest_json": str(m_json),
                "manifest_txt": str(m_txt),
                "files_count": len(all_files),
                "total_size_kb": total_kb,
            })
        except Exception as exc:
            return _err(exc)

    # ==========================================================================
    # فاز ۱۰-۵: مقایسه‌گر نسخه و وزن لحظه‌ای (Design Snapshot Compare & Pin Baseline)
    # ==========================================================================
    def _rigid_result_to_weight_spec(self, grp: Any, bm: Any) -> Dict[str, Any]:
        """استخراج سریع مشخصات هندسی پایه یک تیپ صلب برای برآورد دقیق وزن اتصال."""
        r0 = getattr(grp, "design_result", None)
        ct = str(getattr(r0, "conn_type", getattr(grp, "conn_type", "WFP")) or "WFP").upper()
        s = getattr(bm, "section", None)
        bf_mm = (float(s.bf) * 1000.0) if s else 180.0
        d_mm = (float(s.d) * 1000.0) if s else 300.0
        fl = (getattr(r0, "flange_connection", None) or {}) if r0 else {}
        wb = (getattr(r0, "web_connection", None) or {}) if r0 else {}
        if ct == "WFP":
            pt = fl.get("plate_top") or {}
            pb = fl.get("plate_bottom") or {}
            return {
                "b1_mm": float(pt.get("b1_mm", bf_mm * 0.85) or bf_mm * 0.85),
                "b2_mm": float(pt.get("b2_mm", bf_mm * 1.25) or bf_mm * 1.25),
                "L_top_mm": float(pt.get("L_final_mm", 320.0) or 320.0),
                "t_top_mm": float(pt.get("t_mm", 18.0) or 18.0),
                "b3_mm": float(pb.get("b3_mm", bf_mm + 40.0) or (bf_mm + 40.0)),
                "L_bot_mm": float(pb.get("L_final_mm", 320.0) or 320.0),
                "t_bot_mm": float(pb.get("t_mm", 18.0) or 18.0),
                "web_leg_mm": float(wb.get("leg_mm", 80.0) or 80.0),
                "web_t_mm": float(wb.get("t_mm", 8.0) or 8.0),
                "web_L_mm": float(wb.get("length_mm", max(140.0, 0.65 * d_mm)) or 220.0),
            }
        if ct == "BFP":
            return {
                "t_plate_mm": float(fl.get("plate_thickness_mm", 20.0) or 20.0),
                "L_plate_mm": float(fl.get("plate_length_mm", 360.0) or 360.0),
                "b_top_beam_mm": float(fl.get("top_plate_width_beam_mm", bf_mm) or bf_mm),
                "bolt_rows": int(fl.get("bolt_rows", 4) or 4),
                "bolt_type": str(fl.get("bolt_type", "M24") or "M24"),
                "web_h_mm": float(wb.get("plate_height_mm", max(140.0, 0.65 * d_mm)) or 240.0),
                "web_b_mm": float(wb.get("plate_width_mm", 120.0) or 120.0),
                "web_t_mm": float(wb.get("plate_thickness_mm", 10.0) or 10.0),
                "web_bolt_rows": int(wb.get("bolt_rows", 3) or 3),
                "web_bolt_cols": int(wb.get("bolt_cols", 1) or 1),
                "web_bolt_type": str(wb.get("bolt_type", "M20") or "M20").split("(")[0],
            }
        if ct == "RBS":
            return {
                "web_h_mm": float(wb.get("plate_height_mm", max(140.0, 0.65 * d_mm)) or 240.0),
                "web_b_mm": float(wb.get("plate_width_mm", 115.0) or 115.0),
                "web_t_mm": float(wb.get("plate_thickness_mm", 10.0) or 10.0),
                "web_bolt_rows": int(wb.get("bolt_rows", 3) or 3),
                "web_bolt_cols": int(wb.get("bolt_cols", 1) or 1),
                "web_bolt_type": str(wb.get("bolt_type", "M20") or "M20").split("(")[0],
            }
        return {
            "rows_per_side": int(fl.get("rows_per_side", 4) or 4),
            "s_bolt_mm": float(fl.get("spacing_s_mm", 65.0) or 65.0),
            "le_bolt_mm": float(fl.get("edge_le_mm", 35.0) or 35.0),
            "width_top_mm": float(fl.get("width_top_mm", bf_mm) or bf_mm),
            "tp_top_mm": float(fl.get("tp_top_mm", 16.0) or 16.0),
            "width_bottom_each_mm": float(fl.get("width_bottom_each_mm", bf_mm * 0.4) or (bf_mm * 0.4)),
            "tp_bottom_mm": float(fl.get("tp_bottom_mm", 12.0) or 12.0),
            "web_splice_h_mm": float(wb.get("splice_plate_height_mm", max(140.0, 0.65 * d_mm)) or 240.0),
            "web_splice_t_mm": float(wb.get("splice_plate_thickness_mm", 10.0) or 10.0),
            "bolt_type": str(fl.get("bolt_type", "M22") or "M22"),
            "web_bolt_rows": int(wb.get("bolt_rows", 3) or 3),
            "web_bolt_cols": int(wb.get("bolt_cols", 2) or 2),
            "web_bolt_type": str(wb.get("bolt_type", "M20") or "M20").split("(")[0],
        }

    def _estimate_typ_summary_weight_kg(self, types_list: List[Any]) -> float:
        """برآورد سریع مجموع وزن فولاد تمام تیپ‌های صلب برای داشبورد سلامت و مقایسه نسخه."""
        if not types_list or self.snapshot is None:
            return 0.0
        try:
            from core.custom_types import CustomTypeSpec
            from design.custom_types_optimizer import estimate_custom_type_weight
            total_kg = 0.0
            for g in types_list:
                r0 = getattr(g, "design_result", None)
                if r0 is None:
                    continue
                bm = self.snapshot.beams.get(getattr(g, "governing_beam_name", ""))
                m_names = list(getattr(g, "member_names", None) or [])
                if bm is None and m_names:
                    bm = next((self.snapshot.beams[bn] for bn in m_names if bn in self.snapshot.beams), None)
                if bm is None:
                    continue
                sp_w = self._rigid_result_to_weight_spec(g, bm)
                ct_tmp = CustomTypeSpec(
                    type_id=g.type_id,
                    category="RIGID_MOMENT",
                    sub_type=str(r0.conn_type or "WFP").upper(),
                    spec=sp_w,
                    member_ids=m_names,
                )
                w = estimate_custom_type_weight(ct_tmp, self.snapshot)
                total_kg += float(w.get("total_weight_kg", 0.0) or 0.0)
            return round(total_kg, 1)
        except Exception:
            return 0.0

    def _estimate_rigid_weight_delta(
        self,
        grp: Any,
        bm: Any,
        sp_norm: Dict[str, Any],
        ov: Dict[str, Any],
    ) -> Dict[str, Any]:
        """محاسبه وزن واحد، وزن کل تیپ و Δوزن قبل/بعد از ویرایش دستی در کشوی ۳بعدی."""
        try:
            from core.custom_types import CustomTypeSpec
            from design.custom_types_optimizer import compare_weight_delta, estimate_custom_type_weight
            ct_name = str(grp.design_result.conn_type or "WFP").upper()
            m_names = list(getattr(grp, "member_names", None) or [])
            ct_after = CustomTypeSpec(
                type_id=grp.type_id, category="RIGID_MOMENT", sub_type=ct_name,
                spec=dict(sp_norm), member_ids=m_names,
            )
            w_after = estimate_custom_type_weight(ct_after, self.snapshot)
            if not ov:
                w_before = w_after
            else:
                sp_orig = self._rigid_result_to_weight_spec(grp, bm)
                ct_before = CustomTypeSpec(
                    type_id=grp.type_id, category="RIGID_MOMENT", sub_type=ct_name,
                    spec=sp_orig, member_ids=m_names,
                )
                w_before = estimate_custom_type_weight(ct_before, self.snapshot)
            delta = compare_weight_delta(w_before, w_after)
            return {
                "unit_weight_kg": w_after["unit_weight_kg"],
                "total_weight_kg": w_after["total_weight_kg"],
                "multiplier": w_after["multiplier"],
                "before_unit_kg": delta["before_unit_kg"],
                "before_total_kg": delta["before_total_kg"],
                "delta_unit_kg": delta["delta_unit_kg"],
                "delta_total_kg": delta["delta_total_kg"],
                "delta_pct": delta["delta_pct"],
            }
        except Exception:
            return {
                "unit_weight_kg": 0.0, "total_weight_kg": 0.0, "multiplier": 0,
                "before_unit_kg": 0.0, "before_total_kg": 0.0,
                "delta_unit_kg": 0.0, "delta_total_kg": 0.0, "delta_pct": 0.0,
            }

    def _compute_baseline_diff_from_health(self, cur_h: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """محاسبه دقیق تفاوت وضعیت فعلی پروژه با مبنای پین‌شده (در صورت وجود)."""
        base = getattr(self, "_pinned_baseline", None)
        if not base or not isinstance(base, dict):
            return None
        b_ng = int(base.get("total_ng_items", 0) or 0)
        c_ng = int(cur_h.get("total_ng_items", 0) or 0)
        b_wt = float(base.get("estimated_weight_kg", 0.0) or 0.0)
        c_wt = float(cur_h.get("estimated_weight_kg", 0.0) or 0.0)
        b_dcr = float(base.get("overall_max_dcr", 0.0) or 0.0)
        c_dcr = float(cur_h.get("overall_max_dcr", 0.0) or 0.0)
        d_wt = round(c_wt - b_wt, 1)
        d_pct = round((d_wt / b_wt) * 100.0, 2) if b_wt > 1e-3 else 0.0

        b_mods = {m["id"]: m for m in (base.get("modules") or [])}
        mod_diffs: List[Dict[str, Any]] = []
        for cm in (cur_h.get("modules") or []):
            bm = b_mods.get(cm["id"])
            if not bm:
                continue
            d_ng_m = int(cm.get("ng_count", 0)) - int(bm.get("ng_count", 0))
            d_dcr_m = round(float(cm.get("max_dcr", 0.0)) - float(bm.get("max_dcr", 0.0)), 3)
            d_wt_m = round(float(cm.get("weight_kg", 0.0)) - float(bm.get("weight_kg", 0.0)), 1)
            changed = (d_ng_m != 0) or (abs(d_dcr_m) >= 0.002) or (abs(d_wt_m) >= 0.5) or (bool(cm.get("ran")) != bool(bm.get("ran")))
            if not changed:
                continue
            if d_ng_m < 0 or (d_ng_m == 0 and d_dcr_m < -0.002) or (d_ng_m == 0 and abs(d_dcr_m) < 0.002 and d_wt_m < -0.5):
                tag = "IMPROVED"
            elif d_ng_m > 0 or d_dcr_m > 0.002:
                tag = "REGRESSED"
            else:
                tag = "CHANGED"
            mod_diffs.append({
                "id": cm["id"],
                "title_fa": cm.get("title_fa", cm["id"]),
                "status_tag": tag,
                "before_ng": int(bm.get("ng_count", 0)),
                "after_ng": int(cm.get("ng_count", 0)),
                "delta_ng": d_ng_m,
                "before_dcr": round(float(bm.get("max_dcr", 0.0)), 3),
                "after_dcr": round(float(cm.get("max_dcr", 0.0)), 3),
                "delta_dcr": d_dcr_m,
                "before_weight_kg": round(float(bm.get("weight_kg", 0.0)), 1),
                "after_weight_kg": round(float(cm.get("weight_kg", 0.0)), 1),
                "delta_weight_kg": d_wt_m,
            })

        return {
            "has_baseline": True,
            "label": str(base.get("label", "مبنای پین‌شده")),
            "pinned_at": str(base.get("pinned_at", "")),
            "before_ng": b_ng,
            "after_ng": c_ng,
            "delta_ng": c_ng - b_ng,
            "before_max_dcr": round(b_dcr, 3),
            "after_max_dcr": round(c_dcr, 3),
            "delta_max_dcr": round(c_dcr - b_dcr, 3),
            "before_weight_kg": round(b_wt, 1),
            "after_weight_kg": round(c_wt, 1),
            "delta_weight_kg": d_wt,
            "delta_weight_pct": d_pct,
            "changed_modules_count": len(mod_diffs),
            "module_diffs": mod_diffs,
        }

    def pin_project_baseline(self, label: str = "") -> Dict[str, Any]:
        """ثبت تصویر لحظه‌ای کل ۱۲ ماژول (OK/NG، D/C، وزن فولاد) به‌عنوان مبنای مقایسه نسخه."""
        try:
            import datetime as _dt_bl
            h_res = self.get_project_health_summary()
            if not h_res.get("ok"):
                return h_res
            hd = dict(h_res["data"])
            hd.pop("baseline_diff", None)
            now_s = _dt_bl.datetime.now().strftime("%H:%M:%S")
            lbl = str(label or "").strip() or f"مبنای مقایسه ({now_s})"
            self._pinned_baseline = {
                "label": lbl,
                "pinned_at": now_s,
                "modules_active": hd.get("modules_active", 0),
                "total_ng_items": hd.get("total_ng_items", 0),
                "overall_max_dcr": hd.get("overall_max_dcr", 0.0),
                "estimated_weight_kg": hd.get("estimated_weight_kg", 0.0),
                "modules": [dict(m) for m in (hd.get("modules") or [])],
            }
            self.log.info(
                f"📌 مبنای مقایسه ثبت شد: {lbl} | NG={self._pinned_baseline['total_ng_items']} | "
                f"Max D/C={self._pinned_baseline['overall_max_dcr']} | Weight={self._pinned_baseline['estimated_weight_kg']} kg"
            )
            return _ok({
                "pinned": True,
                "label": lbl,
                "pinned_at": now_s,
                "health": self.get_project_health_summary().get("data"),
            })
        except Exception as exc:
            return _err(exc)

    def get_project_baseline_diff(self) -> Dict[str, Any]:
        """دریافت گزارش مقایسه وضعیت فعلی پروژه نسبت به مبنای پین‌شده."""
        try:
            h_res = self.get_project_health_summary()
            if not h_res.get("ok"):
                return h_res
            diff = h_res["data"].get("baseline_diff")
            if not diff:
                return _ok({"has_baseline": False})
            return _ok(diff)
        except Exception as exc:
            return _err(exc)

    def clear_project_baseline(self) -> Dict[str, Any]:
        """حذف مبنای مقایسه پین‌شده."""
        self._pinned_baseline = None
        return _ok({"cleared": True, "health": self.get_project_health_summary().get("data")})
