# -*- coding: utf-8 -*-
"""
core/model_cloner.py
تولید خودکار و ایمن زیرمدل‌های لرزه‌ای استاندارد ۲۸۰۰ و مبحث ۱۰:
  - drift/   : اعمال C_drift (زمان تناوب تحلیلی، حذف حد حداقل برش پایه و ρ=1.0)
  - tashdid/ : اعمال ضریب اضافه‌مقاومت Ω0 روی بارهای زلزله (برای SCWB و اجزای بحرانی)
  - ro/      : اعمال ضریب نامعینی ρ (مثلاً 1.2) روی بارهای زلزله
"""

from __future__ import annotations

import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from core.etabs_client import EtabsClient
from core.logger import check_oapi_ret, debug_step, get_diagnostics, get_logger


@dataclass
class SeismicLoadInfo:
    """وضعیت فعلی یک بار زلزله استاتیکی (User Coefficient) یا طیفی (Response Spectrum)."""
    name: str
    kind: str                  # "STATIC_USER_COEFF" | "RESPONSE_SPECTRUM"
    direction: str             # "X" | "Y" | "OTHER"
    current_value: float       # C برای استاتیکی یا SF برای طیفی
    k_exponent: float = 1.0    # فقط برای استاتیکی
    raw_params: Tuple = field(default_factory=tuple)


@dataclass
class SubModelConfig:
    """تنظیمات ساخت یک زیرمدل (drift / tashdid / ro)."""
    folder_name: str           # "drift" | "tashdid" | "ro"
    suffix: str                # "_Drift" | "_Tashdid" | "_Ro"
    scale_x: Optional[float] = None      # ضریب ضرب‌شونده در مقدار فعلی جهت X (مثلاً Ω0=3.0 یا ρ=1.2)
    scale_y: Optional[float] = None      # ضریب ضرب‌شونده در مقدار فعلی جهت Y
    override_c_x: Optional[float] = None # مقدار مستقیم C جدید برای جهت X (مثلاً C_drift دقیق)
    override_c_y: Optional[float] = None # مقدار مستقیم C جدید برای جهت Y
    override_k_x: Optional[float] = None # مقدار جدید توان k (برای دریفت با T تحلیلی)
    override_k_y: Optional[float] = None
    run_analysis: bool = False


@dataclass
class CloneResult:
    """نتیجه ساخت یک زیرمدل."""
    submodel_type: str
    output_edb_path: str
    updated_loads: List[str] = field(default_factory=list)
    analysis_ran: bool = False
    warnings: List[str] = field(default_factory=list)


def _guess_axis(name: str, dir_flag: int = 0) -> str:
    """تشخیص جهت X یا Y از روی DirFlag (در UserCoeff: 1=X, 2=Y) یا نام بار."""
    if dir_flag == 1:
        return "X"
    if dir_flag == 2:
        return "Y"
    up = name.upper()
    has_x = bool(re.search(r"(^|[^A-Z])(E|EQ|SPEC|SP|S)X", up)) or up.endswith("X") or "X_" in up or "X+" in up or "X-" in up
    has_y = bool(re.search(r"(^|[^A-Z])(E|EQ|SPEC|SP|S)Y", up)) or up.endswith("Y") or "Y_" in up or "Y+" in up or "Y-" in up
    if has_x and not has_y:
        return "X"
    if has_y and not has_x:
        return "Y"
    return "OTHER"


class SeismicModelCloner:
    """خواندن ضرایب زلزله مدل پایه و ساخت ایمن پوشه‌ها و فایل‌های drift / tashdid / ro."""

    def __init__(self, client: EtabsClient) -> None:
        self.client = client
        self.log = get_logger("ModelCloner")
        self.diag = get_diagnostics()

    def inspect_seismic_loads(self, target_client: Optional[EtabsClient] = None) -> List[SeismicLoadInfo]:
        """استخراج تمام بارهای زلزله استاتیکی (User Coeff) و طیفی (Response Spectrum) و ضرایب فعلی آن‌ها."""
        cl = target_client or self.client
        sap = cl.sap_model
        found: List[SeismicLoadInfo] = []

        # ۱) بارهای زلزله استاتیکی (LoadPatterns از نوع Quake با روش User Coefficient)
        patterns = cl.get_load_patterns()
        for pname, ptype in patterns.items():
            if ptype not in ("Quake", "QuakeDrift"):
                continue
            try:
                res = sap.LoadPatterns.AutoSeismic.GetUserCoefficient(pname)
                # (DirFlag, Eccen, UserZ, TopZ, BottomZ, c, k, ret)
                if len(res) >= 8 and res[-1] == 0:
                    dir_flag = int(res[0])
                    c_val = float(res[5])
                    k_val = float(res[6])
                    axis = _guess_axis(pname, dir_flag)
                    found.append(
                        SeismicLoadInfo(
                            name=pname,
                            kind="STATIC_USER_COEFF",
                            direction=axis,
                            current_value=c_val,
                            k_exponent=k_val,
                            raw_params=tuple(res[:-1]),
                        )
                    )
            except Exception as exc:
                self.log.debug(f"GetUserCoefficient({pname}) ناموفق (احتمالاً User Coeff نیست): {exc}")

        # ۲) کیس‌های زلزله طیفی (Response Spectrum)
        for cname in cl.get_load_cases():
            try:
                res = sap.LoadCases.ResponseSpectrum.GetLoads(cname)
                # (NumberLoads, LoadName, Func, SF, CSys, Ang, ret)
                if len(res) >= 7 and res[-1] == 0 and int(res[0]) > 0:
                    load_names = tuple(res[1])
                    sfs = tuple(float(x) for x in res[3])
                    # تشخیص جهت از U1/U2 یا نام کیس
                    axis = "OTHER"
                    if load_names:
                        ln0 = str(load_names[0]).upper()
                        if ln0 == "U1":
                            axis = "X"
                        elif ln0 == "U2":
                            axis = "Y"
                    if axis == "OTHER":
                        axis = _guess_axis(cname, 0)
                    found.append(
                        SeismicLoadInfo(
                            name=cname,
                            kind="RESPONSE_SPECTRUM",
                            direction=axis,
                            current_value=sfs[0] if sfs else 0.0,
                            raw_params=tuple(res[:-1]),
                        )
                    )
            except Exception:
                pass

        return found

    def preview_clone_plan(self, configs: List[SubModelConfig]) -> Dict[str, List[str]]:
        """پیش‌نمایش دقیق تغییرات ضرایب C و SF پیش از کپی و ساخت فایل‌ها."""
        loads = self.inspect_seismic_loads()
        plan: Dict[str, List[str]] = {}

        for cfg in configs:
            lines: List[str] = []
            for ld in loads:
                new_val, new_k = self._compute_new_values(ld, cfg)
                if new_val is None:
                    continue
                if ld.kind == "STATIC_USER_COEFF":
                    lines.append(
                        f"{ld.name} ({ld.direction}, استاتیکی): C = {ld.current_value:.5f} -> {new_val:.5f} | k = {ld.k_exponent:.3f} -> {new_k:.3f}"
                    )
                else:
                    lines.append(
                        f"{ld.name} ({ld.direction}, طیفی): SF = {ld.current_value:.4f} -> {new_val:.4f}"
                    )
            plan[cfg.folder_name] = lines
        return plan

    @staticmethod
    def _compute_new_values(ld: SeismicLoadInfo, cfg: SubModelConfig) -> Tuple[Optional[float], float]:
        if ld.direction == "X":
            ov_c, sc, ov_k = cfg.override_c_x, cfg.scale_x, cfg.override_k_x
        elif ld.direction == "Y":
            ov_c, sc, ov_k = cfg.override_c_y, cfg.scale_y, cfg.override_k_y
        else:
            return None, ld.k_exponent

        new_k = ov_k if (ov_k is not None and ld.kind == "STATIC_USER_COEFF") else ld.k_exponent

        if ld.kind == "STATIC_USER_COEFF" and ov_c is not None:
            return float(ov_c), new_k
        if sc is not None:
            return float(ld.current_value) * float(sc), new_k
        # اگر فقط override_c برای استاتیکی داده شده ولی بار طیفی است، نسبت C_new/C_old را نداریم مگر scale بدهیم
        return None, new_k

    def create_submodels(
        self,
        configs: List[SubModelConfig],
        base_output_dir: Optional[str | Path] = None,
        save_active_before_clone: bool = True,
    ) -> List[CloneResult]:
        """
        کپی ایمن فایل اصلی به پوشه‌های drift/tashdid/ro، باز کردن در پس‌زمینه،
        اعمال ضرایب جدید زلزله و ذخیره (و در صورت درخواست اجرای تحلیل).
        """
        src_str = self.client.get_model_filename()
        if not src_str or not Path(src_str).exists():
            raise RuntimeError("مسیر فایل اصلی ETABS معتبر نیست. ابتدا مدل را در ETABS ذخیره (Save) کنید.")

        src_path = Path(src_str).resolve()
        if save_active_before_clone:
            try:
                self.client.sap_model.File.Save(str(src_path))
            except Exception as exc:
                self.log.debug(f"ذخیره خودکار فایل اصلی انجام نشد (کپی از فایل روی دیسک انجام می‌شود): {exc}")

        root_dir = Path(base_output_dir).resolve() if base_output_dir else src_path.parent
        results: List[CloneResult] = []

        for cfg in configs:
            with debug_step(f"ساخت زیرمدل '{cfg.folder_name}'", "ModelCloner"):
                sub_dir = root_dir / cfg.folder_name
                sub_dir.mkdir(parents=True, exist_ok=True)
                dst_path = sub_dir / f"{src_path.stem}{cfg.suffix}{src_path.suffix}"
                shutil.copy2(src_path, dst_path)

                res_item = CloneResult(submodel_type=cfg.folder_name, output_edb_path=str(dst_path))
                bg = EtabsClient()
                try:
                    bg.open_file_in_background(dst_path, visible=False)
                    bg.set_model_locked(False)
                    bg_loads = self.inspect_seismic_loads(target_client=bg)

                    for ld in bg_loads:
                        new_val, new_k = self._compute_new_values(ld, cfg)
                        if new_val is None:
                            continue

                        if ld.kind == "STATIC_USER_COEFF":
                            dir_flag, eccen, user_z, top_z, bot_z, _old_c, _old_k = ld.raw_params
                            ret = bg.sap_model.LoadPatterns.AutoSeismic.SetUserCoefficient(
                                ld.name, int(dir_flag), float(eccen), bool(user_z),
                                float(top_z), float(bot_z), float(new_val), float(new_k)
                            )
                            if check_oapi_ret(ret, f"SetUserCoefficient({ld.name})", raise_on_error=False):
                                res_item.updated_loads.append(f"{ld.name}: C {ld.current_value:.5f} -> {new_val:.5f}")
                            else:
                                res_item.warnings.append(f"تغییر ضریب {ld.name} ناموفق بود (ret={ret}).")

                        elif ld.kind == "RESPONSE_SPECTRUM":
                            n_ld, ld_names, funcs, sfs, csys, angs = ld.raw_params
                            ratio = (new_val / ld.current_value) if abs(ld.current_value) > 1e-9 else 1.0
                            new_sfs = [float(x) * ratio for x in sfs]
                            ret = bg.sap_model.LoadCases.ResponseSpectrum.SetLoads(
                                ld.name, int(n_ld), list(ld_names), list(funcs), new_sfs, list(csys), list(angs)
                            )
                            if check_oapi_ret(ret, f"RespSpec.SetLoads({ld.name})", raise_on_error=False):
                                res_item.updated_loads.append(f"{ld.name}: SF {ld.current_value:.4f} -> {new_val:.4f}")
                            else:
                                res_item.warnings.append(f"تغییر مقیاس طیفی {ld.name} ناموفق بود (ret={ret}).")

                    bg.sap_model.File.Save(str(dst_path))
                    if cfg.run_analysis:
                        self.log.info(f"در حال اجرای تحلیل روی زیرمدل {dst_path.name} ...")
                        res_item.analysis_ran = bg.run_analysis()
                        bg.sap_model.File.Save(str(dst_path))
                except Exception as exc:
                    msg = f"خطا در ساخت زیرمدل {cfg.folder_name}: {exc}"
                    res_item.warnings.append(msg)
                    self.diag.error("ModelCloner", cfg.folder_name, msg)
                finally:
                    bg.close(save=False)

                results.append(res_item)
                self.log.info(
                    f"✔ زیرمدل '{cfg.folder_name}' ذخیره شد: {dst_path} | بارهای ویرایش‌شده: {len(res_item.updated_loads)}"
                )

        return results

    @staticmethod
    def build_standard_2800_configs(
        omega_x: float = 3.0,
        omega_y: float = 3.0,
        rho_x: float = 1.2,
        rho_y: float = 1.2,
        c_drift_x: Optional[float] = None,
        c_drift_y: Optional[float] = None,
        drift_scale_x: Optional[float] = None,
        drift_scale_y: Optional[float] = None,
        run_analysis: bool = False,
    ) -> List[SubModelConfig]:
        """تولید آماده پیکربندی هر سه زیرمدل استاندارد ۲۸۰۰ (drift, tashdid, ro)."""
        return [
            SubModelConfig(
                folder_name="drift",
                suffix="_Drift",
                override_c_x=c_drift_x,
                override_c_y=c_drift_y,
                scale_x=drift_scale_x,
                scale_y=drift_scale_y,
                run_analysis=run_analysis,
            ),
            SubModelConfig(
                folder_name="tashdid",
                suffix="_Tashdid",
                scale_x=omega_x,
                scale_y=omega_y,
                run_analysis=run_analysis,
            ),
            SubModelConfig(
                folder_name="ro",
                suffix="_Ro",
                scale_x=rho_x,
                scale_y=rho_y,
                run_analysis=run_analysis,
            ),
        ]