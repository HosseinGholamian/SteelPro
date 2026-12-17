# -*- coding: utf-8 -*-
"""
core/injector.py
ماژول Pre-Processor برای ساخت خودکار مصالح، مقاطع استاندارد/ورقی، لیست Auto-Select
و ترکیب‌بارهای مبحث ۶ و ۱۰ (شامل ترکیب تشدید Ω0) مستقیم داخل ETABS
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from config.catalogs import (
    IPB_CATALOG_MM,
    IPE_CATALOG_MM,
    STEEL_MATERIALS_CATALOG,
    build_inbc6_lrfd_combos,
)
from core.etabs_client import EtabsClient
from core.logger import check_oapi_ret, debug_step, get_diagnostics, get_logger
from core.models import UNIT_KN_M_C


@dataclass
class SectionSpec:
    """مشخصات یک مقطع پیشنهادی برای پیش‌نمایش و تزریق به ETABS (ابعاد ورودی بر حسب mm)."""
    name: str
    shape: str                  # "I" | "BOX" | "CHANNEL" | "DOUBLE_CHANNEL" | "PIPE" | "CRS_GENERAL"
    material: str = "ST37"
    d_mm: float = 300.0         # عمق کل (T3) یا قطر بیرونی لوله
    bf_mm: float = 150.0        # عرض بال (T2)
    tf_mm: float = 12.0         # ضخامت بال
    tw_mm: float = 8.0          # ضخامت جان (یا ضخامت دیواره لوله/باکس)
    bf_bot_mm: Optional[float] = None
    tf_bot_mm: Optional[float] = None
    back_to_back_mm: float = 0.0  # فاصله پشت‌به‌پشت در دوبل ناودانی (2UNP)

    def calc_area_cm2(self) -> float:
        """مساحت تقریبی مقطع (cm²) برای نمایش در جدول پیش‌نمایش GUI."""
        d, bf, tf, tw = self.d_mm, self.bf_mm, self.tf_mm, self.tw_mm
        if self.shape == "I":
            bfb = self.bf_bot_mm or bf
            tfb = self.tf_bot_mm or tf
            hw = max(0.0, d - tf - tfb)
            return round((bf * tf + bfb * tfb + hw * tw) / 100.0, 2)
        if self.shape == "BOX":
            area_mm2 = d * bf - max(0.0, d - 2 * tf) * max(0.0, bf - 2 * tw)
            return round(area_mm2 / 100.0, 2)
        if self.shape == "PIPE":
            ri = max(0.0, d / 2.0 - tw)
            return round(math.pi * ((d / 2.0) ** 2 - ri ** 2) / 100.0, 2)
        if self.shape == "CRS_GENERAL":
            # دو I عمود بر هم (منهای همپوشانی مرکزی جان)
            a_one = 2 * bf * tf + max(0.0, d - 2 * tf) * tw
            return round((2 * a_one - tw * tw) / 100.0, 2)
        if self.shape == "DOUBLE_CHANNEL":
            a_one = 2 * bf * tf + max(0.0, d - 2 * tf) * tw
            return round(2 * a_one / 100.0, 2)
        if self.shape == "DOUBLE_I":
            a_one = 2.0 * bf * tf + max(0.0, d - 2.0 * tf) * tw
            return round((2.0 * a_one) / 100.0, 2)
        return round((2 * bf * tf + max(0.0, d - 2 * tf) * tw) / 100.0, 2)

    def calc_weight_kg_m(self) -> float:
        """وزن واحد طول تقریبی (kg/m) برای برآورد سریع مهندسی."""
        return round(self.calc_area_cm2() * 0.785, 2)


@dataclass
class InjectionReport:
    """گزارش دقیق عملیات تزریق برای نمایش در کنسول یا GUI."""
    created_materials: List[str] = field(default_factory=list)
    created_sections: List[str] = field(default_factory=list)
    created_autoselects: List[str] = field(default_factory=list)
    created_combos: List[str] = field(default_factory=list)
    skipped: List[str] = field(default_factory=list)
    failed: Dict[str, str] = field(default_factory=dict)

    def summary(self) -> str:
        return (
            f"مصالح: {len(self.created_materials)} | مقاطع: {len(self.created_sections)} | "
            f"AutoSelect: {len(self.created_autoselects)} | ترکیب‌بارها: {len(self.created_combos)} | "
            f"ردشده: {len(self.skipped)} | خطا: {len(self.failed)}"
        )


class EtabsInjector:
    """ساخت امن و قابل‌پیش‌نمایش مصالح، مقاطع و ترکیب‌بارها داخل مدل باز ETABS."""

    def __init__(self, client: EtabsClient) -> None:
        self.client = client
        self.log = get_logger("Injector")
        self.diag = get_diagnostics()

    def _ensure_unlocked(self, auto_unlock: bool = True) -> None:
        if self.client.is_model_locked():
            if not auto_unlock:
                raise RuntimeError("مدل ETABS قفل است. برای تزریق مقاطع/ترکیب‌بارها باید قفل مدل باز شود.")
            self.log.warning("مدل قفل بود؛ باز کردن قفل مدل برای اعمال تغییرات Pre-Processor...")
            self.client.set_model_locked(False)
        self.client.set_units(UNIT_KN_M_C)

    # ==========================================================================
    # ۱. تزریق مصالح فولادی (ST37, ST52, A36, A992 یا مصالح سفارشی)
    # ==========================================================================
    def inject_steel_material(
        self,
        name: str,
        fy_mpa: float = 240.0,
        fu_mpa: float = 370.0,
        ry: float = 1.15,
        rt: float = 1.15,
        e_mpa: float = 200_000.0,
        weight_kn_m3: float = 78.5,
        auto_unlock: bool = True,
    ) -> bool:
        self._ensure_unlocked(auto_unlock=auto_unlock)
        sap = self.client.sap_model

        # ۱: تعریف مصالح از نوع Steel (کد 1)
        ret1 = sap.PropMaterial.SetMaterial(name, 1)
        check_oapi_ret(ret1, f"SetMaterial({name})")

        # ۲: خواص الاستیک همسانگرد (واحد kN/m²)
        ret2 = sap.PropMaterial.SetMPIsotropic(name, e_mpa * 1000.0, 0.30, 1.17e-5)
        check_oapi_ret(ret2, f"SetMPIsotropic({name})", raise_on_error=False)

        # ۳: وزن مخصوص (کد 1 = Weight per unit volume)
        ret3 = sap.PropMaterial.SetWeightAndMass(name, 1, weight_kn_m3)
        check_oapi_ret(ret3, f"SetWeightAndMass({name})", raise_on_error=False)

        # ۴: خواص فولادی (Fy, Fu, EFy, EFu)
        fy = fy_mpa * 1000.0
        fu = fu_mpa * 1000.0
        efy = fy * ry
        efu = fu * rt

        ok_steel = False
        for mname, args in (
            ("SetOSteel_1", (name, fy, fu, efy, efu, 1, 2, 0.015, 0.11, 0.17, -0.1)),
            ("SetOSteel",   (name, fy, fu, efy, efu, 1, 2, 0.015, 0.11, 0.17)),
        ):
            fn = getattr(sap.PropMaterial, mname, None)
            if fn is None:
                continue
            try:
                r = fn(*args)
                if check_oapi_ret(r, f"{mname}({name})", raise_on_error=False):
                    ok_steel = True
                    break
            except Exception as exc:
                self.log.debug(f"{mname} برای {name} ناموفق: {exc}")

        if not ok_steel:
            self.diag.warn("Injector.Material", name, "ثبت Fy/Fu فولاد با OAPI انجام نشد.")
        else:
            self.log.info(f"✔ مصالح '{name}' (Fy={fy_mpa}, Fu={fu_mpa} MPa) در ETABS ثبت شد.")
        return ok_steel

    def inject_standard_materials(self, names: Optional[List[str]] = None) -> InjectionReport:
        rep = InjectionReport()
        targets = names or ["ST37", "ST52"]
        with debug_step(f"تزریق {len(targets)} مصالح فولادی", "Injector"):
            for mname in targets:
                spec = STEEL_MATERIALS_CATALOG.get(mname.upper())
                if not spec:
                    rep.failed[mname] = "در کاتالوگ استاندارد یافت نشد."
                    continue
                try:
                    self.inject_steel_material(mname, **spec)
                    rep.created_materials.append(mname)
                except Exception as exc:
                    rep.failed[mname] = str(exc)
                    self.diag.error("Injector.Material", mname, str(exc))
        return rep

    # ==========================================================================
    # ۲. ساخت لیست پیش‌فرض مقاطع (برای پیش‌نمایش و تزریق)
    # ==========================================================================
    @staticmethod
    def generate_preset_sections(
        material: str = "ST37",
        include_ipe: bool = True,
        include_ipb: bool = True,
        box_sizes_mm: Optional[List[Tuple[int, int]]] = None,
        pg_specs_mm: Optional[List[Tuple[int, int, int, int]]] = None,
    ) -> List[SectionSpec]:
        """تولید سریع مجموعه جامع مقاطع استاندارد و ساخته شده (قابل ویرایش در GUI)."""
        specs: List[SectionSpec] = []

        if include_ipe:
            for name, (d, bf, tf, tw) in IPE_CATALOG_MM.items():
                specs.append(SectionSpec(name=name, shape="I", material=material, d_mm=d, bf_mm=bf, tf_mm=tf, tw_mm=tw))

        if include_ipb:
            for name, (d, bf, tf, tw) in IPB_CATALOG_MM.items():
                specs.append(SectionSpec(name=name, shape="I", material=material, d_mm=d, bf_mm=bf, tf_mm=tf, tw_mm=tw))

        if box_sizes_mm:
            for b_mm, t_mm in box_sizes_mm:
                specs.append(
                    SectionSpec(
                        name=f"BOX{b_mm}x{t_mm}",
                        shape="BOX",
                        material=material,
                        d_mm=float(b_mm),
                        bf_mm=float(b_mm),
                        tf_mm=float(t_mm),
                        tw_mm=float(t_mm),
                    )
                )

        if pg_specs_mm:
            for d_mm, bf_mm, tf_mm, tw_mm in pg_specs_mm:
                specs.append(
                    SectionSpec(
                        name=f"PG{d_mm}x{bf_mm}x{tf_mm}x{tw_mm}",
                        shape="I",
                        material=material,
                        d_mm=float(d_mm),
                        bf_mm=float(bf_mm),
                        tf_mm=float(tf_mm),
                        tw_mm=float(tw_mm),
                    )
                )

        return specs
    def _inject_double_i_general(self, sp: SectionSpec) -> int:
        """محاسبه دقیق خواص تحلیلی ستون دوبل (2IPE / 2IPB) کنار هم با فاصله آزاد back_to_back_mm."""
        d = sp.d_mm / 1000.0
        bf = sp.bf_mm / 1000.0
        tf = sp.tf_mm / 1000.0
        tw = sp.tw_mm / 1000.0
        gap = max(0.0, sp.back_to_back_mm / 1000.0)
        hw = max(1e-4, d - 2.0 * tf)

        a1 = 2.0 * bf * tf + hw * tw
        i33_1 = (bf * d ** 3 - (bf - tw) * hw ** 3) / 12.0
        i22_1 = (2.0 * tf * bf ** 3 + hw * tw ** 3) / 12.0
        z33_1 = bf * tf * (d - tf) + 0.25 * tw * hw ** 2
        j_1 = (2.0 * bf * tf ** 3 + hw * tw ** 3) / 3.0

        xc = 0.5 * (bf + gap)
        b_tot = 2.0 * bf + gap
        area = 2.0 * a1
        i33 = 2.0 * i33_1
        i22 = 2.0 * (i22_1 + a1 * (xc ** 2))
        s33 = i33 / (d / 2.0)
        s22 = i22 / (b_tot / 2.0)
        z33 = 2.0 * z33_1
        z22 = 2.0 * a1 * xc
        r33 = math.sqrt(i33 / area)
        r22 = math.sqrt(i22 / area)
        as2 = 2.0 * d * tw
        as3 = 4.0 * bf * tf
        j_val = 2.0 * j_1

        return self.client.sap_model.PropFrame.SetGeneral(
            sp.name, sp.material, d, b_tot, area, as2, as3, j_val, i33, i22, s33, s22, z33, z22, r33, r22
        )

    @staticmethod
    def get_full_iranian_section_catalog(material: str = "ST37") -> Dict[str, List[SectionSpec]]:
        """
        کاتالوگ کامل و دسته‌بندی‌شده مقاطع رایج اسکلت فلزی ایران برای انتخاب تیک‌زدنی در Pre-Processor:
        ستون‌های BOX، H/IPB، دوبل 2IPE، صلیبی CRS، تیرهای IPE، تیرورق PG و مهاربندهای 2UNP/قوطی.
        """
        catalog: Dict[str, List[SectionSpec]] = {
            "ستون‌های جعبه‌ای (BOX)": [
                SectionSpec(f"BOX{b}x{t}", "BOX", material, float(b), float(b), float(t), float(t))
                for b, t in [
                    (200, 10), (200, 12), (250, 10), (250, 12), (250, 15),
                    (300, 12), (300, 15), (300, 20), (350, 15), (350, 20), (350, 25),
                    (400, 15), (400, 20), (400, 25), (450, 20), (450, 25), (500, 25), (500, 30),
                ]
            ],
            "ستون‌های بال‌پهن (H / IPB)": [
                SectionSpec(name, "I", material, d, bf, tf, tw)
                for name, (d, bf, tf, tw) in IPB_CATALOG_MM.items()
            ],
            "ستون‌های دوبل (2IPE)": [
                SectionSpec(f"2{name}", "DOUBLE_I", material, d, bf, tf, tw, back_to_back_mm=0.0)
                for name, (d, bf, tf, tw) in IPE_CATALOG_MM.items()
                if d in (140, 160, 180, 200, 220, 240, 270, 300, 330, 360)
            ],
            "ستون‌های صلیبی (CRS)": [
                SectionSpec(f"CRS_{d}x{bf}x{tf}x{tw}", "CRS_GENERAL", material, float(d), float(bf), float(tf), float(tw))
                for d, bf, tf, tw in [
                    (250, 150, 12, 8), (300, 180, 15, 10), (350, 200, 15, 10),
                    (350, 200, 20, 12), (400, 220, 20, 12), (450, 250, 20, 15), (500, 250, 25, 15),
                ]
            ],
            "تیرهای نوردشده (IPE)": [
                SectionSpec(name, "I", material, d, bf, tf, tw)
                for name, (d, bf, tf, tw) in IPE_CATALOG_MM.items()
            ],
            "تیرورق‌ها (PG / PLG)": [
                SectionSpec(f"PG{d}x{bf}x{tf}x{tw}", "I", material, float(d), float(bf), float(tf), float(tw))
                for d, bf, tf, tw in [
                    (300, 150, 12, 8), (350, 150, 12, 8), (350, 180, 15, 8),
                    (400, 180, 15, 10), (400, 200, 15, 10), (450, 200, 15, 10),
                    (450, 200, 20, 10), (500, 200, 20, 10), (500, 250, 20, 12),
                    (600, 250, 20, 12), (600, 250, 25, 12), (700, 300, 25, 15),
                ]
            ],
            "مهاربندها (2UNP و قوطی)": [
                SectionSpec(f"2UNP{h}", "DOUBLE_CHANNEL", material, float(h), float(bf), float(tf), float(tw), back_to_back_mm=15.0)
                for h, bf, tf, tw in [
                    (100, 50, 8.5, 6.0), (120, 55, 9.0, 7.0), (140, 60, 10.0, 7.0),
                    (160, 65, 10.5, 7.5), (180, 70, 11.0, 8.0), (200, 75, 11.5, 8.5),
                    (220, 80, 12.5, 9.0), (240, 85, 13.0, 9.5),
                ]
            ] + [
                SectionSpec(f"TUBE{b}x{t}", "BOX", material, float(b), float(b), float(t), float(t))
                for b, t in [(120, 8), (140, 8), (160, 10), (180, 10), (200, 12), (220, 12), (250, 15)]
            ],
        }
        return catalog
    def inject_sections(
        self,
        specs: List[SectionSpec],
        auto_select_groups: Optional[Dict[str, List[str]]] = None,
        auto_unlock: bool = True,
    ) -> InjectionReport:
        """تزریق دسته‌ای مقاطع و لیست‌های Auto-Select به مدل ETABS."""
        self._ensure_unlocked(auto_unlock=auto_unlock)
        sap = self.client.sap_model
        rep = InjectionReport()

        with debug_step(f"تزریق {len(specs)} مقطع فریم به ETABS", "Injector.Sections"):
            for sp in specs:
                try:
                    d = sp.d_mm / 1000.0
                    bf = sp.bf_mm / 1000.0
                    tf = sp.tf_mm / 1000.0
                    tw = sp.tw_mm / 1000.0
                    bf_bot = (sp.bf_bot_mm / 1000.0) if sp.bf_bot_mm else bf
                    tf_bot = (sp.tf_bot_mm / 1000.0) if sp.tf_bot_mm else tf

                    if sp.shape == "I":
                        ret = sap.PropFrame.SetISection(sp.name, sp.material, d, bf, tf, tw, bf_bot, tf_bot)
                    elif sp.shape == "BOX":
                        ret = sap.PropFrame.SetTube(sp.name, sp.material, d, bf, tf, tw)
                    elif sp.shape == "CHANNEL":
                        ret = sap.PropFrame.SetChannel(sp.name, sp.material, d, bf, tf, tw)
                    elif sp.shape == "DOUBLE_CHANNEL":
                        dis = sp.back_to_back_mm / 1000.0
                        ret = sap.PropFrame.SetDblChannel(sp.name, sp.material, d, bf, tf, tw, dis)
                    elif sp.shape == "PIPE":
                        ret = sap.PropFrame.SetPipe(sp.name, sp.material, d, tw)
                    elif sp.shape == "CRS_GENERAL":
                        ret = self._inject_cruciform_general(sp)
                    elif sp.shape == "DOUBLE_I":
                        ret = self._inject_double_i_general(sp)
                    else:
                        rep.failed[sp.name] = f"نوع مقطع پشتیبانی‌نشده: {sp.shape}"
                        continue

                    if check_oapi_ret(ret, f"InjectSection({sp.name})", raise_on_error=False):
                        rep.created_sections.append(sp.name)
                    else:
                        rep.failed[sp.name] = f"کد خطای OAPI: {ret}"
                except Exception as exc:
                    rep.failed[sp.name] = str(exc)
                    self.diag.error("Injector.Sections", sp.name, str(exc))

            # ساخت لیست‌های Auto-Select (مثلاً AUTO_BEAM_IPE یا AUTO_COL_BOX)
            if auto_select_groups:
                for list_name, member_secs in auto_select_groups.items():
                    if not member_secs:
                        continue
                    ok_as = False
                    for mname in ("SetAutoSelectSteel", "SetAutoSelect"):
                        fn = getattr(sap.PropFrame, mname, None)
                        if fn is None:
                            continue
                        try:
                            r = fn(list_name, len(member_secs), member_secs, member_secs[0])
                            if check_oapi_ret(r, f"{mname}({list_name})", raise_on_error=False):
                                ok_as = True
                                break
                        except Exception as exc:
                            self.log.debug(f"{mname}({list_name}) ناموفق: {exc}")
                    if ok_as:
                        rep.created_autoselects.append(list_name)
                    else:
                        rep.failed[list_name] = "ساخت Auto-Select List ناموفق بود."

        self.client._bulk_section_cache = None  # ابطال کش مقاطع پس از تزریق
        self.log.info(f"نتیجه تزریق مقاطع -> {rep.summary()}")
        return rep

    def _inject_cruciform_general(self, sp: SectionSpec) -> int:
        """محاسبه دقیق خواص تحلیلی مقطع صلیبی متقارن و تزریق به‌صورت General Section."""
        d = sp.d_mm / 1000.0
        bf = sp.bf_mm / 1000.0
        tf = sp.tf_mm / 1000.0
        tw = sp.tw_mm / 1000.0
        hw = max(1e-4, d - 2.0 * tf)

        # خواص یک I شکل
        a_i = 2.0 * bf * tf + hw * tw
        i33_i = (bf * d ** 3 - (bf - tw) * hw ** 3) / 12.0
        i22_i = (2.0 * tf * bf ** 3 + hw * tw ** 3) / 12.0
        z33_i = bf * tf * (d - tf) + 0.25 * tw * hw ** 2
        z22_i = 0.5 * tf * bf ** 2 + 0.25 * hw * tw ** 2
        j_i = (2.0 * bf * tf ** 3 + hw * tw ** 3) / 3.0

        # دو I عمود بر هم (کسر مربع مرکزی tw×tw)
        area = 2.0 * a_i - tw ** 2
        i33 = i33_i + i22_i - (tw ** 4) / 12.0
        i22 = i33
        s33 = i33 / (d / 2.0)
        s22 = s33
        z33 = z33_i + z22_i - 0.25 * (tw ** 3)
        z22 = z33
        r33 = math.sqrt(i33 / area)
        r22 = r33
        as2 = d * tw + 2.0 * bf * tf
        as3 = as2
        j_val = 2.0 * j_i

        self.diag.warn(
            "Injector.Sections",
            sp.name,
            "مقطع صلیبی به‌صورت General با خواص تحلیلی دقیق ساخته شد.",
            hint="برای طراحی فولادی داخلی خود ETABS، معادل این مقطع را در Section Designer نیز بررسی کنید.",
        )
        return self.client.sap_model.PropFrame.SetGeneral(
            sp.name, sp.material, d, d, area, as2, as3, j_val, i33, i22, s33, s22, z33, z22, r33, r22
        )

    # ==========================================================================
    # ۳. پیش‌نمایش و تزریق ترکیب‌بارهای مبحث ۶ و ۱۰ (شامل تشدید Ω0)
    # ==========================================================================
    @staticmethod
    def preview_inbc6_combos(
        dead: List[str],
        live_full: List[str],
        live_red: List[str],
        snow: List[str],
        ex_cases: List[str],
        ey_cases: List[str],
        omega_x: float = 3.0,
        omega_y: float = 3.0,
        rho_x: float = 1.0,
        rho_y: float = 1.0,
        sds_ev_factor: float = 0.2,
    ) -> Dict[str, List[Tuple[str, float]]]:
        """تولید دیکشنری ترکیب‌بارها برای پیش‌نمایش و ویرایش کاربر پیش از تزریق به ETABS."""
        return build_inbc6_lrfd_combos(
            dead=dead, live_full=live_full, live_red=live_red, snow=snow,
            ex_cases=ex_cases, ey_cases=ey_cases,
            omega_x=omega_x, omega_y=omega_y,
            rho_x=rho_x, rho_y=rho_y, sds_ev_factor=sds_ev_factor,
        )

    def inject_load_combos(
        self,
        combos: Dict[str, List[Tuple[str, float]]],
        overwrite: bool = False,
        add_envelope_name: Optional[str] = "ENV_LRFD",
        auto_unlock: bool = True,
    ) -> InjectionReport:
        """تزریق مستقیم ترکیب‌بارها (و در صورت نیاز ترکیب Envelope) داخل ETABS."""
        self._ensure_unlocked(auto_unlock=auto_unlock)
        sap = self.client.sap_model
        rep = InjectionReport()

        existing = set(self.client.get_load_combos())
        valid_cases = set(self.client.get_load_cases())

        with debug_step(f"تزریق {len(combos)} ترکیب‌بار به ETABS", "Injector.Combos"):
            for cb_name, items in combos.items():
                if not items:
                    continue
                if cb_name in existing:
                    if not overwrite:
                        rep.skipped.append(cb_name)
                        continue
                    try:
                        sap.RespCombo.Delete(cb_name)
                    except Exception:
                        pass

                try:
                    ret_add = sap.RespCombo.Add(cb_name, 0)  # 0 = Linear Add
                    if not check_oapi_ret(ret_add, f"RespCombo.Add({cb_name})", raise_on_error=False):
                        rep.failed[cb_name] = f"خطا در ایجاد ترکیب‌بار (ret={ret_add})"
                        continue

                    missing_cases = []
                    for case_name, sf in items:
                        if case_name not in valid_cases and case_name not in existing:
                            missing_cases.append(case_name)
                            continue
                        cname_type = 0 if case_name in valid_cases else 1
                        sap.RespCombo.SetCaseList(cb_name, cname_type, case_name, float(sf))

                    if missing_cases:
                        self.diag.warn(
                            "Injector.Combos",
                            cb_name,
                            f"کیس‌های {missing_cases} در مدل وجود نداشتند و از ترکیب حذف شدند.",
                        )

                    rep.created_combos.append(cb_name)
                    existing.add(cb_name)
                except Exception as exc:
                    rep.failed[cb_name] = str(exc)
                    self.diag.error("Injector.Combos", cb_name, str(exc))

            # ساخت ترکیب Envelope اختیاری از ترکیب‌های عادی (بدون تشدید)
            if add_envelope_name and rep.created_combos:
                norm_combos = [c for c in rep.created_combos if not c.upper().startswith("TASHDID")]
                if norm_combos:
                    if add_envelope_name in existing and overwrite:
                        try:
                            sap.RespCombo.Delete(add_envelope_name)
                        except Exception:
                            pass
                    if add_envelope_name not in existing or overwrite:
                        if check_oapi_ret(sap.RespCombo.Add(add_envelope_name, 1), f"AddEnv({add_envelope_name})", False):
                            for nc in norm_combos:
                                sap.RespCombo.SetCaseList(add_envelope_name, 1, nc, 1.0)
                            rep.created_combos.append(add_envelope_name)

        self.log.info(f"نتیجه تزریق ترکیب‌بارها -> {rep.summary()}")
        return rep