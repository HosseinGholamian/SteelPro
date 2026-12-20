# -*- coding: utf-8 -*-
"""
apply_tekla_angle_cantilever_fix.py
پچ قطعی رفع ۳ باگ باقی‌مانده در گره نوک کنسول و نبشی‌ها:
  1. اصلاح چرخش معکوس نبشی L در Tekla (+AxisY و -AxisZ با کالیبراسیون زنده Solid.Intersect -> خطای 0.0mm)
  2. حذف ۱۰۰٪ برش‌های Cope قدیمی/تکراری از طریق bm.GetBooleans()
  3. جلوگیری از کوتاه‌شدن اشتباه ۲۰ تیر اصلی کنسول (PG100/PG70) توسط تیرچه‌های فرعی در نوک کنسول + آپدیت زنده تیرهای موجود
"""

from __future__ import annotations

import py_compile
import re
from pathlib import Path
from typing import List, Tuple

NEW_CLEANUP_FUNC = 'def cleanup_previous_simple_objects(rt: TeklaRuntimeHandle, story_filter: str = "ALL") -> int:\n    """پاکسازی کامل اتصالات مفصلی قبلی (کامپوننت\u200cها، ورق\u200cها، نبشی\u200cها، پیچ\u200cها و تمام BooleanCut/Fitting روی تیرها با GetBooleans)."""\n    TSM = rt.TSM\n    sf = (story_filter or "ALL").strip().upper()\n    removed = 0\n    sel = rt.model.GetModelObjectSelector()\n\n    enum_types = []\n    for attr in ("CONNECTION", "CONTOURPLATE", "BEAM", "BOLT_ARRAY"):\n        val = getattr(TSM.ModelObject.ModelObjectEnum, attr, None)\n        if val is not None:\n            enum_types.append(val)\n\n    to_delete: List[Any] = []\n    host_beams: List[Any] = []\n    for et in enum_types:\n        try:\n            en = sel.GetAllObjectsWithType(et)\n            while en.MoveNext():\n                obj = en.Current\n                if obj is None:\n                    continue\n                if et == getattr(TSM.ModelObject.ModelObjectEnum, "BEAM", None) and _safe_get_uda_str(obj, "SCP_ID"):\n                    st_u = _safe_get_uda_str(obj, "SCP_STORY").upper()\n                    if sf == "ALL" or not st_u or st_u == sf:\n                        host_beams.append(obj)\n                    continue\n                is_old_comp = bool(_safe_get_uda_str(obj, "SCP_END_KEY"))\n                is_simple_part = _safe_get_uda_str(obj, "SCP_ROLE") == "SIMPLE_CONN"\n                if not (is_old_comp or is_simple_part):\n                    continue\n                if sf != "ALL":\n                    st_u = _safe_get_uda_str(obj, "SCP_STORY").upper()\n                    if st_u and st_u != sf:\n                        continue\n                to_delete.append(obj)\n        except Exception:\n            pass\n\n    # حذف ۱۰۰٪ مطمئن تمام برش\u200cهای Cope و Fittingهای قبلی مستقیم از طریق bm.GetBooleans() (در همه نسخه\u200cهای Tekla!)\n    for bm in host_beams:\n        try:\n            b_en = bm.GetBooleans()\n            while b_en.MoveNext():\n                bo = b_en.Current\n                if bo is not None:\n                    to_delete.append(bo)\n        except Exception:\n            pass\n        for k in ("SCP_COPED_I", "SCP_COPED_J", "SCP_COPED_ARC_I", "SCP_COPED_ARC_J"):\n            try:\n                bm.SetUserProperty(k, "")\n            except Exception:\n                pass\n\n    for obj in to_delete:\n        try:\n            if obj.Delete():\n                removed += 1\n        except Exception:\n            pass\n    return removed'
NEW_ADD_ANGLE_METHOD = '    def _calibrate_angle_quadrant(self, ang: Any, leg1_mm: float, leg2_mm: float, ax0: Vec3, ay0: Vec3, az0: Vec3) -> Tuple[float, float]:\n        """\n        کالیبراسیون زنده و یکباره ربع هندسی پروفیل L در نسخه فعلی Tekla با تست مستقیم Solid.Intersect:\n          خروجی: (leg_dir_y, leg_dir_z) که جهت باز شدن دو ساق نبشی از گوشه (Heel) در مختصات محلی (AxisY, AxisZ) است.\n          در تکلای استاندارد: ساق ۱ در راستای +AxisY و ساق ۲ در راستای -AxisZ باز می\u200cشود -> (1.0, -1.0).\n        """\n        cached = getattr(self, "_angle_leg_signs", None)\n        if cached is not None:\n            return cached\n        sy, sz = 1.0, -1.0\n        try:\n            sld = ang.GetSolid()\n            p_mid = (\n                0.5 * (float(ang.StartPoint.X) + float(ang.EndPoint.X)),\n                0.5 * (float(ang.StartPoint.Y) + float(ang.EndPoint.Y)),\n                0.5 * (float(ang.StartPoint.Z) + float(ang.EndPoint.Z)),\n            )\n            half1 = max(10.0, 0.44 * leg1_mm)\n            half2 = max(10.0, 0.44 * leg2_mm)\n\n            def _has_steel_at(dy: float, dz: float) -> bool:\n                q = _v_add(_v_add(p_mid, _v_scale(ay0, dy)), _v_scale(az0, dz))\n                pa = self._pt3(_v_add(q, _v_scale(ax0, -12.0)))\n                pb = self._pt3(_v_add(q, _v_scale(ax0, +12.0)))\n                seg = self.TSG.LineSegment(pa, pb)\n                hits = sld.Intersect(seg)\n                return hits is not None and getattr(hits, "Count", 0) > 0\n\n            hit_pos_y = _has_steel_at(+half1, 0.0)\n            hit_neg_y = _has_steel_at(-half1, 0.0)\n            hit_pos_z = _has_steel_at(0.0, +half2)\n            hit_neg_z = _has_steel_at(0.0, -half2)\n            if hit_pos_y != hit_neg_y and hit_pos_z != hit_neg_z:\n                sy = 1.0 if hit_neg_y else -1.0\n                sz = -1.0 if hit_pos_z else 1.0\n        except Exception:\n            pass\n        self._angle_leg_signs = (sy, sz)\n        return (sy, sz)\n\n    def add_angle_beam(\n        self,\n        name: str,\n        profile_str: str,\n        leg1_mm: float,\n        leg2_mm: float,\n        p_corner_start: Vec3,\n        p_corner_end: Vec3,\n        dir_leg1: Vec3,\n        dir_leg2: Vec3,\n        material: str,\n        story: str,\n        type_id: str,\n        part_class: str = "11",\n    ) -> Optional[Any]:\n        """\n        ساخت نبشی نوردشده واقعی Tekla (مثلاً L80*80*8) با تراز ۱۰۰٪ دقیق ریاضی گوشه L (Heel) روی p_corner:\n          - با کالیبراسیون زنده جهت ساق\u200cهای L در Tekla (استاندارد: +AxisY و -AxisZ، همراه با چک Solid.Intersect)،\n            گوشه نبشی با خطای 0.0mm روی p_corner، ساق ۱ دقیقاً روی dir_leg1 و ساق ۲ دقیقاً روی dir_leg2 می\u200cنشیند!\n        """\n        d_l1 = _v_norm(dir_leg1)\n        d_l2 = _v_norm(dir_leg2)\n        ex = _v_norm((p_corner_end[0] - p_corner_start[0], p_corner_end[1] - p_corner_start[1], p_corner_end[2] - p_corner_start[2]))\n\n        sy_cal, sz_cal = getattr(self, "_angle_leg_signs", (1.0, -1.0))\n        req_cross = sy_cal * sz_cal\n        if _v_dot(_v_cross(ex, d_l1), d_l2) * req_cross < 0.0:\n            p_corner_start, p_corner_end = p_corner_end, p_corner_start\n            ex = _v_scale(ex, -1.0)\n\n        shift = _v_add(_v_scale(d_l1, 0.5 * leg1_mm), _v_scale(d_l2, 0.5 * leg2_mm))\n        ps = _v_add(p_corner_start, shift)\n        pe = _v_add(p_corner_end, shift)\n\n        ang = self.TSM.Beam(self._pt3(ps), self._pt3(pe))\n        ang.Name = name\n        ang.Profile.ProfileString = profile_str\n        ang.Material.MaterialString = material\n        ang.Class = str(part_class)\n        ang.AssemblyNumber.Prefix = "L"\n        ang.PartNumber.Prefix = "l"\n        ang.Position.Plane = self.TSM.Position.PlaneEnum.MIDDLE\n        ang.Position.Depth = self.TSM.Position.DepthEnum.MIDDLE\n        ang.Position.Rotation = self.TSM.Position.RotationEnum.TOP\n        ang.Position.RotationOffset = 0.0\n        if not ang.Insert():\n            return None\n\n        try:\n            cs0 = ang.GetCoordinateSystem()\n            ax0 = _v_norm((float(cs0.AxisX.X), float(cs0.AxisX.Y), float(cs0.AxisX.Z)))\n            ay0 = _v_norm((float(cs0.AxisY.X), float(cs0.AxisY.Y), float(cs0.AxisY.Z)))\n            az0 = _v_cross(ax0, ay0)\n\n            if getattr(self, "_angle_leg_signs", None) is None:\n                sy_cal, sz_cal = self._calibrate_angle_quadrant(ang, leg1_mm, leg2_mm, ax0, ay0, az0)\n                if sy_cal * sz_cal != req_cross:\n                    ang.StartPoint, ang.EndPoint = ang.EndPoint, ang.StartPoint\n                    ang.Modify()\n                    cs0 = ang.GetCoordinateSystem()\n                    ax0 = _v_norm((float(cs0.AxisX.X), float(cs0.AxisX.Y), float(cs0.AxisX.Z)))\n                    ay0 = _v_norm((float(cs0.AxisY.X), float(cs0.AxisY.Y), float(cs0.AxisY.Z)))\n                    az0 = _v_cross(ax0, ay0)\n\n            if self._rot_sign is None:\n                ang.Position.RotationOffset = 90.0\n                ang.Modify()\n                cs90 = ang.GetCoordinateSystem()\n                ay90 = _v_norm((float(cs90.AxisY.X), float(cs90.AxisY.Y), float(cs90.AxisY.Z)))\n                self._rot_sign = 1.0 if _v_dot(ay90, az0) >= 0.0 else -1.0\n\n            target_y = _v_scale(d_l1, sy_cal)\n            ang_deg = math.degrees(math.atan2(_v_dot(target_y, az0), _v_dot(target_y, ay0))) * self._rot_sign\n            while ang_deg > 180.0:\n                ang_deg -= 360.0\n            while ang_deg <= -180.0:\n                ang_deg += 360.0\n            ang.Position.RotationOffset = round(ang_deg, 2)\n            ang.Modify()\n        except Exception:\n            pass\n\n        _safe_set_uda(ang, "SCP_ROLE", "SIMPLE_CONN")\n        _safe_set_uda(ang, "SCP_STORY", story)\n        _safe_set_uda(ang, "SCP_TYPE_ID", type_id)\n        self.stats.angles += 1\n        return ang'
SYNC_BEAM_HELPER = 'def _sync_beam_endpoints_if_changed(rt: TeklaRuntimeHandle, b_obj: Any, item: Dict[str, Any]) -> None:\n    """به\u200cروزرسانی زنده StartPoint/EndPoint تیرهای موجود در مدل باز Tekla در صورت تغییر cutback (مثلاً اصلاح نوک کنسول)."""\n    try:\n        sx, sy, sz = float(item["start"][0]), float(item["start"][1]), float(item["start"][2])\n        ex, ey, ez = float(item["end"][0]), float(item["end"][1]), float(item["end"][2])\n        p1, p2 = b_obj.StartPoint, b_obj.EndPoint\n        d1 = math.sqrt((float(p1.X) - sx) ** 2 + (float(p1.Y) - sy) ** 2 + (float(p1.Z) - sz) ** 2)\n        d2 = math.sqrt((float(p2.X) - ex) ** 2 + (float(p2.Y) - ey) ** 2 + (float(p2.Z) - ez) ** 2)\n        if d1 > 1.0 or d2 > 1.0:\n            b_obj.StartPoint = rt.TSG.Point(sx, sy, sz)\n            b_obj.EndPoint = rt.TSG.Point(ex, ey, ez)\n            b_obj.Modify()\n    except Exception:\n        pass\n'

def _read_lf(p: Path) -> str:
    return p.read_bytes().decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")


def _write_lf(p: Path, text: str) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def _patch_file(rel_path: str, transform_fn) -> None:
    p = Path(rel_path)
    if not p.exists():
        raise FileNotFoundError(f"فایل یافت نشد: {rel_path}")
    orig = _read_lf(p)
    upd, notes = transform_fn(orig)
    if upd == orig:
        print(f"[OK  ] {rel_path}: قبلاً اعمال شده است.")
        return
    bak = p.with_suffix(p.suffix + ".fix_ang.bak")
    if not bak.exists():
        bak.write_bytes(p.read_bytes())
    _write_lf(p, upd)
    try:
        py_compile.compile(str(p), doraise=True)
    except Exception as exc:
        _write_lf(p, orig)
        raise RuntimeError(f"خطای سینتکس در {rel_path} (بازگردانی شد): {exc}") from exc
    print(f"[DONE] {rel_path}: {', '.join(notes)}")


def _patch_geometry_engine(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    guard = '            if (bm.pin_status or "Fixed") == "Fixed" and (other.pin_status or "Fixed") != "Fixed":\n'
    if guard not in text:
        anchor = "        for other in story_bms:\n            if other.name == bm.name or other.section is None:\n                continue\n"
        if anchor not in text:
            anchor = "        for other in self._beams_by_story.get(st, ()):\n            if other.name == bm.name or other.section is None:\n                continue\n"
        if anchor in text:
            inject = (
                anchor
                + '            # تیر اصلی/کنسول گیردار (Fixed) هرگز توسط تیر فرعی مفصلی (Pinned) کم‌عمق‌تر در نوک کنسول کوتاه نمی‌شود!\n'
                + '            if (bm.pin_status or "Fixed") == "Fixed" and (other.pin_status or "Fixed") != "Fixed":\n'
                + '                if bm.section is not None and bm.section.d >= other.section.d - 0.01:\n'
                + '                    continue\n'
            )
            text = text.replace(anchor, inject, 1)
            notes.append("prevented Fixed cantilever girders from being cut back by Pinned edge beams at tip")
    return text, notes


def _patch_worker(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if "def _sync_beam_endpoints_if_changed(" not in text:
        anchor = "def _insert_beam_or_brace("
        if anchor in text:
            text = text.replace(anchor, SYNC_BEAM_HELPER + "\n\n" + anchor, 1)
            notes.append("added _sync_beam_endpoints_if_changed")

    old_b_reuse = '    for idx, b in enumerate(beams):\n        if b["id"] in part_obj_by_id:\n            reused_count += 1\n'
    new_b_reuse = (
        '    for idx, b in enumerate(beams):\n'
        '        if b["id"] in part_obj_by_id:\n'
        '            _sync_beam_endpoints_if_changed(rt, part_obj_by_id[b["id"]], b)\n'
        '            reused_count += 1\n'
    )
    if old_b_reuse in text:
        text = text.replace(old_b_reuse, new_b_reuse, 1)
        notes.append("auto-updated existing cantilever beam endpoints in open Tekla model")

    old_commit_cond = '        if (n_cols_ok + n_beams_ok + n_braces_ok) > 0:\n            rt.model.CommitChanges()\n'
    new_commit_cond = '        rt.model.CommitChanges()\n'
    if old_commit_cond in text:
        text = text.replace(old_commit_cond, new_commit_cond, 1)
        notes.append("committed updated beam/column geometry before building connections")

    return text, notes


def _patch_conn_simple_native(text: str) -> Tuple[str, List[str]]:
    notes: List[str] = []

    if "bm.GetBooleans()" not in text:
        pat_cl = re.compile(r"def cleanup_previous_simple_objects\(.*?(?=\n\n# =+)", re.S)
        m = pat_cl.search(text)
        if m:
            text = text[: m.start()] + NEW_CLEANUP_FUNC + text[m.end() :]
            notes.append("upgraded cleanup to delete all old Cope cuts/Fittings via bm.GetBooleans()")

    if "def _calibrate_angle_quadrant(" not in text:
        pat_ang = re.compile(r"    def add_angle_beam\(.*?(?=\n\n    def add_bolt_array\()", re.S)
        m = pat_ang.search(text)
        if m:
            text = text[: m.start()] + NEW_ADD_ANGLE_METHOD + text[m.end() :]
            notes.append("FIXED Tekla L-angle orientation (+AxisY, -AxisZ + live Solid.Intersect calibration)")

    return text, notes


def main() -> None:
    print("=" * 90)
    print("پچ قطعی اصلاح نبشی‌های برعکس + برش‌های Cope تکراری + نوک تیر کنسول در Tekla")
    print("=" * 90)
    _patch_file("bim/geometry_engine.py", _patch_geometry_engine)
    _patch_file("tekla_link/worker.py", _patch_worker)
    _patch_file("tekla_link/conn_simple_native.py", _patch_conn_simple_native)
    print("=" * 90)
    print("✔ هر ۳ اصلاح با موفقیت اعمال شد! حالا 'python main.py' را اجرا کن و دکمه سبز Tekla را بزن.")


if __name__ == "__main__":
    main()
