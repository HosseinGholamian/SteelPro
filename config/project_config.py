# -*- coding: utf-8 -*-
"""
config/project_config.py
تنظیمات مهندسی پروژه (کاملاً مستقل از نام‌های ثابت، با قابلیت Save/Load Session)
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Dict, List

from core.models import LoadMapping


@dataclass
class DesignParameters:
    """ضوابط طراحی لرزه‌ای و مصالح اتصال."""
    ductility_x: str = "IMF"              # "SMF" | "IMF"
    ductility_y: str = "SMF"              # "SMF" | "IMF"
    conn_type_x: str = "TREE_SPLICE"      # "WFP" | "BFP" | "RBS" | "TREE_SPLICE"
    conn_type_y: str = "BFP"              # "WFP" | "BFP" | "RBS" | "TREE_SPLICE"

    # مصالح ورق‌های اتصال و جوش و پیچ
    plate_material_name: str = "ST37"
    plate_fy_mpa: float = 240.0
    plate_fu_mpa: float = 370.0
    plate_ry: float = 1.15
    plate_rt: float = 1.10  # جدول 10-3-2-1 مبحث دهم (1401)

    bolt_grade: str = "10.9"              # "A325" | "A490" | "8.8" | "10.9"
    slip_mu: float = 0.30                 # ضریب اصطکاک رده A (جدول 10-2-9-6)
    weld_electrode: str = "E70"           # "E60" | "E70" | "E80"

    # ضوابط پنل‌زون و ستون قوی
    panel_zone_modeled: bool = False      # آیا تغییرشکل چشمه اتصال در مدل لحاظ شده؟
    scwb_min_ratio: float = 1.0           # حداقل نسبت ΣM*pc / ΣM*pb
    enable_cft_composite_effects: bool = True  # لحاظ مشارکت هسته بتنی ستون‌های CFT در SCWB و چشمه اتصال (بخش ۱۰-۳-۵ C-SMF)
    cft_default_fc_mpa: float = 35.0           # مقاومت مشخصه پیش‌فرض بتن CFT (اگر در نام مقطع مثل -C50 درج نشده باشد)
    direction_angle_tol_deg: float = 10.0 # تولرانس تشخیص تیرهای در راستای X یا Y (به جای 1e-4 شکننده!)

    # منبع نیروهای تشدیدیافته (Ω0)
    tashdid_source_mode: str = "SAME_MODEL_COMBO"  # "SAME_MODEL_COMBO" | "ACTIVE_INSTANCE" | "SEPARATE_EDB"
    tashdid_edb_path: str = ""
    primary_etabs_pid: int = 0
    tashdid_pid: int = 0

    # محدودیت‌های موجودی بازار و کارگاه (قابل انتخاب در GUI)
    allowed_bolts: List[str] = field(
        default_factory=lambda: ["M16", "M20", "M22", "M24", "M27", "M30"]
    )
    available_plate_thicknesses_mm: List[float] = field(
        default_factory=lambda: [6, 8, 10, 12, 15, 20, 25, 30, 35, 40]
    )
    max_plate_thickness_mm: float = 40.0         # سقف سخت ضخامت ورق کارگاهی (تجاوز ممنوع)
    auto_upgrade_plate_to_st52: bool = True      # ارتقای خودکار ورق اتصال به ST52 هنگام برخورد به سقف ضخامت
    allowed_angles: List[str] = field(default_factory=list)  # خالی = همه نبشی‌های کاتالوگ مجازند
    # ابعاد شیت استاندارد ورق کارگاه (برای بهینه‌سازی پرت در فاز ۳B)
    sheet_length_mm: float = 6000.0
    sheet_width_mm: float = 1500.0

    # تنظیمات تیپ‌بندی خودکار
    enable_typification: bool = True
    typify_separate_by_direction: bool = False  # False = ادغام تیرهای هم‌مقطع و هم‌اتصال در X و Y
    max_types_per_group: int = 1
    force_ratio_merge_tol: float = 0.15         # اگر اختلاف نیروی دو تیر <= 15% بود در یک تیپ ادغام شوند

@dataclass
class ProjectConfig:
    """کانتینر کامل جلسه کاری یک پروژه."""
    project_name: str = "Untitled_Steel_Project"
    output_dir: str = "Report"
    design: DesignParameters = field(default_factory=DesignParameters)
    load_mapping: LoadMapping = field(default_factory=LoadMapping)

    # بازنویسی دستی نوع اتصال برای تیرهای خاص: {"B12": "RBS"}
    beam_connection_overrides: Dict[str, str] = field(default_factory=dict)
    # لیست تیرهای غیرفعال‌شده توسط کاربر
    excluded_beams: List[str] = field(default_factory=list)

    def save(self, filepath: str | Path) -> Path:
        p = Path(filepath)
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            json.dump(asdict(self), f, ensure_ascii=False, indent=2)
        return p

    @classmethod
    def load(cls, filepath: str | Path) -> "ProjectConfig":
        with open(filepath, "r", encoding="utf-8") as f:
            data = json.load(f)
        return cls(
            project_name=data.get("project_name", "Untitled_Steel_Project"),
            output_dir=data.get("output_dir", "Report"),
            design=DesignParameters(**data.get("design", {})),
            load_mapping=LoadMapping(**data.get("load_mapping", {})),
            beam_connection_overrides=data.get("beam_connection_overrides", {}),
            excluded_beams=data.get("excluded_beams", []),
        )