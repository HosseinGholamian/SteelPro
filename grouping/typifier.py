# -*- coding: utf-8 -*-
"""
grouping/typifier.py
موتور تیپ‌بندی هوشمند اتصالات فولادی (Automatic & Interactive Typification Engine)
  - گروه‌بندی بر اساس (نوع اتصال، رده شکل‌پذیری، مقطع تیر، [جهت]) + خوشه‌بندی بر اساس پوش نیروها
  - ساخت تیر پوش محافظه‌کارانه (Envelope Beam) که ریاضی‌وار Mf و Vf و L/d کل اعضای تیپ را پوشش می‌دهد
  - نگاشت خودکار sh و مشخصات تیپ به تک‌تک اعضا برای استفاده مستقیم در Panel Zone و SCWB
  - پشتیبانی از ادغام دستی (Manual Merge) دو یا چند تیپ در رابط کاربری
"""

from __future__ import annotations

import copy
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from config.project_config import DesignParameters, ProjectConfig
from core.logger import debug_step, get_diagnostics, get_logger
from core.models import BeamData, StructuralModelSnapshot
from design.base import (
    ConnectionDesignResult,
    compute_beam_seismic_demands,
    get_beam_sec_and_mat,
)
from design.bfp import design_bfp
from design.rbs import design_rbs
from design.tree_splice import design_tree_splice
from design.wfp import design_wfp


DESIGNER_MAP: Dict[str, Callable[..., ConnectionDesignResult]] = {
    "WFP": design_wfp,
    "RBS": design_rbs,
    "BFP": design_bfp,
    "TREE_SPLICE": design_tree_splice,
}

TYPE_PREFIX_MAP: Dict[str, str] = {
    "WFP": "WFP",
    "RBS": "RBS",
    "BFP": "BFP",
    "TREE_SPLICE": "TREE",
}


@dataclass
class ConnectionTypeGroup:
    """نماینده یک تیپ نهایی اتصال (شامل تمام تیرهای عضو و طراحی واحد پوش)."""
    type_id: str
    conn_type: str
    ductility: str
    beam_section: str
    direction: str                        # "X" | "Y" | "X/Y"
    member_names: List[str] = field(default_factory=list)
    member_tags: List[str] = field(default_factory=list)   # ["St+2:B12", ...]
    stories: List[str] = field(default_factory=list)
    governing_beam_name: str = ""
    governing_beam_tag: str = ""
    min_length_real_m: float = 0.0
    max_length_real_m: float = 0.0
    max_qu_kN_m: float = 0.0
    envelope_qu_used_kN_m: float = 0.0
    design_result: Optional[ConnectionDesignResult] = None

    @property
    def member_count(self) -> int:
        return len(self.member_names)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "type_id": self.type_id,
            "conn_type": self.conn_type,
            "ductility": self.ductility,
            "beam_section": self.beam_section,
            "direction": self.direction,
            "member_count": self.member_count,
            "stories": self.stories,
            "governing_beam_name": self.governing_beam_name,
            "governing_beam_tag": self.governing_beam_tag,
            "min_length_real_m": round(self.min_length_real_m, 3),
            "max_length_real_m": round(self.max_length_real_m, 3),
            "max_qu_kN_m": round(self.max_qu_kN_m, 2),
            "envelope_qu_used_kN_m": round(self.envelope_qu_used_kN_m, 2),
            "member_names": self.member_names,
            "member_tags": self.member_tags,
            "design": self.design_result.to_dict() if self.design_result else None,
        }


@dataclass
class TypificationSummary:
    """خروجی کامل موتور تیپ‌بندی؛ هم لیست تیپ‌ها و هم دیکشنری آماده برای Panel Zone و SCWB."""
    types: List[ConnectionTypeGroup] = field(default_factory=list)
    beam_to_type_id: Dict[str, str] = field(default_factory=dict)
    beam_results: Dict[str, ConnectionDesignResult] = field(default_factory=dict)
    skipped_beams: List[Tuple[str, str]] = field(default_factory=list)

    @property
    def total_beams_designed(self) -> int:
        return len(self.beam_results)

    @property
    def total_types_created(self) -> int:
        return len(self.types)

    @property
    def reduction_ratio_pct(self) -> float:
        n_b = self.total_beams_designed
        if n_b <= 0:
            return 0.0
        return round((1.0 - (self.total_types_created / float(n_b))) * 100.0, 1)

    def get_type(self, type_id: str) -> Optional[ConnectionTypeGroup]:
        return next((t for t in self.types if t.type_id == type_id), None)

    def save_json(self, filepath: str | Path) -> Path:
        p = Path(filepath)
        p.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "total_beams_designed": self.total_beams_designed,
            "total_types_created": self.total_types_created,
            "reduction_ratio_pct": self.reduction_ratio_pct,
            "types": [t.to_dict() for t in self.types],
            "beam_to_type_id": self.beam_to_type_id,
            "skipped_beams": [{"beam": b, "reason": r} for b, r in self.skipped_beams],
        }
        with open(p, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        return p


class ConnectionTypifier:
    """موتور اصلی طراحی و تیپ‌بندی خودکار اتصالات پروژه."""

    def __init__(self, config: ProjectConfig) -> None:
        self.config = config
        self.params: DesignParameters = config.design
        self.log = get_logger("Typifier")
        self.diag = get_diagnostics()

    def _resolve_beam_conn_and_duc(self, bm: BeamData) -> Tuple[Optional[str], str]:
        """تعیین نوع اتصال و رده شکل‌پذیری یک تیر (با لحاظ بازنویسی دستی کاربر)."""
        ov = self.config.beam_connection_overrides.get(bm.name) or self.config.beam_connection_overrides.get(bm.label)
        if bm.direction == "X":
            ctype = ov or self.params.conn_type_x
            duc = self.params.ductility_x
        elif bm.direction == "Y":
            ctype = ov or self.params.conn_type_y
            duc = self.params.ductility_y
        else:
            ctype = ov  # تیرهای مایل فقط در صورت تخصیص دستی طراحی می‌شوند
            duc = self.params.ductility_x
        return (ctype.upper() if ctype else None), duc.upper()

    def _estimate_baseline_vf(self, bm: BeamData, ctype: str, duc: str) -> float:
        """محاسبه سریع نیروی برش ظرفیتی پایه برای خوشه‌بندی تیرهای هم‌مقطع."""
        dem = compute_beam_seismic_demands(
            bm, self.params, sh_m=0.0, ductility=duc, is_wuf_w=(ctype == "TREE_SPLICE")
        )
        return dem.vf

    def _cluster_bucket_beams(
        self, scored_beams: List[Tuple[float, BeamData]]
    ) -> List[List[BeamData]]:
        """
        خوشه‌بندی تیرهای هم‌مقطع بر اساس اختلاف نیروی ظرفیتی (force_ratio_merge_tol)
        و کنترل سقف تعداد تیپ مجاز در هر گروه (max_types_per_group).
        """
        if not scored_beams:
            return []
        if not self.params.enable_typification:
            return [[bm] for _, bm in scored_beams]

        # مرتب‌سازی صعودی بر اساس نیروی برشی پایه
        ordered = sorted(scored_beams, key=lambda x: (x[0], x[1].length_real))
        tol = max(0.0, float(self.params.force_ratio_merge_tol))

        # ۱) خوشه‌بندی حریصانه بر اساس تلرانس نسبی نیرو
        clusters: List[List[Tuple[float, BeamData]]] = [[ordered[0]]]
        for item in ordered[1:]:
            cur_cluster = clusters[-1]
            v_min = cur_cluster[0][0]
            v_new = item[0]
            rel_diff = abs(v_new - v_min) / max(1e-6, v_new)
            if rel_diff <= tol:
                cur_cluster.append(item)
            else:
                clusters.append([item])

        # ۲) اگر تعداد خوشه‌ها از سقف max_types_per_group بیشتر شد، نزدیک‌ترین خوشه‌های مجاور ادغام شوند
        max_k = max(1, int(self.params.max_types_per_group))
        while len(clusters) > max_k:
            best_idx = 0
            best_gap = float("inf")
            for i in range(len(clusters) - 1):
                v_lo = clusters[i][0][0]
                v_hi = clusters[i + 1][-1][0]
                gap = abs(v_hi - v_lo) / max(1e-6, v_hi)
                if gap < best_gap:
                    best_gap = gap
                    best_idx = i
            clusters[best_idx].extend(clusters[best_idx + 1])
            del clusters[best_idx + 1]

        return [[bm for _, bm in cl] for cl in clusters]

    def _build_envelope_beam(
        self, cluster_beams: List[BeamData], ctype: str, duc: str
    ) -> Tuple[BeamData, BeamData]:
        """
        ساخت یک تیر پوش محافظه‌کارانه (Envelope Beam) برای یک تیپ:
          - طول خالص = حداقل طول اعضای تیپ (محافظه‌کارانه هم برای 2*Mpr/Lh و هم برای کنترل L/d)
          - بار گسترده qu = حداکثر qu اعضا، با افزایش دقیق در صورت نیاز برای تضمین Vf_env >= max(Vf_i)
        برگشت: (envelope_beam, governing_real_beam)
        """
        dem_pairs: List[Tuple[float, float, BeamData]] = []
        for bm in cluster_beams:
            dem = compute_beam_seismic_demands(
                bm, self.params, sh_m=0.0, ductility=duc, is_wuf_w=(ctype == "TREE_SPLICE")
            )
            dem_pairs.append((dem.vf, dem.mpr, bm))

        vf_target, mpr_max, gov_beam = max(dem_pairs, key=lambda x: x[0])

        l_min = min(b.length_real for b in cluster_beams)
        qu_max = max(b.qu_seismic for b in cluster_beams)

        # کنترل ریاضی: آیا در L_min و qu_max نیروی برشی پوش >= بیشینه برش همه اعضا هست؟
        vf_at_lmin = (2.0 * mpr_max / max(0.2, l_min)) + (qu_max * l_min / 2.0)
        if vf_at_lmin < vf_target - 1e-6 and l_min > 0.2:
            qu_env = max(qu_max, 2.0 * (vf_target - (2.0 * mpr_max / l_min)) / l_min)
        else:
            qu_env = qu_max

        env_beam = copy.copy(gov_beam)
        env_beam.length_real = l_min
        env_beam.qu_seismic = round(qu_env, 4)
        return env_beam, gov_beam

    def _design_cluster_as_type(
        self,
        type_id: str,
        ctype: str,
        duc: str,
        cluster_beams: List[BeamData],
    ) -> Tuple[ConnectionTypeGroup, Dict[str, ConnectionDesignResult]]:
        """طراحی یک تیپ روی تیر پوش و ساخت نتایج نگاشت‌شده برای کل اعضای آن تیپ."""
        designer = DESIGNER_MAP[ctype]
        env_beam, gov_beam = self._build_envelope_beam(cluster_beams, ctype, duc)
        res_env = designer(env_beam, self.params, ductility=duc)
        res_env.type_id = type_id

        dirs = sorted(set(b.direction for b in cluster_beams))
        dir_str = dirs[0] if len(dirs) == 1 else "/".join(dirs)
        stories = sorted(set(b.story for b in cluster_beams))
        member_names = [b.name for b in cluster_beams]
        member_tags = [f"{b.story}:{b.label}" for b in cluster_beams]

        grp = ConnectionTypeGroup(
            type_id=type_id,
            conn_type=ctype,
            ductility=duc,
            beam_section=gov_beam.section_name,
            direction=dir_str,
            member_names=member_names,
            member_tags=member_tags,
            stories=stories,
            governing_beam_name=gov_beam.name,
            governing_beam_tag=f"{gov_beam.story}:{gov_beam.label}",
            min_length_real_m=min(b.length_real for b in cluster_beams),
            max_length_real_m=max(b.length_real for b in cluster_beams),
            max_qu_kN_m=max(b.qu_seismic for b in cluster_beams),
            envelope_qu_used_kN_m=env_beam.qu_seismic,
            design_result=res_env,
        )

        # نگاشت نتیجه تیپ به تک‌تک تیرهای عضو (تا panel_zone و scwb مقدار sh و ابعاد واقعی تیپ را ببینند)
        per_beam: Dict[str, ConnectionDesignResult] = {}
        for bm in cluster_beams:
            bm_res = copy.deepcopy(res_env)
            bm_res.beam_name = bm.name
            bm_res.beam_label = bm.label
            bm_res.story = bm.story
            bm_res.direction = bm.direction
            bm_res.type_id = type_id
            per_beam[bm.name] = bm_res

        return grp, per_beam

    def run(
        self,
        snap: StructuralModelSnapshot,
        beam_filter: Optional[List[str]] = None,
    ) -> TypificationSummary:
        """
        اجرای کامل طراحی و تیپ‌بندی روی تمام تیرهای گیردار معتبر مدل (یا زیرمجموعه beam_filter).
        """
        summary = TypificationSummary()
        excluded = set(self.config.excluded_beams)
        filter_set = set(beam_filter) if beam_filter is not None else None

        with debug_step("اجرای موتور طراحی و تیپ‌بندی خودکار اتصالات", "Typifier"):
            # ۱) جمع‌آوری تیرهای واجد شرایط و سبدبندی اولیه
            buckets: Dict[Tuple[str, str, str, str], List[Tuple[float, BeamData]]] = {}

            for bname, bm in snap.beams.items():
                if filter_set is not None and bname not in filter_set:
                    continue
                if bname in excluded or bm.label in excluded:
                    summary.skipped_beams.append((bname, "حذف‌شده توسط کاربر"))
                    continue
                if bm.pin_status != "Fixed":
                    continue
                if (
                    bm.section is None
                    or not bm.section.is_valid_geometry
                    or bm.section.z33 <= 0
                    or bm.section.tf <= 1e-4
                    or bm.section.tw <= 1e-4
                ):
                    summary.skipped_beams.append((bname, f"مقطع غیرفولادی یا ناقص ({bm.section_name})"))
                    continue

                ctype, duc = self._resolve_beam_conn_and_duc(bm)
                if not ctype or ctype not in DESIGNER_MAP:
                    summary.skipped_beams.append((bname, f"نوع اتصال تعریف‌نشده برای جهت {bm.direction}"))
                    continue

                try:
                    vf0 = self._estimate_baseline_vf(bm, ctype, duc)
                except Exception as exc:
                    summary.skipped_beams.append((bname, str(exc)))
                    self.diag.error("Typifier", bname, f"خطا در برآورد نیروهای تیر: {exc}")
                    continue

                dir_key = bm.direction if self.params.typify_separate_by_direction else "ALL"
                bkey = (ctype, duc, bm.section_name, dir_key)
                buckets.setdefault(bkey, []).append((vf0, bm))

            # ۲) خوشه‌بندی هر سبد و طراحی یکباره روی تیر پوش
            type_counters: Dict[str, int] = {}
            for (ctype, duc, sec_name, _dir_key), scored_list in sorted(buckets.items()):
                clusters = self._cluster_bucket_beams(scored_list)
                prefix = TYPE_PREFIX_MAP.get(ctype, ctype)

                for cl_beams in clusters:
                    type_counters[prefix] = type_counters.get(prefix, 0) + 1
                    tid = f"{prefix}-T{type_counters[prefix]}"
                    try:
                        grp, per_beam = self._design_cluster_as_type(tid, ctype, duc, cl_beams)
                        summary.types.append(grp)
                        for bn, br in per_beam.items():
                            summary.beam_to_type_id[bn] = tid
                            summary.beam_results[bn] = br
                    except Exception as exc:
                        self.diag.error("Typifier", tid, f"خطا در طراحی تیپ ({sec_name}): {exc}")

            self.log.info(
                f"تیپ‌بندی کامل شد: {summary.total_beams_designed} تیر گیردار -> "
                f"{summary.total_types_created} تیپ نهایی (کاهش {summary.reduction_ratio_pct:.1f}% تنوع اجرایی)"
            )
        return summary

    def merge_types(
        self,
        summary: TypificationSummary,
        type_ids_to_merge: List[str],
        snap: StructuralModelSnapshot,
        new_type_id: Optional[str] = None,
    ) -> ConnectionTypeGroup:
        """
        ادغام دستی دو یا چند تیپ هم‌مقطع و هم‌نوع اتصال (کاربرد مستقیم در دکمه Merge رابط کاربری).
        """
        targets = [t for t in summary.types if t.type_id in set(type_ids_to_merge)]
        if len(targets) < 2:
            raise ValueError("برای ادغام حداقل ۲ تیپ معتبر انتخاب کنید.")

        base = targets[0]
        for t in targets[1:]:
            if t.conn_type != base.conn_type or t.beam_section != base.beam_section:
                raise ValueError(
                    f"ادغام فقط بین تیپ‌های هم‌مقطع و هم‌اتصال مجاز است ({base.type_id} در برابر {t.type_id})."
                )

        combined_names: List[str] = []
        for t in targets:
            combined_names.extend(t.member_names)
        cluster_beams = [snap.beams[bn] for bn in combined_names if bn in snap.beams]

        merged_id = new_type_id or base.type_id
        duc = "SMF" if any(t.ductility == "SMF" for t in targets) else base.ductility
        new_grp, per_beam = self._design_cluster_as_type(merged_id, base.conn_type, duc, cluster_beams)

        # جایگزینی در summary
        to_remove = set(type_ids_to_merge)
        summary.types = [t for t in summary.types if t.type_id not in to_remove]
        summary.types.append(new_grp)
        for bn, br in per_beam.items():
            summary.beam_to_type_id[bn] = merged_id
            summary.beam_results[bn] = br

        self.log.info(f"تیپ‌های {type_ids_to_merge} در تیپ '{merged_id}' ({new_grp.member_count} عضو) ادغام شدند.")
        return new_grp