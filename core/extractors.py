# -*- coding: utf-8 -*-
"""
core/extractors.py
استخراج کامل و مستقل از پروژه:
  - نگاشت خودکار بارها و ترکیب‌بارها (Load Auto-Mapper)
  - استخراج چندلایه مقاطع (استاندارد + Section Designer + پارسر هوشمند نام)
  - استخراج تیرها، ستون‌ها، مهاربندها، گره‌ها و نیروهای داخلی با کش سریع
"""

from __future__ import annotations

import math
import re
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from config.catalogs import IPB_CATALOG_MM, IPE_CATALOG_MM
from config.project_config import ProjectConfig
from core.etabs_client import EtabsClient
from core.logger import debug_step, get_diagnostics, get_logger
from core.models import (
    PROP_TYPE_MAP,
    BeamData,
    BraceData,
    ColumnData,
    JointData,
    LoadMapping,
    MaterialProps,
    SectionGeometry,
    StationForces,
    StructuralModelSnapshot,
)


# ==============================================================================
# ۱. نگاشت هوشمند بارها و ترکیب‌بارها (Load Auto-Mapper)
# ==============================================================================
def auto_map_loads(client: EtabsClient, existing: Optional[LoadMapping] = None) -> LoadMapping:
    """
    شناسایی خودکار کیس‌های ثقلی و ترکیب‌بارهای لرزه‌ای/تشدید بدون وابستگی به نام ثابت.
    اگر کاربر قبلاً نگاشت دستی ذخیره کرده باشد، فقط موارد خالی تکمیل می‌شوند.
    """
    log = get_logger("AutoMapper")
    diag = get_diagnostics()

    patterns = client.get_load_patterns()
    cases = client.get_load_cases()
    combos = client.get_load_combos()
    case_set = set(cases)

    mapping = existing if existing is not None else LoadMapping()

    # ۱) شناسایی کیس‌های ثقلی بر اساس نوع واقعی Load Pattern + نام‌گذاری متداول
    quake_x_cases: List[str] = []
    quake_y_cases: List[str] = []

    if not mapping.all_gravity_cases():
        has_explicit_half = any(
                any(k in kname.upper() for k in ("0.5", "05", "RED")) for kname in patterns
            )
        
        for pname, ptype in patterns.items():
            if pname not in case_set:
                continue
            up = pname.upper()
            if ptype in ("Dead", "SuperDead"):
                mapping.dead_cases.append(pname)
            elif ptype == "Snow":
                mapping.snow_cases.append(pname)
            elif ptype in ("Live", "ReduceLive", "RoofLive"):
                if any(k in up for k in ("0.5", "05", "RED", "LIVE_05")):
                    mapping.live_reduced_cases.append(pname)
                elif any(k in up for k in ("1.0", "10", "PART", "ROOF", "STAIR", "PARK", "GARAGE")):
                    mapping.live_full_cases.append(pname)
                elif ptype == "ReduceLive":
                    mapping.live_reduced_cases.append(pname)
                elif has_explicit_half and up in ("LL", "LIVE"):
                    mapping.live_full_cases.append(pname)
                else:
                    mapping.live_reduced_cases.append(pname)

    # شناسایی تمام کیس‌های زلزله (استاتیکی و طیفی) برای تحلیل ترکیب‌بارها
    for cname in cases:
        up = cname.upper()
        ptype = patterns.get(cname, "")
        is_quake = (ptype in ("Quake", "QuakeDrift")) or any(
            k in up for k in ("EX", "EY", "EQX", "EQY", "SPECX", "SPECY", "SPX", "SPY", "SX", "SY")
        )
        if not is_quake:
            continue
        if "DRIFT" in up or ptype == "QuakeDrift":
            continue
        # تشخیص جهت X یا Y
        has_x = bool(re.search(r"(^|[^A-Z])(E|EQ|SPEC|SP|S)X", up)) or up.endswith("X") or "X_" in up or "X+" in up or "X-" in up
        has_y = bool(re.search(r"(^|[^A-Z])(E|EQ|SPEC|SP|S)Y", up)) or up.endswith("Y") or "Y_" in up or "Y+" in up or "Y-" in up
        if has_x and not has_y:
            quake_x_cases.append(cname)
        elif has_y and not has_x:
            quake_y_cases.append(cname)

    qx_set = set(quake_x_cases)
    qy_set = set(quake_y_cases)

    # ۲) باز کردن محتوای ترکیب‌بارها برای تشخیص EX / EY / TASHDID (Ω0 >= 1.7)
    def expand_combo_factors(combo_name: str, depth: int = 0) -> Dict[str, float]:
        if depth > 4:
            return {}
        factors: Dict[str, float] = {}
        for kind, cname, sf in client.get_combo_items(combo_name):
            if kind == "Case":
                factors[cname] = max(factors.get(cname, 0.0), abs(sf))
            else:
                sub = expand_combo_factors(cname, depth + 1)
                for sk, sv in sub.items():
                    factors[sk] = max(factors.get(sk, 0.0), abs(sf * sv))
        return factors

    if not mapping.quake_x_combos and not mapping.quake_y_combos:
        for cb in combos:
            up_cb = cb.upper()
            if "DRIFT" in up_cb or "SERV" in up_cb or "ASD" in up_cb:
                continue
            facs = expand_combo_factors(cb)
            if not facs:
                continue

            max_fx = max((facs[c] for c in facs if c in qx_set), default=0.0)
            max_fy = max((facs[c] for c in facs if c in qy_set), default=0.0)
            if max_fx <= 1e-4 and max_fy <= 1e-4:
                continue

            is_tashdid = (
                bool(re.search(r"(^|[^A-Z])(TASH|TASHDID|OMEGA|OM0|OM_|AMP|AMPL|OVER|OVS|EMH|E_MH)([^A-Z]|$|\d)", up_cb))
                or max(max_fx, max_fy) >= 1.7
            )

            if max_fx >= max_fy and max_fx > 0.0:
                if is_tashdid:
                    mapping.tashdid_x_combos.append(cb)
                else:
                    mapping.quake_x_combos.append(cb)
            elif max_fy > max_fx and max_fy > 0.0:
                if is_tashdid:
                    mapping.tashdid_y_combos.append(cb)
                else:
                    mapping.quake_y_combos.append(cb)

    log.info(
        f"نگاشت خودکار بارها -> Dead={mapping.dead_cases} | LiveFull={mapping.live_full_cases} | "
        f"LiveRed={mapping.live_reduced_cases} | Snow={mapping.snow_cases}"
    )
    log.info(
        f"ترکیب‌بارهای شناسایی‌شده -> QuakeX={len(mapping.quake_x_combos)}, "
        f"QuakeY={len(mapping.quake_y_combos)}, TashdidX={len(mapping.tashdid_x_combos)}, "
        f"TashdidY={len(mapping.tashdid_y_combos)}"
    )

    if not mapping.dead_cases:
        diag.warn(
            "AutoMapper", "DeadCases",
            "هیچ بار مرده‌ای (Dead/SuperDead) به صورت خودکار پیدا نشد.",
            hint="در تنظیمات Load Mapping بارهای مرده پروژه را دستی انتخاب کنید.",
        )
    if not mapping.quake_x_combos and not mapping.quake_y_combos:
        diag.warn(
            "AutoMapper", "QuakeCombos",
            "هیچ ترکیب‌بار لرزه‌ای (EX/EY) پیدا نشد.",
            hint="نام کیس‌های زلزله را بررسی کنید یا از بخش Pre-Processor ترکیب‌بارهای استاندارد مبحث ۶ را تزریق کنید.",
        )

    return mapping


# ==============================================================================
# ۲. استخراج جامع و چندلایه مقاطع (استاندارد + Section Designer + پارسر هوشمند)
# ==============================================================================
def _parse_section_from_name(section_name: str, sec: SectionGeometry) -> bool:
    """
    پارسر هوشمند پشتیبان برای مقاطع ساخته‌شده (صلیبی، باکس، تیرورق، دوبل IPE/IPB)
    وقتی OAPI مستقیم ابعاد مقطع Section Designer را برنگرداند.
    """
    name = section_name.strip()
    up = name.upper()

    # ۱) الگوی صلیبی: CRS_b250*25_h400*10 یا CRS_450x250x20x15
    m_crs = re.match(r"CRS[_-]?B(\d+(?:\.\d+)?)[*X](\d+(?:\.\d+)?)[_-]H(\d+(?:\.\d+)?)[*X](\d+(?:\.\d+)?)", up)
    if m_crs:
        sec.shape_family = "CRS"
        sec.bf = float(m_crs.group(1)) / 1000.0
        sec.tf = float(m_crs.group(2)) / 1000.0
        sec.d = float(m_crs.group(3)) / 1000.0
        sec.tw = float(m_crs.group(4)) / 1000.0
        sec.bf_bot, sec.tf_bot = sec.bf, sec.tf
        sec.source = "NAME_PARSER"
        return True

    m_crs4 = re.match(r"CRS[_-]?(\d+(?:\.\d+)?)[*X](\d+(?:\.\d+)?)[*X](\d+(?:\.\d+)?)[*X](\d+(?:\.\d+)?)", up)
    if m_crs4:
        sec.shape_family = "CRS"
        sec.d = float(m_crs4.group(1)) / 1000.0
        sec.bf = float(m_crs4.group(2)) / 1000.0
        sec.tf = float(m_crs4.group(3)) / 1000.0
        sec.tw = float(m_crs4.group(4)) / 1000.0
        sec.bf_bot, sec.tf_bot = sec.bf, sec.tf
        sec.source = "NAME_PARSER"
        return True

    # ۲) الگوی باکس: BOX300X300X15 یا BOX_300*15
    m_box3 = re.match(r"BOX[_-]?(\d+(?:\.\d+)?)[*X](\d+(?:\.\d+)?)[*X](\d+(?:\.\d+)?)", up)
    if m_box3:
        sec.shape_family = "BOX"
        sec.d = float(m_box3.group(1)) / 1000.0
        sec.bf = float(m_box3.group(2)) / 1000.0
        t_val = float(m_box3.group(3)) / 1000.0
        sec.tf = sec.tw = sec.tf_bot = t_val
        sec.bf_bot = sec.bf
        sec.source = "NAME_PARSER"
        return True

    m_box2 = re.match(r"BOX[_-]?(\d+(?:\.\d+)?)[*X](\d+(?:\.\d+)?)", up)
    if m_box2:
        sec.shape_family = "BOX"
        sec.d = sec.bf = sec.bf_bot = float(m_box2.group(1)) / 1000.0
        t_val = float(m_box2.group(2)) / 1000.0
        sec.tf = sec.tw = sec.tf_bot = t_val
        sec.source = "NAME_PARSER"
        return True

    # ۳) الگوی تیرورق: PG400X200X12X8 یا PLG500_200*15_10
    m_pg = re.match(r"(?:PG|PLG|I)[_-]?(\d+(?:\.\d+)?)[*X_](\d+(?:\.\d+)?)[*X_](\d+(?:\.\d+)?)[*X_](\d+(?:\.\d+)?)", up)
    if m_pg:
        sec.shape_family = "I"
        sec.d = float(m_pg.group(1)) / 1000.0
        sec.bf = sec.bf_bot = float(m_pg.group(2)) / 1000.0
        sec.tf = sec.tf_bot = float(m_pg.group(3)) / 1000.0
        sec.tw = float(m_pg.group(4)) / 1000.0
        sec.source = "NAME_PARSER"
        return True

    # ۴) مقاطع دوبل یا تکی IPE / IPB (مثلاً 2IPE240 یا CRS_2IPB300)
    m_std = re.search(r"(2)?(IPE|IPB)(\d{3})", up)
    if m_std:
        is_dbl = bool(m_std.group(1))
        fam_code = m_std.group(2)
        key = f"{fam_code}{m_std.group(3)}"
        cat = IPE_CATALOG_MM if fam_code == "IPE" else IPB_CATALOG_MM
        if key in cat:
            d_mm, bf_mm, tf_mm, tw_mm = cat[key]
            sec.d = d_mm / 1000.0
            sec.bf = sec.bf_bot = bf_mm / 1000.0
            sec.tf = sec.tf_bot = tf_mm / 1000.0
            sec.tw = tw_mm / 1000.0
            if "CRS" in up or "CROSS" in up or "+" in up:
                sec.shape_family = "CRS"
            elif is_dbl:
                sec.shape_family = "DOUBLE_I"
            else:
                sec.shape_family = "I"
            sec.source = "NAME_PARSER"
            return True

    return False


class ModelExtractor:
    """استخراج یکباره، کش‌شده و عیب‌یابی‌شده یک مدل ETABS به ساختار خالص StructuralModelSnapshot."""

    def __init__(self, client: EtabsClient, config: Optional[ProjectConfig] = None) -> None:
        self.client = client
        self.config = config if config is not None else ProjectConfig()
        self.log = get_logger("Extractor")
        self.diag = get_diagnostics()
        self._sd_shapes_index: Optional[Dict[str, List[Dict[str, str]]]] = None

    def _load_sd_shapes_index(self) -> Dict[str, List[Dict[str, str]]]:
        """خواندن جدول اشکال داخل مقاطع Section Designer (یک‌بار در هر اجرا)."""
        if self._sd_shapes_index is not None:
            return self._sd_shapes_index

        idx: Dict[str, List[Dict[str, str]]] = {}
        # نام‌های احتمالی جدول Section Designer در نسخه‌های مختلف ETABS
        candidate_tables = (
            "Frame Section Property Definitions - Section Designer - Shape I/Wide Flange",
            "Frame Section Property Definitions - Section Designer - Shape Plate",
            "Frame Section Property Definitions - Section Designer - Shape Box/Tube",
            "Frame Section Property Definitions - Section Designer - Shape Channel",
        )
        for tkey in candidate_tables:
            _, rows = self.client.get_database_table(tkey)
            for r in rows:
                sname = r.get("Name") or r.get("SectionName") or r.get("Section") or ""
                if not sname:
                    continue
                r_copy = dict(r)
                r_copy["_table"] = tkey.split("-")[-1].strip()
                idx.setdefault(sname, []).append(r_copy)

        self._sd_shapes_index = idx
        return idx

    def _resolve_sd_section(self, section_name: str, sec: SectionGeometry) -> bool:
        """استخراج ابعاد واقعی مقاطع Section Designer از جداول داخلی ETABS."""
        sd_idx = self._load_sd_shapes_index()
        shapes = sd_idx.get(section_name, [])
        if not shapes:
            return False

        sec.sd_subshapes = shapes
        i_shapes = [s for s in shapes if "I/Wide" in s.get("_table", "")]
        plates = [s for s in shapes if "Plate" in s.get("_table", "")]
        boxes = [s for s in shapes if "Box" in s.get("_table", "")]

        def _flt(row: Dict[str, str], *keys: str) -> float:
            for k in keys:
                if k in row and row[k] not in ("", "None"):
                    try:
                        return float(row[k])
                    except ValueError:
                        pass
            return 0.0

        # حالت الف: مقطع صلیبی (متقارن یا نامتقارن) یا دوبل I ساخته‌شده از دو مقطع I
        if i_shapes:
            angles = [abs(_flt(s, "Rotation", "Angle")) % 180.0 for s in i_shapes]
            perp_idx = next((idx for idx, a in enumerate(angles) if abs(a - 90.0) < 10.0), None)
            main_idx = next((idx for idx, a in enumerate(angles) if abs(a - 90.0) >= 10.0), 0)
            s0 = i_shapes[main_idx]
            sec.d = _flt(s0, "Height", "t3", "Depth")
            sec.bf = _flt(s0, "Width", "t2", "FlangeWidth")
            sec.tf = _flt(s0, "FlangeThick", "tf")
            sec.tw = _flt(s0, "WebThick", "tw")
            sec.bf_bot, sec.tf_bot = sec.bf, sec.tf
            if len(i_shapes) >= 2 and perp_idx is not None and perp_idx != main_idx:
                s1 = i_shapes[perp_idx]
                d2 = _flt(s1, "Height", "t3", "Depth")
                bf2 = _flt(s1, "Width", "t2", "FlangeWidth")
                tf2 = _flt(s1, "FlangeThick", "tf")
                tw2 = _flt(s1, "WebThick", "tw")
                is_asym = (d2 > 0 and bf2 > 0) and (
                    abs(d2 - sec.d) > 0.001 or abs(bf2 - sec.bf) > 0.001
                    or abs(tf2 - sec.tf) > 0.0005 or abs(tw2 - sec.tw) > 0.0005
                )
                if is_asym:
                    sec.d2, sec.bf2, sec.tf2, sec.tw2 = d2, bf2, tf2, tw2
                    sec.shape_family = "CRS_ASYM"
                else:
                    sec.shape_family = "CRS"
            elif len(i_shapes) >= 2:
                sec.shape_family = "DOUBLE_I"
            else:
                sec.shape_family = "I"
            if sec.is_valid_geometry:
                sec.source = "SD_SHAPE_API"
                return True

        # حالت ب: مقطع ساخته‌شده از ورق‌ها (مثلاً صلیبی یا باکس ورقی)
        if plates:
            widths = [_flt(p, "Width", "t2") for p in plates]
            heights = [_flt(p, "Height", "t3") for p in plates]
            thicks = [min(w, h) for w, h in zip(widths, heights) if min(w, h) > 0]
            spans = [max(w, h) for w, h in zip(widths, heights) if max(w, h) > 0]
            if spans and thicks:
                sec.d = max(spans)
                sec.bf = min(spans) if len(spans) > 1 else max(spans)
                sec.tf = max(thicks)
                sec.tw = min(thicks)
                sec.bf_bot, sec.tf_bot = sec.bf, sec.tf
                sec.shape_family = "CRS" if ("CRS" in section_name.upper() or len(plates) >= 5) else "SD_OTHER"
                sec.source = "SD_SHAPE_API"
                return True

        # حالت ج: باکس درون Section Designer
        if boxes:
            b0 = boxes[0]
            sec.d = _flt(b0, "Height", "t3")
            sec.bf = sec.bf_bot = _flt(b0, "Width", "t2")
            sec.tf = sec.tf_bot = _flt(b0, "FlangeThick", "tf")
            sec.tw = _flt(b0, "WebThick", "tw")
            sec.shape_family = "BOX"
            if sec.is_valid_geometry:
                sec.source = "SD_SHAPE_API"
                return True

        return False

    def extract_section(self, section_name: str, materials_cache: Dict[str, MaterialProps]) -> SectionGeometry:
        """استخراج کامل یک مقطع با ۴ لایه پشتیبان و ثبت دقیق در سیستم دیباگ."""
        sap = self.client.sap_model
        prop_type = self.client.get_frame_section_type_code(section_name)
        sec = SectionGeometry(
            name=section_name,
            prop_type_code=prop_type,
            shape_family=PROP_TYPE_MAP.get(prop_type, "UNKNOWN"),
        )

        # ۱) نام مصالح و افزودن به کش مصالح
        try:
            m_res = sap.PropFrame.GetMaterial(section_name)
            if m_res[-1] == 0 and m_res[0]:
                mat_name = str(m_res[0])
                sec.material_name = mat_name
                if mat_name not in materials_cache:
                    materials_cache[mat_name] = self.client.get_steel_material(mat_name)
        except Exception as exc:
            self.log.debug(f"GetMaterial({section_name}) ناموفق: {exc}")

        # ۲) خواص مقطعی (A, I, Z, S, R)
        try:
            sp = sap.PropFrame.GetSectProps(section_name)
            if sp[-1] == 0:
                sec.area = float(sp[0])
                sec.as2 = float(sp[1])
                sec.as3 = float(sp[2])
                sec.j = float(sp[3])
                sec.i22 = float(sp[4])
                sec.i33 = float(sp[5])
                sec.s22 = float(sp[6])
                sec.s33 = float(sp[7])
                sec.z22 = float(sp[8])
                sec.z33 = float(sp[9])
                sec.r22 = float(sp[10])
                sec.r33 = float(sp[11])
        except Exception as exc:
            self.diag.warn("Extractor.Sections", section_name, f"خواص مقطعی GetSectProps خوانده نشد: {exc}")

        # ۳) ابعاد هندسی از OAPI اختصاصی هر نوع مقطع
        try:
            if prop_type == 1:  # I-Section
                r = sap.PropFrame.GetISection(section_name)
                if r[-1] == 0:
                    sec.d, sec.bf, sec.tf, sec.tw, sec.bf_bot, sec.tf_bot = (
                        float(r[2]), float(r[3]), float(r[4]), float(r[5]), float(r[6]), float(r[7])
                    )
                    sec.shape_family = "I"
            elif prop_type == 6:  # Box / Tube
                r = sap.PropFrame.GetTube(section_name)
                if r[-1] == 0:
                    sec.d, sec.bf, sec.tf, sec.tw = float(r[2]), float(r[3]), float(r[4]), float(r[5])
                    sec.bf_bot, sec.tf_bot = sec.bf, sec.tf
                    sec.shape_family = "BOX"
            elif prop_type == 2:  # Channel
                r = sap.PropFrame.GetChannel(section_name)
                if r[-1] == 0:
                    sec.d, sec.bf, sec.tf, sec.tw = float(r[2]), float(r[3]), float(r[4]), float(r[5])
                    sec.bf_bot, sec.tf_bot = sec.bf, sec.tf
                    sec.shape_family = "CHANNEL"
            elif prop_type == 3:  # Tee
                r = sap.PropFrame.GetTee(section_name)
                if r[-1] == 0:
                    sec.d, sec.bf, sec.tf, sec.tw = float(r[2]), float(r[3]), float(r[4]), float(r[5])
                    sec.shape_family = "TEE"
            elif prop_type == 4:  # Angle
                r = sap.PropFrame.GetAngle(section_name)
                if r[-1] == 0:
                    sec.d, sec.bf, sec.tf, sec.tw = float(r[2]), float(r[3]), float(r[4]), float(r[5])
                    sec.shape_family = "ANGLE"
            elif prop_type == 7:  # Pipe
                r = sap.PropFrame.GetPipe(section_name)
                if r[-1] == 0:
                    sec.d = sec.bf = sec.bf_bot = float(r[2])
                    sec.tf = sec.tw = sec.tf_bot = float(r[3])
                    sec.shape_family = "PIPE"
            elif prop_type == 8:  # Rectangle
                r = sap.PropFrame.GetRectangle(section_name)
                if r[-1] == 0:
                    sec.d, sec.bf = float(r[2]), float(r[3])
                    sec.bf_bot = sec.bf
                    sec.shape_family = "RECT"
            elif prop_type == 11:  # Double Channel
                r = sap.PropFrame.GetDblChannel(section_name)
                if r[-1] == 0:
                    sec.d, sec.bf, sec.tf, sec.tw = float(r[2]), float(r[3]), float(r[4]), float(r[5])
                    sec.bf_bot, sec.tf_bot = sec.bf, sec.tf
                    sec.shape_family = "DOUBLE_CHANNEL"
        except Exception as exc:
            self.log.debug(f"خواندن ابعاد مستقیم OAPI برای '{section_name}' ناموفق: {exc}")

        # ۴) برای مقاطع Section Designer / General ابتدا جداول زیرشکل‌ها خوانده شود تا Bounding Box جای bf را نگیرد
        if prop_type in (12, 13) or not sec.is_valid_geometry:
            self._resolve_sd_section(section_name, sec)

        # ۵) پشتیبان لایه سوم: پارسر هوشمند نام مقطع اگر ابعاد بال/جان هنوز ناقص باشد یا CRS با bf==d باشد
        needs_name_parse = (
            not sec.is_valid_geometry
            or sec.tf <= 1e-4
            or sec.tw <= 1e-4
            or (section_name.upper().startswith("CRS") and sec.bf >= sec.d * 0.92)
        )
        if needs_name_parse:
            _parse_section_from_name(section_name, sec)

        # ۶) پشتیبان نهایی: GetAllFrameProperties_2 (فقط اگر لایه‌های قبلی موفق نبودند)
        if not sec.is_valid_geometry:
            bulk = self.client.get_bulk_frame_properties().get(section_name)
            if bulk and bulk["d"] > 0 and bulk["bf"] > 0:
                sec.d = bulk["d"]
                sec.bf = bulk["bf"]
                sec.tf = bulk["tf"]
                sec.tw = bulk["tw"]
                sec.bf_bot = bulk["bf_bot"]
                sec.tf_bot = bulk["tf_bot"]
                sec.source = "OAPI_BULK"
        # تشخیص دقیق‌تر خانواده مقطع اگر نامش با BOX/CRS باشد ولی نوعش General/SD باشد
        if sec.shape_family in ("UNKNOWN", "GENERAL", "SECTION_DESIGNER", "SD_OTHER"):
            up = section_name.upper()
            if up.startswith("CRS") or "CROSS" in up:
                sec.shape_family = "CRS"
            elif up.startswith("BOX") or "TUBE" in up:
                sec.shape_family = "BOX"
            elif up.startswith(("IPE", "IPB", "PG", "PLG")):
                sec.shape_family = "I"

        if not sec.is_valid_geometry:
            self.diag.warn(
                "Extractor.Sections",
                section_name,
                f"ابعاد هندسی مقطع (نوع کد {prop_type}) به‌صورت خودکار استخراج نشد.",
                hint="در بخش ویرایش مقاطع برنامه می‌توانید ابعاد (d, bf, tf, tw) این مقطع را دستی وارد کنید.",
            )

        return sec

    # ==========================================================================
    # ۳. محاسبه بار گسترده معادل دقیق (مقاوم در برابر نویز ایستگاه‌های ETABS)
    # ==========================================================================
    @staticmethod
    def compute_equivalent_q_from_forces(sf: StationForces, length_real: float, sh: float = 0.0) -> Tuple[float, float]:
        """
        محاسبه بار گسترده معادل q (kN/m) و بیشینه برش (kN) از روی StationForces یک تیر.
        روش: برازش سهمی روی M3(x) (M3 = a*x^2 + b*x + c => q = -2a) با کنترل متقابل از اختلاف برش V2.
        """
        if not sf.stations or not sf.m3:
            return 0.0, 0.0

        vu_max = max(abs(v) for v in sf.v2) if sf.v2 else 0.0

        # حذف ایستگاه‌های تکراری (در حالت Min/Max یا چندالمانی)
        x_raw = np.asarray(sf.stations, dtype=float)
        m3_raw = np.asarray(sf.m3, dtype=float)
        v2_raw = np.asarray(sf.v2, dtype=float) if sf.v2 else np.zeros_like(x_raw)

        x_u, uniq_idx = np.unique(x_raw, return_index=True)
        m3_u = m3_raw[uniq_idx]
        v2_u = v2_raw[uniq_idx]

        if len(x_u) < 3:
            return 0.0, vu_max

        # اعمال محدوده sh در صورت نیاز
        if sh > 0.0 and length_real > 2.0 * sh:
            mask = (x_u >= sh) & (x_u <= (length_real - sh))
            if np.sum(mask) >= 3:
                x_u, m3_u, v2_u = x_u[mask], m3_u[mask], v2_u[mask]

        eff_len = float(x_u[-1] - x_u[0])
        if eff_len <= 1e-4:
            return 0.0, vu_max

        # روش اصلی: برازش سهمی درجه ۲ روی M3(x) -> قاطع و بدون نویز مشتق عددی
        try:
            coeffs = np.polyfit(x_u, m3_u, 2)
            q_poly = -2.0 * float(coeffs[0])
        except Exception:
            q_poly = 0.0

        # روش پشتیبان تعادل استاتیکی (مفید وقتی بار فقط متمرکز است و M3 خطی/چندتکه است)
        q_shear = abs(float(v2_u[-1] - v2_u[0])) / eff_len

        # اگر بار ثقلی واقعی وجود دارد (برش تغییر کرده) ولی برازش سهمی خیلی کوچک شد (بار متمرکز وسط دهانه)
        if q_poly <= 1e-4 and q_shear > 1e-3:
            return round(q_shear, 4), round(vu_max, 4)

        return round(max(0.0, q_poly), 4), round(vu_max, 4)

    # ==========================================================================
    # ۴. تشخیص جهت و طبقه‌بندی اعضا (تیر، ستون، مهاربند)
    # ==========================================================================
    def _classify_frame_role_and_dir(
        self, label: str, ci: Tuple[float, float, float], cj: Tuple[float, float, float]
    ) -> Tuple[str, str, float]:
        """
        برگشت (role, direction, angle_deg):
          role: 'BEAM' | 'COLUMN' | 'BRACE'
          direction: 'X' | 'Y' | 'Z' | 'Other'
        """
        dx = cj[0] - ci[0]
        dy = cj[1] - ci[1]
        dz = cj[2] - ci[2]
        horiz = math.hypot(dx, dy)
        total = math.sqrt(dx * dx + dy * dy + dz * dz)
        up_lbl = label.upper()

        if total <= 1e-6:
            return "OTHER", "Other", 0.0

        # زاویه عضو نسبت به محور قائم Z (درجه): 0° = کاملاً عمودی، 90° = کاملاً افقی
        ang_from_vert = math.degrees(math.acos(min(1.0, abs(dz) / total)))

        # عضو عمودی یا ستون کج/مایل معماری (زاویه از قائم <= 25° و بدون عنوان مهاربند/میراگر)
        is_explicit_brace = ("BRACE" in up_lbl) or ("DAMPER" in up_lbl)
        if (horiz < 0.05 * total and abs(dz) > 0.1) or (
            ang_from_vert <= 25.0 and abs(dz) > 0.5 and not is_explicit_brace
        ):
            return "COLUMN", "Z", round(90.0 - ang_from_vert, 2)

        # عضو افقی (تیر)
        if abs(dz) < 0.05 * total and horiz > 0.1:
            ang = math.degrees(math.atan2(dy, dx))
            if ang < 0:
                ang += 360.0
            tol = float(self.config.design.direction_angle_tol_deg)
            ang_mod = ang % 180.0
            if ang_mod <= tol or abs(ang_mod - 180.0) <= tol:
                d_str = "X"
            elif abs(ang_mod - 90.0) <= tol:
                d_str = "Y"
            else:
                d_str = "Other"
            return "BEAM", d_str, round(ang, 2)

        # عضو مایل (مهاربند یا تیر شیبدار)
        if up_lbl.startswith("D") or "BRACE" in up_lbl or abs(dz) >= 0.15 * total:
            ang_vert = math.degrees(math.acos(min(1.0, abs(dz) / total)))
            return "BRACE", "Other", round(ang_vert, 2)

        return "BEAM", "Other", round(math.degrees(math.atan2(dy, dx)) % 360.0, 2)

    # ==========================================================================
    # ۵. استخراج کامل کل مدل در یک Snapshot قابل ذخیره
    # ==========================================================================
    def extract_full_snapshot(
        self,
        auto_map: bool = True,
        extract_forces: bool = True,
        tashdid_edb_path: Optional[str] = None,
        tashdid_source_mode: Optional[str] = None,
        tashdid_pid: int = 0,
    ) -> StructuralModelSnapshot:
        """
        نقطه ورود اصلی فاز ۱:
        کل مدل ETABS را یک‌بار می‌خواند، گره‌ها را می‌سازد و در StructuralModelSnapshot برمی‌گرداند.
        """
        self.diag.clear()
        snap = StructuralModelSnapshot(
            model_filename=self.client.get_model_filename(),
            etabs_version=self.client.version_str,
            units=self.client.get_units_name(),
        )

        # گام ۱: لیست بارها و Auto-Mapper
        with debug_step("خواندن بارها و نگاشت خودکار (Load Auto-Mapper)", "Extractor"):
            snap.available_load_patterns = self.client.get_load_patterns()
            snap.available_load_cases = self.client.get_load_cases()
            snap.available_load_combos = self.client.get_load_combos()
            if auto_map:
                snap.load_mapping = auto_map_loads(self.client, existing=self.config.load_mapping)
                self.config.load_mapping = snap.load_mapping
            else:
                snap.load_mapping = self.config.load_mapping

        # گام ۲: استخراج هندسه و خواص همه فریم‌ها (تیر / ستون / مهاربند)
        with debug_step("استخراج هندسه فریم‌ها، مقاطع و مصالح", "Extractor"):
            frame_names = self.client.get_all_frame_names()
            self.log.info(f"تعداد کل فریم‌های مدل: {len(frame_names)}")

            for fname in frame_names:
                try:
                    label, story = self.client.get_frame_label_story(fname)
                    sec_name, auto_list = self.client.get_frame_section_name(fname)
                    pt_i, pt_j, ci, cj = self.client.get_frame_points_and_coords(fname)
                    off_i, off_j = self.client.get_frame_end_offsets(fname)
                    l_geom = math.sqrt((cj[0] - ci[0]) ** 2 + (cj[1] - ci[1]) ** 2 + (cj[2] - ci[2]) ** 2)
                    l_real = max(0.01, l_geom - off_i - off_j)

                    if sec_name and sec_name not in snap.sections:
                        snap.sections[sec_name] = self.extract_section(sec_name, snap.materials)

                    role, direction, angle_deg = self._classify_frame_role_and_dir(label, ci, cj)

                    if role == "BEAM":
                        rel_i, rel_j = self.client.get_frame_releases(fname)
                        pin_i = bool(rel_i[4] or rel_i[5])
                        pin_j = bool(rel_j[4] or rel_j[5])
                        if pin_i and pin_j:
                            p_status = "Pinned-Pinned"
                        elif pin_i:
                            p_status = "Pinned-Start"
                        elif pin_j:
                            p_status = "Pinned-End"
                        else:
                            p_status = "Fixed"

                        snap.beams[fname] = BeamData(
                            name=fname, label=label, story=story,
                            section_name=sec_name, auto_select_list=auto_list,
                            length_geom=l_geom, length_real=l_real,
                            offset_i=off_i, offset_j=off_j,
                            point_i=pt_i, point_j=pt_j, coord_i=ci, coord_j=cj,
                            direction=direction, angle_deg=angle_deg,
                            pin_status=p_status, releases_i=rel_i, releases_j=rel_j,
                        )
                    elif role == "COLUMN":
                        loc_ang = self.client.get_frame_local_angle(fname)
                        snap.columns[fname] = ColumnData(
                            name=fname, label=label, story=story,
                            section_name=sec_name, auto_select_list=auto_list,
                            length_geom=l_geom, length_real=l_real,
                            offset_i=off_i, offset_j=off_j,
                            point_i=pt_i, point_j=pt_j, coord_i=ci, coord_j=cj,
                            local_angle_deg=loc_ang,
                        )
                    elif role == "BRACE":
                        snap.braces[fname] = BraceData(
                            name=fname, label=label, story=story,
                            section_name=sec_name, length_geom=l_geom,
                            point_i=pt_i, point_j=pt_j, coord_i=ci, coord_j=cj,
                            angle_deg_vertical=angle_deg,
                        )
                except Exception as exc:
                    self.diag.error("Extractor.Frames", fname, f"خطا در استخراج فریم: {exc}")

            snap.link_references()
            self.log.info(
                f"اعضای استخراج‌شده -> تیر: {len(snap.beams)} | ستون: {len(snap.columns)} | "
                f"مهاربند: {len(snap.braces)} | مقطع: {len(snap.sections)} | مصالح: {len(snap.materials)}"
            )

        # گام ۳: ساخت گراف توپولوژی گره‌ها (بدون هیچ تماس اضافی با ETABS!)
        with debug_step("ساخت توپولوژی گره‌ها (Joints)", "Extractor"):
            self._build_joints_topology(snap)
            self.log.info(f"تعداد گره‌های ستون-تیر شناسایی‌شده: {len(snap.joints)}")

        # گام ۴: استخراج دسته‌ای نیروهای داخلی (بسیار سریع با حلقه بیرونی روی کیس/کمبو)
        if extract_forces:
            if not self.client.is_model_locked():
                self.diag.warn(
                    "Extractor.Forces", "AnalysisStatus",
                    "مدل در ETABS قفل نیست (تحلیل نشده)؛ برای جلوگیری از خطای COM/Undo خواندن نیروها رد شد.",
                    hint="قبل از استخراج نیروها یک‌بار Run Analysis را در ETABS انجام دهید.",
                )
            else:
                self._extract_beam_gravity_forces(snap)
                self._extract_column_forces(snap)

            # پشتیبانی از ۳ منبع تشدیدیافته (پنجره دوم باز ETABS / فایل edb جداگانه / ترکیب داخل همین مدل)
            t_mode = str(tashdid_source_mode or self.config.design.tashdid_source_mode or "SAME_MODEL_COMBO").upper()
            t_pid = int(tashdid_pid or getattr(self.config.design, "tashdid_pid", 0) or 0)
            t_path = tashdid_edb_path or (self.config.design.tashdid_edb_path if t_mode == "SEPARATE_EDB" else "")
            if t_mode == "ACTIVE_INSTANCE" and t_pid > 0:
                if t_pid == int(getattr(self.client, "connected_pid", 0) or 0):
                    self.diag.warn("Extractor.Tashdid", "SamePID", "پنجره اصلی و تشدید یکسان انتخاب شده بودند؛ از ترکیب‌های همین مدل استفاده شد.")
                else:
                    self.extract_tashdid_from_active_instance(snap, t_pid)
            elif t_mode == "SEPARATE_EDB" and t_path:
                self.extract_tashdid_from_separate_edb(snap, t_path)

        self._extract_slabs_and_openings(snap)
        snap.diagnostics = self.diag.to_list()
        return snap

    def _extract_slabs_and_openings(self, snap: StructuralModelSnapshot) -> None:
        """استخراج اختیاری و سریع پنل‌های دال کف و بازشوها (AreaObj) از ETABS برای مدل‌سازی بومی سقف در Tekla."""
        try:
            sm = getattr(self.client, "sap_model", None)
            if sm is None or not hasattr(sm, "AreaObj"):
                return
            ao = sm.AreaObj
            pa = getattr(sm, "PropArea", None)
            res = ao.GetNameList()
            if not res or len(res) < 2 or not res[1]:
                return
            names = list(res[1])
            from core.models import SlabData
            thick_cache: Dict[str, Tuple[float, str]] = {}

            for nm in names:
                try:
                    # بررسی بازشو بودن
                    is_op = False
                    try:
                        ro = ao.GetOpening(nm)
                        if isinstance(ro, (list, tuple)) and len(ro) >= 2 and int(ro[-1]) == 0:
                            is_op = bool(ro[0])
                    except Exception:
                        pass

                    rp = ao.GetPoints(nm)
                    if not rp or len(rp) < 2 or not rp[1]:
                        continue
                    pt_names = list(rp[1])
                    if len(pt_names) < 3:
                        continue
                    coords = []
                    zs = []
                    for pnm in pt_names:
                        rc = sm.PointObj.GetCoordCartesian(pnm)
                        if rc and len(rc) >= 3:
                            coords.append((float(rc[0]), float(rc[1])))
                            zs.append(float(rc[2]))
                    if len(coords) < 3 or not zs:
                        continue
                    # فقط المان‌های افقی (سقف/دال — نه دیوارهای قائم!)
                    if (max(zs) - min(zs)) > 0.25:
                        continue
                    z_avg = sum(zs) / len(zs)

                    story_nm = ""
                    try:
                        rs = ao.GetLabelFromName(nm)
                        if rs and len(rs) >= 2:
                            story_nm = str(rs[1] or "")
                    except Exception:
                        pass
                    if not story_nm:
                        continue

                    sec_nm = ""
                    try:
                        rpr = ao.GetProperty(nm)
                        if rpr and len(rpr) >= 1:
                            sec_nm = str(rpr[0] or "")
                    except Exception:
                        pass

                    t_mm, stype = 150.0, "SLAB"
                    if sec_nm and not is_op:
                        if sec_nm in thick_cache:
                            t_mm, stype = thick_cache[sec_nm]
                        elif pa is not None:
                            try:
                                rsl = pa.GetSlab(sec_nm)
                                if rsl and len(rsl) >= 4 and float(rsl[3] or 0) > 0:
                                    t_mm = float(rsl[3]) * 1000.0
                                    stype = "SLAB"
                            except Exception:
                                try:
                                    rdk = pa.GetDeck(sec_nm)
                                    if rdk and len(rdk) >= 4:
                                        t_mm = max(100.0, float(rdk[3] or 0.12) * 1000.0)
                                        stype = "DECK"
                                except Exception:
                                    pass
                            thick_cache[sec_nm] = (t_mm, stype)

                    snap.slabs[str(nm)] = SlabData(
                        name=str(nm),
                        story=story_nm,
                        section_name=sec_nm,
                        is_opening=is_op,
                        thickness_mm=round(t_mm, 1),
                        slab_type="OPENING" if is_op else stype,
                        z_m=round(z_avg, 4),
                        points_xy_m=coords,
                    )
                except Exception:
                    continue
            if snap.slabs:
                self.log.info(f"تعداد پنل‌های دال و بازشوی استخراج‌شده از ETABS: {len(snap.slabs)}")
        except Exception:
            pass

    def _build_joints_topology(self, snap: StructuralModelSnapshot) -> None:
        """ساخت کامل گره‌ها (تیرهای گیردار X/Y، ستون بالا/پایین، مهاربندها) کاملاً در حافظه."""
        joint_coords: Dict[str, Tuple[float, float, float]] = {}
        joint_story: Dict[str, str] = {}

        # شناسایی گره‌های بالای هر ستون و گره‌های انتهایی اعضا
        col_by_pt: Dict[str, List[str]] = {}
        for cname, col in snap.columns.items():
            for pt, crd in ((col.point_i, col.coord_i), (col.point_j, col.coord_j)):
                joint_coords[pt] = crd
                col_by_pt.setdefault(pt, []).append(cname)
            # گره بالایی ستون معادل تراز همان طبقه است
            top_pt = col.point_j if col.coord_j[2] >= col.coord_i[2] else col.point_i
            joint_story[top_pt] = col.story

        beam_by_pt: Dict[str, List[str]] = {}
        for bname, bm in snap.beams.items():
            for pt, crd in ((bm.point_i, bm.coord_i), (bm.point_j, bm.coord_j)):
                joint_coords.setdefault(pt, crd)
                joint_story.setdefault(pt, bm.story)
                beam_by_pt.setdefault(pt, []).append(bname)

        brace_by_pt: Dict[str, List[str]] = {}
        for dname, br in snap.braces.items():
            for pt in (br.point_i, br.point_j):
                brace_by_pt.setdefault(pt, []).append(dname)

        # فقط گره‌هایی که حداقل یک ستون به آن‌ها وصل است (گره‌های قاب)
        for pt, c_list in col_by_pt.items():
            crd = joint_coords[pt]
            zj = crd[2]
            col_above: Optional[str] = None
            col_below: Optional[str] = None

            for cname in c_list:
                col = snap.columns[cname]
                z_other = col.coord_j[2] if col.point_i == pt else col.coord_i[2]
                if z_other > zj + 1e-3:
                    col_above = cname
                elif z_other < zj - 1e-3:
                    col_below = cname

            # گره پایه (فونداسیون بدون ستون پایین و بدون تیر) را رد می‌کنیم
            connected_beams = beam_by_pt.get(pt, [])
            if col_below is None and not connected_beams:
                continue

            xb, yb, ob = [], [], []
            for bname in connected_beams:
                bm = snap.beams[bname]
                # بررسی اینکه این انتهای تیر واقعاً گیردار باشد
                is_i_end = (bm.point_i == pt)
                end_pinned = (bm.releases_i[4] or bm.releases_i[5]) if is_i_end else (bm.releases_j[4] or bm.releases_j[5])
                if end_pinned:
                    continue
                if bm.direction == "X":
                    xb.append(bname)
                elif bm.direction == "Y":
                    yb.append(bname)
                else:
                    ob.append(bname)

            snap.joints[pt] = JointData(
                name=pt,
                coord=crd,
                story=joint_story.get(pt, ""),
                x_beams=xb,
                y_beams=yb,
                other_beams=ob,
                column_above=col_above,
                column_below=col_below,
                braces=brace_by_pt.get(pt, []),
            )

    def _extract_beam_gravity_forces(self, snap: StructuralModelSnapshot) -> None:
        grav_cases = snap.load_mapping.all_gravity_cases()
        if not grav_cases or not snap.beams:
            return

        with debug_step(f"استخراج بارهای ثقلی {len(snap.beams)} تیر ({len(grav_cases)} کیس)", "Extractor.Beams"):
            vu_by_beam_case: Dict[str, Dict[str, float]] = {b: {} for b in snap.beams}
            vu_i_by_beam_case: Dict[str, Dict[str, float]] = {b: {} for b in snap.beams}
            vu_j_by_beam_case: Dict[str, Dict[str, float]] = {b: {} for b in snap.beams}
            for case_name in grav_cases:
                if not self.client.select_output_case_or_combo(case_name, is_combo=False):
                    self.diag.warn("Extractor.Beams", case_name, f"کیس بار '{case_name}' در نتایج ETABS یافت نشد.")
                    continue
                for bname, bm in snap.beams.items():
                    sf = self.client.get_frame_forces(bname, case_name, is_combo=False)
                    if sf is None:
                        continue
                    q_eq, vu_c = self.compute_equivalent_q_from_forces(sf, bm.length_real, sh=0.0)
                    bm.gravity_q_by_case[case_name] = q_eq
                    vu_by_beam_case[bname][case_name] = vu_c
                    if sf.v2:
                        if sf.stations and len(sf.stations) == len(sf.v2):
                            idx_i = min(range(len(sf.stations)), key=lambda k: sf.stations[k])
                            idx_j = max(range(len(sf.stations)), key=lambda k: sf.stations[k])
                            vu_i_by_beam_case[bname][case_name] = abs(sf.v2[idx_i])
                            vu_j_by_beam_case[bname][case_name] = abs(sf.v2[idx_j])
                        else:
                            vu_i_by_beam_case[bname][case_name] = abs(sf.v2[0])
                            vu_j_by_beam_case[bname][case_name] = abs(sf.v2[-1])

            for bname, bm in snap.beams.items():
                bm.qu_seismic = round(snap.load_mapping.compute_seismic_gravity(bm.gravity_q_by_case), 4)
                bm.vu_max_gravity = round(snap.load_mapping.compute_seismic_gravity(vu_by_beam_case[bname]), 4)
                bm.vu_lrfd_i = round(snap.load_mapping.compute_gravity_lrfd(vu_i_by_beam_case[bname]), 2)
                bm.vu_lrfd_j = round(snap.load_mapping.compute_gravity_lrfd(vu_j_by_beam_case[bname]), 2)

    def _extract_column_forces(self, snap: StructuralModelSnapshot) -> None:
        lm = snap.load_mapping
        grav_cases = lm.all_gravity_cases()
        combos_to_read = sorted(
            set(lm.quake_x_combos + lm.quake_y_combos + lm.tashdid_x_combos + lm.tashdid_y_combos)
        )
        if not snap.columns:
            return

        with debug_step(
            f"استخراج نیروهای {len(snap.columns)} ستون ({len(grav_cases)} کیس ثقلی + {len(combos_to_read)} ترکیب لرزه‌ای)",
            "Extractor.Columns",
        ):
            for case_name in grav_cases:
                if not self.client.select_output_case_or_combo(case_name, is_combo=False):
                    continue
                for cname, col in snap.columns.items():
                    sf = self.client.get_frame_forces(cname, case_name, is_combo=False)
                    if sf is not None:
                        col.forces_by_combo[case_name] = sf

            for combo_name in combos_to_read:
                if not self.client.select_output_case_or_combo(combo_name, is_combo=True):
                    self.diag.warn("Extractor.Columns", combo_name, f"ترکیب بار '{combo_name}' قابل انتخاب نبود.")
                    continue
                for cname, col in snap.columns.items():
                    sf = self.client.get_frame_forces(cname, combo_name, is_combo=True)
                    if sf is not None:
                        col.forces_by_combo[combo_name] = sf

            # محاسبه پوش نیروی محوری تشدیدیافته از همین مدل (در صورت وجود ترکیب تشدید)
            self._populate_tashdid_envelopes(snap)

    @staticmethod
    def _detect_base_column_names(snap: StructuralModelSnapshot, xy_tol: float = 0.25, z_tol: float = 0.25) -> set:
        """
        تشخیص خودکار ستون‌های تکیه‌گاهی (متکی بر پی) در تمام ترازها — حتی پی‌های پله‌ای و زیرزمین‌های چندتراز.
        هر ستونی که نقطه تحتانی آن (z_min) با سرِ هیچ ستون دیگری همپوشانی نداشته باشد، Base Column است.
        """
        tops: List[Tuple[float, float, float]] = []
        bots: List[Tuple[str, float, float, float]] = []
        for cname, col in snap.columns.items():
            if col.coord_i[2] <= col.coord_j[2]:
                bx, by, bz = col.coord_i
                tx, ty, tz = col.coord_j
            else:
                bx, by, bz = col.coord_j
                tx, ty, tz = col.coord_i
            tops.append((tx, ty, tz))
            bots.append((cname, bx, by, bz))

        base_names = set()
        for cname, bx, by, bz in bots:
            has_below = any(
                abs(bx - tx) <= xy_tol and abs(by - ty) <= xy_tol and abs(bz - tz) <= z_tol
                for tx, ty, tz in tops
            )
            if not has_below:
                base_names.add(cname)

        for cname, col in snap.columns.items():
            col.is_base_column = (cname in base_names)
        return base_names

    @staticmethod
    def _reset_column_tashdid(snap: StructuralModelSnapshot) -> None:
        for col in snap.columns.values():
            col.pu_tashdid_x = {"start": 0.0, "mid": 0.0, "end": 0.0}
            col.pu_tashdid_y = {"start": 0.0, "mid": 0.0, "end": 0.0}
            col.pu_tashdid_comp_x = {"start": 0.0, "mid": 0.0, "end": 0.0}
            col.pu_tashdid_comp_y = {"start": 0.0, "mid": 0.0, "end": 0.0}
            col.pu_tashdid_tens_x = {"start": 0.0, "mid": 0.0, "end": 0.0}
            col.pu_tashdid_tens_y = {"start": 0.0, "mid": 0.0, "end": 0.0}
            col.tashdid_base_records = []

    @staticmethod
    def _update_col_tashdid_from_sf(
        col: ColumnData,
        sf: StationForces,
        combo_name: str,
        global_dir: str,
        is_base_col: bool,
        seen_base_keys: Optional[set] = None,
    ) -> None:
        """ثبت علامت‌دار فشار/کشش (ETABS: P<0 فشار، P>0 کشش) و رکورد هم‌زمان پای ستون‌های پی."""
        is_x = (global_dir == "X")
        comp_d = col.pu_tashdid_comp_x if is_x else col.pu_tashdid_comp_y
        tens_d = col.pu_tashdid_tens_x if is_x else col.pu_tashdid_tens_y
        leg_d = col.pu_tashdid_x if is_x else col.pu_tashdid_y
        for pos in ("start", "mid", "end"):
            comp_v, tens_v = sf.get_compression_tension_p(pos)
            comp_d[pos] = max(comp_d[pos], round(comp_v, 3))
            tens_d[pos] = max(tens_d[pos], round(tens_v, 3))
            leg_d[pos] = comp_d[pos]

        if is_base_col:
            # ایستگاه واقعی کف ستون (حتی اگر محور محلی ستون برعکس رسم شده باشد!)
            bot_pos = "start" if col.coord_i[2] <= col.coord_j[2] else "end"
            for rec in sf.get_records_at_position(bot_pos):
                rk = (col.name, combo_name, rec.get("step", ""))
                if seen_base_keys is not None:
                    if rk in seen_base_keys:
                        continue
                    seen_base_keys.add(rk)
                entry = {"combo": combo_name, "dir": global_dir}
                entry.update(rec)
                col.tashdid_base_records.append(entry)

    def _populate_tashdid_envelopes(self, snap: StructuralModelSnapshot) -> None:
        lm = snap.load_mapping
        tx_list = lm.tashdid_x_combos or lm.quake_x_combos
        ty_list = lm.tashdid_y_combos or lm.quake_y_combos
        used_fallback = (not lm.tashdid_x_combos and bool(lm.quake_x_combos)) or (not lm.tashdid_y_combos and bool(lm.quake_y_combos))

        if not lm.tashdid_x_combos and lm.quake_x_combos:
            self.diag.warn(
                "Extractor.Tashdid", "Tashdid_X",
                "ترکیب‌بار تشدیدیافته X یافت نشد؛ موقتاً پوش ترکیب لرزه‌ای عادی X (با حفظ علامت فشار/کشش) ذخیره شد.",
                hint="یا ترکیب‌بار تشدید (Ω0) را در مدل بسازید، یا پنجره دوم ETABS تشدید را انتخاب کنید، یا مسیر tashdid.edb را بدهید.",
            )
        if not lm.tashdid_y_combos and lm.quake_y_combos:
            self.diag.warn(
                "Extractor.Tashdid", "Tashdid_Y",
                "ترکیب‌بار تشدیدیافته Y یافت نشد؛ موقتاً پوش ترکیب لرزه‌ای عادی Y (با حفظ علامت فشار/کشش) ذخیره شد.",
                hint="یا ترکیب‌بار تشدید (Ω0) را در مدل بسازید، یا پنجره دوم ETABS تشدید را انتخاب کنید، یا مسیر tashdid.edb را بدهید.",
            )

        base_cols = self._detect_base_column_names(snap)
        self._reset_column_tashdid(snap)
        seen_keys: set = set()
        for cname, col in snap.columns.items():
            is_bc = cname in base_cols
            for cb in tx_list:
                sf = col.forces_by_combo.get(cb)
                if sf is not None:
                    self._update_col_tashdid_from_sf(col, sf, cb, "X", is_bc, seen_keys)
            for cb in ty_list:
                sf = col.forces_by_combo.get(cb)
                if sf is not None:
                    self._update_col_tashdid_from_sf(col, sf, cb, "Y", is_bc, seen_keys)

        snap.tashdid_source_info = {
            "mode": "SAME_MODEL_COMBO",
            "source_file": snap.model_filename,
            "pid": int(getattr(self.client, "connected_pid", 0) or 0),
            "tx_combos": list(tx_list),
            "ty_combos": list(ty_list),
            "is_fallback_normal_quake": used_fallback,
            "base_columns_count": len(base_cols),
            "base_records_count": sum(len(c.tashdid_base_records) for c in snap.columns.values()),
            "sign_convention": "ETABS: P<0 Compression, P>0 Tension",
        }

    def _extract_tashdid_from_client(
        self,
        snap: StructuralModelSnapshot,
        t_client: EtabsClient,
        source_mode: str,
        source_label: str,
        target_pid: int = 0,
    ) -> Dict[str, Any]:
        """استخراج مشترک و کامل نیروهای علامت‌دار تشدیدیافته و رکوردهای هم‌زمان پای ستون از هر کلاینت ETABS."""
        if not t_client.is_model_locked():
            self.diag.warn(
                "Extractor.Tashdid", source_label,
                f"مدل تشدید ({source_label}) قفل/تحلیل نیست؛ استخراج نیروهای تشدید رد شد.",
                hint="ابتدا Run Analysis را روی مدل تشدیدیافته اجرا کنید.",
            )
            return {"ok": False, "reason": "unlocked"}

        bg_map = auto_map_loads(t_client)
        tx_combos = bg_map.tashdid_x_combos or bg_map.quake_x_combos or snap.load_mapping.quake_x_combos
        ty_combos = bg_map.tashdid_y_combos or bg_map.quake_y_combos or snap.load_mapping.quake_y_combos
        used_fallback = (not bg_map.tashdid_x_combos and bool(bg_map.quake_x_combos)) or (not bg_map.tashdid_y_combos and bool(bg_map.quake_y_combos))

        base_cols = self._detect_base_column_names(snap)
        self._reset_column_tashdid(snap)
        seen_keys: set = set()
        matched_set = set()

        for g_dir, cb_list in (("X", tx_combos), ("Y", ty_combos)):
            for cb in cb_list:
                if not t_client.select_output_case_or_combo(cb, is_combo=True):
                    continue
                for cname, col in snap.columns.items():
                    sf = t_client.get_frame_forces(cname, cb, is_combo=True)
                    if sf is None:
                        continue
                    matched_set.add(cname)
                    self._update_col_tashdid_from_sf(col, sf, cb, g_dir, cname in base_cols, seen_keys)

        matched_cols = len(matched_set)
        info = {
            "mode": source_mode,
            "source_file": t_client.get_model_filename() or source_label,
            "pid": int(target_pid or getattr(t_client, "connected_pid", 0) or 0),
            "tx_combos": list(tx_combos),
            "ty_combos": list(ty_combos),
            "is_fallback_normal_quake": used_fallback,
            "matched_columns": matched_cols,
            "base_columns_count": len(base_cols),
            "base_records_count": sum(len(c.tashdid_base_records) for c in snap.columns.values()),
            "sign_convention": "ETABS: P<0 Compression, P>0 Tension",
        }
        snap.tashdid_source_info = info
        self.log.info(
            f"تشدیدیافته ({source_mode}) ثبت شد | ستون‌ها: {matched_cols}/{len(snap.columns)} | "
            f"ستون‌های پی: {len(base_cols)} ({info['base_records_count']} رکورد هم‌زمان) | "
            f"TX={len(tx_combos)}, TY={len(ty_combos)}"
        )
        return info

    def extract_tashdid_from_active_instance(self, snap: StructuralModelSnapshot, target_pid: int) -> Dict[str, Any]:
        """خواندن نیروهای تشدیدیافته از پنجره دومِ هم‌اکنون باز ETABS (از طریق PID — بدون بستن پنجره!)."""
        with debug_step(f"استخراج نیروهای تشدید از پنجره باز ETABS (PID={target_pid})", "Extractor.Tashdid"):
            t_client = EtabsClient()
            try:
                t_client.connect_to_pid(int(target_pid), enforce_kn_m=True)
                return self._extract_tashdid_from_client(
                    snap, t_client, "ACTIVE_INSTANCE", f"PID:{target_pid}", target_pid=int(target_pid),
                )
            finally:
                # owns_instance=False است؛ فقط ارجاع COM آزاد می‌شود و پنجره کاربر باز می‌ماند!
                t_client.close(save=False)

    def extract_tashdid_from_separate_edb(self, snap: StructuralModelSnapshot, edb_path: str) -> Dict[str, Any]:
        """خواندن خودکار نیروهای علامت‌دار تشدیدیافته و رکوردهای پای ستون از یک فایل .edb جداگانه در پس‌زمینه."""
        with debug_step(f"استخراج نیروهای تشدید از فایل جداگانه: {edb_path}", "Extractor.Tashdid"):
            bg_client = EtabsClient()
            try:
                bg_client.open_file_in_background(edb_path, visible=False)
                return self._extract_tashdid_from_client(
                    snap, bg_client, "SEPARATE_EDB", str(edb_path), target_pid=0,
                )
            finally:
                bg_client.close(save=False)
    @staticmethod
    def merge_tashdid_from_snapshot_json(snap: StructuralModelSnapshot, tashdid_json_path: str) -> Dict[str, Any]:
        """
        حالت کاملاً آفلاین (SEPARATE_SNAPSHOT): ادغام نیروهای علامت‌دار تشدیدیافته و رکوردهای پای ستون
        از یک فایل Snapshot JSON دوم (مربوط به مدل تشدید) به داخل Snapshot اصلی بدون نیاز به باز بودن ETABS!
        """
        from pathlib import Path as _Path
        p = _Path(tashdid_json_path)
        if not p.exists():
            raise FileNotFoundError(f"فایل Snapshot تشدید یافت نشد: {p}")

        t_snap = StructuralModelSnapshot.load_json(p)
        t_lm = t_snap.load_mapping
        tx_combos = t_lm.tashdid_x_combos or t_lm.quake_x_combos or snap.load_mapping.tashdid_x_combos or snap.load_mapping.quake_x_combos
        ty_combos = t_lm.tashdid_y_combos or t_lm.quake_y_combos or snap.load_mapping.tashdid_y_combos or snap.load_mapping.quake_y_combos
        used_fallback = (not t_lm.tashdid_x_combos and bool(t_lm.quake_x_combos)) or (not t_lm.tashdid_y_combos and bool(t_lm.quake_y_combos))

        base_cols = ModelExtractor._detect_base_column_names(snap)
        ModelExtractor._reset_column_tashdid(snap)
        seen_keys: set = set()
        matched_set = set()

        for cname, col in snap.columns.items():
            t_col = t_snap.columns.get(cname)
            if t_col is None:
                continue
            is_bc = cname in base_cols
            had_sf = False
            for g_dir, cb_list in (("X", tx_combos), ("Y", ty_combos)):
                for cb in cb_list:
                    sf = t_col.forces_by_combo.get(cb)
                    if sf is not None:
                        had_sf = True
                        matched_set.add(cname)
                        ModelExtractor._update_col_tashdid_from_sf(col, sf, cb, g_dir, is_bc, seen_keys)

            # فال‌بک: اگر در Snapshot تشدید فقط پوش‌های آماده ذخیره شده بودند (بدون forces_by_combo)
            if not had_sf:
                has_pre = any(
                    float(v or 0.0) > 0.0
                    for d in (t_col.pu_tashdid_comp_x, t_col.pu_tashdid_comp_y, t_col.pu_tashdid_x, t_col.pu_tashdid_y)
                    for v in d.values()
                )
                if has_pre:
                    matched_set.add(cname)
                    col.pu_tashdid_x = dict(t_col.pu_tashdid_x)
                    col.pu_tashdid_y = dict(t_col.pu_tashdid_y)
                    col.pu_tashdid_comp_x = dict(t_col.pu_tashdid_comp_x)
                    col.pu_tashdid_comp_y = dict(t_col.pu_tashdid_comp_y)
                    col.pu_tashdid_tens_x = dict(t_col.pu_tashdid_tens_x)
                    col.pu_tashdid_tens_y = dict(t_col.pu_tashdid_tens_y)
                    if is_bc and t_col.tashdid_base_records:
                        col.tashdid_base_records = [dict(r) for r in t_col.tashdid_base_records]

        info = {
            "mode": "SEPARATE_SNAPSHOT",
            "source_file": str(p),
            "pid": 0,
            "tx_combos": list(tx_combos),
            "ty_combos": list(ty_combos),
            "is_fallback_normal_quake": used_fallback,
            "matched_columns": len(matched_set),
            "base_columns_count": len(base_cols),
            "base_records_count": sum(len(c.tashdid_base_records) for c in snap.columns.values()),
            "sign_convention": "ETABS: P<0 Compression, P>0 Tension",
        }
        snap.tashdid_source_info = info
        return info
