# -*- coding: utf-8 -*-
"""
grouping/nesting_optimizer.py
موتور استخراج لیستوفر (BOM)، چیدمان ۲بعدی ورق روی شیت کارگاهی (2D Nesting)،
چیدمان ۱بعدی شاخه نبشی و بهینه‌ساز اقتصادی کاهش پرت (Thickness Consolidation)
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from config.project_config import DesignParameters
from core.logger import debug_step, get_logger
from core.models import StructuralModelSnapshot
from design.panel_zone import JointPanelZoneResult
from grouping.typifier import TypificationSummary


STEEL_DENSITY_KG_PER_MM3 = 7.85e-6  # 7850 kg/m³

STANDARD_SHEET_OPTIONS_MM: List[Tuple[float, float]] = [
    (6000.0, 1500.0),
    (6000.0, 2000.0),
    (12000.0, 2000.0),
]


# ==============================================================================
# ۱. دیتامدل‌های لیستوفر و چیدمان شیت
# ==============================================================================
@dataclass
class PlatePiece:
    """یک نوع قطعه ورق در لیستوفر (با تعداد تکرار در کل پروژه)."""
    part_code: str          # مثلاً "BFP-T1:FlangeTop" یا "PZ:ContPlate"
    source_id: str          # شناسه تیپ یا گره
    category: str           # "FLANGE_PLATE" | "WEB_PLATE" | "CONTINUITY_PLATE" | "DOUBLER_PLATE"
    thickness_mm: float
    length_mm: float
    width_mm: float
    quantity: int

    @property
    def unit_area_mm2(self) -> float:
        return self.length_mm * self.width_mm

    @property
    def total_area_mm2(self) -> float:
        return self.unit_area_mm2 * self.quantity

    @property
    def total_weight_kg(self) -> float:
        return self.total_area_mm2 * self.thickness_mm * STEEL_DENSITY_KG_PER_MM3


@dataclass
class AnglePiece:
    """یک قطعه نبشی (برای اتصال جان WFP) جهت چیدمان روی شاخه ۶ یا ۱۲ متری."""
    source_id: str
    profile: str
    length_mm: float
    t_mm: float
    leg_mm: float
    quantity: int

    @property
    def total_weight_kg(self) -> float:
        # مساحت تقریبی نبشی بال‌مساوی: (2*leg - t)*t
        area_mm2 = max(1.0, (2.0 * self.leg_mm - self.t_mm) * self.t_mm)
        return area_mm2 * self.length_mm * self.quantity * STEEL_DENSITY_KG_PER_MM3


@dataclass
class PlacedRect:
    """مختصات دقیق یک قطعه چیده‌شده روی شیت (آماده برای رسم ۲بعدی نقشه برش در GUI)."""
    part_code: str
    x_mm: float
    y_mm: float
    w_mm: float             # بعد در راستای طول شیت (X)
    h_mm: float             # بعد در راستای عرض شیت (Y)
    rotated: bool = False


@dataclass
class SheetLayout:
    """نقشه برش یک شیت ورق."""
    sheet_index: int
    sheet_length_mm: float
    sheet_width_mm: float
    thickness_mm: float
    placements: List[PlacedRect] = field(default_factory=list)

    @property
    def used_area_mm2(self) -> float:
        return sum(p.w_mm * p.h_mm for p in self.placements)

    @property
    def total_area_mm2(self) -> float:
        return self.sheet_length_mm * self.sheet_width_mm

    @property
    def utilization_pct(self) -> float:
        return round((self.used_area_mm2 / self.total_area_mm2) * 100.0, 1) if self.total_area_mm2 > 0 else 0.0

    @property
    def waste_pct(self) -> float:
        return round(max(0.0, 100.0 - self.utilization_pct), 1)


@dataclass
class ThicknessNestingSummary:
    """خلاصه چیدمان، وزن خالص/ناخالص و پرت برای یک ضخامت مشخص."""
    thickness_mm: float
    sheet_length_mm: float
    sheet_width_mm: float
    total_pieces: int
    sheets_required: int
    net_weight_kg: float
    gross_weight_kg: float
    waste_weight_kg: float
    waste_pct: float
    last_sheet_util_pct: float
    oversized_pieces: List[str] = field(default_factory=list)
    sheets: List[SheetLayout] = field(default_factory=list)
    best_alt_sheet_note: str = ""

    def to_dict(self, include_placements: bool = False) -> Dict[str, Any]:
        d = {
            "thickness_mm": self.thickness_mm,
            "sheet_size_mm": f"{self.sheet_length_mm:.0f}x{self.sheet_width_mm:.0f}",
            "total_pieces": self.total_pieces,
            "sheets_required": self.sheets_required,
            "net_weight_kg": round(self.net_weight_kg, 1),
            "gross_weight_kg": round(self.gross_weight_kg, 1),
            "waste_weight_kg": round(self.waste_weight_kg, 1),
            "waste_pct": round(self.waste_pct, 1),
            "last_sheet_util_pct": round(self.last_sheet_util_pct, 1),
            "oversized_pieces": self.oversized_pieces,
            "best_alt_sheet_note": self.best_alt_sheet_note,
        }
        if include_placements:
            d["sheets"] = [
                {
                    "sheet_index": sh.sheet_index,
                    "utilization_pct": sh.utilization_pct,
                    "waste_pct": sh.waste_pct,
                    "placements": [asdict(p) for p in sh.placements],
                }
                for sh in self.sheets
            ]
        return d


@dataclass
class ConsolidationSuggestion:
    """پیشنهاد هوشمند ارتقای ضخامت یک گروه کم‌تعداد به ضخامت بزرگ‌تر برای حذف شیت اضافه."""
    from_thickness_mm: float
    to_thickness_mm: float
    piece_count: int
    sheets_saved: int
    gross_weight_saved_kg: float
    waste_before_pct: float
    waste_after_pct: float
    note: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ProjectBOMReport:
    """گزارش کامل لیستوفر، چیدمان شیت، نبشی، پیچ و پیشنهادهای اقتصادی پروژه."""
    sheet_length_mm: float
    sheet_width_mm: float
    kerf_mm: float
    plate_pieces: List[PlatePiece] = field(default_factory=list)
    nesting_by_thickness: List[ThicknessNestingSummary] = field(default_factory=list)
    consolidation_suggestions: List[ConsolidationSuggestion] = field(default_factory=list)
    angle_bars_summary: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    bolts_summary: Dict[str, int] = field(default_factory=dict)  # "M24 (10.9)" -> total_qty

    @property
    def total_net_plate_kg(self) -> float:
        return round(sum(n.net_weight_kg for n in self.nesting_by_thickness), 1)

    @property
    def total_gross_plate_kg(self) -> float:
        return round(sum(n.gross_weight_kg for n in self.nesting_by_thickness), 1)

    @property
    def total_waste_kg(self) -> float:
        return round(max(0.0, self.total_gross_plate_kg - self.total_net_plate_kg), 1)

    @property
    def overall_waste_pct(self) -> float:
        if self.total_gross_plate_kg <= 1e-6:
            return 0.0
        return round((self.total_waste_kg / self.total_gross_plate_kg) * 100.0, 1)

    @property
    def total_sheets(self) -> int:
        return sum(n.sheets_required for n in self.nesting_by_thickness)

    def save_json(self, filepath: str | Path, include_placements: bool = True) -> Path:
        p = Path(filepath)
        p.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "sheet_size_mm": f"{self.sheet_length_mm:.0f}x{self.sheet_width_mm:.0f}",
            "kerf_mm": self.kerf_mm,
            "summary": {
                "total_sheets": self.total_sheets,
                "total_net_plate_kg": self.total_net_plate_kg,
                "total_gross_plate_kg": self.total_gross_plate_kg,
                "total_waste_kg": self.total_waste_kg,
                "overall_waste_pct": self.overall_waste_pct,
                "total_bolts": sum(self.bolts_summary.values()),
            },
            "nesting_by_thickness": [n.to_dict(include_placements=include_placements) for n in self.nesting_by_thickness],
            "consolidation_suggestions": [s.to_dict() for s in self.consolidation_suggestions],
            "angle_bars_summary": self.angle_bars_summary,
            "bolts_summary": self.bolts_summary,
            "plate_bom": [asdict(pc) for pc in self.plate_pieces],
        }
        with open(p, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        return p


# ==============================================================================
# ۲. الگوریتم چیدمان ۲بعدی شیت (Best-Shelf 2D Guillotine Packing با چرخش ۹۰ درجه)
# ==============================================================================
def _pack_single_strategy(
    rects: List[Tuple[str, float, float]],
    sheet_l: float,
    sheet_w: float,
    kerf: float,
    margin: float,
    prefer_horizontal: bool,
) -> Tuple[List[SheetLayout], List[str]]:
    """
    چیدمان Shelf-Guillotine با جستجوی بهترین ردیف (Best-Fit Shelf) روی همه شیت‌های باز.
    هر قطعه در صورت نیاز ۹۰ درجه چرخانده می‌شود تا کمترین ارتفاع ردیف و بیشترین پرشدگی حاصل شود.
    """
    usable_l = sheet_l - 2.0 * margin
    usable_w = sheet_w - 2.0 * margin

    # مرتب‌سازی قطعات: ابتدا بزرگ‌ترین بعد یا مساحت نزولی
    def _sort_key(item: Tuple[str, float, float]) -> Tuple[float, float]:
        _, a, b = item
        if prefer_horizontal:
            return (min(a, b), max(a, b))
        return (max(a, b), a * b)

    ordered = sorted(rects, key=_sort_key, reverse=True)

    # ساختار هر شیت: لیست ردیف‌ها [y_start, shelf_h, x_cursor]
    sheets_meta: List[Tuple[SheetLayout, List[List[float]]]] = []
    oversized: List[str] = []

    for code, dim_a, dim_b in ordered:
        # دو جهت ممکن (w along X=length, h along Y=width)
        orientations = [(dim_a, dim_b, False)]
        if abs(dim_a - dim_b) > 1e-6:
            orientations.append((dim_b, dim_a, True))

        valid_orients = [
            (w, h, rot) for (w, h, rot) in orientations
            if w <= usable_l + 1e-6 and h <= usable_w + 1e-6
        ]
        if not valid_orients:
            oversized.append(f"{code} ({dim_a:.0f}x{dim_b:.0f}mm)")
            continue

        placed = False

        # ۱) تلاش برای جا دادن در یکی از ردیف‌های باز (پنجره فعال برای سرعت بالا روی مدل‌های سنگین)
        best_slot: Optional[Tuple[float, int, int, float, float, bool]] = None
        start_idx = max(0, len(sheets_meta) - 16)
        for s_idx in range(start_idx, len(sheets_meta)):
            sh_layout, shelves = sheets_meta[s_idx]
            for sh_i, shelf in enumerate(shelves):
                y_s, sh_h, x_cur = shelf
                for w, h, rot in valid_orients:
                    step_x = w + (kerf if x_cur > margin + 1e-6 else 0.0)
                    if h <= sh_h + 1e-6 and (x_cur + step_x) <= (sheet_l - margin + 1e-6):
                        waste_h = sh_h - h
                        if best_slot is None or waste_h < best_slot[0]:
                            best_slot = (waste_h, s_idx, sh_i, w, h, rot)
                            if waste_h <= 1e-6:
                                break
                if best_slot is not None and best_slot[0] <= 1e-6:
                    break
            if best_slot is not None and best_slot[0] <= 1e-6:
                break

        if best_slot is not None:
            _, s_idx, sh_i, w, h, rot = best_slot
            sh_layout, shelves = sheets_meta[s_idx]
            y_s, sh_h, x_cur = shelves[sh_i]
            px = x_cur + (kerf if x_cur > margin + 1e-6 else 0.0)
            sh_layout.placements.append(PlacedRect(part_code=code, x_mm=round(px, 1), y_mm=round(y_s, 1), w_mm=w, h_mm=h, rotated=rot))
            shelves[sh_i][2] = px + w
            placed = True

        # ۲) ساخت ردیف جدید در یکی از شیت‌های باز (انتخاب جهتی که کمترین ارتفاع Y مصرف کند)
        if not placed:
            valid_orients_sorted = sorted(valid_orients, key=lambda o: o[1])
            for sh_layout, shelves in sheets_meta[start_idx:]:
                y_next = (shelves[-1][0] + shelves[-1][1] + kerf) if shelves else margin
                for w, h, rot in valid_orients_sorted:
                    if (y_next + h) <= (sheet_w - margin + 1e-6) and (margin + w) <= (sheet_l - margin + 1e-6):
                        sh_layout.placements.append(PlacedRect(part_code=code, x_mm=round(margin, 1), y_mm=round(y_next, 1), w_mm=w, h_mm=h, rotated=rot))
                        shelves.append([y_next, h, margin + w])
                        placed = True
                        break
                if placed:
                    break

        # ۳) باز کردن شیت جدید
        if not placed:
            w, h, rot = min(valid_orients, key=lambda o: o[1])
            new_sh = SheetLayout(
                sheet_index=len(sheets_meta) + 1,
                sheet_length_mm=sheet_l,
                sheet_width_mm=sheet_w,
                thickness_mm=0.0,
            )
            new_sh.placements.append(PlacedRect(part_code=code, x_mm=round(margin, 1), y_mm=round(margin, 1), w_mm=w, h_mm=h, rotated=rot))
            sheets_meta.append((new_sh, [[margin, h, margin + w]]))

    return [sh for sh, _ in sheets_meta], oversized


def pack_plates_for_thickness(
    thickness_mm: float,
    pieces: List[PlatePiece],
    sheet_l: float,
    sheet_w: float,
    kerf_mm: float = 5.0,
    margin_mm: float = 10.0,
    check_alt_sheets: bool = True,
) -> ThicknessNestingSummary:
    """اجرای دو استراتژی چیدمان برای یک ضخامت و انتخاب کم‌پرت‌ترین نقشه برش."""
    expanded: List[Tuple[str, float, float]] = []
    for pc in pieces:
        if pc.quantity <= 0 or pc.length_mm <= 0 or pc.width_mm <= 0:
            continue
        for _ in range(pc.quantity):
            expanded.append((pc.part_code, pc.length_mm, pc.width_mm))

    if not expanded:
        return ThicknessNestingSummary(thickness_mm, sheet_l, sheet_w, 0, 0, 0.0, 0.0, 0.0, 0.0, 0.0)

    sh_a, ov_a = _pack_single_strategy(expanded, sheet_l, sheet_w, kerf_mm, margin_mm, prefer_horizontal=True)
    sh_b, ov_b = _pack_single_strategy(expanded, sheet_l, sheet_w, kerf_mm, margin_mm, prefer_horizontal=False)

    # انتخاب استراتژی با کمترین تعداد شیت (و در تساوی، بیشترین تراکم شیت آخر)
    def _score(sh_list: List[SheetLayout]) -> Tuple[int, float]:
        if not sh_list:
            return (0, 0.0)
        return (len(sh_list), -sh_list[-1].utilization_pct)

    best_sheets, best_ov = (sh_a, ov_a) if _score(sh_a) <= _score(sh_b) else (sh_b, ov_b)
    for sh in best_sheets:
        sh.thickness_mm = thickness_mm

    n_sheets = len(best_sheets)
    net_area = sum(sh.used_area_mm2 for sh in best_sheets)
    gross_area = n_sheets * sheet_l * sheet_w
    net_kg = net_area * thickness_mm * STEEL_DENSITY_KG_PER_MM3
    gross_kg = gross_area * thickness_mm * STEEL_DENSITY_KG_PER_MM3
    waste_kg = max(0.0, gross_kg - net_kg)
    waste_pct = (waste_kg / gross_kg * 100.0) if gross_kg > 1e-6 else 0.0
    last_util = best_sheets[-1].utilization_pct if best_sheets else 0.0

    # مقایسه سریع با سایزهای دیگر شیت بازار برای کاهش پرت
    alt_note = ""
    if check_alt_sheets and n_sheets > 0:
        best_alt_waste = waste_pct
        for alt_l, alt_w in STANDARD_SHEET_OPTIONS_MM:
            if abs(alt_l - sheet_l) < 1 and abs(alt_w - sheet_w) < 1:
                continue
            alt_res = pack_plates_for_thickness(
                thickness_mm, pieces, alt_l, alt_w, kerf_mm, margin_mm, check_alt_sheets=False
            )
            if alt_res.sheets_required > 0 and (alt_res.waste_pct + 4.0) < best_alt_waste:
                best_alt_waste = alt_res.waste_pct
                alt_note = (
                    f"شیت {alt_l:.0f}x{alt_w:.0f}mm ({alt_res.sheets_required} شیت، پرت {alt_res.waste_pct:.1f}%) "
                    f"اقتصادی‌تر از {sheet_l:.0f}x{sheet_w:.0f}mm است."
                )

    return ThicknessNestingSummary(
        thickness_mm=thickness_mm,
        sheet_length_mm=sheet_l,
        sheet_width_mm=sheet_w,
        total_pieces=len(expanded),
        sheets_required=n_sheets,
        net_weight_kg=round(net_kg, 1),
        gross_weight_kg=round(gross_kg, 1),
        waste_weight_kg=round(waste_kg, 1),
        waste_pct=round(waste_pct, 1),
        last_sheet_util_pct=round(last_util, 1),
        oversized_pieces=sorted(set(best_ov)),
        sheets=best_sheets,
        best_alt_sheet_note=alt_note,
    )


def pack_angles_1d(angles: List[AnglePiece], bar_length_mm: float = 6000.0, kerf_mm: float = 5.0) -> Dict[str, Dict[str, Any]]:
    """چیدمان ۱بعدی (First-Fit Decreasing) نبشی‌های WFP روی شاخه‌های ۶ یا ۱۲ متری."""
    by_prof: Dict[str, List[AnglePiece]] = {}
    for ap in angles:
        by_prof.setdefault(ap.profile, []).append(ap)

    summary: Dict[str, Dict[str, Any]] = {}
    for prof, plist in sorted(by_prof.items()):
        lengths = []
        net_kg = 0.0
        for ap in plist:
            lengths.extend([ap.length_mm] * ap.quantity)
            net_kg += ap.total_weight_kg
        lengths.sort(reverse=True)

        bars_rem: List[float] = []
        for ln in lengths:
            placed = False
            for i, rem in enumerate(bars_rem):
                need = ln + (kerf_mm if rem < bar_length_mm - 1e-6 else 0.0)
                if need <= rem + 1e-6:
                    bars_rem[i] -= need
                    placed = True
                    break
            if not placed:
                bars_rem.append(max(0.0, bar_length_mm - ln))

        n_bars = len(bars_rem)
        total_len_used = sum(lengths)
        total_len_bought = n_bars * bar_length_mm
        waste_pct = ((total_len_bought - total_len_used) / total_len_bought * 100.0) if total_len_bought > 0 else 0.0
        unit_kg_per_mm = (net_kg / total_len_used) if total_len_used > 0 else 0.0

        summary[prof] = {
            "bar_length_mm": bar_length_mm,
            "total_pieces": len(lengths),
            "bars_required": n_bars,
            "net_weight_kg": round(net_kg, 1),
            "gross_weight_kg": round(total_len_bought * unit_kg_per_mm, 1),
            "waste_pct": round(waste_pct, 1),
        }
    return summary


# ==============================================================================
# ۳. استخراج‌کننده کامل لیستوفر از نتایج تیپ‌بندی و چشمه اتصال
# ==============================================================================
class NestingOptimizer:
    """تبدیل نتایج طراحی تیپ‌ها و چشمه اتصال به لیستوفر، نقشه برش و پیشنهادهای اقتصادی."""

    def __init__(self, params: DesignParameters, kerf_mm: float = 5.0, margin_mm: float = 10.0) -> None:
        self.params = params
        self.sheet_l = float(params.sheet_length_mm)
        self.sheet_w = float(params.sheet_width_mm)
        self.kerf_mm = float(kerf_mm)
        self.margin_mm = float(margin_mm)
        self.log = get_logger("Nesting")

    def extract_bom(
        self,
        typ_summary: Optional[TypificationSummary] = None,
        pz_results: Optional[List[JointPanelZoneResult]] = None,
        snap: Optional[StructuralModelSnapshot] = None,
        ends_per_beam: int = 2,
        simple_summary: Optional[Any] = None,
        simple_bolted_summary: Optional[Any] = None,
        continuous_summary: Optional[Any] = None,
        base_plate_summary: Optional[Any] = None,
        column_splice_summary: Optional[Any] = None,
        gusset_results: Optional[List[Any]] = None,
        bracing_summary: Optional[Any] = None,
        beam_bracing_results: Optional[List[Any]] = None,
    ) -> Tuple[List[PlatePiece], List[AnglePiece], Dict[str, int]]:
        """استخراج تمام ورق‌ها، نبشی‌ها و پیچ‌های پروژه با ضریب تکرار دقیق."""
        plates: List[PlatePiece] = []
        angles: List[AnglePiece] = []
        bolts: Dict[str, int] = {}

        def _add_bolt(b_type: str, b_grade: str, qty: int) -> None:
            if qty <= 0 or not b_type or "FAILED" in b_type:
                return
            key = f"{b_type} ({b_grade})"
            bolts[key] = bolts.get(key, 0) + int(qty)

        # ۱) قطعات حاصل از تیپ‌های اتصال تیر به ستون
        if typ_summary is not None:
            for grp in typ_summary.types:
                r = grp.design_result
                if r is None:
                    continue
                n_ends = grp.member_count * ends_per_beam
                tid = grp.type_id
                fl = r.flange_connection
                wb = r.web_connection

                if r.conn_type == "WFP":
                    pt = fl.get("plate_top", {})
                    pb = fl.get("plate_bottom", {})
                    if pt.get("t_mm", 0) > 0:
                        plates.append(PlatePiece(f"{tid}:TopPlate", tid, "FLANGE_PLATE", pt["t_mm"], pt["L_final_mm"], pt["b2_mm"], n_ends))
                    if pb.get("t_mm", 0) > 0:
                        plates.append(PlatePiece(f"{tid}:BotPlate", tid, "FLANGE_PLATE", pb["t_mm"], pb["L_final_mm"], pb["b3_mm"], n_ends))
                    if wb.get("selected_profile") and wb["selected_profile"] != "FAILED":
                        angles.append(
                            AnglePiece(tid, wb["selected_profile"], wb["length_mm"], wb["t_mm"], wb["leg_mm"], 2 * n_ends)
                        )

                elif r.conn_type == "BFP":
                    if fl.get("plate_thickness_mm", 0) > 0:
                        plates.append(PlatePiece(f"{tid}:TopPlate", tid, "FLANGE_PLATE", fl["plate_thickness_mm"], fl["plate_length_mm"], fl["top_plate_width_col_mm"], n_ends))
                        plates.append(PlatePiece(f"{tid}:BotPlate", tid, "FLANGE_PLATE", fl["plate_thickness_mm"], fl["plate_length_mm"], fl["bottom_plate_width_mm"], n_ends))
                    _add_bolt(fl.get("bolt_type", ""), fl.get("bolt_grade", self.params.bolt_grade), 2 * fl.get("total_bolt_count", 0) * n_ends)

                    if wb.get("plate_thickness_mm", 0) > 0:
                        plates.append(PlatePiece(f"{tid}:WebTab", tid, "WEB_PLATE", wb["plate_thickness_mm"], wb["plate_height_mm"], wb["plate_width_mm"], n_ends))
                    _add_bolt(wb.get("bolt_type", ""), wb.get("bolt_grade", self.params.bolt_grade), wb.get("bolt_count", 0) * n_ends)

                elif r.conn_type == "RBS":
                    if wb.get("plate_thickness_mm", 0) > 0:
                        plates.append(PlatePiece(f"{tid}:WebTab", tid, "WEB_PLATE", wb["plate_thickness_mm"], wb["plate_height_mm"], wb["plate_width_mm"], n_ends))
                    _add_bolt(wb.get("bolt_type", ""), wb.get("bolt_grade", self.params.bolt_grade), wb.get("bolt_count", 0) * n_ends)

                elif r.conn_type == "TREE_SPLICE":
                    # هر انتهای تیر ۲ بال (بالا و پایین) دارد؛ روی هر بال ۱ ورق بیرونی و ۲ ورق داخلی
                    if fl.get("tp_top_mm", 0) > 0:
                        plates.append(PlatePiece(f"{tid}:FlangeOuter", tid, "FLANGE_PLATE", fl["tp_top_mm"], fl["plate_total_length_mm"], fl["width_top_mm"], 2 * n_ends))
                    if fl.get("tp_bottom_mm", 0) > 0:
                        plates.append(PlatePiece(f"{tid}:FlangeInner", tid, "FLANGE_PLATE", fl["tp_bottom_mm"], fl["plate_total_length_mm"], fl["width_bottom_each_mm"], 4 * n_ends))
                    # هر وصله بال ۲ طرف دارد × ۲ بال × تعداد انتهاها
                    _add_bolt(fl.get("bolt_type", ""), fl.get("bolt_grade", self.params.bolt_grade), 4 * fl.get("n_bolts_per_side", 0) * n_ends)

                    # ۲ ورق وصله جان در طرفین جان + ۱ ورق اتصال جان دستک به ستون
                    if wb.get("splice_plate_thickness_mm", 0) > 0:
                        plates.append(PlatePiece(f"{tid}:WebSplice", tid, "WEB_PLATE", wb["splice_plate_thickness_mm"], wb["splice_plate_height_mm"], wb["splice_plate_total_width_mm"], 2 * n_ends))
                    if wb.get("col_shear_tab_thickness_mm", 0) > 0:
                        plates.append(PlatePiece(f"{tid}:ColShearTab", tid, "WEB_PLATE", wb["col_shear_tab_thickness_mm"], wb["col_shear_tab_height_mm"], 120.0, n_ends))
                    _add_bolt(wb.get("bolt_type", ""), wb.get("bolt_grade", self.params.bolt_grade), 2 * wb.get("bolt_count_per_side", 0) * n_ends)

        # ۲) ورق‌های پیوستگی و ورق‌های مضاعف چشمه اتصال ستون‌ها
        if pz_results:
            for jpz in pz_results:
                col_obj = snap.columns.get(jpz.bottom_col_name) if snap else None
                sec = col_obj.section if col_obj else None
                d_c = (sec.d * 1000.0) if (sec and sec.d > 0) else 350.0
                bf_c = (sec.bf * 1000.0) if (sec and sec.bf > 0) else 350.0
                tf_c = (sec.tf * 1000.0) if (sec and sec.tf > 0) else 15.0
                tw_c = (sec.tw * 1000.0) if (sec and sec.tw > 0) else 12.0
                fam = sec.shape_family if sec else "BOX"

                # ورق پیوستگی (۲ تراز: بال بالایی و بال پایینی تیر)
                t_cp = jpz.max_t_continuity_mm
                if t_cp > 0:
                    if fam == "BOX":
                        l_cp = max(80.0, d_c - 2.0 * tf_c)
                        w_cp = max(80.0, bf_c - 2.0 * tw_c)
                        plates.append(PlatePiece(f"PZ:{jpz.bottom_col_section}:CP", jpz.joint_name, "CONTINUITY_PLATE", t_cp, l_cp, w_cp, 2))
                    else:
                        l_cp = max(80.0, d_c - 2.0 * tf_c)
                        w_cp = max(50.0, (bf_c - tw_c) / 2.0)
                        plates.append(PlatePiece(f"PZ:{jpz.bottom_col_section}:CP", jpz.joint_name, "CONTINUITY_PLATE", t_cp, l_cp, w_cp, 4))

                # ورق مضاعف چشمه اتصال (در هر جهتی که نیاز است ۲ ورق به ارتفاع تیر + 150mm)
                for dir_lbl, t_dp, dir_obj in (("X", jpz.max_t_doubler_x_mm, jpz.dir_x), ("Y", jpz.max_t_doubler_y_mm, jpz.dir_y)):
                    if t_dp > 0 and getattr(dir_obj, "doubler_mode", "") != "BOX_THICKER_WALL":
                        d_bm_mm = 400.0
                        if snap and dir_obj and dir_obj.critical_beam in snap.beams:
                            bm_s = snap.beams[dir_obj.critical_beam].section
                            if bm_s and bm_s.d > 0:
                                d_bm_mm = bm_s.d * 1000.0
                        h_dp = d_bm_mm + 150.0
                        w_dp = max(100.0, (d_c if dir_lbl == "X" else bf_c) - 2.0 * tf_c)
                        plates.append(PlatePiece(f"PZ:{jpz.bottom_col_section}:DP_{dir_lbl}", jpz.joint_name, "DOUBLER_PLATE", t_dp, h_dp, w_dp, 2))


        # ۳) قطعات حاصل از اتصالات ساده (مفصلی) جوشی (ورق‌ها برای چیدمان ۲بعدی شیت + نبشی‌ها و سپری‌ها برای چیدمان ۱بعدی شاخه)
        if simple_summary is not None and getattr(simple_summary, "types", None):
            import re as _re_ang
            for grp in simple_summary.types:
                dr = grp.design_result
                if dr is None or grp.end_count <= 0:
                    continue
                n_ends = int(grp.end_count)
                tid = grp.type_id
                g = dr.geometry or {}
                for item in (dr.bom_items or []):
                    cat = str(item.get("category", "")).upper()
                    qty_u = int(item.get("qty", 1) or 1)
                    tot_q = qty_u * n_ends
                    if tot_q <= 0:
                        continue
                    nm = str(item.get("item", "Part"))
                    l_mm = float(item.get("length_mm", 0.0) or 0.0)
                    w_mm = float(item.get("width_mm", 0.0) or 0.0)
                    t_mm = float(item.get("thickness_mm", 0.0) or 0.0)

                    if cat == "PLATE" and t_mm > 0 and l_mm > 10 and w_mm > 10:
                        short_tag = nm.split("(")[0].strip().replace(" ", "_")[:24]
                        plates.append(PlatePiece(
                            part_code=f"{tid}:{short_tag}",
                            source_id=tid,
                            category="SIMPLE_PLATE",
                            thickness_mm=t_mm,
                            length_mm=max(l_mm, w_mm),
                            width_mm=min(l_mm, w_mm),
                            quantity=tot_q,
                        ))
                    elif cat in ("ANGLE", "TEE") and l_mm > 10:
                        # استخراج مشخصات پروفیل (مثلاً L100x10 یا 1/2 IPE180)
                        m_ang = _re_ang.search(r"\b(L\d+[x×]\d+(?:[x×]\d+)?)", nm, flags=_re_ang.I)
                        if m_ang:
                            prof_nm = m_ang.group(1).upper().replace("×", "x")
                            nums = [float(x) for x in _re_ang.findall(r"\d+(?:\.\d+)?", prof_nm)]
                            leg_v = nums[0] if nums else 80.0
                            t_v = nums[-1] if len(nums) >= 2 else 8.0
                        else:
                            prof_nm = nm.split("(")[0].strip()[:22]
                            leg_v = float(g.get("bf_mm", g.get("leg_mm", 90.0)) or 90.0)
                            t_v = float(g.get("tf_mm", g.get("t_mm", 8.0)) or 8.0)
                        angles.append(AnglePiece(
                            source_id=tid,
                            profile=prof_nm,
                            length_mm=l_mm,
                            t_mm=t_v,
                            leg_mm=leg_v,
                            quantity=tot_q,
                        ))

        # ۴) اتصالات ساده پیچی (Simple Bolted — ورق‌ها، نبشی‌ها و پیچ‌های پرمقاومت)
        if simple_bolted_summary is not None and getattr(simple_bolted_summary, "types", None):
            import re as _re_sb
            for grp in simple_bolted_summary.types:
                dr = grp.design_result
                n_ends = int(getattr(grp, "end_count", 0) or 0)
                if dr is None or n_ends <= 0:
                    continue
                tid = grp.type_id
                g = dr.geometry or {}
                for item in (dr.bom_items or []):
                    cat = str(item.get("category", "")).upper()
                    tot_q = int(item.get("qty", 1) or 1) * n_ends
                    if tot_q <= 0:
                        continue
                    nm = str(item.get("item", "Part"))
                    l_mm = float(item.get("length_mm", 0.0) or 0.0)
                    w_mm = float(item.get("width_mm", 0.0) or 0.0)
                    t_mm = float(item.get("thickness_mm", 0.0) or 0.0)
                    if cat == "PLATE" and t_mm > 0 and l_mm > 10 and w_mm > 10:
                        tag = nm.split("(")[0].strip().replace(" ", "_")[:24]
                        plates.append(PlatePiece(f"{tid}:{tag}", tid, "SIMPLE_BOLTED_PL", t_mm, max(l_mm, w_mm), min(l_mm, w_mm), tot_q))
                    elif cat in ("ANGLE", "TEE") and l_mm > 10:
                        m_a = _re_sb.search(r"\b(L\d+[x×]\d+(?:[x×]\d+)?)", nm, flags=_re_sb.I)
                        prof = m_a.group(1).upper().replace("×", "x") if m_a else nm.split("(")[0].strip()[:22]
                        nums = [float(x) for x in _re_sb.findall(r"\d+(?:\.\d+)?", prof)]
                        angles.append(AnglePiece(tid, prof, l_mm, nums[-1] if len(nums) >= 2 else 8.0, nums[0] if nums else 80.0, tot_q))
                    elif cat == "BOLT":
                        m_b = _re_sb.search(r"(M\d+)", nm, flags=_re_sb.I)
                        b_lbl = f"{m_b.group(1).upper()}-{dr.bolt_grade}" if m_b else f"{nm[:14]}-{dr.bolt_grade}"
                        bolts[b_lbl] = bolts.get(b_lbl, 0) + tot_q

        # ۵) اتصالات پیوسته تیر روی تیر (Continuous Beam-Over-Beam — ورق‌های بال، سخت‌کننده و نبشی جان)
        if continuous_summary is not None and getattr(continuous_summary, "types", None):
            import re as _re_cb
            for grp in continuous_summary.types:
                dr = grp.design_result
                n_cnt = int(getattr(grp, "crossing_count", 0) or getattr(grp, "member_count", 0) or 0)
                if dr is None or n_cnt <= 0:
                    continue
                tid = grp.type_id
                for item in (dr.bom_items or []):
                    cat = str(item.get("category", "")).upper()
                    tot_q = int(item.get("qty", 1) or 1) * n_cnt
                    if tot_q <= 0:
                        continue
                    nm = str(item.get("item", "Part"))
                    l_mm = float(item.get("length_mm", 0.0) or 0.0)
                    w_mm = float(item.get("width_mm", 0.0) or 0.0)
                    t_mm = float(item.get("thickness_mm", 0.0) or 0.0)
                    if cat == "PLATE" and t_mm > 0 and l_mm > 10 and w_mm > 10:
                        tag = nm.split("(")[0].strip().replace(" ", "_")[:24]
                        plates.append(PlatePiece(f"{tid}:{tag}", tid, "CONTINUOUS_PL", t_mm, max(l_mm, w_mm), min(l_mm, w_mm), tot_q))
                    elif cat == "ANGLE" and l_mm > 10:
                        m_a = _re_cb.search(r"\b(L\d+[x×]\d+(?:[x×]\d+)?)", nm, flags=_re_cb.I)
                        prof = m_a.group(1).upper().replace("×", "x") if m_a else nm.split("(")[0].strip()[:22]
                        nums = [float(x) for x in _re_cb.findall(r"\d+(?:\.\d+)?", prof)]
                        angles.append(AnglePiece(tid, prof, l_mm, nums[-1] if len(nums) >= 2 else 8.0, nums[0] if nums else 80.0, tot_q))

        # ۶) کف‌ستون‌ها (Base Plates — ورق کف‌ستون، سخت‌کننده‌ها و ورق‌های انتهایی میل‌مهار)
        if base_plate_summary is not None and getattr(base_plate_summary, "types", None):
            for grp in base_plate_summary.types:
                r = grp.design_result
                qty_c = int(getattr(grp, "member_count", 0) or 0)
                if r is None or qty_c <= 0:
                    continue
                tid = grp.type_id
                plates.append(PlatePiece(f"{tid}:BASE_PLATE", tid, "BASE_PLATE", float(r.tp_mm), max(float(r.B_mm), float(r.D_mm)), min(float(r.B_mm), float(r.D_mm)), qty_c))
                if r.has_stiffeners and int(r.stiffener_count_total or 0) > 0 and float(r.stiffener_thk_mm or 0) > 0:
                    b1 = max(50.0, 0.5 * (float(r.B_mm) - float(r.col_d_mm)))
                    hs = max(120.0, float(r.stiffener_height_mm or 250.0))
                    plates.append(PlatePiece(f"{tid}:BP_STIFF", tid, "BP_STIFFENER", float(r.stiffener_thk_mm), max(b1, hs), min(b1, hs), qty_c * int(r.stiffener_count_total)))
                if str(r.anchor_end_type or "").startswith("HEADED") and int(r.n_anchors_total or 0) > 0:
                    w_hd = max(110.0, float(r.anchor_diam_draw_mm or 24.0) * 4.5)
                    t_hd = 20.0 if float(r.anchor_diam_draw_mm or 24.0) > 28.0 else 15.0
                    plates.append(PlatePiece(f"{tid}:ANCHOR_HEAD", tid, "ANCHOR_HEAD_PL", t_hd, w_hd, w_hd, qty_c * int(r.n_anchors_total)))
                anc_k = f"ANCHOR-Ø{int(round(float(r.anchor_diam_draw_mm or 24.0)))}-{r.anchor_grade}"
                bolts[anc_k] = bolts.get(anc_k, 0) + qty_c * int(r.n_anchors_total or 0)

        # ۷) وصله ستون‌ها (Column Splices — ورق‌های پوششی بال/جان، پرکننده، پشت‌بند، درپوش CFT و کله‌قندی ۱:۶ + پیچ‌ها)
        if column_splice_summary is not None and getattr(column_splice_summary, "types", None):
            for grp in column_splice_summary.types:
                r = grp.design_result
                qty_s = int(getattr(grp, "member_count", 0) or 0)
                if r is None or qty_s <= 0:
                    continue
                tid = grp.type_id
                meth = str(r.splice_method or "DIRECT_CJP").upper()
                if r.has_taper_1_6 and float(r.taper_length_mm or 0) >= 80.0:
                    t_tap = max(12.0, float(r.tf_top_mm or 20.0))
                    n_f = 4 if str(r.shape_family).upper() == "BOX" else 2
                    w_t = max(float(r.d_bot_mm), float(r.bf_bot_mm))
                    plates.append(PlatePiece(f"{tid}:TAPER_1_6", tid, "SPLICE_TAPER", t_tap, max(float(r.taper_length_mm), w_t), min(float(r.taper_length_mm), w_t), qty_s * n_f))
                if bool(getattr(r, "is_cft_to_steel", False)):
                    plates.append(PlatePiece(f"{tid}:CFT_CAP", tid, "SPLICE_CFT_CAP", 20.0, max(float(r.d_bot_mm), float(r.bf_bot_mm)), min(float(r.d_bot_mm), float(r.bf_bot_mm)), qty_s))
                if meth != "DIRECT_CJP":
                    if float(r.flange_plate_t_mm or 0) > 0 and float(r.flange_plate_b_mm or 0) > 20:
                        lf = max(120.0, 2.0 * float(r.flange_plate_L_half_mm or 250.0))
                        plates.append(PlatePiece(f"{tid}:FL_COVER", tid, "SPLICE_FLANGE", float(r.flange_plate_t_mm), max(lf, float(r.flange_plate_b_mm)), min(lf, float(r.flange_plate_b_mm)), qty_s * 2))
                    if float(r.flange_filler_t_mm or 0) >= 4.0 and float(r.flange_filler_b_mm or 0) > 20:
                        plates.append(PlatePiece(f"{tid}:FL_FILLER", tid, "SPLICE_FILLER", float(r.flange_filler_t_mm), max(float(r.flange_filler_L_mm or 250.0), float(r.flange_filler_b_mm)), min(float(r.flange_filler_L_mm or 250.0), float(r.flange_filler_b_mm)), qty_s * 2))
                    if float(r.web_plate_t_mm or 0) > 0 and float(r.web_plate_b_mm or 0) > 20:
                        lw = max(120.0, 2.0 * float(r.web_plate_L_half_mm or 200.0))
                        plates.append(PlatePiece(f"{tid}:WEB_COVER", tid, "SPLICE_WEB", float(r.web_plate_t_mm), max(lw, float(r.web_plate_b_mm)), min(lw, float(r.web_plate_b_mm)), qty_s * 2))
                    if meth == "INDIRECT_BOLTED" and int(r.total_bolts_per_splice or 0) > 0:
                        bk = f"{r.bolt_name}-{r.bolt_grade}"
                        bolts[bk] = bolts.get(bk, 0) + qty_s * int(r.total_bolts_per_splice)

        # ۸) ورق‌های گاست مهاربند، ورق سپری، تقویتی Ae، وصله X و پیچ‌های مهاربند (فاز ۸-۴)
        if bracing_summary is not None and getattr(bracing_summary, "types", None):
            for bg in bracing_summary.types:
                r = getattr(bg, "design_result", None)
                qty_b = int(getattr(bg, "member_count", 0) or 0)
                if r is None or qty_b <= 0:
                    continue
                tid = str(getattr(bg, "type_id", "BR"))
                tg = float(getattr(r, "gusset_thickness_mm", 0.0) or 0.0)
                lg = float(getattr(r, "gusset_length_approx_mm", 0.0) or getattr(r, "L_beam_mm", 0.0) or 0.0)
                wg = float(getattr(r, "gusset_width_approx_mm", 0.0) or getattr(r, "L_col_mm", 0.0) or 0.0)
                if tg > 0 and lg > 40 and wg > 40:
                    plates.append(PlatePiece(f"{tid}:GUSSET", tid, "BRACE_GUSSET", tg, max(lg, wg), min(lg, wg), qty_b))
                # ورق سپری اتصال به ستون (T-Plate)
                t_tp = float(getattr(r, "col_t_plate_mm", 0.0) or 0.0)
                l_col = float(getattr(r, "L_col_mm", 0.0) or 0.0)
                if t_tp >= 8.0 and l_col > 100.0 and str(getattr(r, "gusset_to_col_method", "")).upper() == "BOLTED_T_PLATE":
                    plates.append(PlatePiece(f"{tid}:COL_TPLATE", tid, "BRACE_TPLATE", t_tp, max(l_col, 260.0), min(l_col, 260.0), qty_b))
                # ورق‌های تقویتی مقطع خالص SCBF (شرط Ae >= Ag)
                if getattr(r, "needs_net_section_reinf", False):
                    l_rf = max(200.0, float(getattr(r, "weld_length_mm", 300.0) or 300.0) + 120.0)
                    plates.append(PlatePiece(f"{tid}:NET_REINF", tid, "BRACE_REINF", max(8.0, min(15.0, tg * 0.6)), l_rf, 140.0, qty_b * 2))
                # پیچ‌های مهاربند
                nb_c = int(getattr(r, "total_bolts_per_conn", 0) or 0)
                if nb_c > 0:
                    _add_bolt(str(getattr(r, "bolt_name", "M22") or "M22"), str(getattr(r, "bolt_grade", "10.9") or "10.9"), qty_b * nb_c)
                # نبشی‌های دوبل بال (4L) در مهاربند I/H پیچی
                fl_spec = str(getattr(r, "flange_angle_spec", "") or "")
                if fl_spec.startswith("4×L"):
                    l_ang = max(350.0, float(getattr(r, "weld_length_mm", 350.0) or 350.0) * 2.0 + 180.0)
                    angles.append(AnglePiece(tid, fl_spec.replace("4×", ""), l_ang, 12.0, 120.0, qty_b * 4))
            # ورق‌های وصله وسط ضربدری X (شکل ۱۵-۱۱۱ اصغری)
            for xi_idx, xs in enumerate(getattr(bracing_summary, "x_splices", None) or [], start=1):
                tc_x = float(getattr(xs, "cover_plate_t_mm", 0.0) or 0.0)
                bc_x = float(getattr(xs, "cover_plate_b_mm", 0.0) or 0.0)
                lc_x = float(getattr(xs, "cover_plate_L_mm", 0.0) or 0.0)
                if tc_x >= 8.0 and bc_x > 40.0 and lc_x > 100.0:
                    plates.append(PlatePiece(f"XS-{xi_idx}:COVER", f"XS-{xi_idx}", "BRACE_XSPLICE", tc_x, max(lc_x, bc_x), min(lc_x, bc_x), 2))
        elif gusset_results:
            for gs in gusset_results:
                tg = float(getattr(gs, "gusset_thickness_mm", 0.0) or getattr(gs, "t_gusset_mm", 0.0) or 0.0)
                lg = float(getattr(gs, "gusset_length_approx_mm", 0.0) or getattr(gs, "l_gusset_mm", 0.0) or 0.0)
                wg = float(getattr(gs, "gusset_width_approx_mm", 0.0) or getattr(gs, "w_gusset_mm", 0.0) or 0.0)
                if tg > 0 and lg > 40 and wg > 40:
                    nm = str(getattr(gs, "brace_name", "BR"))
                    plates.append(PlatePiece(f"GUS:{nm}", nm, "BRACE_GUSSET", tg, max(lg, wg), min(lg, wg), 2))
        if beam_bracing_results:
            for fb in beam_bracing_results:
                n_fb = int(getattr(fb, "n_fly_braces", 0) or 0)
                if n_fb > 0:
                    prof = str(getattr(fb, "angle_profile", "L50x5") or "L50x5")
                    l_fb = float(getattr(fb, "fly_brace_length_mm", 700.0) or 700.0)
                    angles.append(AnglePiece(str(getattr(fb, "beam_name", "FB")), prof, l_fb, 5.0, 50.0, n_fb))

        return plates, angles, bolts

    def _suggest_consolidations(
        self,
        grouped_plates: Dict[float, List[PlatePiece]],
        nest_map: Dict[float, ThicknessNestingSummary],
    ) -> List[ConsolidationSuggestion]:
        """
        تحلیل اقتصادی تجمیع ضخامت‌ها:
        اگر ارتقای قطعات یک ضخامت کم‌مصرف به ضخامت بزرگ‌ترِ بعدی (که خودش در پروژه هست)
        باعث حذف شیت کامل و کاهش وزن کل خرید شود، پیشنهاد دقیق می‌دهد.
        """
        suggestions: List[ConsolidationSuggestion] = []
        thicks = sorted(grouped_plates.keys())

        for i in range(len(thicks) - 1):
            t_lo = thicks[i]
            t_hi = thicks[i + 1]
            # فقط وقتی جهش ضخامت منطقی است (مثلاً حداکثر 5 تا 10 میلی‌متر افزایش)
            if (t_hi - t_lo) > 10.0:
                continue

            n_lo = nest_map[t_lo]
            n_hi = nest_map[t_hi]
            if n_lo.sheets_required <= 0:
                continue
            # کاندیدای تجمیع: پرت بالا یا پرشدگی پایین شیت آخر
            if n_lo.waste_pct < 20.0 and n_lo.last_sheet_util_pct > 55.0:
                continue

            combined_pieces = list(grouped_plates[t_hi]) + [
                PlatePiece(
                    part_code=f"{p.part_code}[↑{t_hi:.0f}]",
                    source_id=p.source_id,
                    category=p.category,
                    thickness_mm=t_hi,
                    length_mm=p.length_mm,
                    width_mm=p.width_mm,
                    quantity=p.quantity,
                )
                for p in grouped_plates[t_lo]
            ]
            merged = pack_plates_for_thickness(
                t_hi, combined_pieces, self.sheet_l, self.sheet_w,
                self.kerf_mm, self.margin_mm, check_alt_sheets=False,
            )

            sheets_before = n_lo.sheets_required + n_hi.sheets_required
            gross_before = n_lo.gross_weight_kg + n_hi.gross_weight_kg
            net_before = n_lo.net_weight_kg + n_hi.net_weight_kg
            waste_before_pct = ((gross_before - net_before) / gross_before * 100.0) if gross_before > 0 else 0.0

            sheets_saved = sheets_before - merged.sheets_required
            gross_saved = gross_before - merged.gross_weight_kg

            if sheets_saved >= 1 and gross_saved > 0.0:
                suggestions.append(
                    ConsolidationSuggestion(
                        from_thickness_mm=t_lo,
                        to_thickness_mm=t_hi,
                        piece_count=n_lo.total_pieces,
                        sheets_saved=sheets_saved,
                        gross_weight_saved_kg=round(gross_saved, 1),
                        waste_before_pct=round(waste_before_pct, 1),
                        waste_after_pct=round(merged.waste_pct, 1),
                        note=(
                            f"ارتقای {n_lo.total_pieces} قطعه از ورق {t_lo:.0f}mm به {t_hi:.0f}mm: "
                            f"حذف {sheets_saved} شیت کامل، صرفه‌جویی {gross_saved:.0f} kg در وزن خرید "
                            f"(کاهش پرت ترکیبی از {waste_before_pct:.1f}% به {merged.waste_pct:.1f}%). "
                            f"[کنترل aw_min جوش پس از افزایش ضخامت لحاظ شود]"
                        ),
                    )
                )

        suggestions.sort(key=lambda s: s.gross_weight_saved_kg, reverse=True)
        return suggestions

    def run(
        self,
        typ_summary: Optional[TypificationSummary] = None,
        pz_results: Optional[List[JointPanelZoneResult]] = None,
        snap: Optional[StructuralModelSnapshot] = None,
        ends_per_beam: int = 2,
        angle_bar_length_mm: float = 6000.0,
        simple_summary: Optional[Any] = None,
        simple_bolted_summary: Optional[Any] = None,
        continuous_summary: Optional[Any] = None,
        base_plate_summary: Optional[Any] = None,
        column_splice_summary: Optional[Any] = None,
        gusset_results: Optional[List[Any]] = None,
        bracing_summary: Optional[Any] = None,
        beam_bracing_results: Optional[List[Any]] = None,
    ) -> ProjectBOMReport:
        """اجرای کامل BOM، چیدمان ۲بعدی شیت‌ها، چیدمان نبشی و بهینه‌سازی تجمیع ضخامت‌ها برای تمام ماژول‌ها."""
        with debug_step("تولید لیستوفر (BOM) و بهینه‌سازی چیدمان شیت (2D Nesting)", "Nesting"):
            plates, angles, bolts = self.extract_bom(
                typ_summary, pz_results, snap, ends_per_beam=ends_per_beam,
                simple_summary=simple_summary,
                simple_bolted_summary=simple_bolted_summary,
                continuous_summary=continuous_summary,
                base_plate_summary=base_plate_summary,
                column_splice_summary=column_splice_summary,
                gusset_results=gusset_results,
                bracing_summary=bracing_summary,
                beam_bracing_results=beam_bracing_results,
            )

            grouped: Dict[float, List[PlatePiece]] = {}
            for pc in plates:
                t_key = round(float(pc.thickness_mm), 1)
                grouped.setdefault(t_key, []).append(pc)

            nest_list: List[ThicknessNestingSummary] = []
            nest_map: Dict[float, ThicknessNestingSummary] = {}
            for t_mm in sorted(grouped.keys()):
                ns = pack_plates_for_thickness(
                    t_mm, grouped[t_mm], self.sheet_l, self.sheet_w,
                    self.kerf_mm, self.margin_mm, check_alt_sheets=True,
                )
                nest_list.append(ns)
                nest_map[t_mm] = ns

            suggestions = self._suggest_consolidations(grouped, nest_map)
            angle_sum = pack_angles_1d(angles, bar_length_mm=angle_bar_length_mm, kerf_mm=self.kerf_mm)

            report = ProjectBOMReport(
                sheet_length_mm=self.sheet_l,
                sheet_width_mm=self.sheet_w,
                kerf_mm=self.kerf_mm,
                plate_pieces=plates,
                nesting_by_thickness=nest_list,
                consolidation_suggestions=suggestions,
                angle_bars_summary=angle_sum,
                bolts_summary=dict(sorted(bolts.items())),
            )

            self.log.info(
                f"چیدمان شیت کامل شد -> {report.total_sheets} شیت ({self.sheet_l:.0f}x{self.sheet_w:.0f}mm) | "
                f"وزن خالص: {report.total_net_plate_kg:,.0f} kg | وزن خرید: {report.total_gross_plate_kg:,.0f} kg | "
                f"پرت کل: {report.overall_waste_pct:.1f}% | پیشنهاد تجمیع: {len(suggestions)}"
            )
            return report