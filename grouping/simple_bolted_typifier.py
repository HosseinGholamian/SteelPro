# -*- coding: utf-8 -*-
"""
grouping/simple_bolted_typifier.py
موتور تیپ‌بندی، ممیزی اعضا و تغییر تکی اتصالات ساده (مفصلی) پیچی:
  - بازاستفاده کامل از تشخیص توپولوژی دقیق detect_all_pinned_beam_ends در grouping/simple_typifier.py
  - تیپ‌بندی مقطع‌محور استاندارد دفتر مشاور (مقطع‌محور: max_types_per_group=1، نام مقطع صریح)
    با امکان تفکیک نیرو (2 تا 4 تیپ در هر مقطع برای دهانه‌های کوتاه/بلند)
  - متدهای کامل مدیریتی برای UI:
      * override_type_connection(summary, type_id, new_conn_type, steel_grade, bolt_behavior)
      * split_failed_from_type(summary, type_id)
      * merge_types(summary, type_ids)
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from core.logger import debug_step, get_logger
from core.models import StructuralModelSnapshot
from design.simple_bolted import (
    BOLTED_TYPE_PREFIX,
    SimpleBoltedConfig,
    SimpleBoltedResult,
    _make_st52_bolted_cfg,
    design_simple_bolted_connection,
    verify_fixed_bolted_design_on_member,
)
from design.simple_welded import SimpleConnectionDemand, SimpleWeldedConfig
from grouping.simple_typifier import detect_all_pinned_beam_ends


@dataclass
class SimpleBoltedTypeGroup:
    """یک تیپ یکپارچه اتصال ساده پیچی شامل همه انتهاهای تیرهای هم‌خانواده."""
    type_id: str
    conn_type: str
    conn_title_fa: str
    beam_section: str
    support_kind: str
    is_coped_top: bool
    skew_bucket_deg: int
    member_end_keys: List[str] = field(default_factory=list)
    member_tags: List[str] = field(default_factory=list)
    stories: List[str] = field(default_factory=list)
    story_counts: Dict[str, int] = field(default_factory=dict)
    member_combos: List[Dict[str, Any]] = field(default_factory=list)
    governing_end_key: str = ""
    governing_tag: str = ""
    min_ru_kN: float = 0.0
    max_ru_kN: float = 0.0
    design_result: Optional[SimpleBoltedResult] = None
    audit_failed_count: int = 0
    audit_failed_end_keys: List[str] = field(default_factory=list)
    audit_failed_samples: List[str] = field(default_factory=list)

    @property
    def end_count(self) -> int:
        return len(self.member_end_keys)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "type_id": self.type_id,
            "conn_type": self.conn_type,
            "conn_title_fa": self.conn_title_fa,
            "beam_section": self.beam_section,
            "support_kind": self.support_kind,
            "is_coped_top": self.is_coped_top,
            "skew_bucket_deg": self.skew_bucket_deg,
            "end_count": self.end_count,
            "stories": self.stories,
            "story_counts": self.story_counts,
            "member_combos": self.member_combos,
            "governing_end_key": self.governing_end_key,
            "governing_tag": self.governing_tag,
            "min_ru_kN": round(self.min_ru_kN, 2),
            "max_ru_kN": round(self.max_ru_kN, 2),
            "member_tags_preview": self.member_tags[:40],
            "audit_failed_count": self.audit_failed_count,
            "audit_failed_samples": self.audit_failed_samples[:12],
            "design": self.design_result.to_dict() if self.design_result else None,
        }


@dataclass
class SimpleBoltedTypificationSummary:
    """خروجی کامل طراحی و تیپ‌بندی اتصالات مفصلی پیچی در کل مدل."""
    config: SimpleBoltedConfig = field(default_factory=SimpleBoltedConfig)
    total_pinned_ends: int = 0
    total_beam_to_col_ends: int = 0
    total_beam_to_beam_ends: int = 0
    total_skewed_ends: int = 0
    total_braced_bay_ends: int = 0
    total_types: int = 0
    passed_types: int = 0
    failed_types: int = 0
    types: List[SimpleBoltedTypeGroup] = field(default_factory=list)
    end_to_type_id: Dict[str, str] = field(default_factory=dict)
    beam_to_end_types: Dict[str, Dict[str, str]] = field(default_factory=dict)
    end_demands: Dict[str, SimpleConnectionDemand] = field(default_factory=dict)

    @property
    def reduction_pct(self) -> float:
        if self.total_pinned_ends <= 0:
            return 0.0
        return round((1.0 - (len(self.types) / float(self.total_pinned_ends))) * 100.0, 1)

    def get_type(self, type_id: str) -> Optional[SimpleBoltedTypeGroup]:
        for g in self.types:
            if g.type_id == type_id:
                return g
        return None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "config": self.config.to_dict(),
            "total_pinned_ends": self.total_pinned_ends,
            "total_beam_to_col_ends": self.total_beam_to_col_ends,
            "total_beam_to_beam_ends": self.total_beam_to_beam_ends,
            "total_skewed_ends": self.total_skewed_ends,
            "total_braced_bay_ends": self.total_braced_bay_ends,
            "total_types": len(self.types),
            "passed_types": sum(1 for g in self.types if g.design_result and g.design_result.all_checks_ok),
            "failed_types": sum(1 for g in self.types if not (g.design_result and g.design_result.all_checks_ok)),
            "reduction_pct": self.reduction_pct,
            "types": [g.to_dict() for g in self.types],
        }


class SimpleBoltedTypifier:
    """موتور تیپ‌بندی خودکار و ممیزی اتصالات ساده پیچی برای کل سازه."""

    def __init__(self, cfg: Optional[SimpleBoltedConfig] = None) -> None:
        self.cfg = cfg or SimpleBoltedConfig()
        self.log = get_logger("SimpleBoltedTypifier")

    def _to_detect_cfg(self) -> SimpleWeldedConfig:
        """ساخت کانفیگ سازگار برای بازاستفاده از تشخیصگر توپولوژی detect_all_pinned_beam_ends."""
        return SimpleWeldedConfig(
            gap_mm=self.cfg.gap_mm,
            min_shear_mode=self.cfg.min_shear_mode,
            min_shear_capacity_pct=self.cfg.min_shear_capacity_pct,
            seismic_project=self.cfg.seismic_project,
        )

    def run(
        self,
        snap: StructuralModelSnapshot,
        limit_beams: int = 0,
        excluded_beams: Optional[List[str]] = None,
    ) -> SimpleBoltedTypificationSummary:
        with debug_step("تشخیص توپولوژی و تیپ‌بندی اتصالات مفصلی پیچی", "SimpleBoltedTypifier"):
            demands = detect_all_pinned_beam_ends(
                snap, self._to_detect_cfg(), limit_beams=limit_beams, excluded_beams=excluded_beams
            )
            summary = SimpleBoltedTypificationSummary(config=self.cfg, total_pinned_ends=len(demands))
            if not demands:
                return summary

            summary.total_beam_to_col_ends = sum(1 for d in demands if d.support_kind != "BEAM_WEB")
            summary.total_beam_to_beam_ends = sum(1 for d in demands if d.support_kind == "BEAM_WEB")
            summary.total_skewed_ends = sum(1 for d in demands if abs(d.skew_angle_deg) > 3.0)
            summary.total_braced_bay_ends = sum(1 for d in demands if d.in_braced_bay)

            # ۱) سبدبندی مقطع‌محور به تفکیک تکیه‌گاه، وضعیت ستون قوطی/H، برش بال و زاویه مورب
            buckets: Dict[Tuple[str, str, bool, int], List[SimpleConnectionDemand]] = {}
            for d in demands:
                ekey = f"{d.beam_name}@{d.end_tag}"
                summary.end_demands[ekey] = d
                if d.support_kind == "BEAM_WEB":
                    sup_grp = "CANT_TIP" if getattr(d, "is_cantilever_tip", False) else "BEAM_WEB"
                elif d.support_kind == "COL_BOX":
                    sup_grp = "COL_BOX"
                else:
                    sup_grp = "COL_H"
                ang = abs(d.skew_angle_deg)
                sk_bkt = 0 if ang <= 3.0 else (15 if ang <= 18.0 else (30 if ang <= 35.0 else 45))
                bkey = (sup_grp, d.beam_section, d.is_coped_top, sk_bkt)
                buckets.setdefault(bkey, []).append(d)

            tol = max(0.35, float(self.cfg.force_ratio_merge_tol))
            max_k = max(1, min(4, int(self.cfg.max_types_per_group)))
            raw_groups: List[Tuple[Tuple[str, str, bool, int], List[SimpleConnectionDemand], SimpleBoltedResult]] = []

            for bkey in sorted(buckets.keys()):
                items = sorted(buckets[bkey], key=lambda x: x.ru_kN)
                clusters: List[List[SimpleConnectionDemand]] = []
                for it in items:
                    if not clusters:
                        clusters.append([it])
                    else:
                        base_ru = max(1.0, clusters[-1][0].ru_kN)
                        if (it.ru_kN - base_ru) / base_ru <= tol or len(clusters) >= max_k:
                            clusters[-1].append(it)
                        else:
                            clusters.append([it])

                for cl in clusters:
                    gov = max(cl, key=lambda x: x.ru_kN)
                    env = copy.deepcopy(gov)
                    env.ru_kN = max(x.ru_kN for x in cl)
                    sup_ts = sorted(x.support_t_mm for x in cl)
                    env.support_t_mm = sup_ts[min(len(sup_ts) - 1, int(0.10 * len(sup_ts)))]
                    sup_ws = sorted(x.support_clear_w_mm for x in cl)
                    env.support_clear_w_mm = sup_ws[min(len(sup_ws) - 1, int(0.10 * len(sup_ws)))]
                    valid_hs = sorted(x.support_clear_h_mm for x in cl if x.support_clear_h_mm >= 0.70 * env.d_mm)
                    if valid_hs:
                        env.support_clear_h_mm = valid_hs[min(len(valid_hs) - 1, int(0.10 * len(valid_hs)))]
                    elif env.support_kind != "BEAM_WEB":
                        env.support_clear_h_mm = 0.0
                    env.skew_angle_deg = max(x.skew_angle_deg for x in cl)
                    env.is_two_sided_web = any(x.is_two_sided_web for x in cl)
                    env.in_braced_bay = any(x.in_braced_bay for x in cl)

                    res = design_simple_bolted_connection(env, self.cfg, conn_type_override=None)
                    raw_groups.append((bkey, cl, res))

            # ۲) تجمیع کارگاهی با حفظ نام مقطع صریح (بدون '(+2)')
            consolidated: Dict[Tuple[str, str, str, bool, int, str, str, str], Tuple[List[SimpleConnectionDemand], SimpleBoltedResult]] = {}
            for (sup_grp, bsec, is_coped, sk_bkt), cl, res in raw_groups:
                ckey = (res.conn_type, sup_grp, bsec, is_coped, sk_bkt, res.primary_spec, res.bolt_spec, res.weld_spec)
                if ckey in consolidated:
                    prev_cl, prev_res = consolidated[ckey]
                    keep_res = res if res.demand.ru_kN >= prev_res.demand.ru_kN else prev_res
                    consolidated[ckey] = (prev_cl + cl, keep_res)
                else:
                    consolidated[ckey] = (list(cl), res)

            prefix_counters: Dict[str, int] = {}
            ordered_items = sorted(consolidated.items(), key=lambda kv: (-len(kv[1][0]), kv[0][0], kv[0][2]))
            for (actual_ctype, sup_grp, bsec, is_coped, sk_bkt, _, _, _), (cl, res) in ordered_items:
                pref = BOLTED_TYPE_PREFIX.get(actual_ctype, "SBOLT")
                prefix_counters[pref] = prefix_counters.get(pref, 0) + 1
                tid = f"{pref}-T{prefix_counters[pref]}"
                res.type_id = tid
                gov = max(cl, key=lambda x: x.ru_kN)
                end_keys = [f"{x.beam_name}@{x.end_tag}" for x in cl]
                tags = [f"{x.story}:{x.beam_label}({x.end_tag})" for x in cl]
                stories_u = sorted(set(x.story for x in cl))
                st_cnts = self._compute_story_counts(summary, end_keys)

                grp = SimpleBoltedTypeGroup(
                    type_id=tid, conn_type=actual_ctype, conn_title_fa=res.conn_title_fa,
                    beam_section=bsec, support_kind=res.demand.support_kind, is_coped_top=is_coped,
                    skew_bucket_deg=sk_bkt,
                    member_end_keys=end_keys, member_tags=tags, stories=stories_u, story_counts=st_cnts,
                    member_combos=self._build_member_combos(cl),
                    governing_end_key=f"{gov.beam_name}@{gov.end_tag}",
                    governing_tag=f"{gov.story}:{gov.beam_label}({gov.end_tag})",
                    min_ru_kN=min(x.ru_kN for x in cl),
                    max_ru_kN=max(x.ru_kN for x in cl),
                    design_result=res,
                )
                self._audit_group_members(summary, grp)
                summary.types.append(grp)
                for x in cl:
                    ek = f"{x.beam_name}@{x.end_tag}"
                    summary.end_to_type_id[ek] = tid
                    summary.beam_to_end_types.setdefault(x.beam_name, {})[x.end_tag] = tid

            summary.types.sort(key=lambda g: (-g.end_count, g.type_id))
            summary.total_types = len(summary.types)
            summary.passed_types = sum(1 for g in summary.types if g.design_result and g.design_result.all_checks_ok)
            summary.failed_types = summary.total_types - summary.passed_types
            self.log.info(
                f"تیپ‌بندی اتصالات مفصلی پیچی کامل شد -> {summary.total_pinned_ends} انتها => "
                f"{summary.total_types} تیپ ({summary.reduction_pct:.1f}% کاهش تنوع | قبول: {summary.passed_types} | بررسی: {summary.failed_types})"
            )
            return summary

    def _build_member_combos(self, cl: List[SimpleConnectionDemand]) -> List[Dict[str, Any]]:
        by_combo: Dict[Tuple[str, str], List[SimpleConnectionDemand]] = {}
        for x in cl:
            sup_lbl = x.support_section or x.support_kind
            by_combo.setdefault((x.beam_section, sup_lbl), []).append(x)
        combos: List[Dict[str, Any]] = []
        for (bsec, ssec), items in sorted(by_combo.items(), key=lambda kv: (-len(kv[1]), kv[0][0], kv[0][1])):
            gov = max(items, key=lambda m: m.ru_kN)
            combos.append({
                "beam_section": bsec,
                "support_section": ssec,
                "count": len(items),
                "max_ru_kN": round(gov.ru_kN, 1),
                "sample_story": gov.story,
                "sample_beam_name": gov.beam_name,
                "sample_tag": f"{gov.story}:{gov.beam_label}({gov.end_tag})",
            })
        return combos

    def _compute_story_counts(self, summary: SimpleBoltedTypificationSummary, end_keys: List[str]) -> Dict[str, int]:
        cnts: Dict[str, int] = {}
        for ek in end_keys:
            d = summary.end_demands.get(ek)
            if d:
                cnts[d.story] = cnts.get(d.story, 0) + 1
        return dict(sorted(cnts.items(), key=lambda kv: (-kv[1], kv[0])))

    def _audit_group_members(self, summary: SimpleBoltedTypificationSummary, grp: SimpleBoltedTypeGroup) -> Dict[str, Any]:
        if grp.design_result is None:
            return {"failed_count": 0, "failed_keys": [], "samples": []}
        f_keys: List[str] = []
        f_samples: List[str] = []
        for ek in grp.member_end_keys:
            mem = summary.end_demands.get(ek)
            if mem is None:
                continue
            vr = verify_fixed_bolted_design_on_member(grp.design_result, mem)
            if not vr["ok"]:
                f_keys.append(ek)
                if len(f_samples) < 12:
                    f_samples.append(f"{mem.story}:{mem.beam_label}({mem.end_tag}) [{mem.beam_section}->{mem.support_section}]: {'; '.join(vr['reasons'][:2])}")
        grp.audit_failed_count = len(f_keys)
        grp.audit_failed_end_keys = f_keys
        grp.audit_failed_samples = f_samples
        return {"failed_count": len(f_keys), "failed_keys": f_keys, "samples": f_samples}

    def override_type_connection(
        self,
        summary: SimpleBoltedTypificationSummary,
        type_id: str,
        new_conn_type: str,
        steel_grade: str = "AUTO",
        bolt_behavior: str = "AUTO",
    ) -> SimpleBoltedTypeGroup:
        """تغییر دستی نوع اتصال پیچی، رده فولاد یا رفتار پیچ (PT/SC) برای یک تیپ خاص + ممیزی مجدد اعضا."""
        grp = summary.get_type(type_id)
        if grp is None:
            raise ValueError(f"تیپ پیچی '{type_id}' یافت نشد.")
        cl = [summary.end_demands[ek] for ek in grp.member_end_keys if ek in summary.end_demands]
        if not cl:
            raise ValueError("عضوی در این تیپ یافت نشد.")

        gov = max(cl, key=lambda x: x.ru_kN)
        env = copy.deepcopy(gov)
        env.ru_kN = max(x.ru_kN for x in cl)
        sup_ts = sorted(x.support_t_mm for x in cl)
        env.support_t_mm = sup_ts[min(len(sup_ts) - 1, int(0.10 * len(sup_ts)))]

        cfg_use = SimpleBoltedConfig(**summary.config.to_dict())
        sg = (steel_grade or "AUTO").upper()
        if sg == "ST52":
            cfg_use = _make_st52_bolted_cfg(cfg_use)
        elif sg == "ST37":
            cfg_use.steel_grade = "ST37"
            cfg_use.fy_conn_mpa = 240.0
            cfg_use.fu_conn_mpa = 370.0

        bb = (bolt_behavior or "AUTO").upper()
        if bb in ("BEARING_PT", "SLIP_CRITICAL"):
            cfg_use.bolt_behavior = bb

        ct = (new_conn_type or grp.conn_type).upper()
        res = design_simple_bolted_connection(env, cfg_use, conn_type_override=ct)
        res.type_id = grp.type_id
        grp.conn_type = res.conn_type
        grp.conn_title_fa = res.conn_title_fa
        grp.design_result = res
        self._audit_group_members(summary, grp)

        summary.passed_types = sum(1 for g in summary.types if g.design_result and g.design_result.all_checks_ok)
        summary.failed_types = len(summary.types) - summary.passed_types
        return grp

    def split_failed_from_type(
        self,
        summary: SimpleBoltedTypificationSummary,
        type_id: str,
    ) -> Tuple[SimpleBoltedTypeGroup, Optional[SimpleBoltedTypeGroup]]:
        """جداسازی اعضای ردشده در ممیزی یک تیپ پیچی به یک تیپ مستقل جدید."""
        grp = summary.get_type(type_id)
        if grp is None:
            raise ValueError(f"تیپ پیچی '{type_id}' یافت نشد.")
        self._audit_group_members(summary, grp)
        f_set = set(grp.audit_failed_end_keys)
        if not f_set or len(f_set) == len(grp.member_end_keys):
            return grp, None

        ok_cl = [summary.end_demands[ek] for ek in grp.member_end_keys if ek not in f_set and ek in summary.end_demands]
        bad_cl = [summary.end_demands[ek] for ek in grp.member_end_keys if ek in f_set and ek in summary.end_demands]

        grp.member_end_keys = [f"{x.beam_name}@{x.end_tag}" for x in ok_cl]
        grp.member_tags = [f"{x.story}:{x.beam_label}({x.end_tag})" for x in ok_cl]
        grp.stories = sorted(set(x.story for x in ok_cl))
        grp.story_counts = self._compute_story_counts(summary, grp.member_end_keys)
        grp.member_combos = self._build_member_combos(ok_cl)
        grp.min_ru_kN = min(x.ru_kN for x in ok_cl)
        grp.max_ru_kN = max(x.ru_kN for x in ok_cl)
        self._audit_group_members(summary, grp)

        gov_b = max(bad_cl, key=lambda x: x.ru_kN)
        env_b = copy.deepcopy(gov_b)
        env_b.ru_kN = max(x.ru_kN for x in bad_cl)
        res_b = design_simple_bolted_connection(env_b, summary.config, conn_type_override=None)
        pref = BOLTED_TYPE_PREFIX.get(res_b.conn_type, "SBOLT")
        existing = {g.type_id for g in summary.types}
        idx = 1
        while f"{pref}-T{idx}" in existing:
            idx += 1
        new_tid = f"{pref}-T{idx}"
        res_b.type_id = new_tid

        new_eks = [f"{x.beam_name}@{x.end_tag}" for x in bad_cl]
        new_grp = SimpleBoltedTypeGroup(
            type_id=new_tid, conn_type=res_b.conn_type, conn_title_fa=res_b.conn_title_fa,
            beam_section=gov_b.beam_section, support_kind=res_b.demand.support_kind,
            is_coped_top=gov_b.is_coped_top, skew_bucket_deg=grp.skew_bucket_deg,
            member_end_keys=new_eks,
            member_tags=[f"{x.story}:{x.beam_label}({x.end_tag})" for x in bad_cl],
            stories=sorted(set(x.story for x in bad_cl)),
            story_counts=self._compute_story_counts(summary, new_eks),
            member_combos=self._build_member_combos(bad_cl),
            governing_end_key=f"{gov_b.beam_name}@{gov_b.end_tag}",
            governing_tag=f"{gov_b.story}:{gov_b.beam_label}({gov_b.end_tag})",
            min_ru_kN=min(x.ru_kN for x in bad_cl), max_ru_kN=max(x.ru_kN for x in bad_cl),
            design_result=res_b,
        )
        self._audit_group_members(summary, new_grp)
        summary.types.append(new_grp)
        for x in bad_cl:
            ek = f"{x.beam_name}@{x.end_tag}"
            summary.end_to_type_id[ek] = new_tid
            summary.beam_to_end_types.setdefault(x.beam_name, {})[x.end_tag] = new_tid
        summary.total_types = len(summary.types)
        summary.passed_types = sum(1 for g in summary.types if g.design_result and g.design_result.all_checks_ok)
        summary.failed_types = summary.total_types - summary.passed_types
        return grp, new_grp

    def merge_types(self, summary: SimpleBoltedTypificationSummary, type_ids: List[str]) -> SimpleBoltedTypeGroup:
        """ادغام ۲ یا چند تیپ پیچی انتخاب‌شده در یک تیپ پوش واحد."""
        tids = [t for t in dict.fromkeys(type_ids) if summary.get_type(t) is not None]
        if len(tids) < 2:
            raise ValueError("برای ادغام حداقل ۲ تیپ معتبر انتخاب کنید.")
        grps = [summary.get_type(t) for t in tids]
        all_cl: List[SimpleConnectionDemand] = []
        for g in grps:
            assert g is not None
            for ek in g.member_end_keys:
                if ek in summary.end_demands:
                    all_cl.append(summary.end_demands[ek])
        if not all_cl:
            raise ValueError("عضوی در تیپ‌های انتخابی یافت نشد.")

        keep_g = max(grps, key=lambda g: g.end_count if g else 0)
        assert keep_g is not None
        gov = max(all_cl, key=lambda x: x.ru_kN)
        env = copy.deepcopy(gov)
        env.ru_kN = max(x.ru_kN for x in all_cl)
        env.support_t_mm = min(x.support_t_mm for x in all_cl)

        res = design_simple_bolted_connection(env, summary.config, conn_type_override=keep_g.conn_type)
        res.type_id = keep_g.type_id
        eks = [f"{x.beam_name}@{x.end_tag}" for x in all_cl]
        secs_u = sorted(set(x.beam_section for x in all_cl))
        keep_g.beam_section = "/".join(secs_u[:3]) + (f"+{len(secs_u)-3}" if len(secs_u) > 3 else "")
        keep_g.member_end_keys = eks
        keep_g.member_tags = [f"{x.story}:{x.beam_label}({x.end_tag})" for x in all_cl]
        keep_g.stories = sorted(set(x.story for x in all_cl))
        keep_g.story_counts = self._compute_story_counts(summary, eks)
        keep_g.member_combos = self._build_member_combos(all_cl)
        keep_g.governing_end_key = f"{gov.beam_name}@{gov.end_tag}"
        keep_g.governing_tag = f"{gov.story}:{gov.beam_label}({gov.end_tag})"
        keep_g.min_ru_kN = min(x.ru_kN for x in all_cl)
        keep_g.max_ru_kN = max(x.ru_kN for x in all_cl)
        keep_g.design_result = res
        self._audit_group_members(summary, keep_g)

        drop_ids = set(tids) - {keep_g.type_id}
        summary.types = [g for g in summary.types if g.type_id not in drop_ids]
        for x in all_cl:
            ek = f"{x.beam_name}@{x.end_tag}"
            summary.end_to_type_id[ek] = keep_g.type_id
            summary.beam_to_end_types.setdefault(x.beam_name, {})[x.end_tag] = keep_g.type_id
        summary.total_types = len(summary.types)
        summary.passed_types = sum(1 for g in summary.types if g.design_result and g.design_result.all_checks_ok)
        summary.failed_types = summary.total_types - summary.passed_types
        return keep_g
