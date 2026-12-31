# -*- coding: utf-8 -*-
"""
core/custom_types.py
فاز ۷-۱: هسته تیپ‌بندی دستی روی پلان (Interactive Plan Custom Typifier & Spec Registry)
  • مدیریت تیپ‌های دلخواه مهندس (مثلاً BP-T1، WFP-T1، SW-T1، SB-T1، CS-T1) در ۷ خانواده سازه‌ای
  • سوئیچ دوگانه برای هر تیپ:
      - CHECK: کنترل آیین‌نامه‌ای ابعاد واردشده تحت نیروهای ETABS تک‌تک اعضای عضو تیپ
      - AS_SPECIFIED: قفل ابعاد مصوب نقشه جهت تولید مستقیم خروجی اتوکد DXF و مدل Tekla
  • انتخاب چندعضوی هوشمند (کلیک روی پلان، کادر انتخاب Box/Marquee، فیلتر طبقه/مقطع/مفصل-گیردار/ستون پایه)
  • ذخیره و بارگذاری JSON استاندارد کنار مدل (Sidecar + Save/Load Dialog)
  • معماری ماژولار آماده اتصال مستقیم به ادیتورهای جزئیات فازهای ۷-۲ تا ۷-۷ (spec dict + audit_summary)
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from core.models import StructuralModelSnapshot

SCHEMA_VERSION = "1.0"

# پالت رنگ با کنتراست بالا (خوانا در هر دو تم روشن و تیره)
CUSTOM_TYPE_PALETTE: List[str] = [
    "#0284c7",  # آبی اقیانوسی
    "#059669",  # سبز زمردی
    "#d97706",  # کهربایی
    "#dc2626",  # قرمز
    "#7c3aed",  # بنفش
    "#db2777",  # سرخابی
    "#0891b2",  # فیروزه‌ای
    "#65a30d",  # سبز زیتونی
    "#ea580c",  # نارنجی
    "#4f46e5",  # نیلی
    "#0d9488",  # سبزآبی
    "#b45309",  # قهوه‌ای طلایی
]

CUSTOM_TYPE_CATEGORIES: Dict[str, Dict[str, Any]] = {
    "BASE_PLATE": {
        "title_fa": "کف‌ستون (Base Plate)",
        "prefix": "BP-T",
        "entity_kind": "COLUMN",
        "default_base_only": True,
        "sub_types": [
            ("BIAXIAL_FIXED", "گیردار دوطرفه (Biaxial Fixed)"),
            ("FIXED", "گیردار یک‌طرفه (Fixed)"),
            ("PINNED", "مفصلی (Pinned)"),
        ],
    },
    "RIGID_MOMENT": {
        "title_fa": "اتصال صلب (Moment)",
        "prefix": "MR-T",
        "entity_kind": "BEAM",
        "default_base_only": False,
        "sub_types": [
            ("WFP", "ورق روسری جوشی (WFP)"),
            ("BFP", "ورق روسری پیچی (BFP)"),
            ("RBS", "مقطع کاهش‌یافته (RBS)"),
            ("TREE_SPLICE", "درختی (Tree Splice)"),
        ],
    },
    "SIMPLE_WELDED": {
        "title_fa": "مفصلی جوشی",
        "prefix": "SW-T",
        "entity_kind": "BEAM",
        "default_base_only": False,
        "sub_types": [
            ("SIMPLE_2L", "نبشی دوبل جان (2L)"),
            ("SIMPLE_1L", "نبشی تک جان (1L)"),
            ("SIMPLE_TEE", "سپری جان (Tee)"),
            ("SIMPLE_SKEW_TEE", "سپری مورب (Skew Tee)"),
            ("SIMPLE_SEAT", "نشیمن تقویت‌نشده"),
            ("SIMPLE_STIFF_SEAT", "نشیمن تقویت‌شده"),
        ],
    },
    "SIMPLE_BOLTED": {
        "title_fa": "مفصلی پیچی",
        "prefix": "SB-T",
        "entity_kind": "BEAM",
        "default_base_only": False,
        "sub_types": [
            ("BOLT_SHEAR_TAB", "ورق برشی تکی (Shear Tab)"),
            ("BOLT_2L_WB", "نبشی دوبل جوشی-پیچی"),
            ("BOLT_2L_ALL", "نبشی دوبل تمام‌پیچی"),
            ("BOLT_1L", "نبشی تک پیچی"),
            ("BOLT_TEE", "سپری پیچی"),
            ("BOLT_ENDPLATE", "ورق انتهایی"),
            ("BOLT_SEAT", "نشیمن پیچی"),
            ("BOLT_STIFF_SEAT", "نشیمن تقویت‌شده پیچی"),
            ("BOLT_DBL_PLATE", "دو ورق به سخت‌کننده"),
        ],
    },
    "COLUMN_SPLICE": {
        "title_fa": "وصله ستون (Splice)",
        "prefix": "CS-T",
        "entity_kind": "COLUMN",
        "default_base_only": False,
        "sub_types": [
            ("INDIRECT_WELDED", "پوششی جوشی"),
            ("INDIRECT_BOLTED", "پوششی پیچی"),
            ("DIRECT_CJP", "مستقیم CJP"),
        ],
    },
    "PANEL_ZONE": {
        "title_fa": "چشمه اتصال (PZ)",
        "prefix": "PZ-T",
        "entity_kind": "COLUMN",
        "default_base_only": False,
        "sub_types": [
            ("CONTINUITY_DOUBLER", "ورق پیوستگی + مضاعف"),
            ("INTERNAL_DIAPHRAGM", "دیافراگم داخلی باکس/CFT"),
        ],
    },
    "CONTINUOUS_BEAM": {
        "title_fa": "پیوسته تیر روی تیر",
        "prefix": "CB-T",
        "entity_kind": "BEAM",
        "default_base_only": False,
        "sub_types": [
            ("ALT1", "تیر عبوری کوچکتر (Alt 1)"),
            ("ALT2", "تیرهای هم‌ارتفاع (Alt 2)"),
        ],
    },
    "BRACING_GUSSET": {
        "title_fa": "مهاربند و گاست (Bracing)",
        "prefix": "BR-T",
        "entity_kind": "BRACE",
        "default_base_only": False,
        "sub_types": [
            ("SCBF_WELDED", "SCBF جوشی (همگرای ویژه)"),
            ("SCBF_BOLTED", "SCBF پیچی (همگرای ویژه)"),
            ("OCBF_WELDED", "OCBF جوشی (همگرای معمولی)"),
            ("OCBF_BOLTED", "OCBF پیچی (همگرای معمولی)"),
            ("EBF_WELDED", "EBF جوشی (واگرا)"),
        ],
    },
}


def _norm_category(cat: str) -> str:
    c = str(cat or "BASE_PLATE").strip().upper()
    return c if c in CUSTOM_TYPE_CATEGORIES else "BASE_PLATE"


def _norm_mode(mode: str) -> str:
    m = str(mode or "CHECK").strip().upper()
    return "AS_SPECIFIED" if m == "AS_SPECIFIED" else "CHECK"


def _norm_type_id(raw: str) -> str:
    s = re.sub(r"\s+", "-", str(raw or "").strip())
    return s[:48]


@dataclass
class CustomTypeSpec:
    type_id: str
    category: str
    sub_type: str
    mode: str = "CHECK"                        # CHECK | AS_SPECIFIED
    color: str = "#0284c7"
    member_ids: List[str] = field(default_factory=list)
    spec: Dict[str, Any] = field(default_factory=dict)
    notes: str = ""
    audit_summary: Dict[str, Any] = field(default_factory=dict)
    updated_at: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "type_id": self.type_id,
            "category": self.category,
            "sub_type": self.sub_type,
            "mode": self.mode,
            "color": self.color,
            "member_ids": list(self.member_ids),
            "member_count": len(self.member_ids),
            "spec": dict(self.spec or {}),
            "notes": self.notes,
            "audit_summary": dict(self.audit_summary or {}),
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "CustomTypeSpec":
        cat = _norm_category(data.get("category", "BASE_PLATE"))
        meta = CUSTOM_TYPE_CATEGORIES[cat]
        def_sub = meta["sub_types"][0][0]
        raw_mids = data.get("member_ids") or []
        seen = set()
        clean_mids: List[str] = []
        for m in raw_mids:
            ms = str(m).strip()
            if ms and ms not in seen:
                seen.add(ms)
                clean_mids.append(ms)
        return cls(
            type_id=_norm_type_id(data.get("type_id", "")) or f"{meta['prefix']}1",
            category=cat,
            sub_type=str(data.get("sub_type", def_sub) or def_sub).strip().upper(),
            mode=_norm_mode(data.get("mode", "CHECK")),
            color=str(data.get("color", CUSTOM_TYPE_PALETTE[0]) or CUSTOM_TYPE_PALETTE[0]).strip(),
            member_ids=clean_mids,
            spec=dict(data.get("spec") or {}),
            notes=str(data.get("notes", "") or ""),
            audit_summary=dict(data.get("audit_summary") or {}),
            updated_at=str(data.get("updated_at", "") or ""),
        )


class CustomTypeRegistry:
    """مخزن مرکزی تیپ‌های دستی روی پلان (با تضمین انحصاری بودن هر عضو در هر خانواده اتصال)."""

    def __init__(self, project_name: str = "SteelConnPro", model_filename: str = "") -> None:
        self.project_name = project_name
        self.model_filename = model_filename
        self.types: Dict[str, CustomTypeSpec] = {}

    def _next_type_id(self, category: str) -> str:
        cat = _norm_category(category)
        pref = CUSTOM_TYPE_CATEGORIES[cat]["prefix"]
        n = 1
        while f"{pref}{n}" in self.types:
            n += 1
        return f"{pref}{n}"

    def _next_color(self, category: str) -> str:
        used = [t.color.lower() for t in self.types.values() if t.category == category]
        for col in CUSTOM_TYPE_PALETTE:
            if col.lower() not in used:
                return col
        return CUSTOM_TYPE_PALETTE[len(used) % len(CUSTOM_TYPE_PALETTE)]

    def create_or_update(
        self,
        category: str,
        type_id: str = "",
        sub_type: str = "",
        mode: str = "CHECK",
        color: str = "",
        notes: str = "",
        spec: Optional[Dict[str, Any]] = None,
        old_type_id: str = "",
    ) -> CustomTypeSpec:
        cat = _norm_category(category)
        meta = CUSTOM_TYPE_CATEGORIES[cat]
        tid = _norm_type_id(type_id) or self._next_type_id(cat)
        sub = str(sub_type or meta["sub_types"][0][0]).strip().upper()
        md = _norm_mode(mode)
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        old_key = _norm_type_id(old_type_id)
        if old_key and old_key != tid and old_key in self.types:
            if tid in self.types:
                raise ValueError(f"تیپ با نام «{tid}» هم‌اکنون وجود دارد.")
            existing = self.types.pop(old_key)
            sub_changed = (existing.sub_type != sub) or (existing.category != cat)
            existing.type_id = tid
            existing.category = cat
            existing.sub_type = sub
            existing.mode = md
            existing.color = color or existing.color or self._next_color(cat)
            existing.notes = notes
            if spec is not None:
                if dict(spec) != existing.spec:
                    existing.audit_summary = {}
                existing.spec = dict(spec)
            elif sub_changed:
                existing.spec = {}
            if sub_changed:
                existing.audit_summary = {}
            existing.updated_at = now
            self.types[tid] = existing
            return existing

        if tid in self.types:
            t = self.types[tid]
            sub_changed = (t.sub_type != sub) or (t.category != cat)
            t.category = cat
            t.sub_type = sub
            t.mode = md
            if color:
                t.color = color
            t.notes = notes
            if spec is not None:
                if dict(spec) != t.spec:
                    t.audit_summary = {}
                t.spec = dict(spec)
            elif sub_changed:
                t.spec = {}
            if sub_changed:
                t.audit_summary = {}
            t.updated_at = now
            return t

        t_new = CustomTypeSpec(
            type_id=tid,
            category=cat,
            sub_type=sub,
            mode=md,
            color=color or self._next_color(cat),
            member_ids=[],
            spec=dict(spec or {}),
            notes=notes,
            audit_summary={},
            updated_at=now,
        )
        self.types[tid] = t_new
        return t_new

    def delete_type(self, type_id: str) -> bool:
        tid = _norm_type_id(type_id)
        return self.types.pop(tid, None) is not None

    def set_mode(self, type_id: str, mode: str) -> CustomTypeSpec:
        tid = _norm_type_id(type_id)
        if tid not in self.types:
            raise KeyError(f"تیپ «{tid}» یافت نشد.")
        t = self.types[tid]
        t.mode = _norm_mode(mode)
        t.updated_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        return t

    def update_spec(self, type_id: str, spec_data: Dict[str, Any], replace: bool = False) -> CustomTypeSpec:
        tid = _norm_type_id(type_id)
        if tid not in self.types:
            raise KeyError(f"تیپ «{tid}» یافت نشد.")
        t = self.types[tid]
        if replace:
            t.spec = dict(spec_data or {})
        else:
            t.spec.update(dict(spec_data or {}))
        t.updated_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        return t

    def assign_members(
        self,
        type_id: str,
        member_ids: Sequence[str],
        exclusive_in_category: bool = True,
    ) -> Dict[str, Any]:
        tid = _norm_type_id(type_id)
        if tid not in self.types:
            raise KeyError(f"تیپ «{tid}» یافت نشد.")
        target = self.types[tid]
        clean_in = [str(m).strip() for m in (member_ids or []) if str(m).strip()]
        in_set = set(clean_in)
        moved_from = 0

        now_ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        if exclusive_in_category and in_set:
            for other_id, other in self.types.items():
                if other_id == tid or other.category != target.category:
                    continue
                before = len(other.member_ids)
                if before:
                    other.member_ids = [m for m in other.member_ids if m not in in_set]
                    diff = before - len(other.member_ids)
                    if diff > 0:
                        moved_from += diff
                        other.audit_summary = {}
                        other.updated_at = now_ts

        existing_set = set(target.member_ids)
        added = 0
        for m in clean_in:
            if m not in existing_set:
                target.member_ids.append(m)
                existing_set.add(m)
                added += 1
        if added > 0:
            target.audit_summary = {}
        target.updated_at = now_ts
        return {"type_id": tid, "added": added, "moved_from_other_types": moved_from, "total_members": len(target.member_ids)}

    def unassign_members(self, member_ids: Sequence[str], category: Optional[str] = None, type_id: str = "") -> int:
        rem_set = {str(m).strip() for m in (member_ids or []) if str(m).strip()}
        if not rem_set:
            return 0
        removed = 0
        now_ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        tid = _norm_type_id(type_id)
        cat = _norm_category(category) if category else None
        for k, t in self.types.items():
            if tid and k != tid:
                continue
            if cat and t.category != cat:
                continue
            before = len(t.member_ids)
            t.member_ids = [m for m in t.member_ids if m not in rem_set]
            diff = before - len(t.member_ids)
            if diff > 0:
                removed += diff
                t.audit_summary = {}
                t.updated_at = now_ts
        return removed

    def list_types(self, category: Optional[str] = None) -> List[Dict[str, Any]]:
        cat = _norm_category(category) if category else None
        out = [t.to_dict() for t in self.types.values() if (cat is None or t.category == cat)]
        return out

    def get_member_type_map(self, category: str) -> Dict[str, CustomTypeSpec]:
        cat = _norm_category(category)
        mp: Dict[str, CustomTypeSpec] = {}
        for t in self.types.values():
            if t.category != cat:
                continue
            for m in t.member_ids:
                mp[m] = t
        return mp

    def to_dict(self) -> Dict[str, Any]:
        return {
            "schema_version": SCHEMA_VERSION,
            "project_name": self.project_name,
            "model_filename": self.model_filename,
            "saved_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "types": [t.to_dict() for t in self.types.values()],
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "CustomTypeRegistry":
        reg = cls(
            project_name=str(data.get("project_name", "SteelConnPro") or "SteelConnPro"),
            model_filename=str(data.get("model_filename", "") or ""),
        )
        for item in (data.get("types") or []):
            if isinstance(item, dict):
                spec = CustomTypeSpec.from_dict(item)
                reg.types[spec.type_id] = spec
        return reg

    def save_json(self, filepath: str | Path) -> Path:
        p = Path(filepath)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(self.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
        return p

    @classmethod
    def load_json(cls, filepath: str | Path) -> "CustomTypeRegistry":
        p = Path(filepath)
        data = json.loads(p.read_text(encoding="utf-8-sig"))
        return cls.from_dict(data)


def default_sidecar_path(snap: Optional[StructuralModelSnapshot], project_name: str = "SteelConnPro") -> Path:
    stem = ""
    if snap is not None and getattr(snap, "model_filename", ""):
        stem = Path(str(snap.model_filename)).stem
    stem = re.sub(r"[^A-Za-z0-9_\-\u0600-\u06FF]+", "_", stem or project_name or "model").strip("_")
    return Path("Report") / f"custom_types_{stem}.json"


def get_stories_bottom_up(snap: StructuralModelSnapshot) -> List[Tuple[str, float]]:
    """استخراج لیست طبقات مرتب‌شده از پایین به بالا (BASE / پایین‌ترین تراز تا بام)."""
    z_map: Dict[str, List[float]] = {}
    for bm in snap.beams.values():
        st = bm.story or "STORY1"
        z_map.setdefault(st, []).append(0.5 * (bm.coord_i[2] + bm.coord_j[2]))
    for col in snap.columns.values():
        st = col.story or "STORY1"
        z_map.setdefault(st, []).append(max(col.coord_i[2], col.coord_j[2]))
    if not z_map:
        return [("STORY1", 0.0)]
    return sorted(
        [(st, round(sum(zs) / max(1, len(zs)), 2)) for st, zs in z_map.items()],
        key=lambda kv: kv[1],
    )


def _infer_base_columns(snap: StructuralModelSnapshot) -> set:
    """تشخیص دقیق ستون‌های پایه (پشتیبانی کامل از فونداسیون‌های پله‌ای چندتراز از طریق find_base_columns)."""
    try:
        from design.base_plate import find_base_columns
        found = find_base_columns(snap, story_filter="ALL")
        if found:
            return {c.name for c in found}
    except Exception:
        pass
    explicit = {c.name for c in snap.columns.values() if bool(getattr(c, "is_base_column", False))}
    if explicit:
        return explicit
    if not snap.columns:
        return set()
    z_min = min(min(c.coord_i[2], c.coord_j[2]) for c in snap.columns.values())
    return {c.name for c in snap.columns.values() if min(c.coord_i[2], c.coord_j[2]) <= z_min + 0.15}


def _cluster_coords_m(vals: Sequence[float], tol: float = 0.25) -> List[float]:
    if not vals:
        return []
    sv = sorted(float(v) for v in vals)
    groups: List[List[float]] = [[sv[0]]]
    for v in sv[1:]:
        if abs(v - groups[-1][-1]) <= tol:
            groups[-1].append(v)
        else:
            groups.append([v])
    return [round(sum(g) / len(g), 3) for g in groups]


def build_plan_view_data(
    snap: StructuralModelSnapshot,
    registry: CustomTypeRegistry,
    story: str = "",
    category: str = "BASE_PLATE",
) -> Dict[str, Any]:
    """تولید داده‌های کامل پلان تعاملی ۲بعدی برای یک طبقه و یک خانواده اتصال."""
    cat = _norm_category(category)
    meta = CUSTOM_TYPE_CATEGORIES[cat]
    entity_kind = meta["entity_kind"]

    stories_z = get_stories_bottom_up(snap)
    stories_list = [s for s, _ in stories_z]
    base_col_ids = _infer_base_columns(snap)
    base_stories = sorted(
        {snap.columns[cid].story or "STORY1" for cid in base_col_ids if cid in snap.columns},
        key=lambda st: stories_list.index(st) if st in stories_list else 999,
    )

    target_story = str(story or "").strip()
    if target_story not in stories_list:
        if cat == "BASE_PLATE" and base_stories:
            target_story = base_stories[0]
        elif entity_kind == "BEAM":
            steel_bm_stories = {
                bm.story or "STORY1" for bm in snap.beams.values()
                if bm.section is not None and getattr(bm.section, "is_valid_geometry", False)
                and float(bm.section.tf or 0.0) > 1e-4 and float(bm.section.tw or 0.0) > 1e-4
            }
            first_bm_st = next((s for s in stories_list if s in steel_bm_stories), None)
            target_story = first_bm_st or (stories_list[0] if stories_list else "STORY1")
        elif entity_kind == "BRACE":
            br_stories = {
                br.story or "STORY1" for br in snap.braces.values()
                if br.section is not None and float(br.section.area or 0.0) > 0.0
            }
            first_br_st = next((s for s in stories_list if s in br_stories), None)
            target_story = first_br_st or (stories_list[0] if stories_list else "STORY1")
        else:
            target_story = stories_list[0] if stories_list else "STORY1"

    assigned_map = registry.get_member_type_map(cat)

    # محورهای گرید کل ساختمان (بر حسب متر)
    all_cx = [c.coord_i[0] for c in snap.columns.values()]
    all_cy = [c.coord_i[1] for c in snap.columns.values()]
    gx_m = _cluster_coords_m(all_cx, tol=0.28)
    gy_m = _cluster_coords_m(all_cy, tol=0.28)
    grid_x = [{"coord": x, "label": chr(65 + i) if i < 26 else f"X{i+1}"} for i, x in enumerate(gx_m)]
    grid_y = [{"coord": y, "label": str(i + 1)} for i, y in enumerate(gy_m)]

    xs: List[float] = list(gx_m)
    ys: List[float] = list(gy_m)

    cols_out: List[Dict[str, Any]] = []
    sec_story_set = set()
    sec_all_set = set()
    for col in snap.columns.values():
        if entity_kind == "COLUMN" and col.section_name:
            sec_all_set.add(col.section_name)
        if (col.story or "STORY1") != target_story:
            continue
        cx, cy = float(col.coord_i[0]), float(col.coord_i[1])
        xs.append(cx); ys.append(cy)
        sec = col.section
        d_mm = round((sec.d * 1000.0) if (sec and sec.d > 0) else 400.0, 1)
        bf_mm = round((sec.bf * 1000.0) if (sec and sec.bf > 0) else d_mm, 1)
        fam = str(getattr(sec, "shape_family", "BOX") if sec else "BOX").upper()
        if entity_kind == "COLUMN" and col.section_name:
            sec_story_set.add(col.section_name)
        t_spec = assigned_map.get(col.name) if entity_kind == "COLUMN" else None
        audit_ok = None
        if t_spec and t_spec.audit_summary:
            audit_ok = t_spec.audit_summary.get("is_ok")
        cols_out.append({
            "id": col.name,
            "label": col.label or col.name,
            "story": col.story or target_story,
            "x": round(cx, 3),
            "y": round(cy, 3),
            "d_mm": d_mm,
            "bf_mm": bf_mm,
            "family": fam,
            "angle_deg": round(float(getattr(col, "local_angle_deg", 0.0) or 0.0), 1),
            "section": col.section_name or "-",
            "is_base": col.name in base_col_ids,
            "type_id": t_spec.type_id if t_spec else "",
            "type_color": t_spec.color if t_spec else "",
            "type_mode": t_spec.mode if t_spec else "",
            "audit_ok": audit_ok,
        })

    def _is_steel_bm(bm_obj: Any) -> bool:
        s_o = bm_obj.section
        if s_o is None or not getattr(s_o, "is_valid_geometry", False):
            return False
        return (float(s_o.tf or 0.0) > 1e-4) and (float(s_o.tw or 0.0) > 1e-4) and (float(s_o.d or 0.0) > 2.0 * float(s_o.tf or 0.0) + 0.01)

    beams_out: List[Dict[str, Any]] = []
    n_steel_beams_all = 0
    for bm in snap.beams.values():
        is_st_b = _is_steel_bm(bm)
        if is_st_b:
            n_steel_beams_all += 1
        if entity_kind == "BEAM" and is_st_b and bm.section_name:
            sec_all_set.add(bm.section_name)
        if (bm.story or "STORY1") != target_story:
            continue
        x1, y1 = float(bm.coord_i[0]), float(bm.coord_i[1])
        x2, y2 = float(bm.coord_j[0]), float(bm.coord_j[1])
        xs.extend([x1, x2]); ys.extend([y1, y2])
        if entity_kind == "BEAM" and is_st_b and bm.section_name:
            sec_story_set.add(bm.section_name)
        t_spec = assigned_map.get(bm.name) if entity_kind == "BEAM" else None
        audit_ok = None
        if t_spec and t_spec.audit_summary:
            audit_ok = t_spec.audit_summary.get("is_ok")
        sb = bm.section
        beams_out.append({
            "id": bm.name,
            "label": bm.label or bm.name,
            "story": bm.story or target_story,
            "x1": round(x1, 3), "y1": round(y1, 3),
            "x2": round(x2, 3), "y2": round(y2, 3),
            "section": bm.section_name or "-",
            "is_steel": is_st_b,
            "family": str(getattr(sb, "shape_family", "I") if sb else "").upper(),
            "d_mm": round(float(sb.d or 0.0) * 1000.0, 1) if sb else 0.0,
            "bf_mm": round(float(sb.bf or 0.0) * 1000.0, 1) if sb else 0.0,
            "tf_mm": round(float(sb.tf or 0.0) * 1000.0, 1) if sb else 0.0,
            "tw_mm": round(float(sb.tw or 0.0) * 1000.0, 1) if sb else 0.0,
            "pin_status": bm.pin_status or "Fixed",
            "direction": bm.direction or "",
            "length_m": round(float(bm.length_geom or 0.0), 2),
            "type_id": t_spec.type_id if t_spec else "",
            "type_color": t_spec.color if t_spec else "",
            "type_mode": t_spec.mode if t_spec else "",
            "audit_ok": audit_ok,
        })

    braces_out: List[Dict[str, Any]] = []
    n_valid_braces_all = 0
    for br in snap.braces.values():
        sbr = br.section
        is_valid_br = bool(sbr is not None and float(sbr.area or 0.0) > 0.0)
        if is_valid_br:
            n_valid_braces_all += 1
            if entity_kind == "BRACE" and br.section_name:
                sec_all_set.add(br.section_name)
        if (br.story or "STORY1") != target_story:
            continue
        if entity_kind == "BRACE" and is_valid_br and br.section_name:
            sec_story_set.add(br.section_name)
        x1, y1, z1 = float(br.coord_i[0]), float(br.coord_i[1]), float(br.coord_i[2])
        x2, y2, z2 = float(br.coord_j[0]), float(br.coord_j[1]), float(br.coord_j[2])
        xs.extend([x1, x2]); ys.extend([y1, y2])
        t_spec_br = assigned_map.get(br.name) if entity_kind == "BRACE" else None
        audit_ok_br = None
        if t_spec_br and t_spec_br.audit_summary:
            audit_ok_br = t_spec_br.audit_summary.get("is_ok")
        braces_out.append({
            "id": br.name,
            "label": br.label or br.name,
            "story": br.story or target_story,
            "x1": round(x1, 3), "y1": round(y1, 3), "z1": round(z1, 3),
            "x2": round(x2, 3), "y2": round(y2, 3), "z2": round(z2, 3),
            "section": br.section_name or "-",
            "is_valid": is_valid_br,
            "d_mm": round(float(sbr.d or 0.0) * 1000.0, 1) if sbr else 0.0,
            "bf_mm": round(float(sbr.bf or 0.0) * 1000.0, 1) if sbr else 0.0,
            "length_m": round(float(br.length_geom or 0.0), 2),
            "angle_deg": round(float(br.angle_deg_vertical or 45.0), 1),
            "type_id": t_spec_br.type_id if t_spec_br else "",
            "type_color": t_spec_br.color if t_spec_br else "",
            "type_mode": t_spec_br.mode if t_spec_br else "",
            "audit_ok": audit_ok_br,
        })

    bounds = {
        "min_x": round(min(xs), 3) if xs else 0.0,
        "max_x": round(max(xs), 3) if xs else 10.0,
        "min_y": round(min(ys), 3) if ys else 0.0,
        "max_y": round(max(ys), 3) if ys else 10.0,
    }

    # آمار پوشش کل ساختمان برای خانواده فعلی
    if entity_kind == "COLUMN":
        total_universe = len(base_col_ids) if cat == "BASE_PLATE" else len(snap.columns)
    elif entity_kind == "BRACE":
        total_universe = n_valid_braces_all
    else:
        total_universe = n_steel_beams_all
    assigned_total = len(assigned_map)

    return {
        "has_snapshot": True,
        "category": cat,
        "category_meta": meta,
        "categories_catalog": CUSTOM_TYPE_CATEGORIES,
        "palette": CUSTOM_TYPE_PALETTE,
        "story": target_story,
        "stories": stories_list,
        "story_elevations": [{"story": s, "z_m": z} for s, z in stories_z],
        "base_stories": base_stories,
        "grid_x": grid_x,
        "grid_y": grid_y,
        "columns": cols_out,
        "beams": beams_out,
        "braces": braces_out,
        "bounds": bounds,
        "sections_story": sorted(sec_story_set),
        "sections_all": sorted(sec_all_set),
        "types": _enrich_types_with_weights(registry, cat, snap),
        "category_weight_summary": _calc_category_weight_summary(registry, cat, snap),
        "all_types_count": len(registry.types),
        "coverage": {
            "assigned": assigned_total,
            "universe": total_universe,
        },
    }


def select_members_by_filter(
    snap: StructuralModelSnapshot,
    category: str,
    story: str = "ALL",
    section: str = "ALL",
    pin_status: str = "ALL",
    direction: str = "ALL",
    base_only: bool = False,
    unassigned_only: bool = False,
    registry: Optional[CustomTypeRegistry] = None,
) -> List[str]:
    """انتخاب خودکار اعضا بر اساس فیلتر (تک‌طبقه یا کل ساختمان) برای انتساب سریع به تیپ."""
    cat = _norm_category(category)
    entity_kind = CUSTOM_TYPE_CATEGORIES[cat]["entity_kind"]
    st_f = str(story or "ALL").strip()
    sec_f = str(section or "ALL").strip()
    pin_f = str(pin_status or "ALL").strip().upper()
    dir_f = str(direction or "ALL").strip().upper()
    assigned_ids = set(registry.get_member_type_map(cat).keys()) if (unassigned_only and registry is not None) else set()

    matched: List[str] = []
    if entity_kind == "COLUMN":
        base_set = _infer_base_columns(snap) if base_only else set()
        for col in snap.columns.values():
            if st_f.upper() != "ALL" and (col.story or "STORY1") != st_f:
                continue
            if sec_f.upper() != "ALL" and (col.section_name or "") != sec_f:
                continue
            if base_only and col.name not in base_set:
                continue
            if unassigned_only and col.name in assigned_ids:
                continue
            matched.append(col.name)
    elif entity_kind == "BRACE":
        for br in snap.braces.values():
            if br.section is None or float(br.section.area or 0.0) <= 0.0:
                continue
            if st_f.upper() != "ALL" and (br.story or "STORY1") != st_f:
                continue
            if sec_f.upper() != "ALL" and (br.section_name or "") != sec_f:
                continue
            if dir_f in ("X", "Y"):
                dx_b = abs(float(br.coord_j[0]) - float(br.coord_i[0]))
                dy_b = abs(float(br.coord_j[1]) - float(br.coord_i[1]))
                if dir_f == "X" and dx_b < dy_b:
                    continue
                if dir_f == "Y" and dy_b < dx_b:
                    continue
            if unassigned_only and br.name in assigned_ids:
                continue
            matched.append(br.name)
    else:
        for bm in snap.beams.values():
            sb = bm.section
            if sb is None or not getattr(sb, "is_valid_geometry", False) or float(sb.tf or 0.0) <= 1e-4 or float(sb.tw or 0.0) <= 1e-4:
                continue
            if st_f.upper() != "ALL" and (bm.story or "STORY1") != st_f:
                continue
            if sec_f.upper() != "ALL" and (bm.section_name or "") != sec_f:
                continue
            ps = str(bm.pin_status or "Fixed").upper()
            if pin_f == "FIXED" and ps != "FIXED":
                continue
            if pin_f == "PINNED" and ps == "FIXED":
                continue
            if dir_f in ("X", "Y") and str(bm.direction or "").upper() != dir_f:
                continue
            if unassigned_only and bm.name in assigned_ids:
                continue
            matched.append(bm.name)
    return matched

def _enrich_types_with_weights(
    registry: CustomTypeRegistry,
    category: str,
    snap: Optional[StructuralModelSnapshot],
) -> List[Dict[str, Any]]:
    """افزودن برآورد وزن واحد و وزن کل (kg) به هر تیپ در پاسخ پلان برای نمایش بج اقتصادی در سایدبار."""
    out = registry.list_types(category)
    try:
        from design.custom_types_optimizer import estimate_custom_type_weight
        for item in out:
            ct = registry.types.get(item.get("type_id", ""))
            if ct is not None:
                item["weight_info"] = estimate_custom_type_weight(ct, snap)
    except Exception:
        pass
    return out


def _calc_category_weight_summary(
    registry: CustomTypeRegistry,
    category: str,
    snap: Optional[StructuralModelSnapshot],
) -> Dict[str, Any]:
    """جمع کل وزن فولاد و تعداد پیچ‌های تیپ‌بندی‌شده در خانواده فعلی و کل پروژه."""
    cat_kg = 0.0
    cat_bolts = 0
    all_kg = 0.0
    try:
        from design.custom_types_optimizer import estimate_custom_type_weight
        for ct in registry.types.values():
            w = estimate_custom_type_weight(ct, snap)
            all_kg += float(w.get("total_weight_kg", 0.0) or 0.0)
            if ct.category == category:
                cat_kg += float(w.get("total_weight_kg", 0.0) or 0.0)
                cat_bolts += int(w.get("unit_bolt_count", 0) or 0) * int(w.get("multiplier", 0) or 0)
    except Exception:
        pass
    return {
        "category_total_weight_kg": round(cat_kg, 1),
        "category_total_bolts": int(cat_bolts),
        "all_categories_weight_kg": round(all_kg, 1),
    }
